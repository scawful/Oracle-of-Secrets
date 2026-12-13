"""Synthetic-fixture unit tests for Scripts/QA/sprite_contact_sheet.py.

Zero ROM files and zero emulator launches: builds exact SNES 4bpp VRAM, CGRAM,
544-byte OAM, WRAM SceneDumps, an in-memory 2 MiB LoROM table fixture, and a
pure-Python fake runtime to verify every offline and capture-loop contract.
"""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import types
from typing import Any
import unittest
from unittest import mock

from PIL import Image

QA_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = QA_DIR.parents[1]
for _p in (QA_DIR, REPO_ROOT / "Scripts" / "Generate", REPO_ROOT / "Scripts" / "Tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import combat_lab  # noqa: E402
import dungeon_room_layout as drl  # noqa: E402
import lakesnes_gauntlet as lg  # noqa: E402
import scene_check  # noqa: E402
import sprite_contact_sheet as scs  # noqa: E402


# ---------------------------------------------------------------------------
# Synthetic SNES VRAM / CGRAM / OAM / WRAM / ROM fixture builders
# ---------------------------------------------------------------------------

DEFAULT_PPU: dict[str, int] = {
    "obj_tile_adr1": 0x4000,
    "obj_tile_adr2": 0x5000,
}


def _rgb_to_bgr555(r: int, g: int, b: int) -> int:
    return ((r >> 3) & 0x1F) | (((g >> 3) & 0x1F) << 5) | (((b >> 3) & 0x1F) << 10)


def _set_obj_color(cgram: bytearray, palette: int, color_idx: int, rgb: tuple[int, int, int]) -> None:
    idx = 128 + palette * 16 + color_idx
    word = _rgb_to_bgr555(*rgb)
    cgram[idx * 2] = word & 0xFF
    cgram[idx * 2 + 1] = (word >> 8) & 0xFF


def _encode_4bpp_tile(pixels: list[int]) -> bytes:
    assert len(pixels) == 64
    out = bytearray(32)
    for y in range(8):
        p0 = p1 = p2 = p3 = 0
        for x in range(8):
            c = pixels[y * 8 + x] & 0x0F
            bit = 1 << (7 - x)
            if c & 1:
                p0 |= bit
            if c & 2:
                p1 |= bit
            if c & 4:
                p2 |= bit
            if c & 8:
                p3 |= bit
        out[2 * y] = p0
        out[2 * y + 1] = p1
        out[16 + 2 * y] = p2
        out[17 + 2 * y] = p3
    return bytes(out)


def _write_vram_tile(
    vram: bytearray,
    tile_num: int,
    name_table: int,
    pixels: list[int],
    ppu: dict[str, int] = DEFAULT_PPU,
) -> None:
    word = scene_check.obj_tile_word(ppu, tile_num, name_table)
    base = (word & 0x7FFF) * 2
    vram[base:base + 32] = _encode_4bpp_tile(pixels)


def _solid_tile(color: int, *, inset: int = 1) -> list[int]:
    px = [0] * 64
    for y in range(inset, 8 - inset):
        for x in range(inset, 8 - inset):
            px[y * 8 + x] = color
    return px


def _asym_tile(c_left: int, c_right: int) -> list[int]:
    px = [0] * 64
    for y in range(1, 7):
        for x in range(1, 4):
            px[y * 8 + x] = c_left
        for x in range(4, 7):
            px[y * 8 + x] = c_right
    return px


def _build_oam(entries: list[dict[str, Any]]) -> bytes:
    oam = bytearray(544)
    for i in range(128):
        oam[i * 4 + 1] = 0xE8  # hidden ($E0..$EF)
    for e in entries:
        idx = int(e["index"])
        x = int(e["x"])
        y = int(e["y"])
        tile = int(e["tile"]) & 0xFF
        name_table = int(e.get("name_table", 1)) & 1
        palette = int(e.get("palette", 0)) & 7
        priority = int(e.get("priority", 2)) & 3
        hflip = bool(e.get("hflip", False))
        vflip = bool(e.get("vflip", False))
        large = bool(e.get("large", False))
        props = (
            name_table
            | (palette << 1)
            | (priority << 4)
            | (0x40 if hflip else 0)
            | (0x80 if vflip else 0)
        )
        oam[idx * 4] = x & 0xFF
        oam[idx * 4 + 1] = y & 0xFF
        oam[idx * 4 + 2] = tile
        oam[idx * 4 + 3] = props
        x_msb = 1 if (x < 0 or x >= 256) else 0
        hi_bits = x_msb | (2 if large else 0)
        shift = (idx & 3) * 2
        oam[512 + (idx >> 2)] &= ~(0x03 << shift)
        oam[512 + (idx >> 2)] |= (hi_bits << shift)
    return bytes(oam)


def _make_scene_dump(
    *,
    sprites: list[dict[str, Any]],
    oam_entries: list[dict[str, Any]],
    vram: bytes,
    cgram: bytes,
    link_xy: tuple[int, int] = (80, 120),
    cam_xy: tuple[int, int] = (0, 0),
    indoors: bool = True,
    room_id: int = 0x0046,
    area_id: int = 0x23,
    module: int = 0x07,
    submodule: int = 0x00,
    bright: int = 0x0F,
    spriteset: int = 0x52,
    pal_bg: int = 0x09,
    pal_spr: tuple[int, int, int] = (0x01, 0x02, 0x03),
) -> scene_check.SceneDump:
    wram = bytearray(0x2000)
    wram[0x10] = module & 0xFF
    wram[0x11] = submodule & 0xFF
    wram[0x13] = bright & 0xFF
    wram[scs.WRAM_INDOORS] = 1 if indoors else 0
    wram[scs.WRAM_AREA] = area_id & 0xFF
    wram[scs.WRAM_ROOM] = room_id & 0xFF
    wram[scs.WRAM_ROOM + 1] = (room_id >> 8) & 0xFF
    wram[scs.WRAM_SPRSET1] = spriteset & 0xFF
    wram[scs.WRAM_PALBG] = pal_bg & 0xFF
    wram[scs.WRAM_PALSPR0] = pal_spr[0] & 0xFF
    wram[scs.WRAM_PALSPR1] = pal_spr[1] & 0xFF
    wram[scs.WRAM_PALSPR2] = pal_spr[2] & 0xFF
    wram[0x22] = link_xy[0] & 0xFF
    wram[0x23] = (link_xy[0] >> 8) & 0xFF
    wram[0x20] = link_xy[1] & 0xFF
    wram[0x21] = (link_xy[1] >> 8) & 0xFF
    wram[0x24] = 0xFF  # grounded Link Z sentinel ($FFFF)
    wram[0x25] = 0xFF
    wram[0xE2] = cam_xy[0] & 0xFF
    wram[0xE3] = (cam_xy[0] >> 8) & 0xFF
    wram[0xE8] = cam_xy[1] & 0xFF
    wram[0xE9] = (cam_xy[1] >> 8) & 0xFF
    for s in sprites:
        slot = int(s["slot"])
        sx, sy = int(s["x"]), int(s["y"])
        wram[scs.SPR_STATE + slot] = int(s.get("state", 0x09))
        wram[scs.SPR_ID + slot] = int(s["id"])
        wram[scs.SPR_SUBTYPE + slot] = int(s.get("subtype", 0))
        wram[scs.SPR_X + slot] = sx & 0xFF
        wram[scs.SPR_XH + slot] = (sx >> 8) & 0xFF
        wram[scs.SPR_Y + slot] = sy & 0xFF
        wram[scs.SPR_YH + slot] = (sy >> 8) & 0xFF
        wram[scs.SPR_ACTION + slot] = int(s.get("action", 0))
        wram[scs.SPR_HEALTH + slot] = int(s.get("health", 12))
        wram[scs.SPR_OAMCOUNT + slot] = int(s.get("oam_count", 4))
        wram[scs.SPR_OAMPROP + slot] = int(s.get("oam_prop", 0x06))
        wram[scs.SPR_HITBOX + slot] = int(s.get("hitbox", 0x00))
        wram[scs.SPR_HEIGHT + slot] = int(s.get("height", 0x00))
    return scene_check.SceneDump(
        rgba=bytes(256 * 224 * 4),
        vram=bytes(vram),
        cgram=bytes(cgram),
        oam=_build_oam(oam_entries),
        wram=bytes(wram),
        save=bytes(0x500),
        ppu=dict(DEFAULT_PPU),
        meta={"backend": "synthetic"},
    )


def _make_base_vram_cgram(*, pal3_accent: tuple[int, int, int] = (240, 48, 48)) -> tuple[bytearray, bytearray]:
    vram = bytearray(0x10000)
    cgram = bytearray(512)
    # Link palette 0 (Page 0 tiles 0x00/0x01/0x10/0x11)
    _set_obj_color(cgram, 0, 1, (48, 200, 72))
    _set_obj_color(cgram, 0, 2, (240, 200, 152))
    _write_vram_tile(vram, 0x00, 0, _solid_tile(1))
    _write_vram_tile(vram, 0x01, 0, _solid_tile(2))
    _write_vram_tile(vram, 0x10, 0, _solid_tile(1))
    _write_vram_tile(vram, 0x11, 0, _solid_tile(1))

    # Sprite palette 3 (Page 1 tiles 0x20/0x21/0x30/0x31 and 0x22)
    _set_obj_color(cgram, 3, 1, pal3_accent)
    _set_obj_color(cgram, 3, 2, (248, 224, 96))
    _set_obj_color(cgram, 3, 3, (64, 128, 248))
    _write_vram_tile(vram, 0x20, 1, _asym_tile(1, 2))
    _write_vram_tile(vram, 0x21, 1, _solid_tile(2))
    _write_vram_tile(vram, 0x30, 1, _solid_tile(3))
    _write_vram_tile(vram, 0x31, 1, _solid_tile(1))
    _write_vram_tile(vram, 0x22, 1, _solid_tile(3))
    # HUD / unrelated tile
    _write_vram_tile(vram, 0x40, 1, _solid_tile(2))
    return vram, cgram


def _make_synthetic_rom() -> bytes:
    """Build an in-memory 2 MiB LoROM fixture with OW + Dungeon sprite placements."""
    rom = bytearray(0x200000)
    # Default OW parent map ($125EC..+$40): each area is its own parent except 0x24 -> 0x23.
    for i in range(0x40):
        rom[0x125EC + i] = i
    rom[0x125EC + 0x24] = 0x23

    # Sprite blocksets ($005B57): 4 bytes per blockset (nonzero -> byte + 0x73).
    rom[scs.SPRITE_BLOCKSET_PC + 0x06 * 4 : scs.SPRITE_BLOCKSET_PC + 0x06 * 4 + 4] = bytes([0x10, 0x11, 0x00, 0x12])
    rom[scs.SPRITE_BLOCKSET_PC + 0x52 * 4 : scs.SPRITE_BLOCKSET_PC + 0x52 * 4 + 4] = bytes([0x20, 0x21, 0x22, 0x23])
    rom[scs.SPRITE_BLOCKSET_PC + 0x55 * 4 : scs.SPRITE_BLOCKSET_PC + 0x55 * 4 + 4] = bytes([0x30, 0x00, 0x00, 0x31])

    # OW sprite gfx/palette tables for phase 1: area 0x23 (ss=0x06, pal=0x02), area 0x2A (ss=0x06, pal=0x05).
    rom[scs.OW_SPR_GFX_PC + 0x23 + 0x40] = 0x06
    rom[scs.OW_SPR_PAL_PC + 0x23 + 0x40] = 0x02
    rom[scs.OW_SPR_GFX_PC + 0x2A + 0x40] = 0x06
    rom[scs.OW_SPR_PAL_PC + 0x2A + 0x40] = 0x05

    # OW phase-1 sprite pointer table (scs.OW_SPR_PTRS_EXPANDED[1] = 0x141578, Bank $09 pointers).
    rom[scs.OW_SPR_PTRS_EXPANDED[1] + 0x23 * 2 : scs.OW_SPR_PTRS_EXPANDED[1] + 0x23 * 2 + 2] = (0x9000).to_bytes(2, "little")
    rom[scs.OW_SPR_PTRS_EXPANDED[1] + 0x2A * 2 : scs.OW_SPR_PTRS_EXPANDED[1] + 0x2A * 2 + 2] = (0x9020).to_bytes(2, "little")
    rom[scs.OW_SPR_PTRS_EXPANDED[1] + 0x24 * 2 : scs.OW_SPR_PTRS_EXPANDED[1] + 0x24 * 2 + 2] = (0x9040).to_bytes(2, "little")

    # OW sprite streams at PC 0x049000 / 0x049020 / 0x049040.
    # Area 0x23: sprite 0x2C + OW overlord 0xF5 (must be skipped).
    rom[0x049000:0x049007] = bytes([0x05, 0x06, 0x2C, 0x08, 0x09, 0xF5, 0xFF])
    # Area 0x2A: sprite 0x2C in a second palette context.
    rom[0x049020:0x049024] = bytes([0x04, 0x04, 0x2C, 0xFF])
    # Area 0x24 (child quadrant of 0x23): must be ignored by parent filter.
    rom[0x049040:0x049044] = bytes([0x01, 0x01, 0x2C, 0xFF])

    # OW exits: exit 3 -> via_room 0x00FE onto area 0x23; exit 4 -> via_room 0x0104 onto area 0x2A.
    rom[scs.PC_OW_EXIT_ROOM + 3 * 2 : scs.PC_OW_EXIT_ROOM + 3 * 2 + 2] = (0x00FE).to_bytes(2, "little")
    rom[scs.PC_OW_EXIT_AREA + 3] = 0x23
    rom[scs.PC_OW_EXIT_ROOM + 4 * 2 : scs.PC_OW_EXIT_ROOM + 4 * 2 + 2] = (0x0104).to_bytes(2, "little")
    rom[scs.PC_OW_EXIT_AREA + 4] = 0x2A

    # Vanilla entrance table (PC_ENT_ROOM_VANILLA): ent 0x12 -> room 0x0046, ent 0x20 -> room 0x005A.
    rom[scs.PC_ENT_ROOM_VANILLA + 0x12 * 2 : scs.PC_ENT_ROOM_VANILLA + 0x12 * 2 + 2] = (0x0046).to_bytes(2, "little")
    rom[scs.PC_ENT_ROOM_VANILLA + 0x20 * 2 : scs.PC_ENT_ROOM_VANILLA + 0x20 * 2 + 2] = (0x005A).to_bytes(2, "little")

    # Dungeon room header table at SNES $04:F000 (PC 0x027000), headers in Bank $04 at $F400/$F420/$F440.
    rom[drl.HEADER_OPERAND_PC : drl.HEADER_OPERAND_PC + 3] = bytes([0x00, 0xF0, 0x04])
    rom[drl.HEADER_BANK_PC] = 0x04
    # Room 0x0046: pal=0x09, blockset=0x03, spriteset=0x12 (effective 0x52)
    rom[0x027000 + 0x46 * 2 : 0x027000 + 0x46 * 2 + 2] = (0xF400).to_bytes(2, "little")
    rom[0x027400:0x027407] = bytes([0x00, 0x09, 0x03, 0x12, 0x00, 0x00, 0x00])
    # Room 0x005A: pal=0x0C, blockset=0x04, spriteset=0x15 (effective 0x55)
    rom[0x027000 + 0x5A * 2 : 0x027000 + 0x5A * 2 + 2] = (0xF420).to_bytes(2, "little")
    rom[0x027420:0x027427] = bytes([0x00, 0x0C, 0x04, 0x15, 0x00, 0x00, 0x00])
    # Room 0x0070: empty room (unplaced context test), pal=0x07, spriteset=0x12
    rom[0x027000 + 0x70 * 2 : 0x027000 + 0x70 * 2 + 2] = (0xF440).to_bytes(2, "little")
    rom[0x027440:0x027447] = bytes([0x00, 0x07, 0x02, 0x12, 0x00, 0x00, 0x00])

    # Legacy room sprite pointer table at SNES $09:A000 (PC 0x04A000).
    rom[scs.ROOMS_SPRITE_PTR_PC : scs.ROOMS_SPRITE_PTR_PC + 2] = (0xA000).to_bytes(2, "little")
    rom[0x04A000 + 0x46 * 2 : 0x04A000 + 0x46 * 2 + 2] = (0xB000).to_bytes(2, "little")
    rom[0x04A000 + 0x5A * 2 : 0x04A000 + 0x5A * 2 + 2] = (0xB020).to_bytes(2, "little")

    # Room 0x0046 stream (PC 0x04B000): sort byte 0, sprite 0x11 sub 0x03, BigKey marker (0xFD,0x00,0xE4), overlord (b1=0xE5).
    rom[0x04B000:0x04B00B] = bytes([
        0x00,
        0x0C, (3 << 5) | 0x0A, 0x11,
        0xFD, 0x00, 0xE4,
        0x04, 0xE5, 0x11,
        0xFF,
    ])
    # Room 0x005A stream (PC 0x04B020): sort byte 0, sprite 0x11 sub 0x00, sprite 0x2C sub 0x00.
    rom[0x04B020:0x04B028] = bytes([
        0x00,
        0x08, 0x08, 0x11,
        0x09, 0x0E, 0x2C,
        0xFF,
    ])
    return bytes(rom)


# ---------------------------------------------------------------------------
# Unit tests
# ---------------------------------------------------------------------------

class TestIdParsingAndValidation(unittest.TestCase):
    def test_imports_combat_lab_directly(self) -> None:
        self.assertIs(scs.combat_lab, combat_lab)

    def test_parse_int_id_formats_and_bounds(self) -> None:
        self.assertEqual(scs.parse_int_id("0x1D", max_val=0xFF), 0x1D)
        self.assertEqual(scs.parse_int_id("$1d", max_val=0xFF), 0x1D)
        self.assertEqual(scs.parse_int_id("29", max_val=0xFF), 29)
        self.assertEqual(scs.parse_int_id(0x046, max_val=0xFFFF), 0x046)
        self.assertEqual(scs.parse_int_id("0x0240", max_val=0xFFFF), 0x0240)
        with self.assertRaises(ValueError):
            scs.parse_int_id("0x100", max_val=0xFF)
        with self.assertRaises(ValueError):
            scs.parse_int_id(True)
        with self.assertRaises(ValueError):
            scs.parse_int_id("   ")

    def test_cli_mode_defaults_to_visit_and_rejects_auto(self) -> None:
        ap = scs.build_arg_parser()
        ns = ap.parse_args(["--sprite", "0x1D", "--out", "/tmp/sheet_visit"])
        self.assertEqual(ns.mode, "visit")
        self.assertFalse(ns.cold_boot)
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            ap.parse_args(["--sprite", "0x1D", "--mode", "auto", "--out", "/tmp/sheet_auto"])

    def test_cli_cold_boot_mutually_exclusive_with_state_and_sram(self) -> None:
        ap = scs.build_arg_parser()
        for bad_args in (
            ["--sprite", "0x1D", "--cold-boot", "--state", "/tmp/a.lssf", "--out", "/tmp/o"],
            ["--sprite", "0x1D", "--cold-boot", "--sram", "/tmp/a.srm", "--out", "/tmp/o"],
            ["--sprite", "0x1D", "--state", "/tmp/a.lssf", "--sram", "/tmp/a.srm", "--out", "/tmp/o"],
        ):
            with self.assertRaises(SystemExit) as exc, redirect_stderr(io.StringIO()):
                ap.parse_args(bad_args)
            self.assertEqual(exc.exception.code, 2)

        # Control: --cold-boot with --tape is accepted.
        ns = ap.parse_args(["--sprite", "0x1D", "--cold-boot", "--tape", "/tmp/route.json", "--out", "/tmp/o"])
        self.assertTrue(ns.cold_boot)
        self.assertIsNone(ns.state)
        self.assertIsNone(ns.sram)
        self.assertEqual(ns.tape, Path("/tmp/route.json"))

        # Programmatic mutual-exclusivity checks in _prepare_runtime_context and run_capture.
        rom = _make_synthetic_rom()
        vram, cgram = _make_base_vram_cgram()
        d0 = _make_scene_dump(sprites=[], oam_entries=[], vram=vram, cgram=cgram)
        ctx = scs.discover_sprite_contexts(rom, 0x11, room_filter=0x0046)[0]
        with tempfile.TemporaryDirectory() as tmp:
            sram_file = Path(tmp) / "test.srm"
            sram_file.write_bytes(b"\x00" * scs.BLANK_SRAM_SIZE)
            rom_path = Path(tmp) / "synthetic.sfc"
            rom_path.write_bytes(rom)
            with self.assertRaises(ValueError):
                scs._prepare_runtime_context(
                    _FakeRuntime([d0], rom),
                    rom,
                    ctx,
                    0x11,
                    mode="visit",
                    subtype=0x03,
                    subtype_filter=0x03,
                    state_path=None,
                    sram_path=sram_file,
                    tape=[("Right", 8)],
                    profile=None,
                    entrance_override=None,
                    exit_room_override=None,
                    cold_boot=True,
                )
            with self.assertRaises(ValueError):
                scs.run_capture(
                    sprite_id=0x11,
                    out_dir=Path(tmp) / "out",
                    rom_path=rom_path,
                    room_filter=0x0046,
                    sram_path=sram_file,
                    cold_boot=True,
                )

    def test_cli_room_id_accepts_expanded_u16_ids(self) -> None:
        rom = _make_synthetic_rom()
        with tempfile.TemporaryDirectory() as tmp:
            rom_path = Path(tmp) / "synthetic.sfc"
            rom_path.write_bytes(rom)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = scs.main(["--sprite", "0x1D", "--room", "0x0240", "--list-contexts", "--rom", str(rom_path)])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["context_count"], 1)
            ctx = payload["contexts"][0]
            self.assertEqual(ctx["primary_location_id"], "0x0240")
            self.assertEqual(ctx["spriteset"], "unknown")
            self.assertEqual(ctx["palette_id"], "unknown")
            self.assertEqual(ctx["loaded_sheets"], "unknown")
            self.assertFalse(ctx["placed"])

    def test_out_dir_must_be_outside_repo(self) -> None:
        with self.assertRaises(ValueError):
            combat_lab.assert_outside_repo(REPO_ROOT / "Scripts" / "QA" / "tmp_sheet")
        with tempfile.TemporaryDirectory() as tmp:
            resolved = combat_lab.assert_outside_repo(Path(tmp) / "sheet")
            self.assertEqual(resolved, (Path(tmp) / "sheet").resolve())

    def test_scale_below_3x_rejected(self) -> None:
        ctx = scs.SpriteContext(
            context_id="test_ctx",
            scope="dungeon",
            primary_location_id=0x0046,
            all_locations=[0x0046],
            phase=-1,
            spriteset=0x52,
            room_spriteset=0x12,
            palette_id=0x09,
            loaded_sheets=[0x93, 0x94, 0x95, 0x96],
        )
        meta = {"sprite_id": "0x1D", "sprite_id_int": 0x1D, "name": "Darknut", "is_custom": True}
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                scs.compose_sprite_contact_sheet(
                    [],
                    sprite_meta=meta,
                    context=ctx,
                    rom_sha256="a" * 64,
                    out_png=Path(tmp) / "bad.png",
                    scale=2,
                )

    def test_resolve_sprite_metadata_respects_hijacked_flag(self) -> None:
        fake_reg = {
            "sprites": {
                "0x1D": {
                    "sprite_id": "0x1D",
                    "oracle_name": "Darknut",
                    "category": "enemy",
                    "hijacked_vanilla": True,
                    "asm_source": "Sprites/Enemies/darknut.asm",
                },
                "0x41": {
                    "sprite_id": "0x41",
                    "oracle_name": "Blue Soldier",
                    "category": "enemy",
                    "hijacked_vanilla": False,
                    "asm_source": "Core/early_game_balance.asm",
                },
            }
        }
        custom = scs.resolve_sprite_metadata(0x1D, registry=fake_reg)
        self.assertTrue(custom["is_custom"])
        self.assertEqual(custom["name"], "Darknut")
        self.assertEqual(custom["asm_paths"], ["Sprites/Enemies/darknut.asm"])

        vanilla_patched = scs.resolve_sprite_metadata(0x41, registry=fake_reg)
        self.assertFalse(vanilla_patched["is_custom"])
        self.assertEqual(vanilla_patched["name"], "Blue Soldier")


