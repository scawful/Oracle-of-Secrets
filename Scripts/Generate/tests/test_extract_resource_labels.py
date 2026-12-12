"""Check generated sprite labels on small synthetic registries."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import extract_resource_labels as labels  # noqa: E402


class SpriteLabelTests(unittest.TestCase):
    def test_short_aliases_remain_distinct(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "Sprites").mkdir()
            (root / "Sprites/sprite_registry_ids.asm").write_text(
                "Sprite_StoneGuard = $04\nSprite_Guard = $04\n"
                "Sprite_Stone = $04\nSprite_Guard = $04\n"
            )
            self.assertEqual(
                labels.extract_sprite_labels(root),
                {"0x04": "Stone Guard / Guard / Stone"},
            )

    def test_underscores_and_spaces_preserve_acronyms(self):
        for count in range(1, 10):
            raw = "_Town" + "_" * count + "NPCs_"
            self.assertEqual(labels._clean_sprite_name(raw), "Town NPCs")
        self.assertEqual(labels._clean_sprite_name("  RiverGuard  "), "River Guard")

    def test_normalized_aliases_deduplicate_and_catalog_takes_priority(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "Sprites").mkdir()
            (root / "Sprites/sprite_registry_ids.asm").write_text(
                "Sprite_Blue___RiverGuard = $ef\nSprite_Guard = $EF\n"
                "Sprite_Blue______RiverGuard = $EF\nSprite_MoonGlow = $00\n"
            )
            self.assertEqual(
                labels.extract_sprite_labels(root),
                {"0xEF": "Blue River Guard / Guard", "0x00": "Moon Glow"},
            )
            (root / "Data").mkdir()
            (root / "Data/sprite_catalog.json").write_text(
                '{"oracle_resource_labels_sprite":{"0xEF":"Curated"}}'
            )
            self.assertEqual(labels.extract_sprite_labels(root), {"0xEF": "Curated"})
