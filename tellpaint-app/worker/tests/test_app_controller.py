"""Deterministic tests for the UI controller. A scripted fake transport replaces the worker; no model runs."""
from collections import deque

import pytest

from tellpaint_worker.app_controller import AppController, Transport, validate_generation
from tellpaint_worker import resources


class FakeTransport(Transport):
    def __init__(self, caps=None, on_run=None, diag=None):
        self.sent, self.events, self.caps, self.diag = [], deque(), caps or [], diag
        self.on_run = on_run or (lambda msg: [])
        self.is_alive = True
        self.closed_with = None

    def send(self, msg):
        self.sent.append(msg)
        if msg["cmd"] == "capabilities":
            self.events.append({"event": "capabilities", "backends": self.caps})
        elif msg["cmd"] == "diagnostics":
            self.events.append({"event": "diagnostics", "resources": self.diag})
        elif msg["cmd"] == "run":
            self.events.extend(self.on_run(msg))
        elif msg["cmd"] == "cancel":
            self.events.extend([{"event": "error", "id": msg["id"], "error": {"code": "cancelled", "message": "x", "hint": ""}}])

    def next_event(self, timeout):
        return self.events.popleft() if self.events else None

    def alive(self):
        return self.is_alive

    def close(self, timeout):
        self.closed_with = timeout
        self.is_alive = False
        return True


def backend(name, kind="ai", available=True, validated=True, ops=("image.generate",), reason="", checks=None, loaded=False):
    return {"name": name, "kind": kind, "license": "x", "operations": list(ops), "available": available,
            "reason": reason, "validated": validated, "checks": checks, "loaded": loaded}


FLUX_CHECKS = {"dependencies": {"ok": True, "detail": "ok"}, "weights": {"ok": False, "detail": "absent"},
               "hardware": {"ok": None, "detail": "not checked"}, "validation": {"ok": False, "detail": "NOT validated"},
               "initialization": {"ok": False, "detail": "not loaded"}}
# Weights/dependencies/hardware all present: lets a test isolate the *validation* gate from the eligibility gate.
FLUX_READY_CHECKS = {"dependencies": {"ok": True, "detail": "ok"}, "weights": {"ok": True, "detail": "present"},
                     "hardware": {"ok": True, "detail": "cuda"}, "validation": {"ok": True, "detail": "validated"},
                     "initialization": {"ok": False, "detail": "not loaded"}}
CAPS = [backend("flux2-klein-4b", available=False, validated=False, reason="weights not present locally", checks=FLUX_CHECKS),
        backend("opencv-classical", kind="classical", ops=("image.upscale",)),
        backend("sdxs-onnx-devonly", kind="dev"),
        backend("procedural-test", kind="test"),
        backend("remote-gpu", kind="remote", available=False, reason="not configured")]


def ctl(**kw):
    t = FakeTransport(caps=CAPS, **kw)
    return AppController(t, workspace="/ws"), t


# ---- backend availability and selection restrictions --------------------------------------------
def test_refresh_shows_flux_as_unavailable_and_unvalidated_with_reasons():
    c, _ = ctl()
    c.refresh_backends()
    flux = next(r for r in c.backends if r.name == "flux2-klein-4b")
    assert flux.available is False and flux.validated is False
    assert flux.selectable is False
    assert "not validated" in flux.block_reason.lower()
    assert flux.installed is True and flux.weights is False and flux.hardware is None
    assert flux.initialized is False


def test_default_selection_never_contains_unvalidated_or_dev_or_remote_backends():
    c, _ = ctl()
    c.refresh_backends()
    names = [r.name for r in c.selectable_generate_backends()]
    assert "flux2-klein-4b" not in names
    assert "sdxs-onnx-devonly" not in names
    assert "remote-gpu" not in names
    assert "procedural-test" in names  # offered only as a labelled placeholder


def test_generate_refuses_unselectable_backend_and_submits_nothing():
    c, t = ctl()
    c.refresh_backends()
    jid, errs = c.generate("a cat", 512, 512, None, "flux2-klein-4b")
    assert jid is None and "not validated" in errs[0].lower()
    assert not [m for m in t.sent if m["cmd"] == "run"]


