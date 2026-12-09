"""Small admin CLI. Never prints credentials; only ``preflight submit`` and ``validate submit`` start a GPU check here.

    python -m tellpaint_worker.remote doctor | preflight ... | validate ... | train-noop-test [--workspace DIR]
    python -m tellpaint_worker.remote authorize KEY --state-dir DIR --approve-gpu-quota   # allow ONE run of one request
    python -m tellpaint_worker.remote reconcile list --state-dir DIR
    python -m tellpaint_worker.remote reconcile clear KEY --state-dir DIR --confirm-no-active-run
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from ..errors import TellPaintError
from . import ledger
from .config import load_config, redact
from .providers import make_provider


CONFIRM = "--confirm-no-active-run"


def _manage(cmd: str, args: list[str], cfg) -> int:
    """authorize / reconcile. Local files only: no provider is contacted."""
    ap = argparse.ArgumentParser(prog=f"tellpaint_worker.remote {cmd}", allow_abbrev=False)
    if cmd == "reconcile":
        ap.add_argument("action", choices=["list", "clear"])
        ap.add_argument("key", nargs="?")
        ap.add_argument(CONFIRM, action="store_true", dest="confirmed")
    else:
        ap.add_argument("key")
        ap.add_argument(ledger.APPROVE, action="store_true", dest="approved")
    ap.add_argument("--state-dir", default=cfg.state_dir, help="as printed in the error that sent you here")
    a = ap.parse_args(args)
    if not a.state_dir:
        ap.error("--state-dir is required")
    state = Path(a.state_dir)
    if a.key and not (a.key.isascii() and a.key.isalnum()):
        ap.error("invalid job key")
    if cmd == "authorize":
        if not a.approved:
            print(json.dumps({"authorized": False, "reason": f"add {ledger.APPROVE} to allow one GPU run"}))
            return 2
        ledger.authorize(state, a.key)
        print(json.dumps({"authorized": True, "key": a.key, "runs": 1, "valid_seconds": ledger.GRANT_TTL_S}))
        return 0
    if a.action == "list":
        jobs = []
        for p in sorted(state.glob("*.json")):
            try:
                jobs.append({"key": p.stem, "state": ledger.load(state, p.stem)["state"]})
            except TellPaintError:
                jobs.append({"key": p.stem, "state": "unreadable"})
        print(json.dumps({"jobs": jobs, "locks": [p.stem for p in sorted(state.glob("*.lock"))]}))
        return 0
    if not a.key or not a.confirmed:
        print(json.dumps({"cleared": False, "reason": f"need a KEY and {CONFIRM}: check the provider's run page first"}))
        return 2
    found = []
    for p in (ledger.record_path(state, a.key), state / f"{a.key}.lock", ledger.grant_path(state, a.key)):
        if p.exists():
            if p.suffix == ".json" and p.parent == state:  # keep the old record for reference
                p.replace(state / f"{a.key}.{int(time.time())}.cleared")
            else:
                p.unlink()
            found.append(p.name)
    print(json.dumps({"cleared": bool(found), "removed": found}))
    return 0 if found else 1


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "doctor"
    try:
        cfg = load_config()
        if cmd == "preflight":  # Kaggle only; see preflight_cli (starts nothing without explicit approval)
            from .preflight_cli import main as preflight
            return preflight(argv[2:], cfg)
        if cmd == "validate":  # Kaggle only; see validation_cli (starts nothing without explicit approval)
            from .validation_cli import main as validation
            return validation(argv[2:], cfg)
        if cmd == "loadtest":  # Task 15 Kaggle load test; see loadtest_cli (starts nothing without two explicit grants)
            from .loadtest_cli import main as loadtest
            return loadtest(argv[2:], cfg)
        if cmd in ("authorize", "reconcile"):
            return _manage(cmd, argv[2:], cfg)
        prov = make_provider(cfg)
        if cmd == "doctor":
            if prov is None:
                print(json.dumps({"provider": "none", "ready": False, "reason": "not configured"}))
                return 1
            ok, why = prov.check()
            print(json.dumps({"provider": prov.name, "ready": ok, "reason": redact(why), "capabilities": prov.capabilities.to_dict()}))
            return 0 if ok else 1
        if cmd == "train-noop-test":  # exercises the training path end to end with the no-model trainer
            from .training import TrainingSpec, run_training
            if prov is None:
                print("remote provider not configured", file=sys.stderr)
                return 1
            # a stable workspace: the same command must find its earlier record instead of submitting again
            ws = Path(argv[argv.index("--workspace") + 1]) if "--workspace" in argv else Path.home() / ".tellpaint" / "train-noop"
            res = run_training(prov, cfg, ws, TrainingSpec("noop-test", {"steps": 3}))
            print(json.dumps(res))
            return 0
        print("usage: python -m tellpaint_worker.remote doctor|train-noop-test|preflight|validate|authorize|reconcile", file=sys.stderr)
        return 2
    except TellPaintError as e:
        print(json.dumps({"error": e.to_dict()}))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
