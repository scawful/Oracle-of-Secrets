#!/usr/bin/env python3
"""D1 stretch-mushroom landing trap (tester F-TRAP, v6 r2-d1 tape d9).

A short (tier-0 arc) Gust Jar launch west off the east Blue mushroom ($1A,
root (5280,896)) lands Link at x 5270, 2 px inside the root's solid box.
Sprite_PlayerCantPassThrough (vanilla Sprite_BehaveAsBarrier) blocks Link only by
restoring $22/$20 from $0FC2/$0FC4 (his start-of-frame position, set in Link_Main)
while he overlaps, so a landing inside the box left him unable to move on any axis.
StretchMushroom_Idle must move that SAVED start position out of the box (1 px/frame,
least-penetration axis) while a Link who starts outside stays blocked exactly as on
the unfixed cartridge (walk-in controls from all four sides) and launch arcs stay
unchanged.

Runs the compiled cartridge in LakeSNES (OOS_TEST_ROM + OOS_TEST_SYM, or a
shadow build). The trap tests fail on the 796decc1e cartridge, pass with the fix;
the walk-in controls pass on both.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = REPO_ROOT / "Tests"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import test_shrine_origins as tso  # noqa: E402

LINK_Y, LINK_X = 0x7E0020, 0x7E0022
SPR_X, SPR_XH = 0x7E0D10, 0x7E0D30
SPR_Y, SPR_YH = 0x7E0D00, 0x7E0D20
SPR_ACTION, SPR_MISCA, SPR_MISCB, SPR_MISCC = 0x7E0D80, 0x7E0DA0, 0x7E0DB0, 0x7E0DE0
SPR_STATE, SPR_SUBTYPE, SPR_LAYER, SPR_PRIO = 0x7E0DD0, 0x7E0E30, 0x7E0F20, 0x7E0E40

ROOT_X, ROOT_Y = 5280, 896  # D1 $1A east Blue mushroom ($66 sub 1)


def overlaps(link_x: int, link_y: int, sx: int = ROOT_X, sy: int = ROOT_Y) -> bool:
    """Sprite_SetupHitBox00 with SprHeight 0 (vanilla $06F1F6)."""
    return -11 <= link_x - sx <= 11 and -16 <= link_y - sy <= 7


class StretchMushroomEjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._ctx = None
        rom, sym = os.environ.get("OOS_TEST_ROM"), os.environ.get("OOS_TEST_SYM")
        if rom and sym and Path(rom).is_file() and Path(sym).is_file():
            rom_path, sym_path = Path(rom), Path(sym)
        else:
            base, asar, z3ed = tso._find_base_rom_readonly(), tso._find_asar(), tso._find_z3ed()
            if not base or not asar or not z3ed:
                raise unittest.SkipTest("asar, z3ed, or read-only oos168.sfc missing")
            cls._ctx, rom_path, sym_path, *_ = tso._build_shadow_rom(base, asar, z3ed)
        cls.lib = tso._get_lakesnes_lib()
        if not cls.lib:
            raise unittest.SkipTest("LakeSNES native library missing")
        cls.rom_bytes = rom_path.read_bytes()
        cls.labels = tso._parse_wla_symbols(sym_path)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._ctx is not None:
            cls._ctx.cleanup()

    def _cpu(self, sub: int = 1) -> "tso.OriginsCpu":
        cpu = tso.OriginsCpu(self.lib, bytearray(self.rom_bytes), self.labels)
        cpu.word(0x7E0FD8, ROOT_X)          # vanilla per-frame sprite coords
        cpu.word(0x7E0FDA, ROOT_Y)
        cpu.put(SPR_STATE, 0x09)
        cpu.put(SPR_SUBTYPE, sub)
        cpu.put(SPR_PRIO, 0x80)             # harmless: barrier keeps the carry
        cpu.put(SPR_X, ROOT_X & 0xFF)
        cpu.put(SPR_XH, ROOT_X >> 8)
        cpu.put(SPR_Y, ROOT_Y & 0xFF)
        cpu.put(SPR_YH, ROOT_Y >> 8)
        return cpu

    def _idle_frame(self, cpu, dx: int = 0, dy: int = 0) -> None:
        """One frame as vanilla runs it: Link_Main saves his position to
        $0FC2/$0FC4, his input moves $22/$20 by (dx,dy), then the mushroom Idle runs;
        an overlapping barrier restores Link from $0FC2/$0FC4 (Sprite_HaltAllMovement
        -> Sprite_CancelHookshot)."""
        cpu.word(0x7E0FC2, cpu.get16(LINK_X))
        cpu.word(0x7E0FC4, cpu.get16(LINK_Y))
        cpu.word(LINK_X, cpu.get16(LINK_X) + dx)
        cpu.word(LINK_Y, cpu.get16(LINK_Y) + dy)
        cpu.call("StretchMushroom_Idle", x=0, db=0x00, long_call=False, m8=True, x8=True)

    def _walk_up(self, link_x: int, link_y: int, frames: int = 8, up: bool = True):
        cpu = self._cpu()
        cpu.word(LINK_X, link_x)
        cpu.word(LINK_Y, link_y)
        for _ in range(frames):
            self._idle_frame(cpu, dy=-1 if up else 0)
        return cpu

    def test_f_trap_landing_inside_box_can_walk_out(self) -> None:
        # Tester d9: Link landed at (5270,895); Up did nothing for 100+ frames.
        self.assertTrue(overlaps(5270, 895))
        cpu = self._walk_up(5270, 895)
        x, y = cpu.get16(LINK_X), cpu.get16(LINK_Y)
        self.assertFalse(overlaps(x, y), f"Link still inside the solid box at ({x},{y})")
        self.assertLess(y, 895, "Up never moved Link (trapped)")

    def test_ejects_along_launch_direction_by_least_penetration(self) -> None:
        # 2 px deep on the west side: pushed 2 px west only (x 5268 = tester's freed spot).
        cpu = self._walk_up(5270, 895, frames=2, up=False)
        self.assertEqual(cpu.get16(LINK_X), 5268)
        self.assertEqual(cpu.get16(LINK_Y), 895)

    def test_every_side_ejects(self) -> None:
        for lx, ly in ((5290, 900), (5272, 880), (5280, 905), (5280, 885), (5280, 896)):
            with self.subTest(link=(lx, ly)):
                cpu = self._cpu()
                cpu.word(LINK_X, lx)
                cpu.word(LINK_Y, ly)
                for _ in range(26):
                    self._idle_frame(cpu)
                self.assertFalse(overlaps(cpu.get16(LINK_X), cpu.get16(LINK_Y)))

    def test_control_clear_link_and_airborne_link_untouched(self) -> None:
        for lx, ly, st in ((5268, 895, 0), (5250, 895, 0), (5280, 870, 0), (5270, 895, 2)):
            with self.subTest(link=(lx, ly), state=st):
                cpu = self._cpu()
                cpu.word(LINK_X, lx)
                cpu.word(LINK_Y, ly)
                cpu.put(0x7E005D, st)       # 2 = launched / ledge-hop: never walled
                for _ in range(4):
                    self._idle_frame(cpu)
                self.assertEqual((cpu.get16(LINK_X), cpu.get16(LINK_Y)), (lx, ly))

    def test_control_walk_in_stays_blocked_from_all_sides(self) -> None:
        # Walking speed alternates 1/2 px per frame straight at the root from just
        # outside the box: Link must never get inside (same as the unfixed cart).
        starts = {"east": (ROOT_X + 12, ROOT_Y - 4, -1, 0), "west": (ROOT_X - 12, ROOT_Y - 4, 1, 0),
                  "south": (ROOT_X, ROOT_Y + 8, 0, -1), "north": (ROOT_X, ROOT_Y - 17, 0, 1)}
        for name, (lx, ly, sx, sy) in starts.items():
            with self.subTest(side=name):
                self.assertFalse(overlaps(lx, ly))
                cpu = self._cpu()
                cpu.word(LINK_X, lx)
                cpu.word(LINK_Y, ly)
                for f in range(60):
                    step = 1 + (f & 1)
                    self._idle_frame(cpu, dx=sx * step, dy=sy * step)
                    pos = (cpu.get16(LINK_X), cpu.get16(LINK_Y))
                    self.assertFalse(overlaps(*pos), f"walked into the root at {pos} on frame {f}")

    def _dofling(self, tier: int, length: int, grounded: bool):
        cpu = self._cpu(sub=1 if tier else 0)
        cpu.add_stub(self.labels.get("Oracle_Link_ResetSwimmingState", 0x07983A), "swim")
        cpu.add_stub(self.labels.get("Oracle_FeatherFlip_StartLaunch", 0x5FEABF), "flip")
        cpu.put(SPR_ACTION, 0x01)
        cpu.put(SPR_MISCA, 0x03)            # pull right -> launch west
        cpu.put(SPR_MISCB, length)
        cpu.put(SPR_MISCC, tier)
        cpu.word(LINK_X, ROOT_X + 0x24)
        cpu.word(LINK_Y, ROOT_Y)
        cpu.call("StretchMushroom_DoFling", x=0, db=0x00, long_call=False, m8=True, x8=True)
        return cpu

    def test_control_launch_arcs_unchanged(self) -> None:
        # Light pull (tier-0 arc): speed $14 west, $29/$02C7 $24, $46 $20.
        cpu = self._dofling(tier=1, length=0x0C, grounded=True)
        self.assertEqual(cpu.get(0x7E005D), 2)
        self.assertEqual(cpu.get(0x7E0028), 0xEC)           # -$14
        self.assertEqual((cpu.get(0x7E0029), cpu.get(0x7E02C7), cpu.get(0x7E0046)), (0x24, 0x24, 0x20))
        self.assertEqual(cpu.get(0x7E002F), 0x04)
        # Full Gust launch (tier 1, >= 24 px): speed $30 west, arc $32, snapped 36 px east.
        cpu = self._dofling(tier=1, length=0x24, grounded=True)
        self.assertEqual(cpu.get(0x7E0028), 0xD0)           # -$30
        self.assertEqual((cpu.get(0x7E0029), cpu.get(0x7E02C7), cpu.get(0x7E0046)), (0x32, 0x32, 0x20))
        self.assertEqual(cpu.get16(LINK_X), ROOT_X + 0x24)
        # Red hand/light launch (tier 0): same short arc.
        cpu = self._dofling(tier=0, length=0x10, grounded=True)
        self.assertEqual(cpu.get(0x7E0028), 0xEC)
        self.assertEqual(cpu.get(0x7E0029), 0x24)


if __name__ == "__main__":
    unittest.main()
