# ChatGPT Image API Surface & Contracts

**Date Checked:** 2026-11-30  
**Status:** `VERIFIED` (OpenAI API documentation & pricing disclosures)

## 1. Model Lifecycle (as of November 2026)

- **Deprecated / Retired:** `dall-e-2`, `dall-e-3`, `gpt-image-1` (shut down), `gpt-image-1.5` (scheduled deprecation).
- **Active Flagship:** `gpt-image-2.5`, `gpt-image-2.6-flare` (fast iteration, ~6s at low quality), `gpt-image-2.6-sunburst` (high detail, dense typography, complex multi-ref edits).

## 2. Observable API Parameters

| Parameter | Values / Behavior | Notes |
| :--- | :--- | :--- |
| `model` | `gpt-image-2.6-flare`, `gpt-image-2.6-sunburst`, `gpt-image-2.5` | Routed by speed vs. fidelity |
| `prompt` | Text instruction (max length model-dependent) | Supports natural language edit instructions |
| `image` | Single or array of reference images (PNG, JPEG, WebP, non-anim GIF) | Used for I2I, style transfer, multi-ref |
| `mask` | PNG with alpha channel (transparent = edit region) | Used for mask-based inpainting |
| `size` / aspect | `1024x1024`, `1024x1536`, `1536x1024`, plus `1:1` to `21:9`, `auto` | Aspect-ratio aware |
| `quality` | `low`, `medium`, `high`, `extra high`, `max` | Scales output token count & compute |
| `background` | `transparent`, `opaque`, `auto` | Native alpha-channel generation |
| `output_format` | `png`, `jpeg`, `webp`, `svg`, `gif` (`2.6`) | Vector & animated GIF added in 2.6 |

## 3. Token Pricing Structure (`gpt-image-2.5` & `2.6`)

| Token Type | Standard Rate (per 1M tokens) | Cached Rate (per 1M tokens) |
| :--- | :--- | :--- |
| Text Input | \$5.00 | \$1.25 |
| Image Input | \$8.00 | \$2.00 |
| Image Output | \$30.00 | N/A (50% off via Batch API) |

- **Effective Per-Image Range:** ~\$0.005–\$0.025 (`low`) up to ~\$0.053–\$0.21 (`high`/`max`).
- **Implication for AstroForge:** Any self-hosted or hybrid AstroForge pipeline must target **< \$0.02 per standard 1MP image** to undercut or match commercial API economics at scale.

See [cost-and-performance-analysis.md](../07-performance-and-optimization/cost-and-performance-analysis.md) for detailed cost modeling.
