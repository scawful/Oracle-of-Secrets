"""Unit tests for Scripts/Rooms/dungeon_review_atlas.py."""

from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dungeon_review_atlas as dra


def _fake_png(path: Path, width: int, height: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    payload = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", len(ihdr)) + b"IHDR" + ihdr + b"\x00\x00\x00\x00"
    path.write_bytes(payload)


def _fake_audit_html(path: Path, room: str = "0x0DA") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f'<!doctype html><html><script>const audit = {{"room": "{room}"}};</script></html>',
        encoding="utf-8",
    )


def _fake_object_plan(path: Path, room: int = 0xDA, edits: int = 2) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "room": room,
                "rom_sha256": "a" * 64,
                "edits": [{"op": "append", "object": {"id": 0xC2, "x": 10, "y": 10, "size": 0, "list": 0}}]
                * edits,
            }
        ),
        encoding="utf-8",
    )


class DungeonReviewAtlasTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_builds_multi_floor_atlas_with_validated_png_plan_and_audit_links(self):
        _fake_png(self.root / "art/98-current.png", 512, 512)
        _fake_png(self.root / "art/DA-old.png", 256, 224)
        _fake_png(self.root / "art/DA-current.png", 512, 512)
        _fake_png(self.root / "art/DA-proposed.png", 512, 512)
        _fake_png(self.root / "art/quarry-wide.png", 1072, 719)
        _fake_object_plan(self.root / "plans/DA-cut.json", room=0xDA, edits=3)
        _fake_audit_html(self.root / "audits/DA-route-map.html", room="0x0DA")

        manifest = {
            "schema_version": 1,
            "title": "Goron Mines Test Atlas",
            "subtitle": "Comparison of **compiled** room geometry.",
            "sections": [
                {
                    "id": "quarry-overview",
                    "title": "$DA Closed Quarry",
                    "paragraphs": ["Static render + <script>escaped</script> note."],
                    "figures": [{"path": "art/quarry-wide.png", "caption": "Overview", "wide": True}],
                    "links": [{"label": "DA card", "href": "#room-DA"}],
                }
            ],
            "floors": [
                {"id": "f1", "title": "F1 · Loading", "rooms": ["0x98"]},
                {"id": "b2", "title": "B2 · Deep works", "rooms": ["$DA"]},
            ],
            "rooms": {
                "98": {
                    "title": "Loading dock",
                    "summary": "Dry dock.",
                    "current_cards": [{"path": "art/98-current.png", "label": "Current"}],
                },
                "DA": {
                    "title": "Undercut haul",
                    "summary": "Sunk **quarry** below rail.",
                    "historical_cards": [{"path": "art/DA-old.png", "label": "October 2026"}],
                    "current_cards": [{"path": "art/DA-current.png", "label": "Current"}],
                    "proposed_cards": [{"path": "art/DA-proposed.png", "label": "Proposed"}],
                    "object_plans": [{"label": "Guarded object plan", "path": "plans/DA-cut.json"}],
                    "audit_pages": [{"label": "Interactive route audit", "path": "audits/DA-route-map.html"}],
                    "history_open": True,
                },
            },
        }
        manifest_path = self.root / "atlas.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        out_html = self.root / "out" / "index.html"

        rc = dra.main(["--manifest", str(manifest_path), "--out", str(out_html), "--base-dir", str(self.root)])
        self.assertEqual(rc, 0)
        html = out_html.read_text(encoding="utf-8")

        self.assertIn("Goron Mines Test Atlas", html)
        self.assertIn("<strong>compiled</strong>", html)
        self.assertIn("&lt;script&gt;escaped&lt;/script&gt;", html)
        self.assertNotIn("<script>escaped", html)
        self.assertIn('width="512" height="512"', html)
        self.assertIn('width="256" height="224"', html)
        self.assertIn('width="1072" height="719"', html)
        self.assertIn('href="../plans/DA-cut.json"', html)
        self.assertIn("Guarded object plan (3 edits)", html)
        self.assertIn('href="../audits/DA-route-map.html"', html)
        self.assertIn('id="floor-b2"' if False else 'id="b2"', html)
        self.assertIn('id="room-DA"', html)

    def test_rejects_bad_png_header_missing_plan_and_unpopulated_audit_template(self):
        bad_png = self.root / "bad.png"
        bad_png.write_bytes(b"NOT_A_PNG_HEADER_AT_ALL_123456")
        with self.assertRaisesRegex(dra.AtlasError, "Invalid PNG header"):
            dra.read_png_dimensions(bad_png)

        bad_plan = self.root / "bad_plan.json"
        bad_plan.write_text(json.dumps({"version": 1, "room": 1, "edits": []}), encoding="utf-8")
        with self.assertRaisesRegex(dra.AtlasError, "rom_sha256"):
            dra.validate_object_plan(bad_plan)

        template = Path(__file__).resolve().parents[1] / "dungeon_route_map.html"
        unpopulated = self.root / "template_copy.html"
        unpopulated.write_text(template.read_text(encoding="utf-8"), encoding="utf-8")
        with self.assertRaisesRegex(dra.AtlasError, "/*AUDIT_DATA*/".replace("*", r"\*")):
            dra.validate_audit_page(unpopulated)

    def test_rejects_unassigned_or_duplicate_rooms(self):
        _fake_png(self.root / "a.png", 64, 64)
        manifest = {
            "schema_version": 1,
            "floors": [{"title": "F1", "rooms": ["98"]}],
            "rooms": {
                "98": {"current_cards": [{"path": "a.png", "label": "98"}]},
                "99": {"current_cards": [{"path": "a.png", "label": "99"}]},
            },
        }
        with self.assertRaisesRegex(dra.AtlasError, "not assigned"):
            dra.build_atlas(manifest, base_dir=self.root, out_html=self.root / "index.html")


if __name__ == "__main__":
    unittest.main()
