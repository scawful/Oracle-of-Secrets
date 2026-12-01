#!/usr/bin/env python3
"""Unit tests for the Unified Sky Islands 3BPP Kit ($DF-$E2, $EA, $FD, $FE)."""

from __future__ import annotations

import hashlib
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))
import build_sky_cloud_cliffs_kit as kit  # noqa: E402
ART_DIR = ROOT / "Data" / "graphics" / "sky_overworld"
CATALOG_PATH = ART_DIR / "sky_cloud_cliffs_catalog.json"
BUILD_SCRIPT = ROOT / "Scripts" / "Generate" / "build_sky_cloud_cliffs_kit.py"
INSTALL_SCRIPT = ROOT / "Scripts" / "Generate" / "install_sky_cloud_cliffs_kit.py"
PINS_PATH = ROOT / "Data" / "tile16_pins.json"
SKY_TILE_TYPES_ASM = ROOT / "Overworld" / "sky_tile_types.asm"

SCRATCH_BASE_ROM = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-scratch/sky-swarm-20261122/base_rom.sfc"
)


def parse_sheet_txt(path: Path) -> list[list[str]]:
    """Parse canonical 128x32 3BPP sheet .txt into 64 8x8 tiles (row-major 16x4)."""
    rows = [
        line.strip()
        for line in path.read_text().splitlines()
        if line.strip() and not line.strip().startswith(("#", ";"))
    ]
    if len(rows) != 32 or any(len(r) != 128 for r in rows):
        raise ValueError(f"{path.name}: expected 32x128 sheet text, got {len(rows)} rows")
    tiles: list[list[str]] = []
    for ty in range(4):
        for tx in range(16):
            tiles.append([rows[ty * 8 + y][tx * 8 : tx * 8 + 8] for y in range(8)])
    return tiles


def parse_sky_tile_types_table(asm_path: Path, label: str) -> list[int]:
    """Parse 512-byte tile type table from Overworld/sky_tile_types.asm."""
    lines = asm_path.read_text().splitlines()
    in_table = False
    out: list[int] = []
    for line in lines:
        stripped = line.split(";")[0].strip()
        if stripped.startswith(f"{label}:"):
            in_table = True
            continue
        if in_table:
            if stripped.endswith(":") and not stripped.startswith("db"):
                break
            if stripped.lower().startswith("db "):
                for tok in stripped[3:].split(","):
                    t = tok.strip()
                    if t.startswith("$"):
                        out.append(int(t[1:], 16))
                    elif t:
                        out.append(int(t, 0))
    return out


class SkyCloudCliffsKitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = json.loads(CATALOG_PATH.read_text())

    def test_generator_check_parity(self) -> None:
        """build_sky_cloud_cliffs_kit.py --check verifies bit-exact PNG/.txt/.pal/JSON parity across all 7 sheets."""
        res = subprocess.run(
            [sys.executable, str(BUILD_SCRIPT), "--check"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, f"--check failed:\n{res.stdout}\n{res.stderr}")

    def test_editable_assets_exist_and_dimensions(self) -> None:
        """All 7 OOSG World-2 sheets ($DF-$E2, $EA, $FD, $FE) have .txt, 128x40 indexed PNG, and .pal."""
        from PIL import Image

        for sh in ("gDF", "gE0", "gE1", "gE2", "gEA", "gFD", "gFE"):
            self.assertTrue((ART_DIR / f"{sh}.txt").is_file(), f"Missing {sh}.txt")
            self.assertTrue((ART_DIR / f"{sh}.pal").is_file(), f"Missing {sh}.pal")
            png_path = ART_DIR / f"{sh}_editable.png"
            self.assertTrue(png_path.is_file(), f"Missing {sh}_editable.png")
            with Image.open(png_path) as im:
                self.assertEqual(
                    im.size,
                    (128, 40),
                    f"{sh}_editable.png must be 128x40 (with 8px swatch strip)",
                )
                self.assertEqual(im.mode, "P", f"{sh}_editable.png must be indexed mode P")

    def test_e2_preserves_gf1_anim59_guard_and_pit_snow(self) -> None:
        """Sheet $E2 must copy gF1.txt $00..$1F verbatim (anim=$59 guard) and keep $23/$27/$2B."""
        gf1 = parse_sheet_txt(ART_DIR / "gF1.txt")
        ge2 = parse_sheet_txt(ART_DIR / "gE2.txt")
        self.assertEqual(len(gf1), 64)
        self.assertEqual(len(ge2), 64)
        for idx in range(0x20):
            self.assertEqual(
                ge2[idx],
                gf1[idx],
                f"$E2 local 0x{idx:02X} diverged from gF1.txt (breaks anim=$59 guard!)",
            )
        for keep in (0x23, 0x27, 0x2B):
            self.assertEqual(
                ge2[keep],
                gf1[keep],
                f"$E2 local 0x{keep:02X} must preserve gF1.txt void/snow/cloud-shadow tile",
            )

    def test_df_ea_fe_preserve_retained_live_locals(self) -> None:
        """$DF keeps 9 gED WT Ramp B locals; $EA keeps 10 gED $87 locals; $FE keeps 7 gEF $87 locals."""
        ged = parse_sheet_txt(ART_DIR / "gED.txt")
        gef = parse_sheet_txt(ART_DIR / "gEF.txt")
        gdf = parse_sheet_txt(ART_DIR / "gDF.txt")
        gea = parse_sheet_txt(ART_DIR / "gEA.txt")
        gfe = parse_sheet_txt(ART_DIR / "gFE.txt")
        for keep in (0x08, 0x0D, 0x1A, 0x22, 0x25, 0x27, 0x29, 0x30, 0x3C):
            self.assertEqual(gdf[keep], ged[keep], f"$DF local 0x{keep:02X} diverged from gED.txt")
        for keep in (12, 29, 31, 36, 42, 44, 47, 50, 51, 61):
            self.assertEqual(gea[keep], ged[keep], f"$EA local 0x{keep:02X} diverged from gED.txt")
        for keep in (18, 20, 23, 24, 25, 26, 62):
            self.assertEqual(gfe[keep], gef[keep], f"$FE local 0x{keep:02X} diverged from gEF.txt")

    def test_aeranima_bit_exact_stats_and_dual_state_palettes(self) -> None:
        """Verify Aeranima Tower bit-exact stats, pset $19 (0/192), and Bank $45 $27-$2A slots."""
        st = self.catalog["aeranima_stats"]
        self.assertEqual(st["verified_fg_pixels"], 36388)
        self.assertEqual(st["unique_tower_tile16s"], 151)
        self.assertGreaterEqual(st["free_hi_headroom"], 7)

        # Verify $87 binds pset $19 and $EA/$FD/$FE/$E2; $0F stays untouched for $94
        self.assertEqual(self.catalog["map_bindings"]["0x87"]["palette_set"], "0x19")
        self.assertEqual(
            self.catalog["map_bindings"]["0x87"]["gfx_slots"],
            {"3": "0xEA", "4": "0xFD", "5": "0xFE", "7": "0xE2"},
        )
        self.assertEqual(self.catalog["palette_sets"]["0x0F"]["maps"], ["0x94"])
        self.assertEqual(self.catalog["palette_sets"]["0x19"]["aux1"], "0x27")
        self.assertEqual(self.catalog["palette_sets"]["0x19"]["aux2"], "0x28")
        # Verify Main $07 Row 4 LO idx 7 exact PC (0x22F46E, word 20)
        self.assertEqual(self.catalog["palettes"]["main_07_r4lo_idx7_fix"]["pc"], "0x22F46E")

    def test_tile16_safety_no_pins_no_hud_palettes(self) -> None:
        """All 300 Tile16s (144 global/synth + 156 $87-reclaimed) avoid pins, $94 0x95 slots, $D28-$D36, $EB1-$ED7, and HUD Rows 0/1."""
        pins_doc = json.loads(PINS_PATH.read_text())
        pinned = {int(k, 16) for k in pins_doc.get("tile16", {}).keys()}
        forbidden = (
            pinned
            | set(range(0xD28, 0xD37))
            | set(range(0xEB1, 0xED8))
            | kit.CLOUD95_RESERVED_TILE16_IDS
            | kit.PROTECTED_C3A3DE2F_TILE16_IDS
        )

        fixes = self.catalog["in_place_corner_fixes"]
        self.assertEqual(set(fixes.keys()), {"0x16E", "0x7FF", "0x8CE", "0x8D8", "0x8DC", "0x8F4"})

        tiles = self.catalog["tiles"]
        self.assertEqual(len(tiles), 300)
        global_count = sum(1 for t in tiles if "reclaimed_from_map" not in t)
        reclaimed_count = sum(1 for t in tiles if t.get("reclaimed_from_map") == "0x87")
        self.assertEqual(global_count, 144)
        self.assertEqual(reclaimed_count, 156)

        seen_ids: set[int] = set()
        for entry in tiles:
            tid = int(entry["id"], 0)
            self.assertNotIn(tid, seen_ids, f"Duplicate Tile16 ID 0x{tid:03X}")
            seen_ids.add(tid)
            self.assertNotIn(tid, forbidden, f"Tile16 0x{tid:03X} ({entry['name']}) hits forbidden/pinned slot")
            words = [int(w, 0) for w in entry["global_words"]]
            self.assertEqual(len(words), 4)
            for w in words:
                pal = (w >> 10) & 0x7
                self.assertGreaterEqual(pal, 2, f"Tile16 0x{tid:03X} ({entry['name']}) uses HUD pal {pal}!")

        for k, entry in fixes.items():
            words = [int(w, 0) for w in entry["global_words"]]
            for w in words:
                pal = (w >> 10) & 0x7
                self.assertGreaterEqual(pal, 2, f"In-place fix {k} uses HUD pal {pal}!")

        by_name = {t["name"]: int(t["id"], 0) for t in tiles}
        for req in ("TR87_BLUE_STAIR_L", "TR87_NE_STEP_OUT", "TR87_SW_STEP_IN", "TR87_SE_STEP_IN", "SKY8C_SLIM_BOLLARD"):
            self.assertIn(req, by_name, f"Missing required unification tile {req}")

        self.assertEqual(len(self.catalog["footprints"]), 13)
        self.assertIn("AERANIMA_TOWER_12x18", self.catalog["footprints"])
        self.assertIn("C1_CLOUD_PLATFORM_5x4", self.catalog["footprints"])
        self.assertIn("SKY8C_WARP_HOLE_3x3", self.catalog["footprints"])
        for fp_name, fp in self.catalog["footprints"].items():
            self.assertEqual(len(fp["names"]), fp["height"], f"{fp_name} height mismatch")
            for row_n, row_id in zip(fp["names"], fp["tile16_ids"]):
                self.assertEqual(len(row_n), fp["width"], f"{fp_name} width mismatch")
                for nm, tid_s in zip(row_n, row_id):
                    if nm.startswith("NATIVE_0x"):
                        self.assertEqual(int(nm[len("NATIVE_"):], 0), int(tid_s, 0))
                    else:
                        self.assertIn(nm, by_name, f"Footprint {fp_name} references unknown tile {nm}")
                        self.assertEqual(by_name[nm], int(tid_s, 0))

    def test_sky_tile_types_collision_alignment(self) -> None:
        """Verify key kit tiles resolve to exact native SkyTileTypes collision classes (0 ASM edits)."""
        sky_tbl = parse_sky_tile_types_table(SKY_TILE_TYPES_ASM, "SkyTileTypes")
        self.assertEqual(len(sky_tbl), 512)
        by_name = {t["name"]: [int(w, 0) for w in t["global_words"]] for t in self.catalog["tiles"]}

        def quad_types(name: str) -> list[int]:
            return [sky_tbl[w & 0x3FF] for w in by_name[name]]

        for nm in ("LOOMI_STEP_PATH", "WT_PLAZA_PAVE", "MC_BRIDGE_V_M", "C1_CLOUD_DECK_FLOOR", "MC_SKY_SPROUT", "MC_MEADOW_DAISY"):
            self.assertEqual(quad_types(nm), [0x00, 0x00, 0x00, 0x00], f"{nm} must be 100% walkable $00")

        for nm in ("LOOMI_CLOVER_TL", "LOOMI_FENCE_H", "LOOMI_SIGNPOST", "WT_BASIN_N", "SKY8C_SLIM_BOLLARD"):
            qts = quad_types(nm)
            self.assertTrue(all(t in (0x01, 0x02) for t in qts), f"{nm} must be solid, got {qts}")

        for purged in ("MC_CLF_CLD_S_A", "MC_CLF_CLD_SW", "MC_CLD_BELLY_M_A", "MC_CLD_FILL", "SPIRE_CLF_CLD_S_A", "SPIRE_CLD_BELLY_M"):
            self.assertNotIn(purged, by_name, f"Purged procedural cloud tile {purged} must not be in catalog")

        self.assertTrue(
            all(t == 0x22 for t in quad_types("WT_BASIN_STEP_M")),
            f"WT_BASIN_STEP_M must use $22 stairs, got {quad_types('WT_BASIN_STEP_M')}",
        )

        for tbl_name in ("SkyTileTypes", "SkyTileTypes_WestLanding"):
            tbl = parse_sky_tile_types_table(SKY_TILE_TYPES_ASM, tbl_name)
            self.assertEqual(tbl[0x0B6], 0x20, f"{tbl_name} void char $0B6 must remain pit $20")
            self.assertEqual(tbl[0x1E3], 0x20, f"{tbl_name} void char $1E3 must remain pit $20")
            self.assertEqual(
                [tbl[w & 0x3FF] for w in by_name["C1_CLOUD_DECK_FLOOR"]],
                [0x00, 0x00, 0x00, 0x00],
                f"{tbl_name}: C1_CLOUD_DECK_FLOOR must be 100% walkable $00",
            )
            for name, words in by_name.items():
                if name.startswith("C1_PLAT_"):
                    qts = [tbl[w & 0x3FF] for w in words]
                    self.assertTrue(
                        all(t in (0x01, 0x02) for t in qts),
                        f"{tbl_name}: {name} must be 100% solid cliff/wall, got {qts}",
                    )

        # Verify Aeranima Grand Stairs center column (Tx=5..6, Ty=10..17 -> inner x8=11..12) is 100% walkable $00!
        aera_fp = self.catalog["footprints"]["AERANIMA_TOWER_12x18"]["names"]
        for ty16 in range(10, 18):
            # Tx=5 right half (TR=1, BR=3) and Tx=6 left half (TL=0, BL=2) are the walkable grand stair center!
            left_t = by_name[aera_fp[ty16][5]]
            right_t = by_name[aera_fp[ty16][6]]
            self.assertEqual(sky_tbl[left_t[1] & 0x3FF], 0x00, f"Aeranima stair row {ty16} left TR must be walkable")
            self.assertEqual(sky_tbl[left_t[3] & 0x3FF], 0x00, f"Aeranima stair row {ty16} left BR must be walkable")
            self.assertEqual(sky_tbl[right_t[0] & 0x3FF], 0x00, f"Aeranima stair row {ty16} right TL must be walkable")
            self.assertEqual(sky_tbl[right_t[2] & 0x3FF], 0x00, f"Aeranima stair row {ty16} right BL must be walkable")

    def test_installer_refuses_protected_targets(self) -> None:
        """install_sky_cloud_cliffs_kit.py must refuse Roms/, .yazeproj/, DevBuilds/, and base_rom.sfc with rc=3."""
        for bad in (
            ROOT / "Roms" / "oos168.sfc",
            ROOT / "Roms" / "oos168.yazeproj" / "rom",
            ROOT / "DevBuilds" / "dummy.sfc",
            SCRATCH_BASE_ROM,
        ):
            res = subprocess.run(
                [sys.executable, str(INSTALL_SCRIPT), "--rom", str(bad)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 3, f"Expected rc=3 refusal for {bad}, got {res.returncode}")

    def test_installer_apply_check_unbeaten_and_beaten_idempotency(self) -> None:
        """When scratch base_rom.sfc exists, verify Unbeaten & --beaten-87 apply, --check, idempotency, and Bank $47=0."""
        if not SCRATCH_BASE_ROM.is_file():
            self.skipTest("Scratch base_rom.sfc not present in this environment")
        base_sha_before = hashlib.sha256(SCRATCH_BASE_ROM.read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory() as td:
            for extra_args in ([], ["--beaten-87"]):
                tmp_rom = Path(td) / f"test_sky_kit_{'beaten' if extra_args else 'unbeaten'}.sfc"
                shutil.copy2(SCRATCH_BASE_ROM, tmp_rom)
                r1 = subprocess.run(
                    [sys.executable, str(INSTALL_SCRIPT), "--rom", str(tmp_rom), *extra_args],
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(r1.returncode, 0, f"Install failed:\n{r1.stdout}\n{r1.stderr}")
                sha1 = hashlib.sha256(tmp_rom.read_bytes()).hexdigest()

                rc = subprocess.run(
                    [sys.executable, str(INSTALL_SCRIPT), "--rom", str(tmp_rom), "--check", *extra_args],
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(rc.returncode, 0, f"--check failed:\n{rc.stdout}\n{rc.stderr}")

                r2 = subprocess.run(
                    [sys.executable, str(INSTALL_SCRIPT), "--rom", str(tmp_rom), *extra_args],
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(r2.returncode, 0, f"Second apply failed:\n{r2.stdout}\n{r2.stderr}")
                self.assertEqual(sha1, hashlib.sha256(tmp_rom.read_bytes()).hexdigest(), "Installer must be idempotent")

                rom_bytes = tmp_rom.read_bytes()
                self.assertEqual(
                    rom_bytes[0x238000:0x240000],
                    b"\x00" * 0x8000,
                    "Bank $47 must remain strictly 0 B written!",
                )
        self.assertEqual(
            hashlib.sha256(SCRATCH_BASE_ROM.read_bytes()).hexdigest(),
            base_sha_before,
            "Read-only base_rom.sfc must never be modified!",
        )

    def test_cloud95_blockset_grid_and_tile8_seams(self) -> None:
        """Verify 23 vanilla 0x95 Map $94 clouds, sweeping32/vanilla95 grids, and 16384/16384 Tile8 seams."""
        sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))
        import stage_sky_cloud_purge as scp  # noqa: E402

        self.assertEqual(len(scp.VANILLA95_TO_TARGET_TILE16), 23)
        self.assertEqual(len(scp.CLOUD95_TILE16_DEFS), 23)
        self.assertNotIn(0x018, scp.CLOUD95_TILE16_DEFS)
        self.assertTrue(all(tid < 0xC00 for tid in scp.CLOUD95_TILE16_DEFS))
        self.assertEqual(scp.CLOUD95_TILE16_DEFS[0x0F8], (0x1DE7, 0x1DE7, 0x1DE7, 0x1DE7))
        self.assertEqual(scp.CLOUD95_TILE16_DEFS[0x10D], (0x1DEB, 0x1DEB, 0x1DEB, 0x1DEB))
        self.assertEqual(scp.CLOUD95_TILE16_DEFS[0x0FD], (0x1DEB, 0x1DD7, 0x1DD7, 0x1DE3))

        if scp.DEFAULT_VANILLA_ROM.is_file():
            extracted_defs, van_grid = scp.extract_vanilla95_cloud_blockset(scp.DEFAULT_VANILLA_ROM)
            self.assertEqual(extracted_defs, scp.CLOUD95_TILE16_DEFS)
            self.assertEqual(scp.build_cloud_94_grid("vanilla95", vanilla_rom=scp.DEFAULT_VANILLA_ROM), van_grid)

        rom = bytearray(scp.TILE16_PC + 0x1000 * 8)
        struct.pack_into("<4H", rom, scp.TILE16_PC + 0x018 * 8, 0x1DC2, 0x1DC2, 0x1DC2, 0x1DC2)
        for tid, ws in scp.CLOUD95_TILE16_DEFS.items():
            struct.pack_into("<4H", rom, scp.TILE16_PC + tid * 8, *ws)

        for mode, sky_lo, sky_hi in (("sweeping32", 45.0, 55.0), ("vanilla95", 45.0, 60.0)):
            grid = scp.build_cloud_94_grid(mode, vanilla_rom=None)
            self.assertEqual(len(grid), 32)
            self.assertTrue(all(len(row) == 32 for row in grid))
            report = scp.verify_94_tile8_seams(bytes(rom), grid)
            self.assertEqual(report["seam_errors"], 0)
            self.assertEqual(report["seams_checked"], 16384)
            self.assertGreaterEqual(report["sky_tile_pct"], sky_lo)
            self.assertLessEqual(report["sky_tile_pct"], sky_hi)

        broken_grid = scp.build_cloud_94_grid("sweeping32", vanilla_rom=None)
        broken_grid[0][0] = 0x0F8
        broken_grid[0][1] = 0x018
        with self.assertRaises(AssertionError):
            scp.verify_94_tile8_seams(bytes(rom), broken_grid)


if __name__ == "__main__":
    unittest.main()
