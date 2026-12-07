"""SDXS-512-0.9 one-step text-to-image via ONNX Runtime (CPU). DEV-ONLY FIXTURE.

Licence status: source model IDKiro/sdxs-512-0.9 is tagged openrail++ but was distilled from SD Turbo and its
card warns of "possible commercial and copyright risks"; the ONNX conversion (lemonteaa/sdxs-onnx) declares
no licence. NOT on the commercial allowlist: never ship. Selected only with params.allow_dev=true.
Never downloads: expects files in ASTROFORGE_SDXS_ONNX_DIR (default D:/AstroForge-models/sdxs-onnx-devonly).

Scheduler: PNDM, trailing spacing, epsilon prediction, 1 step -> closed-form diffusers `_get_prev_sample`.
"""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import numpy as np

from ..backend import OpContext, OpResult
from ..errors import BackendUnavailable, ValidationError

DEFAULT_DIR = "D:/AstroForge-models/sdxs-onnx-devonly"
_REQUIRED = ("text_encoder/model.onnx", "unet/model.onnx", "vae_decoder/model.onnx", "tokenizer/vocab.json")
VAE_SCALE = 0.18215


def model_dir() -> Path:
    return Path(os.environ.get("ASTROFORGE_SDXS_ONNX_DIR", DEFAULT_DIR))


def one_step_prev_sample(sample: np.ndarray, eps: np.ndarray, t: int = 999,
                         beta_start=0.00085, beta_end=0.012, n=1000) -> np.ndarray:
    """diffusers PNDMScheduler._get_prev_sample for a single trailing step (prev alpha = alphas_cumprod[0])."""
    betas = np.linspace(beta_start ** 0.5, beta_end ** 0.5, n, dtype=np.float64) ** 2
    ac = np.cumprod(1.0 - betas)
    a_t, a_prev = ac[t], ac[0]
    b_t, b_prev = 1 - a_t, 1 - a_prev
    sample_coeff = (a_prev / a_t) ** 0.5
    denom = a_t * b_prev ** 0.5 + (a_t * b_t * a_prev) ** 0.5
    return sample_coeff * sample - (a_prev - a_t) * eps / denom


class SdxsOnnxBackend:
    name = "sdxs-onnx-devonly"
    kind = "dev"
    license = "DEV-ONLY (openrail++ source distilled from SD Turbo; conversion unlicensed) - do not ship"
    operations = ("image.generate",)
    _sess = None

    def available(self):
        for m in ("onnxruntime", "transformers"):
            if importlib.util.find_spec(m) is None:
                return False, f"python package '{m}' not installed"
        missing = [f for f in _REQUIRED if not (model_dir() / f).is_file()]
        if missing:
            return False, f"model files missing in {model_dir()}: {missing[:2]} (not auto-downloaded)"
        return True, ""

    def _load(self):
        if self._sess is None:
            import onnxruntime as ort
            from transformers import CLIPTokenizer
            d = model_dir()
            so = ort.SessionOptions()
            so.intra_op_num_threads = os.cpu_count() or 4
            mk = lambda p: ort.InferenceSession(str(d / p / "model.onnx"), so, providers=["CPUExecutionProvider"])
            self._sess = {"tok": CLIPTokenizer.from_pretrained(str(d / "tokenizer")),
                          "te": mk("text_encoder"), "unet": mk("unet"), "vae": mk("vae_decoder")}
        return self._sess

    @staticmethod
    def _feed(sess, **vals):
        out = {}
        for i in sess.get_inputs():
            v = np.asarray(vals[i.name])
            out[i.name] = v.astype({"tensor(int64)": np.int64, "tensor(int32)": np.int32,
                                    "tensor(float)": np.float32, "tensor(float16)": np.float16}[i.type])
        return out

    def run(self, op, ctx: OpContext, inputs):
        ok, why = self.available()
        if not ok:
            raise BackendUnavailable(why)
        p = ctx.params
        w, h = int(p.get("width", 512)), int(p.get("height", 512))
        n = int(p.get("num_images", 1))
        if not (256 <= w <= 768 and 256 <= h <= 768) or w % 8 or h % 8:
            raise ValidationError("sdxs: width/height must be multiples of 8 in 256..768 (model trained at 512)")
        if not (1 <= n <= 4):
            raise ValidationError("sdxs: num_images must be 1..4")
        s = self._load()
        ids = s["tok"](p["prompt"], padding="max_length", max_length=77, truncation=True, return_tensors="np")["input_ids"]
        emb = s["te"].run(None, self._feed(s["te"], input_ids=ids))[0]
        images = []
        for i in range(n):
            ctx.check_cancel()
            rng = np.random.default_rng(None if p.get("seed") is None else int(p["seed"]) + i)
            lat = rng.standard_normal((1, 4, h // 8, w // 8)).astype(np.float32)
            eps = s["unet"].run(None, self._feed(s["unet"], sample=lat, timestep=np.array([999]),
                                                  encoder_hidden_states=emb))[0]
            lat = one_step_prev_sample(lat.astype(np.float64), eps.astype(np.float64)).astype(np.float32)
            img = s["vae"].run(None, self._feed(s["vae"], latent_sample=lat / VAE_SCALE))[0][0]
            img = np.clip(img.transpose(1, 2, 0) / 2 + 0.5, 0, 1)
            images.append((img * 255 + 0.5).astype(np.uint8))
            ctx.progress(i + 1, n)
        return OpResult(images, {"backend": self.name, "kind": self.kind, "warning": "dev-only model; not licence-cleared"})
