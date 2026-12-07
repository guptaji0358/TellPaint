# MLOps & AI Infrastructure

**Last Updated:** 2026-12-06  
**Adoption Status:** `ADOPTED` (`OpenTelemetry` + `DCGM`); `EVALUATE` (Registry/Tracking)

---

## 1. Core Infrastructure Components

- **Model Registry & Versioning:** Hugging Face Hub / local `safetensors` + JSON manifest (SHA-256, license, quantization, VRAM profile).
- **Experiment Tracking:** `MLflow` (Apache 2.0) or `Weights & Biases` (SaaS) for training/fine-tuning runs.
- **Pipeline & CI/CD for ML:** Automated model export checks (ONNX/GGUF), schema validation, and regression evals (`Promptfoo` / `pytest`) on PRs.
- **GPU Scheduling & Resource Management:**
  - Local: Explicit VRAM budgeter in C++20/Python coordinator with sequential offloading.
  - Cloud: Kubernetes + NVIDIA GPU Operator + `DCGM` exporter.
- **Observability:** `OpenTelemetry` traces spanning Qt6 UI $\to$ C++20 Engine $\to$ Python Worker $\to$ GPU kernel execution.
