# External inference host: FLUX.2 [klein] 4B worker (Task 04)

Date: 2026-12-06. Nothing downloaded (no weights, no CUDA wheels), no inference run, `validated=False` unchanged, AstroForge-REA untouched, nothing committed. Builds on `FLUX2_READINESS.md` (Task 03); not repeated here.

**Verdict: the Python worker is already independently runnable on another machine. The Engine is not needed there, and no Engine change is justified yet. The remaining work is a CUDA host, not code.**

## 1. Architecture assessment (as inspected)
```
astroforge-engine.exe (C++, Windows-only)            worker host (any OS with Python >= 3.11)
  worker_process.hpp: CreateProcess                    python -c "sys.path.insert(0, worker_dir); runpy astroforge_worker"
  stdin  --- {"cmd":"run"|"cancel"|"capabilities"|"shutdown"} JSON lines --->  __main__.py reader thread -> queue -> run_job
  stdout <-- {"event":"ready"|"progress"|"result"|"error"|"capabilities"} ----  emit() (lock + flush); logs go to stderr
```
- The worker is a plain Python package with no Engine import, no Windows API, no `cwd`/`PYTHONPATH` dependence. Only `worker_process.hpp` (Engine side) is Windows-only (`#error` elsewhere).
- Engine knows only two launch inputs: `--python` (interpreter) and `--worker-dir`. That is already the right seam: both are per-machine configuration, not code.
- Engine ignores non-JSON stdout lines (`main.cpp`, "ignore non-protocol noise"), so stray library prints cannot break a run. Library output normally goes to stderr anyway.
- Workspace is owned by the Engine and passed in each request (`workspace`); the worker sandboxes artifact paths to it. Outputs are PNG files in that workspace, so a future remote setup must also move files (see section 7).

## 2. Worker portability assessment
| Aspect | Result | Evidence |
|---|---|---|
| Runs without the Engine | Yes | `check_flux2_env.py` spawns the worker with the same bootstrap as the Engine and gets `ready` + `capabilities`, rc 0 |
| Installable as a package | Yes | `pip install --no-deps ./worker` in a clean venv installs all backends (`flux2_klein`, `classical`, `procedural`, `sdxs_onnx`); build artefacts removed afterwards |
| OS-specific code in worker | None found | grep: only path literal is the SDXS dev-only default below; `pathlib` throughout |
| Machine-specific paths | One, dev-only | `sdxs_onnx.py` `DEFAULT_DIR = "D:/AstroForge-models/..."`. Not FLUX, overridable by `ASTROFORGE_SDXS_ONNX_DIR`, harmless elsewhere (backend reports unavailable). Left unchanged: removing it would break this dev machine's existing workflow |
| FLUX model location | Env/cache only, no hardcoding | `ASTROFORGE_FLUX2_KLEIN_DIR`, else HF cache (`HF_HUB_CACHE` / `HF_HOME`) snapshot via `refs/main` |
| Offline guarantee | Yes | `local_files_only=True`, `HF_HUB_OFFLINE=1` forced; no auto-download path |
| Protocol compatibility | Unchanged | No protocol file touched; worker tests 48/48 and Engine e2e 6/6 pass; smoke test shows exactly `["ready","capabilities"]` with 0 non-JSON stdout lines |
| Engine on the GPU host | Not required | Engine exists to be a client; the host can be driven by any JSON-lines client (the smoke test is one) |

## 3. Minimum environment for FLUX inference
| Requirement | Minimum | Basis |
|---|---|---|
| Python | 3.11-3.13 (`requires-python >=3.11`) | pyproject; diffusers 0.43 needs >=3.11 |
| GPU | NVIDIA CUDA, >= 12 GB attempt / 16 GB preferred (vendor: 13 GB) | model card; unmeasured here |
| System RAM | >= 24 GB, 32 preferred | CPU offload holds ~15 GiB of weights |
| Disk | ~40 GB free (components ~14.9 GiB; skip the duplicate root safetensors) | Task 03 tree listing |
| torch | >= 2.6, CUDA build matching the driver | diffusers 0.43 requirement; cu126 index lists 2.6.0-2.14.1 (checked now); cu130 per Task 03, not re-checked |
| diffusers | >= 0.37.0 (class absent in 0.36) | Task 03 |
| transformers, accelerate, safetensors, huggingface-hub | present; accelerate required by `enable_model_cpu_offload` | `available()` checks accelerate |
| Network | Only for the one-time, user-approved weight download | ADR-005 |

