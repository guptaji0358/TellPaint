"""Runs ON the Kaggle kernel, before the job: finds the attached wheel dataset, verifies it, installs it OFFLINE into a
private target directory (never into the system site-packages), and checks torch/CUDA. Standard library (+ ``packaging``,
present in Kaggle's image) only, because it runs before anything else is importable.

    python -m tellpaint_worker.remote.deps.kernel_setup OUT_DIR SITE_DIR [--root /kaggle/input]

Prints one JSON report line. On failure writes OUT_DIR/error.json + status.json (same shape the runner uses, so the host
surfaces it as a structured ``remote_failed``) and exits 1. Never uses the network (pip --no-index) and downloads no weights.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import zipfile
from importlib import metadata
from pathlib import Path

WHEELHOUSE_MANIFEST = "wheelhouse-manifest.json"
MAX_DEPTH = 7


class SetupError(Exception):
    def __init__(self, message: str, hint: str = ""):
        super().__init__(message)
        self.message, self.hint = message, hint


def find_wheelhouse(root: Path) -> Path:
    root = Path(root)
    if root.is_dir():
        for dp, dn, fn in os.walk(root):
            if Path(dp).relative_to(root).parts.__len__() >= MAX_DEPTH:
                dn[:] = []
            if WHEELHOUSE_MANIFEST in fn:
                return Path(dp)
    raise SetupError(f"no offline wheel dataset is attached (no {WHEELHOUSE_MANIFEST} under {root})",
                     "build the wheel dataset (docs/REMOTE_GPU.md section 12) and set TELLPAINT_KAGGLE_WHEELS_DATASET=<you>/<slug>")


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def runtime_tags() -> dict:
    return {"python": f"{sys.version_info[0]}.{sys.version_info[1]}", "abi": f"cp{sys.version_info[0]}{sys.version_info[1]}"}


def verify_files(wh: Path, doc: dict) -> None:
    if doc.get("schema") != 1 or not isinstance(doc.get("files"), dict) or not doc["files"]:
        raise SetupError("wheel dataset manifest is unreadable or empty", "rebuild the wheel dataset")
    want, rt = doc.get("target", {}), runtime_tags()
    if want.get("abi") != rt["abi"]:
        raise SetupError(f"the wheel dataset was built for {want.get('abi')} but this Kaggle kernel runs Python {rt['python']} ({rt['abi']})",
                         "re-run `prepare` with target.python/abi edited in flux2_klein.manifest.json to match, then re-upload the dataset")
    missing, bad = [], []
    for fn, meta in sorted(doc["files"].items()):
        p = wh / fn
        if "/" in fn or "\\" in fn or not fn.endswith(".whl"):
            bad.append(f"{fn}: illegal file name")
        elif not p.is_file():
            missing.append(fn)
        elif _sha(p) != meta.get("sha256"):
            bad.append(f"{fn}: checksum mismatch")
        else:
            try:
                zipfile.ZipFile(p).close()
            except zipfile.BadZipFile:
                bad.append(f"{fn}: not a valid wheel")
    if missing:
        raise SetupError("wheel dataset is missing wheels: " + ", ".join(missing[:8]), "re-run `prepare` and re-upload a new dataset version")
    if bad:
        raise SetupError("wheel dataset has invalid files: " + "; ".join(bad[:5]), "re-run `prepare` and re-upload")


def check_provided(doc: dict) -> dict:
    """torch (and anything else the manifest says Kaggle provides) must exist at a compatible version."""
    from packaging.specifiers import SpecifierSet
    from packaging.version import Version
    found = {}
    for name, spec in doc.get("provided", {}).items():
        try:
            v = metadata.version(name)
        except metadata.PackageNotFoundError:
            raise SetupError(f"'{name}' is not installed in this Kaggle image and is not bundled", f"required {spec}; choose a GPU image that ships it")
        if not SpecifierSet(spec).contains(Version(v.split("+")[0]), prereleases=True):
            raise SetupError(f"Kaggle provides {name} {v}, but {spec} is required", "use a newer Kaggle image (the wheel bundle does not include torch)")
        found[name] = v
    return found


def check_cuda() -> dict:
    try:
        import torch
    except Exception as e:  # noqa: BLE001
        raise SetupError(f"torch cannot be imported: {e}", "the Kaggle image's torch is broken or missing")
    if not torch.cuda.is_available():
        raise SetupError("torch sees no CUDA GPU", "enable a GPU accelerator on the kernel (enable_gpu) and check quota")
    cap = torch.cuda.get_device_capability(0)
    arch = f"sm_{cap[0]}{cap[1]}"
    archs = torch.cuda.get_arch_list()
    if archs and arch not in archs and not any(a.startswith("compute_") for a in archs):
        raise SetupError(f"this torch build ({torch.__version__}, CUDA {torch.version.cuda}) has no kernels for {arch}; it supports {archs}",
                         "request a T4 (sm_75) accelerator or use a torch build that supports this GPU")
    return {"torch": torch.__version__, "cuda": torch.version.cuda, "gpu": torch.cuda.get_device_name(0), "arch": arch,
            "vram_gib": round(torch.cuda.get_device_properties(0).total_memory / 2**30, 1)}


def install(wh: Path, doc: dict, site: Path, runner=subprocess.run) -> list[str]:
    from packaging.version import Version
    todo = []
    for fn, meta in sorted(doc["files"].items()):
        try:
            if Version(metadata.version(meta["name"])) == Version(meta["version"]):
                continue  # already exactly this version in the image
        except metadata.PackageNotFoundError:
            pass
        todo.append(f"{meta['name']}=={meta['version']}")
    if todo:
        site.mkdir(parents=True, exist_ok=True)
        env = {**os.environ, "PIP_NO_INDEX": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1"}
        p = runner([sys.executable, "-m", "pip", "install", "--no-index", "--no-deps", "--no-cache-dir", "--find-links", str(wh),
                    "--target", str(site), "--quiet", *todo], capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL)
        if p.returncode != 0:
            raise SetupError("offline pip install failed: " + ((p.stderr or p.stdout or "")[-500:]),
                             "a wheel does not match this kernel's Python/platform; rebuild the dataset for the right target")
    return todo


def check_imports(site: Path, packages: list[str], timeout: float | None = None) -> dict:
    """Import-level proof in a fresh interpreter with the target dir first on the path."""
    code = ("import importlib, json, sys\nout = {}\nfor m in sys.argv[1:]:\n    mod = importlib.import_module(m)\n"
            "    out[m] = getattr(mod, '__version__', '?')\nprint(json.dumps(out))\n")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(site), os.environ.get("PYTHONPATH", "")])), "HF_HUB_OFFLINE": "1"}
    p = subprocess.run([sys.executable, "-c", code, *packages], capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL,
                       timeout=timeout)
    if p.returncode != 0:
        tail = (p.stderr or "").strip().splitlines()[-1:] or ["unknown import error"]
        raise SetupError(f"required packages do not import after offline install: {tail[0]}",
                         "a dependency is missing or incompatible; run `python -m tellpaint_worker.remote.deps verify` on the dev machine")
    return json.loads(p.stdout.strip().splitlines()[-1])


def setup(root: Path, site: Path, with_cuda: bool = True) -> dict:
    wh = find_wheelhouse(root)
    doc = json.loads((wh / WHEELHOUSE_MANIFEST).read_text(encoding="utf-8"))
    verify_files(wh, doc)
    report = {"wheelhouse": str(wh), "provided": check_provided(doc)}
    report["installed"] = install(wh, doc, site)
    report["imports"] = check_imports(site, ["diffusers", "transformers", "accelerate", "safetensors"])
    if with_cuda:
        report["cuda"] = check_cuda()
    return report


def main(argv: list[str]) -> int:
    out, site = Path(argv[1]), Path(argv[2])
    root = Path(argv[argv.index("--root") + 1]) if "--root" in argv else Path("/kaggle/input")
    out.mkdir(parents=True, exist_ok=True)
    try:
        rep = setup(root, site)
        (out / "deps.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
        print(json.dumps(rep))
        return 0
    except SetupError as e:
        err = {"code": "backend_unavailable", "message": "offline dependency setup failed: " + e.message, "hint": e.hint}
        (out / "error.json").write_text(json.dumps(err), encoding="utf-8")
        (out / "status.json").write_text(json.dumps(
            {"state": "failed", **({"run_id": os.environ["TELLPAINT_RUN_ID"]} if os.environ.get("TELLPAINT_RUN_ID") else {})}),
            encoding="utf-8")
        files = {p.name: _sha(p) for p in sorted(out.iterdir()) if p.is_file() and p.name != "manifest.json"}
        (out / "manifest.json").write_text(json.dumps({"schema": 1, "files": files}, indent=1, sort_keys=True), encoding="utf-8")
        print(json.dumps(err), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