class TestHitboxDecoding(unittest.TestCase):
    def test_table_has_all_32_entries(self) -> None:
        self.assertEqual(len(scs.SPRITE_HITBOX_TABLE), 32)

    def test_spot_checks_against_sprite_functions_asm(self) -> None:
        hb0 = scs.decode_sprite_hitbox(0x00, 0x00)
        self.assertTrue(hb0.active)
        self.assertEqual((hb0.rel_x, hb0.rel_y, hb0.width, hb0.height), (2, 0, 12, 14))
        self.assertFalse(hb0.harmless)

        hb9 = scs.decode_sprite_hitbox(0x89, 0x00)  # bit 7 harmless + index 0x09
        self.assertTrue(hb9.active)
        self.assertTrue(hb9.harmless)
        self.assertEqual(hb9.index, 0x09)
        self.assertEqual((hb9.rel_x, hb9.rel_y, hb9.width, hb9.height), (-4, -4, 24, 24))

        hb_d = scs.decode_sprite_hitbox(0x6D, 0x04)  # bits 6+5 + index 0x0D
        self.assertTrue(hb_d.active)
        self.assertTrue(hb_d.ignore_clear)
        self.assertTrue(hb_d.persist)
        self.assertEqual((hb_d.rel_x, hb_d.rel_y, hb_d.width, hb_d.height), (-16, -16, 48, 48))

        hb_1d = scs.decode_sprite_hitbox(0x1D, 0x00)
        self.assertEqual((hb_1d.rel_x, hb_1d.rel_y, hb_1d.width, hb_1d.height), (-32, -16, 80, 48))

    def test_spr_height_ge_0x80_disables_hitbox(self) -> None:
        hb = scs.decode_sprite_hitbox(0x0A, 0x80)
        self.assertFalse(hb.active)
        self.assertEqual(hb.disabled_reason, "spr_height_ge_0x80")
        self.assertEqual((hb.width, hb.height), (32, 40))

    def test_link_hitbox_geometry(self) -> None:
        lhb = scs.decode_link_hitbox()
        self.assertTrue(lhb.active)
        self.assertEqual((lhb.rel_x, lhb.rel_y, lhb.width, lhb.height), (4, 8, 8, 8))


