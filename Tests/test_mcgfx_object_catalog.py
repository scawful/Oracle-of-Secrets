#!/usr/bin/env python3
"""Unit and integration tests for Scripts/Generate/mcgfx_object_catalog.py."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts/Generate"))

import lz2 as lz2_mod  # noqa: E402
import mc_dungeon_kit as mck  # noqa: E402
import mcgfx_object_catalog as moc  # noqa: E402


class McgfxObjectCatalogTests(unittest.TestCase):
    def _sample_ramp_words(self) -> list[str]:
        return ["$0843", "$10C9", "$192E", "$21B3", "$2E37", "$42DB", "$577E"]

    def _write_symmetric_door_png(self, path: Path, ramp_rgb: list[tuple[int, int, int]]) -> None:
        # 48x32 (6x4 tiles), horizontally mirrored across x=24 so H/V dedup halves tile count!
        im = Image.new("RGBA", (48, 32), (0, 0, 0, 255))
        px = im.load()
        for y in range(32):
            for x in range(24):
                tone = min(6, 1 + (x // 4 + y // 6) % 6)
                c = (*ramp_rgb[tone], 255)
                if 16 <= x < 24 and 16 <= y < 32:
                    c = (0, 0, 0, 0)  # open passage throat
                px[x, y] = c
                px[47 - x, y] = c
        im.save(path)

    def test_validate_load_quantize_dedup_and_pack_roundtrip(self) -> None:
        ramp_words = self._sample_ramp_words()
        ramp_rgb = moc.parse_ramp(ramp_words)

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            door_png = tmp / "rebuilt_door.png"
            self._write_symmetric_door_png(door_png, ramp_rgb)

            cat = {
                "sheet_inventory": {"minish_dungeon_02.png": {"width": 512, "height": 256}},
                "objects": [
                    {
                        "id": "md02_door_open_n",
                        "source_sheet": "minish_dungeon_02.png",
                        "category": "doors",
                        "name": "North Open Passage",
                        "bbox": [320, 64, 48, 32],
                        "tile_dims": [6, 4],
                        "h_sym": 1.0,
                        "v_sym": 0.12,
                        "alttp_target_classes": ["0x00"],
                        "rebuilt_png": str(door_png),
                        "notes": "Verified MC open N doorway",
                    }
                ],
            }
            cat_path = tmp / "dungeons_catalog.json"
            cat_path.write_text(json.dumps(cat, indent=2), encoding="utf-8")
            # Non-catalog JSON in the same dir (like exterior_color_theory.json) must be skipped cleanly
            (tmp / "exterior_color_theory.json").write_text(json.dumps({"palettes": {}}), encoding="utf-8")

            loaded = moc.load_all_catalogs(tmp, validate=True, require_existing_png=True)
            self.assertEqual(list(loaded.keys()), ["dungeons_catalog"])
            idx = moc.build_entry_index(loaded)
            entry = idx["md02_door_open_n"]

            tiles_2d = moc.extract_entry_tiles(entry, ramp_words, forbid_zero=False)
            self.assertEqual(len(tiles_2d), 4)
            self.assertEqual(len(tiles_2d[0]), 6)
            # Bottom-center throat tiles must decode as transparent index 0
            self.assertTrue(all(v == 0 for row in tiles_2d[3][2] for v in row))

            flat = [tiles_2d[r][c] for r in range(4) for c in range(6)]
            unique, refs = moc.deduplicate_tiles_with_flips(flat)
            self.assertLessEqual(len(unique), 12, "Mirrored 6x4 door should compact via H-flip dedup")

            # Verify every tile reconstructs bit-for-bit from (unique, refs)
            for orig, (uidx, fh, fv) in zip(flat, refs):
                self.assertEqual(moc.flip_tile_8x8(unique[uidx], fh=fh, fv=fv), orig)

            placements = [(i, t) for i, t in enumerate(unique)]
            sheet64 = moc.pack_entries_into_sheet(placements, protect_chars={0x30})
            char_ids = [0x000 + i for i in range(len(unique))]
            words = moc.build_tilemap_words(refs, char_ids, pal=2)
            self.assertEqual(len(words), 24)
            self.assertTrue(words[3].startswith("$4") or int(words[3][1:], 16) & 0x4000)

            out_txt = tmp / "test_slot0.txt"
            out_lz2 = tmp / "test_slot0.lz2"
            out_png = tmp / "test_slot0.png"
            meta = moc.export_sheet_outputs(
                sheet64,
                txt_path=out_txt,
                lz2_path=out_lz2,
                png_path=out_png,
                ramp_rgb=ramp_rgb,
            )
            self.assertEqual(meta["decoded_bytes"], 1536)
            self.assertEqual(mck.txt_to_tiles(out_txt.read_text(encoding="utf-8")), sheet64)
            dec, used = lz2_mod.decompress(out_lz2.read_bytes())
            self.assertEqual(used, len(out_lz2.read_bytes()))
            self.assertEqual(dec, mck.tiles_to_3bpp_bytes(sheet64))
            self.assertEqual(mck.import_editable_png(out_png), sheet64)

    def test_validation_rejects_misaligned_bbox_and_protected_collision(self) -> None:
        bad_doc = {
            "sheet_inventory": {},
            "entries": [
                {
                    "id": "bad_bbox",
                    "source_sheet": "md02.png",
                    "category": "doors",
                    "name": "Bad",
                    "bbox": [0, 0, 44, 32],
                    "tile_dims": [6, 4],
                    "h_sym": 0.5,
                    "v_sym": 0.5,
                    "alttp_target_classes": [],
                    "rebuilt_png": "/tmp/nonexistent.png",
                    "notes": "bad",
                }
            ],
        }
        errs = moc.validate_catalog_doc(bad_doc)
        self.assertTrue(any("8px aligned" in e for e in errs), errs)

        blank_tile = [[1] * 8 for _ in range(8)]
        with self.assertRaisesRegex(ValueError, "protected char"):
            moc.pack_entries_into_sheet([(0x09, blank_tile)], protect_chars={0x009})

    def test_repo_mcgfx_catalogs_validate_if_present(self) -> None:
        catalogs = moc.load_all_catalogs(moc.DEFAULT_CATALOG_DIR, validate=True, require_existing_png=False)
        summary = moc.summarize_catalogs(catalogs)
        self.assertIsInstance(summary["total_entries"], int)

    def test_gbc_abyss_root_catalog_schema_supported(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            png = tmp / "root_door.png"
            self._write_symmetric_door_png(png, moc.parse_ramp(self._sample_ramp_words()))
            doc = {
                "sheet_inventory": {"MelarisMine.png": {"width": 256, "height": 256}},
                "room_group_audit": {"light_world_root_missing": ["135"]},
                "objects": [
                    {
                        "id": "root_arch_n",
                        "source_sheet": "MelarisMine.png",
                        "system": "light_world_root",
                        "category": "arches",
                        "name": "Root Nexus Arch",
                        "bbox": [0, 0, 48, 32],
                        "tile_dims": [6, 4],
                        "alttp_target_classes": ["0x00"],
                        "rebuilt_png": str(png),
                        "notes": "Light world root arch",
                    }
                ],
            }
            (tmp / "gbc_abyss_root_catalog.json").write_text(json.dumps(doc), encoding="utf-8")
            loaded = moc.load_all_catalogs(tmp, validate=True, require_existing_png=True)
            self.assertIn("gbc_abyss_root_catalog", loaded)
            bad = json.loads(json.dumps(doc))
            bad["objects"][0]["system"] = "invalid_world"
            self.assertTrue(moc.validate_catalog_doc(bad))

    def test_audit_alignment_catches_padding_magenta_and_bad_symmetry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            clean_png = tdir / "clean.png"
            padded_png = tdir / "padded.png"
            mag_png = tdir / "mag.png"
            asym_png = tdir / "asym.png"
            subtile_png = tdir / "subtile.png"

            Image.new("RGBA", (16, 16), (30, 60, 90, 255)).save(clean_png)

            im_pad = Image.new("RGBA", (24, 16), (0, 0, 0, 0))
            im_pad.paste(Image.new("RGBA", (16, 16), (40, 80, 120, 255)), (8, 0))
            im_pad.save(padded_png)

            im_mag = Image.new("RGBA", (16, 16), (40, 80, 120, 255))
            im_mag.putpixel((2, 2), (248, 0, 248, 255))
            im_mag.save(mag_png)

            im_asym = Image.new("RGBA", (16, 16), (10, 20, 30, 255))
            for y in range(16):
                for x in range(8):
                    im_asym.putpixel((x, y), (220, 40, 40, 255))
            im_asym.save(asym_png)

            im_sub = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
            im_sub.paste(Image.new("RGBA", (16, 16), (80, 120, 160, 255)), (4, 4))
            im_sub.save(subtile_png)

            def mk_entry(eid: str, png: Path, w: int, h: int, sym: str) -> dict:
                return {
                    "id": eid,
                    "source_sheet": str(png),
                    "category": "props",
                    "name": eid,
                    "bbox": [0, 0, w, h],
                    "tile_dims": [w // 8, h // 8],
                    "h_sym": 1.0,
                    "v_sym": 1.0,
                    "alttp_target_classes": ["0x001"],
                    "rebuilt_png": str(png),
                    "notes": "test",
                    "symmetry_mode": sym,
                    "alignment_note": "aligned",
                }

            ok_doc = {
                "sheet_inventory": {},
                "objects": [
                    mk_entry("ok", clean_png, 16, 16, "full"),
                    mk_entry("sub", subtile_png, 24, 24, "subtile_8px"),
                ],
            }
            res_ok = moc.audit_catalog_doc(ok_doc, name="ok", check_png=True)
            self.assertTrue(res_ok["passed"], res_ok["errors"])

            missing_sym = {
                k: v
                for k, v in mk_entry("missing_sym", clean_png, 16, 16, "full").items()
                if k not in ("symmetry_mode", "alignment_note")
            }
            bad_doc = {
                "sheet_inventory": {},
                "objects": [
                    mk_entry("pad", padded_png, 24, 16, "full"),
                    mk_entry("mag", mag_png, 16, 16, "full"),
                    mk_entry("asym", asym_png, 16, 16, "mirror_h_half"),
                    missing_sym,
                ]
            }
            res_bad = moc.audit_catalog_doc(bad_doc, name="bad", check_png=True)
            self.assertFalse(res_bad["passed"])
            joined = "\n".join(res_bad["errors"])
            self.assertIn(">=8px blank outer padding", joined)
            self.assertIn("magenta (248,0,248)", joined)
            self.assertIn("low h_sym", joined)
            self.assertIn("symmetry_mode", joined)

    def test_nudge_negative_cli_and_rebuild(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            sheet = tdir / "sheet.png"
            sim = Image.new("RGB", (48, 48), (255, 0, 255))
            for y in range(8, 40):
                for x in range(16, 40):
                    sim.putpixel((x, y), (64, 144, 96))
            sim.save(sheet)

            rebuilt = tdir / "obj1.png"
            cat_path = tdir / "sample_catalog.json"
            cat_doc = {
                "schema_version": 1,
                "sheet_inventory": {"sheet.png": {"path": str(sheet)}},
                "objects": [
                    {
                        "id": "obj1",
                        "source_sheet": "sheet.png",
                        "category": "ladders",
                        "name": "Sample Ladder",
                        "bbox": [8, 8, 32, 32],
                        "tile_dims": [4, 4],
                        "h_sym": 0.0,
                        "v_sym": 0.0,
                        "alttp_target_classes": ["ow:ladder"],
                        "rebuilt_png": str(rebuilt),
                        "notes": "test",
                        "symmetry_mode": "full",
                        "alignment_note": "initially padded",
                        "rebuild_spec": {"bg_mode": "magenta_exact"},
                    }
                ],
            }
            cat_path.write_text(json.dumps(cat_doc), encoding="utf-8")

            rc = moc.main(["--dir", str(tdir), "--nudge", "sample_catalog", "obj1", "8", "0", "-8", "0"])
            self.assertEqual(rc, 0)
            updated = json.loads(cat_path.read_text(encoding="utf-8"))
            self.assertEqual(updated["objects"][0]["bbox"], [16, 8, 24, 32])
            self.assertEqual(updated["objects"][0]["tile_dims"], [3, 4])
            self.assertEqual(updated["sheet_inventory"]["sheet.png"]["path"], str(sheet))
            with Image.open(rebuilt) as rim:
                self.assertEqual(rim.size, (24, 32))

            self.assertEqual(moc.main(["--dir", str(tdir), "--audit-alignment"]), 0)
            self.assertEqual(moc.main(["--dir", str(tdir), "--rebuild-entry", "sample_catalog", "obj1"]), 0)

            with self.assertRaises(ValueError):
                moc.nudge_catalog_entry("sample_catalog", "obj1", 4, 0, 0, 0, catalog_dir=tdir)

    def test_yaze_catalog_browser_schema_contract(self) -> None:
        """All repo MCGFX catalogs satisfy Yaze CatalogTileTransfer v1 JSON contract."""
        catalogs = moc.load_all_catalogs(moc.DEFAULT_CATALOG_DIR, validate=True, require_existing_png=False)
        self.assertEqual(sorted(catalogs.keys()), ["dungeons_catalog", "gbc_abyss_root_catalog", "interiors_catalog"])
        for cname, doc in catalogs.items():
            self.assertIsInstance(doc.get("sheet_inventory"), (dict, list), cname)
            entries = moc.extract_catalog_entries(doc)
            self.assertGreater(len(entries), 100, cname)
            for entry in entries:
                self.assertIn("bbox", entry, f"{cname}:{entry.get('id')}")
                self.assertEqual(len(entry["bbox"]), 4)
                self.assertIn(entry.get("symmetry_mode"), moc.VALID_SYMMETRY_MODES)
                self.assertTrue(str(entry.get("alignment_note", "")).strip())
                self.assertTrue(str(entry.get("source_sheet", "")).strip())

    def test_interiors_catalog_strict_phase3_alignment(self) -> None:
        cpath = moc.DEFAULT_CATALOG_DIR / "interiors_catalog.json"
        doc = json.loads(cpath.read_text(encoding="utf-8"))
        entries = moc.extract_catalog_entries(doc)
        self.assertGreaterEqual(len(entries), 270)
        by_id = {e["id"]: e for e in entries}
        self.assertEqual(by_id["m1_boulder_lg"]["bbox"], [216, 208, 40, 40])
        self.assertEqual(by_id["m1_boulder_lg"]["symmetry_mode"], "subtile_8px")
        self.assertEqual(by_id["m2_boulder_32"]["bbox"], [216, 72, 40, 40])
        self.assertEqual(by_id["mm01_ladder_tall"]["bbox"], [296, 176, 24, 48])
        for req_id in (
            "mi01_wall_n",
            "mi03_floor_teal",
            "mi05_floor_olive",
            "int5_bark_corner_nw",
            "int5_witch_potions_shelf",
        ):
            self.assertIn(req_id, by_id)
        pngs_present = all(Path(e["rebuilt_png"]).is_file() for e in entries)
        report = moc.audit_catalog_doc(doc, name="interiors_catalog", check_png=pngs_present)
        self.assertTrue(report["passed"], report["errors"][:10])


if __name__ == "__main__":
    unittest.main()
