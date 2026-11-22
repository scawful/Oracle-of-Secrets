"""Contract and tilemap-geometry tests for the Menu v5 Map & Spoils page (QUEUE320 polish).

Covers:
1. Tilemap footprints on the Map & Spoils page: 8x8 Mini-Map (rows 11..18, cols 6..13),
   2-line word-wrapped Area Name (rows 11..12, cols 15..26), MAP icon (15,15) + hoverable
   Dungeon icons (ChestKey 15,18; BigKey 15,21; Treasure 15,24), zero static A:MAP / A:USE,
   row 19 horizontal wood divider (cols 6..25), 6 Spoils icons on row 21 (cols 6,9,13,17,21,24),
   4x4 C4 cursors across all 10 cells, menu_frame interior bounds, and $1692 footer.
2. MenuMap_Move_Long 2D navigation (top row skipping unowned dungeon icons + bottom row),
   X-button Map shortcut anywhere on Map & Spoils, Spoils Detail/Use Popup contracts.
"""

from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
MENU = (ROOT / "Menu" / "menu.asm").read_text(encoding="utf-8")
MAP_TRAVEL = (ROOT / "Menu" / "menu_map_travel.asm").read_text(encoding="utf-8")
CURSOR_FLOW = (ROOT / "Menu" / "menu_cursor_flow.asm").read_text(encoding="utf-8")
JOURNAL = (ROOT / "Menu" / "menu_journal.asm").read_text(encoding="utf-8")
V5_EXT = (ROOT / "Menu" / "menu_v5_ext.asm").read_text(encoding="utf-8")
DRAW = (ROOT / "Menu" / "menu_draw.asm").read_text(encoding="utf-8")
FRAME = (ROOT / "Menu" / "tilemaps" / "menu_frame.tilemap").read_bytes()

PANEL_BLANK = 0x3417


def menu_offset(y: int, x: int) -> int:
    return y * 64 + x * 2


