"""GPU validation checks and reports. Synthetic files and fake probes: no GPU, weights, Kaggle or network."""
import hashlib
import json
import shutil

import pytest

import validation_fakes as f
from tellpaint_worker.remote import validation as v
from tellpaint_worker.remote import validation_report as vr
from tellpaint_worker.remote.bundle import verify_manifest
from tellpaint_worker.remote.deps import kernel_setup as ks
from tellpaint_worker.remote.weights import core

TRANSFORMER = "transformer/diffusion_pytorch_model.safetensors"


@pytest.fixture
def pin():
    return f.make_pin()


@pytest.fixture
def ds(tmp_path, pin):
    return f.make_dataset(tmp_path, pin)


def root(ds):
    return ds.parent


def test_real_pin_has_a_trusted_sha256_for_all_20_files():
    assert len(f.REAL["files"]) == 20
    assert all(len(x.get("sha256", "")) == 64 for x in f.REAL["files"].values())


def test_successful_validation_keeps_the_four_milestones_apart(ds, pin):
    rep = f.run(root(ds), pin)
    assert rep["blockers"] == [] and rep["exit_code"] == 0 and rep["complete"] is True
    assert rep["overall_status"] == "warning" and any(w.startswith("precision") for w in rep["warnings"])  # emulated bf16
    assert rep["milestones"] == {"script_execution": "passed", "dataset_integrity": "passed",
                                 "environment_compatibility": "warning", "inference_readiness": "not_performed"}
    assert rep["model_ready"] is False and rep["inference_run"] is False and rep["weights_loaded"] is False
    assert rep["dataset"]["verified_file_count"] == rep["dataset"]["expected_file_count"] == 20
    assert rep["dataset"]["discovered_file_count"] == 20 and rep["dataset"]["revision"] == pin["revision"]
    assert all(x["sha256"] == pin["files"][x["name"]]["sha256"] and x["status"] == "passed" for x in rep["files"])
    assert rep["model_loading_prerequisites"]["measured"] is False
    assert {c["status"] for c in rep["checks"]} <= {"passed", "warning"}


@pytest.mark.parametrize("over,failed", [
    ({"probe": f.probe(hardware=f.NO_GPU)}, {"gpu_present", "cuda_available", "gpu_memory", "precision", "memory_estimate"}),
    ({"probe": f.probe(hardware={**f.HW, "gpus": [{**f.GPU, "name": "Tesla P100-PCIE-16GB"}]})}, {"accelerator_type"}),
    ({"probe": f.probe(hardware={**f.HW, "arch_supported": False, "arch_error": "no kernels for sm_60"})},
     {"torch_cuda_compatibility"}),
    ({"probe": f.probe(hardware={**f.HW, "torch_cuda": None, "cuda_available": False})},
     {"torch_cuda_compatibility", "cuda_available"}),
    ({"probe": f.probe(cuda_libs={"libraries": {"libcuda.so.1": "cannot open"}, "cudnn": None})}, {"cuda_libraries"}),
    ({"probe": f.probe(hardware={**f.HW, "gpus": [{**f.GPU, "vram_total_gib": 8.0, "vram_free_gib": 7.9}]})},
     {"gpu_memory"}),
    ({"disk": lambda p: 0.3}, {"disk_space"}),
    ({"probe": f.probe(packages={**f.PACKAGES, "diffusers": "0.30.0"})}, {"dependency_versions"}),
    ({"probe": f.probe(packages={k: x for k, x in f.PACKAGES.items() if k != "accelerate"})}, {"dependency_versions"}),
    ({"probe": f.probe(hardware={**f.HW, "torch": "2.4.0"})}, {"dependency_versions"}),
    ({"probe": f.probe(imports={**f.IMPORTS, "cv2": {"ok": False, "error": "No module named cv2"}})}, {"imports"}),
    ({"probe": f.probe(components={**f.COMPONENTS, "tokenizer": {"ok": False, "error": "boom"}})},
     {"tokenizer_scheduler"}),
    ({"wheels": lambda p, lock, inst: ["MISSING wheel: diffusers"]}, {"wheel_lock"}),
    ({"probe": f.probe(hardware={**f.HW, "python": "3.11.9"})}, {"python"}),
])
def test_environment_problems_are_critical(ds, pin, over, failed):
    rep = f.run(root(ds), pin, **over)
    got = {c for c, s in f.status(rep).items() if s == "failed"}
    assert failed <= got, (got, rep["blockers"])
    assert rep["overall_status"] == "failed" and rep["exit_code"] == 1
    assert rep["milestones"]["dataset_integrity"] == "passed"          # independent of the environment
    assert rep["milestones"]["environment_compatibility"] == "failed"
    assert rep["milestones"]["inference_readiness"] == "not_performed"


