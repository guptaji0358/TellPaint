"""Job bundles: the only thing that crosses the wire. Prompts, params, input images, manifest. NO weights,
NO credentials, NO source code beyond the job description (the remote side already has astroforge_worker)."""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from ..errors import ValidationError

SCHEMA = 1
MAX_BUNDLE_BYTES = 200 * 1024 * 1024
_FORBIDDEN_SUFFIX = {".safetensors", ".ckpt", ".pt", ".pth", ".onnx", ".bin", ".gguf"}


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fingerprint(kind: str, spec: dict, input_hashes: dict[str, str]) -> str:
    """Stable id for 'the same request'. Used to re-attach after an interruption instead of resubmitting."""
    blob = json.dumps({"k": kind, "s": spec, "i": input_hashes}, sort_keys=True, default=str).encode()
    return hashlib.sha256(blob).hexdigest()[:20]


def build_bundle(dest: Path, kind: str, spec: dict, inputs: dict[str, Path | bytes], key: str,
                 run_id: str = "") -> Path:
    """Write job.json, inputs/ and manifest.json under ``dest``. ``inputs`` maps name -> file path or bytes."""
    if dest.exists():
        shutil.rmtree(dest)
    (dest / "inputs").mkdir(parents=True)
    files: dict[str, str] = {}
    for name, src in inputs.items():
        if "/" in name or "\\" in name or name.startswith("."):
            raise ValidationError(f"bad input name: {name}")
        target = dest / "inputs" / name
        if isinstance(src, (bytes, bytearray)):
            target.write_bytes(bytes(src))
        else:
            if Path(src).suffix.lower() in _FORBIDDEN_SUFFIX:
                raise ValidationError(f"refusing to bundle model weights/checkpoint: {name}",
                                      "weights are provided to the remote side separately, never in job bundles")
            shutil.copyfile(src, target)
        files[f"inputs/{name}"] = sha256_file(target)
    job = {"schema": SCHEMA, "kind": kind, "key": key, "run_id": run_id, "spec": spec,
           "inputs": sorted(files)}
    (dest / "job.json").write_text(json.dumps(job, indent=1, sort_keys=True), encoding="utf-8")
    files["job.json"] = sha256_file(dest / "job.json")
    (dest / "manifest.json").write_text(json.dumps({"schema": SCHEMA, "files": files}, indent=1, sort_keys=True), encoding="utf-8")
    total = sum(p.stat().st_size for p in dest.rglob("*") if p.is_file())
    if total > MAX_BUNDLE_BYTES:
        raise ValidationError(f"job bundle too large ({total} bytes > {MAX_BUNDLE_BYTES})")
    return dest


def write_output_manifest(out: Path) -> None:
    files = {str(p.relative_to(out)).replace("\\", "/"): sha256_file(p)
             for p in sorted(out.rglob("*")) if p.is_file() and p.name != "manifest.json"}
    (out / "manifest.json").write_text(json.dumps({"schema": SCHEMA, "files": files}, indent=1, sort_keys=True), encoding="utf-8")


def listed_file(root: Path, listed: dict, rel) -> bool:
    """True only for a relative path that the output manifest lists and that stays inside ``root``."""
    if not isinstance(rel, str) or rel not in listed or Path(rel).is_absolute() or ".." in Path(rel).parts:
        return False
    return root.resolve() in (root / rel).resolve().parents


def verify_outputs(root: Path, key: str, run_id: str | None) -> list[str]:
    """Integrity AND identity of a successful run's outputs: checksums, that result.json and every artifact it names are
    covered by the manifest, and that they come from run ``run_id`` (None: the run's identity was never known)."""
    problems = verify_manifest(root)
    if problems:
        return problems
    try:
        listed = json.loads((root / "manifest.json").read_text(encoding="utf-8"))["files"]
        result = json.loads((root / "result.json").read_text(encoding="utf-8"))
        names = [a["file"] for a in result.get("artifacts", [])] + list(result.get("checkpoints", []))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ["result.json missing or unreadable"]
    if "result.json" not in listed:
        return ["result.json is not covered by the manifest"]
    bad = [f"{n!r}: not a manifest-listed output file" for n in names if not listed_file(root, listed, n)]
    other = foreign_run(root, key, run_id)
    if other:
        bad.append(other)
    elif run_id and result.get("run_id") != run_id:
        bad.append("result.json does not identify this run")
    return bad


def foreign_run(root: Path, key: str, run_id: str | None) -> str:
    """Non-empty when status.json or result.json says the outputs belong to a different job or run."""
    for name in ("status.json", "result.json"):
        try:
            d = json.loads((root / name).read_text(encoding="utf-8"))
            got_key, got_run = d.get("key"), d.get("run_id")
        except (OSError, ValueError, AttributeError):
            continue
        if got_key and got_key != key:
            return f"{name} belongs to another job"
        if run_id and got_run and got_run != run_id:
            return f"{name} belongs to another run"
    return ""


def verify_manifest(root: Path) -> list[str]:
    """Return problems (missing/corrupt/unlisted-escaping files). Empty = OK."""
    mf = root / "manifest.json"
    if not mf.is_file():
        return ["manifest.json missing"]
    try:
        files = json.loads(mf.read_text(encoding="utf-8"))["files"]
    except (OSError, ValueError, KeyError, TypeError):
        return ["manifest.json unreadable"]
    if not isinstance(files, dict):
        return ["manifest.json unreadable"]
    bad = []
    base = root.resolve()
    for rel, digest in files.items():
        p = (root / rel).resolve()
        if base not in p.parents:
            bad.append(f"{rel}: path escapes bundle")
        elif not p.is_file():
            bad.append(f"{rel}: missing")
        elif sha256_file(p) != digest:
            bad.append(f"{rel}: checksum mismatch")
    return bad
