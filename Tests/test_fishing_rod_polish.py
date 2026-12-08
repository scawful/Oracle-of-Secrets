#!/usr/bin/env python3
"""Focused contract tests for Maple Fishing/Portal Rod decouple, Fishing Rod SFX/splash
feedback, and Kalyxo Docks <-> Sea Zora Quay ferry boundary anchors.
"""

from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


class TestFishingRodAndFerryPolish(unittest.TestCase):
    def test_maple_does_not_upgrade_fishing_rod_to_portal_rod(self):
        src = (ROOT / "Sprites/NPCs/maple.asm").read_text()
        self.assertNotIn("STA.l $7EF351", src)
        self.assertNotIn("STA.l CustomRods", src)

    def test_menu_portal_rod_sync_migrates_legacy_saves(self):
        src = (ROOT / "Menu/menu_page3.asm").read_text()
        m = re.search(r"Menu_PortalRod_SyncOwned:\s*\{(.*?)\}", src, re.S)
        self.assertIsNotNone(m, "Menu_PortalRod_SyncOwned block not found")
        body = m.group(1)
        self.assertIn("LDA.l $7EF351 : CMP.b #$02 : BCC .done", body)
        self.assertIn("STA.l PortalRodOwned", body)
        self.assertIn("STA.l $7EF351", body)

    def test_fishing_rod_sfx_uses_long_wram_writes_and_bite_splash(self):
        src = (ROOT / "Items/fishing_rod.asm").read_text()
        # DBR is Items bank inside LinkItem_FishingRod and Sprite_Floater;
        # SFX writes must use 24-bit STA.l $7E012E/$7E012F, never STA.w $012E/$012F.
        self.assertNotRegex(src, r"STA\.w\s+\$012[EF]")
        self.assertIn("LDA.b #$07 : STA.l $7E012E", src)  # cast fwoosh
        self.assertIn("LDA.b #$28 : STA.l $7E012E", src)  # water landing / bite / catch splash
        self.assertIn("LDA.b #$13 : STA.l $7E012F", src)  # catch yank
        # Fish bite (SprMiscB 0->1) spawns a splash and plays splash SFX.
        self.assertRegex(
            src,
            r"INC\.w SprMiscB, X.*\n\s*JSL Sprite_SpawnSmallSplash\n\s*LDA\.b #\$28 : STA\.l \$7E012E",
        )

    def test_ferry_boundary_anchors_match_stop_table(self):
        ferry = (ROOT / "Sprites/NPCs/ferryman.asm").read_text()
        place = (ROOT / "Data/overworld/kalyxo_boat_placements.asm").read_text()
        self.assertIn("db $30, 10, 20, $01", ferry)
        self.assertIn("db $99, 23, 18, $00", ferry)
        self.assertIn("!Boat_DocksOpenTile = $0FC0", place)
        self.assertIn("!Boat_IslandOpenTile = $085E", place)


if __name__ == "__main__":
    unittest.main()
