"""Bridge tests with an in-memory transport: no worker process, no weights."""
import json

import pytest

from tellpaint_worker.app_controller import AppController, Transport
from tellpaint_desktop.bridge import Bridge


class FakeTransport(Transport):
    def __init__(self, backends=None, alive=True):
        self.sent = []
        self.events = []
        self._alive = alive

    def send(self, msg):
        self.sent.append(msg)

    def next_event(self, timeout):
        return self.events.pop(0) if self.events else None

    def alive(self):
        return self._alive

    def request_stop(self):
        self._alive = False  # a well-behaved worker exits when asked

    def close(self, timeout):
        self._alive = False
        return True


CAPS = {"event": "capabilities", "backends": [
    {"name": "procedural-test", "kind": "test", "operations": ["image.generate"], "available": True,
     "validated": True, "checks": {}},
    {"name": "flux2-klein-4b", "kind": "ai", "operations": ["image.generate"], "available": False,
     "validated": False, "reason": "weights missing", "checks": {"dependencies": {"ok": False},
                                                                  "weights": {"ok": False}}},
]}
DIAG = {"event": "diagnostics", "resources": {"system_ram_gib": 16.0, "gpus": None, "cuda_available": None,
                                             "model_weights_dir": None, "unavailable": {"gpu": "nvidia-smi not found"}}}


def make(events=None, alive=True):
    t = FakeTransport(alive=alive)
    t.events = list(events or [])
    c = AppController(t, "ws", event_timeout=0)
    return Bridge(c), t, c


def snap(b):
    return json.loads(b.snapshotJson)


def test_startup_error_is_shown_without_controller():
    b = Bridge(None, startup_error="Could not start the worker")
    b.start()
    s = snap(b)
    assert s["startupError"] == "Could not start the worker"
    assert s["workerAlive"] is False and s["backends"] == []


def test_capabilities_flow_into_snapshot_and_selectable_list():
    b, t, c = make([CAPS])
    b.start()
    b.pumpEvents()
    s = snap(b)
    by_name = {r["name"]: r for r in s["backends"]}
    assert by_name["flux2-klein-4b"]["selectable"] is False
    assert by_name["flux2-klein-4b"]["block_reason"]  # specific reason, never blank for unavailable
    assert s["generateBackends"] == ["procedural-test"]
    assert {"type": "run"} not in t.sent  # refresh never submits a job


def test_resource_diagnostics_keep_unknown_as_null():
    b, t, c = make([DIAG])
    b.refreshResources()
    b.pumpEvents()
    s = snap(b)
    assert s["resourcesReported"] is True
    assert s["resources"]["gpus"] is None
    assert s["resources"]["cuda_available"] is None
    assert s["resources"]["unavailable"]["gpu"] == "nvidia-smi not found"


def test_generation_request_is_sent_to_worker_with_params():
    b, t, c = make([CAPS])
    b.pumpEvents()
    raw = b.submitGeneration("a red circle", 512, 256, "42", "procedural-test")
    out = json.loads(raw)
    assert out["errors"] == [] and out["job_id"] == "job1"
    run = [m for m in t.sent if m.get("cmd") == "run"][-1]
    assert run["params"]["prompt"] == "a red circle"
    assert run["params"]["seed"] == 42
    assert run["params"]["width"] == 512 and run["params"]["height"] == 256
    assert run["params"]["allow_test"] is True


def test_invalid_seed_and_dimensions_are_reported_not_sent():
    b, t, c = make([CAPS])
    b.pumpEvents()
    out = json.loads(b.submitGeneration("x", 512, 512, "abc", "procedural-test"))
    assert out["job_id"] is None and "Seed" in out["errors"][0]
    out = json.loads(b.submitGeneration("x", 500, 512, "", "procedural-test"))
    assert out["job_id"] is None and any("Width" in e for e in out["errors"])
    assert not [m for m in t.sent if m.get("cmd") == "run"]


def test_unselectable_backend_cannot_be_submitted():
    b, t, c = make([CAPS])
    b.pumpEvents()
    out = json.loads(b.submitGeneration("x", 512, 512, "", "flux2-klein-4b"))
    assert out["job_id"] is None and "cannot be selected" in out["errors"][0]


