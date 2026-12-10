"""Host-side METADATA validation of the uploaded weights dataset. Read-only Kaggle CLI calls; no kernel, no GPU.

It can see: status/access, owner, slug and privacy flag, the file list with sizes, and the (small) manifest it downloads.
It CANNOT see file contents, so it never reports the model as ready: the weights are hashed by the GPU preflight, on the
mount. Fail closed: anything Kaggle does not state clearly counts as a failure.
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

CHECKS = ("config", "access", "identity", "private", "file_list", "structure", "manifest", "files_match",
          "adapter_compatibility")
_PROVIDER_ERRORS = (ProviderAuthError, ProviderQuotaError, TransientProviderError, JobGone, TellPaintError, OSError)
MIN_DIFFUSERS = (0, 37)   # first release with Flux2KleinPipeline
MAX_MANIFEST_BYTES = 65536   # the real one is a few kB; never download something large under that name
LEGACY_MANIFEST = "astroforge-model-manifest.json"   # name written before the project was renamed
_ARCHIVES = (".zip", ".tar", ".gz", ".7z")
_REBUILD = ("rebuild the folder with `python -m tellpaint_worker.remote.weights dataset` and upload it as a new version "
            "(docs/REMOTE_GPU.md section 17)")


class _Stop(Exception):
    pass


class ListingError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def parse_listing(text: str) -> dict[str, int]:
    """``kaggle datasets files --csv`` output -> {name: bytes}. Anything unrecognised fails."""
    lines = text.splitlines()
    if any(ln.startswith("Next Page Token") for ln in lines):
        raise ListingError("listing_paginated", "the file list is paginated: the dataset holds far more files than the model has")
    try:
        start = next(i for i, ln in enumerate(lines) if ln.startswith("name,"))
    except StopIteration:
        raise ListingError("listing_unreadable", "unrecognised file list output: " + text[:200])
    head = next(csv.reader([lines[start]]))
    if "size" not in head:
        raise ListingError("listing_unreadable", f"the file list has no 'size' column: {head}")
    files: dict[str, int] = {}
    for row in csv.reader(lines[start + 1:]):
        if not row or row[0].startswith("Warning"):   # CLI notices from stderr; Windows CLI blank lines read as empty rows
            continue
        if len(row) != len(head):
            raise ListingError("listing_unreadable", f"unrecognised line in the file list: {','.join(row)[:100]!r}")
        name, size = row[0], row[head.index("size")]
        if not size.isdecimal():
            raise ListingError("listing_unreadable", f"unrecognised size {size!r} in the file list")
        if name in files:
            raise ListingError("duplicate_files", f"DUPLICATE file in the dataset list: {name}")
        files[name] = int(size)
    return files


def structure_problems(listing: dict[str, int], pin: dict) -> list[str]:
    """Is the dataset laid out as <root>/<component>/<file>? Names only; sizes are compared elsewhere."""
    names = set(listing)
    out = [f"UNSAFE path: {n!r}" for n in sorted(names) if "\\" in n or {"", ".", ".."} & set(n.split("/"))]
    out += [f"archive not unpacked by Kaggle: {n}" for n in sorted(names - set(pin["files"])) if n.lower().endswith(_ARCHIVES)]
    absent = [n for n in pin["files"] if n not in names]
    for n in absent:
        nested = next((m for m in sorted(names) if m.endswith("/" + n)), None)
        if nested:
            out.append(f"NESTED: {n} is at {nested}; upload the contents of the folder, not the folder itself")
        elif "/" in n and n.rsplit("/", 1)[1] in names - set(pin["files"]):
            out.append(f"FLATTENED: {n} is at the top level; the component folders were lost in the upload")
    for comp in sorted({n.split("/")[0] for n in pin["files"] if "/" in n}):
        if not any(m.startswith(comp + "/") for m in names):
            out.append(f"MISSING folder: {comp}/")
    return out


def _info(meta) -> dict:
    """The CLI writes {"info": {...}}; older versions wrote the object directly or JSON-encoded twice."""
    for _ in range(3):
        if isinstance(meta, str):
            meta = json.loads(meta)
        elif isinstance(meta, dict) and isinstance(meta.get("info"), (dict, str)):
            meta = meta["info"]
    return meta if isinstance(meta, dict) else {}


def _first(info: dict, *keys):
    return next((info[k] for k in keys if k in info), None)


def _classify(e: Exception) -> tuple[str, str]:
    """(code, what to do) for a failed Kaggle call."""
    text = str(e).lower()
    if isinstance(e, ProviderQuotaError):
        return "rate_limited", "Kaggle refused the request for now; wait and run the command again"
    if "timed out" in text:
        return "timeout", "check the connection and run the command again"
    if "401" in text or "unauthori" in text or "authentication required" in text:
        return "auth_failed", "log in again with `kaggle auth login`"
    if isinstance(e, (ProviderAuthError, JobGone)):
        return "not_found_or_forbidden", (
            "Kaggle answers the same way for a dataset that does not exist and one this account may not see: run "
            "`kaggle datasets list -m` and compare the owner/slug, and check the upload finished")
    return "cli_error", "run the same `kaggle` command by hand to see why it fails"


def inspect(prov, pin: dict | None = None) -> dict:
    pin = pin or core.load_pin()
    ref = prov.cfg.kaggle_weights_dataset
    checks: list[dict] = []

    def add(cid: str, status: str, detail: str, code: str = "", hint: str = "") -> None:
        checks.append({"id": cid, "status": status, "required": True, "detail": redact(detail)[:600],
                       **({"code": code, "hint": hint} if status == FAIL else {})})

    def stop(cid: str, detail: str, code: str, hint: str):
        add(cid, FAIL, detail, code, hint)
        raise _Stop

    def judge(cid: str, problems: list[str], ok_detail: str, code: str, hint: str) -> None:
        shown = "; ".join(problems[:6]) + (f" (+{len(problems) - 6} more)" if len(problems) > 6 else "")
        add(cid, FAIL if problems else PASS, shown or ok_detail, code, hint)

    try:
        _checks(prov, pin, ref, add, stop, judge)
    except _Stop:
        done = {c["id"] for c in checks}
        for cid in CHECKS:
            if cid not in done:
                add(cid, SKIP, "not run: an earlier check failed")
    failed = [f"{c['id']}: {c['detail']}" for c in checks if c["status"] != PASS]
    return {"result": "failed" if failed else "metadata_ok", "metadata_valid": not failed, "dataset": ref,
            "repo_id": pin["repo_id"], "required_revision": pin["revision"], "checks": checks, "blockers": failed,
            "content_validation": "not_performed", "content_verified": False, "model_ready": False,
            "gpu_job_started": False,
            "not_checked": "file contents are not hashed from here; the GPU preflight hashes every file on the mounted dataset"}


def _checks(prov, pin: dict, ref: str, add, stop, judge) -> None:
    # 1. configuration: no Kaggle call until it is sound
    example = f'$env:TELLPAINT_KAGGLE_WEIGHTS_DATASET = "<your-kaggle-username>/{core.DEFAULT_SLUG}"'
    if not ref:
        stop("config", "TELLPAINT_KAGGLE_WEIGHTS_DATASET is not set", "not_configured", f"set it: {example}")
    why = core.ref_problem(ref, prov.cfg.kaggle_wheels_dataset)
    if why:
        stop("config", why, "invalid_reference", f"set it to the weights dataset only: {example}")
    ok, why = prov._check_account()
    if not ok:
        stop("config", why, "no_account", "set TELLPAINT_KAGGLE_USERNAME and log in with `kaggle auth login`")
    owner, slug = ref.split("/")
    if owner.lower() != prov.cfg.kaggle_username.lower():
        stop("config", f"dataset owner {owner!r} is not the configured account {prov.cfg.kaggle_username!r}",
             "wrong_owner", "use a private dataset owned by your own account")
    add("config", PASS, ref)

    with tempfile.TemporaryDirectory(prefix="af-weights-check-") as td:
        tmp = Path(td)
        # 2. availability and access
        try:
            status = prov._call(["datasets", "status", ref])
        except _PROVIDER_ERRORS as e:
            stop("access", f"dataset unavailable or not accessible to this account: {e}", *_classify(e))
        if "ready" not in [ln.strip().lower() for ln in status.splitlines()]:
            stop("access", f"dataset status is {status.strip()[:100]!r}, not 'ready'", "not_ready",
                 "wait until Kaggle finishes processing the upload, or upload it again if processing failed")
        add("access", PASS, "status ready")

        # 3 + 4. identity, owner and privacy, from the metadata Kaggle holds
        info, code, hint, problem = {}, "metadata_unavailable", "run `kaggle datasets metadata` by hand", ""
        try:
            prov._call(["datasets", "metadata", ref, "-p", str(tmp / "meta")])
            info = _info(json.loads((tmp / "meta" / core.DATASET_METADATA).read_text(encoding="utf-8")))
        except _PROVIDER_ERRORS as e:
            problem, (code, hint) = f"metadata not available: {e}", _classify(e)
        except ValueError:
            problem = "metadata is not readable JSON"
        got_owner, got_slug = _first(info, "ownerUser", "owner_user"), _first(info, "datasetSlug", "dataset_slug")
        if not (isinstance(got_owner, str) and isinstance(got_slug, str)):
            add("identity", FAIL, problem or "Kaggle's metadata does not name the owner and slug", code, hint)
        elif (got_owner.lower(), got_slug.lower()) != (owner.lower(), slug.lower()):
            add("identity", FAIL, f"Kaggle describes {got_owner}/{got_slug}, not {ref}", "identity_mismatch",
                "check TELLPAINT_KAGGLE_WEIGHTS_DATASET against the dataset page")
        else:
            add("identity", PASS, f"owner {got_owner}, slug {got_slug}")
        private = _first(info, "isPrivate", "is_private")
        if private is True:
            add("private", PASS, "dataset is private")
        elif private is False:
            add("private", FAIL, "the dataset is PUBLIC", "public_dataset", "make it private on the dataset's settings page")
        else:
            add("private", FAIL, problem or "Kaggle's metadata does not say whether it is private",
                code if problem else "privacy_unknown", hint)

        # 5. file list
        try:
            listing = parse_listing(prov._call(["datasets", "files", ref, "--csv", "--page-size", "200"]))
        except ListingError as e:
            stop("file_list", str(e), e.code, "compare with `kaggle datasets files` and the dataset page")
        except _PROVIDER_ERRORS as e:
            stop("file_list", str(e), *_classify(e))
        add("file_list", PASS, f"{len(listing)} files listed")

        # 6. directory layout
        judge("structure", structure_problems(listing, pin), "component folders as expected", "bad_structure", _REBUILD)

        # 7. manifest: the only file ever downloaded, and only after its listed size looks like a manifest
        _manifest(prov, pin, ref, listing, tmp / "m", add, judge)

        # 8. listing against the pinned revision
        sizes = {n: f["size"] for n, f in pin["files"].items()}
        bad = [f"MISSING [{pin['files'][n]['component']}] {n}" for n in sizes if n not in listing]
        bad += [f"INCOMPLETE or CORRUPT {n}: {listing[n]} bytes, expected {s}" for n, s in sizes.items()
                if n in listing and listing[n] != s]
        bad += [f"UNEXPECTED file: {n}" for n in sorted(set(listing) - set(sizes) - {core.DATASET_MANIFEST})]
        judge("files_match", bad, f"all {len(sizes)} required files with the expected sizes, nothing else",
              "files_mismatch", _REBUILD)

    # 9. adapter compatibility, from the pin and the locked wheels (the file layout itself is checked on the kernel)
    from ...backends import flux2_klein as fk
    locked = load_wheel_lock().by_name().get("diffusers", {}).get("version", "")
    ok = pin["repo_id"] == fk.REPO_ID and tuple(int(x) for x in locked.split(".")[:2] if x.isdigit()) >= MIN_DIFFUSERS
    add("adapter_compatibility", PASS if ok else FAIL,
        f"pin {pin['repo_id']}, adapter {fk.REPO_ID}, locked diffusers {locked or 'none'} (needs >= 0.37)",
        "adapter_incompatible", "the pin, the adapter and the wheel lock must agree")


def _manifest(prov, pin: dict, ref: str, listing: dict, dest: Path, add, judge) -> None:
    name = core.DATASET_MANIFEST
    if name not in listing:
        if LEGACY_MANIFEST in listing:
            add("manifest", FAIL, f"the dataset has {LEGACY_MANIFEST}, not {name}: it was built before the rename to TellPaint",
                "legacy_manifest", _REBUILD)
        else:
            add("manifest", FAIL, f"{name} is not in the dataset", "manifest_missing", _REBUILD)
        return
    if not 0 < listing[name] <= MAX_MANIFEST_BYTES:
        add("manifest", FAIL, f"{name} is listed with {listing[name]} bytes; not downloaded", "manifest_malformed", _REBUILD)
        return
    try:
        prov._call(["datasets", "download", ref, "-f", name, "-p", str(dest), "-o", "-q", "--unzip"])
        data = (dest / name).read_bytes()
    except _PROVIDER_ERRORS as e:
        add("manifest", FAIL, f"manifest not available: {e}", *_classify(e))
        return
    if len(data) != listing[name]:
        add("manifest", FAIL, f"downloaded manifest has {len(data)} bytes, the file list says {listing[name]}",
            "manifest_mismatch", "the dataset may have changed during the check; run it again")
        return
    try:
        doc = core.parse_manifest(data.decode("utf-8"))
        problems = core.manifest_problems(doc, pin)
    except (ValueError, RecursionError) as e:
        add("manifest", FAIL, f"{name} is not valid JSON: {e}", "manifest_malformed", _REBUILD)
        return
    unpinned = sum(1 for f in pin["files"].values() if not f.get("sha256"))
    judge("manifest", problems, f"schema 1, {pin['repo_id']} @ {pin['revision']}; its sha256 of {unpinned} small files "
          "cannot be checked from here", "manifest_mismatch", _REBUILD)
