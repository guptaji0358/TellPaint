"""Child-process probes for the Kaggle preflight: ``python -m tellpaint_worker.remote.preflight_probes NAME``.

Each prints ONE line ``TP_PROBE <json>``. A child process keeps a crashing torch/CUDA import from losing the report.
No probe loads model weights, runs a model, or uses the network.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

MARK = "TP_PROBE "


def _meminfo_gib(field: str = "MemTotal") -> float | None:
    try:
        for line in open("/proc/meminfo"):
            if line.startswith(field + ":"):
                return round(int(line.split()[1]) / 2**20, 1)
    except OSError:
        pass
    return None


def _nvidia_smi() -> list[str]:
    try:
        p = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,memory.free,driver_version", "--format=csv,noheader"],
                           capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        return [ln.strip() for ln in p.stdout.splitlines() if ln.strip()] if p.returncode == 0 else []
    except (OSError, subprocess.TimeoutExpired):
        return []


def _tensor_op(torch, dtype) -> str:
    """64x64 matmul on the GPU: proves this torch build has working kernels for the dtype. Not model inference."""
    try:
        a = torch.ones((64, 64), dtype=dtype, device="cuda:0")
        return "ok" if float((a @ a)[0, 0]) == 64.0 else "wrong result"
    except Exception as e:  # noqa: BLE001
        return f"failed: {e}"[:300]


def hardware() -> dict:
    out = {"python": platform.python_version(), "abi": f"cp{sys.version_info[0]}{sys.version_info[1]}",
           "platform": platform.platform(), "ram_gib": _meminfo_gib(),
           "disk_free_gib": round(shutil.disk_usage(os.getcwd()).free / 2**30, 1), "nvidia_smi": _nvidia_smi(),
           "ram_available_gib": _meminfo_gib("MemAvailable"), "cpu_count": os.cpu_count(), "cpu": platform.processor(),
           "torch": None, "torch_cuda": None, "cuda_available": False, "arch_list": [], "gpus": []}
    try:
        import torch
    except Exception as e:  # noqa: BLE001
        out["torch_error"] = repr(e)[:300]
        return out
    out.update(torch=torch.__version__, torch_cuda=torch.version.cuda, cuda_available=bool(torch.cuda.is_available()))
    if not out["cuda_available"]:
        return out
    out["arch_list"] = list(torch.cuda.get_arch_list())
    for i in range(torch.cuda.device_count()):
        p = torch.cuda.get_device_properties(i)
        free, total = torch.cuda.mem_get_info(i)
        out["gpus"].append({"index": i, "name": p.name, "capability": f"{p.major}.{p.minor}", "arch": f"sm_{p.major}{p.minor}",
                            "vram_total_gib": round(total / 2**30, 2), "vram_free_gib": round(free / 2**30, 2)})
    from .deps import kernel_setup
    try:
        kernel_setup.check_cuda()
        out["arch_supported"] = True
    except kernel_setup.SetupError as e:
        out["arch_supported"], out["arch_error"] = False, e.message
    supported = bool(torch.cuda.is_bf16_supported())
    out["bf16"] = {"native": torch.cuda.get_device_properties(0).major >= 8, "is_bf16_supported": supported,
                   "tensor_op": _tensor_op(torch, torch.bfloat16)}
    out["fp16"] = {"tensor_op": _tensor_op(torch, torch.float16)}
    out["adapter_dtype"] = "bfloat16" if supported else "float16"  # same expression as Flux2KleinBackend._load
    return out


def imports() -> dict:
    """Run with the offline site directory first on sys.path."""
    out = {}
    for label, stmt, mod in (("torch", "import torch", "torch"), ("numpy", "import numpy", "numpy"), ("PIL", "import PIL", "PIL"),
                             ("cv2", "import cv2", "cv2"), ("diffusers", "import diffusers", "diffusers"),
                             ("Flux2KleinPipeline", "from diffusers import Flux2KleinPipeline", "diffusers")):
        try:
            exec(stmt, {})  # noqa: S102 - fixed statements above
            m = sys.modules[mod]
            out[label] = {"ok": True, "version": getattr(m, "__version__", "?"), "file": getattr(m, "__file__", "")}
        except Exception as e:  # noqa: BLE001
            out[label] = {"ok": False, "error": repr(e)[:500]}
    return out


def model() -> dict:
    """Snapshot discovery through the backend's own code. Reads small JSON files and file sizes only."""
    from ..backends import flux2_klein as fk
    env = os.environ.get("TELLPAINT_FLUX2_KLEIN_DIR")
    found = fk._local_model_dir()
    out = {"env_dir": env, "discovered": found, "missing": fk.missing_components(Path(env)) if env else None,
           "weights_gib": None}
    if found:
        out["weights_gib"] = round(sum(f.stat().st_size for f in Path(found).rglob("*.safetensors")) / 2**30, 2)
    ok, why = fk.Flux2KleinBackend().available()
    out.update(available=ok, reason=why, validated=fk.Flux2KleinBackend.validated)
    torch = sys.modules.get("torch")
    out["gpu_bytes_allocated"] = int(torch.cuda.memory_allocated()) if torch and torch.cuda.is_available() else 0
    return out


def weights() -> dict:
    """Hash every file of the attached model dataset against the pinned revision. Reads files; loads nothing."""
    from .weights import core
    return core.validate_dataset(Path(os.environ["TELLPAINT_FLUX2_KLEIN_DIR"]))


def packages() -> dict:
    """Installed distributions; the first one on sys.path wins, as it would on import."""
    from importlib import metadata
    out: dict[str, str] = {}
    for d in metadata.distributions():
        name = (d.metadata["Name"] or "").lower().replace("_", "-").replace(".", "-")
        if name:
            out.setdefault(name, d.version)
    return out


def cuda_libs() -> dict:
    """Are the CUDA driver library and torch's cuDNN usable? Loads libraries; allocates no model."""
    import ctypes
    out: dict = {"libraries": {}}
    for name in ("libcuda.so.1", "libnvidia-ml.so.1"):
        try:
            ctypes.CDLL(name)
            out["libraries"][name] = "ok"
        except OSError as e:
            out["libraries"][name] = str(e)[:200]
    try:
        import torch
        out.update(torch_cuda=torch.version.cuda, cudnn=torch.backends.cudnn.version())
    except Exception as e:  # noqa: BLE001
        out["torch_error"] = repr(e)[:300]
    return out


def components() -> dict:
    """Load ONLY the tokenizer and the scheduler config, offline. No model weights."""
    root = Path(os.environ["TELLPAINT_FLUX2_KLEIN_DIR"])
    out: dict = {}
    try:
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained(str(root / "tokenizer"), local_files_only=True)
        out["tokenizer"] = {"ok": len(tok("a red apple")["input_ids"]) > 0, "class": type(tok).__name__}
    except Exception as e:  # noqa: BLE001
        out["tokenizer"] = {"ok": False, "error": repr(e)[:500]}
    try:
        from diffusers import FlowMatchEulerDiscreteScheduler as Scheduler
        out["scheduler"] = {"ok": True, "class": type(Scheduler.from_pretrained(
            str(root), subfolder="scheduler", local_files_only=True)).__name__}
    except Exception as e:  # noqa: BLE001
        out["scheduler"] = {"ok": False, "error": repr(e)[:500]}
    return out


PROBES = {"hardware": hardware, "imports": imports, "model": model, "weights": weights, "packages": packages,
          "cuda_libs": cuda_libs, "components": components}

if __name__ == "__main__":
    print(MARK + json.dumps(PROBES[sys.argv[1]]()), flush=True)
