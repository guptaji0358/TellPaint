# ChatGPT Image Research Refresh (2026-12-09)

**Date researched:** 2026-12-09
**Scope:** Official OpenAI product and API evidence for ChatGPT Images / GPT Image models, checked against the 2026-11-30 REA set.
**Status:** Research refresh partially complete. Official API model page and 2.5 announcement fetched; Help Center and 2.6 announcement not fetched in full. Research completion is NOT implementation completion.

## 1. Executive summary

- The official OpenAI API model page for `gpt-image-2` (snapshot `gpt-image-2-2026-04-21`) is marked **Deprecated**. The 2026-11-30 docs called `gpt-image-2.5` / `gpt-image-2.6-*` the active flagships; that is consistent with newer models existing, but the old docs' lifecycle table is not verified.
- Official OpenAI image-prompting guide names `gpt-image-2.6-flare` and `gpt-image-2.6-sunburst`, and documents: `quality` (incl. `xhigh`, `max`), `complexity` (`low|medium|high`, default `high`), `size` (multiples of 16, aspect 1:3 to 3:1), `background`, `output_format` (`png|jpeg|webp`; generations also `svg` and `gif`), and `markup` on edits.
- The OpenAI 2.5 announcement (2026-09-08) describes Flare as default (50% lower latency than GPT-Image-2) and Sunburst as premium, both in the API.
- Several specifics in the 2026-11-30 REA docs (e.g. "`gpt-image-1` shut down", "`gpt-image-1.5` scheduled deprecation", per-token prices, "< $0.02 per MP" target) were **not verified** in this refresh. They are downgraded to UNVERIFIED (see section 8).
- Official pricing was not read: the pages point to a pricing page that was not retrieved. Treat any dollar figure as unverified.
- Official docs do not describe private ChatGPT backend architecture. All architecture statements remain HYPOTHESIS.

## 2. Current product capabilities (ChatGPT Images)

| Capability | Evidence | Class | Confidence |
|---|---|---|---|
| Create images from chat or Images view; add text, details, transparent background | Help Center "Images in ChatGPT" (search snippet) | Verified fact (search-snippet level) | Medium |
| Edit uploaded or generated images by selecting a region or describing the change in chat | Help Center (search snippet) | Verified fact (snippet) | Medium |
| Sketch as reference (ChatGPT-side, mobile) | Help Center snippet; OpenAI 2.5 announcement ("Sketch is a new feature ... draw directly in ChatGPT") | Verified fact | Medium |
| Comments on images in ChatGPT | OpenAI 2.5 announcement (summary read) | Verified fact | Medium |
| Thinking mode for images on paid plans | Help Center snippet; gpt-image-2 search summary | Verified fact (snippet) | Medium |
| DALL·E GPT retirement 2026-08-30 | Help Center snippet (one cached version) | Unresolved (single cached version) | Low |

Not yet verified from primary pages: templates, history/variations UI, GIF editing in product, safety/provenance policy page, subject-consistency claims.

## 3. Observable user workflows

- Text-to-image in chat; iterative conversational editing.
- Selection-based edit: select a region, describe the change.
- Sketch + text instruction to produce a rendered image (ChatGPT product; API equivalent is the `markup` overlay, see section 4).
- Quality / speed choice is exposed at the model level (Flare vs Sunburst), not only as a UI toggle.

## 4. Official API capabilities and limitations

Source: OpenAI image-prompting guide (`developers.openai.com/api/docs/guides/image-prompting`), read verbatim for the first ~40k characters; remainder summarised by a subagent and marked summary-only.

