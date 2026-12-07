# AI Data Engineering

**Last Updated:** 2026-12-06  
**Adoption Status:** `EVALUATE`

---

## 1. Data Lifecycle & Tooling

- **Dataset Creation & Cleaning:** Deduplication (MinHash/LSH, perceptual hashing), PII scrubbing, and format standardization (Parquet, WebDataset).
- **Data Annotation & Active Learning:** `Label Studio` (Apache 2.0) for human-in-the-loop labeling; uncertainty sampling to prioritize high-value edge cases.
- **Data Augmentation:** `Albumentations` (MIT) for geometric/photometric CV augmentations; synthetic data generation for rare classes.
- **Dataset Versioning:** `DVC` (Apache 2.0) or Hugging Face `datasets` + Git-LFS/S3 for reproducible lineage.
- **Feature Engineering:** Domain-specific transformations for classical ML (`scikit-learn` pipelines) and telemetry.
