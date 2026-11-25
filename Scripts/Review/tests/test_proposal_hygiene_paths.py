#!/usr/bin/env python3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] if False else Path("/Users/scawful/src/hobby/oracle-of-secrets/Scripts/Review")
sys.path.insert(0, str(ROOT))
import proposal_hygiene as ph  # noqa: E402


class ResolveQueuePathTest(unittest.TestCase):
    def test_relative_packet_resolves_against_project_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj_dir = Path(tmp) / "Oracle-of-Secrets.yazeproj"
            packet = proj_dir / ".workspace" / "proposals" / "packets" / "demo" / "r1"
            packet.mkdir(parents=True)
            (packet / "preview.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 32)
            project = proj_dir / "project.yaze"
            project.write_text("[rom]\neditor_control=true\n", encoding="utf-8")

            resolved = ph.resolve_queue_path(
                ".workspace/proposals/packets/demo/r1", project
            )
            self.assertEqual(resolved, packet.resolve())
            self.assertTrue(
                ph._packet_has_direct_preview(
                    ".workspace/proposals/packets/demo/r1", project
                )
            )
            entry = {
                "packet_path": ".workspace/proposals/packets/demo/r1",
                "revision_sha256": "",
            }
            self.assertTrue(
                ph.entry_has_preview(entry, proj_dir / "missing-previews", project)
            )

    def test_absolute_path_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            abs_packet = Path(tmp) / "abs_packet"
            abs_packet.mkdir()
            (abs_packet / "shot.png").write_bytes(b"x" * 8)
            project = Path(tmp) / "proj" / "project.yaze"
            project.parent.mkdir(parents=True)
            project.write_text("[rom]\n", encoding="utf-8")
            resolved = ph.resolve_queue_path(str(abs_packet), project)
            self.assertEqual(resolved.resolve(), abs_packet.resolve())


if __name__ == "__main__":
    unittest.main()
