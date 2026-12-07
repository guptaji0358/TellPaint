# AstroForge Architecture & AI Integration

**Last Updated:** 2026-12-06  
**Target Architecture:** C++20 Core Engine + Qt 6 / QML UI + Python 3.11+ AI Workers + CLI/AI Interfaces.

---

## 1. Integration Topology

AstroForge separates deterministic, low-latency application logic from heavy tensor computation:

1. **C++20 Independent Engine & Qt 6 / QML Frontend:**
   - Handles UI rendering, project state, canvas/scene graph, file I/O, and deterministic image/geometry ops (`OpenCV`, `libvips`).
   - Communicates with AI workers via local IPC (gRPC / Unix domain sockets / named pipes / ZeroMQ) or HTTP/JSON for cloud/hybrid endpoints.
   - Can embed lightweight C++ inference directly via **ONNX Runtime (C++ API)**, **OpenVINO (C++ API)**, or **llama.cpp** for zero-Python local features (e.g., fast embeddings, small classifiers, local SLM).
2. **Python 3.11+ Worker Coordinator:**
   - Manages PyTorch 2.x, `diffusers`, `transformers`, `vLLM`, and `PEFT`/`S-LoRA`.
   - Enforces **sequential module offloading** on consumer GPUs (8–16 GB VRAM) to prevent Windows WDDM shared-memory spills.
   - Exposes structured JSON/Protobuf schemas for tool calling, progress streaming, and cancellation.
3. **Hybrid Local / Cloud Routing:**
   - **Local-First:** Privacy-sensitive ops, low-latency CV (`SAM 2.1`, `BiRefNet`, `LaMa`), and offline SLMs (`Qwen2.5-VL-7B` INT4, `Qwen3-4B`).
   - **Cloud Burst:** Heavy reasoning LLMs, large-context RAG, or high-VRAM generative models when local hardware is insufficient.

---

## 2. Cross-Cutting Engineering Requirements

- **Model Orchestration:** Unified model registry tracking weights, quantization format (FP16/BF16/FP8/INT4/GGUF), VRAM footprint, and license status.
- **Resource Management:** Explicit VRAM budgeting, KV-cache limits, and cancellation tokens propagated from Qt UI -> C++ Engine -> Python Worker.
- **Provenance & Safety:** C2PA signing (`c2pa-rs` / `c2pa-python`) for generated media; input/output guardrails for agentic and LLM workflows.
