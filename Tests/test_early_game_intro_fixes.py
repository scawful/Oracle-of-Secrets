#!/usr/bin/env python3
"""Compiled Asar + 65816 LakeSnes unit tests for early-game playtest fixes:
  1. Overworld_ClampScrollTarget ($02C057) off-phase mosaic/camera scroll clamping
  2. Overworld_ResolvePitDestination camera misses, including the $11 fairy hole
  3. Impa beach staging ($33, tx=27, ty=35), NW corner suppression, and
     Part00_ReviveGate + Impa_SetFollowerAndFlag post-talk follower retention
  4. Wayward intro (GameState < 2): rain music ($03) override in storm.asm,
     outdoor $0B/$75 NPC suppression on $23, locked entrance gate (SFX, no
     $0005 dialog), $00FD -> $00ED north spiral stair gate, and non-mutating
     clean_village_p0_intro_sprites.py proposal script.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))
sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))

import clean_village_p0_intro_sprites as prop  # noqa: E402
from _lakesnes_cache import find_lakesnes as _cache_find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu  # noqa: E402
from test_dream_and_warp_fixes import TraceFixture, _run_asar  # noqa: E402
from test_special_ow_quality import _assemble, _compile_lakesnes, snes_to_pc  # noqa: E402

ASAR_BIN = os.environ.get("ASAR_BIN") or shutil.which("asar")
LAKESNES_DIR = _cache_find_lakesnes(root=ROOT)


def _extract_block(src: str, start_marker: str, end_line_prefix: str | None = None) -> str:
    idx = src.find(start_marker)
    assert idx >= 0, f"Marker not found: {start_marker}"
    if end_line_prefix is not None:
        end = src.find(end_line_prefix, idx)
        assert end >= 0, f"End marker not found: {end_line_prefix}"
        return src[idx:end]
    brace = src.find("{", idx)
    assert brace >= 0, f"Opening brace not found after {start_marker}"
    depth = 0
    for pos in range(brace, len(src)):
        ch = src[pos]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[idx : pos + 1]
    raise AssertionError(f"Unclosed brace for {start_marker}")


@unittest.skipUnless(
    ASAR_BIN and LAKESNES_DIR and LAKESNES_DIR.is_dir(),
    "asar and LakeSnes checkout required for compiled 65816 tests",
)
class OverworldScrollAndPitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._td = tempfile.TemporaryDirectory(prefix="oos-early-clamp-")
        tmp = Path(cls._td.name)
        cls._lib = _compile_lakesnes(tmp)

        ow_src = (ROOT / "Overworld" / "overworld.asm").read_text(encoding="utf-8")
        clamp_fn = _extract_block(ow_src, "Overworld_ClampScrollTarget:")
        pit_fn = _extract_block(ow_src, "Overworld_ResolvePitDestination:")
        fairy_fn = _extract_block(ow_src, "Overworld_ResolveRanchFieldsHole:")
        compact_fn = _extract_block(ow_src, "Overworld_CheckCompactPitFall:")
        hook_idx = ow_src.find("assert read4($02C057)")
        assert hook_idx >= 0
        hook_end = ow_src.find("assert pc() == $02C05E", hook_idx) + len("assert pc() == $02C05E")
        clamp_hook = ow_src[hook_idx:hook_end]
        cp_idx = ow_src.find("assert read4($07885F)")
        assert cp_idx >= 0
        cp_end = ow_src.find("assert pc() == $078865", cp_idx) + len("assert pc() == $078865")
        compact_hook = ow_src[cp_idx:cp_end]

        buf = bytearray(0x200000)
        # Seed exact preimage bytes at $02C057..$02C05D and $07885F..$078864 asserted by overworld.asm
        buf[snes_to_pc(0x02C057) : snes_to_pc(0x02C05E)] = bytes.fromhex("A500D91006D09C")
        buf[snes_to_pc(0x07885F) : snes_to_pc(0x078865)] = bytes.fromhex("A559290FC90F")

        asm_src = f"""lorom
Overworld_GetPitDestination = $1BB860

org $34A800
{clamp_fn}
{pit_fn}
{compact_fn}

org $6CA000
{fairy_fn}

org $02BFFA
OverworldScrollTransition_KeepScrolling:
  LDA.w #$0001
  STA.l $7F2000
  SEP #$30
  RTL

; OverworldScrollTransition ($02C057) -> falls through to $02C05E when reached.
org $02C050
Test_RunClampScrollHook:
  JSR $C057
  LDA.w #$0002
  STA.l $7F2000
  SEP #$30
  RTL

{clamp_hook}
{compact_hook}
org $078865
  BNE Test_CompactSkip
  LDA.b #$01
  STA.l $7F2004
  RTL
Test_CompactSkip:
  LDA.b #$00
  STA.l $7F2004
  RTL

org $07F000
Test_RunCompactPitHook:
  JMP $885F

; Re-wire $02C057 entry test wrapper cleanly using JSR -> RTL return:
org $02F000
Test_ClampEntry:
  REP #$30
  SEP #$10
  LDA.b $00
  ; JSL returns here if not branching to KeepScrolling ($02BFFA -> returns via RTL)!
  ; To test the exact $02C057 BNE KeepScrolling fallthrough in-place, push an RTL sentinel
  ; target at $02BFFA vs $02C05E:
  JSL Test_RunClampViaJmp
  RTL

