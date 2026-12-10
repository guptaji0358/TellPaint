"""Run one job: validate -> select backend -> load inputs -> run -> save artifacts."""
from __future__ import annotations

import re
import uuid
from pathlib import Path

from .backend import OpContext
from .errors import Cancelled, ValidationError
from .imageio import load_mask, load_rgb, resolve_in_workspace, save_png
from .registry import OP_SCHEMAS, Registry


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
    job_id = _job_id(req.get("id"))
    written: list[Path] = []
    artifacts = []
    try:
        for i, arr in enumerate(res.images):
            path = save_png(arr, out_dir / f"{op.replace('.', '_')}_{job_id}_{i}.png")
            written.append(path)
            artifacts.append({"path": str(path), "width": int(arr.shape[1]), "height": int(arr.shape[0])})
    except BaseException:
        # A failed job must not leave a partial set of outputs behind.
        for p in written:
            p.unlink(missing_ok=True)
        raise
    return {"artifacts": artifacts, "meta": res.meta}


_JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _job_id(raw) -> str:
    """Job ids become part of output filenames, so only a safe charset is accepted."""
    if raw is None or raw == "":
        return uuid.uuid4().hex[:8]
    s = str(raw)
    if not _JOB_ID_RE.match(s):
        raise ValidationError("job id must be 1-64 characters of letters, digits, '-' or '_'")
    return s
