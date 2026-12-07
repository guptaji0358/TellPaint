"""Offline dependency packaging: manifest, wheel validation, compatibility, missing/invalid wheels, offline install
simulation, kernel setup and Kaggle bundle construction. Synthetic wheels only: no network, no weights, no GPU."""
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

pytest.importorskip("packaging")

from astroforge_worker.remote.config import RemoteConfig  # noqa: E402
from astroforge_worker.remote.ledger import Grant  # noqa: E402
from astroforge_worker.remote.deps import core, kernel_setup, prepare as P  # noqa: E402
from astroforge_worker.remote.deps.core import DepsError, inspect_wheel, load_manifest, validate_manifest, verify_wheelhouse  # noqa: E402
from astroforge_worker.remote.providers.kaggle import KaggleProvider  # noqa: E402

TARGET = {"python": "3.13", "implementation": "cp", "abi": "cp313", "platforms": ["manylinux_2_28_x86_64", "manylinux_2_17_x86_64"]}


def make_wheel(d: Path, name: str, ver: str, requires=(), tag="py3-none-any", extra=None) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    fn = f"{name}-{ver}-{tag}.whl"
    di = f"{name}-{ver}.dist-info"
    md = f"Metadata-Version: 2.1\nName: {name}\nVersion: {ver}\n" + "".join(f"Requires-Dist: {r}\n" for r in requires)
    with zipfile.ZipFile(d / fn, "w") as z:
        z.writestr(f"{name}/__init__.py", f"__version__ = '{ver}'\n")
        z.writestr(f"{di}/METADATA", md)
        z.writestr(f"{di}/WHEEL", "Wheel-Version: 1.0\n" + "".join(f"Tag: {t}\n" for t in _tags(tag)))
        for k, v in (extra or {}).items():
            z.writestr(k, v)
        z.writestr(f"{di}/RECORD", "")
    return d / fn


def _tags(tag):
    py, abi, plat = tag.split("-")
    return [f"{a}-{b}-{c}" for a in py.split(".") for b in abi.split(".") for c in plat.split(".")]


def lock_entry(w: Path, name, ver):
    return {"name": name, "version": ver, "filename": w.name, "sha256": hashlib.sha256(w.read_bytes()).hexdigest()}


@pytest.fixture
def house(tmp_path):
    wd = tmp_path / "wh"
    a = make_wheel(wd, "alpha", "1.0", ["beta>=2", "torch>=2.6", "win_only; sys_platform == 'win32'"])
    b = make_wheel(wd, "beta", "2.1", [], tag="cp313-cp313-manylinux_2_17_x86_64")
    data = {"schema": 1, "name": "t", "target": TARGET, "provided": {"torch": ">=2.6"}, "requirements": ["alpha"],
            "packages": [lock_entry(a, "alpha", "1.0"), lock_entry(b, "beta", "2.1")]}
    return wd, validate_manifest(data), a, b


# ---- manifest -----------------------------------------------------------------------------------------------------
def test_shipped_manifest_is_valid_locked_and_has_no_torch_or_weights():
    m = load_manifest()
    names = {core.norm(p["name"]) for p in m.packages}
    assert {"diffusers", "transformers", "accelerate", "safetensors", "huggingface-hub", "tokenizers", "numpy"} <= names
    assert "torch" not in names and "torch" in m.provided
    assert all(len(p["sha256"]) == 64 and p["filename"].endswith(".whl") for p in m.packages)
    assert m.target["abi"] == "cp313"


@pytest.mark.parametrize("mut,msg", [
    (lambda d: d.update(schema=2), "schema"),
    (lambda d: d["target"].pop("abi"), "target"),
    (lambda d: d.update(requirements=[]), "requirements"),
    (lambda d: d["packages"].append({"name": "x", "version": "1", "filename": "../x.whl", "sha256": "a" * 64}), "filename"),
    (lambda d: d["packages"].append({"name": "x", "version": "1", "filename": "x.whl", "sha256": "zz"}), "sha256"),
    (lambda d: d["packages"].append({"name": "torch", "version": "2", "filename": "t.whl", "sha256": "a" * 64}), "provided"),
])
def test_manifest_rejects_bad_input(house, mut, msg):
    d = json.loads(json.dumps(house[1].data))
    mut(d)
    with pytest.raises(DepsError, match=msg):
        validate_manifest(d)


