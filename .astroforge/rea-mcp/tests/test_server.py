"""Integration tests for MCP server tools and path sandboxing."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from rea_mcp.config import resolve_doc_path
from rea_mcp.server import (
    rea_get_context,
    rea_get_document,
    rea_list_topics,
    rea_search,
    rea_update_context,
)


class TestServerTools(unittest.TestCase):
    def test_path_traversal_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            docs = Path(tmp) / "AstroForge-REA"
            docs.mkdir()
            with self.assertRaises(ValueError):
                resolve_doc_path("../secret.txt", docs_dir=docs)

    def test_end_to_end_tools_against_real_rea(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_data = os.environ.get("REA_DATA_DIR")
            os.environ["REA_DATA_DIR"] = tmp
            try:
                topics = rea_list_topics()
                self.assertIn("INDEX.md", topics["root_files"])
                self.assertEqual(len(topics["topics"]), 12)

                hits = rea_search("SQLite", top_k=3)
                self.assertIsInstance(hits, list)

                doc = rea_get_document("INDEX.md", start_line=1, end_line=5)
                self.assertEqual(doc["start_line"], 1)
                self.assertIn("AstroForge REA", doc["content"])

                rea_update_context("test_key", "test_val")
                ctx = rea_get_context("test_key")
                self.assertEqual(ctx["test_key"]["value"], "test_val")
            finally:
                if old_data is None:
                    os.environ.pop("REA_DATA_DIR", None)
                else:
                    os.environ["REA_DATA_DIR"] = old_data


if __name__ == "__main__":
    unittest.main()
