"""UI-facing controller for backend status, diagnostics, generation requests and job lifecycle.

Framework-neutral: no Qt/QML/Tk imports. It talks to the worker over the existing JSON-lines protocol through a
``Transport``; the UI binds to the plain dataclasses below. Nothing here loads model weights or runs a model.
"""
from __future__ import annotations

import itertools
import json
import os
import queue
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field

from .backends.flux2_klein import DIM_MAX, DIM_MIN, DIM_MULTIPLE
from .diagnostics import BoundedLog
from .eligibility import evaluate

ACTIVE_STATES = ("queued", "initializing", "loading_model", "ready", "generating")
TERMINAL_STATES = ("completed", "failed", "cancelled")
PHASE_TO_STATE = {"initializing": "initializing", "loading_model": "loading_model", "ready": "ready",
                  "generating": "generating"}
SEED_MAX = 2**32 - 1
# Backends that the generation form may offer. Anything else is shown with its blocking reason.
TEST_PLACEHOLDER_KIND = "test"


class Transport:
    """Minimal duplex channel to a worker. Real: ``SubprocessTransport``. Tests: a fake.

    The last four methods have conservative defaults so a simple fake only needs ``send/next_event/alive/close``.
    """

    def send(self, msg: dict) -> None: raise NotImplementedError
    def next_event(self, timeout: float) -> dict | None: raise NotImplementedError
    def alive(self) -> bool: raise NotImplementedError
    def close(self, timeout: float) -> bool: raise NotImplementedError  # True if exited in time

    def request_stop(self) -> None:
        """Ask the worker to exit. Must not block."""
        try:
            self.send({"cmd": "shutdown"})
        except (OSError, ValueError):
            pass

    def force_stop(self) -> None:
        """Terminate the worker now. Must not wait for a long time."""
        self.close(0.0)

    def exit_code(self) -> int | None:
        return None

    def diagnostics(self) -> dict:
        """``{"pid", "exit_code", "stderr_tail": [..], "stderr_dropped": int}`` (redacted, bounded)."""
        return {}


class SubprocessTransport(Transport):
    """Runs ``python -m tellpaint_worker``.

    The worker is found through the interpreter's normal import path (an installed or editable ``tellpaint-worker``).
    ``worker_dir`` is an optional extra import root for a source checkout; it is added to ``PYTHONPATH`` for the child
    and is NOT used as its working directory, so nothing depends on where the GUI was launched from.

    stderr is drained by a daemon thread into a bounded, redacted log (see ``diagnostics.BoundedLog``): the UI thread
    never blocks on it and memory cannot grow without limit. The child's environment is never read or logged here.
    """

    def __init__(self, python: str, worker_dir: str | None = None, env: dict | None = None,
                 log: BoundedLog | None = None):
        flags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
        child_env = dict(os.environ if env is None else env)
        if worker_dir:
            child_env["PYTHONPATH"] = os.pathsep.join([worker_dir] + ([child_env["PYTHONPATH"]] if child_env.get("PYTHONPATH") else []))
        child_env.setdefault("PYTHONUNBUFFERED", "1")
        self.log = log or BoundedLog()
        self._proc = subprocess.Popen([python, "-P", "-m", "tellpaint_worker"], stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1,
                                      encoding="utf-8", errors="replace", creationflags=flags, env=child_env)
        self._q: "queue.Queue[dict | None]" = queue.Queue()
        self.ready_seen = False
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

    def _read(self):
        try:
            for line in self._proc.stdout:
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(ev, dict):
                    if ev.get("event") == "ready":
                        self.ready_seen = True
                    self._q.put(ev)
        except (OSError, ValueError):
            pass
        self._q.put(None)

    def _read_stderr(self):
        try:
            for line in self._proc.stderr:
                self.log.add(line)
        except (OSError, ValueError):
            pass

    def send(self, msg):
        self._proc.stdin.write(json.dumps(msg) + "\n")
        self._proc.stdin.flush()

    def next_event(self, timeout):
        try:
            ev = self._q.get(timeout=timeout)
        except queue.Empty:
            return None
        return ev if ev is not None else {"event": "_eof"}

    def alive(self):
        return self._proc.poll() is None

    def exit_code(self):
        return self._proc.poll()

    def diagnostics(self):
        # Give the stderr reader a moment to drain a dead process's last lines so the tail is complete.
        return {"pid": self._proc.pid, "exit_code": self._proc.poll(), "ready_seen": self.ready_seen,
                "stderr_tail": self.log.tail(20), "stderr_dropped": self.log.dropped}

    def force_stop(self):
        if self._proc.poll() is None:
            try:
                self._proc.kill()
            except OSError:
                pass

    def close(self, timeout):
        self.request_stop()
        try:
            self._proc.wait(timeout=timeout)
            return True
        except subprocess.TimeoutExpired:
            self.force_stop()
            try:
                self._proc.wait(timeout=5)  # reap: never leave a zombie or orphan behind
            except subprocess.TimeoutExpired:
                pass
            return False


