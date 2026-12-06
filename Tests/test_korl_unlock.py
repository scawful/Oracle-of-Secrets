#!/usr/bin/env python3
"""Source-contract tests for canonical KORL_Unlocked writers (MECH-04 / P0-6).

Proves (2026-12-06 scawful ruling: KoRL unlocks ONLY at Farore's Lyra Ship meeting):
  1. Items/korl_unlock.asm exports KORL_GrantUnlock (no Flippers auto-sync).
  2. Dungeons/d7_cove_ship.asm (Farore ship meeting) calls KORL_GrantUnlock.
  3. Zora Flippers gift, Kalyxo boat, and Beta1 temp unlocks do NOT unlock KoRL early.
  4. No remaining raw `STA.l $7EF439` writers outside canonical Items/korl_unlock.asm.
  5. Sea dock map helpers exist for Lyra Sea [$A0,$C0).
"""
from __future__ import annotations

import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestKorlUnlockCanonical(unittest.TestCase):
    def test_unlock_module_exports_grant_only(self) -> None:
        text = (ROOT / "Items/korl_unlock.asm").read_text(encoding="utf-8")
        self.assertIn("!KORL_Unlocked_Sram = $7EF439", text)
        self.assertIn("!KORL_Flag_Unlocked = $01", text)
        self.assertIn("KORL_GrantUnlock:", text)
        self.assertNotIn("KORL_SyncFromFlippers:", text)
        self.assertIn("ORA.b #!KORL_Flag_Unlocked", text)

    def test_all_items_includes_unlock_module(self) -> None:
        text = (ROOT / "Items/all_items.asm").read_text(encoding="utf-8")
        self.assertIn('incsrc "Items/korl_unlock.asm"', text)

    def test_farore_ship_meeting_uses_canonical_grant(self) -> None:
        text = (ROOT / "Dungeons/d7_cove_ship.asm").read_text(encoding="utf-8")
        self.assertIn("JSL KORL_GrantUnlock", text)
        self.assertNotRegex(text, r"STA\.l \$7EF439")

    def test_zora_flippers_gift_does_not_unlock_korl(self) -> None:
        text = (ROOT / "Sprites/NPCs/zora.asm").read_text(encoding="utf-8")
        self.assertNotIn("JSL KORL_GrantUnlock", text)
        self.assertNotRegex(text, r"STA\.l \$7EF439")

    def test_kalyxo_boat_does_not_unlock_korl(self) -> None:
        text = (ROOT / "Overworld/kalyxo_boat.asm").read_text(encoding="utf-8")
        self.assertNotIn("KORL_SyncFromFlippers", text)
        self.assertNotIn("JSL KORL_GrantUnlock", text)
        self.assertIn("Boat_SyncKorlUnlock:", text)
        self.assertNotRegex(text, r"STA\.l \$7EF439")

    def test_beta1_does_not_auto_unlock_korl(self) -> None:
        text = (ROOT / "Core/beta1_temp_unlocks.asm").read_text(encoding="utf-8")
        self.assertNotIn("JSL KORL_GrantUnlock", text)
        self.assertNotIn("%Beta1_Rule(!B1RULE_SRAM_NZ, $00, $7EF356, KORL_Unlocked", text)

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
