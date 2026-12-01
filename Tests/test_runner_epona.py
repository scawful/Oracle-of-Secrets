#!/usr/bin/env python3
"""Compiled 65816 CPU tests for Running Man ($74) Epona anti-loop & anti-cheese hooks.

Verifies Sprites/NPCs/running_man_epona.asm against exact vanilla Bank $05
preimage bytes:
1. RunningBoy_CheckCaught ($05:E8D1): suppresses contact while SprTimerB > 0
   and delegates to vanilla $06:F129 once cooldown expires.
2. RunningBoy_AfterCaught ($05:E9A5): arms SprTimerB = #$3C (60 active frames),
   restores SprAction from $0DB0, and when Epona is mounted (!CurrentMask == #$09)
   clears Horse_SpurTimer/Horse_Momentum, zeroes SprTimerA, and kicks an idle
   Runner immediately into RunLeft (1) or RunRight (2) away from Epona.
3. RunningBoy_CheckScare ($05:E904): widens scare check to same-layer
   |dx| < 88 px & |dy| < 72 px (16-bit signed across page boundaries) when
   Epona is mounted, while delegating 100% to vanilla $06:F129 on foot.
4. RunningBoy_SetStartTimer ($05:E92B): skips the 32-frame slow-jog warmup
   (SprTimerA = 0) on Epona while keeping vanilla #$20 on foot.
"""
from __future__ import annotations

import ctypes as C
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))

from _lakesnes_cache import find_lakesnes as _cache_find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402


def _find_lakesnes() -> Path:
    path = _cache_find_lakesnes(root=ROOT, required=True)
    assert path is not None
    return path


def _build_cpu_lib(temp_dir: Path) -> C.CDLL:
    del temp_dir
    lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu)
    assert lib is not None
    return lib


