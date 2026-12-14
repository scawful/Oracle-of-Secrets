"""Regression & unit tests for Scripts/Build/check_sprite_sheet_compat.py."""

from contextlib import redirect_stdout
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
sys.path.insert(0, str(ROOT / "Scripts" / "Tools"))

import check_sprite_sheet_compat as cssc  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import scene_intent_common as sic  # noqa: E402


def _write_u16(rom: bytearray, off: int, val: int) -> None:
    rom[off] = val & 0xFF
    rom[off + 1] = (val >> 8) & 0xFF


def _write_u24(rom: bytearray, off: int, val: int) -> None:
    rom[off] = val & 0xFF
    rom[off + 1] = (val >> 8) & 0xFF
    rom[off + 2] = (val >> 16) & 0xFF


class SyntheticRomBuilder:
    """Builds a minimal 4MB LoROM image in memory for sprite-compat tests."""

    def __init__(self, *, enable_oosr: bool = False, enable_oosg: bool = False) -> None:
        self.rom = bytearray(0x400000)
        # ZS v3 flags + self-parent mapping for $00-$9F
        self.rom[sic.PC_ZS_VERSION] = 0x03
        self.rom[ctp.MAP32_EXP_FLAG_PC] = 0x04
        for m in range(0xA0):
            self.rom[sic.PC_ZS_PARENT_EXPANDED + m] = m

        # Empty 256B LZ2 stream at $08:8000 (PC 0x040000) -> 256 zero bytes
        # LZ2 cmd 1 (fill), ln=32 bytes -> b = (1<<5)|31 = 0x3F, data=0x00, repeated 8x + 0xFF
        empty_lz = (b"\x3F\x00" * 8) + b"\xFF"
        self.rom[0x040000:0x040000 + len(empty_lz)] = empty_lz
        for m in range(0x40):
            _write_u24(self.rom, ctp.MAP32_PTR_HI_PC + m * 3, 0x088000)
            _write_u24(self.rom, ctp.MAP32_PTR_LO_PC + m * 3, 0x088000)

        # Shared empty OW sprite stream at $09:8000 (PC 0x048000)
        self.rom[0x048000] = 0xFF
        for ph_base in cssc.OW_SPR_PTRS_EXPANDED:
            for m in range(0xA0):
                _write_u16(self.rom, ph_base + m * 2, 0x8000)
        self._ow_cursor = 0x8010

        # Room headers: table at $30:8000 (PC 0x180000), headers starting at $30:8300 (PC 0x180300)
        _write_u24(self.rom, sic.PC_ROOM_HEADER_PTR, 0x308000)
        self.rom[sic.PC_ROOM_HEADER_BANK] = 0x30
        total_rooms = 320 if enable_oosr else 296
        for r in range(total_rooms):
            hdr_snes = 0x8300 + r * 14
            _write_u16(self.rom, 0x180000 + r * 2, hdr_snes)

        # UW sprite pointer table at $09:D2B2 (PC 0x04D2B2), referenced via $04C298 operand
        _write_u16(self.rom, cssc.ROOMS_SPRITE_PTR_PC, 0xD2B2)
        # Empty UW list [sort=0x00, end=0xFF] at $09:8800 (PC 0x048800)
        self.rom[0x048800] = 0x00
        self.rom[0x048801] = 0xFF
        for r in range(296):
            _write_u16(self.rom, 0x04D2B2 + r * 2, 0x8800)
        self._uw_cursor = 0x8810

        if enable_oosr:
            self.rom[cssc.OOSR_META_PC:cssc.OOSR_META_PC + 4] = b"OOSR"
            _write_u16(self.rom, cssc.OOSR_META_PC + 4, 1)
            _write_u16(self.rom, cssc.OOSR_META_PC + 6, 320)
            _write_u24(self.rom, cssc.OOSR_META_PC + 8, 0x09EABC)
            for r in range(24):
                _write_u16(self.rom, 0x04EABC + r * 2, 0x8800)

        if enable_oosg:
            self.rom[cssc.OOSG_META_PC:cssc.OOSG_META_PC + 4] = b"OOSG"
            _write_u16(self.rom, cssc.OOSG_META_PC + 4, 1)
            self.rom[cssc.OOSG_META_PC + 6] = 0xDF
            self.rom[cssc.OOSG_META_PC + 7] = 32
            self.rom[cssc.OOSG_META_PC + 8] = 4
            _write_u16(self.rom, cssc.OOSG_META_PC + 10, 128)
            _write_u24(self.rom, cssc.OOSG_META_PC + 12, 0x5DFC00)
            # Mark valid default worlds in OOSG WindowBank ($5D:FC00 -> PC 0x2EFC00)
            for sh, worlds in cssc.DEFAULT_CUSTOM_3BPP_SPRITE_WORLDS.items():
                for w in worlds:
                    self.rom[0x2EFC00 + w * 32 + (sh - 0xDF)] = 0x23

        # Baseline benign spritesets (e.g. $06/$09/$0C)
        self.set_spriteset(0x04, [0xBB, 0xBC, 0x7F, 0x84])
        self.set_spriteset(0x06, [0xC2, 0xBC, 0xBD, 0xC3])
        self.set_spriteset(0x07, [0x81, 0xBC, 0xBD, 0x84])
        self.set_spriteset(0x0A, [0x9E, 0xBC, 0xBD, 0xC3])
        self.set_spriteset(0x0B, [0xA6, 0xBC, 0xB8, 0x84])
        self.set_spriteset(0x0C, [0xC4, 0xB6, 0xC8, 0xB5])
        self.set_spriteset(0x0E, [0xB0, 0x80, 0x7F, 0xB7])
        self.set_spriteset(0x13, [0x89, 0x80, 0x8A, 0x8E])
        self.set_spriteset(0x18, [0x89, 0xCA, 0xAA, 0xA9])
        self.set_spriteset(0x25, [0xB0, 0x80, 0xAA, 0x83])
        self.set_spriteset(0x62, [0x00, 0x00, 0x97, 0xB4])
        self.set_spriteset(0x64, [0x92, 0x80, 0x9C, 0xC5])

    def set_spriteset(self, blockset_id: int, global_sheets: list[int]) -> None:
        off = cssc.SPRITE_BLOCKSET_PC + blockset_id * 4
        for i, gs in enumerate(global_sheets):
            self.rom[off + i] = (gs - 0x73) if gs else 0

    def set_ow_meta(self, area_id: int, phase: int, spr_gfx: int, spr_pal: int = 0x00) -> None:
        if area_id < 0x40:
            self.rom[cssc.OW_SPR_GFX_PC + area_id + phase * 0x40] = spr_gfx
            self.rom[cssc.OW_SPR_PAL_PC + area_id + phase * 0x40] = spr_pal
        elif area_id < 0x80:
            self.rom[cssc.OW_SPR_GFX_PC + area_id + 0x80] = spr_gfx
            self.rom[cssc.OW_SPR_PAL_PC + area_id + 0x80] = spr_pal
        elif area_id < 0xA0:
            self.rom[cssc.SW_SPR_GFX_PC + (area_id - 0x80)] = spr_gfx
            self.rom[cssc.SW_SPR_PAL_PC + (area_id - 0x80)] = spr_pal

    def set_ow_sprites(self, area_id: int, phase: int, entries: list[tuple[int, int, int]]) -> None:
        snes_off = self._ow_cursor
        pc = ctp.snes_to_pc(0x090000 | snes_off)
        for sy, sx, sid in entries:
            self.rom[pc] = sy & 0xFF
            self.rom[pc + 1] = sx & 0xFF
            self.rom[pc + 2] = sid & 0xFF
            pc += 3
        self.rom[pc] = 0xFF
        self._ow_cursor += len(entries) * 3 + 1
        _write_u16(self.rom, cssc.OW_SPR_PTRS_EXPANDED[phase] + area_id * 2, snes_off)

    def set_room(
        self, room_id: int, spriteset: int, entries: list[tuple[int, int, int]],
    ) -> None:
        self.rom[0x180300 + room_id * 14 + 3] = spriteset
        snes_off = self._uw_cursor
        pc = ctp.snes_to_pc(0x090000 | snes_off)
        self.rom[pc] = 0x00  # sort byte
        pc += 1
        for b0, b1, sid in entries:
            self.rom[pc] = b0 & 0xFF
            self.rom[pc + 1] = b1 & 0xFF
            self.rom[pc + 2] = sid & 0xFF
            pc += 3
        self.rom[pc] = 0xFF
        self._uw_cursor += 1 + len(entries) * 3 + 1
        if room_id < 296:
            _write_u16(self.rom, 0x04D2B2 + room_id * 2, snes_off)
        else:
            _write_u16(self.rom, 0x04EABC + (room_id - 296) * 2, snes_off)


