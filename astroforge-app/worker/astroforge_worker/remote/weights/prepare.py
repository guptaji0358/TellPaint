"""Host side: check a snapshot the USER downloaded and build the upload folder. No network, no downloads, no uploads."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from . import core
from .core import WeightsError


def download_command(pin: dict, dest: str = "<SOURCE_DIR>") -> str:
    """The command the USER may choose to run; this program never runs it."""
    patterns = [n for n in pin["files"] if "/" not in n] + [f"{c}/*" for c in sorted(pin["component_classes"])]
    include = " ".join(f'--include "{x}"' for x in patterns)   # `hf` takes one pattern per --include
    return f'hf download {pin["repo_id"]} --revision {pin["revision"]} {include} --local-dir "{dest}"'


def plan(pin: dict, where: Path) -> dict:
    total = sum(f["size"] for f in pin["files"].values())
    comps: dict[str, list] = {}
    for name, f in pin["files"].items():
        comps.setdefault(f["component"], []).append(name)
    probe = Path(where).resolve()
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    return {"repo_id": pin["repo_id"], "revision": pin["revision"], "pipeline_class": pin["pipeline_class"],
            "components": comps, "files": len(pin["files"]), "total_bytes": total, "total_gib": round(total / 2**30, 2),
            "free_gib_at": {"path": str(probe), "gib": round(shutil.disk_usage(probe).free / 2**30, 1)},
            "excluded_upstream_files": pin.get("excluded_upstream_files", []),
            "download_command_you_may_run": download_command(pin)}


def check_source(src: Path, pin: dict) -> dict:
    """Verify the pinned files in a downloaded snapshot. Extra files are fine here: they are not copied."""
    src = Path(src)
    if not src.is_dir():
        raise WeightsError(f"{src} is not a directory", "pass the folder you downloaded the snapshot into")
    missing, damaged, sums = core.check_files(src, pin)
    problems = missing + damaged
    ignored = [f for f in core.list_files(src) if f not in pin["files"] and not f.startswith(".cache/")]
    return {"ok": not problems, "problems": problems, "ignored_extra_files": ignored, "sha256": sums}


def build_dataset_dir(src: Path, dest: Path, owner: str, slug: str, pin: dict, wheels_ref: str = "") -> dict:
    """Create the folder for ``kaggle datasets create -p DIR -r zip``: pinned files, manifest and metadata ONLY.

    Files are hard-linked when possible (no extra disk space), otherwise copied."""
    ref = f"{owner}/{slug}"
    why = core.ref_problem(ref, wheels_ref)
    if why or not 6 <= len(slug) <= 50:
        raise WeightsError(why or f"slug '{slug}' must be 6 to 50 characters (it is also the title)")
    src, dest = Path(src).resolve(), Path(dest).resolve()
    if dest == src or src in dest.parents or dest in src.parents:
        raise WeightsError("the output folder and the source folder must not contain each other")
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
        raise WeightsError(f"{dest} is not empty", "choose a new, empty directory")
    checked = check_source(src, pin)
    if not checked["ok"]:
        raise WeightsError(f"{len(checked['problems'])} problem(s) in {src}: " + "; ".join(checked["problems"][:6]),
                           "finish or repeat the download of those files, then run check-source again")
    dest.mkdir(parents=True, exist_ok=True)
    linked = 0
    total = sum(f["size"] for f in pin["files"].values())
    for name, f in pin["files"].items():
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        real = (src / name).resolve()   # Hugging Face cache snapshots are symlinks
        try:
            os.link(real, target)
            linked += 1
        except OSError:
            if shutil.disk_usage(dest).free < f["size"]:
                raise WeightsError(f"not enough free space on the drive of {dest} to copy {name}",
                                   f"put the output on the source drive (hard links) or free {total / 2**30:.1f} GiB")
            shutil.copyfile(real, target)
    (dest / core.DATASET_MANIFEST).write_bytes(core.dump_manifest(core.build_manifest(pin, checked["sha256"])))
    (dest / core.DATASET_METADATA).write_text(
        '{\n "title": "%s",\n "id": "%s",\n "licenses": [{"name": "apache-2.0"}]\n}\n' % (slug, ref), encoding="utf-8")
    result = core.validate_dataset(dest, pin)
    if not result["ok"]:
        raise WeightsError("the built folder failed verification: " + "; ".join(result["problems"][:6]),
                           f"delete {dest} and build again")
    return {"dir": str(dest), "dataset": ref, "files": len(pin["files"]), "hard_linked": linked,
            "total_gib": round(total / 2**30, 2), "ignored_extra_files": checked["ignored_extra_files"]}
