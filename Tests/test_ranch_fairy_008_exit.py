#!/usr/bin/env python3
"""Regression tests for Room $008 west fairy exit (#021-#024) + OW $36 0xEB (#029).

1. Kit contract test on Dungeons/Data/kits/kalyxo_fairy_fountain.kit.json:
   - Scoped exclusively to Room 0x008 ("rooms": ["008"]).
   - Sets inner vertical-wall lip chars "056" and "05A" to "0x00" (walkable),
     matching vanilla ALTTP UnderworldTileTypes[0x0AD] == 0x00 so col 23 stays
     walkable without moving any room walls, corners, arches, or statues.
2. Real 65816 LakeSnes Room $008 load (LoadDefaultTileTypes -> Underworld_LoadRoom
   -> Oracle_WallSel_LoadTileAttr -> Underworld_LoadAttributeTable) proving:
   - On candidate compiled ROM (OOS_COMPILED_ROM + OOS_COMPILED_SYM) with
     untouched live Room $008 geometry:
     * Right bird statue (18..21, 48..51) remains solid (0x01/0x02).
     * Full 16px walkable lane (cols 22..23 == 0x00) runs beside the statue
       for rows 45..52, directly meeting Door 0x48 mouth ($85 at col 24, rows 48..49).
     * Exact 16x16 Link footprint [x, x+15] x [y+8, y+23] flood-fill from
       landing (120, 416) reaches x >= 184 on rows 48..49 (entering $85 mouth),
       matching vanilla ALTTP reachability (5,791 poses).
     * Door 0x48 west mouth ($85 cols 24..31) and east shutter ($F0 cols 38..39)
       remain intact.
   - On an unfixed baseline compiled ROM (OOS_BASELINE_COMPILED_ROM + _SYM):
     * Exact same 16x16 flood-fill is trapped at x <= 168 by solid col 23 (0x01).
3. OW $36 sprite list check on candidate ROM (OOS_COMPILED_ROM):
   - Zero stray Heart Piece (0xEB) entries in Map $36 Phase 1 or Phase 2 (20 remaining).
"""
from __future__ import annotations

from collections import deque
import json
import os
from pathlib import Path
import sys
import unittest

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from test_fortress_tingle_and_split_arena import CompiledHarness, load_symbols  # noqa: E402

KIT_PATH = ROOT / "Dungeons" / "Data" / "kits" / "kalyxo_fairy_fountain.kit.json"

# Vanilla LoROM entry points
LOAD_DEFAULT_TILE_TYPES = 0x0E97D9
UNDERWORLD_LOAD_ROOM = 0x01873A
UNDERWORLD_LOAD_ATTR_TABLE = 0x01B8BF


def _read_ow_map_sprites(rom: bytes, map_id: int, phase: int) -> list[tuple[int, int, int]]:
    """Return [(y, x, sprite_id), ...] for map_id in the given OW phase."""
    sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))
    import stage_post_b1_night_vram_and_pits as st  # noqa: E402

    _, list_pc = st._decode_ow_sprite_list_pc(rom, map_id, phase)
    return [(y, x, sid) for _, y, x, sid in st._read_ow_sprite_entries(rom, list_pc)]


def _load_room_008_colmapb(lib, rom: bytes, syms: dict[str, int]) -> list[list[int]]:
    """Run real 65816 Room $008 load + WallSel tile attributes + collision map builder."""
    s = dict(syms)
    s["LoadDefaultTileTypes"] = LOAD_DEFAULT_TILE_TYPES
    s["Underworld_LoadRoom"] = UNDERWORLD_LOAD_ROOM
    s["Underworld_LoadAttributeTable"] = UNDERWORLD_LOAD_ATTR_TABLE
    h = CompiledHarness(lib, rom, s, default_db=0)
    try:
        h.put16(0xA0, 0x0008)
        h.put16(0x048E, 0x0008)
        h.put16(0x0110, 0x0008 * 3)
        h.put(0x1B, 1)  # indoors
        for addr in range(0x7EFB40, 0x7EFC60, 2):
            h.put16(addr, 0xFFFF)  # empty torch table sentinel
        h.call("LoadDefaultTileTypes", db=0, mf=True, xf=True, long_call=True, max_steps=100000)
        h.call("Underworld_LoadRoom", db=0, mf=True, xf=True, long_call=True, max_steps=500000)
        h.call("WallSel_LoadTileAttr", db=0, mf=True, xf=True, long_call=True, max_steps=200000)
        h.call(
            "Underworld_LoadAttributeTable",
            db=0,
            mf=True,
            xf=True,
            long_call=True,
            max_steps=1000000,
        )
        return [
            [h.get(0x7F3000 + y * 64 + x) for x in range(64)]
            for y in range(64)
        ]
    finally:
        h.close()


