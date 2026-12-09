# TellPaint Implementation-Backed Capability Matrix (2026-12-09)

Audit of actual code in `tellpaint-app/` (not README claims). Test result: `worker/` pytest = **275 passed** (2026-12-09). C++ engine **not built** (no `cmake`; `engine/build` absent), so `tests/test_e2e_engine.py` and `engine/tests/engine_tests.cpp` were **not executed**.

Status vocabulary: Implemented+verified / Implemented, not verified / Partial / Missing / Blocked / N/A.

| Capability (ChatGPT ref) | Status | Evidence (file / symbol) | Gap |
|---|---|---|---|
| Engine operation registry (`image.generate/inpaint/outpaint/upscale/denoise/adjust`) | Implemented, not verified (engine not built) | `engine/src/operations.hpp` `operations()`, `validate_request()` | C++ build/tests never run here |
| JSON-lines engine→Python worker transport | Implemented, not verified (e2e skipped) | `engine/src/main.cpp`, `engine/src/worker_process.hpp`; `tests/test_e2e_engine.py` (skipif no exe) | No binary |
| Worker job dispatch & backend selection | Implemented + verified (unit) | `worker/tellpaint_worker/jobs.py` `run_job`; `registry.py` `Registry.select` (kind/validated gating) | Unit-level only |
| T2I text-to-image (ChatGPT Images generation) | Blocked: only UNVALIDATED model path | `backends/flux2_klein.py` `Flux2KleinBackend` (`validated=False`); `validate_params` | Never run on real weights; needs ≥~13 GB CUDA GPU; weights not present |
| FLUX.2 klein 4B integration | Implemented, not verified | `flux2_klein.py` `_load`, `run`; `worker/tests/test_flux2_adapter.py` (mocked) | Adapter untested on hardware; guidance/steps defaults unverified; `image.generate` only |
| Pixel-locked masked inpaint (ADR-004) | Implemented + verified (unit/e2e-spec) | `backends/classical.py` `_composite_locked`, op `image.inpaint`; `tests/test_e2e_engine.py::test_inpaint_pixel_lock_via_engine` (not run here) | Classical ops only; no AI inpaint |
| Outpaint / upscale / denoise / adjust | Implemented, not verified | `backends/classical.py` `operations` tuple | Classical only, no AI |
| Multi-reference conditioning (ChatGPT multi-image input) | Missing | No `image` list in `flux2_klein.run`; `operations` is generate-only | Needs model + interface |
| Conversational multi-turn editing | Missing | No session/context state in `jobs.py` or engine | Needs edit-state design |
| Markup-guided edit (OpenAI `markup` overlay) | Missing | No overlay param in engine/worker | New param on an `image.*` op |
| SVG output | Missing | No SVG backend; `output` formats are raster | Needs vectoriser (e.g. VTracer) or SVG model |
| Animated GIF output | Missing | No frame generation | Deferred to later version |
| Transparent background output | Partial | RGBA not in `flux2_klein` output (RGB only, `convert("RGB")`) | Needs alpha path |
| Quality tiers (low…max) | Partial | Steps/guidance only (`steps` 1–50, `guidance` 0–20); no quality enum | Map to steps/size |
| Size/aspect | Implemented + verified (validation) | `validate_params`: 256–2048, multiple of 16 | No aspect-ratio presets |
| Safety / moderation | Missing | None in worker/engine | Needs policy decision |
| Remote GPU (Kaggle) | Blocked | `backends/remote_gpu.py` (`validated=False`), `remote/` package; `docs/REMOTE_GPU.md` | Never run on real Kaggle; no GPU authorised |
| Weights/supply chain | Implemented, not verified | `remote/weights`, `flux2_klein_4b.model.json`; no auto-download (ADR-005) | Snapshot must be provided manually |

## Critical gaps
1. No validated AI backend: `flux2-klein-4b` is gated off by default (`validated=False`); nothing AI runs end-to-end.
2. C++ engine never built or tested in this audit.
3. No edit-with-AI operation at all (only classical inpaint); no mask-based AI edit, no multi-ref, no conversation state.
4. No alpha output, no SVG/GIF output, no safety layer.
5. Engine operation registry and worker `registry.py` are duplicated (ADR-001 OPEN).

## Recommended first vertical slice (acceptance criteria)

**Slice: "Prompt → generate → pixel-locked local refinement" on the existing classical path plus a validated T2I backend.** Chosen because it reuses existing `image.generate` + `image.inpaint` + `_composite_locked` without new architecture.

User scenario: user enters a prompt, gets an image, marks a region, requests a change, receives an edit where pixels outside the mask are unchanged.

Acceptance criteria:
1. `image.generate` via engine returns N artifacts with declared size (existing e2e test, using `procedural` backend with `allow_test`).
2. Mask edit via `image.inpaint` keeps all pixels outside the mask byte-identical (existing `test_inpaint_pixel_lock_via_engine`, must run with built engine).
3. An AI T2I backend is used only after `validated=true` via `scripts/validate_flux2.py` on a real GPU run that is explicitly authorised; until then the slice ships with the procedural/classical path labelled test/unvalidated.
4. Engine rejects unknown ops and traversal paths before spawning worker (existing test).

Dependencies / blockers: C++ build toolchain (no cmake), real GPU run (not authorised in this phase), weights (none on dev machine), Kaggle authorisation.

## Tests executed (2026-12-09)
- `worker/`: `python -m pytest -q` → **275 passed, 0 failed** (71 s).
- `tests/test_e2e_engine.py`: **skipped** — engine binary absent (`engine/build`).
- `engine/tests/engine_tests.cpp`: **not run** — no cmake / build.
- No image generation, model download, or GPU job was run.