@dataclass
class BackendRow:
    name: str
    kind: str
    license: str
    operations: list
    installed: bool | None      # dependencies check; None = not reported by backend
    weights: bool | None        # local weights present; None = not reported
    hardware: bool | None       # hardware compatibility; None = not checked / not reported
    initialized: bool | None
    available: bool
    validated: bool
    selectable: bool
    block_reason: str           # why it cannot be selected ("" when selectable)
    reason: str                 # backend's own unavailable reason
    checks: dict | None = None
    status: str = ""            # eligibility status, see eligibility.STATUSES ("restricted": dev/remote, never offered)
    status_reason: str = ""     # human-readable explanation for ``status``


@dataclass
class Job:
    id: str
    prompt: str
    backend: str
    op: str = "image.generate"
    state: str = "queued"
    step: int | None = None
    total: int | None = None
    cancel_requested: bool = False
    artifacts: list = field(default_factory=list)
    meta: dict = field(default_factory=dict)
    error: dict | None = None


def validate_dimensions_and_seed(width, height, seed, backend_limits=None, dims_optional=False) -> list[str]:
    """Shared width/height/seed rules for every controller-side submission. Empty list means valid.

    ``dims_optional`` skips a ``None`` width/height (image.edit defaults them to the source size).
    """
    errs = []
    lo, hi, mult = backend_limits or (DIM_MIN, DIM_MAX, DIM_MULTIPLE)
    for name, v in (("Width", width), ("Height", height)):
        if v is None and dims_optional:
            continue
        if isinstance(v, bool) or not isinstance(v, int):
            errs.append(f"{name} must be a whole number.")
        elif not (lo <= v <= hi) or v % mult:
            errs.append(f"{name} must be a multiple of {mult} between {lo} and {hi}.")
    if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int) or not (0 <= seed <= SEED_MAX)):
        errs.append(f"Seed must be empty or a whole number from 0 to {SEED_MAX}.")
    return errs


def validate_generation(prompt, width, height, seed, backend_limits=None) -> list[str]:
    """Return human-readable problems; empty list means the request may be submitted."""
    errs = []
    if not isinstance(prompt, str) or not prompt.strip():
        errs.append("Prompt is required.")
    return errs + validate_dimensions_and_seed(width, height, seed, backend_limits)


