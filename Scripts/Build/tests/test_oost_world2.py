"""Unit tests for OOST v1 World-2 ($80-$BF) split-16K Tile16 bank support."""
from __future__ import annotations

import hashlib
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
sys.path.insert(0, str(ROOT / "Scripts" / "Overworld"))
sys.path.insert(0, str(ROOT / "Scripts" / "Build" / "tests"))

import abyss_tile16_manager as mgr
import lyra_native_loaders as N
import special_overworld_resources as R
import test_special_overworld_resident_kernel as RK

ASSEMBLER = shutil.which("asar")


class OostWorld2UnitTest(unittest.TestCase):
    def _base_rom(self) -> bytearray:
        rom = bytearray(0x400000)
        # Write recognizable Tile16 defs in $3D:8000 (PC 0x1E8000)
        w0_pc = 0x1E8000
        struct.pack_into("<4H", rom, w0_pc + 0x010 * 8, 0x0101, 0x0102, 0x0103, 0x0104)
        struct.pack_into("<4H", rom, w0_pc + 0x900 * 8, 0x0901, 0x0902, 0x0903, 0x0904)
        return rom

    def test_read_oost_world2_table_states(self) -> None:
        rom = self._base_rom()
        self.assertIsNone(N.read_oost_world2_table(bytes(rom)))

        # World 1 active only -> World 2 still None
        mgr.write_oost_header(rom, active=True, split_16k=True, world2_active=False)
        self.assertIsNone(N.read_oost_world2_table(bytes(rom)))

        # World 1 + World 2 split-16K active -> returns concatenated 32 KiB table
        mgr.write_oost_header(
            rom, active=True, split_16k=True, world2_active=True, world2_split_16k=True
        )
        lo_pc = N.pc(0x21C000)
        hi_pc = N.pc(0x24C000)
        struct.pack_into("<4H", rom, lo_pc + 0x010 * 8, 0x1111, 0x1112, 0x1113, 0x1114)
        struct.pack_into("<4H", rom, hi_pc + (0x900 - 0x800) * 8, 0x2221, 0x2222, 0x2223, 0x2224)

        w2 = N.read_oost_world2_table(bytes(rom))
        self.assertIsNotNone(w2)
        self.assertTrue(w2["split_16k"])
        self.assertEqual(w2["snes_address"], 0x21C000)
        self.assertEqual(w2["hi_snes_address"], 0x24C000)
        self.assertEqual(w2["pc_address"], 0x10C000)
        self.assertEqual(w2["hi_pc_address"], 0x124000)
        self.assertEqual(len(w2["bytes"]), 4096 * 8)
        self.assertEqual(
            struct.unpack_from("<4H", w2["bytes"], 0x010 * 8),
            (0x1111, 0x1112, 0x1113, 0x1114),
        )
        self.assertEqual(
            struct.unpack_from("<4H", w2["bytes"], 0x900 * 8),
            (0x2221, 0x2222, 0x2223, 0x2224),
        )

        # Missing hi pointer while WORLD2_SPLIT_16K is set must raise ValueError
        struct.pack_into("<I", rom, N.OOST_META_PC + 0x1C, 0)
        with self.assertRaises(ValueError):
            N.read_oost_world2_table(bytes(rom))

    def test_header_roundtrip_and_tile16_entry_pc(self) -> None:
        rom = self._base_rom()
        mgr.write_oost_header(
            rom, active=True, split_16k=True, world2_active=True, world2_split_16k=True
        )
        hdr = mgr.read_oost_header(bytes(rom))
        self.assertTrue(hdr["present"])
        self.assertEqual(hdr["flags"], 0x000F)
        self.assertTrue(hdr["world1_active"])
        self.assertTrue(hdr["world2_active"])
        self.assertTrue(hdr["world2_split_16k"])
        self.assertEqual(hdr["world2_lo_pc"], 0x10C000)
        self.assertEqual(hdr["world2_hi_pc"], 0x124000)

        self.assertEqual(mgr.tile16_entry_pc(bytes(rom), 0x010, world=0, oost=hdr), 0x1E8000 + 0x010 * 8)
        self.assertEqual(mgr.tile16_entry_pc(bytes(rom), 0x010, world=1, oost=hdr), 0x324000 + 0x010 * 8)
        self.assertEqual(mgr.tile16_entry_pc(bytes(rom), 0x900, world=1, oost=hdr), 0x33C000 + 0x100 * 8)
        self.assertEqual(mgr.tile16_entry_pc(bytes(rom), 0x010, world=2, oost=hdr), 0x10C000 + 0x010 * 8)
        self.assertEqual(mgr.tile16_entry_pc(bytes(rom), 0x900, world=2, oost=hdr), 0x124000 + 0x100 * 8)

    @unittest.skipUnless(ASSEMBLER, "Asar required for compiled OOST World-2 ASM checks")
    def test_asar_compiles_oost_w2_with_resident_and_passes_reader_verify(self) -> None:
        base = bytearray(RK.source_fixture())
        # Stage W1+W2 active OOST header so the `else` branch validation runs too
        mgr.write_oost_header(
            base, active=True, split_16k=True, world2_active=True, world2_split_16k=True
        )
        # 1. Standalone abyss_tile16_bank.asm (resident=0, semantic=0)
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            rom_p, asm_p, sym_p = d / "a.sfc", d / "a.asm", d / "a.sym"
            rom_p.write_bytes(base)
            asm_p.write_text(
                "lorom\n"
                "!ABYSS_TILE16_BANK_ACTIVE = 1\n"
                "!SPECIAL_OVERWORLD_RESIDENT_ENABLED = 0\n"
                "!SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 0\n"
                f'incsrc "{ROOT / "Overworld/abyss_tile16_bank.asm"}"\n'
            )
            res = subprocess.run(
                [ASSEMBLER, "--no-title-check", "--fix-checksum=off",
                 "--symbols=wla", f"--symbols-path={sym_p}", str(asm_p), str(rom_p)],
                capture_output=True, text=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            out = rom_p.read_bytes()
            entries = {eid: (addr, 4096) for eid, addr in N.CURRENT_DICTIONARIES.items()}
            N.verify_dictionary_readers(out, entries)

        # 2. Combined abyss_tile16_bank.asm + special_overworld_resident.asm (sky overlay ON)
        with tempfile.TemporaryDirectory() as td:
            values = RK.constants()
            values["ENABLE_SKY_OVERWORLD_ROUTE"] = 1
            values["LYRA_CURRENT_RESIDENT_OVERLAY_DIRECTORY"] = 0x4E9000
            preamble = (
                "!ABYSS_TILE16_BANK_ACTIVE = 1\n"
                f'incsrc "{ROOT / "Overworld/abyss_tile16_bank.asm"}"\n'
            )
            res, _img, labels = RK.assemble(td, bytes(base), values, preamble=preamble)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertLessEqual(labels["AbyssTile16_CodeEnd"], 0x6AF800)
            self.assertLessEqual(labels["Lyra_ResidentAtlasCodeEnd"], N.RESIDENT_WORD_CODE_LIMIT)
            self.assertLessEqual(labels["Lyra_StripeStashCodeEnd"], 0x4DC200)


if __name__ == "__main__":
    unittest.main()
