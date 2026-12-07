# AstroForge — Automatic Python Delegation & Asynchronous Background Execution Architecture

**Date:** 2026-12-06  
**Status:** `RECOMMENDATION` (Architectural Planning & Research — No Implementation)  
**Scope:** Task delegation policy, detached Python execution on Windows, Claude Code idle/resumption mechanics, structured result protocols, security boundaries, and credit optimization.

> [!IMPORTANT]
> This document strictly distinguishes **Verified Claude Code Capabilities** (checked against official `code.claude.com` / `docs.anthropic.com` documentation) from **Proposed External Mechanisms**. Writing a completion file alone does **not** automatically wake an idle or exited Claude Code session.

---

## 1. Automatic Python Delegation Architecture

**Core Principle:** Claude acts as the **Planner, Architect, and Reviewer**; local Python acts as the **Deterministic Executor**.

- **Claude's Role**: Decompose the request, generate a self-contained task script, launch it detached, remain completely idle (zero polling), and review the compact structured summary upon completion.
- **Python's Role**: Execute repetitive, mechanical, data-heavy, or long-running workloads locally, aggregate/summarize outputs, write a compact JSON result, and trigger completion notification.

---

## 2. Delegation Eligibility & Decision Policy

Claude evaluates each subtask against a **Delegation Decision Matrix** without asking for user approval on routine, non-destructive workloads:

| Delegate to Python Automatically | Retain in Claude (Do Not Delegate) |
| :--- | :--- |
| Repetitive/duplicate file or directory transforms | Architectural design & trade-off analysis |
| Batch validation, linting, or test-suite runs | Complex debugging requiring iterative reasoning |
| Large-volume data extraction, parsing, or aggregation | Ambiguous requirements needing user clarification |
| Deterministic image/asset/JSON/CSV processing | Trivial 1–2 tool lookups (script overhead > direct call) |
| Long-running builds, benchmarks, or model checks | Destructive/external actions without explicit approval |

---

## 3. Temporary Script Generation Architecture

Every delegated task generates an ephemeral, self-contained script:
- **Location**: `%TEMP%\astroforge_tasks\<task_id>\run.py` (never inside the project source tree).
- **Mandatory Structure**:
  - `TASK_ID`: UUID or timestamped slug.
  - **Explicit I/O**: `--input <path>` and `--output <dir>/result.json`.
  - **Timeout & Watchdog**: Internal `signal`/timer or supervisor-enforced `timeout_seconds`.
  - **Structured Logging**: Writes verbose logs to `<dir>/execution.log` (never dumped to stdout/Claude context).
  - **Cleanup**: Deleted automatically after Claude validates `result.json` (or retained on failure for inspection).

---

## 4. Windows Background Process Execution

To ensure Python runs independently without keeping Claude attached:
- **Detached Launch (Windows)**:
  - `subprocess.Popen(..., creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW, close_fds=True)`
  - Redirects `stdin/stdout/stderr` to `DEVNULL` / log files so no console handle blocks the parent shell.
- **Alternative**: Windows Task Scheduler (`schtasks`) for scheduled/delayed jobs, or a lightweight **Supervisor Wrapper** (`supervisor.py` / PowerShell) that launches `run.py`, waits for its exit code, and triggers session resumption.

---

## 5. Claude Idle Behaviour (Critical Requirement)

Once the background process is launched, **Claude must**:
- **Never** poll with `sleep`, `while` loops, or repeated `read_file` checks.
- **Never** request periodic progress updates.
- **Return control immediately** after confirming the background PID/task ID was launched.

---

## 6. Completion Notification & Session Resumption (Verified vs. Proposed)

### Verified Claude Code Capabilities
1. **In-Session Background Tasks (`run_in_background: true`)**:
   - *Verified*: Claude Code natively supports background Bash commands; when they finish or fail, Claude Code pushes a notification into the **currently active** session context.
   - *Limitation*: If the user's session is closed, or if a process is detached outside Claude Code's built-in bash runner, no native file-watcher wakes Claude.
2. **Session Resumption (`claude --resume`)**:
   - *Verified*: Claude Code persists sessions to `~/.claude/projects/<slug>/<session-id>.jsonl` and supports `claude --resume <session_id> "<prompt>"` (and `claude -p --resume <session_id> "<prompt>"` in headless mode) to inject a new turn into an existing session.
3. **Lifecycle Hooks (`SessionStart`, `Stop`, `PostToolUse`)**:
   - *Verified*: Hooks execute *inside* Claude Code's lifecycle, not as an external OS daemon watching arbitrary files while Claude is idle.

