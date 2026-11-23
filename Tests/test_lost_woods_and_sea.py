#!/usr/bin/env python3
"""Compiled Asar + 65816 execution tests for Overworld/lost_woods.asm.

Covers:
  - Lost Woods (LW $29): free East ($2A) exit, N->W->S->W completion + chime,
    combo3 reset on wrong move, corrupt combo counter hardening, and exact
    Small-to-Small $84 tilemap clamps across all neighbor sizes/quadrants.
  - Lost Sea (SW $A5): free West ($A4) exit, unconditional North ($9D) self-loop
    safety across every combo state (never enters overlay $9D), N->E->S->E
    completion into Shrine of Courage ($A6) with chime, and 4-way shifts + $84.
  - LostWoods_RecalculateScroll: 16-bit BG1/BG2 H/V scroll clamp & ABI.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
ASAR_BIN = os.environ.get("ASAR_BIN") or shutil.which("asar")

sys.path.insert(0, str(ROOT / "Tests"))
from _lakesnes_cache import find_lakesnes as _cache_find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402

LAKESNES_DIR = _cache_find_lakesnes(root=ROOT)

# Neighbor cell IDs
LW_AREA = 0x29
LW_N, LW_W, LW_S, LW_E = 0x21, 0x28, 0x31, 0x2A

LS_AREA = 0xA5
LS_N, LS_W, LS_S, LS_E = 0x9D, 0xA4, 0xAD, 0xA6

COMBO_CTR = 0x1CF7


def _build_harness(directory: Path, *, native: int) -> tuple[bytes, dict[str, int]]:
    rom_path = directory / f"lw_{native}.sfc"
    asm_path = directory / f"lw_{native}.asm"
    sym_path = directory / f"lw_{native}.sym"
    rom_path.write_bytes(bytes(0x600000))

    asm_src = f"""
lorom
!SPECIAL_OVERWORLD_NATIVE = {native}

org $348000
Lyra_ReadParent:
  LDA.l $7F0000, X
  RTL

Pool_Overworld_ActualScreenID_New = $7F0000

