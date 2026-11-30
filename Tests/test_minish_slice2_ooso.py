#!/usr/bin/env python3
"""Compiled 65816 LakeSNES tests for Minish Slice 2 OOSO objects (0x010..0x017) & PatternGrid."""
from __future__ import annotations

import json
import re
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
import test_expanded_objects as teo  # noqa: E402

TRACKS = tdtp.TRACKS
encode_expanded_object = teo.encode_expanded_object
_snes_to_pc = teo._snes_to_pc


def _decode_custom_object_bin(data: bytes) -> dict[tuple[int, int], int]:
    """Decode ALTTP custom object bytecode words into {(rel_x, rel_y): word}."""
    pos = 0
    seg_off = 0
    tiles: dict[tuple[int, int], int] = {}
    while pos + 2 <= len(data):
        hdr = struct.unpack_from("<H", data, pos)[0]
        pos += 2
        if hdr == 0:
            break
        cnt = hdr & 0x1F
        jmp = (hdr >> 8) & 0xFF
        cur = seg_off
        for _ in range(cnt):
            word = struct.unpack_from("<H", data, pos)[0]
            pos += 2
            rx = (cur >> 1) & 0x3F
            ry = (cur >> 7) & 0x3F
            tiles[(rx, ry)] = word
            cur += 2
        seg_off += jmp
    return tiles


