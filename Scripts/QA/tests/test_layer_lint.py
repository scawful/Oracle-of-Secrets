#!/usr/bin/env python3
"""Unit and fixture tests for Scripts/QA/layer_lint.py (Lane T5)."""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_QA = Path(__file__).resolve().parents[1]
if str(SCRIPTS_QA) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_QA))

import layer_lint as ll  # noqa: E402

BACKUP_DIR = Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/backups"
BAD_CD_BACKUP = BACKUP_DIR / "rom_pre_d5_dd_cd_20261201T122010Z_1d8b7543"
GOOD_CD_BACKUP = BACKUP_DIR / "rom_pre_d5_ce_stair_20261201T150516Z_6e712858"


def _make_grid(fill: int = 0x00, overrides: dict[tuple[int, int], int] | None = None) -> tuple[tuple[int, ...], ...]:
    grid = [[fill for _ in range(ll.COLMAP_SIZE)] for _ in range(ll.COLMAP_SIZE)]
    if overrides:
        for (x, y), val in overrides.items():
            grid[y][x] = val
    return tuple(tuple(row) for row in grid)


def _make_colmaps(
    room_id: int = 0xCD,
    upper_fill: int = 0x00,
    lower_fill: int = 0x00,
    upper_overrides: dict[tuple[int, int], int] | None = None,
    lower_overrides: dict[tuple[int, int], int] | None = None,
) -> ll.RoomCollisionMaps:
    return ll.RoomCollisionMaps(
        room_id=room_id,
        colmapa=_make_grid(upper_fill, upper_overrides),
        colmapb=_make_grid(lower_fill, lower_overrides),
    )


def _rows_from_grid(grid: tuple[tuple[int, ...], ...]) -> list[str]:
    return [" ".join(f"{v:02X}" for v in row) for row in grid]


class TestColmapReaderAPI(unittest.TestCase):
    """Tests for the reusable COLMAPA/B reader exported for Wave 2 (T8)."""

    def test_parse_tile_types_json_roundtrip(self) -> None:
        upper = _make_grid(0x01, {(10, 12): 0x00, (20, 40): 0x1C, (21, 34): 0x1E})
        lower = _make_grid(0x00, {(20, 40): 0x0E, (5, 5): 0x01})
        payload = {
            "room_id": "0x0CD",
            "blockset": 11,
            "layout_id": 4,
            "has_custom_collision": True,
            "custom_collision_cells": 7,
            "layers": [
                {"layer": "upper", "rows": _rows_from_grid(upper)},
                {"layer": "lower", "rows": _rows_from_grid(lower)},
            ],
        }
        cm = ll.parse_tile_types_json(payload)
        self.assertEqual(cm.room_id, 0xCD)
        self.assertEqual(cm.blockset, 11)
        self.assertEqual(cm.layout_id, 4)
        self.assertTrue(cm.has_custom_collision)
        self.assertEqual(cm.custom_collision_cells, 7)

        self.assertEqual(cm.tile_at(0, 10, 12), 0x00)
        self.assertEqual(cm.tile_at(0, 20, 40), 0x1C)
        self.assertEqual(cm.tile_at(1, 20, 40), 0x0E)
        self.assertEqual(cm.tile_at(0, -1, 0), 0x01)
        self.assertEqual(cm.tile_at(1, 64, 64), 0x01)

        self.assertTrue(cm.is_walkable(0, 10, 12))
        self.assertTrue(cm.is_solid_or_void(0, 20, 40))
        self.assertTrue(cm.is_layer2_overlay(20, 40))
        self.assertTrue(cm.is_walkable(1, 20, 40))
        self.assertTrue(cm.has_bg2_geometry("NW"))
        self.assertTrue(cm.has_layer_swap_stairs("S"))
        self.assertFalse(cm.has_layer_swap_stairs("N"))

        self.assertEqual(cm.footprint_tiles(0, 10, 12, 2, 2), [0x00, 0x01, 0x01, 0x01])

        with self.assertRaises(ValueError):
            cm.grid(2)

    def test_parse_tile_types_json_missing_layer_raises(self) -> None:
        payload = {"room_id": "0x01", "layers": [{"layer": "upper", "rows": _rows_from_grid(_make_grid())}]}
        with self.assertRaises(ValueError):
            ll.parse_tile_types_json(payload)

    def test_extract_json_skips_z3ed_info_banner(self) -> None:
        raw = "[11:40:18.398] [INFO ] [Graphics] Loading 255 sheets...\n{\"room_id\": \"0xCD\"}"
        parsed = ll._extract_json_object(raw)
        self.assertEqual(parsed["room_id"], "0xCD")


