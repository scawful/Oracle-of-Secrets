#!/usr/bin/env python3
"""Compiled-ROM + LakeSNES 65816 tests for the OOSI declarative extended receipt system ($4C..$7F).

LakeSNES execution checks below are marked `lakesnes-indicative pending Mesen
confirmation` per repo verification policy.
"""
from __future__ import annotations

import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
sys.path.insert(0, str(TESTS_DIR))

import test_oosx_stage_a_expansion as oosx  # noqa: E402
import test_post_b1_progression_and_fixes as pb1  # noqa: E402


def snes_to_pc(addr: int) -> int:
    return (((addr >> 16) & 0x7F) << 15) | (addr & 0x7FFF)


class ExtendedReceiptsOOSITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.asar = pb1.find_asar()
        cls.base_rom = pb1.find_base_rom_readonly()
        cls.z3ed = pb1.find_z3ed()
        cls.lib = pb1.get_lakesnes_lib()
        if not cls.asar or not cls.base_rom:
            raise unittest.SkipTest("asar or base ROM missing")

        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-oosi-")
        tdir = Path(cls._tmp.name)
        cls.rom_path = tdir / "oosi.sfc"
        cls.sym_path = tdir / "oosi.sym"
        stdout, shadow, shadow_td = oosx._shadow_assemble(
            cls.base_rom, cls.rom_path, cls.sym_path, cls.asar, cls.z3ed
        )
        cls._shadow_td = shadow_td
        cls.shadow_dir = shadow

        cls.build_stdout = stdout
        cls.rom_bytes = cls.rom_path.read_bytes()
        cls.labels = pb1.parse_wla_symbols(cls.sym_path)
        cls.registry = json.loads((ROOT / "Data/items/extended_receipts.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "_shadow_td") and cls._shadow_td is not None:
            cls._shadow_td.cleanup()
        if hasattr(cls, "_tmp") and cls._tmp is not None:
            cls._tmp.cleanup()

    def _cpu(self) -> oosx.SramFullRomCpu:
        if not self.lib:
            self.skipTest("LakeSNES C library unavailable")
        return oosx.SramFullRomCpu(self.lib, self.rom_bytes, self.labels)

    def test_01_generator_parity_header_and_overlap_guards(self) -> None:
        chk = subprocess.run(
            [sys.executable, str(ROOT / "Scripts/Generate/extended_receipts.py"), "--check"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(chk.returncode, 0, chk.stdout + chk.stderr)

        # Discoverable OOSI header at $69:E000
        hdr_pc = snes_to_pc(0x69E000)
        self.assertEqual(self.rom_bytes[hdr_pc : hdr_pc + 4], b"OOSI")
        ver, base_id, count = struct.unpack_from("<HBB", self.rom_bytes, hdr_pc + 4)
        self.assertEqual(ver, 1)
        self.assertEqual(base_id, 0x4C)
        self.assertEqual(count, len(self.registry["receipts"]))

        # Bank $2B reclaimed headroom (> 1000 B free, well above 516 B baseline!)
        m2b = re.search(r"Bank2B Free Space:\s*(\d+)\s+bytes", self.build_stdout)
        self.assertIsNotNone(m2b)
        self.assertGreaterEqual(int(m2b.group(1)), 1000)

        raw_sym = self.sym_path.read_text(encoding="utf-8")
        norm_sym = re.sub(
            r"(?:/private)?/var/folders/[^ ]+?/src/",
            str(ROOT.resolve()) + "/",
            raw_sym,
        )
        nsym = Path(self._tmp.name) / "norm.sym"
        nsym.write_text(norm_sym, encoding="utf-8")
        shadow_root = str(self.shadow_dir.resolve())
        shadow_sym = re.sub(
            r"(?:/private)?/var/folders/[^ ]+?/src/",
            "",
            raw_sym,
        )
        ssym = Path(self._tmp.name) / "shadow_norm.sym"
        ssym.write_text(shadow_sym, encoding="utf-8")
        log_p = Path(self._tmp.name) / "build.log"
        log_p.write_text(self.build_stdout, encoding="utf-8")
        for cmd in (
            [sys.executable, str(ROOT / "Scripts/Build/check_zscream_overlap.py"), "--symbols", str(nsym)],
            [sys.executable, str(ROOT / "Scripts/Build/check_bank_overlap.py"), "--symbols", str(nsym)],
            [sys.executable, str(ROOT / "Scripts/Build/check_org_overlap.py"), "--symbols", str(ssym), "--root", shadow_root],
            [sys.executable, str(ROOT / "Scripts/Build/verify_feature_flags.py"), "--strict"],
            [sys.executable, str(ROOT / "Scripts/Build/bank_headroom.py"), "--log", str(log_p)],
        ):
            r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{cmd[1]} failed:\n{r.stdout}\n{r.stderr}")

    def _run_main_sram_write(self, c: oosx.SramFullRomCpu, item_id: int) -> None:
        """Execute real AncillaAdd_ItemReceipt SRAM write path $09:862D..$09:8642."""
        stopped = c.run_until(
            0x09862D,
            {0x098642},
            a=0xAB00,
            x=(item_id * 2) & 0xFF,
            y=item_id & 0xFF,
            db=0x09,
            m8=True,
            x8=True,
        )
        self.assertEqual(stopped, 0x098642)

    def test_02_lakesnes_set_val_max_val_and_or_bits_write_modes(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()
        try:
            # 1. Bombchu ($4C) & Gust Jar ($4D) legacy parity
            c.clear_ram()
            c.put(0x7EF3B0, 5)
            self._run_main_sram_write(c, 0x4C)
            self.assertEqual(c.get(0x7EF3AD), 1)
            self.assertEqual(c.get(0x7EF3B0), 15)

            c.clear_ram()
            c.put(0x7EF3A7, 0xA5)
            self._run_main_sram_write(c, 0x4D)
            self.assertEqual(c.get(0x7EF3AE), 1)

            # 2. All set_val extended items ($4F..$55, $5C, $5D)
            set_cases = (
                (0x4F, 0x7EF45A, 1),  # Clockwork Beetle
                (0x50, 0x7EF45B, 1),  # Switch Hook (Col 21)
                (0x51, 0x7EF45C, 1),  # Lens of Truth
                (0x52, 0x7EF45D, 1),  # Tempest Harp
                (0x53, 0x7EF466, 1),  # Stalfos Mask
                (0x54, 0x7EF467, 1),  # Frog Mask
                (0x55, 0x7EF468, 1),  # Fierce Deity Mask
                (0x5C, 0x7EF3A6, 1),  # Portal Rod
                (0x5D, 0x7EF34D, 2),  # Roc's Cape (Level 2)
            )
            for item_id, sram_addr, expected_val in set_cases:
                c.clear_ram()
                c.put(0x7EF3A7, 0xA5)
                self._run_main_sram_write(c, item_id)
                self.assertEqual(c.get(sram_addr), expected_val, f"item=${item_id:02X} -> ${sram_addr:06X}")

            # 3. max_val: Fishing Rod ($56 -> $7EF351) upgrades 0->1, NEVER downgrades 2->1
            for init_val, want in ((0, 1), (1, 1), (2, 2)):
                c.clear_ram()
                c.put(0x7EF3A7, 0xA5)
                c.put(0x7EF351, init_val)
                self._run_main_sram_write(c, 0x56)
                self.assertEqual(c.get(0x7EF351), want, f"FishingRod init={init_val}")

            # 4. max_val: Half Magic ($5A -> 1) and Quarter Magic ($5B -> 2) on $7EF37B
            for item_id, init_val, want in (
                (0x5A, 0, 1),
                (0x5A, 1, 1),
                (0x5A, 2, 2),  # never downgrade 1/4 -> 1/2!
                (0x5B, 0, 2),
                (0x5B, 1, 2),
                (0x5B, 2, 2),
            ):
                c.clear_ram()
                c.put(0x7EF3A7, 0xA5)
                c.put(0x7EF37B, init_val)
                self._run_main_sram_write(c, item_id)
                self.assertEqual(c.get(0x7EF37B), want, f"Magic item=${item_id:02X} init={init_val}")

            # 5. or_bits: Mana ($57=$01), Charge ($58=$02), Whisp ($59=$04) on $7EF469 FOUNDRINGS_EX
            c.clear_ram()
            c.put(0x7EF3A7, 0xA5)
            self._run_main_sram_write(c, 0x58)  # Charge ($02)
            self.assertEqual(c.get(0x7EF469), 0x02)
            self._run_main_sram_write(c, 0x57)  # Mana ($01) -> $03
            self.assertEqual(c.get(0x7EF469), 0x03)
            self._run_main_sram_write(c, 0x59)  # Whisp ($04) -> $07
            self.assertEqual(c.get(0x7EF469), 0x07)
            self._run_main_sram_write(c, 0x57)  # idempotent -> $07
            self.assertEqual(c.get(0x7EF469), 0x07)
        finally:
            c.close()

    def test_03_lakesnes_metadata_readers_and_held_art_mvn(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()
        try:
            # Verify metadata readers + held-item 4BPP art load for every non-passthrough item
            for item in self.registry["receipts"]:
                if item.get("passthrough"):
                    continue
                rid = int(item["id"], 16)
                gid = int(item["gfx_id"], 16)
                msg = int(item["message_id"], 16)
                prop = int(item["prop"])
                width = int(item["width"])

                # GFX ID ($09:877D -> STA $72)
                c.clear_ram()
                c.run_until(0x09877D, {0x098782}, a=0xCD00, y=rid, db=0x09, m8=True, x8=True)
                self.assertEqual(c.get(0x7E0072), gid, item["name"])
                self.assertEqual(c.cpu.a & 0xFF00, 0xCD00, "M8 high byte of A clobbered")

                # Message ID ($08:C5C1 -> CMP #$FFFF; Z=1 when $FFFF)
                c.clear_ram()
                c.run_until(0x08C5C1, {0x08C5C7}, a=0x0000, y=rid * 2, db=0x08, m8=False, x8=True)
                self.assertEqual(c.cpu.a & 0xFFFF, msg, item["name"])
                self.assertEqual(bool(c.cpu.z), msg == 0xFFFF, item["name"])

                # Prop ($08:C6A4) & Width ($08:C6BA)
                c.run_until(0x08C6A4, {0x08C6A8}, a=0xEF00, x=rid, db=0x08, m8=True, x8=True)
                self.assertEqual(c.cpu.a & 0xFF, prop, item["name"])
                c.run_until(0x08C6BA, {0x08C6BE}, a=0xEF00, x=rid, db=0x08, m8=True, x8=True)
                self.assertEqual(c.cpu.a & 0xFF, width, item["name"])

                # Held-item 4BPP art load ($00:D4ED -> $7EBD40..$7EBDBF via MVN $7E, $69)
                if item["gfx_kind"] == "raw_4bpp":
                    off = int(item.get("gfx_offset", 0))
                    expected_art = (ROOT / item["gfx_source"]).read_bytes()[off : off + 128]
                else:
                    expected_art = (ROOT / item["gfx_output"]).read_bytes()[:128]

                c.clear_ram()
                c.put(0x7EBD3F, 0xAA)
                c.put(0x7EBDC0, 0xBB)
                c.call(0x00D4ED, a=0xAB00 | gid, x=0x34, y=0x56, db=0x17, m8=True, x8=True, long_call=True)
                actual_art = bytes(c.get(0x7EBD40 + i) for i in range(128))
                self.assertEqual(actual_art, expected_art, f"art mismatch for {item['name']} (GFX ${gid:02X})")
                self.assertEqual((c.get(0x7EBD3F), c.get(0x7EBDC0)), (0xAA, 0xBB))
                self.assertEqual((c.cpu.a & 0xFFFF, c.cpu.x & 0xFF, c.cpu.y & 0xFF, c.cpu.db), (0xAB00 | gid, 0x34, 0x56, 0x17))

            # Verify Slingshot GFX $3B passes straight through $00:D4ED -> $00:D4F1 (Slingshot_LoadReceiptGfx)!
            c.clear_ram()
            stopped = c.run_until(0x00D4ED, {0x00D4F1}, a=0xAB3B, x=0x12, y=0x34, db=0x17, m8=True, x8=True)
            self.assertEqual(stopped, 0x00D4F1)
            self.assertEqual(c.cpu.db, 0x00)  # PHB : PEA $0000 : PLB : PLB replayed Bank 00
        finally:
            c.close()


if __name__ == "__main__":
    unittest.main()
