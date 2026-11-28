#!/usr/bin/env python3
"""Compiled Asar + 65816 LakeSnes tests for the 4-stage intro weather taper.

Verifies the complete Part 0 story weather & music/SFX progression across:
  Stage 1 (Tier 3 Storm):      Wayward Village ($23/$24/$2B/$2C) + cave $00FE bailout -> $23
  Stage 2 (Tier 2 Light Rain): Village Cave $00FD exit 0x1B -> Kalyxo Harbor ($30),
                               calmer rain SFX1=$03, lightning/thunder suppressed in RainAnimation
  Stage 2.5 (Boat Interiors):  Boat hold/cabin ($00AB/$00E9) keep muffled indoor rain SFX1=$03
  Stage 3 (Tier 1 Overcast):   Boat exit $00E9 -> Harbor ($30 -> $31 -> $32), rain SFX/overlay
                               stopped cleanly, Phase 1 non-storm travel music ($04/$02/$07),
                               subtle cool Overcast COLDATA tint ($B2, R-4/G-3/B-1, HUD crisp)
  Stage 4 (Tier 0 Clear):      Horon / Maku Glade approach ($2A/$80) sets !Part00_HoronReached ($80),
                               restores neutral COLDATA, keeps !Story2_Part0Storm until Abyss return
  Post-Abyss Handoff:          SavedWorld=$00 + KydrogEncounter clears !Story2_Part0Storm and hands
                               over seamlessly to Phase 1 music and Phase 2 dynamic weather.
"""
from __future__ import annotations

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

from _lakesnes_cache import find_lakesnes as _cache_find_lakesnes, load_lakesnes_lib  # noqa: E402
from test_dream_and_warp_fixes import TraceFixture, _parse_wla_symbols as parse_sym  # noqa: E402
from test_special_ow_quality import _compile_lakesnes, snes_to_pc  # noqa: E402

ASAR_BIN = os.environ.get("ASAR_BIN") or shutil.which("asar")
LAKESNES_DIR = _cache_find_lakesnes(root=ROOT)

# Exact built ROM LightWorldAmbiance ($02C303 Phase 0 after Overworld/overworld.asm
# $50 explicit-silence patches on $13/$14/$1B/$1C/$23/$24/$2B/$2C, $02C343 Phase 1)
# and OWOverlay shift tables ($02A46D-$02A474).
PHASE0_LW_MUSIC = bytes.fromhex(
    "03 03 03 03 03 03 03 03 03 03 03 03 03 03 03 03 "
    "03 03 03 53 53 03 03 03 03 03 03 53 53 03 03 03 "
    "03 03 07 57 53 03 03 03 03 03 03 53 53 03 03 03 "
    "03 03 03 03 03 02 03 03 03 03 03 03 03 02 03 03"
)
PHASE1_LW_MUSIC = bytes.fromhex(
    "57 57 02 5d 5d 5d 5d 5d 57 07 02 52 52 52 52 02 "
    "05 02 02 02 02 02 02 02 05 05 02 02 02 02 02 02 "
    "05 05 07 07 07 02 02 02 05 05 02 07 07 02 02 02 "
    "04 02 02 02 02 02 02 02 04 02 02 02 02 02 02 02"
)
OW_OVERLAY_SHIFTS = bytes.fromhex("01 00 01 00 00 11 00 11")

# ZSCustomOverworld RainAnimation ($02A4CD..$02A52C) machine code assembled on master.
RAIN_ANIM_BYTES = bytes.fromhex(
    "a5 8c c9 9f f0 0e 22 30 d6 6d b0 08 af c5 f3 7e "
    "c9 02 80 49 a5 1a c9 03 f0 1d c9 05 f0 10 c9 24 "
    "f0 10 c9 2c f0 08 c9 58 f0 0d c9 5a d0 0d a9 72 "
    "80 07 a2 36 8e 2e 01 a9 32 85 9a a5 1a 29 03 d0 "
    "1c ad 94 04 1a 29 03 8d 94 04 aa a5 e1 18 7f 6d "
    "a4 02 85 e1 a5 e7 18 7f 71 a4 02 85 e7 6b"
)

