"""Model configuration for the FLUX.2 klein 4B backend, kept apart from the application logic.

Everything here is either a fact from the model card / diffusers source or a *configurable* threshold. No
value below is a measurement: thresholds are gates the operator may tune with environment variables, and
they are only enforced when the host actually reports the value (unknown => reported, not blocked).
"""
from __future__ import annotations

import os
from dataclasses import dataclass

REPO_ID = "black-forest-labs/FLUX.2-klein-4B"   # 4B only. The 9B klein variant is non-commercial: never substitute.

# Dimensions must be divisible by vae_scale_factor*2 (=16 for the 8x VAE). diffusers only warns and resizes
# otherwise, which would silently change the output size.
DIM_MULTIPLE, DIM_MIN, DIM_MAX = 16, 256, 2048
MAX_IMAGES = 4
MAX_STEPS = 50
MAX_GUIDANCE = 20.0
DEFAULT_STEPS = 4        # HF model card snippet: num_inference_steps=4 (pipeline default is 50)
DEFAULT_GUIDANCE = 1.0   # model card snippet: guidance_scale=1.0. Distilled model: guidance > 1 is ignored by diffusers
DEFAULT_WIDTH = DEFAULT_HEIGHT = 1024

# Host gates. Defaults mirror the existing remote preflight thresholds (remote/preflight.py); they are not a
# measured requirement for this backend. Override per host with the environment variables below.
DEFAULT_MIN_VRAM_GIB = 12.0
DEFAULT_MIN_RAM_GIB = 24.0
ENV_MIN_VRAM = "TELLPAINT_FLUX2_MIN_VRAM_GIB"
ENV_MIN_RAM = "TELLPAINT_FLUX2_MIN_RAM_GIB"
ENV_WEIGHTS_DIR = "TELLPAINT_FLUX2_KLEIN_DIR"


@dataclass(frozen=True)
class Thresholds:
    min_vram_gib: float
    min_ram_gib: float


def _threshold(env: str, default: float) -> float:
    from ..errors import ValidationError  # local import keeps this module import-light

    raw = os.environ.get(env)
    if raw is None or raw.strip() == "":
        return default
    try:
        v = float(raw)
    except ValueError as e:
        raise ValidationError(f"{env} must be a number of GiB, got {raw!r}") from e
    if not (v >= 0) or v != v or v == float("inf"):  # rejects negative, NaN, inf
        raise ValidationError(f"{env} must be a finite number >= 0, got {raw!r}")
    return v


def thresholds_from_env() -> Thresholds:
    """Read the gates from the environment. Raises ValidationError for malformed values (never silently)."""
    return Thresholds(min_vram_gib=_threshold(ENV_MIN_VRAM, DEFAULT_MIN_VRAM_GIB),
                      min_ram_gib=_threshold(ENV_MIN_RAM, DEFAULT_MIN_RAM_GIB))


def validate_limits() -> list[str]:
    """Self-consistency of the static model limits (used by tests and the diagnostics report)."""
    problems = []
    if DIM_MIN % DIM_MULTIPLE or DIM_MAX % DIM_MULTIPLE:
        problems.append("dimension bounds must be multiples of DIM_MULTIPLE")
    if not (DIM_MIN <= DEFAULT_WIDTH <= DIM_MAX and DIM_MIN <= DEFAULT_HEIGHT <= DIM_MAX):
        problems.append("default dimensions outside bounds")
    if DEFAULT_WIDTH % DIM_MULTIPLE or DEFAULT_HEIGHT % DIM_MULTIPLE:
        problems.append("default dimensions not a multiple of DIM_MULTIPLE")
    if not (1 <= DEFAULT_STEPS <= MAX_STEPS) or not (1 <= MAX_IMAGES):
        problems.append("step/image limits inconsistent")
    return problems
