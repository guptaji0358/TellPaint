"""Validate the FLUX.2 klein 4B backend on a CUDA machine and write a results JSON.

Run on the GPU box (weights must already be local; this script never downloads):
    pip install ./worker[flux2]
    set ASTROFORGE_FLUX2_KLEIN_DIR=<local snapshot dir>      (or have it in the HF cache)
    python scripts/validate_flux2.py --out results/flux2_klein_<machine>.json

Records only measured numbers. Exits 2 (and writes nothing) if the backend is unavailable.
"""
import argparse, json, platform, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "worker"))
from astroforge_worker.backend import OpContext          # noqa: E402
from astroforge_worker.backends.flux2_klein import Flux2KleinBackend  # noqa: E402


def _ver(pkg):
    from importlib.metadata import version, PackageNotFoundError
    try:
        return version(pkg)
    except PackageNotFoundError:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--size", type=int, default=1024)
    ap.add_argument("--runs", type=int, default=3)
    a = ap.parse_args()
    b = Flux2KleinBackend()
    ok, why = b.available()
    if not ok:
        print(f"backend unavailable: {why}", file=sys.stderr)
        return 2
    import torch
    steps = []
    ctx = OpContext({"prompt": "a red bicycle leaning on a brick wall, golden hour", "width": a.size,
                     "height": a.size, "steps": 4, "seed": 1},
                    lambda s, t: steps.append((s, t)), lambda: None)
    torch.cuda.reset_peak_memory_stats()
    t0 = time.perf_counter(); b.run("image.generate", ctx, {}); cold = time.perf_counter() - t0
    warm = []
    for i in range(a.runs):
        t0 = time.perf_counter(); res = b.run("image.generate", ctx, {}); torch.cuda.synchronize()
        warm.append(time.perf_counter() - t0)
    img = res.images[0]
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    from PIL import Image
    Image.fromarray(img).save(out.with_suffix(".png"))
    out.write_text(json.dumps({
        "gpu": torch.cuda.get_device_name(0), "vram_total_gb": round(torch.cuda.get_device_properties(0).total_memory / 2**30, 1),
        "peak_vram_gb": round(torch.cuda.max_memory_allocated() / 2**30, 2), "size": a.size, "steps": 4,
        "cold_s": round(cold, 2), "warm_s": [round(x, 2) for x in warm],
        "torch": torch.__version__, "cuda": torch.version.cuda, "python": platform.python_version(),
        "diffusers": _ver("diffusers"), "transformers": _ver("transformers"), "accelerate": _ver("accelerate"),
        "dtype": res.meta["dtype"], "guidance": res.meta["guidance"], "model_dir": res.meta["model_dir"],
        "progress_events": len(steps), "progress_events_expected": 4 * (a.runs + 1),
        "image_shape": list(img.shape),
        "note": "inspect the PNG manually: a non-crashing run does not prove prompt fidelity"}, indent=2))
    print("wrote", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
