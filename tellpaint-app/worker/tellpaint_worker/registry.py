"""Model orchestration: pick a backend per operation (explicit > preference order)."""
from __future__ import annotations

from .backend import Backend
from .backends.classical import ClassicalBackend
from .backends.flux2_klein import Flux2KleinBackend
from .backends.procedural import ProceduralTestBackend
from .backends.remote_gpu import RemoteGpuBackend
from .backends.sdxs_onnx import SdxsOnnxBackend
from .errors import BackendUnavailable, ValidationError

# Preference order per operation: real AI first, then classical, then test-only.
# "test" backends need allow_test=True; "dev" (licence-uncleared) backends need allow_dev=True.
OP_SCHEMAS = {
    "image.generate": {"required": ["prompt"], "needs_image": False, "needs_mask": False},
    "image.inpaint": {"required": [], "needs_image": True, "needs_mask": True},
    "image.outpaint": {"required": [], "needs_image": True, "needs_mask": False},
    "image.upscale": {"required": [], "needs_image": True, "needs_mask": False},
    "image.denoise": {"required": [], "needs_image": True, "needs_mask": False},
    "image.adjust": {"required": [], "needs_image": True, "needs_mask": False},
}


class Registry:
    def __init__(self, backends: list[Backend] | None = None):
        self.backends = backends or [Flux2KleinBackend(), ClassicalBackend(), SdxsOnnxBackend(), ProceduralTestBackend(),
                                      RemoteGpuBackend()]

    def describe(self) -> list[dict]:
        out = []
        for b in self.backends:
            ok, why = b.available()
            out.append({"name": b.name, "kind": b.kind, "license": b.license,
                        "operations": list(b.operations), "available": ok, "reason": why,
                        "validated": bool(getattr(b, "validated", True))})
            checks = getattr(b, "checks", None)
            if callable(checks):  # optional: per-stage status without loading anything
                try:
                    out[-1]["checks"] = checks()
                except Exception as e:  # noqa: BLE001 - one broken backend must not break capabilities
                    out[-1]["checks"] = None
                    out[-1]["reason"] = out[-1]["reason"] or f"status check failed: {type(e).__name__}"
            if getattr(b, "requirements", None):
                out[-1]["requirements"] = dict(b.requirements)
            out[-1]["loaded"] = getattr(b, "_pipe", None) is not None if hasattr(b, "_pipe") else None
        return out

    def select(self, op: str, backend: str | None = None, allow_test: bool = False, allow_dev: bool = False,
               allow_unvalidated: bool = False, allow_remote: bool = False) -> Backend:
        if op not in OP_SCHEMAS:
            raise ValidationError(f"unknown operation: {op}")
        cands = [b for b in self.backends if op in b.operations]
        if backend:
            cands = [b for b in cands if b.name == backend]
            if not cands:
                raise ValidationError(f"backend '{backend}' does not support {op}")
        else:
            cands = [b for b in cands if (b.kind != "test" or allow_test) and (b.kind != "dev" or allow_dev)
                     and (b.kind != "remote" or allow_remote)]
        # An AI backend not yet validated on real hardware is never used by default OR by name
        # unless the caller explicitly opts in. Flip `validated` on the backend only after review.
        blocked = [b.name for b in cands if not getattr(b, "validated", True) and not allow_unvalidated]
        cands = [b for b in cands if getattr(b, "validated", True) or allow_unvalidated]
        if backend and not cands and blocked:
            raise BackendUnavailable(f"backend '{backend}' is not validated for production use",
                                     "pass allow_unvalidated=true to run it for validation/testing only")
        reasons = []
        for b in cands:
            ok, why = b.available()
            if ok:
                return b
            reasons.append(f"{b.name}: {why}")
        raise BackendUnavailable(f"no available backend for {op}", "; ".join(reasons) or
                                 "pass allow_dev=true (licence-uncleared dev model), allow_test=true (placeholder) or "
                                 "allow_unvalidated=true (unvalidated AI backend, validation use only) to opt in")
