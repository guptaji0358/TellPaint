"""Fail-closed metadata validation of the model dataset (Task 13). Mocked Kaggle CLI, tiny synthetic files."""
import json
import subprocess

import pytest

from tellpaint_worker.errors import TellPaintError
from tellpaint_worker.remote import preflight_cli
from tellpaint_worker.remote.provider import TransientProviderError
from tellpaint_worker.remote.providers.kaggle import KaggleProvider
from tellpaint_worker.remote.weights import core, remote_check

from test_remote_weights import dataset, pin, source  # noqa: F401 - fixtures
from test_remote_weights_preflight import REF, WeightsCli, cfg, creds, inspect, status_of  # noqa: F401

# What Kaggle CLI 2.2.5 really printed: it answers 403, not 404, for a dataset that does not exist.
FORBIDDEN = (1, "403 Client Error: Forbidden for url: https://api.kaggle.com/v1/datasets.DatasetApiService/"
                "GetDatasetStatus\n\nYou don't have access to this resource.")
VAE = "vae/diffusion_pytorch_model.safetensors"


def check(res: dict, cid: str) -> dict:
    return next(c for c in res["checks"] if c["id"] == cid)


def rows(listing: dict) -> str:
    return "name,size,creationDate\n" + "\n".join(f"{n},{s},2026-12-07 14:56:17" for n, s in listing.items())


def test_every_check_runs_and_passes_and_failures_carry_code_and_hint(dataset, pin):  # noqa: F811
    res = inspect(WeightsCli(dataset), pin)
    assert [c["id"] for c in res["checks"]] == list(remote_check.CHECKS)
    assert res["metadata_valid"] is True and res["content_validation"] == "not_performed"
    bad = inspect(WeightsCli(dataset, private=False), pin)
    assert check(bad, "private")["code"] == "public_dataset" and check(bad, "private")["hint"]
    assert bad["metadata_valid"] is False


@pytest.mark.parametrize("answer,code", [
    (FORBIDDEN, "not_found_or_forbidden"),
    ((1, "404 Client Error: Not Found"), "not_found_or_forbidden"),
    ((1, "401 Client Error: Unauthorized"), "auth_failed"),
    ((1, "429 Too Many Requests"), "rate_limited"),
    ((1, "Traceback: ConnectionError"), "cli_error"),
])
def test_access_failures_are_classified(dataset, pin, answer, code):  # noqa: F811
    res = inspect(WeightsCli(dataset, status=answer), pin)
    assert res["result"] == "failed" and check(res, "access")["code"] == code and check(res, "access")["hint"]


@pytest.mark.parametrize("command,cid", [("datasets status", "access"), ("datasets metadata", "private"),
                                         ("datasets files", "file_list"), ("datasets download", "manifest")])
@pytest.mark.parametrize("error,code", [(TransientProviderError("kaggle CLI timed out"), "timeout"),
                                        (OSError("cannot start kaggle"), "cli_error")])
def test_timeout_or_crash_at_any_call_is_never_a_pass(dataset, pin, command, cid, error, code):  # noqa: F811
    mock = WeightsCli(dataset)

    def runner(args):
        if " ".join(args[:2]) == command:
            raise error
        return mock(args)

    res = inspect(runner, pin)
    assert res["result"] == "failed" and check(res, cid)["status"] == "FAIL" and check(res, cid)["code"] == code


def test_default_runner_turns_a_subprocess_timeout_into_a_failed_check(pin, monkeypatch):  # noqa: F811
    def slow(*a, **k):
        raise subprocess.TimeoutExpired(a[0], k["timeout"])

    monkeypatch.setattr("tellpaint_worker.remote.providers.kaggle.shutil.which", lambda name: name)
    monkeypatch.setattr("tellpaint_worker.remote.providers.kaggle.subprocess.run", slow)
    res = remote_check.inspect(KaggleProvider(cfg()), pin)
    assert check(res, "access")["code"] == "timeout"


@pytest.mark.parametrize("info,cid,code", [
    ({"ownerUser": "someoneelse"}, "identity", "identity_mismatch"),
    ({"datasetSlug": "af-flux2-klein-9b"}, "identity", "identity_mismatch"),
    ({"ownerUser": None}, "identity", "metadata_unavailable"),
    ({"isPrivate": "true"}, "private", "privacy_unknown"),
])
def test_metadata_identity_and_privacy(dataset, pin, info, cid, code):  # noqa: F811
    res = inspect(WeightsCli(dataset, info=info), pin)
    assert res["result"] == "failed" and check(res, cid)["code"] == code


