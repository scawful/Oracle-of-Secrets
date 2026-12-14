#!/usr/bin/env python3
"""Minish tiny room (Masks/minish_tiny_room.asm) on a compiled ROM via LakeSNES.

Inside a MinishTinyRoom_Table box, Minish Link grows (MinishPortal_Toggle_Long);
leaving the box shrinks him back. The toggle is stubbed so only the box logic
and flag handling run here. Set OOS_TEST_ROM / OOS_TEST_SYM to a built ROM.
"""
from __future__ import annotations

import os
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_shrine_origins as tso  # noqa: E402

CURRENT_MASK = 0x7E02B2
MODULE = 0x7E0010
SUBMODULE = 0x7E0011
LINK_STATE = 0x7E005D
ROOM = 0x7E00A0
LINK_X = 0x7E0022
LINK_Y = 0x7E0020
ROOM_3B = 0x003B
GAME_STATE = 0x7EF3C5
ACTIVE = 0x7ED23E


def _pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


class MinishTinyRoomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        rom = os.environ.get("OOS_TEST_ROM")
        sym = os.environ.get("OOS_TEST_SYM")
        if not (rom and sym and Path(rom).is_file() and Path(sym).is_file()):
            raise unittest.SkipTest("set OOS_TEST_ROM / OOS_TEST_SYM to a built ROM")
        cls.lib = tso._get_lakesnes_lib()
        if not cls.lib:
            raise unittest.SkipTest("LakeSNES native library missing")
        cls.rom_bytes = Path(rom).read_bytes()
        cls.labels = tso._parse_wla_symbols(Path(sym))

    def _cpu(self, boxes: list[tuple[int, int, int, int, int]]) -> tso.OriginsCpu:
        rom = bytearray(self.rom_bytes)
        cpu0 = tso.OriginsCpu(self.lib, rom, self.labels)
        table = _pc(cpu0.sym("MinishTinyRoom_Table"))
        end = _pc(cpu0.sym("MinishWarps_Bank62End"))
        blob = b"".join(struct.pack("<HBBBBB", r, x0, x1, y0, y1, 0) for r, x0, x1, y0, y1 in boxes)
        blob += b"\xFF\xFF"
        # Test-only: the box rows overwrite bytes after the table in this RAM copy.
        self.assertLessEqual(table + len(blob), _pc(0x62BFC0))
        rom[table:table + len(blob)] = blob
        cpu0.close()
        cpu = tso.OriginsCpu(self.lib, rom, self.labels)
        self.toggles = 0

        def toggle(c: tso.OriginsCpu) -> None:
            self.toggles += 1
            c.put(CURRENT_MASK, 0x00 if c.get(CURRENT_MASK) == 0x05 else 0x05)

        cpu.add_stub(cpu.sym("MinishPortal_Toggle_Long"), "toggle", handler=toggle)
        del end
        return cpu

    def _place(self, cpu: tso.OriginsCpu, room: int, tx: int, ty: int) -> None:
        # Room-local Tile8 (tx, ty) -> world $22/$20 (inverse of the asm math).
        cpu.word(ROOM, room)
        cpu.word(LINK_X, ((room & 0x0F) << 9) + tx * 8 - 8 + 4)
        cpu.word(LINK_Y, ((room & 0xF0) << 5) + ty * 8 - 16 + 4)

    def _tick(self, cpu: tso.OriginsCpu) -> None:
        cpu.call("MinishTinyRoom_Tick", db=0x07, m8=True, x8=True)

    def _ready(self, cpu: tso.OriginsCpu, mask: int = 0x05) -> None:
        cpu.clear_state()
        cpu.put(GAME_STATE, 0x02)
        cpu.put(MODULE, 0x07)
        cpu.put(CURRENT_MASK, mask)

    def test_grow_inside_then_shrink_outside(self) -> None:
        cpu = self._cpu([(ROOM_3B, 32, 63, 32, 63)])
        self._ready(cpu)
        self._place(cpu, ROOM_3B, 40, 40)
        self._tick(cpu)
        self.assertEqual(cpu.get(CURRENT_MASK), 0x00)
        self.assertEqual(cpu.get(self.labels.get("Oracle_MinishTinyRoom_Active", 0x7ED23E)), 1)
        self._tick(cpu)  # stays grown, no second poof
        self.assertEqual(self.toggles, 1)
        self._place(cpu, ROOM_3B, 10, 40)  # west half: outside the box
        self._tick(cpu)
        self.assertEqual(cpu.get(CURRENT_MASK), 0x05)
        self.assertEqual(cpu.get(0x7ED23E), 0)
        self.assertEqual(self.toggles, 2)
        self.assertEqual(cpu.bad_writes, [])

    def test_box_edges_inclusive_and_other_room_ignored(self) -> None:
        cpu = self._cpu([(ROOM_3B, 32, 63, 32, 63)])
        for (tx, ty, inside) in ((32, 32, True), (63, 63, True), (31, 40, False), (40, 31, False)):
            self._ready(cpu)
            self._place(cpu, ROOM_3B, tx, ty)
            self._tick(cpu)
            self.assertEqual(cpu.get(0x7ED23E), 1 if inside else 0, (tx, ty))
        self._ready(cpu)
        self._place(cpu, 0x004B, 40, 40)
        self._tick(cpu)
        self.assertEqual(cpu.get(0x7ED23E), 0)

    def test_inert_states(self) -> None:
        cpu = self._cpu([(ROOM_3B, 0, 63, 0, 63)])
        for addr, val in ((MODULE, 0x09), (SUBMODULE, 0x01), (LINK_STATE, 0x02), (0x7ECFBE, 0x02),
                          (0x7E0046, 0x10), (0x7E02E4, 0x01), (GAME_STATE, 0x00)):
            self._ready(cpu)
            cpu.put(addr, val)
            self._place(cpu, ROOM_3B, 40, 40)
            self._tick(cpu)
            self.assertEqual(cpu.get(CURRENT_MASK), 0x05, hex(addr))
        self._ready(cpu, mask=0x00)  # plain Link never toggles inside
        self._place(cpu, ROOM_3B, 40, 40)
        self._tick(cpu)
        self.assertEqual((cpu.get(CURRENT_MASK), cpu.get(0x7ED23E)), (0x00, 0))

    def test_mask_inside_is_kept_on_exit(self) -> None:
        cpu = self._cpu([(ROOM_3B, 32, 63, 32, 63)])
        self._ready(cpu)
        self._place(cpu, ROOM_3B, 40, 40)
        self._tick(cpu)
        cpu.put(CURRENT_MASK, 0x01)  # Deku mask put on while grown
        self._place(cpu, ROOM_3B, 10, 10)
        self._tick(cpu)
        self.assertEqual((cpu.get(CURRENT_MASK), cpu.get(0x7ED23E)), (0x01, 0))

    def test_overworld_frame_drops_flag_link_stays_big(self) -> None:
        cpu = self._cpu([(ROOM_3B, 32, 63, 32, 63)])
        self._ready(cpu)
        self._place(cpu, ROOM_3B, 40, 40)
        self._tick(cpu)
        cpu.put(MODULE, 0x09)
        cpu.put(SUBMODULE, 0x05)  # OW transition still running: keep the flag
        self._tick(cpu)
        self.assertEqual(cpu.get(ACTIVE), 1)
        cpu.put(SUBMODULE, 0x00)
        self._tick(cpu)
        self.assertEqual((cpu.get(CURRENT_MASK), cpu.get(ACTIVE), self.toggles), (0x00, 0, 1))
        cpu.put(MODULE, 0x07)  # a later dungeon room outside every box: no stray shrink
        self._place(cpu, 0x004B, 10, 10)
        self._tick(cpu)
        self.assertEqual((cpu.get(CURRENT_MASK), self.toggles), (0x00, 1))
        # Special overworld (module $0B) also drops the flag.
        self._ready(cpu)
        self._place(cpu, ROOM_3B, 40, 40)
        self._tick(cpu)
        cpu.put(MODULE, 0x0B)
        self._tick(cpu)
        self.assertEqual(cpu.get(ACTIVE), 0)

    def _grows_with_root(self, cpu: tso.OriginsCpu, cell: tuple[int, int], base: int,
                         layer: int, y_world: int | None = None) -> bool:
        self._ready(cpu)
        cpu.put(base + cell[1] * 64 + cell[0], 0x65)
        cpu.put(0x7E00EE, layer)
        self._place(cpu, ROOM_3B, 40, 40)
        if y_world is not None:
            cpu.word(LINK_Y, y_world)
        self._tick(cpu)
        grown = cpu.get(ACTIVE) == 1
        self.assertEqual(cpu.get(CURRENT_MASK), 0x00 if grown else 0x05)
        return grown

    def test_no_grow_on_minish_root_tile(self) -> None:
        cpu = self._cpu([(ROOM_3B, 32, 63, 32, 63)])
        # Link at Tile8 (40,40): body probes cover Tile8 x39-41, y39-41.
        for base in (0x7F2000, 0x7F3000):
            for layer in (0, 1):  # both layers block, whatever $EE says
                for cx in (39, 40, 41):
                    for cy in (39, 40, 41):
                        self.assertFalse(self._grows_with_root(cpu, (cx, cy), base, layer),
                                         (hex(base), layer, cx, cy))
        for cell in ((38, 40), (42, 40), (40, 38), (40, 42)):
            self.assertTrue(self._grows_with_root(cpu, cell, 0x7F2000, 0), cell)
        # Y+24 probe: with $20 & 7 == 0 only Y+24 reaches the row under his feet.
        y_world = (ROOM_3B & 0xF0) << 5 | 304  # rows: +8 -> 39, +16/+23 -> 40, +24 -> 41
        self.assertFalse(self._grows_with_root(cpu, (40, 41), 0x7F2000, 0, y_world))
        self.assertTrue(self._grows_with_root(cpu, (40, 42), 0x7F2000, 0, y_world))
        # Walking off the roots onto plain floor grows him.
        self._ready(cpu)
        cpu.put(0x7F2000 + 40 * 64 + 40, 0x65)
        self._place(cpu, ROOM_3B, 40, 40)
        self._tick(cpu)
        self._place(cpu, ROOM_3B, 40, 44)
        self._tick(cpu)
        self.assertEqual((cpu.get(CURRENT_MASK), cpu.get(ACTIVE)), (0x00, 1))
        self.assertEqual(cpu.bad_writes, [])

    def test_gbc_link_shrinks_back_on_exit(self) -> None:
        cpu = self._cpu([(ROOM_3B, 32, 63, 32, 63)])
        self._ready(cpu)
        self._place(cpu, ROOM_3B, 40, 40)
        self._tick(cpu)
        cpu.put(CURRENT_MASK, 0x06)  # Dark World grow yields GBC Link
        self._place(cpu, ROOM_3B, 10, 10)
        self._tick(cpu)
        self.assertEqual((cpu.get(ACTIVE), self.toggles), (0, 2))

    def test_shipped_table_5b_arena_and_4b_chamber(self) -> None:
        cpu = tso.OriginsCpu(self.lib, bytearray(self.rom_bytes), self.labels)
        table = _pc(cpu.sym("MinishTinyRoom_Table"))
        # First two rows only: the full table is checked in test_shipped_table_has_no_room09_row.
        self.assertEqual(bytes(self.rom_bytes[table:table + 14]),
                         struct.pack("<HBBBBB", 0x005B, 32, 63, 0, 63, 0)
                         + struct.pack("<HBBBBB", 0x004B, 37, 58, 37, 62, 0))
        stub_hits = []
        cpu.add_stub(cpu.sym("MinishPortal_Toggle_Long"), "toggle",
                     handler=lambda c: stub_hits.append(1))
        for (room, tx, ty, grows) in ((0x005B, 31, 30, False), (0x005B, 32, 30, True), (0x005B, 47, 52, True),
                                      (0x005B, 47, 57, True), (0x005B, 63, 0, True), (ROOM_3B, 46, 40, False),
                                      (0x004B, 47, 36, False), (0x004B, 47, 41, True), (0x004B, 36, 45, False),
                                      (0x004B, 59, 45, False), (0x004B, 58, 62, True), (0x006B, 47, 41, False)):
            cpu.clear_state()
            cpu.put(GAME_STATE, 0x02)
            cpu.put(MODULE, 0x07)
            cpu.put(CURRENT_MASK, 0x05)
            self._place(cpu, room, tx, ty)
            self._tick(cpu)
            self.assertEqual(cpu.get(0x7ED23E), 1 if grows else 0, (hex(room), tx, ty))

    def test_shipped_table_has_no_room09_row(self) -> None:
        """CPU harness, not earned play. F-PIT9 is fixed by a $09 jar (test_d1_room09_minish_jar),
        not by a tiny-room box: $09 is drawn at normal scale, so a box there poofs Link with no
        in-world reason. The table ends after $5B, $4B and $014D."""
        table = _pc(tso.OriginsCpu(self.lib, bytearray(self.rom_bytes), self.labels).sym("MinishTinyRoom_Table"))
        self.assertEqual(bytes(self.rom_bytes[table:table + 23]),
                         struct.pack("<HBBBBB", 0x005B, 32, 63, 0, 63, 0)
                         + struct.pack("<HBBBBB", 0x004B, 37, 58, 37, 62, 0)
                         + struct.pack("<HBBBBB", 0x014D, 6, 57, 8, 56, 0) + b"\xFF\xFF")


if __name__ == "__main__":
    unittest.main()
