"""Unit tests for Phase 2 dungeon overhaul stager invariants."""

from __future__ import annotations

from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stage_dungeon_overhaul_20261123 as p2


def _make_synthetic_rom(*, shared_sprite_rooms: tuple[int, ...] = (0x01, 0x02)) -> bytearray:
    """Build a minimal 4MB synthetic LoROM buffer with valid tables & OOSR guards."""
    buf = bytearray(0x400000)

    # Mark OOSR signature and empty sprite list sentinel ($09:EAEC -> 00 FF)
    buf[p2.OOSR_META_PC : p2.OOSR_META_PC + 4] = b"OOSR"
    buf[0x04EAEC] = 0x00
    buf[0x04EAED] = 0xFF
    for i in range(24):
        struct.pack_into("<H", buf, p2.OOSR_SPRITE_PTRS_PC + i * 2, 0xEAEC)

    # Tail guard signature at 0x04EC88..0x04EC9F
    buf[0x04EC88:0x04ECA0] = b"\x5A" * 24

    # Initialize all 296 headers -> unused safe slot $B600, pot ptrs -> $8800, sprites -> $EAEC
    buf[p2.HEADER_PTR_TABLE_PC + (0xB600 - 0x8000) : p2.HEADER_PTR_TABLE_PC + (0xB600 - 0x8000) + 14] = b"\x00" * 14
    buf[p2.POT_DATA_BANK_PC + 0x0800 : p2.POT_DATA_BANK_PC + 0x0802] = b"\xFF\xFF"
    for rid in range(296):
        struct.pack_into("<H", buf, p2.HEADER_PTR_TABLE_PC + rid * 2, 0xB600)
        struct.pack_into("<H", buf, p2.POT_PTR_TABLE_PC + rid * 2, 0x8800)
        struct.pack_into("<H", buf, p2.SPRITE_PTR_TABLE_PC + rid * 2, 0xEAEC)

    # Seed one real shared Bank $09 sprite list at $D502 (PC 0x04D502)
    shared_payload = p2.encode_sprite_list(0x01, [p2.SpriteEntry(x=8, y=8, sprite_id=0x05, key_drop=1)])
    buf[p2.BANK09_DATA_START_PC : p2.BANK09_DATA_START_PC + len(shared_payload)] = shared_payload
    for rid in shared_sprite_rooms:
        struct.pack_into("<H", buf, p2.SPRITE_PTR_TABLE_PC + rid * 2, 0xD502)

    # Default valid terminated object stream (3 layers x 0xFFFF) at Bank $1F offset $A000 (PC 0x0FA000)
    empty_obj = b"\x00\x00\xFF\xFF\xFF\xFF\xFF\xFF"
    buf[0x0FA000 : 0x0FA000 + len(empty_obj)] = empty_obj
    snes_obj = p2.pc_to_snes(0x0FA000, fastrom=True)
    for rid in range(320):
        off = p2.OBJ_PTR_TABLE_PC + rid * 3
        buf[off] = snes_obj & 0xFF
        buf[off + 1] = (snes_obj >> 8) & 0xFF
        buf[off + 2] = (snes_obj >> 16) & 0xFF

    return buf


