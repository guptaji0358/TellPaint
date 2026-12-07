"""Unit tests for the SQLite FTS5 REA indexer."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from rea_mcp.indexer import ReaIndexer


class TestReaIndexer(unittest.TestCase):
    def test_sync_and_search_incremental(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            docs = tmp_path / "docs"
            (docs / "02-architecture").mkdir(parents=True)
            doc_file = docs / "02-architecture" / "arch.md"
            doc_file.write_text(
                "# Architecture\n\n## Hybrid Pipeline\nUses Flow DiT and VLM.\n",
                encoding="utf-8",
            )

            indexer = ReaIndexer(docs, tmp_path / "index.db")
            stats1 = indexer.sync()
            self.assertEqual(stats1["indexed"], 1)
            self.assertEqual(stats1["skipped"], 0)

            hits = indexer.search("Flow DiT", category="02-architecture")
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0].path, "02-architecture/arch.md")
            self.assertIn("Hybrid Pipeline", hits[0].heading)

            # Second sync without changes should skip
            stats2 = indexer.sync()
            self.assertEqual(stats2["indexed"], 0)
            self.assertEqual(stats2["skipped"], 1)

            # Modify file and re-sync
            doc_file.write_text(
                "# Architecture\n\n## Hybrid Pipeline\nUses Rectified Flow DiT.\n",
                encoding="utf-8",
            )
            stats3 = indexer.sync()
            self.assertEqual(stats3["indexed"], 1)
            hits2 = indexer.search("Rectified")
            self.assertEqual(len(hits2), 1)

            # Delete file and re-sync
            doc_file.unlink()
            stats4 = indexer.sync()
            self.assertEqual(stats4["removed"], 1)
            self.assertEqual(indexer.search("Rectified"), [])


if __name__ == "__main__":
    unittest.main()
