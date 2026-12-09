#!/usr/bin/env python3
"""Focused regression tests for D1 Mushroom Grotto endgame ASM/kit fixes:
1) d1_grotto_v6 protects 0x0FF4 FloorLight crest chars ($0E9/$0EA/$0F9/$0FA)
   so $6A N2 Boss Key Door remains visually intact and walkable (tile_type 0x00).
2) Dungeons/sky_pit_damage.asm lists room $0009 in RoomsWithPitDamage_Ext so
   falling in $09's central pit returns Link to $09 entry instead of softlocking
   inside $4A's sealed center Minish tunnel.
3) Sprites/Objects/stretch_mushroom.asm keeps its four D1 launch/turnstile fixes.
"""
import json
import re
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "Scripts/Generate"))


class D1BossDoorAndPitFixesTests(unittest.TestCase):
    def test_d1_kit_protects_0ff4_floorlight_chars(self) -> None:
        import build_d1_grotto_kit as d1kit

        crest_chars = {0x0E9, 0x0EA, 0x0F9, 0x0FA}
        self.assertTrue(
            crest_chars.issubset(d1kit.EXPLICIT_PROTECTED_CHARS),
            "EXPLICIT_PROTECTED_CHARS must guard 0x0FF4 FloorLight crest chars",
        )

        kit = json.loads((REPO / "Dungeons/Data/kits/d1_grotto_v6.kit.json").read_text())
        in_place = {int(c, 16) for c in kit["in_place"]}
        self.assertFalse(
            in_place & crest_chars,
            f"d1_grotto_v6 overwrote 0x0FF4 crest chars: {sorted(in_place & crest_chars)}",
        )
        tile_types = kit.get("tile_types", {})
        for c in ("0E9", "0EA", "0F9", "0FA"):
            self.assertNotIn(
                c,
                tile_types,
                f"d1_grotto_v6 must not override tile_type of 0x0FF4 crest char {c}",
            )

    def test_wall_profiles_d1_style_8f_leaves_crest_walkable(self) -> None:
        asm = (REPO / "Dungeons/Data/wall_profiles/wall_profiles.asm").read_text()
        m = re.search(
            r"WallSel_SyncStyleTileAttr:.*?CMP\.b #\$8F.*?\n\.sync_tt_next_0",
            asm,
            flags=re.S,
        )
        self.assertIsNotNone(m, "Could not locate style $8F block in wall_profiles.asm")
        block = m.group(0)
        # Ensure none of $0E9, $0EA, $0F9, $0FA are written with LDA #$01 in style $8F.
        solid_section = block.split("LDA.b #$01", 1)[1].split("LDA.b #$28", 1)[0]
        for addr in ("$0E9", "$0EA", "$0F9", "$0FA"):
            self.assertNotIn(
                f"STA.l $7EFE00+{addr}",
                solid_section,
                f"Style $8F directly writes solid 0x01 to {addr}",
            )
        # Also verify no loop over $0E8..$0EA or $0F8..$0FA writes 0x01.
        self.assertNotRegex(
            solid_section,
            r"LDX\.b #\$0[1-9A-F]\s*\n\s*-\s*\n\s*STA\.l \$7EFE00\+\$0[EF]8,X",
            "Style $8F loop writes solid 0x01 across $0E9/$0EA or $0F9/$0FA",
        )

    def test_d1_room_09_listed_in_pit_damage_table(self) -> None:
        asm = (REPO / "Dungeons/sky_pit_damage.asm").read_text()
        m = re.search(
            r"RoomsWithPitDamage_Ext:(.*?)RoomsWithPitDamage_Ext_end:",
            asm,
            flags=re.S,
        )
        self.assertIsNotNone(m)
        self.assertIn("$0009", m.group(1), "Room $0009 must be in RoomsWithPitDamage_Ext")
        self.assertIn("dw $00BB", m.group(1), "D5 $00BB must use pit damage, not its holewarp into D1 $000A")
        self.assertIn("dw $005C", m.group(1), "D9 $005C Portal Rod hall must use pit damage, not its holewarp into the Sanctum")
        self.assertIn("!PIT_DAMAGE_EXT_WORDS = 89", asm)
        self.assertIn("!PIT_DAMAGE_EXT_WORDS = 86", asm)
        self.assertIn("protected_size=178 name=RoomsWithPitDamageExt", asm)
        self.assertIn("protected_size=172 name=RoomsWithPitDamageExt", asm)

    def test_stretch_mushroom_fixes_present(self) -> None:
        asm = (REPO / "Sprites/Objects/stretch_mushroom.asm").read_text()
        self.assertIn("ApplyLinksMovementToCamera", asm)
        self.assertIn("STZ.w $02C6", asm)
        self.assertIn("LDA.b #$20 : STA.b $46", asm)


if __name__ == "__main__":
    unittest.main()
