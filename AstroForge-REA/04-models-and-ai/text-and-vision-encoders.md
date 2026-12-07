# Text Encoders, Vision-Language Encoders & VAEs

**Date Checked:** 2026-11-30  
**Status:** `VERIFIED`

## 1. Conditioning Encoders

| Encoder | Type | Models Using It | Key Strength | VRAM (FP16) |
| :--- | :--- | :--- | :--- | :--- |
| **CLIP-L / OpenCLIP-G** | Contrastive ViT | SDXL, SD 3.5, FLUX.1 | Global aesthetic & style alignment | ~0.5–1.5 GB |
| **T5-XXL (4.7B)** | Seq2Seq Encoder | SD 3.5, FLUX.1, Imagen | Deep compositional syntax & spelling | ~9.5 GB |
| **Mistral 3 (24B)** | Multimodal VLM | FLUX.2 (`[dev]`) | Joint text + multi-image visual reasoning | ~48 GB (12–16 GB INT4) |
| **Qwen-VL-2.5 (3B/7B)** | Multimodal VLM | OmniGen2, Qwen-Image | Compact instruction & edit understanding | ~6–14 GB |
| **Llama-3.1-8B + T5** | LLM + Encoder | HiDream-I1 | Rich instruction following under MIT license | ~16 GB (FP8/4-bit ~6 GB) |

## 2. Variational Autoencoders (VAEs)

Modern models moved from 4-channel VAEs (SD 1.5/SDXL) to **16-channel VAEs** (SD3, FLUX.1/2, Wan2.1) because 4 channels bottlenecked fine facial features and small text.
- **FLUX 16-ch VAE:** $8\times$ spatial downsampling ($1024 \times 1024 \rightarrow 128 \times 128 \times 16$), ~168 MB weights, crisp typography reconstruction.
- **Qwen-Image / Alpha VAEs:** Extend latent channels or decoder heads to predict **RGBA** (4-channel pixel output with native transparency).

## 3. Architectural Bottleneck Note

In consumer/local deployments, **text/VLM encoders often consume as much VRAM as the diffusion backbone itself** (e.g., T5-XXL + CLIP vs. FLUX.1). AstroForge must support **sequential encoder offloading** (encode prompt $\rightarrow$ offload encoder to RAM $\rightarrow$ load DiT $\rightarrow$ denoise $\rightarrow$ decode VAE) for < 16 GB VRAM machines.
