"""Unit tests for Scripts/Build/check_yaze_owned_writes.py."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "Scripts" / "Build"))
import check_yaze_owned_writes as cyw  # noqa: E402
import version_stamp  # noqa: E402


def _make_synthetic_rom(size: int = 0x200000) -> bytearray:
    rom = bytearray(size)
    # Mark expanded Tile16 and Map32 active so those tables are audited.
    rom[0x02FD28] = 0xA9
    rom[0x01772E] = 0x05
    # Command length table at PC 0x07536B ($0E:D36B): all 1-byte commands.
    for cmd in range(0x67, 0x80):
        rom[version_stamp.CMD_LENGTHS_PC + cmd] = 1
    # Populate messages $00..$C7 in vanilla message region 1 (PC 0x0E0000).
    pc = version_stamp.REGION1_PC
    for idx in range(version_stamp.MESSAGE_ID):
        rom[pc] = version_stamp.END
        pc += 1
    # Message $C7: "A" [LINE2] "v0.9.0-b12" [LINE3] "B" [END]
    msg_c7 = bytes([0x00, version_stamp.LINE2]) + bytes(
        version_stamp.encode_char(c) for c in "v0.9.0-b12"
    ) + bytes([version_stamp.LINE3, 0x01, version_stamp.END])
    rom[pc:pc + len(msg_c7)] = msg_c7
    return rom


class CheckYazeOwnedWritesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.base_bytes = _make_synthetic_rom()
        self.base_path = self.dir / "base.sfc"
        self.built_path = self.dir / "built.sfc"
        self.manifest_path = self.dir / "hack_manifest.json"
        self.manifest = {
            "editor_managed_regions": {
                "regions": [{"start": "0x228280", "end": "0x2292B0"}]
            },
            "dungeon_stream_regions": {
                "objects": {
                    "data_regions": [{"start": "0x0A8000", "end": "0x0A8100"}],
                    "allocation_regions": [],
                    "pointer_table": "0x09F000",
                    "pointer_count": 4,
                    "pointer_encoding": "long24",
                }
            },
            "graphics_sheet_regions": {
                "allocation_regions": [{"start": "0x5DA000", "end": "0x5DB000"}]
            },
        }
        self.base_path.write_bytes(bytes(self.base_bytes))
        self.manifest_path.write_text(json.dumps(self.manifest))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _audit(self, built: bytearray) -> dict:
        self.built_path.write_bytes(bytes(built))
        return cyw.audit_yaze_owned_writes(
            base_rom_path=self.base_path,
            rom_path=self.built_path,
            manifest_path=self.manifest_path,
            check_boat_tiles=False,
        )

    def test_identical_rom_passes(self) -> None:
        report = self._audit(bytearray(self.base_bytes))
        self.assertEqual(report["violation_count"], 0)
        self.assertEqual(report["allowlisted_diff_bytes"], 0)

    def test_entrance_table_clobber_fails(self) -> None:
        # Reproduce the former Items/ice_rod.asm $0F:85B8 write into entrance $77.
        built = bytearray(self.base_bytes)
        built[0x0785B8:0x0785BC] = b"\x83\x1D\x83\x1D"
        report = self._audit(built)
        self.assertEqual(report["violation_count"], 1)
        self.assertEqual(report["violations"][0]["table"], "expanded_entrances")
        self.assertEqual(report["violations"][0]["start_snes"], "$0F85B8")

    def test_entrance_8a_allowlisted_but_neighbor_89_fails(self) -> None:
        built = bytearray(self.base_bytes)
        built[0x078114:0x078116] = b"\x26\x01"
        built[0x079F8A] = 0x12
        report = self._audit(built)
        self.assertEqual(report["violation_count"], 0)
        self.assertEqual(report["allowlisted_diff_bytes"], 3)

        # Touching reserved Act III neighbor Ent $89 ($0F:8112) must fail loudly.
        built[0x078112:0x078114] = b"\x29\x01"
        report2 = self._audit(built)
        self.assertEqual(report2["violation_count"], 1)
        self.assertEqual(report2["violations"][0]["table"], "expanded_entrances")
        self.assertEqual(report2["violations"][0]["start_snes"], "$0F8112")

    def test_zsco_rain_flag_write_fails(self) -> None:
        built = bytearray(self.base_bytes)
        built[0x140146] = 0xFF
        report = self._audit(built)
        self.assertEqual(report["violation_count"], 1)
        self.assertEqual(report["violations"][0]["table"], "zsco_pool_tables")

    def test_editor_managed_write_fails(self) -> None:
        built = bytearray(self.base_bytes)
        built[cyw.snes_to_pc(0x228280)] = 0x42
        report = self._audit(built)
        self.assertEqual(report["violation_count"], 1)
        self.assertIn("editor_managed", report["violations"][0]["table"])

    def test_version_stamp_c7_line2_allowed_but_stray_message_write_fails(self) -> None:
        built = bytearray(self.base_bytes)
        # Modify ONLY message $C7 line 2 ("12" -> "70").
        start, _end = version_stamp.find_message(bytes(self.base_bytes), version_stamp.MESSAGE_ID)
        line2_start = start + 2
        built[line2_start + 8] = version_stamp.encode_char("7")
        built[line2_start + 9] = version_stamp.encode_char("0")
        report = self._audit(built)
        self.assertEqual(report["violation_count"], 0)
        self.assertEqual(report["allowlisted_diff_bytes"], 2)

        # Now also modify an unrelated byte in message region 1 -> must fail.
        built[version_stamp.REGION1_PC + 0x400] = 0x55
        report2 = self._audit(built)
        self.assertEqual(report2["violation_count"], 1)
        self.assertEqual(report2["violations"][0]["table"], "vanilla_messages_r1")

    def test_allowlisted_sky_and_ranch_writes_pass_but_adjacent_bytes_fail(self) -> None:
        built = bytearray(self.base_bytes)
        built[0x0060B3:0x0060BB] = b"\x0A\x01\xE8\x08\x0E\x22\x1B\x0F"  # SkyMainGroup08
        built[0x005DBF:0x005DC3] = b"\xE9\xEB\x22\xED"                  # SkySecondaryGroup0A
        built[0x075480:0x075484] = b"\x1C\x04\x03\x0A"                  # SkyPaletteSet08
        built[0x015ED3:0x015ED5] = b"\xAA\x11"                          # ranch_exit_2e_landing
        report = self._audit(built)
        self.assertEqual(report["violation_count"], 0)
        self.assertEqual(report["allowlisted_diff_bytes"], 18)

        # Adjacent unallowlisted byte in gfx_main_blocksets ($00:E0BB) must fail.
        built[0x0060BB] = 0x77
        report2 = self._audit(built)
        self.assertEqual(report2["violation_count"], 1)
        self.assertEqual(report2["violations"][0]["table"], "gfx_main_blocksets")

    def test_boat_tile_parity_catches_desync(self) -> None:
        class FakeCtx:
            def __init__(self, _rom, root=None):
                pass

            def area_grid(self, area):
                grid = [[0x0000] * 64 for _ in range(32)]
                if area == 0x30:
                    grid[21][10] = 0x0FC0
                elif area == 0x99:
                    grid[19][23] = 0x0999  # drifted from $085E!
                return area, (2 if area == 0x30 else 0), grid

        with mock.patch("check_overworld_seams.OverworldContext", FakeCtx):
            errs = cyw.check_kalyxo_boat_live_tiles(bytes(self.base_bytes), root=REPO_ROOT)
        self.assertEqual(len(errs), 1)
        self.assertIn("Boat_IslandCache", errs[0])
        self.assertIn("$0999", errs[0])
        self.assertIn("$085E", errs[0])


if __name__ == "__main__":
    unittest.main()
