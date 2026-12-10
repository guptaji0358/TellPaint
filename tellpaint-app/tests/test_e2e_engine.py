"""End-to-end: C++ Engine CLI -> Python worker child process -> artifacts. Skips if engine not built."""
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


def engine(ws: Path, req: dict, name="req.json"):
    (ws / name).write_text(json.dumps(req))
    p = subprocess.run([str(ENGINE), "run", str(ws / name), "--workspace", str(ws), "--python", sys.executable,
                        "--worker-dir", str(ROOT / "worker")], capture_output=True, text=True, timeout=120)
    return p.returncode, [json.loads(l) for l in p.stdout.splitlines() if l.strip()]


def test_generate_via_engine(tmp_path):
    rc, ev = engine(tmp_path, {"op": "image.generate", "params": {"prompt": "a lighthouse", "allow_test": True,
                                                                  "width": 64, "height": 64, "num_images": 2}})
    assert rc == 0, ev
    assert [e["event"] for e in ev][-1] == "result"
    assert sum(e["event"] == "progress" for e in ev) == 2
    arts = ev[-1]["artifacts"]
    assert len(arts) == 2 and all(Path(a["path"]).is_file() for a in arts)


def test_generate_without_opt_in_is_backend_unavailable(tmp_path):
    rc, ev = engine(tmp_path, {"op": "image.generate", "params": {"prompt": "x"}})
    assert rc == 1 and ev[-1]["error"]["code"] == "backend_unavailable"


def test_inpaint_pixel_lock_via_engine(tmp_path):
    arr = np.random.default_rng(3).integers(0, 256, (40, 40, 3), dtype=np.uint8)
    Image.fromarray(arr).save(tmp_path / "a.png")
    m = np.zeros((40, 40), np.uint8); m[5:15, 5:15] = 255
    Image.fromarray(m).save(tmp_path / "m.png")
    rc, ev = engine(tmp_path, {"op": "image.inpaint", "params": {"image": "a.png", "mask": "m.png"}})
    assert rc == 0, ev
    out = np.asarray(Image.open(ev[-1]["artifacts"][0]["path"]).convert("RGB"))
    assert np.array_equal(out[m == 0], arr[m == 0])


def test_engine_rejects_before_spawning_worker(tmp_path):
    rc, ev = engine(tmp_path, {"op": "image.upscale", "params": {"image": "../x.png"}})
    assert rc == 1 and ev[-1]["error"]["code"] == "validation"
    rc, ev = engine(tmp_path, {"op": "image.bogus", "params": {}})
    assert rc == 1 and "unknown operation" in ev[-1]["error"]["message"]


def test_engine_bad_json_and_missing_file(tmp_path):
    (tmp_path / "bad.json").write_text("{nope")
    p = subprocess.run([str(ENGINE), "run", str(tmp_path / "bad.json")], capture_output=True, text=True)
    assert p.returncode == 1
    p = subprocess.run([str(ENGINE), "run", str(tmp_path / "none.json")], capture_output=True, text=True)
    assert p.returncode == 1


def test_capabilities_and_ops(tmp_path):
    p = subprocess.run([str(ENGINE), "capabilities", "--python", sys.executable, "--worker-dir", str(ROOT / "worker")],
                       capture_output=True, text=True, timeout=60)
    caps = json.loads(p.stdout.splitlines()[-1])
    names = {b["name"]: b for b in caps["backends"]}
    assert names["flux2-klein-4b"]["available"] is False
    assert names["opencv-classical"]["available"] is True
    ops = json.loads(subprocess.run([str(ENGINE), "ops"], capture_output=True, text=True).stdout)
    assert {o["id"] for o in ops["operations"]} >= {"image.generate", "image.inpaint"}


def _small_generate(prompt, **top):
    return {"op": "image.generate", **top, "params": {"prompt": prompt, "allow_test": True,
                                                       "width": 64, "height": 64, "num_images": 2}}


def test_numeric_job_id_runs_without_cancel_file(tmp_path):
    rc, ev = engine(tmp_path, _small_generate("numeric id", id=7))
    assert rc == 0, ev
    assert ev[-1]["event"] == "result" and ev[-1]["id"] == "7"


def test_stale_cancel_file_does_not_cancel_new_run(tmp_path):
    cancel = tmp_path / "cancel.flag"
    cancel.write_text("1")  # left behind by an earlier invocation that used the same path
    (tmp_path / "req.json").write_text(json.dumps(_small_generate("fresh run")))
    p = subprocess.run([str(ENGINE), "run", str(tmp_path / "req.json"), "--workspace", str(tmp_path),
                        "--python", sys.executable, "--worker-dir", str(ROOT / "worker"),
                        "--cancel-file", str(cancel)], capture_output=True, text=True, timeout=120)
    ev = [json.loads(l) for l in p.stdout.splitlines() if l.strip()]
    assert p.returncode == 0, ev
    assert ev[-1]["event"] == "result"


def test_cancel_targets_job_id_with_quotes_and_backslashes(tmp_path):
    import time
    job_id = 'q"uo\\te job'
    req = {"op": "image.generate", "id": job_id, "params": {
        "prompt": "cancel escaped", "allow_test": True, "width": 2048, "height": 2048, "num_images": 8}}
    (tmp_path / "req.json").write_text(json.dumps(req))
    cancel = tmp_path / "cancel.flag"
    p = subprocess.Popen([str(ENGINE), "run", str(tmp_path / "req.json"), "--workspace", str(tmp_path),
                          "--python", sys.executable, "--worker-dir", str(ROOT / "worker"),
                          "--cancel-file", str(cancel)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    time.sleep(0.5)  # let the job start
    cancel.write_text("1")
    out, _ = p.communicate(timeout=120)
    ev = [json.loads(l) for l in out.splitlines() if l.strip()]
    assert p.returncode == 3, ev
    assert ev[-1]["event"] == "error" and ev[-1]["error"]["code"] == "cancelled"
    assert ev[-1]["id"] == job_id


def test_cancel_file_forwards_cancel_to_worker(tmp_path):
    import time
    (tmp_path / "req.json").write_text(json.dumps({"op": "image.generate", "params": {
        "prompt": "cancel me", "allow_test": True, "width": 2048, "height": 2048, "num_images": 8}}))
    cancel = tmp_path / "cancel.flag"
    p = subprocess.Popen([str(ENGINE), "run", str(tmp_path / "req.json"), "--workspace", str(tmp_path),
                          "--python", sys.executable, "--worker-dir", str(ROOT / "worker"),
                          "--cancel-file", str(cancel)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    time.sleep(0.5)  # let the job start
    cancel.write_text("1")
    out, _ = p.communicate(timeout=120)
    ev = [json.loads(l) for l in out.splitlines() if l.strip()]
    assert p.returncode == 3, ev
    assert ev[-1]["event"] == "error" and ev[-1]["error"]["code"] == "cancelled"
    assert not any(e["event"] == "result" for e in ev)
