"""Unit & negative-control tests for Scripts/QA/verify_claim_receipt.py."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "Scripts/QA/verify_claim_receipt.py"
sys.path.insert(0, str(REPO / "Scripts/QA"))
import verify_claim_receipt as vcr  # noqa: E402

AFS_SCRATCH = Path.home() / ".context/projects/oracle-of-secrets/scratchpad"
REAL_RECEIPTS = {
    "credits_reopen": AFS_SCRATCH / "headless_runs/act3_credits_reopen_20261206_run10/proof/RECEIPT.json",
    "gale_dive": AFS_SCRATCH / "headless_runs/act3_d8_gale_dive_fix_20261206/gale-dive-proof.json",
    "fortress_r6": AFS_SCRATCH / "native_runs/act3-fortress-mechanics-20261206-r6/proof_receipt.json",
}


def _make_minimal_png(width: int = 16, height: int = 16) -> bytes:
    """Create a minimal valid 8-bit RGB PNG without external dependencies."""
    def chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\x20\x40\x60" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def _make_minimal_mp4() -> bytes:
    return b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2"


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )


class VerifyClaimReceiptRealWave1Tests(unittest.TestCase):
    def test_real_credits_reopen_receipt_passes(self) -> None:
        p = REAL_RECEIPTS["credits_reopen"]
        if not p.is_file():
            self.skipTest(f"AFS receipt not present: {p}")
        claims = json.dumps({
            "cold_reopen_lw_peacetime.area": "$33",
            "post_clear_slot0_oam25": [224, 72, 236, 60, 0],
            "post_clear_irqthread": 0,
        })
        res = _run_cli("--receipt", str(p), "--claims-json", claims, "--json")
        self.assertEqual(res.returncode, 0, f"Unexpected failure:\n{res.stdout}\n{res.stderr}")
        verdict = json.loads(res.stdout)
        self.assertTrue(verdict["passed"])
        self.assertEqual(verdict["checked_media_count"], 5)
        self.assertEqual(verdict["checked_claims"], 3)

    def test_real_gale_dive_receipt_passes_and_ignores_baseline_reference(self) -> None:
        p = REAL_RECEIPTS["gale_dive"]
        if not p.is_file():
            self.skipTest(f"AFS receipt not present: {p}")
        res = _run_cli(
            "--dir",
            str(p.parent),
            "--claims-json",
            json.dumps({
                "passed": True,
                "stats.oam_time_over_frames": 0,
                "stats.overall_max_slivers": 34,
                "stats.returned_to_orbit_after_dive": True,
            }),
            "--json",
        )
        self.assertEqual(res.returncode, 0, f"Unexpected failure:\n{res.stdout}\n{res.stderr}")
        verdict = json.loads(res.stdout)
        self.assertTrue(verdict["passed"])
        self.assertGreaterEqual(verdict["checked_media_count"], 3)

    def test_real_fortress_r6_receipt_passes(self) -> None:
        p = REAL_RECEIPTS["fortress_r6"]
        if not p.is_file():
            self.skipTest(f"AFS receipt not present: {p}")
        res = _run_cli("--dir", str(p.parent), "--json")
        self.assertEqual(res.returncode, 0, f"Unexpected failure:\n{res.stdout}\n{res.stderr}")
        verdict = json.loads(res.stdout)
        self.assertTrue(verdict["passed"])
        self.assertGreaterEqual(verdict["checked_media_count"], 7)


class VerifyClaimReceiptSyntheticAndNegativeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.rom_bytes = b"OOS-TEST-ROM-BYTES" * 64
        self.rom_sha = hashlib.sha256(self.rom_bytes).hexdigest()
        self.rom_path = self.tmp / "candidate.sfc"
        self.rom_path.write_bytes(self.rom_bytes)
        self.build_path = self.tmp / "candidate.sfc.build.json"
        self.build_path.write_text(
            json.dumps({
                "artifacts": {"output_rom": {"path": str(self.rom_path), "sha256": self.rom_sha}},
                "finish": {"exit_code": 0, "required_gaps": []},
            }),
            encoding="utf-8",
        )
        self.png_bytes = _make_minimal_png(32, 32)
        self.png_sha = hashlib.sha256(self.png_bytes).hexdigest()
        self.shot_path = self.tmp / "01_scene.png"
        self.shot_path.write_bytes(self.png_bytes)
        self.clip_path = self.tmp / "gameplay.mp4"
        self.clip_path.write_bytes(_make_minimal_mp4())

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _base_receipt(self) -> dict:
        return {
            "passed": True,
            "rom": str(self.rom_path),
            "rom_sha256": self.rom_sha,
            "shots": {"scene": {"path": "01_scene.png", "sha256": self.png_sha}},
            "clips": ["gameplay.mp4"],
            "stats": {
                "oam_time_over_frames": 0,
                "oam_range_over_frames": 0,
                "vblank_black_lines": 0,
                "overall_max_slivers": 30,
                "overall_max_sprites": 18,
            },
            "exited_cleanly_to_ow": True,
            "cold_reopen_match": True,
            "ground_truth": {
                "live_rom_path": str(self.rom_path),
                "live_rom_sha256": self.rom_sha,
                "decisions_org_checked_at": "2026-12-06T10:00:00Z",
                "story_canon_checked_at": "2026-12-06T10:00:05Z",
            },
        }

    def _write_receipt(self, data: dict, name: str = "RECEIPT.json") -> Path:
        p = self.tmp / name
        p.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return p

    def test_full_valid_receipt_with_clips_claims_and_ground_truth_passes(self) -> None:
        rec = self._write_receipt(self._base_receipt())
        res = _run_cli(
            "--receipt", str(rec),
            "--rom", str(self.rom_path),
            "--require-clips",
            "--require-ground-truth",
            "--claims-json", json.dumps({"exited_cleanly_to_ow": True, "stats.overall_max_slivers": 30}),
            "--json",
        )
        self.assertEqual(res.returncode, 0, f"{res.stdout}\n{res.stderr}")
        verdict = json.loads(res.stdout)
        self.assertTrue(verdict["passed"])
        self.assertTrue(verdict["checked_ground_truth"])
        self.assertEqual(verdict["checked_claims"], 2)

    def test_rejects_lying_claim_exited_cleanly_to_ow_false_like_board_24(self) -> None:
        data = self._base_receipt()
        data["exited_cleanly_to_ow"] = False
        rec = self._write_receipt(data)
        res = _run_cli(
            "--receipt", str(rec),
            "--claims-json", json.dumps({"exited_cleanly_to_ow": True}),
            "--json",
        )
        self.assertNotEqual(res.returncode, 0)
        verdict = json.loads(res.stdout)
        self.assertFalse(verdict["passed"])
        joined = "\n".join(verdict["errors"])
        self.assertIn("exited_cleanly_to_ow", joined)
        self.assertIn("Claim mismatch", joined)

    def test_rejects_missing_png(self) -> None:
        data = self._base_receipt()
        data["shots"]["missing"] = "does_not_exist.png"
        rec = self._write_receipt(data)
        res = _run_cli("--receipt", str(rec), "--json")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("Missing PNG", "\n".join(json.loads(res.stdout)["errors"]))

    def test_rejects_corrupt_png_and_bad_png_sha256(self) -> None:
        bad_png = self.tmp / "corrupt.png"
        bad_png.write_bytes(b"NOT A PNG FILE AT ALL 1234567890")
        data = self._base_receipt()
        data["shots"]["corrupt"] = "corrupt.png"
        data["shots"]["scene"]["sha256"] = "0" * 64
        rec = self._write_receipt(data)
        res = _run_cli("--receipt", str(rec), "--json")
        self.assertNotEqual(res.returncode, 0)
        errs = "\n".join(json.loads(res.stdout)["errors"])
        self.assertIn("Invalid PNG magic", errs)
        self.assertIn("Media SHA-256 mismatch", errs)

    def test_rejects_oam_time_over_range_over_vblank_and_sliver_overflow(self) -> None:
        for key, bad_val in (
            ("oam_time_over_frames", 1),
            ("oam_range_over_frames", 1),
            ("vblank_black_lines", 2),
            ("overall_max_slivers", 38),
        ):
            with self.subTest(key=key, bad_val=bad_val):
                data = self._base_receipt()
                data["stats"][key] = bad_val
                rec = self._write_receipt(data, name=f"bad_{key}.json")
                res = _run_cli("--receipt", str(rec), "--json")
                self.assertNotEqual(res.returncode, 0)
                verdict = json.loads(res.stdout)
                self.assertFalse(verdict["passed"])
                self.assertIn(key, "\n".join(verdict["errors"]))

    def test_rejects_mismatched_rom_sha256_and_build_json(self) -> None:
        data = self._base_receipt()
        data["rom_sha256"] = "a" * 64
        rec = self._write_receipt(data)
        res = _run_cli("--receipt", str(rec), "--rom", str(self.rom_path), "--json")
        self.assertNotEqual(res.returncode, 0)
        errs = "\n".join(json.loads(res.stdout)["errors"])
        self.assertIn("ROM SHA-256 mismatch", errs)
        self.assertIn(".build.json", errs)

    def test_rejects_require_clips_when_no_clip_or_filmstrip(self) -> None:
        data = self._base_receipt()
        del data["clips"]
        rec = self._write_receipt(data)
        res = _run_cli("--receipt", str(rec), "--require-clips", "--json")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("--require-clips", "\n".join(json.loads(res.stdout)["errors"]))

    def test_rejects_missing_or_incomplete_ground_truth(self) -> None:
        data = self._base_receipt()
        del data["ground_truth"]
        rec = self._write_receipt(data)
        res = _run_cli("--receipt", str(rec), "--ground-truth", "--json")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("ground_truth", "\n".join(json.loads(res.stdout)["errors"]))

        data2 = self._base_receipt()
        del data2["ground_truth"]["story_canon_checked_at"]
        rec2 = self._write_receipt(data2, name="bad_gt.json")
        res2 = _run_cli("--receipt", str(rec2), "--require-ground-truth", "--json")
        self.assertNotEqual(res2.returncode, 0)
        self.assertIn("story_canon_checked_at", "\n".join(json.loads(res2.stdout)["errors"]))


if __name__ == "__main__":
    unittest.main()
