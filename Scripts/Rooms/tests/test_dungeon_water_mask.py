#!/usr/bin/env python3
"""Unit tests for Scripts/Rooms/check_dungeon_water_mask.py."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOMS_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOMS_DIR.parents[1]
if str(ROOMS_DIR) not in sys.path:
    sys.path.insert(0, str(ROOMS_DIR))

import check_dungeon_water_mask as wm


def _pack_words(words: list[int]) -> bytes:
    return b"".join(w.to_bytes(2, "little") for w in words)


class DungeonWaterMaskTests(unittest.TestCase):
    def test_repo_d4_water_dir_passes(self) -> None:
        rep = wm.check_d4_water_dir(REPO_ROOT / "Data/Rooms/d4_water")
        self.assertTrue(rep["ok"], rep["findings"])
        self.assertEqual(rep["error_count"], 0)
        self.assertIn("25-low-collision.bin", rep["collision_runs"])
        self.assertIn("25-high-collision.bin", rep["collision_runs"])

    def test_clean_planes_pass(self) -> None:
        bg1 = [0x096 if i < 64 else 0x0C0 for i in range(4096)]
        bg2 = [0x1B6 if i >= 128 and i < 256 else 0x1EC for i in range(4096)]
        c0 = bytes(0x01 if i < 64 else 0x00 for i in range(4096))
        c1 = bytes(0x01 if i < 64 else (0x08 if 128 <= i < 256 else 0x00) for i in range(4096))
        dbg1 = [0x096 if i < 64 else (0x1BA if 128 <= i < 256 else 0x0C0) for i in range(4096)]
        rep = wm.analyze_wram_planes(label="clean", dry_bg1=bg1, wet_bg2=bg2, c0=c0, c1=c1, disp_bg1=dbg1)
        self.assertTrue(rep["ok"], rep["findings"])

    def test_catches_water_on_masonry_and_wall_to_swim(self) -> None:
        bg1 = [0x096] * 4096
        bg2 = [0x1B6] * 4096
        c0 = bytes([0x01] * 4096)
        c1 = bytes([0x08] * 4096)
        rep = wm.analyze_wram_planes(label="bad-mask", dry_bg1=bg1, wet_bg2=bg2, c0=c0, c1=c1)
        codes = {f["code"] for f in rep["findings"]}
        self.assertFalse(rep["ok"])
        self.assertIn("WATER_TILE_ON_MASONRY", codes)
        self.assertIn("MASONRY_TO_SWIM_COLLISION", codes)

    def test_catches_swim_to_solid_and_display_divergence(self) -> None:
        bg1 = [0x0C0] * 4096
        bg2 = [0x1EC] * 4096
        c0 = bytearray([0x08] * 4096)
        c1 = bytearray([0x08] * 4096)
        dbg1 = [0x097 if i < 10 else (0x1FC if i < 20 else 0x1BA) for i in range(4096)]
        for i in range(10, 20):
            c1[i] = 0x02  # shoreline over 0x02
        for i in range(20, 30):
            c1[i] = 0x1C  # swim 0x08 -> 0x1C regression
        rep = wm.analyze_wram_planes(
            label="shoreline-transfer-mix",
            dry_bg1=bg1,
            wet_bg2=bg2,
            c0=bytes(c0),
            c1=bytes(c1),
            disp_bg1=dbg1,
        )
        codes = {f["code"] for f in rep["findings"]}
        self.assertIn("DISPLAY_MASONRY_UNDER_SWIM", codes)
        self.assertIn("SHORELINE_OVER_NONSIM_02", codes)
        self.assertIn("SWIM_TO_SOLID_REGRESSION", codes)

    def test_cli_fixture_dir_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            # Clean scenario
            (d / "ok-collision.bin").write_bytes(bytes([0x00] * 4096 + [0x08] * 4096))
            (d / "ok-tiles.bin").write_bytes(_pack_words([0x0C0] * 4096 + [0x1B6] * 4096))
            p_ok = subprocess.run(
                [sys.executable, str(ROOMS_DIR / "check_dungeon_water_mask.py"), "--dir", str(d), "--json"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(p_ok.returncode, 0, p_ok.stdout)
            self.assertTrue(json.loads(p_ok.stdout)["ok"])

            # Add failing scenario
            (d / "bad-collision.bin").write_bytes(bytes([0x04] * 4096 + [0x08] * 4096))
            (d / "bad-tiles.bin").write_bytes(_pack_words([0x0A3] * 4096 + [0x1B9] * 4096))
            p_bad = subprocess.run(
                [sys.executable, str(ROOMS_DIR / "check_dungeon_water_mask.py"), "--dir", str(d), "--json"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(p_bad.returncode, 1)
            self.assertFalse(json.loads(p_bad.stdout)["ok"])


if __name__ == "__main__":
    unittest.main()
