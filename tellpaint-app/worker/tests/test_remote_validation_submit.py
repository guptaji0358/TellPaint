"""Host side of the GPU validation with a fake kaggle CLI: authorization, offline kernel, recovery, fetch, waiting."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import validation_fakes as f
from tellpaint_worker.remote import validation_cli, weights
from tellpaint_worker.remote import validation_report as vr
from tellpaint_worker.remote.bundle import write_output_manifest
from tellpaint_worker.remote.config import RemoteConfig
from tellpaint_worker.remote.providers.kaggle import KaggleProvider
from test_remote_preflight import FakeCli

APPROVE = "--approve-gpu-quota"


@pytest.fixture(autouse=True)
def creds(monkeypatch):
    monkeypatch.setenv("KAGGLE_API_TOKEN", "supersecrettoken123")


@pytest.fixture(autouse=True)
def metadata_ok(monkeypatch):
    """The Task 13 metadata gate has its own tests; here only its verdict matters."""
    verdict = {"metadata_valid": True, "blockers": []}
    monkeypatch.setattr(validation_cli, "inspect_weights", lambda prov: verdict)
    return verdict


def cfg(tmp_path, **kw):
    return RemoteConfig(**{"provider": "kaggle", "kaggle_username": "me", "kaggle_wheels_dataset": "me/wheels",
                           "kaggle_weights_dataset": "me/weights", "kaggle_enable_internet": True,
                           "state_dir": str(tmp_path / "state"), **kw})


def call(args, c, cli, **kw):
    return validation_cli.main(args, c, KaggleProvider(c, runner=cli), **kw)


def test_nothing_starts_without_explicit_approval(tmp_path, capsys):
    cli, c = FakeCli(), cfg(tmp_path)
    assert call(["plan"], c, cli) == 0 and call(["submit"], c, cli) == 2
    with pytest.raises(SystemExit):
        call(["submit", "--approve"], c, cli)  # an abbreviated flag is not approval
    assert cli.calls == [] and "supersecrettoken123" not in capsys.readouterr().out


def test_approved_submit_is_private_offline_and_time_capped(tmp_path):
    cli, c = FakeCli(), cfg(tmp_path)
    assert call(["submit", APPROVE, "--timeout-s", "600"], c, cli) == 0
    m = cli.meta
    assert m["enable_internet"] is False and m["is_private"] is True and m["enable_gpu"] is True
    assert m["dataset_sources"] == ["me/af-validation", "me/weights", "me/wheels"] and cli.timeout == "900"
    assert '"--timeout-s", "600"' in cli.script and "supersecrettoken123" not in cli.script
    rec = json.loads((tmp_path / "state" / "validation.json").read_text())
    assert rec["state"] == "submitted" and rec["run_id"] in cli.script


@pytest.mark.parametrize("change", [{"kaggle_weights_dataset": ""}, {"kaggle_wheels_dataset": ""},
                                    {"kaggle_accelerator": 'T4"; import os #'}])
def test_incomplete_or_unsafe_configuration_starts_nothing(tmp_path, change):
    cli = FakeCli()
    assert call(["submit", APPROVE], cfg(tmp_path, **change), cli) == 1 and cli.calls == []


def test_bad_dataset_metadata_starts_nothing(tmp_path, metadata_ok):
    metadata_ok.update(metadata_valid=False, blockers=["private: PUBLIC"])
    cli = FakeCli()
    assert call(["submit", APPROVE], cfg(tmp_path), cli) == 1 and cli.calls == []


def test_ambiguous_push_blocks_further_submissions(tmp_path, capsys):
    """No silent retry: after a push of unknown outcome the user must reconcile."""
    class Broken(FakeCli):
        def __call__(self, args):
            res = super().__call__(args)
            if args[:2] == ["kernels", "push"]:
                return subprocess.CompletedProcess(args, 1, "connection reset", "")
            return res

    cli, c = Broken(), cfg(tmp_path)
    assert call(["submit", APPROVE], c, cli) == 1
    assert cli.calls.count(["kernels", "push"]) == 1
    capsys.readouterr()
    again = FakeCli()
    assert call(["submit", APPROVE], c, again) == 1 and again.calls == []
    assert "reconcil" in capsys.readouterr().out


def test_live_run_is_not_duplicated(tmp_path):
    cli = FakeCli(status=(0, "RUNNING"))
    assert call(["submit", APPROVE], cfg(tmp_path), cli) == 0 and cli.calls == [["kernels", "status"]]


def test_wait_is_bounded(tmp_path):
    cli, naps = FakeCli(status=(0, "RUNNING")), []
    assert call(["wait", "--wait-s", "0"], cfg(tmp_path), cli, sleep=naps.append) == 3
    prov = KaggleProvider(cfg(tmp_path), runner=cli)
    ticks = iter(range(0, 1000, 10))
    done = validation_cli.wait(prov, prov.check_handle("validation"), 30, 10, 5, sleep=naps.append,
                               clock=lambda: next(ticks), say=lambda s: None)
    assert done is None and 0 < len(naps) <= 3 and ["kernels", "push"] not in cli.calls


class Outputs(FakeCli):
    """`kernels output` serves a prepared folder."""

    def __init__(self, folder: Path):
        super().__init__(status=(0, "complete"))
        self.folder = folder

    def __call__(self, args):
        if args[:2] == ["kernels", "output"]:
            dest = Path(args[args.index("-p") + 1])
            shutil.copytree(self.folder, dest / "out")
            (dest / "af-validation.log").write_text("kernel log")
            return subprocess.CompletedProcess(args, 0, "", "")
        return super().__call__(args)


def remote_outputs(tmp_path, monkeypatch, edit=lambda rep: None) -> Path:
    pin = f.make_pin()
    monkeypatch.setattr(weights.core, "load_pin", lambda path=None: pin)
    rep = f.run(f.make_dataset(tmp_path, pin).parent, pin, run_id="r1")
    edit(rep)
    out = tmp_path / "remote-out"
    out.mkdir()
    (out / vr.REPORT_JSON).write_text(json.dumps(rep))
    (out / vr.REPORT_TXT).write_text(vr.render_text(rep))
    write_output_manifest(out)
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "validation.json").write_text(json.dumps({"state": "submitted", "run_id": "r1"}))
    return out


def fetch(tmp_path, out, capsys):
    capsys.readouterr()
    code = call(["fetch", "--out", str(tmp_path / "got")], cfg(tmp_path), Outputs(out))
    return code, json.loads(capsys.readouterr().out)


def test_fetch_verifies_hashes_against_the_local_pin(tmp_path, monkeypatch, capsys):
    code, said = fetch(tmp_path, remote_outputs(tmp_path, monkeypatch), capsys)
    assert code == 0 and said["accepted"] and said["run_verified"]
    assert said["host_hash_verification"]["files_matching_local_pin"] == 20
    assert said["milestones"]["inference_readiness"] == "not_performed" and "kaggle-af-validation.log" in said["logs"]


@pytest.mark.parametrize("edit", [
    lambda r: r["files"][0].update(sha256="0" * 64),        # claims passed with a hash the pin does not know
    lambda r: r["files"].pop(),
    lambda r: r["dataset"].update(revision="0" * 40),
    lambda r: r.update(run_id="older-run"),
    lambda r: r.update(exit_code=1, overall_status="failed"),
])
def test_fetch_rejects_inconsistent_or_failed_reports(tmp_path, monkeypatch, capsys, edit):
    code, said = fetch(tmp_path, remote_outputs(tmp_path, monkeypatch, edit), capsys)
    assert code == 1 and said["accepted"] is False


def test_fetch_without_a_report_is_not_performed(tmp_path, monkeypatch, capsys):
    empty = tmp_path / "empty"
    empty.mkdir()
    code, said = fetch(tmp_path, empty, capsys)
    assert code == 1 and said["overall_status"] == "not_performed"


def test_generated_kernel_script_runs_locally(tmp_path):
    """Run exactly what would be pushed, with /kaggle redirected: no GPU and no wheels, so a structured failure."""
    root, work = tmp_path / "input", tmp_path / "working"
    cli, c = FakeCli(keep=root / "af-validation-ds"), cfg(tmp_path)
    assert call(["submit", APPROVE, "--timeout-s", "300"], c, cli) == 0
    script = (cli.script.replace('ROOT = "/kaggle/input"', f"ROOT = {str(root)!r}")
              .replace("/kaggle/working", work.as_posix()).replace("/tmp/tp_site", (work / "site").as_posix())
              .replace('"--run-id", RUN_ID', f'"--run-id", RUN_ID, "--root", {str(root)!r}'))
    (tmp_path / "run.py").write_text(script)
    p = subprocess.run([sys.executable, str(tmp_path / "run.py")], capture_output=True, text=True, timeout=300)
    assert p.returncode == 0 and "validator exit code: 1" in p.stdout, p.stderr
    rep = json.loads((work / "out" / vr.REPORT_JSON).read_text())
    assert rep["exit_code"] == 1 and rep["complete"] is True
    ids = {b.split(":")[0] for b in rep["blockers"]}
    assert {"offline_install", "dataset_located"} <= ids and rep["milestones"]["inference_readiness"] == "not_performed"