def _flood_fill_16x16(
    colmapb: list[list[int]],
    start_x: int = 120,
    start_y: int = 416,
    max_x_cap: int = 192,
) -> tuple[int, int, bool]:
    """Flood-fill 16x16 Link footprint [x, x+15] x [y+8, y+23] on COLMAPB."""
    passable = {0x00, 0x09, 0x85}  # floor, shallow fairy pool, open east doorway mouth

    def pose_ok(px: int, py: int) -> tuple[bool, bool]:
        tx0, tx1 = px // 8, (px + 15) // 8
        ty0, ty1 = (py + 8) // 8, (py + 23) // 8
        if tx0 < 0 or tx1 >= 64 or ty0 < 0 or ty1 >= 64:
            return False, False
        touched_85 = False
        for ty in range(ty0, ty1 + 1):
            for tx in range(tx0, tx1 + 1):
                v = colmapb[ty][tx]
                if v not in passable:
                    return False, False
                if v == 0x85:
                    touched_85 = True
        return True, touched_85

    ok0, t0 = pose_ok(start_x, start_y)
    if not ok0:
        return 0, start_x, False

    seen = {(start_x, start_y)}
    q = deque([(start_x, start_y)])
    max_x = start_x
    touched = t0
    while q:
        x, y = q.popleft()
        if x > max_x:
            max_x = x
        if x >= max_x_cap:
            continue
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                nx, ny = x + dx, y + dy
                if nx < 0 or nx > max_x_cap or ny < 320 or ny > 460:
                    continue
                if (nx, ny) in seen:
                    continue
                ok, hit_85 = pose_ok(nx, ny)
                if ok:
                    seen.add((nx, ny))
                    if hit_85:
                        touched = True
                    q.append((nx, ny))
    return len(seen), max_x, touched


