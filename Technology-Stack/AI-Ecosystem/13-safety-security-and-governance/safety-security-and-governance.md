# AI Safety, Security, Licensing & Governance

**Last Updated:** 2026-12-06  
**Adoption Status:** `ADOPTED` (Strict Commercial Licensing + C2PA Provenance)

---

## 1. Licensing & Commercial Readiness

Every self-hosted model and library in AstroForge must pass commercial clearance:
- **Cleared:** `Apache 2.0`, `MIT`, `BSD-3`, `OpenRAIL-M` (verify no NC/territorial clauses).
- **Restricted / Rejected:** `CC BY-NC`, `FLUX Non-Commercial`, `Tencent Community License` (EU/UK/KR exclusions), `AGPL-3.0` (e.g., Ultralytics YOLO without commercial license).

---

## 2. Security, Privacy & Content Safety

- **Prompt Injection & Guardrails:** Input/output validation, strict tool-permission boundaries (MCP), and least-privilege execution.
- **Data Privacy:** Local-first execution keeps user assets off external servers; zero training on user data without explicit opt-in.
- **Model Provenance:** `c2pa-rs` / `c2pa-python` (Content Credentials) for cryptographic signing of AI-generated/edited media.
- **Explainable AI (XAI):** SHAP/LIME for classical ML; attention/saliency maps and confidence scores for CV/LLM outputs.
