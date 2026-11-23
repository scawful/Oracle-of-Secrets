"""Unit tests for Phase 3 upcoming dungeon blueprint stager invariants."""

from __future__ import annotations

from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stage_dungeon_overhaul_20261123 as p2  # noqa: E402
import stage_upcoming_dungeons_20261123 as p3  # noqa: E402


def _write_obj_ptr(buf: bytearray, rid: int, pc: int) -> None:
    snes = p2.pc_to_snes(pc, fastrom=True)
    off = p2.OBJ_PTR_TABLE_PC + rid * 3
    buf[off] = snes & 0xFF
    buf[off + 1] = (snes >> 8) & 0xFF
    buf[off + 2] = (snes >> 16) & 0xFF


def _make_phase3_synthetic_rom(*, with_oosx: bool = False, chest_len_count: int | None = None) -> bytearray:
    """Create a 4MB synthetic OOSR ROM with $0128..$012D, 0x012, 0x022, Abyss, and key drops."""
    buf = bytearray(0x400000)

    # OOSR metadata & Bank $09 sentinel/tail guard
    buf[p2.OOSR_META_PC : p2.OOSR_META_PC + 4] = b"OOSR"
    buf[0x04EAEC : 0x04EAEE] = b"\x00\xFF"
    buf[0x04EC88:0x04ECA0] = b"\xA5" * 24

    # All OOSR POT_PAD_WORDS (0x00DDB9..0x00DDE8) == 0xFFFE
    for rid in range(0x128, 0x140):
        struct.pack_into("<H", buf, p2.POT_PTR_TABLE_PC + rid * 2, 0xFFFE)
        struct.pack_into("<H", buf, p2.OOSR_SPRITE_PTRS_PC + (rid - 0x128) * 2, 0xEAEC)
        struct.pack_into("<H", buf, p2.HEADER_PTR_TABLE_PC + rid * 2, 0x0000)

    # Default header slots in Bank $22 ($B600..$B670)
    base_hdr_pc = p2.HEADER_PTR_TABLE_PC + (0xB600 - 0x8000)
    buf[base_hdr_pc : base_hdr_pc + 14] = b"\x00" * 14
    buf[p2.POT_DATA_BANK_PC + 0x0800 : p2.POT_DATA_BANK_PC + 0x0802] = b"\xFF\xFF"

    for rid in range(296):
        struct.pack_into("<H", buf, p2.HEADER_PTR_TABLE_PC + rid * 2, 0xB600)
        struct.pack_into("<H", buf, p2.POT_PTR_TABLE_PC + rid * 2, 0x8800)
        struct.pack_into("<H", buf, p2.SPRITE_PTR_TABLE_PC + rid * 2, 0xEAEC)

    # Distinct headers & object streams (3 layers terminated with 3 x 0xFFFF) for edited/preserved rooms
    def_obj_pc = 0x0FA000
    buf[def_obj_pc : def_obj_pc + 8] = b"\x00\x00\xFF\xFF\xFF\xFF\xFF\xFF"
    for rid in range(320):
        _write_obj_ptr(buf, rid, def_obj_pc)

    # Give preserved rooms ($0128, 0x012) & Phase-3 base rooms (0x022, 0x004, 0x013..0x015, 0x023..0x024) own headers/streams
    cursor_hdr_pc = p2.HEADER_PTR_TABLE_PC + (0xB500 - 0x8000)
    cursor_obj_pc = 0x0FA100
    custom_rooms = [0x128, 0x0FD, 0x012, 0x022, 0x004, 0x013, 0x014, 0x015, 0x023, 0x024]
    for rid in custom_rooms:
        ptr16 = 0x8000 + (cursor_hdr_pc - p2.HEADER_PTR_TABLE_PC)
        struct.pack_into("<H", buf, p2.HEADER_PTR_TABLE_PC + rid * 2, ptr16)
        buf[cursor_hdr_pc : cursor_hdr_pc + 14] = bytes([0x00, 17, 3, 5, 0, 0, 0, 0, 0, 0, rid & 0xFF, 0, 0, 0])
        cursor_hdr_pc += 14

        h2 = b"\x03\x0C" if rid == 0x022 else b"\x00\x00"  # 0x022 layout=3
        blob = h2 + b"\xFF\xFF\xFF\xFF\xFF\xFF"
        buf[cursor_obj_pc : cursor_obj_pc + len(blob)] = blob
        _write_obj_ptr(buf, rid, cursor_obj_pc)
        cursor_obj_pc += len(blob)

    # Seed $0128 & 0x012 sprite lists + 11 global key_drop sprites across untouched rooms 0x50..0x5A (< 296)
    sp_pc = p2.BANK09_DATA_START_PC
    kd_rooms = list(range(0x50, 0x5B))
    for rid in [0x128, 0x012] + kd_rooms:
        ents = [p2.SpriteEntry(x=8, y=8, sprite_id=(0x76 if rid == 0x012 else 0x05), key_drop=(1 if rid in kd_rooms else 0))]
        blob = p2.encode_sprite_list(0x01, ents)
        ptr16 = 0x8000 + (sp_pc - 0x048000)
        buf[sp_pc : sp_pc + len(blob)] = blob
        if rid < 296:
            struct.pack_into("<H", buf, p2.SPRITE_PTR_TABLE_PC + rid * 2, ptr16)
        else:
            struct.pack_into("<H", buf, p2.OOSR_SPRITE_PTRS_PC + (rid - 0x128) * 2, ptr16)
        sp_pc += len(blob)

    # Populate reusable dead chest records (>= 0x120) at slots 108..167
    for idx in range(p3.CHEST_ALLOC_START_IDX, p3.CHEST_TABLE_RECORDS):
        word = 0x0120 + (idx % 0x10)
        struct.pack_into("<HB", buf, p3.CHEST_TABLE_PC + idx * 3, word, 0x24)
        if with_oosx:
            struct.pack_into("<HB", buf, p3.OOSX_CHEST_TABLE_PC + idx * 3, word, 0x24)
    if chest_len_count is not None:
        struct.pack_into("<H", buf, p3.CHEST_LEN_PC, chest_len_count * 3)
    if with_oosx:
        buf[p3.OOSX_META_PC : p3.OOSX_META_PC + 4] = b"OOSX"

    return buf


