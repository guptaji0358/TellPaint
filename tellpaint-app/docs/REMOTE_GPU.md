# Remote GPU integration (Task 05, hardened in Tasks 06 and 09; preflight added in Task 08)

**Task 09 changed the retry and authorization rules and Task 10 added run identity: sections 14 and 16 are authoritative where older sections (including the Task 06 notes) differ. For the first preflight, follow section 15. For the model weights dataset, follow section 17.**

Date: 2026-12-06. **Status: implemented and mock/loopback-tested. NOT tested against a real Kaggle account or a real GPU.**
`flux2-klein-4b` stays `validated=False`; `remote-gpu` is `validated=False` too. Nothing committed, `TellPaint-REA/` untouched.
`linker.md` was looked for and does not exist in the repository.

## 1. Provider choice
| Candidate | Programmatic job API | Free GPU | Verdict |
|---|---|---|---|
| **Kaggle Notebooks** | Official `kaggle` CLI: `kernels push/status/output`, `datasets create` | Yes, weekly quota, no payment method needed | **Chosen** (batch only) |
| Google Colab (free) | None official; automating the browser UI is against its terms | Yes, no guarantees | Rejected for automation |
| HF Spaces ZeroGPU | Hosting needs a paid PRO plan | Quota-limited | Rejected |
| Modal / Lightning etc. | Good APIs | Credit-based, can bill after credits | Rejected: "no mandatory billing" cannot be guaranteed |

Kaggle figures below come from third-party pages (no official page was read) and Kaggle changes them: roughly **30 GPU hours per week**,
a **per-session cap around 9-12 h**, about **20 GB** of saved output, **phone verification** required for GPU and internet. Your account page is
authoritative. GPU availability is **not guaranteed** (queues, quota exhaustion). Nothing here is unlimited.

## 2. Architecture (smallest change)
```
Client -> C++ Engine (unchanged) -> Python worker (JSON lines, unchanged) -> RemoteGpuBackend -> RemoteProvider -> Kaggle
                                                                                     \-> LoopbackProvider (local test runner)
```
- Engine, protocol and clients are unchanged. A request opts in with `params.backend = "remote-gpu"` (plus `allow_unvalidated: true`).
  `kind="remote"` backends are never auto-selected and never a silent fallback; failures are reported, not retried elsewhere, never routed to paid compute.
- `worker/tellpaint_worker/remote/`: `provider.py` (interface + states), `config.py`, `bundle.py` (job bundle + sha256 manifest),
  `session.py` (provider-independent lifecycle), `runner.py` (runs ON the remote host, same registry/`run_job` as local), `trainers.py`,
  `training.py`, `providers/{kaggle,loopback}.py`. Backend: `backends/remote_gpu.py`. Only `registry.py`, `jobs.py`, `backend.py` (new optional `workspace`) and `errors.py` were touched.
- Adding a provider = implement `RemoteProvider` (`check/submit/status/fetch/cancel`) and register it in `providers/__init__.py`.

## 3. Data transfer
Out: `job.json` (op, params, prompt), input PNGs (image/mask), `manifest.json` (sha256). The bundle refuses `.safetensors/.ckpt/.pt/.onnx/...` and is capped at 200 MB.
Kaggle also receives this worker package's source so the remote can run it (private dataset; prompts/input images are uploaded there too). **Weights are never uploaded or downloaded by TellPaint**: you create your own private
Kaggle dataset with the FLUX snapshot once and name it in `TELLPAINT_KAGGLE_WEIGHTS_DATASET`.
Back: `result.json`, `artifacts/*.png` (or `checkpoints/*`), `status.json`, `error.json`, `manifest.json`; verified by checksum before use.

## 4. Progress, errors, interruption
- Kaggle is batch: **no live step progress**. Progress events are coarse stages (`1/4` submitted, `2/4` running, `3/4` fetching, `4/4` done). Providers that can report steps (loopback) forward them.
- Error codes (same `{code,message,hint}` shape): `backend_unavailable` (not configured, no credentials, quota/GPU unavailable; exit 1), `remote_interrupted`, `remote_failed` (carries the remote `error.json`), `remote_timeout`, `cancelled`.
- Every submitted job is recorded under `<workspace>/.tellpaint/remote/<fingerprint>.json`. If the connection drops, polling gives up after `max_poll_failures`, or the wait times out,
  **re-running the identical request re-attaches** to the same remote job (or reuses already-fetched outputs) instead of spending quota again. If the provider lost the job, it is **not** resubmitted (section 14).
- Cancel: Kaggle's CLI has no documented cancel command; TellPaint reports that and the run must be stopped in the Kaggle UI. Loopback cancels.
- Credentials: never in config or bundles; config files containing keys named token/secret/password/key are rejected; provider output is redacted before it reaches errors or logs.

## 5. Setup (Kaggle) — requires your action
1. Create/sign in to a Kaggle account, **verify your phone** (needed for GPU/internet). No payment method is needed or should be added.
2. `pip install kaggle`; create an API token (kaggle.com/settings) and either `$env:KAGGLE_API_TOKEN="..."`, `~/.kaggle/access_token`, or `kaggle auth login` (OAuth; `doctor` accepts any file in `~/.kaggle`, so a wrong guess only shows up at the first CLI call as an auth error, before any GPU use). Never commit it.
3. Prepare and upload your FLUX.2 klein snapshot as a **private** Kaggle dataset (section 17; your own approved download).
4. Configure (PowerShell, or a JSON file at `TELLPAINT_REMOTE_CONFIG` with the same field names and no secrets):
```powershell
$env:TELLPAINT_REMOTE_PROVIDER = "kaggle"
$env:TELLPAINT_KAGGLE_USERNAME = "<your-kaggle-username>"
$env:TELLPAINT_KAGGLE_WEIGHTS_DATASET = "<you>/<flux-weights-dataset>"
cd worker; python -m tellpaint_worker.remote doctor      # run from worker/; shows readiness + capabilities, no quota used
```
5. Offline dependencies: build the wheel dataset (section 12) and set `TELLPAINT_KAGGLE_WHEELS_DATASET=<you>/<slug>`; `doctor` now reports not-ready without it (unless internet is enabled).
6. Every new GPU run needs a one-time authorization (section 14). Request: `{"op":"image.generate","params":{"prompt":"...","backend":"remote-gpu","allow_unvalidated":true}}` through the Engine as usual. Diffusers etc. come from the offline wheels dataset (section 12); **untested on real Kaggle**.
Other variables: `TELLPAINT_KAGGLE_ENABLE_INTERNET`, `TELLPAINT_KAGGLE_TIMEOUT_S`, `TELLPAINT_REMOTE_POLL_S`, `TELLPAINT_REMOTE_MAX_WAIT_S`, `TELLPAINT_REMOTE_STATE_DIR`, `TELLPAINT_REMOTE_BACKEND` (default `flux2-klein-4b`), `TELLPAINT_KAGGLE_ACCELERATOR`, `TELLPAINT_CHECKPOINT_DIR`.
`TELLPAINT_REMOTE_PROVIDER=loopback` runs the real runner in a local subprocess (no GPU) for development.

## 6. Training (foundation only)
Training is a separate workload (`kind="training"`) gated on `capabilities.training`. Provided: `TrainingSpec`, submission through the same lifecycle, checkpoint download with checksum
verification into `TELLPAINT_CHECKPOINT_DIR` (default `~/.tellpaint/checkpoints`, refused inside the source tree), small-checkpoint resume. **No real trainer exists**: only `noop-test`
(no model). Large checkpoints/datasets would need provider datasets, which is not implemented. The Kaggle provider *declares* training capability because the platform runs arbitrary GPU scripts,
but no training has been run there. Session caps mean long trainings need checkpoint + resume, which is why that contract exists.

## 7. Cost
₹0 by design: no paid API, instance or subscription is referenced; Kaggle needs no billing details. Free quota can run out, GPUs may be unavailable, and Kaggle's terms/limits can change.
TellPaint will fail with `backend_unavailable` rather than switch provider or spend money.

## 8. Verification (what was actually run; Task 06, 2026-12-06)
| Item | Result |
|---|---|
| Worker tests | **96 passed** (85 before Task 06 + 11 new hardening tests) |
| Engine e2e (`tests/test_e2e_engine.py`) | **6 passed** (after the `stdin=DEVNULL` fix) |
| Engine -> worker -> loopback runner -> artifacts | works: `progress` x4 then `result`, exit 0 (procedural remote backend, no GPU) |
| Engine with remote unconfigured | `backend_unavailable`, exit 1, hint names the missing config |
| Mocked providers / fake `kaggle` CLI | success, live progress, idempotent reuse, quota/auth, drop + re-attach, job gone + resubmit, remote failure, timeout, cancel, corrupt download, metadata, no secret leakage |
| **Real Kaggle / real GPU / real weights** | **NOT tested. No Kaggle job was started, no weights downloaded.** |

