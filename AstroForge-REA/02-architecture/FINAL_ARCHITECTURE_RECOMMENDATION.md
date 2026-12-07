# Final Architecture Recommendation for AstroForge

**Date:** 2026-11-30  
**Confidence Level:** `HIGH` (Supported by verified open-weight models, benchmarks, and commercial licenses)

## 1. Blueprint Overview
AstroForge should be built as a **Hybrid Modular VLM + Flow-Matching DiT + Specialist Pipeline** rather than a monolithic model from scratch or a pure wrapper around OpenAI/Google APIs.

```mermaid
flowchart TB
    Req[User Request + History + Refs] --> Router{Local vs Cloud Router}
    Router -->|Local Privacy / Light Ops| Local[Local Engine: FLUX.2 klein 4B + SAM2 + BiRefNet]
    Router -->|Cloud / Heavy| GW[Rust/TS API Gateway]
    GW --> VLM[VLM Planner: Qwen2.5-VL-7B + Edit DAG]
    VLM -->|Fast T2I| Klein[FLUX.2 klein 4B Apache 2.0]
    VLM -->|High-Detail / Text| HiDream[HiDream-I1/E1 MIT + Llama3.1]
    VLM -->|Multi-Ref / Unified Edit| Omni[OmniGen2 Apache 2.0]
    VLM -->|Local Pixel Edit| MaskPipe[SAM 2.1 + LaMa / BrushNet]
    Klein & HiDream & Omni & MaskPipe --> Post[BiRefNet / IC-Light v1 / Real-ESRGAN / StarVector]
    Post --> Safe[Output Safety + c2pa-rs Signer + S3/R2]
```

## 2. Decision Matrix (Required Evaluation Criteria)

- **Evidence:** All core models (`FLUX.2 [klein] 4B`, `OmniGen2`, `HiDream-I1/E1`, `SAM 2.1`, `BiRefNet`, `LaMa`, `Real-ESRGAN`, `Qwen2.5-VL-7B`) verified via primary repos/HF cards ([SOURCE_VERIFICATION.md](../11-reference-and-validation/SOURCE_VERIFICATION.md)).
- **Alternatives:** (1) Pure OpenAI/Gemini API wrapper (zero moat, 10×–40× higher COGS); (2) Training custom 32B+ omnimodal model (\$1M–\$10M+, rejected); (3) `FLUX.2 [dev]` / `Qwen-Image-2.1` (non-commercial self-host, rejected).
- **Advantages:** 100% commercially clear self-hosting, pixel-locked edits outperforming ChatGPT's drift, strict local privacy option, and <\$0.01/image cloud COGS.
- **Disadvantages:** Higher orchestration complexity (managing 5+ model weights & VRAM cache) vs. a single proprietary API call.
- **Licensing Implications:** Core stack is Apache 2.0 / MIT / BSD-3; `HiDream-I1` requires `"Built with Llama"` (<700M MAU) and `FLUX.1-schnell` Apache 2.0 VAE; `BrushNet`/`IC-Light v1` inherit OpenRAIL ethical clauses.
- **Hardware & Cost:** Local ≥8–12GB VRAM runs `FLUX.2 [klein] 4B` + auxiliaries; Cloud L40S/H100 runs full stack at **~\$0.0009–\$0.0088/image** at 70% utilization (use serverless per-second billing below 500 imgs/day).
- **Known Limitations:** Native SVG (`StarVector`) and animated GIF (`Wan2.1`) require secondary pipelines; `OmniGen2` L40S latency and TensorRT `FLUX.2 [klein]` gains require Phase B/D empirical benchmarking.
