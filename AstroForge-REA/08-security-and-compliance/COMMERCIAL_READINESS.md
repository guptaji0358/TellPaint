# Commercial Readiness Assessment

**Audit Date:** 2026-11-30  
**Verdict:** `VERIFIED` — **READY FOR COMMERCIAL IMPLEMENTATION** (subject to dependency compliance below)

## 1. End-to-End License Audit (Code vs. Weights vs. Dependencies)

| Component | Code License | Weights License | Hidden / Runtime Dependency | Commercial Verdict |
| :--- | :--- | :--- | :--- | :--- |
| **`FLUX.2 [klein] 4B`** | Apache 2.0 | Apache 2.0 | `Qwen3-4B` (Apache 2.0) | **CLEAR (100% Apache 2.0)** |
| **`OmniGen2`** | Apache 2.0 | Apache 2.0 | `Qwen2.5-VL-3B-Instruct` (Apache 2.0) | **CLEAR (100% Apache 2.0)** |
| **`HiDream-I1` / `E1`** | MIT | MIT | `Llama-3.1-8B-Instruct` (Llama 3.1 Comm.) + FLUX VAE | **CLEAR with Attribution** (`"Built with Llama"`, <700M MAU, use FLUX.1-schnell Apache VAE) |
| **`SAM 2.1`** | Apache 2.0 | Apache 2.0 | None | **CLEAR** |
| **`BiRefNet`** | MIT | MIT | General weights only (avoid non-comm forks) | **CLEAR** |
| **`LaMa`** | Apache 2.0 | Apache 2.0 | Trained on Places2 (review commercial policy) | **CLEAR (Legal review advised on Places2)** |
| **`BrushNet`** | Apache 2.0 | Apache 2.0 | Requires SD 1.5 (OpenRAIL-M) or SDXL (OpenRAIL++) | **CLEAR under OpenRAIL ethical clauses** |
| **`IC-Light v1`** | Apache 2.0 | OpenRAIL-M | SD 1.5 base (OpenRAIL-M) | **CLEAR under OpenRAIL ethical clauses** |
| **`Real-ESRGAN`** | BSD-3 | BSD-3 | None | **CLEAR** |

## 2. Mandatory Commercial Compliance Checklist for Claude

1. **Attribution Notices:** Bundle `NOTICE` / copyright headers for Apache 2.0, MIT, BSD-3, and `"Built with Llama"` if `HiDream-I1` is enabled.
2. **Ethical Use Clauses:** Enforce Acceptable Use Policy (AUP) matching CreativeML OpenRAIL-M/++ (no CSAM, non-consensual deepfakes, illegal acts).
3. **LGPL Dynamic Linking:** Dynamically link `libvips` (`pyvips`) so LGPL does not propagate to proprietary AstroForge code.
4. **CI Weight Allowlist:** Block any Hugging Face model ID not on the approved commercial allowlist (`FLUX.2 [dev]`, `RMBG-2.0`, `SUPIR`, `HunyuanImage 3.0`, `Qwen-Image-2.1` remain `REJECTED`).
