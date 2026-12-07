# Libraries, Frameworks & Language Evaluation

**Date Checked:** 2026-11-30  
**Status:** `VERIFIED`

## 1. Core ML & Inference Frameworks

| Technology | Role | License | Strengths | Limitations |
| :--- | :--- | :--- | :--- | :--- |
| **PyTorch 2.x (`torch.compile`)** | Core tensor & model runtime | BSD-3 | Universal model support, `FlashAttention-2/3`, `SDPA` | High memory overhead vs. compiled C++ |
| **Hugging Face `diffusers` & `transformers`** | Pipeline & weight orchestration | Apache 2.0 | Day-0 support for FLUX.2, HiDream, OmniGen2, LoRA | Python GIL; needs async worker wrapper |
| **NVIDIA TensorRT** | Compiled FP8/INT8 GPU inference | Proprietary (free SDK) | Lowest latency on NVIDIA GPUs (20–40% faster) | Hardware-specific engine builds; slow compile |
| **ONNX Runtime** | Cross-platform inference (CUDA/DirectML/CoreML) | MIT | Runs on NVIDIA, AMD, Intel, CPU without PyTorch | Harder to export dynamic DiT/VLM graphs |
| **OpenVINO** | Intel CPU / iGPU / Arc acceleration | Apache 2.0 | Best-in-class Intel iGPU/NPU optimization | Intel-only optimization target |
| **candle / llama.cpp (GGUF)** | Rust/C++ native quantized inference | MIT / Apache 2.0 | Zero-Python local binary, Apple Metal & Vulkan | Smaller ecosystem for newest DiTs |

## 2. Image Processing, Acceleration, Provenance & Serving

- **Image Processing:** `libvips` (LGPL, dynamically linked) & `OpenCV` (Apache 2.0).
- **DiT Acceleration & Multi-LoRA:** `TeaCache` (training-free 2–3× DiT speedup compatible with LoRAs/ControlNets), `PEFT` / `S-LoRA` (dynamic multi-tenant LoRA hot-swapping).
- **SVG Vectorization (`gpt-image-2.6` Parity):** `VTracer` (fast local curve tracing) & `StarVector` (VLM code-gen SVG).
- **Provenance & Observability:** `c2pa-rs` / `c2pa-python` (CAI Content Credentials signing), `OpenTelemetry` + NVIDIA `DCGM` (GPU VRAM/utilization telemetry).
- **Model Serving:** `FastAPI` + `arq`/Redis or `NVIDIA Triton` (BSD-3) for dynamic batching.

## 3. Language Suitability (No Single-Language Lock-in)

| Component | Best Language | Rationale |
| :--- | :--- | :--- |
| **API Gateway, Auth, Billing, Job Queue** | **TypeScript (Node/Bun)** or **Rust (Axum)** or **Go** | High concurrency, low memory, zero GIL bottleneck |
| **GPU Inference & Model Workers** | **Python (PyTorch/Diffusers)** | Ecosystem lock-in; all frontier models release here first |
| **Local Desktop Sidecar / Image Ops** | **Rust** (`image`, `ort`) or **C++** (`libvips`, `OpenCV`) | Fast startup, small binary, safe memory handling |
