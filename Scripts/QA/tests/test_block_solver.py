#!/usr/bin/env python3
"""Unit and fixture tests for Scripts/QA/block_solver.py (Lane T8)."""

from __future__ import annotations

import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from Scripts.QA import block_solver as bs  # noqa: E402
from Scripts.QA import layer_lint as ll  # noqa: E402

BACKUP_DIR = Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/backups"
BAD_DD_BACKUP = BACKUP_DIR / "rom_pre_d5_dd_cd_20261201T122010Z_1d8b7543"
GOOD_DD_BACKUP = BACKUP_DIR / "rom_pre_d5_ce_stair_20261201T150516Z_6e712858"


def _make_grid(
    fill: int = 0x01,
    rects: list[tuple[int, int, int, int, int]] | None = None,
    overrides: dict[tuple[int, int], int] | None = None,
) -> tuple[tuple[int, ...], ...]:
    """Build a 64x64 Tile8 grid filled with `fill`, then apply (x0,y0,x1,y1,val) rects."""
    grid = [[fill for _ in range(ll.COLMAP_SIZE)] for _ in range(ll.COLMAP_SIZE)]
    if rects:
        for x0, y0, x1, y1, val in rects:
            for y in range(y0, y1):
                for x in range(x0, x1):
                    grid[y][x] = val
    if overrides:
        for (x, y), val in overrides.items():
            grid[y][x] = val
    return tuple(tuple(row) for row in grid)


def _make_colmaps(
    room_id: int = 0xDD,
    upper_rects: list[tuple[int, int, int, int, int]] | None = None,
    lower_rects: list[tuple[int, int, int, int, int]] | None = None,
) -> ll.RoomCollisionMaps:
    return ll.RoomCollisionMaps(
        room_id=room_id,
        colmapa=_make_grid(0x01, upper_rects),
        colmapb=_make_grid(0x01, lower_rects),
    )


def _make_room(
    room_id: int = 0xDD,
    sprites: tuple[ll.SpriteEntry, ...] = (),
    name: str = "Test Room",
) -> ll.RoomData:
    return ll.RoomData(
        room_id=room_id,
        name=name,
        tag1=0x16,
        tag2=0x00,
        bg2_mode=0,
        collision_mode=0,
        layout=0,
        sprites=sprites,
        doors=(),
    )