def test_backend_missing_reason_is_shown_when_unavailable_classical():
    caps = [backend("opencv-classical", kind="classical", available=False, reason="cv2 missing", ops=("image.upscale",))]
    c = AppController(FakeTransport(caps=caps), "/ws")
    c.refresh_backends()
    assert c.backends[0].selectable is False and c.backends[0].block_reason == "cv2 missing"


# ---- request validation -------------------------------------------------------------------------
@pytest.mark.parametrize("prompt,w,h,seed,expect", [
    ("", 512, 512, None, "Prompt"),
    ("   ", 512, 512, None, "Prompt"),
    ("x", 100, 512, None, "Width"),
    ("x", 512, 515, None, "Height"),
    ("x", 512, 512, -1, "Seed"),
    ("x", 512, 512, 2**32, "Seed"),
    ("x", True, 512, None, "Width"),
])
def test_validation_rejects_bad_requests(prompt, w, h, seed, expect):
    errs = validate_generation(prompt, w, h, seed)
    assert any(expect in e for e in errs), errs


def test_validation_accepts_good_request():
    assert validate_generation("a red fox", 512, 768, 42) == []
    assert validate_generation("a red fox", 512, 512, None) == []


def test_generate_builds_canonical_request_and_no_extra_model_params():
    c, t = ctl()
    c.refresh_backends()
    jid, errs = c.generate("a red fox", 512, 768, 7, "procedural-test")
    assert errs == []
    run = [m for m in t.sent if m["cmd"] == "run"][0]
    assert run["op"] == "image.generate" and run["id"] == jid and run["workspace"] == "/ws"
    assert set(run["params"]) == {"prompt", "width", "height", "seed", "backend", "out_dir", "allow_test"}
    assert run["params"]["allow_test"] is True


# ---- job lifecycle ------------------------------------------------------------------------------
def happy_run(msg):
    i = msg["id"]
    return [{"event": "phase", "id": i, "phase": "initializing"},
            {"event": "phase", "id": i, "phase": "loading_model"},
            {"event": "phase", "id": i, "phase": "ready"},
            {"event": "phase", "id": i, "phase": "generating"},
            {"event": "progress", "id": i, "step": 1, "total": 3},
            {"event": "progress", "id": i, "step": 3, "total": 3},
            {"event": "result", "id": i, "artifacts": [{"path": "outputs/a.png", "width": 512, "height": 512}], "meta": {"backend": "procedural-test"}}]


def test_job_walks_lifecycle_and_completes_with_real_steps_only():
    c, _ = ctl(on_run=happy_run)
    c.refresh_backends()
    jid, _ = c.generate("a", 512, 512, None, "procedural-test")
    assert c.jobs[jid].state == "queued"
    c.pump()
    j = c.jobs[jid]
    assert j.state == "completed" and j.step == 3 and j.total == 3
    assert j.artifacts[0]["path"] == "outputs/a.png"


def test_intermediate_states_are_observed_in_order():
    seen = []
    c, _ = ctl(on_run=lambda m: happy_run(m)[:4])
    c.refresh_backends()
    jid, _ = c.generate("a", 512, 512, None, "procedural-test")
    for _ in range(4):
        c._apply(c.t.next_event(0))  # one event at a time, to observe each transition
        seen.append(c.jobs[jid].state)
    assert seen[-1] == "generating"
    assert seen[:3] == ["initializing", "loading_model", "ready"]


def fail_run(msg):
    return [{"event": "error", "id": msg["id"], "error": {"code": "backend_unavailable", "message": "no GPU", "hint": "use CPU"}}]


def test_failed_job_presents_structured_error():
    c, _ = ctl(on_run=fail_run)
    c.refresh_backends()
    jid, _ = c.generate("a", 512, 512, None, "procedural-test")
    c.pump()
    j = c.jobs[jid]
    assert j.state == "failed" and j.error["code"] == "backend_unavailable"
    assert j.error["message"] == "no GPU" and j.error["hint"] == "use CPU"


