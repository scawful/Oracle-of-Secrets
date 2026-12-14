#!/usr/bin/env python3
"""S3 Shrine of Courage owns dungeon ID $00 and everything indexed by it.

scawful 2026-10-19 (decisions archive): "Yes, give S3 its own dungeon ID $00 so
keys and maps stop leaking." The old odd ID $09 shared small-key slot 4 with the
Final Boss Route and D7's compass/big-key/map bits (ShrineofCourage.md, Known
Issues 1). This file keeps every table that is indexed by $040C honest for $00:

1. Data: the OOSD registry and the progression spec both name $00 as Courage, and
   no other ID shares its small-key SRAM byte.
2. Source: OOSD key load/save have no vanilla $02 -> $00 alias; the quest-page
   treasure row for $00 is the $053 big chest (Red Mail, $7EF35B >= 2).
3. Editable ROM (OOS_BASE_ROM or the live bundle, read only, via z3ed): entrance
   $0C -> room $053 is the only entrance with ID $00, no entrance uses an odd ID,
   no spawn point uses $00, and only pause-map slot 0 lists Courage rooms.
4. Compiled ROM (OOS_TEST_ROM/OOS_TEST_SYM, LakeSNES, lakesnes-indicative pending
   Mesen confirmation): keys saved with $040C=$00 and $02 land in $7EF37C and
   $7EF37D respectively and load back without cross-talk.

Control: on a cart built before this change (master bfbbc1fc7) section 4 fails
($02 writes $7EF37C) and the treasure row reads $5A/$03 (Mirror Shield).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
sys.path.insert(0, str(TESTS_DIR))

import test_oosx_stage_a_expansion as oosx  # noqa: E402
import test_post_b1_progression_and_fixes as pb1  # noqa: E402

COURAGE_ID = 0x00
COURAGE_ENTRANCE = 0x0C
COURAGE_ENTRY_ROOM = 0x053
COURAGE_ROOMS = {0x07, 0x17, 0x32, 0x33, 0x43, 0x53, 0x63}
COURAGE_KEY_SLOT = 0x7EF37C
HC_KEY_SLOT = 0x7EF37D
SPAWN_DUNGEON_ID_PC = 0x15C16  # SpawnPointData_dungeon_id $02:DC16, 7 entries
SAVE_KEYS = 0x02A1C7           # OOSX_SaveDungeonKeys_A hook site
LOAD_KEYS_A = (0x02824D, 0x028260)


def snes_to_pc(addr: int) -> int:
    return (((addr >> 16) & 0x7F) << 15) | (addr & 0x7FFF)


def _routine_body(src: str, label: str) -> str:
    m = re.search(rf"^{label}:\s*\n\{{(.*?)^\}}", src, re.S | re.M)
    if not m:
        raise AssertionError(f"{label} not found")
    return m.group(1)


def _z3ed_json(args: list[str]) -> dict:
    z3ed = oosx._find_z3ed_for_shadow()
    if not z3ed:
        raise unittest.SkipTest("z3ed not found (set OOS_Z3ED_BIN)")
    r = subprocess.run([z3ed, *args], capture_output=True, text=True, timeout=180)
    if r.returncode != 0:
        raise AssertionError(f"z3ed {args[0]} failed: {r.stderr[-800:]}")
    out = r.stdout
    start = out.find("{")
    return json.loads(out[start:]) if start >= 0 else {}


class CourageDataAndSourceTests(unittest.TestCase):
    def test_registry_and_progression_spec_agree_on_00(self) -> None:
        reg = json.loads((ROOT / "Data/dungeons/expanded_dungeons.json").read_text(encoding="utf-8"))
        by_id = {int(d["id"], 16): d for d in reg["dungeons"]}
        self.assertIn("Shrine of Courage", by_id[COURAGE_ID]["name"])
        self.assertEqual(int(by_id[COURAGE_ID]["keys_sram"], 16), COURAGE_KEY_SLOT)
        others = [d["id"] for d in reg["dungeons"] if "Courage" in d["name"] and int(d["id"], 16) != COURAGE_ID]
        self.assertEqual(others, [], "another registry ID claims the Shrine of Courage")
        slots = [int(d["keys_sram"], 16) for d in reg["dungeons"]]
        self.assertEqual(len(slots), len(set(slots)), "two dungeon IDs share a small-key byte")

        spec = json.loads((ROOT / "Tests/progression/expectations.json").read_text(encoding="utf-8"))
        s3 = next(v for v in spec.values() if isinstance(v, dict) and "S3" in v)["S3"]
        self.assertEqual(int(s3["dungeon_id"], 16), COURAGE_ID)

    def test_oosd_key_slots_have_no_02_alias(self) -> None:
        src = (ROOT / "Core/oosx_expansion.asm").read_text(encoding="utf-8")
        for label in ("OOSD_LoadDungeonKeys", "OOSD_SaveDungeonKeys"):
            body = _routine_body(src, label)
            self.assertNotRegex(body, r"CMP\.b #\$02\b", f"{label} still aliases $02 onto Courage's slot")
            self.assertIn("$7EF37C, X", body)

    def test_quest_treasure_row_for_00_is_red_mail(self) -> None:
        src = (ROOT / "Menu/menu_draw.asm").read_text(encoding="utf-8")
        body = _routine_body(src, "Menu_OracleTreasureOwned")
        sram = re.search(r"\.sram\s*\n\s*db \$([0-9A-F]{2})", body)
        value = re.search(r"\.value\s*\n\s*db \$([0-9A-F]{2})", body)
        self.assertEqual(int(sram.group(1), 16), 0x5B, "$00 row must read Armor $7EF35B")
        self.assertEqual(int(value.group(1), 16), 0x02, "$00 row: Red Mail is Armor 2")


class CourageEditableRomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom_path = oosx._find_shadow_base_rom()
        if cls.rom_path is None:
            raise unittest.SkipTest("no editable ROM (set OOS_BASE_ROM)")
        cls.rom = cls.rom_path.read_bytes()

    def test_only_entrance_0C_uses_00_and_no_odd_ids(self) -> None:
        data = _z3ed_json(["dungeon-list-entrances", f"--rom={self.rom_path}", "--format=json"])
        rows = data["Dungeon Entrances"]["entrances"]
        users = [(int(e["entrance"], 16), int(e["room"], 16)) for e in rows if int(e["dungeon_id"], 16) == COURAGE_ID]
        self.assertEqual(users, [(COURAGE_ENTRANCE, COURAGE_ENTRY_ROOM)])
        odd = [e["entrance"] for e in rows if int(e["dungeon_id"], 16) & 1 and int(e["dungeon_id"], 16) != 0xFF]
        self.assertEqual(odd, [], "odd dungeon IDs alias word tables (Dungeon_Tables_Expansion.md section 4)")

    def test_no_spawn_point_enters_with_00(self) -> None:
        ids = self.rom[SPAWN_DUNGEON_ID_PC:SPAWN_DUNGEON_ID_PC + 7]
        self.assertNotIn(COURAGE_ID, ids, f"spawn dungeon IDs {ids.hex(' ')}: vanilla Sanctuary used $00")

    def test_courage_rooms_only_in_pause_slot_0(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-courage-") as td:
            out = Path(td) / "pause.json"
            _z3ed_json(["dungeon-pause-map-export", f"--rom={self.rom_path}", "--slot=all", f"--out={out}", "--format=json"])
            data = json.loads(out.read_text(encoding="utf-8"))
        placed: dict[int, set[int]] = {}
        for d in data["dungeons"]:
            rooms = {int(c, 16) for f in d["floors"] for row in f["rows"] for c in row.split() if c != "0F"}
            placed[d["slot"]] = rooms
        self.assertTrue(COURAGE_ROOMS <= placed[COURAGE_ID // 2], f"slot 0 = {sorted(placed[0])}")
        for slot, rooms in placed.items():
            if slot != COURAGE_ID // 2:
                self.assertFalse(COURAGE_ROOMS & rooms, f"slot {slot} lists Courage rooms {sorted(COURAGE_ROOMS & rooms)}")


class CourageIsolatedKeyRoutineTests(unittest.TestCase):
    """Assemble the real OOSD key routines alone (Asar) and execute them (LakeSNES).

    Synthetic image, no game ROM: proves this checkout's source, independent of a cart.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.asar = pb1.find_asar()
        cls.lib = pb1.get_lakesnes_lib()
        if not cls.asar or not cls.lib:
            raise unittest.SkipTest("asar or LakeSNES unavailable")
        src = (ROOT / "Core/oosx_expansion.asm").read_text(encoding="utf-8")
        bodies = "".join(
            f"{label}:\n{{{_routine_body(src, label)}}}\n"
            for label in ("OOSD_LoadDungeonKeys", "OOSD_SaveDungeonKeys")
        )
        asm = ("lorom\nKeysDungeon1C = $7EF450\nKeysDungeon1E = $7EF451\n"
               "ExtendedDungeonKeys = $7EF46B\norg $6C9A00\n" + bodies)
        with tempfile.TemporaryDirectory(prefix="oos-courage-asm-") as td:
            tdir = Path(td)
            (tdir / "k.asm").write_text(asm, encoding="utf-8")
            rom = tdir / "k.sfc"
            rom.write_bytes(bytes(0x400000))
            r = subprocess.run([cls.asar, "--no-title-check", "--fix-checksum=off", "--symbols=wla",
                                f"--symbols-path={tdir / 'k.sym'}", str(tdir / "k.asm"), str(rom)],
                               capture_output=True, text=True)
            if r.returncode:
                raise AssertionError(r.stdout + r.stderr)
            cls.rom = rom.read_bytes()
            cls.labels = pb1.parse_wla_symbols(tdir / "k.sym")

    def test_every_even_id_below_1c_owns_its_byte(self) -> None:
        c = oosx.SramFullRomCpu(self.lib, self.rom, self.labels)
        try:
            c.clear_ram()
            save, load = self.labels["OOSD_SaveDungeonKeys"], self.labels["OOSD_LoadDungeonKeys"]
            for did in range(0x00, 0x1C, 2):
                c.put(0x7E040C, did)
                c.put(0x7EF36F, 0x10 + did)
                c.call(save, m8=True, x8=True, db=0x02, long_call=True)
            for did in range(0x00, 0x1C, 2):
                self.assertEqual(c.get(COURAGE_KEY_SLOT + did // 2), 0x10 + did, f"slot for ${did:02X}")
                c.put(0x7E040C, did)
                c.call(load, m8=True, x8=True, db=0x02, long_call=True)
                self.assertEqual(c.cpu.a & 0xFF, 0x10 + did, f"load ${did:02X}")
        finally:
            c.close()


class CourageCompiledKeySlotTests(unittest.TestCase):
    """lakesnes-indicative pending Mesen confirmation."""

    @classmethod
    def setUpClass(cls) -> None:
        prebuilt = oosx._resolve_prebuilt_rom_and_sym()
        if prebuilt is None:
            raise unittest.SkipTest("set OOS_TEST_ROM/OOS_TEST_SYM to a compiled cart")
        cls.rom_path, cls.sym_path = prebuilt
        cls.rom = cls.rom_path.read_bytes()
        cls.labels = pb1.parse_wla_symbols(cls.sym_path)
        cls.lib = pb1.get_lakesnes_lib()

    def test_treasure_row_bytes(self) -> None:
        sram = self.labels["Oracle_Menu_OracleTreasureOwned_sram"]
        value = self.labels["Oracle_Menu_OracleTreasureOwned_value"]
        self.assertEqual(self.rom[snes_to_pc(sram)], 0x5B)
        self.assertEqual(self.rom[snes_to_pc(value)], 0x02)

    def test_00_and_02_keep_separate_key_bytes(self) -> None:
        if not self.lib:
            self.skipTest("LakeSNES C library unavailable")
        c = oosx.SramFullRomCpu(self.lib, self.rom, self.labels)
        try:
            c.clear_ram()
            for did, count in ((COURAGE_ID, 5), (0x02, 6), (0x08, 7)):
                c.put(0x7E040C, did)
                c.put(0x7EF36F, count)
                c.call(SAVE_KEYS, m8=True, x8=True, db=0x02, long_call=True)
            self.assertEqual(c.get(COURAGE_KEY_SLOT), 5, "Courage key byte overwritten by another ID")
            self.assertEqual(c.get(HC_KEY_SLOT), 6, "$02 must use its own byte $7EF37D")
            self.assertEqual(c.get(0x7EF380), 7)
            for did, expected in ((COURAGE_ID, 5), (0x02, 6)):
                c.put(0x7E040C, did)
                c.put(0x7EF36F, 0)
                c.run_until(LOAD_KEYS_A[0], {LOAD_KEYS_A[1]}, m8=True, x8=True, db=0x02)
                self.assertEqual(c.cpu.a & 0xFF, expected, f"load dungeon ${did:02X}")
        finally:
            c.close()


if __name__ == "__main__":
    unittest.main()