class TestOamRenderingAndPoseExtraction(unittest.TestCase):
    def test_snes_priority_hflip_transparency_and_isolation(self) -> None:
        vram, cgram = _make_base_vram_cgram()
        # Target sprite 0x1D at (120, 100): two overlapping Page-1 OAM tiles.
        # Index 10 (higher priority, lower index) overlaps index 20 with tile 0x20 (color 1/2) vs tile 0x22 (color 3).
        oam_entries = [
            # Link on Page 0 at (60, 100)
            {"index": 2, "x": 60, "y": 100, "tile": 0x00, "name_table": 0, "palette": 0, "large": True},
            # HUD icon above HUD_BOTTOM (y=8) — must be excluded
            {"index": 5, "x": 120, "y": 8, "tile": 0x40, "name_table": 1, "palette": 3, "large": False},
            # Target sprite OAM (higher priority idx 10, lower priority idx 20)
            {"index": 10, "x": 120, "y": 100, "tile": 0x20, "name_table": 1, "palette": 3, "large": False},
            {"index": 20, "x": 120, "y": 100, "tile": 0x22, "name_table": 1, "palette": 3, "large": False},
            # Far unrelated sprite 0x41 at (200, 140) — must be excluded
            {"index": 40, "x": 200, "y": 140, "tile": 0x40, "name_table": 1, "palette": 3, "large": True},
        ]
        sprites = [
            {"slot": 0, "id": 0x1D, "x": 120, "y": 100, "hitbox": 0x00, "action": 1},
            {"slot": 1, "id": 0x41, "x": 200, "y": 140, "hitbox": 0x00, "action": 0},
        ]
        dump = _make_scene_dump(sprites=sprites, oam_entries=oam_entries, vram=vram, cgram=cgram, link_xy=(60, 100))
        pose = scs.extract_pose_from_dump(dump, 0x1D, frame_index=0)
        self.assertIsNotNone(pose)
        assert pose is not None
        self.assertEqual([item.index for item in pose.oam_items], [10, 20])
        self.assertIsNotNone(pose.link_rgba)
        # Corner pixel (0, 0) is color index 0 in both tiles -> must be fully transparent.
        self.assertEqual(pose.sprite_rgba.getpixel((0, 0))[3], 0)
        # Interior pixel (2, 2): lower OAM index 10 (color 1, reddish) must win over index 20 (color 3, blueish).
        r, g, b, a = pose.sprite_rgba.getpixel((2, 2))
        self.assertEqual(a, 255)
        self.assertGreater(r, b)

        # Flip index 10 horizontally: left/right halves swap so pixel (2, 2) gets color 2 (yellowish, high g).
        oam_entries_flip = [dict(e) for e in oam_entries]
        oam_entries_flip[2]["hflip"] = True
        dump_flip = _make_scene_dump(sprites=sprites, oam_entries=oam_entries_flip, vram=vram, cgram=cgram, link_xy=(60, 100))
        pose_flip = scs.extract_pose_from_dump(dump_flip, 0x1D, frame_index=1)
        assert pose_flip is not None
        self.assertNotEqual(pose.pose_hash, pose_flip.pose_hash)
        self.assertNotEqual(pose.oam_tile_hash, pose_flip.oam_tile_hash)
        rf, gf, bf, af = pose_flip.sprite_rgba.getpixel((2, 2))
        self.assertEqual(af, 255)
        self.assertGreater(gf, 180)

    def test_pose_collector_translation_invariance_and_change_sensitivity(self) -> None:
        vram, cgram = _make_base_vram_cgram()
        _vram2, cgram_recolor = _make_base_vram_cgram(pal3_accent=(48, 224, 240))

        def _mk(sx: int, sy: int, *, hitbox: int = 0x00, tile: int = 0x20, cg: bytearray = cgram) -> scene_check.SceneDump:
            return _make_scene_dump(
                sprites=[{"slot": 0, "id": 0x1D, "x": sx, "y": sy, "hitbox": hitbox}],
                oam_entries=[
                    {"index": 2, "x": 40, "y": 100, "tile": 0x00, "name_table": 0, "palette": 0, "large": True},
                    {"index": 12, "x": sx, "y": sy, "tile": tile, "name_table": 1, "palette": 3, "large": True},
                ],
                vram=vram,
                cgram=cg,
                link_xy=(40, 100),
            )

        collector = scs.PoseCollector(0x1D)
        p0 = collector.observe(_mk(100, 100), frame_index=0)
        p1 = collector.observe(_mk(148, 124), frame_index=1)  # Pure screen translation
        assert p0 is not None and p1 is not None
        self.assertEqual(p0.pose_hash, p1.pose_hash)
        self.assertEqual(len(collector.poses), 1)
        self.assertEqual(collector.poses[0].occurrences, 2)

        # Palette-only change: oam_tile_hash stays equal, pixel_sha256 & pose_hash change.
        p_pal = collector.observe(_mk(100, 100, cg=cgram_recolor), frame_index=2)
        assert p_pal is not None
        self.assertEqual(p_pal.oam_tile_hash, p0.oam_tile_hash)
        self.assertNotEqual(p_pal.pixel_sha256, p0.pixel_sha256)
        self.assertNotEqual(p_pal.pose_hash, p0.pose_hash)

        # Hitbox-only change: oam_tile_hash and pixel_sha256 stay equal, hitbox_hash & pose_hash change.
        p_hb = collector.observe(_mk(100, 100, hitbox=0x09), frame_index=3)
        assert p_hb is not None
        self.assertEqual(p_hb.oam_tile_hash, p0.oam_tile_hash)
        self.assertEqual(p_hb.pixel_sha256, p0.pixel_sha256)
        self.assertNotEqual(p_hb.hitbox_hash, p0.hitbox_hash)
        self.assertNotEqual(p_hb.pose_hash, p0.pose_hash)
        self.assertEqual(len(collector.poses), 3)


class TestContactSheetRendering(unittest.TestCase):
    def test_render_3x_and_4x_contact_sheets_with_overlays_and_fallback_link(self) -> None:
        vram, cgram = _make_base_vram_cgram()
        dump_with_link = _make_scene_dump(
            sprites=[{"slot": 0, "id": 0x1D, "x": 120, "y": 100, "hitbox": 0x09}],
            oam_entries=[
                {"index": 2, "x": 60, "y": 100, "tile": 0x00, "name_table": 0, "palette": 0, "large": True},
                {"index": 12, "x": 120, "y": 100, "tile": 0x20, "name_table": 1, "palette": 3, "large": True},
            ],
            vram=vram,
            cgram=cgram,
            link_xy=(60, 100),
        )
        dump_no_link_harmless = _make_scene_dump(
            sprites=[{"slot": 0, "id": 0x1D, "x": 120, "y": 100, "hitbox": 0x80}],
            oam_entries=[
                {"index": 12, "x": 120, "y": 100, "tile": 0x22, "name_table": 1, "palette": 3, "large": False},
            ],
            vram=vram,
            cgram=cgram,
            link_xy=(60, 100),
        )
        p1 = scs.extract_pose_from_dump(dump_with_link, 0x1D, frame_index=0)
        p2 = scs.extract_pose_from_dump(dump_no_link_harmless, 0x1D, frame_index=10)
        assert p1 is not None and p2 is not None
        self.assertIsNone(p2.link_rgba)

        ctx = scs.SpriteContext(
            context_id="dun_rm0046_ss52_pal09",
            scope="dungeon",
            primary_location_id=0x0046,
            all_locations=[0x0046],
            phase=-1,
            spriteset=0x52,
            room_spriteset=0x12,
            palette_id=0x09,
            loaded_sheets=[0x93, 0x94, 0x95, 0x96],
        )
        meta = {"sprite_id": "0x1D", "sprite_id_int": 0x1D, "name": "Darknut", "is_custom": True}
        with tempfile.TemporaryDirectory() as tmp:
            out3 = Path(tmp) / "sheet_3x.png"
            info3 = scs.compose_sprite_contact_sheet(
                [p1, p2],
                sprite_meta=meta,
                context=ctx,
                rom_sha256="1234567890abcdef" * 4,
                out_png=out3,
                scale=3,
                columns=2,
                frames_captured=20,
            )
            self.assertTrue(out3.is_file())
            with Image.open(out3) as im3:
                self.assertEqual(im3.size, (info3["image_width"], info3["image_height"]))
                self.assertGreaterEqual(im3.width, 768)
                raw_rgb = im3.convert("RGB").tobytes()
                px = [(raw_rgb[i], raw_rgb[i + 1], raw_rgb[i + 2]) for i in range(0, len(raw_rgb), 3)]
                # Harmful coral-red hitbox outline, harmless cyan hitbox outline, and green Link hurtbox present.
                self.assertTrue(any(r > 200 and g < 100 and b < 100 for r, g, b in px))
                self.assertTrue(any(r < 110 and g > 180 and b > 200 for r, g, b in px))
                self.assertTrue(any(r < 110 and g > 190 and b < 140 for r, g, b in px))

            out4 = Path(tmp) / "sheet_4x.png"
            info4 = scs.compose_sprite_contact_sheet(
                [p1, p2],
                sprite_meta=meta,
                context=ctx,
                rom_sha256="1234567890abcdef" * 4,
                out_png=out4,
                scale=4,
                columns=2,
                frames_captured=20,
            )
            self.assertGreater(info4["image_height"], info3["image_height"])

            # Empty pose list still emits a diagnostic PNG cleanly.
            out_empty = Path(tmp) / "empty.png"
            info_empty = scs.compose_sprite_contact_sheet(
                [],
                sprite_meta=meta,
                context=ctx,
                rom_sha256="1234567890abcdef" * 4,
                out_png=out_empty,
                scale=3,
            )
            self.assertTrue(out_empty.is_file())
            self.assertEqual(info_empty["pose_count"], 0)

    def test_render_fixture_and_diagnostic_banners_with_live_wram(self) -> None:
        vram, cgram = _make_base_vram_cgram()
        dump = _make_scene_dump(
            sprites=[{"slot": 0, "id": 0x1D, "x": 120, "y": 100, "hitbox": 0x00}],
            oam_entries=[
                {"index": 2, "x": 60, "y": 100, "tile": 0x00, "name_table": 0, "palette": 0, "large": True},
                {"index": 12, "x": 120, "y": 100, "tile": 0x20, "name_table": 1, "palette": 3, "large": True},
            ],
            vram=vram,
            cgram=cgram,
            link_xy=(60, 100),
        )
        pose = scs.extract_pose_from_dump(dump, 0x1D, frame_index=0)
        assert pose is not None
        ctx = scs.make_unplaced_fallback_context(0x1D)
        live_ctx = {
            "scope": "dungeon",
            "location_id": "0x0046",
            "spriteset": "0x52",
            "loaded_sheets": ["0x93", "0x94", "0x95", "0x96"],
            "palette_bg": "0x09",
            "sprite_palettes": ["0x01", "0x02", "0x03"],
        }
        meta = {"sprite_id": "0x1D", "sprite_id_int": 0x1D, "name": "Darknut", "is_custom": True}
        with tempfile.TemporaryDirectory() as tmp:
            out_pop = Path(tmp) / "fixture.png"
            info = scs.compose_sprite_contact_sheet(
                [pose],
                sprite_meta=meta,
                context=ctx,
                rom_sha256="b" * 64,
                out_png=out_pop,
                scale=3,
                capture_mode="diagnostic_spawn",
                fixture_label="FIXTURE / not placed | DIAGNOSTIC SPAWN",
                diagnostic=True,
                live_wram_context=live_ctx,
                frames_captured=4,
            )
            banner = info["banner_title"]
            self.assertIn("FIXTURE / not placed", banner)
            self.assertIn("DIAGNOSTIC SPAWN", banner)
            self.assertIn("location unknown (not placed)", banner)
            self.assertIn("ss=unknown (live 0x52)", banner)
            self.assertIn("live:0x93/0x94/0x95/0x96", banner)
            self.assertIn("pal=unknown (live bg=0x09 spr=0x01/0x02/0x03)", banner)
            self.assertNotIn("ss=$00", banner)
            self.assertNotIn("$00/$00/$00/$00", banner)

            out_empty = Path(tmp) / "fixture_empty.png"
            info_empty = scs.compose_sprite_contact_sheet(
                [],
                sprite_meta=meta,
                context=ctx,
                rom_sha256="b" * 64,
                out_png=out_empty,
                scale=3,
                diagnostic=True,
            )
            self.assertIn("FIXTURE / not placed", info_empty["banner_title"])


