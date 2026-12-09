"""FLUX.2 [klein] 4B text-to-image via diffusers (``Flux2KleinPipeline``).

STATUS: UNVALIDATED. The call signature was checked against the diffusers docs (Context7,
pipeline_flux2_klein.py) and the adapter is covered by mocked tests, but it has NEVER been executed
against real weights (no GPU / weights on the dev machine). ``validated`` stays False until a measured
run (scripts/validate_flux2.py) is reviewed; while False the registry never auto-selects it and an
explicit request needs ``allow_unvalidated=true``.

Never downloads: loads only from TELLPAINT_FLUX2_KLEIN_DIR or an existing local HF-cache snapshot,
with ``local_files_only=True`` and HF_HUB_OFFLINE forced on. There is no fallback to any other model.
"""
from __future__ import annotations

import importlib.util
import json
import os
import threading
from pathlib import Path

import numpy as np

from ..backend import OpContext, OpResult
from ..errors import BackendUnavailable, ValidationError

REPO_ID = "black-forest-labs/FLUX.2-klein-4B"

# Limits enforced before any model work. Dimensions must be divisible by vae_scale_factor*2 (=16 for
# the 8x VAE; diffusers only *warns and resizes* otherwise, which would silently change the output size).
DIM_MULTIPLE, DIM_MIN, DIM_MAX = 16, 256, 2048
MAX_IMAGES = 4
MAX_STEPS = 50
MAX_GUIDANCE = 20.0
DEFAULT_STEPS = 4        # HF model card snippet: num_inference_steps=4 (pipeline default is 50); not yet run here
DEFAULT_GUIDANCE = 1.0   # model card snippet: guidance_scale=1.0 (pipeline default 4.0). model_index.json has
                         # is_distilled=true and diffusers only *warns* and ignores guidance_scale>1 for distilled models


def _hub_cache() -> Path:
    if os.environ.get("HF_HUB_CACHE"):
        return Path(os.environ["HF_HUB_CACHE"])
    return Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"


