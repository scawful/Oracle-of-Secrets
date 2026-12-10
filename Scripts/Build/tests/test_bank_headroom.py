"""Unit checks for Scripts/Build/bank_headroom.py thresholds and parsing."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bank_headroom as bh  # noqa: E402

L13 = "Bank07 Free Space: 07FDEB\nBank30 Free Space: 24 bytes\nBank31 Free Space: 83 bytes\nBank32 Free Space: 322 bytes\n"


class BankHeadroomTest(unittest.TestCase):
    def test_l13_numbers_fail_on_bank30(self):
        code, summary = bh.evaluate(bh.parse(L13))
        self.assertEqual(code, 1)
        self.assertIn("$30 24 B FAIL", summary)
        self.assertIn("$31 83 B WARN", summary)
        self.assertIn("$32 322 B WARN", summary)

    def test_thresholds_are_exclusive(self):
        free = {"30": 64, "31": 512, "32": 511}
        code, summary = bh.evaluate(free)
        self.assertEqual(code, 0)
        self.assertIn("$30 64 B WARN", summary)
        self.assertIn("$31 512 B,", summary)
        self.assertIn("$32 511 B WARN", summary)

    def test_missing_bank_fails(self):
        code, summary = bh.evaluate(bh.parse("Bank30 Free Space: 900 bytes\n"))
        self.assertEqual(code, 1)
        self.assertIn("$31 MISSING", summary)

    def test_last_line_wins_after_reassembly(self):
        text = L13 + "Bank30 Free Space: 700 bytes\nBank31 Free Space: 700 bytes\nBank32 Free Space: 700 bytes\n"
        self.assertEqual(bh.evaluate(bh.parse(text))[0], 0)

    def test_negative_free_space_fails(self):
        self.assertEqual(bh.evaluate({"30": -5, "31": 900, "32": 900})[0], 1)

    def test_report_banks_never_fail(self):
        text = L13.replace("Bank30 Free Space: 24", "Bank30 Free Space: 900") + "Bank2B Free Space: 0 bytes\nBank2C Free Space: 600 bytes\n"
        code, summary = bh.evaluate(bh.parse(text))
        self.assertEqual(code, 0)
        self.assertIn("$2B 0 B LOW", summary)
        self.assertIn("$2C 600 B", summary)
        self.assertNotIn("$2D", summary)

    def test_trailing_text_after_bytes_is_parsed(self):
        # Real prints from Overworld/overworld.asm and Core/quest_bank6b.asm.
        text = (L13.replace("Bank30 Free Space: 24", "Bank30 Free Space: 900")
                + "Bank34 Free Space: 20 bytes (before Wayward slice $34BC00)\n"
                + "Bank6B Free Space: 141 bytes (before Weather $6BB600)\n")
        code, summary = bh.evaluate(bh.parse(text))
        self.assertEqual(code, 0)
        self.assertIn("$34 20 B LOW", summary)
        self.assertIn("$6B 141 B LOW", summary)

    def test_prefixed_and_hex_lines_are_ignored(self):
        free = bh.parse("OOSI Bank69 Free Space: 4569 bytes\n"
                        "ExpandedObjects Bank73 Free Space ($73D000): 11508 bytes\n"
                        "Bank07 Free Space: 07FF3A\n")
        self.assertEqual(free, {})

    def test_boss_slices_keep_distinct_owners_and_do_not_change_gate(self):
        log = ("Bank30 Free Space: 900 bytes\nBank31 Free Space: 900 bytes\n"
               "Bank32 Free Space: 900 bytes\nBank79 Free Space: 25019 bytes\n"
               "Bank79 D8 storm End: 79FFF9 (7 B free in Bank $79 tail)\n"
               "Bank2E D8 core slot End: 2EBFFE (2 B free before $2EC000)\n"
               "Bank2E D8 art+draw End: 2EFFF1 (15 B free in Bank $2E)\n"
               "Bank79 D8 storm End: 79FFFA (6 B free in Bank $79 tail)\n")
        code, summary = bh.evaluate(bh.parse(log))
        self.assertEqual(code, 0)
        self.assertIn("$79 25019 B (sprite overflow)", summary)
        self.assertIn("$79 D8 storm 6 B", summary)
        self.assertNotIn("$79 D8 storm 7 B", summary)
        self.assertIn("$2E D8 core slot 2 B", summary)
        self.assertIn("$2E D8 art+draw 15 B", summary)

    def test_summary_says_editor_banks_are_not_checked(self):
        _, summary = bh.evaluate({"30": 900, "31": 900, "32": 900})
        self.assertIn("editor-owned banks not checked", summary)


if __name__ == "__main__":
    unittest.main()
