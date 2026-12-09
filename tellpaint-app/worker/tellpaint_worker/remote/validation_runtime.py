"""Environment and GPU sections of the GPU validation: judge the facts the hardware probe measured."""
from __future__ import annotations

from .validation_report import FAILED, PASSED, WARNING

# Kaggle machine_shape -> text the GPU name must contain. An unknown shape is reported, never assumed to match.
ACCELERATOR_GPU = {"NvidiaTeslaT4": "T4", "NvidiaTeslaP100": "P100", "NvidiaL4": "L4", "NvidiaTeslaA100": "A100"}


def check_environment(hw: dict, add, disk_free: dict, target_python: str, min_ram: float, min_disk: float) -> None:
    py = hw.get("python", "")
    same = py.split(".")[:2] == target_python.split(".")[:2]
    add("python", PASSED if same else FAILED,
        f"{py} ({hw.get('abi')})" + ("" if same else f"; the wheels were locked for Python {target_python}"))
    add("operating_system", PASSED if hw.get("platform", "").startswith("Linux") else WARNING, hw.get("platform", "?"))
    ram = hw.get("ram_gib")
    add("system_ram", PASSED if ram is not None and ram >= min_ram else WARNING,
        f"{ram} GiB total, {hw.get('ram_available_gib')} available, {hw.get('cpu_count')} CPUs "
        f"(configured threshold {min_ram:g} GiB)")
    low = [f"{p}: {g} GiB free" for p, g in disk_free.items() if g is None or g < min_disk]
    add("disk_space", FAILED if low else PASSED, "; ".join(low) + f" (need {min_disk:g} GiB)" if low else
        ", ".join(f"{p}: {g} GiB free" for p, g in disk_free.items()))


def check_gpu(hw: dict, libs: dict, add, accelerator: str, min_vram: float) -> None:
    gpus = hw.get("gpus") or []
    add("gpu_present", PASSED if gpus else FAILED, f"{len(gpus)} x {gpus[0]['name']} (device 0 is used)" if gpus else
        "no GPU visible to torch; CPU is not a fallback" + (f"; nvidia-smi: {hw['nvidia_smi']}" if hw.get("nvidia_smi") else ""))
    add("cuda_available", PASSED if hw.get("cuda_available") else FAILED,
        f"torch.cuda.is_available() is {bool(hw.get('cuda_available'))}")
    problem = (f"torch is not importable: {hw.get('torch_error')}" if not hw.get("torch") else
               "this torch build has no CUDA support" if not hw.get("torch_cuda") else
               "CUDA is not available to this torch build" if not hw.get("cuda_available") else
               hw.get("arch_error", "GPU architecture not supported") if not hw.get("arch_supported") else "")
    add("torch_cuda_compatibility", FAILED if problem else PASSED,
        problem or f"torch {hw['torch']}, CUDA {hw['torch_cuda']}, supports {gpus[0].get('arch') if gpus else '?'}")

    want = ACCELERATOR_GPU.get(accelerator)
    if not gpus:
        add("accelerator_type", FAILED, f"requested {accelerator}, but there is no GPU")
        add("gpu_memory", FAILED, "no GPU")
    else:
        name = gpus[0]["name"]
        if want is None:
            add("accelerator_type", WARNING, f"cannot tell which GPU {accelerator!r} should give; got {name}")
        else:
            add("accelerator_type", PASSED if want in name.split() else FAILED, f"requested {accelerator}, got {name}")
        total, free = gpus[0]["vram_total_gib"], gpus[0]["vram_free_gib"]
        add("gpu_memory", FAILED if total < min_vram else WARNING if free < min_vram else PASSED,
            f"{total} GiB total, {free} GiB free (configured threshold {min_vram:g} GiB)")

    loaded = libs.get("libraries") or {}
    broken = [f"{k}: {v}" for k, v in loaded.items() if k.startswith("libcuda") and v != "ok"]
    if "probe_error" in libs or not loaded:
        add("cuda_libraries", FAILED, libs.get("probe_error", "no library information"))
    elif broken or not libs.get("cudnn"):
        add("cuda_libraries", FAILED, "; ".join(broken) or "torch reports no cuDNN")
    else:
        add("cuda_libraries", PASSED, f"libcuda loads, cuDNN {libs['cudnn']}")


def check_versions(installed: dict, lock, torch_version: str | None) -> list[str]:
    """Installed distributions against the locked versions and the 'provided' specifiers of the wheel manifest."""
    from packaging.specifiers import SpecifierSet
    from packaging.version import InvalidVersion, Version

    from .deps.core import norm
    have = {norm(k): v for k, v in installed.items()}
    problems = []
    for pkg in lock.packages:
        got = have.get(norm(pkg["name"]))
        if got is None:
            problems.append(f"MISSING {pkg['name']}=={pkg['version']}")
        elif Version(got) != Version(pkg["version"]):
            problems.append(f"{pkg['name']} is {got}, locked {pkg['version']}")
    for name, spec in lock.provided.items():
        got = torch_version if name == "torch" and torch_version else have.get(norm(name))
        try:
            ok = got is not None and SpecifierSet(spec).contains(Version(got.split("+")[0]), prereleases=True)
        except InvalidVersion:
            ok = False
        if not ok:
            problems.append(f"{name} {got or 'is not installed'}; required {spec}")
    return problems
