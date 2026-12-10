# FLUX.2 [klein] 4B: real-inference readiness audit (Task 03)

Date: 2026-12-06. No weights downloaded, no inference run, `validated=False` unchanged, TellPaint-REA untouched, nothing committed.

**Verdict: NOT READY on this machine. The adapter is sound on paper but needs a CUDA machine. The only code and config changes are minor (section 5).**

## 1. Verified facts and sources
| Fact | Evidence | Source |
|---|---|---|
| Repo `black-forest-labs/FLUX.2-klein-4B`, not shown as gated | Model card fetched; no access-request notice | https://huggingface.co/black-forest-labs/FLUX.2-klein-4B |
| Architecture: 4B rectified-flow transformer `Flux2Transformer2DModel`; text encoder `Qwen3ForCausalLM`; VAE `AutoencoderKLFlux2`; scheduler `FlowMatchEulerDiscreteScheduler`; `_class_name: Flux2KleinPipeline`; `is_distilled: true`; saved with diffusers `0.37.0.dev0` | Full `model_index.json` | `.../raw/main/model_index.json` |
| Official snippet: `Flux2KleinPipeline.from_pretrained(..., torch_dtype=bfloat16)`, `enable_model_cpu_offload()`, `guidance_scale=1.0`, `num_inference_steps=4`, 1024x1024, `generator=torch.Generator(device).manual_seed(0)` | Model card, "Using with Diffusers" | model card |
| Model card says "as little as 13GB VRAM", "NVIDIA RTX 3090/4070 and above" | Model card | model card |
| Pipeline `__call__` args used by the adapter all exist: `prompt, height, width, num_inference_steps, guidance_scale, num_images_per_prompt, generator, output_type, callback_on_step_end` (also `max_sequence_length=512`) | Context7 `/huggingface/diffusers` and `main` source | `src/diffusers/pipelines/flux2/pipeline_flux2_klein.py` |
| Callback contract `(pipe, step, timestep, kwargs)`, default tensor input `latents`; returned dict is read back via `.pop("latents")` | Source lines ~884-897 | same |
| Distilled guidance: `check_inputs` warns "Guidance scale ... is ignored for step-wise distilled models" when `guidance_scale > 1`; CFG is on only if `guidance_scale > 1 and not is_distilled` | Source `check_inputs`, `do_classifier_free_guidance` | same |
| Dimensions: multiple of `vae_scale_factor*2` (16 with 8x VAE). Otherwise only a warning and a resize | Source `check_inputs` | same |
| `Flux2KleinPipeline` exists in diffusers tag v0.37.0 (HTTP 200) and not in v0.36.0 (HTTP 404). **Minimum diffusers is 0.37.0.** | Raw GitHub at both tags | github.com/huggingface/diffusers |
| Weight sizes: transformer 7.219 GiB, text_encoder 4.626+2.866 = 7.49 GiB, VAE 0.157 GiB. **Components total about 14.9 GiB in bf16.** The repo is 23.7 GB because it also holds a duplicate 7.75 GB root `flux-2-klein-4b.safetensors` and sample JPGs | HF tree API and listing | `/api/models/.../tree/main/<folder>` |

## 2. Licensing
- The model card header says `apache-2.0`. Repo `LICENSE.md` is the unmodified Apache-2.0 text (9.58 kB), with no extra field-of-use terms.
- The model card has separate out-of-scope/acceptable-use terms (illegal use, CSAM, deceptive/harmful content, harassment, NCII, PII harm). It says filters are "encouraged" for the 4B model. These are policy text, not licence conditions. TellPaint should surface them to users.
- The 9B klein variant is non-commercial. **Never substitute it for 4B.** The adapter pins `REPO_ID` to 4B.
- **Not verified:** whether the Qwen3 text encoder carries its own licence file. The repo ships it under the repo-level Apache-2.0 only. Check `text_encoder/config.json` and upstream Qwen3 terms before any redistribution of bundled weights.
- Assessment: **compatible with the project's ADR-006 claim (Apache-2.0)**, now read from the primary source. This closes the "official LICENSE.md not read directly" gap in `RESEARCH_RETRIEVAL.md`.

