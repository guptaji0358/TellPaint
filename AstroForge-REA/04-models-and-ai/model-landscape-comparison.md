# Competing Image Generation & Editing Models

**Date Checked:** 2026-11-30  
**Status:** `VERIFIED` (Primary model cards, API docs, and license files)

## 1. Commercial APIs vs. Open-Weight Contenders

| Model / Family | Provider | Architecture | Strengths | Commercial License | Verdict for AstroForge |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`gpt-image-2.6` (Flare/Sunburst)** | OpenAI | Native Multimodal | Best conversational multi-turn, SVG/GIF, typography | Proprietary API | **Reference Benchmark / Optional API Fallback** |
| **Gemini Native (`Nano Banana 2/Pro`)** | Google | Native Multimodal | Fast (`Flash`), deep reasoning (`Pro`), 4K support | Proprietary API | **Alternative Cloud API Provider** |
| **`FLUX.2 [klein] 4B`** | Black Forest Labs | Distilled Flow DiT | Sub-second speed, 8–13GB VRAM, multi-ref editing | **Apache 2.0** | **PRIMARY Local/Fast Tier** |
| **`FLUX.2 [dev]` (32B)** | Black Forest Labs | 32B DiT + 24B Mistral | Top open-weight photorealism & 6–10 ref consistency | **Non-Commercial** (Paid Ent. req.) | **REJECTED for free self-host** (API/Enterprise only) |
| **`HiDream-I1` (17B) & `E1`** | HiDream-ai | Sparse MoE DiT | High fidelity, strong typography, paired editor (`E1`) | **MIT License** | **PRIMARY High-Quality Open Tier** |
| **`OmniGen2`** | VectorSpaceLab | Qwen-VL-2.5 + Flow | Unified T2I, editing, multi-ref composition | **Apache 2.0** | **PRIMARY Unified Editing Model** |
| **`SD 3.5` (Med/Large)** | Stability AI | MMDiT | Mature LoRA/ControlNet tooling | Community (<\$1M rev) | **Secondary / Viable <\$1M** |
| **`Qwen-Image-2.1`** | Alibaba | Multimodal DiT | Native RGBA transparency + editing | **Research Only** (Self-host) | **REJECTED for self-host** (Commercial clearance req.) |
| **`HunyuanImage 3.0`** | Tencent | MoE Multimodal | Strong aesthetics & prompt adherence | Community (**Excludes EU/UK/KR**) | **REJECTED** (Territorial exclusions) |
| **`Wan2.1`** | Alibaba | Flow DiT | Video + T2I flexibility | **Apache 2.0** | **Future Motion / GIF Extension** |

See [model-comparison.json](./model-comparison.json) for machine-readable specs.
