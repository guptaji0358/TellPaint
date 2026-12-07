# Hardware Classes & GPU Acceleration Backends

**Date Checked:** 2026-11-30  
**Status:** `VERIFIED`

## 1. Acceleration Backends Comparison

| Hardware Vendor | Primary Backend | Cross-Platform Fallback | Maturity for DiT / Flow | Key Bottleneck |
| :--- | :--- | :--- | :--- | :--- |
| **NVIDIA (Consumer/DC)** | **CUDA + cuDNN + TensorRT** | Vulkan / ONNX DirectML | **Tier 1 (Best)**; FP8, FlashAttn-2/3 | VRAM capacity on 8–16GB cards |
| **Apple Silicon (M1–M4 Pro/Max/Ultra)** | **Metal (MPS) / MLX** | `llama.cpp` / GGUF | **Tier 2 (Good)**; unified memory fits large models | Memory bandwidth (100–800 GB/s) vs H100 (3.35 TB/s) |
| **AMD (RDNA3/4, CDNA)** | **ROCm (Linux)** | DirectML / Vulkan (Windows) | **Tier 2–3**; ROCm Linux solid, Windows lagging | Missing TensorRT/FlashAttn parity on Windows |
| **Intel (Arc / Core Ultra iGPU)** | **OpenVINO / SYCL (IPEX)** | DirectML / Vulkan | **Tier 3**; good for SDXL/4B INT8 | Limited FP16/BF16 throughput on iGPUs |
| **CPU-Only / Low-End iGPU** | **ONNX / OpenVINO / AVX-512** | N/A | **Unsuitable for 10s+ DiT**; OK for `LaMa`/`BiRefNet` | 10–50× slower than dGPU |

## 2. Memory Hierarchy & Offloading Physics

Diffusion/Flow inference is **memory-bandwidth bound** during low-batch sampling ($B=1$) and **VRAM-capacity bound** when holding T5/VLM + DiT + VAE simultaneously.
- **Shared GPU Memory (Windows WDDM):** Overflowing dedicated VRAM spills to system RAM over PCIe 4.0 x16 (~32 GB/s), causing **5–20× latency spikes**. AstroForge must explicitly prevent silent WDDM spill via **sequential module offloading** (`encode -> offload -> denoise -> offload -> decode`).
- **NVMe SSD Storage:** Weights range from 8 GB (`FLUX.2 [klein] 4B` FP16) to 64+ GB (`FLUX.2 [dev]`). NVMe Gen4 (>5 GB/s) is recommended to keep cold model load times under 3–8 seconds.
