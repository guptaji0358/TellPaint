# AstroForge — Independent Components & Modular Deployment Architecture

**Date:** 2026-12-06  
**Status:** `RECOMMENDATION` (Architectural Planning & Research — No Implementation)  
**Extends:** [ui-engine-multi-interface-architecture.md](./ui-engine-multi-interface-architecture.md)

> [!NOTE]
> This document defines how AstroForge's separated UI, Engine, CLI, AI Bridge, and Python Workers are independently built, linked, packaged, versioned, deployed, and updated on Windows without monolithic rebuilds.

---

## 1. Independent Component Architecture

AstroForge is structured as a **modular ecosystem of 6 independently buildable and deployable components**, coupled only through versioned IPC contracts (`astroforge-contracts`):

| Component | Language / Stack | Role | Independent Lifecycle |
| :--- | :--- | :--- | :--- |
| **`astroforge-contracts`** | Protobuf / JSON Schema | Canonical operation, event, and SHM frame schemas. | Versioned independently (`v1.x`); consumed by all components. |
| **`astroforge-engine`** | C++20 (`QtCore`-free or `Qt6::Core`) | Headless core: operation registry, job queue, SQLite, VRAM manager. | Builds & deploys without QtGui/QML or Python ABI. |
| **`astroforge-gui`** | C++20 + Qt 6 / QML | Desktop UI, canvas, previews, settings. | Rebuilt/updated for UI changes without touching Engine or Workers. |
| **`astroforge-cli`** | C++20 | Terminal client (`astroforge`) for scripting & automation. | Single-purpose binary; rebuilt/updated independently. |
| **`astroforge-ai`** | C++20 (or lightweight MCP service) | MCP / AI agent bridge with permission & sandbox gates. | Updated as AI tool protocols evolve without touching Engine. |
| **`astroforge-workers`** | Python 3.11+ / PyTorch / Diffusers | GPU inference workers (`diffusion`, `vision`/`segmentation`). | Isolated Python runtimes; updated independently of C++ binaries. |

---

## 2. Executable and Library Dependency Architecture

To avoid both **DLL Hell** and **massive disk duplication** (e.g., duplicating OpenCV, gRPC, or CUDA across 4+ directories), dependencies are tiered into three placement strategies:

| Tier | Placement Strategy | Examples | Rationale |
| :--- | :--- | :--- | :--- |
| **Tier 1: Component-Private** | Bundled inside the component's own folder (`GUI/`, `CLI/`, `AI/`). | `Qt6Quick.dll`, `Qt6Qml.dll`, `qml/` plugins (in `GUI/`); `CLI11` (in `CLI/`). | Only one component uses them; isolates UI framework upgrades. |
| **Tier 2: Shared C++ Runtime** | Placed in a common `Libraries/` directory, resolved via Windows probing/launcher. | `grpc++`, `protobuf`, `abseil`, `openssl`, `sqlite3`, `opencv_world`, `libvips`, MSVC CRT. | Shared by Engine, GUI, CLI, and AI; saves ~200–400 MB and ensures ABI consistency. |
| **Tier 3: Heavy AI / GPU Runtime** | Placed in `Runtime/python/` or `Workers/shared/` (or system CUDA). | Python 3.11+ stdlib, `torch`, `cuda` / `cudnn` DLLs, `diffusers`, `transformers`. | Multi-gigabyte footprint (3–6 GB); must never be duplicated per worker or coupled to C++ binaries. |

---

## 3. Dynamic vs. Static Linking Analysis

| Target / Library | Recommended Linking | Technical Justification |
| :--- | :--- | :--- |
| **Qt 6 (`Qt6Core`, `Qt6Gui`, `Qt6Quick`)** | **Dynamic (`.dll`)** | Required for LGPLv3 compliance (unless using commercial Qt), QML plugin loading, and standard `windeployqt` workflows. |
| **`astroforge-cli`** | **Static (`.lib`)** for internal/small deps (`CLI11`, `contracts`, `zlib`) | Produces a fast-starting, near-standalone CLI binary with minimal DLL lookup overhead. |
| **`gRPC` / `Protobuf` / `OpenSSL`** | **Dynamic (`.dll`)** in `Libraries/` (or Static per-binary if size <20 MB) | Dynamic in `Libraries/` avoids 4× duplication of ~30 MB+ gRPC/Abseil/OpenSSL stacks across GUI, Engine, CLI, and AI. |
| **`OpenCV` / `libvips`** | **Dynamic (`.dll`)** in `Libraries/` | Large image-processing libraries; dynamic linking keeps Engine and Worker binaries small and `libvips` LGPL-compliant. |
| **`astroforge-contracts`** | **Static (`.lib`)** | Lightweight generated Protobuf/gRPC stubs; static linking avoids extra `.dll` versioning friction. |

