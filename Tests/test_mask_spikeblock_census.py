#!/usr/bin/env python3
"""Row 585: every mask/form attack must spare the D4 $037 moving spike block ($8A).

Compiled 65816 LakeSNES tests (headless; no emulator play). Each attack runs
its real entry routine twice on a scene that differs only in one byte:

  * example: room-placed $8A ($0E90 == 0) -> state/HP/recoil/speed/position
    must be unchanged (it keeps sliding on its authored axis);
  * control: Mothula-spawned $8A ($0E90 != 0) -> the same attack must still
    affect it (proves the attack reaches the sprite and the guard is narrow).

Row 548 fixed the Deku spin; this suite covers the other attacks.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "Tests"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from _lakesnes_cache import find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402
from test_mask_abilities_phase1 import (  # noqa: E402
    _parse_sym,
    _resolve_rom_and_sym,
    _run_until,
)

SLOT = 5
# (offset into the per-slot tables)
SPR_FIELDS = {
    "state": 0x0DD0, "hp": 0x0E50, "recoil": 0x0EA0, "yrecoil": 0x0F30,
    "xrecoil": 0x0F40, "yspeed": 0x0D40, "xspeed": 0x0D50,
    "x": 0x0D10, "xh": 0x0D30, "y": 0x0D00, "yh": 0x0D20, "timer": 0x0DF0,
    "stun": 0x0B58,
}


def snap(f: Fixture, slot: int = SLOT) -> dict[str, int]:
    return {k: f.get(a + slot) for k, a in SPR_FIELDS.items()}


class MaskSpikeBlockCensus(unittest.TestCase):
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

    # -- scene ---------------------------------------------------------------
    def _scene(self, *, mothula: bool, mask: int = 0, subtype: int = 0) -> Fixture:
        """Underworld room $37 with one $8A in slot 5 at the same spot as Link.

        Prepared through the real vanilla sprite prep ($0684DA), as row 548 does.
        """
        f = Fixture(self.lib, self.rom, self.syms)
        f.put(0x10, 0x07)
        f.put(0x11, 0x00)
        f.put(0x1B, 1)
        f.put(0x8A, 0x00)
        f.put(0xA0, 0x37)
        f.put(0xEE, 0x00)
        f.word(0x20, 0x0200)
        f.word(0x22, 0x0200)
        f.word(0xE8, 0x0180)
        f.word(0xE2, 0x0180)
        f.put(0x7ECF65, 1 ^ 0x00 ^ 0x37)  # FormAction_AreaKey pre-sync
        f.put(0x7ECF60, 0xFF)
        f.word(0x0FE2, 0x01D0)
        f.word(0x0FE4, 0x0000)
        f.put(0x02B2, mask)
        f.put(0x7EF36E, 0x40)  # MP
        f.put(0x7EF36D, 0x80)
        f.put(0x0DD0 + SLOT, 8)
        f.put(0x0E20 + SLOT, 0x8A)
        f.put(0x0E30 + SLOT, subtype)
        f.put(0x0D10 + SLOT, 8)
        f.put(0x0D30 + SLOT, 2)
        f.put(0x0D00 + SLOT, 8)
        f.put(0x0D20 + SLOT, 2)
        f.put(0x0FA0, SLOT)
        _run_until(f, 0x0684DA, x=SLOT)
        f.put(0x0E90 + SLOT, 1 if mothula else 0)
        return f

    def _example_and_control(self, mask: int, attack, *, subtype: int = 0,
                             control_must_change: bool = True) -> None:
        # Example: room-placed block, must be untouched.
        f = self._scene(mothula=False, mask=mask, subtype=subtype)
        before = snap(f)
        self.assertEqual(before["state"], 9 if before["state"] == 9 else 8)
        attack(f)
        after = snap(f)
        self.assertEqual(after, before, "room $8A was affected by the attack")
        f.close()
        # Control: Mothula-spawned block still takes the hit.
        g = self._scene(mothula=True, mask=mask, subtype=subtype)
        b2 = snap(g)
        attack(g)
        a2 = snap(g)
        if control_must_change:
            self.assertNotEqual(a2, b2, "control $8A (Mothula) was not reached; test is vacuous")
        g.close()

    # -- helpers to drive the real routines ---------------------------------
    def _bbutton(self, f: Fixture) -> None:
        f.put(0xF4, 0x80)
        _run_until(f, self._sym("FormAbilities_HandleBButton"))

    def _xbutton(self, f: Fixture) -> None:
        f.put(0xF6, 0x40)
        _run_until(f, self._sym("FormAbilities_HandleXButton"))

    # -- radial family (FormAbilities_RadialHitSprites) -----------------------
    def test_deku_spin_b(self) -> None:
        self._example_and_control(0x01, self._bbutton)

    def test_wolf_pounce_b(self) -> None:
        self._example_and_control(0x03, self._bbutton)

    def test_zora_fin_swipe_b(self) -> None:
        self._example_and_control(0x02, self._bbutton)

    def test_deku_shell_x(self) -> None:
        self._example_and_control(0x01, self._xbutton)

    def test_zora_barrier_x(self) -> None:
        self._example_and_control(0x02, self._xbutton)

    def test_wolf_howl_x(self) -> None:
        self._example_and_control(0x03, self._xbutton)

    def test_wolf_pounce_tick(self) -> None:
        def attack(f: Fixture) -> None:
            f.put(0x7ECF65, f.get(0x7ECF65))
            f.put(self._sym("WolfPounce_Timer"), 11)  # ticks to 10 -> even -> hitbox
            f.put(self._sym("WolfPounce_Dir"), 0x00)
            _run_until(f, self._sym("FormAbilities_TickWolf"), db=0x7E, long_return=False)
        self._example_and_control(0x03, attack)

    def test_zora_barrier_tick(self) -> None:
        def attack(f: Fixture) -> None:
            f.put(self._sym("ZoraBarrier_Timer"), 9)  # ticks to 8 -> AND 3 == 0 -> zap
            _run_until(f, self._sym("FormAbilities_TickZora"), db=0x7E, long_return=False)
        self._example_and_control(0x02, attack)

    def test_moosh_slam_ground_pound(self) -> None:
        def attack(f: Fixture) -> None:
            f.put(self._sym("Moosh_State"), 2)  # dive; $24 == 0 -> hit_ground radial slam
            f.put(0x24, 0)
            f.put(0x5D, 0x0A)
            _run_until(f, self._sym("Moosh_AirStateTick"), db=0x07)
        self._example_and_control(0x07, attack)

    # -- point-hit family (ExtraMasks_HitSpritePoint_Near) --------------------
    def test_goron_punch_and_roll(self) -> None:
        # Punch and roll both call Goron_HitAtPoint_Near (goron_mask.asm:601,618,755).
        def attack(f: Fixture) -> None:
            f.word(0x00, 0x0210)  # sprite X16 + 8
            f.word(0x02, 0x0210)
            f.put(0x06, 0x06)
            _run_until(f, self._sym("Goron_HitAtPoint_Near"), db=0x7E, a=3, long_return=False)
        self._example_and_control(0x0B, attack)

    def test_frog_tongue_tip(self) -> None:
        def attack(f: Fixture) -> None:
            f.put(self._sym("FrogTongue_State"), 1)
            f.put(self._sym("FrogTongue_Dir"), 0x02)
            f.put(self._sym("FrogTongue_Length"), 0x08)
            # Tip = Link + mouth offset (down) + length: park the sprite on it.
            f.word(0x20, 0x01F0)
            _run_until(f, self._sym("FrogTongue_Tick_Near"), db=0x7E, long_return=False)
        self._example_and_control(0x0C, attack)

    def test_fierce_deity_beam(self) -> None:
        def attack(f: Fixture) -> None:
            f.put(self._sym("HelixBeam_Active"), 1)
            f.put(self._sym("HelixBeam_Timer"), 8)
            f.put(self._sym("HelixBeam_Dir"), 0x06)
            f.put(self._sym("HelixBeam_AreaKey"), 0x37)
            f.word(self._sym("HelixBeam_XLo"), 0x0200 + 8 - 4)  # moves +4 -> centre of the sprite
            f.word(self._sym("HelixBeam_YLo"), 0x0210)
            _run_until(f, self._sym("HelixBeam_Tick_Near"), db=0x7E, long_return=False)
        self._example_and_control(0x0D, attack)

    def test_fierce_deity_tempest_wave(self) -> None:
        def attack(f: Fixture) -> None:
            f.put(self._sym("HelixTempest_Timer"), 24)  # phase 2 nova
            f.put(self._sym("HelixTempest_AreaKey"), 0x37)
            f.put(self._sym("HelixTempest_WaveMask"), 0x08)  # right wave
            f.put(self._sym("HelixTempest_Dist"), 0x00)     # +4 this tick
            f.word(self._sym("HelixTempest_XLo"), 0x0210 - 4)
            f.word(self._sym("HelixTempest_YLo"), 0x0210)
            _run_until(f, self._sym("HelixTempest_Tick_Near"), db=0x7E, long_return=False)
        self._example_and_control(0x0D, attack)

    def test_fierce_deity_tempest_cyclone(self) -> None:
        def attack(f: Fixture) -> None:
            _run_until(f, self._sym("HelixTempest_CycloneAoE_Near"), db=0x7E, long_return=False)
        self._example_and_control(0x0D, attack)


if __name__ == "__main__":
    unittest.main()
