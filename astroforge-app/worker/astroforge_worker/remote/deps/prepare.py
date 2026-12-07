"""Host-side tooling: lock (metadata only), prepare (download+verify wheels), offline-install simulation, bundle dir.

All pip calls go through an injectable runner (tests use fakes). Nothing is installed globally: pip is only used with
``--dry-run``/``--target``/``download -d`` into directories we create. Model weights are never touched.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable

from .core import (WHEELHOUSE_MANIFEST, DepsError, Manifest, _packaging, check_closure, inspect_wheel, norm, sha256_file,
                   verify_wheelhouse)

Runner = Callable[[list[str]], "subprocess.CompletedProcess"]


def _pip_runner(args: list[str]):
    return subprocess.run([sys.executable, "-m", "pip", *args], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                          timeout=1800)


def target_flags(target: dict) -> list[str]:
    f = ["--only-binary=:all:", "--python-version", target["python"], "--implementation", target["implementation"],
         "--abi", target["abi"]]
    for p in target["platforms"]:
        f += ["--platform", p]
    return f


def lock_from_report(report: dict, manifest: Manifest) -> list[dict]:
    """Closure of manifest.requirements from a pip --report, pruned at 'provided' packages (torch etc.)."""
    req_m, _s, _u, _v = _packaging()
    items = {norm(i["metadata"]["name"]): i for i in report.get("install", [])}
    provided = {norm(k) for k in manifest.provided}
    py = manifest.target["python"]
    env = {"python_version": py, "python_full_version": py + ".0", "sys_platform": "linux", "platform_system": "Linux",
           "platform_machine": "x86_64", "os_name": "posix", "implementation_name": "cpython",
           "platform_python_implementation": "CPython", "extra": ""}
    todo = [norm(req_m.Requirement(r).name) for r in manifest.data["requirements"]]
    seen: dict[str, dict] = {}
    while todo:
        n = todo.pop()
        if n in seen or n in provided:
            continue
        it = items.get(n)
        if it is None:
            raise DepsError(f"lock: pip's resolution did not include '{n}'", "check the requirements and the target tags")
        seen[n] = it
        for raw in it["metadata"].get("requires_dist") or []:
            r = req_m.Requirement(raw)
            if r.marker is None or r.marker.evaluate(env):
                todo.append(norm(r.name))
    out = []
    for n in sorted(seen):
        it = seen[n]
        di = it["download_info"]
        sha = (di.get("archive_info", {}).get("hashes") or {}).get("sha256")
        if not sha:
            raise DepsError(f"lock: no sha256 reported for {n}", "pip must return hashes for index downloads")
        out.append({"name": it["metadata"]["name"], "version": it["metadata"]["version"],
                    "filename": di["url"].rsplit("/", 1)[-1], "sha256": sha})
    return out


def lock(manifest: Manifest, runner: Runner | None = None) -> list[dict]:
    """Resolve the requirements (+ provided packages, so the resolver is satisfied) WITHOUT downloading any wheel."""
    run = runner or _pip_runner
    with tempfile.TemporaryDirectory(prefix="af-lock-") as td:
        rep = Path(td) / "report.json"
        args = ["install", "--dry-run", "--ignore-installed", "--quiet", "--target", str(Path(td) / "t"), "--report", str(rep),
                *target_flags(manifest.target), *manifest.data["requirements"],
                *[f"{k}{v}" for k, v in manifest.provided.items()]]
        p = run(args)
        if p.returncode != 0 or not rep.is_file():
            raise DepsError("pip could not resolve the requirements for the Kaggle target: " + ((p.stderr or p.stdout or "")[-600:]),
                            "check network access to PyPI and that every package has a wheel for the target tags")
        return lock_from_report(json.loads(rep.read_text(encoding="utf-8")), manifest)


def write_lock(manifest: Manifest, packages: list[dict]) -> None:
    if manifest.path is None:
        raise DepsError("manifest has no path")
    manifest.data["packages"] = packages
    manifest.path.write_text(json.dumps(manifest.data, indent=2) + "\n", encoding="utf-8")


def prepare(manifest: Manifest, dest: Path, runner: Runner | None = None, installed: dict[str, str] | None = None) -> dict:
    """Download exactly the locked wheels (hash-pinned, no deps, binary only) into ``dest`` and verify them.
    Network access happens only here, on the developer's machine, to PyPI. Returns the wheelhouse manifest dict."""
    run = runner or _pip_runner
    if not manifest.packages:
        raise DepsError("manifest is not locked", "run: python -m astroforge_worker.remote.deps lock")
    dest = Path(dest)
    if dest.exists() and any(dest.iterdir()):
        raise DepsError(f"{dest} is not empty", "choose a new, empty directory (the bundle must contain only locked wheels)")
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="af-req-") as td:
        req = Path(td) / "requirements.txt"
        req.write_text("".join(f"{p['name']}=={p['version']} --hash=sha256:{p['sha256']}\n" for p in manifest.packages))
        p = run(["download", "--no-deps", "--require-hashes", "-r", str(req), "-d", str(dest), *target_flags(manifest.target)])
    if p.returncode != 0:
        raise DepsError("pip download failed: " + ((p.stderr or p.stdout or "")[-600:]),
                        "a hash mismatch means PyPI content changed: re-run `lock` and review the diff")
    problems = verify_wheelhouse(dest, manifest, installed)
    if problems:
        raise DepsError("downloaded wheels failed verification: " + "; ".join(problems[:5]), "delete the directory and retry")
    return write_wheelhouse_manifest(dest, manifest)


