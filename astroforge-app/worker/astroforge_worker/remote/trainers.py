"""Remote training entry points (foundation). A trainer is a callable registered by name; it runs ON the remote GPU
host only. Real trainers (LoRA/fine-tune) are NOT implemented yet; only the checkpoint/resume contract is, plus a
`noop-test` trainer that exercises it without any model. Never claim training works beyond what is registered here."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

# trainer(spec, bundle_dir, ckpt_dir, progress, check_cancel) -> meta dict. Must save checkpoints into ckpt_dir and,
# when spec.get("resume_from") is set, continue from the checkpoint that was shipped in bundle_dir/inputs/.
Trainer = Callable[[dict, Path, Path, Callable[[int, int], None], Callable[[], None]], dict]


def _noop_test(spec, bundle: Path, ckpt: Path, progress, check_cancel) -> dict:
    total = int(spec.get("config", {}).get("steps", 3))
    start = 0
    resume = spec.get("resume_from")
    if resume:
        start = int(json.loads((bundle / "inputs" / resume).read_text())["step"])
    ckpt.mkdir(parents=True, exist_ok=True)
    for s in range(start, total):
        check_cancel()
        (ckpt / f"step_{s + 1:06d}.json").write_text(json.dumps({"step": s + 1, "trainer": "noop-test"}))
        progress(s + 1, total)
    return {"trainer": "noop-test", "steps_done": total, "resumed_from_step": start,
            "warning": "noop-test trainer: no model was trained"}


TRAINERS: dict[str, Trainer] = {"noop-test": _noop_test}
