"""Task 10 regressions: run identity, stale results, concurrency, authorization binding, reconciliation.
Fake providers only: no network, no Kaggle, no GPU."""
import json
import threading
from pathlib import Path

import pytest

from astroforge_worker.errors import AuthorizationRequired, ReconciliationRequired, RemoteJobFailed
from astroforge_worker.remote import ledger
from astroforge_worker.remote.bundle import write_output_manifest
from astroforge_worker.remote.config import RemoteConfig
from astroforge_worker.remote.provider import SUCCEEDED, JobState, ProviderCapabilities, RemoteProvider
from astroforge_worker.remote.session import execute
from astroforge_worker.remote.training import TrainingSpec, run_training


class Fake(RemoteProvider):
    """Succeeds at once. `serve_run` overrides which run the downloaded outputs claim to be from."""
    name = "fake"
    consumes_gpu_quota = False
    capabilities = ProviderCapabilities(training=True)

    def __init__(self):
        self.submits, self.fetches, self.settings = 0, 0, {}
        self.ident, self.serve_run, self.artifact, self.reattach = {}, None, "a.bin", False

    def binding(self):
        return dict(self.settings)

    def check(self):
        return True, ""

    def submit(self, bundle_dir, kind, key, grant=None):
        if self.consumes_gpu_quota:
            ledger.require_grant(grant, key)
        self.submits += 1
        self.ident = {"key": key, "run_id": json.loads((bundle_dir / "job.json").read_text())["run_id"]}
        return {"id": key, **({"reattached": True} if self.reattach else {})}

    def status(self, handle):
        return JobState(SUCCEEDED)

    def fetch(self, handle, dest):
        self.fetches += 1
        ident = {**self.ident, **({"run_id": self.serve_run} if self.serve_run is not None else {})}
        ident = {k: v for k, v in ident.items() if v}
        (dest / "checkpoints").mkdir(parents=True)
        (dest / "a.bin").write_text(ident.get("run_id", "?"))
        (dest / "checkpoints" / "step.json").write_text(ident.get("run_id", "?"))
        (dest / "result.json").write_text(json.dumps(
            {"artifacts": [{"file": self.artifact}], "checkpoints": ["checkpoints/step.json"], "meta": {}, **ident}))
        write_output_manifest(dest)
        (dest / "status.json").write_text(json.dumps({"state": "succeeded", **ident}))

    def cancel(self, handle):
        pass


@pytest.fixture
def job(tmp_path):
    cfg = RemoteConfig(state_dir=str(tmp_path / "state"), checkpoint_dir=str(tmp_path / "ck"), poll_interval_s=0)
    return Fake(), cfg, tmp_path, Path(cfg.state_dir)


def go(job, **spec):
    prov, cfg, ws, _ = job
    return execute(prov, cfg, ws, "inference", {"op": "x", **spec}, {}, lambda a, b: None, lambda: None,
                   sleep=lambda s: None)


def records(state):
    return {p.stem: json.loads(p.read_text()) for p in state.glob("*.json")}


def only_key(state) -> str:
    (key,) = records(state)
    return key


# ---- stale results and artifact identity -----------------------------------------------------------------------
@pytest.mark.parametrize("served", ["0ldrun000000", ""])
def test_outputs_of_another_or_unnamed_run_are_never_used(job, served):
    prov, _, _, state = job
    prov.serve_run = served  # the provider hands back the previous run's files
    with pytest.raises((ReconciliationRequired, RemoteJobFailed), match="stale|does not identify"):
        go(job)
    key = only_key(state)
    assert records(state)[key]["state"] == "submitted" and not (state / key / "out").exists()
    assert not list((state / key).glob("fetch-*"))
    prov.serve_run = None  # the right outputs appear: same run, no second submission
    out, result = go(job)
    assert prov.submits == 1 and (out / "a.bin").read_text() == result["run_id"] == records(state)[key]["run_id"]


def test_cached_outputs_of_a_different_run_are_not_reused(job):
    prov, _, _, state = job
    out, first = go(job)
    key = only_key(state)
    ledger.save(state, key, {**records(state)[key], "run_id": "newerrun0000"})  # record says: a newer run
    prov.serve_run = first["run_id"]
    with pytest.raises(ReconciliationRequired, match="stale"):
        go(job)
    assert prov.submits == 1 and prov.fetches == 2


