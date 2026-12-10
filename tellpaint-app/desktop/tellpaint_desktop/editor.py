"""Qt bridge for the image-editing workspace.

Owns the open image, its mask and the view transform (all in ``canvas.py``); submits edits through the existing
``AppController``/worker. QML gets one JSON snapshot (``editorJson``) and sends intents as slots. The mask
overlay is served to QML by ``MaskImageProvider`` straight from the mask array (``image://mask/<version>``).
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QImage
from PySide6.QtQuick import QQuickImageProvider

from .canvas import (BRUSH_MAX, BRUSH_MIN, MaskModel, ViewTransform, WorkspaceError, export_image, probe_image)

ACTIVE = ("queued", "initializing", "loading_model", "ready", "generating")
EDIT_OPS = {
    "image.inpaint": "Inpaint (classical Telea)",
    "image.denoise": "Denoise (non-local means)",
    "image.upscale": "Upscale (Lanczos)",
    "image.adjust": "Adjust (exposure/contrast/saturation/warmth)",
    "image.outpaint": "Outpaint (classical edge fill)",
    # Generative, prompt-driven. Runs only on the FLUX.2 backend and is refused while it is not validated.
    "image.edit": "AI edit (FLUX.2 klein, prompt-driven, not validated)",
}


def local_path(text: str) -> str:
    """Accept a plain path or a file:// URL from a QML file dialog."""
    text = (text or "").strip()
    if text.startswith("file:"):
        return QUrl(text).toLocalFile()
    return text


class MaskImageProvider(QQuickImageProvider):
    def __init__(self, editor: "EditorBridge"):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._editor = editor

    def requestImage(self, id, size, requestedSize):  # noqa: A002 (Qt signature)
        m = self._editor.mask
        if m is None:
            img = QImage(1, 1, QImage.Format.Format_RGBA8888)
            img.fill(0)
            return img
        rgba = m.rgba_overlay()
        img = QImage(rgba.data, m.w, m.h, m.w * 4, QImage.Format.Format_RGBA8888)
        return img.copy()  # detach from the numpy buffer


