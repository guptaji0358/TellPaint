# AstroForge Final Technical Gap Analysis

**Date:** 2026-11-30  
**Objective:** Close all remaining gaps between open-weight/hybrid technologies and ChatGPT (`gpt-image-2.6-flare`/`sunburst`)—and identify where AstroForge can **outperform** ChatGPT.

## 1. Remaining Technical Gaps vs. ChatGPT

| Gap Area | ChatGPT Advantage (`gpt-image-2.6`) | AstroForge Gap & Root Cause | Closure Strategy | Confidence |
| :--- | :--- | :--- | :--- | :--- |
| **1. Unified Conversational State** | Single omnimodal backbone retains implicit visual-text KV context | Separate VLM + DiT pipelines lose implicit pixel state across turns | **Edit DAG + VLM State Tracker** + `OmniGen2` / `HiDream-E1` + pixel-locked masks | `HIGH` |
| **2. Zero-Shot Reference Blending** | Seamless multi-object/style fusion in one prompt | `FLUX.2 [klein] 4B` is fast but smaller (4B) than proprietary flagship | Route complex multi-ref to `OmniGen2` (Apache 2.0); avoid InsightFace (`PuLID`) | `HIGH` |
| **3. Native SVG Vector Output** | `gpt-image-2.6` generates clean SVGs natively | Flow DiTs output raster latents only | Pair DiT raster gen with **`StarVector`** (semantic SVG) + **`VTracer`** (fast trace) | `MEDIUM` |
| **4. Animated GIF / Motion** | `gpt-image-2.6` outputs looping GIFs | Image DiTs are single-frame | Defer to v2 via **`Wan2.1`** (Apache 2.0) | `HIGH` |
| **5. Frontier Text Layout** | Dense multi-line poster typography | 4B DiT occasionally misaligns dense paragraphs | Route text-heavy layouts to **`HiDream-I1-Full`** (MIT) + VLM layout check | `HIGH` |

## 2. Where AstroForge Can Outperform ChatGPT

1. **Pixel-Locked Local Edits:** ChatGPT re-synthesizes the whole image on conversational edits, causing subtle drift. AstroForge uses **`SAM 2.1` + `BrushNet`/`LaMa`** to guarantee **0% pixel drift** outside the mask.
2. **Deterministic Alpha & Relighting:** **`BiRefNet`** (MIT) + **`IC-Light v1`** provide studio-grade hair/fur alpha mattes and physically consistent foreground relighting.
3. **4× Super-Resolution & Local Privacy:** **`Real-ESRGAN`** (BSD-3) + Strict Local Mode (`FLUX.2 [klein] 4B` on 8–13GB GPU) offer zero-upload privacy and 10×–40× lower cloud COGS.
4. **Transparent Model Routing:** Users can pick speed (`FLUX.2 [klein]`), fidelity (`HiDream-I1`), or unified editing (`OmniGen2`) explicitly.