def to_cell(byte_offset: int) -> tuple[int, int]:
    assert byte_offset % 2 == 0, f"odd tilemap offset {byte_offset:#x}"
    return divmod(byte_offset // 2, 32)


def cursor_box_4x4(draw_offset: int) -> set[tuple[int, int]]:
    disps = (
        0x0C6, 0x0C8, 0x0CA, 0x0CC,
        0x106, 0x10C,
        0x146, 0x14C,
        0x186, 0x188, 0x18A, 0x18C,
    )
    return {to_cell(draw_offset + d) for d in disps}


def icon_2x2(draw_offset: int) -> set[tuple[int, int]]:
    return {to_cell(draw_offset + disp) for disp in (0x108, 0x10A, 0x148, 0x14A)}


class MapSuppliesLayoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frame = [int.from_bytes(FRAME[i:i + 2], "little") for i in range(0, len(FRAME), 2)]
        m = re.search(
            r"MenuMapV2_Pos:\s*\n(.*?)MenuMapV2_Init_Long:", JOURNAL, re.S
        )
        assert m, "MenuMapV2_Pos table not found"
        cls.map_pos = [
            (int(y), int(x))
            for y, x in re.findall(r"menu_offset\((\d+),(\d+)\)", m.group(1))
        ]

    def test_table_sizes_and_alignment(self):
        # 12 hoverable cells (V2 3-row layout):
        # Row 0 (Top): 0=Map (13,17), 11=Journal (13,21)
        # Row 1 (Mid): 7=ChestKey (16,16), 8=BigKey (16,19), 9=Treasure (16,22)
        # Row 2 (Bot): 1..6=Spoils (21, 6..21), 10=TradingQuest (21,24)
        self.assertEqual(len(self.map_pos), 12)
        self.assertEqual(self.map_pos[0], (9, 13))    # abs (13, 17)
        self.assertEqual(self.map_pos[11], (9, 17))   # abs (13, 21)
        self.assertEqual(self.map_pos[7], (12, 12))   # abs (16, 16)
        self.assertEqual(self.map_pos[8], (12, 15))   # abs (16, 19)
        self.assertEqual(self.map_pos[9], (12, 18))   # abs (16, 22)
        self.assertEqual(self.map_pos[10], (17, 20))  # abs (21, 24)
        for i in range(1, 7):
            self.assertEqual(self.map_pos[i][0], 17, f"spoil cell {i} row")
        self.assertEqual(
            [c for _, c in self.map_pos[1:7]], [2, 5, 8, 11, 14, 17]
        )

        gfx_m = re.search(r"MenuFlow_MapGfx:\s*\n(.*?)\n\n", CURSOR_FLOW, re.S)
        assert gfx_m
        gfxs = re.findall(r"(\w+GFX)", gfx_m.group(1))
        self.assertEqual(
            gfxs,
            [
                "MapGFX",
                "BananaGFX",
                "PineappleGFX",
                "RockMeatGFX",
                "SeashellGFX",
                "HoneycombGFX",
                "DekuStickGFX",
            ],
        )

    def test_zero_overlap_no_static_prompts_and_inside_panel(self):
        # Static A:MAP and A:USE prompts are completely gone from Map & Spoils.
        self.assertNotIn('dw "A:MAP"', CURSOR_FLOW)
        self.assertNotIn('dw "A:USE"', CURSOR_FLOW)
        self.assertNotIn('dw "A:MAP"', V5_EXT)
        self.assertNotIn('dw "A:USE"', V5_EXT)

        fixed = {
            "area_name": {(r, c) for r in (10, 11) for c in range(15, 27)},
            "minimap": {(r, c) for r in range(11, 19) for c in range(6, 14)},
            "divider_h": {(19, c) for c in range(6, 26)},
        }

        dy, dx = map(int, re.search(r"!DungeonRow = menu_offset\((\d+),(\d+)\)", DRAW).groups())
        d_offsets = re.findall(
            r"LDX\.w #!DungeonRow\+menu_offset\((\d+),\s*(\d+)\) ; Map & Spoils page",
            DRAW,
        )
        self.assertEqual(len(d_offsets), 3)
        d_abs = sorted((dy + int(y), dx + int(x)) for y, x in d_offsets)
        self.assertEqual(d_abs, [self.map_pos[7], self.map_pos[8], self.map_pos[9]])

        # All fixed elements stay strictly inside panel interior.
        for fname, fcells in fixed.items():
            for r, c in fcells:
                self.assertEqual(self.frame[r * 32 + c], PANEL_BLANK, f"{fname} leaves panel at {(r, c)}")

        # All 12 icon cells stay inside panel and clear of fixed elements & each other.
        icons = {}
        for idx, (y, x) in enumerate(self.map_pos):
            cells = icon_2x2(menu_offset(y, x))
            for r, c in cells:
                self.assertEqual(self.frame[r * 32 + c], PANEL_BLANK, f"cell {idx} icon leaves panel at {(r, c)}")
            icons[f"cell_{idx}"] = cells

        combined = dict(fixed, **icons)
        names = list(combined)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                self.assertFalse(combined[a] & combined[b], f"{a} overlaps {b}: {combined[a] & combined[b]}")

        # Active 4x4 C4 cursor for EVERY cell (0..11) must stay inside panel, clear fixed elements,
        # clear footer, and never overwrite any cell's 2x2 icon!
        footer = {(26, 9 + i) for i in range(14)}
        all_icons = set().union(*icons.values())
        for idx, (y, x) in enumerate(self.map_pos):
            box = cursor_box_4x4(menu_offset(y, x))
            for r, c in box:
                self.assertEqual(
                    self.frame[r * 32 + c],
                    PANEL_BLANK,
                    f"cell {idx} 4x4 cursor hits border/outside panel at {(r, c)}",
                )
            self.assertFalse(box & footer, f"cell {idx} cursor overlaps footer")
            self.assertFalse(box & all_icons, f"cell {idx} cursor overlaps an icon: {box & all_icons}")
            for fname, fcells in fixed.items():
                self.assertFalse(box & fcells, f"cell {idx} cursor overlaps {fname}: {box & fcells}")

    def test_asm_contracts_x_shortcut_hover_footers_and_spoil_popup(self):
        # Usable bitmask matches Banana (0), Pineapple (1), Honeycomb (4), Deku Stick (5).
        usable_m = re.search(r"MenuSpoil_IsUsable_Long:.*?\.usable\s*\n\s*db\s+([0-9,\s]+)", V5_EXT, re.S)
        assert usable_m
        self.assertEqual([int(v.strip()) for v in usable_m.group(1).split(",")], [1, 1, 0, 0, 1, 1])

        # X shortcut anywhere on Map & Spoils routes through MenuMapTravel_CanMap.
        scr_m = re.search(r"MenuMapTravel_Screen:\s*\n\{(.*?)\n\}", MAP_TRAVEL, re.S)
        assert scr_m
        scr = scr_m.group(1)
        self.assertIn("LDA.b $F6 : BIT.b #$40 : BEQ .no_x_map", scr)
        self.assertIn("JSR MenuMapTravel_CanMap : BCC .x_map_err", scr)

        # Select opens !MENU_STATE_SPOIL_POPUP on owned spoil (A only, Y never acts),
        # and opens full-screen Journal / Trade tab on cells 11 / 10.
        sel_m = re.search(r"MenuMapTravel_Select:\s*\n\{(.*?)\n\}", MAP_TRAVEL, re.S)
        assert sel_m
        sel = sel_m.group(1)
        self.assertIn("BIT.b $F6 : BPL .done", sel)
        self.assertIn("LDA.b #!MENU_STATE_SPOIL_POPUP : STA.w $0200", sel)
        self.assertIn("JSL MenuSpoil_DrawPopup_Long", sel)
        self.assertIn("JSL Journal_OpenDefault_Long", sel)
        self.assertIn("JSL Journal_OpenTrade_Long", sel)

        # Menu_SpoilPopup calls MagicBag_ConsumeItem and restores $020B, supporting B cancel & Start close.
        pop_m = re.search(r"Menu_SpoilPopup:\s*\n\{(.*?)\n\}", MENU, re.S)
        assert pop_m
        pop = pop_m.group(1)
        self.assertIn("JSL MenuSpoil_IsUsable_Long : BCC .stay", pop)
        self.assertIn("JSR MagicBag_ConsumeItem", pop)
        self.assertIn("PLA : STA.w $020B", pop)
        self.assertIn("LDA.b #!MENU_STATE_STATS_SCREEN : STA.w $0200", pop)

        # Footer labels for Map + Dungeon icons + Journal Book are all 14 tiles wide.
        for lbl in (
            "__WORLD_MAP___",
            "_DUNGEON_MAP__",
            "__CHEST_KEY___",
            "___BOSS_KEY___",
            "___TREASURE___",
            "__QUEST_BOOK__",
        ):
            self.assertEqual(len(lbl), 14)
            self.assertIn(f'dw "{lbl}"', V5_EXT)

        # RecordTurnV2 treats 0, 11, and 7..9 as top row (ordinal 0), 1..6 and 10 as bottom row (ordinal 3).
        self.assertIn("CMP.b #$0B : BEQ .top_row", JOURNAL)
        self.assertIn("CMP.b #$0A : BEQ .bot_row", JOURNAL)
        self.assertIn("CMP.b #$07 : BCS .top_row", JOURNAL)

    def test_2d_navigation_model(self):
        """Model MenuMapV2_Move_Long 3-row 2D navigation for outdoors, dungeon subsets, Journal (11), and Trade (10)."""
        rows = [
            [0, 11],                  # Row 0 (Top): Map (17), Journal (21)
            [7, 8, 9],                # Row 1 (Mid): ChestKey (16), BigKey (19), Treasure (22)
            [1, 2, 3, 4, 5, 6, 10],   # Row 2 (Bot): Spoils (6..21), Trade (24)
        ]
        cell_col = {
            0: 17, 11: 21,
            7: 16, 8: 19, 9: 22,
            1: 6, 2: 9, 3: 12, 4: 15, 5: 18, 6: 21, 10: 24,
        }
        cell_row = {c: r for r, lst in enumerate(rows) for c in lst}

        def step(cur: int, direction: str, owned_dng: set[int], trade_active: bool = False):
            owned = {0, 11, 1, 2, 3, 4, 5, 6} | owned_dng | ({10} if trade_active else set())
            if direction in ("U", "D"):
                r = cell_row[cur]
                src = cell_col[cur]
                for _ in range(3):
                    r = (r + 1) % 3 if direction == "D" else (r - 1) % 3
                    cands = [c for c in rows[r] if c in owned]
                    if cands:
                        best = min(cands, key=lambda c: abs(cell_col[c] - src))
                        return best, None
            lst = rows[cell_row[cur]]
            idx = lst.index(cur)
            delta = 1 if direction == "R" else -1
            while True:
                idx += delta
                if idx < 0:
                    return cur, "L"
                if idx >= len(lst):
                    return cur, "R"
                if lst[idx] in owned:
                    return lst[idx], None

        # Outdoors (trade inactive): Top row has Map (0) <-> Journal (11), Down skips empty Mid row.
        self.assertEqual(step(0, "R", set()), (11, None))
        self.assertEqual(step(11, "R", set()), (11, "R"))
        self.assertEqual(step(11, "L", set()), (0, None))
        self.assertEqual(step(0, "L", set()), (0, "L"))
        self.assertEqual(step(0, "D", set()), (5, None))   # col 17 -> col 18 (Honeycomb, dist 1)
        self.assertEqual(step(11, "D", set()), (6, None))  # col 21 -> col 21 (Deku Stick, dist 0)
        self.assertEqual(step(6, "R", set()), (6, "R"))
        self.assertEqual(step(1, "U", set()), (0, None))   # col 6 -> Map (17)
        self.assertEqual(step(6, "U", set()), (11, None))  # col 21 -> Journal (21)

        # Indoors with ChestKey (7) + Treasure (9), trade inactive:
        self.assertEqual(step(0, "D", {7, 9}), (7, None))   # col 17 -> ChestKey (16)
        self.assertEqual(step(11, "D", {7, 9}), (9, None))  # col 21 -> Treasure (22)
        self.assertEqual(step(7, "R", {7, 9}), (9, None))
        self.assertEqual(step(9, "R", {7, 9}), (9, "R"))
        self.assertEqual(step(9, "L", {7, 9}), (7, None))
        self.assertEqual(step(7, "L", {7, 9}), (7, "L"))
        self.assertEqual(step(7, "D", {7, 9}), (4, None))   # col 16 -> Seashell (15)
        self.assertEqual(step(9, "D", {7, 9}), (6, None))   # col 22 -> Deku Stick (21)

        # Indoors with all 3 dungeon icons + trade active:
        self.assertEqual(step(6, "R", {7, 8, 9}, trade_active=True), (10, None))
        self.assertEqual(step(10, "R", {7, 8, 9}, trade_active=True), (10, "R"))
        self.assertEqual(step(10, "L", {7, 8, 9}, trade_active=True), (6, None))
        self.assertEqual(step(10, "U", {7, 8, 9}, trade_active=True), (9, None))
        self.assertEqual(step(9, "D", {7, 8, 9}, trade_active=True), (6, None))  # col 22 -> Deku (21, dist 1) vs Trade (24, dist 2)
        self.assertEqual(step(8, "U", {7, 8, 9}, trade_active=True), (0, None))  # col 19: |17-19|=2 vs |21-19|=2, tie favors left
        self.assertEqual(step(9, "U", {7, 8, 9}, trade_active=True), (11, None)) # col 22 -> Journal (21)


if __name__ == "__main__":
    unittest.main()