def test_job_lifecycle_events_update_snapshot():
    b, t, c = make([CAPS])
    b.pumpEvents()
    b.submitGeneration("x", 512, 512, "", "procedural-test")
    t.events += [
        {"event": "phase", "id": "job1", "phase": "initializing"},
        {"event": "progress", "id": "job1", "step": 3, "total": 10},
        {"event": "result", "id": "job1", "artifacts": [{"path": "C:/out/a.png"}], "meta": {}},
    ]
    b.pumpEvents()
    job = snap(b)["jobs"][-1]
    assert job["state"] == "completed"
    assert job["artifacts"] == ["C:/out/a.png"]


def test_progress_is_none_when_worker_gives_no_steps():
    b, t, c = make([CAPS])
    b.pumpEvents()
    b.submitGeneration("x", 512, 512, "", "procedural-test")
    t.events.append({"event": "phase", "id": "job1", "phase": "loading_model"})
    b.pumpEvents()
    job = snap(b)["jobs"][-1]
    assert job["state"] == "loading_model" and job["step"] is None and job["total"] is None


def test_cancel_reaches_worker_and_is_idempotent():
    b, t, c = make([CAPS])
    b.pumpEvents()
    b.submitGeneration("x", 512, 512, "", "procedural-test")
    assert b.cancelJob("job1") is True
    assert {"cmd": "cancel", "id": "job1"} in t.sent
    assert b.cancelJob("job1") is False  # second click does not send a second cancel


def test_cancelled_error_maps_to_cancelled_state():
    b, t, c = make([CAPS])
    b.pumpEvents()
    b.submitGeneration("x", 512, 512, "", "procedural-test")
    b.cancelJob("job1")
    t.events.append({"event": "error", "id": "job1", "error": {"code": "cancelled", "message": "x", "hint": ""}})
    b.pumpEvents()
    assert snap(b)["jobs"][-1]["state"] == "cancelled"


def test_worker_error_is_surfaced_with_code():
    b, t, c = make([CAPS])
    b.pumpEvents()
    b.submitGeneration("x", 512, 512, "", "procedural-test")
    t.events.append({"event": "error", "id": "job1", "error": {"code": "internal", "message": "boom", "hint": "retry"}})
    b.pumpEvents()
    job = snap(b)["jobs"][-1]
    assert job["state"] == "failed" and job["error"]["code"] == "internal"


def test_dead_worker_marks_active_job_failed_and_blocks_submission():
    b, t, c = make([CAPS])
    b.pumpEvents()
    b.submitGeneration("x", 512, 512, "", "procedural-test")
    t._alive = False
    b.pumpEvents()
    s = snap(b)
    assert s["jobs"][-1]["state"] == "failed"
    assert s["workerAlive"] is False
    out = json.loads(b.submitGeneration("x", 512, 512, "", "procedural-test"))
    assert out["job_id"] is None


def test_shutdown_cancels_active_job_closes_transport_and_is_idempotent():
    b, t, c = make([CAPS])
    b.pumpEvents()
    b.submitGeneration("x", 512, 512, "", "procedural-test")
    b.shutdown()
    s = snap(b)
    assert s["shutdown"]["cancel_sent"] == ["job1"]
    assert s["shutdown"]["worker_exited_cleanly"] is True
    b.shutdown()  # second call is a no-op, not an error
    assert snap(b)["workerAlive"] is False


class BrokenPipeTransport(FakeTransport):
    """Liveness says alive, but the pipe is already closed when we write (shutdown/crash race)."""
    def send(self, msg):
        if msg.get("cmd") in ("run", "cancel"):
            raise BrokenPipeError("pipe closed")
        super().send(msg)


def test_generate_reports_error_instead_of_raising_when_pipe_closes():
    t = BrokenPipeTransport()
    t.events = [CAPS]
    c = AppController(t, "ws", event_timeout=0)
    b = Bridge(c)
    b.pumpEvents()
    out = json.loads(b.submitGeneration("a cat", 512, 512, "", "procedural-test"))
    assert out["job_id"] is None and "Could not reach the worker" in out["errors"][0]


