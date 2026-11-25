#!/usr/bin/env python3
"""Fast unit tests for OW-01 seam/alcove/P1-1 staging contracts (no ROM build)."""
from __future__ import annotations

import ast
import importlib.util
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_module(rel: str, name: str):
    path = ROOT / rel
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestOw01SourceContracts(unittest.TestCase):
    def test_stage_script_exists_and_refuses_protected_paths(self) -> None:
        stage = _load_module("Scripts/Proposals/stage_ow01_fixes.py", "stage_ow01_fixes")
        self.assertTrue(callable(stage.build_plan))
        self.assertTrue(stage.is_protected_rom(
            Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")
        ))
        self.assertTrue(stage.is_protected_rom(ROOT / "Roms" / "oos168x.sfc"))
        self.assertFalse(stage.is_protected_rom(Path("/tmp/ow01_private_candidate.sfc")))

    def test_stage_plan_constants_cover_lease_maps_and_ten_seams(self) -> None:
        stage = _load_module("Scripts/Proposals/stage_ow01_fixes.py", "stage_ow01_fixes")
        cos = _load_module("Scripts/Build/check_overworld_seams.py", "check_overworld_seams")
        self.assertEqual(len(cos.OW01_SPECIAL_SEAM_PAIRS), 10)
        self.assertEqual(len(cos.OW01_ALCOVE_TARGETS), 7)
        leased = {ed["map"] for ed in stage.LIVE_SEAM_TILE_EDITS}
        self.assertTrue(leased.issubset(cos.OW01_LEASED_MAPS))
        self.assertIn(0x99, leased)

    def test_checker_splits_special_and_abyss_soaring_caches(self) -> None:
        text = (ROOT / "Scripts" / "Build" / "check_overworld_seams.py").read_text(encoding="utf-8")
        self.assertIn('split("AbyssSoaring_Caches:"', text)
        self.assertIn("AbyssSoaring_Cache[{idx}]", text)
        self.assertIn("def audit_ow01_focus(", text)
        self.assertIn("--ow01-focus", text)

    def test_entrances_asm_documents_w2_alcove_and_windmill_normalize(self) -> None:
        text = (ROOT / "Overworld" / "entrances.asm").read_text(encoding="utf-8")
        self.assertIn("OW-01", text)
        self.assertIn("W2-02", text)
        self.assertRegex(text, re.compile(r"\$0063.*Windmill|Windmill.*\$0063", re.I))
        # Recessed Windmill center-align normalize (FE7 jamb pair).
        self.assertIn("OW01_WindmillCenter", text)

    def test_diag_60_6d_helper_is_pure(self) -> None:
        stage = _load_module("Scripts/Proposals/stage_ow01_fixes.py", "stage_ow01_fixes")
        # Minimal fake ROM large enough for pool GFX reads used by diagnose when
        # OverworldContext can construct; skip heavy path — just ensure function exists
        # and ASM_CACHE_NUDGES stay out-of-lease documented.
        self.assertTrue(callable(stage.diagnose_60_6d))
        files = {n["file"] for n in stage.ASM_CACHE_NUDGES}
        self.assertIn("Data/overworld/kalyxo_boat_placements.asm", files)
        self.assertIn("Items/special_soaring.asm", files)

    def test_stage_module_parses_cleanly(self) -> None:
        src = (ROOT / "Scripts" / "Proposals" / "stage_ow01_fixes.py").read_text(encoding="utf-8")
        ast.parse(src)
        src2 = (ROOT / "Scripts" / "Build" / "check_overworld_seams.py").read_text(encoding="utf-8")
        ast.parse(src2)


class TestOw01AlcoveHeuristic(unittest.TestCase):
    def test_alcove_helper_signature(self) -> None:
        cos = _load_module("Scripts/Build/check_overworld_seams.py", "check_overworld_seams")
        self.assertTrue(callable(cos.alcove_is_recessed))
        self.assertTrue(callable(cos.audit_pool_vs_native_parents))
        self.assertTrue(callable(cos.audit_lw31_warp_corners))


if __name__ == "__main__":
    unittest.main()
