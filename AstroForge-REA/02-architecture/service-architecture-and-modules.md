# Backend Service Architecture & Module Boundaries

**Date Checked:** 2026-11-30  
**Status:** `VERIFIED` (Proposed AstroForge architecture)

## 1. Core Services & Responsibilities

| Module | Responsibility | Recommended Tech | Scaling Model |
| :--- | :--- | :--- | :--- |
| **API Gateway** | Auth, rate limiting, request validation, pre-signed URLs | Rust (Axum) or TypeScript (Fastify) | Stateless horizontal |
| **Orchestrator / VLM Planner** | Intent parsing, prompt rewriting, multi-turn state, model routing | Python / TS + VLM API/local | Stateless horizontal |
| **Job Queue & State Store** | Priority queues (interactive vs batch), job status, retries | Redis + PostgreSQL | Managed HA cluster |
| **GPU Inference Workers** | Model loading, VRAM/offload management, sampling, VAE decode | Python (PyTorch/Diffusers) + Triton | Autoscale GPU pool |
| **Pre/Post-Processing Worker** | Magic-byte check, resize, mask feather, `Real-ESRGAN`, C2PA | `libvips` + `OpenCV` + `c2pa-rs` | CPU/light-GPU pool |
| **Object Storage & CDN** | Ephemeral inputs, generated assets, model weights | S3 / Cloudflare R2 + CDN | Managed object store |

## 2. Service Architecture Diagram

```mermaid
flowchart TB
    User[Client App] -->|HTTPS / WSS| GW[API Gateway]
    GW -->|Auth & Validate| Orch[Orchestrator & VLM Planner]
    Orch -->|Prompt Safety| Mod[Safety Filter]
    Mod -->|Enqueue Job| Redis[(Redis Priority Queue)]
    GW -->|Read/Write Metadata| PG[(PostgreSQL)]
    Redis --> Worker[GPU Inference Worker]
    Worker -->|Load Weights| Cache[(NVMe Model Cache)]
    Worker -->|Raw Image| Post[Post-Process & C2PA Signer]
    Post -->|Output Safety| OutMod[Output Classifier]
    OutMod -->|Store| S3[(S3 / R2 Storage)]
    S3 -->|Pre-signed URL| User
```

## 3. Model Lifecycle & Caching

- **LRU VRAM Cache:** Keep hot models (`FLUX.2 [klein] 4B`, `SAM 2.1`, `BiRefNet`) pinned in VRAM; swap heavy models (`HiDream-I1`, `OmniGen2`) via `safetensors` memory-mapped (`mmap`) loads from NVMe.
- **Affinity Routing:** Route jobs requesting the same base model or LoRA to workers with that model already warm in VRAM.
