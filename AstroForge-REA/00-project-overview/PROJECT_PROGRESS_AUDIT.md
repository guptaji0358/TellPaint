# AstroForge — Project Progress Audit

**Audit date:** 2026-12-06
**Method:** Read-only inspection of the workspace at `D:\Apps\MyApps\Pendiing\projects\AstroForge`, plus scripted link and JSON checks. No builds, installs, test runs or web verification were performed.
**Status vocabulary:** Completed, Documented, Partially Completed, Implemented, Experimentally Verified, Pending, Not Started, Blocked, Needs Review.

---

## 1. Executive Summary

AstroForge is a **documentation-only project**. It contains no application source code.

- **Research and architecture documents exist** and cover a wide scope: 46 files in `AstroForge-REA/`, 4 stack documents and 21 AI-Ecosystem documents.
- **Nothing in the product is implemented or experimentally verified.** There is no C++, Qt/QML, Protobuf, CMake, Rust or TypeScript file anywhere outside `.venv`.
- **The only working code is a side tool.** `.astroforge/rea-mcp` is a Python MCP server that indexes the REA docs. It has 3 unit-test files, but no recorded test results.
- **The Claude→Python delegation workflow is design only.** There is no supervisor, hook, script template or settings file.
- **The documents contradict each other.** The older cloud architecture (Rust/TS gateway, PostgreSQL, REST) conflicts with the newer desktop architecture (C++20 Engine, Qt 6, gRPC, SQLite).
- **The status files are stale.** `INDEX.md`, `CHANGELOG.md`, `RESEARCH_STATUS.md` and the implementation handoff do not mention the 2026-12-06 documents.
- **The AI-Ecosystem documents are shallow.** Each is 10–31 lines, and only 1 of 21 has citations.

**Overall condition:** research and architecture are largely drafted; engineering preparation and everything after it have not started.

---

## 2. Workspace Inventory

| Path | Files | Content |
| :--- | ---: | :--- |
| `AstroForge-REA/` | 46 | 11 numbered folders (there is no `03-`), plus `INDEX.md` and `CHANGELOG.md`. 44 `.md` and 2 `.json` files. |
| `Technology-Stack/` | 4 + 22 | 4 root `.md` files, plus `AI-Ecosystem/` with 16 subfolders and 22 `.md` files. |
| `.claude/` | 4 | `docs/automatic-python-delegation-architecture.md`, and a `plugins/astroforge-rea/` with `plugin.json`, `mcp_config.json` and `rules/AGENTS.md`. |
| `.astroforge/` | ~2070 | `rea-mcp/` (`src` with 5 `.py` files, `tests` with 3 `.py` files, `pyproject.toml`, `uv.lock`, and a `.venv` that makes up nearly all the files), `rea-context.db` and `rea-index.db`. |
| `.agents/`, `docs/`, root-level files | — | **Do not exist.** |
| Git repository | — | None (not a git repo). |

Absent from `.claude/`: `settings.json`, `settings.local.json`, hooks, skills, agents, and `lias/`. No `%TEMP%\astroforge_tasks` directory exists.

---

## 3. Technology Stack Assessment

| Document | Status | Notes |
| :--- | :--- | :--- |
| `hardware-classes-and-backends.md` | Documented | Dated 2026-11-30. It claims `VERIFIED`, but there is no inline citation. |
| `inference-and-serving-stack.md` | Documented | The language table lists Rust, TS, Go, Python and C++ sidecar. It does not mention the Qt/C++20 Engine architecture. |
| `RECOMMENDED_TECHNOLOGY_STACK.md` | Documented | Gateway-centric (Axum/Fastify, Postgres, Redis, S3). It has no desktop stack: Qt, gRPC, SQLite, CMake, vcpkg. |
| `REJECTED_TECHNOLOGIES.md` | Needs Review | 4 of its links are broken (see §12). |

The licence claims are traceable to `SOURCE_VERIFICATION.md`. I did not re-verify them against upstream sources.

---

## 4. AI-Ecosystem Assessment

All 21 files cover the requested domains: foundations through governance, plus the decisions and references folder. The coverage is broad but thin.