def test_reconciled_job_gets_a_new_run_id_and_new_outputs(job):
    prov, _, _, state = job
    _, first = go(job)
    ledger.record_path(state, only_key(state)).unlink()
    out, second = go(job)
    assert first["run_id"] != second["run_id"] and (out / "a.bin").read_text() == second["run_id"]


def test_reattached_live_run_is_recorded_without_a_run_id(job):
    prov, _, _, state = job
    prov.reattach, prov.serve_run = True, "startedelsewhere"
    go(job)
    assert records(state)[only_key(state)]["run_id"] is None


@pytest.mark.parametrize("name", ["../../secret.png", "status.json", "missing.bin"])
def test_artifacts_outside_the_manifest_are_refused(job, name):
    prov = job[0]
    prov.artifact = name
    with pytest.raises(RemoteJobFailed, match="integrity"):
        go(job)


def test_training_checkpoints_of_two_runs_do_not_overwrite_each_other(job):
    prov, cfg, ws, state = job
    first = run_training(prov, cfg, ws, TrainingSpec("noop-test"), sleep=lambda s: None)
    ledger.record_path(state, only_key(state)).unlink()
    second = run_training(prov, cfg, ws, TrainingSpec("noop-test"), sleep=lambda s: None)
    assert first["checkpoint_dir"] != second["checkpoint_dir"]
    assert Path(first["files"][0]).read_text() != Path(second["files"][0]).read_text()


# ---- authorization: binding and expiry -------------------------------------------------------------------------
def need_key(job, **spec) -> str:
    with pytest.raises(AuthorizationRequired) as ei:
        go(job, **spec)
    return ei.value.hint.split(" authorize ")[1].split()[0]


def test_authorization_and_cache_are_bound_to_provider_settings(job):
    prov, _, _, state = job
    prov.consumes_gpu_quota, prov.settings = True, {"weights": "me/v1", "internet": False}
    ledger.authorize(state, need_key(job))
    go(job)
    go(job)  # cached
    assert prov.submits == 1
    prov.settings = {"weights": "me/v2", "internet": False}  # other weights: neither cached result nor old permission
    unused = need_key(job)
    ledger.authorize(state, unused)
    prov.settings = {"weights": "me/v2", "internet": True}  # a permission given for internet off does not cover on
    assert need_key(job) != unused and prov.submits == 1


def test_expired_authorization_starts_nothing_and_is_gone(job):
    prov, _, _, state = job
    prov.consumes_gpu_quota = True
    key = need_key(job)
    ledger.authorize(state, key, ttl_s=0)
    with pytest.raises(AuthorizationRequired, match="expired"):
        go(job)
    assert prov.submits == 0 and not ledger.grant_path(state, key).exists() and not records(state)


def test_authorization_does_not_expire_a_run_already_submitted(job):
    prov, _, _, state = job
    prov.consumes_gpu_quota = True
    ledger.authorize(state, need_key(job))
    prov.serve_run = "stale0000000"
    with pytest.raises(ReconciliationRequired):
        go(job)
    prov.serve_run = None
    go(job)  # re-attach and fetch need no authorization
    assert prov.submits == 1


# ---- concurrency -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("quota", [False, True])
def test_simultaneous_identical_requests_submit_once(job, quota):
    prov, _, _, state = job
    prov.consumes_gpu_quota = quota
    if quota:
        ledger.authorize(state, need_key(job))
    gate, done, errors = threading.Barrier(8), [], []
    real = prov.submit

    def slow(*a, **k):
        threading.Event().wait(0.1)
        return real(*a, **k)

    prov.submit = slow

    def worker():
        gate.wait()
        try:
            out, result = go(job)
            done.append((out / "a.bin").read_text() == result["run_id"])
        except (ReconciliationRequired, AuthorizationRequired) as e:
            errors.append(e)
        except BaseException as e:  # noqa: BLE001 - anything else is the bug
            errors.append(AssertionError(repr(e)))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert prov.submits == 1 and all(done) and len(done) + len(errors) == 8
    assert not [e for e in errors if isinstance(e, AssertionError)], errors


