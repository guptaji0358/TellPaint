"""Incremental SQLite FTS5 indexer and search engine for AstroForge-REA."""

from __future__ import annotations

import hashlib
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*$")
_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
_SUPPORTED_EXTS = {".md", ".json"}


@dataclass(frozen=True)
class SearchResult:
    """Single FTS5 search hit."""

    path: str
    category: str
    heading: str
    start_line: int
    end_line: int
    snippet: str
    score: float


def _chunk_markdown(text: str, rel_path: str) -> list[tuple[str, int, int, str]]:
    """Split Markdown into heading-scoped chunks with 1-based line ranges."""
    lines = text.splitlines()
    if not lines:
        return []

    chunks: list[tuple[str, int, int, str]] = []
    stack: list[tuple[int, str]] = []
    cur_heading = Path(rel_path).name
    cur_start = 1
    buf: list[str] = []

    for idx, line in enumerate(lines, start=1):
        match = _HEADING_RE.match(line)
        if match:
            if buf and any(s.strip() for s in buf):
                chunks.append((cur_heading, cur_start, idx - 1, "\n".join(buf)))
            level = len(match.group(1))
            title = match.group(2)
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
            cur_heading = " > ".join(t for _, t in stack)
            cur_start = idx
            buf = [line]
        else:
            buf.append(line)

    if buf and any(s.strip() for s in buf):
        chunks.append((cur_heading, cur_start, len(lines), "\n".join(buf)))
    return chunks


def _sanitize_fts_query(query: str) -> str:
    """Convert arbitrary user text into a safe FTS5 OR/AND token query."""
    tokens = _TOKEN_RE.findall(query)
    if not tokens:
        return ""
    return " ".join(f'"{tok}"' for tok in tokens)


class ReaIndexer:
    """Manages incremental SQLite FTS5 indexing and retrieval for AstroForge-REA."""

    def __init__(self, docs_dir: Path, db_path: Path) -> None:
        self.docs_dir = docs_dir.resolve()
        self.db_path = db_path.resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with closing(self._connect()) as conn, conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS files (
                    path TEXT PRIMARY KEY,
                    mtime REAL NOT NULL,
                    sha256 TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    path TEXT NOT NULL,
                    category TEXT NOT NULL,
                    heading TEXT NOT NULL,
                    start_line INTEGER NOT NULL,
                    end_line INTEGER NOT NULL,
                    content TEXT NOT NULL
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                    path,
                    category,
                    heading,
                    content,
                    content='chunks',
                    content_rowid='id'
                );
                """
            )

    def sync(self) -> dict[str, int]:
        """Incrementally index new/modified files and prune deleted ones."""
        current_files: dict[str, Path] = {}
        if self.docs_dir.exists():
            for p in sorted(self.docs_dir.rglob("*")):
                if p.is_file() and p.suffix.lower() in _SUPPORTED_EXTS:
                    rel = p.relative_to(self.docs_dir).as_posix()
                    current_files[rel] = p

        stats = {"indexed": 0, "skipped": 0, "removed": 0}
        with closing(self._connect()) as conn, conn:
            existing = {
                row["path"]: (row["mtime"], row["sha256"])
                for row in conn.execute("SELECT path, mtime, sha256 FROM files")
            }

            for stale in set(existing) - set(current_files):
                self._delete_file(conn, stale)
                stats["removed"] += 1

            for rel, path in current_files.items():
                mtime = path.stat().st_mtime
                prev = existing.get(rel)
                if prev and prev[0] == mtime:
                    stats["skipped"] += 1
                    continue

                raw_bytes = path.read_bytes()
                sha256 = hashlib.sha256(raw_bytes).hexdigest()
                if prev and prev[1] == sha256:
                    conn.execute("UPDATE files SET mtime = ? WHERE path = ?", (mtime, rel))
                    stats["skipped"] += 1
                    continue

                self._delete_file(conn, rel)
                text = raw_bytes.decode("utf-8", errors="replace")
                category = rel.split("/", 1)[0] if "/" in rel else "root"
                chunks = (
                    _chunk_markdown(text, rel)
                    if path.suffix.lower() == ".md"
                    else [(path.name, 1, max(1, len(text.splitlines())), text)]
                )

                for heading, start_line, end_line, content in chunks:
                    cur = conn.execute(
                        """
                        INSERT INTO chunks (path, category, heading, start_line, end_line, content)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (rel, category, heading, start_line, end_line, content),
                    )
                    conn.execute(
                        """
                        INSERT INTO chunks_fts (rowid, path, category, heading, content)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (cur.lastrowid, rel, category, heading, content),
                    )

                conn.execute(
                    "INSERT INTO files (path, mtime, sha256) VALUES (?, ?, ?)",
                    (rel, mtime, sha256),
                )
                stats["indexed"] += 1

        return stats

    @staticmethod
    def _delete_file(conn: sqlite3.Connection, rel_path: str) -> None:
        row_ids = [
            r["id"]
            for r in conn.execute("SELECT id FROM chunks WHERE path = ?", (rel_path,))
        ]
        for rid in row_ids:
            conn.execute(
                "INSERT INTO chunks_fts(chunks_fts, rowid) VALUES ('delete', ?)",
                (rid,),
            )
        conn.execute("DELETE FROM chunks WHERE path = ?", (rel_path,))
        conn.execute("DELETE FROM files WHERE path = ?", (rel_path,))

    def search(
        self, query: str, category: str | None = None, top_k: int = 5
    ) -> list[SearchResult]:
        """Search indexed REA chunks using FTS5 BM25 ranking."""
        self.sync()
        fts_query = _sanitize_fts_query(query)
        if not fts_query:
            return []

        limit = max(1, min(top_k, 25))
        sql = """
            SELECT
                c.path,
                c.category,
                c.heading,
                c.start_line,
                c.end_line,
                snippet(chunks_fts, 3, '[', ']', '...', 32) AS snippet,
                bm25(chunks_fts) AS score
            FROM chunks_fts
            JOIN chunks c ON c.id = chunks_fts.rowid
            WHERE chunks_fts MATCH ?
        """
        params: list[object] = [fts_query]
        if category:
            sql += " AND c.category = ?"
            params.append(category)
        sql += " ORDER BY score LIMIT ?"
        params.append(limit)

        with closing(self._connect()) as conn:
            rows = conn.execute(sql, params).fetchall()

        return [
            SearchResult(
                path=r["path"],
                category=r["category"],
                heading=r["heading"],
                start_line=r["start_line"],
                end_line=r["end_line"],
                snippet=r["snippet"],
                score=float(r["score"]),
            )
            for r in rows
        ]
