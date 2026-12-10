import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from tellpaint_worker.errors import BackendUnavailable, Cancelled, ValidationError
from tellpaint_worker.jobs import run_job
from tellpaint_worker.registry import Registry

WORKER_DIR = Path(__file__).resolve().parents[1]


def _noop(*a):
    pass


def make_image(ws: Path, name="in.png", size=(64, 48)):
    rng = np.random.default_rng(1)
    arr = rng.integers(0, 256, (size[1], size[0], 3), dtype=np.uint8)
    Image.fromarray(arr).save(ws / name)
    return arr


def run(ws, op, **params):
    return run_job(Registry(), {"id": "t1", "op": op, "workspace": str(ws), "params": params}, _noop, _noop)


def load(path):
    return np.asarray(Image.open(path).convert("RGB"))


def test_generate_requires_opt_in_for_test_backend(tmp_path):
    with pytest.raises(BackendUnavailable):  # flux unavailable here, test backend not auto-selected
        run(tmp_path, "image.generate", prompt="a cat")


def test_generate_procedural_deterministic_and_sized(tmp_path):
    a = run(tmp_path, "image.generate", prompt="a cat", allow_test=True, width=128, height=64, num_images=2, seed=5)
    b = run(tmp_path, "image.generate", prompt="a cat", allow_test=True, width=128, height=64, num_images=2, seed=5,
            out_dir="outputs2")
    assert len(a["artifacts"]) == 2
    assert (a["artifacts"][0]["width"], a["artifacts"][0]["height"]) == (128, 64)
    assert np.array_equal(load(a["artifacts"][0]["path"]), load(b["artifacts"][0]["path"]))
    assert not np.array_equal(load(a["artifacts"][0]["path"]), load(a["artifacts"][1]["path"]))
    assert "not interpreted" in a["meta"]["warning"]


@pytest.mark.parametrize("w,h,n", [(100, 64, 1), (64, 64, 0), (4096, 64, 1)])
def test_generate_validation(tmp_path, w, h, n):
    with pytest.raises(ValidationError):
        run(tmp_path, "image.generate", prompt="x", allow_test=True, width=w, height=h, num_images=n)


def test_inpaint_is_pixel_locked_outside_mask(tmp_path):
    orig = make_image(tmp_path)
    mask = np.zeros((48, 64), np.uint8)
    mask[10:20, 10:30] = 255
    Image.fromarray(mask).save(tmp_path / "m.png")
    r = run(tmp_path, "image.inpaint", image="in.png", mask="m.png")
    out = load(r["artifacts"][0]["path"])
    assert out.shape == orig.shape
    assert np.array_equal(out[mask == 0], orig[mask == 0])      # outside: byte-identical
    assert not np.array_equal(out[mask > 0], orig[mask > 0])    # inside: changed


def test_inpaint_rejects_empty_and_mismatched_mask(tmp_path):
    make_image(tmp_path)
    Image.fromarray(np.zeros((48, 64), np.uint8)).save(tmp_path / "empty.png")
    Image.fromarray(np.full((10, 10), 255, np.uint8)).save(tmp_path / "small.png")
    with pytest.raises(ValidationError, match="empty"):
        run(tmp_path, "image.inpaint", image="in.png", mask="empty.png")
    with pytest.raises(ValidationError, match="size"):
        run(tmp_path, "image.inpaint", image="in.png", mask="small.png")


def test_outpaint_expands_and_preserves_original(tmp_path):
    orig = make_image(tmp_path)
    r = run(tmp_path, "image.outpaint", image="in.png", left=8, right=8, top=4, bottom=4)
    out = load(r["artifacts"][0]["path"])
    assert out.shape == (48 + 8, 64 + 16, 3)
    assert np.array_equal(out[4:52, 8:72], orig)
    with pytest.raises(ValidationError):
        run(tmp_path, "image.outpaint", image="in.png")


def test_upscale_and_bounds(tmp_path):
    make_image(tmp_path)
    out = load(run(tmp_path, "image.upscale", image="in.png", factor=2)["artifacts"][0]["path"])
    assert out.shape == (96, 128, 3)
    with pytest.raises(ValidationError):
        run(tmp_path, "image.upscale", image="in.png", factor=9)


def test_denoise_reduces_noise(tmp_path):
    rng = np.random.default_rng(0)
    clean = np.full((64, 64, 3), 128, np.uint8)
    noisy = np.clip(clean + rng.normal(0, 20, clean.shape), 0, 255).astype(np.uint8)
    Image.fromarray(noisy).save(tmp_path / "in.png")
    out = load(run(tmp_path, "image.denoise", image="in.png", strength=10)["artifacts"][0]["path"])
    assert np.abs(out.astype(int) - 128).mean() < np.abs(noisy.astype(int) - 128).mean()


