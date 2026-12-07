"""Kaggle provider against a FAKE `kaggle` CLI (no account, no network) and the training foundation."""
import json
import subprocess
from pathlib import Path

import pytest

from astroforge_worker.errors import RemoteUnavailable, ValidationError
from astroforge_worker.remote.config import RemoteConfig
from astroforge_worker.remote.ledger import Grant
from astroforge_worker.remote.provider import (CANCELLED, FAILED, QUEUED, RUNNING, SUCCEEDED, JobGone, ProviderAuthError,
                                               ProviderQuotaError, TransientProviderError)
from astroforge_worker.remote.providers.kaggle import KaggleProvider
from astroforge_worker.remote.providers.loopback import LoopbackProvider
from astroforge_worker.remote.training import TrainingSpec, run_training


class FakeCli:
    def __init__(self, replies=None):
        self.calls, self.replies, self.meta = [], replies or {}, {}

    def __call__(self, args):
        self.calls.append(args)
        if args[:2] == ["kernels", "push"]:
            self.meta = json.loads((Path(args[args.index("-p") + 1]) / "kernel-metadata.json").read_text())
            self.script = (Path(args[args.index("-p") + 1]) / "run.py").read_text()
        key = " ".join(args[:2])
        rc, out, err = self.replies.get(key, (0, "", ""))
        return subprocess.CompletedProcess(args, rc, out, err)


def kcfg(**kw):
    return RemoteConfig(provider="kaggle", kaggle_username="me", kaggle_weights_dataset="me/flux-weights",
                        kaggle_wheels_dataset="me/af-wheels", **kw)


def test_submit_builds_private_gpu_kernel_without_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("KAGGLE_API_TOKEN", "supersecrettoken123")
    cli = FakeCli({"datasets status": (0, "ready", ""), "kernels status": (1, "404 Not Found", "")})
    prov = KaggleProvider(kcfg(), runner=cli)
    b = tmp_path / "b"
    b.mkdir()
    (b / "job.json").write_text("{}")
    h = prov.submit(b, "inference", "abc123", grant=Grant("abc123"))
    assert [c[:2] for c in cli.calls] == [["kernels", "status"], ["datasets", "create"], ["datasets", "status"], ["kernels", "push"]]
    m = cli.meta
    assert m["is_private"] is True and m["enable_gpu"] is True and m["enable_internet"] is False
    assert m["dataset_sources"] == ["me/af-abc123", "me/flux-weights", "me/af-wheels"]
    assert "supersecrettoken123" not in json.dumps(m) + cli.script and h["kernel"] == "me/af-abc123"
    assert "supersecrettoken123" not in cli.script and "/kaggle/input" in cli.script


@pytest.mark.parametrize("text,state", [('status "KernelWorkerStatus.COMPLETE"', SUCCEEDED), ("RUNNING", RUNNING),
                                        ("QUEUED", QUEUED), ("ERROR", FAILED), ("CANCEL_ACKNOWLEDGED", CANCELLED)])
def test_status_mapping(text, state):
    prov = KaggleProvider(kcfg(), runner=FakeCli({"kernels status": (0, text, "")}))
    assert prov.status({"kernel": "me/x"}).state == state


@pytest.mark.parametrize("err,exc", [("401 Unauthorized", ProviderAuthError), ("GPU quota exceeded", ProviderQuotaError),
                                     ("404 Not Found", JobGone), ("connection reset", TransientProviderError)])
def test_error_classification_and_redaction(monkeypatch, err, exc):
    monkeypatch.setenv("KAGGLE_API_TOKEN", "supersecrettoken123")
    prov = KaggleProvider(kcfg(), runner=FakeCli({"kernels status": (1, "", err + " supersecrettoken123")}))
    with pytest.raises(exc) as ei:
        prov.status({"kernel": "me/x"})
    assert "supersecrettoken123" not in str(ei.value)