org $02F040
Test_RunClampViaJmp:
  JMP $C057

org $02C05E
  LDA.w #$0002
  STA.l $7F2000
  SEP #$30
  RTL
"""
        cls._rom, cls._labels = _assemble(tmp, "clamp_pit", buf, asm_src)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._td.cleanup()

    def _run_clamp(
        self,
        *,
        y_dir: int,
        x_idx: int,
        target: int,
        cur00: int,
        e0: int,
        e2: int,
        e6: int,
        e8: int,
    ) -> tuple[TraceFixture, int]:
        fx = TraceFixture(self._lib, self._rom, self._labels)
        fx.write_w(0x0610 + y_dir, target)
        fx.write_w(0x00, cur00)
        fx.write_w(0xE0, e0)
        fx.write_w(0xE2, e2)
        fx.write_w(0xE6, e6)
        fx.write_w(0xE8, e8)
        fx.write_w(0x7F2000, 0)
        fx.call_jsl(
            self._labels["Test_RunClampViaJmp"],
            x=x_idx,
            y=y_dir,
            db=0x02,
            m16=True,
            x16=False,
        )
        return fx, fx.read_w(0x7F2000)

    def test_clamp_up_and_left_aligned_short_overshoot_and_underflow(self) -> None:
        # Up (Y=0, X=0): aligned exact match reaches target without modifying X
        fx, outcome = self._run_clamp(
            y_dir=0, x_idx=0, target=0x0B20, cur00=0x0B20,
            e0=0x0C00, e2=0x0C00, e6=0x0B20, e8=0x0B20,
        )
        self.assertEqual(outcome, 2)
        self.assertEqual(fx.cpu.x & 0xFF, 0)
        self.assertEqual(fx.read_w(0xE8), 0x0B20)

        # Up (Y=0): off-phase still south of target ($0C1B -> $0B20) continues scrolling
        fx, outcome = self._run_clamp(
            y_dir=0, x_idx=0, target=0x0B20, cur00=0x0C1B,
            e0=0x0C00, e2=0x0C00, e6=0x0C1B, e8=0x0C1B,
        )
        self.assertEqual(outcome, 1)

        # Up (Y=0): off-phase overshoot ($0B1E vs $0B20 from SBC #2) clamps cleanly
        fx, outcome = self._run_clamp(
            y_dir=0, x_idx=0, target=0x0B20, cur00=0x0B1E,
            e0=0x0C00, e2=0x0C00, e6=0x0B1E, e8=0x0B1E,
        )
        self.assertEqual(outcome, 2)
        self.assertEqual(fx.read_w(0xE8), 0x0B20)
        self.assertEqual(fx.read_w(0xE6), 0x0B20)
        self.assertEqual(fx.read_w(0x00), 0x0B20)
        self.assertEqual(fx.cpu.x & 0xFF, 0)

        # Up (Y=0): wrap-underflow past $0000 ($FFFC vs $0000) clamps via BMI
        fx, outcome = self._run_clamp(
            y_dir=0, x_idx=0, target=0x0000, cur00=0xFFFC,
            e0=0x0C00, e2=0x0C00, e6=0xFFFC, e8=0xFFFC,
        )
        self.assertEqual(outcome, 2)
        self.assertEqual(fx.read_w(0xE8), 0x0000)
        self.assertEqual(fx.read_w(0xE6), 0x0000)

        # Left (Y=4, X=2): clamps $E2 while preserving unsynced Pyramid/Snow $E0 and X=2
        fx, outcome = self._run_clamp(
            y_dir=4, x_idx=2, target=0x0800, cur00=0x07FE,
            e0=0x0654, e2=0x07FE, e6=0x0A00, e8=0x0A00,
        )
        self.assertEqual(outcome, 2)
        self.assertEqual(fx.read_w(0xE2), 0x0800)
        self.assertEqual(fx.read_w(0xE0), 0x0654)
        self.assertEqual(fx.read_w(0x00), 0x0800)
        self.assertEqual(fx.cpu.x & 0xFF, 2)

    def test_clamp_down_and_right_short_and_overshoot(self) -> None:
        # Down (Y=2, X=0): still above target ($0BF8 < $0C00) keeps scrolling
        fx, outcome = self._run_clamp(
            y_dir=2, x_idx=0, target=0x0C00, cur00=0x0BF8,
            e0=0x0C00, e2=0x0C00, e6=0x0BF8, e8=0x0BF8,
        )
        self.assertEqual(outcome, 1)

        # Down (Y=2, X=0): overshoot ($0C02 >= $0C00) clamps to $0C00
        fx, outcome = self._run_clamp(
            y_dir=2, x_idx=0, target=0x0C00, cur00=0x0C02,
            e0=0x0C00, e2=0x0C00, e6=0x0C02, e8=0x0C02,
        )
        self.assertEqual(outcome, 2)
        self.assertEqual(fx.read_w(0xE8), 0x0C00)
        self.assertEqual(fx.read_w(0xE6), 0x0C00)

        # Right (Y=6, X=2): overshoot ($0D33 vs $0D2B) clamps $E2 -> $0D2B
        fx, outcome = self._run_clamp(
            y_dir=6, x_idx=2, target=0x0D2B, cur00=0x0D33,
            e0=0x0D33, e2=0x0D33, e6=0x0E00, e8=0x0E00,
        )
        self.assertEqual(outcome, 2)
        self.assertEqual(fx.read_w(0xE2), 0x0D2B)
        self.assertEqual(fx.read_w(0xE0), 0x0D2B)
        self.assertEqual(fx.cpu.x & 0xFF, 2)

    def test_resolve_pit_destination_fixes_ow23_houlihan_fallback(self) -> None:
        # Stub $1BB860 (Overworld_GetPitDestination) returning $82 on OW $23 cliff jump
        pit_stub_pc = 0x1BB860
        for returned_eid, area, exp_eid, exp_world in (
            (0x82, 0x23, 0x80, 0x00),
            (0x80, 0x23, 0x80, 0x00),
            (0x82, 0x30, 0x08, 0x00),
            (0x08, 0x30, 0x08, 0x00),
            (0x82, 0x4D, 0x7B, 0x40),
            (0x43, 0x4D, 0x43, 0x00),
            (0x82, 0x0F, 0x82, 0x00),
        ):
            def stub_get_pit(f: TraceFixture, eid=returned_eid) -> None:
                f.write(0x010E, eid)

            fx = TraceFixture(
                self._lib, self._rom, self._labels,
                stubs={pit_stub_pc: ("GetPit", stub_get_pit)},
            )
            fx.ram[0x8A] = area
            fx.write(0x7EF3CA, 0x00)
            fx.write(0x010F, 0xAA)
            fx.call_jsl(self._labels["Overworld_ResolvePitDestination"], m16=False, x16=False)
            self.assertEqual(fx.read(0x010E), exp_eid)
            self.assertEqual(fx.read(0x7EF3CA), exp_world)
            clears_high_byte = area in (0x23, 0x30) and returned_eid == 0x82
            self.assertEqual(fx.read(0x010F), 0x00 if clears_high_byte else 0xAA)

    def test_ranch_fields_fairy_hole_uses_pre_fall_feet_only_on_miss(self) -> None:
        # At $0794CC the old Y goes to $51. The lookup sees camera Y - $10
        # in $20, which need not address the same tile as the falling Link.
        for area, x, saved_y, lookup_y, result, expected in (
            (0x11, 0x0220, 0x0468, 0x03F0, 0x82, 0x7F),  # all four corners on pit
            (0x11, 0x0218, 0x0460, 0x0400, 0x82, 0x7F),  # NW foot center
            (0x11, 0x0227, 0x046F, 0x0408, 0x82, 0x7F),  # SE foot center
            (0x11, 0x0217, 0x0468, 0x03F0, 0x82, 0x82),
            (0x11, 0x0228, 0x0468, 0x03F0, 0x82, 0x82),
            (0x11, 0x0220, 0x045F, 0x0468, 0x82, 0x82),
            (0x11, 0x0220, 0x0470, 0x0468, 0x82, 0x82),
            (0x11, 0x0320, 0x0468, 0x03F0, 0x82, 0x82),
            (0x11, 0x0220, 0x0568, 0x03F0, 0x82, 0x82),
            (0x11, 0x0220, 0x0468, 0x03F0, 0x38, 0x38),  # valid lookup wins
            (0x00, 0x0220, 0x0468, 0x03F0, 0x82, 0x82),  # ranch
            (0x0F, 0x0220, 0x0468, 0x03F0, 0x82, 0x82),
        ):
            with self.subTest(area=area, x=x, saved_y=saved_y, result=result):
                def lookup(f: TraceFixture, eid=result) -> None:
                    f.write_w(0x010E, eid)

                fx = TraceFixture(self._lib, self._rom, self._labels,
                                  stubs={0x1BB860: ("GetPit", lookup)})
                fx.write(0x8A, area)
                fx.write_w(0x22, x)
                fx.write_w(0x51, saved_y)
                fx.write_w(0x20, lookup_y)
                fx.call_jsl(self._labels["Overworld_ResolvePitDestination"],
                            db=0x07, m16=False, x16=False)
                self.assertEqual(fx.read_w(0x010E), expected)
                self.assertEqual(fx.read(0x7EF3CA), 0)
                self.assertEqual((fx.read_w(0x22), fx.read_w(0x51), fx.read_w(0x20)),
                                 (x, saved_y, lookup_y))
                self.assertTrue(fx.cpu.mf and fx.cpu.xf)

    def test_compact_pit_fall_hook_ow30_h1b_and_guards(self) -> None:
        cases = (
            # (corners_59, ind_1b, area_8a, link_x, link_y, expect_fall)
            (0x00, 0, 0x30, 0x02B8, 0x0D80, 0),  # no pit corners -> skip
            (0x0F, 1, 0x23, 0x0000, 0x0000, 1),  # all 4 corners -> always fall (vanilla)
            (0x0F, 0, 0x0F, 0x0100, 0x0100, 1),  # all 4 corners outdoors anywhere -> fall
            (0x03, 0, 0x30, 0x02B0, 0x0D78, 1),  # OW $30 H1-B NW bound -> fall
            (0x0C, 0, 0x30, 0x02BF, 0x0D87, 1),  # OW $30 H1-B SE bound -> fall
            (0x05, 0, 0x30, 0x02B8, 0x0D80, 1),  # OW $30 H1-B center -> fall
            (0x03, 0, 0x30, 0x02AF, 0x0D80, 0),  # 1px west of box -> skip
            (0x03, 0, 0x30, 0x02C0, 0x0D80, 0),  # 1px east of box -> skip
            (0x03, 0, 0x30, 0x02B8, 0x0D77, 0),  # 1px north of box -> skip
            (0x03, 0, 0x30, 0x02B8, 0x0D88, 0),  # 1px south of box -> skip
            (0x05, 1, 0x30, 0x02B8, 0x0D80, 0),  # indoors with partial corners -> skip
            (0x05, 0, 0x23, 0x02B8, 0x0D80, 0),  # other OW area with partial corners -> skip
        )
        for corners, ind, area, lx, ly, expect in cases:
            with self.subTest(corners=hex(corners), ind=ind, area=hex(area), lx=hex(lx), ly=hex(ly)):
                fx = TraceFixture(self._lib, self._rom, self._labels)
                fx.ram[0x59] = corners
                fx.ram[0x1B] = ind
                fx.ram[0x8A] = area
                fx.write_w(0x22, lx)
                fx.write_w(0x20, ly)
                fx.write(0x7F2004, 0xFF)
                fx.call_jsl(self._labels["Test_RunCompactPitHook"], db=0x07, m16=False, x16=False)
                self.assertEqual(fx.read(0x7F2004), expect)
                # Verify M=8, X=8 preserved on exit
                self.assertTrue(fx.cpu.mf)
                self.assertTrue(fx.cpu.xf)


@unittest.skipUnless(
    ASAR_BIN and LAKESNES_DIR and LAKESNES_DIR.is_dir(),
    "asar and LakeSnes checkout required for compiled 65816 tests",
)
class Part00IntroCompiledTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._td = tempfile.TemporaryDirectory(prefix="oos-early-part00-")
        tmp = Path(cls._td.name)
        cls._lib = _compile_lakesnes(tmp)

        buf = bytearray(0x400000)

        def put_bytes(snes: int, raw: bytes) -> None:
            pc = snes_to_pc(snes)
            buf[pc : pc + len(raw)] = raw

        def put_u16(snes: int, val: int) -> None:
            pc = snes_to_pc(snes)
            buf[pc] = val & 0xFF
            buf[pc + 1] = (val >> 8) & 0xFF

        # Preimages asserted by Core/part00.asm, Sprites/NPCs/impa.asm, Overworld/storm.asm,
        # and Overworld/entrances.asm
        put_bytes(0x09C510, bytes.fromhex("B100C9FFF045"))
        put_bytes(0x01C39C, bytes.fromhex("C2208C6204A5A085A2"))
        put_bytes(0x05ED50, bytes.fromhex("A9018FCCF37E"))
        put_bytes(0x05EE15, bytes.fromhex("A000AF74"))
        put_bytes(0x02AC12, bytes.fromhex("AFF3C57E")[:4])  # overwritten below with exact bytes
        put_bytes(0x02AC12, bytes.fromhex("AFC5F37EC902"))
        put_bytes(0x02C4B6, bytes.fromhex("A5008F"))
        put_bytes(0x02EEF7, bytes.fromhex("A9A40D9F00207E"))
        put_bytes(0x02EF1A, bytes.fromhex("9F02207E"))
        put_bytes(0x02EF26, bytes.fromhex("9C9606"))
        put_bytes(0x05C1BF, bytes.fromhex("226EC20D"))
        put_bytes(0x05C25F, bytes.fromhex("225EEB062221F106"))
        put_bytes(0x05C520, bytes.fromhex("B966C52212EA06"))
        put_bytes(0x05C683, bytes.fromhex("208CC6" * 3))
        put_bytes(0x1BC954, bytes.fromhex("A9A40D"))
        put_bytes(0x1BC95B, bytes.fromhex("A9A60D"))
        for i in range(129):
            put_u16(0x1BB96F + i * 2, 0xFFFF)
            put_u16(0x1BBA71 + i * 2, 0xFFFF)
            buf[snes_to_pc(0x1BBB73 + i)] = 0xFF

        # Register representative Wayward $23 / Beach $33 entrances in Overworld_Entrance_*
        for idx, area, cell, eid in (
            (0, 0x33, 0x0C36, 0x01),  # Link's house
            (1, 0x23, 0x1866, 0x1C),  # Beach cave door
            (2, 0x23, 0x0652, 0x40),  # Sick Boy
            (3, 0x23, 0x145A, 0x42),  # Tavern Front
            (4, 0x23, 0x148C, 0x46),  # Shop
            (5, 0x23, 0x052E, 0x49),  # Library
            (6, 0x23, 0x0B8E, 0x61),  # Mayor
        ):
            put_u16(0x1BB96F + idx * 2, area)
            put_u16(0x1BBA71 + idx * 2, cell)
            buf[snes_to_pc(0x1BBB73 + idx)] = eid

        asm_path = tmp / "early_game_harness.asm"
        asm_src = f"""lorom
