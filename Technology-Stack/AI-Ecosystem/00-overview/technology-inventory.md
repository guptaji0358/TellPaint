# Comprehensive AI Technology Inventory

**Last Updated:** 2026-12-06  
**Purpose:** Master cross-reference of AI frameworks, libraries, and model families across all AstroForge domains.

---

## 1. Core Frameworks & Libraries

| Category | Technology | License | Primary Role in AstroForge | Status |
| :--- | :--- | :--- | :--- | :--- |
| **Deep Learning Runtime** | PyTorch 2.x (`torch.compile`) | BSD-3 | Primary Python training & inference runtime | `ADOPTED` |
| **Model & Pipeline Hub** | `transformers`, `diffusers` | Apache 2.0 | Standard HF model/pipeline orchestration | `ADOPTED` |
| **C++ / Cross-Platform Inference** | ONNX Runtime (C++/Python) | MIT | Embedded C++20 inference, DirectML/CUDA/CPU | `ADOPTED` |
| **Compiled NVIDIA Inference** | TensorRT / TensorRT-LLM | Proprietary (Free SDK) | Max-throughput FP8/INT8 GPU serving | `EVALUATE` |
| **Intel Acceleration** | OpenVINO | Apache 2.0 | Intel Core Ultra iGPU/NPU & Arc acceleration | `ADOPTED` |
| **Local LLM / C++ Runtime** | `llama.cpp` (GGUF) | MIT | Zero-Python local LLM/VLM CPU/Metal/CUDA | `EVALUATE` |
| **LLM Serving** | `vLLM` | Apache 2.0 | High-throughput PagedAttention LLM/VLM serving | `ADOPTED` |
| **Classical ML & Data** | `scikit-learn`, `XGBoost`, `LightGBM` | BSD-3 / Apache 2.0 / MIT | Tabular ML, clustering, anomaly detection | `EVALUATE` |
| **Computer Vision (Classic)** | `OpenCV`, `libvips` | Apache 2.0 / LGPL | Deterministic pre/post-processing, geometry | `ADOPTED` |
| **Agent & Tool Protocol** | Model Context Protocol (MCP) | MIT | Standardized tool/resource integration | `ADOPTED` |
| **Vector Search** | `Qdrant` / `FAISS` / `sqlite-vec` | Apache 2.0 / MIT | Local & server-side vector similarity search | `EVALUATE` |
| **Training & Adaptation** | `PEFT` (LoRA/QLoRA), `TRL`, `Accelerate` | Apache 2.0 | Parameter-efficient fine-tuning & alignment | `EVALUATE` |
| **Observability & Provenance** | `OpenTelemetry`, `DCGM`, `c2pa-rs` | Apache 2.0 / MIT | Telemetry, GPU metrics, content credentials | `ADOPTED` |

---

## 2. Core Model Families by Domain

| Domain | Model Families | Primary Licenses | Status |
| :--- | :--- | :--- | :--- |
| **Visual Generation** | `FLUX.2 [klein] 4B`, `HiDream-I1/E1`, `OmniGen2` | Apache 2.0 / MIT | `ADOPTED` |
| **Visual Segmentation & Matting** | `SAM 2.1`, `BiRefNet`, `LaMa` | Apache 2.0 / MIT | `ADOPTED` |
| **Vision-Language (VLM)** | `Qwen2.5-VL-7B/3B`, `Qwen3-VL` | Apache 2.0 | `ADOPTED` |
| **Language Models (LLM/SLM)** | `Qwen3` (4B–32B), `Llama 3.1/3.3`, `Mistral`, `Phi-4` | Apache 2.0 / MIT / Llama | `EVALUATE` |
| **Text & Multimodal Embeddings** | `BGE-M3`, `Nomic Embed`, `SigLIP 2`, `CLIP` | MIT / Apache 2.0 | `EVALUATE` |
| **Audio (ASR / TTS)** | `Whisper` (faster-whisper), `Kokoro` / `Piper` | MIT | `DEFERRED` |