def test_failed_offline_install_leaves_dependent_checks_not_performed(ds, pin):
    def boom(r, s, timeout=None):
        raise ks.SetupError("no offline wheel dataset is attached", "attach it")
    rep = f.run(root(ds), pin, install=boom)
    s = f.status(rep)
    assert s["offline_install"] == "failed" and s["imports"] == s["wheel_lock"] == "not_performed"
    assert s["tokenizer_scheduler"] == "not_performed" and s["component_configs"] == "passed"
    assert rep["exit_code"] == 1


def test_missing_dataset(tmp_path, pin):
    (tmp_path / "input").mkdir()
    rep = f.run(tmp_path / "input", pin)
    s = f.status(rep)
    assert s["dataset_located"] == "failed" and s["file_sha256"] == "not_performed" and rep["exit_code"] == 1
    assert all(x["status"] == "not_performed" for x in rep["files"]) and len(rep["files"]) == 20


def test_missing_model_file(ds, pin):
    (ds / TRANSFORMER).unlink()
    rep = f.run(root(ds), pin)
    assert f.status(rep)["file_inventory"] == "failed" and f"MISSING {TRANSFORMER}" in f.detail(rep, "file_inventory")
    assert rep["dataset"]["verified_file_count"] == 19 and rep["milestones"]["dataset_integrity"] == "failed"


def test_wrong_size(ds, pin):
    f.rewrite(ds / TRANSFORMER, (ds / TRANSFORMER).read_bytes() + b"x")
    rep = f.run(root(ds), pin)
    assert f.status(rep)["file_sizes"] == f.status(rep)["file_sha256"] == "failed"
    row = next(x for x in rep["files"] if x["name"] == TRANSFORMER)
    assert row["size_ok"] is False and row["sha256"] and row["status"] == "failed"


def test_sha256_mismatch_with_the_right_size(ds, pin):
    data = bytearray((ds / TRANSFORMER).read_bytes())
    data[-1] ^= 1
    f.rewrite(ds / TRANSFORMER, bytes(data))
    rep = f.run(root(ds), pin)
    assert f.status(rep)["file_sizes"] == "passed" and f.status(rep)["file_sha256"] == "failed"
    assert rep["exit_code"] == 1


def test_manifest_rewritten_to_match_tampered_files_is_still_rejected(ds, pin):
    """The dataset's manifest is never trusted: the pin decides."""
    data = bytearray((ds / "tokenizer/vocab.json").read_bytes())
    data[0] ^= 1
    f.rewrite(ds / "tokenizer/vocab.json", bytes(data))
    doc = json.loads((ds / core.DATASET_MANIFEST).read_text())
    doc["files"]["tokenizer/vocab.json"]["sha256"] = v.hashlib_sha256(bytes(data)) if hasattr(v, "hashlib_sha256") \
        else __import__("hashlib").sha256(bytes(data)).hexdigest()
    f.rewrite(ds / core.DATASET_MANIFEST, core.dump_manifest(doc))
    rep = f.run(root(ds), pin)
    assert f.status(rep)["model_manifest"] == f.status(rep)["file_sha256"] == "failed"


def test_wrong_revision_manifest(ds, pin):
    doc = json.loads((ds / core.DATASET_MANIFEST).read_text())
    doc["revision"] = "0" * 40
    f.rewrite(ds / core.DATASET_MANIFEST, core.dump_manifest(doc))
    rep = f.run(root(ds), pin)
    assert f.status(rep)["model_manifest"] == "failed" and "WRONG REVISION" in f.detail(rep, "model_manifest")
    assert rep["dataset"]["manifest_revision"] == "0" * 40


def test_unexpected_and_duplicate_files(ds, pin):
    (ds / "vae" / "copy.safetensors").write_bytes((ds / "vae/diffusion_pytorch_model.safetensors").read_bytes())
    rep = f.run(root(ds), pin)
    s = f.status(rep)
    assert s["file_inventory"] == s["duplicate_files"] == "failed" and rep["dataset"]["discovered_file_count"] == 21


