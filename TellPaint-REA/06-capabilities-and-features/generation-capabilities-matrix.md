# Image Generation Capabilities & Engineering Mapping

**Date Checked:** 2026-11-30  
**Status:** `VERIFIED`

## Capability-to-Implementation Matrix

| Capability | Technical Mechanism | Recommended Open/Commercial Stack |
| :--- | :--- | :--- |
| **Text-to-Image (T2I)** | Conditional Flow Matching / Diffusion | `FLUX.2 [klein] 4B` (Apache 2.0), `HiDream-I1` (MIT), `SD 3.5` |
| **Image-to-Image (I2I)** | Noise-added latent encoding (SDEdit) or Flow Inversion | Same DiT backbone + strength/denoise schedule |
| **Conversational Generation** | Multi-turn state tracking + VLM prompt rewriting | LLM/VLM orchestrator rewriting stateful prompts + seed/latent reuse |
| **Iterative Image Editing** | Instruction-tuned DiT or masked latent blending | `HiDream-E1` (MIT), `OmniGen2` (Apache 2.0), `FLUX.2` |
| **Multiple Reference Images** | Concatenated visual tokens in joint attention | `FLUX.2` (up to 6–10 refs), `OmniGen2`, `IP-Adapter` |
| **Image Understanding** | VLM captioning, OCR, and spatial bounding-box extraction | `Qwen2.5-VL` / `Mistral` VLM pre-pass |
| **Character & Object Consistency** | Identity embeddings + LoRA + reference attention | `IP-Adapter FaceID` / `PuLID` / `FLUX.2` multi-ref / `LoRA` |
| **Composition & Spatial Reasoning** | 2D RoPE + layout-conditioned cross-attention / ControlNet | `ControlNet` (Depth/Canny/Pose) + VLM layout decomposition |
| **Text Rendering (Typography)** | Character-aware T5/LLM/VLM embeddings + 16-ch VAE | `FLUX.1/2`, `HiDream-I1`, `SD 3.5 Large` |
| **Photorealism & Illustration** | High-aesthetic post-training (DPO/RLHF) + style LoRAs | Base DiT + style routing / LoRA hot-swapping |
| **Image Variations** | Latent perturbation or CLIP/Redux image-prompting | `FLUX Redux` / `IP-Adapter` with low noise |
| **High-Resolution Generation** | Multi-scale latent upscaling + tiled diffusion | 1MP base gen $\rightarrow$ tiled latent refine $\rightarrow$ `Real-ESRGAN` |
| **Image Refinement & Restoration** | Low-denoise img2img pass or blind restoration | `Real-ESRGAN` (BSD), `CodeFormer` / `GFPGAN` (faces) |
