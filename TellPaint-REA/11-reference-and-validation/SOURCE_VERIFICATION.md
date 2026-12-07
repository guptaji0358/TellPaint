# Primary Source Verification Ledger

**Audit Date:** 2026-11-30  
**Methodology:** Cross-checked model cards, GitHub `LICENSE` files, arXiv papers, and official API pricing disclosures.

| Subject | Primary Repository / Source | Verification Status |
| :--- | :--- | :--- |
| **`gpt-image-2.5` / `2.6` (Flare/Sunburst)** | OpenAI API Docs & Release Notes (Sep/Nov 2026) | `VERIFIED` (capabilities & token pricing); internals `UNKNOWN` |
| **Gemini Native (`Nano Banana 2/Pro`)** | Google AI Studio / Vertex AI (`gemini-3.1-flash-image-preview`, `3-pro`) | `VERIFIED` (Imagen 4 sunset & token pricing) |
| **`FLUX.2 [klein] 4B` & `Qwen3-4B`** | `github.com/black-forest-labs/flux2`, `huggingface.co/black-forest-labs/FLUX.2-klein-4B` | `VERIFIED` (Apache 2.0 code + weights + encoder; 4 steps) |
| **`FLUX.2 [dev]` (32B)** | `huggingface.co/black-forest-labs/FLUX.2-dev` | `VERIFIED` (FLUX Non-Commercial License) |
| **`HiDream-I1` & `HiDream-E1`** | `github.com/HiDream-ai/HiDream-I1`, `huggingface.co/HiDream-ai` | `VERIFIED` (MIT DiT; Llama-3.1-8B Community License encoder) |
| **`OmniGen2` & `Qwen2.5-VL-3B`** | `github.com/VectorSpaceLab/OmniGen2`, `huggingface.co/Qwen/Qwen2.5-VL-3B-Instruct` | `VERIFIED` (Apache 2.0 code + weights + VLM backbone) |
| **`SAM 2 / 2.1` vs `SAM 3`** | Meta Segment Anything GitHub & Hugging Face | `VERIFIED` (SAM 2.1 Apache 2.0; SAM 3 Meta SAM License) |
| **`BiRefNet`** | `github.com/ZhengPeng7/BiRefNet`, `huggingface.co/ZhengPeng7/BiRefNet` | `VERIFIED` (MIT code + general weights) |
| **`LaMa`** | `github.com/advimman/lama` | `VERIFIED` (Apache 2.0 code + weights; Places2 dataset) |
| **`BrushNet`** | `github.com/TencentARC/BrushNet` | `VERIFIED` (Apache 2.0 code + delta weights; SD1.5/SDXL base) |
| **`Real-ESRGAN`** | `github.com/xinntao/Real-ESRGAN` | `VERIFIED` (BSD 3-Clause code + weights) |
| **`IC-Light v1` vs `v2`** | `github.com/lllyasviel/IC-Light` | `VERIFIED` (v1 Apache 2.0 code / OpenRAIL-M weights; v2 non-comm) |
| **Cloud GPU Pricing** | RunPod, Lambda Labs, Modal, AWS EC2 pricing pages (Nov 2026) | `VERIFIED` |
| **TeaCache / StarVector / `c2pa-rs`** | Official GitHub repos (`ali-vilab/TeaCache`, `joanrod/star-vector`, `contentauth/c2pa-rs`) | `VERIFIED` |
