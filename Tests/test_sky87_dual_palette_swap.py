#!/usr/bin/env python3
"""Compiled Asar + 65816 LakeSnes tests for OW $87 D8-Beaten Dual-State Palette Swap.

Verifies Overworld/aux_palette_extension.asm (Bank $45, 0 B Bank $2B delta):
  - Outdoors on OW $87 ($1B == $00, $8A == $87):
      - Unbeaten D8 (Crystals & !Crystal_D8_Sky == 0): selects Aux1=$27, Aux2=$28
        (Twilight Purple — Abyssal Aether Bleed).
      - Beaten D8   (Crystals & !Crystal_D8_Sky != 0): selects Aux1=$29, Aux2=$2A
        (Royal Gold & Azure — Cleansed Aeranima Spire).
  - Un-staged ROM safety: when Bank $45 $27..$2A are zeroed, falls back cleanly to $0AB4/$0AB5.
  - Zero impact on non-$87 maps ($85 Wind Tribe, $86 Loomi, $8F Sky Hub) and indoors ($1B != 0).
"""
from __future__ import annotations

import os
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUX_ASM = (ROOT / "Overworld/aux_palette_extension.asm").read_text(encoding="utf-8")
ASAR_BIN = os.environ.get("ASAR_BIN") or shutil.which("asar") or "/Users/scawful/src/third_party/asar-repo/build/asar/bin/asar"
LAKESNES_DIR = Path(os.environ.get("LAKESNES_DIR", "/Users/scawful/src/hobby/LakeSnes"))

sys.path.insert(0, str(ROOT / "Tests"))
from d4_compiled_fight_check import Fixture  # noqa: E402
from test_special_ow_quality import _assemble, _compile_lakesnes, _run_call, snes_to_pc  # noqa: E402


def _make_distinct_aux_record(seed: int) -> bytes:
    """Create a 42-byte (21 BGR555 words) Bank $45 Aux palette record with distinct non-zero words."""
    words = [((seed & 0x1F) << 10) | (((i + 1) & 0x1F) << 5) | ((seed + i + 1) & 0x1F) for i in range(21)]
    return struct.pack("<21H", *words)


def _read_aux_rows_from_wram(f: Fixture, base_off: int) -> list[int]:
    """Read 3 rows x 7 BGR555 words from $7EC300 + base_off (stride $20 bytes per row)."""
    words: list[int] = []
    for row in range(3):
        row_addr = 0x7EC300 + base_off + row * 0x20
        for col in range(7):
            lo = f.ram[(row_addr + col * 2) & 0x1FFFF]
            hi = f.ram[(row_addr + col * 2 + 1) & 0x1FFFF]
            words.append(lo | (hi << 8))
    return words


class Sky87DualPaletteSourceTests(unittest.TestCase):
    def test_bank45_slot_addresses_and_d8_crystal_bit(self) -> None:
        self.assertIn("!SKY87_AUX1_UNBEATEN      = $0027", AUX_ASM)
        self.assertIn("!SKY87_AUX2_UNBEATEN      = $0028", AUX_ASM)
        self.assertIn("!SKY87_AUX1_BEATEN        = $0029", AUX_ASM)
        self.assertIn("!SKY87_AUX2_BEATEN        = $002A", AUX_ASM)
        self.assertIn("LDA.l Crystals : AND.w #!Crystal_D8_Sky", AUX_ASM)
        self.assertIn("assert pc() <= $45F400", AUX_ASM)
        # Verify exact Bank $45 record byte addresses: $45F900 + (idx - $14) * 42
        self.assertEqual(0x45F900 + (0x27 - 0x14) * 42, 0x45FC1E)
        self.assertEqual(0x45F900 + (0x28 - 0x14) * 42, 0x45FC48)
        self.assertEqual(0x45F900 + (0x29 - 0x14) * 42, 0x45FC72)
        self.assertEqual(0x45F900 + (0x2A - 0x14) * 42, 0x45FC9C)


