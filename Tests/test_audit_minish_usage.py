#!/usr/bin/env python3
"""Unit tests for Scripts/Validate/audit_minish_usage.py."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
VALIDATE_DIR = ROOT / "Scripts" / "Validate"
if str(VALIDATE_DIR) not in sys.path:
    sys.path.insert(0, str(VALIDATE_DIR))

import audit_minish_usage as amu  # noqa: E402


def _encode_type1_object(obj_id: int, x: int, y: int, size: int = 0) -> bytes:
    """Encode a Type-1 ALTTP dungeon object (x, y in 0..63, size in 0..15, obj_id < 0xF8)."""
    b1 = ((x & 0x3F) << 2) | ((size >> 2) & 0x03)
    b2 = ((y & 0x3F) << 2) | (size & 0x03)
    b3 = obj_id & 0xFF
    return bytes([b1, b2, b3])


def _encode_type2_object(obj_id: int, x: int, y: int) -> bytes:
    """Encode a Type-2 ALTTP dungeon object (0x100..0x13F)."""
    low = obj_id & 0x3F
    b1 = 0xFC | ((x >> 4) & 0x03)
    b2 = ((x & 0x0F) << 4) | ((y >> 2) & 0x0F)
    b3 = ((y & 0x03) << 6) | low
    return bytes([b1, b2, b3])


def _snes_addr_from_pc(pc: int) -> int:
    bank = pc // 0x8000
    offset = 0x8000 + (pc % 0x8000)
    return (bank << 16) | offset


def _build_synthetic_rom(*, include_unrecognized_64: bool = False) -> bytearray:
    """Build a minimal 2 MB synthetic LoROM supporting OOSR v2 + room object streams."""
    rom = bytearray(0x200000)

    # OOSR v2 metadata at PC 0x07FE80
    meta_pc = 0x07FE80
    rom[meta_pc : meta_pc + 4] = b"OOSR"
    rom[meta_pc + 4 : meta_pc + 6] = (2).to_bytes(2, "little")
    rom[meta_pc + 6 : meta_pc + 8] = (0x150).to_bytes(2, "little")
    rom[meta_pc + 8 : meta_pc + 12] = (0x09EABC).to_bytes(4, "little")
    rom[meta_pc + 18 : meta_pc + 20] = (0x140).to_bytes(2, "little")
    rom[meta_pc + 20 : meta_pc + 24] = (0x22FE00).to_bytes(4, "little")
    rom[meta_pc + 24 : meta_pc + 28] = (0x09EC00).to_bytes(4, "little")

    # Primary header table lookup at PC 0xB5DC..0xB5E7: LDA.l $228000,X (BF 00 80 22)
    rom[0xB5DC] = 0xBF
    rom[0xB5DD : 0xB5E0] = (0x228000).to_bytes(3, "little")
    rom[0xB5E7] = 0x22  # bank byte of primary header table

    # Object pointer table operand at PC 0x874B..0x874E: LDA.l $1F8000,X
    rom[0x874B] = 0xBF
    rom[0x874C : 0x874F] = (0x1F8000).to_bytes(3, "little")

    # Place default empty header at $22:9000 (PC 0x111000) and non-empty tagged header at $22:9020
    empty_hdr_pc = amu.snes_to_pc(0x229000)
    tag36_hdr_pc = amu.snes_to_pc(0x229020)
    rom[tag36_hdr_pc + 5] = amu.TAG_MINISH_SHUTTER
    rom[tag36_hdr_pc + 6] = amu.TAG_CRUMBLE_FLOOR

    ext_hdr_table_pc = amu.snes_to_pc(0x22FE00)
    prim_hdr_table_pc = amu.snes_to_pc(0x228000)
    for rid in range(0x150):
        ptr = 0x9020 if rid in (0x005, 0x145) else 0x9000
        if rid < 0x140:
            rom[prim_hdr_table_pc + rid * 2 : prim_hdr_table_pc + rid * 2 + 2] = ptr.to_bytes(2, "little")
        else:
            idx = rid - 0x140
            rom[ext_hdr_table_pc + idx * 2 : ext_hdr_table_pc + idx * 2 + 2] = ptr.to_bytes(2, "little")

    # Empty object stream at $25:8000 (PC 0x128000)
    empty_stream_pc = amu.snes_to_pc(0x258000)
    rom[empty_stream_pc : empty_stream_pc + 8] = bytes([0x00, 0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF])

    # Custom streams in Bank $25
    def write_stream(pc: int, layer0_objs: bytes, layer1_objs: bytes = b"") -> int:
        pos = pc
        rom[pos : pos + 2] = b"\x00\x00"
        pos += 2
        rom[pos : pos + len(layer0_objs)] = layer0_objs
        pos += len(layer0_objs)
        rom[pos : pos + 2] = b"\xFF\xFF"
        pos += 2
        rom[pos : pos + len(layer1_objs)] = layer1_objs
        pos += len(layer1_objs)
        rom[pos : pos + 2] = b"\xFF\xFF"
        pos += 2
        rom[pos : pos + 2] = b"\xFF\xFF"
        return _snes_addr_from_pc(pc)

    stream_005 = write_stream(
        amu.snes_to_pc(0x258100),
        _encode_type2_object(0x011C, 20, 20) + _encode_type2_object(0x011C, 46, 15),
    )
    stream_009 = write_stream(
        amu.snes_to_pc(0x258140),
        _encode_type2_object(0x011C, 12, 26)
        + _encode_type2_object(0x0104, 14, 40)
        + _encode_type2_object(0x0105, 14, 32),
    )
    stream_065 = write_stream(
        amu.snes_to_pc(0x258180),
        b"",
        _encode_type1_object(0x006E, 27, 26, size=1) + _encode_type1_object(0x006E, 7, 26, size=1),
    )
    stream_145 = write_stream(
        amu.snes_to_pc(0x2581C0),
        _encode_type1_object(0x006E, 10, 12, size=6),  # subtype 6: overturned big pot
    )

    obj_tbl_pc = amu.snes_to_pc(0x1F8000)
    ext_obj_tbl_pc = amu.snes_to_pc(0x22FE20)
    special = {0x005: stream_005, 0x009: stream_009, 0x065: stream_065, 0x145: stream_145}
    for rid in range(0x150):
        ptr = special.get(rid, 0x258000)
        if rid < 0x140:
            rom[obj_tbl_pc + rid * 3 : obj_tbl_pc + rid * 3 + 3] = ptr.to_bytes(3, "little")
        else:
            idx = rid - 0x140
            rom[ext_obj_tbl_pc + idx * 3 : ext_obj_tbl_pc + idx * 3 + 3] = ptr.to_bytes(3, "little")

    if include_unrecognized_64:
        pass
    return rom


class _StubGrammarContext:
    """Minimal GrammarContext double for isolated unit tests."""

    def __init__(self, rom: bytes, *, root: Path | None = None) -> None:
        self.capacity = 4
        # Map 0: 0x78D single-quad stump; Map 1: 4-quad $64 + $65;
        # Map 2 (fake 0x90 test via map_id override) handled separately in test_false_positives
        self._grids = {
            0: self._blank(0x78D, (4, 5)),
            1: self._blank(0x200, (10, 10), extra=(0x201, (11, 10))),
            2: self._blank(0x999, (2, 2)),
            3: self._blank(0x000, (0, 0)),
        }
        self._quads = {
            0x000: (0x00, 0x00, 0x00, 0x00),
            0x78D: (0x01, 0x01, 0x64, 0x00),
            0x200: (0x64, 0x64, 0x64, 0x64),
            0x201: (0x65, 0x65, 0x00, 0x00),
            0x999: (0x01, 0x64, 0x00, 0x00),
        }

    @staticmethod
    def _blank(tid: int, pos: tuple[int, int], *, extra: tuple[int, tuple[int, int]] | None = None):
        g = [[0] * 32 for _ in range(32)]
        g[pos[1]][pos[0]] = tid
        if extra is not None:
            g[extra[1][1]][extra[1][0]] = extra[0]
        return g

    def screen_grid(self, map_id: int):
        return self._grids[map_id]

    def tile16_quadrant_types(self, map_id: int, tid: int):
        return self._quads[tid]

    def map_label(self, map_id: int) -> str:
        return f"StubMap 0x{map_id:02X}"


class AuditMinishUsageTests(unittest.TestCase):
    def test_decode_room_object_variants(self) -> None:
        pot = amu.decode_room_object(*_encode_type2_object(0x011C, 14, 47), layer=0)
        self.assertEqual((pot.obj_id, pot.x, pot.y), (0x011C, 14, 47))

        custom = amu.decode_room_object(*_encode_type1_object(0x006E, 27, 26, size=9), layer=1)
        self.assertEqual((custom.obj_id, custom.x, custom.y, custom.size, custom.layer), (0x006E, 27, 26, 9, 1))

    def test_scan_underworld_synthetic_oosr_v2(self) -> None:
        rom = bytes(_build_synthetic_rom())
        uw = amu.scan_underworld(rom)
        self.assertEqual(uw["oosr_version"], 2)
        self.assertEqual(uw["room_capacity"], 0x150)
        self.assertEqual(uw["pot_011c_total"], 3)
        self.assertEqual(uw["pot_011c_room_count"], 2)
        self.assertEqual(uw["obj_006e_total"], 3)
        self.assertEqual(uw["obj_006e_room_count"], 2)
        subtypes_145 = [
            inst["custom_subtype"]
            for r in uw["obj_006e_rooms"]
            if r["room_id"] == 0x145
            for inst in r["instances"]
        ]
        self.assertEqual(subtypes_145, [6])
        self.assertEqual([r["room"] for r in uw["tag_36_rooms"]], ["0x005", "0x145"])
        self.assertEqual(uw["d1_cannonball_hole_total"], 2)
        self.assertEqual([r["room"] for r in uw["d1_cannonball_holes"]], ["0x009"])

    def test_audit_rom_flags_single_quad_unrecognized_and_d1_holes(self) -> None:
        rom = bytes(_build_synthetic_rom())
        with mock.patch.object(amu.owg, "GrammarContext", _StubGrammarContext):
            rep = amu.audit_rom(rom, rom_label="synthetic.sfc")
        ow = rep["overworld"]
        self.assertEqual(ow["single_quad_stump_count"], 1)
        self.assertEqual(ow["unrecognized_64_count"], 1)  # 0x999 on map 2
        self.assertEqual(ow["tile65_map_count"], 1)       # 0x201 on map 1
        codes = {f["code"] for f in rep["findings"]}
        self.assertIn("UNRECOGNIZED_64", codes)
        self.assertIn("SINGLE_QUAD_STUMP", codes)
        self.assertIn("D1_CANNONBALL_HOLE_REUSE", codes)

    def test_cli_json_and_exit_gates(self) -> None:
        rom = bytes(_build_synthetic_rom())
        with tempfile.TemporaryDirectory() as tmpdir:
            rom_path = Path(tmpdir) / "syn.sfc"
            rom_path.write_bytes(rom)
            # Mock-free clean check: test CLI against synthetic ROM with stubbed OW 0 maps?
            # Verify --max-ow-maps 0 works cleanly for UW-only gate check!
            proc = subprocess.run(
                [
                    sys.executable,
                    str(VALIDATE_DIR / "audit_minish_usage.py"),
                    "--rom",
                    str(rom_path),
                    "--max-ow-maps",
                    "0",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["schema"], amu.SCHEMA_ID)
            self.assertEqual(payload["underworld"]["pot_011c_total"], 3)

            proc_fail = subprocess.run(
                [
                    sys.executable,
                    str(VALIDATE_DIR / "audit_minish_usage.py"),
                    "--rom",
                    str(rom_path),
                    "--max-ow-maps",
                    "0",
                    "--fail-on-d1-cannonball-reuse",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_fail.returncode, 1)

    def test_live_proto_rom_when_present(self) -> None:
        cand = Path(
            os.environ.get("OOS_TEST_ROM")
            or "/Users/scawful/src/hobby/oracle-of-secrets-scratch/minish-mechanics-20261124/minish_proto.sfc"
        )
        if not cand.is_file():
            self.skipTest("No test ROM available")
        rep = amu.audit_rom(cand.read_bytes(), rom_label=cand.name)
        self.assertEqual(rep["overworld"]["map_capacity"], 192)
        self.assertEqual(rep["underworld"]["room_capacity"], 0x150)
        self.assertEqual(rep["overworld"]["unrecognized_64_count"], 0)
        self.assertGreaterEqual(rep["overworld"]["single_quad_stump_count"], 45)
        self.assertGreaterEqual(rep["underworld"]["pot_011c_total"], 64)
        self.assertGreaterEqual(rep["underworld"]["d1_cannonball_hole_total"], 42)
        guarded_maps = {e["map"] for e in rep["overworld"]["false_positive_64"] if e.get("guarded_in_engine")}
        self.assertEqual(guarded_maps, {"0x90", "0xAD"})


if __name__ == "__main__":
    unittest.main()
