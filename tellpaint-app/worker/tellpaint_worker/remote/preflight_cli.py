"""Host side of the Kaggle preflight: python -m tellpaint_worker.remote preflight plan|dataset|submit|status|fetch

Only ``submit --approve-gpu-quota`` starts anything. ``plan`` makes no CLI/network call at all. ``dataset`` makes
read-only Kaggle calls about the weights dataset: no kernel, no GPU, no upload. ``submit`` runs the same metadata check
first when a weights dataset is configured, and starts nothing if it fails.
"""
from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path

from ..errors import TellPaintError, ReconciliationRequired, RemoteUnavailable
from . import ledger
from .bundle import verify_manifest
from .config import RemoteConfig, redact
from .provider import QUEUED, RUNNING, SUCCEEDED, JobGone, ProviderAuthError, ProviderQuotaError, TransientProviderError
from .providers.kaggle import PREFLIGHT_KEY, PREFLIGHT_TIMEOUT_S, KaggleProvider
from .weights.remote_check import inspect as inspect_weights

APPROVE = ledger.APPROVE


def state_dir(cfg: RemoteConfig) -> Path:
    """Not tied to the current directory, so a second submit from elsewhere still sees the first one."""
    return Path(cfg.state_dir) if cfg.state_dir else Path.home() / ".tellpaint" / "remote"


def _submit(prov: KaggleProvider, state: Path, key: str = PREFLIGHT_KEY, start=None) -> dict:
    """One approved submission. The flag the user typed is the authorization; it covers this one push only.
    ``start(run_id, grant)`` is the provider call; the record, lock and recovery rules are the same for every check."""
    start = start or (lambda run_id, grant: prov.submit_preflight(run_id, grant=grant))
    with ledger.submission_lock(state, key):
        rec = ledger.load(state, key)
        if rec and rec["state"] != "submitted":
            raise ReconciliationRequired(f"a previous {key} run is recorded as '{rec['state']}'; it may exist on Kaggle",
                                         ledger.reconcile_hint(state, key))
        if rec:
            try:
                prov.status(prov.check_handle(key))
            except JobGone:
                raise ReconciliationRequired(f"a {key} run was submitted before but Kaggle reports no such kernel",
                                             ledger.reconcile_hint(state, key))
        run_id = uuid.uuid4().hex[:12]
        ledger.save(state, key, {"state": "submitting", "run_id": run_id})
        try:
            handle = start(run_id, ledger.Grant(key))
        except Exception as e:
            if getattr(e, "not_started", False):  # nothing was pushed: put the earlier record back
                ledger.save(state, key, rec) if rec else ledger.discard(state, key)
            elif not isinstance(e, TellPaintError):
                raise ReconciliationRequired(redact(f"it is unknown whether the {key} run started: {e}"),
                                             ledger.reconcile_hint(state, key))
            raise
        if handle["reattached"]:
            run_id = (rec or {}).get("run_id")  # unknown if another machine started it
        ledger.save(state, key, {"state": "submitted", "run_id": run_id})
    return {**handle, "run_id": run_id}