## 4. Dependency compatibility report (measured now)
Resolved in a throwaway venv inheriting this machine's torch 2.13.0+cpu, transformers 5.26.0, huggingface-hub 2.6.0:

| Package | Resolved | Result |
|---|---|---|
| diffusers | 0.43.0 | `from diffusers import Flux2KleinPipeline` imports; signature contains every kwarg the adapter passes (`callback_on_step_end`, `guidance_scale`, `num_images_per_prompt`, `generator`, `output_type`) |
| accelerate | 1.16.0 | installs; no conflicts (`pip install --dry-run` first, then real install in the scratch venv) |
| torch / transformers / hub | unchanged | no downgrade forced; diffusers 0.43 + transformers 5.26 coexist |
Closes Task 03 blocker 6 *in part*: a **released** diffusers (0.43.0, not git main) provides the class and call signature. It does **not** prove that the snapshot loads or that the pipeline runs: that needs weights and CUDA.
Not verified: lower bounds for transformers/accelerate; the pairing with torch 2.6-2.12; whether CUDA wheels `2.13.0+cu126/cu130` for Windows cp313 install cleanly on a given driver (only the index listing was checked).

**Reproducibility and isolation.**
- Isolation: a dedicated venv per host (`python -m venv`), worker installed from `./worker`, no global site-packages. The Engine uses `--python <venv python>`, so the venv is selected by configuration only.
- Floors are declared (`torch>=2.6`, `diffusers>=0.37.0`) but there is **no lock file**. A lock must be produced on the real GPU host (CUDA wheels are platform and driver specific), so none is committed. `validate_flux2.py` already records torch/CUDA/diffusers/transformers/accelerate versions into its result JSON; also save `pip freeze` next to it. Once a validation run passes, commit that freeze as `worker/requirements-flux2.lock.txt` and install with `--constraint`.
- Docker: **not justified.** The worker is pure Python with one native dependency family (torch), and a venv fully isolates it. Docker would add GPU-passthrough setup (NVIDIA Container Toolkit; on Windows WSL2) with no reproducibility gain over a lock file. Revisit only for a headless Linux server fleet.

## 5. Reproducible setup instructions (GPU host)
Windows PowerShell shown; on Linux use `source .venv/bin/activate`, `export` and `/` paths.
1. Get the repo to the host (git clone, or copy `astroforge-app/worker` and `astroforge-app/scripts`). The Engine is not needed.
2. Create the environment:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   ```
3. Install CUDA torch first, matching the driver (`nvidia-smi` shows the max CUDA version): `pip install torch --index-url https://download.pytorch.org/whl/cu126` (or `cu130`). Installing `./worker[flux2]` alone would pull a plain `torch` build.
4. Install the worker: `pip install "./worker[flux2,test]"`
5. **Preflight (no weights needed). Fix every FAIL before going further:**
   ```powershell
   python -I scripts/check_flux2_env.py
   ```
   Expected on a correct host before weights arrive: only `model dir` and `backend.available()` fail.
6. Weights: a separate, user-approved step (Task 03 section 7, step 4). Point to them without editing code:
   ```powershell
   $env:ASTROFORGE_FLUX2_KLEIN_DIR = "<path to snapshot>"; $env:HF_HUB_OFFLINE = "1"
   python -I scripts/check_flux2_env.py     # all required checks should now PASS
   ```
   Copying a snapshot from another machine is supported: the check now rejects partial copies (missing component folders or missing shards).
7. Run `scripts/validate_flux2.py` per `FLUX2_READINESS.md` section 7, save its JSON, PNG, and `pip freeze`.
8. Run the engine-less suite as a sanity check: `cd worker; python -I -m pytest -q` (48 tests, all mocked, no GPU needed).

