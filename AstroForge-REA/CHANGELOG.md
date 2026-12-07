# AstroForge REA Changelog

## 2026-11-30 — Repository Documentation Organization
- Reorganized all 48 repository files from flat root + 20 numbered folders into 12 semantic categories (`00-project-overview/` through `11-reference-and-validation/`), keeping [INDEX.md](./INDEX.md) and [CHANGELOG.md](./CHANGELOG.md) at the repository root.
- Preserved all original filenames, JSON schemas ([job-request-schema.json](./02-architecture/job-request-schema.json), [model-comparison.json](./04-models-and-ai/model-comparison.json)), and technical conclusions without modification.
- Repaired all relative Markdown links and internal folder references across moved documents (`README.md`, `RESEARCH_STATUS.md`, `UNKNOWN_AND_UNVERIFIED.md`, `chatgpt-api-contracts.md`, `FINAL_ARCHITECTURE_RECOMMENDATION.md`, `REJECTED_TECHNOLOGIES.md`, `DECISIONS.md`, `claude-implementation-handoff.md`).
- Rebuilt [INDEX.md](./INDEX.md) with the categorized directory tree, document descriptions, and navigation links.

## 2026-11-30 — Final Technical Gap Analysis & Blueprint
- Added [FINAL_GAP_ANALYSIS.md](./01-research-and-analysis/FINAL_GAP_ANALYSIS.md), [RECOMMENDED_TECHNOLOGY_STACK.md](../Technology-Stack/RECOMMENDED_TECHNOLOGY_STACK.md), [CAPABILITY_COVERAGE_MATRIX.md](./06-capabilities-and-features/CAPABILITY_COVERAGE_MATRIX.md), [MODEL_ORCHESTRATION_STRATEGY.md](./05-model-orchestration/MODEL_ORCHESTRATION_STRATEGY.md), and [FINAL_ARCHITECTURE_RECOMMENDATION.md](./02-architecture/FINAL_ARCHITECTURE_RECOMMENDATION.md).
- Verified `Qwen2.5-VL-7B-Instruct` (Apache 2.0, ~5GB INT4 / ~18GB BF16) as self-hosted VLM planner and flagged `PuLID`'s `InsightFace` dependency in favor of `OmniGen2` / `FLUX.2 [klein]` native multi-ref attention.
- Updated [claude-implementation-handoff.md](./10-implementation-handoff/claude-implementation-handoff.md) and [INDEX.md](./INDEX.md).

## 2026-11-30 — Second-Pass Research Audit
- Added [RESEARCH_AUDIT.md](./11-reference-and-validation/RESEARCH_AUDIT.md), [SOURCE_VERIFICATION.md](./11-reference-and-validation/SOURCE_VERIFICATION.md), and [COMMERCIAL_READINESS.md](./08-security-and-compliance/COMMERCIAL_READINESS.md).
- **License Corrections:** Corrected `LaMa` (`MIT` → `Apache 2.0` + Places2 note); documented `HiDream-I1` `Llama-3.1-8B` Community License dependency & `"Built with Llama"` requirement; documented `BrushNet` OpenRAIL base-model dependency; verified `FLUX.2 [klein] 4B` (`Qwen3-4B`) and `OmniGen2` (`Qwen2.5-VL-3B`) are 100% Apache 2.0 end-to-end.
- **Hardware & Cost Qualifications:** Added verified step/latency benchmarks for `FLUX.2 [klein] 4B` and `HiDream-I1-Fast`/`Full`, low-utilization serverless breakeven vs. OpenAI `gpt-image-2.6-flare`, and VLM/cold-start TCO terms.
- **Missing Areas Added:** `TeaCache` (2–3× DiT speedup), `StarVector`/`VTracer` (SVG parity), `c2pa-rs`/`c2pa-python`, `S-LoRA`, and `OpenTelemetry`/`DCGM`.

## 2026-11-30 — Complete REA Documentation Repository
- **Phases 1–2:** Created `AstroForge-REA/` structure, tracking files, and ChatGPT Image (`gpt-image-1` through `2.6-flare`/`sunburst`) capability, API, and hypothesis analysis.
- **Phases 3–4:** Documented mathematical foundations (NN/ViT, DDPM/LDM, Flow Matching/CFG, Quantization), model architectures, 26 editing operations, and competing model comparisons (`FLUX.2`, `HiDream-I1/E1`, `OmniGen2`, `SD 3.5`, `Gemini Native`, `Qwen-Image`, `HunyuanImage 3.0`, `Wan2.1`).
- **Phases 5–6:** Documented hardware backends, VRAM requirements, hybrid local/cloud architecture, dated (2026-11-30) cloud GPU vs. API cost modeling, commercial licensing matrix, safety/security, and evaluation benchmarks.
- **Phases 7–9:** Created service architecture, JSON schema, 26-stage Mermaid data flow, Claude handoff specification, and validated all file line counts (<200 lines), relative links, and JSON syntax.
