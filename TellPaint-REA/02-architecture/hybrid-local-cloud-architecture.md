# Hybrid Local & Cloud Architecture

**Date Checked:** 2026-11-30  
**Status:** `VERIFIED` (Architectural design synthesis)

## 1. Workload Placement Strategy

| Operation | Local Processing | Cloud Processing | Rationale |
| :--- | :--- | :--- | :--- |
| **Image Decode, Resize, Crop, Mask Feathering** | **Preferred** | Fallback | Deterministic, <20ms on CPU (`libvips`/`OpenCV`), saves upload bandwidth |
| **Background Removal (`BiRefNet`), `SAM 2`, `LaMa`** | **Preferred** | Fallback | Lightweight (<3GB VRAM); instant interactive UX + privacy |
| **Fast Drafts (`FLUX.2 [klein] 4B`)** | **Yes (≥8GB GPU)** | Yes (≤8GB / mobile) | Sub-second to ~3s on local RTX 4070+; zero API cost |
| **High-Detail / Complex Multi-Ref (`HiDream-I1/E1`, `OmniGen2`)** | Optional (≥24GB) | **Preferred** | Requires 16–48GB VRAM; cloud L40S/H100 delivers predictable latency |
| **VLM Prompt Planning & Safety** | Optional (small) | **Preferred** | Frontier VLMs provide superior reasoning & policy compliance |
| **C2PA Signing & Asset Storage** | Local keystore | **Cloud KMS + S3** | Cloud KMS protects signing keys; local supports offline mode |

## 2. Offline Mode, Caching & Failure Recovery

- **Model Cache & Versioning:** Content-addressed local cache (`sha256` manifest) storing quantized `safetensors` / `GGUF` weights with resumable HTTP range downloads.
- **Privacy Mode:** Users on Tier A/B hardware can toggle **Strict Local Mode**, ensuring uploaded photos never leave their machine.
- **Cloud Failover:** If local VRAM OOMs or GPU is absent, the router transparently serializes the job (image uploaded via pre-signed URL) to the cloud queue.

```mermaid
flowchart TB
    Client[Client Request + Optional Image] --> Router{Capability & Hardware Router}
    Router -->|Offline / Privacy / Lightweight| LocalWorker[Local Inference Engine]
    Router -->|Heavy Model / No dGPU| CloudGW[Cloud API Gateway]
    LocalWorker --> LocalCache[(Local Weight Cache)]
    CloudGW --> Queue[(Redis / Job Queue)]
    Queue --> CloudGPU[Cloud GPU Pool: L40S / H100]
    CloudGPU --> ObjStore[(S3 / R2 Object Storage)]
    LocalWorker --> Result[Validated Output + C2PA]
    ObjStore --> Result
```
