#!/usr/bin/env python3
"""Compiled 65816, manifest, and full shadow-ROM tests for OOSO Expanded Objects (Slice 1)."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import test_dungeon_tracks_and_pots as tdtp  # noqa: E402
import test_expanded_rooms_and_entrances as tera  # noqa: E402

MANIFEST = tdtp.MANIFEST
TRACKS = tdtp.TRACKS


def encode_expanded_object(
    x: int,
    y: int,
    expanded_id: int,
    *,
    param: int = 0,
    flags: int = 0,
) -> bytes:
    assert 0 <= x <= 62
    assert 0 <= y <= 63
    assert 0 <= param <= 15
    assert 0 <= flags <= 15
    assert 0 <= expanded_id <= 0xFFF
    b0 = ((x & 0x3F) << 2) | ((param >> 2) & 0x03)
    b1 = ((y & 0x3F) << 2) | (param & 0x03)
    b2 = 0xF7
    b3 = expanded_id & 0xFF
    b4 = ((flags & 0x0F) << 4) | ((expanded_id >> 8) & 0x0F)
    return bytes((b0, b1, b2, b3, b4))


def _snes_to_pc(addr: int) -> int:
    return ((addr & 0x7F0000) >> 1) | (addr & 0x7FFF)


class ExpandedObjectsUnitAndCompiledTests(unittest.TestCase):
    """Compiled 65816 LakeSNES tests covering draw, flip, BOTH_BGS, y=63, collision, AutoCartStop, $0DA/$0145, PatternGrid."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory(prefix="oos-ooso-cpu-")
        tmp = Path(cls._tmpdir.name)
        asar_bin = tdtp._find_asar()
        lakesnes = tdtp._find_lakesnes()

        cpu_c = lakesnes / "snes" / "cpu.c"
        state_c = lakesnes / "snes" / "statehandler.c"
        dylib = tmp / "cpu.dylib"
        subprocess.run(
            ["cc", "-shared", "-fPIC", "-O2", str(cpu_c), str(state_c), "-o", str(dylib)],
            check=True,
        )
        cls.lib = tdtp.C.CDLL(str(dylib))
        cls.lib.cpu_init.restype = tdtp.C.POINTER(tdtp.Cpu)
        cls.lib.cpu_runOpcode.argtypes = [tdtp.C.POINTER(tdtp.Cpu)]
        cls.lib.cpu_free.argtypes = [tdtp.C.POINTER(tdtp.Cpu)]

        base_rom = bytearray(0x400000)
        tdtp._seed_vanilla_for_track_asm(base_rom)
        rom_path = tmp / "ooso_test.sfc"
        rom_path.write_bytes(base_rom)
        sym_path = tmp / "ooso_test.sym"
        asm_path = tmp / "ooso_harness.asm"
        asm_path.write_text(
            f"""lorom
incsrc "{(ROOT / 'Util' / 'macros.asm').as_posix()}"
incsrc "{(ROOT / 'Core' / 'symbols.asm').as_posix()}"

!OOSR_ROOM_COUNT = $0150
!OOSR2_EXT_BASE  = $0140

org $0182AE
  dw TrackObject_Dispatch
org $0182B0
  dw TrackObject_Dispatch
org $0182B2
  dw TrackObject_Dispatch
org $0182B4
  dw TrackObject_Dispatch

org $01B551
TrackObject_Dispatch:
  JSL MinecartTrack_Draw
  RTS

; D4Water + OOSR2 pointer table ($22:FE20 for rooms $0140..$014F) stubs
org $01F200
D4Water_SelectObjects:
  LDA.l $298000,X : STA.b $B7
  LDA.l $298001,X : STA.b $B8
  RTL
OOSR2_SelectObjects:
  CPX.w #(!OOSR2_EXT_BASE*3)
  BCC .done
  CPX.w #(!OOSR_ROOM_COUNT*3)
  BCS .done
  LDA.l $22FE20-(!OOSR2_EXT_BASE*3)+1,X : STA.b $B8
  LDA.l $22FE20-(!OOSR2_EXT_BASE*3),X   : STA.b $B7
.done
  RTL

incsrc "{(ROOT / 'Dungeons' / 'Objects' / 'minecart_track_objects.asm').as_posix()}"
incsrc "{(ROOT / 'Dungeons' / 'Objects' / 'expanded_objects.asm').as_posix()}"

; Synthetic test-only OOSO extensions at $73B000..$73B800 (used only by Test 3/4 extra entries)
assert pc() <= $73B000, "expanded_objects.asm exceeded synthetic test slot $73B000"
org $73B000
Test_BytecodeTilemap_ZeroSkip:
  ; 3x2 tilemap with zero words at (1,0) and (0,1), declared width=0/height=0
  dw $8003, $0101, $0000, $0102
  dw $8003, $0000, $0103, $0104
  dw $0000

Test_PatternGrid_4x3:
  db 4, 3
  db $27, $64, $FF, $01
  db $65, $FF, $66, $01
  db $FF, $08, $09, $FF

Test_ParametricHandler:
  ; Writes A (eff_param) and X (expanded_id) to [$BF],Y and [$BF],Y+2; clobbers $00/$0E
  STA.b [$BF],Y
  INY : INY
  TXA
  STA.b [$BF],Y
  LDA.w #$DEAD : STA.b $00 : STA.b $0E
  RTL
""",
            encoding="utf-8",
        )
        proc = subprocess.run(
            [asar_bin, "--no-title-check", "--symbols=wla", f"--symbols-path={sym_path}", str(asm_path), str(rom_path)],
            capture_output=True,
        )
        if proc.returncode != 0:
            msg = (proc.stdout + proc.stderr).decode("utf-8", errors="replace")
            raise RuntimeError(f"asar failed ({proc.returncode}): {msg}")
        cls.base_rom_bytes = rom_path.read_bytes()
        cls.labels = {
            m[3]: int(m[1] + m[2], 16)
            for m in re.finditer(r"(?m)^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4}) (\S+)$", sym_path.read_text())
        }

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def _harness(self, *, extra_ooso_entries: list[bytes] | None = None) -> tdtp.MiniSnesHarness:
        rom = bytearray(self.base_rom_bytes)
        if extra_ooso_entries:
            base_pc = _snes_to_pc(0x739010)
            hdr_pc = _snes_to_pc(0x739000)
            total = 2 + len(extra_ooso_entries)
            rom[hdr_pc + 6 : hdr_pc + 8] = total.to_bytes(2, "little")
            for idx, entry in enumerate(extra_ooso_entries):
                assert len(entry) == 16
                off = base_pc + (2 + idx) * 16
                rom[off : off + 16] = entry
        return tdtp.MiniSnesHarness(self.lib, rom)

    @staticmethod
    def _pack_ooso_entry(
        *,
        draw_kind: int,
        entry_flags: int,
        width: int,
        height: int,
        collision_kind: int,
        collision_arg: int,
        variant_count: int,
        payload_snes: int,
        aux_snes: int = 0,
        legacy_alias: int = 0xFFFF,
    ) -> bytes:
        return struct.pack(
            "<BBBBBBBB",
            draw_kind,
            entry_flags,
            width,
            height,
            collision_kind,
            collision_arg,
            variant_count,
            0,
        ) + payload_snes.to_bytes(3, "little") + aux_snes.to_bytes(3, "little") + legacy_alias.to_bytes(2, "little")

    def test_01_ooso_binary_layout_hooks_and_dead_cartstop_removed(self) -> None:
        pc_hdr = _snes_to_pc(0x739000)
        self.assertEqual(self.base_rom_bytes[pc_hdr : pc_hdr + 4], b"OOSO")
        ver, count, stride, flags = struct.unpack_from("<HHHH", self.base_rom_bytes, pc_hdr + 4)
        self.assertEqual((ver, count, stride, flags), (1, 33, 16, 1))
        table_ptr = int.from_bytes(self.base_rom_bytes[pc_hdr + 12 : pc_hdr + 15], "little")
        self.assertEqual(table_ptr, 0x739010)
        self.assertEqual(self.base_rom_bytes[pc_hdr + 15], 0)

        bridge_ptr = int.from_bytes(self.base_rom_bytes[0x0083EE:0x0083F0], "little")
        self.assertEqual(bridge_ptr, self.labels["ExpandedObj_Bridge"] & 0xFFFF)
        self.assertEqual(self.labels["ExpandedObj_Bridge"], 0x01B19E)

        obj_handler = (ROOT / "Dungeons" / "Objects" / "object_handler.asm").read_text(encoding="utf-8")
        self.assertNotIn(".CartStop", obj_handler)
        self.assertNotIn("incbin Data/cart_stop.bin", obj_handler)
        self.assertIn('incsrc "Dungeons/Objects/expanded_objects.asm"', obj_handler)

    def test_02_cart_stop_draw_variants_flips_both_bgs_clamp_and_exits(self) -> None:
        # Base words from cart_stop.bin: $14DF, $14EB / $14F5, $14FB
        cart_bin = (ROOT / "Dungeons" / "Objects" / "Data" / "cart_stop.bin").read_bytes()
        _, tl, tr, _, bl, br, _ = struct.unpack("<7H", cart_bin)

        # (param, flags, x, y, buf_snes, expect_flip_h, expect_flip_v, expect_both_bgs, expect_arm)
        cases = [
            (0, 0x0, 10, 12, 0x7E2000, False, False, False, True),   # north
            (1, 0x0, 10, 12, 0x7E2000, False, True,  False, True),   # south (variant v_flip)
            (2, 0x0, 10, 12, 0x7E2000, False, False, False, True),   # west
            (3, 0x0, 10, 12, 0x7E2000, True,  False, False, True),   # east (variant h_flip)
            (4, 0x0, 10, 12, 0x7E2000, False, False, False, True),   # auto
            (5, 0x0, 10, 12, 0x7E2000, False, False, False, True),   # bumper_solid
            (9, 0x0, 10, 12, 0x7E2000, False, False, False, True),   # out-of-range clamps to 0
            (1, 0x2, 14, 18, 0x7E2000, False, False, False, True),   # south ^ V_FLIP -> upright
            (3, 0x1, 14, 18, 0x7E2000, False, False, False, True),   # east ^ H_FLIP -> upright
            (0, 0x3, 14, 18, 0x7E4000, True,  True,  False, True),   # H+V flip onto BG2
            (0, 0x4, 16, 20, 0x7E2000, False, False, True,  True),   # BOTH_BGS from BG1
            (3, 0xC, 16, 20, 0x7E4000, True,  False, True,  False),  # BOTH_BGS + NO_COLLISION from BG2
            (0, 0x0, 20, 63, 0x7E2000, False, False, False, True),   # y=63 clamp (row 64 skipped)
            (0, 0x0, 62, 63, 0x7E2000, False, False, False, True),   # corner (62,63) clamp
        ]
        ptr_f7 = int.from_bytes(self.base_rom_bytes[0x0083EE:0x0083F0], "little")
        for param, flags, x0, y0, buf_snes, fh, fv, both_bgs, exp_arm in cases:
            with self.subTest(param=param, flags=flags, x=x0, y=y0, buf=hex(buf_snes)):
                h = self._harness()
                try:
                    h.ram[0x2000:0x6000] = b"\xEE" * 0x4000
                    stream = encode_expanded_object(x0, y0, 0x001, param=param, flags=flags)
                    stream_pc = tdtp.TRACKS.snes_to_pc(0x2A8000)
                    h.rom[stream_pc : stream_pc + len(stream)] = stream

                    for i in range(0, 0x10, 2):
                        h.put16(i, 0xA000 + i)
                    h.put16(0xA0, 0x0097)
                    h.put16(0xB2, (param >> 2) & 3)
                    h.put16(0xB4, param & 3)
                    h.put16(0xB7, 0x8000)
                    h.put8(0xB9, 0x2A)
                    h.put16(0xBA, 0x0003)
                    h.put16(0xBF, buf_snes & 0xFFFF)
                    h.put8(0xC1, (buf_snes >> 16) & 0xFF)
                    before_other = bytearray(h.ram)

                    h.cpu.x = 0x5678
                    h.cpu.y = (y0 * 64 + x0) * 2
                    h.run_rts(0x01, ptr_f7)

                    self.assertFalse(h.cpu.mf)
                    self.assertFalse(h.cpu.xf)
                    self.assertEqual(h.cpu.db, 0x00)
                    self.assertEqual(h.cpu.dp, 0x0000)
                    self.assertEqual(h.cpu.x, 0x5678)
                    self.assertEqual(h.get16(0xBA), 0x0005)
                    self.assertEqual(h.get16(0xBF), buf_snes & 0xFFFF)
                    self.assertEqual(h.get8(0xC1), (buf_snes >> 16) & 0xFF)
                    for i in range(0, 0x10, 2):
                        self.assertEqual(h.get16(i), 0xA000 + i)

                    if exp_arm:
                        self.assertEqual(h.get16(0x7F5F82), 0x5452)
                        self.assertEqual(h.get16(0x7F5F84), 0x0097)
                    else:
                        self.assertEqual(h.get16(0x7F5F82), 0x0000)

                    eor = (0x4000 if fh else 0) | (0x8000 if fv else 0)
                    src = {(0, 0): tl, (1, 0): tr, (0, 1): bl, (1, 1): br}
                    expected_offsets: dict[int, int] = {}
                    bgs = [0x2000, 0x4000] if both_bgs else [buf_snes - 0x7E0000]
                    for bg_off in bgs:
                        for (rx, ry), w in src.items():
                            dx = x0 + (1 - rx if fh else rx)
                            dy = y0 + (1 - ry if fv else ry)
                            if dx < 64 and dy < 64:
                                cell = bg_off + (dy * 64 + dx) * 2
                                expected_offsets[cell] = w ^ eor

                    for cell_off, exp_w in expected_offsets.items():
                        self.assertEqual(h.get16(0x7E0000 + cell_off), exp_w)

                    allowed = {0xBA, 0xBB} | set(expected_offsets) | {k + 1 for k in expected_offsets}
                    if exp_arm:
                        allowed |= {0x15F82, 0x15F83, 0x15F84, 0x15F85}
                    for idx in range(0x20000):
                        if idx not in allowed and not (0x0100 <= idx < 0x0200):
                            self.assertEqual(h.ram[idx], before_other[idx], f"stray write +{idx:#x}")
                finally:
                    h.close()

        # Invalid or reserved null expanded IDs (0x000, reserved 0x004, and >= OOSO_EntryCount) MUST still advance $BA += 2 and preserve state
        for bad_id in (0x000, 0x004, 0x021, 0xFFF):
            with self.subTest(bad_id=hex(bad_id)):
                h = self._harness()
                try:
                    h.ram[0x2000:0x6000] = b"\xEE" * 0x4000
                    stream = encode_expanded_object(8, 8, bad_id, param=0, flags=0)
                    stream_pc = tdtp.TRACKS.snes_to_pc(0x2A8000)
                    h.rom[stream_pc : stream_pc + len(stream)] = stream
                    h.put16(0xBA, 0x0003)
                    h.put16(0xB7, 0x8000)
                    h.put8(0xB9, 0x2A)
                    h.put16(0xBF, 0x2000)
                    h.put8(0xC1, 0x7E)
                    before = bytearray(h.ram)
                    h.cpu.x = 0x1111
                    h.cpu.y = (8 * 64 + 8) * 2
                    h.run_rts(0x01, ptr_f7)
                    self.assertEqual(h.get16(0xBA), 0x0005)
                    self.assertEqual(h.cpu.x, 0x1111)
                    self.assertEqual(h.get16(0x7F5F82), 0x0000)
                    self.assertEqual(h.ram[0x2000:0x6000], before[0x2000:0x6000])
                finally:
                    h.close()

    def test_03_draw_kinds_1_and_3_zero_skip_ora0300_dynamic_dims_and_ext8(self) -> None:
        # Entry 2: draw_kind=1 (BytecodeTilemap), entry_flags=0x07 (hv|both_bgs|ora_0300), width=0/height=0
        e2 = self._pack_ooso_entry(
            draw_kind=1,
            entry_flags=0x07,
            width=0,
            height=0,
            collision_kind=0,
            collision_arg=0,
            variant_count=0,
            payload_snes=self.labels["Test_BytecodeTilemap_ZeroSkip"],
        )
        # Entry 3: draw_kind=3 (ParametricRoutine), entry_flags=0x0A (force_both_bgs | ext8_param)
        e3 = self._pack_ooso_entry(
            draw_kind=3,
            entry_flags=0x0A,
            width=2,
            height=1,
            collision_kind=0,
            collision_arg=0,
            variant_count=0,
            payload_snes=self.labels["Test_ParametricHandler"],
        )
        ptr_f7 = int.from_bytes(self.base_rom_bytes[0x0083EE:0x0083F0], "little")
        h = self._harness(extra_ooso_entries=[e2, e3])
        try:
            # 1) draw_kind=1 with H_FLIP (flags=0x01) + dynamic 3x2 measure + ORA #$0300 + BOTH_BGS
            h.ram[0x2000:0x6000] = b"\xEE" * 0x4000
            stream = encode_expanded_object(10, 10, 0x002, param=0, flags=0x1)
            spc = tdtp.TRACKS.snes_to_pc(0x2A8000)
            h.rom[spc : spc + len(stream)] = stream
            h.put16(0xB7, 0x8000)
            h.put8(0xB9, 0x2A)
            h.put16(0xBA, 0x0003)
            h.put16(0xBF, 0x2000)
            h.put8(0xC1, 0x7E)
            h.cpu.y = (10 * 64 + 10) * 2
            h.run_rts(0x01, ptr_f7)
            self.assertEqual(h.get16(0xBA), 0x0005)
            # H-flipped 3x2: (0,0)=$0101->dx=12, (1,0)=0(skip!), (2,0)=$0102->dx=10,
            #               (0,1)=0(skip!), (1,1)=$0103->dx=11, (2,1)=$0104->dx=10
            for bg_base in (0x7E2000, 0x7E4000):
                self.assertEqual(h.get16(bg_base + (10 * 64 + 10) * 2), 0x0102 | 0x0300 | 0x4000)
                self.assertEqual(h.get16(bg_base + (10 * 64 + 11) * 2), 0xEEEE)  # zero word preserved!
                self.assertEqual(h.get16(bg_base + (10 * 64 + 12) * 2), 0x0101 | 0x0300 | 0x4000)
                self.assertEqual(h.get16(bg_base + (11 * 64 + 10) * 2), 0x0104 | 0x0300 | 0x4000)
                self.assertEqual(h.get16(bg_base + (11 * 64 + 11) * 2), 0x0103 | 0x0300 | 0x4000)
                self.assertEqual(h.get16(bg_base + (11 * 64 + 12) * 2), 0xEEEE)

            # 2) draw_kind=3 ParametricRoutine: param=5, flags=0x2 -> ext8 = 0x25, id = 0x003, BOTH_BGS
            h.ram[0x2000:0x6000] = b"\x00" * 0x4000
            stream3 = encode_expanded_object(4, 6, 0x003, param=5, flags=0x2)
            h.rom[spc : spc + len(stream3)] = stream3
            h.put16(0x00, 0xCAFE)
            h.put16(0x0E, 0xBEEF)
            h.put16(0xB2, (5 >> 2) & 3)
            h.put16(0xB4, 5 & 3)
            h.put16(0xBA, 0x0003)
            h.put16(0xBF, 0x2000)
            h.put8(0xC1, 0x7E)
            h.cpu.y = (6 * 64 + 4) * 2
            h.run_rts(0x01, ptr_f7)
            self.assertEqual(h.get16(0x00), 0xCAFE)
            self.assertEqual(h.get16(0x0E), 0xBEEF)
            self.assertEqual(h.get16(0xBF), 0x2000)
            for bg_base in (0x7E2000, 0x7E4000):
                self.assertEqual(h.get16(bg_base + (6 * 64 + 4) * 2), 0x0025)
                self.assertEqual(h.get16(bg_base + (6 * 64 + 5) * 2), 0x0003)
        finally:
            h.close()

    def test_04_collision_uniform_rect_pattern_grid_auto_stop_rooms_0da_and_0145(self) -> None:
        # Entry 2: UniformRect 3x2 of $22
        e2 = self._pack_ooso_entry(
            draw_kind=1,
            entry_flags=0x00,
            width=3,
            height=2,
            collision_kind=1,
            collision_arg=0x22,
            variant_count=0,
            payload_snes=self.labels["CartStop_Bin"],
        )
        # Entry 3: PatternGrid 4x3 with $FF preserve, H/V flip, BOTH_BGS via instance flag
        e3 = self._pack_ooso_entry(
            draw_kind=1,
            entry_flags=0x01,
            width=4,
            height=3,
            collision_kind=5,
            collision_arg=0,
            variant_count=0,
            payload_snes=self.labels["CartStop_Bin"],
            aux_snes=self.labels["Test_PatternGrid_4x3"],
        )
        h = self._harness(extra_ooso_entries=[e2, e3])
        try:
            # --- Part A: Room $00DA via $29:8000 (explicit stops, auto stops S/N/E/W/isolated, BOTH_BGS, NO_COLLISION, PatternGrid, UniformRect) ---
            layer0 = (
                b"\x01\x10"
                + b"\xFC\x04\x12"  # Type-2 ignored
                + b"\x10\x10\xF8"  # Type-3 ignored
                + TRACKS.encode_type1(0x58, 10, 12, 1)  # V track at (10,12..15) -> col $B1
                + TRACKS.encode_type1(0x57, 20, 20, 1)  # H track at (20..23,20) -> col $B0
                + encode_expanded_object(10, 10, 0x001, param=4)  # auto above V track -> (10,12) rail South -> $B7
                + encode_expanded_object(10, 16, 0x001, param=4)  # auto below V track -> (10,14) rail North -> $B8
                + encode_expanded_object(18, 20, 0x001, param=4)  # auto west of H track -> (20,20) rail East -> $B9
                + encode_expanded_object(24, 20, 0x001, param=4)  # auto east of H track -> (22,20) rail West -> $BA
                + encode_expanded_object(40, 40, 0x001, param=4)  # isolated auto -> $B7
                + encode_expanded_object(0, 0, 0x001, param=4)    # edge isolated auto -> $B7 (no underflow!)
                + encode_expanded_object(62, 56, 0x001, param=4)  # right-edge auto -> $B7 (no wrap/overflow!)
                + encode_expanded_object(30, 10, 0x001, param=5)  # bumper_solid -> $01
                + encode_expanded_object(34, 10, 0x001, param=2)  # explicit west -> $B9
                + encode_expanded_object(38, 10, 0x001, param=0, flags=0x8)  # NO_COLLISION -> untouched
                + encode_expanded_object(44, 4, 0x002)            # UniformRect 3x2 of $22
                + encode_expanded_object(50, 4, 0x003, flags=0x5) # PatternGrid 4x3, H_FLIP + BOTH_BGS
                + b"\xF0\xFF\x00\x00\xFF\xFF"  # doors + end of Layer 0
            )
            layer1 = (
                TRACKS.encode_type1(0x57, 12, 30, 1)  # H track on BG2 (12..15,30)
                + encode_expanded_object(10, 30, 0x001, param=4, flags=0x4)  # BOTH_BGS auto -> $B9 on A and B
                + b"\xFF\xFF"
            )
            layer2 = (
                encode_expanded_object(60, 62, 0x003, flags=0x0)  # PatternGrid edge-clamped at (60..63, 62..63)
                + b"\xFF\xFF"
            )
            stream_da = layer0 + layer1 + layer2
            tdtp._write_room_stream_in_synthetic_rom(h.rom, 0x00DA, stream_da, 0x2A8000)

            # Seed pre-existing bytes under PatternGrid's $FF cells to verify preserve semantics
            h.ram[0x12000:0x14000] = bytearray(0x2000)
            h.put8(0x7F2000 + 4 * 64 + 51, 0x77)  # H-flipped (col=2,row=0) -> dest_col=1 -> x=51
            h.put8(0x7F3000 + 4 * 64 + 51, 0x77)
            h.put8(0x7F2000 + 5 * 64 + 52, 0x88)  # H-flipped (col=1,row=1) -> dest_col=2 -> x=52
            h.put8(0x7F3000 + 5 * 64 + 52, 0x88)

            h.cpu.db = 0x7E
            h.cpu.sp = 0x01FF
            h.put16(0x00, 0x0001)
            h.put16(0xA0, 0x00DA)
            h.put16(0xB4, 0x2000)
            h.put16(0x7F5F82, 0x5452)
            h.put16(0x7F5F84, 0x00DA)
            h.cpu.k, h.cpu.pc = 0x01, 0xB955
            self.assertEqual(h.run_until((0x01B8FA, 0x01B95B)), 0x01B95B)
            self.assertEqual(h.cpu.sp, 0x01FF)
            self.assertEqual(h.cpu.db, 0x7E)

            def check_2x2(base_ram: int, x: int, y: int, val: int) -> None:
                for yy in (y, y + 1):
                    for xx in (x, x + 1):
                        self.assertEqual(h.ram[base_ram + yy * 64 + xx], val, f"({xx},{yy})@{base_ram:#x}")

            check_2x2(0x12000, 10, 10, 0xB7)  # South neighbor rail
            check_2x2(0x12000, 10, 16, 0xB8)  # North neighbor rail
            check_2x2(0x12000, 18, 20, 0xB9)  # East neighbor rail
            check_2x2(0x12000, 24, 20, 0xBA)  # West neighbor rail
            check_2x2(0x12000, 40, 40, 0xB7)  # Isolated fallback
            check_2x2(0x12000, 0, 0, 0xB7)    # Top-left edge isolated
            check_2x2(0x12000, 62, 56, 0xB7)  # Right-edge isolated
            check_2x2(0x12000, 30, 10, 0x01)  # bumper_solid
            check_2x2(0x12000, 34, 10, 0xB9)  # explicit west
            check_2x2(0x12000, 38, 10, 0x00)  # NO_COLLISION
            # UniformRect 3x2 at (44, 4)
            for yy in (4, 5):
                for xx in (44, 45, 46):
                    self.assertEqual(h.ram[0x12000 + yy * 64 + xx], 0x22)
            # BOTH_BGS auto-stop on layer 1 at (10, 30) -> East rail on COLMAPB -> $B9 on both A and B
            check_2x2(0x12000, 10, 30, 0xB9)
            check_2x2(0x13000, 10, 30, 0xB9)

            # PatternGrid 4x3 H-flipped + BOTH_BGS at (50, 4)
            pg_rows = [
                [0x01, 0x77, 0x64, 0x27],
                [0x01, 0x66, 0x88, 0x65],
                [0x00, 0x09, 0x08, 0x00],
            ]
            for base_ram in (0x12000, 0x13000):
                for r_i, row_vals in enumerate(pg_rows):
                    for c_i, exp in enumerate(row_vals):
                        self.assertEqual(h.ram[base_ram + (4 + r_i) * 64 + (50 + c_i)], exp)

            # PatternGrid clamped at (60, 62): only rows 0..1 (y=62..63) within 0..63
            self.assertEqual(h.ram[0x12000 + 62 * 64 + 60], 0x27)
            self.assertEqual(h.ram[0x12000 + 62 * 64 + 61], 0x64)
            self.assertEqual(h.ram[0x12000 + 62 * 64 + 63], 0x01)
            self.assertEqual(h.ram[0x12000 + 63 * 64 + 60], 0x65)
            self.assertEqual(h.ram[0x12000 + 63 * 64 + 62], 0x66)
            self.assertEqual(h.ram[0x12000 + 63 * 64 + 63], 0x01)

            # --- Part B: OOSR v2 room $0145 via $22:FE20 (OOSR2_SelectObjects) ---
            stream_145 = (
                b"\x00\x00"
                + TRACKS.encode_type1(0x57, 6, 8, 1)         # H rail at (6..9, 8)
                + encode_expanded_object(10, 8, 0x001, param=4)  # West neighbor rail -> $BA
                + b"\xFF\xFF\xFF\xFF\xFF\xFF"
            )
            s145_pc = _snes_to_pc(0x2B9000)
            h.rom[s145_pc : s145_pc + len(stream_145)] = stream_145
            ext_ptr_pc = _snes_to_pc(0x22FE20) + (0x0145 - 0x0140) * 3
            h.rom[ext_ptr_pc : ext_ptr_pc + 3] = (0x2B9000).to_bytes(3, "little")

            h.ram[0x12000:0x14000] = bytearray(0x2000)
            h.put16(0x00, 0x0001)
            h.put16(0xA0, 0x0145)
            h.put16(0xB4, 0x2000)
            h.put16(0x7F5F82, 0x5452)
            h.put16(0x7F5F84, 0x0145)
            h.cpu.k, h.cpu.pc = 0x01, 0xB955
            self.assertEqual(h.run_until((0x01B8FA, 0x01B95B)), 0x01B95B)
            for yy in (8, 9):
                for xx in range(6, 10):
                    self.assertEqual(h.ram[0x12000 + yy * 64 + xx], 0xB0)
            check_2x2(0x12000, 10, 8, 0xBA)
        finally:
            h.close()

    def test_05_catalog_json_and_manifest_emission(self) -> None:
        obj_path = ROOT / "Data" / "dungeons" / "expanded_objects.json"
        door_path = ROOT / "Data" / "dungeons" / "expanded_doors.json"
        obj_doc = json.loads(obj_path.read_text(encoding="utf-8"))
        door_doc = json.loads(door_path.read_text(encoding="utf-8"))

        self.assertEqual(obj_doc["schema_version"], 1)
        self.assertEqual(obj_doc["rom_header_snes"], "0x739000")
        self.assertEqual(obj_doc["opcode"], "0xF7")
        self.assertEqual(len(obj_doc["objects"]), 20)
        cs = obj_doc["objects"][0]
        self.assertEqual(cs["id"], "0x001")
        self.assertEqual(cs["slug"], "minecart.cart_stop")
        self.assertEqual(cs["draw_kind"], "oriented_variants")
        self.assertEqual(cs["default_param"], 4)
        self.assertEqual([v["value"] for v in cs["param_schema"]["values"]], [0, 1, 2, 3, 4, 5])
        self.assertEqual(cs["assets"]["variants"]["south"]["v_flip"], True)
        self.assertEqual(cs["assets"]["variants"]["east"]["h_flip"], True)
        self.assertEqual(cs["collision"]["kind"], "auto_cart_stop")
        self.assertEqual(cs["resident_fingerprints"]["format"], "oos.uw-resident-art.v1")
        self.assertEqual(
            sorted(cs["resident_fingerprints"]["sha256_by_character"].keys()),
            ["0DF", "0EB", "0F5", "0FB"],
        )

        self.assertEqual(door_doc["schema_version"], 1)
        self.assertEqual(door_doc["rom_header_snes"], "0x73D000")
        self.assertEqual(door_doc["reserved_range"], ["0x80", "0x85"])
        self.assertEqual(door_doc["doors"], [])

        # Verify generate_hack_manifest emits exact 6-key expanded_objects and NO expanded_doors
        manifest = MANIFEST.generate_manifest(
            ROOT,
            experimental_page_tile16=(
                (ROOT / "Roms" / "oos168.sfc").is_file()
                and int.from_bytes((ROOT / "Roms" / "oos168.sfc").read_bytes()[0x147008:0x14700A], "little") == 5
            ),
        ) if (ROOT / "Roms" / "oos168.sfc").is_file() else None
        if manifest is not None:
            self.assertIn("expanded_objects", manifest)
            self.assertNotIn("expanded_doors", manifest)
            eo = manifest["expanded_objects"]
            self.assertEqual(
                set(eo.keys()),
                {"schema_version", "header_magic", "header_snes", "opcode", "catalog_path", "catalog_sha256"},
            )
            self.assertEqual(eo["schema_version"], 1)
            self.assertEqual(eo["header_magic"], "OOSO")
            self.assertEqual(eo["header_snes"], "0x739000")
            self.assertEqual(eo["opcode"], "0xF7")
            self.assertEqual(eo["catalog_path"], "Data/dungeons/expanded_objects.json")
            self.assertEqual(eo["catalog_sha256"], hashlib.sha256(obj_path.read_bytes()).hexdigest())

    def test_06_kalyxo_bg2_underlay_draws_and_clears_prio(self) -> None:
        h = self._harness()
        try:
            ptr_f7 = int.from_bytes(self.base_rom_bytes[0x0083EE:0x0083F0], "little")
            # Fill BG1 ($7E2000) with priority-1 sentinel 0x28EE, BG2 ($7E4000) with 0xFFFF
            for cell in range(64 * 64):
                h.put16(0x7E2000 + cell * 2, 0x28EE)
                h.put16(0x7E4000 + cell * 2, 0xFFFF)

            spc = tdtp.TRACKS.snes_to_pc(0x2A8000)
            upper_bin = (ROOT / "Dungeons" / "Objects" / "Data" / "kalyxo" / "upper_arch.bin").read_bytes()
            lower_bin = (ROOT / "Dungeons" / "Objects" / "Data" / "kalyxo" / "lower_arch.bin").read_bytes()
            crest_bin = (ROOT / "Dungeons" / "Objects" / "Data" / "kalyxo" / "royal_crest.bin").read_bytes()

            def decode_rows(blob: bytes) -> list[list[int]]:
                rows, off = [], 0
                while off < len(blob):
                    hdr = struct.unpack_from("<H", blob, off)[0]
                    off += 2
                    if hdr == 0:
                        break
                    cnt = hdr & 0x1F
                    rows.append(list(struct.unpack_from(f"<{cnt}H", blob, off)))
                    off += cnt * 2
                return rows

            cases = (
                (26, 26, 0x002, 0, decode_rows(upper_bin)),
                (26, 35, 0x002, 1, decode_rows(lower_bin)),
                (26, 3,  0x003, 0, decode_rows(crest_bin)),
            )
            for ox, oy, eid, param, grid in cases:
                stream = encode_expanded_object(ox, oy, eid, param=param, flags=0x8)
                h.rom[spc : spc + len(stream)] = stream
                h.put16(0xB2, (param >> 2) & 3)
                h.put16(0xB4, param & 3)
                h.put16(0xB7, 0x8000)
                h.put8(0xB9, 0x2A)
                h.put16(0xBA, 0x0003)
                h.put16(0xBF, 0x2000)
                h.put8(0xC1, 0x7E)
                h.cpu.x = 0x1234
                h.cpu.y = (oy * 64 + ox) * 2
                h.run_rts(0x01, ptr_f7)
                self.assertEqual(h.get16(0xBA), 0x0005)
                self.assertEqual(h.cpu.x, 0x1234)
                for r, row in enumerate(grid):
                    for c, exp_w in enumerate(row):
                        off = ((oy + r) * 64 + (ox + c)) * 2
                        if exp_w != 0:
                            self.assertNotEqual(exp_w & 0x3FF, 0x1AC)
                            self.assertEqual(h.get16(0x7E2000 + off), exp_w)
                            self.assertEqual(h.get16(0x7E4000 + off), 0x08EE)  # 0x28EE & 0xDFFF
                        else:
                            self.assertEqual(h.get16(0x7E2000 + off), 0x28EE)
                            self.assertEqual(h.get16(0x7E4000 + off), 0xFFFF)
        finally:
            h.close()