def missing_components(d: Path) -> list[str]:
    """Names of snapshot parts absent from ``d`` (empty list = complete). Reads only small JSON files.

    A snapshot copied to another machine can be partial; checking model_index.json alone would pass it and
    fail late inside from_pretrained. Checks: each non-null component dir listed in model_index.json is a
    non-empty dir, and every shard named by a ``*.safetensors.index.json`` weight_map exists.
    """
    idx = d / "model_index.json"
    if not d.is_dir() or not idx.is_file():
        return ["model_index.json"]
    try:
        meta = json.loads(idx.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ["model_index.json (unreadable)"]
    missing: list[str] = []
    for key, val in meta.items():
        if key.startswith("_") or not (isinstance(val, list) and len(val) == 2 and val[0]):
            continue  # metadata or an optional component set to null
        sub = d / key
        if not sub.is_dir() or not any(f.is_file() for f in sub.iterdir()):
            missing.append(key + "/")
            continue
        for index in sub.glob("*.safetensors.index.json"):
            try:
                shards = set(json.loads(index.read_text(encoding="utf-8")).get("weight_map", {}).values())
            except (OSError, ValueError, AttributeError):
                missing.append(f"{key}/{index.name} (unreadable)")
                continue
            missing += [f"{key}/{s}" for s in sorted(shards) if not (sub / s).is_file()]
    return missing


def _complete(d: Path) -> bool:
    return not missing_components(d)


def _local_model_dir() -> str | None:
    env = os.environ.get("TELLPAINT_FLUX2_KLEIN_DIR")
    if env:
        return env if _complete(Path(env)) else None  # explicit dir that is incomplete => unavailable
    repo = _hub_cache() / ("models--" + REPO_ID.replace("/", "--"))
    ref = repo / "refs" / "main"
    snaps = repo / "snapshots"
    if ref.is_file():  # honour the cache's own pointer rather than guessing by name
        cand = snaps / ref.read_text().strip()
        if _complete(cand):
            return str(cand)
    if snaps.is_dir():
        for p in sorted((p for p in snaps.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime, reverse=True):
            if _complete(p):
                return str(p)
    return None


def _import_torch():
    import torch
    return torch


def _import_pipeline_cls():
    from diffusers import Flux2KleinPipeline
    return Flux2KleinPipeline


def _int(p: dict, key: str, default: int) -> int:
    v = p.get(key, default)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or int(v) != v:
        raise ValidationError(f"flux2: {key} must be an integer")
    return int(v)


def validate_params(p: dict) -> dict:
    """Validate and normalise generation params. Raises ValidationError; touches no model."""
    prompt = p.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValidationError("flux2: prompt must be a non-empty string")
    w, h = _int(p, "width", 1024), _int(p, "height", 1024)
    for name, v in (("width", w), ("height", h)):
        if not (DIM_MIN <= v <= DIM_MAX) or v % DIM_MULTIPLE:
            raise ValidationError(f"flux2: {name} must be a multiple of {DIM_MULTIPLE} in {DIM_MIN}..{DIM_MAX}")
    steps, n = _int(p, "steps", DEFAULT_STEPS), _int(p, "num_images", 1)
    if not (1 <= steps <= MAX_STEPS):
        raise ValidationError(f"flux2: steps must be 1..{MAX_STEPS}")
    if not (1 <= n <= MAX_IMAGES):
        raise ValidationError(f"flux2: num_images must be 1..{MAX_IMAGES}")
    g = p.get("guidance", DEFAULT_GUIDANCE)
    if isinstance(g, bool) or not isinstance(g, (int, float)) or not (0 <= g <= MAX_GUIDANCE):
        raise ValidationError(f"flux2: guidance must be a number in 0..{MAX_GUIDANCE}")
    seed = p.get("seed")
    if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int) or seed < 0):
        raise ValidationError("flux2: seed must be a non-negative integer")
    return {"prompt": prompt, "width": w, "height": h, "steps": steps, "num_images": n,
            "guidance": float(g), "seed": seed}


