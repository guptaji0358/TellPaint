"""Provider abstraction. The Engine, registry and backends depend only on this interface, never on a vendor."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

# Job states shared by all providers.
QUEUED, RUNNING, SUCCEEDED, FAILED, CANCELLED, UNKNOWN = "queued", "running", "succeeded", "failed", "cancelled", "unknown"
TERMINAL = {SUCCEEDED, FAILED, CANCELLED}


class TransientProviderError(Exception):
    """Network/API hiccup; the caller may retry. Message must already be redacted."""


class ProviderAuthError(Exception):
    """Missing/invalid credentials or phone/identity verification not done. Needs user action."""


class ProviderQuotaError(Exception):
    """Free quota exhausted or no GPU granted. Never retried automatically; never escalates to paid."""


class JobGone(Exception):
    """Provider no longer knows the job (expired/deleted). Never resubmitted automatically."""


@dataclass
class JobState:
    state: str
    message: str = ""
    step: int | None = None
    total: int | None = None


@dataclass
class ProviderCapabilities:
    inference: bool = True
    training: bool = False
    live_progress: bool = False       # fine-grained step progress while running
    interactive: bool = False         # accepts a long-lived two-way JSON-lines stream
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"inference": self.inference, "training": self.training, "live_progress": self.live_progress,
                "interactive": self.interactive, "notes": list(self.notes)}


class RemoteProvider(ABC):
    name = "abstract"
    capabilities = ProviderCapabilities()
    consumes_gpu_quota = True  # fail closed: a provider must say False to run without the user's authorization

    def binding(self) -> dict:
        """Provider settings that change what a run does or produces (non-secret). They are part of the job key, so an
        authorization or a cached result never carries over to a differently configured run."""
        return {}

    @abstractmethod
    def check(self) -> tuple[bool, str]:
        """Cheap readiness check (config + credentials present). Must not start jobs or spend quota."""

    @abstractmethod
    def submit(self, bundle_dir: Path, kind: str, key: str, grant=None) -> dict:
        """Upload the bundle and start it. ``key`` is a stable job fingerprint. Returns a JSON-serialisable handle.
        The bundle's job.json holds this submission's ``run_id``; if an already live run is re-attached instead of
        starting one, the handle must say ``"reattached": True`` because that run's identity is not this ``run_id``.
        A provider that consumes GPU quota MUST call ``ledger.require_grant(grant, key)`` before starting anything.
        An exception with ``not_started = True`` asserts that no run was started; anything else counts as unknown."""

    @abstractmethod
    def status(self, handle: dict) -> JobState: ...

    @abstractmethod
    def fetch(self, handle: dict, dest: Path) -> None:
        """Download everything the remote job produced into ``dest`` (created if needed)."""

    @abstractmethod
    def cancel(self, handle: dict) -> None:
        """Best effort. Providers that cannot cancel must say so via capabilities.notes."""
