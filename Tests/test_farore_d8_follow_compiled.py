#!/usr/bin/env python3
"""Compiled 65816 follow/trail/join/plate proof for D8 Farore companion."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))
from _lakesnes_cache import load_lakesnes_lib
from d4_compiled_fight_check import Cpu
from test_farore_d8_follower import (
    FaroreFollowerFixture,
    ROOT,
    _assemble_farore_fixture,
    _pos,
    _setup_d8_room,
    _stage_companion,
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lakesnes", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    checks = []

    with tempfile.TemporaryDirectory(prefix="oos-farore-follow-") as t:
        p = Path(t)
        rom, labels = _assemble_farore_fixture(p)
        lib = load_lakesnes_lib(lakesnes=a.lakesnes, cpu_cls=Cpu)

        # 1. Unseeded catch-up & safety scenarios (dist > 32px -> collision-checked approach)
        scenarios = {
            "right": (0x140, 0x100, 0x102, 0x100),
            "left": (0xC0, 0x100, 0xFE, 0x100),
            "north": (0x100, 0xC0, 0x100, 0xFE),
            "south": (0x100, 0x140, 0x100, 0x102),
            "diagonal": (0x140, 0x140, 0x102, 0x102),
            "catchup-1px": (0x128, 0x100, 0x101, 0x100),
            "near-seed": (0x118, 0x118, 0x100, 0x100),
            "pit": (0x140, 0x100, 0x100, 0x100),
            "wall": (0x140, 0x100, 0x100, 0x100),
            "other-layer": (0x140, 0x100, 0x100, 0x100),
            "link-state": (0x140, 0x100, 0x100, 0x100),
            "blocked-x-y-open": (0x140, 0x140, 0x100, 0x102),
        }
        for name, (lx, ly, ex, ey) in scenarios.items():
            f = FaroreFollowerFixture(lib, rom, labels)
            try:
                _setup_d8_room(f, link_x=lx, link_y=ly)
                _stage_companion(f, x=0x100, y=0x100)
                if name == "pit":
                    f.tile = lambda x, y: 0x20
                if name == "wall":
                    f.tile = lambda x, y: 1
                if name == "blocked-x-y-open":
                    f.tile = lambda x, y: 1 if x >= 0x110 else 0
                if name == "other-layer":
                    f.put(0xEE, 1)
                if name == "link-state":
                    f.put(0x5D, 0x13)
                f.cpu.db = 0x30
                f.call("D8Farore_Follow", long_return=True)
                assert f.cpu.db == 0x30
                assert _pos(f) == (ex, ey), (name, _pos(f), (ex, ey))
                assert (
                    f.get(0x22) | (f.get(0x23) << 8),
                    f.get(0x20) | (f.get(0x21) << 8),
                ) == (lx, ly), "Link moved"
                checks.append(name)
            finally:
                f.close()

        # 2. Regular-follower breadcrumb trail: 90-degree corner follow, immediate stop,
        #    45-frame stuck/layer rejoin, Hold-on-Plate [A] latch & touch-release.
        def follow(fx):
            before = (fx.cpu.sp, fx.cpu.db)
            fx.call("D8Farore_Follow", long_return=True)
            assert (fx.cpu.sp, fx.cpu.db) == before

        f = FaroreFollowerFixture(lib, rom, labels)
        try:
            _setup_d8_room(f, link_x=0x100, link_y=0x1300)
            _stage_companion(f, x=0, y=0, placed=0)
            f.put(0x2F, 6)
            f.cpu.db = 0x30
            f.call("D8Farore_Frame", long_return=True)
            assert _pos(f) == (0x0E8, 0x1300) and f.get(0x0DA6) == 1
            lx, ly = 0x100, 0x1300
            for step in range(18):
                lx += 2
                f.word(0x22, lx)
                f.put(0x1A, (step * 4) & 0xFF)
                follow(f)
            corner_x = lx
            turned = False
            for step in range(22):
                ly -= 2
                f.word(0x20, ly)
                f.put(0x2F, 0)
                f.put(0x1A, (step * 4) & 0xFF)
                follow(f)
                fx_x, fx_y = _pos(f)
                if fx_y == 0x1300:
                    assert fx_x <= corner_x
                else:
                    assert fx_x == corner_x, f"cut corner at {(fx_x, fx_y)}"
                    turned = True
            assert turned
            held = _pos(f)
            follow(f)
            assert _pos(f) == held and f.get(0x0DC6) == 0x03
            checks.append("breadcrumb-trail-corner-and-stop")

            # 45-frame layer mismatch triggers rejoin 24px behind Link on floor 1
            _setup_d8_room(f, link_x=0x100, link_y=0x1340)
            _stage_companion(f, x=0x100, y=0x1300, placed=1, floor=0)
            f.put(0xEE, 1)
            f.put(0x2F, 0)
            for _ in range(44):
                follow(f)
                assert _pos(f) == (0x100, 0x1300) and f.get(0x0F26) == 0
            follow(f)
            assert _pos(f) == (0x100, 0x1358) and f.get(0x0F26) == 1
            checks.append("45f-stuck-layer-rejoin")

            # Hold-on-Plate [A] latch -> $0642 == 1 -> D8Farore_IsHoldingPlate C=1 -> touch-release
            _setup_d8_room(f, link_x=0x108, link_y=0x1310)
            _stage_companion(f, x=0x100, y=0x1300, placed=1, floor=0)
            f.tile = lambda x, y: 0x24
            f.put(0xF6, 0x80)
            follow(f)
            f.put(0xF6, 0x00)
            assert f.get(0x7F5F92) == 1 and f.get(0x0642) == 1, "HoldActive/[A] did not latch"
            f.call("D8Farore_IsHoldingPlate", long_return=True)
            assert f.cpu.c, "IsHoldingPlate C=0"
            f.word(0x22, 0x108)
            f.word(0x20, 0x1308)
            for _ in range(25):
                follow(f)
            assert f.get(0x7F5F92) == 0, "Touch-release did not clear HoldActive"
            checks.append("hold-on-plate-latch-and-touch-release")
        finally:
            f.close()

        # 3. Behind-join facings & thin-wall/door-boundary/footbox checks
        for facing, delta in [(0, (0, 24)), (2, (0, -24)), (4, (24, 0)), (6, (-24, 0))]:
            f = FaroreFollowerFixture(lib, rom, labels)
            try:
                _setup_d8_room(f, link_x=0x100, link_y=0x1300)
                _stage_companion(f, x=0, y=0, placed=0)
                f.put(0x2F, facing)
                f.cpu.db = 0x30
                f.call("D8Farore_Frame", long_return=True)
                assert _pos(f) == (0x100 + delta[0], 0x1300 + delta[1]) and f.get(0x0DB6) == 1
                checks.append("behind-join-facing-" + str(facing))
            finally:
                f.close()

        for scenario in ("thin-wall-disconnected", "door-boundary", "footbox-middle-cell", "footbox-room-wrap"):
            f = FaroreFollowerFixture(lib, rom, labels)
            try:
                _setup_d8_room(f, link_x=0x100, link_y=0x1380)
                _stage_companion(f, x=0, y=0, placed=0)
                f.put(0x2F, 0)
                f.cpu.db = 0x30
                if scenario == "thin-wall-disconnected":
                    f.tile = lambda x, y: 1 if 0x1390 <= y < 0x1398 else 0
                if scenario == "door-boundary":
                    f.tile = lambda x, y: 0x8E if 0x1380 <= y < 0x1398 else 0
                if scenario.startswith("footbox-"):
                    f.word(8, 0x101 if scenario == "footbox-middle-cell" else 0x100)
                    f.word(10, 0x1300 if scenario == "footbox-middle-cell" else 0x13ED)
                    if scenario == "footbox-middle-cell":
                        f.tile = lambda x, y: 1 if 0x108 <= x < 0x110 else 0
                    f.call("D8Farore_CheckFootprintLong", long_return=True)
                    assert f.cpu.c, scenario
                else:
                    # Only check straight-behind blocked; side fallback may still place if sides are open.
                    if scenario == "door-boundary":
                        f.tile = lambda x, y: 0x8E
                    else:
                        f.tile = lambda x, y: 1 if (0x1390 <= y < 0x1398 or x < 0x100 or x >= 0x110) else 0
                    f.call("D8Farore_Frame", long_return=True)
                    assert f.get(0x0DB6) == 0, scenario
                    f.tile = lambda x, y: 0
                    f.call("D8Farore_Frame", long_return=True)
                    assert f.get(0x0DB6) == 1 and _pos(f) == (0x100, 0x1398), "pending connection never recovered"
                checks.append(scenario)
            finally:
                f.close()

        size = labels["D8Farore_FollowEnd"] - labels["D8Farore_FollowStart"]

    result = {
        "status": "PASS",
        "follow_bank6a_bytes": size,
        "checks": checks,
        "scope": "compiled 65816 regular-follower trail, catch-up, join, and plate suite",
    }
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
