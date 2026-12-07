# Testing, Benchmarks & Quality Evaluation

**Date Checked:** 2026-11-30  
**Status:** `VERIFIED` (Standard academic & production evaluation benchmarks)

## 1. Automated Evaluation Metrics

| Metric | What It Measures | Target Use in AstroForge |
| :--- | :--- | :--- |
| **GenEval** | Object count, color, spatial position, attribute binding | Validating T2I prompt adherence vs. ChatGPT baseline |
| **DPG-Bench** | Dense prompt following across long multi-clause descriptions | Evaluating VLM prompt-rewriting + `HiDream-I1` / `FLUX.2` |
| **OCR Accuracy (Word/Char)** | Spelling fidelity of rendered text inside images | Benchmarking typography pipelines |
| **CLIPScore / SigLIP** | Semantic alignment between prompt and generated image | Fast automated CI regression check |
| **ImageReward / HPSv2** | Human preference & aesthetic quality proxy | Comparing quantization (`BF16` vs `FP8` vs `NF4`) degradation |
| **LPIPS / SSIM / PSNR** | Perceptual & pixel fidelity in unmasked regions | Verifying `LaMa` / `BrushNet` / `BiRefNet` do not corrupt untouched pixels |
| **FID (Fréchet Inception Dist.)** | Distribution realism vs. reference dataset | Offline model/LoRA validation |

## 2. Conversational & Multi-Turn Evaluation

Because ChatGPT excels at **multi-turn editing**, AstroForge requires a **Multi-Turn Edit Benchmark**:
- 3–5 sequential edit prompts on a base image (e.g., add object $\rightarrow$ change lighting $\rightarrow$ swap background $\rightarrow$ add text).
- Measure **Identity Preservation** (ArcFace/DINOv2 cosine similarity on unedited subjects) and **Instruction Compliance** (VLM-as-a-Judge).
