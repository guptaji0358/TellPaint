"""Kaggle GPU environment preflight. Runs ON the kernel:

    python -m tellpaint_worker.remote.preflight OUT_DIR SITE_DIR [--root /kaggle/input] [--run-id ID]

Writes OUT_DIR/preflight.json (+ status.json, manifest.json). A failure does not hide later checks. The report is
saved as "incomplete" before every slow step and when the time budget runs out. No model weights are loaded or downloaded (an attached model dataset is only read, to hash it), no inference or training runs, and pip is
``--no-index``. The result never changes any backend's ``validated`` flag.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from .bundle import write_output_manifest
from .config import redact
from .deps import kernel_setup as ks
from .preflight_probes import MARK
from .weights.core import DATASET_MANIFEST

PASS, FAIL, WARN, SKIP = "PASS", "FAIL", "WARN", "SKIP"
# Configurable thresholds, NOT measurements: chosen from vendor figures (same as scripts/check_flux2_env.py), never
# measured with this model. Override with TELLPAINT_PREFLIGHT_MIN_VRAM_GIB / _MIN_RAM_GIB on the host.
MIN_VRAM_GIB, MIN_RAM_GIB = 12.0, 24.0
BUDGET_S = 750.0   # stop starting checks before the 900 s session cap, so there is time to save the report
STEP_S = 300.0
ASSUMPTIONS = ["thresholds are configured values; passing them does not show that inference fits in memory",
               "only GPU device 0 is used; memory of further GPUs is not added",
               "the CPU-offload RAM need is an estimate and has not been measured"]
CODE_DIR = Path(__file__).resolve().parents[2]  # holds tellpaint_worker/


def _env(site: Path | None, weights: str | None) -> dict:
    path = os.pathsep.join(([str(site)] if site else []) + [str(CODE_DIR)])
    env = {**os.environ, "PYTHONPATH": path, "HF_HUB_OFFLINE": "1"}
    if weights:
        env["TELLPAINT_FLUX2_KLEIN_DIR"] = weights
    return env


def run_probe(name: str, env: dict, timeout: float = STEP_S) -> dict:
    """Returns the probe's dict, or {"probe_error": ...} if the child died or printed nothing."""
    try:
        p = subprocess.run([sys.executable, "-m", "tellpaint_worker.remote.preflight_probes", name], env=env,
                           capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return {"probe_error": f"{name} probe timed out after {timeout:.0f}s", "timed_out": True}
    for line in reversed(p.stdout.splitlines()):
        if line.startswith(MARK):
            return json.loads(line[len(MARK):])
    return {"probe_error": f"{name} probe exited {p.returncode}: {redact((p.stderr or '').strip())[-500:]}"}


def protocol_smoke(env: dict, timeout: float = STEP_S) -> dict:
    """Start the real JSON-lines worker, ask for capabilities, shut it down."""
    try:
        p = subprocess.run([sys.executable, "-m", "tellpaint_worker"], env=env, capture_output=True, text=True,
                           input='{"cmd":"capabilities"}\n{"cmd":"shutdown"}\n', timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"worker timed out after {timeout:.0f}s", "timed_out": True}
    events, noise = [], 0
    for line in p.stdout.splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            noise += 1
    names = [e.get("event") for e in events]
    flux = next((b for e in events if e.get("event") == "capabilities" for b in e["backends"]
                 if b["name"] == "flux2-klein-4b"), None)
    ok = p.returncode == 0 and not noise and names == ["ready", "capabilities"] and flux is not None
    return {"ok": ok, "events": names, "returncode": p.returncode, "non_json_lines": noise, "flux2": flux,
            "error": "" if ok else redact((p.stderr or "").strip())[-500:]}


def find_snapshots(root: Path) -> list[str]:
    """Directories under root holding model_index.json (depth limited). Lists names only."""
    found = []
    for dp, dn, fn in os.walk(root):
        if len(Path(dp).relative_to(root).parts) >= ks.MAX_DEPTH:
            dn[:] = []
        if "model_index.json" in fn:
            found.append(dp)
    return sorted(found)


def find_dataset(root: Path) -> str | None:
    """A prepared model dataset that has no model_index.json (incomplete upload) must still be reported."""
    for dp, dn, fn in os.walk(root):
        if len(Path(dp).relative_to(root).parts) >= ks.MAX_DEPTH:
            dn[:] = []
        if DATASET_MANIFEST in fn:
            return dp
    return None


def offline_install(root: Path, site: Path, timeout: float = STEP_S) -> dict:
    wh = ks.find_wheelhouse(root)
    doc = json.loads((wh / ks.WHEELHOUSE_MANIFEST).read_text(encoding="utf-8"))
    ks.verify_files(wh, doc)
    provided = ks.check_provided(doc)
    installed = ks.install(wh, doc, site, runner=lambda *a, **k: subprocess.run(*a, timeout=timeout, **k))
    return {"wheelhouse": str(wh), "wheels": len(doc["files"]), "installed": installed,
            "already_in_image": len(doc["files"]) - len(installed), "provided": provided,
            "imports": ks.check_imports(site, ["diffusers", "transformers", "accelerate", "safetensors"], timeout)}


def collect(root: Path, site: Path, probe=run_probe, smoke=protocol_smoke, install=offline_install,
            min_vram: float = MIN_VRAM_GIB, min_ram: float = MIN_RAM_GIB, budget_s: float = BUDGET_S,
            save=lambda report: None, clock=time.monotonic) -> dict:
    """``save`` receives an ``incomplete`` report before every slow step, so a killed session still leaves evidence."""
    checks: list[dict] = []
    hw, deps, imports, model, protocol, snapshots = {}, {}, {}, {}, {}, []
    dataset: dict = {}
    timed_out: list[str] = []
    deadline = clock() + budget_s

    def add(cid: str, status: str, detail: str, required: bool = True, basis: str = "measured"):
        checks.append({"id": cid, "status": status, "required": required, "basis": basis, "detail": redact(detail)})

    def report(result: str, blockers: list, **extra) -> dict:
        return {"schema": 1, "kind": "tellpaint-kaggle-preflight", "result": result, "blockers": blockers,
                "checks": list(checks), "hardware": hw, "dependencies": deps, "imports": imports, "model": model,
                "snapshots_found": snapshots, "protocol": protocol, "model_dataset": dataset,
                "thresholds": {"min_vram_gib": min_vram, "min_ram_gib": min_ram, "time_budget_s": budget_s,
                               "source": "configuration, not measurement"},
                "assumptions": ASSUMPTIONS, "timed_out": list(timed_out), "inference_run": False,
                "weights_loaded": False, **extra}

    def left(step: str, cap: float = STEP_S) -> float | None:
        """Seconds this step may take, or None when the budget is spent. Saves progress first."""
        save(report("incomplete", [f"stopped during or before '{step}'; later checks have no result"], stopped_during=step))
        remaining = deadline - clock()
        if remaining < 5:
            timed_out.append(step)
            return None
        return min(cap, remaining)

    def limited(step: str, fn, *args, cap: float = STEP_S) -> dict:
        t = left(step, cap)
        if t is None:
            return {"probe_error": "not run: preflight time budget exhausted", "ok": False,
                    "error": "not run: preflight time budget exhausted"}
        kw = {"timeout": t} if fn in (run_probe, protocol_smoke, offline_install) else {}
        res = fn(*args, **kw)
        if res.get("timed_out"):
            timed_out.append(step)
        return res

    # 1. hardware / interpreter, using the image as it is (before any install)
    hw = limited("hardware", probe, "hardware", _env(None, None))
    if "probe_error" in hw:
        add("hardware_probe", FAIL, hw["probe_error"])
    else:
        add("python", PASS, f"{hw['python']} ({hw['abi']})")
        add("torch", PASS if hw["torch"] else FAIL, hw["torch"] or hw.get("torch_error", "not installed"))
        add("cuda", PASS if hw["cuda_available"] else FAIL, f"torch CUDA {hw['torch_cuda']}, available={hw['cuda_available']}")
        if hw["gpus"]:
            g = hw["gpus"][0]  # the adapter uses device 0 only; extra GPUs do not add VRAM
            add("gpu", PASS, f"{len(hw['gpus'])} x {g['name']} (device 0 is used)")
            add("vram", PASS if g["vram_total_gib"] >= min_vram else FAIL,
                f"device 0: {g['vram_total_gib']} GiB total, {g['vram_free_gib']} GiB free (configured threshold: {min_vram:g} total)",
                basis="measured value against configured threshold")
            add("gpu_arch", PASS if hw.get("arch_supported") else FAIL,
                hw.get("arch_error") or f"{g['arch']} supported by this torch build")
            for name in ("bf16", "fp16"):
                op = hw[name]["tensor_op"]
                add(name, PASS if op == "ok" else WARN, f"tensor op: {op}" + (
                    f"; native={hw[name]['native']}" if name == "bf16" else ""), False)
            used = "bf16" if hw["adapter_dtype"] == "bfloat16" else "fp16"
            add("adapter_dtype", PASS if hw[used]["tensor_op"] == "ok" else FAIL,
                f"backend would load in {hw['adapter_dtype']}" + (
                    " (not native on this GPU)" if used == "bf16" and not hw["bf16"]["native"] else ""))
        else:
            add("gpu", FAIL, "no GPU visible to torch" + (f"; nvidia-smi: {hw['nvidia_smi']}" if hw["nvidia_smi"] else ""))
        ram = hw["ram_gib"]
        add("system_ram", WARN if ram is None or ram < min_ram else PASS,
            f"{ram} GiB measured (configured threshold: {min_ram:g}; an assumption about CPU offload)", False,
            "measured value against configured threshold")

    # 2. offline dependency installation from the attached wheel dataset
    installed_ok = False
    try:
        t = left("offline_install")
        if t is None:
            raise ks.SetupError("not run: preflight time budget exhausted")
        deps = install(root, site, timeout=t) if install is offline_install else install(root, site)
        installed_ok = True
        add("offline_install", PASS, f"{len(deps['installed'])} wheels installed with --no-index, "
                                     f"{deps['already_in_image']} already in the image")
    except subprocess.TimeoutExpired:
        timed_out.append("offline_install")
        deps = {"error": "offline install timed out"}
        add("offline_install", FAIL, deps["error"])
    except ks.SetupError as e:
        deps = {"error": redact(e.message), "hint": e.hint}
        add("offline_install", FAIL, e.message)
    except Exception as e:  # noqa: BLE001 - keep reporting the other checks
        deps = {"error": redact(repr(e))[:500]}
        add("offline_install", FAIL, deps["error"])

    # 3. snapshot choice (same first-match rule as the job kernel script)
    snapshots = find_snapshots(root)
    weights = snapshots[0] if snapshots else None
    if installed_ok:
        env = _env(site, weights)
        imports = limited("imports", probe, "imports", env)
        if "probe_error" in imports:
            add("flux2_pipeline_import", FAIL, imports["probe_error"])
        else:
            bad = [f"{k}: {v['error']}" for k, v in imports.items() if not v["ok"] and k != "Flux2KleinPipeline"]
            add("worker_imports", FAIL if bad else PASS, "; ".join(bad) or "torch, numpy, PIL, cv2, diffusers import")
            f = imports["Flux2KleinPipeline"]
            add("flux2_pipeline_import", PASS if f["ok"] else FAIL, "ok" if f["ok"] else f["error"])
        model = limited("model", probe, "model", env)
        if "probe_error" in model:
            add("model_discovery", FAIL, model["probe_error"])
        elif model["discovered"]:
            add("model_discovery", PASS, f"{model['discovered']} ({model['weights_gib']} GiB of safetensors, not loaded)")
            add("flux2_available", PASS if model["available"] else FAIL, model["reason"] or "backend.available() is true")
        else:
            add("model_discovery", FAIL, "no model snapshot attached (no model_index.json)" if not weights else
                f"snapshot at {weights} is incomplete, missing: {', '.join((model['missing'] or [])[:6])}")
        protocol = limited("worker_protocol", smoke, env)
        add("worker_protocol", PASS if protocol["ok"] else FAIL,
            f"events={protocol.get('events')}" if protocol["ok"] else protocol.get("error") or "unexpected worker output")
    else:
        for cid in ("flux2_pipeline_import", "model_discovery", "worker_protocol"):
            add(cid, SKIP, "not run: offline install failed")

    # 4. model dataset integrity, last because hashing the weights is the slowest step. Needs no installed wheels.
    # Nothing attached at all is already a model_discovery blocker above.
    target = weights or find_dataset(root)
    if target:
        res = limited("model_dataset", probe, "weights", _env(site if installed_ok else None, target), cap=budget_s)
        if "probe_error" in res:
            add("weights_dataset", FAIL, res["probe_error"])
        else:
            dataset.update(path=target, repo_id=res["repo_id"], revision=res["revision"])
            for c in res["checks"]:
                add(f"weights_{c['id']}", c["status"], c["detail"])

    blockers = [f"{c['id']}: {c['detail']}" for c in checks if c["required"] and c["status"] in (FAIL, SKIP)]
    return report("incomplete" if timed_out else "blocked" if blockers else "pass", blockers)


def write_report(out: Path, rep: dict) -> None:
    tmp = out / "preflight.tmp"
    tmp.write_text(redact(json.dumps(rep, indent=1)), encoding="utf-8")
    os.replace(tmp, out / "preflight.json")
    write_output_manifest(out)


def main(argv: list[str]) -> int:
    def opt(name: str, default: str) -> str:
        return argv[argv.index(name) + 1] if name in argv else default

    out, site = Path(argv[1]), Path(argv[2])
    out.mkdir(parents=True, exist_ok=True)
    run_id, t0 = opt("--run-id", ""), time.time()

    def save(rep: dict) -> None:
        write_report(out, {**rep, "run_id": run_id, "duration_s": round(time.time() - t0, 1)})

    try:
        rep = collect(Path(opt("--root", "/kaggle/input")), site, save=save,
                      min_vram=float(opt("--min-vram-gib", str(MIN_VRAM_GIB))),
                      min_ram=float(opt("--min-ram-gib", str(MIN_RAM_GIB))))
    except Exception as e:  # noqa: BLE001 - keep the last partial report and say why it stopped
        why = redact(f"preflight crashed: {e!r}")[:500]
        try:
            rep = json.loads((out / "preflight.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rep = {"result": "incomplete", "blockers": []}
        rep.update(result="incomplete", blockers=[*rep.get("blockers", []), why])
        save(rep)
        (out / "status.json").write_text(json.dumps({"state": "failed"}), encoding="utf-8")
        print(why, file=sys.stderr)
        return 0  # exit cleanly so that the provider keeps the outputs
    save(rep)
    (out / "status.json").write_text(json.dumps({"state": "succeeded"}), encoding="utf-8")  # the preflight itself ran
    print(redact(json.dumps({"result": rep["result"], "blockers": rep["blockers"]})))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
