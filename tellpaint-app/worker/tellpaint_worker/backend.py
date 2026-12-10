"""Backend interface. Model-specific code lives only in tellpaint_worker/backends/."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol

import numpy as np

ProgressFn = Callable[[int, int], None]


@dataclass
class OpContext:
    params: dict
    progress: ProgressFn
    check_cancel: Callable[[], None]  # raises Cancelled
    workspace: str = ""  # job workspace (used by remote backends for job records); empty if unknown
    # Optional lifecycle phase reporter: phase names are "initializing", "loading_model", "ready", "generating".
    # Backends call it only at real transitions; None when the caller does not track phases.
    phase: Callable[[str], None] | None = None

    def report_phase(self, name: str) -> None:
        if self.phase is not None:
            self.phase(name)


@dataclass
class OpResult:
    images: list[np.ndarray]
    meta: dict = field(default_factory=dict)


class Backend(Protocol):
    name: str
    kind: str          # "ai" | "classical" | "test"
    license: str       # of code+weights actually used
    operations: tuple[str, ...]

    def available(self) -> tuple[bool, str]:
        """(ok, reason-if-not). Must be cheap and must NOT download anything."""

    def run(self, op: str, ctx: OpContext, inputs: dict) -> OpResult: ...
