"""Model-loading prerequisites of the GPU validation. Reads configs and safetensors HEADERS only: loads no model."""
from __future__ import annotations

import json
import struct
from pathlib import Path

from .validation_report import FAILED, PASSED, WARNING
from .weights import core

# Assumptions of the estimate, NOT measurements. enable_model_cpu_offload keeps one component on the GPU at a time
# while all of them stay in system RAM.
VRAM_HEADROOM_GIB = 2.0   # activations, latents, CUDA context
RAM_OVERHEAD_GIB = 4.0    # interpreter, libraries, loading buffers
WEIGHT_COMPONENTS = ("text_encoder", "transformer", "vae")
_DTYPE_BYTES = {"F64": 8, "F32": 4, "F16": 2, "BF16": 2, "I64": 8, "I32": 4, "I16": 2, "I8": 1, "U8": 1, "BOOL": 1}
_MAX_HEADER = 100 * 1024 * 1024


def loaded_bytes(path: Path) -> int:
    """Bytes the tensors of one safetensors file take after floating point tensors are cast to a 16-bit dtype."""
    with open(path, "rb") as f:
        raw = f.read(8)
        n = struct.unpack("<Q", raw)[0] if len(raw) == 8 else 0
        if not 0 < n <= _MAX_HEADER:
            raise ValueError(f"{path.name}: not a safetensors file")
        header = json.loads(f.read(n))
    total = 0
    for name, t in header.items():
        if name == "__metadata__":
            continue
        count = 1
        for dim in t["shape"]:
            count *= int(dim)
        dtype = t["dtype"]
        total += count * (2 if dtype.startswith(("F", "BF")) else _DTYPE_BYTES[dtype])
    return total


def check_configs(folder: Path, pin: dict) -> list[str]:
    """Each component's own config must name the class the pin expects."""
    classes = pin["component_classes"]
    problems = []
    for rel, component, key in (("transformer/config.json", "transformer", "_class_name"),
                                ("vae/config.json", "vae", "_class_name"),
                                ("scheduler/scheduler_config.json", "scheduler", "_class_name"),
                                ("text_encoder/config.json", "text_encoder", "architectures"),
                                ("tokenizer/tokenizer_config.json", "tokenizer", "")):
        try:
            doc = json.loads((folder / rel).read_text(encoding="utf-8"))
            if not isinstance(doc, dict):
                raise ValueError("not a JSON object")
        except (OSError, ValueError) as e:
            problems.append(f"{rel}: unreadable ({e})")
            continue
        got = doc.get(key)
        if key and classes[component] not in (got if isinstance(got, list) else [got]):
            problems.append(f"{rel}: {key} is {got!r}, expected {classes[component]}")
    return problems


def check_prerequisites(folder: Path, pin: dict, add, out: dict, hw: dict, min_vram: float, min_ram: float) -> None:
    compat = core.compat_problems(folder, pin)  # the adapter's own completeness and model_index rules
    paths = compat + [f"MISSING path: {c}/" for c in pin["component_classes"] if not (folder / c).is_dir()]
    add("component_paths", FAILED if paths else PASSED, "; ".join(paths[:6]) or "layout accepted by the adapter")
    configs = check_configs(folder, pin)
    add("component_configs", FAILED if configs else PASSED,
        "; ".join(configs[:6]) or "component configs name the expected classes")

    # precision and device: what Flux2KleinBackend would pick, proven by a small tensor op in the hardware probe
    dtype = hw.get("adapter_dtype")
    used = "bf16" if dtype == "bfloat16" else "fp16"
    out.update(device="cuda:0", adapter_dtype=dtype, loading_strategy="from_pretrained + enable_model_cpu_offload")
    if not dtype:
        add("precision", FAILED, "no usable CUDA device, so no precision can be chosen; CPU is not a fallback")
    else:
        op = (hw.get(used) or {}).get("tensor_op")
        native = used != "bf16" or (hw.get("bf16") or {}).get("native")
        add("precision", FAILED if op != "ok" else PASSED if native else WARNING,
            f"{dtype} on cuda:0, tensor op: {op}" + ("" if native else "; bf16 is emulated on this GPU"))

    gib = 2 ** 30
    sizes: dict[str, float] = {}
    try:
        for comp in WEIGHT_COMPONENTS:
            shards = sorted((folder / comp).glob("*.safetensors"))
            if not shards:
                raise ValueError(f"no safetensors files in {comp}/")
            sizes[comp] = sum(loaded_bytes(p) for p in shards) / gib
    except (OSError, ValueError, KeyError, TypeError, struct.error) as e:
        add("memory_estimate", FAILED, f"cannot read the weight headers: {e!r}")
        return
    gpus = hw.get("gpus") or []
    vram_free = gpus[0]["vram_free_gib"] if gpus else 0.0
    ram = hw.get("ram_available_gib") or hw.get("ram_gib")
    need_vram = max(sizes.values()) + VRAM_HEADROOM_GIB
    need_ram = sum(sizes.values()) + RAM_OVERHEAD_GIB
    out.update(component_gib={k: round(v, 3) for k, v in sizes.items()}, estimated_vram_gib=round(need_vram, 2),
               estimated_ram_gib=round(need_ram, 2), available_vram_gib=vram_free, available_ram_gib=ram,
               assumptions={"vram_headroom_gib": VRAM_HEADROOM_GIB, "ram_overhead_gib": RAM_OVERHEAD_GIB,
                            "configured_min_vram_gib": min_vram, "configured_min_ram_gib": min_ram},
               measured=False)
    problems = []
    if need_vram > vram_free:
        problems.append(f"needs about {need_vram:.1f} GiB VRAM, {vram_free} GiB free")
    if ram is None:
        problems.append("system RAM could not be measured")
    elif need_ram > ram:
        problems.append(f"needs about {need_ram:.1f} GiB RAM, {ram} GiB available")
    add("memory_estimate", FAILED if problems else PASSED, "; ".join(problems) or
        f"estimate only: ~{need_vram:.1f} GiB VRAM of {vram_free} free, ~{need_ram:.1f} GiB RAM of {ram} available")
