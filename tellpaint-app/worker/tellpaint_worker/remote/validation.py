"""Remote GPU environment and model integrity validation. Runs ON the Kaggle kernel:

    python -m tellpaint_worker.remote.validation OUT_DIR SITE_DIR [--root /kaggle/input] [--run-id ID]
        [--timeout-s 1500] [--accelerator NvidiaTeslaT4] [--min-vram-gib 12] [--min-ram-gib 24] [--min-disk-gib 2]

Writes validation_report.json, validation_report.txt, validation.log, status.json and manifest.json to OUT_DIR.
No download, no network (pip is --no-index), no model weights loaded, no inference. Exit code: 0 passed (possibly with
warnings), 1 a critical check failed, 2 bad arguments or the validator itself crashed, 3 incomplete (time budget).
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

from . import preflight as pf
from . import validation_report as vr
from .bundle import write_output_manifest
from .config import redact
from .deps import kernel_setup as ks
from .deps.core import load_manifest, verify_wheelhouse
from .validation_dataset import Deadline, check_dataset, locate
from .validation_prereq import check_prerequisites
from .validation_runtime import check_environment, check_gpu, check_versions
from .weights import core

DEFAULT_TIMEOUT_S, MIN_TIMEOUT_S, MAX_TIMEOUT_S = 1500, 60, 3600
MIN_DISK_GIB = 2.0   # room for the offline package directory and the reports; an assumption
FAILED, PASSED, NOT_PERFORMED = vr.FAILED, vr.PASSED, vr.NOT_PERFORMED


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def free_gib(path: str) -> float | None:
    try:
        return round(shutil.disk_usage(path).free / 2**30, 1)
    except OSError:
        return None


def validate(root: Path, site: Path, *, timeout_s: float = DEFAULT_TIMEOUT_S, accelerator: str = "NvidiaTeslaT4",
             min_vram: float = pf.MIN_VRAM_GIB, min_ram: float = pf.MIN_RAM_GIB, min_disk: float = MIN_DISK_GIB,
             run_id: str = "", pin: dict | None = None, lock=None, probe=pf.run_probe, install=pf.offline_install,
             wheels=verify_wheelhouse, disk=free_gib, disk_paths: tuple = (), log=lambda line: None,
             save=lambda report: None, clock=time.monotonic) -> dict:
    """Runs the sections in order. ``save`` receives the report before every slow step, so a killed session still
    leaves truthful evidence (unfinished checks stay not_performed)."""
    checks = vr.new_checks()
    start = clock()
    deadline = start + timeout_s
    rep: dict = {"schema": 1, "kind": vr.KIND, "run_id": run_id, "timestamp_utc": utc_now(), "timeout_s": timeout_s,
                 "environment": {}, "gpu": {}, "dataset": {}, "files": [], "dependencies": {},
                 "model_loading_prerequisites": {}, "timed_out": False, "stopped_during": None, "errors": []}

    def add(cid: str, status: str, detail: str) -> None:
        checks[cid].update(status=status, detail=redact(str(detail))[:1500])
        log(f"{status:<14}{cid}: {checks[cid]['detail']}")

    def snapshot(completed: bool) -> dict:
        rep["duration_s"] = round(clock() - start, 1)
        return vr.finalize(rep, {k: dict(v) for k, v in checks.items()}, completed)

    def check_time() -> None:
        if clock() >= deadline:
            raise Deadline

    def progress(line: str) -> None:
        log(line)
        save(snapshot(False))

    def run_probe(name: str, env: dict) -> dict:
        check_time()
        save(snapshot(False))
        res = probe(name, env, min(pf.STEP_S, max(deadline - clock(), 1.0)))
        if res.get("timed_out"):
            rep["timed_out"] = True
        return res

    pin = pin or core.load_pin()
    lock = lock or load_manifest()
    state: dict = {"hw": {}, "folder": None, "wheelhouse": None, "installed": False}

    def environment() -> None:
        hw = run_probe("hardware", pf._env(None, None))
        if "probe_error" in hw:
            add("python", FAILED, hw["probe_error"])
            add("gpu_present", FAILED, "the hardware probe failed: " + hw["probe_error"])
            return
        state["hw"] = hw
        paths = disk_paths or (str(site.parent), tempfile.gettempdir())
        space = {p: disk(p) for p in dict.fromkeys(paths)}
        rep["environment"] = {k: hw.get(k) for k in ("python", "abi", "platform", "cpu", "cpu_count", "ram_gib",
                                                     "ram_available_gib")}
        rep["environment"].update(os=platform.system(), disk_free_gib=space)
        check_environment(hw, add, space, lock.target["python"], min_ram, min_disk)

    def gpu() -> None:
        hw = state["hw"]
        if not hw:
            return
        libs = run_probe("cuda_libs", pf._env(None, None))
        rep["gpu"] = {k: hw.get(k) for k in ("torch", "torch_cuda", "cuda_available", "arch_list", "gpus", "nvidia_smi")}
        rep["gpu"].update(requested_accelerator=accelerator, libraries=libs)
        check_gpu(hw, libs, add, accelerator, min_vram)

    def dataset() -> None:
        check_time()
        state["folder"] = check_dataset(root, pin, add, rep["dataset"], rep["files"], check_time, progress)

    def dependencies() -> None:
        deps = rep["dependencies"]
        deps["required"] = lock.data.get("requirements")
        deps["provided_by_image"] = lock.provided
        check_time()
        save(snapshot(False))
        try:
            t = min(pf.STEP_S, max(deadline - clock(), 1.0))
            res = install(root, site, timeout=t)
            state["installed"], state["wheelhouse"] = True, res["wheelhouse"]
            deps["install"] = {k: res.get(k) for k in ("wheels", "installed", "already_in_image", "provided")}
            add("offline_install", PASSED, f"pip --no-index: {len(res['installed'])} wheels installed, "
                                           f"{res['already_in_image']} already in the image")
        except subprocess.TimeoutExpired:
            rep["timed_out"] = True
            add("offline_install", FAILED, "offline install timed out")
            return
        except ks.SetupError as e:
            add("offline_install", FAILED, f"{e.message} ({e.hint})")
            return
        env = pf._env(site, None)
        found = run_probe("packages", env)
        if "probe_error" in found:
            add("dependency_versions", FAILED, found["probe_error"])
        else:
            torch_version = state["hw"].get("torch")
            bad = check_versions(found, lock, torch_version)
            deps["installed_versions"] = {p["name"]: found.get(p["name"].lower().replace("_", "-")) for p in lock.packages}
            deps["installed_versions"]["torch"] = torch_version
            deps["incompatible"] = bad
            add("dependency_versions", FAILED if bad else PASSED, "; ".join(bad[:8]) or
                f"{len(lock.packages)} locked packages and torch {torch_version} as required")
        # the dataset's own wheel list proves nothing: compare the wheels with OUR lock, including the dependency closure
        check_time()
        version = (state["hw"].get("torch") or "").split("+")[0]
        problems = wheels(Path(state["wheelhouse"]), lock, {"torch": version} if version else {})
        add("wheel_lock", FAILED if problems else PASSED, "; ".join(problems[:6]) or
            "wheels match the locked sha256 and need nothing outside the bundle and torch: no download required")
        res = run_probe("imports", env)
        if "probe_error" in res:
            add("imports", FAILED, res["probe_error"])
        else:
            deps["imports"] = res
            bad = [f"{k}: {v.get('error')}" for k, v in res.items() if not v["ok"]]
            add("imports", FAILED if bad else PASSED, "; ".join(bad) or ", ".join(res) + " import with HF_HUB_OFFLINE=1")

    def prerequisites() -> None:
        folder = state["folder"] or next(iter(locate(root)), None)
        if folder is None:
            return
        check_time()
        check_prerequisites(folder, pin, add, rep["model_loading_prerequisites"], state["hw"], min_vram, min_ram)
        if state["installed"]:
            res = run_probe("components", pf._env(site, str(folder)))
            if "probe_error" in res:
                add("tokenizer_scheduler", FAILED, res["probe_error"])
            else:
                rep["model_loading_prerequisites"]["components"] = res
                bad = [f"{k}: {v.get('error', 'unusable')}" for k, v in res.items() if not v["ok"]]
                add("tokenizer_scheduler", FAILED if bad else PASSED, "; ".join(bad) or
                    ", ".join(f"{k}: {v['class']}" for k, v in res.items()) + " load offline")

    completed = True
    for section, step in zip(vr.SECTIONS, (environment, gpu, dataset, dependencies, prerequisites)):
        log(f"--- {section} ---")
        try:
            step()
        except Deadline:
            completed, rep["timed_out"], rep["stopped_during"] = False, True, section
            log(f"time budget of {timeout_s:g} s exhausted during '{section}'")
            break
        except Exception as e:  # noqa: BLE001 - report the cause, keep checking the other sections
            why = redact(f"{type(e).__name__}: {e}")
            rep["errors"].append({"section": section, "error": why, "traceback": redact(traceback.format_exc())[-2000:]})
            log(f"ERROR in '{section}': {why}\n{rep['errors'][-1]['traceback']}")
            for c in checks.values():
                if c["section"] == section and c["status"] == NOT_PERFORMED:
                    add(c["id"], FAILED, f"the check crashed: {why}")
        save(snapshot(False))
    completed = completed and not rep["timed_out"]
    rep["finished_utc"] = utc_now()
    return snapshot(completed)


def write_reports(out: Path, rep: dict) -> None:
    for name, text in ((vr.REPORT_JSON, json.dumps(rep, indent=1)), (vr.REPORT_TXT, vr.render_text(rep))):
        tmp = out / (name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, out / name)
    for tmp in out.glob("*.tmp"):
        tmp.unlink()
    write_output_manifest(out)


def main(argv: list[str], **overrides) -> int:
    ap = argparse.ArgumentParser(prog="tellpaint_worker.remote.validation", allow_abbrev=False)
    ap.add_argument("out")
    ap.add_argument("site")
    ap.add_argument("--root", default="/kaggle/input")
    ap.add_argument("--run-id", default="")
    ap.add_argument("--timeout-s", type=float, default=DEFAULT_TIMEOUT_S)
    ap.add_argument("--accelerator", default="NvidiaTeslaT4")
    ap.add_argument("--min-vram-gib", type=float, default=pf.MIN_VRAM_GIB)
    ap.add_argument("--min-ram-gib", type=float, default=pf.MIN_RAM_GIB)
    ap.add_argument("--min-disk-gib", type=float, default=MIN_DISK_GIB)
    a = ap.parse_args(argv[1:])
    if not MIN_TIMEOUT_S <= a.timeout_s <= MAX_TIMEOUT_S:
        ap.error(f"--timeout-s must be {MIN_TIMEOUT_S}..{MAX_TIMEOUT_S}")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    with open(out / vr.LOG_NAME, "w", encoding="utf-8") as logfile:
        def log(line: str) -> None:
            text = f"[{utc_now()}] {redact(line)}"
            print(text, flush=True)
            logfile.write(text + "\n")
            logfile.flush()

        def save(rep: dict) -> None:
            write_reports(out, rep)

        try:
            rep = validate(Path(a.root), Path(a.site), timeout_s=a.timeout_s, accelerator=a.accelerator,
                           min_vram=a.min_vram_gib, min_ram=a.min_ram_gib, min_disk=a.min_disk_gib, run_id=a.run_id,
                           log=log, save=save, **overrides)
        except Exception as e:  # noqa: BLE001 - say why, keep the last partial report
            log(f"validator crashed: {type(e).__name__}: {e}\n{traceback.format_exc()}")
            try:
                write_output_manifest(out)
            finally:
                (out / "status.json").write_text(json.dumps({"state": "failed", "run_id": a.run_id}), encoding="utf-8")
            return vr.EXIT_ERROR
        log(f"overall: {rep['overall_status']}; milestones: {rep['milestones']}; exit code {rep['exit_code']}")
    write_reports(out, rep)   # after the log is closed, so its checksum in manifest.json is final
    (out / "status.json").write_text(json.dumps(
        {"state": "succeeded" if rep["exit_code"] == 0 else "failed", "run_id": a.run_id,
         "exit_code": rep["exit_code"]}), encoding="utf-8")
    write_output_manifest(out)
    return rep["exit_code"]


if __name__ == "__main__":
    sys.exit(main(sys.argv))
