"""Cancellation and export, with mocked execution only (no GPU, no real inference, no weights).

Covers: cancel before execution, cancel of a queued job over the real JSON-lines protocol, cancel of a
running (mocked, multi-step) job with no partial output, and export of a finished result that reopens
with the expected dimensions and format.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from tellpaint_worker.errors import Cancelled
from tellpaint_worker.jobs import run_job
from tellpaint_worker.registry import Registry

WORKER_DIR = Path(__file__).resolve().parents[1]


def _gen_req(ws: Path, job_id: str, **extra) -> dict:
    params = {"prompt": "test", "width": 64, "height": 64, "backend": "procedural-test", "allow_test": True,
              "out_dir": "outputs", "num_images": 1, "seed": 7}
    params.update(extra)
    return {"id": job_id, "op": "image.generate", "workspace": str(ws), "params": params}


def _always_cancel():
    raise Cancelled("job cancelled")


def _outputs(ws: Path) -> list[Path]:
    d = ws / "outputs"
    return sorted(d.glob("*.png")) if d.exists() else []


def test_cancel_before_execution_produces_no_output(tmp_path):
    with pytest.raises(Cancelled):
        run_job(Registry(), _gen_req(tmp_path, "pre1"), lambda s, t: None, _always_cancel)
    assert _outputs(tmp_path) == []


def test_cancel_running_job_stops_between_steps_and_leaves_no_partial_output(tmp_path):
    # Three images; cancel is raised as soon as the first step has reported progress.
    state = {"steps": 0}

    def progress(step, total):
        state["steps"] = step

    def check():
        if state["steps"] >= 1:
            raise Cancelled("job cancelled")

    with pytest.raises(Cancelled):
        run_job(Registry(), _gen_req(tmp_path, "run1", num_images=3), progress, check)
    assert state["steps"] == 1, "the job must stop after the first step, not run to completion"
    assert _outputs(tmp_path) == [], "no partial artifacts may be written for a cancelled job"


def test_cancel_before_run_is_ignored_so_a_later_run_with_the_same_id_is_not_poisoned(tmp_path):
    """A cancel for an ID that is not live is a stale cancel (commit e383cd7): it must not affect the next run.

    Send cancel before run on the real worker stdin; the run is accepted and completes normally."""
    req = _gen_req(tmp_path, "q1")
    lines = [json.dumps({"cmd": "cancel", "id": "q1"}), json.dumps({"cmd": "run", **req}),
             json.dumps({"cmd": "shutdown"})]
    # Not `-I`: isolated mode drops the cwd from sys.path, so the package would not import.
    p = subprocess.run([sys.executable, "-m", "tellpaint_worker"], input="\n".join(lines) + "\n",
                       capture_output=True, text=True, cwd=str(WORKER_DIR), timeout=120)
    assert p.returncode == 0, p.stderr
    events = [json.loads(x) for x in p.stdout.splitlines() if x.strip()]
    job_events = [e for e in events if e.get("id") == "q1"]
    assert job_events[-1]["event"] == "result", job_events
    assert not [e for e in job_events if e["event"] == "error"], job_events


def test_export_reopens_with_expected_dimensions_and_format(tmp_path):
    res = run_job(Registry(), _gen_req(tmp_path, "exp1", width=128, height=72), lambda s, t: None,
                  lambda: None)
    assert len(res["artifacts"]) == 1
    art = res["artifacts"][0]
    assert art["width"] == 128 and art["height"] == 72
    with Image.open(art["path"]) as im:
        assert im.format == "PNG"
        assert im.size == (128, 72)
        im.load()  # full decode proves the file is complete, not truncated
