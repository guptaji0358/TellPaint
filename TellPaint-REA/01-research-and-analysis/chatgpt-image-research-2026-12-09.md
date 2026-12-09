# ChatGPT Image Research Refresh (2026-12-09)

**Date researched:** 2026-12-09
**Scope:** Official OpenAI product and API evidence for ChatGPT Images / GPT Image models, checked against the 2026-11-30 REA set.
**Status:** Research refresh partially complete after two verification passes (sections 12 and 13). Verified: pricing token rates, deprecations, mask requirements, streaming, GIF/SVG limits, provenance and moderation. Still unresolved: per-image cost table, Images 2.6 default model, Image API mask field name, Help Center absolute date. Research completion is NOT implementation completion.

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

## 12. Verification addendum (2026-12-09, same day, official sources)

Earlier sections are kept unchanged above. This addendum records corrections and newly checked facts. Access date for every item: 2026-12-09.

| # | Question (from sections 8–9) | Result | Class | Source (access 2026-12-09) |
|---|---|---|---|---|
| A1 | `gpt-image-1` shutdown | Listed under "Past deprecations", shutdown **Oct 23, 2026**, notice Apr 22, 2026, replacement `gpt-image-2.5-sunburst` or `gpt-image-2.5-flare`. Not on models catalog. | Verified (official deprecations page) | https://developers.openai.com/api/docs/deprecations |
| A2 | `gpt-image-1.5` scheduled deprecation | Listed under "Past deprecations" with shutdown **Dec 1, 2026** (after today's date, so the heading looks inconsistent), notice Jun 2, 2026, replacement `gpt-image-2.6-sunburst` / `gpt-image-2.6-flare`. | Verified date; **status conflict on the page** (flagged) | same |
| A3 | `gpt-image-2` lifecycle | Status **Deprecated**; shutdown **Feb 10, 2027**; notice Nov 10, 2026; replacement 2.6 models. | Verified | same; https://developers.openai.com/api/docs/models/gpt-image-2 |
| A4 | DALL·E retirement | `dall-e-3` and `dall-e-2` shutdown **May 12, 2026** (past). Help Center: "The official DALL·E GPT has been retired", no date. | Verified (API); Verified, undated (ChatGPT GPT) | deprecations page; https://help.openai.com/en/articles/11084440-images-chatgpt |
| A5 | Per-token prices ($5/$8/$30) | Confirmed on pricing page, per 1M tokens: text input $5.00; image input $8.00; image output $30.00; image cached input $2.00 (Responses API only). Batch: image in $4, out $15. Same for gpt-image-2.5/2.6 Flare and Sunburst and gpt-image-2. | Verified | https://developers.openai.com/api/docs/pricing |
| A6 | Per-image prices by quality/size | Not on the pricing page; it points to a calculator in the image-generation guide. Not fetched. | **Unresolved** | pricing page |
| A7 | Flare vs Sunburst default (section 8) | Official 2.5 announcement (dated Sep 8, 2026): Flare is "the default choice for most applications", "50% lower latency" than GPT-Image-2; Sunburst "premium". Both in API. The image-prompting guide names the 2.6 models "smaller" (Flare) and "base" (Sunburst) and states no default. The 2.5 blog and the 2.6 guide name different generations. | Default for **2.5**: verified (blog). Default for **2.6**: **unresolved** | https://openai.com/index/introducing-chatgpt-images-2-5/ ; image-prompting guide |
| A8 | Latency baseline | Blog intro says "up to 50% … compared with Images 2.0"; Flare section says "compared with GPT-Image-2". Baseline naming is inconsistent on the page. | Verified (wording), baseline ambiguous | blog |
| A9 | Mask format on `/v1/images/edits` (section 9 Q3) | Guide does not document the mask format on the read page; it refers to "editing with a mask" in the image-generation guide (not yet read). | **Unresolved** | image-prompting guide |
| A10 | `markup` overlay | Verified verbatim: "upload a transparent PNG overlay with the same pixel dimensions as the first input image"; omit `mask` when sending `markup`. | Verified | image-prompting guide |
| A11 | Streaming / partial images (section 9 Q4) | The read text only says to omit `stream`/`partial_images` in the SVG request. No streaming section read. | **Unresolved** | image-prompting guide (partial read, ~40k of 143k characters verbatim) |
| A12 | Model names | Guide verbatim: `gpt-image-2.6-flare`, `gpt-image-2.6-sunburst`. Models catalog lists 2.5 and 2.6 Flare/Sunburst under "Image". Guide's 2.5 names come from a summary only. | Verified (2.6 names); 2.5 names partially verified | models page; guide |
| A13 | ChatGPT Help Center version (section 9 Q6) | The cached page now names only "ChatGPT Images 2.6" ("generates images faster … keeping details consistent"). Page says "Updated: 8 days ago" (relative; no absolute date). Transparent background, mobile-only sketch, and web-editor comments are present. | Verified (one cached copy, 2026-12-09); date **unknown** | Help Center page |
| A14 | Safety/provenance policy (section 9 Q7) | Not read in this pass. | **Unresolved** | — |

### Corrections to earlier sections

- Section 8, "`gpt-image-1` shut down" and "`gpt-image-1.5` scheduled deprecation": these were UNVERIFIED. They are now **verified** by A1 and A2. Shutdown of `gpt-image-1` (Oct 23, 2026) has passed. Shutdown of `gpt-image-1.5` (Dec 1, 2026) is still ahead.
- Section 8, "Per-token prices ($5/$8/$30)": now **verified** (A5). The pricing page does not cover per-image cost, so any `$/image` target stays UNVERIFIED (A6).
- Section 6 and 9 Q1: lifecycle dates are now known for `gpt-image-1`, `gpt-image-1.5`, `gpt-image-2`, and DALL·E. Remaining gap: `gpt-image-2.5` and `gpt-image-2.6` dates (not listed on the deprecations page).
- Section 9 Q5 (default Flare vs Sunburst): split into 2.5 (resolved by blog) and 2.6 (still open).
- Section 4, "`gpt-image-2` (deprecated page status)": confirmed Deprecated, with a shutdown date (A3).

### Still unresolved after this pass

1. Default model for 2.6 (A7); mask format (A9); streaming/partial images (A11); per-image pricing (A6); ChatGPT Help Center absolute date (A13); safety/provenance page (A14); `image-generation` guide not read (needed for mask and cost calculator).
2. Source conflicts kept visible, not resolved: the deprecations page lists `gpt-image-1.5` as "Past deprecations" with a future shutdown date (Dec 1, 2026); the 2.5 blog and the 2.6 guide describe the Flare/Sunburst roles with different wording.
3. Verification reads were partial: the image-prompting guide was read ~40k of 143k characters verbatim, with the rest summarised by a subagent. Claims that depend on the summary are marked as such above.

No GPU, model download, or inference was run for this verification.

## 13. Verification addendum 2 (2026-12-09, official pages read in browser)

Earlier sections are unchanged. Access date for every item: 2026-12-09. Method: the official pages were opened in the in-app browser and their text was read in full (main content). Search snippets were not used as evidence in this pass.

| # | Question | Result | Class | Source |
|---|---|---|---|---|
| B1 | Per-image pricing by quality and size (section 9 Q2) | Pricing page lists image token rates for `gpt-image-2.6-sunburst` and `gpt-image-2.6-flare`: image input $8.00, image output $30.00, cached image input $2.00; text input $5.00, cached text $1.25 per 1M tokens. Cost = output tokens × $30 / 1M. The guide's example gives 824 output tokens = $0.02472 for one image, with size and quality not stated in the text. The per-quality and per-size table is in an interactive calculator that was not read. | Token rates **verified**; per-image table **UNRESOLVED** | https://developers.openai.com/api/docs/pricing ; https://developers.openai.com/api/docs/guides/image-generation |
| B2 | Default model for Images 2.6 (section 9 Q5) | The image-prompting guide describes Flare as "the smaller model" and Sunburst as "the base model" and gives a starting-point table, but does not state a default. The 2.5 announcement (A7) still names Flare as default for 2.5 only. | **UNRESOLVED** for 2.6 | https://developers.openai.com/api/docs/guides/image-prompting |
| B3 | Mask requirements on edits (section 9 Q3) | Verified (Responses API example and "Mask requirements"): the image and mask must have the same format and size (under 50 MB); the mask must contain an alpha channel; the mask applies to the first input image only; masking is prompt-based and "may not follow its exact shape with complete precision". Responses API field: `input_image_mask` with `file_id`. Do not combine `markup` with `mask`. The Image API parameter name for a mask was not shown in the text read, so it is **not verified** for the Image API. | **Verified** (Responses API and requirements); Image API field name **unverified** | https://developers.openai.com/api/docs/guides/image-generation |
| B4 | Streaming and partial images (section 9 Q4) | Verified: the Responses API and Image API support streaming. `partial_images` accepts 0–3; 0 returns only the final image; a larger value may return fewer partials if the final image finishes first. Each partial costs 100 extra image output tokens. GIF output does not support streaming or partial images. SVG requests omit `stream`, `partial_images`, and `output_compression`. | **Verified** | same guide, "Streaming" and "Partial images cost" |
| B5 | Safety and provenance policies (section 9 Q7) | Verified. Provenance: C2PA Content Credentials (images, PDFs) and SynthID watermarks (images, audio). Verification: `POST /v1/content_provenance_checks`, results returned in the same response. A `not_detected` result is not proof of human origin. Limits: 50 MiB per file; PNG, JPEG, WebP, GIF for images. Moderation: `moderation` parameter, `auto` (default) or `low`; blocked requests return `error.code = "moderation_blocked"` with coarse `moderation_details`. Safety identifiers: send `safety_identifier` (hashed, ≤128 characters); `user` is deprecated. Product-level (ChatGPT) moderation policy was not read. | **Verified** (API provenance and moderation); ChatGPT policy **UNRESOLVED** | https://developers.openai.com/api/docs/guides/content-provenance ; https://developers.openai.com/api/docs/guides/image-generation ; https://developers.openai.com/api/docs/guides/image-generation (safety identifiers) |
| B6 | Exact Help Center update date (section 9 Q6) | The article shows "Updated: 8 days ago". The DOM exposes no `<time>` element or date metadata. No absolute date could be read. The article text confirms "ChatGPT Images 2.6", "Images with thinking" on Plus, Pro, and Business, and that the DALL·E GPT has been retired. | **UNRESOLVED** (relative date only) | https://help.openai.com/en/articles/11084440-images-in-chatgpt |
| B7 | Remaining portions of the image-prompting guide (section 9 Q7 item 7) | The full guide was read in this pass. It covers model choice, parameters, complexity, SVG and GIF, and many prompting examples. It does not document masks, streaming, or pricing; it links to the image-generation guide for those. | **Verified** (page read in full) | https://developers.openai.com/api/docs/guides/image-prompting |

### Corrections and newly verified parameters

- **GIF limits (earlier "limits unverified"):** `frame_count` 2–16 (default 9); `frame_duration_ms` 20–2000 per frame, rounded to 10 ms (default 200); `size` `auto` or a `WIDTHxHEIGHT` multiple of 16. Verified by the image-generation guide.
- **SVG:** requires `n=1`; edits need a raster input; `svg.model` is set only if the project has SVG model selection enabled. Verified.
- **Quality:** Sunburst and Flare in 2.5 and 2.6 support `xhigh` and `max`, default `auto`; earlier GPT Image models stop at `high`. Verified.
- **Custom sizes:** width and height multiples of 16; aspect 1:3 to 3:1; each edge at most 3840 px; total 655,360 to 8,294,400 px. Verified.
- **Complexity:** `low`, `medium`, `high`; default `high`; no separate fee. Verified.
- **Markup:** `POST /v1/images/edits`, applies to the first image only, at most 16,777,216 pixels per image, annotation file at most 50 MB. Verified.
- **Model IDs are not uniform across official pages.** The image-generation guide's examples use `gpt-image-2.5-sunburst` and `gpt-image-2.5-flare`, while its "GPT-Image-2.6" section and the pricing page use `gpt-image-2.6-*`. The image-prompting guide uses `gpt-image-2.6-*`. Both 2.5 and 2.6 appear to be available. Which ID to use in new code is **UNRESOLVED**; check the model catalog before choosing.
- **Pricing page scope:** the pricing page now lists only the 2.6 image models. A5 (section 12) is restated here for 2.6. The rates for `gpt-image-2` and 2.5 come from the image-generation guide ("same token rates" for 2.5) and are not re-read on the pricing page in this pass.
- **Cached image input** rates apply only to the Responses API image generation tool. They do not apply to direct Images API requests, including `/v1/images/edits`. Verified.

### Still unresolved after addendum 2

1. Per-quality and per-size image output token table (calculator; B1).
2. Default model for Images 2.6 (B2).
3. Image API mask field name (B3).
4. Exact Help Center update date (B6).
5. ChatGPT product-level safety policy (B5).
6. Which model ID to use in new code (2.5 versus 2.6 in the official examples; see the bullet above).

No GPU, model download, dataset upload, or image generation was run for this addendum.