---

## 4. Python Worker Packaging Strategy

**Confirmed/Recommended Boundary:** Do **not** embed `python311.dll` inside `astroforge-engine`. Running Python workers as **independent child processes** isolates the C++ Engine from Python's GIL, PyTorch/CUDA segfaults, and Python ABI upgrades.

| Packaging Option | Build Speed | Update Speed | Startup Time | Verdict |
| :--- | :--- | :--- | :--- | :--- |
| **Portable Python (`python-build-standalone`) + `uv` lockfile (`--onedir`)** | Instant (no compilation) | **Fast** (update only changed `.py` or wheel) | Fast (~0.3–0.8 s) | **Recommended**: Ideal for PyTorch/Diffusers; supports shared `torch`/CUDA layer across workers. |
| **Nuitka** | Very Slow (minutes–hours for Torch) | Slow (full recompile) | Fast | **Alternative**: Useful only if source-code obfuscation of proprietary orchestration is required. |
| **PyInstaller (`--onefile` / `--onedir`)** | Medium | Slow (repacks large archive) | Slow (`--onefile` unpacks to `%TEMP%`) | **Rejected for Workers**: `--onefile` startup penalty and 3+ GB archive repacking are poor fits for PyTorch. |

---

## 5. Modular Build Architecture

- **Build System**: **CMake (3.25+)** + **Ninja** + **vcpkg** (manifest mode with binary caching).
- **Independent Build Trees**:
  - Each C++ component (`engine`, `gui`, `cli`, `ai-bridge`) has its own `CMakeLists.txt` and can be configured/built in its own `build/<component>/` directory.
  - `astroforge-contracts` is built/installed first as a local CMake package (`find_package(astroforge_contracts CONFIG REQUIRED)`).
- **Incremental & Isolated Rebuilds**:
  - Editing QML or `astroforge-gui` C++ code triggers **only** `cmake --build build/gui` via Ninja.
  - `vcpkg` binary caching (`VCPKG_BINARY_SOURCES`) ensures `gRPC`, `OpenCV`, and `Qt6` are never rebuilt from source when a single component's build directory is cleaned.

---

## 6. Modular Deployment Architecture

### Conceptual Installation Layout (Windows)
```text
AstroForge/
├── Engine/
│   └── astroforge-engine.exe
├── GUI/
│   ├── astroforge-gui.exe
│   ├── Qt6Core.dll, Qt6Quick.dll, ...
│   └── qml/
├── CLI/
│   └── astroforge.exe
├── AI/
│   └── astroforge-mcp.exe
├── Workers/
│   ├── shared-py/          # Portable Python 3.11+ + PyTorch + CUDA runtime
│   ├── diffusion/          # FLUX.2, HiDream, OmniGen2 worker scripts & venv overlay
│   └── vision/             # SAM 2.1, BiRefNet, LaMa, Real-ESRGAN worker scripts
├── Libraries/              # Shared C++ DLLs (gRPC, Protobuf, OpenCV, libvips, SQLite)
├── Models/                 # Downloaded weights (shared across Engine & Workers)
├── Config/                 # config.toml, components.json (runtime discovery manifest)
└── Logs/                   # Structured per-component logs
```

### Runtime Discovery
- **DLL Resolution**: Each executable (`Engine/`, `GUI/`, `CLI/`, `AI/`) uses a Windows application manifest (`<probing privatePath="..\Libraries"/>`) or calls `SetDllDirectoryW` at startup to resolve `AstroForge/Libraries/` without polluting the global Windows `PATH`.
- **Component Discovery**: `Config/components.json` registers installed component paths, versions, and worker capabilities so `astroforge-engine` can locate `Workers/` and `astroforge-gui`/`astroforge` can locate `Engine/astroforge-engine.exe`.

---

## 7. Dependency & Version Management Strategy

