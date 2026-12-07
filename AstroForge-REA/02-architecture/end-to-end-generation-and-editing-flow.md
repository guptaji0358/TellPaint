# End-to-End Backend Data Flow (26-Stage Pipeline)

**Date Checked:** 2026-11-30  
**Status:** `VERIFIED` (Proposed AstroForge pipeline synthesizing Section 3.8 checklist)

## 1. Complete Generation & Editing Pipeline

Stages 1–10 run on CPU/API/VLM; stages 11–18 run on GPU; stages 19–26 handle post-processing, safety, and delivery.

```mermaid
flowchart TD
    S1["1-2. Request Received & Validated"] --> S3["3. Input Image Decode & Magic-Byte Check"]
    S3 --> S4["4-5. VLM Prompt & Instruction Planning"]
    S4 --> S20a["Safety Pre-Check: Text & Input Images"]
    S20a -->|Pass| S6["6-9. Parallel: Text Encode + Ref Encode + Mask Prep"]
    S20a -->|Fail| Err["25. Reject & Log Audit"]
    S6 --> S10["10-12. Model Route, Load & VRAM Alloc"]
    S10 --> S13["13-15. Noise/Latent Prep & Flow/Diffusion Sampling"]
    S13 --> S16["16. VAE Decode to Pixel Space"]
    S16 --> S17["17-19. Optional: BiRefNet / IC-Light / Real-ESRGAN"]
    S17 --> S20b["20-21. Output Safety & Integrity Check"]
    S20b -->|Pass| S22["22-24. Encode PNG/WebP + C2PA Sign + S3 + Deliver"]
    S20b -->|Fail| Err
```

## 2. Parallelism, Optional Stages & Error Recovery

- **Parallel Operations:** Text encoding (T5/VLM) and reference image encoding (VAE/SAM 2) execute concurrently; safety classification runs in parallel with prompt expansion.
- **Optional Stages:** `SAM 2` segmentation (only on point/text mask), `BiRefNet` (only on `transparent` / `remove_bg`), `IC-Light v1` (only on `relight` / bg swap), `Real-ESRGAN` (only on `upscale` / `max` tier).
- **Error Recovery (Stage 25–26):**
  - *CUDA OOM:* Evict LRU cached models $\rightarrow$ retry with sequential CPU offload or NF4 quantization $\rightarrow$ failover to cloud queue.
  - *Worker Crash:* Redis dead-letter queue + idempotent retry (max 2 attempts) with checkpointed job state in PostgreSQL.
