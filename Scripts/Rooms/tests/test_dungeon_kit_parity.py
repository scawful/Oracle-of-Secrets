"""Regression checks for Scripts/Rooms/dungeon_kit_parity.py."""

from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha1, sha256
import io
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

from PIL import Image, ImageDraw

ROOMS_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOMS_DIR.parents[1]
if str(ROOMS_DIR) not in sys.path:
    sys.path.insert(0, str(ROOMS_DIR))

import dungeon_kit_parity as dkp  # noqa: E402


def _make_stub_z3ed(directory: Path, script_body: str) -> Path:
    stub = directory / "z3ed"
    stub.write_text("#!/usr/bin/env python3\n" + script_body, encoding="utf-8")
    stub.chmod(0o755)
    return stub


def _run_cli(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = dkp.main(argv)
    return rc, out.getvalue(), err.getvalue()


class DungeonKitParityTest(unittest.TestCase):
    def test_overlay_ab_detects_legacy_override_and_preserves_sources(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src_bundle = root / "src.yazeproj"
            src_bundle.mkdir()
            (src_bundle / "assets").mkdir()
            (src_bundle / "project").mkdir()
            rom_path = src_bundle / "rom"
            rom_bytes = b"OOS-DUMMY-ROM" * 16
            rom_path.write_bytes(rom_bytes)
            expected_sha1 = sha1(rom_bytes).hexdigest()
            src_rom_sha256 = sha256(rom_bytes).hexdigest()

            yaze_path = src_bundle / "project.yaze"
            yaze_text = (
                "[files]\n"
                "rom_filename=rom\n"
                "code_folder=../repo\n"
                "dungeon_tile_patterns=assets/house_walls.asm\n"
                "[rom]\n"
                "expected_hash=0000000000000000000000000000000000000000\n"
            )
            yaze_path.write_text(yaze_text, encoding="utf-8")
            src_yaze_sha256 = sha256(yaze_path.read_bytes()).hexdigest()

            profiles_path = root / "wall_profiles.json"
            profiles_path.write_text(
                json.dumps({
                    "profiles": [{"id": 1, "name": "d6_test", "words": "d6.words.json", "kit": "d6_kit"}],
                    "groups": [{"name": "d6_group", "kind": "room_group", "profile": "d6_test", "rooms": ["098"]}],
                }),
                encoding="utf-8",
            )

            stub = _make_stub_z3ed(
                root,
                f"""
import json, re, sys
from pathlib import Path
from PIL import Image, ImageDraw

args = dict(a.split("=", 1) for a in sys.argv[2:] if "=" in a)
ctx = Path(args["--project-context"])
assert ctx.parent.resolve() != Path({str(src_bundle)!r}).resolve()
text = ctx.read_text(encoding="utf-8")
assert "expected_hash={expected_sha1}" in text
assert "code_folder=../repo" not in text
im = Image.new("RGB", (512, 512), (10, 20, 30))
if re.search(r"(?m)^dungeon_tile_patterns=", text):
    draw = ImageDraw.Draw(im)
    draw.rectangle((16, 32, 19, 35), fill=(250, 250, 250))
im.save(args["--output"])
print("z3ed info banner")
print(json.dumps({{
    "room_id": args["--room"],
    "default_entrance_id": "0x27",
    "default_entrance_source": "direct",
    "main_blockset": "0x04",
    "project_objects_without_data": 0,
    "size_bytes": 1234,
}}))
""",
            )

            diff_dir = root / "diffs"
            report_path = root / "overlay.json"
            rc, stdout, _ = _run_cli([
                "overlay-ab",
                "--project", str(src_bundle),
                "--rooms", "0x98,0xB8",
                "--wall-profiles", str(profiles_path),
                "--diff-dir", str(diff_dir),
                "--z3ed", str(stub),
                "--fail-on-diff",
                "--out", str(report_path),
            ])
            self.assertEqual(rc, 1)
            self.assertEqual(json.loads(stdout), json.loads(report_path.read_text(encoding="utf-8")))
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["rooms_checked"], 2)
            self.assertEqual(report["rooms_with_diff"], 2)
            self.assertEqual(report["wallsel_rooms_with_diff"], 1)
            self.assertEqual(report["legacy_tile_patterns"], "assets/house_walls.asm")
            rm98, rmb8 = report["rooms"]
            self.assertEqual(rm98["room_id"], "0x098")
            self.assertEqual(rm98["wall_profile"], "d6_test")
            self.assertEqual(rm98["wall_group"], "d6_group")
            self.assertEqual(rm98["changed_pixels"], 16)
            self.assertEqual(rm98["bbox"], [16, 32, 20, 36])
            self.assertTrue(rm98["override_detected"])
            self.assertIsNone(rmb8["wall_profile"])
            with Image.open(diff_dir / "098-diff.png") as diff_im:
                self.assertEqual(diff_im.getpixel((17, 33)), (255, 48, 96))

            # Verify source bundle was never modified.
            self.assertEqual(sha256(rom_path.read_bytes()).hexdigest(), src_rom_sha256)
            self.assertEqual(sha256(yaze_path.read_bytes()).hexdigest(), src_yaze_sha256)

            # Without dungeon_tile_patterns=, A == B -> zero diff and exit 0.
            yaze_path.write_text(
                "[files]\nrom_filename=rom\n[rom]\nexpected_hash=" + expected_sha1 + "\n",
                encoding="utf-8",
            )
            rc_clean, _, _ = _run_cli([
                "overlay-ab",
                "--project", str(yaze_path),
                "--room", "0x98",
                "--z3ed", str(stub),
                "--fail-on-diff",
                "--out", str(report_path),
            ])
            self.assertEqual(rc_clean, 0)
            clean_rep = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertFalse(clean_rep["legacy_tile_patterns_present"])
            self.assertEqual(clean_rep["rooms"][0]["changed_pixels"], 0)

    def test_extent_containment_pass_and_stray_bleed_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            before = Image.new("RGB", (512, 512), (20, 20, 20))
            after = before.copy()
            draw = ImageDraw.Draw(after)
            # Object 0x007 owns x=10..14, y=12..16 tiles => px (80..112, 96..128)
            draw.rectangle((84, 100, 89, 103), fill=(240, 200, 40))  # 6x4 = 24 px inside
            before_path = root / "before.png"
            after_path = root / "after.png"
            before.save(before_path)
            after.save(after_path)

            extents = {
                "Dungeon Object Extents": {
                    "room_id": 152,
                    "room_id_hex": "0x98",
                    "units": "8px_tiles",
                    "objects": [
                        {"index": 0, "id": 7, "id_hex": "0x007", "layer": 0, "x": 10, "y": 12, "w": 4, "h": 4},
                        {"index": 1, "id": 0x031, "id_hex": "0x031", "layer": 0, "x": 20, "y": 20, "w": 2, "h": 2},
                    ],
                }
            }
            extents_path = root / "extents.json"
            extents_path.write_text(json.dumps(extents), encoding="utf-8")
            report_path = root / "containment.json"

            rc_ok, _, _ = _run_cli([
                "extent-containment",
                "--before", str(before_path),
                "--after", str(after_path),
                "--object-ids", "0x07,0x118-0x11B",
                "--extents-json", str(extents_path),
                "--out", str(report_path),
            ])
            self.assertEqual(rc_ok, 0)
            rep_ok = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertTrue(rep_ok["contained"])
            self.assertEqual(rep_ok["changed_pixels"], 24)
            self.assertEqual(rep_ok["inside_pixels"], 24)
            self.assertEqual(rep_ok["outside_pixels"], 0)
            self.assertIsNone(rep_ok["unaccounted_bbox"])
            self.assertEqual(rep_ok["matched_objects"][0]["changed_pixels"], 24)

            # Paint 2 stray pixels outside owned objects (inside unselected 0x031)
            after_bleed = after.copy()
            after_bleed.putpixel((160, 160), (255, 0, 0))
            after_bleed.putpixel((161, 160), (255, 0, 0))
            bleed_path = root / "after_bleed.png"
            diff_png = root / "containment_diff.png"
            after_bleed.save(bleed_path)

            stub = _make_stub_z3ed(
                root,
                f"import sys\nprint(open({str(extents_path)!r}).read())\n",
            )
            dummy_rom = root / "rom.sfc"
            dummy_rom.write_bytes(b"\x00" * 64)

            rc_fail, _, _ = _run_cli([
                "extent-containment",
                "--before", str(before_path),
                "--after", str(bleed_path),
                "--object-ids", "0x07",
                "--room", "0x98",
                "--rom", str(dummy_rom),
                "--z3ed", str(stub),
                "--diff-png", str(diff_png),
                "--out", str(report_path),
            ])
            self.assertEqual(rc_fail, 1)
            rep_fail = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertFalse(rep_fail["contained"])
            self.assertEqual(rep_fail["outside_pixels"], 2)
            self.assertEqual(rep_fail["inside_pixels"], 24)
            self.assertEqual(rep_fail["unaccounted_bbox"], [160, 160, 162, 161])
            with Image.open(diff_png) as dim:
                self.assertEqual(dim.getpixel((160, 160)), (255, 48, 96))
                self.assertEqual(dim.getpixel((85, 101)), (0, 220, 255))

    def test_bg_words_wall_and_corner_contacts_and_mismatch(self) -> None:
        words_path = REPO_ROOT / "Dungeons/Data/wall_profiles/abyss_gbc_ee_p5.words.json"
        classes = json.loads(words_path.read_text(encoding="utf-8"))["classes"]

        def stamp(grid: list[int], shape: str, tx: int, ty: int, w: int, h: int) -> None:
            _, _, expected = dkp.expected_shape_words(shape, classes[shape], w, h)
            for row in range(h):
                for col in range(w):
                    grid[(ty + row) * 64 + tx + col] = expected[row * w + col]

        bg2 = [0x0000] * 4096
        stamp(bg2, "061", 14, 16, 4, 4)   # west wall face (2x vertical repeat)
        stamp(bg2, "001", 20, 10, 4, 4)   # north wall face (2x horizontal repeat)
        stamp(bg2, "105", 14, 12, 4, 4)   # 4x4 corner
        stamp(bg2, "03A", 30, 8, 4, 3)    # 4x3 horizontal niche
        stamp(bg2, "076", 40, 20, 3, 4)   # 3x4 vertical niche

        bg1 = [0x0000] * 4096
        stamp(bg1, "104", 10, 10, 4, 4)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bin_8k = root / "7E2000.bin"
            bin_8k.write_bytes(struct.pack("<4096H", *bg2))
            bin_16k = root / "7E2000_7E4000.bin"
            bin_16k.write_bytes(struct.pack("<8192H", *(bg2 + bg1)))

            checks_json = root / "checks.json"
            checks_json.write_text(
                json.dumps({
                    "checks": [
                        {"name": "west wall", "shape": "061", "x": 14, "y": 16, "height": 4},
                        {"name": "north wall", "shape": "001", "x": 20, "y": 10, "width": 4},
                        {"name": "nw join", "shape": "105", "x": 14, "y": 12},
                        {"name": "niche h", "shape": "03A", "x": 30, "y": 8},
                        {"name": "niche v", "shape": "076", "x": 40, "y": 20},
                    ]
                }),
                encoding="utf-8",
            )
            rep_path = root / "bg_words.json"

            rc_ok, _, _ = _run_cli([
                "bg-words",
                "--tilemap", str(bin_8k),
                "--words", str(words_path),
                "--checks-json", str(checks_json),
                "--out", str(rep_path),
            ])
            self.assertEqual(rc_ok, 0)
            rep_ok = json.loads(rep_path.read_text(encoding="utf-8"))
            self.assertTrue(rep_ok["passed"])
            self.assertEqual(rep_ok["total_mismatches"], 0)
            self.assertEqual(rep_ok["total_compared_words"], 16 + 16 + 16 + 12 + 12)

            # Inline --check against bg1 plane in 16KB dump
            rc_bg1, _, _ = _run_cli([
                "bg-words",
                "--tilemap", str(bin_16k),
                "--words", str(words_path),
                "--plane", "bg1",
                "--check", "bg1 corner:104:10,10",
            ])
            self.assertEqual(rc_bg1, 0)

            # Corrupt 1 word in bg2 and verify exact Tile8 mismatch reporting
            bg2_bad = list(bg2)
            bad_idx = 18 * 64 + 15
            want_word = bg2_bad[bad_idx]
            bg2_bad[bad_idx] = want_word ^ 0x0001
            bin_bad = root / "bad.bin"
            bin_bad.write_bytes(struct.pack("<4096H", *bg2_bad))
            rc_bad, _, _ = _run_cli([
                "bg-words",
                "--tilemap", str(bin_bad),
                "--words", str(words_path),
                "--check", "shape=061,x=14,y=16,height=4,name=west wall",
                "--out", str(rep_path),
            ])
            self.assertEqual(rc_bad, 1)
            rep_bad = json.loads(rep_path.read_text(encoding="utf-8"))
            self.assertFalse(rep_bad["passed"])
            self.assertEqual(rep_bad["total_mismatches"], 1)
            diff = rep_bad["checks"][0]["differences"][0]
            self.assertEqual(diff["tile8"], [15, 18])
            self.assertEqual(diff["expected"], f"${want_word:04X}")
            self.assertEqual(diff["actual"], f"${want_word ^ 1:04X}")

    def test_bg_words_raises_value_error_on_word_length_mismatch(self) -> None:
        words_path = REPO_ROOT / "Dungeons/Data/wall_profiles/abyss_gbc_ee_p5.words.json"
        with tempfile.TemporaryDirectory() as td:
            bin_8k = Path(td) / "7E2000.bin"
            bin_8k.write_bytes(b"\x00" * 8192)
            with mock.patch.object(dkp, "expected_shape_words", return_value=(4, 2, [0x0000] * 7)):
                with self.assertRaisesRegex(ValueError, "word count mismatch") as ctx:
                    dkp.run_bg_words(
                        tilemap_path=bin_8k,
                        words_path=words_path,
                        checks=[{"name": "short expected", "shape": "061", "x": 14, "y": 16}],
                    )
            self.assertNotIsInstance(ctx.exception, dkp.ParityError)

    def test_error_exit_codes_for_invalid_inputs(self) -> None:
        words_path = REPO_ROOT / "Dungeons/Data/wall_profiles/abyss_gbc_ee_p5.words.json"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bad_bin = root / "bad_size.bin"
            bad_bin.write_bytes(b"\x00" * 100)
            rc_bin, _, err_bin = _run_cli([
                "bg-words",
                "--tilemap", str(bad_bin),
                "--words", str(words_path),
                "--check", "west:061:14,16",
            ])
            self.assertEqual(rc_bin, 2)
            self.assertIn("8192-byte", err_bin)

            small_png = root / "small.png"
            Image.new("RGB", (256, 256), (0, 0, 0)).save(small_png)
            ext = root / "ext.json"
            ext.write_text(json.dumps({"objects": []}), encoding="utf-8")
            rc_dim, _, err_dim = _run_cli([
                "extent-containment",
                "--before", str(small_png),
                "--after", str(small_png),
                "--object-ids", "0x07",
                "--extents-json", str(ext),
            ])
            self.assertEqual(rc_dim, 2)
            self.assertIn("512x512", err_dim)


if __name__ == "__main__":
    unittest.main()
