# TellPaint REA — Master Index

**Last Updated:** 2026-12-09 (image-research verification pass 2 and implementation matrix refresh)
**Repository Structure:** Categorized documentation architecture (48 files across 12 topic directories + root navigation).

## Root Navigation

- [INDEX.md](./INDEX.md) — Master directory tree, document descriptions, and navigation links
- [CHANGELOG.md](./CHANGELOG.md) — Chronological log of research phases, audits, and repository organization

## Categorized Directory Tree

### `00-project-overview/`
- [README.md](./00-project-overview/README.md) — Mission, project roles, core objectives, navigation, and documentation rules
- [RESEARCH_STATUS.md](./00-project-overview/RESEARCH_STATUS.md) — Research methodology, status vocabulary, and category-level progress tracker

### `01-research-and-analysis/`
- [chatgpt-image-research-2026-12-09.md](./01-research-and-analysis/chatgpt-image-research-2026-12-09.md) — Dated refresh (2026-12-09): official OpenAI model/API evidence, source register, conflicts, two verification addenda (partial: per-image cost table, Images 2.6 default model, Image API mask field and Help Center date unresolved)
- [chatgpt-image-evolution.md](./01-research-and-analysis/chatgpt-image-evolution.md) — Evolution of ChatGPT image generation from `dall-e` to `gpt-image-2.6`
- [chatgpt-observable-capabilities.md](./01-research-and-analysis/chatgpt-observable-capabilities.md) — Observable ChatGPT image generation and editing capabilities
- [chatgpt-backend-hypotheses.md](./01-research-and-analysis/chatgpt-backend-hypotheses.md) — Verified facts vs. architectural hypotheses for ChatGPT's backend
- [chatgpt-api-contracts.md](./01-research-and-analysis/chatgpt-api-contracts.md) — ChatGPT Image API surface, parameters, and token pricing
- [FINAL_GAP_ANALYSIS.md](./01-research-and-analysis/FINAL_GAP_ANALYSIS.md) — Remaining technical gaps vs. ChatGPT and TellPaint superiority paths
- [UNKNOWN_AND_UNVERIFIED.md](./01-research-and-analysis/UNKNOWN_AND_UNVERIFIED.md) — Proprietary unknowns, technical hypotheses, and partially verified items
- [unresolved-questions.md](./01-research-and-analysis/unresolved-questions.md) — Open engineering and empirical benchmarking questions

### `02-architecture/`
- [FINAL_ARCHITECTURE_RECOMMENDATION.md](./02-architecture/FINAL_ARCHITECTURE_RECOMMENDATION.md) — Final hybrid VLM + Flow DiT + specialist blueprint and decision matrix
- [hybrid-local-cloud-architecture.md](./02-architecture/hybrid-local-cloud-architecture.md) — Hybrid local GPU/Apple Silicon and cloud execution architecture
- [service-architecture-and-modules.md](./02-architecture/service-architecture-and-modules.md) — Backend service boundaries, gateway, queue, and GPU worker modules
- [api-contracts-and-schemas.md](./02-architecture/api-contracts-and-schemas.md) — Proposed TellPaint REST/WebSocket API contracts and worker pseudocode
- [job-request-schema.json](./02-architecture/job-request-schema.json) — JSON Schema (draft 2020-12) for `TellPaintImageJobRequest`
- [end-to-end-generation-and-editing-flow.md](./02-architecture/end-to-end-generation-and-editing-flow.md) — 26-stage end-to-end generation and editing pipeline data flow

### `../Technology-Stack/`
- [RECOMMENDED_TECHNOLOGY_STACK.md](../Technology-Stack/RECOMMENDED_TECHNOLOGY_STACK.md) — Final commercially safe model, backend, and serving stack
- [REJECTED_TECHNOLOGIES.md](../Technology-Stack/REJECTED_TECHNOLOGIES.md) — Excluded models and strategies with commercial/technical rationale
- [inference-and-serving-stack.md](../Technology-Stack/inference-and-serving-stack.md) — Evaluation of inference engines, frameworks, and serving languages
- [hardware-classes-and-backends.md](../Technology-Stack/hardware-classes-and-backends.md) — Hardware classes (NVIDIA, AMD, Intel, Apple Silicon) and GPU backends

