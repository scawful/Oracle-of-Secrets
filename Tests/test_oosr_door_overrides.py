#!/usr/bin/env python3
"""Compiled-ROM + LakeSNES 65816 proofs for OOSR_DoorOverrides ($6C:A800) & Bank $02 cardinal door hooks.

Verifies:
  1. All 4 vanilla cardinal door scroll sites ($02:B67E East, $02:B71F West,
     $02:B7C8 South, $02:B869 North) jump through OOSR_ResolveCardinalDoor while
     preserving $02:B670/$02:B711 (ExpandedRooms_LoadStraightUp/Down) hooks.
  2. Topology A $0028 stair0 -> $012A and $012A hole -> $012B in OOSR_StairOverrides.
  3. Unstaged target safety fallback ($228000+dst*2 < $8000 keeps vanilla transitions).
  4. Staged $012A spoke transitions:
       $012A E6 ($AA=0) <-> $0038 W0 ($AA=0), while $0038 W2 ($AA=2) stays native -> $0037 E8
       Layout A only: $0026 S, $0035 E and $0046 N stay vanilla.
  5. Explicit $A1=$00 clear when returning from $012A..$012D to < $0100 rooms,
     $A1=$01 preservation for vanilla $0100..$0127 cave-to-cave doors, exact camera
     coordinate adjustments ($21/$23/$E3/$E9/$0601..$060F), and caller M8/X8/DBR/X/Y/SP ABI.
"""
from __future__ import annotations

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


class OOSRDoorOverridesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = pb1.get_lakesnes_lib()
        cls._shadow_td = None
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-oosr-doors-")
        try:
            prebuilt = oosx._resolve_prebuilt_rom_and_sym(
                extra_rom_vars=("OOS_COMPILED_ROM", "OOS_D4_PROTO_ROM"),
                extra_sym_vars=("OOS_COMPILED_SYM", "OOS_D4_PROTO_SYM"),
            )
            if prebuilt is not None:
                cls.rom_path, cls.sym_path = prebuilt
                cls.shadow_dir = ROOT
                cls.build_stdout = ""
                cls.rom_bytes = cls.rom_path.read_bytes()
                cls.labels = pb1.parse_wla_symbols(cls.sym_path)
                return

            cls.asar = pb1.find_asar()
            cls.base_rom = oosx._find_shadow_base_rom()
            cls.z3ed = oosx._find_z3ed_for_shadow()
            if not cls.asar or not cls.base_rom:
                raise unittest.SkipTest("asar or base ROM missing")

            tdir = Path(cls._tmp.name)
            cls.rom_path = tdir / "oosr_doors.sfc"
            cls.sym_path = tdir / "oosr_doors.sym"
            stdout, shadow, shadow_td = oosx._shadow_assemble(
                cls.base_rom, cls.rom_path, cls.sym_path, cls.asar, cls.z3ed
            )
            cls._shadow_td = shadow_td
            cls.shadow_dir = shadow
            cls.build_stdout = stdout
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

    def _cpu(self, rom_override: bytes | None = None) -> oosx.SramFullRomCpu:
        if not self.lib:
            self.skipTest("LakeSNES C library unavailable")
        return oosx.SramFullRomCpu(self.lib, rom_override or self.rom_bytes, self.labels)

    def _seed_cam(self, c: oosx.SramFullRomCpu, room: int) -> None:
        col = (room & 0x0F) * 2
        row = ((room >> 4) & 0x0F) * 2
        c.put(0x7E0023, col)
        c.put(0x7E00E3, col)
        for addr in (0x7E0609, 0x7E060B, 0x7E060D, 0x7E060F):
            c.put(addr, col)
        c.put(0x7E0021, row)
        c.put(0x7E00E9, row)
        for addr in (0x7E0601, 0x7E0603, 0x7E0605, 0x7E0607):
            c.put(addr, row)

    def test_01_hooks_preserved_and_bank6c_bounds(self) -> None:
        # StraightUp/Down hooks at $02:B670/$02:B711 preserved
        for site in (0x02B670, 0x02B711):
            p = snes_to_pc(site)
            self.assertEqual(self.rom_bytes[p], 0x22, f"Straight stair JSL missing at ${site:06X}")
            self.assertEqual(self.rom_bytes[p + 4 : p + 6], b"\xEA\xEA")

        # 4 cardinal door sites: LDA #dir (A9 dir) + JSL OOSR_ResolveCardinalDoor (22 .. .. ..) + NOPs
        for site, want_dir, size in (
            (0x02B67E, 0x00, 14),
            (0x02B71F, 0x01, 14),
            (0x02B7C8, 0x02, 19),
            (0x02B869, 0x03, 19),
        ):
            p = snes_to_pc(site)
            self.assertEqual(self.rom_bytes[p : p + 3], bytes([0xA9, want_dir, 0x22]), f"bad hook at ${site:06X}")
            target = (
                self.rom_bytes[p + 3]
                | (self.rom_bytes[p + 4] << 8)
                | (self.rom_bytes[p + 5] << 16)
            )
            self.assertEqual(target, self.labels["Oracle_OOSR_ResolveCardinalDoor"])
            self.assertEqual(self.rom_bytes[p + 6 : p + size], b"\xEA" * (size - 6))

        self.assertLessEqual(self.labels["Oracle_OOSR2_Bank6C_End"], 0x6CB000)

        # OOSR_StairOverrides has $0028 slot 1 -> $012A and $012A slot 0 -> $012B
        st_pc = snes_to_pc(self.labels["Oracle_OOSR_StairOverrides"])
        st_rows = []
        for i in range(15):
            src, slot, dst = struct.unpack_from("<HBH", self.rom_bytes, st_pc + i * 5)
            if src == 0xFFFF:
                break
            st_rows.append((src, slot, dst))
        self.assertIn((0x0028, 0x01, 0x012A), st_rows)
        self.assertIn((0x012A, 0x00, 0x012B), st_rows)

        # Overlap checks
        raw_sym = self.sym_path.read_text(encoding="utf-8")
        norm_sym = oosx._normalize_sym_source_files(raw_sym, ROOT, (self.shadow_dir,))
        nsym = Path(self._tmp.name) / "norm.sym"
        nsym.write_text(norm_sym, encoding="utf-8")
        for cmd in (
            [sys.executable, str(ROOT / "Scripts/Build/check_zscream_overlap.py"), "--symbols", str(nsym)],
            [sys.executable, str(ROOT / "Scripts/Build/check_bank_overlap.py"), "--symbols", str(nsym)],
        ):
            r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{cmd[1]} failed:\n{r.stdout}\n{r.stderr}")
        # Verify zero org byte-span overlaps in OOSR/D4 banks ($50, $64, $6C, $6F)
        r_org = subprocess.run(
            [sys.executable, str(ROOT / "Scripts/Build/check_org_overlap.py"), "--symbols", str(nsym), "--root", str(self.shadow_dir.resolve())],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        for owned_bank in ("Bank $50", "Bank $64", "Bank $6C", "Bank $6F"):
            self.assertNotIn(owned_bank, r_org.stdout, f"OOSR/D4 overlap in {owned_bank}:\n{r_org.stdout}")

    def test_02_lakesnes_unstaged_fallback_and_vanilla_caves(self) -> None:
        # Explicitly clear $012A Bank $22 header ptr so this test works on both unstaged and staged ROMs
        unstaged = bytearray(self.rom_bytes)
        struct.pack_into("<H", unstaged, snes_to_pc(0x228000) + 0x12A * 2, 0x0000)
        c = self._cpu(bytes(unstaged))
        try:
            # 1. Unstaged $012A: $0038 W0 ($AA=0) & W2 ($AA=2) fall back to vanilla $0037; $0026 S7 -> $0036; $0046 N0 -> $0036
            for site, end_pc, src, quad_a9, quad_aa, want in (
                (0x02B71F, 0x02B72D, 0x0038, 0x00, 0x00, 0x0037),  # West W0
                (0x02B71F, 0x02B72D, 0x0038, 0x00, 0x02, 0x0037),  # West W2
                (0x02B7C8, 0x02B7DB, 0x0026, 0x00, 0x00, 0x0036),  # South
                (0x02B869, 0x02B87C, 0x0046, 0x00, 0x02, 0x0036),  # North
                (0x02B67E, 0x02B68C, 0x0035, 0x00, 0x02, 0x0036),  # East
            ):
                c.clear_ram()
                c.word(0x7E00A0, src)
                c.word(0x7E048E, src)
                c.put(0x7E00A9, quad_a9)
                c.put(0x7E00AA, quad_aa)
                self._seed_cam(c, src)
                c.run_until(site, {end_pc}, x=0x11, y=0x22, db=0x02, m8=True, x8=True)
                self.assertEqual(c.get16(0x7E00A0), want, f"unstaged fallback failed for ${src:04X} at ${site:06X}")
                self.assertEqual((c.cpu.x & 0xFF, c.cpu.y & 0xFF, c.cpu.db, c.cpu.sp), (0x11, 0x22, 0x02, 0x01FF))
                self.assertTrue(c.cpu.mf and c.cpu.xf)

            # 2. Vanilla $0100..$0127 cave-to-cave doors preserve $A1=$01
            for site, end_pc, src, want in (
                (0x02B67E, 0x02B68C, 0x0115, 0x0116),
                (0x02B71F, 0x02B72D, 0x0116, 0x0115),
                (0x02B7C8, 0x02B7DB, 0x0105, 0x0115),
                (0x02B869, 0x02B87C, 0x0115, 0x0105),
            ):
                c.clear_ram()
                c.word(0x7E00A0, src)
                c.word(0x7E048E, src)
                c.run_until(site, {end_pc}, db=0x02, m8=True, x8=True)
                self.assertEqual(c.get16(0x7E00A0), want, f"cave ${src:04X} high byte clobbered")

            # 2b. Unmatched path when $048E != $A0 must preserve $A3 (8-bit STA $A2, G7-L1)
            c.clear_ram()
            c.word(0x7E00A0, 0x0115)
            c.word(0x7E048E, 0x0114)
            c.word(0x7E00A2, 0x0199)
            c.run_until(0x02B67E, {0x02B68C}, db=0x02, m8=True, x8=True)
            self.assertEqual(c.get16(0x7E00A0), 0x0116)
            self.assertEqual(c.get(0x7E00A2), 0x14, "unmatched old room lo -> $A2")
            self.assertEqual(c.get(0x7E00A3), 0x01, "unmatched path must preserve $A3")
        finally:
            c.close()

    def test_03_lakesnes_staged_topology_a_spokes_and_camera_sync(self) -> None:
        staged = bytearray(self.rom_bytes)
        hdr_tbl_pc = snes_to_pc(0x228000)
        for rid in (0x12A, 0x12B):
            struct.pack_into("<H", staged, hdr_tbl_pc + rid * 2, 0xB680)

        c = self._cpu(bytes(staged))
        try:
            # 1. $0028 stair0 -> $012A and $012A hole -> $012B once staged
            c.clear_ram()
            c.word(0x7E00A0, 0x0028)
            c.put(0x7EC001, 0x38)
            c.run_until(0x01C3D0, {0x01C3D6}, x=0, y=0x33, db=0x01, m8=True, x8=True)
            self.assertEqual(c.get16(0x7E00A0), 0x012A)

            c.clear_ram()
            c.word(0x7E00A0, 0x012A)
            c.put(0x7EC000, 0x45)
            c.run_until(0x0794BA, {0x0794C0}, x=0, y=0x11, db=0x07, m8=True, x8=False)
            self.assertEqual(c.get16(0x7E00A0), 0x012B)

            # 2. $012A E6 ($AA=0) <-> $0038 W0 ($AA=0), while $0038 W2 ($AA=2) stays native -> $0037 ($A1=0)
            # Simulate caller East transition from $012A (col=$A,row=2) to $0038 (col=8,row=3):
            # Caller already crossed East edge so $23 = (col(src)+1)*2 = $16 before AdjustCamera.
            c.clear_ram()
            c.word(0x7E00A0, 0x012A)
            c.word(0x7E048E, 0x012A)
            c.put(0x7E00A9, 0x00)
            c.put(0x7E00AA, 0x00)
            self._seed_cam(c, 0x012A)
            c.put(0x7E0023, ((0x2A & 0x0F) + 1) * 2)  # $16 after +1 col crossing
            c.run_until(0x02B67E, {0x02B68C}, x=0x05, y=0x07, db=0x02, m8=True, x8=True)
            self.assertEqual(c.get16(0x7E00A0), 0x0038)
            self.assertEqual(c.get(0x7E00A1), 0x00)
            self.assertEqual(c.get16(0x7E00A2), 0x012A)
            self.assertEqual(c.get(0x7E0023), (0x38 & 0x0F) * 2)  # $10 = left half of $0038
            self.assertEqual(c.get(0x7E0021), ((0x38 >> 4) & 0x0F) * 2)  # row 3 * 2 = $06
            self.assertEqual((c.cpu.x & 0xFF, c.cpu.y & 0xFF, c.cpu.db, c.cpu.sp), (0x05, 0x07, 0x02, 0x01FF))

            # Return $0038 W0 ($AA=0) -> $012A E6: caller crossed West edge so $23 = col(src)*2 - 1 = $0F
            c.clear_ram()
            c.word(0x7E00A0, 0x0038)
            c.word(0x7E048E, 0x0038)
            c.put(0x7E00A9, 0x01)
            c.put(0x7E00AA, 0x00)
            self._seed_cam(c, 0x0038)
            c.put(0x7E0023, (0x38 & 0x0F) * 2 - 1)  # $0F
            c.run_until(0x02B71F, {0x02B72D}, db=0x02, m8=True, x8=True)
            self.assertEqual(c.get16(0x7E00A0), 0x012A)
            self.assertEqual(c.get16(0x7E00A2), 0x0038)
            self.assertEqual(c.get(0x7E0023), (0x2A & 0x0F) * 2 + 1)  # $15 = right half of $012A
            self.assertEqual(c.get(0x7E0021), ((0x2A >> 4) & 0x0F) * 2)

            # Quadrant precision: $0038 W2 ($AA=2) MUST stay native -> $0037 E8 ($A1=0),
            # and $012A E8 ($AA=2) MUST NOT hijack into $0038!
            c.clear_ram()
            c.word(0x7E00A0, 0x0038)
            c.word(0x7E048E, 0x0038)
            c.put(0x7E00A9, 0x01)
            c.put(0x7E00AA, 0x02)
            self._seed_cam(c, 0x0038)
            c.run_until(0x02B71F, {0x02B72D}, db=0x02, m8=True, x8=True)
            self.assertEqual(c.get16(0x7E00A0), 0x0037, "$0038 W2 ($AA=2) must stay native -> $0037")
            self.assertEqual(c.get(0x7E00A1), 0x00)

            c.clear_ram()
            c.word(0x7E00A0, 0x012A)
            c.word(0x7E048E, 0x012A)
            c.put(0x7E00AA, 0x02)
            self._seed_cam(c, 0x012A)
            c.run_until(0x02B67E, {0x02B68C}, db=0x02, m8=True, x8=True)
            self.assertEqual(c.get16(0x7E00A0), 0x012B, "$012A E8 ($AA=2) must remain unmatched (native +1)")

            # 3. Layout A (scawful 2026-12-02): only $012A E <-> $0038 W upper are overridden.
            #    With $012A staged, $0026 S, $0035 E lower and $0046 N stay vanilla.
            for site, end_pc, src, quad_a9, quad_aa, want in (
                (0x02B7C8, 0x02B7DB, 0x0026, 0x00, 0x00, 0x0036),  # South
                (0x02B869, 0x02B87C, 0x0046, 0x00, 0x00, 0x0036),  # North N0
                (0x02B67E, 0x02B68C, 0x0035, 0x00, 0x02, 0x0036),  # East lower
            ):
                c.clear_ram()
                c.word(0x7E00A0, src)
                c.word(0x7E048E, src)
                c.put(0x7E00A9, quad_a9)
                c.put(0x7E00AA, quad_aa)
                self._seed_cam(c, src)
                c.run_until(site, {end_pc}, db=0x02, m8=True, x8=True)
                self.assertEqual(c.get16(0x7E00A0), want, f"layout A: ${src:04X} must stay vanilla")
        finally:
            c.close()

    def test_04_lakesnes_ganondorf_sanctum_0030_012c_curtain_roundtrip(self) -> None:
        hdr_tbl_pc = snes_to_pc(0x228000)

        # 1. Unstaged $012C safety: $0030 N0 falls back to vanilla $0020
        unstaged = bytearray(self.rom_bytes)
        struct.pack_into("<H", unstaged, hdr_tbl_pc + 0x12C * 2, 0x0000)
        c = self._cpu(bytes(unstaged))
        try:
            c.clear_ram()
            c.word(0x7E00A0, 0x0030)
            c.word(0x7E048E, 0x0030)
            c.put(0x7E00A9, 0x00)
            c.put(0x7E00AA, 0x00)
            self._seed_cam(c, 0x0030)
            c.run_until(0x02B869, {0x02B87C}, db=0x02, m8=True, x8=True)
            self.assertEqual(c.get16(0x7E00A0), 0x0020, "unstaged $012C must keep $0030 N0 -> $0020")
        finally:
            c.close()

        # 2. Staged $012C roundtrip: $0030 N0 ($A9=0) <-> $012C S6 ($A9=0)
        staged = bytearray(self.rom_bytes)
        if struct.unpack_from("<H", staged, hdr_tbl_pc + 0x12C * 2)[0] < 0x8000:
            struct.pack_into("<H", staged, hdr_tbl_pc + 0x12C * 2, 0xB7AC)
        c = self._cpu(bytes(staged))
        try:
            # North from $0030 N0 ($A9=0) -> $012C S6 (caller already scrolled $21 to row 2 bottom = $05)
            c.clear_ram()
            c.word(0x7E00A0, 0x0030)
            c.word(0x7E048E, 0x0030)
            c.put(0x7E00A9, 0x00)
            c.put(0x7E00AA, 0x00)
            self._seed_cam(c, 0x0030)
            c.put(0x7E0021, ((0x30 >> 4) & 0x0F) * 2 - 1)  # $05 = bottom half of row 2
            c.run_until(0x02B869, {0x02B87C}, x=0x13, y=0x24, db=0x02, m8=True, x8=True)
            self.assertEqual(c.get16(0x7E00A0), 0x012C)
            self.assertEqual(c.get16(0x7E00A2), 0x0030)
            self.assertEqual(c.get(0x7E0023), (0x2C & 0x0F) * 2)  # $18 = left half of $012C (S6)
            self.assertEqual(c.get(0x7E0021), 0x05)  # bottom half of $012C (S6)
            self.assertEqual((c.cpu.x & 0xFF, c.cpu.y & 0xFF, c.cpu.db, c.cpu.sp), (0x13, 0x24, 0x02, 0x01FF))
            self.assertTrue(c.cpu.mf and c.cpu.xf)

            # South return from $012C S6 ($A9=0) -> $0030 N0 (caller already scrolled $21 to row 3 top = $06)
            c.clear_ram()
            c.word(0x7E00A0, 0x012C)
            c.word(0x7E048E, 0x012C)
            c.put(0x7E00A9, 0x00)
            c.put(0x7E00AA, 0x02)
            self._seed_cam(c, 0x012C)
            c.put(0x7E0021, (((0x2C >> 4) & 0x0F) + 1) * 2)  # $06 = top half of row 3
            c.run_until(0x02B7C8, {0x02B7DB}, x=0x31, y=0x42, db=0x02, m8=True, x8=True)
            self.assertEqual(c.get16(0x7E00A0), 0x0030)
            self.assertEqual(c.get(0x7E00A1), 0x00, "return from $012C must clear $A1")
            self.assertEqual(c.get16(0x7E00A2), 0x012C)
            self.assertEqual(c.get(0x7E0023), 0x00)  # left half of $0030 (N0)
            self.assertEqual(c.get(0x7E0021), 0x06)  # top half of $0030 (N0)
            self.assertEqual((c.cpu.x & 0xFF, c.cpu.y & 0xFF, c.cpu.db, c.cpu.sp), (0x31, 0x42, 0x02, 0x01FF))
            self.assertTrue(c.cpu.mf and c.cpu.xf)

            # Quadrant guard: $0030 N2 ($A9=1 right half) must stay vanilla -> $0020
            c.clear_ram()
            c.word(0x7E00A0, 0x0030)
            c.word(0x7E048E, 0x0030)
            c.put(0x7E00A9, 0x01)
            c.put(0x7E00AA, 0x00)
            self._seed_cam(c, 0x0030)
            c.run_until(0x02B869, {0x02B87C}, db=0x02, m8=True, x8=True)
            self.assertEqual(c.get16(0x7E00A0), 0x0020, "$0030 N2 ($A9=1) must stay vanilla -> $0020")
        finally:
            c.close()

    def test_05_lakesnes_underworld_loaddoors_012c_partner_match(self) -> None:
        # Verify $01:B744 OOSR_CheckAdjacentDoors hook matches $012C S6 (0x18 shutter)
        # against OOSR_DoorOverrides partner $0030 N0 (not vanilla $013C) on first entry!
        p_hook = snes_to_pc(0x01B744)
        self.assertEqual(self.rom_bytes[p_hook : p_hook + 4], bytes([0xA0, 0x00, 0x00, 0x22]))
        target = (
            self.rom_bytes[p_hook + 4]
            | (self.rom_bytes[p_hook + 5] << 8)
            | (self.rom_bytes[p_hook + 6] << 16)
        )
        self.assertEqual(target, self.labels["Oracle_OOSR_NextDoorPartner"])

        rom_mut = bytearray(self.rom_bytes)
        hdr_tbl_pc = snes_to_pc(0x228000)
        # If running on unstaged base ROM in CI, stage $012C's S6 shutter door (0x66, 0x18) in-memory
        if struct.unpack_from("<H", rom_mut, hdr_tbl_pc + 0x12C * 2)[0] < 0x8000:
            struct.pack_into("<H", rom_mut, hdr_tbl_pc + 0x12C * 2, 0xB7AC)
            door_ptr_pc = snes_to_pc(0x1F83C0) + 0x12C * 3
            snes_door = 0x148360
            rom_mut[door_ptr_pc : door_ptr_pc + 3] = bytes(
                [snes_door & 0xFF, (snes_door >> 8) & 0xFF, (snes_door >> 16) & 0xFF]
            )
            dp = snes_to_pc(snes_door)
            # Object/door stream pointer for $012C: door 0 = pos 6 South (byte0=$61 = (6<<4)|1), type $18, terminator $FFFF
            rom_mut[dp : dp + 4] = bytes([0x61, 0x18, 0xFF, 0xFF])

        c = self._cpu(bytes(rom_mut))
        try:
            def run_load_doors(prev_room: int) -> None:
                c.clear_ram()
                c.word(0x7E00A0, 0x012C)
                c.word(0x7E00A2, prev_room)
                c.word(0x7E0468, 0x0001)
                c.word(0x7E068C, 0x0F00)
                # Push RTS return sentinel $FFFE so inner JSR $B759 returns to $01:B758 without stopping early
                c.put(0x7E01FF, 0xFF)
                c.put(0x7E01FE, 0xFE)
                c.cpu.mf = True
                c.cpu.xf = True
                c.cpu.k = 0x01
                c.cpu.pc = 0xB6B0
                c.cpu.db = 0x00
                c.cpu.sp = 0x01FD
                for _ in range(50000):
                    if ((c.cpu.k << 16) | c.cpu.pc) == 0x01FFFF:
                        return
                    self.lib.cpu_runOpcode(c.ptr)
                self.fail("Underworld_LoadDoors ($01:B6B0) timed out before RTS")

            # 1. Entering $012C from $A2=$0030 (unsolved first entry): South Shutter MUST be OPEN
            #    during scroll ($0468=$0000, $068C bit 15 set) so Module07_02_0F slams it cleanly!
            run_load_doors(0x0030)
            self.assertEqual(c.get16(0x7E0468), 0x0000, "$012C<-$0030 partner match must clear $0468")
            self.assertTrue(
                c.get16(0x7E068C) & 0x8000,
                f"$012C<-$0030 partner match must open door 0 in $068C (got ${c.get16(0x7E068C):04X})",
            )

            # 2. Entering $012C from unrelated $A2=$0040: South Shutter stays CLOSED ($0468=$0001, $068C bit 15 = 0)
            run_load_doors(0x0040)
            self.assertEqual(c.get16(0x7E0468), 0x0001, "non-partner entry must keep $0468 == 1")
            self.assertFalse(c.get16(0x7E068C) & 0x8000, "non-partner entry must keep door 0 closed")
        finally:
            c.close()


if __name__ == "__main__":
    unittest.main()
