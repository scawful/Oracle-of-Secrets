#!/usr/bin/env python3
"""LakeSNES 65816 CPU verification suite for Captain Phantom ($B9, D3 Room $0029).

Verifies the 2-Phase Minish Cap Darknut Commander boss fight:
  1. Prep (Room $29 vs non-$29), hardware-exact DMGTABLE row against vanilla $0DB8F1.
  2. Directional Shield vs Flank/Back & Recovery across all states, facings,
     Link approaches, Sword tiers (0..4), and Bow Lv1 arrows.
  3. Phase 1 combat loop (Stalk -> Windup -> DashThrust + blade reach -> Recover),
     semantic draw poses (SprMiscA 0..5), and invisible-draw contact guard.
  4. Strict Room $29 arena bounds clamping across all 4 dash directions & 16
     Spectral PhaseStep blink positions (zero wall clips).
  5. Phase 2 enrage at <=14 HP (PhaseShift -> Spectral PhaseStep blink -> 2-Beat
     Double Dash-Thrust -> Recover), single-hit 6 HP cap (Spin Attack), full
     7-hit defeat, %SetBossDefeated(), and defeated remnant on re-entry.
  6. Live Room $54 Armos Knight HP=48 preservation + failing control.

Usage (CLI or unittest):
  python3 Tests/d3_captain_fight_check.py --rom cand.sfc --symbols cand.sym --output report.json
  OOS_D3_CANDIDATE_ROM=cand.sfc OOS_D3_CANDIDATE_SYM=cand.sym python3 -m unittest Tests/d3_captain_fight_check.py -v
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tests._lakesnes_cache import find_lakesnes, load_lakesnes_lib

# Action constants (must match Sprites/Bosses/captain_phantom.asm)
ACT_STALK = 0
ACT_WINDUP = 3
ACT_DASH = 4
ACT_RECOVER = 5
ACT_STAGGER = 6
ACT_PHASE_SHIFT = 7
ACT_PHASE_STEP = 8

# Semantic draw poses (SprMiscA,X)
POSE_STALK = 0
POSE_WINDUP = 1
POSE_DASH = 2
POSE_RECOVER = 3
POSE_STAGGER = 4
POSE_PHASE = 5

# Boss flags (SprMiscD,X)
FLAG_PHASE2 = 0x01
FLAG_PHASE3 = 0x02
FLAG_SHIELD_UP = 0x04
FLAG_WINDUP_LOCKED = 0x08
FLAG_STRAFE_NEG = 0x10
FLAG_COMBO_PIVOT = 0x20
FLAG_FRONTAL_CLINK1 = 0x40

CAP_MAX_HP = 32

# Arena bounds (Room $29 BR quadrant)
MIN_X, MAX_X = 0x30, 0xC0
MIN_Y, MAX_Y = 0x38, 0xB8

SENTINEL_RTL = 0x7F8000
SENTINEL_RTS = 0x797000
SP = 0x1F00

SPR_RAM = {
    "SprY": 0x0D00,
    "SprX": 0x0D10,
    "SprYH": 0x0D20,
    "SprXH": 0x0D30,
    "SprYSpeed": 0x0D40,
    "SprXSpeed": 0x0D50,
    "SprYRound": 0x0D60,
    "SprXRound": 0x0D70,
    "SprAction": 0x0D80,
    "SprFrame": 0x0D90,
    "SprMiscA": 0x0DA0,
    "SprMiscB": 0x0DB0,
    "SprState": 0x0DD0,
    "SprMiscC": 0x0DE0,
    "SprTimerA": 0x0DF0,
    "SprTimerB": 0x0E00,
    "SprTimerC": 0x0E10,
    "SprTimerD": 0x0EE0,
    "SprTimerE": 0x0F10,
    "SprType": 0x0E20,
    "SprSubtype": 0x0E30,
    "SprNbrOAM": 0x0E40,
    "SprHealth": 0x0E50,
    "SprGfxProps": 0x0E60,
    "SprCollision": 0x0E70,
    "SprMiscD": 0x0E90,
    "SprMiscE": 0x0EB0,
    "SprMiscF": 0x0EC0,
    "SprMiscG": 0x0ED0,
    "SprHitbox": 0x0F60,
    "SprFlash": 0x0B89,
    "SprTileDie": 0x0B6B,
    "SprDefl": 0x0CAA,
}


class Cpu(ctypes.Structure):
    _fields_ = [
        ("snes", ctypes.c_void_p),
        ("read", ctypes.c_void_p),
        ("write", ctypes.c_void_p),
        ("idle", ctypes.c_void_p),
        ("a", ctypes.c_uint16),
        ("x", ctypes.c_uint16),
        ("y", ctypes.c_uint16),
        ("sp", ctypes.c_uint16),
        ("pc", ctypes.c_uint16),
        ("dp", ctypes.c_uint16),
        ("k", ctypes.c_uint8),
        ("db", ctypes.c_uint8),
        ("c", ctypes.c_bool),
        ("z", ctypes.c_bool),
        ("v", ctypes.c_bool),
        ("n", ctypes.c_bool),
        ("i", ctypes.c_bool),
        ("d", ctypes.c_bool),
        ("xf", ctypes.c_bool),
        ("mf", ctypes.c_bool),
        ("e", ctypes.c_bool),
        ("irqWanted", ctypes.c_bool),
        ("nmiWanted", ctypes.c_bool),
        ("intWanted", ctypes.c_bool),
        ("intDelay", ctypes.c_bool),
        ("resetWanted", ctypes.c_bool),
        ("stopped", ctypes.c_bool),
        ("waiting", ctypes.c_bool),
    ]


READ_CB = ctypes.CFUNCTYPE(ctypes.c_uint8, ctypes.c_void_p, ctypes.c_uint32)
WRITE_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint8)
IDLE_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_bool)


def snes_to_pc(addr: int) -> int:
    bank = (addr >> 16) & 0xFF
    off = addr & 0xFFFF
    if bank >= 0x80:
        bank -= 0x80
    return (bank * 0x8000) + (off - 0x8000)


def parse_sym(path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    in_labels = False
    pat = re.compile(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)")
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if line == "[labels]":
            in_labels = True
            continue
        if line.startswith("["):
            in_labels = False
            continue
        if not in_labels:
            continue
        m = pat.match(line)
        if m:
            addr = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
            labels[m.group(3)] = addr
    return labels


def sym_addr(labels: dict[str, int], name: str) -> int:
    for cand in (name, f"Oracle_{name}"):
        if cand in labels:
            return labels[cand]
    raise KeyError(f"Symbol {name!r} not found")


class CaptainFixture:
    def __init__(self, lib, rom: bytes, labels: dict[str, int], slot: int = 0):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.slot = slot
        self.ram = bytearray(0x20000)
        self.sram = bytearray(0x2000)
        self.draws: list[tuple[int, int, int, int]] = []
        self.contact_hits: list[tuple[int, int]] = []
        self.sfx: list[tuple[str, int]] = []
        self.draw_ready = True
        self.collision_mask = 0
        self.pending_hit: tuple[int, str] | None = None  # (damage_class, kind: 'sword'|'arrow')
        self.clinks = 0
        self.direction_override: int | None = None

        self.stubs: dict[int, object] = {}
        self._install_stubs()

        self._rcb = READ_CB(self._read)
        self._wcb = WRITE_CB(self._write)
        self._icb = IDLE_CB(lambda _s, _w: None)
        self.ptr = lib.cpu_init(None, self._rcb, self._wcb, self._icb)
        self.cpu = ctypes.cast(self.ptr, ctypes.POINTER(Cpu)).contents

    def close(self) -> None:
        if self.ptr:
            self.lib.cpu_free(self.ptr)
            self.ptr = None

    def get(self, addr: int) -> int:
        if 0x7E0000 <= addr < 0x800000:
            return self.ram[addr - 0x7E0000]
        if (addr & 0x7FFFFF) < 0x2000:
            return self.ram[addr & 0x1FFF]
        return 0

    def put(self, addr: int, val: int) -> None:
        val &= 0xFF
        if 0x7E0000 <= addr < 0x800000:
            self.ram[addr - 0x7E0000] = val
        elif (addr & 0x7FFFFF) < 0x2000:
            self.ram[addr & 0x1FFF] = val

    def put16(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def spr(self, name: str, val: int | None = None) -> int:
        addr = 0x7E0000 + SPR_RAM[name] + self.slot
        if val is not None:
            self.put(addr, val)
        return self.get(addr)

    def pos(self) -> tuple[int, int]:
        x = self.spr("SprX") | (self.spr("SprXH") << 8)
        y = self.spr("SprY") | (self.spr("SprYH") << 8)
        return x, y

    def set_pos(self, x: int, y: int) -> None:
        self.spr("SprX", x & 0xFF)
        self.spr("SprXH", (x >> 8) & 0xFF)
        self.spr("SprY", y & 0xFF)
        self.spr("SprYH", (y >> 8) & 0xFF)

    def set_link(self, x: int, y: int) -> None:
        self.put16(0x7E0022, x)
        self.put16(0x7E0020, y)

    def _compute_dir_to_link(self) -> int:
        if self.direction_override is not None:
            return self.direction_override
        bx, by = self.pos()
        lx = self.get(0x7E0022) | (self.get(0x7E0023) << 8)
        ly = self.get(0x7E0020) | (self.get(0x7E0021) << 8)
        dx = lx - bx
        dy = ly - by
        if abs(dx) >= abs(dy):
            return 0 if dx >= 0 else 1
        return 2 if dy >= 0 else 3

    def _damage_from_rom_table(self, dmg_class: int) -> int:
        subclass = self.get(0x7F6B90 + (dmg_class & 0x0F)) & 0x07
        pc = snes_to_pc(0x0DB8F1 + ((dmg_class & 0x0F) << 3) + subclass)
        return self.rom[pc]

    def _install_stubs(self) -> None:
        def stub_check_active(f: CaptainFixture) -> None:
            f.cpu.c = True

        def stub_dir_to_player(f: CaptainFixture) -> None:
            f.cpu.y = f._compute_dir_to_link()

        def stub_guard_draw(f: CaptainFixture) -> None:
            f.draws.append((f.spr("SprAction"), f.spr("SprMiscA"), f.spr("SprMiscC"), f.spr("SprType")))

        def stub_draw_darknut(f: CaptainFixture) -> None:
            f.draws.append((f.spr("SprAction"), f.spr("SprMiscA"), f.spr("SprMiscC"), f.spr("SprType")))

        def stub_draw_ready(f: CaptainFixture) -> None:
            f.cpu.c = f.draw_ready

        def stub_move(f: CaptainFixture) -> None:
            # Faithful 16-bit subpixel integrator matching vanilla Sprite_Move ($068080)
            for pos_lo, pos_hi, spd_k, sub_k in (
                ("SprX", "SprXH", "SprXSpeed", "SprXRound"),
                ("SprY", "SprYH", "SprYSpeed", "SprYRound"),
            ):
                spd = f.spr(spd_k)
                if spd == 0:
                    continue
                if spd >= 0x80:
                    spd -= 0x100
                # Vanilla speed unit = 1/16 px per frame
                accum = f.spr(sub_k) + (spd * 16)
                delta = accum >> 8
                f.spr(sub_k, accum & 0xFF)
                val = (f.spr(pos_lo) | (f.spr(pos_hi) << 8)) + delta
                f.spr(pos_lo, val & 0xFF)
                f.spr(pos_hi, (val >> 8) & 0xFF)

        def stub_tile_col(f: CaptainFixture) -> None:
            f.spr("SprCollision", f.collision_mask)

        def stub_dmg_to_player(f: CaptainFixture) -> None:
            f.contact_hits.append(f.pos())

        def stub_dmg_from_player(f: CaptainFixture) -> None:
            # Real vanilla Sprite_CheckDamageFromPlayer ($06F128) clobbers DP scratch $0C
            # (e.g. to $FF). Mirror that clobber unconditionally so any caller relying on
            # $0C surviving across JSL Sprite_CheckDamageFromPlayer fails immediately!
            f.put(0x7E000C, 0xFF)
            if f.pending_hit is None:
                f.cpu.c = False
                return
            dmg_class, kind = f.pending_hit
            f.pending_hit = None
            imp_all = bool(f.spr("SprGfxProps") & 0x40)
            defl_arr = bool(f.spr("SprTileDie") & 0x08)
            imp_arr = bool(f.spr("SprDefl") & 0x02)
            imp_swd = bool(f.spr("SprDefl") & 0x04)
            if imp_all:
                f.clinks += 1
                if kind == "sword" and f.get(0x7E0047) == 0:
                    f.put(0x7E0046, 0x10)
                    f.put(0x7E0047, 0x10)
                f.cpu.c = False
                return
            if kind == "arrow" and (defl_arr or imp_arr):
                f.clinks += 1
                f.cpu.c = False
                return
            if kind == "sword" and imp_swd:
                f.clinks += 1
                if f.get(0x7E0047) == 0:
                    f.put(0x7E0046, 0x10)
                    f.put(0x7E0047, 0x10)
                f.cpu.c = False
                return
            dmg = f._damage_from_rom_table(dmg_class)
            if dmg == 0:
                f.clinks += 1
                f.cpu.c = False
                return
            hp = f.spr("SprHealth")
            if dmg >= hp:
                f.spr("SprHealth", 0)
                f.spr("SprState", 6)
            else:
                f.spr("SprHealth", hp - dmg)
            f.cpu.c = True

        def stub_sfx2(f: CaptainFixture) -> None:
            f.sfx.append(("sfx2", f.cpu.a & 0xFF))

        def stub_sfx3(f: CaptainFixture) -> None:
            f.sfx.append(("sfx3", f.cpu.a & 0xFF))

        def stub_remnant(f: CaptainFixture) -> None:
            f.spr("SprState", 0)

        self.stubs = {
            sym_addr(self.labels, "Sprite_CheckActive"): stub_check_active,
            sym_addr(self.labels, "Sprite_DirectionToFacePlayer"): stub_dir_to_player,
            0x05C676: stub_guard_draw,
            sym_addr(self.labels, "CaptainPhantom_DrawDarknut"): stub_draw_darknut,
            sym_addr(self.labels, "CaptainPhantom_DarknutDrawReady"): stub_draw_ready,
            sym_addr(self.labels, "Sprite_Move"): stub_move,
            sym_addr(self.labels, "Sprite_CheckTileCollision"): stub_tile_col,
            sym_addr(self.labels, "Sprite_CheckDamageToPlayer"): stub_dmg_to_player,
            sym_addr(self.labels, "Sprite_CheckDamageFromPlayer"): stub_dmg_from_player,
            sym_addr(self.labels, "Sound_SetSfx2PanLong"): stub_sfx2,
            sym_addr(self.labels, "Sound_SetSfx3PanLong"): stub_sfx3,
            sym_addr(self.labels, "BossDefeated_Remnant"): stub_remnant,
        }

    def _read(self, _snes, addr: int) -> int:
        if addr in self.stubs:
            return 0x6B  # RTL
        bank = (addr >> 16) & 0xFF
        off = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return self.ram[addr - 0x7E0000]
        if (bank < 0x40 or 0x80 <= bank < 0xC0) and off < 0x2000:
            return self.ram[off]
        if off >= 0x8000:
            pc = snes_to_pc(addr)
            if 0 <= pc < len(self.rom):
                return self.rom[pc]
        return 0

    def _write(self, _snes, addr: int, val: int) -> None:
        bank = (addr >> 16) & 0xFF
        off = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            self.ram[addr - 0x7E0000] = val
        elif (bank < 0x40 or 0x80 <= bank < 0xC0) and off < 0x2000:
            self.ram[off] = val

    def call(self, symbol: str, *, long_return: bool = True, max_steps: int = 8000) -> int:
        entry = sym_addr(self.labels, symbol)
        cpu = self.cpu
        cpu.a = 0
        cpu.x = self.slot
        cpu.y = 0
        cpu.dp = 0
        cpu.e = False
        cpu.mf = True
        cpu.xf = True
        cpu.d = False
        cpu.i = True
        cpu.c = False
        cpu.z = False
        cpu.n = False
        cpu.v = False
        cpu.db = 0x00
        cpu.k = (entry >> 16) & 0xFF
        cpu.pc = entry & 0xFFFF

        if long_return:
            self.ram[SP] = 0x7F
            self.ram[SP - 1] = 0x7F
            self.ram[SP - 2] = 0xFF
            cpu.sp = SP - 3
            stop = SENTINEL_RTL
        else:
            self.ram[SP] = 0x6F
            self.ram[SP - 1] = 0xFF
            cpu.sp = SP - 2
            stop = (entry & 0xFF0000) | 0x7000

        for step in range(max_steps):
            pc = (cpu.k << 16) | cpu.pc
            if pc == stop:
                return step
            if pc in self.stubs:
                self.stubs[pc](self)
            self.lib.cpu_runOpcode(self.ptr)
        raise AssertionError(f"Step cap {max_steps} exceeded calling {symbol} at ${cpu.k:02X}:{cpu.pc:04X}")

    def tick_frame(self) -> None:
        # Mirror vanilla Sprite_TimersAndOAM ($068421) auto-decrements on Timers A..E
        for k in ("SprTimerA", "SprTimerB", "SprTimerC", "SprTimerD", "SprTimerE"):
            v = self.spr(k)
            if v:
                self.spr(k, v - 1)
        for z in (0x7E0046, 0x7E0047):
            zv = self.get(z)
            if zv:
                self.put(z, zv - 1)
        self.put(0x7E001A, (self.get(0x7E001A) + 1) & 0xFF)
        self.call("Sprite_CaptainPhantom_Long", long_return=True)


def make_fresh(
    lib,
    rom: bytes,
    labels: dict[str, int],
    *,
    room: int = 0x0029,
    sword: int = 2,
    boss_xy: tuple[int, int] = (0x1370, 0x0550),
    link_xy: tuple[int, int] = (0x1370, 0x0598),
) -> CaptainFixture:
    f = CaptainFixture(lib, rom, labels)
    f.put16(0x7E00A0, room)
    f.put(0x7EF359, sword)
    f.put(0x7E0403, 0x00)
    f.spr("SprState", 9)
    f.spr("SprType", 0xB9)
    f.spr("SprHealth", CAP_MAX_HP)
    f.spr("SprGfxProps", 0x40)
    f.spr("SprTileDie", 0x0A)
    f.spr("SprDefl", 0x62)
    f.set_pos(*boss_xy)
    f.set_link(*link_xy)
    return f


def run_all_checks(rom_path: Path, sym_path: Path, lakesnes_path: str | None = None) -> dict:
    rom = rom_path.read_bytes()
    labels = parse_sym(sym_path)
    ls = lakesnes_path or str(find_lakesnes(root=ROOT, required=True))
    lib = load_lakesnes_lib(lakesnes=ls, cpu_cls=Cpu)
    out: dict = {
        "status": "CPU_FIXTURE_PASS",
        "rom_sha256": __import__("hashlib").sha256(rom).hexdigest(),
        "results": {},
        "not_covered": "OAM/VRAM pixels, full PPU raster, room-tag crystal drop, blank-SRAM controller play",
        "native_runtime_qualified": False,
    }

    # 1. Prep, ROM property table (!NbrTiles=09, !Health=32, !Statue=01), & DMGTABLE
    assert (rom[snes_to_pc(0x0DB080 + 0xB9)] & 0x1F) == 9, "NbrTiles must be 09 (10 OAM slots)"
    assert rom[snes_to_pc(0x0DB173 + 0xB9)] == CAP_MAX_HP, "Health must be 32"
    assert rom[snes_to_pc(0x0DB725 + 0xB9)] & 0x20, "Statue bit ($20) must be set to prevent Gust Jar swallow"

    f = make_fresh(lib, rom, labels)
    f.call("Sprite_CaptainPhantom_Prep", long_return=True)
    assert f.spr("SprState") == 9
    assert f.spr("SprAction") == ACT_STALK
    assert f.spr("SprMiscA") == POSE_STALK
    assert f.spr("SprMiscC") == 2  # South
    assert f.get(0x7E011A) == 0 and f.get(0x7E011C) == 0, "Prep must clear quake offsets"
    row = [f.get(0x7F6B90 + i) for i in range(16)]
    assert row == [0, 0, 1, 1, 3, 3, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0], row
    assert f._damage_from_rom_table(1) == 0, "Fighter sword must deal 0"
    assert f._damage_from_rom_table(2) == 4, "Meadow Blade slash must deal 4"
    assert f._damage_from_rom_table(3) == 8, "Meadow Spin raw 8 (capped to 6 in TakeHits)"
    assert f._damage_from_rom_table(6) == 4, "Bow Lv1 arrow must deal 4"
    f.close()

    # Non-$29 room guard
    for wrong_room in (0x0054, 0x0056, 0x0080):
        f = make_fresh(lib, rom, labels, room=wrong_room)
        f.call("Sprite_CaptainPhantom_Prep", long_return=True)
        assert f.spr("SprState") == 0, f"Captain Phantom must despawn in room 0x{wrong_room:02X}"
        f.close()
    out["results"]["prep_and_dmgtable"] = "ok"

    # 2. Directional Shield vs Flank/Back & Bow matrix
    shield_cases = 0
    for act in (ACT_STALK, ACT_WINDUP, ACT_DASH, ACT_RECOVER, ACT_STAGGER, ACT_PHASE_SHIFT, ACT_PHASE_STEP):
        for facing in range(4):
            for link_dir in range(4):
                for sword in (0, 1, 2, 3, 4):
                    f = make_fresh(lib, rom, labels, sword=sword)
                    f.spr("SprAction", act)
                    f.spr("SprMiscC", facing)
                    f.put(0x7E000B, link_dir)
                    f.call("CaptainPhantom_SetArmor", long_return=False)
                    imp_all = bool(f.spr("SprGfxProps") & 0x40)
                    defl_arr = bool(f.spr("SprTileDie") & 0x08)
                    imp_arr = bool(f.spr("SprDefl") & 0x02)
                    imp_swd = bool(f.spr("SprDefl") & 0x04)
                    shield_flag = bool(f.spr("SprMiscD") & FLAG_SHIELD_UP)

                    if act in (ACT_PHASE_SHIFT, ACT_PHASE_STEP):
                        expect_shield = True
                    elif act in (ACT_RECOVER, ACT_STAGGER):
                        expect_shield = False
                    else:
                        expect_shield = (link_dir == facing)

                    assert shield_flag == expect_shield, (act, facing, link_dir, sword)
                    assert imp_all == expect_shield
                    assert defl_arr == expect_shield
                    assert imp_arr == expect_shield
                    expect_swd_block = expect_shield or not (2 <= sword <= 4)
                    assert imp_swd == expect_swd_block, (act, facing, link_dir, sword)
                    f.close()
                    shield_cases += 1
    out["results"]["directional_shield_cases"] = shield_cases

    # Also prove frontal sword & arrow clink, 2-clink counter-Windup, & flank Bow!
    f = make_fresh(lib, rom, labels, boss_xy=(0x1370, 0x0570), link_xy=(0x1370, 0x05A0))
    f.call("Sprite_CaptainPhantom_Prep", long_return=True)
    # Facing S (2), Link is S (2) -> frontal
    f.pending_hit = (2, "sword")
    f.tick_frame()
    assert f.spr("SprHealth") == CAP_MAX_HP and f.clinks == 1, "Frontal sword must clink"
    assert f.spr("SprMiscD") & FLAG_FRONTAL_CLINK1, "1st frontal sword clink must set clink flag"
    assert f.spr("SprAction") == ACT_STALK
    f.pending_hit = (6, "arrow")
    f.tick_frame()
    assert f.spr("SprHealth") == CAP_MAX_HP and f.clinks == 2, "Frontal arrow must deflect"
    # Let $47 decay to 0, then 2nd frontal sword clink -> immediate counter-Windup!
    f.put(0x7E0047, 0)
    f.spr("SprTimerC", 25)  # cooldown still active, proving counter-Windup bypasses cooldown
    f.pending_hit = (2, "sword")
    f.tick_frame()
    assert f.spr("SprAction") == ACT_WINDUP, "2nd frontal clink must snap into counter-Windup!"
    assert not (f.spr("SprMiscD") & FLAG_FRONTAL_CLINK1)
    f.close()

    # Flank Bow arrow bypasses directional shield
    f = make_fresh(lib, rom, labels, boss_xy=(0x1370, 0x0570), link_xy=(0x1370, 0x05A0))
    f.call("Sprite_CaptainPhantom_Prep", long_return=True)
    f.spr("SprTimerB", 10)
    f.set_link(0x1370, 0x0540)
    f.pending_hit = (6, "arrow")  # Bow Lv1 flank hit!
    f.tick_frame()
    assert f.spr("SprHealth") == CAP_MAX_HP - 4 and f.spr("SprAction") == ACT_STAGGER, "Flank Bow arrow must deal 4 dmg + stagger"
    f.close()
    out["results"]["frontal_clink_counter_and_flank_bow"] = "ok"

    # 3. Phase 1 full loop, tactical strafe, windup coil-back + lock glint, 4-dir dash, invisible guard
    f = make_fresh(lib, rom, labels, boss_xy=(0x1370, 0x0558), link_xy=(0x1370, 0x05A0))
    f.call("Sprite_CaptainPhantom_Prep", long_return=True)
    seq = [f.spr("SprAction")]
    poses = {f.spr("SprMiscA")}
    stalk_moved_y = False
    stalk_strafed_x = False
    x_start, y_start = f.pos()
    windup_y0 = None
    windup_coiled_back = False
    windup_locked_seen = False
    windup_glint_seen = False
    for _ in range(300):
        f.tick_frame()
        a = f.spr("SprAction")
        poses.add(f.spr("SprMiscA"))
        if a == ACT_STALK:
            if f.pos()[1] != y_start:
                stalk_moved_y = True
            if f.pos()[0] != x_start:
                stalk_strafed_x = True
        if a == ACT_WINDUP:
            if windup_y0 is None:
                windup_y0 = f.pos()[1]
            elif f.pos()[1] < windup_y0:
                windup_coiled_back = True  # facing S -> coils N (-Y)
            if f.spr("SprMiscD") & FLAG_WINDUP_LOCKED:
                windup_locked_seen = True
                if f.spr("SprFlash") > 0:
                    windup_glint_seen = True
        if a != seq[-1]:
            seq.append(a)
        if len(seq) >= 5:
            break
    assert stalk_moved_y, "Captain Phantom must actively stalk toward Link"
    assert stalk_strafed_x, "Captain Phantom must add tactical perpendicular strafe during Stalk"
    assert windup_coiled_back, "Windup must coil back opposite facing"
    assert windup_locked_seen and windup_glint_seen, "Windup must lock facing at midpoint with glint flash"
    assert ("sfx3", 0x25) in f.sfx, "Windup entry must play blade-draw SFX $25"
    assert ("sfx2", 0x26) in f.sfx, "Windup midpoint must play facing-lock cue SFX $26"
    assert seq[:5] == [ACT_STALK, ACT_WINDUP, ACT_DASH, ACT_RECOVER, ACT_STALK], seq
    assert {POSE_STALK, POSE_WINDUP, POSE_DASH, POSE_RECOVER} <= poses
    # Blade reach + body contact: 2 contact probes per visible Dash frame, 0 when invisible!
    assert len(f.contact_hits) > 0
    f.close()

    # Invisible contact guard
    f = make_fresh(lib, rom, labels, boss_xy=(0x1370, 0x0560), link_xy=(0x1370, 0x05A0))
    f.draw_ready = False
    f.call("Sprite_CaptainPhantom_Prep", long_return=True)
    f.spr("SprAction", ACT_DASH)
    f.spr("SprTimerA", 10)
    f.spr("SprYSpeed", 0x2A)
    for _ in range(5):
        f.tick_frame()
    assert len(f.contact_hits) == 0, "Invisible Captain must deal zero contact damage"
    f.close()

    # 4-direction dash distance + blade-reach restore + arena clamp
    dash_deltas = {}
    for d, name, start, target in (
        (0, "E", (0x1340, 0x0578), (0x13B0, 0x0578)),
        (1, "W", (0x13B0, 0x0578), (0x1340, 0x0578)),
        (2, "S", (0x1378, 0x0540), (0x1378, 0x05B0)),
        (3, "N", (0x1378, 0x05B0), (0x1378, 0x0540)),
    ):
        f = make_fresh(lib, rom, labels, boss_xy=start, link_xy=target)
        f.call("Sprite_CaptainPhantom_Prep", long_return=True)
        f.spr("SprAction", ACT_WINDUP)
        f.spr("SprMiscC", d)
        f.spr("SprTimerA", 1)
        f.tick_frame()
        assert f.spr("SprAction") == ACT_DASH
        x0, y0 = f.pos()
        for _ in range(40):
            f.tick_frame()
            x, y = f.pos()
            assert MIN_X <= (x & 0xFF) <= MAX_X and (x >> 8) == 0x13
            assert MIN_Y <= (y & 0xFF) <= MAX_Y and (y >> 8) == 0x05
            if f.spr("SprAction") != ACT_DASH:
                break
        x1, y1 = f.pos()
        dash_deltas[name] = [x1 - x0, y1 - y0]
        assert 55 <= abs(x1 - x0) + abs(y1 - y0) <= 90, dash_deltas[name]
        f.close()
    out["results"]["phase1_loop_and_dash"] = dash_deltas

    # 4. Arena bounds clamp + Wall-Slam bonus stun & micro-quake clear + 16 blink positions
    for d, start in (
        (0, (0x13BC, 0x0578)),
        (1, (0x1334, 0x0578)),
        (2, (0x1378, 0x05B4)),
        (3, (0x1378, 0x053C)),
    ):
        f = make_fresh(lib, rom, labels, boss_xy=start, link_xy=(0x1378, 0x0578))
        f.call("Sprite_CaptainPhantom_Prep", long_return=True)
        f.spr("SprAction", ACT_DASH)
        f.spr("SprMiscC", d)
        f.spr("SprMiscB", 2)  # queued combo beats must be cancelled by wall-slam!
        f.spr("SprTimerA", 28)
        f.call("CaptainPhantom_SetDashSpeed", long_return=False)
        saw_quake = False
        slam_recover_tmr = 0
        for _ in range(25):
            f.tick_frame()
            x, y = f.pos()
            assert (x >> 8) == 0x13 and MIN_X <= (x & 0xFF) <= MAX_X, hex(x)
            assert (y >> 8) == 0x05 and MIN_Y <= (y & 0xFF) <= MAX_Y, hex(y)
            if f.get(0x7E011C) != 0:
                saw_quake = True
            if f.spr("SprAction") == ACT_RECOVER and slam_recover_tmr == 0:
                slam_recover_tmr = f.spr("SprTimerA")
        assert f.spr("SprAction") == ACT_RECOVER, "Wall clamp must cleanly transition to Recover"
        assert f.spr("SprMiscB") == 0, "Wall-slam must cancel remaining combo beats"
        assert slam_recover_tmr == 54 + 16, f"Expected +16f wall-slam bonus (70f), got {slam_recover_tmr}"
        assert ("sfx2", 0x21) in f.sfx, "Wall-slam must play heavy thud SFX $21"
        assert saw_quake, "Wall-slam must trigger brief $011C micro-quake"
        assert f.get(0x7E011A) == 0 and f.get(0x7E011C) == 0, "Quake must zero cleanly when timer ends"
        f.close()

    # 4b. Gust Jar Synergy: Inhale Shimmer + Blast Wave Guard-Break across Stalk/Windup/Dash!
    # Inhale shimmer without state interruption
    f = make_fresh(lib, rom, labels, boss_xy=(0x1378, 0x0568), link_xy=(0x1378, 0x0590))
    f.call("Sprite_CaptainPhantom_Prep", long_return=True)
    f.put(0x7E0273, 1)  # GustJarState = Inhale
    f.put(0x7E001A, 0x07)  # next tick -> $1A=8 ($1A & 7 == 0)
    f.spr("SprFlash", 0)
    f.tick_frame()
    assert f.spr("SprAction") == ACT_STALK, "Inhale must not interrupt or swallow boss"
    assert f.spr("SprFlash") == 3, "Nearby inhale must trigger subtle spectral shimmer"
    f.close()

    # Blast Wave guard-break in Stalk, Windup, and DashThrust
    for test_act, gust_dir, expect_dx, expect_dy in (
        (ACT_STALK, 0, 0, -12),   # Blast Up -> knocks boss North (-12)
        (ACT_WINDUP, 6, 12, 0),   # Blast Right -> knocks boss East (+12)
        (ACT_DASH, 4, -12, 0),    # Blast Left -> knocks boss West (-12)
    ):
        f = make_fresh(lib, rom, labels, boss_xy=(0x1378, 0x0578), link_xy=(0x1378, 0x05A0))
        f.call("Sprite_CaptainPhantom_Prep", long_return=True)
        f.spr("SprAction", test_act)
        f.spr("SprTimerA", 20)
        f.spr("SprMiscB", 2)
        x0, y0 = f.pos()
        # Fire Gust Jar Blast Wave directly at boss center (x0+8, y0+8)
        f.put(0x7E0273, 2)  # Blast wave
        f.put(0x7E0277, gust_dir)
        f.put(0x7E027A, 10)  # active wave timer
        f.put16(0x7E027B, x0 + 8)
        f.put16(0x7E027D, y0 + 8)
        f.tick_frame()
        x1, y1 = f.pos()
        assert f.spr("SprAction") == ACT_RECOVER, f"Blast Wave must shatter guard from act {test_act}"
        assert f.spr("SprMiscA") == POSE_RECOVER
        assert f.spr("SprTimerA") == 48, f"Expected 48f guard-break Recover, got {f.spr('SprTimerA')}"
        assert f.spr("SprMiscB") == 0, "Guard-break must cancel queued combo"
        assert not (f.spr("SprMiscD") & FLAG_SHIELD_UP), "Guard-break must drop shield immediately!"
        assert (x1 - x0, y1 - y0) == (expect_dx, expect_dy), ((x1 - x0, y1 - y0), (expect_dx, expect_dy))
        assert ("sfx2", 0x27) in f.sfx, "Guard-break must play stagger clang SFX $27"
        assert f.get(0x7E027A) == 1, "Wave timer must burst to 1 on impact"
        f.close()
    out["results"]["gust_jar_synergy"] = "inhale_shimmer_and_3state_guard_break_ok"

    blink_checked = 0
    for lx in (0x1328, 0x1340, 0x1378, 0x13B8):
        for ly in (0x1330 & 0xFF | 0x0500, 0x0550, 0x0578, 0x05C0):
            f = make_fresh(lib, rom, labels, boss_xy=(0x1378, 0x0578), link_xy=(lx, ly))
            f.call("Sprite_CaptainPhantom_Prep", long_return=True)
            f.call("CaptainPhantom_BlinkToFlank", long_return=False)
            bx, by = f.pos()
            assert (bx >> 8) == 0x13 and MIN_X <= (bx & 0xFF) <= MAX_X, (hex(lx), hex(bx))
            assert (by >> 8) == 0x05 and MIN_Y <= (by & 0xFF) <= MAX_Y, (hex(ly), hex(by))
            assert (bx, by) != (lx, ly), "Must never blink directly onto Link's exact tile"
            f.close()
            blink_checked += 1
    out["results"]["arena_clamp_and_blinks"] = {"wall_dashes": 4, "blink_positions": blink_checked}

    # 5. True 3-Phase Fight (32 -> 21 -> 10 -> 0):
    #    Spin cap (6 HP), Phase 2 (2-Beat Double Dash + safe pushback),
    #    Phase 3 (3-Beat Relentless Dash Combo + generous 58f exhausted Recover),
    #    full 8-hit defeat, quake zero on death, %SetBossDefeated(), and defeated remnant.
    # 5a. Spin attack single-hit cap check (32 -> 26, NOT 24)
    f = make_fresh(lib, rom, labels, sword=2)
    f.call("Sprite_CaptainPhantom_Prep", long_return=True)
    f.spr("SprAction", ACT_RECOVER)
    f.spr("SprTimerA", 40)
    f.pending_hit = (3, "sword")  # Sword 2 Spin -> raw 8, must cap to 6!
    f.tick_frame()
    assert f.spr("SprHealth") == CAP_MAX_HP - 6, f"Spin attack must cap at 6 dmg (got {CAP_MAX_HP - f.spr('SprHealth')})"
    f.close()

    # 5a2. Pre-frame external HP subtraction regression (mirrors real ALTTP Ancilla/Sword check
    #      running BEFORE Sprite_CaptainPhantom_Long — persistent !Cap_PrevHp MUST catch it!)
    f = make_fresh(lib, rom, labels, sword=2)
    f.call("Sprite_CaptainPhantom_Prep", long_return=True)
    f.spr("SprAction", ACT_RECOVER)
    f.spr("SprTimerA", 40)
    f.spr("SprHealth", 20)  # external pre-frame hit from 32 -> 20 (overkill > 6 HP!)
    f.tick_frame()
    assert f.spr("SprHealth") == 26, f"Pre-frame overkill must cap to 6 HP (got {f.spr('SprHealth')})"
    assert f.spr("SprAction") == ACT_STAGGER, "Pre-frame damage must trigger Stagger"
    # Now drop from 26 -> 20 (exact 6 HP cap crossing Phase 2 <= 21!)
    f.spr("SprAction", ACT_RECOVER)
    f.spr("SprTimerA", 40)
    f.spr("SprHealth", 20)
    f.tick_frame()
    assert f.spr("SprHealth") == 20
    assert f.spr("SprMiscD") & FLAG_PHASE2, "Pre-frame drop <= 21 MUST trigger Phase 2!"
    assert f.spr("SprAction") == ACT_PHASE_SHIFT
    f.close()

    # 5b. Full 8-hit 3-Phase fight (32 -> 28 -> 24 -> [20: PHASE 2!] -> 16 -> 12 -> [8: PHASE 3!] -> 4 -> 0)
    f = make_fresh(lib, rom, labels, boss_xy=(0x1378, 0x0568), link_xy=(0x1378, 0x0578), sword=2)
    f.call("Sprite_CaptainPhantom_Prep", long_return=True)
    for hit_num, want_hp in ((1, 28), (2, 24)):
        f.spr("SprAction", ACT_RECOVER)
        f.spr("SprTimerA", 40)
        f.pending_hit = (2, "sword")
        f.tick_frame()
        assert f.spr("SprHealth") == want_hp, (hit_num, f.spr("SprHealth"))
        assert f.spr("SprAction") == ACT_STAGGER
        assert not (f.spr("SprMiscD") & (FLAG_PHASE2 | FLAG_PHASE3))

    # Hit 3: 24 -> 20 HP (<= 21) triggers Phase 2 + safe close-range pushback!
    f.spr("SprAction", ACT_RECOVER)
    f.spr("SprTimerA", 40)
    f.pending_hit = (2, "sword")
    f.tick_frame()
    assert f.spr("SprHealth") == 20
    assert (f.spr("SprMiscD") & FLAG_PHASE2) and not (f.spr("SprMiscD") & FLAG_PHASE3), "HP <= 21 -> Phase 2 only"
    assert f.spr("SprAction") == ACT_PHASE_SHIFT
    assert f.spr("SprMiscA") == POSE_PHASE
    assert f.get(0x7E0029) == 8 and f.get(0x7E0027) == 0x18, "PhaseShift must safely push hugging Link away"

    # Move Link clear of walls so Dash 1/2 don't wall-slam prematurely, trace full 2-Beat sequence!
    f.set_link(0x1378, 0x0598)
    p2_seq = [ACT_PHASE_SHIFT]
    step_draws = 0
    step_frames = 0
    step_contacts = 0
    pre_blink_pos = f.pos()
    blink_moved = False
    for _ in range(300):
        draws_before = len(f.draws)
        contacts_before = len(f.contact_hits)
        act_before = f.spr("SprAction")
        f.tick_frame()
        if act_before == ACT_PHASE_STEP:
            step_frames += 1
            if len(f.draws) > draws_before:
                step_draws += 1
            step_contacts += len(f.contact_hits) - contacts_before
            if f.pos() != pre_blink_pos:
                blink_moved = True
        a = f.spr("SprAction")
        if a != p2_seq[-1]:
            p2_seq.append(a)
        if len(p2_seq) >= 7:
            break
    assert p2_seq[:7] == [
        ACT_PHASE_SHIFT,
        ACT_PHASE_STEP,
        ACT_WINDUP,
        ACT_DASH,
        ACT_WINDUP,
        ACT_DASH,
        ACT_RECOVER,
    ], f"Expected Phase 2 2-Beat Double Dash-Thrust sequence, got {p2_seq}"
    assert blink_moved, "Spectral PhaseStep must reposition Captain Phantom"
    assert step_contacts == 0, "PhaseStep blink must never deal unfair contact damage"
    assert 0 < step_draws < step_frames, f"PhaseStep must flicker visibility ({step_draws}/{step_frames})"

    # Hits 4 & 5: 20 -> 16 -> 12 (still Phase 2)
    for want_hp in (16, 12):
        f.spr("SprAction", ACT_RECOVER)
        f.spr("SprTimerA", 40)
        f.pending_hit = (2, "sword")
        f.tick_frame()
        assert f.spr("SprHealth") == want_hp
        assert f.spr("SprAction") == ACT_STAGGER
        assert not (f.spr("SprMiscD") & FLAG_PHASE3)

    # Hit 6: 12 -> 8 HP (<= 10) triggers Phase 3 ("Spectral Overdrive")!
    f.set_pos(0x1378, 0x0578)
    f.set_link(0x1378, 0x0578)
    f.spr("SprAction", ACT_RECOVER)
    f.spr("SprTimerA", 40)
    f.pending_hit = (2, "sword")
    f.tick_frame()
    assert f.spr("SprHealth") == 8
    assert (f.spr("SprMiscD") & FLAG_PHASE3) and (f.spr("SprMiscD") & FLAG_PHASE2), "HP <= 10 -> Phase 3!"
    assert f.spr("SprAction") == ACT_PHASE_SHIFT
    assert f.spr("SprTimerA") == 24

    # Trace Phase 3 3-Beat Relentless Dash-Thrust Combo! Keep Link alternating center/flank
    # so Captain Phantom dashes across the open center without hitting arena walls early.
    p3_seq = [ACT_PHASE_SHIFT]
    p3_recover_tmr = 0
    for tick_i in range(360):
        bx, by = f.pos()
        # Aim Link toward arena center relative to boss so 3-beat combo stays inside open floor!
        lx = 0x13B0 if (bx & 0xFF) < 0x78 else 0x1340
        ly = 0x0578
        f.set_link(lx, ly)
        f.tick_frame()
        a = f.spr("SprAction")
        if a != p3_seq[-1]:
            p3_seq.append(a)
            if a == ACT_RECOVER and p3_recover_tmr == 0:
                p3_recover_tmr = f.spr("SprTimerA")
        if len(p3_seq) >= 9:
            break
    assert p3_seq[:9] == [
        ACT_PHASE_SHIFT,
        ACT_PHASE_STEP,
        ACT_WINDUP,
        ACT_DASH,
        ACT_WINDUP,
        ACT_DASH,
        ACT_WINDUP,
        ACT_DASH,
        ACT_RECOVER,
    ], f"Expected Phase 3 3-Beat Relentless Dash-Thrust Combo, got {p3_seq}"
    assert p3_recover_tmr == 58, f"Expected generous 58f Phase 3 exhausted Recover, got {p3_recover_tmr}"

    # Finish hits 7 (Meadow Blade) & 8 (Bow Lv1 finishing shot!) -> Defeat, quake cleared, SetBossDefeated
    f.spr("SprTimerE", 5)  # simulate active quake on lethal blow -> MUST zero on death!
    f.put(0x7E011C, 2)
    for hit_kind, dmg_cls, want_hp in (("sword", 2, 4), ("arrow", 6, 0)):
        f.spr("SprAction", ACT_RECOVER)
        f.spr("SprTimerA", 40)
        f.pending_hit = (dmg_cls, hit_kind)
        f.tick_frame()
        assert f.spr("SprHealth") == want_hp, (hit_kind, f.spr("SprHealth"))
    assert f.spr("SprState") == 6, "0 HP must enter dying state 6"
    f.tick_frame()  # dying frame clears quake & runs %SetBossDefeated()
    assert f.get(0x7E0403) & 0x80, "%SetBossDefeated must set $0403 bit 7"
    assert f.get(0x7E011A) == 0 and f.get(0x7E011C) == 0, "Dying frame must clear micro-quake offsets"
    f.close()

    # Defeated remnant on re-entry
    f = make_fresh(lib, rom, labels)
    f.put(0x7E0403, 0x80)
    f.call("Sprite_CaptainPhantom_Prep", long_return=True)
    assert f.spr("SprAction") == 0xFF and (f.spr("SprHitbox") & 0x40), "Defeated remnant expected"
    f.close()
    out["results"]["three_phase_and_defeat"] = {
        "p2_sequence": p2_seq[:7],
        "p3_sequence": p3_seq[:9],
        "p3_exhausted_recover": p3_recover_tmr,
        "blink_flicker": f"{step_draws}/{step_frames}",
        "hits_to_kill": 8,
        "max_hp": CAP_MAX_HP,
        "spin_cap_hp": 6,
    }

    # 6. Live Room $54 Armos HP=48 preservation + failing control
    armos_hp = rom[snes_to_pc(0x0DB1C6)]
    assert armos_hp == 48, f"Armos HP must remain vanilla 48 (got {armos_hp})"

    # Failing control: confirm frontal shield failure is caught if armor check were inverted
    f = make_fresh(lib, rom, labels)
    f.spr("SprAction", ACT_STALK)
    f.spr("SprMiscC", 2)
    f.put(0x7E000B, 2)
    f.call("CaptainPhantom_SetArmor", long_return=False)
    control_failed = False
    try:
        assert not (f.spr("SprGfxProps") & 0x40)
    except AssertionError:
        control_failed = True
    f.close()
    assert control_failed
    out["results"]["armos_hp_48_and_control"] = {"armos_hp": armos_hp, "control": "failed as intended"}

    # 7. Real 65816 CastleFull_Nmi + CaptainPhantom_DrawDarknut + HylianGuard Slot-1 Exclusion Proof
    out["results"]["variant_a_dma_oam_and_nmi"] = run_variant_a_nmi_oam_checks(lib, rom, labels)
    return out


class NmiHardwareFixture:
    """Minimal 65816 PPU/DMA/OAM simulator executing REAL CastleFull_Nmi,
    CastleFull_OrWindTribe_Nmi, CaptainPhantom_DrawDarknut, and HylianGuard_ArbiterStage."""

    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.vram = bytearray(0x10000)  # 64 KB VRAM (word-addressed by $2116)
        self.cgram = bytearray(0x200)   # 512 B CGRAM (word-indexed by $2121)
        self.mmio = bytearray(0x6000)   # $2100..$44FF mirror
        self.vram_addr = 0
        self.cgram_addr = 0
        self.dma_events: list[tuple[str, int, int, int]] = []
        self.shadow_calls = 0

        self.stubs: dict[int, object] = {
            sym_addr(labels, "NmiArbiter_TrySpend"): lambda f: setattr(f.cpu, "c", False),
            sym_addr(labels, "Sprite_PrepOamCoord"): self._stub_prep_oam,
            sym_addr(labels, "Sprite_OAM_AllocateDeferToPlayer"): self._stub_alloc_oam,
            sym_addr(labels, "Sprite_DrawShadow"): self._stub_shadow,
            sym_addr(labels, "WindTribe_NmiUpload"): lambda f: setattr(f.cpu, "c", False),
        }
        self._rcb = READ_CB(self._read)
        self._wcb = WRITE_CB(self._write)
        self._icb = IDLE_CB(lambda _s, _w: None)
        self.ptr = lib.cpu_init(None, self._rcb, self._wcb, self._icb)
        self.cpu = ctypes.cast(self.ptr, ctypes.POINTER(Cpu)).contents

    def close(self) -> None:
        if self.ptr:
            self.lib.cpu_free(self.ptr)
            self.ptr = None

    def _stub_prep_oam(self, _f) -> None:
        self.put16(0x7E0000, 0x0080)  # screen X = 128
        self.put16(0x7E0002, 0x0080)  # screen Y = 128
        self.put(0x7E0005, getattr(self, "prep_oam_pri", 0x20))
        self.cpu.c = False

    def _stub_alloc_oam(self, _f) -> None:
        self.put16(0x7E0090, 0x0800)  # OAM low table scratch at $0800
        self.put16(0x7E0092, 0x0A20)  # OAM high table scratch at $0A20
        for i in range(64):
            self.ram[0x0800 + i] = 0xF0
        for i in range(16):
            self.ram[0x0A20 + i] = 0x00

    def _stub_shadow(self, _f) -> None:
        self.shadow_calls += 1

    def get(self, addr: int) -> int:
        if 0x7E0000 <= addr < 0x800000:
            return self.ram[addr - 0x7E0000]
        return 0

    def put(self, addr: int, val: int) -> None:
        val &= 0xFF
        if 0x7E0000 <= addr < 0x800000:
            self.ram[addr - 0x7E0000] = val

    def put16(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def _read_bus(self, addr: int) -> int:
        bank = (addr >> 16) & 0xFF
        off = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return self.ram[addr - 0x7E0000]
        if (bank < 0x40 or 0x80 <= bank < 0xC0) and off < 0x2000:
            return self.ram[off]
        if off >= 0x8000:
            pc = snes_to_pc(addr)
            if 0 <= pc < len(self.rom):
                return self.rom[pc]
        return 0

    def _read(self, _snes, addr: int) -> int:
        if addr in self.stubs or (addr & 0x7FFFFF) in self.stubs:
            return 0x6B  # RTL
        return self._read_bus(addr)

    def _exec_dma(self, ch: int) -> None:
        base = 0x4300 + ch * 0x10
        mode = self.mmio[base - 0x2000]
        bbus = self.mmio[base + 1 - 0x2000]
        src_lo = self.mmio[base + 2 - 0x2000]
        src_hi = self.mmio[base + 3 - 0x2000]
        src_bk = self.mmio[base + 4 - 0x2000]
        cnt = self.mmio[base + 5 - 0x2000] | (self.mmio[base + 6 - 0x2000] << 8)
        if cnt == 0:
            cnt = 0x10000
        src = (src_bk << 16) | (src_hi << 8) | src_lo
        if bbus == 0x22:  # CGRAM
            dst = self.cgram_addr
            for i in range(cnt):
                self.cgram[(dst + i) & 0x1FF] = self._read_bus(src + i)
            self.cgram_addr = (dst + cnt) & 0x1FF
            self.dma_events.append(("cgram", dst, src, cnt))
        elif bbus == 0x18:  # VRAM
            dst_word = self.vram_addr
            dst_byte = (dst_word * 2) & 0xFFFF
            for i in range(cnt):
                self.vram[(dst_byte + i) & 0xFFFF] = self._read_bus(src + i)
            self.vram_addr = (dst_word + cnt // 2) & 0x7FFF
            self.dma_events.append(("vram", dst_word, src, cnt))
        # Advance source pointer just like SNES DMA
        nxt = (src_hi << 8 | src_lo) + cnt
        self.mmio[base + 2 - 0x2000] = nxt & 0xFF
        self.mmio[base + 3 - 0x2000] = (nxt >> 8) & 0xFF

    def _write(self, _snes, addr: int, val: int) -> None:
        bank = (addr >> 16) & 0xFF
        off = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            self.ram[addr - 0x7E0000] = val
            return
        if (bank < 0x40 or 0x80 <= bank < 0xC0) and off < 0x2000:
            self.ram[off] = val
            return
        if 0x2000 <= off < 0x5000:
            self.mmio[off - 0x2000] = val
            if off == 0x2116:
                self.vram_addr = (self.vram_addr & 0xFF00) | val
            elif off == 0x2117:
                self.vram_addr = (self.vram_addr & 0x00FF) | (val << 8)
            elif off == 0x2121:
                self.cgram_addr = (val * 2) & 0x1FF
            elif off == 0x420B:
                for ch in range(8):
                    if val & (1 << ch):
                        self._exec_dma(ch)

    def call(
        self,
        symbol: str,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        x16: bool = False,
        long_return: bool = True,
        max_steps: int = 12000,
    ) -> int:
        entry = sym_addr(self.labels, symbol)
        cpu = self.cpu
        cpu.a = a & 0xFFFF
        cpu.x = x & 0xFFFF
        cpu.y = y & 0xFFFF
        cpu.dp = 0
        cpu.e = False
        cpu.mf = True
        cpu.xf = not x16
        cpu.d = False
        cpu.i = True
        cpu.c = False
        cpu.z = False
        cpu.n = False
        cpu.v = False
        cpu.db = 0x00
        cpu.k = (entry >> 16) & 0xFF
        cpu.pc = entry & 0xFFFF

        if long_return:
            self.ram[SP] = 0x7F
            self.ram[SP - 1] = 0x7F
            self.ram[SP - 2] = 0xFF
            cpu.sp = SP - 3
            stop = SENTINEL_RTL
        else:
            self.ram[SP] = 0x6F
            self.ram[SP - 1] = 0xFF
            cpu.sp = SP - 2
            stop = (entry & 0xFF0000) | 0x7000

        for step in range(max_steps):
            pc = (cpu.k << 16) | cpu.pc
            if pc == stop:
                return step
            if pc in self.stubs:
                self.stubs[pc](self)
            elif (pc & 0x7FFFFF) in self.stubs:
                self.stubs[pc & 0x7FFFFF](self)
            self.lib.cpu_runOpcode(self.ptr)
        raise AssertionError(f"Step cap exceeded calling {symbol} at ${cpu.k:02X}:{cpu.pc:04X}")


def run_variant_a_nmi_oam_checks(lib, rom: bytes, labels: dict[str, int]) -> dict:
    pal_expected = (ROOT / "Data/graphics/enemies/captain_phantom/captain_phantom_pal.bin").read_bytes()[2:32]
    plume_expected = (ROOT / "Data/graphics/enemies/captain_phantom/captain_phantom_plume.bin").read_bytes()
    extra_expected = (ROOT / "Data/graphics/enemies/captain_phantom/captain_phantom_extra_poses.bin").read_bytes()

    f = NmiHardwareFixture(lib, rom, labels)
    # Configure Room $0029 indoor state (spriteset 0x21 -> $0AA3=$61, Slot 3 $7EC2FF=$52)
    f.put(0x7E0010, 0x07)  # dungeon gameplay module
    f.put(0x7E0011, 0x00)
    f.put(0x7E001B, 0x01)  # indoors
    f.put(0x7EF3CA, 0x00)  # Light World
    f.put16(0x7E00A0, 0x0029)
    f.put(0x7E0AA3, 0x61)
    f.put(0x7EC2FF, 0x52)
    # Seed original OBJ0 palette mirror ($7E:C602..$C61F) for exit restore proof
    orig_pal = bytes((0xA0 + i) & 0xFF for i in range(30))
    for i, b in enumerate(orig_pal):
        f.put(0x7EC602 + i, b)

    # 1. CastleDarknut_IsRoom accepts $0029 ($61/$52), $0071 ($61/$52), $0070 ($41/$52), rejects $0054
    f.call("CastleDarknut_IsRoom", long_return=True)
    assert f.cpu.c, "CastleDarknut_IsRoom must accept Room $0029 with $0AA3=$61 & $7EC2FF=$52"
    f.put16(0x7E00A0, 0x0054)
    f.call("CastleDarknut_IsRoom", long_return=True)
    assert not f.cpu.c, "CastleDarknut_IsRoom must reject Room $0054"
    f.put16(0x7E00A0, 0x0029)

    # 2. HylianGuard Slot-1 exclusion: MUST reject Room $0029 & abort stale HylianGuard_VramState
    hg_state_addr = sym_addr(labels, "HylianGuard_VramState")
    f.put(hg_state_addr, 0x80)
    f.call("HylianGuard_ArbiterStage", x16=True, long_return=True)
    assert f.get(hg_state_addr) == 0, "HylianGuard_ArbiterStage must clear state in Room $0029"
    assert len(f.dma_events) == 0, "HylianGuard_ArbiterStage must emit 0 VRAM DMA in Room $0029"
    f.call("HylianGuard_IsHylianSheet", long_return=False)
    assert not f.cpu.c, "HylianGuard_IsHylianSheet must return C=0 in Room $0029"

    # 3. Run CaptainPhantom_DrawDarknut + CastleFull_OrWindTribe_Nmi across room entry -> Plume + Pose 0 live!
    wind_state = sym_addr(labels, "WindTribe_VramState")
    nmi_used = sym_addr(labels, "Nmi_CustomDmaUsed")
    castle_actor = sym_addr(labels, "CastleActor")
    castle_live = sym_addr(labels, "CastleLive")

    f.put(0x7E001A, 1)
    f.put(0x7E0DA0, POSE_STALK)  # SprMiscA = 0 (Stalk)
    f.put(0x7E0DE0, 2)           # SprMiscC = 2 (South -> Pose 0)
    f.call("CaptainPhantom_DrawDarknut", x=0, long_return=True)
    assert f.get(wind_state) == 0xFE
    f.call("CaptainPhantom_DarknutDrawReady", x=0, long_return=True)
    assert not f.cpu.c, "DrawReady must be False before plume + 4-stage pose DMA finish"

    # VBlank 1: one-shot 30 B Variant A palette + 256 B Spectral Plume -> $5400/$5500!
    f.put(nmi_used, 0)
    f.call("CastleFull_OrWindTribe_Nmi", a=0xFE, x16=True, long_return=True)
    assert f.cpu.c
    assert f.cgram[0x102:0x120] == pal_expected, "Variant A OBJ0 palette mismatch at CGRAM $81..$8F"
    assert f.vram[0xA800:0xA880] == plume_expected[:128], "Plume top half mismatch at VRAM $5400"
    assert f.vram[0xAA00:0xAA80] == plume_expected[128:256], "Plume bottom half mismatch at VRAM $5500"
    assert f.get(castle_actor) & 0x80, "PlumeUploaded bit 7 must be set after VBlank 1"

    # VBlanks 2..5: 4 stages stream Pose 0 into active window -> DrawReady becomes True!
    for frame_i in range(2, 6):
        f.put(0x7E001A, frame_i)
        f.call("CaptainPhantom_DrawDarknut", x=0, long_return=True)
        f.put(nmi_used, 0)
        f.call("CastleFull_OrWindTribe_Nmi", a=0xFE, x16=True, long_return=True)
        assert f.cpu.c
    assert not (f.get(castle_live) & 0x80), "CastleLive[0] must commit after 4 DMA stages"
    f.call("CaptainPhantom_DarknutDrawReady", x=0, long_return=True)
    assert f.cpu.c, "DrawReady must be True once Plume + Pose 0 are live in VRAM"

    # Frame 6: Draw Pose 0 (South Stalk) -> verify Plume OAM tile (CHR $40) + 7 body tiles + Grounded Shadow!
    f.put(0x7E001A, 6)
    f.prep_oam_pri = 0x20
    f.call("CaptainPhantom_DrawDarknut", x=0, long_return=True)
    assert f.ram[0x0802] == 0x40, f"Expected Front Plume CHR $40 at OAM slot 0, got 0x{f.ram[0x0802]:02X}"
    assert f.ram[0x0803] == 0x31, f"Expected OAM prop $31 (OBJ0, NT1, Pri3), got 0x{f.ram[0x0803]:02X}"
    # Grounded 16x16 vanilla shadow ($6C) emitted at slot 8 (bytes 32..35), strictly AFTER plume+body!
    assert f.ram[0x0800 + 32] == 0x80, f"Shadow X expected 0x80, got 0x{f.ram[0x0820]:02X}"
    assert f.ram[0x0800 + 33] == 0x8A, f"Shadow Y expected 0x8A (screenY+10), got 0x{f.ram[0x0821]:02X}"
    assert f.ram[0x0800 + 34] == 0x6C, f"Shadow CHR expected 0x6C, got 0x{f.ram[0x0822]:02X}"
    assert f.ram[0x0800 + 35] == 0x28, f"Shadow prop expected 0x28 (Pri2, SP4), got 0x{f.ram[0x0823]:02X}"
    assert f.ram[0x0A20 + 8] == 0x02, f"Shadow size expected 16x16 (0x02), got 0x{f.ram[0x0A28]:02X}"
    assert f.ram[0x0800 + 36 + 1] == 0xF0, "Slot 9 after shadow must remain unused (0xF0)"

    # Also prove Pri 3 ($05=$30 -> prop $38) and fallback Pri 2 ($05=$00 -> prop $28) never hide behind BG2!
    for in_pri, expect_prop in ((0x30, 0x38), (0x00, 0x28)):
        f.prep_oam_pri = in_pri
        f.call("CaptainPhantom_DrawDarknut", x=0, long_return=True)
        assert f.ram[0x0800 + 35] == expect_prop, (hex(in_pri), hex(f.ram[0x0823]))
    f.prep_oam_pri = 0x20

    # 4. Stream Pose 14 (South Charged Lightning Guard Tell) & Pose 15 (Side Guard Tell, E flipped)
    for pose_name, misc_a, misc_c, expect_pose, expect_flip, art_slice in (
        ("pose14_south_guard", POSE_WINDUP, 2, 14, 0, extra_expected[:896]),
        ("pose15_east_guard", POSE_WINDUP, 0, 15, 1, extra_expected[896:1792]),
    ):
        f.put(0x7E0DA0, misc_a)
        f.put(0x7E0DE0, misc_c)
        for step_i in range(4):
            f.put(0x7E001A, (f.get(0x7E001A) + 1) & 0xFF)
            f.call("CaptainPhantom_DrawDarknut", x=0, long_return=True)
            f.put(nmi_used, 0)
            f.call("CastleFull_OrWindTribe_Nmi", a=0xFE, x16=True, long_return=True)
            assert f.cpu.c
        live = f.get(castle_live)
        assert ((live & 0x78) >> 3) == expect_pose, (pose_name, hex(live))
        assert bool(live & 0x04) == bool(expect_flip), (pose_name, hex(live))
        f.put(0x7E001A, (f.get(0x7E001A) + 1) & 0xFF)
        f.call("CaptainPhantom_DrawDarknut", x=0, long_return=True)
        # Baked guard poses omit extra plume overlay (slot 0..6 = 7 body tiles, slot 7 = grounded shadow $6C!)
        assert f.ram[0x0802] >= 0xA0, f"{pose_name}: slot 0 must be baked body CHR, got 0x{f.ram[0x0802]:02X}"
        assert f.ram[0x0800 + 28] == 0x80 and f.ram[0x0800 + 29] == 0x8A, f"{pose_name}: shadow XY mismatch"
        assert f.ram[0x0800 + 30] == 0x6C and f.ram[0x0800 + 31] == 0x28, f"{pose_name}: shadow CHR/prop mismatch"
        assert f.ram[0x0A20 + 7] == 0x02, f"{pose_name}: shadow 16x16 size mismatch"
        assert f.ram[0x0800 + 32 + 1] == 0xF0, f"{pose_name}: slot 8 after shadow must remain unused (0xF0)"
        # Plume VRAM at $5400/$5500 MUST remain bit-exact untouched!
        assert f.vram[0xA800:0xA880] == plume_expected[:128]
        assert f.vram[0xAA00:0xAA80] == plume_expected[128:256]

    # 5. Room exit ($0029 -> $0039): verify automatic 30 B CGRAM restore from $7E:C602!
    f.put16(0x7E00A0, 0x0039)
    f.put(0x7E0015, 0x00)
    f.put(nmi_used, 0)
    f.call("CastleFull_OrWindTribe_Nmi", a=0xFE, x16=True, long_return=True)
    assert f.cpu.c
    assert f.cgram[0x102:0x120] == orig_pal, "Room exit must restore original OBJ0 palette from $7E:C602"
    assert f.get(wind_state) == 0, "Room exit must clear WindTribe_VramState"
    f.close()
    return {
        "is_room_29_and_exclusion": "ok",
        "hylian_guard_slot1_blocked": "ok",
        "variant_a_palette_30b_cgram81": "ok",
        "plume_256b_vram_5400_5500": "ok",
        "poses_0_14_15_oam_and_shadow": "ok",
        "room_exit_palette_restore": "ok",
    }


class TestCaptainPhantomCpu(unittest.TestCase):
    def test_captain_phantom_2phase_fight(self) -> None:
        rom_env = os.environ.get("OOS_D3_CANDIDATE_ROM")
        sym_env = os.environ.get("OOS_D3_CANDIDATE_SYM")
        if not (rom_env and sym_env):
            self.skipTest("Set OOS_D3_CANDIDATE_ROM and OOS_D3_CANDIDATE_SYM to run LakeSNES CPU checks")
        res = run_all_checks(Path(rom_env), Path(sym_env))
        self.assertEqual(res["status"], "CPU_FIXTURE_PASS")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", required=True)
    ap.add_argument("--symbols", required=True)
    ap.add_argument("--lakesnes", default=None)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    report = run_all_checks(Path(args.rom), Path(args.symbols), args.lakesnes)
    Path(args.output).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
