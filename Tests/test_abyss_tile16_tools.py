#!/usr/bin/env python3
"""Unit & integration tests for abyss_tile16_manager.py & check_abyss_tile16_catalog.py.

Read-only on live ROMs; every write test operates exclusively inside TemporaryDirectory.
"""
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
MANAGER = ROOT / "Scripts" / "Overworld" / "abyss_tile16_manager.py"
VALIDATOR = ROOT / "Scripts" / "Build" / "check_abyss_tile16_catalog.py"
CATALOG = ROOT / "Data" / "overworld" / "abyss_tile16_catalog.json"
LIVE_ROM = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")
Z3ED = shutil.which("z3ed")

sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
import check_abyss_tile16_catalog as cat_check  # noqa: E402
import check_tile16_pins as pins  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402


def run_py(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class TestAbyssTile16CatalogValidator(unittest.TestCase):
    def test_01_live_catalog_passes_current_mode(self) -> None:
        self.assertTrue(CATALOG.exists(), f"Missing {CATALOG}")
        snapshot = json.loads(CATALOG.read_bytes())
        with tempfile.TemporaryDirectory() as td:
            args = ["--catalog", str(CATALOG), "--mode", "current", "--json"]
            result = run_py(VALIDATOR, *args)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            if LIVE_ROM.exists():
                # The committed catalog names its source SHA. Keep checking it
                # against that ROM whenever available. For a newer live project,
                # exercise export and validation on the same saved bytes.
                if hashlib.sha256(LIVE_ROM.read_bytes()).hexdigest() != snapshot["source_rom_sha256"]:
                    catalog = Path(td) / "live-catalog.json"
                    exported = run_py(MANAGER, "export-catalog", "--rom", str(LIVE_ROM),
                                      "--out", str(catalog))
                    self.assertEqual(exported.returncode, 0, exported.stderr)
                    args[1] = str(catalog)
                result = run_py(VALIDATOR, *args, "--rom", str(LIVE_ROM))
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            data = json.loads(result.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["error_count"], 0)
        self.assertGreaterEqual(data["catalog_tiles"], 600)

    def test_02_strict_hazards_catches_live_65_and_64_hazards(self) -> None:
        r = run_py(VALIDATOR, "--catalog", str(CATALOG), "--strict-hazards", "--json")
        self.assertNotEqual(r.returncode, 0, "Expected strict-hazards to fail on live 0x695/0x697/0x142 baseline")
        data = json.loads(r.stdout)
        codes = {e["rule"] for e in data["errors"]}
        self.assertIn("ABYSS-T16-03", codes)
        self.assertIn("ABYSS-T16-04", codes)

    def test_03_forbidden_gba_donor_and_slot6_clobber_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bad = json.loads(CATALOG.read_text(encoding="utf-8"))
            # Inject forbidden GBA/MC donor provenance
            bad["tiles"][0]["donor_provenance"] = "gba_minish_cap_forest"
            # Inject forbidden Slot-6 non-$3F sheet on a prop tile
            bad["tiles"][1]["required_gfx_slots"]["6"] = ["0xF8"]
            p = Path(td) / "bad_catalog.json"
            p.write_text(json.dumps(bad), encoding="utf-8")
            r = run_py(VALIDATOR, "--catalog", str(p), "--json")
            self.assertNotEqual(r.returncode, 0)
            data = json.loads(r.stdout)
            codes = {e["rule"] for e in data["errors"]}
            self.assertIn("ABYSS-T16-06", codes)

    def test_04_clean_sheet_mode_blocks_out_of_band_65_and_64(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sample = json.loads(CATALOG.read_text(encoding="utf-8"))
            base = dict(sample["tiles"][0])
            t65 = dict(base)
            t65.update({
                "tile16_id": "0x010",
                "category": "ground_paths",
                "name": "bad_65_in_ground",
                "tile8_quads": [{"chr": "0x087", "pal": 5, "prio": 0, "hflip": False, "vflip": False}] * 4,
                "tile_types_4quads": ["0x65", "0x65", "0x65", "0x65"],
                "walkable_gbc_link": False,
                "walkable_minish_only": True,
                "mixed_65_hazard": False,
                "portal_flag": False,
            })
            t64 = dict(base)
            t64.update({
                "tile16_id": "0x011",
                "category": "ground_paths",
                "name": "bad_64_in_ground",
                "tile8_quads": [{"chr": "0x01D", "pal": 2, "prio": 0, "hflip": False, "vflip": False}] * 4,
                "tile_types_4quads": ["0x64", "0x00", "0x00", "0x00"],
                "walkable_gbc_link": True,
                "walkable_minish_only": False,
                "mixed_65_hazard": False,
                "portal_flag": True,
            })
            sample["tiles"] = [t65, t64]
            p = Path(td) / "clean_bad.json"
            p.write_text(json.dumps(sample), encoding="utf-8")
            r = run_py(VALIDATOR, "--catalog", str(p), "--mode", "clean-sheet", "--json")
            self.assertNotEqual(r.returncode, 0)
            codes = {e["rule"] for e in json.loads(r.stdout)["errors"]}
            self.assertIn("ABYSS-T16-03", codes)
            self.assertIn("ABYSS-T16-04", codes)


@unittest.skipUnless(LIVE_ROM.exists(), "Live .yazeproj/rom unavailable")
class TestAbyssTile16Manager(unittest.TestCase):
    def test_01_stats_and_unused_readonly(self) -> None:
        r1 = run_py(MANAGER, "stats", "--rom", str(LIVE_ROM), "--world", "dw", "--hazards-only", "--json")
        self.assertEqual(r1.returncode, 0, r1.stderr)
        d1 = json.loads(r1.stdout)
        ids = {row["tile16_id"] for row in d1["rows"]}
        self.assertTrue({"0x695", "0x697", "0x142"}.issubset(ids))

        r2 = run_py(MANAGER, "unused", "--rom", str(LIVE_ROM), "--world", "all", "--min-run", "4", "--json")
        self.assertEqual(r2.returncode, 0, r2.stderr)
        d2 = json.loads(r2.stdout)
        free = {int(tid, 16) for tid in d2["free_ids"]}
        self.assertEqual(d2["total_free"], len(free))
        presets = json.loads((ROOT / "Overworld/shape_presets.json").read_text())
        used = {tile for preset in presets["presets"] for row in preset["tiles"]
                for tile in row if tile >= 0}
        self.assertTrue(free.isdisjoint(used))
        self.assertNotIn(0x10D, free)

    def test_02_refuses_protected_output_pinned_swap_and_hazard_replace(self) -> None:
        # 1. Protected live path refusal
        r_prot = run_py(
            MANAGER, "migrate-world1", "--rom", str(LIVE_ROM),
            "--layout", "copy", "--out", str(LIVE_ROM), "--write",
        )
        self.assertNotEqual(r_prot.returncode, 0)
        self.assertIn("REFUSED", r_prot.stderr)

        # 2. ASM-pinned swap refusal (0x036 bush is ASM-pinned)
        r_pin = run_py(
            MANAGER, "swap", "--rom", str(LIVE_ROM),
            "--a", "0x036", "--b", "0xEA8", "--scope", "dw", "--json",
        )
        self.assertEqual(r_pin.returncode, 2)
        self.assertIn("BLOCKED", r_pin.stdout)

        # 3. Replacing into a $65 hazard target is blocked by default
        r_haz = run_py(
            MANAGER, "replace", "--rom", str(LIVE_ROM),
            "--from", "0x307", "--to", "0x695", "--scope", "0x58", "--json",
        )
        self.assertEqual(r_haz.returncode, 2)
        self.assertIn("BLOCKED", r_haz.stdout)

    def test_03_swap_replace_and_migrate_world1_pass_native_and_z3ed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            out_swap = tdp / "swapped.sfc"
            out_rep = tdp / "replaced.sfc"
            out_copy = tdp / "mig_copy.sfc"
            out_clean = tdp / "mig_clean.sfc"

            # swap 0x695 <-> 0xEA8 on DW
            rs = run_py(
                MANAGER, "swap", "--rom", str(LIVE_ROM),
                "--a", "0x695", "--b", "0xEA8", "--scope", "dw", "--mode", "both",
                "--out", str(out_swap), "--write", "--json",
            )
            self.assertEqual(rs.returncode, 0, rs.stderr)
            ds = json.loads(rs.stdout)
            self.assertEqual(ds["cells_changed"], 51)
            lnl.read_native_directory(out_swap.read_bytes(), experimental_page_tile16=True)

            # replace 0x695 -> 0x307 on Forest/Windmill
            rr = run_py(
                MANAGER, "replace", "--rom", str(LIVE_ROM),
                "--from", "0x695", "--to", "0x307", "--scope", "0x60,0x61,0x63,0x64,0x6B",
                "--out", str(out_rep), "--write", "--json",
            )
            self.assertEqual(rr.returncode, 0, rr.stderr)
            dr = json.loads(rr.stdout)
            self.assertEqual(dr["cells_changed"], 35)
            lnl.read_native_directory(out_rep.read_bytes(), experimental_page_tile16=True)

            # migrate-world1 copy
            rc = run_py(
                MANAGER, "migrate-world1", "--rom", str(LIVE_ROM),
                "--layout", "copy", "--out", str(out_copy), "--write", "--json",
            )
            self.assertEqual(rc.returncode, 0, rc.stderr)
            dc = json.loads(rc.stdout)
            self.assertEqual(dc["tile8_equivalence_mismatches"], 0)
            self.assertEqual(dc["oost"]["flags"], 0x0005)
            _, usage = pins.decode_all_maps_usage(LIVE_ROM.read_bytes())
            shared = {tid for tid, row in usage.items()
                      if row["lw"] or row["sw_base"] or row["sw_tail"]}
            occupied = shared | set(pins.collect_all_pins(LIVE_ROM.read_bytes(), ROOT))
            self.assertEqual(dc["shared_3d8000_free_after_reclaim"], 4096 - len(occupied))

            # migrate-world1 clean-sheet
            rn = run_py(
                MANAGER, "migrate-world1", "--rom", str(LIVE_ROM),
                "--layout", "clean-sheet", "--out", str(out_clean), "--write", "--json",
            )
            self.assertEqual(rn.returncode, 0, rn.stderr)
            dn = json.loads(rn.stdout)
            self.assertEqual(dn["tile8_equivalence_mismatches"], 0)
            self.assertEqual(dn["world1_populated_entries"], sum(bool(row["dw"]) for row in usage.values()))
            self.assertEqual(dn["oost"]["flags"], 0x0005)
            lnl.read_native_directory(out_clean.read_bytes(), experimental_page_tile16=True)

            if Z3ED:
                for label, path in [("swap", out_swap), ("replace", out_rep), ("clean-sheet", out_clean)]:
                    vz = subprocess.run(
                        [Z3ED, "overworld-validate", f"--rom={path}", "--include-tail", "--check-tile16"],
                        capture_output=True, text=True, check=False,
                    )
                    self.assertEqual(vz.returncode, 0, f"z3ed validate failed on {label}:\n{vz.stdout}\n{vz.stderr}")
                    self.assertIn("valid_maps           : 192", vz.stdout)
                    self.assertIn("invalid_maps         : 0", vz.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
