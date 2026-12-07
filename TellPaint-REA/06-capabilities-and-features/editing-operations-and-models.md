# Image Editing Operations & Underlying Technologies

**Date Checked:** 2026-11-30  
**Status:** `VERIFIED`

Every editing capability from Section 3.2 mapped to its underlying algorithm, model, and commercial license status:

| Operation | Underlying Algorithm / Mechanism | Recommended Model / Library | License |
| :--- | :--- | :--- | :--- |
| **Background Removal** | High-res salient object detection + alpha prediction | `BiRefNet` (MIT) | Commercial OK |
| **Background Replacement** | Alpha cutout + foreground relighting + bg gen | `BiRefNet` + `IC-Light v1` + DiT | Commercial OK |
| **Inpainting** | Masked latent conditioning + differential noise | `BrushNet` / `SDXL Inpaint` / `LaMa` | Apache 2.0 (+ base OpenRAIL) |
| **Outpainting** | Canvas padding + boundary mask + contextual fill | `BrushNet` / `FLUX.1 Fill` (non-comm) | Apache 2.0 (+ base OpenRAIL) |
| **Object Removal** | Segmentation mask + Fourier/diffusion fill | `SAM 2.1` + `LaMa` (fast) or `BrushNet` | Apache 2.0 (Places2 note) |
| **Object Replacement** | Mask target + text-conditioned inpainting | `SAM 2` + `BrushNet` / `OmniGen2` | Apache 2.0 |
| **Object Insertion** | Spatial mask + reference conditioning + harmonization | `OmniGen2` / `IC-Light v1` + `IP-Adapter` | Apache 2.0 |
| **Mask & Brush Editing** | User binary/soft alpha mask $\rightarrow$ latent mask | Canvas UI $\rightarrow$ `OpenCV` Gaussian feathering | BSD/Apache 2.0 |
| **Semantic / Instance Seg.** | Promptable ViT mask decoder (points, boxes, text) | `SAM 2 / 2.1` (Apache 2.0), `SAM 3` (Meta) | Commercial OK |
| **Image Matting** | Trimap-free / bilateral reference alpha estimation | `BiRefNet` (MIT), `ViTMatte` | Commercial OK |
| **Image Restoration** | Blind degradation removal (blur, JPEG, noise) | `Real-ESRGAN` (BSD), `SwinIR` (Apache 2.0) | Commercial OK |
| **Super-Resolution / Upscaling** | Residual-in-Residual Dense Blocks (RRDB) + GAN | `Real-ESRGAN` (4x), tiled DiT refine | Commercial OK |
| **Denoising & Deblurring** | Wavelet/bilateral filtering or neural blind deblur | `OpenCV` NLM + `NAFNet` (MIT) | Commercial OK |
| **Color Correction & Enhance** | Histogram matching, LUTs, Reinhard color transfer | `OpenCV` / `Pillow` / `libvips` (deterministic) | Commercial OK |
| **Relighting & Harmonization** | Light-transport-consistent latent conditioning | `IC-Light v1` (Apache 2.0 + OpenRAIL-M) | Commercial OK |
| **Style Transfer** | Cross-attention style injection / AdaIN / DiT | `IP-Adapter` (Style) / `OmniGen2` | Apache 2.0 |
| **Multi-Image Composition** | Multi-ref token attention + color/light harmonization | `OmniGen2` / `BiRefNet` + `IC-Light v1` | Apache 2.0 |
| **Perspective Correction** | Homography matrix estimation + warpPerspective | `OpenCV` (`cv2.findHomography`) | Apache 2.0 |
| **Resizing, Cropping, Alpha** | Lanczos/Bicubic resampling, premultiplied alpha ops | `libvips` (LGPL) / `OpenCV` / `Pillow` | Commercial OK |

See [segmentation-matting-relighting.md](./segmentation-matting-relighting.md) for deep dives.