class TestSpriteSheetCompat(unittest.TestCase):
    def test_roller_art_on_shared_set_and_with_runtime_uploaders(self):
        rom = SyntheticRomBuilder()
        sheets = [0x92, 0x93, 0x9A, 0xC5]
        rom.set_spriteset(0x59, sheets)
        rollers = [(7, 20, 0x5D), (20, 20, 0x5F)]
        rom.set_room(0x8E, 0x19, rollers + [(24, 4, 0x86)])
        rom.set_room(0x8F, 0x19, rollers + [(4, 4, 0x77)])
        report = cssc.scan_rom_sprite_compat(bytes(rom.rom), root=ROOT)
        hits = report["dungeon_runtime_vram_collisions"]
        self.assertEqual([(row["room_id"], row["victim_sprite_id"], row["overlapping_tiles"])
                          for row in hits], [
            ("0x008E", "0x5D", ["0x88", "0x89", "0x8A", "0x98", "0x99", "0x9A"]),
            ("0x008E", "0x5F", ["0x8E", "0x8F", "0x9E", "0x9F"]),
        ])
        self.assertFalse(report["dungeon_sheet_mismatches"])

        # Changing one blockset row breaks static art in both consuming rooms.
        rom.set_spriteset(0x59, [0x92, 0x93, 0xB8, 0xC5])
        report = cssc.scan_rom_sprite_compat(bytes(rom.rom), root=ROOT)
        self.assertEqual({(row["room_id"], row["sprite_id"])
                          for row in report["dungeon_sheet_mismatches"]},
                         {(room, sid) for room in ("0x008E", "0x008F")
                          for sid in ("0x5D", "0x5F")})
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(cssc.report_dungeon_art(report), 1)
        self.assertIn("loaded 0xB8 in rooms 0x008E, 0x008F", output.getvalue())

    def test_mini_helmasaur_uses_cart_sheet_slot(self):
        rom = SyntheticRomBuilder()
        rom.set_spriteset(0x48, [0x92, 0x82, 0xA1, 0xC5])
        rom.set_spriteset(0x49, [0x92, 0x91, 0xA1, 0xC5])
        for room_id, spriteset in [(0x099, 0x08), (0x04C, 0x09)]:
            rom.set_room(room_id, spriteset, [(9, 7, 0x13), (20, 15, 0xA7)])
        report = cssc.scan_rom_sprite_compat(bytes(rom.rom), root=ROOT)
        self.assertEqual(
            [(row["room_id"], row["sprite_id"]) for row in report["dungeon_sheet_mismatches"]],
            [("0x0099", "0x13")],
        )

    def test_every_vanilla_id_through_f2_is_mapped(self):
        covered = (
            set(cssc.PAGE0_INDEPENDENT_SPRITES)
            | set(cssc.DYNAMIC_VRAM_SPRITES)
            | set(cssc.SPRITE_SHEET_RULES)
        )
        missing = [sid for sid in range(0xF3) if sid not in covered]
        self.assertEqual(missing, [])

    def test_ow5a_girlmaku_vs_eon_owl_caught(self):
        # Case A: Static mismatch (SS 0x0B puts 0x84 in Slot 3 instead of 0xB5) + runtime collision
        b = SyntheticRomBuilder()
        b.set_ow_meta(0x5A, 1, 0x0B)
        b.set_ow_sprites(0x5A, 1, [(16, 22, 0x0A), (4, 16, 0x9E)])
        rep = cssc.scan_rom_sprite_compat(bytes(b.rom), root=ROOT)
        self.assertTrue(any(m["map_id"] == "0x5A" and m["sprite_id"] == "0x0A" for m in rep["ow_sheet_mismatches"]))
        self.assertTrue(any(
            c["map_id"] == "0x5A" and c["victim_sprite_id"] == "0x0A" and c["colliding_slot"] == 3
            for c in rep["ow_runtime_vram_collisions"]
        ))

        # Case B: Even with static SS 0x0C (Slot 3 = 0xB5), GirlMaku Slot 3 writes ($5C00/$5CC0/$5D00/$5DC0) collide
        b2 = SyntheticRomBuilder()
        b2.set_ow_meta(0x5A, 1, 0x0C)
        b2.set_ow_sprites(0x5A, 1, [(16, 22, 0x0A), (4, 16, 0x9E)])
        rep2 = cssc.scan_rom_sprite_compat(bytes(b2.rom), root=ROOT)
        self.assertEqual([m for m in rep2["ow_sheet_mismatches"] if m["map_id"] == "0x5A"], [])
        cols = [c for c in rep2["ow_runtime_vram_collisions"] if c["map_id"] == "0x5A"]
        self.assertEqual(len(cols), 1)
        self.assertEqual(cols[0]["victim_sprite_id"], "0x0A")
        self.assertEqual(cols[0]["colliding_slot"], 3)
        self.assertIn("0x5C00", cols[0]["vram_targets"])

    def test_sw80_kydrog_stalfos_art_preserves_kydrog_farore_and_flags_slot3_regression(self):
        # Landed kydrog.asm swaps Slot 0 + Slot 3 ($50, $5C). Kydrog (0x7B) switches to Slot 1 sheet $43
        # (KydrogBossSheet43_Draw), glade animals (0x59/0x5A) are removed by KydrogAmbush_ClearAnimals
        # first, Farore (0x73) keeps Slot 2 $55, and Slot 1 BlueSoldier (0x41) is untouched. Any other
        # Slot 3 sprite on SW $80 (Cucco 0x0B) is still flagged.
        contracts = cssc.parse_runtime_vram_contracts(ROOT)
        self.assertEqual(contracts["kydrog_ambush_area"], 0x80)
        self.assertEqual(contracts["kydrog_ambush_draw"], (1, 0xB6))
        self.assertEqual(contracts["kydrog_ambush_cleared"], {0x59, 0x5A})

        b = SyntheticRomBuilder()
        b.set_ow_meta(0x80, 1, 0x0C)
        b.set_ow_sprites(0x80, 1, [
            (16, 8, 0x7B), (30, 7, 0x73), (17, 4, 0x59), (26, 11, 0x5A), (12, 12, 0x41), (20, 20, 0x0B),
        ])
        rep = cssc.scan_rom_sprite_compat(bytes(b.rom), root=ROOT)
        cols = [c for c in rep["ow_runtime_vram_collisions"] if c["map_id"] == "0x80"]
        self.assertEqual({(c["victim_sprite_id"], c["colliding_slot"]) for c in cols}, {("0x0B", 3)})

        # Without the Cucco the landed ambush is clean.
        b.set_ow_sprites(0x80, 1, [(16, 8, 0x7B), (30, 7, 0x73), (17, 4, 0x59), (26, 11, 0x5A), (12, 12, 0x41)])
        rep_clean = cssc.scan_rom_sprite_compat(bytes(b.rom), root=ROOT)
        self.assertEqual([c for c in rep_clean["ow_runtime_vram_collisions"] if c["map_id"] == "0x80"], [])

        def victims_with(**overrides):
            patched = dict(contracts, **overrides)
            with mock.patch.object(cssc, "parse_runtime_vram_contracts", return_value=patched):
                r = cssc.scan_rom_sprite_compat(bytes(b.rom), root=ROOT)
            return {c["victim_sprite_id"] for c in r["ow_runtime_vram_collisions"] if c["map_id"] == "0x80"}

        # Regression: swap writes Slot 1 -> Kydrog's ambush art and the Slot 1 soldier are hit, not Farore.
        reg1 = victims_with(kydrog_stalfos_slots=[(0, 0xBB), (1, 0x80)])
        self.assertIn("0x7B", reg1)
        self.assertIn("0x41", reg1)
        self.assertNotIn("0x73", reg1)
        # Regression: swap writes Slot 2 -> Farore is hit.
        self.assertIn("0x73", victims_with(kydrog_stalfos_slots=[(0, 0xBB), (2, 0x80)]))
        # Regression: ClearAnimals dropped -> Slot 3 birds/squirrels are hit again.
        reg_animals = victims_with(kydrog_ambush_cleared=set())
        self.assertEqual(reg_animals, {"0x59", "0x5A"})
        # Ambush sheet not loaded in Kydrog's draw slot -> Kydrog flagged.
        self.assertEqual(victims_with(kydrog_ambush_draw=(1, 0xBC)), {"0x7B"})

    def test_ow2a_soldier_0x80_skeleton_rejected_and_intropatrol_scoped(self):
        b = SyntheticRomBuilder()
        # OW $2A ph2 has SS 0x0E (Slot 1 = 0x80 Skeleton Soldiers) + 0x41 BlueSoldier -> must FAIL
        b.set_ow_meta(0x2A, 2, 0x0E)
        b.set_ow_sprites(0x2A, 2, [(10, 10, 0x41)])
        # OW $2A ph1 has SS 0x0A (Slot 1 = 0xBC) + 0x41 -> must PASS
        b.set_ow_meta(0x2A, 1, 0x0A)
        b.set_ow_sprites(0x2A, 1, [(10, 10, 0x41)])
        # OW $23 ph0 IntroPatrol (0x42 on 0x80) -> PASSES; ph1 0x42 on 0x80 -> FAILS
        b.set_ow_meta(0x23, 0, 0x0E)
        b.set_ow_sprites(0x23, 0, [(8, 8, 0x42)])
        b.set_ow_meta(0x23, 1, 0x0E)
        b.set_ow_sprites(0x23, 1, [(8, 8, 0x42)])

        rep = cssc.scan_rom_sprite_compat(bytes(b.rom), root=ROOT)
        mm_keys = {(m["map_id"], m["phase"], m["sprite_id"]) for m in rep["ow_sheet_mismatches"]}
        self.assertIn(("0x2A", 2, "0x41"), mm_keys)
        self.assertNotIn(("0x2A", 1, "0x41"), mm_keys)
        self.assertNotIn(("0x23", 0, "0x42"), mm_keys)
        self.assertIn(("0x23", 1, "0x42"), mm_keys)

    def test_ow58_pikit_likelike_vs_ss07_and_ss13(self):
        # Note: DW maps $40-$7F share a single OW_SPR_GFX slot across phases 1 and 2.
        # Bad b68 config: SS 0x07 (Slot 3 = 0x84) + 0xAA Pikit + 0x52 SwordShield -> both caught!
        b_bad = SyntheticRomBuilder()
        b_bad.set_ow_meta(0x58, 1, 0x07)
        b_bad.set_ow_sprites(0x58, 1, [(10, 10, 0xAA), (12, 12, 0x52)])
        rep_bad = cssc.scan_rom_sprite_compat(bytes(b_bad.rom), root=ROOT)
        bad_keys = {(m["map_id"], m["phase"], m["sprite_id"]) for m in rep_bad["ow_sheet_mismatches"]}
        self.assertIn(("0x58", 1, "0xAA"), bad_keys)
        self.assertIn(("0x58", 1, "0x52"), bad_keys)

        # Good config: SS 0x13 (Slot 3 = 0x8E) satisfies both 0xAA Pikit and 0x52 SwordShield ($EC/$EF/$FC/$FF).
        b_good = SyntheticRomBuilder()
        b_good.set_ow_meta(0x58, 2, 0x13)
        b_good.set_ow_sprites(0x58, 2, [(10, 10, 0xAA), (12, 12, 0x52)])
        rep_good = cssc.scan_rom_sprite_compat(bytes(b_good.rom), root=ROOT)
        mm_keys = {(m["map_id"], m["phase"], m["sprite_id"]) for m in rep_good["ow_sheet_mismatches"]}
        self.assertNotIn(("0x58", 2, "0xAA"), mm_keys)
        self.assertNotIn(("0x58", 2, "0x52"), mm_keys)

    def test_eon_owl_arrival_sheet_and_slot0_collision(self):
        # Valid OW $40 with SS 0x18 (ArrivalSheet maps Slot 0 -> 0xB5 for 0x0A, 0x62->0xAA, 0x59/0x5A->0xA9, 0xB8->0xCA)
        b_ok = SyntheticRomBuilder()
        b_ok.set_ow_meta(0x40, 1, 0x18)
        b_ok.set_ow_sprites(0x40, 1, [(39, 43, 0x0A), (10, 44, 0x62), (10, 39, 0x59), (15, 38, 0x5A), (53, 36, 0xB8)])
        rep_ok = cssc.scan_rom_sprite_compat(bytes(b_ok.rom), root=ROOT)
        self.assertEqual([m for m in rep_ok["ow_sheet_mismatches"] if m["map_id"] == "0x40"], [])

        # Broken OW $40 with SS 0x06 (no ArrivalSheet, Slot 3 = 0xC3 != 0xB5)
        b_bad = SyntheticRomBuilder()
        b_bad.set_ow_meta(0x40, 2, 0x06)
        b_bad.set_ow_sprites(0x40, 2, [(39, 43, 0x0A)])
        rep_bad = cssc.scan_rom_sprite_compat(bytes(b_bad.rom), root=ROOT)
        self.assertIn(
            ("0x40", 2, "0x0A"),
            {(m["map_id"], m["phase"], m["sprite_id"]) for m in rep_bad["ow_sheet_mismatches"]},
        )

        # Adding 0x14 EonScrub (needs 0x89 in Slot 0) onto OW $40 SS $18 collides with ArrivalSheet
        b_ok.set_ow_sprites(0x40, 1, [(39, 43, 0x0A), (20, 20, 0x14)])
        rep_col = cssc.scan_rom_sprite_compat(bytes(b_ok.rom), root=ROOT)
        cols = [c for c in rep_col["ow_runtime_vram_collisions"] if c["map_id"] == "0x40"]
        self.assertTrue(any(c["victim_sprite_id"] == "0x14" and c["colliding_slot"] == 0 for c in cols))

    def test_wolfos_runtime_vram_collision_and_non_false_positive(self):
        b = SyntheticRomBuilder()
        b.set_ow_meta(0x1A, 2, 0x0E)
        # 0x08 Octorok (Slot 2) collides with Wolfos (0xA9); 0x05 HelmetChuchu (Slot 0) & 0xEB (Page 0) do not
        b.set_ow_sprites(0x1A, 2, [(10, 10, 0xA9), (12, 12, 0x08), (14, 14, 0x05), (16, 16, 0xEB)])
        rep = cssc.scan_rom_sprite_compat(bytes(b.rom), root=ROOT)
        cols = [c for c in rep["ow_runtime_vram_collisions"] if c["map_id"] == "0x1A"]
        self.assertEqual(len(cols), 1)
        self.assertEqual(cols[0]["victim_sprite_id"], "0x08")

    def test_oosr_expanded_rooms_key_drops_overlords_and_unmapped_flagging(self):
        b = SyntheticRomBuilder(enable_oosr=True)
        # Room $03D: ss=0x24 (eff 0x64 Slot 1 = 0x80) + BlueSoldier 0x41 -> static mismatch caught via deref!
        b.set_room(0x03D, 0x24, [(5, 5, 0x41), (0xFE, 0x00, 0xE4), (10, 0xE1, 0x08)])  # + small key drop + overlord
        # Room $120: ss=0x22 (eff 0x62) + WindmillGuy 0xB2 + Wolfos 0xA9 -> UW runtime collision!
        b.set_room(0x120, 0x22, [(7, 23, 0xB2), (23, 7, 0xA9)])
        # Expanded OOSR Room $130 with unknown sprite 0xFA -> flagged as unmapped (no silent pass!)
        b.set_room(0x130, 0x24, [(6, 6, 0xFA)])

        rep = cssc.scan_rom_sprite_compat(bytes(b.rom), root=ROOT)
        self.assertEqual(rep["dungeon_rooms_scanned"], 320)
        self.assertTrue(any(m["room_id"] == "0x003D" and m["sprite_id"] == "0x41" for m in rep["dungeon_sheet_mismatches"]))
        self.assertTrue(any(c["room_id"] == "0x0120" and c["victim_sprite_id"] == "0xB2" for c in rep["dungeon_runtime_vram_collisions"]))
        unmapped_ids = {(u["room_id"], u["sprite_id"]) for u in rep["dungeon_unmapped_sprites"]}
        self.assertEqual(unmapped_ids, {("0x0130", "0xFA")})  # key drop $E4 & overlord $08 NOT misreported!

    def test_oosg_world_scoped_3bpp_validation(self):
        b = SyntheticRomBuilder(enable_oosg=True)
        # Put 0xFA (LW/DW/Dungeon ONLY) in spriteset $2A and assign to OW $82 (SpecialWorld w=2) vs OW $00 (LW w=0)
        b.set_spriteset(0x2A, [0xBB, 0xBC, 0x7F, 0xFA])
        b.set_spriteset(0x2B, [0xBB, 0xBC, 0x7F, 0xE3])  # 0xE3 is BG sheet in all worlds
        b.set_ow_meta(0x00, 1, 0x2A)  # OK in LW
        b.set_ow_meta(0x82, 1, 0x2A)  # Wrong world in SpecialWorld!
        b.set_ow_meta(0x01, 1, 0x2B)  # BG sheet 0xE3 in sprite slot!

        rep = cssc.scan_rom_sprite_compat(bytes(b.rom), root=ROOT)
        fmt_keys = {(f["map_id"], f["sheet"], f["reason"]) for f in rep["ow_invalid_sheet_fmt"]}
        self.assertNotIn(("0x00", "0xFA", "3bpp_sheet_wrong_world_0"), fmt_keys)
        self.assertIn(("0x82", "0xFA", "3bpp_sheet_wrong_world_2"), fmt_keys)
        self.assertIn(("0x01", "0xE3", "3bpp_bg_or_unmapped_sheet_in_sprite_slot"), fmt_keys)

    def test_clean_valid_spritesets_and_disjoint_deku_leaf_pass(self):
        b = SyntheticRomBuilder()
        # OW $0E KaeporaGaebora (0x0A -> Slot 2 0xAA) + HelmetChuchu (0x05 -> Slot 0 0xB0)
        b.set_ow_meta(0x0E, 1, 0x25)
        b.set_ow_sprites(0x0E, 1, [(10, 10, 0x0A), (12, 12, 0x05)])
        # OW $2D DekuLeaf (0x77 NMI $80-$B3) + BusinessScrub (0x14 Slot 2 $B8 tiles $84/$94/$A6/$B4)
        b.set_spriteset(0x0F, [0xA6, 0xBC, 0xB8, 0x84])
        b.set_ow_meta(0x2D, 1, 0x0F)
        b.set_ow_sprites(0x2D, 1, [(10, 10, 0x77), (12, 12, 0x14)])
        # Clean UW Room $000 with Intro Cave enemies (0x6D/0x6E/0x6F -> Slot 2 0x8F) & Solders (0xBC)
        b.set_spriteset(0x41, [0xB9, 0xBC, 0x8F, 0xC5])
        b.set_room(0x000, 0x01, [(5, 5, 0x6D), (6, 6, 0x6E), (7, 7, 0x6F), (8, 8, 0x41)])

        rep = cssc.scan_rom_sprite_compat(bytes(b.rom), root=ROOT)
        self.assertEqual(rep["summary"]["ow_sheet_mismatches"], 0)
        self.assertEqual(rep["summary"]["ow_runtime_vram_collisions"], 0)
        self.assertEqual(rep["summary"]["dungeon_sheet_mismatches"], 0)
        self.assertEqual(rep["summary"]["dungeon_unmapped_sprites"], 0)

    def test_unmapped_override_cannot_silently_pass(self):
        b = SyntheticRomBuilder()
        b.set_ow_meta(0x00, 1, 0x06)
        b.set_ow_sprites(0x00, 1, [(5, 5, 0xF2)])  # temporarily remove 0xF2 to simulate unmapped custom sprite
        with mock.patch.dict(cssc.SPRITE_SHEET_RULES, clear=True):
            rep = cssc.scan_rom_sprite_compat(bytes(b.rom), root=ROOT)
        self.assertEqual(rep["summary"]["ow_unmapped_sprites"], 1)
        self.assertEqual(rep["ow_unmapped_sprites"][0]["sprite_id"], "0xF2")

    def test_runtime_vram_asm_parser_reads_repo_contracts(self):
        contracts = cssc.parse_runtime_vram_contracts(ROOT)
        self.assertEqual(contracts["girl_maku_slots"], {0, 1, 2, 3})
        self.assertEqual(contracts["kydrog_stalfos_slots"], [(0, 0xBB), (3, 0x80)])
        self.assertEqual(contracts["eon_owl_arrival"], {"area": 0x40, "spriteset": 0x18, "slot": 0, "sheet": 0xB5})
        self.assertEqual(contracts["wolfos_slots"], {2, 3})

    def test_cli_strict_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            clean_path = Path(tmpdir) / "clean.sfc"
            dirty_path = Path(tmpdir) / "dirty.sfc"

            clean = SyntheticRomBuilder()
            clean.set_ow_meta(0x00, 1, 0x06)
            clean.set_ow_sprites(0x00, 1, [(5, 5, 0x41)])
            clean_path.write_bytes(bytes(clean.rom))

            dirty = SyntheticRomBuilder()
            dirty.set_ow_meta(0x2A, 2, 0x0E)
            dirty.set_ow_sprites(0x2A, 2, [(5, 5, 0x41)])
            dirty_path.write_bytes(bytes(dirty.rom))

            with redirect_stdout(io.StringIO()):
                rc_clean = cssc.main(["--rom", str(clean_path), "--strict"])
                rc_dirty = cssc.main(["--rom", str(dirty_path), "--strict"])
            self.assertEqual(rc_clean, 0)
            self.assertEqual(rc_dirty, 1)

    # --- Weather_SpriteSwapTable validator (weather_swap_unbacked) ---

    @staticmethod
    def _weather_text(table_body: str, terminate: bool = True) -> str:
        real = (ROOT / cssc.WEATHER_ASM_REL).read_text(encoding="utf-8")
        prefix = real[:real.index("Weather_SpriteSwapTable:")]
        return (
            prefix + "Weather_SpriteSwapTable:\n" + table_body
            + ("  db $FF\n" if terminate else "") + "\nWeather_Validate:\n  RTS\n"
        )

    @staticmethod
    def _octorok_rom() -> SyntheticRomBuilder:
        b = SyntheticRomBuilder()
        # OW $00 (TEMPERATE) ph1: SS $04 Slot 2 = $7F -> Octorok -> Octoballoon is backed.
        b.set_ow_meta(0x00, 1, 0x04)
        b.set_ow_sprites(0x00, 1, [(10, 10, 0x08)])
        return b

    def test_weather_swap_real_table_passes(self):
        spec = cssc.load_weather_swap_spec(ROOT)
        self.assertTrue(spec["present"])
        self.assertEqual(spec["errors"], [])
        self.assertEqual(len(spec["biome_class"]), 0xC0)
        self.assertEqual(
            [(e["req_sheet"], e["src"], e["dst"], e["min_tier"]) for e in spec["entries"]],
            [(0x7F, 0x08, 0x0F, 2), (0x8B, 0x08, 0x0F, 2)],
        )
        rep = cssc.scan_rom_sprite_compat(bytes(self._octorok_rom().rom), root=ROOT)
        self.assertTrue(rep["weather_swap_table_present"])
        self.assertEqual(rep["summary"]["weather_swap_unbacked"], 0)
        self.assertEqual(rep["weather_swap_unbacked"], [])

    def test_weather_swap_area_missing_dst_sheet(self):
        b = self._octorok_rom()
        # $7F loaded in Slot 3: the ASM swap fires (sheet is loaded) but Octoballoon needs it in Slot 2.
        b.set_spriteset(0x30, [0xBB, 0xBC, 0xBD, 0x7F])
        b.set_ow_meta(0x01, 2, 0x30)            # TEMPERATE -> flagged
        b.set_ow_sprites(0x01, 2, [(10, 10, 0x08)])
        b.set_ow_meta(0x2E, 2, 0x30)            # NONE (Zora permanent rain) -> never swaps
        b.set_ow_sprites(0x2E, 2, [(10, 10, 0x08)])
        rep = cssc.scan_rom_sprite_compat(bytes(b.rom), root=ROOT)
        found = rep["weather_swap_unbacked"]
        self.assertEqual(rep["summary"]["weather_swap_unbacked"], 1)
        self.assertEqual(
            [(f["kind"], f["map_id"], f["phase"], f["dst_sprite"], f["required_slot"]) for f in found],
            [("area_missing_dst_sheet", "0x01", 2, "0x0F", 2)],
        )

    def test_weather_swap_req_sheet_cannot_back_dst(self):
        # $84 is not a Cucco sheet; also an unknown dst ($F5 overlord range).
        spec = cssc.parse_weather_swap_asm(self._weather_text(
            "  db $84, $08, $0B, $02\n  db $7F, $08, $F5, $03\n"
        ))
        self.assertEqual(spec["errors"], [])
        rep = cssc.scan_rom_sprite_compat(bytes(self._octorok_rom().rom), root=ROOT, weather_spec=spec)
        kinds = [(f["kind"], f.get("dst_sprite")) for f in rep["weather_swap_unbacked"]]
        self.assertIn(("req_sheet_cannot_back_dst", "0x0B"), kinds)
        self.assertIn(("unknown_sprite", "0xF5"), kinds)

    def test_weather_swap_malformed_and_unterminated(self):
        spec = cssc.parse_weather_swap_asm(self._weather_text(
            "  db $7F, $08, $0F\n  db $7F, $08, $0F, $01\n", terminate=False
        ))
        kinds = sorted(e["kind"] for e in spec["errors"])
        self.assertEqual(kinds, ["malformed_entry", "unterminated_table"])
        rep = cssc.scan_rom_sprite_compat(bytes(self._octorok_rom().rom), root=ROOT, weather_spec=spec)
        out = sorted(f["kind"] for f in rep["weather_swap_unbacked"])
        self.assertEqual(out, ["malformed_entry", "malformed_entry", "unterminated_table"])
        self.assertEqual(rep["summary"]["weather_swap_unbacked"], 3)

        # Strict mode fails on a weather finding alone.
        with tempfile.TemporaryDirectory() as tmpdir:
            rom_path = Path(tmpdir) / "weather.sfc"
            rom_path.write_bytes(bytes(self._octorok_rom().rom))
            with mock.patch.object(cssc, "load_weather_swap_spec", return_value=spec), \
                    redirect_stdout(io.StringIO()):
                self.assertEqual(cssc.main(["--rom", str(rom_path), "--strict"]), 1)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(cssc.main(["--rom", str(rom_path), "--strict"]), 0)

    def test_weather_swap_absent_file_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            spec = cssc.load_weather_swap_spec(Path(tmpdir))
        self.assertFalse(spec["present"])
        self.assertEqual(cssc.validate_weather_swaps(spec, []), [])

    def test_l604_spark_slot0_no_deku_baba_collision_and_slot0_mismatch(self):
        rom = SyntheticRomBuilder()
        # Control: Room $007E has DekuBaba ($86, Slot 2 NMI) + Sparks ($5B/$5C, Slot 0 $92).
        rom.set_spriteset(0x59, [0x92, 0x93, 0x9A, 0xC5])
        rom.set_room(0x007E, 0x19, [(8, 8, 0x86), (12, 12, 0x5B), (16, 16, 0x5C)])
        report = cssc.scan_rom_sprite_compat(bytes(rom.rom), root=ROOT)
        self.assertEqual(report["dungeon_runtime_vram_collisions"], [])
        self.assertEqual(report["dungeon_sheet_mismatches"], [])

        # Failing example: Slot 0 lacks $92 even though Slot 2 has $9A -> both Sparks must fail on Slot 0.
        rom.set_spriteset(0x59, [0xBE, 0x93, 0x9A, 0xC5])
        report2 = cssc.scan_rom_sprite_compat(bytes(rom.rom), root=ROOT)
        got = {
            (m["sprite_id"], m["required_slot"], tuple(m["expected_sheets"]))
            for m in report2["dungeon_sheet_mismatches"]
        }
        self.assertEqual(got, {("0x5B", 0, ("0x92",)), ("0x5C", 0, ("0x92",))})

    def test_l604_puffstool_dynamic_vram_and_d8_pipe_exempt(self):
        rom = SyntheticRomBuilder()
        # Control 1: Puffstool ($B1, Slot 3 low half $C0-$DF) coexists cleanly with $1E/$8A ($E4-$F9).
        rom.set_spriteset(0x53, [0xB0, 0x80, 0x98, 0xC5])
        rom.set_room(0x000A, 0x13, [(6, 7, 0x05), (9, 8, 0xB1), (12, 12, 0x1E), (16, 16, 0x8A)])
        # Control 2: D8 pipe room $00A6 routes $B0/$B1 to vanilla invisible pipes (exempt, no VRAM DMA).
        rom.set_spriteset(0x54, [0x92, 0x80, 0x9C, 0xAB])
        rom.set_room(0x00A6, 0x14, [(4, 4, 0xB0), (8, 8, 0xB1), (12, 12, 0xB2)])
        report = cssc.scan_rom_sprite_compat(bytes(rom.rom), root=ROOT)
        self.assertEqual(report["dungeon_sheet_mismatches"], [])
        self.assertEqual(report["dungeon_runtime_vram_collisions"], [])

        # Failing example: non-pipe room $00A8 flags $B0 missing Slot 1 $82 AND $B1 overwriting $B2 Slot 3.
        rom.set_room(0x00A8, 0x14, [(4, 4, 0xB0), (8, 8, 0xB1), (12, 12, 0xB2)])
        report2 = cssc.scan_rom_sprite_compat(bytes(rom.rom), root=ROOT)
        self.assertEqual(
            [(m["room_id"], m["sprite_id"], m["required_slot"]) for m in report2["dungeon_sheet_mismatches"]],
            [("0x00A8", "0xB0", 1)],
        )
        self.assertEqual(
            [
                (c["room_id"], c["trigger_sprite"], c["victim_sprite_id"], c["colliding_slot"])
                for c in report2["dungeon_runtime_vram_collisions"]
            ],
            [("0x00A8", "0xB1", "0xB2", 3)],
        )

    def test_l604_church_priest_0x11a_and_seazora_0x11e_0x145_overrides(self):
        rom = SyntheticRomBuilder()
        rom.set_spriteset(0x55, [0xC4, 0x80, 0x8B, 0xC3])
        # Control: $011A Priest (ChurchCast Slot 1) and $011E EonJabu sparkle are exempt from static slots.
        rom.set_room(0x011A, 0x15, [(8, 8, 0x16)])
        rom.set_room(0x011E, 0x15, [(12, 12, 0xB8)])
        report = cssc.scan_rom_sprite_compat(bytes(rom.rom), root=ROOT)
        self.assertEqual(report["dungeon_sheet_mismatches"], [])

        # Control: OOSR-v2 Sea Zora Hall ($0145) uses SeaZoraCast Slot 1 dynamic VRAM.
        self.assertIsNone(cssc._check_sprite_rule(0xB8, [0x92, 0x80, 0x9A, 0xC6], "dungeon", context_id=0x0145))
        dyn_145 = cssc._resolve_active_dynamic_vram(0xB8, "dungeon", context_id=0x0145)
        self.assertIsNotNone(dyn_145)
        self.assertEqual(dyn_145["vram_slots"], {1})

        # Failing example: non-overridden room $0106 still flags missing Slot 0 ($16) and Slot 3 ($B8).
        rom.set_room(0x0106, 0x15, [(8, 8, 0x16), (12, 12, 0xB8)])
        report2 = cssc.scan_rom_sprite_compat(bytes(rom.rom), root=ROOT)
        self.assertEqual(
            {(m["room_id"], m["sprite_id"], m["required_slot"]) for m in report2["dungeon_sheet_mismatches"]},
            {("0x0106", "0x16", 0), ("0x0106", "0xB8", 3)},
        )

    def test_l604_spikeblock_slot3_primary_catches_0x138_and_0x13d(self):
        rom = SyntheticRomBuilder(enable_oosr=True)
        rom.set_spriteset(0x45, [0xBE, 0x80, 0xBD, 0xCD])  # $0138: Slot 3 = $CD (bad)
        rom.set_spriteset(0x41, [0xB9, 0xBC, 0x8F, 0xC5])  # $013C: Slot 3 = $C5 (good control)
        rom.set_spriteset(0x46, [0xB0, 0x80, 0x8B, 0xC3])  # $013D: Slot 3 = $C3 (bad)
        rom.set_room(0x0138, 0x05, [(18, 14, 0x8A)])
        rom.set_room(0x013C, 0x01, [(12, 20, 0x8A)])
        rom.set_room(0x013D, 0x06, [(10, 12, 0x8A)])
        report = cssc.scan_rom_sprite_compat(bytes(rom.rom), root=ROOT)
        got = {
            (m["room_id"], m["sprite_id"], m["required_slot"], tuple(m["expected_sheets"]))
            for m in report["dungeon_sheet_mismatches"]
        }
        self.assertEqual(
            got,
            {
                ("0x0138", "0x8A", 3, ("0xC5", "0xC6")),
                ("0x013D", "0x8A", 3, ("0xC5", "0xC6")),
            },
        )

    def test_l604_spikeblock_frame0_disjoint_from_cheepcheep_upload_in_0035(self):
        # SpikeBlock never changes $0DC0, so it draws only Class $42 frame 0 = $E6
        # (usdasm bank_06.asm:17221,17549); $E8 is the Hoarder's second frame.
        self.assertEqual(cssc.SPRITE_SPECIFIC_TILES[(0x8A, 3)], {0xE6, 0xE7, 0xF6, 0xF7})
        rom = SyntheticRomBuilder()
        rom.set_spriteset(0x51, [0x92, 0x93, 0x95, 0xC6])
        # Control: r4 D4 Room $0035 roster. Cheep-Cheep stage writes $E8-$EB/$F8-$FB,
        # Blooper stage $C8-$CB/$D8-$DB; neither touches SpikeBlock $E6 or PegSwitch $E4.
        rom.set_room(0x0035, 0x11, [(20, 11, 0x8A), (10, 15, 0x1E), (27, 19, 0xAB)])
        # Failing example: a whole-slot Slot 3 writer (Wolfos_ApplyGraphics) still hits SpikeBlock.
        rom.set_room(0x0036, 0x11, [(20, 11, 0x8A), (8, 8, 0xA9)])
        report = cssc.scan_rom_sprite_compat(bytes(rom.rom), root=ROOT)
        cols = report["dungeon_runtime_vram_collisions"]
        self.assertEqual([c for c in cols if c["room_id"] == "0x0035"], [])
        self.assertIn(
            ("0xA9", "0x8A", 3),
            {(c["trigger_sprite"], c["victim_sprite_id"], c["colliding_slot"])
             for c in cols if c["room_id"] == "0x0036"},
        )

    def test_l624_room_002b_eyestatue_no_draw_no_puffstool_collision(self):
        # Vanilla EyeStatue ($38) draws 0 OAM tiles (usdasm bank_05.asm:18308-18343),
        # so Puffstool ($B1, Slot 3 $C0-$DF) in $002B does not overwrite it.
        self.assertIn(0x38, cssc.PAGE0_INDEPENDENT_SPRITES)
        self.assertNotIn(0x38, cssc.SPRITE_SHEET_RULES)

        rom = SyntheticRomBuilder()
        rom.set_spriteset(0x6F, [0xB0, 0x91, 0xB8, 0xC5])  # $002B ss=0x2F -> eff 0x6F
        rom.set_room(0x002B, 0x2F, [(10, 10, 0xB1), (14, 14, 0x38)])
        # True collision control on the same spriteset: Wolfos ($A9) still hits SpikeBlock ($8A), not $38.
        rom.set_room(0x002C, 0x2F, [(10, 10, 0xA9), (14, 14, 0x8A), (18, 14, 0x38)])
        report = cssc.scan_rom_sprite_compat(bytes(rom.rom), root=ROOT)
        cols = report["dungeon_runtime_vram_collisions"]
        self.assertEqual([m for m in report["dungeon_sheet_mismatches"] if m["room_id"] == "0x002B"], [])
        self.assertEqual([c for c in cols if c["room_id"] == "0x002B"], [])
        self.assertEqual(
            {(c["trigger_sprite"], c["victim_sprite_id"], c["colliding_slot"])
             for c in cols if c["room_id"] == "0x002C"},
            {("0xA9", "0x8A", 3)},
        )

    def test_l624_room_0123_shopkeeper_is_nicethief_slot0_no_puffstool_collision(self):
        # SpritePrep_Shopkeeper matches $A0=$23 at .rooms[9] (usdasm bank_06.asm:2486) and
        # runs SpritePrep_NiceThief_WithGift, so $BB in $0123 draws SpriteDraw_Thief from
        # Slot 0 $81. It never reads Slot 3, where Puffstool uploads $C0-$DF indoors.
        rom = SyntheticRomBuilder()
        rom.set_spriteset(0x78, [0x81, 0x82, 0x8B, 0xC3])  # $0123 ss=0x38 -> eff 0x78
        # Failing example before row 624: r4 $0123 roster (Puffstool, $BB, Octorok) reported B1 over BB.
        rom.set_room(0x0123, 0x38, [(8, 8, 0xB1), (12, 12, 0xBB), (16, 16, 0x08)])
        # Control: the narrowing is room-scoped. Generic $BB in $0120 (same spriteset)
        # still reads Slot 3 via alt_slot and still collides with Puffstool.
        rom.set_room(0x0120, 0x38, [(8, 8, 0xB1), (12, 12, 0xBB)])
        # True collision control (row 604): Wolfos ($A9, whole Slot 3) over SpikeBlock ($8A).
        rom.set_spriteset(0x51, [0x92, 0x93, 0x95, 0xC6])
        rom.set_room(0x0036, 0x11, [(20, 11, 0x8A), (8, 8, 0xA9)])
        report = cssc.scan_rom_sprite_compat(bytes(rom.rom), root=ROOT)
        cols = report["dungeon_runtime_vram_collisions"]
        self.assertEqual([m for m in report["dungeon_sheet_mismatches"] if m["room_id"] == "0x0123"], [])
        self.assertEqual([c for c in cols if c["room_id"] == "0x0123"], [])
        self.assertEqual(
            {(c["room_id"], c["trigger_sprite"], c["victim_sprite_id"], c["colliding_slot"])
             for c in cols if c["room_id"] in ("0x0120", "0x0036")},
            {("0x0120", "0xB1", "0xBB", 3), ("0x0036", "0xA9", "0x8A", 3)},
        )

    def test_abyss_underwater_maps_exempt_seabed_floor_and_keep_solid_and_land_guards(self):
        # Example (fails before exemption): OW $7D ph2 SeaUrchins at (11,16) and (11,19)
        # plus strict water enemy 0xAB on OW $70 ph1 over seabed floor [0x00]*4.
        b_seabed = SyntheticRomBuilder()
        b_seabed.set_ow_meta(0x7D, 2, 0x04)
        b_seabed.set_ow_sprites(0x7D, 2, [(16, 11, 0xAE), (19, 11, 0xAE)])
        b_seabed.set_ow_meta(0x70, 1, 0x04)
        b_seabed.set_ow_sprites(0x70, 1, [(12, 12, 0xAB)])
        rep_seabed = cssc.scan_rom_sprite_compat(bytes(b_seabed.rom), root=ROOT)
        self.assertEqual(rep_seabed["ow_water_terrain"], [])
        self.assertEqual(rep_seabed["ow_sheet_mismatches"], [])

        # Guard 1: Underwater solid tile [0x01]*4 still warns.
        b_solid = SyntheticRomBuilder()
        b_solid.rom[sic.PC_TILETYPE + 0] = 0x01
        b_solid.set_ow_meta(0x7D, 2, 0x04)
        b_solid.set_ow_sprites(0x7D, 2, [(16, 11, 0xAE)])
        rep_solid = cssc.scan_rom_sprite_compat(bytes(b_solid.rom), root=ROOT)
        self.assertEqual(len(rep_solid["ow_water_terrain"]), 1)
        self.assertEqual(rep_solid["ow_water_terrain"][0]["severity"], "warn")
        self.assertEqual(rep_solid["ow_water_terrain"][0]["map_id"], "0x7D")
        self.assertEqual(rep_solid["ow_water_terrain"][0]["sprite_id"], "0xAE")
        self.assertEqual(rep_solid["ow_water_terrain"][0]["pos"], [11, 16])
        self.assertEqual(rep_solid["ow_water_terrain"][0]["reason"], "placed_on_dry_land")

        # Guard 2: Underwater mixed floor+solid [0x00, 0x01, 0x00, 0x00] still warns.
        b_mixed = SyntheticRomBuilder()
        b_mixed.rom[sic.PC_TILETYPE + 1] = 0x01
        _write_u16(b_mixed.rom, sic.PC_MAP16_EXPANDED + 2, 0x0001)
        b_mixed.set_ow_meta(0x7D, 2, 0x04)
        b_mixed.set_ow_sprites(0x7D, 2, [(16, 11, 0xAE)])
        rep_mixed = cssc.scan_rom_sprite_compat(bytes(b_mixed.rom), root=ROOT)
        self.assertEqual(len(rep_mixed["ow_water_terrain"]), 1)
        self.assertEqual(rep_mixed["ow_water_terrain"][0]["severity"], "warn")

        # Guard 3: Underwater mixed floor+water [0x00, 0x08, 0x00, 0x00] passes.
        b_water = SyntheticRomBuilder()
        b_water.rom[sic.PC_TILETYPE + 1] = 0x08
        _write_u16(b_water.rom, sic.PC_MAP16_EXPANDED + 2, 0x0001)
        b_water.set_ow_meta(0x7D, 2, 0x04)
        b_water.set_ow_sprites(0x7D, 2, [(16, 11, 0xAE)])
        rep_water = cssc.scan_rom_sprite_compat(bytes(b_water.rom), root=ROOT)
        self.assertEqual(rep_water["ow_water_terrain"], [])

        # Guard 4 (controls): Surface land map 0x05 and non-underwater boundary 0x76
        # still flag both coastal (warn) and strict water-only (error) sprites on [0x00]*4.
        b_land = SyntheticRomBuilder()
        b_land.set_ow_meta(0x05, 1, 0x04)
        b_land.set_ow_sprites(0x05, 1, [(10, 10, 0xAE), (10, 12, 0x55)])
        b_land.set_ow_meta(0x76, 1, 0x04)
        b_land.set_ow_sprites(0x76, 1, [(10, 10, 0xAE)])
        rep_land = cssc.scan_rom_sprite_compat(bytes(b_land.rom), root=ROOT)
        self.assertEqual(
            {(r["map_id"], r["sprite_id"], r["severity"], r["reason"]) for r in rep_land["ow_water_terrain"]},
            {
                ("0x05", "0xAE", "warn", "placed_on_dry_land"),
                ("0x05", "0x55", "error", "placed_on_dry_land"),
                ("0x76", "0xAE", "warn", "placed_on_dry_land"),
            },
        )

    def test_is_valid_water_terrain_helper_boundaries(self):
        self.assertEqual(
            cssc.ABYSS_UNDERWATER_OW_MAPS,
            frozenset({0x70, 0x71, 0x72, 0x73, 0x74, 0x75, 0x78, 0x79, 0x7A, 0x7B, 0x7C, 0x7D}),
        )
        for non_underwater in (0x6F, 0x76, 0x77, 0x7E, 0x7F, 0x05, 0x63, 0xB3):
            self.assertNotIn(non_underwater, cssc.ABYSS_UNDERWATER_OW_MAPS)

        self.assertTrue(cssc._is_valid_water_terrain(0x7D, [0x00, 0x00, 0x00, 0x00]))
        self.assertTrue(cssc._is_valid_water_terrain(0x7D, [0x00, 0x08, 0x00, 0x00]))
        self.assertFalse(cssc._is_valid_water_terrain(0x7D, [0x01, 0x01, 0x01, 0x01]))
        self.assertFalse(cssc._is_valid_water_terrain(0x7D, [0x00, 0x01, 0x00, 0x00]))
        self.assertFalse(cssc._is_valid_water_terrain(0x7D, [0x20, 0x20, 0x20, 0x20]))
        self.assertFalse(cssc._is_valid_water_terrain(0x7D, []))
        self.assertFalse(cssc._is_valid_water_terrain(0x05, [0x00, 0x00, 0x00, 0x00]))
        self.assertFalse(cssc._is_valid_water_terrain(0x76, [0x00, 0x00, 0x00, 0x00]))
        self.assertTrue(cssc._is_valid_water_terrain(0x05, [0x08, 0x00, 0x00, 0x00]))