def _snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def _assemble_fixture(folder: Path) -> tuple[bytes, dict[str, int]]:
    folder.mkdir(parents=True, exist_ok=True)
    image = bytearray(b"\x00" * 0x200000)

    # Seed exact vanilla Bank $05 bytes checked by running_man_epona.asm asserts
    # $05E8BC: 22 F3 F4 1E (JSL Sprite_BehaveAsBarrier)
    image[_snes_to_pc(0x05E8BC):_snes_to_pc(0x05E8C0)] = bytes([0x22, 0xF3, 0xF4, 0x1E])
    # $05E8D1: 22 29 F1 06 (JSL Sprite_CheckDamageToLink_same_layer_long)
    image[_snes_to_pc(0x05E8D1):_snes_to_pc(0x05E8D5)] = bytes([0x22, 0x29, 0xF1, 0x06])
    # $05E904: 22 29 F1 06 (JSL Sprite_CheckDamageToLink_same_layer_long)
    image[_snes_to_pc(0x05E904):_snes_to_pc(0x05E908)] = bytes([0x22, 0x29, 0xF1, 0x06])
    # $05E92B: A9 20 9D F0 0D (LDA.b #$20 : STA.w SprTimerA, X)
    image[_snes_to_pc(0x05E92B):_snes_to_pc(0x05E930)] = bytes([0xA9, 0x20, 0x9D, 0xF0, 0x0D])
    # $05E9A5: BD B0 0D 9D 80 0D 60 (LDA.w $0DB0, X : STA.w SprAction, X : RTS)
    image[_snes_to_pc(0x05E9A5):_snes_to_pc(0x05E9AC)] = bytes([0xBD, 0xB0, 0x0D, 0x9D, 0x80, 0x0D, 0x60])
    # $05E998: A9 A6 A0 00 22 19 E2 05 (LDA #$A6 : LDY #$00 : JSL $05E219)
    image[_snes_to_pc(0x05E998):_snes_to_pc(0x05E9A0)] = bytes([0xA9, 0xA6, 0xA0, 0x00, 0x22, 0x19, 0xE2, 0x05])
    # $05E9BD: B9 AA E8 9D 50 0D B9 AE E8 9D 40 0D (RunningBoySpeedX/Y loads)
    image[_snes_to_pc(0x05E9BD):_snes_to_pc(0x05E9C9)] = bytes(
        [0xB9, 0xAA, 0xE8, 0x9D, 0x50, 0x0D, 0xB9, 0xAE, 0xE8, 0x9D, 0x40, 0x0D]
    )
    # Vanilla RunningBoySpeedX/Y tables at $05:E8AA/$05:E8AE (54 / -54 = $36 / $CA)
    image[_snes_to_pc(0x05E8AA):_snes_to_pc(0x05E8AE)] = bytes([0x36, 0xCA, 0x00, 0x00])
    image[_snes_to_pc(0x05E8AE):_snes_to_pc(0x05E8B2)] = bytes([0x00, 0x00, 0x36, 0xCA])

    rom_path = folder / "fixture.sfc"
    rom_path.write_bytes(image)

    asm_path = folder / "harness.asm"
    asm_path.write_text(
        "lorom\n"
        "!CurrentMask    = $02B2\n"
        "Horse_SpurTimer = $7F5672\n"
        "Horse_Momentum  = $7F57A8\n"
        "SideQuestProg2        = $7EF42D\n"
        "!SideQuest2_RanchGirl = $01\n"
        "BunnyHood             = $7EF348\n"
        "TotoCuccoRoundupFlags = $7EF485\n"
        "!CuccoRoundup_All           = $07\n"
        "!CuccoRoundup_RunnerRematch = $08\n"
        "SprY            = $0D00\n"
        "SprX            = $0D10\n"
        "SprYH           = $0D20\n"
        "SprXH           = $0D30\n"
        "SprYSpeed       = $0D40\n"
        "SprXSpeed       = $0D50\n"
        "SprAction       = $0D80\n"
        "SprFrame        = $0D90\n"
        "SprMiscA        = $0DA0\n"
        "SprMiscB        = $0DB0\n"
        "SprState        = $0DD0\n"
        "SprMiscC        = $0DE0\n"
        "SprTimerA       = $0DF0\n"
        "SprTimerB       = $0E00\n"
        "SprType         = $0E20\n"
        "SprMiscD        = $0E90\n"
        "SprMiscE        = $0EB0\n"
        "SprFloor        = $0F20\n"
        "SprHeight       = $0F70\n"
        "Sprite_ApplySpeedTowardsPlayer = $05FE00\n"
        "Sprite_InvertSpeed_XY          = $05FE04\n"
        "Sprite_Move                    = $05FE08\n"
        "Sprite_BounceFromTileCollision = $05FE0C\n"
        "Sound_SetSfx2PanLong           = $05FE10\n"
        "Sprite_SpawnDynamically        = $05FE14\n"
        "Link_ReceiveItem               = $05FE18\n"
        "Sprite_ShowSolicitedMessageIfPlayerFacing = $05FE1C\n"
        "\n"
        "; Vanilla $05E219 Sprite_ShowMessageUnconditional stub: captures A (lo), Y (hi) and increments $7E0412\n"
        "org $05E219\n"
        "Stub_ShowMessageUnconditional:\n"
        "  STA.l $7E0410\n"
        "  TYA : STA.l $7E0411\n"
        "  LDA.l $7E0412 : INC A : STA.l $7E0412\n"
        "  RTL\n"
        "\n"
        "; Vanilla $06F129 stub: increments $7E0400 and returns Carry = ($7E0401 != 0)\n"
        "org $06F129\n"
        "Stub_VanillaCheckDamage:\n"
        "  LDA.l $7E0400 : INC A : STA.l $7E0400\n"
        "  LDA.l $7E0401 : BEQ .clr\n"
        "  SEC : RTL\n"
        ".clr\n"
        "  CLC : RTL\n"
        "\n"
        "; Exact vanilla $06EACD Sprite_IsRightOfLink_long\n"
        "org $06EACD\n"
        "Sprite_IsRightOfLink_long:\n"
        "  LDY.b #$00\n"
        "  LDA.b $22 : SEC : SBC.w $0D10, X : STA.b $0F\n"
        "  LDA.b $23 : SBC.w $0D30, X : BPL .exit\n"
        "  INY\n"
        ".exit\n"
        "  RTL\n"
        "\n"
        "; Vanilla $1EF4F3 Sprite_BehaveAsBarrier stub: increments $7E0402\n"
        "org $1EF4F3\n"
        "Stub_SpriteBehaveAsBarrier:\n"
        "  LDA.l $7E0402 : INC A : STA.l $7E0402\n"
        "  RTL\n"
        "\n"
        "; Wrapper RTS after each JSL hook site so _run_at can invoke the exact ROM site\n"
        "org $05E8C0\n"
        "  RTS\n"
        "org $05E8D5\n"
        "  RTS\n"
        "org $05E908\n"
        "  RTS\n"
        "org $05E930\n"
        "  RTS\n"
        "org $05E9A0\n"
        "  RTS\n"
        "org $05E9C9\n"
        "  RTS\n"
        "\n"
        "org $328000\n"
        f'incsrc "{(ROOT / "Sprites" / "NPCs" / "running_man_epona.asm").as_posix()}"\n'
        f'incsrc "{(ROOT / "Sprites" / "NPCs" / "ranch_cucco_roundup.asm").as_posix()}"\n',
        encoding="utf-8",
    )

    proc = subprocess.run(
        [
            "asar", "--no-title-check", "--fix-checksum=off", "--symbols=wla",
            f"-I{ROOT.as_posix()}", str(asm_path), str(rom_path),
        ],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    labels = {
        m[3]: int(m[1] + m[2], 16)
        for m in re.finditer(
            r"(?m)^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$",
            rom_path.with_suffix(".sym").read_text(encoding="utf-8"),
        )
    }
    return rom_path.read_bytes(), labels


def _run_at(f: Fixture, addr: int, *, db: int = 0x05, x: int = 3) -> bool:
    c = f.cpu
    sp = c.sp
    c.k = addr >> 16
    c.pc = addr & 0xFFFF
    c.db = db
    c.mf = True
    c.xf = True
    c.a = 0
    c.x = x & 0xFF
    c.y = 0
    c.c = False
    ret_addr = (addr & 0xFF0000) | 0x7000
    f.put(sp, 0x6F)
    f.put(sp - 1, 0xFF)
    c.sp -= 2
    for _ in range(5000):
        pc = (c.k << 16) | c.pc
        if pc == ret_addr:
            assert c.sp == sp, f"Unbalanced stack at {addr:#x}: {c.sp:#x} != {sp:#x}"
            assert c.x == (x & 0xFF), f"X clobbered at {addr:#x}: {c.x:#x} != {x:#x}"
            assert c.db == db, f"DBR clobbered at {addr:#x}: {c.db:#x} != {db:#x}"
            assert c.mf and c.xf, f"M/X flags not 8-bit on return at {addr:#x}"
            return bool(c.c)
        f.lib.cpu_runOpcode(f.p)
    raise AssertionError(f"Step ceiling reached at {addr:#x}")


def _set_pos(f: Fixture, slot: int, spr_x: int, spr_y: int, link_x: int, link_y: int) -> None:
    f.put(0x0D10 + slot, spr_x & 0xFF)
    f.put(0x0D30 + slot, (spr_x >> 8) & 0xFF)
    f.put(0x0D00 + slot, spr_y & 0xFF)
    f.put(0x0D20 + slot, (spr_y >> 8) & 0xFF)
    f.put(0x0022, link_x & 0xFF)
    f.put(0x0023, (link_x >> 8) & 0xFF)
    f.put(0x0020, link_y & 0xFF)
    f.put(0x0021, (link_y >> 8) & 0xFF)


class RunningManEponaCompiledTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._td = tempfile.TemporaryDirectory(prefix="oos-runner-epona-")
        td = Path(cls._td.name)
        cls.lib = _build_cpu_lib(td)
        cls.rom, cls.labels = _assemble_fixture(td / "asm")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._td.cleanup()

    def _fixture(self) -> Fixture:
        return Fixture(self.lib, self.rom, self.labels)

    def test_caught_on_epona_from_right_arms_cooldown_and_flees_left(self) -> None:
        f = self._fixture()
        try:
            slot = 4
            f.put(0x02B2, 0x09)  # Epona mounted
            f.put(0x0DB0 + slot, 0x00)  # Was Idle
            f.put(0x0D80 + slot, 0x03)  # Currently Caught
            f.put(0x0DF0 + slot, 0x1A)  # Residual slow-jog timer
            f.put(0x0DA0 + slot, 0x02)  # Residual waypoint
            f.put(0x0D90 + slot, 0x44)  # Residual duration
            f.put(0x0D40 + slot, 0x10)  # Residual Y speed
            f.put(0x7F5672, 0x1E)  # Active Horse_SpurTimer
            f.put(0x7F57A8, 0x18)  # Full Horse_Momentum
            # Runner at (0x0180, 0x0240), Epona to his RIGHT at (0x0190, 0x0240)
            _set_pos(f, slot, 0x0180, 0x0240, 0x0190, 0x0240)

            _run_at(f, 0x05E9A5, x=slot)

            self.assertEqual(f.get(0x0E00 + slot), 0x3C, "Expected 60-frame SprTimerB cooldown")
            self.assertEqual(f.get(0x0D80 + slot), 0x01, "Expected RunLeft (Action 1) away from right Epona")
            self.assertEqual(f.get(0x0EB0 + slot), 0x02, "Expected SprMiscE = 2 (Left)")
            self.assertEqual(f.get(0x0DE0 + slot), 0x02, "Expected SprMiscC = 2 (Left)")
            self.assertEqual(f.get(0x0DF0 + slot), 0x00, "Expected immediate sprint (SprTimerA = 0)")
            self.assertEqual(f.get(0x0DA0 + slot), 0x00, "Expected SprMiscA reset")
            self.assertEqual(f.get(0x0D90 + slot), 0x00, "Expected $0D90 reset")
            self.assertEqual(f.get(0x0D40 + slot), 0x00, "Expected SprYSpeed cleared")
            self.assertEqual(f.get(0x7F5672), 0x00, "Expected Horse_SpurTimer cleared")
            self.assertEqual(f.get(0x7F57A8), 0x00, "Expected Horse_Momentum cleared")

            # On next frame while overlapping ($7E0401 = 1), RunningBoy_CheckCaught MUST return Carry clear
            f.put(0x0401, 0x01)
            f.put(0x0400, 0x00)
            caught = _run_at(f, 0x05E8D1, x=slot)
            self.assertFalse(caught, "Contact must stay suppressed while SprTimerB > 0")
            self.assertEqual(f.get(0x0400), 0x00, "Must not even invoke vanilla collision during cooldown")

            # Once cooldown expires (SprTimerB == 0), contact check delegates normally
            f.put(0x0E00 + slot, 0x00)
            caught_after = _run_at(f, 0x05E8D1, x=slot)
            self.assertTrue(caught_after, "Contact must resume once SprTimerB reaches 0")
            self.assertEqual(f.get(0x0400), 0x01)
        finally:
            f.close()

    def test_caught_on_epona_from_left_flees_right(self) -> None:
        f = self._fixture()
        try:
            slot = 2
            f.put(0x02B2, 0x09)  # Epona mounted
            f.put(0x0DB0 + slot, 0x00)  # Was Idle
            f.put(0x0D80 + slot, 0x03)
            # Runner at (0x0180, 0x0240), Epona to his LEFT at (0x0170, 0x0240)
            _set_pos(f, slot, 0x0180, 0x0240, 0x0170, 0x0240)

            _run_at(f, 0x05E9A5, x=slot)

            self.assertEqual(f.get(0x0D80 + slot), 0x02, "Expected RunRight (Action 2) away from left Epona")
            self.assertEqual(f.get(0x0EB0 + slot), 0x03, "Expected SprMiscE = 3 (Right)")
            self.assertEqual(f.get(0x0DE0 + slot), 0x03, "Expected SprMiscC = 3 (Right)")
            self.assertEqual(f.get(0x0E00 + slot), 0x3C)
        finally:
            f.close()

    def test_caught_mid_run_on_epona_preserves_run_and_clears_slow_jog(self) -> None:
        f = self._fixture()
        try:
            slot = 5
            f.put(0x02B2, 0x09)
            f.put(0x0DB0 + slot, 0x02)  # Already in RunRight
            f.put(0x0D80 + slot, 0x03)
            f.put(0x0DF0 + slot, 0x1F)  # Still in slow jog
            f.put(0x0EB0 + slot, 0x03)
            f.put(0x7F5672, 0x10)
            f.put(0x7F57A8, 0x12)

            _run_at(f, 0x05E9A5, x=slot)

            self.assertEqual(f.get(0x0D80 + slot), 0x02, "Must keep active RunRight action")
            self.assertEqual(f.get(0x0DF0 + slot), 0x00, "Must clear slow jog so sprint begins immediately")
            self.assertEqual(f.get(0x0E00 + slot), 0x3C)
            self.assertEqual(f.get(0x7F5672), 0x00)
            self.assertEqual(f.get(0x7F57A8), 0x00)
        finally:
            f.close()

    def test_epona_wide_scare_box_and_immediate_sprint(self) -> None:
        f = self._fixture()
        try:
            slot = 1
            f.put(0x02B2, 0x09)  # Epona mounted
            f.put(0x00EE, 0x00)  # Link layer 0
            f.put(0x0F20 + slot, 0x00)  # Sprite layer 0
            f.put(0x0401, 0x00)  # Vanilla hitbox would say NOT overlapping

            # Inside 88x72 across page boundary: Spr=(0x0110, 0x0208), Link=(0x00D0, 0x01D0) -> dx=+64, dy=+56
            _set_pos(f, slot, 0x0110, 0x0208, 0x00D0, 0x01D0)
            self.assertTrue(_run_at(f, 0x05E904, x=slot), "Epona at (64,56) px must scare Runner")

            # Inside 88x72 negative side: Spr=(0x0100, 0x0200), Link=(0x0157, 0x0247) -> |dx|=87, |dy|=71
            _set_pos(f, slot, 0x0100, 0x0200, 0x0157, 0x0247)
            self.assertTrue(_run_at(f, 0x05E904, x=slot), "Epona at (87,71) px must scare Runner")

            # Outside X threshold: |dx| = 88 -> NOT scared
            _set_pos(f, slot, 0x0100, 0x0200, 0x0158, 0x0200)
            self.assertFalse(_run_at(f, 0x05E904, x=slot), "Epona at dx=88 must not scare yet")

            # Outside Y threshold: |dy| = 72 -> NOT scared
            _set_pos(f, slot, 0x0100, 0x0200, 0x0100, 0x0248)
            self.assertFalse(_run_at(f, 0x05E904, x=slot), "Epona at dy=72 must not scare yet")

            # Different layer inside box -> NOT scared
            f.put(0x00EE, 0x01)
            _set_pos(f, slot, 0x0100, 0x0200, 0x0108, 0x0208)
            self.assertFalse(_run_at(f, 0x05E904, x=slot), "Different layer must not scare")

            # Start timer skips 32-frame jog on Epona
            f.put(0x0DF0 + slot, 0x20)
            f.put(0x0DA0 + slot, 0x03)
            f.put(0x0D90 + slot, 0x77)
            _run_at(f, 0x05E92B, x=slot)
            self.assertEqual(f.get(0x0DF0 + slot), 0x00, "SprTimerA must be 0 on Epona")
            self.assertEqual(f.get(0x0DA0 + slot), 0x00, "SprMiscA must be 0 on Epona")
            self.assertEqual(f.get(0x0D90 + slot), 0x00, "$0D90 must be 0 on Epona")
        finally:
            f.close()

    def test_on_foot_preserves_vanilla_behavior_with_cooldown(self) -> None:
        f = self._fixture()
        try:
            slot = 6
            f.put(0x02B2, 0x00)  # Normal on-foot Link
            f.put(0x0400, 0x00)
            f.put(0x0401, 0x00)
            _set_pos(f, slot, 0x0100, 0x0200, 0x0120, 0x0200)  # 32px away, inside Epona box

            scared = _run_at(f, 0x05E904, x=slot)
            self.assertFalse(scared, "On-foot must delegate to vanilla $06F129")
            self.assertEqual(f.get(0x0400), 0x01, "Expected 1 call to vanilla $06F129")

            f.put(0x0401, 0x01)
            scared_hit = _run_at(f, 0x05E904, x=slot)
            self.assertTrue(scared_hit)
            self.assertEqual(f.get(0x0400), 0x02)

            # Start timer retains vanilla #$20 slow-jog warmup on foot
            f.put(0x0DF0 + slot, 0x00)
            _run_at(f, 0x05E92B, x=slot)
            self.assertEqual(f.get(0x0DF0 + slot), 0x20, "On-foot must keep vanilla SprTimerA=#$20")

            # AfterCaught on foot arms cooldown and restores $0DB0 without touching horse state
            f.put(0x0DB0 + slot, 0x00)
            f.put(0x0D80 + slot, 0x03)
            f.put(0x7F5672, 0x07)
            _run_at(f, 0x05E9A5, x=slot)
            self.assertEqual(f.get(0x0E00 + slot), 0x3C)
            self.assertEqual(f.get(0x0D80 + slot), 0x00, "On-foot restores Idle ($0DB0=0)")
            self.assertEqual(f.get(0x7F5672), 0x07, "On-foot must not touch Horse_SpurTimer")
        finally:
            f.close()

    def test_barrier_guard_allows_epona_pass_and_keeps_on_foot_barrier(self) -> None:
        f = self._fixture()
        try:
            slot = 2
            f.put(0x7E0402, 0x00)
            f.put(0x02B2, 0x09)  # Epona mounted
            _run_at(f, 0x05E8BC, x=slot)
            self.assertEqual(f.get(0x7E0402), 0x00, "Epona mount must bypass Sprite_BehaveAsBarrier")

            f.put(0x02B2, 0x00)  # On foot
            _run_at(f, 0x05E8BC, x=slot)
            self.assertEqual(f.get(0x7E0402), 0x01, "On-foot must still call Sprite_BehaveAsBarrier")
        finally:
            f.close()

    def test_bunny_hood_rematch_speed_message_and_one_time_prize(self) -> None:
        f = self._fixture()
        try:
            slot = 3
            # Pre-roundup with Bunny Hood: full speed and vanilla $00A6 message
            f.put(0x02B2, 0x04)  # Bunny Hood
            f.put(0x7EF485, 0x03)  # Only 2 of 3 Cuccos home
            f.cpu.y = 0
            f.put(0x0D50 + slot, 0x00)
            f.put(0x0D40 + slot, 0x00)
            _run_at(f, 0x05E9BD, x=slot)
            self.assertEqual(f.get(0x0D50 + slot), 0x36, "Full speed before all 3 Cuccos home")

            _run_at(f, 0x05E998, x=slot)
            msg_pre = f.get(0x7E0410) | (f.get(0x7E0411) << 8)
            self.assertEqual(msg_pre, 0x00A6, "Vanilla caught line before rematch unlocked")

            # All 3 Cuccos home + Bunny Hood worn: half speed ($36 -> $1B, $CA -> $E5)
            f.put(0x7EF485, 0x07)
            _run_at(f, 0x05E9BD, x=slot)
            self.assertEqual(f.get(0x0D50 + slot), 0x1B, "Positive run speed halved during rematch")

            # First rematch tag: shows $0261, pays +50 rupees, sets bit 3 ($08)
            f.put(0x7EF360, 100)
            f.put(0x7EF361, 0)
            _run_at(f, 0x05E998, x=slot)
            msg_rematch = f.get(0x7E0410) | (f.get(0x7E0411) << 8)
            self.assertEqual(msg_rematch, 0x0261, "First Bunny Hood rematch must show provisional $0261")
            rupees = f.get(0x7EF360) | (f.get(0x7EF361) << 8)
            self.assertEqual(rupees, 150, "First rematch must award 50 rupees")
            self.assertEqual(f.get(0x7EF485), 0x0F, "First rematch must latch RunnerRematch bit 3")

            # Second tag after prize claimed: falls back to vanilla $00A6 without extra rupees
            _run_at(f, 0x05E998, x=slot)
            msg_repeat = f.get(0x7E0410) | (f.get(0x7E0411) << 8)
            self.assertEqual(msg_repeat, 0x00A6, "Repeat tag after prize must fall back to vanilla $00A6")
            rupees2 = f.get(0x7EF360) | (f.get(0x7EF361) << 8)
            self.assertEqual(rupees2, 150, "Repeat tag must not double-pay")
        finally:
            f.close()


if __name__ == "__main__":
    unittest.main()
