# Model Orchestration & Intelligent Routing Strategy

**Date:** 2026-11-30  
**Status:** `VERIFIED` (Architectural design backed by model benchmarks & licensing)

## 1. VLM Instruction Planner: Self-Hosted vs. Commercial API

| Criterion | Self-Hosted (`Qwen2.5-VL-7B` Apache 2.0) | Commercial VLM API (Claude / Gemini) |
| :--- | :--- | :--- |
| **VRAM / Latency** | ~5 GB (INT4) or ~18 GB (BF16); ~5.4s A100/L40S (`vLLM`) | 0 GB VRAM; ~1–3s API call |
| **Privacy & Offline** | **100% Private / Local-capable** | Sends prompt & image thumbnails to 3rd party |
| **Reasoning Quality** | Strong spatial/OCR/edit decomposition | Frontier spatial & ambiguous-intent reasoning |
| **Cost** | ~\$0.0005–\$0.001/call on shared GPU | ~\$0.002–\$0.01/call |
| **Recommendation** | **Default for Strict Local & Standard Cloud** | **Optional "Max Reasoning" Tier** |

## 2. Conversational Context & Edit DAG

Unlike ChatGPT's single-model KV context, AstroForge maintains an **Edit Directed Acyclic Graph (DAG)** in PostgreSQL:
- Every turn stores `{turn_id, parent_id, prompt, expanded_prompt, image_url, mask_url, seed, model_id}`.
- When the user says *"make the jacket blue"* or *"undo the background change"*, the VLM Planner:
  1. Resolves references against the active DAG node.
  2. Chooses **Local Pixel-Locked Edit** (`SAM 2.1` auto-mask + `BrushNet`/`LaMa`) for localized changes, OR **Global Instruction Edit** (`OmniGen2` / `HiDream-E1`) for holistic style/pose/relight changes.

## 3. Multi-Factor Routing Matrix

| Factor | Routing Rule |
| :--- | :--- |
| **Task Type** | Cutout $\rightarrow$ `BiRefNet`; Remove $\rightarrow$ `SAM 2.1 + LaMa`; Relight $\rightarrow$ `IC-Light v1`; Multi-Ref $\rightarrow$ `OmniGen2` |
| **Quality Tier** | `fast` $\rightarrow$ `FLUX.2 [klein] 4B` (4 steps); `balanced` $\rightarrow$ `HiDream-I1-Fast` (16 steps); `high/max` $\rightarrow$ `HiDream-I1-Full` (50 steps) + `Real-ESRGAN` |
| **Hardware** | Local <12GB VRAM $\rightarrow$ `FLUX.2 [klein] 4B` + auxiliaries; ≥24GB $\rightarrow$ quantized `OmniGen2`; Cloud $\rightarrow$ L40S/H100 |
| **Cost / Traffic** | <500 imgs/day $\rightarrow$ Serverless per-second GPU (Modal/RunPod); >5,000/day $\rightarrow$ Warm L40S/H100 pool + `TeaCache` |