class ShadowRomBuildTests(unittest.TestCase):
    """Full isolated shadow ROM assembly via build_assembled_rom + overlap/manifest checks."""

    def test_shadow_rom_assembly_and_overlaps(self) -> None:
        asar = tera.find_asar()
        yaze_proj = tera.DEFAULT_YAZE_PROJECT if tera.DEFAULT_YAZE_PROJECT.is_file() else None
        src_rom = tera.stager.DEFAULT_SOURCE_ROM if tera.stager.DEFAULT_SOURCE_ROM.is_file() else None
        if not (asar and yaze_proj and src_rom):
            self.skipTest("asar or live .yazeproj/rom unavailable")

        with tempfile.TemporaryDirectory(prefix="oos-ooso-shadow-") as tmpdir:
            tmp = Path(tmpdir)
            out_rom, out_sym, labels, log = tera.build_assembled_rom(
                tmp, src_rom, asar, project_yaze=yaze_proj
            )
            rom_bytes = out_rom.read_bytes()
            pc_hdr = _snes_to_pc(0x739000)
            self.assertEqual(rom_bytes[pc_hdr : pc_hdr + 4], b"OOSO")
            self.assertGreaterEqual(labels["ExpandedObj_Dispatch"], 0x739000)
            self.assertLess(labels["ExpandedObj_Bank73_End"], 0x73D000)

            shadow_root = (tmp / "src").resolve()
            for script, args in (
                ("check_zscream_overlap.py", ["--symbols", str(out_sym)]),
                ("check_bank_overlap.py", ["--symbols", str(out_sym)]),
                ("check_org_overlap.py", ["--symbols", str(out_sym), "--root", str(shadow_root)]),
            ):
                proc = subprocess.run(
                    [sys.executable, "-B", str(ROOT / "Scripts" / "Build" / script), *args],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(proc.returncode, 0, f"{script} failed:\n{proc.stdout}\n{proc.stderr}")

            # Generate manifest against the shadow dev ROM and assembled ROM
            dev_copy = tmp / "dev_copy.sfc"
            shutil.copyfile(src_rom, dev_copy)
            manifest = MANIFEST.generate_manifest(
                ROOT,
                rom_path=out_rom,
                dev_rom_path=dev_copy,
                experimental_page_tile16=True,
            )
            self.assertIn("expanded_objects", manifest)
            self.assertNotIn("expanded_doors", manifest)
            eo = manifest["expanded_objects"]
            self.assertEqual(
                set(eo.keys()),
                {"schema_version", "header_magic", "header_snes", "opcode", "catalog_path", "catalog_sha256"},
            )
            expected_sha = hashlib.sha256(
                (ROOT / "Data" / "dungeons" / "expanded_objects.json").read_bytes()
            ).hexdigest()
            self.assertEqual(eo["catalog_sha256"], expected_sha)


if __name__ == "__main__":
    unittest.main()
