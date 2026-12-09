# Build, run, test (Windows)

Verified on: Windows 11, Python 3.13, Ninja (`C:/Qt/Tools/Ninja` or on PATH), MSYS2 g++ 16.2 (ucrt64), no GPU. No MSVC. The engine does not link Qt.
CMake: the research branch used the Qt-bundled CMake (`C:/Qt/Tools/CMake_64`). Test counts and CMake availability are recorded from the actual final run (see the verification section), not from earlier reports.

```powershell
# Regenerate operation contracts after editing contracts/operations.json (ADR-001)
cd tellpaint-app; python contracts/generate_contracts.py          # `--check` only verifies (exit 1 on drift)

# Engine: configure + build with CMake/Ninja (g++ from PATH)
cd engine
cmake -S . -B build -G Ninja -DCMAKE_CXX_COMPILER=g++ -DCMAKE_BUILD_TYPE=Release
cmake --build build
./build/engine_tests.exe        # engine unit tests, prints "engine tests passed"

# Worker tests
cd ../worker; python -I -m pytest -q

# Engine -> worker integration + contract consistency + vertical slice (tests/)
cd ..; python -I -m pytest tests -q
```

If `cmake` is not on PATH, use the Qt-bundled copy: `$env:PATH = "C:\Qt\Tools\CMake_64\bin;C:\Qt\Tools\Ninja;" + $env:PATH`.
Integration tests skip automatically when `engine/build/tellpaint-engine.exe` is absent.

Operation contracts are generated, not hand-written: `contracts/operations.json` is the source (ADR-001); the generated `engine/src/operations_generated.hpp` and `worker/tellpaint_worker/operations_generated.py` must be regenerated and committed with it. `python contracts/generate_contracts.py --check` exits 1 on drift, and `tests/test_contract_consistency.py` also fails on drift.

Worker deps: `numpy pillow opencv-python-headless pytest` (already present). Optional `.[flux2]` extra: torch, diffusers, transformers, accelerate.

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

Running the FLUX worker on a separate GPU machine: see `docs/EXTERNAL_INFERENCE_HOST.md` and `python -I scripts/check_flux2_env.py` (no weights needed).

## Torch status

The older statement "torch is not installed" is out of date: a CPU-only torch (2.13.0+cpu, CUDA unavailable) is installed in the development Python. Its presence does not validate FLUX.2 inference, which still requires a CUDA GPU and the model weights and has not been run.
`diffusers` and `accelerate` are NOT installed in that Python (checked 2026-12-09), so the `.[flux2]` extra is incomplete on this machine.

## Verified build and test run (2026-12-09)

Run in the worktree `tellpaint-app/`, with no GPU, no model download, and no Kaggle job. Counts are from this run:

| Step | Command | Result |
|---|---|---|
| Contract generation | `python contracts/generate_contracts.py` then `--check` | Up to date; exit 0 |
| Engine configure and build | `cmake -S . -B build -G Ninja -DCMAKE_CXX_COMPILER=g++ -DCMAKE_BUILD_TYPE=Release` then `cmake --build build` (in `engine/`) | OK; CMake 3.30.5 (Qt-bundled at `C:/Qt/Tools/CMake_64`), Ninja, g++ 16.2.0 |
| Engine unit tests | `./build/engine_tests.exe` | `engine tests passed`, exit 0 |
| CTest | `ctest --output-on-failure` (in `engine/build`) | 1/1 passed |
| Worker tests | `cd worker; python -I -m pytest -q` | 275 passed |
| Integration, contract and vertical-slice tests | `python -I -m pytest tests -q` (in `tellpaint-app/`) | 17 passed (contract 6, engine-worker e2e 6, vertical slice 5) |

Note: the engine build needs `cmake` and `ninja` on PATH. If the system has no `cmake`, prepend the Qt copies as shown above. The integration suite runs the real engine only when `engine/build/tellpaint-engine.exe` exists; the 17 results above were produced with it built.