class TestIceBlockPhysics(unittest.TestCase):
    """Synthetic unit tests for $D5 sliding ice blocks, pits, stops, and switches."""

    def test_single_push_reaches_switch(self) -> None:
        # Open ice arena (10..30, 10..30), block at (16, 20), switch 0x24 at (16, 12)
        cm = _make_colmaps(
            room_id=0xAE,
            upper_rects=[
                (10, 10, 30, 30, 0x0E),
                (16, 12, 18, 14, 0x24),
            ],
        )
        room = _make_room(
            room_id=0xAE,
            sprites=(ll.SpriteEntry(0, 0xD5, "IceBlock", x=8, y=10, subtype=0, layer=0),),
        )
        rep = bs.solve_room(room, cm)
        self.assertEqual(rep.status, "solvable")
        self.assertTrue(rep.all_switches_solvable)
        self.assertEqual(len(rep.switch_results), 1)
        sr = rep.switch_results[0]
        self.assertEqual(sr.min_pushes, 1)
        self.assertEqual(sr.shortest_sequence[0].direction, "U")
        self.assertEqual(sr.shortest_sequence[0].to_pos, (16, 12))
        self.assertEqual(sr.shortest_sequence[0].outcome, "switch")

    def test_two_push_with_stop_block(self) -> None:
        # Arena (10..30, 10..30), block at (20, 14), stop block (0x27) at (20, 22),
        # switch 0x24 at (14, 20). Solution: D -> (20, 20), then L -> (14, 20).
        cm = _make_colmaps(
            room_id=0xDD,
            upper_rects=[
                (10, 10, 30, 30, 0x0E),
                (20, 22, 22, 24, 0x27),
                (14, 20, 16, 22, 0x24),
            ],
        )
        room = _make_room(
            room_id=0xDD,
            sprites=(ll.SpriteEntry(4, 0xD5, "IceBlock", x=10, y=7, subtype=0, layer=0),),
        )
        rep = bs.solve_room(room, cm)
        self.assertEqual(rep.status, "solvable")
        sr = rep.switch_results[0]
        self.assertEqual(sr.min_pushes, 2)
        self.assertEqual([s.direction for s in sr.shortest_sequence], ["D", "L"])
        self.assertEqual(sr.shortest_sequence[-1].to_pos, (14, 20))

    def test_wall_hugging_block_is_unsolvable(self) -> None:
        # Mirrors bad $DD: block at (14, 10) flush against top wall y=9, stop at (18, 10),
        # left wall at x=11 -> can only slide between x=12 and x=16, never downwards.
        cm = _make_colmaps(
            room_id=0xDD,
            upper_rects=[
                (12, 10, 28, 24, 0x0E),
                (18, 10, 20, 12, 0x27),
                (20, 18, 22, 20, 0x24),
            ],
        )
        room = _make_room(
            room_id=0xDD,
            sprites=(ll.SpriteEntry(4, 0xD5, "IceBlock", x=7, y=5, subtype=0, layer=0),),
        )
        rep = bs.solve_room(room, cm)
        self.assertEqual(rep.status, "unsolvable")
        self.assertFalse(rep.all_switches_solvable)
        self.assertEqual(rep.block_reachability[0].visited_positions, 3)
        self.assertEqual(rep.block_reachability[0].reachable_bounds_tile8, (12, 10, 16, 10))

    def test_pit_recovery_resets_block_vs_normal_stops_at_pit(self) -> None:
        # Arena with a 2x2 pit at (22, 14..16), block at (16, 14)
        cm = _make_colmaps(
            room_id=0xAF,
            upper_rects=[
                (10, 10, 30, 22, 0x0E),
                (22, 14, 26, 18, 0x20),
            ],
        )
        grid = bs.build_effective_grid(cm, 0)

        # Normal room (pit_recovery=False): stops flush before pit at x=20
        bx, by, outcome = bs.slide_ice_block(
            grid, 16, 14, 1, 0, spawn=(16, 14), pit_recovery=False
        )
        self.assertEqual((bx, by, outcome), (20, 14, "slide"))

        # Pit-recovery room (pit_recovery=True, IceBlock_PitStep): slides onto pit and resets to spawn
        bx2, by2, outcome2 = bs.slide_ice_block(
            grid, 16, 14, 1, 0, spawn=(16, 14), pit_recovery=True
        )
        self.assertEqual((bx2, by2, outcome2), (16, 14, "pit_reset"))

        # Cross-floor drop room ($CE): slides into pit and drops out of room
        bx3, by3, outcome3 = bs.slide_ice_block(
            grid, 16, 14, 1, 0, spawn=(16, 14), pit_recovery=False, cross_floor_drop=True
        )
        self.assertEqual(outcome3, "pit_drop")
        self.assertEqual(bx3, 21)

    def test_pot_hidden_switch_0x88_is_solvable(self) -> None:
        # Pot 0x70 at (16, 12) hides switch 0x88; block at (16, 20)
        cm = _make_colmaps(
            room_id=0xAE,
            upper_rects=[
                (10, 10, 26, 26, 0x0E),
                (16, 12, 18, 14, 0x70),
            ],
        )
        room = _make_room(
            room_id=0xAE,
            sprites=(ll.SpriteEntry(2, 0xD5, "IceBlock", x=8, y=10, subtype=0, layer=0),),
        )
        rep = bs.solve_room(room, cm, pot_switches=[(0, 16, 12)])
        self.assertEqual(rep.status, "solvable")
        self.assertEqual(rep.switch_results[0].switch_source, "pot_switch")
        self.assertEqual(rep.switch_results[0].min_pushes, 1)

    def test_sibling_block_stops_slide(self) -> None:
        # Arena (10..30, 10..20), block 0 at (14, 14), sibling block 1 at (20, 14).
        # Pushing block 0 RIGHT stops flush at (18, 14) against sibling.
        cm = _make_colmaps(
            room_id=0xDD,
            upper_rects=[(10, 10, 30, 20, 0x0E)],
        )
        grid = bs.build_effective_grid(cm, 0)
        sibling = bs.BlockEntity(1, "ice_block", 0, 20, 14)
        bx, by, outcome = bs.slide_ice_block(
            grid, 14, 14, 1, 0, spawn=(14, 14), sibling_cells=frozenset(sibling.footprint())
        )
        self.assertEqual((bx, by, outcome), (18, 14, "slide"))

    def test_link_component_prevents_teleporting_past_block(self) -> None:
        # Narrow 2-tile vertical corridor x=14..15, y=10..24.
        # Block at (14, 16), switch at (14, 12). Link starts BELOW block at (14, 20)
        # -> can push UP to (14, 12) (solvable).
        # If Link starts ABOVE block at (14, 12) -> CANNOT get below block to push UP!
        cm = _make_colmaps(
            room_id=0xDD,
            upper_rects=[
                (14, 10, 16, 24, 0x0E),
                (14, 12, 16, 14, 0x24),
            ],
        )
        room = _make_room(
            room_id=0xDD,
            sprites=(ll.SpriteEntry(0, 0xD5, "IceBlock", x=7, y=8, subtype=0, layer=0),),
        )
        rep_from_below = bs.solve_room(room, cm, extra_link_starts=[(14, 20)])
        self.assertEqual(rep_from_below.status, "solvable")

        rep_from_above = bs.solve_room(room, cm, extra_link_starts=[(14, 12)])
        self.assertEqual(rep_from_above.status, "unsolvable")

    def test_layer_1_block_uses_colmapb(self) -> None:
        # COLMAPA is solid wall everywhere; COLMAPB has floor + switch at (16, 12)
        cm = _make_colmaps(
            room_id=0xDD,
            upper_rects=[],
            lower_rects=[
                (10, 10, 26, 26, 0x00),
                (16, 12, 18, 14, 0x24),
            ],
        )
        room = _make_room(
            room_id=0xDD,
            sprites=(ll.SpriteEntry(0, 0xD5, "IceBlock", x=8, y=10, subtype=0, layer=1),),
        )
        rep = bs.solve_room(room, cm)
        self.assertEqual(rep.status, "solvable")
        self.assertEqual(rep.switch_results[0].switch_layer, 1)

    def test_statue_1c_pull_and_push_to_switch(self) -> None:
        # Statue $1C tucked into an alcove at (20, 10) with walls on top/left/right;
        # Link must pull it DOWN first, then push it LEFT onto switch at (14, 12).
        cm = _make_colmaps(
            room_id=0xCF,
            upper_rects=[
                (20, 10, 22, 12, 0x00),  # alcove
                (12, 12, 24, 18, 0x00),  # hallway below alcove
                (14, 12, 16, 14, 0x24),  # switch
            ],
        )
        room = _make_room(
            room_id=0xCF,
            sprites=(ll.SpriteEntry(8, 0x1C, "Statue", x=10, y=5, subtype=0, layer=0),),
        )
        rep = bs.solve_room(room, cm)
        self.assertEqual(rep.status, "solvable")
        seq = rep.switch_results[0].shortest_sequence
        self.assertEqual(seq[0].action, "pull")
        self.assertEqual(seq[0].direction, "D")
        self.assertEqual(seq[-1].to_pos, (14, 12))

    def test_door_seeding_rejects_walled_off_block(self) -> None:
        # Door enters west foyer (4..10, 46..52); block + switch sit in a separate
        # walled enclosure (20..30, 10..22) with no door or stair access.
        cm = _make_colmaps(
            room_id=0xDD,
            upper_rects=[
                (4, 46, 10, 52, 0x00),
                (20, 10, 30, 22, 0x0E),
                (22, 12, 24, 14, 0x24),
            ],
        )
        room = ll.RoomData(
            room_id=0xDD,
            name="Walled Enclosure",
            tag1=0x16,
            tag2=0x00,
            bg2_mode=0,
            collision_mode=0,
            layout=0,
            sprites=(ll.SpriteEntry(0, 0xD5, "IceBlock", x=11, y=9, subtype=0, layer=0),),
            doors=(ll.DoorEntry(0, "West", "Normal Door", 0, tile_x=2, tile_y=47),),
        )
        rep = bs.solve_room(room, cm)
        self.assertEqual(rep.status, "unsolvable")
        self.assertEqual(rep.block_reachability[0].visited_positions, 1)

    def test_link_requires_2x2_walkable_footprint(self) -> None:
        # Link enters above block at (14, 10) and can only reach south push spot (14, 18)
        # via a 1-Tile8-wide (8px) squeeze at x=12, y=14..18 -> must be UNSOLVABLE for 16px Link!
        cm_narrow = _make_colmaps(
            room_id=0xDD,
            upper_rects=[
                (12, 10, 18, 16, 0x0E),  # north landing + slide lane
                (12, 16, 13, 20, 0x00),  # 1-Tile8 (8px) crack around left side
                (12, 18, 18, 22, 0x00),  # south push pocket
                (14, 10, 16, 12, 0x24),  # switch above block
            ],
        )
        room = _make_room(
            room_id=0xDD,
            sprites=(ll.SpriteEntry(0, 0xD5, "IceBlock", x=7, y=8, subtype=0, layer=0),),
        )
        rep_narrow = bs.solve_room(room, cm_narrow, extra_link_starts=[(16, 10)])
        self.assertEqual(rep_narrow.status, "unsolvable")

        # Widening the side passage to 2 Tile8s (16px, x=12..13) makes it SOLVABLE!
        cm_wide = _make_colmaps(
            room_id=0xDD,
            upper_rects=[
                (12, 10, 18, 16, 0x0E),
                (12, 16, 14, 20, 0x00),  # 2-Tile8 (16px) corridor
                (12, 18, 18, 22, 0x00),
                (14, 10, 16, 12, 0x24),
            ],
        )
        rep_wide = bs.solve_room(room, cm_wide, extra_link_starts=[(16, 10)])
        self.assertEqual(rep_wide.status, "solvable")