class TestSpriteLayerLint(unittest.TestCase):
    """Tests for sprite_layer_mismatch and kill_tag_layer_mismatch rules."""

    def test_layer0_sprite_over_1c_overlay_flagged(self) -> None:
        # S half is all 0x1C overlay on COLMAPA, 0x0E ice floor on COLMAPB
        upper_ov = {(x, y): 0x1C for y in range(32, 64) for x in range(64)}
        lower_ov = {(x, y): 0x0E for y in range(32, 64) for x in range(64)}
        cm = _make_colmaps(0xCD, upper_fill=0x00, lower_fill=0x00, upper_overrides=upper_ov, lower_overrides=lower_ov)

        room = ll.RoomData(
            room_id=0xCD,
            name="Sunken Test",
            tag1=0x00,
            tag2=0x08,  # Kill enemies (S half) -> Open door
            bg2_mode=6,
            collision_mode=0,
            layout=4,
            sprites=(
                ll.SpriteEntry(index=0, sprite_id=0x99, name="Penguin", x=26, y=23, subtype=0, layer=0),
                ll.SpriteEntry(index=1, sprite_id=0x99, name="Penguin", x=5, y=8, subtype=0, layer=0),
            ),
            doors=(
                ll.DoorEntry(index=0, direction="East", type_name="Double Shutter (Lower)", type_id=0x44, tile_x=55, tile_y=47),
            ),
        )
        res = ll.lint_room(room, cm, hitbox_table=bytes(256))
        self.assertFalse(res.clean)
        rules = [f.rule for f in res.findings]
        self.assertIn("sprite_layer_mismatch", rules)
        self.assertIn("kill_tag_layer_mismatch", rules)

        sp_hits = [f for f in res.findings if f.rule == "sprite_layer_mismatch"]
        self.assertEqual([f.sprite_index for f in sp_hits], [0])
        self.assertEqual(sp_hits[0].severity, "error")

        kt_hits = [f for f in res.findings if f.rule == "kill_tag_layer_mismatch"]
        self.assertEqual(len(kt_hits), 1)
        self.assertEqual(kt_hits[0].tag_id, "0x08")
        self.assertEqual(kt_hits[0].affected_sprite_indices, (0,))
        self.assertEqual(kt_hits[0].link_reachable_layers, (1,))

    def test_layer1_sprite_over_1c_overlay_is_clean(self) -> None:
        upper_ov = {(x, y): 0x1C for y in range(32, 64) for x in range(64)}
        lower_ov = {(x, y): 0x0E for y in range(32, 64) for x in range(64)}
        cm = _make_colmaps(0xCD, upper_fill=0x00, lower_fill=0x00, upper_overrides=upper_ov, lower_overrides=lower_ov)

        room = ll.RoomData(
            room_id=0xCD,
            name="Sunken Fixed",
            tag1=0x00,
            tag2=0x08,
            bg2_mode=6,
            collision_mode=0,
            layout=4,
            sprites=(
                ll.SpriteEntry(index=0, sprite_id=0x99, name="Penguin", x=26, y=23, subtype=0, layer=1),
                ll.SpriteEntry(index=1, sprite_id=0x99, name="Penguin", x=5, y=8, subtype=0, layer=0),
            ),
            doors=(
                ll.DoorEntry(index=0, direction="East", type_name="Double Shutter (Lower)", type_id=0x44, tile_x=55, tile_y=47),
            ),
        )
        res = ll.lint_room(room, cm, hitbox_table=bytes(256))
        self.assertTrue(res.clean, f"Expected clean room, got: {res.findings}")

    def test_single_layer_room_wall_sprite_not_false_positive(self) -> None:
        # Normal 1-layer room: COLMAPA has walls (0x01) around perimeter, COLMAPB is blank 0x00
        upper_ov = {(x, y): 0x01 for y in range(6) for x in range(64)}
        cm = _make_colmaps(0x10, upper_fill=0x00, lower_fill=0x00, upper_overrides=upper_ov)

        room = ll.RoomData(
            room_id=0x10,
            name="Normal Room",
            tag1=0x00,
            tag2=0x00,
            bg2_mode=0,
            collision_mode=0,
            layout=0,
            sprites=(
                ll.SpriteEntry(index=0, sprite_id=0x66, name="WallCannon", x=10, y=1, subtype=0, layer=0),
                ll.SpriteEntry(index=1, sprite_id=0x99, name="Penguin", x=10, y=10, subtype=0, layer=0),
            ),
            doors=(),
        )
        res = ll.lint_room(room, cm, hitbox_table=bytes(256))
        self.assertTrue(res.clean, f"Unexpected findings in 1-layer room: {res.findings}")

    def test_layer1_sprite_in_colmapb_wall_while_colmapa_floor_flagged(self) -> None:
        lower_ov = {(20 + dx, 20 + dy): 0x01 for dy in (0, 1) for dx in (0, 1)}
        cm = _make_colmaps(0x20, upper_fill=0x00, lower_fill=0x00, lower_overrides=lower_ov)

        room = ll.RoomData(
            room_id=0x20,
            name="Wrong Layer 1",
            tag1=0x00,
            tag2=0x00,
            bg2_mode=0,
            collision_mode=0,
            layout=0,
            sprites=(
                ll.SpriteEntry(index=0, sprite_id=0x4F, name="Tentacle", x=10, y=10, subtype=0, layer=1),
            ),
            doors=(),
        )
        res = ll.lint_room(room, cm, hitbox_table=bytes(256))
        self.assertFalse(res.clean)
        self.assertEqual(res.findings[0].rule, "sprite_layer_mismatch")
        self.assertEqual(res.findings[0].sprite_index, 0)

    def test_kill_tag_ignores_non_enemy_sprites_via_hitbox_bit6(self) -> None:
        # Single-layer room (Link reachable layer {0} only); sprite on layer 1 has bit 6 ($40) set
        cm = _make_colmaps(0x30, upper_fill=0x00, lower_fill=0x00)
        hitbox = bytearray(256)
        hitbox[0xA3] = 0x5D  # bit 6 set -> ignored by CheckIfScreenIsClear

        room = ll.RoomData(
            room_id=0x30,
            name="Minecart Kill Room",
            tag1=0x0A,
            tag2=0x00,
            bg2_mode=0,
            collision_mode=0,
            layout=0,
            sprites=(
                ll.SpriteEntry(index=0, sprite_id=0xA3, name="Minecart", x=10, y=10, subtype=0, layer=1),
                ll.SpriteEntry(index=1, sprite_id=0xD5, name="IceBlock", x=12, y=10, subtype=0, layer=1),
            ),
            doors=(),
        )
        res = ll.lint_room(room, cm, hitbox_table=bytes(hitbox))
        kt_hits = [f for f in res.findings if f.rule == "kill_tag_layer_mismatch"]
        self.assertEqual(kt_hits, [])

    def test_layer1_sprite_in_single_layer_room_flagged(self) -> None:
        cm = _make_colmaps(0x31, upper_fill=0x00, lower_fill=0x00)
        room = ll.RoomData(
            room_id=0x31,
            name="Stranded Layer 1",
            tag1=0x00,
            tag2=0x00,
            bg2_mode=0,
            collision_mode=0,
            layout=0,
            sprites=(
                ll.SpriteEntry(index=0, sprite_id=0x99, name="Penguin", x=10, y=10, subtype=0, layer=1),
            ),
            doors=(),
        )
        res = ll.lint_room(room, cm, hitbox_table=bytes(256))
        self.assertFalse(res.clean)
        self.assertEqual(res.findings[0].rule, "sprite_layer_mismatch")
        self.assertEqual(res.findings[0].sprite_index, 0)


