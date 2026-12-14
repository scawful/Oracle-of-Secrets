"""Unit tests for area_graphics_transfers.resident_metadata animation & precedence."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

BUILD_DIR = Path(__file__).resolve().parents[1]
if str(BUILD_DIR) not in sys.path:
    sys.path.insert(0, str(BUILD_DIR))

import area_graphics_transfers as agt  # noqa: E402
import special_overworld_resources as sor  # noqa: E402


def _encode_solid_4bpp_tile(color_index: int) -> bytes:
    """Encode an 8x8 tile filled with a single 4bpp color index (0..15)."""
    out = bytearray(32)
    b0 = 0xFF if (color_index & 1) else 0x00
    b1 = 0xFF if (color_index & 2) else 0x00
    b2 = 0xFF if (color_index & 4) else 0x00
    b3 = 0xFF if (color_index & 8) else 0x00
    for y in range(8):
        out[2 * y] = b0
        out[2 * y + 1] = b1
        out[16 + 2 * y] = b2
        out[16 + 2 * y + 1] = b3
    return bytes(out)


def _write_preview_project(root: Path, *, parent_map: int, metadata_doc: dict,
                           palette_indices: list[int] | None = None) -> Path:
    source_root = root / "source-native"
    source_root.mkdir(parents=True, exist_ok=True)
    preview_dir = root / "assets" / "graphics-preview"
    preview_dir.mkdir(parents=True, exist_ok=True)
    meta_rel = "area_meta.json"
    (preview_dir / meta_rel).write_text(json.dumps(metadata_doc), encoding="utf-8")
    manifest = {
        "areas": [
            {
                "parent_map": parent_map,
                "compile_resident": True,
                "metadata_path": meta_rel,
                "compile_palette_indices": palette_indices or [],
                "bg_character_base_word": 0,
                "transfers": [],
            }
        ]
    }
    (preview_dir / "preview-v1.json").write_text(json.dumps(manifest), encoding="utf-8")
    (root / "project.yaze").write_text(
        "[files]\noverworld_graphics_preview=assets/graphics-preview/preview-v1.json\n",
        encoding="utf-8",
    )
    return source_root


class PhysicalPageDisplayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.source = root / "compiler-source"
        self.source.mkdir()
        (root / "project.yaze").write_text("[files]\noverworld_graphics_preview=preview.json\n")
        self.manifest = root / "preview.json"
        self.rule = dict(parent_map=176, page=176, tile16=2, source_words=[1, 2, 3, 4],
                         donor_tile16=1, donor_source_words=[5, 6, 7, 8], transform="mirror_x")
        self.area = dict(parent_map_id=176, maps=[176, 177], remaps=[], overlay_remaps=[])
        for page in self.area['maps']:
            for tile, raw, packed in [(2, [1, 2, 3, 4], [11, 12, 13, 14]),
                                      (1, [5, 6, 7, 8], [0xC001, 0x8002, 0x63FF, 0x2004])]:
                for q in (2, 3, 1, 0):
                    row = dict(map_id=page, tile16_id=tile, quadrant=q,
                               source_word=raw[q], target_word=packed[q])
                    self.area['remaps'].append(row)
                    self.area['overlay_remaps'].append(dict(row, overlay_map_id=0x9F))

    def read(self, entries, version=1):
        self.manifest.write_text(json.dumps(dict(schema_version=version, areas=[],
                                                 physical_page_display_words=entries)))
        return agt.physical_page_display_words(self.source)

    def test_guarded_mirror_is_local_after_packing_without_dma(self):
        rules = self.read([self.rule])
        self.assertEqual(agt.resident_characters(self.source), {})
        self.assertEqual(agt.resident_metadata(self.source), {})
        expected = json.loads(json.dumps(self.area))
        for row in expected['remaps']:
            if row['map_id'] == 176 and row['tile16_id'] == 2:
                row['target_word'] = [0xC002, 0x8001, 0x6004, 0x23FF][row['quadrant']]
        sor._apply_physical_page_display([self.area], rules, {}, {}, set())
        self.assertEqual(self.area, expected)

    def test_rejects_malformed_rules_and_chains(self):
        for change in (dict(page=127), dict(parent_map=192), dict(donor_tile16=-1),
                       dict(tile16=4096), dict(page=True), dict(donor_tile16=1.0),
                       dict(source_words=[1, 2, 3]), dict(source_words=[1, 2, 3, True]),
                       dict(donor_source_words=[0, 1, 2, 65536]), dict(unknown=3),
                       dict(transform='mirror_y'), dict(donor_tile16=2)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.read([dict(self.rule, **change)])
        for bad in (None, {}, [None], [{}], [self.rule] * 2,
                    [self.rule, dict(self.rule, tile16=1, donor_tile16=3)]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.read(bad)
        with self.assertRaises(ValueError):
            self.read([self.rule], version=2)

    def test_stale_or_unbound_second_rule_leaves_first_unmodified(self):
        before = json.loads(json.dumps(self.area))
        for change in (dict(parent_map=177), dict(page=178), dict(tile16=3),
                       dict(donor_tile16=3), dict(source_words=[0] * 4),
                       dict(donor_source_words=[0] * 4)):
            second = dict(self.rule, page=177)
            second.update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                rules = self.read([self.rule, second])
                sor._apply_physical_page_display([self.area], rules, {}, {}, set())
            self.assertEqual(self.area, before)

    def test_conflicting_display_owners_are_rejected(self):
        for tile in (1, 2):
            for metadata, legacy, art in (
                    ({176: {'display_words': {tile: [0] * 4}}}, {}, set()),
                    ({}, {176: {'tiles': {(176, tile, 3): ()}}}, set()),
                    ({}, {}, {(176, tile)})):
                with self.assertRaisesRegex(ValueError, 'CONFLICTING_DISPLAY_WORDS'):
                    sor._apply_physical_page_display([self.area], [self.rule], metadata, legacy, art)

    def test_preview_only_area_display_is_still_a_conflict(self):
        self.read([self.rule])
        document = json.loads(self.manifest.read_text())
        document['areas'] = [dict(parent_map=176, metadata_path='metadata.json')]
        self.manifest.write_text(json.dumps(document))
        meta = self.manifest.with_name('metadata.json')
        meta.write_text(json.dumps({'display_words': {'3': [0, 0, 0, 0]}}))
        self.assertEqual(agt.physical_page_display_words(self.source), [self.rule])
        meta.write_text(json.dumps({'display_words': {'1': [0, 0, 0, 0]}}))
        with self.assertRaisesRegex(ValueError, 'Conflicting area'):
            agt.physical_page_display_words(self.source)


class ResidentAnimationMetadataTests(unittest.TestCase):
    def test_decodes_animation_slots_and_frame_payloads(self) -> None:
        # Two slots (448, 451) across 3 frames; mix dict payload_hex and raw hex string
        f0 = _encode_solid_4bpp_tile(1) + _encode_solid_4bpp_tile(2)
        f1 = _encode_solid_4bpp_tile(5) + _encode_solid_4bpp_tile(2)
        f2 = _encode_solid_4bpp_tile(9) + _encode_solid_4bpp_tile(15)
        meta_doc = {
            "palette": [0] * 128,
            "display_words": {"12": [448, 451, 448, 451]},
            "animation": {
                "slots": [448, 451],
                "frame_payloads": [
                    {"frame": 0, "payload_hex": f0.hex()},
                    f1.hex(),
                    {"frame": 2, "payload_hex": f2.hex()},
                ],
            },
        }
        with tempfile.TemporaryDirectory() as td:
            src = _write_preview_project(Path(td), parent_map=0xA0, metadata_doc=meta_doc)
            meta = agt.resident_metadata(src)

        self.assertIn(0xA0, meta)
        anim = meta[0xA0]["animation_chars"]
        self.assertEqual(set(anim.keys()), {448, 451})
        self.assertEqual(anim[448], (bytes([1] * 64), bytes([5] * 64), bytes([9] * 64)))
        self.assertEqual(anim[451], (bytes([2] * 64), bytes([2] * 64), bytes([15] * 64)))

    def test_rejects_invalid_animation_slots_and_payload_sizes(self) -> None:
        valid_tile = _encode_solid_4bpp_tile(3).hex()
        bad_cases = [
            {"slots": [447], "frame_payloads": [valid_tile]},            # below 448
            {"slots": [480], "frame_payloads": [valid_tile]},            # >= 480
            {"slots": [448, 448], "frame_payloads": [valid_tile * 2]},   # duplicate slot
            {"slots": [448], "frame_payloads": ["00" * 16]},             # wrong byte length
            {"slots": [448, 449], "frame_payloads": [valid_tile]},       # 32B != 64B
        ]
        for anim in bad_cases:
            with tempfile.TemporaryDirectory() as td:
                src = _write_preview_project(
                    Path(td),
                    parent_map=0xA0,
                    metadata_doc={"palette": [0] * 128, "display_words": {}, "animation": anim},
                )
                with self.assertRaises(ValueError, msg=f"Should reject {anim}"):
                    agt.resident_metadata(src)

    def test_plan_area_uses_animation_chars_and_detects_invariance(self) -> None:
        # Tile 0 uses animated slot 448 (changes across frames) and slot 449 (constant across frames)
        palette = [0x0400 + i for i in range(128)]
        area = {"parent_map_id": 0xA0, "size": 0, "maps": [0xA0], "resident_required": True}
        assets = {
            (0xA0, 0): {
                "palette": {"words": list(palette)},
                "slots": [{"sheet_id": None} for _ in range(8)],
                "animation": {"sheet_id": 0x5B},
            }
        }
        # Tile16 0: quadrants = [448 (bank 0), 449 (bank 0), 448 (bank 0), 449 (bank 0)]
        definitions = bytearray(4096 * 8)
        for q, w in enumerate((448, 449, 448, 449)):
            definitions[2 * q] = w & 0xFF
            definitions[2 * q + 1] = (w >> 8) & 0xFF
        region_metadata = {
            "palette_overrides": {},
            "display_words": {},
            "animation_chars": {
                448: (bytes([1] * 64), bytes([2] * 64), bytes([3] * 64)),
                449: (bytes([4] * 64), bytes([4] * 64), bytes([4] * 64)),
            },
        }

        def fail_read_sheet(sheet_id):
            raise AssertionError(f"Should not fall back to ROM animation sheet {sheet_id}")

        result = sor._plan_area(
            area,
            {0xA0: {0}},
            assets,
            bytes(definitions),
            fail_read_sheet,
            region_metadata=region_metadata,
        )
        self.assertTrue(result["terrain_plan_ready"])
        # Slot 448 varies across 3 frames -> 1 animated slot; slot 449 is invariant -> 1 static slot
        self.assertEqual(len(result["animation"]["slots"]), 1)
        self.assertEqual(len(result["static_slots"]), 1)
        self.assertEqual(len(result["animation"]["frame_payloads"]), 3)
        self.assertEqual(
            result["witness"]["source_colors_sha256"],
            result["witness"]["reconstructed_colors_sha256"],
        )

    def test_explicit_region_metadata_overrides_legacy_display_tiles(self) -> None:
        # Exercise real plan_saved_native_terrain(): when parent_map_id 0xA0 is in
        # resident_metadata(), display_tiles must be None instead of legacy fish_house;
        # when 0x90 is NOT in resident_metadata(), legacy silver_arch still applies.
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "test_sor_fixture",
            Path(__file__).with_name("test_special_overworld_resources.py"),
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        base = mod.SavedNativeTerrainResourcesTest()
        base.setUp()
        # Mark 0xA0 and 0x90 as resident_required in the synthetic fixture image
        image = base.fixture.image
        records = {eid: sor.native.pc(addr) for eid, addr, _ in base.fixture.entries}
        for pid in (0xA0, 0x90):
            image[records[7] + pid] = pid
            image[records[30] + pid] = 0  # 1x1 area footprint
            image[base.fixture.flags_pc + pid] = 3
        source = base.fixture.installed()
        exported = base.make_export(source)

        captured: dict[int, object] = {}

        def spy_plan_area(area, *args, **kwargs):
            captured[area["parent_map_id"]] = kwargs["display_tiles"]
            return {
                "parent_map_id": area["parent_map_id"],
                "maps": area["maps"],
                "terrain_plan_ready": True,
                "static_slots": [],
                "animation": {"slots": [], "frame_count": 3, "frame_payloads": []},
                "remaps": [],
            }

        fish_sentinel = {"tiles": {(0xA0, 0, 0): "legacy_fish"}}
        arch_sentinel = {"tiles": {(0x90, 0, 0): "legacy_arch"}}

        with (
            mock.patch.object(sor, "resident_characters", return_value={}),
            mock.patch.object(
                sor,
                "resident_metadata",
                return_value={0xA0: {"palette_overrides": {}, "display_words": {}, "animation_chars": {}}},
            ),
            mock.patch.object(sor, "_plan_area", side_effect=spy_plan_area),
            mock.patch.object(sor, "_apply_shrine_coast_art", return_value=None),
            mock.patch.object(sor, "_compact_invariant_animation", return_value=None),
            mock.patch("fishing_village_art.load_fish_house", return_value=fish_sentinel),
            mock.patch("fishing_village_art.load_silver_arch", return_value=arch_sentinel),
        ):
            sor.plan_saved_native_terrain(
                source,
                exported,
                experimental_page_tile16=True,
            )

        self.assertIsNone(captured[0xA0], "Explicit region_metadata must suppress legacy fish_house")
        self.assertIs(captured[0x90], arch_sentinel, "Area without metadata must keep legacy silver_arch")


if __name__ == "__main__":
    unittest.main()
