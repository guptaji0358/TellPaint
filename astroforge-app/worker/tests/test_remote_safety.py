"""Task 09 regressions: no duplicate or unauthorized GPU runs, fail-closed states. Fake kaggle CLI; no network, no GPU."""
import json
import subprocess
from pathlib import Path

import pytest

from astroforge_worker.errors import (AuthorizationRequired, BackendUnavailable, ReconciliationRequired,
                                      RemoteSessionInterrupted, RemoteTimeout, RemoteUnavailable)
from astroforge_worker.jobs import run_job
from astroforge_worker.backends.remote_gpu import RemoteGpuBackend
from astroforge_worker.registry import Registry
from astroforge_worker.remote import ledger
from astroforge_worker.remote.__main__ import main as admin
from astroforge_worker.remote.config import RemoteConfig
from astroforge_worker.remote.providers.kaggle import KaggleProvider
from astroforge_worker.remote.session import execute
from astroforge_worker.remote.training import TrainingSpec, run_training


class Cli:
    """Fake kaggle CLI. `status` is (returncode, text) and can be changed between calls."""

    def __init__(self, status=(1, "404 Not Found"), push=(0, "")):
        self.status, self.push, self.pushes = status, push, 0

    def __call__(self, args):
        rc, out = 0, ""
        if args[:2] == ["kernels", "status"]:
            rc, out = self.status
        elif args[:2] == ["datasets", "status"]:
            out = "ready"
        elif args[:2] == ["kernels", "push"]:
            self.pushes += 1
            if isinstance(self.push, BaseException):
                raise self.push
            rc, out = self.push
        return subprocess.CompletedProcess(args, rc, out, "")


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("KAGGLE_API_TOKEN", "supersecrettoken123")
    cli = Cli()
    cfg = RemoteConfig(provider="kaggle", kaggle_username="me", kaggle_weights_dataset="me/w", kaggle_wheels_dataset="me/wh",
                       state_dir=str(tmp_path / "state"), poll_interval_s=0, max_wait_s=-1, max_poll_failures=3)
    return cli, cfg, KaggleProvider(cfg, runner=cli, sleep=lambda s: None), Path(cfg.state_dir)


def go(env, tmp_path, spec=None):
    _, cfg, prov, _ = env
    return execute(prov, cfg, tmp_path, "inference", spec or {"op": "x"}, {}, lambda a, b: None, lambda: None,
                   sleep=lambda s: None)


def key_of(env, tmp_path, spec=None) -> str:
    """The key the user is told to authorize, taken from the real error."""
    with pytest.raises(AuthorizationRequired) as ei:
        go(env, tmp_path, spec)
    return ei.value.hint.split(" authorize ")[1].split()[0]


def authorized(env, tmp_path, spec=None) -> str:
    key = key_of(env, tmp_path, spec)
    ledger.authorize(env[3], key)
    return key


# ---- authorization ---------------------------------------------------------------------------------------------
def test_missing_authorization_starts_nothing(env, tmp_path):
    cli, _, _, state = env
    key = key_of(env, tmp_path)
    assert cli.pushes == 0 and not ledger.record_path(state, key).exists()


def test_request_parameters_cannot_authorize(env, tmp_path):
    cli, cfg, prov, _ = env
    reg = Registry([RemoteGpuBackend(cfg, prov)])
    forged = {"authorize_gpu": True, "approve_gpu_quota": True, "grant": "x", "allow_remote": True}
    for named in (True, False):  # by name, and via allow_remote auto-selection
        params = {"prompt": "cat", "allow_unvalidated": True, **forged, **({"backend": "remote-gpu"} if named else {})}
        with pytest.raises(AuthorizationRequired):
            run_job(reg, {"op": "image.generate", "workspace": str(tmp_path), "params": params}, print, lambda: None)
    assert cli.pushes == 0


def test_provider_refuses_direct_submit_without_or_with_spent_grant(env, tmp_path):
    cli, _, prov, _ = env
    bundle = tmp_path / "b"
    bundle.mkdir()
    (bundle / "job.json").write_text("{}")
    for grant in (None, True, ledger.Grant("other")):
        with pytest.raises(AuthorizationRequired):
            prov.submit(bundle, "inference", "abc", grant=grant)
    with pytest.raises(AuthorizationRequired):
        prov.submit_preflight("r1")
    assert cli.pushes == 0
    once = ledger.Grant("abc")
    prov.submit(bundle, "inference", "abc", grant=once)
    with pytest.raises(AuthorizationRequired):
        prov.submit(bundle, "inference", "abc", grant=once)
    assert cli.pushes == 1


