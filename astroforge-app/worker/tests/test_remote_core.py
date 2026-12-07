"""Remote GPU layer: config, redaction, bundles, session lifecycle (mock provider), loopback end-to-end.
No network, no Kaggle account, no GPU. Anything here proves plumbing only, not real remote execution."""
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from astroforge_worker.backends.remote_gpu import RemoteGpuBackend
from astroforge_worker.errors import (BackendUnavailable, Cancelled, RemoteJobFailed, RemoteSessionInterrupted,
                                      RemoteTimeout, RemoteUnavailable, ValidationError,
                                      ReconciliationRequired)
from astroforge_worker.jobs import run_job
from astroforge_worker.registry import Registry
from astroforge_worker.remote.bundle import build_bundle, verify_manifest, write_output_manifest
from astroforge_worker.remote.config import RemoteConfig, load_config, redact
from astroforge_worker.remote.provider import (FAILED, QUEUED, RUNNING, SUCCEEDED, JobGone, JobState, ProviderAuthError,
                                               ProviderCapabilities, ProviderQuotaError, RemoteProvider,
                                               TransientProviderError)
from astroforge_worker.remote.providers.loopback import LoopbackProvider


def _noop(*a):
    pass


class ScriptedProvider(RemoteProvider):
    """Mock provider: `script` is a list of JobState | Exception consumed by status()."""
    name = "mock"
    consumes_gpu_quota = False  # lifecycle tests; authorization is tested in test_remote_safety.py
    capabilities = ProviderCapabilities(inference=True, training=False)

    def __init__(self, script, ok=(True, ""), submit_exc=None, write=True):
        self.script, self.ok, self.submit_exc, self.write = list(script), ok, submit_exc, write
        self.submits = 0
        self.cancelled = 0
        self.fetches = 0

    def check(self):
        return self.ok

    def submit(self, bundle_dir, kind, key, grant=None):
        if self.submit_exc:
            raise self.submit_exc
        self.submits += 1
        job = json.loads((bundle_dir / "job.json").read_text(encoding="utf-8"))
        self.ident = {"key": key, "run_id": job["run_id"]}  # a real runner echoes these into its outputs
        return {"id": key}

    def status(self, handle):
        item = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(item, Exception):
            raise item
        return item

    def fetch(self, handle, dest):
        self.fetches += 1
        dest.mkdir(parents=True, exist_ok=True)
        if self.write:
            Image.fromarray(np.full((16, 16, 3), 7, np.uint8)).save(dest / "a.png")
            (dest / "result.json").write_text(json.dumps({"artifacts": [{"file": "a.png", "width": 16, "height": 16}], "meta": {},
                                                          **getattr(self, "ident", {})}))
            (dest / "status.json").write_text('{"state":"succeeded"}')
            write_output_manifest(dest)

    def cancel(self, handle):
        self.cancelled += 1


def cfg_for(tmp_path, **kw):
    return RemoteConfig(provider="loopback", state_dir=str(tmp_path / "state"), poll_interval_s=0, max_wait_s=100,
                        max_poll_failures=3, **kw)


def run_backend(tmp_path, prov, cfg=None, check=_noop, **params):
    be = RemoteGpuBackend(cfg or cfg_for(tmp_path, remote_backend="procedural-test"), prov, sleep=lambda s: None)
    reg = Registry([be])
    req = {"id": "r1", "op": "image.generate", "workspace": str(tmp_path),
           "params": {"prompt": "a cat", "backend": "remote-gpu", "allow_unvalidated": True, "width": 64, "height": 64, **params}}
    prog = []
    res = run_job(reg, req, lambda s, t: prog.append((s, t)), check)
    return res, prog


# ---- config / secrets ------------------------------------------------------------------------------------------
def test_config_rejects_secret_keys(tmp_path):
    f = tmp_path / "c.json"
    f.write_text(json.dumps({"provider": "kaggle", "api_token": "abcdef123456"}))
    with pytest.raises(ValidationError, match="secret"):
        load_config({"ASTROFORGE_REMOTE_CONFIG": str(f)})


