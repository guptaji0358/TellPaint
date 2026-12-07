"""Structured errors shared by all operations (maps to Engine ErrorCode)."""
from __future__ import annotations


class AstroForgeError(Exception):
    code = "internal"

    def __init__(self, message: str, hint: str = ""):
        super().__init__(message)
        self.message = message
        self.hint = hint

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "hint": self.hint}


class ValidationError(AstroForgeError):
    code = "validation"


class BackendUnavailable(AstroForgeError):
    """Backend cannot run here (missing deps / weights / hardware)."""
    code = "backend_unavailable"


class Cancelled(AstroForgeError):
    code = "cancelled"


class RemoteUnavailable(BackendUnavailable):
    """Remote GPU not usable right now: not configured, no credentials, quota exhausted, no GPU granted."""


class RemoteSessionInterrupted(AstroForgeError):
    """Connection/session to the remote provider was lost. The remote job may still be running or finished;
    re-running the identical request re-attaches to it instead of submitting a new one."""
    code = "remote_interrupted"


class RemoteJobFailed(AstroForgeError):
    """The remote job ran and failed (or the provider reported an error state)."""
    code = "remote_failed"


class RemoteTimeout(AstroForgeError):
    code = "remote_timeout"


class AuthorizationRequired(AstroForgeError):
    """A GPU-consuming operation was requested without the user's one-time authorization. Nothing was started."""
    code = "authorization_required"


class ReconciliationRequired(AstroForgeError):
    """It is unknown whether a remote run exists or is still active. Nothing is submitted until the user has checked."""
    code = "reconciliation_required"
