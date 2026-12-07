# Commercial Licensing & Legal Compliance Analysis

**Date Checked:** 2026-11-30  
**Status:** `VERIFIED` (Primary license texts; *not formal legal advice—verify with counsel before launch*)

## 1. Permissively Licensed Commercial Stack (Zero Royalties / No Revenue Caps)

| Component | Model / Tool | License | Redistribution & SaaS |
| :--- | :--- | :--- | :--- |
| **Fast Generation** | `FLUX.2 [klein] 4B` + `Qwen3-4B` | **Apache 2.0** (Code, Weights, Encoder) | Allowed; retain copyright/NOTICE |
| **High-Quality Gen & Edit** | `HiDream-I1` & `HiDream-E1` | **MIT** (DiT) + **Llama 3.1 Comm.** (Encoder) | Allowed <700M MAU; `"Built with Llama"` req. |
| **Unified Multi-Ref / Edit** | `OmniGen2` + `Qwen2.5-VL-3B` | **Apache 2.0** (Code, Weights, VLM) | Allowed; retain copyright/NOTICE |
| **Motion / Future Video** | `Wan2.1` | **Apache 2.0** | Allowed |
| **Segmentation** | `SAM 2 / 2.1` | **Apache 2.0** | Allowed |
| **Background Matting** | `BiRefNet` | **MIT** | Allowed (use official general weights) |
| **Fast Object Removal** | `LaMa` | **Apache 2.0** (Code & Weights) | Allowed (Places2 dataset note) |
| **Inpainting Adapter** | `BrushNet` | **Apache 2.0** (+ SD1.5/SDXL OpenRAIL) | Allowed under OpenRAIL ethical clauses |
| **Upscaling** | `Real-ESRGAN` | **BSD-3** | Allowed |
| **Relighting** | `IC-Light v1` | **Apache 2.0** (code) / **OpenRAIL-M** (weights) | Commercial allowed under ethical use terms |
| **Image Ops** | `OpenCV` / `libvips` | **Apache 2.0** / **LGPL** | `libvips` dynamic linking avoids LGPL copyleft |

## 2. Restricted / Rejected Models for Commercial Self-Hosting

- **`FLUX.2 [dev]` & `FLUX.1 Fill [dev]`:** Non-Commercial license; requires paid BFL enterprise agreement.
- **`Qwen-Image-2.1`:** Qwen Research License; prohibits self-hosted monetization without written clearance.
- **`HunyuanImage 3.0`:** Excludes **EU, UK, and South Korea**; blocks global SaaS deployment.
- **`RMBG-2.0` & `SUPIR`:** `CC BY-NC 4.0` / Non-Commercial; prohibited in commercial products without paid license.
- **`SD 3.5`:** Free only under **\$1M annual revenue**; enterprise license required above \$1M.

## 3. IP, Copyright & Branding Guardrails

- **Independent Recreation:** Clean-room implementation using Apache 2.0 / MIT models avoids OpenAI trade-secret or copyright infringement.
- **Trademark:** Do not use "ChatGPT", "DALL·E", or "OpenAI" in AstroForge branding or UI.
- **Generated Image Rights & Provenance:** Embed **C2PA** metadata (optional user toggle for local, mandatory for public/cloud tiers where required by regulation such as EU AI Act Art. 50).
