# AstroForge — Reverse Engineering Analysis (REA)

**Mission:** Conduct an exhaustive technical Reverse Engineering Analysis (REA) of ChatGPT's image generation and editing capabilities, and produce a modular, evidence-based technical documentation repository for the independent, commercially viable **AstroForge** system.

> **Phase Constraint:** This repository is **Research & Documentation Only**. No AstroForge application source code, prototypes, or UI designs are created in this phase.

---

## Project Roles

| Role | Agent / Entity | Responsibility |
| :--- | :--- | :--- |
| **Main Researcher & Doc Author** | Gemini (in Google Antigravity) | Web research, architectural analysis, mathematical foundations, licensing verification, Claude handoff |
| **Future Implementation Engineer** | Claude | Consumes this repository (starting with [10-implementation-handoff/](../10-implementation-handoff/)) to implement AstroForge |
| **Planning & Prompt Engineering** | ChatGPT | Assisting with planning and prompt engineering |

---

## Core Objectives

1. **Understand Capabilities, Not Copy UI:** Reverse-engineer the *backend capabilities* (generation, conversational editing, multi-reference consistency, typography, inpainting, safety, delivery) without copying ChatGPT's proprietary UI or weights.
2. **Evidence Rigor:** Every technical claim uses the status vocabulary: `VERIFIED`, `PARTIALLY VERIFIED`, `HYPOTHESIS`, `UNKNOWN`, `REJECTED`.
3. **Commercial Viability:** Evaluate open-weight and API models for legal, commercial deployment (licensing, territorial clauses, revenue caps, redistribution).
4. **Hybrid Local/Cloud Ready:** Design an architecture supporting local GPU/Apple Silicon inference, cloud GPU inference, and hybrid workflows.

---

## Repository Navigation

- [INDEX.md](../INDEX.md) — Complete file directory, descriptions, and completion status
- [RESEARCH_STATUS.md](./RESEARCH_STATUS.md) — Category-level progress, evidence quality, and open questions
- [DECISIONS.md](../09-decisions-and-roadmap/DECISIONS.md) — Evidence-based architectural and technology decisions
- [REJECTED_TECHNOLOGIES.md](../../Technology-Stack/REJECTED_TECHNOLOGIES.md) — Evaluated technologies rejected with rationale
- [UNKNOWN_AND_UNVERIFIED.md](../01-research-and-analysis/UNKNOWN_AND_UNVERIFIED.md) — Proprietary gaps and technical hypotheses
- [GLOSSARY.md](../11-reference-and-validation/GLOSSARY.md) — Technical terms, acronyms, and model identifiers
- [CHANGELOG.md](../CHANGELOG.md) — Research execution log

---

## Documentation Rules

- **Max Line Limit:** Every Markdown file in this repository is strictly **< 200 lines** (max 199 lines).
- **Modularity:** Complex topics are split into focused, cross-linked files.
- **Diagrams & Schemas:** Architecture and data flows use Mermaid; structured comparisons and contracts use JSON.
- **Date Checked:** All time-sensitive pricing, model versions, and licensing facts are dated (`2026-11-30`).
