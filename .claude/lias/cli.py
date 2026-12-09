"""LIAS command line: run project-local automations registered under .claude/lias/automation/manifests/.

    python .claude/lias/cli.py automation list
    python .claude/lias/cli.py automation run <id> --allow-risk <n> --args '<json object>'

The project root is the directory that contains .claude/ (this file lives at .claude/lias/cli.py).
Prints one JSON object. Exit code 0 only when status is "success" and result.ok is true.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

LIAS_DIR = Path(__file__).resolve().parent
ROOT = LIAS_DIR.parents[1]  # <project>/.claude/lias -> <project>
MANIFEST_DIR = LIAS_DIR / "automation" / "manifests"


def _load_manifests() -> dict[str, dict]:
    out = {}
    for p in sorted(MANIFEST_DIR.glob("*.json")):
        m = json.loads(p.read_text(encoding="utf-8"))
        out[m["id"]] = m
    return out


def _load_entry(manifest: dict):
    script = (LIAS_DIR / "automation" / manifest["entry"].removeprefix("automation/")).resolve()
    if LIAS_DIR / "automation" not in script.parents:
        raise ValueError("manifest entry escapes the automation folder")
    spec = importlib.util.spec_from_file_location(f"lias_{manifest['id'].replace('-', '_')}", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _emit(obj: dict) -> int:
    print(json.dumps(obj, ensure_ascii=False, indent=2))
    ok = obj.get("status") == "success" and bool((obj.get("result") or {}).get("ok"))
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="lias")
    sub = ap.add_subparsers(dest="group", required=True)
    auto = sub.add_parser("automation")
    asub = auto.add_subparsers(dest="action", required=True)
    asub.add_parser("list")
    run = asub.add_parser("run")
    run.add_argument("automation_id")
    run.add_argument("--allow-risk", type=int, required=True)
    run.add_argument("--args", default="{}", help="JSON object of inputs")
    ns = ap.parse_args(argv)

    manifests = _load_manifests()
    if ns.action == "list":
        return _emit({"status": "success", "result": {"ok": True, "automations": [
            {"id": m["id"], "version": m["version"], "risk": m["risk"], "validation_status": m["validation_status"]}
            for m in manifests.values()]}})

    manifest = manifests.get(ns.automation_id)
    if manifest is None:
        return _emit({"status": "error", "error": "unknown_automation",
                      "detail": f"no manifest for {ns.automation_id}", "result": {"ok": False}})
    try:
        args = json.loads(ns.args)
    except json.JSONDecodeError as e:
        return _emit({"status": "error", "error": "invalid_json", "detail": str(e), "result": {"ok": False}})
    mod = _load_entry(manifest)
    out = mod.run(ROOT, args, ns.allow_risk)
    return _emit(out)


if __name__ == "__main__":
    sys.exit(main())
