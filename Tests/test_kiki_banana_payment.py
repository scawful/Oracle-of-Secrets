#!/usr/bin/env python3
"""LakeSNES check: Kiki pays in Bananas, not Rupees (MQ-09).

Assembles Kiki_TryBananaPayment from followers.asm and verifies:
  - afford / deduct for follow ($01) and Tail Palace open ($05)
  - refuse when short
  - rupee wallet untouched
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "Tests"
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

from _lakesnes_cache import load_lakesnes_lib
from d4_compiled_fight_check import Fixture

BANANAS = 0x7EF38B
RUPEES = 0x7EF360


def _extract_block(path: Path, label: str) -> str:
    txt = path.read_text(encoding="utf-8", errors="replace")
    m = re.search(
        rf"^[ \t]*{re.escape(label)}:\s*\n[ \t]*\{{(.*?)^[ \t]*\}}",
        txt,
        re.M | re.S,
    )
    assert m, f"{label} not found in {path}"
    return m.group(1)


def _assemble(folder: Path):
    body = _extract_block(ROOT / "Sprites/NPCs/followers.asm", "Kiki_TryBananaPayment")
    mark_body = _extract_block(ROOT / "Sprites/NPCs/followers.asm", "Kiki_MarkFollowPaid")
    src = (ROOT / "Sprites/NPCs/followers.asm").read_text(encoding="utf-8", errors="replace")
    follow = int(re.search(r"!Kiki_BananaCost_Follow\s*=\s*\$([0-9A-Fa-f]+)", src).group(1), 16)
    open_cost = int(re.search(r"!Kiki_BananaCost_Open\s*=\s*\$([0-9A-Fa-f]+)", src).group(1), 16)
    asm = folder / "fixture.asm"
    asm.write_text(
        f"""lorom
Bananas = ${BANANAS:06X}
DekuVillageQuestFlags = $7EF456
!DekuVillage_Cursed = $20
org $308000
Kiki_TryBananaPayment:
{{{body}}}
Kiki_MarkFollowPaid:
{{{mark_body}}}
"""
    )
    image = folder / "fixture.sfc"
    image.write_bytes(b"\xff" * 0x200000)
    result = subprocess.run(
        [
            "asar",
            "--no-title-check",
            "--fix-checksum=off",
            "--symbols=wla",
            str(asm),
            str(image),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    labels = {
        m[3]: int(m[1] + m[2], 16)
        for m in re.finditer(
            r"(?m)^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$",
            image.with_suffix(".sym").read_text(),
        )
    }
    return bytes(image.read_bytes()), labels, follow, open_cost


class TestKikiBananaPayment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = load_lakesnes_lib()
        with tempfile.TemporaryDirectory() as tmp:
            cls.rom, cls.labels, cls.follow, cls.open_cost = _assemble(Path(tmp))

    def setUp(self):
        self.fx = Fixture(self.lib, self.rom, self.labels)
        self.fx.stubs.clear()
        self.fx.word(RUPEES, 999)

    def tearDown(self):
        if hasattr(self.fx, "close"):
            self.fx.close()

    def _pay(self, cost: int):
        self.fx.call("Kiki_TryBananaPayment", a=cost, long_return=True)
        return bool(self.fx.cpu.c), self.fx.get(BANANAS)

    def test_follow_cost_deducts_bananas_not_rupees(self):
        self.fx.put(BANANAS, 3)
        ok, left = self._pay(self.follow)
        self.assertTrue(ok)
        self.assertEqual(left, 3 - self.follow)
        self.assertEqual(self.fx.get(RUPEES) | (self.fx.get(RUPEES + 1) << 8), 999)

    def test_open_tail_palace_cost(self):
        self.fx.put(BANANAS, self.open_cost)
        ok, left = self._pay(self.open_cost)
        self.assertTrue(ok)
        self.assertEqual(left, 0)

    def test_short_bananas_refuses(self):
        self.fx.put(BANANAS, self.open_cost - 1)
        ok, left = self._pay(self.open_cost)
        self.assertFalse(ok)
        self.assertEqual(left, self.open_cost - 1)
        self.assertEqual(self.fx.get(RUPEES) | (self.fx.get(RUPEES + 1) << 8), 999)

    def test_mark_follow_paid_persists_ow_flag_and_preserves_x(self):
        self.fx.put(0x7E02F2, 0x00)
        self.fx.put(0x7E008A, 0x2F)
        self.fx.put(0x7EF280 + 0x2F, 0x00)
        self.fx.call("Kiki_MarkFollowPaid", x=0x07, long_return=True)
        self.assertEqual(self.fx.get(0x7E02F2), 0x03)
        self.assertEqual(self.fx.get(0x7EF280 + 0x2F), 0x01)
        self.assertEqual(self.fx.cpu.x & 0xFF, 0x07)


if __name__ == "__main__":
    unittest.main()
