"""Explicit remote-execution configuration. Secrets are NEVER read from or written to this config.

Sources (later wins): defaults < JSON file at $ASTROFORGE_REMOTE_CONFIG < ASTROFORGE_REMOTE_* env vars.
Provider credentials live only in the provider's own mechanism (for Kaggle: KAGGLE_API_TOKEN env var,
~/.kaggle/access_token, or `kaggle auth login`), never here.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..errors import ValidationError

_SECRETISH = re.compile(r"(token|secret|password|passwd|api[_-]?key|credential)", re.I)
_SECRET_ENV = ("KAGGLE_API_TOKEN", "KAGGLE_KEY", "KAGGLE_USERNAME_KEY")
_SECRET_NAME = re.compile(r"TOKEN|SECRET|PASSWORD|PASSWD|API_?KEY|_KEY$", re.I)
# Field names whose value is a credential, in JSON, repr, key=value, header or query-string form.
_FIELD = (r"(?:[A-Za-z0-9_\-]*(?:token|secret|password|passwd|api[_\-]?key|signature|credential)|key|authorization"
          r"|cookie|set-cookie)")
_PATTERNS = (
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S), "***"),
    (re.compile(r"\b(Bearer|Basic)(\s+)[A-Za-z0-9._~+/=\-]{6,}", re.I), r"\1\2***"),
    (re.compile(r"\b(?:KGAT_|hf_|gh[pousr]_|sk-|GOCSPX-)[A-Za-z0-9_\-]{8,}"), "***"),
    (re.compile(r"\bya29\.[A-Za-z0-9_\-.]+|(?<![A-Za-z0-9])1//[A-Za-z0-9_\-]{8,}"), "***"),  # Google OAuth
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]*"), "***"),  # JWT
    (re.compile(r"(\b[a-z][a-z0-9+.\-]*://)[^/\s:@]+:[^/\s@]+@", re.I), r"\1***@"),  # user:password in a URL
    (re.compile(r"(?<![A-Za-z0-9])(" + _FIELD + r"""(?:["']?\s*[:=]\s*["']?))(?!Bearer\b|Basic\b)[^\s"'&,;}{]{6,}""", re.I),
     r"\1***"),
)


def _secret_values() -> set[str]:
    vals = {v for n, v in os.environ.items() if v and (n in _SECRET_ENV or (n.startswith("KAGGLE") and _SECRET_NAME.search(n)))}
    try:
        files = [p for p in (Path.home() / ".kaggle").iterdir() if p.is_file() and p.stat().st_size <= 65536]
    except (OSError, RuntimeError):
        files = []

    def walk(d):
        if isinstance(d, dict):
            for k, v in d.items():
                if str(k).lower() != "username":
                    walk(v)
        elif isinstance(d, list):
            for v in d:
                walk(v)
        elif isinstance(d, str):
            vals.add(d)

    for p in files:  # the OAuth cache file name is not documented, so read whatever is there
        try:
            txt = p.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError):
            continue
        try:
            d = json.loads(txt)
        except ValueError:
            d = txt
        walk(d)
    return {v for v in vals if len(v) >= 8 and v != "***"}


def redact(text: str) -> str:
    """Mask credentials in any text destined for logs/errors. Call it BEFORE truncating."""
    out = str(text)
    for v in sorted(_secret_values(), key=len, reverse=True):
        out = out.replace(v, "***")
    for pattern, repl in _PATTERNS:
        out = pattern.sub(repl, out)
    return out


@dataclass
class RemoteConfig:
    provider: str = "none"            # none | kaggle | loopback
    poll_interval_s: float = 15.0
    max_wait_s: float = 3 * 3600.0    # give up waiting (job may continue remotely; re-run to re-attach)
    max_poll_failures: int = 5        # consecutive transient failures before RemoteSessionInterrupted
    state_dir: str = ""               # job records; default <workspace>/.astroforge/remote
    checkpoint_dir: str = ""          # trained checkpoints; kept OUT of source tree; default ~/.astroforge/checkpoints
    remote_backend: str = "flux2-klein-4b"   # backend the remote worker must use
    # kaggle-specific (non-secret)
    kaggle_username: str = ""
    kaggle_accelerator: str = "NvidiaTeslaT4"
    kaggle_weights_dataset: str = ""  # "user/dataset" holding model weights, uploaded by the USER once
    kaggle_wheels_dataset: str = ""   # "user/dataset" of prebuilt offline wheels (no weights), built by `remote.deps`
    kaggle_enable_internet: bool = False
    kaggle_timeout_s: int = 6 * 3600
    kaggle_cli: str = "kaggle"
    preflight_min_vram_gib: float = 12.0   # thresholds the preflight compares measurements against, not measurements
    preflight_min_ram_gib: float = 24.0
    extra: dict = field(default_factory=dict)

    def resolved_state_dir(self, workspace: Path) -> Path:
        return Path(self.state_dir) if self.state_dir else Path(workspace) / ".astroforge" / "remote"

    def resolved_checkpoint_dir(self) -> Path:
        return Path(self.checkpoint_dir) if self.checkpoint_dir else Path.home() / ".astroforge" / "checkpoints"


_ENV = {"ASTROFORGE_REMOTE_PROVIDER": ("provider", str), "ASTROFORGE_REMOTE_POLL_S": ("poll_interval_s", float),
        "ASTROFORGE_REMOTE_MAX_WAIT_S": ("max_wait_s", float), "ASTROFORGE_REMOTE_STATE_DIR": ("state_dir", str),
        "ASTROFORGE_CHECKPOINT_DIR": ("checkpoint_dir", str), "ASTROFORGE_REMOTE_BACKEND": ("remote_backend", str),
        "ASTROFORGE_KAGGLE_USERNAME": ("kaggle_username", str), "ASTROFORGE_KAGGLE_WEIGHTS_DATASET": ("kaggle_weights_dataset", str),
        "ASTROFORGE_KAGGLE_WHEELS_DATASET": ("kaggle_wheels_dataset", str),
        "ASTROFORGE_KAGGLE_ACCELERATOR": ("kaggle_accelerator", str), "ASTROFORGE_KAGGLE_CLI": ("kaggle_cli", str),
        "ASTROFORGE_KAGGLE_ENABLE_INTERNET": ("kaggle_enable_internet", lambda v: v.strip().lower() in ("1", "true", "yes", "on")),
        "ASTROFORGE_KAGGLE_TIMEOUT_S": ("kaggle_timeout_s", int),
        "ASTROFORGE_PREFLIGHT_MIN_VRAM_GIB": ("preflight_min_vram_gib", float),
        "ASTROFORGE_PREFLIGHT_MIN_RAM_GIB": ("preflight_min_ram_gib", float)}


def load_config(env: dict | None = None) -> RemoteConfig:
    env = os.environ if env is None else env
    cfg = RemoteConfig()
    path = env.get("ASTROFORGE_REMOTE_CONFIG")
    if path:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise ValidationError(f"cannot read remote config {path}: {e}", "fix ASTROFORGE_REMOTE_CONFIG")
        if not isinstance(data, dict):
            raise ValidationError("remote config must be a JSON object")
        for k, v in data.items():
            if _SECRETISH.search(k):
                raise ValidationError(f"remote config key '{k}' looks like a secret; credentials must not be stored here",
                                      "use the provider's own auth (env var or CLI login)")
            if hasattr(cfg, k) and k != "extra":
                setattr(cfg, k, v)
            else:
                cfg.extra[k] = v
    for name, (attr, typ) in _ENV.items():
        if env.get(name):
            try:
                setattr(cfg, attr, typ(env[name]))
            except ValueError:
                raise ValidationError(f"{name} has an invalid value")
    if cfg.provider not in ("none", "kaggle", "loopback"):
        raise ValidationError(f"unknown remote provider '{cfg.provider}'", "use none, kaggle or loopback")
    if cfg.remote_backend == "remote-gpu":
        raise ValidationError("remote_backend must be a real backend, not 'remote-gpu' (recursion)")
    return cfg
