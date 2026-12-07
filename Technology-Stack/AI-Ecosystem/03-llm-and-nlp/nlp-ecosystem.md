# Natural Language Processing (NLP) Ecosystem

**Last Updated:** 2026-12-06  
**Adoption Status:** `EVALUATE`

---

## 1. Core NLP Tasks: AI vs. Classical

| Task | Modern AI Approach | Classical / Lightweight Approach | AstroForge Recommendation |
| :--- | :--- | :--- | :--- |
| **Tokenization** | BPE (`tiktoken`), WordPiece, Unigram (`SentencePiece`) | Whitespace / Regex | Use model-native tokenizers (`transformers` / `tokenizers`). |
| **Text Embeddings** | `BGE-M3` (MIT), `Nomic Embed` (Apache 2.0), `E5` | TF-IDF, BM25 | Hybrid: `BGE-M3` + BM25. |
| **Text Classification & Intent** | `ModernBERT` / `DeBERTa-v3` / SLM | TF-IDF + Logistic Regression / SVM | Classical ML for <1ms local intent; `ModernBERT` for nuanced semantics. |
| **Named Entity Recognition (NER)** | `GLiNER` (Apache 2.0, zero-shot), `spaCy` | Regex, Dictionary/Trie | `spaCy` (MIT) or `GLiNER` for zero-shot entity extraction. |
| **Summarization & Translation** | `Qwen3` / `Llama 3` / `NLLB-200` | Extractive (TextRank) | LLM for abstractive; `NLLB-200` for offline translation. |
