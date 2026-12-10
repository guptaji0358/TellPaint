"""Mocked tests for the FLUX.2 klein adapter. No torch/diffusers/weights are needed or downloaded."""
import sys
import types

import numpy as np
import pytest
from PIL import Image

from tellpaint_worker.backend import OpContext
from tellpaint_worker.backends import flux2_klein as fk
from tellpaint_worker.backends.flux2_klein import Flux2KleinBackend, validate_params
from tellpaint_worker.errors import BackendUnavailable, Cancelled, ValidationError
from tellpaint_worker.registry import Registry


class FakeCuda:
    class OutOfMemoryError(RuntimeError):
        pass

    avail = True
    bf16 = True
    emptied = 0

    def is_available(self): return self.avail
    def is_bf16_supported(self): return self.bf16
    def empty_cache(self): FakeCuda.emptied += 1


class FakeGen:
    def __init__(self, dev): self.dev = dev; self.seed = None
    def manual_seed(self, s): self.seed = s; return self


class FakeTorch:
    bfloat16, float16 = "torch.bfloat16", "torch.float16"
    Generator = FakeGen

    def __init__(self): self.cuda = FakeCuda()


class FakePipe:
    calls = []
    load_kwargs = None
    offloaded = False
    fail = None

    @classmethod
    def from_pretrained(cls, path, **kw):
        cls.load_kwargs = (path, kw)
        return cls()

    def enable_model_cpu_offload(self): FakePipe.offloaded = True

    def __call__(self, **kw):
        FakePipe.calls.append(kw)
        if FakePipe.fail:
            raise FakePipe.fail
        for i in range(kw["num_inference_steps"]):
            kw["callback_on_step_end"](self, i, 0, {"latents": None})
        im = Image.fromarray(np.full((kw["height"], kw["width"], 3), 7, np.uint8))
        return types.SimpleNamespace(images=[im] * kw["num_images_per_prompt"])


@pytest.fixture
def env(monkeypatch, tmp_path):
    (tmp_path / "model_index.json").write_text("{}")
    monkeypatch.setenv("TELLPAINT_FLUX2_KLEIN_DIR", str(tmp_path))
    monkeypatch.setattr(fk.importlib.util, "find_spec", lambda m: object())
    torch = FakeTorch()
    monkeypatch.setattr(fk, "_import_torch", lambda: torch)
    monkeypatch.setattr(fk, "_import_pipeline_cls", lambda: FakePipe)
    FakePipe.calls, FakePipe.load_kwargs, FakePipe.offloaded, FakePipe.fail = [], None, False, None
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    # Mocked tests must not depend on this host's RAM/VRAM: gates pinned to 0 here, exercised explicitly elsewhere.
    monkeypatch.setenv("TELLPAINT_FLUX2_MIN_RAM_GIB", "0")
    monkeypatch.setenv("TELLPAINT_FLUX2_MIN_VRAM_GIB", "0")
    return torch


def ctx(progress=None, cancel=None, **p):
    p.setdefault("prompt", "a cat")
    return OpContext(p, progress or (lambda s, t: None), cancel or (lambda: None))


def test_run_passes_documented_pipeline_args_and_reports_progress(env):
    prog = []
    r = Flux2KleinBackend().run("image.generate", ctx(lambda s, t: prog.append((s, t)), width=256, height=320,
                                                     steps=3, seed=9, num_images=2), {})
    kw = FakePipe.calls[0]
    assert (kw["height"], kw["width"], kw["num_inference_steps"], kw["num_images_per_prompt"]) == (320, 256, 3, 2)
    assert kw["guidance_scale"] == 1.0 and kw["output_type"] == "pil" and kw["generator"].seed == 9
    assert prog == [(1, 3), (2, 3), (3, 3)]
    assert [im.shape for im in r.images] == [(320, 256, 3)] * 2
    assert r.meta["validated"] is False and r.meta["dtype"] == "bfloat16"


def test_load_is_offline_local_only_bf16_with_offload_and_cached(env):
    b = Flux2KleinBackend()
    b.run("image.generate", ctx(steps=1, width=256, height=256), {})
    path, kw = FakePipe.load_kwargs
    assert kw["local_files_only"] is True and kw["torch_dtype"] == "torch.bfloat16"
    assert FakePipe.offloaded and fk.os.environ["HF_HUB_OFFLINE"] == "1"
    first = b._life.obj
    b.run("image.generate", ctx(steps=1, width=256, height=256), {})
    assert b._life.obj is first


