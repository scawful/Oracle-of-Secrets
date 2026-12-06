#!/usr/bin/env python3
"""Unit tests for check_tile16_pins.py, check_overlay_tile16.py, and check_sheet_reveal_safety.py."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
BUILD_DIR = ROOT / "Scripts" / "Build"
TOOLS_DIR = ROOT / "Scripts" / "Tools"
for p in (str(BUILD_DIR), str(TOOLS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import check_overlay_tile16 as cot  # noqa: E402
import check_sheet_reveal_safety as csrs  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402


def _make_synthetic_rom() -> bytearray:
    """Create a valid 2 MiB expanded-Tile16 ROM with RTL-terminated empty overlay streams."""
    rom = bytearray(0x200000)
    rom[ctp.TILE16_EXP_FLAG_PC] = 0x00  # expanded Tile16 at 0x1E8000
    rom[ctp.MAP32_EXP_FLAG_PC] = 0x04   # vanilla Map32
    # Point all 160 overlay streams at PC 0x077800 (SNES $0E:F800) with immediate RTL (0x6B)
    rtl_snes = 0x0EF800
    rom[ctp.snes_to_pc(rtl_snes)] = 0x6B
    for m in range(ctp.OVERLAY_MAPS):
        off = ctp.OVERLAY_PTRS_PC + m * 3
        rom[off:off + 3] = rtl_snes.to_bytes(3, "little")
    # Seed distinct 8-byte Tile16 definitions
    for tid in range(ctp.TILE16_COUNT):
        base = ctp.TILE16_EXPANDED_PC + tid * 8
        for q in range(4):
            w = (tid + q) & 0xFFFF
            rom[base + q * 2:base + q * 2 + 2] = w.to_bytes(2, "little")
    # Fill Map32 pointer tables with 0 (empty grids)
    return rom


class CheckTile16PinsTests(unittest.TestCase):
    def test_update_refused_without_allow_pin_rebase_env(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            rom_path = Path(td) / "test.sfc"
            pins_path = Path(td) / "pins.json"
            rom_path.write_bytes(_make_synthetic_rom())

            with mock.patch.dict(os.environ, {"OOS_ALLOW_PIN_REBASE": ""}, clear=False):
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    rc = ctp.main(["--rom", str(rom_path), "--pins", str(pins_path), "--update"])
                self.assertEqual(rc, 2)
                self.assertIn("Refusing --update: never rubber-stamp Tile16 pin drift.", err.getvalue())
                self.assertFalse(pins_path.exists())

                err2 = io.StringIO()
                with contextlib.redirect_stderr(err2):
                    rc2 = cot.main(["--rom", str(rom_path), "--pins", str(pins_path), "--update"])
                self.assertEqual(rc2, 2)
                self.assertIn("Refusing --update: never rubber-stamp Tile16 pin drift.", err2.getvalue())

    def test_free_range_and_check_exits_do_not_hide_broken_block_pin_or_unpinned_ref(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            asm_root = td_path / "asm_root"
            (asm_root / "Overworld").mkdir(parents=True)
            (asm_root / "Oracle_main.asm").write_text('incsrc "Overworld/test.asm"\n', encoding="utf-8")
            (asm_root / "Overworld" / "test.asm").write_text(
                "!GateOpenTile = $0500\n"
                "TestDraw:\n"
                "  LDA.w #!GateOpenTile\n"
                "  JSL Overworld_DrawMap16_Persist\n"
                "  RTL\n",
                encoding="utf-8",
            )

            rom = _make_synthetic_rom()
            rom_path = td_path / "test.sfc"
            pins_path = td_path / "pins.json"
            rom_path.write_bytes(rom)

            with mock.patch.dict(os.environ, {"OOS_ALLOW_PIN_REBASE": "unit test seed"}, clear=False):
                rc_seed = ctp.main([
                    "--rom", str(rom_path),
                    "--pins", str(pins_path),
                    "--root", str(asm_root),
                    "--update",
                ])
            self.assertEqual(rc_seed, 0)

            # Clean ROM passes both --free-range and --check-exits
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    ctp.main(["--rom", str(rom_path), "--pins", str(pins_path), "--root", str(asm_root), "--free-range", "4"]),
                    0,
                )
                self.assertEqual(
                    ctp.main(["--rom", str(rom_path), "--pins", str(pins_path), "--root", str(asm_root), "--check-exits"]),
                    0,
                )

            # Mutating a block-policy pin ($0500) MUST cause --free-range and --check-exits to return rc=1!
            clobbered = bytearray(rom)
            clobbered[ctp.TILE16_EXPANDED_PC + 0x0500 * 8] ^= 0xFF
            clobbered_path = td_path / "clobbered.sfc"
            clobbered_path.write_bytes(clobbered)

            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(
                    ctp.main(["--rom", str(clobbered_path), "--pins", str(pins_path), "--root", str(asm_root), "--free-range", "4"]),
                    1,
                )
                self.assertEqual(
                    ctp.main(["--rom", str(clobbered_path), "--pins", str(pins_path), "--root", str(asm_root), "--check-exits"]),
                    1,
                )
                # Explicit --skip-pin-check bypasses pin verification when needed for diagnostics
                self.assertEqual(
                    ctp.main([
                        "--rom", str(clobbered_path),
                        "--pins", str(pins_path),
                        "--root", str(asm_root),
                        "--free-range", "4",
                        "--skip-pin-check",
                    ]),
                    0,
                )

            # Adding an unpinned non-warn engine reference ($0501) MUST also return rc=1!
            (asm_root / "Overworld" / "test.asm").write_text(
                "!GateOpenTile = $0500\n"
                "TestDraw:\n"
                "  LDA.w #!GateOpenTile\n"
                "  JSL Overworld_DrawMap16_Persist\n"
                "  LDA.w #$0501\n"
                "  JSL Overworld_DrawMap16_Anywhere\n"
                "  RTL\n",
                encoding="utf-8",
            )
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(
                    ctp.main(["--rom", str(rom_path), "--pins", str(pins_path), "--root", str(asm_root), "--free-range", "4"]),
                    1,
                )

    def test_repo_asm_and_vanilla_engine_pins_collected(self) -> None:
        rom = _make_synthetic_rom()
        pins = ctp.collect_all_pins(bytes(rom), ROOT)

        expected_ids = {
            # Vanilla Bank $02/$1B open doors & weather vane
            0x0DB4, 0x0DB5,
            0x0DB6, 0x0DB7, 0x0DB8, 0x0DB9, 0x0DBA, 0x0DBB, 0x0DBC, 0x0DBD,
            0x0E24,
            # Overworld/entrances.asm CMP.w doorway triggers + OverworldDoorStyles
            # (0x0F98/0x0F99 retired in 214f8aa9f; Wayward R24 matches $0126/$01A9 below arch)
            0x025F, 0x0264, 0x0D87, 0x0D88, 0x04F6, 0x04FF, 0x0BD8, 0x0246, 0x0247,
            0x00FB, 0x00FC, 0x0126, 0x01A9, 0x0B82, 0x0B83, 0x01BB, 0x0476,
            # Wolf dig, Maku closed mouth, Courage gate, Kalyxo boat
            0x0FF2,
            0x0C02, 0x0C00, 0x0C03, 0x0C07,
            0x0FAE, 0x0FAF, 0x08AC,
            0x0FC0, 0x085E, 0x02CD, 0x02C3,
            # Horse tables & Eon Jabu maw + seafloor
            0x00CB, 0x0078, 0x007B, 0x043A, 0x02D6, 0x0EF2, 0x0EF4,
            0x0F90, 0x0F91, 0x0FF0, 0x02B8,
            0x0818, 0x0819, 0x081A, 0x081B, 0x0DAB, 0x0DAC, 0x0DAD, 0x0DAE, 0x0DAF,
            0x0E0C, 0x0E14,
        }
        missing = sorted(f"0x{t:03X}" for t in expected_ids if t not in pins)
        self.assertEqual(missing, [], f"Missing expected engine/ASM Tile16 pins: {missing}")
        self.assertIn("Overworld/overworld.asm:read_3D8000", pins[0x0247]["users"])

    def test_compile_time_read2_3d8000_expression_collected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            asm_root = Path(td)
            (asm_root / "Overworld").mkdir(parents=True)
            (asm_root / "Overworld" / "overworld.asm").write_text(
                "!GladeDoorTile = $07F9\n"
                "!GladeTrigger #= read2($3D8000+($07F9*8))&$01FF\n"
                "assert read2($3D8000+(!GladeDoorTile*8)) != $0000\n",
                encoding="utf-8",
            )
            refs = ctp.extract_asm_draw_persist_refs(asm_root)
            self.assertIn(0x07F9, refs)

    def test_sheet_reveal_safety_uses_rehomed_reveal_ids(self) -> None:
        m = csrs.INTERACTIVE_MATCH_TO_REVEAL
        self.assertEqual(m[0x020F], (0x0DCA,))
        self.assertEqual(m[0x0239], (0x0DCA,))
        self.assertEqual(m[0x0FF2], (0x05D3,))
        self.assertEqual(m[0x021B], (0x05D5,))
        self.assertEqual(csrs.SECRET_HOLE_REVEAL, 0x0704)
        self.assertEqual(m[0x036D], (0x070C, 0x0932, 0x093B, 0x0DD0))


if __name__ == "__main__":
    unittest.main()
