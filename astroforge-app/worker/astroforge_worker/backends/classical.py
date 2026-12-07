"""CPU classical image operations (OpenCV). Real, deterministic, no weights.

These are NOT generative-AI edits: Telea inpainting only propagates surrounding
texture, Lanczos upscaling adds no new detail. They are the fallback tier and the
pixel-locked compositing layer used by future AI inpainting backends.
"""
from __future__ import annotations

import cv2
import numpy as np

from ..backend import OpContext, OpResult
from ..errors import ValidationError


def _composite_locked(orig: np.ndarray, new: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Pixel-lock: everything outside mask is byte-identical to the original."""
    out = orig.copy()
    out[mask > 0] = new[mask > 0]
    return out


class ClassicalBackend:
    name = "opencv-classical"
    kind = "classical"
    license = "Apache-2.0 (OpenCV)"
    operations = ("image.inpaint", "image.outpaint", "image.upscale", "image.denoise", "image.adjust")

    def available(self):
        return True, ""

    def run(self, op, ctx: OpContext, inputs):
        ctx.progress(0, 1)
        img = inputs["image"]
        p = ctx.params
        if op == "image.inpaint":
            mask = inputs["mask"]
            if not mask.any():
                raise ValidationError("mask is empty", "paint the region to remove/replace in white")
            radius = int(p.get("radius", 3))
            filled = cv2.inpaint(cv2.cvtColor(img, cv2.COLOR_RGB2BGR), mask, radius, cv2.INPAINT_TELEA)
            res = _composite_locked(img, cv2.cvtColor(filled, cv2.COLOR_BGR2RGB), mask)
        elif op == "image.outpaint":
            t, b, l, r = (int(p.get(k, 0)) for k in ("top", "bottom", "left", "right"))
            if min(t, b, l, r) < 0 or max(t, b, l, r) == 0:
                raise ValidationError("outpaint needs non-negative margins, at least one > 0")
            if (img.shape[0] + t + b) * (img.shape[1] + l + r) > 64 * 1024 * 1024:
                raise ValidationError("outpainted canvas too large")
            big = cv2.copyMakeBorder(img, t, b, l, r, cv2.BORDER_REFLECT_101)
            mask = np.full(big.shape[:2], 255, np.uint8)
            mask[t:t + img.shape[0], l:l + img.shape[1]] = 0
            filled = cv2.inpaint(cv2.cvtColor(big, cv2.COLOR_RGB2BGR), mask, 5, cv2.INPAINT_TELEA)
            res = _composite_locked(big, cv2.cvtColor(filled, cv2.COLOR_BGR2RGB), mask)
        elif op == "image.upscale":
            f = float(p.get("factor", 2))
            if not (1 < f <= 4):
                raise ValidationError("factor must be in (1, 4]")
            if img.shape[0] * img.shape[1] * f * f > 64 * 1024 * 1024:
                raise ValidationError("upscaled image too large")
            res = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_LANCZOS4)
        elif op == "image.denoise":
            s = float(p.get("strength", 5))
            res = cv2.cvtColor(cv2.fastNlMeansDenoisingColored(
                cv2.cvtColor(img, cv2.COLOR_RGB2BGR), None, s, s, 7, 21), cv2.COLOR_BGR2RGB)
        elif op == "image.adjust":
            x = img.astype(np.float32) / 255.0
            x = x * float(p.get("exposure", 1.0))
            c = float(p.get("contrast", 1.0))
            x = (x - 0.5) * c + 0.5
            gray = x.mean(axis=2, keepdims=True)
            x = gray + (x - gray) * float(p.get("saturation", 1.0))
            w = float(p.get("warmth", 0.0))  # -1 cool .. +1 warm
            x[..., 0] *= 1 + 0.15 * w
            x[..., 2] *= 1 - 0.15 * w
            res = (np.clip(x, 0, 1) * 255 + 0.5).astype(np.uint8)
        else:
            raise ValidationError(f"unsupported op {op}")
        ctx.progress(1, 1)
        return OpResult([res], {"backend": self.name, "kind": self.kind})
