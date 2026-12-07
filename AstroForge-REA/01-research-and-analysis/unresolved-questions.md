# Unresolved Questions & Future Engineering Decisions

**Date Checked:** 2026-11-30

These items cannot be resolved purely from documentation and require empirical benchmarking during Claude's future implementation phase (or legal counsel review):

1. **VLM Planner Selection:** Should AstroForge's conversational planner run a self-hosted `Qwen2.5-VL-7B` (Apache 2.0) on GPU or call a lightweight frontier VLM API? *(Trade-off: privacy/COGS vs. complex spatial reasoning quality.)*
2. **Primary High-Detail Backbone:** Empirical head-to-head benchmark (GenEval + OCR + human blind eval) between `HiDream-I1-Full` (MIT) and `OmniGen2` (Apache 2.0) on target L40S/H100 hardware.
3. **SVG Vector Output (`2.6` Parity):** `gpt-image-2.6` outputs native SVGs. AstroForge must decide between raster-to-vector post-processing (`vtracer` / `potrace`) vs. integrating an SVG-native LLM generator (e.g., StarVector).
4. **Animated GIF / Motion Support:** Whether to integrate `Wan2.1` (Apache 2.0) in v1 or defer motion/GIF generation to v2 due to VRAM/latency cost.
5. **BFL Enterprise Licensing ROI:** Whether enterprise demand justifies negotiating a paid commercial license for `FLUX.2 [dev]` (32B) vs. staying 100% Apache 2.0 / MIT.
6. **Exact TensorRT Speedup on `FLUX.2 [klein] 4B`:** Measure actual ms/step on RTX 4070, RTX 4090, and L40S before committing to TensorRT engine build complexity vs. `torch.compile`.
