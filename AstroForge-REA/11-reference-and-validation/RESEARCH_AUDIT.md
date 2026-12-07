# AstroForge Second-Pass Research Audit

**Audit Date:** 2026-11-30  
**Scope:** Full accuracy, licensing, hardware, cost, and source audit of all 38 initial REA documents.

## 1. Audit Summary Metrics

| Metric | Count | Notes |
| :--- | :--- | :--- |
| **Total Claims Audited** | **64** | Spanning models, licenses, VRAM, latency, pricing, and ChatGPT hypotheses |
| **Verified (`VERIFIED`)** | **51** | Confirmed against primary model cards, licenses, papers, or official pricing |
| **Requiring Correction (`PARTIALLY VERIFIED` → Fixed)** | **8** | License nuances, `LaMa` license, VRAM/step conditions, cost utilization caveats |
| **Hypotheses Properly Labeled (`HYPOTHESIS`)** | **3** | ChatGPT AR+diffusion detokenizer, KV-cache reuse, quality-tier step scaling |
| **Unsupported / Unverified (`UNKNOWN`)** | **2** | Exact L40S ms/step for `OmniGen2` & TensorRT `FLUX.2 [klein]` speedup (flagged for Phase B/D) |

## 2. Corrections Applied in Second Pass

1. **`LaMa` License (`05-image-editing`, `14-commercial`):** Corrected from `MIT` to **Apache 2.0** (code & weights), noting **Places2** training dataset provenance.
2. **`HiDream-I1` Dependency License (`14-commercial`):** Core DiT code & weights are **MIT**, but its text encoder (`Meta-Llama-3.1-8B-Instruct`) is governed by the **Llama 3.1 Community License** (700M MAU cap, `"Built with Llama"` attribution).
3. **`BrushNet` Base Dependency (`05-image-editing`, `14-commercial`):** Code & adapter weights are **Apache 2.0**, but runtime requires SD 1.5 (**OpenRAIL-M**) or SDXL (**OpenRAIL++**).
4. **Hardware & Latency Qualifications (`09-hardware`, `13-performance`):** Qualified `FLUX.2 [klein] 4B` (4 steps, BF16: ~0.57s H100, ~1.30s RTX 4090) and `HiDream-I1` (`Fast` 16 steps vs `Full` 50 steps, ~37 GB FP16 / ~19 GB INT8 / ~9.3–16 GB NF4).
5. **Cost Utilization & TCO (`13-performance`):** Added low-utilization (<15%) caveat showing serverless/API can beat idle dedicated GPUs, plus VLM planner & cold-start overhead.

## 3. Missing Backend Technologies Identified

- **TeaCache:** Training-free 2–3× DiT speedup compatible with LoRAs/ControlNets.
- **StarVector / VTracer:** Semantic code-gen vs. algorithmic SVG vectorization for `gpt-image-2.6` SVG parity.
- **`c2pa-rs` / `c2pa-python`:** Official Rust/Python CAI libraries for C2PA signing.
- **Multi-LoRA Serving (`S-LoRA` / `PEFT`) & Observability (`OpenTelemetry` + `DCGM`).**