class EditorBridge(QObject):
    editorJsonChanged = Signal()

    def __init__(self, bridge, parent=None):
        super().__init__(parent)
        self._bridge = bridge
        self.mask: MaskModel | None = None
        self.view = ViewTransform()
        self.image: dict | None = None
        self.brush = 40
        self.erase = False
        self.mask_visible = True
        self.loading = False
        self.error = ""
        self.message = ""
        self.job_id: str | None = None
        self.result: str | None = None
        self._counter = 0
        self._auto_fit = True  # keep the image fitted on window resize until the user zooms/pans
        self._last = ""
        self._json = ""
        bridge.snapshotJsonChanged.connect(self._rebuild)
        self._rebuild()

    # ---- helpers ------------------------------------------------------------------------------
    @property
    def _controller(self):
        return self._bridge._controller

    def _workspace(self) -> Path | None:
        c = self._controller
        return Path(c.workspace) if c is not None else None

    def _job(self):
        c = self._controller
        return c.jobs.get(self.job_id) if (c is not None and self.job_id) else None

    def _state(self) -> dict:
        j = self._job()
        job = None
        if j is not None:
            arts = [a.get("path") if isinstance(a, dict) else str(a) for a in (j.artifacts or [])]
            job = {"id": j.id, "op": j.op, "state": j.state, "step": j.step, "total": j.total, "error": j.error,
                   "cancel_requested": j.cancel_requested, "active": j.state in ACTIVE, "artifacts": arts}
            if j.state == "completed" and arts:
                self.result = arts[0]
        v = self.view
        m = self.mask
        return {"image": self.image, "loading": self.loading, "error": self.error, "message": self.message,
                "zoom": v.zoom, "panX": v.pan_x, "panY": v.pan_y, "brush": self.brush, "erase": self.erase,
                "maskVisible": self.mask_visible, "maskVersion": m.version if m else 0,
                "canUndo": bool(m and m.can_undo()), "canRedo": bool(m and m.can_redo()),
                "maskEmpty": True if m is None else m.is_empty(),
                "coverage": round(m.coverage() * 100, 2) if m else 0.0, "job": job, "result": self.result,
                "ops": EDIT_OPS, "workerAlive": bool(self._controller and self._controller.t.alive())}

    def _rebuild(self) -> None:
        text = json.dumps(self._state(), default=str, sort_keys=True)
        if text != self._last:
            self._last = self._json = text
            self.editorJsonChanged.emit()

    @Property(str, notify=editorJsonChanged)
    def editorJson(self) -> str:
        return self._json

    def _fail(self, msg: str) -> str:
        self.error = msg
        self._rebuild()
        return msg

    # ---- import -------------------------------------------------------------------------------
    @Slot(str, result=str)
    def openImage(self, path: str) -> str:
        """Copy the chosen file into the workspace (original untouched), probe it, start a fresh mask. Returns error or ''."""
        self.error = self.message = ""
        self.loading = True
        self._rebuild()
        try:
            src = Path(local_path(path))
            info = probe_image(src)
            ws = self._workspace()
            if ws is None:
                raise WorkspaceError("Worker is not running; cannot create a workspace.")
            self._counter += 1
            dest_dir = ws / "inputs"
            dest_dir.mkdir(parents=True, exist_ok=True)
            safe = re.sub(r"[^A-Za-z0-9._-]", "_", src.name) or "image"
            dest = dest_dir / f"{self._counter:03d}_{safe}"
            if src.resolve() != dest.resolve():
                shutil.copyfile(src, dest)
            info["source_path"] = str(src)
            info["path"] = str(dest)
            self.image = info
            self.mask = MaskModel(info["width"], info["height"])
            self.view.set_image(info["width"], info["height"])
            self._auto_fit = True
            self.view.fit()
            self.result = None
            self.job_id = None
        except (WorkspaceError, OSError) as e:
            self.loading = False
            return self._fail(str(e))
        self.loading = False
        self._rebuild()
        return ""

    # ---- view ---------------------------------------------------------------------------------
    @Slot(float, float)
    def setViewSize(self, w: float, h: float) -> None:
        self.view.set_view(w, h)
        if self._auto_fit and self.image:
            self.view.fit()
        self._rebuild()

    @Slot()
    def fitToWindow(self) -> None:
        self._auto_fit = True; self.view.fit(); self._rebuild()

    @Slot()
    def actualSize(self) -> None:
        self._auto_fit = False; self.view.actual_size(); self._rebuild()

    @Slot(float, float, float)
    def zoomAt(self, vx: float, vy: float, factor: float) -> None:
        self._auto_fit = False; self.view.zoom_at(vx, vy, factor); self._rebuild()

    @Slot(float)
    def zoomCentered(self, factor: float) -> None:
        self._auto_fit = False; self.view.zoom_at(self.view.view_w / 2, self.view.view_h / 2, factor); self._rebuild()

    @Slot(float, float)
    def panBy(self, dx: float, dy: float) -> None:
        self._auto_fit = False; self.view.pan_by(dx, dy); self._rebuild()

    @Slot(float, float, result=str)
    def viewToImage(self, vx: float, vy: float) -> str:
        ix, iy = self.view.to_image(vx, vy)
        return json.dumps({"x": ix, "y": iy, "inside": self.view.contains(ix, iy)})

    # ---- brush / mask -------------------------------------------------------------------------
    @Slot(int)
    def setBrushSize(self, size: int) -> None:
        self.brush = max(BRUSH_MIN, min(BRUSH_MAX, int(size))); self._rebuild()

    @Slot(bool)
    def setEraser(self, on: bool) -> None:
        self.erase = bool(on); self._rebuild()

    @Slot(bool)
    def setMaskVisible(self, on: bool) -> None:
        self.mask_visible = bool(on); self._rebuild()

    @Slot(float, float)
    def beginStroke(self, vx: float, vy: float) -> None:
        if self.mask is None or self._edit_running():
            return
        ix, iy = self.view.to_image(vx, vy)
        self.mask.begin_stroke(ix, iy, self.brush, self.erase)
        self._rebuild()

    @Slot(float, float)
    def strokeTo(self, vx: float, vy: float) -> None:
        if self.mask is None:
            return
        ix, iy = self.view.to_image(vx, vy)
        self.mask.stroke_to(ix, iy)
        self._rebuild()

    @Slot()
    def endStroke(self) -> None:
        if self.mask is not None:
            self.mask.end_stroke()
            self._rebuild()

    @Slot()
    def undo(self) -> None:
        if self.mask is not None and not self._edit_running():
            self.mask.undo(); self._rebuild()

    @Slot()
    def redo(self) -> None:
        if self.mask is not None and not self._edit_running():
            self.mask.redo(); self._rebuild()

    @Slot()
    def clearMask(self) -> None:
        if self.mask is not None and not self._edit_running():
            self.mask.clear(); self._rebuild()

    @Slot()
    def resetMask(self) -> None:
        if self.mask is not None and not self._edit_running():
            self.mask.reset(); self._rebuild()

    @Slot(str, result=str)
    def saveMask(self, path: str) -> str:
        if self.mask is None:
            return self._fail("No image is open.")
        try:
            self.mask.save_png(Path(local_path(path)))
        except OSError as e:
            return self._fail(f"Could not save mask: {e}")
        self.message = "Mask saved."
        self._rebuild()
        return ""

    # ---- processing ---------------------------------------------------------------------------
    def _edit_running(self) -> bool:
        j = self._job()
        return j is not None and j.state in ACTIVE

    @Slot(str, str, result=str)
    def runEdit(self, op: str, params_json: str) -> str:
        """Submit an edit of the ORIGINAL imported file. Returns JSON {job_id, errors}."""
        self.error = self.message = ""
        c = self._controller
        if c is None or self.image is None or self.mask is None:
            err = ["Open an image first." if self.image is None else "Worker is not running."]
            return self._done_submit(None, err)
        if self._edit_running():
            return self._done_submit(None, ["An edit is already running."])
        try:
            params = json.loads(params_json or "{}")
            if not isinstance(params, dict):
                raise ValueError
        except ValueError:
            return self._done_submit(None, ["Invalid operation parameters."])
        ws = Path(c.workspace)
        mask_rel = None
        if op == "image.inpaint":
            if self.mask.is_empty():
                return self._done_submit(None, ["Paint the region to edit first (the mask is empty)."])
            self._counter += 1
            mp = ws / "masks" / f"mask_{self._counter:03d}.png"
            try:
                self.mask.save_png(mp)
            except OSError as e:
                return self._done_submit(None, [f"Could not write mask: {e}"])
            mask_rel = str(mp)
        try:
            job_id, errs = c.edit(op, self.image["path"], mask_rel, params)
        except (OSError, ValueError) as e:
            job_id, errs = None, [f"Could not reach the worker: {type(e).__name__}"]
        if job_id:
            self.job_id, self.result = job_id, None
        return self._done_submit(job_id, errs)

    def _done_submit(self, job_id, errs) -> str:
        self._bridge.pumpEvents()
        self._rebuild()
        return json.dumps({"job_id": job_id, "errors": errs})

    @Slot(result=bool)
    def cancelEdit(self) -> bool:
        c = self._controller
        if c is None or not self.job_id:
            return False
        try:
            ok = c.cancel(self.job_id)
        except (OSError, ValueError):
            ok = False
        self._bridge.pumpEvents()
        self._rebuild()
        return ok

    # ---- result / export ----------------------------------------------------------------------
    @Slot(str, result=str)
    def exportResult(self, path: str) -> str:
        if not self.result:
            return self._fail("There is no result to export yet.")
        try:
            dest = export_image(Path(self.result), Path(local_path(path)))
        except (WorkspaceError, OSError) as e:
            return self._fail(str(e))
        self.message = f"Exported to {dest}"
        self._rebuild()
        return ""

    @Slot(result=str)
    def useResultAsInput(self) -> str:
        """Continue editing from the result (the earlier original stays in the workspace)."""
        if not self.result:
            return self._fail("There is no result to use.")
        return self.openImage(self.result)
