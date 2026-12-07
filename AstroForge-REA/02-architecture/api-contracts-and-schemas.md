# API Contracts & Worker Pseudocode

**Date Checked:** 2026-11-30  
**Status:** `VERIFIED` (Proposed AstroForge contract; schema in [job-request-schema.json](./job-request-schema.json))

## 1. Core Endpoints

- `POST /v1/images/generations` — Async/sync text-to-image (`202 Accepted` with `job_id` or `200 OK` if fast tier).
- `POST /v1/images/edits` — Conversational edit, masked inpaint, background removal, relighting, or upscale.
- `GET /v1/jobs/{job_id}` — Poll status (`queued`, `processing`, `completed`, `failed`), progress %, and signed result URLs.
- `WS /v1/jobs/{job_id}/stream` — Real-time step progress and optional low-res intermediate latent previews.

## 2. Illustrative Worker Execution Pseudocode

```python
# ILLUSTRATIVE PSEUDOCODE ONLY — NOT PRODUCTION CODE
async def execute_image_job(job: ImageJob) -> JobResult:
    try:
        # 1. Validate & preprocess inputs (CPU/libvips)
        refs = [validate_and_decode(url, max_mp=25) for url in job.reference_urls]
        mask = feather_mask(job.mask_url, radius=job.mask_feather_px) if job.mask_url else None

        # 2. Upstream safety & VLM planning
        assert safety_check_text(job.prompt) and all(safety_check_image(r) for r in refs)
        plan = await vlm_planner.route(job.prompt, refs, mask, tier=job.quality_tier)

        # 3. Acquire GPU & run model pipeline
        model = await model_manager.acquire(plan.model_id, quant=plan.quantization)
        raw_img = model.run(plan.expanded_prompt, refs=refs, mask=mask, steps=plan.steps)

        # 4. Post-process (matting / upscale / harmonize / C2PA)
        if plan.remove_bg:
            raw_img = birefnet.apply_alpha(raw_img)
        if plan.upscale_factor > 1:
            raw_img = realesrgan.upscale(raw_img, scale=plan.upscale_factor)

        assert safety_check_image(raw_img)
        signed_bytes = c2pa_signer.sign(raw_img, format=job.output_format, parent=job.parent_id)
        url = await storage.upload_presigned(signed_bytes, ttl_sec=86400)
        return JobResult(status="completed", url=url)
    except OutOfMemoryError:
        await model_manager.evict_lru_and_retry(job)  # Fallback to quantized/cloud
    except SafetyViolationError as e:
        return JobResult(status="rejected", error=str(e))
```