## 9. Task 06 findings and fixes
Checked against the official Kaggle CLI docs (github.com/kaggle/kaggle-cli, retrieved via Context7, 2026-12-06):
| Assumption | Official docs | Result |
|---|---|---|
| `kernels push -p DIR -t SECONDS` | documented (`-t` = max run time, bounded by Kaggle's maximum) | OK |
| metadata `enable_gpu`, `enable_internet`, `is_private`, `machine_shape`, `dataset_sources` ("user/slug"), `kernel_type: script`, `code_file` | all documented; `machine_shape` e.g. `NvidiaTeslaT4`; `enable_internet` defaults to true if omitted, we always set it | OK |
| `datasets create -p DIR -r zip -q` | documented; datasets are private unless `--public`; `-t` stops CSV conversion | OK, `-t` added |
| `kernels output K -p DIR -o -q` | documented; downloads all output pages by default | OK |
| `kernels status K` | documented, but the output line format is **not specified** | parser now reads only the status token (`KernelWorkerStatus.X`); it used to substring-match the whole line, so a username like `errorman` would be read as FAILED |
| `kaggle auth login`, `KAGGLE_API_TOKEN`, `~/.kaggle/access_token`, legacy `kaggle.json` | documented | `check()` only knew two of them; now accepts any file in `~/.kaggle` |
| cancel | no `kernels cancel` in the docs | unchanged: reported honestly, stop in the web UI |
| dataset ready before use | `datasets status` documented ("is creation complete") | **was missing**; submit now polls it (default max 900 s) before `kernels push` |
| dataset mount path | not specified by the CLI docs; the Kaggle image layout and zip extraction nesting can vary | **fixed assumption**: the kernel script now locates the job dataset by the `key` inside `bundle/job.json` and the weights by `model_index.json`, instead of a fixed `/kaggle/input/<slug>/<slug>` path. Still needs one real run to confirm |

Issues corrected:
1. Status parsing false positives (above).
2. A failed runner behind a "complete" kernel (script exits 0 once `status.json` exists) was reported as a generic integrity error; `session.py` now reads `status.json` and surfaces the structured `error.json`.
3. 404 on submit (e.g. wrong weights dataset) raised `JobGone` outside any handler; now a clear `backend_unavailable` ("could not find a resource"). 404 still means JobGone for status/output.
4. Retry after a half-finished submit: `datasets create` failed forever with "already exists" (now `datasets version`), and a kernel already pushed but unrecorded could be pushed twice (now re-attached when queued/running).
5. Error classification used bare substrings (`429`, `403`); now word-bounded.
6. The Kaggle CLI subprocess now has `stdin=DEVNULL` (same hang class as the loopback bug).
7. Redaction also covers `~/.kaggle/kaggle.json` values; remote `error.json` text is redacted before it reaches errors.
8. Training checkpoint install trusted remote-supplied paths (`checkpoints/../../x`); now only manifest-listed files strictly under `checkpoints/` are installed, checksum checked.
9. `TELLPAINT_KAGGLE_ENABLE_INTERNET`/`TIMEOUT_S` were documented but not wired; `TELLPAINT_REMOTE_BACKEND=remote-gpu` (recursion) is rejected.

Confirmed OK (no change): bundle checksum manifest verified before use and again on reuse; identical request re-attaches (`submitted`) or reuses fetched outputs (`fetched`, manifest re-verified); `remote` backends are never auto-selected, a failure raises one error (`jobs.run_job` selects once, no retry loop) and the only provider code paths are `kaggle` (free, no billing) and `loopback` (local); config files with secret-named keys are rejected; the bundle refuses weight-file suffixes.

## 10. Remaining requirements for the first real Kaggle GPU inference test
All need your action or approval; none has been done. Run the preflight (section 13) before this; the current blocker list is in section 13.
1. Your explicit go-ahead to start a real job (uses free weekly GPU quota).
2. Kaggle account with phone verification; `pip install kaggle`; auth via token or `kaggle auth login`.
3. Your own approved download of the FLUX.2 klein snapshot, prepared and uploaded as a **private** Kaggle dataset (section 17; TellPaint never downloads/uploads weights).
4. `TELLPAINT_KAGGLE_USERNAME`, `TELLPAINT_KAGGLE_WEIGHTS_DATASET`, `TELLPAINT_REMOTE_PROVIDER=kaggle`; `python -m tellpaint_worker.remote doctor` must report ready.
5. Dependencies (Task 07): implemented as an offline wheels dataset, see section 12; the first real run must still confirm it. Internet stays off; enabling it has no pip step.
6. First run: one small `image.generate` (e.g. 512x512) with `backend: "remote-gpu"`, `allow_unvalidated: true`; then inspect the Kaggle run page/log once to confirm mount layout, status text and output paths.
7. Still unverified until then: status line format, `kernels output` layout (`out/`), dataset processing time, cancel via UI, GPU queue time.

## 11. Known limits
No cancel on Kaggle; no live progress; offline wheel install implemented (Task 07) but untested on real Kaggle; only `image.generate` is routable remotely; no real trainer; `remote-gpu` and `flux2-klein-4b` stay `validated=False`; training is not supported.

## 12. Offline GPU dependencies (Task 07, 2026-12-06)
Status: implemented and tested with synthetic wheels plus one real resolve/download/verify of PyPI wheels on the dev machine. **No Kaggle job, no weights, no GPU.** Compatibility details: `docs/DEPENDENCY_COMPATIBILITY.md`.

**Design.** `worker/tellpaint_worker/remote/deps/`: `flux2_klein.manifest.json` (target Python/ABI/platforms, `provided` = torch, requirements, and a **locked** list of 44 wheels with sha256),
`core.py` (wheel validation, closure check), `prepare.py` (lock/prepare/simulate/dataset), `kernel_setup.py` (runs on Kaggle, stdlib only), `__main__.py` (CLI).
The wheels are a **separate, user-owned private Kaggle dataset** (not the per-job dataset, no weights); the per-job dataset only carries the worker source, which now includes the manifest and `kernel_setup.py`.
torch is **not** bundled (Kaggle provides it; version/CUDA/arch are checked at kernel start). The kernel runs `pip install --no-index --no-deps --target /kaggle/working/tp_site` (never the system site-packages) and puts that dir first on `PYTHONPATH` for the runner.

**Safeguards.** Wheel names must match METADATA and WHEEL tags; tags must fit the target (cp313 manylinux x86_64, `py3-none-any`, or abi3 not newer than the target); zip-slip paths, corrupt zips, oversize (450 MB/wheel, 1.5 GB total) and weight-like members (`.safetensors/.ckpt/.pt/.pth/.onnx/.gguf`) are rejected;
`pip download` runs `--require-hashes --no-deps --only-binary=:all:`; extra/unlisted wheels fail verification; the dataset directory holds only wheels + manifest + metadata and is private by default. Credentials are never written anywhere.

**Failure messages (kernel, written to `error.json`, surfaced as `remote_failed`):** no wheel dataset attached; wheel missing/invalid/checksum mismatch; wheelhouse built for a different Python ABI; torch absent or too old; offline pip failure; post-install import failure; no CUDA / torch has no kernels for the GPU architecture.
Host side: `doctor` says `kaggle_wheels_dataset not configured` before any quota is used.

### Exact manual steps (all on your machine, nothing here starts a job)
```powershell
cd D:\Apps\MyApps\Pendiing\projects\AstroForge\tellpaint-app\worker
python -m venv $env:TEMP\af-tools; & $env:TEMP\af-tools\Scripts\pip install packaging kaggle   # isolated tool env, not global
$py = "$env:TEMP\af-tools\Scripts\python.exe"
# 1. (optional) review/refresh the pins; metadata only, downloads nothing
& $py -m tellpaint_worker.remote.deps lock
# 2. download + verify the locked wheels for the Kaggle target (~62 MB, PyPI only; no weights)
& $py -m tellpaint_worker.remote.deps prepare $env:TEMP\af-wheels
& $py -m tellpaint_worker.remote.deps verify $env:TEMP\af-wheels
& $py -m tellpaint_worker.remote.deps simulate $env:TEMP\af-wheels      # pip --no-index dry run for the Kaggle tags
# 3. build the upload folder (private dataset), then upload it yourself
& $py -m tellpaint_worker.remote.deps dataset $env:TEMP\af-wheels $env:TEMP\af-wheels-ds --owner <your-kaggle-username> --slug af-flux2-wheels
& $env:TEMP\af-tools\Scripts\kaggle datasets create -p $env:TEMP\af-wheels-ds -t -q    # private unless --public; needs your approval/credentials
$env:TELLPAINT_KAGGLE_WHEELS_DATASET = "<your-kaggle-username>/af-flux2-wheels"
```
Step 1 (`lock`) rewrites the manifest with newer versions; skip it to use the reviewed pins. For the preflight, continue with section 15. (`doctor` is the check for inference: it also needs `TELLPAINT_REMOTE_PROVIDER=kaggle` and a weights dataset.)
Before the first real run, confirm the kernel image's Python with the preflight (section 13).
If it is not 3.13, edit `target.python`/`abi` in the manifest, then repeat steps 1-3 (a new dataset version). Updating pins = `lock`, review the diff, `prepare` into a new empty folder.

## 13. Kaggle GPU environment preflight (Task 08, 2026-12-07)
**Status: implemented and tested locally with the Kaggle CLI faked. NOT run on Kaggle. No quota used, nothing uploaded, no weights downloaded.**

### Files
`remote/preflight.py` (kernel side, writes the report), `remote/preflight_probes.py` (child-process checks), `remote/preflight_cli.py` (host),
`providers/kaggle.py` (`check_preflight`, `submit_preflight`; shares the dataset upload with job submission), `worker/tests/test_remote_preflight.py`.
`scripts/check_flux2_env.py` remains the tool for a machine you control; the preflight is for a Kaggle kernel.

### Run it
Use the revised procedure in section 15. `submit` uploads this worker's source as a private dataset `<you>/af-preflight` and pushes a private GPU script kernel of the same name; internet is forced off and the session is capped at 900 s. There is no CLI cancel.

### Report (`preflight.json`)
`result` (`pass`/`blocked`/`incomplete`), `thresholds`, `assumptions`, `timed_out`, `stopped_during`, `blockers`, `checks[] {id, status PASS|FAIL|WARN|SKIP, required, basis, detail}`, `hardware`, `dependencies`, `imports`, `model`,
`snapshots_found`, `protocol`, `run_id`, `duration_s`, `inference_run: false`, `weights_loaded: false`.

| Check | What it proves |
|---|---|
| `python`, `torch`, `cuda` | interpreter/ABI, torch version, torch CUDA build and availability |
| `gpu`, `vram`, `gpu_arch` | model and count (nvidia-smi too), total/free VRAM of device 0 (compared with the configured threshold, default 12 GiB), torch has kernels for the arch |
| `bf16`, `fp16`, `adapter_dtype` | a 64x64 matrix multiply per dtype, and the dtype the backend would pick (not model inference) |
| `system_ram` (warning only) | measured RAM against the configured threshold (default 24 GiB, an assumption) |
| `offline_install` | checksums, `pip --no-index` install into `/tmp/tp_site`, package imports |
| `worker_imports`, `flux2_pipeline_import` | torch, numpy, PIL, cv2, diffusers and `Flux2KleinPipeline` import with the offline directory first |
| `model_discovery`, `flux2_available` | backend finds a complete snapshot; reads JSON and file sizes only |
| `weights_manifest`, `weights_files_present`, `weights_integrity`, `weights_unexpected_files`, `weights_adapter_compatibility` | the attached dataset is exactly the pinned revision; every file is hashed (section 17). Only when a model folder is attached |
| `worker_protocol` | real worker answers `capabilities` and shuts down cleanly |

If `offline_install` fails, the import, model and protocol checks are `SKIP` and count as blockers. `pass` does **not** change `validated`, and does not prove inference fits in VRAM or RAM.

### Compatibility findings (documented or read from source; none measured on Kaggle)
| Item | Finding | Source |
|---|---|---|
| Python | 3.13, implied by `python3.13` paths; matches the wheel target `cp313` | Kaggle/docker-python `Dockerfile.tmpl`, read 2026-12-07 |
| Base image | Colab GPU runtime, tag `release-colab-external-images_20261027-060057_RC00` on `main` | same; the live kernel may use a different image |
| PyTorch / CUDA | **not stated** in the Kaggle files; unknown until the preflight runs | same |
| OpenCV (worker needs `cv2`, not bundled) | image requirements hold `opencv-python-headless<5` | `kaggle_requirements.txt` |
| GPU / VRAM | T4 requested (`NvidiaTeslaT4`); actual model, count and VRAM unknown | config |
| bf16 on T4 | expected emulated bf16, so the adapter picks `bfloat16` (corrects the Task 07 fp16 assumption) | PyTorch `main` `torch/cuda/__init__.py` |

### Local verification (2026-12-07, Windows dev machine, no GPU)
135 worker tests passed (127 before + 8 new); 6 Engine e2e tests passed. The new tests run the real model-discovery and worker-protocol probes against a tiny fake snapshot,
and execute the generated kernel script locally (no wheels attached, giving a structured `blocked` report). The offline install of the real Linux wheels was **not** run.

### Offline dependency installation result
**No result yet**: it can only be produced on Kaggle. The latest evidence is Task 07's dev-machine download/verify/simulate of the 44 locked wheels (section 12).

### Remaining blockers for the first inference test
On this machine (checked 2026-12-07):
1. `kaggle` CLI not found on PATH.
2. No Kaggle credentials (`~/.kaggle` has no files, no `KAGGLE_*` variables).
3. No `TELLPAINT_*` configuration: username, wheel dataset, weights dataset.

Needing you:
4. Kaggle account with phone verification (state unknown).
5. Build and upload the private wheel dataset (section 12).
6. Approve the FLUX.2 klein download yourself and upload it as a private weights dataset.
7. Approve and run the preflight; its report must say `pass`.
8. Separately approve the first inference run (section 10).

Unknown until the preflight or first run: Kaggle Python/torch/CUDA, GPU and free VRAM, system RAM, wheel install and `Flux2KleinPipeline` import, mount layout and CLI status text;
after that, still unknown: whether the pipeline fits in memory and how emulated bf16 behaves.
Also note: the existing **job** kernel installs into `/kaggle/working/tp_site`, so installed packages are likely saved and downloaded with the job output (not changed here).

## 14. Safety rules (Task 09, 2026-12-07)
Tested with a fake `kaggle` CLI only. Nothing was sent to Kaggle.

**Authorization.** Every new GPU run (inference or training) needs a one-time authorization that only the user creates. Without it the request fails with `authorization_required`, nothing is uploaded, and the error hint holds the exact command:
```powershell
python -m tellpaint_worker.remote authorize <key> --state-dir "<dir>" --approve-gpu-quota
```
Run it from `worker/`, then re-run the identical request. The authorization covers one submission of that exact request, expires after 60 minutes, and is spent even if the submission then fails. Request parameters cannot create it. Re-attaching and reusing fetched outputs need none. For the preflight, the typed `--approve-gpu-quota` flag on `preflight submit` is the authorization. Loopback uses no GPU and needs none.

**Fail-closed states.** The job record is written as `submitting` *before* the upload. No new run is submitted when:

| Situation | Result |
|---|---|
| Kaggle status is unrecognised (before submitting, or repeatedly while waiting) | `reconciliation_required` |
| `kernels push` timed out, was interrupted, or failed ambiguously | `reconciliation_required` |
| Recorded job no longer found; run cancelled; record unreadable; lock file left behind | `reconciliation_required` |
| Status is queued, running or cancel-requested | re-attach |
| Provider refused (auth, quota) or upload failed before the push | no block, but a new authorization is needed |
| Confirmed failed run | a new run only with a new authorization |

The Engine is unchanged, so `authorization_required` and `reconciliation_required` exit with code 2.

**Manual reconciliation.** First open the kernel on Kaggle and confirm that nothing is queued or running. Then:
```powershell
python -m tellpaint_worker.remote reconcile list --state-dir "<dir>"
python -m tellpaint_worker.remote reconcile clear <key> --state-dir "<dir>" --confirm-no-active-run
```
Clearing keeps a `.cleared` copy of the record and authorizes nothing.

**No fallback.** The only providers are `kaggle` and `loopback`. A provider failure raises one error: no other provider, no local backend, no paid service.

**Redaction.** Masks Bearer/Basic headers, Kaggle `KGAT_` tokens, Google OAuth tokens, JWTs, credential-named fields, signed-URL signatures, URL passwords, and every value cached under `~/.kaggle`. Pattern matching cannot guarantee that an unknown token format is caught.

**Measured vs configured.** `basis` in each preflight check says whether it is a measurement or a measurement compared with a threshold. Thresholds default to 12 GiB VRAM and 24 GiB RAM (`TELLPAINT_PREFLIGHT_MIN_VRAM_GIB`, `TELLPAINT_PREFLIGHT_MIN_RAM_GIB`); neither has been measured with this model.

**Incomplete runs.** The report is saved as `incomplete` (with `stopped_during`) before each slow step; steps stop being started after a 750 s budget, leaving time to finish inside the 900 s cap. **Whether Kaggle keeps output files of a session it kills is not verified**; if there is no report, read the kernel log.

**Limits of these guards.** They are local files, not a security boundary: another program running as you can write them. A different workspace or state directory has its own records (the live-status check on Kaggle still applies). Kaggle might report the previous run's status just after a new push. Not-found detection relies on CLI error text. The CLI's real status wording is unverified, so a wording this code does not know will block until reconciled or fixed.

## 15. Manual preflight procedure (first real run; revised in Task 11)
Never run against Kaggle yet. Only step 6 uses GPU quota.

### 15.1 Account
Your own Kaggle account, **phone verified** (needed for GPU), with remaining weekly GPU quota and Kaggle's terms accepted by you. No payment method. An API token or `kaggle auth login`.

### 15.2 Files
| File | Role |
|---|---|
| `worker/tellpaint_worker/remote/deps/flux2_klein.manifest.json` | locked wheel list (44 wheels, sha256); do not edit unless the kernel's Python is not 3.13 |
| `worker/tellpaint_worker/` | uploaded by `submit` as the private dataset `<you>/af-preflight` |
| `$env:TEMP\af-wheels`, `$env:TEMP\af-wheels-ds` | downloaded wheels and the upload folder you create |
| `~\.tellpaint\remote\preflight.json` | local job record written by `submit` |

### 15.3 Tools and credentials
```powershell
cd D:\Apps\MyApps\Pendiing\projects\AstroForge\tellpaint-app\worker
python -m venv $env:TEMP\af-tools
& $env:TEMP\af-tools\Scripts\pip.exe install packaging kaggle
& $env:TEMP\af-tools\Scripts\kaggle.exe auth login
```
Instead of `auth login` you may set `$env:KAGGLE_API_TOKEN`, or save the token in `~\.kaggle\access_token`. Never put it in the repository or in a remote config file.

### 15.4 Private wheel dataset (downloads about 62 MB from PyPI; no weights)
Use new, empty folders.
```powershell
$py = "$env:TEMP\af-tools\Scripts\python.exe"
& $py -m tellpaint_worker.remote.deps prepare $env:TEMP\af-wheels
& $py -m tellpaint_worker.remote.deps verify $env:TEMP\af-wheels
& $py -m tellpaint_worker.remote.deps simulate $env:TEMP\af-wheels
& $py -m tellpaint_worker.remote.deps dataset $env:TEMP\af-wheels $env:TEMP\af-wheels-ds --owner <you> --slug af-flux2-wheels
& $env:TEMP\af-tools\Scripts\kaggle.exe datasets create -p $env:TEMP\af-wheels-ds -t -q
& $env:TEMP\af-tools\Scripts\kaggle.exe datasets status <you>/af-flux2-wheels
```
Each command must succeed before the next. Never add `--public`. Continue when the status is `ready`. To replace the contents later: `kaggle datasets version -p <new folder> -m "<note>" -t -q`.

**Weights dataset: not needed to run the preflight.** Without it the result is `blocked` with a single `model_discovery` blocker, provided every other required check passes. `pass` is only possible with your own, separately approved copy of the snapshot, prepared as in section 17 and attached as a private dataset. A hand-made dataset without `tellpaint-model-manifest.json` is rejected. The preflight reads every file to hash it; it loads none.

### 15.5 Environment variables
Set them again in every new terminal, including before `status` and `fetch`.
```powershell
$env:TELLPAINT_KAGGLE_CLI = "$env:TEMP\af-tools\Scripts\kaggle.exe"
$env:TELLPAINT_KAGGLE_USERNAME = "<you>"
$env:TELLPAINT_KAGGLE_WHEELS_DATASET = "<you>/af-flux2-wheels"
```
Optional: `TELLPAINT_KAGGLE_WEIGHTS_DATASET`, `TELLPAINT_KAGGLE_ACCELERATOR` (default `NvidiaTeslaT4`), `TELLPAINT_PREFLIGHT_MIN_VRAM_GIB`, `TELLPAINT_PREFLIGHT_MIN_RAM_GIB`, `TELLPAINT_REMOTE_STATE_DIR`. `TELLPAINT_REMOTE_PROVIDER` is not used by the preflight. If `TELLPAINT_REMOTE_CONFIG` is set, check its values.

### 15.6 Plan, then submit
**Plan (no CLI or network call, no quota):**
```powershell
python -m tellpaint_worker.remote preflight
```
Expect exit 0, `ready_to_submit: true`, `enable_internet: false`, `is_private: true`, `max_session_seconds: 900`, your datasets in `dataset_sources`. It does not check that the credentials work or the datasets exist. A warning about the missing weights dataset is expected.

Then check on kaggle.com your quota and that no `af-preflight` session is active.

**Submit (needs your decision; uses GPU quota, one run, capped at 900 s):**
```powershell
python -m tellpaint_worker.remote preflight submit --approve-gpu-quota
```
It uploads and waits for dataset processing (up to 900 s) before the push; do not interrupt it. Success: `started: true`, a `run_id`, and no warning other than the weights one. A warning `not valid dataset sources` means the run **started without that dataset**: stop it in the Kaggle web UI and fix the name.

**Possible block on the very first submit:** `backend_unavailable` with `Cannot access kernel '<you>/af-preflight' (Permission 'kernels.get' was denied)`. Nothing was uploaded or started. The Kaggle CLI raises this for HTTP 401/403; if Kaggle answers that way for a kernel that does not exist yet, TellPaint cannot get past it without a code change. It is deliberately not treated as "no such kernel" until real behaviour is seen. Keep the message; do not work around it.

### 15.7 Status and fetch (no quota)
```powershell
python -m tellpaint_worker.remote preflight status
python -m tellpaint_worker.remote preflight fetch --out "$env:TEMP\af-preflight-report"
```
Fetch after the state is `succeeded`, `failed` or `cancelled`. `--out` must be new or empty.

| Fetch shows | Meaning | Action |
|---|---|---|
| `pass`, `run_verified: true`, `state: succeeded`, exit 0 | every required check passed | none; inference still needs separate approval |
| `blocked`, only `model_discovery` | expected without a weights dataset (exit 1) | environment checks passed |
| `offline_install` blocker (others `SKIP`) | no wheel dataset, other Python version, missing or corrupt wheel, torch too old | follow the message; for another Python edit `target` in the manifest, `lock`, `prepare`, upload a new version |
| `cuda`, `gpu`, `gpu_arch`, `vram` | no usable GPU of the expected size | check accelerator and quota |
| `worker_imports`, `flux2_pipeline_import`, `worker_protocol` | image and wheels do not work together | keep the report and kernel log |
| `weights_*` | the weights dataset is incomplete, damaged, of another revision or was not prepared by section 17 | follow the message; rebuild and upload a new version |
| `incomplete` | time budget, crash or no report | read `stopped_during` and the kernel log |
| `stale: true` or `run_verified: false` | report is not provably from your run (exit 1) | do not rely on it; check the Kaggle page |

`system_ram` is a warning only. A passing preflight does not change `validated` and does not authorize inference.

### 15.8 Unknown job status
Do not submit again while it is unknown.
1. Open the `af-preflight` kernel on kaggle.com. Wait, or stop it there, until nothing is queued or running.
2. `status` failing with a network or CLI error: run it again; it starts nothing.
3. `state: unknown`: keep the printed message. The parser needs that wording; `reconcile` does not fix this.
4. `reconciliation_required` (push timed out or interrupted, leftover lock, unreadable record, kernel not found): **fetch first** if a run happened, because clearing removes the expected `run_id`. Then:
```powershell
python -m tellpaint_worker.remote reconcile list --state-dir "$HOME\.tellpaint\remote"
python -m tellpaint_worker.remote reconcile clear preflight --state-dir "$HOME\.tellpaint\remote" --confirm-no-active-run
```
Use your own state directory if you set one. Clearing starts and authorizes nothing. Do not delete the files by hand.

### 15.9 Task 11 review (2026-12-07)
Compared with the Kaggle CLI source on GitHub (`main`); Kaggle was not contacted.
- Fixed: a second upload of a dataset failed forever, because the CLI says the slug is `already in use` and only `already exist` was recognised.
- Fixed: `preflight submit` dropped the CLI's warning that a dataset was not attached.
- Not verifiable without a real run: the status code for a kernel that does not exist (15.6), the status wording, whether Kaggle keeps `.whl` files as uploaded, and whether `datasets status` can report `ready` for the previous version just after a new one (the run-ID check would then fail the kernel).
- The wheel bundle was not on this machine: the lock's names, versions and tags were checked, the wheel files and dependency closure were not (15.4 does that).
- Tests: 215 worker, 6 Engine end-to-end.

**Verification (Task 09):** 192 worker tests (135 before + 57 new), Engine unit tests, 6 Engine end-to-end tests. Not run: anything on Kaggle or a GPU.

## 16. Job lifecycle consistency (Task 10)
Tested with fake providers and the loopback runner only. Nothing was sent to Kaggle.

| Stage | Inference and training | Preflight |
|---|---|---|
| Planned | job key = hash of kind, request, input hashes, provider and its settings | fixed key `preflight` |
| Authorized | one-time grant file for that key, 60 min | typed `--approve-gpu-quota` |
| Submitted | record `submitting` then `submitted`, with a per-submission `run_id` | same |
| Running | provider status, not stored | `preflight status` |
| Ended | record `failed`, `cancelled` or `lost` | not stored |
| Retrieved | private download, checked, then moved to `out/`; record `fetched` | `preflight fetch --out` |
| Reconciled | `reconcile clear` | same |

- **Run identity.** `run_id` is written to the bundle's `job.json`; the runner copies `key` and `run_id` into `result.json` and `status.json`. Outputs naming another run give `reconciliation_required` and are not used; the record stays `submitted`, so re-running fetches again. Successful outputs without the expected `run_id` fail the integrity check. The Kaggle kernel script only accepts the job dataset of its own `run_id`.
- **Re-attached live runs.** If Kaggle already has a queued or running kernel for the key, its `run_id` is unknown (`run_id: null` in the record), so only the job key is checked.
- **Artifacts.** Every artifact or checkpoint named in `result.json` must be listed in the output manifest. Training checkpoints are installed under `<checkpoint_dir>/<key>/<run_id>/`.
- **Binding.** For Kaggle the key includes account, accelerator, weights dataset, wheel dataset and the internet flag; changing one needs a new authorization and does not reuse earlier results. It does not include the session timeout, the contents of a dataset under the same name, or the worker source version.
- **Late processes.** An outcome is written only while the record still names the same run.
- **Preflight.** `fetch` exits 0 only when a recorded `run_id` matches the report (`run_verified: true`).
- Kaggle records made before this change have a different key and are no longer matched. Before upgrading with a run in flight, check the Kaggle page.

## 17. Model weights dataset (Task 12, 2026-12-07)
**Status: implemented and tested with tiny synthetic files and a mocked Kaggle CLI. NOT run against Kaggle. No weights were downloaded or uploaded, no GPU quota used.** Nothing here shows that inference works.

### 17.1 Architecture
Three datasets stay separate: wheels (`robinlab/af-flux2-wheels`), model weights (`robinlab/af-flux2-klein-4b`) and the per-job dataset (never weights).

| File (`worker/tellpaint_worker/remote/`) | Role |
|---|---|
| `weights/flux2_klein_4b.model.json` | the pin: repository, revision, file list, sizes, upstream hashes. Trust anchor |
| `weights/core.py` | verification and manifest (standard library; used on the host and on the kernel) |
| `weights/prepare.py`, `weights/__main__.py` | local commands; no network, no upload |
| `weights/remote_check.py` | `preflight dataset`: read-only Kaggle calls |

Pin: `black-forest-labs/FLUX.2-klein-4B` at revision `e7b7dc27f91deacad38e78976d1f2b499d76a294`, read from the Hugging Face API on 2026-12-07. Large files carry the upstream sha256; small files the upstream git blob sha1.
The generated `tellpaint-model-manifest.json` records repository, revision, pipeline class, components, and size and sha256 of every file. It has no timestamps or local paths, so the same input gives the same bytes. It is never trusted without the pin.

### 17.2 Required components (20 files, 15,980,151,320 bytes = 14.88 GiB)
| Component | Files | Approx. size |
|---|---|---|
| pipeline | `model_index.json`, `LICENSE.md`, `README.md` | 20 kB |
| `transformer/` (`Flux2Transformer2DModel`) | `config.json`, `diffusion_pytorch_model.safetensors` | 7.22 GiB |
| `text_encoder/` (`Qwen3ForCausalLM`) | `config.json`, `generation_config.json`, 2 shards, shard index | 7.49 GiB |
| `tokenizer/` (`Qwen2TokenizerFast`) | `tokenizer.json`, `tokenizer_config.json`, `vocab.json`, `merges.txt`, `added_tokens.json`, `special_tokens_map.json`, `chat_template.jinja` | 15 MB |
| `vae/` (`AutoencoderKLFlux2`) | `config.json`, `diffusion_pytorch_model.safetensors` | 0.16 GiB |
| `scheduler/` (`FlowMatchEulerDiscreteScheduler`) | `scheduler_config.json` | 486 B |

Left out: the root `flux-2-klein-4b.safetensors` (7.75 GB single-file copy that `from_pretrained` of this folder layout does not use), sample JPGs, `.gitattributes`.
The component classes were compared with `pipeline_flux2_klein.py` of diffusers **v0.43.0** (the locked wheel). diffusers is not installed on the dev machine, so no `from_pretrained` was run; that stays unproven until a real run.

### 17.3 Prepare (you run these; step 2 downloads about 15 GiB)
Disk: about 15 GiB for the download. The upload folder uses hard links when it is on the same drive (no extra space). `kaggle ... -r zip` builds one archive per folder in `%TEMP%`, up to about 7.5 GiB at a time.
```powershell
cd D:\Apps\MyApps\Pendiing\projects\AstroForge\tellpaint-app\worker
# 1. inventory, free space and the download command; local only
python -m tellpaint_worker.remote.weights plan D:\
# 2. your decision: download from Hugging Face (re-run the same command after an interruption)
hf download black-forest-labs/FLUX.2-klein-4B --revision e7b7dc27f91deacad38e78976d1f2b499d76a294 --include "LICENSE.md" --include "README.md" --include "model_index.json" --include "scheduler/*" --include "text_encoder/*" --include "tokenizer/*" --include "transformer/*" --include "vae/*" --local-dir D:\af-flux2-src
# 3. verify every pinned file (hashes about 15 GiB)
python -m tellpaint_worker.remote.weights check-source D:\af-flux2-src
# 4. build the upload folder (new or empty), then verify it
python -m tellpaint_worker.remote.weights dataset D:\af-flux2-src D:\af-flux2-ds --owner robinlab --slug af-flux2-klein-4b --wheels-dataset robinlab/af-flux2-wheels
python -m tellpaint_worker.remote.weights verify D:\af-flux2-ds
```
`check-source` ignores extra files (they are not copied). `verify` is strict: missing, truncated, altered, extra or partial files and a wrong or incomplete manifest all fail. Do not edit files in either folder afterwards (hard links share contents).

### 17.4 Upload (manual; publishes about 15 GiB to your private dataset)
```powershell
$env:TEMP = "D:\af-tmp"; $env:TMP = $env:TEMP; New-Item -ItemType Directory -Force $env:TEMP   # optional: keep archives off C:
kaggle datasets create -p D:\af-flux2-ds -r zip -t
kaggle datasets status robinlab/af-flux2-klein-4b
```
Use the full path of `kaggle.exe` if it is not on PATH (section 15.3). **Never add `--public`.** Then confirm on kaggle.com that the dataset shows *Private*.
Interrupted upload: according to the CLI source, the dataset version is not created if a file fails to upload; run the command again. Whether it resumes or starts over for zipped folders is not verified. If the slug already exists, use `kaggle datasets version -p D:\af-flux2-ds -m "<note>" -r zip -t`.

### 17.5 Configure and validate without a GPU
```powershell
$env:TELLPAINT_KAGGLE_CLI = "<full path of kaggle.exe>"
$env:TELLPAINT_KAGGLE_USERNAME = "robinlab"
$env:TELLPAINT_KAGGLE_WHEELS_DATASET = "robinlab/af-flux2-wheels"
$env:TELLPAINT_KAGGLE_WEIGHTS_DATASET = "robinlab/af-flux2-klein-4b"
python -m tellpaint_worker.remote preflight dataset
python -m tellpaint_worker.remote preflight          # plan: no network
```
`preflight dataset` runs `datasets status`, `datasets metadata`, `datasets files` and downloads only the manifest. It starts no kernel. The checks, outputs and failures are described in section 18.

### 17.6 Content verification on the GPU preflight
`preflight submit --approve-gpu-quota` (section 15; **uses quota**, your separate decision) now hashes every file of the mounted dataset as its last step (`weights_*` checks, report key `model_dataset`). Any failure blocks the result; running out of time gives `incomplete`, never `pass`.
How long hashing 15 GiB from a Kaggle mount takes is unmeasured; it shares the 750 s budget. Inference jobs do not re-hash the dataset, so a dataset version uploaded after a passing preflight is unverified until you run it again.

### 17.7 Licensing and acceptable use (not legal advice)
| Component | Status | Evidence (read 2026-12-07) |
|---|---|---|
| Repository, transformer | Apache-2.0; the model card adds out-of-scope uses and says filters are encouraged for 4B | model card, `LICENSE.md` |
| Text encoder | Shipped in the Apache-2.0 repository without its own licence file. Its config matches `Qwen/Qwen3-4B` in architecture (Apache-2.0). **Weight identity or provenance is not proven** (different sharding) | both repositories |
| Tokenizer | `tokenizer.json`, `vocab.json`, `merges.txt` are byte-identical to `Qwen/Qwen3-4B` (Apache-2.0). Other tokenizer files are covered only by the klein repository licence | upstream hashes |
| VAE | The BFL `flux2` GitHub README says the FLUX.2 autoencoder is Apache-2.0. **Open point:** `vae/config.json` names `black-forest-labs/FLUX.2-dev`, a repository under a non-commercial licence, and the README links the autoencoder there | README, config, Hub metadata |
| Scheduler, pipeline config | covered by the repository licence | repository |

The 9B variant is non-commercial and is rejected by repository id and revision. `LICENSE.md` and `README.md` travel inside the dataset. Have the VAE and text-encoder points reviewed before commercial use or any redistribution.

### 17.8 Not verified until a real upload or run
- Kaggle limits: no official page was read; third-party figures (100 to 200 GB of private storage) leave room for 15 GiB.
- Whether Kaggle unpacks the folder archives into exactly `<folder>/<file>`. Any other layout fails closed in `files_match` or `weights_files_present`.
- The output of `datasets files --csv` (names with folders, sizes in bytes) and the privacy field of `datasets metadata`, both taken from the CLI source, not seen live.
- Hashing time on the kernel, and `from_pretrained` on this snapshot with the locked wheels.

**Verification (2026-12-07):** 275 worker tests (215 before + 60 new), Engine unit tests and 6 Engine end-to-end tests passed; the download command was checked with `hf download --dry-run`.

## 18. Dataset integration and metadata validation (Task 13, 2026-12-07)
**Status: implemented and tested with a mocked Kaggle CLI. The real weights dataset has NOT been validated:** on 2026-12-07 Kaggle answered 403 for `robinlab/af-flux2-klein-4b`, and `kaggle datasets list -m` for the same login showed only `robinlab/af-flux2-wheels`. No GPU job, inference, upload or weight download was run.

### 18.1 Three different things
| | Metadata validation | Content validation | GPU validation |
|---|---|---|---|
| Command | `preflight dataset` | last step of `preflight submit --approve-gpu-quota` | the same run's other checks; inference is separate and not done |
| Runs | on your machine | on the Kaggle kernel | on the Kaggle kernel |
| Proves | access, owner, privacy, names, sizes, manifest agrees with the pin | every file matches the pinned sha256 or git blob sha1 | environment, packages, GPU |
| Does not prove | anything about file contents | that the model loads or generates | that the model loads or generates |
| Quota | none | GPU quota | GPU quota |

`metadata_ok` is never readiness: a file of the right name and size with different bytes passes it. `flux2-klein-4b` stays `validated=False`.

### 18.2 Attachment requirements
- `TELLPAINT_KAGGLE_WEIGHTS_DATASET = "<owner>/<slug>"`, private, not the wheel dataset, and `<owner>` equal to `TELLPAINT_KAGGLE_USERNAME`.
- The kernel attaches it through `dataset_sources`, read-only, with internet off.
- `preflight submit` now runs the metadata validation first when the variable is set. If it fails, nothing is uploaded or started (`started: false`). Without the variable, submit still works as an environment-only run (section 15) and warns.
- `preflight` (plan) still makes no Kaggle call and says the dataset was not checked.
- Inference and training jobs do not run this check.

### 18.3 Required structure
```
tellpaint-model-manifest.json
model_index.json  LICENSE.md  README.md
scheduler/  text_encoder/  tokenizer/  transformer/  vae/     (files as in 17.2)
```
Exactly these 21 files. This is what section 17 builds; **how Kaggle lists it has not been observed** for this dataset. A wrapper folder, lost folders, unextracted archives or any extra file (including an uploaded `dataset-metadata.json`) fail.

A dataset built before the project was renamed holds `astroforge-model-manifest.json`. It is rejected (`legacy_manifest`): rebuild the folder with the current code (17.3 step 4) and upload a new version.

### 18.4 Observed Kaggle responses (CLI 2.2.5, 2026-12-07, on the private wheel dataset)
- `datasets status` prints `ready`.
- `datasets files --csv` prints `name,size,creationDate`, size in bytes; with more pages, a `Next Page Token = ...` line comes first.
- `datasets metadata` writes `{"info": {"datasetSlug", "ownerUser", "isPrivate", ...}}`.
- A dataset that does not exist gives **403 Forbidden**, not 404, so "missing" and "not shared with you" cannot be told apart.

Not observed: names with folders in the file list, and the single-file manifest download.

### 18.5 Checks
All are required. A failed check carries `code` and `hint`. `config` and `access` failures skip the rest, as does an unreadable `file_list`.

| Check | Codes |
|---|---|
| `config` | `not_configured`, `invalid_reference`, `no_account`, `wrong_owner` |
| `access` | `not_found_or_forbidden`, `auth_failed`, `rate_limited`, `timeout`, `cli_error`, `not_ready` |
| `identity` | `identity_mismatch`, `metadata_unavailable` (or the call's own error code) |
| `private` | `public_dataset`, `privacy_unknown` (or the call's own error code) |
| `file_list` | `listing_unreadable`, `listing_paginated`, `duplicate_files` |
| `structure` | `bad_structure` |
| `manifest` | `manifest_missing`, `legacy_manifest`, `manifest_malformed`, `manifest_mismatch` |
| `files_match` | `files_mismatch` |
| `adapter_compatibility` | `adapter_incompatible` |

Changed from section 17: unknown privacy now fails (it was a non-blocking `SKIP`), and the manifest must match the pin in every field (extra or repeated keys, component totals).

**Limit of the manifest check:** the pin has an upstream sha256 only for the 5 large files. For the other 15 the manifest's sha256 cannot be checked from metadata; the kernel checks those files against the pinned git blob sha1 and the manifest.

### 18.6 Expected output
Success (exit 0), shortened; the values are from the mocked tests, not from Kaggle:
```json
{"result": "metadata_ok", "metadata_valid": true, "dataset": "robinlab/af-flux2-klein-4b",
 "checks": [{"id": "private", "status": "PASS", "required": true, "detail": "dataset is private"}],
 "blockers": [], "content_validation": "not_performed", "content_verified": false,
 "model_ready": false, "gpu_job_started": false}
```
Failure (exit 1), shortened from the real run of 2026-12-07:
```json
{"result": "failed", "metadata_valid": false,
 "checks": [{"id": "access", "status": "FAIL", "code": "not_found_or_forbidden",
             "hint": "... run `kaggle datasets list -m` and compare the owner/slug, and check the upload finished"}],
 "content_validation": "not_performed", "model_ready": false, "gpu_job_started": false}
```

### 18.7 Common failures
| Symptom | Action |
|---|---|
| `not_found_or_forbidden` | check the dataset page and `kaggle datasets list -m`; the upload may not have completed, or the slug or account differs |
| `not_ready` | wait for Kaggle to finish processing |
| `public_dataset` | make it private |
| `legacy_manifest`, `bad_structure`, `manifest_*`, `files_mismatch` | rebuild (17.3 step 4) and upload a new version |
| `timeout`, `cli_error`, `rate_limited` | run again; nothing was started |

**Verification:** 332 worker tests (275 before + 57 new), Engine unit tests and 6 Engine end-to-end tests passed.

## 19. GPU environment and model integrity validation (Task 14, 2026-12-08)
**Status: two Kaggle runs. The first got a CPU machine (19.8). The second ran on 2 x Tesla T4 (19.9): script execution and dataset integrity passed, environment compatibility passed with one warning (bf16 emulated on T4). Inference readiness is not established and no model was loaded. GPU quota used: 0.05 h.**

### 19.1 Four separate milestones
| Report key (`milestones`) | `passed` means | Does not mean |
|---|---|---|
| `script_execution` | every section ran to the end inside the time budget | that any check succeeded |
| `dataset_integrity` | all 20 files match the pinned size and sha256 and the manifest; nothing missing, extra or duplicated | that the model loads |
| `environment_compatibility` | environment, GPU, offline dependencies and loading prerequisites passed (`warning`: with warnings) | that the pipeline fits in memory in practice |
| `inference_readiness` | never: always `not_performed` | |

Check and group statuses are `passed`, `failed`, `warning`, `not_performed`. `model_ready`, `inference_run` and `weights_loaded` are always `false`.

### 19.2 Files (`worker/tellpaint_worker/remote/`)
| File | Role |
|---|---|
| `validation.py` | the script that runs on the kernel: order, time budget, logging, reports, exit codes |
| `validation_runtime.py` | environment, GPU and dependency version checks |
| `validation_dataset.py` | locate the dataset, hash every file |
| `validation_prereq.py` | component paths and configs, precision, memory estimate |
| `validation_report.py` | statuses, check list, milestones, text report |
| `validation_cli.py` | host commands `validate plan|submit|status|wait|fetch` |

Reused: the preflight's probes and offline install, the pin and manifest checks (sections 17, 18), the locked wheel verification (section 12), the job ledger and reconciliation (section 14) and the Kaggle upload and push path.
`preflight` stays as it is; it is shorter and also works without a weights dataset. `validate` needs both datasets.

**Pin change:** every one of the 20 files now has a `sha256` in `flux2_klein_4b.model.json`. The 15 new values were computed from a local copy only after each file matched the upstream size and git blob sha1. So `preflight dataset` now checks all manifest hashes, and the limit noted in 18.5 no longer applies.

### 19.3 Run it
Set the variables of 17.5 (username, wheel dataset, weights dataset, CLI path), then from `worker/`:
```powershell
python -m tellpaint_worker.remote validate plan                               # no Kaggle call, no quota
python -m tellpaint_worker.remote validate submit --approve-gpu-quota         # USES GPU QUOTA, one run
python -m tellpaint_worker.remote validate wait                               # bounded polling, starts nothing
python -m tellpaint_worker.remote validate fetch --out "$env:TEMP\af-validation-report"
```
- `submit` first runs the metadata check of section 18 (read-only); if it fails nothing is uploaded or started.
- Options: `--timeout-s` (validator budget, 60..3600, default 1500; the Kaggle session is capped 300 s above it), `--wait-s` (default 1800).
- The kernel is private, GPU, internet off, and runs the script automatically. Datasets: the per-run source dataset `<you>/af-validation`, the weights and the wheels.
- Nothing is retried automatically. An unknown outcome gives `reconciliation_required` (15.8, with key `validation`).

Directly on any machine, without Kaggle:
```powershell
python -m tellpaint_worker.remote.validation <out-dir> <site-dir> --root <folder holding the datasets>
```

### 19.4 Outputs, exit codes
`validation_report.json`, `validation_report.txt`, `validation.log` (timestamped), `status.json`, `manifest.json`; `fetch` also keeps the Kaggle log as `kaggle-*.log` when the CLI saves one.

| Validator exit code | Meaning |
|---|---|
| 0 | no critical failure (may carry warnings) |
| 1 | a critical check failed |
| 2 | bad arguments, or the validator crashed |
| 3 | incomplete: time budget exhausted without a failure |

The kernel wrapper ends successfully whenever a status was written, so Kaggle keeps the outputs: **a `complete` kernel does not mean validation passed.** Use `validate fetch`: it exits 0 only if the run id matches, the checksums hold, the report is complete with exit code 0, and **every reported hash and size matches the pin on your machine** (`host_hash_verification`).
The report is rewritten during the run; if Kaggle stops the session, unfinished checks read `not_performed`. Whether Kaggle keeps outputs of a killed session is not verified.

### 19.5 Limits and assumptions
- Memory estimate: weights from the safetensors headers cast to 16 bit, largest component + 2 GiB on the GPU, all components + 4 GiB in RAM. For this snapshot: about 9.5 GiB VRAM and 18.9 GiB RAM. **An estimate, not a measurement.** The configured thresholds (12 GiB VRAM, 24 GiB RAM) are also assumptions.
- On a T4, bf16 is emulated, so `precision` is expected to be a `warning`.
- Only the tokenizer and scheduler are instantiated. No transformer, text encoder or VAE is loaded, so `from_pretrained` of the pipeline is still untested.
- Duplicate detection covers equal content among the model files, copies of a model file, case-variant names and a second mounted dataset.
- Dataset hashing time on a Kaggle mount is unmeasured (about 30 s locally from a warm disk, which says nothing about Kaggle).

### 19.6 Verification (2026-12-08)
- 408 worker tests passed (re-run after the first Kaggle run). Engine tests were not run: no Engine file changed.
- Real local run on the prepared folder: `dataset_integrity: passed` (20/20), `environment_compatibility: failed` (no GPU, no wheel dataset), `inference_readiness: not_performed`, exit code 1. Trimmed report: `docs/validation_report.example.json`.
- Kaggle: one CPU-only run (19.8). Not run: the CUDA library, package and tokenizer/scheduler probes on a GPU image.

### 19.7 Remaining blockers
1. The first run got a CPU machine and its cause is unknown (19.8); the second got GPUs (19.9). What differed is not known. Any further run needs your explicit approval (19.3).
2. First submit of a new kernel name (2026-12-08, CLI 2.2.5): refused with `Permission 'kernels.get' was denied`, then a second attempt got `409 Conflict` (likely cause, not proven: kernel and dataset had the same slug). Both are fixed in code, and the third submit was accepted.
3. Measured in 19.9. Still unmeasured: loading the pipeline and real VRAM and RAM use during inference (the 9.5 GiB / 18.9 GiB figures are estimates).
4. After validation: the first inference run remains a separate approval; `flux2-klein-4b` stays `validated=False`.
5. Licensing points of 17.7 are still open for commercial use.

### 19.8 First Kaggle run (2026-12-08): no GPU assigned
Run `71c00da7e106`, private kernel `<you>/af-validation-run`, state `complete`, started 16:45:03 UTC, validator duration 210 s.
Report folder on the submitting machine: `~/.tellpaint/reports/validation-71c00da7e106` (not in the repository).

| Milestone | Result |
|---|---|
| `script_execution` | `passed` |
| `dataset_integrity` | `passed` (20/20 sha256) |
| `environment_compatibility` | `failed` |
| `inference_readiness` | `not_performed` |

- Host-side hash check, repeated from the saved report: 20/20 match the local pin, same model and revision, output checksums hold. The run is not accepted (exit code 1).
- Measured in that CPU session only: Python 3.13.18, glibc 2.39, 4 CPUs, 31.3 GiB RAM, torch `2.11.0+cpu` (no CUDA), no `libcuda.so.1`. Offline install and imports passed against the CPU torch.
- GPU quota afterwards: 0.00 h used of 30 h.

**Why no GPU: unknown.** Checked without submitting anything:
- Our metadata asks for `enable_gpu: true` and `machine_shape: NvidiaTeslaT4`.
- CLI 2.2.5 (`kaggle_api_extended.py`, `kernels_push`) sends both. `--accelerator` only overrides the same `machine_shape` field, so adding it would send an identical request.
- `kernels pull -m` shows Kaggle stored both, but with the CPU image `gcr.io/kaggle-images/python@sha256:7de5e149...`.
- Kaggle's [metadata](https://github.com/Kaggle/kaggle-cli/blob/main/docs/kernels_metadata.md) and [command](https://github.com/Kaggle/kaggle-cli/blob/main/docs/kernels.md) documents name `NvidiaTeslaT4` for GPU T4 x2, as does a Kaggle reply in [issue 1196](https://github.com/Kaggle/kaggle-cli/issues/1196). No official page found that explains a CPU fallback.
- The quota API reports `has_ever_run: true` for GPU (some GPU session has been started on this account at some time) and nothing used or reserved this week.

So no code change was made for this. Possible explanations, none confirmed:
1. The account was not eligible for GPU at the time of the push. One [third-party report](https://github.com/data2dev/batteryCT_inspector/pull/13) says unverified accounts are run on CPU without a message. The account owner says it is phone verified and T4 x2 is selectable on kaggle.com; when it was verified is not recorded.
2. A temporary or account-specific server-side decision (capacity or restriction).

Ways to learn more, both yours to decide: one more approved `validate submit` (a GPU would mean the condition has passed, without naming it; another CPU session would mean it persists), or ask Kaggle support, quoting the stored metadata and image above. A CPU session uses no GPU quota, and the validator fails it rather than falling back.

### 19.9 Second Kaggle run (2026-12-08/09): ran on GPU
Run `c095886348a1`, same kernel and metadata as 19.8, session cap 1800 s. It stayed `queued` for about 3 hours, then ran: started 21:32:19 UTC on 2026-12-08, validator duration 172 s, kernel `complete`. Reports: `~/.tellpaint/reports/validation-fetch-*` (three downloads of the same run, identical results).

| Milestone | Result |
|---|---|
| `script_execution` | `passed` |
| `dataset_integrity` | `passed` (20/20 sha256) |
| `environment_compatibility` | `warning` (0 blockers, 1 warning) |
| `inference_readiness` | `not_performed` |

- Host-side hash check, repeated on this machine from the downloaded report: 20/20 match the local pin, same model and revision, checksums hold, report complete, exit code 0.
- GPU: 2 x Tesla T4, 14.56 GiB each (14.46 free); torch `2.11.0+cu130` (CUDA 13.0, supports sm_75); libcuda loads, cuDNN 92700. Accelerator requested `NvidiaTeslaT4`, got Tesla T4.
- Environment: Python 3.13.16, Linux glibc 2.39, 4 CPUs, 31.3 GiB RAM (30.2 available).
- Offline install: 31 wheels installed, 13 already in the image; wheel lock holds; 44 locked packages and torch as required; `Flux2KleinPipeline` imports with `HF_HUB_OFFLINE=1`. Tokenizer and scheduler load offline.
- Warning: `precision`: bfloat16 tensor op works on `cuda:0`, but bf16 is emulated on a T4.
- Memory estimate (estimate, not a measurement): about 9.5 GiB VRAM of 14.46 free, about 18.9 GiB RAM of 30.2 available.
- GPU quota: 0.05 h used (30 h weekly total).

**What this does not show:** the model was never loaded and nothing was generated, so inference readiness is unknown and `flux2-klein-4b` stays `validated=False`. It is not a production-readiness claim.
**The earlier CPU run (19.8):** the cause is still not identified. The only change we know of is the time between runs; the account's phone verification date is not recorded.

## 20. Model load test (Task 15, 2026-12-09)
**Status: implemented and tested with mocks only. NOT run on Kaggle. No GPU quota used. No model weights loaded. No inference performed. No image generated.** A successful load would not establish that image generation works.

Scope of the four stages, kept separate:
1. Dataset integrity validation: Task 14 (section 17), reused unchanged via `core.validate_dataset`.
2. Environment compatibility: Task 14 (`preflight dataset`, section 17.5); Task 15 adds an offline dependency check (`find_spec` plus installed `diffusers` version, minimum 0.37).
3. Actual model loading: Task 15 (this section). Not yet executed.
4. Inference readiness: **not established**.

### 20.1 Existing loading path (inspected before changes)
- `worker/tellpaint_worker/backends/flux2_klein.py`: `Flux2KleinBackend._load()` calls `Flux2KleinPipeline.from_pretrained(<local dir>, torch_dtype=..., local_files_only=True)` then `enable_model_cpu_offload()`. Offline is forced via `HF_HUB_OFFLINE=1`. No fallback model.
- **Compatibility concern found:** the production dtype is chosen automatically: bfloat16 when `torch.cuda.is_bf16_supported()` returns true, else float16. On a Tesla T4 (compute capability 7.5) this check may return true (torch's default counts emulation), so the production path could pick bf16 silently. The task forbids that. Not verified here (torch is not installed on this machine).
- Change made: `Flux2KleinBackend(dtype=None|"float16"|"bfloat16")`. Default `None` keeps the existing auto-selection, so production behaviour is unchanged. `"float16"` forces fp16 with no fallback.
- Attention backend: not configured by the adapter (diffusers default). Not measured.
- Offload: `enable_model_cpu_offload()` (the existing strategy; no multi-GPU placement).

### 20.2 Files
| File | Role |
|---|---|
| `worker/tellpaint_worker/backends/flux2_klein.py` | optional explicit `dtype` (default unchanged) |
| `worker/tellpaint_worker/remote/weights/load_test.py` | Task 15 runner: gate, dependency and precision checks, load, measure, unload, reports |
| `worker/tellpaint_worker/remote/weights/__main__.py` | new subcommand `loadtest DIR [--out OUT] [--approve-gpu-quota]` |
| `worker/tests/test_flux2_load_test.py` | 16 mocked tests (see 20.5) |

Pins, expected hashes and the manifest were **not** modified. No Kaggle dataset was changed.

### 20.3 Commands
Safe, local, no GPU (writes a `blocked` report):
```powershell
cd tellpaint-app\worker
python -m tellpaint_worker.remote.weights loadtest D:\af-flux2-ds --out D:\af-task15
```
The `--approve-gpu-quota` flag is the only authorization for the GPU step. **No Kaggle kernel wrapper for this test exists yet.** The in-process run requires CUDA on the machine where the command runs. Submitting it to a Kaggle GPU session is not implemented, so no submit command is given here.

### 20.4 Reports
`model_load_report.json` and `model_load_report.txt` (the TXT states that inference was not performed and no image was generated). Keys: `task`, `model_id`, `model_revision`, `dataset_id`, `dataset_integrity`, `environment`, `gpu`, `precision`, `offload_strategy`, `dependency_status`, `authorization`, `pipeline_initialization`, `model_weights_loaded`, `component_status`, `load_duration_seconds`, `gpu_memory`, `system_memory`, `cleanup_status`, `inference_performed`, `image_generated`, `overall_status`, `blockers`, `warnings`. Statuses: `passed`, `failed`, `blocked`, `not_performed`, `measured`.

Measured versus estimated: durations come from `time.perf_counter`; memory from `torch.cuda.memory_*`; system RAM only if `psutil` is installed (it is not a dependency; otherwise `null`). Nothing is estimated.

### 20.5 Tests (mocked; no GPU, no torch, no weights, no network)
Covered: valid dataset and successful load; invalid manifest or hash mismatch (no load attempted); missing components; missing offline dependency; old diffusers; unsupported FP16 (no alternative tried); bf16 request refused; adapter forced fp16 without bf16 fallback; GPU unavailable; insufficient memory during load; pipeline initialization failure; partial component failure; cleanup failure reported; authorization gate blocking GPU without approval; CLI without the flag writing a blocked report.

Results (2026-12-09, Windows dev machine, Python 3.13, no GPU): worker suite **291 passed** (275 before + 16 new). Engine suites were not run; this change does not touch the Engine.

### 20.6 Precision findings
- FP16 is accepted explicitly by the adapter. Not measured on a T4.
- Per-component dtype is recorded by the test (`component_status[*].dtype`) on a real run. Not yet recorded.
- If FP16 fails, the test reports the error and stops. It does not try bf16 or fp32.

### 20.7 Remaining blockers before a GPU run
1. Kaggle kernel wrapper for the load test is not written (the existing preflight provider template is the model to follow).
2. The task text cites `section 19.9`, which does not exist in any project document (this file ends at section 17; no file has a section 19). The nearest existing material is section 17 (Task 12 weights dataset, with the validation rules in 17.5 and 17.6) and section 13 (Task 08 preflight). No replacement section was invented; please confirm the intended reference.
3. Dataset `robinlab/af-flux2-klein-4b` is not validated against the Kaggle mount on this machine (no weights downloaded, by design).
4. `diffusers` 0.37+ and CUDA are not installed locally; the real `from_pretrained` path is unproven.
5. T4 bf16 detection behaviour is unverified; the explicit fp16 option avoids depending on it.
6. VAE and text-encoder licence points (section 17.7) remain open.

### 20.8 Authorization
No Kaggle GPU job was submitted. Waiting for explicit approval before any GPU quota is used.

### 20.9 Follow-up verification (2026-12-09, after dataset privacy was confirmed as Private)
- **Paginated listing (Kaggle CLI 2.2.5, `--page-size 200`):** 21 entries, no further page. The 20 pinned files are all present; the only extra entry is `tellpaint-model-manifest.json` (3,982 bytes).
- **Sizes:** every pinned file matches its pinned size exactly. VAE weights `vae/diffusion_pytorch_model.safetensors` = 168,120,878 bytes (pinned 168,120,878).
- **Size discrepancy explained:** the listing total is 15,980,155,302 bytes = pinned total 15,980,151,320 + manifest 3,982. The earlier `datasets list` figure (about 12.7 GB) is a different size measure from the platform and is not used here.
- **Hashes: NOT verified locally.** Verifying SHA-256 needs the weights downloaded, which was out of scope. The GPU-side hash check (section 17.6) is the first real hash verification.
- **Kaggle kernel wrapper (implemented, not submitted):** `KaggleProvider.submit_loadtest` in `worker/tellpaint_worker/remote/providers/kaggle.py`, using `LOADTEST_KEY = "loadtest"` and `LOADTEST_TIMEOUT_S = 1800`. It mirrors the preflight path: reattach if a run is live, require a one-time `loadtest` grant, upload the code bundle, then push. The kernel script only locates the weights mount and runs `weights loadtest`. It sets `HF_HUB_OFFLINE` and `TRANSFORMERS_OFFLINE`, has no internet, and contains no credentials. It does not install packages or download anything.
- **Tests:** `worker/tests/test_remote_loadtest_submit.py` (7 tests): no grant means no push; a missing weights setting fails before a grant is spent; the approved kernel is private, offline, GPU-enabled and time-capped; grants are single-use; a live run is reattached; a preflight grant does not authorise the load test; the kernel script has no credentials, compiles, and contains no install or download. Read-only status calls are allowed, as in preflight.
- **Suites:** worker suite **299 passed**. The focused Task 15 and preflight suites pass.

### 20.10 Remaining blockers before a GPU run
1. The `loadtest` submit is not yet wired into the CLI (`--submit`), so it cannot be run from the command line yet.
2. The kernel image's `diffusers` version is unknown. The offline wheels dataset is attached when configured, but the load test does not install from it. The dependency check will fail the run cleanly if the version is too old.
3. Hash verification happens only on the kernel (section 17.6) and has not been run.
4. Load time, peak memory and the T4 bf16 behaviour are unmeasured.
5. The `section 19.9` reference is still unresolved; see item 2 above.

### 20.11 Submission command, quota and risks (not run)
Wired in `worker/tellpaint_worker/remote/loadtest_cli.py` and dispatched from `python -m tellpaint_worker.remote loadtest`. The submit requires BOTH the `--approve-gpu-quota` flag AND a fresh single-use grant created by `authorize`. Without either, it refuses with zero Kaggle calls.

Step 1 (creates the one-hour grant; uses no quota):
```powershell
cd tellpaint-app\worker
python -m tellpaint_worker.remote authorize loadtest --state-dir $env:USERPROFILE\.tellpaint\remote --approve-gpu-quota
```
Step 2 (the one GPU submission; consumes the grant):
```powershell
python -m tellpaint_worker.remote loadtest submit --state-dir $env:USERPROFILE\.tellpaint\remote --approve-gpu-quota
```
Before step 2, set the configuration: `TELLPAINT_KAGGLE_USERNAME=robinlab`, `TELLPAINT_KAGGLE_WEIGHTS_DATASET=robinlab/af-flux2-klein-4b`, `TELLPAINT_KAGGLE_WHEELS_DATASET=robinlab/af-flux2-wheels`, and `TELLPAINT_KAGGLE_CLI` if `kaggle` is not on PATH. Check status with `python -m tellpaint_worker.remote loadtest status --state-dir ...` (read-only).

**Expected quota:** one kernel, one GPU, capped at `LOADTEST_TIMEOUT_S` = 1800 s (30 min). The real usage is unmeasured; the kernel may stop earlier. Kaggle's weekly GPU allowance is not read by the CLI, so the remaining quota is not known.

**Risks:**
1. The 15 GiB hash check runs at the start of the kernel and shares the 30-minute cap. It may use most of the session, leaving the load step incomplete (the run then reports `failed`, not a pass). Hashing time is unmeasured.
2. The kernel uses the image's `diffusers`. The wheels dataset is attached but not installed by this kernel, so an old or missing `diffusers` fails the dependency check (no install is attempted).
3. The offline environment is set, but the weights are read from the mount, so an incomplete dataset version fails closed.
4. Dataset version: a later re-upload of the weights dataset is not covered by the earlier check.
5. Authorization: the grant file lives in the state directory. A consumed grant is gone even if the push fails, so a retry needs a new `authorize`.
6. The load test runs on a T4 only if Kaggle assigns one; the kernel records the GPU it gets.

Status after this change: 310 worker tests pass. The Engine end-to-end tests (`tests/test_e2e_engine.py`) skip because no engine binary is built here, so they did not run.

### 20.12 Resource assessment before GPU execution (2026-12-09, no GPU run)
**No measurement in this section comes from a GPU run.** Nothing here consumed quota.

**Source of each figure**
| Figure | Source | Status |
|---|---|---|
| ~29 GB system RAM available | your Task 14 note | not in the repo; unverified here |
| 14.56 GiB VRAM per Tesla T4 | your Task 14 note | not in the repo; unverified here |
| 2 x Tesla T4 | your note ("previously observed") | not in the repo; actual allocation of the run is unknown |
| ~20.9 GiB RAM needed, ~9.5 GiB VRAM needed | your note (estimate) | not in the repo; treated as an estimate |
| 20 files, ~15.98 GB | Kaggle listing of `robinlab/af-flux2-klein-4b` (2026-12-09) | verified (sizes) |
| Repo thresholds: 12 GiB VRAM, 24 GiB RAM | `config.py` defaults | configured thresholds, not measurements |

**Resource verdict (on paper, not measured):** RAM and VRAM are **not classified as shortages**. The stated RAM (~29 GB) is above the stated estimate (~20.9 GiB). Per T4, the stated VRAM (14.56 GiB) is above the stated estimate (~9.5 GiB). Two GPUs do not pool VRAM: the existing offload path (`enable_model_cpu_offload`) places modules on one device (cuda:0), so only one card's memory is used. This is a design fact, not a blocker.

**Dependency compatibility (read from the wheelhouse listing, not installed)**
- `robinlab/af-flux2-wheels` is `ready`, contains `wheelhouse-manifest.json` and 44 wheels.
- `diffusers` 0.43.0 (adapter needs >= 0.37), `transformers` 5.26.0, `accelerate` 1.16.0, `safetensors` 0.8.0, `huggingface_hub` 2.6.0, `numpy` 2.5.5, `pillow` 13.0.0. All cp313 or pure Python; Kaggle's image Python version is not recorded in the repo.
- **torch is not in the wheelhouse.** It must come from the Kaggle image. Its version and CUDA build are unknown until the kernel runs (`check_provided` in `kernel_setup` checks it).
- The kernel installs only with `pip --no-index` from the wheelhouse (the same offline helper the inference kernel uses). A failed install does not abort the run: the load test records the missing package in its report.

**FP16**
- The adapter accepts `dtype="float16"` explicitly and never falls back to bf16. Not measured on a T4. Per the earlier note (section 13), the default production path may pick bf16 via emulation; the load test does not use the default.

**Dataset integrity**
- All 20 pinned files present and sizes match (verified from the Kaggle listing on 2026-12-09). Extra file: the manifest only.
- **SHA-256 hashes are not verified yet.** They are checked on the kernel by `validate_dataset`. No earlier hash result is reused (`reused_from_earlier_run: false`), because nothing in the repo proves identity, provenance and freshness of a prior check.

**Timing (unmeasured)**
- Hashing duration: unmeasured. The report now records `validation_seconds` for it.
- Model-load duration: unmeasured. There is no timeout inside `from_pretrained`; the only cap is the kernel session of **1800 s**, which must cover install, hashing and loading together.
- Reports are checkpointed after each stage (integrity, dependencies, GPU, before load) and on any unexpected exception, so a kill mid-load still leaves the stages reached.

**Genuine blockers:** none confirmed. Open risks (unmeasured, not failures): (1) hashing plus loading may exceed the 1800 s cap, in which case the report ends at the last checkpoint; (2) the Kaggle image's torch version may not match the wheelhouse; (3) the actual GPU type is not known until the kernel runs.

**Ready for authorization:** yes, once you approve. Command (from 20.11) and the two-step grant are unchanged. Nothing has been submitted.