def test_cancel_reports_notice_instead_of_raising_when_pipe_closes():
    t = BrokenPipeTransport()
    c = AppController(t, "ws", event_timeout=0)
    b = Bridge(c)
    from tellpaint_worker.app_controller import Job
    c.jobs["job1"] = Job(id="job1", prompt="x", backend="procedural-test", state="generating")
    c.order.append("job1")
    assert b.cancelJob("job1") is False
    assert any("Could not reach the worker" in n for n in snap(b)["notices"])


def test_flux2_cannot_be_submitted_through_the_bridge():
    b, t, c = make([CAPS])
    b.pumpEvents()
    assert "flux2-klein-4b" not in snap(b)["generateBackends"]
    out = json.loads(b.submitGeneration("a cat", 512, 512, "", "flux2-klein-4b"))
    assert out["job_id"] is None and "cannot be selected" in out["errors"][0]
    assert not any(m.get("cmd") == "run" for m in t.sent)


# ---- non-blocking shutdown and worker diagnostics in the snapshot ------------------------------------
def test_request_shutdown_returns_immediately_and_quits_when_worker_gone():
    import time
    from PySide6.QtCore import QCoreApplication
    __import__("PySide6.QtGui", fromlist=["x"]).QGuiApplication.instance() or __import__("PySide6.QtGui", fromlist=["x"]).QGuiApplication([])
    b, t, c = make([CAPS])
    quits = []
    b.quitRequested.connect(lambda: quits.append(1))
    b.pumpEvents()
    t0 = time.monotonic()
    b.requestShutdown()
    assert time.monotonic() - t0 < 0.5
    end = time.monotonic() + 10
    while not quits and time.monotonic() < end:
        QCoreApplication.processEvents()
        time.sleep(0.01)
    s = snap(b)
    assert quits and s["shutdown"]["done"] and s["shutdown"]["worker_exited_cleanly"] is True
    assert b.shutdownDone is True


def test_stuck_worker_gets_force_terminated_after_grace_and_ui_sees_progress(monkeypatch):
    import time
    from PySide6.QtCore import QCoreApplication
    __import__("PySide6.QtGui", fromlist=["x"]).QGuiApplication.instance() or __import__("PySide6.QtGui", fromlist=["x"]).QGuiApplication([])
    from tellpaint_desktop import bridge as bm
    monkeypatch.setattr(bm, "CANCEL_GRACE_S", 0.05)
    monkeypatch.setattr(bm, "STOP_GRACE_S", 0.2)

    class Stuck(FakeTransport):
        forced = False
        def request_stop(self): pass          # ignores the stop request
        def force_stop(self): self.forced = True; self._alive = False

    t = Stuck()
    b = Bridge(AppController(t, "ws", event_timeout=0))
    b.requestShutdown()
    phases = set()
    end = time.monotonic() + 10
    while not b.shutdownDone and time.monotonic() < end:
        QCoreApplication.processEvents()
        phases.add(snap(b)["shutdown"]["phase"])
        time.sleep(0.01)
    s = snap(b)["shutdown"]
    assert t.forced and s["forced"] and s["worker_exited_cleanly"] is False and s["error"] == ""
    assert {"stopping", "terminating"} <= phases | {s["phase"]}


def test_worker_failure_is_exposed_in_snapshot_with_exit_code_and_stderr():
    class Dead(FakeTransport):
        def exit_code(self): return 3
        def diagnostics(self): return {"exit_code": 3, "stderr_tail": ["Traceback", "ImportError: boom"], "ready_seen": False}

    t = Dead(alive=False)
    b = Bridge(AppController(t, "ws", event_timeout=0))
    b.pumpEvents()
    w = snap(b)["worker"]
    assert w["state"] == "failed_to_start" and w["exit_code"] == 3
    assert "ImportError: boom" in w["message"] and "Exit code 3" in w["message"]
    assert w["stderr_tail"][-1] == "ImportError: boom"


def test_snapshot_carries_backend_eligibility_status():
    b, t, c = make([CAPS])
    b.pumpEvents()
    st = {r["name"]: r["status"] for r in snap(b)["backends"]}
    assert st["procedural-test"] == "ready" and st["flux2-klein-4b"] != "ready"
