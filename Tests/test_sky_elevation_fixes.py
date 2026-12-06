#!/usr/bin/env python3
"""Focused compiled 65816 tests for the cherry-picked Sky Elevation & OW $84/$85 door fixes:
  1. SkyElev_TryAscentShaft_Near aligns $20 bit 13 ($2000) with Elev_ShaftDstRoom bit 8 ($0100)
     so 3F ($013B) -> 4F ($013F) ascent spawns sprites on the $2xxx Y-plane (and 4F -> 1F $00F7
     clears bit 13 cleanly).
  2. SkyElev_CheckOw84Door matches Wind Tribe Tower ($85 east half: $0564/$0566 -> $0CD6/$0CD8)
     and Loomi Temple ($84 west half: $039E/$03A0 -> $0D87/$0D88 or $BF/$BE fallback), while
     rejecting unrelated tiles/positions.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "Tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "Tests"))

import test_sky_progression_and_gate as spg  # noqa: E402


class TestSkyElevationFixes(unittest.TestCase):
    lib = None
    rom: bytes = b""
    syms: dict[str, int] = {}
    _tmp: tempfile.TemporaryDirectory[str] | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if spg.find_lakesnes() is None:
            raise unittest.SkipTest("liblakesnes not found")
        cls.lib = spg.load_lakesnes_lib()
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-sky-elev-fix-")
        cls.rom, cls.syms = spg._assemble(Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def _new_fx(self) -> spg.SkyGateRig:
        return spg.SkyGateRig(self.lib, self.rom, self.syms)

    def _run_check_ow84(
        self, mpos: int, tile16: int, dp0: int = 0, dp2: int = 0
    ) -> tuple[bool, int]:
        key = "SkyElev_CheckOw84Door" if "SkyElev_CheckOw84Door" in self.syms else "Oracle_SkyElev_CheckOw84Door"
        target = self.syms[key] & 0xFFFFFF
        # Build a disposable ROM image with a tiny Bank $7D trampoline at $7D8400
        # that calls SkyElev_CheckOw84Door with M=16, X=16, Y=mpos.
        rom_mut = bytearray(self.rom)
        tramp_addr = 0x7D8400
        tramp_pc = ((0x7D & 0x7F) * 0x8000) + (0x8400 - 0x8000)
        code = bytes([
            0xC2, 0x30,                               # REP #$30
            0xA0, mpos & 0xFF, (mpos >> 8) & 0xFF,    # LDY.w #mpos
            0x22, target & 0xFF, (target >> 8) & 0xFF, (target >> 16) & 0xFF,  # JSL SkyElev_CheckOw84Door
            0x08,                                     # PHP
            0xE2, 0x20,                               # SEP #$20
            0x68,                                     # PLA
            0x8F, 0x00, 0x50, 0x7F,                   # STA.l $7F5000
            0xC2, 0x20,                               # REP #$20
            0x98,                                     # TYA
            0x8F, 0x02, 0x50, 0x7F,                   # STA.l $7F5002
            0xE2, 0x30,                               # SEP #$30
            0xEA,                                     # NOP (done)
        ])
        rom_mut[tramp_pc : tramp_pc + len(code)] = code
        syms = dict(self.syms)
        syms["Drive_CheckOw84"] = tramp_addr
        syms["Drive_CheckOw84_Done"] = tramp_addr + len(code) - 1

        fix = spg.SkyGateRig(self.lib, bytes(rom_mut), syms)
        fix.write16(0x7E2000 + mpos, tile16)
        fix.write16(0x7E0000, dp0)
        fix.write16(0x7E0002, dp2)
        fix.run_proc("Drive_CheckOw84", m8=False, x8=False)
        carry = bool(fix.read(0x7F5000) & 0x01)
        out_y = fix.read16(0x7F5002)
        return carry, out_y

    def test_ascent_shaft_aligns_y_bit13_for_4f_013f_and_clears_for_1f_00f7(self) -> None:
        # 1. 3F ($013B) -> 4F ($013F) starting with $20 bit 13 CLEAR ($0600 plane after spiral stair)
        fix = self._new_fx()
        fix.write(0x7E0010, 0x07)
        fix.write(spg.ROCS_CAPE_OWNED, 0x02)
        fix.write16(0x7E00A0, 0x013B)
        fix.write(0x7E0011, 0x00)
        fix.write(0x7E0024, 0x00)
        fix.write16(0x7E0022, 0x1600 + 49 * 8 - 8)
        fix.write16(0x7E0020, 0x0600 + 15 * 8 - 16)  # bit 13 = 0 before fix!
        fix.run_proc("Drive_TryAscentShaft")
        self.assertEqual(fix.read16(0x7E00A0), 0x013F, "3F NE vent must target 4F $013F")
        y_after = fix.read16(0x7E0020)
        self.assertEqual(
            y_after & 0x2000, 0x2000,
            f"$20 bit 13 must be set for $013F so sprites load in $2xxx plane (got {y_after:#06x})",
        )
        self.assertEqual(fix.read(0x7E0011), 0x07, "Module07_07 falling transition must arm")

        # 2. 4F ($013F) -> 1F ($00F7) return vent clears bit 13 so 1F sprites load in $0xxx plane
        fix2 = self._new_fx()
        fix2.write(0x7E0010, 0x07)
        fix2.write(spg.ROCS_CAPE_OWNED, 0x02)
        fix2.write(spg.SKY_QUEST_FLAGS, 0x01)  # !SkyQuest_Rescued4F
        fix2.write16(0x7E00A0, 0x013F)
        fix2.write(0x7E0011, 0x00)
        fix2.write(0x7E0024, 0x00)
        fix2.write16(0x7E0022, 0x1E00 + 49 * 8 - 8)
        fix2.write16(0x7E0020, 0x2600 + 19 * 8 - 16)  # bit 13 = 1 on 4F
        fix2.run_proc("Drive_TryAscentShaft")
        self.assertEqual(fix2.read16(0x7E00A0), 0x00F7, "4F NE return vent must target 1F $00F7")
        y_1f = fix2.read16(0x7E0020)
        self.assertEqual(
            y_1f & 0x2000, 0x0000,
            f"$20 bit 13 must clear for $00F7 (got {y_1f:#06x})",
        )

    def test_check_ow84_door_matches_wind_tribe_85_and_loomi_84(self) -> None:
        # Wind Tribe Tower ($85 east half): left $0564 ($0CD6) & right $0566 ($0CD8)
        self.assertEqual(self._run_check_ow84(0x0564, 0x0CD6), (True, 0x0564))
        self.assertEqual(self._run_check_ow84(0x0566, 0x0CD8), (True, 0x0566))
        self.assertEqual(self._run_check_ow84(0x0564, 0x0001), (False, 0x0564))
        self.assertEqual(self._run_check_ow84(0x0566, 0x0001), (False, 0x0566))

        # Loomi Temple ($84 west half): left $039E ($0D87 or $BF/$BE) & right $03A0 ($0D88 -> Y-2)
        self.assertEqual(self._run_check_ow84(0x039E, 0x0D87), (True, 0x039E))
        self.assertEqual(self._run_check_ow84(0x039E, 0x0000, dp0=0x00BF, dp2=0x00BE), (True, 0x039E))
        self.assertEqual(self._run_check_ow84(0x03A0, 0x0D88), (True, 0x039E))
        self.assertEqual(self._run_check_ow84(0x03A0, 0x0001), (False, 0x03A0))

        # Unrelated mpos must miss
        self.assertEqual(self._run_check_ow84(0x0400, 0x0CD6), (False, 0x0400))


if __name__ == "__main__":
    unittest.main()
