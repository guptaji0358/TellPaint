# ChatGPT Image Experience: Cloud Research Pass (2026-12-09)

**Status:** PARTIALLY VERIFIED. Public product and API facts were checked against live OpenAI pages. Internal architecture remains HYPOTHESIS or UNKNOWN.
**Scope:** Image generation and editing only. Not a clone of the ChatGPT application.
**Builds on:** [chatgpt-image-evolution.md](./chatgpt-image-evolution.md), [chatgpt-observable-capabilities.md](./chatgpt-observable-capabilities.md), [chatgpt-api-contracts.md](./chatgpt-api-contracts.md), [UNKNOWN_AND_UNVERIFIED.md](./UNKNOWN_AND_UNVERIFIED.md).

## 1. Sources and verification

| # | Source | Date | Read | Evidence |
|---|---|---|---|---|
| S1 | https://openai.com/index/introducing-chatgpt-images-2-5/ | 2026-09-08 (page) | Full | VERIFIED (primary, vendor) |
| S2 | https://developers.openai.com/api/docs/guides/image-generation | Undated (live) | First ~40k of 144k chars; tail summarised | VERIFIED for quoted lines; tail PARTIAL |
| S3 | https://deploymentsafety.openai.com/chatgpt-images-2-5/chatgpt-images-2-5.pdf | Metadata conflicts (see §6) | Not decodable by fetch tool | UNVERIFIED. No safety numbers obtained |
| S4 | https://deploymentsafety.openai.com/chatgpt-images-2-0 (search snippet) | 2026-04-21 (per snippet) | Snippet only | PARTIAL. Describes layered safety: prompt screening, safety reasoning model on inputs, output checks |
| S5 | https://openai.com/index/gpt-4o-image-generation-system-card-addendum/ | 2025-03-25 | Snippet only | PARTIAL |
| S6 | https://openai.com/index/new-chatgpt-images-is-here/ and TechCrunch 2025-12-16 coverage | 2025-12 | Snippet only | PARTIAL |

Citations in this file are to primary OpenAI pages wherever possible. Secondary coverage (TechRepublic) was used only as a cross-check.

## 2. Verified timeline (product and API)

- DALL·E 2 (2022), DALL·E 3 (2023): diffusion-based. Legacy.
- GPT-4o native image generation (2025-03): system card addendum S5.
- GPT Image 1.5 (2025-12-16) per S6.
- ChatGPT Images 2.0 (2026-04-21) per S4.
- ChatGPT Images 2.5 (2026-09-08) per S1: up to 50% lower generation latency vs 2.0, Sketch, templates, image comments, prompt sharing, multi-turn edits "without degrading image quality over time".
- The API page (S2) lists GPT-Image-2.6 Sunburst and Flare as a section heading, and the code samples use `gpt-image-2.5-sunburst` / `gpt-image-2.5-flare`. The page never gives an explicit API identifier for 2.6 Sunburst.

**Conflict to resolve before any integration:** model identifiers are inconsistent across pages (2.5 vs 2.6 vs `gpt-image-2`). Treat every identifier as UNVERIFIED until checked against the live models list.

## 3. Observable capabilities (verified against S1, S2)

- **Generation:** single-prompt generation through the Image API (`generations`); conversational generation through the Responses API, where image generation is a built-in tool.
- **Editing:** `edits` endpoint, with the Responses API supporting multi-turn editing via `previous_response_id` or image-call item IDs. The `action` parameter (`auto` / `generate` / `edit`) selects the mode. Forcing `edit` with no image in context returns an error.
- **Markup/sketch:** the first input image can carry a markup layer. Additional images act as references. Markup and mask cannot be combined.
- **Masks:** prompt-based masking. The mask must carry an alpha channel and match the image's format and size. The page states masking is "entirely prompt-based", which suggests the mask is a region hint, not a pixel-exact inpainting guarantee (inference).
- **Sizes:** recommended 1024×1024, 1536×1024, 1024×1536. Custom sizes allowed for 2.5/2.6 models, with width and height as multiples of 16, aspect ratio between 1:3 and 3:1, and total pixels 655,360 to 8,294,400. Above 2560×1440 is marked experimental.
- **Quality:** Sunburst/Flare support `low`, `medium`, `high`, `xhigh`, `max`, `auto`. `gpt-image-2` supports `low`, `medium`, `high`, `auto`.
- **Complexity:** field with `low`/`medium`/`high`, default `high` if omitted.
- **Streaming:** `partial_images` 0–3. Each partial image costs 100 extra output tokens.
- **Output:** default PNG; JPEG and WebP available. `output_compression` applies to JPEG/WebP. Transparent backgrounds require PNG or WebP. SVG and animated GIF are mentioned with restrictions.
- **Moderation:** `auto` (default) or `low`.
- **Limits:** API Organization Verification required. Complex prompts may take up to 2 minutes. The page states the model "can still struggle with precise text placement and clarity".
- **Model roles (verbatim):** Sunburst for "workflows where editing precision matters most"; Flare for "fast, high-quality everyday image generation".

## 4. Publicly documented architecture

