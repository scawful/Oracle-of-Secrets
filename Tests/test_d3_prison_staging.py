#!/usr/bin/env python3
"""Unit and invariant checks for D3 Kalyxo Castle & Prison room staging."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRATCH = Path(
    os.environ.get(
        "OOS_D3_SCRATCH",
        "/Users/scawful/src/hobby/oracle-of-secrets-scratch/d3-kalyxo-prison-20261124",
    )
)
SCRIPTS_PROPOSALS = ROOT / "Scripts" / "Proposals"
PLANS_DIR = ROOT / "Scripts" / "Rooms" / "data" / "d3_castle"
BASE_ROM = Path(os.environ.get("OOS_D3_BASE_ROM", str(SCRATCH / "base_10c131f3.sfc")))
STAGED_ROM = Path(os.environ.get("OOS_D3_STAGED_ROM", str(SCRATCH / "d3_rooms_staged.sfc")))

REDESIGN_SCRIPT = SCRIPTS_PROPOSALS / "stage_d3_castle_redesign.py"
PRISON_SCRIPT = SCRIPTS_PROPOSALS / "stage_d3_prison_rooms.py"

PC_CC_PTRS = 0x128090
PC_CC_PROTECTED_START = 0x12C800
PC_CC_PROTECTED_END = 0x12CD31
PC_CC_WINDOW_START = 0x12CE00
PC_CC_WINDOW_END = 0x12E000

PC_SHEET_BANK = 0x4F80
PC_SHEET_MID = 0x505F
PC_SHEET_LO = 0x513E
PC_AUX_GROUPS = 0x5D97

# Vanilla Dungeon Room Object/Door/Sprite pointer tables (LoROM PC addresses)
PC_ROOM_OBJ_PTRS = 0x0F8000
PC_ROOM_DOOR_PTRS = 0x0F83C0
PC_ROOM_SPR_PTRS = 0x04D2B2  # Bank $09:D2B2 -> 2-byte pointers in bank $09


def snes_to_pc(addr: int) -> int:
    bank = (addr >> 16) & 0xFF
    off = addr & 0xFFFF
    if off < 0x8000 and not 0x40 <= (bank & 0x7F) <= 0x6F:
        raise ValueError(f"Unmapped LoROM address ${addr:06X}")
    return ((bank & 0x7F) << 15) | (off & 0x7FFF)


def read_ptr24(rom: bytes, pc_off: int) -> int:
    return int.from_bytes(rom[pc_off : pc_off + 3], "little")


def decode_collision_stream(rom: bytes, snes_ptr: int) -> tuple[dict[int, int], int]:
    """Decode a custom collision stream starting at snes_ptr; return (tiles, end_pc)."""
    cur = snes_to_pc(snes_ptr)
    if not (PC_CC_WINDOW_START <= cur < PC_CC_WINDOW_END):
        raise AssertionError(
            f"Collision pointer ${snes_ptr:06X} (PC 0x{cur:06X}) outside "
            f"[0x{PC_CC_WINDOW_START:06X}, 0x{PC_CC_WINDOW_END:06X})"
        )
    tiles: dict[int, int] = {}
    single_mode = False
    while cur + 1 < PC_CC_WINDOW_END:
        word = rom[cur] | (rom[cur + 1] << 8)
        cur += 2
        if word == 0xFFFF:
            return tiles, cur
        if word == 0xF0F0:
            single_mode = True
            continue
        if single_mode:
            if cur >= PC_CC_WINDOW_END:
                break
            tiles[word] = rom[cur]
            cur += 1
            continue
        if cur + 1 >= PC_CC_WINDOW_END:
            break
        w = rom[cur]
        h = rom[cur + 1]
        cur += 2
        if w == 0 or h == 0:
            raise AssertionError(f"Zero-dimension collision rect {w}x{h}")
        if cur + w * h > PC_CC_WINDOW_END:
            raise AssertionError("Collision rect crosses PC 0x12E000")
        for r in range(h):
            base_off = word + r * 64
            for c in range(w):
                tiles[base_off + c] = rom[cur]
                cur += 1
    raise AssertionError("Unterminated custom collision stream before 0x12E000")


def z3ed_json(args: list[str]) -> dict:
    proc = subprocess.run(["z3ed", *args, "--format=json"], capture_output=True, text=True, check=True)
    return json.loads(proc.stdout)


def decode_room_objects(rom: bytes, room_id: int) -> list[tuple[int, int, int, int, int]]:
    """Decode Type 1/2/3 objects from all 3 object lists of a room stream as (oid, x, y, sz, list_idx)."""
    snes_ptr = read_ptr24(rom, PC_ROOM_OBJ_PTRS + room_id * 3)
    cur = snes_to_pc(snes_ptr)
    cur += 2  # skip floor1/floor2/layout header bytes
    objs: list[tuple[int, int, int, int, int]] = []
    list_idx = 0
    while cur + 1 < len(rom) and list_idx < 3:
        b0 = rom[cur]
        b1 = rom[cur + 1]
        if b0 == 0xFF and b1 == 0xFF:
            cur += 2
            list_idx += 1
            continue
        if b0 == 0xF0 and b1 == 0xFF:
            break
        b2 = rom[cur + 2]
        cur += 3
        if b0 >= 0xFC:
            x = ((b0 & 0x03) << 4) | (b1 >> 4)
            y = ((b1 & 0x0F) << 2) | (b2 >> 6)
            oid = 0x100 + (b2 & 0x3F)
            objs.append((oid, x, y, 0, list_idx))
        elif b2 >= 0xF8:
            oid = 0xF80 | ((b2 & 0x07) << 4) | ((b1 & 0x03) << 2) | (b0 & 0x03)
            objs.append((oid, b0 >> 2, b1 >> 2, 0, list_idx))
        else:
            sz = ((b0 & 0x03) << 2) | (b1 & 0x03)
            objs.append((b2, b0 >> 2, b1 >> 2, sz, list_idx))
    return objs


class TestD3PrisonStaging(unittest.TestCase):
    def test_wave5_castle_plans_exist_and_valid_schema(self) -> None:
        if not REDESIGN_SCRIPT.is_file():
            self.skipTest(f"Missing {REDESIGN_SCRIPT} (Phase A pending)")
        expected_rooms = {
            "0x39_preboss_throne.json": 0x39,
            "0x48_tr_bridge.json": 0x48,
            "0x55_prison_escape.json": 0x55,
            "0x56_west_hall.json": 0x56,
            "0x59_entry_sightline.json": 0x59,
            "0x71_basement_br.json": 0x71,
        }
        for fname, room_id in expected_rooms.items():
            plan_path = PLANS_DIR / fname
            self.assertTrue(plan_path.is_file(), f"Missing plan {plan_path}")
            data = json.loads(plan_path.read_text(encoding="utf-8"))
            self.assertEqual(data["room"], room_id)
            self.assertIsInstance(data.get("edits"), list)
            intent = PLANS_DIR / f"intent_0x{room_id:02X}.json"
            self.assertTrue(intent.is_file(), f"Missing intent {intent}")

    def test_live_rom_guards_refuse_protected_targets(self) -> None:
        missing = [p for p in (REDESIGN_SCRIPT, PRISON_SCRIPT) if not p.is_file()]
        if missing:
            self.skipTest(f"Staging scripts not yet present: {missing}")
        if not BASE_ROM.is_file():
            self.skipTest(f"Baseline scratch ROM not found: {BASE_ROM}")

        protected_targets = [
            Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"),
            ROOT / "Roms" / "oos168.sfc",
            ROOT / "Roms" / "oos168x.sfc",
            ROOT / "DevBuilds" / "bad.sfc",
            Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc"),
        ]
        for script in (REDESIGN_SCRIPT, PRISON_SCRIPT):
            for bad in protected_targets:
                with self.subTest(script=script.name, target=str(bad)):
                    proc = subprocess.run(
                        [
                            sys.executable,
                            str(script),
                            "--baseline-rom",
                            str(BASE_ROM),
                            "--out-rom",
                            str(bad),
                        ],
                        cwd=str(ROOT),
                        capture_output=True,
                        text=True,
                    )
                    self.assertNotEqual(
                        proc.returncode,
                        0,
                        f"{script.name} failed to refuse protected path {bad}: stdout={proc.stdout}",
                    )

    def test_staged_rom_collision_bounds_and_protected_preservation(self) -> None:
        if not (BASE_ROM.is_file() and STAGED_ROM.is_file()):
            self.skipTest(f"Scratch ROMs missing ({BASE_ROM} / {STAGED_ROM})")
        base = BASE_ROM.read_bytes()
        staged = STAGED_ROM.read_bytes()
        self.assertEqual(len(base), len(staged))

        # 1. Protected collision/GFX slice 0x12C800..0x12CD31 & water-fill 0x12E000..0x130000 untouched
        self.assertEqual(
            staged[PC_CC_PROTECTED_START:PC_CC_PROTECTED_END],
            base[PC_CC_PROTECTED_START:PC_CC_PROTECTED_END],
            "0x12C800..0x12CD31 was modified!",
        )
        self.assertEqual(
            staged[PC_CC_WINDOW_END:0x130000],
            base[PC_CC_WINDOW_END:0x130000],
            "Water-fill tail 0x12E000..0x130000 was modified!",
        )

        # 2. Only rooms $54 and $65 changed collision pointers, both strictly in 0x12CE00..0x12DFFF
        for room_id in range(296):
            off = PC_CC_PTRS + room_id * 3
            if room_id in (0x54, 0x65):
                ptr = read_ptr24(staged, off)
                self.assertNotEqual(ptr, 0, f"Room ${room_id:02X} missing collision pointer")
                tiles, end_pc = decode_collision_stream(staged, ptr)
                self.assertLessEqual(end_pc, PC_CC_WINDOW_END)
                if room_id == 0x54:
                    # SW grow pad 2x2 $64 at (15,48)..(16,49)
                    for ty in (48, 49):
                        for tx in (15, 16):
                            self.assertEqual(
                                tiles.get(ty * 64 + tx),
                                0x64,
                                f"Room $54 missing $64 grow pad at ({tx},{ty})",
                            )
                elif room_id == 0x65:
                    # Must contain Minish crack ($65) and shrink pad ($64) tiles
                    vals = set(tiles.values())
                    self.assertIn(0x64, vals, "Room $65 missing $64 shrink pad tiles")
                    self.assertIn(0x65, vals, "Room $65 missing $65 Minish crawl tiles")
            else:
                self.assertEqual(
                    staged[off : off + 3],
                    base[off : off + 3],
                    f"Room ${room_id:02X} collision pointer unexpectedly changed",
                )

        # 3. Global sheets $10, $6F, and $70 pointers + streams preserved byte-for-byte
        #    (V20 prison art routes through World-3 OOSG slots, not global $6F/$70)
        for sid in (0x10, 0x6F, 0x70):
            for tbl in (PC_SHEET_BANK, PC_SHEET_MID, PC_SHEET_LO):
                self.assertEqual(
                    staged[tbl + sid],
                    base[tbl + sid],
                    f"Global sheet ${sid:02X} ptr byte at 0x{tbl+sid:04X} changed",
                )
            s_snes = (base[PC_SHEET_BANK + sid] << 16) | (base[PC_SHEET_MID + sid] << 8) | base[PC_SHEET_LO + sid]
            s_pc = snes_to_pc(s_snes)
            self.assertEqual(staged[s_pc : s_pc + 0x800], base[s_pc : s_pc + 0x800], f"Sheet ${sid:02X} stream changed")
        self.assertEqual(staged[0x11C000:0x11D000], base[0x11C000:0x11D000], "Unused 0x11C000..0x11D000 modified")

        # 4. Aux group $4F points to World-3 OOSG prison sheets: [08, 00, F6, F5]
        aux4f = list(staged[0x5ED3:0x5ED7])
        self.assertEqual(aux4f, [0x08, 0x00, 0xF6, 0xF5], f"Aux group $4F mismatch: {aux4f}")

        # 5. Room $80 (Big Key / Morning Star / $FCA warp) & Room $E3 (Mad Batter $3A) untouched!
        for preserved_room in (0x80, 0xE3):
            self.assertEqual(
                read_ptr24(staged, PC_ROOM_OBJ_PTRS + preserved_room * 3),
                read_ptr24(base, PC_ROOM_OBJ_PTRS + preserved_room * 3),
                f"Room ${preserved_room:02X} object pointer changed",
            )
            self.assertEqual(
                read_ptr24(staged, PC_ROOM_DOOR_PTRS + preserved_room * 3),
                read_ptr24(base, PC_ROOM_DOOR_PTRS + preserved_room * 3),
                f"Room ${preserved_room:02X} door pointer changed",
            )
            spr_off = PC_ROOM_SPR_PTRS + preserved_room * 2
            self.assertEqual(
                staged[spr_off : spr_off + 2],
                base[spr_off : spr_off + 2],
                f"Room ${preserved_room:02X} sprite pointer changed",
            )
            b_desc = z3ed_json(["dungeon-describe-room", f"--rom={BASE_ROM}", f"--room=0x{preserved_room:02X}", "--include-objects"])
            s_desc = z3ed_json(["dungeon-describe-room", f"--rom={STAGED_ROM}", f"--room=0x{preserved_room:02X}", "--include-objects"])
            self.assertEqual(s_desc.get("properties"), b_desc.get("properties"))
            self.assertEqual(s_desc.get("objects"), b_desc.get("objects"))
            self.assertEqual(s_desc.get("sprites"), b_desc.get("sprites"))
            self.assertEqual(s_desc.get("doors"), b_desc.get("doors"))

    def test_staged_rom_room_65_64_54_sprites_headers_and_objects(self) -> None:
        if not STAGED_ROM.is_file():
            self.skipTest(f"Staged ROM missing: {STAGED_ROM}")
        staged = STAGED_ROM.read_bytes()

        # Room $65: 0 static sprites & blockset $4F
        spr65 = z3ed_json(["dungeon-list-sprites", "--room=0x65", f"--rom={STAGED_ROM}"])
        sprites_65 = spr65.get("sprites") if isinstance(spr65.get("sprites"), list) else spr65.get("Dungeon Sprites", {}).get("sprites", [])
        self.assertEqual(len(sprites_65), 0, f"Room $65 must have 0 static sprites, got {sprites_65}")

        d65 = z3ed_json(["dungeon-describe-room", "--room=0x65", f"--rom={STAGED_ROM}"])
        self.assertEqual(d65["properties"]["blockset"], 0x4F)
        raw65 = decode_room_objects(staged, 0x65)
        hole_objs = [(o[1], o[2], o[4]) for o in raw65 if o[0] == 0x6E and o[3] == 1]
        self.assertEqual(
            set(hole_objs),
            {(7, 26, 1), (27, 26, 1)},
            f"Expected 2 (0x6E, size=1) holes on list=1 (BG1) in $65, got {hole_objs}",
        )
        l1_walls_y26 = [o for o in raw65 if o[4] == 1 and o[0] == 0x01 and o[2] == 26]
        self.assertEqual(l1_walls_y26, [], f"Redundant list=1 y=26 walls remain in $65: {l1_walls_y26}")

        # Room $64: blockset $4F, 2 wood tables (0x6E, size=0), 2 BlueSoldier ($41) patrols at (15,6) and (8,22)
        d64 = z3ed_json(["dungeon-describe-room", "--room=0x64", f"--rom={STAGED_ROM}", "--include-objects"])
        self.assertEqual(d64["properties"]["blockset"], 0x4F)
        patrols = [
            (int(s["sprite_id"], 16), s["x"], s["y"], s.get("subtype", 0))
            for s in d64.get("sprites", [])
            if int(s["sprite_id"], 16) == 0x41
        ]
        self.assertIn((0x41, 15, 6, 0), patrols)
        self.assertIn((0x41, 8, 22, 0), patrols)
        raw64 = decode_room_objects(staged, 0x64)
        table_objs = [(o[1], o[2], o[4]) for o in raw64 if o[0] == 0x6E and o[3] == 0]
        self.assertEqual(len(table_objs), 2, f"Expected 2 (0x6E, size=0) wood tables in $64, got {table_objs}")
        self.assertEqual(set(table_objs), {(34, 54, 1), (36, 8, 1)}, f"Expected $64 wood tables on list=1 (Layer 1), got {table_objs}")
        pier_coords = {(o[1], o[2]) for o in raw64 if o[0] == 0x05 and o[3] == 0}
        for xy in ((12, 4), (18, 4), (44, 4), (50, 4), (28, 36), (34, 36)):
            self.assertIn(xy, pier_coords, f"Room $64 missing pier 0x05 at {xy}")

        # Room $54: preserves plinth $129 at (14,15), has SW grow pad $F93 at (15,48),
        # and NW Big Chest $FB1 at (14,9) holding $0B (Full Bow) while Room $66 keeps $25 (Compass)
        d54 = z3ed_json(["dungeon-describe-room", "--room=0x54", f"--rom={STAGED_ROM}", "--include-objects"])
        objs54 = [(int(o["object_id"], 16), o["x"], o["y"], o.get("size", 0)) for o in d54.get("objects", [])]
        self.assertIn((0x129, 14, 15, 0), objs54)
        self.assertIn((0xF93, 15, 48, 12), objs54)
        self.assertIn((0xFB1, 14, 9, 4), objs54)

        ptr = read_ptr24(staged, 0x00EBFB)
        tbl_pc = 0x343880 if ptr == 0x68B880 else 0x00E96E
        rec_len = int.from_bytes(staged[0x00EBF6:0x00EBF8], "little")
        self.assertEqual(rec_len % 3, 0)
        chests = {
            int.from_bytes(staged[tbl_pc + i * 3 : tbl_pc + i * 3 + 2], "little"): staged[tbl_pc + i * 3 + 2]
            for i in range(rec_len // 3)
        }
        self.assertEqual(chests.get(0x8054), 0x0B)
        self.assertEqual(chests.get(0x0066), 0x25)


if __name__ == "__main__":
    unittest.main()
