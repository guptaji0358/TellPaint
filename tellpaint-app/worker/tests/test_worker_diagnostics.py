"""Deterministic tests: stderr capture, startup/exit diagnostics, bounded logs, non-blocking shutdown, eligibility.

A tiny fake ``tellpaint_worker`` package written to a temp dir stands in for the worker: no backend, weights or GPU.
"""
import sys
import time

import pytest

from tellpaint_worker import eligibility
from tellpaint_worker.app_controller import AppController, SubprocessTransport
from tellpaint_worker.diagnostics import BoundedLog

FAKE = r'''
import json, os, sys, time, threading, queue
mode = os.environ.get("FAKE_MODE", "normal")
def emit(o):
    sys.stdout.write(json.dumps(o) + chr(10)); sys.stdout.flush()
if mode == "startup_fail":
    sys.stderr.write("ImportError: no module named torch" + chr(10)); sys.stderr.flush(); sys.exit(5)
if mode == "silent":
    time.sleep(60)
if mode == "flood":
    for i in range(3000):
        sys.stderr.write("x" * 5000 + chr(10))
    sys.stderr.flush()
if mode == "secret":
    sys.stderr.write("auth failed api_key=" + os.environ["FAKE_SECRET"] + chr(10)); sys.stderr.flush()
emit({"event": "ready"})
q = queue.Queue()
def reader():
    for line in sys.stdin:
        q.put(json.loads(line))
    q.put(None)
threading.Thread(target=reader, daemon=True).start()
while True:
    m = q.get()
    if m is None:
        break
    c = m.get("cmd")
    if c == "shutdown" and mode != "ignore_shutdown":
        break
    if c == "run":
        emit({"event": "phase", "id": m["id"], "phase": "generating"})
        if mode == "die_after_run":
            sys.stderr.write("CUDA out of memory" + chr(10)); sys.stderr.flush(); os._exit(9)
    if c == "capabilities":
        emit({"event": "capabilities", "backends": [{"name": "p", "kind": "test", "operations": ["image.generate"],
              "available": True, "validated": True}]})
'''


@pytest.fixture
def make(tmp_path, monkeypatch):
    pkg = tmp_path / "tellpaint_worker"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "__main__.py").write_text(FAKE)
    made = []

    def f(mode="normal", **kw):
        monkeypatch.setenv("FAKE_MODE", mode)
        t = SubprocessTransport(sys.executable, str(tmp_path))
        made.append(t)
        return t, AppController(t, str(tmp_path), event_timeout=0.05, **kw)

    yield f
    for t in made:
        if t.alive():
            t._proc.kill()
        t._proc.wait()


def until(pred, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.02)
    return False


# ---- BoundedLog -------------------------------------------------------------------------------------
def test_bounded_log_caps_lines_and_line_length():
    log = BoundedLog(max_lines=10, max_line_chars=50)
    for i in range(1000):
        log.add(f"line {i} " + "y" * 500)
    assert len(log) == 10 and log.dropped == 990 and log.total == 1000
    tail = log.tail(3)
    assert tail[-1].startswith("line 999") and all(len(x) < 80 for x in tail)


def test_bounded_log_redacts_credentials_and_skips_blank():
    log = BoundedLog()
    log.add("   ")
    log.add("token=abcdef1234567890SECRET")
    assert len(log) == 1 and "abcdef1234567890SECRET" not in log.tail()[0]


# ---- stderr capture / startup failure / unexpected exit ---------------------------------------------
def test_stderr_is_captured_and_startup_failure_reports_exit_code(make):
    t, c = make("startup_fail")
    assert until(lambda: not t.alive())
    assert until(lambda: any("no module named torch" in l for l in t.diagnostics()["stderr_tail"]))
    c.pump()
    st = c.worker_status()
    assert st["state"] == "failed_to_start" and st["exit_code"] == 5
    assert "Exit code 5" in st["message"] and "no module named torch" in st["message"]
    assert any("failed to start" in n for n in c.notices)


