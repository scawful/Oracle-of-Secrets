"""Fail-closed QA-016 dungeon_proof gate inside verify_claim_receipt."""
from __future__ import annotations

import json
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "Scripts" / "QA"))

import dungeon_proof as dp  # noqa: E402
import verify_claim_receipt as vcr  # noqa: E402

ROM_SHA = "a" * 64
SRM_SHA = "b" * 64


def _png_rgb(width: int, height: int, rgb: tuple[int, int, int]) -> bytes:
    raw = b""
    row = bytes(rgb) * width
    for _ in range(height):
        raw += b"\x00" + row
    compressed = zlib.compress(raw, 9)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", compressed) + chunk(b"IEND", b"")


def _settled_timeline(room: int = 0x56) -> list[dict]:
    return [
        {
            "module": 7,
            "submodule": 0,
            "bright": 0x0F,
            "room": room,
            "frame": i,
            "class": "settled",
        }
        for i in range(4)
    ]


class VerifyClaimDungeonProofGateTests(unittest.TestCase):
    def test_cli_binds_attached_proof_to_claim_rom_and_lane(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            png = root / "ok.png"
            png.write_bytes(_png_rgb(8, 8, (40, 80, 120)))
            proof = dp.build_receipt(
                lane="test-lane", rom_sha=ROM_SHA, srm_sha=SRM_SHA,
                steps=["door"], timeline=_settled_timeline(), room_before=0,
                room_after=0x56, bright=15, png_paths=[str(png)], door_crossed=True,
            )
            (root / "dungeon_proof.json").write_text(json.dumps(proof))
            path = root / "receipt.json"
            for sha, lane, expected in (("c" * 64, "test-lane", 1),
                                         (ROM_SHA, "other-lane", 1),
                                         (ROM_SHA, "test-lane", 0),
                                         (None, "test-lane", 1)):
                with self.subTest(sha=sha, lane=lane):
                    path.write_text(json.dumps({"passed": True, "door_crossed": True,
                                                "rom_sha256": sha, "lane": lane}))
                    result = subprocess.run(
                        [sys.executable, str(REPO / "Scripts/QA/verify_claim_receipt.py"),
                         "--receipt", str(path), "--json"], capture_output=True, text=True,
                    )
                    self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                    self.assertEqual(json.loads(result.stdout)["passed"], expected == 0)

    def test_claim_without_proof_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            receipt = {
                "passed": True,
                "door_crossed": True,
                "claim_type": "door",
                "rom_sha256": ROM_SHA,
            }
            path = root / "receipt.json"
            path.write_text(json.dumps(receipt), encoding="utf-8")
            report = vcr.verify_receipt(path)
            self.assertFalse(report.passed)
            self.assertTrue(any("QA-016" in e for e in report.errors))

    def test_claim_with_passing_proof_ok(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            png = root / "ok.png"
            png.write_bytes(_png_rgb(8, 8, (40, 80, 120)))
            proof = dp.build_receipt(
                lane="test-lane",
                rom_sha=ROM_SHA,
                srm_sha=SRM_SHA,
                steps=["door"],
                timeline=_settled_timeline(),
                room_before=0x00,
                room_after=0x56,
                bright=0x0F,
                png_paths=[str(png)],
                door_crossed=True,
            )
            (root / "dungeon_proof.json").write_text(json.dumps(proof), encoding="utf-8")
            receipt = {
                "passed": True,
                "door_crossed": True,
                "claim_type": "door",
                "rom_sha256": ROM_SHA,
            }
            path = root / "receipt.json"
            path.write_text(json.dumps(receipt), encoding="utf-8")
            report = vcr.verify_receipt(path)
            self.assertTrue(report.passed, report.errors)

    def test_plain_receipt_without_climb_door_skips_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            receipt = {"passed": True, "rom_sha256": ROM_SHA, "note": "sprite OAM check"}
            path = root / "receipt.json"
            path.write_text(json.dumps(receipt), encoding="utf-8")
            report = vcr.verify_receipt(path)
            self.assertTrue(report.passed, report.errors)


if __name__ == "__main__":
    unittest.main()
