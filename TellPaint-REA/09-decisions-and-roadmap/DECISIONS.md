# Architectural & Technology Decisions

**Date:** 2026-11-30  
**Status:** `VERIFIED` (Evidence-based REA recommendations)

| ID | Decision | Alternatives Considered | Rationale & Trade-Offs | Supporting Research |
| :--- | :--- | :--- | :--- | :--- |
| **D1** | **Orchestrated Hybrid (VLM + Flow DiT + Specialists)** | Monolithic custom AR model from scratch | Training a 50B+ omnimodal model costs \$1M–\$10M+. Modular VLM + Flow DiT achieves parity with Apache 2.0/MIT weights. | [architecture-taxonomy.md](../04-models-and-ai/architecture-taxonomy.md) |
| **D2** | **`FLUX.2 [klein] 4B` for Fast/Local Tier** | `SDXL`, `SD 3.5 Medium`, `FLUX.1 Schnell` | Apache 2.0, 8–13GB VRAM, sub-second speed, native multi-ref support. | [model-landscape-comparison.md](../04-models-and-ai/model-landscape-comparison.md) |
| **D3** | **`HiDream-I1/E1` & `OmniGen2` for High-Detail/Edit** | `FLUX.2 [dev]`, `Qwen-Image-2.1`, `HunyuanImage 3.0` | MIT & Apache 2.0 licenses; zero revenue caps or territorial blocks. | [commercial-licensing-matrix.md](../08-security-and-compliance/commercial-licensing-matrix.md) |
| **D4** | **`SAM 2.1` + `BiRefNet` + `LaMa` + `IC-Light v1` + `Real-ESRGAN`** | `SAM 3`, `RMBG-2.0`, `SUPIR`, `IC-Light v2` | 100% commercially permissive stack (Apache 2.0 / MIT / BSD-3 / OpenRAIL-M). | [segmentation-matting-relighting.md](../06-capabilities-and-features/segmentation-matting-relighting.md) |
| **D5** | **Hybrid Local/Cloud Execution Router** | Cloud-only SaaS or Local-only desktop | Local handles fast drafts & privacy; cloud handles 17B+ models & thin clients. | [hybrid-local-cloud-architecture.md](../02-architecture/hybrid-local-cloud-architecture.md) |
| **D6** | **Rust/TS Gateway + Python GPU Workers** | Pure Python monolith | Avoids GIL in API/auth/upload paths while keeping PyTorch/Diffusers ecosystem for GPUs. | [inference-and-serving-stack.md](../../Technology-Stack/inference-and-serving-stack.md) |
