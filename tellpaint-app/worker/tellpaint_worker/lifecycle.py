"""Model lifecycle primitives shared by AI backends.

State machine (per backend instance):

    UNINITIALIZED --initialize()--> LOADING --ok--> READY
                                       |                |
                                       +--fail--> ERROR |
                                  ERROR --initialize() (retry)--> LOADING
    READY --unload() (only when no lease is held)--> UNINITIALIZED

Guarantees:
  * ``initialize`` is serialized: concurrent callers wait for one load and then observe READY.
  * ``lease()`` marks the pipeline as in use; ``unload`` refuses while any lease is held.
  * Generation is serialized by the backend (one pipeline call at a time).
  * Every transition emits a structured event to the optional ``on_event`` sink.
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from enum import Enum
from typing import Callable

EventSink = Callable[[dict], None]


class State(str, Enum):
    UNINITIALIZED = "uninitialized"
    LOADING = "loading"
    READY = "ready"
    ERROR = "error"


class LifecycleError(RuntimeError):
    pass


class ModelLifecycle:
    """Owns the cached model object, its state, and leases that protect it from unloading."""

    def __init__(self, name: str, on_event: EventSink | None = None):
        self.name = name
        self.state = State.UNINITIALIZED
        self.reason = ""
        self.obj = None
        self._cond = threading.Condition()   # guards state/obj/leases
        self._leases = 0
        self._on_event = on_event

    # -- events -----------------------------------------------------------------------------------
    def _emit(self, kind: str, **extra) -> None:
        if self._on_event is None:
            return
        try:
            self._on_event({"event": "lifecycle", "backend": self.name, "transition": kind,
                            "state": self.state.value, "reason": self.reason, "ts": time.time(), **extra})
        except Exception:  # an observer must never break the job
            pass

    def _set(self, state: State, reason: str = "") -> None:
        self.state, self.reason = state, reason

    # -- initialization ---------------------------------------------------------------------------
    def initialize(self, loader: Callable[[], object], cancelled: Callable[[], bool] = lambda: False):
        """Return the cached object, loading it at most once. A failed load is retried on the next call."""
        with self._cond:
            while self.state is State.LOADING:           # another thread is loading: wait for its outcome
                self._cond.wait()
            if self.state is State.READY:
                return self.obj
            self._set(State.LOADING)
            self._emit("load_started")
        try:
            obj = loader()
        except BaseException as e:
            with self._cond:
                self.obj = None
                self._set(State.ERROR, str(e))
                self._emit("load_failed", error=type(e).__name__)
                self._cond.notify_all()
            raise
        with self._cond:
            self.obj = obj
            self._set(State.READY)
            self._emit("load_ready")
            self._cond.notify_all()
        return obj

    # -- leases -----------------------------------------------------------------------------------
    @contextmanager
    def lease(self):
        with self._cond:
            if self.state is not State.READY:
                raise LifecycleError(f"model not ready (state={self.state.value})")
            self._leases += 1
        try:
            yield self.obj
        finally:
            with self._cond:
                self._leases -= 1
                self._cond.notify_all()

    @property
    def leases(self) -> int:
        return self._leases

    # -- unloading --------------------------------------------------------------------------------
    def unload(self, release: Callable[[object], None] | None = None) -> bool:
        """Drop the cached object. Returns False (no-op) while a request holds a lease."""
        with self._cond:
            if self._leases:
                self._emit("unload_refused", leases=self._leases)
                return False
            if self.state is State.LOADING:
                return False
            obj, self.obj = self.obj, None
            self._set(State.UNINITIALIZED)
            self._emit("unloaded")
        if release is not None and obj is not None:
            release(obj)
        return True
