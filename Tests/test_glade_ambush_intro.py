#!/usr/bin/env python3
"""Compiled 65816 (Asar + LakeSnes CPU) & structural tests for Glade Ambush & Intro Weather Arc.

Covers:
  1. Phase 1 Boat Indoor Rain SFX (Overworld/weather_system.asm at $02838C):
     - Boat rooms $00AB and $00E9 play muffled indoor rain SFX ($012D=$03,
       Weather_Current=$03) during Part 0 storm prior to boat exit.
     - Other interiors ($0104 house, caves, dungeons) and post-boat / post-Part0
       rooms enforce silence ($012D=$05, Weather_Current=$00).
  2. Post-Boat Weather Clearing without breaking Part 0 guards (Overworld/storm.asm):
     - Exiting $00E9 -> $30 in Module $08 sets !Part00_BoatExited ($7EF30F |= $20),
       strips $10 rain nibbles from LW !OverworldMusicCache, and causes
       Part0Storm_CarryClearIfStorm to clear visual/audio rain on $30/$32/$2A/$80.
     - !Story2_Part0Storm ($7EF3C6 bit 7) remains set so Boat_TravelBlocked and
       SpecialOverworldEdgeGuard keep enforcing Part 0 locks until post-Kydrog return.
     - Returning to Kalyxo after Kydrog still clears !Story2_Part0Storm cleanly.
  3. Farore $2A Handoff & SW $80 Peaceful Beat (Sprites/NPCs/farore.asm):
     - South ($32) entry does not freeze Link prematurely or push him west into trees.
     - East ($2B) approach clears signpost (20,14) via 16-bit POSY ($0AC8), then
       aligns POSX to $0518 and guides Link north through the (17,6)/(18,6) gap.
     - SW $80 arrival releases Link (InCutScene=0, $49=0, $02E4=0, $0FFC=0) while
       Farore walks to (108, 336); pressing A beside Farore cues KydrogNPC.
  4. SW $80 Peaceful Beat, Thunder Scatter, Slot 0/3 Swap & South Ambush
     (Sprites/Bosses/kydrog.asm with !ENABLE_GLADE_AMBUSH=1):
     - Prep stages Kydrog off-screen south (128, 536) with !Persist, suppresses
       Maku Tree ($9E) premature trigger, and keeps squirrels/birds calm.
     - Thunder + quake ($011C) startle critters outward; lightning blackout calls
       KydrogAmbush_LoadStalfosArt (Slot 0=$48, Slot 3=$0D; Slot 1 0x43 & Slot 2 0x55
       intact), spawns 2 southern flanking Stalfos, marches Kydrog north using
       0x43 WalkBackward frames 9-11 (-$40), pivots south to WalkForward frame 0
       for msg $21, encircles, and banishes Link cleanly to the Eon Abyss.
"""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))

from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402


