#!/usr/bin/env python3
"""Unit tests for Scripts/QA/render_parity.py (L330 / L358 / L367 / L381 / L391 / L418 / L449).

Zero-emulator, zero-ROM deterministic tests covering:
  - native_frame module import
  - hex/range/default10 CLI parsing & Fortress exclusion
  - ROM entrance/exit & ZSCustomOverworld parent/size decoding
  - camera-to-render coordinate math and bounded local alignment
  - pixel comparison, BGR555 rounding tolerance, heatmap generation
  - mismatch classification (match, expected animation/HDMA, needs_review
    for overlay/dark-lamp flags, rom_graphics_wrong, editor_render_wrong
    palette vs sheet/tile override)
  - mocked LakeSnes BG-only TM/TS masking (OBJ + BG3 hidden & restored)
  - diagnostic_injected capture relabelling, injected_writes provenance,
    --allow-room-warp exclusion, and strict cold_boot_earned baseline allow-list
    (entry_mode + 64-hex rom_sha256 + input_tape; non-qualifying pairs default)
  - --write-baseline outright refusal of --pairs-json, top-level emulator_proof
    and stub checks, dict/str injected_writes & truthy-string diagnostic_only
    hardening, and row367 spoof manifest regression test (L381)
  - overworld game-state phase propagation to oracle-render / z3ed
    (and overworld_phase_applies_to=sprite_markers_only provenance)
  - ALTTP ROM-font 4-panel >=2x (>=768px) sheet generation
  - fail-closed --baseline / --write-baseline ratchet & end-to-end --pairs-json CLI
  - base_dir-only relative tape resolution (refusing CWD and REPO_ROOT fallbacks)
    and sprite_contact_sheet.py tape_path -> input_tape compatibility (L449)
"""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from typing import Any
import unittest
from unittest import mock

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[3]
QA_DIR = REPO_ROOT / "Scripts/QA"
if str(QA_DIR) not in sys.path:
    sys.path.insert(0, str(QA_DIR))

import render_parity as rp  # noqa: E402

SYNTHETIC_ROM_SHA = "a" * 64
SYNTHETIC_ROM_SHA_ALT = "b" * 64

PALETTE_A = (
    (64, 72, 120),
    (96, 136, 184),
    (168, 200, 224),
    (112, 104, 152),
)

PALETTE_B = (
    (184, 88, 64),
    (64, 184, 104),
    (232, 208, 72),
    (152, 72, 168),
)


def _make_patterned_image(
    width: int = 256,
    height: int = 224,
    palette: tuple[tuple[int, int, int], ...] = PALETTE_A,
    *,
    alt_geom: bool = False,
    tile_offset_x: int = 0,
    tile_offset_y: int = 0,
) -> Image.Image:
    """Build a deterministic 8x8 tiled image with nontrivial shapes on every cell."""
    buf = bytearray(width * height * 3)
    for y in range(height):
        ly = (y + tile_offset_y) & 7
        ty = (y + tile_offset_y) >> 3
        for x in range(width):
            lx = (x + tile_offset_x) & 7
            tx = (x + tile_offset_x) >> 3
            if not alt_geom:
                if lx == 0 or ly == 0:
                    ci = 0
                elif lx == ly or lx + ly == 7:
                    ci = 1
                elif 2 <= lx <= 5 and 2 <= ly <= 5:
                    ci = 2
                else:
                    ci = 3
                if ((tx + ty) & 1) == 1:
                    ci = (ci + 1) & 3
            else:
                if ly in (1, 2):
                    ci = 0
                elif ly in (4, 5) and lx < 4:
                    ci = 1
                elif ly in (4, 5) and lx >= 4:
                    ci = 2
                else:
                    ci = 3
            r, g, b = palette[ci]
            off = (y * width + x) * 3
            buf[off] = r
            buf[off + 1] = g
            buf[off + 2] = b
    return Image.frombytes("RGB", (width, height), bytes(buf))


def _make_synthetic_rom() -> bytes:
    """Build an in-memory synthetic ROM buffer covering entrance, exit, and ZSCOW tables."""
    buf = bytearray(0x141000)
    # Expanded entrance table signature + entries
    buf[rp.EXPANDED_ENTRANCE_SIG_PC:rp.EXPANDED_ENTRANCE_SIG_PC + len(rp.EXPANDED_ENTRANCE_SIG)] = (
        rp.EXPANDED_ENTRANCE_SIG
    )
    # Fill table with 0xFFFF sentinel first
    for eid in range(rp.EXPANDED_ENTRANCE_COUNT):
        off = rp.EXPANDED_ENTRANCE_ROOMS_PC + eid * 2
        buf[off:off + 2] = (0xFFFF).to_bytes(2, "little")
    # Map entrance 0x26 -> room 0x04A, entrance 0x25 -> room 0x028
    buf[rp.EXPANDED_ENTRANCE_ROOMS_PC + 0x26 * 2:rp.EXPANDED_ENTRANCE_ROOMS_PC + 0x26 * 2 + 2] = (
        (0x004A).to_bytes(2, "little")
    )
    buf[rp.EXPANDED_ENTRANCE_ROOMS_PC + 0x25 * 2:rp.EXPANDED_ENTRANCE_ROOMS_PC + 0x25 * 2 + 2] = (
        (0x0028).to_bytes(2, "little")
    )
    # Overworld exits: sentinel first
    for idx in range(rp.OW_EXIT_COUNT):
        buf[rp.PC_OW_EXIT_ROOM + idx * 2:rp.PC_OW_EXIT_ROOM + idx * 2 + 2] = (0xFFFF).to_bytes(2, "little")
        buf[rp.PC_OW_EXIT_AREA + idx] = 0xFF
    # Exit 0 -> area 0x23 via room 0x00FE; Exit 1 -> area 0x00 via room 0x0003
    buf[rp.PC_OW_EXIT_ROOM:rp.PC_OW_EXIT_ROOM + 2] = (0x00FE).to_bytes(2, "little")
    buf[rp.PC_OW_EXIT_AREA] = 0x23
    buf[rp.PC_OW_EXIT_ROOM + 2:rp.PC_OW_EXIT_ROOM + 4] = (0x0003).to_bytes(2, "little")
    buf[rp.PC_OW_EXIT_AREA + 1] = 0x00
    # ZSCustomOverworld v3 parent & area size: map 0x24 is child of large parent 0x23
    buf[rp.PC_ZS_VERSION] = 3
    for m in range(0xA0):
        buf[rp.PC_ZS_PARENT_EXPANDED + m] = m
        buf[rp.PC_ZS_AREA_SIZE + m] = 0
    buf[rp.PC_ZS_PARENT_EXPANDED + 0x24] = 0x23
    buf[rp.PC_ZS_AREA_SIZE + 0x23] = 1  # Large (1024x1024)
    return bytes(buf)


class _FakeLakeSnesRuntime:
    """In-memory mock of LakeSnesRuntime to verify BG-only capture without an emulator."""

    def __init__(self, img_t0: Image.Image, img_t1: Image.Image) -> None:
        self._rgba0 = img_t0.convert("RGBA").tobytes()
        self._rgba1 = img_t1.convert("RGBA").tobytes()
        self.wram8: dict[int, int] = {
            rp.WRAM_MODULE: 0x07,
            rp.WRAM_SUB: 0x00,
            rp.WRAM_AREA: 0x23,
            rp.WRAM_OVERLAY: 0x00,
            rp.WRAM_DARKLAMP: 0x00,
            rp.WRAM_TMQ: 0x17,  # BG1 + BG2 + BG3 HUD + OBJ sprites
            rp.WRAM_TSQ: 0x17,
            rp.SRAM_GAME_STATE: 0x02,
        }
        self.wram16: dict[int, int] = {
            rp.WRAM_ROOM: 0x004A,
            rp.WRAM_BG1H: 0x1400,
            rp.WRAM_BG1V: 0x0800,
            rp.WRAM_BG2H: 0x1400,
            rp.WRAM_BG2V: 0x0800,
        }
        self.tm_writes: list[tuple[int, int]] = []
        self.applied_writes: list[list[dict]] = []
        self.entered_entrances: list[tuple[int, int | None]] = []
        self.loaded_overworlds: list[tuple[int, int | None]] = []
        self.boot_calls = 0
        self.steps = 0
        self.captures = 0

    def u8(self, addr: int) -> int:
        return self.wram8.get(addr, 0)

    def u16(self, addr: int) -> int:
        return self.wram16.get(addr, 0)

    def w8(self, addr: int, val: int) -> None:
        self.wram8[addr] = val & 0xFF
        if addr in (rp.WRAM_TMQ, rp.WRAM_TSQ):
            self.tm_writes.append((addr, val & 0xFF))

    def boot_to_playable(self) -> None:
        self.boot_calls += 1
        self.captures = 0

    def apply_writes(self, writes: list[dict]) -> None:
        self.applied_writes.append([dict(w) for w in writes])
        for w in writes:
            self.wram8[int(w["addr"])] = int(w["value"]) & 0xFF

    def enter_entrance(self, entrance_id: int, expected_room: int | None = None) -> None:
        self.entered_entrances.append((entrance_id, expected_room))
        self.wram8[rp.WRAM_MODULE] = 0x07
        if expected_room is not None:
            self.wram16[rp.WRAM_ROOM] = expected_room

    def load_overworld(self, via_room: int, expected_area: int | None = None) -> None:
        self.loaded_overworlds.append((via_room, expected_area))
        self.wram8[rp.WRAM_MODULE] = 0x09
        if expected_area is not None:
            self.wram8[rp.WRAM_AREA] = expected_area & 0xFF

    def step(self, frames: int = 1) -> None:
        self.steps += frames

    def probe(self) -> dict:
        return {
            "module": self.u8(rp.WRAM_MODULE),
            "sub": self.u8(rp.WRAM_SUB),
            "area": self.u8(rp.WRAM_AREA),
            "room": self.u16(rp.WRAM_ROOM),
            "ppu": {
                "forced_blank": False,
                "brightness": 15,
                "tm": self.u8(rp.WRAM_TMQ),
                "ts": self.u8(rp.WRAM_TSQ),
                "cgadsub": 0,
                "cgwsel": 0,
                "fixed_rgb": [0, 0, 0],
                "bg_tile_adr": [0x0000, 0x0000, 0x0000, 0x0000],
            },
        }

    def read_vram_words(self, word_addr: int, count: int) -> list[int]:
        return [0x1234] * count

    def read_cgram_words(self) -> list[int]:
        return [0x0421] * 256

    def screenshot_rgba(self) -> bytes:
        self.captures += 1
        return self._rgba0 if self.captures == 1 else self._rgba1


class RenderParityTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tape_tmp = tempfile.TemporaryDirectory()
        self._tape_dir = Path(self._tape_tmp.name)
        self.addCleanup(self._tape_tmp.cleanup)

    def _make_temp_tape(
        self,
        name: str = "cold_boot_tape.json",
        payload: str | None = None,
    ) -> tuple[str, str]:
        p = self._tape_dir / name
        p.parent.mkdir(parents=True, exist_ok=True)
        content = payload if payload is not None else json.dumps({"tape": [["Right", 8], ["A", 2]]})
        raw = content.encode("utf-8")
        p.write_bytes(raw)
        return str(p), hashlib.sha256(raw).hexdigest()

    def test_imports_native_frame_module(self) -> None:
        self.assertTrue(hasattr(rp, "native_frame"))
        self.assertTrue(callable(getattr(rp.native_frame, "capture", None)))
        self.assertTrue(callable(getattr(rp.native_frame, "pair", None)))

    def test_parse_id_list_hex_ranges_and_defaults(self) -> None:
        rooms = rp.parse_id_list("0x04A,$5F,0x20-0x22,0x04A", kind="room", max_id=0x3FF, default_ids=rp.DEFAULT_ROOMS)
        self.assertEqual(rooms, [0x04A, 0x05F, 0x020, 0x021, 0x022])

        def_rooms = rp.parse_id_list("default10", kind="room", max_id=0x3FF, default_ids=rp.DEFAULT_ROOMS)
        def_maps = rp.parse_id_list("default10", kind="map", max_id=0xBF, default_ids=rp.DEFAULT_MAPS)
        self.assertEqual(len(def_rooms), 10)
        self.assertEqual(len(def_maps), 10)
        self.assertFalse(set(def_rooms) & rp.FORTRESS_ROOMS)
        self.assertFalse(set(def_maps) & rp.FORTRESS_OW_MAPS)

        with self.assertRaises(ValueError):
            rp.parse_id_list("0x25-0x20", kind="map", max_id=0xBF, default_ids=rp.DEFAULT_MAPS)

    def test_rom_table_entrance_and_exit_resolution(self) -> None:
        rom = _make_synthetic_rom()
        ent, src = rp.resolve_room_entrance(rom, 0x04A)
        self.assertEqual((ent, src), (0x26, "rom_entrance_table"))
        ent_missing, src_missing = rp.resolve_room_entrance(rom, 0x09E)
        self.assertIsNone(ent_missing)
        self.assertEqual(src_missing, "none")
        ent_ov, src_ov = rp.resolve_room_entrance(rom, 0x09E, overrides={0x09E: 0x34})
        self.assertEqual((ent_ov, src_ov), (0x34, "override"))

        via_23, area_23, esrc_23 = rp.resolve_map_exit(rom, 0x23)
        self.assertEqual((via_23, area_23, esrc_23), (0x00FE, 0x23, "rom_exit_table"))
        # Child screen 0x24 resolves via its ZSCOW v3 large parent 0x23
        parent_24, sz_24 = rp.resolve_overworld_parent_and_size(rom, 0x24)
        self.assertEqual((parent_24, sz_24), (0x23, 1))
        via_24, area_24, esrc_24 = rp.resolve_map_exit(rom, 0x24)
        self.assertEqual((via_24, area_24, esrc_24), (0x00FE, 0x23, "rom_exit_table_parent"))

    def test_expected_crop_origin_room_and_overworld(self) -> None:
        # Room 0x04A: bx = 0xA << 9 = 5120, by = 0x40 << 5 = 2048
        org_r = rp.compute_expected_crop_origin("room", 0x04A, 5120 + 256, 2048 + 16, (512, 512))
        self.assertEqual((org_r["x"], org_r["y"], org_r["clamped"]), (256, 16, False))

        # Overworld 0x23 (col=3, row=4 -> world 1536, 2048), large 1024x1024 render
        org_m = rp.compute_expected_crop_origin("map", 0x23, 1536 + 320, 2048 + 400, (1024, 1024), parent_id=0x23)
        self.assertEqual((org_m["x"], org_m["y"], org_m["clamped"]), (320, 400, False))

        # Out-of-bounds origin reports clamped=True
        org_c = rp.compute_expected_crop_origin("room", 0x04A, 5120 + 400, 2048 + 400, (512, 512))
        self.assertEqual((org_c["x"], org_c["y"], org_c["clamped"]), (256, 288, True))

    def test_exact_match_and_bgr555_rounding_tolerance(self) -> None:
        base = _make_patterned_image(256, 224, PALETTE_A)
        cmp_exact = rp.compare_aligned_frames(base, base, pixel_threshold=8)
        self.assertEqual(cmp_exact.mismatched_pixels, 0)
        self.assertEqual(cmp_exact.mismatch_pct, 0.0)
        cls_exact = rp.classify_mismatch(cmp_exact)
        self.assertEqual(cls_exact["classification"], "match")

        # Shift every channel by +6 (within SNES 5-bit -> 8-bit bit-replication max diff of 7)
        rounded_pal = tuple((r + 6, g + 6, b + 6) for r, g, b in PALETTE_A)
        rounded = _make_patterned_image(256, 224, rounded_pal)
        cmp_tol8 = rp.compare_aligned_frames(base, rounded, pixel_threshold=8)
        self.assertEqual(cmp_tol8.mismatched_pixels, 0)
        cmp_tol4 = rp.compare_aligned_frames(base, rounded, pixel_threshold=4)
        self.assertEqual(cmp_tol4.mismatched_pixels, 256 * 224)

    def test_camera_alignment_recovers_small_ppu_shift(self) -> None:
        # Non-periodic 512x512 scene (distinct colors across quadrants)
        render_512 = Image.new("RGB", (512, 512))
        q0 = _make_patterned_image(256, 256, PALETTE_A)
        q1 = _make_patterned_image(256, 256, PALETTE_B)
        q2 = _make_patterned_image(256, 256, PALETTE_B, alt_geom=True)
        q3 = _make_patterned_image(256, 256, PALETTE_A, alt_geom=True)
        render_512.paste(q0, (0, 0))
        render_512.paste(q1, (256, 0))
        render_512.paste(q2, (0, 256))
        render_512.paste(q3, (256, 256))
        # True camera is at (122, 127) whereas expected origin is (120, 128) -> shift (+2, -1)
        emu_256 = render_512.crop((122, 127, 122 + 256, 127 + 224))
        aligned_r, aligned_e, info = rp.align_render_to_emu(render_512, emu_256, (120, 128), align_window=6)
        self.assertEqual((info["dx"], info["dy"]), (2, -1))
        self.assertEqual(info["aligned_mae"], 0.0)
        cmp_res = rp.compare_aligned_frames(aligned_r, aligned_e)
        self.assertEqual(cmp_res.mismatched_pixels, 0)

    def test_classify_expected_animation_from_t0_t1(self) -> None:
        render = _make_patterned_image(256, 224, PALETTE_A)
        emu_t0 = render.copy()
        emu_t1 = render.copy()
        # 32x32 animated water patch differs from render and toggles between T0 and T1
        emu_t0.paste(Image.new("RGB", (32, 32), (24, 160, 240)), (64, 64))
        emu_t1.paste(Image.new("RGB", (32, 32), (80, 216, 255)), (64, 64))
        cmp_res = rp.compare_aligned_frames(render, emu_t0, emu_t1_crop=emu_t1)
        self.assertGreater(cmp_res.mismatch_pct, 1.0)
        self.assertAlmostEqual(cmp_res.animated_share, 1.0, places=3)
        cls = rp.classify_mismatch(cmp_res)
        self.assertEqual(cls["classification"], "expected")
        self.assertEqual(cls["subreason"], "animation")
        heat = rp.render_heat_png(render, emu_t0, cmp_res)
        self.assertEqual(heat.getpixel((70, 70)), (40, 225, 255))

    def test_classify_expected_hdma_lighting_tint(self) -> None:
        render = _make_patterned_image(256, 224, PALETTE_A)
        tinted_pal = tuple((r - 40, g - 40, b - 24) for r, g, b in PALETTE_A)
        emu_tint = _make_patterned_image(256, 224, tinted_pal)
        cmp_tint = rp.compare_aligned_frames(render, emu_tint)
        ppu_meta = {
            "overlay": 0,
            "dark_lamp": 0,
            "ppu": {"cgadsub": 0x43, "ts": 0x01, "brightness": 15, "forced_blank": False},
        }
        cls_tint = rp.classify_mismatch(cmp_tint, ppu_meta)
        self.assertEqual(cls_tint["classification"], "expected")
        self.assertEqual(cls_tint["subreason"], "hdma_lighting")
        self.assertTrue(cls_tint["signals"]["shape_or_tint_consistent"])

        # Active PPU color math must NOT excuse a structural geometry mismatch as expected
        emu_geom = _make_patterned_image(256, 224, PALETTE_A, alt_geom=True)
        cmp_geom = rp.compare_aligned_frames(render, emu_geom)
        cls_geom = rp.classify_mismatch(cmp_geom, ppu_meta)
        self.assertEqual(cls_geom["classification"], "editor_render_wrong")
        self.assertEqual(cls_geom["subreason"], "tile_or_sheet_override")
        self.assertFalse(cls_geom["signals"]["shape_or_tint_consistent"])

    def test_classify_overlay_and_dark_lamp_become_needs_review(self) -> None:
        render = _make_patterned_image(256, 224, PALETTE_A)
        tinted_pal = tuple((r - 40, g - 40, b - 24) for r, g, b in PALETTE_A)
        emu_tint = _make_patterned_image(256, 224, tinted_pal)
        emu_geom = _make_patterned_image(256, 224, PALETTE_A, alt_geom=True)
        cmp_tint = rp.compare_aligned_frames(render, emu_tint)
        cmp_geom = rp.compare_aligned_frames(render, emu_geom)

        # Overlay + structural mismatch -> needs_review (never expected)
        cls_ov_geom = rp.classify_mismatch(
            cmp_geom,
            {"overlay": 0x9F, "ppu": {"cgadsub": 0x43, "ts": 0x01, "brightness": 15, "forced_blank": False}},
        )
        self.assertEqual(cls_ov_geom["classification"], "needs_review")
        self.assertEqual(cls_ov_geom["subreason"], "overlay_active")
        self.assertTrue(cls_ov_geom["signals"]["overlay_active"])
        self.assertTrue(cls_ov_geom["signals"]["overlay_or_lamp_flagged"])
        self.assertFalse(cls_ov_geom["signals"]["shape_or_tint_consistent"])

        # Overlay + uniform tint + color math -> still needs_review (never auto-passed as expected)
        cls_ov_tint = rp.classify_mismatch(
            cmp_tint,
            {"overlay": 0x9F, "ppu": {"cgadsub": 0x43, "ts": 0x01, "brightness": 15, "forced_blank": False}},
        )
        self.assertEqual(cls_ov_tint["classification"], "needs_review")
        self.assertEqual(cls_ov_tint["subreason"], "overlay_active")

        # Dark lamp -> needs_review (with dark_lamp_active flag)
        cls_lamp = rp.classify_mismatch(
            cmp_tint,
            {"dark_lamp": 1, "ppu": {"brightness": 15, "forced_blank": False}},
        )
        self.assertEqual(cls_lamp["classification"], "needs_review")
        self.assertEqual(cls_lamp["subreason"], "dark_lamp_active")
        self.assertTrue(cls_lamp["signals"]["dark_lamp_active"])
        self.assertTrue(cls_lamp["signals"]["overlay_or_lamp_flagged"])

        # Both overlay and dark_lamp active
        cls_both = rp.classify_mismatch(
            cmp_tint,
            {"overlay": 0x9F, "dark_lamp": 1, "ppu": {"brightness": 15, "forced_blank": False}},
        )
        self.assertEqual(cls_both["classification"], "needs_review")
        self.assertEqual(cls_both["subreason"], "overlay_and_dark_lamp")

        # Ratchet treats unbaselined needs_review as a failure, and expected -> needs_review as regression
        tape_m23, tape_m23_sha = self._make_temp_tape("tapes/map_0x23_cold_boot.json")
        base_doc = rp.build_baseline_document(
            {
                "rom_sha256": SYNTHETIC_ROM_SHA,
                "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
                "results": [
                    {
                        "key": "map:0x23",
                        "kind": "map",
                        "id": "0x23",
                        "mismatch_pct": 5.0,
                        "classification": "expected",
                        "subreason": "hdma_lighting",
                        "entry_mode": rp.QUALIFYING_ENTRY_MODE,
                        "rom_sha256": SYNTHETIC_ROM_SHA,
                        "input_tape": tape_m23,
                        "tape_sha256": tape_m23_sha,
                    }
                ],
            },
            tolerance_pct=0.5,
        )
        r_new = rp.evaluate_ratchet(
            [{"key": "room:0x05F", "mismatch_pct": 12.0, "classification": "needs_review"}],
            base_doc,
        )
        self.assertFalse(r_new["ok"])
        self.assertEqual(r_new["new_failure_count"], 1)

        r_reg = rp.evaluate_ratchet(
            [{"key": "map:0x23", "mismatch_pct": 5.0, "classification": "needs_review"}],
            base_doc,
        )
        self.assertFalse(r_reg["ok"])
        self.assertEqual(r_reg["regression_count"], 1)

    def test_classify_rom_graphics_wrong_forced_blank_black_boxes_and_scramble(self) -> None:
        render = _make_patterned_image(256, 224, PALETTE_A)

        # 1) Forced blank / black emulator screen
        black_emu = Image.new("RGB", (256, 224), (0, 0, 0))
        cmp_blk = rp.compare_aligned_frames(render, black_emu)
        cls_blk = rp.classify_mismatch(cmp_blk, {"ppu": {"forced_blank": True, "brightness": 0}})
        self.assertEqual(cls_blk["classification"], "rom_graphics_wrong")
        self.assertEqual(cls_blk["subreason"], "forced_blank_or_black_screen")

        # 2) Solid black boxes in a lit room where render has art
        hole_emu = render.copy()
        hole_emu.paste(Image.new("RGB", (48, 48), (0, 0, 0)), (32, 32))
        cmp_hole = rp.compare_aligned_frames(render, hole_emu)
        self.assertEqual(cmp_hole.emu_black_box_cells, 36)
        cls_hole = rp.classify_mismatch(cmp_hole, {"ppu": {"brightness": 15, "forced_blank": False}})
        self.assertEqual(cls_hole["classification"], "rom_graphics_wrong")
        self.assertEqual(cls_hole["subreason"], "emu_black_boxes")

        # 3) High-entropy scrambled VRAM tiles
        scram_emu = render.copy()
        px = scram_emu.load()
        for y in range(48, 96):
            for x in range(48, 96):
                px[x, y] = (
                    (x * 37 + y * 73) & 0xF8,
                    (x * 91 + y * 19) & 0xF8,
                    (x * 53 + y * 107) & 0xF8,
                )
        cmp_scram = rp.compare_aligned_frames(render, scram_emu)
        self.assertGreaterEqual(cmp_scram.emu_scramble_cells, 16)
        cls_scram = rp.classify_mismatch(cmp_scram)
        self.assertEqual(cls_scram["classification"], "rom_graphics_wrong")
        self.assertEqual(cls_scram["subreason"], "scrambled_tiles")

    def test_classify_editor_render_wrong_palette_vs_tile_override(self) -> None:
        render = _make_patterned_image(256, 224, PALETTE_A)

        # Palette-only mismatch (same nontrivial shapes, different RGB palette)
        # Non-zero TS ($03) with CGADSUB=$00 must NOT mask a real palette bug as HDMA lighting.
        emu_pal = _make_patterned_image(256, 224, PALETTE_B)
        cmp_pal = rp.compare_aligned_frames(render, emu_pal)
        self.assertGreater(cmp_pal.shape_match_ratio, 0.95)
        cls_pal = rp.classify_mismatch(
            cmp_pal,
            {"ppu": {"ts": 0x03, "cgadsub": 0x00, "cgwsel": 0x00, "brightness": 15, "forced_blank": False}},
        )
        self.assertEqual(cls_pal["classification"], "editor_render_wrong")
        self.assertEqual(cls_pal["subreason"], "palette_mismatch")

        # Structural sheet/tile override mismatch (different clean geometry)
        emu_geom = _make_patterned_image(256, 224, PALETTE_A, alt_geom=True)
        cmp_geom = rp.compare_aligned_frames(render, emu_geom)
        self.assertLess(cmp_geom.shape_match_ratio, 0.1)
        cls_geom = rp.classify_mismatch(cmp_geom)
        self.assertEqual(cls_geom["classification"], "editor_render_wrong")
        self.assertEqual(cls_geom["subreason"], "tile_or_sheet_override")

    def test_capture_bg_only_masks_sprites_and_hud_and_restores(self) -> None:
        t0 = _make_patterned_image(256, 224, PALETTE_A)
        t1 = _make_patterned_image(256, 224, PALETTE_B)
        rt = _FakeLakeSnesRuntime(t0, t1)
        cap = rp._capture_bg_only_pair(rt, anim_gap_frames=8)
        # During capture, both WRAM_TMQ and WRAM_TSQ were masked with ~0x14 (0x17 -> 0x03)
        masked_tm_writes = [v for a, v in rt.tm_writes if a == rp.WRAM_TMQ][:-1]
        masked_ts_writes = [v for a, v in rt.tm_writes if a == rp.WRAM_TSQ][:-1]
        self.assertTrue(masked_tm_writes and all(v == 0x03 for v in masked_tm_writes))
        self.assertTrue(masked_ts_writes and all(v == 0x03 for v in masked_ts_writes))
        # Original TM/TS restored after capture
        self.assertEqual(rt.u8(rp.WRAM_TMQ), 0x17)
        self.assertEqual(rt.u8(rp.WRAM_TSQ), 0x17)
        self.assertEqual(rt.steps, 4 + 8)
        self.assertTrue(cap["runtime_meta"]["sprites_hidden"])
        self.assertTrue(cap["runtime_meta"]["hud_hidden"])
        self.assertEqual(cap["overworld_phase"], 2)
        self.assertEqual(cap["overworld_phase_applies_to"], rp.OVERWORLD_PHASE_APPLIES_TO)
        self.assertEqual(cap["runtime_meta"]["overworld_phase"], 2)
        self.assertEqual(
            cap["runtime_meta"]["overworld_phase_applies_to"],
            rp.OVERWORLD_PHASE_APPLIES_TO,
        )
        self.assertEqual(cap["runtime_meta"]["cgram_bg_nonzero_rows"], 8)
        self.assertAlmostEqual(cap["runtime_meta"]["bg_vram_nonzero_ratio"], 1.0, places=3)

    def test_diagnostic_injected_capture_relabelled_and_excluded_from_baseline(self) -> None:
        t0 = _make_patterned_image(256, 224, PALETTE_A)
        t1 = _make_patterned_image(256, 224, PALETTE_A)
        rom = _make_synthetic_rom()
        fake_sc = SimpleNamespace(
            DEFAULT_POST_INTRO_KALYXO=[
                {"addr": rp.SRAM_GAME_STATE, "value": 0x02},
                {"addr": 0x7EF3C6, "value": 0xFF},
            ],
            SRAM_GAME_STATE=rp.SRAM_GAME_STATE,
            SRAM_SAVED_WORLD=0x7EF3CA,
            WRAM_WORLDFLAG=0x7E0FFF,
            SRAM_PEARL=0x7EF357,
            WRAM_TIME_HOURS=0x7E0093,
        )
        rt = _FakeLakeSnesRuntime(t0, t1)
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            # 1) Room capture via debug_entrance_load -> diagnostic_injected + injected_writes
            cap_room = rp._capture_live_target(
                rt, fake_sc, tmp / "fake.sfc", rom,
                kind="room", target_id=0x04A,
                entrance_overrides={}, exit_overrides={},
                anim_gap_frames=4, time_hour=12, phase_override=None,
                allow_room_warp=False, warp_quadrant=(0, 0),
                warp_fallback_entrance=0x2A, scratch_dir=tmp,
            )
            self.assertEqual(cap_room["entry_mode"], rp.DIAGNOSTIC_ENTRY_MODE)
            self.assertTrue(cap_room["diagnostic_only"])
            self.assertEqual(cap_room["target_lookup_source"], "rom_entrance_table")
            self.assertEqual(cap_room["capture_mechanism"], "debug_entrance_load")
            self.assertTrue(any(w.get("addr") == "0x7E0010" and w.get("value") == "0x05" for w in cap_room["injected_writes"]))

            # 2) Overworld map capture with phase_override=1 -> diagnostic_injected + phase recorded
            cap_map = rp._capture_live_target(
                rt, fake_sc, tmp / "fake.sfc", rom,
                kind="map", target_id=0x23,
                entrance_overrides={}, exit_overrides={},
                anim_gap_frames=4, time_hour=12, phase_override=1,
                allow_room_warp=False, warp_quadrant=(0, 0),
                warp_fallback_entrance=0x2A, scratch_dir=tmp,
            )
            self.assertEqual(cap_map["entry_mode"], rp.DIAGNOSTIC_ENTRY_MODE)
            self.assertTrue(cap_map["diagnostic_only"])
            self.assertEqual(cap_map["overworld_phase"], 1)
            self.assertEqual(cap_map["target_lookup_source"], "rom_exit_table")
            self.assertEqual(cap_map["capture_mechanism"], "debug_overworld_load")
            self.assertTrue(any(w.get("addr") == "0x7EF3C5" and w.get("value") == "0x01" for w in cap_map["injected_writes"]))

            # 3) --allow-room-warp fallback -> diagnostic_injected + sprites_hidden=False
            def _fake_nf_capture(_rom, _rid, _qx, _qy, _ent, out_png):
                t0.save(out_png, format="PNG")
                return {"module": 0x07, "sub": 0x00}

            with mock.patch.object(rp.native_frame, "capture", side_effect=_fake_nf_capture):
                cap_warp = rp._capture_live_target(
                    rt, fake_sc, tmp / "fake.sfc", rom,
                    kind="room", target_id=0x09E,
                    entrance_overrides={}, exit_overrides={},
                    anim_gap_frames=4, time_hour=12, phase_override=None,
                    allow_room_warp=True, warp_quadrant=(0, 0),
                    warp_fallback_entrance=0x2A, scratch_dir=tmp,
                )
            self.assertEqual(cap_warp["entry_mode"], rp.DIAGNOSTIC_ENTRY_MODE)
            self.assertTrue(cap_warp["diagnostic_only"])
            self.assertEqual(cap_warp["capture_mechanism"], "native_frame_warp_fallback")
            self.assertFalse(cap_warp["runtime_meta"]["sprites_hidden"])

            rec_room, *_ = rp.evaluate_pair(
                kind="room", target_id=0x04A, render_img=t0, emu_img=cap_room["emu_t0"],
                runtime_meta=cap_room["runtime_meta"], entry_mode=cap_room["entry_mode"],
                diagnostic_only=cap_room["diagnostic_only"],
                target_lookup_source=cap_room["target_lookup_source"],
                capture_mechanism=cap_room["capture_mechanism"],
                injected_writes=cap_room["injected_writes"],
            )
            rec_warp, *_ = rp.evaluate_pair(
                kind="room", target_id=0x09E, render_img=t0, emu_img=cap_warp["emu_t0"],
                runtime_meta=cap_warp["runtime_meta"], entry_mode=cap_warp["entry_mode"],
                diagnostic_only=cap_warp["diagnostic_only"],
                capture_mechanism=cap_warp["capture_mechanism"],
                injected_writes=cap_warp["injected_writes"],
            )
            tape_m23, tape_m23_sha = self._make_temp_tape("tapes/map_0x23_cold_boot.json")
            rec_qual, *_ = rp.evaluate_pair(
                kind="map", target_id=0x23, render_img=t0, emu_img=t0,
                runtime_meta={"sprites_hidden": True, "hud_hidden": True},
                entry_mode=rp.QUALIFYING_ENTRY_MODE,
                rom_sha256=SYNTHETIC_ROM_SHA,
                input_tape=tape_m23,
                tape_sha256=tape_m23_sha,
                overworld_phase=2,
            )
            self.assertFalse(rec_room["baseline_eligible"])
            self.assertFalse(rec_warp["baseline_eligible"])
            self.assertTrue(rec_qual["baseline_eligible"])
            self.assertEqual(
                rec_qual["overworld_phase_applies_to"], rp.OVERWORLD_PHASE_APPLIES_TO
            )

            # All-diagnostic report is refused even with allow_partial=True
            with self.assertRaises(ValueError):
                rp.build_baseline_document({"results": [rec_room, rec_warp]}, allow_partial=True)

            # Mixed report fails without allow_partial, and strips diagnostic rows with allow_partial=True
            with self.assertRaises(ValueError):
                rp.build_baseline_document(
                    {"emulator_proof": rp.QUALIFYING_ENTRY_MODE, "results": [rec_qual, rec_room, rec_warp]},
                    allow_partial=False,
                )
            doc_partial = rp.build_baseline_document(
                {"emulator_proof": rp.QUALIFYING_ENTRY_MODE, "results": [rec_qual, rec_room, rec_warp]},
                allow_partial=True,
            )
            self.assertEqual(list(doc_partial["entries"].keys()), ["map:0x23"])
            self.assertEqual(doc_partial["rom_sha256"], SYNTHETIC_ROM_SHA)
            self.assertEqual(doc_partial["entries"]["map:0x23"]["overworld_phase"], 2)
            self.assertEqual(
                doc_partial["entries"]["map:0x23"]["overworld_phase_applies_to"],
                rp.OVERWORLD_PHASE_APPLIES_TO,
            )
            self.assertEqual(doc_partial["entries"]["map:0x23"]["rom_sha256"], SYNTHETIC_ROM_SHA)
            self.assertEqual(
                doc_partial["entries"]["map:0x23"]["input_tape"],
                tape_m23,
            )
            self.assertEqual(doc_partial["entries"]["map:0x23"]["tape_sha256"], tape_m23_sha)
            self.assertEqual(len(doc_partial["excluded_diagnostic_targets"]), 2)

            # validate_baseline_doc rejects hand-edited diagnostic / warp entries
            tape_r4a, _ = self._make_temp_tape("tapes/room_0x04A.json")
            tape_r9e, _ = self._make_temp_tape("tapes/room_0x09E.json")
            bad_base = {
                "schema": rp.SCHEMA_BASELINE,
                "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
                "entries": {
                    "room:0x04A": {
                        "mismatch_pct": 0.0,
                        "classification": "match",
                        "entry_mode": "diagnostic_injected",
                        "rom_sha256": SYNTHETIC_ROM_SHA,
                        "input_tape": tape_r4a,
                    }
                },
            }
            with self.assertRaises(ValueError):
                rp.validate_baseline_doc(bad_base)
            bad_warp_base = {
                "schema": rp.SCHEMA_BASELINE,
                "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
                "entries": {
                    "room:0x09E": {
                        "mismatch_pct": 0.0,
                        "classification": "match",
                        "entry_mode": "cold_boot_earned",
                        "rom_sha256": SYNTHETIC_ROM_SHA,
                        "input_tape": tape_r9e,
                        "sprites_hidden": False,
                    }
                },
            }
            with self.assertRaises(ValueError):
                rp.validate_baseline_doc(bad_warp_base)

    def test_invoke_oracle_render_passes_overworld_phase(self) -> None:
        seen_cmds: list[list[str]] = []

        def _fake_run(cmd, **_kwargs):
            seen_cmds.append(list(cmd))
            for arg in cmd:
                if arg.startswith("--out="):
                    p = Path(arg.split("=", 1)[1])
                    Image.new("RGB", (8, 8), (0, 0, 0)).save(p, format="PNG")
                elif arg.startswith("--output="):
                    p = Path(arg.split("=", 1)[1])
                    Image.new("RGB", (8, 8), (0, 0, 0)).save(p, format="PNG")
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            rom_p = tmp / "fake.sfc"
            with mock.patch.object(rp.subprocess, "run", side_effect=_fake_run):
                cmd_p2 = rp.invoke_oracle_render(
                    kind="map", target_id=0x23, render_rom=rom_p,
                    out_png=tmp / "m23_p2.png", overworld_phase=2,
                )
                cmd_p0 = rp.invoke_oracle_render(
                    kind="map", target_id=0x00, render_rom=rom_p,
                    out_png=tmp / "m00_p0.png", overworld_phase=0,
                )
                cmd_none = rp.invoke_oracle_render(
                    kind="map", target_id=0x23, render_rom=rom_p,
                    out_png=tmp / "m23_none.png", overworld_phase=None,
                )
                cmd_room = rp.invoke_oracle_render(
                    kind="room", target_id=0x04A, render_rom=rom_p,
                    out_png=tmp / "r04a.png", graphics_entrance=0x26, overworld_phase=2,
                )
                with self.assertRaises(ValueError):
                    rp.invoke_oracle_render(
                        kind="map", target_id=0x23, render_rom=rom_p,
                        out_png=tmp / "m23_bad.png", overworld_phase=3,
                    )

            self.assertIn("overworld-render", cmd_p2)
            self.assertIn("--screen=0x23", cmd_p2)
            self.assertIn("--phase=2", cmd_p2)
            self.assertIn("--phase=0", cmd_p0)
            self.assertFalse(any(a.startswith("--phase=") for a in cmd_none))
            self.assertIn("dungeon-render", cmd_room)
            self.assertIn("--graphics-entrance=0x26", cmd_room)
            self.assertFalse(any(a.startswith("--phase=") for a in cmd_room))
            self.assertEqual(len(seen_cmds), 4)

    def test_heat_png_and_four_panel_sheets_meet_spec(self) -> None:
        render = _make_patterned_image(256, 224, PALETTE_A)
        emu = _make_patterned_image(256, 224, PALETTE_B)
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            rec, ar, ae, ht = rp.evaluate_pair(
                kind="room", target_id=0x09E, render_img=render, emu_img=emu, out_dir=out_dir
            )
            self.assertTrue(Path(rec["artifacts"]["heat_png"]).is_file())
            detail = rp.build_target_four_panel_sheet(ar, ae, ht, rec, out_dir / "detail_4panel.png")
            with Image.open(detail) as d_im:
                # Two panels side-by-side each >= 768px wide
                self.assertGreaterEqual(d_im.size[0], 2 * 768)
                self.assertGreaterEqual(d_im.size[1], 2 * 672)

            summary = rp.summarize_results([rec, rec, rec])
            worst = rp.build_worst_summary_sheet(
                [(rec, ar, ae, ht)] * 3, summary, out_dir / "worst_4panel.png", scale=2
            )
            with Image.open(worst) as w_im:
                self.assertGreaterEqual(w_im.size[0], 1536)
                # Verify ALTTP ROM-font banner drew non-background bright pixels (no getdata deprecation)
                banner_crop = w_im.crop((0, 0, w_im.size[0], 48)).convert("RGB")
                self.assertTrue(all(hi > 200 for _lo, hi in banner_crop.getextrema()))

    def test_baseline_ratchet_pass_regression_improvement_and_fail_closed(self) -> None:
        tape_r4a, tape_r4a_sha = self._make_temp_tape("tapes/room_0x04A_cold_boot.json")
        tape_m23, tape_m23_sha = self._make_temp_tape("tapes/map_0x23_cold_boot.json")
        results_base = [
            {
                "key": "room:0x04A",
                "kind": "room",
                "id": "0x04A",
                "mismatch_pct": 5.0,
                "classification": "editor_render_wrong",
                "subreason": "palette_mismatch",
                "entry_mode": rp.QUALIFYING_ENTRY_MODE,
                "rom_sha256": SYNTHETIC_ROM_SHA,
                "input_tape": tape_r4a,
                "tape_sha256": tape_r4a_sha,
            },
            {
                "key": "map:0x23",
                "kind": "map",
                "id": "0x23",
                "mismatch_pct": 1.2,
                "classification": "expected",
                "subreason": "animation",
                "entry_mode": rp.QUALIFYING_ENTRY_MODE,
                "rom_sha256": SYNTHETIC_ROM_SHA,
                "input_tape": tape_m23,
                "tape_sha256": tape_m23_sha,
            },
        ]
        base_doc = rp.build_baseline_document(
            {
                "rom_sha256": SYNTHETIC_ROM_SHA,
                "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
                "results": results_base,
            },
            tolerance_pct=0.5,
        )
        self.assertEqual(base_doc["schema"], rp.SCHEMA_BASELINE)

        # Within tolerance -> PASS
        r_ok = rp.evaluate_ratchet(
            [
                {"key": "room:0x04A", "mismatch_pct": 5.4, "classification": "editor_render_wrong"},
                {"key": "map:0x23", "mismatch_pct": 1.5, "classification": "expected"},
            ],
            base_doc,
        )
        self.assertTrue(r_ok["ok"])

        # Mismatch % regression past cap -> FAIL
        r_pct = rp.evaluate_ratchet(
            [{"key": "room:0x04A", "mismatch_pct": 6.2, "classification": "editor_render_wrong"}],
            base_doc,
        )
        self.assertFalse(r_pct["ok"])
        self.assertEqual(r_pct["regression_count"], 1)

        # Classification severity regression (expected -> editor_render_wrong) at same % -> FAIL
        r_cls = rp.evaluate_ratchet(
            [{"key": "map:0x23", "mismatch_pct": 1.2, "classification": "editor_render_wrong"}],
            base_doc,
        )
        self.assertFalse(r_cls["ok"])
        self.assertEqual(r_cls["regression_count"], 1)

        # Unbaselined editor_render_wrong -> FAIL
        r_new = rp.evaluate_ratchet(
            [{"key": "room:0x05F", "mismatch_pct": 3.0, "classification": "editor_render_wrong"}],
            base_doc,
        )
        self.assertFalse(r_new["ok"])
        self.assertEqual(r_new["new_failure_count"], 1)

        # Improvement reported cleanly
        r_imp = rp.evaluate_ratchet(
            [{"key": "room:0x04A", "mismatch_pct": 0.0, "classification": "match"}],
            base_doc,
        )
        self.assertTrue(r_imp["ok"])
        self.assertEqual(r_imp["improved_count"], 1)

        # --strict rejects baselined editor_render_wrong
        r_strict = rp.evaluate_ratchet(results_base, base_doc, strict=True)
        self.assertFalse(r_strict["ok"])
        self.assertEqual(r_strict["strict_failure_count"], 1)

        # Fail-closed on missing or corrupt baseline JSON
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "missing.json"
            with self.assertRaises(FileNotFoundError):
                rp.load_baseline(missing)
            bad = Path(td) / "bad.json"
            bad.write_text('{"schema": "wrong"}\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                rp.load_baseline(bad)

    def test_cli_pairs_json_end_to_end(self) -> None:
        render = _make_patterned_image(256, 224, PALETTE_A)
        emu_match = render.copy()
        emu_pal = _make_patterned_image(256, 224, PALETTE_B)
        emu_geom = _make_patterned_image(256, 224, PALETTE_A, alt_geom=True)
        emu_hole = render.copy()
        emu_hole.paste(Image.new("RGB", (48, 48), (0, 0, 0)), (32, 32))

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            render.save(tmp / "render.png")
            emu_match.save(tmp / "emu_match.png")
            emu_pal.save(tmp / "emu_pal.png")
            emu_geom.save(tmp / "emu_geom.png")
            emu_hole.save(tmp / "emu_hole.png")

            tape_04a, tape_04a_sha = self._make_temp_tape("tapes/room_0x04A_cold_boot.json")
            tape_0db, tape_0db_sha = self._make_temp_tape("tapes/room_0x0DB_cold_boot.json")
            tape_09e, tape_09e_sha = self._make_temp_tape("tapes/room_0x09E_cold_boot.json")
            tape_m23, tape_m23_sha = self._make_temp_tape("tapes/map_0x23_cold_boot.json")
            pairs_doc = {
                "rom_sha256": SYNTHETIC_ROM_SHA,
                "pairs": [
                    {
                        "kind": "room",
                        "id": "0x04A",
                        "render_png": "render.png",
                        "emu_png": "emu_match.png",
                        "entry_mode": rp.QUALIFYING_ENTRY_MODE,
                        "input_tape": tape_04a,
                        "tape_sha256": tape_04a_sha,
                    },
                    {
                        "kind": "room",
                        "id": "0x0DB",
                        "render_png": "render.png",
                        "emu_png": "emu_pal.png",
                        "entry_mode": rp.QUALIFYING_ENTRY_MODE,
                        "input_tape": tape_0db,
                        "tape_sha256": tape_0db_sha,
                    },
                    {
                        "kind": "room",
                        "id": "0x09E",
                        "render_png": "render.png",
                        "emu_png": "emu_geom.png",
                        "entry_mode": rp.QUALIFYING_ENTRY_MODE,
                        "input_tape": tape_09e,
                        "tape_sha256": tape_09e_sha,
                    },
                    {
                        "kind": "map",
                        "id": "0x23",
                        "render_png": "render.png",
                        "emu_png": "emu_hole.png",
                        "entry_mode": rp.QUALIFYING_ENTRY_MODE,
                        "input_tape": tape_m23,
                        "tape_sha256": tape_m23_sha,
                        "overworld_phase": 2,
                    },
                ],
            }
            pairs_path = tmp / "pairs.json"
            pairs_path.write_text(json.dumps(pairs_doc), encoding="utf-8")
            out_dir = tmp / "out"
            base_path = tmp / "baseline.json"

            # 1) --write-baseline refuses --pairs-json outright (exit nonzero, nothing written)
            with mock.patch("sys.stderr", new_callable=io.StringIO) as err_buf:
                rc_write = rp.main([
                    "--pairs-json", str(pairs_path),
                    "--out-dir", str(out_dir),
                    "--write-baseline", str(base_path),
                ])
            self.assertEqual(rc_write, 1)
            self.assertIn("--pairs-json", err_buf.getvalue())
            self.assertFalse(base_path.is_file())
            self.assertFalse((out_dir / "parity_report.json").is_file())

            # 2) Offline --pairs-json comparison + sheets + reports (without --write-baseline)
            with mock.patch("sys.stdout", new_callable=io.StringIO):
                rc_compare = rp.main([
                    "--pairs-json", str(pairs_path),
                    "--out-dir", str(out_dir),
                ])
            self.assertEqual(rc_compare, 1)  # unbaselined editor_render_wrong / rom_graphics_wrong
            self.assertTrue((out_dir / "parity_report.json").is_file())
            self.assertTrue((out_dir / "parity_report.md").is_file())
            self.assertTrue((out_dir / "worst_mismatches_4panel.png").is_file())
            rep = json.loads((out_dir / "parity_report.json").read_text(encoding="utf-8"))
            self.assertEqual(rep["summary"]["match_count"], 1)
            self.assertEqual(rep["summary"]["editor_render_wrong_count"], 2)
            self.assertEqual(rep["summary"]["rom_graphics_wrong_count"], 1)
            self.assertEqual(len(rep["sheets"]), 4)  # 1 summary + 3 per-target sheets

            # 3) Build a qualifying baseline via API, write it, and verify --baseline ratchet passes
            base_written = rp.build_baseline_document(rep)
            self.assertEqual(base_written["rom_sha256"], SYNTHETIC_ROM_SHA)
            self.assertEqual(base_written["emulator_proof"], rp.QUALIFYING_ENTRY_MODE)
            self.assertNotIn("stub", base_written)
            self.assertEqual(base_written["entries"]["map:0x23"]["overworld_phase"], 2)
            self.assertEqual(
                base_written["entries"]["map:0x23"]["overworld_phase_applies_to"],
                rp.OVERWORLD_PHASE_APPLIES_TO,
            )
            self.assertEqual(base_written["entries"]["map:0x23"]["rom_sha256"], SYNTHETIC_ROM_SHA)
            self.assertEqual(
                base_written["entries"]["map:0x23"]["input_tape"],
                tape_m23,
            )
            self.assertEqual(base_written["entries"]["map:0x23"]["tape_sha256"], tape_m23_sha)
            base_path.write_text(json.dumps(base_written, indent=2) + "\n", encoding="utf-8")

            with mock.patch("sys.stdout", new_callable=io.StringIO):
                rc_check = rp.main([
                    "--pairs-json", str(pairs_path),
                    "--baseline", str(base_path),
                ])
            self.assertEqual(rc_check, 0)

            # 4) Missing baseline fails closed -> exit 2
            with mock.patch("sys.stderr", new_callable=io.StringIO):
                rc_missing = rp.main([
                    "--pairs-json", str(pairs_path),
                    "--baseline", str(tmp / "no_such_baseline.json"),
                ])
            self.assertEqual(rc_missing, 2)

    def test_baseline_eligibility_allowlist_and_reviewer_probe(self) -> None:
        render = _make_patterned_image(256, 224, PALETTE_A)
        emu_match = render.copy()

        default_tape, default_tape_sha = self._make_temp_tape("tapes/run_01.json")
        qual_tape, qual_tape_sha = self._make_temp_tape("tapes/map_0x23_cold_boot.json")
        def _synthetic_row(
            key: str,
            *,
            entry_mode: Any,
            rom_sha256: Any = SYNTHETIC_ROM_SHA,
            input_tape: Any = default_tape,
            tape_sha256: Any = default_tape_sha,
            baseline_eligible: Any = True,
            injected_writes: Any = None,
        ) -> dict[str, Any]:
            kind, tid = key.split(":", 1)
            row: dict[str, Any] = {
                "key": key,
                "kind": kind,
                "id": tid,
                "mismatch_pct": 0.0,
                "classification": "match",
                "subreason": "within_threshold",
                "entry_mode": entry_mode,
                "baseline_eligible": baseline_eligible,
                "rom_sha256": rom_sha256,
                "input_tape": input_tape,
                "tape_sha256": tape_sha256,
            }
            if injected_writes is not None:
                row["injected_writes"] = injected_writes
            return row

        # 1) Reviewer probe (reviews/row358.md Finding 1):
        #    offline_pairs and made-up savestate_capture MUST be rejected even with
        #    valid rom_sha256, input_tape, and spoofed baseline_eligible=True.
        row_offline = _synthetic_row("room:0x04A", entry_mode="offline_pairs")
        row_savestate = _synthetic_row("room:0x05F", entry_mode="savestate_capture")
        row_unverified = _synthetic_row("room:0x056", entry_mode=rp.UNVERIFIED_OFFLINE_ENTRY_MODE)
        row_blank = _synthetic_row("room:0x0CA", entry_mode="")
        row_missing_mode = _synthetic_row("room:0x028", entry_mode=None)
        row_qual = _synthetic_row(
            "map:0x23",
            entry_mode=rp.QUALIFYING_ENTRY_MODE,
            rom_sha256=SYNTHETIC_ROM_SHA.upper(),
            input_tape=qual_tape,
            tape_sha256=qual_tape_sha,
        )
        for bad_row in (row_offline, row_savestate, row_unverified, row_blank, row_missing_mode):
            for allow_partial in (False, True):
                with self.assertRaises(ValueError):
                    rp.build_baseline_document(
                        {"rom_sha256": SYNTHETIC_ROM_SHA, "results": [bad_row]},
                        allow_partial=allow_partial,
                    )

        # Mixed report with allow-listed + offline_pairs + savestate_capture:
        # fails without --allow-partial-baseline, strips non-qualifying rows with allow_partial=True.
        mixed = [row_qual, row_offline, row_savestate]
        with self.assertRaises(ValueError):
            rp.build_baseline_document(
                {"rom_sha256": SYNTHETIC_ROM_SHA, "emulator_proof": rp.QUALIFYING_ENTRY_MODE, "results": mixed},
                allow_partial=False,
            )
        doc_mixed = rp.build_baseline_document(
            {"rom_sha256": SYNTHETIC_ROM_SHA, "emulator_proof": rp.QUALIFYING_ENTRY_MODE, "results": mixed},
            allow_partial=True,
        )
        self.assertEqual(list(doc_mixed["entries"].keys()), ["map:0x23"])
        self.assertEqual(doc_mixed["entries"]["map:0x23"]["rom_sha256"], SYNTHETIC_ROM_SHA)
        self.assertEqual(len(doc_mixed["excluded_diagnostic_targets"]), 2)

        # 2) cold_boot_earned still requires valid 64-hex rom_sha256, non-empty input_tape,
        #    and zero injected_writes; mismatching report vs record SHA-256 is rejected.
        bad_provenance_rows = [
            _synthetic_row("room:0x04A", entry_mode=rp.QUALIFYING_ENTRY_MODE, rom_sha256=None),
            _synthetic_row("room:0x04A", entry_mode=rp.QUALIFYING_ENTRY_MODE, rom_sha256="synthetic-test-sha"),
            _synthetic_row("room:0x04A", entry_mode=rp.QUALIFYING_ENTRY_MODE, rom_sha256="a" * 63),
            _synthetic_row("room:0x04A", entry_mode=rp.QUALIFYING_ENTRY_MODE, rom_sha256="g" * 64),
            _synthetic_row("room:0x04A", entry_mode=rp.QUALIFYING_ENTRY_MODE, input_tape=None),
            _synthetic_row("room:0x04A", entry_mode=rp.QUALIFYING_ENTRY_MODE, input_tape="   "),
            _synthetic_row(
                "room:0x04A",
                entry_mode=rp.QUALIFYING_ENTRY_MODE,
                injected_writes=[{"addr": "0x7E0010", "value": "0x05"}],
            ),
        ]
        for bad_row in bad_provenance_rows:
            with self.assertRaises(ValueError):
                rp.build_baseline_document({"results": [bad_row]}, allow_partial=True)

        with self.assertRaises(ValueError):
            rp.build_baseline_document(
                {
                    "rom_sha256": SYNTHETIC_ROM_SHA_ALT,
                    "results": [_synthetic_row("room:0x04A", entry_mode=rp.QUALIFYING_ENTRY_MODE)],
                },
                allow_partial=True,
            )

        # 3) --pairs-json CLI default (omitted entry_mode -> unverified_offline) and made-up mode:
        #    comparison runs normally, but --write-baseline refuses (exit 1) and writes no file.
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            render.save(tmp / "render.png")
            emu_match.save(tmp / "emu_match.png")

            default_pairs = tmp / "default_pairs.json"
            default_pairs.write_text(
                json.dumps({
                    "rom_sha256": SYNTHETIC_ROM_SHA,
                    "pairs": [
                        {
                            "kind": "room",
                            "id": "0x04A",
                            "render_png": "render.png",
                            "emu_png": "emu_match.png",
                            "input_tape": "tapes/room_0x04A.json",
                        }
                    ],
                }),
                encoding="utf-8",
            )
            default_out = tmp / "default_report.json"
            with mock.patch("sys.stdout", new_callable=io.StringIO):
                rc_inspect = rp.main([
                    "--pairs-json", str(default_pairs),
                    "--out-json", str(default_out),
                ])
            self.assertEqual(rc_inspect, 0)
            rep_default = json.loads(default_out.read_text(encoding="utf-8"))
            self.assertEqual(rep_default["emulator_proof"], rp.UNVERIFIED_OFFLINE_ENTRY_MODE)
            self.assertEqual(rep_default["results"][0]["entry_mode"], rp.UNVERIFIED_OFFLINE_ENTRY_MODE)
            self.assertFalse(rep_default["results"][0]["baseline_eligible"])
            self.assertEqual(rep_default["summary"]["baseline_eligible_count"], 0)

            default_base = tmp / "default_base.json"
            with mock.patch("sys.stderr", new_callable=io.StringIO):
                rc_default_write = rp.main([
                    "--pairs-json", str(default_pairs),
                    "--write-baseline", str(default_base),
                ])
            self.assertEqual(rc_default_write, 1)
            self.assertFalse(default_base.is_file())

            made_up_pairs = tmp / "savestate_pairs.json"
            made_up_pairs.write_text(
                json.dumps({
                    "rom_sha256": SYNTHETIC_ROM_SHA,
                    "pairs": [
                        {
                            "kind": "room",
                            "id": "0x04A",
                            "render_png": "render.png",
                            "emu_png": "emu_match.png",
                            "entry_mode": "savestate_capture",
                            "input_tape": "tapes/room_0x04A.json",
                        }
                    ],
                }),
                encoding="utf-8",
            )
            made_up_base = tmp / "savestate_base.json"
            with mock.patch("sys.stderr", new_callable=io.StringIO):
                rc_made_up = rp.main([
                    "--pairs-json", str(made_up_pairs),
                    "--write-baseline", str(made_up_base),
                ])
            self.assertEqual(rc_made_up, 1)
            self.assertFalse(made_up_base.is_file())

        # 4) validate_baseline_doc enforces the same allow-list on hand-edited baselines.
        valid_tape, valid_tape_sha = self._make_temp_tape("tapes/room_0x04A_cold_boot.json")
        valid_entry = {
            "mismatch_pct": 0.0,
            "classification": "match",
            "entry_mode": rp.QUALIFYING_ENTRY_MODE,
            "rom_sha256": SYNTHETIC_ROM_SHA,
            "input_tape": valid_tape,
            "tape_sha256": valid_tape_sha,
        }
        valid_doc = {
            "schema": rp.SCHEMA_BASELINE,
            "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
            "rom_sha256": SYNTHETIC_ROM_SHA,
            "entries": {"room:0x04A": valid_entry},
        }
        self.assertIs(rp.validate_baseline_doc(valid_doc), valid_doc)

        invalid_mutations = [
            {"entry_mode": "offline_pairs"},
            {"entry_mode": rp.UNVERIFIED_OFFLINE_ENTRY_MODE},
            {"entry_mode": "savestate_capture"},
            {"entry_mode": None},
            {"rom_sha256": None},
            {"rom_sha256": "synthetic-test-sha"},
            {"rom_sha256": SYNTHETIC_ROM_SHA_ALT},
            {"input_tape": None},
            {"input_tape": "   "},
            {"injected_writes": [{"addr": "0x7E0010", "value": "0x05"}]},
        ]
        for mut in invalid_mutations:
            entry = dict(valid_entry)
            entry.update(mut)
            with self.assertRaises(ValueError):
                rp.validate_baseline_doc({
                    "schema": rp.SCHEMA_BASELINE,
                    "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
                    "rom_sha256": SYNTHETIC_ROM_SHA,
                    "entries": {"room:0x04A": entry},
                })

    def test_row367_spoof_manifest_and_proof_stub_hardening(self) -> None:
        """Regression test for reviews/row367.md + row367_probe.py (L381)."""
        help_norm = " ".join(rp.build_parser().format_help().split())
        self.assertIn("--write-baseline", help_norm)
        self.assertIn("--pairs-json", help_norm)
        self.assertIn("Refuses --pairs-json input outright", help_norm)

        render = _make_patterned_image(256, 224, PALETTE_A)
        emu_match = render.copy()

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            render.save(tmp / "render.png")
            emu_match.save(tmp / "emu.png")

            # 1) Exact CLI spoof manifest from reviews/row367.md Finding 1:
            #    --write-baseline must refuse --pairs-json outright (nonzero exit, nothing written),
            #    both with explicit path, --allow-partial-baseline, and --write-baseline --baseline.
            spoof_manifest = {
                "emulator_proof": "savestate_capture",
                "pairs": [
                    {
                        "kind": "room",
                        "id": "0x012",
                        "render_png": "render.png",
                        "emu_png": "emu.png",
                        "entry_mode": "cold_boot_earned",
                        "rom_sha256": "0" * 64,
                        "input_tape": "/nonexistent/none.tape",
                        "capture_mechanism": "savestate_load",
                    }
                ],
            }
            spoof_path = tmp / "spoof_pairs.json"
            spoof_path.write_text(json.dumps(spoof_manifest), encoding="utf-8")
            out_base_1 = tmp / "spoof_out_1.json"
            out_base_2 = tmp / "spoof_out_2.json"
            out_base_3 = tmp / "spoof_out_3.json"

            for argv, target in (
                (["--pairs-json", str(spoof_path), "--write-baseline", str(out_base_1)], out_base_1),
                (
                    [
                        "--pairs-json", str(spoof_path),
                        "--write-baseline", str(out_base_2),
                        "--allow-partial-baseline",
                    ],
                    out_base_2,
                ),
                (
                    ["--pairs-json", str(spoof_path), "--baseline", str(out_base_3), "--write-baseline"],
                    out_base_3,
                ),
            ):
                with mock.patch("sys.stderr", new_callable=io.StringIO) as err_buf:
                    rc = rp.main(argv)
                self.assertEqual(rc, 1)
                self.assertIn("--pairs-json", err_buf.getvalue())
                self.assertFalse(target.is_file())

            # 2) Direct writer hardening (reviews/row367_probe.py lines 26-31):
            #    non-empty build_baseline_document rejects bad top-level emulator_proof,
            #    truthy stub flags, non-qualifying capture_mechanism/emulator_proof,
            #    dict/str injected_writes, and truthy-string diagnostic_only.
            real_tape, real_tape_sha = self._make_temp_tape("tapes/room_0x012_cold_boot.json")
            qual_row = {
                "key": "room:0x012",
                "kind": "room",
                "id": "0x012",
                "mismatch_pct": 0.0,
                "classification": "match",
                "subreason": "within_threshold",
                "entry_mode": rp.QUALIFYING_ENTRY_MODE,
                "rom_sha256": SYNTHETIC_ROM_SHA,
                "input_tape": real_tape,
                "tape_sha256": real_tape_sha,
            }
            for bad_report_kw in (
                {"emulator_proof": "savestate_capture"},
                {"emulator_proof": "unrun_empty_stub"},
                {"emulator_proof": "offline_pairs"},
                {"emulator_proof": ""},
                {"stub": True},
                {"stub": "true"},
                {"stub": 1},
            ):
                rep_bad = {
                    "results": [dict(qual_row)],
                    "rom_sha256": SYNTHETIC_ROM_SHA,
                    "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
                }
                rep_bad.update(bad_report_kw)
                with self.assertRaises(ValueError):
                    rp.build_baseline_document(rep_bad)

            for bad_row_kw in (
                {"capture_mechanism": "savestate_load"},
                {"emulator_proof": "savestate"},
                {"injected_writes": {"a": 1}},
                {"injected_writes": "0x7EF3C5=2"},
                {"injected_writes": 1},
                {"diagnostic_only": "true"},
            ):
                row_bad = dict(qual_row)
                row_bad.update(bad_row_kw)
                for allow_partial in (False, True):
                    with self.assertRaises(ValueError):
                        rp.build_baseline_document(
                            {"results": [row_bad], "rom_sha256": SYNTHETIC_ROM_SHA},
                            allow_partial=allow_partial,
                        )

            # evaluate_pair also marks dict/str injected_writes and truthy-string diagnostic_only
            # as diagnostic_only=True and baseline_eligible=False.
            rec_dict_inj, *_ = rp.evaluate_pair(
                kind="room", target_id=0x012, render_img=render, emu_img=emu_match,
                entry_mode=rp.QUALIFYING_ENTRY_MODE,
                rom_sha256=SYNTHETIC_ROM_SHA,
                input_tape=real_tape,
                tape_sha256=real_tape_sha,
                injected_writes={"a": 1},
            )
            self.assertTrue(rec_dict_inj["diagnostic_only"])
            self.assertFalse(rec_dict_inj["baseline_eligible"])

            rec_str_diag, *_ = rp.evaluate_pair(
                kind="room", target_id=0x012, render_img=render, emu_img=emu_match,
                entry_mode=rp.QUALIFYING_ENTRY_MODE,
                rom_sha256=SYNTHETIC_ROM_SHA,
                input_tape=real_tape,
                tape_sha256=real_tape_sha,
                diagnostic_only="true",
            )
            self.assertTrue(rec_str_diag["diagnostic_only"])
            self.assertFalse(rec_str_diag["baseline_eligible"])

            # 3) load_baseline / validate_baseline_doc hand-edit spoof (reviews/row367_probe.py lines 32-38):
            #    non-empty baseline requires emulator_proof == "cold_boot_earned" and no truthy stub flag,
            #    and rejects dict/str injected_writes, truthy-string diagnostic_only, and savestate metadata.
            stub_doc = {
                "schema": rp.SCHEMA_BASELINE,
                "stub": True,
                "emulator_proof": "unrun_empty_stub",
                "rom_sha256": None,
                "entries": {},
            }
            stub_file = tmp / "empty_stub_baseline.json"
            stub_file.write_text(json.dumps(stub_doc), encoding="utf-8")

            # Control: empty stub baseline with no entries still loads cleanly.
            loaded_stub = rp.load_baseline(stub_file)
            self.assertTrue(loaded_stub.get("stub"))
            self.assertEqual(loaded_stub["emulator_proof"], "unrun_empty_stub")
            self.assertEqual(loaded_stub["entries"], {})

            hand_edit_spoof = {
                "schema": rp.SCHEMA_BASELINE,
                "stub": True,
                "emulator_proof": "savestate_capture",
                "rom_sha256": None,
                "entries": {
                    "room:0x012": {
                        "mismatch_pct": 0.0,
                        "classification": "match",
                        "entry_mode": "cold_boot_earned",
                        "rom_sha256": SYNTHETIC_ROM_SHA,
                        "input_tape": "x",
                        "capture_mechanism": "savestate",
                        "emulator_proof": "savestate",
                    }
                },
            }
            hand_edit_file = tmp / "hand_edit_spoof.json"
            hand_edit_file.write_text(json.dumps(hand_edit_spoof), encoding="utf-8")
            with self.assertRaises(ValueError):
                rp.validate_baseline_doc(hand_edit_spoof)
            with self.assertRaises(ValueError):
                rp.load_baseline(hand_edit_file)

            good_entry = {
                "mismatch_pct": 0.0,
                "classification": "match",
                "entry_mode": rp.QUALIFYING_ENTRY_MODE,
                "rom_sha256": SYNTHETIC_ROM_SHA,
                "input_tape": real_tape,
                "tape_sha256": real_tape_sha,
            }
            for bad_top in (
                {"schema": rp.SCHEMA_BASELINE, "rom_sha256": SYNTHETIC_ROM_SHA, "entries": {"room:0x012": good_entry}},
                {
                    "schema": rp.SCHEMA_BASELINE,
                    "emulator_proof": "unrun_empty_stub",
                    "rom_sha256": SYNTHETIC_ROM_SHA,
                    "entries": {"room:0x012": good_entry},
                },
                {
                    "schema": rp.SCHEMA_BASELINE,
                    "emulator_proof": "savestate_capture",
                    "rom_sha256": SYNTHETIC_ROM_SHA,
                    "entries": {"room:0x012": good_entry},
                },
                {
                    "schema": rp.SCHEMA_BASELINE,
                    "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
                    "stub": True,
                    "rom_sha256": SYNTHETIC_ROM_SHA,
                    "entries": {"room:0x012": good_entry},
                },
                {
                    "schema": rp.SCHEMA_BASELINE,
                    "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
                    "stub": "true",
                    "rom_sha256": SYNTHETIC_ROM_SHA,
                    "entries": {"room:0x012": good_entry},
                },
            ):
                bad_file = tmp / "bad_top_baseline.json"
                bad_file.write_text(json.dumps(bad_top), encoding="utf-8")
                with self.assertRaises(ValueError):
                    rp.load_baseline(bad_file)

            for bad_entry_mut in (
                {"injected_writes": {"a": 1}},
                {"injected_writes": "0x7EF3C5=2"},
                {"diagnostic_only": "true"},
                {"capture_mechanism": "savestate"},
                {"emulator_proof": "savestate"},
            ):
                mut_entry = dict(good_entry)
                mut_entry.update(bad_entry_mut)
                with self.assertRaises(ValueError):
                    rp.validate_baseline_doc({
                        "schema": rp.SCHEMA_BASELINE,
                        "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
                        "rom_sha256": SYNTHETIC_ROM_SHA,
                        "entries": {"room:0x012": mut_entry},
                    })

            # Control: non-empty baseline with emulator_proof="cold_boot_earned" and stub=False loads.
            valid_nonempty = {
                "schema": rp.SCHEMA_BASELINE,
                "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
                "stub": False,
                "rom_sha256": SYNTHETIC_ROM_SHA,
                "entries": {"room:0x012": good_entry},
            }
            valid_file = tmp / "valid_nonempty_baseline.json"
            valid_file.write_text(json.dumps(valid_nonempty), encoding="utf-8")
            self.assertEqual(rp.load_baseline(valid_file)["emulator_proof"], rp.QUALIFYING_ENTRY_MODE)

    def test_builder_and_loader_require_cold_boot_earned_emulator_proof(self) -> None:
        """L391 item (3): non-empty builder & loader require top-level emulator_proof=='cold_boot_earned'."""
        real_tape, real_tape_sha = self._make_temp_tape("tapes/room_0x012_cold_boot.json")
        qual_row = {
            "key": "room:0x012",
            "kind": "room",
            "id": "0x012",
            "mismatch_pct": 0.0,
            "classification": "match",
            "subreason": "within_threshold",
            "entry_mode": rp.QUALIFYING_ENTRY_MODE,
            "rom_sha256": SYNTHETIC_ROM_SHA,
            "input_tape": real_tape,
            "tape_sha256": real_tape_sha,
        }

        # Failing example 1 (builder): report with missing or None emulator_proof must be refused.
        for bad_report in (
            {"rom_sha256": SYNTHETIC_ROM_SHA, "results": [dict(qual_row)]},
            {"rom_sha256": SYNTHETIC_ROM_SHA, "emulator_proof": None, "results": [dict(qual_row)]},
        ):
            with self.assertRaises(ValueError) as exc:
                rp.build_baseline_document(bad_report)
            self.assertIn("emulator_proof", str(exc.exception))

        # Control (builder): report with emulator_proof == "cold_boot_earned" passes.
        good_doc = rp.build_baseline_document({
            "rom_sha256": SYNTHETIC_ROM_SHA,
            "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
            "results": [dict(qual_row)],
        })
        self.assertEqual(good_doc["emulator_proof"], rp.QUALIFYING_ENTRY_MODE)
        self.assertIn("room:0x012", good_doc["entries"])

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            # Failing example 2 (load_baseline): non-empty baseline JSON without emulator_proof
            # (omitted or null) must be refused.
            for idx, mut in enumerate(("omit", None)):
                bad_doc = json.loads(json.dumps(good_doc))
                if mut == "omit":
                    bad_doc.pop("emulator_proof", None)
                else:
                    bad_doc["emulator_proof"] = None
                bad_path = tmp / f"missing_proof_{idx}.json"
                bad_path.write_text(json.dumps(bad_doc), encoding="utf-8")
                with self.assertRaises(ValueError) as exc:
                    rp.load_baseline(bad_path)
                self.assertIn("emulator_proof", str(exc.exception))

            # Control (load_baseline): valid cold_boot_earned baseline loads cleanly.
            good_path = tmp / "valid_cold_boot_baseline.json"
            good_path.write_text(json.dumps(good_doc), encoding="utf-8")
            loaded = rp.load_baseline(good_path)
            self.assertEqual(loaded["emulator_proof"], rp.QUALIFYING_ENTRY_MODE)
            self.assertIn("room:0x012", loaded["entries"])

    def test_builder_and_loader_verify_input_tape_hash_and_nonzero_rom_sha(self) -> None:
        """L418: builder & loader verify input_tape exists, tape_sha256 matches, and rom_sha256 != 0*64."""
        render = _make_patterned_image(256, 224, PALETTE_A)
        emu_match = render.copy()
        zero_sha = "0" * 64
        wrong_sha = hashlib.sha256(b"different-tape-bytes").hexdigest()

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            tape_file = tmp / "tapes" / "room_0x012_cold_boot.json"
            tape_file.parent.mkdir(parents=True, exist_ok=True)
            tape_bytes = b'{"tape": [["Right", 12], ["A", 2]]}\n'
            tape_file.write_bytes(tape_bytes)
            tape_sha = hashlib.sha256(tape_bytes).hexdigest()

            def _make_row(
                *,
                rom_sha: Any = SYNTHETIC_ROM_SHA,
                input_tape: Any = str(tape_file),
                tape_sha256: Any = tape_sha,
                include_tape_sha: bool = True,
            ) -> dict[str, Any]:
                row: dict[str, Any] = {
                    "key": "room:0x012",
                    "kind": "room",
                    "id": "0x012",
                    "mismatch_pct": 0.0,
                    "classification": "match",
                    "subreason": "within_threshold",
                    "entry_mode": rp.QUALIFYING_ENTRY_MODE,
                    "rom_sha256": rom_sha,
                    "input_tape": input_tape,
                }
                if include_tape_sha:
                    row["tape_sha256"] = tape_sha256
                return row

            def _make_report(row: dict[str, Any], *, report_sha: Any = SYNTHETIC_ROM_SHA) -> dict[str, Any]:
                rep: dict[str, Any] = {
                    "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
                    "results": [row],
                }
                if report_sha is not None:
                    rep["rom_sha256"] = report_sha
                return rep

            # Control 1 (builder + loader): real temp tape + matching tape_sha256 + valid rom_sha256 passes.
            good_doc = rp.build_baseline_document(
                _make_report(_make_row(tape_sha256=tape_sha.upper()))
            )
            self.assertEqual(good_doc["rom_sha256"], SYNTHETIC_ROM_SHA)
            self.assertEqual(good_doc["entries"]["room:0x012"]["input_tape"], str(tape_file))
            self.assertEqual(good_doc["entries"]["room:0x012"]["tape_sha256"], tape_sha)
            good_path = tmp / "valid_baseline.json"
            good_path.write_text(json.dumps(good_doc), encoding="utf-8")
            loaded_good = rp.load_baseline(good_path)
            self.assertEqual(loaded_good["entries"]["room:0x012"]["tape_sha256"], tape_sha)

            # Control 2: record without tape_sha256 still passes when input_tape exists, and builder records its sha.
            no_sha_doc = rp.build_baseline_document(
                _make_report(_make_row(include_tape_sha=False))
            )
            self.assertEqual(no_sha_doc["entries"]["room:0x012"]["tape_sha256"], tape_sha)

            # Control 3: load_baseline accepts relative input_tape resolved against baseline dir without tape_sha256.
            rel_doc = json.loads(json.dumps(good_doc))
            rel_doc["entries"]["room:0x012"]["input_tape"] = "tapes/room_0x012_cold_boot.json"
            rel_doc["entries"]["room:0x012"].pop("tape_sha256", None)
            rel_path = tmp / "rel_baseline.json"
            rel_path.write_text(json.dumps(rel_doc), encoding="utf-8")
            loaded_rel = rp.load_baseline(rel_path)
            self.assertEqual(loaded_rel["entries"]["room:0x012"]["input_tape"], "tapes/room_0x012_cold_boot.json")

            # Failing example 1: missing / nonexistent input_tape or directory path refused in builder and loader.
            for bad_tape in ("/nonexistent/room_0x012_tape.json", str(tmp)):
                for allow_partial in (False, True):
                    with self.assertRaises(ValueError) as exc:
                        rp.build_baseline_document(
                            _make_report(_make_row(input_tape=bad_tape, include_tape_sha=False)),
                            allow_partial=allow_partial,
                        )
                    self.assertIn("input_tape", str(exc.exception))

                bad_doc = json.loads(json.dumps(good_doc))
                bad_doc["entries"]["room:0x012"]["input_tape"] = bad_tape
                bad_path = tmp / "missing_tape_baseline.json"
                bad_path.write_text(json.dumps(bad_doc), encoding="utf-8")
                with self.assertRaises(ValueError) as exc:
                    rp.load_baseline(bad_path)
                self.assertIn("input_tape", str(exc.exception))

            # Failing example 2: tape_sha256 mismatch or invalid/all-zero tape_sha256 refused in builder and loader.
            for bad_tsha in (wrong_sha, zero_sha, "not-a-sha", ""):
                for allow_partial in (False, True):
                    with self.assertRaises(ValueError) as exc:
                        rp.build_baseline_document(
                            _make_report(_make_row(tape_sha256=bad_tsha)),
                            allow_partial=allow_partial,
                        )
                    self.assertIn("tape_sha256", str(exc.exception))

                bad_doc = json.loads(json.dumps(good_doc))
                bad_doc["entries"]["room:0x012"]["tape_sha256"] = bad_tsha
                bad_path = tmp / "bad_tape_sha_baseline.json"
                bad_path.write_text(json.dumps(bad_doc), encoding="utf-8")
                with self.assertRaises(ValueError) as exc:
                    rp.load_baseline(bad_path)
                self.assertIn("tape_sha256", str(exc.exception))

            # Failing example 3: all-zero rom_sha256 refused in builder and loader (record, report, and empty doc).
            for rec_sha, rep_sha in (
                (zero_sha, zero_sha),
                (zero_sha, None),
                (None, zero_sha),
                (zero_sha, SYNTHETIC_ROM_SHA),
            ):
                with self.assertRaises(ValueError) as exc:
                    rp.build_baseline_document(
                        _make_report(_make_row(rom_sha=rec_sha), report_sha=rep_sha)
                    )
                self.assertIn("rom_sha256", str(exc.exception))

            with self.assertRaises(ValueError) as exc:
                rp.build_baseline_document({"rom_sha256": zero_sha, "results": []})
            self.assertIn("rom_sha256", str(exc.exception))

            for doc_sha, entry_sha in ((zero_sha, zero_sha), (None, zero_sha)):
                bad_doc = json.loads(json.dumps(good_doc))
                bad_doc["rom_sha256"] = doc_sha
                bad_doc["entries"]["room:0x012"]["rom_sha256"] = entry_sha
                bad_path = tmp / "zero_rom_sha_baseline.json"
                bad_path.write_text(json.dumps(bad_doc), encoding="utf-8")
                with self.assertRaises(ValueError) as exc:
                    rp.load_baseline(bad_path)
                self.assertIn("rom_sha256", str(exc.exception))

            empty_zero_doc = {
                "schema": rp.SCHEMA_BASELINE,
                "stub": True,
                "emulator_proof": "unrun_empty_stub",
                "rom_sha256": zero_sha,
                "entries": {},
            }
            empty_zero_path = tmp / "empty_zero_rom_sha.json"
            empty_zero_path.write_text(json.dumps(empty_zero_doc), encoding="utf-8")
            with self.assertRaises(ValueError) as exc:
                rp.load_baseline(empty_zero_path)
            self.assertIn("rom_sha256", str(exc.exception))

            # Failing example 4: tampering with or deleting the tape file after baseline creation fails load_baseline.
            tape_file.write_bytes(b'{"tape": [["Left", 4]]}\n')
            with self.assertRaises(ValueError) as exc:
                rp.load_baseline(good_path)
            self.assertIn("tape_sha256", str(exc.exception))

            tape_file.unlink()
            with self.assertRaises(ValueError) as exc:
                rp.load_baseline(good_path)
            self.assertIn("input_tape", str(exc.exception))

            # evaluate_pair reflects the same evidence rules on baseline_eligible.
            fresh_tape, fresh_sha = self._make_temp_tape("tapes/eval_pair.json")
            rec_ok, *_ = rp.evaluate_pair(
                kind="room", target_id=0x012, render_img=render, emu_img=emu_match,
                entry_mode=rp.QUALIFYING_ENTRY_MODE,
                rom_sha256=SYNTHETIC_ROM_SHA,
                input_tape=fresh_tape,
                tape_sha256=fresh_sha,
            )
            self.assertTrue(rec_ok["baseline_eligible"])
            for kw in (
                {"rom_sha256": zero_sha, "input_tape": fresh_tape, "tape_sha256": fresh_sha},
                {"rom_sha256": SYNTHETIC_ROM_SHA, "input_tape": "/nonexistent/tape.json"},
                {"rom_sha256": SYNTHETIC_ROM_SHA, "input_tape": fresh_tape, "tape_sha256": wrong_sha},
            ):
                rec_bad, *_ = rp.evaluate_pair(
                    kind="room", target_id=0x012, render_img=render, emu_img=emu_match,
                    entry_mode=rp.QUALIFYING_ENTRY_MODE,
                    **kw,
                )
                self.assertFalse(rec_bad["baseline_eligible"])

    def test_relative_tape_refuses_cwd_and_repo_root_while_accepting_base_dir(self) -> None:
        """L449: relative input_tape resolves against base_dir only, never CWD or REPO_ROOT."""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            base_dir = tmp / "baseline_dir"
            cwd_dir = tmp / "working_dir"
            base_dir.mkdir()
            cwd_dir.mkdir()

            cwd_tape = cwd_dir / "tapes" / "cwd_only.json"
            cwd_tape.parent.mkdir(parents=True, exist_ok=True)
            cwd_tape.write_bytes(b'{"tape": [["Right", 6]]}\n')
            cwd_sha = hashlib.sha256(cwd_tape.read_bytes()).hexdigest()

            base_tape = base_dir / "tapes" / "base_only.json"
            base_tape.parent.mkdir(parents=True, exist_ok=True)
            base_tape.write_bytes(b'{"tape": [["Up", 8]]}\n')
            base_sha = hashlib.sha256(base_tape.read_bytes()).hexdigest()

            repo_rel = "Scripts/QA/render_parity.py"
            repo_abs = rp.REPO_ROOT / repo_rel
            self.assertTrue(repo_abs.is_file())
            repo_sha = hashlib.sha256(repo_abs.read_bytes()).hexdigest()

            render = _make_patterned_image()
            emu_match = render.copy()

            def _make_row(tape_val: str, tape_sha: str | None) -> dict[str, Any]:
                row: dict[str, Any] = {
                    "key": "room:0x012",
                    "kind": "room",
                    "id": "0x012",
                    "mismatch_pct": 0.0,
                    "classification": "match",
                    "subreason": "within_threshold",
                    "entry_mode": rp.QUALIFYING_ENTRY_MODE,
                    "rom_sha256": SYNTHETIC_ROM_SHA,
                    "input_tape": tape_val,
                }
                if tape_sha is not None:
                    row["tape_sha256"] = tape_sha
                return row

            def _make_baseline_doc(tape_val: str, tape_sha: str | None) -> dict[str, Any]:
                entry: dict[str, Any] = {
                    "mismatch_pct": 0.0,
                    "max_allowed_pct": 0.5,
                    "classification": "match",
                    "entry_mode": rp.QUALIFYING_ENTRY_MODE,
                    "rom_sha256": SYNTHETIC_ROM_SHA,
                    "input_tape": tape_val,
                }
                if tape_sha is not None:
                    entry["tape_sha256"] = tape_sha
                return {
                    "schema": rp.SCHEMA_BASELINE,
                    "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
                    "rom_sha256": SYNTHETIC_ROM_SHA,
                    "entries": {"room:0x012": entry},
                }

            prev_cwd = os.getcwd()
            try:
                os.chdir(cwd_dir)

                # Failing example 1: CWD-relative tape refused (with and without tape_sha256).
                for idx, tsha in enumerate((None, cwd_sha)):
                    doc = _make_baseline_doc("tapes/cwd_only.json", tsha)
                    bl_path = base_dir / f"cwd_ref_{idx}.json"
                    bl_path.write_text(json.dumps(doc), encoding="utf-8")
                    with self.assertRaises(ValueError) as exc:
                        rp.load_baseline(bl_path)
                    self.assertIn("input_tape", str(exc.exception))
                    with self.assertRaises(ValueError) as exc:
                        rp.validate_baseline_doc(doc)
                    self.assertIn("input_tape", str(exc.exception))

                    rep = {
                        "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
                        "rom_sha256": SYNTHETIC_ROM_SHA,
                        "results": [_make_row("tapes/cwd_only.json", tsha)],
                    }
                    with self.assertRaises(ValueError) as exc:
                        rp.build_baseline_document(rep, base_dir=base_dir)
                    self.assertIn("input_tape", str(exc.exception))
                    with self.assertRaises(ValueError) as exc:
                        rp.build_baseline_document(rep)
                    self.assertIn("input_tape", str(exc.exception))

                    for eval_base in (None, base_dir):
                        rec_bad, *_ = rp.evaluate_pair(
                            kind="room", target_id=0x012, render_img=render, emu_img=emu_match,
                            entry_mode=rp.QUALIFYING_ENTRY_MODE,
                            rom_sha256=SYNTHETIC_ROM_SHA,
                            input_tape="tapes/cwd_only.json",
                            tape_sha256=tsha,
                            base_dir=eval_base,
                        )
                        self.assertFalse(rec_bad["baseline_eligible"])
                        self.assertIn("input_tape", rec_bad["baseline_ineligible_reason"])

                # Failing example 2: REPO_ROOT-relative tape refused (with and without tape_sha256).
                for idx, tsha in enumerate((None, repo_sha)):
                    doc = _make_baseline_doc(repo_rel, tsha)
                    bl_path = base_dir / f"repo_ref_{idx}.json"
                    bl_path.write_text(json.dumps(doc), encoding="utf-8")
                    with self.assertRaises(ValueError) as exc:
                        rp.load_baseline(bl_path)
                    self.assertIn("input_tape", str(exc.exception))
                    with self.assertRaises(ValueError) as exc:
                        rp.validate_baseline_doc(doc)
                    self.assertIn("input_tape", str(exc.exception))

                    rep = {
                        "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
                        "rom_sha256": SYNTHETIC_ROM_SHA,
                        "results": [_make_row(repo_rel, tsha)],
                    }
                    with self.assertRaises(ValueError) as exc:
                        rp.build_baseline_document(rep, base_dir=base_dir)
                    self.assertIn("input_tape", str(exc.exception))
                    rec_repo, *_ = rp.evaluate_pair(
                        kind="room", target_id=0x012, render_img=render, emu_img=emu_match,
                        entry_mode=rp.QUALIFYING_ENTRY_MODE,
                        rom_sha256=SYNTHETIC_ROM_SHA,
                        input_tape=repo_rel,
                        tape_sha256=tsha,
                        base_dir=base_dir,
                    )
                    self.assertFalse(rec_repo["baseline_eligible"])

                # Control: baseline-relative tape still works while CWD is a different directory.
                for idx, tsha in enumerate((base_sha, None)):
                    doc_ok = _make_baseline_doc("tapes/base_only.json", tsha)
                    ok_path = base_dir / f"base_rel_ok_{idx}.json"
                    ok_path.write_text(json.dumps(doc_ok), encoding="utf-8")
                    loaded = rp.load_baseline(ok_path)
                    self.assertEqual(loaded["entries"]["room:0x012"]["input_tape"], "tapes/base_only.json")

                built_rel = rp.build_baseline_document(
                    {
                        "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
                        "rom_sha256": SYNTHETIC_ROM_SHA,
                        "results": [_make_row("tapes/base_only.json", base_sha)],
                    },
                    base_dir=base_dir,
                )
                self.assertEqual(built_rel["entries"]["room:0x012"]["input_tape"], "tapes/base_only.json")
                self.assertEqual(built_rel["entries"]["room:0x012"]["tape_sha256"], base_sha)

                rec_rel, *_ = rp.evaluate_pair(
                    kind="room", target_id=0x012, render_img=render, emu_img=emu_match,
                    entry_mode=rp.QUALIFYING_ENTRY_MODE,
                    rom_sha256=SYNTHETIC_ROM_SHA,
                    input_tape="tapes/base_only.json",
                    tape_sha256=base_sha,
                    base_dir=base_dir,
                )
                self.assertTrue(rec_rel["baseline_eligible"])

                rec_abs, *_ = rp.evaluate_pair(
                    kind="room", target_id=0x012, render_img=render, emu_img=emu_match,
                    entry_mode=rp.QUALIFYING_ENTRY_MODE,
                    rom_sha256=SYNTHETIC_ROM_SHA,
                    input_tape=str(base_tape),
                    tape_sha256=base_sha,
                )
                self.assertTrue(rec_abs["baseline_eligible"])
            finally:
                os.chdir(prev_cwd)

    def test_contact_sheet_tape_path_alias_feeds_baseline_and_rejects_conflict(self) -> None:
        """L449: contact-sheet tape_path feeds render_parity baselines; conflicts fail closed."""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            tape_dir = tmp / "tapes"
            tape_dir.mkdir()
            tape_a = tape_dir / "contact_a.json"
            tape_b = tape_dir / "contact_b.json"
            tape_a.write_bytes(b'{"tape": [["Start", 10], ["A", 4]]}\n')
            tape_b.write_bytes(b'{"tape": [["Start", 10], ["B", 4]]}\n')
            sha_a = hashlib.sha256(tape_a.read_bytes()).hexdigest()
            sha_b = hashlib.sha256(tape_b.read_bytes()).hexdigest()

            render = _make_patterned_image()
            emu_match = render.copy()
            render.save(tmp / "render.png")
            emu_match.save(tmp / "emu.png")

            # 1) build_baseline_document accepts contact-sheet tape_path (absolute and base_dir-relative)
            # and emits canonical input_tape + tape_sha256.
            for tape_val, bdir in ((str(tape_a), None), ("tapes/contact_a.json", tmp)):
                rep_alias = {
                    "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
                    "rom_sha256": SYNTHETIC_ROM_SHA,
                    "results": [
                        {
                            "key": "room:0x012",
                            "kind": "room",
                            "id": "0x012",
                            "mismatch_pct": 0.0,
                            "classification": "match",
                            "subreason": "within_threshold",
                            "entry_mode": rp.QUALIFYING_ENTRY_MODE,
                            "rom_sha256": SYNTHETIC_ROM_SHA,
                            "tape_path": tape_val,
                            "tape_sha256": sha_a,
                        }
                    ],
                }
                built = rp.build_baseline_document(rep_alias, base_dir=bdir)
                entry = built["entries"]["room:0x012"]
                self.assertEqual(entry["input_tape"], tape_val)
                self.assertEqual(entry["tape_sha256"], sha_a)
                self.assertNotIn("tape_path", entry)

            # 2) load_baseline / validate_baseline_doc accepts tape_path, enforces sha256, and rejects conflicts.
            bl_alias = {
                "schema": rp.SCHEMA_BASELINE,
                "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
                "rom_sha256": SYNTHETIC_ROM_SHA,
                "entries": {
                    "room:0x012": {
                        "mismatch_pct": 0.0,
                        "max_allowed_pct": 0.5,
                        "classification": "match",
                        "entry_mode": rp.QUALIFYING_ENTRY_MODE,
                        "rom_sha256": SYNTHETIC_ROM_SHA,
                        "tape_path": "tapes/contact_a.json",
                        "tape_sha256": sha_a,
                    }
                },
            }
            bl_alias_path = tmp / "alias_baseline.json"
            bl_alias_path.write_text(json.dumps(bl_alias), encoding="utf-8")
            loaded_alias = rp.load_baseline(bl_alias_path)
            self.assertEqual(loaded_alias["entries"]["room:0x012"]["tape_path"], "tapes/contact_a.json")

            bl_bad_sha = json.loads(json.dumps(bl_alias))
            bl_bad_sha["entries"]["room:0x012"]["tape_sha256"] = sha_b
            bl_bad_sha_path = tmp / "alias_bad_sha.json"
            bl_bad_sha_path.write_text(json.dumps(bl_bad_sha), encoding="utf-8")
            with self.assertRaises(ValueError) as exc:
                rp.load_baseline(bl_bad_sha_path)
            self.assertIn("tape_sha256", str(exc.exception))

            bl_conflict = json.loads(json.dumps(bl_alias))
            bl_conflict["entries"]["room:0x012"]["input_tape"] = str(tape_a)
            bl_conflict["entries"]["room:0x012"]["tape_path"] = str(tape_b)
            bl_conflict_path = tmp / "alias_conflict.json"
            bl_conflict_path.write_text(json.dumps(bl_conflict), encoding="utf-8")
            with self.assertRaises(ValueError) as exc:
                rp.load_baseline(bl_conflict_path)
            self.assertIn("conflicting", str(exc.exception))

            rep_conflict = {
                "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
                "rom_sha256": SYNTHETIC_ROM_SHA,
                "results": [
                    {
                        "key": "room:0x012",
                        "kind": "room",
                        "id": "0x012",
                        "mismatch_pct": 0.0,
                        "classification": "match",
                        "subreason": "within_threshold",
                        "entry_mode": rp.QUALIFYING_ENTRY_MODE,
                        "rom_sha256": SYNTHETIC_ROM_SHA,
                        "input_tape": str(tape_a),
                        "tape_path": str(tape_b),
                        "tape_sha256": sha_a,
                    }
                ],
            }
            with self.assertRaises(ValueError) as exc:
                rp.build_baseline_document(rep_conflict)
            self.assertIn("conflicting", str(exc.exception))

            # Matching input_tape + tape_path (with whitespace) is accepted.
            bl_same = json.loads(json.dumps(bl_alias))
            bl_same["entries"]["room:0x012"]["input_tape"] = str(tape_a)
            bl_same["entries"]["room:0x012"]["tape_path"] = f"  {tape_a}  "
            bl_same_path = tmp / "alias_same.json"
            bl_same_path.write_text(json.dumps(bl_same), encoding="utf-8")
            rp.load_baseline(bl_same_path)

            # 3) --pairs-json CLI reads row-level and meta-level tape_path and honors explicit None.
            pairs_doc = {
                "rom_sha256": SYNTHETIC_ROM_SHA,
                "tape_path": str(tape_a),
                "tape_sha256": sha_a,
                "pairs": [
                    {
                        "kind": "room",
                        "id": "0x012",
                        "render_png": "render.png",
                        "emu_png": "emu.png",
                        "entry_mode": rp.QUALIFYING_ENTRY_MODE,
                        "tape_path": "tapes/contact_a.json",
                        "tape_sha256": sha_a,
                    },
                    {
                        "kind": "room",
                        "id": "0x013",
                        "render_png": "render.png",
                        "emu_png": "emu.png",
                        "entry_mode": rp.QUALIFYING_ENTRY_MODE,
                    },
                    {
                        "kind": "room",
                        "id": "0x014",
                        "render_png": "render.png",
                        "emu_png": "emu.png",
                        "entry_mode": rp.QUALIFYING_ENTRY_MODE,
                        "tape_path": None,
                    },
                    {
                        "kind": "room",
                        "id": "0x015",
                        "render_png": "render.png",
                        "emu_png": "emu.png",
                        "entry_mode": rp.QUALIFYING_ENTRY_MODE,
                        "input_tape": str(tape_a),
                        "tape_path": str(tape_b),
                        "tape_sha256": sha_a,
                    },
                ],
            }
            pairs_path = tmp / "contact_pairs.json"
            pairs_path.write_text(json.dumps(pairs_doc), encoding="utf-8")
            out_json = tmp / "contact_report.json"
            with mock.patch("sys.stdout", new_callable=io.StringIO):
                rc = rp.main(["--pairs-json", str(pairs_path), "--out-json", str(out_json)])
            self.assertEqual(rc, 0)
            rep_out = json.loads(out_json.read_text(encoding="utf-8"))
            by_key = {r["key"]: r for r in rep_out["results"]}
            self.assertTrue(by_key["room:0x012"]["baseline_eligible"])
            self.assertEqual(by_key["room:0x012"]["input_tape"], "tapes/contact_a.json")
            self.assertTrue(by_key["room:0x013"]["baseline_eligible"])
            self.assertEqual(by_key["room:0x013"]["input_tape"], str(tape_a))
            self.assertFalse(by_key["room:0x014"]["baseline_eligible"])
            self.assertIsNone(by_key["room:0x014"]["input_tape"])
            self.assertFalse(by_key["room:0x015"]["baseline_eligible"])
            self.assertIn("conflicting", by_key["room:0x015"]["baseline_ineligible_reason"])

            # Control: canonical input_tape continues to work unchanged.
            bl_ctrl = json.loads(json.dumps(bl_alias))
            bl_ctrl["entries"]["room:0x012"].pop("tape_path")
            bl_ctrl["entries"]["room:0x012"]["input_tape"] = str(tape_a)
            bl_ctrl_path = tmp / "ctrl_baseline.json"
            bl_ctrl_path.write_text(json.dumps(bl_ctrl), encoding="utf-8")
            loaded_ctrl = rp.load_baseline(bl_ctrl_path)
            self.assertEqual(loaded_ctrl["entries"]["room:0x012"]["input_tape"], str(tape_a))

    def test_evaluate_pair_accepts_tape_path_alias_and_flags_conflict(self) -> None:
        """L449: evaluate_pair accepts tape_path alias and fails closed on conflict."""
        tape_a, sha_a = self._make_temp_tape("tapes/eval_alias_a.json")
        tape_b, _sha_b = self._make_temp_tape("tapes/eval_alias_b.json", payload='{"tape": [["Left", 3]]}\n')
        render = _make_patterned_image()
        emu_match = render.copy()

        rec_alias, *_ = rp.evaluate_pair(
            kind="room", target_id=0x012, render_img=render, emu_img=emu_match,
            entry_mode=rp.QUALIFYING_ENTRY_MODE,
            rom_sha256=SYNTHETIC_ROM_SHA,
            tape_path=tape_a,
            tape_sha256=sha_a,
        )
        self.assertTrue(rec_alias["baseline_eligible"])
        self.assertEqual(rec_alias["input_tape"], tape_a)
        self.assertNotIn("tape_path", rec_alias)

        rec_same, *_ = rp.evaluate_pair(
            kind="room", target_id=0x012, render_img=render, emu_img=emu_match,
            entry_mode=rp.QUALIFYING_ENTRY_MODE,
            rom_sha256=SYNTHETIC_ROM_SHA,
            input_tape=tape_a,
            tape_path=tape_a,
            tape_sha256=sha_a,
        )
        self.assertTrue(rec_same["baseline_eligible"])
        self.assertEqual(rec_same["input_tape"], tape_a)

        rec_conflict, *_ = rp.evaluate_pair(
            kind="room", target_id=0x012, render_img=render, emu_img=emu_match,
            entry_mode=rp.QUALIFYING_ENTRY_MODE,
            rom_sha256=SYNTHETIC_ROM_SHA,
            input_tape=tape_a,
            tape_path=tape_b,
            tape_sha256=sha_a,
        )
        self.assertFalse(rec_conflict["baseline_eligible"])
        self.assertIn("conflicting", rec_conflict["baseline_ineligible_reason"])
        tampered = dict(rec_conflict)
        tampered["baseline_eligible"] = True
        with self.assertRaises(ValueError) as exc:
            rp.build_baseline_document({
                "emulator_proof": rp.QUALIFYING_ENTRY_MODE,
                "rom_sha256": SYNTHETIC_ROM_SHA,
                "results": [tampered],
            })
        self.assertIn("conflicting", str(exc.exception))

    def test_repo_baseline_stub_valid_schema(self) -> None:
        stub = REPO_ROOT / "Tests/baselines/render_parity/baseline.json"
        if not stub.is_file():
            self.skipTest("Repo baseline stub not yet applied")
        doc = rp.load_baseline(stub)
        self.assertEqual(doc["schema"], rp.SCHEMA_BASELINE)
        self.assertTrue(doc.get("stub"))
        self.assertEqual(doc["entries"], {})
        self.assertEqual(len(doc["default_rooms"]), 10)
        self.assertEqual(len(doc["default_maps"]), 10)
        rooms = {rp.parse_hex_int(r) for r in doc["default_rooms"]}
        maps = {rp.parse_hex_int(m) for m in doc["default_maps"]}
        self.assertFalse(rooms & rp.FORTRESS_ROOMS)
        self.assertFalse(maps & rp.FORTRESS_OW_MAPS)


if __name__ == "__main__":
    unittest.main()
