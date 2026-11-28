#!/usr/bin/env python3
"""Unit tests for Scripts/Generate/stage_shallow_root_nexus.py (Act I Shallow Root Nexus)."""
from __future__ import annotations

import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts/Generate"))
sys.path.insert(0, str(ROOT / "Scripts/Proposals"))

import stage_shallow_root_nexus as stager  # noqa: E402
import stage_dungeon_overhaul_20261123 as p2  # noqa: E402

BASE_ROM = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")


class TestShallowRootNexusStager(unittest.TestCase):
    def test_protected_paths_refused(self) -> None:
        protected = [
            Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"),
            Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc"),
            Path("/Users/scawful/Zelda/DevBuilds/Latest/Oracle - Latest.sfc"),
            Path("/Users/scawful/src/hobby/oracle-of-secrets/build/test.sfc"),
        ]
        for target in protected:
            with self.assertRaises(PermissionError, msg=f"Should refuse {target}"):
                stager.check_protected_write_path(target)

    @unittest.skipUnless(BASE_ROM.is_file(), "Base project ROM not present")
    def test_stage_and_idempotency(self) -> None:
        raw = BASE_ROM.read_bytes()
        buf = bytearray(raw)
        edits = stager.stage_shallow_root_nexus(buf)

        # 1. Entrance $87 -> Room $0135 / Dungeon $22
        self.assertEqual(edits["entrance_87"]["room"], "0x0135")
        ent_room = struct.unpack_from("<H", buf, stager.ENT_ARRAYS["Room"][0] + 0x87 * 2)[0]
        ent_dung = buf[stager.ENT_ARRAYS["Dungeon"][0] + 0x87]
        ent_xpos = struct.unpack_from("<H", buf, stager.ENT_ARRAYS["XPos"][0] + 0x87 * 2)[0]
        ent_ypos = struct.unpack_from("<H", buf, stager.ENT_ARRAYS["YPos"][0] + 0x87 * 2)[0]
        self.assertEqual(ent_room, 0x0135)
        self.assertEqual(ent_dung, 0x22)
        self.assertEqual((ent_xpos, ent_ypos), (0x0AF8, 0x27C0))

        # 2. Exit $49 -> Room $0135 -> OW $22 ($0478, $0868)
        ex_room = struct.unpack_from("<H", buf, stager.EXIT_ARRAYS["Room"][0] + 0x49 * 2)[0]
        ex_map = buf[stager.EXIT_ARRAYS["Map"][0] + 0x49]
        ex_x = struct.unpack_from("<H", buf, stager.EXIT_ARRAYS["XLink"][0] + 0x49 * 2)[0]
        ex_y = struct.unpack_from("<H", buf, stager.EXIT_ARRAYS["YLink"][0] + 0x49 * 2)[0]
        self.assertEqual((ex_room, ex_map, ex_x, ex_y), (0x0135, 0x22, 0x0478, 0x0868))

        # 3. Room 0x0022 chest -> Gust Jar ($4D), spr=26, Vampire Bat ($11 sub 02), going-down spiral stair 0x0139
        self.assertEqual(edits["room_0022_chest"]["item"], "0x4D")
        self.assertTrue(edits["room_0022_chest"]["base_slots"])
        for slot in edits["room_0022_chest"]["base_slots"]:
            self.assertEqual(buf[stager.CHEST_TABLE_PC + slot * 3 + 2], 0x4D)
        hdr22_ptr = struct.unpack_from("<H", buf, p2.HEADER_PTR_TABLE_PC + 0x0022 * 2)[0]
        hdr22_pc = p2.HEADER_PTR_TABLE_PC + (hdr22_ptr - 0x8000)
        self.assertEqual(buf[hdr22_pc + 3], 26, "Room 0x0022 must use spriteset 26 for Vampire Bat + Fire Keese")
        p22 = p2.parse_room_object_stream(buf, 0x0022)
        self.assertIn(stager.encode_type2_object(0x139, 14, 42), p22["layers"][0])
        self.assertNotIn(stager.encode_type2_object(0x132, 14, 42), p22["layers"][0])
        spr22_ptr = struct.unpack_from("<H", buf, p2.SPRITE_PTR_TABLE_PC + 0x0022 * 2)[0]
        spr22_pc = p2.snes_to_pc(0x090000 | spr22_ptr)
        spr22_list = []
        idx22 = spr22_pc + 1
        while buf[idx22] != 0xFF:
            b0, b1, sid = buf[idx22], buf[idx22 + 1], buf[idx22 + 2]
            sub = (((b0 >> 5) & 0x03) << 2) | ((b1 >> 5) & 0x03)
            spr22_list.append((sid, sub))
            idx22 += 3
        self.assertEqual(spr22_list, [(0x11, 2)], "Room 0x0022 must host Vampire Bat ($11 sub 02)")

        # 4. Room 0x0135 header, doors (South exit + East 0x18 shutter), sprites (Web/Lily/Mushroom, ZERO $9B)
        hdr135_ptr = struct.unpack_from("<H", buf, p2.HEADER_PTR_TABLE_PC + 0x0135 * 2)[0]
        hdr135_pc = p2.HEADER_PTR_TABLE_PC + (hdr135_ptr - 0x8000)
        hdr135 = buf[hdr135_pc : hdr135_pc + 14]
        self.assertEqual((hdr135[1], hdr135[2], hdr135[3], hdr135[10]), (17, 3, 5, 0x22))
        p135 = p2.parse_room_object_stream(buf, 0x0135)
        self.assertIn(stager.encode_type2_object(0x138, 14, 42), p135["layers"][0])
        self.assertIn(stager.door_pair("South", 10, 0x02), p135["doors"])
        self.assertIn(stager.door_pair("South", 10, 0x12), p135["doors"])
        self.assertIn(stager.door_pair("East", 6, 0x18), p135["doors"])

        # Inspect Room 0x0135 sprites from Bank $09 OOSR pointer table
        spr_ptr = struct.unpack_from("<H", buf, p2.OOSR_SPRITE_PTRS_PC + (0x0135 - 0x128) * 2)[0]
        spr_pc = p2.snes_to_pc(0x090000 | spr_ptr)
        spr_ids: list[int] = []
        idx = spr_pc + 1
        while buf[idx] != 0xFF:
            spr_ids.append(buf[idx + 2])
            idx += 3
        self.assertEqual(spr_ids, [0xB7, 0xAD, 0x66])
        self.assertNotIn(0x9B, spr_ids)

        # 5. Re-staging on an already-staged ROM must succeed cleanly without colliding
        edits2 = stager.stage_shallow_root_nexus(buf)
        self.assertEqual(edits2["entrance_87"]["prev_room"], "0x0135")
        self.assertEqual(edits2["room_0022_chest"]["item"], "0x4D")

        # 6. Bank $A7 tail claim in Data/resource_claims.json covers 0x0022 and 0x0135 streams
        import json
        claims = json.loads((ROOT / "Data/resource_claims.json").read_text(encoding="utf-8"))["claims"]
        a7_claims = [c for c in claims if c.get("id") == "rom-bank-a7-shallow-root-nexus"]
        self.assertEqual(len(a7_claims), 1)
        start = int(a7_claims[0]["start"], 16)
        end = int(a7_claims[0]["end"], 16)
        for key in ("room_0022_objects", "room_0135_objects"):
            pc = int(edits[key]["pc"], 16)
            n = edits[key]["bytes"]
            self.assertGreaterEqual(pc, start)
            self.assertLessEqual(pc + n, end)


if __name__ == "__main__":
    unittest.main()