- **Component SemVer**: Each component maintains its own `MAJOR.MINOR.PATCH` version.
- **IPC Contract Versioning**: `astroforge-contracts` enforces backward-compatible Protobuf evolution (additive fields only, `reserved` tags for deprecations).
- **Handshake Negotiation**: On connect, `GUI`/`CLI`/`AI` send `client_protocol_version` to `Engine`; the Engine validates compatibility and reports supported capabilities, allowing `GUI v1.3` to operate against `Engine v1.2`.

---

## 8. Component Update Strategy

- **Delta / Component-Level Updates**:
  - Updating `CLI` replaces only `CLI/astroforge.exe` (~5 MB).
  - Updating a Python worker script or `diffusers` version updates only `Workers/diffusion/` without touching `GUI/` or `Engine/`.
- **Safe Update Sequence**:
  1. Updater checks `Engine` status via IPC; if idle (or after draining active jobs), gracefully stops only the target component.
  2. Atomically swaps files (staging directory + rename) with rollback on failure.
  3. Restarts the updated component.

---

## 9. Complete Distribution Strategy

AstroForge supports **both** distribution models using the exact same internal directory layout:
1. **Modular Online Distribution**: A lightweight bootstrapper/updater installs `Engine` + selected interfaces (`GUI`, `CLI`, `AI`) and `Workers` on demand, downloading only what the user needs.
2. **Complete Offline Distribution**: A single installer (Inno Setup / MSIX / portable ZIP) bundling `Engine`, `GUI`, `CLI`, `AI`, `Libraries`, and `Workers/shared-py` into the same modular layout—preserving independent component boundaries for future delta updates.

---

## 10. Recommended Architecture Diagrams

### Modular Build & Deployment Dependency Graph
```mermaid
flowchart LR
    Contracts["astroforge-contracts (Protobuf/gRPC)"]
    Libs["Libraries/ (gRPC, OpenCV, libvips, SQLite)"]

    Contracts --> Engine["Engine/ (astroforge-engine.exe)"]
    Contracts --> GUI["GUI/ (astroforge-gui.exe + Qt6)"]
    Contracts --> CLI["CLI/ (astroforge.exe)"]
    Contracts --> AI["AI/ (astroforge-mcp.exe)"]

    Libs -.->|Dynamic Load| Engine
    Libs -.->|Dynamic Load| GUI
    Libs -.->|Dynamic Load| CLI
    Libs -.->|Dynamic Load| AI

    Engine -->|Spawns & Manages| Workers["Workers/ (Portable Python + PyTorch)"]
```

### Component Update & Isolation Flow
```mermaid
flowchart TB
    Updater["AstroForge Updater"] --> Check{"Component Changed?"}
    Check -->|CLI only| UpdCLI["Replace CLI/astroforge.exe (~5 MB)"]
    Check -->|GUI only| UpdGUI["Stop GUI -> Replace GUI/ (~80 MB) -> Restart GUI"]
    Check -->|Worker only| UpdW["Drain GPU Queue -> Update Workers/diffusion/ -> Resume"]
    Check -->|Engine| UpdEng["Drain All Jobs -> Stop Engine -> Replace Engine/ -> Restart"]
```

---

## 11. Technical Trade-offs and Unresolved Decisions

### Key Trade-offs
- **Shared `Libraries/` vs. Per-Component Bundling**: Sharing `gRPC`/`OpenCV` in `Libraries/` saves hundreds of megabytes and speeds up builds, but requires strict ABI compatibility (same MSVC toolset & vcpkg triplet) across all C++ components.
- **Portable Python (`--onedir`) vs. Nuitka**: Portable Python enables instant iteration and modular wheel updates, at the cost of shipping readable `.py` source files.

### Unresolved Decisions
1. **Single Shared `Workers/shared-py/` vs. Per-Worker Venvs**: Whether `diffusion` and `vision` workers can share one PyTorch/CUDA environment (saving ~4 GB) without dependency version conflicts (e.g., `transformers` or `timm` pinning).
2. **MSVC / vcpkg Triplet Policy**: Confirming `x64-windows` (dynamic CRT + dynamic libs in `Libraries/`) vs. `x64-windows-static` for `CLI`.
3. **Updater Mechanism**: Selecting between a custom lightweight C++ updater, MSIX app-installer, or WinGet/Scoop manifest integration.
