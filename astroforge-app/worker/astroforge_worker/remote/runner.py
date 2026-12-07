"""Remote-side entry point. Runs on the GPU host (or locally for the loopback provider / tests).

    python -m astroforge_worker.remote.runner BUNDLE_DIR OUT_DIR

Reads BUNDLE_DIR/job.json, runs it with the SAME registry/backends/run_job as local execution, and writes to OUT_DIR:
  events.jsonl  progress/stage lines (JSON, same shape as the local protocol's progress events)
  status.json   {"state": "succeeded"|"failed", ...}  (written last; its presence means finished)
  result.json | error.json, artifacts/*.png (inference) or checkpoints/* (training), manifest.json (sha256 of all)
Never downloads weights. Cancellation: if OUT_DIR/CANCEL exists it is honoured between steps.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from ..errors import AstroForgeError, Cancelled, ValidationError
from .bundle import verify_manifest, write_output_manifest
from .config import redact


def _event(out: Path, **ev) -> None:
    with open(out / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": round(time.time(), 3), **ev}) + "\n")


def _finish(out: Path, state: str, ident: dict) -> int:
    write_output_manifest(out)
    (out / "status.json").write_text(json.dumps({"state": state, **ident}), encoding="utf-8")
    return 0 if state == "succeeded" else 1


def _run_inference(job: dict, bundle: Path, out: Path, progress, check) -> dict:
    from ..jobs import run_job
    from ..registry import Registry
    spec = job["spec"]
    params = dict(spec.get("params") or {})
    params.pop("allow_remote", None)
    params["backend"] = spec.get("remote_backend") or params.get("backend")
    params["out_dir"] = "outputs"
    req = {"id": job["key"], "op": spec["op"], "workspace": str(bundle), "params": params}
    res = run_job(Registry(), req, progress, check)
    arts = []
    (out / "artifacts").mkdir(exist_ok=True)
    for i, a in enumerate(res["artifacts"]):
        dst = out / "artifacts" / f"{i:03d}.png"
        dst.write_bytes(Path(a["path"]).read_bytes())
        arts.append({"file": f"artifacts/{dst.name}", "width": a["width"], "height": a["height"]})
    return {"artifacts": arts, "meta": res["meta"]}


def _run_training(job: dict, bundle: Path, out: Path, progress, check) -> dict:
    from .trainers import TRAINERS
    spec = job["spec"]
    name = spec.get("trainer")
    if name not in TRAINERS:
        raise ValidationError(f"unknown trainer '{name}'", f"available: {sorted(TRAINERS)}")
    meta = TRAINERS[name](spec, bundle, out / "checkpoints", progress, check)
    files = sorted(str(p.relative_to(out)).replace("\\", "/") for p in (out / "checkpoints").rglob("*") if p.is_file())
    return {"checkpoints": files, "meta": meta}


def main(argv: list[str]) -> int:
    bundle, out = Path(argv[1]), Path(argv[2])
    out.mkdir(parents=True, exist_ok=True)
    cancel_flag = out / "CANCEL"

    def check():
        if cancel_flag.exists():
            raise Cancelled("job cancelled")

    def progress(s, t):
        _event(out, event="progress", step=s, total=t)

    ident: dict = {}  # which job and which submission produced these outputs
    try:
        problems = verify_manifest(bundle)
        if problems:
            raise ValidationError("bundle failed integrity check: " + "; ".join(problems[:3]))
        job = json.loads((bundle / "job.json").read_text(encoding="utf-8"))
        ident = {k: job[k] for k in ("key", "run_id") if job.get(k)}
        _event(out, event="stage", name="started")
        fn = {"inference": _run_inference, "training": _run_training}.get(job.get("kind"))
        if fn is None:
            raise ValidationError(f"unknown job kind {job.get('kind')}")
        result = fn(job, bundle, out, progress, check)
        (out / "result.json").write_text(json.dumps({**result, **ident}), encoding="utf-8")
        return _finish(out, "succeeded", ident)
    except Cancelled as e:
        (out / "error.json").write_text(json.dumps(e.to_dict()), encoding="utf-8")
        return _finish(out, "cancelled", ident)
    except AstroForgeError as e:
        (out / "error.json").write_text(json.dumps(e.to_dict()), encoding="utf-8")
        return _finish(out, "failed", ident)
    except Exception as e:  # keep the remote failure structured
        print(redact(f"runner internal error: {e!r}"), file=sys.stderr)
        (out / "error.json").write_text(json.dumps({"code": "internal", "message": redact(str(e)), "hint": ""}), encoding="utf-8")
        return _finish(out, "failed", ident)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