| Item | Documented | Class |
|---|---|---|
| Model IDs | `gpt-image-2.6-flare`, `gpt-image-2.6-sunburst`; `gpt-image-2` (deprecated page status) | Verified fact |
| Endpoints | `v1/images/generations`, `v1/images/edits`; Batch supported; Chat Completions/Responses/Realtime **not** supported for `gpt-image-2` model page | Verified fact (model page) |
| `quality` | `auto`, `low`, `medium`, `high`, `xhigh`, `max` | Verified fact |
| `complexity` | `low`, `medium`, `high` (default `high`) | Verified fact |
| `size` | `auto` or e.g. `1024x1024`, `1536x1024`, `1024x1536`; custom multiples of 16, aspect 1:3 to 3:1 (e.g. `1536x864`) | Verified fact |
| `background` | `auto`, `opaque`, `transparent` | Verified fact |
| `output_format` | `png`, `jpeg`, `webp`; generations also `svg` and `gif`; `output_compression` only JPEG/WebP | Verified fact |
| SVG output | `output_format="svg"`, `n=1`; omit `stream`, `partial_images`, `output_compression` | Verified fact |
| Animated GIF | `output_format="gif"`, `frame_count`, `frame_duration_ms` (summary-only detail for limits) | Verified fact (names); limits unverified |
| Markup-guided edit | `markup` field on `POST /v1/images/edits`: transparent PNG overlay, same pixel size as first input; applies only to first image | Verified fact |
| Masks | Guide links "editing with a mask"; mask format not read verbatim | Unresolved |
| Multi-image input | Role assignment, numbered inputs (examples) | Verified fact (examples) |
| `input_fidelity` | Omit on edits for 2.6; GPT-Image-2 inputs always high fidelity (summary) | Verified fact (2.6); summary-only (2) |
| Streaming / partial images | Not in the read text | Unresolved |
| Limitations | "A drawn checkerboard is not transparency."; `reasoning.summary` not supported on 2.6; higher quality "doesn't guarantee a better result" | Verified fact |
| Pricing | Pages say "see pricing"; no numbers retrieved | Unresolved |

Conflict: the OpenAI 2.5 blog calls Flare the default and Sunburst "premium"; the guide calls Flare "the smaller model" and Sunburst "the base model", and the guide uses "2.6" where the blog says "2.5". Recorded as a conflicting claim (section 8); not resolved.

## 5. Technical architecture evidence

- No official OpenAI document describes the internal architecture of ChatGPT Images or the GPT Image models.
- Official docs only expose parameters and endpoints. Any statement about AR vs diffusion, KV-cache reuse across turns, or detokenizer design is **HYPOTHESIS** (see `chatgpt-backend-hypotheses.md`). Not independently verified.

## 6. Verified facts versus hypotheses

- VERIFIED (official page read): model IDs, parameter set, endpoint support, SVG/GIF/markup options, deprecation status of `gpt-image-2`.
- VERIFIED (official announcement): Images 2.5 date 2026-09-08; Flare/Sunburst roles as marketed.
- PARTIALLY VERIFIED (secondary aggregators only): 2.6 Sunburst release 2026-11-04; "50% faster" for 2.6; Flare at low quality ~6 s.
- HYPOTHESIS: all private-backend architecture claims.
- UNKNOWN: pricing figures, DALL·E retirement date, `gpt-image-1` shutdown date.

## 7. Source register