class StageUpcomingDungeonsTests(unittest.TestCase):
    def test_dry_run_and_protected_path_refusal(self) -> None:
        raw = bytes(_make_phase3_synthetic_rom())
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            in_rom = tdir / "phase2.sfc"
            in_rom.write_bytes(raw)

            dry_out = tdir / "must_not_exist.sfc"
            rc = p3.main(["--rom", str(in_rom), "--output", str(dry_out)])
            self.assertEqual(rc, 0)
            self.assertFalse(dry_out.exists())

            rc_missing = p3.main(["--rom", str(in_rom), "--apply"])
            self.assertEqual(rc_missing, 2)

            for bad in (tdir / "Roms" / "oos168.sfc", tdir / "DevBuilds" / "bad.sfc", tdir / "base_3a44df47.sfc"):
                with self.assertRaises(ValueError):
                    p3.main(["--rom", str(in_rom), "--apply", "--output", str(bad)])
                with self.assertRaises(ValueError):
                    p3.main(["--rom", str(in_rom), "--out-json", str(bad.with_suffix(".json"))])

    def test_apply_blueprints_layouts_corridor_and_volcanic_hold(self) -> None:
        raw = bytes(_make_phase3_synthetic_rom(with_oosx=False, chest_len_count=111))
        out_bytes, report = p3.apply_blueprints_bytes(raw)
        out_buf = bytearray(out_bytes)

        # Determinism & default Volcanic hold
        out_bytes_2, _ = p3.apply_blueprints_bytes(raw)
        self.assertEqual(out_bytes, out_bytes_2)
        self.assertFalse(report["volcanic_staged"])
        for vrid in (0x004, 0x013, 0x014, 0x015, 0x023, 0x024):
            self.assertEqual(p3._read_room_header(out_buf, vrid), p3._read_room_header(bytearray(raw), vrid))
            self.assertEqual(
                p2.parse_room_object_stream(out_buf, vrid),
                p2.parse_room_object_stream(bytearray(raw), vrid),
            )

        # Preservation flags & POT_PAD_WORDS
        self.assertTrue(report["preserved"]["0x128_identical"])
        self.assertTrue(report["preserved"]["0x129_to_0x12D_identical"])
        self.assertTrue(report["preserved"]["0x012_identical"])
        self.assertEqual(report["preserved"]["key_drop_count_preserved"], 11)
        self.assertEqual(
            out_bytes[0x00DDB9:0x00DDE9],
            b"".join(struct.pack("<H", 0xFFFE) for _ in range(24)),
        )

        # Contiguous chest append starting at index 111 + $01:EBF6 bump + tail $FF clear + Byrna 0x18 in 0x134
        chest_tbl = report["allocators"]["chest_table"]
        self.assertTrue(chest_tbl["managed"])
        new_count = 111 + len(report["chest_edits"])
        self.assertEqual(chest_tbl["chest_count"], new_count)
        self.assertEqual(struct.unpack_from("<H", out_bytes, p3.CHEST_LEN_PC)[0], new_count * 3)
        byrna_slots = [c["slot"] for c in report["chest_edits"] if c["room"] == "0x134"]
        self.assertEqual(len(byrna_slots), 1)
        self.assertEqual(struct.unpack_from("<HB", out_bytes, p3.CHEST_TABLE_PC + byrna_slots[0] * 3), (0x0134, 0x18))
        for tail_slot in range(new_count, p3.CHEST_TABLE_RECORDS):
            self.assertEqual(out_bytes[p3.CHEST_TABLE_PC + tail_slot * 3 : p3.CHEST_TABLE_PC + tail_slot * 3 + 3], b"\xFF\xFF\xFF")

        # Pending/forward OOSS stair hooks & forward stair objects
        hooks = {h["edge"] for h in report["pending_asm_hooks"]}
        self.assertEqual(hooks, {"0x0FD -> 0x13C", "0x022 -> 0x135"})
        pfd = p2.parse_room_object_stream(out_buf, 0x0FD)
        self.assertIn((0x132, 24, 46), [p2.decode_object_triple(r) for r in pfd["layers"][0]])

        # Allocator bounds
        self.assertLessEqual(int(report["allocators"]["bank22_end_pc"], 16), p3.HEADER_ALLOC_END_PC)
        self.assertLessEqual(int(report["allocators"]["bankA7_end_pc"], 16), p3.A7_OBJ_ALLOC_END_PC)
        self.assertLessEqual(int(report["allocators"]["bank29_end_pc"], 16), p2.BANK29_ALLOC_END_PC)
        self.assertLessEqual(int(report["allocators"]["bank5C_end_pc"], 16), p3.POT_ALLOC_END_PC)
        self.assertGreater(report["allocators"]["bank09_free_bytes"], 0)
        self.assertTrue(all(not c["oosx_mirrored"] for c in report["chest_edits"]))

        # All 14 new OOSR rooms enforce layout=7 (h2[1] & 0x1C == 0x1C)
        oosr_14 = (0x13C, 0x13D, 0x13E, 0x130, 0x131, 0x132, 0x133, 0x134, 0x135, 0x136, 0x137, 0x138, 0x139, 0x13A)
        for rid in oosr_14:
            parsed = p2.parse_room_object_stream(out_buf, rid)
            layout = (parsed["header_bytes"][1] >> 2) & 0x07
            self.assertEqual(layout, 7, f"Expected layout=7 for OOSR 0x{rid:03X}, got {layout}")

        # 0x022 keeps layout=3 left vertical corridor & all objects/sprites strictly inside tx < 28 / sx < 14
        p22 = p2.parse_room_object_stream(out_buf, 0x022)
        self.assertEqual((p22["header_bytes"][1] >> 2) & 0x07, 3)
        p22_objs = [p2.decode_object_triple(rec) for rec in p22["layers"][0]]
        self.assertIn((0x132, 14, 42), p22_objs)
        for _, x, y in p22_objs:
            self.assertLess(x, 28, f"0x022 object out of left corridor: x={x}, y={y}")
        sp22_ptr = struct.unpack_from("<H", out_buf, p2.SPRITE_PTR_TABLE_PC + 0x022 * 2)[0]
        _, ents22, _ = p2.parse_sprite_list(out_buf, sp22_ptr)
        for sp in ents22:
            self.assertLess(sp.x, 14, f"0x022 sprite out of left corridor: ({sp.x},{sp.y})")

    def test_include_volcanic_inner_doors_and_oosx_chests(self) -> None:
        buf = _make_phase3_synthetic_rom(with_oosx=True, chest_len_count=111)
        al = p3.Phase3Allocators(buf)
        with self.assertRaises(AssertionError):
            al.write_pot_items(0x130, [(10, 10, 0x08, False)])

        out_bytes, report = p3.apply_blueprints_bytes(bytes(buf), include_volcanic=True)
        self.assertTrue(report["volcanic_staged"])
        out_buf = bytearray(out_bytes)

        # Abyss rooms preserve/author INNER 0x00 quadrant doors & 0x014 drops South bypass
        dirs = {0: "North", 1: "South", 2: "West", 3: "East"}
        expected_inner = {
            0x004: {("North", 6), ("West", 8), ("North", 8)},
            0x013: {("West", 6), ("North", 6), ("North", 8), ("West", 8)},
            0x014: {("West", 6), ("North", 8), ("West", 8)},
            0x015: {("West", 6), ("North", 6), ("North", 8)},
            0x023: {("North", 8)},
            0x024: {("North", 6), ("North", 8), ("West", 8)},
        }
        for rid, want_inner in expected_inner.items():
            st = p2.parse_room_object_stream(out_buf, rid)
            found_open = {(dirs[b1 & 0x03], (b1 >> 4) & 0x0F) for b1, b2 in st["doors"] if b2 == 0x00}
            self.assertTrue(want_inner.issubset(found_open), f"0x{rid:03X} missing inner doors: {want_inner - found_open}")
            if rid == 0x014:
                self.assertFalse(any(dirs[b1 & 0x03] == "South" for b1, _ in st["doors"]))

        self.assertTrue(all(c["oosx_mirrored"] for c in report["chest_edits"]))
        for c in report["chest_edits"]:
            slot = c["slot"]
            base_rec = out_bytes[p3.CHEST_TABLE_PC + slot * 3 : p3.CHEST_TABLE_PC + slot * 3 + 3]
            oosx_rec = out_bytes[p3.OOSX_CHEST_TABLE_PC + slot * 3 : p3.OOSX_CHEST_TABLE_PC + slot * 3 + 3]
            self.assertEqual(base_rec, oosx_rec)
        new_count = report["allocators"]["chest_table"]["chest_count"]
        self.assertEqual(struct.unpack_from("<H", out_bytes, p3.CHEST_LEN_PC)[0], new_count * 3)
        self.assertEqual(out_bytes[p3.OOSX_CHEST_TABLE_PC + new_count * 3 : p3.OOSX_CHEST_TABLE_PC + new_count * 3 + 3], b"\xFF\xFF\xFF")


if __name__ == "__main__":
    unittest.main()
