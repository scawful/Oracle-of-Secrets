"""Offline tests for the scene director pathfinder and scene loader (no emulator)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "Scripts" / "Agents"))

from scene_director import pathfind, promo  # noqa: E402
from scene_director.pathfind import Grid, NeedsRoomChangeError, NoPathError, find_path  # noqa: E402
from scene_director.scenefile import Expr, SceneError, load_scene, parse_scene  # noqa: E402


def room(*lines, width=24, height=20):
    """A walled box; `lines` maps row -> text overlay placed from column 0."""
    rows = ["#" * width] + ["#" + "." * (width - 2) + "#" for _ in range(height - 2)] + ["#" * width]
    for row, text in lines:
        rows[row] = text.ljust(width, "#")[:width]
    return rows


def assert_walkable(test, grid, points, **fits):
    test.assertGreaterEqual(len(points), 1)
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        test.assertTrue(x0 == x1 or y0 == y1, f"diagonal leg {(x0, y0)} -> {(x1, y1)}")
        steps = max(abs(x1 - x0), abs(y1 - y0))
        for i in range(steps + 1):
            x = x0 + (x1 - x0) * i // max(steps, 1)
            y = y0 + (y1 - y0) * i // max(steps, 1)
            test.assertTrue(grid.link_fits(x, y, **fits), f"Link at {(x, y)} overlaps a blocked cell")


class Geometry(unittest.TestCase):
    def test_index_matches_tiledetect_formula(self):
        for x, y in ((0, 0), (7, 7), (8, 8), (255, 300), (511, 511)):
            portal_formula = ((y & 0x1F8) << 3) + ((x & 0x1FF) >> 3)  # Tests/native/portal_placement.py
            self.assertEqual(pathfind.cell_index(x, y), portal_formula)

    def test_body_and_feet(self):
        # Link at (16, 24): body X 16..31, Y 32..47 -> cols 2-3, rows 4-5; feet (24, 44) -> (3, 5).
        self.assertEqual(pathfind.link_cells(16, 24), [(2, 4), (3, 4), (2, 5), (3, 5)])
        self.assertEqual(pathfind.feet_cell(16, 24), (3, 5))
        self.assertEqual(pathfind.node_to_link(2, 4), (16, 24))

    def test_layer_address(self):
        self.assertEqual(pathfind.colmap_address(0), 0x7F2000)
        self.assertEqual(pathfind.colmap_address(1), 0x7F3000)

    def test_classify(self):
        self.assertEqual(pathfind.classify(0x00), "floor")
        self.assertEqual(pathfind.classify(0x01), "solid")
        self.assertEqual(pathfind.classify(0x20), "hazard")
        self.assertEqual(pathfind.classify(0xB4), "hazard")
        self.assertEqual(pathfind.classify(0x64), "hazard")  # Oracle Minish portal tile
        self.assertEqual(pathfind.classify(0x80), "door")
        self.assertEqual(pathfind.classify(0x1D), "stairs")


class Walls(unittest.TestCase):
    def test_open_room_straight_line(self):
        grid = Grid.from_rows(room())
        points = find_path(grid, (16, 24), (120, 24))
        self.assertEqual(points, [(16, 24), (120, 24)])

    def test_wall_forces_detour(self):
        # Vertical wall at column 10 from row 1 to row 14; open below.
        rows = room()
        for r in range(1, 15):
            rows[r] = rows[r][:10] + "#" + rows[r][11:]
        grid = Grid.from_rows(rows)
        points = find_path(grid, (16, 24), (120, 24))
        assert_walkable(self, grid, points)
        self.assertEqual(points[-1], (120, 24))
        self.assertGreaterEqual(max(y for _, y in points), 8 * 15 - 8, "path must go under the wall")

    def test_target_inside_wall(self):
        grid = Grid.from_rows(room())
        with self.assertRaisesRegex(NoPathError, "blocked"):
            find_path(grid, (16, 24), (0, 0))


class Doorway(unittest.TestCase):
    def wall_with_gap(self, gap_rows):
        rows = room()
        for r in range(1, 19):
            if r not in gap_rows:
                rows[r] = rows[r][:12] + "#" + rows[r][13:]
        return Grid.from_rows(rows)

    def test_two_cell_gap_fits_link(self):
        grid = self.wall_with_gap({9, 10})
        points = find_path(grid, (16, 24), (150, 120))
        assert_walkable(self, grid, points)
        crossing = [p for a, p in zip(points, points[1:]) if a[0] < 96 <= p[0]]
        self.assertTrue(crossing)
        self.assertEqual(crossing[0][1], 8 * 9 - 8, "Link crosses the wall aligned to the gap")

    def test_one_cell_gap_is_too_narrow(self):
        grid = self.wall_with_gap({9})
        with self.assertRaisesRegex(NoPathError, "no in-room path"):
            find_path(grid, (16, 24), (150, 120))

    def test_door_tile_needs_room_change(self):
        rows = room()
        for r in range(1, 19):
            rows[r] = rows[r][:12] + ("D" if r in (9, 10) else "#") + rows[r][13:]
        grid = Grid.from_rows(rows)
        with self.assertRaises(NeedsRoomChangeError) as caught:
            find_path(grid, (16, 24), (150, 120))
        self.assertIn("(12, 9, '80')", str(caught.exception))
        allowed = Grid.from_rows(rows, allow_doors=True)
        assert_walkable(self, allowed, find_path(allowed, (16, 24), (150, 120)))


class Pit(unittest.TestCase):
    def test_path_avoids_pit(self):
        rows = room()
        for r in range(4, 12):
            rows[r] = rows[r][:6] + "oooooooo" + rows[r][14:]
        grid = Grid.from_rows(rows)
        points = find_path(grid, (8, 56), (150, 56))
        assert_walkable(self, grid, points)
        for x, y in points:
            for cell in pathfind.link_cells(x, y):
                self.assertNotEqual(grid.kind(*cell), "hazard")

    def test_pit_across_room_has_no_path(self):
        rows = room()
        for r in range(1, 19):
            rows[r] = rows[r][:10] + "oo" + rows[r][12:]
        grid = Grid.from_rows(rows)
        with self.assertRaisesRegex(NoPathError, "no in-room path"):
            find_path(grid, (16, 24), (150, 24))

    def test_feet_never_on_pit_even_at_edge(self):
        rows = room()
        rows[6] = rows[6][:5] + "o" + rows[6][6:]
        grid = Grid.from_rows(rows, allow_hazard_edge=True)
        # Body overlaps the pit at (5, 6) but feet (cell (5, 6)) would be on it: refused.
        self.assertFalse(grid.link_fits(32, 32))
        # Body corner on the pit, feet beside it: allowed only with allow_hazard_edge.
        self.assertTrue(grid.link_fits(40, 32))
        self.assertFalse(Grid.from_rows(rows).link_fits(40, 32))

    def test_blocked_cells_option(self):
        grid = Grid.from_rows(room(), blocked={(c, r) for c in range(10, 12) for r in range(1, 19)})
        with self.assertRaises(NoPathError):
            find_path(grid, (16, 24), (150, 24))

    def test_clearance_keeps_link_in_the_middle_of_a_pit_walkway(self):
        rows = ["o" * 6 + "...." + "o" * 54] * 64
        self.assertTrue(Grid.from_rows(rows).link_fits(48, 24))

        grid = Grid.from_rows(rows, clearance_px=2)
        self.assertFalse(grid.link_fits(48, 24))
        self.assertFalse(grid.link_fits(64, 24))
        path = find_path(grid, (56, 24), (56, 152))
        self.assertEqual(path, [(56, 24), (56, 152)])
        assert_walkable(self, grid, path)


class Expressions(unittest.TestCase):
    def test_evaluate(self):
        ram = {0x7E0010: 7, 0x7E0011: 0, 0x7EF36D: 0x18, 0x7EF36E: 0x00}
        read = lambda a, n: int.from_bytes(bytes(ram.get(a + i, 0) for i in range(n)), "little")  # noqa: E731
        names = {"room": 0x104, "lx": 100, "ly": 50}
        self.assertTrue(Expr("u8(0x7E0010) == 7 and room == 0x104").evaluate(read, names))
        self.assertTrue(Expr("u16(0x7EF36D) == 0x18").evaluate(read, names))
        self.assertTrue(Expr("90 <= lx <= 110 and not ly > 60").evaluate(read, names))
        self.assertFalse(Expr("u8(0x7E0011) & 1").evaluate(read, names))

    def test_rejects_unsafe(self):
        for text in ("__import__('os')", "open('x')", "room.real", "[1]", "'a' == 'a'", "foo == 1",
                     "u8(1, 2)", "lambda: 1"):
            with self.assertRaises(SceneError, msg=text):
                Expr(text)


class SceneFiles(unittest.TestCase):
    def scene(self, steps):
        return {"scene": "t", "steps": steps}

    def test_valid_scene(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.json"
            path.write_text(json.dumps(self.scene([
                {"load": {"srm": "seed.srm", "fixtures": ["f.json"]}},
                {"walk_to": {"x": 120, "y": 200, "clearance_px": 2}},
                {"face": "up"},
                {"press": {"button": ["A", "Up"], "frames": 3}},
                {"wait_until": {"expr": "submodule == 0", "max_frames": 60}},
                {"check": {"expr": "room == 0x104", "label": "house"}},
                {"hold": {"frames": 30}},
            ])))
            scene = load_scene(path)
        self.assertEqual([s.kind for s in scene.steps],
                         ["load", "walk_to", "face", "press", "wait_until", "check", "hold"])
        self.assertEqual(scene.load.args["srm"], (Path(tmp) / "seed.srm").resolve())
        self.assertEqual(scene.steps[1].args["clearance_px"], 2)
        self.assertEqual(scene.steps[3].args["button"], "A,Up")
        self.assertFalse(scene.uses_record())

    def test_errors_name_the_step(self):
        bad = [
            ([{"walk_to": {"x": 1, "y": 1}}, {"load": {"srm": "a"}}], "step 1: load must be the first"),
            ([{"jump": {}}], "unknown kind"),
            ([{"press": {"button": "Z"}}], "step 0 press"),
            ([{"walk_to": {"x": 1}}], "walk_to.y"),
            ([{"walk_to": {"x": 1, "y": 1, "clearance_px": -1}}], "walk_to.clearance_px"),
            ([{"wait_until": {"expr": "room == 1"}}], "max_frames"),
            ([{"load": {"srm": "a", "state": "b"}}], "exactly one"),
            ([{"record": "pause"}], "start' or 'stop"),
        ]
        for steps, message in bad:
            with self.assertRaisesRegex(SceneError, message):
                parse_scene(self.scene(steps), Path("/tmp/x.json"))

    def test_record_needs_a_rom_not_a_stub(self):
        from scene_director import runner
        scene = parse_scene(self.scene([{"load": {"srm": "a"}}, {"record": "start"}]), Path("/tmp/x.json"))
        self.assertTrue(scene.uses_record())
        with self.assertRaisesRegex(RuntimeError, "ROM not found"):
            runner.run_scene(scene, Path("/nonexistent.sfc"))

    def test_entrance_equip_poke(self):
        scene = parse_scene(self.scene([
            {"load": {"srm": "a", "entrance": "0x2A"}},
            {"equip": "0x1C"},
            {"poke": {"writes": [{"addr": "0x7E0DD0", "type": "u8", "value": 0, "count": 16},
                                 {"addr": "0x7E010E", "type": "u16", "value": "0x2A"}]}},
        ]), Path("/tmp/x.json"))
        self.assertEqual(scene.load.args["entrance"], 0x2A)
        self.assertEqual(scene.steps[1].args, {"item": 0x1C})
        writes = scene.steps[2].args["writes"]
        self.assertEqual(len(writes), 17)
        self.assertEqual(writes[0], (0x7E0DD0, "u8", 0))
        self.assertEqual(writes[15], (0x7E0DDF, "u8", 0))
        self.assertEqual(writes[16], (0x7E010E, "u16", 0x2A))

    def test_watch_expressions(self):
        data = self.scene([{"load": {"srm": "a"}}])
        data["watch"] = {"chu_x": "u8(0x7E0C04 + u8(0x7E07F1) - 1) | u8(0x7E0C18 + u8(0x7E07F1) - 1) << 8"}
        scene = parse_scene(data, Path("/tmp/x.json"))
        mem = {0x7E07F1: 1, 0x7E0C04: 0x10, 0x7E0C18: 0x01}
        read = lambda addr, size: mem.get(addr, 0)  # noqa: E731
        self.assertEqual(scene.watch["chu_x"].evaluate(read, {}), 0x110)
        data["watch"] = {"bad": "open('x')"}
        with self.assertRaisesRegex(SceneError, "watch bad"):
            parse_scene(data, Path("/tmp/x.json"))

    def test_poke_errors(self):
        bad = [
            ([{"poke": {"writes": [{"addr": "0x700000", "type": "u8", "value": 0}]}}], "WRAM"),
            ([{"poke": {"writes": [{"addr": "0x7FFFFF", "type": "u8", "value": 0, "count": 2}]}}], "WRAM"),
            ([{"poke": {"writes": []}}], "writes"),
            ([{"equip": "0x00"}], "equip"),
            ([{"load": {"srm": "a", "entrance": "0x200"}}], "entrance"),
        ]
        for steps, message in bad:
            with self.assertRaisesRegex(SceneError, message):
                parse_scene(self.scene(steps), Path("/tmp/x.json"))

    def test_fixture_rejects_count(self):
        from scene_director.scenefile import load_fixture
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "f.json"
            path.write_text(json.dumps({"writes": [{"addr": "0x7EF3AD", "type": "u8", "value": 1, "count": 2}]}))
            with self.assertRaisesRegex(SceneError, "count"):
                load_fixture(path)

    def test_profile_pins_power_on_ram(self):
        from scene_director import runner
        cfg = runner.profile_settings({"Snes": {"RamPowerOnState": "Random", "EnableRandomPowerOnState": True,
                                                "Region": "Ntsc"}}, Path("/tmp/p"))
        self.assertEqual(cfg["Snes"]["RamPowerOnState"], "AllZeros")
        self.assertIs(cfg["Snes"]["EnableRandomPowerOnState"], False)
        self.assertEqual(cfg["Snes"]["Region"], "Ntsc")
        self.assertEqual(cfg["Preferences"]["SaveDataFolder"], "/tmp/p/Saves")
        self.assertEqual(cfg["Oracle"]["PersistentSaveName"], "scene")
        self.assertIs(cfg["Audio"]["EnableAudio"], True)
        self.assertIs(cfg["Audio"]["MuteSoundInBackground"], False)

    def test_record_status_checks(self):
        from scene_director import runner
        avi = Path("/tmp/take.avi")
        good = {"video": {"active": True, "camera": False, "path": "/tmp/take.avi"},
                "audio": {"active": True, "path": "/tmp/take.wav"}}
        runner.check_record_status(good, avi)
        bad = [
            ({"video": {**good["video"], "active": False}}, "video not active"),
            ({"video": {**good["video"], "camera": True}}, "through the camera"),
            ({"video": {**good["video"], "path": "/tmp/other.avi"}}, "video path"),
            ({"audio": {"active": False, "path": "/tmp/take.wav"}}, "WAV not active"),
            ({"audio": {"active": True, "path": "/tmp/take-2.wav"}}, "WAV path"),
            ({"audio": None}, "WAV not active"),
        ]
        for change, message in bad:
            with self.assertRaisesRegex(RuntimeError, message):
                runner.check_record_status({**good, **change}, avi)
        runner.check_record_stopped({"video": {"active": False}, "audio": {"active": False}})
        with self.assertRaisesRegex(RuntimeError, "still active"):
            runner.check_record_stopped({"video": {"active": False}, "audio": {"active": True}})
        log = "[Parsed_volumedetect_0 @ 0x1] mean_volume: -27.1 dB\n[...] max_volume: -9.6 dB\n"
        self.assertEqual(runner.mean_volume(log), -27.1)
        with self.assertRaisesRegex(RuntimeError, "no mean_volume"):
            runner.mean_volume("max_volume: -inf dB")

    def test_boot_aligns_to_fixed_frame(self):
        from types import SimpleNamespace
        from scene_director import runner

        class Fake:
            def __init__(self, start):
                self.emulated, self.frame_count, self.calls = start, None, []
                self.b = SimpleNamespace(get_rom_info=lambda: {"frameCount": str(self.emulated)})

            def advance(self, button, frames):
                self.calls.append((button, frames))
                self.emulated += frames
                self.frame_count = self.emulated

            def snap(self):
                pass

        for start in (5, 8):
            fake = Fake(start)
            runner._align_boot(fake, 60)
            self.assertEqual(fake.frame_count, 60)
            self.assertEqual(set(fake.calls), {("", 1)})
        with self.assertRaisesRegex(RuntimeError, "past the align frame"):
            runner._align_boot(Fake(61), 60)

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            good, bad = Path(tmp) / "good.json", Path(tmp) / "bad.json"
            good.write_text(json.dumps(self.scene([{"load": {"srm": "a"}}, {"hold": {"frames": 1}}])))
            bad.write_text(json.dumps(self.scene([{"hold": {}}])))
            cli = [sys.executable, str(REPO / "Scripts" / "Agents" / "scene.py")]
            self.assertEqual(subprocess.run(cli + ["check", str(good)], capture_output=True).returncode, 0)
            self.assertEqual(subprocess.run(cli + ["check", str(bad)], capture_output=True).returncode, 2)
            rec = subprocess.run(cli + ["run", str(good), "--rom", "/nonexistent.sfc", "--record", "o.mp4"],
                                 capture_output=True, text=True)
            self.assertEqual(rec.returncode, 1)
            self.assertIn("ROM not found", rec.stderr)


class SrmEdit(unittest.TestCase):
    @staticmethod
    def valid_srm(file_no=1):
        from scene_director import srm
        data = bytearray(srm.SRM_SIZE)
        primary, backup = srm.block_offsets(file_no)
        block = bytearray(srm.BLOCK_SIZE)
        block[0x360:0x364] = (999).to_bytes(2, "little") * 2
        block[0x36C], block[0x36D] = 0xA0, 0x50
        block[srm.CHECKSUM:] = ((srm.VALID_SUM - srm.word_sum(block)) & 0xFFFF).to_bytes(2, "little")
        data[primary:primary + srm.BLOCK_SIZE] = block
        data[backup:backup + srm.BLOCK_SIZE] = block
        return bytes(data)

    def test_edit_fixes_checksum_and_backup(self):
        from scene_director import srm
        data = self.valid_srm(1)
        writes = [srm.parse_set("7EF360:u16=87"), srm.parse_set("7EF362:u16=87"), srm.parse_set("0x7EF36C=0x50")]
        out = srm.edit(data, 1, writes)
        self.assertEqual(srm.word_sum(out[:0x500]), 0x5A5A)
        self.assertEqual(out[:0x500], out[0xF00:0x1400])
        self.assertEqual(int.from_bytes(out[0x360:0x362], "little"), 87)
        self.assertEqual(out[0x36C], 0x50)
        changed = {i for i, (a, b) in enumerate(zip(data, out)) if a != b}
        self.assertTrue(changed <= {base + o for base in (0, 0xF00) for o in (0x360, 0x361, 0x362, 0x363, 0x36C, 0x4FE, 0x4FF)})

    def test_edit_refuses_bad_input(self):
        from scene_director import srm
        data = bytearray(self.valid_srm(1))
        with self.assertRaises(srm.SrmError):
            srm.edit(bytes(data), 2, [])  # file 2 is empty: checksum 0
        data[0xF10] ^= 1
        with self.assertRaises(srm.SrmError):
            srm.edit(bytes(data), 1, [])  # backup differs
        for bad in ("7EF4FE:u16=1", "7EEFFF=1", "7EF360=300", "7EF360:u32=1", "nonsense"):
            with self.subTest(bad=bad), self.assertRaises(srm.SrmError):
                srm.edit(self.valid_srm(1), 1, [srm.parse_set(bad)])

    def test_cli_never_overwrites(self):
        cli = [sys.executable, str(REPO / "Scripts" / "Agents" / "scene.py"), "srm"]
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "in.srm", Path(tmp) / "out.srm"
            src.write_bytes(self.valid_srm(1))
            ok = subprocess.run(cli + [str(src), str(dst), "--set", "7EF360:u16=87"], capture_output=True, text=True)
            self.assertEqual(ok.returncode, 0, ok.stderr)
            again = subprocess.run(cli + [str(src), str(dst), "--set", "7EF360:u16=88"], capture_output=True, text=True)
            self.assertEqual(again.returncode, 2)


class ShippedScenes(unittest.TestCase):
    def test_shipped_scenes_validate(self):
        scenes = sorted((REPO / "Scripts" / "Agents" / "scenes").glob("*.json"))
        self.assertGreaterEqual(len(scenes), 1)
        for path in scenes:
            with self.subTest(scene=path.name):
                scene = load_scene(path)
                self.assertEqual(scene.name, path.stem)
                self.assertEqual(scene.steps[0].kind, "load")


def sprite_block(*slots):
    """$0D00..$0E5F block with (slot, type, x, y, hp, state) foes filled in."""
    block = bytearray(promo.SPRITE_LEN)
    for slot, kind, x, y, hp, state in slots:
        block[slot], block[0x20 + slot] = y & 0xFF, y >> 8
        block[0x10 + slot], block[0x30 + slot] = x & 0xFF, x >> 8
        block[0xDD0 - 0xD00 + slot] = state
        block[0xE20 - 0xD00 + slot] = kind
        block[0xE50 - 0xD00 + slot] = hp
    return bytes(block)


class Promo(unittest.TestCase):
    def test_screen_position_and_safe_area(self):
        low = bytearray(0x100)
        low[0x22:0x24] = (0x1180).to_bytes(2, "little")
        low[0x20:0x22] = (0x0890).to_bytes(2, "little")
        low[0xE2:0xE4] = (0x1100).to_bytes(2, "little")
        low[0xE8:0xEA] = (0x0800).to_bytes(2, "little")
        sx, sy = promo.screen_pos(bytes(low))
        self.assertEqual((sx, sy), (0x80, 0x90))
        self.assertTrue(promo.in_safe_area(sx, sy, promo.DEFAULT_SAFE_AREA))
        self.assertFalse(promo.in_safe_area(4, 100, promo.DEFAULT_SAFE_AREA))   # left edge
        self.assertFalse(promo.in_safe_area(100, 20, promo.DEFAULT_SAFE_AREA))  # under the HUD
        self.assertFalse(promo.in_safe_area(0xFFF0, 100, promo.DEFAULT_SAFE_AREA))  # negative x wraps

    def test_parse_foes_skips_inactive_pickups_and_ignored(self):
        block = sprite_block((0, 0x92, 0x1150, 0x1990, 40, 9), (1, 0xD8, 0x1100, 0x1900, 0, 9),
                             (2, 0x41, 0x1000, 0x1900, 4, 0), (3, 0x41, 0x1010, 0x1910, 4, 9))
        kinds = [f.kind for f in promo.parse_foes(block)]
        self.assertEqual(kinds, [0x92, 0x41])
        cfg = promo.PromoConfig(ignore=frozenset({0x41}))
        self.assertEqual([f.kind for f in promo.parse_foes(block, cfg)], [0x92])
        cfg = promo.PromoConfig(only=frozenset({0x41}))
        self.assertEqual([f.slot for f in promo.parse_foes(block, cfg)], [3])

    def test_decide_approach_attack_retreat_sidestep(self):
        plan = promo.FightPlan()
        far = promo.Foe(0, 0x41, 200, 100, 4, 9)
        action, buttons = promo.decide(far, 100, 92, plan)  # Link center (108,108); foe center (208,108)
        self.assertEqual((action, buttons), ("move", ["Right"]))
        diag = promo.Foe(0, 0x41, 200, 160, 4, 9)
        self.assertEqual(promo.decide(diag, 100, 92, plan), ("move", ["Right", "Down"]))
        in_range = promo.Foe(0, 0x41, 120, 100, 4, 9)  # 20 px right, aligned
        self.assertEqual(promo.decide(in_range, 100, 92, plan), ("attack", ["Right"]))
        off_axis = promo.Foe(0, 0x41, 120, 112, 4, 9)  # in range, 12 px low
        self.assertEqual(promo.decide(off_axis, 100, 92, plan), ("move", ["Down"]))
        crowding = promo.Foe(0, 0x41, 104, 100, 4, 9)
        self.assertEqual(promo.decide(crowding, 100, 92, plan), ("retreat", ["Left"]))
        self.assertEqual(promo.decide(far, 100, 92, plan, stuck=plan.stuck_ticks), ("sidestep", ["Down"]))
        self.assertEqual(promo.decide(None, 100, 92, plan), ("idle", []))

    def test_scene_promo_and_new_steps_parse(self):
        scene = parse_scene({"scene": "p", "promo": {"invincible": True, "refill_hp": True, "foe_buffer": 12,
                                                     "max_offscreen_frames": 0, "ignore": ["0xD8"]},
                             "steps": [{"load": {"srm": "a.srm"}}, {"snap": "hero"},
                                       {"walk_path": {"points": [{"x": 10, "y": 20, "face": "up", "hold": 5,
                                                                  "snap": "north"}], "clearance_px": 4}},
                                       {"fight": {"frames": 120, "attack": "B", "until": "foes == 0 or near > 80",
                                                  "only": ["0x92"], "charge": 48}}]}, Path("/tmp/p.json"))
        self.assertTrue(scene.promo.invincible and scene.promo.active)
        self.assertEqual(scene.promo.ignore, frozenset({0xD8}))
        self.assertEqual(scene.steps[2].args["points"][0]["walk"]["clearance_px"], 4)
        self.assertEqual(scene.steps[3].args["only"], frozenset({0x92}))
        for bad in ({"promo": {"safe_area": [0, 0, 300, 10]}}, {"promo": {"bogus": 1}},
                    {"steps": [{"load": {"srm": "a"}}, {"snap": "Bad Name"}]},
                    {"steps": [{"load": {"srm": "a"}}, {"fight": {"frames": 10, "until": "open()"}}]}):
            with self.subTest(bad=bad):
                data = {"scene": "p", "steps": [{"load": {"srm": "a.srm"}}], **bad}
                with self.assertRaises(SceneError):
                    parse_scene(data, Path("/tmp/p.json"))


if __name__ == "__main__":
    unittest.main()
