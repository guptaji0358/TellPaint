"""Remote GPU backend: forwards one job to a RemoteProvider (e.g. Kaggle) and returns the images it produced.

kind="remote": never auto-selected (needs backend="remote-gpu" or allow_remote=true) and never a silent fallback for a
failed local backend. Stays `validated=False` until a real remote run has been reviewed. The remote side runs the same
registry/backend code (default: flux2-klein-4b, itself unvalidated), so results are only as trustworthy as that backend.
Weights are never uploaded or downloaded by this code; the remote host must already have them.
"""
from __future__ import annotations

import io
from pathlib import Path

import numpy as np
from PIL import Image

from ..backend import OpContext, OpResult
from ..errors import RemoteUnavailable, ValidationError
from ..remote.config import RemoteConfig, load_config
from ..remote.providers import make_provider
from ..remote.session import execute

_STRIP = {"backend", "allow_test", "allow_dev", "allow_unvalidated", "allow_remote", "out_dir"}


def _png_bytes(arr: np.ndarray) -> bytes:
    b = io.BytesIO()
    Image.fromarray(arr).save(b, format="PNG")
    return b.getvalue()


class RemoteGpuBackend:
    name = "remote-gpu"
    kind = "remote"
    license = "n/a (delegates to the remote backend's own licence; weights supplied by the user on the remote side)"
    operations = ("image.generate",)
    validated = False

    def __init__(self, cfg: RemoteConfig | None = None, provider=None, sleep=None):
        self._cfg, self._provider, self._sleep = cfg, provider, sleep

    def _setup(self):
        cfg = self._cfg or load_config()
        prov = self._provider or make_provider(cfg)
        return cfg, prov

    def available(self):
        try:
            cfg, prov = self._setup()
        except ValidationError as e:
            return False, f"remote config invalid: {e.message}"
        if prov is None:
            return False, "remote execution not configured (set ASTROFORGE_REMOTE_PROVIDER; see docs/REMOTE_GPU.md)"
        return prov.check()

    def run(self, op, ctx: OpContext, inputs):
        if op not in self.operations:
            raise ValidationError(f"{self.name} does not support {op}")
        cfg, prov = self._setup()
        if prov is None:
            raise RemoteUnavailable("remote execution not configured", "set ASTROFORGE_REMOTE_PROVIDER; see docs/REMOTE_GPU.md")
        if cfg.remote_backend == "flux2-klein-4b":  # fail fast locally: bad params must not consume remote GPU quota
            from .flux2_klein import validate_params
            validate_params(ctx.params)
        params = {k: v for k, v in ctx.params.items() if k not in _STRIP}
        files: dict[str, bytes] = {}
        for name in ("image", "mask"):
            if name in inputs:
                arr = inputs[name]
                files[f"{name}.png"] = _png_bytes(arr)
                params[name] = f"inputs/{name}.png"
        spec = {"op": op, "params": params, "remote_backend": cfg.remote_backend}
        spec["params"]["allow_unvalidated"] = True  # the caller already opted in to reach this backend
        kw = {"sleep": self._sleep} if self._sleep else {}
        out, result = execute(prov, cfg, Path(ctx.workspace or "."), "inference", spec, files, ctx.progress, ctx.check_cancel, **kw)
        images = []
        for a in result["artifacts"]:
            with Image.open(out / a["file"]) as im:
                images.append(np.asarray(im.convert("RGB"), dtype=np.uint8).copy())
        meta = dict(result.get("meta", {}))
        meta.update({"remote_provider": prov.name, "remote_backend": cfg.remote_backend,
                     "warning": "executed on remote provider; remote backend validation status applies: " + str(meta.get("warning", ""))})
        return OpResult(images, meta)
