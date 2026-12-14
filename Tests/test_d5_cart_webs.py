#!/usr/bin/env python3
"""LakeSnes CPU checks of the Fire Rod web burn on a built D5 cart.

CPU harness, not earned play. Runs the real compiled Sprite_DungeonWeb routines
from a built cart and its asar .sym, with the vanilla helpers stubbed (same stubs
as Tests/test_webs_and_lilypads.py). Set D5_CART and D5_SYM to the cart and sym.
CE webs are sprites 5..8 (subtype 1) of room $CE, BF web is sprite 6 of $BF.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_webs_and_lilypads as W  # noqa: E402

CART = os.environ.get("D5_CART")
SYM = os.environ.get("D5_SYM")


def cart_labels(sym: Path) -> dict[str, int]:
    labels = W.parse_sym(sym)
    out = dict(labels)
    for name, addr in labels.items():
        if name.startswith("Oracle_"):
            out.setdefault(name[len("Oracle_"):], addr)
    return out


@unittest.skipUnless(CART and SYM, "set D5_CART and D5_SYM")
class D5CartWebs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = W.lakesnes_lib()
        if cls.lib is None:
            raise AssertionError("LakeSnes cpu.c was not found")
        cls.rom = Path(CART).read_bytes()
        cls.labels = cart_labels(Path(SYM))

    def h(self):
        h = W.Harness(self.lib, self.rom, self.labels)
        h.reset_ram()
        return h

    def place(self, h, room, bit, x, y, sub=1):
        h.set_spr(W.SPR_STATE, 0x09)
        h.set_spr(W.SPR_SUBTYPE, sub)
        h.put(0x0BC0, bit)
        h.set_spr_pos(x, y)
        h.put(0x001B, 1)
        h.put16(0x00A0, room)

    def fire_rod_at(self, h, x, y):
        h.put(0x0C4A, 0x02)
        # Vanilla ancilla coords: Y lo/hi = $0BFA/$0C0E, X lo/hi = $0C04/$0C18.
        h.put(0x0BFA, (y + 4) & 0xFF)
        h.put(0x0C0E, ((y + 4) >> 8) & 0xFF)
        h.put(0x0C04, (x + 4) & 0xFF)
        h.put(0x0C18, ((x + 4) >> 8) & 0xFF)

    def burn_cycle(self, room, bit, x, y):
        h = self.h()
        self.place(h, room, bit, x, y)
        h.call("Sprite_DungeonWeb_Prep", long=True)
        self.assertEqual(h.spr(W.SPR_STATE), 0x09, "pre-burn: web should be intact")
        self.assertEqual(h.mask_word(room) & (1 << bit), 0)
        h.call("Sprite_DungeonWeb_Main")
        self.assertEqual(h.spr(W.SPR_ACTION), 0, "no flame: web must not burn")
        self.fire_rod_at(h, x, y)
        h.call("Sprite_DungeonWeb_Main")
        self.assertEqual(h.spr(W.SPR_ACTION), 1, "fire rod should start the burn")
        self.assertEqual(h.mask_word(room) & (1 << bit), 1 << bit)
        # Leave and re-enter the room: sprites are reborn, the mask stays.
        keep = {i: h.ram[W.MASK + i] for i in range(0x280)}
        h2 = self.h()
        for i, v in keep.items():
            h2.ram[W.MASK + i] = v
        self.place(h2, room, bit, x, y)
        h2.call("Sprite_DungeonWeb_Prep", long=True)
        self.assertEqual(h2.spr(W.SPR_STATE), 0x00, "re-entry: burned web must stay gone")
        # A different web of the same room is unaffected.
        h3 = self.h()
        for i, v in keep.items():
            h3.ram[W.MASK + i] = v
        other = (bit + 1) % 16
        self.place(h3, room, other, x + 16, y)
        h3.call("Sprite_DungeonWeb_Prep", long=True)
        self.assertEqual(h3.spr(W.SPR_STATE), 0x09, "neighbour web must still be there")

    def test_ce_four_webs_each_burn_and_persist(self):
        for bit, (tx, ty) in zip((5, 6, 7, 8), ((25, 15), (26, 15), (25, 16), (26, 16))):
            with self.subTest(bit=bit):
                self.burn_cycle(0xCE, bit, tx * 16, ty * 16)

    def test_bf_web_burns_and_persists(self):
        self.burn_cycle(0xBF, 6, 2 * 16, 23 * 16)


if __name__ == "__main__":
    unittest.main()
