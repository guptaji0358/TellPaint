# Inference, Serving & Hardware Optimization

**Last Updated:** 2026-12-06  
**Note:** Complements [hardware-classes-and-backends.md](../../hardware-classes-and-backends.md) and [inference-and-serving-stack.md](../../inference-and-serving-stack.md).

---

## 1. Key Optimization Techniques

- **Quantization:**
  - *PTQ (Post-Training Quantization):* `FP8` (Ada/Hopper), `INT8`, `INT4` (`AWQ`, `GPTQ`, `NF4`, `GGUF Q4_K_M`). Reduces VRAM 2×–4× and boosts memory-bandwidth-bound decoding.
- **KV Cache Optimization:** `PagedAttention` (`vLLM`) eliminates memory fragmentation; FP8 KV-cache doubles effective context capacity.
- **Continuous Batching:** Dynamic iteration-level scheduling in `vLLM` / `TensorRT-LLM` maximizes cloud GPU utilization.
- **Speculative Decoding:** Small draft model proposes tokens verified in parallel by target LLM (1.5×–2.5× speedup, lossless).
- **DiT Acceleration:** `TeaCache` (2–3× training-free DiT speedup), `FlashAttention-2/3`, `torch.compile`, and `TensorRT` engines.

---

## 2. Deployment Modes

- **Local AI:** `ONNX Runtime` (C++20/DirectML/CUDA), `OpenVINO` (Intel iGPU/NPU), `llama.cpp` (GGUF), Python worker (`PyTorch`/`diffusers`).
- **Cloud AI:** `vLLM` / `NVIDIA Triton` behind Rust/TS API gateway with `OpenTelemetry` + `DCGM`.
- **Hybrid AI:** Local-first for privacy/low-latency CV & SLMs; seamless cloud burst for heavy reasoning or high-VRAM DiTs.