# ---- wheel validation / compatibility -----------------------------------------------------------------------------
def test_good_wheelhouse_verifies_and_closure_ok(house):
    wd, m, *_ = house
    assert verify_wheelhouse(wd, m, installed={"torch": "2.8.0+cu126"}) == []


def test_missing_wheel_detected(house):
    wd, m, a, b = house
    b.unlink()
    probs = verify_wheelhouse(wd, m)
    assert any("MISSING" in p and b.name in p for p in probs)


def test_unlisted_wheel_detected(house):
    wd, m, *_ = house
    make_wheel(wd, "gamma", "1")
    assert any("UNLISTED" in p and "gamma" in p for p in verify_wheelhouse(wd, m))


def test_corrupt_and_tampered_wheels_rejected(house):
    wd, m, a, b = house
    b.write_bytes(b"not a zip")
    probs = verify_wheelhouse(wd, m)
    assert any("sha256 mismatch" in p for p in probs)
    with pytest.raises(DepsError, match="not a valid"):
        inspect_wheel(b)


def test_wrong_python_or_platform_rejected(tmp_path):
    for tag in ("cp312-cp312-manylinux_2_17_x86_64", "cp313-cp313-win_amd64", "cp313-cp313-manylinux_2_17_aarch64"):
        w = make_wheel(tmp_path, "pkg", "1", tag=tag)
        with pytest.raises(DepsError, match="not compatible"):
            inspect_wheel(w, TARGET)
    ok = [make_wheel(tmp_path / "ok", "p", "1", tag=t) for t in ("py3-none-any", "cp313-cp313-manylinux_2_28_x86_64", "cp310-abi3-manylinux_2_17_x86_64", "cp36-abi3-manylinux_2_17_x86_64")]
    assert all(inspect_wheel(w, TARGET).name == "p" for w in ok)
    with pytest.raises(DepsError, match="not compatible"):  # abi3 built for a NEWER python than the target
        inspect_wheel(make_wheel(tmp_path / "n", "p", "1", tag="cp314-abi3-manylinux_2_17_x86_64"), TARGET)


def test_invalid_wheel_contents_rejected(tmp_path):
    with pytest.raises(DepsError, match="weight"):
        inspect_wheel(make_wheel(tmp_path / "a", "w", "1", extra={"w/model.safetensors": "x"}))
    with pytest.raises(DepsError, match="unsafe"):
        inspect_wheel(make_wheel(tmp_path / "b", "w", "1", extra={"../evil.py": "x"}))
    bad = make_wheel(tmp_path / "c", "w", "1")
    bad.rename(bad.with_name("w-9.9-py3-none-any.whl"))  # renamed: filename lies about METADATA
    with pytest.raises(DepsError, match="METADATA"):
        inspect_wheel(bad.with_name("w-9.9-py3-none-any.whl"))
    (tmp_path / "junk.whl").write_bytes(b"x")
    with pytest.raises(DepsError, match="valid wheel filename"):
        inspect_wheel(tmp_path / "junk.whl")


def test_closure_conflicts_reported(house):
    wd, m, a, b = house
    assert any("Kaggle provides 2.1.0" in p for p in verify_wheelhouse(wd, m, installed={"torch": "2.1.0"}))
    assert any("not found" in p for p in verify_wheelhouse(wd, m, installed={}))
    infos = [inspect_wheel(a, TARGET)]
    probs = core.check_closure(infos, m)
    assert any("no wheel for 'beta'" in p for p in probs)
    old = make_wheel(wd.parent / "old", "beta", "1.0")
    assert any("requires beta>=2" in p for p in core.check_closure([infos[0], inspect_wheel(old)], m))


# ---- lock / prepare / offline simulation / dataset ------------------------------------------------------------------
def _report(items):
    return {"install": [{"metadata": {"name": n, "version": v, "requires_dist": r},
                         "download_info": {"url": f"https://files/{n}-{v}-py3-none-any.whl", "archive_info": {"hashes": {"sha256": "a" * 64}}}}
                        for n, v, r in items]}


