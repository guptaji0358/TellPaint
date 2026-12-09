"""Remote and kernel-side checks of the model dataset, with a mocked Kaggle CLI. Nothing leaves this machine."""
import json
import subprocess
from pathlib import Path

import pytest

from tellpaint_worker.remote import preflight as pf
from tellpaint_worker.remote import preflight_cli, preflight_probes
from tellpaint_worker.remote.config import RemoteConfig
from tellpaint_worker.remote.providers.kaggle import KaggleProvider
from tellpaint_worker.remote.weights import core, remote_check

from test_remote_preflight import fake_probe
from test_remote_weights import dataset, make_pin, pin, source  # noqa: F401 - fixtures

REF = "robinlab/af-flux2-klein-4b"


class WeightsCli:
    """Answers the read-only dataset commands from a local prepared folder."""

    def __init__(self, ds: Path, status=(0, "ready"), private=True, listing=None, fail: dict | None = None,
                 info: dict | None = None):
        self.ds, self.status, self.private, self.calls, self.fail = ds, status, private, [], fail or {}
        self.info = info or {}
        self.listing = listing if listing is not None else {
            f: (ds / f).stat().st_size for f in core.list_files(ds) if f != core.DATASET_METADATA}

    def __call__(self, args):
        cmd = " ".join(args[:2])
        self.calls.append(cmd)
        rc, out = 0, ""
        if cmd in self.fail:
            rc, out = self.fail[cmd]
        elif cmd == "datasets status":
            rc, out = self.status
        elif cmd == "datasets metadata":
            dest = Path(args[args.index("-p") + 1])
            dest.mkdir(parents=True)
            # shape written by Kaggle CLI 2.2.5, observed on a real private dataset
            info = {"datasetId": 1, "datasetSlug": "af-flux2-klein-4b", "ownerUser": "robinlab", "isPrivate": self.private,
                    "title": "af-flux2-klein-4b", "licenses": [{"name": "apache-2.0"}], **self.info}
            body = {"info": {k: v for k, v in info.items() if v is not None}}
            (dest / core.DATASET_METADATA).write_text(json.dumps(body))
        elif cmd == "datasets files":
            out = "name,size,creationDate\n" + "\n".join(f"{n},{s},2026-12-07 14:56:17.708000" for n, s in self.listing.items())
        elif cmd == "datasets download":
            name = args[args.index("-f") + 1]
            assert name == core.DATASET_MANIFEST, "only the manifest may ever be downloaded"
            dest = Path(args[args.index("-p") + 1])
            dest.mkdir(parents=True)
            (dest / name).write_bytes((self.ds / name).read_bytes())
        else:
            raise AssertionError(f"unexpected kaggle command: {cmd}")
        return subprocess.CompletedProcess(args, rc, out, "")


@pytest.fixture(autouse=True)
def creds(monkeypatch):
    monkeypatch.setenv("KAGGLE_API_TOKEN", "supersecrettoken123")


def cfg(**kw):
    return RemoteConfig(**{"provider": "kaggle", "kaggle_username": "robinlab", "kaggle_weights_dataset": REF,
                           "kaggle_wheels_dataset": "robinlab/af-flux2-wheels", **kw})


def inspect(cli, pin, **kw):
    return remote_check.inspect(KaggleProvider(cfg(**kw), runner=cli), pin)


def status_of(res):
    return {c["id"]: c["status"] for c in res["checks"]}


def test_complete_remote_dataset_is_metadata_ok_but_never_ready(dataset, pin):  # noqa: F811
    cli = WeightsCli(dataset)
    res = inspect(cli, pin)
    assert res["result"] == "metadata_ok" and res["blockers"] == []
    assert res["model_ready"] is False and res["content_verified"] is False and res["gpu_job_started"] is False
    assert set(status_of(res).values()) == {"PASS"}
    assert not any(c.startswith("kernels") for c in cli.calls)


