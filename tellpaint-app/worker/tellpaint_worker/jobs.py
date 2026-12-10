"""Run one job: validate -> select backend -> load inputs -> run -> save artifacts."""
from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path

from .backend import OpContext
from .errors import Cancelled, ValidationError
from .imageio import load_mask, load_rgb, resolve_in_workspace, save_png
from .registry import OP_SCHEMAS, Registry


_UNSAFE_CHARS = re.compile(r"[^A-Za-z0-9_-]")


def _filename_token(job_id: str) -> str:
    """Make a job id safe as a filename component (no separators, quotes, or Windows-reserved characters).

    Ids that are already safe are used unchanged. Otherwise the id is sanitised and a short hash of the original
    is appended, so two different ids cannot map to the same file.
    """
    safe = _UNSAFE_CHARS.sub("_", job_id)[:64]
    if safe == job_id:
        return safe
    return f"{safe}-{hashlib.sha256(job_id.encode('utf-8')).hexdigest()[:8]}"


def run_job(reg: Registry, req: dict, progress, check_cancel, phase=None) -> dict:
    op = req.get("op")
    if op not in OP_SCHEMAS:
        raise ValidationError(f"unknown operation: {op}")
    params = dict(req.get("params") or {})
    ws = Path(req.get("workspace") or ".")
    schema = OP_SCHEMAS[op]
    for k in schema["required"]:
        if not params.get(k):
            raise ValidationError(f"missing parameter: {k}")
    backend = reg.select(op, params.get("backend"), bool(params.get("allow_test", False)), bool(params.get("allow_dev", False)),
                         bool(params.get("allow_unvalidated", False)), bool(params.get("allow_remote", False)))
    inputs: dict = {}
    if schema["needs_image"]:
        if not params.get("image"):
            raise ValidationError("missing parameter: image")
        inputs["image"] = load_rgb(resolve_in_workspace(ws, params["image"]))
    if schema["needs_mask"]:
        if not params.get("mask"):
            raise ValidationError("missing parameter: mask")
        inputs["mask"] = load_mask(resolve_in_workspace(ws, params["mask"]), inputs["image"].shape[:2])
    if op == "image.edit":
        if params.get("mask") not in (None, ""):
            raise ValidationError("mask-conditioned editing is not supported by image.edit",
                                  "use image.inpaint (classical, pixel-locked) or remove the mask parameter")
        refs = params.get("references") or []
        if not isinstance(refs, list) or len(refs) > 3 or not all(isinstance(r, str) and r for r in refs):
            raise ValidationError("references must be a list of at most 3 image paths")
        inputs["references"] = [load_rgb(resolve_in_workspace(ws, r)) for r in refs]
    out_dir = resolve_in_workspace(ws, params.get("out_dir", "outputs"))
    check_cancel()
    res = backend.run(op, OpContext(params, progress, check_cancel, str(ws), phase), inputs)
    job_id = str(req.get("id") or uuid.uuid4().hex[:8])
    token = _filename_token(job_id)
    artifacts = []
    for i, arr in enumerate(res.images):
        path = save_png(arr, out_dir / f"{op.replace('.', '_')}_{token}_{i}.png")
        artifacts.append({"path": str(path), "width": int(arr.shape[1]), "height": int(arr.shape[0])})
    return {"artifacts": artifacts, "meta": res.meta}
