# Safety, Security, File Hardening & Privacy

**Date Checked:** 2026-11-30  
**Status:** `VERIFIED` (Industry security & AI safety standards)

## 1. Content Safety Pipeline (Defense in Depth)

1. **Upstream Prompt Moderation:** Lightweight text classifier + LLM policy check rejecting CSAM, self-harm, non-consensual sexual content, and explicit violence *before* GPU allocation.
2. **Input Image Moderation:** Hash matching (PhotoDNA / PDQ for known CSAM) + vision safety classifier on uploaded images.
3. **Output Image Verification:** Post-generation NSFW/safety classifier (`NudeNet` / `SigLIP-safety` / `Llama-Guard-3-Vision`) prior to storage/delivery.

## 2. Input File & API Security

- **Malicious File Defense:**
  - Verify **magic bytes** (PNG/JPEG/WebP), never trust file extensions.
  - Enforce **decompression bomb limits** (`MAX_IMAGE_PIXELS` e.g. $4096 \times 4096$ or 25MP) before full decode.
  - Strip unsafe/unneeded **EXIF/GPS metadata** on upload; re-encode through `libvips` in an isolated sandboxed worker to neutralize parser exploits.
- **API Hardening:**
  - JWT/OAuth2 auth + per-tier **token-bucket rate limiting** + max concurrent GPU jobs per tenant.
  - Pre-signed S3/R2 URLs with short TTLs (15 min) for direct upload/download without proxying binaries through the API gateway.

## 3. Privacy & Data Retention

- **Strict Local Mode:** Zero telemetry, zero image upload; all inference runs on user hardware.
- **Cloud Ephemeral Mode:** Auto-purge temporary input/output blobs after 24–72 hours unless explicitly saved to user workspace; never train on user-uploaded images without explicit opt-in.
- **C2PA Provenance:** Cryptographic signing via Hardware Security Module (HSM) / Cloud KMS keys.
