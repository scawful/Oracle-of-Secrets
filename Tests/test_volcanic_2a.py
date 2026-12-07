#!/usr/bin/env python3
"""Compiled 65816 + ROM verification for Abyss Volcanic Cave Gauntlet ($2A, Q9 Option A).

Verifies:
1. $0015 is listed in RoomsWithPitDamage_Ext (Dungeons/sky_pit_damage.asm) so
   East Lava Causeway falls take pit damage instead of warping to $0000 (Beast Ganon),
   while $0024 stays out of RoomsWithPitDamage_Ext (preserving holewarp=$13 -> $0013).
2. Entrances $18 ($0023), $19 ($0024), $24 ($0015), and $2D ($0014) all resolve
   dungeon_id == $2A (ExtendedDungeonKeys $7EF470).
3. OOSI_Receipt_QuarterMagic ($5B) executes cleanly on 65816 (LakeSNES):
   - SRAM target is $7EF37B (MagicUsage) with write_mode=max_val (value=2).
   - Upgrades 0 -> 2 and 1 -> 2, skips downgrade when already >= 2 ($FF).
   - Held-item 4BPP icon GFX $48 copies non-zero 128 B into $7E:BD40..$7E:BDBF.
   - Receipt message ID is $029A, installed into $7F71C0+($29A*3) by
     MinishTutorialPointers pointing to Bank $6A QuarterMagic_29A with exact
     approved wording:
       "You obtained Quarter Magic![2]Your magic consumption is[3]cut to a quarter!"
4. S1 (1-Key Lower-to-Upper Gauntlet):
   - Compiled ROM chest table ($01:E96E) carries $0004 -> [0x5B, 0x17],
     $0013 -> [0x24 (Small Key)], and $0015 -> [0x46 (300 Rupees)].
   - Room $0014 N0 (pos=0, dir=North) and Room $0004 S6 (pos=6, dir=South) are
     both Small Key Doors (type 0x1C).
   - OOSD_SaveDungeonKeys / OOSD_LoadDungeonKeys persist $7E040C=$2A keys
     exclusively to/from ExtendedDungeonKeys+5 ($7EF470).
5. C1 Subrosian Basalt & Ember + Sapphire Blue Rupees (AbyssGbc Style 9):
   - All 6 $2A rooms ($0004/$0013/$0014/$0015/$0023/$0024) map to Style 9.
   - Compiled AbyssGbc_Pal Style 9 carries C1 rows 2..7 with Sapphire Blue
     R6_LO/R6_HI Accent (0x5D22, 0x7A26, 0x7F93), warm stone-copper R5_HI
     idx 11 (0x2618), basalt R2 Accent, and ember-orange R3_LO Accent.
"""
from __future__ import annotations

import os
import re
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))

import test_ferryman_garo_crescent_farore as _harness  # noqa: E402

DEFAULT_ROM = Path(
    os.environ.get(
        "OOS_VOLCANIC_ROM",
        "/Users/scawful/src/hobby/oracle-of-secrets-scratch/volcanic-2a-20261207/out/oos168x.sfc",
    )
)

_ALTTP_CHAR = {
    **{0x00 + i: chr(ord("A") + i) for i in range(26)},
    **{0x1A + i: chr(ord("a") + i) for i in range(26)},
    0x3E: "!",
    0x3F: "?",
    0x40: "-",
    0x41: ".",
    0x42: ",",
    0x59: " ",
    0x75: "[2]",
    0x76: "[3]",
}


def snes_to_pc(addr: int) -> int:
    bank = (addr >> 16) & 0x7F
    off = addr & 0xFFFF
    return (bank * 0x8000) + (off - 0x8000)


def decode_alttp_message(buf: bytes) -> str:
    out: list[str] = []
    for b in buf:
        if b == 0x7F:
            break
        out.append(_ALTTP_CHAR.get(b, f"<${b:02X}>"))
    return "".join(out)


class Volcanic2ASourceTests(unittest.TestCase):
    def test_sky_pit_damage_contains_0015_and_not_0024(self) -> None:
        asm = (ROOT / "Dungeons/sky_pit_damage.asm").read_text()
        m = re.search(r"RoomsWithPitDamage_Ext:(.*?)RoomsWithPitDamage_Ext_end:", asm, re.S)
        self.assertIsNotNone(m)
        body = m.group(1)
        self.assertIn("$0015", body, "Room $0015 must be in RoomsWithPitDamage_Ext")
        self.assertIn("$0014", body, "Room $0014 must remain in RoomsWithPitDamage_Ext")
        self.assertNotIn("$0024", body, "Room $0024 keeps intentional holewarp=$13 -> $0013")

    def test_entrances_asm_sets_volcanic_2a_dungeon_ids(self) -> None:
        asm = (ROOT / "Overworld/entrances.asm").read_text()
        for ent, legacy in ((0x18, 0x18), (0x19, 0x18), (0x24, 0x08), (0x2D, 0x16)):
            self.assertIn(f"org $0F98{ent:02X} : db $2A", asm)
            self.assertIn(f"if read1($0F98{ent:02X}) == ${legacy:02X}", asm)

    def test_extended_receipts_binds_quarter_magic_029a(self) -> None:
        asm = (ROOT / "Core/Generated/extended_receipts.asm").read_text()
        self.assertIn("OOSI_Receipt_QuarterMagic = $5B", asm)
        self.assertIn("$029A", asm)