incsrc "{ROOT / 'Overworld' / 'lost_woods.asm'}"
"""
    asm_path.write_text(asm_src, encoding="utf-8")
    proc = subprocess.run(
        [
            ASAR_BIN,
            "--no-title-check",
            "--fix-checksum=off",
            "--symbols=wla",
            f"--symbols-path={sym_path}",
            str(asm_path),
            str(rom_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(f"asar failed (native={native}):\n{proc.stdout}\n{proc.stderr}")
    labels: dict[str, int] = {}
    for bank, offset, name in re.findall(
        r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+([A-Za-z0-9_.:]+)$",
        sym_path.read_text(encoding="utf-8"),
        re.M,
    ):
        labels[name] = (int(bank, 16) << 16) | int(offset, 16)
    return rom_path.read_bytes(), labels


def _run_jsl(
    f: Fixture,
    addr: int,
    *,
    a: int = 0,
    x: int = 0,
    y: int = 0,
    db: int = 0x02,
    max_steps: int = 1000,
) -> None:
    cpu = f.cpu
    cpu.k = (addr >> 16) & 0xFF
    cpu.pc = addr & 0xFFFF
    cpu.a = a & 0xFF
    cpu.x = x & 0xFF
    cpu.y = y & 0xFF
    cpu.db = db
    cpu.dp = 0
    cpu.e = False
    cpu.mf = True
    cpu.xf = True
    initial_sp = cpu.sp
    for b in (0x7E, 0x6F, 0xFF):
        f.put(cpu.sp, b)
        cpu.sp -= 1
    for _ in range(max_steps):
        if cpu.k == 0x7E and cpu.pc == 0x7000:
            assert cpu.sp == initial_sp, f"Stack imbalance: sp={cpu.sp:04X} vs {initial_sp:04X}"
            assert not f.bad_writes, f"Bad ROM/IO writes: {f.bad_writes}"
            return
        f.lib.cpu_runOpcode(f.p)
    raise AssertionError(f"Did not RTL from ${addr:06X} (ended ${cpu.k:02X}:{cpu.pc:04X})")


@unittest.skipUnless(ASAR_BIN and LAKESNES_DIR, "asar and lakesnes required")
class LostWoodsAndSeaCompiledTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(prefix="oos-lw-sea-")
        cls.lib = load_lakesnes_lib(lakesnes=LAKESNES_DIR, root=ROOT, cpu_cls=Cpu)
        cls.rom_native, cls.labels_native = _build_harness(Path(cls.tmp.name), native=1)
        cls.rom_legacy, cls.labels_legacy = _build_harness(Path(cls.tmp.name), native=0)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def _fresh(self, *, native: bool = True) -> tuple[Fixture, dict[str, int]]:
        rom = self.rom_native if native else self.rom_legacy
        labels = self.labels_native if native else self.labels_legacy
        f = Fixture(self.lib, rom, labels)
        # Default parent table: identity except Large/Wide neighbors
        for i in range(0xC0):
            f.put(0x7F0000 + i, i)
        f.put(0x7F0000 + 0x21, 0x18)  # $21 is SE of Large $18
        f.put(0x7F0000 + 0x31, 0x30)  # $31 is NE of Wide $30
        f.put(0x7F0000 + 0xA6, 0xA6)  # $A6 is NW of Large $A6
        f.put(0x7F0000 + 0xA7, 0xA6)
        f.put(0x7F0000 + 0xAE, 0xA6)
        f.put(0x7F0000 + 0xAF, 0xA6)
        return f, labels

    def _seed_state(
        self,
        f: Fixture,
        *,
        area: int,
        dir_bit: int,
        m84: int,
        combo: int = 0,
        link_y: int = 0x0A00,
        link_x: int = 0x0200,
        bg_y: int = 0x0A00,
        bg_x: int = 0x0200,
        cell2: int = 0x0052,
    ) -> None:
        f.put(0x00, dir_bit)
        f.put(0x8A, area)
        f.put(COMBO_CTR, combo)
        f.put(0x012F, 0x00)
        f.word(0x84, m84)
        f.word(0x20, link_y)
        f.word(0x22, link_x)
        f.word(0xE6, bg_y)
        f.word(0xE8, bg_y)
        f.word(0xE0, bg_x)
        f.word(0xE2, bg_x)
        f.word(0x0610, bg_y)
        f.word(0x0612, bg_y + 0x0120)
        f.word(0x0614, bg_x)
        f.word(0x0616, bg_x + 0x0100)
        f.word(0x0700, cell2)

    def _rd16(self, f: Fixture, addr: int) -> int:
        return f.get(addr) | (f.get(addr + 1) << 8)

    def test_lyra_call_labels_and_passthrough(self) -> None:
        self.assertEqual(self.labels_native["LostWoods"], 0xA0F000)
        self.assertIn("LyraCall_Parent_0", self.labels_native)
        self.assertIn("LyraCall_Parent_1", self.labels_native)

        for native in (True, False):
            f, labels = self._fresh(native=native)
            try:
                self._seed_state(f, area=0x2A, dir_bit=0x01, m84=0x0360, combo=3)
                _run_jsl(f, labels["LostWoods"], a=0x2A, x=0x21)
                self.assertEqual(f.cpu.a & 0xFF, 0x18)
                self.assertEqual(f.get(COMBO_CTR), 0)
                self.assertEqual(f.get(0x00), 0x01)
                self.assertEqual(self._rd16(f, 0x84), 0x0360)
                self.assertTrue(f.cpu.mf and f.cpu.xf)
            finally:
                f.close()

    def test_lost_woods_full_combo_wrong_moves_and_combo3_reset(self) -> None:
        f, labels = self._fresh()
        try:
            # 1. Free East ($2A) exit clears combo and leaves $84 untouched
            self._seed_state(f, area=LW_AREA, dir_bit=0x01, m84=0x0460, combo=2)
            _run_jsl(f, labels["LostWoods"], a=LW_AREA, x=LW_E)
            self.assertEqual(f.cpu.a & 0xFF, LW_E)
            self.assertEqual(f.get(COMBO_CTR), 0)
            self.assertEqual(self._rd16(f, 0x84), 0x0460)
            self.assertEqual(f.get(0x012F), 0x00)

            # 2. Valid combo N($21) -> W($28) -> S($31) -> W($28)
            # Step 0: N ($21, Large SE added +$2040 onto col=$0014 -> $2054 -> must clamp to $1014!)
            self._seed_state(f, area=LW_AREA, dir_bit=0x08, m84=0x2054, combo=0,
                             link_y=0x0A00, bg_y=0x0A00, cell2=0x0052)
            _run_jsl(f, labels["LostWoods"], a=LW_AREA, x=LW_N)
            self.assertEqual(f.cpu.a & 0xFF, LW_AREA)
            self.assertEqual(f.get(COMBO_CTR), 1)
            self.assertEqual(self._rd16(f, 0x84), 0x1014)
            self.assertEqual(self._rd16(f, 0x20), 0x0C00)
            self.assertEqual(self._rd16(f, 0xE6), 0x0C00)
            self.assertEqual(self._rd16(f, 0xE8), 0x0C00)
            self.assertEqual(self._rd16(f, 0x0610), 0x0C00)
            self.assertEqual(self._rd16(f, 0x0612), 0x0D20)
            self.assertEqual(f.get(0x0700), 0x62)
            self.assertEqual(f.get(0x00), 0x08)

            # Step 1: W ($28, Small added +$0040 onto row=$0580 -> $05C0 -> stays $05C0)
            self._seed_state(f, area=LW_AREA, dir_bit=0x02, m84=0x05C0, combo=1,
                             link_x=0x0200, bg_x=0x0200, cell2=0x0052)
            _run_jsl(f, labels["LostWoods"], a=LW_AREA, x=LW_W)
            self.assertEqual(f.cpu.a & 0xFF, LW_AREA)
            self.assertEqual(f.get(COMBO_CTR), 2)
            self.assertEqual(self._rd16(f, 0x84), 0x05C0)
            self.assertEqual(self._rd16(f, 0x22), 0x0400)
            self.assertEqual(self._rd16(f, 0xE0), 0x0400)
            self.assertEqual(self._rd16(f, 0xE2), 0x0400)
            self.assertEqual(self._rd16(f, 0x0614), 0x0400)
            self.assertEqual(self._rd16(f, 0x0616), 0x0500)
            self.assertEqual(f.get(0x0700), 0x54)
            self.assertEqual(f.get(0x00), 0x02)

            # Step 2: S ($31, Wide NE added +$1840 onto col=$001A -> $185A -> must clamp to $181A!)
            self._seed_state(f, area=LW_AREA, dir_bit=0x04, m84=0x185A, combo=2,
                             link_y=0x0BF0, bg_y=0x0B00, cell2=0x0052)
            _run_jsl(f, labels["LostWoods"], a=LW_AREA, x=LW_S)
            self.assertEqual(f.cpu.a & 0xFF, LW_AREA)
            self.assertEqual(f.get(COMBO_CTR), 3)
            self.assertEqual(self._rd16(f, 0x84), 0x181A)
            self.assertEqual(self._rd16(f, 0x20), 0x09F0)
            self.assertEqual(self._rd16(f, 0xE6), 0x0900)
            self.assertEqual(self._rd16(f, 0xE8), 0x0900)
            self.assertEqual(f.get(0x0700), 0x42)

            # Step 3 wrong move (N or S at combo3 MUST reset ComboCounter to 0!)
            for wrong_x, dir_bit, m84_in, m84_exp in (
                (LW_N, 0x08, 0x205C, 0x101C),
                (LW_S, 0x04, 0x185E, 0x181E),
            ):
                self._seed_state(f, area=LW_AREA, dir_bit=dir_bit, m84=m84_in, combo=3)
                _run_jsl(f, labels["LostWoods"], a=LW_AREA, x=wrong_x)
                self.assertEqual(f.cpu.a & 0xFF, LW_AREA)
                self.assertEqual(f.get(COMBO_CTR), 0, f"combo3 wrong move {wrong_x:#x} failed to reset")
                self.assertEqual(self._rd16(f, 0x84), m84_exp)
                self.assertEqual(f.get(0x012F), 0x00)

            # Step 3 valid move: W ($28) completes combo, plays chime $1B, resets counter
            self._seed_state(f, area=LW_AREA, dir_bit=0x02, m84=0x0440, combo=3)
            _run_jsl(f, labels["LostWoods"], a=LW_AREA, x=LW_W)
            self.assertEqual(f.cpu.a & 0xFF, LW_W)
            self.assertEqual(f.get(COMBO_CTR), 0)
            self.assertEqual(f.get(0x012F), 0x1B)
            self.assertEqual(self._rd16(f, 0x84), 0x0440)

            # Corrupt ComboCounter >= 4 MUST NOT win on West; resets to 0 and loops
            for bad_c in (4, 0x7F, 0xFF):
                self._seed_state(f, area=LW_AREA, dir_bit=0x02, m84=0x0440, combo=bad_c)
                _run_jsl(f, labels["LostWoods"], a=LW_AREA, x=LW_W)
                self.assertEqual(f.cpu.a & 0xFF, LW_AREA)
                self.assertEqual(f.get(COMBO_CTR), 0)
                self.assertEqual(f.get(0x012F), 0x00)
        finally:
            f.close()

    def test_lost_sea_a5_north_safety_and_full_combo(self) -> None:
        f, labels = self._fresh()
        try:
            # 1. Free West ($A4) exit always returns $A4 and clears combo
            for c in (0, 1, 2, 3):
                self._seed_state(f, area=LS_AREA, dir_bit=0x02, m84=0x0640, combo=c, cell2=0x004A)
                _run_jsl(f, labels["LostWoods"], a=LS_AREA, x=LS_W)
                self.assertEqual(f.cpu.a & 0xFF, LS_W)
                self.assertEqual(f.get(COMBO_CTR), 0)
                self.assertEqual(f.get(0x012F), 0x00)

            # 2. North ($9D fog overlay) MUST ALWAYS loop back to $A5 for EVERY combo state!
            for c in (0, 1, 2, 3, 4, 0xFF):
                self._seed_state(f, area=LS_AREA, dir_bit=0x08, m84=0x2058, combo=c,
                                 link_y=0x0800, bg_y=0x0800, cell2=0x004A)
                _run_jsl(f, labels["LostWoods"], a=LS_AREA, x=LS_N)
                self.assertEqual(f.cpu.a & 0xFF, LS_AREA, f"$A5 N leaked to ${f.cpu.a & 0xFF:02X} at combo={c}")
                self.assertEqual(f.get(COMBO_CTR), 1 if c == 0 else 0)
                self.assertEqual(self._rd16(f, 0x84), 0x1018)
                self.assertEqual(self._rd16(f, 0x20), 0x0A00)
                self.assertEqual(self._rd16(f, 0xE6), 0x0A00)
                self.assertEqual(self._rd16(f, 0xE8), 0x0A00)
                self.assertEqual(f.get(0x0700), 0x5A)
                self.assertEqual(f.get(0x00), 0x08)

            # 3. Full valid combo: N($9D) -> E($A6) -> S($AD) -> E($A6)
            # Step 0: N ($9D)
            self._seed_state(f, area=LS_AREA, dir_bit=0x08, m84=0x1016, combo=0,
                             link_y=0x0800, bg_y=0x0800, cell2=0x004A)
            _run_jsl(f, labels["LostWoods"], a=LS_AREA, x=LS_N)
            self.assertEqual(f.cpu.a & 0xFF, LS_AREA)
            self.assertEqual(f.get(COMBO_CTR), 1)
            self.assertEqual(self._rd16(f, 0x84), 0x1016)

            # Step 1: E ($A6) -> loops with CASE_RIGHT (shifts X -$0200, $0700 -= 2, clamps $84)
            self._seed_state(f, area=LS_AREA, dir_bit=0x01, m84=0x1660, combo=1,
                             link_x=0x0BF0, bg_x=0x0B00, cell2=0x004A)
            _run_jsl(f, labels["LostWoods"], a=LS_AREA, x=LS_E)
            self.assertEqual(f.cpu.a & 0xFF, LS_AREA)
            self.assertEqual(f.get(COMBO_CTR), 2)
            self.assertEqual(self._rd16(f, 0x84), 0x0660)
            self.assertEqual(self._rd16(f, 0x22), 0x09F0)
            self.assertEqual(self._rd16(f, 0xE0), 0x0900)
            self.assertEqual(self._rd16(f, 0xE2), 0x0900)
            self.assertEqual(self._rd16(f, 0x0614), 0x0900)
            self.assertEqual(self._rd16(f, 0x0616), 0x0A00)
            self.assertEqual(f.get(0x0700), 0x48)
            self.assertEqual(f.get(0x00), 0x01)

            # Step 2: S ($AD) -> loops with CASE_DOWN
            self._seed_state(f, area=LS_AREA, dir_bit=0x04, m84=0x1852, combo=2,
                             link_y=0x09F0, bg_y=0x0900, cell2=0x004A)
            _run_jsl(f, labels["LostWoods"], a=LS_AREA, x=LS_S)
            self.assertEqual(f.cpu.a & 0xFF, LS_AREA)
            self.assertEqual(f.get(COMBO_CTR), 3)
            self.assertEqual(self._rd16(f, 0x84), 0x1812)
            self.assertEqual(self._rd16(f, 0x20), 0x07F0)
            self.assertEqual(f.get(0x0700), 0x3A)

            # Step 3: E ($A6 Shrine of Courage) -> exits with fanfare $1B, preserves $84
            self._seed_state(f, area=LS_AREA, dir_bit=0x01, m84=0x0460, combo=3, cell2=0x004A)
            _run_jsl(f, labels["LostWoods"], a=LS_AREA, x=LS_E)
            self.assertEqual(f.cpu.a & 0xFF, LS_E)
            self.assertEqual(f.get(COMBO_CTR), 0)
            self.assertEqual(f.get(0x012F), 0x1B)
            self.assertEqual(self._rd16(f, 0x84), 0x0460)

            # 4. Wrong moves at every step reset combo cleanly
            for step, wrong_x, dir_bit in (
                (0, LS_E, 0x01),
                (0, LS_S, 0x04),
                (1, LS_N, 0x08),
                (1, LS_S, 0x04),
                (2, LS_N, 0x08),
                (2, LS_E, 0x01),
                (3, LS_N, 0x08),
                (3, LS_S, 0x04),
            ):
                self._seed_state(f, area=LS_AREA, dir_bit=dir_bit, m84=0x1040, combo=step, cell2=0x004A)
                _run_jsl(f, labels["LostWoods"], a=LS_AREA, x=wrong_x)
                self.assertEqual(f.cpu.a & 0xFF, LS_AREA)
                self.assertEqual(f.get(COMBO_CTR), 0)
                self.assertEqual(f.get(0x012F), 0x00)
        finally:
            f.close()

    def test_exhaustive_84_clamps_across_all_rows_cols_and_neighbor_sizes(self) -> None:
        f, labels = self._fresh()
        try:
            # UP: all 32 cols x all 4 neighbor ByScreen deltas (+$1000, +$1040, +$2000, +$2040)
            for col in range(32):
                m_col = col * 2
                for delta in (0x1000, 0x1040, 0x2000, 0x2040):
                    self._seed_state(f, area=LW_AREA, dir_bit=0x08, m84=(m_col + delta) & 0xFFFF, combo=0)
                    _run_jsl(f, labels["LostWoods"], a=LW_AREA, x=LW_N)
                    self.assertEqual(self._rd16(f, 0x84), 0x1000 | m_col)

            # DOWN: all 32 cols x both neighbor deltas (+$1800, +$1840)
            for col in range(32):
                m_col = col * 2
                for delta in (0x1800, 0x1840):
                    self._seed_state(f, area=LW_AREA, dir_bit=0x04, m84=(m_col + delta) & 0xFFFF, combo=0)
                    _run_jsl(f, labels["LostWoods"], a=LW_AREA, x=LW_S)
                    self.assertEqual(self._rd16(f, 0x84), 0x1800 | m_col)

            # LEFT: all 32 rows x all 4 neighbor deltas (+$0040, +$1040, +$0080, +$1080)
            for row in range(32):
                m_row = row * 0x80
                for delta in (0x0040, 0x1040, 0x0080, 0x1080):
                    self._seed_state(f, area=LW_AREA, dir_bit=0x02, m84=(m_row + delta) & 0xFFFF, combo=0)
                    _run_jsl(f, labels["LostWoods"], a=LW_AREA, x=LW_W)
                    self.assertEqual(self._rd16(f, 0x84), m_row | 0x0040,
                                     f"LEFT clamp mismatch row={row} delta=${delta:04X}")

            # RIGHT: all 32 rows x both neighbor deltas (+$0060, +$1060)
            for row in range(32):
                m_row = row * 0x80
                for delta in (0x0060, 0x1060):
                    self._seed_state(f, area=LS_AREA, dir_bit=0x01, m84=(m_row + delta) & 0xFFFF, combo=0)
                    _run_jsl(f, labels["LostWoods"], a=LS_AREA, x=LS_E)
                    self.assertEqual(self._rd16(f, 0x84), m_row | 0x0060,
                                     f"RIGHT clamp mismatch row={row} delta=${delta:04X}")
        finally:
            f.close()

    def test_recalculate_scroll_writes_16bit_bg1_and_bg2(self) -> None:
        f, labels = self._fresh()
        try:
            f.word(0x0600, 0x0800)  # Y min
            f.word(0x0602, 0x091E)  # Y max
            f.word(0x0604, 0x0600)  # X min
            f.word(0x0606, 0x0700)  # X max
            f.word(0x20, 0x08F0)    # 0x08F0 - 0x70 = 0x0880 (in bounds)
            f.word(0x22, 0x0720)    # 0x0720 - 0x80 = 0x06A0 (in bounds)
            f.put(0x00, 0xA5)
            _run_jsl(f, labels["LostWoods_RecalculateScroll"], db=0x00)
            self.assertEqual(self._rd16(f, 0xE6), 0x0880)
            self.assertEqual(self._rd16(f, 0xE8), 0x0880)
            self.assertEqual(self._rd16(f, 0xE0), 0x06A0)
            self.assertEqual(self._rd16(f, 0xE2), 0x06A0)
            self.assertEqual(f.get(0x00), 0xA5)
            self.assertEqual(f.cpu.db, 0x00)
            self.assertTrue(f.cpu.mf)
        finally:
            f.close()


if __name__ == "__main__":
    unittest.main()
