# Feasibility Assessment & Risk Register

**Date Checked:** 2026-11-30

## 1. Overall Technical & Commercial Feasibility: **HIGH**
Combining Apache 2.0 / MIT flow-matching DiTs (`FLUX.2 [klein] 4B`, `HiDream-I1/E1`, `OmniGen2`) with specialized editing models (`SAM 2.1`, `BiRefNet`, `LaMa`, `IC-Light v1`, `Real-ESRGAN`) and a VLM orchestrator makes independent parity with ChatGPT Image Generation technically and legally achievable at **10×–40× lower per-image cloud COGS** than proprietary APIs.

## 2. Key Risks & Mitigations

| Risk Category | Specific Risk | Severity | Mitigation |
| :--- | :--- | :--- | :--- |
| **Legal / Licensing** | Accidental inclusion of non-commercial weights (`FLUX.2 [dev]`, `RMBG-2.0`, `SUPIR`, `HunyuanImage`) | **High** | Enforce CI license allowlist (`Apache-2.0`, `MIT`, `BSD-3`, `OpenRAIL-M`) |
| **Technical Quality** | Multi-turn identity drift after >4 sequential edits | **Medium** | Combine `OmniGen2`/`HiDream-E1` with `SAM 2.1` pixel-preserving masks for local edits |
| **Infrastructure** | Cold-start latency (10–30s) when loading 17B–32B models | **Medium** | Pin `FLUX.2 [klein] 4B` warm; use NVMe `mmap` + affinity routing for `HiDream-I1` |
| **Hardware** | Silent Windows WDDM VRAM spill causing 10× slowdowns locally | **Medium** | Explicit VRAM budgeter + sequential module CPU offloading |
| **Safety / Abuse** | Generation of CSAM, deepfakes, or malicious upload exploits | **High** | Magic-byte + `libvips` sandbox + dual-stage text/vision safety classifiers + C2PA |
