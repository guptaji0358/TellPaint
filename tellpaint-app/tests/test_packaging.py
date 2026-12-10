"""Clean installation: build both packages from a COPY of the sources into an isolated target and use them from an
unrelated working directory. Proves package data, imports, dependency separation and cwd independence.
Offline: --no-deps --no-index --no-build-isolation (needs setuptools in the running interpreter)."""
import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _toml(p):
    return tomllib.loads((ROOT / p).read_text(encoding="utf-8"))


def test_dependency_separation_in_metadata():
    worker, desktop = _toml("worker/pyproject.toml")["project"], _toml("desktop/pyproject.toml")["project"]
    wdeps = " ".join(worker["dependencies"] + sum(worker["optional-dependencies"].values(), [])).lower()
    ddeps = " ".join(desktop["dependencies"]).lower()
    assert "pyside" not in wdeps and "qt" not in wdeps
    for heavy in ("torch", "diffusers", "transformers", "accelerate", "onnx"):
        assert heavy not in ddeps
    assert any(d.startswith("tellpaint-worker") for d in desktop["dependencies"])


@pytest.fixture(scope="module")
def installed(tmp_path_factory):
    pytest.importorskip("setuptools")
    base = tmp_path_factory.mktemp("clean_install")
    ignore = shutil.ignore_patterns("tests", "__pycache__", ".pytest_cache", "build", "*.egg-info")
    for name in ("worker", "desktop"):
        shutil.copytree(ROOT / name, base / "src" / name, ignore=ignore)
    target = base / "site"
    for name in ("worker", "desktop"):
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--no-deps", "--no-index", "--no-build-isolation",
                            "--disable-pip-version-check", "--target", str(target), str(base / "src" / name)],
                           capture_output=True, text=True, timeout=300)
        assert r.returncode == 0, r.stdout + r.stderr
    return target, base / "elsewhere"


def _run(installed, code):
    target, cwd = installed
    cwd.mkdir(exist_ok=True)
    env = {**os.environ, "PYTHONPATH": str(target), "QT_QPA_PLATFORM": "offscreen"}
    return subprocess.run([sys.executable, "-P", "-c", code], cwd=cwd, env=env, capture_output=True, text=True, timeout=120)


def test_installed_packages_import_from_target_and_carry_data(installed):
    target, _ = installed
    r = _run(installed, "import json,sys,pathlib,tellpaint_worker,tellpaint_desktop.__main__ as m;"
             "from tellpaint_worker import app_controller;"
             "print(json.dumps({'w':tellpaint_worker.__file__,'d':m.__file__,'qml':m.QML_MAIN.is_file(),"
             "'root':m.locate_worker_root(),"
             "'heavy':[x for x in ('torch','cv2','PIL','diffusers','PySide6') if x in sys.modules],"
             "'data':(pathlib.Path(tellpaint_worker.__file__).parent/'remote'/'deps'/'flux2_klein.manifest.json').is_file()}))")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["w"].startswith(str(target)) and out["d"].startswith(str(target))
    assert out["qml"] and out["data"] and out["heavy"] == [] and out["root"][0] == str(target)
    assert not (target / "tests").exists()


def test_installed_worker_launches_via_transport_from_unrelated_cwd(installed):
    code = ("import time;from tellpaint_worker.app_controller import SubprocessTransport as T;"
            "import sys;t=T(sys.executable, sys.path[0] if False else None);"
            "t.send({'cmd':'capabilities'});"
            "ev=None\nfor _ in range(200):\n ev=t.next_event(0.1)\n if ev and ev.get('event')=='capabilities':break\n"
            "print(sorted(b['name'] for b in ev['backends']));print(t.close(10))")
    r = _run(installed, code)
    assert r.returncode == 0, r.stderr
    assert "flux2-klein-4b" in r.stdout and r.stdout.strip().endswith("True")