def test_falls_back_to_fp16_when_bf16_unsupported(env):
    env.cuda.bf16 = False
    Flux2KleinBackend().run("image.generate", ctx(steps=1, width=256, height=256), {})
    assert FakePipe.load_kwargs[1]["torch_dtype"] == "torch.float16"


@pytest.mark.parametrize("bad", [dict(width=250), dict(height=100), dict(width=4096), dict(steps=0), dict(steps=99),
                                 dict(num_images=0), dict(num_images=9), dict(guidance=-1), dict(guidance=99),
                                 dict(seed=-1), dict(seed=True), dict(steps=1.5), dict(prompt="  "), dict(prompt=3)])
def test_param_validation_rejects_before_any_model_load(env, bad):
    b = Flux2KleinBackend()
    with pytest.raises(ValidationError):
        b.run("image.generate", ctx(**bad), {})
    assert FakePipe.load_kwargs is None and b._life.obj is None


def test_validate_params_defaults():
    q = validate_params({"prompt": "x"})
    assert (q["width"], q["height"], q["steps"], q["guidance"], q["num_images"]) == (1024, 1024, 4, 1.0, 1)


def test_unsupported_op_rejected(env):
    with pytest.raises(ValidationError):
        Flux2KleinBackend().run("image.upscale", ctx(), {})


def test_cancel_mid_generation_propagates(env):
    n = {"c": 0}

    def cancel():
        n["c"] += 1
        if n["c"] > 2:
            raise Cancelled("job cancelled")
    with pytest.raises(Cancelled):
        Flux2KleinBackend().run("image.generate", ctx(cancel=cancel, steps=4, width=256, height=256), {})


def test_oom_becomes_structured_error_and_frees_cache(env):
    FakePipe.fail = env.cuda.OutOfMemoryError("oom")
    env.OutOfMemoryError = env.cuda.OutOfMemoryError
    FakeCuda.emptied = 0
    with pytest.raises(BackendUnavailable, match="out of memory"):
        Flux2KleinBackend().run("image.generate", ctx(steps=1, width=256, height=256), {})
    assert FakeCuda.emptied == 1


def test_load_failure_is_backend_unavailable(env, monkeypatch):
    class Boom(FakePipe):
        @classmethod
        def from_pretrained(cls, *a, **k): raise OSError("missing shard")
    monkeypatch.setattr(fk, "_import_pipeline_cls", lambda: Boom)
    with pytest.raises(BackendUnavailable, match="failed to load"):
        Flux2KleinBackend().run("image.generate", ctx(steps=1, width=256, height=256), {})


def test_unavailable_reasons(env, monkeypatch, tmp_path):
    assert Flux2KleinBackend().available() == (True, "")
    env.cuda.avail = False
    assert "no CUDA" in Flux2KleinBackend().available()[1]
    env.cuda.avail = True
    monkeypatch.setattr(fk.importlib.util, "find_spec", lambda m: None if m == "diffusers" else object())
    assert "diffusers" in Flux2KleinBackend().available()[1]
    monkeypatch.setattr(fk.importlib.util, "find_spec", lambda m: object())
    (tmp_path / "model_index.json").unlink()  # incomplete snapshot
    ok, why = Flux2KleinBackend().available()
    assert not ok and "weights not present" in why


def test_hf_cache_uses_refs_main_and_requires_complete_snapshot(monkeypatch, tmp_path):
    monkeypatch.delenv("TELLPAINT_FLUX2_KLEIN_DIR", raising=False)
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path))
    repo = tmp_path / "models--black-forest-labs--FLUX.2-klein-4B"
    (repo / "refs").mkdir(parents=True)
    for h in ("aaa", "zzz"):
        (repo / "snapshots" / h).mkdir(parents=True)
    (repo / "refs" / "main").write_text("aaa")
    assert fk._local_model_dir() is None  # snapshots exist but have no model_index.json
    (repo / "snapshots" / "aaa" / "model_index.json").write_text("{}")
    (repo / "snapshots" / "zzz" / "model_index.json").write_text("{}")
    assert fk._local_model_dir().endswith("aaa")  # refs/main wins over name ordering


