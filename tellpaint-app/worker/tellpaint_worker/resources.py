"""Host resource probes (system RAM, CUDA devices and VRAM) for local model backends.

Read-only: nothing is allocated on the GPU and nothing is downloaded. Every probe fails soft: an unknown
value is reported as ``None`` with an ``error`` string, so callers decide whether that blocks anything.
Stdlib only for RAM (no psutil dependency); torch is passed in so tests can supply a fake.
"""
from __future__ import annotations

import ctypes
import sys
from typing import Any

GIB = float(2**30)


def system_ram_gib() -> dict[str, Any]:
    """{'total_gib', 'available_gib', 'source', 'error'}. Windows (GlobalMemoryStatusEx) and Linux (/proc/meminfo)."""
    out: dict[str, Any] = {"total_gib": None, "available_gib": None, "source": None, "error": None}
    try:
        if sys.platform == "win32":
            class _MemStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            st = _MemStatus()
            st.dwLength = ctypes.sizeof(_MemStatus)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):  # type: ignore[attr-defined]
                raise OSError("GlobalMemoryStatusEx failed")
            out.update(total_gib=round(st.ullTotalPhys / GIB, 2), available_gib=round(st.ullAvailPhys / GIB, 2),
                       source="GlobalMemoryStatusEx")
        elif sys.platform.startswith("linux"):
            info: dict[str, int] = {}
            with open("/proc/meminfo", encoding="ascii") as f:
                for line in f:
                    key, _, rest = line.partition(":")
                    parts = rest.split()
                    if parts:
                        info[key] = int(parts[0]) * 1024  # reported in kB
            out.update(total_gib=round(info["MemTotal"] / GIB, 2),
                       available_gib=round(info.get("MemAvailable", 0) / GIB, 2), source="/proc/meminfo")
        else:
            out["error"] = f"RAM probe not implemented for {sys.platform}"
    except Exception as e:  # fail soft: unknown RAM is reported, never a crash
        out.update(total_gib=None, available_gib=None, error=f"{type(e).__name__}: {e}")
    return out


def cuda_devices(torch: Any) -> dict[str, Any]:
    """{'torch_present', 'cuda_available', 'cuda_version', 'devices': [...], 'error'}.

    Each device: index, name, vram_total_gib, vram_free_gib, compute_capability. Values that cannot be read are
    None. ``torch`` is the imported module (or None if torch is not importable).
    """
    out: dict[str, Any] = {"torch_present": torch is not None, "cuda_available": False, "cuda_version": None,
                           "devices": [], "error": None}
    if torch is None:
        out["error"] = "torch is not importable"
        return out
    try:
        out["cuda_version"] = getattr(getattr(torch, "version", None), "cuda", None)
        if not torch.cuda.is_available():
            return out
        out["cuda_available"] = True
        for i in range(torch.cuda.device_count()):
            props = torch.cuda.get_device_properties(i)
            dev: dict[str, Any] = {"index": i, "name": str(getattr(props, "name", "unknown")),
                                   "vram_total_gib": None, "vram_free_gib": None, "compute_capability": None}
            total = getattr(props, "total_memory", None)
            if total:
                dev["vram_total_gib"] = round(total / GIB, 2)
            try:
                free, total_mem = torch.cuda.mem_get_info(i)
                dev.update(vram_total_gib=round(total_mem / GIB, 2), vram_free_gib=round(free / GIB, 2))
            except Exception:
                pass  # keep props.total_memory if mem_get_info is unavailable
            major = getattr(props, "major", None)
            minor = getattr(props, "minor", None)
            if major is not None and minor is not None:
                dev["compute_capability"] = f"{major}.{minor}"
            out["devices"].append(dev)
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def probe(torch: Any) -> dict[str, Any]:
    """Combined snapshot used by diagnostics and result metadata."""
    return {"ram": system_ram_gib(), "gpu": cuda_devices(torch)}
