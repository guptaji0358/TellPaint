"""Pinned model inventory and dataset verification. Standard library only: runs on the host AND on the Kaggle kernel.

The pin (``flux2_klein_4b.model.json``) is the trust anchor: file list, sizes and upstream hashes of ONE model revision
(sha256 for LFS files, git blob sha1 for the small ones). The dataset manifest is generated from local files and must
agree with the pin; it is never trusted on its own. Nothing here downloads or uploads anything.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from ...errors import ValidationError
from ..deps.core import sha256_file

PIN_PATH = Path(__file__).with_name("flux2_klein_4b.model.json")
DATASET_MANIFEST = "tellpaint-model-manifest.json"
DATASET_METADATA = "dataset-metadata.json"     # read by the kaggle CLI, not uploaded as a data file
DEFAULT_SLUG = "af-flux2-klein-4b"
MANIFEST_KIND = "tellpaint-model-dataset"
PARTIAL_SUFFIXES = (".incomplete", ".part", ".partial", ".crdownload", ".tmp", ".lock", ".aria2")
_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*/[A-Za-z0-9][A-Za-z0-9_-]*")
PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"


class WeightsError(ValidationError):
    """Model dataset problem; message names the file or setting, hint says how to fix it."""


def ref_problem(ref: str, wheels_ref: str = "") -> str:
    """Why ``ref`` cannot be used as the weights dataset ('' = usable)."""
    if not isinstance(ref, str) or not _REF.fullmatch(ref):
        return f"weights dataset {ref!r} is not '<owner>/<slug>' (letters, digits, '-', '_')"
    if wheels_ref and ref.lower() == wheels_ref.lower():
        return f"weights dataset {ref} is the same as the wheel dataset; model weights need their own dataset"
    return ""


def load_pin(path: Path | None = None) -> dict:
    p = Path(path or PIN_PATH)
    try:
        pin = json.loads(p.read_text(encoding="utf-8"))
        ok = (pin["schema"] == 1 and re.fullmatch(r"[0-9a-f]{40}", pin["revision"]) and pin["files"]
              and pin["repo_id"] and pin["pipeline_class"] and pin["component_classes"])
        for name, f in pin["files"].items():
            digest = f.get("sha256") or f.get("git_sha1") or ""
            ok = ok and not name.startswith("/") and ".." not in name.split("/") and "\\" not in name \
                and isinstance(f["size"], int) and f["size"] > 0 and bool(re.fullmatch(r"[0-9a-f]{64}|[0-9a-f]{40}", digest))
        ok = ok and set(pin["component_classes"]) <= {f["component"] for f in pin["files"].values()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise WeightsError(f"cannot read the pinned model inventory {p}: {e!r}") from e
    if not ok:
        raise WeightsError(f"pinned model inventory {p} is invalid or incomplete")
    return pin


def git_blob_sha1(path: Path) -> str:
    h = hashlib.sha1(b"blob %d\0" % path.stat().st_size)  # noqa: S324 - matching upstream git object ids
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def list_files(root: Path) -> list[str]:
    """Relative POSIX paths of every file under ``root``."""
    out = []
    for dp, _dn, fn in os.walk(root):
        out += [(Path(dp) / f).relative_to(root).as_posix() for f in fn]
    return sorted(out)


def build_manifest(pin: dict, sha256s: dict[str, str]) -> dict:
    """Deterministic (no timestamps, no local paths): same pin + same files = same bytes."""
    files = {n: {"component": f["component"], "size": f["size"], "sha256": sha256s[n]} for n, f in pin["files"].items()}
    comps: dict[str, dict] = {}
    for f in files.values():
        c = comps.setdefault(f["component"], {"files": 0, "bytes": 0})
        c["files"] += 1
        c["bytes"] += f["size"]
    return {"schema": 1, "kind": MANIFEST_KIND, "repo_id": pin["repo_id"], "revision": pin["revision"],
            "pipeline_class": pin["pipeline_class"], "components": comps, "total_bytes": sum(f["size"] for f in files.values()),
            "files": files}


def dump_manifest(doc: dict) -> bytes:
    return (json.dumps(doc, indent=1, sort_keys=True) + "\n").encode()


def parse_manifest(text: str):
    """Strict JSON: a repeated key would let one value hide behind another, so it is rejected (ValueError)."""
    def unique(pairs):
        doc = dict(pairs)
        if len(doc) != len(pairs):
            raise ValueError("duplicate key in the manifest")
        return doc

    return json.loads(text, object_pairs_hook=unique)


def manifest_problems(doc, pin: dict) -> list[str]:
    """Does a dataset manifest describe exactly the pinned revision? (Says nothing about the files themselves.)

    Every field except the sha256 of the files the pin identifies by git blob sha1 is fixed by the pin."""
    if not isinstance(doc, dict) or type(doc.get("schema")) is not int or doc["schema"] != 1 or doc.get("kind") != MANIFEST_KIND:
        return [f"{DATASET_MANIFEST} is not an TellPaint model manifest (schema 1)"]
    want = build_manifest(pin, dict.fromkeys(pin["files"], ""))
    out = [f"manifest has an UNEXPECTED field: {k!r}" for k in sorted(set(doc) - set(want))]
    out += [f"manifest {k!r} does not match the pinned inventory" for k in ("components", "total_bytes")
            if doc.get(k) != want[k]]
    for key in ("repo_id", "revision", "pipeline_class"):
        if doc.get(key) != pin[key]:
            out.append(f"{'WRONG MODEL' if key == 'repo_id' else 'WRONG ' + key.upper()}: manifest has {doc.get(key)!r}, "
                       f"required {pin[key]!r}")
    files = doc.get("files")
    if not isinstance(files, dict):
        return out + ["manifest INCOMPLETE: no 'files' table"]
    out += [f"manifest INCOMPLETE: no entry for {n}" for n in sorted(set(pin["files"]) - set(files))]
    out += [f"manifest lists an UNEXPECTED file: {n}" for n in sorted(set(files) - set(pin["files"]))]
    for n in sorted(set(pin["files"]) & set(files)):
        e, f = files[n], pin["files"][n]
        if (not isinstance(e, dict) or set(e) != {"component", "size", "sha256"}
                or not re.fullmatch(r"[0-9a-f]{64}", str(e["sha256"])) or type(e["size"]) is not int or e["size"] != f["size"]
                or e["component"] != f["component"]):
            out.append(f"manifest INCOMPLETE or wrong entry for {n} (needs component {f['component']}, size {f['size']} "
                       "and a sha256)")
        elif f.get("sha256") and e["sha256"] != f["sha256"]:
            out.append(f"manifest sha256 of {n} differs from the pinned revision")
    return out


def check_files(root: Path, pin: dict, manifest: dict | None = None, hashes: bool = True):
    """Compare files under ``root`` with the pin. Returns (missing, damaged, sha256 by name)."""
    missing, damaged, sums = [], [], {}
    listed = (manifest or {}).get("files") or {}
    for name, f in pin["files"].items():
        p = root / name
        if not p.is_file():
            missing.append(f"MISSING [{f['component']}] {name}")
            continue
        size = p.stat().st_size
        if size != f["size"]:
            damaged.append(f"INCOMPLETE or CORRUPT {name}: {size} bytes, expected {f['size']}")
            continue
        if not hashes:
            continue
        sums[name] = sha256_file(p)
        want = f.get("sha256")
        if (want and sums[name] != want) or (not want and git_blob_sha1(p) != f["git_sha1"]):
            damaged.append(f"CORRUPT {name}: content does not match revision {pin['revision'][:12]}")
        elif isinstance(listed.get(name), dict) and listed[name].get("sha256") != sums[name]:
            damaged.append(f"CORRUPT manifest entry for {name}: sha256 does not match the file")
    return missing, damaged, sums


def compat_problems(root: Path, pin: dict) -> list[str]:
    """Would the existing FLUX adapter accept this folder? Uses the adapter's own completeness rule."""
    from ...backends import flux2_klein as fk
    out = []
    if pin["repo_id"] != fk.REPO_ID:
        out.append(f"the adapter loads {fk.REPO_ID}, the pin is {pin['repo_id']}")
    out += [f"the adapter reports a missing part: {m}" for m in fk.missing_components(root)]
    try:
        idx = json.loads((root / "model_index.json").read_text(encoding="utf-8"))
        if idx.get("_class_name") != pin["pipeline_class"]:
            out.append(f"model_index.json is for {idx.get('_class_name')!r}, the adapter needs {pin['pipeline_class']}")
        for comp, cls in pin["component_classes"].items():
            got = idx.get(comp)
            if not (isinstance(got, list) and len(got) == 2 and got[1] == cls):
                out.append(f"model_index.json component '{comp}' is {got!r}, expected class {cls}")
    except (OSError, ValueError, AttributeError) as e:
        out.append(f"model_index.json cannot be read: {e.__class__.__name__}")
    return out


