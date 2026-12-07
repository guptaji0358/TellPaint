# Recommended, Rejected & Deferred AI Technologies

**Last Updated:** 2026-12-06  
**Note:** Complements [RECOMMENDED_TECHNOLOGY_STACK.md](../../RECOMMENDED_TECHNOLOGY_STACK.md) and [REJECTED_TECHNOLOGIES.md](../../REJECTED_TECHNOLOGIES.md).

---

## 1. Recommended Ecosystem Summary (Beyond Image Gen)

- **C++20 Embedded Inference:** `ONNX Runtime` (MIT), `OpenVINO` (Apache 2.0), `llama.cpp` (MIT, evaluate).
- **LLM / VLM Serving:** `vLLM` (Apache 2.0) + `Qwen2.5-VL-7B/3B` (Apache 2.0) + `Qwen3-4B` (Apache 2.0).
- **RAG & Vector Search:** `sqlite-vec` (MIT/Apache 2.0, local) + `Qdrant` (Apache 2.0, server) + `BGE-M3` (MIT) + `BM25`.
- **Classical ML & CV:** `scikit-learn` (BSD-3), `XGBoost` (Apache 2.0), `OpenCV` (Apache 2.0), `libvips` (LGPL).
- **Agents & Integration:** `MCP` (MIT) + constrained JSON decoding.
- **Safety & Observability:** `c2pa-rs` / `c2pa-python`, `OpenTelemetry`, NVIDIA `DCGM`.

---

## 2. Rejected & Deferred Register (Ecosystem-Wide)

| Technology | Status | Rationale |
| :--- | :--- | :--- |
| **Ultralytics YOLO (v8/v11)** | `REJECTED` | `AGPL-3.0` license incompatible with commercial proprietary distribution without paid license. Use `RT-DETR` (Apache 2.0). |
| **Pretraining Foundation Models** | `REJECTED` | Prohibitive compute (\$1M–\$10M+) and IP/data liability. |
| **Audio (ASR/TTS) & Video Gen** | `DEFERRED` | Validated (`Whisper`, `Kokoro`), deferred until audio/video milestones. |
| **Robotics / Embodied AI** | `OUT OF SCOPE` | Outside AstroForge's software domain. |
