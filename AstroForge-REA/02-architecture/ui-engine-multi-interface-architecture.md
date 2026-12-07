# AstroForge — UI, Engine & Multi-Interface Architecture

**Date:** 2026-12-06  
**Status:** `RECOMMENDATION` (Architectural Planning & Research — No Implementation)  
**Scope:** Local/Desktop Application Architecture for UI–Engine Separation, GUI/CLI/AI Modes, IPC, Unified Operations, Headless Execution, and Resource Management.

> [!NOTE]
> This document builds upon confirmed AstroForge-REA decisions ([DECISIONS.md](../09-decisions-and-roadmap/DECISIONS.md), [RECOMMENDED_TECHNOLOGY_STACK.md](../../Technology-Stack/RECOMMENDED_TECHNOLOGY_STACK.md)) without repeating model-stack or cloud-gateway research.

---

## Executive Summary & Classification

To avoid duplicating business logic across GUI, CLI, and AI interfaces, AstroForge should adopt a **Process-Separated, Hybrid-IPC Architecture**:
- **AstroForge Engine (`astroforge-engine`)**: An independent, headless-capable C++20 core process (with an embedded or managed Python 3.11+ / PyTorch / Diffusers AI worker runtime) that owns all state, operations, job scheduling, SQLite persistence, and GPU/VRAM orchestration.
- **Three Thin Clients (GUI, CLI, AI)**:
  - **GUI (`astroforge-gui`)**: Qt 6 / QML desktop application acting purely as a reactive view/controller over the Engine's operation & event APIs.
  - **CLI (`astroforge-cli` / `astroforge`)**: Lightweight C++20 terminal client that connects to a running Engine instance (or auto-spawns a headless Engine) for scripting, automation, and terminal workflows.
  - **AI Adapter (`astroforge-ai` / MCP Bridge)**: Structured tool-calling adapter translating natural-language/agent requests into validated Engine operations with capability-based permissions and confirmation gates.

### Decision Classification Legend
- **Confirmed**: Established in prior REA documents or user-specified technology constraints.
- **Recommended**: Proposed architecture backed by technical evaluation in this document.
- **Alternative**: Viable option evaluated and documented with trade-offs.
- **Unresolved**: Open design or empirical question requiring benchmarking or product decision before implementation.

---

## 1. UI–Engine Separation Architecture

### Core Principle: Zero Business Logic in the UI
The Qt 6 / QML frontend must **never** directly import PyTorch/Diffusers, manage VRAM, execute image-processing pipelines, or mutate SQLite project state directly.

| Layer | Responsibilities | Explicit Boundaries |
| :--- | :--- | :--- |
| **Presentation Layer (Qt 6 / QML)** | Rendering canvas, timelines, parameter controls, previews, project browser, user input capture. | No model loading, no direct filesystem/SQLite writes for project artifacts, no pipeline orchestration. |
| **Client Adapter Layer (C++20 Qt Models)** | `QAbstractListModel` / `Q_PROPERTY` bindings, gRPC/IPC client stub, shared-memory frame consumer, local UI state (window geometry, theme). | Translates UI actions into typed `OperationRequest`s; subscribes to `EngineEvent` streams. |
| **Central Engine (`astroforge-engine`)** | Operation registry, schema validation, job queue, DAG/pipeline execution, model/VRAM lifecycle, SQLite state, artifact storage, logging. | Zero dependency on `QtGui`, `QtWidgets`, `QtQuick`, or a display server (`HWND`/X11/Wayland). |
| **AI Inference Runtime (Python 3.11+)** | PyTorch, Diffusers, `FLUX.2 [klein] 4B`, `SAM 2.1`, `BiRefNet`, `LaMa`, `Real-ESRGAN`, `Qwen2.5-VL-7B`. | Managed by Engine; receives tensor/job descriptors, reports step progress, returns image buffers. |

---

## 2. GUI, CLI and AI Interaction Architecture

