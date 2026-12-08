#!/usr/bin/env python3
"""Unit tests for Scripts/Review/blind_packet.py (synthetic fixtures, no ROM/network)."""

from __future__ import annotations

import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

_REVIEW_DIR = Path(__file__).resolve().parents[1]
if str(_REVIEW_DIR) not in sys.path:
    sys.path.insert(0, str(_REVIEW_DIR))

import blind_packet  # noqa: E402


def _write_tiny_png(path: Path, rgb: tuple[int, int, int] = (20, 40, 80)) -> Path:
    """Write a minimal valid 2x2 RGB PNG without external dependencies."""
    path.parent.mkdir(parents=True, exist_ok=True)
    w, h = 2, 2

    def _chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw))
        + _chunk(b"IEND", b"")
    )
    path.write_bytes(png)
    return path


class TestBlindPacket(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_build_blind_packet_strips_filenames_and_materializes_opaque_media(self) -> None:
        cand = _write_tiny_png(self.root / "pass3b_rejected_shutter_candidate.png", (200, 10, 10))
        donor = _write_tiny_png(self.root / "mc_authentic_shutter_donor_ref.png", (10, 200, 10))
        out_dir = self.root / "pkt_out"

        packet, prompt, priv = blind_packet.build_blind_packet(
            candidate_images=[cand],
            donor_images=[donor],
            domain="dungeon",
            out_dir=out_dir,
            write_private_link=True,
        )

        self.assertEqual(packet["schema"], blind_packet.PACKET_SCHEMA)
        self.assertEqual(packet["domain"], "dungeon")
        self.assertTrue(packet["packet_id"].startswith("pkt_"))
        self.assertEqual([m["file"] for m in packet["media"]], ["media/candidate_01.png", "media/donor_01.png"])
        self.assertTrue((out_dir / "packet.json").is_file())
        self.assertTrue((out_dir / "prompt.md").is_file())
        self.assertTrue((out_dir / "media/candidate_01.png").is_file())
        self.assertTrue((out_dir / "media/donor_01.png").is_file())
        self.assertTrue((out_dir / "private_link.json").is_file())

        # Verify original filenames and tokens do not appear in packet.json or prompt.md
        combined = (out_dir / "packet.json").read_text() + "\n" + (out_dir / "prompt.md").read_text()
        self.assertNotIn("pass3b_rejected_shutter_candidate", combined)
        self.assertNotIn("mc_authentic_shutter_donor_ref", combined)
        self.assertEqual(blind_packet.audit_packet_for_leaks(packet, prompt), [])
        self.assertEqual(priv["media_map"][0]["source_path"], str(cand))

    def test_build_packet_from_board_strips_all_author_rationale_and_status(self) -> None:
        board_dir = self.root / "board_sample"
        img = _write_tiny_png(board_dir / "media/pass3b_bad_cliff_v9.png", (120, 80, 40))
        board_json = board_dir / "board.json"
        board_json.write_text(
            json.dumps(
                {
                    "schema": "yaze.review_board.v2",
                    "id": "gemini-bad-cliff-20261207",
                    "title": "Goron Cliff Pass3b Fix by Argon",
                    "author": "Gemini-Argon-High",
                    "group": "overworld_goron",
                    "why": "Scawful rejected the earlier cliff seam on claude/fix-cliff commit abc1234",
                    "tldr": "We think this looks great now",
                    "status": "needs_changes",
                    "baseline_sha256": "deadbeef" * 8,
                    "media": [
                        {
                            "path": "media/pass3b_bad_cliff_v9.png",
                            "kind": "image",
                            "caption": "Pass3b rejected before/after by Argon",
                        }
                    ],
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        out_dir = self.root / "blind_board"
        packet, prompt, _ = blind_packet.build_packet_from_board(board_json, out_dir=out_dir)

        self.assertEqual(packet["domain"], "overworld")
        self.assertEqual(len(packet["media"]), 1)
        self.assertEqual(packet["media"][0]["sha256"], blind_packet.sha256_file(img))
        self.assertFalse((out_dir / "private_link.json").exists())

        blob = (out_dir / "packet.json").read_text() + "\n" + prompt
        for secret in ("Gemini", "Argon", "Scawful", "needs_changes", "pass3b", "deadbeef", "claude/fix-cliff"):
            self.assertNotIn(secret.lower(), blob.lower())

    def test_build_packet_from_manifest_case_hides_label_quote_and_class(self) -> None:
        img = _write_tiny_png(self.root / "raw_case_render.png", (30, 90, 150))
        manifest_path = self.root / "manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "schema": "oos.golden_rejections.v1",
                    "defect_classes": blind_packet.DEFAULT_RUBRIC_CLASSES,
                    "cases": [
                        {
                            "id": "rej_secret_stair_case",
                            "label": "reject",
                            "domain": "dungeon",
                            "image": {"path": str(img), "sha256": blind_packet.sha256_file(img)},
                            "donor": None,
                            "defect_class": "stray_object_placement",
                            "verbatim_quote": "staircase sitting in the middle of the floor",
                            "source_path": "/Users/fake/RESULT.md",
                            "date": "2026-12-06",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

        out_dir = self.root / "case_pkt"
        packet, prompt, _ = blind_packet.build_packet_from_manifest_case(
            manifest_path, "rej_secret_stair_case", out_dir=out_dir
        )
        blob = json.dumps(packet) + "\n" + prompt
        self.assertNotIn("rej_secret_stair_case", blob)
        self.assertNotIn("staircase sitting in the middle", blob)
        self.assertEqual(len(packet["rubric"]["classes"]), len(blind_packet.DEFAULT_RUBRIC_CLASSES))

    def test_audit_packet_for_leaks_catches_all_leak_categories(self) -> None:
        clean_packet = {
            "schema": blind_packet.PACKET_SCHEMA,
            "packet_id": "pkt_0123456789ab",
            "domain": "dungeon",
            "media": [{"role": "candidate", "slot": "candidate_01", "file": "media/candidate_01.png"}],
            "rubric": {"classes": blind_packet.DEFAULT_RUBRIC_CLASSES},
        }
        clean_prompt = blind_packet.render_blind_prompt(clean_packet)
        self.assertEqual(blind_packet.audit_packet_for_leaks(clean_packet, clean_prompt), [])

        # 1. Forbidden metadata keys (including pixel-leak manifest fields)
        bad_key = dict(clean_packet, author="anon")
        self.assertTrue(any("forbidden_key:author" in x for x in blind_packet.audit_packet_for_leaks(bad_key, clean_prompt)))
        bad_baked = dict(clean_packet, baked_text=True, whole_sheet_label=True)
        baked_leaks = blind_packet.audit_packet_for_leaks(bad_baked, clean_prompt)
        self.assertTrue(any("forbidden_key:baked_text" in x for x in baked_leaks))
        self.assertTrue(any("forbidden_key:whole_sheet_label" in x for x in baked_leaks))

        # 2. Non-opaque media path
        bad_media = dict(
            clean_packet,
            media=[{"role": "candidate", "slot": "candidate_01", "file": "media/08_D7_shutter.png"}],
        )
        self.assertTrue(any("non_opaque_media_file" in x for x in blind_packet.audit_packet_for_leaks(bad_media, clean_prompt)))

        # 3. Author/agent name in prompt
        self.assertTrue(
            any("agent_or_author_name" in x for x in blind_packet.audit_packet_for_leaks(clean_packet, clean_prompt + "\nBy Gemini Argon"))
        )

        # 4. Prior outcome tag in prompt
        self.assertTrue(
            any("prior_outcome_or_pass_tag" in x for x in blind_packet.audit_packet_for_leaks(clean_packet, clean_prompt + "\nStatus: looks_good"))
        )

        # 5. Git ref / local path in prompt
        self.assertTrue(
            any("git_or_branch_ref" in x for x in blind_packet.audit_packet_for_leaks(clean_packet, clean_prompt + "\nrefs/heads/main"))
        )
        self.assertTrue(
            any("unblinded_local_path" in x for x in blind_packet.audit_packet_for_leaks(clean_packet, clean_prompt + "\n/Users/dev/file.png"))
        )

        # 6. Caller-supplied forbidden token
        self.assertTrue(
            any("forbidden_token" in x for x in blind_packet.audit_packet_for_leaks(clean_packet, clean_prompt + "\ncustom_secret_stem", forbidden_tokens=["custom_secret_stem"]))
        )

    def test_cli_entry_point(self) -> None:
        cand = _write_tiny_png(self.root / "sample_room.png")
        out_dir = self.root / "cli_out"
        rc = blind_packet.main(["--image", str(cand), "--domain", "dungeon", "--out", str(out_dir), "--json"])
        self.assertEqual(rc, 0)
        self.assertTrue((out_dir / "packet.json").is_file())
        self.assertTrue((out_dir / "prompt.md").is_file())

        # Missing --case-id with --manifest returns 2
        rc_err = blind_packet.main(["--manifest", str(self.root / "none.json"), "--out", str(out_dir)])
        self.assertEqual(rc_err, 2)

    def test_rubric_anti_overfit_catches_fitted_cues_and_passes_general_rubric(self) -> None:
        synthetic_cases = [
            {
                "id": "case_ice",
                "verbatim_quote": "the ice thing should be used for the glacier area",
                "notes": "Rejected ice cliffs placed in warm coastal zones instead of glacier.",
            },
            {
                "id": "case_stair",
                "verbatim_quote": "staircase sitting in the middle of the floor",
                "notes": "Orphaned stair left detached in open room.",
            },
            {
                "id": "case_statues",
                "verbatim_quote": "what is this clutter",
                "notes": "Duplicate landmark statues copy-pasted across flat boxes.",
            },
        ]

        # Fitted rubric paraphrasing individual cases MUST fail with overlaps
        fitted_rubric = {
            "style_biome_mismatch": {
                "title": "Biome mismatch",
                "cues": ["Flag ice cliffs placed in warm coastal zones."],
            },
            "stray_object_placement": {
                "title": "Stray object",
                "cues": ["Flag any staircase sitting in the middle of the floor."],
            },
            "repetitive_prop_clutter": {
                "title": "Clutter",
                "cues": ["Flag duplicate landmark statues stamped on flat boxes."],
            },
        }
        fitted_overlaps = blind_packet.find_rubric_case_overlaps(fitted_rubric, synthetic_cases)
        self.assertGreaterEqual(len(fitted_overlaps), 3)
        hit_cases = {o["case_id"] for o in fitted_overlaps}
        self.assertEqual(hit_cases, {"case_ice", "case_stair", "case_statues"})

        # General DEFAULT_RUBRIC_CLASSES must have 0 distinctive 3-word overlaps
        self.assertEqual(
            blind_packet.find_rubric_case_overlaps(blind_packet.DEFAULT_RUBRIC_CLASSES, synthetic_cases),
            [],
        )

        # Also check against the real golden rejections manifest when present
        real_manifest = Path(__file__).resolve().parents[3] / "Tests" / "fixtures" / "golden_rejections" / "manifest.json"
        if real_manifest.is_file():
            data = json.loads(real_manifest.read_text(encoding="utf-8"))
            self.assertEqual(
                blind_packet.find_rubric_case_overlaps(blind_packet.DEFAULT_RUBRIC_CLASSES, data["cases"]),
                [],
            )
            self.assertEqual(
                blind_packet.find_rubric_case_overlaps(data["defect_classes"], data["cases"]),
                [],
            )


if __name__ == "__main__":
    unittest.main()
