"""Host side of the GPU validation: python -m tellpaint_worker.remote validate plan|submit|status|wait|fetch

Only ``submit --approve-gpu-quota`` starts anything, and only after the read-only metadata check of the weights dataset
passed. Nothing is retried on its own. ``plan`` makes no Kaggle call. Record, lock and reconciliation rules are those
of the preflight (key ``validation``).
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from ..errors import TellPaintError, RemoteUnavailable
from . import ledger, preflight_cli
from . import validation_report as vr
from .bundle import verify_manifest
from .config import RemoteConfig, redact
from .provider import QUEUED, RUNNING, SUCCEEDED, JobGone, ProviderAuthError, ProviderQuotaError, TransientProviderError
from .providers.kaggle import VALIDATION_KEY, VALIDATION_MARGIN_S, KaggleProvider
from .validation import DEFAULT_TIMEOUT_S, MAX_TIMEOUT_S, MIN_TIMEOUT_S
from .weights import core
from .weights.remote_check import inspect as inspect_weights

MAX_WAIT_S = 4 * 3600


def host_verify(rep: dict, pin: dict) -> dict:
    """Compare what the kernel reported with the pin on THIS machine; the report's own verdicts are not used."""
    rows = {f.get("name"): f for f in rep.get("files") or [] if isinstance(f, dict)}
    good = [n for n, f in pin["files"].items()
            if n in rows and f.get("sha256") and rows[n].get("sha256") == f["sha256"] and rows[n].get("size") == f["size"]]
    ds = rep.get("dataset") or {}
    same_model = ds.get("repo_id") == pin["repo_id"] and ds.get("revision") == pin["revision"]
    return {"files_matching_local_pin": len(good), "files_expected": len(pin["files"]), "same_model": same_model,
            "ok": same_model and len(good) == len(pin["files"]) == len(rows),
            "not_matching": sorted(set(pin["files"]) - set(good))[:20]}


def wait(prov: KaggleProvider, handle: dict, wait_s: float, poll_s: float, max_failures: int,
         sleep=time.sleep, clock=time.monotonic, say=print):
    """Bounded polling. Returns the final JobState, or None when the wait ran out. Starts nothing."""
    deadline, failures = clock() + wait_s, 0
    while True:
        try:
            st = prov.status(handle)
            failures = 0
            say(f"state: {st.state} ({st.message})")
            if st.state not in (QUEUED, RUNNING):
                return st
        except TransientProviderError as e:
            failures += 1
            say(redact(f"status failed ({failures}/{max_failures}): {e}"))
            if failures >= max_failures:
                raise
        if clock() >= deadline:
            return None
        sleep(min(poll_s, max(deadline - clock(), 0)))


def fetch(prov: KaggleProvider, dest: Path, state: Path, say) -> int:
    handle = prov.check_handle(VALIDATION_KEY)
    if dest.exists() and any(dest.iterdir()):
        say(error=f"{dest} is not empty; choose a new --out directory")
        return 1
    st = prov.status(handle)
    if st.state in (QUEUED, RUNNING):
        say(error="the run has not finished; use `validate wait`", state=st.state)
        return 1
    try:
        prov.fetch(handle, dest)
    except (TransientProviderError, JobGone) as e:
        say(overall_status=vr.NOT_PERFORMED, state=st.state, error=f"outputs could not be downloaded: {e}",
            next="read the kernel log on Kaggle; fetch again to retry the download (starts nothing)")
        return 1
    path = dest / vr.REPORT_JSON
    try:
        rep = json.loads(path.read_text(encoding="utf-8"))
        if rep.get("kind") != vr.KIND:
            raise ValueError("not a validation report")
    except (OSError, ValueError, AttributeError) as e:
        say(overall_status=vr.NOT_PERFORMED, state=st.state, error=f"no usable {vr.REPORT_JSON}: {e}", dir=str(dest),
            likely_causes=["the session limit was reached before the first check", "the job dataset was not attached",
                           "read the kernel log on Kaggle"])
        return 1
    problems = verify_manifest(dest)
    if problems and rep.get("complete"):
        say(error="downloaded outputs failed their checksum", problems=problems[:3], dir=str(dest))
        return 1
    expected = (ledger.load(state, VALIDATION_KEY) or {}).get("run_id")
    verified = bool(expected) and rep.get("run_id") == expected  # no recorded run id: could be an older run
    host = host_verify(rep, core.load_pin())
    accepted = (verified and st.state == SUCCEEDED and not problems and bool(rep.get("complete"))
                and rep.get("exit_code") == 0 and host["ok"])
    say(report=str(path), text_report=str(dest / vr.REPORT_TXT), state=st.state, run_id=rep.get("run_id"),
        expected_run_id=expected, run_verified=verified, overall_status=rep.get("overall_status"),
        complete=rep.get("complete"), stopped_during=rep.get("stopped_during"), milestones=rep.get("milestones"),
        host_hash_verification=host, blockers=rep.get("blockers"), warnings=rep.get("warnings"),
        checksum_problems=problems[:3], accepted=accepted,
        logs=sorted(p.name for p in dest.glob("*.log")),
        note="inference readiness is not established by this validation")
    return 0 if accepted else 1


