# AI vs. Conventional Algorithmic Approaches

**Last Updated:** 2026-12-06  
**Principle:** Never use AI where a deterministic, conventional algorithm is faster, more reliable, or exact; conversely, do not reject AI where semantic understanding is required.

---

| Capability | Conventional / Algorithmic | AI / ML Approach | Hybrid / Recommended |
| :--- | :--- | :--- | :--- |
| **Image Resizing & Color Space** | `libvips` / `OpenCV` (exact, <1ms, zero VRAM) | Neural upscaling (`Real-ESRGAN`) | **Conventional** for downscale/color; **AI** only for >2× super-res. |
| **Image Segmentation** | GrabCut, Watershed, Thresholding | `SAM 2.1` (semantic/zero-shot) | **Hybrid:** Classical for simple masks; `SAM 2.1` for complex objects. |
| **Image Registration / Alignment** | SIFT/ORB + RANSAC (`OpenCV`) | `LightGlue` / `LoFTR` | **Conventional** for rigid/textured; **AI** for extreme viewpoint/lighting. |
| **Vectorization (Raster $\to$ SVG)** | `VTracer` (curve fitting, fast CPU) | `StarVector` (VLM code-gen) | **Hybrid:** `VTracer` for speed; `StarVector` for semantic icons. |
| **Text Search** | `BM25` / SQLite FTS5 (exact, instant) | Dense embeddings (`BGE-M3`) | **Hybrid:** BM25 + Dense via RRF. |
| **Intent / Command Routing** | Regex / Trie / Fuzzy match | SLM (`Qwen3-4B`) | **Hybrid:** Deterministic parser first; SLM fallback for natural language. |