class TestSpriteRequirementsData(unittest.TestCase):
    def test_shared_json_schema_and_all_243_entries_valid(self):
        doc = cssc.load_sprite_requirements()
        self.assertEqual(doc["schema"], "oracle.sprite_requirements.v1")
        sprites = doc["sprites"]
        self.assertEqual(len(sprites), 243)

        required = {
            "id",
            "name",
            "slot",
            "allowed_sheets",
            "alt_slot",
            "scope",
            "overrides",
            "palette_row",
            "oam_tiles_max",
        }
        seen_ids = set()
        non_null_pal = 0
        non_null_oam = 0
        for entry in sprites:
            self.assertTrue(required.issubset(entry.keys()))
            sid = int(entry["id"], 16)
            seen_ids.add(sid)
            if entry["palette_row"] is not None:
                non_null_pal += 1
                self.assertIn("palette_row", entry.get("provenance", {}))
                rel_asm = entry["provenance"]["palette_row"].split(":")[0]
                self.assertTrue((ROOT / rel_asm).is_file(), rel_asm)
            if entry["oam_tiles_max"] is not None:
                non_null_oam += 1
                self.assertIn("oam_tiles_max", entry.get("provenance", {}))
                rel_asm = entry["provenance"]["oam_tiles_max"].split(":")[0]
                self.assertTrue((ROOT / rel_asm).is_file(), rel_asm)

        self.assertEqual(seen_ids, set(range(0xF3)))
        self.assertEqual(non_null_pal, 4)
        self.assertEqual(non_null_oam, 14)

    def test_schema_validator_rejects_malformed_inputs(self):
        base = cssc.load_sprite_requirements()

        def clone_first(**updates):
            import copy
            doc = copy.deepcopy(base)
            doc["sprites"] = [doc["sprites"][0]]
            doc["sprites"][0].update(updates)
            return doc

        # Wrong schema
        bad_schema = clone_first()
        bad_schema["schema"] = "oracle.sprite_requirements.v0"
        with self.assertRaises(ValueError):
            cssc.validate_sprite_requirements_doc(bad_schema)

        # Missing required nullable key (must be explicit null, not omitted)
        missing_key = clone_first()
        del missing_key["sprites"][0]["palette_row"]
        with self.assertRaises(ValueError):
            cssc.validate_sprite_requirements_doc(missing_key)

        # Boolean disguised as int (isinstance(True, int) trap)
        with self.assertRaises(ValueError):
            cssc.validate_sprite_requirements_doc(clone_first(slot=True))
        with self.assertRaises(ValueError):
            cssc.validate_sprite_requirements_doc(clone_first(palette_row=False))
        with self.assertRaises(ValueError):
            cssc.validate_sprite_requirements_doc(clone_first(oam_tiles_max=True))

        # Out-of-bounds palette_row / oam_tiles_max
        with self.assertRaises(ValueError):
            cssc.validate_sprite_requirements_doc(clone_first(palette_row=8))
        with self.assertRaises(ValueError):
            cssc.validate_sprite_requirements_doc(clone_first(oam_tiles_max=0))

        # Page 0 sprite cannot declare a Page 1 slot
        with self.assertRaises(ValueError):
            cssc.validate_sprite_requirements_doc(
                clone_first(kind="page0", slot=1, allowed_sheets=[], alt_slot=None)
            )

        # Unknown override 'when' predicate key
        with self.assertRaises(ValueError):
            cssc.validate_sprite_requirements_doc(
                clone_first(overrides=[{"when": {"bogus_pred": 1}, "exempt": True}])
            )

        # Combining exempt: true and dynamic_vram is accepted (keeps yaze exempt while
        # compiling a dynamic_vram writer for Oracle's compat checker and planner).
        paired_tables = cssc.build_runtime_tables(
            clone_first(overrides=[{
                "when": {"scope": "dungeon", "context_ids": ["0x35"]},
                "exempt": True,
                "name": "Raven_D4",
                "dynamic_vram": {
                    "reads_slots": [],
                    "vram_slots": [3],
                    "tiles": ["0xCC", "0xCD"],
                },
            }])
        )
        paired_ov = paired_tables["overrides"][0x00][0]
        self.assertTrue(paired_ov["exempt"])
        self.assertEqual(
            paired_ov["dynamic_vram"],
            {
                "name": "Raven_D4",
                "reads_slots": set(),
                "vram_slots": {3},
                "tiles": {0xCC, 0xCD},
            },
        )

        # Malformed dynamic_vram override (out-of-bounds slot / empty tiles), even with exempt: true
        with self.assertRaises(ValueError):
            cssc.validate_sprite_requirements_doc(
                clone_first(overrides=[{
                    "when": {"scope": "dungeon", "context_ids": ["0x35"]},
                    "exempt": True,
                    "dynamic_vram": {"reads_slots": [], "vram_slots": [4], "tiles": ["0xCC"]},
                }])
            )
        with self.assertRaises(ValueError):
            cssc.validate_sprite_requirements_doc(
                clone_first(overrides=[{
                    "when": {"scope": "dungeon", "context_ids": ["0x35"]},
                    "dynamic_vram": {"reads_slots": [], "vram_slots": [3], "tiles": []},
                }])
            )

        # Duplicate sprite ID
        dup = clone_first()
        dup["sprites"].append(dict(dup["sprites"][0]))
        with self.assertRaises(ValueError):
            cssc.validate_sprite_requirements_doc(dup)

    def test_d4_sea_urchin_dynamic_vram_override_collision_and_control(self):
        # D4 SeaUrchin override keeps exempt: true for yaze/z3ed while compiling a Slot 3 writer
        ae_ovs = cssc.SPRITE_OVERRIDES[0xAE]
        self.assertEqual(len(ae_ovs), 1)
        self.assertTrue(ae_ovs[0]["exempt"])
        dyn_spec = cssc._resolve_dynamic_vram_override(0xAE, "dungeon", 0x35)
        self.assertIsNotNone(dyn_spec)
        assert dyn_spec is not None
        self.assertEqual(dyn_spec["name"], "SeaUrchin_D4")
        self.assertEqual(dyn_spec["vram_slots"], {3})
        self.assertEqual(
            dyn_spec["tiles"],
            {0xCC, 0xCD, 0xCE, 0xCF, 0xDC, 0xDD, 0xDE, 0xDF},
        )
        self.assertIsNone(cssc._resolve_sprite_requirement(0xAE, "dungeon", 0x35))
        self.assertIsNone(cssc._resolve_dynamic_vram_override(0xAE, "dungeon", 0x10))

        b = SyntheticRomBuilder()
        b.set_spriteset(0x51, [0x92, 0x93, 0x95, 0xC6])
        b.set_spriteset(0x52, [0x92, 0x93, 0x95, 0xAB])
        # Clean D4 Room 0x0035: 0xAB + 0x1E (specific_tiles E4/E5/F4/F5) + 0xAE (dynamic Slot 3 CC..CF/DC..DF)
        b.set_room(0x0035, 0x11, [(6, 6, 0xAB), (10, 10, 0x1E), (12, 8, 0xAE)])
        # Failing D4 Room 0x0034: 0xAE + uncarved static Slot 3 sprite 0x2C (Goriya) must flag runtime collision
        b.set_room(0x0034, 0x12, [(8, 8, 0xAE), (14, 14, 0x2C)])
        # Control non-D4 Room 0x0010: 0xAE stays static_sheet (mismatch against 0xC6 + collision with 0xAB)
        b.set_room(0x0010, 0x11, [(6, 6, 0xAB), (10, 10, 0x1E), (12, 8, 0xAE)])

        rep = cssc.scan_rom_sprite_compat(bytes(b.rom), root=ROOT)

        r35_mis = [f for f in rep["dungeon_sheet_mismatches"] if f["room_id"] == "0x0035"]
        r35_col = [f for f in rep["dungeon_runtime_vram_collisions"] if f["room_id"] == "0x0035"]
        self.assertEqual(r35_mis, [])
        self.assertEqual(r35_col, [])

        r34_mis = [f for f in rep["dungeon_sheet_mismatches"] if f["room_id"] == "0x0034"]
        r34_col = [f for f in rep["dungeon_runtime_vram_collisions"] if f["room_id"] == "0x0034"]
        self.assertEqual(r34_mis, [])
        self.assertEqual(len(r34_col), 1)
        self.assertEqual(r34_col[0]["trigger_sprite"], "0xAE")
        self.assertEqual(r34_col[0]["victim_sprite_id"], "0x2C")
        self.assertEqual(r34_col[0]["colliding_slot"], 3)

        r10_mis = [f for f in rep["dungeon_sheet_mismatches"] if f["room_id"] == "0x0010"]
        r10_col = [f for f in rep["dungeon_runtime_vram_collisions"] if f["room_id"] == "0x0010"]
        self.assertEqual([f["sprite_id"] for f in r10_mis], ["0xAE"])
        self.assertEqual(
            [(f["trigger_sprite"], f["victim_sprite_id"]) for f in r10_col],
            [("0xAB", "0xAE")],
        )

    def test_shrine_power_darknut_dynamic_vram_override_collision_and_control(self):
        # Shrine of Power 0x0075/0x0084 (spr_gfx=0x5E) Darknut overlay keeps exempt: true
        # for yaze/z3ed while compiling a 22-tile Slot 3 writer disjoint from PigMoblin (0x9C).
        expected_tiles = {
            *range(0xE0, 0xEA), 0xEF,
            *range(0xF0, 0xFA), 0xFF,
        }
        dn_ovs = cssc.SPRITE_OVERRIDES[0x1D]
        self.assertEqual(len(dn_ovs), 1)
        self.assertTrue(dn_ovs[0]["exempt"])
        for room_id in (0x0075, 0x0084, 0x0085, 0x0086):
            dyn_spec = cssc._resolve_dynamic_vram_override(0x1D, "dungeon", room_id, -1, 0x5E)
            self.assertIsNotNone(dyn_spec)
            assert dyn_spec is not None
            self.assertEqual(dyn_spec["name"], "Darknut_ShrinePower")
            self.assertEqual(dyn_spec["vram_slots"], {3})
            self.assertEqual(dyn_spec["tiles"], expected_tiles)
            self.assertIsNone(cssc._resolve_sprite_requirement(0x1D, "dungeon", room_id, -1, 0x5E))
        # Wrong spriteset on 0x0084 and unfixed sibling 0x0073 stay static_sheet (0x8E)
        self.assertIsNone(cssc._resolve_dynamic_vram_override(0x1D, "dungeon", 0x0084, -1, 0x61))
        self.assertIsNotNone(cssc._resolve_sprite_requirement(0x1D, "dungeon", 0x0084, -1, 0x61))
        self.assertIsNone(cssc._resolve_dynamic_vram_override(0x1D, "dungeon", 0x0073, -1, 0x5E))
        self.assertIsNotNone(cssc._resolve_sprite_requirement(0x1D, "dungeon", 0x0073, -1, 0x5E))

        b = SyntheticRomBuilder()
        b.set_spriteset(0x5E, [0x92, 0x93, 0x9A, 0xC5])  # Shrine of Power ($1E -> $5E)
        b.set_spriteset(0x61, [0xB9, 0xBC, 0x8F, 0xC5])  # Kalyxo Castle ($21 -> $61)
        b.set_spriteset(0x5D, [0x92, 0x9F, 0x98, 0xC5])  # Shrine of Courage ($1D -> $5D)
        b.set_spriteset(0x77, [0x92, 0x9F, 0x98, 0xAB])  # Control Goriya ($37 -> $77)
        # Clean covered Shrine of Power rooms: 0x0075 (Darknut + PigMoblin + HeartPiece),
        # 0x0084 (Darknut + StalfosKnight + PigMoblin), and 0x0085 (Darknut x2 + PigMoblin)
        b.set_room(0x0075, 0x1E, [(8, 23, 0x1D), (10, 12, 0x9C), (6, 6, 0xEB)])
        b.set_room(0x0084, 0x1E, [(13, 21, 0x1D), (8, 8, 0x91), (10, 10, 0x9C)])
        b.set_room(0x0085, 0x1E, [(26, 8, 0x1D), (6, 10, 0x1D), (4, 27, 0x9C)])
        # Failing unfixed rooms: Power sibling 0x0073, Castle 0x0072, Courage Goriya 0x0043
        b.set_room(0x0073, 0x1E, [(10, 11, 0x1D), (12, 12, 0x9C)])
        b.set_room(0x0072, 0x21, [(10, 10, 0x1D)])
        b.set_room(0x0043, 0x1D, [(5, 6, 0x2C)])
        # Control clean Goriya room 0x00F6 (Slot 3 = 0xAB)
        b.set_room(0x00F6, 0x37, [(10, 10, 0x2C)])

        rep = cssc.scan_rom_sprite_compat(bytes(b.rom), root=ROOT)
        for clean_room in ("0x0075", "0x0084", "0x0085", "0x00F6"):
            self.assertEqual(
                [f for f in rep["dungeon_sheet_mismatches"] if f["room_id"] == clean_room],
                [],
            )
            self.assertEqual(
                [f for f in rep["dungeon_runtime_vram_collisions"] if f["room_id"] == clean_room],
                [],
            )

        for fail_room, exp_sid in (("0x0073", "0x1D"), ("0x0072", "0x1D"), ("0x0043", "0x2C")):
            mis = [f for f in rep["dungeon_sheet_mismatches"] if f["room_id"] == fail_room]
            self.assertEqual([f["sprite_id"] for f in mis], [exp_sid])

        # Break-it: placing 0x1E CrystalSwitch (Slot 3 tiles E4/E5/F4/F5) in 0x0075 with 0x1D
        # must flag a runtime VRAM collision on the overlapping 4 tiles; changing 0x0084 away
        # from spriteset 0x1E (effective 0x5E) must re-expose the 0x1D sheet mismatch.
        b2 = SyntheticRomBuilder()
        b2.set_spriteset(0x5E, [0x92, 0x93, 0x9A, 0xC5])
        b2.set_spriteset(0x61, [0xB9, 0xBC, 0x8F, 0xC5])
        b2.set_room(0x0075, 0x1E, [(8, 23, 0x1D), (12, 12, 0x1E)])
        b2.set_room(0x0084, 0x21, [(13, 21, 0x1D)])

        rep2 = cssc.scan_rom_sprite_compat(bytes(b2.rom), root=ROOT)
        self.assertEqual(
            [f for f in rep2["dungeon_sheet_mismatches"] if f["room_id"] == "0x0075"],
            [],
        )
        r75_col = [f for f in rep2["dungeon_runtime_vram_collisions"] if f["room_id"] == "0x0075"]
        self.assertEqual(len(r75_col), 1)
        self.assertEqual(r75_col[0]["trigger_sprite"], "0x1D")
        self.assertEqual(r75_col[0]["victim_sprite_id"], "0x1E")
        self.assertEqual(r75_col[0]["colliding_slot"], 3)
        self.assertEqual(
            r75_col[0]["overlapping_tiles"],
            ["0xE4", "0xE5", "0xF4", "0xF5"],
        )
        self.assertEqual(
            [f["sprite_id"] for f in rep2["dungeon_sheet_mismatches"] if f["room_id"] == "0x0084"],
            ["0x1D"],
        )

    def test_cli_custom_requirements_override_restores_module_globals(self):
        import copy
        import json

        orig_sheets = set(cssc.SPRITE_SHEET_RULES[0x41]["sheets"])
        custom_doc = copy.deepcopy(cssc.load_sprite_requirements())
        for entry in custom_doc["sprites"]:
            if entry["id"] == "0x41":
                entry["allowed_sheets"] = ["0x99"]

        b = SyntheticRomBuilder()
        b.set_ow_meta(0x00, 1, 0x06)  # Slot 1 = 0xBC (normally valid for 0x41)
        b.set_ow_sprites(0x00, 1, [(5, 5, 0x41)])

        with tempfile.TemporaryDirectory() as tmpdir:
            rom_p = Path(tmpdir) / "test.sfc"
            req_p = Path(tmpdir) / "custom_req.json"
            rom_p.write_bytes(bytes(b.rom))
            req_p.write_text(json.dumps(custom_doc), encoding="utf-8")

            with redirect_stdout(io.StringIO()):
                rc_custom = cssc.main([
                    "--rom", str(rom_p),
                    "--requirements", str(req_p),
                    "--strict",
                ])
                rc_restored = cssc.main(["--rom", str(rom_p), "--strict"])

        self.assertEqual(rc_custom, 1)
        self.assertEqual(rc_restored, 0)
        self.assertEqual(cssc.SPRITE_SHEET_RULES[0x41]["sheets"], orig_sheets)