### A. GUI Mode (`astroforge-gui`)
- **Stack**: C++20 + Qt 6 + QML (Confirmed).
- **Lifecycle**: On launch, checks for an existing `astroforge-engine` instance via local IPC endpoint. If none is running, spawns `astroforge-engine --headless --managed-by-gui` as a child/detached process.
- **Data Flow**:
  - Control commands (e.g., "Generate", "Inpaint", "Cancel Job") → **gRPC** unary/streaming calls.
  - Live previews / high-resolution canvas frames → **Shared Memory** ring buffer / named mapping (`CreateFileMapping` on Windows) with lightweight gRPC/event notification containing buffer offset and dimensions.

### B. CLI Mode (`astroforge`)
- **Stack**: C++20 CLI binary (or subcommand dispatcher).
- **Capabilities**:
  - Image generation (`astroforge generate --prompt "..." --model flux-klein --out out.png`)
  - Image editing (`astroforge edit --input in.png --mask mask.png --op inpaint ...`)
  - Job management (`astroforge jobs list`, `astroforge jobs status <id>`, `astroforge jobs cancel <id>`)
  - Engine daemon control (`astroforge engine start|stop|status`)
- **Scripting & Output**:
  - `--json` flag for machine-readable structured output (exit codes: `0` success, `1` validation error, `2` engine/runtime error, `3` cancelled).
  - `--wait` (default for interactive) vs `--async` (returns `job_id` immediately for batch scripting).
  - Reads defaults from user config (`~/.astroforge/config.toml` or `%APPDATA%\AstroForge\config.toml`), overridable by CLI flags.

### C. AI Mode (`astroforge-ai` / MCP Bridge)
- **Role**: Exposes Engine operations as structured, typed **Tools** for local or remote AI agents (e.g., via **Model Context Protocol (MCP)** over stdio or local HTTP/SSE).
- **Flow**:
  1. Agent sends natural-language intent or structured tool call.
  2. AI Adapter maps tool call to an Engine `OperationRequest` and validates against the Operation Schema.
  3. **Permission & Safety Gate** checks operation risk tier (Read-Only, Mutating-Workspace, Destructive/External) before forwarding to Engine.
  4. Engine executes job and streams structured progress/results back to the AI Adapter.

---

## 3. Engine Responsibilities and Boundaries

The Central AstroForge Engine (`astroforge-engine`) is the single source of truth for:
1. **Operation Execution & Validation**: Central registry of all supported operations, JSON Schema / Protobuf validation, and parameter normalization.
2. **Job Scheduling & Lifecycle**: Priority queue (interactive GUI previews > CLI batch > background), state machine (`PENDING → QUEUED → RUNNING → COMPLETED | FAILED | CANCELLED`).
3. **AI Model Orchestration & GPU/VRAM Management**: Model residency cache, LRU eviction, quantization selection (FP8/INT4/BF16), and single-GPU mutual exclusion / multi-GPU dispatch.
4. **Image-Processing Pipelines**: Pre/post-processing (`libvips`, `OpenCV`), C2PA provenance signing, and multi-step DAG execution.
5. **Persistence & Artifact Management**: SQLite database for project metadata, job history, operation audit logs, and content-addressed artifact storage.
6. **Observability**: Structured JSON logging, progress/telemetry event bus, and error taxonomy.

---

## 4. Communication and IPC Technology Comparison

Evaluating against Windows desktop suitability, C++20/Qt6/Python 3.11+ compatibility, and performance:

