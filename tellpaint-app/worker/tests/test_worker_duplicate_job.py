"""Real-subprocess tests for duplicate job-ID rejection (``duplicate_job``).

Uses the real ``python -m tellpaint_worker`` process and the image helper from ``test_worker``.
Only the procedural test backend runs (``allow_test``); no model, weights or GPU are involved.
"""
import json
import subprocess
import sys

from test_worker import WORKER_DIR, make_image

# Large enough that the job is still running when the test reacts to its first progress event.
LONG_GENERATE = {"prompt": "long", "allow_test": True, "width": 2048, "height": 2048, "num_images": 8}


def _spawn():
    return subprocess.Popen([sys.executable, "-m", "tellpaint_worker"], cwd=WORKER_DIR, text=True,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def _send(p, obj):
    p.stdin.write(json.dumps(obj) + "\n")
    p.stdin.flush()


def _run(jid, ws, op="image.upscale", **params):
    params = params or {"image": "in.png"}
    return {"cmd": "run", "id": jid, "op": op, "workspace": str(ws), "params": params}


def _read_until(p, predicate):
    """Read stdout events until ``predicate`` matches one; returns all events read so far."""
    events = []
    for line in p.stdout:
        ev = json.loads(line)
        events.append(ev)
        if predicate(ev):
            break
    return events


def _finish(p, events):
    rest, err = p.communicate(json.dumps({"cmd": "shutdown"}) + "\n", timeout=120)
    events += [json.loads(l) for l in rest.splitlines()]
    assert p.returncode == 0, err
    return events


def _terminal(events, jid):
    """Terminal events of the job itself. A ``duplicate_job`` rejection is not the original's outcome."""
    return [e for e in events if e["event"] in ("result", "error") and e["id"] == jid
            and not (e["event"] == "error" and e["error"]["code"] == "duplicate_job")]


def _duplicates(events, jid):
    return [e for e in events if e["event"] == "error" and e["id"] == jid
            and e["error"]["code"] == "duplicate_job"]


def test_duplicate_while_running_is_rejected_and_original_survives(tmp_path):
    make_image(tmp_path)
    p = _spawn()
    _send(p, _run("d", tmp_path, "image.generate", **LONG_GENERATE))
    events = _read_until(p, lambda e: e.get("event") == "progress" and e.get("id") == "d")
    _send(p, _run("d", tmp_path))  # same ID while the original is running
    events += _read_until(p, lambda e: e.get("event") == "error" and e.get("error", {}).get("code") == "duplicate_job")
    assert len(_duplicates(events, "d")) == 1
    assert not any(e["event"] == "error" and e["error"]["code"] == "cancelled" for e in events)  # original untouched
    _send(p, {"cmd": "cancel", "id": "d"})  # the explicit cancel still reaches the original
    events = _finish(p, events)
    terminal = _terminal(events, "d")
    assert len(terminal) == 1, terminal
    assert terminal[0]["event"] == "error" and terminal[0]["error"]["code"] == "cancelled"


def test_duplicate_while_pending_does_not_disturb_queue(tmp_path):
    make_image(tmp_path)
    p = _spawn()
    _send(p, _run("p", tmp_path, "image.generate", **LONG_GENERATE))  # occupies the worker
    _send(p, _run("q", tmp_path))  # accepted, waits behind "p"
    _send(p, _run("q", tmp_path))  # duplicate of a pending job
    events = _read_until(p, lambda e: e.get("event") == "error" and e.get("error", {}).get("code") == "duplicate_job")
    assert len(_duplicates(events, "q")) == 1
    _send(p, {"cmd": "cancel", "id": "p"})
    events = _finish(p, events)
    assert [e["event"] for e in _terminal(events, "p")] == ["error"]
    q_terminal = _terminal(events, "q")
    assert len(q_terminal) == 1 and q_terminal[0]["event"] == "result"  # the pending original still completes


def test_numeric_and_string_ids_normalize_to_the_same_job(tmp_path):
    make_image(tmp_path)
    p = _spawn()
    _send(p, _run(7, tmp_path, "image.generate", **LONG_GENERATE))
    _read_until(p, lambda e: e.get("event") == "progress" and e.get("id") == "7")
    _send(p, _run("7", tmp_path))  # string form of the numeric ID
    events = _read_until(p, lambda e: e.get("event") == "error" and e.get("error", {}).get("code") == "duplicate_job")
    assert len(_duplicates(events, "7")) == 1
    _send(p, {"cmd": "cancel", "id": 7})  # numeric cancel matches the string-keyed job
    events = _finish(p, events)
    assert _terminal(events, "7")[0]["error"]["code"] == "cancelled"


def test_id_is_reusable_after_normal_completion(tmp_path):
    make_image(tmp_path)
    p = _spawn()
    _send(p, _run("r", tmp_path))
    # Wait for the terminal event before reusing the ID: the reuse must be accepted, not rejected.
    first = _read_until(p, lambda e: e.get("event") in ("result", "error") and e.get("id") == "r")
    _send(p, _run("r", tmp_path))
    events = _finish(p, first)
    assert not _duplicates(events, "r")
    assert [e["event"] for e in _terminal(events, "r")] == ["result", "result"]


def test_id_is_reusable_after_cancellation(tmp_path):
    make_image(tmp_path)
    p = _spawn()
    _send(p, _run("c", tmp_path, "image.generate", **LONG_GENERATE))
    _read_until(p, lambda e: e.get("event") == "progress" and e.get("id") == "c")
    _send(p, {"cmd": "cancel", "id": "c"})
    events = _read_until(p, lambda e: e.get("event") == "error" and e.get("id") == "c")
    assert events[-1]["error"]["code"] == "cancelled"
    _send(p, _run("c", tmp_path))  # the cancelled ID must not poison this run
    events = _finish(p, events)
    assert not _duplicates(events, "c")
    assert [e["event"] for e in _terminal(events, "c")] == ["error", "result"]


def test_stale_cancel_does_not_cancel_a_later_job(tmp_path):
    make_image(tmp_path)
    p = _spawn()
    _send(p, {"cmd": "cancel", "id": "s"})  # nothing is running under this ID
    _send(p, _run("s", tmp_path))
    events = _finish(p, [])
    assert [e["event"] for e in _terminal(events, "s")] == ["result"]
