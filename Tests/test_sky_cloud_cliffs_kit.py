#!/usr/bin/env python3
"""Unit tests for the Sky Cloud Cliffs, Wind Tribe Temple & Loomi Village 3BPP kit."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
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
        """build_sky_cloud_cliffs_kit.py --check verifies bit-exact PNG/.txt/.pal/JSON parity."""
        res = subprocess.run(
            [sys.executable, str(BUILD_SCRIPT), "--check"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, f"--check failed:\n{res.stdout}\n{res.stderr}")

    def test_editable_assets_exist_and_dimensions(self) -> None:
        """All 4 OOSG World-2 sheets ($DF-$E2) have .txt, 128x40 indexed PNG, and .pal."""
        from PIL import Image

        for sh in ("gDF", "gE0", "gE1", "gE2"):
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
        """Sheet $E2 must copy gF1.txt $00..$1F verbatim (anim=$59 guard) and keep $23/$27."""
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
        for keep in (0x23, 0x27):
            self.assertEqual(
                ge2[keep],
                gf1[keep],
                f"$E2 local 0x{keep:02X} must preserve gF1.txt void/snow tile",
            )

    def test_df_preserves_ged_wind_tribe_ramp_b_locals(self) -> None:
        """Sheet $DF must preserve all 9 live gED.txt Wind Tribe Ramp B locals."""
        ged = parse_sheet_txt(ART_DIR / "gED.txt")
        gdf = parse_sheet_txt(ART_DIR / "gDF.txt")
        self.assertEqual(len(ged), 64)
        self.assertEqual(len(gdf), 64)
        for keep in (0x08, 0x0D, 0x1A, 0x22, 0x25, 0x27, 0x29, 0x30, 0x3C):
            self.assertEqual(
                gdf[keep],
                ged[keep],
                f"$DF local 0x{keep:02X} diverged from preserved gED.txt Ramp B tile",
            )

    def test_tile16_safety_no_pins_no_hud_palettes(self) -> None:
        """All 149 new Tile16s avoid tile16_pins, $D28-$D36, $EB1-$EBC, and HUD Rows 0/1."""
        pins_doc = json.loads(PINS_PATH.read_text())
        pinned = {int(k, 16) for k in pins_doc.get("tile16", {}).keys()}
        forbidden = pinned | set(range(0xD28, 0xD37)) | set(range(0xEB1, 0xEBD))

        fixes = self.catalog["in_place_corner_fixes"]
        self.assertEqual(set(fixes.keys()), {"0x16E", "0x7FF", "0x8CE", "0x8DC", "0x8F4"})

        tiles = self.catalog["tiles"]
        self.assertEqual(len(tiles), 149)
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
        self.assertEqual(len(self.catalog["footprints"]), 10)
        for fp_name, fp in self.catalog["footprints"].items():
            self.assertEqual(len(fp["names"]), fp["height"], f"{fp_name} height mismatch")
            for row_n, row_id in zip(fp["names"], fp["tile16_ids"]):
                self.assertEqual(len(row_n), fp["width"], f"{fp_name} width mismatch")
                for nm, tid_s in zip(row_n, row_id):
                    self.assertIn(nm, by_name, f"Footprint {fp_name} references unknown tile {nm}")
                    self.assertEqual(by_name[nm], int(tid_s, 0))

    def test_sky_tile_types_collision_alignment(self) -> None:
        """Verify key kit tiles resolve to exact native SkyTileTypes collision classes (0 ASM edits)."""
        sky_tbl = parse_sky_tile_types_table(SKY_TILE_TYPES_ASM, "SkyTileTypes")
        self.assertEqual(len(sky_tbl), 512)
        by_name = {t["name"]: [int(w, 0) for w in t["global_words"]] for t in self.catalog["tiles"]}

        def quad_types(name: str) -> list[int]:
            return [sky_tbl[w & 0x3FF] for w in by_name[name]]

        for nm in ("LOOMI_STEP_PATH", "WT_PLAZA_PAVE", "MC_BRIDGE_V_M", "MC_CLD_BELLY_M_A"):
            self.assertEqual(quad_types(nm), [0x00, 0x00, 0x00, 0x00], f"{nm} must be 100% walkable $00")

        for nm in ("MC_CLF_CLD_S_A", "MC_CLF_CLD_SW", "SPIRE_CLF_CLD_S_A", "LOOMI_CLOVER_TL", "LOOMI_FENCE_H", "LOOMI_SIGNPOST", "WT_BASIN_N"):
            qts = quad_types(nm)
            self.assertTrue(all(t in (0x01, 0x02) for t in qts), f"{nm} must be solid, got {qts}")

        self.assertTrue(
            all(t == 0x22 for t in quad_types("WT_BASIN_STEP_M")),
            f"WT_BASIN_STEP_M must use $22 stairs, got {quad_types('WT_BASIN_STEP_M')}",
        )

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

    def test_installer_apply_check_and_idempotency_on_temp_rom(self) -> None:
        """When scratch base_rom.sfc exists, verify clean install, --check, Bank $47=0, and idempotency."""
        if not SCRATCH_BASE_ROM.is_file():
            self.skipTest("Scratch base_rom.sfc not present in this environment")
        base_sha_before = hashlib.sha256(SCRATCH_BASE_ROM.read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory() as td:
            tmp_rom = Path(td) / "test_sky_kit.sfc"
            shutil.copy2(SCRATCH_BASE_ROM, tmp_rom)
            r1 = subprocess.run(
                [sys.executable, str(INSTALL_SCRIPT), "--rom", str(tmp_rom)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(r1.returncode, 0, f"Install failed:\n{r1.stdout}\n{r1.stderr}")
            sha1 = hashlib.sha256(tmp_rom.read_bytes()).hexdigest()

            rc = subprocess.run(
                [sys.executable, str(INSTALL_SCRIPT), "--rom", str(tmp_rom), "--check"],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(rc.returncode, 0, f"--check failed:\n{rc.stdout}\n{rc.stderr}")

            r2 = subprocess.run(
                [sys.executable, str(INSTALL_SCRIPT), "--rom", str(tmp_rom)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(r2.returncode, 0, f"Second apply failed:\n{r2.stdout}\n{r2.stderr}")
            sha2 = hashlib.sha256(tmp_rom.read_bytes()).hexdigest()
            self.assertEqual(sha1, sha2, "Installer must be strictly idempotent")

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


if __name__ == "__main__":
    unittest.main()