@pytest.mark.parametrize("status", [(1, "404 Not Found"), (1, "403 Forbidden"), (1, "Permission 'datasets.get' was denied"),
                                    (1, "401 Unauthorized"), (1, "connection reset")])
def test_unavailable_or_forbidden_dataset_fails_closed(dataset, pin, status):  # noqa: F811
    res = inspect(WeightsCli(dataset, status=status), pin)
    s = status_of(res)
    assert res["result"] == "failed" and s["access"] == "FAIL" and s["manifest"] == s["files_match"] == "SKIP"
    assert "supersecrettoken123" not in json.dumps(res)


def test_dataset_still_processing_fails(dataset, pin):  # noqa: F811
    assert status_of(inspect(WeightsCli(dataset, status=(0, "running")), pin))["access"] == "FAIL"


def test_public_or_unknown_privacy_fails_closed(dataset, pin):  # noqa: F811
    res = inspect(WeightsCli(dataset, private=False), pin)
    assert res["result"] == "failed" and status_of(res)["private"] == "FAIL"
    res = inspect(WeightsCli(dataset, private=None), pin)
    assert res["result"] == "failed" and status_of(res)["private"] == "FAIL"


@pytest.mark.parametrize("edit,word", [
    (lambda f: f.pop("vae/diffusion_pytorch_model.safetensors"), "MISSING [vae]"),
    (lambda f: f.pop("tokenizer/tokenizer.json"), "MISSING [tokenizer]"),
    (lambda f: f.update({"vae/config.json": 1}), "INCOMPLETE or CORRUPT vae/config.json"),
    (lambda f: f.update({"extra.bin": 3}), "UNEXPECTED file: extra.bin"),
])
def test_remote_listing_problems(dataset, pin, edit, word):  # noqa: F811
    cli = WeightsCli(dataset)
    edit(cli.listing)
    res = inspect(cli, pin)
    assert res["result"] == "failed" and any(word in b for b in res["blockers"])


def test_remote_wrong_revision_manifest_fails(dataset, pin):  # noqa: F811
    p = dataset / core.DATASET_MANIFEST
    doc = json.loads(p.read_text())
    doc["revision"] = "0" * 40
    p.write_bytes(core.dump_manifest(doc))
    res = inspect(WeightsCli(dataset), pin)
    assert res["result"] == "failed" and any("WRONG REVISION" in b for b in res["blockers"])


def test_dataset_without_manifest_or_with_odd_listing_fails(dataset, pin):  # noqa: F811
    cli = WeightsCli(dataset)
    cli.listing.pop(core.DATASET_MANIFEST)
    assert status_of(inspect(cli, pin))["manifest"] == "FAIL"
    odd = WeightsCli(dataset, fail={"datasets files": (0, "Next Page Token = abc\nname,size,creationDate")})
    assert status_of(inspect(odd, pin))["file_list"] == "FAIL"
    human = WeightsCli(dataset, fail={"datasets files": (0, "name,size,creationDate\na,7GB,2026")})
    assert status_of(inspect(human, pin))["file_list"] == "FAIL"


@pytest.mark.parametrize("ref", ["", "bad ref", "robinlab/af-flux2-wheels"])
def test_invalid_configuration_makes_no_cli_call(dataset, pin, ref):  # noqa: F811
    cli = WeightsCli(dataset)
    res = inspect(cli, pin, kaggle_weights_dataset=ref)
    assert status_of(res)["config"] == "FAIL" and cli.calls == []


def test_preflight_dataset_command_reports_each_check(dataset, capsys):  # noqa: F811
    """Against the REAL pin a synthetic dataset must fail, and nothing may be pushed."""
    cli = WeightsCli(dataset)
    assert preflight_cli.main(["dataset"], cfg(), KaggleProvider(cfg(), runner=cli)) == 1
    said = json.loads(capsys.readouterr().out)
    assert [c["id"] for c in said["checks"]] == list(remote_check.CHECKS)
    assert said["result"] == "failed" and said["model_ready"] is False
    assert all(c.startswith("datasets ") for c in cli.calls)