@unittest.skipUnless(
    Path(ASAR_BIN).is_file() and (LAKESNES_DIR / "snes/cpu.c").is_file(),
    "asar or LakeSnes C sources unavailable",
)
class Sky87DualPaletteCompiledTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos_sky87_pal_")
        tmp_dir = Path(cls._tmp.name)
        cls.lib = _compile_lakesnes(tmp_dir)

        # Build a 4 MiB synthetic LoROM with exact vanilla entry signatures + Bank $45 table.
        rom = bytearray(0x400000)
        # Vanilla entry preimages checked by Overworld/aux_palette_extension.asm asserts:
        struct.pack_into("<IB", rom, snes_to_pc(0x1BEEA8), 0xB8AE21C2, 0x0A)
        struct.pack_into("<IB", rom, snes_to_pc(0x1BEEC7), 0xB3AD21C2, 0x0A)
        struct.pack_into("<IB", rom, snes_to_pc(0x1BEEE8), 0xB4AD21C2, 0x0A)
        struct.pack_into("<IB", rom, snes_to_pc(0x1BEF0C), 0xB5AD21C2, 0x0A)
        # Populate Bank $45 sentinel + distinct records for $17/$1E, $20/$21 (Loomi), $22/$23 (Wind Tribe),
        # and $27/$28 (Unbeaten $87) + $29/$2A (Beaten $87).
        cls.records: dict[int, bytes] = {}
        for idx, seed in (
            (0x17, 1), (0x1E, 2),
            (0x20, 3), (0x21, 4),
            (0x22, 5), (0x23, 6),
            (0x27, 11), (0x28, 12),
            (0x29, 21), (0x2A, 22),
        ):
            rec = _make_distinct_aux_record(seed)
            cls.records[idx] = rec
            pc = snes_to_pc(0x45F900 + (idx - 0x14) * 42)
            rom[pc : pc + 42] = rec
        rom[snes_to_pc(0x45FE3F)] = 0x55  # satisfy Aux ABI 1 completeness assert

        harness = f"""
lorom
!ENABLE_OW_AUX_EXTENSION = 1
!Crystal_D8_Sky = $80
Crystals = $7EF37A
struct TimeState $7E0732
  .SubColor: skip 2
endstruct

; Minimal stub tint sink: store raw 16-bit color word A into $7EC300,X (M=16, X=16).
org $1BF800
LoadDayNightPaletteEffect:
  STA.l $7EC300, X
  RTL
Oracle_ColorSubEffect:
  RTL

; Vanilla fallback stubs at $1BEEED (BG1 < $14) and $1BEF11 (BG2 < $14):
; Record selector A in $7E1F00 (BG1) / $7E1F02 (BG2) and return M=8, X=8.
org $1BEEED
  STA.l $7E1F00
  SEP #$30
  RTL
org $1BEF11
  STA.l $7E1F02
  SEP #$30
  RTL

incsrc "{ROOT / 'Overworld/aux_palette_extension.asm'}"
"""
        # Assemble populated ROM
        old_asar = os.environ.get("ASAR_BIN")
        os.environ["ASAR_BIN"] = ASAR_BIN
        try:
            import test_special_ow_quality as tsq
            tsq.ASAR_BIN = ASAR_BIN
            cls.rom_pop, cls.labels = _assemble(tmp_dir, "sky87_pop", bytearray(rom), harness)
            # Also build un-staged ROM where Bank $45 $27..$2A are zeroed (like base_rom.sfc)
            rom_unstaged = bytearray(rom)
            for idx in (0x27, 0x28, 0x29, 0x2A):
                pc = snes_to_pc(0x45F900 + (idx - 0x14) * 42)
                rom_unstaged[pc : pc + 42] = b"\x00" * 42
            cls.rom_unstaged, cls.labels_unstaged = _assemble(tmp_dir, "sky87_unstaged", rom_unstaged, harness)
        finally:
            if old_asar is None:
                os.environ.pop("ASAR_BIN", None)
            else:
                os.environ["ASAR_BIN"] = old_asar

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def _run_both_aux(
        self,
        rom: bytes,
        labels: dict[str, int],
        *,
        area: int,
        indoors: int,
        crystals: int,
        ab4: int,
        ab5: int,
    ) -> Fixture:
        f = Fixture(self.lib, rom, labels)
        f.put(0x7E001B, indoors)
        f.put(0x7E008A, area)
        f.put(0x7EF37A, crystals)
        f.put(0x7E0AB4, ab4)
        f.put(0x7E0AB5, ab5)
        f.word(0x7E0AA8, 0x0000)
        f.word(0x7E1F00, 0xFFFF)
        f.word(0x7E1F02, 0xFFFF)
        _run_call(f, labels["AuxPaletteBG1"], m16=False, x16=False, db=0x00)
        self.assertTrue(f.cpu.mf and f.cpu.xf, "AuxPaletteBG1 must exit M=8, X=8")
        _run_call(f, labels["AuxPaletteBG2"], m16=False, x16=False, db=0x00)
        self.assertTrue(f.cpu.mf and f.cpu.xf, "AuxPaletteBG2 must exit M=8, X=8")
        return f

    def test_sky87_unbeaten_selects_aux27_aux28(self) -> None:
        exp27 = list(struct.unpack("<21H", self.records[0x27]))
        exp28 = list(struct.unpack("<21H", self.records[0x28]))
        # Test both Crystals=$00 and Crystals=$7F (all D1-D7 beaten, D8 still unbeaten!)
        # and even if $0AB4/$0AB5 started at legacy $17/$1E or $29/$2A.
        for crystals, ab4, ab5 in ((0x00, 0x27, 0x28), (0x7F, 0x27, 0x28), (0x00, 0x17, 0x1E), (0x7F, 0x29, 0x2A)):
            f = self._run_both_aux(self.rom_pop, self.labels, area=0x87, indoors=0, crystals=crystals, ab4=ab4, ab5=ab5)
            self.assertEqual(_read_aux_rows_from_wram(f, 0x52), exp27, f"crystals=${crystals:02X}")
            self.assertEqual(_read_aux_rows_from_wram(f, 0xB2), exp28, f"crystals=${crystals:02X}")

    def test_sky87_beaten_selects_aux29_aux2a(self) -> None:
        exp29 = list(struct.unpack("<21H", self.records[0x29]))
        exp2a = list(struct.unpack("<21H", self.records[0x2A]))
        # Crystals bit 7 ($80) set — both solo $80 and all-8 $FF — with pset $19 ($27/$28) loaded!
        for crystals in (0x80, 0xFF):
            f = self._run_both_aux(self.rom_pop, self.labels, area=0x87, indoors=0, crystals=crystals, ab4=0x27, ab5=0x28)
            self.assertEqual(_read_aux_rows_from_wram(f, 0x52), exp29, f"crystals=${crystals:02X}")
            self.assertEqual(_read_aux_rows_from_wram(f, 0xB2), exp2a, f"crystals=${crystals:02X}")

    def test_sky87_unstaged_zero_bank45_falls_back_safely(self) -> None:
        exp17 = list(struct.unpack("<21H", self.records[0x17]))
        exp1e = list(struct.unpack("<21H", self.records[0x1E]))
        # Un-staged base_rom.sfc ($27..$2A zeroed): must NOT load zeros; falls back to $0AB4/$0AB5!
        for crystals in (0x00, 0x80):
            f = self._run_both_aux(
                self.rom_unstaged, self.labels_unstaged, area=0x87, indoors=0, crystals=crystals, ab4=0x17, ab5=0x1E
            )
            self.assertEqual(_read_aux_rows_from_wram(f, 0x52), exp17)
            self.assertEqual(_read_aux_rows_from_wram(f, 0xB2), exp1e)
            # Also verify vanilla < $14 fallback preserves selector and Carry=0
            f_van = self._run_both_aux(
                self.rom_unstaged, self.labels_unstaged, area=0x87, indoors=0, crystals=crystals, ab4=0x10, ab5=0x0E
            )
            self.assertEqual(f_van.ram[0x1F00] | (f_van.ram[0x1F01] << 8), 0x0010)
            self.assertEqual(f_van.ram[0x1F02] | (f_van.ram[0x1F03] << 8), 0x000E)

    def test_non_sky87_maps_and_indoors_unaffected(self) -> None:
        # Loomi ($86 -> $20/$21), Wind Tribe ($85 -> $22/$23), Sky Hub ($8F -> $17/$1E)
        for area, ab4, ab5 in ((0x86, 0x20, 0x21), (0x85, 0x22, 0x23), (0x8F, 0x17, 0x1E)):
            f = self._run_both_aux(self.rom_pop, self.labels, area=area, indoors=0, crystals=0xFF, ab4=ab4, ab5=ab5)
            self.assertEqual(_read_aux_rows_from_wram(f, 0x52), list(struct.unpack("<21H", self.records[ab4])))
            self.assertEqual(_read_aux_rows_from_wram(f, 0xB2), list(struct.unpack("<21H", self.records[ab5])))
        # Indoors ($1B=1) with $8A=$87 must also stay untouched!
        f_in = self._run_both_aux(self.rom_pop, self.labels, area=0x87, indoors=1, crystals=0xFF, ab4=0x17, ab5=0x1E)
        self.assertEqual(_read_aux_rows_from_wram(f_in, 0x52), list(struct.unpack("<21H", self.records[0x17])))
        self.assertEqual(_read_aux_rows_from_wram(f_in, 0xB2), list(struct.unpack("<21H", self.records[0x1E])))


if __name__ == "__main__":
    unittest.main()
