"""Contracts for the boss combat lab that need no emulator."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts" / "QA"))
import combat_lab  # noqa: E402


def profile(**overrides):
    raw = {
        "schema": combat_lab.SCHEMA_PROFILE, "id": "t", "title": "Test boss",
        "room": "0x05A", "sprite": "0x88",
        "roles": {"body": [0], "part": [1, 2], "projectile": [10]},
        "actions": {"1": "patrol", "6": "rush", "7": "open"},
        "vulnerable": [7], "required_phases": ["patrol", "rush", "open"],
        "require_projectiles": True, "hp": {"body": 8, "part": 2}, "parts": 2,
        "win": {"addr": "0x7EF37A", "mask": "0x02"},
        "entry": {"button": "UP"}, "reward_sprites": ["0xEA"],
    }
    raw.update(overrides)
    return combat_lab.validate_profile(raw)


def boss(subtype, *, slot, action=1, hp=2, state=9, x=500, y=500):
    return {"slot": slot, "type": 0x88, "subtype": subtype, "state": state,
            "action": action, "hp": hp, "timer": 0, "x": x, "y": y}


def obs(boss_list, *, hp=24, x=500, y=560, won=False, room=0x5A, others=()):
    return {"hp": hp, "max_hp": 24, "module": 7, "sub": 0, "room": room, "x": x, "y": y,
            "face": 0, "won": won, "boss": list(boss_list), "others": list(others)}


class ProfileTests(unittest.TestCase):
    def test_shipped_profiles_validate(self):
        names = [p["id"] for p in combat_lab.list_profiles()]
        self.assertIn("d1_manhandla", names)

    def test_rejects_shared_subtype_and_unknown_phase(self):
        with self.assertRaises(ValueError):
            profile(roles={"body": [0], "part": [0]})
        with self.assertRaises(ValueError):
            profile(required_phases=["teleport"])
        with self.assertRaises(ValueError):
            profile(entry={"button": "A"})

    def test_out_dir_must_leave_the_repo(self):
        with self.assertRaises(ValueError):
            combat_lab.assert_outside_repo(combat_lab.REPO_ROOT / "Roms" / "x")


class ScoreTests(unittest.TestCase):
    def setUp(self):
        self.p = profile()

    def test_terminal_scores(self):
        self.assertEqual(combat_lab.evaluate(obs([], won=True), self.p), combat_lab.WIN)
        self.assertEqual(combat_lab.evaluate(obs([boss(0, slot=0)], hp=0), self.p), combat_lab.DEAD)
        self.assertEqual(combat_lab.evaluate(obs([boss(0, slot=0)], room=0x6A), self.p), combat_lab.LEFT_ROOM)

    def test_damage_taken_scores_worse(self):
        fight = [boss(0, slot=0, hp=8), boss(1, slot=1, x=500, y=540)]
        self.assertGreater(combat_lab.evaluate(obs(fight, hp=24), self.p),
                           combat_lab.evaluate(obs(fight, hp=20), self.p))

    def test_guarded_body_is_avoided_but_open_body_is_approached(self):
        near, far = dict(x=500, y=500), dict(x=500, y=600)
        guarded = [boss(0, slot=0, action=1, hp=8, x=500, y=500)]
        self.assertGreater(combat_lab.evaluate(obs(guarded, **far), self.p),
                           combat_lab.evaluate(obs(guarded, **near), self.p))
        opened = [boss(0, slot=0, action=7, hp=8, x=500, y=500)]
        self.assertGreater(combat_lab.evaluate(obs(opened, x=500, y=484), self.p),
                           combat_lab.evaluate(obs(opened, **far), self.p))

    def test_reward_pulls_link_after_defeat(self):
        heart = {"slot": 3, "type": 0xEA, "subtype": 0, "state": 9, "x": 500, "y": 500}
        self.assertGreater(combat_lab.evaluate(obs([], x=500, y=490, others=[heart]), self.p),
                           combat_lab.evaluate(obs([], x=500, y=300, others=[heart]), self.p))


class TrackerTests(unittest.TestCase):
    def test_phase_coverage_damage_and_events(self):
        p = profile()
        t = combat_lab.Tracker(p)
        t.update(obs([boss(0, slot=0, hp=8), boss(1, slot=1), boss(2, slot=2)]), 0)
        t.update(obs([boss(0, slot=0, hp=8), boss(1, slot=1), boss(10, slot=5)], hp=20), 12)
        t.update(obs([boss(0, slot=0, action=7, hp=6)], hp=20), 12)
        summary = t.summary()
        self.assertEqual(summary["phase_order"], ["patrol", "open"])
        self.assertEqual(summary["damage_taken"], 4)
        self.assertEqual(summary["phases"]["patrol"]["damage_taken"], 4)
        self.assertEqual(summary["parts_killed"], 2)
        self.assertEqual(summary["hits_landed"], 1)
        self.assertEqual(summary["projectile_spawns"], 1)
        # The fight never charged: coverage must say so.
        self.assertEqual(summary["missing_required"], ["rush"])

    def test_missing_projectiles_are_reported(self):
        p = profile(required_phases=[])
        t = combat_lab.Tracker(p)
        t.update(obs([boss(0, slot=0)]), 0)
        self.assertEqual(t.missing(), ["projectiles"])

    def test_defeat_counts_final_hit(self):
        p = profile()
        t = combat_lab.Tracker(p)
        t.update(obs([boss(0, slot=0, action=7, hp=2)]), 0)
        t.update(obs([]), 10)
        self.assertEqual(t.hits_landed, 1)
        self.assertEqual(t.last_phase, "defeated")


class OutputTests(unittest.TestCase):
    def test_ffmpeg_command_scales_without_smoothing(self):
        if not combat_lab.shutil.which("ffmpeg"):
            self.skipTest("ffmpeg not installed")
        cmd = combat_lab.ffmpeg_command(Path("/tmp/x.mp4"), scale=3)
        self.assertIn("256x224", cmd)
        self.assertIn("scale=768:672:flags=neighbor", cmd)

    def test_batch_table_flags_missing_phases(self):
        table = combat_lab.format_batch([
            {"hearts": 3, "delay": 0, "outcome": "cleared", "fight_seconds": 30.0, "damage_taken": 20,
             "hits_landed": 4, "missing_required": [], "sprite_overflow_frames": 0},
            {"hearts": 5, "delay": 17, "outcome": "cleared", "fight_seconds": 21.0, "damage_taken": 8,
             "hits_landed": 4, "missing_required": ["rush"], "sprite_overflow_frames": 0},
        ])
        self.assertIn("| 5 | 17 | cleared | 21.0 | 8 | 4 | rush | 0 |", table)
        self.assertIn("Cleared 2/2", table)


if __name__ == "__main__":
    unittest.main()
