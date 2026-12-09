"""Deterministic integration tests for ``SubprocessTransport`` using a lightweight fake worker.

The fake worker is a tiny ``tellpaint_worker`` package written into a temp directory. It speaks the same
JSON-lines protocol as the real worker but loads no backend, no weights and runs no inference.
"""
import os
import sys
import time

import pytest

from tellpaint_worker.app_controller import SubprocessTransport

# Written to disk as-is. Kept at column 0 so no dedent is needed; newlines are real line breaks.
FAKE_WORKER_LINES = [
    "import json, os, sys, time",
    "",
    "def emit(o):",
    "    sys.stdout.write(json.dumps(o) + chr(10))",
    "    sys.stdout.flush()",
    "",
    "mode = os.environ.get('FAKE_MODE', 'normal')",
    "emit({'event': 'ready'})",
    "if mode == 'crash_on_start':",
    "    sys.exit(3)",
    "import threading, queue",
    "cancelled = set()",
    "q = queue.Queue()",
    "def reader():",
    "    for line in sys.stdin:",
    "        m = json.loads(line)",
    "        if m.get('cmd') == 'cancel':",
    "            cancelled.add(m['id'])",
    "        else:",
    "            q.put(m)",
    "    q.put(None)",
    "threading.Thread(target=reader, daemon=True).start()",
    "while True:",
    "    msg = q.get()",
    "    if msg is None:",
    "        break",
    "    if mode == 'garbage':",
    "        sys.stdout.write('not json at all' + chr(10))",
    "        sys.stdout.flush()",
    "    cmd = msg.get('cmd')",
    "    if cmd == 'shutdown':",
    "        break",
    "    if cmd == 'capabilities':",
    "        emit({'event': 'capabilities', 'backends': [{'name': 'fake', 'kind': 'test', 'operations': ['image.generate'], 'available': True, 'validated': True}]})",
    "    elif cmd == 'diagnostics':",
    "        emit({'event': 'diagnostics', 'resources': {'system_ram_gib': None, 'gpus': None, 'unavailable': {'gpu': 'fake'}}})",
    "    elif cmd == 'run':",
    "        jid = msg['id']",
    "        emit({'event': 'phase', 'id': jid, 'phase': 'generating'})",
    "        if mode == 'die_after_run':",
    "            sys.exit(7)",
    "        for step in range(1000):",
    "            if jid in cancelled:",
    "                emit({'event': 'error', 'id': jid, 'error': {'code': 'cancelled', 'message': 'cancelled', 'hint': ''}})",
    "                break",
    "            emit({'event': 'progress', 'id': jid, 'step': step, 'total': 1000})",
    "            time.sleep(0.01)",
    "        else:",
    "            emit({'event': 'result', 'id': jid, 'artifacts': [], 'meta': {}})",
]


def _write_fake(tmp_path):
    pkg = tmp_path / "tellpaint_worker"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "__main__.py").write_text(chr(10).join(FAKE_WORKER_LINES) + chr(10), encoding="utf-8")
    return str(tmp_path)


def _wait_event(t, kinds, timeout=10.0):
    deadline = time.monotonic() + timeout
    seen = []
    while time.monotonic() < deadline:
        ev = t.next_event(0.2)
        if ev is None:
            continue
        seen.append(ev)
        if ev.get("event") in kinds:
            return ev, seen
    raise AssertionError(f"no {kinds} within {timeout}s; saw {seen}")


@pytest.fixture
def make_transport(tmp_path, monkeypatch):
    transports = []

    def factory(mode="normal"):
        monkeypatch.setenv("FAKE_MODE", mode)
        t = SubprocessTransport(sys.executable, _write_fake(tmp_path))
        transports.append(t)
        return t

    yield factory
    for t in transports:  # process cleanup: never leak a worker from a test
        if t._proc.poll() is None:
            t._proc.kill()
            t._proc.wait()


def test_startup_sends_ready_and_capabilities(make_transport):
    t = make_transport()
    ev, _ = _wait_event(t, {"ready"})
    assert ev["event"] == "ready"
    t.send({"cmd": "capabilities"})
    cap, _ = _wait_event(t, {"capabilities"})
    assert cap["backends"][0]["name"] == "fake"


def test_diagnostics_command_round_trip(make_transport):
    t = make_transport()
    _wait_event(t, {"ready"})
    t.send({"cmd": "diagnostics"})
    ev, _ = _wait_event(t, {"diagnostics"})
    assert ev["resources"]["system_ram_gib"] is None  # unknown stays None, never fabricated


def test_run_then_cancel_reaches_worker(make_transport):
    t = make_transport()
    _wait_event(t, {"ready"})
    t.send({"cmd": "run", "id": "j1", "op": "image.generate", "workspace": ".", "params": {}})
    _wait_event(t, {"progress"})  # job events are flowing
    t.send({"cmd": "cancel", "id": "j1"})
    ev, _ = _wait_event(t, {"error"})
    assert ev["id"] == "j1" and ev["error"]["code"] == "cancelled"


def test_invalid_worker_output_is_skipped_not_fatal(make_transport):
    t = make_transport("garbage")
    _wait_event(t, {"ready"})
    t.send({"cmd": "capabilities"})
    cap, _ = _wait_event(t, {"capabilities"})  # garbage lines between events are ignored
    assert cap["backends"]


def test_unexpected_termination_is_reported_as_eof(make_transport):
    t = make_transport("crash_on_start")
    ev, _ = _wait_event(t, {"_eof"})
    assert ev["event"] == "_eof"
    deadline = time.monotonic() + 5
    while t.alive() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not t.alive()


def test_worker_dying_mid_job_is_observed(make_transport):
    t = make_transport("die_after_run")
    _wait_event(t, {"ready"})
    t.send({"cmd": "run", "id": "j2", "op": "image.generate", "workspace": ".", "params": {}})
    ev, _ = _wait_event(t, {"_eof"})
    assert ev["event"] == "_eof"


def test_clean_shutdown_exits_process(make_transport):
    t = make_transport()
    _wait_event(t, {"ready"})
    assert t.close(timeout=10) is True
    assert t._proc.poll() is not None


def test_close_terminates_worker_that_does_not_exit(make_transport):
    t = make_transport()
    _wait_event(t, {"ready"})
    exited = t.close(timeout=0.0)  # zero grace: the worker cannot be waited on, so it is killed
    assert exited is False
    deadline = time.monotonic() + 5
    while t._proc.poll() is None and time.monotonic() < deadline:
        time.sleep(0.05)
    assert t._proc.poll() is not None  # not left running


def test_worker_path_is_isolated_to_temp_dir(make_transport, tmp_path):
    t = make_transport()
    _wait_event(t, {"ready"})
    assert os.path.isdir(os.path.join(str(tmp_path), "tellpaint_worker"))
    t.close(timeout=10)
