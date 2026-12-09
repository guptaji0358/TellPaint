"""ADR-001 guard: the Engine and the Worker must both be generated from contracts/operations.json.

- Generated files are up to date (drift check; regenerate with `python contracts/generate_contracts.py`).
- The Engine binary's `ops` output equals the canonical spec.
- The Worker's OP_SCHEMAS equals the canonical spec.
- Engine-required params are enforced by the Worker (or by its image/mask flags).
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
sys.path.insert(0, str(ROOT / "contracts"))

from generate_contracts import check as contract_drift, load_spec  # noqa: E402
from tellpaint_worker.registry import OP_SCHEMAS  # noqa: E402
from tellpaint_worker.operations_generated import PATH_PARAMS  # noqa: E402

SPEC = load_spec()
ENGINE_OPS_SPEC = {op["id"]: op for op in SPEC["operations"]}
requires_engine = pytest.mark.skipif(not ENGINE.exists(), reason="engine not built (see docs/BUILD.md)")


def engine_ops() -> dict:
    p = subprocess.run([str(ENGINE), "ops"], capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    return {o["id"]: o for o in json.loads(p.stdout)["operations"]}


def test_generated_files_match_canonical_spec():
    problems = contract_drift(SPEC)
    assert not problems, "\n".join(problems)


def test_worker_schema_is_derived_from_spec():
    expected = {op["id"]: {"required": op["worker_required"], "needs_image": op["needs_image"],
                           "needs_mask": op["needs_mask"]} for op in SPEC["operations"]}
    assert OP_SCHEMAS == expected


def test_worker_path_params_match_spec():
    assert list(PATH_PARAMS) == SPEC["path_params"]


@requires_engine
def test_engine_ops_equal_canonical_spec():
    ops = engine_ops()
    assert set(ops) == set(ENGINE_OPS_SPEC)
    tiers = SPEC["tiers"]
    for op_id, op in ENGINE_OPS_SPEC.items():
        assert ops[op_id]["tier"] == tiers[op["tier"]], op_id
        assert ops[op_id]["required"] == op["engine_required"], op_id


def test_engine_required_params_are_enforced_by_worker():
    # Engine-required string params must be checked by the worker's `required` list or carried by the
    # image/mask flags that the worker also validates.
    for op_id, op in ENGINE_OPS_SPEC.items():
        schema = OP_SCHEMAS[op_id]
        for name in op["engine_required"]:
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