- **Depth:** 10–31 lines per file, about 35 KB in total. They are mostly tables and bullet lists.
- **Citations:** only `research-references.md` has URLs (12 homepage links). The other 20 files have none.
- **Licences:** stated inline (for example, Ultralytics YOLO is rejected as AGPL), but not sourced.
- **Overview README:** 16 absolute `file:///d:/...` links, which are not portable, and 4 relative links that are off by one directory level.
- **Currency:** all files are dated 2026-12-06 and none carry a verification mark.
- **Status labels:** they use `ADOPTED/EVALUATE/DEFERRED`. For example, `vLLM` and `ONNX Runtime` are marked ADOPTED with no decision record in `DECISIONS.md`.
- **Overlap:** the AI-Ecosystem inventory partly duplicates the root stack tables.

**Assessment:** a Documented survey, not research-validated.

---

## 5. Product Research Assessment (AstroForge-REA 01, 04, 06, 07, 08, 11)

- `RESEARCH_STATUS.md` marks all 20 categories "Done / High".
- Verification evidence is **self-reported**:
  - `RESEARCH_AUDIT.md` claims 64 claims audited (51 verified, 8 corrected, 3 hypotheses, 2 unknown).
  - `SOURCE_VERIFICATION.md` has a 14-row ledger.
- I cannot confirm those results from the workspace, and I did not re-check them.
- Two items are explicitly left unknown: the L40S per-step timing for OmniGen2, and the TensorRT speedup for FLUX.2 klein.
- Many model names and versions are post-2026-11 and I did not verify them (for example `gpt-image-2.6`, `FLUX.2 [klein]`).
- `DECISIONS.md` says `VERIFIED`, but it holds only 6 decisions (D1–D6) and none for the desktop architecture.

---

## 6. Architecture Assessment

**Documented and reasonably complete**
- `FINAL_ARCHITECTURE_RECOMMENDATION.md`, `end-to-end-generation-and-editing-flow.md`, and `job-request-schema.json` (valid JSON).
- `ui-engine-multi-interface-architecture.md` (UI–Engine separation, GUI/CLI/AI modes, gRPC + shared-memory IPC, MCP bridge, job lifecycle, GPU queue).
- `independent-components-modular-deployment.md` (6 components, DLL tiers, linking, Python packaging, CMake/vcpkg, install layout, updater).

**Gaps and contradictions**
- **Persistence:** SQLite (Engine docs) against PostgreSQL + Redis + S3 (orchestration, handoff, stack).
- **Control API:** gRPC/Protobuf (new) against REST/WebSocket (`api-contracts-and-schemas.md`). The two schemas, `job-request-schema.json` and the Operation Descriptor, are not reconciled.
- **Gateway:** the Rust/TS gateway (D6) does not appear in the Engine architecture.
- **Python worker boundary:** child process is stated in the components doc, but still listed as "unresolved" in the UI–Engine doc.
- **Unresolved decisions** (6, none decided): worker boundary, `AF_UNIX` vs named pipes, daemon exit policy, shared vs per-worker venvs, vcpkg triplet policy, updater mechanism.
- **Missing specifications:** `.proto` contracts, Operation Descriptor catalogue, error taxonomy, SHM frame format, model registry format, config schema, security threat model, persistence schema.
- **Unverified assumptions:** IPC latency figures (0.1–0.5 ms), Windows `AF_UNIX` + gRPC viability, "zero Qt dependency" for the Engine, and the sizes quoted for the modular install.

---

## 7. Claude Development Workflow Assessment (`.claude/`)

This is a development-time workflow. It is **not** an AstroForge application feature.

| Item | Status | Evidence |
| :--- | :--- | :--- |
| Delegation architecture doc | Documented | `.claude/docs/automatic-python-delegation-architecture.md` is self-labelled `RECOMMENDATION`, no implementation. |
| Delegation policy / eligibility matrix | Documented | Policy text only. Nothing enforces it. |
| Task script template (`run.py`) | Not Started | No template file. |
| External Supervisor (`supervisor.py`) | Not Started | No file. It is also an unresolved decision in the doc (§13). |
| Lifecycle hooks | Not Started | No `settings.json` and no hooks directory. |
| `claude --resume` session resumption | Needs Review | The doc calls it "Verified" against official docs. I did not re-check it, and no experiment exists. |
| Temp structure (`%TEMP%\astroforge_tasks`) | Not Started | Directory is absent. |
| Security restrictions, audit log | Documented | Described only. |
| `astroforge-rea` plugin (MCP config, `AGENTS.md`) | Implemented | `plugin.json` has only a name. `mcp_config.json` hardcodes absolute `d:/...` paths. |
| `rea-mcp` server | Implemented | See §8. |
| Skills / agents | Not Started | None in the project. |
| LIAS automation | Not Started | The user-level git rules reference `.claude/lias/...`. It is absent from this project. |

