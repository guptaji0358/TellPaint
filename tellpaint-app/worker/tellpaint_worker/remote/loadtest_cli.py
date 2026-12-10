"""Host side of the Task 15 Kaggle load test: python -m tellpaint_worker.remote loadtest plan|submit|status

Authorization is two-step and single-use, as for preflight:
  1. the user runs  authorize loadtest --state-dir DIR --approve-gpu-quota   (writes a 1-hour grant file)
  2. the user runs  loadtest submit --state-dir DIR --approve-gpu-quota      (consumes that grant, once)
Without the flag, or without a fresh grant file, nothing is pushed. ``plan`` makes no Kaggle call.
"""
from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path

from ..errors import ReconciliationRequired, RemoteUnavailable, TellPaintError
from . import ledger
from .config import RemoteConfig, redact
from .preflight_cli import state_dir
from .provider import JobGone, ProviderAuthError, ProviderQuotaError, TransientProviderError
from .providers.kaggle import LOADTEST_KEY, LOADTEST_TIMEOUT_S, KaggleProvider

APPROVE = ledger.APPROVE


def _submit(prov: KaggleProvider, state: Path) -> dict:
    """Same record and lock discipline as preflight: a recorded run blocks a second submit."""
    with ledger.submission_lock(state, LOADTEST_KEY):
        rec = ledger.load(state, LOADTEST_KEY)
        if rec and rec["state"] != "submitted":
            raise ReconciliationRequired(f"a load test is recorded as '{rec['state']}'; it may exist on Kaggle",
                                         ledger.reconcile_hint(state, LOADTEST_KEY))
        if rec:
            try:
                prov.status(prov.loadtest_handle())
            except JobGone:
                raise ReconciliationRequired("a load test was submitted before but Kaggle reports no such kernel",
                                             ledger.reconcile_hint(state, LOADTEST_KEY))
        # the grant is taken BEFORE any push; a refusal here starts nothing
        grant = ledger.consume_grant(state, LOADTEST_KEY)
        run_id = uuid.uuid4().hex[:12]
        ledger.save(state, LOADTEST_KEY, {"state": "submitting", "run_id": run_id})
        try:
            handle = prov.submit_loadtest(run_id, grant=grant)
        except Exception as e:
            if getattr(e, "not_started", False):
                ledger.save(state, LOADTEST_KEY, rec) if rec else ledger.discard(state, LOADTEST_KEY)
            elif not isinstance(e, TellPaintError):
                raise ReconciliationRequired(redact(f"it is unknown whether the load test started: {e}"),
                                             ledger.reconcile_hint(state, LOADTEST_KEY))
            raise
        if handle["reattached"]:
            run_id = (rec or {}).get("run_id")
        ledger.save(state, LOADTEST_KEY, {"state": "submitted", "run_id": run_id})
    return {**handle, "run_id": run_id}


def main(args: list[str], cfg: RemoteConfig, provider: KaggleProvider | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tellpaint_worker.remote loadtest", allow_abbrev=False)
    ap.add_argument("action", nargs="?", default="plan", choices=["plan", "submit", "status"])
    ap.add_argument(APPROVE, action="store_true", dest="approved",
                    help="you approve using Kaggle GPU quota for this run (also needs a fresh authorize grant)")
    ap.add_argument("--state-dir", default=None, help="defaults to the configured state dir")
    a = ap.parse_args(args)
    state = Path(a.state_dir) if a.state_dir else state_dir(cfg)

    def say(**kw) -> None:
        print(redact(json.dumps(kw, indent=1, default=str)))

    try:
        prov = provider or KaggleProvider(cfg)
        if a.action == "plan":  # no Kaggle call: metadata is built locally from the configuration
            say(started=False, kernel=prov.loadtest_metadata(), max_session_seconds=LOADTEST_TIMEOUT_S,
                state_dir=str(state), next=f"loadtest submit {APPROVE} (after authorize {LOADTEST_KEY} {APPROVE})")
            return 0
        if a.action == "status":
            try:
                st = prov.status(prov.loadtest_handle())
            except JobGone:
                say(state="no_kernel", message="Kaggle reports no load-test kernel yet (nothing was started)")
                return 1
            say(state=st.state, message=st.message)
            return 0
        if not a.approved:
            say(started=False, reason=f"not approved: this starts a Kaggle GPU session; add {APPROVE} to allow it")
            return 2
        handle = _submit(prov, state)
        say(started=not handle["reattached"], kernel=handle["kernel"], run_id=handle["run_id"],
            warnings=handle.get("push_warnings", []),
            note="a load test is already queued/running; nothing new was started" if handle["reattached"] else
                 "next: loadtest status (no quota); the report is fetched separately")
        return 0
    except TellPaintError as e:
        say(error=e.to_dict())
        return 1
    except (ProviderAuthError, ProviderQuotaError, TransientProviderError, JobGone) as e:
        say(error=RemoteUnavailable(redact(str(e))).to_dict())
        return 1
