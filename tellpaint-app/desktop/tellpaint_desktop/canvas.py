"""Framework-neutral canvas logic: view transform, mask painting with undo/redo, image probing and export.

No Qt imports. The mask lives in ORIGINAL image pixel coordinates (uint8, 0 or 255, white = edit region), so
zoom and pan can never misalign it. The processing input is always the original file plus this mask array,
never a screenshot of the view.
"""
from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

MIN_ZOOM, MAX_ZOOM = 0.02, 64.0
BRUSH_MIN, BRUSH_MAX = 1, 512
UNDO_LIMIT = 50
MAX_PIXELS = 64 * 1024 * 1024
SUPPORTED_EXPORT = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".bmp": "BMP", ".webp": "WEBP", ".tif": "TIFF",
                    ".tiff": "TIFF"}


class WorkspaceError(Exception):
    """User-facing problem (bad file, bad dimensions, ...)."""


# ---- view transform ---------------------------------------------------------------------------
@dataclass
class ViewTransform:
    """image px -> view px:  v = i * zoom + (panX, panY)."""
    image_w: int = 1
    image_h: int = 1
    view_w: float = 1.0
    view_h: float = 1.0
    zoom: float = 1.0
    pan_x: float = 0.0
    pan_y: float = 0.0

    def set_image(self, w: int, h: int) -> None:
        self.image_w, self.image_h = max(1, int(w)), max(1, int(h))

    def set_view(self, w: float, h: float) -> None:
        self.view_w, self.view_h = max(1.0, float(w)), max(1.0, float(h))

    def fit(self, margin: float = 0.0) -> None:
        z = min((self.view_w - 2 * margin) / self.image_w, (self.view_h - 2 * margin) / self.image_h)
        self.zoom = min(max(z, MIN_ZOOM), MAX_ZOOM)
        self.center()

    def center(self) -> None:
        self.pan_x = (self.view_w - self.image_w * self.zoom) / 2
        self.pan_y = (self.view_h - self.image_h * self.zoom) / 2

    def actual_size(self) -> None:
        self.zoom = 1.0
        self.center()

    def to_image(self, vx: float, vy: float) -> tuple[float, float]:
        return (vx - self.pan_x) / self.zoom, (vy - self.pan_y) / self.zoom

    def to_view(self, ix: float, iy: float) -> tuple[float, float]:
        return ix * self.zoom + self.pan_x, iy * self.zoom + self.pan_y

    def zoom_at(self, vx: float, vy: float, factor: float) -> None:
        """Zoom keeping the image point under (vx, vy) fixed."""
        ix, iy = self.to_image(vx, vy)
        self.zoom = min(max(self.zoom * factor, MIN_ZOOM), MAX_ZOOM)
        self.pan_x = vx - ix * self.zoom
        self.pan_y = vy - iy * self.zoom

    def pan_by(self, dx: float, dy: float) -> None:
        self.pan_x += dx
        self.pan_y += dy

    def contains(self, ix: float, iy: float) -> bool:
        return 0 <= ix < self.image_w and 0 <= iy < self.image_h