class TestBaselineRatchet(unittest.TestCase):
    def test_write_baseline_and_ratchet_ow_and_dungeon(self):
        import json

        b = SyntheticRomBuilder()
        # Pre-existing OW error (0x41 on SS 0x0E Slot 1 = 0x80)
        b.set_ow_meta(0x2A, 2, 0x0E)
        b.set_ow_sprites(0x2A, 2, [(5, 5, 0x41)])
        # Pre-existing OW coastal water WARN (0xAE SeaUrchin on default dry tile16 0x0000)
        b.set_ow_meta(0x05, 1, 0x06)
        b.set_ow_sprites(0x05, 1, [(8, 8, 0xAE)])
        # Pre-existing dungeon error (Room 0x003D SS 0x24 -> eff 0x64 Slot 1 = 0x80 + 0x41)
        b.set_room(0x03D, 0x24, [(6, 6, 0x41)])

        with tempfile.TemporaryDirectory() as tmpdir:
            rom_p = Path(tmpdir) / "base.sfc"
            base_json = Path(tmpdir) / "baseline.json"
            empty_csv = Path(tmpdir) / "empty_registry.csv"
            empty_csv.write_text("id,name,subtype,placement_notes,notes\n", encoding="utf-8")
            rom_p.write_bytes(bytes(b.rom))

            with redirect_stdout(io.StringIO()):
                rc_write = cssc.main([
                    "--rom", str(rom_p),
                    "--write-baseline", str(base_json),
                    "--registry-csv", str(empty_csv),
                ])
            self.assertEqual(rc_write, 0)

            snap = json.loads(base_json.read_text(encoding="utf-8"))
            self.assertEqual(snap["schema"], "oracle.sprite_sheet_baseline.v1")
            self.assertEqual(snap["overworld_phases_per_map"], 3)
            self.assertGreaterEqual(snap["error_count"], 2)
            self.assertGreaterEqual(snap["warn_count"], 1)

            # Baselined errors + warns pass in both normal and --strict modes
            with redirect_stdout(io.StringIO()):
                self.assertEqual(
                    cssc.main(["--rom", str(rom_p), "--baseline", str(base_json)]), 0
                )
                self.assertEqual(
                    cssc.main(["--rom", str(rom_p), "--baseline", str(base_json), "--strict"]), 0
                )

            # Adding a NEW OW error fails the ratchet
            b_ow_reg = SyntheticRomBuilder()
            b_ow_reg.rom[:] = b.rom
            b_ow_reg._ow_cursor = b._ow_cursor
            b_ow_reg.set_ow_meta(0x10, 0, 0x0E)
            b_ow_reg.set_ow_sprites(0x10, 0, [(4, 4, 0x41)])
            rom_ow_p = Path(tmpdir) / "ow_reg.sfc"
            rom_ow_p.write_bytes(bytes(b_ow_reg.rom))
            with redirect_stdout(io.StringIO()):
                self.assertEqual(
                    cssc.main(["--rom", str(rom_ow_p), "--baseline", str(base_json)]), 1
                )

            # Adding a NEW dungeon error fails the ratchet
            b_uw_reg = SyntheticRomBuilder()
            b_uw_reg.rom[:] = b.rom
            b_uw_reg._uw_cursor = b._uw_cursor
            b_uw_reg.set_room(0x040, 0x24, [(9, 9, 0x41)])
            rom_uw_p = Path(tmpdir) / "uw_reg.sfc"
            rom_uw_p.write_bytes(bytes(b_uw_reg.rom))
            with redirect_stdout(io.StringIO()):
                self.assertEqual(
                    cssc.main(["--rom", str(rom_uw_p), "--baseline", str(base_json)]), 1
                )

    def test_ratchet_duplicate_coordinate_regression_not_masked_by_baseline(self):
        # Break-it case: adding a 2nd identical offending sprite at the exact same (x, y)
        # must produce a distinct '#2' finding_key rather than hiding behind the 1st.
        b1 = SyntheticRomBuilder()
        b1.set_ow_meta(0x2A, 2, 0x0E)
        b1.set_ow_sprites(0x2A, 2, [(5, 5, 0x41)])
        rep1 = cssc.scan_rom_sprite_compat(bytes(b1.rom), root=ROOT)
        snap = cssc.build_baseline_document(rep1, rom_sha256="synthetic")

        b2 = SyntheticRomBuilder()
        b2.set_ow_meta(0x2A, 2, 0x0E)
        b2.set_ow_sprites(0x2A, 2, [(5, 5, 0x41), (5, 5, 0x41)])
        rep2 = cssc.scan_rom_sprite_compat(bytes(b2.rom), root=ROOT)
        classified = cssc.classify_ratchet_findings(cssc.extract_ratchet_findings(rep2), snap)
        self.assertEqual(classified["new_error_count"], 1)
        self.assertTrue(classified["new_findings"][0]["finding_key"].endswith("#2"))
        self.assertEqual(cssc.ratchet_exit_code(classified), 1)

    def test_ratchet_warn_only_gating_and_corrupt_baseline_exit_2(self):
        b_clean = SyntheticRomBuilder()
        rep_clean = cssc.scan_rom_sprite_compat(bytes(b_clean.rom), root=ROOT)
        snap = cssc.build_baseline_document(rep_clean, rom_sha256="clean")

        # Add only a new coastal WARN (0xAE SeaUrchin with valid sheet loaded on dry tile)
        ae_rule = cssc.SPRITE_SHEET_RULES[0xAE]
        ae_sheets = [0xC2, 0xBC, 0xBD, 0xC3]
        ae_sheets[ae_rule["slot"]] = sorted(ae_rule["sheets"])[0]
        b_warn = SyntheticRomBuilder()
        b_warn.set_spriteset(0x31, ae_sheets)
        b_warn.set_ow_meta(0x06, 1, 0x31)
        b_warn.set_ow_sprites(0x06, 1, [(7, 7, 0xAE)])

        with tempfile.TemporaryDirectory() as tmpdir:
            import json
            rom_p = Path(tmpdir) / "warn.sfc"
            base_p = Path(tmpdir) / "base.json"
            bad_p = Path(tmpdir) / "bad.json"
            rom_p.write_bytes(bytes(b_warn.rom))
            base_p.write_text(json.dumps(snap), encoding="utf-8")
            bad_p.write_text('{"schema": "wrong.schema", "findings": []}', encoding="utf-8")

            with redirect_stdout(io.StringIO()):
                # Non-strict passes on WARN-only delta; --strict fails on new WARN
                self.assertEqual(
                    cssc.main(["--rom", str(rom_p), "--baseline", str(base_p)]), 0
                )
                self.assertEqual(
                    cssc.main(["--rom", str(rom_p), "--baseline", str(base_p), "--strict"]), 1
                )
            with redirect_stdout(io.StringIO()), mock.patch("sys.stderr", new=io.StringIO()):
                self.assertEqual(
                    cssc.main(["--rom", str(rom_p), "--baseline", str(bad_p)]), 2
                )


