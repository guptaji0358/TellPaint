---
name: app-to-website-replicator
description: Reverse-engineers an existing application codebase (desktop, CLI, mobile, or web) and creates a faithful, isolated website that reproduces its UI, design system, navigation, and functionality without modifying the original source files.
---

# App-to-Website Replicator

## 1. Skill Identity

- **Name:** `app-to-website-replicator`
- **Purpose:** Systematically inspect an existing application's complete codebase, extract its real architecture, UI, design tokens, workflows, and assets, and build a faithful, isolated website that reproduces the application's interface and functionality on the web.
- **When to Activate:**
  - The user asks to build a website, web companion, interactive web preview, or product/documentation site for an existing application in the repository.
  - The user wants an existing desktop, mobile, CLI, or GUI application faithfully represented or recreated for the browser.
- **Expected Input:**
  - An existing application repository (any language, UI toolkit, or architecture).
  - Optional user constraints (e.g., static vs. interactive web app, target directory name, deployment preferences).
- **Expected Output:**
  - A self-contained website implementation in an isolated directory (e.g., `website/`) with zero modifications to existing application files.
  - A clear summary mapping original application screens, features, assets, and any platform limitations that cannot run in a browser.

---

## 2. Strict Implementation Rules

Follow these rules without exception:

1. **Never assume the target application's technology stack.** Discover the language, UI framework, build system, and data layer directly from source files.
2. **Never blindly copy project-specific implementation details.** Do not hardcode frameworks, color values, file paths, or patterns from other projects. Every token, route, and behavior must come from the target codebase.
3. **Preserve the original application's source files.** Do not edit, refactor, rename, move, delete, or overwrite existing application source code, configs, dependencies, build files, or assets.
4. **Create the website in a separate location.** Isolate all website source, build scripts, and output inside a dedicated directory (e.g., `website/`).
5. **Preserve original application functionality.** Reproduce the real workflows, terminology, keyboard shortcuts, states, and data behaviors that exist in the source code.
6. **Do not introduce unrelated features.** Do not invent unimplemented roadmap items, fake installers, fabricated download links, or extraneous marketing fluff.
7. **Do not redesign the original interface.** Mirror the application's actual visual language (palette, surface hierarchy, typography, border radii, icon style, layout structure).
8. **Reuse existing assets where appropriate.** Copy usable icons, marks, and images from the application rather than redrawing them; convert native vector/icon definitions into clean web SVGs when needed.
9. **Avoid unnecessary dependencies.** Prefer vanilla HTML/CSS/JS or the minimal tooling required for the target site's interactivity; avoid heavy frameworks unless the website genuinely requires complex client-side state.
10. **Report limitations instead of fabricating functionality.** When native OS, filesystem, hardware, or privileged APIs cannot run in a browser, clearly document or simulate the UI state honestly and note the limitation.

---

## 3. Execution Methodology

### Step 1: Codebase Inspection & Stack Discovery
Inspect the repository root and directory tree before forming any plan:
1. List top-level files and directories to identify project boundaries (application source, UI layer, connectors/plugins, assets, build configs, docs).
2. Read the primary build/config files (e.g., `CMakeLists.txt`, `package.json`, `Cargo.toml`, `pyproject.toml`, `*.csproj`, `pubspec.yaml`, etc.) and `README.md` to determine:
   - Programming languages and runtime targets (Windows/macOS/Linux/cross-platform/web).
   - UI framework (e.g., Qt Quick/QML, Electron, Tauri, WinUI, SwiftUI, GTK, React, Flutter, etc.).
   - Third-party libraries and native extensions.
3. **Source wins over docs:** Treat current source code and config as the source of truth; use docs only as a map and verify every claim in code.

### Step 2: Application Architecture & State Discovery
Understand how the application works internally:
1. **Entry points & lifecycle:** Locate main entry points, window/shell initialization, and startup routines.
2. **Frontend–backend boundary:** Identify how UI components communicate with business logic (e.g., IPC, FFI, ViewModels, REST/WebSocket/loopback bridges, signals/slots, state stores).
3. **Data models & persistence:** Inspect schemas, settings keys, local databases, file formats, and storage locations.
4. **External integrations:** Check for CLI tools, browser extensions, local servers, or API clients.

### Step 3: UI, Navigation & Feature Inventory
Catalog every user-facing surface from the actual UI and theme source files:
1. **Screens & navigation:** List all windows, pages, tabs, modals, sidebars, toolbars, and overlays (including secondary surfaces like quick launchers, command palettes, or docks).
2. **Design system & theme tokens:** Locate the exact source definitions for:
   - Color palettes (dark/light/high-contrast modes, background, surface, card, hover, border, text, subtext, accent, semantic/status colors).
   - Typography (UI font, display/heading font, monospace font, sizes, weights, letter-spacing).
   - Geometry & effects (border radii, border widths, shadows, blur/glassmorphism, glow).
3. **Components & layouts:** Document recurring UI primitives (cards, list rows, grids, spatial views, search bars, context menus, detail panels).
4. **Interactions & shortcuts:** Record keyboard shortcuts, drag-and-drop behaviors, search/filter syntax, and state transitions.
5. **Known limits:** Note any disabled/placeholder features, platform constraints, or unfinished paths found in code.