# ---- mask -------------------------------------------------------------------------------------
class MaskModel:
    def __init__(self, width: int, height: int):
        self.w, self.h = int(width), int(height)
        self.mask = np.zeros((self.h, self.w), np.uint8)
        self._undo: list[np.ndarray] = []
        self._redo: list[np.ndarray] = []
        self._stroke_open = False
        self._last: tuple[float, float] | None = None
        self._mode = "paint"
        self._radius = 10.0
        self.version = 0  # bumped on every pixel change; lets the UI refresh its overlay

    # -- stroke API (image coordinates) --
    def begin_stroke(self, x: float, y: float, size: int, erase: bool) -> None:
        if self._stroke_open:
            self.end_stroke()
        self._undo.append(self.mask.copy())
        if len(self._undo) > UNDO_LIMIT:
            self._undo.pop(0)
        self._redo.clear()
        self._stroke_open = True
        self._mode = "erase" if erase else "paint"
        self._radius = max(BRUSH_MIN, min(BRUSH_MAX, int(size))) / 2.0
        self._last = None
        self.stroke_to(x, y)

    def stroke_to(self, x: float, y: float) -> None:
        if not self._stroke_open:
            return
        if self._last is None:
            self._stamp(x, y)
        else:
            x0, y0 = self._last
            dist = max(abs(x - x0), abs(y - y0))
            steps = max(1, int(dist / max(0.5, self._radius / 2)))
            for k in range(1, steps + 1):
                t = k / steps
                self._stamp(x0 + (x - x0) * t, y0 + (y - y0) * t)
        self._last = (x, y)
        self.version += 1

    def end_stroke(self) -> None:
        if not self._stroke_open:
            return
        self._stroke_open = False
        self._last = None
        if np.array_equal(self._undo[-1], self.mask):  # stroke changed nothing: drop its undo entry
            self._undo.pop()

    def _stamp(self, cx: float, cy: float) -> None:
        r = self._radius
        x0, x1 = max(0, int(np.floor(cx - r))), min(self.w, int(np.ceil(cx + r)) + 1)
        y0, y1 = max(0, int(np.floor(cy - r))), min(self.h, int(np.ceil(cy + r)) + 1)
        if x0 >= x1 or y0 >= y1:
            return
        yy, xx = np.ogrid[y0:y1, x0:x1]
        disc = (xx + 0.5 - cx) ** 2 + (yy + 0.5 - cy) ** 2 <= r * r
        self.mask[y0:y1, x0:x1][disc] = 0 if self._mode == "erase" else 255

    # -- history --
    def can_undo(self) -> bool: return bool(self._undo)
    def can_redo(self) -> bool: return bool(self._redo)

    def undo(self) -> bool:
        self.end_stroke()
        if not self._undo:
            return False
        self._redo.append(self.mask.copy())
        self.mask = self._undo.pop()
        self.version += 1
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(self.mask.copy())
        self.mask = self._redo.pop()
        self.version += 1
        return True

    def clear(self) -> None:
        """Clear is itself an undoable operation."""
        self.end_stroke()
        if not self.mask.any():
            return
        self._undo.append(self.mask.copy())
        self._redo.clear()
        self.mask = np.zeros_like(self.mask)
        self.version += 1

    def reset(self) -> None:
        """Clear mask AND history (new image / explicit reset)."""
        self.mask = np.zeros_like(self.mask)
        self._undo.clear()
        self._redo.clear()
        self._stroke_open = False
        self.version += 1

    def is_empty(self) -> bool:
        return not self.mask.any()

    def coverage(self) -> float:
        return float((self.mask > 0).mean())

    # -- serialization --
    def save_png(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(self.mask, "L").save(path, format="PNG")
        return path

    @classmethod
    def load_png(cls, path: Path, width: int, height: int) -> "MaskModel":
        validate_mask_file(path, width, height)
        with Image.open(path) as im:
            arr = np.asarray(im.convert("L"), dtype=np.uint8)
        m = cls(width, height)
        m.mask = np.where(arr > 127, 255, 0).astype(np.uint8)
        return m

    def rgba_overlay(self, rgb=(255, 40, 80), alpha=130) -> np.ndarray:
        out = np.zeros((self.h, self.w, 4), np.uint8)
        out[..., 0], out[..., 1], out[..., 2] = rgb
        out[..., 3] = np.where(self.mask > 0, alpha, 0)
        return out


# ---- image/mask file helpers ------------------------------------------------------------------
def probe_image(path: Path) -> dict:
    """Validate and describe an image file without keeping it open."""
    path = Path(path)
    if not path.is_file():
        raise WorkspaceError(f"File not found: {path}")
    try:
        with Image.open(path) as im:
            w, h = im.size
            fmt, mode = im.format or "unknown", im.mode
            im.verify()
    except Exception as e:
        raise WorkspaceError(f"Cannot open '{path.name}' as an image: {e}")
    if w * h > MAX_PIXELS:
        raise WorkspaceError(f"Image is too large ({w}x{h}).")
    return {"path": str(path), "name": path.name, "width": w, "height": h, "format": fmt, "mode": mode,
            "bytes": path.stat().st_size}


def validate_mask_file(path: Path, width: int, height: int) -> None:
    path = Path(path)
    if not path.is_file():
        raise WorkspaceError(f"Mask not found: {path}")
    try:
        with Image.open(path) as im:
            size = im.size
    except Exception as e:
        raise WorkspaceError(f"Cannot read mask '{path.name}': {e}")
    if size != (width, height):
        raise WorkspaceError(f"Mask size {size[0]}x{size[1]} does not match image size {width}x{height}.")


def export_image(src: Path, dest: Path) -> Path:
    """Copy/convert a result image to ``dest``; format from the extension. Never overwrites the source."""
    src, dest = Path(src), Path(dest)
    if not src.is_file():
        raise WorkspaceError(f"Nothing to export: {src} does not exist.")
    ext = dest.suffix.lower()
    if ext not in SUPPORTED_EXPORT:
        raise WorkspaceError(f"Unsupported export format '{ext}'. Use one of: {', '.join(sorted(SUPPORTED_EXPORT))}.")
    if dest.resolve() == src.resolve():
        raise WorkspaceError("Export target is the same file as the source.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if ext == ".png" and src.suffix.lower() == ".png":
        shutil.copyfile(src, dest)
    else:
        with Image.open(src) as im:
            im = im.convert("RGB") if SUPPORTED_EXPORT[ext] == "JPEG" else im
            im.save(dest, format=SUPPORTED_EXPORT[ext])
    return dest