# ---- cancellation -------------------------------------------------------------------------------
def test_cancel_sends_worker_cancel_and_ends_cancelled():
    c, t = ctl(on_run=lambda m: [{"event": "phase", "id": m["id"], "phase": "generating"}])
    c.refresh_backends()
    jid, _ = c.generate("a", 512, 512, None, "procedural-test")
    c.pump()
    assert c.cancel(jid) is True
    assert {"cmd": "cancel", "id": jid} in t.sent
    assert c.jobs[jid].cancel_requested is True
    c.pump()
    assert c.jobs[jid].state == "cancelled"


def test_cancel_of_finished_job_is_refused():
    c, t = ctl(on_run=happy_run)
    c.refresh_backends()
    jid, _ = c.generate("a", 512, 512, None, "procedural-test")
    c.pump()
    assert c.cancel(jid) is False
    assert not [m for m in t.sent if m["cmd"] == "cancel"]


def test_close_cancels_active_jobs_then_shuts_down_worker():
    c, t = ctl(on_run=lambda m: [{"event": "phase", "id": m["id"], "phase": "generating"}])
    c.refresh_backends()
    jid, _ = c.generate("a", 512, 512, None, "procedural-test")
    c.pump()
    summary = c.close(grace=1.0)
    assert summary["cancel_sent"] == [jid]
    assert {"cmd": "cancel", "id": jid} in t.sent
    assert c.jobs[jid].state == "cancelled"
    assert t.closed_with is not None


def test_worker_death_fails_active_job_instead_of_hanging():
    c, t = ctl(on_run=lambda m: [{"event": "phase", "id": m["id"], "phase": "generating"}])
    c.refresh_backends()
    jid, _ = c.generate("a", 512, 512, None, "procedural-test")
    c.pump()
    t.is_alive = False
    c.pump()
    assert c.jobs[jid].state == "failed" and c.jobs[jid].error["code"] == "worker_exited"


# ---- diagnostics ---------------------------------------------------------------------------------
def test_diagnostics_show_unmeasured_values_as_none_not_fabricated():
    diag = {"system_ram_gib": None, "gpus": None, "cuda_available": None, "model_weights_dir": None,
            "unavailable": {"gpu": "nvidia-smi not found", "system_ram": "not measurable"}}
    c, t = ctl(diag=diag)
    res = c.refresh_resources()
    assert res["gpus"] is None and res["system_ram_gib"] is None
    assert res["unavailable"]["gpu"] == "nvidia-smi not found"
    assert {"cmd": "diagnostics"} in t.sent
    assert not [m for m in t.sent if m["cmd"] == "run"]  # refresh never submits or loads a model


def test_resource_snapshot_has_no_fabricated_gpu_when_nvidia_smi_missing(monkeypatch):
    def boom(*a, **k):
        raise FileNotFoundError
    monkeypatch.setattr(resources.subprocess, "run", boom)
    monkeypatch.setattr(resources, "_cuda", lambda: (None, "torch not installed"))
    snap = resources.resource_snapshot()
    assert snap["gpus"] is None
    assert snap["unavailable"]["gpu"] == "nvidia-smi not found"
    assert snap["cuda_available"] is None


# ---- image.edit (FLUX.2 generative edit) request construction and eligibility --------------------
from PIL import Image  # noqa: E402


def _edit_ctl(tmp_path, validated):
    flux = backend("flux2-klein-4b", available=True, validated=validated,
                   ops=("image.generate", "image.edit"), checks=FLUX_READY_CHECKS if validated else FLUX_CHECKS)
    t = FakeTransport(caps=[flux, backend("opencv-classical", kind="classical", ops=("image.inpaint",))])
    c = AppController(t, workspace=str(tmp_path))
    c.refresh_backends()
    Image.new("RGB", (32, 32)).save(tmp_path / "src.png")
    Image.new("RGB", (32, 32)).save(tmp_path / "ref.png")
    return c, t


