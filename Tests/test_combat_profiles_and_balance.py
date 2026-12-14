"""Static contracts for the shipped combat profiles and early-game balance.

Neither half needs an emulator or a ROM. The profile half runs every
Scripts/QA/combat_profiles/*.json through combat_lab.validate_profile and then
re-checks the fields the loader accepts loosely (empty phases, out-of-range
IDs, actions that no role can ever reach). The balance half pins the
!ENABLE_EARLY_GAME_BALANCE prize-pack and bump-class override rows in
Core/early_game_balance.asm so a dropped line is a test failure, not a
playtest discovery.
"""

from __future__ import annotations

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
    0x9B: 0x13,  # Wizzrobe (D1): pack 1 -> 3, keeps $10 !Sound
    0x19: 0x93,  # Poe (OW): pack 6 -> 3, keeps $90 flags
    0x4D: 0x83,  # TheyGhost (Eon Abyss): pack 2 -> 3, keeps $80 !Interaction
    0xCC: 0x03,  # Booki (LW night ghost): pack 0 -> 3
    0xB1: 0x01,  # Puffstool (D1/OW): pack 0 -> 1
    0xA1: 0x13,  # Freezor (D5): pack 0 -> 3, keeps $10 !Sound
    0x9D: 0x81,  # VRat/Babasu (D5): pack 0 -> 1, keeps $80 !Interaction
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
    0x19: 0x83,  # Poe (LW/DW OW): keeps $80 flag
    0x8B: 0x03,  # Gibdo (D1 rm $32)
    0x8F: 0x03,  # Blob/Zol (D1/D2)
    0x83: 0x01,  # Green Eyegore/Mimic (all dungeons; D1 Fun Pass)
    0x8A: 0x01,  # Spike Block (all dungeons; D1 Fun Pass)
    # $D0 is the Ferryman (harmless, !Damage = 00); the old Lynel row is gone.
    0x70: 0x05,  # Helmasaur/King Dodongo fireball (D6 boss $C8)
}
PRIZE_TABLE = "$0DB632"
BUMP_TABLE = "$0DB266"

ROW = re.compile(
    r"^(?:assert\s+read1\(\s*\$(?P<assert_table>[0-9A-F]{6})\+\$(?P<assert_index>[0-9A-F]{2})\s*\)\s*==\s*\$(?P<before>[0-9A-F]{2})\s*:\s*)?"
    r"org\s+\$(?P<table>[0-9A-F]{6})\+\$(?P<index>[0-9A-F]{2})\s*:\s*db\s+\$(?P<value>[0-9A-F]{2})",
    re.IGNORECASE,
)


def _parse_override_rows(text: str, table: str) -> dict[int, tuple[int | None, int]]:
    """Parse `org <table>+$II : db $VV` rows (with optional `assert read1(...) : ` guard)."""
    want = table.lstrip("$").upper()
    rows: dict[int, tuple[int | None, int]] = {}
    for line in text.splitlines():
        match = ROW.match(line.strip())
        if match and match.group("table").upper() == want:
            index = int(match.group("index"), 16)
            assert_table = match.group("assert_table")
            assert_index = match.group("assert_index")
            if assert_table is not None:
                if assert_table.upper() != want or int(assert_index, 16) != index:
                    raise AssertionError(
                        f"assert guard ${assert_table}+${assert_index} does not match "
                        f"org {table}+${index:02X}"
                    )
            if index in rows:
                raise AssertionError(f"duplicate {table} row for sprite ${index:02X}")
            before = int(match.group("before"), 16) if match.group("before") is not None else None
            rows[index] = (before, int(match.group("value"), 16))
    return rows