def test_two_mounted_copies_are_ambiguous(ds, pin):
    shutil.copytree(ds, ds.parent / "weights-2")
    assert f.status(f.run(root(ds), pin))["dataset_located"] == "failed"


def test_timeout_gives_not_performed_and_exit_3(ds, pin):
    class Clock:
        now = 0.0

        def __call__(self):
            self.now += 10.0
            return self.now

    saved = []
    rep = f.run(root(ds), pin, timeout_s=150, clock=Clock(), save=saved.append)
    assert rep["timed_out"] and not rep["complete"] and rep["stopped_during"] == "dataset"
    assert rep["exit_code"] == 3 and rep["overall_status"] == "not_performed"
    assert rep["milestones"]["script_execution"] == rep["milestones"]["dataset_integrity"] == "not_performed"
    assert any(x["status"] == "not_performed" for x in rep["files"]) and saved


def test_probe_timeout_is_not_a_pass(ds, pin):
    rep = f.run(root(ds), pin, probe=f.probe(imports={"probe_error": "imports probe timed out", "timed_out": True}))
    assert rep["timed_out"] and not rep["complete"] and rep["exit_code"] == 1
    assert "timed out" in f.detail(rep, "imports")


def test_crash_in_one_section_keeps_its_cause_and_runs_the_others(ds, pin):
    def broken(r, s, timeout=None):
        raise RuntimeError("disk on fire")
    rep = f.run(root(ds), pin, install=broken)
    assert "disk on fire" in rep["errors"][0]["error"] and "Traceback" in rep["errors"][0]["traceback"]
    assert f.status(rep)["offline_install"] == "failed" and f.status(rep)["component_configs"] == "passed"


def cli(tmp_path, ds, pin, monkeypatch, **over):
    out = tmp_path / "out"
    code = v.main(["validation", str(out), str(tmp_path / "site"), "--root", str(root(ds)), "--run-id", "r1"],
                  **f.options(pin, **over))
    return code, out


def test_reports_logs_and_exit_codes(tmp_path, ds, pin, monkeypatch, capsys):
    code, out = cli(tmp_path, ds, pin, monkeypatch)
    assert code == 0
    rep = json.loads((out / vr.REPORT_JSON).read_text(encoding="utf-8"))
    text = (out / vr.REPORT_TXT).read_text(encoding="utf-8")
    log = (out / vr.LOG_NAME).read_text(encoding="utf-8")
    assert rep["run_id"] == "r1" and rep["timestamp_utc"].endswith("Z") and rep["finished_utc"]
    assert "OVERALL: warning" in text and "inference_readiness" in text and TRANSFORMER in text
    assert log.startswith("[") and "hashing 1/20" in log and "passed" in log
    assert json.loads((out / "status.json").read_text())["state"] == "succeeded"
    assert verify_manifest(out) == [] and not list(out.glob("*.tmp"))
    assert "hashing" in capsys.readouterr().out


def test_critical_failure_returns_nonzero(tmp_path, ds, pin, monkeypatch):
    code, out = cli(tmp_path, ds, pin, monkeypatch, probe=f.probe(hardware=f.NO_GPU))
    assert code == 1 and json.loads((out / "status.json").read_text())["state"] == "failed"
    assert verify_manifest(out) == []


def test_validator_crash_returns_2_and_says_why(tmp_path, ds, pin, monkeypatch, capsys):
    def crash(*a, **k):
        raise RuntimeError("unexpected bug")

    monkeypatch.setattr(v, "validate", crash)
    code, out = cli(tmp_path, ds, pin, monkeypatch)
    assert code == 2 and json.loads((out / "status.json").read_text())["state"] == "failed"
    assert "unexpected bug" in (out / vr.LOG_NAME).read_text(encoding="utf-8") and verify_manifest(out) == []
    assert "Traceback" in capsys.readouterr().out


@pytest.mark.parametrize("seconds", ["1", "999999"])
def test_timeout_must_be_bounded(tmp_path, seconds):
    with pytest.raises(SystemExit) as e:
        v.main(["validation", str(tmp_path / "o"), str(tmp_path / "s"), "--timeout-s", seconds])
    assert e.value.code == 2
