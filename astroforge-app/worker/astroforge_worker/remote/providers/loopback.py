"""Loopback provider: executes the REAL remote runner in a local subprocess. Not a GPU, not a cloud. It exists to
exercise the whole bundle -> submit -> poll -> fetch -> verify path (and the runner) without any provider account."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from ..config import RemoteConfig
from ..provider import (CANCELLED, FAILED, QUEUED, RUNNING, SUCCEEDED, UNKNOWN, JobGone, JobState, ProviderCapabilities,
                        RemoteProvider)

_WORKER_DIR = Path(__file__).resolve().parents[3]  # .../worker (parent of astroforge_worker)


class LoopbackProvider(RemoteProvider):
    name = "loopback"
    consumes_gpu_quota = False  # local subprocess
    capabilities = ProviderCapabilities(inference=True, training=True, live_progress=True,
                                        notes=["local subprocess; no GPU; for tests and development only"])

    def __init__(self, cfg: RemoteConfig, root: Path | None = None):
        self.cfg = cfg
        self.root = Path(root) if root else Path(tempfile.gettempdir()) / "astroforge-loopback"
        self._procs: dict[str, subprocess.Popen] = {}

    def check(self):
        return True, ""

    def submit(self, bundle_dir, kind, key, grant=None):
        run = self.root / key
        if run.exists():
            shutil.rmtree(run)
        (run / "bundle").parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(bundle_dir, run / "bundle")
        (run / "out").mkdir()
        self._procs[key] = subprocess.Popen(
            [sys.executable, "-m", "astroforge_worker.remote.runner", str(run / "bundle"), str(run / "out")],
            cwd=_WORKER_DIR, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"provider": self.name, "key": key, "run_dir": str(run)}

    def status(self, handle):
        out = Path(handle["run_dir"]) / "out"
        if not out.exists():
            raise JobGone("loopback run directory is gone")
        st = out / "status.json"
        if st.is_file():
            state = json.loads(st.read_text())["state"]
            return JobState({"succeeded": SUCCEEDED, "failed": FAILED, "cancelled": CANCELLED}.get(state, UNKNOWN), state)
        p = self._procs.get(handle["key"])
        if p is None:
            return JobState(UNKNOWN, "runner process not tracked and no status file")
        if p.poll() is not None:  # exited without a status file => crashed
            return JobState(FAILED, f"runner exited with code {p.returncode} without a status file")
        step = total = None
        ev = out / "events.jsonl"
        if ev.is_file():
            for line in ev.read_text().splitlines():
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("event") == "progress":
                    step, total = e["step"], e["total"]
        return JobState(RUNNING if (ev.is_file()) else QUEUED, "", step, total)

    def fetch(self, handle, dest):
        src = Path(handle["run_dir"]) / "out"
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dest, dirs_exist_ok=True)

    def cancel(self, handle):
        out = Path(handle["run_dir"]) / "out"
        if out.exists():
            (out / "CANCEL").write_text("1")
        p = self._procs.get(handle["key"])
        if p and p.poll() is None:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
