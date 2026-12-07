"""Procedural TEST backend for image.generate.

Deterministic gradient/noise art seeded from the prompt. It is NOT a generative
model and does not interpret the prompt; it exists so the Engine<->worker job,
progress, cancel and artifact pipeline can be tested without GPU or weights.
"""
from __future__ import annotations

import hashlib

import numpy as np

from ..backend import OpContext, OpResult
from ..errors import ValidationError


class ProceduralTestBackend:
    name = "procedural-test"
    kind = "test"
    license = "n/a (no model)"
    operations = ("image.generate",)

    def available(self):
        return True, ""

    def run(self, op, ctx: OpContext, inputs):
        p = ctx.params
        w, h = int(p.get("width", 512)), int(p.get("height", 512))
        n = int(p.get("num_images", 1))
        if not (64 <= w <= 2048 and 64 <= h <= 2048) or w % 8 or h % 8:
            raise ValidationError("width/height must be multiples of 8 within 64..2048")
        if not (1 <= n <= 8):
            raise ValidationError("num_images must be 1..8")
        seed = p.get("seed")
        base = int.from_bytes(hashlib.sha256(str(p["prompt"]).encode()).digest()[:4], "little")
        images = []
        for i in range(n):
            ctx.check_cancel()
            rng = np.random.default_rng((base if seed is None else int(seed)) + i)
            c0, c1 = rng.integers(0, 256, 3), rng.integers(0, 256, 3)
            t = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
            img = c0 * (1 - t) + c1 * t
            img = np.broadcast_to(img, (h, w, 3)) + rng.normal(0, 6, (h, w, 3))
            images.append(np.clip(img, 0, 255).astype(np.uint8))
            ctx.progress(i + 1, n)
        return OpResult(images, {"backend": self.name, "kind": self.kind,
                                 "warning": "procedural test image; prompt is not interpreted"})