## 3. Dependency compatibility
| Item | Finding |
|---|---|
| diffusers | PyPI latest is 0.43.0 (needs Python >=3.11, `huggingface-hub>=1.32`, `torch>=2.6`). **Floor is 0.37.0.** The model card says install from git main, but released versions >=0.37.0 contain the class. |
| torch | `>=2.6` per diffusers 0.43. PyPI latest is 2.15.0. Windows cp313 CUDA wheels for **2.13.0 exist for cu126 and cu130**. A cu128 wheel was not found at 2.13.0, so use cu126 or cu130, chosen by driver. |
| transformers | 5.26.0 installed here; `Qwen3ForCausalLM` imports. Lower bound not verified. |
| accelerate | Needed by `enable_model_cpu_offload`. The adapter's `available()` already requires it. Currently **not installed**. |
| Installed here | torch **2.13.0+cpu** (`cuda=None`, `is_available()=False`), transformers 5.26.0, huggingface-hub 2.6.0, safetensors 0.8.0. **diffusers and accelerate are missing.** Python 3.13.15. |
| Doc drift | Resolved 2026-12-09: `docs/BUILD.md` now states that a CPU-only torch 2.13.0+cpu is present. The earlier "torch NOT installed" statement is removed. |

I did not run `pip install` of diffusers/accelerate. Note that `pip install` of a CUDA torch would be a multi-GB download.

## 4. Hardware assessment (measured here, nothing downloaded)
| Item | Value |
|---|---|
| GPU | Intel UHD Graphics only (about 2 GB shared). **No NVIDIA GPU, `nvidia-smi` not found.** |
| CPU / RAM | i5-12450H, 15.7 GB RAM |
| torch | CPU build, so CUDA is unavailable regardless of driver |

**Compatibility: this machine cannot run the test.** The adapter's `available()` correctly refuses with "no CUDA GPU".

Memory estimate (derived from file sizes, not measured):
- bf16 weights total about 14.9 GiB. With `enable_model_cpu_offload()` whole sub-models move to the GPU one at a time. The GPU peak is therefore roughly max(transformer 7.2, text encoder 7.5) GiB plus activations and VAE decode at 1024², so **I expect about 9-11 GiB**. This is a lower-bound estimate. The vendor figure is 13 GB, and **I make no claim that smaller cards work until measured**.
- Offload keeps the inactive weights in **system RAM**. About 15 GiB of weights against this PC's 15.7 GB RAM would swap or fail even if a GPU were present. The test host needs **>= 24 GB RAM, 32 GB preferred**.
- Offload limits: needs `accelerate`. Whole-model granularity, so a single component bigger than free VRAM still OOMs. It is slower from PCIe transfers, and the cold run includes load plus transfer. `sequential` offload is lower VRAM but much slower, and the adapter does not use it. Windows pinned-memory behaviour is unmeasured.
- `torch.cuda.is_bf16_supported()` defaults to `including_emulation=True`. On a pre-Ampere GPU it may report bf16 as supported while it is emulated and slow. If so, select dtype by compute capability (>= 8.0) when validating on older cards. I did **not** change this: it would break the mocked `FakeCuda` and is a hardware-dependent judgement.

## 5. Adapter and script corrections (minimal, all tests pass: 47/47)
1. `flux2_klein.py`: the `DEFAULT_STEPS` and `DEFAULT_GUIDANCE` comments said "unverified". They are now sourced to the model card and the diffusers source (values unchanged).
2. `flux2_klein.py`: `license` string now records that the Apache-2.0 licence was verified.
3. `flux2_klein.py`: result meta gains `guidance_ignored` (true if guidance > 1.0). The distilled pipeline silently ignores such values, so recorded metadata no longer misleads.
4. `pyproject.toml`: `flux2` extra pinned to `torch>=2.6`, `diffusers>=0.37.0` (class does not exist before 0.37).
5. `scripts/validate_flux2.py`: now also records CUDA version, diffusers/transformers/accelerate versions, dtype, guidance, model dir, and progress-event count vs expected (4 x (runs+1)). These are needed to reproduce and to prove the callback works.

Reviewed and found correct, so no change: the cancellation callback path, local-only loading with `HF_HUB_OFFLINE`, the `refs/main` snapshot logic, OOM handling, the dimension rules (16-multiple, matching the pipeline), the `Generator("cpu")` seed, the bf16 default, and the CPU-offload call. Remaining script limits: peak VRAM counts only PyTorch allocations; it does not record host RAM or PNG fidelity (manual inspection is stated).

Not changed on purpose: ADR-007 text and `validated=False`. The ADR remains true, since nothing has run on hardware.

