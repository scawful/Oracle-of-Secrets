#!/usr/bin/env python3
"""LakeSNES CPU regression test for Eon Abyss GBC boss DP-$0D clobber fixes.

Vanilla Sprite_CheckDamageFromPlayer ($06F2AA) calls Sprite_ProjectSpeedTowardsLink
on BOTH armored recoil and vulnerable recoil paths, which overwrites DP scratch $0D
(and nearby $0C/$0F). Previously all 4 Eon Abyss bosses saved SprHealth, X in $0D
across JSL Sprite_CheckDamageFromPlayer:
  1. BigTektite_Main       (Sprites/Bosses/abyss_big_tektite.asm)
  2. GbcDodongo_Main       (Sprites/Bosses/abyss_gbc_minibosses.asm)
  3. GbcKholdstare_Main    (Sprites/Bosses/abyss_gbc_minibosses.asm)
  4. GbcGleeok_Main        (Sprites/Bosses/abyss_gbc_minibosses.asm)

This harness runs the real assembled 65816 routines on LakeSNES with a
Sprite_CheckDamageFromPlayer stub that unconditionally clobbers:
  $7E000C = $EE, $7E000D = $DD, $7E000F = $FF
and verifies:
  - Armored hits preserve exact SprHealth (never overwritten by $DD), AND preserve
    the Carry flag returned by Sprite_CheckDamageFromPlayer so Dodongo's 3-hit
    bloat stagger and Kholdstare's 4-hit shell shatter work accurately.
  - Vulnerable non-hits do NOT trigger false flash/pain SFX when $0D != SprHealth.
  - Vulnerable hits trigger exact flash (SprDeath) + pain SFX ($21) and drop HP.
  - Lethal hits (HP -> 0) transition cleanly into each boss's dying state.
  - Stack pointer (SP) returns with exact 0-byte net delta on EVERY branch.

Usage:
  python3 Tests/test_abyss_boss_dp_clobber.py --rom path/to/oos168x.sfc --symbols path/to/oos168x.sym
"""
from __future__ import annotations

import argparse
import ctypes
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tests._lakesnes_cache import find_lakesnes, load_lakesnes_lib

SENTINEL_PC = 0x7000
SP_INIT = 0x1F00

