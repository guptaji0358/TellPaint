"""Resource diagnostics for the UI. Reads hardware facts only: never loads model weights, never runs a model.

Every value is None (or a reason string in ``unavailable``) when it could not be measured. Callers must show
"not measured", never a guessed number.
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys


def _ram_gib() -> float | None:
    try:
        if sys.platform == "win32":
            import ctypes

            class _MemStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            st = _MemStatus()
            st.dwLength = ctypes.sizeof(_MemStatus)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                return None
            return round(st.ullTotalPhys / 2**30, 1)
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    return round(int(line.split()[1]) / 2**20, 1)
    except (OSError, AttributeError, ValueError):
        return None
    return None


def _gpus() -> tuple[list[dict] | None, str]:
    """(gpus, note). gpus is None when the query itself could not run; [] when it ran and found no NVIDIA GPU."""
    try:
        p = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        return None, "nvidia-smi not found"
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, f"nvidia-smi failed: {type(e).__name__}"
    if p.returncode != 0:
        return None, f"nvidia-smi exited {p.returncode}"
    gpus = []
    for line in p.stdout.splitlines():
        parts = [x.strip() for x in line.split(",")]
        if len(parts) >= 2 and parts[1].isdigit():
            gpus.append({"name": parts[0], "vram_total_gib": round(int(parts[1]) / 1024, 2)})
    return gpus, "" if gpus else "nvidia-smi reported no GPU"


def _cuda() -> tuple[bool | None, str]:
    if importlib.util.find_spec("torch") is None:
        return None, "torch not installed"
    try:
        import torch

        return bool(torch.cuda.is_available()), ""
    except Exception as e:  # noqa: BLE001 - a broken torch install must not crash diagnostics
        return None, f"torch import failed: {type(e).__name__}"


def resource_snapshot() -> dict:
    from .backends.flux2_klein import _local_model_dir

    gpus, gpu_note = _gpus()
    cuda, cuda_note = _cuda()
    local = _local_model_dir()
    unavailable = {}
    if gpus is None:
        unavailable["gpu"] = gpu_note
    if cuda is None:
        unavailable["cuda"] = cuda_note
    ram = _ram_gib()
    if ram is None:
        unavailable["system_ram"] = "not measurable on this platform"
    return {"system_ram_gib": ram, "gpus": gpus, "cuda_available": cuda,
            "model_weights_dir": local, "unavailable": unavailable}
