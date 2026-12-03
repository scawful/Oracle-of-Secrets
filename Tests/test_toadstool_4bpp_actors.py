#!/usr/bin/env python3
"""Unit tests for Slice 3A: MC Stretch-Mushroom ($66), 4BPP Puffstool ($B1), and Impa/Zelda 4BPP prep."""
from __future__ import annotations

import csv
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
GEN_DIR = ROOT / "Scripts" / "Generate"
if str(GEN_DIR) not in sys.path:
    sys.path.insert(0, str(GEN_DIR))

import build_mc_impa_zelda_4bpp as impa_gen  # noqa: E402
import build_mc_stretch_mushroom_4bpp as mush_gen  # noqa: E402
import build_puffstool_4bpp as puff_gen  # noqa: E402


class TestToadstool4bppActors(unittest.TestCase):
    def test_stretch_mushroom_4bpp_bundle_bit_exact(self) -> None:
        ok, msg = mush_gen.check_bundle(root=ROOT)
        self.assertTrue(ok, msg)

    def test_puffstool_4bpp_bundle_bit_exact(self) -> None:
        ok, msg = puff_gen.check_bundle(root=ROOT)
        self.assertTrue(ok, msg)

    def test_impa_zelda_4bpp_bundle_bit_exact(self) -> None:
        ok, msg = impa_gen.check_bundle(root=ROOT)
        self.assertTrue(ok, msg)

    def test_stretch_mushroom_registry_and_overlord_safety(self) -> None:
        with (ROOT / "Sprites" / "registry.csv").open(newline="", encoding="utf-8") as fh:
            rows = [r for r in csv.DictReader(fh) if r["name"] == "Sprite_StretchMushroom"]
        self.assertGreaterEqual(len(rows), 10, "Expected Red/Blue 4-way + 4-dir anchored subtypes")
        ids = {r["id"] for r in rows}
        self.assertEqual(ids, {"$66"})
        subtypes = {r["subtype"] for r in rows}
        self.assertIn("$00", subtypes)
        self.assertIn("$01", subtypes)
        self.assertNotIn("$07", subtypes, "Subtype $07 is an Overlord encoding hazard")
        self.assertNotIn("$0F", subtypes, "Subtype $0F is an Overlord encoding hazard")

        ids_asm = (ROOT / "Sprites" / "sprite_registry_ids.asm").read_text(encoding="utf-8")
        self.assertIn("Sprite_StretchMushroom = $66", ids_asm)
        self.assertIn("!Sub_StretchMushroom_Red = $00", ids_asm)
        self.assertIn("!Sub_StretchMushroom_Blue = $01", ids_asm)

    def test_stretch_mushroom_asm_contracts(self) -> None:
        src = (ROOT / "Sprites" / "Objects" / "stretch_mushroom.asm").read_text(encoding="utf-8")
        self.assertIn("org $6FA900", src)
        self.assertIn("assert pc() <= $6FC000", src)
        # Bank >= $40 must never use PHK : PLB
        self.assertNotIn("PHK : PLB", src)
        # Slot 2 ($5800) only; never OW Slot 1 ($5400)
        self.assertIn("ADC.w #$5800 : STA.w $2116", src)
        self.assertNotIn("#$5400", src)
        # $19 / $0412 deferral + NMI arbiter budget check
        self.assertIn("$7E0019", src)
        self.assertIn("$7E0412", src)
        self.assertIn("NmiArbiter_TrySpend", src)
        # Read-only Gust Jar WRAM contract (no STA/STZ/INC/DEC/TSB/TRB to !SmGust*)
        self.assertIsNone(
            re.search(r"\b(?:STA|STX|STY|STZ|INC|DEC|TSB|TRB)\.[a-z]\s+!SmGust", src),
            "Stretch-Mushroom must treat Items/gust_jar.asm WRAM as strictly read-only",
        )

    def test_puffstool_asm_4bpp_contracts(self) -> None:
        src = (ROOT / "Sprites" / "Enemies" / "puffstool.asm").read_text(encoding="utf-8")
        self.assertIn("org $6BE400", src)
        self.assertIn("assert pc() <= $6BF000", src)
        # Slot 3 ($5C00) only + $19/$0412 deferral + NMI arbiter
        self.assertIn("ADC.w #$5C00 : STA.w $2116", src)
        self.assertIn("$7E0019", src)
        self.assertIn("$7E0412", src)
        self.assertIn("NmiArbiter_TrySpend", src)
        # Gameplay state machine preserved
        for label in ("Puffstool_Walking:", "Puffstool_Stunned:", "Puffstool_Spores:", "Puffstool_SpawnSpores:"):
            self.assertIn(label, src)
        # $80-$87 upload resident tiles. Only $90-$93 may request a stirring pose.
        self.assertIn(
            "LDA.l Puffstool_VramState\n"
            "  BPL .idle_near\n"
            "  CMP.b #$88 : BCC +\n"
            "  CMP.b #$90 : BCC .abort_near\n"
            "  CMP.b #$94 : BCS .abort_near\n+",
            src,
        )
        self.assertIn(
            "CMP.b #$90 : BCC .check_budget\n  JML Syrup_UploadStir|$800000", src
        )
        # Ordinary areas finish after the first four tile uploads.
        self.assertRegex(src, r"(?s)CMP\.b #\$84 : BCC \+.*?LDA\.b \$1B : BNE \.ordinary\s+LDA\.b \$8A : CMP\.b #\$22 : BNE \.ordinary")
        self.assertEqual((ROOT / "Data/graphics/syrup_hut/syrup.4bpp").stat().st_size, 1024)
        self.assertIn('incbin "Data/graphics/enemies/puffstool_4bpp.4bpp":0..$400', src)
        self.assertIn(
            "Puffstool_VramState : CMP.b #$90 : BCS .vram_ready\n"
            "  CMP.b #$01 : BEQ .vram_ready", src
        )
        self.assertIn("db $39, $39, $39", src)
        # Never reference high-half Slot-3 CHR ($E0..$FF) in Puffstool OAM table
        chr_block = src.split(".chr", 1)[1].split(".properties", 1)[0]
        self.assertIsNone(re.search(r"\$[EF][0-9A-F]", chr_block), "Puffstool must draw strictly from low-half $C0..$DF")

    def test_vram_clear_hooks_and_resource_claims(self) -> None:
        for rel in (
            "Core/symbols.asm",
            "Core/nmi_arbiter.asm",
            "Core/nmi_uploads.asm",
            "Overworld/ZSCustomOverworld.asm",
            "Dungeons/Collision/water_collision.asm",
        ):
            txt = (ROOT / rel).read_text(encoding="utf-8", errors="ignore")
            self.assertIn("StretchMushroom_VramState", txt, f"Missing StretchMushroom hook in {rel}")
            self.assertIn("Puffstool_VramState", txt, f"Missing Puffstool hook in {rel}")

        claims = json.loads((ROOT / "Data" / "resource_claims.json").read_text(encoding="utf-8"))
        claim_ids = {c["id"] for c in claims["claims"]}
        self.assertIn("rom-bank-68-toadstool-4bpp-actors", claim_ids)
        self.assertIn("wram-toadstool-4bpp-vram-cache", claim_ids)


if __name__ == "__main__":
    unittest.main()
