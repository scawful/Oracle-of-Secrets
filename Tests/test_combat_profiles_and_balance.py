"""Static contracts for the shipped combat profiles and early-game balance.

Neither half needs an emulator or a ROM. The profile half runs every
Scripts/QA/combat_profiles/*.json through combat_lab.validate_profile and then
re-checks the fields the loader accepts loosely (empty phases, out-of-range
IDs, actions that no role can ever reach). The balance half pins the
!ENABLE_EARLY_GAME_BALANCE prize-pack and bump-class override rows in
Core/early_game_balance.asm so a dropped line is a test failure, not a
playtest discovery.
"""

import json
from pathlib import Path
import re
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "Scripts" / "QA"))
import combat_lab  # noqa: E402

PROFILE_DIR = REPO_ROOT / "Scripts" / "QA" / "combat_profiles"
BALANCE_ASM = REPO_ROOT / "Core" / "early_game_balance.asm"

# Expected sprite id -> override byte, from the header comments in
# Core/early_game_balance.asm. Both tables are indexed by sprite id.
PRIZE_PACK_OVERRIDES = {
    0x05: 0x01,  # Helmet Chuchu (D1/D2): pack 0 -> 1
    0x1D: 0x01,  # Darknut (S2/D2/D3/D7): pack 2 -> 1
    0x86: 0x86,  # Deku Baba (D1/D2/OW): pack 0 -> 6, keeps $80 !Interaction
    0xB4: 0x86,  # Night Poe (D5/OW): pack 2 -> 6, keeps $80 ghost flag
}
BUMP_CLASS_OVERRIDES = {
    0x9B: 0x03,  # Wizzrobe (D1)
    0x20: 0x04,  # Sluggula (D1)
    0x23: 0x01,  # Red Bari (D1/D2)
    0x58: 0x01,  # Crab (Loom Beach)
    0x99: 0x03,  # Pengator (D5)
    0x9D: 0x03,  # VRat (D5)
    0xA1: 0x05,  # Freezor (D5)
    0xC7: 0x05,  # FuzzyStack (D4/D7/Fort)
    0xC9: 0x03,  # Tektite/Firebat
    0x18: 0x01,  # Mini-Moldorm (D1/D2)
}
PRIZE_TABLE = "$0DB632"
BUMP_TABLE = "$0DB266"

ROW = re.compile(
    r"^org\s+\$(?P<table>[0-9A-F]{6})\+\$(?P<index>[0-9A-F]{2})\s*:\s*db\s+\$(?P<value>[0-9A-F]{2})",
    re.IGNORECASE,
)


def override_rows(table: str) -> dict[int, int]:
    """Return {sprite id: byte} for every `org <table>+$II : db $VV` row."""
    want = table.lstrip("$").upper()
    rows: dict[int, int] = {}
    for line in BALANCE_ASM.read_text().splitlines():
        match = ROW.match(line.strip())
        if match and match.group("table").upper() == want:
            index = int(match.group("index"), 16)
            if index in rows:
                raise AssertionError(f"duplicate {table} row for sprite ${index:02X}")
            rows[index] = int(match.group("value"), 16)
    return rows