**Documented, not implemented or tested:** the whole delegation architecture.
**Implemented, not experimentally verified:** `rea-mcp` and its plugin wiring.

---

## 8. Actual Implementation Assessment

Search covered `*.cpp *.h *.hpp *.qml CMakeLists.txt *.proto *.rs *.ts vcpkg.json`, excluding `.venv`.

| Item | Result |
| :--- | :--- |
| C++ Engine, CLI, AI bridge | None |
| Qt/QML GUI | None |
| `.proto` / gRPC interfaces | None |
| CMake / vcpkg / dependency manifests | None (only `rea-mcp/pyproject.toml`) |
| Python AI workers | None |
| Application database / persistence | None (only `rea-mcp` SQLite FTS index and context store) |
| Build / deployment scripts | None |

**`rea-mcp` (the only code):**
- It is a stdio MCP server with 5 tools: `rea_search`, `rea_get_document`, `rea_list_topics`, `rea_get_context`, `rea_update_context`.
- The path sandbox rejects `..` traversal.
- The `mcp` 2.3.0 dependency is installed in its `.venv`, and `mcp.server.mcpserver` exists there.
- `rea-context.db` holds 2 rows (`verify_restart` and `workspace_organization_policy`). The policy row mentions a root `docs/` that does not exist.
- Files were last modified 2026-12-05.

---

## 9. Testing and Validation Assessment

- **Application tests:** none, because there is no application code.
- **`rea-mcp` tests:** 3 `unittest` files. I did not run them, and there is no saved result (no pytest cache or junit file).
- **Likely failing test:** `test_server.py` asserts `len(topics) == 12`, but only 11 topic folders exist. It probably fails, and I did not confirm it.
- **Not defined or scheduled:**
  - Benchmarks from handoff Phase B.
  - The licence-allowlist CI.
  - The GenEval / OCR CI.
  - The IPC benchmarks (`AF_UNIX` against named pipes).
  - Any acceptance test for the targets "< $0.01/image" or "0 WDDM spill crashes".
- **Documentation checks I ran:**
  - 126 local Markdown links checked.
  - 8 are broken, and 16 are non-portable absolute `file:///` links (§12).
  - All Markdown files are under 200 lines, as the rule requires.
  - Both JSON files are valid.

---

## 10. Deployment Readiness Assessment

Not started. The installer, updater, bootstrapper and packaging (portable Python + `uv`, Inno Setup/MSIX) exist only as design text. There are no licence `NOTICE` bundles, no C2PA signing, and no "Built with Llama" attribution implementation.

---

## 11. Progress Tables and Visual Bars

`Completion % = Completed / Total applicable`. Documented-only work is not counted as Completed.

| # | Workstream | Total | Completed | Partial | Pending / Not started | Blocked | Completion |
| :-- | :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| 1 | Project foundation | 8 | 3 | 5 | 0 | 0 | 38% |
| 2 | Technology stack | 4 | 1 | 3 | 0 | 0 | 25% |
| 3 | AI ecosystem | 21 | 0 | 21 | 0 | 0 | 0% |
| 4 | Product research | 20 | — | — | — | — | Not measurable |
| 5 | Product architecture | 8 | 3 | 5 | 0 | 0 | 38% |
| 6 | Component specifications | 6 | 0 | 6 | 0 | 0 | 0% |
| 7 | Engineering preparation | 8 | 0 | 1 | 7 | 0 | 0% |
| 8 | Claude–Python automation | 8 | 0 | 1 | 7 | 0 | 0% |
| 9 | Application implementation | 6 | 0 | 0 | 6 | 0 | 0% |
| 10 | Testing and validation | 6 | 0 | 0 | 6 | 0 | 0% |
| 11 | Deployment and distribution | 5 | 0 | 0 | 5 | 0 | 0% |

