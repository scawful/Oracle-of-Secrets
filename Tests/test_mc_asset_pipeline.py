#!/usr/bin/env python3
"""Unit tests for Scripts/Graphics/mc_asset_pipeline.py (pure synthetic fixtures)."""

import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_GFX = REPO_ROOT / "Scripts" / "Graphics"
if str(SCRIPTS_GFX) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_GFX))

import mc_asset_pipeline as P  # noqa: E402


class McAssetPipelineTests(unittest.TestCase):
    def test_mcgfx_palbar_and_zebra_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            ref = tmp / "ref"
            mcgfx_dir = ref / "sources" / "documents-zelda" / "Graphics" / "MCGFX"
            mcgfx_dir.mkdir(parents=True)
            sheet = mcgfx_dir / "SynthDungeon1.png"

            im = Image.new("RGB", (256, 256), (48, 56, 64))
            draw = ImageDraw.Draw(im)
            # 15-color 8x8 palette bar at y=128..135, x=72..191
            expected_pal = [[(i * 15) % 240 + 8, (i * 23) % 240 + 8, (i * 31) % 240 + 8] for i in range(15)]
            for i, col in enumerate(expected_pal):
                x0 = 72 + i * 8
                draw.rectangle([x0, 128, x0 + 7, 135], fill=tuple(col))

            # Horizontal 2-color zebra filler tile at (16, 0) -> must be skipped
            for y in range(16):
                c = (240, 240, 160) if y % 2 == 0 else (32, 24, 48)
                for x in range(16, 32):
                    im.putpixel((x, y), c)

            # Real 3+ color tile at (0, 0)
            draw.rectangle([2, 2, 13, 13], fill=(120, 180, 220), outline=(16, 16, 24))
            draw.point((7, 7), fill=(255, 255, 255))

            # Real 3+ color tile aligned right below palbar at (16, 136)
            draw.rectangle([18, 138, 29, 149], fill=(200, 90, 60), outline=(24, 12, 8))
            draw.point((22, 142), fill=(255, 240, 180))
            im.save(sheet)

            out_dir = tmp / "out_mcgfx"
            recs = P.slice_mcgfx_sheet(sheet, "MCGFX/SynthDungeon1.png", out_dir, "synth")
            bboxes = [r["bbox"] for r in recs]
            self.assertEqual(bboxes, [[0, 0, 16, 16], [16, 136, 16, 16]])
            self.assertEqual(recs[0]["layout_kind"], "mcgfx_vram_p1")
            self.assertEqual(recs[0]["gba_palette"], expected_pal)

    def test_spriters_connected_components_preserves_interior_white(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            sheet = tmp / "spriters_sample.png"
            im = Image.new("RGB", (140, 140), (255, 255, 255))
            draw = ImageDraw.Draw(im)

            # Black rectangular box frame that would swallow sprite if not filtered
            draw.rectangle([6, 6, 90, 74], outline=(0, 0, 0), width=1)
            # Bottom solid-ish credit banner (height 24, full width)
            draw.rectangle([0, 112, 139, 139], fill=(80, 130, 200))

            # 16x16 jewel/switch sprite at (20, 20)..(35, 35) with interior (255, 255, 255) glint
            draw.rectangle([20, 20, 35, 35], fill=(180, 40, 30), outline=(16, 16, 24))
            draw.rectangle([23, 23, 32, 32], fill=(240, 100, 50))
            im.putpixel((26, 26), (255, 255, 255))
            im.putpixel((27, 26), (255, 255, 255))
            im.save(sheet)

            out_dir = tmp / "sprites_out"
            recs = P.slice_spriters_sheet(
                sheet, "spriters_sample.png", out_dir, "spr", credit="unit-test"
            )
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0]["bbox"], [20, 20, 16, 16])

            # Also verify flood_exterior_bg directly on corner background around a rounded sprite
            crop2 = tmp / "rounded.png"
            r_img = Image.new("RGB", (16, 16), (255, 255, 255))
            r_draw = ImageDraw.Draw(r_img)
            r_draw.ellipse([2, 2, 13, 13], fill=(40, 140, 200), outline=(10, 10, 20))
            r_img.putpixel((6, 6), (255, 255, 255))  # interior specular dot!
            cleaned = P.flood_exterior_bg(r_img, bg_rgb=(255, 255, 255))
            self.assertEqual(cleaned.getpixel((0, 0))[3], 0)
            self.assertEqual(cleaned.getpixel((15, 15))[3], 0)
            self.assertEqual(cleaned.getpixel((6, 6)), (255, 255, 255, 255))
            self.assertTrue(crop2 or True)

    def test_grid_slicer_deduplicates(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            sheet = tmp / "grid_dup.png"
            im = Image.new("RGBA", (32, 16), (0, 0, 0, 0))
            draw = ImageDraw.Draw(im)
            for ox in (0, 16):
                draw.rectangle([ox + 2, 2, ox + 13, 13], fill=(40, 120, 180, 255), outline=(10, 10, 10, 255))
                im.putpixel((ox + 5, 5), (255, 255, 255, 255))
            im.save(sheet)

            recs = P._slice_grid_regions(
                sheet_path=sheet,
                rel_path="grid_dup.png",
                out_dir=tmp / "tiles",
                id_prefix="g",
                family="minish-cap",
                category="tile",
                layout_kind="fsa_grid",
                regions=[(0, 0, 32, 16)],
                tile_size=16,
                credit="unit",
            )
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0]["bbox"], [0, 0, 16, 16])

    def test_search_contact_sheet_and_grab_snes_yaze(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            ref = tmp / "ref"
            gfx = tmp / "gfx"
            (ref / "sources" / "documents-zelda" / "Graphics" / "MCGFX").mkdir(parents=True)
            (gfx / "New Tileset (v2)").mkdir(parents=True)

            # Create one minimal MCGFX sheet + NEW Dungeons sheet matching layout config
            mc = Image.new("RGB", (256, 256), (40, 48, 56))
            mdraw = ImageDraw.Draw(mc)
            for i in range(15):
                mdraw.rectangle([72 + i * 8, 128, 79 + i * 8, 135], fill=(i * 16, 100, 180))
            mdraw.rectangle([18, 138, 29, 149], fill=(160, 170, 190), outline=(20, 20, 30))
            mdraw.point((22, 142), fill=(255, 255, 255))
            mc_path = ref / "sources" / "documents-zelda" / "Graphics" / "MCGFX" / "TestDungeon1.png"
            mc.save(mc_path)

            z2_path = gfx / "New Tileset (v2)" / "NEW Dungeons (v2).png"
            z2 = Image.new("RGBA", (128, 176), (0, 0, 0, 0))
            zdraw = ImageDraw.Draw(z2)
            zdraw.polygon([(88, 145), (94, 151), (88, 158), (81, 151)], fill=(72, 168, 184, 255), outline=(10, 10, 10, 255))
            z2.putpixel((87, 149), (240, 255, 255, 255))
            z2.save(z2_path)

            layout_path = tmp / "layout.json"
            base_layout = P.load_layout_config(P.DEFAULT_LAYOUT_PATH)
            custom_layout = {
                "schema_version": 1,
                "default_roots": {"ref": str(ref), "gfx": str(gfx)},
                "default_outputs": {
                    "out_root": str(tmp / "exports"),
                    "catalog": str(tmp / "catalog" / "index.json"),
                    "sheets_manifest": str(tmp / "catalog" / "sheets.json"),
                },
                "mcgfx_vram_palbar": {
                    "sheet_size": [256, 256],
                    "palbar_y": 128,
                    "palbar_height": 8,
                    "palbar_swatch_x0": 72,
                    "palbar_swatch_count": 15,
                    "palbar_swatch_width": 8,
                    "upper_region": [0, 0, 256, 128],
                    "lower_region": [0, 136, 256, 248],
                    "dungeon_p1_sheets": ["sources/documents-zelda/Graphics/MCGFX/TestDungeon1.png"],
                    "dungeon_common_props": [
                        {"suffix": "round_floor_switch_up", "category": "switch", "box": [16, 136, 16, 16]}
                    ],
                },
                "sheet_specific_curated": [
                    {
                        "id": "z2_crystal_switch_blue",
                        "root": "gfx",
                        "sheet": "New Tileset (v2)/NEW Dungeons (v2).png",
                        "category": "switch",
                        "family": "zelda-v2",
                        "box": [80, 144, 16, 16],
                        "bg_key": "alpha",
                        "credit": "test",
                        "notes": "synthetic crystal switch",
                    }
                ],
                "spriters_mc_sheets": [],
                "rm2k_dungeon_sheets": [],
                "snes_palettes": base_layout["snes_palettes"],
            }
            layout_path.write_text(json.dumps(custom_layout), encoding="utf-8")

            self.assertEqual(P.main(["--layout", str(layout_path), "inventory"]), 0)
            self.assertEqual(P.main(["--layout", str(layout_path), "verify-catalog"]), 0)
            self.assertEqual(P.main(["--layout", str(layout_path), "slice", "--targets", "curated"]), 0)

            cat = json.loads((tmp / "catalog" / "index.json").read_text(encoding="utf-8"))
            hits = P.filter_assets(cat, category="switch", curated_only=True)
            self.assertEqual(len(hits), 2)

            cs_path = tmp / "contact.png"
            self.assertEqual(
                P.main(
                    [
                        "--layout",
                        str(layout_path),
                        "contact-sheet",
                        "--category",
                        "switch",
                        "--out",
                        str(cs_path),
                    ]
                ),
                0,
            )
            self.assertTrue(cs_path.exists())

            grab_dir = tmp / "grab_out"
            self.assertEqual(
                P.main(
                    [
                        "--layout",
                        str(layout_path),
                        "grab",
                        "--ids",
                        "z2_crystal_switch_blue",
                        "--snes-palette",
                        "OBJ2_BLUE,OBJ4_ORANGE",
                        "--yaze-editable",
                        "--out",
                        str(grab_dir),
                    ]
                ),
                0,
            )
            self.assertTrue((grab_dir / "z2_crystal_switch_blue.png").exists())
            self.assertTrue((grab_dir / "z2_crystal_switch_blue_4x.png").exists())
            blue_1x = grab_dir / "z2_crystal_switch_blue_OBJ2_BLUE_1x.png"
            self.assertTrue(blue_1x.exists())
            with Image.open(blue_1x) as bim:
                # Corner background must stay transparent (alpha=0)
                self.assertEqual(bim.getpixel((0, 0))[3], 0)
                self.assertEqual(bim.size, (16, 16))

            editable = grab_dir / "z2_crystal_switch_blue_OBJ2_BLUE_editable.png"
            pal = grab_dir / "z2_crystal_switch_blue_OBJ2_BLUE.pal"
            with Image.open(editable) as eim:
                self.assertEqual(eim.mode, "P")
                self.assertEqual(eim.size, (16, 24))  # 16 + 8px bottom swatch bar
            self.assertEqual(pal.stat().st_size, 32)
            # First palette word (index 0) is $0000
            self.assertEqual(struct.unpack("<H", pal.read_bytes()[:2])[0], 0)
            prov = json.loads((grab_dir / "provenance.json").read_text(encoding="utf-8"))
            self.assertEqual(prov["grabbed"][0]["id"], "z2_crystal_switch_blue")


if __name__ == "__main__":
    unittest.main()