class AppController:
    def __init__(self, transport: Transport, workspace: str, event_timeout: float = 0.05,
                 startup_timeout: float = 30.0):
        self.t = transport
        self.workspace = workspace
        self.event_timeout = event_timeout
        self.startup_timeout = startup_timeout
        self._started_at = time.monotonic()
        self.worker_ready = False       # True once the worker has sent any event
        self._exit_reported = False
        self._shutdown: dict | None = None
        self._raw_backends: list[dict] = []
        self.backends: list[BackendRow] = []
        self.backends_reported = False
        self.resources: dict | None = None
        self.jobs: dict[str, Job] = {}
        self.order: list[str] = []
        self.notices: list[str] = []
        self._ids = itertools.count(1)

    # ---- diagnostics (no weights) -------------------------------------------------------------
    def refresh_backends(self, timeout: float = 30.0) -> list[BackendRow]:
        self.t.send({"cmd": "capabilities"})
        self._wait_for("capabilities", timeout)
        return self.backends

    def refresh_resources(self, timeout: float = 30.0) -> dict | None:
        self.t.send({"cmd": "diagnostics"})
        self._wait_for("diagnostics", timeout)
        return self.resources

    def _wait_for(self, kind: str, timeout: float):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            ev = self.t.next_event(self.event_timeout)
            if ev is None:
                continue
            if ev.get("event") == "_eof":
                self._report_worker_exit()
                return
            if ev.get("event") == kind:
                self._apply(ev)
                return
            self._apply(ev)
        self.notices.append(f"Timed out waiting for {kind} from worker.")

    def _rebuild_rows(self) -> None:
        self.backends = [self._row(b, self.resources) for b in self._raw_backends]

    @staticmethod
    def _row(b: dict, resources: dict | None = None) -> BackendRow:
        checks = b.get("checks") or {}
        def ok(k):
            c = checks.get(k)
            return c.get("ok") if isinstance(c, dict) else None
        elig = evaluate(b, resources)
        kind = b.get("kind")
        # AI backends are selectable ONLY at status "ready" (installed, weights, hardware, resources AND validated).
        # Dependencies and weights being present is never enough. The worker re-checks this independently.
        if kind == "ai":
            selectable = elig["status"] == "ready" and bool(b.get("available")) and bool(b.get("validated"))
        elif kind == "classical":
            selectable = bool(b.get("available"))
        elif kind == "test":
            selectable = True  # offered only as a labelled placeholder; see ``generate``
        else:
            selectable = False
        block = "" if selectable else (elig["reason"] or b.get("reason") or "Not available on this machine.")
        if kind == "ai" and not selectable and not b.get("validated") and elig["status"] != "not_validated":
            block += " Also not validated on real hardware: cannot be selected even once installed."
        return BackendRow(name=b["name"], kind=b["kind"], license=b.get("license", ""),
                          operations=list(b.get("operations", [])), installed=ok("dependencies"),
                          weights=ok("weights"), hardware=ok("hardware"), initialized=b.get("loaded"),
                          available=bool(b.get("available")), validated=bool(b.get("validated")),
                          selectable=selectable, block_reason=block,
                          reason=b.get("reason", ""), checks=checks or None,
                          status=elig["status"], status_reason=elig["reason"])

    def selectable_generate_backends(self) -> list[BackendRow]:
        return [r for r in self.backends if "image.generate" in r.operations and r.selectable]

    # ---- generation ---------------------------------------------------------------------------
    def generate(self, prompt: str, width: int, height: int, seed: int | None, backend: str) -> tuple[str | None, list[str]]:
        row = next((r for r in self.backends if r.name == backend), None)
        if row is None or not row.selectable or "image.generate" not in row.operations:
            return None, [f"Backend '{backend}' cannot be selected: {row.block_reason if row else 'unknown backend'}."]
        limits = (64, 2048, 8) if row.kind == TEST_PLACEHOLDER_KIND else None
        errs = validate_generation(prompt, width, height, seed, limits)
        if errs:
            return None, errs
        if not self.t.alive():
            return None, ["Worker is not running; reopen the app to start it."]
        job_id = f"job{next(self._ids)}"
        params = {"prompt": prompt, "width": width, "height": height, "backend": backend, "out_dir": "outputs"}
        if seed is not None:
            params["seed"] = seed
        if row.kind == TEST_PLACEHOLDER_KIND:
            params["allow_test"] = True
        self.jobs[job_id] = Job(id=job_id, prompt=prompt, backend=backend)
        self.order.append(job_id)
        self.t.send({"cmd": "run", "id": job_id, "op": "image.generate", "workspace": self.workspace, "params": params})
        return job_id, []

    # ---- image editing (deterministic classical operations on an existing image) ---------------
    EDIT_OPS = ("image.inpaint", "image.outpaint", "image.upscale", "image.denoise", "image.adjust", "image.edit")
    AI_EDIT_OPS = ("image.edit",)  # generative edits: prompt-driven, never mask-conditioned, need an AI backend
    AI_EDIT_BACKEND = "flux2-klein-4b"
    MAX_EDIT_REFERENCES = 3

    def edit(self, op: str, image: str, mask: str | None, params: dict | None = None,
             backend: str | None = None) -> tuple[str | None, list[str]]:
        """Submit an edit. ``image``/``mask`` are paths inside the workspace (relative or absolute).

        Classical ops default to ``opencv-classical``; ``image.edit`` defaults to the FLUX.2 backend and is
        refused unless that backend is selectable (available AND validated). Validates op, backend, path
        sandboxing, file existence, prompt and reference images before sending. No mask is ever sent with
        ``image.edit``.
        """
        if backend is None:
            backend = self.AI_EDIT_BACKEND if op in self.AI_EDIT_OPS else "opencv-classical"
        from pathlib import Path

        from PIL import Image

        from .errors import ValidationError
        from .imageio import resolve_in_workspace

        if op not in self.EDIT_OPS:
            return None, [f"Operation '{op}' is not an editing operation."]
        row = next((r for r in self.backends if r.name == backend), None)
        if row is None or not row.selectable or op not in row.operations:
            return None, [f"Backend '{backend}' cannot run {op}: {row.block_reason if row else 'unknown backend'}."]
        ws = Path(self.workspace)
        errs: list[str] = []
        sizes = {}
        for label, p in (("image", image), ("mask", mask if op == "image.inpaint" else None)):
            if p is None:
                continue
            try:
                rp = resolve_in_workspace(ws, p)
            except ValidationError as e:
                errs.append(f"{label.capitalize()} path rejected: {e}")
                continue
            if not rp.is_file():
                errs.append(f"{label.capitalize()} file not found: {p}")
                continue
            try:
                with Image.open(rp) as im:
                    sizes[label] = im.size
            except Exception as e:
                errs.append(f"{label.capitalize()} is not a readable image: {e}")
        if "image" in sizes and "mask" in sizes and sizes["image"] != sizes["mask"]:
            errs.append(f"Mask size {sizes['mask'][0]}x{sizes['mask'][1]} does not match image size "
                        f"{sizes['image'][0]}x{sizes['image'][1]}.")
        if op == "image.inpaint" and not mask:
            errs.append("Inpainting needs a mask.")
        rq = dict(params or {})
        if op in self.AI_EDIT_OPS:
            prompt = rq.get("prompt")
            if not isinstance(prompt, str) or not prompt.strip():
                errs.append("AI edit needs a non-empty prompt.")
            refs = rq.get("references") or []
            if not isinstance(refs, list) or len(refs) > self.MAX_EDIT_REFERENCES or not all(
                    isinstance(r, str) and r for r in refs):
                errs.append(f"References must be a list of at most {self.MAX_EDIT_REFERENCES} image paths.")
            else:
                for r in refs:
                    try:
                        rp = resolve_in_workspace(ws, r)
                    except ValidationError as e:
                        errs.append(f"Reference path rejected: {e}")
                        continue
                    if not rp.is_file():
                        errs.append(f"Reference file not found: {r}")
            # Width/height/seed use the same rules as generation; an omitted (None) size defaults to the source size.
            errs.extend(validate_dimensions_and_seed(rq.get("width"), rq.get("height"), rq.get("seed"),
                                                     dims_optional=True))
            # Only the documented image.edit fields are forwarded; mask is never part of an AI edit.
            rq = {k: rq[k] for k in ("prompt", "seed", "width", "height", "references")
                  if k in rq and rq[k] is not None}
            rq["prompt"] = prompt if isinstance(prompt, str) else ""
        if errs:
            return None, errs
        if not self.t.alive():
            return None, ["Worker is not running; reopen the app to start it."]
        job_id = f"job{next(self._ids)}"
        rq.update({"image": image, "backend": backend, "out_dir": "outputs"})
        if op == "image.inpaint":
            rq["mask"] = mask
        self.jobs[job_id] = Job(id=job_id, prompt="", backend=backend, op=op, meta={"input": image, "mask": mask})
        self.order.append(job_id)
        self.t.send({"cmd": "run", "id": job_id, "op": op, "workspace": self.workspace, "params": rq})
        return job_id, []

    def cancel(self, job_id: str) -> bool:
        j = self.jobs.get(job_id)
        if j is None or j.state in TERMINAL_STATES or j.cancel_requested:
            return False
        j.cancel_requested = True
        self.t.send({"cmd": "cancel", "id": job_id})
        return True

    # ---- event pump ---------------------------------------------------------------------------
    def pump(self, max_events: int = 1000) -> None:
        """Drain worker events into job state. Call from the UI timer."""
        for _ in range(max_events):
            ev = self.t.next_event(0)
            if ev is None:
                break
            self._apply(ev)
        self._check_worker_died()

    def _apply(self, ev: dict) -> None:
        kind = ev.get("event")
        if kind != "_eof":
            self.worker_ready = True
        jid = ev.get("id")
        j = self.jobs.get(jid) if jid else None
        if kind == "phase" and j and j.state not in TERMINAL_STATES:
            j.state = PHASE_TO_STATE.get(ev.get("phase"), j.state)
        elif kind == "progress" and j and j.state not in TERMINAL_STATES:
            j.state = "generating"
            j.step, j.total = ev.get("step"), ev.get("total")
        elif kind == "result" and j:
            j.state, j.artifacts = "completed", ev.get("artifacts", [])
            j.meta = {**j.meta, **(ev.get("meta") or {})}
        elif kind == "error" and j:
            err = ev.get("error") or {}
            j.error = err
            j.state = "cancelled" if err.get("code") == "cancelled" else "failed"
        elif kind == "capabilities":
            self._raw_backends = list(ev.get("backends", []))
            self._rebuild_rows()
            self.backends_reported = True
        elif kind == "diagnostics":
            self.resources = ev.get("resources")
            self._rebuild_rows()  # measured resources can change eligibility
        elif kind == "_eof":
            self._report_worker_exit()

    def _check_worker_died(self):
        if not self.t.alive():
            self._report_worker_exit()

    # ---- worker status and failure diagnostics --------------------------------------------------
    def worker_status(self) -> dict:
        """``{"state", "message", "exit_code", "stderr_tail", ...}``. state: starting | running | unresponsive |
        exited | failed_to_start | stopping | stopped. Messages carry the exit code and the last stderr lines."""
        d = self.t.diagnostics() or {}
        code = d.get("exit_code") if d.get("exit_code") is not None else self.t.exit_code()
        tail = list(d.get("stderr_tail") or [])
        out = {"exit_code": code, "stderr_tail": tail, "stderr_dropped": d.get("stderr_dropped", 0), "pid": d.get("pid")}
        if self._shutdown is not None:
            out.update(state="stopped" if self._shutdown["done"] else "stopping", message="")
        elif self.t.alive():
            late = not self.worker_ready and time.monotonic() - self._started_at > self.startup_timeout
            if self.worker_ready:
                out.update(state="running", message="")
            elif late:
                out.update(state="unresponsive", message=self._describe_failure(
                    f"The worker has not responded within {self.startup_timeout:g} s of starting.", None, tail))
            else:
                out.update(state="starting", message="")
        else:
            started = self.worker_ready or d.get("ready_seen")
            what = ("The worker process exited unexpectedly." if started
                    else "The worker failed to start.")
            out.update(state="exited" if started else "failed_to_start",
                       message=self._describe_failure(what, code, tail))
        return out

    @staticmethod
    def _describe_failure(what: str, code, tail: list) -> str:
        parts = [what]
        if code is not None:
            parts.append(f"Exit code {code}.")
        if tail:
            parts.append("Last worker output: " + " | ".join(tail[-3:]))
        else:
            parts.append("The worker wrote nothing to stderr.")
        return " ".join(parts)

    def _report_worker_exit(self) -> None:
        """Record the death once (notice + failed active jobs), with exit code and stderr context."""
        st = self.worker_status()
        msg = st["message"] or "The worker process exited."
        if not self._exit_reported and self._shutdown is None:
            self._exit_reported = True
            self.notices.append(msg)
        if self._shutdown is None:
            self._fail_active("worker_exited", msg)
        else:
            self._fail_active("worker_exited", "Application closed while this job was active.")

    def _fail_active(self, code: str, msg: str):
        for j in self.jobs.values():
            if j.state in ACTIVE_STATES:
                if j.cancel_requested:
                    j.state = "cancelled"
                else:
                    j.state = "failed"
                    j.error = {"code": code, "message": msg, "hint": "Start a new session to retry.",
                               "exit_code": self.t.exit_code(), "stderr_tail": (self.t.diagnostics() or {}).get("stderr_tail", [])}

    def active_job_ids(self) -> list[str]:
        return [i for i in self.order if self.jobs[i].state in ACTIVE_STATES]

    # ---- closing ------------------------------------------------------------------------------
    # Non-blocking shutdown: ``begin_shutdown`` then call ``shutdown_step`` from a UI timer until ``done``.
    # Phases: cancelling (active jobs get ``cancel_grace``) -> stopping (worker asked to exit, ``stop_grace``) ->
    # terminating (forced kill, only if the worker has not exited; ``kill_wait`` to confirm) -> done.
    def begin_shutdown(self, cancel_grace: float = 3.0, stop_grace: float = 2.0, kill_wait: float = 2.0) -> dict:
        if self._shutdown is not None:
            return self._shutdown
        now = time.monotonic()
        ids = self.active_job_ids() if self.t.alive() else []
        for i in ids:
            self.cancel(i)
        self._shutdown = {"done": False, "phase": "cancelling", "cancel_sent": ids, "forced": False,
                          "worker_exited_cleanly": None, "exit_code": None, "error": "",
                          "_cancel_deadline": now + cancel_grace, "_stop_grace": stop_grace, "_kill_wait": kill_wait,
                          "_deadline": now + cancel_grace}
        return self.shutdown_step()

    def shutdown_step(self) -> dict:
        """Advance shutdown without sleeping or blocking. Returns the public state (keys not starting with ``_``)."""
        sd = self._shutdown
        if sd is None:
            raise RuntimeError("begin_shutdown() has not been called")
        if not sd["done"]:
            self.pump()
            now = time.monotonic()
            if sd["phase"] == "cancelling":
                if not self.t.alive() or not self.active_job_ids() or now >= sd["_cancel_deadline"]:
                    if self.t.alive():
                        self.t.request_stop()
                    sd.update(phase="stopping", _deadline=now + sd["_stop_grace"])
            if sd["phase"] == "stopping":
                if not self.t.alive():
                    self._finish_shutdown(clean=not sd["forced"])
                elif now >= sd["_deadline"]:
                    self.t.force_stop()  # only reached when the worker ignored the stop request
                    sd.update(phase="terminating", forced=True, _deadline=now + sd["_kill_wait"])
            elif sd["phase"] == "terminating":
                if not self.t.alive():
                    self._finish_shutdown(clean=False)
                elif now >= sd["_deadline"]:
                    pid = (self.t.diagnostics() or {}).get("pid")
                    self._finish_shutdown(clean=False, error=f"The worker process{f' (pid {pid})' if pid else ''} "
                                                              "did not exit after termination was requested.")
        return {k: v for k, v in sd.items() if not k.startswith("_")}

    def _finish_shutdown(self, clean: bool, error: str = "") -> None:
        sd = self._shutdown
        self._fail_active("worker_exited", "Application closed while this job was active.")
        sd.update(done=True, phase="done", worker_exited_cleanly=clean and not error, exit_code=self.t.exit_code(),
                  error=error)

    def shutdown_state(self) -> dict | None:
        sd = self._shutdown
        return None if sd is None else {k: v for k, v in sd.items() if not k.startswith("_")}

    def close(self, grace: float = 10.0) -> dict:
        """Blocking close for callers without an event loop (tests, scripts). The GUI uses ``begin_shutdown``."""
        self.begin_shutdown(cancel_grace=grace, stop_grace=min(grace, 5.0), kill_wait=2.0)
        while not self.shutdown_step()["done"]:
            time.sleep(0.02)
        sd = self.shutdown_state()
        return {"cancel_sent": sd["cancel_sent"], "worker_exited_cleanly": sd["worker_exited_cleanly"],
                "forced": sd["forced"], "exit_code": sd["exit_code"], "error": sd["error"]}
