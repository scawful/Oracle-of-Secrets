"""Watch annotations must keep field sizes distinct from addresses."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import generate_annotations as annotations  # noqa: E402


class WatchAnnotationTests(unittest.TestCase):
    def test_only_addresses_are_limited_to_unsigned_24_bits(self):
        self.assertEqual(annotations._parse_addr("  $7e0001 "), 0x7E0001)
        self.assertEqual(annotations._parse_addr("FFFFFF"), 0xFFFFFF)
        for token in ("$1000000", "abcdeff", "-1", "$-A"):
            self.assertIsNone(annotations._parse_addr(token))
        for token in ("16777216", "$1000000"):
            self.assertEqual(annotations._parse_size(token), 0x1000000)

    def test_nonnegative_decimal_and_hex_sizes(self):
        self.assertEqual(annotations._parse_size("00016"), 16)
        self.assertEqual(annotations._parse_size("$10"), 16)
        for token in ("-1", " -42 ", "$-1", "$-A"):
            self.assertIsNone(annotations._parse_size(token))
        for parse in (annotations._parse_size, annotations._parse_addr):
            self.assertEqual(parse("$000000"), 0)
            for token in ("", "$", "$Q2", "not-numeric"):
                self.assertIsNone(parse(token))

    def test_invalid_skip_cannot_move_a_later_watch_backwards(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "example.asm").write_text(
                "struct Sample $7E0010\n"
                ".first: skip 2\n"
                ".broken: skip -3\n"
                ".last: skip 1 ; @watch fmt=hex\n"
                "endstruct\n"
            )
            (watch,) = annotations.collect_annotations(root)
            self.assertEqual(watch["label"], "Sample.last")
            self.assertEqual(watch["address"], "0x7E0012")