@unittest.skipUnless(
    ll.DEFAULT_Z3ED.exists() and BAD_CD_BACKUP.exists() and GOOD_CD_BACKUP.exists(),
    "z3ed binary or $CD backup fixture ROMs not present",
)
class TestRealCDFixture(unittest.TestCase):
    """Ground-truth fixture checks on copies of the 2026-12-01 D5 $CD ROMs."""

    def test_cd_bad_rom_flags_0_2_3_5_and_good_rom_is_clean(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos_t5_fixture_") as tmp:
            tmp_dir = Path(tmp)
            bad_copy = tmp_dir / "bad_1d8b7543.sfc"
            good_copy = tmp_dir / "good_6e712858.sfc"
            shutil.copy2(BAD_CD_BACKUP, bad_copy)
            shutil.copy2(GOOD_CD_BACKUP, good_copy)

            bad_res = ll.lint_rom_rooms(bad_copy, [0xCD])[0]
            self.assertFalse(bad_res.clean)

            sp_indices = sorted(
                f.sprite_index
                for f in bad_res.findings
                if f.rule == "sprite_layer_mismatch" and f.sprite_index is not None
            )
            self.assertEqual(sp_indices, [0, 2, 3, 5])

            kt_hits = [f for f in bad_res.findings if f.rule == "kill_tag_layer_mismatch"]
            self.assertEqual(len(kt_hits), 1)
            self.assertEqual(kt_hits[0].tag_id, "0x08")
            self.assertEqual(kt_hits[0].affected_sprite_indices, (0, 2, 3, 5))

            good_res = ll.lint_rom_rooms(good_copy, [0xCD])[0]
            self.assertTrue(
                good_res.clean,
                f"Expected good ROM 6e712858 to be clean on $CD, got: {good_res.findings}",
            )


if __name__ == "__main__":
    unittest.main()
