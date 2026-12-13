#!/usr/bin/env python3
"""Unit and integration tests for Scripts/Generate/mcgfx_object_catalog.py."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock
import warnings
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
for _rel in ("Scripts/Generate", "Scripts/Validate"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import build_wave1_dungeon_kits as w1  # noqa: E402
import check_gfx_provenance as gp  # noqa: E402
import lz2 as lz2_mod  # noqa: E402
import mc_dungeon_kit as mck  # noqa: E402
import mcgfx_object_catalog as moc  # noqa: E402
import portable_donor_paths as pdp  # noqa: E402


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

    def test_shared_portable_resolver_identity(self) -> None:
        """Catalog writer/readers and provenance validator share one canonical resolver."""
        self.assertIs(moc.resolve_donor_path, pdp.resolve_donor_path)
        self.assertIs(moc.portable_donor_path, pdp.portable_donor_path)
        self.assertIs(gp.resolve_donor_path, pdp.resolve_donor_path)
        self.assertIs(gp.portable_donor_path, pdp.portable_donor_path)
        self.assertIs(moc.LegacyAbsolutePathWarning, pdp.LegacyAbsolutePathWarning)
        self.assertIs(gp.LegacyAbsolutePathWarning, pdp.LegacyAbsolutePathWarning)

    def test_portable_disasm_env_default_root_and_repo_relative_control(self) -> None:
        """Example: $ORACLES_DISASM resolves with env set and default root; control: repo-relative unchanged."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo_root = base / "repo"
            fake_home = base / "home"
            default_disasm = fake_home / "src/third_party/oracles-disasm"
            override_disasm = base / "custom-oracles-disasm"
            rel_disasm = "gfx_compressible/seasons/gfx_tileset_onox_castle.png"
            default_png = default_disasm / rel_disasm
            override_png = override_disasm / rel_disasm
            repo_png = repo_root / "Data/graphics/local_donor.png"
            for p in (default_png, override_png, repo_png):
                p.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (8, 8), (16, 32, 48)).save(p)

            clean_env = {
                k: v
                for k, v in os.environ.items()
                if k
                not in (
                    "ORACLES_DISASM",
                    "OOS_ORACLES_DISASM",
                    "OOS_REFERENCE_LIBRARY",
                    "OOS_THIRD_PARTY",
                    "OOS_AFS_PROJECT",
                )
            }
            clean_env["HOME"] = str(fake_home)

            # Example A: ORACLES_DISASM set in environment
            with mock.patch.dict(os.environ, {**clean_env, "ORACLES_DISASM": str(override_disasm)}, clear=True):
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always")
                    p1 = moc.resolve_donor_path(f"$ORACLES_DISASM/{rel_disasm}", repo_root)
                    p2 = moc.resolve_donor_path(f"${{ORACLES_DISASM}}/{rel_disasm}", repo_root)
                self.assertEqual(p1.resolve(), override_png.resolve())
                self.assertEqual(p2.resolve(), override_png.resolve())
                self.assertEqual(caught, [])

            # Example B: ORACLES_DISASM unset -> resolves against default root (~/src/third_party/oracles-disasm)
            with mock.patch.dict(os.environ, clean_env, clear=True):
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always")
                    p_def = moc.resolve_donor_path(f"$ORACLES_DISASM/{rel_disasm}", repo_root)
                self.assertEqual(p_def.resolve(), default_png.resolve())
                self.assertEqual(caught, [])

            # Control: repo-relative path stays unchanged and resolves without warnings
            with mock.patch.dict(os.environ, clean_env, clear=True):
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always")
                    formatted = moc.portable_donor_path("Data/graphics/local_donor.png", repo_root)
                    resolved = moc.resolve_donor_path(formatted, repo_root)
                self.assertEqual(formatted, "Data/graphics/local_donor.png")
                self.assertEqual(resolved.resolve(), repo_png.resolve())
                self.assertEqual(caught, [])

    def test_legacy_absolute_path_accepted_with_warning(self) -> None:
        """Legacy absolute paths still resolve across readers and emit LegacyAbsolutePathWarning."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo_root = base / "repo"
            repo_root.mkdir()
            legacy_png = base / "legacy_sheet.png"
            Image.new("RGB", (16, 16), (32, 64, 96)).save(legacy_png)

            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                resolved = moc.resolve_donor_path(str(legacy_png), repo_root)
            self.assertEqual(resolved.resolve(), legacy_png.resolve())
            self.assertTrue(
                any(issubclass(w.category, moc.LegacyAbsolutePathWarning) for w in caught),
                f"Expected LegacyAbsolutePathWarning, got {caught!r}",
            )

            cat_doc = {
                "schema_version": 1,
                "sheet_inventory": {"legacy_sheet.png": {"path": str(legacy_png)}},
                "entries": [],
            }
            cat_path = base / "legacy_catalog.json"
            cat_path.write_text(json.dumps(cat_doc), encoding="utf-8")

            with warnings.catch_warnings(record=True) as caught_src:
                warnings.simplefilter("always")
                src_resolved = moc.resolve_source_sheet_path(cat_doc, "legacy_sheet.png", repo_root=repo_root)
            self.assertIsNotNone(src_resolved)
            self.assertEqual(src_resolved.resolve(), legacy_png.resolve())
            self.assertTrue(any(issubclass(w.category, moc.LegacyAbsolutePathWarning) for w in caught_src))

            with warnings.catch_warnings(record=True) as caught_w1:
                warnings.simplefilter("always")
                w1_resolved = w1._donor_path("legacy_catalog.json", "legacy_sheet.png", catalog_dir=base, repo_root=repo_root)
            self.assertEqual(w1_resolved.resolve(), legacy_png.resolve())
            self.assertTrue(any(issubclass(w.category, moc.LegacyAbsolutePathWarning) for w in caught_w1))

    def test_writer_emits_portable_paths_and_roundtrips_readers(self) -> None:
        """Catalog writer emits portable forms and round-trips through all readers with zero warnings."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo_root = base / "repo"
            cat_dir = repo_root / "Data/graphics/mcgfx_catalog"
            cat_dir.mkdir(parents=True)
            fake_home = base / "home"
            reflib = fake_home / "Zelda/ReferenceLibrary"
            disasm = fake_home / "src/third_party/oracles-disasm"

            ref_png = reflib / "sources/documents-zelda/Graphics/MCGFX/DeepwoodShrine1.png"
            disasm_png = disasm / "gfx_compressible/seasons/gfx_tileset_onox_castle.png"
            home_png = fake_home / "Zelda/Graphics/custom_sheet.png"
            repo_png = repo_root / "Data/graphics/local_sheet.png"
            for p in (ref_png, disasm_png, home_png, repo_png):
                p.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (16, 16), (64, 96, 128)).save(p)

            cat_path = cat_dir / "sample_catalog.json"
            cat_doc = {
                "schema_version": 1,
                "source_roots": {
                    "MCGFX": str(reflib / "sources/documents-zelda/Graphics/MCGFX"),
                },
                "sheet_inventory": {
                    "ref_sheet": {"path": str(ref_png)},
                    "disasm_group": [
                        {"id": "onox", "path": str(disasm_png)},
                        {"id": "home_custom", "path": str(home_png)},
                        {"id": "repo_local", "path": "Data/graphics/local_sheet.png"},
                    ],
                },
                "entries": [],
            }
            cat_path.write_text(json.dumps(cat_doc, indent=2) + "\n", encoding="utf-8")

            clean_env = {
                k: v
                for k, v in os.environ.items()
                if k
                not in (
                    "ORACLES_DISASM",
                    "OOS_ORACLES_DISASM",
                    "OOS_REFERENCE_LIBRARY",
                    "OOS_THIRD_PARTY",
                    "OOS_AFS_PROJECT",
                )
            }
            clean_env["HOME"] = str(fake_home)

            with mock.patch.dict(os.environ, clean_env, clear=True):
                # Dry-run leaves file untouched
                rc_dry = moc.main(["--dir", str(cat_dir), "--root", str(repo_root), "--normalize-paths", "--dry-run"])
                self.assertEqual(rc_dry, 0)
                self.assertIn(str(fake_home), cat_path.read_text(encoding="utf-8"))

                # Write portable paths
                rc_write = moc.main(["--dir", str(cat_dir), "--root", str(repo_root), "--normalize-paths"])
                self.assertEqual(rc_write, 0)
                raw_text = cat_path.read_text(encoding="utf-8")
                self.assertNotIn(str(fake_home), raw_text)
                updated = json.loads(raw_text)
                self.assertEqual(
                    updated["source_roots"]["MCGFX"],
                    "$OOS_REFERENCE_LIBRARY/sources/documents-zelda/Graphics/MCGFX",
                )
                self.assertEqual(
                    updated["sheet_inventory"]["ref_sheet"]["path"],
                    "$OOS_REFERENCE_LIBRARY/sources/documents-zelda/Graphics/MCGFX/DeepwoodShrine1.png",
                )
                self.assertEqual(
                    updated["sheet_inventory"]["disasm_group"][0]["path"],
                    "$ORACLES_DISASM/gfx_compressible/seasons/gfx_tileset_onox_castle.png",
                )
                self.assertEqual(
                    updated["sheet_inventory"]["disasm_group"][1]["path"],
                    "~/Zelda/Graphics/custom_sheet.png",
                )
                self.assertEqual(
                    updated["sheet_inventory"]["disasm_group"][2]["path"],
                    "Data/graphics/local_sheet.png",
                )
                # Idempotent on second normalization pass
                self.assertEqual(moc.normalize_catalog_paths(updated, repo_root=repo_root), 0)

                # Round-trip through all readers with zero warnings
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always")
                    self.assertEqual(
                        moc.resolve_source_sheet_path(updated, "MCGFX/DeepwoodShrine1.png", repo_root=repo_root).resolve(),
                        ref_png.resolve(),
                    )
                    self.assertEqual(
                        moc.resolve_source_sheet_path(
                            {"source_roots": updated["source_roots"]}, "MCGFX/DeepwoodShrine1.png", repo_root=repo_root
                        ).resolve(),
                        ref_png.resolve(),
                    )
                    self.assertEqual(
                        moc.resolve_source_sheet_path(updated, "onox", repo_root=repo_root).resolve(),
                        disasm_png.resolve(),
                    )
                    self.assertEqual(
                        w1._donor_path("sample_catalog.json", "ref_sheet", catalog_dir=cat_dir, repo_root=repo_root).resolve(),
                        ref_png.resolve(),
                    )
                    existing, missing = gp.collect_donor_pngs(
                        repo_root,
                        use_mcgfx_catalog=True,
                        reflib=reflib,
                        oracles_disasm=disasm,
                        home=fake_home,
                    )
                self.assertEqual(caught, [])
                self.assertEqual(missing, [])
                self.assertEqual(
                    {p.resolve() for p in existing},
                    {ref_png.resolve(), disasm_png.resolve(), home_png.resolve(), repo_png.resolve()},
                )

    def test_nudge_dry_run_leaves_catalog_and_png_untouched_and_control_writes(self) -> None:
        """Example: --nudge --dry-run reports new bbox and writes nothing; control: --nudge writes."""
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            sheet = tdir / "sheet.png"
            sim = Image.new("RGB", (48, 48), (255, 0, 255))
            for y in range(8, 40):
                for x in range(16, 40):
                    sim.putpixel((x, y), (64, 144, 96))
            sim.save(sheet)

            rebuilt = tdir / "nested" / "obj1.png"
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
            cat_path.write_text(json.dumps(cat_doc, indent=2) + "\n", encoding="utf-8")
            raw_before = cat_path.read_bytes()

            # Example 1: --nudge --dry-run --json reports new bbox without creating dir/PNG or editing JSON
            out_json = io.StringIO()
            with contextlib.redirect_stdout(out_json):
                rc_dry = moc.main(
                    ["--dir", str(tdir), "--nudge", "sample_catalog", "obj1", "8", "0", "-8", "0", "--dry-run", "--json"]
                )
            self.assertEqual(rc_dry, 0)
            self.assertEqual(cat_path.read_bytes(), raw_before)
            self.assertFalse(rebuilt.exists())
            self.assertFalse(rebuilt.parent.exists())
            payload = json.loads(out_json.getvalue())
            self.assertTrue(payload["dry_run"])
            self.assertEqual(payload["old_bbox"], [8, 8, 32, 32])
            self.assertEqual(payload["new_bbox"], [16, 8, 24, 32])
            self.assertEqual(payload["tile_dims"], [3, 4])

            # Example 2: --nudge --dry-run text output leaves an existing PNG byte-identical
            rebuilt.parent.mkdir(parents=True, exist_ok=True)
            sentinel = b"existing-png-sentinel"
            rebuilt.write_bytes(sentinel)
            out_txt = io.StringIO()
            with contextlib.redirect_stdout(out_txt):
                rc_dry_txt = moc.main(
                    ["--dir", str(tdir), "--dry-run", "--nudge", "sample_catalog", "obj1", "8", "0", "-8", "0"]
                )
            self.assertEqual(rc_dry_txt, 0)
            self.assertIn("dry-run: would nudge", out_txt.getvalue())
            self.assertEqual(cat_path.read_bytes(), raw_before)
            self.assertEqual(rebuilt.read_bytes(), sentinel)

            # Unsupported combination: --rebuild-entry --dry-run exits 2 without writing
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                with self.assertRaises(SystemExit) as cm:
                    moc.main(["--dir", str(tdir), "--rebuild-entry", "sample_catalog", "obj1", "--dry-run"])
            self.assertEqual(cm.exception.code, 2)
            self.assertEqual(cat_path.read_bytes(), raw_before)
            self.assertEqual(rebuilt.read_bytes(), sentinel)

            # Control: --nudge without --dry-run still writes catalog and rebuilds PNG
            with contextlib.redirect_stdout(io.StringIO()):
                rc_write = moc.main(["--dir", str(tdir), "--nudge", "sample_catalog", "obj1", "8", "0", "-8", "0"])
            self.assertEqual(rc_write, 0)
            self.assertNotEqual(cat_path.read_bytes(), raw_before)
            updated = json.loads(cat_path.read_text(encoding="utf-8"))
            self.assertEqual(updated["objects"][0]["bbox"], [16, 8, 24, 32])
            self.assertEqual(updated["objects"][0]["tile_dims"], [3, 4])
            with Image.open(rebuilt) as rim:
                self.assertEqual(rim.size, (24, 32))

    def test_pruned_worktree_recovery_and_non_donor_provenance_exclusion(self) -> None:
        """Pruned worktree paths normalize to repo-relative without expanding provenance donors."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            # Non-canonical checkout dirname simulates git-archive scratch verification dirs
            repo_root = base / "rev415"
            cat_dir = repo_root / "Data/graphics/mcgfx_catalog"
            cat_dir.mkdir(parents=True)
            fake_home = base / "home"
            reflib = fake_home / "Zelda/ReferenceLibrary"

            hos_png = repo_root / "Data/graphics/editable/hos_timber_a/hos_timber_a_editable.png"
            maw_png = repo_root / "Data/graphics/npcs/eon_jabu_maw.png"
            local_png = repo_root / "Data/graphics/local_sheet.png"
            ext_png = reflib / "sources/documents-zelda/Graphics/MCGFX/DeepwoodShrine1.png"
            for p in (hos_png, maw_png, local_png, ext_png):
                p.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (16, 16), (48, 80, 112)).save(p)

            pruned_hos = (
                "~/src/hobby/oracle-of-secrets-worktrees/agy-dungeon-gfx-unification-20261128/"
                "Data/graphics/editable/hos_timber_a/hos_timber_a_editable.png"
            )
            pruned_maw = (
                "~/src/hobby/oracle-of-secrets-worktrees/agy-dungeon-gfx-unification-20261128/"
                "Data/graphics/npcs/eon_jabu_maw.png"
            )
            pruned_missing = (
                "~/src/hobby/oracle-of-secrets-worktrees/agy-dungeon-gfx-unification-20261128/"
                "Data/graphics/editable/missing_kit/missing.png"
            )

            cat_path = cat_dir / "gbc_abyss_root_catalog.json"
            cat_doc = {
                "schema_version": 1,
                "sheet_inventory": {
                    "light_world_root": [
                        {"id": "hos_timber_a_editable", "path": pruned_hos},
                        {
                            "id": "ext_donor",
                            "path": "$OOS_REFERENCE_LIBRARY/sources/documents-zelda/Graphics/MCGFX/DeepwoodShrine1.png",
                        },
                    ],
                    "eon_abyss_gbc": [
                        {"id": "eon_jabu_maw", "path": pruned_maw},
                        {"id": "missing_wt", "path": pruned_missing},
                        {"id": "repo_local", "path": "Data/graphics/local_sheet.png"},
                    ],
                },
                "objects": [],
            }
            cat_path.write_text(json.dumps(cat_doc, indent=2) + "\n", encoding="utf-8")

            clean_env = {
                k: v
                for k, v in os.environ.items()
                if k
                not in (
                    "ORACLES_DISASM",
                    "OOS_ORACLES_DISASM",
                    "OOS_REFERENCE_LIBRARY",
                    "OOS_THIRD_PARTY",
                    "OOS_AFS_PROJECT",
                )
            }
            clean_env["HOME"] = str(fake_home)

            with mock.patch.dict(os.environ, clean_env, clear=True):
                existing_before, missing_before = gp.collect_donor_pngs(
                    repo_root,
                    use_mcgfx_catalog=True,
                    reflib=reflib,
                    home=fake_home,
                )
                self.assertEqual(len(missing_before), 3)

                with contextlib.redirect_stdout(io.StringIO()):
                    rc = moc.main(["--dir", str(cat_dir), "--root", str(repo_root), "--normalize-paths"])
                self.assertEqual(rc, 0)

                updated = json.loads(cat_path.read_text(encoding="utf-8"))
                self.assertEqual(
                    updated["sheet_inventory"]["light_world_root"][0]["path"],
                    "Data/graphics/editable/hos_timber_a/hos_timber_a_editable.png",
                )
                self.assertEqual(
                    updated["sheet_inventory"]["eon_abyss_gbc"][0]["path"],
                    "Data/graphics/npcs/eon_jabu_maw.png",
                )
                # Control: pruned worktree path whose target is absent in repo stays untouched
                self.assertEqual(
                    updated["sheet_inventory"]["eon_abyss_gbc"][1]["path"],
                    pruned_missing,
                )
                # Idempotent on second pass
                self.assertEqual(moc.normalize_catalog_paths(updated, repo_root=repo_root, home=fake_home), 0)

                # Inventory-ID lookup now resolves directly to the repo assets
                self.assertEqual(
                    moc.resolve_source_sheet_path(
                        updated, "hos_timber_a_editable", repo_root=repo_root, home=fake_home
                    ).resolve(),
                    hos_png.resolve(),
                )
                self.assertEqual(
                    moc.resolve_source_sheet_path(
                        updated, "eon_jabu_maw", repo_root=repo_root, home=fake_home
                    ).resolve(),
                    maw_png.resolve(),
                )

                # Provenance donor set is identical (repo editable/npcs excluded)
                existing_after, missing_after = gp.collect_donor_pngs(
                    repo_root,
                    use_mcgfx_catalog=True,
                    reflib=reflib,
                    home=fake_home,
                )
                self.assertEqual(existing_after, existing_before)
                self.assertEqual(
                    {p.resolve() for p in existing_after},
                    {ext_png.resolve(), local_png.resolve()},
                )
                self.assertEqual(len(missing_after), 1)


if __name__ == "__main__":
    unittest.main()
