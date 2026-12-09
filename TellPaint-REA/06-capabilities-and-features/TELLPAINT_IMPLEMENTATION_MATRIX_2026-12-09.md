# TellPaint Implementation-Backed Capability Matrix (2026-12-09)

Audit of actual code in `tellpaint-app/` (not README claims), updated after the C++ engine build and the vertical-slice tests.

## Evidence summary (2026-12-09)

| Check | Result | Command / source |
|---|---|---|
| Worker pytest (`tellpaint-app/worker`) | **275 passed**, 0 skipped, 0 failed | `python -I -m pytest -q` |
| Worker test collection | 275 collected | `python -I -m pytest --collect-only -q` |
| Engine configure (CMake) | OK, CMake 3.30.5, Ninja, GNU 16.2.0 (MSYS2 UCRT64) | `cmake -S engine -B engine/build -G Ninja -DCMAKE_CXX_COMPILER=g++` |
| Engine build | OK, `engine/build/tellpaint-engine.exe` and `engine/build/engine_tests.exe` produced | `cmake --build engine/build` |
| Engine unit tests | OK, prints `engine tests passed` | `engine/build/engine_tests.exe` |
| Engine ops registry | 6 ops listed | `tellpaint-engine.exe ops` |
| Integration tests (`tellpaint-app/tests`) | **14 passed**, 0 skipped | `python -I -m pytest tests -q` |

Toolchain facts: no MSVC (`cl.exe`) on this machine; no system CMake on PATH. The Qt-bundled CMake (`C:/Qt/Tools/CMake_64`) and Ninja (`C:/Qt/Tools/Ninja`) were used. The engine does not link Qt (`engine/CMakeLists.txt` uses only `std`), so no Qt module is required for the engine build. Qt 6.12 is installed but not used by the engine.

Status vocabulary: Implemented+verified / Implemented, not verified / Partial / Missing / Blocked / N/A.

| Capability (ChatGPT ref) | Status | Evidence (file / symbol / test) | Remaining gap |
|---|---|---|---|
| Engine operation registry | Implemented + verified | `engine/src/operations.hpp` `operations()`; built; `ops` output; `engine_tests`; `tests/test_contract_consistency.py` | Worker mirror is still hand-written (ADR-001 partly open) |
| JSON-lines engine→worker transport | Implemented + verified | `engine/src/main.cpp`, `engine/src/worker_process.hpp`; `tests/test_e2e_engine.py` (6 passed) | Child process only; no gRPC/SHM |
| Request validation (unknown op, traversal, absolute path, tier) | Implemented + verified | `engine/src/operations.hpp` `validate_request`, `path_is_safe`; `tests/test_e2e_engine.py::test_engine_rejects_before_spawning_worker`; `tests/test_vertical_slice_e2e.py::test_inpaint_rejects_path_traversal_in_engine` | — |
| Worker dispatch & backend selection | Implemented + verified | `worker/tellpaint_worker/jobs.py` `run_job`; `registry.py` `Registry.select` | — |
| Procedural generation (`image.generate`, test backend) | Implemented + verified (deterministic test backend) | `backends/procedural.py`; `tests/test_vertical_slice_e2e.py::test_generate_then_pixel_locked_inpaint`, `test_generate_via_engine` in `test_e2e_engine.py` | Not a generative model; prompt not interpreted; opt-in only (`allow_test`) |
| Classical refinement (`image.inpaint` Telea) | Implemented + verified | `backends/classical.py` `ClassicalBackend.run` | Not generative; no semantic inpaint |
| Pixel-locking (ADR-004) | Implemented + verified | `classical.py` `_composite_locked`; automated byte comparison in `tests/test_vertical_slice_e2e.py::test_generate_then_pixel_locked_inpaint` (outside mask identical, inside mask changed) and `test_e2e_engine.py::test_inpaint_pixel_lock_via_engine` | Only the classical path; AI inpaint path does not exist yet |
| Dimension / format validation | Implemented + verified | `procedural.py` (64–2048, multiple of 8); `imageio.py` `load_mask` (size mismatch), `load_rgb` (corrupt input); tests `test_generate_rejects_bad_dimensions_with_actionable_error`, `test_inpaint_rejects_mask_size_mismatch`, `test_inpaint_rejects_non_image_input` | Worker-side FLUX validation (256–2048, multiple of 16) untested on hardware |
| Worker/engine failure isolation | Implemented + verified (tests) | `worker/tellpaint_worker/__main__.py` catches all exceptions per job; engine exit codes; `test_engine_bad_json_and_missing_file` | Worker crash (process exit) not separately simulated |
| FLUX.2 Klein 4B integration | Implemented, not verified (blocked: no GPU) | `backends/flux2_klein.py`; `validated=False`; `worker/tests/test_flux2_adapter.py` (mocked); `docs/FLUX2_READINESS.md` | Requires explicit GPU authorisation; `scripts/validate_flux2.py` not run |
| AI inpainting | Missing | No AI inpaint op or backend | Needs validated model |
| Multi-reference conditioning | Missing | No multi-`image` param in engine or worker | Needs model + interface |
| Conversational editing | Missing | No session/context state in `jobs.py` or engine | Needs design |
| SVG output | Missing | Raster-only PNG output (`imageio.save_png`) | Needs vectoriser or SVG model |
| Animated GIF output | Missing | No frame generation | Deferred |
| Transparency (alpha) | Partial | `imageio.load_rgb` converts to RGB; output PNG is RGB; no alpha path | Needs alpha design |
| Quality tiers | Partial | Only `steps`/`guidance` on FLUX adapter (mocked tests); no quality enum | Map to steps/size |
| Markup-guided edit | Missing | No overlay param | New param on an `image.*` op |
| Safety / moderation | Missing | None in worker/engine | Needs policy decision |
| Remote GPU (Kaggle) | Blocked | `backends/remote_gpu.py` (`validated=False`); `docs/REMOTE_GPU.md` | Not run on Kaggle; no GPU authorised |
| Weights / supply chain | Implemented, not verified | `remote/weights`, `flux2_klein_4b.model.json`; no auto-download (ADR-005) | Snapshot must be supplied manually |

## Vertical slice status (Stage A)

Prompt → `image.generate` (procedural TEST backend, `allow_test=true`) → `image.inpaint` with a user mask → automated pixel-lock comparison. **Implemented and verified through the real C++ engine → Python worker boundary** (`tellpaint-app/tests/test_vertical_slice_e2e.py`, 5 tests passing).

Stage B (FLUX.2 Klein GPU validation) is **blocked** until the user explicitly authorises GPU execution. See `tellpaint-app/docs/FLUX2_READINESS.md`.

## Critical gaps
1. No validated AI backend. `flux2-klein-4b` is gated off by default; nothing AI-generated has run.
2. No AI edit operation (only classical inpaint). No multi-ref, no conversation state.
3. No alpha output, SVG/GIF output, or safety layer.
4. Engine and worker operation tables are still hand-maintained in two places (ADR-001). Drift is now caught by `tests/test_contract_consistency.py`, but generation from one schema is not done.

## Tests executed (2026-12-09)
- `tellpaint-app/worker`: `python -I -m pytest -q` → 275 passed.
- `tellpaint-app/engine`: configure/build with CMake + Ninja → OK; `engine_tests.exe` → passed.
- `tellpaint-app/tests`: `python -I -m pytest tests -q` → 14 passed.
- No image generation with a real model, no model download, no GPU job, no Kaggle job was run.