def test_image_edit_refused_while_flux_unvalidated_and_nothing_is_sent(tmp_path):
    c, t = _edit_ctl(tmp_path, validated=False)
    jid, errs = c.edit("image.edit", "src.png", None, {"prompt": "make it blue"})
    assert jid is None and errs and "flux2-klein-4b" in errs[0] and "validated" in errs[0].lower()
    assert not [m for m in t.sent if m["cmd"] == "run"]


def test_image_edit_request_carries_prompt_seed_refs_and_never_a_mask(tmp_path):
    c, t = _edit_ctl(tmp_path, validated=True)
    jid, errs = c.edit("image.edit", "src.png", "masks/ignored.png",
                       {"prompt": " blue sky ", "seed": 7, "width": 512, "height": 512,
                        "references": ["ref.png"], "steps": 999, "allow_test": True})
    assert errs == [] and jid
    run = [m for m in t.sent if m["cmd"] == "run"][0]
    assert run["op"] == "image.edit" and run["id"] == jid and run["workspace"] == str(tmp_path)
    p = run["params"]
    assert set(p) == {"prompt", "seed", "width", "height", "references", "image", "backend", "out_dir"}
    assert p["prompt"] == " blue sky " and p["seed"] == 7 and p["references"] == ["ref.png"]
    assert p["backend"] == "flux2-klein-4b" and p["image"] == "src.png" and "mask" not in p


@pytest.mark.parametrize("params, expect", [
    ({}, "prompt"),
    ({"prompt": "   "}, "prompt"),
    ({"prompt": "x", "references": ["a", "b", "c", "d"]}, "at most 3"),
    ({"prompt": "x", "references": ["missing.png"]}, "not found"),
    ({"prompt": "x", "references": ["../escape.png"]}, "rejected"),
])
def test_image_edit_validation_rejects_bad_requests_without_sending(tmp_path, params, expect):
    c, t = _edit_ctl(tmp_path, validated=True)
    jid, errs = c.edit("image.edit", "src.png", None, params)
    assert jid is None and any(expect in e for e in errs), errs
    assert not [m for m in t.sent if m["cmd"] == "run"]


@pytest.mark.parametrize("params, expect", [
    ({"prompt": "x", "width": 300}, "Width must be a multiple of"),
    ({"prompt": "x", "height": 100}, "Height must be a multiple of"),
    ({"prompt": "x", "width": True}, "Width must be a whole number"),
    ({"prompt": "x", "height": "512"}, "Height must be a whole number"),
    ({"prompt": "x", "seed": -1}, "Seed must be empty"),
    ({"prompt": "x", "seed": 2**32}, "Seed must be empty"),
    ({"prompt": "x", "seed": 1.5}, "Seed must be empty"),
])
def test_image_edit_rejects_bad_size_or_seed_before_sending(tmp_path, params, expect):
    c, t = _edit_ctl(tmp_path, validated=True)
    jid, errs = c.edit("image.edit", "src.png", None, params)
    assert jid is None and any(expect in e for e in errs), errs
    assert not [m for m in t.sent if m["cmd"] == "run"]


def test_image_edit_omitted_or_null_size_is_not_sent(tmp_path):
    c, t = _edit_ctl(tmp_path, validated=True)
    jid, errs = c.edit("image.edit", "src.png", None,
                       {"prompt": "x", "width": None, "height": None, "seed": None})
    assert errs == [] and jid
    p = [m for m in t.sent if m["cmd"] == "run"][0]["params"]
    assert "width" not in p and "height" not in p and "seed" not in p


def test_image_edit_result_completes_the_job_lifecycle(tmp_path):
    flux = backend("flux2-klein-4b", available=True, validated=True, ops=("image.edit",), checks=FLUX_READY_CHECKS)
    t = FakeTransport(caps=[flux], on_run=happy_run)
    c = AppController(t, workspace=str(tmp_path))
    c.refresh_backends()
    Image.new("RGB", (32, 32)).save(tmp_path / "src.png")
    jid, errs = c.edit("image.edit", "src.png", None, {"prompt": "x"})
    assert errs == []
    c.pump()
    assert c.jobs[jid].state == "completed" and c.jobs[jid].op == "image.edit"