| Mechanism | Latency / Throughput | Complexity | Windows Suitability | Best Use Case in AstroForge |
| :--- | :--- | :--- | :--- | :--- |
| **In-Process Library (DLL)** | Sub-microsecond | Low (no IPC) | High | **Rejected as primary**: Couples GUI crash/lifecycle to Engine; blocks CLI/AI from sharing the same running Engine & VRAM cache. |
| **gRPC / Protobuf (over Named Pipes / UDS / Loopback)** | ~0.1–0.5 ms | Medium | High (Windows 10+ AF_UNIX & Named Pipes) | **Recommended (Primary Control Plane)**: Strongly typed schemas, bidirectional streaming for progress/cancellation, native C++20 & Python support. |
| **Shared Memory (`CreateFileMapping`)** | Microseconds (zero-copy) | Medium-High | Native Win32 | **Recommended (Data Plane)**: Zero-copy transfer of 4K/8K RGBA/latent image buffers between Engine and GUI. |
| **Named Pipes (Raw)** | ~0.05–0.2 ms | High (custom framing) | Native Win32 | **Alternative**: Good transport *underneath* gRPC or custom binary IPC, but lacks built-in schema/codegen. |
| **HTTP / WebSocket** | ~0.5–2 ms | Low | High | **Recommended (Secondary / Web & Remote)**: Ideal for future remote/cloud bridging, web UI, or MCP-over-SSE, but higher overhead than gRPC+SHM for local 4K frames. |
| **QProcess (stdin/stdout)** | ~0.5–1 ms | Low | High | **Rejected as primary**: Ties Engine lifetime to GUI process; awkward for concurrent CLI/AI clients. |

### Verdict: Hybrid Communication Architecture
- **Control Plane**: **gRPC + Protocol Buffers** over local Unix Domain Sockets (`AF_UNIX` on Windows 10+) or Named Pipes.
- **Data Plane (Large Payloads)**: **Shared Memory** (`CreateFileMapping` / `mmap`) for zero-copy image/preview frames, referenced by handle/ID inside gRPC messages.
- **External / AI Bridge**: **MCP (stdio / HTTP+SSE)** or **HTTP/WebSocket** adapter translating external requests into internal gRPC calls.

---

## 5. Unified Operation and Command Architecture

To guarantee zero duplicated business logic:
- **Single Operation Registry**: Every capability (`image.generate`, `image.inpaint`, `image.upscale`, `model.load`, `job.cancel`) is defined once in the Engine as a declarative **Operation Descriptor**:
  - `id` (e.g., `image.generate`)
  - `input_schema` (Protobuf + JSON Schema reflection)
  - `output_schema`
  - `permission_tier` (`READ`, `WRITE_PROJECT`, `SYSTEM_ADMIN`)
  - `supports_streaming` (boolean)
- **Interface Projection**:
  - **GUI**: Binds QML controls to Operation Descriptor metadata and dispatches `OperationRequest`.
  - **CLI**: Auto-generates or maps subcommands/flags directly to `OperationRequest` fields.
  - **AI Mode**: Exports Operation Descriptors as **MCP Tool Definitions** (name, description, JSON Schema parameters).

---

## 6. Headless Execution Architecture

- **Binary**: `astroforge-engine --headless`
- **No Display Server Required**: Linked only against `Qt6::Core` (if using Qt event loop) or pure C++20 (`asio`/gRPC), never `Qt6::Gui` or `Qt6::Quick`.
- **Execution Modes**:
  1. **Managed Mode**: Spawned by GUI on startup; optionally exits when GUI closes if no background jobs remain (configurable `--keep-alive`).
  2. **Daemon / Service Mode**: Started independently (`astroforge engine start`) or as a Windows background service; persists across GUI/CLI sessions, keeping models warm in VRAM.
  3. **Ephemeral One-Shot Mode**: For isolated CI/CLI scripts (`astroforge --isolated generate ...`) when no shared daemon is desired.

---

## 7. AI Tool Execution and Security Architecture

Allowing an AI agent to invoke Engine operations introduces security and resource-exhaustion risks:
1. **Capability-Based Permissions**:
   - **Tier 0 (Read-Only)**: `jobs.list`, `models.list`, `project.inspect` → Auto-approved.
   - **Tier 1 (Compute / Project Write)**: `image.generate`, `image.edit` → Allowed within configured VRAM/time/quota budgets.
   - **Tier 2 (Destructive / System)**: `project.delete`, `model.download`, `file.export_outside_workspace` → Requires explicit user confirmation (GUI modal or CLI `--yes` / interactive prompt).
