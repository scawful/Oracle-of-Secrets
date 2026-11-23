#!/usr/bin/env python3
"""Unit tests for Scripts/Proposals/stage_sky_npc_placements.py and Sky NPC compatibility."""
from __future__ import annotations

import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
for _rel in ("Scripts/Proposals", "Scripts/Build", "Scripts/Tools"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_sprite_sheet_compat as cssc  # noqa: E402
import lyra_native_loaders as native  # noqa: E402
import stage_sky_npc_placements as stager  # noqa: E402

BASE_ROM_B68_1 = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-scratch/sky-swarm-20261122/base_rom_b68_1.sfc"
)


def make_synthetic_rom() -> bytearray:
    """Create a minimal 4 MiB LoROM buffer with valid Bank $09 pools & Room $00F7 header."""
    rom = bytearray(0x400000)
    # Bank $09 OW free tail (0x04D233..0x04D2B1 = 0xFF)
    for pc in range(0x04D233, 0x04D2B2):
        rom[pc] = 0xFF
    # Bank $09 empty-room sentinel at 0x04EC9E
    rom[0x04EC9E] = 0xFF
    # Expanded OW sprite pointer tables -> default empty $C881
    for tbl_pc in stager.OW_SPR_PTRS_EXPANDED:
        for m in range(0xA0):
            struct.pack_into("<H", rom, tbl_pc + m * 2, stager.EMPTY_OW_SPR_PTR)
    import scene_intent_common as sic

    hdr_tbl_snes = 0x228000
    hdr_tbl_pc = 0x110000
    rom[sic.PC_ROOM_HEADER_PTR] = hdr_tbl_snes & 0xFF
    rom[sic.PC_ROOM_HEADER_PTR + 1] = (hdr_tbl_snes >> 8) & 0xFF
    rom[sic.PC_ROOM_HEADER_PTR + 2] = (hdr_tbl_snes >> 16) & 0xFF
    rom[sic.PC_ROOM_HEADER_BANK] = 0x22
    # Room $00F7 header at $22:9002 (PC 0x111002), 14 bytes
    struct.pack_into("<H", rom, hdr_tbl_pc + stager.WIND_TRIBE_TEMPLE_ROOM * 2, 0x9002)
    rom[0x111002 + 3] = 0x13  # pre-stage spriteset
    # Room $00F7 initial sprite ptr -> $E7D7
    struct.pack_into("<H", rom, stager.UW_ROOM_SPR_PTRS_PC + stager.WIND_TRIBE_TEMPLE_ROOM * 2, 0xE7D7)
    return rom


