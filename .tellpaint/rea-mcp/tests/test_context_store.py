"""Unit tests for the persistent SQLite project context store."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from rea_mcp.context_store import ContextStore


class TestContextStore(unittest.TestCase):
    def test_set_and_get_persists_across_instances(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "context.db"
            store1 = ContextStore(db_path)
            store1.set("active_phase", "Phase A")
            store1.set("decision", "SQLite FTS5")

            # Re-open in a new instance to verify persistence
            store2 = ContextStore(db_path)
            single = store2.get("active_phase")
            self.assertEqual(single["active_phase"]["value"], "Phase A")

            all_items = store2.get()
            self.assertEqual(set(all_items.keys()), {"active_phase", "decision"})


if __name__ == "__main__":
    unittest.main()
