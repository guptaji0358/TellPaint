"""Launch: ``python -m tellpaint_desktop`` (any working directory, once ``tellpaint-worker`` and ``tellpaint-desktop`` are installed).

Startup order: build the transport to the real worker (``python -m tellpaint_worker``, same interpreter),
wrap it in ``AppController``, expose it to QML through ``Bridge``, then show the window. Startup failures are
shown inside the window instead of crashing silently.
"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent  # tellpaint-app/desktop
WORKER_DIR = HERE.parent / "worker"            # source-checkout fallback only; never the working directory
QML_MAIN = HERE / "tellpaint_desktop" / "qml" / "Main.qml"
INSTALL_HINT = "Install both packages: pip install -e tellpaint-app/worker -e tellpaint-app/desktop"


def locate_worker_root() -> tuple[str | None, str]:
    """Return (import_root, error). ``import_root`` is the directory that contains the ``tellpaint_worker`` package
    this process will import, so the worker subprocess loads exactly the same code. Independent of the cwd.

    Order: an installed or editable ``tellpaint-worker``; otherwise the sibling ``worker`` directory of a source
    checkout (development convenience)."""
    spec = importlib.util.find_spec("tellpaint_worker")
    if spec is not None and spec.origin:
        return str(Path(spec.origin).resolve().parent.parent), ""
    if (WORKER_DIR / "tellpaint_worker").is_dir():
        sys.path.insert(0, str(WORKER_DIR))
        return str(WORKER_DIR), ""
    return None, f"The tellpaint-worker package was not found. {INSTALL_HINT}"


def _make_controller(python: str, worker_dir: Path | str | None, workspace: Path):
    """Return (controller, error_text). Never raises: the GUI shows the error instead.

    ``worker_dir=None`` locates the worker through the import system (the normal, installed case)."""
    if worker_dir is None:
        root, err = locate_worker_root()
        if root is None:
            return None, err
    else:
        root = str(worker_dir)
        if not (Path(root) / "tellpaint_worker").is_dir():
            return None, f"Worker package not found at {root}. {INSTALL_HINT}"
        if root not in sys.path:
            sys.path.insert(0, root)
    try:
        from tellpaint_worker.app_controller import AppController, SubprocessTransport

        transport = SubprocessTransport(python, root)
        return AppController(transport, str(workspace)), ""
    except (OSError, ImportError) as e:
        return None, f"Could not start the worker ({type(e).__name__}): {e}. {INSTALL_HINT}"


def attach_editor(engine, bridge):
    """Expose ``bridge`` and the image-editing workspace (``editor`` + ``image://mask``) to QML."""
    from tellpaint_desktop.editor import EditorBridge, MaskImageProvider

    editor = EditorBridge(bridge)
    engine.addImageProvider("mask", MaskImageProvider(editor))
    engine.rootContext().setContextProperty("bridge", bridge)
    engine.rootContext().setContextProperty("editor", editor)
    engine._tp_editor = editor  # keep the Python object alive as long as the engine
    return editor


def main(argv: list[str] | None = None) -> int:
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine

    from tellpaint_desktop.bridge import Bridge, default_workspace

    app = QGuiApplication(sys.argv if argv is None else argv)
    app.setApplicationName("TellPaint")

    workspace = default_workspace()
    controller, error = _make_controller(sys.executable, None, workspace)
    bridge = Bridge(controller, startup_error=error)

    engine = QQmlApplicationEngine()
    attach_editor(engine, bridge)
    engine.load(QUrl.fromLocalFile(str(QML_MAIN)))
    if not engine.rootObjects():
        print("TellPaint: QML failed to load; see the messages above.", file=sys.stderr)
        return 1

    # Closing the window starts a non-blocking shutdown (QML ``onClosing``); the app exits when the bridge says the
    # worker is gone. ``aboutToQuit`` is only a bounded safeguard for exits that bypass the window (session end).
    bridge.quitRequested.connect(app.quit)
    app.aboutToQuit.connect(bridge.shutdown)
    bridge.start()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
