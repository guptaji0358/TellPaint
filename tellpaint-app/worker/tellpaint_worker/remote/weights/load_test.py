"""Task 15: controlled FLUX.2 klein 4B model-LOAD test (no inference, no image generation).

Flow: validate the mounted dataset (reuses core.validate_dataset) -> offline dependency check -> precision check
(FP16 only, no silent fallback) -> GPU gate -> real from_pretrained through the existing adapter -> measure -> unload.

The GPU step only runs when ``approved=True`` (the ``--approve-gpu-quota`` flag). Without it the report is
``blocked`` and nothing is imported beyond the standard library. Nothing here downloads anything.
"""
from __future__ import annotations

import gc
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

from . import core

TASK = "task15-model-load-test"
MIN_DIFFUSERS = (0, 37)
DEPS = ("torch", "diffusers", "transformers", "accelerate")
PRECISION = "float16"
OFFLOAD = "enable_model_cpu_offload"
NOT_PERFORMED = "not_performed"
REPORT_JSON = "model_load_report.json"
REPORT_TXT = "model_load_report.txt"


def _version(pkg: str) -> str | None:
    from importlib.metadata import PackageNotFoundError, version
    try:
        return version(pkg)
    except PackageNotFoundError:
        return None


def check_dependencies(find_spec=importlib.util.find_spec, version=_version) -> dict:
    """Offline dependency status. Only reads installed package metadata; installs nothing."""
    missing = [m for m in DEPS if find_spec(m) is None]
    diff = version("diffusers")
    old = False
    if diff:
        try:
            old = tuple(int(x) for x in diff.split(".")[:2]) < MIN_DIFFUSERS
        except ValueError:
            old = True
    status = "passed" if not missing and diff and not old else "failed"
    problems = [f"missing package: {m}" for m in missing]
    if not diff and "diffusers" not in missing:
        problems.append("diffusers version unknown")
    if old:
        problems.append(f"diffusers {diff} < {'.'.join(map(str, MIN_DIFFUSERS))} (no Flux2KleinPipeline)")
    return {"status": status, "versions": {m: version(m) for m in DEPS}, "problems": problems}


def check_precision(requested: str = PRECISION) -> dict:
    """FP16 is the only precision this test accepts. The adapter must support it explicitly."""
    from ...backends import flux2_klein as fk
    if requested != PRECISION:
        return {"status": "failed", "dtype": requested, "problems": [f"only {PRECISION} is allowed for Task 15"]}
    try:
        fk.Flux2KleinBackend(dtype=requested)
    except Exception as e:  # adapter rejected the dtype
        return {"status": "failed", "dtype": requested, "problems": [f"adapter rejects {requested}: {e}"]}
    return {"status": "passed", "dtype": requested, "problems": [], "fallback_to_bf16": False}


def authorization(approved: bool) -> dict:
    if approved:
        return {"status": "passed", "problems": []}
    return {"status": "blocked", "problems": [
        "GPU quota not approved: rerun with --approve-gpu-quota (this starts a Kaggle GPU session)"]}


def _ram_mb() -> float | None:
    """System RAM in use, MB. Uses psutil when present; otherwise None (reported as unmeasured)."""
    try:
        import psutil  # optional; not installed by this task
        return round(psutil.virtual_memory().used / 2**20, 1)
    except ImportError:
        return None


def _gpu_info(torch) -> dict:
    n = torch.cuda.device_count()
    devs = []
    for i in range(n):
        p = torch.cuda.get_device_properties(i)
        devs.append({"index": i, "name": p.name, "total_mb": round(p.total_memory / 2**20, 1),
                     "compute_capability": f"{p.major}.{p.minor}"})
    return {"count": n, "devices": devs, "cuda": torch.version.cuda, "torch": torch.__version__}


def _mem(torch) -> dict:
    out = {}
    for i in range(torch.cuda.device_count()):
        out[str(i)] = {"allocated_mb": round(torch.cuda.memory_allocated(i) / 2**20, 1),
                       "reserved_mb": round(torch.cuda.memory_reserved(i) / 2**20, 1),
                       "peak_allocated_mb": round(torch.cuda.max_memory_allocated(i) / 2**20, 1),
                       "peak_reserved_mb": round(torch.cuda.max_memory_reserved(i) / 2**20, 1)}
    return out


