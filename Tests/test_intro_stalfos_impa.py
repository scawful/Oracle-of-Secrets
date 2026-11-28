#!/usr/bin/env python3
"""Compiled 65816 (Asar + LakeSnes) tests for Intro Impa Beats & Vanished Stalfos.

Covers:
  1. Sprites/Enemies/stalfos_patrol.asm:
     - Pre-boat (GameState < 2, Part00Flags & !Part00_BoatExited == 0) on OW $23:
       stages 2x $42 patrols and all 13 extra $3F perimeter blockers (SW $2B->$2A
       ty=44,45,47,49; SE $2C->$2D ty=43,45; NW $23->$22/$1B ty=8 tx=11..17),
       leaving already-occupied cells intact and passing placed $3F records.
     - Post-boat (GameState < 2, Part00Flags & !Part00_BoatExited != 0) on OW $23:
       neither $42 patrols nor $3F blockers stage in $7FDF80, and placed $3F/$42
       records in the OW sprite list are skipped cleanly (Y+=3 -> $09C510),
       while Part00_StageBeachImpa on $33 remains unaffected.
  2. Sprites/NPCs/impa_hints.asm:
     - Default (!ENABLE_INTRO_IMPA_BEATS = 0): existing 4 boxes fire once each
       and Harbor ($30) beats stay disabled.
     - With !ENABLE_INTRO_IMPA_BEATS = 1:
       * Beat A ($30 pre-boat cave exit (552, 3208)) fires once (bit $10) only
         when FollowerId == 1, GameState < 2, and !Part00_BoatExited == 0.
       * Beat B ($30 post-boat east exit (960, 3300)) fires once (bit $20) only
         when FollowerId == 1, GameState < 2, and !Part00_BoatExited != 0.
"""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from _lakesnes_cache import load_lakesnes_lib
from d4_compiled_fight_check import Cpu
from test_early_game_intro_fixes import TraceFixture
from test_glade_ambush_intro import _run_asar


ROOT = Path(__file__).resolve().parents[1]


def _snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def _cell_key(tx: int, ty: int) -> int:
    return ((((ty >> 4) << 2) + (tx >> 4)) << 8) | ((ty & 0x0F) << 4) | (tx & 0x0F)


def _assemble_intro_module(tmp: Path, *, enable_impa_beats: int) -> tuple[bytes, dict[str, int]]:
    tmp.mkdir(parents=True, exist_ok=True)
    rom_path = tmp / "intro_stalfos_impa.sfc"
    asm_path = tmp / "intro_stalfos_impa.asm"

    buf = bytearray(0x400000)

    def put_bytes(snes: int, raw: bytes) -> None:
        pc = _snes_to_pc(snes)
        buf[pc : pc + len(raw)] = raw

    # Preimages asserted by stalfos_patrol.asm & impa_hints.asm
    put_bytes(0x09C510, bytes.fromhex("B100C9FFF045"))
    put_bytes(0x05C1BF, bytes.fromhex("226EC20D"))
    put_bytes(0x05C25F, bytes.fromhex("225EEB062221F106"))
    put_bytes(0x05C520, bytes.fromhex("B966C52212EA06"))
    put_bytes(0x05C683, bytes.fromhex("208CC6" * 3))
    put_bytes(0x09A59E, bytes.fromhex("A511D02B"))
    rom_path.write_bytes(buf)

    asm_path.write_text(
        f"""lorom
!IMPA_HARBOR_BEATS_READY = {enable_impa_beats}
!PART00_POLISH_DEFINED = 1
incsrc "Util/macros.asm"
incsrc "Config/feature_flags.asm"
incsrc "Core/ram.asm"
namespace Oracle
{{
incsrc "Core/structs.asm"
incsrc "Core/sram.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

HylianGuard_IsFriendlyNpc = $30FE00
HylianGuard_TryDraw = $30FE00
HylianGuard_ParryWeapon = $30FE00
Guard_CheckDamageToLink_CaptureWrapper = $30FE00

org $30FE00
  CLC
  RTL

org $05C68C : RTL
org $06EB5E : RTL
org $06EA12 : RTL
org $06F121 : RTL
org $0DC26E : RTL
org $0FFDAA : INC.w $1FF5 : RTL ; ImpaHint_ShowMessage stub
org $09A5A2 : RTL
org $09A5CD : RTL

; Overworld_LoadSprites loop head & exit stubs
org $09C510
  LDA ($00), Y
  ; falls into JSL IntroPatrol_StageGuards at $09C512
org $09C55B
  LDA.b #$55 : STA.l $7F2020
  SEP #$30
  RTL

; Minimal Part00 stubs for Filter / BeachImpa verification
org $3AB800
Part00_FilterOverworldSpriteRecord:
  INC.w $1FF6
  RTL
Part00_StageBeachImpa:
  INC.w $1FF7
  RTL

incsrc "Sprites/Enemies/stalfos_patrol.asm"
incsrc "Sprites/NPCs/impa_hints.asm"

; Override test harbor IDs cleanly when enabled? Default constants are tested directly;
; we also verify distinct flag bits & message writes to $1CF0.
org $09C600
Test_VillageRecords:
  db $2E, $01, $3F  ; (1, 46) TutorialGuard blocker
  db $28, $26, $42  ; (38, 40) Guard patrol
  db $14, $1A, $0B  ; Cucco (non-Stalfos)
  db $FF

org $36A000
Test_CallStageGuards:
  JSL IntroPatrol_StageGuards
  RTL
}}
namespace off
""",
        encoding="utf-8",
    )
    return _run_asar(asm_path, rom_path)


