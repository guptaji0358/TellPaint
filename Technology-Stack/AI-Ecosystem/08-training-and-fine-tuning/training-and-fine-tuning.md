# Model Training & Adaptation

**Last Updated:** 2026-12-06  
**Adoption Status:** `EVALUATE` (PEFT/LoRA/QLoRA); `REJECTED` (Pretraining from scratch)

---

## 1. Adaptation & Fine-Tuning Spectrum

| Method | Mechanism | VRAM Requirement | AstroForge Fit |
| :--- | :--- | :--- | :--- |
| **Pretraining from Scratch** | Train all weights on trillions of tokens/images. | Multi-node H100/B200 (\$1M–\$10M+) | `REJECTED` (cost & IP liability). |
| **Full Fine-Tuning** | Update all model parameters on domain data. | High (4× model size in BF16 + Adam) | `DEFERRED` (only for small <1B CV models). |
| **LoRA / PEFT** | Freeze base weights; train low-rank adapter matrices ($A \cdot B$). | Low (~1–2% trainable params) | `ADOPTED` (style/domain LoRAs, `S-LoRA` hot-swap). |
| **QLoRA** | 4-bit NF4 quantized base + BF16 LoRA adapters. | Very Low (fits 7B–14B on 16–24 GB GPU) | `EVALUATE` (local/cloud custom SLM tuning). |
| **RLHF / DPO / GRPO** | Align model outputs to human/verifiable preferences. | Medium–High | `DEFERRED` (use pre-aligned open weights). |
| **Knowledge Distillation** | Train small student model to mimic large teacher. | Medium | `EVALUATE` (distilling specialized CV/SLM tasks). |
| **QAT & Pruning** | Quantization-Aware Training & structured weight pruning. | Medium | `DEFERRED` (prefer post-training quantization first). |

---

## 2. Frameworks

- **Hugging Face `PEFT` & `TRL` (Apache 2.0):** Standard for LoRA, QLoRA, SFT, and DPO.
- **`Accelerate` / `DeepSpeed` / `FSDP`:** Multi-GPU distributed training when scaling beyond single-GPU.
