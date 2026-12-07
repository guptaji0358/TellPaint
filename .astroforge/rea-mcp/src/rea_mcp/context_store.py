"""Persistent local SQLite project context store for AstroForge."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


class ContextStore:
    """Key-value store for persistent AstroForge project-level context."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path.resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS project_context (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

    def get(self, key: str | None = None) -> dict[str, dict[str, str]]:
        """Return a single context entry or all stored entries."""
        with closing(self._connect()) as conn:
            if key is not None:
                row = conn.execute(
                    "SELECT key, value, updated_at FROM project_context WHERE key = ?",
                    (key,),
                ).fetchone()
                if row is None:
                    return {}
                return {row["key"]: {"value": row["value"], "updated_at": row["updated_at"]}}

            rows = conn.execute(
                "SELECT key, value, updated_at FROM project_context ORDER BY key"
            ).fetchall()
            return {
                r["key"]: {"value": r["value"], "updated_at": r["updated_at"]}
                for r in rows
            }

    def set(self, key: str, value: str) -> dict[str, str]:
        """Create or update a persistent context entry."""
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO project_context (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at
                """,
                (key, value, now),
            )
        return {"key": key, "value": value, "updated_at": now}