def override_rows(table: str) -> dict[int, int]:
    """Return {sprite id: byte} for every `org <table>+$II : db $VV` row."""
    return {
        index: value
        for index, (_, value) in _parse_override_rows(BALANCE_ASM.read_text(), table).items()
    }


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

    def test_custom_prize_flags_follow_sprite_declarations(self):
        # read1 guards the editable input. The custom sprite macro has already
        # replaced those flags by the time the balance pass selects a pack.
        rows = override_rows(PRIZE_TABLE)
        sources = {0x05: "helmet_chuchu", 0x1D: "darknut", 0x86: "deku_baba", 0xB4: "night_poe"}
        # Set_Sprite_Properties in Core/sprite_macros.asm, bits 4 through 7.
        flags = ("Sound", "Blockable", "WaterSprite", "Interaction")
        for sprite, name in sources.items():
            with self.subTest(sprite=name):
                source = (REPO_ROOT / "Sprites" / "Enemies" / f"{name}.asm").read_text()
                expected = 0
                for bit, flag in enumerate(flags, 4):
                    values = re.findall(rf"^!{flag}[ \t]*=[ \t]*0?([01])\b", source, re.MULTILINE)
                    self.assertEqual(len(values), 1, f"Expected one !{flag} bit in {name}.asm")
                    expected |= int(values[0]) << bit
                self.assertIn(sprite, rows)
                self.assertEqual(rows[sprite] & 0xF0, expected)

    def test_prize_pack_high_nibble_flags_are_kept(self):
        rows = override_rows(PRIZE_TABLE)
        self.assertTrue(rows, f"no {PRIZE_TABLE} rows parsed from {BALANCE_ASM}")
        # Sprites with high-nibble flags must preserve them across pack changes.
        self.assertEqual(rows[0x86] & 0x80, 0x80, "Deku Baba lost its $80 flag")
        self.assertEqual(rows[0xB4] & 0x80, 0x80, "Night Poe lost its $80 flag")
        self.assertEqual(rows[0x9B] & 0x10, 0x10, "Wizzrobe lost its $10 sound flag")
        self.assertEqual(rows[0x19] & 0x90, 0x90, "Poe lost its $90 flags")
        self.assertEqual(rows[0x4D] & 0x80, 0x80, "TheyGhost lost its $80 flag")
        self.assertEqual(rows[0xA1] & 0x10, 0x10, "Freezor lost its $10 sound flag")
        self.assertEqual(rows[0x9D] & 0x80, 0x80, "VRat/Babasu lost its $80 flag")
        for sprite, value in rows.items():
            self.assertTrue(0 <= value & 0x0F <= 0x0F)
            with self.subTest(sprite=f"${sprite:02X}"):
                self.assertNotEqual(value & 0x0F, 0x00,
                                    "an override must not reset the pack to 0")

    def test_bump_class_overrides(self):
        rows = override_rows(BUMP_TABLE)
        self.assertEqual(rows, BUMP_CLASS_OVERRIDES)

    def test_bump_classes_only_soften(self):
        # Every row reduces the low-nibble damage class while keeping high-nibble flags.
        parsed = _parse_override_rows(BALANCE_ASM.read_text(), BUMP_TABLE)
        self.assertTrue(parsed, f"no {BUMP_TABLE} rows parsed from {BALANCE_ASM}")
        for sprite, (before, value) in parsed.items():
            with self.subTest(sprite=f"${sprite:02X}"):
                dmg_class = value & 0x0F
                self.assertTrue(
                    1 <= dmg_class <= 5,
                    f"class ${value:02X} (low nibble {dmg_class}) is not a softened class 1-5",
                )
                if before is not None:
                    self.assertEqual(
                        value & 0xF0,
                        before & 0xF0,
                        f"bump high-nibble flags drifted: ${before:02X} -> ${value:02X}",
                    )
                    self.assertLess(
                        dmg_class,
                        before & 0x0F,
                        f"bump class did not soften: ${before:02X} -> ${value:02X}",
                    )
                else:
                    self.assertEqual(value & 0xF0, 0x00, "bump high nibble must stay $0x")

    def test_red_potion_and_hp_override_table_survive(self):
        text = BALANCE_ASM.read_text()
        self.assertIn("org $1EF183 : LDA.b #100", text)
        self.assertIn("EnemyBalance_HPOverrides:", text)
        self.assertIn("db $91, 0 : dw $0033 : db 24", text)
        self.assertIn("db $09, 0 : dw $00DE : db 18", text)  # D2 Moldorm, room $DE only

    def test_row_parser_handles_assert_prefix_and_plain_org(self):
        sample = "\n".join([
            "assert read1($0DB266+$19) == $85 : org $0DB266+$19 : db $83 ; Poe @org-override",
            "org $0DB266+$9B : db $03 ; plain org",
            "; assert read1($0DB266+$20) == $06 : org $0DB266+$20 : db $04 ; commented out",
            "assert read1($0DB632+$05) == $81 : org $0DB632+$05 : db $01 ; other table",
        ])
        self.assertEqual(
            _parse_override_rows(sample, BUMP_TABLE),
            {0x19: (0x85, 0x83), 0x9B: (None, 0x03)},
        )
        with self.assertRaises(AssertionError):
            _parse_override_rows(
                "assert read1($0DB266+$20) == $06 : org $0DB266+$9B : db $03",
                BUMP_TABLE,
            )


if __name__ == "__main__":
    unittest.main()