class TestExportParsers(unittest.TestCase):
    """Tests for pot-switch and vanilla pushable_block export JSON parsing."""

    def test_parse_pot_switches_filters_paired_0x88(self) -> None:
        payload = {
            "pot_items": {
                "items": [
                    {"tile_x": 40, "tile_y": 40, "item_id": "0x88", "plane": "upper", "pair_status": "paired"},
                    {"tile_x": 38, "tile_y": 23, "item_id": "0x88", "plane": "upper", "pair_status": "orphaned"},
                    {"tile_x": 6, "tile_y": 14, "item_id": "0x0C", "plane": "upper", "pair_status": "paired"},
                    {"tile_x": 12, "tile_y": 18, "item_id": "0x88", "plane": "lower", "pair_status": "paired"},
                ]
            }
        }
        self.assertEqual(bs.parse_pot_switches_from_export(payload), [(0, 40, 40), (1, 12, 18)])

    def test_parse_pushable_blocks_filters_kind(self) -> None:
        payload = {
            "pot_items": {
                "liftables": {
                    "slots": [
                        {"slot": 0, "kind": "pot", "plane": "upper", "tile_x": 10, "tile_y": 10},
                        {"slot": 3, "kind": "pushable_block", "plane": "upper", "tile_x": 30, "tile_y": 21},
                    ]
                }
            }
        }
        blocks = bs.parse_pushable_blocks_from_export(payload)
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0].kind, "pushable_block")
        self.assertEqual((blocks[0].x, blocks[0].y), (30, 21))

    def test_failed_room_export_raises_for_standard_rooms(self) -> None:
        from unittest import mock
        import subprocess

        bad_proc = subprocess.CompletedProcess(["z3ed"], returncode=1, stdout="", stderr="export crash")
        with mock.patch.object(bs.subprocess, "run", return_value=bad_proc):
            with self.assertRaisesRegex(RuntimeError, "dungeon-export-room failed"):
                bs._load_room_export_json("/tmp/fake.sfc", 0xAE)
            # Expanded rooms (>0x127) legitimately return None without calling z3ed
            self.assertIsNone(bs._load_room_export_json("/tmp/fake.sfc", 0x128))