class TestRomContextDiscovery(unittest.TestCase):
    def test_discovers_distinct_overworld_and_dungeon_contexts(self) -> None:
        rom = _make_synthetic_rom()

        # Sprite 0x2C: 2 OW contexts (area 0x23 pal 0x02, area 0x2A pal 0x05; child 0x24 skipped) + 1 dungeon context (room 0x005A).
        ctxs_2c = scs.discover_sprite_contexts(rom, 0x2C)
        self.assertEqual(len(ctxs_2c), 3)
        scopes = [(c.scope, c.primary_location_id, c.spriteset, c.palette_id) for c in ctxs_2c]
        self.assertIn(("overworld", 0x23, 0x06, 0x02), scopes)
        self.assertIn(("overworld", 0x2A, 0x06, 0x05), scopes)
        self.assertIn(("dungeon", 0x005A, 0x55, 0x0C), scopes)
        ow23 = next(c for c in ctxs_2c if c.scope == "overworld" and c.primary_location_id == 0x23)
        self.assertEqual(ow23.via_rooms, [0x00FE])
        self.assertEqual(ow23.loaded_sheets, [0x83, 0x84, 0x00, 0x85])
        self.assertEqual(ow23.all_locations, [0x23])  # child quadrant 0x24 excluded

        # Sprite 0x11: room 0x0046 (sub 0x03; overlord & BigKey marker skipped) + room 0x005A (sub 0x00).
        ctxs_11 = scs.discover_sprite_contexts(rom, 0x11)
        self.assertEqual(len(ctxs_11), 2)
        rm46 = next(c for c in ctxs_11 if c.primary_location_id == 0x0046)
        self.assertEqual(rm46.subtypes, [0x03])
        self.assertEqual(rm46.entrance_ids, [0x12])
        self.assertEqual(rm46.loaded_sheets, [0x93, 0x94, 0x95, 0x96])
        self.assertEqual(len(rm46.placements), 1)

        # Subtype filter narrows 0x11 to room 0x0046 only.
        ctxs_11_sub3 = scs.discover_sprite_contexts(rom, 0x11, subtype_filter=0x03)
        self.assertEqual([c.primary_location_id for c in ctxs_11_sub3], [0x0046])

        # Explicit --room with no static placements synthesizes an unplaced context.
        unplaced = scs.discover_sprite_contexts(rom, 0x1D, room_filter=0x0070)
        self.assertEqual(len(unplaced), 1)
        self.assertFalse(unplaced[0].placed)
        self.assertEqual(unplaced[0].palette_id, 0x07)
        self.assertEqual(unplaced[0].spriteset, 0x52)

    def test_unplaced_fallback_and_oob_filters_emit_unknown_never_zero(self) -> None:
        fb = scs.make_unplaced_fallback_context(0x1D, subtype_filter=0x02)
        self.assertEqual(fb.context_id, "unplaced_spr1d_unknown")
        self.assertNotIn("a23", fb.context_id)
        self.assertEqual(fb.scope, "unknown")
        self.assertIsNone(fb.primary_location_id)
        self.assertIsNone(fb.spriteset)
        self.assertIsNone(fb.palette_id)
        self.assertIsNone(fb.loaded_sheets)
        self.assertFalse(fb.placed)
        self.assertEqual(fb.fallback_reason, "no_static_placement")
        fb_dict = fb.to_dict()
        self.assertEqual(fb_dict["primary_location_id"], "unknown")
        self.assertEqual(fb_dict["spriteset"], "unknown")
        self.assertEqual(fb_dict["palette_id"], "unknown")
        self.assertEqual(fb_dict["loaded_sheets"], "unknown")
        self.assertFalse(fb_dict["placed"])

        rom = _make_synthetic_rom()
        # Out-of-range dungeon room ID (> layout.count) emits unknown static metadata, never 0.
        oob_room = scs.discover_sprite_contexts(rom, 0x1D, room_filter=0x0240)
        self.assertEqual(len(oob_room), 1)
        self.assertFalse(oob_room[0].placed)
        self.assertIsNone(oob_room[0].spriteset)
        self.assertIsNone(oob_room[0].palette_id)
        self.assertIsNone(oob_room[0].loaded_sheets)
        self.assertEqual(oob_room[0].fallback_reason, "room_header_unavailable")
        self.assertEqual(oob_room[0].to_dict()["spriteset"], "unknown")

        # Out-of-range OW area (>= legacy capacity 0xA0) emits unknown static metadata, never 0.
        oob_area = scs.discover_sprite_contexts(rom, 0x1D, area_filter=0xA5)
        self.assertEqual(len(oob_area), 1)
        self.assertFalse(oob_area[0].placed)
        self.assertIsNone(oob_area[0].spriteset)
        self.assertIsNone(oob_area[0].palette_id)
        self.assertIsNone(oob_area[0].loaded_sheets)
        self.assertEqual(oob_area[0].fallback_reason, "area_out_of_range")
        self.assertEqual(oob_area[0].to_dict()["loaded_sheets"], "unknown")


class TestManifestAndDiff(unittest.TestCase):
    def _mk_manifest(self, rom_sha: str, contexts: list[dict[str, Any]]) -> dict[str, Any]:
        return scs.build_manifest(
            rom_path="/tmp/fake.sfc",
            rom_sha256=rom_sha,
            sprite_meta={"sprite_id": "0x1D", "sprite_id_int": 0x1D, "name": "Darknut", "is_custom": True},
            contexts=contexts,
            scale=4,
            frames_requested=120,
            stride=1,
            subtype_filter=None,
            show_hitbox=True,
            show_link=True,
        )

    def test_diff_classifies_unchanged_recolored_hitbox_added_removed(self) -> None:
        pose_same = {
            "pose_hash": "pose_same",
            "oam_tile_hash": "oam_1",
            "pixel_sha256": "px_1",
            "hitbox_hash": "hb_1",
            "hitbox": {"index": 0},
        }
        pose_recolor_before = {
            "pose_hash": "pose_rc_old",
            "oam_tile_hash": "oam_2",
            "pixel_sha256": "px_2_old",
            "hitbox_hash": "hb_2",
            "hitbox": {"index": 2},
        }
        pose_recolor_after = {
            "pose_hash": "pose_rc_new",
            "oam_tile_hash": "oam_2",
            "pixel_sha256": "px_2_new",
            "hitbox_hash": "hb_2",
            "hitbox": {"index": 2},
        }
        pose_hb_before = {
            "pose_hash": "pose_hb_old",
            "oam_tile_hash": "oam_3",
            "pixel_sha256": "px_3",
            "hitbox_hash": "hb_3_old",
            "hitbox": {"index": 0},
        }
        pose_hb_after = {
            "pose_hash": "pose_hb_new",
            "oam_tile_hash": "oam_3",
            "pixel_sha256": "px_3",
            "hitbox_hash": "hb_3_new",
            "hitbox": {"index": 9},
        }
        pose_removed = {
            "pose_hash": "pose_gone",
            "oam_tile_hash": "oam_4",
            "pixel_sha256": "px_4",
            "hitbox_hash": "hb_4",
            "hitbox": {"index": 0},
        }
        pose_added = {
            "pose_hash": "pose_new",
            "oam_tile_hash": "oam_5",
            "pixel_sha256": "px_5",
            "hitbox_hash": "hb_5",
            "hitbox": {"index": 0},
        }

        m_before = self._mk_manifest(
            "a" * 64,
            [
                {
                    "context_id": "ctx_a",
                    "cgram_obj_sha256": "cg_old",
                    "diagnostic": False,
                    "baseline_eligible": True,
                    "poses": [pose_same, pose_recolor_before, pose_hb_before, pose_removed],
                },
                {
                    "context_id": "ctx_removed",
                    "cgram_obj_sha256": "cg_r",
                    "diagnostic": False,
                    "baseline_eligible": True,
                    "poses": [],
                },
            ],
        )
        m_same = self._mk_manifest("b" * 64, list(m_before["contexts"]))
        diff_same = scs.diff_manifests(m_before, m_same)
        self.assertFalse(diff_same["has_changes"])
        self.assertTrue(diff_same["before_baseline_eligible"])
        self.assertIsNone(diff_same["baseline_warning"])

        m_after = self._mk_manifest(
            "c" * 64,
            [
                {
                    "context_id": "ctx_a",
                    "cgram_obj_sha256": "cg_new",
                    "diagnostic": False,
                    "baseline_eligible": True,
                    "poses": [pose_same, pose_recolor_after, pose_hb_after, pose_added],
                },
                {
                    "context_id": "ctx_added",
                    "cgram_obj_sha256": "cg_a",
                    "diagnostic": False,
                    "baseline_eligible": True,
                    "poses": [],
                },
            ],
        )
        diff = scs.diff_manifests(m_before, m_after)
        self.assertTrue(diff["has_changes"])
        self.assertEqual(diff["added_contexts"], ["ctx_added"])
        self.assertEqual(diff["removed_contexts"], ["ctx_removed"])
        ctx_diff = diff["contexts"][0]
        self.assertEqual(ctx_diff["unchanged_pose_count"], 1)
        self.assertEqual(len(ctx_diff["recolored_poses"]), 1)
        self.assertEqual(len(ctx_diff["hitbox_changed_poses"]), 1)
        self.assertEqual(ctx_diff["added_poses"], ["pose_new"])
        self.assertEqual(ctx_diff["removed_poses"], ["pose_gone"])
        self.assertTrue(ctx_diff["cgram_obj_changed"])
        md = scs.format_diff_markdown(diff)
        self.assertIn("CHANGED", md)
        self.assertIn("ctx_a", md)

        # CLI --diff --fail-on-diff returns 0 when unchanged and 1 when changed.
        with tempfile.TemporaryDirectory() as tmp:
            p_before = Path(tmp) / "before.json"
            p_same = Path(tmp) / "same.json"
            p_after = Path(tmp) / "after.json"
            p_out = Path(tmp) / "diff.json"
            p_before.write_text(json.dumps(m_before), encoding="utf-8")
            p_same.write_text(json.dumps(m_same), encoding="utf-8")
            p_after.write_text(json.dumps(m_after), encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                rc_same = scs.main(["--diff", str(p_before), str(p_same), "--fail-on-diff"])
                rc_diff = scs.main(["--diff", str(p_before), str(p_after), "--fail-on-diff", "--out-json", str(p_out)])
            self.assertEqual(rc_same, 0)
            self.assertEqual(rc_diff, 1)
            self.assertTrue(p_out.is_file())
            self.assertTrue(json.loads(p_out.read_text(encoding="utf-8"))["has_changes"])

    def test_manifest_propagates_oam_attribution_diagnostic_and_baseline_eligibility(self) -> None:
        earned = self._mk_manifest(
            "a" * 64,
            [{"context_id": "ctx_earned", "diagnostic": False, "baseline_eligible": True, "poses": []}],
        )
        diag = self._mk_manifest(
            "b" * 64,
            [{"context_id": "ctx_diag", "diagnostic": True, "baseline_eligible": False, "poses": []}],
        )
        self.assertEqual(earned["oam_attribution"], "proximity_connected_component")
        self.assertFalse(earned["diagnostic"])
        self.assertTrue(earned["baseline_eligible"])
        self.assertTrue(diag["diagnostic"])
        self.assertFalse(diag["baseline_eligible"])
        diff = scs.diff_manifests(earned, diag)
        self.assertTrue(diff["before_baseline_eligible"])
        self.assertFalse(diff["after_baseline_eligible"])

    def test_diff_warns_and_fail_on_diff_exits_2_on_ineligible_before_baseline(self) -> None:
        diag_before = self._mk_manifest(
            "a" * 64,
            [{"context_id": "ctx_a", "diagnostic": True, "baseline_eligible": False, "poses": []}],
        )
        earned_after = self._mk_manifest(
            "b" * 64,
            [{"context_id": "ctx_a", "diagnostic": False, "baseline_eligible": True, "poses": []}],
        )
        diff = scs.diff_manifests(diag_before, earned_after)
        self.assertFalse(diff["before_baseline_eligible"])
        self.assertTrue(diff["after_baseline_eligible"])
        self.assertIsNotNone(diff["baseline_warning"])
        md = scs.format_diff_markdown(diff)
        self.assertIn("WARNING:", md)

        with tempfile.TemporaryDirectory() as tmp:
            p_diag = Path(tmp) / "diag_before.json"
            p_earned = Path(tmp) / "earned.json"
            p_diag.write_text(json.dumps(diag_before), encoding="utf-8")
            p_earned.write_text(json.dumps(earned_after), encoding="utf-8")

            # --diff without --fail-on-diff warns on stderr and returns 0.
            err_warn = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err_warn):
                rc_warn = scs.main(["--diff", str(p_diag), str(p_earned)])
            self.assertEqual(rc_warn, 0)
            self.assertIn("WARNING:", err_warn.getvalue())

            # --diff --fail-on-diff against ineligible before exits 2 even when poses are identical.
            err_refuse = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err_refuse):
                rc_refuse_same = scs.main(["--diff", str(p_diag), str(p_diag), "--fail-on-diff"])
                rc_refuse_diff = scs.main(["--diff", str(p_diag), str(p_earned), "--fail-on-diff"])
            self.assertEqual(rc_refuse_same, 2)
            self.assertEqual(rc_refuse_diff, 2)
            self.assertIn("WARNING:", err_refuse.getvalue())

            # Control: --diff --fail-on-diff against eligible before exits 0 with no warning.
            err_ok = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err_ok):
                rc_ok = scs.main(["--diff", str(p_earned), str(p_earned), "--fail-on-diff"])
            self.assertEqual(rc_ok, 0)
            self.assertEqual(err_ok.getvalue(), "")

            # --diff-against --fail-on-diff via main() also warns and exits 2 on ineligible before,
            # and exits 0 with no warning on an earned baseline control.
            rom = _make_synthetic_rom()
            rom_path = Path(tmp) / "synthetic.sfc"
            rom_path.write_bytes(rom)
            tape_path = Path(tmp) / "route.json"
            tape_path.write_text(json.dumps([["Right", 4]]), encoding="utf-8")
            vram, cgram = _make_base_vram_cgram()
            d0 = _make_scene_dump(
                sprites=[{"slot": 0, "id": 0x11, "subtype": 0x03, "x": 100, "y": 100, "hitbox": 0x00}],
                oam_entries=[
                    {"index": 2, "x": 50, "y": 100, "tile": 0x00, "name_table": 0, "palette": 0, "large": True},
                    {"index": 12, "x": 100, "y": 100, "tile": 0x20, "name_table": 1, "palette": 3, "large": True},
                ],
                vram=vram,
                cgram=cgram,
                link_xy=(50, 100),
                indoors=True,
                room_id=0x0046,
            )
            fake_mod = types.SimpleNamespace(LakeSnesRuntime=lambda _rb: _FakeRuntime([d0], rom))
            with mock.patch.dict(sys.modules, {"lakesnes_gauntlet": fake_mod}):
                base_dir = Path(tmp) / "earned_base"
                base_manifest = scs.run_capture(
                    sprite_id=0x11,
                    out_dir=base_dir,
                    rom_path=rom_path,
                    room_filter=0x0046,
                    frames=2,
                    stride=2,
                    scale=3,
                    tape_path=tape_path,
                    cold_boot=True,
                )
                self.assertTrue(base_manifest["baseline_eligible"])

                err_da_refuse = io.StringIO()
                with redirect_stdout(io.StringIO()), redirect_stderr(err_da_refuse):
                    rc_da_refuse = scs.main([
                        "--sprite", "0x11",
                        "--room", "0x0046",
                        "--rom", str(rom_path),
                        "--cold-boot",
                        "--tape", str(tape_path),
                        "--frames", "2",
                        "--stride", "2",
                        "--scale", "3",
                        "--out", str(Path(tmp) / "da_refuse"),
                        "--diff-against", str(p_diag),
                        "--fail-on-diff",
                    ])
                self.assertEqual(rc_da_refuse, 2)
                self.assertIn("WARNING:", err_da_refuse.getvalue())

                err_da_ok = io.StringIO()
                with redirect_stdout(io.StringIO()), redirect_stderr(err_da_ok):
                    rc_da_ok = scs.main([
                        "--sprite", "0x11",
                        "--room", "0x0046",
                        "--rom", str(rom_path),
                        "--cold-boot",
                        "--tape", str(tape_path),
                        "--frames", "2",
                        "--stride", "2",
                        "--scale", "3",
                        "--out", str(Path(tmp) / "da_ok"),
                        "--diff-against", str(base_dir / "manifest.json"),
                        "--fail-on-diff",
                    ])
                self.assertEqual(rc_da_ok, 0)
                self.assertEqual(err_da_ok.getvalue(), "")