def test_lock_from_report_prunes_provided_packages_and_markers():
    m = validate_manifest({"schema": 1, "name": "t", "target": TARGET, "provided": {"torch": ">=2.6"}, "requirements": ["alpha"]})
    rep = _report([("alpha", "1.0", ["beta", "torch>=2.6", "winonly; sys_platform == 'win32'"]), ("beta", "2.0", []),
                   ("torch", "2.8", ["sympy"]), ("sympy", "1", []), ("winonly", "1", [])])
    names = [p["name"] for p in P.lock_from_report(rep, m)]
    assert names == ["alpha", "beta"]  # torch and torch-only deps (sympy) are not bundled


def test_prepare_uses_hash_pinned_binary_only_offline_flags_and_verifies(house, tmp_path):
    wd, m, *_ = house
    calls = []

    def fake_pip(args):
        calls.append(args)
        dest = Path(args[args.index("-d") + 1])
        for f in wd.glob("*.whl"):
            (dest / f.name).write_bytes(f.read_bytes())
        return subprocess.CompletedProcess(args, 0, "", "")
    out = tmp_path / "out"
    doc = P.prepare(m, out, runner=fake_pip)
    a = calls[0]
    assert a[0] == "download" and "--no-deps" in a and "--require-hashes" in a and "--only-binary=:all:" in a
    assert a[a.index("--abi") + 1] == "cp313" and "torch" not in " ".join(a)
    assert set(doc["files"]) == {f.name for f in wd.glob("*.whl")} and (out / core.WHEELHOUSE_MANIFEST).is_file()
    with pytest.raises(DepsError, match="not empty"):
        P.prepare(m, out, runner=fake_pip)


def test_prepare_rejects_tampered_download(house, tmp_path):
    wd, m, a, b = house

    def evil(args):
        dest = Path(args[args.index("-d") + 1])
        for f in wd.glob("*.whl"):
            (dest / f.name).write_bytes(f.read_bytes())
        (dest / a.name).write_bytes((dest / a.name).read_bytes() + b"x")
        return subprocess.CompletedProcess(args, 0, "", "")
    with pytest.raises(DepsError, match="failed verification"):
        P.prepare(m, tmp_path / "o", runner=evil)


def test_prepare_requires_lock():
    m = validate_manifest({"schema": 1, "name": "t", "target": TARGET, "requirements": ["a"]})
    with pytest.raises(DepsError, match="not locked"):
        P.prepare(m, Path("x"), runner=lambda a: None)


def test_offline_install_simulation_with_real_pip_no_index(tmp_path):
    """Pure-python synthetic wheels through the REAL pip with --no-index: proves the simulation is truly offline."""
    wd = tmp_path / "wh"
    a = make_wheel(wd, "alpha", "1.0")
    m = validate_manifest({"schema": 1, "name": "t", "target": TARGET, "requirements": ["alpha"], "packages": [lock_entry(a, "alpha", "1.0")]})
    assert P.simulate_offline_install(m, wd) == []
    make_wheel(wd, "stray", "1")
    assert any("UNLISTED" in p for p in P.simulate_offline_install(m, wd))


def test_simulation_reports_pip_failure(house):
    wd, m, *_ = house
    probs = P.simulate_offline_install(m, wd, runner=lambda a: subprocess.CompletedProcess(a, 1, "", "No matching distribution"))
    assert probs and "simulation failed" in probs[0]


def test_dataset_dir_contains_only_wheels_manifest_and_metadata(house, tmp_path):
    wd, m, *_ = house
    P.write_wheelhouse_manifest(wd, m)
    out = P.build_dataset_dir(m, wd, tmp_path / "ds", "me", "af-wheels")
    names = {p.name for p in out.iterdir()}
    assert names == {*(f.name for f in wd.glob("*.whl")), core.WHEELHOUSE_MANIFEST, "dataset-metadata.json"}
    assert json.loads((out / "dataset-metadata.json").read_text())["id"] == "me/af-wheels"
    assert not any(n.endswith((".safetensors", ".ckpt", ".pt", ".bin", ".onnx")) for n in names)


