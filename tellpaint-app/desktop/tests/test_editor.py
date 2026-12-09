"""EditorBridge: import, painting through the view transform, submission, cancellation, export.

Fake transport for protocol logic; the real worker (classical OpenCV ops only) for end-to-end processing.
"""
import json
import time

import numpy as np
import pytest
from PIL import Image

pytest.importorskip("PySide6.QtQuick")
from PySide6.QtGui import QGuiApplication  # noqa: E402

from tellpaint_desktop import __main__ as entry  # noqa: E402
from tellpaint_desktop.bridge import Bridge  # noqa: E402
from tellpaint_desktop.editor import EditorBridge, MaskImageProvider  # noqa: E402
from tellpaint_worker.app_controller import AppController, Transport  # noqa: E402

CLASSICAL = {"event": "capabilities", "backends": [
    {"name": "opencv-classical", "kind": "classical", "available": True, "validated": True, "checks": {},
     "operations": ["image.inpaint", "image.outpaint", "image.upscale", "image.denoise", "image.adjust"]}]}


@pytest.fixture(scope="module", autouse=True)
def qapp():
    yield QGuiApplication.instance() or QGuiApplication([])


class Fake(Transport):
    def __init__(self):
        self.sent, self.events, self._alive = [], [], True
    def send(self, m): self.sent.append(m)
    def next_event(self, timeout): return self.events.pop(0) if self.events else None
    def alive(self): return self._alive
    def close(self, timeout): self._alive = False; return True


def make(tmp_path, real=None):
    if real is None:
        t = Fake(); t.events = [CLASSICAL]
        c = AppController(t, str(tmp_path / "ws"), event_timeout=0)
    else:
        c = real
    b = Bridge(c)
    b.start() if real else b.pumpEvents()
    (tmp_path / "ws").mkdir(exist_ok=True)
    return EditorBridge(b), b, c


def src_image(tmp_path, w=48, h=32):
    arr = np.zeros((h, w, 3), np.uint8)
    arr[..., 0] = np.arange(w)[None, :] * 5
    arr[..., 1] = np.arange(h)[:, None] * 7
    arr[..., 2] = 90
    p = tmp_path / "photo.png"
    Image.fromarray(arr).save(p)
    return p, arr


def state(e): return json.loads(e.editorJson)


def test_open_image_copies_into_workspace_and_reports_info(tmp_path):
    ed, b, c = make(tmp_path)
    p, _ = src_image(tmp_path)
    assert ed.openImage(str(p)) == ""
    s = state(ed)
    assert (s["image"]["width"], s["image"]["height"], s["image"]["format"]) == (48, 32, "PNG")
    assert s["image"]["path"].startswith(str(tmp_path / "ws" / "inputs")) and p.exists()
    assert s["maskEmpty"] is True and s["zoom"] > 0


def test_open_errors_are_reported_not_raised(tmp_path):
    ed, b, c = make(tmp_path)
    assert "not found" in ed.openImage(str(tmp_path / "missing.png"))
    (tmp_path / "bad.png").write_bytes(b"xx")
    assert ed.openImage(str(tmp_path / "bad.png"))
    assert state(ed)["error"] and state(ed)["image"] is None and state(ed)["loading"] is False


def test_painting_uses_view_transform_and_provider_serves_overlay(tmp_path):
    ed, b, c = make(tmp_path)
    p, _ = src_image(tmp_path)
    ed.openImage(str(p)); ed.setViewSize(480, 320)
    ed.zoomAt(100, 100, 1.7); ed.panBy(12, -9)
    vx, vy = ed.view.to_view(10, 20)
    ed.beginStroke(vx, vy); ed.endStroke()
    assert ed.mask.mask[20, 10] == 255
    assert state(ed)["maskEmpty"] is False and state(ed)["canUndo"] is True
    img = MaskImageProvider(ed).requestImage("1", None, None)
    assert (img.width(), img.height()) == (48, 32)
    ed.undo()
    assert state(ed)["maskEmpty"] is True and state(ed)["canRedo"] is True


