"""Local stdio MCP server for AstroForge-REA."""

from __future__ import annotations

from dataclasses import asdict

from mcp.server.mcpserver import MCPServer

from rea_mcp.config import get_data_dir, get_docs_dir, resolve_doc_path
from rea_mcp.context_store import ContextStore
from rea_mcp.indexer import ReaIndexer

mcp = MCPServer("astroforge-rea")


def _get_indexer() -> ReaIndexer:
    return ReaIndexer(get_docs_dir(), get_data_dir() / "rea-index.db")


def _get_context_store() -> ContextStore:
    return ContextStore(get_data_dir() / "rea-context.db")


@mcp.tool()
def rea_search(query: str, category: str | None = None, top_k: int = 5) -> list[dict]:
    """Search AstroForge-REA documentation using SQLite FTS5 BM25 ranking."""
    results = _get_indexer().search(query=query, category=category, top_k=top_k)
    return [asdict(r) for r in results]


@mcp.tool()
def rea_get_document(
    path: str, start_line: int | None = None, end_line: int | None = None
) -> dict:
    """Read a document (or line range) from AstroForge-REA."""
    target = resolve_doc_path(path)
    if not target.is_file():
        raise FileNotFoundError(f"Document not found: {path}")

    lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    total = len(lines)
    start = max(1, start_line or 1)
    end = min(total, end_line or total)
    sliced = lines[start - 1 : end]
    return {
        "path": target.relative_to(get_docs_dir()).as_posix(),
        "start_line": start,
        "end_line": end,
        "total_lines": total,
        "content": "\n".join(sliced),
    }


@mcp.tool()
def rea_list_topics() -> dict:
    """List top-level topic directories and root files in AstroForge-REA."""
    docs_dir = get_docs_dir()
    topics: list[dict] = []
    root_files: list[str] = []

    for entry in sorted(docs_dir.iterdir()):
        if entry.is_dir():
            files = sorted(
                p.relative_to(docs_dir).as_posix()
                for p in entry.rglob("*")
                if p.is_file()
            )
            topics.append({"category": entry.name, "file_count": len(files), "files": files})
        elif entry.is_file():
            root_files.append(entry.name)

    return {"root_files": root_files, "topics": topics}


@mcp.tool()
def rea_get_context(key: str | None = None) -> dict:
    """Retrieve persistent AstroForge project-level context."""
    return _get_context_store().get(key=key)


@mcp.tool()
def rea_update_context(key: str, value: str) -> dict:
    """Store or update persistent AstroForge project-level context."""
    return _get_context_store().set(key=key, value=value)


def main() -> None:
    """Run the AstroForge-REA MCP server over local stdio."""
    _get_indexer().sync()
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
