#!/usr/bin/env python3
"""Unit & round-trip verification tests for The Loomi ($F7) & The Wind Tribe ($F8) 3BPP packs."""
from __future__ import annotations

from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
GEN_DIR = ROOT / "Scripts/Generate"
if str(GEN_DIR) not in sys.path:
    sys.path.insert(0, str(GEN_DIR))

import build_sky_npc_sheets as mod  # noqa: E402
import sheet_codec  # noqa: E402
import sync_yaze_editable_art as sync_mod  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402


class SkyNpcSheetsTests(unittest.TestCase):
    def test_canonical_bundles_bit_exact_offline(self) -> None:
        for aid in ("sky_loomi", "sky_wind_tribe"):
            ok, msg = mod.check_sheet_bundle(aid, root=ROOT)
            self.assertTrue(ok, msg)

    def test_sync_yaze_manifest_entries_pass(self) -> None:
        mf = sync_mod.load_manifest(ROOT / "Data/graphics/yaze_editable_manifest.json")
        for aid in ("sky_loomi", "sky_wind_tribe"):
            entry = sync_mod.get_asset_entry(aid, mf)
            ok, msg = sync_mod.check_asset(entry, root=ROOT)
            self.assertTrue(ok, msg)

    def test_png_and_yaze_4bpp_roundtrip_idempotent(self) -> None:
        mf = sync_mod.load_manifest(ROOT / "Data/graphics/yaze_editable_manifest.json")
        with tempfile.TemporaryDirectory(prefix="sky_npc_rt_") as tmp:
            troot = Path(tmp)
            for aid in ("sky_loomi", "sky_wind_tribe"):
                cfg = mod.SHEET_CONFIGS[aid]
                entry = sync_mod.get_asset_entry(aid, mf)
                # Seed temp root with canonical .txt and export full bundle
                src_txt = ROOT / cfg["txt"]
                dst_txt = troot / cfg["txt"]
                dst_txt.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_txt, dst_txt)

                sync_mod.export_asset(entry, root=troot)
                orig_3bpp = (troot / cfg["bin3"]).read_bytes()
                self.assertEqual(len(orig_3bpp), 1536)
                self.assertEqual(orig_3bpp, (ROOT / cfg["bin3"]).read_bytes())

                # Round-trip from editable PNG -> exact same 1,536 B 3BPP + .txt
                sync_mod.import_asset(entry, from_png=troot / cfg["png"], root=troot)
                self.assertEqual((troot / cfg["bin3"]).read_bytes(), orig_3bpp)
                self.assertEqual((troot / cfg["txt"]).read_text(), src_txt.read_text())

                # Round-trip from Yaze 4BPP BIN -> exact same 1,536 B 3BPP + PNG
                sync_mod.import_asset(entry, from_yaze_4bpp=troot / cfg["bin4"], root=troot)
                self.assertEqual((troot / cfg["bin3"]).read_bytes(), orig_3bpp)

                ok, msg = sync_mod.check_asset(entry, root=troot)
                self.assertTrue(ok, msg)

    def test_3bpp_sheets_nonempty_and_within_indices_0_to_7(self) -> None:
        for aid in ("sky_loomi", "sky_wind_tribe"):
            cfg = mod.SHEET_CONFIGS[aid]
            raw = (ROOT / cfg["bin3"]).read_bytes()
            self.assertEqual(len(raw), 0x600)
            grid = sheet_codec.sheet_to_grid(raw)
            used = {v for row in grid for v in row}
            self.assertTrue(used.issubset(set(range(8))), f"{aid} used out-of-range 3BPP indices: {used}")
            self.assertGreaterEqual(len(used - {0}), 5, f"{aid} unexpectedly monochrome: {used}")

            # Verify all 16 16x16 blocks carry pixels (100% tile atlas utilization)
            for bi in range(16):
                bx, by = (bi % 8) * 16, (bi // 8) * 16
                nz = sum(1 for y in range(by, by + 16) for x in range(bx, bx + 16) if grid[y][x] != 0)
                self.assertGreater(nz, 12, f"{aid} block {bi} is unexpectedly empty ({nz} px)")

    def test_oam_compositions_decode_cleanly(self) -> None:
        loomi_grid = sheet_codec.sheet_to_grid((ROOT / mod.SHEET_CONFIGS["sky_loomi"]["bin3"]).read_bytes())
        wt_grid = sheet_codec.sheet_to_grid((ROOT / mod.SHEET_CONFIGS["sky_wind_tribe"]["bin3"]).read_bytes())
        lc = mod.compose_loomi_cast(loomi_grid)
        wc = mod.compose_wind_tribe_cast(wt_grid)
        self.assertIn("blue_cloud_front", lc)
        self.assertIn("feather_loomi", lc)
        self.assertIn("elder_wave", lc)
        self.assertIn("gregal_down", wc)
        self.assertIn("hailey_down", wc)
        self.assertIn("siroc_down", wc)
        self.assertIn("scholar_down", wc)
        for name, im in {**lc, **wc}.items():
            bbox = im.getbbox()
            self.assertIsNotNone(bbox, f"Composed sprite {name} is empty")

    def test_prototype_asm_oam_budgets_and_slot_ranges(self) -> None:
        ids_txt = (ROOT / "Sprites" / "sprite_registry_ids.asm").read_text(encoding="utf-8")
        all_spr_txt = (ROOT / "Sprites" / "all_sprites.asm").read_text(encoding="utf-8")
        cases = [
            ("Sprites/NPCs/sky_loomi.asm", "Sprite_Loomi", 0x2F, 4, 0x40, 0x7F),
            ("Sprites/NPCs/sky_wind_tribe.asm", "Sprite_WindTribe", 0x3E, 5, 0x80, 0xBF),
        ]
        for rel, sym_name, expected_id, expected_nbr_tiles, chr_lo, chr_hi in cases:
            txt = (ROOT / rel).read_text(encoding="utf-8")
            m_sym = re.search(rf"{sym_name}\s*=\s*\$([0-9A-Fa-f]{{2}})\b", ids_txt)
            self.assertIsNotNone(m_sym, f"{sym_name} missing in sprite_registry_ids.asm")
            self.assertEqual(int(m_sym.group(1), 16), expected_id, sym_name)
            self.assertIn(f'incsrc "{rel}"', all_spr_txt)

            m_id = re.search(r"!SPRID\s*=\s*([A-Za-z0-9_$]+)", txt)
            m_nt = re.search(r"!NbrTiles\s*=\s*([0-9A-Fa-f]{2})", txt)
            self.assertIsNotNone(m_id, rel)
            self.assertIsNotNone(m_nt, rel)
            self.assertEqual(m_id.group(1), sym_name, rel)
            nbr_tiles = int(m_nt.group(1), 16)
            self.assertEqual(nbr_tiles, expected_nbr_tiles, rel)

            # Verify every .chr byte falls inside the assigned VRAM slot ($40-$7F or $80-$BF)
            m_chr = re.search(r"\.chr[^\n]*\n((?:\s*db\s+[^\n]+\n)+)", txt)
            self.assertIsNotNone(m_chr, f"{rel} missing .chr table")
            chrs = [int(h, 16) for h in re.findall(r"\$([0-9A-Fa-f]{2})", m_chr.group(1))]
            self.assertGreater(len(chrs), 0)
            for c in chrs:
                self.assertTrue(chr_lo <= c <= chr_hi, f"{rel}: CHR ${c:02X} outside slot ${chr_lo:02X}-${chr_hi:02X}")

            # Verify max zero-based .nbr_of_tiles + 1 (body tiles) <= !NbrTiles (shadow uses slot !NbrTiles)
            m_cnt = re.search(r"\.nbr_of_tiles[^\n]*\n(?:\s*;[^\n]*\n)*\s*db\s+([^\n]+)", txt)
            self.assertIsNotNone(m_cnt, f"{rel} missing .nbr_of_tiles")
            counts = [int(x.strip()) for x in m_cnt.group(1).split(";")[0].split(",") if x.strip()]
            self.assertLessEqual(max(counts) + 1, nbr_tiles, f"{rel}: OAM tile count exceeds !NbrTiles")


if __name__ == "__main__":
    unittest.main()
