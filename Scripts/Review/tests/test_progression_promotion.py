"""Run the D4 promotion gate through the same CLI used by board authors."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "Tests"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_review_board_scripts import write_png
from test_d4_route_regression import dry_pickup_report, surface_report


class ProgressionPromotionTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dest = self.root / "boards"
        self.bundle = self.root / "bundle"
        self.bundle.mkdir()
        self.rom = self.bundle / "rom"
        self.rom.write_bytes(b"disposable progression gate test")
        self.sha = hashlib.sha256(self.rom.read_bytes()).hexdigest()
        self.receipt = self.root / "surface.json"
        self.source = self.root / "input.json"
        self.published = self.dest / "surface" / "board.json"
        self.claim = {"check_id": "pre_mask_surface", "receipt": str(self.receipt)}
        image, _ = write_png(self.root / "surface.png")
        self.packet = {
            "id": "surface", "title": "Zora Temple surface contact",
            "tldr": "Link tried lifting the pot from the surface.",
            "changes": ["Record the contact on this cartridge."],
            "ask": "Review the recorded contact.",
            "baseline_sha256": self.sha,
            "media": [{"path": "media/surface.png", "source_path": str(image)}],
            "factory_gate": {"visual_critic": {"passed": True, "reviewer": "test"}},
            "playtest": {"rom": str(self.rom), "rom_sha256": self.sha,
                         "progression_claims": [self.claim]},
        }

    def publish(self, *args):
        return subprocess.run([
            sys.executable, str(ROOT / "Scripts/Review/publish_board.py"),
            "--dest", str(self.dest), "--bundle", str(self.bundle),
            "--scratch-root", str(self.root / "rollback"), *args,
        ], capture_output=True, text=True)

    def stage(self, report):
        if report is not None:
            self.receipt.write_text(json.dumps(report))
            self.claim["receipt_sha256"] = hashlib.sha256(self.receipt.read_bytes()).hexdigest()
        self.source.write_text(json.dumps(self.packet))
        result = self.publish("--board", str(self.source), "--draft")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_conforming_receipt_promotes_and_audits(self):
        self.stage(surface_report(self.sha))
        promoted = self.publish("--set-status", "surface", "current")
        self.assertEqual(promoted.returncode, 0, promoted.stderr)
        board = json.loads(self.published.read_text())
        self.assertEqual(board["status"], "current")
        self.assertEqual(board["factory_gate"]["progression_claims"][0]["status"], "passed")
        self.assertNotIn("draft", board["factory_gate"])
        audit = self.audit()
        self.assertTrue(audit["ok"], audit["errors"])
        self.receipt.write_text("{}")
        self.assertIn("receipt_sha256", " ".join(self.audit()["errors"]))

    def audit(self):
        cmd = subprocess.run([
            sys.executable, str(ROOT / "Scripts/Review/verify_board_evidence.py"),
            "--board", str(self.published), "--json",
        ], capture_output=True, text=True)
        return json.loads(cmd.stdout)

    def test_surface_alone_cannot_promote_a_full_route_claim(self):
        self.packet["playtest"]["progression_contract"] = "d4_key_origin"
        self.stage(surface_report(self.sha))
        self.assert_blocked("missing checks")
        self.assertIn("zero_key_rescue", " ".join(self.audit()["errors"]))

    def test_observed_dry_pickup_keeps_draft(self):
        self.claim["check_id"] = "pre_mask_w0"
        self.stage(dry_pickup_report(self.sha))
        self.assert_blocked("failed")

    def test_missing_evidence_keeps_draft(self):
        self.stage(None)
        self.assert_blocked("unverified")

    def test_assistance_keeps_draft_even_with_skip(self):
        self.stage(surface_report(self.sha, provenance="fixture"))
        self.assert_blocked("unverified", "--skip-factory-gate")

    def test_board_candidate_must_match_the_playback_or_its_build_receipt(self):
        self.packet["subject"] = {"kind": "room", "candidate_sha256": "d" * 64}
        self.stage(surface_report(self.sha))
        self.assert_blocked("not bound to the board candidate")

    def test_replay_from_another_cartridge_keeps_draft(self):
        self.stage(surface_report("0" * 64))
        self.assert_blocked("unverified")

    def assert_blocked(self, reason, *extra_args):
        original = self.published.read_bytes()
        promoted = self.publish("--set-status", "surface", "current", *extra_args)
        self.assertEqual(promoted.returncode, 1)
        self.assertIn(reason, promoted.stderr)
        self.assertEqual(original, self.published.read_bytes())
        self.assertIn(reason, " ".join(self.audit()["errors"]))
        direct = self.publish("--board", str(self.source), "--replace", *extra_args)
        self.assertEqual(direct.returncode, 1)
        self.assertIn(reason, direct.stderr)
        self.assertEqual(original, self.published.read_bytes())


if __name__ == "__main__":
    unittest.main()
