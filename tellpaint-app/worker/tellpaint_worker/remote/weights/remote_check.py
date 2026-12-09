"""Host-side check of the uploaded weights dataset. Read-only Kaggle CLI calls; starts no kernel and uses no GPU.

It can see: status/access, the privacy flag, the file list with sizes, and the (small) manifest it downloads. It CANNOT
see file contents, so it never reports the model as ready: the weights are hashed by the GPU preflight, on the mount.
"""
from __future__ import annotations

import csv
import json
import tempfile
from pathlib import Path

from ...errors import TellPaintError
from ..config import redact
from ..deps.core import load_manifest as load_wheel_lock
from ..provider import JobGone, ProviderAuthError, ProviderQuotaError, TransientProviderError
from . import core
from .core import FAIL, PASS, SKIP

CHECKS = ("config", "access", "private", "file_list", "manifest", "files_match", "adapter_compatibility")
_PROVIDER_ERRORS = (ProviderAuthError, ProviderQuotaError, TransientProviderError, JobGone, TellPaintError, OSError)
MIN_DIFFUSERS = (0, 37)   # first release with Flux2KleinPipeline


class _Stop(Exception):
    pass


def parse_listing(text: str) -> dict[str, int]:
    """``kaggle datasets files --csv`` output -> {name: bytes}. Anything unrecognised fails."""
    lines = text.splitlines()
    if any(ln.startswith("Next Page Token") for ln in lines):
        raise ValueError("the file list is paginated: the dataset holds far more files than the model has")
    try:
        start = next(i for i, ln in enumerate(lines) if ln.startswith("name,"))
    except StopIteration:
        raise ValueError("unrecognised file list output: " + text[:200])
    head = lines[start].split(",")
    files = {}
    for row in csv.reader(lines[start + 1:]):
        if not row:
            continue   # on Windows the CLI ends lines with \r\r\n, which reads back as blank lines
        if len(row) != len(head):
            break   # trailing CLI notices
        size = row[head.index("size")] if "size" in head else ""
        if not size.isdigit():
            raise ValueError(f"unrecognised size {size!r} in the file list")
        files[row[0]] = int(size)
    return files


def _privacy(meta) -> bool | None:
    for _ in range(3):   # the CLI may write the info object directly, JSON-encoded twice, or nested
        if isinstance(meta, str):
            meta = json.loads(meta)
        elif isinstance(meta, dict) and isinstance(meta.get("info"), (dict, str)):
            meta = meta["info"]
    if isinstance(meta, dict):
        for key in ("isPrivate", "is_private"):
            if isinstance(meta.get(key), bool):
                return meta[key]
    return None


def inspect(prov, pin: dict | None = None) -> dict:
    pin = pin or core.load_pin()
    ref = prov.cfg.kaggle_weights_dataset
    checks: list[dict] = []

    def add(cid: str, status: str, detail: str, required: bool = True) -> None:
        checks.append({"id": cid, "status": status, "required": required, "detail": redact(detail)[:600]})

    def stop(cid: str, detail: str):
        add(cid, FAIL, detail)
        raise _Stop

    try:
        # 1. configuration
        why = "TELLPAINT_KAGGLE_WEIGHTS_DATASET is not set" if not ref else core.ref_problem(ref, prov.cfg.kaggle_wheels_dataset)
        if not why:
            ok, account = prov._check_account()
            why = "" if ok else account
        if why:
            stop("config", why)
        add("config", PASS, ref)
        with tempfile.TemporaryDirectory(prefix="af-weights-check-") as td:
            tmp = Path(td)
            # 2. availability and access
            try:
                status = prov._call(["datasets", "status", ref]).strip().lower()
            except _PROVIDER_ERRORS as e:
                stop("access", f"dataset unavailable or not accessible to this account: {e}")
            if "ready" not in status.split():
                stop("access", f"dataset status is {status[:100]!r}, not 'ready'")
            add("access", PASS, "status ready")
            # 3. privacy
            try:
                prov._call(["datasets", "metadata", ref, "-p", str(tmp / "meta")])
                private = _privacy(json.loads((tmp / "meta" / core.DATASET_METADATA).read_text(encoding="utf-8")))
            except (*_PROVIDER_ERRORS, ValueError):
                private = None
            if private is False:
                add("private", FAIL, "the dataset is PUBLIC: make it private on Kaggle")
            elif private:
                add("private", PASS, "dataset is private")
            else:
                add("private", SKIP, "Kaggle's metadata did not say; confirm 'Private' on the dataset page yourself", False)
            # 4. file list
            try:
                listing = parse_listing(prov._call(["datasets", "files", ref, "--csv", "--page-size", "200"]))
            except (*_PROVIDER_ERRORS, ValueError) as e:
                stop("file_list", str(e))
            add("file_list", PASS, f"{len(listing)} files listed")
            # 5. manifest (the only file downloaded)
            try:
                if core.DATASET_MANIFEST not in listing:
                    raise ValueError(f"{core.DATASET_MANIFEST} is not in the dataset")
                prov._call(["datasets", "download", ref, "-f", core.DATASET_MANIFEST, "-p", str(tmp / "m"), "-o", "-q", "--unzip"])
                doc = json.loads((tmp / "m" / core.DATASET_MANIFEST).read_text(encoding="utf-8"))
            except (*_PROVIDER_ERRORS, ValueError) as e:
                stop("manifest", f"manifest not available: {e}")
            problems = core.manifest_problems(doc, pin)
            add("manifest", FAIL if problems else PASS, "; ".join(problems[:5]) or f"revision {pin['revision']}")
            # 6. listing against the pinned revision
            sizes = {n: f["size"] for n, f in pin["files"].items()}
            bad = [f"MISSING [{pin['files'][n]['component']}] {n}" for n in sizes if n not in listing]
            bad += [f"INCOMPLETE or CORRUPT {n}: {listing[n]} bytes, expected {s}" for n, s in sizes.items()
                    if n in listing and listing[n] != s]
            bad += [f"UNEXPECTED file: {n}" for n in sorted(set(listing) - set(sizes) - {core.DATASET_MANIFEST})]
            add("files_match", FAIL if bad else PASS, "; ".join(bad[:6]) + (f" (+{len(bad) - 6} more)" if len(bad) > 6 else "")
                if bad else f"all {len(sizes)} required files with the expected sizes, nothing else")
        # 7. adapter compatibility, from the pin and the locked wheels (the file layout itself is checked on the kernel)
        from ...backends import flux2_klein as fk
        locked = load_wheel_lock().by_name().get("diffusers", {}).get("version", "")
        ok = pin["repo_id"] == fk.REPO_ID and tuple(int(x) for x in locked.split(".")[:2] if x.isdigit()) >= MIN_DIFFUSERS
        add("adapter_compatibility", PASS if ok else FAIL,
            f"pin {pin['repo_id']}, adapter {fk.REPO_ID}, locked diffusers {locked or 'none'} (needs >= 0.37)")
    except _Stop:
        done = {c["id"] for c in checks}
        for cid in CHECKS:
            if cid not in done:
                add(cid, SKIP, "not run: an earlier check failed")
    failed = [f"{c['id']}: {c['detail']}" for c in checks if c["required"] and c["status"] != PASS]
    return {"result": "failed" if failed else "metadata_ok", "dataset": ref, "repo_id": pin["repo_id"],
            "required_revision": pin["revision"], "checks": checks, "blockers": failed,
            "content_verified": False, "model_ready": False, "gpu_job_started": False,
            "not_checked": "file contents are not hashed from here; the GPU preflight hashes every file on the mounted dataset"}
