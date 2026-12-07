# Unknowns, Proprietary Gaps & Technical Hypotheses

**Date Checked:** 2026-11-30

## 1. Confirmed Unknowns (`UNKNOWN`)
- Exact parameter counts, layer topologies, and training mix of OpenAI's `gpt-image-1`, `gpt-image-2.5`, `gpt-image-2.6-flare`, and `gpt-image-2.6-sunburst`.
- Exact visual tokenizer design in ChatGPT Images (discrete VQ codebook vs. continuous patch VAE).
- OpenAI's internal GPU cluster topology, speculative/distilled decoding tricks, and batching scheduler.
- Google's internal architecture details for Gemini Native ("Nano Banana 2 / Pro").

## 2. Technical Hypotheses (`HYPOTHESIS`)
- **Hybrid AR + Continuous Detokenizer:** ChatGPT's 6-second `flare` latency at 1024×1536 strongly suggests either a coarse-to-fine AR + continuous flow/diffusion detokenizer or parallel block-wise token prediction rather than naive pixel-by-pixel AR.
- **KV-Cache Multi-Turn Preservation:** Sequential conversational edits likely reuse KV-cache states of prior turn text and reference image tokens to preserve identity and cut latency.
- **Quality Tier Mapping:** `low` $\rightarrow$ `max` quality parameters likely scale denoising/refinement steps, latent grid resolution, and/or model routing.

## 3. Partially Verified Items (`PARTIALLY VERIFIED`)
- Exact throughput (images/min) of `FLUX.2 [klein] 4B` and `HiDream-I1` under TensorRT FP8 on L40S/H100 (requires empirical benchmarking in implementation phase; see [unresolved-questions.md](./unresolved-questions.md)).
