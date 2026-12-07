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
4. Compiled ROM chest table ($01:E96E) carries $0004 -> [0x5B, 0x17] and
   $0013 -> [0x46] when tested against the staged Volcanic ROM.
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
    bank = (addr >> 16) & 0xFF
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

    def test_05_compiled_volcanic_chests_match_option_a(self) -> None:
        pc = 0x00E96E
        chests_by_room: dict[int, list[int]] = {}
        for i in range(168):
            r_lo, r_hi, item = self.rom_bytes[pc + i * 3 : pc + i * 3 + 3]
            if item == 0xFF:
                continue
            rm = r_lo | ((r_hi & 0x7F) << 8)
            chests_by_room.setdefault(rm, []).append(item)
        self.assertEqual(chests_by_room.get(0x0004), [0x5B, 0x17], "$0004 chests must be [Quarter Magic 0x5B, PoH 0x17]")
        self.assertEqual(chests_by_room.get(0x0013), [0x46], "$0013 chest must be [300 Rupees 0x46]")


if __name__ == "__main__":
    unittest.main()
