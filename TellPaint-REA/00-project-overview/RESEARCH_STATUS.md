# Research Status Tracker

**Last Updated:** 2026-11-30 (Second-Pass Audit Complete)  
**Methodology:** Multi-source web verification, primary papers, official model cards/licenses, and repository inspection. See [RESEARCH_AUDIT.md](../11-reference-and-validation/RESEARCH_AUDIT.md) and [COMMERCIAL_READINESS.md](../08-security-and-compliance/COMMERCIAL_READINESS.md).

## Status Vocabulary

- **VERIFIED:** Supported by reliable primary or multiple independent sources.
- **PARTIALLY VERIFIED:** Some evidence exists, but important internal or edge details remain uncertain.
- **HYPOTHESIS:** Technically plausible reconstruction based on observable behavior and literature; unconfirmed.
- **UNKNOWN:** No reliable public evidence found.
- **REJECTED:** Evaluated and excluded for TellPaint with documented rationale.

---

## Category Progress

| ID | Category | Folder | Status | Evidence Quality | Key Focus |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 01 | ChatGPT Analysis | `01-research-and-analysis/` | Done | High (observable/API) | GPT-4o / gpt-image-1..2.6 capabilities & workflow |
| 02 | Mathematical Foundations | `04-models-and-ai/` | Done | High (textbook/papers) | NN, CNN, ViT, Diffusion, Flow Matching, CFG, Quantization |
| 03 | Model Architectures | `04-models-and-ai/` | Done | High (papers/repos) | DiT, MMDiT, LDM, Autoregressive, Hybrid, VLM |
| 04 | Image Generation | `06-capabilities-and-features/` | Done | High | T2I, I2I, multi-ref, typography, photorealism |
| 05 | Image Editing | `06-capabilities-and-features/` | Done | High | Inpainting, matting, segmentation, relighting, restoration |
| 06 | Model Comparison | `04-models-and-ai/` | Done | High | FLUX.1/2, SD3.5/XL, Gemini Native, Qwen, Hunyuan, Wan, HiDream |
| 07 | Libraries & Frameworks | `../Technology-Stack/` | Done | High | PyTorch, Diffusers, ONNX, TensorRT, OpenCV, Rust/C++ |
| 08 | Training & Finetuning | `04-models-and-ai/` | Done | High | LoRA, ControlNet, IP-Adapter, datasets, distillation |
| 09 | Hardware Research | `../Technology-Stack/`, `07-performance-and-optimization/` | Done | High | NVIDIA, AMD, Intel, Apple Silicon, VRAM, CUDA/ROCm/Vulkan |
| 10 | Infrastructure | `02-architecture/` | Done | High | Local, cloud, hybrid, caching, queues, offline |
| 11 | Backend Architecture | `02-architecture/` | Done | High | APIs, workers, scheduling, storage, DB, schemas |
| 12 | Data Flow | `02-architecture/` | Done | High | End-to-end 26-stage pipeline & Mermaid diagrams |
| 13 | Performance & Cost | `07-performance-and-optimization/` | Done | High (dated 2026-11-30) | Latency, throughput, cloud GPU vs API pricing |
| 14 | Commercial & Licensing | `08-security-and-compliance/` | Done | High (primary licenses) | Apache 2.0, MIT, Community, Non-Commercial, C2PA |
| 15 | Security & Safety | `08-security-and-compliance/` | Done | High | Moderation, CSAM/NSFW filters, file security, privacy |
| 16 | Testing & Evaluation | `07-performance-and-optimization/` | Done | High | FID, CLIPScore, GenEval, DPG-Bench, human eval |
| 17 | Claude Handoff | `10-implementation-handoff/` | Done | Synthesized | Specs, stack, contracts, implementation roadmap |
| 18 | References | `11-reference-and-validation/` | Done | Primary URLs | Papers, official docs, repos, pricing pages |
| 19 | Feasibility & Risks | `09-decisions-and-roadmap/` | Done | Synthesized | Technical, legal, cost, and operational risks |
| 20 | Unresolved Questions | `01-research-and-analysis/` | Done | Open items | Open engineering & research questions |

---

## Addendum (2026-12-06 audit) — status not reflected above

The table above reflects the 2026-11-30 state. It is incomplete for later work, and the original rows are unchanged.

- **Added since 2026-11-30, not tracked in this file:** `02-architecture/ui-engine-multi-interface-architecture.md`, `02-architecture/independent-components-modular-deployment.md`, `Technology-Stack/AI-Ecosystem/` (21 files) and `.claude/docs/automatic-python-delegation-architecture.md`. All are `RECOMMENDATION` or documentation only.
- **"Done" means documented.** No application implementation or experimental validation exists. See [PROJECT_PROGRESS_AUDIT.md](./PROJECT_PROGRESS_AUDIT.md).
- **2026-12-09 refresh:** [chatgpt-image-research-2026-12-09.md](../01-research-and-analysis/chatgpt-image-research-2026-12-09.md) added. Official API model page and 2.5 announcement verified; `gpt-image-2` shown as Deprecated on the official page; pricing, `gpt-image-1` shutdown and Help Center version unverified. Research status: PARTIAL. Implementation status: not started for these features.
- **2026-12-09 verification pass (same day):** official deprecations page, pricing page, and image-prompting guide checked (section 12 of the refresh doc). Verified: `gpt-image-1` shutdown Oct 23, 2026; `gpt-image-1.5` shutdown Dec 1, 2026 (the page files it under "Past deprecations", a conflict); `gpt-image-2` Deprecated, shutdown Feb 10, 2027; `dall-e-2/3` shutdown May 12, 2026; per-token prices. Still UNRESOLVED: per-image pricing, 2.6 default model, mask format, streaming/partial images, safety/provenance page. Flare as 2.5 default is verified by the OpenAI announcement only. Research status: PARTIAL (improved).
- **2026-12-09 verification pass 2:** official pricing, image-generation, image-prompting, content-provenance pages and the Help Center article read in the browser (addendum 13 of the refresh doc). Verified: image token rates, mask requirements (Responses API), streaming and partial images, GIF/SVG limits, provenance and moderation API. Still UNRESOLVED: per-image cost table, Images 2.6 default model, Image API mask field name, Help Center absolute date. Research status: PARTIAL (improved again).
- **Open conflict:** the cloud architecture (PostgreSQL/REST/Rust-TS gateway) and the desktop architecture (SQLite/gRPC/C++ Engine) are not reconciled.
