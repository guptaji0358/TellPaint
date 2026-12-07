# AI Agents & Autonomous Orchestration

**Last Updated:** 2026-12-06  
**Adoption Status:** `ADOPTED` (MCP + Structured Tool Calling)

---

## 1. Agentic Architectures

- **Single-Agent Loop:** Plan $\to$ Act (Tool Call) $\to$ Observe $\to$ Reflect (ReAct pattern). Best for bounded tasks with clear tool schemas.
- **Multi-Agent & Hierarchical Systems:** Coordinator delegates to specialized subagents (e.g., Planner, CV Worker, Verifier). Useful for complex, parallelizable workflows.
- **Agent Memory:**
  - *Short-term:* Conversation context + scratchpad.
  - *Long-term:* Episodic/semantic memory backed by `sqlite-vec` / `Qdrant`.
- **Human-in-the-Loop (HITL) & Permissions:** Mandatory approval gates for destructive actions, file writes outside project scope, or high-cost cloud API calls.

---

## 2. Model Context Protocol (MCP) & Tool Integration

- **MCP (MIT):** Standardized JSON-RPC protocol decoupling AI models from tools, resources, and prompts.
- **AstroForge Integration:** Expose AstroForge's C++20 engine capabilities (canvas ops, layer management, export, CLI) as MCP tools so both local SLMs and external AI clients can drive AstroForge safely.
