# AI Evaluation & Benchmarking Framework

**Last Updated:** 2026-12-06  
**Adoption Status:** `EVALUATE`

---

## 1. Domain-Specific Evaluation Metrics

| Domain | Metrics & Benchmarks | Tools |
| :--- | :--- | :--- |
| **Classical ML & CV** | F1, mAP (detection), mIoU (segmentation), ROC-AUC, Calibration (ECE). | `scikit-learn`, `torchmetrics` (Apache 2.0) |
| **Generative Image Quality** | FID, CLIPScore, PickScore, HPSv2, LPIPS, SSIM/PSNR (restoration). | `pyiqa`, `torchmetrics` |
| **LLM & Reasoning** | Exact Match, Pass@k (code), JSON Schema validity, LLM-as-a-Judge. | `lm-evaluation-harness` (MIT), `Promptfoo` (MIT) |
| **RAG Systems** | Context Precision/Recall, Faithfulness, Answer Relevance (RAGAS). | `RAGAS` (Apache 2.0), `TruLens` |
| **Agents & Tool Calling** | Task completion rate, tool-call accuracy, step efficiency, latency/cost. | Custom trajectory harnesses |
| **System Performance** | TTFT (Time to First Token), TPOT, ITL, VRAM peak, WDDM spill check. | `OpenTelemetry`, `DCGM`, `pytest-benchmark` |
