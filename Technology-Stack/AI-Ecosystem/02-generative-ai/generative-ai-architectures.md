# Generative AI Architectures & Visual Synthesis

**Last Updated:** 2026-12-06  
**Note:** For AstroForge's specific adopted image-generation model choices (`FLUX.2 [klein] 4B`, `HiDream-I1/E1`, `OmniGen2`, `LaMa`, `IC-Light v1`, `Real-ESRGAN`), see [RECOMMENDED_TECHNOLOGY_STACK.md](../../RECOMMENDED_TECHNOLOGY_STACK.md).

---

## 1. Generative Model Families

| Architecture | Mechanism | Strengths | Weaknesses |
| :--- | :--- | :--- | :--- |
| **Diffusion Models (DDPM/LDM)** | Iterative denoising from Gaussian noise in pixel or VAE latent space. | High sample diversity, strong controllability (ControlNet, IP-Adapter). | Multi-step sampling latency (10–50 steps). |
| **Flow Matching / Rectified Flow** | Learns continuous velocity field transporting noise to data along straighter ODE trajectories. | Faster convergence, fewer sampling steps (4–20), backbone of `FLUX.2` & `SD 3.5`. | Requires careful timestep shifting for high-res. |
| **Diffusion Transformers (DiT / MMDiT)** | Replaces U-Net with Transformer blocks; MMDiT jointly attends over text and image tokens. | Superior scaling laws, better text rendering and compositional fidelity. | High VRAM & compute requirements. |
| **Autoregressive (AR) Visual Models** | Predicts discrete visual tokens (VQ-VAE/VQGAN) or next-scale tokens sequentially. | Unified architecture with LLMs; strong instruction following. | Slower sequential decoding unless parallelized (e.g., VAR). |
| **GANs (Generative Adversarial)** | Generator vs. Discriminator min-max game. | Single-step (1-NFE) ultra-fast inference; still strong for super-res (`Real-ESRGAN`) & inpainting (`LaMa`). | Mode collapse, harder training stability. |
| **VAEs (Variational Autoencoders)** | Encoder-decoder with KL-regularized latent space. | Essential compression backbone for all Latent Diffusion/Flow models (8×–16× spatial compression). | Blurry reconstructions if used standalone. |

---

## 2. Key Generative Capabilities

- **Text-to-Image & Image-to-Image:** Conditioning via T5/Qwen/CLIP text encoders + noise/latent initialization.
- **Inpainting & Outpainting:** Mask-conditioned generation (`LaMa` for fast FFC object removal; DiT/Fill models for semantic synthesis).
- **Super-Resolution & Restoration:** `Real-ESRGAN` (BSD-3, fast GAN) vs. diffusion-based restoration (higher detail, slower, `SUPIR` rejected due to NC license).
- **Relighting & Background Ops:** `IC-Light v1` (Apache 2.0/OpenRAIL-M) for illumination-consistent relighting; `BiRefNet` (MIT) for alpha matting.
- **Synthetic Data Generation:** Generating labeled/paired training data (e.g., depth/normal/segmentation pairs) for downstream CV models.