class _FakeRuntime:
    """Minimal LakeSnesRuntime double feeding deterministic synthetic SceneDumps."""

    def __init__(
        self,
        dumps: list[scene_check.SceneDump],
        rom_bytes: bytes,
        *,
        load_sram_ok: bool = True,
    ) -> None:
        self._dumps = dumps
        self.rom_bytes = rom_bytes
        self.rom_sha256 = hashlib.sha256(rom_bytes).hexdigest()
        self.cursor = 0
        self.steps: list[tuple[int, str]] = []
        self.writes: list[tuple[int, int]] = []
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.sram_loads: list[bytes] = []
        self.load_sram_ok = bool(load_sram_ok)

    def __enter__(self) -> _FakeRuntime:
        return self

    def __exit__(self, *_exc: Any) -> None:
        return None

    def _current(self) -> scene_check.SceneDump:
        return self._dumps[min(self.cursor, len(self._dumps) - 1)]

    def step(self, frames: int, button: str = "") -> dict[str, Any]:
        self.steps.append((frames, button))
        self.cursor += 1
        return {}

    def u8(self, addr: int) -> int:
        return self._current().wram[addr & 0x1FFF]

    def u16(self, addr: int) -> int:
        return self.u8(addr) | (self.u8(addr + 1) << 8)

    def w8(self, addr: int, val: int) -> None:
        self.writes.append((addr, val & 0xFF))

    def boot_to_playable(self, *, use_cache: bool = True, seed_sram: bool = True) -> None:
        self.calls.append(("boot_to_playable", {"use_cache": use_cache, "seed_sram": seed_sram}))

    def enter_entrance(self, entrance_id: int, *, expected_room: int | None = None) -> None:
        self.calls.append(("enter_entrance", {"entrance_id": entrance_id, "expected_room": expected_room}))

    def load_overworld(self, via_room: int, *, expected_area: int | None = None) -> None:
        self.calls.append(("load_overworld", {"via_room": via_room, "expected_area": expected_area}))

    def load_sram(self, blob: bytes) -> bool:
        self.sram_loads.append(bytes(blob))
        self.calls.append(("load_sram", {"size": len(blob)}))
        return self.load_sram_ok

    def load_state(self, blob: bytes, *, state_path: Path | None = None) -> None:
        self.calls.append(("load_state", {"size": len(blob), "state_path": str(state_path) if state_path else None}))

    def apply_writes(self, writes: list[dict[str, Any]]) -> None:
        self.calls.append(("apply_writes", {"count": len(writes)}))
        self.writes.extend((int(w["addr"]), int(w["value"]) & 0xFF) for w in writes)

    def scene_dump(self) -> dict[str, Any]:
        d = self._current()
        return {
            "rgba": d.rgba,
            "vram": d.vram,
            "cgram": d.cgram,
            "oam": d.oam,
            "wram": d.wram,
            "save": d.save,
            "ppu": dict(d.ppu),
        }


