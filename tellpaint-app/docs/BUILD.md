# Build, run, test (Windows)

Verified on: Windows 11, Python 3.13, CMake 3.30.5 (Qt-bundled, `C:/Qt/Tools/CMake_64`), Ninja (`C:/Qt/Tools/Ninja`), MSYS2 g++ 16.2 (ucrt64), no GPU. No MSVC. The engine does not link Qt.

```powershell
# Engine: configure + build with CMake/Ninja (g++ from PATH)
cd tellpaint-app/engine
cmake -S . -B build -G Ninja -DCMAKE_CXX_COMPILER=g++ -DCMAKE_BUILD_TYPE=Release
cmake --build build
./build/engine_tests.exe        # engine unit tests, prints "engine tests passed"

# Worker tests (275)
cd ../worker; python -I -m pytest -q

# Engine -> worker integration tests (14: e2e + vertical slice + contract consistency)
cd ..; python -I -m pytest tests -q
```

If `cmake` is not on PATH, use the Qt-bundled copy: `$env:PATH = "C:\Qt\Tools\CMake_64\bin;C:\Qt\Tools\Ninja;" + $env:PATH`.
Integration tests skip automatically when `engine/build/tellpaint-engine.exe` is absent.
Worker deps: `numpy pillow opencv-python-headless pytest` (already present). Optional `.[flux2]` extra: torch, diffusers, transformers, accelerate (NOT installed).

CLI: `tellpaint-engine ops | capabilities --python PY --worker-dir DIR | run REQ.json --workspace DIR --python PY --worker-dir DIR`
Example REQ.json: `{"op":"image.inpaint","params":{"image":"a.png","mask":"m.png"}}` (mask: white = edit region).
Exit codes: 0 ok, 1 validation/backend unavailable, 2 runtime, 3 cancelled.

## Measured: first real text-to-image on CPU (2026-12-06)

- Backend: `sdxs-onnx-devonly` (kind `dev`; SDXS-512 ONNX, **licence not cleared**, local fixture only, never shipped,
  never auto-selected; opt in with `allow_dev`). Weights live outside the repo in `D:/AstroForge-models/sdxs-onnx-devonly`
  (override: `TELLPAINT_SDXS_ONNX_DIR`). Not downloaded by tests or code.
- Machine: i5-12450H, 15.7 GB RAM, onnxruntime 1.31.0 CPUExecutionProvider (no GPU).
- Result: prompt "a red fox sitting in a snowy forest, photo" at 512x512 produced a coherent, prompt-matching image
  (visually inspected). One-step inference.
- Timing (single runs, not a benchmark): cold first run incl. cold disk load of 2.7 GB: 191 s; warm model load 10.6 s;
  warm generation about 16.6 s per 512x512 image (two runs: 16.7 s, 16.5 s).
- Fix found by running it: UNet `timestep` input must be rank 1 (`[999]`), not a scalar.
- Tests: `worker/tests/test_sdxs_devonly.py` (end-to-end test skips when weights are absent).
- Still unverified: FLUX.2 [klein] backend (needs a CUDA GPU; never executed here).

Running the FLUX worker on a separate GPU machine: see `docs/EXTERNAL_INFERENCE_HOST.md` and `python -I scripts/check_flux2_env.py` (no weights needed). Note: a CPU-only torch 2.13 is installed here, so "torch not installed" above is out of date.
