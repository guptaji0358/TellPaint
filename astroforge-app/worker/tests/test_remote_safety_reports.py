"""Task 09 regressions: redaction, preflight ledger, thresholds, timeouts and incomplete reports. No network or GPU."""
import json
import subprocess
from pathlib import Path

import pytest

from astroforge_worker.remote import ledger, preflight as pf, preflight_cli
from astroforge_worker.remote.config import RemoteConfig, redact

from test_remote_preflight import DEPS, FakeCli, IMPORTS, MODEL, fake_probe, run


@pytest.mark.parametrize("text,secret", [
    ("Authorization: Bearer abcDEF123456.ghij-kl", "abcDEF123456.ghij-kl"),
    ("{'Authorization': 'Bearer abcDEF123456ghij'}", "abcDEF123456ghij"),
    ("sent bearer abcDEF123456ghij to server", "abcDEF123456ghij"),
    ("Authorization: Basic dXNlcjpwYXNzd29yZA==", "dXNlcjpwYXNzd29yZA"),
    ("token KGAT_0123456789abcdef0123456789abcdef rejected", "0123456789abcdef"),
    ('{"access_token": "ya29.a0AfH6SMBxxxxyyyy", "refresh_token": "1//0gAbCdEfGhIj"}', "1//0gAbCdEfGhIj"),
    ('{"access_token": "ya29.a0AfH6SMBxxxxyyyy"}', "a0AfH6SMB"),
    ("refresh_token=rt-ABCDEF123456&x=1", "rt-ABCDEF123456"),
    ("client_secret: GOCSPX-abcdef123456", "abcdef123456"),
    ("KAGGLE_API_TOKEN=abcdef0123456789", "abcdef0123456789"),
    ("id eyJhbGciOiJI.eyJzdWIiOiIx.SflKxwRJSMeK", "eyJzdWIiOiIx"),
    ("GET https://s/f?X-Goog-Signature=0a1b2c3d4e5f&y=2", "0a1b2c3d4e5f"),
    ("proxy http://bob:hunter2pass@proxy:80 failed", "hunter2pass"),
    ("Set-Cookie: sessionabcdef123", "sessionabcdef123"),
])
def test_token_shapes_are_redacted(text, secret):
    assert secret not in redact(text) and "***" in redact(text)


def test_cached_oauth_credential_values_are_redacted_wherever_they_appear():
    d = Path.home() / ".kaggle"  # isolated by conftest
    d.mkdir()
    (d / "credentials.json").write_text(json.dumps({"username": "mekaggler", "nested": {"opaque": "Zq9-opaque-value-123"}}))
    out = redact("mekaggler/af-1 failed: Zq9-opaque-value-123")
    assert "Zq9-opaque" not in out and "mekaggler/af-1" in out


def test_ordinary_text_survives():
    for text in ("me/af-preflight has status \"KernelWorkerStatus.RUNNING\"", "remote job 0123456789abcdef0123 submitted",
                 "429 Too Many Requests", "tokenizer/tokenizer_config.json missing"):
        assert redact(text) == text


# ---- preflight submission ledger -------------------------------------------------------------------------------
@pytest.fixture
def pre(tmp_path, monkeypatch):
    monkeypatch.setenv("KAGGLE_API_TOKEN", "supersecrettoken123")
    cfg = RemoteConfig(provider="kaggle", kaggle_username="me", kaggle_wheels_dataset="me/wh", state_dir=str(tmp_path / "s"))
    cli = FakeCli()
    from astroforge_worker.remote.providers.kaggle import KaggleProvider
    prov = KaggleProvider(cfg, runner=cli, sleep=lambda s: None)
    return cli, cfg, prov, lambda *a: preflight_cli.main(list(a), cfg, prov)


def pushes(cli):
    return cli.calls.count(["kernels", "push"])


SUBMIT = ("submit", "--approve-gpu-quota")


def test_preflight_unknown_status_refuses_to_submit(pre, capsys):
    cli, _, _, main = pre
    cli.status = (0, "SOMETHING_ELSE")
    assert main(*SUBMIT) == 1 and pushes(cli) == 0
    assert "reconciliation_required" in capsys.readouterr().out
    assert main("plan") == 0 and main("status") == 0 and pushes(cli) == 0


def test_repeated_preflight_submit_does_not_push_over_a_vanished_run(pre, capsys):
    cli, _, _, main = pre
    assert main(*SUBMIT) == 0 and pushes(cli) == 1
    assert main(*SUBMIT) == 1 and pushes(cli) == 1  # Kaggle says 404 right after a submit: fail closed
    cli.status = (0, "RUNNING")
    assert main(*SUBMIT) == 0 and pushes(cli) == 1  # re-attach


