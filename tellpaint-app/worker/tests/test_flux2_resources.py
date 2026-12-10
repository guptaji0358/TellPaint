"""Deterministic tests: model config validation, resource probes and the RAM/VRAM gates. No torch, no GPU, no weights."""
import json
import types

import pytest

from tellpaint_worker import resources
from tellpaint_worker.backends import flux2_klein as fk
from tellpaint_worker.backends import flux2_klein_config as cfg
from tellpaint_worker.errors import ValidationError


class _Props:
    def __init__(self, total, name="FakeGPU", major=8, minor=6):
        self.total_memory, self.name, self.major, self.minor = total, name, major, minor


def fake_torch(devices=(), available=True, free=None, version="12.6"):
    """devices: total VRAM in bytes per device."""
    cuda = types.SimpleNamespace(
        is_available=lambda: available,
        device_count=lambda: len(devices),
        get_device_properties=lambda i: _Props(devices[i]),
        mem_get_info=lambda i: (free if free is not None else devices[i] // 2, devices[i]),
        is_bf16_supported=lambda *a, **k: True,
    )
    return types.SimpleNamespace(cuda=cuda, version=types.SimpleNamespace(cuda=version))


GIB = 2**30


@pytest.fixture
def weights(tmp_path, monkeypatch):
    (tmp_path / "model_index.json").write_text(json.dumps({"_class_name": "Flux2KleinPipeline"}))
    monkeypatch.setenv("TELLPAINT_FLUX2_KLEIN_DIR", str(tmp_path))
    monkeypatch.setattr(fk.importlib.util, "find_spec", lambda m: object())
    monkeypatch.setenv("TELLPAINT_FLUX2_MIN_RAM_GIB", "0")
    monkeypatch.setenv("TELLPAINT_FLUX2_MIN_VRAM_GIB", "0")
    monkeypatch.setattr(resources, "system_ram_gib", lambda: {"total_gib": 32.0, "available_gib": 20.0,
                                                              "source": "test", "error": None})
    return tmp_path


# ---- model configuration -------------------------------------------------------------------------------

def test_static_model_limits_are_self_consistent():
    assert cfg.validate_limits() == []
    assert cfg.REPO_ID == "black-forest-labs/FLUX.2-klein-4B"  # 4B only, never the non-commercial 9B variant


@pytest.mark.parametrize("val", ["abc", "-1", "nan", "inf"])
def test_malformed_threshold_env_is_a_validation_error(monkeypatch, val):
    monkeypatch.setenv("TELLPAINT_FLUX2_MIN_VRAM_GIB", val)
    with pytest.raises(ValidationError):
        cfg.thresholds_from_env()


def test_threshold_defaults_and_override(monkeypatch):
    for n in (cfg.ENV_MIN_VRAM, cfg.ENV_MIN_RAM):
        monkeypatch.delenv(n, raising=False)
    t = cfg.thresholds_from_env()
    assert (t.min_vram_gib, t.min_ram_gib) == (cfg.DEFAULT_MIN_VRAM_GIB, cfg.DEFAULT_MIN_RAM_GIB)
    monkeypatch.setenv(cfg.ENV_MIN_RAM, "8")
    assert cfg.thresholds_from_env().min_ram_gib == 8.0


# ---- resource probes ----------------------------------------------------------------------------------

def test_cuda_probe_reads_devices_and_compute_capability():
    d = resources.cuda_devices(fake_torch([16 * GIB], free=10 * GIB))
    assert d["cuda_available"] and d["cuda_version"] == "12.6" and d["error"] is None
    dev = d["devices"][0]
    assert (dev["vram_total_gib"], dev["vram_free_gib"], dev["compute_capability"]) == (16.0, 10.0, "8.6")


def test_cuda_probe_no_gpu_and_missing_torch_fail_soft():
    assert resources.cuda_devices(fake_torch(available=False))["cuda_available"] is False
    missing = resources.cuda_devices(None)
    assert missing["torch_present"] is False and missing["error"]


def test_cuda_probe_records_error_instead_of_raising():
    broken = types.SimpleNamespace(cuda=types.SimpleNamespace(is_available=lambda: True))  # no device_count
    d = resources.cuda_devices(broken)
    assert d["cuda_available"] is True and d["devices"] == [] and "AttributeError" in d["error"]


def test_ram_probe_returns_numbers_or_a_reason():
    r = resources.system_ram_gib()
    assert set(r) == {"total_gib", "available_gib", "source", "error"}
    if r["error"] is None:
        assert r["total_gib"] > 0 and 0 <= r["available_gib"] <= r["total_gib"]


# ---- gates and diagnostics ----------------------------------------------------------------------------

def _backend_with(monkeypatch, torch, ram_total):
    monkeypatch.setattr(fk, "_import_torch", lambda: torch)
    monkeypatch.setattr(resources, "system_ram_gib", lambda: {"total_gib": ram_total, "available_gib": None,
                                                              "source": "test", "error": None})
    return fk.Flux2KleinBackend()


def test_insufficient_vram_blocks_before_loading(weights, monkeypatch):
    monkeypatch.setenv("TELLPAINT_FLUX2_MIN_VRAM_GIB", "12")
    b = _backend_with(monkeypatch, fake_torch([8 * GIB]), ram_total=64.0)
    rep = b.diagnostics()
    assert rep["ok"] is False and "insufficient VRAM" in rep["reason"]
    assert rep["checks"]["vram"] == {"ok": False, "total_gib": 8.0, "min_gib": 12.0, "measured": True}


def test_insufficient_ram_blocks_and_explains_offload(weights, monkeypatch):
    monkeypatch.setenv("TELLPAINT_FLUX2_MIN_RAM_GIB", "24")
    b = _backend_with(monkeypatch, fake_torch([16 * GIB]), ram_total=15.7)
    ok, why = b.available()
    assert ok is False and "insufficient system RAM" in why and "offload" in why


def test_adequate_host_is_available_with_device_report(weights, monkeypatch):
    monkeypatch.setenv("TELLPAINT_FLUX2_MIN_VRAM_GIB", "12")
    monkeypatch.setenv("TELLPAINT_FLUX2_MIN_RAM_GIB", "24")
    b = _backend_with(monkeypatch, fake_torch([16 * GIB]), ram_total=32.0)
    rep = b.diagnostics()
    assert rep["ok"] is True and rep["reason"] == ""
    assert rep["resources"]["gpu"]["devices"][0]["name"] == "FakeGPU"
    assert rep["thresholds"] == {"min_vram_gib": 12.0, "min_ram_gib": 24.0}


def test_unmeasurable_vram_is_reported_not_blocked(weights, monkeypatch):
    monkeypatch.setenv("TELLPAINT_FLUX2_MIN_VRAM_GIB", "12")
    broken = types.SimpleNamespace(cuda=types.SimpleNamespace(is_available=lambda: True))
    b = _backend_with(monkeypatch, broken, ram_total=32.0)
    rep = b.diagnostics()
    assert rep["ok"] is True and rep["checks"]["vram"]["measured"] is False


def test_unknown_ram_is_not_blocked(weights, monkeypatch):
    monkeypatch.setenv("TELLPAINT_FLUX2_MIN_RAM_GIB", "24")
    b = _backend_with(monkeypatch, fake_torch([16 * GIB]), ram_total=None)
    assert b.diagnostics()["checks"]["ram"]["measured"] is False
    assert b.available()[0] is True


def test_malformed_gate_env_is_reported_as_unavailable(weights, monkeypatch):
    monkeypatch.setenv("TELLPAINT_FLUX2_MIN_VRAM_GIB", "lots")
    b = _backend_with(monkeypatch, fake_torch([16 * GIB]), ram_total=32.0)
    ok, why = b.available()
    assert ok is False and "TELLPAINT_FLUX2_MIN_VRAM_GIB" in why


def test_missing_packages_short_circuit_diagnostics(monkeypatch):
    monkeypatch.setattr(fk.importlib.util, "find_spec", lambda m: None if m == "accelerate" else object())
    rep = fk.Flux2KleinBackend().diagnostics()
    assert rep["ok"] is False and rep["checks"]["packages"]["missing"] == ["accelerate"]
    assert rep["resources"] is None  # no probing when the stack is not even installed


def test_diagnostics_never_loads_a_pipeline(weights, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("diagnostics must not load weights")
    monkeypatch.setattr(fk, "_import_pipeline_cls", boom)
    _backend_with(monkeypatch, fake_torch([16 * GIB]), ram_total=32.0).diagnostics()