# WRAM/SRAM constants matching Core/sram.asm & Core/symbols.asm
GAMESTATE = 0x7EF3C5
STORY2 = 0x7EF3C6
SAVED_WORLD = 0x7EF3CA
PART00_FLAGS = 0x7EF30F
OVERWORLD_MUSIC_CACHE = 0x7EC900

W_CUR = 0x7ECFF1
W_TGT = 0x7ECFF2
W_SRC = 0x7ECFF3
W_LEFT = 0x7ECFF4
W_LAST = 0x7ECFF5
W_TAG = 0x7ECFF6

SOS_FLAG = 0x7EE00E
PART0_STORM_BIT = 0x80
KYDROG_BIT = 0x04

P00_BOAT_EXITED = 0x20
P00_CAVE_EXITED = 0x40
P00_HORON_REACHED = 0x80


def _assemble_taper_harness(folder: Path) -> tuple[bytes, dict[str, int]]:
    folder.mkdir(parents=True, exist_ok=True)
    image = bytearray(b"\xFF" * 0x400000)

    # Pre-seed exact vanilla/ZSCustomOverworld bytes asserted or read by our modules.
    for addr in (
        0x00F401, 0x02AE73, 0x02B117, 0x02B126, 0x02B2A1, 0x02B2AA,
        0x02B4FE, 0x02C27D, 0x02C28F, 0x0ABC80,
    ):
        struct.pack_into("<I", image, snes_to_pc(addr), 0x7F5B00BF)
    for addr in (0x02C49A, 0x02C4AB):
        struct.pack_into("<I", image, snes_to_pc(addr), 0x7F5B009F)
    image[snes_to_pc(0x02C4A0):snes_to_pc(0x02C4A0) + 3] = bytes([0xE0, 0x40, 0x00])
    image[snes_to_pc(0x02C4B1):snes_to_pc(0x02C4B1) + 3] = bytes([0xC0, 0x60, 0x00])

    scroll_bytes = bytes.fromhex("AFC5F37EC902B0034C27ACA511C912F0F72270FE0BE611")
    image[snes_to_pc(0x02AC12):snes_to_pc(0x02AC12) + len(scroll_bytes)] = scroll_bytes

    # Seed Phase 0 & Phase 1 music/SFX tables at $02C303 / $02C343
    image[snes_to_pc(0x02C303):snes_to_pc(0x02C303) + 0x40] = PHASE0_LW_MUSIC
    image[snes_to_pc(0x02C343):snes_to_pc(0x02C343) + 0x40] = PHASE1_LW_MUSIC

    # Seed $02A46D shifts, $02A4C9 JSL RefillLogic_long, and RainAnimation ($02A4CD)
    image[snes_to_pc(0x02A46D):snes_to_pc(0x02A46D) + len(OW_OVERLAY_SHIFTS)] = OW_OVERLAY_SHIFTS
    image[snes_to_pc(0x02A4C9):snes_to_pc(0x02A4CD)] = bytes([0x22, 0x75, 0xDB, 0x0D])
    image[snes_to_pc(0x02A4CD):snes_to_pc(0x02A4CD) + len(RAIN_ANIM_BYTES)] = RAIN_ANIM_BYTES

    # Seed Weather_SwapSpriteID ($09C54F) preimage
    image[snes_to_pc(0x09C54F):snes_to_pc(0x09C553)] = bytes([0xB1, 0x00, 0xA6, 0x05])

    rom_path = folder / "intro_weather_taper.sfc"
    rom_path.write_bytes(image)
    asm_path = folder / "intro_weather_harness.asm"
    asm_path.write_text(
        "lorom\n"
        'incsrc "Util/macros.asm"\n'
        'incsrc "Core/structs.asm"\n'
        'incsrc "Core/ram.asm"\n'
        "namespace Oracle\n"
        "{\n"
        'incsrc "Core/link.asm"\n'
        'incsrc "Core/sram.asm"\n'
        'incsrc "Core/symbols.asm"\n'
        "!SPECIAL_OVERWORLD_NATIVE = 0\n"
        "Pool_EnableRainMireEvent = $2881F0\n"
        "org $2881F0 : db $00\n"
        "org $0DBA71 : LDA.b #$00 : RTL\n"   # GetRandomInt stub
        "org $0DDB75 : INC.w $1FF2 : RTL\n"  # RefillLogic_long marker
        "org $02B1F4 : RTL\n"
        "org $02838C\n"
        "  JML Weather_UnderworldRainSFX : NOP #2\n"
        'incsrc "Overworld/music_cache.asm"\n'
        "org $6DD400\n"
        'incsrc "Overworld/weather_dynamic.asm"\n'
        "assert pc() <= $6DD780\n"
        "org $6DD800\n"
        'incsrc "Overworld/weather_system.asm"\n'
        "assert pc() <= $6DD880\n"
        "org $34B200\n"
        'incsrc "Overworld/storm.asm"\n'
        "org $02A4D3\n"
        "  JSL Weather_IsRainSfxActive\n"
        "org $359000\n"
        "Test_CallOverworldTail:\n"
        "  JSL $02A4C9\n"
        "  RTL\n"
        "}\n"
        "namespace off\n",
        encoding="utf-8",
    )

    sym_path = folder / "intro_weather_taper.sym"
    proc = subprocess.run(
        [
            ASAR_BIN,
            "--no-title-check",
            "--fix-checksum=off",
            "--symbols=wla",
            f"--symbols-path={sym_path}",
            f"-I{ROOT.as_posix()}",
            str(asm_path),
            str(rom_path),
        ],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    if proc.returncode != 0:
        raise AssertionError(f"Asar failed:\n{proc.stdout}\n{proc.stderr}")
    return rom_path.read_bytes(), parse_sym(sym_path)


@unittest.skipUnless(
    ASAR_BIN and LAKESNES_DIR and LAKESNES_DIR.is_dir(),
    "asar and LakeSnes checkout required for compiled 65816 tests",
)
class IntroWeatherTaperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._lib = _compile_lakesnes(Path(tempfile.mkdtemp(prefix="oos-weather-lakesnes-")))
        cls._td = tempfile.TemporaryDirectory(prefix="oos-weather-taper-")
        cls._rom, cls._labels = _assemble_taper_harness(Path(cls._td.name))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._td.cleanup()

    def _new_fx(self) -> TraceFixture:
        return TraceFixture(self._lib, self._rom, self._labels)

    def _L(self, name: str) -> int:
        if name in self._labels:
            return self._labels[name]
        return self._labels[f"Oracle_{name}"]

    def _load_phase_cache(self, fx: TraceFixture, phase_bytes: bytes, sw80: int = 0x05) -> None:
        for idx, val in enumerate(phase_bytes):
            fx.put(OVERWORLD_MUSIC_CACHE + idx, val)
        fx.put(OVERWORLD_MUSIC_CACHE + 0x80, sw80)

    def _run_adjust_ambience(self, fx: TraceFixture, module: int, area: int, room: int, phase_bytes: bytes = PHASE0_LW_MUSIC) -> None:
        self._load_phase_cache(fx, phase_bytes)
        fx.ram[0x10] = module
        fx.ram[0x8A] = area
        fx.write_w(0xA0, room)
        fx.ram[0x00] = 0x05  # $00 passed by AdjustOverworldAmbiance ($02C4B6)
        fx.call_jsl(self._L("Part0Storm_AdjustAmbience"), x=0x0040, m16=False, x16=True, db=0x02)

    def _run_ow_tail(self, fx: TraceFixture, frame: int = 0x00) -> None:
        fx.ram[0x1A] = frame
        fx.call_jsl(self._L("Test_CallOverworldTail"), m16=False, x16=False, db=0x02)

    # ------------------------------------------------------------------
    # 1. Stage 1: Tier 3 Storm (Wayward Village + $00FE bailout -> $23)
    # ------------------------------------------------------------------
    def test_stage1_storm_village_and_fe_bailout(self) -> None:
        fx = self._new_fx()
        try:
            fx.put(GAMESTATE, 0x00)
            fx.put(STORY2, PART0_STORM_BIT | 0x10)
            fx.put(SAVED_WORLD, 0x00)
            fx.put(PART00_FLAGS, 0x00)
            fx.ram[0x1B] = 0x00
            fx.ram[0x8C] = 0xFF
            fx.ram[0x1D] = 0x00
            fx.ram[0x10] = 0x09
            fx.ram[0x11] = 0x00

            # Exit Link's House ($0104 -> OW $23): Tier 3 Storm, Wayward & Harbor music $13
            self._run_adjust_ambience(fx, module=0x08, area=0x23, room=0x0104)
            self.assertEqual(fx.get(PART00_FLAGS) & (P00_CAVE_EXITED | P00_BOAT_EXITED | P00_HORON_REACHED), 0x00)
            for area in (0x23, 0x24, 0x2B, 0x2C, 0x30, 0x32, 0x33, 0x2A):
                self.assertEqual(fx.get(OVERWORLD_MUSIC_CACHE + area), 0x13, f"Tier 3 area ${area:02X} cache must be $13")

            for area in (0x23, 0x24, 0x2B, 0x2C, 0x33):
                fx.ram[0x8A] = area
                fx.call_jsl(self._L("Weather_CarryClearIfRain"), x=0x009F, x16=True)
                self.assertFalse(fx.cpu.c, f"Rain must be active on ${area:02X}")
                self.assertEqual(fx.cpu.x, 0x009F)
                self.assertEqual((fx.get(W_SRC), fx.get(W_CUR), fx.get(W_TAG)), (1, 3, 0x13))
                fx.call_jsl(self._L("Part0Storm_CarryClearIfStorm"))
                self.assertFalse(fx.cpu.c)

            # RainAnimation runs full vanilla storm lightning ($32) and thunder ($36 -> $012E)
            fx.ram[0x8A] = 0x23
            fx.ram[0x8C] = 0x9F
            fx.ram[0x1D] = 0x01
            fx.ram[0x10] = 0x09
            fx.ram[0x9A] = 0x72
            for frame, want_9a, want_thunder in (
                (0x03, 0x32, 0x00),
                (0x05, 0x72, 0x00),
                (0x24, 0x32, 0x36),
                (0x2C, 0x72, 0x00),
                (0x58, 0x32, 0x00),
                (0x5A, 0x72, 0x00),
            ):
                fx.ram[0x012E] = 0x00
                self._run_ow_tail(fx, frame=frame)
                self.assertEqual(fx.ram[0x9A], want_9a, f"Tier 3 frame ${frame:02X}")
                self.assertEqual(fx.ram[0x012E], want_thunder, f"Tier 3 thunder frame ${frame:02X}")

            # Non-boat cave $00FE/$00FD keeps silent UW SFX1; $00FE -> $23 bailout does NOT set CaveExited!
            fx.ram[0x1B] = 0x01
            fx.write_w(0xA0, 0x00FE)
            fx.ram[0x012D] = 0x05
            fx.call_jsl(0x02838C)
            self.assertEqual(fx.ram[0x012D], 0x05)

            fx.ram[0x1B] = 0x00
            self._run_adjust_ambience(fx, module=0x08, area=0x23, room=0x00FE)
            self.assertEqual(fx.get(PART00_FLAGS) & P00_CAVE_EXITED, 0x00, "$00FE -> $23 bailout must NOT set CaveExited")
            fx.call_jsl(self._L("Weather_CarryClearIfRain"))
            self.assertFalse(fx.cpu.c)
            self.assertEqual((fx.get(W_SRC), fx.get(W_CUR)), (1, 3))
        finally:
            fx.close()

    # ------------------------------------------------------------------
    # 2. Stage 2: Cave Exit $00FD -> Harbor $30 (Tier 2 Light Rain)
    # ------------------------------------------------------------------
    def test_stage2_cave_exit_00fd_to_harbor_light_rain_suppresses_lightning(self) -> None:
        fx = self._new_fx()
        try:
            fx.put(GAMESTATE, 0x00)
            fx.put(STORY2, PART0_STORM_BIT | 0x10)
            fx.put(SAVED_WORLD, 0x00)
            fx.put(PART00_FLAGS, 0x00)
            fx.ram[0x1B] = 0x00

            # Exit $00FD -> Harbor $30 in Module $08 sets !Part00_CaveExited ($40)
            self._run_adjust_ambience(fx, module=0x08, area=0x30, room=0x00FD)
            self.assertEqual(fx.get(PART00_FLAGS) & P00_CAVE_EXITED, P00_CAVE_EXITED)
            self.assertEqual(fx.get(PART00_FLAGS) & P00_BOAT_EXITED, 0x00)
            # Harbor $30 keeps Phase 0 intro song $03 with calmer rain SFX1=$03 -> $33
            self.assertEqual(fx.get(OVERWORLD_MUSIC_CACHE + 0x30), 0x33)
            self.assertEqual(fx.get(OVERWORLD_MUSIC_CACHE + 0x23), 0x33)
            self.assertEqual(fx.get(OVERWORLD_MUSIC_CACHE + 0x32), 0x33)

            fx.call_jsl(self._L("Weather_CarryClearIfRain"))
            self.assertFalse(fx.cpu.c, "Tier 2 Light Rain still displays rain overlay")
            self.assertEqual((fx.get(W_SRC), fx.get(W_CUR), fx.get(W_TAG)), (1, 2, 0x12))
            fx.call_jsl(self._L("Part0Storm_CarryClearIfStorm"))
            self.assertFalse(fx.cpu.c)

            # Tier 2 Weather_OverworldTail converts reload $012D=$01 (or LASTSFX1=$01) -> calmer $03,
            # while leaving one-shot SFX1 ($0F) untouched.
            fx.ram[0x10] = 0x09
            fx.ram[0x11] = 0x00
            fx.ram[0x8C] = 0x9F
            fx.ram[0x1D] = 0x01
            fx.ram[0x9A] = 0x72
            fx.ram[0x012D] = 0x01
            self._run_ow_tail(fx, frame=0x00)
            self.assertEqual(fx.ram[0x012D], 0x03, "Tier 2 must downgrade $01 rain SFX -> $03")

            fx.ram[0x012D] = 0x00
            fx.ram[0x0131] = 0x01
            self._run_ow_tail(fx, frame=0x01)
            self.assertEqual(fx.ram[0x012D], 0x03)

            fx.ram[0x012D] = 0x00
            fx.ram[0x0131] = 0x0F
            self._run_ow_tail(fx, frame=0x02)
            self.assertEqual(fx.ram[0x012D], 0x00, "One-shot SFX1 ($0F) must not be stomped")

            # Across all 256 frames (incl. lightning $03/$58 & thunder $24), Tier 2 holds $9A=$72,
            # keeps $012E=$00, and preserves 4-frame rain overlay scroll ($E1/$E7).
            fx.ram[0xE1] = 0x10
            fx.ram[0xE7] = 0x20
            fx.ram[0x0494] = 0x00
            for frame in range(0x100):
                fx.ram[0x012E] = 0x00
                self._run_ow_tail(fx, frame=frame)
                self.assertEqual(fx.ram[0x9A], 0x72, f"Tier 2 lightning leaked on frame ${frame:02X}")
                self.assertEqual(fx.ram[0x012E], 0x00, f"Tier 2 thunder leaked on frame ${frame:02X}")
            self.assertNotEqual((fx.ram[0xE1], fx.ram[0xE7]), (0x10, 0x20))
        finally:
            fx.close()

    # ------------------------------------------------------------------
    # 3. Stage 2.5: Boat Interiors ($00AB/$00E9) preserve muffled SFX1=$03
    # ------------------------------------------------------------------
    def test_stage2_5_boat_interiors_preserve_sfx03_with_cave_exited(self) -> None:
        fx = self._new_fx()
        try:
            fx.put(GAMESTATE, 0x00)
            fx.put(STORY2, PART0_STORM_BIT | 0x10)
            fx.put(PART00_FLAGS, P00_CAVE_EXITED | 0x10)
            fx.ram[0x1B] = 0x01

            for room in (0x00AB, 0x00E9):
                fx.write_w(0xA0, room)
                fx.ram[0x012D] = 0x05
                fx.call_jsl(0x02838C)
                self.assertEqual(fx.ram[0x012D], 0x03, f"Boat room ${room:04X} must play muffled SFX1=$03")

                fx.ram[0x012D] = 0x99
                fx.call_jsl(self._L("Weather_FloorIndicatorSFX1"), x=0x1234, x16=True, db=0x0A)
                self.assertEqual(fx.ram[0x012D], 0x03)
                self.assertEqual(fx.cpu.db, 0x0A)
        finally:
            fx.close()

    # ------------------------------------------------------------------
    # 4. Stage 3: Boat Exit $00E9 -> OW $30 (Tier 1 Overcast + Travel Music)
    # ------------------------------------------------------------------
    def test_stage3_boat_exit_sets_overcast_tint_and_phase1_travel_music(self) -> None:
        fx = self._new_fx()
        try:
            fx.put(GAMESTATE, 0x00)
            fx.put(STORY2, PART0_STORM_BIT | 0x10)
            fx.put(SAVED_WORLD, 0x00)
            fx.put(PART00_FLAGS, P00_CAVE_EXITED | 0x10)
            fx.ram[0x1B] = 0x00

            # Exit Boat Cabin ($00E9) -> Harbor ($30) in Module $08
            self._run_adjust_ambience(fx, module=0x08, area=0x30, room=0x00E9)
            self.assertEqual(fx.get(PART00_FLAGS) & P00_BOAT_EXITED, P00_BOAT_EXITED)
            self.assertEqual(fx.get(PART00_FLAGS) & P00_HORON_REACHED, 0x00)
            self.assertEqual(fx.get(STORY2) & PART0_STORM_BIT, PART0_STORM_BIT)

            # Verify exact per-map SFX stripped ($10/$30 -> 0; overworld.asm $50 silence preserved)
            # & Phase 1 non-storm travel music synced
            expected_cache = {
                0x30: 0x04,  # Kalyxo Harbor non-storm track
                0x31: 0x02,  # South Harbor (LightWorldOverture)
                0x32: 0x02,  # Maku Beach (LightWorldOverture)
                0x33: 0x02,  # Loom Beach
                0x34: 0x02,
                0x2A: 0x02,  # Maku Meadow / Horon approach
                0x23: 0x57,  # Wayward Village ($05 explicit silence + Kakariko $07)
                0x24: 0x57,
                0x2B: 0x57,
                0x2C: 0x57,
                0x80: 0x05,  # Forest Glade
            }
            for area, want in expected_cache.items():
                self.assertEqual(
                    fx.get(OVERWORLD_MUSIC_CACHE + area),
                    want,
                    f"Post-boat area ${area:02X} cache mismatch",
                )

            # Outdoor weather is Tier 1 Overcast (NO rain overlay: CarryClearIfRain returns C=1)
            for area in (0x30, 0x31, 0x32, 0x33):
                fx.ram[0x8A] = area
                fx.call_jsl(self._L("Weather_CarryClearIfRain"))
                self.assertTrue(fx.cpu.c, f"Overcast ${area:02X} must not trigger rain overlay")
                self.assertEqual((fx.get(W_SRC), fx.get(W_CUR), fx.get(W_TAG)), (1, 1, 0x11))
                fx.call_jsl(self._L("Part0Storm_CarryClearIfStorm"))
                self.assertTrue(fx.cpu.c)

            # Weather_OverworldTail applies subtle cool Overcast tint (R-4, G-3, B-1; BG1+BG2+OBJ+Backdrop, HUD BG3 crisp)
            # during gameplay ($11=0) and post-step4 scroll ($11=5..8), and silences stale $01/$03.
            for submod in (0x00, 0x05, 0x08):
                fx.ram[0x8A] = 0x32
                fx.ram[0x10] = 0x09
                fx.ram[0x11] = submod
                fx.ram[0x8C] = 0xFF
                fx.ram[0x1D] = 0x00
                fx.ram[0x99] = 0x82
                fx.ram[0x9A] = 0x00
                fx.ram[0x9C] = 0x20
                fx.ram[0x9D] = 0x40
                fx.ram[0x9E] = 0x80
                fx.ram[0x012D] = 0x00
                fx.ram[0x0131] = 0x03
                self._run_ow_tail(fx)
                self.assertEqual(fx.ram[0x99], 0x00)
                self.assertEqual(fx.ram[0x9A], 0xB3)
                self.assertEqual(fx.ram[0x9A] & 0x04, 0x00, "BG3 HUD must stay untinted")
                self.assertEqual((fx.ram[0x9C], fx.ram[0x9D], fx.ram[0x9E]), (0x24, 0x43, 0x81))
                self.assertEqual(fx.ram[0x012D], 0x05)

            # Active hardware overlay ($8C != $FF or $1D != 0) leaves subscreen math intact
            fx.ram[0x8C] = 0x94
            self._run_ow_tail(fx)
            self.assertEqual(fx.ram[0x9A], 0x00)
            fx.ram[0x8C] = 0xFF
            fx.ram[0x99] = 0x82
            fx.ram[0x9A] = 0x60
            fx.ram[0x1D] = 0x02
            self._run_ow_tail(fx)
            self.assertEqual(fx.ram[0x9A], 0x60, "Active TS ($1D!=0) math must not be clobbered")
            fx.ram[0x1D] = 0x00
            self._run_ow_tail(fx)
            self.assertEqual(fx.ram[0x9A], 0xB3)

            # Opening Pause/World Map ($10=$0E/$0A) restores neutral COLDATA cleanly
            fx.ram[0x10] = 0x0A
            self._run_ow_tail(fx)
            self.assertEqual(fx.ram[0x99], 0x82)
            self.assertEqual(fx.ram[0x9A], 0x00)
            self.assertEqual((fx.ram[0x9C], fx.ram[0x9D], fx.ram[0x9E]), (0x20, 0x40, 0x80))
        finally:
            fx.close()

    # ------------------------------------------------------------------
    # 5. Stage 4 & Post-Abyss: $2A/$80 Clear + Abyss Return Handoff
    # ------------------------------------------------------------------
    def test_stage4_horon_clears_overcast_and_post_abyss_hands_off_cleanly(self) -> None:
        fx = self._new_fx()
        try:
            # Pre-boat guard: visiting $2A before BoatExited must NOT set HoronReached
            fx.put(GAMESTATE, 0x00)
            fx.put(STORY2, PART0_STORM_BIT | 0x10)
            fx.put(SAVED_WORLD, 0x00)
            fx.put(PART00_FLAGS, P00_CAVE_EXITED)
            fx.ram[0x1B] = 0x00
            fx.ram[0x8C] = 0xFF
            fx.ram[0x1D] = 0x00
            fx.ram[0x10] = 0x09
            fx.ram[0x11] = 0x00
            fx.ram[0x8A] = 0x2A
            self._run_ow_tail(fx)
            self.assertEqual(fx.get(PART00_FLAGS) & P00_HORON_REACHED, 0x00)
            self.assertEqual((fx.get(W_SRC), fx.get(W_CUR)), (1, 2))

            # Post-boat Overcast -> walk into $2A (Horon/Maku Meadow): sets !Part00_HoronReached,
            # drops Overcast (1, 1) -> Clear (0, 0), restores neutral COLDATA, keeps Part0Storm bit!
            fx.put(PART00_FLAGS, P00_CAVE_EXITED | P00_BOAT_EXITED)
            fx.ram[0x8C] = 0xFF
            fx.ram[0x1D] = 0x00
            fx.ram[0x8A] = 0x32
            self._run_ow_tail(fx)
            self.assertEqual((fx.get(W_SRC), fx.get(W_CUR)), (1, 1))
            self.assertEqual(fx.ram[0x9A], 0xB3)

            fx.ram[0x8A] = 0x2A
            self._run_ow_tail(fx)
            self.assertEqual(fx.get(PART00_FLAGS) & P00_HORON_REACHED, P00_HORON_REACHED)
            self.assertEqual((fx.get(W_SRC), fx.get(W_CUR), fx.get(W_TAG)), (0, 0, 0x00))
            self.assertEqual(fx.ram[0x99], 0x82)
            self.assertEqual(fx.ram[0x9A], 0x00)
            self.assertEqual((fx.get(0x9C), fx.get(0x9D), fx.get(0x9E)), (0x20, 0x40, 0x80))
            self.assertEqual(fx.get(STORY2) & PART0_STORM_BIT, PART0_STORM_BIT)

            # Direct SW $80 check also sets !Part00_HoronReached if entered post-boat
            fx.put(PART00_FLAGS, P00_CAVE_EXITED | P00_BOAT_EXITED)
            fx.ram[0x8A] = 0x80
            self._run_ow_tail(fx)
            self.assertEqual(fx.get(PART00_FLAGS) & P00_HORON_REACHED, P00_HORON_REACHED)
            self.assertEqual((fx.get(W_SRC), fx.get(W_CUR)), (0, 0))

            # In Eon Abyss after Kydrog (SavedWorld=$40): Part0Storm bit stays intact
            fx.put(GAMESTATE, 0x02)
            fx.put(STORY2, PART0_STORM_BIT | KYDROG_BIT | 0x10)
            fx.put(SAVED_WORLD, 0x40)
            fx.ram[0x8A] = 0x40
            fx.call_jsl(self._L("Weather_CarryClearIfRain"))
            self.assertEqual(fx.get(STORY2) & PART0_STORM_BIT, PART0_STORM_BIT)

            # Return to Kalyxo ($7EF3CA=$00, $8A=$2A): clears Part0Storm bit and hands over
            # seamlessly to Phase 1 music and ambient dynamic weather!
            fx.put(SAVED_WORLD, 0x00)
            fx.ram[0x8A] = 0x2A
            fx.put(W_TGT, 0x02)  # Ambient Rain target rolled post-intro
            self._run_adjust_ambience(fx, module=0x08, area=0x2A, room=0x0000, phase_bytes=PHASE1_LW_MUSIC)
            self.assertEqual(fx.get(STORY2) & PART0_STORM_BIT, 0x00, "!Story2_Part0Storm must clear post-Abyss")
            self.assertEqual(fx.get(STORY2) & KYDROG_BIT, KYDROG_BIT)
            self.assertEqual(fx.get(OVERWORLD_MUSIC_CACHE + 0x23), 0x07)
            self.assertEqual(fx.get(OVERWORLD_MUSIC_CACHE + 0x30), 0x04)
            self.assertEqual(fx.get(OVERWORLD_MUSIC_CACHE + 0x32), 0x02)
            self.assertEqual(fx.get(OVERWORLD_MUSIC_CACHE + 0x2A), 0x02)

            fx.call_jsl(self._L("Weather_CarryClearIfRain"))
            self.assertFalse(fx.cpu.c, "Ambient weather resumes post-Abyss")
            self.assertEqual((fx.get(W_SRC), fx.get(W_CUR)), (0, 2))
        finally:
            fx.close()

    # ------------------------------------------------------------------
    # 6. ABI, Register Preservation & Bank/Source Structural Contracts
    # ------------------------------------------------------------------
    def test_abi_and_bank_contracts(self) -> None:
        fx = self._new_fx()
        try:
            fx.put(GAMESTATE, 0x00)
            fx.put(STORY2, PART0_STORM_BIT)
            fx.put(PART00_FLAGS, P00_CAVE_EXITED | P00_BOAT_EXITED)
            fx.ram[0x1B] = 0x00
            fx.ram[0x8C] = 0xFF
            fx.ram[0x1D] = 0x00
            fx.ram[0x10] = 0x09
            fx.ram[0x11] = 0x00
            fx.ram[0x8A] = 0x30
            self._run_ow_tail(fx)
            self.assertEqual(fx.cpu.db, 0x02, "Weather_OverworldTail must preserve DBR=$02")
            self.assertTrue(fx.cpu.mf, "M must stay 8-bit")
            self.assertTrue(fx.cpu.xf, "X must stay 8-bit")
        finally:
            fx.close()

        storm_src = (ROOT / "Overworld" / "storm.asm").read_text(encoding="utf-8")
        self.assertIn("JML Weather_AdjustAmbience_Long", storm_src)
        sram_src = (ROOT / "Core" / "sram.asm").read_text(encoding="utf-8")
        self.assertIn("!Part00_CaveExited         = $40", sram_src)
        self.assertIn("!Part00_HoronReached       = $80", sram_src)


if __name__ == "__main__":
    unittest.main()
