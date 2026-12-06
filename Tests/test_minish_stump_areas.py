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


def table_bytes() -> list[str]:
    text = TABLE.read_text().split("MinishStumpAreas:", 1)[1].split("MinishStumpCells:", 1)[0]
    values = [tok.strip() for row in re.findall(r"^\s*db ([^;\n]+)", text, re.M)
              for tok in row.split(",") if tok.strip()]
    assert len(values) == 256, len(values)
    return values


def table_areas() -> set[int]:
    return {area for area, tok in enumerate(table_bytes()) if tok != "$00"}


def table_cells() -> dict[int, set[tuple[int, int]]]:
    """Area -> stump cells (global Tile16 x, y) of the list its byte points at."""
    text = TABLE.read_text().split("MinishStumpCells:", 1)[1]
    lists = {}
    for name, row in re.findall(r"^\.a([0-9A-F]{2}):\s*db ([^;\n]+)", text, re.M):
        vals = [int(v.strip().lstrip("$"), 16) if v.strip().startswith("$") else int(v)
                for v in row.split(",") if v.strip()]
        assert vals[-1] == 0xFF, name
        cells = vals[:-1]
        lists[name] = {(cells[i], cells[i + 1]) for i in range(0, len(cells), 2)}
    out = {}
    for area, tok in enumerate(table_bytes()):
        if tok != "$00":
            m = re.fullmatch(r"!s([0-9A-F]{2})", tok)
            assert m and m[1] in lists, tok
            out[area] = lists[m[1]]
    return out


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
        cells = table_cells()
        unlisted = []
        for tile in tiles:
            found = z3ed_json(z3ed, rom, "overworld-find-tile", f"--tile={tile}", "--format=json")
            for m in found["Overworld Tile Search"]["matches"]:
                for key in ("map_id", "parent_area"):
                    maps.setdefault(int(m[key], 16), tile)
                parent, cell = int(m["parent_area"], 16), (m["global_x"], m["global_y"])
                self.assertNotEqual(cell[0], 0xFF, "column 255 is the MinishStumpCells end marker")
                if parent == 0xAD:
                    continue  # the probe skips $AD (Kydrog ship) before the table
                # The reach gate must see every stump under its map and parent byte.
                for key in ("map_id", "parent_area"):
                    if cell not in cells.get(int(m[key], 16), set()):
                        unlisted.append((m[key], tile, cell))
        missing = {f"${a:02X}": t for a, t in maps.items() if a not in table_areas()}
        self.assertEqual(missing, {}, "Add these stump maps to Masks/minish_stump_areas.asm")
        self.assertEqual(unlisted, [], "Add these stump cells to MinishStumpCells")

    def test_probe_is_gated_by_reach(self):
        src = ENGINE.read_text()
        self.assertIn("JSR MinishHop_StumpInReach : BCC .exit_fast", src)


if __name__ == "__main__":
    unittest.main()
