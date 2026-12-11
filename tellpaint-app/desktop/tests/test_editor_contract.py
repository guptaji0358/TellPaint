"""Editor -> AppController -> worker path agrees with the canonical operation contract (ADR-001).

The canonical spec is contracts/operations.json; the editor, controller and worker schema must all match it.
No model, GPU or weights: the image.edit worker check uses a stub backend.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

pytest.importorskip("PySide6.QtQuick")
from PySide6.QtGui import QGuiApplication  # noqa: E402

from tellpaint_desktop.editor import EditorBridge  # noqa: E402
from tellpaint_worker.app_controller import AppController, Transport  # noqa: E402
from tellpaint_worker.backend import OpResult  # noqa: E402
from tellpaint_worker.errors import ValidationError  # noqa: E402
from tellpaint_worker.jobs import run_job  # noqa: E402
from tellpaint_worker.operations_generated import OP_SCHEMAS, PATH_PARAMS  # noqa: E402
from tellpaint_worker.registry import Registry  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]  # tellpaint-app/
sys.path.insert(0, str(ROOT / "contracts"))
from generate_contracts import load_spec  # noqa: E402

SPEC = load_spec()
SPEC_OPS = {op["id"]: op for op in SPEC["operations"]}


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


def test_editor_and_controller_edit_ops_are_the_contract_edit_ops():
    from tellpaint_desktop.editor import EDIT_OPS
    # Every editor op is a compute op in the canonical spec that takes an input image.
    for op in EDIT_OPS:
        assert op in SPEC_OPS, op
        assert SPEC_OPS[op]["tier"] == "compute", op
        assert SPEC_OPS[op]["needs_image"] is True, op
    # The editor and the controller expose the same set of ops: exactly the spec's image-input ops.
    # image.edit is intentionally included (the editor offers it); its eligibility is enforced by the
    # controller/worker, not by omitting it from the operation set.
    assert set(EDIT_OPS) == set(AppController.EDIT_OPS)
    assert set(EDIT_OPS) == {op for op in SPEC_OPS if SPEC_OPS[op]["needs_image"]}
    assert "image.edit" in EDIT_OPS


def test_editor_sends_mask_only_for_ops_whose_worker_schema_needs_one():
    from tellpaint_desktop.editor import EDIT_OPS
    for op in EDIT_OPS:
        assert OP_SCHEMAS[op]["needs_mask"] is (op == "image.inpaint"), op


def test_worker_schema_and_path_params_are_the_generated_contract():
    expected = {op["id"]: {"required": op["worker_required"], "needs_image": op["needs_image"],
                           "needs_mask": op["needs_mask"]} for op in SPEC["operations"]}
    assert OP_SCHEMAS == expected
    assert list(PATH_PARAMS) == SPEC["path_params"]


def test_editor_refuses_image_edit_because_the_controller_does_not_submit_it(tmp_path):
    t = Fake()
    # FLUX.2 is present, weights complete, but NOT validated: it must be refused and nothing submitted.
    unvalidated_checks = {"dependencies": {"ok": True, "detail": "ok"}, "weights": {"ok": True, "detail": "complete"},
                          "hardware": {"ok": True, "detail": "cuda"}, "validation": {"ok": False, "detail": "NOT validated"},
                          "initialization": {"ok": None, "detail": "not loaded yet"}}
    t.events = [{"event": "capabilities", "backends": [
        {"name": "opencv-classical", "kind": "classical", "available": True, "validated": True, "checks": {},
         "operations": ["image.inpaint", "image.outpaint", "image.upscale", "image.denoise", "image.adjust"]},
        {"name": "flux2-klein-4b", "kind": "ai", "license": "test", "available": True, "validated": False,
         "reason": "", "checks": unvalidated_checks, "operations": ["image.generate", "image.edit"]}]}]
    c = AppController(t, str(tmp_path / "ws"), event_timeout=0)
    (tmp_path / "ws").mkdir()
    from tellpaint_desktop.bridge import Bridge
    b = Bridge(c)
    b.pumpEvents()
    ed = EditorBridge(b)
    arr = np.zeros((8, 8, 3), np.uint8)
    src = tmp_path / "in.png"
    Image.fromarray(arr).save(src)
    assert ed.openImage(str(src)) == ""
    r = json.loads(ed.runEdit("image.edit", json.dumps({"prompt": "make it blue"})))
    assert r["job_id"] is None
    assert any("flux2-klein-4b" in e and "not validated" in e.lower() for e in r["errors"]), r
    assert not [m for m in t.sent if m.get("cmd") == "run"]  # unvalidated FLUX.2 cannot execute


class StubEditBackend:
    """Stand-in for a conditioned backend: records what the worker hands it. No model involved."""
    name = "stub-edit"
    kind = "classical"
    license = "test"
    operations = ("image.edit",)
    validated = True
    calls = []

    def available(self):
        return True, ""

    def run(self, op, ctx, inputs):
        self.calls.append((op, sorted(inputs), len(inputs.get("references", []))))
        return OpResult([inputs["image"]], {"backend": self.name})


def _write_png(path: Path, w=16, h=12):
    Image.fromarray(np.full((h, w, 3), 128, np.uint8)).save(path)
    return path


def test_worker_image_edit_refuses_masks_and_accepts_bounded_references(tmp_path):
    ws = tmp_path / "ws"
    (ws / "inputs").mkdir(parents=True)
    _write_png(ws / "inputs" / "src.png")
    _write_png(ws / "inputs" / "ref1.png")
    _write_png(ws / "inputs" / "mask.png")
    reg = Registry([StubEditBackend()])
    noop_progress = lambda a, b: None  # noqa: E731
    noop_cancel = lambda: None  # noqa: E731

    # Mask-conditioned editing is refused at the worker boundary (documented limitation).
    with pytest.raises(ValidationError, match="mask-conditioned editing is not supported"):
        run_job(reg, {"id": "j1", "op": "image.edit", "workspace": str(ws),
                      "params": {"prompt": "x", "image": "inputs/src.png", "mask": "inputs/mask.png"}},
                noop_progress, noop_cancel)

    # Too many references is refused; the contract's worker schema requires prompt + image.
    with pytest.raises(ValidationError, match="at most 3"):
        run_job(reg, {"id": "j2", "op": "image.edit", "workspace": str(ws),
                      "params": {"prompt": "x", "image": "inputs/src.png",
                                 "references": ["inputs/ref1.png"] * 4}},
                noop_progress, noop_cancel)
    with pytest.raises(ValidationError, match="missing parameter: prompt"):
        run_job(reg, {"id": "j3", "op": "image.edit", "workspace": str(ws),
                      "params": {"image": "inputs/src.png"}}, noop_progress, noop_cancel)

    # A valid request reaches the backend with the source and the references loaded.
    StubEditBackend.calls.clear()
    res = run_job(reg, {"id": "j4", "op": "image.edit", "workspace": str(ws),
                        "params": {"prompt": "make it blue", "image": "inputs/src.png",
                                   "references": ["inputs/ref1.png"], "out_dir": "outputs"}},
                  noop_progress, noop_cancel)
    assert StubEditBackend.calls == [("image.edit", ["image", "references"], 1)]
    assert res["artifacts"] and Path(res["artifacts"][0]["path"]).is_file()
