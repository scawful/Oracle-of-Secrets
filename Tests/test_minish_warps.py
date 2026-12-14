#!/usr/bin/env python3
"""Compiled 65816 + static verification tests for Option C Phase 1 ASM Core.

Verifies:
  (a) WRAM `MinishReturn_Ctx` ($7ED200..$7ED235, 54 B), Bank $62 layout/bounds
      (`MinishDoor_WarpTable` & `MinishWarps_Bank62*` strictly < $62BFC0,
      `OOSR2_CustomCollisionPtrs` at $62BFC0..$62BFEF < $62C000),
      `Config/allocation_ownership.json` claims, and zero Bank $73 touch.
  (b) Disjoint OOSR v2 ($0140..$014F) bounds fixes:
      - `CustomRoomCollision`: $0140..$014F route to `OOSR2_CustomCollisionPtrs`
        (zero-default -> no COLMAPA corruption, `$0200` updated; synthetic entry
        patches COLMAPA cleanly), and `>= $0150` skips via `.plp_rtl`.
      - `wall_profile_selector.asm` & `WallSel_GetSyncStyle`: `< $0150` bounds
        in disasm/opcodes + 65816 execution on $0140, $014F, and $0150.
  (c) `MinishDoor_WarpTable`, `MinishWarp_Tick`, `MinishWarp_PushReturnCtx`,
      `MinishWarp_RestoreReturnCtx`, `MinishWarp_CheckAndTrigger`,
      `MinishWarp_PreserveMaskOnLoad`, `MinishWarp_PreserveMaskOnLoad_DW`,
      and `StartupMasks` return-context clear on compiled ROM via LakeSNES.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import struct
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = REPO_ROOT / "Tests"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import test_shrine_origins as tso  # noqa: E402

# Hardware / WRAM addresses
IN_GAME_MODE = 0x7E0010
IN_GAME_SUBMODE = 0x7E0011
INDOORS = 0x7E001B
LINK_Y = 0x7E0020
LINK_X = 0x7E0022
LINK_DIR = 0x7E002F
LINK_STATE = 0x7E005D
OW_AREA = 0x7E008A
ROOM_INDEX = 0x7E00A0
ROOM_INDEX_B = 0x7E00A2
CUR_TILE_TYPE = 0x7E00B4
LINK_GFX = 0x7E00BC
CAM_X = 0x7E00E2
CAM_Y = 0x7E00E8
LINK_LAYER = 0x7E00EE
ENTRANCE_MODE = 0x7E010C
DEADLOAD = 0x7E010A
CUSTOM_COL_FLAG = 0x7E0200
CURRENT_MASK = 0x7E02B2
BUNNY_FLAG = 0x7E02E0
RABBIT_FLAG = 0x7E0056
LOCK_INPUT = 0x7E02E4
CACHED_AREA = 0x7E040A
OW_BGSY = 0x7E0708
OW_BGSX = 0x7E070C
EXIT_CACHE_AREA = 0x7EC140
EXIT_CACHE_TILEMAP = 0x7EC142
EXIT_CACHE_Y = 0x7EC148
EXIT_CACHE_X = 0x7EC14A
EXIT_CACHE_OFFSET = 0x7EC14E
EXIT_CACHE_BX0 = 0x7EC150
EXIT_CACHE_BX1 = 0x7EC152
EXIT_CACHE_B0 = 0x7EC154
EXIT_CACHE_B1 = 0x7EC15C
EXIT_CACHE_MAINGFX = 0x7EC164
EXIT_CACHE_B2 = 0x7EC16A
OW_TILEMAP_IDX = 0x7E001C
OW_VRAM_OFFSET = 0x7E0084
OW_BOUNDS_X0 = 0x7E0618
OW_BOUNDS_X1 = 0x7E061C
OW_BOUNDS_0 = 0x7E0600
OW_BOUNDS_1 = 0x7E0610
OW_BOUNDS_2 = 0x7E0624
OW_SUBSCREEN_Y0 = 0x7E0696
OW_SUBSCREEN_Y1 = 0x7E0698
OW_MAIN_GFX = 0x7E0AA0
COLMAP_A = 0x7F2000
MOON_PEARL = 0x7EF357
SAVED_WORLD = 0x7EF3CA

MINISH_RETURN_CTX = 0x7ED200
MINISH_RETURN_VALID = 0x7ED200
MINISH_RETURN_MODE = 0x7ED201
MINISH_RETURN_INDOORS = 0x7ED202
MINISH_RETURN_FACING = 0x7ED203
MINISH_RETURN_AREA_ROOM = 0x7ED204
MINISH_RETURN_X = 0x7ED206
MINISH_RETURN_Y = 0x7ED208
MINISH_RETURN_SCROLL_X = 0x7ED20A
MINISH_RETURN_SCROLL_Y = 0x7ED20C
MINISH_RETURN_LAYER = 0x7ED20E
MINISH_RETURN_WORLD = 0x7ED20F
MINISH_RETURN_OW_TILEMAP = 0x7ED210
MINISH_RETURN_OW_OFFSET = 0x7ED212
MINISH_RETURN_OW_BX0 = 0x7ED214
MINISH_RETURN_OW_BX1 = 0x7ED216
MINISH_RETURN_OW_B0 = 0x7ED218
MINISH_RETURN_OW_B1 = 0x7ED220
MINISH_RETURN_OW_B2 = 0x7ED228
MINISH_RETURN_OW_MAINGFX = 0x7ED230
MINISH_RETURN_EXIT_HOLD = 0x7ED234
MINISH_RETURN_PENDING_FACING = 0x7ED235
MINISH_OOSR_PENDING = 0x7ED236
MINISH_OOSR_DIR = 0x7ED237
MINISH_OOSR_ROOM = 0x7ED238
MINISH_OOSR_X = 0x7ED23A
MINISH_OOSR_Y = 0x7ED23C
MINISH_RETURN_END = 0x7ED23F


def _snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def _pack_warp_entry(
    *,
    src_flags: int,
    src_id: int,
    tx_min: int,
    tx_max: int,
    ty_min: int,
    ty_max: int,
    req_dir: int,
    dst_kind: int,
    dst_id: int,
    dst_x: int,
    dst_y: int,
    dst_dir: int,
) -> bytes:
    entry = struct.pack(
        "<BHBBBBBBHHH B".replace(" ", ""),
        src_flags,
        src_id,
        tx_min,
        tx_max,
        ty_min,
        ty_max,
        req_dir,
        dst_kind,
        dst_id,
        dst_x,
        dst_y,
        dst_dir,
    )
    assert len(entry) == 16
    return entry


def _parse_wla_addr_to_source(sym_text: str) -> dict[int, str]:
    """Map SNES address -> normalized source file from WLA .sym [addr-to-line mapping]."""
    files: dict[int, str] = {}
    addrs: dict[int, str] = {}
    section = ""
    file_re = re.compile(r"^([0-9A-Fa-f]+)\s+[0-9A-Fa-f]+\s+(.+)$")
    map_re = re.compile(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+([0-9A-Fa-f]+):([0-9A-Fa-f]+)")
    for raw in sym_text.splitlines():
        line = raw.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line
            continue
        if section == "[source files]":
            m = file_re.match(line)
            if m:
                files[int(m.group(1), 16)] = m.group(2).replace("\\", "/")
        elif section == "[addr-to-line mapping]":
            m = map_re.match(line)
            if m:
                snes = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
                fid = int(m.group(3), 16)
                addrs[snes] = files.get(fid, "")
    return addrs


# Row 546 variants: D1 $004B Lamp room pot key at Tile8 (15,16).
D1_4B_POT_KEY_POS = 0x081E          # (16 * 64 + 15) * 2; z3ed dungeon-list-pot-items $04B index 2, item $08
D1_DUNGEON_ID = 0x06                # $040C in D1 Mushroom Grotto (see test_k D1Warp_Quadrant)
D1_KEY_SLOT = 0x7EF37C + D1_DUNGEON_ID // 2
SMALL_KEYS = 0x7EF36F
GAME_STATE = 0x7EF3C5
ROOM_FLAGS_4A = 0x7EF094
ROOM_FLAGS_4B = 0x7EF096
POT_KEY_SPRITE_SLOT = 5
# label -> (mask, MinishTinyRoom_Active, Link X, Link Y, facing); same entries as test_l.
D1_4B_PASSAGES = {
    "NW->NE": (0x05, 0x00, 0x1600 + 25 * 8, 0x0800 + 16 * 8, 0x06),
    "NE->NW": (0x05, 0x00, 0x1600 + 38 * 8, 0x0800 + 16 * 8, 0x04),
    "NE->SE": (0x05, 0x00, 0x1600 + 46 * 8, 0x0800 + 24 * 8, 0x02),
    "SE->NE": (0x00, 0x01, 0x1600 + 46 * 8, 0x0800 + 38 * 8, 0x00),
}
D1_4B_ROUND_TRIP = ("NW->NE", "NE->NW")
D1_4B_FULL_LOOP = ("NW->NE", "NE->SE", "SE->NE", "NE->NW")


class _SramCpu(tso.OriginsCpu):
    """OriginsCpu plus LoROM battery SRAM ($70-$7D:0000-7FFF, 32 KiB mirror)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.sram = bytearray(0x8000)

    @staticmethod
    def _sram_offset(addr: int) -> int | None:
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if 0x70 <= bank <= 0x7D and lo < 0x8000:
            return lo
        return None

    def _read(self, addr: int) -> int:
        off = self._sram_offset(addr)
        if off is not None and addr not in self.stubs:
            return self.sram[off]
        return super()._read(addr)

    def _write(self, addr: int, val: int) -> None:
        off = self._sram_offset(addr)
        if off is not None:
            self.sram[off] = val & 0xFF
            return
        super()._write(addr, val)


