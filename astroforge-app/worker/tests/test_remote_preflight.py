"""Kaggle preflight: report logic, local run of the real probes, submission safety. No network, GPU or weights."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from astroforge_worker.remote import preflight as pf
from astroforge_worker.remote import preflight_cli
from astroforge_worker.remote.bundle import verify_manifest
from astroforge_worker.remote.config import RemoteConfig
from astroforge_worker.remote.deps import kernel_setup as ks
from astroforge_worker.remote.ledger import Grant
from astroforge_worker.remote.providers.kaggle import KaggleProvider

T4 = {"index": 0, "name": "Tesla T4", "capability": "7.5", "arch": "sm_75", "vram_total_gib": 14.74, "vram_free_gib": 14.6}
HW = {"python": "3.13.1", "abi": "cp313", "torch": "2.9.0", "torch_cuda": "12.8", "cuda_available": True, "gpus": [T4, T4],
      "arch_supported": True, "bf16": {"native": False, "is_bf16_supported": True, "tensor_op": "ok"},
      "fp16": {"tensor_op": "ok"}, "adapter_dtype": "bfloat16", "ram_gib": 31.3, "nvidia_smi": []}
IMPORTS = {k: {"ok": True} for k in ("torch", "numpy", "PIL", "cv2", "diffusers", "Flux2KleinPipeline")}
MODEL = {"discovered": "/kaggle/input/w", "weights_gib": 13.0, "available": True, "reason": "", "missing": None}
DEPS = {"installed": ["diffusers==0.43.0"], "already_in_image": 3}
WEIGHTS = {"repo_id": "r", "revision": "v", "checks": [{"id": "integrity", "status": "PASS", "detail": "ok"}]}


def fake_probe(**over):
    table = {"hardware": HW, "imports": IMPORTS, "model": MODEL, "weights": WEIGHTS, **over}
    return lambda name, env: table[name]


def run(tmp_path, probe=None, install=lambda r, s: dict(DEPS)):
    return pf.collect(tmp_path, tmp_path / "site", probe=probe or fake_probe(),
                      smoke=lambda env: {"ok": True, "events": ["ready", "capabilities"]}, install=install)


def by_id(rep):
    return {c["id"]: c for c in rep["checks"]}


def test_all_good_report_passes_and_notes_non_native_bf16(tmp_path):
    rep = run(tmp_path)
    assert rep["result"] == "pass" and rep["blockers"] == []
    assert "not native" in by_id(rep)["adapter_dtype"]["detail"]
    assert rep["inference_run"] is False and rep["weights_loaded"] is False


def test_small_gpu_and_missing_model_are_blockers(tmp_path):
    hw = {**HW, "gpus": [{**T4, "vram_total_gib": 8.0}], "arch_supported": False, "arch_error": "no kernels for sm_60"}
    rep = run(tmp_path, fake_probe(hardware=hw, model={**MODEL, "discovered": None}))
    ids = {b.split(":")[0] for b in rep["blockers"]}
    assert {"vram", "gpu_arch", "model_discovery"} <= ids and rep["result"] == "blocked"


def test_failed_install_skips_dependent_checks_but_keeps_hardware(tmp_path):
    def boom(r, s):
        raise ks.SetupError("no offline wheel dataset is attached", "attach it")
    rep = run(tmp_path, install=boom)
    c = by_id(rep)
    assert c["offline_install"]["status"] == "FAIL" and c["vram"]["status"] == "PASS"
    assert c["flux2_pipeline_import"]["status"] == c["worker_protocol"]["status"] == "SKIP"
    assert rep["result"] == "blocked"


def test_real_probes_and_protocol_on_this_machine(tmp_path):
    """Real child processes: model discovery on a tiny fake snapshot and the actual worker protocol."""
    snap = tmp_path / "input" / "weights"
    (snap / "vae").mkdir(parents=True)
    (snap / "model_index.json").write_text(json.dumps({"vae": ["diffusers", "AutoencoderKL"]}))
    (snap / "vae" / "x.safetensors").write_bytes(b"0" * 16)
    rep = pf.collect(tmp_path / "input", tmp_path / "site", install=lambda r, s: dict(DEPS))
    assert rep["model"]["discovered"] == str(snap) and rep["model"]["gpu_bytes_allocated"] == 0
    assert rep["model"]["validated"] is False
    assert rep["protocol"]["ok"], rep["protocol"]
    assert rep["hardware"]["python"].startswith(f"{sys.version_info[0]}.{sys.version_info[1]}")


class FakeCli:
    def __init__(self, status=(1, "404 Not Found"), keep: Path | None = None):
        self.calls, self.status, self.keep, self.meta, self.script = [], status, keep, {}, ""

    def __call__(self, args):
        self.calls.append(args[:2])
        rc, out = 0, ""
        if args[:2] == ["kernels", "status"]:
            rc, out = self.status
        elif args[:2] == ["datasets", "status"]:
            out = "ready"
        elif args[:2] == ["datasets", "create"] and self.keep:
            shutil.copytree(args[args.index("-p") + 1], self.keep)
        elif args[:2] == ["kernels", "push"]:
            d = Path(args[args.index("-p") + 1])
            self.meta = json.loads((d / "kernel-metadata.json").read_text())
            self.script, self.timeout = (d / "run.py").read_text(), args[args.index("-t") + 1]
        return subprocess.CompletedProcess(args, rc, out, "")


def cfg(**kw):
    base = dict(provider="kaggle", kaggle_username="me", kaggle_wheels_dataset="me/wheels", kaggle_enable_internet=True)
    return RemoteConfig(**{**base, **kw})


@pytest.fixture
def creds(monkeypatch):
    monkeypatch.setenv("KAGGLE_API_TOKEN", "supersecrettoken123")


def test_plan_and_unapproved_submit_never_touch_the_cli(creds, capsys):
    cli = FakeCli()
    prov = KaggleProvider(cfg(), runner=cli)
    assert preflight_cli.main(["plan"], cfg(), prov) == 0
    assert preflight_cli.main(["submit"], cfg(), prov) == 2
    assert cli.calls == [] and "supersecrettoken123" not in capsys.readouterr().out
    with pytest.raises(SystemExit):  # an abbreviated flag is not approval
        preflight_cli.main(["submit", "--approve"], cfg(), prov)
    assert cli.calls == []


def test_approved_submit_is_private_offline_and_time_capped(creds):
    cli = FakeCli()
    assert preflight_cli.main(["submit", "--approve-gpu-quota"], cfg(), KaggleProvider(cfg(), runner=cli)) == 0
    m = cli.meta
    assert m["enable_internet"] is False and m["is_private"] is True and m["enable_gpu"] is True  # internet forced off
    assert m["dataset_sources"] == ["me/af-preflight", "me/wheels"] and cli.timeout == "900"
    assert "supersecrettoken123" not in cli.script + json.dumps(m)


def test_live_run_is_not_duplicated(creds):
    cli = FakeCli(status=(0, "RUNNING"))
    assert preflight_cli.main(["submit", "--approve-gpu-quota"], cfg(), KaggleProvider(cfg(), runner=cli)) == 0
    assert cli.calls == [["kernels", "status"]]


def test_generated_kernel_script_runs_locally(creds, tmp_path):
    """Run exactly what would be pushed, with /kaggle redirected: no wheels attached, so a structured blocked report."""
    root, work = tmp_path / "input", tmp_path / "working"
    cli = FakeCli(keep=root / "af-preflight-ds")
    KaggleProvider(cfg(), runner=cli).submit_preflight("run123", grant=Grant("preflight"))
    script = cli.script.replace('ROOT = "/kaggle/input"', f"ROOT = {str(root)!r}").replace("/kaggle/working", work.as_posix()).replace("/tmp/af_site", (work / "site").as_posix())
    script = script.replace('"--run-id", RUN_ID', f'"--run-id", RUN_ID, "--root", {str(root)!r}')
    (tmp_path / "run.py").write_text(script)
    p = subprocess.run([sys.executable, str(tmp_path / "run.py")], capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stderr
    rep = json.loads((work / "out" / "preflight.json").read_text())
    assert rep["run_id"] == "run123" and rep["result"] == "blocked"
    assert any(b.startswith("offline_install") for b in rep["blockers"])
    assert verify_manifest(work / "out") == []


class ScriptedCli(FakeCli):
    """FakeCli with fixed (exit code, output) answers for chosen commands."""

    def __init__(self, answers: dict):
        super().__init__()
        self.answers = answers

    def __call__(self, args):
        res = super().__call__(args)
        rc, out = self.answers.get(" ".join(args[:2]), (res.returncode, res.stdout))
        return subprocess.CompletedProcess(args, rc, out, "")


def test_second_preflight_reuses_the_existing_dataset(creds):
    """Message text as raised by the Kaggle CLI source for a taken slug."""
    cli = ScriptedCli({"datasets create": (1, 'Dataset creation error: The requested slug "af-preflight" is already '
                                              'in use by a dataset. Please choose another slug.')})
    assert preflight_cli.main(["submit", "--approve-gpu-quota"], cfg(), KaggleProvider(cfg(), runner=cli)) == 0
    assert ["datasets", "version"] in cli.calls and ["kernels", "push"] in cli.calls


def test_unattached_dataset_warning_reaches_the_user(creds, capsys):
    """The CLI exits 0 when it pushes a kernel without one of its datasets."""
    cli = ScriptedCli({"kernels push": (0, "The following are not valid dataset sources and could not be added to the "
                                           "kernel: ['me/wheels']\nKernel version 1 successfully pushed.")})
    assert preflight_cli.main(["submit", "--approve-gpu-quota"], cfg(), KaggleProvider(cfg(), runner=cli)) == 0
    said = json.loads(capsys.readouterr().out)
    assert said["started"] is True and any("me/wheels" in w for w in said["warnings"])