- **Verified:** The Responses API separates a mainline reasoning or chat model (for example `gpt-6.2-astra` in samples) from the image tool's model. This is an API-level orchestration pattern: the mainline model plans and routes, and the image model renders.
- **Verified:** Safety layers are described as prompt screening, input monitoring, and output checks (S1, S4), plus C2PA metadata and invisible watermarking (S1).
- **Not verified:** Whether the mainline model rewrites prompts, decomposes requests, or chooses between generate and edit internally. The `action` parameter implies a router exists, but its internals are not documented.

## 5. Technical reconstruction (HYPOTHESIS, not verified)

1. A mainline LLM interprets the request, tracks conversation state, and resolves references to earlier images (H, high confidence on the role, low on the mechanism).
2. A native multimodal image model conditions on text, reference images, and optional markup/mask, then decodes an image (H, medium confidence; "native multimodal" is the label used in the REA evolution doc and in public coverage, not a confirmed architecture).
3. Edits are performed by re-conditioning on the previous image in context rather than by a separate inpainting pipeline (H, low confidence). Consistent with the "without degrading image quality" claim, but unconfirmed.
4. Output passes safety classification and provenance tagging (C2PA + watermark) before delivery (verified as a product claim; exact placement in the pipeline is H).

What OpenAI does not publish: parameter counts, training data, latent representation, tokenization of image output, and the fraction of work done by a separate VLM versus the generator.

## 6. Conflicts and unresolved items

- **System card date conflict:** the PDF at S3 has metadata titled "ChatGPT Images 2.0 System Card" with a creation date of 2025-12-17, while the 2.5 announcement is dated 2026-09-08. Either the metadata is stale or the document is a different artifact. Do not cite safety numbers from it until verified by a text-readable copy. The search snippet's per-category numbers (~1.09% / 1.41% / 1.64%) are UNVERIFIED.
- **Model identifiers:** 2.5 vs 2.6 in samples. Action: check the live models endpoint before use.
- **Existing REA doc** (`chatgpt-image-evolution.md`) lists `gpt-image-2.6-flare` and `sunburst` as "Nov 2026" and 2.5 as "Sep 2026". Dates for 2.6 are not confirmed by this pass. That doc should be marked PARTIALLY VERIFIED.
- Internal architecture, training data, and infrastructure (serving, batching, GPU) are UNKNOWN. This pass did not and cannot verify them, and no proprietary detail is claimed.

## 7. REA reuse map

| ChatGPT capability (public) | Existing REA coverage | Gap |
|---|---|---|
| Single-prompt generation, sizes, quality tiers | `06-capabilities-and-features/generation-capabilities-matrix.md` | Map quality tiers onto TellPaint's step/quality budget |
| Mask / region edits | `06-capabilities-and-features/editing-operations-and-models.md`; SAM 2.1, BiRefNet, LaMa, BrushNet candidates in REA | Prompt-based masking has no REA entry; needs a decision on whether region hints are sufficient |
| Multi-turn editing without drift | `05-model-orchestration/MODEL_ORCHESTRATION_STRATEGY.md` | No explicit "re-condition on previous output" evaluation in REA |
| Sketch / markup as visual guide | Not covered | New component: markup-to-control-signal (candidate: ControlNet-style conditioning, to be researched) |
| Reference images, multi-image | `04-models-and-ai/text-and-vision-encoders.md`, IP-Adapter in training notes | Multi-reference limit and identity preservation evaluation missing |
| Provenance (C2PA, watermark) | `08-security-and-compliance/commercial-licensing-matrix.md`, `safety-security-and-privacy.md` | Watermark tooling not evaluated |
| Output formats (PNG/JPEG/WebP, transparency) | Partly covered in `end-to-end-generation-and-editing-flow.md` | Transparent-background path needs a check |
| Comments on images / region feedback | Not covered | UI and data model gap |

## 8. TellPaint mapping and gaps

Based on the existing `tellpaint-app` layout (`engine`, `worker`, `docs/FLUX2_READINESS.md`), the main gaps versus the observable ChatGPT experience are:

1. No sketch or markup input path (gap: high user-visible impact).
2. No conversation state that re-conditions on the previous output for multi-turn edits (gap: core).
3. No per-image comment or region-feedback model (gap: medium).
4. No quality-tier mapping that mirrors `low`–`max` (gap: low, configuration only).
5. Provenance tagging (C2PA) not implemented (gap: compliance-relevant).

I did not inspect the `tellpaint-app` code in depth in this pass. Treat the mapping above as a checklist to verify against code, not as a confirmed implementation status.

## 9. Prioritized roadmap (research only, no GPU)

1. Resolve model identifiers and the system-card conflict (live API models list; text-readable system card). Owner: research.
2. Verify TellPaint multi-turn edit state handling in `tellpaint-app/worker` and `engine` (read-only inspection).
3. Research markup-to-conditioning options and evaluation (SAM 2.1 and ControlNet family) against REA candidates.
4. Add multi-turn drift and identity-preservation metrics to `07-performance-and-optimization/evaluation-and-benchmarks.md`.
5. Design C2PA provenance tagging in the output stage; evaluate licensing against `commercial-licensing-matrix.md`.

No implementation is proposed in this pass. Per the mission's authorization rules, no GPU jobs, model downloads, commits, or pushes were performed.

## 10. Open questions

- Is the mainline model in the Responses API a prompt rewriter, or only a router?
- Does masking use a separate segmentation step, or is it fully prompt-conditioned?
- What is the actual identifier for 2.6 Sunburst?
- Is the 2.0 system card metadata date an artifact of re-publication?