No deliverable is Blocked. Nothing is waiting on an external dependency; the blockers are undecided design questions (§12).

**Deliverables counted**
1. **Foundation:**
   - Completed: README, GLOSSARY, workspace layout.
   - Partial: INDEX, CHANGELOG, RESEARCH_STATUS (all stale), `rea-mcp`, plugin config (both unverified).
2. **Stack:**
   - Completed: hardware doc.
   - Partial: inference doc, recommended stack and rejected register.
3. **AI ecosystem:** all 21 files are drafted, but none is cited or validated, so none counts as Completed.
4. **Research:** 20 categories are all self-reported as Done. I cannot confirm this, so I report no percentage.
5. **Architecture:**
   - Completed: final recommendation, 26-stage flow, job schema.
   - Partial: UI–Engine, components, service architecture, API contracts and orchestration.
6. **Component specs:** contracts, engine, gui, cli, ai and workers have only table-level descriptions.
7. **Engineering prep:** only the implementation handoff exists (stale).
   - Not started: repo layout, CMake/vcpkg skeleton, toolchain pinning, CI, coding standards, ADRs for the open decisions, and updating the handoff.
8. **Claude–Python automation:**
   - Documented: the architecture doc.
   - Not started: supervisor, script template, hooks, audit log, temp layout, resume experiment, security enforcement.
9. **Implementation:** Engine, GUI, CLI, AI bridge, workers and contracts, all unstarted.
10. **Testing:** test strategy, unit tests, integration tests, benchmarks, licence CI and GenEval CI, all unstarted.
11. **Deployment:** installer, updater, packaging, licence bundles and signing, all unstarted.

### Dashboard

```
Project Foundation        ████░░░░░░  38%
Technology Stack          ███░░░░░░░  25%
AI Ecosystem              ░░░░░░░░░░   0%   (21/21 drafted, 0 validated)
Product Research          Not measurable    (20/20 self-reported done)
Product Architecture      ████░░░░░░  38%
Component Specifications  ░░░░░░░░░░   0%
Engineering Preparation   ░░░░░░░░░░   0%
Claude-Python Automation  ░░░░░░░░░░   0%   (design doc only)
Application Implementation░░░░░░░░░░   0%
Testing & Validation      ░░░░░░░░░░   0%
Deployment & Distribution ░░░░░░░░░░   0%
```

### Separate dimensions

| Dimension | Measured | Result |
| :--- | :--- | :--- |
| Research | Documents drafted; verification self-reported | ~100% drafted; completion not measurable |
| Architecture | Completed deliverables | 38% (3/8), 5 partial |
| Implementation | Source evidence | 0% |
| Validation | Verified results | 0% |
| Deployment | Packaging evidence | 0% |

---

## 12. Gap Analysis

### Critical (block implementation)
1. Cloud architecture and desktop architecture are not reconciled: persistence, API style, gateway, job schema.
2. The six unresolved architecture decisions are undecided.
3. There are no `.proto` contracts or Operation Descriptor catalogue, and the other components depend on them.
4. The implementation handoff (Phases A–E) targets the cloud stack and omits the C++/Qt/gRPC engine.
5. There is no build and toolchain baseline: MSVC, Qt 6, vcpkg, CMake, Python/CUDA versions.

### Important
- 8 broken relative links:
  - `Technology-Stack/REJECTED_TECHNOLOGIES.md` points to `../08-…`, `../04-…` (×2) and `../06-…`, which should go through `../AstroForge-REA/`.
  - `AI-Ecosystem/00-overview/README.md` uses `../X.md`, which should be `../../X.md` (×4).
- 16 hardcoded absolute `file:///d:/...` links in the AI-Ecosystem README.
- `INDEX.md`, `CHANGELOG.md` and `RESEARCH_STATUS.md` omit the 3 documents from 2026-12-06. `INDEX.md` and the CHANGELOG say "48 files / 12 directories", but there are 46 files and 11 directories.
- `DECISIONS.md` has no record of the C++20/Qt/gRPC/SQLite/MCP decisions.
- No threat model for the AI/MCP bridge beyond a tier list.
- `rea-mcp`: the 12 vs 11 topic assertion, no saved test results, and a `mcp_config.json` with hardcoded absolute paths.

