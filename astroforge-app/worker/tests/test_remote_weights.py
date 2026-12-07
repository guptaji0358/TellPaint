"""Model dataset: pin, verification and upload folder. Tiny synthetic files only; no network, weights or GPU."""
import copy
import hashlib
import json
from pathlib import Path

import pytest

from astroforge_worker.remote.config import RemoteConfig
from astroforge_worker.remote.providers.kaggle import KaggleProvider
from astroforge_worker.remote.weights import __main__ as cli
from astroforge_worker.remote.weights import core, prepare

REAL = core.load_pin()


def content(name: str) -> bytes:
    if name == "model_index.json":
        return json.dumps({"_class_name": REAL["pipeline_class"],
                           **{c: ["lib", k] for c, k in REAL["component_classes"].items()}}).encode()
    if name.endswith(".safetensors.index.json"):
        return json.dumps({"weight_map": {"a": "model-00001-of-00002.safetensors",
                                          "b": "model-00002-of-00002.safetensors"}}).encode()
    return ("fake " + name).encode()


def make_pin() -> dict:
    """The real pin's file names and layout, with tiny stand-in contents."""
    pin = copy.deepcopy(REAL)
    for name, f in pin["files"].items():
        data = content(name)
        f["size"] = len(data)
        if "sha256" in f:
            f["sha256"] = hashlib.sha256(data).hexdigest()
        else:
            f["git_sha1"] = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
    return pin


@pytest.fixture
def pin():
    return make_pin()


@pytest.fixture
def source(tmp_path):
    src = tmp_path / "source"
    for name in REAL["files"]:
        (src / name).parent.mkdir(parents=True, exist_ok=True)
        (src / name).write_bytes(content(name))
    return src


@pytest.fixture
def dataset(tmp_path, source, pin):
    prepare.build_dataset_dir(source, tmp_path / "ds", "robinlab", core.DEFAULT_SLUG, pin)
    return tmp_path / "ds"


def failed(res: dict) -> dict:
    return {c["id"]: c["detail"] for c in res["checks"] if c["status"] == "FAIL"}


def test_real_pin_is_the_4b_component_inventory():
    assert REAL["repo_id"] == "black-forest-labs/FLUX.2-klein-4B" and len(REAL["revision"]) == 40
    assert set(REAL["component_classes"]) == {"scheduler", "text_encoder", "tokenizer", "transformer", "vae"}
    assert "flux-2-klein-4b.safetensors" not in REAL["files"]  # duplicate single-file checkpoint is left out
    for need in ("tokenizer/chat_template.jinja", "tokenizer/vocab.json", "vae/diffusion_pytorch_model.safetensors",
                 "transformer/diffusion_pytorch_model.safetensors", "LICENSE.md"):
        assert need in REAL["files"]
    assert 14.8 < sum(f["size"] for f in REAL["files"].values()) / 2**30 < 15.0


def test_complete_dataset_passes_and_manifest_is_deterministic(tmp_path, source, pin, dataset):
    assert core.validate_dataset(dataset, pin)["ok"]
    prepare.build_dataset_dir(source, tmp_path / "again", "robinlab", core.DEFAULT_SLUG, pin)
    first = (dataset / core.DATASET_MANIFEST).read_bytes()
    assert first == (tmp_path / "again" / core.DATASET_MANIFEST).read_bytes()
    doc = json.loads(first)
    assert doc["revision"] == pin["revision"] and set(doc["files"]) == set(pin["files"])
    assert all(len(f["sha256"]) == 64 for f in doc["files"].values())
    meta = json.loads((dataset / "dataset-metadata.json").read_text())
    assert meta["id"] == "robinlab/af-flux2-klein-4b"


@pytest.mark.parametrize("victim", [
    "transformer/diffusion_pytorch_model.safetensors",
    "text_encoder/model-00002-of-00002.safetensors",
    "tokenizer/vocab.json",
    "tokenizer/chat_template.jinja",
    "vae/diffusion_pytorch_model.safetensors",
    "vae/config.json",
    "scheduler/scheduler_config.json",
])
def test_missing_component_file_is_named(pin, dataset, victim):
    (dataset / victim).unlink()
    res = core.validate_dataset(dataset, pin)
    assert not res["ok"] and f"MISSING [{victim.split('/')[0]}] {victim}" in failed(res)["files_present"]


@pytest.mark.parametrize("victim", ["transformer/diffusion_pytorch_model.safetensors",  # sha256 (LFS)
                                    "tokenizer/merges.txt"])                            # git blob sha1
def test_same_size_corruption_is_detected(pin, dataset, victim):
    data = bytearray((dataset / victim).read_bytes())
    data[0] ^= 1
    (dataset / victim).unlink()     # do not write through the hard link into the source
    (dataset / victim).write_bytes(bytes(data))
    assert f"CORRUPT {victim}" in failed(core.validate_dataset(dataset, pin))["integrity"]


def test_truncated_file_is_reported_incomplete(pin, dataset):
    victim = dataset / "vae" / "config.json"
    victim.unlink()
    victim.write_bytes(b"x")
    assert "INCOMPLETE" in failed(core.validate_dataset(dataset, pin))["integrity"]


def _rewrite(dataset: Path, change) -> None:
    p = dataset / core.DATASET_MANIFEST
    doc = json.loads(p.read_text())
    change(doc)
    p.write_text(json.dumps(doc))


