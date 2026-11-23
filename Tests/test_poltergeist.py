#!/usr/bin/env python3
"""Asar + LakeSnes compiled 65816 tests for Sprite_Poltergeist ($EF)."""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

SPR_ACTION, SPR_FRAME = 0x0D80, 0x0D90
SPR_STATE, SPR_NBROAM = 0x0DD0, 0x0E40
SPR_TYPE, SPR_SUBTYPE = 0x0E20, 0x0E30
SPR_HITBOX, SPR_DEFL, SPR_MISCA = 0x0F60, 0x0CAA, 0x0DA0
DMG_CLASS = 0x0CF2
DMGTABLE_EF = 0x7F6EF0
EXPECTED_DMG_ROW = bytes([
    0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x02,
    0x01, 0x01, 0x00, 0x01, 0x01, 0x01, 0x03, 0x01,
])


def parse_sym(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
        if m and ":" not in m.group(3):
            labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


def lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


HARNESS_ASM = r"""
lorom
!DISABLE_ITEMS = 0
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"

incsrc "Core/structs.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

Sprite_CheckActive = $30FE00

; Seed $06:ED95..$06:ED97 (LDA #$00 : XBA) and leave $06:ED98..$06:ED9F untouched
; for poltergeist.asm's vanilla byte assertions and hook.
org $06ED95
Test_ApplyCalcDmg:
  LDA.b #$00
  XBA
org $06EDA0
.allow
  REP #$20
  ASL A
  ASL A
  ASL A
  ASL A
  ORA.w $0CF2
  PHX
  REP #$10
  TAX
  SEP #$20
  LDA.l $7F6000, X
  STA.b $02
  SEP #$10
  LDA.w $0CF2
  ASL A
  ASL A
  ASL A
  ORA.b $02
  TAX
  LDA.l DamageSubclassValue, X
  PLX
  RTL

org $0DB8F1
DamageSubclassValue:
  db $00, $01, $20, $FF, $FC, $FB, $00, $00 ; 0x00 - Boomerang
  db $00, $02, $40, $04, $00, $00, $00, $00 ; 0x01 - Sword 1
  db $00, $04, $40, $02, $03, $00, $00, $00 ; 0x02 - Sword 2
  db $00, $08, $40, $04, $00, $00, $00, $00 ; 0x03 - Sword 3
  db $00, $10, $40, $08, $00, $00, $00, $00 ; 0x04 - Sword 4
  db $00, $10, $40, $08, $00, $00, $00, $00 ; 0x05 - Sword 5
  db $00, $04, $40, $10, $00, $00, $00, $00 ; 0x06 - Arrow
  db $00, $FF, $40, $FF, $FC, $FB, $00, $00 ; 0x07 - Hookshot
  db $00, $04, $40, $FF, $FC, $FB, $20, $00 ; 0x08 - Bomb
  db $00, $64, $18, $64, $00, $00, $00, $00 ; 0x09 - Silver arrow
  db $00, $F9, $FA, $FF, $64, $00, $00, $00 ; 0x0A - Powder
  db $00, $08, $40, $FD, $04, $10, $00, $00 ; 0x0B - Fire rod
  db $00, $08, $40, $FE, $04, $00, $00, $00 ; 0x0C - Ice rod
  db $00, $10, $40, $FD, $00, $00, $00, $00 ; 0x0D - Bombos
  db $00, $FE, $40, $10, $00, $00, $00, $00 ; 0x0E - Ether
  db $00, $20, $40, $FF, $00, $00, $00, $FA ; 0x0F - Quake

org $308000
incsrc "Core/sprite_new_table.asm"

org $318000
incsrc "Sprites/Enemies/poltergeist.asm"
"""


def build_rom() -> tuple[bytes, dict[str, int], str]:
    asar = shutil.which("asar")
    if not asar:
        raise AssertionError("asar binary required")
    with tempfile.TemporaryDirectory(prefix="oos-poltergeist-asm-") as tmp:
        td = Path(tmp)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(HARNESS_ASM, encoding="utf-8")
        base = bytearray(0x200000)
        # Seed exact vanilla $06:ED98..$06:ED9F bytes asserted by poltergeist.asm.
        base[lorom_pc(0x06ED98) : lorom_pc(0x06ED98) + 8] = bytes([
            0xBD, 0x20, 0x0E, 0xC9, 0xD8, 0x90, 0x01, 0x6B,
        ])
        rom.write_bytes(base)
        res = subprocess.run(
            [asar, "--no-title-check", "-I" + str(ROOT), "--symbols=wla",
             f"--symbols-path={sym}", str(src), str(rom)],
            cwd=str(ROOT), capture_output=True, text=True, errors="replace",
        )
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        return rom.read_bytes(), parse_sym(sym), res.stdout + res.stderr


class Harness:
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.stubs: set[int] = set()
        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents
        for name in (
            "Sprite_CheckActive",
            "Sprite_PrepOamCoord",
            "Sprite_OAM_AllocateDeferToPlayer",
            "Sprite_MoveLong",
            "Sprite_CheckDamageFromPlayer",
            "Sprite_CheckDamageToPlayer",
            "Sound_SetSfx2PanLong",
            "Sprite_DrawShadow",
        ):
            if name in self.labels:
                self.stubs.add(self.labels[name])

    def addr(self, name: str) -> int:
        return self.labels[name]

    @staticmethod
    def ram_offset(addr: int) -> int | None:
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return addr - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def read(self, addr: int) -> int:
        if addr in self.stubs:
            return 0x6B
        off = self.ram_offset(addr)
        if off is not None:
            return self.ram[off]
        if addr & 0x8000:
            pc = lorom_pc(addr)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def write(self, addr: int, val: int) -> None:
        off = self.ram_offset(addr)
        if off is not None:
            self.ram[off] = val & 0xFF

    def get(self, addr: int) -> int:
        return self.read(addr)

    def put(self, addr: int, val: int) -> None:
        self.write(addr, val)

    def call(
        self,
        name: str,
        *,
        slot: int = 0,
        a: int = 0,
        db: int = 0,
        long: bool = True,
        limit: int = 20000,
    ) -> None:
        target = self.addr(name)
        cpu = self.cpu
        cpu.mf = True
        cpu.xf = True
        cpu.dp = 0
        cpu.x = slot & 0xFF
        cpu.y = 0
        cpu.a = a & 0xFFFF
        cpu.db = db & 0xFF
        for flag in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped"):
            setattr(cpu, flag, False)
        sp = 0x01FF
        if long:
            cpu.k = 0
            self.ram[sp] = 0x00
            self.ram[sp - 1] = 0x6F
            self.ram[sp - 2] = 0xFF
            cpu.sp = sp - 3
            sentinel = 0x007000
        else:
            cpu.k = (target >> 16) & 0xFF
            self.ram[sp] = 0x6F
            self.ram[sp - 1] = 0xFF
            cpu.sp = sp - 2
            sentinel = (cpu.k << 16) | 0x7000
        cpu.k = (target >> 16) & 0xFF
        cpu.pc = target & 0xFFFF
        for _ in range(limit):
            pc = (cpu.k << 16) | cpu.pc
            if pc == sentinel:
                if not cpu.mf or not cpu.xf:
                    raise AssertionError(f"width leak after {name}: mf={cpu.mf} xf={cpu.xf}")
                return
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"{name} hung at ${cpu.k:02X}:{cpu.pc:04X}")

    def reset(self) -> None:
        self.ram[:] = b"\x00" * len(self.ram)


class CompiledPoltergeistTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu, optional=True)
        if lib is None:
            raise AssertionError("LakeSnes cpu.c not found")
        cls.rom, cls.labels, _ = build_rom()
        cls.lib = lib

    def harness(self) -> Harness:
        return Harness(self.lib, self.rom, self.labels)

    def test_prep_populates_dmgtable_across_subtypes_and_preserves_x(self):
        h = self.harness()
        cases = (
            (0x00, 0x01, 23, 0x06),   # Chair
            (0x10, 0x00, 0, 0x06),    # PictureFrame
            (0x11, 0x02, 0x07, 0x08), # Axe
        )
        for subtype, exp_action, exp_frame, exp_oam in cases:
            h.reset()
            slot = 3
            h.put(SPR_SUBTYPE + slot, subtype)
            h.put(SPR_MISCA + slot, 0x77)
            h.call("Sprite_Poltergeist_Prep", slot=slot)
            self.assertEqual(h.cpu.x & 0xFF, slot)
            self.assertEqual(bytes(h.get(DMGTABLE_EF + i) for i in range(16)), EXPECTED_DMG_ROW)
            self.assertEqual(h.get(SPR_ACTION + slot), exp_action)
            self.assertEqual(h.get(SPR_FRAME + slot), exp_frame)
            self.assertEqual(h.get(SPR_NBROAM + slot), exp_oam)
            if subtype == 0x10:
                self.assertEqual(h.get(SPR_MISCA + slot), 0x00)

    def test_allow_dmgtable_gate_admits_under_d8_and_ef_only(self):
        h = self.harness()
        for spr_id in (0x41, 0xB4, 0xD7, 0xEF):
            h.reset()
            h.put(SPR_TYPE + 2, spr_id)
            h.call("Poltergeist_AllowDmgTable", slot=2, a=0x00FF, db=0x06)
            self.assertFalse(h.cpu.c, f"${spr_id:02X} should be admitted (C=0)")
            self.assertEqual(h.cpu.a & 0xFF, spr_id)
            self.assertEqual((h.cpu.a >> 8) & 0xFF, 0x00)
            self.assertEqual(h.cpu.x & 0xFF, 2)

        for spr_id in (0xD8, 0xEC, 0xEE, 0xF0, 0xF2):
            h.reset()
            h.put(SPR_TYPE + 2, spr_id)
            h.call("Poltergeist_AllowDmgTable", slot=2, a=0x00FF, db=0x06)
            self.assertTrue(h.cpu.c, f"${spr_id:02X} should stay rejected (C=1)")
            self.assertEqual(h.cpu.x & 0xFF, 2)

    def test_end_to_end_calculated_damage_against_poltergeist_and_non_ef_high_ids(self):
        h = self.harness()
        slot = 4
        expected_by_class = (
            (0x00, 0x01),  # Boomerang -> 1
            (0x01, 0x02),  # Fighter Sword -> 2
            (0x06, 0x04),  # Arrow -> 4
            (0x07, 0x40),  # Hookshot -> $40
            (0x08, 0x04),  # Bomb -> 4
            (0x0A, 0x00),  # Powder -> immune
            (0x0B, 0x08),  # Fire Rod -> 8
            (0x0C, 0x08),  # Ice Rod -> 8 (never freeze)
            (0x0D, 0x10),  # Bombos -> 16
            (0x0E, 0x10),  # Ether -> $10 (direct damage, never freeze)
            (0x0F, 0x20),  # Quake -> $20
        )
        for dmg_cls, exp_dmg in expected_by_class:
            h.reset()
            h.put(SPR_SUBTYPE + slot, 0x00)
            h.put(SPR_TYPE + slot, 0xEF)
            h.call("Sprite_Poltergeist_Prep", slot=slot)
            h.put(DMG_CLASS, dmg_cls)
            h.call("Test_ApplyCalcDmg", slot=slot, db=0x06)
            self.assertEqual(h.cpu.a & 0xFF, exp_dmg, f"class ${dmg_cls:02X}")
            self.assertEqual(h.cpu.x & 0xFF, slot)

        # Heart ($D8) and Goron ($F2) must exit at $06ED9F with A = spr_id and never index DMGTABLE.
        for non_ef in (0xD8, 0xF2):
            h.reset()
            for i in range(16):
                h.put(0x7F6000 + non_ef * 16 + i, 0x01)
            h.put(SPR_TYPE + slot, non_ef)
            h.put(DMG_CLASS, 0x06)
            h.call("Test_ApplyCalcDmg", slot=slot, db=0x06)
            self.assertEqual(h.cpu.a & 0xFF, non_ef)
            self.assertEqual(h.cpu.x & 0xFF, slot)


if __name__ == "__main__":
    unittest.main()