| # | Title | URL | Publisher | Date | Researched | Confidence | Class |
|---|---|---|---|---|---|---|---|
| S1 | GPT-Image-2 model page | https://developers.openai.com/api/docs/models/gpt-image-2 | OpenAI | no date on page | 2026-12-09 | High | Verified |
| S2 | Introducing ChatGPT Images 2.5 | https://openai.com/index/introducing-chatgpt-images-2-5/ | OpenAI | 2026-09-08 | 2026-12-09 | High | Verified |
| S3 | Image prompting guide | https://developers.openai.com/api/docs/guides/image-prompting | OpenAI | no date (read ~40k chars verbatim) | 2026-12-09 | High (verbatim part) / Medium (summary part) | Verified |
| S4 | Images in ChatGPT (Help Center) | https://help.openai.com/en/articles/11084440-images-chatgpt | OpenAI | multiple cached versions | 2026-12-09 | Medium (search snippet only) | Verified (snippet) |
| S5 | Introducing gpt-image-2 (community) | https://community.openai.com/t/introducing-gpt-image-2-available-today-in-the-api-and-codex/1379479 | OpenAI community | 2026-04-21 (per secondary reports) | 2026-12-09 | Medium | Partially verified |
| S6 | GPT Image 2.5 Flare & Sunburst on Vercel AI Gateway | https://vercel.com/changelog/gpt-image-2-5-flare-and-sunburst-now-available-on-ai-gateway | Vercel | not read | 2026-12-09 | Low (search snippet) | Secondary |
| S7 | Artlist GPT Image 2 family | https://help.artlist.io/hc/en-us/articles/39018863931165-GPT-Image-2-Family | Artlist | updated 2026-11-08 | 2026-12-09 | Low | Secondary |

Secondary aggregators (openrouter, productbuilder, zenmux, runware) were seen in search results and are NOT relied on for any claim above.

## 8. Conflicting and outdated claims

| Claim in 2026-11-30 REA | Status now | Action |
|---|---|---|
| `gpt-image-2.5`, `gpt-image-2.6-flare/sunburst` are "Active Flagship" | Model IDs confirmed for 2.6 (official guide). Lifecycle not confirmed | Keep; mark lifecycle UNVERIFIED |
| `gpt-image-1` "shut down" | No primary source read | UNVERIFIED |
| `gpt-image-1.5` "scheduled deprecation" | No primary source read | UNVERIFIED |
| `gpt-image-2` absent from lifecycle | Official page lists `gpt-image-2` as Deprecated | Conflict: correct in the new doc |
| Flare = fast, Sunburst = detail (REA) vs official roles | Consistent in role, but blog ("default/premium") vs guide ("smaller/base") disagree on which is default | UNRESOLVED |
| Per-token prices ($5/$8/$30 per 1M) | Not verified from OpenAI pricing page | UNVERIFIED |
| Output formats include `svg` and `gif` for generation | Confirmed (official guide) | Confirmed |
| "Native SVG vector output" as parity gap | Confirmed as an API option; quality unknown | Keep, add evidence |

## 9. Unresolved questions

1. Exact lifecycle/retirement dates for `gpt-image-1`, `gpt-image-1.5`, `gpt-image-2`.
2. Official pricing per image by quality/size (pricing page not read).
3. Mask format and mask semantics on the edits endpoint.
4. Streaming and partial-image behaviour.
5. Which of Flare/Sunburst is the default for the API (blog vs guide conflict).
6. ChatGPT product: Help Center current version (2.0 vs 2.5 vs 2.6 text conflicts across cached copies).
7. Safety/provenance policy page not read (C2PA, content restrictions).

## 10. Implications for TellPaint

- Official API surface gives a reference for TellPaint's operation schema: generation with quality/size/background/format; masked/markup edits; SVG and GIF as output types. TellPaint currently has none of SVG or GIF output.
- The `markup` overlay is a concrete, documentable UX primitive for TellPaint's sketch-guided edit; it can map to an overlay input in a future `image.*` operation.
- Any TellPaint cost target based on the unverified $/image numbers must be re-derived once pricing is read.
- Keep TellPaint's pixel-locked local-edit positioning (ADR-004): OpenAI's own docs state input images are re-synthesised by the model; no official source claims pixel-locked edits.

## 11. Recommended implementation priorities (research view, not implementation status)

1. Define TellPaint's `image.generate` / `image.edit` schema against the verified parameter set (quality, size, background, output_format).
2. Treat the markup-overlay edit as a candidate first UX workflow.
3. Read the OpenAI pricing and Help Center pages before any cost model is written.
4. Keep SVG/GIF out of the first slice unless a local vectoriser/motion path is chosen.

Research status: **research refresh partial**; implementation status: **not started for these features**.
