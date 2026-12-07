"""Path configuration and sandboxing helpers for AstroForge-REA MCP."""

from __future__ import annotations

import os
from pathlib import Path

_DEFAULT_ROOT = Path(__file__).resolve().parents[4]


def get_docs_dir() -> Path:
    """Return the resolved, read-only AstroForge-REA documentation root."""
    raw = os.environ.get("REA_DOCS_DIR")
    return Path(raw).resolve() if raw else (_DEFAULT_ROOT / "AstroForge-REA").resolve()


def get_data_dir() -> Path:
    """Return the resolved `.astroforge` data directory for indexes and state."""
    raw = os.environ.get("REA_DATA_DIR")
    data_dir = Path(raw).resolve() if raw else (_DEFAULT_ROOT / ".astroforge").resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def resolve_doc_path(relative_path: str, docs_dir: Path | None = None) -> Path:
    """Resolve a relative path strictly inside `docs_dir`, rejecting traversal."""
    root = (docs_dir or get_docs_dir()).resolve()
    candidate = (root / relative_path).resolve()
    if candidate != root and root not in candidate.parents:
        raise ValueError(f"Access denied: path escapes AstroForge-REA root: {relative_path}")
    return candidate