def test_adjust_exposure_and_identity(tmp_path):
    orig = make_image(tmp_path)
    same = load(run(tmp_path, "image.adjust", image="in.png")["artifacts"][0]["path"])
    assert np.abs(same.astype(int) - orig.astype(int)).max() <= 1
    bright = load(run(tmp_path, "image.adjust", image="in.png", exposure=1.3)["artifacts"][0]["path"])
    assert bright.mean() > orig.mean()


def test_path_traversal_blocked(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    make_image(tmp_path, "secret.png")
    make_image(ws, "x.png")
    with pytest.raises(ValidationError, match="escapes"):
        run(ws, "image.upscale", image="../secret.png")
    with pytest.raises(ValidationError, match="escapes"):
        run(ws, "image.upscale", image="x.png", out_dir="../outside")


def test_unknown_op_and_backend(tmp_path):
    with pytest.raises(ValidationError):
        run(tmp_path, "image.teleport")
    with pytest.raises(ValidationError):
        run(tmp_path, "image.generate", prompt="x", backend="nope")


def test_corrupt_image_is_validation_error(tmp_path):
    (tmp_path / "in.png").write_bytes(b"not a png")
    with pytest.raises(ValidationError):
        run(tmp_path, "image.upscale", image="in.png")


def test_cancellation_stops_generation(tmp_path):
    calls = {"n": 0}

    def check():
        calls["n"] += 1
        if calls["n"] > 2:
            raise Cancelled("job cancelled")

    with pytest.raises(Cancelled):
        run_job(Registry(), {"id": "c", "op": "image.generate", "workspace": str(tmp_path),
                             "params": {"prompt": "x", "allow_test": True, "num_images": 8}}, _noop, check)
    assert not list(tmp_path.rglob("*.png"))


def test_flux_backend_reports_unavailable_without_download():
    info = {b["name"]: b for b in Registry().describe()}
    assert info["flux2-klein-4b"]["available"] is False
    assert info["flux2-klein-4b"]["reason"]
    assert info["opencv-classical"]["available"] is True


def test_stdio_protocol_end_to_end(tmp_path):
    make_image(tmp_path)
    p = subprocess.Popen([sys.executable, "-m", "tellpaint_worker"], cwd=WORKER_DIR, text=True,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    reqs = [{"cmd": "capabilities"},
            {"cmd": "run", "id": "a", "op": "image.upscale", "workspace": str(tmp_path), "params": {"image": "in.png"}},
            {"cmd": "run", "id": "b", "op": "image.upscale", "workspace": str(tmp_path), "params": {"image": "missing.png"}},
            {"cmd": "shutdown"}]
    out, err = p.communicate("\n".join(json.dumps(r) for r in reqs) + "\n", timeout=60)
    events = [json.loads(l) for l in out.splitlines()]
    assert events[0] == {"event": "ready"}
    assert any(e["event"] == "capabilities" for e in events)
    assert any(e["event"] == "result" and e["id"] == "a" for e in events)
    errs = [e for e in events if e["event"] == "error" and e["id"] == "b"]
    assert errs and errs[0]["error"]["code"] == "validation"
    assert p.returncode == 0


def test_stdio_cancel_command_stops_running_job(tmp_path):
    p = subprocess.Popen([sys.executable, "-m", "tellpaint_worker"], cwd=WORKER_DIR, text=True,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    req = {"cmd": "run", "id": "x", "op": "image.generate", "workspace": str(tmp_path),
           "params": {"prompt": "cancel me", "allow_test": True, "width": 2048, "height": 2048, "num_images": 8}}
    p.stdin.write(json.dumps(req) + "\n")
    p.stdin.flush()
    events = []
    for line in p.stdout:  # wait for the first progress event: the job is now running
        ev = json.loads(line)
        events.append(ev)
        if ev.get("event") == "progress" and ev.get("id") == "x":
            break
    p.stdin.write(json.dumps({"cmd": "cancel", "id": "x"}) + "\n")
    p.stdin.write(json.dumps({"cmd": "shutdown"}) + "\n")
    p.stdin.flush()
    rest, err = p.communicate(timeout=60)
    events += [json.loads(l) for l in rest.splitlines()]
    assert p.returncode == 0, err
    assert not any(e["event"] == "result" and e["id"] == "x" for e in events)
    errs = [e for e in events if e["event"] == "error" and e["id"] == "x"]
    assert errs and errs[0]["error"]["code"] == "cancelled"
    assert sum(1 for e in events if e["event"] == "progress" and e["id"] == "x") < 8


@pytest.mark.parametrize("job_id", ['q"uo\te job', "../escape", "a/b", "CON", "x" * 200])
def test_unsafe_job_id_yields_a_valid_output_file(tmp_path, job_id):
    rq = {"op": "image.generate", "id": job_id, "params": {"prompt": "p", "allow_test": True,
                                                          "width": 64, "height": 64, "num_images": 1}}
    res = run_job(Registry(), dict(rq, workspace=str(tmp_path)), _noop, _noop)
    (art,) = res["artifacts"]
    path = Path(art["path"])
    assert path.is_file() and path.parent == tmp_path / "outputs"
    assert len(path.name) <= 120
