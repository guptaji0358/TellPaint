# Image Model Architecture Taxonomy

**Date Checked:** 2026-11-30  
**Status:** `VERIFIED`

## 1. Architectural Paradigms

| Paradigm | Representative Models | Mechanism | Pros | Cons |
| :--- | :--- | :--- | :--- | :--- |
| **U-Net LDM** | SD 1.5, SDXL | CNN + Cross-Attention U-Net in 4-ch VAE latent space | Low VRAM, mature ControlNet/LoRA ecosystem | Weak typography, poor complex spatial reasoning |
| **DiT / MMDiT (Flow)** | SD 3.5, FLUX.1, FLUX.2 | Patchified latents + Joint Transformer blocks + Rectified Flow | Superior typography, scaling laws, 4–28 step sampling | Higher VRAM (12B–32B), large text encoders |
| **Sparse MoE DiT** | HiDream-I1 (17B), HunyuanImage 3.0 | Dynamic Mixture-of-Experts routing inside DiT layers | High capacity with lower active FLOPs per step | Complex memory layout, expert load balancing |
| **Decoupled VLM + Flow** | OmniGen2 (Qwen-VL-2.5), BAGEL | VLM reasoning backbone + separate image generation head | Native multi-turn editing, multi-ref, instruction following | Dual-pathway complexity, high system RAM |
| **Unified Omnimodal AR** | GPT-4o / `gpt-image-2.6`, Gemini Native | Single transformer over interleaved text & visual tokens | Best world knowledge & conversational coherence | High token compute cost; slower without distillation |

## 2. Architecture Selection for AstroForge

To match ChatGPT's conversational editing + typography + multi-reference capabilities *without* training a 50B+ proprietary omnimodal model from scratch:
- **Recommended Pattern:** **Orchestrated Hybrid** — A fast VLM/LLM planner (e.g., Qwen-VL / Claude / GPT) paired with a **Flow-Matching DiT** (`FLUX.2 [klein] 4B` Apache 2.0 or `HiDream-I1/E1` MIT) and specialized editing heads (`SAM 2`, `BiRefNet`, `LaMa`, `Real-ESRGAN`).

```mermaid
flowchart TB
    Input[Prompt + Ref Images + Mask] --> VLM[VLM Planner / Prompt Refiner]
    VLM -->|Text & Vision Tokens| DiT[Flow-Matching DiT Backbone]
    DiT -->|Latents| VAE[16-ch VAE Decoder]
    VAE -->|Pixels| Post[Matting / Upscale / Harmonize]
```