### Proposed External Resumption Architecture (For Truly Detached Tasks)
Because writing a file does **not** wake an idle/exited session, automatic resumption requires a **lightweight external Supervisor**:
1. Claude launches `supervisor.py` detached with `(task_id, session_id, script_path, timeout)`.
2. Claude ends its turn and remains idle (zero tokens/context consumed).
3. `supervisor.py` waits synchronously (zero LLM cost) for `run.py` to exit, enforces timeout, and verifies `result.json`.
4. Upon completion, `supervisor.py` invokes:
   `claude -p --resume <session_id> "Task <task_id> finished. Review <result_json_path>."` (or sends a Windows Toast notification if the user prefers manual `--resume`).

---

## 7. Structured Task & Result Protocol

Python writes a compact `result.json` (<1 KB) so Claude never ingests raw logs or large datasets:

```json
{
  "task_id": "af-20261206-001",
  "status": "success",
  "exit_code": 0,
  "duration_sec": 42.7,
  "summary": "Processed 1,240 files; 0 errors; 3 warnings.",
  "artifacts": ["C:/Users/.../AppData/Local/Temp/astroforge_tasks/af-20261206-001/report.csv"],
  "log_path": "C:/Users/.../AppData/Local/Temp/astroforge_tasks/af-20261206-001/execution.log",
  "requires_human_action": false,
  "error": null
}
```

---

## 8. Error Handling & Recovery

- **Timeout**: Supervisor terminates the process tree (`taskkill /PID <pid> /T /F` on Windows) and writes `status: "timeout"` to `result.json`.
- **Crash / Non-Zero Exit**: Supervisor captures the tail of `execution.log` (last 20 lines) into `error.details` so Claude can diagnose without reading megabytes of logs.
- **Duplicate Prevention**: Lockfile (`<task_id>.lock`) with PID check prevents duplicate execution.

---

## 9. Security & Execution Boundaries

- **Filesystem Scope**: Scripts receive explicit `--allowed-root <workspace>` and write outputs only to `%TEMP%\astroforge_tasks\<task_id>\`.
- **No Unbounded Destructive Ops**: Tasks involving `git push`, deleting workspace files, or modifying system config are **excluded** from automatic delegation and require explicit user confirmation.
- **Audit Log**: Every delegated task appends `{task_id, timestamp, script_hash, status}` to a local audit log.

---

## 10. Claude Credit Optimization Strategy

| Optimization | Impact | Mechanism |
| :--- | :--- | :--- |
| **Zero Polling** | Eliminates 5–30+ wasted turns per long job | Detached execution + external supervisor |
| **Compact `result.json`** | Saves 80–99% input tokens | Python aggregates/summarizes; Claude reads <1 KB |
| **Single-Pass Delegation** | Avoids repeated tool-call roundtrips | One script replaces 20+ individual file/shell calls |
| **Triviality Threshold** | Prevents wasted script-gen tokens | Direct tool calls used for <3 simple operations |

---

## 11. Complete Architecture Diagram

```mermaid
sequenceDiagram
    participant User
    participant Claude as Claude Code (Planner/Reviewer)
    participant Sup as External Supervisor (Windows Detached)
    participant Py as Task Script (run.py)

    User->>Claude: Request (e.g., batch validate 500 files)
    Claude->>Claude: Evaluate Delegation Policy -> Eligible
    Claude->>Sup: Launch detached (task_id, session_id, run.py)
    Claude-->>User: "Delegated task_id; idle until completion."
    Note over Claude: Claude is IDLE (0 tokens, 0 polling)

    Sup->>Py: Spawn & monitor (timeout enforced)
    Py->>Py: Execute workload, write execution.log
    Py-->>Sup: Exit code + compact result.json
    Sup->>Claude: Trigger resume (claude -p --resume <session_id> ...)
    Claude->>Claude: Read result.json (<1 KB), validate, cleanup %TEMP%
    Claude-->>User: Final concise report
```

---

## 12. Technology Comparison & Final Recommendations

| Mechanism | Pros | Cons | Verdict |
| :--- | :--- | :--- | :--- |
| **Claude `run_in_background: true`** | Built-in, zero external setup | Tied to active session; doesn't survive session exit | **Use for short/mid in-session tasks** |
| **Detached Python + External Supervisor + `claude --resume`** | Zero polling, survives session idle, exact timeout control | Requires lightweight supervisor wrapper | **Recommended for long/detached workloads** |
| **Windows Task Scheduler** | OS-native persistence | Heavyweight for ad-hoc ephemeral scripts | **Alternative for recurring cron-like jobs** |

---

## 13. Known Limitations & Unresolved Decisions

1. **Interactive TUI vs. Headless `--resume`**: `claude -p --resume <id>` runs a headless turn and exits; if the user has an interactive TUI open on the same session, concurrent writes to the JSONL transcript must be avoided (preferring `--resume` only when the interactive session is closed/idle, or using `run_in_background: true` when an interactive TUI is active).
2. **Supervisor Packaging**: Whether the supervisor should be a small standalone Python script or a compiled helper in `AstroForge/CLI/`.
3. **Cleanup Timing**: Immediate deletion of `%TEMP%\astroforge_tasks\<task_id>` vs. 24-hour TTL for post-mortem debugging.