class Flux2KleinBackend:
    name = "flux2-klein-4b"
    kind = "ai"
    license = "Apache-2.0 (HF model card + repo LICENSE.md verified 2026-12-06; model card adds acceptable-use terms)"
    operations = ("image.generate",)
    validated = False  # flip only after a reviewed real-hardware run; see module docstring
    # Declared minimums, from docs/FLUX2_READINESS.md (vendor figure 13 GB VRAM; ~15 GiB of weights offloaded to RAM).
    # They are compared only against MEASURED resources; an unmeasured resource never blocks.
    requirements = {"min_vram_gib": 12.0, "min_ram_gib": 24.0}
    _PACKAGES = ("torch", "diffusers", "transformers", "accelerate")

    def __init__(self):
        self._pipe = None
        self._dtype_name = None
        self._lock = threading.Lock()

    def available(self):
        for m in ("torch", "diffusers", "transformers", "accelerate"):
            if importlib.util.find_spec(m) is None:
                return False, f"python package '{m}' not installed (pip install .[flux2])"
        if _local_model_dir() is None:
            env = os.environ.get("TELLPAINT_FLUX2_KLEIN_DIR")
            gap = f" (TELLPAINT_FLUX2_KLEIN_DIR is incomplete, missing: {', '.join(missing_components(Path(env))[:6])})" if env else ""
            return False, "weights not present locally" + gap + " (set TELLPAINT_FLUX2_KLEIN_DIR to a complete snapshot; never auto-downloaded)"
        if not _import_torch().cuda.is_available():
            return False, "no CUDA GPU (CPU run of ~13 GB pipeline is impractical; refusing)"
        return True, ""

    def checks(self) -> dict:
        """Per-stage status for the UI. Cheap: never loads weights or builds a pipeline."""
        have_torch = importlib.util.find_spec("torch") is not None
        missing = [m for m in self._PACKAGES if importlib.util.find_spec(m) is None]
        out = {"installed": {"ok": have_torch, "detail": "" if have_torch else
                             "The inference runtime (torch) is not installed (pip install .[flux2])."},
               "dependencies": {"ok": not missing, "detail": "" if not missing else
                                "Python packages not installed: " + ", ".join(missing) + " (pip install .[flux2])."}}
        d = _local_model_dir()
        out["weights"] = {"ok": d is not None, "detail": "" if d else
                          "Model weights not present locally (set TELLPAINT_FLUX2_KLEIN_DIR to a complete "
                          "snapshot; never auto-downloaded)."}
        if not have_torch:
            out["hardware"] = {"ok": None, "detail": "Not checked: torch is not installed."}
        else:
            try:
                cuda = bool(_import_torch().cuda.is_available())
                out["hardware"] = {"ok": cuda, "detail": "" if cuda else "No CUDA GPU available."}
            except Exception as e:  # noqa: BLE001 - a broken torch install must not break capabilities
                out["hardware"] = {"ok": None, "detail": f"Not checked: torch import failed ({type(e).__name__})."}
        out["validation"] = {"ok": bool(self.validated), "detail": "" if self.validated else
                             "NOT validated on real hardware."}
        out["initialization"] = {"ok": self._pipe is not None, "detail": "" if self._pipe is not None else "Not loaded."}
        return out

    def _load(self):
        with self._lock:
            if self._pipe is not None:
                return self._pipe
            os.environ["HF_HUB_OFFLINE"] = "1"  # belt and braces: no network even if a code path ignores local_files_only
            torch = _import_torch()
            dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
            try:
                pipe = _import_pipeline_cls().from_pretrained(_local_model_dir(), torch_dtype=dtype,
                                                              local_files_only=True)
                pipe.enable_model_cpu_offload()  # moves submodules to the CUDA device on demand
            except Exception as e:
                raise BackendUnavailable(f"failed to load FLUX.2 klein from local files: {e}",
                                         "check the snapshot is complete and diffusers is recent enough for Flux2KleinPipeline") from e
            self._dtype_name = str(dtype).replace("torch.", "")
            self._pipe = pipe
            return pipe

    def run(self, op, ctx: OpContext, inputs):
        if op not in self.operations:
            raise ValidationError(f"{self.name} does not support {op}")
        q = validate_params(ctx.params)  # cheap checks first: bad params never trigger a model load
        ok, why = self.available()
        if not ok:
            raise BackendUnavailable(why)
        ctx.check_cancel()
        torch = _import_torch()
        pipe = self._load()
        steps = q["steps"]

        def on_step(_pipe, i, _t, kw):
            ctx.check_cancel()  # raises Cancelled; propagates out of the pipeline call
            ctx.progress(min(i + 1, steps), steps)
            return kw

        gen = None if q["seed"] is None else torch.Generator("cpu").manual_seed(q["seed"])
        try:
            out = pipe(prompt=q["prompt"], height=q["height"], width=q["width"], num_inference_steps=steps,
                       guidance_scale=q["guidance"], num_images_per_prompt=q["num_images"], generator=gen,
                       output_type="pil", callback_on_step_end=on_step)
        except torch.cuda.OutOfMemoryError as e:
            torch.cuda.empty_cache()
            raise BackendUnavailable("CUDA out of memory during FLUX.2 klein generation",
                                     "lower width/height/num_images or free GPU memory") from e
        images = [np.asarray(im.convert("RGB")) for im in out.images]
        return OpResult(images, {"backend": self.name, "kind": self.kind, "validated": self.validated,
                                 "warning": "FLUX.2 klein adapter not yet validated on real hardware",
                                 "seed": q["seed"], "steps": steps, "guidance": q["guidance"],
                                 # distilled pipeline ignores guidance_scale > 1 (diffusers check_inputs warns)
                                 "guidance_ignored": q["guidance"] > 1.0,
                                 "dtype": self._dtype_name, "model_dir": _local_model_dir()})
