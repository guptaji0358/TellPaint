# Performance, Cloud GPU Pricing & Cost Modeling

**Date Checked:** 2026-11-30 (Audited)  
**Status:** `VERIFIED` (Pricing & published latencies); `PARTIALLY VERIFIED` (L40S/TCO projections)

## 1. Verified Benchmarks (1024×1024, Batch=1, BF16 unless noted)

| Model | Steps | RTX 4090 (24GB) | A100 (40/80GB) | H100 (80GB) |
| :--- | :--- | :--- | :--- | :--- |
| **`FLUX.2 [klein] 4B`** | 4 | ~1.30s (`diffusers`) | ~0.8–1.0s (est.) | ~0.57s |
| **`HiDream-I1-Fast`** | 16 | ~3–6s (INT4) | ~1.5–3s (FP16) | <1–2s (FP16) |
| **`HiDream-I1-Full`** | 50 | ~12–20s (INT4) | ~5–9s (FP16) | ~3–5s (FP16) |

## 2. Cloud GPU Hourly Rates (On-Demand, USD/hr)

| GPU | VRAM | RunPod (Comm/Secure) | Lambda Labs | Modal (Serverless) | AWS EC2 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **RTX 4090** | 24 GB | \$0.34 – \$0.89 | Limited | Varies | N/A |
| **L40S** | 48 GB | ~\$1.09 | Varies | ~\$0.80 | ~\$1.86 – \$2.24 |
| **A100 (80GB)** | 80 GB | \$1.19 – \$2.09 | ~\$1.48 | Varies | ~\$2.74 – \$4.00+ |
| **H100 (PCIe/SXM)** | 80 GB | \$1.99 – \$4.39 | \$2.86 – \$4.59 | ~\$3.95 | \$5.19 – \$6.88 |

## 3. TCO Per Image (Including Utilization, VLM & Overhead)

$$\text{Cost}_{\text{img}} = \frac{\text{GPU\_Rate}}{3600} \times \frac{T_{\text{infer}} + T_{\text{post}}}{U_{\text{util}}} + \text{VLM\_Cost} + \text{Egress}$$

- **Fast Tier (`FLUX.2 [klein] 4B` on Modal L40S @ \$0.80/hr, ~0.8s + 0.4s VAE/C2PA = 1.2s):**
  - At **70% util**: `($0.80/3600) * (1.2/0.70)` ≈ **\$0.0004** + ~\$0.0005 VLM/storage ≈ **\$0.0009 / img**.
  - At **10% util (dedicated idle GPU)**: **\$0.0027 / img** (serverless per-second billing avoids idle burn).
- **High-Detail Tier (`HiDream-I1-Full` 50 steps on H100 @ \$3.95/hr, ~4s + 1s post = 5s):**
  - At **70% util**: `($3.95/3600) * (5/0.70)` ≈ **\$0.0078** + ~\$0.001 VLM ≈ **\$0.0088 / img** (vs. OpenAI `gpt-image-2.6-sunburst` high/max at \$0.053–\$0.21).
- **Low-Traffic Breakeven:** Below ~500 images/day on dedicated GPUs without scale-to-zero, OpenAI `gpt-image-2.6-flare` low (\$0.005) can beat idle dedicated GPUs. Use **serverless per-second GPUs** (Modal/RunPod) at low volume.
