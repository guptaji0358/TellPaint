# ChatGPT Observable Image Capabilities

**Date Checked:** 2026-11-30  
**Status:** `VERIFIED` (via OpenAI System Cards, API docs, and public releases)

## 1. Generation & Synthesis Capabilities

| Capability | Observable Behavior | AstroForge Equivalent Path |
| :--- | :--- | :--- |
| **Text-to-Image (T2I)** | High photorealism, illustration, complex multi-object scenes | Flow-Matching DiT (FLUX.2, SD 3.5, HiDream-I1) |
| **Typography & Text Rendering** | Accurate multi-line text, posters, UI mockups, book covers | Large VLM/T5 text encoders + DiT (FLUX.2, Qwen-Image) |
| **Aspect Ratios** | Native `1:1`, `3:2`, `2:3`, `4:3`, `3:4`, `16:9`, `9:16`, `21:9`, `auto` | Multi-aspect bucketing / RoPE positional encoding |
| **Output Formats** | PNG, JPEG, WebP, transparent backgrounds, SVG vectors, animated GIF (`2.6`) | Raster VAE + alpha matting + vectorization / frame gen |
| **Quality Tiers** | `low`, `medium`, `high`, `extra high`, `max` trading latency/cost vs detail | Adaptive step count / resolution / model routing |

## 2. Editing & Conversational Capabilities

| Capability | Observable Behavior | AstroForge Equivalent Path |
| :--- | :--- | :--- |
| **Image-to-Image (I2I)** | Style transfer, restyling uploaded photos, sketch-to-image (`2.5+`) | SDEdit / Flow-inversion + ControlNet / Canny / Scribble |
| **Conversational Multi-Turn Editing** | Iterative refinements ("make lighting warmer", "change jacket") preserving identity | VLM edit planner + instruction-editing DiT (FLUX.2 / HiDream-E1) |
| **Multi-Reference Conditioning** | Combining subjects, products, and styles from multiple uploaded images | Multi-ref DiT attention (FLUX.2 supports 6–10 refs; OmniGen2) |
| **Mask-Based Inpainting** | Targeted region edits via user-drawn masks or API mask PNGs | Latent inpainting / BrushNet / differential diffusion |
| **Object Removal / Replacement** | Removing unwanted elements or swapping objects with lighting harmony | SAM 2 segmentation + LaMa/Flux-Fill inpainting |
| **Background Removal / Transparency** | Generating isolated assets with alpha channels | BiRefNet / RMBG-2.0 alpha matting |

## 3. Observable Failure Modes & Limitations

- **Compute-Latency Trade-off:** High-detail `sunburst` / `max` quality generations remain noticeably slower than fast `flare` / `low` drafts (6s+ for Flare low vs tens of seconds for high-detail).
- **Strict Safety Refusals:** Upstream prompt and image filters frequently block borderline artistic, medical, or IP-adjacent requests.
- **Subtle Identity Drift:** Across many (>5) sequential conversational edits, fine facial or texture details can still drift slightly compared to pixel-locked masked inpainting.

See [chatgpt-api-contracts.md](./chatgpt-api-contracts.md) for API surface details.