def main(args: list[str], cfg: RemoteConfig, provider: KaggleProvider | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tellpaint_worker.remote preflight", allow_abbrev=False)
    ap.add_argument("action", nargs="?", default="plan", choices=["plan", "dataset", "submit", "status", "fetch"])
    ap.add_argument(APPROVE, action="store_true", dest="approved", help="you approve using Kaggle GPU quota for this run")
    ap.add_argument("--out", default="preflight-out", help="directory for the fetched report")
    a = ap.parse_args(args)
    prov = provider or KaggleProvider(cfg)

    def say(**kw) -> None:
        print(redact(json.dumps(kw, indent=1)))

    try:
        if a.action == "dataset":
            res = inspect_weights(prov)
            say(**res)
            return 0 if res["result"] == "metadata_ok" else 1
        if a.action in ("plan", "submit"):
            ok, why = prov.check_preflight()
            warnings = [] if cfg.kaggle_weights_dataset else [
                "no weights dataset configured: the model discovery check will FAIL "
                "(set TELLPAINT_KAGGLE_WEIGHTS_DATASET to your private model dataset)"]
        if a.action == "plan":
            say(started=False, ready_to_submit=ok, reason=why, warnings=warnings, kernel=prov.preflight_metadata(),
                weights_metadata="not checked: plan makes no Kaggle call; run `preflight dataset` (submit runs it first)"
                if cfg.kaggle_weights_dataset else "no weights dataset configured",
                max_session_seconds=PREFLIGHT_TIMEOUT_S,
                configured_thresholds={"min_vram_gib": cfg.preflight_min_vram_gib, "min_ram_gib": cfg.preflight_min_ram_gib},
                state_dir=str(state_dir(cfg)), uses_gpu_quota_only_with=f"preflight submit {APPROVE}")
            return 0 if ok else 1
        if a.action == "submit":
            if not a.approved:
                say(started=False, reason=f"not approved: this starts a Kaggle GPU session; add {APPROVE} to allow it")
                return 2
            if not ok:
                say(started=False, reason=why)
                return 1
            if cfg.kaggle_weights_dataset:  # read-only calls; spend no quota on a dataset that is already known bad
                checked = inspect_weights(prov)
                if not checked["metadata_valid"]:
                    say(started=False, reason="the weights dataset failed metadata validation; nothing was uploaded or started",
                        blockers=checked["blockers"], failed_checks=[c for c in checked["checks"] if c["status"] == "FAIL"],
                        next="fix the dataset, then run `preflight dataset`")
                    return 1
            handle = _submit(prov, state_dir(cfg))
            say(started=not handle["reattached"], kernel=handle["kernel"],
                warnings=warnings + handle.get("push_warnings", []), run_id=handle["run_id"],
                note="a run is already queued/running; nothing new was started" if handle["reattached"] else
                     "next: preflight status, then preflight fetch")
            return 0
        if a.action == "status":
            st = prov.status(prov.preflight_handle())
            say(state=st.state, message=st.message)
            return 0
        dest = Path(a.out)
        if dest.exists() and any(dest.iterdir()):
            say(error=f"{dest} is not empty; choose a new --out directory")
            return 1
        st = prov.status(prov.preflight_handle())
        if st.state in (QUEUED, RUNNING):
            say(error="the run has not finished; fetch after preflight status shows it ended", state=st.state)
            return 1
        try:
            prov.fetch(prov.preflight_handle(), dest)
        except (TransientProviderError, JobGone) as e:
            say(result="incomplete", state=st.state, error=f"outputs could not be downloaded: {e}",
                next="read the kernel log on Kaggle; fetch again to retry the download (starts nothing)")
            return 1
        report = dest / "preflight.json"
        if not report.is_file():
            say(result="incomplete", state=st.state, error="the run produced no preflight.json; read the kernel log on Kaggle",
                dir=str(dest), likely_causes=["the kernel stopped before the first check", "the job dataset was not attached",
                                              "the session limit was reached"])
            return 1
        problems = verify_manifest(dest)
        try:
            rep = json.loads(report.read_text(encoding="utf-8"))
        except ValueError:
            say(result="incomplete", state=st.state, error="preflight.json is truncated or not JSON", report=str(report))
            return 1
        if problems and rep.get("result") != "incomplete":
            say(error="downloaded report failed its checksum", problems=problems[:3])
            return 1
        rec = ledger.load(state_dir(cfg), PREFLIGHT_KEY) or {}
        expected = rec.get("run_id")
        stale = bool(expected and rep.get("run_id") != expected)
        verified = bool(expected) and not stale  # no recorded run id: the report may be from an older run
        say(report=str(report), run_id=rep.get("run_id"), expected_run_id=expected, stale=stale, run_verified=verified,
            state=st.state,
            result=rep.get("result"), blockers=rep.get("blockers"), stopped_during=rep.get("stopped_during"),
            checksum_problems=problems[:3])
        return 0 if rep.get("result") == "pass" and verified and st.state == SUCCEEDED else 1
    except TellPaintError as e:
        say(error=e.to_dict())
        return 1
    except (ProviderAuthError, ProviderQuotaError, TransientProviderError, JobGone) as e:
        say(error=RemoteUnavailable(redact(str(e))).to_dict())
        return 1
