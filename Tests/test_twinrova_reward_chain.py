#!/usr/bin/env python3
"""Compiled 65816 proof of D5 Twinrova's reward chain on a built cart.

Runs the real vanilla + Oracle routines from a compiled cart on LakeSnes:

1. Explode_VerifyPrizing ($09EE0F): a dying Twinrova ($CE) in room $AC spawns the
   Heart Container ($EA) on floor (south-wall dais fallback, see
   twinrova_heart_drop.asm).
2. RoomTag_GetHeartForPrize ($01C709, tag $25): once the heart sets $0403&$80 the
   falling Crystal ancilla ($29) spawns, in Light World and in Eon Abyss, even
   if the Courage pendant ($7EF374 & $04) is already owned.
3. Ancilla3E_RisingCrystal ($08CBF2): the rising crystal ORs the D5 crystal bit
   ($7EF37A |= $04, dungeon $12) and starts the exit.

Broken control: the same cart with the $01C715 hook bytes restored to the pre-hook
`LDA.l $7EF3CA` must FAIL step 2 for the Eon Abyss + Courage-pendant case.

Cart: env D5_BOSS_ROM / D5_BOSS_SYM, else Roms/oos168x.{sfc,sym}.
This is CPU evidence, not earned play.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_bosses_sfx_polish import CpuHarness, get_lakesnes_lib, lorom_pc, parse_sym  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ROM_PATH = Path(os.environ.get("D5_BOSS_ROM", ROOT / "Roms/oos168x.sfc"))
SYM_PATH = Path(os.environ.get("D5_BOSS_SYM", ROM_PATH.with_suffix(".sym")))

CRYSTALS, PENDANTS, WORLD = 0x7EF37A, 0x7EF374, 0x7EF3CA
D5_CRYSTAL_BIT = 0x04
ANC_TYPE = 0x0C4A
VANILLA_HOOK_BYTES = bytes([0xAF, 0xCA, 0xF3, 0x7E])  # LDA.l $7EF3CA


def _load():
    if not ROM_PATH.is_file() or not SYM_PATH.is_file():
        return None, None, None
    lib = get_lakesnes_lib()
    if not lib:
        return None, None, None
    return lib, ROM_PATH.read_bytes(), parse_sym(SYM_PATH)


class TwinrovaRewardChainTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib, cls.rom, cls.syms = _load()
        if cls.lib is None:
            raise unittest.SkipTest("LakeSnes or cart (D5_BOSS_ROM) unavailable")

    def _h(self, rom: bytes | None = None, db: int = 0x01) -> CpuHarness:
        h = CpuHarness(self.lib, rom if rom is not None else self.rom, self.syms, default_db=db)
        return h

    def _ancillas(self, h, kind):
        return [s for s in range(10) if h.get(ANC_TYPE + s) == kind]

    def _tag_case(self, h, world, pendants):
        h.put16(0xA0, 0x00AC)
        h.put(0x040C, 0x12)           # dungeon $12 = Ice Palace slot = D5
        h.put(0x0403, 0x80)           # heart container pickup flagged the room
        h.put(0x0E, 0)
        h.put(0xAE, 0x25)             # RoomTag_GetHeartForPrize
        h.put(WORLD, world)
        h.put(CRYSTALS, 0)
        h.put(PENDANTS, pendants)
        h.call_jsr(0x01C709, db=0x01, max_steps=20000)

    def test_crystal_falls_in_both_worlds_with_or_without_courage_pendant(self):
        # Oracle patches $01C71B/$01C727 (Dungeons/dungeons.asm): world 0 reads Crystals,
        # world $40 reads Pendants. Twinrova_PrizeWorldCheck forces the Crystals branch in $AC.
        for world in (0x00, 0x40):
            for pend in (0x00, 0x04):
                with self.subTest(world=world, pendants=pend):
                    h = self._h()
                    self._tag_case(h, world, pend)
                    self.assertEqual(len(self._ancillas(h, 0x29)), 1, "falling crystal ancilla")
                    self.assertEqual(h.get(0xAE), 0, "tag consumed")

    def test_owned_crystal_does_not_fall_twice(self):
        for world in (0x00, 0x40):
            with self.subTest(world=world):
                h = self._h()
                h.put16(0xA0, 0x00AC); h.put(0x040C, 0x12); h.put(0x0403, 0x80)
                h.put(0xAE, 0x25); h.put(WORLD, world)
                h.put(CRYSTALS, D5_CRYSTAL_BIT); h.put(PENDANTS, 0)
                h.call_jsr(0x01C709, db=0x01, max_steps=20000)
                self.assertEqual(self._ancillas(h, 0x29), [])
                self.assertEqual(h.get(0xAE), 0, "tag deleted")

    def test_broken_control_without_hook_loses_crystal_in_abyss(self):
        broken = bytearray(self.rom)
        pc = lorom_pc(0x01C715)
        self.assertEqual(broken[pc], 0x22, "cart must JSL at $01C715 (hook present)")
        broken[pc:pc + 4] = VANILLA_HOOK_BYTES
        # Fight happens in Eon Abyss ($7EF3CA=$40); Courage pendant ($04) owned.
        h = self._h(bytes(broken))
        self._tag_case(h, 0x40, 0x04)
        self.assertEqual(self._ancillas(h, 0x29), [], "control reproduces the missing crystal")
        # the same inputs on the real cart award it
        h2 = self._h()
        self._tag_case(h2, 0x40, 0x04)
        self.assertEqual(len(self._ancillas(h2, 0x29)), 1)

    def test_rising_crystal_sets_d5_crystal_bit(self):
        for world in (0x00, 0x40):
            with self.subTest(world=world):
                h = self._h(db=0x08)
                slot = 0
                h.put16(0xA0, 0x00AC)
                h.put(0x040C, 0x12)
                h.put(WORLD, world)
                h.put(CRYSTALS, 0x03)           # D1 + other bit already earned
                h.put(ANC_TYPE + slot, 0x3E)
                h.put(0x0BFA + slot, 0x40); h.put(0x0C0E + slot, 0x00)
                h.put16(0x0122, 0)
                h.put(0x11, 0)
                h.call_jsr(self.syms.get("Ancilla3E_RisingCrystal", 0x08CBF2), x=slot, db=0x08,
                           max_steps=60000)
                self.assertEqual(h.get(CRYSTALS), 0x03 | D5_CRYSTAL_BIT)
                self.assertEqual(h.get(0x11), 0x18, "exit/fade submodule started")

    def test_heart_container_spawns_on_boss_death(self):
        for world in (0x00, 0x40):
            with self.subTest(world=world):
                h = self._h(db=0x09)
                h.put16(0xA0, 0x00AC)
                h.put(WORLD, world)
                h.put(0x5B, 0)
                slot = 0
                h.put(0x0E20 + slot, 0xCE)
                h.put(0x0DD0 + slot, 0x04)
                h.put(0x0DF0 + slot, 0x20)
                # dying witch on open dais floor (room 0x19xx/0x15xx quadrant)
                h.put(0x0D10 + slot, 0x43); h.put(0x0D30 + slot, 0x19)
                h.put(0x0D00 + slot, 0xB9); h.put(0x0D20 + slot, 0x15)
                h.call_jsr(0x09EE0F, x=slot, db=0x09, max_steps=60000)
                hearts = [s for s in range(16) if h.get(0x0E20 + s) == 0xEA and h.get(0x0DD0 + s) != 0]
                self.assertEqual(len(hearts), 1, "Heart Container ($EA) spawned")
                s = hearts[0]
                hx = h.get(0x0D10 + s) | h.get(0x0D30 + s) << 8
                hy = h.get(0x0D00 + s) | h.get(0x0D20 + s) << 8
                self.assertEqual((hx, hy), (0x1943, 0x15C9))


    def test_lethal_hit_clears_friends_then_heart_spawns(self):
        """Main witch HP 0 with prisms/mirage/keese alive: CheckIfDead -> boss death -> heart."""
        h = self._h(db=0x32)
        h.put16(0xA0, 0x00AC); h.put(WORLD, 0x40); h.put(0x5B, 0)
        main = 0
        h.put(0x0E20 + main, 0xCE); h.put(0x0DD0 + main, 0x09); h.put(0x0E30 + main, 0)
        h.put(0x0D80 + main, 0x09); h.put(0x0E50 + main, 0)
        h.put(0x0D10 + main, 0x43); h.put(0x0D30 + main, 0x19)
        h.put(0x0D00 + main, 0xB9); h.put(0x0D20 + main, 0x15)
        for slot, sub in ((1, 2), (2, 3), (3, 1)):      # fire prism, ice prism, mirage
            h.put(0x0E20 + slot, 0xCE); h.put(0x0DD0 + slot, 0x09); h.put(0x0E30 + slot, sub)
            h.put(0x0E50 + slot, 0x10)
        h.put(0x0E20 + 4, 0x12); h.put(0x0DD0 + 4, 0x09)  # a stray enemy (keese-class)
        h.call_jsr(self.syms["Oracle_Sprite_Twinrova_CheckIfDead"], x=main, db=0x32, max_steps=20000)
        self.assertEqual(h.get(0x0DD0 + main), 0x04)
        self.assertEqual(h.get(0x0D80 + main), 0x0A)
        self.assertEqual(h.get(0x0D90 + main), 0x00)
        for slot in (1, 2, 3):
            self.assertEqual(h.get(0x0DD0 + slot), 0, f"friend slot {slot} cleared")
        # native explosion timer reaches $20, then the screen-clear check and heart spawn
        h.put(0x0DF0 + main, 0x20)
        h.put(0x0DD0 + 4, 0)
        h.call_jsr(0x09EE0F, x=main, db=0x09, max_steps=60000)
        hearts = [s for s in range(16) if h.get(0x0E20 + s) == 0xEA and h.get(0x0DD0 + s) != 0]
        self.assertEqual(len(hearts), 1)


if __name__ == "__main__":
    unittest.main()