### Step 4: Native-to-Web Translation & Comparison Matrix
Before writing code, map every discovered capability into one of four web translation strategies:

| Strategy | When to Use | Example |
|---|---|---|
| **1. Direct Web Implementation** | Logic can run natively in browser JS/CSS | Theme switching, search/tag filtering, view/layout switching, tab navigation, local state |
| **2. Interactive UI Simulation** | Feature depends on local OS/files, but its UI can be explored | Embedded interactive app-window preview with clickable sidebar, switchable views, and sample data matching real app models |
| **3. Faithful Documentation** | Feature is OS-specific (e.g., loopback bridge, native scanner, global hotkey) | Structured capability cards, shortcut tables, architecture/data-location specs grounded in source |
| **4. Explicit Placeholder / Limitation** | Required distribution/runtime artifact is absent from repo | Owner-reserved install/download placeholder; explicit note of browser/OS boundary |

Verify that every primary screen and workflow from the original app is accounted for in this matrix.

### Step 5: Website Architecture & Technology Selection
1. **Directory layout:** Create an isolated folder (e.g., `website/`) with clear separation between editable source (`src/`), build/preview scripts (`scripts/`), and generated output (`dist/`).
2. **Minimal tooling:**
   - For product/documentation sites with interactive app previews: static HTML + modular CSS (using custom properties for theme tokens) + vanilla ES modules/JS, plus a lightweight Node.js build & validation script (e.g., verifying internal links, asset paths, and `#anchor` targets) and local HTTP preview server.
   - For full web-app ports requiring complex client state: choose the lightest appropriate web stack without bloating dependencies.
3. **Information architecture:** Organize pages/routes around the application's actual mental model (e.g., Overview with interactive app preview, Features/Capabilities, Integrations/Connectors, Product Guide/Shortcuts/Data/Limits).

### Step 6: Asset Discovery, Reuse & Attribution
1. Search the application repository for icons, logos, SVGs, fonts, and images.
2. **Copy usable binaries byte-for-byte** (e.g., app icons, extension PNGs, brand marks) into the website's asset directory—never re-encode or degrade quality.
3. **Extract vector icons:** If the app defines icons in code (e.g., C++ SVG strings, icon fonts, component templates), build a clean SVG `<symbol>` sprite or inline SVG set using the same geometry, stroke width, and category color coding.
4. **Respect provenance:** For any third-party or attribution logos, preserve original files and record source/licensing metadata alongside them.

### Step 7: Faithful UI & Functional Implementation
1. **Theme & Token Parity:**
   - Map extracted theme tokens directly to CSS custom properties (`:root` and `[data-theme="light"]` / `[data-theme="dark"]`).
   - Persist theme preference in `localStorage` and sync `<meta name="theme-color">`.
   - Ensure sufficient contrast in both light and dark modes (adjusting category/accent shades if needed while keeping hue identity).
2. **Application Preview / UI Reproduction:**
   - Build an interactive application frame that mirrors the real window chrome, sidebar/nav, search bar, view-mode toggles, and content cards/rows.
   - Wire interactive controls (tab switching, search/filter, layout toggles) with accessible ARIA attributes (`aria-current`, `aria-expanded`, `aria-pressed`, keyboard support).
3. **Progressive Enhancement & Motion:**
   - Guard entrance/scroll animations behind a JS-ready class so content remains visible if scripts fail or are disabled.
   - Respect `@media (prefers-reduced-motion: reduce)` in both CSS and JS (`matchMedia`).
4. **Responsive Adaptation:**
   - Design for desktop-first parity with the native app, then add clean breakpoints (e.g., tablet and mobile) that collapse multi-column grids, convert sidebars into compact horizontal grids or drawers, and keep touch targets usable.

### Step 8: Testing, Validation & Verification
Run thorough checks before finishing:
1. **Build & link validation:** Run the build script and verify zero broken local asset paths, missing pages, or invalid `#anchor` references.
2. **Local preview & runtime check:** Serve the built output locally and verify:
   - Zero console errors or failed network requests.
   - Interactive app preview / controls switch views and update state properly.
   - Theme toggle works across all pages and persists on reload.
   - Responsive layouts render cleanly at desktop, tablet, and mobile widths without horizontal overflow.
   - Reduced-motion mode disables non-essential transitions.
3. **Original App vs. Website Accuracy Audit:**
   - Cross-check all displayed colors, fonts, screen names, keyboard shortcuts, file paths, and feature descriptions against the original source files.
   - Confirm no original repository files outside the website directory were modified.

---

## 4. Accuracy & Output Checklist

Before completing the task, verify:
- [ ] All findings came from direct inspection of the target codebase (no guessed stack or features).
- [ ] Original application files, configs, and assets are completely untouched.
- [ ] Website lives in an isolated directory with reproducible build/preview commands.
- [ ] UI reproduces the original application's visual tokens, screens, navigation, and terminology.
- [ ] Reusable application assets were preserved and properly integrated.
- [ ] Unimplementable native behaviors are honestly documented or simulated without fabrication.
- [ ] Build validation, link checks, and visual/interactive checks pass.