def test_submission_validation(tmp_path):
    ed, b, c = make(tmp_path)
    assert "Open an image" in json.loads(ed.runEdit("image.inpaint", "{}"))["errors"][0]
    p, _ = src_image(tmp_path)
    ed.openImage(str(p))
    assert "mask is empty" in json.loads(ed.runEdit("image.inpaint", "{}"))["errors"][0]
    assert json.loads(ed.runEdit("image.inpaint", "not json"))["errors"]
    assert "not an editing" in json.loads(ed.runEdit("image.generate", "{}"))["errors"][0]


def test_controller_rejects_mismatched_mask_and_escaping_paths(tmp_path):
    ed, b, c = make(tmp_path)
    p, _ = src_image(tmp_path)
    ed.openImage(str(p))
    Image.fromarray(np.zeros((10, 10), np.uint8)).save(tmp_path / "ws" / "wrong.png")
    _, errs = c.edit("image.inpaint", ed.image["path"], str(tmp_path / "ws" / "wrong.png"))
    assert any("does not match image size" in e for e in errs)
    _, errs = c.edit("image.inpaint", str(p), str(tmp_path / "ws" / "wrong.png"))  # image outside workspace
    assert any("path rejected" in e for e in errs)
    _, errs = c.edit("image.inpaint", ed.image["path"], "masks/absent.png")
    assert any("not found" in e for e in errs)
    assert not [m for m in c.t.sent if m.get("cmd") == "run"]


def test_cancellation_flow_with_fake_transport(tmp_path):
    ed, b, c = make(tmp_path)
    p, _ = src_image(tmp_path)
    ed.openImage(str(p))
    ed.beginStroke(*ed.view.to_view(20, 16)); ed.endStroke()
    r = json.loads(ed.runEdit("image.inpaint", "{}"))
    assert r["errors"] == [] and r["job_id"]
    run = [m for m in c.t.sent if m.get("cmd") == "run"][0]
    assert run["op"] == "image.inpaint" and run["params"]["image"] == ed.image["path"]
    assert state(ed)["job"]["active"] is True
    # painting is locked while the job runs, and a second submit is refused
    before = ed.mask.mask.copy()
    ed.beginStroke(*ed.view.to_view(2, 2)); ed.endStroke()
    assert np.array_equal(before, ed.mask.mask)
    assert "already running" in json.loads(ed.runEdit("image.inpaint", "{}"))["errors"][0]
    assert ed.cancelEdit() is True
    assert {"cmd": "cancel", "id": r["job_id"]} in c.t.sent
    c.t.events.append({"event": "error", "id": r["job_id"], "error": {"code": "cancelled", "message": "job cancelled"}})
    b.pumpEvents()
    assert state(ed)["job"]["state"] == "cancelled" and state(ed)["result"] is None