def test_training_needs_authorization_too(env, tmp_path):
    cli, cfg, prov, _ = env
    cfg.checkpoint_dir = str(tmp_path / "ck")
    with pytest.raises(AuthorizationRequired):
        run_training(prov, cfg, tmp_path, TrainingSpec("noop-test"))
    assert cli.pushes == 0


def test_grant_is_single_use_bound_to_the_request_and_expires(env, tmp_path):
    cli, _, _, state = env
    key = key_of(env, tmp_path)
    ledger.authorize(state, key, ttl_s=-1)
    with pytest.raises(AuthorizationRequired, match="expired"):
        go(env, tmp_path)
    ledger.authorize(state, key)
    with pytest.raises(AuthorizationRequired):
        go(env, tmp_path, {"op": "different request"})
    assert cli.pushes == 0
    ledger.consume_grant(state, key)
    with pytest.raises(AuthorizationRequired):
        ledger.consume_grant(state, key)


def test_authorize_command_needs_the_exact_flag(env, tmp_path, capsys):
    state = env[3]
    base = ["remote", "authorize", "abc123", "--state-dir", str(state)]
    assert admin(base) == 2 and not ledger.grant_path(state, "abc123").exists()
    with pytest.raises(SystemExit):
        admin(base + ["--approve"])
    assert admin(base + ["--approve-gpu-quota"]) == 0 and ledger.grant_path(state, "abc123").is_file()


# ---- repeated requests, re-attachment, retries ----------------------------------------------------------------
def test_repeated_requests_reattach_and_push_once(env, tmp_path):
    cli, _, prov, _ = env
    authorized(env, tmp_path)
    real = prov.status  # no kernel until the push, running afterwards
    prov.status = lambda h: (setattr(cli, "status", (0, "RUNNING")) if cli.pushes else None) or real(h)
    for _ in range(3):  # the first submits and times out; later ones re-attach without any authorization
        with pytest.raises(RemoteTimeout, match="gave up waiting"):
            go(env, tmp_path)
    assert cli.pushes == 1


@pytest.mark.parametrize("text", ["KernelWorkerStatus.SOMETHING_NEW", "", "unexpected banner\ntext"])
def test_unknown_status_before_submit_refuses(env, tmp_path, text):
    cli, _, _, state = env
    key = authorized(env, tmp_path)
    cli.status = (0, text)
    with pytest.raises(ReconciliationRequired, match="unrecognised"):
        go(env, tmp_path)
    assert cli.pushes == 0 and not ledger.record_path(state, key).exists()


def test_unknown_status_while_waiting_stops_and_never_resubmits(env, tmp_path):
    cli, cfg, prov, state = env
    cfg.max_wait_s = 1000
    key = authorized(env, tmp_path)
    real = prov.status
    prov.status = lambda h: (setattr(cli, "status", (0, "MYSTERY")) if cli.pushes else None) or real(h)
    for _ in range(2):
        with pytest.raises(ReconciliationRequired, match="unrecognised status"):
            go(env, tmp_path)
    ledger.authorize(state, key)  # even a fresh authorization does not push over it
    with pytest.raises(ReconciliationRequired):
        go(env, tmp_path)
    assert cli.pushes == 1 and ledger.load(state, key)["state"] == "submitted"


@pytest.mark.parametrize("failure", [(1, "connection reset"), (0, "Kernel push error: something"), KeyboardInterrupt()])
def test_ambiguous_push_blocks_duplicates_until_reconciled(env, tmp_path, failure):
    cli, _, _, state = env
    key = authorized(env, tmp_path)
    cli.push = failure
    with pytest.raises((ReconciliationRequired, KeyboardInterrupt)):
        go(env, tmp_path)
    cli.push = (0, "")
    ledger.authorize(state, key)
    with pytest.raises(ReconciliationRequired, match="submitting"):
        go(env, tmp_path)
    assert cli.pushes == 1
    clear = ["remote", "reconcile", "clear", key, "--state-dir", str(state)]
    assert admin(clear) == 2 and ledger.record_path(state, key).exists()
    assert admin(clear + ["--confirm-no-active-run"]) == 0
    with pytest.raises(AuthorizationRequired):  # clearing is not authorizing (it also removed the unused grant)
        go(env, tmp_path)
    assert cli.pushes == 1