class RanchFairy008KitContractTests(unittest.TestCase):
    def test_kalyxo_fairy_fountain_inner_wall_lip_matches_vanilla_walkable_00(self) -> None:
        kit = json.loads(KIT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(kit["kit"], "kalyxo_fairy_fountain")
        self.assertEqual(kit["rooms"], ["008"], "Kit fix must stay scoped exclusively to Room 0x008")
        self.assertEqual(kit["sync_style"], "0x9F")
        tt = kit["tile_types"]
        # Vanilla ALTTP 0x064/0x063/0x062/0x061 inner 8px lip (0x0AD) is TileType 0x00.
        self.assertEqual(tt["056"], "0x00", "Inner vertical-wall lip char 0x056 must be walkable 0x00")
        self.assertEqual(tt["05A"], "0x00", "Inner vertical-wall lip char 0x05A must be walkable 0x00")
        # Outer solid wall face chars (0x055, 0x059) must stay solid 0x01.
        self.assertEqual(tt["055"], "0x01")
        self.assertEqual(tt["059"], "0x01")


class RanchFairy008CompiledTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        rom_env = os.environ.get("OOS_COMPILED_ROM")
        sym_env = os.environ.get("OOS_COMPILED_SYM")
        if not rom_env or not sym_env:
            raise unittest.SkipTest("Set OOS_COMPILED_ROM and OOS_COMPILED_SYM to run compiled $008/OW$36 tests")
        cls.rom_path = Path(rom_env)
        cls.sym_path = Path(sym_env)
        if not cls.rom_path.is_file() or not cls.sym_path.is_file():
            raise unittest.SkipTest(f"Missing compiled ROM/sym: {cls.rom_path}, {cls.sym_path}")
        cls.lib = CompiledHarness.get_lib()
        if cls.lib is None:
            raise unittest.SkipTest("LakeSnes CPU library unavailable")
        cls.rom = cls.rom_path.read_bytes()
        cls.syms = load_symbols(cls.sym_path)

    def test_room_008_colmapb_opens_16px_lane_into_east_door_85(self) -> None:
        colmapb = _load_room_008_colmapb(self.lib, self.rom, self.syms)

        # 1. Right bird statue (x=18..21, y=48..51) remains solid
        for y in range(48, 52):
            for x in range(18, 22):
                self.assertIn(
                    colmapb[y][x],
                    (0x01, 0x02),
                    f"Right bird statue tile ({x},{y}) expected solid, got 0x{colmapb[y][x]:02X}",
                )

        # 2. Full 16px walkable corridor at cols 22..23 across rows 45..52
        for y in range(45, 53):
            for x in (22, 23):
                self.assertEqual(
                    colmapb[y][x],
                    0x00,
                    f"Walkable lane ({x},{y}) blocked by 0x{colmapb[y][x]:02X}",
                )

        # 3. Solid wall column at x=24 (rows 45, 46, 51, 52) stays solid!
        for y in (45, 46, 51, 52):
            self.assertEqual(colmapb[y][24], 0x01, f"East wall col 24 ({y}) must stay solid")

        # 4. Door 0x48 mouth ($85 at cols 24..31) and east shutter ($F0 at cols 38..39) on rows 48..49
        for y in (48, 49):
            for x in range(24, 32):
                self.assertEqual(colmapb[y][x], 0x85, f"Door mouth ({x},{y}) != $85")
            for x in (38, 39):
                self.assertEqual(colmapb[y][x], 0xF0, f"East shutter ({x},{y}) != $F0")

        # 5. Exact 16x16 Link footprint flood-fill from (120, 416) reaches Door $85 mouth!
        visited, max_x, touched_85 = _flood_fill_16x16(colmapb, start_x=120, start_y=416, max_x_cap=192)
        self.assertTrue(
            touched_85,
            f"16x16 flood-fill from (120,416) failed to reach $85 mouth (visited={visited}, max_x={max_x})",
        )
        self.assertGreaterEqual(max_x, 184, f"Expected Link to enter $85 mouth (x>=184), got max_x={max_x}")

    def test_baseline_unedited_room_008_is_blocked_at_x168(self) -> None:
        base_rom = os.environ.get("OOS_BASELINE_COMPILED_ROM")
        base_sym = os.environ.get("OOS_BASELINE_COMPILED_SYM")
        if not base_rom or not base_sym:
            self.skipTest("Set OOS_BASELINE_COMPILED_ROM and OOS_BASELINE_COMPILED_SYM for negative control")
        colmapb = _load_room_008_colmapb(self.lib, Path(base_rom).read_bytes(), load_symbols(Path(base_sym)))
        for y in range(45, 53):
            self.assertEqual(colmapb[y][23], 0x01, f"Baseline expected solid wall at (23,{y})")
        visited, max_x, touched_85 = _flood_fill_16x16(colmapb, start_x=120, start_y=416, max_x_cap=192)
        self.assertFalse(touched_85, "Baseline unfixed $008 unexpectedly reached $85")
        self.assertLessEqual(max_x, 168, f"Baseline expected trapped at x<=168, got max_x={max_x} (visited={visited})")

    def test_ow_36_has_no_stray_heart_piece_0xeb_in_phase1_or_phase2(self) -> None:
        for phase in (1, 2):
            sprites = _read_ow_map_sprites(self.rom, 0x36, phase)
            ids = [sid for _, _, sid in sprites]
            self.assertNotIn(
                0xEB,
                ids,
                f"OW $36 phase {phase} still contains stray Heart Piece 0xEB: {sprites}",
            )
            self.assertEqual(
                len(sprites),
                20,
                f"OW $36 phase {phase} expected 20 remaining sprites after removing 0xEB, got {len(sprites)}",
            )


if __name__ == "__main__":
    unittest.main()
