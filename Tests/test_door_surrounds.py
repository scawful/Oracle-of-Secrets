#!/usr/bin/env python3
"""Door-surround policy: D4/D5/D6 may stamp; shared vanilla rooms stay off."""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASM = ROOT / "Dungeons" / "door_surrounds.asm"
TABLE = ROOT / "Dungeons" / "generated" / "door_surround_exceptions.asm"
DUNGEONS_ASM = ROOT / "Dungeons" / "dungeons.asm"
DUNGEONS_JSON = ROOT / "Docs" / "Dev" / "Planning" / "dungeons.json"
ROOM_LIMIT = 0x110
OWNERS = {"D4", "D5", "D6"}
# All D5 Glacia rooms < $0110 (Estate $82, Blue Caves $81, Red Caves $89) use full
# 6x4 Minish Cap door frames in Dungeons/estate_door_frames.asm, so legacy stone
# DSR2 door_surrounds ($009F32) stay off on every D5 room to prevent surround clash.
GLACIA_MC_DOOR_FRAME_ROOMS = frozenset(
    {
        0x09E, 0x09F, 0x0AC, 0x0AD, 0x0AE, 0x0AF,
        0x0BB, 0x0BC, 0x0BD, 0x0BE, 0x0BF,
        0x0CB, 0x0CC, 0x0CD, 0x0CE, 0x0CF,
        0x0DB, 0x0DC, 0x0DD,
    }
)
D6_MC_DOOR_FRAME_ROOMS = frozenset(
    {
        0x069, 0x077, 0x078, 0x079, 0x087, 0x088, 0x089,
        0x097, 0x098, 0x099, 0x0A8, 0x0A9, 0x0B8, 0x0B9,
        0x0C8, 0x0D7, 0x0D8, 0x0D9, 0x0DA,
    }
)
D4_MC_DOOR_FRAME_ROOMS = frozenset(
    {
        0x006, 0x016, 0x018, 0x025, 0x026, 0x027, 0x028,
        0x034, 0x035, 0x036, 0x037, 0x038, 0x044, 0x045,
        0x046, 0x10B,
    }
)
# D8 Aether Spire (11 exclusive rooms, sync_style $88, d8_spire_marble) migrated
# to un-clipped 4-tile MC DFR1 doors in Wave 2A, so dsr=0 excludes all 11 rooms
# alongside Glacia, D6, and D4 while preserving World-3 $EF/$F0/$F1 OOSG assets.
D8_AETHER_SPIRE_ROOMS = frozenset(
    {0x090, 0x091, 0x092, 0x093, 0x094, 0x095, 0x096, 0x0A0, 0x0A6, 0x0A7, 0x0B0}
)


def _owners() -> dict[int, set[str]]:
    data = json.loads(DUNGEONS_JSON.read_text(encoding="utf-8"))
    out: dict[int, set[str]] = {}
    for dungeon in data["dungeons"]:
        for room in dungeon["rooms"]:
            out.setdefault(int(room["id"], 16), set()).add(dungeon["id"])
    return out


def _enabled() -> list[int]:
    text = TABLE.read_text(encoding="utf-8")
    start = text.index("Oracle_DoorSurrounds_EnabledRooms:")
    end = text.index("Oracle_DoorSurrounds_EnabledRoomsEnd:")
    body = text[start:end]
    db_lines = [line.split(";", 1)[0] for line in body.splitlines() if re.match(r"\s*db\s", line)]
    raw = [int(tok, 16) for tok in re.findall(r"\$([0-9A-Fa-f]{2})", "\n".join(db_lines))]
    if len(raw) != ROOM_LIMIT:
        raise AssertionError(f"enable table is {len(raw)} bytes, want ${ROOM_LIMIT:04X}")
    return raw


def _exceptions() -> list[tuple[int, int]]:
    text = TABLE.read_text(encoding="utf-8")
    start = text.index("Oracle_DoorSurrounds_Exceptions:")
    end = text.index("Oracle_DoorSurrounds_ExceptionsEnd:")
    pairs = [
        (int(room, 16), int(key, 16))
        for room, key in re.findall(r"dw \$([0-9A-Fa-f]+), \$([0-9A-Fa-f]+)", text[start:end])
    ]
    return pairs


