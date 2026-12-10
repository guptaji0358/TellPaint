"""FLUX.2 [klein] 4B text-to-image via diffusers (``Flux2KleinPipeline``).

STATUS: UNVALIDATED. The call signature was checked against the diffusers docs and source and the adapter is
covered by mocked tests, but it has NEVER been executed against real weights (no GPU / weights on the dev
machine). ``validated`` stays False until a measured run (scripts/validate_flux2.py) is reviewed; while False
the registry never auto-selects it and an explicit request needs ``allow_unvalidated=true``.

Layout: model constants live in ``flux2_klein_config``; host probes live in ``resources``; this module holds only
the adapter logic. Never downloads: loads only from TELLPAINT_FLUX2_KLEIN_DIR or an existing local HF-cache
snapshot, with ``local_files_only=True`` and HF_HUB_OFFLINE forced on. No fallback to any other model.
"""
from __future__ import annotations

import importlib.util
import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from .. import resources
from ..backend import OpContext, OpResult
from ..errors import BackendUnavailable, ValidationError
from ..lifecycle import ModelLifecycle, State
from .flux2_klein_config import (  # re-exported: tests and tooling import these names from this module
    DEFAULT_GUIDANCE, DEFAULT_HEIGHT, DEFAULT_STEPS, DEFAULT_WIDTH, DIM_MAX, DIM_MIN, DIM_MULTIPLE, ENV_MIN_RAM,
    ENV_MIN_VRAM, ENV_WEIGHTS_DIR, MAX_GUIDANCE, MAX_IMAGES, MAX_STEPS, REPO_ID, thresholds_from_env, validate_limits)

ENV_MIN_VRAM_NAME, ENV_MIN_RAM_NAME = ENV_MIN_VRAM, ENV_MIN_RAM

log = logging.getLogger("tellpaint.worker.flux2_klein")
PACKAGES = ("torch", "diffusers", "transformers", "accelerate")


def _hub_cache() -> Path:
    if os.environ.get("HF_HUB_CACHE"):
        return Path(os.environ["HF_HUB_CACHE"])
    return Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"


