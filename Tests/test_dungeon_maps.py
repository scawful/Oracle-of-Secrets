from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))

import dungeon_maps as dm  # noqa: E402

BASE_ROM = Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc")
PROJ_ROM = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")
Z3ED_BIN = Path(shutil.which("z3ed") or "/Users/scawful/.local/bin/z3ed")


def _synthetic_expanded_rom() -> bytearray:
    """Build a minimal synthetic ROM with expanded template table at $21:9010."""
    data = bytearray(0x120000)
    data[dm.EXP_CHECK] = 0x20  # use TMPL_EXPANDED (0x109010)
    # Seed authentic hand-drawn templates used by our pool:
    # 0x04=full box (0x0B60 x4), 0xBB=SE corner, 0xF0=SOC full, 0xB4=wide box.
    # Remember word_pixels checks nonzero chars from Dungeons/dungeon_maps.bin:
    # char 0x3F5 (0x0BF5) is solid full block, 0x349 (0x1349) is square block.
    seeded = {
        0x00: [0x0BF5, 0x4BF5, 0x8BF5, 0xCBF5],
        0x04: [0x0BF5, 0x4BF5, 0x8BF5, 0xCBF5],
        0x53: [0x0BF5, 0x4BF5, 0x0B00, 0x0B00],  # missing SW/SE
        0x54: [0x0B00, 0x4BF5, 0x0B00, 0xCBF5],  # missing NW/SW
        0xBB: [0x0B00, 0x0B00, 0x0B00, 0x1349],  # SE sub-room
        0xBE: [0x0B00, 0x0B00, 0x8BF5, 0x0B00],  # missing NW/NE/SE
        0xF0: [0x0BF5, 0x4BF5, 0x8BF5, 0xCBF5],
        0xF1: [0x0BF5, 0x4BF5, 0x8BF5, 0xCBF5],
        0xF2: [0x0BF5, 0x4BF5, 0x8BF5, 0xCBF5],
        0xF3: [0x0BF5, 0x4BF5, 0x8BF5, 0xCBF5],
        0xF4: [0x0BF5, 0x4BF5, 0x8BF5, 0xCBF5],
        0xF5: [0x0B00, 0x0B00, 0x8BF5, 0xCBF5],  # broken top half
    }
    for tid, words in seeded.items():
        at = dm.TMPL_EXPANDED + tid * 8
        data[at:at + 8] = b"".join(w.to_bytes(2, "little") for w in words)

    cursor = dm.DATA_START
    # Leave RESERVED (0x575D9..0x57621) and TMPL_PTRS (0x57BE4..0x57C00) untouched.
    for slot in range(14):
        if slot == dm.SLOTS["SOC"]:
            # Simulate vanilla SOC: 3 floors (B1, 1F, 2F), stale rooms, boss_room=0xFFFF, icon_flags=0x00.
            floors = [
                bytes([dm.EMPTY] * 6 + [0x11] + [dm.EMPTY] * 4 + [0x21, 0x22] + [dm.EMPTY] * 5 + [0x32] + [dm.EMPTY] * 6),
                bytes([dm.EMPTY] * 6 + [0x02] + [dm.EMPTY] * 4 + [0x12] + [dm.EMPTY] * 11 + [0x42] + [dm.EMPTY]),
                bytes([dm.EMPTY] * 23 + [0x41, dm.EMPTY]),
            ]
            tmpls = bytes([0x04] * 8)
            fc = 0x21
            boss_rm, boss_fl, flags = 0xFFFF, 0xFF, 0x00
        elif slot == dm.SLOTS["D6"]:
            # Simulate D6 with 0x69 misplaced on 1F, 0xB8/0xB9/0x88 broken templates, 0xC8 SE boss.
            b2 = [dm.EMPTY] * 25
            b2[1 * 5 + 1] = 0xC8
            b2[2 * 5 + 0], b2[2 * 5 + 1], b2[2 * 5 + 2], b2[2 * 5 + 3] = 0xD7, 0xD8, 0xD9, 0xDA
            b1 = [dm.EMPTY] * 25
            b1[1 * 5 + 1], b1[1 * 5 + 2] = 0xA8, 0xA9
            b1[2 * 5 + 1], b1[2 * 5 + 2] = 0xB8, 0xB9
            f1 = [dm.EMPTY] * 25
            f1[0 * 5 + 3] = 0x69
            f1[1 * 5 + 1], f1[1 * 5 + 2], f1[1 * 5 + 3] = 0x77, 0x78, 0x79
            f1[2 * 5 + 1], f1[2 * 5 + 2], f1[2 * 5 + 3] = 0x87, 0x88, 0x89
            f1[3 * 5 + 1], f1[3 * 5 + 2], f1[3 * 5 + 3] = 0x97, 0x98, 0x99
            floors = [bytes(b2), bytes(b1), bytes(f1)]
            tmap = {0xB8: 0xBE, 0xB9: 0x53, 0x69: 0x54, 0xC8: 0xBB, 0x78: 0x53, 0x88: 0x54}
            tmpls = bytes([tmap.get(r, 0x04) for g in floors for r in g if r != dm.EMPTY])
            fc = 0x12
            boss_rm, boss_fl, flags = 0x00C8, 0xFE, 0x00
        else:
            floors = [bytes([0x20 + slot] + [dm.EMPTY] * 24)]
            tmpls = bytes([0x04])
            fc = 0x10
            boss_rm, boss_fl, flags = 0x000F, 0xFF, 0x80

        if cursor + len(floors) * 25 > 0x575D9 and cursor < 0x57621:
            cursor = 0x57621
        rp = cursor
        for fg in floors:
            data[cursor:cursor + 25] = fg
            cursor += 25
        if cursor + len(tmpls) > dm.TMPL_PTRS and cursor < dm.TMPL_PTRS + 28:
            cursor = dm.TMPL_PTRS + 28
        tp = cursor
        data[cursor:cursor + len(tmpls)] = tmpls
        cursor += len(tmpls)

        data[dm.FLOOR_COUNTS + slot * 2] = fc
        data[dm.ROOM_PTRS + slot * 2:dm.ROOM_PTRS + slot * 2 + 2] = (0x8000 | (rp & 0x7FFF)).to_bytes(2, "little")
        data[dm.TMPL_PTRS + slot * 2:dm.TMPL_PTRS + slot * 2 + 2] = (0x8000 | (tp & 0x7FFF)).to_bytes(2, "little")
        data[dm.BOSS_ROOMS + slot * 2:dm.BOSS_ROOMS + slot * 2 + 2] = boss_rm.to_bytes(2, "little")
        data[dm.BOSS_FLOORS + slot * 2] = boss_fl
        data[dm.BOSS_FLOORS + slot * 2 + 1] = flags
    return data