def _blank_report(dataset: Path | None, approved: bool) -> dict:
    return {
        "task": TASK, "model_id": core.load_pin()["repo_id"], "model_revision": core.load_pin()["revision"],
        "dataset_id": os.environ.get("TELLPAINT_KAGGLE_WEIGHTS_DATASET", ""),
        "dataset_integrity": {"status": NOT_PERFORMED}, "environment": {}, "gpu": {"status": NOT_PERFORMED},
        "precision": {"status": NOT_PERFORMED, "dtype": PRECISION},
        "offload_strategy": {"status": NOT_PERFORMED, "strategy": OFFLOAD},
        "dependency_status": {"status": NOT_PERFORMED}, "authorization": authorization(approved),
        "pipeline_initialization": {"status": NOT_PERFORMED}, "model_weights_loaded": {"status": NOT_PERFORMED},
        "component_status": {}, "load_duration_seconds": None, "gpu_memory": {"status": NOT_PERFORMED},
        "system_memory": {"status": NOT_PERFORMED}, "cleanup_status": {"status": NOT_PERFORMED},
        "inference_performed": False, "image_generated": False,
        "overall_status": "blocked", "blockers": [], "warnings": [
            "A successful model load is not proof that image generation works.",
            "Measured values are recorded as measured; nothing here is estimated."],
    }


def _checkpoint(rep: dict, blockers: list[str], out: Path | None) -> None:
    """Write the report mid-run so a timeout or kill still leaves diagnostics for the stages reached."""
    if out is not None:
        rep["blockers"] = list(blockers)
        rep["overall_status"] = "in_progress"
        write(rep, Path(out))


def run(dataset: Path | None, approved: bool, out: Path | None = None, **kw) -> dict:
    """Run the Task 15 test. Any unexpected exception still produces a failed report (never silently lost)."""
    rep = _blank_report(dataset, approved)
    blockers: list[str] = []
    try:
        return _run_stages(rep, blockers, dataset, approved, out, **kw)
    except Exception as e:  # report it; do not hide it, do not swallow the report
        blockers.append(f"unexpected {type(e).__name__}: {e}")
        return _finish(rep, blockers, out, status="failed")