### `04-models-and-ai/`
- [neural-networks-and-transformers.md](./04-models-and-ai/neural-networks-and-transformers.md) — Mathematical foundations of CNNs, ViTs, and attention mechanisms
- [diffusion-and-score-models.md](./04-models-and-ai/diffusion-and-score-models.md) — Diffusion models, score matching, and latent space compression
- [flow-matching-and-guidance.md](./04-models-and-ai/flow-matching-and-guidance.md) — Flow matching, rectified flow, CFG, and ODE/SDE sampling
- [losses-optimization-quantization.md](./04-models-and-ai/losses-optimization-quantization.md) — Training losses, optimization, step distillation, and quantization math
- [architecture-taxonomy.md](./04-models-and-ai/architecture-taxonomy.md) — Taxonomy of U-Net, DiT, MMDiT, AR, and hybrid image architectures
- [text-and-vision-encoders.md](./04-models-and-ai/text-and-vision-encoders.md) — Text encoders, vision-language encoders, and 16-channel VAEs
- [model-landscape-comparison.md](./04-models-and-ai/model-landscape-comparison.md) — Comparison of competing open-weight and proprietary image models
- [model-comparison.json](./04-models-and-ai/model-comparison.json) — Machine-readable comparison matrix of evaluated image models
- [customization-and-training-strategies.md](./04-models-and-ai/customization-and-training-strategies.md) — LoRA, ControlNet, IP-Adapter, datasets, and distillation strategies

### `05-model-orchestration/`
- [MODEL_ORCHESTRATION_STRATEGY.md](./05-model-orchestration/MODEL_ORCHESTRATION_STRATEGY.md) — VLM planner, PostgreSQL Edit DAG, and multi-factor routing matrix

### `06-capabilities-and-features/`
- [TELLPAINT_IMPLEMENTATION_MATRIX_2026-12-09.md](./06-capabilities-and-features/TELLPAINT_IMPLEMENTATION_MATRIX_2026-12-09.md) — Code-backed capability matrix for `tellpaint-app` (17 integration tests, 275 worker tests, CTest 1/1 as of 2026-12-09; FLUX.2 and GPU work not validated)
- [CAPABILITY_COVERAGE_MATRIX.md](./06-capabilities-and-features/CAPABILITY_COVERAGE_MATRIX.md) — Single-model vs. pipeline capability parity matrix against ChatGPT
- [generation-capabilities-matrix.md](./06-capabilities-and-features/generation-capabilities-matrix.md) — Image generation capabilities and engineering mapping
- [editing-operations-and-models.md](./06-capabilities-and-features/editing-operations-and-models.md) — Catalog of 26 image editing operations and underlying models
- [segmentation-matting-relighting.md](./06-capabilities-and-features/segmentation-matting-relighting.md) — Deep dive into segmentation, alpha matting, inpainting, and relighting

### `07-performance-and-optimization/`
- [model-hardware-requirements.md](./07-performance-and-optimization/model-hardware-requirements.md) — Model VRAM, precision, and hardware sizing requirements
- [cost-and-performance-analysis.md](./07-performance-and-optimization/cost-and-performance-analysis.md) — Latency benchmarks, cloud GPU pricing, and per-image cost modeling
- [evaluation-and-benchmarks.md](./07-performance-and-optimization/evaluation-and-benchmarks.md) — Automated metrics (FID, CLIPScore, GenEval, DPG-Bench) and human eval

### `08-security-and-compliance/`
- [COMMERCIAL_READINESS.md](./08-security-and-compliance/COMMERCIAL_READINESS.md) — End-to-end code, weights, and dependency license clearance checklist
- [commercial-licensing-matrix.md](./08-security-and-compliance/commercial-licensing-matrix.md) — Detailed commercial licensing and legal compliance analysis
- [safety-security-and-privacy.md](./08-security-and-compliance/safety-security-and-privacy.md) — Content moderation, file hardening, C2PA provenance, and privacy

### `09-decisions-and-roadmap/`
- [DECISIONS.md](./09-decisions-and-roadmap/DECISIONS.md) — Evidence-based architectural and technology decision register (D1–D6)
- [feasibility-and-risks.md](./09-decisions-and-roadmap/feasibility-and-risks.md) — Technical, legal, cost, and operational feasibility and risk register

### `10-implementation-handoff/`
- [claude-implementation-handoff.md](./10-implementation-handoff/claude-implementation-handoff.md) — Phased implementation order (Phases A–E) and acceptance criteria

### `11-reference-and-validation/`
- [GLOSSARY.md](./11-reference-and-validation/GLOSSARY.md) — Technical terms, acronyms, and model identifiers
- [RESEARCH_AUDIT.md](./11-reference-and-validation/RESEARCH_AUDIT.md) — Second-pass accuracy, license, hardware, and cost audit
- [SOURCE_VERIFICATION.md](./11-reference-and-validation/SOURCE_VERIFICATION.md) — Primary repository, model card, and pricing verification ledger
- [references-and-sources.md](./11-reference-and-validation/references-and-sources.md) — Primary papers, official documentation, repositories, and pricing URLs
