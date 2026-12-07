"""Manifest loading, wheel inspection/validation and wheelhouse verification. Host side; needs ``packaging``."""
from __future__ import annotations

import hashlib
import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from ...errors import ValidationError

MANIFEST_PATH = Path(__file__).with_name("flux2_klein.manifest.json")
WHEELHOUSE_MANIFEST = "wheelhouse-manifest.json"
MAX_WHEEL_BYTES = 450 * 1024 * 1024
MAX_TOTAL_BYTES = 1500 * 1024 * 1024
# Anything that looks like model weights/checkpoints inside a wheel is refused (wheels must contain code only).
FORBIDDEN_MEMBER_SUFFIX = {".safetensors", ".ckpt", ".pt", ".pth", ".onnx", ".gguf"}
_WHEEL_RE = re.compile(r"^(?P<name>[A-Za-z0-9_.]+)-(?P<ver>[A-Za-z0-9_.+!]+)(-(?P<build>\d[^-]*))?"
                       r"-(?P<py>[^-]+)-(?P<abi>[^-]+)-(?P<plat>[^-]+)\.whl$")


class DepsError(ValidationError):
    """Dependency bundle problem; message names the package/file, hint says how to fix it."""


def _packaging():
    try:
        import packaging.requirements as r
        import packaging.specifiers as s
        import packaging.utils as u
        import packaging.version as v
        return r, s, u, v
    except ImportError as e:  # pragma: no cover
        raise DepsError("the 'packaging' package is required for dependency checks", "pip install packaging") from e


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class Manifest:
    data: dict
    path: Path | None = None

    @property
    def target(self) -> dict:
        return self.data["target"]

    @property
    def provided(self) -> dict:
        return self.data.get("provided", {})

    @property
    def packages(self) -> list[dict]:
        return self.data.get("packages", [])

    def by_name(self) -> dict[str, dict]:
        return {norm(p["name"]): p for p in self.packages}


def validate_manifest(data: dict) -> Manifest:
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise DepsError("dependency manifest: unsupported or missing schema (expected 1)")
    t = data.get("target")
    if not isinstance(t, dict) or not all(isinstance(t.get(k), str) and t[k] for k in ("python", "implementation", "abi")) \
            or not isinstance(t.get("platforms"), list) or not t["platforms"]:
        raise DepsError("dependency manifest: 'target' needs python, implementation, abi and platforms")
    if not isinstance(data.get("requirements"), list) or not data["requirements"]:
        raise DepsError("dependency manifest: 'requirements' must be a non-empty list")
    seen = set()
    for p in data.get("packages", []):
        if not isinstance(p, dict) or not all(isinstance(p.get(k), str) and p[k] for k in ("name", "version", "filename", "sha256")):
            raise DepsError(f"dependency manifest: bad package entry {p!r}", "regenerate the lock")
        if not re.fullmatch(r"[0-9a-f]{64}", p["sha256"]):
            raise DepsError(f"dependency manifest: {p['name']} has an invalid sha256")
        if "/" in p["filename"] or "\\" in p["filename"] or not p["filename"].endswith(".whl"):
            raise DepsError(f"dependency manifest: {p['name']} filename must be a plain .whl name")
        if norm(p["name"]) in seen:
            raise DepsError(f"dependency manifest: duplicate package {p['name']}")
        seen.add(norm(p["name"]))
        if norm(p["name"]) in {norm(k) for k in data.get("provided", {})}:
            raise DepsError(f"{p['name']} is declared 'provided' (comes from Kaggle) and must not be bundled")
    return Manifest(data)


def load_manifest(path: Path | str | None = None) -> Manifest:
    p = Path(path) if path else MANIFEST_PATH
    try:
        m = validate_manifest(json.loads(p.read_text(encoding="utf-8")))
    except (OSError, ValueError) as e:
        raise DepsError(f"cannot read dependency manifest {p}: {e}") from e
    m.path = p
    return m


@dataclass
class WheelInfo:
    filename: str
    name: str
    version: str
    tags: list[tuple[str, str, str]]
    requires: list[str] = field(default_factory=list)
    sha256: str = ""
    size: int = 0