def _run_stages(rep: dict, blockers: list[str], dataset, approved: bool, out, *, torch_mod=None,
                find_spec=importlib.util.find_spec, version=_version, pin: dict | None = None,
                ram=_ram_mb, clock=time.perf_counter) -> dict:
    pin = pin or core.load_pin()

    # 1. dataset integrity (Task 14 checks, reused verbatim); hashing time is recorded, nothing is reused from earlier runs
    if dataset is None:
        blockers.append("no dataset directory given")
        rep["dataset_integrity"] = {"status": "failed", "problems": blockers[-1:]}
    else:
        t0 = clock()
        v = core.validate_dataset(Path(dataset), pin)
        rep["dataset_integrity"] = {"status": "passed" if v["ok"] else "failed",
                                    "checks": [{"id": c["id"], "status": c["status"]} for c in v["checks"]],
                                    "problems": v["problems"], "validation_seconds": round(clock() - t0, 3),
                                    "reused_from_earlier_run": False}
        blockers += [f"dataset: {p}" for p in v["problems"]]
    _checkpoint(rep, blockers, out)

    # 2. offline dependencies and precision (never installs anything)
    rep["dependency_status"] = check_dependencies(find_spec, version)
    blockers += [f"dependency: {p}" for p in rep["dependency_status"]["problems"]]
    rep["precision"] = check_precision(PRECISION)
    blockers += [f"precision: {p}" for p in rep["precision"]["problems"]]
    _checkpoint(rep, blockers, out)

    # 3. gate: nothing below touches the GPU without explicit approval
    if not approved:
        rep["authorization"] = authorization(False)
        blockers.append(rep["authorization"]["problems"][0])
        return _finish(rep, blockers, out, status="blocked")

    if blockers:
        return _finish(rep, blockers, out, status="failed")

    # 4. GPU availability and recorded environment
    from ...backends import flux2_klein as fk
    torch_mod = torch_mod or fk._import_torch()
    if not torch_mod.cuda.is_available():
        blockers.append("gpu: CUDA not available on this machine")
        rep["gpu"] = {"status": "blocked"}
        return _finish(rep, blockers, out, status="blocked")
    rep["gpu"] = {"status": "passed", **_gpu_info(torch_mod)}
    rep["environment"] = {"python": sys.version.split()[0]}
    rep["system_memory"] = {"status": "measured", "before_used_mb": ram()}
    rep["gpu_memory"] = {"status": "measured", "before": _mem(torch_mod)}

    # 5. real load through the existing adapter, FP16 forced, offload as the adapter does it
    _checkpoint(rep, blockers, out)  # GPU and environment recorded before the long load starts
    b = fk.Flux2KleinBackend(dtype=PRECISION)
    t0 = clock()
    try:
        pipe = b._load()
    except Exception as e:  # any load failure (BackendUnavailable, CUDA OOM, torch errors) is recorded here
        rep["pipeline_initialization"] = {"status": "failed", "seconds": round(clock() - t0, 3), "error": str(e)}
        rep["model_weights_loaded"] = {"status": "failed"}
        blockers.append(f"pipeline: {e}")
        return _finish(rep, blockers, out, status="failed")
    load_s = round(clock() - t0, 3)  # measured once; the same value is reported for pipeline init and total load
    rep["pipeline_initialization"] = {"status": "passed", "seconds": load_s}

    comps = {}
    for name in ("transformer", "text_encoder", "vae", "tokenizer", "scheduler"):
        comp = getattr(pipe, name, None)
        comps[name] = {"status": "passed" if comp is not None else "failed",
                       "class": type(comp).__name__ if comp is not None else None,
                       "dtype": str(getattr(comp, "dtype", None)).replace("torch.", "")
                       if hasattr(comp, "dtype") else None}
    rep["component_status"] = comps
    missing = [k for k, v in comps.items() if v["status"] != "passed"]
    rep["model_weights_loaded"] = {"status": "passed" if not missing else "failed", "missing_components": missing,
                                   "dtype_policy": PRECISION, "dtype_used": b._dtype_name}
    if missing:
        blockers.append(f"components not initialised: {', '.join(missing)}")
    rep["load_duration_seconds"] = load_s
    rep["offload_strategy"] = {"status": "passed", "strategy": OFFLOAD}
    rep["gpu_memory"]["after_load"] = _mem(torch_mod)
    rep["system_memory"]["after_load_used_mb"] = ram()

    # 6. unload and release
    cleanup_ok = True
    try:
        b._pipe = None
        del pipe
        gc.collect()
        torch_mod.cuda.empty_cache()
        rep["gpu_memory"]["after_cleanup"] = _mem(torch_mod)
    except Exception as e:  # cleanup failure is reported, never hidden
        cleanup_ok = False
        blockers.append(f"cleanup: {e}")
    rep["cleanup_status"] = {"status": "passed" if cleanup_ok else "failed"}
    return _finish(rep, blockers, out, status="passed" if not blockers else "failed")


def _finish(rep: dict, blockers: list[str], out: Path | None, status: str) -> dict:
    rep["blockers"] = blockers
    rep["overall_status"] = status
    if out is not None:
        write(rep, Path(out))
    return rep


def write(rep: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / REPORT_JSON).write_text(json.dumps(rep, indent=2, default=str), encoding="utf-8")
    lines = [f"{TASK}: {rep['overall_status'].upper()}",
             "inference_performed: false (NOT performed)", "image_generated: false (NO image generated)",
             f"model: {rep['model_id']} @ {rep['model_revision']}", f"precision: {rep['precision'].get('dtype')}"]
    lines += [f"{k}: {rep[k].get('status') if isinstance(rep[k], dict) else rep[k]}" for k in (
        "dataset_integrity", "dependency_status", "authorization", "pipeline_initialization",
        "model_weights_loaded", "cleanup_status")]
    lines += ["blockers:"] + [f"  - {b}" for b in rep["blockers"]] + ["warnings:"] + [f"  - {w}" for w in rep["warnings"]]
    (out / REPORT_TXT).write_text("\n".join(lines) + "\n", encoding="utf-8")
