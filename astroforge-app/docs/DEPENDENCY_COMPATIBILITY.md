# FLUX.2 [klein] 4B: dependency compatibility report (Task 07, 2026-12-06)

Sources: PyPI metadata (queried 2026-12-06), `pip --report` resolution for the Kaggle target, Kaggle/docker-python `Dockerfile.tmpl`
(base image is Colab-based; `python3.13` dist-packages; `kaggle_requirements.txt` has `transformers>=5.0.0`). **The live Kaggle kernel was not inspected**; nothing below about the Kaggle runtime is measured.

| Item | Decision | Basis |
|---|---|---|
| Python | 3.13 (`cp313`), configurable | Kaggle Dockerfile; every pinned package needs >=3.11. Probed on the kernel; mismatch fails with a clear message |
| Platform | manylinux_2_28 / 2_17 / 2014 x86_64 | Kaggle runs Linux x86_64 |
| PyTorch | **not bundled**; `>=2.6` required | `accelerate 1.16.0` needs `torch>=2.6.0`; existing adapter minimum. Version, CUDA and GPU arch checked at kernel start |
| CUDA | whatever Kaggle's torch ships; GPU arch must be in `torch.cuda.get_arch_list()` | T4 = sm_75 (default accelerator). Newer torch CUDA builds may drop old archs (e.g. P100 sm_60): unverified, checked at runtime |
| diffusers | 0.43.0 | `Flux2KleinPipeline` needs >=0.37.0 (project minimum); needs `huggingface-hub>=1.32.0`, `safetensors>=0.8.0` |
| transformers | 5.26.0 | Qwen-based text encoder; needs `huggingface-hub>=2.4.0`, `tokenizers>=0.23.1,<0.24`, `safetensors>=0.8.0` |
| accelerate | 1.16.0 | required by `enable_model_cpu_offload()` |
| huggingface_hub | 2.6.0 | satisfies diffusers (`<3,>=1.32`) and transformers (`>=2.4`) |
| Compiled wheels | numpy, pillow, pyyaml, regex, tokenizers, safetensors, pydantic_core, hf-xet, psutil, charset-normalizer, kernels | all have cp313/abi3 manylinux x86_64 wheels (verified by downloading) |
| Total | 44 wheels, ~62 MB, no weights, no torch | `deps prepare` + `verify` + `simulate` all passed on the dev machine |

Tooling facts: `lock` (pip dry-run report, no download) pruned at `torch`; closure of every non-optional `Requires-Dist` is verified against the bundle and the provided torch.
Risks (unverified until one real run): (1) the bundled numpy 2.5.5/pillow may differ from Kaggle's preinstalled ones; they load from `af_site` first, which only matters for other preinstalled packages that import them; (2) **corrected in Task 08:** T4 has no native bf16, but PyTorch `main` source shows `torch.cuda.is_bf16_supported()` defaults to `including_emulation=True` and returns True on a T4 if a bf16 tensor can be created, so the adapter is expected to load in **bfloat16 (not native)**, not fp16; speed, memory and quality are unmeasured, and the Kaggle torch version may differ (the preflight reports the actual choice); (3) 4B pipeline VRAM (~13 GB) on a 15 GB T4 relies on CPU offload; (4) `kernels` (a transformers 5 dependency) is bundled but never needs internet at import, unverified; (5) Kaggle's dataset mount path layout is handled by content search, as before.
