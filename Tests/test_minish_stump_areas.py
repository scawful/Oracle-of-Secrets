#!/usr/bin/env python3
"""The Minish stump probe runs only on areas listed in Masks/minish_stump_areas.asm.

Every overworld map that holds a Tile16 with a $64 (stump) quadrant must be in
that table, or walking into the stump from the side stops shrinking Link.
The map list comes from z3ed on the project ROM (OOS_STUMP_ROM overrides).
"""
from __future__ import annotations

import configparser
import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TABLE = ROOT / "Masks/minish_stump_areas.asm"
ENGINE = ROOT / "Masks/minish_portal_engine.asm"
LIVE_PROJECT = Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/project.yaze"


def table_areas() -> set[int]:
    text = TABLE.read_text().split("MinishStumpAreas:", 1)[1]
    values = [int(v, 16) for row in re.findall(r"^\s*db ([^;]+)", text, re.M)
              for v in re.findall(r"\$([0-9A-Fa-f]{2})", row)]
    assert len(values) == 256, len(values)
    return {area for area, flag in enumerate(values) if flag}


def find_z3ed() -> Path | None:
    for cand in (os.environ.get("OOS_Z3ED_BIN"), shutil.which("z3ed"),
                 str(Path.home() / ".local/bin/z3ed")):
        if cand and Path(cand).is_file():
            return Path(cand)
    return None


def find_rom() -> Path | None:
    if os.environ.get("OOS_STUMP_ROM"):
        return Path(os.environ["OOS_STUMP_ROM"])
    if LIVE_PROJECT.is_file():
        cfg = configparser.ConfigParser(interpolation=None, strict=False)
        cfg.read(LIVE_PROJECT, encoding="utf-8")
        rom = LIVE_PROJECT.parent / cfg.get("files", "rom_filename", fallback="rom")
        if rom.is_file():
            return rom
    return None


def z3ed_json(z3ed: Path, rom: Path, *args: str) -> dict:
    out = subprocess.run([str(z3ed), *args, f"--rom={rom}"], capture_output=True, text=True,
                         timeout=600, check=True).stdout
    return json.loads(out[out.index("{"):])


class MinishStumpAreaTableTest(unittest.TestCase):
    def test_probe_is_gated_by_table(self):
        src = ENGINE.read_text()
        self.assertIn("LDA.l MinishStumpAreas|$800000, X : BEQ .exit_fast", src)
        self.assertIn('incsrc "Masks/minish_stump_areas.asm"', (ROOT / "Masks/all_masks.asm").read_text())

    def test_table_has_known_stump_areas(self):
        areas = table_areas()
        for area in (0x03, 0x33, 0x50, 0x6F):
            self.assertIn(area, areas)
        self.assertTrue(all(0 <= a < 0x100 for a in areas))

    def test_every_stump_map_is_listed(self):
        z3ed, rom = find_z3ed(), find_rom()
        if z3ed is None or rom is None or not rom.is_file():
            self.skipTest("z3ed or project ROM unavailable (set OOS_Z3ED_BIN / OOS_STUMP_ROM)")
        stats = z3ed_json(z3ed, rom, "overworld-tile16-stats", "--world", "all", "--hazard", "portal",
                          "--usage", "used", "--format", "json")
        tiles = [t["tile16"] for t in stats["tiles"] if t.get("hazard_portal_64")]
        self.assertTrue(tiles, "z3ed found no $64 stump Tile16s; the query is broken")
        maps: dict[int, str] = {}
        for tile in tiles:
            found = z3ed_json(z3ed, rom, "overworld-find-tile", f"--tile={tile}", "--format=json")
            for m in found["Overworld Tile Search"]["matches"]:
                for key in ("map_id", "parent_area"):
                    maps.setdefault(int(m[key], 16), tile)
        missing = {f"${a:02X}": t for a, t in maps.items() if a not in table_areas()}
        self.assertEqual(missing, {}, "Add these stump maps to Masks/minish_stump_areas.asm")


if __name__ == "__main__":
    unittest.main()