class SkyNpcPlacementsTests(unittest.TestCase):
    def test_refuses_protected_paths(self) -> None:
        protected = [
            Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/oos168.sfc"),
            ROOT / "Roms" / "oos168.sfc",
            ROOT / "DevBuilds" / "test.sfc",
            Path("/Users/scawful/src/hobby/oracle-of-secrets/tmp_test.sfc"),
        ]
        for path in protected:
            with self.assertRaises(SystemExit) as cm:
                stager.ensure_safe_target(path)
            self.assertEqual(cm.exception.code, 3, f"Did not exit 3 for {path}")

    def test_apply_check_revert_and_pool_coexistence(self) -> None:
        rom = make_synthetic_rom()
        # Simulate Graveyard/Korok K1 using low end of Bank $09 OW pool (0x04D234..0x04D25F)
        k1_sentinel = bytes((i & 0x7F) for i in range(0x04D25F - 0x04D234)) + b"\xff"
        rom[0x04D234 : 0x04D234 + len(k1_sentinel)] = k1_sentinel
        # Simulate Wave 6 expanded rooms occupying 0x04EABC..0x04EAED
        wave6_sentinel = bytes(((i * 7 + 3) & 0xFF) for i in range(0x04EAEE - 0x04EABC))
        rom[0x04EABC:0x04EAEE] = wave6_sentinel

        pre_bytes = bytes(rom)
        pre_sha = stager.sha256_bytes(pre_bytes)

        staged, receipt = stager.stage_sky_npcs(pre_bytes)
        self.assertEqual(receipt["pre_sha256"], pre_sha)
        self.assertEqual(receipt["ow_npc_count"], 16)
        self.assertEqual(receipt["uw_npc_count"], 6)

        # Verify Graveyard/Korok K1 low-end OW pool & Wave 6 UW pool completely untouched
        self.assertEqual(staged[0x04D234 : 0x04D234 + len(k1_sentinel)], k1_sentinel)
        self.assertEqual(staged[0x04EABC:0x04EAEE], wave6_sentinel)
        self.assertEqual(staged[0x04D233], 0xFF)
        self.assertEqual(staged[0x04EC9E], 0xFF)

        # Verify verification pass
        chk = stager.verify_staged_rom(staged)
        self.assertTrue(chk["ok"])
        self.assertEqual(chk["room_f7_spriteset"], "0x3B")

        # Verify compare-and-swap revert restores bit-exact pre-image SHA-256
        reverted = stager.revert_sky_npcs(staged, receipt)
        self.assertEqual(stager.sha256_bytes(reverted), pre_sha)
        self.assertEqual(reverted, pre_bytes)

    def test_sprite_compat_rules_pass_for_staged_spritesets(self) -> None:
        # Global sheets for [0x3D, 0x84, 0x85, 0x42] = [0xB0, 0xF7, 0xF8, 0xB5]
        sheets = [0xB0, 0xF7, 0xF8, 0xB5]
        for map_id in (0x84, 0x85, 0x86, 0x8D, 0x8E):
            self.assertIsNone(
                cssc._check_sprite_rule(0x2F, sheets, "ow", map_id, 1, 0x3E),
                f"SkyLoomi failed compat on OW ${map_id:02X}",
            )
            self.assertIsNone(
                cssc._check_sprite_rule(0x3E, sheets, "ow", map_id, 1, 0x3F),
                f"SkyWindTribe failed compat on OW ${map_id:02X}",
            )
        self.assertIsNone(
            cssc._check_sprite_rule(0x2F, sheets, "dungeon", 0x00F7, -1, 0x7B),
            "SkyLoomi failed compat on Room $00F7",
        )
        self.assertIsNone(
            cssc._check_sprite_rule(0x3E, sheets, "dungeon", 0x00F7, -1, 0x7B),
            "SkyWindTribe failed compat on Room $00F7",
        )

    @unittest.skipUnless(BASE_ROM_B68_1.exists(), "Private base_rom_b68_1.sfc snapshot not present")
    def test_cli_roundtrip_on_base_rom_b68_1(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            staged_rom = td_path / "staged.sfc"
            reverted_rom = td_path / "reverted.sfc"
            receipt = td_path / "receipt.json"
            script = ROOT / "Scripts" / "Proposals" / "stage_sky_npc_placements.py"

            r_apply = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--in-rom",
                    str(BASE_ROM_B68_1),
                    "--out-rom",
                    str(staged_rom),
                    "--mode",
                    "apply",
                    "--receipt",
                    str(receipt),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r_apply.returncode, 0, r_apply.stderr + r_apply.stdout)

            r_chk = subprocess.run(
                [sys.executable, str(script), "--rom", str(staged_rom), "--mode", "check"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r_chk.returncode, 0, r_chk.stderr + r_chk.stdout)

            # Both runtime and native pointers must resolve to the authored bytes in every phase.
            staged = staged_rom.read_bytes()
            _, _, entries = native.read_native_directory(staged, experimental_page_tile16=True)
            for phase, mirror in enumerate(stager.OW_SPR_PTRS_EXPANDED):
                table = native.pc(entries[16 + phase][0])
                for map_id, actors in stager.SKY_OW_PLACEMENTS.items():
                    ptr, = struct.unpack_from("<H", staged, mirror + 2 * map_id)
                    self.assertEqual(struct.unpack_from("<H", staged, table + 2 * map_id)[0], ptr)
                    pc = native.pc(0x090000 | ptr)
                    expected = stager.encode_ow_sprite_list(actors)
                    self.assertEqual(staged[pc : pc + len(expected)], expected)
            replay, _ = stager.stage_sky_npcs(staged)
            self.assertEqual(replay, staged)

            # Verify zero NEW sheet mismatches introduced on Sky maps ($84/$85/$86/$8D/$8E) or Room $00F7
            rep = cssc.scan_rom_sprite_compat(staged_rom.read_bytes(), ROOT)
            sky_ow_bad = [
                e
                for e in rep["ow_sheet_mismatches"] + rep["ow_invalid_sheet_fmt"] + rep["ow_unmapped_sprites"]
                if e.get("map_id") in {"0x84", "0x85", "0x86", "0x8D", "0x8E"}
            ]
            f7_bad = [
                e
                for e in rep["dungeon_sheet_mismatches"] + rep["dungeon_invalid_sheet_fmt"] + rep["dungeon_unmapped_sprites"]
                if e.get("room_id") == "0x00F7"
            ]
            self.assertEqual(sky_ow_bad, [], f"Sky OW compat errors: {sky_ow_bad}")
            self.assertEqual(f7_bad, [], f"Room $00F7 compat errors: {f7_bad}")

            r_rev = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--in-rom",
                    str(staged_rom),
                    "--out-rom",
                    str(reverted_rom),
                    "--mode",
                    "revert",
                    "--receipt",
                    str(receipt),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r_rev.returncode, 0, r_rev.stderr + r_rev.stdout)
            rec = json.loads(receipt.read_text(encoding="utf-8"))
            self.assertEqual(stager.sha256_bytes(reverted_rom.read_bytes()), rec["pre_sha256"])


if __name__ == "__main__":
    unittest.main()