def validate_dataset(root: Path, pin: dict | None = None) -> dict:
    """Full strict check of a prepared dataset folder (local upload folder or the Kaggle mount). Fail closed."""
    pin = pin or load_pin()
    root = Path(root)
    checks: list[dict] = []

    def add(cid: str, problems: list[str], ok_detail: str) -> None:
        checks.append({"id": cid, "status": FAIL if problems else PASS,
                       "detail": "; ".join(problems[:6]) + (f" (+{len(problems) - 6} more)" if len(problems) > 6 else "")
                       if problems else ok_detail, "problems": problems})

    manifest = None
    try:
        manifest = parse_manifest((root / DATASET_MANIFEST).read_text(encoding="utf-8"))
        add("manifest", manifest_problems(manifest, pin), f"{pin['repo_id']} @ {pin['revision']}")
    except (OSError, ValueError):
        add("manifest", [f"{DATASET_MANIFEST} is missing or unreadable: this folder was not prepared with "
                         "`python -m tellpaint_worker.remote.weights dataset`, or the upload is incomplete"], "")
    missing, damaged, _ = check_files(root, pin, manifest if isinstance(manifest, dict) else None)
    add("files_present", missing, f"all {len(pin['files'])} required files present")
    add("integrity", damaged + [f"not hashed, file absent: {len(missing)}"] * bool(missing),
        f"{len(pin['files'])} files match size and hash")
    allowed = set(pin["files"]) | {DATASET_MANIFEST, DATASET_METADATA}
    extra = [f for f in list_files(root) if f not in allowed]
    add("unexpected_files", [f"{'INCOMPLETE download artifact' if f.endswith(PARTIAL_SUFFIXES) else 'UNEXPECTED file'}: {f}"
                             for f in extra], "no extra files")
    add("adapter_compatibility", compat_problems(root, pin), f"{pin['pipeline_class']} layout accepted by the adapter")
    problems = [p for c in checks for p in c["problems"]]
    return {"ok": not problems, "repo_id": pin["repo_id"], "revision": pin["revision"], "checks": checks, "problems": problems}