class TestD5DDFixtureROMs(unittest.TestCase):
    """Regression fixture tests on copies of bad (1d8b7543) and good (6e712858) ROMs."""

    @classmethod
    def setUpClass(cls) -> None:
        if not ll.DEFAULT_Z3ED.exists():
            raise unittest.SkipTest(f"z3ed not found at {ll.DEFAULT_Z3ED}")
        if not BAD_DD_BACKUP.exists() or not GOOD_DD_BACKUP.exists():
            raise unittest.SkipTest("D5 $DD backup fixture ROMs not present on this machine")
        cls._tmp = tempfile.TemporaryDirectory(prefix="t8_block_solver_")
        tmp_path = Path(cls._tmp.name)
        cls.bad_rom = tmp_path / "bad_dd_1d8b7543.sfc"
        cls.good_rom = tmp_path / "good_dd_6e712858.sfc"
        shutil.copy2(BAD_DD_BACKUP, cls.bad_rom)
        shutil.copy2(GOOD_DD_BACKUP, cls.good_rom)

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "_tmp"):
            cls._tmp.cleanup()

    def test_bad_dd_1d8b7543_is_unsolvable(self) -> None:
        rep = bs.solve_rom_room(self.bad_rom, 0xDD)
        self.assertEqual(rep.room_id, 0xDD)
        self.assertEqual(rep.status, "unsolvable")
        self.assertFalse(rep.all_switches_solvable)
        self.assertEqual(len(rep.blocks), 1)
        self.assertEqual(rep.blocks[0].x, 44)
        self.assertEqual(rep.blocks[0].y, 46)
        # Matches PLAN.md item 10: block at (22,23) only slides between x=336 and x=368 px
        self.assertEqual(rep.block_reachability[0].reachable_bounds_px[0], 336)
        self.assertEqual(rep.block_reachability[0].reachable_bounds_px[2], 368)
        self.assertEqual(rep.switch_results[0].switch_pos, (50, 52))
        self.assertFalse(rep.switch_results[0].solvable)

    def test_good_dd_6e712858_is_solvable(self) -> None:
        rep = bs.solve_rom_room(self.good_rom, 0xDD)
        self.assertEqual(rep.room_id, 0xDD)
        self.assertEqual(rep.status, "solvable")
        self.assertTrue(rep.all_switches_solvable)
        self.assertEqual(len(rep.blocks), 1)
        self.assertEqual((rep.blocks[0].x, rep.blocks[0].y), (54, 48))
        sr = rep.switch_results[0]
        self.assertEqual(sr.switch_pos, (50, 52))
        self.assertTrue(sr.solvable)
        self.assertEqual(sr.min_pushes, 2)
        self.assertEqual([s.direction for s in sr.shortest_sequence], ["D", "L"])

    def test_cli_exit_codes_and_json_output(self) -> None:
        buf_bad = io.StringIO()
        with redirect_stdout(buf_bad):
            rc_bad = bs.main(["--rom", str(self.bad_rom), "--rooms", "DD", "--format", "json"])
        self.assertEqual(rc_bad, 1)
        data_bad = json.loads(buf_bad.getvalue())
        self.assertEqual(data_bad["reports"][0]["status"], "unsolvable")

        buf_good = io.StringIO()
        with redirect_stdout(buf_good):
            rc_good = bs.main(["--rom", str(self.good_rom), "--rooms", "DD", "--format", "json"])
        self.assertEqual(rc_good, 0)
        data_good = json.loads(buf_good.getvalue())
        self.assertEqual(data_good["reports"][0]["status"], "solvable")


if __name__ == "__main__":
    unittest.main()