def _snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def _parse_wla_symbols(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for m in re.finditer(
        r"(?m)^([0-9a-fA-F]{2}):([0-9a-fA-F]{4})\s+(\S+)$",
        sym_path.read_text(encoding="utf-8"),
    ):
        addr = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
        name = m.group(3)
        labels[name] = addr
        if name.startswith("Oracle_"):
            labels.setdefault(name[len("Oracle_"):], addr)
    return labels


def _run_asar(asm_path: Path, rom_path: Path) -> tuple[bytes, dict[str, int]]:
    proc = subprocess.run(
        [
            "asar",
            "--no-title-check",
            "--fix-checksum=off",
            "--symbols=wla",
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
    return rom_path.read_bytes(), _parse_wla_symbols(rom_path.with_suffix(".sym"))


class TraceFixture(Fixture):
    """Full 24-bit WRAM/LoROM LakeSnes CPU fixture with JSL stub interception."""

    def __init__(self, lib: C.CDLL, rom: bytes, labels: dict[str, int], stubs=None):
        super().__init__(lib, rom, labels)
        self.stubs = dict(stubs or {})
        self.calls: list[tuple[str, int, int, int]] = []

    def read(self, adr: int) -> int:
        offset = self.ram_offset(adr)
        if offset is not None:
            return self.ram[offset]
        if adr & 0x8000:
            pc = ((adr >> 16) & 0x7F) * 0x8000 + (adr & 0x7FFF)
            if pc < len(self.rom):
                return self.rom[pc]
        return 0

    def write(self, adr: int, val: int) -> None:
        offset = self.ram_offset(adr)
        if offset is not None:
            self.ram[offset] = val & 0xFF

    def read_w(self, addr: int) -> int:
        return self.read(addr) | (self.read(addr + 1) << 8)

    def write_w(self, addr: int, val: int) -> None:
        self.write(addr, val & 0xFF)
        self.write(addr + 1, (val >> 8) & 0xFF)

    def call_jsl(
        self,
        target: int,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int = 0,
        m16: bool = False,
        x16: bool = False,
        c: bool = False,
        max_steps: int = 80_000,
    ) -> int:
        cpu = self.cpu
        cpu.a = a & 0xFFFF
        cpu.x = x & (0xFFFF if x16 else 0xFF)
        cpu.y = y & (0xFFFF if x16 else 0xFF)
        cpu.db = db & 0xFF
        cpu.dp = 0
        cpu.mf = not m16
        cpu.xf = not x16
        cpu.c = c
        cpu.d = False
        self.ram[0x1F00] = 0x00
        self.ram[0x1EFF] = 0xFF
        self.ram[0x1EFE] = 0xFE
        cpu.sp = 0x1EFD
        cpu.k = (target >> 16) & 0xFF
        cpu.pc = target & 0xFFFF

        for steps in range(1, max_steps + 1):
            cur = (cpu.k << 16) | cpu.pc
            if cur == 0x00FFFF:
                return steps
            if cur in self.stubs:
                name, handler = self.stubs[cur]
                self.calls.append((name, cpu.a, cpu.x, cpu.y))
                handler(self)
                lo = self.ram[cpu.sp + 1]
                hi = self.ram[cpu.sp + 2]
                bk = self.ram[cpu.sp + 3]
                cpu.sp += 3
                ret = ((hi << 8) | lo) + 1
                cpu.k = bk
                cpu.pc = ret & 0xFFFF
                continue
            self.lib.cpu_runOpcode(self.p)
        raise RuntimeError(f"JSL ${target:06X} exceeded {max_steps} steps at ${cpu.k:02X}:{cpu.pc:04X}")


def _assemble_weather_and_storm_module(folder: Path) -> tuple[bytes, dict[str, int]]:
    folder.mkdir(parents=True, exist_ok=True)
    image = bytearray(b"\xFF" * 0x400000)

    # Pre-seed exact vanilla hook preimage bytes asserted by music_cache.asm & storm.asm
    for addr in (
        0x00F401, 0x02AE73, 0x02B117, 0x02B126, 0x02B2A1, 0x02B2AA,
        0x02B4FE, 0x02C27D, 0x02C28F, 0x0ABC80,
    ):
        struct.pack_into("<I", image, _snes_to_pc(addr), 0x7F5B00BF)
    for addr in (0x02C49A, 0x02C4AB):
        struct.pack_into("<I", image, _snes_to_pc(addr), 0x7F5B009F)
    image[_snes_to_pc(0x02C4A0):_snes_to_pc(0x02C4A0) + 3] = bytes([0xE0, 0x40, 0x00])
    image[_snes_to_pc(0x02C4B1):_snes_to_pc(0x02C4B1) + 3] = bytes([0xC0, 0x60, 0x00])
    scroll_bytes = bytes.fromhex("AFC5F37EC902B0034C27ACA511C912F0F72270FE0BE611")
    image[_snes_to_pc(0x02AC12):_snes_to_pc(0x02AC12) + len(scroll_bytes)] = scroll_bytes

    # Seed Boat_TravelBlocked deps and $07F439 stub for SpecialOverworldEdgeGuard
    kalyxo_src = (ROOT / "Overworld" / "kalyxo_boat.asm").read_text(encoding="utf-8")
    m_boat = re.search(r"(Boat_TravelBlocked:\s*\{.*?\n\})", kalyxo_src, re.S)
    assert m_boat is not None, "Boat_TravelBlocked not found in Overworld/kalyxo_boat.asm"

    rom_path = folder / "weather_storm.sfc"
    rom_path.write_bytes(image)
    asm_path = folder / "weather_storm_harness.asm"
    asm_path.write_text(
        "lorom\n"
        'incsrc "Util/macros.asm"\n'
        'incsrc "Core/ram.asm"\n'
        "namespace Oracle\n"
        "{\n"
        'incsrc "Core/link.asm"\n'
        'incsrc "Core/sram.asm"\n'
        'incsrc "Core/symbols.asm"\n'
        "!SPECIAL_OVERWORLD_NATIVE = 0\n"
        "org $07F439 : CLC : RTL\n"
        "org $02838C\n"
        "  JML Weather_UnderworldRainSFX : NOP #2\n"
        "org $6DD800\n"
        'incsrc "Overworld/weather_system.asm"\n'
        "org $34C000\n"
        'incsrc "Overworld/music_cache.asm"\n'
        'incsrc "Overworld/storm.asm"\n'
        'incsrc "Overworld/special_overworld/edge_guard.asm"\n'
        "org $358000\n"
        + m_boat.group(1)
        + "\n"
        "Call_Boat_TravelBlocked:\n"
        "  PHB : PHK : PLB : JSR Boat_TravelBlocked : PLB : RTL\n"
        "}\n"
        "namespace off\n",
        encoding="utf-8",
    )
    return _run_asar(asm_path, rom_path)


def _assemble_glade_actors_module(folder: Path) -> tuple[bytes, dict[str, int]]:
    folder.mkdir(parents=True, exist_ok=True)
    rom_path = folder / "glade_actors.sfc"
    rom_path.write_bytes(b"\xFF" * 0x400000)
    asm_path = folder / "glade_actors_harness.asm"
    asm_path.write_text(
        "lorom\n"
        'incsrc "Util/macros.asm"\n'
        "!ENABLE_GLADE_AMBUSH = 1\n"
        "!ENABLE_D8_FARORE_GRAPHICS = 0\n"
        'incsrc "Core/ram.asm"\n'
        "namespace Oracle\n"
        "{\n"
        'incsrc "Core/link.asm"\n'
        'incsrc "Core/sram.asm"\n'
        'incsrc "Core/symbols.asm"\n'
        'incsrc "Core/sprite_macros.asm"\n'
        "InCutScene = $7EF303\n"
        "Sprite_Farore = $73\n"
        "Sprite_KydrogNPC = $7B\n"
        "Sprite_MakuTree = $9E\n"
        "NewMainSprFunction = $308000\n"
        "NewSprPrepFunction = $308010\n"
        "NewSprRoutinesLong = $309000\n"
        "NewSprPrepRoutinesLong = $309400\n"
        "org $008781\n"   # Real ALTTP JumpTableLocal
        "  STY.b $03\n"
        "  PLY\n"
        "  STY.b $00\n"
        "  REP #$30\n"
        "  AND.w #$00FF\n"
        "  ASL A\n"
        "  TAY\n"
        "  PLA\n"
        "  STA.b $01\n"
        "  INY\n"
        "  LDA.b [$00], Y\n"
        "  STA.b $00\n"
        "  SEP #$30\n"
        "  LDY.b $03\n"
        "  JML.w [$0000]\n"
        "org $00E33A : RTL\n"   # Bank00 RTL
        "org $00E583 : RTS\n"   # LoadSprGfx
        "org $00FC41 : INC.w $1FF1 : RTL\n"  # Sprite_LoadGfxProperties
        "org $05E219 : INC.w $1FF2 : RTL\n"  # Sprite_ShowMessageUnconditional
        "org $06DC5C : RTL\n"   # Shadow
        "org $06E416 : RTL\n"   # Sprite_PrepOamCoord
        "org $06EA12 : RTL\n"   # Sprite_ApplySpeedTowardsPlayer
        "org $06F864 : INC.w $1FF4 : RTL\n"  # Sprite_OAM_AllocateDeferToPlayer (must stay uncalled by Kydrog43/Stalfos)
        "org $099EFC : INC.w $1FF3 : RTL\n"  # Follower_Initialize stub
        "org $1DF65D : LDY.b #$01 : RTL\n"   # Sprite_SpawnDynamically stub (overridden per-test)
        "org $08B000\n"
        "Sprite_CheckActive: SEC : RTL\n"
        "Sprite_MoveVert: RTL\n"
        "Kydrog4bpp_EnsureNpcLoaded: RTL\n"
        "Kydrog4bpp_RestorePalette: RTL\n"
        "org $318000\n"
        "Sprite_HyruleDream_Prep: RTS\n"
        "Sprite_HyruleDream_Draw: RTS\n"
        "Sprite_HyruleDream_Main: RTS\n"
        'incsrc "Sprites/NPCs/farore.asm"\n'
        "Call_Farore_Main:\n"
        "  PHB : PHK : PLB : JSR Sprite_Farore_Main : PLB : RTL\n"
        "org $3BF400\n"
        'incsrc "Sprites/Bosses/kydrog.asm"\n'
        "assert pc() <= $3C0000\n"
        "Call_Kydrog_Main:\n"
        "  PHB : PHK : PLB : JSR Sprite_Kydrog_Main : PLB : RTL\n"
        "Call_Kydrog_Draw:\n"
        "  PHB : PHK : PLB : JSR Sprite_Kydrog_Draw : PLB : RTL\n"
        "Call_KydrogStal_Main:\n"
        "  PHB : PHK : PLB : JSR KydrogStal_Main : PLB : RTL\n"
        "Call_KydrogStal_Draw:\n"
        "  PHB : PHK : PLB : JSR KydrogStal_Draw : PLB : RTL\n"
        "}\n"
        "namespace off\n",
        encoding="utf-8",
    )
    return _run_asar(asm_path, rom_path)


class GladeAmbushIntroTests(unittest.TestCase):
    _temp_dir: tempfile.TemporaryDirectory[str]
    _lib: C.CDLL
    _w_rom: bytes
    _w_labels: dict[str, int]
    _a_rom: bytes
    _a_labels: dict[str, int]

    @classmethod
    def setUpClass(cls) -> None:
        cls._temp_dir = tempfile.TemporaryDirectory(prefix="oos-glade-ambush-")
        base = Path(cls._temp_dir.name)
        cls._lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu)
        assert cls._lib is not None
        cls._w_rom, cls._w_labels = _assemble_weather_and_storm_module(base / "weather")
        cls._a_rom, cls._a_labels = _assemble_glade_actors_module(base / "actors")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._temp_dir.cleanup()

    # -----------------------------------------------------------------------
    # 1. Phase 1 Boat Indoor Rain SFX ($02838C -> Weather_UnderworldRainSFX)
    # -----------------------------------------------------------------------

    def test_boat_rooms_play_muffled_indoor_rain_sfx_and_others_stay_silent(self) -> None:
        fx = TraceFixture(self._lib, self._w_rom, self._w_labels)
        try:
            # Active Part 0 storm prior to boat exit: $00AB and $00E9 play SFX1=$03
            for room in (0x00AB, 0x00E9):
                fx.put(0x7EF3C5, 0x00)
                fx.put(0x7EF3C6, 0x90)  # Part0Storm ON
                fx.put(0x7EF30F, 0x10)  # ImpaJoined only, BoatExited OFF
                fx.write_w(0xA0, room)
                fx.write(0x012D, 0x99)
                fx.call_jsl(0x02838C)
                self.assertEqual(fx.read(0x012D), 0x03, f"Room ${room:04X} must play SFX1=$03")

            # Non-boat interiors (Link's House $0104, cave $010E, dungeon $0027):
            # SFX1 untouched, matching master's skipped vanilla write.
            for room in (0x0104, 0x010E, 0x0027, 0x0012):
                fx.put(0x7EF3C5, 0x00)
                fx.put(0x7EF3C6, 0x90)
                fx.put(0x7EF30F, 0x00)
                fx.write_w(0xA0, room)
                fx.write(0x012D, 0x99)
                fx.call_jsl(0x02838C)
                self.assertEqual(fx.read(0x012D), 0x99, f"Non-boat room ${room:04X} must not touch SFX1")

            # Post-boat exit, GameState>=2 (e.g. Song of Storms rain) or no storm:
            # SFX1 untouched even in $00AB/$00E9.
            for gs, story2, p00 in ((0x00, 0x90, 0x20), (0x02, 0x90, 0x00), (0x02, 0x10, 0x00), (0x00, 0x10, 0x00)):
                fx.put(0x7EF3C5, gs)
                fx.put(0x7EF3C6, story2)
                fx.put(0x7EF30F, p00)
                fx.write_w(0xA0, 0x00E9)
                fx.write(0x012D, 0x01)
                fx.call_jsl(0x02838C)
                self.assertEqual(fx.read(0x012D), 0x01, "Post-intro interior loads must not touch SFX1")
        finally:
            fx.close()

    def test_floor_indicator_keeps_boat_rain_and_silences_other_1f_rooms(self) -> None:
        fn = self._w_labels["Weather_FloorIndicatorSFX1"]
        fx = TraceFixture(self._lib, self._w_rom, self._w_labels)
        try:
            cases = (
                # (room, GameState, StoryProgress2, Part00Flags, expected SFX1)
                (0x00E9, 0x00, 0x90, 0x10, 0x03),  # spiral-stair entry into the cabin
                (0x00AB, 0x00, 0x90, 0x10, 0x03),
                (0x00FD, 0x00, 0x90, 0x10, 0x05),  # under-village cave stays silent
                (0x0104, 0x00, 0x90, 0x10, 0x05),
                (0x00E9, 0x00, 0x90, 0x30, 0x05),  # boat already exited
                (0x00E9, 0x00, 0x10, 0x10, 0x05),  # no Part 0 storm
            )
            for room, gs, story2, p00, want in cases:
                fx.put(0x7EF3C5, gs)
                fx.put(0x7EF3C6, story2)
                fx.put(0x7EF30F, p00)
                fx.write_w(0xA0, room)
                fx.write(0x012D, 0x99)
                fx.call_jsl(fn, x=0x1234, x16=True, db=0x0A)
                self.assertEqual(fx.read(0x012D), want, f"room ${room:04X} p00=${p00:02X} story2=${story2:02X}")
                self.assertEqual(fx.cpu.x, 0x1234, "X (16-bit) must be preserved")
                self.assertEqual(fx.cpu.db, 0x0A, "DBR must be preserved")
                self.assertTrue(fx.cpu.mf, "M must return 8-bit")
                self.assertFalse(fx.cpu.xf, "X must stay 16-bit")
        finally:
            fx.close()

    # -----------------------------------------------------------------------
    # 2. Boat-Exit Clearing Preserves Part 0 Edge & Boat Guards
    # -----------------------------------------------------------------------

    def test_boat_exit_clears_outdoor_rain_without_breaking_part0_guards(self) -> None:
        carry_fn = self._w_labels["Part0Storm_CarryClearIfStorm"]
        amb_fn = self._w_labels["Part0Storm_AdjustAmbience"]
        boat_fn = self._w_labels["Call_Boat_TravelBlocked"]
        edge_fn = self._w_labels["SpecialOverworldEdgeGuard"]
        fx = TraceFixture(self._lib, self._w_rom, self._w_labels)
        try:
            # Pre-exit Harbor $30: storm active
            for i in range(0x40):
                fx.put(0x7EC900 + i, 0x10 | (i & 0x0F))
            fx.put(0x7EF3C5, 0x00)
            fx.put(0x7EF3C6, 0x90)
            fx.put(0x7EF30F, 0x10)
            fx.put(0x7EF3CA, 0x00)
            fx.ram[0x8A] = 0x30
            fx.call_jsl(carry_fn)
            self.assertFalse(fx.cpu.c, "Storm must be ON before exiting $00E9")

            # Exit $00E9 -> $30 in Module $08 -> marks !Part00_BoatExited & strips LW $10 nibbles
            fx.ram[0x10] = 0x08
            fx.ram[0x8A] = 0x30
            fx.write_w(0xA0, 0x00E9)
            fx.call_jsl(amb_fn, m16=False, x16=True)
            self.assertEqual(fx.get(0x7EF30F) & 0x20, 0x20, "!Part00_BoatExited must be set")
            self.assertEqual(fx.get(0x7EF3C6) & 0x80, 0x80, "!Story2_Part0Storm must stay set")
            self.assertEqual(fx.get(0x7EC900 + 0x30), 0x00)
            self.assertEqual(fx.get(0x7EC900 + 0x32), 0x02)

            # Outdoor rain now cleared across $30 -> $32 -> $2A -> $80
            for area in (0x30, 0x32, 0x2A, 0x80):
                fx.ram[0x8A] = area
                fx.call_jsl(carry_fn)
                self.assertTrue(fx.cpu.c, f"Rain must be cleared on area ${area:02X} after boat exit")

            # CRITICAL: Boat_TravelBlocked and SpecialOverworldEdgeGuard MUST STILL enforce Part 0!
            fx.ram[0x1B] = 0x00
            fx.put(0x7EF3CC, 0x00)
            fx.put(0x7EF3C5, 0x02)  # even after Farore advances GameState=2!
            fx.call_jsl(boat_fn, db=0x35)
            self.assertTrue(fx.cpu.c, "Boat must stay blocked while !Story2_Part0Storm lacks KydrogEncounter")

            # Loom Beach $34 east crossing ($34 -> $35 Goron Mines) must stay refused
            fx.ram[0x8A] = 0x34
            fx.put(0x7E0700, 0x34 * 2)
            fx.call_jsl(edge_fn, y=0)
            self.assertTrue(fx.cpu.c, "East exit off $34 must remain blocked after boat exit")

            # Returning to Kalyxo after Kydrog (SavedWorld=0 + KydrogEncounter) STILL clears bit 7
            fx.put(0x7EF3C6, 0x94)
            fx.put(0x7EF3CA, 0x00)
            fx.ram[0x8A] = 0x2A
            fx.call_jsl(carry_fn)
            self.assertEqual(fx.get(0x7EF3C6), 0x14, "Post-Kydrog Kalyxo return must still clear bit 7")
        finally:
            fx.close()

    # -----------------------------------------------------------------------
    # 3. Farore $2A Handoff & SW $80 Peaceful Beat
    # -----------------------------------------------------------------------

    def test_farore_2a_approach_alignment_and_sw80_peaceful_release(self) -> None:
        far_main = self._a_labels["Call_Farore_Main"]
        fx = TraceFixture(self._lib, self._a_rom, self._a_labels)
        try:
            slot = 1
            fx.ram[0x0DD0 + slot] = 0x09
            fx.ram[0x0E20 + slot] = 0x73
            # 1. South ($32) arrival at Y=$0BE8, X=$0590 -> MUST stay free (Action 0, InCutScene=0)
            fx.ram[0x8A] = 0x2A
            fx.write_w(0x20, 0x0BE8)
            fx.write_w(0x22, 0x0590)
            fx.put(0x7EF3C5, 0x00)
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertEqual(fx.ram[0x0D80 + slot], 0)
            self.assertEqual(fx.get(0x7EF303), 0)

            # 2. East ($2B) approach at (X=$0550, Y=$0AE0) -> triggers Action 1 -> targets $0AC8 (clears signpost 20,14)
            fx.write_w(0x22, 0x0550)
            fx.write_w(0x20, 0x0AE0)
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertEqual(fx.ram[0x0D80 + slot], 1)
            self.assertEqual(fx.get(0x7EF303), 1)
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertEqual(fx.ram[0x49], 0x08, "Must walk NORTH to $0AC8 above signpost")

            # Once Y reaches $0AC8 -> Action 2 aligns X west toward $0518
            fx.write_w(0x20, 0x0AC8)
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertEqual(fx.ram[0x0D80 + slot], 2)
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertEqual(fx.ram[0x49], 0x02, "Must walk LEFT toward $0518")
            fx.write_w(0x22, 0x051A)
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertEqual(fx.ram[0x0D80 + slot], 2, "$051A is outside the +/-1 doorway window")
            fx.write_w(0x22, 0x0519)
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertEqual(fx.ram[0x0D80 + slot], 3, "$0519 is inside the doorway gap -> greeting")

            # FaroreFollowPlayer (Action 5): drifts left/right to stay aligned inside $0510..$051C
            fx.ram[0x0D80 + slot] = 5
            fx.write_w(0x22, 0x0517)
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertEqual(fx.ram[0x49], 0x01, "Too far left of (17,6) door -> nudge right")
            fx.write_w(0x22, 0x051A)
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertEqual(fx.ram[0x49], 0x02, "Too far right of (17,6) door -> nudge left")
            fx.write_w(0x22, 0x0518)
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertEqual(fx.ram[0x49], 0x08, "Centered on (17,6) -> march north")

            # Verify ProceedWithCutscene (Action 4 -> Action 5) preloads SprFrame=3, SprTimerB=8
            fx.ram[0x8A] = 0x2A
            fx.ram[0x0D80 + slot] = 4
            fx.ram[0x0DE0 + slot] = 0  # not used
            fx.ram[0x0DF0 + slot] = 0  # SprTimerA == 0
            fx.ram[0x0D90 + slot] = 0
            fx.ram[0x0E00 + slot] = 0
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertEqual(fx.ram[0x0D80 + slot], 5)
            self.assertEqual(fx.ram[0x0D90 + slot], 3, "Action 4->5 must initialize back-facing Frame 3 before Draw")
            self.assertEqual(fx.ram[0x0E00 + slot], 8)

            # 3. Arrival in SW $80: Sprite_Farore_Prep AND IntroStart.maku_area both pre-seed
            # SprFrame=3, SprTimerB=8 before Action 6's first Draw so frame 0 never flashes south.
            far_prep = self._a_labels["Sprite_Farore_Prep"]
            fx.ram[0x8A] = 0x80
            fx.ram[0x1B] = 0x00
            fx.put(0x7EF300, 0x00)
            fx.ram[0x0DD0 + slot] = 0x09
            fx.ram[0x0D90 + slot] = 0
            fx.ram[0x0E00 + slot] = 0
            fx.call_jsl(far_prep, x=slot, db=0x31)
            self.assertEqual(fx.ram[0x0D90 + slot], 3, "Sprite_Farore_Prep on SW $80 must start on Frame 3")
            self.assertEqual(fx.ram[0x0E00 + slot], 8)

            fx.ram[0x8A] = 0x80
            fx.ram[0x0D80 + slot] = 0
            fx.put(0x7EF303, 0x01)
            fx.ram[0x49] = 0x08
            fx.write_w(0x20, 0x01C8)  # inside glade
            fx.ram[0x0D90 + slot] = 0
            fx.ram[0x0E00 + slot] = 0  # SprTimerB
            fx.ram[0x0D00 + slot] = 0x40
            fx.ram[0x0D20 + slot] = 0x01  # Farore walking north (Y=$0140)
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertEqual(fx.ram[0x0D80 + slot], 6)
            self.assertEqual(fx.ram[0x0D90 + slot], 3, "IntroStart.maku_area must set Frame 3 before Action 6's first Draw")
            self.assertEqual(fx.ram[0x0E00 + slot], 8)
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertEqual(fx.ram[0x0D80 + slot], 6)
            self.assertIn(fx.ram[0x0D90 + slot], (3, 4), "Walking north in SW $80 must stay on walk-up frames 3/4")
            fx.ram[0x0D00 + slot] = 0xE8
            fx.ram[0x0D20 + slot] = 0x00  # Farore arrived at (108, 232) below Maku Tree
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertEqual(fx.get(0x7EF303), 0x00, "Link must be free during SW $80 peace beat")
            self.assertEqual(fx.ram[0x49], 0x00)
            self.assertEqual(fx.ram[0x0D90 + slot], 0, "Farore must immediately face south (Frame 0) on arrival")
            self.assertEqual(fx.ram[0x0E00 + slot], 0)
            self.assertEqual(fx.ram[0x0D80 + slot], 7, "Farore waits peacefully for A-press")

            # Also verify OW $2A Action 5 walking north starts on walk-up frame 3/4
            fx.ram[0x8A] = 0x2A
            fx.ram[0x0D80 + slot] = 5
            fx.ram[0x0D90 + slot] = 0
            fx.ram[0x0E00 + slot] = 0
            fx.write_w(0x22, 0x0518)
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertIn(fx.ram[0x0D90 + slot], (3, 4), "Walking north in OW $2A must use walk-up frames 3/4")
            fx.ram[0x8A] = 0x80
            fx.ram[0x0D80 + slot] = 7
            fx.ram[0x0D90 + slot] = 0
            fx.put(0x7EF303, 0x00)

            # 4. Talking (A-press) beside Farore cues KydrogNPC (slot 2) and stages Link + Impa
            kslot = 2
            fx.ram[0x0DD0 + kslot] = 0x09
            fx.ram[0x0E20 + kslot] = 0x7B  # Sprite_KydrogNPC
            fx.ram[0x0EB0 + kslot] = 0x00
            fx.put(0x7EF3CC, 0x01)         # Impa follower active
            fx.ram[0x02CF] = 0x07
            fx.ram[0x02D3] = 0x09
            fx.ram[0x02F9] = 0x01
            fx.write_w(0x22, 0x0078)
            fx.write_w(0x20, 0x00F4)
            fx.ram[0xF6] = 0x80  # A button pressed
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertEqual(fx.ram[0x0EB0 + kslot], 0x01, "Farore must trigger Kydrog ambush")
            self.assertEqual(fx.ram[0x0D80 + slot], 8)
            self.assertEqual(fx.read_w(0x22), 0x0084, "Link must stand at $0084 between Farore and Impa")
            self.assertEqual(fx.read_w(0x20), 0x00E8)
            self.assertEqual(fx.ram[0x1A00], 0xE8)
            self.assertEqual(fx.ram[0x1A14], 0x00)
            self.assertEqual(fx.ram[0x1A28], 0x9A)
            self.assertEqual(fx.ram[0x1A3C], 0x00)
            self.assertEqual(fx.ram[0x1A50], 0x00)
            self.assertEqual(fx.ram[0x1A64], 0x09)
            self.assertEqual(fx.ram[0x02CF], 0x00)
            self.assertEqual(fx.ram[0x02D3], 0x00)
            self.assertEqual(fx.ram[0x02F9], 0x00)
            # Link frozen via $02E4/$0FFC only; InCutScene stays 0 because the
            # $0083F8 input clamp would make message $21 impossible to close.
            self.assertEqual(fx.get(0x7EF303), 0x00)
            self.assertEqual(fx.ram[0x02E4], 0x01)
            self.assertEqual(fx.ram[0x0FFC], 0x01)

            # 5. Arrival hand-off: Link gets control on the first SW $80 frame,
            # even at the south edge and before Farore reaches the tree, and stale
            # OW $2A follower coordinates trigger Follower_Initialize ($099EFC).
            fx.ram[0x0D80 + slot] = 6
            fx.put(0x7EF303, 0x01)
            fx.ram[0x02E4] = 0x01
            fx.ram[0x0FFC] = 0x01
            fx.ram[0x49] = 0x08
            fx.ram[0x1FF3] = 0x00
            fx.put(0x7EF3CC, 0x01)
            fx.ram[0x1A3C] = 0x05  # stale OW $2A XH
            fx.ram[0x1A14] = 0x0A  # stale OW $2A YH
            fx.ram[0x02F9] = 0x01  # FLWNODRAW set
            fx.write_w(0x20, 0x01F0)  # south edge of SW $80
            fx.ram[0x0D00 + slot] = 0xE0
            fx.ram[0x0D20 + slot] = 0x01  # Farore still walking (Y=$01E0)
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertEqual(fx.ram[0x0D80 + slot], 6, "Farore keeps walking to the tree")
            self.assertEqual(fx.get(0x7EF303), 0x00)
            self.assertEqual(fx.ram[0x49], 0x00)
            self.assertEqual(fx.ram[0x02E4], 0x00)
            self.assertEqual(fx.ram[0x0FFC], 0x00)
            self.assertEqual(fx.ram[0x1FF3], 0x01, "Stale OW $2A follower coords must sync via Follower_Initialize")
            self.assertEqual(fx.ram[0x02F9], 0x00, "FLWNODRAW must clear after SW $80 follower sync")

            # Once synced inside SW $80 bounds, next frame must not re-run Follower_Initialize
            fx.ram[0x1A3C] = 0x00
            fx.ram[0x1A14] = 0x01
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertEqual(fx.ram[0x1FF3], 0x01, "Follower_Initialize must not re-fire once synced on SW $80")
        finally:
            fx.close()

    # -----------------------------------------------------------------------
    # 4. Kydrog SW $80 Ambush Choreography & Art Slot Integrity
    # -----------------------------------------------------------------------

    def test_kydrog_peace_scatter_slot0_slot3_swap_south_march_and_warp(self) -> None:
        prep_fn = self._a_labels["Sprite_Kydrog_Prep"]
        main_fn = self._a_labels["Call_Kydrog_Main"]
        spawn_stub = 0x1DF65D
        spawned_slots: list[int] = []

        def fake_spawn(f: TraceFixture) -> None:
            idx = 4 + len(spawned_slots)
            spawned_slots.append(idx)
            f.ram[0x0DD0 + idx] = 0x09
            f.ram[0x0E20 + idx] = 0x7B
            f.cpu.y = idx

        fx = TraceFixture(
            self._lib,
            self._a_rom,
            self._a_labels,
            stubs={spawn_stub: ("Sprite_SpawnDynamically", fake_spawn)},
        )
        try:
            kslot = 0
            # Seed critters ($59 bird, $5A squirrel) and Maku Tree ($9E) in SW $80
            fx.ram[0x8A] = 0x80
            fx.ram[0x0DD0 + 1] = 0x09
            fx.ram[0x0E20 + 1] = 0x59
            fx.ram[0x0D10 + 1] = 0x50
            fx.ram[0x0D30 + 1] = 0x01
            fx.ram[0x0DD0 + 2] = 0x09
            fx.ram[0x0E20 + 2] = 0x5A
            fx.ram[0x0D10 + 2] = 0x90
            fx.ram[0x0D30 + 2] = 0x01
            fx.ram[0x0DD0 + 3] = 0x09
            fx.ram[0x0E20 + 3] = 0x9E
            fx.ram[0x0D10 + 3] = 0x60
            fx.ram[0x0D30 + 3] = 0x00

            fx.ram[0x0DD0 + kslot] = 0x09
            fx.ram[0x0E20 + kslot] = 0x7B
            fx.call_jsl(prep_fn, x=kslot)

            # Kydrog staged off-screen south, hidden, !Persist set, Maku Tree suppressed
            self.assertEqual(fx.ram[0x0DE0 + kslot], 0x00)  # SprMiscC = 0 (hidden)
            self.assertEqual(fx.ram[0x0D10 + kslot], 0x80)  # X = 128
            self.assertEqual(fx.ram[0x0D00 + kslot], 0x18)
            self.assertEqual(fx.ram[0x0D20 + kslot], 0x02)  # Y = $0218 (536)
            self.assertTrue(fx.ram[0x0F60 + kslot] & 0x20, "!Persist bit 5 must stay active offscreen")
            self.assertEqual(fx.ram[0x0D30 + 3], 0x0F, "Maku Tree ($9E) must be pushed off trigger range")

            # Peace tick keeps critters alive & calm
            fx.call_jsl(main_fn, x=kslot, db=0x3B)
            self.assertEqual(fx.ram[0x0D80 + kslot], 0)
            self.assertEqual(fx.ram[0x0DD0 + 1], 0x09)
            self.assertEqual(fx.ram[0x0DD0 + 2], 0x09)

            # Cue ambush (SprMiscE=1) -> thunder + quake + critters flee outward
            fx.ram[0x0EB0 + kslot] = 0x01
            fx.call_jsl(main_fn, x=kslot, db=0x3B)
            self.assertEqual(fx.ram[0x0D80 + kslot], 8)
            self.assertEqual(fx.ram[0x0DF0 + kslot], 36)
            self.assertEqual(fx.ram[0x012E], 0x2E)  # thunder boom
            self.assertNotEqual(fx.ram[0x0D50 + 1], 0x00)
            self.assertNotEqual(fx.ram[0x0D50 + 2], 0x00)

            # End scatter timer -> enters Action 9 lightning blackout & sheet swap
            fx.ram[0x0DF0 + kslot] = 0
            fx.call_jsl(main_fn, x=kslot, db=0x3B)
            self.assertEqual(fx.ram[0x0D80 + kslot], 9)

            # Action 9 phases 0 -> 1 -> wait -> Action 10 (PanDownToSouth) -> Action 4 (MarchNorth)
            # Pre-seed overworld sprite proximity cache ($7FDF80) with off-screen bird ($5A=$59+1)
            # and squirrel ($5B=$5A+1) entries that would otherwise re-spawn during pan-down.
            fx.put(0x7FDF80 + 0x01A2, 0x5A)
            fx.put(0x7FDF80 + 0x01A4, 0x5B)
            fx.put(0x7FDF80 + 0x00D7, 0x9F)  # non-critter (Maku $9E+1) stays untouched
            fx.call_jsl(main_fn, x=kslot, db=0x3B)
            self.assertEqual(fx.ram[0x13], 0x00)  # brief blackout start
            fx.call_jsl(main_fn, x=kslot, db=0x3B)
            self.assertEqual(fx.ram[0x0DD0 + 1], 0x00, "Animals must be cleared at swap")
            self.assertEqual(fx.ram[0x0DD0 + 2], 0x00)
            self.assertEqual(fx.get(0x7FDF80 + 0x01A2), 0x00, "Bird spawn entry must be scrubbed")
            self.assertEqual(fx.get(0x7FDF80 + 0x01A4), 0x00, "Squirrel spawn entry must be scrubbed")
            self.assertEqual(fx.get(0x7FDF80 + 0x00D7), 0x9F, "Non-animal spawn entry must stay intact")
            self.assertEqual(fx.ram[0x0DE0 + kslot], 0x01, "Kydrog must switch to Slot 1 (0x43) art")
            self.assertEqual(fx.ram[0x0D10 + kslot], 0x7C)
            self.assertEqual(fx.ram[0x0D00 + kslot], 0xEC)
            self.assertEqual(fx.ram[0x0D20 + kslot], 0x01)  # starts at south Y=$01EC (492)
            self.assertEqual(len(spawned_slots), 2, "Must spawn 2 flanking Stalfos")
            for idx in spawned_slots:
                self.assertEqual(fx.ram[0x0E40 + idx], 0x85)
                self.assertEqual(fx.ram[0x0D10 + idx], 0x78, "Stalfos must spawn single-file at X=$78")
                self.assertTrue(fx.ram[0x0CAA + idx] & 0x80, "Stalfos SprDefl offscreen persist must be set")
                self.assertTrue(fx.ram[0x0F60 + idx] & 0x20, "Stalfos !Persist bit 5 must be set")

            fx.ram[0x0DF0 + kslot] = 0
            fx.call_jsl(main_fn, x=kslot, db=0x3B)
            self.assertEqual(fx.ram[0x13], 0x0F)
            self.assertEqual(fx.ram[0x0D80 + kslot], 10, "Enters Kydrog_PanDownToSouth")
            self.assertEqual(fx.ram[0x02B9], 0x90, "Must set GladeCameraTargetY = $90 ($0120)")

            stal_main = self._a_labels["Call_KydrogStal_Main"]

            def _step_stalfos() -> None:
                for idx in spawned_slots:
                    fx.call_jsl(stal_main, x=idx, db=0x3B)
                    sy = fx.ram[0x0D00 + idx] | (fx.ram[0x0D20 + idx] << 8)
                    if sy >= 0x01A8:
                        self.assertEqual(
                            fx.ram[0x0D10 + idx],
                            0x78,
                            f"Stalfos {idx} wandered off X=$78 inside trees at Y=${sy:04X}",
                        )

            # While Action 10 holds for camera pan ($E8 < $011E), Stalfos wait at south mouth
            fx.write_w(0xE8, 0x0080)
            fx.ram[0x0DF0 + kslot] = 60
            fx.call_jsl(main_fn, x=kslot, db=0x3B)
            _step_stalfos()
            self.assertEqual(fx.ram[0x0D80 + kslot], 10)
            self.assertEqual(fx.ram[0x0D00 + spawned_slots[0]], 0x00)
            self.assertEqual(fx.ram[0x0D20 + spawned_slots[0]], 0x02)

            # Camera reaches $0120 -> transitions to Action 4 (Kydrog_MarchNorth)
            fx.write_w(0xE8, 0x0120)
            fx.call_jsl(main_fn, x=kslot, db=0x3B)
            self.assertEqual(fx.ram[0x0D80 + kslot], 4, "Enters Kydrog_MarchNorth once camera panned south")

            # March north cycles frames 1..3 (boss 9..11) until Y <= $0110 (south of
            # Link/Farore/Impa at $00E8), driving GladeCameraTargetY $90 -> $38 ($0070).
            seen_frames = set()
            seen_targets = []
            end_tick = 0
            for tick in range(220):
                end_tick = tick
                fx.ram[0x1A] = tick
                fx.call_jsl(main_fn, x=kslot, db=0x3B)
                _step_stalfos()
                if fx.ram[0x0D80 + kslot] == 4:
                    seen_frames.add(fx.ram[0x0D90 + kslot])
                    seen_targets.append(fx.ram[0x02B9])
                else:
                    break
            self.assertEqual(seen_frames, {1, 2, 3}, "March north must cycle WalkNorth frames 9/10/11")
            self.assertEqual(seen_targets[0], 0x90, "Must hold south camera while Stalfos emerge")
            self.assertLess(seen_targets[-1], 0x90, "Must pan camera north alongside Kydrog")
            self.assertEqual(fx.ram[0x0D80 + kslot], 5, "Must enter ConfrontAndTalk on arrival")
            self.assertEqual(fx.ram[0x02B9], 0x38, "Must ease camera to $0070 Maku Tree framing")
            self.assertEqual(fx.ram[0x0DF0 + kslot], 60, "Must allow 60f settle before msg $21")
            self.assertEqual(fx.ram[0x0D90 + kslot], 1, "Must stop facing north at Link (boss frame 9)")
            self.assertEqual(fx.ram[0x0D00 + kslot], 0x10)
            self.assertEqual(fx.ram[0x0D20 + kslot], 0x01, "Must stop south of Link at Y=$0110")
            self.assertEqual(fx.read_w(0x011C), 0x0000, "No quake pan offset")

            # Verify KydrogBossSheet43_Draw OAM output on WalkNorth frame 2 (boss 10, 15 tiles)
            # and WalkForward/South frame 0 (boss 0, 11 tiles) uses Slot 1 (-$40 shifted $40..$73)
            # without calling Sprite_OAM_AllocateDeferToPlayer (avoids 48 B Region C overflow).
            fx.ram[0x1FF4] = 0
            draw_fn = self._a_labels["Call_Kydrog_Draw"]
            for frame, expected_count, expected_first_tile in ((2, 15, 0x49), (0, 11, 0x47)):
                fx.ram[0x0D90 + kslot] = frame
                fx.ram[0x0DE0 + kslot] = 1
                fx.write_w(0x90, 0x0800)
                fx.write_w(0x92, 0x0A20)
                fx.write_w(0x00, 0x0080)
                fx.write_w(0x02, 0x0070)
                for z in range(16 * 4):
                    fx.ram[0x0800 + z] = 0xFF
                fx.call_jsl(draw_fn, x=kslot, db=0x3B)
                self.assertEqual(fx.ram[0x0800 + 2], expected_first_tile)
                self.assertEqual(fx.ram[0x0800 + (expected_count - 1) * 4 + 3] & 0x0F, 0x09)
                self.assertEqual(fx.ram[0x0800 + expected_count * 4 + 2], 0xFF)
            fx.ram[0x0D90 + kslot] = 1

            # Verify KydrogStal_Draw OAM output uses Slot 3 (+$80 shifted $C0..$E4)
            # without calling Sprite_OAM_AllocateDeferToPlayer.
            stal_draw = self._a_labels["Call_KydrogStal_Draw"]
            saved_frame0 = fx.ram[0x0D90 + 4]
            fx.ram[0x0D90 + 4] = 2  # front pose
            fx.write_w(0x90, 0x0840)
            fx.write_w(0x92, 0x0A30)
            fx.call_jsl(stal_draw, x=4, db=0x3B)
            stal_tiles = {fx.ram[0x0840 + i * 4 + 2] for i in range(5)}
            self.assertIn(0xC0, stal_tiles)
            self.assertIn(0xC6, stal_tiles)
            self.assertEqual(fx.ram[0x1FF4], 0, "Kydrog43 & Stalfos draws must not allocate Region C/B OAM")
            fx.ram[0x0D90 + 4] = saved_frame0

            # Drive the 60f settle window; both Stalfos must clear the trees and reach their posts
            for s_tick in range(1, 61):
                fx.ram[0x1A] = (end_tick + s_tick) & 0xFF
                if fx.ram[0x0DF0 + kslot] > 0:
                    fx.ram[0x0DF0 + kslot] -= 1
                _step_stalfos()
                if fx.ram[0x0DF0 + kslot] > 0:
                    fx.call_jsl(main_fn, x=kslot, db=0x3B)

            expected_posts = [
                (88, 0x0114, 4),
                (152, 0x0114, 3),
            ]
            for idx, (gx, gy, gpose) in zip(spawned_slots, expected_posts):
                actual_x = fx.ram[0x0D10 + idx]
                actual_y = fx.ram[0x0D00 + idx] | (fx.ram[0x0D20 + idx] << 8)
                self.assertEqual((actual_x, actual_y), (gx, gy), f"Stalfos {idx} missed post")
                self.assertEqual(fx.ram[0x0D90 + idx], gpose, f"Stalfos {idx} wrong guard pose")

            # Confront -> msg $21 -> Encircle -> Mosaic -> WarpPlayerAway -> Abyss $40
            self.assertEqual(fx.get(0x7EF303), 0x01, "March keeps InCutScene set")
            self.assertEqual(fx.ram[0x0DF0 + kslot], 0)
            fx.call_jsl(main_fn, x=kslot, db=0x3B)
            self.assertEqual(fx.ram[0x1FF2], 1, "Message $21 must fire")
            self.assertEqual(fx.ram[0x02B9], 0x00, "GladeCameraTargetY must clear at msg $21")
            self.assertEqual(fx.get(0x7EF303), 0x00, "InCutScene must be clear so the text box can close")
            self.assertEqual(fx.ram[0x02E4], 0x01, "Link stays frozen during msg $21")
            self.assertEqual(fx.ram[0x0D90 + kslot], 1, "Kydrog keeps facing north at Link")
            self.assertEqual(fx.ram[0x0D80 + kslot], 6)

            fx.ram[0x10] = 0x0E  # text box still open: wait
            fx.ram[0x0DF0 + kslot] = 0
            fx.call_jsl(main_fn, x=kslot, db=0x3B)
            self.assertEqual(fx.ram[0x0D80 + kslot], 6)
            fx.ram[0x10] = 0x09
            fx.call_jsl(main_fn, x=kslot, db=0x3B)
            self.assertEqual(fx.ram[0x0D80 + kslot], 7)
            self.assertEqual(fx.get(0x7EF303), 0x01, "Action 6 re-locks InCutScene after the text closes")

            for step in range(40):
                fx.ram[0x1A] = step * 2
                fx.call_jsl(main_fn, x=kslot, db=0x3B)
                if fx.ram[0x0D80 + kslot] == 3:
                    break
            self.assertEqual(fx.ram[0x0D80 + kslot], 3)
            fx.ram[0x1D] = 0x01
            fx.ram[0x9A] = 0x72
            fx.ram[0x95] = 0xF3
            fx.write_w(0x011C, 0xFFFE)
            fx.call_jsl(main_fn, x=kslot, db=0x3B)
            self.assertEqual(fx.get(0x7EF3CA), 0x40)
            self.assertEqual(fx.get(0x7EF300), 0x01)
            self.assertEqual(fx.get(0x7EF3C6) & 0x04, 0x04)
            self.assertEqual(fx.ram[0x10], 0x15)
            self.assertEqual(fx.ram[0xA0], 0x20)
            self.assertEqual(fx.get(0x7EF303), 0x00, "InCutScene must be clear for module $15 telepathy text")
            self.assertEqual(fx.ram[0x0FFC], 0x00)
            self.assertEqual(fx.ram[0x1D], 0x00, "Warp clears SW $80 subscreen flag before Module $15")
            self.assertEqual(fx.ram[0x9A], 0x00, "Warp clears SW $80 CGADSUB flag before Module $15")
            self.assertEqual(fx.ram[0x95], 0x00, "Warp clears mosaic register")
            self.assertEqual(fx.read_w(0x011C), 0x0000, "Warp clears quake offset")
            self.assertEqual(fx.ram[0x02B8], 0x00, "Warp relies on clean Module $15 without AbyssLanding_Reload")

            # Landing on OW $40 in Module $09 leaves AbyssLanding idle and Module $09 untouched
            tick_fn = self._a_labels["KydrogLanding_Tick"]
            fx.ram[0x10] = 0x09
            fx.ram[0x11] = 0x00
            fx.ram[0x13] = 0x0F
            fx.call_jsl(tick_fn)
            self.assertEqual(fx.ram[0x10], 0x09)
            self.assertEqual(fx.ram[0x13], 0x0F)
            self.assertEqual(fx.ram[0x02B8], 0x00)
        finally:
            fx.close()

    def test_structural_sheet_slot_contracts(self) -> None:
        kydrog_src = (ROOT / "Sprites" / "Bosses" / "kydrog.asm").read_text(encoding="utf-8")
        farore_src = (ROOT / "Sprites" / "NPCs" / "farore.asm").read_text(encoding="utf-8")
        ts_src = (ROOT / "Overworld" / "time_system.asm").read_text(encoding="utf-8")
        arb_src = (ROOT / "Core" / "nmi_arbiter.asm").read_text(encoding="utf-8")

        art_block = kydrog_src.split("KydrogAmbush_LoadStalfosArt:", 1)[1].split("}", 1)[0]
        self.assertIn("db $48, $0D", art_block)
        self.assertIn("db $50, $5C", art_block, "Must swap Slot 0 & Slot 3, leaving Slot 1 (0x43) intact")
        self.assertNotIn("db $50, $54", art_block)

        stal_block = kydrog_src.split("KydrogStal_Draw:", 1)[1].split("endif", 1)[0]
        self.assertNotIn("Sprite_OAM_AllocateDeferToPlayer", stal_block)
        for tile in ("$C0", "$C2", "$C4", "$C6", "$CE", "$E4"):
            self.assertIn(tile, stal_block, f"Stalfos Slot 3 (+$80) tile {tile} missing")

        boss43_block = kydrog_src.split("KydrogBossSheet43_Draw:", 1)[1].split("}", 1)[0]
        self.assertNotIn("Sprite_OAM_AllocateDeferToPlayer", boss43_block)
        for tile in ("$47", "$49", "$59", "$4E", "$69", "$73"):
            self.assertIn(tile, boss43_block, f"Kydrog 0x43 Slot 1 (-$40) tile {tile} missing")

        spawn_block = kydrog_src.split("KydrogAmbush_SpawnStalfos:", 1)[1].split("}", 1)[0]
        self.assertIn(".goal_x     db  88, 152", spawn_block)
        self.assertIn(".start_y_lo db $00, $1C", spawn_block)
        swap_block = kydrog_src.split("Kydrog_AmbushLightningSwap:", 1)[1].split("}", 1)[0]
        self.assertIn("CMP.b #$02", swap_block)

        # Farore walk-up frames: %StartOnFrame(3) before walk-up loops + Frame 3 head ($8A) in front of body ($8C)
        follow_2a = farore_src.split("Farore_FollowNorthToGlade_Long:", 1)[1].split("}", 1)[0]
        self.assertLess(follow_2a.index("%StartOnFrame(3)"), follow_2a.index("%PlayAnimation(3, 4, 8)"))
        follow_80 = farore_src.split("Farore_SW80_FollowPlayer_Long:", 1)[1].split("}", 1)[0]
        self.assertLess(follow_80.index("%StartOnFrame(3)"), follow_80.index("%PlayAnimation(3, 4, 8)"))
        draw_far = farore_src.split("Sprite_Farore_Draw:", 1)[1]
        y_off_tbl = draw_far.rsplit(".y_offsets", 1)[1].split(".properties", 1)[0]
        self.assertIn("dw 4, -8", y_off_tbl)
        self.assertIn("db $8C, $8A", y_off_tbl)

        hud_block = ts_src.split("HUD_NMIUpload:", 1)[1].split("HudChrContext", 1)[0]
        self.assertIn("CMP.b #$15 : BEQ .skip_extra", hud_block)
        self.assertIn("LDA.b $17 : CMP.b #$0C : BCC .not_overlay", hud_block)
        self.assertIn("4096, 4096, 4096, 4096", arb_src)
        self.assertIn("BCS +", arb_src.split("VBlank_BudgetRem&$FFFF", 2)[1])

    def test_glade_ambush_tick_camera_pan(self) -> None:
        pan_fn = self._a_labels["GladeAmbush_TickCameraPan_Long"]
        self.assertLessEqual(pan_fn, 0x6DE000, "GladeAmbush_TickCameraPan_Long must stay below $6DE000")
        fx = TraceFixture(self._lib, self._a_rom, self._a_labels)
        try:
            # 1. Idle (GladeCameraTargetY == 0): leaves $E8 and $0416 untouched
            fx.ram[0x10] = 0x09
            fx.ram[0x11] = 0x00
            fx.ram[0x8A] = 0x80
            fx.ram[0x8C] = 0x9D
            fx.write_w(0x0600, 0x0000)
            fx.write_w(0x0602, 0x0120)
            fx.write_w(0xE8, 0x0070)
            fx.write_w(0x061A, 0x00F4)
            fx.write_w(0x0618, 0x00F6)
            fx.write_w(0x0416, 0x0000)
            fx.ram[0x02B9] = 0x00
            fx.call_jsl(pan_fn, db=0x02)
            self.assertEqual(fx.read_w(0xE8), 0x0070)
            self.assertEqual(fx.read_w(0x0416), 0x0000)

            # 2. Pan south to $0120 ($02B9 = $90): steps 2 px/f, triggers $0416 |= $0004 every 16 px
            fx.ram[0x02B9] = 0x90
            fx.write_w(0x0624, 0xFFFD)  # -3 (pre-existing north offset from walking north)
            fx.write_w(0x0626, 0x0003)  # +3
            south_stripes = 0
            for _ in range(100):
                fx.write_w(0x0416, 0x0000)
                fx.call_jsl(pan_fn, db=0x02)
                if fx.read_w(0x0416) & 0x0004:
                    south_stripes += 1
                self.assertEqual(fx.read_w(0x0416) & 0x0008, 0, "North bit must stay clear while panning south")
                if fx.read_w(0xE8) == 0x0120:
                    break
            self.assertEqual(fx.read_w(0xE8), 0x0120)
            self.assertGreaterEqual(south_stripes, 10)
            # Re-running at target must keep $E8 clamped at $0120 with no extra stripes
            fx.write_w(0x0416, 0x0000)
            fx.call_jsl(pan_fn, db=0x02)
            self.assertEqual(fx.read_w(0xE8), 0x0120)
            self.assertEqual(fx.read_w(0x0416), 0x0000)

            # 3. Reverse pan back north to $0070 ($02B9 = $38): negative $0624 must NOT trigger spurious north stripe
            fx.ram[0x02B9] = 0x38
            fx.write_w(0x0624, 0xFFFB)  # -5 after south pan
            fx.write_w(0x0626, 0x0005)  # +5
            fx.write_w(0x0416, 0x0000)
            fx.call_jsl(pan_fn, db=0x02)
            self.assertEqual(fx.read_w(0xE8), 0x011E)
            self.assertEqual(fx.read_w(0x0416), 0x0000, "Signed BMI must not misfire stripe when $0624 < 0")
            north_stripes = 0
            for _ in range(100):
                fx.write_w(0x0416, 0x0000)
                fx.call_jsl(pan_fn, db=0x02)
                if fx.read_w(0x0416) & 0x0008:
                    north_stripes += 1
                self.assertEqual(fx.read_w(0x0416) & 0x0004, 0)
                if fx.read_w(0xE8) == 0x0070:
                    break
            self.assertEqual(fx.read_w(0xE8), 0x0070)
            self.assertGreaterEqual(north_stripes, 10)

            # 4. Area guard: leaving SW $80 clears GladeCameraTargetY immediately
            fx.ram[0x8A] = 0x2A
            fx.ram[0x02B9] = 0x90
            fx.call_jsl(pan_fn, db=0x02)
            self.assertEqual(fx.ram[0x02B9], 0x00)
            self.assertEqual(fx.read_w(0xE8), 0x0070)
        finally:
            fx.close()

    def test_mirror_warp_nmi_budget_clamp_and_hud_skip(self) -> None:
        ts_src = (ROOT / "Overworld" / "time_system.asm").read_text(encoding="utf-8")
        hud_start = ts_src.index("HUD_NMIUpload:")
        hud_end = ts_src.index("if defined(\"ENABLE_HORSE_FORM\")", ts_src.index("HUD_StripAndMoonTiles:"))
        hud_slice = ts_src[hud_start:hud_end]

        nmi_dir = Path(self._temp_dir.name) / "nmi_warp"
        nmi_dir.mkdir(parents=True, exist_ok=True)
        image = bytearray(b"\xFF" * 0x400000)
        image[_snes_to_pc(0x0089E0):_snes_to_pc(0x0089E7)] = bytes([0xC2, 0x10, 0xA9, 0x80, 0x8D, 0x15, 0x21])
        image[_snes_to_pc(0x00FA06):_snes_to_pc(0x00FA0B)] = bytes([0x64, 0x16, 0x9C, 0x10, 0x07])
        rom_path = nmi_dir / "nmi_warp.sfc"
        rom_path.write_bytes(image)
        asm_path = nmi_dir / "nmi_warp.asm"
        asm_path.write_text(
            "lorom\n"
            'incsrc "Util/macros.asm"\n'
            "!DISABLE_ITEMS = 1\n"
            "!DISABLE_MENU = 1\n"
            "!ENABLE_HORSE_FORM = 0\n"
            "!NMI_ARBITER_DEFINED = 1\n"
            "!SKY_LOOMI_NMI_UPLOAD = 0\n"
            'incsrc "Core/structs.asm"\n'
            'incsrc "Core/sram.asm"\n'
            'incsrc "Core/symbols.asm"\n'
            "InCutScene = $7EF303\n"
            'incsrc "Core/nmi_arbiter.asm"\n'
            "org $348000\n"
            f"{hud_slice}\n"
            "assert pc() <= $34C000\n",
            encoding="utf-8",
        )
        nmi_rom, nmi_labels = _run_asar(asm_path, rom_path)

        # Trap DMAs ($420B writes) cleanly inside a minimal TraceFixture wrapper
        dma_sizes: list[int] = []

        class DmaFixture(TraceFixture):
            def __init__(self, *a, **kw):
                self._sz = 0
                super().__init__(*a, **kw)

            def write(self, adr: int, val: int) -> None:
                lo = adr & 0xFFFF
                if lo == 0x4305:
                    self._sz = (self._sz & 0xFF00) | (val & 0xFF)
                elif lo == 0x4306:
                    self._sz = (self._sz & 0x00FF) | ((val & 0xFF) << 8)
                elif lo == 0x420B and (val & 1):
                    dma_sizes.append(self._sz)
                super().write(adr, val)

        fx = DmaFixture(self._lib, nmi_rom, nmi_labels)
        try:
            begin_vb = nmi_labels["NmiArbiter_BeginVBlank"]
            hud_nmi = nmi_labels["HUD_NMIUpload"]

            # 1. NmiArbiter_BeginVBlank with $17=$0C (4,096 B MirrorWarp): VBlank_BudgetRem clamps to 0 (not $Fxxx)
            fx.ram[0x0710] = 0x0C
            fx.ram[0x17] = 0x0C
            fx.ram[0x16] = 0x01
            fx.call_jsl(begin_vb, db=0x00)
            self.assertEqual(fx.read_w(0x0236), 0x0000, "VBlank_BudgetRem must clamp to 0 on MirrorWarp overflow")
            self.assertGreaterEqual(fx.read_w(0x0234), 4096)

            # 2. HUD_NMIUpload on $10=$15 (Module 15) emits only top rows 0-4 DMA (skips bottom row-26 + CHR DMAs)
            dma_sizes.clear()
            fx.ram[0x10] = 0x15
            fx.ram[0x17] = 0x00
            fx.put(0x7EC87A, 0x03)
            fx.put(0x7EC9D7, 0x01)
            fx.call_jsl(hud_nmi, db=0x00, x16=True)
            self.assertEqual(len(dma_sizes), 1, "Module $15 HUD_NMIUpload must skip extra row-26 & CHR DMAs")
            self.assertEqual(fx.get(0x7EC87A), 0x00)

            # 3. HUD_NMIUpload on $10=$09, $17=$0D also skips extra DMAs cleanly
            dma_sizes.clear()
            fx.ram[0x10] = 0x09
            fx.ram[0x17] = 0x0D
            fx.put(0x7EC87A, 0x03)
            fx.call_jsl(hud_nmi, db=0x00, x16=True)
            self.assertEqual(len(dma_sizes), 1, "$17 >= $0C HUD_NMIUpload must skip extra row-26 & CHR DMAs")
            self.assertEqual(fx.get(0x7EC87A), 0x00)

            # 4. Normal Module $09 ($17=$00) reloads A=$10 cleanly for HudChrContext & runs full HUD DMAs
            dma_sizes.clear()
            fx.ram[0x10] = 0x09
            fx.ram[0x17] = 0x00
            fx.ram[0x11] = 0x00
            fx.put(0x7EC73A, 0x6F)
            fx.put(0x7EC87A, 0x00)
            fx.put(0x7EC87B, 0x09)
            fx.put(0x7EE000, 12)
            fx.call_jsl(hud_nmi, db=0x00, x16=True)
            self.assertEqual(len(dma_sizes), 5, "Normal OW $09 frame must still upload all 5 HUD DMAs")
        finally:
            fx.close()


if __name__ == "__main__":
    unittest.main()