2. **Path Sandboxing**: AI-supplied file paths are canonicalized and restricted to the active project workspace or explicitly whitelisted input/output directories (preventing path traversal).
3. **Resource Quotas**: AI-triggered jobs have configurable max resolution, max batch size, and timeout limits to prevent accidental VRAM/disk exhaustion.
4. **Audit Trail**: Every AI-initiated operation is logged in SQLite with `caller_type = "ai"`, `agent_id`, `prompt_or_intent`, and `approval_status`.

---

## 8. Job Lifecycle and Resource Management

- **Job State Machine**: `CREATED → VALIDATED → QUEUED → RUNNING → (PAUSED | CANCELLING) → COMPLETED | FAILED | CANCELLED`.
- **Concurrency & GPU Coordination**:
  - **Control Plane**: Multi-threaded async gRPC server handles concurrent read/status/cancel requests with zero blocking.
  - **GPU Execution Plane**: Single-GPU systems use a **Serialized GPU Worker Queue** with priority scheduling (e.g., interactive GUI preview preempts or jumps ahead of batch CLI jobs). Multi-GPU systems dispatch to per-device worker queues.
- **Progress, Cancellation & Errors**:
  - Engine publishes `JobProgressEvent` (step, total_steps, ETA, optional low-res preview SHM handle) over gRPC server-streaming.
  - Cancellation sets an atomic `CancellationToken` checked at each diffusion/pipeline step, cleanly releasing VRAM.
  - Structured errors (`ErrorCode`, `Category`, `Message`, `RemediationHint`) are returned uniformly to GUI, CLI, and AI.

---

## 9. Recommended Architecture & Answers to Key Questions

| # | Architectural Question | Recommended Answer |
| :--- | :--- | :--- |
| **1** | **Separate executable or reusable library?** | **Separate executable (`astroforge-engine`)** as the primary architecture, optionally backed by a core C++20 static/shared library (`libastroforge_core`) for unit testing and embedded/isolated CLI runs. |
| **2** | **Should CLI and GUI communicate with the same running Engine instance?** | **Yes.** Sharing one Engine instance avoids duplicate 8–16 GB VRAM model loads, preserves a unified job queue, and lets CLI scripts inspect/interact with GUI-started jobs. |
| **3** | **How should the Engine operate in headless mode?** | As a pure C++20 / `QtCore`-only process with zero GUI toolkit dependencies, runnable as a background daemon or ephemeral CLI-spawned process. |
| **4** | **How should AI agents safely invoke Engine operations?** | Via an **MCP/AI Adapter** that translates tool calls into validated `OperationRequest`s, enforces Tier 0/1/2 permissions, sandboxes file paths, and logs all actions to SQLite. |
| **5** | **How should long-running generation jobs be managed?** | Asynchronous **Job Queue** backed by SQLite state persistence, returning a `job_id` immediately and streaming progress events. |
| **6** | **How should progress, cancellation and errors be communicated?** | **gRPC server-streaming** for real-time progress/error events, **Shared Memory** for preview frames, and **atomic cancellation tokens** checked per inference step. |
| **7** | **How should multiple concurrent requests be handled?** | Non-blocking async gRPC handlers for reads/metadata; **priority-ordered GPU job queue** for compute-heavy inference. |
| **8** | **How should GPU resources be coordinated?** | Centralized **VRAM & Model Residency Manager** inside the Engine using LRU model caching, quantization-aware memory budgeting, and per-GPU worker locks. |
| **9** | **How should plugins and future interfaces integrate?** | Plugins register new `OperationDescriptor`s with the Engine; future interfaces (Web UI, remote mobile, IDE plugins) connect via the same gRPC/HTTP/MCP contracts. |
| **10** | **How to remain extensible without unnecessary complexity?** | Keep one canonical **Operation Schema (Protobuf/JSON)**, one **Engine**, and thin stateless **Adapters** (GUI, CLI, AI). Avoid premature distributed microservices locally. |

