"""python -m astroforge_worker.remote.weights  plan [DIR] | check-source SRC | dataset SRC OUT --owner U | verify DIR

Local only: no command here downloads, uploads, contacts Kaggle or starts a job."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ...errors import AstroForgeError
from . import core, prepare


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="astroforge_worker.remote.weights", allow_abbrev=False)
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
                f'$env:ASTROFORGE_KAGGLE_WEIGHTS_DATASET = "{res["dataset"]}"',
                "python -m astroforge_worker.remote preflight dataset"]
        print(json.dumps(res, indent=1))
        return 0 if res["ok"] else 1
    except AstroForgeError as e:
        print(json.dumps({"ok": False, "error": e.to_dict()}))
        return 1
    except OSError as e:
        print(json.dumps({"ok": False, "error": {"code": "validation", "message": f"file system error: {e}"}}))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