def test_simultaneous_reattach_downloads_do_not_corrupt_each_other(job):
    prov, _, _, state = job
    prov.serve_run = "stale0000000"
    with pytest.raises(ReconciliationRequired):
        go(job)
    prov.serve_run = None
    key = only_key(state)
    gate, real, results, errors = threading.Barrier(2), prov.fetch, [], []

    def together(handle, dest):
        gate.wait(10)
        real(handle, dest)

    prov.fetch = together
    # bypass the attach lock race: both processes are already past it and downloading
    real_lock = ledger.submission_lock
    mutex = threading.Lock()
    import astroforge_worker.remote.session as session

    class Serial:
        def __init__(self, *a):
            self.inner = real_lock(*a)

        def __enter__(self):
            mutex.acquire()
            self.inner.__enter__()

        def __exit__(self, *exc):
            self.inner.__exit__(*exc)
            mutex.release()

    session.submission_lock, saved = Serial, session.submission_lock

    def worker():
        try:
            out, result = go(job)
            results.append(result["run_id"])
        except BaseException as e:  # noqa: BLE001
            errors.append(e)

    try:
        threads = [threading.Thread(target=worker) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
    finally:
        session.submission_lock = saved
    assert not errors and len(results) == 2 and prov.submits == 1
    assert not list((state / key).glob("fetch-*"))


# ---- reconciliation --------------------------------------------------------------------------------------------
def test_late_outcome_cannot_overwrite_a_newer_run_or_revive_a_cleared_one(job):
    state = job[3]
    ledger.save(state, "abc", {"state": "submitted", "run_id": "run2"})
    ledger.commit(state, "abc", "run1", {"state": "failed"})
    assert ledger.load(state, "abc") == {"state": "submitted", "run_id": "run2"}
    ledger.commit(state, "abc", "run2", {"state": "fetched"})
    assert ledger.load(state, "abc")["state"] == "fetched"
    ledger.record_path(state, "abc").unlink()
    ledger.commit(state, "abc", "run2", {"state": "failed"})
    assert ledger.load(state, "abc") is None and not (state / "abc.lock").exists()


def test_outcome_is_not_written_while_another_process_holds_the_lock(job):
    state = job[3]
    ledger.save(state, "abc", {"state": "submitted", "run_id": "r"})
    with ledger.submission_lock(state, "abc"):
        ledger.commit(state, "abc", "r", {"state": "failed"})
    assert ledger.load(state, "abc")["state"] == "submitted"


# ---- real adapters ----------------------------------------------------------------------------------------------
def test_kaggle_binding_and_kernel_script_carry_the_run(tmp_path, monkeypatch):
    import subprocess

    from astroforge_worker.remote.providers.kaggle import KaggleProvider
    cfg = RemoteConfig(provider="kaggle", kaggle_username="me", kaggle_weights_dataset="me/w")
    scripts = []

    def cli(args):
        if args[:2] == ["kernels", "push"]:
            scripts.append((Path(args[3]) / "run.py").read_text())
        rc, text = (1, "404 Not Found") if args[:2] == ["kernels", "status"] else (0, "ready")
        return subprocess.CompletedProcess(args, rc, text, "")

    prov = KaggleProvider(cfg, runner=cli, sleep=lambda s: None)
    before = prov.binding()
    cfg.kaggle_weights_dataset = "me/other"
    assert prov.binding() != before
    bundle = tmp_path / "b"
    bundle.mkdir()
    (bundle / "job.json").write_text(json.dumps({"key": "k1", "run_id": "abc123def456"}))
    prov.submit(bundle, "inference", "k1", grant=ledger.Grant("k1"))
    assert 'RUN_ID = "abc123def456"' in scripts[0]
    compile(scripts[0], "run.py", "exec")


@pytest.mark.parametrize("recorded, code", [("run1", 0), ("run2", 1), (None, 1)])
def test_preflight_passes_only_for_the_recorded_run(tmp_path, capsys, recorded, code):
    from astroforge_worker.remote.preflight_cli import main as preflight

    class Prov:
        def preflight_handle(self):
            return {}

        def status(self, handle):
            return JobState(SUCCEEDED)

        def fetch(self, handle, dest):
            dest.mkdir(parents=True)
            (dest / "preflight.json").write_text(json.dumps({"result": "pass", "run_id": "run1"}))
            write_output_manifest(dest)

    cfg = RemoteConfig(state_dir=str(tmp_path / "state"))
    if recorded:
        ledger.save(Path(cfg.state_dir), "preflight", {"state": "submitted", "run_id": recorded})
    assert preflight(["fetch", "--out", str(tmp_path / "report")], cfg, Prov()) == code
    assert json.loads(capsys.readouterr().out)["run_verified"] is (code == 0)
