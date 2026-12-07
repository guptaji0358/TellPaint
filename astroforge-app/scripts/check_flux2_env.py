"""Preflight for running the FLUX.2 klein worker on a (possibly different) GPU machine.

Loads NO weights, runs NO inference, downloads NOTHING, and needs no Engine. Safe to run anywhere:
    python -I scripts/check_flux2_env.py [--json] [--model-dir DIR] [--no-protocol]

Checks: Python, package versions, CUDA/GPU/VRAM/bf16, RAM, disk, snapshot completeness, and a JSON-lines
protocol smoke test (spawns the worker exactly as the Engine does and asks for capabilities).
Exit 0 = every REQUIRED check passed (host can attempt scripts/validate_flux2.py); 1 = a blocker remains.
"""
import argparse, json, os, platform, shutil, subprocess, sys
from importlib.metadata import PackageNotFoundError, version
from importlib.util import find_spec
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "worker"
sys.path.insert(0, str(WORKER))

MIN_PY, MIN_TORCH, MIN_DIFFUSERS = (3, 11), (2, 6), (0, 37, 0)
MIN_VRAM_GIB, MIN_RAM_GIB, MIN_DISK_GIB = 12.0, 24.0, 40.0   # see docs/FLUX2_READINESS.md section 7


def _ver(pkg):
    try:
        return version(pkg)
    except PackageNotFoundError:
        return None


def _tuple(v):
    out = []
    for part in (v or "0").split("+")[0].split("."):
        digits = "".join(c for c in part if c.isdigit())
        if not digits:
            break
        out.append(int(digits))
    return tuple(out)


