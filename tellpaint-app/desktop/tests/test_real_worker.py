"""End-to-end through the real worker subprocess using only the labelled procedural test backend.

No model weights, no GPU, no inference: procedural-test is a deterministic CPU image generator.
"""
import json
import time

from tellpaint_desktop import __main__ as entry
from tellpaint_desktop.bridge import Bridge


def _pump_until(bridge, predicate, timeout=60.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        bridge.pumpEvents()
        if predicate(json.loads(bridge.snapshotJson)):
            return json.loads(bridge.snapshotJson)
        time.sleep(0.05)
    raise AssertionError("condition not reached: " + bridge.snapshotJson[:500])


def test_real_worker_capabilities_diagnostics_generate_and_shutdown(tmp_path):
    controller, error = entry._make_controller(entry.sys.executable, entry.WORKER_DIR, tmp_path)
    assert error == "" and controller is not None
    bridge = Bridge(controller, startup_error=error)
    bridge.start()
    try:
        s = _pump_until(bridge, lambda s: s["backends"] and s["resourcesReported"])
        names = {b["name"] for b in s["backends"]}
        assert {"flux2-klein-4b", "procedural-test"} <= names
        flux = next(b for b in s["backends"] if b["name"] == "flux2-klein-4b")
        assert flux["selectable"] is False  # never offered without real hardware validation
        assert s["generateBackends"] == ["procedural-test"]

        out = json.loads(bridge.submitGeneration("test pattern", 64, 64, "7", "procedural-test"))
        assert out["errors"] == [] and out["job_id"]
        s = _pump_until(bridge, lambda s: s["jobs"] and s["jobs"][-1]["state"] in ("completed", "failed"))
        job = s["jobs"][-1]
        assert job["state"] == "completed", job
        assert job["artifacts"] and job["artifacts"][0].endswith(".png")
    finally:
        bridge.shutdown()
    report = json.loads(bridge.snapshotJson)["shutdown"]
    assert report["worker_exited_cleanly"] is True
    assert controller.t.alive() is False
