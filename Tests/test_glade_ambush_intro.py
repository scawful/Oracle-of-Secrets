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
       intact), spawns 4 southern flanking Stalfos, marches Kydrog north using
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
        "org $06F864 : RTL\n"   # Sprite_OAM_AllocateDeferToPlayer
        "org $099EFC : INC.w $1FF3 : RTL\n"  # Follower_Initialize stub
        "org $1DF65D : LDY.b #$01 : RTL\n"   # Sprite_SpawnDynamically stub (overridden per-test)
        "org $08B000\n"
        "Sprite_CheckActive: SEC : RTL\n"
        "Sprite_MoveVert: RTL\n"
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

            # 3. Arrival in SW $80: Farore enters Action 6 and frees Link past Y=$01D4
            fx.ram[0x8A] = 0x80
            fx.ram[0x0D80 + slot] = 0
            fx.put(0x7EF303, 0x01)
            fx.ram[0x49] = 0x08
            fx.write_w(0x20, 0x01C8)  # inside glade
            fx.ram[0x0D00 + slot] = 0x50
            fx.ram[0x0D20 + slot] = 0x01  # Farore arrived at (108, 336)
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertEqual(fx.ram[0x0D80 + slot], 6)
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertEqual(fx.get(0x7EF303), 0x00, "Link must be free during SW $80 peace beat")
            self.assertEqual(fx.ram[0x49], 0x00)
            self.assertEqual(fx.ram[0x0D80 + slot], 7, "Farore waits peacefully for A-press")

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
            fx.write_w(0x20, 0x0160)
            fx.ram[0xF6] = 0x80  # A button pressed
            fx.call_jsl(far_main, x=slot, db=0x31)
            self.assertEqual(fx.ram[0x0EB0 + kslot], 0x01, "Farore must trigger Kydrog ambush")
            self.assertEqual(fx.ram[0x0D80 + slot], 8)
            self.assertEqual(fx.read_w(0x22), 0x0088, "Link must stand at $0088 between Farore and Impa")
            self.assertEqual(fx.read_w(0x20), 0x0150)
            self.assertEqual(fx.ram[0x1A00], 0x50)
            self.assertEqual(fx.ram[0x1A14], 0x01)
            self.assertEqual(fx.ram[0x1A28], 0x9C)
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

            # Action 9 phases 0 -> 1 -> wait -> Action 4 (MarchNorth)
            fx.call_jsl(main_fn, x=kslot, db=0x3B)
            self.assertEqual(fx.ram[0x13], 0x00)  # brief blackout start
            fx.call_jsl(main_fn, x=kslot, db=0x3B)
            self.assertEqual(fx.ram[0x0DD0 + 1], 0x00, "Animals must be cleared at swap")
            self.assertEqual(fx.ram[0x0DD0 + 2], 0x00)
            self.assertEqual(fx.ram[0x0DE0 + kslot], 0x01, "Kydrog must switch to Slot 1 (0x43) art")
            self.assertEqual(fx.ram[0x0D00 + kslot], 0xDC)
            self.assertEqual(fx.ram[0x0D20 + kslot], 0x01)  # starts at south Y=$01DC (476)
            self.assertEqual(len(spawned_slots), 4, "Must spawn 4 flanking Stalfos")
            for idx in spawned_slots:
                self.assertEqual(fx.ram[0x0E40 + idx], 0x05)
                self.assertEqual(fx.ram[0x0D10 + idx], 0x78, "Stalfos must spawn single-file at X=$78")
                self.assertTrue(fx.ram[0x0CAA + idx] & 0x80, "Stalfos SprDefl offscreen persist must be set")
                self.assertTrue(fx.ram[0x0F60 + idx] & 0x20, "Stalfos !Persist bit 5 must be set")

            fx.ram[0x0DF0 + kslot] = 0
            fx.call_jsl(main_fn, x=kslot, db=0x3B)
            self.assertEqual(fx.ram[0x13], 0x0F)
            self.assertEqual(fx.ram[0x0D80 + kslot], 4, "Enters Kydrog_MarchNorth")

            # March north cycles frames 1..3 (boss 9..11) until Y <= $0174 (south of
            # Link/Farore at $0150), then holds north-facing frame 1 (boss 9).
            # Drive the 4 Stalfos alongside Kydrog and confirm they stay X=$78 in the trees.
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

            seen_frames = set()
            end_tick = 0
            for tick in range(160):
                end_tick = tick
                fx.ram[0x1A] = tick
                fx.call_jsl(main_fn, x=kslot, db=0x3B)
                _step_stalfos()
                if fx.ram[0x0D80 + kslot] == 4:
                    seen_frames.add(fx.ram[0x0D90 + kslot])
                else:
                    break
            self.assertEqual(seen_frames, {1, 2, 3}, "March north must cycle WalkNorth frames 9/10/11")
            self.assertEqual(fx.ram[0x0D80 + kslot], 5, "Must enter ConfrontAndTalk on arrival")
            self.assertEqual(fx.ram[0x0DF0 + kslot], 60, "Must allow 60f settle before msg $21")
            self.assertEqual(fx.ram[0x0D90 + kslot], 1, "Must stop facing north at Link (boss frame 9)")
            self.assertEqual(fx.ram[0x0D00 + kslot], 0x74)
            self.assertEqual(fx.ram[0x0D20 + kslot], 0x01, "Must stop south of Link at Y=$0174")
            self.assertEqual(fx.read_w(0x011C), 0x0000, "No camera pan offset")

            # Verify KydrogBossSheet43_Draw OAM output on WalkNorth frame 2 (boss 10, 15 tiles)
            # and WalkForward/South frame 0 (boss 0, 11 tiles) uses Slot 1 (-$40 shifted $40..$73).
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
            stal_draw = self._a_labels["Call_KydrogStal_Draw"]
            saved_frame0 = fx.ram[0x0D90 + 4]
            fx.ram[0x0D90 + 4] = 2  # front pose
            fx.write_w(0x90, 0x0840)
            fx.write_w(0x92, 0x0A30)
            fx.call_jsl(stal_draw, x=4, db=0x3B)
            stal_tiles = {fx.ram[0x0840 + i * 4 + 2] for i in range(5)}
            self.assertIn(0xC0, stal_tiles)
            self.assertIn(0xC6, stal_tiles)
            fx.ram[0x0D90 + 4] = saved_frame0

            # Drive the 60f settle window; all 4 Stalfos must clear the trees and reach their posts
            for s_tick in range(1, 61):
                fx.ram[0x1A] = (end_tick + s_tick) & 0xFF
                if fx.ram[0x0DF0 + kslot] > 0:
                    fx.ram[0x0DF0 + kslot] -= 1
                _step_stalfos()
                if fx.ram[0x0DF0 + kslot] > 0:
                    fx.call_jsl(main_fn, x=kslot, db=0x3B)

            expected_posts = [
                (76, 0x0174, 4),
                (164, 0x0174, 3),
                (92, 0x0194, 5),
                (148, 0x0194, 5),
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
            fx.call_jsl(main_fn, x=kslot, db=0x3B)
            self.assertEqual(fx.get(0x7EF3CA), 0x40)
            self.assertEqual(fx.get(0x7EF300), 0x01)
            self.assertEqual(fx.get(0x7EF3C6) & 0x04, 0x04)
            self.assertEqual(fx.ram[0x10], 0x15)
            self.assertEqual(fx.ram[0xA0], 0x20)
            self.assertEqual(fx.get(0x7EF303), 0x00, "InCutScene must be clear for module $15 telepathy text")
            self.assertEqual(fx.ram[0x0FFC], 0x00)
            self.assertEqual(fx.ram[0x02B8], 0x04, "Warp arms the OW $40 module $08 reload")

            # First module $09 frame on OW $40: reload through module $08 with
            # room $20 exit data (cave-exit path), then disarm.
            tick_fn = self._a_labels["KydrogLanding_Tick"]
            fx.ram[0x10] = 0x09
            fx.ram[0x11] = 0x01  # mid-submodule: wait
            fx.call_jsl(tick_fn)
            self.assertEqual(fx.ram[0x10], 0x09)
            self.assertEqual(fx.ram[0x02B8], 0x04)
            fx.ram[0x11] = 0x00
            fx.ram[0x13] = 0x0F
            fx.ram[0xA0] = 0x00
            fx.call_jsl(tick_fn)
            self.assertEqual(fx.ram[0x10], 0x08)
            self.assertEqual(fx.ram[0x11], 0x00)
            self.assertEqual(fx.ram[0xA0], 0x20)
            self.assertEqual(fx.ram[0xA1], 0x00)
            self.assertEqual(fx.ram[0x13], 0x00)
            self.assertEqual(fx.ram[0x02B8], 0x00)
            fx.call_jsl(tick_fn)  # disarmed: no second reload
            self.assertEqual(fx.ram[0x10], 0x08)
        finally:
            fx.close()

    def test_structural_sheet_slot_contracts(self) -> None:
        kydrog_src = (ROOT / "Sprites" / "Bosses" / "kydrog.asm").read_text(encoding="utf-8")
        art_block = kydrog_src.split("KydrogAmbush_LoadStalfosArt:", 1)[1].split("}", 1)[0]
        self.assertIn("db $48, $0D", art_block)
        self.assertIn("db $50, $5C", art_block, "Must swap Slot 0 & Slot 3, leaving Slot 1 (0x43) intact")
        self.assertNotIn("db $50, $54", art_block)

        stal_block = kydrog_src.split("KydrogStal_Draw:", 1)[1].split("endif", 1)[0]
        for tile in ("$C0", "$C2", "$C4", "$C6", "$CE", "$E4"):
            self.assertIn(tile, stal_block, f"Stalfos Slot 3 (+$80) tile {tile} missing")

        boss43_block = kydrog_src.split("KydrogBossSheet43_Draw:", 1)[1].split("}", 1)[0]
        for tile in ("$47", "$49", "$59", "$4E", "$69", "$73"):
            self.assertIn(tile, boss43_block, f"Kydrog 0x43 Slot 1 (-$40) tile {tile} missing")


if __name__ == "__main__":
    unittest.main()
