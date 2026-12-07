"""Provider-independent remote job lifecycle: fingerprint -> (re)attach or authorize+submit -> poll -> fetch -> verify.

Safety model (see ledger.py): a GPU-consuming provider is submitted to only with a one-time user authorization, and only
when the record shows no run can exist (never submitted, or confirmed failed). Re-running an identical request
RE-ATTACHES or reuses fetched outputs. Lost, cancelled, half-submitted, unreadable or unrecognised states block until
the user reconciles them. Never falls back to local or to any other provider; never retries a submission by itself.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import uuid
from pathlib import Path
from typing import Callable

from ..errors import (Cancelled, ReconciliationRequired, RemoteJobFailed, RemoteSessionInterrupted, RemoteTimeout,
                      RemoteUnavailable)
from .bundle import build_bundle, fingerprint, foreign_run, sha256_file, verify_outputs
from .config import RemoteConfig, redact
from .ledger import commit, consume_grant, discard, load, reconcile_hint, record_path, save, submission_lock
from .provider import (CANCELLED, FAILED, QUEUED, RUNNING, SUCCEEDED, JobGone, ProviderAuthError, ProviderQuotaError,
                       RemoteProvider, TransientProviderError)


def _structured_failure(out: Path, fallback: str) -> RemoteJobFailed:
    try:
        e = json.loads((out / "error.json").read_text(encoding="utf-8"))
        return RemoteJobFailed(redact(f"remote job failed [{e.get('code')}]: {e.get('message')}"), redact(str(e.get("hint", ""))))
    except (OSError, ValueError):
        return RemoteJobFailed(fallback, "remote logs/outputs unavailable; check the provider's run page")


def _publish(staging: Path, out: Path, key: str, run_id: str | None) -> None:
    """Move a private download into place. Concurrent re-attaches never write into each other's files, and outputs that
    another process already published for this very run are left alone."""
    if run_id and out.exists() and not verify_outputs(out, key, run_id):
        return
    shutil.rmtree(out, ignore_errors=True)
    try:
        os.replace(staging, out)
    except OSError as e:
        if not (run_id and not verify_outputs(out, key, run_id)):
            raise RemoteSessionInterrupted(f"results were downloaded but could not be stored in {out}: {e}",
                                           "re-run the identical request to retry the download (no GPU time is re-spent)")


def _attach_or_submit(provider: RemoteProvider, state: Path, key: str, kind: str, spec: dict, inputs: dict,
                      jobdir: Path, check_cancel: Callable[[], None]) -> tuple[dict, str | None]:
    """The only place a job is submitted. Runs under the submission lock and decides from the record on disk."""
    rec = load(state, key)
    st = rec["state"] if rec else None
    if st in ("submitted", "fetched"):  # fetched but damaged: download again from the same run
        if rec.get("provider") != provider.name or not rec.get("handle"):
            raise ReconciliationRequired("the job record does not match this provider", reconcile_hint(state, key))
        try:
            provider.status(rec["handle"])
        except JobGone:
            save(state, key, {**rec, "state": "lost"})
            raise ReconciliationRequired("the provider no longer knows the recorded job; it is not resubmitted automatically",
                                         reconcile_hint(state, key))
        return rec["handle"], rec.get("run_id")
    if st not in (None, FAILED):  # submitting, lost, cancelled, or anything unrecognised
        raise ReconciliationRequired(f"a previous run of this request is recorded as '{st}'; it may still exist",
                                     reconcile_hint(state, key))
    check_cancel()
    grant = consume_grant(state, key) if provider.consumes_gpu_quota else None
    run_id = uuid.uuid4().hex[:12]  # identifies this submission; the outputs must carry it back
    build_bundle(jobdir / "bundle", kind, spec, inputs, key, run_id)
    # written BEFORE submitting: a crash or timeout from here on leaves proof that a run may exist
    save(state, key, {"provider": provider.name, "state": "submitting", "run_id": run_id, "submitted_at": time.time()})
    try:
        handle = provider.submit(jobdir / "bundle", kind, key, grant=grant)
    except Exception as e:
        # an auth/quota error is the provider refusing the request, so no run exists
        if getattr(e, "not_started", False) or isinstance(e, (ProviderAuthError, ProviderQuotaError)):
            discard(state, key)
        elif not isinstance(e, TransientProviderError):
            raise ReconciliationRequired(redact(f"submission failed and it is unknown whether the run started: {e}"),
                                         reconcile_hint(state, key))
        raise
    if handle.get("reattached"):
        run_id = None  # a run that was already live: which submission it is cannot be known here
    save(state, key, {"provider": provider.name, "handle": handle, "state": "submitted", "run_id": run_id,
                      "submitted_at": time.time()})
    return handle, run_id


def execute(provider: RemoteProvider, cfg: RemoteConfig, workspace: Path, kind: str, spec: dict,
            inputs: dict, progress: Callable[[int, int], None], check_cancel: Callable[[], None],
            sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic) -> tuple[Path, dict]:
    """Run one remote job to completion. Returns (verified outputs dir, parsed result.json)."""
    ok, why = provider.check()
    if not ok:
        raise RemoteUnavailable(f"remote provider '{provider.name}' not ready: {why}", "see docs/REMOTE_GPU.md (setup)")
    state = cfg.resolved_state_dir(workspace).resolve()  # absolute: it is printed in authorize/reconcile commands
    hashes = {n: (sha256_file(v) if isinstance(v, Path) else hashlib.sha256(v).hexdigest()) for n, v in inputs.items()}
    binding = provider.binding()
    key = fingerprint(kind, {"provider": provider.name, **({"binding": binding} if binding else {}), **spec}, hashes)
    jobdir = state / key
    out = jobdir / "out"
    record = record_path(state, key)

    def stage(i: int):
        progress(i, 4)  # coarse stages for providers without live step progress: 1 submitted, 2 running, 3 fetching, 4 done

    rec = load(state, key)
    if rec and rec["state"] == "fetched" and not verify_outputs(out, key, rec.get("run_id")):
        stage(4)
        return out, json.loads((out / "result.json").read_text(encoding="utf-8"))

    try:
        with submission_lock(state, key):
            handle, run_id = _attach_or_submit(provider, state, key, kind, spec, inputs, jobdir, check_cancel)
    except ProviderAuthError as e:
        raise RemoteUnavailable(redact(str(e)), "check provider credentials/verification; see docs/REMOTE_GPU.md")
    except ProviderQuotaError as e:
        raise RemoteUnavailable(redact(str(e)), "free quota/GPU unavailable; try later or run locally. AstroForge never switches to paid compute")
    except TransientProviderError as e:
        if getattr(e, "not_started", False) or load(state, key) is None:
            raise RemoteSessionInterrupted(redact(f"could not reach provider while submitting: {e}"),
                                           "no run was started; re-running needs a new authorization")
        if load(state, key)["state"] == "submitting":
            raise ReconciliationRequired(redact(f"it is unknown whether the run started: {e}"), reconcile_hint(state, key))
        raise RemoteSessionInterrupted(redact(f"could not reach provider: {e}"), "re-run the identical request to re-attach")

    stage(1)
    deadline, fails, delay, unknowns = clock() + cfg.max_wait_s, 0, cfg.poll_interval_s, 0
    last_live = None
    while True:
        try:
            check_cancel()
        except Cancelled:
            try:
                provider.cancel(handle)
                hint = "remote job cancellation requested"
            except NotImplementedError as e:
                hint = f"remote job may keep running ({e})"
            except Exception as e:  # noqa: BLE001 - cancellation is best effort
                hint = f"remote cancel failed: {redact(str(e))}"
            commit(state, key, run_id, {"state": "cancelled"})
            raise Cancelled("job cancelled", hint)
        try:
            st = provider.status(handle)
            fails = 0
            delay = cfg.poll_interval_s
        except JobGone:
            commit(state, key, run_id, {"state": "lost"})
            raise ReconciliationRequired("remote job no longer exists at the provider", reconcile_hint(state, key))
        except ProviderAuthError as e:
            raise RemoteUnavailable(redact(str(e)), "re-authenticate with the provider; the job record is kept, re-run to re-attach")
        except TransientProviderError as e:
            fails += 1
            if fails >= cfg.max_poll_failures:
                raise RemoteSessionInterrupted(
                    redact(f"lost contact with provider after {fails} attempts: {e}"),
                    f"the remote job may still be running; re-run the identical request to re-attach (record: {record})")
            delay = min(delay * 2, 120.0)
            sleep(delay)
            continue
        unknowns = 0 if st.state in (QUEUED, RUNNING, SUCCEEDED, FAILED, CANCELLED) else unknowns + 1
        if unknowns >= cfg.max_poll_failures:  # the record stays "submitted", so nothing can be resubmitted over it
            raise ReconciliationRequired(
                redact(f"the provider keeps reporting an unrecognised status: {st.message!r}"),
                "check the provider's run page; re-running the identical request only re-attaches. " + reconcile_hint(state, key))
        if st.state not in (SUCCEEDED, FAILED, CANCELLED):
            if st.step is not None and st.total:
                if (st.step, st.total) != last_live:
                    last_live = (st.step, st.total)
                    progress(st.step, st.total)
            elif st.state == RUNNING and last_live != (2, 4):
                last_live = (2, 4)
                stage(2)
            if clock() > deadline:
                raise RemoteTimeout(f"gave up waiting after {cfg.max_wait_s:.0f}s (remote state: {st.state})",
                                    f"the remote job may continue; re-run the identical request to re-attach (record: {record})")
            sleep(cfg.poll_interval_s)
            continue
        break

    stage(3)
    staging = jobdir / f"fetch-{uuid.uuid4().hex}"
    try:
        try:
            provider.fetch(handle, staging)
        except (TransientProviderError, JobGone) as e:
            raise RemoteSessionInterrupted(redact(f"job finished but results could not be fetched: {e}"),
                                           "re-run the identical request to retry the download (no GPU time is re-spent)")
        other = foreign_run(staging, key, run_id)
        if other:  # e.g. the provider still serving the previous run: use nothing, and keep the record as it is
            raise ReconciliationRequired(
                f"the downloaded outputs are stale: {other}",
                "nothing was used or resubmitted; re-running the identical request fetches again. If it stays stale: "
                + reconcile_hint(state, key))
        final = st.state
        if final == SUCCEEDED:  # a batch provider reports "complete" even when the runner itself failed: trust status.json
            try:
                rs = json.loads((staging / "status.json").read_text(encoding="utf-8")).get("state")
            except (OSError, ValueError, AttributeError):
                rs = None
            final = {"failed": FAILED, "cancelled": CANCELLED}.get(rs, SUCCEEDED)
        if final != SUCCEEDED:
            failure = _structured_failure(staging, f"remote job {final}: {st.message}")
            commit(state, key, run_id, {"state": final})
            _publish(staging, out, key, None)  # kept for diagnosis
            if final == CANCELLED:
                raise Cancelled("remote job was cancelled")
            raise failure
        problems = verify_outputs(staging, key, run_id)
        if problems:
            raise RemoteJobFailed("downloaded results failed integrity check: " + "; ".join(problems[:3]),
                                  "re-run to fetch again")
        _publish(staging, out, key, run_id)
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        commit(state, key, run_id, {"state": "fetched"})
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    stage(4)
    return out, result
