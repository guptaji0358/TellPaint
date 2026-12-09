"""Task 15 CLI integration tests: loadtest plan|submit|status with the single-use grant. Fake Kaggle runner only."""
import json
import subprocess
from pathlib import Path

import pytest

from tellpaint_worker.remote import __main__ as remote_main
from tellpaint_worker.remote import ledger
from tellpaint_worker.remote import loadtest_cli
from tellpaint_worker.remote.config import RemoteConfig
from tellpaint_worker.remote.providers import kaggle as kg

KEY = kg.LOADTEST_KEY


class FakeCli:
    def __init__(self, status=(1, "404 Not Found")):
        self.calls, self.status, self.meta, self.script = [], status, {}, ""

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
            self.script = (d / "run.py").read_text()
        return subprocess.CompletedProcess(args, rc, out, "")

    def pushes(self):
        return [c for c in self.calls if c == ["kernels", "push"]]


@pytest.fixture
def setup(monkeypatch, tmp_path):
    monkeypatch.setenv("KAGGLE_API_TOKEN", "supersecrettoken123")
    state = tmp_path / "state"
    cfg = RemoteConfig(provider="kaggle", kaggle_username="me", kaggle_weights_dataset="me/af-flux2-klein-4b",
                       kaggle_wheels_dataset="me/wheels", state_dir=str(state))
    cli = FakeCli()
    prov = kg.KaggleProvider(cfg, runner=cli)
    return cfg, cli, prov, state


def run(args, cfg, prov, capsys):
    rc = loadtest_cli.main(args, cfg, provider=prov)
    return rc, capsys.readouterr().out


def test_plan_makes_no_kaggle_call(setup, capsys):
    cfg, cli, prov, state = setup
    rc, out = run(["plan"], cfg, prov, capsys)
    assert rc == 0 and cli.calls == []
    assert json.loads(out)["kernel"]["dataset_sources"][1] == "me/af-flux2-klein-4b"


def test_submit_without_flag_refused_with_zero_calls(setup, capsys):
    cfg, cli, prov, state = setup
    rc, out = run(["submit"], cfg, prov, capsys)
    assert rc == 2 and cli.calls == [] and json.loads(out)["started"] is False


def test_flag_without_fresh_grant_refused_and_nothing_pushed(setup, capsys):
    cfg, cli, prov, state = setup
    rc, out = run(["submit", "--approve-gpu-quota"], cfg, prov, capsys)
    assert rc == 1 and cli.pushes() == []
    assert "authorize" in out  # the error tells the user how to create the one grant


def test_authorize_then_submit_pushes_once_and_consumes_grant(setup, capsys):
    cfg, cli, prov, state = setup
    ledger.authorize(state, KEY)
    rc, out = run(["submit", "--approve-gpu-quota"], cfg, prov, capsys)
    assert rc == 0 and len(cli.pushes()) == 1
    assert cli.meta["enable_internet"] is False and cli.meta["enable_gpu"] is True
    assert cli.meta["dataset_sources"][0] == "me/af-loadtest"
    assert not ledger.grant_path(state, KEY).exists()  # single use: gone after the push
    assert ledger.load(state, KEY)["state"] == "submitted"
    assert "supersecrettoken123" not in out + cli.script + json.dumps(cli.meta)


def test_second_submit_needs_a_new_grant(setup, capsys):
    cfg, cli, prov, state = setup
    ledger.authorize(state, KEY)
    assert run(["submit", "--approve-gpu-quota"], cfg, prov, capsys)[0] == 0
    cli2 = FakeCli(status=(1, "404 Not Found"))
    prov2 = kg.KaggleProvider(cfg, runner=cli2)
    rc, _ = run(["submit", "--approve-gpu-quota"], cfg, prov2, capsys)
    assert rc == 1 and cli2.pushes() == []  # the first grant was spent; no reuse


def test_preflight_grant_does_not_authorize_loadtest(setup, capsys):
    cfg, cli, prov, state = setup
    ledger.authorize(state, "preflight")
    rc, _ = run(["submit", "--approve-gpu-quota"], cfg, prov, capsys)
    assert rc == 1 and cli.pushes() == []
    assert ledger.grant_path(state, "preflight").exists()  # another job's grant is untouched


def test_expired_grant_refused(setup, capsys, monkeypatch):
    cfg, cli, prov, state = setup
    ledger.authorize(state, KEY, ttl_s=-1)
    rc, _ = run(["submit", "--approve-gpu-quota"], cfg, prov, capsys)
    assert rc == 1 and cli.pushes() == []


def test_live_run_is_reattached_and_not_duplicated(setup, capsys):
    cfg, cli, prov, state = setup
    cli.status = (0, "RUNNING")
    ledger.authorize(state, KEY)
    rc, out = run(["submit", "--approve-gpu-quota"], cfg, prov, capsys)
    assert rc == 0 and cli.pushes() == []
    assert json.loads(out)["started"] is False


def test_status_reads_only(setup, capsys):
    cfg, cli, prov, state = setup
    cli.status = (0, "RUNNING")
    rc, _ = run(["status"], cfg, prov, capsys)
    assert rc == 0 and cli.calls and all(c[:2] == ["kernels", "status"] for c in cli.calls)


def test_status_with_no_kernel_reports_cleanly_not_a_crash(setup, capsys):
    cfg, cli, prov, state = setup  # default fake answer is 404
    rc, out = run(["status"], cfg, prov, capsys)
    assert rc == 1 and json.loads(out)["state"] == "no_kernel" and cli.pushes() == []


def test_dispatch_through_remote_main(setup, capsys, monkeypatch):
    cfg, cli, prov, state = setup
    monkeypatch.setattr(remote_main, "load_config", lambda: cfg)
    monkeypatch.setattr(loadtest_cli, "KaggleProvider", lambda c: prov)
    rc = remote_main.main(["python", "loadtest", "submit"])
    assert rc == 2 and cli.pushes() == []