class MinishSlice2OosoCompiledTests(unittest.TestCase):
    """Compiled 65816 tests for OOSO v1 PatternGrid (collision_kind=5) & Minish Slice 2."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory(prefix="oos-minish-slice2-")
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
        rom_path = tmp / "minish_slice2_test.sfc"
        rom_path.write_bytes(base_rom)
        sym_path = tmp / "minish_slice2_test.sym"
        asm_path = tmp / "minish_slice2_harness.asm"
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

; Synthetic test-only PatternGrid with 0xFF preserve sentinels at $73B000
assert pc() <= $73B000, "expanded_objects.asm exceeded test reservation $73B000"
org $73B000
Test_PatternGrid_PreserveFF:
  db 4, 3
  db $27, $FF, $64, $FF
  db $FF, $65, $FF, $01
  db $08, $FF, $FF, $09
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

    def _harness(self, *, extra_entries: dict[int, bytes] | None = None) -> tdtp.MiniSnesHarness:
        rom = bytearray(self.base_rom_bytes)
        if extra_entries:
            base_pc = _snes_to_pc(0x739010)
            hdr_pc = _snes_to_pc(0x739000)
            max_id = max(extra_entries.keys())
            cur_count = int.from_bytes(rom[hdr_pc + 6 : hdr_pc + 8], "little")
            if max_id >= cur_count:
                rom[hdr_pc + 6 : hdr_pc + 8] = (max_id + 1).to_bytes(2, "little")
            for eid, entry in extra_entries.items():
                assert len(entry) == 16
                off = base_pc + eid * 16
                rom[off : off + 16] = entry
        return tdtp.MiniSnesHarness(self.lib, rom)

    def _draw_object(
        self,
        h: tdtp.MiniSnesHarness,
        x0: int,
        y0: int,
        expanded_id: int,
        *,
        param: int = 0,
        flags: int = 0,
        buf_snes: int = 0x7E2000,
        room_id: int = 0x00DA,
    ) -> None:
        stream = encode_expanded_object(x0, y0, expanded_id, param=param, flags=flags)
        stream_pc = tdtp.TRACKS.snes_to_pc(0x2A8000)
        h.rom[stream_pc : stream_pc + len(stream)] = stream
        h.put16(0xA0, room_id)
        h.put16(0xB2, (param >> 2) & 3)
        h.put16(0xB4, param & 3)
        h.put16(0xB7, 0x8000)
        h.put8(0xB9, 0x2A)
        h.put16(0xBA, 0x0003)
        h.put16(0xBF, buf_snes & 0xFFFF)
        h.put8(0xC1, (buf_snes >> 16) & 0xFF)
        h.cpu.y = (y0 * 64 + x0) * 2
        ptr_f7 = int.from_bytes(self.base_rom_bytes[0x0083EE:0x0083F0], "little")
        h.run_rts(0x01, ptr_f7)

    def _run_room_collision(
        self,
        h: tdtp.MiniSnesHarness,
        room_id: int,
        layer0_objs: bytes,
        *,
        layer1_objs: bytes = b"",
        layer2_objs: bytes = b"",
        stream_snes: int = 0x2A8000,
    ) -> None:
        stream = (
            b"\x01\x10"
            + layer0_objs
            + b"\xFF\xFF"
            + layer1_objs
            + b"\xFF\xFF"
            + layer2_objs
            + b"\xFF\xFF"
        )
        if room_id >= 0x0140:
            spc = _snes_to_pc(stream_snes)
            h.rom[spc : spc + len(stream)] = stream
            ext_pc = _snes_to_pc(0x22FE20) + (room_id - 0x0140) * 3
            h.rom[ext_pc : ext_pc + 3] = stream_snes.to_bytes(3, "little")
        else:
            tdtp._write_room_stream_in_synthetic_rom(h.rom, room_id, stream, stream_snes)

        h.cpu.db = 0x7E
        h.cpu.sp = 0x01FF
        h.put16(0x00, 0x0001)
        h.put16(0xA0, room_id)
        h.put16(0xB4, 0x2000)
        h.put16(0x7F5F82, 0x5452)
        h.put16(0x7F5F84, room_id)
        h.cpu.k, h.cpu.pc = 0x01, 0xB955
        self.assertEqual(h.run_until((0x01B8FA, 0x01B95B)), 0x01B95B)
        self.assertEqual(h.cpu.sp, 0x01FF)
        self.assertEqual(h.cpu.db, 0x7E)

    def test_01_ooso_table_matches_json_and_bank73_bounds(self) -> None:
        pc_hdr = _snes_to_pc(0x739000)
        self.assertEqual(self.base_rom_bytes[pc_hdr : pc_hdr + 4], b"OOSO")
        ver, count, stride, flags = struct.unpack_from("<HHHH", self.base_rom_bytes, pc_hdr + 4)
        self.assertEqual((ver, count, stride, flags), (1, 0x0021, 16, 1))
        self.assertGreaterEqual(self.labels["ExpandedObj_Dispatch"], 0x739000)
        self.assertLessEqual(self.labels["ExpandedObj_Bank73_End"], 0x73D000)

        # Reserved gap slots $004..$00F must be clean null sentinels ($002-$003 are Kalyxo arch/crest)
        pc_entries = _snes_to_pc(0x739010)
        for gap_id in range(0x004, 0x010):
            off = pc_entries + gap_id * 16
            self.assertEqual(self.base_rom_bytes[off], 0)
            self.assertEqual(self.base_rom_bytes[off + 4], 0)

        doc = json.loads((ROOT / "Data" / "dungeons" / "expanded_objects.json").read_text(encoding="utf-8"))
        by_id = {int(o["id"], 16): o for o in doc["objects"]}
        self.assertEqual(
            sorted(by_id.keys()),
            [0x001, 0x002, 0x003] + list(range(0x010, 0x021)),
        )

        fp_path = ROOT / "Dungeons" / "Objects" / "Data" / "minish" / "resident_fingerprints.json"
        fp_doc = json.loads(fp_path.read_text(encoding="utf-8"))
        self.assertEqual(fp_doc["format"], "oos.uw-resident-art.v1")
        self.assertEqual(fp_doc["palette_ownership"]["half"], "low")
        fp_chars = set(fp_doc["sha256_by_character"].keys())
        self.assertEqual(len(fp_chars), 63)

        abyss_fp_path = ROOT / "Dungeons" / "Objects" / "Data" / "minish_abyss" / "resident_fingerprints.json"
        abyss_fp_doc = json.loads(abyss_fp_path.read_text(encoding="utf-8"))
        self.assertEqual(abyss_fp_doc["format"], "oos.uw-resident-art.v1")
        self.assertEqual(abyss_fp_doc["palette_ownership"]["half"], "low")
        abyss_fp_chars = set(abyss_fp_doc["sha256_by_character"].keys())
        self.assertEqual(abyss_fp_chars, {f"{ch:03X}" for ch in range(0x181, 0x1AD)})

        slot6_anim_protected = {f"{ch:03X}" for ch in range(0x1B0, 0x1D0)}
        self.assertEqual(fp_chars & slot6_anim_protected, set())
        self.assertEqual(abyss_fp_chars & slot6_anim_protected, set())

        for eid in range(0x010, 0x01F):
            obj = by_id[eid]
            allowed_fps = fp_chars if eid < 0x018 else abyss_fp_chars
            off = pc_entries + eid * 16
            draw_kind, entry_flags, w, h, col_kind, col_arg, var_cnt, rsv = struct.unpack_from(
                "<8B", self.base_rom_bytes, off
            )
            payload_snes = int.from_bytes(self.base_rom_bytes[off + 8 : off + 11], "little")
            aux_snes = int.from_bytes(self.base_rom_bytes[off + 11 : off + 14], "little")
            legacy = int.from_bytes(self.base_rom_bytes[off + 14 : off + 16], "little")

            self.assertEqual(w, obj["width_tiles"])
            self.assertEqual(h, obj["height_tiles"])
            self.assertEqual(col_kind, 5)
            self.assertEqual(col_arg, 0)
            self.assertEqual(rsv, 0)
            self.assertEqual(legacy, 0xFFFF)
            self.assertEqual(entry_flags, 0x01)

            hint_chars = {f"{int(tid, 16):03X}" for tid in obj["tileset_hint"]["tile_ids"]}
            self.assertEqual(hint_chars & slot6_anim_protected, set())
            used_chars: set[str] = set()

            # Verify PatternGrid binary payload at aux_ptr matches JSON grid
            aux_pc = _snes_to_pc(aux_snes)
            gw, gh = self.base_rom_bytes[aux_pc], self.base_rom_bytes[aux_pc + 1]
            self.assertEqual((gw, gh), (w, h))
            expected_grid = [int(cell, 16) for row in obj["collision"]["grid"] for cell in row]
            actual_grid = list(self.base_rom_bytes[aux_pc + 2 : aux_pc + 2 + gw * gh])
            self.assertEqual(actual_grid, expected_grid)

            # Verify tilemap binary payload matches repo .bin file and resident_fingerprints coverage
            if obj["draw_kind"] == "bytecode_tilemap":
                self.assertEqual(draw_kind, 1)
                self.assertEqual(var_cnt, 0)
                bin_bytes = (ROOT / obj["assets"]["default"]).read_bytes()
                pay_pc = _snes_to_pc(payload_snes)
                self.assertEqual(self.base_rom_bytes[pay_pc : pay_pc + len(bin_bytes)], bin_bytes)
                decoded = _decode_custom_object_bin(bin_bytes)
                for word in decoded.values():
                    if word:
                        ch = f"{word & 0x3FF:03X}"
                        self.assertNotIn(ch, slot6_anim_protected)
                        self.assertIn(ch, allowed_fps)
                        used_chars.add(ch)
            else:
                self.assertEqual(draw_kind, 2)
                variants = obj["assets"]["variants"]
                self.assertEqual(var_cnt, len(variants))
                vtable_pc = _snes_to_pc(payload_snes)
                for p_opt in obj["param_schema"]["values"]:
                    p_idx = p_opt["value"]
                    vspec = variants[p_opt["name"]]
                    vpos = vtable_pc + p_idx * 4
                    v_bc_snes = int.from_bytes(self.base_rom_bytes[vpos : vpos + 3], "little")
                    v_flip = self.base_rom_bytes[vpos + 3]
                    exp_flip = (0x01 if vspec.get("h_flip") else 0) | (0x02 if vspec.get("v_flip") else 0)
                    self.assertEqual(v_flip, exp_flip)
                    bin_bytes = (ROOT / vspec["file"]).read_bytes()
                    v_bc_pc = _snes_to_pc(v_bc_snes)
                    self.assertEqual(self.base_rom_bytes[v_bc_pc : v_bc_pc + len(bin_bytes)], bin_bytes)
                    decoded = _decode_custom_object_bin(bin_bytes)
                    for word in decoded.values():
                        if word:
                            ch = f"{word & 0x3FF:03X}"
                            self.assertNotIn(ch, slot6_anim_protected)
                            self.assertIn(ch, allowed_fps)
                            used_chars.add(ch)
            self.assertEqual(used_chars, hint_chars)

    def test_02_cart_stop_001_remains_intact(self) -> None:
        cart_bin = (ROOT / "Dungeons" / "Objects" / "Data" / "cart_stop.bin").read_bytes()
        _, tl, tr, _, bl, br, _ = struct.unpack("<7H", cart_bin)

        h = self._harness()
        try:
            # Visual check (north param=0 & south param=1)
            h.ram[0x2000:0x6000] = b"\xEE" * 0x4000
            self._draw_object(h, 8, 10, 0x001, param=0, flags=0)
            self.assertEqual(h.get16(0x7E2000 + (10 * 64 + 8) * 2), tl)
            self.assertEqual(h.get16(0x7E2000 + (10 * 64 + 9) * 2), tr)
            self.assertEqual(h.get16(0x7E2000 + (11 * 64 + 8) * 2), bl)
            self.assertEqual(h.get16(0x7E2000 + (11 * 64 + 9) * 2), br)

            # Collision check (auto-stop + explicit + bumper_solid)
            h.ram[0x12000:0x14000] = bytearray(0x2000)
            objs = (
                TRACKS.encode_type1(0x58, 10, 12, 1)
                + encode_expanded_object(10, 10, 0x001, param=4)
                + encode_expanded_object(14, 10, 0x001, param=3)
                + encode_expanded_object(18, 10, 0x001, param=5)
            )
            self._run_room_collision(h, 0x00DA, objs)
            for yy in (10, 11):
                for xx in (10, 11):
                    self.assertEqual(h.ram[0x12000 + yy * 64 + xx], 0xB7)
                for xx in (14, 15):
                    self.assertEqual(h.ram[0x12000 + yy * 64 + xx], 0xBA)
                for xx in (18, 19):
                    self.assertEqual(h.ram[0x12000 + yy * 64 + xx], 0x01)
        finally:
            h.close()

    def test_03_pot_portal_overturned_010_and_portals_draw_and_stamp_colmap(self) -> None:
        pot_bin = (ROOT / "Dungeons" / "Objects" / "Data" / "minish" / "pot_portal_overturned.bin").read_bytes()
        expected_tiles = _decode_custom_object_bin(pot_bin)
        expected_grid = [
            [0x27, 0x27, 0x27, 0x27],
            [0x27, 0x64, 0x64, 0x27],
            [0x27, 0x64, 0x64, 0x27],
            [0x27, 0x27, 0x27, 0x27],
        ]

        h = self._harness()
        try:
            # 1) Visual draw of 0x010 into $7E2000
            h.ram[0x2000:0x6000] = b"\xEE" * 0x4000
            self._draw_object(h, 12, 16, 0x010, param=0, flags=0)
            self.assertEqual(h.get16(0x7F5F82), 0x5452)
            self.assertEqual(h.get16(0x7F5F84), 0x00DA)
            for (rx, ry), word in expected_tiles.items():
                self.assertEqual(h.get16(0x7E2000 + ((16 + ry) * 64 + (12 + rx)) * 2), word)

            # 2) Zero-word preservation in 0x011 (pot_portal_upright has 0x0000 at (0,0) and (3,0))
            h.ram[0x2000:0x6000] = b"\xAA" * 0x4000
            self._draw_object(h, 20, 16, 0x011, param=0, flags=0)
            self.assertEqual(h.get16(0x7E2000 + (16 * 64 + 20) * 2), 0xAAAA)
            self.assertEqual(h.get16(0x7E2000 + (16 * 64 + 23) * 2), 0xAAAA)
            self.assertEqual(h.get16(0x7E2000 + (16 * 64 + 21) * 2), 0x198E)

            # 3) Collision stamp of 0x010 into $7F2000 (Layer 0) and $7F3000 (Layer 1)
            h.ram[0x12000:0x14000] = bytearray(0x2000)
            self._run_room_collision(
                h,
                0x00DA,
                encode_expanded_object(12, 16, 0x010),
                layer1_objs=encode_expanded_object(24, 18, 0x012),
            )
            for r_i, row in enumerate(expected_grid):
                for c_i, exp in enumerate(row):
                    self.assertEqual(h.ram[0x12000 + (16 + r_i) * 64 + (12 + c_i)], exp)
                    self.assertEqual(h.ram[0x13000 + (18 + r_i) * 64 + (24 + c_i)], exp)
                    self.assertEqual(h.ram[0x13000 + (16 + r_i) * 64 + (12 + c_i)], 0x00)
        finally:
            h.close()

    def test_04_wall_arch_ns_013_vflip_and_ew_014_hflip_plus_015_016_017(self) -> None:
        ns_bin = (ROOT / "Dungeons" / "Objects" / "Data" / "minish" / "wall_arch_ns.bin").read_bytes()
        ns_tiles = _decode_custom_object_bin(ns_bin)
        ew_bin = (ROOT / "Dungeons" / "Objects" / "Data" / "minish" / "wall_arch_ew.bin").read_bytes()
        ew_tiles = _decode_custom_object_bin(ew_bin)

        ns_grid = [
            [0x01, 0x01, 0x01, 0x01],
            [0x01, 0x65, 0x65, 0x01],
            [0x01, 0x65, 0x65, 0x01],
        ]
        ns_grid_vflip = list(reversed(ns_grid))

        ew_grid = [
            [0x01, 0x01, 0x01],
            [0x01, 0x65, 0x65],
            [0x01, 0x65, 0x65],
            [0x01, 0x01, 0x01],
        ]
        ew_grid_hflip = [list(reversed(r)) for r in ew_grid]

        h = self._harness()
        try:
            # Visual check: 0x013 V_FLIP (flags=0x02) and 0x014 H_FLIP (flags=0x01)
            h.ram[0x2000:0x6000] = b"\xEE" * 0x4000
            self._draw_object(h, 8, 6, 0x013, param=0, flags=0x02)
            for (rx, ry), word in ns_tiles.items():
                self.assertEqual(
                    h.get16(0x7E2000 + ((6 + (2 - ry)) * 64 + (8 + rx)) * 2),
                    word ^ 0x8000,
                )

            self._draw_object(h, 16, 6, 0x014, param=0, flags=0x01)
            for (rx, ry), word in ew_tiles.items():
                self.assertEqual(
                    h.get16(0x7E2000 + ((6 + ry) * 64 + (16 + (2 - rx))) * 2),
                    word ^ 0x4000,
                )

            # Collision check in OOSR v2 room $0145 via $22:FE20
            h.ram[0x12000:0x14000] = bytearray(0x2000)
            objs = (
                encode_expanded_object(6, 4, 0x013, param=0, flags=0x00)    # 4x3 upright
                + encode_expanded_object(12, 4, 0x013, param=0, flags=0x02) # 4x3 V_FLIP flag
                + encode_expanded_object(18, 4, 0x013, param=1, flags=0x00) # 4x3 south_wall variant (V-flip)
                + encode_expanded_object(6, 12, 0x014, param=0, flags=0x00) # 3x4 upright
                + encode_expanded_object(12, 12, 0x014, param=0, flags=0x01)# 3x4 H_FLIP flag
                + encode_expanded_object(18, 12, 0x014, param=1, flags=0x00)# 3x4 east_wall variant (H-flip)
                + encode_expanded_object(24, 12, 0x015)                     # 3x3 $65 floor_grate
                + encode_expanded_object(28, 12, 0x016, param=1)            # 2x2 $65 tiny_switch
                + encode_expanded_object(32, 12, 0x017, flags=0x04)         # 4x3 $65 root_crevice BOTH_BGS
            )
            self._run_room_collision(h, 0x0145, objs, stream_snes=0x2B9000)

            for r_i in range(3):
                for c_i in range(4):
                    self.assertEqual(h.ram[0x12000 + (4 + r_i) * 64 + (6 + c_i)], ns_grid[r_i][c_i])
                    self.assertEqual(h.ram[0x12000 + (4 + r_i) * 64 + (12 + c_i)], ns_grid_vflip[r_i][c_i])
                    self.assertEqual(h.ram[0x12000 + (4 + r_i) * 64 + (18 + c_i)], ns_grid_vflip[r_i][c_i])
                    self.assertEqual(h.ram[0x12000 + (12 + r_i) * 64 + (32 + c_i)], 0x65)
                    self.assertEqual(h.ram[0x13000 + (12 + r_i) * 64 + (32 + c_i)], 0x65)

            for r_i in range(4):
                for c_i in range(3):
                    self.assertEqual(h.ram[0x12000 + (12 + r_i) * 64 + (6 + c_i)], ew_grid[r_i][c_i])
                    self.assertEqual(h.ram[0x12000 + (12 + r_i) * 64 + (12 + c_i)], ew_grid_hflip[r_i][c_i])
                    self.assertEqual(h.ram[0x12000 + (12 + r_i) * 64 + (18 + c_i)], ew_grid_hflip[r_i][c_i])

            for r_i in range(3):
                for c_i in range(3):
                    self.assertEqual(h.ram[0x12000 + (12 + r_i) * 64 + (24 + c_i)], 0x65)
            for r_i in range(2):
                for c_i in range(2):
                    self.assertEqual(h.ram[0x12000 + (12 + r_i) * 64 + (28 + c_i)], 0x65)
        finally:
            h.close()

    def test_05_pattern_grid_ff_preserve_and_no_collision_skip(self) -> None:
        ff_entry = teo.ExpandedObjectsUnitAndCompiledTests._pack_ooso_entry(
            draw_kind=1,
            entry_flags=0x01,
            width=4,
            height=3,
            collision_kind=5,
            collision_arg=0,
            variant_count=0,
            payload_snes=self.labels["Minish_RootCrevice_Bin"],
            aux_snes=self.labels["Test_PatternGrid_PreserveFF"],
        )
        h = self._harness(extra_entries={0x01F: ff_entry})
        try:
            # 1) NO_COLLISION (flags=0x08) draws visuals, skips arming, and skips PatternGrid collision
            h.ram[0x2000:0x6000] = b"\xEE" * 0x4000
            self._draw_object(h, 4, 4, 0x010, flags=0x08)
            self.assertEqual(h.get16(0x7F5F82), 0x0000)  # collision NOT armed
            self.assertNotEqual(h.get16(0x7E2000 + (4 * 64 + 4) * 2), 0xEEEE)  # visuals drawn

            # Seed sentinel byte pattern across $7F2000/$7F3000 before collision run
            for idx in range(0x1000):
                h.ram[0x12000 + idx] = 0x5A
                h.ram[0x13000 + idx] = 0x6B

            objs = (
                encode_expanded_object(2, 2, 0x010, flags=0x08)   # NO_COLLISION -> untouched
                + encode_expanded_object(8, 2, 0x013, flags=0x0A) # V_FLIP + NO_COLLISION -> untouched
                + encode_expanded_object(14, 2, 0x014, flags=0x09)# H_FLIP + NO_COLLISION -> untouched
                + encode_expanded_object(20, 4, 0x01F, flags=0x00)# Test_PatternGrid_PreserveFF upright
                + encode_expanded_object(26, 4, 0x01F, flags=0x03)# Test_PatternGrid_PreserveFF H+V flip
            )
            self._run_room_collision(h, 0x00DA, objs)

            # Verify NO_COLLISION instances left $7F2000 completely untouched (0x5A)
            for yy in range(2, 6):
                for xx in range(2, 6):
                    self.assertEqual(h.ram[0x12000 + yy * 64 + xx], 0x5A)
                for xx in range(8, 12):
                    if yy < 5:
                        self.assertEqual(h.ram[0x12000 + yy * 64 + xx], 0x5A)
                for xx in range(14, 17):
                    self.assertEqual(h.ram[0x12000 + yy * 64 + xx], 0x5A)

            # Verify 0xFF cells preserve 0x5A upright at (20,4)
            expected_upright = [
                [0x27, 0x5A, 0x64, 0x5A],
                [0x5A, 0x65, 0x5A, 0x01],
                [0x08, 0x5A, 0x5A, 0x09],
            ]
            for r_i, row in enumerate(expected_upright):
                for c_i, exp in enumerate(row):
                    self.assertEqual(h.ram[0x12000 + (4 + r_i) * 64 + (20 + c_i)], exp)

            # Verify 0xFF cells preserve 0x5A under H+V flip at (26,4)
            expected_hv = [
                [0x09, 0x5A, 0x5A, 0x08],
                [0x01, 0x5A, 0x65, 0x5A],
                [0x5A, 0x64, 0x5A, 0x27],
            ]
            for r_i, row in enumerate(expected_hv):
                for c_i, exp in enumerate(row):
                    self.assertEqual(h.ram[0x12000 + (4 + r_i) * 64 + (26 + c_i)], exp)
        finally:
            h.close()

    def test_06_asm_placement_lists_stamp_colmap(self) -> None:
        """expanded_object_placements.asm lists stamp layer 0 after the room's own three lists."""

        def col(h: tdtp.MiniSnesHarness, x: int, y: int) -> int:
            return h.ram[0x12000 + y * 64 + x]

        h = self._harness()
        try:
            # $4A: upright pot (40,48) and two root crevices (51,15) + (55,15).
            h.ram[0x12000:0x14000] = bytearray(0x2000)
            self._run_room_collision(h, 0x004A, b"")
            self.assertEqual(col(h, 40, 48), 0x27)
            self.assertEqual(col(h, 41, 49), 0x64)
            self.assertEqual(col(h, 42, 50), 0x64)
            self.assertEqual(col(h, 43, 51), 0x27)
            for x in range(51, 59):
                for y in range(15, 18):
                    self.assertEqual(col(h, x, y), 0x65, (x, y))
            self.assertEqual(col(h, 51, 18), 0x00)

            # $4B: east-wall arch (H-flip variant) at (25,16), south-wall arch (V-flip) at (46,26).
            h.ram[0x12000:0x14000] = bytearray(0x2000)
            self._run_room_collision(h, 0x004B, b"")
            self.assertEqual([col(h, x, 16) for x in range(25, 28)], [0x01, 0x01, 0x01])
            self.assertEqual([col(h, x, 17) for x in range(25, 28)], [0x65, 0x65, 0x01])
            self.assertEqual([col(h, x, 17) for x in range(37, 40)], [0x01, 0x65, 0x65])
            self.assertEqual([col(h, x, 26) for x in range(46, 50)], [0x01, 0x65, 0x65, 0x01])
            self.assertEqual([col(h, x, 28) for x in range(46, 50)], [0x01, 0x01, 0x01, 0x01])
            self.assertEqual([col(h, x, 38) for x in range(46, 50)], [0x01, 0x65, 0x65, 0x01])

            # $5B: solid giant acorns ($FF corners keep), walkable leaf, NO_COL exit arch untouched.
            h.ram[0x12000:0x14000] = b"\x5A" * 0x2000
            self._run_room_collision(h, 0x005B, b"")
            self.assertEqual([col(h, x, 23) for x in range(38, 44)], [0x5A, 1, 1, 1, 1, 0x5A])
            self.assertEqual([col(h, x, 27) for x in range(38, 44)], [0x5A, 1, 1, 1, 1, 1])
            self.assertEqual([col(h, x, 27) for x in range(52, 58)], [1, 1, 1, 1, 1, 0x5A])  # H_FLIP
            self.assertEqual([col(h, x, 37) for x in range(36, 44)], [0, 0, 0] + [0x5A] * 5)
            for x in range(46, 50):
                for y in range(57, 60):
                    self.assertEqual(col(h, x, y), 0x5A, (x, y))

            # A room with no list is untouched.
            h.ram[0x12000:0x14000] = b"\x5A" * 0x2000
            self._run_room_collision(h, 0x00DA, b"")
            self.assertEqual(bytes(h.ram[0x12000:0x13000]), b"\x5A" * 0x1000)
        finally:
            h.close()


if __name__ == "__main__":
    unittest.main()
