#!/usr/bin/env python3
"""STR-01: Girl Maku return-home, sword items-only, owl $5A cue, vortex $6C."""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestStr01AbyssIntroReturn(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.collectible = (ROOT / "Sprites/Objects/collectible.asm").read_text(encoding="utf-8")
        cls.maku = (ROOT / "Sprites/NPCs/maku_tree.asm").read_text(encoding="utf-8")
        cls.owl = (ROOT / "Sprites/NPCs/eon_owl.asm").read_text(encoding="utf-8")
        cls.storm = (ROOT / "Overworld/storm.asm").read_text(encoding="utf-8")
        cls.vortex = (ROOT / "Overworld/special_overworld_quality.asm").read_text(encoding="utf-8")

    def test_sword_pickup_is_items_only(self) -> None:
        # SwordShield must despawn after Link_ReceiveItem (no SprAction=$04 warp arm).
        start = self.collectible.index("SwordShield:")
        body = self.collectible[start : start + 500]
        self.assertIn("STZ.w SprState, X", body)
        self.assertNotIn("LDA.b #$04 : STA.w SprAction, X", body)

    def test_shared_return_home_engine_present(self) -> None:
        self.assertIn("AbyssIntro_ReturnHome_Step:", self.collectible)
        self.assertIn("AbyssIntro_Cache:", self.collectible)
        self.assertIn("STA.l SavedWorld", self.collectible)
        self.assertIn("!AbyssIntro_CacheRoom", self.collectible)

    def test_girl_maku_arms_return_after_talk(self) -> None:
        self.assertIn("GirlMaku_ReturnHome:", self.maku)
        self.assertIn("JSL AbyssIntro_ReturnHome_Step", self.maku)
        self.assertIn("STA.w SprMiscE, X", self.maku)
        self.assertIn("LDA.b #$02 : STA.w SprMiscE, X", self.maku)
        self.assertIn("CMP.b #$40", self.maku)  # SavedWorld Abyss lock

    def test_eon_owl_second_cue_on_girl_maku_area(self) -> None:
        self.assertIn("CMP.b #!GirlMakuArea", self.owl)
        # Legacy $50 cue must not remain as the second-appearance gate.
        prep = self.owl[self.owl.index("Sprite_EonOwl_Prep:") : self.owl.index("Sprite_EonOwl_Main:")]
        self.assertNotIn("CMP.b #$50", prep)

    def test_storm_clear_still_keys_on_saved_world(self) -> None:
        self.assertIn("Part0Storm_EndIfBackOnKalyxo:", self.storm)
        self.assertIn("LDA.l SavedWorld : BNE .done", self.storm)
        self.assertIn("AbyssIntro_ReturnHome_Step", self.storm)

    def test_abyss_return_vortex_6c_lifecycle_hooks(self) -> None:
        self.assertIn("AbyssVortex_CaptureOrigin:", self.vortex)
        self.assertIn("SpecialOverworld_ReinitWarpVortex:", self.vortex)
        self.assertIn("AbyssVortex_Sprite6CWorldCheck:", self.vortex)
        self.assertIn("AbyssVortex_ConsumeOnEnter:", self.vortex)


if __name__ == "__main__":
    unittest.main()
