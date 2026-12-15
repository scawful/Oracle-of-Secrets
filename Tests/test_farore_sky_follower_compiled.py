#!/usr/bin/env python3
"""Compiled 65816 LakeSNES tests for D-19: Farore Sky follower ($87).

Runs against an assembled Oracle of Secrets ROM (OOS_TEST_ROM / OOS_TEST_SYM,
or Roms/oos168x.sfc + .sym) to verify the 7-commit Farore Sky follower port
(excluding rejected fc397cf SkyD8Gate_StairTalk):

  1. Rejected fc397cf symbol (SkyD8Gate_StairTalk) is absent.
  2. OW $87 scroll (ReadSpriteGfxByArea) and D8 door return
     (ReadSpecialSpriteGfx + LoadSpecialOverworld_Interupt palette hook) supply
     spriteset $09 and green OBJ5 palette ($01) only when unset/empty ($10/$00),
     preserving authored replacements and neighboring areas.
  3. SkyFarore_Frame (Bank $79 overflow, DBR=$30): hidden until 16 grounded
     steps, trails 15 moves behind across turns, calls Bank $30 draw wrapper
     with synced $0FD8/$0FDA, faces Link at rest via real vanilla $06EB30, and
     pauses recording during TapRoll_State == 4 wall-bonk recoil.
  4. SkyFarore_Talk: opens $0284 (sealed) / $0285 (open) ONLY on fresh A facing
     her within +-26px, consuming armed TapRoll_State == 1 without touching an
     active roll (TapRoll_State == 2).
  5. Occupied global follower ($7EF3CC != 0) suppresses the trail without
     touching $1A00..$1A77 and prevents SkyD8Gate_OnTempestStrike from queuing
     SkyD8Gate_BeatPending.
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
from test_mask_abilities_phase2 import _parse_sym, _resolve_rom_and_sym, _run_until  # noqa: E402


def _lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


class FaroreSkyFollowerCompiledTests(unittest.TestCase):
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

    def _fresh_fx(self) -> Fixture:
        f = Fixture(self.lib, self.rom, self.syms)
        f.stubs.clear()
        return f

    def test_01_rejected_stair_talk_is_absent(self) -> None:
        self.assertNotIn("Oracle_SkyD8Gate_StairTalk", self.syms)
        self.assertNotIn("SkyD8Gate_StairTalk", self.syms)
        # Candidate MUST export SkyFarore_Frame in Bank $79 sprite overflow.
        frame = self._sym("SkyFarore_Frame")
        self.assertEqual((frame >> 16) & 0x7F, 0x79)

    def test_02_sky_87_scroll_and_d8_return_resources(self) -> None:
        # 2a. SpecialOverworld_ReadSpriteGfxByArea ($87) & ReadSpecialSpriteGfx ($07)
        by_area = self._sym("SpecialOverworld_ReadSpriteGfxByArea")
        special = self._sym("SpecialOverworld_ReadSpecialSpriteGfx")
        lyra_by_area = self._sym("Lyra_ReadSpriteGfxByArea")
        lyra_special = self._sym("Lyra_ReadSpecialSpriteGfx")

        for entry, stub_addr, bias in (
            (by_area, lyra_by_area, 0x00),
            (special, lyra_special, 0x80),
        ):
            for area, current, expected_a, expected_pal in (
                (0x86, 0x10, 0x10, 0x00),
                (0x87, 0x10, 0x09, 0x01),
                (0x88, 0x10, 0x10, 0x00),
                (0x87, 0x3E, 0x3E, 0x00),
                (0x87, 0xFF, 0x01, 0x00),
                (0xB6, 0x1B, 0x32, 0x00),
            ):
                with self.subTest(entry=hex(entry), area=hex(area), current=hex(current)):
                    f = self._fresh_fx()
                    try:
                        idx = area - bias
                        f.put(0x7EFDC7, 0x00)

                        def _ret_cur(fx: Fixture, val: int = current) -> None:
                            fx.cpu.a = (fx.cpu.a & 0xFF00) | val
                            fx.cpu.z = val == 0
                            fx.cpu.n = bool(val & 0x80)

                        res = _run_until(
                            f,
                            entry,
                            db=0x0E,
                            x=idx,
                            jsl_stubs={stub_addr: _ret_cur},
                        )
                        self.assertEqual(res, "RETURN")
                        self.assertEqual((f.cpu.a & 0xFF, f.cpu.x & 0xFF), (expected_a, idx))
                        self.assertEqual(f.get(0x7EFDC7), expected_pal)
                    finally:
                        f.close()

            # Existing non-zero $7EFDC7 palette is preserved.
            f = self._fresh_fx()
            try:
                f.put(0x7EFDC7, 0x08)

                def _ret_10(fx: Fixture) -> None:
                    fx.cpu.a = (fx.cpu.a & 0xFF00) | 0x10
                    fx.cpu.z = False
                    fx.cpu.n = False

                res = _run_until(f, entry, db=0x0E, x=0x87 - bias, jsl_stubs={stub_addr: _ret_10})
                self.assertEqual(res, "RETURN")
                self.assertEqual(f.get(0x7EFDC7), 0x08)
            finally:
                f.close()

        # 2b. LoadSpecialOverworld_Interupt $87 palette fallback right after LyraCall_SpecialPalette_0
        call_addr = self._sym("LyraCall_SpecialPalette_0")
        after_call = call_addr + 4  # JSL.l Lyra_ReadSpecialPalette is 4 bytes
        # Expected bytes: BNE +6 (D0 06), CPX #$07 (E0 07), BNE +2 (D0 02), LDA #$01 (A9 01)
        pc = _lorom_pc(after_call)
        self.assertEqual(
            self.rom[pc : pc + 8],
            bytes([0xD0, 0x06, 0xE0, 0x07, 0xD0, 0x02, 0xA9, 0x01]),
            "D8 return special-palette fallback for $87 missing after LyraCall_SpecialPalette_0",
        )

    def _step_farore(
        self,
        f: Fixture,
        draw_log: list[tuple[int, int, int]],
        msg_log: list[int],
    ) -> None:
        farore_long = self._sym("Sprite_Farore_Long")
        draw_long = self._sym("Farore_DrawOutdoorAndShadow_Long")
        check_active = self._sym("Sprite_CheckActive")
        show_msg = self._sym("Sprite_ShowMessageUnconditional")

        def _on_draw(fx: Fixture) -> None:
            x = fx.get(0x0FD8) | (fx.get(0x0FD9) << 8)
            y = fx.get(0x0FDA) | (fx.get(0x0FDB) << 8)
            draw_log.append((x, y, fx.get(0x0D90)))

        def _on_check_active(fx: Fixture) -> None:
            fx.cpu.c = True

        def _on_msg(fx: Fixture) -> None:
            msg_log.append((fx.cpu.a & 0xFF) | ((fx.cpu.y & 0xFF) << 8))

        res = _run_until(
            f,
            farore_long,
            db=0x06,
            x=0x00,
            jsl_stubs={
                draw_long: _on_draw,
                check_active: _on_check_active,
                show_msg: _on_msg,
            },
        )
        self.assertEqual(res, "RETURN")

    def test_03_trail_hidden_then_follows_turns_rest_facing_and_recoil_pause(self) -> None:
        f = self._fresh_fx()
        try:
            f.put(0x10, 0x09)
            f.put(0x11, 0x00)
            f.put(0x1B, 0x00)      # outdoors
            f.put(0x8A, 0x87)      # OW $87 Sky Aether Spire
            f.put(0x0DD0, 0x09)    # active sprite slot 0
            f.put(0x7EF3CC, 0x00)  # no global follower
            draw_log: list[tuple[int, int, int]] = []
            msg_log: list[int] = []

            # Walk 20px north, then 12px east (32 samples total)
            track = [(3824, 270 - i, 0x00) for i in range(20)]
            track += [(3825 + i, 251, 0x06) for i in range(12)]
            for i, (x, y, face) in enumerate(track):
                f.word(0x22, x)
                f.word(0x20, y)
                f.put(0x2F, face)
                self._step_farore(f, draw_log, msg_log)
                if i < 15:
                    self.assertEqual(len(draw_log), 0, f"Farore drew prematurely at step {i}")
                else:
                    self.assertEqual(len(draw_log), i - 14)
                    self.assertEqual(draw_log[-1][:2], (track[i - 15][0], track[i - 15][1]))
                    self.assertIn(draw_log[-1][2], (0x00, 0x01, 0x03, 0x04, 0x06, 0x07))

            # Idle frame: real vanilla $06EB30 faces Link (east of Farore -> right frame $06)
            self._step_farore(f, draw_log, msg_log)
            self.assertEqual(draw_log[-1][2], 0x06, "At rest, Farore should face Link to her east ($06)")

            # Wall-bonk recoil (TapRoll_State == 4): must NOT advance trail cursor SprMiscB ($0DB0)
            tap_state = self._sym("TapRoll_State")
            cursor_before = f.get(0x0DB0)
            f.put(tap_state, 0x04)
            f.word(0x22, track[-1][0] - 4)
            self._step_farore(f, draw_log, msg_log)
            self.assertEqual(f.get(0x0DB0), cursor_before, "Recoil must not consume a trail sample")
            f.put(tap_state, 0x00)
        finally:
            f.close()

    def test_04_talk_facing_range_and_tap_roll_consume(self) -> None:
        f = self._fresh_fx()
        try:
            f.put(0x10, 0x09)
            f.put(0x11, 0x00)
            f.put(0x1B, 0x00)
            f.put(0x8A, 0x87)
            f.put(0x0DD0, 0x09)
            f.put(0x7EF3CC, 0x00)
            draw_log: list[tuple[int, int, int]] = []
            msg_log: list[int] = []

            # Seed 16 northward steps: Link ends at (3824, 240), Farore at (3824, 255) (south of Link)
            for i in range(16):
                f.word(0x22, 3824)
                f.word(0x20, 255 - i)
                f.put(0x2F, 0x00)  # facing up (away from Farore)
                self._step_farore(f, draw_log, msg_log)

            tap_state = self._sym("TapRoll_State")
            tap_timer = self._sym("TapRoll_Timer")
            sky_flags = self._sym("SkyQuestFlags")

            # Facing away (up=$00) + fresh A -> NO talk, TapRoll arm untouched
            f.put(0xF6, 0x80)
            f.put(0x2F, 0x00)
            f.put(tap_state, 0x01)
            f.put(tap_timer, 0x05)
            f.put(sky_flags, 0x00)
            self._step_farore(f, draw_log, msg_log)
            self.assertEqual(msg_log, [])
            self.assertEqual(f.get(tap_state), 0x01)

            # Facing down ($02) toward Farore (15px south) + fresh A -> sealed $0284 AND consumes TapRoll arm
            f.put(0x2F, 0x02)
            self._step_farore(f, draw_log, msg_log)
            self.assertEqual(msg_log, [0x0284])
            self.assertEqual(f.get(tap_state), 0x00)
            self.assertEqual(f.get(tap_timer), 0x00)

            # Gate open + active roll (TapRoll_State == 2) -> open $0285, active roll NOT cleared
            f.put(sky_flags, 0x04)  # !SkyQuest_D8GateOpen
            f.put(tap_state, 0x02)
            f.put(tap_timer, 0x09)
            self._step_farore(f, draw_log, msg_log)
            self.assertEqual(msg_log, [0x0284, 0x0285])
            self.assertEqual(f.get(tap_state), 0x02)
            self.assertEqual(f.get(tap_timer), 0x09)

            # Too far (>26px) -> NO talk
            f.word(0x20, 220)  # 35px north of Farore
            self._step_farore(f, draw_log, msg_log)
            self.assertEqual(len(msg_log), 2)
        finally:
            f.close()

    def test_05_occupied_follower_suppresses_trail_and_tempest_reaction(self) -> None:
        f = self._fresh_fx()
        try:
            f.put(0x10, 0x09)
            f.put(0x1B, 0x00)
            f.put(0x8A, 0x87)
            f.put(0x0DD0, 0x09)
            f.put(0x0DA0, 0x10)  # pre-seeded count
            f.put(0x7EF3CC, 0x04)  # another follower active
            for i in range(0x78):
                f.put(0x7E1A00 + i, (i * 3 + 7) & 0xFF)
            before = bytes(f.get(0x7E1A00 + i) for i in range(0x78))
            draw_log: list[tuple[int, int, int]] = []
            msg_log: list[int] = []
            for dx in range(18):
                f.word(0x22, 3824 + dx)
                f.word(0x20, 250)
                self._step_farore(f, draw_log, msg_log)
            self.assertEqual(draw_log, [])
            self.assertEqual(f.get(0x0DA0), 0x00)
            self.assertEqual(bytes(f.get(0x7E1A00 + i) for i in range(0x78)), before)

            # Tempest strike near Ent 0x29 ($0EF8, $00A0) with occupied follower must NOT set BeatPending
            strike = self._sym("SkyD8Gate_OnTempestStrike")
            sky_flags = self._sym("SkyQuestFlags")
            beat_pending = self._sym("SkyD8Gate_BeatPending")
            shatter_tmr = self._sym("SkyD8Gate_ShatterTmr")

            f.put(sky_flags, 0x00)
            f.put(beat_pending, 0x00)
            f.put(shatter_tmr, 0x00)
            f.word(0x22, 0x0EF8)
            f.word(0x20, 0x00A0)
            res = _run_until(f, strike, db=0x00)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.get(sky_flags) & 0x04, 0x04)
            self.assertGreater(f.get(shatter_tmr), 0)
            self.assertEqual(f.get(beat_pending), 0x00, "Occupied $7EF3CC must suppress BeatPending")

            # Control: with $7EF3CC == 0, BeatPending IS set
            f.put(sky_flags, 0x00)
            f.put(beat_pending, 0x00)
            f.put(0x7EF3CC, 0x00)
            res = _run_until(f, strike, db=0x00)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.get(beat_pending), 0x01)
        finally:
            f.close()


if __name__ == "__main__":
    unittest.main()
