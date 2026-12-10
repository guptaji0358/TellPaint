"""Shared fakes of the GPU validation tests: tiny synthetic dataset, fake probes. No GPU, weights or network."""
import hashlib
import json
import struct
from pathlib import Path

from tellpaint_worker.remote import validation as v
from tellpaint_worker.remote.deps.core import load_manifest
from tellpaint_worker.remote.weights import core, prepare

REAL = core.load_pin()
LOCK = load_manifest()
CONFIG_KEYS = {"transformer/config.json": ("_class_name", "transformer"), "vae/config.json": ("_class_name", "vae"),
               "scheduler/scheduler_config.json": ("_class_name", "scheduler"),
               "text_encoder/config.json": ("architectures", "text_encoder")}


def safetensors(name: str, elements: int = 8) -> bytes:
    head = json.dumps({"w": {"dtype": "BF16", "shape": [elements], "data_offsets": [0, 16]},
                       "__metadata__": {"file": name}}).encode()
    return struct.pack("<Q", len(head)) + head + b"\0" * 16


def content(name: str) -> bytes:
    classes = REAL["component_classes"]
    if name == "model_index.json":
        return json.dumps({"_class_name": REAL["pipeline_class"], **{c: ["lib", k] for c, k in classes.items()}}).encode()
    if name.endswith(".safetensors.index.json"):
        return json.dumps({"weight_map": {"a": "model-00001-of-00002.safetensors",
                                          "b": "model-00002-of-00002.safetensors"}}).encode()
    if name.endswith(".safetensors"):
        return safetensors(name)
    if name in CONFIG_KEYS:
        key, comp = CONFIG_KEYS[name]
        value = [classes[comp]] if key == "architectures" else classes[comp]
        return json.dumps({key: value, "file": name}).encode()
    if name == "tokenizer/tokenizer_config.json":
        return b'{"model_max_length": 512}'
    return ("fake " + name).encode()


def make_pin() -> dict:
    pin = json.loads(json.dumps(REAL))
    for name, f in pin["files"].items():
        data = content(name)
        f.update(size=len(data), sha256=hashlib.sha256(data).hexdigest(),
                 git_sha1=hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest())
    return pin


def make_dataset(tmp: Path, pin: dict) -> Path:
    """<tmp>/input/weights: a prepared dataset as it would be mounted."""
    src = tmp / "source"
    for name in pin["files"]:
        (src / name).parent.mkdir(parents=True, exist_ok=True)
        (src / name).write_bytes(content(name))
    prepare.build_dataset_dir(src, tmp / "input" / "weights", "me", core.DEFAULT_SLUG, pin)
    return tmp / "input" / "weights"


def rewrite(path: Path, data: bytes) -> None:
    path.unlink()   # the folder may hold hard links to the source
    path.write_bytes(data)


GPU = {"index": 0, "name": "Tesla T4", "capability": "7.5", "arch": "sm_75", "vram_total_gib": 14.74,
       "vram_free_gib": 14.6}
HW = {"python": "3.13.1", "abi": "cp313", "platform": "Linux-6.6-x86_64", "cpu": "x86_64", "cpu_count": 4,
      "ram_gib": 31.3, "ram_available_gib": 29.0, "torch": "2.9.0+cu128", "torch_cuda": "12.8", "cuda_available": True,
      "arch_list": ["sm_75"], "gpus": [GPU], "arch_supported": True, "adapter_dtype": "bfloat16", "nvidia_smi": [],
      "bf16": {"native": False, "is_bf16_supported": True, "tensor_op": "ok"}, "fp16": {"tensor_op": "ok"}}
NO_GPU = {**HW, "gpus": [], "cuda_available": False, "arch_supported": False, "adapter_dtype": None}
LIBS = {"libraries": {"libcuda.so.1": "ok", "libnvidia-ml.so.1": "ok"}, "torch_cuda": "12.8", "cudnn": 91002}
PACKAGES = {p["name"].lower().replace("_", "-"): p["version"] for p in LOCK.packages}
IMPORTS = {k: {"ok": True} for k in ("torch", "numpy", "PIL", "cv2", "diffusers", "Flux2KleinPipeline")}
COMPONENTS = {"tokenizer": {"ok": True, "class": "Qwen2TokenizerFast"},
              "scheduler": {"ok": True, "class": "FlowMatchEulerDiscreteScheduler"}}


def probe(**over):
    table = {"hardware": HW, "cuda_libs": LIBS, "packages": PACKAGES, "imports": IMPORTS, "components": COMPONENTS,
             **over}
    return lambda name, env, timeout: table[name]


def install(root, site, timeout=None):
    return {"wheelhouse": str(root), "wheels": 44, "installed": [], "already_in_image": 44, "provided": {}}


def options(pin: dict, **over) -> dict:
    return {"pin": pin, "lock": LOCK, "probe": probe(), "install": install, "wheels": lambda p, lock, inst: [],
            "disk": lambda p: 50.0, **over}


def run(ds_root: Path, pin: dict, **over) -> dict:
    return v.validate(ds_root, ds_root.parent / "site", **options(pin, **over))


def status(rep: dict) -> dict:
    return {c["id"]: c["status"] for c in rep["checks"]}


def detail(rep: dict, cid: str) -> str:
    return next(c["detail"] for c in rep["checks"] if c["id"] == cid)