SPR = {
    "SprDefl": 0x0CAA,
    "SprY": 0x0D00,
    "SprX": 0x0D10,
    "SprYH": 0x0D20,
    "SprXH": 0x0D30,
    "SprYSpeed": 0x0D40,
    "SprXSpeed": 0x0D50,
    "SprAction": 0x0D80,
    "SprFrame": 0x0D90,
    "SprMiscA": 0x0DA0,
    "SprMiscB": 0x0DB0,
    "SprState": 0x0DD0,
    "SprMiscC": 0x0DE0,
    "SprTimerA": 0x0DF0,
    "SprHealth": 0x0E50,
    "SprMiscD": 0x0E90,
    "SprDeath": 0x0EF0,
    "SprHeight": 0x0F70,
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


def load_lakesnes(path: str | None = None):
    return load_lakesnes_lib(path or find_lakesnes())


def snes_to_pc(addr: int) -> int:
    bank = (addr >> 16) & 0x7F
    off = addr & 0xFFFF
    return (bank << 15) | (off & 0x7FFF)


def parse_sym(path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    pat = re.compile(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)")
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = pat.match(line.strip())
        if m:
            addr = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
            labels[m.group(3)] = addr
    return labels


def sym_addr(labels: dict[str, int], name: str) -> int:
    for cand in (name, f"Oracle_{name}"):
        if cand in labels:
            return labels[cand]
    raise KeyError(f"Symbol {name!r} not found in .sym")


class AbyssBossFixture:
    def __init__(self, lib, rom: bytes, labels: dict[str, int], slot: int = 2):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.slot = slot
        self.ram = bytearray(0x20000)
        self.sfx: list[tuple[str, int]] = []
        self.next_dmg_carry = False
        self.next_dmg_amount = 0
        self.stubs: dict[int, tuple[bool, object]] = {}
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
        if (addr & 0xFFFF) < 0x2000 and ((addr >> 16) & 0x7F) < 0x40:
            return self.ram[addr & 0x1FFF]
        return 0

    def put(self, addr: int, val: int) -> None:
        v = val & 0xFF
        if 0x7E0000 <= addr < 0x800000:
            self.ram[addr - 0x7E0000] = v
        elif (addr & 0xFFFF) < 0x2000 and ((addr >> 16) & 0x7F) < 0x40:
            self.ram[addr & 0x1FFF] = v

    def spr(self, name: str, val: int | None = None) -> int:
        addr = 0x7E0000 + SPR[name] + self.slot
        if val is not None:
            self.put(addr, val)
        return self.get(addr)

    def _read(self, _snes, addr: int) -> int:
        bank = (addr >> 16) & 0xFF
        off = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return self.ram[((bank - 0x7E) << 16) | off]
        if (bank & 0x7F) < 0x40 and off < 0x2000:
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
            self.ram[((bank - 0x7E) << 16) | off] = val & 0xFF
        elif (bank & 0x7F) < 0x40 and off < 0x2000:
            self.ram[off] = val & 0xFF

    def _install_stubs(self) -> None:
        def stub_noop(_f: AbyssBossFixture) -> None:
            pass

        def stub_dmg_from_player(f: AbyssBossFixture) -> None:
            # Mirror vanilla Sprite_CheckDamageFromPlayer ($06F2AA) ->
            # Sprite_ProjectSpeedTowardsLink ($06E9B3/$06E9C1) clobbering DP $0D!
            f.put(0x7E000C, 0xEE)
            f.put(0x7E000D, 0xDD)
            f.put(0x7E000F, 0xFF)
            if f.next_dmg_amount > 0:
                hp = f.spr("SprHealth")
                f.spr("SprHealth", max(0, hp - f.next_dmg_amount))
            f.cpu.c = bool(f.next_dmg_carry)

        def stub_sfx2(f: AbyssBossFixture) -> None:
            f.sfx.append(("sfx2", f.cpu.a & 0xFF))

        def stub_sfx3(f: AbyssBossFixture) -> None:
            f.sfx.append(("sfx3", f.cpu.a & 0xFF))

        # Vanilla ALTTP routines (Core/symbols.asm) — register both LoROM & FastROM mirrors
        vanilla_long_stubs = {
            0x06F121: stub_noop,            # Sprite_CheckDamageToPlayer
            0x06F2AA: stub_dmg_from_player, # Sprite_CheckDamageFromPlayer
            0x0DBB7C: stub_sfx2,            # SpriteSFX_QueueSFX2WithPan
            0x0DBB8A: stub_sfx3,            # SpriteSFX_QueueSFX3WithPan
            0x06EA1A: stub_noop,            # Sprite_ProjectSpeedTowardsPlayer
            0x06E496: stub_noop,            # Sprite_CheckTileCollision
        }
        for addr, fn in vanilla_long_stubs.items():
            self.stubs[addr] = (True, fn)
            self.stubs[addr | 0x800000] = (True, fn)
        near_stubs = {
            "AbyssMiniBoss_MoveAndBounce": stub_noop,
            "AbyssBoss_ApplyPaletteForKind": stub_noop,
            "BigTektite_StateIdle": stub_noop,
            "BigTektite_StateTelegraph": stub_noop,
            "BigTektite_StateLeap": stub_noop,
            "BigTektite_StateLandShock": stub_noop,
        }
        for name, fn in near_stubs.items():
            for cand in (name, f"Oracle_{name}"):
                if cand in self.labels:
                    self.stubs[self.labels[cand] & 0xFFFFFF] = (False, fn)
                    break

    def call_near(self, symbol: str, *, max_steps: int = 2000) -> int:
        addr = sym_addr(self.labels, symbol)
        bank = (addr >> 16) & 0xFF
        pc = addr & 0xFFFF
        self.lib.cpu_reset(self.ptr, False)
        self.cpu.resetWanted = False
        self.cpu.irqWanted = False
        self.cpu.nmiWanted = False
        self.cpu.intWanted = False
        self.cpu.intDelay = False
        self.cpu.stopped = False
        self.cpu.waiting = False
        ret = (SENTINEL_PC - 1) & 0xFFFF
        self.ram[SP_INIT] = (ret >> 8) & 0xFF
        self.ram[SP_INIT - 1] = ret & 0xFF

        self.cpu.e = False
        self.cpu.mf = True
        self.cpu.xf = True
        self.cpu.a = 0
        self.cpu.x = self.slot
        self.cpu.y = 0
        self.cpu.dp = 0x0000
        self.cpu.db = 0x00
        self.cpu.k = bank
        self.cpu.pc = pc
        self.cpu.sp = SP_INIT - 2

        for steps in range(max_steps):
            full_pc = (self.cpu.k << 16) | self.cpu.pc
            if self.cpu.pc == SENTINEL_PC and self.cpu.k == bank:
                if self.cpu.sp != SP_INIT:
                    raise AssertionError(
                        f"{symbol} stack imbalance! expected SP=0x{SP_INIT:04X}, got 0x{self.cpu.sp:04X}"
                    )
                return steps
            if full_pc in self.stubs:
                is_long, fn = self.stubs[full_pc]
                fn(self)
                sp = self.cpu.sp
                if is_long:
                    lo = self.ram[(sp + 1) & 0x1FFF]
                    hi = self.ram[(sp + 2) & 0x1FFF]
                    kb = self.ram[(sp + 3) & 0x1FFF]
                    self.cpu.sp = (sp + 3) & 0xFFFF
                    self.cpu.pc = (((hi << 8) | lo) + 1) & 0xFFFF
                    self.cpu.k = kb
                else:
                    lo = self.ram[(sp + 1) & 0x1FFF]
                    hi = self.ram[(sp + 2) & 0x1FFF]
                    self.cpu.sp = (sp + 2) & 0xFFFF
                    self.cpu.pc = (((hi << 8) | lo) + 1) & 0xFFFF
                continue
            self.lib.cpu_runOpcode(self.ptr)
        raise RuntimeError(f"{symbol} exceeded {max_steps} steps at ${self.cpu.k:02X}:{self.cpu.pc:04X}")


def run_all_checks(rom_path: Path, sym_path: Path, lakesnes_path: str | None = None) -> dict:
    rom = rom_path.read_bytes()
    labels = parse_sym(sym_path)
    lib = load_lakesnes(lakesnes_path)
    results: dict[str, str] = {}

    # 1. BigTektite_Main (Sprites/Bosses/abyss_big_tektite.asm)
    f = AbyssBossFixture(lib, rom, labels)
    try:
        # 1a. Armored hit -> HP MUST stay 32 (NOT $DD = 221!)
        f.spr("SprAction", 0)
        f.spr("SprHeight", 0x20)
        f.spr("SprDefl", 0x04)
        f.spr("SprHealth", 32)
        f.next_dmg_carry = True
        f.next_dmg_amount = 4
        f.call_near("BigTektite_Main")
        assert f.spr("SprHealth") == 32, f"BigTektite armored HP corrupted: got {f.spr('SprHealth')} (expected 32)"

        # 1b. Vulnerable no-hit -> MUST NOT trigger false flash/SFX!
        f.sfx.clear()
        f.spr("SprDefl", 0x00)
        f.spr("SprDeath", 0x00)
        f.spr("SprHealth", 32)
        f.next_dmg_carry = False
        f.next_dmg_amount = 0
        f.call_near("BigTektite_Main")
        assert f.spr("SprHealth") == 32
        assert f.spr("SprDeath") == 0 and not f.sfx, f"BigTektite false hit flash/SFX on no-hit: death={f.spr('SprDeath')} sfx={f.sfx}"

        # 1c. Vulnerable credited hit -> HP 32 -> 28, flash=$18, SFX2=$21
        f.sfx.clear()
        f.next_dmg_carry = True
        f.next_dmg_amount = 4
        f.call_near("BigTektite_Main")
        assert f.spr("SprHealth") == 28
        assert f.spr("SprDeath") == 0x18 and ("sfx2", 0x21) in f.sfx

        # 1d. Lethal hit -> Action=$05 (BT_Act_Dying)
        f.spr("SprHealth", 4)
        f.next_dmg_carry = True
        f.next_dmg_amount = 4
        f.call_near("BigTektite_Main")
        assert f.spr("SprHealth") == 0 and f.spr("SprAction") >= 4
        results["big_tektite"] = "PASS (armored, no-hit, hit, lethal, stack=0)"
    finally:
        f.close()

    # 2. GbcDodongo_Main (Sprites/Bosses/abyss_gbc_minibosses.asm)
    f = AbyssBossFixture(lib, rom, labels)
    try:
        # 2a. Armored miss (C=0): HP stays 24, MiscB stays 0
        f.spr("SprAction", 0)
        f.spr("SprDefl", 0x04)
        f.spr("SprHealth", 24)
        f.spr("SprMiscB", 0)
        f.next_dmg_carry = False
        f.next_dmg_amount = 0
        f.call_near("GbcDodongo_Main")
        assert f.spr("SprHealth") == 24, f"Dodongo armored miss HP corrupted: got {f.spr('SprHealth')}"
        assert f.spr("SprMiscB") == 0, f"Dodongo Carry lost on armored miss: MiscB={f.spr('SprMiscB')}"

        # 2b. 3 armored hits (C=1): HP stays 24 across all 3, 3rd triggers bloat stagger!
        for hit_i in range(1, 4):
            f.sfx.clear()
            f.next_dmg_carry = True
            f.next_dmg_amount = 4
            f.call_near("GbcDodongo_Main")
            assert f.spr("SprHealth") == 24, f"Dodongo armored hit #{hit_i} HP corrupted: got {f.spr('SprHealth')}"
            if hit_i < 3:
                assert f.spr("SprMiscB") == hit_i
            else:
                assert f.spr("SprAction") == 2 and (f.spr("SprDefl") & 0x04) == 0 and ("sfx3", 0x22) in f.sfx

        # 2c. Bloated vulnerable: no-hit (no flash/SFX), hit (flash+SFX), lethal (Action=3)
        f.sfx.clear()
        f.spr("SprDeath", 0)
        f.next_dmg_carry = False
        f.next_dmg_amount = 0
        f.call_near("GbcDodongo_Main")
        assert f.spr("SprDeath") == 0 and not f.sfx, f"Dodongo false flash/SFX on no-hit: {f.sfx}"

        f.next_dmg_carry = True
        f.next_dmg_amount = 4
        f.call_near("GbcDodongo_Main")
        assert f.spr("SprHealth") == 20 and f.spr("SprDeath") == 0x14 and ("sfx2", 0x21) in f.sfx

        f.spr("SprHealth", 4)
        f.next_dmg_carry = True
        f.next_dmg_amount = 4
        f.call_near("GbcDodongo_Main")
        assert f.spr("SprHealth") == 0 and f.spr("SprAction") == 3
        results["gbc_dodongo"] = "PASS (armored 3-hit stagger + Carry, no-hit, hit, lethal, stack=0)"
    finally:
        f.close()

    # 3. GbcKholdstare_Main (Sprites/Bosses/abyss_gbc_minibosses.asm)
    f = AbyssBossFixture(lib, rom, labels)
    try:
        # 3a. Armored shell miss (C=0): HP stays 20, MiscB stays 0
        f.spr("SprAction", 0)
        f.spr("SprDefl", 0x04)
        f.spr("SprHealth", 20)
        f.spr("SprMiscB", 0)
        f.next_dmg_carry = False
        f.next_dmg_amount = 0
        f.call_near("GbcKholdstare_Main")
        assert f.spr("SprHealth") == 20, f"Kholdstare armored miss HP corrupted: got {f.spr('SprHealth')}"
        assert f.spr("SprMiscB") == 0

        # 3b. 4 shell hits (C=1): HP stays 20; hit 2 cracks shell (Frame=1); hit 4 shatters shell!
        for hit_i in range(1, 5):
            f.sfx.clear()
            f.next_dmg_carry = True
            f.next_dmg_amount = 4
            f.call_near("GbcKholdstare_Main")
            assert f.spr("SprHealth") == 20, f"Kholdstare shell hit #{hit_i} HP corrupted: got {f.spr('SprHealth')}"
            if hit_i == 2:
                assert f.spr("SprFrame") == 1
            elif hit_i == 4:
                assert f.spr("SprAction") == 1 and (f.spr("SprDefl") & 0x04) == 0 and ("sfx3", 0x22) in f.sfx

        # 3c. Vulnerable puff: no-hit, hit, lethal
        f.sfx.clear()
        f.spr("SprDeath", 0)
        f.next_dmg_carry = False
        f.next_dmg_amount = 0
        f.call_near("GbcKholdstare_Main")
        assert f.spr("SprDeath") == 0 and not f.sfx, f"Kholdstare false flash/SFX on no-hit: {f.sfx}"

        f.next_dmg_carry = True
        f.next_dmg_amount = 4
        f.call_near("GbcKholdstare_Main")
        assert f.spr("SprHealth") == 16 and f.spr("SprDeath") == 0x14 and ("sfx2", 0x21) in f.sfx

        f.spr("SprHealth", 4)
        f.next_dmg_carry = True
        f.next_dmg_amount = 4
        f.call_near("GbcKholdstare_Main")
        assert f.spr("SprHealth") == 0 and f.spr("SprAction") == 2
        results["gbc_kholdstare"] = "PASS (4-hit shell shatter + Carry, no-hit, hit, lethal, stack=0)"
    finally:
        f.close()

    # 4. GbcGleeok_Main (Sprites/Bosses/abyss_gbc_minibosses.asm)
    f = AbyssBossFixture(lib, rom, labels)
    try:
        # 4a. No-hit: HP stays 36, $0D=$DD -> MUST NOT trigger false flash/SFX!
        f.sfx.clear()
        f.spr("SprAction", 0)
        f.spr("SprHealth", 36)
        f.spr("SprDeath", 0)
        f.next_dmg_carry = False
        f.next_dmg_amount = 0
        f.call_near("GbcGleeok_Main")
        assert f.spr("SprHealth") == 36
        assert f.spr("SprDeath") == 0 and not f.sfx, f"Gleeok false flash/SFX when $0D clobbered: death={f.spr('SprDeath')} sfx={f.sfx}"

        # 4b. Hit: HP 36 -> 32 -> flash ($14) + pain SFX ($21)
        f.sfx.clear()
        f.next_dmg_carry = True
        f.next_dmg_amount = 4
        f.call_near("GbcGleeok_Main")
        assert f.spr("SprHealth") == 32 and f.spr("SprDeath") == 0x14 and ("sfx2", 0x21) in f.sfx

        # 4c. Lethal hit: HP 4 -> 0 -> Action=1
        f.spr("SprHealth", 4)
        f.next_dmg_carry = True
        f.next_dmg_amount = 4
        f.call_near("GbcGleeok_Main")
        assert f.spr("SprHealth") == 0 and f.spr("SprAction") == 1
        results["gbc_gleeok"] = "PASS (no-hit zero false flash, hit flash+SFX, lethal, stack=0)"
    finally:
        f.close()

    return {"status": "PASS", "clobber": {"$0C": "0xEE", "$0D": "0xDD", "$0F": "0xFF"}, "bosses": results}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", required=True)
    ap.add_argument("--symbols", required=True)
    ap.add_argument("--lakesnes", default=None)
    args = ap.parse_args()
    rep = run_all_checks(Path(args.rom), Path(args.symbols), args.lakesnes)
    print(json.dumps(rep, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
