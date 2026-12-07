# AI, Machine Learning, and Deep Learning Foundations

**Last Updated:** 2026-12-06  
**Status:** Foundational Reference

---

## 1. Core Learning Paradigms

| Paradigm | Mechanism | Primary Use Cases in AstroForge |
| :--- | :--- | :--- |
| **Supervised Learning** | Learns mapping $f: X \to Y$ from labeled pairs $(x_i, y_i)$. | Image classification, object detection, semantic segmentation, intent classification. |
| **Unsupervised Learning** | Discovers latent structure, clusters, or density without labels. | Asset clustering, color palette extraction ($k$-means), anomaly detection, PCA. |
| **Semi-Supervised Learning** | Combines small labeled sets with large unlabeled corpora (pseudo-labeling, consistency). | Domain-specific asset tagging where manual annotation is expensive. |
| **Self-Supervised Learning (SSL)** | Generates supervisory signals from data itself (masked modeling, contrastive learning). | Foundation model pretraining (ViT/DINOv2, LLMs, CLIP/SigLIP). |
| **Reinforcement Learning (RL)** | Optimizes sequential policy $\pi(a\|s)$ via reward signals. | RLHF/GRPO for reasoning LLMs; UI/workflow optimization. |
| **Transfer Learning** | Reuses pretrained representations on downstream tasks. | Adapting SAM 2.1, Qwen2.5-VL, or FLUX.2 via LoRA/PEFT. |
| **Representation Learning** | Learns compact, semantically meaningful latent spaces/embeddings. | Cross-modal search, style/content disentanglement, RAG embeddings. |

---

## 2. Neural Network Architectures

- **Convolutional Neural Networks (CNNs):** Translation-equivariant spatial filters; still optimal for ultra-fast, low-VRAM edge CV (e.g., `Real-ESRGAN`, `LaMa` FFC, `OpenCV` DNN).
- **Transformers (Self-Attention):** Global context modeling via $O(N^2)$ attention; backbone of LLMs, VLMs, ViTs, and Diffusion Transformers (DiTs).
- **State Space Models (SSMs / Mamba):** Linear-time $O(N)$ sequence modeling; emerging alternative for long-context and hybrid architectures.
- **Graph Neural Networks (GNNs):** Message passing over non-Euclidean graphs (scene graphs, dependency graphs, knowledge graphs).