class DoorSurroundPolicyTest(unittest.TestCase):
    def test_only_d4_d5_d6_rooms_are_enabled(self):
        owners = _owners()
        enabled = [i for i, byte in enumerate(_enabled()) if byte]
        # D4, D5, D6, and D8 have all migrated to DFR1 door frames, leaving DSR2 off.
        self.assertEqual(enabled, [])
        for room in enabled:
            self.assertEqual(_enabled()[room], 0x01)
            own = owners.get(room, set())
            self.assertTrue(own, f"room ${room:03X} is enabled but not in dungeons.json")
            self.assertTrue(own <= OWNERS, f"room ${room:03X} belongs to {sorted(own)}")
            self.assertEqual(len(own), 1, f"room ${room:03X} is shared by {sorted(own)}")

    def test_every_exclusive_d4_d5_d6_room_in_window_is_enabled(self):
        owners = _owners()
        enabled = _enabled()
        expected = (
            {
                room
                for room, own in owners.items()
                if own <= OWNERS and len(own) == 1 and room < ROOM_LIMIT
            }
            - GLACIA_MC_DOOR_FRAME_ROOMS
            - D6_MC_DOOR_FRAME_ROOMS
            - D4_MC_DOOR_FRAME_ROOMS
            - D8_AETHER_SPIRE_ROOMS
        )
        got = {i for i, byte in enumerate(enabled) if byte}
        self.assertEqual(got, expected)
        self.assertFalse(got & D6_MC_DOOR_FRAME_ROOMS)
        self.assertFalse(got & D8_AETHER_SPIRE_ROOMS)
        for mc_room in sorted(GLACIA_MC_DOOR_FRAME_ROOMS):
            self.assertNotIn(mc_room, got)
        self.assertNotIn(0x10B, got)  # D4 dam entrance now uses DFR1 ($85)
        self.assertNotIn(0x00, got)
        self.assertNotIn(0x012, got)
        self.assertNotIn(0x08C, got)  # Sky sibling stays off
        self.assertNotIn(0x09C, got)  # Sky sibling stays off
        self.assertNotIn(0x0F7, got)  # Wind Tribe Temple stays off

    def test_other_dungeon_rooms_stay_off(self):
        owners = _owners()
        enabled = _enabled()
        for room, own in owners.items():
            if room >= ROOM_LIMIT:
                continue
            if not (own <= OWNERS):
                self.assertEqual(enabled[room], 0, f"${room:03X} {sorted(own)} must stay off")

    def test_exceptions_are_unique_and_terminated(self):
        pairs = _exceptions()
        self.assertGreater(len(pairs), 100)
        self.assertEqual(len(pairs), len(set(pairs)))
        self.assertEqual(pairs, sorted(pairs))
        tail = TABLE.read_text(encoding="utf-8")
        self.assertIn("Oracle_DoorSurrounds_ExceptionsEnd:\n  dw $FFFF, $FFFF\n", tail)
        self.assertIn('db "DSR2"', tail)
        self.assertIn("dw $0110", tail)

    def test_hook_does_not_consume_bank_2c_or_header(self):
        asm = ASM.read_text(encoding="utf-8")
        wiring = DUNGEONS_ASM.read_text(encoding="utf-8")
        self.assertIn("org $5E8400", asm)
        self.assertIn("assert pc() == $018914", asm)
        self.assertIn("assert pc() == $01B560", asm)
        self.assertIn("assert pc() <= $5E8C00", asm)
        self.assertNotIn("!ENABLE_DUNGEON_DOOR_SURROUNDS", asm)
        self.assertIn('incsrc "Dungeons/door_surrounds.asm"', wiring)
        self.assertIn("door surrounds consumed bank $2C", wiring)
        self.assertNotRegex(asm, r"^\s*!ENABLE_", "door surrounds must not define a feature flag")


if __name__ == "__main__":
    unittest.main()
