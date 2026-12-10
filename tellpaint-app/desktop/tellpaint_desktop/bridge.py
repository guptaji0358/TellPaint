"""Qt bridge: exposes the framework-neutral ``AppController`` to QML as one JSON snapshot.

All controller access happens on the GUI thread. The worker stays the execution boundary; this module
only translates controller state into JSON and forwards user intents (refresh, generate, cancel).
"""
from __future__ import annotations

import dataclasses
import json
import os
import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

PUMP_INTERVAL_MS = 100
SHUTDOWN_TICK_MS = 40
# Bounded grace for a graceful close. Total worst case = cancel + stop + kill confirmation (~7 s), never unbounded.
CANCEL_GRACE_S, STOP_GRACE_S, KILL_WAIT_S = 3.0, 2.0, 2.0


def _seed_from_text(text: str):
    """Return (seed, error). Empty text means no seed (worker picks one)."""
    text = (text or "").strip()
    if not text:
        return None, ""
    try:
        return int(text), ""
    except ValueError:
        return None, "Seed must be empty or a whole number."


class Bridge(QObject):
    snapshotJsonChanged = Signal()
    shutdownDoneChanged = Signal()
    quitRequested = Signal()  # the app may exit now (worker is gone) or the user chose to quit anyway

    def __init__(self, controller=None, startup_error: str = "", parent=None):
        super().__init__(parent)
        self._controller = controller
        self._startup_error = startup_error
        self._last_json = ""
        self._shutdown_report = None
        self._local_notices: list[str] = []
        self._timer = QTimer(self)
        self._timer.setInterval(PUMP_INTERVAL_MS)
        self._timer.timeout.connect(self.pumpEvents)
        self._shutdown_timer = QTimer(self)
        self._shutdown_timer.setInterval(SHUTDOWN_TICK_MS)
        self._shutdown_timer.timeout.connect(self._shutdown_tick)
        self._snapshot_json = ""
        self._rebuild()  # a snapshot exists from construction on

    # ---- lifecycle ----------------------------------------------------------------------------
    def start(self) -> None:
        """Ask the worker for capabilities and diagnostics; replies arrive through ``pumpEvents``."""
        if self._controller is None:
            self._rebuild()
            return
        self.refreshBackends()
        self.refreshResources()
        self._timer.start()
        self._rebuild()

    def _send(self, msg: dict) -> None:
        try:
            self._controller.t.send(msg)
        except (OSError, ValueError) as e:
            self._local_notices.append(f"Could not reach the worker: {type(e).__name__}")

    # ---- snapshot -----------------------------------------------------------------------------
    def _job_view(self, j) -> dict:
        artifacts = []
        for a in j.artifacts or []:
            p = a.get("path") if isinstance(a, dict) else str(a)
            if p:
                artifacts.append(p)
        return {"id": j.id, "op": j.op, "prompt": j.prompt, "backend": j.backend, "state": j.state, "step": j.step,
                "total": j.total, "cancel_requested": j.cancel_requested, "artifacts": artifacts,
                "error": j.error}

    def _build(self) -> dict:
        c = self._controller
        snap = {"startupError": self._startup_error, "workerAlive": False, "backends": [],
                "generateBackends": [], "resources": None, "resourcesReported": False,
                "jobs": [], "notices": list(self._local_notices), "shutdown": self._shutdown_report,
                "workspace": "", "worker": None}
        if c is not None:
            snap["workerAlive"] = bool(c.t.alive()) and c.shutdown_state() is None
            snap["worker"] = c.worker_status()
            snap["shutdown"] = c.shutdown_state() or self._shutdown_report
            snap["backends"] = [dataclasses.asdict(r) for r in c.backends]
            snap["generateBackends"] = [r.name for r in c.selectable_generate_backends()]
            snap["resources"] = c.resources
            snap["resourcesReported"] = c.resources is not None
            snap["jobs"] = [self._job_view(c.jobs[i]) for i in c.order]
            snap["notices"] += list(c.notices)
            snap["workspace"] = c.workspace
        return snap

    def _rebuild(self) -> None:
        text = json.dumps(self._build(), default=str, sort_keys=True)
        if text != self._last_json:
            self._last_json = text
            self._snapshot_json = text
            self.snapshotJsonChanged.emit()

    @Property(str, notify=snapshotJsonChanged)
    def snapshotJson(self) -> str:
        return self._snapshot_json

    # ---- intents from QML ---------------------------------------------------------------------
    @Slot()
    def refreshBackends(self) -> None:
        if self._controller is not None:
            self._send({"cmd": "capabilities"})
        self._rebuild()

    @Slot()
    def refreshResources(self) -> None:
        if self._controller is not None:
            self._send({"cmd": "diagnostics"})
        self._rebuild()

    @Slot(str, int, int, str, str, result=str)
    def submitGeneration(self, prompt: str, width: int, height: int, seed_text: str, backend: str) -> str:
        """Returns JSON ``{"job_id": str|null, "errors": [str]}``."""
        if self._controller is None:
            return json.dumps({"job_id": None, "errors": [self._startup_error or "Worker is not running."]})
        seed, seed_err = _seed_from_text(seed_text)
        if seed_err:
            return json.dumps({"job_id": None, "errors": [seed_err]})
        try:
            job_id, errors = self._controller.generate(prompt, int(width), int(height), seed, backend)
        except (OSError, ValueError) as e:  # worker pipe closed between the liveness check and the write
            job_id, errors = None, [f"Could not reach the worker: {type(e).__name__}"]
        self._pump_and_rebuild()
        return json.dumps({"job_id": job_id, "errors": errors})

    @Slot(str, result=bool)
    def cancelJob(self, job_id: str) -> bool:
        if self._controller is None:
            return False
        try:
            ok = self._controller.cancel(job_id)
        except (OSError, ValueError) as e:
            self._local_notices.append(f"Could not reach the worker: {type(e).__name__}")
            ok = False
        self._pump_and_rebuild()
        return ok

    @Slot()
    def pumpEvents(self) -> None:
        self._pump_and_rebuild()

    def _pump_and_rebuild(self) -> None:
        # During shutdown the controller pumps events itself from ``shutdown_step``.
        if self._controller is not None and self._controller.shutdown_state() is None:
            self._controller.pump()
        self._rebuild()

    # ---- shutdown -----------------------------------------------------------------------------
    @Property(bool, notify=shutdownDoneChanged)
    def shutdownDone(self) -> bool:
        if self._controller is None:
            return True
        sd = self._controller.shutdown_state()
        return bool(sd and sd["done"])

    @Slot()
    def requestShutdown(self) -> None:
        """Start a non-blocking close: cancel jobs, ask the worker to stop, force-kill only after the grace period.

        Returns immediately; the UI stays responsive and shows progress through the snapshot's ``shutdown`` entry.
        ``quitRequested`` fires when the worker is gone. Safe to call repeatedly."""
        c = self._controller
        if c is None:
            self._finish()
            return
        if c.shutdown_state() is not None:
            return
        self._timer.stop()
        c.begin_shutdown(CANCEL_GRACE_S, STOP_GRACE_S, KILL_WAIT_S)
        self._rebuild()
        self._shutdown_tick()
        if not self.shutdownDone:
            self._shutdown_timer.start()

    @Slot()
    def _shutdown_tick(self) -> None:
        state = self._controller.shutdown_step()
        self._rebuild()
        if state["done"]:
            self._shutdown_timer.stop()
            self._shutdown_report = state
            self._finish(ok=not state["error"])

    def _finish(self, ok: bool = True) -> None:
        self.shutdownDoneChanged.emit()
        self._rebuild()
        if ok:
            self.quitRequested.emit()

    @Slot()
    def quitAnyway(self) -> None:
        """Offered only after a failed shutdown (worker could not be terminated)."""
        self.quitRequested.emit()

    @Slot()
    def shutdown(self) -> None:
        """Blocking safeguard for ``aboutToQuit`` (session end, forced exit). Already-finished shutdowns are a no-op.
        Uses short graces so a process that is quitting anyway is never held for long."""
        c = self._controller
        if c is None or (c.shutdown_state() or {}).get("done"):
            return
        self._timer.stop()
        self._shutdown_timer.stop()
        if c.shutdown_state() is None:
            c.begin_shutdown(1.0, 1.0, KILL_WAIT_S)
        while not c.shutdown_step()["done"]:
            time.sleep(0.02)
        self._shutdown_report = c.shutdown_state()
        self._rebuild()


def default_workspace() -> Path:
    root = os.environ.get("TELLPAINT_WORKSPACE")
    path = Path(root) if root else Path.cwd() / "tellpaint-workspace"
    path.mkdir(parents=True, exist_ok=True)
    return path
