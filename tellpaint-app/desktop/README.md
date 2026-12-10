# TellPaint desktop GUI

PySide6 + QML front end over the framework-neutral `AppController` (`tellpaint-app/worker/tellpaint_worker/app_controller.py`).
Python owns application logic; QML owns presentation; the worker subprocess is the only execution boundary.

## Install and launch

The desktop depends on the sibling `tellpaint-worker` package (declared in `desktop/pyproject.toml`); nothing is copied
and no `sys.path` or working-directory assumption is needed. From the repository's `tellpaint-app` directory:

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -e worker -e desktop          # worker core deps + PySide6; no torch/diffusers
python -m tellpaint_desktop               # or: tellpaint   (works from any directory)
```

Heavy inference dependencies are opt-in on the worker only: `pip install -e "worker[flux2]"`. PySide6 is never a
worker dependency. The GUI launches the worker as `python -P -m tellpaint_worker` with the same interpreter, using the
exact `tellpaint_worker` the GUI imported. Without installing, a source checkout still runs (the sibling `worker/`
directory is used as a fallback). Generated files go to `TELLPAINT_WORKSPACE` if set, otherwise `./tellpaint-workspace`.

## Reliability behaviour

- **Worker diagnostics**: worker stderr is drained on a background thread into a bounded (200 lines, 500 chars/line),
  credential-redacted log. Startup failure, unresponsive start (30 s) and unexpected exit show a banner with the exit
  code and recent stderr; active jobs fail with the same context. Environment variables are never logged.
- **Shutdown**: closing the window starts a non-blocking shutdown (overlay shown): active jobs are cancelled (3 s), the
  worker is asked to exit (2 s), and it is force-terminated only if it ignores both (then 2 s to confirm). Worst case
  about 7 s with a responsive UI; if the process cannot be killed the overlay offers "Quit anyway". `aboutToQuit`
  keeps a short blocking safeguard for exits that bypass the window.
- **Backend status**: Ready / Not installed / Dependencies missing / Weights missing / Hardware unavailable /
  Insufficient resources (measured GPU memory / RAM vs the backend's declared minimum; unmeasured never blocks) /
  Not validated on real hardware. AI backends are selectable only at Ready; the worker's own `allow_unvalidated`
  gate is unchanged.

## Test

```powershell
python -m pytest desktop/tests; python -m pytest worker/tests; python -m pytest tests
```

Tests use an offscreen Qt platform, in-memory and fake-subprocess transports, and the real worker for the
`procedural-test` backend only (no weights, no GPU, no inference). `tests/test_packaging.py` builds both packages
from a copy into an isolated target and uses them from an unrelated directory.

## Layout

- `tellpaint_desktop/__main__.py` — launch entry point, worker discovery, error reporting.
- `tellpaint_desktop/bridge.py` — `Bridge` QObject: one JSON snapshot to QML; intents for refresh, generate, cancel, shutdown.
- `tellpaint_desktop/qml/` — `Main.qml` (navigation, startup error, worker status), `GeneratePage.qml`, `BackendsPage.qml`, `ResourcesPage.qml`.

## Edit workspace

The **Edit** page (`qml/EditorPage.qml`, backed by `editor.py` and `canvas.py`) opens an image (copied into
`<workspace>/inputs/`; the original is never modified), shows it with fit/100%/zoom/wheel-zoom/pan, paints and erases a
mask in original-image pixel coordinates (undo/redo/clear/reset, adjustable brush, visibility toggle), and submits
the deterministic classical operations (`image.inpaint`, `denoise`, `upscale`, `adjust`, `outpaint`) to the worker
through `AppController.edit`. Results land in `<workspace>/outputs/` and can be previewed, exported (PNG/JPEG/WebP/BMP/TIFF)
or used as the next input. Limitation: these are classical OpenCV operations, not generative AI editing.