def _synthetic_inventory(dungeon_id: str, room_ids: list[int], doors_by_room: dict[int, list[str]]) -> dict:
    full_fp = ["1" * 16] * 16
    se_fp = ["0" * 16] * 8 + ["0" * 8 + "1" * 8] * 8
    rows = []
    for r in room_ids:
        is_boss = dungeon_id == "D6" and r == 0xC8
        rows.append({
            "dungeon": dungeon_id,
            "room": f"0x{r:02X}",
            "name": f"Room {r:02X}",
            "layout": 7,
            "used": [3] if is_boss else [0, 1, 2, 3],
            "joined": [],
            "doors": doors_by_room.get(r, []),
            "footprint": se_fp if is_boss else full_fp,
            "render": f"room_{r:02X}.png",
            "best_template": "0xBB" if is_boss else "0x04",
            "iou": 1.0,
        })
    return {"rooms": rows}


class DungeonMapAuditAndRepairTest(unittest.TestCase):
    def test_location_registry_resolves_soc_and_d6_floors(self):
        soc = dm.location_registry_entry("SOC")
        d6 = dm.location_registry_entry("D6")
        self.assertIsNotNone(soc)
        self.assertIsNotNone(d6)
        self.assertIsNone(soc["boss_room"])
        self.assertEqual(d6["boss_room"], 0xC8)
        self.assertEqual(
            set(soc["rooms"]),
            {0x07, 0x17, 0x32, 0x33, 0x43, 0x53, 0x63},
        )
        self.assertEqual(dm.expected_room_floors("D6")[0x69], "B1")
        self.assertEqual(dm.expected_room_floors("SOC")[0x63], "B2")
        self.assertEqual(dm.expected_room_floors("SOC")[0x07], "B1")
        self.assertEqual(dm.expected_room_floors("SOC")[0x53], "1F")

    def test_audit_catches_d6_misplaced_room_and_missing_soc_rooms(self):
        rom = bytes(_synthetic_expanded_rom())
        d6_inv = _synthetic_inventory(
            "D6",
            [0x69, 0x77, 0x78, 0x79, 0x87, 0x88, 0x89, 0x97, 0x98, 0x99,
             0xA8, 0xA9, 0xB8, 0xB9, 0xC8, 0xD7, 0xD8, 0xD9, 0xDA],
            {},
        )
        d6_audit = dm.audit_dungeon_map(rom, "D6", inventory=d6_inv, exempt_low_iou_rooms={0xC8})
        self.assertFalse(d6_audit["ok"])
        self.assertEqual(
            d6_audit["floor_mismatches"],
            [{"room": "0x69", "rom_floor": "1F", "registry_floor": "B1"}],
        )
        bad_shapes = {entry["room"] for entry in d6_audit["shape_mismatches"]}
        self.assertTrue({"0x69", "0x78", "0x88", "0xB8", "0xB9"}.issubset(bad_shapes))

        soc_audit = dm.audit_dungeon_map(rom, "SOC")
        self.assertFalse(soc_audit["ok"])
        self.assertIn("0x53", soc_audit["missing_rooms"])
        self.assertTrue(soc_audit["extra_rooms"])
        self.assertTrue(soc_audit["boss_issues"])

    def test_draft_and_repack_repairs_d6_and_soc_cleanly(self):
        rom = bytes(_synthetic_expanded_rom())
        d6_rooms = [0x69, 0x77, 0x78, 0x79, 0x87, 0x88, 0x89, 0x97, 0x98, 0x99,
                    0xA8, 0xA9, 0xB8, 0xB9, 0xC8, 0xD7, 0xD8, 0xD9, 0xDA]
        d6_inv = _synthetic_inventory("D6", d6_rooms, {})
        d6_spec = dm.draft_spec(rom, "D6", d6_inv)
        # 0x69 must move off 1F onto B1 aligned at (2, 0), and broken blank-quadrant shapes fixed.
        self.assertEqual(d6_spec["boss"], "C8")
        b1_grid = [int(c, 16) for row in d6_spec["floors"][1]["rows"] for c in row.split()]
        f1_grid = [int(c, 16) for row in d6_spec["floors"][2]["rows"] for c in row.split()]
        self.assertEqual(b1_grid[0 * 5 + 2], 0x69)
        self.assertNotIn(0x69, f1_grid)
        for repaired in ("69", "78", "88", "B8", "B9"):
            self.assertEqual(d6_spec["shapes"][repaired], "04")

        soc_rooms = [0x07, 0x17, 0x32, 0x33, 0x43, 0x53, 0x63]
        soc_inv = _synthetic_inventory("SOC", soc_rooms, {})
        soc_spec = dm.draft_spec(rom, "SOC", soc_inv)
        self.assertEqual(soc_spec["boss"], "0F")
        self.assertEqual(soc_spec["shapes"]["53"], "04")

        maps = [dm.MapRom(rom).dungeon(s) for s in range(14)]
        maps[dm.SLOTS["SOC"]] = dm.spec_map(soc_spec)
        maps[dm.SLOTS["D6"]] = dm.spec_map(d6_spec)
        after = bytes(dm.repack(rom, maps))

        # Both SOC and D6 must now pass audit cleanly (boss icon hidden on SOC despite prior 0xFFFF).
        self.assertTrue(dm.audit_dungeon_map(after, "SOC", inventory=soc_inv)["ok"])
        self.assertTrue(dm.audit_dungeon_map(after, "D6", inventory=d6_inv, exempt_low_iou_rooms={0xC8})["ok"])

    def test_repack_normalizes_ffff_no_boss_to_hidden_icon(self):
        rom = _synthetic_expanded_rom()
        maps = [dm.MapRom(rom).dungeon(s) for s in range(14)]
        after = dm.repack(bytes(rom), maps)
        soc = dm.MapRom(after).dungeon(dm.SLOTS["SOC"])
        self.assertEqual(soc["boss_floor"], -1)
        self.assertTrue(soc["boss_icon_flags"] & 0x80)

    @unittest.skipUnless(
        BASE_ROM.is_file() and PROJ_ROM.is_file() and Z3ED_BIN.is_file(),
        "Local RO ROMs and z3ed required for real-ROM pause-map audit check",
    )
    def test_real_rom_soc_and_d6_repair_pipeline(self):
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            proj_cp = tdp / "proj_ro.sfc"
            shutil.copyfile(PROJ_ROM, proj_cp)
            rom_data = proj_cp.read_bytes()
            sil = dm.silhouettes(rom_data)
            in_use = [i for i, words in enumerate(dm.MapRom(rom_data).templates()) if any(words)]
            dj = {d["id"]: d for d in json.loads(dm.REGISTRY.read_text())["dungeons"]}

            rows = []
            for did in ("SOC", "D6"):
                for r in dj[did]["rooms"]:
                    room = int(r["id"], 16)
                    fp = dm.room_footprint(proj_cp, room, tdp,
                                           [f"--project-context={PROJ_ROM.with_name('project.yaze')}"])
                    grid = [[int(c) for c in row] for row in fp["footprint"]]
                    best_iou, best_t = max(((dm.iou(grid, sil[i]), i) for i in in_use), default=(0.0, 0))
                    rows.append({
                        "dungeon": did, "room": f"0x{room:02X}", "name": r.get("name", ""),
                        **fp, "best_template": f"0x{best_t:02X}", "iou": round(best_iou, 3),
                    })
            inv = {"rooms": rows}

            patched = bytearray(rom_data)
            for did, reach in (("SOC", None), ("D6", {0xC8: {3}})):
                spec = dm.draft_spec(bytes(patched), did, inv, tdp, reach=reach)
                maps = [dm.MapRom(bytes(patched)).dungeon(s) for s in range(14)]
                maps[spec["slot"]] = dm.spec_map(spec)
                after = dm.repack(bytes(patched), maps)
                for slot_hex, words_hex in spec["templates"].items():
                    at = dm.TMPL_EXPANDED + int(slot_hex, 16) * 8
                    after[at:at + 8] = b"".join(int(w, 16).to_bytes(2, "little") for w in words_hex)
                patched = after

            soc_after = dm.audit_dungeon_map(bytes(patched), "SOC", inventory=inv)
            self.assertTrue(soc_after["ok"], soc_after)

            d6_after = dm.audit_dungeon_map(bytes(patched), "D6", inventory=inv, exempt_low_iou_rooms={0xC8})
            self.assertEqual(d6_after["missing_rooms"], [])
            self.assertEqual(d6_after["extra_rooms"], [])
            self.assertEqual(d6_after["floor_mismatches"], [])
            self.assertEqual(d6_after["boss_issues"], [])
            # Verify previously broken D6 rooms (<0.50 IoU) are all repaired cleanly.
            remaining_bad = {m["room"]: m["iou"] for m in d6_after["shape_mismatches"]}
            for fixed_rm in ("0x69", "0x78", "0x79", "0x88", "0x99", "0xA8", "0xA9", "0xB8", "0xD7", "0xD8", "0xD9", "0xDA"):
                self.assertNotIn(fixed_rm, remaining_bad)


if __name__ == "__main__":
    unittest.main()