def write_wheelhouse_manifest(dest: Path, manifest: Manifest) -> dict:
    files = {}
    for pkg in manifest.packages:
        w = dest / pkg["filename"]
        files[pkg["filename"]] = {"name": pkg["name"], "version": pkg["version"], "sha256": sha256_file(w), "size": w.stat().st_size}
    doc = {"schema": 1, "manifest": manifest.data["name"], "target": manifest.target, "provided": manifest.provided,
           "requirements": manifest.data["requirements"], "files": files}
    (dest / WHEELHOUSE_MANIFEST).write_text(json.dumps(doc, indent=1, sort_keys=True), encoding="utf-8")
    return doc


def simulate_offline_install(manifest: Manifest, wheelhouse: Path, runner: Runner | None = None) -> list[str]:
    """pip --dry-run with --no-index (network OFF) against the wheelhouse for the Kaggle tags, --no-deps (torch is not
    bundled; closure is checked separately). Proves pip would accept every wheel offline. Returns problems."""
    run = runner or _pip_runner
    problems = verify_wheelhouse(wheelhouse, manifest)
    if problems:
        return problems
    names = [f"{p['name']}=={p['version']}" for p in manifest.packages]
    with tempfile.TemporaryDirectory(prefix="af-sim-") as td:
        p = run(["install", "--dry-run", "--no-index", "--no-deps", "--ignore-installed", "--quiet", "--find-links", str(wheelhouse),
                 "--target", str(Path(td) / "t"), *target_flags(manifest.target), *names])
    if p.returncode != 0:
        return ["offline install simulation failed: " + ((p.stderr or p.stdout or "")[-500:])]
    return []


def build_dataset_dir(manifest: Manifest, wheelhouse: Path, dest: Path, owner: str, slug: str) -> Path:
    """Directory ready for ``kaggle datasets create -p DIR`` (private by default). Wheels + manifest + metadata ONLY."""
    problems = verify_wheelhouse(wheelhouse, manifest)
    if problems:
        raise DepsError("wheelhouse is not valid: " + "; ".join(problems[:5]))
    dest = Path(dest)
    if dest.exists() and any(dest.iterdir()):
        raise DepsError(f"{dest} is not empty")
    dest.mkdir(parents=True, exist_ok=True)
    for pkg in manifest.packages:
        shutil.copyfile(wheelhouse / pkg["filename"], dest / pkg["filename"])
    shutil.copyfile(wheelhouse / WHEELHOUSE_MANIFEST, dest / WHEELHOUSE_MANIFEST)
    (dest / "dataset-metadata.json").write_text(json.dumps(
        {"title": slug, "id": f"{owner}/{slug}", "licenses": [{"name": "other"}]}, indent=1), encoding="utf-8")
    return dest