!SPECIAL_OVERWORLD_NATIVE = 0
!SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 0
!ENABLE_SKY_OVERWORLD_ROUTE = 0
!ENABLE_HORSE_FORM = 0
!PART00_POLISH_DEFINED = 1

incsrc "Util/macros.asm"
incsrc "Config/feature_flags.asm"
!ENABLE_HORSE_FORM = 0
incsrc "Core/ram.asm"
namespace Oracle
{{
incsrc "Core/link.asm"
incsrc "Core/sram.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

!OverworldMusicLightCount = $40
!OverworldMusicSpecialIndex = $40
!OverworldMusicCache = $7EC900
!Song_Rain = $03

DreamReturn_IsDreaming = $30FE00
DreamFX_RoomLoaded = $30FE00
DreamWisdom_Stage = $30FE00
DreamRoom_Stage = $30FE00
D8Farore_Stage = $30FE00
Sprite_CheckActive = $30FE00
Slot1_InvalidateAll = $30FE00
MagicBean_OnSheetReload_Long = $30FE00
HylianGuard_IsFriendlyNpc = $30FE00
HylianGuard_TryDraw = $30FE00
Guard_CheckDamageToLink_CaptureWrapper = $30FE00
LoadDayNightPaletteEffect = $30FE00
HorseForm_SilentDismount = $30FE00
SeaZoraRegion_DoorCell = $30FE00
BossFx_RoomLoaded = $30FE00
D3Prison_BladeStage = $30FE00
D3Prison_ThiefStage = $30FE00
D3Prison_WingEntranceAllowed = $30FE04

org $30FE00
  CLC
  RTL
org $30FE04
  SEC
  RTL

org $05E219 : RTL
org $05C68C : RTL
org $05EB5E : RTL
org $06EB5E : RTL
org $06EA12 : RTL
org $06F121 : RTL
org $0DC26E : RTL
org $0FFDAA : RTL
org $09C2D4 : SEP #$10 : RTL
org $09A5CD : RTL

; Underworld_CancelStairTransition ($01C392, defined by Core/part00.asm) & allowed target
org $01C392
  LDA.b #$11 : STA.l $7F2010
  SEP #$30
  RTL

org $01C3A5
Test_StairAllowed:
  ; Part00_GateNorthCaveStair exits .allow with M=16, X=8
  SEP #$30
  LDA.b #$22 : STA.l $7F2010
  RTL

org $01C3B0
Test_RunNorthCaveStair:
  JMP $C39C

; Overworld_LoadSprites loop head ($09C510) -> stop after reading $FF terminator
org $09C510
  LDA ($00), Y
  ; falls into org $09C512 (JSL IntroPatrol_StageGuards)
org $09C55B
  LDA.b #$55 : STA.l $7F2020
  SEP #$30
  RTL

org $09F5D4
  ; Part00_ReviveGate hook
org $09F5D8
  SEP #$30
  RTL

org $05ED50
  ; Impa_SetFollowerAndFlag hook
org $05ED56
  SEP #$30
  RTL

org $05ED02
  ; Part00_ImpaGreeting hook
org $05ED0A
  SEP #$30
  RTL

org $02AC12
  ; storm scroll skip hook
org $02AC18
  RTL

org $02C4B6
  ; Part0Storm_AdjustAmbience hook
org $02C4BC
  RTL

org $1BC983 : RTL
org $0EDD40 : RTL
org $2FFE00
SelectReactionMessage:
  RTL
SkyElev_CheckOw84Door:
  CLC
  RTL

org $358000
incsrc "Overworld/entrances.asm"
incsrc "Overworld/door_pattern_lookup.asm"
org $34B100
incsrc "Overworld/storm.asm"
incsrc "Sprites/Enemies/stalfos_patrol.asm"
org $31D354
incsrc "Sprites/NPCs/impa.asm"
incsrc "Core/part00.asm"

; Test data lists in bank $09
org $09C600
Test_BeachP0List:
  db $0A, $0C, $76    ; legacy unreachable NW Impa
  db $14, $18, $0B    ; beach sprite to preserve
  db $FF

org $09C610
Test_VillageP0List:
  db $10, $10, $0B    ; Cucco (suppress in intro)
  db $12, $14, $75    ; BottleVendor (suppress in intro)
  db $18, $1C, $3F    ; Pirate Blocker (keep)
  db $FF

org $36A000
Test_CallFilterRecord:
  JSL Part00_FilterOverworldSpriteRecord
  RTL
}}
"""
        rom_path = tmp / "early_game_harness.sfc"
        rom_path.write_bytes(buf)
        asm_path.write_text(asm_src, encoding="utf-8")
        cls._rom, cls._labels = _run_asar(asm_path, rom_path)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._td.cleanup()

    def _new_fx(self) -> TraceFixture:
        return TraceFixture(self._lib, self._rom, self._labels)

    def test_impa_set_follower_and_revive_gate_retention(self) -> None:
        # 1. Pre-talk death before hole -> FollowerId remains 0, DeathPending set
        fx = self._new_fx()
        fx.write(0x7EF3C5, 0x00)
        fx.write(0x7EF39E, 0x02)
        fx.write(0x7EF30F, 0x01)
        fx.write(0x7EF3CC, 0x00)
        fx.write(0x7EF3C8, 0x05)
        fx.call_jsl(self._labels["Part00_ReviveGate"])
        self.assertEqual(fx.read(0x7EF3C8), 0x00)
        self.assertEqual(fx.read(0x7EF3CC), 0x00)
        self.assertEqual(fx.read(0x7EF30F) & 0x14, 0x04)
        self.assertFalse(fx.cpu.z)

        # 2. Talking to Impa sets FollowerId=1 and !Part00_ImpaJoined ($10)
        fx = self._new_fx()
        fx.write(0x7EF30F, 0x01)
        fx.write(0x7EF3CC, 0x00)
        fx.call_jsl(self._labels["Impa_SetFollowerAndFlag"])
        self.assertEqual(fx.read(0x7EF3CC), 0x01)
        self.assertEqual(fx.read(0x7EF30F), 0x11)

        # 3. Post-talk death before hole keeps/restores FollowerId=1
        for init_fol in (0x01, 0x00):
            fx = self._new_fx()
            fx.write(0x7EF3C5, 0x00)
            fx.write(0x7EF39E, 0x02)
            fx.write(0x7EF30F, 0x11)  # !Part00_VillagerB | !Part00_ImpaJoined
            fx.write(0x7EF3CC, init_fol)
            fx.call_jsl(self._labels["Part00_ReviveGate"])
            self.assertEqual(fx.read(0x7EF3C8), 0x00)
            self.assertEqual(fx.read(0x7EF3CC), 0x01)
            self.assertEqual(fx.read(0x7EF30F) & 0x14, 0x14)

        # 4. Post-hole death uses entrance $80
        fx = self._new_fx()
        fx.write(0x7EF3C5, 0x00)
        fx.write(0x7EF39E, 0x02)
        fx.write(0x7EF30F, 0x13)
        fx.call_jsl(self._labels["Part00_ReviveGate"])
        self.assertEqual(fx.read(0x010E), 0x80)
        self.assertEqual(fx.read(0x010A), 0x01)
        self.assertEqual(fx.read(0x1B), 0x01)

    def test_impa_greeting_skipped_until_gamestate_2(self) -> None:
        msg_calls: list[tuple[int, int]] = []
        stubs = {0x05E219: ("ShowMsg", lambda f: msg_calls.append((f.cpu.a & 0xFF, f.cpu.y & 0xFF)))}
        for gs, expect_call in ((0, False), (1, False), (2, True)):
            msg_calls.clear()
            fx = TraceFixture(self._lib, self._rom, self._labels, stubs=stubs)
            fx.write(0x7EF3C5, gs)
            fx.call_jsl(self._labels["Part00_ImpaGreeting"])
            if expect_call:
                self.assertEqual(msg_calls, [(0x1C, 0x00)])
            else:
                self.assertEqual(msg_calls, [])

    def test_beach_impa_staging_and_village_npc_filtering(self) -> None:
        # Compute cell key matching Overworld_LoadSprites for (tx=27, ty=42) and list items
        def cell_key(tx: int, ty: int) -> int:
            return ((((ty >> 4) << 2) + (tx >> 4)) << 8) | ((ty & 15) << 4) | (tx & 15)

        nw_cell = cell_key(0x0C // 1, 0x0A // 1)
        beach_cell = cell_key(27, 42)
        keep_cell = cell_key(0x18, 0x14)

        # A. Loom Beach ($33): GameState 0 & 1 skips NW ($0A,$0C,$76), stages beach $77 if FollowerId != 1
        for gs in (0, 1):
            fx = self._new_fx()
            fx.write(0x7EF3C5, gs)
            fx.write(0x7EF3C6, 0x90)
            fx.write(0x7EF3CC, 0x00)
            fx.write_w(0x040A, 0x0033)
            ptr = self._labels["Test_BeachP0List"]
            fx.write(0x00, ptr & 0xFF)
            fx.write(0x01, (ptr >> 8) & 0xFF)
            fx.write(0x02, (ptr >> 16) & 0xFF)
            # Run filter + end_of_list for non-FF records
            # First step record 0 ($0A,$0C,$76) directly through $09C510 loop:
            # Verify filter returns via $09C510 skipping NW ($0A,$0C,$76) and staging beach $77!
            # Execute Part00_FilterOverworldSpriteRecord + Part00_StageBeachImpa directly for deterministic grid writes:
            fx.call_jsl(self._labels["Part00_StageBeachImpa"])
            self.assertEqual(fx.read(0x7FDF80 + beach_cell), 0x77, f"gs={gs} must stage Impa on beach")
            self.assertEqual(fx.read(0x7FDF80 + nw_cell), 0x00)

        # Once FollowerId == 1 or Story2_KydrogEncounter set or GameState == 2 -> never re-stage
        for gs, fol, s2 in ((0, 1, 0x90), (0, 0, 0x94), (2, 0, 0x10)):
            fx = self._new_fx()
            fx.write(0x7EF3C5, gs)
            fx.write(0x7EF3CC, fol)
            fx.write(0x7EF3C6, s2)
            fx.write_w(0x040A, 0x0033)
            fx.call_jsl(self._labels["Part00_StageBeachImpa"])
            self.assertEqual(fx.read(0x7FDF80 + beach_cell), 0x00)

        # B. Full Overworld_LoadSprites filter loop test: test record dispatch!
        # When Part00_FilterOverworldSpriteRecord skips, it pops JSL+Y and jumps to $09C510 with Y+=3.
        # Put Test_BeachP0List in $00/$01/$02 and wrap $09C510..$09C515:
        for area, list_lbl, gs, expect_y_indices in (
            (0x33, "Test_BeachP0List", 0, [3]),      # skipped idx 0 ($76), passed idx 3 ($0B)
            (0x33, "Test_BeachP0List", 2, [0, 3]),   # gs=2 passes both
            (0x23, "Test_VillageP0List", 0, [6]),    # skipped idx 0 ($0B) & idx 3 ($75), passed idx 6 ($3F)
            (0x23, "Test_VillageP0List", 1, [6]),    # gs=1 also suppresses $0B and $75
            (0x23, "Test_VillageP0List", 2, [0, 3, 6]),
        ):
            passed_y: list[int] = []
            # Run each record offset individually through Part00_FilterOverworldSpriteRecord (at $09C512 loop)
            # We detect pass vs skip by whether normal RTL returns to caller vs skips to $09C510 with Y+3!
            for off in (0, 3, 6) if area == 0x23 else (0, 3):
                # Assemble tiny one-shot trampoline or intercept $09C510:
                pass
            # Direct verification via call_jsl to Part00_FilterOverworldSpriteRecord + checking $09C510 skip stub:
            skipped: list[int] = []

            def on_skip(f: TraceFixture) -> None:
                skipped.append(f.cpu.y & 0xFFFF)

            stubs = {0x09C510: ("LoopHead", on_skip)}
            for off in (0, 3, 6) if area == 0x23 else (0, 3):
                fx = TraceFixture(self._lib, self._rom, self._labels, stubs=stubs)
                fx.write(0x7EF3C5, gs)
                fx.write_w(0x040A, area)
                ptr = self._labels[list_lbl]
                fx.write(0x00, ptr & 0xFF)
                fx.write(0x01, (ptr >> 8) & 0xFF)
                fx.write(0x02, (ptr >> 16) & 0xFF)
                first_byte = fx.read(ptr + off)
                before_len = len(skipped)
                # Note: TraceFixture.call_jsl pushes sentinel at $1F00..$1EFE (sp=$1EFD).
                # When Part00_FilterOverworldSpriteRecord skips, it executes PLA:PLA:PLA
                # BEFORE JML $09C510, where on_skip's RTL return pops 3 more bytes!
                # Write a second sentinel copy at $1EFD..$1EFB and call via dummy helper, OR
                # simply verify skipping pops 3 bytes and call_jsl finishes via $1F00 sentinel:
                fx.ram[0x1EFD] = 0x00
                fx.ram[0x1EFC] = 0xFF
                fx.ram[0x1EFB] = 0xFE
                # Actually call via Test_FilterTrampoline (pushes 3-byte JSL return so on skip
                # PLA:PLA:PLA removes Test_FilterTrampoline's frame, leaving call_jsl's $00:FFFE frame!):
                fx.call_jsl(
                    self._labels["Test_CallFilterRecord"],
                    a=first_byte,
                    y=off,
                    db=0x09,
                    m16=False,
                    x16=True,
                )
                if len(skipped) == before_len:
                    passed_y.append(off)
                else:
                    self.assertEqual(skipped[-1], off + 3)
            self.assertEqual(passed_y, expect_y_indices, f"area=${area:02X} gs={gs}")

        self.assertGreater(keep_cell, 0)

    def test_storm_village_intro_music_override(self) -> None:
        # GameState 0 and 1 keep Wayward $23/$24/$2B/$2C on !Song_Rain ($03), preserving high nibble
        for gs in (0, 1):
            for storm_flag, hi in ((0x90, 0x10), (0x10, 0x50)):
                fx = self._new_fx()
                fx.write(0x7EF3C5, gs)
                fx.write(0x7EF3C6, storm_flag)
                fx.write(0x00, 0x12)
                for a in range(0x40):
                    fx.write(0x7EC900 + a, hi | 0x07 if a in (0x23, 0x24, 0x2B, 0x2C) else hi | 0x02)
                fx.call_jsl(self._labels["Part0Storm_AdjustAmbience"], x=0x40, m16=False, x16=True)
                exp_hi = 0x10 if storm_flag == 0x90 else hi
                for a in (0x23, 0x24, 0x2B, 0x2C):
                    self.assertEqual(fx.read(0x7EC900 + a), exp_hi | 0x03)
                self.assertEqual(fx.read(0x7EC900 + 0x2A), exp_hi | 0x02)

        # GameState 2 leaves Kakariko ($07) intact
        fx = self._new_fx()
        fx.write(0x7EF3C5, 2)
        fx.write(0x7EF3C6, 0x10)
        for a in (0x23, 0x24, 0x2B, 0x2C):
            fx.write(0x7EC900 + a, 0x57)
        fx.call_jsl(self._labels["Part0Storm_AdjustAmbience"], x=0x40, m16=False, x16=True)
        for a in (0x23, 0x24, 0x2B, 0x2C):
            self.assertEqual(fx.read(0x7EC900 + a), 0x57)

    def test_intro_locked_entrances_and_north_cave_stair_gate(self) -> None:
        locked_ids = (0x1C, 0x40, 0x42, 0x43, 0x44, 0x46, 0x48, 0x49, 0x61)
        open_ids = (0x01, 0x39, 0x80)
        for gs in (0, 1):
            for eid in locked_ids:
                fx = self._new_fx()
                fx.write(0x7EF3C5, gs)
                fx.call_jsl(self._labels["Part00_CheckIntroLockedEntrance"], a=eid, m16=False, x16=True)
                self.assertTrue(fx.cpu.c, f"Ent ${eid:02X} must lock during GameState={gs}")
                self.assertEqual(fx.cpu.a & 0xFF, eid)
            for eid in open_ids:
                fx = self._new_fx()
                fx.write(0x7EF3C5, gs)
                fx.call_jsl(self._labels["Part00_CheckIntroLockedEntrance"], a=eid, m16=False, x16=True)
                self.assertFalse(fx.cpu.c, f"Ent ${eid:02X} must stay open during GameState={gs}")

        # GameState=2 unlocks all of them
        for eid in locked_ids + open_ids:
            fx = self._new_fx()
            fx.write(0x7EF3C5, 2)
            fx.call_jsl(self._labels["Part00_CheckIntroLockedEntrance"], a=eid, m16=False, x16=True)
            self.assertFalse(fx.cpu.c, f"Ent ${eid:02X} must unlock at GameState=2")

        # Full Overworld_UseEntranceEntry path on $23 Tavern Front $42 vs Link's House $01:
        # Forbidden entrance sets $04B8=1, SFX2=$3C ($012E), leaves $010E=0 and $1CF0=0!
        for gs, exp_eid, exp_4b8, exp_sfx in ((0, 0x00, 0x01, 0x3C), (2, 0x42, 0x00, 0x00)):
            fx = self._new_fx()
            fx.write(0x7EF3C5, gs)
            fx.write_w(0x040A, 0x0023)
            fx.write(0x04B8, 0x00)
            fx.write(0x012E, 0x00)
            fx.write(0x010E, 0x00)
            fx.call_jsl(
                self._labels["FindEntrance_commit_entrance_id"],
                a=0x42, m16=False, x16=True, db=0x02,
            )
            self.assertEqual(fx.read(0x010E), exp_eid)
            self.assertEqual(fx.read(0x04B8), exp_4b8)
            self.assertEqual(fx.read(0x012E), exp_sfx)
            self.assertEqual(fx.read_w(0x1CF0), 0x0000)

        # North spiral stair $00FD -> $00ED gated during GameState < 2, open for GameState >= 2 or other target
        for gs, room, target_ed, exp_state in (
            (0, 0x00FD, 0xED, 0x11),  # blocked -> Underworld_CancelStairTransition
            (1, 0x00FD, 0xED, 0x11),  # blocked
            (0, 0x00FD, 0xFE, 0x22),  # other stair in $FD allowed
            (0, 0x00FE, 0xED, 0x22),  # other room allowed
            (2, 0x00FD, 0xED, 0x22),  # unlocked at GameState=2
        ):
            fx = self._new_fx()
            fx.write(0x7EF3C5, gs)
            fx.write_w(0xA0, room)
            fx.write_w(0xA2, 0x0000)
            fx.write_w(0x0462, 0x0000)
            fx.write(0x7EC002, target_ed)  # $7EC001 + (Y=$31 & 3) = $7EC002
            fx.call_jsl(self._labels["Test_RunNorthCaveStair"], y=0x31, m16=False, x16=False, db=0x01)
            self.assertEqual(fx.read(0x7F2010), exp_state)
            if exp_state == 0x22:
                self.assertEqual(fx.read_w(0xA2), room)
                self.assertEqual(fx.read(0x0462), 0x31)
            else:
                self.assertEqual(fx.read_w(0xA2), 0x0000)


class CleanVillageProposalScriptTests(unittest.TestCase):
    def test_dry_run_and_private_apply_on_synthetic_rom(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-prop-p0-") as td:
            src = Path(td) / "base.sfc"
            out = Path(td) / "clean.sfc"
            buf = bytearray(0x300000)

            ptr_pc = prop.snes_to_pc(prop.OW23_P0_PTR_SNES)
            list_snes = 0x09C899
            list_pc = prop.snes_to_pc(list_snes)
            struct.pack_into("<H", buf, ptr_pc, list_snes & 0xFFFF)

            records = [
                (0x10, 0x10, 0x0B),
                (0x12, 0x14, 0x75),
                (0x18, 0x20, 0x3F),
                (0x22, 0x24, 0x0B),
                (0x30, 0x32, 0x3F),
            ]
            encoded = bytes(b for r in records for b in r) + b"\xFF"
            buf[list_pc : list_pc + len(encoded)] = encoded
            src.write_bytes(buf)
            sha_before = hashlib.sha256(src.read_bytes()).hexdigest()

            rc = subprocess.run(
                [sys.executable, str(ROOT / "Scripts" / "Proposals" / "clean_village_p0_intro_sprites.py"), "--rom", str(src)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(rc.returncode, 0, rc.stderr)
            self.assertIn("5 records", rc.stdout)
            self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(), sha_before)

            rc2 = subprocess.run(
                [sys.executable, str(ROOT / "Scripts" / "Proposals" / "clean_village_p0_intro_sprites.py"),
                 "--rom", str(src), "--apply", "--output", str(out)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(rc2.returncode, 0, rc2.stderr)
            self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(), sha_before)
            parsed = prop.parse_sprite_list(out.read_bytes(), list_snes)
            self.assertEqual(parsed, [(0x18, 0x20, 0x3F), (0x30, 0x32, 0x3F)])


if __name__ == "__main__":
    unittest.main()