class ProfileFileTests(unittest.TestCase):
    """Every shipped profile must load and hold ROM-plausible values."""

    def setUp(self):
        self.paths = sorted(PROFILE_DIR.glob("*.json"))

    def test_profile_dir_is_not_empty(self):
        self.assertTrue(self.paths, f"no profiles under {PROFILE_DIR}")

    def test_files_are_valid_json_and_pass_the_loader(self):
        for path in self.paths:
            with self.subTest(profile=path.name):
                raw = json.loads(path.read_text())  # raises on malformed JSON
                self.assertEqual(raw.get("schema"), combat_lab.SCHEMA_PROFILE)
                profile = combat_lab.validate_profile(raw)
                self.assertEqual(profile["id"], path.stem,
                                 "profile.id must match the file name")

    def test_room_and_sprite_ids_are_in_range(self):
        for path in self.paths:
            with self.subTest(profile=path.name):
                profile = combat_lab.load_profile(str(path))
                self.assertTrue(0 <= profile["room"] <= 0x1FF,
                                f"room ${profile['room']:03X} outside $000-$1FF")
                self.assertTrue(0 <= profile["sprite"] <= 0xFF,
                                f"sprite ${profile['sprite']:02X} outside $00-$FF")
                for addr_key in ("addr", "mask"):
                    self.assertIsInstance(profile["win"][addr_key], int)
                self.assertTrue(0 < profile["win"]["mask"] <= 0xFF,
                                "win.mask must be a single-byte bit mask")
                self.assertTrue(0x7E0000 <= profile["win"]["addr"] <= 0x7FFFFF,
                                "win.addr must be a WRAM/SRAM-mirror address")

    def test_phases_actions_and_hp_are_populated(self):
        for path in self.paths:
            with self.subTest(profile=path.name):
                profile = combat_lab.load_profile(str(path))
                self.assertTrue(profile["actions"], "actions must not be empty")
                self.assertTrue(profile["required_phases"],
                                "required_phases must not be empty")
                self.assertTrue(all(name for name in profile["required_phases"]),
                                "a required phase name must not be empty")
                self.assertEqual(len(set(profile["required_phases"])),
                                 len(profile["required_phases"]),
                                 "required_phases must not repeat")
                self.assertGreater(profile["hp"]["body"], 0, "hp.body must be positive")
                if profile["parts"]:
                    self.assertGreater(profile["hp"]["part"], 0,
                                       "a profile with parts needs a positive hp.part")
                else:
                    self.assertEqual(profile["hp"]["part"], 0,
                                     "hp.part must be 0 when there are no parts")

    def test_action_ids_and_vulnerable_actions_are_bytes(self):
        for path in self.paths:
            with self.subTest(profile=path.name):
                profile = combat_lab.load_profile(str(path))
                for action in profile["actions"]:
                    self.assertTrue(0 <= action <= 0xFF,
                                    f"action id {action} is not a byte")
                for action in profile["vulnerable"]:
                    self.assertIn(action, profile["actions"],
                                  "vulnerable names an action with no label")
                for subtypes in profile["roles"].values():
                    for subtype in subtypes:
                        self.assertTrue(0 <= subtype <= 0xFF,
                                        f"subtype {subtype} is not a byte")

    def test_phase_name_resolves_every_labelled_action(self):
        for path in self.paths:
            with self.subTest(profile=path.name):
                profile = combat_lab.load_profile(str(path))
                subtype = sorted(profile["roles"]["body"])[0]
                for action, name in profile["actions"].items():
                    body = {"slot": 0, "type": profile["sprite"], "subtype": subtype,
                            "state": 9, "action": action, "hp": profile["hp"]["body"],
                            "timer": 0, "x": 0, "y": 0}
                    observation = {"boss": [body], "others": []}
                    self.assertEqual(combat_lab.phase_name(observation, profile), name)

    def test_expected_boss_profiles_are_shipped(self):
        ids = {profile["id"] for profile in combat_lab.list_profiles()}
        for expected in ("d1_manhandla", "d4_pressure_warden",
                         "d5_twinrova", "d6_king_dodongo"):
            self.assertIn(expected, ids)


class EarlyGameBalanceTests(unittest.TestCase):
    """Pin the !ENABLE_EARLY_GAME_BALANCE table overrides."""

    def test_file_is_flag_gated(self):
        text = BALANCE_ASM.read_text()
        self.assertIn("!ENABLE_EARLY_GAME_BALANCE", text)
        self.assertIn("pushpc", text)
        self.assertIn("pullpc", text)

    def test_prize_pack_overrides(self):
        rows = override_rows(PRIZE_TABLE)
        self.assertEqual(rows, PRIZE_PACK_OVERRIDES)

    def test_prize_pack_high_nibble_flags_are_kept(self):
        rows = override_rows(PRIZE_TABLE)
        # Deku Baba and Night Poe carry $80 flags that the pack change must keep.
        self.assertEqual(rows[0x86] & 0x80, 0x80, "Deku Baba lost its $80 flag")
        self.assertEqual(rows[0xB4] & 0x80, 0x80, "Night Poe lost its $80 flag")
        for sprite, value in rows.items():
            self.assertTrue(0 <= value & 0x0F <= 0x0F)
            with self.subTest(sprite=f"${sprite:02X}"):
                self.assertNotEqual(value & 0x0F, 0x00,
                                    "an override must not reset the pack to 0")

    def test_bump_class_overrides(self):
        rows = override_rows(BUMP_TABLE)
        self.assertEqual(rows, BUMP_CLASS_OVERRIDES)

    def test_bump_classes_only_soften(self):
        # Every row in the header is a reduction, and all are $0x (high bits clear).
        for sprite, value in override_rows(BUMP_TABLE).items():
            with self.subTest(sprite=f"${sprite:02X}"):
                self.assertEqual(value & 0xF0, 0x00, "bump high nibble must stay $0x")
                self.assertTrue(1 <= value <= 5,
                                f"class ${value:02X} is not a softened class 1-5")

    def test_red_potion_and_hp_override_table_survive(self):
        text = BALANCE_ASM.read_text()
        self.assertIn("org $1EF183 : LDA.b #100", text)
        self.assertIn("EnemyBalance_HPOverrides:", text)
        self.assertIn("db $91, 0 : dw $0033 : db 24", text)


if __name__ == "__main__":
    unittest.main()
