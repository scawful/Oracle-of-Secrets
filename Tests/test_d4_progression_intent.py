import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from Scripts.QA import progression_intent as intent


class D4IntentTests(unittest.TestCase):
    def test_reviewed_contract_loads(self):
        self.assertEqual(intent.load_d4_intent()["id"], "d4_key_origin")

    def test_static_mask_rule_still_covers_the_earlier_regions(self):
        path = intent.ROOT / "Tests/progression/expectations.json"
        rules = json.loads(path.read_text())["rules"]
        rule, = [rule for rule in rules if rule.get("forbid_requires") == "Zora Mask"]
        self.assertEqual(rule["regions"], ["D1", "D2", "D3", "S1"])

    def test_room_change_cannot_redefine_expected_dry_pickup(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            contract = intent.load_d4_intent()
            contract["checks"]["pre_mask_w0"]["small_keys_delta"] = 1
            path = root / intent.CONTRACT
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(contract))
            with patch.object(intent, "ROOT", root), self.assertRaisesRegex(ValueError, "Unreviewed D4 intent"):
                intent.load_d4_intent()

    def test_committed_range_keeps_room_and_intent_reviews_independent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*arguments):
                return subprocess.check_output(["git", *arguments], cwd=root, text=True).strip()

            git("init", "-q")
            git("config", "user.name", "Progression Test")
            git("config", "user.email", "progression@example.invalid")
            contract = root / intent.CONTRACT
            contract.parent.mkdir(parents=True)
            contract.write_text("v1")
            git("add", ".")
            git("commit", "-qm", "baseline")
            base = git("rev-parse", "HEAD")
            contract.write_text("v2")
            git("commit", "-qam", "intent revision")
            reviewed = git("rev-parse", "HEAD")
            with patch.object(intent, "ROOT", root):
                intent.check_change(base)
                room = root / "Dungeons/room.bin"
                room.parent.mkdir()
                room.write_bytes(b"room")
                git("add", ".")
                git("commit", "-qm", "room revision")
                with self.assertRaisesRegex(ValueError, "Dungeons/room.bin"):
                    intent.check_change(base)
                intent.check_change(reviewed)


if __name__ == "__main__":
    unittest.main()
