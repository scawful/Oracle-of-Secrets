#!/usr/bin/env python3
"""D1 $09 F-PIT9: the Minish jar on the $09 platform (CPU harness, not earned play).

Tester F-PIT9 (2026-12-14): a Minish Link dropped into the $09 walkway pocket (the $3A red
turnstile, or the $09 pit respawn) had no way out: the only exit is a Gust launch off the
Blue stretch mushroom, and Minish Link cannot use the Gust Jar.

Fix: room data only. One 0x011C Minish jar (the jar D1 already uses in $4A/$2A/$6A/$2B) on
the $09 platform at Tile8 (27,17), reached from the pocket by the stairs. Minish Link hops
in, comes out full size, and can fight the Bari, open the key chest and make the launch.
No tiny-room box in $09 ($09 is drawn at normal scale).

Set OOS_TEST_ROM / OOS_TEST_SYM to a cart built from a ROM with
Data/dungeons/landing/d1_09_minish_jar_cmds.sh applied. Control: a cart without it (live
615d94b6, or the fe3f571b7 cart) fails test_room09_has_platform_jar.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))

from _lakesnes_cache import find_lakesnes, load_lakesnes_lib  # noqa: E402
from test_shrine_origins import OriginsCpu, _parse_wla_symbols  # noqa: E402
from test_minish_portal_engine import (  # noqa: E402
    CURRENT_MASK, IN_GAME_STATE, INDOORS, JOY1_HELD, LINK_DIR, LINK_GFX, LINK_SUBSTATE_4D,
    LINK_X, LINK_Y, MINISH_HOP_STATE, MINISH_HOP_TARGET_X, MINISH_HOP_TARGET_Y, ROOM_INDEX,
    SRAM_GAME_STATE, _room_org, _stamp_011c_pot,
)

ROOM_09 = 0x0009
JAR = (27, 17)                 # Tile8, layer 0; footprint x27-30 y17-20
PLATFORM_FLOOR = (27, 36, 15, 21)  # x0, x1, y0, y1 open platform floor below the chest row
STAIR_COLS = (31, 32)          # stairs x31-32 y24-26 and the lane north to the chest
TINY_ROOM_ACTIVE = 0x7ED23E
PC_ROOM_OBJ_PTRS = 0x0F8000


def _snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def room_objects(rom: bytes, room: int) -> list[tuple[int, int, int, int, int]]:
    """(id, x, y, size, list) for the three object lists of a saved room stream."""
    # Vanilla $1F8000 table (the patched cart hooks the $018745 loader, so its operand is gone).
    table = PC_ROOM_OBJ_PTRS
    cur = _snes_to_pc(int.from_bytes(rom[table + room * 3:table + room * 3 + 3], "little")) + 2
    objs: list[tuple[int, int, int, int, int]] = []
    lst = 0
    while lst < 3:
        b0, b1 = rom[cur], rom[cur + 1]
        if (b0, b1) == (0xFF, 0xFF):
            cur += 2
            lst += 1
            continue
        if (b0, b1) == (0xF0, 0xFF):  # door list follows
            break
        b2 = rom[cur + 2]
        cur += 3
        if b0 >= 0xFC:
            objs.append((0x100 + (b2 & 0x3F), ((b0 & 3) << 4) | (b1 >> 4), ((b1 & 0x0F) << 2) | (b2 >> 6), 0, lst))
        elif b2 >= 0xF8:
            objs.append((0xF80 | ((b2 & 7) << 4) | ((b1 & 3) << 2) | (b0 & 3), b0 >> 2, b1 >> 2, 0, lst))
        else:
            objs.append((b2, b0 >> 2, b1 >> 2, ((b0 & 3) << 2) | (b1 & 3), lst))
    return objs


class D1Room09MinishJarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        rom = os.environ.get("OOS_TEST_ROM")
        sym = os.environ.get("OOS_TEST_SYM")
        if not (rom and sym and Path(rom).is_file() and Path(sym).is_file()):
            raise unittest.SkipTest("set OOS_TEST_ROM / OOS_TEST_SYM to a built ROM")
        cls.rom = Path(rom).read_bytes()
        cls.labels = _parse_wla_symbols(Path(sym))
        cls.lib = load_lakesnes_lib()

    def test_room09_has_platform_jar(self) -> None:
        """The softlock case: without this jar a Minish Link in the $09 pocket cannot leave."""
        jars = [o for o in room_objects(self.rom, ROOM_09) if o[0] == 0x11C]
        self.assertEqual([(x, y, lst) for _, x, y, _, lst in jars], [(JAR[0], JAR[1], 0)])
        x0, x1, y0, y1 = PLATFORM_FLOOR
        jx, jy = JAR
        self.assertTrue(x0 <= jx and jx + 3 <= x1 and y0 <= jy and jy + 3 <= y1)
        self.assertTrue(all(c > jx + 3 for c in STAIR_COLS), "jar must stay off the stair/chest lane")
        self.assertLess(jy + 3, y1, "row 21 stays open across the platform")

    def test_unaffected_control_other_d1_jars_kept(self) -> None:
        """Control: the fix adds one jar in $09 and moves nothing else ($4A lesson jars unchanged)."""
        jars_4a = sorted((x, y) for oid, x, y, _, _ in room_objects(self.rom, 0x004A) if oid == 0x11C)
        self.assertEqual(jars_4a, [(30, 48), (36, 15)])

    def test_no_tiny_room_box_in_room09(self) -> None:
        """No untelegraphed poof: the $09 tiny-room row is gone, plain and Minish Link keep their form."""
        if not self.lib or find_lakesnes() is None:
            self.skipTest("LakeSnes unavailable")
        cpu = OriginsCpu(self.lib, self.rom, self.labels)
        try:
            hits: list[int] = []
            cpu.add_stub(cpu.sym("MinishPortal_Toggle_Long"), "toggle", handler=lambda c: hits.append(1))
            rx, ry = _room_org(ROOM_09)
            for mask, (tx, ty) in ((0x05, (32, 32)), (0x05, (32, 18)), (0x00, (32, 32))):
                cpu.clear_state()
                cpu.put(SRAM_GAME_STATE, 0x02)
                cpu.put(IN_GAME_STATE, 0x07)
                cpu.put(CURRENT_MASK, mask)
                cpu.word(ROOM_INDEX, ROOM_09)
                cpu.word(LINK_X, rx + tx * 8 - 8 + 4)
                cpu.word(LINK_Y, ry + ty * 8 - 16 + 4)
                cpu.call("MinishTinyRoom_Tick", db=0x07, m8=True, x8=True)
                self.assertEqual((cpu.get(CURRENT_MASK), cpu.get(TINY_ROOM_ACTIVE)), (mask, 0), (mask, tx, ty))
            self.assertEqual(hits, [])
        finally:
            cpu.close()

    def test_minish_link_grows_in_platform_jar(self) -> None:
        """Minish Link walks into the jar from the east (platform floor) and comes out full size."""
        if not self.lib or find_lakesnes() is None:
            self.skipTest("LakeSnes unavailable")
        rx, ry = _room_org(ROOM_09)
        left, top = rx + JAR[0] * 8, ry + JAR[1] * 8
        for label, lx, ly, pad in (("E", left + 32, top + 4, 0x02), ("N", left + 8, top - 24, 0x04)):
            with self.subTest(approach=label):
                cpu = OriginsCpu(self.lib, self.rom, self.labels)
                try:
                    cpu.clear_state()
                    cpu.add_stub(cpu.sym("PlayerTransform"), "PlayerTransform",
                                 handler=lambda c: c.put(0x7E02E1, 0x00))
                    cpu.add_stub(cpu.sym("Palette_ArmorAndGloves"), "Palette_ArmorAndGloves")
                    cpu.add_stub(0x0993C2, "SparkleAncilla")
                    _stamp_011c_pot(cpu, *JAR)
                    cpu.put(SRAM_GAME_STATE, 0x02)
                    cpu.put(IN_GAME_STATE, 0x07)
                    cpu.put(INDOORS, 0x01)
                    cpu.word(ROOM_INDEX, ROOM_09)
                    cpu.put(CURRENT_MASK, 0x05)
                    cpu.put(LINK_GFX, 0x39)
                    cpu.put(LINK_DIR, 0x04 if label == "E" else 0x02)
                    cpu.word(LINK_X, lx)
                    cpu.word(LINK_Y, ly)
                    cpu.put(JOY1_HELD, pad)
                    maintain = lambda: cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)  # noqa: E731
                    maintain()
                    self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x01)
                    self.assertEqual((cpu.get16(MINISH_HOP_TARGET_X), cpu.get16(MINISH_HOP_TARGET_Y)),
                                     (left + 8, top - 4))
                    maintain()
                    self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x02)
                    cpu.put(LINK_SUBSTATE_4D, 0x00)
                    maintain()
                    self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x03)
                    for _ in range(24):
                        maintain()
                    self.assertIn("PlayerTransform", cpu.stub_hits)
                    self.assertEqual(cpu.get(CURRENT_MASK), 0x00)
                    for _ in range(6):
                        maintain()
                    self.assertEqual((cpu.get(MINISH_HOP_STATE), cpu.get(CURRENT_MASK)), (0x00, 0x00))
                    self.assertEqual(cpu.bad_writes, [])
                finally:
                    cpu.close()


if __name__ == "__main__":
    unittest.main()