def test_unexpected_exit_fails_active_job_with_context(make):
    t, c = make("die_after_run")
    assert until(lambda: t.ready_seen)
    c.refresh_backends()
    jid, errs = c.generate("a", 64, 64, None, "p")
    assert errs == []
    assert until(lambda: not t.alive())
    assert until(lambda: any("out of memory" in l for l in t.diagnostics()["stderr_tail"]))
    c.pump()
    j = c.jobs[jid]
    assert j.state == "failed" and j.error["code"] == "worker_exited" and j.error["exit_code"] == 9
    assert "Exit code 9" in j.error["message"] and "out of memory" in j.error["message"]
    assert c.worker_status()["state"] == "exited"


def test_unresponsive_worker_is_reported_after_startup_timeout(make):
    t, c = make("silent", startup_timeout=0.2)
    time.sleep(0.4)
    assert c.worker_status()["state"] == "unresponsive"


def test_stderr_flood_stays_bounded_and_worker_still_responds(make):
    t, c = make("flood")
    assert until(lambda: t.ready_seen, 30)
    c.refresh_backends(timeout=20)
    assert c.backends_reported
    assert len(t.log) <= 200 and t.log.dropped > 0
    assert all(len(l) < 600 for l in t.diagnostics()["stderr_tail"])


def test_secret_in_stderr_is_redacted(make, monkeypatch):
    monkeypatch.setenv("FAKE_SECRET", "s3cr3t-value-123456")
    t, c = make("secret")
    assert until(lambda: t.log.total >= 1)
    assert "s3cr3t-value-123456" not in " ".join(t.diagnostics()["stderr_tail"])


# ---- non-blocking shutdown ---------------------------------------------------------------------------
def test_shutdown_is_non_blocking_and_clean_worker_is_not_force_killed(make):
    t, c = make()
    assert until(lambda: t.ready_seen)
    t0 = time.monotonic()
    c.begin_shutdown(cancel_grace=1, stop_grace=5, kill_wait=2)
    assert time.monotonic() - t0 < 0.5  # returns immediately
    assert until(lambda: c.shutdown_step()["done"])
    sd = c.shutdown_state()
    assert sd["worker_exited_cleanly"] is True and sd["forced"] is False and not t.alive()
    assert t.exit_code() == 0


def test_shutdown_forces_termination_only_after_grace_and_leaves_no_orphan(make):
    t, c = make("ignore_shutdown")
    assert until(lambda: t.ready_seen)
    c.begin_shutdown(cancel_grace=0.1, stop_grace=0.5, kill_wait=3)
    t0 = time.monotonic()
    seen_stopping = False
    while not c.shutdown_step()["done"]:
        seen_stopping |= c.shutdown_state()["phase"] == "stopping"
        assert time.monotonic() - t0 < 10
        time.sleep(0.02)
    sd = c.shutdown_state()
    assert seen_stopping and sd["forced"] is True and sd["worker_exited_cleanly"] is False and sd["error"] == ""
    assert time.monotonic() - t0 >= 0.4  # grace honoured before the kill
    assert t._proc.wait(timeout=5) is not None and not t.alive()


def test_shutdown_cancels_active_jobs_first(make):
    t, c = make()
    assert until(lambda: t.ready_seen)
    c.refresh_backends()
    jid, _ = c.generate("a", 64, 64, None, "p")
    c.begin_shutdown(cancel_grace=0.3, stop_grace=3, kill_wait=2)
    assert c.jobs[jid].cancel_requested
    assert until(lambda: c.shutdown_step()["done"])
    assert c.jobs[jid].state == "cancelled" and c.shutdown_state()["cancel_sent"] == [jid]