---

## 10. Architecture Diagrams

### System Overview: Multi-Interface & Engine Separation
```mermaid
flowchart TB
    subgraph Interfaces["Interaction Interfaces (Thin Clients)"]
        GUI["GUI Mode (Qt 6 / QML)"]
        CLI["CLI Mode (astroforge)"]
        AI["AI Mode (MCP / Agent Adapter)"]
    end

    subgraph IPC["Hybrid IPC Layer"]
        GRPC["gRPC + Protobuf (Control & Events)"]
        SHM["Shared Memory (4K/8K Image Buffers)"]
    end

    subgraph Engine["Central AstroForge Engine (Headless C++20)"]
        Reg["Unified Operation Registry & Validator"]
        Auth["Permission & Path Sandbox"]
        Queue["Priority Job Scheduler"]
        VRAM["Model & VRAM Manager"]
        DB["SQLite State & Audit Log"]
    end

    subgraph Workers["AI Inference Runtime (Python 3.11+)"]
        Py["PyTorch / Diffusers (FLUX.2, SAM 2.1, BiRefNet, LaMa)"]
    end

    GUI <-->|Control/Events| GRPC
    GUI <-->|Zero-Copy Frames| SHM
    CLI <-->|Control/Events| GRPC
    AI <-->|Validated Tool Calls| GRPC

    GRPC --> Reg
    Reg --> Auth --> Queue
    Queue --> VRAM --> Py
    Py -->|Frames| SHM
    Queue <--> DB
```

### Job Execution & Progress Sequence
```mermaid
sequenceDiagram
    participant Client as GUI / CLI / AI
    participant Engine as AstroForge Engine
    participant Worker as Python GPU Worker
    participant SHM as Shared Memory

    Client->>Engine: SubmitOperation(image.generate, params)
    Engine->>Engine: Validate Schema & Permissions
    Engine-->>Client: JobAccepted(job_id)
    Client->>Engine: SubscribeJobEvents(job_id)
    Engine->>Worker: Dispatch(job_id, model, params)
    loop Every Diffusion Step
        Worker->>SHM: Write Preview Frame (optional)
        Worker-->>Engine: StepProgress(step, total, shm_handle)
        Engine-->>Client: JobProgressEvent(step, total, shm_handle)
    end
    Worker->>SHM: Write Final Output
    Worker-->>Engine: JobCompleted(artifact_id)
    Engine-->>Client: JobCompletedEvent(artifact_id, path)
```

---

## 11. Technical Trade-offs and Unresolved Decisions

### Key Trade-offs
- **Process Separation vs. In-Process DLL**: Process separation adds ~0.1–0.5 ms IPC overhead and requires lifecycle management (orphan/zombie cleanup on Windows), but is essential for crash isolation, headless daemon mode, and sharing one GPU/VRAM cache across GUI, CLI, and AI.
- **gRPC + Shared Memory vs. Pure HTTP/WebSocket**: gRPC + SHM is more complex to set up in CMake/Windows than a simple HTTP server, but eliminates base64/JSON serialization overhead for 4K+ image buffers.

### Unresolved Decisions (Require Benchmarking / Product Sign-off)
1. **Engine–Python Worker Boundary**: Should the Python 3.11+ runtime be **embedded** inside `astroforge-engine` via `pybind11`/C-API, or run as a **managed child process** communicating over gRPC/SHM? (Child process offers better GIL/crash isolation; embedded offers lower latency).
2. **Windows IPC Transport**: Benchmark `AF_UNIX` (Unix Domain Sockets on Windows 10+) vs. Windows Named Pipes (`\\.\pipe\astroforge-engine`) for gRPC reliability and permissions.
3. **Daemon Auto-Exit Policy**: Should a GUI-spawned Engine exit when the GUI closes, or linger for $N$ minutes to keep models warm for subsequent CLI/AI calls?