def test_dataset_of_another_owner_is_refused_without_a_call(dataset, pin):  # noqa: F811
    cli = WeightsCli(dataset)
    res = inspect(cli, pin, kaggle_weights_dataset="someoneelse/af-flux2-klein-4b")
    assert check(res, "config")["code"] == "wrong_owner" and cli.calls == []


def test_missing_configuration_says_what_to_set(dataset, pin):  # noqa: F811
    res = inspect(WeightsCli(dataset), pin, kaggle_weights_dataset="")
    assert check(res, "config")["code"] == "not_configured"
    assert "TELLPAINT_KAGGLE_WEIGHTS_DATASET" in check(res, "config")["hint"]


@pytest.mark.parametrize("extra,code", [
    (f"{VAE},1,2026-12-07", "duplicate_files"),
    ("garbage line", "listing_unreadable"),
])
def test_duplicate_or_broken_rows_fail_even_after_all_required_files(dataset, pin, extra, code):  # noqa: F811
    listing = WeightsCli(dataset).listing
    res = inspect(WeightsCli(dataset, fail={"datasets files": (0, rows(listing) + "\n" + extra)}), pin)
    assert res["result"] == "failed" and check(res, "file_list")["code"] == code


def test_cli_warning_after_the_list_is_ignored(dataset, pin):  # noqa: F811
    listing = WeightsCli(dataset).listing
    out = rows(listing) + "\nWarning: Looks like you're using an outdated API version"
    assert inspect(WeightsCli(dataset, fail={"datasets files": (0, out)}), pin)["result"] == "metadata_ok"


@pytest.mark.parametrize("rename,word", [
    (lambda n: "af-flux2-ds/" + n, "NESTED"),
    (lambda n: n.rsplit("/", 1)[-1] if n.startswith("vae/") else n, "FLATTENED"),
    (lambda n: "vae.zip" if n == VAE else n, "archive not unpacked"),
    (lambda n: "../" + n if n == VAE else n, "UNSAFE path"),
    (lambda n: n.replace("/", "\\") if n == VAE else n, "UNSAFE path"),
])
def test_invalid_directory_structure(dataset, pin, rename, word):  # noqa: F811
    cli = WeightsCli(dataset)
    cli.listing = {n if n == core.DATASET_MANIFEST else rename(n): s for n, s in cli.listing.items()}
    res = inspect(cli, pin)
    assert res["result"] == "failed" and word in check(res, "structure")["detail"]


def _edit_manifest(dataset, change):  # noqa: F811
    path = dataset / core.DATASET_MANIFEST
    doc = json.loads(path.read_text())
    change(doc)
    path.write_bytes(core.dump_manifest(doc))


@pytest.mark.parametrize("change", [
    lambda d: d.update(schema=True),
    lambda d: d.update(schema=2),
    lambda d: d.update(note="trust me"),
    lambda d: d.update(total_bytes=1),
    lambda d: d["components"]["vae"].update(files=1),
    lambda d: d.pop("components"),
    lambda d: d.update(repo_id="black-forest-labs/FLUX.2-klein-9B"),
    lambda d: d.update(revision="0" * 40),
    lambda d: d.update(pipeline_class="FluxPipeline"),
    lambda d: d["files"][VAE].update(sha256="0" * 64),          # differs from the pinned upstream hash
    lambda d: d["files"][VAE].update(component="transformer"),
    lambda d: d["files"][VAE].update(size=1),
    lambda d: d["files"][VAE].update(url="http://example.invalid"),
    lambda d: d["files"].update({"extra.bin": {"size": 1}}),
])
def test_tampered_manifest_is_rejected_by_the_pin(dataset, pin, change):  # noqa: F811
    _edit_manifest(dataset, change)
    res = inspect(WeightsCli(dataset), pin)
    assert res["result"] == "failed" and check(res, "manifest")["code"] == "manifest_mismatch"
    assert not core.validate_dataset(dataset, pin)["ok"]   # the kernel-side check agrees


