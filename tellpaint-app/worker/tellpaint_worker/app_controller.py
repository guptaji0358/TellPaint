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

ACTIVE_STATES = ("queued", "initializing", "loading_model", "ready", "generating")
TERMINAL_STATES = ("completed", "failed", "cancelled")
PHASE_TO_STATE = {"initializing": "initializing", "loading_model": "loading_model", "ready": "ready",
                  "generating": "generating"}
SEED_MAX = 2**32 - 1
# Backends that the generation form may offer. Anything else is shown with its blocking reason.
TEST_PLACEHOLDER_KIND = "test"


class Transport:
    """Minimal duplex channel to a worker. Real: ``SubprocessTransport``. Tests: a fake."""

    def send(self, msg: dict) -> None: raise NotImplementedError
    def next_event(self, timeout: float) -> dict | None: raise NotImplementedError
    def alive(self) -> bool: raise NotImplementedError
    def close(self, timeout: float) -> bool: raise NotImplementedError  # True if exited in time


class SubprocessTransport(Transport):
    def __init__(self, python: str, worker_dir: str):
        flags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
        self._proc = subprocess.Popen([python, "-m", "tellpaint_worker"], cwd=worker_dir, stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1,
                                      creationflags=flags)
        self._q: "queue.Queue[dict | None]" = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self._proc.stdout:
            try:
                self._q.put(json.loads(line))
            except json.JSONDecodeError:
                continue
        self._q.put(None)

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

    def close(self, timeout):
        try:
            self.send({"cmd": "shutdown"})
        except (OSError, ValueError):
            pass
        try:
            self._proc.wait(timeout=timeout)
            return True
        except subprocess.TimeoutExpired:
            self._proc.kill()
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


def validate_generation(prompt, width, height, seed, backend_limits=None) -> list[str]:
    """Return human-readable problems; empty list means the request may be submitted."""
    errs = []
    if not isinstance(prompt, str) or not prompt.strip():
        errs.append("Prompt is required.")
    lo, hi, mult = backend_limits or (DIM_MIN, DIM_MAX, DIM_MULTIPLE)
    for name, v in (("Width", width), ("Height", height)):
        if isinstance(v, bool) or not isinstance(v, int):
            errs.append(f"{name} must be a whole number.")
        elif not (lo <= v <= hi) or v % mult:
            errs.append(f"{name} must be a multiple of {mult} between {lo} and {hi}.")
    if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int) or not (0 <= seed <= SEED_MAX)):
        errs.append(f"Seed must be empty or a whole number from 0 to {SEED_MAX}.")
    return errs


class AppController:
    def __init__(self, transport: Transport, workspace: str, event_timeout: float = 0.05):
        self.t = transport
        self.workspace = workspace
        self.event_timeout = event_timeout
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
                self.notices.append("Worker exited unexpectedly.")
                return
            if ev.get("event") == kind:
                if kind == "capabilities":
                    self.backends = [self._row(b) for b in ev.get("backends", [])]
                    self.backends_reported = True
                else:
                    self.resources = ev.get("resources")
                return
            self._apply(ev)
        self.notices.append(f"Timed out waiting for {kind} from worker.")

    @staticmethod
    def _row(b: dict) -> BackendRow:
        checks = b.get("checks") or {}
        def ok(k):
            return checks[k]["ok"] if k in checks else None
        if b.get("available"):
            block = ""
        elif b.get("kind") == "dev":
            block = "Licence-uncleared dev model: never offered in the UI."
        elif b.get("kind") == "remote":
            block = "Remote GPU needs explicit per-run authorization: not offered here."
        elif b.get("kind") == "test":
            block = ""
        else:
            block = b.get("reason") or "Not available on this machine."
        selectable = False
        if b.get("kind") == "ai":
            selectable = bool(b.get("available")) and bool(b.get("validated"))
            if not b.get("validated"):
                block = "Not validated on real hardware: cannot be selected."
        elif b.get("kind") == "classical":
            selectable = bool(b.get("available"))
        elif b.get("kind") == "test":
            selectable = True  # offered only as a labelled placeholder; see ``generate``
        if not b.get("available") and b.get("kind") in ("ai", "classical"):
            selectable = False
            block = block or b.get("reason", "")
        return BackendRow(name=b["name"], kind=b["kind"], license=b.get("license", ""),
                          operations=list(b.get("operations", [])), installed=ok("dependencies"),
                          weights=ok("weights"), hardware=ok("hardware"), initialized=b.get("loaded"),
                          available=bool(b.get("available")), validated=bool(b.get("validated")),
                          selectable=selectable, block_reason=block if not selectable else "",
                          reason=b.get("reason", ""), checks=checks or None)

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
            # Only the documented image.edit fields are forwarded; mask is never part of an AI edit.
            rq = {k: rq[k] for k in ("prompt", "seed", "width", "height", "references") if k in rq}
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
            self.backends = [self._row(b) for b in ev.get("backends", [])]
            self.backends_reported = True
        elif kind == "diagnostics":
            self.resources = ev.get("resources")
        elif kind == "_eof":
            self._fail_active("worker_exited", "The worker process exited while this job was active.")

    def _check_worker_died(self):
        if not self.t.alive():
            self._fail_active("worker_exited", "The worker process exited while this job was active.")

    def _fail_active(self, code: str, msg: str):
        for j in self.jobs.values():
            if j.state in ACTIVE_STATES:
                if j.cancel_requested:
                    j.state = "cancelled"
                else:
                    j.state, j.error = "failed", {"code": code, "message": msg, "hint": "Start a new session to retry."}

    def active_job_ids(self) -> list[str]:
        return [i for i in self.order if self.jobs[i].state in ACTIVE_STATES]

    # ---- closing ------------------------------------------------------------------------------
    def close(self, grace: float = 10.0) -> dict:
        """Application close: cancel active jobs, ask the worker to stop, then terminate if it does not exit."""
        ids = self.active_job_ids()
        for i in ids:
            self.cancel(i)
        deadline = time.monotonic() + grace
        while self.t.alive() and self.active_job_ids() and time.monotonic() < deadline:
            self.pump()
            time.sleep(0.05)
        self.pump()
        exited = self.t.close(timeout=max(0.1, deadline - time.monotonic()))
        self._fail_active("worker_exited", "Application closed while this job was active.")
        return {"cancel_sent": ids, "worker_exited_cleanly": exited}
