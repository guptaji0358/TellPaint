"""Stage A vertical slice through the real C++ Engine -> Python worker boundary.

Prompt -> image.generate (procedural TEST backend, explicit opt-in) -> image.inpaint with a
user mask -> automated pixel-lock comparison against the generated image.

Skips when the engine binary has not been built (see docs/BUILD.md).
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "engine" / "build" / "tellpaint-engine.exe"
pytestmark = pytest.mark.skipif(not ENGINE.exists(), reason="engine not built (see docs/BUILD.md)")


def run_engine(ws: Path, req: dict, name: str = "req.json"):
    (ws / name).write_text(json.dumps(req))
    p = subprocess.run([str(ENGINE), "run", str(ws / name), "--workspace", str(ws), "--python", sys.executable,
                        "--worker-dir", str(ROOT / "worker")], capture_output=True, text=True, timeout=180)
    events = [json.loads(line) for line in p.stdout.splitlines() if line.strip()]
    return p.returncode, events


def rel(ws: Path, artifact_path: str) -> str:
    """Engine forbids absolute paths in requests, so pass workspace-relative paths onward."""
    return Path(artifact_path).resolve().relative_to(ws.resolve()).as_posix()


def test_generate_then_pixel_locked_inpaint(tmp_path):
    rc, ev = run_engine(tmp_path, {"op": "image.generate", "params": {
        "prompt": "a lighthouse at dusk", "allow_test": True, "width": 64, "height": 64, "seed": 7}})
    assert rc == 0, ev
    gen_path = ev[-1]["artifacts"][0]["path"]
    generated = np.asarray(Image.open(gen_path).convert("RGB"))
    assert generated.shape == (64, 64, 3)

    mask = np.zeros((64, 64), np.uint8)
    mask[20:40, 24:44] = 255
    Image.fromarray(mask).save(tmp_path / "mask.png")

    rc, ev = run_engine(tmp_path, {"op": "image.inpaint", "params": {
        "image": rel(tmp_path, gen_path), "mask": "mask.png"}}, name="req2.json")
    assert rc == 0, ev
    out = np.asarray(Image.open(ev[-1]["artifacts"][0]["path"]).convert("RGB"))

    # Automated pixel-lock check: every pixel outside the permitted mask is byte-identical.
    assert out.shape == generated.shape
    assert np.array_equal(out[mask == 0], generated[mask == 0])
    # The masked region is actually re-synthesised (not a pure copy).
    assert not np.array_equal(out[mask > 0], generated[mask > 0])


def test_generate_rejects_bad_dimensions_with_actionable_error(tmp_path):
    rc, ev = run_engine(tmp_path, {"op": "image.generate", "params": {
        "prompt": "x", "allow_test": True, "width": 63, "height": 64}})
    assert rc == 1
    assert ev[-1]["error"]["code"] == "validation"
    assert "multiples of 8" in ev[-1]["error"]["message"]


def test_inpaint_rejects_mask_size_mismatch(tmp_path):
    arr = np.random.default_rng(1).integers(0, 256, (40, 40, 3), dtype=np.uint8)
    Image.fromarray(arr).save(tmp_path / "a.png")
    Image.fromarray(np.full((20, 20), 255, np.uint8)).save(tmp_path / "small.png")
    rc, ev = run_engine(tmp_path, {"op": "image.inpaint", "params": {"image": "a.png", "mask": "small.png"}})
    assert rc == 1
    assert ev[-1]["error"]["code"] == "validation"
    assert "mask size" in ev[-1]["error"]["message"]


def test_inpaint_rejects_non_image_input(tmp_path):
    (tmp_path / "bogus.png").write_bytes(b"not a png")
    Image.fromarray(np.full((8, 8), 255, np.uint8)).save(tmp_path / "m.png")
    rc, ev = run_engine(tmp_path, {"op": "image.inpaint", "params": {"image": "bogus.png", "mask": "m.png"}})
    assert rc == 1
    assert ev[-1]["error"]["code"] == "validation"


def test_inpaint_rejects_path_traversal_in_engine(tmp_path):
    Image.fromarray(np.full((8, 8), 255, np.uint8)).save(tmp_path / "m.png")
    rc, ev = run_engine(tmp_path, {"op": "image.inpaint", "params": {"image": "../a.png", "mask": "m.png"}})
    assert rc == 1
    assert ev[-1]["error"]["code"] == "validation"