def test_config_env_overrides_and_validation(tmp_path):
    f = tmp_path / "c.json"
    f.write_text(json.dumps({"provider": "kaggle", "kaggle_username": "u"}))
    c = load_config({"ASTROFORGE_REMOTE_CONFIG": str(f), "ASTROFORGE_REMOTE_PROVIDER": "loopback"})
    assert c.provider == "loopback" and c.kaggle_username == "u"
    with pytest.raises(ValidationError):
        load_config({"ASTROFORGE_REMOTE_PROVIDER": "paid-cloud"})


def test_default_is_not_configured():
    assert load_config({}).provider == "none"


def test_redact_masks_env_token(monkeypatch):
    monkeypatch.setenv("KAGGLE_API_TOKEN", "supersecrettoken123")
    assert "supersecrettoken123" not in redact("failed with supersecrettoken123 here")
    assert "***" in redact('{"key": "abcdef1234567890"}')


# ---- bundle ----------------------------------------------------------------------------------------------------
def test_bundle_refuses_weights_and_detects_tamper(tmp_path):
    w = tmp_path / "m.safetensors"
    w.write_bytes(b"x")
    with pytest.raises(ValidationError, match="weights"):
        build_bundle(tmp_path / "b", "inference", {}, {"m.safetensors": w}, "k")
    b = build_bundle(tmp_path / "b2", "inference", {"p": 1}, {"image.png": b"abc"}, "k")
    assert verify_manifest(b) == []
    (b / "inputs" / "image.png").write_bytes(b"zzz")
    assert any("mismatch" in p for p in verify_manifest(b))


# ---- registry / opt-in -----------------------------------------------------------------------------------------
def test_remote_never_auto_selected_and_unconfigured_is_unavailable(tmp_path):
    reg = Registry()
    with pytest.raises(BackendUnavailable):
        reg.select("image.generate")  # no allow_*: remote never chosen
    with pytest.raises(BackendUnavailable):
        reg.select("image.generate", "remote-gpu", allow_unvalidated=True)  # named, but not configured
    info = {b["name"]: b for b in reg.describe()}
    assert info["remote-gpu"]["available"] is False and info["remote-gpu"]["validated"] is False


def test_remote_requires_unvalidated_opt_in(tmp_path):
    reg = Registry([RemoteGpuBackend(cfg_for(tmp_path), ScriptedProvider([JobState(SUCCEEDED)]))])
    with pytest.raises(BackendUnavailable, match="not validated"):
        reg.select("image.generate", "remote-gpu")


# ---- lifecycle with mock provider ------------------------------------------------------------------------------
def test_success_progress_and_idempotent_reuse(tmp_path):
    p = ScriptedProvider([JobState(QUEUED), JobState(RUNNING), JobState(SUCCEEDED)])
    res, prog = run_backend(tmp_path, p)
    assert len(res["artifacts"]) == 1 and prog[0] == (1, 4) and prog[-1] == (4, 4)
    assert res["meta"]["remote_provider"] == "mock"
    res2, _ = run_backend(tmp_path, p)  # identical request: outputs reused, no second submit, no second fetch
    assert p.submits == 1 and p.fetches == 1 and len(res2["artifacts"]) == 1


def test_live_progress_forwarded(tmp_path):
    p = ScriptedProvider([JobState(RUNNING, step=2, total=4), JobState(SUCCEEDED)])
    _, prog = run_backend(tmp_path, p)
    assert (2, 4) in prog


def test_not_ready_provider(tmp_path):
    with pytest.raises(BackendUnavailable) as ei:  # registry refuses it up front, with the provider's reason
        run_backend(tmp_path, ScriptedProvider([JobState(SUCCEEDED)], ok=(False, "no creds")))
    assert "no creds" in ei.value.hint


@pytest.mark.parametrize("exc,match", [(ProviderQuotaError("quota exhausted"), "quota"), (ProviderAuthError("401"), "401")])
def test_submit_quota_and_auth_become_unavailable(tmp_path, exc, match):
    with pytest.raises(RemoteUnavailable, match=match) as ei:
        run_backend(tmp_path, ScriptedProvider([JobState(SUCCEEDED)], submit_exc=exc))
    assert ei.value.code == "backend_unavailable"
    if isinstance(exc, ProviderQuotaError):
        assert "paid" in ei.value.hint


