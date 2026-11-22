#!/usr/bin/env python3
"""Unit and compiled 65816 LakeSnes tests for Beta 1 Docks Intro & Doors Polish:
  - Overworld/entrances.asm (`OW $30` Boat Cabin `Ent $83` [43..44,18] & Deck Hatch `Ent $08` [43..44,23],
    solo Link + Impa FollowerId=$01)
  - Scripts/Proposals/apply_beta1_intro_doors_polish_20261121.py (encoding, guards, --dry-run, idempotency)
"""
from __future__ import annotations

import ctypes as C
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROPOSAL_DIR = ROOT / "Scripts" / "Proposals"
TESTS_DIR = ROOT / "Tests"
LIVE_ROM = Path(
    "/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"
)
ASAR_BIN = os.environ.get("ASAR_BIN") or shutil.which("asar")
LAKESNES_DIR = Path(
    os.environ.get("LAKESNES_DIR", "/Users/scawful/src/hobby/LakeSnes")
)

sys.path.insert(0, str(PROPOSAL_DIR))
sys.path.insert(0, str(TESTS_DIR))
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))

import apply_beta1_intro_doors_polish_20261121 as prop  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402
from test_special_ow_quality import _assemble, _compile_lakesnes, _run_call, snes_to_pc  # noqa: E402


class IntroDoorsProposalUnitTests(unittest.TestCase):
    def test_room_00ab_stream_encoding_and_layout(self) -> None:
        self.assertEqual(prop.enc_t1(0x00E2, 6, 40, 15).hex(), "1ba3e2")
        self.assertEqual(prop.enc_t2(0x013E, 8, 53).hex(), "fc8d7e")
        self.assertEqual(prop.enc_t2(0x013E, 50, 53).hex(), "ff2d7e")
        self.assertEqual(prop.enc_t2(0x013F, 12, 36).hex(), "fcc93f")
        self.assertEqual(prop.enc_t3(0x0F93, 15, 37).hex(), "3f94f9")

        stream = prop.ROOM_AB_TARGET_STREAM
        self.assertEqual(len(stream), prop.ROOM_AB_STREAM_CAP)
        self.assertTrue(stream.startswith(b"\xe1\x00"))
        # 52 objects * 3 bytes + 2 header + 6 marker bytes + 5*2 door bytes + 2 ff ff = 176 bytes
        marker = stream.find(b"\xff\xff\xff\xff\xf0\xff")
        self.assertEqual(marker, 2 + 52 * 3)
        self.assertEqual(
            stream[marker + 6 : marker + 18],
            bytes.fromhex("61 0e 82 00 80 00 62 00 60 00 ff ff"),
        )
        # Ensure relocated altar & starter chest bytes exist in stream body
        body = stream[2:marker]
        self.assertIn(prop.enc_t2(0x013F, 12, 4), [body[i : i + 3] for i in range(0, len(body), 3)])
        self.assertIn(prop.enc_t3(0x0F99, 52, 10), [body[i : i + 3] for i in range(0, len(body), 3)])
        self.assertNotIn(prop.enc_t2(0x013F, 12, 36), [body[i : i + 3] for i in range(0, len(body), 3)])

    def test_protected_path_refusal(self) -> None:
        for forbidden in (
            Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"),
            Path("/tmp/some.yazeproj/rom"),
            Path("/tmp/Roms/oos168.sfc"),
            Path("/tmp/DevBuilds/test.sfc"),
            Path("/Users/scawful/src/hobby/oracle-of-secrets/test.sfc"),
        ):
            with self.assertRaises(PermissionError):
                prop.ensure_safe_target(forbidden)

    @unittest.skipUnless(LIVE_ROM.exists() and shutil.which("z3ed"), "Live ROM & z3ed required")
    def test_dry_run_and_apply_idempotent_on_disposable_copy(self) -> None:
        with tempfile.TemporaryDirectory(prefix="test-intro-doors-") as td:
            stage = Path(td) / "stage"
            rom_copy = stage / "rom"
            stage.mkdir()
            shutil.copy2(LIVE_ROM, rom_copy)
            sha_orig = hashlib.sha256(rom_copy.read_bytes()).hexdigest()

            dry = prop.plan_and_apply(rom_copy, apply=False, z3ed="z3ed")
            self.assertEqual(dry["mode"], "dry-run")
            self.assertEqual(dry["sha256_before"], sha_orig)
            self.assertEqual(dry["sha256_after"], sha_orig)
            self.assertEqual(hashlib.sha256(rom_copy.read_bytes()).hexdigest(), sha_orig)

            # Post-promotion LIVE_ROM carries the Two-Deck Ship Rm $00AB stream (\xe1\x14)
            # and already-cleared Rm $0109 dark flag; pre-promotion carries the original stream.
            is_promoted_two_deck = (
                rom_copy.read_bytes()[prop.ROOM_AB_STREAM_PC : prop.ROOM_AB_STREAM_PC + 2] == b"\xe1\x14"
            )
            if is_promoted_two_deck:
                self.assertEqual(dry["actions"], [])
            else:
                self.assertEqual(len(dry["actions"]), 11)

                res1 = prop.plan_and_apply(rom_copy, apply=True, z3ed="z3ed")
                self.assertEqual(res1["mode"], "apply")
                self.assertEqual(res1["ow_tile_writes"], 22)
                self.assertEqual(res1["room_ab_sprites_placed"], 3)

                res2 = prop.plan_and_apply(rom_copy, apply=True, z3ed="z3ed")
                self.assertEqual(res2["actions"], [])
                self.assertEqual(res2["ow_tile_writes"], 0)
                self.assertEqual(res2["room_ab_sprites_placed"], 0)
                self.assertEqual(res2["sha256_before"], res2["sha256_after"])

            final = rom_copy.read_bytes()
            self.assertIsNotNone(lnl.read_native_directory(final, experimental_page_tile16=True))
            self.assertEqual(final[prop.ROOM_0109_DARK_PC], 0x00)
            self.assertEqual(final[prop.MAP_2F_P0_PAL_PC], 0x13)
            self.assertEqual(final[prop.LEGACY_SW_SPR_GFX_PC + 0x18], 0x8E)
            self.assertEqual(final[prop.LEGACY_SW_SPR_PAL_PC + 0x09], 0x08)
            _pc, nt = ctp._native_table_addresses(final)
            for m in (0x90, 0x98):
                for k in ("special_sprite_gfx", "special_sprite_gfx_phase1", "special_sprite_gfx_phase2"):
                    self.assertEqual(final[nt[k] + m], 0x8E)
            for k in ("special_sprite_palettes", "special_sprite_palettes_phase1", "special_sprite_palettes_phase2"):
                self.assertEqual(final[nt[k] + 0x89], 0x08)
            for m in (0xB5, 0xBD):
                self.assertEqual(final[nt["gfx"] + m * 8 : nt["gfx"] + m * 8 + 8], prop.DRAGON_SHIP_G8)
            self.assertEqual(final[prop.PIT_POS_PC : prop.PIT_POS_PC + 8], prop.PIT_0_3_AFTER)
            self.assertEqual(struct.unpack_from("<H", final, prop.PIT_4_POS_PC)[0], 0xFFFF)
            self.assertEqual(struct.unpack_from("<H", final, prop.PIT_4_AREA_PC)[0], 0xFFFF)
            for idx, _, _, _ in prop.GHOST_ENTRANCES:
                self.assertEqual(struct.unpack_from("<H", final, prop.OW_ENT_POS_PC + idx * 2)[0], 0xFFFF)


