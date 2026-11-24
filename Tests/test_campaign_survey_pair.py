import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
from campaign_survey_pair import selected_seeds


class SeedManifestTest(unittest.TestCase):
    def test_selects_only_requested_seeds_and_normalizes_fortress(self):
        data = bytes(8192)
        digest = hashlib.sha256(data).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"stops": [
                {"stop": "D1", "file": "stop_d1.srm", "sha256": digest},
                {"stop": "FORT", "file": "stop_fort.srm", "sha256": digest},
                {"stop": "D2", "file": "unused.srm", "sha256": digest},
            ]}))
            first, late = root / "stop_d1.srm", root / "stop_fort.srm"
            first.write_bytes(data)
            late.write_bytes(data)
            self.assertEqual(selected_seeds(manifest, ("D1", "FORTRESS"), "b" * 64)[0],
                             {"D1": (first, digest), "FORTRESS": (late, digest)})
            late.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "hash differs"):
                selected_seeds(manifest, ("D1", "FORTRESS"), "b" * 64)[0]

    def test_rejects_manifest_for_different_rom(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "manifest.json"
            manifest.write_text(json.dumps({"verify": {"rom_sha256": "a" * 64}, "stops": []}))
            with self.assertRaisesRegex(ValueError, "different ROM"):
                selected_seeds(manifest, ("D1",), "b" * 64)

    def test_rejects_traversal_even_with_well_formed_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "manifest.json"
            manifest.write_text(json.dumps({"stops": [
                {"stop": "D1", "file": "../stop_d1.srm", "sha256": "a" * 64},
            ]}))
            with self.assertRaisesRegex(ValueError, "Invalid seed manifest"):
                selected_seeds(manifest, ("D1",), "b" * 64)


if __name__ == "__main__":
    unittest.main()
