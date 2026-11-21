#!/usr/bin/env python3
"""Unit tests for Glacia Estate House base-ROM polish script."""
from __future__ import annotations

import hashlib
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts/Proposals"))
import apply_glacia_estate_house_polish_20261121 as polish  # noqa: E402


class GlaciaEstateHousePolishTest(unittest.TestCase):
    def _synthetic_rom(self, tmp: Path) -> Path:
        rom = bytearray(0x100000)
        for op in polish.PATCH_OPS:
            rom[op.pc : op.pc + 3] = op.expected_old
        for _, gpc, gbytes in polish.UNTOUCHED_GUARDS:
            rom[gpc : gpc + len(gbytes)] = gbytes
        p = tmp / "test_base.sfc"
        p.write_bytes(rom)
        return p

    def test_dry_run_stage_apply_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            src = self._synthetic_rom(tmp)
            orig_sha = hashlib.sha256(src.read_bytes()).hexdigest()

            dry = polish.apply_to_rom(src, dry_run=True)
            self.assertEqual(dry["pre_sha256"], orig_sha)
            self.assertEqual(dry["post_sha256"], orig_sha)
            self.assertFalse(dry["mutated"])
            self.assertEqual([o["state"] for o in dry["ops"]], ["would_apply"] * 3)

            stage_dir = tmp / "staged"
            applied = polish.apply_to_rom(src, stage_dir=stage_dir)
            self.assertTrue(applied["mutated"])
            self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(), orig_sha, "source ROM must never mutate")
            staged = Path(applied["target_rom"])
            self.assertTrue(staged.is_file())
            self.assertEqual([o["state"] for o in applied["ops"]], ["applied"] * 3)
            for op in polish.PATCH_OPS:
                self.assertEqual(staged.read_bytes()[op.pc : op.pc + 3], op.new_bytes)
            for _, gpc, gbytes in polish.UNTOUCHED_GUARDS:
                self.assertEqual(staged.read_bytes()[gpc : gpc + len(gbytes)], gbytes)

            # Re-applying on already-patched ROM is strictly idempotent
            again = polish.apply_to_rom(staged)
            self.assertFalse(again["mutated"])
            self.assertEqual([o["state"] for o in again["ops"]], ["already_applied"] * 3)

    def test_refuses_live_and_shared_rom_paths(self) -> None:
        for forbidden in (
            polish.LIVE_YAZEPROJ / "rom",
            ROOT / "Roms/oos168.sfc",
        ):
            with self.assertRaises(SystemExit):
                polish.refuse_unsafe_write(forbidden)


if __name__ == "__main__":
    unittest.main()
