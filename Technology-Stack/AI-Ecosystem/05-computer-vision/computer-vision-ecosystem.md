# Computer Vision (AI & Classical)

**Last Updated:** 2026-12-06  
**Adoption Status:** `ADOPTED` (Hybrid AI + Classical CV)

---

## 1. Core Computer Vision Tasks & Technologies

| Task | AI / Deep Learning Approaches | Classical / Algorithmic Approaches | AstroForge Status |
| :--- | :--- | :--- | :--- |
| **Image Classification** | `ConvNeXt`, `ViT`, `EVA-02`, `MobileNetV4` | SIFT/ORB + BoW + SVM | `EVALUATE` (ONNX/OpenVINO) |
| **Object Detection** | `RT-DETR` (Apache 2.0), `YOLO` (check GPL/AGPL!) | Haar Cascades, HOG + SVM | `EVALUATE` (`RT-DETR` preferred over GPL YOLO) |
| **Object Tracking** | `SAM 2.1` (video), `ByteTrack`, `BoT-SORT` | Optical Flow (Lucas-Kanade), Kalman Filter | `ADOPTED` (`SAM 2.1`) |
| **Semantic / Instance / Panoptic Segmentation** | `SAM 2.1` (Apache 2.0), `Mask2Former`, `SegFormer` | Watershed, GrabCut, Thresholding, Felzenszwalb | `ADOPTED` (`SAM 2.1`) |
| **Alpha Matting** | `BiRefNet` (MIT), `ViTMatte` | Closed-Form Matting, KNN Matting | `ADOPTED` (`BiRefNet`) |
| **Depth Estimation** | `Depth Anything V2` (Apache 2.0 for Small/Base/Large? Verify), `Marigold` | StereoBM, Structure from Motion (SfM) | `EVALUATE` |
| **Pose Estimation** | `RTMPose` (Apache 2.0), `ViTPose` | OpenPose-style / geometric fitting | `EVALUATE` |
| **OCR** | `PaddleOCR` (Apache 2.0), `Surya` (GPLv3 - careful), `Qwen2.5-VL` | `Tesseract` (Apache 2.0) | `EVALUATE` (`PaddleOCR` / VLM) |
| **Image Registration** | `LoFTR`, `LightGlue` (Apache 2.0) | SIFT/ORB/AKAZE + RANSAC (`OpenCV`) | `ADOPTED` (`OpenCV` + `LightGlue` eval) |
| **Visual Similarity** | `DINOv2` (Apache 2.0), `SigLIP 2` (Apache 2.0) | Perceptual Hashing (pHash/dHash), SSIM | `EVALUATE` |

> [!WARNING]
> **Licensing Trap in CV:** Popular YOLO implementations (Ultralytics YOLOv8/v11) are **AGPL-3.0** unless a commercial license is purchased. Prefer `RT-DETR` (Apache 2.0) or `YOLOX` (Apache 2.0) for commercial self-hosting.
