"""Local safety ledger for remote jobs: job records, submission locks and one-time GPU authorizations.

Everything here fails closed. A record that cannot be read, or a submission whose outcome is not known, blocks further
submission of that job until the user reconciles it by hand (``python -m astroforge_worker.remote reconcile``).
Authorizations are created only by a command the user types (``... remote authorize``); no request parameter, retry,
re-attach or fallback path creates one.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from ..errors import AuthorizationRequired, ReconciliationRequired

APPROVE = "--approve-gpu-quota"
GRANT_TTL_S = 3600.0


def record_path(state: Path, key: str) -> Path:
    return Path(state) / f"{key}.json"


def grant_path(state: Path, key: str) -> Path:
    return Path(state) / "grants" / f"{key}.json"


def reconcile_hint(state: Path, key: str) -> str:
    return (f"check the provider's run page first; only when no run of this job is queued or running: "
            f'python -m astroforge_worker.remote reconcile clear {key} --state-dir "{state}" --confirm-no-active-run')


def load(state: Path, key: str) -> dict | None:
    """None means "never recorded". An unreadable record is NOT the same thing: it blocks."""
    p = record_path(state, key)
    if not p.exists():
        return None
    try:
        rec = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(rec, dict) or not isinstance(rec.get("state"), str):
            raise ValueError("not a job record")
    except (OSError, ValueError):
        raise ReconciliationRequired(f"job record {p} is unreadable, so it is unknown whether a remote run exists",
                                     reconcile_hint(state, key))
    return rec


def save(state: Path, key: str, rec: dict) -> None:
    _write_atomic(record_path(state, key), json.dumps(rec, indent=1))


def _write_atomic(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f"{p.name}.{uuid.uuid4().hex}.tmp")  # unique: two writers never share a temporary file
    tmp.write_text(text, encoding="utf-8")
    for attempt in range(50):
        try:
            os.replace(tmp, p)  # a crash leaves the old file or the new one, never half of one
            return
        except PermissionError:  # Windows: another process is reading the target at this instant
            if attempt == 49:
                raise
            time.sleep(0.02)


def commit(state: Path, key: str, run_id: str | None, rec: dict) -> None:
    """Record the outcome of run ``run_id``, but only while the record still describes that run. A late process must not
    overwrite a newer submission or bring back a record the user cleared. Skipping the write leaves the stricter state."""
    try:
        with submission_lock(state, key):
            current = load(state, key)
            if current is not None and current.get("run_id") == run_id:
                save(state, key, {**current, **rec})
    except ReconciliationRequired:
        pass  # someone else is deciding about this job, or the record is unreadable


def discard(state: Path, key: str) -> None:
    record_path(state, key).unlink(missing_ok=True)


@contextmanager
def submission_lock(state: Path, key: str):
    """One submitter per job. A lock left behind by a killed process stays: the user reconciles it."""
    p = Path(state) / f"{key}.lock"
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except (FileExistsError, PermissionError):  # Windows reports a lock that is just being removed as PermissionError
        raise ReconciliationRequired("another submission of this job is in progress, or one was killed mid-way",
                                     reconcile_hint(state, key))
    os.close(fd)
    try:
        yield
    finally:
        p.unlink(missing_ok=True)


class Grant:
    """Permission to start exactly ONE GPU session for one job key."""

    def __init__(self, key: str):
        self.key, self._spent = key, False

    def spend(self, key: str) -> None:
        if self._spent or self.key != key:
            raise AuthorizationRequired("this GPU authorization is already used or belongs to another job")
        self._spent = True


def require_grant(grant, key: str) -> None:
    """Called by a GPU-consuming provider immediately before it starts anything."""
    try:
        if not isinstance(grant, Grant):
            raise AuthorizationRequired("refusing to start a GPU session without an explicit user authorization")
        grant.spend(key)
    except AuthorizationRequired as e:
        e.not_started = True
        raise


def authorize(state: Path, key: str, ttl_s: float = GRANT_TTL_S) -> Path:
    if not key.isalnum():
        raise AuthorizationRequired("invalid job key")
    p = grant_path(state, key)
    _write_atomic(p, json.dumps({"key": key, "expires_at": time.time() + ttl_s}))
    return p


def consume_grant(state: Path, key: str) -> Grant:
    """Take the one-time authorization the user created. It is gone afterwards, whatever happens next."""
    p = grant_path(state, key)
    taken = p.with_name(f"{key}.{uuid.uuid4().hex}.used")
    hint = (f'nothing was started. To allow ONE GPU run of exactly this request (valid {GRANT_TTL_S / 60:.0f} min): '
            f'python -m astroforge_worker.remote authorize {key} --state-dir "{state}" {APPROVE} ; then re-run it')
    try:
        os.rename(p, taken)  # atomic: only one caller can win
    except OSError:
        raise AuthorizationRequired("this request needs your explicit authorization to use GPU quota", hint)
    try:
        d = json.loads(taken.read_text(encoding="utf-8"))
        valid = d["key"] == key and time.time() < float(d["expires_at"])
    except (OSError, ValueError, KeyError, TypeError):
        valid = False
    finally:
        taken.unlink(missing_ok=True)
    if not valid:
        raise AuthorizationRequired("the GPU authorization is expired or invalid", hint)
    return Grant(key)
