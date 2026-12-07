# Model Hardware & VRAM Requirements

**Date Checked:** 2026-11-30  
**Status:** `VERIFIED` (Model cards, Diffusers docs, and benchmark reports; never invented)

## 1. Per-Model Hardware Matrix (1024×1024, Batch=1)

| Model | Params | FP16/BF16 VRAM | FP8 / INT8 VRAM | NF4/GGUF + Offload | Min System RAM | Disk Space |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`FLUX.2 [klein] 4B`** | 4B | ~8–13 GB | ~6–8 GB | ~5–6 GB | 16 GB | ~9 GB |
| **`FLUX.2 [klein] 9B`** | 9B | ~19–22 GB | ~12–14 GB | ~8–10 GB | 24 GB | ~19 GB |
| **`FLUX.2 [dev]`** *(Ref)* | 32B DiT + 24B VLM | ~70–90 GB | ~40–48 GB | ~18–20 GB (slow) | 64 GB | ~110 GB |
| **`HiDream-I1-Full`** | 17B MoE | ~34–48 GB | ~20–24 GB | ~14–16 GB | 32 GB | ~35 GB |
| **`OmniGen2`** | ~7B (Qwen-VL+Flow) | ~16–24 GB | ~10–14 GB | ~8–10 GB | 24 GB | ~16 GB |
| **`SD 3.5 Large`** | 8B MMDiT | ~18–24 GB | ~12–14 GB | ~8–10 GB | 24 GB | ~18 GB |
| **Editing Auxiliaries** (`SAM 2.1` + `BiRefNet` + `LaMa`) | <0.5B total | ~2–4 GB combined | ~1.5–2.5 GB | Runs on CPU/8GB GPU | 8 GB | ~2 GB |

## 2. Hardware Tiers for AstroForge Users

1. **Tier A — Consumer / Laptop (8–12 GB VRAM, 16–32 GB RAM):**
   - Runs `FLUX.2 [klein] 4B` (FP8/BF16), `SAM 2.1`, `BiRefNet`, `LaMa`, `Real-ESRGAN` locally.
   - Routes heavy 17B+ multi-ref/high-detail requests to **AstroForge Cloud**.
2. **Tier B — Enthusiast Workstation (24 GB VRAM e.g. RTX 4090/5090, or 32–64 GB Apple Silicon):**
   - Runs `OmniGen2`, `SD 3.5`, and quantized `HiDream-I1` locally.
3. **Tier C — Cloud / Datacenter (48 GB L40S, 80 GB A100/H100):**
   - Runs full BF16/FP8 `HiDream-I1/E1`, `OmniGen2`, `FLUX.2 [klein]`, and batch generation at high throughput.