class TestRegistryConsistency(unittest.TestCase):
    def test_extract_registry_slot_hints_filters_non_vram_noise(self):
        self.assertEqual(
            cssc.extract_registry_slot_hints(
                "Alternates Red/Blue by slot parity; parent slot in SprMiscA; "
                "8 OAM slots; Extensible story/reward slot; $7EF300 != 0; $518000"
            ),
            set(),
        )
        self.assertEqual(
            cssc.extract_registry_slot_hints(
                "Place on SW $B0/D6 (avoid OW $36 Goriya Slot 3); native 3BPP gFA"
            ),
            set(),
        )
        self.assertEqual(
            cssc.extract_registry_slot_hints(
                "Slot 2 4BPP ($5800-$5BFF; Bank $68; 0 OW Slot-1)"
            ),
            {2},
        )
        self.assertEqual(
            cssc.extract_registry_slot_hints("VRAM Slots 2-3 ($5800-$5FFF)"),
            {2, 3},
        )
        self.assertEqual(
            cssc.extract_registry_slot_hints("NMI Slot 1 ($5400-$57FF)"),
            {1},
        )

    def test_synthetic_registry_csv_detects_disagreement_without_mutating_files(self):
        import hashlib
        import json

        csv_body = (
            "id,name,subtype,placement_notes,notes\n"
            "$14,Sprite_BusinessScrub,$00,Kalyxo OW Slot 2 sheet $B8,LW Slot 2\n"
            "$14,Sprite_BusinessScrub,$00,Requires Slot 0 sheet $89,Eon Scrub\n"
            "$73,Sprite_Farore,$00,Slot 3 $B5/$C3,Stale hint vs JSON Slot 2\n"
            "$EB,Sprite_HeartPiece,$00,Slot 1 fake,Conflicts with Page 0 HeartPiece\n"
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_p = Path(tmpdir) / "registry.csv"
            out_reg_p = Path(tmpdir) / "reg_report.json"
            base_p = Path(tmpdir) / "base.json"
            csv_p.write_text(csv_body, encoding="utf-8")
            csv_sha_before = hashlib.sha256(csv_p.read_bytes()).hexdigest()
            req_sha_before = hashlib.sha256(
                cssc.DEFAULT_SPRITE_REQUIREMENTS_PATH.read_bytes()
            ).hexdigest()

            with redirect_stdout(io.StringIO()):
                rc_adv = cssc.main([
                    "--check-registry",
                    "--registry-csv", str(csv_p),
                    "--out-registry-json", str(out_reg_p),
                ])
                rc_strict = cssc.main([
                    "--check-registry",
                    "--registry-csv", str(csv_p),
                    "--strict",
                ])

            self.assertEqual(rc_adv, 0)
            self.assertEqual(rc_strict, 1)

            rep = json.loads(out_reg_p.read_text(encoding="utf-8"))
            self.assertEqual(rep["rows_scanned"], 4)
            self.assertEqual(rep["rows_with_slot_hints"], 4)
            self.assertEqual(rep["disagreement_count"], 2)
            self.assertEqual([d["id"] for d in rep["disagreements"]], ["0x73", "0xEB"])

            # Verify neither file was auto-resolved or touched
            self.assertEqual(hashlib.sha256(csv_p.read_bytes()).hexdigest(), csv_sha_before)
            self.assertEqual(
                hashlib.sha256(cssc.DEFAULT_SPRITE_REQUIREMENTS_PATH.read_bytes()).hexdigest(),
                req_sha_before,
            )

            # Verify --baseline ratchets registry disagreements too
            base_doc = {
                "schema": "oracle.sprite_sheet_baseline.v1",
                "findings": [],
                "registry_disagreements": rep["disagreements"],
            }
            base_p.write_text(json.dumps(base_doc), encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(
                    cssc.main([
                        "--check-registry",
                        "--registry-csv", str(csv_p),
                        "--baseline", str(base_p),
                    ]),
                    0,
                )

    def test_real_repo_registry_consistency_runs_cleanly(self):
        res = cssc.check_registry_slot_consistency()
        self.assertGreater(res["rows_scanned"], 200)
        self.assertGreater(res["rows_with_slot_hints"], 50)
        keys = [d["disagreement_key"] for d in res["disagreements"]]
        self.assertEqual(len(keys), len(set(keys)))

    def test_unreachable_child_screen_sprite_stream_skipped(self):
        b = SyntheticRomBuilder()
        # Make 0x10 (parent) + 0x18 (child) a Tall pair; both default to dry land tile16 0x000.
        b.rom[sic.PC_ZS_PARENT_EXPANDED + 0x18] = 0x10
        b.set_ow_meta(0x10, 2, spr_gfx=0x04, spr_pal=0x01)
        b.set_ow_sprites(0x10, 2, [])
        b.set_ow_meta(0x18, 2, spr_gfx=0x04, spr_pal=0x01)
        b.set_ow_sprites(0x18, 2, [(4, 4, 0x55)])

        rep = cssc.scan_rom_sprite_compat(bytes(b.rom), root=ROOT)
        self.assertEqual(
            [f for f in rep["ow_water_terrain"] if f["map_id"] == "0x18"],
            [],
            "Unreachable child screen (m != parent) must not emit ow_water_terrain false positives",
        )
        self.assertEqual(
            [f for f in rep["ow_sheet_mismatches"] if f["map_id"] == "0x18"],
            [],
        )

        # Parent screen (m == parent) must still strictly catch water enemies on dry land.
        b.set_ow_sprites(0x10, 2, [(4, 4, 0x55)])
        rep2 = cssc.scan_rom_sprite_compat(bytes(b.rom), root=ROOT)
        parent_errs = [
            f for f in rep2["ow_water_terrain"]
            if f["map_id"] == "0x10" and f["severity"] == "error"
        ]
        self.assertEqual(len(parent_errs), 1)
        self.assertEqual(parent_errs[0]["sprite_id"], "0x55")


if __name__ == "__main__":
    unittest.main()