## 6. Remaining blockers
1. No CUDA GPU. The torch here is CPU-only, and the GPU is Intel UHD.
2. System RAM (15.7 GB) is below the roughly 15 GiB of weights plus offload overhead.
3. diffusers and accelerate not installed; the weights are not on disk (about 15 GiB needed, by policy not auto-downloaded).
4. Unmeasured: actual peak VRAM, latency, output quality, and bf16 behaviour on the target GPU.
5. Qwen3 text-encoder licence not separately confirmed.
6. The model card says to install diffusers from git. Confirm that a released >=0.37.0 loads this snapshot (the `0.37.0.dev0` config suggests yes; not tested).

## 7. Procedure for the real-inference test (on a suitable machine)
1. **Host:** NVIDIA GPU with >= 16 GB VRAM preferred (>= 12 GB is the minimum worth attempting; 13 GB per vendor), >= 32 GB RAM, about 40 GB free disk, current driver.
2. **Env:** fresh venv, Python 3.11-3.13. Install a CUDA torch (`--index-url https://download.pytorch.org/whl/cu126` or `cu130`, matching the driver), then `pip install "./worker[flux2]"`. Record `pip freeze`.
3. **Check without weights:** `python -c "import torch;print(torch.cuda.is_available(), torch.version.cuda, torch.cuda.get_device_name(0), torch.cuda.mem_get_info())"` and `python -c "from diffusers import Flux2KleinPipeline"`.
4. **Weights (explicit, user-approved step):** download the components only, skipping the duplicate root safetensors and JPGs, to a local dir:
   `hf download black-forest-labs/FLUX.2-klein-4B --include "model_index.json" "scheduler/*" "tokenizer/*" "text_encoder/*" "transformer/*" "vae/*" --local-dir <DIR>`
   Verify `model_index.json` is present and file sizes match section 1. Do not use `TELLPAINT_*` auto-download; there is none.
5. **Offline run:** `set TELLPAINT_FLUX2_KLEIN_DIR=<DIR>` and `set HF_HUB_OFFLINE=1`, then `python scripts/validate_flux2.py --out results/flux2_klein_<host>.json --size 512 --runs 1` first (smoke test), then the default `--size 1024 --runs 3`.
6. **Pass criteria:** exit 0; no OOM; `progress_events == progress_events_expected`; peak VRAM and cold/warm times recorded; the PNG matches the prompt (red bicycle, brick wall) on visual review; no NaN or black image; diffusers log shows no unexpected warnings.
7. **Extra checks:** seed reproducibility (two runs, same seed, same bytes or near-identical); `guidance=3.0` shows the diffusers warning and an identical result to 1.0; cancel mid-run returns cleanly; `num_images=2` fits.
8. **Review, then flip:** only after a human reviews the JSON and PNG, set `validated=True` and update ADR-007/ADR-006 and README/BUILD.md. Until then keep `allow_unvalidated=true` as the only way in.

## 8. Backend implementation status (mocked-tested, not inference-validated)

Still `validated=False`. No inference has run. Everything below is covered by mocked tests only.

- **Config:** model constants in `worker/tellpaint_worker/backends/flux2_klein_config.py`. Host gates are configurable and are not measured requirements:
  - `TELLPAINT_FLUX2_MIN_VRAM_GIB` (default 12, mirrors the remote preflight threshold)
  - `TELLPAINT_FLUX2_MIN_RAM_GIB` (default 24)
  - Malformed values are reported as unavailable with the variable name. They are never silently ignored.
- **Probes:** `worker/tellpaint_worker/resources.py` reads system RAM (Windows and Linux, stdlib only) and CUDA device name, VRAM and compute capability. Read-only. Unknown values are reported as `null`, not guessed.
- **Gates:** VRAM and RAM are enforced only on measured values. Unmeasurable values are logged as warnings and do not block. Both gates run before any weight is loaded.
- **Diagnostics:** `Flux2KleinBackend.diagnostics()` returns a per-check report (packages, weights, CUDA, VRAM, RAM, thresholds, resources). It loads no pipeline and downloads nothing.
- **Results:** `meta` adds `device` and `vram_total_gib`. Load time, dtype and OOM events are logged under the `tellpaint.worker.flux2_klein` logger.
- **Tests:** `worker/tests/test_flux2_resources.py` (new) and `worker/tests/test_flux2_adapter.py` (existing, fixture pins gates to 0). Full worker suite: 293 passed.

Still unverified: actual VRAM and RAM peaks, the threshold values themselves, and output quality. The Section 4 host figures remain estimates.