def test_never_selected_by_default_even_when_fully_available(env):
    reg = Registry([Flux2KleinBackend()])
    with pytest.raises(BackendUnavailable):
        reg.select("image.generate")
    with pytest.raises(BackendUnavailable, match="not validated"):
        reg.select("image.generate", backend="flux2-klein-4b")
    assert reg.select("image.generate", backend="flux2-klein-4b", allow_unvalidated=True).name == "flux2-klein-4b"
    assert reg.describe()[0]["validated"] is False


def test_default_registry_never_falls_back_to_sdxs_or_procedural(env):
    # flux fully available but unvalidated; sdxs (dev) and procedural (test) must not be picked implicitly
    with pytest.raises(BackendUnavailable):
        Registry().select("image.generate")
    with pytest.raises(BackendUnavailable):  # explicit flux that is unavailable does not fall back either
        env.cuda.avail = False
        Registry().select("image.generate", backend="flux2-klein-4b", allow_unvalidated=True)


def test_real_worker_flux_is_unavailable_here_and_nothing_imported():
    ok, why = Flux2KleinBackend().available()
    assert not ok and why


def test_partial_snapshot_is_reported_incomplete(tmp_path):
    import json
    (tmp_path / "model_index.json").write_text(json.dumps({
        "_class_name": "Flux2KleinPipeline", "is_distilled": True, "optional": [None, None],
        "scheduler": ["diffusers", "S"], "transformer": ["diffusers", "T"], "text_encoder": ["transformers", "Q"]}))
    assert fk.missing_components(tmp_path) == ["scheduler/", "transformer/", "text_encoder/"]
    for d in ("scheduler", "transformer", "text_encoder"):
        (tmp_path / d).mkdir()
        (tmp_path / d / "config.json").write_text("{}")
    assert fk.missing_components(tmp_path) == []
    (tmp_path / "text_encoder" / "model.safetensors.index.json").write_text(
        json.dumps({"weight_map": {"a": "m-1.safetensors", "b": "m-2.safetensors"}}))
    (tmp_path / "text_encoder" / "m-1.safetensors").write_bytes(b"x")
    assert fk.missing_components(tmp_path) == ["text_encoder/m-2.safetensors"]
    assert not fk._complete(tmp_path)
    assert fk.missing_components(tmp_path / "nope") == ["model_index.json"]


# ---------------------------------------------------------------- image.edit (image-conditioned, mocked)
from tellpaint_worker.backends.flux2_klein import EDIT_OP, MAX_REFERENCES, validate_edit_params  # noqa: E402
from tellpaint_worker.registry import OP_SCHEMAS  # noqa: E402
from pathlib import Path  # noqa: E402
import re  # noqa: E402


def _src(h=512, w=768):
    return np.full((h, w, 3), 90, np.uint8)


def edit_ctx(progress=None, cancel=None, **p):
    p.setdefault("prompt", "make the sky red")
    return OpContext(p, progress or (lambda s, t: None), cancel or (lambda: None))


def test_edit_sends_source_as_conditioning_image_and_snaps_size(env):
    src = _src(h=500, w=770)  # not on the 16-grid: output must snap DOWN, never resize silently
    res = Flux2KleinBackend().run(EDIT_OP, edit_ctx(seed=7, steps=2), {"image": src})
    call = FakePipe.calls[-1]
    assert isinstance(call["image"], list) and len(call["image"]) == 1
    assert call["image"][0].size == (770, 500)  # PIL size is (w, h): the source itself, untouched
    assert (call["height"], call["width"]) == (496, 768)
    assert call["num_inference_steps"] == 2
    assert res.images[0].shape == (496, 768, 3)
    assert src.shape == (500, 770, 3)  # input array not modified


def test_edit_passes_references_in_order_and_records_metadata(env):
    refs = [_src(256, 256), _src(320, 320)]
    res = Flux2KleinBackend().run(EDIT_OP, edit_ctx(seed=3), {"image": _src(), "references": refs})
    call = FakePipe.calls[-1]
    assert [im.size for im in call["image"]] == [(768, 512), (256, 256), (320, 320)]
    m = res.meta
    assert m["op"] == EDIT_OP and m["edit_mode"] == "image_conditioned"
    assert m["reference_count"] == 2 and m["mask_used"] is False
    assert m["source"] == {"width": 768, "height": 512}
    assert m["seed"] == 3 and m["validated"] is False and "warning" in m


