# ChatGPT Backend Architecture: Verified Facts vs. Hypotheses

**Date Checked:** 2026-11-30  
**Strict Rule:** Proprietary OpenAI internals are never invented; hypotheses are explicitly labeled.

## 1. Verified Backend Behaviors (`VERIFIED`)

1. **Omnimodal Backbone:** OpenAI documentation confirms GPT-4o / GPT-Image models process text, vision, and image outputs within a unified multimodal framework rather than a separate DALL·E U-Net.
2. **Upstream Prompt Rewriting & Guardrails:** In ChatGPT, a language model interprets conversational intent, expands/structures prompts, and applies policy checks before image synthesis.
3. **Token-Based Compute & Billing:** API billing (`$5/1M` text in, `$8/1M` image in, `$30/1M` image out for 2.5/2.6) confirms images are represented as discrete or continuous visual tokens internally.
4. **C2PA Provenance Embedding:** All generated/edited outputs embed cryptographically signed C2PA Content Credentials tracking model family and parent-child edit lineage.
5. **Dual-Model Routing (`2.6`):** OpenAI explicitly separates fast-iteration (`gpt-image-2.6-flare`) and high-detail (`gpt-image-2.6-sunburst`) variants.

## 2. Technical Hypotheses (`HYPOTHESIS`)

- **Autoregressive + Diffusion Decoder Hybrid:** While early GPT-4o image gen is described as autoregressive, rendering high-resolution `1024x1536` photorealistic pixels purely via discrete AR tokens at 6-second speeds (`flare`) strongly suggests either:
  - Coarse-to-fine **visual token AR + continuous diffusion/flow-matching detokenizer** (similar to Transfusion, Show-o, or Janus-Pro), OR
  - **Parallel / block-wise masked token prediction** (MaskGIT-style) paired with a high-compression VAE.
- **KV-Cache Reuse in Multi-Turn Edits:** Conversational edits likely reuse cached key-value states of prior turn text and reference image tokens to reduce latency and preserve subject identity.
- **Dynamic Classifier-Free Guidance / Step Scaling:** The `low` -> `max` quality tiers likely map to sampling step counts, token resolution grids, or speculative/distilled decoding paths.

## 3. Unknowns (`UNKNOWN`)

- Exact parameter counts of `gpt-image-1`, `2.5`, `2.6-flare`, and `2.6-sunburst`.
- Exact visual tokenizer architecture (VQ-VAE codebook size vs. continuous VAE patchification).
- Exact hardware cluster topology (H100/B200/custom) and batching scheduler used in OpenAI production.

```mermaid
flowchart LR
    U[User Prompt + Refs] --> LLM[LLM Intent & Safety Filter]
    LLM -->|Verified| Tok[Multimodal Tokenizer]
    Tok --> Core[Unified Backbone - HYPOTHESIS: AR + Flow Detokenizer]
    Core --> OutCheck[Output Safety Classifier]
    OutCheck --> C2PA[C2PA Manifest Signer]
    C2PA --> Delivery[CDN / API Response]
```