def test_preflight_ambiguous_push_blocks_the_next_submit(pre, capsys):
    cli, cfg, prov, main = pre
    real = prov._run

    def flaky(args):
        if args[:2] == ["kernels", "push"]:
            cli.calls.append(args[:2])
            return subprocess.CompletedProcess(args, 1, "", "connection reset Bearer abcDEF123456ghij")
        return real(args)
    prov._run = flaky
    assert main(*SUBMIT) == 1
    prov._run = real
    assert main(*SUBMIT) == 1 and pushes(cli) == 1
    out = capsys.readouterr().out
    assert "abcDEF123456ghij" not in out and "reconcile clear preflight" in out
    assert ledger.load(Path(cfg.state_dir), "preflight")["state"] == "submitting"


# ---- measured vs configured, timeouts, incomplete reports ------------------------------------------------------
def test_report_separates_measurements_from_thresholds(tmp_path):
    rep = run(tmp_path)
    checks = {c["id"]: c for c in rep["checks"]}
    assert checks["python"]["basis"] == "measured" and "configured" in checks["vram"]["basis"]
    assert rep["thresholds"]["source"] == "configuration, not measurement" and rep["assumptions"]
    strict = pf.collect(tmp_path, tmp_path / "site", probe=fake_probe(), min_vram=100,
                        smoke=lambda e: {"ok": True, "events": []}, install=lambda r, s: dict(DEPS))
    assert strict["result"] == "blocked" and strict["thresholds"]["min_vram_gib"] == 100


def test_configured_thresholds_reach_the_kernel_script(pre):
    cli, cfg, _, main = pre
    cfg.preflight_min_vram_gib = 15.5
    assert main(*SUBMIT) == 0 and '"--min-vram-gib", "15.5"' in cli.script


def test_time_budget_exhaustion_gives_incomplete_report_with_earlier_results(tmp_path):
    now, saved = [0.0], []

    def probe(name, env):
        now[0] += 400
        return fake_probe()(name, env)
    rep = pf.collect(tmp_path, tmp_path / "site", probe=probe, smoke=lambda e: pytest.fail("ran after the budget"),
                     install=lambda r, s: dict(DEPS), budget_s=750, clock=lambda: now[0], save=saved.append)
    assert rep["result"] == "incomplete" and rep["timed_out"]
    assert {c["id"]: c["status"] for c in rep["checks"]}["vram"] == "PASS"
    assert all(s["result"] == "incomplete" and s["stopped_during"] for s in saved)


def test_probe_timeout_is_incomplete_not_pass(tmp_path):
    timeout = {"probe_error": "model probe timed out after 300s", "timed_out": True}
    rep = run(tmp_path, fake_probe(model=timeout, imports=IMPORTS))
    assert rep["result"] == "incomplete" and rep["timed_out"] == ["model"]


def _main(tmp_path, monkeypatch, collect):
    monkeypatch.setattr(pf, "collect", collect)
    out = tmp_path / "out"
    return out, lambda: pf.main(["preflight", str(out), str(tmp_path / "site"), "--run-id", "r9"])


def test_killed_session_leaves_a_partial_report(tmp_path, monkeypatch):
    real = pf.collect

    def collect(root, site, **kw):
        def install(r, s):
            raise KeyboardInterrupt  # stands in for the platform stopping the process mid-step
        return real(root, site, probe=fake_probe(), install=install, **kw)
    out, call = _main(tmp_path, monkeypatch, collect)
    with pytest.raises(KeyboardInterrupt):
        call()
    rep = json.loads((out / "preflight.json").read_text())
    assert rep["result"] == "incomplete" and rep["stopped_during"] == "offline_install" and rep["run_id"] == "r9"
    assert any(c["id"] == "vram" for c in rep["checks"]) and not (out / "status.json").exists()


def test_crash_is_reported_and_redacted(tmp_path, monkeypatch):
    def collect(root, site, **kw):
        raise RuntimeError("boom Bearer abcDEF123456ghij")
    out, call = _main(tmp_path, monkeypatch, collect)
    assert call() == 0
    text = (out / "preflight.json").read_text()
    assert "boom" in text and "abcDEF123456ghij" not in text and json.loads(text)["result"] == "incomplete"
    assert json.loads((out / "status.json").read_text())["state"] == "failed"


@pytest.mark.parametrize("files,expected", [({}, "no preflight.json"), ({"preflight.json": "{trunc"}, "truncated"),
                                            ({"preflight.json": json.dumps({"result": "incomplete", "run_id": "r1",
                                                                            "stopped_during": "imports"})}, "imports")])
def test_fetch_of_incomplete_run_is_informative(pre, tmp_path, capsys, files, expected):
    cli, _, prov, main = pre
    cli.status = (0, "ERROR")

    def fetch(handle, dest):
        dest.mkdir(parents=True)
        for name, text in files.items():
            (dest / name).write_text(text)
    prov.fetch = fetch
    assert main("fetch", "--out", str(tmp_path / "rep")) == 1
    out = capsys.readouterr().out
    assert expected in out and "incomplete" in out and pushes(cli) == 0


def test_fetch_while_running_downloads_nothing(pre, tmp_path):
    cli, _, prov, main = pre
    cli.status = (0, "RUNNING")
    prov.fetch = lambda *a: pytest.fail("fetched a running kernel")
    assert main("fetch", "--out", str(tmp_path / "rep")) == 1 and pushes(cli) == 0