def parse_wheel_filename(fn: str):
    m = _WHEEL_RE.match(fn)
    if not m:
        raise DepsError(f"{fn}: not a valid wheel filename", "delete it; wheels are named name-version-pytag-abitag-plat.whl")
    return m


def expand_tags(m) -> list[tuple[str, str, str]]:
    return [(py, abi, pl) for py in m["py"].split(".") for abi in m["abi"].split(".") for pl in m["plat"].split(".")]


def tag_ok(tag: tuple[str, str, str], target: dict) -> bool:
    py, abi, plat = tag
    impl, pyver = target["implementation"], target["python"].replace(".", "")
    minor = int(target["python"].split(".")[1])
    m = re.fullmatch(r"(cp|py)(\d)(\d*)", py)
    if not m or m.group(2) != "3":
        return False
    if m.group(1) == "py":      # pure python: py3 or py3N with N <= target minor
        pyok = m.group(3) == "" or int(m.group(3)) <= minor
    else:                       # cpython: exact interpreter, or stable ABI (abi3) built for an older/equal minor
        pyok = (py == f"{impl}{pyver}" and abi in ("none", target["abi"], "abi3")) or                (abi == "abi3" and m.group(3) != "" and int(m.group(3)) <= minor)
    abiok = abi in ("none", "abi3", target["abi"]) if m.group(1) == "cp" else abi == "none"
    platok = plat == "any" or plat in target["platforms"]
    return pyok and abiok and platok


def inspect_wheel(path: Path, target: dict | None = None) -> WheelInfo:
    """Validate one wheel file. Raises DepsError naming the file and the reason."""
    path = Path(path)
    m = parse_wheel_filename(path.name)
    size = path.stat().st_size
    if size == 0 or size > MAX_WHEEL_BYTES:
        raise DepsError(f"{path.name}: size {size} bytes is outside the allowed range", "re-download the wheel")
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise DepsError(f"{path.name}: not a valid zip/wheel ({e})", "delete it and re-run prepare") from e
    with zf:
        bad = zf.testzip()
        if bad:
            raise DepsError(f"{path.name}: corrupt member {bad}", "delete it and re-run prepare")
        names = zf.namelist()
        for n in names:
            pp = PurePosixPath(n)
            if pp.is_absolute() or ".." in pp.parts or "\\" in n or re.match(r"^[A-Za-z]:", n):
                raise DepsError(f"{path.name}: unsafe member path {n!r}", "do not use this wheel")
            if pp.suffix.lower() in FORBIDDEN_MEMBER_SUFFIX:
                raise DepsError(f"{path.name}: contains model-weight-like file {n!r}",
                                "dependency bundles must never contain weights/checkpoints")
        meta = [n for n in names if re.fullmatch(r"[^/]+\.dist-info/METADATA", n)]
        wheel = [n for n in names if re.fullmatch(r"[^/]+\.dist-info/WHEEL", n)]
        if len(meta) != 1 or len(wheel) != 1:
            raise DepsError(f"{path.name}: missing or duplicate .dist-info METADATA/WHEEL", "not a real wheel")
        md = zf.read(meta[0]).decode("utf-8", "replace")
        wh = zf.read(wheel[0]).decode("utf-8", "replace")
    hdr = {}
    for line in md.split("\n\n", 1)[0].splitlines():
        k, _, v = line.partition(":")
        hdr.setdefault(k.strip(), []).append(v.strip())
    mname, mver = (hdr.get("Name") or [""])[0], (hdr.get("Version") or [""])[0]
    Version = _packaging()[3].Version
    try:
        same_ver = Version(mver) == Version(m["ver"].replace("_", "-"))
    except Exception:
        same_ver = mver == m["ver"]
    if norm(mname) != norm(m["name"]) or not same_ver:
        raise DepsError(f"{path.name}: filename says {m['name']} {m['ver']} but METADATA says {mname} {mver}", "do not rename wheels")
    wtags = [t.split(":", 1)[1].strip() for t in wh.splitlines() if t.lower().startswith("tag:")]
    declared = {"-".join(t) for t in expand_tags(m)}
    if not wtags or not set(wtags) <= declared:
        raise DepsError(f"{path.name}: WHEEL tags {wtags} do not match the filename", "do not rename wheels")
    info = WheelInfo(path.name, mname, mver, expand_tags(m), hdr.get("Requires-Dist", []), size=size)
    if target is not None and not any(tag_ok(t, target) for t in info.tags):
        raise DepsError(f"{path.name}: tags {sorted('-'.join(t) for t in info.tags)} are not compatible with the Kaggle target "
                        f"{target['implementation']}{target['python'].replace('.', '')} {target['platforms'][0]}",
                        "download the cp-tagged/manylinux x86_64 (or pure-python 'any') build for the target Python")
    return info


