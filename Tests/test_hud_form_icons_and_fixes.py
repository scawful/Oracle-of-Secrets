#!/usr/bin/env python3
"""Compiled 65816 LakeSNES tests for Option 2 Gameplay HUD, 8 HUD/X-Bind bug fixes,
and 8-form Phantom Shield fix in Items/heavy_sword.asm.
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

from _lakesnes_cache import find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402
from test_mask_abilities_phase2 import NmiDmaFixture, _parse_sym, _resolve_rom_and_sym, _run_until  # noqa: E402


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
        if len(cls.payload) != 800:
            raise AssertionError(f"Expected 800 B hud_form_icons.2bpp, got {len(cls.payload)}")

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

    def test_hud_tilemap_has_xy_headers_at_cols_24_and_27(self) -> None:
        # HUD_Tilemap+$24 ($0DFE9B) = row 0 cols 18..29 -> col 24 is +6 words, col 27 is +9 words
        base = _lorom_pc(0x0DFE9B)
        col24 = int.from_bytes(self.rom[base + 12 : base + 14], "little")
        col27 = int.from_bytes(self.rom[base + 18 : base + 20], "little")
        self.assertEqual(col24, 0x29FE, f"Expected Col 24 = $29FE ('X'), got ${col24:04X}")
        self.assertEqual(col27, 0x29FF, f"Expected Col 27 = $29FF ('Y'), got ${col27:04X}")

    def test_heavy_sword_shield_level_eliminates_all_phantom_shields(self) -> None:
        shieldless = {0x01, 0x03, 0x05, 0x07, 0x09, 0x0A, 0x0C, 0x0D, 0x0E}
        shielded = {0x00, 0x02, 0x04, 0x06, 0x08, 0x0B}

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

            # Human + Heavy Sword equipped (broken heavy sword requires Sword==1) must still report 0
            f.put(0x02B2, 0x00)
            f.put(0x7EF359, 0x01)
            f.put(self._sym("SwordSlotFlags"), 0x03)  # HeavyOwned | HeavyEquipped
            _run_until(f, self._sym("HeavySword_ShieldLevel"), db=0x05)
            self.assertEqual(f.cpu.a & 0xFF, 0x00)
            self.assertTrue(f.cpu.z)
        finally:
            f.close()

    def test_item_bindings_admitted_fixes_moosh_mermaid_farore_stone(self) -> None:
        f = self._fx()
        try:
            map_press = self._sym("ItemBindings_MapPress")
            f.put(self._sym("ItemBindingSavedVersion"), 0x01)
            f.put(self._sym("ItemBindingSavedX"), 0x01)  # Bow
            f.put(0x7EF340, 0x02)                         # Owned Bow+Arrows
            f.put(0xF6, 0x40)

            # Admitted forms suppress field map X when Bow is bound to X: Human($00), Minish($05), GBC($06), Farore($0A), Mermaid($0E)
            for form in (0x00, 0x05, 0x06, 0x0A, 0x0E):
                f.put(0x02B2, form)
                f.put(0x55, 0x00)
                _run_until(f, map_press, db=0x02)
                self.assertEqual(f.cpu.a & 0xFF, 0x00, f"Form ${form:02X} failed to admit X item")

            # Moosh ($07) must NOT admit X items -> X opens field map cleanly ($40)
            f.put(0x02B2, 0x07)
            _run_until(f, map_press, db=0x02)
            self.assertEqual(f.cpu.a & 0xFF, 0x40, "Moosh ($07) must not claim X items")

            # Stone Mask ($55 != 0) on $00/$06/$0E must NOT dead-zone X -> X opens field map ($40)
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

            # 2. Mermaid ($0E) + Stone ($55=1, Stone Mask owned): Y=Stone Mask ($30B4..), X=blank ($20AA)
            f.put(0x02B2, 0x0E)
            f.put(0x55, 0x01)
            f.put(0x7EF352, 0x01)
            _run_until(f, hud_box, db=0x0D)
            _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
            self.assertEqual(self._y_hud_words(f), (0x30B4, 0x30B5, 0x30C4, 0x30C5))
            self.assertEqual(self._x_hud_words(f), (0x20AA, 0x20AA, 0x20AA, 0x20AA))

            # 3. Mermaid ($0E) & Farore ($0A) without Stone: X=Bow, Y=Bombs
            f.put(0x55, 0x00)
            for form in (0x0A, 0x0E):
                f.put(0x02B2, form)
                _run_until(f, hud_box, db=0x0D)
                _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
                self.assertEqual(self._y_hud_words(f), (0x2CB2, 0x2CB3, 0x2CC2, 0x6CC2))
                self.assertEqual(self._x_hud_words(f), (0x28BA, 0x28BB, 0x28CA, 0x28CB))

            # 4. Wolf ($03): X=Howl ($12E/$12F/$132/$133), Y=vanilla Shovel ($30D0..), item ID == 0 (no ammo)
            f.put(0x02B2, 0x03)
            _run_until(f, hud_item, db=0x0D, m16=True, x16=True)
            self.assertEqual(f.cpu.x & 0xFFFF, 0x0000)
            _run_until(f, hud_box, db=0x0D)
            _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
            self.assertEqual(self._y_hud_words(f), (0x30D0, 0x20D1, 0x30E0, 0x30E1))
            self.assertEqual(self._x_hud_words(f), (0x312E, 0x2D2F, 0x3132, 0x2D33))

            # 5. Moosh ($07): Y=Flutter ($2D38/$2D3A/$2CC8/$2CCD), X=blank ($20AA), item ID == 0
            f.put(0x02B2, 0x07)
            _run_until(f, hud_item, db=0x0D, m16=True, x16=True)
            self.assertEqual(f.cpu.x & 0xFFFF, 0x0000)
            _run_until(f, hud_box, db=0x0D)
            _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
            self.assertEqual(self._y_hud_words(f), (0x2D38, 0x2D3A, 0x2CC8, 0x2CCD))
            self.assertEqual(self._x_hud_words(f), (0x20AA, 0x20AA, 0x20AA, 0x20AA))

            # 6. Bunny Hood ($04): X=Leap (Pal 2,2,7,7), Y=blank ($20AA)
            f.put(0x02B2, 0x04)
            _run_until(f, hud_box, db=0x0D)
            _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
            self.assertEqual(self._y_hud_words(f), (0x20AA, 0x20AA, 0x20AA, 0x20AA))
            self.assertEqual(self._x_hud_words(f), (0x292E, 0x292F, 0x3D32, 0x3D33))

            # 7. Fierce Deity ($0D): X=Feather when Feather on X, Y=Tempest ($2D38..)
            f.put(0x02B2, 0x0D)
            f.put(self._sym("ItemBindingSavedX"), 0x11)  # Feather
            _run_until(f, hud_box, db=0x0D)
            _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
            self.assertEqual(self._y_hud_words(f), (0x2D38, 0x2D3A, 0x2CC8, 0x2CCD))
            self.assertEqual(self._x_hud_words(f), (0x2840, 0x2841, 0x3C42, 0x3C43))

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

            # 9. Deku ($01): X=Nut Flash ($292E/$292F/$3532/$3533), Y=Bubble ($3D38/$3D3A/$3CC8/$3CCD)
            f.put(0x02B2, 0x01)
            f.put(self._sym("DekuVillageQuestFlags"), 0x00)
            _run_until(f, hud_box, db=0x0D)
            _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
            self.assertEqual(self._x_hud_words(f), (0x292E, 0x292F, 0x3532, 0x3533))
            self.assertEqual(self._y_hud_words(f), (0x3D38, 0x3D3A, 0x3CC8, 0x3CCD))

            # 10. Zora ($02) outside Jabu: X=Barrier ($2D2E..$2D33), Y=Fin ($2D38..$2CCD)
            f.put(0x02B2, 0x02)
            f.put(0x1B, 0x00)
            _run_until(f, hud_box, db=0x0D)
            _run_until(f, hud_codex, db=0x0D, m16=True, x16=True)
            self.assertEqual(self._x_hud_words(f), (0x2D2E, 0x2D2F, 0x2D32, 0x2D33))
            self.assertEqual(self._y_hud_words(f), (0x2D38, 0x2D3A, 0x2CC8, 0x2CCD))

            # 11. Jabu Room Zora Switch Hook ($0202=$20 / SwitchHookCol21Owned=1 in room $0131) shows Switch Hook instead of Fin
            f.put(0x02B2, 0x02)
            f.put(0x1B, 0x01)
            f.word(0xA0, 0x0131)
            f.put(self._sym("SwitchHookCol21Owned"), 0x01)
            f.put(0x0202, 0x20)
            _run_until(f, hud_item, db=0x0D, m16=True, x16=True)
            self.assertEqual(f.cpu.x & 0xFFFF, 0x0020)
            # Jabu Zora with Switch Hook on X and Bombs on Y still resolves Y item to Switch Hook ($0020), not Bombs ($0004)
            f.put(self._sym("ItemBindingSavedX"), 0x20)
            f.put(0x0202, 0x04)
            _run_until(f, hud_item, db=0x0D, m16=True, x16=True)
            self.assertEqual(f.cpu.x & 0xFFFF, 0x0020)
            f.put(self._sym("ItemBindingSavedX"), 0x01)
            f.put(0x0202, 0x20)
            # Leaving Jabu switches Zora Y back to Fin/Dive (item ID 0 -> $2D38..)
            f.put(0x1B, 0x00)
            _run_until(f, hud_item, db=0x0D, m16=True, x16=True)
            self.assertEqual(f.cpu.x & 0xFFFF, 0x0000)
            _run_until(f, hud_box, db=0x0D)
            self.assertEqual(self._y_hud_words(f), (0x2D38, 0x2D3A, 0x2CC8, 0x2CCD))
        finally:
            f.close()

    def test_nmi_header_and_action_chr_dirty_cache(self) -> None:
        f = self._fx()
        try:
            f.put(0x02B2, 0x03)  # Wolf (x=1 Howl, y=0 vanilla Shovel)
            f.put(self._sym("HudChrCache"), 0x00)
            f.put(self._sym("HudActionChrCache"), 0x00)

            # Frame 1 gameplay NMI: headers (32 B -> $7FF0) + Wolf Howl (32 B -> $7970, 32 B -> $7990)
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
            self.assertEqual(f.get(self._sym("HudActionChrCache")), 0x10)
            self.assertEqual(
                [(va, sz) for va, _, sz, _ in f.dma_transfers],
                [(0x7FF0, 32), (0x7970, 32), (0x7990, 32)],
            )
            self.assertEqual(f.dma_transfers[0][3], self.payload[0:32])
            self.assertEqual(f.dma_transfers[1][3] + f.dma_transfers[2][3], self.payload[32:96])

            # Frame 2 same form: ZERO DMA transfers!
            f.dma_transfers.clear()
            _run_until(f, self._sym("FormHud_NmiUpload_Long"), db=0x00, m16=False, x16=True)
            self.assertEqual(f.dma_transfers, [])

            # Switch to Deku ($01): uploads Nut Flash ($12E/$12F/$132/$133) + Bubble ($138/$13A/$0C8/$0CD)
            f.put(0x02B2, 0x01)
            _run_until(f, self._sym("FormHud_NmiUpload_Long"), db=0x00, m16=False, x16=True)
            self.assertEqual(f.get(self._sym("HudActionChrCache")), 0x23)
            self.assertEqual(
                [(va, sz) for va, _, sz, _ in f.dma_transfers],
                [(0x7970, 32), (0x7990, 32), (0x79C0, 16), (0x79D0, 16), (0x7640, 16), (0x7668, 16)],
            )
            self.assertEqual(f.dma_transfers[0][3] + f.dma_transfers[1][3], self.payload[96:160])
            y_bytes = b"".join(tr[3] for tr in f.dma_transfers[2:])
            self.assertEqual(y_bytes, self.payload[160:224])
        finally:
            f.close()

    def test_equipment_song_select_updates_item_binding_menu_y(self) -> None:
        txt = (ROOT / "Menu" / "menu_equipment.asm").read_text(encoding="utf-8")
        m = re.search(r"LDA\.b #\$0D : STA\.w \$0202[^\n]*\n\s*STA\.l ItemBindingMenuY", txt)
        self.assertIsNotNone(m, "Menu_Equipment_Select must sync ItemBindingMenuY when equipping Ocarina")

    def test_compiled_jsl_hooks_emitted_in_rom(self) -> None:
        checks = [
            ("HUD_NMIUpload", 0x160, "FormHud_NmiUpload_Long"),
            ("HUD_CodexCells", 0x120, "FormHud_TryDrawX_Long"),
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


if __name__ == "__main__":
    unittest.main()
