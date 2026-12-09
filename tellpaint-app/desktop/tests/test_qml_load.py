"""QML loads offscreen against the real bridge with no QML warnings, and bindings reflect bridge state."""
import json
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtQml")
from PySide6.QtCore import QUrl  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402

from tellpaint_desktop.bridge import Bridge  # noqa: E402
from tellpaint_desktop import __main__ as entry  # noqa: E402

from test_bridge import CAPS, make  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QGuiApplication.instance() or QGuiApplication([])
    yield app


def load(bridge, qapp):
    warnings = []
    engine = QQmlApplicationEngine()
    engine.warnings.connect(lambda ws: warnings.extend(w.toString() for w in ws))
    engine.rootContext().setContextProperty("bridge", bridge)
    engine.load(QUrl.fromLocalFile(str(entry.QML_MAIN)))
    qapp.processEvents()
    return engine, warnings


def test_main_window_loads_without_qml_errors(qapp):
    bridge = Bridge(None, startup_error="offline test")
    engine, warnings = load(bridge, qapp)
    assert len(engine.rootObjects()) == 1, warnings
    assert warnings == [], warnings
    root = engine.rootObjects()[0]
    assert root.property("title") == "TellPaint"


def test_snapshot_property_is_readable_from_qml(qapp):
    bridge = Bridge(None, startup_error="offline test")
    engine, warnings = load(bridge, qapp)
    root = engine.rootObjects()[0]
    snap_value = root.property("snap")  # QML binding parses bridge.snapshotJson
    assert snap_value.toVariant()["startupError"] == "offline test"


def test_snapshot_change_emits_notify(qapp):
    bridge, t, c = make([CAPS])
    seen = []
    bridge.snapshotJsonChanged.connect(lambda: seen.append(1))
    bridge.pumpEvents()
    bridge.refreshBackends()
    assert seen  # backend refresh produces a snapshot notification
