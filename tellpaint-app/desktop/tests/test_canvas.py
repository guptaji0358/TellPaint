"""Deterministic tests for canvas logic: transforms, brush, eraser, undo/redo, mask IO, validation, export."""
import numpy as np
import pytest
from PIL import Image

from tellpaint_desktop.canvas import MaskModel, ViewTransform, WorkspaceError, export_image, probe_image, validate_mask_file


def synth(path, w=32, h=24, fmt="PNG"):
    arr = np.zeros((h, w, 3), np.uint8)
    arr[..., 0] = np.arange(w)[None, :] * 7
    arr[..., 1] = np.arange(h)[:, None] * 9
    Image.fromarray(arr).save(path, format=fmt)
    return arr


def test_probe_image_info(tmp_path):
    synth(tmp_path / "a.png")
    info = probe_image(tmp_path / "a.png")
    assert (info["width"], info["height"], info["format"]) == (32, 24, "PNG")


def test_probe_rejects_missing_and_corrupt(tmp_path):
    with pytest.raises(WorkspaceError):
        probe_image(tmp_path / "nope.png")
    (tmp_path / "bad.png").write_bytes(b"not an image")
    with pytest.raises(WorkspaceError):
        probe_image(tmp_path / "bad.png")


def test_transform_roundtrip_and_fit():
    t = ViewTransform(); t.set_image(200, 100); t.set_view(400, 400); t.fit()
    assert t.zoom == 2.0
    assert t.to_view(0, 0) == (0.0, 100.0)  # centred vertically
    for ix, iy in [(0, 0), (199.5, 99.5), (37.25, 80.0)]:
        vx, vy = t.to_view(ix, iy)
        assert t.to_image(vx, vy) == pytest.approx((ix, iy))


def test_zoom_at_keeps_point_fixed_and_pan_moves_mapping():
    t = ViewTransform(); t.set_image(100, 100); t.set_view(300, 300); t.fit()
    before = t.to_image(120, 80)
    t.zoom_at(120, 80, 3.0)
    assert t.to_image(120, 80) == pytest.approx(before)
    t.pan_by(10, -5)
    assert t.to_image(130, 75) == pytest.approx(before)


def test_mask_stays_aligned_across_zoom_and_pan():
    t = ViewTransform(); t.set_image(64, 64); t.set_view(256, 256); t.fit()
    m1 = MaskModel(64, 64)
    vx, vy = t.to_view(20, 30)
    m1.begin_stroke(*t.to_image(vx, vy), 4, False); m1.end_stroke()
    t.zoom_at(50, 50, 2.5); t.pan_by(33, -17)
    m2 = MaskModel(64, 64)
    vx, vy = t.to_view(20, 30)  # same image point, different view state
    m2.begin_stroke(*t.to_image(vx, vy), 4, False); m2.end_stroke()
    assert np.array_equal(m1.mask, m2.mask)
    assert m1.mask[30, 20] == 255


def test_brush_paints_disc_in_image_pixels():
    m = MaskModel(40, 40)
    m.begin_stroke(20, 20, 10, False); m.end_stroke()
    assert m.mask[20, 20] == 255 and m.mask[0, 0] == 0
    assert set(np.unique(m.mask)) <= {0, 255}
    assert 60 < (m.mask > 0).sum() < 100  # ~pi*5^2


def test_stroke_is_continuous_and_clipped_at_edges():
    m = MaskModel(50, 10)
    m.begin_stroke(-5, 5, 4, False); m.stroke_to(60, 5); m.end_stroke()
    assert m.mask[5, :].all()  # no gaps along the stroke path
    assert m.mask.shape == (10, 50)


def test_eraser_removes_only_touched_pixels():
    m = MaskModel(30, 30)
    m.begin_stroke(5, 15, 6, False); m.stroke_to(25, 15); m.end_stroke()
    m.begin_stroke(15, 15, 6, True); m.end_stroke()
    assert m.mask[15, 15] == 0 and m.mask[15, 5] == 255 and m.mask[15, 25] == 255


def test_undo_redo_and_redo_cleared_by_new_stroke():
    m = MaskModel(20, 20)
    m.begin_stroke(5, 5, 4, False); m.end_stroke()
    a = m.mask.copy()
    m.begin_stroke(15, 15, 4, False); m.end_stroke()
    b = m.mask.copy()
    assert m.undo() and np.array_equal(m.mask, a)
    assert m.undo() and not m.mask.any()
    assert not m.undo()
    assert m.redo() and np.array_equal(m.mask, a)
    assert m.redo() and np.array_equal(m.mask, b)
    assert not m.redo()
    m.undo()
    m.begin_stroke(10, 10, 2, False); m.end_stroke()
    assert not m.can_redo()


def test_noop_stroke_leaves_no_undo_entry_and_clear_is_undoable():
    m = MaskModel(10, 10)
    m.begin_stroke(5, 5, 4, True); m.end_stroke()  # erase on empty mask
    assert not m.can_undo()
    m.begin_stroke(5, 5, 4, False); m.end_stroke()
    painted = m.mask.copy()
    m.clear(); assert m.is_empty()
    m.undo(); assert np.array_equal(m.mask, painted)
    m.reset(); assert m.is_empty() and not m.can_undo() and not m.can_redo()


def test_mask_serialization_roundtrip(tmp_path):
    m = MaskModel(33, 21)
    m.begin_stroke(10, 10, 9, False); m.end_stroke()
    p = m.save_png(tmp_path / "m" / "mask.png")
    back = MaskModel.load_png(p, 33, 21)
    assert np.array_equal(back.mask, m.mask)
    with Image.open(p) as im:
        assert im.mode == "L" and im.size == (33, 21)


def test_mask_dimension_validation(tmp_path):
    MaskModel(10, 10).save_png(tmp_path / "m.png")
    validate_mask_file(tmp_path / "m.png", 10, 10)
    with pytest.raises(WorkspaceError, match="does not match"):
        validate_mask_file(tmp_path / "m.png", 11, 10)
    with pytest.raises(WorkspaceError):
        validate_mask_file(tmp_path / "missing.png", 10, 10)
    with pytest.raises(WorkspaceError):
        MaskModel.load_png(tmp_path / "m.png", 5, 5)


def test_export_formats_and_guards(tmp_path):
    arr = synth(tmp_path / "r.png")
    out = export_image(tmp_path / "r.png", tmp_path / "x" / "copy.png")
    assert np.array_equal(np.asarray(Image.open(out).convert("RGB")), arr)
    j = export_image(tmp_path / "r.png", tmp_path / "copy.jpg")
    with Image.open(j) as im:
        assert im.format == "JPEG" and im.size == (32, 24)
    with pytest.raises(WorkspaceError, match="Unsupported"):
        export_image(tmp_path / "r.png", tmp_path / "copy.xyz")
    with pytest.raises(WorkspaceError, match="same file"):
        export_image(tmp_path / "r.png", tmp_path / "r.png")
    with pytest.raises(WorkspaceError, match="Nothing to export"):
        export_image(tmp_path / "none.png", tmp_path / "o.png")