def test_check_reports_missing_pieces(monkeypatch, tmp_path):
    monkeypatch.delenv("KAGGLE_API_TOKEN", raising=False)
    monkeypatch.delenv("KAGGLE_KEY", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert "username" in KaggleProvider(RemoteConfig(provider="kaggle"), runner=FakeCli()).check()[1]
    assert "credentials" in KaggleProvider(kcfg(), runner=FakeCli()).check()[1]
    monkeypatch.setenv("KAGGLE_API_TOKEN", "x" * 12)
    assert KaggleProvider(kcfg(), runner=FakeCli()).check() == (True, "")
    assert "weights" in KaggleProvider(RemoteConfig(provider="kaggle", kaggle_username="me"), runner=FakeCli()).check()[1]


def test_kaggle_cancel_is_honest_and_capabilities_declared():
    prov = KaggleProvider(kcfg(), runner=FakeCli())
    with pytest.raises(NotImplementedError):
        prov.cancel({"kernel": "me/x"})
    assert prov.capabilities.live_progress is False and prov.capabilities.interactive is False


def test_fetch_copies_out_dir(tmp_path):
    def runner(args):
        if args[:2] == ["kernels", "output"]:
            out = Path(args[args.index("-p") + 1]) / "out"
            out.mkdir()
            (out / "result.json").write_text("{}")
        return subprocess.CompletedProcess(args, 0, "", "")
    KaggleProvider(kcfg(), runner=runner).fetch({"kernel": "me/x"}, tmp_path / "d")
    assert (tmp_path / "d" / "result.json").is_file()


# ---- training foundation ---------------------------------------------------------------------------------------
def tcfg(tmp_path):
    return RemoteConfig(provider="loopback", state_dir=str(tmp_path / "s"), checkpoint_dir=str(tmp_path / "ckpt"),
                        poll_interval_s=0.05, max_wait_s=60)


def test_noop_training_installs_verified_checkpoints_outside_source(tmp_path):
    cfg = tcfg(tmp_path)
    res = run_training(LoopbackProvider(cfg, root=tmp_path / "lb"), cfg, tmp_path, TrainingSpec("noop-test", {"steps": 3}))
    assert len(res["files"]) == 3 and all(str(tmp_path / "ckpt") in f for f in res["files"])
    assert res["meta"]["steps_done"] == 3 and "no model" in res["meta"]["warning"]


def test_training_resume_from_checkpoint(tmp_path):
    cfg = tcfg(tmp_path)
    prov = LoopbackProvider(cfg, root=tmp_path / "lb")
    res = run_training(prov, cfg, tmp_path, TrainingSpec("noop-test", {"steps": 5}, resume_from="ck.json"),
                       inputs={"ck.json": json.dumps({"step": 3}).encode()})
    assert res["meta"]["resumed_from_step"] == 3 and len(res["files"]) == 2
    with pytest.raises(ValidationError, match="resume_from"):
        run_training(prov, cfg, tmp_path, TrainingSpec("noop-test", resume_from="missing.json"))


def test_training_rejected_for_inference_only_provider_and_bad_ckpt_dir(tmp_path):
    cfg = tcfg(tmp_path)
    prov = LoopbackProvider(cfg, root=tmp_path / "lb")
    prov.capabilities = type(prov.capabilities)(inference=True, training=False)
    with pytest.raises(RemoteUnavailable, match="does not support training"):
        run_training(prov, cfg, tmp_path, TrainingSpec("noop-test"))
    import astroforge_worker
    cfg.checkpoint_dir = str(Path(astroforge_worker.__file__).parent / "ckpts")
    with pytest.raises(ValidationError, match="source tree"):
        run_training(LoopbackProvider(cfg, root=tmp_path / "lb2"), cfg, tmp_path, TrainingSpec("noop-test"))


def test_unknown_trainer_reports_structured_remote_failure(tmp_path):
    from astroforge_worker.errors import RemoteJobFailed
    cfg = tcfg(tmp_path)
    with pytest.raises(RemoteJobFailed, match="unknown trainer"):
        run_training(LoopbackProvider(cfg, root=tmp_path / "lb"), cfg, tmp_path, TrainingSpec("lora-sdxl"))


# ---- Task 06 hardening --------------------------------------------------------------------------------------------
def _bundle(tmp_path):
    b = tmp_path / "b"
    b.mkdir()
    (b / "job.json").write_text("{}")
    return b


def test_status_ignores_words_inside_kernel_ref():
    prov = KaggleProvider(RemoteConfig(provider="kaggle", kaggle_username="errorfailcomplete", kaggle_weights_dataset="a/b"),
                          runner=FakeCli({"kernels status": (0, 'errorfailcomplete/af-1 has status "KernelWorkerStatus.RUNNING"', "")}))
    assert prov.status({"kernel": "errorfailcomplete/af-1"}).state == RUNNING


def test_submit_reattaches_to_live_kernel_without_pushing(tmp_path):
    cli = FakeCli({"kernels status": (0, 'x has status "KernelWorkerStatus.RUNNING"', "")})
    h = KaggleProvider(kcfg(), runner=cli).submit(_bundle(tmp_path), "inference", "abc123", grant=Grant("abc123"))
    assert h["kernel"] == "me/af-abc123" and [c[:2] for c in cli.calls] == [["kernels", "status"]]


def test_submit_existing_dataset_creates_new_version(tmp_path):
    cli = FakeCli({"kernels status": (1, "404 Not Found", ""), "datasets create": (1, "", "Dataset already exists"),
                   "datasets status": (0, "ready", "")})
    KaggleProvider(kcfg(), runner=cli).submit(_bundle(tmp_path), "inference", "abc123", grant=Grant("abc123"))
    assert ["datasets", "version"] == [c[:2] for c in cli.calls][2]
    assert cli.calls[-1][:2] == ["kernels", "push"]


def test_submit_waits_for_dataset_and_gives_up(tmp_path):
    cli = FakeCli({"kernels status": (1, "404 Not Found", ""), "datasets status": (0, "pending", "")})
    slept = []
    prov = KaggleProvider(kcfg(), runner=cli, sleep=slept.append, dataset_wait_s=30)
    with pytest.raises(TransientProviderError, match="not ready"):
        prov.submit(_bundle(tmp_path), "inference", "abc123", grant=Grant("abc123"))
    assert slept and ["kernels", "push"] not in [c[:2] for c in cli.calls]


def test_missing_weights_dataset_is_config_error_not_job_gone(tmp_path):
    cli = FakeCli({"kernels status": (1, "404 Not Found", ""), "datasets status": (0, "ready", ""),
                   "kernels push": (1, "", "404 Not Found: dataset me/flux-weights")})
    with pytest.raises(ProviderAuthError, match="could not find"):
        KaggleProvider(kcfg(), runner=cli).submit(_bundle(tmp_path), "inference", "abc123", grant=Grant("abc123"))


def test_kernel_script_locates_mounts_by_content():
    from astroforge_worker.remote.providers.kaggle import _KERNEL_SCRIPT
    src = _KERNEL_SCRIPT.format(key="k1")
    compile(src, "run.py", "exec")
    assert "model_index.json" in src and "k1" in src


def test_redaction_covers_kaggle_json(monkeypatch, tmp_path):
    from astroforge_worker.remote.config import redact
    (tmp_path / ".kaggle").mkdir()
    (tmp_path / ".kaggle" / "kaggle.json").write_text('{"username":"me","key":"legacykey123456"}')
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert "legacykey123456" not in redact("boom legacykey123456 end")


def test_cli_never_inherits_stdin(monkeypatch):
    seen = {}
    def fake_run(cmd, **kw):
        seen.update(kw)
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(subprocess, "run", fake_run)
    KaggleProvider(kcfg())._default_runner(["kernels", "status", "me/x"])
    assert seen["stdin"] is subprocess.DEVNULL


def test_remote_backend_cannot_recurse(monkeypatch):
    from astroforge_worker.remote.config import load_config
    with pytest.raises(ValidationError):
        load_config({"ASTROFORGE_REMOTE_BACKEND": "remote-gpu"})


def test_runner_failure_behind_complete_kernel_keeps_structured_error(tmp_path):
    """Kaggle reports COMPLETE when run.py exits 0 even if the runner failed; error.json must still surface."""
    from astroforge_worker.errors import RemoteJobFailed
    from astroforge_worker.remote.provider import JobState, RemoteProvider, ProviderCapabilities
    from astroforge_worker.remote.bundle import write_output_manifest
    from astroforge_worker.remote.session import execute

    class P(RemoteProvider):
        name, capabilities, consumes_gpu_quota = "fake", ProviderCapabilities(), False
        def check(self): return True, ""
        def submit(self, b, k, key, grant=None): return {"x": 1}
        def status(self, h): return JobState(SUCCEEDED, "kernel complete")
        def fetch(self, h, dest):
            dest.mkdir(parents=True)
            (dest / "error.json").write_text(json.dumps({"code": "backend_unavailable", "message": "diffusers missing", "hint": "h"}))
            (dest / "status.json").write_text(json.dumps({"state": "failed"}))
            write_output_manifest(dest)
        def cancel(self, h): pass
    cfg = RemoteConfig(provider="kaggle", state_dir=str(tmp_path / "s"), poll_interval_s=0)
    with pytest.raises(RemoteJobFailed, match="diffusers missing"):
        execute(P(), cfg, tmp_path, "inference", {"op": "x"}, {}, lambda a, b: None, lambda: None, sleep=lambda s: None)


def test_checkpoint_path_traversal_from_remote_is_refused(tmp_path):
    from astroforge_worker.remote import training as T
    cfg = RemoteConfig(provider="loopback", state_dir=str(tmp_path / "s"), checkpoint_dir=str(tmp_path / "ckpt"))
    out = tmp_path / "job" / "out"
    out.mkdir(parents=True)
    (out / "manifest.json").write_text(json.dumps({"files": {}}))
    prov = LoopbackProvider(cfg, root=tmp_path / "lb")
    orig = T.execute
    T.execute = lambda *a, **k: (out, {"checkpoints": ["checkpoints/../../evil.bin"], "meta": {}})
    try:
        with pytest.raises(ValidationError, match="unsafe"):
            run_training(prov, cfg, tmp_path, TrainingSpec("noop-test"))
    finally:
        T.execute = orig
    assert not (tmp_path / "evil.bin").exists()
