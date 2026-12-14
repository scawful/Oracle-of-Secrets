#!/usr/bin/env python3
"""Wolf Mask dig caches use overworld world coordinates.

WolfDig_SpawnPrize (Masks/wolf_mask.asm) and the Wolf Scent beacon
(Masks/form_abilities.asm) compare WolfDig_CacheTable words with Link's world
position ($22/$20). A screen's world origin is X = (screen & 7) * $200,
Y = ((screen & $3F) >> 3) * $200. Until b102 the $36 and $B0 rows stored
area-local pixels, so no Link position on those maps could match them, and the
$B0 Caldera Ridge cache sat at (9,1) inside the north cliff.

Compiled 65816 checks on an assembled ROM (OOS_TEST_ROM / OOS_TEST_SYM, or
Roms/oos168x.sfc + .sym):
  1. Every table row decodes to the world pixels of its (parent, tile x, tile y).
  2. A Wolf dig whose probe lands on each cache tile grants that cache's item and
     sets its WolfDigFlags bit.
  3. Controls: the tile one step east falls through to the vanilla RNG
     (DigGame_SpawnPrize, $1DFD4B), and a claimed cache does not grant again.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "Tests"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from _lakesnes_cache import find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402
from test_mask_abilities_phase2 import _parse_sym, _resolve_rom_and_sym, _run_until  # noqa: E402

WOLF_DIG_FLAGS = 0x7EF3A0
WORLDFLAG = 0x7E0FFF
DIG_GAME_SPAWN_PRIZE = 0x1DFD4B
VANILLA_LINK_RECEIVE_ITEM = 0x0799AD

# (parent, tile_x, tile_y, flag, item) in area-local 64x64 tile coordinates.
EXPECTED_CACHES = [
    (0x00, 19, 9, 0x01, 0x36),   # Ranch
    (0x36, 21, 5, 0x02, 0x36),   # Mt. Crenel NW Vine Overlook
    (0x36, 57, 36, 0x04, 0x41),  # Garo Desert East Ruin Alcove ($3F quadrant)
    (0xB0, 10, 12, 0x08, 0x31),  # Caldera NW terrace pocket (was (9,1) in the cliff)
    (0xB0, 50, 55, 0x10, 0x40),  # Caldera SE Volcanic Shore ($B9 quadrant)
]


def world_px(parent: int, tile_x: int, tile_y: int) -> tuple[int, int]:
    return ((parent & 7) << 9) + (tile_x << 4), (((parent & 0x3F) >> 3) << 9) + (tile_y << 4)


def lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


class WolfDigWorldCoordTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom_path, cls.sym_path = _resolve_rom_and_sym()
        cls.rom = cls.rom_path.read_bytes()
        cls.syms = _parse_sym(cls.sym_path)
        cls.lib = load_lakesnes_lib(lakesnes=find_lakesnes(), cpu_cls=Cpu)

    def _sym(self, name: str) -> int:
        addr = self.syms.get(f"Oracle_{name}", self.syms.get(name))
        self.assertIsNotNone(addr, f"Missing symbol {name}")
        return addr

    def _rom_word(self, addr: int) -> int:
        pc = lorom_pc(addr)
        return self.rom[pc] | (self.rom[pc + 1] << 8)

    def _table_rows(self) -> list[tuple[int, int, int, int, int]]:
        pc = lorom_pc(self._sym("WolfDig_CacheTable"))
        rows = []
        while self.rom[pc] != 0xFF:
            rec = self.rom[pc : pc + 7]
            rows.append((rec[0], rec[1] | (rec[2] << 8), rec[3] | (rec[4] << 8), rec[5], rec[6]))
            pc += 7
            self.assertLess(len(rows), 36, "WolfDig_CacheTable is missing its $FF terminator")
        return rows

    def test_table_rows_are_world_pixels(self) -> None:
        rows = self._table_rows()
        expected = [(p, *world_px(p, tx, ty), flag, item) for p, tx, ty, flag, item in EXPECTED_CACHES]
        self.assertEqual(
            [tuple(f"{v:04X}" for v in r) for r in rows],
            [tuple(f"{v:04X}" for v in r) for r in expected],
        )

    def _dig(self, parent: int, target_x: int, target_y: int, flags: int = 0x00, facing: int = 0x00):
        """Run WolfDig_SpawnPrize with the dig probe on (target_x, target_y)."""
        f = Fixture(self.lib, self.rom, self.syms)
        received: list[int] = []
        try:
            f.put(0x10, 0x09)
            f.put(0x11, 0x00)
            f.put(0x1B, 0x00)
            f.put(0x8A, parent)
            f.put(0x02B2, 0x03)  # Wolf Mask
            f.put(WORLDFLAG, 0x00)
            f.put(0x2F, facing)
            f.put(WOLF_DIG_FLAGS, flags)
            for slot in range(5):
                f.put(0x0C4A + slot, 0x00)
            off_x = self._rom_word(0x07D02C + facing)
            off_y = self._rom_word(0x07CFDC + facing)
            f.word(0x22, (target_x + 8 - off_x) & 0xFFFF)
            f.word(0x20, (target_y + 8 - off_y) & 0xFFFF)
            receive = self.syms.get("Link_ReceiveItem", VANILLA_LINK_RECEIVE_ITEM)
            res = _run_until(
                f,
                self._sym("WolfDig_SpawnPrize"),
                db=0x07,
                carry=False,
                stop_addrs=(DIG_GAME_SPAWN_PRIZE,),
                jsl_stubs={receive: lambda fx: received.append(fx.cpu.y & 0xFF)},
            )
            return res, received, f.get(WOLF_DIG_FLAGS)
        finally:
            f.close()

    def test_each_cache_grants_at_its_world_tile(self) -> None:
        for parent, tx, ty, flag, item in EXPECTED_CACHES:
            wx, wy = world_px(parent, tx, ty)
            for facing in (0x00, 0x02, 0x04, 0x06):
                with self.subTest(parent=f"{parent:02X}", tile=(tx, ty), facing=facing):
                    res, received, flags = self._dig(parent, wx, wy, facing=facing)
                    self.assertEqual(res, "RETURN", "cache tile fell through to the RNG dig")
                    self.assertEqual(received, [item])
                    self.assertEqual(flags, flag)

    def test_neighbor_tile_uses_vanilla_rng(self) -> None:
        for parent, tx, ty, _flag, _item in EXPECTED_CACHES:
            wx, wy = world_px(parent, tx + 1, ty)
            with self.subTest(parent=f"{parent:02X}", tile=(tx + 1, ty)):
                res, received, flags = self._dig(parent, wx, wy)
                self.assertIn(res, (DIG_GAME_SPAWN_PRIZE, DIG_GAME_SPAWN_PRIZE | 0x800000))
                self.assertEqual(received, [])
                self.assertEqual(flags, 0x00)

    def test_claimed_cache_does_not_grant_again(self) -> None:
        parent, tx, ty, flag, _item = EXPECTED_CACHES[4]
        wx, wy = world_px(parent, tx, ty)
        res, received, flags = self._dig(parent, wx, wy, flags=flag)
        self.assertEqual(res, "RETURN")
        self.assertEqual(received, [])
        self.assertEqual(flags, flag)


if __name__ == "__main__":
    unittest.main()
