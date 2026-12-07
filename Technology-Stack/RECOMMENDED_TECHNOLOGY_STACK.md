# Recommended Commercially Safe Technology Stack

**Date:** 2026-11-30  
**Constraint:** Every self-hosted component is commercially cleared (`Apache 2.0`, `MIT`, `BSD-3`, or `OpenRAIL-M` with documented dependencies).

## 1. Core Model Stack

| Role | Primary Choice | License (Code / Weights / Deps) | VRAM (BF16 / Quant) | Alternatives | Confidence |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **VLM Planner** | `Qwen2.5-VL-7B-Instruct` | **Apache 2.0** (All) | ~18 GB / **~5 GB INT4** | Commercial VLM API (Claude/Gemini) | `HIGH` |
| **Fast / Local T2I** | `FLUX.2 [klein] 4B` + `Qwen3-4B` | **Apache 2.0** (All) | ~11–13 GB / ~6 GB FP8 | `SD 3.5 Medium` (<\$1M rev) | `HIGH` |
| **High-Detail T2I & Edit** | `HiDream-I1` & `HiDream-E1` | **MIT** (DiT) + **Llama 3.1** (Enc.) + Schnell VAE (Apache 2.0) | ~37 GB / ~19 GB INT8 / ~10–16 GB NF4 | `FLUX.2 [dev]` (Paid Ent. req.) | `HIGH` |
| **Unified Multi-Ref / Edit** | `OmniGen2` + `Qwen2.5-VL-3B` | **Apache 2.0** (All) | ~16–24 GB / ~10 GB FP8 | `IP-Adapter` (check FaceID terms) | `HIGH` |
| **Segmentation** | `SAM 2.1` | **Apache 2.0** (All) | ~1.5 GB | `SAM 3` (Meta SAM License) | `HIGH` |
| **Alpha Matting** | `BiRefNet` (General) | **MIT** (All) | ~1 GB | `RMBG-2.0` (`CC BY-NC 4.0`, rejected) | `HIGH` |
| **Object Removal** | `LaMa` | **Apache 2.0** (Places2 note) | ~0.5 GB | `BrushNet` (Apache 2.0 + OpenRAIL) | `HIGH` |
| **Relighting / Upscale** | `IC-Light v1` / `Real-ESRGAN` | Apache/OpenRAIL-M / **BSD-3** | ~2 GB / ~1 GB | `IC-Light v2` / `SUPIR` (rejected) | `HIGH` |
| **SVG Parity** | `VTracer` + `StarVector` | MIT / Apache 2.0 | CPU / ~4–16 GB | Raster-only | `MEDIUM` |

## 2. Backend & Serving Stack

- **Gateway & Auth:** Rust (`Axum`) or TypeScript (`Fastify`) — zero Python GIL, low memory.
- **GPU Workers:** Python 3.11+, `PyTorch 2.x`, `diffusers`, `TeaCache` (2–3× DiT speedup), `S-LoRA`/`PEFT`, `vLLM` (for `Qwen2.5-VL-7B`).
- **Pre/Post & Provenance:** `libvips` (LGPL dynamic link), `OpenCV` (Apache 2.0), `c2pa-rs`/`c2pa-python`.
- **State, Queue & Observability:** `PostgreSQL`, `Redis`, `S3/R2`, `OpenTelemetry` + NVIDIA `DCGM`.