def test_plan_refuses_the_wheel_dataset_as_weights(capsys):
    bad = cfg(kaggle_weights_dataset="robinlab/af-flux2-wheels")
    assert preflight_cli.main(["plan"], bad, KaggleProvider(bad, runner=lambda a: pytest.fail("no CLI"))) == 1
    assert json.loads(capsys.readouterr().out)["ready_to_submit"] is False


# -- kernel side ------------------------------------------------------------------------------------------------

def collect(root: Path, pin: dict, monkeypatch):
    """The real kernel report with the real dataset check (in-process, tiny pin); hardware and imports are faked."""
    monkeypatch.setattr(core, "load_pin", lambda path=None: pin)
    fakes = fake_probe()

    def probe(name, env):
        if name != "weights":
            return fakes(name, env)
        monkeypatch.setenv("TELLPAINT_FLUX2_KLEIN_DIR", env["TELLPAINT_FLUX2_KLEIN_DIR"])
        return preflight_probes.weights()

    return pf.collect(root, root / "no-site", probe=probe, smoke=lambda env: {"ok": True, "events": []},
                      install=lambda r, s: {"installed": [], "already_in_image": 0})


def test_kernel_passes_only_a_verified_dataset(dataset, pin, monkeypatch):  # noqa: F811
    rep = collect(dataset, pin, monkeypatch)
    assert rep["result"] == "pass", rep["blockers"]
    assert rep["model_dataset"]["revision"] == pin["revision"] and rep["weights_loaded"] is False


def test_kernel_blocks_a_corrupt_dataset(dataset, pin, monkeypatch):  # noqa: F811
    victim = dataset / "transformer" / "config.json"
    data = victim.read_bytes()
    victim.unlink()
    victim.write_bytes(data[::-1])
    rep = collect(dataset, pin, monkeypatch)
    assert rep["result"] == "blocked" and any(b.startswith("weights_integrity") for b in rep["blockers"])


def test_kernel_blocks_a_complete_snapshot_without_manifest(dataset, pin, monkeypatch):  # noqa: F811
    (dataset / core.DATASET_MANIFEST).unlink()
    rep = collect(dataset, pin, monkeypatch)
    assert rep["result"] == "blocked" and any(b.startswith("weights_manifest") for b in rep["blockers"])


def test_kernel_reports_an_upload_that_lost_model_index(dataset, pin, monkeypatch):  # noqa: F811
    (dataset / "model_index.json").unlink()
    rep = collect(dataset, pin, monkeypatch)
    assert any(b.startswith("weights_files_present") for b in rep["blockers"])


def test_kernel_dataset_check_timeout_is_not_a_pass(dataset):  # noqa: F811
    fakes = fake_probe(weights={"probe_error": "weights probe timed out after 300s", "timed_out": True})
    rep = pf.collect(dataset, dataset / "no-site", probe=fakes, smoke=lambda env: {"ok": True, "events": []},
                     install=lambda r, s: {"installed": [], "already_in_image": 0})
    assert rep["result"] == "incomplete" and any(b.startswith("weights_dataset") for b in rep["blockers"])


def test_weights_probe_runs_as_a_real_child_process(dataset):  # noqa: F811
    """Real pin, synthetic files: proves the module imports in a child process and fails closed."""
    res = pf.run_probe("weights", pf._env(None, str(dataset)), timeout=120)
    assert res["ok"] is False and res["repo_id"] == make_pin()["repo_id"]


def test_file_list_with_windows_blank_lines_is_read_completely():
    text = "name,size,creationDate\n\nmodel_index.json,446,2026-12-08\n\nvae/config.json,821,2026-12-08"
    assert remote_check.parse_listing(text) == {"model_index.json": 446, "vae/config.json": 821}