def test_rejected_push_leaves_no_block_but_needs_new_authorization(env, tmp_path):
    cli, _, _, state = env
    key = authorized(env, tmp_path)
    cli.push = (1, "429 GPU quota exceeded")
    with pytest.raises(RemoteUnavailable, match="quota"):
        go(env, tmp_path)
    assert not ledger.record_path(state, key).exists()
    with pytest.raises(AuthorizationRequired):  # a retry is not covered by the spent authorization
        go(env, tmp_path)
    assert cli.pushes == 1


def test_failed_run_is_not_retried_without_new_authorization(env, tmp_path):
    cli, _, _, state = env
    key = key_of(env, tmp_path)
    ledger.save(state, key, {"provider": "kaggle", "handle": {"kernel": "me/x"}, "state": "failed"})
    with pytest.raises(AuthorizationRequired):
        go(env, tmp_path)
    assert cli.pushes == 0


@pytest.mark.parametrize("record", ['{"state": "cancelled"}', '{"state": "lost"}', '{"state": "weird"}', "{broken", "[]"])
def test_unsafe_or_corrupt_records_fail_closed(env, tmp_path, record):
    cli, _, _, state = env
    key = authorized(env, tmp_path)
    ledger.record_path(state, key).write_text(record)
    with pytest.raises(ReconciliationRequired):
        go(env, tmp_path)
    assert cli.pushes == 0


def test_concurrent_submission_is_locked_out(env, tmp_path):
    cli, _, _, state = env
    key = authorized(env, tmp_path)
    with ledger.submission_lock(state, key):
        with pytest.raises(ReconciliationRequired, match="in progress"):
            go(env, tmp_path)
    assert cli.pushes == 0


def test_cancel_requested_still_counts_as_running(env):
    cli, _, prov, _ = env
    cli.status = (0, "KernelWorkerStatus.CANCEL_REQUESTED")
    assert prov.submit_preflight("r1")["reattached"] and cli.pushes == 0


def test_upload_failure_before_push_is_known_not_started(env, tmp_path):
    cli, _, prov, state = env
    key = authorized(env, tmp_path)
    real = prov._run
    prov._run = lambda a: subprocess.CompletedProcess(a, 1, "", "connection reset") if a[0] == "datasets" else real(a)
    with pytest.raises(RemoteSessionInterrupted, match="could not reach"):
        go(env, tmp_path)
    assert cli.pushes == 0 and not ledger.record_path(state, key).exists()


# ---- no fallback ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("failure", [(1, "429 quota"), (1, "401 Unauthorized"), (1, "connection reset")])
def test_provider_failure_never_falls_back(env, tmp_path, monkeypatch, failure):
    cli, cfg, prov, _ = env
    import astroforge_worker.backends.remote_gpu as rg
    from astroforge_worker.backends.procedural import ProceduralTestBackend
    monkeypatch.setattr(rg, "make_provider", lambda c: pytest.fail("a second provider was constructed"))
    local = ProceduralTestBackend()
    local.run = lambda *a: pytest.fail("fell back to a local backend")
    reg = Registry([RemoteGpuBackend(cfg, prov), local])
    cli.status = failure
    req = {"op": "image.generate", "workspace": str(tmp_path),
           "params": {"prompt": "cat", "backend": "remote-gpu", "allow_unvalidated": True, "allow_test": True}}
    with pytest.raises(AuthorizationRequired) as ei:
        run_job(reg, req, lambda *a: None, lambda: None)
    ledger.authorize(env[3], ei.value.hint.split(" authorize ")[1].split()[0])
    with pytest.raises((BackendUnavailable, RemoteSessionInterrupted)):
        run_job(reg, req, lambda *a: None, lambda: None)
    assert cli.pushes == 0


def test_only_free_or_local_providers_exist():
    from astroforge_worker.remote.config import load_config
    from astroforge_worker.remote.providers import make_provider
    for name in ("modal", "runpod", "openai", "aws"):
        with pytest.raises(Exception, match="unknown remote provider"):
            load_config({"ASTROFORGE_REMOTE_PROVIDER": name})
        assert make_provider(RemoteConfig(provider=name)) is None
    assert make_provider(RemoteConfig(provider="none")) is None