class TestRuntimeCaptureLoopFake(unittest.TestCase):
    def test_capture_context_with_fake_runtime_writes_sheet_and_poses(self) -> None:
        vram, cgram = _make_base_vram_cgram()
        d0 = _make_scene_dump(
            sprites=[{"slot": 0, "id": 0x1D, "x": 100, "y": 100, "hitbox": 0x00, "action": 0}],
            oam_entries=[
                {"index": 2, "x": 50, "y": 100, "tile": 0x00, "name_table": 0, "palette": 0, "large": True},
                {"index": 12, "x": 100, "y": 100, "tile": 0x20, "name_table": 1, "palette": 3, "large": True},
            ],
            vram=vram,
            cgram=cgram,
            link_xy=(50, 100),
        )
        d1 = _make_scene_dump(
            sprites=[{"slot": 0, "id": 0x1D, "x": 112, "y": 100, "hitbox": 0x00, "action": 1}],
            oam_entries=[
                {"index": 2, "x": 50, "y": 100, "tile": 0x00, "name_table": 0, "palette": 0, "large": True},
                {"index": 12, "x": 112, "y": 100, "tile": 0x22, "name_table": 1, "palette": 3, "large": False},
            ],
            vram=vram,
            cgram=cgram,
            link_xy=(50, 100),
        )
        d2 = _make_scene_dump(
            sprites=[{"slot": 0, "id": 0x1D, "x": 132, "y": 116, "hitbox": 0x00, "action": 0}],
            oam_entries=[
                {"index": 2, "x": 50, "y": 100, "tile": 0x00, "name_table": 0, "palette": 0, "large": True},
                {"index": 12, "x": 132, "y": 116, "tile": 0x20, "name_table": 1, "palette": 3, "large": True},
            ],
            vram=vram,
            cgram=cgram,
            link_xy=(50, 100),
        )
        rt = _FakeRuntime([d0, d1, d2], b"\x00" * 64)
        ctx = scs.SpriteContext(
            context_id="dun_rm0046_ss52_pal09",
            scope="dungeon",
            primary_location_id=0x0046,
            all_locations=[0x0046],
            phase=-1,
            spriteset=0x52,
            room_spriteset=0x12,
            palette_id=0x09,
            loaded_sheets=[0x93, 0x94, 0x95, 0x96],
        )
        meta = {"sprite_id": "0x1D", "sprite_id_int": 0x1D, "name": "Darknut", "is_custom": True}
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "capture"
            entry = scs.capture_context_with_runtime(
                rt,
                rt.rom_bytes,
                ctx,
                meta,
                out_dir,
                frames=4,
                stride=2,
                scale=3,
                save_poses=True,
                prepare=False,
            )
            sched = scs.build_stimulus_schedule(4, stride=2)
            self.assertEqual(sum(n for _, n in sched), 4)
            self.assertTrue(all(1 <= n <= 2 for _, n in sched))
            self.assertEqual(entry["unique_pose_count"], 2)
            self.assertEqual(entry["frames_captured"], 1 + len(sched))
            self.assertEqual(len(rt.steps), len(sched))
            self.assertEqual(entry["oam_attribution"], "proximity_connected_component")
            self.assertEqual(entry["capture_mode"], "visit")
            self.assertEqual(rt.writes, [])
            sheet_path = Path(entry["sheet_png"])
            self.assertTrue(sheet_path.is_file())
            pose_pngs = list((out_dir / ctx.context_id / "poses").glob("pose_*.png"))
            self.assertEqual(len(pose_pngs), 2)

    def test_unplaced_fallback_capture_reads_live_wram_and_stamps_fixture_banner(self) -> None:
        vram, cgram = _make_base_vram_cgram()
        rom = _make_synthetic_rom()
        d0 = _make_scene_dump(
            sprites=[{"slot": 0, "id": 0x1D, "x": 100, "y": 100, "hitbox": 0x00}],
            oam_entries=[
                {"index": 2, "x": 50, "y": 100, "tile": 0x00, "name_table": 0, "palette": 0, "large": True},
                {"index": 12, "x": 100, "y": 100, "tile": 0x20, "name_table": 1, "palette": 3, "large": True},
            ],
            vram=vram,
            cgram=cgram,
            link_xy=(50, 100),
            indoors=True,
            room_id=0x0046,
            spriteset=0x52,
            pal_bg=0x09,
            pal_spr=(0x01, 0x02, 0x03),
        )
        rt = _FakeRuntime([d0], rom)
        ctx = scs.make_unplaced_fallback_context(0x1D)
        meta = {"sprite_id": "0x1D", "sprite_id_int": 0x1D, "name": "Darknut", "is_custom": True}
        with tempfile.TemporaryDirectory() as tmp:
            entry = scs.capture_context_with_runtime(
                rt,
                rom,
                ctx,
                meta,
                Path(tmp) / "unplaced",
                frames=2,
                stride=2,
                scale=3,
                mode="spawn",
                prepare=False,
            )
            self.assertEqual(entry["location_id"], "unknown")
            self.assertEqual(entry["spriteset"], "unknown")
            self.assertEqual(entry["palette_id"], "unknown")
            self.assertEqual(entry["loaded_sheets"], "unknown")
            self.assertEqual(entry["live_wram_context"]["spriteset"], "0x52")
            self.assertEqual(entry["live_wram_context"]["loaded_sheets"], ["0x93", "0x94", "0x95", "0x96"])
            self.assertEqual(entry["live_wram_context"]["palette_bg"], "0x09")
            self.assertEqual(entry["live_wram_context"]["sprite_palettes"], ["0x01", "0x02", "0x03"])
            self.assertIn("FIXTURE / not placed", entry["fixture_label"])
            self.assertIn("DIAGNOSTIC SPAWN", entry["fixture_label"])
            self.assertIn("FIXTURE / not placed", entry["sheet_banner"])
            self.assertIn("DIAGNOSTIC SPAWN", entry["sheet_banner"])
            self.assertTrue(entry["diagnostic"])
            self.assertFalse(entry["baseline_eligible"])
            self.assertEqual(entry["oam_attribution"], "proximity_connected_component")

    def test_prepare_visit_mode_observes_only_without_spawning(self) -> None:
        vram, cgram = _make_base_vram_cgram()
        rom = _make_synthetic_rom()
        d0 = _make_scene_dump(sprites=[], oam_entries=[], vram=vram, cgram=cgram)
        rt = _FakeRuntime([d0], rom)
        ctx = scs.discover_sprite_contexts(rom, 0x11, room_filter=0x0046)[0]
        prep = scs._prepare_runtime_context(
            rt,
            rom,
            ctx,
            0x11,
            mode="visit",
            subtype=0x03,
            subtype_filter=0x03,
            state_path=None,
            sram_path=None,
            tape=None,
            profile=None,
            entrance_override=None,
            exit_room_override=None,
        )
        self.assertEqual(prep.effective_mode, "visit")
        self.assertEqual(prep.evidence_class, "diagnostic_debug_load")
        self.assertTrue(prep.diagnostic)
        self.assertFalse(prep.baseline_eligible)
        self.assertEqual(rt.writes, [])
        self.assertEqual([c[0] for c in rt.calls], ["boot_to_playable", "enter_entrance"])
        self.assertEqual(rt.calls[1][1]["entrance_id"], 0x12)

    def test_prepare_spawn_mode_marks_diagnostic_spawn_and_excludes_baseline(self) -> None:
        vram, cgram = _make_base_vram_cgram()
        rom = _make_synthetic_rom()
        d0 = _make_scene_dump(sprites=[], oam_entries=[], vram=vram, cgram=cgram)
        rt = _FakeRuntime([d0], rom)
        ctx = scs.discover_sprite_contexts(rom, 0x11, room_filter=0x0046)[0]
        prep = scs._prepare_runtime_context(
            rt,
            rom,
            ctx,
            0x11,
            mode="spawn",
            subtype=0x03,
            subtype_filter=0x03,
            state_path=None,
            sram_path=None,
            tape=None,
            profile=None,
            entrance_override=None,
            exit_room_override=None,
        )
        self.assertEqual(prep.effective_mode, "diagnostic_spawn")
        self.assertEqual(prep.evidence_class, "diagnostic_spawn")
        self.assertTrue(prep.diagnostic)
        self.assertFalse(prep.baseline_eligible)
        self.assertIn("DIAGNOSTIC SPAWN", prep.fixture_label)
        self.assertTrue(any(addr == 0x7E0000 + scs.SPR_ID and val == 0x11 for addr, val in rt.writes))

    def test_prepare_dungeon_without_entrance_raises_no_silent_ent01_fallback(self) -> None:
        vram, cgram = _make_base_vram_cgram()
        rom = _make_synthetic_rom()
        d0 = _make_scene_dump(sprites=[], oam_entries=[], vram=vram, cgram=cgram)
        # Room 0x0070 has no ROM entrance pointing to it in _make_synthetic_rom().
        ctx = scs.discover_sprite_contexts(rom, 0x1D, room_filter=0x0070)[0]
        self.assertEqual(ctx.entrance_ids, [])
        for mode in ("visit", "spawn"):
            rt = _FakeRuntime([d0], rom)
            with self.assertRaises(RuntimeError) as exc:
                scs._prepare_runtime_context(
                    rt,
                    rom,
                    ctx,
                    0x1D,
                    mode=mode,
                    subtype=0,
                    subtype_filter=None,
                    state_path=None,
                    sram_path=None,
                    tape=None,
                    profile=None,
                    entrance_override=None,
                    exit_room_override=None,
                )
            self.assertIn("no direct ROM entrance", str(exc.exception))
            self.assertFalse(any(name == "enter_entrance" for name, _ in rt.calls))

    def test_prepare_overworld_without_exit_raises_no_silent_a23_fallback(self) -> None:
        vram, cgram = _make_base_vram_cgram()
        rom = _make_synthetic_rom()
        d0 = _make_scene_dump(sprites=[], oam_entries=[], vram=vram, cgram=cgram)
        # Area 0x10 has no ROM exit pointing to it in _make_synthetic_rom().
        ctx = scs.discover_sprite_contexts(rom, 0x1D, area_filter=0x10)[0]
        self.assertEqual(ctx.via_rooms, [])
        for mode in ("visit", "spawn"):
            rt = _FakeRuntime([d0], rom)
            with self.assertRaises(RuntimeError) as exc:
                scs._prepare_runtime_context(
                    rt,
                    rom,
                    ctx,
                    0x1D,
                    mode=mode,
                    subtype=0,
                    subtype_filter=None,
                    state_path=None,
                    sram_path=None,
                    tape=None,
                    profile=None,
                    entrance_override=None,
                    exit_room_override=None,
                )
            self.assertIn("no direct ROM exit", str(exc.exception))
            self.assertFalse(any(name == "load_overworld" for name, _ in rt.calls))

    def test_prepare_cold_boot_is_earned_play_and_sram_preserves_battery(self) -> None:
        vram, cgram = _make_base_vram_cgram()
        rom = _make_synthetic_rom()
        d0 = _make_scene_dump(sprites=[], oam_entries=[], vram=vram, cgram=cgram)
        ctx = scs.discover_sprite_contexts(rom, 0x11, room_filter=0x0046)[0]

        rt_cold = _FakeRuntime([d0], rom)
        prep_cold = scs._prepare_runtime_context(
            rt_cold,
            rom,
            ctx,
            0x11,
            mode="visit",
            subtype=0x03,
            subtype_filter=0x03,
            state_path=None,
            sram_path=None,
            tape=[("Right", 8)],
            profile=None,
            entrance_override=None,
            exit_room_override=None,
            cold_boot=True,
        )
        self.assertEqual(prep_cold.effective_mode, "visit")
        self.assertEqual(prep_cold.evidence_class, "earned_play")
        self.assertFalse(prep_cold.diagnostic)
        self.assertTrue(prep_cold.baseline_eligible)
        self.assertEqual(rt_cold.writes, [])
        self.assertEqual(
            rt_cold.calls,
            [
                ("load_sram", {"size": scs.BLANK_SRAM_SIZE}),
                ("boot_to_playable", {"use_cache": False, "seed_sram": False}),
            ],
        )
        self.assertEqual(rt_cold.sram_loads, [bytes(scs.BLANK_SRAM_SIZE)])
        self.assertEqual(rt_cold.steps, [(8, "Right")])

        with tempfile.TemporaryDirectory() as tmp:
            sram_file = Path(tmp) / "test.srm"
            sram_file.write_bytes(b"\x00" * 0x2000)
            rt_sram = _FakeRuntime([d0], rom)
            prep_sram = scs._prepare_runtime_context(
                rt_sram,
                rom,
                ctx,
                0x11,
                mode="visit",
                subtype=0x03,
                subtype_filter=0x03,
                state_path=None,
                sram_path=sram_file,
                tape=None,
                profile=None,
                entrance_override=None,
                exit_room_override=None,
            )
            self.assertEqual(prep_sram.evidence_class, "diagnostic_sram")
            self.assertTrue(prep_sram.diagnostic)
            self.assertFalse(prep_sram.baseline_eligible)
            self.assertEqual(
                rt_sram.calls,
                [
                    ("load_sram", {"size": 0x2000}),
                    ("boot_to_playable", {"use_cache": False, "seed_sram": False}),
                ],
            )

    def test_cold_boot_requires_nonempty_tape_and_placed_context(self) -> None:
        vram, cgram = _make_base_vram_cgram()
        rom = _make_synthetic_rom()
        d0 = _make_scene_dump(sprites=[], oam_entries=[], vram=vram, cgram=cgram)
        placed_ctx = scs.discover_sprite_contexts(rom, 0x11, room_filter=0x0046)[0]
        unplaced_ctx = scs.discover_sprite_contexts(rom, 0x1D, room_filter=0x0070)[0]
        self.assertTrue(placed_ctx.placed)
        self.assertFalse(unplaced_ctx.placed)

        # Missing or empty/zero-frame tape on cold boot must NOT be earned_play.
        for empty_tape in (None, [], [("", 0)]):
            rt = _FakeRuntime([d0], rom)
            prep = scs._prepare_runtime_context(
                rt,
                rom,
                placed_ctx,
                0x11,
                mode="visit",
                subtype=0x03,
                subtype_filter=0x03,
                state_path=None,
                sram_path=None,
                tape=empty_tape,
                profile=None,
                entrance_override=None,
                exit_room_override=None,
                cold_boot=True,
            )
            self.assertEqual(prep.evidence_class, "diagnostic_cold_boot_no_tape")
            self.assertTrue(prep.diagnostic)
            self.assertFalse(prep.baseline_eligible)
            self.assertIn("DIAGNOSTIC (cold_boot_no_tape)", prep.fixture_label)
            self.assertEqual(rt.sram_loads, [bytes(scs.BLANK_SRAM_SIZE)])
            self.assertEqual(rt.steps, [])

        # Non-empty tape on unplaced context must still be diagnostic_unplaced.
        rt_unplaced = _FakeRuntime([d0], rom)
        prep_unplaced = scs._prepare_runtime_context(
            rt_unplaced,
            rom,
            unplaced_ctx,
            0x1D,
            mode="visit",
            subtype=0,
            subtype_filter=None,
            state_path=None,
            sram_path=None,
            tape=[("Right", 8)],
            profile=None,
            entrance_override=None,
            exit_room_override=None,
            cold_boot=True,
        )
        self.assertEqual(prep_unplaced.evidence_class, "diagnostic_unplaced")
        self.assertTrue(prep_unplaced.diagnostic)
        self.assertFalse(prep_unplaced.baseline_eligible)
        self.assertIn("FIXTURE / not placed", prep_unplaced.fixture_label)

        # Control: non-empty tape + placed context is earned_play.
        rt_ok = _FakeRuntime([d0], rom)
        prep_ok = scs._prepare_runtime_context(
            rt_ok,
            rom,
            placed_ctx,
            0x11,
            mode="visit",
            subtype=0x03,
            subtype_filter=0x03,
            state_path=None,
            sram_path=None,
            tape=[("Right", 8)],
            profile=None,
            entrance_override=None,
            exit_room_override=None,
            cold_boot=True,
        )
        self.assertEqual(prep_ok.evidence_class, "earned_play")
        self.assertFalse(prep_ok.diagnostic)
        self.assertTrue(prep_ok.baseline_eligible)
        self.assertEqual(prep_ok.fixture_label, "")

    def test_cold_boot_live_wram_location_mismatch_downgrades_to_diagnostic(self) -> None:
        vram, cgram = _make_base_vram_cgram()
        rom = _make_synthetic_rom()
        ctx = scs.discover_sprite_contexts(rom, 0x11, room_filter=0x0046)[0]
        meta = {"sprite_id": "0x11", "sprite_id_int": 0x11, "name": "Hinox / Keese", "is_custom": False}

        def _dump(*, indoors: bool, room_id: int = 0x0046, area_id: int = 0x23) -> scene_check.SceneDump:
            return _make_scene_dump(
                sprites=[{"slot": 0, "id": 0x11, "subtype": 0x03, "x": 100, "y": 100, "hitbox": 0x00}],
                oam_entries=[
                    {"index": 2, "x": 50, "y": 100, "tile": 0x00, "name_table": 0, "palette": 0, "large": True},
                    {"index": 12, "x": 100, "y": 100, "tile": 0x20, "name_table": 1, "palette": 3, "large": True},
                ],
                vram=vram,
                cgram=cgram,
                link_xy=(50, 100),
                indoors=indoors,
                room_id=room_id,
                area_id=area_id,
            )

        with tempfile.TemporaryDirectory() as tmp:
            # Failing example 1: Link still in Link's House ($0104) instead of target room ($0046).
            rt_wrong_room = _FakeRuntime([_dump(indoors=True, room_id=0x0104)], rom)
            entry_wrong_room = scs.capture_context_with_runtime(
                rt_wrong_room,
                rom,
                ctx,
                meta,
                Path(tmp) / "wrong_room",
                frames=2,
                stride=2,
                scale=3,
                tape=[("Right", 4)],
                cold_boot=True,
            )
            self.assertEqual(entry_wrong_room["evidence_class"], "diagnostic_route_mismatch")
            self.assertTrue(entry_wrong_room["diagnostic"])
            self.assertFalse(entry_wrong_room["baseline_eligible"])
            self.assertIn("DIAGNOSTIC (route_mismatch)", entry_wrong_room["fixture_label"])
            self.assertIn("DIAGNOSTIC (route_mismatch)", entry_wrong_room["sheet_banner"])
            self.assertIn("route_mismatch(", entry_wrong_room["provenance"])

            # Failing example 2: Scope mismatch (overworld area 0x46 vs dungeon room 0x0046).
            rt_wrong_scope = _FakeRuntime([_dump(indoors=False, area_id=0x46)], rom)
            entry_wrong_scope = scs.capture_context_with_runtime(
                rt_wrong_scope,
                rom,
                ctx,
                meta,
                Path(tmp) / "wrong_scope",
                frames=2,
                stride=2,
                scale=3,
                tape=[("Right", 4)],
                cold_boot=True,
            )
            self.assertEqual(entry_wrong_scope["evidence_class"], "diagnostic_route_mismatch")
            self.assertTrue(entry_wrong_scope["diagnostic"])
            self.assertFalse(entry_wrong_scope["baseline_eligible"])
            self.assertIn("DIAGNOSTIC (route_mismatch)", entry_wrong_scope["sheet_banner"])

            # Control: Live WRAM matches dungeon room 0x0046 -> stays earned_play.
            rt_match = _FakeRuntime([_dump(indoors=True, room_id=0x0046)], rom)
            entry_match = scs.capture_context_with_runtime(
                rt_match,
                rom,
                ctx,
                meta,
                Path(tmp) / "match",
                frames=2,
                stride=2,
                scale=3,
                tape=[("Right", 4)],
                cold_boot=True,
            )
            self.assertEqual(entry_match["evidence_class"], "earned_play")
            self.assertFalse(entry_match["diagnostic"])
            self.assertTrue(entry_match["baseline_eligible"])
            self.assertIsNone(entry_match["fixture_label"])
            self.assertNotIn("DIAGNOSTIC", entry_match["sheet_banner"])

    def test_run_capture_cold_boot_refuses_multi_context_and_loads_blank_sram(self) -> None:
        vram, cgram = _make_base_vram_cgram()
        rom = _make_synthetic_rom()
        d0 = _make_scene_dump(
            sprites=[{"slot": 0, "id": 0x11, "subtype": 0x03, "x": 100, "y": 100, "hitbox": 0x00}],
            oam_entries=[
                {"index": 2, "x": 50, "y": 100, "tile": 0x00, "name_table": 0, "palette": 0, "large": True},
                {"index": 12, "x": 100, "y": 100, "tile": 0x20, "name_table": 1, "palette": 3, "large": True},
            ],
            vram=vram,
            cgram=cgram,
            link_xy=(50, 100),
            indoors=True,
            room_id=0x0046,
        )
        with tempfile.TemporaryDirectory() as tmp:
            rom_path = Path(tmp) / "synthetic.sfc"
            rom_path.write_bytes(rom)
            tape_path = Path(tmp) / "route.json"
            tape_path.write_text(json.dumps([["Right", 6]]), encoding="utf-8")

            # Sprite 0x11 has 2 contexts (rooms 0x0046 and 0x005A): cold boot without narrowing must fail.
            with self.assertRaises(ValueError) as exc:
                scs.run_capture(
                    sprite_id=0x11,
                    out_dir=Path(tmp) / "multi_fail",
                    rom_path=rom_path,
                    frames=2,
                    stride=2,
                    scale=3,
                    tape_path=tape_path,
                    cold_boot=True,
                )
            msg = str(exc.exception)
            self.assertIn("--first-context-only", msg)
            self.assertIn("--room", msg)

            # Control: narrowing to a single context succeeds and explicitly loads blank 0x2000 SRAM before boot.
            fake_rt = _FakeRuntime([d0], rom)
            fake_mod = types.SimpleNamespace(LakeSnesRuntime=lambda _rb: fake_rt)
            with mock.patch.dict(sys.modules, {"lakesnes_gauntlet": fake_mod}):
                manifest = scs.run_capture(
                    sprite_id=0x11,
                    out_dir=Path(tmp) / "single_ok",
                    rom_path=rom_path,
                    frames=2,
                    stride=2,
                    scale=3,
                    all_contexts=False,
                    tape_path=tape_path,
                    cold_boot=True,
                )
            self.assertEqual(manifest["context_count"], 1)
            self.assertTrue(manifest["baseline_eligible"])
            self.assertFalse(manifest["diagnostic"])
            self.assertEqual(fake_rt.sram_loads, [bytes(scs.BLANK_SRAM_SIZE)])
            self.assertEqual(
                fake_rt.calls,
                [
                    ("load_sram", {"size": scs.BLANK_SRAM_SIZE}),
                    ("boot_to_playable", {"use_cache": False, "seed_sram": False}),
                ],
            )

    def test_context_entry_records_tape_path_and_sha256(self) -> None:
        vram, cgram = _make_base_vram_cgram()
        rom = _make_synthetic_rom()
        d0 = _make_scene_dump(
            sprites=[{"slot": 0, "id": 0x11, "subtype": 0x03, "x": 100, "y": 100, "hitbox": 0x00}],
            oam_entries=[
                {"index": 2, "x": 50, "y": 100, "tile": 0x00, "name_table": 0, "palette": 0, "large": True},
                {"index": 12, "x": 100, "y": 100, "tile": 0x20, "name_table": 1, "palette": 3, "large": True},
            ],
            vram=vram,
            cgram=cgram,
            link_xy=(50, 100),
            indoors=True,
            room_id=0x0046,
        )
        with tempfile.TemporaryDirectory() as tmp:
            rom_path = Path(tmp) / "synthetic.sfc"
            rom_path.write_bytes(rom)
            tape_path = Path(tmp) / "route_d046.json"
            tape_bytes = json.dumps({"tape": [["Right", 6], ["Up", 4]]}).encode("utf-8")
            tape_path.write_bytes(tape_bytes)
            expected_sha = hashlib.sha256(tape_bytes).hexdigest()

            fake_mod = types.SimpleNamespace(LakeSnesRuntime=lambda _rb: _FakeRuntime([d0], rom))
            with mock.patch.dict(sys.modules, {"lakesnes_gauntlet": fake_mod}):
                manifest_with_tape = scs.run_capture(
                    sprite_id=0x11,
                    out_dir=Path(tmp) / "with_tape",
                    rom_path=rom_path,
                    room_filter=0x0046,
                    frames=2,
                    stride=2,
                    scale=3,
                    tape_path=tape_path,
                    cold_boot=True,
                )
                manifest_no_tape = scs.run_capture(
                    sprite_id=0x11,
                    out_dir=Path(tmp) / "no_tape",
                    rom_path=rom_path,
                    room_filter=0x0046,
                    frames=2,
                    stride=2,
                    scale=3,
                    tape_path=None,
                    cold_boot=True,
                )

            entry_with = manifest_with_tape["contexts"][0]
            self.assertEqual(entry_with["tape_path"], str(tape_path.resolve()))
            self.assertEqual(entry_with["tape_sha256"], expected_sha)
            self.assertEqual(entry_with["evidence_class"], "earned_play")
            self.assertTrue(manifest_with_tape["baseline_eligible"])

            # Control: no tape records None and downgrades cold boot to diagnostic_cold_boot_no_tape.
            entry_no = manifest_no_tape["contexts"][0]
            self.assertIsNone(entry_no["tape_path"])
            self.assertIsNone(entry_no["tape_sha256"])
            self.assertEqual(entry_no["evidence_class"], "diagnostic_cold_boot_no_tape")
            self.assertFalse(manifest_no_tape["baseline_eligible"])

    def test_cold_boot_load_sram_false_downgrades_to_diagnostic(self) -> None:
        vram, cgram = _make_base_vram_cgram()
        rom = _make_synthetic_rom()
        ctx = scs.discover_sprite_contexts(rom, 0x11, room_filter=0x0046)[0]
        meta = {"sprite_id": "0x11", "sprite_id_int": 0x11, "name": "Hinox / Keese", "is_custom": False}
        d0 = _make_scene_dump(
            sprites=[{"slot": 0, "id": 0x11, "subtype": 0x03, "x": 100, "y": 100, "hitbox": 0x00}],
            oam_entries=[
                {"index": 2, "x": 50, "y": 100, "tile": 0x00, "name_table": 0, "palette": 0, "large": True},
                {"index": 12, "x": 100, "y": 100, "tile": 0x20, "name_table": 1, "palette": 3, "large": True},
            ],
            vram=vram,
            cgram=cgram,
            link_xy=(50, 100),
            indoors=True,
            room_id=0x0046,
        )

        with tempfile.TemporaryDirectory() as tmp:
            # Failing example: load_sram returns False -> downgrade to diagnostic_cold_boot_sram_not_loaded.
            rt_fail = _FakeRuntime([d0], rom, load_sram_ok=False)
            entry_fail = scs.capture_context_with_runtime(
                rt_fail,
                rom,
                ctx,
                meta,
                Path(tmp) / "sram_fail",
                frames=2,
                stride=2,
                scale=3,
                tape=[("Right", 4)],
                cold_boot=True,
            )
            self.assertEqual(entry_fail["evidence_class"], "diagnostic_cold_boot_sram_not_loaded")
            self.assertTrue(entry_fail["diagnostic"])
            self.assertFalse(entry_fail["baseline_eligible"])
            self.assertIn("sram_load_failed", entry_fail["provenance"])
            self.assertIsNotNone(entry_fail["diagnostic_reason"])
            self.assertIn("load_sram", entry_fail["diagnostic_reason"])
            self.assertIn("DIAGNOSTIC (cold_boot_sram_not_loaded)", entry_fail["fixture_label"])
            self.assertIn("DIAGNOSTIC (cold_boot_sram_not_loaded)", entry_fail["sheet_banner"])

            # Control: load_sram returns True -> stays earned_play and baseline_eligible.
            rt_ok = _FakeRuntime([d0], rom, load_sram_ok=True)
            entry_ok = scs.capture_context_with_runtime(
                rt_ok,
                rom,
                ctx,
                meta,
                Path(tmp) / "sram_ok",
                frames=2,
                stride=2,
                scale=3,
                tape=[("Right", 4)],
                cold_boot=True,
            )
            self.assertEqual(entry_ok["evidence_class"], "earned_play")
            self.assertFalse(entry_ok["diagnostic"])
            self.assertTrue(entry_ok["baseline_eligible"])
            self.assertIsNone(entry_ok["diagnostic_reason"])
            self.assertIsNone(entry_ok["fixture_label"])

    def test_cold_boot_room_check_runs_on_first_settled_frame(self) -> None:
        vram, cgram = _make_base_vram_cgram()
        rom = _make_synthetic_rom()
        ctx = scs.discover_sprite_contexts(rom, 0x11, room_filter=0x0046)[0]
        meta = {"sprite_id": "0x11", "sprite_id_int": 0x11, "name": "Hinox / Keese", "is_custom": False}

        def _dump(
            *,
            room_id: int,
            module: int = 0x07,
            submodule: int = 0x00,
            bright: int = 0x0F,
        ) -> scene_check.SceneDump:
            return _make_scene_dump(
                sprites=[{"slot": 0, "id": 0x11, "subtype": 0x03, "x": 100, "y": 100, "hitbox": 0x00}],
                oam_entries=[
                    {"index": 2, "x": 50, "y": 100, "tile": 0x00, "name_table": 0, "palette": 0, "large": True},
                    {"index": 12, "x": 100, "y": 100, "tile": 0x20, "name_table": 1, "palette": 3, "large": True},
                ],
                vram=vram,
                cgram=cgram,
                link_xy=(50, 100),
                indoors=True,
                room_id=room_id,
                module=module,
                submodule=submodule,
                bright=bright,
            )

        d_tape = _dump(room_id=0x0104, submodule=0x00, bright=0x0F)
        d_unsettled_match = _dump(room_id=0x0046, submodule=0x07, bright=0x08)
        d_unsettled_old = _dump(room_id=0x0030, submodule=0x07, bright=0x08)
        d_settled_wrong = _dump(room_id=0x0104, submodule=0x00, bright=0x0F)
        d_settled_match = _dump(room_id=0x0046, submodule=0x00, bright=0x0F)

        with tempfile.TemporaryDirectory() as tmp:
            # Failing example 1: frame right after tape ends is unsettled with matching room 0x0046,
            # but the first settled frame lands in wrong room 0x0104 -> must downgrade.
            rt_settle_wrong = _FakeRuntime([d_tape, d_unsettled_match, d_settled_wrong], rom)
            entry_wrong = scs.capture_context_with_runtime(
                rt_settle_wrong,
                rom,
                ctx,
                meta,
                Path(tmp) / "settle_wrong",
                frames=2,
                stride=2,
                scale=3,
                tape=[("Right", 4)],
                cold_boot=True,
            )
            self.assertEqual(entry_wrong["evidence_class"], "diagnostic_route_mismatch")
            self.assertTrue(entry_wrong["diagnostic"])
            self.assertFalse(entry_wrong["baseline_eligible"])
            self.assertEqual(entry_wrong["settled_wait_frames"], scs.SETTLE_STEP_FRAMES)
            self.assertEqual(entry_wrong["live_wram_context"]["location_id"], "0x0104")
            self.assertTrue(entry_wrong["live_wram_context"]["settled"])
            self.assertIn("route_mismatch(", entry_wrong["provenance"])
            self.assertEqual(entry_wrong["fixture_label"], "DIAGNOSTIC (route_mismatch)")
            self.assertIn("DIAGNOSTIC (route_mismatch)", entry_wrong["sheet_banner"])

            # Failing example 2: runtime never reaches a settled playable frame -> must downgrade
            # even when WRAM room happens to equal 0x0046.
            rt_unsettled = _FakeRuntime([d_unsettled_match], rom)
            entry_unsettled = scs.capture_context_with_runtime(
                rt_unsettled,
                rom,
                ctx,
                meta,
                Path(tmp) / "never_settled",
                frames=2,
                stride=2,
                scale=3,
                tape=[("Right", 4)],
                cold_boot=True,
                settle_max_frames=12,
            )
            self.assertEqual(entry_unsettled["evidence_class"], "diagnostic_never_settled")
            self.assertTrue(entry_unsettled["diagnostic"])
            self.assertFalse(entry_unsettled["baseline_eligible"])
            self.assertEqual(entry_unsettled["settled_wait_frames"], 12)
            self.assertFalse(entry_unsettled["live_wram_context"]["settled"])
            self.assertIn("+unsettled(", entry_unsettled["provenance"])
            self.assertNotIn("route_mismatch", entry_unsettled["provenance"])
            self.assertIn("settled playable frame", entry_unsettled["diagnostic_reason"])
            self.assertEqual(entry_unsettled["fixture_label"], "DIAGNOSTIC (never_settled)")
            self.assertIn("DIAGNOSTIC (never_settled)", entry_unsettled["sheet_banner"])
            self.assertNotIn("route_mismatch", entry_unsettled["sheet_banner"])

            # Control: tape ends mid-transition in old room 0x0030, then settles in target room 0x0046
            # -> stays earned_play and baseline_eligible.
            rt_settle_ok = _FakeRuntime([d_tape, d_unsettled_old, d_settled_match], rom)
            entry_ok = scs.capture_context_with_runtime(
                rt_settle_ok,
                rom,
                ctx,
                meta,
                Path(tmp) / "settle_ok",
                frames=2,
                stride=2,
                scale=3,
                tape=[("Right", 4)],
                cold_boot=True,
            )
            self.assertEqual(entry_ok["evidence_class"], "earned_play")
            self.assertFalse(entry_ok["diagnostic"])
            self.assertTrue(entry_ok["baseline_eligible"])
            self.assertEqual(entry_ok["settled_wait_frames"], scs.SETTLE_STEP_FRAMES)
            self.assertEqual(entry_ok["live_wram_context"]["location_id"], "0x0046")
            self.assertTrue(entry_ok["live_wram_context"]["settled"])
            self.assertIsNone(entry_ok["fixture_label"])
            self.assertNotIn("DIAGNOSTIC", entry_ok["sheet_banner"])

    def test_settle_predicate_reuses_lakesnes_runtime_predicate(self) -> None:
        vram, cgram = _make_base_vram_cgram()
        rom = _make_synthetic_rom()
        ctx = scs.discover_sprite_contexts(rom, 0x11, room_filter=0x0046)[0]
        meta = {"sprite_id": "0x11", "sprite_id_int": 0x11, "name": "Hinox / Keese", "is_custom": False}

        # No local copy of PLAYABLE_MODULES in sprite_contact_sheet.
        self.assertFalse(hasattr(scs, "PLAYABLE_MODULES"))

        d_dungeon = _make_scene_dump(
            sprites=[{"slot": 0, "id": 0x11, "subtype": 0x03, "x": 100, "y": 100, "hitbox": 0x00}],
            oam_entries=[
                {"index": 2, "x": 50, "y": 100, "tile": 0x00, "name_table": 0, "palette": 0, "large": True},
                {"index": 12, "x": 100, "y": 100, "tile": 0x20, "name_table": 1, "palette": 3, "large": True},
            ],
            vram=vram,
            cgram=cgram,
            link_xy=(50, 100),
            indoors=True,
            room_id=0x0046,
            module=0x07,
            submodule=0x00,
            bright=0x0F,
        )
        d_fading = _make_scene_dump(
            sprites=[{"slot": 0, "id": 0x11, "subtype": 0x03, "x": 100, "y": 100, "hitbox": 0x00}],
            oam_entries=[
                {"index": 2, "x": 50, "y": 100, "tile": 0x00, "name_table": 0, "palette": 0, "large": True},
                {"index": 12, "x": 100, "y": 100, "tile": 0x20, "name_table": 1, "palette": 3, "large": True},
            ],
            vram=vram,
            cgram=cgram,
            link_xy=(50, 100),
            indoors=True,
            room_id=0x0046,
            module=0x07,
            submodule=0x00,
            bright=0x08,
        )

        # Public predicate and backwards-compatible private alias agree on LakeSnesRuntime.
        rt_settled = _FakeRuntime([d_dungeon], rom)
        rt_fading = _FakeRuntime([d_fading], rom)
        rt_real_settled = object.__new__(lg.LakeSnesRuntime)
        rt_real_settled.u8 = rt_settled.u8  # type: ignore[assignment]
        rt_real_fading = object.__new__(lg.LakeSnesRuntime)
        rt_real_fading.u8 = rt_fading.u8  # type: ignore[assignment]
        self.assertTrue(rt_real_settled.is_settled_playable())
        self.assertTrue(rt_real_settled._is_settled_playable())
        self.assertTrue(scs._is_settled_playable_rt(rt_real_settled))
        self.assertTrue(scs._is_settled_playable_rt(rt_settled))
        self.assertFalse(rt_real_fading.is_settled_playable())
        self.assertFalse(rt_real_fading._is_settled_playable())
        self.assertFalse(scs._is_settled_playable_rt(rt_real_fading))
        self.assertFalse(scs._is_settled_playable_rt(rt_fading))

        # Patching lakesnes_gauntlet.PLAYABLE_MODULES directly changes contact-sheet settle checks.
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(lg, "PLAYABLE_MODULES", (0x09,)):
                rt_excluded = _FakeRuntime([d_dungeon], rom)
                entry_excluded = scs.capture_context_with_runtime(
                    rt_excluded,
                    rom,
                    ctx,
                    meta,
                    Path(tmp) / "excluded_mod",
                    frames=2,
                    stride=2,
                    scale=3,
                    tape=[("Right", 4)],
                    cold_boot=True,
                    settle_max_frames=8,
                )
            self.assertEqual(entry_excluded["evidence_class"], "diagnostic_never_settled")
            self.assertTrue(entry_excluded["diagnostic"])
            self.assertFalse(entry_excluded["baseline_eligible"])
            self.assertFalse(entry_excluded["live_wram_context"]["settled"])
            self.assertEqual(entry_excluded["settled_wait_frames"], 8)
            self.assertEqual(entry_excluded["fixture_label"], "DIAGNOSTIC (never_settled)")
            self.assertIn("DIAGNOSTIC (never_settled)", entry_excluded["sheet_banner"])

            # Control: with PLAYABLE_MODULES restored, a runtime exposing public is_settled_playable()
            # is called directly and stays earned_play.
            called = {"count": 0}

            class _RuntimeWithPublicMethod(_FakeRuntime):
                def is_settled_playable(self) -> bool:
                    called["count"] += 1
                    return lg.LakeSnesRuntime.is_settled_playable(self)

            rt_public = _RuntimeWithPublicMethod([d_dungeon], rom)
            entry_public = scs.capture_context_with_runtime(
                rt_public,
                rom,
                ctx,
                meta,
                Path(tmp) / "public_method",
                frames=2,
                stride=2,
                scale=3,
                tape=[("Right", 4)],
                cold_boot=True,
            )
            self.assertGreater(called["count"], 0)
            self.assertEqual(entry_public["evidence_class"], "earned_play")
            self.assertFalse(entry_public["diagnostic"])
            self.assertTrue(entry_public["baseline_eligible"])
            self.assertTrue(entry_public["live_wram_context"]["settled"])
            self.assertEqual(entry_public["settled_wait_frames"], 0)

    def test_sram_path_load_sram_false_refuses_and_true_loads(self) -> None:
        vram, cgram = _make_base_vram_cgram()
        rom = _make_synthetic_rom()
        ctx = scs.discover_sprite_contexts(rom, 0x11, room_filter=0x0046)[0]
        meta = {"sprite_id": "0x11", "sprite_id_int": 0x11, "name": "Hinox / Keese", "is_custom": False}
        d0 = _make_scene_dump(
            sprites=[{"slot": 0, "id": 0x11, "subtype": 0x03, "x": 100, "y": 100, "hitbox": 0x00}],
            oam_entries=[
                {"index": 2, "x": 50, "y": 100, "tile": 0x00, "name_table": 0, "palette": 0, "large": True},
                {"index": 12, "x": 100, "y": 100, "tile": 0x20, "name_table": 1, "palette": 3, "large": True},
            ],
            vram=vram,
            cgram=cgram,
            link_xy=(50, 100),
            indoors=True,
            room_id=0x0046,
        )

        with tempfile.TemporaryDirectory() as tmp:
            sram_path = Path(tmp) / "fixture.srm"
            sram_bytes = b"\x5A" * 512
            sram_path.write_bytes(sram_bytes)

            # Failing example: load_sram returns False -> refuses before boot_to_playable.
            rt_fail = _FakeRuntime([d0], rom, load_sram_ok=False)
            with self.assertRaises(RuntimeError) as exc:
                scs.capture_context_with_runtime(
                    rt_fail,
                    rom,
                    ctx,
                    meta,
                    Path(tmp) / "sram_fail",
                    frames=2,
                    stride=2,
                    scale=3,
                    sram_path=sram_path,
                )
            self.assertIn("load_sram returned False", str(exc.exception))
            self.assertIn("size=512", str(exc.exception))
            self.assertEqual(rt_fail.calls, [("load_sram", {"size": 512})])
            self.assertFalse((Path(tmp) / "sram_fail").exists())

            # Control: load_sram returns True -> boots and records diagnostic_sram capture.
            rt_ok = _FakeRuntime([d0], rom, load_sram_ok=True)
            entry_ok = scs.capture_context_with_runtime(
                rt_ok,
                rom,
                ctx,
                meta,
                Path(tmp) / "sram_ok",
                frames=2,
                stride=2,
                scale=3,
                sram_path=sram_path,
            )
            self.assertEqual(entry_ok["evidence_class"], "diagnostic_sram")
            self.assertEqual(entry_ok["provenance"], "sram:fixture.srm")
            self.assertEqual(
                rt_ok.calls,
                [
                    ("load_sram", {"size": 512}),
                    ("boot_to_playable", {"use_cache": False, "seed_sram": False}),
                ],
            )


if __name__ == "__main__":
    unittest.main()
