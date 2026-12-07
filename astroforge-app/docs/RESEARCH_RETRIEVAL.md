# REA-MCP retrieval record (2026-12-06)

**Connection:** the `astroforge-rea` server was not attached as a tool in the Claude session. It was started with its configured command (`.astroforge/rea-mcp` venv, env `REA_DOCS_DIR`, `REA_DATA_DIR`) via an MCP stdio client; `initialize` succeeded. Tools: `rea_search(query, category?, top_k)`, `rea_get_document(path, start_line?, end_line?)`, `rea_list_topics()`, `rea_get_context(key?)`, `rea_update_context(key, value)`.

**Searches run (14):** diffusion/flow-matching; image-to-image; conversational editing; inpainting/outpainting; super-resolution/restoration; segmentation/matting; model routing; VRAM/quantization; local/cloud hybrid; licensing/safety; C++/Qt/Python worker.
**Returned nothing (FTS5 AND-matching, not proof of absence):** "vision-language model image understanding VQA", "relighting enhancement", "first implementation milestone vertical slice".
**Documents read in full:** DECISIONS, claude-implementation-handoff, FINAL_ARCHITECTURE_RECOMMENDATION, ui-engine-multi-interface-architecture, model-hardware-requirements, commercial-licensing-matrix, RESEARCH_STATUS, SOURCE_VERIFICATION, UNKNOWN_AND_UNVERIFIED, MODEL_ORCHESTRATION_STRATEGY.

**Caveats found:** REA marks "Done" = documented only; cloud (PostgreSQL/REST/Rust-TS) vs desktop (SQLite/gRPC/C++) architectures are unreconciled; model cards are dated 2026-11-30 and were not independently benchmarked.
**Independently checked now:** FLUX.2 klein 4B Apache-2.0 + `Flux2KleinPipeline` + ~13 GB VRAM (HF model card / mirrors via web search; official LICENSE.md not read directly), diffusers call signature (Context7). Everything else in the REA model/licence tables is UNVERIFIED by this session.
**Insufficient research:** VQA/image-understanding model choice, relighting, SAM2/BiRefNet/LaMa runtime integration on Windows, ONNX/DirectML path for Intel/AMD GPUs, no benchmarks anywhere.
