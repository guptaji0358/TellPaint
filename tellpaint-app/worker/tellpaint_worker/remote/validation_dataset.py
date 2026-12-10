"""Dataset section of the GPU validation: locate the mounted weights and hash every file against the pin.

The pin shipped with this worker source is the only trust anchor; the dataset's own manifest is checked against it.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from .deps import kernel_setup as ks
from .validation_report import FAILED, NOT_PERFORMED, PASSED
from .weights import core

CHUNK = 1 << 22


class Deadline(Exception):
    """The configured time budget is spent."""


def sha256_deadline(path: Path, check_time) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK):
            check_time()
            h.update(chunk)
    return h.hexdigest()


def locate(root: Path) -> list[Path]:
    """Every folder under ``root`` that looks like a model dataset (manifest or model_index.json)."""
    found = []
    for dp, dn, fn in os.walk(root):
        dn.sort()
        if len(Path(dp).relative_to(root).parts) >= ks.MAX_DEPTH:
            dn[:] = []
        if core.DATASET_MANIFEST in fn or "model_index.json" in fn:
            found.append(Path(dp))
            dn[:] = []   # component folders belong to this dataset
    return found


def _show(problems: list[str]) -> str:
    return "; ".join(problems[:6]) + (f" (+{len(problems) - 6} more)" if len(problems) > 6 else "")


def check_dataset(root: Path, pin: dict, add, info: dict, files: list, check_time, progress) -> Path | None:
    """Fills ``info`` (identity, counts) and ``files`` (one record per expected file). Returns the dataset folder."""
    info.update(repo_id=pin["repo_id"], revision=pin["revision"], expected_file_count=len(pin["files"]),
                expected_bytes=sum(f["size"] for f in pin["files"].values()), path=None,
                discovered_file_count=0, verified_file_count=0, manifest_revision=None)
    files += [{"name": n, "component": f["component"], "expected_size": f["size"], "expected_sha256": f.get("sha256"),
               "size": None, "sha256": None, "size_ok": None, "sha256_ok": None, "status": NOT_PERFORMED}
              for n, f in pin["files"].items()]

    def judge(cid: str, problems: list[str], ok: str) -> None:
        add(cid, FAILED if problems else PASSED, _show(problems) or ok)

    found = locate(root)
    if not found:
        add("dataset_located", FAILED, f"no model dataset under {root} (no {core.DATASET_MANIFEST} or model_index.json); "
                                       "attach the private weights dataset")
        return None
    folder = found[0]
    info["path"] = str(folder)
    judge("dataset_located", [] if len(found) == 1 else
          [f"{len(found)} model folders are mounted, so it is ambiguous which is used: {[str(p) for p in found]}"],
          str(folder))

    present = core.list_files(folder)
    data_files = [n for n in present if n not in (core.DATASET_MANIFEST, core.DATASET_METADATA)]
    info["discovered_file_count"] = len(data_files)
    folders = {n.split("/")[0] for n in pin["files"] if "/" in n}
    judge("directory_structure", [f"MISSING folder: {c}/" for c in sorted(folders) if not (folder / c).is_dir()],
          f"component folders present: {', '.join(sorted(folders))}")

    manifest = None
    try:
        manifest = core.parse_manifest((folder / core.DATASET_MANIFEST).read_text(encoding="utf-8"))
        info["manifest_revision"] = manifest.get("revision") if isinstance(manifest, dict) else None
        judge("model_manifest", core.manifest_problems(manifest, pin),
              f"agrees with the pin: {pin['repo_id']} @ {pin['revision']}")
    except (OSError, ValueError, RecursionError) as e:
        add("model_manifest", FAILED, f"{core.DATASET_MANIFEST} is missing or unreadable: {e}")

    missing = [n for n in pin["files"] if not (folder / n).is_file()]
    extra = [n for n in data_files if n not in pin["files"]]
    judge("file_inventory", [f"MISSING {n}" for n in missing] + [f"UNEXPECTED {n}" for n in extra],
          f"exactly the {len(pin['files'])} expected files")

    listed = manifest.get("files") if isinstance(manifest, dict) else None
    listed = listed if isinstance(listed, dict) else {}
    bad_size, bad_hash, unpinned = [], [], []
    for i, rec in enumerate(files, 1):
        name, path = rec["name"], folder / rec["name"]
        check_time()
        if not path.is_file():
            rec.update(status=FAILED, error="missing")
            bad_hash.append(f"{name}: missing")
            continue
        try:
            rec["size"] = path.stat().st_size
            progress(f"hashing {i}/{len(files)} {name} ({rec['size']} bytes)")
            rec["sha256"] = sha256_deadline(path, check_time)
        except OSError as e:
            rec.update(status=FAILED, error=f"unreadable: {e}")
            bad_hash.append(f"{name}: unreadable ({e})")
            continue
        rec["size_ok"] = rec["size"] == rec["expected_size"]
        if not rec["size_ok"]:
            bad_size.append(f"{name}: {rec['size']} bytes, expected {rec['expected_size']}")
        if not rec["expected_sha256"]:
            unpinned.append(name)  # no trusted sha256: never counted as verified
            rec["sha256_ok"] = False
        else:
            rec["sha256_ok"] = rec["sha256"] == rec["expected_sha256"]
        entry = listed.get(name)
        rec["manifest_sha256_ok"] = isinstance(entry, dict) and entry.get("sha256") == rec["sha256"]
        ok = rec["size_ok"] and rec["sha256_ok"] and rec["manifest_sha256_ok"]
        rec["status"] = PASSED if ok else FAILED
        if not rec["sha256_ok"]:
            bad_hash.append(f"{name}: no pinned sha256" if name in unpinned else f"{name}: sha256 does not match the pin")
        elif not rec["manifest_sha256_ok"]:
            bad_hash.append(f"{name}: sha256 differs from the dataset manifest")
        progress(f"  {rec['status']}: {name}")
    info["verified_file_count"] = sum(r["status"] == PASSED for r in files)

    # duplicates: the same content or a case-variant name; an extra file is hashed only if it could be a copy
    seen: dict[str, str] = {r["sha256"]: r["name"] for r in files if r["sha256"]}
    dups = []
    if len(seen) < sum(1 for r in files if r["sha256"]):
        for r in files:
            if r["sha256"] and seen[r["sha256"]] != r["name"]:
                dups.append(f"{r['name']} has the same content as {seen[r['sha256']]}")
    sizes = {f["size"] for f in pin["files"].values()}
    for n in extra:
        if (folder / n).stat().st_size in sizes:
            digest = sha256_deadline(folder / n, check_time)
            if digest in seen:
                dups.append(f"{n} is a copy of {seen[digest]}")
    lower: dict[str, str] = {}
    for n in present:
        if lower.setdefault(n.lower(), n) != n:
            dups.append(f"names differ only in case: {lower[n.lower()]} and {n}")
    judge("duplicate_files", dups, "no duplicate content or names")

    judge("file_sizes", bad_size + [f"{n}: missing" for n in missing], f"all {len(files)} sizes as pinned")
    judge("file_sha256", bad_hash, f"{info['verified_file_count']}/{len(files)} files match the pinned sha256 "
                                   "and the dataset manifest")
    return folder
