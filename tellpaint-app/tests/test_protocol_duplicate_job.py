"""C++ engine <-> Python worker agreement for the ``duplicate_job`` error.

The worker's reply shape is taken from a real worker subprocess. The engine side is checked against its
exit-code mapping in ``engine/src/main.cpp``. The engine CLI runs one request per process, so the duplicate
case itself is covered by ``worker/tests/test_worker_duplicate_job.py``.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKER_DIR = ROOT / "worker"
ENGINE_SRC = ROOT / "engine" / "src" / "main.cpp"

sys.path[:0] = [str(WORKER_DIR), str(WORKER_DIR / "tests")]
from test_worker import make_image  # noqa: E402  (shared helper, not duplicated here)


def test_worker_duplicate_reply_has_engine_error_shape(tmp_path):
    make_image(tmp_path)
    p = subprocess.Popen([sys.executable, "-m", "tellpaint_worker"], cwd=WORKER_DIR, text=True,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    long_req = {"cmd": "run", "id": 3, "op": "image.generate", "workspace": str(tmp_path),
                "params": {"prompt": "p", "allow_test": True, "width": 2048, "height": 2048, "num_images": 8}}
    dup_req = {"cmd": "run", "id": "3", "op": "image.upscale", "workspace": str(tmp_path), "params": {"image": "in.png"}}
    p.stdin.write(json.dumps(long_req) + "\n" + json.dumps(dup_req) + "\n")
    p.stdin.flush()
    dup = None
    for line in p.stdout:  # the duplicate is answered while the original is still running
        ev = json.loads(line)
        if ev.get("event") == "error" and ev.get("error", {}).get("code") == "duplicate_job":
            dup = ev
            break
    assert dup is not None
    assert dup["id"] == "3"  # numeric ID normalized to the string form used in every event
    assert set(dup["error"]) == {"code", "message", "hint"}  # same keys as every other engine-visible error
    p.stdin.write(json.dumps({"cmd": "cancel", "id": 3}) + "\n" + json.dumps({"cmd": "shutdown"}) + "\n")
    p.stdin.flush()
    p.communicate(timeout=120)
    assert p.returncode == 0


def test_engine_maps_duplicate_job_to_validation_style_exit_code():
    src = ENGINE_SRC.read_text(encoding="utf-8")
    m = re.search(r'return code == "cancelled" \? 3 : (.+?);', src, re.S)
    assert m, "engine exit-code mapping not found"
    mapping = m.group(1)
    # the engine knows the code the worker now emits, and it exits 1 (rejected before any work), like validation
    assert re.search(r'code == "duplicate_job"\)\s*\?\s*1\s*:\s*2', mapping)