def test_interrupted_session_then_reattach_without_resubmit(tmp_path):
    err = TransientProviderError("connection reset")
    p = ScriptedProvider([JobState(RUNNING), err, err, err])
    with pytest.raises(RemoteSessionInterrupted) as ei:
        run_backend(tmp_path, p)
    assert ei.value.code == "remote_interrupted" and "re-attach" in ei.value.hint
    p.script = [JobState(SUCCEEDED)]  # network back: same request re-attaches
    res, _ = run_backend(tmp_path, p)
    assert p.submits == 1 and len(res["artifacts"]) == 1


def test_remote_job_gone_blocks_instead_of_resubmitting(tmp_path):
    p = ScriptedProvider([JobState(RUNNING), JobGone("expired")])
    with pytest.raises(ReconciliationRequired):
        run_backend(tmp_path, p)
    p.script = [JobState(SUCCEEDED)]
    with pytest.raises(ReconciliationRequired, match="lost"):
        run_backend(tmp_path, p)
    assert p.submits == 1


def test_failed_remote_job_reports_structured_error(tmp_path):
    p = ScriptedProvider([JobState(FAILED, "boom")], write=False)
    orig = p.fetch

    def fetch(handle, dest):
        orig(handle, dest)
        (dest / "error.json").write_text(json.dumps({"code": "backend_unavailable", "message": "CUDA out of memory", "hint": "lower size"}))
    p.fetch = fetch
    with pytest.raises(RemoteJobFailed, match="CUDA out of memory") as ei:
        run_backend(tmp_path, p)
    assert ei.value.code == "remote_failed" and ei.value.hint == "lower size"


def test_timeout_keeps_job_reattachable(tmp_path):
    cfg = cfg_for(tmp_path, remote_backend="procedural-test")
    cfg.max_wait_s = -1
    p = ScriptedProvider([JobState(RUNNING)])
    with pytest.raises(RemoteTimeout) as ei:
        run_backend(tmp_path, p, cfg)
    assert "re-attach" in ei.value.hint


def test_cancel_calls_provider_and_raises_cancelled(tmp_path):
    p = ScriptedProvider([JobState(RUNNING)])
    n = {"i": 0}

    def check():
        n["i"] += 1
        if n["i"] > 2:
            raise Cancelled("job cancelled")
    with pytest.raises(Cancelled):
        run_backend(tmp_path, p, check=check)
    assert p.cancelled == 1


def test_corrupt_download_rejected(tmp_path):
    p = ScriptedProvider([JobState(SUCCEEDED)])
    orig = p.fetch

    def fetch(handle, dest):
        orig(handle, dest)
        (dest / "a.png").write_bytes(b"tampered")
    p.fetch = fetch
    with pytest.raises(RemoteJobFailed, match="integrity"):
        run_backend(tmp_path, p)


def test_bad_params_fail_before_any_remote_call(tmp_path):
    p = ScriptedProvider([JobState(SUCCEEDED)])
    cfg = cfg_for(tmp_path)  # remote_backend flux2 => local pre-validation active
    with pytest.raises(ValidationError):
        run_backend(tmp_path, p, cfg, width=100)
    assert p.submits == 0


# ---- loopback: real runner, real bundle, real fetch ------------------------------------------------------------
def test_loopback_end_to_end_inference(tmp_path):
    cfg = cfg_for(tmp_path, remote_backend="procedural-test")
    cfg.poll_interval_s = 0.05
    prov = LoopbackProvider(cfg, root=tmp_path / "lb")
    be = RemoteGpuBackend(cfg, prov)
    req = {"id": "e", "op": "image.generate", "workspace": str(tmp_path),
           "params": {"prompt": "a cat", "backend": "remote-gpu", "allow_unvalidated": True, "width": 64, "height": 64,
                      "num_images": 2, "seed": 3}}
    res = run_job(Registry([be]), req, _noop, _noop)
    assert len(res["artifacts"]) == 2 and all(Path(a["path"]).is_file() for a in res["artifacts"])
    local = run_job(Registry(), {"id": "l", "op": "image.generate", "workspace": str(tmp_path / "l"),
                                 "params": {"prompt": "a cat", "allow_test": True, "width": 64, "height": 64, "num_images": 2, "seed": 3}},
                    _noop, _noop)
    a = np.asarray(Image.open(res["artifacts"][0]["path"]))
    b = np.asarray(Image.open(local["artifacts"][0]["path"]))
    assert np.array_equal(a, b)  # remote path yields the same pixels as the local backend
