#!/usr/bin/env python3
"""Compiled 65816 (LakeSNES) unit tests for Wave 2 Finale Lane B:
  - Flag-driven Kalyxo/Wayward Moblin Siege spawner & peacetime despawn (pig_moblin.asm)
  - Old Maku fallen / dying-breath 8-Essence Maku Seed (Q5 Opt A) & Reborn Maku peacetime (maku_tree.asm)
  - OW $5A Girl Maku safety invariant across all endgame/peacetime flags
  - Impa=Zelda reveal, 4BPP sheet/palette swap reusing DreamMemory_ZeldaGfx/Pal, and post-reveal hints (impa.asm, impa_hints.asm)
"""
from __future__ import annotations

import ctypes as C
import os
from pathlib import Path
import re
import sys
import unittest

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu  # noqa: E402

ROM_PATH = Path(os.environ.get("OOS_TEST_ROM") or (ROOT / "Roms/oos168x.sfc"))
SYM_PATH = Path(os.environ.get("OOS_TEST_SYM") or (ROOT / "Roms/oos168x.sym"))

# SRAM WRAM mirrors
CRYSTALS = 0x7EF37A
SAVED_WORLD = 0x7EF3CA
FOLLOWER_ID = 0x7EF3CC
MAKU_QUEST = 0x7EF3D4
OOSPROG = 0x7EF3D6
OOSPROG2 = 0x7EF3C6

MAKU_MET = 0x01
MAKU_HAS_SEED = 0x02
MAKU_GAME_CLEARED = 0x04
MAKU_SIEGE_ACTIVE = 0x08
MAKU_OLD_MAKU_DEAD = 0x10
MAKU_ZELDA_REVEALED = 0x20

# Sprite arrays ($7E0xxx)
SPR_Y, SPR_X, SPR_YH, SPR_XH = 0x0D00, 0x0D10, 0x0D20, 0x0D30
SPR_ACTION, SPR_STATE = 0x0D80, 0x0DD0
SPR_TYPE, SPR_SUBTYPE, SPR_HEALTH = 0x0E20, 0x0E30, 0x0E50
SPR_NBR_OAM, SPR_MISCD, SPR_MISCE, SPR_FLOOR = 0x0E40, 0x0E90, 0x0EB0, 0x0F20
SPR_BUMP = 0x0CD2

PALB_SPR4A = 0x7EC480
PAL_SPR4A = 0x7EC680
SPR_BUF_SLOT3 = 0x7F1800

MOB_VRAM_STATE = 0x7F57FC
MOB_LAST_AREA = 0x7F57FD
MOB_LAST_IND = 0x7F57FE

IMPA_HINT_FLAGS = 0x7FF340
IMPA_HINT_VALID = 0x7FF341


def lorom_pc(snes: int) -> int:
    return ((snes >> 16) & 0x7F) * 0x8000 + (snes & 0x7FFF)


def parse_sym(path: Path) -> dict[str, int]:
    out: dict[str, int] = {}
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+([A-Za-z0-9_.:]+)$", line.strip())
        if m:
            addr = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
            name = m.group(3)
            out[name] = addr
            if name.startswith("Oracle_"):
                out[name[len("Oracle_"):]] = addr
    return out