@unittest.skipUnless(
    DEFAULT_ROM.exists() and _harness.DEFAULT_LAKESNES.exists(),
    f"Compiled Volcanic ROM ({DEFAULT_ROM}) or LakeSNES missing",
)
class Volcanic2ACompiledRomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory(prefix="oos_volcanic_2a_")
        cls.rom_bytes = DEFAULT_ROM.read_bytes()
        sym_path = DEFAULT_ROM.with_suffix(".sym")
        if not sym_path.exists():
            sym_path = Path(str(DEFAULT_ROM) + ".sym")
        cls.labels = _harness.parse_wla_symbols(sym_path)
        bin_path = _harness.compile_harness(Path(cls.tmpdir.name), _harness.DEFAULT_LAKESNES)
        cls.client = _harness.HarnessClient(bin_path, DEFAULT_ROM)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.client.close()
        cls.tmpdir.cleanup()

    def test_01_compiled_entrance_dungeon_ids_are_2a(self) -> None:
        for ent in (0x18, 0x19, 0x24, 0x2D):
            pc = snes_to_pc(0x0F9800 + ent)
            self.assertEqual(
                self.rom_bytes[pc],
                0x2A,
                f"Entrance 0x{ent:02X} dungeon_id at $0F:98{ent:02X} expected $2A",
            )

    def test_02_compiled_pit_table_has_0015_and_not_0024(self) -> None:
        start = snes_to_pc(self.labels["RoomsWithPitDamage_Ext"])
        end = snes_to_pc(self.labels["RoomsWithPitDamage_Ext_end"])
        words = [struct.unpack_from("<H", self.rom_bytes, off)[0] for off in range(start, end, 2)]
        self.assertIn(0x0015, words, "$0015 missing from compiled RoomsWithPitDamage_Ext")
        self.assertIn(0x0014, words, "$0014 missing from compiled RoomsWithPitDamage_Ext")
        self.assertNotIn(0x0024, words, "$0024 should preserve holewarp=$13 -> $0013")

    def test_03_quarter_magic_0x5b_oosi_receipt_execution(self) -> None:
        c = self.client
        c.reset_wram()

        # 1. Verify SRAM address resolution ($7EF37B) with 8-bit A/X (word-indexed X = item_id * 2)
        c.jsl(self.labels["BombchuReceipt_LoadLow"], x=0x5B * 2, m8=True, x8=True)
        c.jsl(self.labels["BombchuReceipt_LoadHigh"], x=0x5B * 2, m8=True, x8=True)
        sram_lo = c.rb(0x7E0000)
        sram_hi = c.rb(0x7E0001)
        self.assertEqual((sram_hi << 8) | sram_lo, 0xF37B, "Quarter Magic must target MagicUsage $7EF37B")

        # 2. Verify max_val write mode: 0 -> 2, 1 -> 2, 2 -> $FF (skip), 3 -> $FF (skip)
        for cur, expected_a in ((0, 2), (1, 2), (2, 0xFF), (3, 0xFF)):
            c.wb(0x7EF37B, cur)
            c.wb(0x7E0000, 0x7B)
            c.wb(0x7E0001, 0xF3)
            res = c.jsl(self.labels["OOSI_LoadValue"], y=0x5B, m8=True, x8=True)
            a_byte = res["A"] & 0xFF
            self.assertEqual(a_byte, expected_a, f"cur={cur}: expected A=0x{expected_a:02X}, got 0x{a_byte:02X}")

        # 3. Verify 16-bit receipt message lookup returns $029A (word-indexed Y = item_id * 2, Z=0 against $FFFF)
        msg_res = c.jsl(self.labels["BombchuReceipt_LoadMessage"], y=0x5B * 2, m8=False, x8=False)
        self.assertEqual(msg_res["A"] & 0xFFFF, 0x029A, "Quarter Magic receipt must load message $029A")
        self.assertFalse(msg_res["Z"], "CMP #$FFFF must leave Z=0 for $029A")

        # 4. Verify 4BPP held-item GFX ($48) copies 128 non-zero bytes into $7E:BD40..$7E:BDBF
        for off in range(128):
            c.wb(0x7EBD40 + off, 0x00)
        c.jsl(self.labels["OOSI_LoadArt"], a=0x48, m8=True, x8=True)
        art = bytes(c.rb(0x7EBD40 + off) for off in range(128))
        self.assertGreater(sum(1 for b in art if b != 0), 16, "Quarter Magic 4BPP icon must be non-empty")

    def test_04_quarter_magic_29a_text_and_pointer_install(self) -> None:
        addr = self.labels["QuarterMagic_29A"]
        pc = snes_to_pc(addr)
        decoded = decode_alttp_message(self.rom_bytes[pc : pc + 96])
        self.assertEqual(
            decoded,
            "You obtained Quarter Magic![2]Your magic consumption is[3]cut to a quarter!",
        )
        mtp_pc = snes_to_pc(self.labels["MinishTutorialPointers"])
        mtp_slice = self.rom_bytes[mtp_pc : mtp_pc + 260]
        target_lo = (0x7F71C0 + 0x29A * 3).to_bytes(3, "little")
        target_hi = (0x7F71C2 + 0x29A * 3).to_bytes(3, "little")
        self.assertIn(target_lo, mtp_slice, "MinishTutorialPointers must write $7F71C0+($29A*3)")
        self.assertIn(target_hi, mtp_slice, "MinishTutorialPointers must write $7F71C2+($29A*3)")

    def test_05_compiled_volcanic_chests_match_s1(self) -> None:
        pc = 0x00E96E
        chests_by_room: dict[int, list[int]] = {}
        for i in range(168):
            r_lo, r_hi, item = self.rom_bytes[pc + i * 3 : pc + i * 3 + 3]
            if item == 0xFF:
                continue
            rm = r_lo | ((r_hi & 0x7F) << 8)
            chests_by_room.setdefault(rm, []).append(item)
        self.assertEqual(chests_by_room.get(0x0004), [0x5B, 0x17], "$0004 chests must be [Quarter Magic 0x5B, PoH 0x17]")
        self.assertEqual(chests_by_room.get(0x0013), [0x24], "$0013 chest must be [Small Key 0x24]")
        self.assertEqual(chests_by_room.get(0x0015), [0x46], "$0015 chest must be [300 Rupees 0x46]")

    def _read_room_doors(self, room_id: int) -> list[tuple[int, int]]:
        """Parse (pos_byte, type_byte) door pairs from room object stream."""
        # Oracle expanded room object pointer table lives at PC 0x0F8000 ($1F:8000).
        ptr_pc = 0x0F8000 + room_id * 3
        stream_snes = (
            self.rom_bytes[ptr_pc]
            | (self.rom_bytes[ptr_pc + 1] << 8)
            | (self.rom_bytes[ptr_pc + 2] << 16)
        )
        off = snes_to_pc(stream_snes) + 2  # skip floor/layout header
        layer = 0
        doors: list[tuple[int, int]] = []
        in_doors = False
        while off + 1 < len(self.rom_bytes):
            b0, b1 = self.rom_bytes[off], self.rom_bytes[off + 1]
            if b0 == 0xFF and b1 == 0xFF:
                off += 2
                if in_doors or layer == 2:
                    break
                layer += 1
                continue
            if not in_doors and b0 == 0xF0 and b1 == 0xFF:
                in_doors = True
                off += 2
                continue
            if in_doors:
                doors.append((b0, b1))
                off += 2
            else:
                off += 3
        return doors

    def test_06_s1_small_key_doors_between_0014_and_0004(self) -> None:
        doors_14 = self._read_room_doors(0x0014)
        doors_04 = self._read_room_doors(0x0004)
        # Vanilla Underworld_LoadDoors ($01:B0E6..$01:B0EF: CPY #$0008 : BCS $B13E) ONLY gives
        # lock collision and $068C/$7EF000 door-flag tracking to door list indices 0..3!
        self.assertEqual(
            doors_14[0],
            (0x00, 0x1C),
            f"$0014 N0 Small Key Door (0x1C) must sit at idx 0 (< 4) for lock tracking, got {doors_14}",
        )
        s6_indices = [i for i, (pos, dtype) in enumerate(doors_04) if (pos >> 4) == 6 and dtype == 0x1C]
        self.assertTrue(
            bool(s6_indices) and s6_indices[0] < 4,
            f"$0004 S6 Small Key Door (0x1C) must sit at idx < 4, got {doors_04}",
        )
        # Guard every interactive/locked/shutter/bombable door (0x18..0x38) across all 6 $2A rooms
        for rm in (0x0004, 0x0013, 0x0014, 0x0015, 0x0023, 0x0024):
            for idx, (pos, dtype) in enumerate(self._read_room_doors(rm)):
                if 0x18 <= dtype <= 0x38:
                    self.assertLess(
                        idx,
                        4,
                        f"Room 0x{rm:04X} interactive door (pos=0x{pos:02X}, type=0x{dtype:02X}) at idx {idx} >= 4 skips Underworld_LoadDoors tracking",
                    )

    def test_07_oosd_small_key_persistence_for_dungeon_2a(self) -> None:
        c = self.client
        c.reset_wram()
        c.wb(0x7EF46F, 0x5A)  # guard neighbor ($28)
        c.wb(0x7EF470, 0x00)  # $2A slot
        c.wb(0x7EF471, 0xA5)  # guard neighbor ($2C)
        c.wb(0x7E040C, 0x2A)
        c.wb(0x7EF36F, 0x01)  # 1 Small Key held in HUD
        c.jsl(self.labels["OOSD_SaveDungeonKeys"], m8=True, x8=True)
        self.assertEqual(c.rb(0x7EF470), 0x01, "OOSD_SaveDungeonKeys must store $2A keys to $7EF470")
        self.assertEqual(c.rb(0x7EF46F), 0x5A, "Adjacent $28 key slot must remain untouched")
        self.assertEqual(c.rb(0x7EF471), 0xA5, "Adjacent $2C key slot must remain untouched")

        c.wb(0x7EF36F, 0x00)
        res = c.jsl(self.labels["OOSD_LoadDungeonKeys"], m8=True, x8=True)
        self.assertEqual(res["A"] & 0xFF, 0x01, "OOSD_LoadDungeonKeys must restore $2A keys from $7EF470")

    def test_08_c1_volcanic_palette_and_sapphire_rupees(self) -> None:
        style_tbl_pc = snes_to_pc(self.labels["AbyssGbc_RoomStyle"])
        for r in (0x04, 0x13, 0x14, 0x15, 0x23, 0x24):
            self.assertEqual(
                self.rom_bytes[style_tbl_pc + r],
                9,
                f"Room 0x{r:03X} must map to AbyssGbc Style 9 (volcanic)",
            )
        # Style 9 palette is 0-indexed slot 8 (9 - 1), 90 words (180 bytes) per style
        pal_pc = snes_to_pc(self.labels["AbyssGbc_Pal"]) + (8 * 180)
        words = list(struct.unpack_from("<90H", self.rom_bytes, pal_pc))
        # Row 2 (offset 0): lo_acc at idx 5, 7, 4 -> indices [4, 6, 3] in 1-based row words
        self.assertEqual((words[4], words[6], words[3]), (0x20C5, 0x3D8A, 0x5E92), "R2_LO Accent must be cool basalt")
        # Row 3 (offset 15): lo_acc -> ember orange
        self.assertEqual((words[15 + 4], words[15 + 6], words[15 + 3]), (0x0091, 0x059D, 0x235F), "R3_LO Accent must be ember orange")
        # Row 5 (offset 45): hi idx 11 (word index 45 + 10) -> warm stone-copper 0x2618
        self.assertEqual(words[45 + 10], 0x2618, "R5_HI idx 11 must be harmonized warm stone-copper (0x2618)")
        # Row 6 (offset 60): lo_acc -> gleaming Sapphire Blue (for $0004 NE rupees + NW blue pegs)
        self.assertEqual((words[60 + 4], words[60 + 6], words[60 + 3]), (0x5D22, 0x7A26, 0x7F93), "R6_LO Accent must be Sapphire Blue")
        # Verify volcanic.5C tiles $04/$05 (cols 32..48, frames 0..2 = rows 0..23) use Accent {4, 5, 7}
        # with opaque floor base idx 2 outside the outline (ZERO transparent '.' / idx-0 black boxes on BG1!)
        lines_5c = (ROOT / "Dungeons/Data/abyss_gbc/volcanic.5C.txt").read_text().splitlines()
        rupee_pixels = "".join(lines_5c[y][32:48] for y in range(24))
        pixels = set(rupee_pixels)
        self.assertTrue({"1", "2", "4", "5", "7"}.issubset(pixels), f"Rupee $5C[$04/$05] must use Accent 4/5/7 + outline 1 + floor 2, got {pixels}")
        self.assertNotIn(".", pixels, f"Rupee $5C[$04/$05] must have 0 transparent idx-0 pixels (prevents BG1 black boxes), got {pixels}")
        self.assertTrue(pixels.isdisjoint({"3", "6"}), f"Rupee $5C[$04/$05] must not use Primary mid/light shades 3/6, got {pixels}")


if __name__ == "__main__":
    unittest.main()
