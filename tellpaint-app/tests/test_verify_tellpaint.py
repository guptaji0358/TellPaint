"""Regression tests for the engine freshness/rebuild/test logic in scripts/verify_tellpaint.py.

Everything runs against a temporary engine tree with compiler and binary execution faked: no g++, no real engine."""
import importlib.util
import os
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("verify_tellpaint", ROOT / "scripts" / "verify_tellpaint.py")
verify = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify)

NOW = time.time()
OLD = NOW - 1000          # binaries older than the sources below
SRC = NOW - 500           # source files: newer than OLD binaries, older than fresh ones


class FakeWorld:
    """Stands in for subprocess.run: records every call and answers compile and test-binary invocations."""

    def __init__(self, tmp: Path):
        self.app = tmp
        self.calls: list[str] = []
        self.build_rc = 0
        self.build_stderr = ""
        self.touch_on_build = True   # a successful compile produces a new binary
        self.test_rc = 0

    def run(self, cmd, cwd=None, **kwargs):
        if cmd[0] == "g++":
            self.calls.append("build:" + cmd[-1])
            if self.build_rc:
                return subprocess.CompletedProcess(cmd, self.build_rc, "", self.build_stderr)
            if self.touch_on_build:
                out = Path(cwd) / cmd[-1]
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(b"rebuilt")
                os.utime(out, (NOW + 5, NOW + 5))
            return subprocess.CompletedProcess(cmd, 0, "", "")
        self.calls.append("test:" + Path(cmd[0]).name)
        return subprocess.CompletedProcess(cmd, self.test_rc, "engine tests output", "")

    def builds(self):
        return [c for c in self.calls if c.startswith("build:")]

    def tests(self):
        return [c for c in self.calls if c.startswith("test:")]


@pytest.fixture
def world(tmp_path, monkeypatch):
    w = FakeWorld(tmp_path)
    (tmp_path / "engine/src").mkdir(parents=True)
    (tmp_path / "engine/tests").mkdir(parents=True)
    (tmp_path / "engine/build").mkdir(parents=True)
    for src in ("engine/src/main.cpp", "engine/tests/engine_tests.cpp"):
        (tmp_path / src).write_text("// source", encoding="utf-8")
        os.utime(tmp_path / src, (SRC, SRC))
    monkeypatch.setattr(verify, "APP", tmp_path)
    monkeypatch.setattr(verify.subprocess, "run", w.run)
    monkeypatch.setattr(verify.shutil, "which", lambda name: "C:/mingw/g++.exe" if name == "g++" else None)
    return w


def _binaries(app: Path, when: float):
    for name in ("engine/build/engine_tests.exe", "engine/build/tellpaint-engine.exe"):
        p = app / name
        p.write_bytes(b"old binary")
        os.utime(p, (when, when))


def _engine(world_):
    return verify.run_check("engine_unit", verify.CHECKS["engine_unit"])


def test_fresh_binaries_run_without_rebuild(world):
    _binaries(world.app, NOW)
    rec = _engine(world)
    assert rec["status"] == "PASS"
    assert rec["freshness"] == "fresh"
    assert world.builds() == []
    assert world.tests() == ["test:engine_tests.exe"]


def test_stale_binary_is_rebuilt_before_unit_tests_run(world):
    _binaries(world.app, OLD)
    rec = _engine(world)
    assert rec["status"] == "PASS"
    assert rec["freshness"] == "rebuilt"
    assert world.calls == ["build:build/engine_tests.exe", "build:build/tellpaint-engine.exe",
                           "test:engine_tests.exe"]


def test_stale_binary_never_passes_when_rebuild_is_ineffective(world):
    world.touch_on_build = False          # compiler reports success but binary stays old
    _binaries(world.app, OLD)
    rec = _engine(world)
    assert rec["status"] == "FAIL"
    assert "still stale after rebuild" in rec["reason"]
    assert world.tests() == []            # tests must not run against a stale binary


def test_rebuild_failure_is_fail_with_compiler_diagnostics(world):
    world.build_rc = 1
    world.build_stderr = "engine/src/main.cpp:3:1: error: expected ';' before '}' token"
    _binaries(world.app, OLD)
    rec = _engine(world)
    assert rec["status"] == "FAIL"
    assert rec["freshness"] == "rebuild_failed"
    assert "expected ';'" in rec["reason"]
    assert world.tests() == []            # tests never run after a failed rebuild


def test_missing_compiler_with_stale_binary_is_not_available(world, monkeypatch):
    monkeypatch.setattr(verify.shutil, "which", lambda name: None)
    _binaries(world.app, OLD)
    rec = _engine(world)
    assert rec["status"] == "NOT AVAILABLE"
    assert world.calls == []              # nothing compiled, nothing executed


def test_missing_binaries_with_compiler_trigger_rebuild(world):
    rec = _engine(world)                  # no binaries written at all
    assert rec["status"] == "PASS"
    assert rec["freshness"] == "rebuilt"
    assert len(world.builds()) == 2


def test_missing_binaries_and_missing_compiler_is_not_available(world, monkeypatch):
    monkeypatch.setattr(verify.shutil, "which", lambda name: None)
    rec = _engine(world)
    assert rec["status"] == "NOT AVAILABLE"
    assert world.calls == []


def test_fresh_binary_with_missing_compiler_still_runs(world, monkeypatch):
    monkeypatch.setattr(verify.shutil, "which", lambda name: None)
    _binaries(world.app, NOW)
    rec = _engine(world)
    assert rec["status"] == "PASS"
    assert rec["freshness"] == "fresh"


def test_failing_unit_tests_on_fresh_binary_are_fail(world):
    world.test_rc = 1
    _binaries(world.app, NOW)
    rec = _engine(world)
    assert rec["status"] == "FAIL"
    assert rec["freshness"] == "fresh"
    assert rec["reason"].startswith("exit 1")


def test_missing_build_dir_is_created_before_compiling(world):
    """Clean checkout: engine/build/ does not exist. The output dir must be created before g++ runs."""
    import shutil
    shutil.rmtree(world.app / "engine/build")
    seen = []
    real_run = world.run

    def run_checking_dir(cmd, cwd=None, **kwargs):
        if cmd[0] == "g++":
            seen.append((world.app / "engine/build").is_dir())
        return real_run(cmd, cwd=cwd, **kwargs)

    world.app.joinpath("engine").mkdir(exist_ok=True)
    verify.subprocess.run = run_checking_dir
    ok, diag = verify.rebuild(verify.CHECKS["engine_unit"])
    assert ok, diag
    assert seen == [True, True]
    assert (world.app / "engine/build/engine_tests.exe").is_file()


def test_pass_always_reports_a_fresh_or_rebuilt_binary(world):
    """Freshness and test results come from one decision, so PASS can never sit beside a stale-binary reason."""
    for state, when in (("fresh", NOW), ("stale", OLD)):
        _binaries(world.app, when)
        rec = _engine(world)
        if rec["status"] == "PASS":
            assert rec["freshness"] in ("fresh", "rebuilt"), state
            assert "stale" not in rec["reason"] and "older" not in rec["reason"]