def missing_components(d: Path) -> list[str]:
    """Names of snapshot parts absent from ``d`` (empty list = complete). Reads only small JSON files.

    Checks each non-null component dir listed in model_index.json is a non-empty dir, and every shard named by a
    ``*.safetensors.index.json`` weight_map exists. A partial copy must not pass and fail late in from_pretrained.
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
    env = os.environ.get(ENV_WEIGHTS_DIR)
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
    w, h = _int(p, "width", DEFAULT_WIDTH), _int(p, "height", DEFAULT_HEIGHT)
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


MAX_REFERENCES = 3  # extra reference images on image.edit (the pipeline accepts a list; 3 is this adapter's cap)
EDIT_OP = "image.edit"


def validate_edit_params(p: dict, src_hw: tuple[int, int]) -> dict:
    """Validate image.edit params against the source size. Touches no model.

    Output size defaults to the source size snapped DOWN to the 16-pixel grid, so the output is not
    silently resized. Mask-conditioned editing is refused: the verified Klein call has no mask argument.
    """
    if p.get("mask") not in (None, ""):
        raise ValidationError("flux2: mask-conditioned editing is not supported by the FLUX.2 klein adapter",
                              "use image.inpaint (classical, pixel-locked) or remove the mask parameter")
    src_h, src_w = src_hw
    for name, v in (("source image width", src_w), ("source image height", src_h)):
        if not (DIM_MIN <= v <= DIM_MAX):
            raise ValidationError(f"flux2: {name} {v} is outside {DIM_MIN}..{DIM_MAX}",
                                  "resize or crop the source image before editing")
    snap = lambda v: (v // DIM_MULTIPLE) * DIM_MULTIPLE
    merged = dict(p)
    merged.setdefault("width", snap(src_w))
    merged.setdefault("height", snap(src_h))
    return validate_params(merged)


def validate_references(refs) -> list:
    if refs is None:
        return []
    if not isinstance(refs, list) or len(refs) > MAX_REFERENCES:
        raise ValidationError(f"flux2: references must be a list of at most {MAX_REFERENCES} images")
    return refs


class Flux2KleinBackend:
    name = "flux2-klein-4b"
    kind = "ai"
    license = "Apache-2.0 (HF model card + repo LICENSE.md verified 2026-12-06; model card adds acceptable-use terms)"
    operations = ("image.generate", "image.edit")
    validated = False  # flip only after a reviewed real-hardware run; see module docstring
    # Declared minimums, from docs/FLUX2_READINESS.md (vendor figure 13 GB VRAM; ~15 GiB of weights offloaded to RAM).
    # They are compared only against MEASURED resources; an unmeasured resource never blocks.
    requirements = {"min_vram_gib": 12.0, "min_ram_gib": 24.0}
    _PACKAGES = ("torch", "diffusers", "transformers", "accelerate")

    def __init__(self, dtype: str | None = None, on_event=None):
        # dtype None keeps the production default (bf16 when CUDA reports support, else fp16).
        # "float16" forces fp16 with no fallback to bf16 (used by the Task 15 load test only).
        if dtype not in (None, "float16", "bfloat16"):
            raise ValidationError(f"flux2: unsupported dtype {dtype!r}")
        self._dtype_policy = dtype
        self._life = ModelLifecycle(self.name, on_event)  # owns the cached pipeline and its state
        self._gen_lock = threading.Lock()                 # one generation at a time on the shared pipeline
        self._dtype_name = None
        self._device: dict[str, Any] = {}

    @property
    def state(self) -> State:
        return self._life.state

    def _torch_or_none(self):
        try:
            return _import_torch()
        except Exception:
            return None

    def diagnostics(self) -> dict[str, Any]:
        """Full readiness report. Read-only: loads no weights, allocates no GPU memory, downloads nothing."""
        report: dict[str, Any] = {"backend": self.name, "validated": self.validated, "checks": {}, "ok": False,
                                  "reason": "", "thresholds": None, "resources": None}
        checks = report["checks"]
        missing_pkgs = [m for m in PACKAGES if importlib.util.find_spec(m) is None]
        checks["packages"] = {"ok": not missing_pkgs, "missing": missing_pkgs}
        if missing_pkgs:
            report["reason"] = f"python package '{missing_pkgs[0]}' not installed (pip install .[flux2])"
            return self._finish(report)

        env_dir = os.environ.get(ENV_WEIGHTS_DIR)
        local = _local_model_dir()
        incomplete = missing_components(Path(env_dir)) if env_dir and local is None else []
        checks["weights"] = {"ok": local is not None, "dir": local, "missing": incomplete[:6]}
        if local is None:
            gap = f" (TELLPAINT_FLUX2_KLEIN_DIR is incomplete, missing: {', '.join(incomplete[:6])})" if incomplete else ""
            report["reason"] = ("weights not present locally" + gap +
                                f" (set {ENV_WEIGHTS_DIR} to a complete snapshot; never auto-downloaded)")
            return self._finish(report)

        torch = self._torch_or_none()
        probe = resources.probe(torch)
        report["resources"] = probe
        try:
            thr = thresholds_from_env()
        except ValidationError as e:
            report["reason"] = e.message
            report["checks"]["thresholds"] = {"ok": False, "error": e.message}
            return self._finish(report)
        report["thresholds"] = {"min_vram_gib": thr.min_vram_gib, "min_ram_gib": thr.min_ram_gib}

        gpu = probe["gpu"]
        if not gpu["cuda_available"]:
            checks["cuda"] = {"ok": False, "error": gpu.get("error")}
            report["reason"] = "no CUDA GPU (CPU run of the ~13 GB pipeline is not supported; refusing)"
            return self._finish(report)
        checks["cuda"] = {"ok": True, "devices": len(gpu["devices"])}

        # VRAM / RAM gates: enforced only on measured values. Unknown values are reported and logged, not blocked.
        dev0 = gpu["devices"][0] if gpu["devices"] else {}
        vram = dev0.get("vram_total_gib")
        vram_ok = vram is None or vram >= thr.min_vram_gib
        checks["vram"] = {"ok": vram_ok, "total_gib": vram, "min_gib": thr.min_vram_gib,
                          "measured": vram is not None}
        ram = probe["ram"]
        ram_total = ram.get("total_gib")
        ram_ok = ram_total is None or ram_total >= thr.min_ram_gib
        checks["ram"] = {"ok": ram_ok, "total_gib": ram_total, "available_gib": ram.get("available_gib"),
                         "min_gib": thr.min_ram_gib, "measured": ram_total is not None}
        if not vram_ok:
            report["reason"] = (f"insufficient VRAM: device 0 has {vram} GiB, configured minimum {thr.min_vram_gib:g} GiB "
                                f"(override with {ENV_MIN_VRAM_NAME})")
        elif not ram_ok:
            report["reason"] = (f"insufficient system RAM: {ram_total} GiB, configured minimum {thr.min_ram_gib:g} GiB; "
                                f"CPU offload keeps inactive weights in RAM (override with {ENV_MIN_RAM_NAME})")
        else:
            report["ok"] = True
            if vram is None:
                log.warning("flux2: VRAM not measurable (%s); not enforcing the VRAM gate", gpu.get("error"))
        return self._finish(report)

    def _finish(self, report: dict[str, Any]) -> dict[str, Any]:
        report["ok"] = bool(report["ok"]) and not report["reason"]
        log.info("flux2 availability: ok=%s reason=%s", report["ok"], report["reason"] or "-")
        return report

    def available(self):
        rep = self.diagnostics()
        return rep["ok"], rep["reason"]

    def is_loaded(self) -> bool:
        """True once weights are resident in this worker process. Never loads anything."""
        return self._life.state is State.READY

    def checks(self) -> dict:
        """Per-check status for the UI. Cheap: no weights are loaded; torch is imported only if installed."""
        missing = [m for m in ("torch", "diffusers", "transformers", "accelerate") if importlib.util.find_spec(m) is None]
        out = {"dependencies": {"ok": not missing,
                                "detail": "torch, diffusers, transformers, accelerate importable" if not missing
                                else "missing: " + ", ".join(missing) + " (pip install .[flux2])"}}
        local = _local_model_dir()
        out["weights"] = {"ok": local is not None,
                          "detail": f"complete local snapshot: {local}" if local else
                          "not present locally (set TELLPAINT_FLUX2_KLEIN_DIR; never auto-downloaded)"}
        if missing:
            out["hardware"] = {"ok": None, "detail": "not checked: dependencies missing"}
        else:
            cuda = bool(_import_torch().cuda.is_available())
            out["hardware"] = {"ok": cuda, "detail": "CUDA GPU available" if cuda else "no CUDA GPU detected"}
        out["validation"] = {"ok": bool(self.validated),
                             "detail": "validated on real hardware" if self.validated else
                             "NOT validated on real hardware; never selected by default"}
        out["initialization"] = {"ok": self.is_loaded(),
                                 "detail": "weights loaded in this worker" if self.is_loaded() else
                                 "not loaded (loads on first generate)"}
        return out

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
        out["initialization"] = {"ok": self.is_loaded(), "detail": "" if self.is_loaded() else "Not loaded."}
        return out

    def _load(self):
        """Return the cached pipeline, loading it at most once. A failed load is retried on the next call."""
        def loader():
            os.environ["HF_HUB_OFFLINE"] = "1"  # belt and braces: no network even if a code path ignores local_files_only
            torch = _import_torch()
            if self._dtype_policy == "float16":
                dtype = torch.float16
            elif self._dtype_policy == "bfloat16":
                dtype = torch.bfloat16
            else:
                dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
            path = _local_model_dir()
            t0 = time.monotonic()
            try:
                pipe = _import_pipeline_cls().from_pretrained(path, torch_dtype=dtype, local_files_only=True)
                pipe.enable_model_cpu_offload()  # moves submodules to the CUDA device on demand
            except Exception as e:
                log.error("flux2 load failed from %s: %s", path, e)
                raise BackendUnavailable(f"failed to load FLUX.2 klein from local files: {e}",
                                         "check the snapshot is complete and diffusers is recent enough for Flux2KleinPipeline") from e
            self._dtype_name = str(dtype).replace("torch.", "")
            gpu = resources.cuda_devices(torch)
            self._device = gpu["devices"][0] if gpu["devices"] else {}
            log.info("flux2 loaded in %.1fs dtype=%s device=%s", time.monotonic() - t0, self._dtype_name,
                     self._device.get("name"))
            return pipe
        return self._life.initialize(loader)

    def unload(self) -> bool:
        """Release the pipeline and GPU cache. Refused while a generation holds a lease."""
        def release(pipe):
            try:
                torch = _import_torch()
                del pipe
                torch.cuda.empty_cache()
            except Exception:
                pass
        return self._life.unload(release)

    def run(self, op, ctx: OpContext, inputs):
        if op not in self.operations:
            raise ValidationError(f"{self.name} does not support {op}")
        if op == EDIT_OP:
            return self._run_edit(ctx, inputs)
        q = validate_params(ctx.params)  # cheap checks first: bad params never trigger a model load
        return self._generate(ctx, q, pipe_inputs={}, meta_extra={"op": op})

    def _run_edit(self, ctx: OpContext, inputs):
        src = inputs.get("image")
        if src is None:
            raise ValidationError("flux2: image.edit requires a source image")
        q = validate_edit_params(ctx.params, src.shape[:2])  # all checks before any model load
        refs = validate_references(inputs.get("references"))
        # The source is passed through the pipeline's documented image= argument (list form); the
        # original input array is never modified.
        from PIL import Image
        conditioning = [Image.fromarray(src)] + [Image.fromarray(r) for r in refs]
        return self._generate(ctx, q, pipe_inputs={"image": conditioning},
                              meta_extra={"op": EDIT_OP, "edit_mode": "image_conditioned",
                                          "source": {"width": int(src.shape[1]), "height": int(src.shape[0])},
                                          "reference_count": len(refs), "mask_used": False})

    def _generate(self, ctx: OpContext, q: dict, pipe_inputs: dict, meta_extra: dict):
        # Queued requests wait for the generation lock but stay cancellable.
        while not self._gen_lock.acquire(timeout=0.1):
            ctx.check_cancel()
        try:
            return self._generate_locked(ctx, q, pipe_inputs, meta_extra)
        finally:
            self._gen_lock.release()

    def _generate_locked(self, ctx: OpContext, q: dict, pipe_inputs: dict, meta_extra: dict):
        ok, why = self.available()
        if not ok:
            raise BackendUnavailable(why, "run diagnostics() for the full resource report")
        ctx.check_cancel()
        torch = _import_torch()
        ctx.report_phase("loading_model")
        pipe = self._load()
        ctx.report_phase("ready")
        steps = q["steps"]

        def on_step(_pipe, i, _t, kw):
            ctx.check_cancel()  # raises Cancelled; propagates out of the pipeline call
            ctx.progress(min(i + 1, steps), steps)
            return kw

        gen = None if q["seed"] is None else torch.Generator("cpu").manual_seed(q["seed"])
        ctx.report_phase("generating")
        try:
            with self._life.lease() as leased:  # unload() is refused while this generation runs
                out = leased(prompt=q["prompt"], height=q["height"], width=q["width"], num_inference_steps=steps,
                             guidance_scale=q["guidance"], num_images_per_prompt=q["num_images"], generator=gen,
                             output_type="pil", callback_on_step_end=on_step, **pipe_inputs)
        except torch.cuda.OutOfMemoryError as e:
            torch.cuda.empty_cache()
            log.warning("flux2 CUDA OOM at %sx%s x%s", q["width"], q["height"], q["num_images"])
            raise BackendUnavailable("CUDA out of memory during FLUX.2 klein generation",
                                     "lower width/height/num_images or free GPU memory") from e
        images = [np.asarray(im.convert("RGB")) for im in out.images]
        meta = {"backend": self.name, "kind": self.kind, "validated": self.validated,
                                 "warning": "FLUX.2 klein adapter not yet validated on real hardware",
                                 "seed": q["seed"], "steps": steps, "guidance": q["guidance"],
                                 # distilled pipeline ignores guidance_scale > 1 (diffusers check_inputs warns)
                                 "guidance_ignored": q["guidance"] > 1.0,
                "dtype": self._dtype_name, "model_dir": _local_model_dir(),
                "device": self._device.get("name"),
                "vram_total_gib": self._device.get("vram_total_gib")}
        meta.update(meta_extra)
        return OpResult(images, meta)