### Optional
- Citations for the AI-Ecosystem files.
- Merge the duplicated tables (the AI inventory and the root stack).
- Add glossary entries for the new terms.
- Fill in `plugin.json`.

---

## 13. Risks and Blockers

| Risk | Severity | Basis |
| :--- | :--- | :--- |
| Contradictory specs lead to a wrong or double implementation | High | §6 |
| gRPC + shared memory + Python child workers on Windows is unproven | High | No prototype or benchmark |
| Model, version and licence claims are unverified by me and may be out of date | High | All dated 2026-11-30, none independently re-checked |
| Large dependency stack (Qt 6, gRPC, vcpkg, CUDA, PyTorch) with ABI coupling | Medium | The components doc itself flags this |
| LGPL (Qt, libvips) and Llama Community licence obligations in distribution | Medium | Not implemented |
| Delegation workflow depends on `claude -p --resume` behaviour that is untested | Medium | No experiment |
| No version control, so there is no rollback or history | Medium | No git repo |
| Documentation drift between status files | Low | §12 |

No hard external blocker exists. The main constraint is design decisions that only the user can make.

---

## 14. Recommended Development Sequence

This is a suggestion only. Nothing is started automatically.

1. **Reconcile the architecture and update the status files.** Decide the persistence and API stance (desktop-first or cloud-first), and fix the broken links. Every later step depends on one coherent spec.
2. **Decide the six open items.** At least the worker boundary and the IPC transport must be settled before contracts are written.
3. **Write `astroforge-contracts`** (`.proto`, Operation Descriptors, errors, job schema). Every component builds against it.
4. **Create the repo and toolchain baseline.** Put it under git, set up CMake, vcpkg and CI skeleton, and pin versions.
5. **De-risk with small spikes.** A gRPC + `AF_UNIX`/named pipe round trip on Windows, a shared-memory frame transfer, and a Python worker child process. These validate the main assumptions cheaply.
6. **Build the Engine headless with one stub Python worker.** Then the CLI, since it is the cheapest client for testing the Engine.
7. **Add real models in the handoff's order** (`FLUX.2 klein`, then editing models, then the VLM planner), with benchmarks.
8. **GUI and AI bridge** come after the operation API is stable.
9. **Packaging, updater and licence compliance** come last.

The Claude–Python automation can be built independently at any time, since it is separate from the product.

---

## 15. Evidence References

- Inventory: directory listings of `Technology-Stack/`, `AstroForge-REA/`, `.claude/` and `.astroforge/`.
- Docs read in full: `RESEARCH_STATUS.md`, `CHANGELOG.md`, `INDEX.md`, `DECISIONS.md`, `claude-implementation-handoff.md`, `feasibility-and-risks.md`, `RESEARCH_AUDIT.md`, the 4 stack docs, the 2 large architecture docs, the delegation doc and the plugin files.
- Docs sampled: the AI-Ecosystem overview README, integration, inventory, NLP, data engineering, ecosystem decisions and references files.
- Counts for the remaining AI-Ecosystem files (length and URL count) came from a scripted pass, not a full read.
- Code read: `rea-mcp` `server.py`, `config.py`, `test_server.py` and `pyproject.toml`.
- Scripted checks: link validation, line counts, JSON parsing, searches for source and manifest files, and a read-only query of `rea-context.db`.

---

## 16. Audit Limitations and Unverified Claims

- I did not run the `rea-mcp` tests or any build. The test-failure observation comes from reading the code.
- I did not verify any web, licence, pricing or model-version claim. Everything labelled `VERIFIED` in the repository is reported as the repository's own claim.
- I read only a sample of the AI-Ecosystem files. Depth judgements for the rest come from file size and line counts.
- I did not read the other REA research and model documents in full. Their status comes from the trackers and the audit ledgers.
- The Claude Code behaviours in the delegation doc (`--resume`, hooks, background tasks) were not tested.
- The percentages use the deliverable lists defined in §11. They are my breakdown and could be counted differently.
- The user-level rules and global `.claude` configuration (outside the project) were not audited.
