"""Tests for make_visual_ask packet validation."""
from __future__ import annotations

import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "Scripts" / "Rooms"))

import make_visual_ask as mva  # noqa: E402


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
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", compressed)
        + chunk(b"IEND", b"")
    )


class MakeVisualAskTests(unittest.TestCase):
    def test_incomplete_without_donors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            panel = root / "p.png"
            panel.write_bytes(_png_rgb(800, 600, (30, 40, 50)))
            rc = mva.main(
                [
                    "--out",
                    str(root / "out"),
                    "--rooms",
                    "0x56",
                    "--panel",
                    str(panel),
                    "--sheet",
                    str(panel),
                    "--scale",
                    "2",
                ]
            )
            self.assertEqual(rc, 1)

    def test_ready_packet(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            panel = root / "p.png"
            panel.write_bytes(_png_rgb(800, 600, (30, 40, 50)))
            rc = mva.main(
                [
                    "--out",
                    str(root / "out"),
                    "--rooms",
                    "0x56",
                    "--donors",
                    "ALTTP Hyrule Castle",
                    "--panel",
                    str(panel),
                    "--sheet",
                    str(panel),
                    "--caption",
                    "ROOM 56",
                    "--scale",
                    "2",
                    "--json",
                ]
            )
            self.assertEqual(rc, 0)
            self.assertTrue((root / "out" / "VISUAL_ASK.md").is_file())
            self.assertTrue((root / "out" / "sheet_captioned.png").is_file())


if __name__ == "__main__":
    unittest.main()
