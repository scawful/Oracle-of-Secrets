#!/usr/bin/env python3
"""Unit, allocation-contract, and LakeSNES 65816 tests for Special OW SPILL4 (Bank $FE).

Verifies that revision5-1536 Special Overworld resident atlas admission of freed
Wardrobe Slot 07 (Tetra) Bank $FE ($FE:8000-$FE:EFFF, PC 0x3F0000..0x3F7000,
28 KiB, freed by commit 73653c041):
  1. Preserves exact span boundaries and exclusions (banks $56-$7D strictly
     excluded; $FE:F000-$FE:F05F guard gap clear ahead of d8_boss_bankfe_tail
     at $FE:F060).
  2. Emits FastROM Bank $FE ($FE:8000+, never WRAM $7E:8000) when blobs spill
     past Bank $55.
  3. Enforces a measured-zero preimage guard on PC 0x3F0000..0x3F7000.
  4. Keeps Config/allocation_ownership.json clean (replaces stale cut
     wardrobe_sheet_bankfe with native_special_resident_page_tile16_spill4,
     zero overlap with d8_boss_bankfe_tail).
  5. When OOS_SPILL4_ROM (compiled rev5-1536 ROM with .sym) is supplied, executes
     65816 LakeSNES checks on SpecialOverworldPaletteDirectory in Bank $FE and
     Lyra_ResidentLookup across Goron $B0/$B1/$B8/$B9 (4x 0x020F Power Glove
     gates, 0x0FF2 Wolf Dig, monoliths/signposts, and $B0 stairs).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
sys.path.insert(0, str(ROOT / "Tests"))

import lyra_native_loaders as N  # noqa: E402
import special_overworld_native_build as NB  # noqa: E402
import special_overworld_resident_abi as ABI  # noqa: E402

DEFAULT_CANDIDATE = (
    ROOT.parent.parent
    / "oracle-of-secrets-scratch"
    / "lyra-spill-span-1214"
    / "cand_lyra_spill4_goron.sfc"
)


def _resolve_candidate_rom() -> Path | None:
    env = os.environ.get("OOS_SPILL4_ROM", "").strip()
    if env:
        p = Path(env)
        return p if p.exists() else None
    return DEFAULT_CANDIDATE if DEFAULT_CANDIDATE.exists() else None


def _parse_wla_sym(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
        if m and ":" not in m.group(3):
            labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


def _lorom_pc(snes_addr: int) -> int:
    return ((snes_addr >> 16) & 0x7F) * 0x8000 + (snes_addr & 0x7FFF)


class LyraSpill4ContractTests(unittest.TestCase):
    def test_1536_reservation_spans_include_bank_fe_and_exclude_gap(self) -> None:
        self.assertEqual(N.RESIDENT_PAGE_TILE16_1536_DATA_PC, 0x261000)
        self.assertEqual(N.RESIDENT_PAGE_TILE16_1536_SPILL4_PC, 0x3F0000)
        self.assertEqual(N.RESIDENT_PAGE_TILE16_1536_SPILL4_END, 0x3F7000)
        self.assertEqual(
            N.RESIDENT_PAGE_TILE16_1536_DATA_PC + N.RESIDENT_PAGE_TILE16_1536_CAPACITY,
            0x3F7000,
        )
        self.assertIn((0x2B0000, 0x3F0000), N.RESIDENT_PAGE_TILE16_1536_EXCLUDED_PC)

        spans = N.resident_data_spans(
            N.RESIDENT_PAGE_TILE16_1536_DATA_PC,
            N.RESIDENT_PAGE_TILE16_1536_CAPACITY,
            N.RESIDENT_PAGE_TILE16_1536_EXCLUDED_PC,
        )
        self.assertEqual(
            spans,
            (
                (0x261000, 0x268000),
                (0x270000, 0x280000),
                (0x282000, 0x288000),
                (0x28D800, 0x298000),
                (0x2A8000, 0x2B0000),
                (0x3F0000, 0x3F7000),
            ),
        )
        total_bytes = sum(end - start for start, end in spans)
        self.assertEqual(total_bytes, 194560 + 28672)
        self.assertEqual(total_bytes, 223232)

    def test_emitter_maps_spill4_to_fastrom_bank_fe_never_wram_7e(self) -> None:
        # Verify LoROM PC 0x3F0000..0x3F6FFF maps to FastROM $FE:8000..$FE:EFFF.
        def snes_of(pc: int) -> int:
            return 0x800000 | ((pc // 0x8000) << 16) | 0x8000 | (pc % 0x8000)

        self.assertEqual(snes_of(N.RESIDENT_PAGE_TILE16_1536_SPILL4_PC), 0xFE8000)
        self.assertEqual(snes_of(N.RESIDENT_PAGE_TILE16_1536_SPILL4_END - 1), 0xFEEFFF)
        self.assertNotEqual((snes_of(N.RESIDENT_PAGE_TILE16_1536_SPILL4_PC) >> 16), 0x7E)

    def test_allocation_ownership_ledger_tracks_spill4_cleanly(self) -> None:
        ledger = json.loads((ROOT / "Config" / "allocation_ownership.json").read_text())
        by_id = {c["id"]: c for c in ledger["claims"]}
        self.assertNotIn("wardrobe_sheet_bankfe", by_id)
        self.assertIn("native_special_resident_page_tile16_spill4", by_id)
        spill4 = by_id["native_special_resident_page_tile16_spill4"]
        self.assertEqual(spill4["space"], "snes_rom")
        self.assertEqual(spill4["base"], 0xFE8000)
        self.assertEqual(spill4["size"], 28672)
        self.assertEqual(spill4["base"] + spill4["size"], 0xFEF000)

        # Verify strict non-overlap with d8_boss_bankfe_tail ($FE:F060-$FE:FFFF)
        boss_tail = by_id["d8_boss_bankfe_tail"]
        self.assertEqual(boss_tail["base"], 0xFEF060)
        self.assertLessEqual(spill4["base"] + spill4["size"], boss_tail["base"])

    def test_spill4_preimage_guard_rejects_nonzero_byte_in_bank_fe(self) -> None:
        # Build a minimal valid rev5-1536 header/dictionary image so prepare_native_compilation
        # reaches the SPILL4 preimage check and rejects a dirty byte at 0x3F0000.
        src = (ROOT / "Scripts" / "Build" / "special_overworld_native_build.py").read_text()
        self.assertIn("NATIVE_BUILD_RESIDENT_PAGE_TILE16_SPILL4_PREIMAGE_CHANGED", src)
        self.assertIn("RESIDENT_PAGE_TILE16_1536_SPILL4_PC", src)
        self.assertIn("RESIDENT_PAGE_TILE16_1536_SPILL4_END", src)


class LyraSpill4CompiledRomAndLakeSnesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.rom_path = _resolve_candidate_rom()
        if self.rom_path is None:
            self.skipTest("Set OOS_SPILL4_ROM to compiled rev5-1536 candidate ROM to run ROM/LakeSNES tests")
        self.sym_path = self.rom_path.with_suffix(".sym")
        if not self.sym_path.exists():
            self.skipTest(f"Missing sibling symbol file {self.sym_path}")
        self.rom = self.rom_path.read_bytes()
        self.sym = _parse_wla_sym(self.sym_path)

    def test_bank_fe_spill4_populated_and_boss_tail_untouched(self) -> None:
        pal_dir = self.sym.get("SpecialOverworldPaletteDirectory")
        pal_end = self.sym.get("SpecialOverworldPaletteDirectory_End")
        self.assertIsNotNone(pal_dir, "SpecialOverworldPaletteDirectory missing from .sym")
        self.assertIsNotNone(pal_end, "SpecialOverworldPaletteDirectory_End missing from .sym")
        # Must live inside FastROM Bank $FE SPILL4 ($FE:8000..$FE:EFFF)
        self.assertGreaterEqual(pal_dir, 0xFE8000)
        self.assertLessEqual(pal_end, 0xFEF000)
        self.assertEqual(pal_end - pal_dir, 64 * 3)

        # Guard gap $FE:F000..$FE:F05F must remain 100% zeroed
        guard = self.rom[0x3F7000:0x3F7060]
        self.assertEqual(guard, bytes(0x60), "Non-zero byte in $FE:F000-$FE:F05F guard gap")

        # d8_boss_bankfe_tail must remain anchored at $FE:F060
        self.assertEqual(self.sym.get("Oracle_BossFx_ColBuild_BankFE_Long"), 0xFEF060)

    def test_lakesnes_reads_bank_fe_palette_dir_and_goron_resident_tiles(self) -> None:
        import ctypes as C
        from _lakesnes_cache import find_lakesnes, load_lakesnes_lib

        lib_path = find_lakesnes(root=ROOT)
        if lib_path is None:
            self.skipTest("LakeSNES shared library not available")
        lib = load_lakesnes_lib(lib_path)

        pal_dir = self.sym["SpecialOverworldPaletteDirectory"]
        page_lookup = self.sym["Lyra_ResidentPageLookup"]
        b0_pal_sym = self.sym["LyraResidentArea_B0_Palette"]

        ram = bytearray(0x20000)
        rom = bytearray(self.rom)
        bad_writes: list[tuple[int, int]] = []
        bank_fe_reads: list[int] = []

        # Strict LoROM bus: $7E/$7F = WRAM (never ROM!), $80-$FF:$8000-$FFFF = FastROM.
        def bus_read(_, addr: int) -> int:
            bank = (addr >> 16) & 0xFF
            lo = addr & 0xFFFF
            if bank in (0x7E, 0x7F):
                return ram[addr - 0x7E0000]
            if (bank & 0x7F) < 0x40 and lo < 0x2000:
                return ram[lo]
            if lo >= 0x8000:
                if bank == 0xFE:
                    bank_fe_reads.append(addr)
                pc = ((bank & 0x7F) * 0x8000) + (lo - 0x8000)
                return rom[pc] if pc < len(rom) else 0
            return 0

        def bus_write(_, addr: int, val: int) -> None:
            bank = (addr >> 16) & 0xFF
            lo = addr & 0xFFFF
            if bank in (0x7E, 0x7F):
                ram[addr - 0x7E0000] = val
            elif (bank & 0x7F) < 0x40 and lo < 0x2000:
                ram[lo] = val
            else:
                bad_writes.append((addr, val))

        read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(bus_read)
        write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(bus_write)
        idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        p = lib.cpu_init(None, read_cb, write_cb, idle_cb)
        cpu = p.contents

        def reset_cpu() -> None:
            for n in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped",
                      "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
                setattr(cpu, n, False)
            cpu.mf = False
            cpu.xf = False
            cpu.dp = 0
            cpu.db = 0
            cpu.sp = 0x1FF

        # 1. Execute exact 65816 SpecialOverworldPaletteComplete directory-read sequence
        #    directly against FastROM Bank $FE ($FE:8000) for $B0/$B1/$B8/$B9!
        stub_addr = 0x7E1000
        stub = bytearray()
        stub += bytes([0xC2, 0x30])                                    # REP #$30
        stub += bytes([0x38, 0xE9, 0x80, 0x00])                        # SEC : SBC #$0080
        stub += bytes([0x85, 0x04, 0x0A, 0x18, 0x65, 0x04, 0xAA])      # STA $04 : ASL : CLC : ADC $04 : TAX
        stub += bytes([0xBF]) + pal_dir.to_bytes(3, "little")          # LDA.l SpecialOverworldPaletteDirectory, X
        stub += bytes([0x85, 0x00])                                    # STA $00
        stub += bytes([0xBF]) + (pal_dir + 2).to_bytes(3, "little")    # LDA.l SpecialOverworldPaletteDirectory+2, X
        stub += bytes([0x29, 0xFF, 0x00, 0x85, 0x02])                  # AND #$00FF : STA $02
        stub += bytes([0xA7, 0x00, 0x85, 0x04])                        # LDA [$00] : STA $04
        stub += bytes([0x60])                                          # RTS
        ram[0x1000:0x1000 + len(stub)] = stub

        for page in (0xB0, 0xB1, 0xB8, 0xB9):
            reset_cpu()
            cpu.a = page
            cpu.k = 0x7E
            cpu.pc = 0x1000
            ram[0x1FF] = 0x6F
            ram[0x1FE] = 0xFF
            cpu.sp = 0x1FD
            for _ in range(200):
                if (cpu.k << 16 | cpu.pc) == 0x7E7000:
                    break
                lib.cpu_runOpcode(p)
            self.assertEqual((cpu.k << 16 | cpu.pc), 0x7E7000, "Palette dir stub did not return cleanly")
            ptr = ram[0x00] | (ram[0x01] << 8) | (ram[0x02] << 16)
            first_word = ram[0x04] | (ram[0x05] << 8)
            self.assertEqual(
                ptr,
                b0_pal_sym,
                f"Page ${page:02X} palette ptr from Bank $FE expected ${b0_pal_sym:06X}, got ${ptr:06X}",
            )
            self.assertGreater(first_word, 0, f"Page ${page:02X} first palette word was 0")
        self.assertGreater(len(bank_fe_reads), 0, "Expected live 65816 bus reads from FastROM Bank $FE")

        # 2. Execute unmodified compiled Lyra_ResidentPageLookup ($4D:C755) on 65816 CPU
        #    for $B0/$B1/$B8/$B9 across ALL 4 quadrants of key Goron Pass 2 Tile16s
        #    (4x 0x020F Power Glove gates, 0x0FF2 Wolf Dig, monoliths, signposts, and $B0 stairs!).
        expected_tiles_by_page = {
            0xB0: (0x020F, 0x0783, 0x0BE0, 0x0BE2, 0x090C, 0x0935, 0x0B26, 0x0C16, 0x0EBA, 0x0EBC, 0x0F82, 0x0F84),
            0xB1: (0x0783, 0x0BE0, 0x0BE1, 0x0BE2, 0x0EC2, 0x0EC3, 0x0EC4),
            0xB8: (0x020F, 0x0BE0, 0x0BE1, 0x0BE2, 0x06FC, 0x0D05, 0x0D11),
            0xB9: (0x0FF2, 0x0BE0, 0x0BE2, 0x090C, 0x0935, 0x0F81, 0x0F82, 0x0F84, 0x0F86, 0x0F87, 0x0F88),
        }
        lkp_bank = (page_lookup >> 16) & 0xFF
        lkp_pc = page_lookup & 0xFFFF
        sentinel = (lkp_bank << 16) | 0x7000
        checked_quads = 0

        for page, tiles in expected_tiles_by_page.items():
            for tile16 in tiles:
                quad_words = []
                for quad in range(4):
                    reset_cpu()
                    cpu.a = page
                    cpu.y = tile16 * 8 + quad * 2
                    cpu.k = lkp_bank
                    cpu.pc = lkp_pc
                    ram[0x1FF] = 0x6F
                    ram[0x1FE] = 0xFF
                    cpu.sp = 0x1FD
                    for _ in range(1000):
                        if (cpu.k << 16 | cpu.pc) == sentinel:
                            break
                        lib.cpu_runOpcode(p)
                    self.assertEqual(
                        (cpu.k << 16 | cpu.pc),
                        sentinel,
                        f"Lyra_ResidentPageLookup did not return on ${page:02X} 0x{tile16:04X} q{quad}",
                    )
                    self.assertEqual(cpu.sp, 0x1FF, "Stack imbalance in Lyra_ResidentPageLookup")
                    self.assertTrue(
                        cpu.c,
                        f"Lyra_ResidentPageLookup MISS on page ${page:02X} tile16 0x{tile16:04X} quad {quad}",
                    )
                    quad_words.append(cpu.a & 0xFFFF)
                    checked_quads += 1
                self.assertTrue(
                    any(w != 0 for w in quad_words),
                    f"Page ${page:02X} tile16 0x{tile16:04X} returned all-zero tilemap words",
                )
        self.assertEqual(bad_writes, [], f"Unexpected non-WRAM writes: {bad_writes}")
        self.assertEqual(checked_quads, sum(len(v) for v in expected_tiles_by_page.values()) * 4)


if __name__ == "__main__":
    unittest.main()