def _ram_gib():
    try:
        if os.name == "nt":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                            ("avail", ctypes.c_ulonglong)] + [(f"x{i}", ctypes.c_ulonglong) for i in range(5)]
            m = MS(); m.l = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.total / 2**30
        if sys.platform.startswith("linux"):
            for line in open("/proc/meminfo"):
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) / 2**20
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true", help="print machine-readable results")
    ap.add_argument("--model-dir", help="override ASTROFORGE_FLUX2_KLEIN_DIR for this check only")
    ap.add_argument("--no-protocol", action="store_true", help="skip the worker JSON-lines smoke test")
    a = ap.parse_args()
    os.environ["HF_HUB_OFFLINE"] = "1"
    if a.model_dir:
        os.environ["ASTROFORGE_FLUX2_KLEIN_DIR"] = a.model_dir
    rows = []  # (name, status PASS|FAIL|WARN|INFO, detail, required)

    def add(name, status, detail, required=True):
        rows.append({"check": name, "status": status, "detail": detail, "required": required})

    pyv = sys.version_info[:3]
    add("python", "PASS" if pyv >= MIN_PY else "FAIL", f"{platform.python_version()} {platform.machine()} {platform.system()} (need >= {'.'.join(map(str, MIN_PY))})")

    for pkg in ("numpy", "pillow", "opencv-python-headless"):
        v = _ver(pkg); add(f"pkg:{pkg}", "PASS" if v else "FAIL", v or "not installed (pip install ./worker)")
    d = _ver("diffusers"); add("pkg:diffusers", "PASS" if d and _tuple(d) >= MIN_DIFFUSERS else "FAIL", f"{d} (need >= 0.37.0)" if d else "not installed (pip install './worker[flux2]')")
    for pkg in ("transformers", "accelerate", "safetensors", "huggingface-hub"):
        v = _ver(pkg); add(f"pkg:{pkg}", "PASS" if v else "FAIL", v or "not installed")

    torch = None
    if find_spec("torch"):
        try:
            import torch
        except Exception as e:  # broken CUDA/DLL install
            add("torch import", "FAIL", repr(e))
    else:
        add("pkg:torch", "FAIL", "not installed (install a CUDA build first, see docs/EXTERNAL_INFERENCE_HOST.md)")
    if torch is not None:
        tv = torch.__version__
        add("pkg:torch", "PASS" if _tuple(tv) >= MIN_TORCH else "FAIL", f"{tv} (need >= 2.6)")
        cuda_ok = torch.cuda.is_available()
        add("cuda", "PASS" if cuda_ok else "FAIL", f"torch.version.cuda={torch.version.cuda}, is_available={cuda_ok}"
            + ("" if torch.version.cuda else " -> this is a CPU-only torch build"))
        if cuda_ok:
            p = torch.cuda.get_device_properties(0)
            gib = p.total_memory / 2**30
            add("gpu", "INFO", f"{p.name}, {gib:.1f} GiB, compute capability {p.major}.{p.minor}, {torch.cuda.device_count()} device(s)", False)
            add("vram", "PASS" if gib >= MIN_VRAM_GIB else "FAIL", f"{gib:.1f} GiB (need >= {MIN_VRAM_GIB:.0f}; vendor says 13 GB; unmeasured below that)")
            native_bf16 = p.major >= 8
            add("bf16", "PASS" if native_bf16 else "WARN",
                "native (compute capability >= 8.0)" if native_bf16 else
                f"cc {p.major}.{p.minor} < 8.0: is_bf16_supported()={torch.cuda.is_bf16_supported()} may be emulated and slow", False)

    if d and find_spec("diffusers"):
        try:
            from diffusers import Flux2KleinPipeline  # noqa: F401
            add("Flux2KleinPipeline import", "PASS", "ok")
        except Exception as e:
            add("Flux2KleinPipeline import", "FAIL", repr(e))

    ram = _ram_gib()
    add("ram", "INFO" if ram is None else ("PASS" if ram >= MIN_RAM_GIB else "FAIL"),
        "unknown" if ram is None else f"{ram:.1f} GiB (need >= {MIN_RAM_GIB:.0f}; offload keeps ~15 GiB of weights in RAM)", ram is not None)

    from astroforge_worker.backends import flux2_klein as fk
    mdir = fk._local_model_dir()
    env = os.environ.get("ASTROFORGE_FLUX2_KLEIN_DIR")
    if mdir:
        add("model dir", "PASS", f"{mdir} (complete)")
        free = shutil.disk_usage(mdir).free / 2**30
        add("disk free at model dir", "INFO", f"{free:.0f} GiB", False)
    else:
        miss = fk.missing_components(Path(env)) if env else None
        add("model dir", "FAIL", (f"ASTROFORGE_FLUX2_KLEIN_DIR={env} incomplete, missing: {', '.join(miss)}" if env else
            "ASTROFORGE_FLUX2_KLEIN_DIR unset and no complete HF-cache snapshot (weights are never auto-downloaded)"))
        anchor = Path(env).parent if env and Path(env).parent.exists() else Path.cwd()
        add("disk free (cwd/parent)", "PASS" if shutil.disk_usage(anchor).free / 2**30 >= MIN_DISK_GIB else "WARN",
            f"{shutil.disk_usage(anchor).free / 2**30:.0f} GiB (need ~{MIN_DISK_GIB:.0f} for component weights)", False)

    be = fk.Flux2KleinBackend()
    ok, why = be.available()
    add("backend.available()", "PASS" if ok else "FAIL", "available" if ok else why)

    if not a.no_protocol:
        # Same bootstrap the C++ Engine uses (worker_process.hpp): -c with sys.path insert, no PYTHONPATH/cwd reliance.
        boot = f"import sys;sys.path.insert(0,{str(WORKER)!r});import runpy;runpy.run_module('astroforge_worker',run_name='__main__')"
        try:
            r = subprocess.run([sys.executable, "-I", "-c", boot], input='{"cmd":"capabilities"}\n{"cmd":"shutdown"}\n',
                               capture_output=True, text=True, timeout=120, cwd=Path.cwd())
            evs, bad = [], []
            for line in r.stdout.splitlines():
                try:
                    evs.append(json.loads(line))
                except ValueError:
                    bad.append(line[:80])
            names = [e.get("event") for e in evs]
            flux = next((b for e in evs if e.get("event") == "capabilities" for b in e["backends"] if b["name"] == "flux2-klein-4b"), None)
            good = names == ["ready", "capabilities"] and not bad and r.returncode == 0 and flux is not None
            add("worker JSON-lines protocol", "PASS" if good else "FAIL",
                f"events={names} rc={r.returncode} non-JSON stdout lines={len(bad)}; flux2 validated={flux and flux['validated']} available={flux and flux['available']}")
        except Exception as e:
            add("worker JSON-lines protocol", "FAIL", repr(e))

    blockers = [r for r in rows if r["required"] and r["status"] == "FAIL"]
    if a.json:
        print(json.dumps({"ready_for_validation": not blockers, "checks": rows}, indent=2))
    else:
        for r in rows:
            print(f"[{r['status']:<4}] {r['check']:<28} {r['detail']}")
        print("\nRESULT:", "READY to run scripts/validate_flux2.py" if not blockers else f"{len(blockers)} blocker(s): " + ", ".join(r["check"] for r in blockers))
    return 1 if blockers else 0


if __name__ == "__main__":
    sys.exit(main())
