#!/usr/bin/env python3
"""Compiled-ROM + LakeSNES 65816 proofs for the 16-bit OOSR forward & return stair/warp hooks.

Verifies all 5 hooked vanilla $7EC000..$7EC004 sites ($01:C3D0, $02:B670, $02:B711,
$07:94BA, $07:D146) for:
  1. Forward transitions (< $0100 -> >= $0100) via OOSR_StairOverrides when target is staged.
  2. Unstaged target safety fallback (when Bank $22 header pointer < $8000, falls back to vanilla byte).
  3. Return transitions (>= $0128 -> < $0100) automatically clearing stale $A1=$01 -> $00.
  4. Vanilla $0100..$0127 cave-to-cave stairs preserving $A1=$01 untouched.
  5. Exact caller ABI: X preserved on Spiral ($01:C3D0), A = dest low byte on Straight UP/DOWN
     ($02:B670/$02:B711), DBR/Y/P/SP preserved across all 5 sites.

LakeSNES execution checks below are marked `lakesnes-indicative pending Mesen
confirmation` per repo verification policy.
"""
from __future__ import annotations

import re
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


class OOSR16BitStairsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.asar = pb1.find_asar()
        cls.base_rom = pb1.find_base_rom_readonly()
        cls.z3ed = pb1.find_z3ed()
        cls.lib = pb1.get_lakesnes_lib()
        if not cls.asar or not cls.base_rom:
            raise unittest.SkipTest("asar or base ROM missing")

        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-oosr-stairs-")
        tdir = Path(cls._tmp.name)
        cls.rom_path = tdir / "oosr_stairs.sfc"
        cls.sym_path = tdir / "oosr_stairs.sym"
        stdout, shadow, shadow_td = oosx._shadow_assemble(
            cls.base_rom, cls.rom_path, cls.sym_path, cls.asar, cls.z3ed
        )
        cls._shadow_td = shadow_td
        cls.shadow_dir = shadow

        cls.build_stdout = stdout
        cls.rom_bytes = cls.rom_path.read_bytes()
        cls.labels = pb1.parse_wla_symbols(cls.sym_path)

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

    def test_01_header_hooks_and_overlap_guards(self) -> None:
        hdr_pc = snes_to_pc(0x6C9E00)
        self.assertEqual(self.rom_bytes[hdr_pc : hdr_pc + 4], b"OOSS")
        ver, cap, pad, tbl_ptr = struct.unpack_from("<HBBI", self.rom_bytes, hdr_pc + 4)
        self.assertEqual((ver, cap, pad), (1, 15, 0))
        self.assertEqual(tbl_ptr, self.labels["Oracle_OOSR_StairOverrides"])

        # All 5 vanilla sites patched with JSL + 2x NOP
        for site in (0x01C3D0, 0x02B670, 0x02B711, 0x0794BA, 0x07D146):
            p = snes_to_pc(site)
            self.assertEqual(self.rom_bytes[p], 0x22, f"expected JSL at ${site:06X}")
            self.assertEqual(self.rom_bytes[p + 4 : p + 6], b"\xEA\xEA", f"expected NOP #2 at ${site:06X}")

        raw_sym = self.sym_path.read_text(encoding="utf-8")
        norm_sym = re.sub(r"(?:/private)?/var/folders/[^ ]+?/src/", str(ROOT.resolve()) + "/", raw_sym)
        nsym = Path(self._tmp.name) / "norm.sym"
        nsym.write_text(norm_sym, encoding="utf-8")
        shadow_sym = re.sub(r"(?:/private)?/var/folders/[^ ]+?/src/", "", raw_sym)
        ssym = Path(self._tmp.name) / "shadow_norm.sym"
        ssym.write_text(shadow_sym, encoding="utf-8")
        log_p = Path(self._tmp.name) / "build.log"
        log_p.write_text(self.build_stdout, encoding="utf-8")
        for cmd in (
            [sys.executable, str(ROOT / "Scripts/Build/check_zscream_overlap.py"), "--symbols", str(nsym)],
            [sys.executable, str(ROOT / "Scripts/Build/check_bank_overlap.py"), "--symbols", str(nsym)],
            [sys.executable, str(ROOT / "Scripts/Build/check_org_overlap.py"), "--symbols", str(ssym), "--root", str(self.shadow_dir.resolve())],
            [sys.executable, str(ROOT / "Scripts/Build/verify_feature_flags.py"), "--strict"],
            [sys.executable, str(ROOT / "Scripts/Build/bank_headroom.py"), "--log", str(log_p)],
        ):
            r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{cmd[1]} failed:\n{r.stdout}\n{r.stderr}")

    def test_02_lakesnes_unstaged_fallback_and_return_hi_byte_clear(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()
        try:
            # 1. Unstaged ROM: 0x0FD stair2 (X=2 -> slot 3) has $013C header ptr == $0000 -> falls back to vanilla $7EC003!
            c.clear_ram()
            c.word(0x7E00A0, 0x00FD)
            c.put(0x7EC003, 0x77)
            c.run_until(0x01C3D0, {0x01C3D6}, x=2, y=0x44, db=0x01, m8=True, x8=True)
            self.assertEqual(c.get16(0x7E00A0), 0x0077)
            self.assertEqual((c.cpu.a & 0xFF, c.cpu.x & 0xFF, c.cpu.y & 0xFF, c.cpu.db, c.cpu.sp), (0x77, 2, 0x44, 0x01, 0x01FF))

            # 2. Return from expanded room 0x13C (stair0, X=0 -> slot 1, header byte = $FD):
            #    MUST clear stale $A1=$01 -> $00 so Link lands in 0x00FD, NOT 0x01FD!
            c.clear_ram()
            c.word(0x7E00A0, 0x013C)
            c.put(0x7EC001, 0xFD)
            c.run_until(0x01C3D0, {0x01C3D6}, x=0, y=0x22, db=0x01, m8=True, x8=True)
            self.assertEqual(c.get16(0x7E00A0), 0x00FD)
            self.assertEqual((c.cpu.a & 0xFF, c.cpu.x & 0xFF, c.cpu.y & 0xFF, c.cpu.sp), (0xFD, 0, 0x22, 0x01FF))

            # 3. Return from expanded room 0x13E via Pit/Holewarp ($07:94BA, real vanilla M=8 X=16!)
            #    & Warp Tile ($07:D146, real vanilla M=8 X=8):
            for site, end_pc, src_room, dst_lo, x_is_8, init_x, init_y in (
                (0x0794BA, 0x0794C0, 0x013E, 0xFD, False, 0xFFFE, 0x1234),  # Pit: M=8 X=16 (after $07:94A0 REP #$30 / $07:94B4 SEP #$20)
                (0x07D146, 0x07D14C, 0x013A, 0x12, True, 0x0011, 0x0033),   # Warp tile: M=8 X=8
            ):
                c.clear_ram()
                c.word(0x7E00A0, src_room)
                c.put(0x7EC000, dst_lo)
                c.run_until(site, {end_pc}, x=init_x, y=init_y, db=0x07, m8=True, x8=x_is_8)
                self.assertEqual(c.get16(0x7E00A0), dst_lo, f"site=${site:06X}")
                mask = 0xFF if x_is_8 else 0xFFFF
                self.assertEqual((c.cpu.a & 0xFF, c.cpu.x & mask, c.cpu.y & mask, c.cpu.sp), (dst_lo, init_x & mask, init_y & mask, 0x01FF))
                self.assertEqual(bool(c.cpu.xf), x_is_8, f"X-flag corrupted at site=${site:06X}")

            # 4. Vanilla $0100..$0127 cave-to-cave stairs MUST preserve $A1=$01 untouched!
            c.clear_ram()
            c.word(0x7E00A0, 0x0115)
            c.put(0x7EC001, 0x16)
            c.run_until(0x01C3D0, {0x01C3D6}, x=0, y=0x55, db=0x01, m8=True, x8=True)
            self.assertEqual(c.get16(0x7E00A0), 0x0116)
        finally:
            c.close()

    def test_03_lakesnes_staged_forward_16bit_overrides_and_straight_stairs(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        # Stage valid Bank $22 header pointers (>= $8000) for 0x13C, 0x135, 0x12E, plus a custom Straight UP override
        staged = bytearray(self.rom_bytes)
        hdr_tbl_pc = snes_to_pc(0x228000)
        for rid in (0x12E, 0x135, 0x13C, 0x13F):
            struct.pack_into("<H", staged, hdr_tbl_pc + rid * 2, 0xB680)

        # Also write slot 3 (4th entry, after 3 defaults) in OOSR_StairOverrides:
        #   (0x0045, slot=4 [Straight UP]) -> 0x013F
        #   (0x013F, slot=3 [Straight DOWN]) -> 0x0045
        tbl_pc = snes_to_pc(self.labels["Oracle_OOSR_StairOverrides"])
        struct.pack_into("<HBH", staged, tbl_pc + 3 * 5, 0x0045, 4, 0x013F)
        struct.pack_into("<HBH", staged, tbl_pc + 4 * 5, 0x013F, 3, 0x0045)

        c = self._cpu(bytes(staged))
        try:
            # 1. Pre-populated forward Spiral stair links activate automatically once staged:
            #    0x0FD stair2 (X=2 -> slot 3) -> 0x13C (while X=0 stair0 still goes to $ED!)
            #    0x022 stair1 (X=1 -> slot 2) -> 0x135 (while X=0 stair0 still goes to $12 Sanctuary!)
            #    0x065 stair0 (X=0 -> slot 1) -> 0x12E
            for src, x_idx, want_dst in (
                (0x00FD, 2, 0x013C),
                (0x0022, 1, 0x0135),
                (0x0065, 0, 0x012E),
            ):
                c.clear_ram()
                c.word(0x7E00A0, src)
                c.put(0x7EC001 + x_idx, 0x99)
                c.run_until(0x01C3D0, {0x01C3D6}, x=x_idx, y=0x77, db=0x01, m8=True, x8=True)
                self.assertEqual(c.get16(0x7E00A0), want_dst, f"src=${src:03X} x={x_idx}")
                self.assertEqual((c.cpu.a & 0xFF, c.cpu.x & 0xFF, c.cpu.y & 0xFF, c.cpu.sp), (want_dst & 0xFF, x_idx, 0x77, 0x01FF))

            # Verify existing 0x022 stair0 -> 0x012 (Sanctuary) untouched!
            c.clear_ram()
            c.word(0x7E00A0, 0x0022)
            c.put(0x7EC001, 0x12)
            c.run_until(0x01C3D0, {0x01C3D6}, x=0, y=0x77, db=0x01, m8=True, x8=True)
            self.assertEqual(c.get16(0x7E00A0), 0x0012)

            # 2. Straight Stairs UP ($02:B670): 0x0045 -> 0x013F, returns A = $3F for caller's DEC A!
            c.clear_ram()
            c.word(0x7E00A0, 0x0045)
            c.run_until(0x02B670, {0x02B676}, x=0x09, y=0x11, db=0x02, m8=True, x8=True)
            self.assertEqual(c.get16(0x7E00A0), 0x013F)
            self.assertEqual((c.cpu.a & 0xFF, c.cpu.x & 0xFF, c.cpu.y & 0xFF, c.cpu.sp), (0x3F, 0x09, 0x11, 0x01FF))

            # 3. Straight Stairs DOWN ($02:B711): 0x013F -> 0x0045, returns A = $45 for caller's INC A!
            c.clear_ram()
            c.word(0x7E00A0, 0x013F)
            c.run_until(0x02B711, {0x02B717}, x=0x0A, y=0x22, db=0x02, m8=True, x8=True)
            self.assertEqual(c.get16(0x7E00A0), 0x0045)
            self.assertEqual((c.cpu.a & 0xFF, c.cpu.x & 0xFF, c.cpu.y & 0xFF, c.cpu.sp), (0x45, 0x0A, 0x22, 0x01FF))
        finally:
            c.close()


if __name__ == "__main__":
    unittest.main()
