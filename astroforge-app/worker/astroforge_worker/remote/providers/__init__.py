"""Provider factory. Add a provider by implementing RemoteProvider and registering it here."""
from __future__ import annotations

from ..config import RemoteConfig
from ..provider import RemoteProvider


def make_provider(cfg: RemoteConfig) -> RemoteProvider | None:
    if cfg.provider == "none":
        return None
    if cfg.provider == "loopback":
        from .loopback import LoopbackProvider
        return LoopbackProvider(cfg)
    if cfg.provider == "kaggle":
        from .kaggle import KaggleProvider
        return KaggleProvider(cfg)
    return None
