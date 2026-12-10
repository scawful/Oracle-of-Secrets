"""Exercise the stop-save producer, SRAM copies/checksums and live world audit."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
import stop_saves as ss


class StopSaveWorldTests(unittest.TestCase):
    def produce(self, world=None, inherited=0x40):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            block = bytearray(ss.srm.BLOCK_SIZE)
            block[ss.SAVED_WORLD - ss.BASE] = inherited
            block[0x484] = 0x02  # unrelated Sky quest progress must survive
            block[0x4FE:0x500] = ((0x5A5A - ss.srm.word_sum(block)) & 0xFFFF).to_bytes(2, "little")
            image = bytearray(ss.srm.SRM_SIZE)
            image[:len(block)] = block
            (root / "base.srm").write_bytes(image)
            tracker = {"entries": [], "flags": [], "beats": [{"id": b} for b in dict.fromkeys(s[2] for s in ss.STOPS)]}
            (root / "atlas.json").write_text(json.dumps({"tracker": tracker}))
            (root / "keys.json").write_text(json.dumps({"Dungeon Key Balance": {"dungeons": []}}))
            args = ["--base", str(root / "base.srm"), "--atlas", str(root / "atlas.json"),
                    "--keys-json", str(root / "keys.json"), "--out", str(root / "out"), "--stop", "D8"]
            if world is not None:
                args += ["--world", world]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(ss.main(args), 0)
            produced = (root / "out/stop_d8.srm").read_bytes()
            row = json.loads((root / "out/manifest.json").read_text())["stops"][0]
            for offset in (0, ss.srm.BACKUP_OFFSET):
                copy = produced[offset:offset + ss.srm.BLOCK_SIZE]
                self.assertEqual(ss.srm.word_sum(copy), 0x5A5A)
                self.assertEqual(copy[0x484], 0x02)
                self.assertEqual(copy[ss.SAVED_WORLD - ss.BASE], row["world"]["actual"])
            return row

    def test_default_preserves_inherited_abyss_world(self):
        row = self.produce()
        self.assertEqual(row["world"]["requested"], "preserve")
        self.assertEqual(row["world"]["actual"], 0x40)

    def test_light_fixture_replaces_inherited_world_in_both_valid_sram_copies(self):
        row = self.produce("light")
        self.assertEqual((row["world"]["base"], row["world"]["actual"]), (0x40, 0))
        self.assertTrue(row["audit"]["world"]["ok"])
        self.assertFalse(ss.audit_world(row["world"], 0x40)["ok"])
        self.assertTrue(ss.audit_world(row["world"], 0)["ok"])

    def test_explicit_dark_fixture_from_light_base(self):
        row = self.produce("dark", inherited=0)
        self.assertEqual((row["world"]["base"], row["world"]["actual"]), (0, 0x40))
        self.assertFalse(ss.audit_world(row["world"], 0)["ok"])


if __name__ == "__main__":
    unittest.main()
