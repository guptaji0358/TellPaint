# RAG and Knowledge Systems

**Last Updated:** 2026-12-06  
**Adoption Status:** `EVALUATE`

---

## 1. Retrieval Architectures

- **Dense Retrieval:** Bi-encoder embeddings (`BGE-M3`, `Nomic Embed`) indexed via HNSW / IVF-PQ. Captures semantic meaning.
- **Sparse Retrieval:** Lexical matching (`BM25`, `SPLADE`). Excels at exact keywords, error codes, and symbol names.
- **Hybrid Search:** Combines Dense + Sparse via **Reciprocal Rank Fusion (RRF)** — consistently outperforms either alone.
- **Reranking:** Cross-encoder (`bge-reranker-v2-m3`, Apache 2.0/MIT) scores top-$K$ candidates jointly for high precision.

---

## 2. Advanced RAG Patterns

- **Graph RAG:** Extracts entities/relations into a Knowledge Graph (e.g., `NetworkX`, `Neo4j`) to answer multi-hop structural queries.
- **Agentic RAG:** Agent iteratively plans queries, evaluates retrieved context, and re-queries if insufficient.
- **Multimodal RAG:** Indexes images, diagrams, and PDFs using VLMs or multimodal embeddings (`SigLIP 2`, `ColPali`).

---

## 3. Vector Databases & Indexing

| Database | License | Deployment | AstroForge Fit |
| :--- | :--- | :--- | :--- |
| **`sqlite-vec`** | MIT / Apache 2.0 | Embedded (in-process C/C++/Python) | **Best for local desktop** zero-dependency storage. |
| **`FAISS`** | MIT | Embedded library (CPU/GPU) | High-speed in-memory similarity search. |
| **`Qdrant`** | Apache 2.0 | Local binary or Cloud/Docker | **Best for server/hybrid** hybrid search + filtering. |

- **Chunking Strategies:** Fixed-size with overlap, Recursive character/AST-aware (for code), Semantic chunking, and Parent-Document retrieval.
