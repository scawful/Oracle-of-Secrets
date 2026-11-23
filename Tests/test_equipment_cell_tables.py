"""Equipment cell order is data (Menu v5 E2 3x3 layout): these tables must agree.

E2 3x3 places 4 visual rows inside the unchanged menu_frame interior (rows 9..23):
  Row 0 (Gear, row 10):       Story(24), Heavy(25) | Green(26), Blue(27), Red(28)
  Row 1 (Top,  row 14):       Deku(0), Zora(1), Wolf(2) | Power(6), Armor(7), Heart(8)
  Row 2 (Mid,  row 17):       Bunny(3), Stone(4), Garo(5) | Light(9), Blast(10), Steadfast(11)
  Row 3 (Bot,  row 20):       Stalfos(29), Frog(30), FierceDeity(31) | Mana(32), Charge(33), Whisp(34)
Horizontal moves step through Menu_Equipment_VisualOrder inside each visual row
(.starts/.ends) and turn the page at the row edge. Pos, Columns, and Rows are
slot-indexed (0..34); legacy Menu_Equipment_Gfx covers 0..28 while Bank $6C
EquipExt_DrawSlotIcon renders slots 29..34.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "Menu" / "menu_equipment.asm").read_text()
SLOTS = 35
LEGACY_GFX_SLOTS = 29
VISUAL_ROWS = 4


def table(label, kind):
    """Values of the db/dw lines after `label` until the next label."""
    start = SRC.index(label + "\n") + len(label) + 1
    out = []
    for line in SRC[start:].splitlines():
        line = line.split(";")[0].strip()
        if not line:
            continue
        if not line.startswith(kind + " "):
            break
        out.extend(v.strip() for v in re.split(r",(?![^(]*\))", line[len(kind) + 1:]))
    return out


def offsets(values):
    pos = []
    for v in values:
        m = re.fullmatch(r"menu_offset\((\d+),(\d+)\)", v)
        assert m, v
        pos.append((int(m.group(1)), int(m.group(2))))
    return pos


class EquipmentCellTables(unittest.TestCase):
    def setUp(self):
        self.pos = offsets(table("Menu_Equipment_Pos:", "dw"))
        self.rows = [int(v) for v in table("Menu_Equipment_Rows:", "db")]
        self.cols = [int(v) for v in table("Menu_Equipment_Columns:", "db")]
        self.vorder = [int(v) for v in table("Menu_Equipment_VisualOrder:", "db")]
        self.starts = [int(v) for v in table(".starts", "db")]
        self.ends = [int(v) for v in table(".ends", "db")]

    def test_lengths(self):
        for name in ("pos", "rows", "cols"):
            self.assertEqual(len(getattr(self, name)), SLOTS, name)
        self.assertEqual(len(self.starts), VISUAL_ROWS)
        self.assertEqual(len(self.ends), VISUAL_ROWS)
        self.assertEqual(len(self.vorder), 23)
        self.assertEqual(self.ends[-1], len(self.vorder))
        self.assertEqual(len(table("Menu_Equipment_Gfx:", "dw")), LEGACY_GFX_SLOTS)

    def test_columns_match_draw_positions(self):
        # DrawMenuItem is relative to absolute (4,4); the cursor column is absolute.
        for slot, ((_, col), cursor_col) in enumerate(zip(self.pos, self.cols)):
            self.assertEqual(col + 4, cursor_col, f"slot {slot}")

    def test_rows_match_visual_order_ranges(self):
        seen = set()
        for vrow, (lo, hi) in enumerate(zip(self.starts, self.ends)):
            for idx in range(lo, hi):
                slot = self.vorder[idx]
                self.assertNotIn(slot, seen, f"duplicate slot {slot} in VisualOrder")
                seen.add(slot)
                self.assertEqual(self.rows[slot], vrow, f"slot {slot}")
        # All 9 masks (0..5, 29..31), all 9 rings (6..11, 32..34), and all 5 gear slots (24..28) are navigable.
        self.assertEqual(seen, set(range(0, 12)) | set(range(24, 35)))

    def test_visual_rows_run_left_to_right(self):
        self.assertIn("INY : CPY.b $09 : BCS .turn", SRC)
        self.assertIn("TYA : CMP.w .starts,X : BEQ .turn", SRC)
        for vrow, (lo, hi) in enumerate(zip(self.starts, self.ends)):
            slots = self.vorder[lo:hi]
            cols = [self.cols[s] for s in slots]
            self.assertEqual(cols, sorted(set(cols)), f"visual row {vrow}")
            rows = {self.pos[s][0] for s in slots}
            self.assertEqual(len(rows), 1, f"visual row {vrow} on one tile row")

    def test_e2_gear_masks_and_rings_coordinates(self):
        # Row 0 Gear: Story(24)@(10,7), Heavy(25)@(10,11) | Green(26)@(10,17), Blue(27)@(10,20), Red(28)@(10,23)
        gear = self.vorder[self.starts[0]:self.ends[0]]
        self.assertEqual(gear, [24, 25, 26, 27, 28])
        self.assertEqual([(self.pos[s][0] + 4, self.cols[s]) for s in gear],
                         [(10, 7), (10, 11), (10, 17), (10, 20), (10, 23)])
        # Row 1 Top: 3 Masks (6,9,12) | 3 Rings (18,21,24) at abs row 14
        top = self.vorder[self.starts[1]:self.ends[1]]
        self.assertEqual(top, [0, 1, 2, 6, 7, 8])
        self.assertEqual([(self.pos[s][0] + 4, self.cols[s]) for s in top],
                         [(14, 6), (14, 9), (14, 12), (14, 18), (14, 21), (14, 24)])
        # Row 2 Mid: 3 Masks (6,9,12) | 3 Rings (18,21,24) at abs row 17
        mid = self.vorder[self.starts[2]:self.ends[2]]
        self.assertEqual(mid, [3, 4, 5, 9, 10, 11])
        self.assertEqual([(self.pos[s][0] + 4, self.cols[s]) for s in mid],
                         [(17, 6), (17, 9), (17, 12), (17, 18), (17, 21), (17, 24)])
        # Row 3 Bot: 3 Extra Masks (6,9,12) | 3 Extra Rings (18,21,24) at abs row 20
        bot = self.vorder[self.starts[3]:self.ends[3]]
        self.assertEqual(bot, [29, 30, 31, 32, 33, 34])
        self.assertEqual([(self.pos[s][0] + 4, self.cols[s]) for s in bot],
                         [(20, 6), (20, 9), (20, 12), (20, 18), (20, 21), (20, 24)])

    def test_cursor_boxes_fit_between_rows_and_clear_dividers(self):
        # Absolute icon rows: 10 (box 9..12), 14 (box 13..16), 17 (box 16..19), 20 (box 19..22).
        # Row 13 is the horizontal wood divider; row 23 holds ring descriptions cleanly below row 22.
        self.assertIn("LDA.w #$217A", SRC)
        self.assertNotIn("LDA.w #$214F", SRC)
        row_ys = [self.pos[self.vorder[lo]][0] + 4 for lo in self.starts]
        self.assertEqual(row_ys, [10, 14, 17, 20])
        for slot in self.vorder:
            r = self.pos[slot][0] + 4
            c = self.cols[slot]
            icon_rows = range(r, r + 2)
            box_rows = range(r - 1, r + 3)
            box_cols = range(c - 1, c + 3)
            self.assertNotIn(13, icon_rows, f"slot {slot} icon hits row 13 divider")
            if self.rows[slot] == 0:
                self.assertNotIn(13, box_rows, f"gear slot {slot} cursor hits row 13 divider")
            self.assertNotIn(23, box_rows, f"slot {slot} cursor hits row 23 ring description")
            self.assertNotIn(15, box_cols, f"slot {slot} cursor crosses center gutter col 15")
            self.assertGreaterEqual(min(box_rows), 9)
            self.assertLessEqual(max(box_rows), 22)
            self.assertGreaterEqual(min(box_cols), 5)
            self.assertLessEqual(max(box_cols), 26)


if __name__ == "__main__":
    unittest.main()
