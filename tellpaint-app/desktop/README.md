# TellPaint desktop GUI

PySide6 + QML front end over the framework-neutral `AppController` (`tellpaint-app/worker/tellpaint_worker/app_controller.py`).
Python owns application logic; QML owns presentation; the worker subprocess is the only execution boundary.

## Run (development)

From `tellpaint-app/desktop`:

```powershell
pip install "PySide6>=6.6" pytest
python -m tellpaint_desktop
```

The app starts the real worker with `sys.executable -m tellpaint_worker` in `tellpaint-app/worker`.
Generated files go to `TELLPAINT_WORKSPACE` if set, otherwise `./tellpaint-workspace`.

## Test

```powershell
python -m pytest tests
```

Tests use an offscreen Qt platform, an in-memory transport for bridge logic, and the real worker for the
`procedural-test` backend only (no weights, no GPU, no inference).

## Layout

- `tellpaint_desktop/__main__.py` — launch entry point, worker startup, error reporting.
- `tellpaint_desktop/bridge.py` — `Bridge` QObject: one JSON snapshot to QML; intents for refresh, generate, cancel, shutdown.
- `tellpaint_desktop/qml/` — `Main.qml` (navigation, startup error, worker status), `GeneratePage.qml`, `BackendsPage.qml`, `ResourcesPage.qml`.

## Edit workspace

The **Edit** page (`qml/EditorPage.qml`, backed by `editor.py` and `canvas.py`) opens an image (copied into
`<workspace>/inputs/`; the original is never modified), shows it with fit/100%/zoom/wheel-zoom/pan, paints and erases a
mask in original-image pixel coordinates (undo/redo/clear/reset, adjustable brush, visibility toggle), and submits
the deterministic classical operations (`image.inpaint`, `denoise`, `upscale`, `adjust`, `outpaint`) to the worker
through `AppController.edit`. Results land in `<workspace>/outputs/` and can be previewed, exported (PNG/JPEG/WebP/BMP/TIFF)
or used as the next input. Limitation: these are classical OpenCV operations, not generative AI editing.
