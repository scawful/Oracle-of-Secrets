#!/usr/bin/env python3
"""Compiled 65816 CPU unit tests for Overworld/act1_redrock_gate.asm.

The Act I gate draws the vanilla big gray rock ($036D/$036E/$0374/$0375) at the
Beach Path $35 bridge mouth (28..29, 13..14) until the D3 crystal is set.

Regression (scawful 2026-12-13, "the liftable rock in front of the desert on the
beach cant be removed at all"): lifting the rock with the Glove replaces the 2x2
with the Map32UpdateTiles big-rock imprint, and the old gate re-sealed it on the
next frame, drawing the rock back under Link. The gate must leave the imprint.
"""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))
from _lakesnes_cache import Cpu, find_lakesnes, load_lakesnes_lib  # noqa: E402
from test_courage_island_gate import STUB_DRAW_MAP16_PERSIST, GateCpuHarness, snes_to_pc  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
GATE_ASM = ROOT / "Overworld" / "act1_redrock_gate.asm"

CRYSTALS = 0x7EF37A
D3_BIT = 0x40
# ZScream-remapped big-rock imprint row on the Oracle cartridge ($02AD02).
IMPRINT = (0x070C, 0x0932, 0x093B, 0x0DD0)
VANILLA_IMPRINT = (0x0DCD, 0x0DCE, 0x0DCF, 0x0DD0)
BOULDER = (0x036D, 0x036E, 0x0374, 0x0375)
OFFSETS = (0x06B8, 0x06BA, 0x0738, 0x073A)
FRESH_TILE = 0x00C6  # map data under the gate on $35


class RedRockHarness(GateCpuHarness):
    tick_label = "RedRockGate_FrameTick"


class Act1RedRockGateTests(unittest.TestCase):
    tmpdir: tempfile.TemporaryDirectory[str]
    lib: C.CDLL
    rom: bytes
    labels: dict[str, int]

    @classmethod
    def setUpClass(cls) -> None:
        asar = shutil.which("asar")
        lakesnes = find_lakesnes(root=ROOT)
        if not (asar and lakesnes):
            raise unittest.SkipTest("asar and lakesnes required")
        lib = load_lakesnes_lib(lakesnes=lakesnes, root=ROOT, cpu_cls=Cpu)
        assert lib is not None
        cls.lib = lib

        cls.tmpdir = tempfile.TemporaryDirectory(prefix="oos-redrock-gate-")
        tmp = Path(cls.tmpdir.name)
        rom_path = tmp / "fixture.sfc"
        asm_path = tmp / "main.asm"
        sym_path = tmp / "main.sym"
        fixture = bytearray(0x400000)
        # As in the real build: the input cartridge still holds the vanilla
        # imprint at $02AD02; Overworld/liftables_palette_fix.asm patches it to
        # IMPRINT and exports !Liftables_BigRockImprintTL before the gate.
        pc = snes_to_pc(0x02AD02)
        for i, tile in enumerate(VANILLA_IMPRINT):
            fixture[pc + 2 * i: pc + 2 * i + 2] = tile.to_bytes(2, "little")
        pc = snes_to_pc(0x1BBFAF)
        fixture[pc: pc + 3] = bytes((0xC9, 0x6D, 0x03))  # CMP.w #$036D
        rom_path.write_bytes(bytes(fixture))
        asm_path.write_text(
            f"""lorom
Crystals = ${CRYSTALS:06X}
!Crystal_D3_KalyxoCastle = ${D3_BIT:02X}
!Liftables_BigRockImprintTL = ${IMPRINT[0]:04X}
Overworld_DrawMap16_Persist = ${STUB_DRAW_MAP16_PERSIST:06X}
org ${STUB_DRAW_MAP16_PERSIST:06X}
  RTL
org $608000
incsrc "{GATE_ASM}"
""",
            encoding="utf-8",
        )
        proc = subprocess.run(
            [asar, "--no-title-check", "--fix-checksum=off", "--symbols=wla",
             f"--symbols-path={sym_path}", str(asm_path), str(rom_path)],
            capture_output=True, text=True,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        cls.rom = rom_path.read_bytes()
        cls.labels = {
            m.group(3): (int(m.group(1), 16) << 16) | int(m.group(2), 16)
            for m in re.finditer(r"(?m)^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", sym_path.read_text())
        }

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "tmpdir"):
            cls.tmpdir.cleanup()

    def _harness(self, *, tiles: tuple[int, int, int, int], area: int = 0x35, crystals: int = 0) -> RedRockHarness:
        h = RedRockHarness(self.lib, self.rom, self.labels)
        h.put(0x10, 0x09)
        h.put(0x11, 0x00)
        h.put(0x14, 0x00)
        h.put(0x1B, 0x00)
        h.put(0x8A, area)
        h.put(CRYSTALS, crystals)
        for off, tile in zip(OFFSETS, tiles):
            h.put16(0x7E2000 + off, tile)
        h.put16(0x00, 0x1111)
        h.put16(0x02, 0x2222)
        h.put16(0x0C, 0x3333)
        return h

    def _words(self, h: RedRockHarness) -> tuple[int, ...]:
        return tuple(h.get16(0x7E2000 + off) for off in OFFSETS)

    def test_fresh_map_before_d3_seals_bridge_mouth(self) -> None:
        h = self._harness(tiles=(FRESH_TILE,) * 4)
        try:
            h.call_tick()
            self.assertEqual(h.persist_calls, list(zip(OFFSETS, BOULDER)))
            self.assertEqual(self._words(h), BOULDER)
            self.assertEqual(h.get(0x14), 1)
            self.assertEqual((h.get16(0x00), h.get16(0x02), h.get16(0x0C)), (0x1111, 0x2222, 0x3333))
        finally:
            h.close()

    def test_sealed_rock_is_left_alone(self) -> None:
        h = self._harness(tiles=BOULDER)
        try:
            h.call_tick()
            self.assertEqual(h.persist_calls, [])
            self.assertEqual(h.get(0x14), 0)
        finally:
            h.close()

    def test_rock_lifted_with_glove_stays_lifted(self) -> None:
        h = self._harness(tiles=IMPRINT)
        try:
            for _ in range(3):
                h.call_tick()
            self.assertEqual(h.persist_calls, [], "gate redrew the rock over the lift imprint")
            self.assertEqual(self._words(h), IMPRINT)
            self.assertEqual(h.get(0x14), 0)
        finally:
            h.close()

    def test_d3_crystal_opens_the_bridge(self) -> None:
        h = self._harness(tiles=(FRESH_TILE,) * 4, crystals=D3_BIT)
        try:
            h.call_tick(mf=False, xf=False, dp=0x0100)
            self.assertEqual(h.persist_calls, [])
            self.assertEqual(self._words(h), (FRESH_TILE,) * 4)
        finally:
            h.close()

    def test_other_area_is_untouched(self) -> None:
        h = self._harness(tiles=(FRESH_TILE,) * 4, area=0x3D)
        try:
            h.call_tick()
            self.assertEqual(h.persist_calls, [])
        finally:
            h.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
