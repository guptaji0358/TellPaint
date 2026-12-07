"""Tests never see the real home directory, Kaggle credentials or remote configuration, and cannot run a real kaggle CLI."""
import os
from pathlib import Path

import pytest

from astroforge_worker.remote.providers import kaggle


@pytest.fixture(autouse=True)
def isolated_remote_environment(tmp_path_factory, monkeypatch):
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setattr(Path, "home", lambda: home)
    for name in list(os.environ):
        if name.startswith(("KAGGLE", "ASTROFORGE_REMOTE", "ASTROFORGE_KAGGLE", "ASTROFORGE_PREFLIGHT")):
            monkeypatch.delenv(name)
    real = kaggle.subprocess.run

    def guarded(cmd, *a, **k):
        if isinstance(cmd, (list, tuple)) and Path(str(cmd[0])).stem.lower() == "kaggle":
            raise AssertionError("tests must not run the real kaggle CLI")
        return real(cmd, *a, **k)

    monkeypatch.setattr(kaggle.subprocess, "run", guarded)
