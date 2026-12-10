"""Task 15 mocked tests: FLUX.2 klein 4B model-load test. No GPU, no torch/diffusers, no weights, no network."""
import json
import types

import pytest

from tellpaint_worker.backends import flux2_klein as fk
from tellpaint_worker.errors import BackendUnavailable
from tellpaint_worker.remote.weights import core, load_test

GOOD = {"ok": True, "problems": [], "checks": [{"id": "manifest", "status": "PASS"}]}
ALL_DEPS = {"torch", "diffusers", "transformers", "accelerate"}


def spec(missing=()):
    return lambda m: None if m in missing else object()


def ver(diff="0.43.0"):
    return lambda p: diff if p == "diffusers" else "x"


class FakeCuda:
    def __init__(self, avail=True, fail_empty=False):
        self.avail, self.fail_empty = avail, fail_empty
        self.device_count = lambda: 1

    def is_available(self): return self.avail
    def is_bf16_supported(self): return True
    def empty_cache(self):
        if self.fail_empty:
            raise RuntimeError("cache release failed")
    def get_device_properties(self, i):
        return types.SimpleNamespace(name="Tesla T4", total_memory=15 * 2**30, major=7, minor=5)
    def memory_allocated(self, i): return 0
    def memory_reserved(self, i): return 0
    def max_memory_allocated(self, i): return 0
    def max_memory_reserved(self, i): return 0


class FakeTorch:
    float16, bfloat16 = "torch.float16", "torch.bfloat16"
    version = types.SimpleNamespace(cuda="12.4")
    __version__ = "2.6.0"

    def __init__(self, avail=True, fail_empty=False):
        self.cuda = FakeCuda(avail, fail_empty)


class Comp:
    def __init__(self, dtype="torch.float16"):
        self.dtype = dtype


class FakePipe:
    fail = None
    missing = ()

    @classmethod
    def from_pretrained(cls, path, **kw):
        cls.kw = kw
        if cls.fail:
            raise cls.fail
        return cls()

    def __init__(self):
        for n in ("transformer", "text_encoder", "vae", "tokenizer", "scheduler"):
            setattr(self, n, None if n in FakePipe.missing else Comp())

    def enable_model_cpu_offload(self): pass


@pytest.fixture
def ds(tmp_path, monkeypatch):
    d = tmp_path / "ds"
    d.mkdir()
    monkeypatch.setattr(core, "validate_dataset", lambda root, pin=None: GOOD)
    monkeypatch.setattr(fk, "_import_pipeline_cls", lambda: FakePipe)
    monkeypatch.setattr(fk, "_local_model_dir", lambda: str(d))
    FakePipe.fail, FakePipe.missing, FakePipe.kw = None, (), None
    monkeypatch.setattr(fk, "_import_torch", lambda: FakeTorch())
    return d


def fake_clock():
    t = [0.0]
    def tick():
        t[0] += 1.5
        return t[0]
    return tick


def go(ds, out, **kw):
    kw.setdefault("find_spec", spec())
    kw.setdefault("version", ver())
    kw.setdefault("torch_mod", FakeTorch())
    kw.setdefault("ram", lambda: 1000.0)
    kw.setdefault("clock", fake_clock())
    return load_test.run(ds, kw.pop("approved", True), out, **kw)


def test_valid_dataset_and_successful_load(ds, tmp_path):
    rep = go(ds, tmp_path / "o")
    assert rep["overall_status"] == "passed" and rep["blockers"] == []
    assert rep["dataset_integrity"]["status"] == "passed"
    assert rep["precision"]["dtype"] == "float16" and rep["precision"]["fallback_to_bf16"] is False
    assert rep["model_weights_loaded"]["dtype_used"] == "float16"
    assert rep["pipeline_initialization"]["status"] == "passed"
    assert rep["load_duration_seconds"] == 1.5
    assert rep["gpu"]["devices"][0]["compute_capability"] == "7.5"
    assert rep["offload_strategy"]["strategy"] == "enable_model_cpu_offload"
    assert rep["cleanup_status"]["status"] == "passed"
    assert rep["inference_performed"] is False and rep["image_generated"] is False
    assert FakePipe.kw["local_files_only"] is True and FakePipe.kw["torch_dtype"] == "torch.float16"


def test_reports_written_with_required_keys(ds, tmp_path):
    go(ds, tmp_path / "o")
    data = json.loads((tmp_path / "o" / load_test.REPORT_JSON).read_text())
    for k in ("task", "model_id", "model_revision", "dataset_id", "dataset_integrity", "environment", "gpu",
              "precision", "offload_strategy", "dependency_status", "pipeline_initialization",
              "model_weights_loaded", "component_status", "load_duration_seconds", "gpu_memory", "system_memory",
              "cleanup_status", "inference_performed", "image_generated", "overall_status", "blockers", "warnings"):
        assert k in data
    txt = (tmp_path / "o" / load_test.REPORT_TXT).read_text()
    assert "inference_performed: false (NOT performed)" in txt and "NO image generated" in txt


def test_invalid_manifest_or_hash_mismatch_fails(ds, tmp_path, monkeypatch):
    bad = {"ok": False, "problems": ["CORRUPT transformer/x.safetensors"], "checks": []}
    monkeypatch.setattr(core, "validate_dataset", lambda root, pin=None: bad)
    rep = go(ds, tmp_path / "o")
    assert rep["overall_status"] == "failed" and rep["dataset_integrity"]["status"] == "failed"
    assert rep["pipeline_initialization"]["status"] == "not_performed"
    assert FakePipe.kw is None  # no load attempted after a failed integrity check
    assert any("CORRUPT" in b for b in rep["blockers"])


