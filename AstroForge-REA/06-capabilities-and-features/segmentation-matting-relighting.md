# Deep Dive: Segmentation, Matting, Inpainting & Relighting

**Date Checked:** 2026-11-30  
**Status:** `VERIFIED`

## 1. Segmentation: SAM 2 / 2.1 vs. SAM 3
- **SAM 2 / 2.1 (Apache 2.0):** Promptable visual segmentation using image encoders + memory attention. Supports point clicks, bounding boxes, and masks. **Commercially unrestricted.**
- **SAM 3 / 3.1 (Meta SAM License):** Adds open-vocabulary text prompting (*"person in red jacket"*). Requires accepting Meta's custom license terms and gated Hugging Face weights.
- **AstroForge Recommendation:** Use **SAM 2.1** (Apache 2.0) paired with a lightweight open-vocab detector (e.g., GroundingDINO / Florence-2 MIT) for text-to-mask without Meta's custom license constraints.

## 2. Alpha Matting: BiRefNet vs. RMBG-2.0
- **BiRefNet (MIT License):** Bilateral Reference Network combining inward/outward localization and restoration streams. Excels at hair, fur, lace, and transparent edges at $1024 \times 1024+$. **Commercially free.**
- **RMBG-2.0 (Bria AI, CC BY-NC 4.0):** High-accuracy commercial-cleared training set, **but self-hosting for commercial use is prohibited** without a paid Bria AI agreement. **REJECTED for self-hosted commercial core.**

## 3. Inpainting & Restoration
- **LaMa (MIT License):** Fast Fourier Convolutions (FFC) give image-wide receptive fields in a single forward pass (~50ms on GPU). Ideal for **object removal, watermark/text erasing**, and clean structural fill without hallucinating unwanted objects.
- **BrushNet (MIT/Apache 2.0):** Plug-and-play dual-branch inpainting adapter that preserves unmasked pixels cleanly while enabling prompt-guided object insertion/replacement.
- **SUPIR (Non-Commercial License):** High-end generative upscaler, **rejected for commercial self-hosting** due to non-commercial license. Use **Real-ESRGAN (BSD)** + optional tiled DiT refinement instead.

## 4. Relighting & Harmonization: IC-Light v1 vs. v2
- **IC-Light v1 (Apache 2.0 code / OpenRAIL-M weights):** Enforces consistent light transport (linear additivity of light sources in HDR space) to relight foreground cutouts to match any new background. **Commercially usable.**
- **IC-Light v2 (FLUX-based):** Restricted to **non-commercial** weights; **rejected** for self-hosted commercial deployment.
