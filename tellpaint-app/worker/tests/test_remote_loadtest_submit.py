"""Task 15 mocked tests: Kaggle submit path for the FLUX.2 load test. No Kaggle CLI, no network, no GPU, no weights."""
import json
import subprocess
from pathlib import Path

import pytest

from tellpaint_worker.errors import AuthorizationRequired
from tellpaint_worker.remote.config import RemoteConfig
from tellpaint_worker.remote.ledger import Grant
from tellpaint_worker.remote.providers import kaggle as kg
from tellpaint_worker.remote.providers.kaggle import KaggleProvider


def spent(cli):
    """Anything that starts or uploads: read-only status calls are allowed, as in the preflight path."""
    return [c for c in cli.calls if c not in (["kernels", "status"], ["datasets", "status"])]


class FakeCli:
    def __init__(self, status=(1, "404 Not Found")):
        self.calls, self.status, self.meta, self.script, self.timeout = [], status, {}, "", None

    def __call__(self, args):
        self.calls.append(args[:2])
        rc, out = 0, ""
        if args[:2] == ["kernels", "status"]:
            rc, out = self.status
        elif args[:2] == ["datasets", "status"]:
            out = "ready"
        elif args[:2] == ["kernels", "push"]:
            d = Path(args[args.index("-p") + 1])
            self.meta = json.loads((d / "kernel-metadata.json").read_text())
            self.script, self.timeout = (d / "run.py").read_text(), args[args.index("-t") + 1]
        return subprocess.CompletedProcess(args, rc, out, "")


def cfg(**kw):
    base = dict(provider="kaggle", kaggle_username="me", kaggle_weights_dataset="me/af-flux2-klein-4b",
                kaggle_wheels_dataset="me/wheels", kaggle_enable_internet=True)
    return RemoteConfig(**{**base, **kw})


@pytest.fixture
def creds(monkeypatch):
    monkeypatch.setenv("KAGGLE_API_TOKEN", "supersecrettoken123")


def test_submit_without_grant_never_touches_the_cli(creds):
    cli = FakeCli()
    with pytest.raises(AuthorizationRequired):
        KaggleProvider(cfg(), runner=cli).submit_loadtest("run1")
    assert not spent(cli)


def test_missing_weights_setting_fails_before_grant_is_spent(creds):
    cli = FakeCli()
    grant = Grant(kg.LOADTEST_KEY)
    with pytest.raises(Exception, match="TELLPAINT_KAGGLE_WEIGHTS_DATASET"):
        KaggleProvider(cfg(kaggle_weights_dataset=""), runner=cli).submit_loadtest("run1", grant=grant)
    assert not spent(cli)


def test_approved_submit_is_private_offline_gpu_and_time_capped(creds):
    cli = FakeCli()
    res = KaggleProvider(cfg(), runner=cli).submit_loadtest("run1", grant=Grant(kg.LOADTEST_KEY))
    m = cli.meta
    assert res["reattached"] is False and res["kind"] == "loadtest"
    assert m["enable_internet"] is False and m["is_private"] is True and m["enable_gpu"] is True
    assert m["dataset_sources"] == ["me/af-loadtest", "me/af-flux2-klein-4b", "me/wheels"]
    assert cli.timeout == str(kg.LOADTEST_TIMEOUT_S)


def test_grant_is_single_use(creds):
    grant = Grant(kg.LOADTEST_KEY)
    KaggleProvider(cfg(), runner=FakeCli()).submit_loadtest("run1", grant=grant)
    with pytest.raises(AuthorizationRequired):
        KaggleProvider(cfg(), runner=FakeCli()).submit_loadtest("run2", grant=grant)


def test_live_run_is_reattached_not_duplicated(creds):
    cli = FakeCli(status=(0, "RUNNING"))
    res = KaggleProvider(cfg(), runner=cli).submit_loadtest("run1", grant=Grant(kg.LOADTEST_KEY))
    assert res["reattached"] is True
    assert cli.calls == [["kernels", "status"]]


def test_preflight_grant_does_not_authorize_loadtest(creds):
    cli = FakeCli()
    with pytest.raises(AuthorizationRequired):
        KaggleProvider(cfg(), runner=cli).submit_loadtest("run1", grant=Grant("preflight"))
    assert not spent(cli)


def test_generated_kernel_script_has_no_credentials_and_compiles(creds):
    cli = FakeCli()
    KaggleProvider(cfg(), runner=cli).submit_loadtest("run1", grant=Grant(kg.LOADTEST_KEY))
    assert "supersecrettoken123" not in cli.script + json.dumps(cli.meta)
    compile(cli.script, "run.py", "exec")
    assert "tellpaint-model-manifest.json" in cli.script and "HF_HUB_OFFLINE" in cli.script


def test_kernel_script_does_not_install_or_download(creds):
    cli = FakeCli()
    KaggleProvider(cfg(), runner=cli).submit_loadtest("run1", grant=Grant(kg.LOADTEST_KEY))
    # the only installer is the offline helper; no direct pip, no hub download, no URL
    assert "pip install" not in cli.script and "hf download" not in cli.script and "http" not in cli.script


def test_kernel_installs_only_from_the_attached_wheelhouse(creds):
    cli = FakeCli()
    KaggleProvider(cfg(), runner=cli).submit_loadtest("run1", grant=Grant(kg.LOADTEST_KEY))
    s = cli.script
    assert "wheelhouse-manifest.json" in s and "tellpaint_worker.remote.deps.kernel_setup" in s
    assert "--approve-gpu-quota" in s and "/kaggle/working/out" in s


def test_kernel_keeps_going_when_offline_install_fails(creds):
    cli = FakeCli()
    KaggleProvider(cfg(), runner=cli).submit_loadtest("run1", grant=Grant(kg.LOADTEST_KEY))
    # a failed install must not abort the run: the load test's dependency check writes it into the report
    assert "if r0.returncode == 0:" in cli.script and "raise SystemExit" in cli.script
    compile(cli.script, "run.py", "exec")
