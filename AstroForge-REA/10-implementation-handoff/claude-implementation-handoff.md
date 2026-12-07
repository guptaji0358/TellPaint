# Claude Implementation Handoff Specification

**Date:** 2026-11-30 (Final Gap Analysis Integrated)  
**Target Consumer:** Claude (Future Software Implementation Engineer)  
**Constraint:** Do **not** begin implementation during the REA phase; start from this spec when implementation is authorized.

## 1. Mission & Blueprint
Build **AstroForge** as a **Hybrid Modular VLM + Flow-Matching DiT + Specialist Pipeline** ([FINAL_ARCHITECTURE_RECOMMENDATION.md](../02-architecture/FINAL_ARCHITECTURE_RECOMMENDATION.md)) achieving parity with `gpt-image-2.6` ([CAPABILITY_COVERAGE_MATRIX.md](../06-capabilities-and-features/CAPABILITY_COVERAGE_MATRIX.md)) and outperforming it on pixel-locked masked editing, local privacy, and cloud COGS.

## 2. Recommended Commercially Safe Stack ([RECOMMENDED_TECHNOLOGY_STACK.md](../../Technology-Stack/RECOMMENDED_TECHNOLOGY_STACK.md))
- **VLM Planner & Edit DAG:** `Qwen2.5-VL-7B-Instruct` (Apache 2.0, `vLLM`) + PostgreSQL Edit DAG ([MODEL_ORCHESTRATION_STRATEGY.md](../05-model-orchestration/MODEL_ORCHESTRATION_STRATEGY.md))
- **Fast/Local Generation:** `FLUX.2 [klein] 4B` + `Qwen3-4B` (100% Apache 2.0) + `TeaCache`
- **High-Detail & Multi-Ref:** `HiDream-I1/E1` (MIT + Llama 3.1 Comm. + `FLUX.1-schnell` Apache 2.0 VAE) & `OmniGen2` (`Qwen2.5-VL-3B`, 100% Apache 2.0)
- **Editing & Post-Processing:** `SAM 2.1` (Apache 2.0), `BiRefNet` (MIT), `LaMa` (Apache 2.0), `BrushNet` (Apache 2.0 + OpenRAIL), `IC-Light v1` (Apache 2.0 / OpenRAIL-M), `Real-ESRGAN` (BSD-3), `VTracer`/`StarVector` (SVG), `c2pa-rs`/`c2pa-python`
- **Gateway & Workers:** Rust (`Axum`) or TS (`Fastify`) Gateway + Redis + PostgreSQL + Python (`PyTorch 2.x`, `diffusers`, `libvips`, `OpenCV`) GPU Workers + `OpenTelemetry`/`DCGM`.

## 3. Phased Implementation Order & Acceptance Criteria
1. **Phase A (Contracts, Safety & Edit DAG):** Implement [job-request-schema.json](../02-architecture/job-request-schema.json), PostgreSQL Edit DAG, S3/R2 pre-signed URLs, and `libvips` magic-byte/EXIF sanitizer.
2. **Phase B (Fast T2I & Benchmarks):** Deploy `FLUX.2 [klein] 4B` with `TeaCache` + sequential CPU offload; benchmark TensorRT vs `torch.compile`.
3. **Phase C (Pixel-Locked Editing):** Integrate `SAM 2.1`, `BiRefNet`, `LaMa`, `BrushNet`, `IC-Light v1`, `Real-ESRGAN`.
4. **Phase D (VLM Planner & Multi-Ref):** Integrate `Qwen2.5-VL-7B`, `OmniGen2`, `HiDream-I1/E1`, and `VTracer`/`StarVector`.
5. **Phase E (Hybrid Router & Compliance):** Add local/cloud router, `c2pa-rs` signing, `"Built with Llama"` / Apache/MIT `NOTICE` bundles ([COMMERCIAL_READINESS.md](../08-security-and-compliance/COMMERCIAL_READINESS.md)), and GenEval/OCR CI.

**Acceptance:** Cloud COGS **< \$0.01/image** at scale; 100% allowlisted weights; 0% WDDM VRAM spill crashes on 8–12GB local GPUs.