def test_missing_model_components_fail(ds, tmp_path, monkeypatch):
    monkeypatch.setattr(core, "validate_dataset", lambda root, pin=None: {"ok": False, "problems": ["MISSING [vae] x"], "checks": []})
    rep = go(ds, tmp_path / "o", approved=True)
    assert rep["overall_status"] == "failed"


def test_missing_offline_dependency_fails(ds, tmp_path):
    rep = go(ds, tmp_path / "o", find_spec=spec({"accelerate"}))
    assert rep["dependency_status"]["status"] == "failed"
    assert any("accelerate" in b for b in rep["blockers"])
    assert rep["overall_status"] == "failed"


def test_old_diffusers_fails(ds, tmp_path):
    rep = go(ds, tmp_path / "o", version=ver("0.36.0"))
    assert rep["dependency_status"]["status"] == "failed"


def test_unsupported_fp16_stops_without_alternative(ds, tmp_path, monkeypatch):
    def refuse(self, dtype=None):
        raise ValueError("fp16 not supported by this adapter")
    monkeypatch.setattr(fk.Flux2KleinBackend, "__init__", refuse)
    rep = go(ds, tmp_path / "o")
    assert rep["precision"]["status"] == "failed"
    assert rep["overall_status"] == "failed" and FakePipe.kw is None


def test_bf16_request_is_refused_not_silently_used(ds):
    assert load_test.check_precision("bfloat16")["status"] == "failed"


def test_adapter_forced_fp16_does_not_fall_back_to_bf16(ds, monkeypatch):
    torch = FakeTorch()
    monkeypatch.setattr(fk, "_import_torch", lambda: torch)
    fk.Flux2KleinBackend(dtype="float16")._load()
    assert FakePipe.kw["torch_dtype"] == "torch.float16"


def test_adapter_rejects_unknown_dtype():
    with pytest.raises(Exception):
        fk.Flux2KleinBackend(dtype="float32")


def test_gpu_unavailable_is_blocked(ds, tmp_path):
    rep = go(ds, tmp_path / "o", torch_mod=FakeTorch(avail=False))
    assert rep["gpu"]["status"] == "blocked" and rep["overall_status"] == "blocked"
    assert FakePipe.kw is None


def test_insufficient_memory_during_load_fails(ds, tmp_path, monkeypatch):
    monkeypatch.setattr(fk, "_import_torch", lambda: FakeTorch())
    FakePipe.fail = RuntimeError("CUDA out of memory")
    rep = go(ds, tmp_path / "o")
    assert rep["pipeline_initialization"]["status"] == "failed"
    assert "out of memory" in rep["pipeline_initialization"]["error"]
    assert rep["overall_status"] == "failed"


def test_partial_component_failure_is_named(ds, tmp_path):
    FakePipe.missing = ("vae",)
    rep = go(ds, tmp_path / "o")
    assert rep["model_weights_loaded"]["status"] == "failed"
    assert rep["model_weights_loaded"]["missing_components"] == ["vae"]
    assert rep["component_status"]["vae"]["status"] == "failed"
    assert rep["overall_status"] == "failed"


def test_cleanup_failure_is_reported_not_hidden(ds, tmp_path):
    rep = go(ds, tmp_path / "o", torch_mod=FakeTorch(fail_empty=True))
    assert rep["cleanup_status"]["status"] == "failed"
    assert any(b.startswith("cleanup:") for b in rep["blockers"])
    assert rep["overall_status"] == "failed"


def test_authorization_gate_blocks_gpu_without_approval(ds, tmp_path, monkeypatch):
    def boom(*a, **k): raise AssertionError("GPU path must not run without approval")
    monkeypatch.setattr(fk, "_import_torch", boom)
    rep = go(ds, tmp_path / "o", approved=False, torch_mod=None)
    assert rep["authorization"]["status"] == "blocked"
    assert rep["overall_status"] == "blocked"
    assert rep["inference_performed"] is False


def test_cli_without_flag_writes_blocked_report(ds, tmp_path, monkeypatch, capsys):
    from tellpaint_worker.remote.weights.__main__ import main
    monkeypatch.setattr(load_test, "check_dependencies", lambda *a, **k: {"status": "passed", "versions": {}, "problems": []})
    rc = main(["x", "loadtest", str(ds), "--out", str(tmp_path / "cli")])
    assert rc == 1
    assert json.loads((tmp_path / "cli" / load_test.REPORT_JSON).read_text())["overall_status"] == "blocked"


def test_unexpected_exception_still_writes_failed_report(ds, tmp_path):
    def probe_dies():
        raise RuntimeError("probe died")
    rep = go(ds, tmp_path / "o", ram=probe_dies)
    assert rep["overall_status"] == "failed"
    assert any(b.startswith("unexpected RuntimeError") for b in rep["blockers"])
    data = json.loads((tmp_path / "o" / load_test.REPORT_JSON).read_text())
    assert data["overall_status"] == "failed" and data["inference_performed"] is False


def test_checkpoint_survives_a_later_crash_and_keeps_integrity_stage(ds, tmp_path):
    def probe_dies():
        raise RuntimeError("killed mid-run")
    go(ds, tmp_path / "o", ram=probe_dies)
    data = json.loads((tmp_path / "o" / load_test.REPORT_JSON).read_text())
    assert data["dataset_integrity"]["status"] == "passed"
    assert data["dataset_integrity"]["reused_from_earlier_run"] is False
    assert data["dataset_integrity"]["validation_seconds"] >= 0


def test_integrity_timing_recorded_on_success(ds, tmp_path):
    rep = go(ds, tmp_path / "o")
    assert rep["dataset_integrity"]["validation_seconds"] == 1.5  # fake clock: one tick per read
    assert rep["dataset_integrity"]["reused_from_earlier_run"] is False
