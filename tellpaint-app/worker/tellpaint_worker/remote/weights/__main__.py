"""python -m tellpaint_worker.remote.weights  plan [DIR] | check-source SRC | dataset SRC OUT --owner U | verify DIR

Local only: no command here downloads, uploads, contacts Kaggle or starts a job."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ...errors import TellPaintError
from . import core, prepare


def _loadtest(args: list[str]) -> int:
    """Task 15. ``loadtest DIR [--out OUT] [--approve-gpu-quota]``. Without the flag: blocked report, no GPU."""
    from . import load_test
    ap = argparse.ArgumentParser(prog="tellpaint_worker.remote.weights loadtest", allow_abbrev=False)
    ap.add_argument("dir")
    ap.add_argument("--out", default="model_load_report")
    ap.add_argument("--approve-gpu-quota", action="store_true", dest="approved")
    a = ap.parse_args(args)
    rep = load_test.run(Path(a.dir), a.approved, Path(a.out))
    print(json.dumps({"overall_status": rep["overall_status"], "blockers": rep["blockers"],
                      "reports": [str(Path(a.out) / load_test.REPORT_JSON), str(Path(a.out) / load_test.REPORT_TXT)]}, indent=1))
    return 0 if rep["overall_status"] == "passed" else 1


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="tellpaint_worker.remote.weights", allow_abbrev=False)
    if len(argv) > 1 and argv[1] == "loadtest":
        return _loadtest(argv[2:])
    ap.add_argument("cmd", choices=["plan", "check-source", "dataset", "verify"])
    ap.add_argument("dir", nargs="?")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--owner")
    ap.add_argument("--slug", default=core.DEFAULT_SLUG)
    ap.add_argument("--wheels-dataset", default="", help="refused if equal to <owner>/<slug>")
    a = ap.parse_args(argv[1:])
    try:
        pin = core.load_pin()
        if a.cmd == "plan":
            print(json.dumps(prepare.plan(pin, Path(a.dir or ".")), indent=1))
            return 0
        if not a.dir:
            ap.error("a directory argument is required")
        if a.cmd == "check-source":
            res = prepare.check_source(Path(a.dir), pin)
            res.pop("sha256")
        elif a.cmd == "verify":
            res = core.validate_dataset(Path(a.dir), pin)
        else:
            if not a.out or not a.owner:
                ap.error("dataset needs SRC, OUT and --owner")
            res = {"ok": True, **prepare.build_dataset_dir(Path(a.dir), Path(a.out), a.owner, a.slug, pin, a.wheels_dataset)}
            res["next_steps_you_run"] = [
                f'kaggle datasets create -p "{res["dir"]}" -r zip -t',
                f"kaggle datasets status {res['dataset']}",
                f'$env:TELLPAINT_KAGGLE_WEIGHTS_DATASET = "{res["dataset"]}"',
                "python -m tellpaint_worker.remote preflight dataset"]
        print(json.dumps(res, indent=1))
        return 0 if res["ok"] else 1
    except TellPaintError as e:
        print(json.dumps({"ok": False, "error": e.to_dict()}))
        return 1
    except OSError as e:
        print(json.dumps({"ok": False, "error": {"code": "validation", "message": f"file system error: {e}"}}))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