@unittest.skipUnless(
    ASAR_BIN and LAKESNES_DIR.is_dir(),
    "asar and LakeSnes checkout required for compiled 65816 entrance tests",
)
class DocksBoatEntrancesCompiledTests(unittest.TestCase):
    def test_ow30_boat_cabin_and_deck_hatch_both_halves_solo_and_impa(self) -> None:
        buf = bytearray(0x400000)

        def put_bytes(snes: int, raw: bytes) -> None:
            pc = snes_to_pc(snes)
            buf[pc : pc + len(raw)] = raw

        def put_u16(snes: int, val: int) -> None:
            pc = snes_to_pc(snes)
            buf[pc] = val & 0xFF
            buf[pc + 1] = (val >> 8) & 0xFF

        put_bytes(0x02EEF7, bytes.fromhex("A9A40D9F00207E"))
        put_bytes(0x02EF1A, bytes.fromhex("9F02207E"))
        put_bytes(0x02EF26, bytes.fromhex("9C9606"))
        for i in range(129):
            put_u16(0x1BB96F + i * 2, 0xFFFF)
            put_u16(0x1BBA71 + i * 2, 0xFFFF)
            buf[snes_to_pc(0x1BBB73 + i)] = 0xFF

        # Register Ent $83 (index 126) -> OW $30 cell $0956; Ent $08 (index 127) -> OW $30 cell $0BD6
        put_u16(0x1BB96F + 126 * 2, 0x0030)
        put_u16(0x1BBA71 + 126 * 2, 0x0956)
        buf[snes_to_pc(0x1BBB73 + 126)] = 0x83

        put_u16(0x1BB96F + 127 * 2, 0x0030)
        put_u16(0x1BBA71 + 127 * 2, 0x0BD6)
        buf[snes_to_pc(0x1BBB73 + 127)] = 0x08

        # Seed Map16 definitions at $3D8000 for OW $30 boat cabin & deck hatch tiles
        for tid, ws in (
            (0x04F2, (0x0CE0, 0x90D5, 0x0D1A, 0xCD1B)),
            (0x04F3, (0xD0EB, 0x0CE0, 0xCD1B, 0x4D1A)),
            (0x04F4, (0x08DA, 0x08E8, 0x08D2, 0x08D8)),
            (0x0547, (0x090D, 0x090D, 0x090D, 0x090D)),
            (0x0572, (0x0923, 0x0926, 0x0914, 0x08FE)),
            (0x0573, (0x4926, 0x4923, 0x48FE, 0x4914)),
            (0x058A, (0x090D, 0x090E, 0x090D, 0x090D)),
        ):
            for q, w in enumerate(ws):
                put_u16(0x3D8000 + tid * 8 + q * 2, w)

        asm_src = f"""
lorom
!SPECIAL_OVERWORLD_NATIVE = 0
!SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 0
!ENABLE_SKY_OVERWORLD_ROUTE = 0
!ENABLE_HORSE_FORM = 0

org $368000
Overworld_DrawMap16_Persist:
  STA.l $7E2000, X
  RTL
org $1BC983
  RTL
org $0EDD40
  RTL
org $0FFDAA
  RTL

org $358000
incsrc "{ROOT}/Overworld/entrances.asm"
"""
        with tempfile.TemporaryDirectory() as td:
            rom, labels = _assemble(Path(td), "docks_doors", buf, asm_src)
            lib = _compile_lakesnes(Path(td))
            entry = labels["Overworld_UseEntranceEntry"]

            def setup_ow30(fx: Fixture, cx: int, cy: int, follower: int) -> None:
                fx.word(0x7E040A, 0x0030)
                fx.word(0x7E0708, 0x0000)
                fx.word(0x7E070A, 0x03F0)
                fx.word(0x7E070C, 0x0000)
                fx.word(0x7E070E, 0x007E)
                fx.word(0x7E0020, cy * 16 - 7)
                fx.word(0x7E0022, cx * 16 + 4)
                fx.put(0x7E002F, 0x00)
                fx.put(0x7E0010, 0x09)
                fx.put(0x7E00F0, 0x08)  # holding UP
                fx.put(0x7EF3CC, follower)
                fx.put(0x7E010E, 0x00)
                fx.put(0x7E010C, 0x00)
                fx.word(0x7E2000 + 0x0956, 0x04F2)
                fx.word(0x7E2000 + 0x0958, 0x04F3)
                fx.word(0x7E2000 + 0x095A, 0x04F4)
                fx.word(0x7E2000 + 0x0BD4, 0x0547)
                fx.word(0x7E2000 + 0x0BD6, 0x0572)
                fx.word(0x7E2000 + 0x0BD8, 0x0573)
                fx.word(0x7E2000 + 0x0BDA, 0x058A)

            for follower in (0x00, 0x01):  # Solo Link and Impa follower
                for cx, cy, exp_eid in (
                    (43, 23, 0x08),  # Deck Hatch left
                    (44, 23, 0x08),  # Deck Hatch right
                ):
                    fx = Fixture(lib, rom, labels)
                    setup_ow30(fx, cx, cy, follower)
                    _run_call(fx, entry)
                    self.assertEqual(
                        fx.get(0x7E010E),
                        exp_eid,
                        f"Expected Ent 0x{exp_eid:02X} at ({cx},{cy}) follower={follower}",
                    )
                    self.assertEqual(fx.get(0x7E010C), 0x06)

                # Exit-only cabin door ($0956/$0958) and non-hatch wood deck must NOT falsely enter
                for cx, cy in ((43, 18), (44, 18), (45, 18), (42, 23)):
                    fx = Fixture(lib, rom, labels)
                    setup_ow30(fx, cx, cy, follower)
                    _run_call(fx, entry)
                    self.assertEqual(
                        fx.get(0x7E010E),
                        0x00,
                        f"Tile ({cx},{cy}) must not trigger entrance",
                    )

    def test_dragon_ship_bg_sheets_preserved_alongside_sprite_overrides(self) -> None:
        buf = bytearray(0x400000)

        def put_sheet(pc_bank: int, pc_hi: int, pc_lo: int, idx: int, snes: int) -> None:
            buf[pc_bank + idx] = (snes >> 16) & 0xFF
            buf[pc_hi + idx] = (snes >> 8) & 0xFF
            buf[pc_lo + idx] = snes & 0xFF

        # Seed matching base table so !GfxSheet_BaseTable == 1, plus Dragon Ship $FA/$FB
        for i in range(0xDF):
            put_sheet(0x004F80, 0x00505F, 0x00513E, i, 0x908000 + i * 0x10)
            put_sheet(0x11FD00, 0x11FE00, 0x11FF00, i, 0x908000 + i * 0x10)
        put_sheet(0x11FD00, 0x11FE00, 0x11FF00, 0xFA, 0xA3F2A2)
        put_sheet(0x11FD00, 0x11FE00, 0x11FF00, 0xFB, 0xA3F6E8)

        asm_src = f"""
lorom
!DISABLE_SPRITES = 1
org $5A8000
Oracle_AbyssGbc_RemapBg:
  RTL
Oracle_EonOwl_ArrivalSheet:
  RTL

incsrc "{ROOT}/Core/gfx_sheet_table.asm"

; Simulate Core/Generated/source_sprite_sheets/sheet_overrides.asm placing $FA/$FB in
; Option C window worlds 0/1/3 (LW/DW/Dungeon), preserving world=2 Dragon Ship.
; PunchGoron ($FA) in LW (w=0), DW (w=1), Dungeon (w=3); GbcTingle ($FB) in DW (w=1), Dungeon (w=3).
org $5DFC00+(0*32)+($FA-$DF) : db $C7
org $5DFC80+(0*32)+($FA-$DF) : db $AD
org $5DFD00+(0*32)+($FA-$DF) : db $00
org $5DFC00+(1*32)+($FA-$DF) : db $C7
org $5DFC80+(1*32)+($FA-$DF) : db $AD
org $5DFD00+(1*32)+($FA-$DF) : db $00
org $5DFC00+(3*32)+($FA-$DF) : db $C7
org $5DFC80+(3*32)+($FA-$DF) : db $AD
org $5DFD00+(3*32)+($FA-$DF) : db $00
org $5DFC00+(1*32)+($FB-$DF) : db $C7
org $5DFC80+(1*32)+($FB-$DF) : db $B0
org $5DFD00+(1*32)+($FB-$DF) : db $E0
org $5DFC00+(3*32)+($FB-$DF) : db $C7
org $5DFC80+(3*32)+($FB-$DF) : db $B0
org $5DFD00+(3*32)+($FB-$DF) : db $E0
"""
        with tempfile.TemporaryDirectory() as td:
            rom, labels = _assemble(Path(td), "dragon_ship_bg", buf, asm_src)
            lib = _compile_lakesnes(Path(td))
            bg_fn = labels["GfxSheet_GetPtr_BgCA"]
            spr_fn = labels["GfxSheet_GetPtr_SprCA"]

            def read24(fx: Fixture) -> int:
                return fx.get(0x7E00C8) | (fx.get(0x7E00C9) << 8) | (fx.get(0x7E00CA) << 16)

            # 1. SW $B5 and $BD (world=2 Special) BG sheets $FA/$FB MUST resolve to Dragon Ship $A3F2A2/$A3F6E8
            for area in (0xB5, 0xBD):
                for sid, exp in ((0xFA, 0xA3F2A2), (0xFB, 0xA3F6E8)):
                    fx = Fixture(lib, rom, labels)
                    fx.put(0x7E001B, 0x00)
                    fx.put(0x7E008A, area)
                    _run_call(fx, bg_fn, y=sid, m16=False, x16=False)
                    self.assertEqual(read24(fx), exp, f"SW 0x{area:02X} BG 0x{sid:02X}")

            # 2. Sprite loader ($87 Punching Goron -> $FA-$73=$87 in LW/DW/Dungeon,
            #    $88 GbcTingle -> $FB-$73=$88 in DW/Dungeon) resolves to $C7AD00/$C7B0E0
            for indoors, area, rel_sid, exp in (
                (0x00, 0x30, 0x87, 0xC7AD00),  # LW PunchGoron
                (0x00, 0x40, 0x87, 0xC7AD00),  # DW PunchGoron
                (0x00, 0x40, 0x88, 0xC7B0E0),  # DW GbcTingle
                (0x01, 0xB5, 0x87, 0xC7AD00),  # Dungeon PunchGoron
                (0x01, 0xB5, 0x88, 0xC7B0E0),  # Dungeon GbcTingle
            ):
                fx = Fixture(lib, rom, labels)
                fx.put(0x7E001B, indoors)
                fx.put(0x7E008A, area)
                _run_call(fx, spr_fn, y=rel_sid, m16=False, x16=False)
                self.assertEqual(read24(fx), exp, f"Spr 0x{rel_sid:02X} indoors={indoors} area=0x{area:02X}")

            # 3. Underworld ($1B != 0) BG reads world=3 window ($C7AD00) rather than Dragon Ship
            fx = Fixture(lib, rom, labels)
            fx.put(0x7E001B, 0x01)
            fx.put(0x7E008A, 0xB5)
            _run_call(fx, bg_fn, y=0xFA, m16=False, x16=False)
            self.assertEqual(read24(fx), 0xC7AD00)


if __name__ == "__main__":
    unittest.main()
