"""Image/mask file IO. Workspace-sandboxed paths; PNG output."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from .errors import ValidationError

MAX_PIXELS = 64 * 1024 * 1024  # decompression-bomb guard
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


def resolve_in_workspace(workspace: Path, p: str) -> Path:
    root = workspace.resolve()
    cand = (root / p).resolve() if not Path(p).is_absolute() else Path(p).resolve()
    if cand != root and root not in cand.parents:
        raise ValidationError(f"path escapes workspace: {p}", "use a path inside the workspace")
    return cand


def load_rgb(path: Path) -> np.ndarray:
    try:
        with Image.open(path) as im:
            return np.asarray(im.convert("RGB"), dtype=np.uint8).copy()
    except FileNotFoundError:
        raise ValidationError(f"image not found: {path}")
    except Exception as e:  # corrupt / unsupported
        raise ValidationError(f"cannot read image {path.name}: {e}")


def load_mask(path: Path, shape: tuple[int, int]) -> np.ndarray:
    """White (>127) = region to edit. Returns uint8 0/255 of shape (h, w)."""
    try:
        with Image.open(path) as im:
            m = np.asarray(im.convert("L"), dtype=np.uint8)
    except FileNotFoundError:
        raise ValidationError(f"mask not found: {path}")
    if m.shape != shape:
        raise ValidationError(f"mask size {m.shape[::-1]} != image size {shape[::-1]}")
    return np.where(m > 127, 255, 0).astype(np.uint8)


def save_png(arr: np.ndarray, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr).save(path, format="PNG")
    return path
