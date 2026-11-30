#!/usr/bin/env python3
"""Compiled 65816 LakeSNES tests for Option 2 HUD v2 (opaque black backgrounds,
restored Shovel, Field Map X fallback), Minish item-size rules, and tightened
per-form Shield/Boots/Lift gear gates.
"""
from __future__ import annotations

from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "Tests"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))
GEN_DIR = ROOT / "Scripts" / "Generate"
if str(GEN_DIR) not in sys.path:
    sys.path.insert(0, str(GEN_DIR))

from _lakesnes_cache import find_lakesnes, load_lakesnes_lib  # noqa: E402
from build_hud_form_icons import ACTION_ICONS_GRID16  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402
from test_mask_abilities_phase2 import NmiDmaFixture, _parse_sym, _resolve_rom_and_sym, _run_until  # noqa: E402


FIELD_MAP_X = (0x2936, 0x2937, 0x2946, 0x2947)
WOLF_SHOVEL_Y = (0x3138, 0x353A, 0x3132, 0x3133)


def _lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


class HudFormIconsAndFixesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom_path, cls.sym_path = _resolve_rom_and_sym()
        cls.rom = cls.rom_path.read_bytes()
        cls.syms = _parse_sym(cls.sym_path)
        cls.lib = load_lakesnes_lib(lakesnes=find_lakesnes(), cpu_cls=Cpu)
        cls.payload = (ROOT / "Menu" / "gfx" / "hud_form_icons.2bpp").read_bytes()
        if len(cls.payload) != 928:
            raise AssertionError(f"Expected 928 B hud_form_icons.2bpp, got {len(cls.payload)}")

    def _sym(self, name: str) -> int:
        addr = self.syms.get(f"Oracle_{name}", self.syms.get(name))
        self.assertIsNotNone(addr, f"Missing symbol {name}")
        return addr

    def _fx(self) -> NmiDmaFixture:
        f = NmiDmaFixture(self.lib, self.rom, self.syms)
        f.put(0x10, 0x09)
        f.put(0x11, 0x00)
        f.put(0x1B, 0x00)
        f.word(0xA0, 0x0000)
        f.put(0x8A, 0x00)
        return f

    @staticmethod
    def _word(f: Fixture, addr: int) -> int:
        return f.get(addr) | (f.get(addr + 1) << 8)

    def _y_hud_words(self, f: Fixture) -> tuple[int, int, int, int]:
        return (
            self._word(f, 0x7EC776),
            self._word(f, 0x7EC778),
            self._word(f, 0x7EC7B6),
            self._word(f, 0x7EC7B8),
        )

    def _x_hud_words(self, f: Fixture) -> tuple[int, int, int, int]:
        return (
            self._word(f, 0x7EC770),
            self._word(f, 0x7EC772),
            self._word(f, 0x7EC7B0),
            self._word(f, 0x7EC7B2),
        )

    def test_all_14_action_icons_have_opaque_black_bg_and_no_pal6(self) -> None:
        self.assertEqual(len(ACTION_ICONS_GRID16), 14)
        for aid, name, pals, grid16 in ACTION_ICONS_GRID16:
            self.assertNotIn(6, pals, f"{name} must never use Pal 6 (red c3)")
            flat = "".join(grid16)
            self.assertNotIn(".", flat, f"{name} (#{aid}) contains transparent '.' pixels")

    def test_hud_tilemap_has_xy_headers_at_cols_24_and_27(self) -> None:
        # HUD_Tilemap+$24 ($0DFE9B) = row 0 cols 18..29 -> col 24 is +6 words, col 27 is +9 words
        base = _lorom_pc(0x0DFE9B)
        col24 = int.from_bytes(self.rom[base + 12 : base + 14], "little")
        col27 = int.from_bytes(self.rom[base + 18 : base + 20], "little")
        self.assertEqual(col24, 0x29FE, f"Expected Col 24 = $29FE ('X'), got ${col24:04X}")
        self.assertEqual(col27, 0x29FF, f"Expected Col 27 = $29FF ('Y'), got ${col27:04X}")

    def test_passive_shield_draw_and_block_restricted_to_human_and_gbc(self) -> None:
        shielded = {0x00, 0x06}
        shieldless = set(range(0x0F)) - shielded

        f = self._fx()
        try:
            f.put(0x7EF35A, 0x03)  # Mirror Shield equipped
            f.put(self._sym("SwordSlotFlags"), 0x00)
            f.put(0x7EF359, 0x02)

            for form in range(0x10):
                f.put(0x02B2, form)
                res = _run_until(f, self._sym("HeavySword_ShieldLevel"), db=0x06, x=0x5A, y=0x33)
                self.assertEqual(res, "RETURN")
                self.assertEqual(f.cpu.x & 0xFF, 0x5A, "X register clobbered")
                self.assertEqual(f.cpu.y & 0xFF, 0x33, "Y register clobbered")
                expected = 0x00 if form in shieldless else 0x03
                if form in shielded or form >= 0x0F:
                    expected = 0x03
                self.assertEqual(f.cpu.a & 0xFF, expected, f"Form ${form:02X} wrong shield level")
                self.assertEqual(f.cpu.z, expected == 0, f"Form ${form:02X} wrong Z flag")

                # LinkOAM_CheckForDrawShield: nonzero only on $00/$06
                if form < 0x0F:
                    f.word(0x02B2, form)
                    res2 = _run_until(
                        f,
                        self._sym("LinkOAM_CheckForDrawShield"),
                        db=0x0D,
                        m16=True,
                        x16=True,
                        jsl_stubs={
                            self._sym("HeavySword_Active"): lambda fx: setattr(fx.cpu, "c", False),
                            self._sym("FeatherFlip_IsActive"): lambda fx: setattr(fx.cpu, "c", False),
                            self._sym("TapRoll_IsActive"): lambda fx: setattr(fx.cpu, "c", False),
                        },
                    )
                    self.assertEqual(res2, "RETURN")
                    if form in shieldless:
                        self.assertEqual(f.cpu.a & 0xFFFF, 0x0000, f"Form ${form:02X} drew passive shield")
                    else:
                        self.assertNotEqual(f.cpu.a & 0xFFFF, 0x0000, f"Form ${form:02X} hid shield")

            # Human + Heavy Sword equipped (broken heavy sword requires Sword==1) must still report 0
            f.put(0x02B2, 0x00)
            f.put(0x7EF359, 0x01)
            f.put(self._sym("SwordSlotFlags"), 0x03)
            _run_until(f, self._sym("HeavySword_ShieldLevel"), db=0x05)
            self.assertEqual(f.cpu.a & 0xFF, 0x00)
            self.assertTrue(f.cpu.z)
        finally:
            f.close()

    def test_per_form_ability_flags_lift_and_boots(self) -> None:
        f = self._fx()
        try:
            f.put(0x02E0, 0x00)
            f.put(0x7EF379, 0xE4)  # Pray/Grab/Sign ($E0) + Lift ($40) + Pegasus Boots ($04)
            gate = self._sym("CheckForMinishLift")

            full_forms = {0x00, 0x06, 0x0A, 0x0D, 0x0E}
            no_boots_keep_lift = {0x01, 0x02, 0x04, 0x08, 0x09, 0x0C}
            no_lift_no_boots = {0x03, 0x05, 0x07, 0x0B}

            for form in range(0x0F):
                f.put(0x02B2, form)
                # Lift check (X=1 -> $40)
                _run_until(f, gate, db=0x07, a=0x40, x=0x01, y=0x77)
                self.assertEqual(f.cpu.x & 0xFF, 0x01, "X clobbered in CheckForMinishLift")
                self.assertEqual(f.cpu.y & 0xFF, 0x77, "Y clobbered in CheckForMinishLift")
                exp_lift = 0x00 if form in no_lift_no_boots else 0x40
                self.assertEqual(f.cpu.a & 0xFF, exp_lift, f"Form ${form:02X} wrong Lift gate")
                self.assertEqual(f.cpu.z, exp_lift == 0)

                # Boots dash check (X=2 -> $04)
                _run_until(f, gate, db=0x07, a=0x04, x=0x02, y=0x42)
                exp_boots = 0x04 if form in full_forms else 0x00
                self.assertEqual(f.cpu.a & 0xFF, exp_boots, f"Form ${form:02X} wrong Boots gate")

                # Sign/Chest/Grab check (X=4 -> $E0) must NEVER be blocked on any form
                _run_until(f, gate, db=0x07, a=0xE0, x=0x04, y=0x11)
                self.assertNotEqual(f.cpu.a & 0xFF, 0x00, f"Form ${form:02X} blocked Signs/Grab")
                self.assertFalse(f.cpu.z)

            # Assert Deku ($01) explicitly keeps Lift
            self.assertIn(0x01, no_boots_keep_lift)
        finally:
            f.close()

    def test_minish_size_rule_distinguishes_logical_items_and_shared_bow_tier(self) -> None:
        f = self._fx()
        try:
            rule = self._sym("ItemBindings_IsMinishAllowed_Long")
            # Every live cell, including R-only masks and both hook aliases.
            small = {0x02, 0x05, 0x06, 0x08, 0x0B, 0x0C, 0x0D, 0x0E,
                     0x11, 0x12, 0x18, 0x1C, 0x1F, 0x21, 0x22}
            f.put(0x7EF340, 2)
            for item in range(0x24):
                with self.subTest(item=item):
                    _run_until(f, rule, a=0xA200 | item, x=0x3210, y=0x7654,
                               m16=True, x16=True)
                    self.assertEqual(bool(f.cpu.c), item in small)
                    self.assertEqual((f.cpu.a, f.cpu.x, f.cpu.y),
                                     (0xA200 | item, 0x3210, 0x7654))
            for flags, can_use in ((0x81, True), (0x83, False), (0, False)):
                f.put(self._sym("SlingshotBowFlags"), flags)
                _run_until(f, rule, a=1)
                self.assertEqual(bool(f.cpu.c), can_use)

            # Confiscating a sword or leaving Y empty must not erase an owned
            # Lens on X or turn its aliased rod action into the Field Map.
            f.put(0x02B2, 5)
            f.put(0x0202, 0)
            f.put(0x7EF359, 0)
            f.put(self._sym("LensOfTruthOwned"), 1)
            f.put(self._sym("ItemBindingSavedVersion"), 1)
            f.put(self._sym("ItemBindingSavedX"), 0x21)
            f.put(0xF6, 0x40)
            _run_until(f, self._sym("ItemBindings_Route"))
            self.assertTrue(f.cpu.c)
            self.assertEqual(f.get(self._sym("ItemBindingLogical")), 0x21)
            self.assertEqual(f.get(self._sym("ItemBindingAction")), 0x0D)
            self.assertEqual(f.get(0x0202), 0)
        finally:
            f.close()

    def test_item_bindings_admitted_and_minish_item_size(self) -> None:
        f = self._fx()
        try:
            map_press = self._sym("ItemBindings_MapPress")
            route = self._sym("ItemBindings_Route")
            f.put(self._sym("ItemBindingSavedVersion"), 0x01)
            f.put(self._sym("ItemBindingSavedX"), 0x01)  # Bow
            f.put(0x7EF340, 0x02)                         # Owned Bow+Arrows
            f.put(0x7EF343, 0x0A)                         # 10 Bombs
            f.put(0x7EF34C, 0x02)                         # Ocarina learned song
            f.put(0x7EF353, 0x01)                         # Magic Mirror
            f.put(0x7EF35C, 0x03)                         # Bottle 1 (Red Potion)
            f.put(0xF6, 0x40)

            # Admitted non-Minish forms suppress field map X when Bow is bound to X
            for form in (0x00, 0x06, 0x0A, 0x0E):
                f.put(0x02B2, form)
                f.put(0x55, 0x00)
                _run_until(f, map_press, db=0x02)
                self.assertEqual(f.cpu.a & 0xFF, 0x00, f"Form ${form:02X} failed to admit X item")

            # Minish ($05) blocks combat X Bow -> X falls through to Field Map ($40) and Route declines
            f.put(0x02B2, 0x05)
            f.put(0x0202, 0x04)  # Bombs on Y
            _run_until(f, map_press, db=0x02)
            self.assertEqual(f.cpu.a & 0xFF, 0x40, "Minish must block X Bow so X opens Field Map")

            for f4, f6, label in ((0x00, 0x40, "X=Bow"), (0x40, 0x00, "Y=Bombs")):
                f.put(0xF4, f4)
                f.put(0xF6, f6)
                f.put(self._sym("ItemBindingButton"), 0x00)
                f.put(self._sym("ItemBindingCursor"), 0x04)
                _run_until(f, route, db=0x07)
                self.assertFalse(f.cpu.c, f"Minish unexpectedly routed combat {label}")

            # Minish ($05) DOES admit non-weapon items (Mirror $0B on X, Ocarina $0D / Bottle 1 $06 on Y)
            for item_id in (0x06, 0x0B, 0x0D):
                f.put(self._sym("ItemBindingSavedX"), item_id)
                f.put(0xF6, 0x40)
                f.put(0xF4, 0x00)
                _run_until(f, map_press, db=0x02)
                self.assertEqual(f.cpu.a & 0xFF, 0x00, f"Minish blocked allowed non-weapon X=${item_id:02X}")

            # Moosh ($07) & Stone Mask ($55 != 0) keep X as Field Map ($40)
            f.put(self._sym("ItemBindingSavedX"), 0x01)
            f.put(0x02B2, 0x07)
            _run_until(f, map_press, db=0x02)
            self.assertEqual(f.cpu.a & 0xFF, 0x40)
            for form in (0x00, 0x06, 0x0E):
                f.put(0x02B2, form)
                f.put(0x55, 0x01)
                _run_until(f, map_press, db=0x02)
                self.assertEqual(f.cpu.a & 0xFF, 0x40, f"Stone Mask on ${form:02X} dead-zoned X")
        finally:
            f.close()

    def test_hud_option2_icons_all_forms_and_edge_cases(self) -> None:
        f = self._fx()
        try:
            f.put(self._sym("ItemBindingSavedVersion"), 0x01)
            f.put(self._sym("ItemBindingSavedX"), 0x01)  # Bow on X
            f.put(0x7EF340, 0x02)
            f.put(0x7EF377, 30)                           # 30 Arrows
            f.put(0x0202, 0x04)                           # Bombs on Y
            f.put(0x7EF343, 10)
            f.put(0x7EF34C, 0x02)                         # Ocarina learned
            f.put(0x7EF353, 0x01)                         # Magic Mirror
            f.put(self._sym("FierceDeityMaskOwned"), 0x01)
            f.put(0x7EF34D, 0x01)                         # Feather owned

            hud_box = self._sym("HUD_UpdateItemBox_long")
            hud_codex = self._sym("HUD_CodexCells")
            hud_item = self._sym("HUD_ItemBoxItem_long")

            # 1. Human ($00): X=Bow ($28BA..), Y=Bombs ($2CB2..), Stone Mask OFF
            f.put(0x02B2, 0x00)
            f.put(0x55, 0x00)
            _run_until(f, hud_box, db=0x0D)
            _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
            self.assertEqual(self._y_hud_words(f), (0x2CB2, 0x2CB3, 0x2CC2, 0x6CC2))
            self.assertEqual(self._x_hud_words(f), (0x28BA, 0x28BB, 0x28CA, 0x28CB))

            # 1b. Human ($00) with no X binding -> Field Map icon on X!
            f.put(self._sym("ItemBindingSavedX"), 0x00)
            _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
            self.assertEqual(self._x_hud_words(f), FIELD_MAP_X)
            f.put(self._sym("ItemBindingSavedX"), 0x01)

            # 2. Mermaid ($0E) + Stone ($55=1, Stone Mask owned): Y=Stone Mask ($30B4..), X=Field Map
            f.put(0x02B2, 0x0E)
            f.put(0x55, 0x01)
            f.put(0x7EF352, 0x01)
            _run_until(f, hud_box, db=0x0D)
            _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
            self.assertEqual(self._y_hud_words(f), (0x30B4, 0x30B5, 0x30C4, 0x30C5))
            self.assertEqual(self._x_hud_words(f), FIELD_MAP_X)

            # 3. Mermaid ($0E) & Farore ($0A) without Stone: X=Bow, Y=Bombs
            f.put(0x55, 0x00)
            for form in (0x0A, 0x0E):
                f.put(0x02B2, form)
                _run_until(f, hud_box, db=0x0D)
                _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
                self.assertEqual(self._y_hud_words(f), (0x2CB2, 0x2CB3, 0x2CC2, 0x6CC2))
                self.assertEqual(self._x_hud_words(f), (0x28BA, 0x28BB, 0x28CA, 0x28CB))

            # 4. Wolf ($03): X=Howl ($121/$122/$13B/$13C), Y=Restored Shovel ($3138/$353A/$3132/$3133)
            f.put(0x02B2, 0x03)
            _run_until(f, hud_item, db=0x0D, m16=True, x16=True)
            self.assertEqual(f.cpu.x & 0xFFFF, 0x0000)
            _run_until(f, hud_box, db=0x0D)
            _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
            self.assertEqual(self._y_hud_words(f), WOLF_SHOVEL_Y)
            self.assertEqual(self._x_hud_words(f), (0x3121, 0x2D22, 0x313B, 0x2D3C))

            # 5. Moosh ($07): Y=Flutter ($2D38/$2D3A/$2D32/$2D33), X=Field Map
            f.put(0x02B2, 0x07)
            _run_until(f, hud_item, db=0x0D, m16=True, x16=True)
            self.assertEqual(f.cpu.x & 0xFFFF, 0x0000)
            _run_until(f, hud_box, db=0x0D)
            _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
            self.assertEqual(self._y_hud_words(f), (0x2D38, 0x2D3A, 0x2D32, 0x2D33))
            self.assertEqual(self._x_hud_words(f), FIELD_MAP_X)

            # 5b. Minish ($05): hides combat Bow/Bombs (X=Field Map, Y=blank), keeps Mirror X / Ocarina Y
            f.put(0x02B2, 0x05)
            f.put(self._sym("ItemBindingSavedX"), 0x01)
            f.put(0x0202, 0x04)
            _run_until(f, hud_item, db=0x0D, m16=True, x16=True)
            self.assertEqual(f.cpu.x & 0xFFFF, 0x0000)
            _run_until(f, hud_box, db=0x0D)
            _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
            self.assertEqual(self._y_hud_words(f), (0x20AA, 0x20AA, 0x20AA, 0x20AA))
            self.assertEqual(self._x_hud_words(f), FIELD_MAP_X)

            f.put(self._sym("ItemBindingSavedX"), 0x0B)  # Mirror
            f.put(0x0202, 0x0D)                           # Ocarina
            _run_until(f, hud_item, db=0x0D, m16=True, x16=True)
            self.assertEqual(f.cpu.x & 0xFFFF, 0x000D)
            _run_until(f, hud_box, db=0x0D)
            _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
            self.assertEqual(self._x_hud_words(f), (0x2C62, 0x2C63, 0x2C72, 0x2C73))

            f.put(self._sym("ItemBindingSavedX"), 0x01)
            f.put(0x0202, 0x04)

            # 6. Bunny Hood ($04): X=Leap (Pal 2,2,7,7), Y=blank ($20AA)
            f.put(0x02B2, 0x04)
            _run_until(f, hud_box, db=0x0D)
            _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
            self.assertEqual(self._y_hud_words(f), (0x20AA, 0x20AA, 0x20AA, 0x20AA))
            self.assertEqual(self._x_hud_words(f), (0x2921, 0x2922, 0x3D3B, 0x3D3C))

            # 7. Fierce Deity ($0D): X=Feather/Cape when bound on X, Field Map otherwise, Y=Tempest
            f.put(0x02B2, 0x0D)
            f.put(self._sym("ItemBindingSavedX"), 0x11)  # Feather
            _run_until(f, hud_box, db=0x0D)
            _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
            self.assertEqual(self._y_hud_words(f), (0x2D38, 0x293A, 0x2932, 0x2D33))
            self.assertEqual(self._x_hud_words(f), (0x2840, 0x2841, 0x3C42, 0x3C43))
            f.put(self._sym("ItemBindingSavedX"), 0x01)  # Not Feather -> Field Map X
            _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
            self.assertEqual(self._x_hud_words(f), FIELD_MAP_X)

            # 8. Horse ($09): Bombs on Y must NOT show (blank $20AA), Bow on Y DOES show ($0001)
            f.put(0x02B2, 0x09)
            f.put(0x7EF3CC, 0x00)
            f.put(0x0202, 0x04)  # Bombs
            _run_until(f, hud_item, db=0x0D, m16=True, x16=True)
            self.assertEqual(f.cpu.x & 0xFFFF, 0x0000)
            _run_until(f, hud_box, db=0x0D)
            self.assertEqual(self._y_hud_words(f), (0x20AA, 0x20AA, 0x20AA, 0x20AA))
            f.put(0x0202, 0x01)  # Bow
            _run_until(f, hud_item, db=0x0D, m16=True, x16=True)
            self.assertEqual(f.cpu.x & 0xFFFF, 0x0001)

            # 9. Deku ($01): X=Nut Flash, Y=Bubble
            f.put(0x02B2, 0x01)
            f.put(self._sym("DekuVillageQuestFlags"), 0x00)
            _run_until(f, hud_box, db=0x0D)
            _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
            self.assertEqual(self._x_hud_words(f), (0x2921, 0x2922, 0x353B, 0x353C))
            self.assertEqual(self._y_hud_words(f), (0x3D38, 0x3D3A, 0x3D32, 0x3D33))

            # 10. Zora ($02) outside Jabu: X=Barrier ($2D21..$2D3C), Y=Fin ($2D38..$2D33)
            f.put(0x02B2, 0x02)
            f.put(0x1B, 0x00)
            _run_until(f, hud_box, db=0x0D)
            _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
            self.assertEqual(self._x_hud_words(f), (0x2D21, 0x2D22, 0x2D3B, 0x2D3C))
            self.assertEqual(self._y_hud_words(f), (0x2D38, 0x2D3A, 0x2D32, 0x2D33))

            # 11. Jabu Room Zora Switch Hook ($0202=$20 / SwitchHookCol21Owned=1 in room $0131) shows Switch Hook instead of Fin
            f.put(0x02B2, 0x02)
            f.put(0x1B, 0x01)
            f.word(0xA0, 0x0131)
            f.put(self._sym("SwitchHookCol21Owned"), 0x01)
            f.put(0x0202, 0x20)
            _run_until(f, hud_item, db=0x0D, m16=True, x16=True)
            self.assertEqual(f.cpu.x & 0xFFFF, 0x0020)
            f.put(self._sym("ItemBindingSavedX"), 0x20)
            f.put(0x0202, 0x04)
            _run_until(f, hud_item, db=0x0D, m16=True, x16=True)
            self.assertEqual(f.cpu.x & 0xFFFF, 0x0020)
            f.put(self._sym("ItemBindingSavedX"), 0x01)
            f.put(0x0202, 0x20)
            f.put(0x1B, 0x00)
            _run_until(f, hud_item, db=0x0D, m16=True, x16=True)
            self.assertEqual(f.cpu.x & 0xFFFF, 0x0000)
            _run_until(f, hud_box, db=0x0D)
            self.assertEqual(self._y_hud_words(f), (0x2D38, 0x2D3A, 0x2D32, 0x2D33))
        finally:
            f.close()

    def test_nmi_header_and_action_chr_dirty_cache(self) -> None:
        f = self._fx()
        try:
            f.put(0x02B2, 0x03)  # Wolf (x=1 Howl, y=$D Restored Shovel)
            f.put(self._sym("HudChrCache"), 0x00)
            f.put(self._sym("HudActionChrCache"), 0x00)
            f.put(self._sym("JournalIconChrCache"), 0x01)

            # Frame 1 gameplay NMI: headers ($7FF0 32 B) + Wolf Howl ($7908/$79D8) + Wolf Shovel ($79C0/$79D0/$7990)
            res = _run_until(
                f,
                self._sym("FormHud_NmiUpload_Long"),
                db=0x00,
                m16=False,
                x16=True,
                x=0x1234,
                y=0x5678,
            )
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.cpu.x & 0xFFFF, 0x1234, "X register not preserved")
            self.assertEqual(f.cpu.y & 0xFFFF, 0x5678, "Y register not preserved")
            self.assertTrue(f.cpu.mf, "M=8 not preserved")
            self.assertFalse(f.cpu.xf, "X=16 not preserved")
            self.assertEqual(f.get(self._sym("HudChrCache")) & 0x04, 0x04)
            self.assertEqual(f.get(self._sym("HudActionChrCache")), 0x1D)
            self.assertEqual(f.get(self._sym("JournalIconChrCache")), 0x00, "X upload must invalidate JournalIconChrCache")
            vram_addrs = [va for va, _, _, _ in f.dma_transfers]
            self.assertNotIn(0x7970, vram_addrs, "Must never overwrite Cursor C4 $12E/$12F at VRAM $7970")
            self.assertNotIn(0x7640, vram_addrs, "Must never overwrite dialogue border $0C8 at VRAM $7640")
            self.assertEqual(
                [(va, sz) for va, _, sz, _ in f.dma_transfers],
                [(0x7FF0, 32), (0x7908, 32), (0x79D8, 32), (0x79C0, 16), (0x79D0, 16), (0x7990, 32)],
            )
            self.assertEqual(f.dma_transfers[0][3], self.payload[0:32])
            self.assertEqual(f.dma_transfers[1][3] + f.dma_transfers[2][3], self.payload[32:96])
            shovel_off = 32 + 12 * 64
            self.assertEqual(b"".join(tr[3] for tr in f.dma_transfers[3:]), self.payload[shovel_off : shovel_off + 64])

            # Frame 2 same form: ZERO DMA transfers!
            f.dma_transfers.clear()
            _run_until(f, self._sym("FormHud_NmiUpload_Long"), db=0x00, m16=False, x16=True)
            self.assertEqual(f.dma_transfers, [])

            # Switch to Deku ($01): uploads Nut Flash + Bubble
            f.put(0x02B2, 0x01)
            f.put(self._sym("JournalIconChrCache"), 0x01)
            _run_until(f, self._sym("FormHud_NmiUpload_Long"), db=0x00, m16=False, x16=True)
            self.assertEqual(f.get(self._sym("HudActionChrCache")), 0x23)
            self.assertEqual(f.get(self._sym("JournalIconChrCache")), 0x00)
            self.assertEqual(
                [(va, sz) for va, _, sz, _ in f.dma_transfers],
                [(0x7908, 32), (0x79D8, 32), (0x79C0, 16), (0x79D0, 16), (0x7990, 32)],
            )
            self.assertEqual(f.dma_transfers[0][3] + f.dma_transfers[1][3], self.payload[96:160])
            self.assertEqual(b"".join(tr[3] for tr in f.dma_transfers[2:]), self.payload[160:224])

            # Switch to Moosh ($07): X reuses MapGFX ($136/$137/$146/$147 -> 0 X DMA, keeps JournalIconChrCache), uploads Flutter (ID 7) to Y
            f.dma_transfers.clear()
            f.put(0x02B2, 0x07)
            f.put(self._sym("JournalIconChrCache"), 0x01)
            _run_until(f, self._sym("FormHud_NmiUpload_Long"), db=0x00, m16=False, x16=True)
            self.assertEqual(f.get(self._sym("HudActionChrCache")), 0xE7)
            self.assertEqual(f.get(self._sym("JournalIconChrCache")), 0x01, "Field Map X must preserve JournalIconChrCache")
            flutter_off = 32 + 6 * 64
            self.assertEqual([(va, sz) for va, _, sz, _ in f.dma_transfers], [(0x79C0, 16), (0x79D0, 16), (0x7990, 32)])
            self.assertEqual(b"".join(tr[3] for tr in f.dma_transfers), self.payload[flutter_off : flutter_off + 64])
        finally:
            f.close()

    def test_equipment_song_select_updates_item_binding_menu_y(self) -> None:
        txt = (ROOT / "Menu" / "menu_equipment.asm").read_text(encoding="utf-8")
        m = re.search(r"LDA\.b #\$0D : STA\.w \$0202[^\n]*\n\s*STA\.l ItemBindingMenuY", txt)
        self.assertIsNotNone(m, "Menu_Equipment_Select must sync ItemBindingMenuY when equipping Ocarina")

    def test_compiled_jsl_hooks_emitted_in_rom(self) -> None:
        checks = [
            ("HUD_NMIUpload", 0x160, "FormHud_NmiUpload_Long"),
            ("HUD_CodexCells", 0x160, "FormHud_TryDrawX_Long"),
        ]
        for caller, span, callee in checks:
            start = _lorom_pc(self._sym(caller))
            target_fast = (self._sym(callee) | 0x800000).to_bytes(3, "little")
            jsl_bytes = b"\x22" + target_fast
            slice_bytes = self.rom[start : start + span]
            self.assertIn(
                jsl_bytes,
                slice_bytes,
                f"Expected JSL {callee}|$800000 ({jsl_bytes.hex()}) inside {caller}",
            )

    def test_zora_fin_swipe_frog_sword_disabled_and_lw_switch_hook(self) -> None:
        f = self._fx()
        try:
            sw = self._sym("LinkItem_CheckForSwordSwing_Masks")
            # Zora ($02): B triggers Fin Swipe melee ($ZoraSwipe_Timer=10) and returns $10 (blocks vanilla sword)
            f.put(0x02B2, 0x02)
            f.put(0x7E00F4, 0x80)  # Fresh B press
            f.put(0xF4, 0x80)
            f.put(0x3B, 0x00)
            f.put(0x11, 0x00); f.put(0x6C, 0x00); f.put(0x5D, 0x00)
            f.put(self._sym("ZoraSwipe_Timer"), 0)
            f.put(self._sym("ZoraSwipe_CD"), 0)
            _run_until(f, sw, db=0x07)
            self.assertEqual(f.cpu.a & 0xFF, 0x10, "Zora B must suppress vanilla sword")
            self.assertEqual(f.get(self._sym("ZoraSwipe_Timer")), 10)
            self.assertEqual(f.get(self._sym("FormAnim_Pose")), 0x13)

            # Frog ($0C): B suppresses vanilla sword (returns $10) without starting swipe
            f.put(0x02B2, 0x0C)
            f.put(0xF4, 0x80)
            f.put(self._sym("ZoraSwipe_Timer"), 0)
            _run_until(f, sw, db=0x07)
            self.assertEqual(f.cpu.a & 0xFF, 0x10, "Frog B must disable sword")
            self.assertEqual(f.get(self._sym("ZoraSwipe_Timer")), 0)

            # Goron ($0B): B triggers punch combo and suppresses vanilla sword (returns $10)
            f.put(0x02B2, 0x0B)
            f.put(0xF4, 0x80)
            f.put(0x7ECF00, 0)
            _run_until(f, sw, db=0x07)
            self.assertEqual(f.cpu.a & 0xFF, 0x10, "Goron B must disable vanilla sword and punch")
            self.assertEqual(f.get(0x7ECF00), 14, "Goron B punch must arm 14-frame Goron_PunchTimer")

            # Bunny ($04) retains vanilla Sword swing ($3B & $10)
            for keep_form in (0x04,):
                f.put(0x02B2, keep_form)
                f.put(0x3B, 0x00)
                _run_until(f, sw, db=0x07)
                self.assertEqual(f.cpu.a & 0xFF, 0x00, f"Form ${keep_form:02X} should allow vanilla sword")

            # Light World vs Eon Abyss Switch Hook 4BPP NMI Upload
            lw_claw = (ROOT / "Data/graphics/items/switch_hook_claw_lw.4bpp").read_bytes()
            ab_claw = (ROOT / "Data/graphics/items/switch_hook_claw.4bpp").read_bytes()
            for saved_world, expected in ((0x00, lw_claw), (0x40, ab_claw)):
                f.put(0x10, 0x07); f.put(0x07F8, 0xA5); f.put(0x0268, 0x00)
                f.put(0x0C4A, 0x1F); f.put(0x0C72, 0x00)  # Vertical Up open (frame 0)
                f.put(0x7EF3CA, saved_world)
                f.dma_transfers.clear()
                _run_until(f, self._sym("Col21Items_NmiUpload"), db=0x00, m16=False, x16=True)
                self.assertEqual([(va, sz) for va, _, sz, _ in f.dma_transfers], [(0x4090, 64), (0x4190, 64)])
                self.assertEqual(f.dma_transfers[0][3] + f.dma_transfers[1][3], expected[0:128])
        finally:
            f.close()


if __name__ == "__main__":
    unittest.main()
