"""Unit tests for Lane T7 Item 9 (Scripts/QA/state_library.py)."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

QA_DIR = Path(__file__).resolve().parents[1]
if str(QA_DIR) not in sys.path:
    sys.path.insert(0, str(QA_DIR))

import state_library as sl


def _make_room_rom(room_a_byte: int = 0x11, room_b_byte: int = 0x22, room_a_col: int = 0x00) -> bytes:
    """Create a minimal synthetic LoROM with room header/object/sprite/collision tables."""
    rom = bytearray(0x200000)

    # Room header pointer table at bank $04:$8000 (PC 0x020000)
    rom[sl.ROOM_HEADER_TABLE_PTR_PC:sl.ROOM_HEADER_TABLE_PTR_PC + 2] = (0x8000).to_bytes(2, "little")
    rom[sl.ROOM_HEADER_BANK_PC] = 0x04
    # Room 0x25 header at $04:$9000 (PC 0x021000)
    rom[0x020000 + 0x25 * 2:0x020000 + 0x25 * 2 + 2] = (0x9000).to_bytes(2, "little")
    rom[0x021000:0x021000 + 14] = bytes([room_a_byte] * 14)
    # Room 0x5F header at $04:$9020 (PC 0x021020)
    rom[0x020000 + 0x5F * 2:0x020000 + 0x5F * 2 + 2] = (0x9020).to_bytes(2, "little")
    rom[0x021020:0x021020 + 14] = bytes([room_b_byte] * 14)

    # Room object pointer table at $0A:$8000 (PC 0x050000), read by LDA.l (BF) at $01:874B
    rom[sl.ROOM_OBJECT_TABLE_PTR_PC - 1] = 0xBF
    rom[sl.ROOM_OBJECT_TABLE_PTR_PC:sl.ROOM_OBJECT_TABLE_PTR_PC + 3] = (0x0A8000).to_bytes(3, "little")
    # Room 0x25 object stream at $0A:$9000 (PC 0x051000)
    rom[0x050000 + 0x25 * 3:0x050000 + 0x25 * 3 + 3] = (0x0A9000).to_bytes(3, "little")
    rom[0x051000:0x05100A] = b"\x01\x02\xFF\xFF\xFF\xFF\xFF\xFF\x00\x00"
    # Room 0x5F object stream at $0A:$9020 (PC 0x051020)
    rom[0x050000 + 0x5F * 3:0x050000 + 0x5F * 3 + 3] = (0x0A9020).to_bytes(3, "little")
    rom[0x051020:0x05102A] = b"\x03\x04\xFF\xFF\xFF\xFF\xFF\xFF\x00\x00"

    # Room sprite pointer table at $09:$8000 (PC 0x048000)
    rom[sl.ROOM_SPRITE_TABLE_PTR_PC:sl.ROOM_SPRITE_TABLE_PTR_PC + 2] = (0x8000).to_bytes(2, "little")
    rom[0x048000 + 0x25 * 2:0x048000 + 0x25 * 2 + 2] = (0x9000).to_bytes(2, "little")
    rom[0x049000:0x049005] = b"\x00\x10\x20\x30\xFF"
    rom[0x048000 + 0x5F * 2:0x048000 + 0x5F * 2 + 2] = (0x9020).to_bytes(2, "little")
    rom[0x049020:0x049022] = b"\x00\xFF"

    # Custom collision for room 0x25 if non-zero
    if room_a_col:
        rom[sl.CUSTOM_COLLISION_TABLE_PC + 0x25 * 3:sl.CUSTOM_COLLISION_TABLE_PC + 0x25 * 3 + 3] = (
            (0x268000).to_bytes(3, "little")
        )
        col_pc = sl.snes_to_pc(0x268000)
        rom[col_pc:col_pc + 6] = b"\x10\x00\x01" + bytes([room_a_col]) + b"\xFF\xFF"

    return bytes(rom)


class DummyRuntime:
    def __init__(self, room: int = 0x25, indoors: int = 1, state: bytes = b"STATE-A") -> None:
        self.room = room
        self.indoors = indoors
        self._state = state
        self.loaded: list[bytes] = []

    def probe(self) -> dict:
        return {"indoors": self.indoors, "area": 0x36, "room": self.room, "x": 100, "y": 200, "module": 7}

    def save_state(self) -> bytes:
        return self._state

    def load_state(self, blob: bytes) -> None:
        self.loaded.append(blob)
        self._state = blob


class TestStateLibrary(unittest.TestCase):
    def test_room_data_sha_changes_only_for_modified_room(self) -> None:
        rom1 = _make_room_rom(room_a_byte=0x11, room_b_byte=0x22, room_a_col=0x00)
        rom2 = _make_room_rom(room_a_byte=0x11, room_b_byte=0x22, room_a_col=0x20)
        self.assertNotEqual(sl.room_data_sha_from_rom(rom1, 0x25), sl.room_data_sha_from_rom(rom2, 0x25))
        self.assertEqual(sl.room_data_sha_from_rom(rom1, 0x5F), sl.room_data_sha_from_rom(rom2, 0x5F))

    def test_save_lookup_load_and_provenance_preference(self) -> None:
        rom = _make_room_rom()
        with tempfile.TemporaryDirectory() as tmp:
            lib = sl.StateLibrary(tmp)
            rt_warp = DummyRuntime(room=0x25, state=b"WARP-STATE")
            rt_nat = DummyRuntime(room=0x25, state=b"NAT-STATE")

            lib.save_arrival(rt_warp, room=0x25, door="south", rom_bytes=rom, provenance="warp")
            lib.save_arrival(rt_nat, room=0x25, door="north", rom_bytes=rom, provenance="natural")

            # Lookup without door prefers natural over warp
            best = lib.lookup(0x25, rom_bytes=rom)
            self.assertIsNotNone(best)
            self.assertEqual(best["provenance"], "natural")
            self.assertEqual(best["door"], "north")

            # Lookup restricting to natural excludes warp-only door
            self.assertIsNone(lib.lookup(0x25, door="south", rom_bytes=rom, allowed_provenance=("natural",)))

            # Load verifies SHA-256 and calls runtime.load_state
            loader = DummyRuntime(room=0x00)
            loaded = lib.load_arrival(loader, 0x25, rom_bytes=rom)
            self.assertIsNotNone(loaded)
            self.assertEqual(loader.loaded, [b"NAT-STATE"])

    def test_on_room_arrival_deduplicates_same_room(self) -> None:
        rom = _make_room_rom()
        with tempfile.TemporaryDirectory() as tmp:
            lib = sl.StateLibrary(tmp)
            rt = DummyRuntime(room=0x25, indoors=0)
            self.assertIsNone(lib.on_room_arrival(rt, rom_bytes=rom))
            rt.indoors = 1
            first = lib.on_room_arrival(rt, door="entry", rom_bytes=rom)
            self.assertIsNotNone(first)
            # Same room again -> no duplicate save
            self.assertIsNone(lib.on_room_arrival(rt, door="entry", rom_bytes=rom))
            # Move to 0x5F -> saves again
            rt.room = 0x5F
            second = lib.on_room_arrival(rt, door="entry", rom_bytes=rom)
            self.assertIsNotNone(second)
            self.assertEqual(len(lib.list_entries()), 2)

    def test_invalidate_for_rom_and_room_diff(self) -> None:
        rom1 = _make_room_rom(room_a_byte=0x11, room_b_byte=0x22)
        rom2 = _make_room_rom(room_a_byte=0x99, room_b_byte=0x22)
        with tempfile.TemporaryDirectory() as tmp:
            lib = sl.StateLibrary(tmp)
            lib.save_arrival(DummyRuntime(room=0x25), room=0x25, door="s", rom_bytes=rom1, provenance="natural")
            lib.save_arrival(DummyRuntime(room=0x5F), room=0x5F, door="s", rom_bytes=rom1, provenance="natural")

            dropped = lib.invalidate_for_rom(rom2)
            self.assertEqual([d["room"] for d in dropped], [0x25])
            self.assertIsNone(lib.lookup(0x25, rom_bytes=rom2))
            # 0x5F's room key still matches, but the state came from another build.
            self.assertIsNone(lib.lookup(0x5F, rom_bytes=rom2))
            with self.assertRaises(ValueError):
                lib.lookup(0x5F, rom_bytes=rom2, allow_other_build=True)

            # Now test invalidate_from_room_diff using mocked z3ed output
            lib.save_arrival(DummyRuntime(room=0x25), room=0x25, door="s", rom_bytes=rom2, provenance="natural")
            fake_json = json.dumps({
                "rooms": [
                    {"room": "0x5F", "changed": True, "objects": [{"op": "add"}]},
                    {"room": "0x25", "changed": False},
                ]
            })
            fake_proc = mock.MagicMock(returncode=0, stdout=fake_json, stderr="")
            with mock.patch.object(sl, "find_z3ed", return_value=Path("/fake/z3ed")), \
                 mock.patch.object(sl.subprocess, "run", return_value=fake_proc):
                report = lib.invalidate_from_room_diff(Path("/a.sfc"), Path("/b.sfc"))
            self.assertEqual(report["changed_rooms"], [0x5F])
            self.assertEqual(report["dropped_count"], 1)
            self.assertIsNone(lib.lookup(0x5F, rom_bytes=rom2))
            self.assertIsNotNone(lib.lookup(0x25, rom_bytes=rom2))


class TestStateLibraryFailsLoudly(unittest.TestCase):
    """Empty/failed-input cases from the 2026-12-02 tooling review (HIGH 3/4, MEDIUM 17)."""

    def test_room_key_follows_d4_selector_jsl_on_patched_rom(self) -> None:
        rom = bytearray(_make_room_rom())
        base_key = sl.room_data_sha_from_rom(bytes(rom), 0x25)
        # Patched ROM: JSL $3F8000 + NOPs replaces LDA.l table at $018745.
        rom[0x8745:0x8751] = b"\x22\x00\x80\x3F" + b"\xEA" * 8
        sel = sl.snes_to_pc(0x3F8000)
        rom[sel:sel + 12] = b"\xAF\xA0\x00\x7E" + b"\xBF\x01\x80\x0A\x85\xB8" + b"\xBF\x00"
        rom[sel + 10:sel + 16] = b"\xBF\x00\x80\x0A\x85\xB7"
        self.assertEqual(sl._object_table_snes(bytes(rom)), 0x0A8000)
        self.assertEqual(sl.room_data_sha_from_rom(bytes(rom), 0x25), base_key)
        # An object byte flip must change the key.
        rom[0x051000 + 2] = 0x07
        self.assertNotEqual(sl.room_data_sha_from_rom(bytes(rom), 0x25), base_key)

    def test_room_key_raises_when_object_table_not_found(self) -> None:
        rom = bytearray(_make_room_rom())
        rom[0x8745:0x8751] = b"\xEA" * 12
        with self.assertRaises(ValueError):
            sl.room_data_sha_from_rom(bytes(rom), 0x25)

    def test_room_key_raises_when_object_stream_empty(self) -> None:
        rom = _make_room_rom()
        with self.assertRaises(ValueError):
            sl.room_data_sha_from_rom(rom, 0x40)  # no object pointer for this room

    def test_lookup_requires_rom_bytes(self) -> None:
        rom = _make_room_rom()
        with tempfile.TemporaryDirectory() as tmp:
            lib = sl.StateLibrary(tmp)
            lib.save_arrival(DummyRuntime(room=0x25), room=0x25, door="s", rom_bytes=rom, provenance="natural")
            with self.assertRaises(ValueError):
                lib.lookup(0x25)

    def test_lookup_picks_newest_state(self) -> None:
        rom = _make_room_rom()
        with tempfile.TemporaryDirectory() as tmp:
            lib = sl.StateLibrary(tmp)
            with mock.patch.object(sl.time, "strftime", return_value="2026-01-01T00:00:00Z"):
                lib.save_arrival(DummyRuntime(room=0x25, state=b"OLD"), room=0x25, door="a",
                                 rom_bytes=rom, provenance="natural")
            with mock.patch.object(sl.time, "strftime", return_value="2026-06-01T00:00:00Z"):
                lib.save_arrival(DummyRuntime(room=0x25, state=b"NEW"), room=0x25, door="b",
                                 rom_bytes=rom, provenance="natural")
            self.assertEqual(lib.lookup(0x25, rom_bytes=rom)["door"], "b")

    def test_save_arrival_defaults_to_unknown_provenance(self) -> None:
        rom = _make_room_rom()
        with tempfile.TemporaryDirectory() as tmp:
            lib = sl.StateLibrary(tmp)
            entry = lib.save_arrival(DummyRuntime(room=0x25), room=0x25, door="s", rom_bytes=rom)
            self.assertEqual(entry["provenance"], "unknown")
            self.assertIsNone(lib.lookup(0x25, rom_bytes=rom))


if __name__ == "__main__":
    unittest.main()