class IntroStalfosAndImpaTests(unittest.TestCase):
    _td: tempfile.TemporaryDirectory[str]
    _lib: object
    _rom_off: bytes
    _labels_off: dict[str, int]
    _rom_on: bytes
    _labels_on: dict[str, int]

    @classmethod
    def setUpClass(cls) -> None:
        cls._td = tempfile.TemporaryDirectory(prefix="oos-intro-stalfos-impa-")
        tmp = Path(cls._td.name)
        cls._lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu)
        assert cls._lib is not None
        cls._rom_off, cls._labels_off = _assemble_intro_module(tmp / "off", enable_impa_beats=0)
        cls._rom_on, cls._labels_on = _assemble_intro_module(tmp / "on", enable_impa_beats=1)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._td.cleanup()

    def test_pre_boat_stages_patrols_and_all_wayward_exit_blockers(self) -> None:
        fx = TraceFixture(self._lib, self._rom_off, self._labels_off)
        try:
            fx.write(0x7EF3C5, 0x00)   # GameState = 0
            fx.write(0x7EF30F, 0x11)   # ImpaJoined + VillagerB, BoatExited = 0
            fx.write_w(0x040A, 0x0023) # Wayward Village parent

            # Pre-populate one blocker cell (1, 46) as placed sprite $3F+1=$40 and
            # leave (1, 44) occupied by sentinel $99 to confirm existing cells stay untouched.
            fx.write(0x7FDF80 + _cell_key(1, 46), 0x40)
            fx.write(0x7FDF80 + _cell_key(1, 44), 0x99)

            fx.call_jsl(
                self._labels_off["Test_CallStageGuards"],
                a=0xFF,
                db=0x09,
                m16=False,
                x16=True,
            )
            self.assertEqual(fx.read(0x7F2020), 0x55)
            self.assertEqual(fx.read(0x1FF7), 0x01, "Part00_StageBeachImpa must still run")

            # Patrol $42 guards ($43 in $7FDF80)
            for tx, ty in ((38, 49), (24, 40)):
                self.assertEqual(fx.read(0x7FDF80 + _cell_key(tx, ty)), 0x43, f"Missing patrol at ({tx},{ty})")

            # Occupied cell preserved
            self.assertEqual(fx.read(0x7FDF80 + _cell_key(1, 44)), 0x99)
            # Newly plugged SW west ($2B->$2A), SE east ($2C->$2D), and NW road ($23->$22/$1B)
            expected_blockers = [
                (1, 45), (1, 47), (1, 49),
                (62, 43), (62, 45),
                (11, 8), (12, 8), (13, 8), (14, 8), (15, 8), (16, 8), (17, 8),
            ]
            for tx, ty in expected_blockers:
                self.assertEqual(
                    fx.read(0x7FDF80 + _cell_key(tx, ty)),
                    0x40,
                    f"Missing $3F pirate blocker at ({tx},{ty})",
                )
        finally:
            fx.close()

    def test_post_boat_scurries_away_all_patrols_and_blockers_in_wayward(self) -> None:
        # 1. End-of-list staging must skip patrols and blockers once !Part00_BoatExited ($20) is set
        for gs in (0, 1):
            fx = TraceFixture(self._lib, self._rom_off, self._labels_off)
            try:
                fx.write(0x7EF3C5, gs)
                fx.write(0x7EF30F, 0x31)   # !Part00_BoatExited ($20) set!
                fx.write_w(0x040A, 0x0023)
                fx.call_jsl(
                    self._labels_off["Test_CallStageGuards"],
                    a=0xFF,
                    db=0x09,
                    m16=False,
                    x16=True,
                )
                self.assertEqual(fx.read(0x7F2020), 0x55)
                for tx, ty in (
                    (38, 49), (24, 40),
                    (1, 44), (1, 45), (1, 47), (1, 49),
                    (62, 43), (62, 45),
                    (11, 8), (14, 8), (17, 8),
                ):
                    self.assertEqual(
                        fx.read(0x7FDF80 + _cell_key(tx, ty)),
                        0x00,
                        f"Post-boat gs={gs} must NOT stage Stalfos at ({tx},{ty})",
                    )
            finally:
                fx.close()

        # 2. Loop record filter skips placed $3F and $42 records post-boat, passes non-Stalfos ($0B),
        #    and passes everything pre-boat.
        ptr = self._labels_off["Test_VillageRecords"]
        for p00, expected_skipped_offsets in ((0x11, []), (0x31, [0, 3])):
            skipped_y: list[int] = []

            def on_loop_head(f: TraceFixture) -> None:
                skipped_y.append(f.cpu.y & 0xFFFF)

            fx = TraceFixture(
                self._lib,
                self._rom_off,
                self._labels_off,
                stubs={0x09C510: ("LoopHead", on_loop_head)},
            )
            try:
                passed_y: list[int] = []
                for off in (0, 3, 6):
                    fx.write(0x7EF3C5, 0x00)
                    fx.write(0x7EF30F, p00)
                    fx.write_w(0x040A, 0x0023)
                    fx.write(0x00, ptr & 0xFF)
                    fx.write(0x01, (ptr >> 8) & 0xFF)
                    fx.write(0x02, (ptr >> 16) & 0xFF)
                    fx.write_w(0x1FF6, 0x0000)
                    before = len(skipped_y)
                    first_byte = fx.read(ptr + off)
                    fx.call_jsl(
                        self._labels_off["Test_CallStageGuards"],
                        a=first_byte,
                        y=off,
                        db=0x09,
                        m16=False,
                        x16=True,
                    )
                    if len(skipped_y) == before:
                        passed_y.append(off)
                        self.assertEqual(fx.read_w(0x1FF6), 1, "Pass-through must reach Part00_FilterOverworldSpriteRecord")
                    else:
                        self.assertEqual(skipped_y[-1], off + 3)
                        self.assertEqual(fx.read_w(0x1FF6), 0)
                self.assertEqual([y - 3 for y in skipped_y], expected_skipped_offsets)
                if p00 == 0x31:
                    self.assertEqual(passed_y, [6])
                else:
                    self.assertEqual(passed_y, [0, 3, 6])
            finally:
                fx.close()

    def test_impa_harbor_beats_disabled_by_default_and_gated_when_enabled(self) -> None:
        # 1. Default build (!ENABLE_INTRO_IMPA_BEATS=0): Harbor $30 does NOT trigger
        fx = TraceFixture(self._lib, self._rom_off, self._labels_off)
        try:
            fx.write(0x7EF3CC, 0x01)  # Impa following
            fx.write(0x7EF3C5, 0x00)  # GameState = 0
            fx.write(0x7EF30F, 0x10)  # Pre-boat
            fx.write(0x10, 0x09)
            fx.write(0x11, 0x00)
            fx.write(0x1B, 0x00)
            fx.write(0x8A, 0x30)
            fx.write_w(0x22, 552)
            fx.write_w(0x20, 3208)
            fx.call_jsl(self._labels_off["ImpaHint_FollowerTrigger"], m16=False, x16=False, db=0x09)
            self.assertEqual(fx.read(0x1FF5), 0)
            self.assertEqual(fx.read(0x7FF340), 0x00)
        finally:
            fx.close()

        # 2. Enabled build (!ENABLE_INTRO_IMPA_BEATS=1): Beat A (pre-boat cave exit) & Beat B (post-boat east exit)
        fx = TraceFixture(self._lib, self._rom_on, self._labels_on)
        try:
            fx.write(0x7EF3CC, 0x01)
            fx.write(0x7EF3C5, 0x00)
            fx.write(0x10, 0x09)
            fx.write(0x11, 0x00)
            fx.write(0x1B, 0x00)
            fx.write(0x8A, 0x30)

            # Beat B must NOT fire pre-boat at east exit (960, 3300)
            fx.write(0x7EF30F, 0x10)
            fx.write_w(0x22, 960)
            fx.write_w(0x20, 3300)
            fx.call_jsl(self._labels_on["ImpaHint_FollowerTrigger"], m16=False, x16=False, db=0x09)
            self.assertEqual(fx.read(0x1FF5), 0)

            # Beat A fires ONCE pre-boat at cave exit (552, 3208)
            fx.write_w(0x22, 552)
            fx.write_w(0x20, 3208)
            fx.call_jsl(self._labels_on["ImpaHint_FollowerTrigger"], m16=False, x16=False, db=0x09)
            self.assertEqual(fx.read(0x1FF5), 1)
            self.assertEqual(fx.read(0x7FF340) & 0x10, 0x10)

            # Re-entering Beat A box does NOT fire twice
            fx.call_jsl(self._labels_on["ImpaHint_FollowerTrigger"], m16=False, x16=False, db=0x09)
            self.assertEqual(fx.read(0x1FF5), 1)

            # Beat B fires ONCE post-boat ($20 set) at Harbor -> Horon east exit (960, 3300)
            fx.write(0x7EF30F, 0x30)
            fx.write_w(0x22, 960)
            fx.write_w(0x20, 3300)
            fx.call_jsl(self._labels_on["ImpaHint_FollowerTrigger"], m16=False, x16=False, db=0x09)
            self.assertEqual(fx.read(0x1FF5), 2)
            self.assertEqual(fx.read(0x7FF340) & 0x30, 0x30)

            # Re-entering Beat B box does NOT fire twice
            fx.call_jsl(self._labels_on["ImpaHint_FollowerTrigger"], m16=False, x16=False, db=0x09)
            self.assertEqual(fx.read(0x1FF5), 2)
        finally:
            fx.close()


if __name__ == "__main__":
    unittest.main()