@pytest.mark.parametrize("change,word", [
    (lambda d: d.update(revision="0" * 40), "WRONG REVISION"),
    (lambda d: d.update(repo_id="black-forest-labs/FLUX.2-klein-9B"), "WRONG MODEL"),
    (lambda d: d["files"].pop("tokenizer/tokenizer.json"), "INCOMPLETE: no entry for tokenizer/tokenizer.json"),
    (lambda d: d["files"]["vae/config.json"].pop("sha256"), "INCOMPLETE or wrong entry for vae/config.json"),
    (lambda d: d.pop("files"), "INCOMPLETE: no 'files'"),
    (lambda d: d.update(kind="other"), "not an AstroForge model manifest"),
])
def test_bad_manifest_fails(pin, dataset, change, word):
    _rewrite(dataset, change)
    assert word in failed(core.validate_dataset(dataset, pin))["manifest"]


def test_manifest_that_disagrees_with_a_small_file_fails(pin, dataset):
    _rewrite(dataset, lambda d: d["files"]["vae/config.json"].update(sha256="0" * 64))
    assert "CORRUPT manifest entry for vae/config.json" in failed(core.validate_dataset(dataset, pin))["integrity"]


def test_missing_manifest_fails(pin, dataset):
    (dataset / core.DATASET_MANIFEST).unlink()
    assert "missing or unreadable" in failed(core.validate_dataset(dataset, pin))["manifest"]


def test_unexpected_and_partial_files_fail(pin, dataset):
    (dataset / "flux-2-klein-4b.safetensors").write_bytes(b"x")
    (dataset / "transformer" / "weights.incomplete").write_bytes(b"x")
    detail = failed(core.validate_dataset(dataset, pin))["unexpected_files"]
    assert "UNEXPECTED file: flux-2-klein-4b.safetensors" in detail
    assert "INCOMPLETE download artifact: transformer/weights.incomplete" in detail


def test_source_check_ignores_extras_and_build_leaves_them_out(tmp_path, source, pin):
    (source / "realism.jpg").write_bytes(b"x")
    (source / ".cache" / "huggingface").mkdir(parents=True)
    (source / ".cache" / "huggingface" / "x.metadata").write_bytes(b"x")
    res = prepare.check_source(source, pin)
    assert res["ok"] and res["ignored_extra_files"] == ["realism.jpg"]
    prepare.build_dataset_dir(source, tmp_path / "out", "robinlab", core.DEFAULT_SLUG, pin)
    assert not (tmp_path / "out" / "realism.jpg").exists() and not (tmp_path / "out" / ".cache").exists()


def test_incomplete_source_builds_nothing(tmp_path, source, pin):
    (source / "tokenizer" / "tokenizer.json").unlink()
    with pytest.raises(core.WeightsError, match="MISSING"):
        prepare.build_dataset_dir(source, tmp_path / "out", "robinlab", core.DEFAULT_SLUG, pin)
    assert not (tmp_path / "out").exists()


def test_copy_is_used_when_hard_links_are_not_possible(tmp_path, source, pin, monkeypatch):
    def no_link(*a):
        raise OSError("cross-device")
    monkeypatch.setattr(prepare.os, "link", no_link)
    res = prepare.build_dataset_dir(source, tmp_path / "out", "robinlab", core.DEFAULT_SLUG, pin)
    assert res["hard_linked"] == 0 and core.validate_dataset(tmp_path / "out", pin)["ok"]


@pytest.mark.parametrize("owner,slug,wheels", [
    ("robinlab", "a/b", ""), ("", "af-flux2-klein-4b", ""), ("robinlab", "short", ""),
    ("robinlab", "af-flux2-wheels", "robinlab/af-flux2-wheels"),
])
def test_invalid_build_target_is_refused(tmp_path, source, pin, owner, slug, wheels):
    with pytest.raises(core.WeightsError):
        prepare.build_dataset_dir(source, tmp_path / "out", owner, slug, pin, wheels)


def test_output_inside_source_is_refused(source, pin):
    with pytest.raises(core.WeightsError, match="contain each other"):
        prepare.build_dataset_dir(source, source / "out", "robinlab", core.DEFAULT_SLUG, pin)


@pytest.mark.parametrize("ref", ["noslash", "a/b/c", "robinlab/", "robinlab/af flux", "robinlab/wh"])
def test_provider_refuses_invalid_weights_configuration(monkeypatch, ref):
    monkeypatch.setenv("KAGGLE_API_TOKEN", "supersecrettoken123")
    prov = KaggleProvider(RemoteConfig(provider="kaggle", kaggle_username="me", kaggle_wheels_dataset="robinlab/wh",
                                       kaggle_weights_dataset=ref), runner=lambda a: pytest.fail("no CLI call"))
    assert prov.check()[0] is False and prov.check_preflight()[0] is False


def test_cli_plan_and_verify(tmp_path, capsys):
    assert cli.main(["x", "plan", str(tmp_path)]) == 0
    said = json.loads(capsys.readouterr().out)
    assert said["files"] == len(REAL["files"]) and REAL["revision"] in said["download_command_you_may_run"]
    assert cli.main(["x", "verify", str(tmp_path)]) == 1
    assert not json.loads(capsys.readouterr().out)["ok"]