# ---- kernel-side setup (runs on Kaggle; here against a fake /kaggle/input) -----------------------------------------
def _input_root(tmp_path, house, abi="cp313"):
    wd, m, *_ = house
    doc = P.write_wheelhouse_manifest(wd, m)
    doc["target"] = {**doc["target"], "abi": abi}
    (wd / core.WHEELHOUSE_MANIFEST).write_text(json.dumps(doc))
    root = tmp_path / "input" / "datasets" / "me"
    root.mkdir(parents=True)
    wd.rename(root / "af-wheels")
    return tmp_path / "input", root / "af-wheels", doc


def test_kernel_setup_missing_dataset_has_clear_message(tmp_path):
    with pytest.raises(kernel_setup.SetupError, match="no offline wheel dataset") as e:
        kernel_setup.find_wheelhouse(tmp_path)
    assert "ASTROFORGE_KAGGLE_WHEELS_DATASET" in e.value.hint


def test_kernel_setup_detects_missing_corrupt_and_wrong_python(tmp_path, house):
    root, wh, doc = _input_root(tmp_path, house)
    kernel_setup.verify_files(wh, doc)
    (wh / "beta-2.1-cp313-cp313-manylinux_2_17_x86_64.whl").write_bytes(b"x")
    with pytest.raises(kernel_setup.SetupError, match="invalid files"):
        kernel_setup.verify_files(wh, doc)
    (wh / "alpha-1.0-py3-none-any.whl").unlink()
    with pytest.raises(kernel_setup.SetupError, match="missing wheels: alpha"):
        kernel_setup.verify_files(wh, doc)
    doc["target"]["abi"] = "cp399"
    with pytest.raises(kernel_setup.SetupError, match="cp399"):
        kernel_setup.verify_files(wh, doc)


def test_kernel_setup_provided_torch_check(monkeypatch):
    monkeypatch.setattr(kernel_setup.metadata, "version", lambda n: "2.1.0+cu121")
    with pytest.raises(kernel_setup.SetupError, match="torch 2.1.0"):
        kernel_setup.check_provided({"provided": {"torch": ">=2.6"}})
    monkeypatch.setattr(kernel_setup.metadata, "version", lambda n: "2.8.0+cu126")
    assert kernel_setup.check_provided({"provided": {"torch": ">=2.6"}}) == {"torch": "2.8.0+cu126"}


def test_kernel_setup_install_is_offline_and_targeted(tmp_path, house, monkeypatch):
    root, wh, doc = _input_root(tmp_path, house)
    seen = {}

    def runner(cmd, **kw):
        seen.update(cmd=cmd, env=kw["env"])
        return subprocess.CompletedProcess(cmd, 0, "", "")
    todo = kernel_setup.install(wh, doc, tmp_path / "site", runner=runner)
    c = seen["cmd"]
    assert "--no-index" in c and "--no-deps" in c and c[c.index("--target") + 1] == str(tmp_path / "site")
    assert seen["env"]["PIP_NO_INDEX"] == "1" and sorted(todo) == ["alpha==1.0", "beta==2.1"]
    with pytest.raises(kernel_setup.SetupError, match="offline pip install failed"):
        kernel_setup.install(wh, doc, tmp_path / "s2", runner=lambda c, **k: subprocess.CompletedProcess(c, 1, "", "boom"))


def test_kernel_setup_main_writes_structured_error(tmp_path):
    out = tmp_path / "out"
    rc = kernel_setup.main(["x", str(out), str(tmp_path / "site"), "--root", str(tmp_path / "nothing")])
    assert rc == 1
    err = json.loads((out / "error.json").read_text())
    assert err["code"] == "backend_unavailable" and "wheel dataset" in err["message"]
    assert json.loads((out / "status.json").read_text())["state"] == "failed"
    from astroforge_worker.remote.bundle import verify_manifest
    assert verify_manifest(out) == []


def test_kernel_setup_real_offline_install_and_import(tmp_path):
    """Full path with real pip --no-index into a private target, then a fresh interpreter imports it."""
    wd = tmp_path / "wh"
    a = make_wheel(wd, "alpha", "1.0")
    tgt = {"python": f"{sys.version_info[0]}.{sys.version_info[1]}", "implementation": "cp",
           "abi": f"cp{sys.version_info[0]}{sys.version_info[1]}", "platforms": ["manylinux_2_28_x86_64"]}
    m = validate_manifest({"schema": 1, "name": "t", "target": tgt, "requirements": ["alpha"], "packages": [lock_entry(a, "alpha", "1.0")]})
    doc = P.write_wheelhouse_manifest(wd, m)
    site = tmp_path / "site"
    assert kernel_setup.install(wd, doc, site) == ["alpha==1.0"]
    assert kernel_setup.check_imports(site, ["alpha"]) == {"alpha": "1.0"}
    with pytest.raises(kernel_setup.SetupError, match="do not import"):
        kernel_setup.check_imports(site, ["nonexistent_pkg_zz"])


