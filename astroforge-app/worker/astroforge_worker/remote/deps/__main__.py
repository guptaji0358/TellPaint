"""python -m astroforge_worker.remote.deps  lock | prepare DIR | verify DIR | simulate DIR | dataset DIR OUT --owner U --slug S
Dev-machine tool. Only `lock` and `prepare` use the network (PyPI, metadata/wheels only). Never starts a Kaggle job."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ...errors import AstroForgeError
from . import prepare as P
from .core import load_manifest, verify_wheelhouse


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="astroforge_worker.remote.deps")
    ap.add_argument("cmd", choices=["lock", "prepare", "verify", "simulate", "dataset", "show"])
    ap.add_argument("dir", nargs="?")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--manifest")
    ap.add_argument("--owner")
    ap.add_argument("--slug", default="af-flux2-wheels")
    a = ap.parse_args(argv[1:])
    try:
        m = load_manifest(a.manifest)
        if a.cmd == "lock":
            pk = P.lock(m)
            P.write_lock(m, pk)
            print(json.dumps({"locked": [f"{p['name']}=={p['version']}" for p in pk]}))
            return 0
        if a.cmd == "show":
            print(json.dumps({"target": m.target, "provided": m.provided, "packages": [f"{p['name']}=={p['version']}" for p in m.packages]}))
            return 0
        if not a.dir:
            ap.error("a directory argument is required")
        d = Path(a.dir)
        if a.cmd == "prepare":
            doc = P.prepare(m, d)
            print(json.dumps({"ok": True, "wheels": len(doc["files"]), "dir": str(d)}))
            return 0
        if a.cmd == "verify":
            probs = verify_wheelhouse(d, m)
        elif a.cmd == "simulate":
            probs = P.simulate_offline_install(m, d)
        else:
            if not a.out or not a.owner:
                ap.error("dataset needs OUT and --owner")
            P.build_dataset_dir(m, d, Path(a.out), a.owner, a.slug)
            probs = []
        print(json.dumps({"ok": not probs, "problems": probs}))
        return 0 if not probs else 1
    except AstroForgeError as e:
        print(json.dumps({"ok": False, "error": e.to_dict()}))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
