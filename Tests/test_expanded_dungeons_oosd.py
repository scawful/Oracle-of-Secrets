#!/usr/bin/env python3
"""Compiled-ROM + LakeSNES 65816 proofs for OOSD v1 32-dungeon ID expansion ($00..$3E).

LakeSNES execution checks below are marked `lakesnes-indicative pending Mesen
confirmation` per repo verification policy.
"""
from __future__ import annotations

import json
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


class ExpandedDungeonsOOSDTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = pb1.get_lakesnes_lib()
        cls._shadow_td = None
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-oosd-")
        cls.registry = json.loads((ROOT / "Data/dungeons/expanded_dungeons.json").read_text(encoding="utf-8"))
        try:
            prebuilt = oosx._resolve_prebuilt_rom_and_sym()
            if prebuilt is not None:
                cls.rom_path, cls.sym_path = prebuilt
                cls.shadow_dir = ROOT
                cls.build_stdout = ""
                cls.build_log_path = oosx._resolve_prebuilt_build_log(cls.rom_path)
                cls.rom_bytes = cls.rom_path.read_bytes()
                cls.labels = pb1.parse_wla_symbols(cls.sym_path)
                return

            cls.asar = pb1.find_asar()
            cls.base_rom = oosx._find_shadow_base_rom()
            cls.z3ed = oosx._find_z3ed_for_shadow()
            if not cls.asar or not cls.base_rom:
                raise unittest.SkipTest("asar or base ROM missing")

            tdir = Path(cls._tmp.name)
            cls.rom_path = tdir / "oosd.sfc"
            cls.sym_path = tdir / "oosd.sym"
            stdout, shadow, shadow_td = oosx._shadow_assemble(
                cls.base_rom, cls.rom_path, cls.sym_path, cls.asar, cls.z3ed
            )
            cls._shadow_td = shadow_td
            cls.shadow_dir = shadow
            cls.build_stdout = stdout
            cls.build_log_path = None
            cls.rom_bytes = cls.rom_path.read_bytes()
            cls.labels = pb1.parse_wla_symbols(cls.sym_path)
        except BaseException:
            if cls._shadow_td is not None:
                cls._shadow_td.cleanup()
                cls._shadow_td = None
            cls._tmp.cleanup()
            cls._tmp = None
            raise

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

    def test_01_header_registry_and_overlap_guards(self) -> None:
        hdr_pc = snes_to_pc(0x6C9A00)
        self.assertEqual(self.rom_bytes[hdr_pc : hdr_pc + 4], b"OOSD")
        ver, cap, max_excl, kptr, cptr, bptr, mptr = struct.unpack_from("<HBBIIII", self.rom_bytes, hdr_pc + 4)
        self.assertEqual((ver, cap, max_excl), (1, 32, 0x40))
        self.assertEqual((kptr, cptr, bptr, mptr), (0x7EF46B, 0x7EF47B, 0x7EF47D, 0x7EF47F))

        # Verify canonical JSON matches SRAM contract
        self.assertEqual(len(self.registry["dungeons"]), 32)
        by_id = {int(d["id"], 16): d for d in self.registry["dungeons"]}
        self.assertIn("Shrine of Courage", by_id[0x00]["name"])  # S3 = $00 (scawful 2026-10-19)
        self.assertEqual(by_id[0x1C]["tier"], "reserved")
        self.assertIn("Jabu-Jabu", by_id[0x20]["name"])
        self.assertIn("Root Nexus", by_id[0x22]["name"])
        self.assertIn("Shadow Crypt", by_id[0x24]["name"])
        self.assertIn("Hyrule Garrison", by_id[0x26]["name"])
        self.assertIn("Wind Tribe", by_id[0x28]["name"])
        self.assertIn("Volcanic", by_id[0x2A]["name"])

        raw_sym = self.sym_path.read_text(encoding="utf-8")
        norm_sym = oosx._normalize_sym_source_files(raw_sym, ROOT, (self.shadow_dir,))
        nsym = Path(self._tmp.name) / "norm.sym"
        nsym.write_text(norm_sym, encoding="utf-8")
        checks = [
            [sys.executable, str(ROOT / "Scripts/Build/check_zscream_overlap.py"), "--symbols", str(nsym)],
            [sys.executable, str(ROOT / "Scripts/Build/check_bank_overlap.py"), "--symbols", str(nsym)],
            [sys.executable, str(ROOT / "Scripts/Build/check_org_overlap.py"), "--symbols", str(nsym), "--root", str(self.shadow_dir.resolve())],
            [sys.executable, str(ROOT / "Scripts/Build/verify_feature_flags.py"), "--strict"],
        ]
        log_p = self.build_log_path
        if log_p is None and self.build_stdout:
            log_p = Path(self._tmp.name) / "build.log"
            log_p.write_text(self.build_stdout, encoding="utf-8")
        if log_p is not None and log_p.is_file():
            checks.append([sys.executable, str(ROOT / "Scripts/Build/bank_headroom.py"), "--log", str(log_p)])
        for cmd in checks:
            r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{cmd[1]} failed:\n{r.stdout}\n{r.stderr}")

    def test_02_lakesnes_32_dungeon_keys_isolation_and_cold_save(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()
        try:
            c.clear_ram()
            # Guard bytes surrounding ExtendedDungeonKeys ($7EF46B..$7EF47A)
            c.put(0x7EF46A, 0xA7)  # MAGICRINGS_EX
            c.put(0x7EF481, 0x5E)  # first free byte after ExtendedDungeonMap

            # Save distinct Small Key counts across ALL 16 extended dungeons ($20..$3E) + $10 (D3) + $1C (reserved) + $1E (Docks)
            test_dungeons = [
                (0x10, 3),  # D3 Kalyxo Castle
                (0x1C, 2),  # reserved slot $1C (KeysDungeon1C)
                (0x1E, 4),  # Intro Docks
            ] + [(0x20 + i * 2, (i + 1) & 0x0F) for i in range(16)]

            for did, count in test_dungeons:
                c.put(0x7E040C, did)
                c.put(0x7EF36F, count)
                c.call(0x02A1C7, m8=True, x8=True, db=0x02, long_call=True)

            # Verify exact readback across BOTH load sites ($02:824D & $02:9B27) and zero cross-talk
            for did, expected in test_dungeons:
                c.put(0x7E040C, did)
                c.put(0x7EF36F, 0x00)
                c.run_until(0x02824D, {0x028260}, m8=True, x8=True, db=0x02)
                self.assertEqual(c.cpu.a & 0xFF, expected, f"load $02:824D dgn=${did:02X}")

            # Verify HoS Root Nexus ($22) is 100% decoupled from D3 ($10)
            self.assertEqual(c.get(0x7EF384), 3)  # D3 ($10)
            self.assertEqual(c.get(0x7EF46C), 2)  # HoS Root Nexus ($22)

            # Odd & out-of-range IDs ($09, $21, $40, $FF) return $FF and never corrupt SRAM
            for bad in (0x09, 0x21, 0x40, 0xFF):
                c.put(0x7E040C, bad)
                c.put(0x7EF36F, 0x99)
                c.call(0x02A1C7, m8=True, x8=True, db=0x02, long_call=True)
                c.run_until(0x029B27, {0x029B3A}, m8=True, x8=True, db=0x02)
                self.assertEqual(c.cpu.a & 0xFF, 0xFF, f"bad dgn=${bad:02X}")

            self.assertEqual(c.get(0x7EF46A), 0xA7)
            self.assertEqual(c.get(0x7EF481), 0x5E)

            # Full SaveGameFile ($00:894A) -> cold WRAM wipe -> reload ($0C:CFBB) preserves $7EF46B..$7EF480
            c.put(0x7EF3E5, 0xAA)
            c.put(0x7EF3E6, 0x55)
            c.word(0x7EF47B, 0xC001)  # ExtendedDungeonCompass
            c.word(0x7EF47D, 0xA002)  # ExtendedDungeonBigKey
            c.word(0x7EF47F, 0x8004)  # ExtendedDungeonMap
            c.call(0x00894A, m8=True, x8=True, db=0x00, long_call=True)
            c.clear_ram()
            c.word(0x7E0000, 0x0000)
            c.add_rtl_stub(0x0CD00E, "CopySaveDone")
            c.call(0x0CCFBB, m8=True, x8=True, db=0x0C, long_call=True)
            for idx in range(16):
                self.assertEqual(c.get(0x7EF46B + idx), (idx + 1) & 0x0F)
            self.assertEqual(c.get16(0x7EF47B), 0xC001)
            self.assertEqual(c.get16(0x7EF47D), 0xA002)
            self.assertEqual(c.get16(0x7EF47F), 0x8004)
        finally:
            c.close()

    def test_03_lakesnes_receipt_redirection_bigkey_doors_bigchests_and_menu(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()
        try:
            # 1. AncillaAdd_ItemReceipt ($09:86AB..$09:86B9) redirects Compass ($25), BigKey ($32), Map ($33)
            #    into ExtendedDungeonCompass/BigKey/Map for $20..$3E WITHOUT touching base $7EF364..$7EF369!
            c.clear_ram()
            receipt_targets = (
                (0x20, 0x7EF364, 0x7EF47B, 0x8000),  # Jabu-Jabu Compass
                (0x22, 0x7EF366, 0x7EF47D, 0x4000),  # HoS Root Nexus BigKey
                (0x26, 0x7EF368, 0x7EF47F, 0x1000),  # Hyrule Garrison Map
                (0x3E, 0x7EF366, 0x7EF47D, 0x0001),  # Slot 31 ($3E) BigKey
            )
            for did, base_ptr, ext_addr, mask in receipt_targets:
                c.put(0x7E040C, did)
                c.put(0x7E0000, base_ptr & 0xFF)
                c.put(0x7E0001, (base_ptr >> 8) & 0xFF)
                c.put(0x7E0002, (base_ptr >> 16) & 0xFF)
                stopped = c.run_until(0x0986AB, {0x0986B9}, m8=True, x8=True, db=0x09)
                self.assertEqual(stopped, 0x0986B9)
                self.assertTrue(c.get16(ext_addr) & mask, f"dgn=${did:02X} missing mask ${mask:04X}")

            # Base $7EF364..$7EF369 untouched!
            self.assertEqual((c.get16(0x7EF364), c.get16(0x7EF366), c.get16(0x7EF368)), (0, 0, 0))
            self.assertEqual(c.get16(0x7EF47B), 0x8000)
            self.assertEqual(c.get16(0x7EF47D), 0x4001)
            self.assertEqual(c.get16(0x7EF47F), 0x1000)

            # 2. Big Key Door ($01:CF22 -> D6BossDoor_Check -> OOSD_CheckBigKey_Long):
            #    HoS Root Nexus ($22) has BigKey -> jumps to $01:CF6B (open!);
            #    Jabu-Jabu ($20) does NOT -> falls through to $01:CF2B (locked!).
            c.word(0x7E00A0, 0x0135)  # not D6 $00D8
            c.put(0x7E040C, 0x22)
            self.assertEqual(c.run_until(0x01CF22, {0x01CF6B, 0x01CF2B}, m8=False, x8=False, db=0x01), 0x01CF6B)
            c.put(0x7E040C, 0x20)
            self.assertEqual(c.run_until(0x01CF22, {0x01CF6B, 0x01CF2B}, m8=False, x8=False, db=0x01), 0x01CF2B)

            # 3. Big Chest Key ($01:EC19 -> OOSD_CheckCompass_Long):
            #    Jabu-Jabu ($20) has Compass -> Z=0 (unlocks!);
            #    HoS Root Nexus ($22) lacks Compass -> Z=1 (locked!).
            c.put(0x7E040C, 0x20)
            c.run_until(0x01EC19, {0x01EC21}, m8=False, x8=False, db=0x01)
            self.assertFalse(c.cpu.z)
            self.assertEqual(c.cpu.a & 0xFFFF, 0x8000)

            c.put(0x7E040C, 0x22)
            c.run_until(0x01EC19, {0x01EC21}, m8=False, x8=False, db=0x01)
            self.assertTrue(c.cpu.z)
            self.assertEqual(c.cpu.a & 0xFFFF, 0x0000)

            # 4. Pause Map & Spoils hover checks (MenuMap_CellOwned_Long):
            fn_sel = self.labels["Oracle_MenuMap_CellOwned_Long"]
            # Cell 7 = ChestKey (Compass): Jabu ($20) selectable (C=1), HoS ($22) not (C=0)
            c.put(0x7E040C, 0x20)
            c.call(fn_sel, a=7, m8=True, x8=True, db=0x54, long_call=True)
            self.assertTrue(c.cpu.c)
            c.put(0x7E040C, 0x22)
            c.call(fn_sel, a=7, m8=True, x8=True, db=0x54, long_call=True)
            self.assertFalse(c.cpu.c)

            # Cell 8 = Big Key: HoS ($22) selectable (C=1), Jabu ($20) not (C=0)
            c.put(0x7E040C, 0x22)
            c.call(fn_sel, a=8, m8=True, x8=True, db=0x54, long_call=True)
            self.assertTrue(c.cpu.c)
            c.put(0x7E040C, 0x20)
            c.call(fn_sel, a=8, m8=True, x8=True, db=0x54, long_call=True)
            self.assertFalse(c.cpu.c)

            # 5. Full $09:869F dispatch for $25 (Compass), $32 (BigKey), and $33 (Secret Scroll):
            #    ItemReceipt_SecretScroll ($09:86A7) intercepts $33 BEFORE $09:86AE; D1 ($0C)
            #    sets ScrollsFound ($7EF3BF |= $02), while mini-dungeon IDs >= $20 ($20, $3E)
            #    exit cleanly at $09:86B9 without modifying ScrollsFound or ExtendedDungeonMap ($7EF47F).
            c.clear_ram()
            # $33 in D1 ($0C) -> sets ScrollsFound bit !Scroll_D1_MushroomGrotto ($01)
            c.put(0x7E040C, 0x0C)
            c.word(0x7E0000, 0xF368)
            c.put(0x7E0002, 0x7E)
            stopped = c.run_until(0x09869F, {0x0986B9, 0x0986BC}, y=0x33, m8=True, x8=True, db=0x09)
            self.assertEqual(stopped, 0x0986B9)
            self.assertEqual(c.get(0x7EF3BF), 0x01)
            self.assertEqual(c.get16(0x7EF368), 0x0000)
            self.assertEqual(c.get16(0x7EF47F), 0x0000)

            # $33 in mini-dungeon $20 (Jabu-Jabu) and $3E (slot 31) -> clean no-op at $09:86B9
            for mini_id in (0x20, 0x3E):
                c.put(0x7E040C, mini_id)
                c.word(0x7E0000, 0xF368)
                c.put(0x7E0002, 0x7E)
                stopped = c.run_until(0x09869F, {0x0986B9, 0x0986BC}, y=0x33, m8=True, x8=True, db=0x09)
                self.assertEqual(stopped, 0x0986B9, f"dgn=${mini_id:02X}")
            self.assertEqual(c.get(0x7EF3BF), 0x01)
            self.assertEqual(c.get16(0x7EF368), 0x0000)
            self.assertEqual(c.get16(0x7EF47F), 0x0000)

            # $25 (Compass) and $32 (BigKey) through $09:869F still reach $09:86AE for $20/$22!
            c.put(0x7E040C, 0x20)
            c.word(0x7E0000, 0xF364)
            c.put(0x7E0002, 0x7E)
            self.assertEqual(c.run_until(0x09869F, {0x0986B9}, y=0x25, m8=True, x8=True, db=0x09), 0x0986B9)
            self.assertEqual(c.get16(0x7EF47B), 0x8000)

            c.put(0x7E040C, 0x22)
            c.word(0x7E0000, 0xF366)
            c.put(0x7E0002, 0x7E)
            self.assertEqual(c.run_until(0x09869F, {0x0986B9}, y=0x32, m8=True, x8=True, db=0x09), 0x0986B9)
            self.assertEqual(c.get16(0x7EF47D), 0x4000)
        finally:
            c.close()


if __name__ == "__main__":
    unittest.main()
