# Large Language Models (LLMs) & Small Language Models (SLMs)

**Last Updated:** 2026-12-06  
**Adoption Status:** `ADOPTED` (`vLLM` + `Qwen3`/`Qwen2.5` family)

---

## 1. Transformer Architectures

| Variant | Mechanism | Representative Models | Primary Use |
| :--- | :--- | :--- | :--- |
| **Decoder-Only (Causal)** | Autoregressive next-token prediction with causal mask. | `Qwen3`, `Llama 3.1/3.3`, `Mistral`, `Phi-4`, `Gemma 2/3` | Chat, reasoning, code, tool calling, planning. |
| **Encoder-Only (Bidirectional)** | Masked Language Modeling (MLM); full bidirectional context. | `ModernBERT`, `DeBERTa-v3`, `BGE-M3` | Embeddings, reranking, NER, text classification. |
| **Encoder-Decoder (Seq2Seq)** | Bidirectional encoder + autoregressive decoder. | `T5` / `Flan-T5`, `mBART` | Translation, T5 text encoding in DiTs (`FLUX`/`SD3`). |

---

## 2. Key LLM Capabilities for AstroForge

- **Small Language Models (SLMs, 1B–9B):** `Qwen3-4B` (Apache 2.0), `Phi-4-mini` (MIT), `Llama-3.2-3B` — fit in 2–6 GB VRAM (INT4/FP8) for local intent routing, prompt expansion, and UI assistance.
- **Reasoning Models:** Test-time compute / Chain-of-Thought (CoT) models (e.g., `Qwen3` thinking mode, `DeepSeek-R1` distillations) for complex multi-step planning.
- **Structured Output & Tool Calling:** Constrained decoding (JSON Schema / CFG via `vLLM` Guided Decoding or `llama.cpp` GBNF) guarantees valid JSON for C++20/Qt6 IPC.
- **Model Routing:** Route simple queries/classification to local SLMs or classical NLP, and complex reasoning to larger local/cloud models.
- **Context Management:** Sliding window, KV-cache quantization, prompt caching, and semantic compaction.