@pytest.mark.parametrize("body", [b"{not json", b"\xff\xfe", b'{"schema": 1, "schema": 1}', b"[" * 5000])
def test_malformed_manifest(dataset, pin, body):  # noqa: F811
    (dataset / core.DATASET_MANIFEST).write_bytes(body)
    res = inspect(WeightsCli(dataset), pin)
    assert check(res, "manifest")["code"] == "manifest_malformed"
    assert status_of(res)["files_match"] == "PASS"   # later checks still report


def test_oversized_manifest_is_never_downloaded(dataset, pin):  # noqa: F811
    cli = WeightsCli(dataset)
    cli.listing[core.DATASET_MANIFEST] = 7_000_000_000
    res = inspect(cli, pin)
    assert check(res, "manifest")["code"] == "manifest_malformed" and "datasets download" not in cli.calls


def test_manifest_that_differs_from_its_listed_size_is_rejected(dataset, pin):  # noqa: F811
    cli = WeightsCli(dataset)
    cli.listing[core.DATASET_MANIFEST] += 1
    assert check(inspect(cli, pin), "manifest")["code"] == "manifest_mismatch"


def test_missing_and_pre_rename_manifest(dataset, pin):  # noqa: F811
    cli = WeightsCli(dataset)
    size = cli.listing.pop(core.DATASET_MANIFEST)
    assert check(inspect(cli, pin), "manifest")["code"] == "manifest_missing"
    cli.listing[remote_check.LEGACY_MANIFEST] = size
    res = inspect(cli, pin)
    assert check(res, "manifest")["code"] == "legacy_manifest" and "datasets download" not in cli.calls


def test_same_size_content_change_passes_metadata_but_fails_content(dataset, pin):  # noqa: F811
    """The line between the two validations: only hashing the files can see this."""
    victim = dataset / VAE
    data = victim.read_bytes()
    victim.unlink()               # do not write through the hard link into the source
    victim.write_bytes(data[::-1])
    res = inspect(WeightsCli(dataset), pin)
    assert res["result"] == "metadata_ok" and res["content_verified"] is False and res["model_ready"] is False
    assert not core.validate_dataset(dataset, pin)["ok"]


# -- preflight submit gate ----------------------------------------------------------------------------------------

class SubmitCli(WeightsCli):
    """Dataset answers for the weights dataset plus the calls a submission makes."""

    def __call__(self, args):
        cmd = " ".join(args[:2])
        if args[0] == "kernels" or cmd in ("datasets create", "datasets version") or (
                cmd == "datasets status" and args[2] != REF):
            self.calls.append(cmd)
            if cmd == "kernels status":
                return subprocess.CompletedProcess(args, 1, "404 Not Found", "")
            return subprocess.CompletedProcess(args, 0, "ready", "")
        return super().__call__(args)


def submit(cli, tmp_path, *flags):
    config = cfg(state_dir=str(tmp_path / "state"))
    return preflight_cli.main(["submit", *flags], config, KaggleProvider(config, runner=cli))


@pytest.mark.parametrize("kw", [{"private": False}, {"private": None}, {"status": FORBIDDEN},
                                {"fail": {"datasets files": (1, "connection reset")}}])
def test_submit_starts_nothing_for_an_invalid_dataset(dataset, pin, tmp_path, monkeypatch, capsys, kw):  # noqa: F811
    monkeypatch.setattr(core, "load_pin", lambda path=None: pin)
    cli = SubmitCli(dataset, **kw)
    assert submit(cli, tmp_path, "--approve-gpu-quota") == 1
    said = json.loads(capsys.readouterr().out)
    assert said["started"] is False and said["blockers"] and said["failed_checks"][0]["code"]
    assert not {"kernels push", "datasets create", "datasets version"} & set(cli.calls)
    assert not (tmp_path / "state").exists()


def test_submit_with_a_valid_dataset_still_needs_approval(dataset, pin, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(core, "load_pin", lambda path=None: pin)
    cli = SubmitCli(dataset)
    assert submit(cli, tmp_path) == 2 and cli.calls == []
    assert submit(cli, tmp_path, "--approve-gpu-quota") == 0     # mocked push; nothing real is started
    assert cli.calls.index("datasets files") < cli.calls.index("kernels push")


def test_plan_says_the_dataset_was_not_checked(capsys):
    prov = KaggleProvider(cfg(), runner=lambda a: pytest.fail("plan must not call Kaggle"))
    assert preflight_cli.main(["plan"], cfg(), prov) == 0
    assert "not checked" in json.loads(capsys.readouterr().out)["weights_metadata"]