def check_closure(infos: list[WheelInfo], manifest: Manifest, installed: dict[str, str] | None = None) -> list[str]:
    """Every Requires-Dist (without extras) of every bundled wheel must be met by the bundle, a 'provided' package
    (checked against ``installed`` if given) or a marker that excludes it for the target. Returns problem strings."""
    req_m, spec_m, _u, ver_m = _packaging()
    have = {norm(i.name): i.version for i in infos}
    have.update({norm(k): v for k, v in (installed or {}).items()})
    provided = {norm(k): spec_m.SpecifierSet(v) for k, v in manifest.provided.items()}
    py = manifest.target["python"]
    env = {"python_version": py, "python_full_version": py + ".0", "sys_platform": "linux", "platform_system": "Linux",
           "platform_machine": "x86_64", "os_name": "posix", "implementation_name": "cpython",
           "platform_python_implementation": "CPython", "extra": ""}
    problems: list[str] = []
    for i in infos:
        for raw in i.requires:
            r = req_m.Requirement(raw)
            if r.marker is not None and not r.marker.evaluate(env):
                continue
            n = norm(r.name)
            if n in provided:
                if installed is not None and n not in {norm(k) for k in installed}:
                    problems.append(f"{i.name}: needs '{r.name}' which Kaggle must provide but it was not found")
                elif installed is not None and not r.specifier.contains(ver_m.Version(installed[next(k for k in installed if norm(k) == n)]), prereleases=True):
                    problems.append(f"{i.name}: needs {r} but Kaggle provides {installed[next(k for k in installed if norm(k) == n)]}")
                continue
            if n not in have:
                problems.append(f"{i.name} requires {r} but no wheel for '{r.name}' is in the bundle")
            elif not r.specifier.contains(ver_m.Version(have[n]), prereleases=True):
                problems.append(f"{i.name} requires {r} but the bundle has {r.name} {have[n]}")
    return problems


def verify_wheelhouse(directory: Path, manifest: Manifest, installed: dict[str, str] | None = None) -> list[str]:
    """Compare a wheel directory with the lock. Returns ALL problems (empty = bundle is complete, valid and consistent)."""
    d = Path(directory)
    problems: list[str] = []
    if not manifest.packages:
        return ["manifest has no locked packages: run `python -m astroforge_worker.remote.deps lock` first"]
    on_disk = {p.name: p for p in d.glob("*.whl")} if d.is_dir() else {}
    if not d.is_dir():
        return [f"wheel directory {d} does not exist: run `python -m astroforge_worker.remote.deps prepare`"]
    infos: list[WheelInfo] = []
    total = 0
    for pkg in manifest.packages:
        p = on_disk.pop(pkg["filename"], None)
        if p is None:
            problems.append(f"MISSING wheel: {pkg['filename']} ({pkg['name']}=={pkg['version']})")
            continue
        total += p.stat().st_size
        digest = sha256_file(p)
        if digest != pkg["sha256"]:
            problems.append(f"{pkg['filename']}: sha256 mismatch (expected {pkg['sha256'][:12]}.., got {digest[:12]}..)")
            continue
        try:
            info = inspect_wheel(p, manifest.target)
        except DepsError as e:
            problems.append(e.message)
            continue
        if norm(info.name) != norm(pkg["name"]) or info.version != pkg["version"]:
            problems.append(f"{pkg['filename']}: contains {info.name} {info.version}, lock says {pkg['name']} {pkg['version']}")
        info.sha256 = digest
        infos.append(info)
    for extra in sorted(on_disk):
        problems.append(f"UNLISTED wheel not in the lock: {extra}")
    if total > MAX_TOTAL_BYTES:
        problems.append(f"bundle is {total} bytes, over the {MAX_TOTAL_BYTES} limit")
    if not problems:
        problems += check_closure(infos, manifest, installed)
    return problems
