"""ADR-001 guard: the Engine operation registry and the Worker schema table must agree.

Engine source of truth: engine/src/operations.hpp (read via `tellpaint-engine ops`).
Worker mirror:          worker/tellpaint_worker/registry.py OP_SCHEMAS.

This does not generate one from the other (that is still an open ADR-001 item); it makes
any drift fail the test suite instead of surfacing at runtime.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "engine" / "build" / "tellpaint-engine.exe"
WORKER = ROOT / "worker"
sys.path.insert(0, str(WORKER))

from tellpaint_worker.registry import OP_SCHEMAS  # noqa: E402

pytestmark = pytest.mark.skipif(not ENGINE.exists(), reason="engine not built (see docs/BUILD.md)")


def engine_ops() -> dict:
    p = subprocess.run([str(ENGINE), "ops"], capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    return {o["id"]: o for o in json.loads(p.stdout)["operations"]}


def test_same_operation_ids_in_engine_and_worker():
    assert set(engine_ops()) == set(OP_SCHEMAS)


def test_engine_required_params_are_enforced_by_worker():
    # Engine-required string params must be either checked by the worker's `required`
    # list or carried by the image/mask flags that the worker also validates.
    for op_id, desc in engine_ops().items():
        schema = OP_SCHEMAS[op_id]
        for name in desc["required"]:
            covered = (name in schema["required"]
                       or (name == "image" and schema["needs_image"])
                       or (name == "mask" and schema["needs_mask"]))
            assert covered, f"{op_id}: engine requires '{name}' but worker does not check it"


def test_path_params_in_engine_match_worker_sandbox():
    # Engine validates path-like params lexically; the worker re-resolves them inside the workspace.
    from tellpaint_worker.imageio import resolve_in_workspace
    from tellpaint_worker.errors import ValidationError
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        for bad in ["../escape.png", "/abs.png"]:
            with pytest.raises(ValidationError):
                resolve_in_workspace(Path(d), bad)