def test_edit_seed_is_propagated_to_generator(env, monkeypatch):
    seen = []
    orig = FakeGen.manual_seed
    monkeypatch.setattr(FakeGen, "manual_seed", lambda self, s: (seen.append(s), orig(self, s))[1])
    Flux2KleinBackend().run(EDIT_OP, edit_ctx(seed=42), {"image": _src()})
    assert seen == [42]


def test_edit_cancel_mid_generation_propagates(env):
    n = {"k": 0}

    def cancel():
        n["k"] += 1
        if n["k"] > 2:
            raise Cancelled("stop")

    with pytest.raises(Cancelled):
        Flux2KleinBackend().run(EDIT_OP, edit_ctx(cancel=cancel, steps=4), {"image": _src()})


def test_edit_oom_is_structured_error(env):
    FakePipe.fail = FakeCuda.OutOfMemoryError("oom")
    with pytest.raises(BackendUnavailable, match="out of memory"):
        Flux2KleinBackend().run(EDIT_OP, edit_ctx(), {"image": _src()})


@pytest.mark.parametrize("params", [
    {"prompt": ""},
    {"prompt": "   "},
    {"prompt": 5},
    {"prompt": "x", "steps": 0},
    {"prompt": "x", "guidance": 99},
    {"prompt": "x", "seed": -1},
    {"prompt": "x", "width": 300},
])
def test_edit_param_validation_rejects_before_model_load(env, params):
    with pytest.raises(ValidationError):
        Flux2KleinBackend().run(EDIT_OP, edit_ctx(**params), {"image": _src()})
    assert FakePipe.load_kwargs is None and FakePipe.calls == []


def test_edit_mask_is_refused_explicitly(env):
    with pytest.raises(ValidationError, match="mask-conditioned editing is not supported"):
        validate_edit_params({"prompt": "x", "mask": "m.png"}, (512, 512))


def test_edit_source_size_bounds(env):
    with pytest.raises(ValidationError, match="source image width"):
        validate_edit_params({"prompt": "x"}, (512, 100))
    with pytest.raises(ValidationError, match="source image height"):
        validate_edit_params({"prompt": "x"}, (4096, 512))


def test_edit_reference_limit(env):
    refs = [_src(256, 256)] * (MAX_REFERENCES + 1)
    with pytest.raises(ValidationError, match="references"):
        Flux2KleinBackend().run(EDIT_OP, edit_ctx(), {"image": _src(), "references": refs})
    assert FakePipe.calls == []


def test_edit_missing_source_is_validation_error(env):
    with pytest.raises(ValidationError, match="requires a source image"):
        Flux2KleinBackend().run(EDIT_OP, edit_ctx(), {})


def test_edit_never_selected_by_default_even_when_available(env):
    reg = Registry([Flux2KleinBackend()])
    with pytest.raises(BackendUnavailable):
        reg.select(EDIT_OP)


def test_edit_unavailable_without_weights_reports_reason(monkeypatch, tmp_path):
    monkeypatch.setenv("TELLPAINT_FLUX2_KLEIN_DIR", str(tmp_path))  # empty dir: incomplete snapshot
    monkeypatch.setattr(fk.importlib.util, "find_spec", lambda m: object())
    ok, why = Flux2KleinBackend().available()
    assert ok is False and "weights" in why


def test_operation_contract_matches_engine_registry():
    """Engine (C++) operation ids must equal the worker's OP_SCHEMAS keys: one contract, two projections.

    The engine ids now live in the generated header (ADR-001), so that is the file scanned here.
    """
    root = Path(__file__).resolve().parents[2]
    text = (root / "engine" / "src" / "operations_generated.hpp").read_text(encoding="utf-8")
    engine_ids = set(re.findall(r'\{"(image\.[a-z]+)",\s*Tier::', text))
    assert engine_ids == set(OP_SCHEMAS), (engine_ids ^ set(OP_SCHEMAS))
    assert "image.edit" in OP_SCHEMAS and OP_SCHEMAS["image.edit"]["needs_mask"] is False
