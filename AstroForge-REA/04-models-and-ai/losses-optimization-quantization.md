# Losses, Optimization, Distillation & Quantization Math

**Status:** `VERIFIED` (Standard optimization & quantization literature)

## 1. Optimization & Training Losses

- **AdamW:** Decoupled weight decay ($\theta_{t+1} = \theta_t - \eta (\frac{\hat{m}_t}{\sqrt{\hat{v}_t}+\epsilon} + \lambda \theta_t)$); standard for DiT/VAE training.
- **Perceptual Losses (LPIPS / DISTS):** Compare deep VGG/AlexNet feature activations rather than pixel MSE, preventing blurry outputs in VAEs and upscalers.
- **Adversarial (GAN) Loss:** Used in VAEs, Real-ESRGAN, and 1–4 step distilled generators (ADD / LADD) to sharpen high-frequency textures.

## 2. Distillation (Cutting Steps from 30 to 1–4)

- **Consistency / Trajectory Distillation (LCM, DMD2, ADD):** Trains a student model to map any point $x_t$ on the teacher's ODE trajectory directly to $x_0$ in 1–4 steps.
- **Trade-off:** Massive speedup ($5\times$–$15\times$), slight loss of fine diversity and CFG flexibility.

## 3. Quantization Mathematics

Quantization maps high-precision weights $W \in \mathbb{R}$ (FP16/BF16, 16 bits) to low-bit integers or custom floats ($b \in \{4, 8\}$ bits) to slash VRAM and boost memory-bandwidth throughput:

$$W_q = \text{clamp}\left(\text{round}\left(\frac{W}{s}\right) + z,\; q_{\min},\; q_{\max}\right), \quad \hat{W} = s (W_q - z)$$

| Format | Bits | Key Mechanism | Quality Impact | AstroForge Use Case |
| :--- | :--- | :--- | :--- | :--- |
| **BF16 / FP16** | 16 | Native tensor core math | Baseline (Lossless) | Cloud H100/A100, Training |
| **FP8 (E4M3)** | 8 | Hardware Tensor Core scaling (Ada/Hopper) | Negligible loss | ~50% VRAM cut, ~1.5–1.8× faster on RTX 40/H100 |
| **INT8 (W8A8)** | 8 | Per-channel / dynamic activation scaling | Very low loss | CPU/GPU edge & ONNX Runtime |
| **NF4 (NormalFloat4)** | 4 | Information-theoretically optimal bins for $\mathcal{N}(0,1)$ weights | Minor detail softening | Running 32B FLUX.2 / 17B HiDream on 24GB VRAM |
| **GGUF (Q4_K_M / Q8_0)** | 4–8 | Block-wise super-block quantization | Tunable | Consumer GPUs & Apple Silicon unified memory |
