#!/usr/bin/env python3
"""Unit and integration tests for Scripts/Proposals/stage_sky_islands_overworld.py.

Verifies:
  1. Path safety refusal on live `.yazeproj`, `Roms/`, `DevBuilds/`, and main checkout.
  2. Autotiler orthogonal cliff grammar invariants.
  3. End-to-end staging onto a private temporary ROM copy:
     - 0 mutations in locked $8E/$8F bridge end boxes (decisions.org:5885)
     - 0 mutations in preserved $87 Aether Spire facade, Ent $29, Exit #66
     - Preserved $8C Soaring landing (14,11)->(14,12) & Small parent/size
     - Wide 2x1 $84+$85 native & legacy table sync
     - Wind Tribe Temple Ent #111/#3 ($71 -> Room $00F7) & Exit #71 camera invariants
     - 0 Bank $2B delta & 0 Bank $47 writes
     - 0 Sky seam errors across all 8 active internal Sky seams
     - Full 8-map cross-island walkability BFS from Soaring $8C (14,12) -> all 20 landmarks
     - Exact byte-for-byte compare-and-swap revert restoring original SHA-256
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))

import check_overworld_seams as cos  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import stage_sky_islands_overworld as ssio  # noqa: E402

SCRATCH_BASE_ROM = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-scratch/sky-swarm-20261122/base_rom.sfc"
)


def _find_rev5_base_rom() -> Path | None:
    for cand in (SCRATCH_BASE_ROM, ROOT / "Roms" / "oos168.sfc"):
        if cand.is_file():
            data = cand.read_bytes()
            if (
                len(data) >= 0x400000
                and data[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + 8] == lnl.MAGIC
                and struct.unpack_from("<H", data, lnl.DIRECTORY_PC + 8)[0] == 5
                and not any(data[0x238000:0x240000])
            ):
                return cand
    return None


class SkyIslandsAutotilerTests(unittest.TestCase):
    def test_refuses_live_and_shared_paths(self) -> None:
        bad_paths = [
            Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"),
            Path("/tmp/foo/Roms/oos168.sfc"),
            Path("/tmp/foo/DevBuilds/test.sfc"),
            Path("/Users/scawful/src/hobby/oracle-of-secrets/test.sfc"),
        ]
        for bp in bad_paths:
            with self.subTest(path=str(bp)):
                with self.assertRaises(SystemExit) as cm:
                    ssio._assert_safe_out_path(bp)
                self.assertEqual(cm.exception.code, 3)

    def test_autotile_stepped_plateau_grammar(self) -> None:
        pal = ssio.TilePalette()
        mask = [[False] * 32 for _ in range(32)]
        ssio._fill_rect(mask, 8, 8, 20, 18, True)
        ssio._fill_rect(mask, 5, 11, 23, 16, True)
        g = ssio.autotile_sky_plateau(32, 32, mask, pal)
        # Verify north lip & edge on top tier
        self.assertEqual(g[6][7], pal.lip_nw)
        self.assertEqual(g[6][14], pal.lip_n)
        self.assertEqual(g[6][21], pal.lip_ne)
        self.assertEqual(g[7][7], pal.top_nw)
        self.assertEqual(g[7][14], pal.top_n)
        self.assertEqual(g[7][21], pal.top_ne)
        # Verify south cliff & bottom skirt
        self.assertEqual(g[19][14], pal.south_s)
        self.assertIn(g[20][14], (pal.skirt_s_a, pal.skirt_s_b))
        # Verify interior grass
        self.assertEqual(g[13][14], pal.grass)

    def test_layout_plan_json_valid(self) -> None:
        plan = json.loads(ssio.PLAN_PATH.read_text(encoding="utf-8"))
        self.assertEqual(plan["schema"], "oos_sky_islands_layout_plan_v1")
        self.assertEqual(set(plan["maps"].keys()), {f"0x{m:02X}" for m in ssio.SKY_MAPS})
        self.assertEqual(plan["maps"]["0x84"]["area_size"], 2)
        self.assertEqual(plan["maps"]["0x85"]["parent"], "0x84")
        self.assertEqual(plan["maps"]["0x86"]["culture"], "loomi")
        self.assertEqual(plan["maps"]["0x85"]["culture"], "wind_tribe")
        self.assertEqual(plan["maps"]["0x84"]["oosg_profile"]["palette_set"], "0x0D")
        self.assertEqual(plan["maps"]["0x86"]["oosg_profile"]["palette_set"], "0x15")

    def test_palette_loads_cloud_cliffs_catalog_schema(self) -> None:
        mock_cat = {
            "tiles": [
                {"id": "0xC04", "name": "MC_CLF_IN_SE"},
                {"id": "0xC05", "name": "MC_CLF_IN_NE"},
                {"id": "0xC06", "name": "MC_CLF_CLD_SW"},
                {"id": "0xC6B", "name": "MC_CLF_CLD_SE"},
                {"id": "0xC6D", "name": "MC_CLF_CLD_S_A"},
                {"id": "0xC6E", "name": "MC_CLF_CLD_S_B"},
                {"id": "0xC9F", "name": "MC_CLD_BELLY_L"},
                {"id": "0xCA4", "name": "MC_CLD_BELLY_R"},
                {"id": "0xCAF", "name": "MC_CLD_BELLY_M_A"},
                {"id": "0xCB4", "name": "MC_CLD_BELLY_M_B"},
                {"id": "0xA7A", "name": "WT_PLAZA_PAVE"},
                {"id": "0x9DE", "name": "LOOMI_STEP_PATH"},
            ],
            "footprints": {
                "WT_TEMPLE_FACADE_8x5": {"tile16_ids": [["0x9E3"] * 8 for _ in range(5)]},
                "LOOMI_MUSH_AZURE_4x4": {"tile16_ids": [["0xCFD"] * 4 for _ in range(4)]},
                "SPIRE_GRAND_STAIRS_4x8": {"tile16_ids": [["0x8C7"] * 4 for _ in range(8)]},
                "AERANIMA_TOWER_12x18": {"tile16_ids": [["0x034"] * 12 for _ in range(18)]},
            },
            "map_bindings": {
                "0x87": {"palette_set": "0x19"},
            },
            "dual_state_87": {
                "beaten_aux1": "0x29",
                "beaten_aux2": "0x2A",
                "anim": "0x0A",
            },
        }
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "mock_catalog.json"
            p.write_text(json.dumps(mock_cat), encoding="utf-8")
            pal = ssio.TilePalette.from_cloud_cliffs_catalog(p)
        self.assertTrue(pal.kit_active)
        self.assertEqual(pal.grass_edge, pal.grass)  # avoids 0x8C0 char 0x16 pal 5 HI bleed
        self.assertEqual(pal.in_ne_edge, 0x8F4)
        self.assertEqual(pal.in_nw_edge, 0xC05)
        self.assertEqual(pal.in_se, 0xC04)
        self.assertEqual(pal.wt_plaza_pave, 0xA7A)
        self.assertIsNotNone(pal.wt_temple_8x5_stamp)
        self.assertIsNotNone(pal.loomi_cottage_azure_4x4)
        self.assertIsNotNone(pal.spire_stairs_4x8_stamp)
        self.assertIsNotNone(pal.aeranima_tower_12x18)
        self.assertEqual(pal.aeranima_pset_unbeaten, 0x19)
        self.assertEqual(pal.aeranima_beaten_aux1, 0x29)
        self.assertEqual(pal.aeranima_beaten_aux2, 0x2A)

    def test_clean_capcom_8c_and_aeranima_87_builders(self) -> None:
        pal = ssio.TilePalette(kit_active=True)
        g8c = ssio.build_clean_capcom_8c(pal)
        # Note Wind Crest at (14..15,10..11), walkable TERRACE_SNOW foot at (14,12), 3x3 warp at (13..15,18..20)
        self.assertEqual(g8c[11][14], ssio.CAPCOM_8C_CREST_2X2[1][0])
        self.assertEqual(g8c[12][14], ssio.CAPCOM_8C_SNOW)
        self.assertEqual(g8c[19][14], ssio.CAPCOM_8C_WARP_3X3[1][1])
        self.assertEqual(g8c[16][31], ssio.CAPCOM_8C_BRIDGE_H_TOP)
        self.assertEqual(g8c[17][31], ssio.CAPCOM_8C_BRIDGE_H_BOT)

        pal.aeranima_tower_12x18 = tuple(tuple(0x034 for _ in range(12)) for _ in range(18))
        g87 = ssio.build_aeranima_turtle_rock_87(pal)
        self.assertEqual(g87[0][10], 0x034)
        self.assertEqual(g87[18][15], pal.spire_pave)
        self.assertEqual(g87[20][3], 0x1C5)
        self.assertEqual(g87[20][28], 0x1D5)


class SkyIslandsStagingIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base_rom = _find_rev5_base_rom()

    def test_stage_verify_and_exact_revert(self) -> None:
        if self.base_rom is None:
            self.skipTest("No rev5 OOSOW192 base ROM available for integration test")

        orig_bytes = self.base_rom.read_bytes()
        orig_sha = hashlib.sha256(orig_bytes).hexdigest()
        orig_ctx = cos.OverworldContext(orig_bytes)

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            staged = tdp / "staged.sfc"
            receipt = tdp / "receipt.json"
            reverted = tdp / "reverted.sfc"

            # 1. Dry-run succeeds without writing output
            dry = ssio.stage_sky_islands(
                in_rom=self.base_rom, out_rom=staged, dry_run=True
            )
            self.assertFalse(staged.exists())
            self.assertGreater(dry["total_tile_changes"], 1000)

            # 2. Full apply
            res = ssio.stage_sky_islands(
                in_rom=self.base_rom,
                out_rom=staged,
                receipt_out=receipt,
                dry_run=False,
            )
            self.assertTrue(staged.is_file())
            self.assertTrue(receipt.is_file())
            staged_bytes = staged.read_bytes()

            # 3. Zero Bank $2B delta & zero Bank $47 bytes
            self.assertEqual(orig_bytes[0x158000:0x160000], staged_bytes[0x158000:0x160000])
            self.assertFalse(any(staged_bytes[0x238000:0x240000]))

            # 4. Locked boundaries & protected cells untouched
            post_ctx = cos.OverworldContext(staged_bytes)
            for m_id, x0, y0, x1, y1, reason in ssio.LOCKED_BOXES:
                bg = orig_ctx.screen_grid(m_id)
                ag = post_ctx.screen_grid(m_id)
                for y in range(y0, y1 + 1):
                    for x in range(x0, x1 + 1):
                        self.assertEqual(bg[y][x], ag[y][x], f"{reason} at ({x},{y})")

            # 5. Wide $84+$85 native & legacy table sync
            _, tables = ctp._native_table_addresses(staged_bytes)
            for m in (0x84, 0x85):
                self.assertEqual(staged_bytes[tables["parent"] + m], 0x84)
                self.assertEqual(staged_bytes[lnl.pc(0x288998) + m], 0x84)
                self.assertEqual(staged_bytes[tables["area_size"] + m], 2)
                self.assertEqual(staged_bytes[lnl.pc(0x02F88D) + m], 2)
            # $8C stays Small
            self.assertEqual(staged_bytes[tables["parent"] + 0x8C], 0x8C)
            self.assertEqual(staged_bytes[tables["area_size"] + 0x8C], 0)

            # 6. Ent #98 ($29) & Exit #66 preserved; Wind Tribe Ent #111/#3 ($71) & Exit #71 valid
            self.assertEqual(struct.unpack_from("<H", staged_bytes, 0x0DB96F + 98 * 2)[0], 0x0087)
            self.assertEqual(struct.unpack_from("<H", staged_bytes, 0x0DBA71 + 98 * 2)[0], 0x071E)
            self.assertEqual(staged_bytes[0x0DBB73 + 98], 0x29)
            self.assertEqual(struct.unpack_from("<H", staged_bytes, 0x015D8A + 66 * 2)[0], 0x0090)

            self.assertEqual(struct.unpack_from("<H", staged_bytes, 0x0DB96F + 111 * 2)[0], 0x0084)
            self.assertEqual(struct.unpack_from("<H", staged_bytes, 0x0DBA71 + 111 * 2)[0], 0x0564)
            self.assertEqual(staged_bytes[0x0DBB73 + 111], 0x71)
            self.assertEqual(struct.unpack_from("<H", staged_bytes, 0x015D8A + 71 * 2)[0], 0x00F7)
            sx = struct.unpack_from("<H", staged_bytes, 0x015FB3 + 71 * 2)[0]
            sy = struct.unpack_from("<H", staged_bytes, 0x015F15 + 71 * 2)[0]
            cx = struct.unpack_from("<H", staged_bytes, 0x01622B + 71 * 2)[0]
            cy = struct.unpack_from("<H", staged_bytes, 0x01618D + 71 * 2)[0]
            self.assertEqual(cx, sx + 0x7F)
            self.assertEqual(cy, sy + 0x6F)

            # 7. Full verification (z3ed validate + 0 seams + 8-map BFS walkability)
            ver = ssio.verify_staged_rom(self.base_rom, staged)
            self.assertEqual(ver["overworld_validate_rc"], 0)
            self.assertEqual(ver["tile16_pins_rc"], 0)
            self.assertEqual(ver["sky_seam_errors"], 0, ver["sky_seam_details"])
            self.assertEqual(ver["sky_cached_soaring_errors"], 0)
            self.assertTrue(ver["walkability"]["all_landmarks_reachable"])
            for m in ssio.SKY_MAPS:
                self.assertGreater(ver["walkability"]["per_map_reachable"][f"0x{m:02X}"], 50)

            # 8. Exact compare-and-swap revert restores baseline SHA-256
            rev = ssio.revert_with_receipt(staged, reverted, receipt)
            self.assertTrue(rev["matches_baseline"])
            self.assertEqual(rev["reverted_sha256"], orig_sha)
            self.assertEqual(reverted.read_bytes(), orig_bytes)


if __name__ == "__main__":
    unittest.main()