Configuration contract (no machine-specific paths in code): `ASTROFORGE_FLUX2_KLEIN_DIR` (model snapshot), `HF_HOME`/`HF_HUB_CACHE` (cache fallback), `--python` and `--worker-dir` (Engine launch inputs), `ASTROFORGE_SDXS_ONNX_DIR` (dev-only).

## 6. Code changes made (minimal, all evidence-driven)
1. `worker/astroforge_worker/backends/flux2_klein.py`: `_complete()` previously accepted any directory with `model_index.json`, so a half-copied snapshot would pass `available()` and fail late inside `from_pretrained`. New `missing_components()` also requires every non-null component folder listed in `model_index.json` to be non-empty and every shard named in `*.safetensors.index.json` to exist; `available()` now names what is missing. It reads only small JSON files and no weights. Reason: moving snapshots between machines is the central new scenario.
2. `worker/tests/test_flux2_adapter.py`: one test for the above (48 pass, was 47).
3. `scripts/check_flux2_env.py` (new): the no-weights, no-Engine preflight, with `--json`, `--model-dir`, `--no-protocol`. Exit 0 only when every required check passes.
4. This document.
No change to the protocol, Engine, registry, `validated=False`, ADR text or REA.

## 7. Future Engine-managed external worker (design notes only; nothing implemented)
- **Launch seam already exists:** `WorkerProcess(python, worker_dir)` over stdio. A remote host can be reached by replacing the spawned command with a transport that keeps the same two pipes, for example `ssh host "<venv python> -c <bootstrap>"`. The JSON-lines protocol then runs unchanged over SSH stdio, with the existing `ready` handshake as liveness. This needs only an alternative command string and a non-Windows pipe implementation, not a new protocol.
- **Gaps that would need design first (so not done now):** (a) `worker_process.hpp` is Windows-only; a POSIX `fork/exec` variant is needed for a Linux Engine or host. (b) `workspace` and artifact paths are local: input images must be uploaded and PNGs fetched back (rsync/scp/shared mount). The per-request `workspace` field would map to a remote path. (c) Lifecycle: the Engine's destructor waits 3 s then `TerminateProcess`; over SSH, a dropped connection must kill or reap the remote worker, and a heartbeat/timeout is needed because FLUX cold load is long. (d) Capability negotiation: `capabilities` already reports `available` + `reason` per backend, which the Engine can use to route; it would need a host identity field. (e) Security: SSH keys, no open ports, and no secrets in requests.
- gRPC/shared memory (ADR-002, deferred) becomes relevant only for a long-lived multi-client service; it is not needed for this step.

## 8. Verification results
| Check | Result |
|---|---|
| Worker tests | 48 passed (47 existing + 1 new) |
| Engine e2e tests (existing exe) | 6 passed, protocol unchanged |
| Clean-venv `pip install --no-deps ./worker` | OK, all 4 backend modules packaged; `build/` and `egg-info` created by it were deleted |
| `diffusers>=0.37.0 accelerate` dry-run, then real install in scratch venv | Resolves to 0.43.0 / 1.16.0, no conflicts; `Flux2KleinPipeline` imports, kwargs present |
| Preflight, system Python | exit 1: diffusers, accelerate, cuda, ram, model dir, backend (6 blockers, correct) |
| Preflight, scratch venv with diffusers | exit 1: cuda, ram, model dir, backend (4 blockers, correct); protocol smoke PASS |
| Partial snapshot via `--model-dir` | FAIL, names `transformer/, vae/` as missing |
| Not run: any CUDA test, real weight load, inference, GPU-host install. The preflight's CUDA/VRAM/bf16 branches are untested on real hardware (only the CPU-torch failure path ran). |

## 9. Remaining blockers
1. No CUDA GPU or >= 24 GB RAM on this machine; the preflight fails on exactly those, as designed.
2. Weights not on disk (user-approved download still needed, ~15 GiB).
3. CUDA torch wheel install on the target host unverified.
4. Peak VRAM, latency, bf16 behaviour and output quality unmeasured; `validated` stays False.
5. No lock file until a passing run exists on the GPU host.
6. Qwen3 text-encoder licence still unconfirmed (Task 03).
7. Engine remains Windows-only; irrelevant for the immediate goal, needed for any Linux or remote-managed future.