class Compiled65816Harness:
    def __init__(self, lib, rom: bytes, syms: dict[str, int], stubs: dict[int, tuple[str, object]]) -> None:
        self.lib = lib
        self.rom = rom
        self.syms = syms
        self.stubs = stubs
        self.ram = bytearray(0x20000)
        self.calls: list[tuple[str, dict[str, int]]] = []
        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents

    def close(self) -> None:
        if getattr(self, "p", None):
            self.lib.cpu_free(self.p)
            self.p = None

    def read(self, addr: int) -> int:
        if addr in self.stubs:
            return 0x6B  # RTL
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return self.ram[addr - 0x7E0000]
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return self.ram[lo]
        if lo >= 0x8000:
            pc = lorom_pc(addr)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def write(self, addr: int, val: int) -> None:
        val &= 0xFF
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            self.ram[addr - 0x7E0000] = val
            return
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            self.ram[lo] = val

    def get(self, addr: int) -> int:
        return self.ram[addr - 0x7E0000] if addr >= 0x7E0000 else self.ram[addr]

    def put(self, addr: int, val: int) -> None:
        idx = addr - 0x7E0000 if addr >= 0x7E0000 else addr
        self.ram[idx] = val & 0xFF

    def get16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def put16(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def call_jsr(
        self,
        addr: int,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int | None = None,
        max_steps: int = 40000,
    ) -> None:
        cpu = self.cpu
        cpu.mf = True
        cpu.xf = True
        cpu.e = False
        cpu.dp = 0x0000
        cpu.a = a & 0xFF
        cpu.x = x & 0xFF
        cpu.y = y & 0xFF
        bank = (addr >> 16) & 0xFF
        cpu.db = bank if db is None else (db & 0xFF)
        cpu.c = False
        cpu.z = False
        cpu.n = False
        sp0 = 0x01FF
        cpu.sp = sp0
        self.put(sp0, 0x6F)
        self.put(sp0 - 1, 0xFF)
        cpu.sp = sp0 - 2
        cpu.k = bank
        cpu.pc = addr & 0xFFFF
        sentinel = (bank << 16) | 0x7000
        for _ in range(max_steps):
            full = (cpu.k << 16) | cpu.pc
            if full == sentinel:
                if cpu.sp != sp0:
                    raise AssertionError(f"Stack imbalance: sp={cpu.sp:#x} != {sp0:#x}")
                return
            if full in self.stubs:
                name, fn = self.stubs[full]
                self.calls.append((name, {"a": cpu.a & 0xFF, "x": cpu.x & 0xFF, "y": cpu.y & 0xFF, "db": cpu.db}))
                if fn is not None:
                    fn(self)
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Step limit exceeded at ${cpu.k:02X}:{cpu.pc:04X}")

    def call_jsl(
        self,
        addr: int,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int = 0x00,
        max_steps: int = 40000,
    ) -> None:
        cpu = self.cpu
        cpu.mf = True
        cpu.xf = True
        cpu.e = False
        cpu.dp = 0x0000
        cpu.a = a & 0xFF
        cpu.x = x & 0xFF
        cpu.y = y & 0xFF
        cpu.db = db & 0xFF
        cpu.c = False
        cpu.z = False
        cpu.n = False
        sp0 = 0x01FF
        cpu.sp = sp0
        self.put(sp0, 0x00)
        self.put(sp0 - 1, 0x6F)
        self.put(sp0 - 2, 0xFF)
        cpu.sp = sp0 - 3
        cpu.k = (addr >> 16) & 0xFF
        cpu.pc = addr & 0xFFFF
        for _ in range(max_steps):
            full = (cpu.k << 16) | cpu.pc
            if full == 0x007000:
                if cpu.sp != sp0:
                    raise AssertionError(f"Stack imbalance: sp={cpu.sp:#x} != {sp0:#x}")
                return
            if full in self.stubs:
                name, fn = self.stubs[full]
                self.calls.append((name, {"a": cpu.a & 0xFF, "x": cpu.x & 0xFF, "y": cpu.y & 0xFF, "db": cpu.db}))
                if fn is not None:
                    fn(self)
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Step limit exceeded at ${cpu.k:02X}:{cpu.pc:04X}")


class Wave2SiegeMakuZeldaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not ROM_PATH.is_file() or not SYM_PATH.is_file():
            raise unittest.SkipTest(f"Missing ROM/SYM: {ROM_PATH} / {SYM_PATH}")
        cls.rom = ROM_PATH.read_bytes()
        cls.syms = parse_sym(SYM_PATH)
        cls.lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu, optional=False)
        assert cls.lib is not None

    def sym(self, name: str) -> int:
        if name not in self.syms:
            self.fail(f"Missing symbol {name} in {SYM_PATH}")
        return self.syms[name]

    def _base_stubs(self) -> dict[int, tuple[str, object]]:
        def spawn_dyn(h: Compiled65816Harness) -> None:
            spr_id = h.cpu.a & 0xFF
            for slot in range(0x10):
                if h.get(SPR_STATE + slot) == 0:
                    h.put(SPR_STATE + slot, 0x09)
                    h.put(SPR_TYPE + slot, spr_id)
                    h.put(SPR_HEALTH + slot, 12)
                    h.put(SPR_BUMP + slot, 4)
                    # Model Sprite_SpawnDynamically clobbering $00-$08
                    for dp in range(9):
                        h.put(dp, 0xAA)
                    h.cpu.y = slot
                    h.cpu.n = False
                    return
            h.cpu.y = 0xFF
            h.cpu.n = True

        def prep_oam(h: Compiled65816Harness) -> None:
            h.put16(0x00, 0x0080)
            h.put16(0x02, 0x0070)
            h.cpu.c = False

        def alloc_oam(h: Compiled65816Harness) -> None:
            h.put16(0x90, 0x0800)
            h.put16(0x92, 0x0A20)

        def check_active(h: Compiled65816Harness) -> None:
            h.cpu.c = True

        def link_busy(h: Compiled65816Harness) -> None:
            h.cpu.c = False

        def show_msg_uncond(h: Compiled65816Harness) -> None:
            h.put(0x1CF0, h.cpu.a & 0xFF)
            h.put(0x1CF1, h.cpu.y & 0xFF)

        stubs: dict[int, tuple[str, object]] = {
            self.sym("Sprite_SpawnDynamically"): ("Sprite_SpawnDynamically", spawn_dyn),
            0x06E416: ("Sprite_PrepOamCoord", prep_oam),
            0x06F864: ("Sprite_OAM_AllocateDeferToPlayer", alloc_oam),
            0x06E400: ("Sprite_CheckActive", check_active),
            0x07F4D0: ("CheckIfLinkIsBusy", link_busy),
            0x05E219: ("Sprite_ShowMessageUnconditional", show_msg_uncond),
            0x0DCE5F: ("SpriteDraw_Maiden", None),
            0x0FFDAA: ("Interface_PrepAndDisplayMessage", None),
            0x0791B9: ("Link_CancelDash", None),
        }
        if "Sprite_CheckActive" in self.syms:
            stubs[self.sym("Sprite_CheckActive")] = ("Sprite_CheckActive", check_active)
        return stubs

    def test_wave2_hooks_sram_bits_and_bank6a_bounds(self) -> None:
        # Hook $099FC4 -> JSL PigMoblin_SiegeTick
        tick_addr = self.sym("PigMoblin_SiegeTick")
        pc_tick = lorom_pc(0x099FC4)
        self.assertEqual(self.rom[pc_tick], 0x22)
        self.assertEqual(int.from_bytes(self.rom[pc_tick + 1:pc_tick + 4], "little"), tick_addr)

        # Hook $05EC9E -> JSL Impa_DrawOrRevealedZelda
        draw_addr = self.sym("Impa_DrawOrRevealedZelda")
        pc_draw = lorom_pc(0x05EC9E)
        self.assertEqual(self.rom[pc_draw], 0x22)
        self.assertEqual(int.from_bytes(self.rom[pc_draw + 1:pc_draw + 4], "little"), draw_addr)

        # Bank $6A strict slice bounds (Wave 2 strictly inside $6A93D0..$6A97FF, < $6A9800)
        for name in (
            "PigMoblin_SiegeTick",
            "PigMoblin_SiegePeacetimeDespawn",
            "PigMoblin_SiegeIsActive",
            "PigMoblin_SiegeCheckAndSpawn",
            "PigMoblin_SiegeWaveTable",
            "MakuTree_GetOldMakuState",
            "MakuTree_PrepSw80State",
            "MakuTree_SelectSw80StateMessage",
            "ImpaZelda_IsRevealSite",
            "Impa_SelectSanctuaryMessage_Long",
            "Impa_DrawOrRevealedZelda",
            "ImpaZelda_EnsureGfxAndPal",
            "ImpaZelda_DrawOam",
        ):
            addr = self.sym(name)
            self.assertGreaterEqual(addr, 0x6A93D0, f"{name} dipped into Wave 1 slice: ${addr:06X}")
            self.assertLess(addr, 0x6A9800, f"{name} crossed into @act3-routes $6A9800: ${addr:06X}")

        # Existing DreamMemory_ZeldaGfx / Pal reused without duplication
        self.assertEqual(self.sym("DreamMemory_ZeldaGfx"), 0x2AF000)
        self.assertEqual(self.sym("DreamMemory_ZeldaPal"), 0x2AF800)

    def test_moblin_siege_active_gates_wave_spawning_and_peacetime_suppression(self) -> None:
        h = Compiled65816Harness(self.lib, self.rom, self.syms, self._base_stubs())
        self.addCleanup(h.close)

        # Base OW $0B Light World setup
        h.put(0x10, 0x09)
        h.put(0x11, 0x00)
        h.put(0x1B, 0x00)
        h.put(SAVED_WORLD, 0x00)
        h.put(0x8A, 0x0B)

        # 1. Siege inactive when flag clear
        h.put(MAKU_QUEST, 0x01)
        h.call_jsl(self.sym("PigMoblin_SiegeIsActive"), db=0x09)
        self.assertFalse(h.cpu.c)

        # 2. Siege active on $0B when !MakuTree_SiegeActive set
        h.put(MAKU_QUEST, MAKU_MET | MAKU_SIEGE_ACTIVE)
        h.call_jsl(self.sym("PigMoblin_SiegeIsActive"), db=0x09)
        self.assertTrue(h.cpu.c)
        self.assertEqual(h.cpu.a & 0xFF, 0x0B)

        # 3. Inactive in Abyss, indoors, non-siege area $33, or Peacetime (!MakuTree_GameCleared)
        for addr, val in (
            (SAVED_WORLD, 0x40),
            (0x1B, 0x01),
            (0x8A, 0x33),
            (MAKU_QUEST, MAKU_SIEGE_ACTIVE | MAKU_GAME_CLEARED),
        ):
            saved = h.get(addr)
            h.put(addr, val)
            h.call_jsl(self.sym("PigMoblin_SiegeIsActive"), db=0x09)
            self.assertFalse(h.cpu.c, f"Siege must be inactive when ${addr:X}=${val:X}")
            h.put(addr, saved)

        # 4. Castle ($0B) spawns 2 Green Guards + 1 Blue Elite Captain, then caps at 3
        h.put(MAKU_QUEST, MAKU_SIEGE_ACTIVE)
        h.put(0x8A, 0x0B)
        spawned_subtypes = []
        for i in range(3):
            h.call_jsl(self.sym("PigMoblin_SiegeCheckAndSpawn"), db=0x09)
            self.assertTrue(h.cpu.c, f"Castle Moblin #{i} should spawn")
            slot = h.cpu.y & 0xFF
            self.assertEqual(h.get(SPR_TYPE + slot), 0x9C)
            spawned_subtypes.append(h.get(SPR_SUBTYPE + slot))
        self.assertEqual(spawned_subtypes, [0, 0, 1])
        self.assertEqual(h.get(SPR_HEALTH + 2), 0x14, "Blue Elite Captain must have 20 HP")
        self.assertEqual(h.get(SPR_BUMP + 2), 0x08, "Blue Elite Captain must have full-heart bump")
        self.assertEqual(h.get(MOB_VRAM_STATE), 0x80, "Siege spawn must trigger PigMoblin VRAM queue")
        # 4th call hits wave cap (3)
        h.call_jsl(self.sym("PigMoblin_SiegeCheckAndSpawn"), db=0x09)
        self.assertFalse(h.cpu.c)

        # 5. Peacetime despawns LW siege Moblins, leaves Fortress/Abyss Moblins untouched
        h.put(MAKU_QUEST, MAKU_SIEGE_ACTIVE | MAKU_GAME_CLEARED)
        h.call_jsl(self.sym("PigMoblin_SiegePeacetimeDespawn"), x=0, db=0x32)
        self.assertTrue(h.cpu.c)
        self.assertEqual(h.get(SPR_STATE + 0), 0x00)
        # Indoors dungeon Moblin stays alive
        h.put(0x1B, 0x01)
        h.call_jsl(self.sym("PigMoblin_SiegePeacetimeDespawn"), x=1, db=0x32)
        self.assertFalse(h.cpu.c)
        self.assertEqual(h.get(SPR_STATE + 1), 0x09)

        # 6. Wayward ($23) caps at 2 (1 Green + 1 Blue Elite)
        h.ram[:] = bytes(len(h.ram))
        h.put(0x10, 0x09)
        h.put(0x8A, 0x23)
        h.put(MAKU_QUEST, MAKU_SIEGE_ACTIVE)
        wayward_subs = []
        for _ in range(2):
            h.call_jsl(self.sym("PigMoblin_SiegeCheckAndSpawn"), db=0x09)
            self.assertTrue(h.cpu.c)
            wayward_subs.append(h.get(SPR_SUBTYPE + (h.cpu.y & 0xFF)))
        self.assertEqual(wayward_subs, [0, 1])
        h.call_jsl(self.sym("PigMoblin_SiegeCheckAndSpawn"), db=0x09)
        self.assertFalse(h.cpu.c)

        # 7. PigMoblin_SiegeTick preserves FollowerId return value & Z flag
        h.put(FOLLOWER_ID, 0x01)
        h.put(0x1A, 0x00)
        h.call_jsl(self.sym("PigMoblin_SiegeTick"), db=0x09)
        self.assertEqual(h.cpu.a & 0xFF, 0x01)
        self.assertFalse(h.cpu.z)
        h.put(FOLLOWER_ID, 0x00)
        h.call_jsl(self.sym("PigMoblin_SiegeTick"), db=0x09)
        self.assertEqual(h.cpu.a & 0xFF, 0x00)
        self.assertTrue(h.cpu.z)

    def test_old_maku_fallen_dying_breath_seed_and_reborn_peacetime(self) -> None:
        h = Compiled65816Harness(self.lib, self.rom, self.syms, self._base_stubs())
        self.addCleanup(h.close)

        # 1. Alive normal state -> 0, fallthrough C=0, OOSPROG2 bit 2 -> song $03
        h.put(MAKU_QUEST, MAKU_MET)
        h.put(OOSPROG2, 0x04)
        h.call_jsl(self.sym("MakuTree_PrepSw80State"), x=2, db=0x30)
        self.assertEqual(h.get(SPR_MISCE + 2), 0x00)
        self.assertEqual(h.get(0x012C), 0x03)
        h.call_jsl(self.sym("MakuTree_SelectSw80StateMessage"), x=2, db=0x30)
        self.assertFalse(h.cpu.c)

        # 2. Fallen / dormant-Seed (!MakuTree_OldMakuDead, Crystals < $FF) -> state 1, song $F1, msg $01CA, no Seed
        h.put(MAKU_QUEST, MAKU_MET | MAKU_OLD_MAKU_DEAD)
        h.put(CRYSTALS, 0x7F)
        h.call_jsl(self.sym("MakuTree_PrepSw80State"), x=2, db=0x30)
        self.assertEqual(h.get(SPR_MISCE + 2), 0x01)
        self.assertEqual(h.get(0x012C), 0xF1)
        h.call_jsl(self.sym("MakuTree_SelectSw80StateMessage"), x=2, db=0x30)
        self.assertTrue(h.cpu.c)
        self.assertEqual((h.cpu.a & 0xFF) | ((h.cpu.y & 0xFF) << 8), 0x01CA)
        self.assertEqual(h.get(MAKU_QUEST) & MAKU_HAS_SEED, 0)

        # 3. Dying-breath awakening (Q5 Opt A: !MakuTree_OldMakuDead, Crystals == $FF) -> state 3, grants Seed ($01BC) once
        h.put(CRYSTALS, 0xFF)
        h.call_jsl(self.sym("MakuTree_PrepSw80State"), x=2, db=0x30)
        self.assertEqual(h.get(SPR_MISCE + 2), 0x03)
        self.assertEqual(h.get(0x012C), 0x03)
        h.call_jsl(self.sym("MakuTree_SelectSw80StateMessage"), x=2, db=0x30)
        self.assertTrue(h.cpu.c)
        self.assertEqual((h.cpu.a & 0xFF) | ((h.cpu.y & 0xFF) << 8), 0x01BC)
        self.assertEqual(h.get(MAKU_QUEST) & MAKU_HAS_SEED, MAKU_HAS_SEED)
        # Second talk does NOT double-grant Seed; returns dormant placeholder $01CA
        h.call_jsl(self.sym("MakuTree_SelectSw80StateMessage"), x=2, db=0x30)
        self.assertTrue(h.cpu.c)
        self.assertEqual((h.cpu.a & 0xFF) | ((h.cpu.y & 0xFF) << 8), 0x01CA)

        # 4. Peacetime Reborn Maku (!MakuTree_GameCleared set even alongside !MakuTree_OldMakuDead) -> state 2, song $03, msg $0022
        h.put(MAKU_QUEST, MAKU_MET | MAKU_HAS_SEED | MAKU_OLD_MAKU_DEAD | MAKU_GAME_CLEARED)
        h.call_jsl(self.sym("MakuTree_PrepSw80State"), x=2, db=0x30)
        self.assertEqual(h.get(SPR_MISCE + 2), 0x02)
        self.assertEqual(h.get(0x012C), 0x03)
        h.call_jsl(self.sym("MakuTree_SelectSw80StateMessage"), x=2, db=0x30)
        self.assertTrue(h.cpu.c)
        self.assertEqual((h.cpu.a & 0xFF) | ((h.cpu.y & 0xFF) << 8), 0x0022)

    def test_girl_maku_5a_invariant_safe_across_all_states(self) -> None:
        h = Compiled65816Harness(self.lib, self.rom, self.syms, self._base_stubs())
        self.addCleanup(h.close)

        for flags in (
            MAKU_MET | MAKU_SIEGE_ACTIVE | MAKU_OLD_MAKU_DEAD | MAKU_ZELDA_REVEALED,
            MAKU_MET | MAKU_HAS_SEED | MAKU_OLD_MAKU_DEAD | MAKU_GAME_CLEARED,
        ):
            h.ram[:] = bytes(len(h.ram))
            h.put(0x1B, 0x00)
            h.put(0x8A, 0x5A)  # !GirlMakuArea
            h.put(MAKU_QUEST, flags)
            h.put(CRYSTALS, 0x7F)
            h.put(0x012C, 0x09)
            h.call_jsl(self.sym("Sprite_MakuTree_Prep"), x=1, db=0x30)
            self.assertEqual(h.get(SPR_NBR_OAM + 1), 0x8B, "Girl Maku face OAM allocation must stay intact")
            self.assertEqual(h.get(SPR_MISCE + 1), 0x00, "Girl Maku must never enter Old Maku fallen/reborn state")
            self.assertEqual(h.get(0x012C), 0x09, "Girl Maku $5A must never silence Abyss music")

            # Talk right in front of Girl Maku on $5A (dy=+16 inside BoxB+TalkPad=20) -> shows $0233 unharmed
            h.put16(0x22, 0x0098)  # Link X (center $A0, dx=0)
            h.put16(0x20, 0x00A0)  # Link Y (feet $B0, dy=+16)
            h.put(SPR_X + 1, 0xA0)
            h.put(SPR_Y + 1, 0xA0)
            h.put(0xF6, 0x80)      # A pressed
            h.put16(0x90, 0x0800)
            h.put16(0x92, 0x0A20)
            h.call_jsl(self.sym("Sprite_MakuTree_Long"), x=1, db=0x30)
            self.assertEqual(h.get16(0x1CF0), 0x0233, f"Girl Maku $5A dialogue broken under flags ${flags:02X}")

    def test_impa_zelda_reveal_post_reveal_hints_and_peacetime(self) -> None:
        h = Compiled65816Harness(self.lib, self.rom, self.syms, self._base_stubs())
        self.addCleanup(h.close)

        # 1. Pre-Old-Maku-death in Hall of Secrets ($0012): normal reaction table, no reveal
        h.put(0x1B, 0x01)
        h.put16(0xA0, 0x0012)
        h.put(MAKU_QUEST, MAKU_MET)
        h.put(CRYSTALS, 0x00)
        h.call_jsl(self.sym("Impa_SelectSanctuaryMessage"), x=3, db=0x05)
        self.assertEqual((h.cpu.a & 0xFF) | ((h.cpu.y & 0xFF) << 8), 0x0240)
        self.assertEqual(h.get(MAKU_QUEST) & MAKU_ZELDA_REVEALED, 0)

        # 2. Old Maku dead in HoS ($0012): triggers reveal, sets !MakuTree_ZeldaRevealed, resets SprMiscD
        h.put(MAKU_QUEST, MAKU_MET | MAKU_OLD_MAKU_DEAD)
        h.put(SPR_MISCD + 3, 0x03)
        h.call_jsl(self.sym("Impa_SelectSanctuaryMessage"), x=3, db=0x05)
        self.assertEqual((h.cpu.a & 0xFF) | ((h.cpu.y & 0xFF) << 8), 0x0247)
        self.assertEqual(h.get(MAKU_QUEST) & MAKU_ZELDA_REVEALED, MAKU_ZELDA_REVEALED)
        self.assertEqual(h.get(SPR_MISCD + 3), 0x00)
        self.assertEqual(h.cpu.db, 0x05, "Must preserve caller DBR=$05")
        self.assertEqual(h.cpu.x & 0xFF, 3, "Must preserve sprite slot X")

        # 3. Post-reveal talk keeps SprMiscD untouched and returns post-reveal tier
        h.put(SPR_MISCD + 3, 0x03)
        h.call_jsl(self.sym("Impa_SelectSanctuaryMessage"), x=3, db=0x05)
        self.assertEqual((h.cpu.a & 0xFF) | ((h.cpu.y & 0xFF) << 8), 0x0247)
        self.assertEqual(h.get(SPR_MISCD + 3), 0x03)

        # 4. Wayward Village ($23 LW) also supports reveal; unrelated OW $33 does NOT
        h.put(0x1B, 0x00)
        h.put(SAVED_WORLD, 0x00)
        h.put(MAKU_QUEST, MAKU_MET | MAKU_OLD_MAKU_DEAD)
        h.put(0x8A, 0x33)
        h.call_jsl(self.sym("Impa_SelectSanctuaryMessage"), x=3, db=0x05)
        self.assertEqual(h.get(MAKU_QUEST) & MAKU_ZELDA_REVEALED, 0)
        h.put(0x8A, 0x23)
        h.call_jsl(self.sym("Impa_SelectSanctuaryMessage"), x=3, db=0x05)
        self.assertEqual(h.get(MAKU_QUEST) & MAKU_ZELDA_REVEALED, MAKU_ZELDA_REVEALED)

        # 5. Peacetime (!MakuTree_GameCleared): ensures revealed + returns peacetime msg $0240
        h.put(MAKU_QUEST, MAKU_MET | MAKU_GAME_CLEARED)
        h.call_jsl(self.sym("Impa_SelectSanctuaryMessage"), x=3, db=0x05)
        self.assertEqual((h.cpu.a & 0xFF) | ((h.cpu.y & 0xFF) << 8), 0x0240)
        self.assertEqual(h.get(MAKU_QUEST) & MAKU_ZELDA_REVEALED, MAKU_ZELDA_REVEALED)

    def test_impa_draw_or_revealed_zelda_4bpp_swap_palette_and_oam(self) -> None:
        h = Compiled65816Harness(self.lib, self.rom, self.syms, self._base_stubs())
        self.addCleanup(h.close)

        h.put(0x1B, 0x01)
        h.put16(0xA0, 0x0012)  # Hall of Secrets
        h.put(SPR_MISCE + 2, 0x01)  # Facing Down

        # 1. Pre-reveal -> tail-calls vanilla SpriteDraw_Maiden ($0DCE5F)
        h.put(MAKU_QUEST, MAKU_MET | MAKU_OLD_MAKU_DEAD)
        h.call_jsl(self.sym("Impa_DrawOrRevealedZelda"), x=2, db=0x05)
        self.assertEqual([c[0] for c in h.calls], ["SpriteDraw_Maiden"])
        self.assertEqual(h.get(0x14), 0)
        self.assertEqual(h.get(0x15), 0)

        # 2. Post-reveal Frame 1 (Stage 0 Down): loads DreamMemory_ZeldaPal + uploads $5C60/$5D60 + draws $C6/$E6
        h.calls.clear()
        h.put(MAKU_QUEST, MAKU_MET | MAKU_OLD_MAKU_DEAD | MAKU_ZELDA_REVEALED)
        h.put(SPR_MISCD + 2, 0x00)
        h.call_jsl(self.sym("Impa_DrawOrRevealedZelda"), x=2, db=0x05)
        self.assertEqual(h.cpu.db, 0x05)
        self.assertEqual(h.cpu.x & 0xFF, 2)
        self.assertNotIn("SpriteDraw_Maiden", [c[0] for c in h.calls])

        # Verify palette matches DreamMemory_ZeldaPal ($2AF800, 32 B)
        pal_pc = lorom_pc(self.sym("DreamMemory_ZeldaPal"))
        exp_pal = self.rom[pal_pc:pal_pc + 32]
        self.assertEqual(bytes(h.ram[PALB_SPR4A - 0x7E0000:PALB_SPR4A - 0x7E0000 + 32]), exp_pal)
        self.assertEqual(bytes(h.ram[PAL_SPR4A - 0x7E0000:PAL_SPR4A - 0x7E0000 + 32]), exp_pal)
        self.assertEqual(h.get(0x15), 1)

        # Verify Stage 0 VRAM stripe + !DW_SprBufSlot3 bytes match DreamMemory_ZeldaGfx + $00C0/$02C0
        gfx_pc = lorom_pc(self.sym("DreamMemory_ZeldaGfx"))
        self.assertEqual(h.get(0x14), 1)
        self.assertEqual(h.get(SPR_MISCD + 2), 1)
        self.assertEqual(h.get16(0x1002), 0x605C)  # VRAM $5C60 big-endian
        self.assertEqual(h.get16(0x1004), 0x3F00)  # 64 bytes
        self.assertEqual(bytes(h.ram[0x1006:0x1046]), self.rom[gfx_pc + 0x00C0:gfx_pc + 0x0100])
        self.assertEqual(h.get16(0x1046), 0x605D)  # VRAM $5D60 big-endian
        self.assertEqual(bytes(h.ram[0x104A:0x108A]), self.rom[gfx_pc + 0x02C0:gfx_pc + 0x0300])
        self.assertEqual(h.get(0x108A), 0xFF)
        self.assertEqual(
            bytes(h.ram[SPR_BUF_SLOT3 - 0x7E0000 + 0x00C0:SPR_BUF_SLOT3 - 0x7E0000 + 0x0100]),
            self.rom[gfx_pc + 0x00C0:gfx_pc + 0x0100],
        )

        # Verify Down OAM metatiles: Head ($80, $70-12=$64, $C6, $39), Body ($80, $70-4=$6C, $E6, $39), sizes $02
        self.assertEqual(list(h.ram[0x0800:0x0804]), [0x80, 0x64, 0xC6, 0x39])
        self.assertEqual(list(h.ram[0x0804:0x0808]), [0x80, 0x6C, 0xE6, 0x39])
        self.assertEqual(list(h.ram[0x0A20:0x0A22]), [0x02, 0x02])

        # 3. Frame 2 (Stage 1 Up, SprMiscE=0) & Frame 3 (Stage 2 Right H-flip, SprMiscE=3)
        h.put(0x14, 0x00)
        h.put(0x15, 0x00)
        h.put(SPR_MISCE + 2, 0x00)  # Up
        h.call_jsl(self.sym("Impa_DrawOrRevealedZelda"), x=2, db=0x05)
        self.assertEqual(h.get(SPR_MISCD + 2), 2)
        self.assertEqual(h.get16(0x1002), 0xA05C)
        self.assertEqual(h.get(0x15), 0, "Palette already loaded -> no redundant CGRAM flag")
        self.assertEqual(list(h.ram[0x0800:0x0804]), [0x80, 0x64, 0xCA, 0x39])
        self.assertEqual(list(h.ram[0x0804:0x0808]), [0x80, 0x6C, 0xEA, 0x39])

        h.put(0x14, 0x00)
        h.put(SPR_MISCE + 2, 0x03)  # Right (H-flip $79)
        h.call_jsl(self.sym("Impa_DrawOrRevealedZelda"), x=2, db=0x05)
        self.assertEqual(h.get(SPR_MISCD + 2), 3)
        self.assertEqual(h.get16(0x1002), 0xC05C)
        self.assertEqual(list(h.ram[0x0800:0x0804]), [0x80, 0x64, 0xCC, 0x79])
        self.assertEqual(list(h.ram[0x0804:0x0808]), [0x80, 0x6C, 0xEC, 0x79])

        # 4. Frame 4 (SprMiscD=3): idle steady state, no extra VRAM upload
        h.put(0x14, 0x00)
        h.call_jsl(self.sym("Impa_DrawOrRevealedZelda"), x=2, db=0x05)
        self.assertEqual(h.get(0x14), 0)
        self.assertEqual(h.get(SPR_MISCD + 2), 3)

    def test_impa_follower_hints_suppressed_after_zelda_reveal_or_peacetime(self) -> None:
        h = Compiled65816Harness(self.lib, self.rom, self.syms, self._base_stubs())
        self.addCleanup(h.close)

        def setup_wayward_box(flags: int) -> None:
            h.ram[:] = bytes(len(h.ram))
            h.calls.clear()
            h.put(FOLLOWER_ID, 0x01)
            h.put(0x10, 0x09)
            h.put(0x11, 0x00)
            h.put(0x1B, 0x00)
            h.put(0x8A, 0x23)
            h.put16(0x22, 1800)  # Inside Wayward south strip (1536..2559)
            h.put16(0x20, 3020)  # Inside Wayward south strip (2992..3071)
            h.put(MAKU_QUEST, flags)

        # Pre-reveal: Act I Wayward hint fires cleanly ($01BF, sets bit $01)
        setup_wayward_box(0x00)
        h.call_jsr(self.sym("ImpaHint_Check"), db=0x3A)
        self.assertEqual([c[0] for c in h.calls], ["Interface_PrepAndDisplayMessage"])
        self.assertEqual(h.get16(0x1CF0), 0x01BF)
        self.assertEqual(h.get(IMPA_HINT_FLAGS), 0x01)

        # Post-Zelda-reveal: Act I follower hint suppressed
        setup_wayward_box(MAKU_ZELDA_REVEALED)
        h.call_jsr(self.sym("ImpaHint_Check"), db=0x3A)
        self.assertEqual(h.calls, [])
        self.assertEqual(h.get(IMPA_HINT_FLAGS), 0x00)

        # Peacetime (!MakuTree_GameCleared): Act I follower hint suppressed
        setup_wayward_box(MAKU_GAME_CLEARED)
        h.call_jsr(self.sym("ImpaHint_Check"), db=0x3A)
        self.assertEqual(h.calls, [])
        self.assertEqual(h.get(IMPA_HINT_FLAGS), 0x00)


if __name__ == "__main__":
    unittest.main()
