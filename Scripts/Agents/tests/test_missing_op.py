"""Unit tests for oos_coord.py missing-op subcommand (L346)."""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "Scripts" / "Agents"))

import oos_coord  # noqa: E402


class TestMissingOpBacklog(unittest.TestCase):
    def test_record_and_rank_list(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            backlog = Path(td) / "z3ed_missing_ops.jsonl"
            rc = oos_coord.main([
                "--now", "2026-12-08T00:00:00Z",
                "missing-op",
                "--op", "overworld-add-item",
                "--needed-for", "ow51-redesign",
                "--example", "z3ed overworld-add-item --screen 0x51 --id 0x05 --x 3 --y 18 --write",
                "--source", "oracle-coord-2026-12-07",
                "--backlog-file", str(backlog),
            ])
            self.assertEqual(rc, 0)
            rc = oos_coord.main([
                "--now", "2026-12-08T00:01:00Z",
                "missing-op",
                "--op", "overworld-add-item",
                "--needed-for", "ow5d-glade",
                "--backlog-file", str(backlog),
            ])
            self.assertEqual(rc, 0)
            rc = oos_coord.main([
                "--now", "2026-12-08T00:02:00Z",
                "missing-op",
                "--op", "overworld-get-exit",
                "--needed-for", "ow75-audit",
                "--backlog-file", str(backlog),
            ])
            self.assertEqual(rc, 0)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = oos_coord.main(["missing-op", "list", "--backlog-file", str(backlog), "--json"])
            self.assertEqual(rc, 0)
            data = json.loads(buf.getvalue())
            self.assertEqual(data["total_requests"], 3)
            self.assertEqual(data["ops"][0]["op"], "overworld-add-item")
            self.assertEqual(data["ops"][0]["count"], 2)
            self.assertEqual(data["ops"][0]["lanes"], ["ow51-redesign", "ow5d-glade"])
            self.assertEqual(data["ops"][1]["op"], "overworld-get-exit")
            self.assertEqual(data["ops"][1]["count"], 1)

    def test_missing_required_args_returns_2(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            backlog = Path(td) / "z3ed_missing_ops.jsonl"
            rc = oos_coord.main(["missing-op", "--backlog-file", str(backlog)])
            self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
