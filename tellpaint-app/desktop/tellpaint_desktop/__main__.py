"""Development launch: ``python -m tellpaint_desktop`` from ``tellpaint-app/desktop``.

Startup order: build the transport to the real worker (``python -m tellpaint_worker`` in ``tellpaint-app/worker``),
wrap it in ``AppController``, expose it to QML through ``Bridge``, then show the window. Startup failures are
shown inside the window instead of crashing silently.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent  # tellpaint-app/desktop
WORKER_DIR = HERE.parent / "worker"
QML_MAIN = HERE / "tellpaint_desktop" / "qml" / "Main.qml"


def _make_controller(python: str, worker_dir: Path, workspace: Path):
    """Return (controller, error_text). Never raises: the GUI shows the error instead."""
    if not (worker_dir / "tellpaint_worker").is_dir():
        return None, f"Worker package not found at {worker_dir}."
    try:
        from tellpaint_worker.app_controller import AppController, SubprocessTransport

        transport = SubprocessTransport(python, str(worker_dir))
        return AppController(transport, str(workspace)), ""
    except (OSError, ImportError) as e:
        return None, f"Could not start the worker ({type(e).__name__}): {e}"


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
    sys.path.insert(0, str(WORKER_DIR))  # so `tellpaint_worker` imports from the app entry point
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine

    from tellpaint_desktop.bridge import Bridge, default_workspace

    app = QGuiApplication(sys.argv if argv is None else argv)
    app.setApplicationName("TellPaint")

    workspace = default_workspace()
    controller, error = _make_controller(sys.executable, WORKER_DIR, workspace)
    bridge = Bridge(controller, startup_error=error)

    engine = QQmlApplicationEngine()
    attach_editor(engine, bridge)
    engine.load(QUrl.fromLocalFile(str(QML_MAIN)))
    if not engine.rootObjects():
        print("TellPaint: QML failed to load; see the messages above.", file=sys.stderr)
        return 1

    app.aboutToQuit.connect(bridge.shutdown)
    bridge.start()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
