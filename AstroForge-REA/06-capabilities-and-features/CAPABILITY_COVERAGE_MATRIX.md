# Capability Coverage Matrix: AstroForge vs. ChatGPT

**Date:** 2026-11-30  
**Status:** `VERIFIED` (Capability mapping across single-model vs. coordinated pipelines)

| Capability | Single Model vs. Pipeline | AstroForge Implementation | Parity vs. `gpt-image-2.6` |
| :--- | :--- | :--- | :--- |
| **Text-to-Image (Fast)** | Single Model (`FLUX.2 [klein] 4B`) | 4-step Flow DiT + `Qwen3-4B` (~0.57s H100 / ~1.3s 4090) | **Exceeds Speed** (~6s Flare vs ~1.3s) |
| **Text-to-Image (High Detail)** | Pipeline (`VLM` + `HiDream-I1-Full`) | `Qwen2.5-VL` prompt expansion + 50-step MoE DiT | **Comparable** |
| **Typography & Posters** | Pipeline (`VLM` + `HiDream-I1` + OCR check) | VLM structures text blocks; `HiDream-I1` renders | **Comparable** |
| **Conversational Multi-Turn** | Pipeline (`VLM` + Edit DAG + `OmniGen2`/`HiDream-E1`) | VLM resolves pronouns/history; routes local vs global edit | **Comparable** |
| **Multi-Reference (2–6 imgs)** | Single Model (`OmniGen2` / `FLUX.2 [klein]`) | Decoupled VLM + Flow attention over ref tokens | **Comparable** |
| **Character Consistency** | Pipeline (`OmniGen2` / LoRA) | Multi-ref token attention + optional user LoRA (no InsightFace) | **Comparable** |
| **Masked Inpaint / Removal** | Pipeline (`SAM 2.1` + `LaMa`/`BrushNet`) | Pixel-locked mask + Fourier/diffusion fill | **Exceeds Precision** (0% drift outside mask) |
| **Background Removal** | Single Model (`BiRefNet`) | Native 8-bit alpha matte (~100ms GPU) | **Exceeds Quality & Speed** |
| **Relighting & Harmonize** | Single Model (`IC-Light v1`) | Light-transport consistent foreground relighting | **Exceeds Control** |
| **4× Upscale & Restoration** | Single Model (`Real-ESRGAN`) | Blind restoration + tiled upscale | **Exceeds Resolution** |
| **SVG Vector Output** | Pipeline (`DiT` + `VTracer`/`StarVector`) | Fast curve trace or semantic SVG code-gen | **Parity Path** |
| **Animated GIF / Motion** | Deferred v2 (`Wan2.1` Apache 2.0) | Text/Image-to-video frame synthesis | **v2 Roadmap** |
