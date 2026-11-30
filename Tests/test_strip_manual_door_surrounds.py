#!/usr/bin/env python3
"""Unit tests for Scripts/Generate/strip_manual_door_surrounds.py."""
from __future__ import annotations

import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts/Generate"))
import strip_manual_door_surrounds as smd  # noqa: E402


def _encode_s1(oid: int, x: int, y: int, size: int = 0) -> bytes:
    b0 = ((x & 0x3F) << 2) | ((size >> 2) & 0x03)
    b1 = ((y & 0x3F) << 2) | (size & 0x03)
    return bytes((b0, b1, oid))


class StripManualDoorSurroundsTest(unittest.TestCase):
    def _build_synthetic_rom(self, room_streams: dict[int, bytes]) -> bytes:
        rom = bytearray(0x200000)
        # OBJ_PTR_LOAD at $01:874B (PC 0x874B): LDA.l $248000,X (BF 00 80 24)
        rom[0x874B:0x874F] = bytes((0xBF, 0x00, 0x80, 0x24))
        # Seed DoorTilemapPositions at PC 0x197E for N(0), S(1), W(2), E(3) pos=0..11
        # N pos 0 -> (14, 4), N pos 6 -> (14, 36); S pos 0 -> (14, 58)
        # W pos 0 -> (2, 15); E pos 0 -> (58, 15)
        n0 = (4 << 7) | (14 << 1)
        n6 = (36 << 7) | (14 << 1)
        s0 = (58 << 7) | (14 << 1)
        w0 = (15 << 7) | (2 << 1)
        e0 = (15 << 7) | (58 << 1)
        struct.pack_into("<H", rom, 0x197E + 0 * 24 + 0 * 2, n0)
        struct.pack_into("<H", rom, 0x197E + 0 * 24 + 6 * 2, n6)
        struct.pack_into("<H", rom, 0x197E + 1 * 24 + 0 * 2, s0)
        struct.pack_into("<H", rom, 0x197E + 2 * 24 + 0 * 2, w0)
        struct.pack_into("<H", rom, 0x197E + 3 * 24 + 0 * 2, e0)

        ptr_pc = ((0x24 & 0x7F) << 15) | 0x0000  # $24:8000 -> PC 0x120000
        write_snes_bank = 0x25
        cursor_pc = ((write_snes_bank & 0x7F) << 15) | 0x0000
        empty_stream = bytes((0x00, 0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF))
        rom[cursor_pc : cursor_pc + len(empty_stream)] = empty_stream
        empty_ptr = (write_snes_bank << 16) | 0x8000
        cursor_pc += len(empty_stream) + 4

        for r in range(296):
            struct.pack_into("<I", rom, ptr_pc + r * 3, empty_ptr)

        for r, stream in room_streams.items():
            off = cursor_pc & 0x7FFF
            snes_ptr = (write_snes_bank << 16) | (0x8000 | off)
            rom[cursor_pc : cursor_pc + len(stream)] = stream
            struct.pack_into("<I", rom, ptr_pc + r * 3, snes_ptr)
            cursor_pc += len(stream) + 4

        return bytes(rom)

    def test_strips_door_adjacent_only_and_preserves_pillars(self) -> None:
        # Room 0x04A: N door at (14,4) -> surrounds at (13,3),(17,3) stripped;
        # unrelated pillar 0x05 at (63,57) and long 0x81 wall (size=5) at (1,14) preserved!
        layer0 = (
            _encode_s1(0x01, 2, 0, 10)          # N wall preserved
            + _encode_s1(0x05, 13, 3, 0)        # N door left surround -> strip
            + _encode_s1(0x05, 17, 3, 0)        # N door right surround -> strip
            + _encode_s1(0x05, 63, 57, 0)       # non-door pillar -> KEEP
            + _encode_s1(0x65, 1, 14, 0)        # W door top surround -> strip
            + _encode_s1(0x81, 1, 18, 0)        # W door bottom trim surround -> strip
            + _encode_s1(0x81, 59, 25, 3)       # long size-3 architectural trim -> KEEP
        )
        doors = struct.pack("<HH", 0x1C00, 0x0002)  # N pos=0 type=$1C, W pos=0 type=$00
        stream = bytes((0xE1, 0x1C)) + layer0 + b"\xFF\xFF" + b"\xF0\xFF" + doors + b"\xFF\xFF" + b"\xFF\xFF"

        rom_bytes = self._build_synthetic_rom({0x04A: stream})
        rep = smd.audit_rom(rom_bytes, [0x04A])
        self.assertEqual(rep["total_matched_objects"], 4)

        with tempfile.TemporaryDirectory() as td:
            in_p = Path(td) / "in.sfc"
            out_p = Path(td) / "out.sfc"
            in_p.write_bytes(rom_bytes)
            res = smd.strip_rom(in_p, out_p, {0x04A})
            self.assertEqual(res["removed_objects"], 4)
            after_rep = smd.audit_rom(out_p.read_bytes(), [0x04A])
            self.assertEqual(after_rep["total_matched_objects"], 0)
            # Check preserved objects still parse intact
            tbl = smd.gwp.room_object_table(out_p.read_bytes(), [0x04A])
            p = smd.snes_to_pc(tbl + 3 * 0x04A)
            ptr = int.from_bytes(out_p.read_bytes()[p : p + 3], "little")
            parsed = smd.parse_room_stream(out_p.read_bytes(), smd.snes_to_pc(ptr))
            kept_coords = [smd.decode_subtype1_coords(rec) for rec in parsed["layers"][0]]
            self.assertEqual(
                kept_coords,
                [(0x01, 2, 0, 10), (0x05, 63, 57, 0), (0x81, 59, 25, 3)],
            )
            self.assertEqual(parsed["doors"], [0x1C00, 0x0002])


if __name__ == "__main__":
    unittest.main()
