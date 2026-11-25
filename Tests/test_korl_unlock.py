#!/usr/bin/env python3
"""Source-contract tests for canonical KORL_Unlocked writers (MECH-04 / P0-6).

Proves:
  1. Items/korl_unlock.asm exports KORL_GrantUnlock + KORL_SyncFromFlippers.
  2. Non-debug call sites (Zora Flippers gift, Kalyxo boat) JSL those labels.
  3. No remaining raw `STA.l $7EF439` writers outside beta1 rule tables.
  4. Sea dock map helpers exist for Lyra Sea [$A0,$C0).
"""
from __future__ import annotations

import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestKorlUnlockCanonical(unittest.TestCase):
    def test_unlock_module_exports_grant_and_sync(self) -> None:
        text = (ROOT / "Items/korl_unlock.asm").read_text(encoding="utf-8")
        self.assertIn("!KORL_Unlocked_Sram = $7EF439", text)
        self.assertIn("!KORL_Flag_Unlocked = $01", text)
        self.assertIn("KORL_GrantUnlock:", text)
        self.assertIn("KORL_SyncFromFlippers:", text)
        self.assertIn("ORA.b #!KORL_Flag_Unlocked", text)
        self.assertIn("LDA.l Flippers", text)

    def test_all_items_includes_unlock_module(self) -> None:
        text = (ROOT / "Items/all_items.asm").read_text(encoding="utf-8")
        self.assertIn('incsrc "Items/korl_unlock.asm"', text)

    def test_zora_flippers_gift_uses_canonical_grant(self) -> None:
        text = (ROOT / "Sprites/NPCs/zora.asm").read_text(encoding="utf-8")
        self.assertIn("JSL KORL_GrantUnlock", text)
        self.assertNotRegex(text, r"STA\.l \$7EF439")

    def test_kalyxo_boat_uses_canonical_sync(self) -> None:
        text = (ROOT / "Overworld/kalyxo_boat.asm").read_text(encoding="utf-8")
        self.assertIn("JSL KORL_SyncFromFlippers", text)
        self.assertIn("Boat_SyncKorlUnlock:", text)
        self.assertNotRegex(text, r"STA\.l \$7EF439")

    def test_beta1_mooring_uses_canonical_grant(self) -> None:
        text = (ROOT / "Core/beta1_temp_unlocks.asm").read_text(encoding="utf-8")
        self.assertIn("JSL KORL_GrantUnlock", text)

    def test_no_raw_sta_7ef439_outside_beta_rule_tables(self) -> None:
        proc = subprocess.run(
            ["rg", "-n", r"STA\.l \$7EF439", "--glob", "*.asm", str(ROOT)],
            text=True,
            capture_output=True,
        )
        raw = (proc.stdout or "").strip()
        if proc.returncode not in (0, 1):
            self.fail(f"rg failed: {proc.stderr}")
        if not raw:
            return
        for line in raw.splitlines():
            self.fail(f"unexpected raw $7EF439 STA writer (use KORL_GrantUnlock): {line}")

    def test_sea_dock_helpers_cover_a0_bf(self) -> None:
        text = (ROOT / "Sprites/Objects/korl_sea_dock.asm").read_text(encoding="utf-8")
        self.assertIn("KORL_IsSeaDockMap:", text)
        self.assertIn("KORL_CurrentIsSeaDockMap:", text)
        self.assertIn("CMP.b #$A0", text)
        self.assertIn("CMP.b #$C0", text)
        sprites = (ROOT / "Sprites/all_sprites.asm").read_text(encoding="utf-8")
        self.assertIn('incsrc "Sprites/Objects/korl_sea_dock.asm"', sprites)


if __name__ == "__main__":
    unittest.main()
