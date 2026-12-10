"""Unit tests for Scripts/QA/dungeon_proof.py receipt validation."""
from __future__ import annotations

import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "Scripts" / "QA"))

import dungeon_proof as dp  # noqa: E402

ROM_SHA = "a" * 64
SRM_SHA = "b" * 64


def _png_rgb(width: int, height: int, rgb: tuple[int, int, int]) -> bytes:
    raw = b""
    row = bytes(rgb) * width
    for _ in range(height):
        raw += b"\x00" + row
    compressed = zlib.compress(raw, 9)
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", compressed) + chunk(b"IEND", b"")


def _settled_timeline(room: int = 0x56) -> list[dict]:
    return [
        {"module": 7, "submodule": 0, "bright": 0x0F, "room": room, "frame": i, "class": "settled"}
        for i in range(4)
    ]


class DungeonProofTests(unittest.TestCase):
    def _receipt(self, png: Path) -> dict:
        return dp.build_receipt(
            lane="test-lane", rom_sha=ROM_SHA, srm_sha=SRM_SHA,
            steps=["door"], timeline=_settled_timeline(),
            room_before=0, room_after=0x56, bright=15,
            png_paths=[str(png)], door_crossed=True,
        )

    def test_reject_missing_or_invalid_media_on_revalidation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "ok.png"
            png.write_bytes(_png_rgb(8, 8, (40, 80, 120)))
            receipt = self._receipt(png)
            self.assertTrue(receipt["passed"])
            for paths in ([], [str(png.with_name("missing.png"))], [None]):
                with self.subTest(paths=paths):
                    self.assertFalse(dp.validate_receipt({**receipt, "png_paths": paths})["passed"])
            png.write_bytes(b"not a PNG")
            self.assertFalse(dp.validate_receipt(receipt)["passed"])

    def test_reject_mislabelled_raw_state_and_missing_room(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "ok.png"
            png.write_bytes(_png_rgb(8, 8, (40, 80, 120)))
            receipt = self._receipt(png)
            for change in ({"module": 1}, {"submodule": 0x15}, {"bright": 0},
                           {"room": 0x57}, {"room": None}):
                with self.subTest(change=change):
                    timeline = [{**_settled_timeline()[-1], **change}]
                    verdict = dp.validate_receipt({**receipt, "module_sub_timeline": timeline})
                    self.assertFalse(verdict["passed"], change)

    def test_reject_schema_type_errors_without_crashing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "ok.png"
            png.write_bytes(_png_rgb(8, 8, (40, 80, 120)))
            receipt = self._receipt(png)
            for change in ({"door_crossed": "false"}, {"force_sub0_mode": 0},
                           {"passed": "true"}, {"bright": 0}, {"lane": ""},
                           {"room_after": None}, {"steps": [{}]},
                           {"module_sub_timeline": [None]},
                           {"module_sub_timeline": [{"module": "invalid"}]}):
                with self.subTest(change=change):
                    self.assertFalse(dp.validate_receipt({**receipt, **change})["passed"])
            self.assertFalse(dp.validate_receipt([])["passed"])

    def test_builder_retains_failure_after_early_settled_sample(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "ok.png"
            png.write_bytes(_png_rgb(8, 8, (40, 80, 120)))
            timeline = _settled_timeline() + [{"module": 1, "submodule": 0, "bright": 0}]
            receipt = dp.build_receipt(
                lane="test-lane", rom_sha=ROM_SHA, srm_sha=SRM_SHA,
                steps=["door"], timeline=timeline, room_before=0,
                room_after=0x56, bright=15, png_paths=[str(png)], door_crossed=True,
            )
            self.assertEqual(len(receipt["module_sub_timeline"]), len(timeline))
            self.assertFalse(receipt["passed"])

    def test_pass_door_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "ok.png"
            png.write_bytes(_png_rgb(8, 8, (40, 80, 120)))
            receipt = dp.build_receipt(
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
            self.assertTrue(receipt["passed"], receipt["fail_reasons"])
            verdict = dp.validate_receipt(receipt)
            self.assertTrue(verdict["passed"])

    def test_reject_force_sub0_with_climb(self) -> None:
        receipt = dp.build_receipt(
            lane="test-lane",
            rom_sha=ROM_SHA,
            srm_sha=SRM_SHA,
            steps=["climb"],
            timeline=_settled_timeline(),
            room_before=0x56,
            room_after=0x66,
            bright=0x0F,
            png_paths=[],
            climb_proven=True,
            force_sub0_mode=True,
        )
        self.assertFalse(receipt["passed"])
        self.assertFalse(receipt["climb_proven"])

    def test_reject_fade_stall_timeline(self) -> None:
        timeline = [
            {"module": 7, "submodule": 0x15, "bright": 0, "room": 0x56, "frame": i, "class": "fade_stall"}
            for i in range(10)
        ]
        receipt = {
            "schema": dp.SCHEMA_ID,
            "rom_sha": ROM_SHA,
            "srm_sha": SRM_SHA,
            "lane": "x",
            "steps": ["door"],
            "module_sub_timeline": timeline,
            "room_before": 0,
            "room_after": 0x56,
            "bright": 0,
            "climb_proven": False,
            "door_crossed": True,
            "png_paths": [],
            "black_frame": False,
            "settle_class": "fade_stall",
            "force_sub0_mode": False,
            "passed": True,
            "fail_reasons": [],
        }
        verdict = dp.validate_receipt(receipt)
        self.assertFalse(verdict["passed"])

    def test_reject_black_png(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "black.png"
            png.write_bytes(_png_rgb(8, 8, (0, 0, 0)))
            receipt = dp.build_receipt(
                lane="test-lane",
                rom_sha=ROM_SHA,
                srm_sha=SRM_SHA,
                steps=["door"],
                timeline=_settled_timeline(),
                room_before=0,
                room_after=0x56,
                bright=0x0F,
                png_paths=[str(png)],
                door_crossed=True,
            )
            self.assertTrue(receipt["black_frame"])
            self.assertFalse(receipt["passed"])

    def test_evaluate_dungeon_proof(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "ok.png"
            png.write_bytes(_png_rgb(8, 8, (10, 20, 30)))
            receipt = dp.build_receipt(
                lane="test-lane",
                rom_sha=ROM_SHA,
                srm_sha=SRM_SHA,
                steps=["door"],
                timeline=_settled_timeline(),
                room_before=0,
                room_after=0x56,
                bright=0x0F,
                png_paths=[str(png)],
                door_crossed=True,
            )
            out = dp.evaluate_dungeon_proof("door_check", ROM_SHA, receipt)
            self.assertEqual(out["status"], "passed")


if __name__ == "__main__":
    unittest.main()
