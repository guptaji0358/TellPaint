# TellPaint app (first vertical slice)

C++20 Engine CLI (`engine/`) validates operations and drives a Python worker (`worker/`) with pluggable backends. See `docs/BUILD.md`, `docs/DECISIONS.md`, `docs/RESEARCH_RETRIEVAL.md`.

## What works (tested)
Engine<->worker jobs with progress/error/cancel protocol; `image.edit` (FLUX.2 klein 4B image-conditioned edit; unvalidated, blocked by default, no mask support), `image.inpaint` (classical Telea, pixel-locked), `image.outpaint` (classical), `image.upscale` (Lanczos), `image.denoise` (NLM), `image.adjust` (exposure/contrast/saturation/warmth); path sandboxing; structured errors.
## What is NOT working / not claimed
- **No real text-to-image has run.** `procedural-test` produces gradient noise, ignores the prompt, opt-in only. `flux2-klein-4b` is written but never executed (no GPU, no weights).
- Classical ops are not generative edits: no semantic inpainting, no neural super-resolution.
- Not implemented: image-to-image, conversational/VLM planning, SAM/BiRefNet/LaMa, image understanding, relighting, job queue/SQLite, gRPC/SHM, Qt/QML GUI, cloud inference (see below for the remote-GPU foundation), safety filters, C2PA.

## Remote GPU (Task 05, mock/loopback-tested only)
Optional, opt-in remote execution via a provider abstraction (Kaggle free tier chosen; loopback for dev). Not tested on a real GPU. See `docs/REMOTE_GPU.md`.