# ---- Kaggle bundle construction / config / provider integration -------------------------------------------------------
class FakeCli:
    def __init__(self, status=(1, "404 Not Found", "")):
        self.calls, self.status = [], status

    def __call__(self, args):
        self.calls.append(args)
        if args[:2] == ["kernels", "push"]:
            kd = Path(args[args.index("-p") + 1])
            self.meta, self.script = json.loads((kd / "kernel-metadata.json").read_text()), (kd / "run.py").read_text()
        if args[:2] == ["datasets", "create"]:
            ds = Path(args[args.index("-p") + 1])
            self.ds_files = sorted(str(p.relative_to(ds)).replace("\\", "/") for p in ds.rglob("*") if p.is_file())
        rc, out, err = {"kernels status": self.status, "datasets status": (0, "ready", "")}.get(" ".join(args[:2]), (0, "", ""))
        return subprocess.CompletedProcess(args, rc, out, err)


def _submit(tmp_path, **cfgkw):
    cli = FakeCli()
    b = tmp_path / "b"
    b.mkdir()
    (b / "job.json").write_text("{}")
    cfg = RemoteConfig(provider="kaggle", kaggle_username="me", kaggle_weights_dataset="me/w", **cfgkw)
    KaggleProvider(cfg, runner=cli).submit(b, "inference", "k1", grant=Grant("k1"))
    return cli


def test_kaggle_bundle_attaches_wheels_dataset_and_enables_offline_setup(tmp_path):
    cli = _submit(tmp_path, kaggle_wheels_dataset="me/af-wheels")
    assert cli.meta["dataset_sources"] == ["me/af-k1", "me/w", "me/af-wheels"] and cli.meta["enable_internet"] is False
    assert "USE_WHEELS = \"1\" == \"1\"" in cli.script and "kernel_setup" in cli.script
    compile(cli.script, "run.py", "exec")
    assert any(f.endswith("code/astroforge_worker/remote/deps/kernel_setup.py") for f in cli.ds_files)
    assert any(f.endswith("deps/flux2_klein.manifest.json") for f in cli.ds_files)
    assert not any(f.endswith((".whl", ".safetensors", ".ckpt")) for f in cli.ds_files)  # wheels never ride in the per-job dataset


def test_kaggle_without_wheels_dataset_keeps_previous_behaviour(tmp_path):
    cli = _submit(tmp_path, kaggle_enable_internet=True)
    assert cli.meta["dataset_sources"] == ["me/af-k1", "me/w"] and 'USE_WHEELS = "0" == "1"' in cli.script


def test_doctor_check_demands_wheels_when_offline(monkeypatch, tmp_path):
    monkeypatch.setenv("KAGGLE_API_TOKEN", "x" * 12)
    base = dict(provider="kaggle", kaggle_username="me", kaggle_weights_dataset="me/w")
    ok, why = KaggleProvider(RemoteConfig(**base), runner=FakeCli()).check()
    assert not ok and "kaggle_wheels_dataset" in why and "docs/REMOTE_GPU.md" in why
    assert KaggleProvider(RemoteConfig(**base, kaggle_wheels_dataset="me/x"), runner=FakeCli()).check() == (True, "")
    assert KaggleProvider(RemoteConfig(**base, kaggle_enable_internet=True), runner=FakeCli()).check() == (True, "")
    assert KaggleProvider(RemoteConfig(**base, remote_backend="procedural"), runner=FakeCli()).check() == (True, "")


def test_wheels_dataset_env_var(tmp_path):
    from astroforge_worker.remote.config import load_config
    assert load_config({"ASTROFORGE_KAGGLE_WHEELS_DATASET": "me/af-wheels"}).kaggle_wheels_dataset == "me/af-wheels"