# ---- eligibility -------------------------------------------------------------------------------------
def ai(**over):
    ok = {"ok": True, "detail": ""}
    b = {"name": "f", "kind": "ai", "available": True, "validated": True, "operations": ["image.generate"],
         "checks": {"installed": ok, "dependencies": ok, "weights": ok, "hardware": ok},
         "requirements": {"min_vram_gib": 12.0, "min_ram_gib": 24.0}}
    checks = over.pop("checks", {})
    b["checks"] = {**b["checks"], **{k: {"ok": v, "detail": k + " detail"} for k, v in checks.items()}}
    b.update(over)
    return b


GOOD = {"gpus": [{"name": "g", "vram_total_gib": 24}], "system_ram_gib": 64}


@pytest.mark.parametrize("b,res,status", [
    (ai(available=False, checks={"installed": False}), GOOD, "not_installed"),
    (ai(available=False, checks={"dependencies": False}), GOOD, "dependencies_missing"),
    (ai(available=False, checks={"weights": False}), GOOD, "weights_missing"),
    (ai(available=False, checks={"hardware": False}), GOOD, "hardware_unavailable"),
    (ai(), {"gpus": [{"vram_total_gib": 8}], "system_ram_gib": 64}, "insufficient_resources"),
    (ai(), {"gpus": [{"vram_total_gib": 24}], "system_ram_gib": 16}, "insufficient_resources"),
    (ai(validated=False), GOOD, "not_validated"),
    (ai(), GOOD, "ready"),
    (ai(), None, "ready"),                                  # unmeasured is never "insufficient"
    (ai(), {"gpus": None, "system_ram_gib": None}, "ready"),
])
def test_eligibility_statuses(b, res, status):
    assert eligibility.evaluate(b, res)["status"] == status


def test_flux_not_selectable_when_everything_present_but_unvalidated():
    row = AppController._row(ai(validated=False), GOOD)
    assert row.status == "not_validated" and row.selectable is False
    assert AppController._row(ai(), GOOD).selectable is True
    assert AppController._row(ai(available=False, checks={"weights": False}), GOOD).selectable is False


def test_resources_arriving_later_change_eligibility():
    from collections import deque
    from tellpaint_worker.app_controller import Transport

    class T(Transport):
        def __init__(self): self.ev = deque()
        def send(self, m): pass
        def next_event(self, timeout): return self.ev.popleft() if self.ev else None
        def alive(self): return True
        def close(self, timeout): return True

    t = T()
    c = AppController(t, "ws", event_timeout=0)
    t.ev.append({"event": "capabilities", "backends": [ai()]})
    c.pump()
    assert c.backends[0].status == "ready"
    t.ev.append({"event": "diagnostics", "resources": {"gpus": [{"vram_total_gib": 6}], "system_ram_gib": 64}})
    c.pump()
    assert c.backends[0].status == "insufficient_resources" and not c.backends[0].selectable


def test_flux_checks_report_stages_without_loading_and_registry_exposes_them(monkeypatch):
    from tellpaint_worker.backends import flux2_klein as fk
    from tellpaint_worker.registry import Registry

    monkeypatch.setattr(fk.importlib.util, "find_spec", lambda n: None if n in ("torch", "diffusers") else object())
    monkeypatch.setattr(fk, "_local_model_dir", lambda: None)
    chk = fk.Flux2KleinBackend().checks()
    assert chk["installed"]["ok"] is False and chk["dependencies"]["ok"] is False
    assert chk["weights"]["ok"] is False and chk["hardware"]["ok"] is None
    assert chk["validation"]["ok"] is False and chk["initialization"]["ok"] is False
    entry = next(b for b in Registry().describe() if b["name"] == "flux2-klein-4b")
    assert entry["checks"] and entry["requirements"]["min_vram_gib"] == 12.0


def test_worker_level_gate_still_rejects_unvalidated_flux_by_name():
    from tellpaint_worker.errors import BackendUnavailable
    from tellpaint_worker.registry import Registry

    with pytest.raises(BackendUnavailable):
        Registry().select("image.generate", backend="flux2-klein-4b")