class StageDungeonOverhaulTests(unittest.TestCase):
    def test_protected_output_and_json_paths_refused(self) -> None:
        bad_paths = [
            Path("/tmp/Oracle-of-Secrets.yazeproj/rom"),
            Path("/tmp/Oracle-of-Secrets/Roms/oos168.sfc"),
            Path("/tmp/Oracle-of-Secrets/DevBuilds/test.sfc"),
            Path("/tmp/base_3a44df47.sfc"),
        ]
        for bp in bad_paths:
            with self.assertRaises(ValueError, msg=f"Expected refusal for {bp}"):
                p2._assert_safe_output_path(bp)

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            fake_rom = tdir / "input.sfc"
            fake_rom.write_bytes(b"\x00" * 16)
            # Mock apply_overhaul_bytes to test main() path guards on --out-json and --output
            orig_apply = p2.apply_overhaul_bytes
            try:
                p2.apply_overhaul_bytes = lambda raw: (
                    raw,
                    {
                        "input_sha256": "a" * 64,
                        "output_sha256": "b" * 64,
                        "sprite_rooms_updated": 0,
                        "key_drop_count_preserved": 11,
                        "object_edits": {"bank29_end_pc": "0x14B840"},
                        "bank09_free_gaps": [(0x04D502, 0x04EC88, 100)],
                    },
                )
                # Dry-run writes nothing to out_sfc
                dry_out = tdir / "should_not_exist.sfc"
                rc = p2.main(["--rom", str(fake_rom), "--output", str(dry_out)])
                self.assertEqual(rc, 0)
                self.assertFalse(dry_out.exists())

                # --apply without --output returns error code 2
                rc_missing = p2.main(["--rom", str(fake_rom), "--apply"])
                self.assertEqual(rc_missing, 2)

                # Protected --output refused
                with self.assertRaises(ValueError):
                    p2.main(["--rom", str(fake_rom), "--apply", "--output", str(tdir / "Roms" / "bad.sfc")])

                # Protected --out-json refused before file creation
                with self.assertRaises(ValueError):
                    p2.main(["--rom", str(fake_rom), "--out-json", str(tdir / "DevBuilds" / "receipt.json")])
            finally:
                p2.apply_overhaul_bytes = orig_apply

    def test_cas_refusals_and_updates(self) -> None:
        buf = _make_synthetic_rom()

        # Room 0x010 custom header at $B610 (PC 0x113610)
        hpc = 0x113610
        struct.pack_into("<H", buf, p2.HEADER_PTR_TABLE_PC + 0x10 * 2, 0xB610)
        buf[hpc + 5] = 0x10
        buf[hpc + 6] = 0x00

        with self.assertRaises(ValueError):
            p2.set_room_tags_cas(buf, 0x10, tag1=0x17, expect_tag1=0x99)
        self.assertEqual(buf[hpc + 5], 0x10)
        res = p2.set_room_tags_cas(buf, 0x10, tag1=0x01, expect_tag1=0x10, tag2=0x17, expect_tag2=0x00)
        self.assertEqual(res["new_tag1"], 0x01)
        self.assertEqual(res["new_tag2"], 0x17)
        self.assertEqual(buf[hpc + 5], 0x01)
        self.assertEqual(buf[hpc + 6], 0x17)

        # Door CAS on room 0x011
        stream_pc = 0x0FB000
        stream_blob = b"\x00\x00\xFF\xFF\xFF\xFF\xF0\xFF" + bytes((0x03, 0x1C)) + b"\xFF\xFF"
        buf[stream_pc : stream_pc + len(stream_blob)] = stream_blob
        snes_11 = p2.pc_to_snes(stream_pc, fastrom=True)
        off11 = p2.OBJ_PTR_TABLE_PC + 0x11 * 3
        buf[off11 : off11 + 3] = bytes((snes_11 & 0xFF, (snes_11 >> 8) & 0xFF, (snes_11 >> 16) & 0xFF))
        with self.assertRaises(ValueError):
            p2.set_door_type_cas(buf, 0x11, direction="East", position=0, expect_type=0x18, new_type=0x00)
        p2.set_door_type_cas(buf, 0x11, direction="East", position=0, expect_type=0x1C, new_type=0x00)
        self.assertEqual(buf[stream_pc + 9], 0x00)

        # Pot CAS on room 0x012
        pot_pc = p2.POT_DATA_BANK_PC + 0x0900
        struct.pack_into("<H", buf, p2.POT_PTR_TABLE_PC + 0x12 * 2, 0x8900)
        struct.pack_into("<HB", buf, pot_pc, 0x0412, 0x08)
        buf[pot_pc + 3 : pot_pc + 5] = b"\xFF\xFF"
        with self.assertRaises(ValueError):
            p2.set_pot_item_cas(buf, 0x12, index=0, expect_pos=0x9999, expect_item=0x08, new_item=0x04)
        p2.set_pot_item_cas(buf, 0x12, index=0, expect_pos=0x0412, expect_item=0x08, new_item=0x04)
        self.assertEqual(buf[pot_pc + 2], 0x04)

    def test_bank09_shared_pointer_detachment_and_guards(self) -> None:
        buf = _make_synthetic_rom(shared_sprite_rooms=(0x01, 0x02))
        guard_before = bytes(buf[p2.OOSR_SPRITE_GUARD_START_PC:p2.OOSR_SPRITE_GUARD_END_PC])
        tail_before = bytes(buf[0x04EC88:0x04ECA0])

        alloc = p2.Bank09SpriteAllocator(buf)
        res = alloc.write_room_sprites(
            0x01,
            0x01,
            [
                p2.SpriteEntry(x=7, y=8, sprite_id=0x05, key_drop=1),
                p2.SpriteEntry(x=22, y=22, sprite_id=0x86, key_drop=0),
            ],
        )
        self.assertEqual(res["mode"], "alloc")
        ptr1 = struct.unpack_from("<H", buf, p2.SPRITE_PTR_TABLE_PC + 0x01 * 2)[0]
        ptr2 = struct.unpack_from("<H", buf, p2.SPRITE_PTR_TABLE_PC + 0x02 * 2)[0]
        self.assertNotEqual(ptr1, ptr2)
        self.assertEqual(ptr2, 0xD502)

        # Room 0x02's shared list remains untouched with key_drop=1 intact
        _, ents2, _ = p2.parse_sprite_list(buf, ptr2)
        self.assertEqual(len(ents2), 1)
        self.assertEqual(ents2[0].key_drop, 1)

        # OOSR sentinel table and Bank $09 tail guard untouched
        self.assertEqual(bytes(buf[p2.OOSR_SPRITE_GUARD_START_PC:p2.OOSR_SPRITE_GUARD_END_PC]), guard_before)
        self.assertEqual(bytes(buf[0x04EC88:0x04ECA0]), tail_before)

    def test_select_spread_coords_respects_seed_and_forbid(self) -> None:
        kept = [p2.SpriteEntry(x=8, y=8, sprite_id=0x04)]
        orig = [p2.SpriteEntry(x=7, y=8, sprite_id=0x05), p2.SpriteEntry(x=20, y=20, sprite_id=0x86)]
        fallback = [(7, 8), (22, 8), (8, 22), (22, 22), (10, 11)]
        pts = p2._select_spread_coords(
            orig,
            kept,
            fallback,
            3,
            forbid_fn=lambda x, y: (x, y) == (8, 8) or (x == 22 and y == 8),
            seed_pts=((7, 8),),
        )
        self.assertEqual(pts[0], (7, 8))
        self.assertEqual(len(pts), 3)
        self.assertNotIn((22, 8), pts)
        self.assertNotIn((8, 8), pts)

    def test_nw_kill_tag_invariant_classification(self) -> None:
        # Mirrors the NW-scoped kill-tag check in apply_overhaul_bytes (x < 16, y < 16, killable id)
        non_killable = {0x04, 0x1E, 0x5B, 0x5C, 0x7E, 0x7F, 0x8A, 0xB8, 0xEB}
        bad_entries = [p2.SpriteEntry(x=8, y=5, sprite_id=0x5C), p2.SpriteEntry(x=22, y=22, sprite_id=0x05)]
        self.assertEqual(
            [e for e in bad_entries if e.x < 16 and e.y < 16 and e.sprite_id not in non_killable],
            [],
        )
        good_entries = [p2.SpriteEntry(x=8, y=5, sprite_id=0x5C), p2.SpriteEntry(x=7, y=8, sprite_id=0x05)]
        self.assertEqual(
            len([e for e in good_entries if e.x < 16 and e.y < 16 and e.sprite_id not in non_killable]),
            1,
        )


if __name__ == "__main__":
    unittest.main()