def main(args: list[str], cfg: RemoteConfig, provider: KaggleProvider | None = None, sleep=time.sleep) -> int:
    ap = argparse.ArgumentParser(prog="tellpaint_worker.remote validate", allow_abbrev=False)
    ap.add_argument("action", nargs="?", default="plan", choices=["plan", "submit", "status", "wait", "fetch"])
    ap.add_argument(ledger.APPROVE, action="store_true", dest="approved", help="you approve using Kaggle GPU quota")
    ap.add_argument("--timeout-s", type=int, default=DEFAULT_TIMEOUT_S, help="time budget of the validator on the GPU")
    ap.add_argument("--wait-s", type=float, default=DEFAULT_TIMEOUT_S + VALIDATION_MARGIN_S, help="`wait`: give up after")
    ap.add_argument("--out", default="validation-out", help="`fetch`: new or empty directory")
    a = ap.parse_args(args)
    if not MIN_TIMEOUT_S <= a.timeout_s <= MAX_TIMEOUT_S:
        ap.error(f"--timeout-s must be {MIN_TIMEOUT_S}..{MAX_TIMEOUT_S}")
    if not 0 <= a.wait_s <= MAX_WAIT_S:
        ap.error(f"--wait-s must be 0..{MAX_WAIT_S}")
    prov = provider or KaggleProvider(cfg)
    state = preflight_cli.state_dir(cfg)

    def say(**kw) -> None:
        print(redact(json.dumps(kw, indent=1)))

    try:
        if a.action == "plan":
            ok, why = prov.check_validation()
            say(started=False, ready_to_submit=ok, reason=why, kernel=prov.preflight_metadata(VALIDATION_KEY),
                validator_timeout_s=a.timeout_s, max_session_seconds=a.timeout_s + VALIDATION_MARGIN_S,
                weights_metadata="not checked: plan makes no Kaggle call (submit checks it first)",
                state_dir=str(state), uses_gpu_quota_only_with=f"validate submit {ledger.APPROVE}")
            return 0 if ok else 1
        if a.action == "submit":
            if not a.approved:
                say(started=False, reason=f"not approved: this starts a Kaggle GPU session; add {ledger.APPROVE} to allow it")
                return 2
            ok, why = prov.check_validation()
            if not ok:
                say(started=False, reason=why)
                return 1
            checked = inspect_weights(prov)  # read-only; spend no quota on a dataset already known to be bad
            if not checked["metadata_valid"]:
                say(started=False, reason="the weights dataset failed metadata validation; nothing was uploaded or started",
                    blockers=checked["blockers"])
                return 1
            handle = preflight_cli._submit(prov, state, VALIDATION_KEY, lambda run_id, grant: prov.submit_validation(
                run_id, a.timeout_s, grant=grant))
            say(started=not handle["reattached"], kernel=handle["kernel"], run_id=handle["run_id"],
                warnings=handle.get("push_warnings", []),
                note="a run is already queued/running; nothing new was started" if handle["reattached"] else
                     "next: validate wait, then validate fetch --out <new folder>")
            return 0
        if a.action in ("status", "wait"):
            handle = prov.check_handle(VALIDATION_KEY)
            st = prov.status(handle) if a.action == "status" else wait(
                prov, handle, a.wait_s, max(cfg.poll_interval_s, 1.0), cfg.max_poll_failures, sleep=sleep)
            if st is None:
                say(state="still queued or running", waited_s=a.wait_s,
                    next="run `validate wait` again; nothing was resubmitted")
                return vr.EXIT_INCOMPLETE
            say(state=st.state, message=st.message)
            return 0
        return fetch(prov, Path(a.out), state, say)
    except TellPaintError as e:
        say(error=e.to_dict())
        return 1
    except (ProviderAuthError, ProviderQuotaError, TransientProviderError, JobGone) as e:
        say(error=RemoteUnavailable(redact(str(e))).to_dict())
        return 1