def test_real_worker_inpaint_preserves_pixels_outside_mask_and_exports(tmp_path):
    ws = tmp_path / "ws"; ws.mkdir()
    controller, error = entry._make_controller(entry.sys.executable, entry.WORKER_DIR, ws)
    assert error == ""
    ed, b, c = make(tmp_path, real=controller)
    try:
        p, arr = src_image(tmp_path)
        deadline = time.monotonic() + 30
        while not c.backends and time.monotonic() < deadline:
            b.pumpEvents(); time.sleep(0.05)
        assert ed.openImage(str(p)) == ""
        ed.beginStroke(*ed.view.to_view(24, 16)); ed.strokeTo(*ed.view.to_view(28, 16)); ed.endStroke()
        r = json.loads(ed.runEdit("image.inpaint", json.dumps({"radius": 3})))
        assert r["errors"] == [], r
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and state(ed)["job"]["state"] not in ("completed", "failed"):
            b.pumpEvents(); time.sleep(0.05)
        s = state(ed)
        assert s["job"]["state"] == "completed", s["job"]
        out = np.asarray(Image.open(s["result"]).convert("RGB"))
        outside = ed.mask.mask == 0
        assert np.array_equal(out[outside], arr[outside])  # pixel-locked outside the mask
        assert not np.array_equal(out[~outside], arr[~outside])  # the masked region was actually changed
        assert Image.open(ed.image["path"]).size == (48, 32)  # original input untouched
        assert np.array_equal(np.asarray(Image.open(ed.image["path"]).convert("RGB")), arr)

        dest = tmp_path / "exp" / "final.png"
        assert ed.exportResult(str(dest)) == "" and dest.is_file()
        assert np.array_equal(np.asarray(Image.open(dest).convert("RGB")), out)
        assert "Unsupported" in ed.exportResult(str(tmp_path / "x.gif"))

        # a non-mask deterministic op: upscale 2x
        ed.resetMask()
        r = json.loads(ed.runEdit("image.upscale", json.dumps({"factor": 2.0})))
        assert r["errors"] == []
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and state(ed)["job"]["state"] not in ("completed", "failed"):
            b.pumpEvents(); time.sleep(0.05)
        assert state(ed)["job"]["state"] == "completed"
        assert Image.open(state(ed)["result"]).size == (96, 64)
    finally:
        b.shutdown()


def test_export_without_result_is_an_error(tmp_path):
    ed, b, c = make(tmp_path)
    assert "no result" in ed.exportResult(str(tmp_path / "o.png"))


# ---- AI edit (image.edit) submission from the editor ---------------------------------------------
FLUX_VALIDATED = {"event": "capabilities", "backends": [
    {"name": "flux2-klein-4b", "kind": "ai", "available": True, "validated": True, "checks": {},
     "operations": ["image.generate", "image.edit"]}]}
FLUX_UNVALIDATED = {"event": "capabilities", "backends": [
    {"name": "flux2-klein-4b", "kind": "ai", "available": True, "validated": False, "checks": {},
     "operations": ["image.generate", "image.edit"]}]}


def edit_ctl(tmp_path, caps):
    t = Fake(); t.events = [caps]
    c = AppController(t, str(tmp_path / "ws"), event_timeout=0)
    b = Bridge(c); b.pumpEvents()
    (tmp_path / "ws").mkdir(exist_ok=True)
    return EditorBridge(b), b, c


def test_ai_edit_submits_prompt_and_seed_to_flux_without_mask(tmp_path):
    ed, b, c = edit_ctl(tmp_path, FLUX_VALIDATED)
    p, _ = src_image(tmp_path)
    ed.openImage(str(p))
    r = json.loads(ed.runEdit("image.edit", json.dumps({"prompt": "make the sky purple", "seed": 3})))
    assert r["errors"] == [] and r["job_id"]
    run = [m for m in c.t.sent if m.get("cmd") == "run"][0]
    assert run["op"] == "image.edit" and run["params"]["prompt"] == "make the sky purple"
    assert run["params"]["seed"] == 3 and run["params"]["backend"] == "flux2-klein-4b"
    assert "mask" not in run["params"]


def test_ai_edit_refused_with_reason_while_flux_unvalidated(tmp_path):
    ed, b, c = edit_ctl(tmp_path, FLUX_UNVALIDATED)
    p, _ = src_image(tmp_path)
    ed.openImage(str(p))
    r = json.loads(ed.runEdit("image.edit", json.dumps({"prompt": "x"})))
    assert r["job_id"] is None and "validated" in r["errors"][0].lower()
    assert not [m for m in c.t.sent if m.get("cmd") == "run"]


def test_ai_edit_needs_prompt_and_is_listed_as_unvalidated(tmp_path):
    ed, b, c = edit_ctl(tmp_path, FLUX_VALIDATED)
    p, _ = src_image(tmp_path)
    ed.openImage(str(p))
    assert "prompt" in json.loads(ed.runEdit("image.edit", json.dumps({"prompt": "  "})))["errors"][0]
    assert "not validated" in state(ed)["ops"]["image.edit"]
