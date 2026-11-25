#!/usr/bin/env python3
"""SPR-02 quick sprite bug-fix source contracts.

Static assertions for the six verified defects in the SPR-02 work chunk:
  Dark Link palette + Enraging bounds, Kydrog WalkForward y baseline,
  Whirlpool/Portal H+V spin, Sea Urchin death-poof window, Village Dog
  OAM priority 3, Guru-Guru Room $00C9 spriteset + compat rule.
"""
from __future__ import annotations

from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8").replace("\r\n", "\n")


class Spr02QuickSpriteFixesTest(unittest.TestCase):
    def test_dark_link_prep_loads_palette_without_overrun(self) -> None:
        src = _read("Sprites/Bosses/dark_link.asm")
        prep = re.search(r"Sprite_DarkLink_Prep:\s*\{(.*?)\n\}", src, re.S)
        self.assertIsNotNone(prep)
        body = prep.group(1)
        self.assertIn("LDA.l DarkLink_Palette, X", body)
        self.assertIn("STA.l $7EC600, X", body)
        self.assertIn("LDX #$0E", body)
        self.assertNotIn("LDX #$10", body)
        self.assertNotIn("LDX #$20", body)
        # Enraging stays inside the 8-word dlinkPalRed table.
        self.assertIn("LDX #$0E ; colors 7..1 of OBJ palette 0; color 0 kept", src)
        self.assertIn(
            'assert pc()-dlinkPalRed == $10, "Enraging copies offsets $0E..$02 of dlinkPalRed"',
            src,
        )

    def test_kydrog_walk_forward_y_baseline_shifted_up_3(self) -> None:
        src = _read("Sprites/Bosses/kydrog_boss.asm")
        m = re.search(r"\.y_offsets\n((?:    .*\n)+?)\s*\.chr\n", src)
        self.assertIsNotNone(m)
        rows = [ln.strip() for ln in m.group(1).splitlines() if ln.strip().startswith("dw")]
        self.assertGreaterEqual(len(rows), 3)
        self.assertEqual(rows[0], "dw -23, -23, -7, 1, 1, 9, 1, 9, 1, 9, -7")
        self.assertEqual(rows[1], "dw -22, -22, 1, 1, 1, 9, -7, -7, -6, -6")
        self.assertEqual(rows[2], "dw -23, -23, 1, 1, 1, 9, -7, -7, -7, -7")
        # Old WalkForward feet baseline must not remain.
        self.assertNotIn("dw -20, -20, -4, 4, 4, 12, 4, 12, 4, 12, -4", src)

    def test_whirlpool_and_portal_use_hv_flip(self) -> None:
        leaf = _read("Sprites/Objects/deku_leaf.asm")
        props = re.search(r"DekuLeaf_DrawFrame:.*?\.properties\n((?:    db .*\n)+)", leaf, re.S)
        self.assertIsNotNone(props)
        block = props.group(1)
        self.assertIn("db $E9, $E9, $E9, $E9", block)
        self.assertNotIn("db $69, $69, $69, $69", block)
        self.assertNotIn("db $A9, $A9, $A9, $A9", block)

        portal = _read("Sprites/Objects/portal_sprite.asm")
        self.assertIn("db $24\n    db $E4\n    db $22\n    db $E2", portal)

    def test_sea_urchin_death_poof_window_skips_shadow(self) -> None:
        src = _read("Sprites/Enemies/sea_urchin.asm")
        self.assertIn("!NbrTiles           = 05", src)
        self.assertIn("!DeathAnimation     = 00", src)
        self.assertIn("CMP.b #$0A : BCC .dying", src)
        # During SprState==$06 body draw, do not call Sprite_DrawShadow over poof slots.
        long = re.search(r"Sprite_SeaUrchin_Long:\s*\{(.*?)\n\}", src, re.S)
        self.assertIsNotNone(long)
        body = long.group(1)
        self.assertIn("LDA.w SprState, X : CMP.b #$06 : BEQ .dying", body)
        self.assertIn("JSL Sprite_DrawShadow", body)
        shadow_at = body.index("JSL Sprite_DrawShadow")
        guard_at = body.index("LDA.w SprState, X : CMP.b #$06 : BEQ .dying")
        self.assertLess(guard_at, shadow_at)

    def test_village_dog_oam_priority_3(self) -> None:
        src = _read("Sprites/NPCs/village_dog.asm")
        # Village dog body props are priority 3 ($37 / H-flip $77).
        self.assertIn("db $37, $37, $37, $37", src)
        self.assertIn("db $77, $77, $77, $77", src)
        self.assertNotRegex(
            src,
            r"Sprite_VillageDog_Draw:.*?\.properties\n(?:.*\n)*?    db \$27",
        )

    def test_guru_guru_room_c9_spriteset_hook_and_compat(self) -> None:
        guy = _read("Sprites/NPCs/windmill_guy.asm")
        self.assertIn("WindmillGuy_HeaderSpriteset", guy)
        self.assertIn("org $01B647", guy)
        self.assertIn("LDA.b $A0 : CMP.b #$C9", guy)
        self.assertIn("LDA.b #$22", guy)

        compat = _read("Scripts/Build/check_sprite_sheet_compat.py")
        self.assertIn('0xB2: {"name": "WindmillGuy"', compat)
        self.assertIn('"sheets": {0xAB}', compat)
        self.assertIn(
            "effective_ss = ss if (room_id == 0x00C9 and ss == 0x22) else (ss + 0x40)",
            compat,
        )


if __name__ == "__main__":
    unittest.main()
