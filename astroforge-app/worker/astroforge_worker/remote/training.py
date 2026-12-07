"""Remote TRAINING foundation (separate workload from inference). What exists: job spec + submission through a provider
that declares `training` capability, checkpoint retrieval with checksum verification, and resume metadata.
What does NOT exist: any real trainer (LoRA/fine-tune). Only the `noop-test` trainer is registered. Do not read
"training supported" from this module until a real trainer has run on a real GPU.
Checkpoints are stored outside the source tree (ASTROFORGE_CHECKPOINT_DIR, default ~/.astroforge/checkpoints).
"""
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ..errors import RemoteUnavailable, ValidationError
from .bundle import sha256_file
from .config import RemoteConfig
from .provider import RemoteProvider
from .session import execute

_PKG_ROOT = Path(__file__).resolve().parents[1]


@dataclass
class TrainingSpec:
    trainer: str                      # name registered in remote/trainers.py (runs on the remote host)
    config: dict = field(default_factory=dict)
    resume_from: str | None = None    # name of a SMALL checkpoint file passed in `inputs` (large ones: provider dataset, not implemented)

    def to_dict(self) -> dict:
        return {"trainer": self.trainer, "config": self.config, "resume_from": self.resume_from}


def checkpoint_root(cfg: RemoteConfig) -> Path:
    root = cfg.resolved_checkpoint_dir().resolve()
    if root == _PKG_ROOT or _PKG_ROOT in root.parents:
        raise ValidationError("checkpoint_dir must not be inside the application source tree",
                              "set ASTROFORGE_CHECKPOINT_DIR to a directory outside the repository")
    return root


def run_training(provider: RemoteProvider, cfg: RemoteConfig, workspace: Path, spec: TrainingSpec,
                 inputs: dict | None = None, progress: Callable[[int, int], None] = lambda s, t: None,
                 check_cancel: Callable[[], None] = lambda: None, **kw) -> dict:
    """Submit, wait, fetch and install checkpoints. Returns {"checkpoint_dir", "files", "meta"}."""
    if not provider.capabilities.training:
        raise RemoteUnavailable(f"provider '{provider.name}' does not support training workloads",
                                "inference-only provider; see docs/REMOTE_GPU.md")
    if not spec.trainer:
        raise ValidationError("training spec needs a trainer name")
    root = checkpoint_root(cfg)
    inputs = dict(inputs or {})
    if spec.resume_from and spec.resume_from not in inputs:
        raise ValidationError(f"resume_from '{spec.resume_from}' not among provided inputs")
    out, result = execute(provider, cfg, workspace, "training", spec.to_dict(), inputs, progress, check_cancel, **kw)
    # one directory per run: a later run of the same request never overwrites or mixes with an earlier run's checkpoints
    run_name = str(result.get("run_id") or "unidentified-run")
    if not run_name.replace("-", "").isalnum():  # remote output is untrusted: it must not choose a path
        raise ValidationError("refusing unsafe run id from remote")
    run_dir = root / out.parent.name / run_name
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))["files"]
    installed = []
    for rel in result["checkpoints"]:
        # Only files the verified manifest lists, strictly inside checkpoints/, may be installed (remote output is untrusted).
        if rel not in manifest or not rel.startswith("checkpoints/") or ".." in Path(rel).parts or Path(rel).is_absolute():
            raise ValidationError(f"refusing unlisted or unsafe checkpoint path from remote: {rel!r}")
        dst = run_dir / Path(rel).relative_to("checkpoints")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(out / rel, dst)
        if sha256_file(dst) != manifest.get(rel):
            raise ValidationError(f"checkpoint checksum mismatch after install: {rel}")
        installed.append(str(dst))
    return {"checkpoint_dir": str(run_dir), "files": installed, "meta": result.get("meta", {})}