class MinishWarpsPhase1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._ctx = None
        env_rom = os.environ.get("OOS_TEST_ROM")
        env_sym = os.environ.get("OOS_TEST_SYM")
        if env_rom and env_sym and Path(env_rom).is_file() and Path(env_sym).is_file():
            rom_path = Path(env_rom)
            sym_path = Path(env_sym)
        else:
            base_rom = tso._find_base_rom_readonly()
            asar = tso._find_asar()
            z3ed = tso._find_z3ed()
            if not base_rom or not asar or not z3ed:
                raise unittest.SkipTest("asar, z3ed, or read-only oos168.sfc missing")
            cls._ctx, rom_path, sym_path, _log, *_ = tso._build_shadow_rom(
                base_rom, asar, z3ed
            )

        cls.lib = tso._get_lakesnes_lib()
        if not cls.lib:
            raise unittest.SkipTest("LakeSNES native library missing")

        cls.rom_bytes = rom_path.read_bytes()
        cls.sym_text = sym_path.read_text(encoding="utf-8", errors="replace")
        cls.labels = tso._parse_wla_symbols(sym_path)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._ctx is not None:
            cls._ctx.cleanup()
            cls._ctx = None

    def _cpu(self) -> tso.OriginsCpu:
        return tso.OriginsCpu(self.lib, bytearray(self.rom_bytes), self.labels)

    def _sym(self, name: str) -> int:
        if name in self.labels:
            return self.labels[name]
        alt = f"Oracle_{name}"
        if alt in self.labels:
            return self.labels[alt]
        raise KeyError(name)

    def test_a_symbols_wram_bank62_and_zero_bank73_contract(self) -> None:
        # 1) WRAM MinishReturn_Ctx ($7ED200..$7ED235, strictly between Lens_HdmaTableEnd and TimeState)
        expected_wram = {
            "Lens_HdmaTableEnd": 0x7ED200,
            "MinishReturn_WramStart": 0x7ED200,
            "MinishReturn_Ctx": 0x7ED200,
            "MinishReturn_Valid": 0x7ED200,
            "MinishReturn_Mode": 0x7ED201,
            "MinishReturn_Indoors": 0x7ED202,
            "MinishReturn_Facing": 0x7ED203,
            "MinishReturn_AreaOrRoom": 0x7ED204,
            "MinishReturn_X": 0x7ED206,
            "MinishReturn_Y": 0x7ED208,
            "MinishReturn_ScrollX": 0x7ED20A,
            "MinishReturn_ScrollY": 0x7ED20C,
            "MinishReturn_Layer": 0x7ED20E,
            "MinishReturn_SavedWorld": 0x7ED20F,
            "MinishReturn_OwTilemapIdx": 0x7ED210,
            "MinishReturn_OwOffset": 0x7ED212,
            "MinishReturn_OwBoundsX0": 0x7ED214,
            "MinishReturn_OwBoundsX1": 0x7ED216,
            "MinishReturn_OwBounds0": 0x7ED218,
            "MinishReturn_OwBounds1": 0x7ED220,
            "MinishReturn_OwBounds2": 0x7ED228,
            "MinishReturn_OwMainGfx": 0x7ED230,
            "MinishReturn_ExitHold": 0x7ED234,
            "MinishReturn_PendingFacing": 0x7ED235,
            "MinishOosr_Pending": 0x7ED236,
            "MinishOosr_Dir": 0x7ED237,
            "MinishOosr_Room": 0x7ED238,
            "MinishOosr_X": 0x7ED23A,
            "MinishOosr_Y": 0x7ED23C,
            "MinishReturn_WramEnd": 0x7ED23F,
            "MinishTinyRoom_Active": 0x7ED23E,
        }
        for name, addr in expected_wram.items():
            self.assertEqual(self._sym(name), addr, f"{name} mismatch")
        self.assertLessEqual(self._sym("MinishReturn_WramEnd"), self._sym("TimeState"))

        # 2) Config/allocation_ownership.json matches exact WRAM & Bank $62 claims
        alloc = json.loads((REPO_ROOT / "Config" / "allocation_ownership.json").read_text())
        self.assertIn("shared:Masks/minish_warps.asm", alloc["sources"])
        self.assertIn("shared:Dungeons/Collision/custom_collision.asm", alloc["sources"])
        claims = {c["id"]: c for c in alloc["claims"]}
        self.assertEqual(
            (claims["minish_warps_return_wram_7ed200"]["base"], claims["minish_warps_return_wram_7ed200"]["size"]),
            (0x7ED200, 63),
        )
        self.assertEqual(
            (claims["minish_warps_bank62"]["base"], claims["minish_warps_bank62"]["size"]),
            (0x62A800, 0x62BFC0 - 0x62A800),
        )
        self.assertEqual(
            (claims["oosr2_custom_collision_ptrs_bank62"]["base"], claims["oosr2_custom_collision_ptrs_bank62"]["size"]),
            (0x62BFC0, 48),
        )

        # 3) Bank $62 layout: MinishWarps in $62A800..$62BFBF, clear of Shrine ($62:9704) & < OOSR2_CustomCollisionPtrs ($62BFC0)
        start = self._sym("MinishWarps_Bank62Start")
        end = self._sym("MinishWarps_Bank62End")
        self.assertEqual(start, 0x62A800)
        self.assertLess(start, end)
        self.assertLessEqual(end, 0x62BFC0)
        for fn in (
            "MinishDoor_WarpTable",
            "MinishWarp_Tick",
            "MinishWarp_PushReturnCtx",
            "MinishWarp_RestoreReturnCtx",
            "MinishWarp_CheckAndTrigger",
            "MinishWarp_PreserveMaskOnLoad",
            "MinishWarp_PreserveMaskOnLoad_DW",
            "MinishWarp_ApplyOosrEntrance",
        ):
            addr = self._sym(fn)
            self.assertTrue(start <= addr < end, f"{fn}=${addr:06X} outside [{start:06X}, {end:06X})")

        # Four doorway pairs ($63 mill, $5A<->$014C south, $014C north<->$58 tree-mouth, $58<->$014D Minish house) precede the terminator.
        table_pc = _snes_to_pc(self._sym("MinishDoor_WarpTable"))
        rows = [self.rom_bytes[table_pc+i*16:table_pc+(i+1)*16] for i in range(8)]
        self.assertEqual([(r[0], int.from_bytes(r[1:3], "little"), r[7], r[8]) for r in rows],
                         [(1, 0x63, 0, 0), (2, 0x14B, 2, 1),
                          (9, 0x5A, 0, 0), (10, 0x14C, 2, 3),
                          (26, 0x14C, 0, 3), (25, 0x58, 0, 0),
                          (1, 0x58, 0, 0), (2, 0x14D, 2, 1)])
        # D1 Grotto: $4B roots/arches, $3B NE roots -> $5B arena, $5B exit back to $3B.
        d1_rows = [self.rom_bytes[table_pc+i*16:table_pc+(i+1)*16] for i in range(8, 14)]
        self.assertEqual([(r[0], int.from_bytes(r[1:3], "little"), r[7], r[8]) for r in d1_rows],
                         [(2, 0x4B, 6, 0), (2, 0x4B, 4, 0), (2, 0x4B, 2, 0),
                          (10, 0x4B, 0, 0), (2, 0x3B, 2, 0), (10, 0x5B, 2, 0)])
        self.assertEqual(self.rom_bytes[table_pc+14*16:table_pc+14*16+2], b"\xFF\xFF")

        # Compiled LinkMain_FrameHook must wire JSL MinishWarp_Tick|$800000
        frame_hook_pc = _snes_to_pc(self._sym("LinkMain_FrameHook"))
        tick_jsl = b"\x22" + (self._sym("MinishWarp_Tick") | 0x800000).to_bytes(3, "little")
        self.assertIn(tick_jsl, self.rom_bytes[frame_hook_pc : frame_hook_pc + 96])

        # OOSR2_CustomCollisionPtrs is 48 zero bytes at $62BFC0..$62BFEF
        ptrs_addr = self._sym("OOSR2_CustomCollisionPtrs")
        self.assertEqual(ptrs_addr, 0x62BFC0)
        ptrs_pc = _snes_to_pc(ptrs_addr)
        self.assertEqual(self.rom_bytes[ptrs_pc : ptrs_pc + 48], b"\x00" * 48)

        # 4) Zero Bank $73 touch from any Option C Phase 1 source file
        addr_map = _parse_wla_addr_to_source(self.sym_text)
        phase1_suffixes = (
            "Masks/minish_warps.asm",
            "Dungeons/Collision/custom_collision.asm",
            "Dungeons/wall_profile_selector.asm",
            "Dungeons/Data/wall_profiles/wall_profiles.asm",
            "Core/symbols.asm",
            "Masks/mask_routines.asm",
        )
        bank73_hits = [
            (f"${snes:06X}", src)
            for snes, src in addr_map.items()
            if (snes >> 16) == 0x73 and any(src.endswith(sfx) for sfx in phase1_suffixes)
        ]
        self.assertEqual(bank73_hits, [])

    def test_b_oosr2_custom_collision_and_wall_profile_bounds_65816(self) -> None:
        cpu = self._cpu()
        try:
            # 1) CustomRoomCollision: $0140..$014F default $000000 -> no COLMAP write & $0200++
            for rid in (0x0140, 0x014F):
                cpu.clear_state()
                cpu.word(ROOM_INDEX, rid)
                cpu.word(CUR_TILE_TYPE, 0x2000)
                cpu.word(CUSTOM_COL_FLAG, 0x0000)
                cpu.put(COLMAP_A, 0xA5)
                cpu.call("CustomRoomCollision", db=0x01, long_call=True, m8=False, x8=False)
                self.assertEqual(cpu.get16(CUSTOM_COL_FLAG), 0x0001)
                self.assertEqual(cpu.get(COLMAP_A), 0xA5)

            # 2) Patch OOSR2_CustomCollisionPtrs[$0140] -> synthetic stream at $62BF00
            stream_snes = 0x62BF00
            stream_pc = _snes_to_pc(stream_snes)
            offset = 4 * 64 + 5  # row 4, col 5
            # Single-tile stream: $F0F0 marker, dw offset, db tile($27), $FFFF end
            stream = struct.pack("<HHBH", 0xF0F0, offset, 0x27, 0xFFFF)
            ptrs_pc = _snes_to_pc(self._sym("OOSR2_CustomCollisionPtrs"))
            cpu.rom[stream_pc : stream_pc + len(stream)] = stream
            cpu.rom[ptrs_pc : ptrs_pc + 3] = stream_snes.to_bytes(3, "little")
            # Put non-zero bait right past $62BFEF for $0150 bounds check
            cpu.rom[ptrs_pc + 48 : ptrs_pc + 51] = b"\x00\xBF\x62"

            cpu.clear_state()
            cpu.word(ROOM_INDEX, 0x0140)
            cpu.word(CUR_TILE_TYPE, 0x2000)
            cpu.put(COLMAP_A + offset, 0x00)
            cpu.call("CustomRoomCollision", db=0x01, long_call=True, m8=False, x8=False)
            self.assertEqual(cpu.get(COLMAP_A + offset), 0x27)

            # Room $0150 must exit at CMP #$0150 : BCS .plp_rtl without reading ptr+48
            cpu.clear_state()
            cpu.word(ROOM_INDEX, 0x0150)
            cpu.word(CUR_TILE_TYPE, 0x2000)
            cpu.put(COLMAP_A + offset, 0x5A)
            cpu.call("CustomRoomCollision", db=0x01, long_call=True, m8=False, x8=False)
            self.assertEqual(cpu.get(COLMAP_A + offset), 0x5A)

            # 3) Wall profiles: CMP.w #$0150 ($C9 $50 $01) in WallSel_Common, HeaderGfx, GetSyncStyle
            for sym_name in ("WallSel_Common", "WallSel_HeaderGfx", "WallSel_GetSyncStyle"):
                pc = _snes_to_pc(self._sym(sym_name))
                window = self.rom_bytes[pc : pc + 48]
                self.assertIn(b"\xC9\x50\x01", window, f"{sym_name} missing CMP.w #$0150")
                self.assertNotIn(b"\xC9\x40\x01", window, f"{sym_name} kept stale CMP.w #$0140")

            # Derive expected OOSR v2 ($0140..$014F) bindings from wall_profiles.json + kit sync_styles
            # (unassigned slots stay $00; bound interiors e.g. $0147/$0148/$014D/$014F match config).
            wp_cfg = json.loads(
                (REPO_ROOT / "Dungeons/Data/wall_profiles/wall_profiles.json").read_text(
                    encoding="utf-8"
                )
            )
            wp_by_name = {p["name"]: p for p in wp_cfg["profiles"]}
            expected_oosr2_prof = bytearray(16)
            expected_oosr2_sync = bytearray(16)
            for grp in wp_cfg["groups"]:
                if grp.get("world") is not None:
                    continue
                oosr2_rids = [int(r, 16) for r in grp["rooms"] if 0x0140 <= int(r, 16) < 0x0150]
                if not oosr2_rids:
                    continue
                prof = wp_by_name[grp["profile"]]
                kit_name = prof.get("kit")
                sync_val = 0
                if kit_name:
                    kit_doc = json.loads(
                        (REPO_ROOT / "Dungeons/Data/kits" / f"{kit_name}.kit.json").read_text(
                            encoding="utf-8"
                        )
                    )
                    raw_sync = kit_doc.get("sync_style")
                    if raw_sync is not None:
                        sync_val = (
                            int(raw_sync.strip().lstrip("$"), 16)
                            if isinstance(raw_sync, str)
                            else int(raw_sync)
                        )
                for rid in oosr2_rids:
                    expected_oosr2_prof[rid - 0x0140] = prof["id"]
                    expected_oosr2_sync[rid - 0x0140] = sync_val

            # 4) WallSel_GetSyncStyle 65816 CPU check on $0140..$014F vs $0150
            sync_pc = _snes_to_pc(self._sym("WallSel_RoomSyncStyle"))
            self.assertEqual(
                self.rom_bytes[sync_pc + 0x140 : sync_pc + 0x150],
                bytes(expected_oosr2_sync),
            )
            for rid, expected_a in (
                (0x014D, expected_oosr2_sync[0x0D]),
                (0x014F, expected_oosr2_sync[0x0F]),
                (0x0150, 0x00),
            ):
                cpu.clear_state()
                cpu.word(ROOM_INDEX, rid)
                cpu.call("WallSel_GetSyncStyle", db=0x63, long_call=True, m8=True, x8=True)
                self.assertEqual(cpu.cpu.a & 0xFF, expected_a, f"live room=${rid:03X}")
            cpu.rom[sync_pc + 0x140] = 0x03
            cpu.rom[sync_pc + 0x14F] = 0x02

            for rid, expected_a in ((0x0140, 0x03), (0x014F, 0x02), (0x0150, 0x00)):
                cpu.clear_state()
                cpu.word(ROOM_INDEX, rid)
                cpu.call("WallSel_GetSyncStyle", db=0x63, long_call=True, m8=True, x8=True)
                self.assertEqual(cpu.cpu.a & 0xFF, expected_a, f"room=${rid:03X}")

            # 5) WallSel_RoomProfile $0140..$014F matches wall_profiles.json, and WallSel_HeaderGfx clamps >= $0150
            prof_pc = _snes_to_pc(self._sym("WallSel_RoomProfile"))
            self.assertEqual(
                self.rom_bytes[prof_pc + 0x140 : prof_pc + 0x150],
                bytes(expected_oosr2_prof),
            )
            bs_pc = _snes_to_pc(self._sym("WallSel_ProfileBlockset"))
            # Test WallSel_HeaderGfx at $014F vs $0150: $0D/$0E points to [$00, $09] in RAM ($7E1000)
            p14f = expected_oosr2_prof[0x0F]
            expected_bs_14f = (
                self.rom_bytes[bs_pc + p14f - 1]
                if p14f and self.rom_bytes[bs_pc + p14f - 1] != 0xFF
                else 0x09
            )
            cpu.clear_state()
            cpu.put(0x7E1001, 0x09)
            cpu.put(0x7E0AA2, 0x00)
            cpu.word(0x7E000D, 0x1000)
            cpu.put(0x7E000F, 0x7E)
            cpu.word(ROOM_INDEX, 0x014F)
            cpu.call("WallSel_HeaderGfx", db=0x44, long_call=True, m8=True, x8=True, y=0)
            self.assertEqual(cpu.get(0x7E0AA2), expected_bs_14f)

            # Active bounds check: patch $014F to profile 2 (private blockset != $FF) while $0150 stays clamped
            private_bs = self.rom_bytes[bs_pc + 1]
            self.assertNotEqual(private_bs, 0xFF)
            cpu.rom[prof_pc + 0x14F] = 0x02
            cpu.rom[prof_pc + 0x150] = 0x02

            cpu.clear_state()
            cpu.put(0x7E1001, 0x09)
            cpu.put(0x7E0AA2, 0x00)
            cpu.word(0x7E000D, 0x1000)
            cpu.put(0x7E000F, 0x7E)
            cpu.word(ROOM_INDEX, 0x014F)
            cpu.call("WallSel_HeaderGfx", db=0x44, long_call=True, m8=True, x8=True, y=0)
            self.assertEqual(cpu.get(0x7E0AA2), private_bs)

            cpu.clear_state()
            cpu.put(0x7E1001, 0x09)
            cpu.put(0x7E0AA2, 0x00)
            cpu.word(0x7E000D, 0x1000)
            cpu.put(0x7E000F, 0x7E)
            cpu.word(ROOM_INDEX, 0x0150)
            cpu.call("WallSel_HeaderGfx", db=0x44, long_call=True, m8=True, x8=True, y=0)
            self.assertEqual(cpu.get(0x7E0AA2), 0x09)
        finally:
            cpu.close()

    def test_abyss_entrances_and_restored_dream_root_exit(self):
        for area, room, tx, ty, form, ret_tx, ret_ty in (
            (0x63, 0x14B, 94, 14, 5, 29, 56),
            (0x5A, 0x14C, 35, 10, 6, 29, 56),
            (0x5A, 0x14C, 35, 10, 5, 29, 56),
            (0x58, 0x14D, 50, 30, 5, 16, 54),
        ):
            with self.subTest(area=area, room=room, form=form):
                cpu = self._cpu()
                try:
                    cpu.clear_state()
                    cpu.put(IN_GAME_MODE, 9)
                    cpu.word(OW_AREA, area)
                    ox = (area & 7) * 512
                    oy = ((area & 63) >> 3) * 512
                    cpu.word(OW_BGSX, ox//8)
                    cpu.word(OW_BGSY, oy)
                    x, y = ox+tx*8-8, oy+ty*8-16
                    cpu.word(LINK_X, x)
                    cpu.word(LINK_Y, y)
                    if area in (0x63, 0x58):
                        # Minish-only door: full-size GBC Link ($06) and normal Link ($00) bump without warping.
                        for full_mask in (0x06, 0x00):
                            cpu.put(CURRENT_MASK, full_mask)
                            cpu.call("MinishWarp_Tick", db=7, long_call=True, m8=True, x8=True)
                            self.assertEqual(cpu.get(IN_GAME_MODE), 9)
                    cpu.put(CURRENT_MASK, form)
                    cpu.put(LINK_STATE, 0x17 if area != 0x58 else 0x00)
                    cpu.call("MinishWarp_Tick", db=7, long_call=True, m8=True, x8=True)
                    self.assertEqual(cpu.get(IN_GAME_MODE), 6)
                    self.assertEqual(cpu.get(IN_GAME_SUBMODE), 0)
                    self.assertEqual(cpu.get(0x7E0013), 0x80)
                    self.assertEqual(cpu.get(MINISH_OOSR_PENDING), 1)
                    self.assertEqual(cpu.get16(MINISH_OOSR_ROOM), room)
                    self.assertEqual(cpu.get16(ROOM_INDEX), room)
                    if room == 0x14D:
                        self.assertEqual((cpu.get16(LINK_X), cpu.get16(LINK_Y)), (0x1A78, 0x2998))
                        self.assertEqual(cpu.get(LINK_DIR), 0)
                    self.assertEqual(cpu.get(MINISH_RETURN_VALID), 1)
                    # Simulate Module06_UnderworldLoad -> Module07_00 settled UW frame
                    cpu.call("MinishWarp_ApplyOosrEntrance", db=2, long_call=True, m8=True, x8=True)
                    self.assertEqual(cpu.get(MINISH_OOSR_PENDING), 0)
                    self.assertEqual(cpu.get16(ROOM_INDEX), room)
                    cpu.put(IN_GAME_MODE, 7)
                    cpu.put(IN_GAME_SUBMODE, 0)
                    cpu.call("MinishWarp_Tick", db=7, long_call=True, m8=True, x8=True)
                    self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 0)
                    cpu.word(LINK_X, (room & 15)*512 + ret_tx*8-8)
                    cpu.word(LINK_Y, (room >> 4)*512 + ret_ty*8-16)
                    cpu.put(LINK_DIR, 2)
                    if room == 0x14C:
                        # Normal GBC Link ($06) can return from $014C both before and after the Pearl.
                        cpu.put(CURRENT_MASK, 6)
                        if form == 5:
                            cpu.put(MOON_PEARL, 1)
                    cpu.call("MinishWarp_Tick", db=7, long_call=True, m8=True, x8=True)
                    self.assertEqual(cpu.get(IN_GAME_MODE), 8)
                    self.assertEqual(cpu.get16(EXIT_CACHE_AREA), area)
                    self.assertEqual((cpu.get16(EXIT_CACHE_X), cpu.get16(EXIT_CACHE_Y)), (x, y))
                finally:
                    cpu.close()

    def test_c_minish_warps_table_return_stack_and_preserve_65816(self) -> None:
        cpu = self._cpu()
        try:
            # 1) Away from an entrance, neither form warps.
            for mask in (0x00, 0x06, 0x05):
                cpu.clear_state()
                cpu.put(MINISH_RETURN_PENDING_FACING, 0xFF)
                cpu.put(MINISH_RETURN_EXIT_HOLD, 0x01)
                cpu.put(CURRENT_MASK, mask)
                cpu.put(IN_GAME_MODE, 0x09)
                cpu.put(LINK_DIR, 0x04)
                cpu.put(LINK_STATE, 0x00)
                cpu.put(LOCK_INPUT, 0x00)
                cpu.call("MinishWarp_Tick", db=0x07, long_call=True, m8=True, x8=True)
                self.assertEqual(cpu.get(MINISH_RETURN_VALID), 0x00)
                self.assertEqual(cpu.get(IN_GAME_MODE), 0x09)
                self.assertEqual(cpu.get(LINK_DIR), 0x04)
                if mask == 0x05:
                    self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 0x00)

                for m8_flag, x8_flag in ((True, True), (False, False)):
                    cpu.put(CURRENT_MASK, mask)
                    cpu.call(
                        "MinishWarp_CheckAndTrigger",
                        a=0xCAFE,
                        x=0x1234,
                        y=0x5678,
                        db=0x62,
                        long_call=True,
                        m8=m8_flag,
                        x8=x8_flag,
                    )
                    self.assertFalse(cpu.cpu.c)
                    self.assertEqual(cpu.cpu.sp, 0x01FF)
                    self.assertEqual(cpu.cpu.a, 0xCAFE)
                    self.assertEqual(cpu.cpu.x, 0x1234 if not x8_flag else 0x0034)
                    self.assertEqual(cpu.cpu.y, 0x5678 if not x8_flag else 0x0078)
                    self.assertEqual(cpu.cpu.mf, m8_flag)
                    self.assertEqual(cpu.cpu.xf, x8_flag)
                    if mask == 0x05:
                        self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 0x00)

            # 2) Direct MinishWarp_PushReturnCtx / MinishWarp_RestoreReturnCtx OW round-trip
            #    including full LoadCachedEntranceProperties WRAM state ($0AA0..$0AA3, $0696/$0698) & $A0=$0151 guard.
            cpu.clear_state()
            cpu.put(MINISH_RETURN_PENDING_FACING, 0x04)
            cpu.put(IN_GAME_MODE, 0x09)
            cpu.put(INDOORS, 0x00)
            cpu.put(LINK_DIR, 0x02)
            cpu.word(OW_AREA, 0x0029)
            cpu.word(LINK_X, 0x0214)
            cpu.word(LINK_Y, 0x048C)
            cpu.word(CAM_X, 0x0180)
            cpu.word(CAM_Y, 0x0400)
            cpu.put(LINK_LAYER, 0x00)
            cpu.put(SAVED_WORLD, 0x00)
            cpu.word(OW_TILEMAP_IDX, 0x001E)
            cpu.word(OW_VRAM_OFFSET, 0x0940)
            cpu.word(OW_BOUNDS_X0, 0x0110)
            cpu.word(OW_BOUNDS_X1, 0x02F0)
            for idx in range(4):
                cpu.word(OW_BOUNDS_0 + idx * 2, 0x0300 + idx)
                cpu.word(OW_BOUNDS_1 + idx * 2, 0x0400 + idx)
                cpu.word(OW_BOUNDS_2 + idx * 2, 0x0500 + idx)
                cpu.put(OW_MAIN_GFX + idx, 0x51 + idx)
            cpu.call("MinishWarp_PushReturnCtx", db=0x62, long_call=True, m8=True, x8=True)
            self.assertTrue(cpu.cpu.c)
            self.assertEqual(cpu.get(MINISH_RETURN_VALID), 0x01)
            self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 0x01)
            self.assertEqual(cpu.get(MINISH_RETURN_PENDING_FACING), 0xFF)
            self.assertEqual(cpu.get(MINISH_RETURN_MODE), 0x09)
            self.assertEqual(cpu.get(MINISH_RETURN_INDOORS), 0x00)
            self.assertEqual(cpu.get(MINISH_RETURN_FACING), 0x02)
            self.assertEqual(cpu.get16(MINISH_RETURN_AREA_ROOM), 0x0029)
            self.assertEqual(cpu.get16(MINISH_RETURN_X), 0x0214)
            self.assertEqual(cpu.get16(MINISH_RETURN_Y), 0x048C)
            self.assertEqual(cpu.get16(MINISH_RETURN_SCROLL_X), 0x0180)
            self.assertEqual(cpu.get16(MINISH_RETURN_SCROLL_Y), 0x0400)
            self.assertEqual(cpu.get(MINISH_RETURN_LAYER), 0x00)
            self.assertEqual(cpu.get(MINISH_RETURN_WORLD), 0x00)

            # Clobber active state into interior room $0140 + all OW cache/bounds/gfx/$0696/$0698 regs, then pop
            cpu.put(IN_GAME_MODE, 0x07)
            cpu.put(INDOORS, 0x01)
            cpu.word(ROOM_INDEX, 0x0140)
            cpu.word(LINK_X, 0x0500)
            cpu.word(LINK_Y, 0x1900)
            cpu.word(DEADLOAD, 0x0001)
            cpu.word(OW_SUBSCREEN_Y0, 0x14DA)
            cpu.word(OW_SUBSCREEN_Y1, 0x25EB)
            cpu.word(OW_TILEMAP_IDX, 0x0000)
            cpu.word(OW_VRAM_OFFSET, 0x0000)
            cpu.word(OW_BOUNDS_X0, 0x0000)
            cpu.word(OW_BOUNDS_X1, 0x0000)
            for idx in range(4):
                cpu.word(OW_BOUNDS_0 + idx * 2, 0xDEAD)
                cpu.word(OW_BOUNDS_1 + idx * 2, 0xBEEF)
                cpu.word(OW_BOUNDS_2 + idx * 2, 0xCAFE)
                cpu.put(OW_MAIN_GFX + idx, 0xA0 + idx)
                cpu.put(EXIT_CACHE_MAINGFX + idx, 0xA0 + idx)
            cpu.put(MINISH_RETURN_EXIT_HOLD, 0x00)
            cpu.call("MinishWarp_RestoreReturnCtx", db=0x62, long_call=True, m8=True, x8=True)
            self.assertTrue(cpu.cpu.c)
            self.assertEqual(cpu.get(MINISH_RETURN_VALID), 0x00)
            self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 0x01)
            self.assertEqual(cpu.get(MINISH_RETURN_PENDING_FACING), 0x02)
            self.assertEqual(cpu.get(IN_GAME_MODE), 0x08)
            self.assertEqual(cpu.get(IN_GAME_SUBMODE), 0x00)
            self.assertEqual(cpu.get(INDOORS), 0x00)
            self.assertEqual(cpu.get(OW_AREA), 0x29)
            self.assertEqual(cpu.get16(ROOM_INDEX), 0x0151)
            self.assertEqual(cpu.get16(OW_SUBSCREEN_Y0), 0x0000)
            self.assertEqual(cpu.get16(OW_SUBSCREEN_Y1), 0x0000)
            self.assertEqual(cpu.get16(CACHED_AREA), 0x0029)
            self.assertEqual(cpu.get16(EXIT_CACHE_AREA), 0x0029)
            self.assertEqual(cpu.get16(EXIT_CACHE_TILEMAP), 0x001E)
            self.assertEqual(cpu.get16(EXIT_CACHE_X), 0x0214)
            self.assertEqual(cpu.get16(EXIT_CACHE_Y), 0x048C)
            self.assertEqual(cpu.get16(EXIT_CACHE_OFFSET), 0x0940)
            self.assertEqual(cpu.get16(EXIT_CACHE_BX0), 0x0110)
            self.assertEqual(cpu.get16(EXIT_CACHE_BX1), 0x02F0)
            for idx in range(4):
                self.assertEqual(cpu.get16(EXIT_CACHE_B0 + idx * 2), 0x0300 + idx)
                self.assertEqual(cpu.get16(EXIT_CACHE_B1 + idx * 2), 0x0400 + idx)
                self.assertEqual(cpu.get16(EXIT_CACHE_B2 + idx * 2), 0x0500 + idx)
                self.assertEqual(cpu.get(EXIT_CACHE_MAINGFX + idx), 0x51 + idx)
                self.assertEqual(cpu.get(OW_MAIN_GFX + idx), 0x51 + idx)
            self.assertEqual(cpu.get16(LINK_X), 0x0214)
            self.assertEqual(cpu.get16(LINK_Y), 0x048C)
            self.assertEqual(cpu.get16(CAM_X), 0x0180)
            self.assertEqual(cpu.get16(CAM_Y), 0x0400)
            self.assertEqual(cpu.get(LINK_DIR), 0x02)

            # Clobber live WRAM regs again, then execute ROM LoadCachedEntranceProperties ($02E5D4):
            # verifies $A0=$0151 skips -$0010 drift on $20 and restores full $7EC142..$7EC170 set + $0AA0..$0AA3.
            cpu.word(OW_TILEMAP_IDX, 0x7777)
            cpu.word(OW_VRAM_OFFSET, 0x8888)
            cpu.word(OW_BOUNDS_X0, 0x9999)
            cpu.word(OW_BOUNDS_X1, 0xAAAA)
            for idx in range(4):
                cpu.word(OW_BOUNDS_0 + idx * 2, 0x1111)
                cpu.word(OW_BOUNDS_1 + idx * 2, 0x2222)
                cpu.word(OW_BOUNDS_2 + idx * 2, 0x3333)
                cpu.put(OW_MAIN_GFX + idx, 0xF0 + idx)
            cpu.word(LINK_Y, 0x0000)
            cpu.call(0x02E5D4, db=0x02, long_call=False, m8=False, x8=True)
            self.assertEqual(cpu.get16(LINK_Y), 0x048C)
            self.assertEqual(cpu.get16(OW_TILEMAP_IDX), 0x001E)
            self.assertEqual(cpu.get16(OW_VRAM_OFFSET), 0x0940)
            self.assertEqual(cpu.get16(OW_BOUNDS_X0), 0x0110)
            self.assertEqual(cpu.get16(OW_BOUNDS_X1), 0x02F0)
            for idx in range(4):
                self.assertEqual(cpu.get16(OW_BOUNDS_0 + idx * 2), 0x0300 + idx)
                self.assertEqual(cpu.get16(OW_BOUNDS_1 + idx * 2), 0x0400 + idx)
                self.assertEqual(cpu.get16(OW_BOUNDS_2 + idx * 2), 0x0500 + idx)
                self.assertEqual(cpu.get(OW_MAIN_GFX + idx), 0x51 + idx)

            # Second pop with Valid == 0 returns C=0 cleanly
            cpu.call("MinishWarp_RestoreReturnCtx", db=0x62, long_call=True, m8=True, x8=True)
            self.assertFalse(cpu.cpu.c)

            # 3) Direct UW snapshot push & restore (with SavedWorld=$40 & Layer=1)
            cpu.clear_state()
            cpu.put(IN_GAME_MODE, 0x07)
            cpu.put(INDOORS, 0x01)
            cpu.put(LINK_DIR, 0x06)
            cpu.word(ROOM_INDEX, 0x0141)
            cpu.word(LINK_X, 0x02C0)
            cpu.word(LINK_Y, 0x2880)
            cpu.word(CAM_X, 0x0200)
            cpu.word(CAM_Y, 0x2800)
            cpu.put(LINK_LAYER, 0x01)
            cpu.put(SAVED_WORLD, 0x40)
            cpu.call("MinishWarp_PushReturnCtx", db=0x62, long_call=True, m8=False, x8=False)
            self.assertTrue(cpu.cpu.c)
            cpu.word(ROOM_INDEX, 0x0143)
            cpu.put(SAVED_WORLD, 0x00)
            cpu.put(LINK_LAYER, 0x00)
            cpu.call("MinishWarp_RestoreReturnCtx", db=0x62, long_call=True, m8=False, x8=False)
            self.assertTrue(cpu.cpu.c)
            self.assertEqual(cpu.get(MINISH_RETURN_VALID), 0x00)
            self.assertEqual(cpu.get(INDOORS), 0x01)
            self.assertEqual(cpu.get16(ROOM_INDEX), 0x0141)
            self.assertEqual(cpu.get16(ROOM_INDEX_B), 0x0141)
            self.assertEqual(cpu.get(IN_GAME_MODE), 0x07)
            self.assertEqual(cpu.get(IN_GAME_SUBMODE), 0x15)
            self.assertEqual(cpu.get(LINK_LAYER), 0x01)
            self.assertEqual(cpu.get(SAVED_WORLD), 0x40)
            self.assertEqual(cpu.get(LINK_DIR), 0x06)

            # 4) Patch synthetic MinishDoor_WarpTable in isolated memory:
            #    Entry 0: OW $28 bbox [10..11, 20..21] dir=Up(0) -> OOSR $0140 (dest=(0x0100, 0x2980), dir=0)
            #    Entry 1: UW $0140 bbox [15..17, 25..27] dir=any($FF) -> pop MinishReturn_Ctx (saved X/Y, dir=Down(2))
            #    Entry 2: OW $29 bbox [4..6, 4..6] dir=any -> reserved dest_kind=2 (must no-op safely)
            table_pc = _snes_to_pc(self._sym("MinishDoor_WarpTable"))
            synthetic = (
                _pack_warp_entry(
                    src_flags=0x01, src_id=0x0028,
                    tx_min=10, tx_max=11, ty_min=20, ty_max=21,
                    req_dir=0x00, dst_kind=0x00, dst_id=0x0140,
                    dst_x=0x0100, dst_y=0x2980, dst_dir=0x00,
                )
                + _pack_warp_entry(
                    src_flags=0x02, src_id=0x0140,
                    tx_min=15, tx_max=17, ty_min=25, ty_max=27,
                    req_dir=0xFF, dst_kind=0x01, dst_id=0x0000,
                    dst_x=0xFFFF, dst_y=0xFFFF, dst_dir=0x02,
                )
                + _pack_warp_entry(
                    src_flags=0x01, src_id=0x0029,
                    tx_min=4, tx_max=6, ty_min=4, ty_max=6,
                    req_dir=0xFF, dst_kind=0x02, dst_id=0x00B0,
                    dst_x=0x0100, dst_y=0x0100, dst_dir=0x00,
                )
                + b"\xFF\xFF"
            )
            cpu.rom[table_pc : table_pc + len(synthetic)] = synthetic

            # OW $28 area origin ($0708=$0400, $070C=$0000): center ($22+8, $20+16) -> Tile8 (11, 20)
            ow_x = 10 * 8       # 80 + 8 = 88 -> Tile8 X = 11
            ow_y = 0x0400 + 20 * 8 - 16  # 0x0400 + 160 - 16 -> Tile8 Y = 20
            cpu.clear_state()
            cpu.put(MINISH_RETURN_PENDING_FACING, 0xFF)
            cpu.put(IN_GAME_MODE, 0x09)
            cpu.put(INDOORS, 0x00)
            cpu.word(OW_AREA, 0x0028)
            cpu.word(OW_BGSY, 0x0400)
            cpu.word(OW_BGSX, 0x0000)
            cpu.word(LINK_X, ow_x)
            cpu.word(LINK_Y, ow_y)
            cpu.word(CAM_X, 0x0000)
            cpu.word(CAM_Y, 0x0400)

            # Non-Minish mask must NEVER trigger even inside exact bbox + dir
            cpu.put(CURRENT_MASK, 0x00)
            cpu.put(LINK_DIR, 0x00)
            cpu.call("MinishWarp_CheckAndTrigger", db=0x62, long_call=True, m8=True, x8=True)
            self.assertFalse(cpu.cpu.c)

            # Wrong direction as Minish must not trigger Entry 0 (req_dir=0)
            cpu.put(CURRENT_MASK, 0x05)
            cpu.put(LINK_DIR, 0x02)
            cpu.call("MinishWarp_CheckAndTrigger", db=0x62, long_call=True, m8=True, x8=True)
            self.assertFalse(cpu.cpu.c)

            # Correct Minish + dir=0 triggers Entry 0 via MinishWarp_Tick -> Module06_UnderworldLoad!
            cpu.put(LINK_DIR, 0x00)
            cpu.put(LINK_STATE, 0x00)
            cpu.put(LOCK_INPUT, 0x00)
            cpu.call("MinishWarp_Tick", db=0x07, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(MINISH_RETURN_VALID), 0x01)
            self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 0x01)
            self.assertEqual(cpu.get16(MINISH_RETURN_AREA_ROOM), 0x0028)
            self.assertEqual(cpu.get16(MINISH_RETURN_X), ow_x)
            self.assertEqual(cpu.get16(MINISH_RETURN_Y), ow_y)
            self.assertEqual(cpu.get(INDOORS), 0x01)
            self.assertEqual(cpu.get(IN_GAME_MODE), 0x06)
            self.assertEqual(cpu.get(IN_GAME_SUBMODE), 0x00)
            self.assertEqual(cpu.get(0x7E0013), 0x80)
            self.assertEqual(cpu.get(MINISH_OOSR_PENDING), 0x01)
            self.assertEqual(cpu.get16(MINISH_OOSR_ROOM), 0x0140)
            self.assertEqual(cpu.get16(ROOM_INDEX), 0x0140)
            self.assertEqual(cpu.get16(LINK_X), 0x0100)
            self.assertEqual(cpu.get16(LINK_Y), 0x2980)
            self.assertEqual(cpu.get(CURRENT_MASK), 0x05)

            # One frame at $0140 spawn (outside Entry 1 bbox) re-arms ExitHold=0 before walking onto Entry 1
            cpu.put(IN_GAME_MODE, 0x07)
            cpu.call("MinishWarp_CheckAndTrigger", db=0x62, long_call=True, m8=True, x8=True)
            self.assertFalse(cpu.cpu.c)
            self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 0x00)

            # Walk onto Entry 1 exit bbox inside room $0140 (row=$14 -> room_y0=$2800):
            # center ($22+8, $20+16) -> local Tile8 (16, 26)
            cpu.word(LINK_X, 16 * 8 - 8)
            cpu.word(LINK_Y, 0x2800 + 26 * 8 - 16)
            cpu.put(LINK_DIR, 0x04)  # any dir ($FF)
            cpu.call("MinishWarp_CheckAndTrigger", db=0x62, long_call=True, m8=True, x8=True)
            self.assertTrue(cpu.cpu.c)
            self.assertEqual(cpu.get(MINISH_RETURN_VALID), 0x00)
            self.assertEqual(cpu.get(INDOORS), 0x00)
            self.assertEqual(cpu.get(OW_AREA), 0x28)
            self.assertEqual(cpu.get16(LINK_X), ow_x)
            self.assertEqual(cpu.get16(LINK_Y), ow_y)
            self.assertEqual(cpu.get(LINK_DIR), 0x02)
            self.assertEqual(cpu.get(IN_GAME_MODE), 0x08)

            # Reserved Entry 2 (dest_kind=2 OOSM) must no-op cleanly
            cpu.clear_state()
            cpu.put(MINISH_RETURN_PENDING_FACING, 0xFF)
            cpu.put(CURRENT_MASK, 0x05)
            cpu.put(IN_GAME_MODE, 0x09)
            cpu.put(INDOORS, 0x00)
            cpu.word(OW_AREA, 0x0029)
            cpu.word(OW_BGSX, 0x0040)  # area X0 = 64 * 8 = 512
            cpu.word(OW_BGSY, 0x0400)
            cpu.word(LINK_X, 512 + 5 * 8 - 8)
            cpu.word(LINK_Y, 0x0400 + 5 * 8 - 16)
            cpu.call("MinishWarp_CheckAndTrigger", db=0x62, long_call=True, m8=True, x8=True)
            self.assertFalse(cpu.cpu.c)
            self.assertEqual(cpu.get(IN_GAME_MODE), 0x09)

            # 4b) End-to-end populated-table loop via LinkMain_FrameHook + LoadCachedEntranceProperties ($02E5D4):
            #     req_dir=$FF bbox entry -> $0140 -> pop -> LoadCachedEntranceProperties ($0AA0..$0AA3, $0696/$0698)
            #     -> first OW LinkMain_FrameHook restores facing $06 and suppresses immediate re-trigger until
            #     stepping outside bbox clears MinishReturn_ExitHold, then stepping back in re-triggers cleanly.
            loop_table = (
                _pack_warp_entry(
                    src_flags=0x01, src_id=0x0028,
                    tx_min=10, tx_max=11, ty_min=20, ty_max=21,
                    req_dir=0xFF, dst_kind=0x00, dst_id=0x0140,
                    dst_x=0x0100, dst_y=0x2980, dst_dir=0x00,
                )
                + _pack_warp_entry(
                    src_flags=0x02, src_id=0x0140,
                    tx_min=15, tx_max=17, ty_min=25, ty_max=27,
                    req_dir=0xFF, dst_kind=0x01, dst_id=0x0000,
                    dst_x=0xFFFF, dst_y=0xFFFF, dst_dir=0x06,
                )
                + b"\xFF\xFF"
            )
            cpu.rom[table_pc : table_pc + len(loop_table)] = loop_table

            cpu.clear_state()
            cpu.put(MINISH_RETURN_PENDING_FACING, 0xFF)
            cpu.put(CURRENT_MASK, 0x05)
            cpu.put(IN_GAME_MODE, 0x09)
            cpu.put(INDOORS, 0x00)
            cpu.word(OW_AREA, 0x0028)
            cpu.word(OW_BGSY, 0x0400)
            cpu.word(OW_BGSX, 0x0000)
            cpu.word(LINK_X, ow_x)
            cpu.word(LINK_Y, ow_y)
            cpu.word(CAM_X, 0x0000)
            cpu.word(CAM_Y, 0x0400)
            cpu.put(LINK_DIR, 0x04)
            cpu.word(OW_SUBSCREEN_Y0, 0x14DA)
            cpu.word(OW_SUBSCREEN_Y1, 0x25EB)
            pushed_gfx = (0x5A, 0xA5, 0x3C, 0xC3)
            for idx, bval in enumerate(pushed_gfx):
                cpu.put(OW_MAIN_GFX + idx, bval)
                cpu.put(EXIT_CACHE_MAINGFX + idx, 0xA0 + idx)

            # Frame 1: LinkMain_FrameHook enters $0140 via Module06_UnderworldLoad and sets ExitHold=1
            cpu.call("LinkMain_FrameHook", db=0x07, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(IN_GAME_MODE), 0x06)
            self.assertEqual(cpu.get(INDOORS), 0x01)
            self.assertEqual(cpu.get(MINISH_OOSR_PENDING), 0x01)
            self.assertEqual(cpu.get16(ROOM_INDEX), 0x0140)
            self.assertEqual(cpu.get(MINISH_RETURN_VALID), 0x01)
            self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 0x01)

            # A room transition (MOD=$06 or MOD=$07/SUB=$0F) cannot clear the latch. The first settled frame can.
            cpu.call("LinkMain_FrameHook", db=0x07, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 1)
            cpu.put(IN_GAME_MODE, 0x07)
            cpu.put(IN_GAME_SUBMODE, 0x0F)
            cpu.call("LinkMain_FrameHook", db=0x07, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 1)
            cpu.put(IN_GAME_SUBMODE, 0)
            # Frame 2: Inside $0140 at spawn (outside Entry 1 bbox) -> clears ExitHold=0
            cpu.call("LinkMain_FrameHook", db=0x07, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(IN_GAME_MODE), 0x07)
            self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 0x00)

            # Frame 3: Walk onto Entry 1 exit bbox -> pops to OW ($10=$08, $A0=$0151, $0696/$0698=0, ExitHold=1, PendingFacing=6)
            cpu.word(LINK_X, 16 * 8 - 8)
            cpu.word(LINK_Y, 0x2800 + 26 * 8 - 16)
            cpu.call("LinkMain_FrameHook", db=0x07, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(IN_GAME_MODE), 0x08)
            self.assertEqual(cpu.get(INDOORS), 0x00)
            self.assertEqual(cpu.get16(ROOM_INDEX), 0x0151)
            self.assertEqual(cpu.get16(OW_SUBSCREEN_Y0), 0x0000)
            self.assertEqual(cpu.get16(OW_SUBSCREEN_Y1), 0x0000)
            self.assertEqual(cpu.get(MINISH_RETURN_VALID), 0x00)
            self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 0x01)
            self.assertEqual(cpu.get(MINISH_RETURN_PENDING_FACING), 0x06)
            for idx, bval in enumerate(pushed_gfx):
                self.assertEqual(cpu.get(EXIT_CACHE_MAINGFX + idx), bval)

            # Module $08 runs LoadCachedEntranceProperties ($02E5D4..$02E6E0):
            # clobbers $2F=0x02, restores $0AA0..$0AA3 from $7EC164..$7EC167, keeps $20 == ow_y (no -$0010 drift)
            for idx in range(4):
                cpu.put(OW_MAIN_GFX + idx, 0xA0 + idx)
            cpu.call("LinkMain_FrameHook", db=0x07, long_call=True, m8=True, x8=True)  # MODE=$08 must not consume PendingFacing
            self.assertEqual(cpu.get(MINISH_RETURN_PENDING_FACING), 0x06)
            cpu.call(0x02E5D4, db=0x02, long_call=False, m8=False, x8=True)
            for idx, bval in enumerate(pushed_gfx):
                self.assertEqual(cpu.get(OW_MAIN_GFX + idx), bval)
            self.assertEqual(cpu.get16(OW_SUBSCREEN_Y0), 0x0000)
            self.assertEqual(cpu.get16(OW_SUBSCREEN_Y1), 0x0000)
            self.assertEqual(cpu.get16(LINK_X), ow_x)
            self.assertEqual(cpu.get16(LINK_Y), ow_y)
            self.assertEqual(cpu.get(LINK_DIR), 0x02)  # LoadCachedEntranceProperties clobbers $2F=2

            # First controllable OW MODE=$09 tick at saved (ow_x, ow_y) inside req_dir=$FF bbox:
            # restores saved/override facing $06, clears PendingFacing=$FF, AND suppresses re-trigger!
            cpu.put(IN_GAME_MODE, 0x09)
            cpu.put(LINK_STATE, 0x00)
            cpu.put(LOCK_INPUT, 0x00)
            cpu.call("LinkMain_FrameHook", db=0x07, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(LINK_DIR), 0x06)
            self.assertEqual(cpu.get(MINISH_RETURN_PENDING_FACING), 0xFF)
            self.assertEqual(cpu.get(IN_GAME_MODE), 0x09)
            self.assertEqual(cpu.get(INDOORS), 0x00)
            self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 0x01)

            # Second tick inside same bbox stays suppressed; stepping outside clears ExitHold; stepping back in triggers!
            cpu.call("LinkMain_FrameHook", db=0x07, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(IN_GAME_MODE), 0x09)
            self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 0x01)

            cpu.word(LINK_X, 20 * 8)
            cpu.call("LinkMain_FrameHook", db=0x07, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(IN_GAME_MODE), 0x09)
            self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 0x00)

            cpu.word(LINK_X, ow_x)
            cpu.call("LinkMain_FrameHook", db=0x07, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(IN_GAME_MODE), 0x06)
            self.assertEqual(cpu.get(INDOORS), 0x01)
            self.assertEqual(cpu.get(MINISH_OOSR_PENDING), 0x01)
            self.assertEqual(cpu.get16(ROOM_INDEX), 0x0140)
            self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 0x01)

            # 4c) Directional doorway (req_dir=$04) with Link returned facing $06 inside bbox:
            #     must keep ExitHold=1 even while facing != req_dir, stay suppressed on turning to $04,
            #     re-arm only when stepping outside bbox, then trigger on stepping back in facing $04.
            dir_table = (
                _pack_warp_entry(
                    src_flags=0x01, src_id=0x0028,
                    tx_min=10, tx_max=11, ty_min=20, ty_max=21,
                    req_dir=0x04, dst_kind=0x00, dst_id=0x0140,
                    dst_x=0x0100, dst_y=0x2980, dst_dir=0x00,
                )
                + _pack_warp_entry(
                    src_flags=0x02, src_id=0x0140,
                    tx_min=15, tx_max=17, ty_min=25, ty_max=27,
                    req_dir=0xFF, dst_kind=0x01, dst_id=0x0000,
                    dst_x=0xFFFF, dst_y=0xFFFF, dst_dir=0x06,
                )
                + b"\xFF\xFF"
            )
            cpu.rom[table_pc : table_pc + len(dir_table)] = dir_table

            cpu.clear_state()
            cpu.put(MINISH_RETURN_PENDING_FACING, 0xFF)
            cpu.put(MINISH_RETURN_EXIT_HOLD, 0x01)
            cpu.put(CURRENT_MASK, 0x05)
            cpu.put(IN_GAME_MODE, 0x09)
            cpu.put(INDOORS, 0x00)
            cpu.word(OW_AREA, 0x0028)
            cpu.word(OW_BGSY, 0x0400)
            cpu.word(OW_BGSX, 0x0000)
            cpu.word(LINK_X, ow_x)
            cpu.word(LINK_Y, ow_y)
            cpu.put(LINK_DIR, 0x06)  # returned facing != req_dir (0x04), still inside bbox

            cpu.call("MinishWarp_Tick", db=0x07, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(IN_GAME_MODE), 0x09)
            self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 0x01)

            # Turning to $04 without leaving bbox must stay suppressed!
            cpu.put(LINK_DIR, 0x04)
            cpu.call("MinishWarp_Tick", db=0x07, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(IN_GAME_MODE), 0x09)
            self.assertEqual(cpu.get(INDOORS), 0x00)
            self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 0x01)

            # Stepping outside bbox clears ExitHold=0; stepping back in facing $04 triggers!
            cpu.word(LINK_X, 20 * 8)
            cpu.call("MinishWarp_Tick", db=0x07, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(IN_GAME_MODE), 0x09)
            self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 0x00)

            cpu.word(LINK_X, ow_x)
            cpu.call("MinishWarp_Tick", db=0x07, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(IN_GAME_MODE), 0x06)
            self.assertEqual(cpu.get(INDOORS), 0x01)
            self.assertEqual(cpu.get(MINISH_OOSR_PENDING), 0x01)
            self.assertEqual(cpu.get16(ROOM_INDEX), 0x0140)
            self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 0x01)

            # 5) MinishWarp_PreserveMaskOnLoad ($028324) & _DW ($028515), including wide M=16/X=16 on both arms
            for m8_flag, x8_flag in ((True, True), (False, False), (True, False), (False, True)):
                cpu.clear_state()
                cpu.put(CURRENT_MASK, 0x05)
                cpu.put(LINK_GFX, 0x10)
                cpu.put(BUNNY_FLAG, 0x01)
                cpu.put(RABBIT_FLAG, 0x01)
                cpu.call(
                    "MinishWarp_PreserveMaskOnLoad",
                    a=0xBEEF,
                    x=0x2345,
                    y=0x6789,
                    db=0x02,
                    long_call=True,
                    m8=m8_flag,
                    x8=x8_flag,
                )
                self.assertEqual(cpu.cpu.sp, 0x01FF)
                self.assertEqual(cpu.cpu.a, 0xBEEF)
                self.assertEqual(cpu.cpu.x, 0x2345 if not x8_flag else 0x0045)
                self.assertEqual(cpu.cpu.y, 0x6789 if not x8_flag else 0x0089)
                self.assertEqual(cpu.cpu.mf, m8_flag)
                self.assertEqual(cpu.cpu.xf, x8_flag)
                self.assertEqual(cpu.get(CURRENT_MASK), 0x05)
                self.assertEqual(cpu.get(LINK_GFX), 0x39)
                self.assertEqual(cpu.get(BUNNY_FLAG), 0x00)
                self.assertEqual(cpu.get(RABBIT_FLAG), 0x00)

                # Non-Minish passes through to Link_CheckIfBunny ($5D=2 & $02E0=1 -> $5D=$17) safely under M=16/X=16
                cpu.clear_state()
                cpu.put(CURRENT_MASK, 0x00)
                cpu.put(LINK_STATE, 0x02)
                cpu.put(BUNNY_FLAG, 0x01)
                cpu.put(MOON_PEARL, 0x00)
                cpu.call(
                    "MinishWarp_PreserveMaskOnLoad",
                    a=0xBEEF,
                    x=0x2345,
                    y=0x6789,
                    db=0x02,
                    long_call=True,
                    m8=m8_flag,
                    x8=x8_flag,
                )
                self.assertEqual(cpu.cpu.sp, 0x01FF)
                self.assertEqual(cpu.cpu.a, 0xBEEF)
                self.assertEqual(cpu.cpu.x, 0x2345 if not x8_flag else 0x0045)
                self.assertEqual(cpu.cpu.y, 0x6789 if not x8_flag else 0x0089)
                self.assertEqual(cpu.cpu.mf, m8_flag)
                self.assertEqual(cpu.cpu.xf, x8_flag)
                self.assertEqual(cpu.get(CURRENT_MASK), 0x00)
                self.assertEqual(cpu.get(LINK_STATE), 0x17)

            # DW pre-pearl guard keeps Minish & returns nonzero A
            cpu.clear_state()
            cpu.put(CURRENT_MASK, 0x05)
            cpu.put(LINK_GFX, 0x10)
            cpu.put(BUNNY_FLAG, 0x01)
            cpu.put(RABBIT_FLAG, 0x01)
            cpu.put(MOON_PEARL, 0x00)
            cpu.call("MinishWarp_PreserveMaskOnLoad_DW", db=0x02, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.cpu.a & 0xFF, 0x01)
            self.assertEqual(cpu.get(CURRENT_MASK), 0x05)
            self.assertEqual(cpu.get(LINK_GFX), 0x39)
            self.assertEqual(cpu.get(BUNNY_FLAG), 0x00)

            # Non-Minish DW check reflects Moon Pearl (0)
            cpu.clear_state()
            cpu.put(CURRENT_MASK, 0x00)
            cpu.put(MOON_PEARL, 0x00)
            cpu.call("MinishWarp_PreserveMaskOnLoad_DW", db=0x02, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.cpu.a & 0xFF, 0x00)

            # 6) StartupMasks zeros $7ED200..$7ED23E except PendingFacing=$FF ($7ED235)
            cpu.clear_state()
            for off in range(MINISH_RETURN_END - MINISH_RETURN_CTX):
                cpu.put(MINISH_RETURN_CTX + off, (0xA0 + off) & 0xFF)
            cpu.call("StartupMasks", db=0x00, long_call=True, m8=True, x8=True)
            for off in range(MINISH_RETURN_END - MINISH_RETURN_CTX):
                expected = 0xFF if (MINISH_RETURN_CTX + off) == MINISH_RETURN_PENDING_FACING else 0x00
                self.assertEqual(cpu.get(MINISH_RETURN_CTX + off), expected, f"off=0x{off:02X}")
        finally:
            cpu.close()

    def test_d_option2_pearl_north_door_dst_ow_and_two_way_forest_mouth(self) -> None:
        sfx3_reg = 0x7E012F
        cpu = self._cpu()
        try:
            # 1) Pre-Pearl (MoonPearl == 0): $014C north tree-mouth and $58 Forest tree-mouth are BLOCKED
            #    for both full-size GBC Link ($06) and Minish Link ($05).
            for form in (0x06, 0x05):
                for ty in (40, 41):
                    cpu.clear_state()
                    cpu.put(IN_GAME_MODE, 0x07)
                    cpu.put(INDOORS, 0x01)
                    cpu.word(ROOM_INDEX, 0x014C)
                    cpu.word(LINK_X, (0x14C & 15) * 512 + 29 * 8 - 8)
                    cpu.word(LINK_Y, (0x14C >> 4) * 512 + ty * 8 - 16)
                    cpu.put(LINK_DIR, 0x00)
                    cpu.put(CURRENT_MASK, form)
                    cpu.put(MOON_PEARL, 0x00)
                    cpu.call("MinishWarp_Tick", db=0x07, long_call=True, m8=True, x8=True)
                    self.assertEqual(cpu.get(IN_GAME_MODE), 0x07)
                    self.assertEqual(cpu.get(INDOORS), 0x01)

                cpu.clear_state()
                cpu.put(IN_GAME_MODE, 0x09)
                cpu.put(INDOORS, 0x00)
                cpu.word(OW_AREA, 0x0058)
                cpu.word(OW_BGSX, 0x0000)
                cpu.word(OW_BGSY, 0x0600)
                cpu.word(LINK_X, 0x0180)
                cpu.word(LINK_Y, 0x0960)
                cpu.put(LINK_DIR, 0x00)
                cpu.put(CURRENT_MASK, form)
                cpu.put(MOON_PEARL, 0x00)
                cpu.call("MinishWarp_Tick", db=0x07, long_call=True, m8=True, x8=True)
                self.assertEqual(cpu.get(IN_GAME_MODE), 0x09)
                self.assertEqual(cpu.get(INDOORS), 0x00)

            # 2) Post-Pearl (MoonPearl == 1): $014C north mouth -> DST_OW $0058 ($0180, $0960), Down ($02)
            #    works for both $06 and $05 even when MinishReturn_Valid == 0, populates full $7EC140 exit cache,
            #    clears MinishReturn_Valid, plays SFX3.$2B, and survives LoadCachedEntranceProperties ($02E5D4).
            for form, ty in ((0x06, 40), (0x06, 41), (0x05, 41)):
                with self.subTest(north_exit_form=form, ty=ty):
                    cpu.clear_state()
                    cpu.put(IN_GAME_MODE, 0x07)
                    cpu.put(INDOORS, 0x01)
                    cpu.word(ROOM_INDEX, 0x014C)
                    cpu.word(LINK_X, (0x14C & 15) * 512 + 29 * 8 - 8)
                    cpu.word(LINK_Y, (0x14C >> 4) * 512 + ty * 8 - 16)
                    cpu.put(LINK_DIR, 0x00)
                    cpu.put(CURRENT_MASK, form)
                    cpu.put(MOON_PEARL, 0x01)
                    cpu.put(MINISH_RETURN_VALID, 0x01)
                    cpu.call("MinishWarp_Tick", db=0x07, long_call=True, m8=True, x8=True)
                    self.assertEqual(cpu.get(IN_GAME_MODE), 0x08)
                    self.assertEqual(cpu.get(IN_GAME_SUBMODE), 0x00)
                    self.assertEqual(cpu.get(INDOORS), 0x00)
                    self.assertEqual(cpu.get(LINK_LAYER), 0x00)
                    self.assertEqual(cpu.get(LINK_STATE), 0x00)
                    self.assertEqual(cpu.get(BUNNY_FLAG), 0x00)
                    self.assertEqual(cpu.get(RABBIT_FLAG), 0x00)
                    self.assertEqual(cpu.get(SAVED_WORLD), 0x40)
                    self.assertEqual(cpu.get(OW_AREA), 0x58)
                    self.assertEqual(cpu.get16(CACHED_AREA), 0x0058)
                    self.assertEqual(cpu.get16(ROOM_INDEX), 0x0151)
                    self.assertEqual(cpu.get16(LINK_X), 0x0180)
                    self.assertEqual(cpu.get16(LINK_Y), 0x0960)
                    self.assertEqual(cpu.get16(EXIT_CACHE_AREA), 0x0058)
                    self.assertEqual(cpu.get16(EXIT_CACHE_X), 0x0180)
                    self.assertEqual(cpu.get16(EXIT_CACHE_Y), 0x0960)
                    self.assertEqual(cpu.get(MINISH_RETURN_VALID), 0x00)
                    self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 0x01)
                    self.assertEqual(cpu.get(MINISH_RETURN_PENDING_FACING), 0x02)
                    self.assertEqual(cpu.get(sfx3_reg), 0x2B)
                    # Execute real LoadCachedEntranceProperties ($02E5D4): must preserve exact ($0180, $0960)
                    cpu.word(LINK_X, 0x0000)
                    cpu.word(LINK_Y, 0x0000)
                    cpu.call(0x02E5D4, db=0x02, long_call=False, m8=False, x8=True)
                    self.assertEqual(cpu.get16(LINK_X), 0x0180)
                    self.assertEqual(cpu.get16(LINK_Y), 0x0960)
                    self.assertEqual(cpu.get16(OW_BOUNDS_0 + 0), 0x0600)
                    self.assertEqual(cpu.get16(OW_BOUNDS_0 + 4), 0x0000)

            # 3) Two-way return: OW $58 Forest tree-mouth (48..49, 109..110, Up) with MoonPearl == 1
            #    enters $014C north arrival ($18E8, $2940) facing Down ($02), while full-size $06
            #    on $58 at Option A tiny tree-house door (50..51, 30..31) STILL bounces!
            cpu.clear_state()
            cpu.put(IN_GAME_MODE, 0x09)
            cpu.put(INDOORS, 0x00)
            cpu.word(OW_AREA, 0x0058)
            cpu.word(OW_BGSX, 0x0000)
            cpu.word(OW_BGSY, 0x0600)
            cpu.word(LINK_X, 50 * 8 - 8)
            cpu.word(LINK_Y, 0x0600 + 30 * 8 - 16)
            cpu.put(LINK_DIR, 0x00)
            cpu.put(CURRENT_MASK, 0x06)
            cpu.put(MOON_PEARL, 0x01)
            cpu.call("MinishWarp_Tick", db=0x07, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(IN_GAME_MODE), 0x09, "Full-size GBC Link must NOT enter Minish-only Option A door")

            for form in (0x06, 0x05):
                with self.subTest(forest_reentry_form=form):
                    cpu.clear_state()
                    cpu.put(IN_GAME_MODE, 0x09)
                    cpu.put(INDOORS, 0x00)
                    cpu.word(OW_AREA, 0x0058)
                    cpu.word(OW_BGSX, 0x0000)
                    cpu.word(OW_BGSY, 0x0600)
                    cpu.word(LINK_X, 0x0180)
                    cpu.word(LINK_Y, 0x0960)
                    cpu.put(LINK_DIR, 0x00)
                    cpu.put(CURRENT_MASK, form)
                    cpu.put(MOON_PEARL, 0x01)
                    cpu.call("MinishWarp_Tick", db=0x07, long_call=True, m8=True, x8=True)
                    self.assertEqual(cpu.get(IN_GAME_MODE), 0x06)
                    self.assertEqual(cpu.get(INDOORS), 0x01)
                    self.assertEqual(cpu.get(MINISH_OOSR_PENDING), 0x01)
                    self.assertEqual(cpu.get16(ROOM_INDEX), 0x014C)
                    self.assertEqual((cpu.get16(LINK_X), cpu.get16(LINK_Y)), (0x18E8, 0x2940))
                    self.assertEqual(cpu.get(LINK_DIR), 0x02)
                    self.assertEqual(cpu.get16(MINISH_RETURN_AREA_ROOM), 0x0058)

                    # Simulate Module06_UnderworldLoad -> settled UW frame at north arrival ($18E8, $2940 -> ty=42, outside north bbox 39..41)
                    cpu.call("MinishWarp_ApplyOosrEntrance", db=0x02, long_call=True, m8=True, x8=True)
                    self.assertEqual(cpu.get(MINISH_OOSR_PENDING), 0x00)
                    cpu.put(IN_GAME_MODE, 0x07)
                    cpu.put(IN_GAME_SUBMODE, 0x00)
                    cpu.call("MinishWarp_Tick", db=0x07, long_call=True, m8=True, x8=True)
                    self.assertEqual(cpu.get(MINISH_RETURN_EXIT_HOLD), 0x00)

                    # 4) Walk out $014C south C4 arch (29, 56, Down) AFTER entering from $58:
                    #    MUST always return to $5A stair foot ($0510, $0640), NEVER back to $58!
                    cpu.word(LINK_X, (0x14C & 15) * 512 + 29 * 8 - 8)
                    cpu.word(LINK_Y, (0x14C >> 4) * 512 + 56 * 8 - 16)
                    cpu.put(LINK_DIR, 0x02)
                    cpu.call("MinishWarp_Tick", db=0x07, long_call=True, m8=True, x8=True)
                    self.assertEqual(cpu.get(IN_GAME_MODE), 0x08)
                    self.assertEqual(cpu.get(0x7E0013), 0x80)
                    self.assertEqual(cpu.get(INDOORS), 0x00)
                    self.assertEqual(cpu.get(OW_AREA), 0x5A)
                    self.assertEqual(cpu.get16(EXIT_CACHE_AREA), 0x005A)
                    self.assertEqual((cpu.get16(EXIT_CACHE_X), cpu.get16(EXIT_CACHE_Y)), (0x0510, 0x0640))
                    self.assertEqual(cpu.get(SAVED_WORLD), 0x40)
                    self.assertEqual(cpu.get(MINISH_RETURN_VALID), 0x00)
                    self.assertEqual(cpu.get(MINISH_RETURN_PENDING_FACING), 0x02)
                    self.assertEqual(cpu.get(sfx3_reg), 0x2B)
        finally:
            cpu.close()

    def test_e_module06_apply_oosr_entrance_hook_65816(self) -> None:
        # Verify $028264 hook opcode points to MinishWarp_ApplyOosrEntrance followed by NOP #2
        hook_pc = _snes_to_pc(0x028264)
        target = self._sym("MinishWarp_ApplyOosrEntrance")
        expected_patch = b"\x22" + target.to_bytes(3, "little") + b"\xEA\xEA"
        self.assertEqual(self.rom_bytes[hook_pc : hook_pc + 6], expected_patch)

        cpu = self._cpu()
        try:
            # 1) Passthrough when MinishOosr_Pending == 0: clears $045A/$0458 only, preserves room/coords/regs
            cpu.clear_state()
            cpu.put(MINISH_OOSR_PENDING, 0x00)
            cpu.put(0x7E045A, 0x33)
            cpu.put(0x7E0458, 0x44)
            cpu.word(ROOM_INDEX, 0x0104)
            cpu.word(LINK_X, 0x0978)
            cpu.word(LINK_Y, 0x21D8)
            cpu.call("MinishWarp_ApplyOosrEntrance", db=0x02, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.cpu.sp, 0x01FF)
            self.assertEqual(cpu.get(0x7E045A), 0x00)
            self.assertEqual(cpu.get(0x7E0458), 0x00)
            self.assertEqual(cpu.get16(ROOM_INDEX), 0x0104)
            self.assertEqual((cpu.get16(LINK_X), cpu.get16(LINK_Y)), (0x0978, 0x21D8))

            # 2) OOSR override cases covering $014C south/north, $014D single-screen, and $014B mill
            #    Note: $0AA1 is read from ExpandedRooms_ExtHeaderPtrs -> $22:(hdr+2) if staged (>= $8000),
            #    else defaults to $03 (shadow ROMs without staged OOSR2 headers fall back cleanly).
            hdr_ptrs_pc = _snes_to_pc(0x22FE00)
            cases = [
                # (label, room, x, y, dir, exp_a6, exp_scx, exp_scy, exp_trigx, exp_trigy, exp_cb_hi)
                ("014C_south", 0x014C, 0x18E8, 0x29A0, 0x00, 0x02, 0x1870, 0x2910, 0x00EF, 0x0187,
                 [0x29, 0x28, 0x29, 0x29, 0x18, 0x18, 0x18, 0x19]),
                ("014C_north", 0x014C, 0x18E8, 0x2940, 0x02, 0x02, 0x1870, 0x2900, 0x00EF, 0x0177,
                 [0x29, 0x28, 0x29, 0x29, 0x18, 0x18, 0x18, 0x19]),
                ("014D_minish", 0x014D, 0x1A78, 0x2998, 0x00, 0x00, 0x1A00, 0x2910, 0x007F, 0x0187,
                 [0x29, 0x28, 0x29, 0x29, 0x1A, 0x1A, 0x1A, 0x1B]),
                ("014B_mill", 0x014B, 0x16E8, 0x29A0, 0x00, 0x02, 0x1670, 0x2910, 0x00EF, 0x0187,
                 [0x29, 0x28, 0x29, 0x29, 0x16, 0x16, 0x16, 0x17]),
            ]
            for label, room, x, y, d, exp_a6, exp_scx, exp_scy, exp_tx, exp_ty, exp_cb in cases:
                with self.subTest(case=label):
                    hdr_ptr = int.from_bytes(self.rom_bytes[hdr_ptrs_pc + (room - 0x140) * 2 : hdr_ptrs_pc + (room - 0x140) * 2 + 2], "little")
                    exp_gfx = self.rom_bytes[_snes_to_pc(0x220000 | hdr_ptr) + 2] if hdr_ptr >= 0x8000 else 0x03

                    cpu.clear_state()
                    cpu.put(MINISH_OOSR_PENDING, 0x01)
                    cpu.put(MINISH_OOSR_DIR, d)
                    cpu.word(MINISH_OOSR_ROOM, room)
                    cpu.word(MINISH_OOSR_X, x)
                    cpu.word(MINISH_OOSR_Y, y)
                    cpu.put(0x7E045A, 0x77)
                    cpu.put(0x7E0458, 0x88)
                    cpu.word(ROOM_INDEX, 0x0104)
                    cpu.call(
                        "MinishWarp_ApplyOosrEntrance",
                        a=0x55AA,
                        x=0x1234,
                        y=0x5678,
                        db=0x02,
                        long_call=True,
                        m8=True,
                        x8=True,
                    )
                    self.assertEqual(cpu.cpu.sp, 0x01FF)
                    self.assertEqual(cpu.cpu.mf, True)
                    self.assertEqual(cpu.cpu.xf, True)
                    self.assertEqual(cpu.get(MINISH_OOSR_PENDING), 0x00)
                    self.assertEqual(cpu.get(0x7E045A), 0x00)
                    self.assertEqual(cpu.get(0x7E0458), 0x00)
                    self.assertEqual(cpu.get16(ROOM_INDEX), room)
                    self.assertEqual(cpu.get16(ROOM_INDEX_B), room)
                    self.assertEqual(cpu.get16(0x7E048E), room)
                    self.assertEqual((cpu.get16(LINK_X), cpu.get16(LINK_Y)), (x, y))
                    self.assertEqual(cpu.get(LINK_DIR), d)
                    self.assertEqual(cpu.get(0x7E00A9), 0x00)
                    self.assertEqual(cpu.get(0x7E00AA), 0x02)
                    self.assertEqual(cpu.get(0x7E00A6), exp_a6)
                    self.assertEqual(cpu.get(0x7E00A7), 0x00)
                    self.assertEqual(cpu.get(0x7E0AA1), exp_gfx)
                    self.assertEqual(cpu.get(0x7E040C), 0xFF)
                    self.assertEqual(cpu.get(0x7E0132), 0xFF)
                    self.assertEqual(cpu.get16(CAM_X), exp_scx)
                    self.assertEqual(cpu.get16(0x7E00E0), exp_scx)
                    self.assertEqual(cpu.get16(0x7E011E), exp_scx)
                    self.assertEqual(cpu.get16(0x7E0120), exp_scx)
                    self.assertEqual(cpu.get16(CAM_Y), exp_scy)
                    self.assertEqual(cpu.get16(0x7E00E6), exp_scy)
                    self.assertEqual(cpu.get16(0x7E0122), exp_scy)
                    self.assertEqual(cpu.get16(0x7E0124), exp_scy)
                    self.assertEqual(cpu.get16(0x7E0618), exp_ty)
                    self.assertEqual(cpu.get16(0x7E061A), exp_ty + 2)
                    self.assertEqual(cpu.get16(0x7E061C), exp_tx)
                    self.assertEqual(cpu.get16(0x7E061E), exp_tx + 2)
                    got_cb = [cpu.get(0x7E0601 + i * 2) for i in range(8)]
                    self.assertEqual(got_cb, exp_cb)
        finally:
            cpu.close()

    def test_k_uw_to_uw_camera_sync_5b_exit_and_turnstile_release(self) -> None:
        """Verify D1 G6 P0 fixes:
        1) .oosr_from_uw syncs $A9/$AA, $0600..$060F, $E0..$E8, $011E..$0124.
        2) $5B south exit triggers for full-size Link at ty=56 (not softlocked by row 57 arch cap).
        3) StretchMushroom_TurnstileCarry aborts cleanly and clears $02F5 when $10!=$07 or $11!=$00.
        """
        cpu = self._cpu()
        try:
            # 1) $4B NW -> NE UW->UW warp updates quadrant & scroll to NE ($1700, $0810)
            cpu.clear_state()
            cpu.put(IN_GAME_MODE, 0x07)
            cpu.put(INDOORS, 0x01)
            cpu.put(CURRENT_MASK, 0x05)
            cpu.word(ROOM_INDEX, 0x004B)
            cpu.word(LINK_X, 0x1600 + 25 * 8)   # t8_c x = 26
            cpu.word(LINK_Y, 0x0800 + 16 * 8)   # t8_c y = 18
            cpu.put(LINK_DIR, 0x06)             # RIGHT
            cpu.call("MinishWarp_CheckAndTrigger", db=0x07, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(IN_GAME_MODE), 0x07)
            self.assertEqual(cpu.get(IN_GAME_SUBMODE), 0x15)
            self.assertEqual(cpu.get16(ROOM_INDEX), 0x004B)
            self.assertEqual((cpu.get16(LINK_X), cpu.get16(LINK_Y)), (0x1740, 0x0880))
            self.assertEqual((cpu.get(0x7E00A9), cpu.get(0x7E00AA)), (0x01, 0x00))
            self.assertEqual((cpu.get16(CAM_X), cpu.get16(CAM_Y)), (0x1700, 0x0810))
            self.assertEqual((cpu.get16(0x7E011E), cpu.get16(0x7E0122)), (0x1700, 0x0810))

            # 2) $5B Giant Arena -> $3B NE exit triggers at full-size feet limit (xy=375,432 -> t8_c=(47,56))
            cpu.clear_state()
            cpu.put(IN_GAME_MODE, 0x07)
            cpu.put(INDOORS, 0x01)
            cpu.put(CURRENT_MASK, 0x00)
            cpu.put(0x7ED23E, 0x01)             # MinishTinyRoom_Active = 1 (grown in $5B)
            cpu.word(ROOM_INDEX, 0x005B)
            cpu.word(LINK_X, 0x1600 + 375)
            cpu.word(LINK_Y, 0x0A00 + 432)      # t8_c = (47, 56)
            cpu.put(LINK_DIR, 0x02)             # DOWN
            cpu.call("MinishWarp_CheckAndTrigger", db=0x07, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(IN_GAME_SUBMODE), 0x15)
            self.assertEqual(cpu.get16(ROOM_INDEX), 0x003B)
            self.assertEqual((cpu.get16(LINK_X), cpu.get16(LINK_Y)), (0x1770, 0x06B0))
            self.assertEqual((cpu.get(0x7E00A9), cpu.get(0x7E00AA)), (0x01, 0x00))
            self.assertEqual((cpu.get16(CAM_X), cpu.get16(CAM_Y)), (0x1700, 0x0610))

            # 3) Entry landing in $5B ($1770, $0B90 -> t8_c=(47,52), facing UP) does NOT trigger exit
            cpu.clear_state()
            cpu.put(IN_GAME_MODE, 0x07)
            cpu.put(INDOORS, 0x01)
            cpu.put(CURRENT_MASK, 0x00)
            cpu.put(0x7ED23E, 0x01)
            cpu.word(ROOM_INDEX, 0x005B)
            cpu.word(LINK_X, 0x1770)
            cpu.word(LINK_Y, 0x0B90)
            cpu.put(LINK_DIR, 0x00)
            cpu.call("MinishWarp_CheckAndTrigger", db=0x07, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(IN_GAME_SUBMODE), 0x00)
            self.assertEqual(cpu.get16(ROOM_INDEX), 0x005B)

            # 4) D1Warp_Quadrant clears LinkSomaria ($02F5) and $30/$31 on $3A west warp pad
            #    while leaving vanilla rooms untouched.
            if "D1Warp_Quadrant" in self.labels:
                cpu.clear_state()
                cpu.word(ROOM_INDEX, 0x003A)
                cpu.put(0x7E040C, 0x06)         # D1 Mushroom Grotto dungeon ID
                cpu.put(0x7E00A9, 0x00)         # west half
                cpu.put(0x7E00AA, 0x02)
                cpu.word(LINK_Y, 0x0700)        # local Y = $0100 (in $00F0..$0117)
                cpu.put(0x7E02F5, 0x02)         # LinkSomaria freeze active from Red Turnstile
                cpu.put(0x7E0030, 0x04)
                cpu.put(0x7E0031, 0x04)
                cpu.call("D1Warp_Quadrant", db=0x07, long_call=True, m8=True, x8=True)
                self.assertEqual(cpu.cpu.a & 0xFF, 0x00)
                self.assertEqual(cpu.get(0x7E02F5), 0x00)
                self.assertEqual(cpu.get(0x7E0030), 0x00)
                self.assertEqual(cpu.get(0x7E0031), 0x00)

                # Non-$3A room: returns $A9+$AA without touching $02F5
                cpu.clear_state()
                cpu.word(ROOM_INDEX, 0x004A)
                cpu.put(0x7E040C, 0x06)
                cpu.put(0x7E00A9, 0x01)
                cpu.put(0x7E00AA, 0x02)
                cpu.put(0x7E02F5, 0x02)
                cpu.call("D1Warp_Quadrant", db=0x07, long_call=True, m8=True, x8=True)
                self.assertEqual(cpu.cpu.a & 0xFF, 0x03)
                self.assertEqual(cpu.get(0x7E02F5), 0x02)
        finally:
            cpu.close()

    def test_l_d1_4b_same_room_minish_passage_saves_pot_key_flag(self) -> None:
        """Discord 018 regression: D1 $004B same-room Minish passages must flush
        live room flags ($0402/$0403 pot-key bit $40 -> $7EF096 bit $0400) via
        JSL $02B929 before Module07_15 reloads $004B, while preserving 16-bit X
        and leaving cross-room Minish passages and ordinary warp pads untouched.
        """
        cpu = self._cpu()
        try:
            # 1) Failing example on master: all four $004B -> $004B Minish passages
            #    must flush $0403 bit $40 (KeyRoomFlagMasks[0]) into $7EF096 bit $0400.
            same_room_4b_cases = [
                ("NW->NE", 0x05, 0x00, 0x1600 + 25 * 8, 0x0800 + 16 * 8, 0x06, 0x1740, 0x0880, 0x06),
                ("NE->NW", 0x05, 0x00, 0x1600 + 38 * 8, 0x0800 + 16 * 8, 0x04, 0x16B8, 0x0880, 0x04),
                ("NE->SE", 0x05, 0x00, 0x1600 + 46 * 8, 0x0800 + 24 * 8, 0x02, 0x1770, 0x0938, 0x02),
                ("SE->NE", 0x00, 0x01, 0x1600 + 46 * 8, 0x0800 + 38 * 8, 0x00, 0x1770, 0x08B8, 0x00),
            ]
            for label, mask, tiny_room, x, y, direction, exp_x, exp_y, exp_dir in same_room_4b_cases:
                with self.subTest(passage=label):
                    cpu.clear_state()
                    cpu.put(0x7E001A, 0x01)       # non-zero frame counter (skip glint on $1A&$1F==0)
                    cpu.put(IN_GAME_MODE, 0x07)
                    cpu.put(INDOORS, 0x01)
                    cpu.put(CURRENT_MASK, mask)
                    cpu.put(0x7ED23E, tiny_room)  # MinishTinyRoom_Active
                    cpu.word(ROOM_INDEX, 0x004B)
                    cpu.word(LINK_X, x)
                    cpu.word(LINK_Y, y)
                    cpu.put(LINK_DIR, direction)
                    cpu.word(0x7E0400, 0x8000)    # existing door flag in $0400
                    cpu.put(0x7E0403, 0x40)       # pot-key collected bit ($0402 = $4000)
                    cpu.word(0x7E0408, 0x0001)    # existing visited quadrant bit
                    cpu.word(0x7EF096, 0x0000)    # stale SRAM room save word for $004B
                    cpu.word(0x7E0000, 0x1122)
                    cpu.word(0x7E0002, 0x3344)
                    cpu.word(0x7E0004, 0x5566)
                    cpu.word(0x7E0006, 0x7788)

                    cpu.call(
                        "MinishWarp_CheckAndTrigger",
                        a=0xAB,
                        x=0xCD,
                        y=0xEF,
                        db=0x07,
                        long_call=True,
                        m8=True,
                        x8=True,
                    )
                    self.assertTrue(cpu.cpu.c, f"{label}: warp did not trigger")
                    self.assertEqual(cpu.cpu.sp, 0x01FF, f"{label}: unbalanced stack")
                    self.assertTrue(cpu.cpu.mf and cpu.cpu.xf, f"{label}: M/X width not restored")
                    self.assertEqual(cpu.cpu.db, 0x07, f"{label}: DBR not restored")
                    self.assertEqual(
                        (cpu.cpu.a & 0xFF, cpu.cpu.x & 0xFF, cpu.cpu.y & 0xFF),
                        (0xAB, 0xCD, 0xEF),
                    )
                    self.assertEqual(
                        (
                            cpu.get16(0x7E0000),
                            cpu.get16(0x7E0002),
                            cpu.get16(0x7E0004),
                            cpu.get16(0x7E0006),
                        ),
                        (0x1122, 0x3344, 0x5566, 0x7788),
                    )
                    self.assertEqual(cpu.get(IN_GAME_MODE), 0x07)
                    self.assertEqual(cpu.get(IN_GAME_SUBMODE), 0x15)
                    self.assertEqual(cpu.get16(ROOM_INDEX), 0x004B)
                    self.assertEqual(
                        (cpu.get16(LINK_X), cpu.get16(LINK_Y), cpu.get(LINK_DIR)),
                        (exp_x, exp_y, exp_dir),
                    )
                    saved = cpu.get16(0x7EF096)
                    self.assertEqual(
                        saved & 0x0400,
                        0x0400,
                        f"{label}: $7EF096 missing pot-key bit $0400 (got ${saved:04X})",
                    )
                    self.assertEqual(saved & 0xF000, 0x8000, f"{label}: $7EF096 lost $0400 door bit")
                    self.assertEqual(saved & 0x0001, 0x0001, f"{label}: $7EF096 lost $0408 visited bit")
                    self.assertEqual(cpu.bad_writes, [], f"{label}: unexpected non-RAM writes")

            # 2) Control A: the cross-room Minish passage $003B -> $005B must leave
            #    room save words ($7EF076, $7EF096, $7EF0B6) unchanged. ($005B -> $003B
            #    saves its source room; see the row 582 test below.)
            cross_room_cases = [
                ("3B->5B", 0x003B, 0x005B, 0x05, 0x00, 0x1600 + 46 * 8, 0x0600 + 24 * 8, 0x02, 0x1770, 0x0B90),
            ]
            for label, src_room, dst_room, mask, tiny_room, x, y, direction, exp_x, exp_y in cross_room_cases:
                with self.subTest(control=label):
                    cpu.clear_state()
                    cpu.put(0x7E001A, 0x01)
                    cpu.put(IN_GAME_MODE, 0x07)
                    cpu.put(INDOORS, 0x01)
                    cpu.put(CURRENT_MASK, mask)
                    cpu.put(0x7ED23E, tiny_room)
                    cpu.word(ROOM_INDEX, src_room)
                    cpu.word(LINK_X, x)
                    cpu.word(LINK_Y, y)
                    cpu.put(LINK_DIR, direction)
                    cpu.put(0x7E0403, 0x40)
                    cpu.word(0x7EF076, 0x1234)
                    cpu.word(0x7EF096, 0xABCD)
                    cpu.word(0x7EF0B6, 0x5678)

                    cpu.call("MinishWarp_CheckAndTrigger", db=0x07, long_call=True, m8=True, x8=True)
                    self.assertTrue(cpu.cpu.c, f"{label}: warp did not trigger")
                    self.assertEqual(cpu.get(IN_GAME_SUBMODE), 0x15)
                    self.assertEqual(cpu.get16(ROOM_INDEX), dst_room)
                    self.assertEqual((cpu.get16(LINK_X), cpu.get16(LINK_Y)), (exp_x, exp_y))
                    self.assertEqual(
                        (cpu.get16(0x7EF076), cpu.get16(0x7EF096), cpu.get16(0x7EF0B6)),
                        (0x1234, 0xABCD, 0x5678),
                    )

            # 3) Control B: ordinary indoor warp-pad path ($07D133 -> D3Prison_WingWarpGate
            #    -> JSL $02B929 -> $07D137) and $02B929 itself remain intact.
            warp_pad_pc = _snes_to_pc(0x07D133)
            if "Oracle_D3Prison_WingWarpGate" in self.labels or "D3Prison_WingWarpGate" in self.labels:
                gate = self._sym("D3Prison_WingWarpGate")
                self.assertEqual(
                    self.rom_bytes[warp_pad_pc : warp_pad_pc + 4],
                    b"\x5c" + gate.to_bytes(3, "little"),
                )
                gate_pc = _snes_to_pc(gate)
                self.assertIn(
                    b"\x28\x22\x29\xb9\x02\x5c\x37\xd1\x07",
                    self.rom_bytes[gate_pc : gate_pc + 24],
                )
            else:
                self.assertEqual(
                    self.rom_bytes[warp_pad_pc : warp_pad_pc + 4],
                    b"\x22\x29\xb9\x02",
                )
            self.assertEqual(
                self.rom_bytes[_snes_to_pc(0x07D13C) : _snes_to_pc(0x07D146)],
                b"\x64\x5e\xa9\x15\x85\x11\xa5\xa0\x85\xa2",
            )
            self.assertEqual(
                self.rom_bytes[_snes_to_pc(0x02B929) : _snes_to_pc(0x02B92F)],
                b"\xa5\xa7\x0a\x0a\x85\x00",
            )
            cpu.clear_state()
            cpu.word(ROOM_INDEX, 0x003B)
            cpu.put(0x7E0403, 0x40)
            cpu.call(0x02B929, db=0x00, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get16(0x7EF076) & 0x0400, 0x0400)
            self.assertEqual(cpu.get16(0x7EF096), 0x0000)
        finally:
            cpu.close()

    def test_l_d1_5b_minish_passage_saves_pot_key_flag(self) -> None:
        """Row 582: D1 $005B has a pot Small Key (pot 1, tile (10,37)) and no door
        or stair, so its Minish passage to $003B is the only exit. The passage
        must flush the live pot-key bit ($0403 bit $40 -> $7EF0B6 bit $0400) via
        JSL $02B929 before $A0 becomes $003B, or the key comes back every visit.
        Controls: the $004B same-room passages (test above) and $003B -> $005B
        (Control A above) keep their behaviour.
        """
        cpu = self._cpu()
        try:
            cpu.clear_state()
            cpu.put(0x7E001A, 0x01)
            cpu.put(IN_GAME_MODE, 0x07)
            cpu.put(INDOORS, 0x01)
            cpu.put(CURRENT_MASK, 0x00)
            cpu.put(0x7ED23E, 0x01)       # MinishTinyRoom_Active
            cpu.word(ROOM_INDEX, 0x005B)
            cpu.word(LINK_X, 0x1600 + 375)
            cpu.word(LINK_Y, 0x0A00 + 432)
            cpu.put(LINK_DIR, 0x02)
            cpu.word(0x7E0400, 0x0000)
            cpu.put(0x7E0402, 0x00)
            cpu.put(0x7E0403, 0x41)       # pot key $40 + opened Big Key chest 0 ($01)
            cpu.word(0x7E0408, 0x0008)    # visited SE quadrant
            cpu.word(0x7EF076, 0x1234)    # $003B (destination) save word
            cpu.word(0x7EF096, 0xABCD)    # $004B save word
            cpu.word(0x7EF0B6, 0x0010)    # $005B: chest 0 already saved at open
            cpu.word(0x7E0000, 0x1122)
            cpu.word(0x7E0002, 0x3344)
            cpu.word(0x7E0004, 0x5566)
            cpu.word(0x7E0006, 0x7788)

            cpu.call(
                "MinishWarp_CheckAndTrigger",
                a=0xAB,
                x=0xCD,
                y=0xEF,
                db=0x07,
                long_call=True,
                m8=True,
                x8=True,
            )
            self.assertTrue(cpu.cpu.c, "5B->3B: warp did not trigger")
            self.assertEqual(cpu.cpu.sp, 0x01FF, "5B->3B: unbalanced stack")
            self.assertTrue(cpu.cpu.mf and cpu.cpu.xf, "5B->3B: M/X width not restored")
            self.assertEqual(cpu.cpu.db, 0x07)
            self.assertEqual(
                (cpu.cpu.a & 0xFF, cpu.cpu.x & 0xFF, cpu.cpu.y & 0xFF),
                (0xAB, 0xCD, 0xEF),
            )
            self.assertEqual(
                (
                    cpu.get16(0x7E0000),
                    cpu.get16(0x7E0002),
                    cpu.get16(0x7E0004),
                    cpu.get16(0x7E0006),
                ),
                (0x1122, 0x3344, 0x5566, 0x7788),
            )
            self.assertEqual(cpu.get(IN_GAME_SUBMODE), 0x15)
            self.assertEqual(cpu.get16(ROOM_INDEX), 0x003B)
            self.assertEqual((cpu.get16(LINK_X), cpu.get16(LINK_Y)), (0x1770, 0x06B0))
            saved = cpu.get16(0x7EF0B6)
            self.assertEqual(
                saved & 0x0400, 0x0400,
                f"5B->3B: $7EF0B6 missing pot-key bit $0400 (got ${saved:04X})",
            )
            self.assertEqual(saved & 0x0010, 0x0010, "5B->3B: $7EF0B6 lost chest 0 bit")
            self.assertEqual(saved & 0x0008, 0x0008, "5B->3B: $7EF0B6 lost visited bit")
            self.assertEqual(
                (cpu.get16(0x7EF076), cpu.get16(0x7EF096)), (0x1234, 0xABCD),
                "5B->3B: other room save words changed",
            )
            self.assertEqual(cpu.bad_writes, [], "5B->3B: unexpected non-RAM writes")
        finally:
            cpu.close()


    # ------------------------------------------------------------------
    # Row 546 variants. Each step runs the compiled routine the game uses:
    #   room entry  Underworld_LoadRoom flag read $01B6D1..$01B6FD (OOSR2_ReadRoomFlags)
    #   pot lift    RevealPotItem $01E6B2, SpritePrep_SmallKey $069262,
    #               Sprite_E4_SmallKey $06D032 (gone if $0403 has the key bit),
    #               Absorb_SmallKey $06D185 (keys + 1, $0403 |= $40)
    #   passage     MinishWarp_CheckAndTrigger, then Module07_15's room reload
    #   door        HandleEdgeTransitionMovement* -> Underworld_SaveRoomData $02B947
    #   S&Q         Module17_01 -> GameOver_FadeAndRevive -> GameOver_SaveAndQuit
    #               (FlagRoomData, OOSX key save, SaveGameFile into SRAM, WRAM wipe)
    #   reopen      CopySaveToWRAM $0CCFBB, entrance key load $029B27 (OOSX hook)
    # Only the $4A key-door spend is modelled (keys - 1, $0400 door bit).
    # ------------------------------------------------------------------

    def _jsl_target(self, site: int) -> int:
        pc = _snes_to_pc(site)
        self.assertEqual(self.rom_bytes[pc], 0x22, f"no JSL at ${site:06X}")
        return int.from_bytes(self.rom_bytes[pc + 1 : pc + 4], "little")

    def _d1_cpu(self) -> _SramCpu:
        # Key gate: Goron78_KeyAfterLanmolas (Sprites/Bosses/lanmola_room78.asm)
        # takes $06D032; outside room $78 it replays LDY $0CBA,X / LDA $0403 and
        # returns to the vanilla AND/BEQ at $06D038, so the stub at $06D041 is
        # the "key not yet taken" branch.
        self.assertEqual(
            self.rom_bytes[_snes_to_pc(0x06D030) : _snes_to_pc(0x06D032)], b"\x40\x20"
        )
        self.assertIn(self.rom_bytes[_snes_to_pc(0x06D032)], (0xBC, 0x5C))
        self.assertEqual(
            self.rom_bytes[_snes_to_pc(0x06D038) : _snes_to_pc(0x06D041)],
            bytes.fromhex("3930D0F0049ED00D60"),
        )
        self.assertEqual(
            self.rom_bytes[_snes_to_pc(0x069262) : _snes_to_pc(0x069271)],
            bytes.fromhex("A9FF9D300EAD9B0B9DBA0CEE9B0B60"),
        )
        self.assertEqual(self.rom_bytes[_snes_to_pc(0x01B6D1) : _snes_to_pc(0x01B6D5)], b"\xa5\xa0\x0a\xaa")
        self.assertEqual(self.rom_bytes[_snes_to_pc(0x0DFA68) : _snes_to_pc(0x0DFA6C)], b"\x8f\x6f\xf3\x7e")
        cpu = _SramCpu(self.lib, bytearray(self.rom_bytes), self.labels)
        cpu.add_stub(0x01B6FD, "loadroom_flags_done")            # RTL after $0400/$0402/$0408
        cpu.add_stub(0x06D041, "small_key_visible", rts=True)    # Sprite_E4 .not_obtained
        cpu.add_stub(0x0DFA6C, "RebuildHUD")                     # after STA $7EF36F
        cpu.add_stub(0x029B3E, "entrance_keys_done")             # after JSL RebuildHUD_Keys
        for site, name in (
            (0x09F51C, "AdjustLinkBunnyStatus"),
            (0x09F534, "ForceNonbunnyStatus"),
            (0x09F540, "ResetSomeThingsAfterDeath"),
            (0x09F588, "Sprite_ResetAll"),
            (0x09F614, "InitializeTriforceIntro"),
            (0x09F66B, "LoadOverworldSongs"),
        ):
            cpu.add_stub(self._jsl_target(site), name)
        return cpu

    def _d1_new_file(self, cpu: _SramCpu) -> None:
        cpu.clear_state()
        cpu.sram[:] = b"\x00" * len(cpu.sram)
        cpu.sram[0x1FFE:0x2000] = (0x0002).to_bytes(2, "little")  # file 1
        cpu.put(GAME_STATE, 0x02)
        cpu.put(0x7E040C, D1_DUNGEON_ID)
        cpu.put(INDOORS, 0x01)
        cpu.put(IN_GAME_MODE, 0x07)

    def _d1_enter_room(self, cpu: _SramCpu, room: int) -> None:
        cpu.word(ROOM_INDEX, room)
        cpu.put(0x7E0B9B, 0x00)          # Underworld_LoadSprites $09C255 resets the key index
        cpu.call(0x01B6D1, db=0x01, long_call=True, m8=False, x8=False)

    def _d1_lift_pot(self, cpu: _SramCpu) -> bool:
        """Lift pot (15,16) in $004B. True when a small key appears and is taken."""
        self.assertEqual(cpu.get16(ROOM_INDEX), 0x004B)
        cpu.word(0x7E0B9C, 0x0000)
        cpu.call(0x01E6B2, a=D1_4B_POT_KEY_POS, db=0x01, long_call=False, m8=False, x8=False)
        self.assertEqual(cpu.get(0x7E0B9C), 0x08, "$004B pot (15,16) no longer reveals a small key")
        slot = POT_KEY_SPRITE_SLOT
        cpu.put(0x7E0DD0 + slot, 0x09)
        cpu.put(0x7E0E20 + slot, 0xE4)
        cpu.put(0x7E0CAA + slot, 0x00)
        cpu.call(0x069262, x=slot, db=0x06, long_call=False)          # SpritePrep_SmallKey
        seen = len(cpu.stub_hits)
        cpu.call(0x06D032, x=slot, db=0x06, long_call=False)          # Sprite_E4_SmallKey
        if "small_key_visible" not in cpu.stub_hits[seen:]:
            self.assertEqual(cpu.get(0x7E0DD0 + slot), 0x00, "taken key sprite not removed")
            return False
        cpu.call(0x06D185, x=slot, db=0x06, long_call=False)          # Absorb_SmallKey
        return True

    def _d1_passage(self, cpu: _SramCpu, label: str) -> None:
        mask, tiny_room, x, y, direction = D1_4B_PASSAGES[label]
        cpu.put(0x7E001A, 0x01)
        cpu.put(IN_GAME_MODE, 0x07)
        cpu.put(IN_GAME_SUBMODE, 0x00)
        cpu.put(INDOORS, 0x01)
        cpu.put(CURRENT_MASK, mask)
        cpu.put(0x7ED23E, tiny_room)
        cpu.word(ROOM_INDEX, 0x004B)
        # Walk off the last landing first: a frame outside every box clears
        # MinishReturn_ExitHold (.not_found), as it does in play.
        cpu.word(LINK_X, 0x1600 + 9 * 8)
        cpu.word(LINK_Y, 0x0800 + 50 * 8)
        cpu.call("MinishWarp_CheckAndTrigger", db=0x07, long_call=True, m8=True, x8=True)
        self.assertFalse(cpu.cpu.c, f"{label}: walk-off frame triggered a passage")
        self.assertEqual(cpu.get(0x7ED234), 0x00, f"{label}: ExitHold still set")
        cpu.word(LINK_X, x)
        cpu.word(LINK_Y, y)
        cpu.put(LINK_DIR, direction)
        cpu.call("MinishWarp_CheckAndTrigger", db=0x07, long_call=True, m8=True, x8=True)
        self.assertTrue(cpu.cpu.c, f"{label}: passage did not trigger")
        self.assertEqual(cpu.get(IN_GAME_SUBMODE), 0x15, label)
        self.assertEqual(cpu.get16(ROOM_INDEX), 0x004B, label)
        cpu.put(IN_GAME_SUBMODE, 0x00)
        self._d1_enter_room(cpu, 0x004B)  # Module07_15 reloads $004B

    def _d1_door(self, cpu: _SramCpu, room_to: int) -> None:
        cpu.call(0x02B947, db=0x02, long_call=False)  # Underworld_SaveRoomData (room left)
        self._d1_enter_room(cpu, room_to)

    def _d1_save_and_quit(self, cpu: _SramCpu) -> None:
        cpu.put(IN_GAME_MODE, 0x17)
        cpu.put(IN_GAME_SUBMODE, 0x01)
        cpu.put(0x7E0013, 0x01)
        cpu.put(0x7E040C, D1_DUNGEON_ID)
        cpu.call(0x09F7B1, db=0x00, long_call=False, limit=200000)  # Module17_01
        self.assertEqual(cpu.get(0x7E00B0), 0x01)
        self.assertEqual(cpu.get16(ROOM_FLAGS_4B), 0x0000, "S&Q did not wipe $7EF000")

    def _d1_reopen(self, cpu: _SramCpu) -> None:
        cpu.clear_state()                 # power cycle: WRAM gone, SRAM kept
        cpu.word(0x7E0000, 0x0000)        # file 1 copy offset ($700000)
        cpu.call(0x0CCFBB, db=0x00, long_call=True)  # CopySaveToWRAM
        cpu.put(0x7E040C, D1_DUNGEON_ID)
        cpu.put(INDOORS, 0x01)
        cpu.put(IN_GAME_MODE, 0x07)
        cpu.call(0x029B27, db=0x02, long_call=True)  # entrance load: dungeon keys -> $7EF36F

    def test_m_d1_4b_pot_key_spend_then_relift(self) -> None:
        """Row 546 variant 1: take the $004B pot key, ride the passages, carry it
        through the door and spend it on the $4A key door, come back, ride all four
        passages and lift the pot again: no second key, keys stay 0."""
        cpu = self._d1_cpu()
        try:
            self._d1_new_file(cpu)
            self._d1_enter_room(cpu, 0x004A)
            self._d1_door(cpu, 0x004B)
            self.assertTrue(self._d1_lift_pot(cpu), "first lift gave no key")
            self.assertEqual(cpu.get(SMALL_KEYS), 1)
            self.assertEqual(cpu.get(0x7E0403) & 0x40, 0x40)
            for label in D1_4B_ROUND_TRIP:
                self._d1_passage(cpu, label)
            self._d1_door(cpu, 0x004A)
            self.assertEqual(cpu.get16(ROOM_FLAGS_4B) & 0x0400, 0x0400, "$004B key bit not saved")
            # Spend the key on the $4A key door (modelled: vanilla door open decrements keys).
            cpu.put(SMALL_KEYS, cpu.get(SMALL_KEYS) - 1)
            cpu.word(0x7E0400, cpu.get16(0x7E0400) | 0x8000)
            self._d1_door(cpu, 0x004B)
            self.assertEqual(cpu.get16(ROOM_FLAGS_4A) & 0x8000, 0x8000)
            self.assertEqual(cpu.get(SMALL_KEYS), 0)
            for label in D1_4B_FULL_LOOP:
                self._d1_passage(cpu, label)
            self.assertFalse(self._d1_lift_pot(cpu), "pot gave a second key after the spend")
            self.assertEqual(cpu.get(SMALL_KEYS), 0)
            for label in D1_4B_ROUND_TRIP:
                self._d1_passage(cpu, label)
            self.assertFalse(self._d1_lift_pot(cpu), "pot gave a key on the next relift")
            self.assertEqual(cpu.get(SMALL_KEYS), 0)
            self.assertEqual(cpu.get16(ROOM_FLAGS_4B) & 0x0400, 0x0400)
        finally:
            cpu.close()

    def test_n_d1_4b_pot_key_save_quit_reopen(self) -> None:
        """Row 546 variant 2: take the $004B pot key, Save & Quit (straight away,
        or after a passage round trip), reopen the file, re-enter $004B and lift
        the pot: no second key, keys stay 1 (restored from SRAM)."""
        cpu = self._d1_cpu()
        try:
            for before_sq in ((), D1_4B_ROUND_TRIP):
                with self.subTest(passages_before_save_quit=before_sq):
                    self._d1_new_file(cpu)
                    self._d1_enter_room(cpu, 0x004B)
                    self.assertTrue(self._d1_lift_pot(cpu), "first lift gave no key")
                    self.assertEqual(cpu.get(SMALL_KEYS), 1)
                    for label in before_sq:
                        self._d1_passage(cpu, label)
                    self._d1_save_and_quit(cpu)
                    saved = int.from_bytes(cpu.sram[0x0096:0x0098], "little")
                    self.assertEqual(saved & 0x0400, 0x0400, f"SRAM $700096 lacks the key bit (${saved:04X})")
                    self.assertEqual(cpu.sram[D1_KEY_SLOT - 0x7EF000], 1, "SRAM D1 key count")
                    self._d1_reopen(cpu)
                    self.assertEqual(cpu.get(SMALL_KEYS), 1, "key count after reopen")
                    self._d1_enter_room(cpu, 0x004A)
                    self._d1_door(cpu, 0x004B)
                    self.assertFalse(self._d1_lift_pot(cpu), "pot gave a second key after S&Q")
                    self.assertEqual(cpu.get(SMALL_KEYS), 1)
                    for label in D1_4B_ROUND_TRIP:
                        self._d1_passage(cpu, label)
                    self.assertFalse(self._d1_lift_pot(cpu), "pot gave a key after S&Q + passages")
                    self.assertEqual(cpu.get(SMALL_KEYS), 1)
        finally:
            cpu.close()

    def test_n_d1_4b_save_quit_before_key_keeps_it_control(self) -> None:
        """Control (unchanged by b8118d41e): Save & Quit before taking the key.
        After reopening, the pot gives the key exactly once; leaving by the door
        and coming back, the pot is empty."""
        cpu = self._d1_cpu()
        try:
            self._d1_new_file(cpu)
            self._d1_enter_room(cpu, 0x004B)
            self._d1_save_and_quit(cpu)
            self.assertEqual(int.from_bytes(cpu.sram[0x0096:0x0098], "little") & 0x0400, 0)
            self._d1_reopen(cpu)
            self.assertEqual(cpu.get(SMALL_KEYS), 0)
            self._d1_enter_room(cpu, 0x004A)
            self._d1_door(cpu, 0x004B)
            self.assertTrue(self._d1_lift_pot(cpu), "key missing after S&Q before taking it")
            self.assertEqual(cpu.get(SMALL_KEYS), 1)
            self._d1_door(cpu, 0x004A)
            self._d1_door(cpu, 0x004B)
            self.assertFalse(self._d1_lift_pot(cpu), "pot gave a second key after a door round trip")
            self.assertEqual(cpu.get(SMALL_KEYS), 1)
        finally:
            cpu.close()


if __name__ == "__main__":
    unittest.main()
