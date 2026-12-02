#!/usr/bin/env python3
"""Unit & workflow verification for Playable Farore (Bank $55 + Multi-Body Yaze Workflow)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
GEN = ROOT / "Scripts/Generate"
if str(GEN) not in sys.path:
    sys.path.insert(0, str(GEN))

import yaze_4bpp_kit as kit  # noqa: E402


class TestFarorePlayable(unittest.TestCase):
    def test_farore_assets_registered_and_synced(self) -> None:
        mf = json.loads((ROOT / "Data/graphics/yaze_editable_manifest.json").read_text())
        by_id = {e["id"]: e for e in mf["assets"]}
        for aid in ("farore_link", "farore_body_saria", "farore_body_maiden", "farore_body_marin", "gbc_farore"):
            self.assertIn(aid, by_id, f"Missing manifest entry {aid}")
            self.assertTrue((ROOT / by_id[aid]["compiled_4bpp"]).is_file())
            self.assertTrue((ROOT / by_id[aid]["editable_png"]).is_file())
            self.assertTrue((ROOT / by_id[aid]["yaze_pal"]).is_file())
        self.assertEqual((ROOT / "Masks/gfx/farore_link.4bpp").stat().st_size, 28672)
        self.assertEqual((ROOT / "Data/graphics/editable/gbc_farore/gbc_farore.4bpp").stat().st_size, 1024)

    def test_builder_offline_check_passes(self) -> None:
        res = subprocess.run(
            [sys.executable, str(GEN / "build_farore_playable_art.py"), "--check"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_farore_palette_matches_aux3_and_asm(self) -> None:
        aux3 = kit.BUILTIN_PALETTES_BGR555["aux3_03_obj5"]
        fpal = kit.BUILTIN_PALETTES_BGR555["farore_mask"]
        self.assertEqual(fpal[:8], aux3[:8], "Slots 0..7 must match Live Follower Aux[03] bit-for-bit")
        asm_text = (ROOT / "Masks/farore_form.asm").read_text()
        for w in fpal[1:]:
            self.assertIn(f"${w:04X}", asm_text)

    def test_asm_bank61_and_mask_0a_dispatch(self) -> None:
        all_masks = (ROOT / "Masks/all_masks.asm").read_text()
        self.assertIn("org $618000", all_masks)
        self.assertIn('incbin "gfx/farore_link.4bpp"', all_masks)
        self.assertIn('incsrc "Masks/farore_form.asm"', all_masks)
        routines = (ROOT / "Masks/mask_routines.asm").read_text()
        self.assertIn("CMP.b #$0A : BEQ .farore_form", routines)
        self.assertIn("LDA.b #$61 : STA.b $BC", routines)
        self.assertIn("JSL UpdateFarorePalette", routines)
        gbc_form = (ROOT / "Masks/gbc_form.asm").read_text()
        self.assertIn("CMP.b #$06 : BEQ +", gbc_form)
        self.assertIn("BRA .return", gbc_form)

    def test_farore_no_shield_and_meadow_blade_sword(self) -> None:
        routines = (ROOT / "Masks/mask_routines.asm").read_text()
        # Allowlist: only Human ($00) and GBC ($06) draw passive shield -> Farore ($0A) has no shield.
        shield_fn = routines[routines.index("LinkOAM_CheckForDrawShield:") : routines.index("LinkOAM_CheckForDrawShield:") + 400]
        self.assertIn("LDA.w !CurrentMask : AND.w #$00FF : BEQ .chk_equip", shield_fn)
        self.assertIn("CMP.w #$0006 : BEQ .chk_equip", shield_fn)
        self.assertIn(".no_shield", shield_fn)
        heavy = (ROOT / "Items/heavy_sword.asm").read_text()
        self.assertIn("HeavySword_ShieldLevel:", heavy)
        self.assertIn("LDA.l .no_shield_form, X", heavy)
        farore_asm = (ROOT / "Masks/farore_form.asm").read_text()
        self.assertIn("org $1BED05", farore_asm)
        self.assertIn("JSL Farore_ResolveSwordLevelForPalette", farore_asm)
        self.assertIn("JSL Mask_LoadSp7PaletteTimed", farore_asm)
        self.assertIn("JSL LoadDayNightPaletteEffect", farore_asm)
        self.assertIn("STA.l $7EC6B2, X", farore_asm)

    def test_body_variant_hashes_are_distinct(self) -> None:
        hashes = {}
        for bid in ("saria", "maiden", "marin"):
            p = ROOT / f"Data/graphics/editable/farore_bodies/farore_{bid}.4bpp"
            hashes[bid] = hashlib.sha256(p.read_bytes()).hexdigest()
        self.assertEqual(len(set(hashes.values())), 3, "Saria, Maiden, and Marin body variants must be distinct")
        active = hashlib.sha256((ROOT / "Masks/gfx/farore_link.4bpp").read_bytes()).hexdigest()
        self.assertIn(active, hashes.values(), "Active farore_link.4bpp must match one of the 3 body variants")

    def test_farore_npc_outdoor_shadow_anchor(self) -> None:
        npc_asm = (ROOT / "Sprites/NPCs/farore.asm").read_text(encoding="utf-8")
        start = npc_asm.index("Farore_DrawOutdoorShadow:")
        end = npc_asm.index("\n}", start)
        block = npc_asm[start:end]
        self.assertIn("LDA.b #$0A", block, "Farore outdoor shadow must use $0A (Y+11 under boots)")
        self.assertIn("JSL $06DC5C", block)
        self.assertNotIn("LDA.b #$12", block)

    def test_parked_link_palette_and_swap_contracts(self) -> None:
        farore_asm = (ROOT / "Masks/farore_form.asm").read_text(encoding="utf-8")
        for sym in (
            "FaroreSwap_OverlayLinkBuffer:",
            "FaroreSwap_OverlayLinkVram:",
            "FaroreSwap_ApplyParkedLinkPalette:",
            "FaroreSwap_RestoreFaroreAuxPalette:",
            "FaroreSwap_LinkTilesRow0:",
            "FaroreSwap_LinkTilesRow1:",
        ):
            self.assertIn(sym, farore_asm, f"Missing parked Link symbol {sym}")
        # Verify mail palette sync & Aux3 restore both avoid SP-6 colors 8..15 ($7EC4D0/$7EC6D0)
        pal_block = farore_asm[farore_asm.index("FaroreSwap_ApplyParkedLinkPalette:") : farore_asm.index("FaroreSwap_LinkTilesRow0:")]
        self.assertIn("STA.l $7EC4C2, X : STA.l $7EC6C2, X", pal_block)
        self.assertIn("LDA.l $1BD50A, X", pal_block)
        self.assertNotIn("$7EC4D", pal_block)
        self.assertNotIn("$7EC6D", pal_block)
        # Verify UpdateFarorePalette syncs Parked Link palette when swapped and RestoreLink restores Aux3
        self.assertIn("JSL FaroreSwap_ApplyParkedLinkPalette", farore_asm)
        self.assertIn("JSL FaroreSwap_RestoreFaroreAuxPalette", farore_asm)


if __name__ == "__main__":
    unittest.main()
