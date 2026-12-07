# Vision-Language & Multimodal AI

**Last Updated:** 2026-12-06  
**Adoption Status:** `ADOPTED` (`Qwen2.5-VL-7B/3B`)

---

## 1. Vision-Language Models (VLMs) & MLLMs

- **Architecture:** Vision Encoder (e.g., ViT / SigLIP) $\to$ Projection/Adapter (MLP / Q-Former) $\to$ LLM Backbone.
- **Capabilities:** Image captioning, Visual Question Answering (VQA), UI/document understanding, spatial grounding (bounding boxes/points), and agentic planning.
- **Leading Open-Weight Models:**
  - `Qwen2.5-VL-7B-Instruct` & `Qwen2.5-VL-3B` (**Apache 2.0**): Dynamic resolution, strong OCR/grounding, ~5 GB INT4. **Adopted** in AstroForge.
  - `Qwen3-VL`: Next-gen successor (`EVALUATE`).
  - `InternVL2.5` / `Molmo`: Strong alternatives (`EVALUATE`).

---

## 2. Cross-Modal Embeddings

- **Models:** `SigLIP 2` (Apache 2.0), `OpenCLIP` (MIT), `Nomic Embed Vision` (Apache 2.0).
- **Use Case:** Text-to-image and image-to-image semantic search across local project assets and RAG knowledge bases.

---

## 3. Audio & Video AI (`DEFERRED`)

- **Speech Recognition (ASR):** `Whisper` / `faster-whisper` (MIT) — CTranslate2-accelerated local transcription.
- **Text-to-Speech (TTS):** `Kokoro` (Apache 2.0), `Piper` (MIT) — lightweight local neural TTS.
- **Video Understanding:** `Qwen2.5-VL` (supports video frames), `InternVideo2` — deferred until AstroForge video-editing milestones.
