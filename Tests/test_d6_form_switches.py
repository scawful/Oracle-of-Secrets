#!/usr/bin/env python3
"""D6 form switches: a Hammer stake and a Goron roll bumper each flip a SwitchRam channel.

Compiled-cartridge CPU test. Set OOS_TEST_ROM to a compiled oos168x.sfc with
its .sym beside it. Runs the real Sprite_LeverSwitch_Long (hook, sword/Hammer
hitbox and damage branch, Sprite_PlayerCantPassThrough) and the real Goron
Mask punch switch routine. Only the two OAM helpers are stubbed. No emulator
session, no save state and no ROM write.

Intent: goron_mines_max_quality_2026-12-09/PLAN.md "B2 = Magma Counterweight +
4-room Lava Express + form-switch stakes/bumpers"; dungeon_intent_review_
2026-12-10/D6.md improvement 2: strike the stake to set a rail branch, then
use the Goron roll bumper for the second branch; the two must look different.

Mineswitch ($AF) subtypes $08-$0E are Hammer stakes and $10-$16 Goron roll
bumpers; both drive channel (subtype & 7). On a cart without the port they
fall through to the ordinary lever, which writes SwitchRam[subtype] instead.
"""
import sys
import unittest
from pathlib import Path

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from _test_rom import rom_required, selected_rom  # noqa: E402
from d4_compiled_fight_check import Fixture  # noqa: E402
from test_d6_chu_gate_97_compiled import native_run  # noqa: E402
from test_goron_villager_cast import parse_sym  # noqa: E402

SLOT = 0
SWITCH_RAM = 0x0240
STAKE = 0x0A    # channel 2
BUMPER = 0x13   # channel 3
LEVER = 0x02    # ordinary lever, channel 2 (control)
MASK = 0x02B2
GORON = 0x0B
ROLL_STATE = 0x7ECF03
USEY1 = 0x0301
HAMMER = 0x02
SFX2, SFX3 = 0x012E, 0x012F
CLINK = 0x05
SWITCH_SFX = 0x25
CELL = (20, 12)  # a floor cell in the room (tile units)


class D6FormSwitches(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rom_path = selected_rom()
        if rom_path is None:
            if rom_required():
                raise FileNotFoundError("OOS_TEST_ROM is required")
            raise unittest.SkipTest("set OOS_TEST_ROM to a compiled oos168x.sfc")
        sym_path = rom_path.with_suffix(".sym")
        if not sym_path.is_file():
            raise unittest.SkipTest(f"missing symbols beside the ROM: {sym_path}")
        cls.rom = rom_path.read_bytes()
        cls.labels = parse_sym(sym_path)
        cls.lib = load_lakesnes_lib()

    def setUp(self):
        f = self.f = Fixture(self.lib, self.rom, self.labels)
        self.addCleanup(f.close)
        # Real hit detection and push-out; only the OAM helpers stay stubbed.
        for name in ("Sprite_CheckDamageFromPlayer", "Sprite_PlayerCantPassThrough"):
            f.stubs.pop(f.addr(name), None)
        f.cpu.db = 0x31
        f.put(0x1B, 1)  # indoors
        self.enter_room(0xDA)
        self.x = 0x0400 + CELL[0] * 16   # room $DA: X page 4, Y page $1A
        self.y = 0x1A00 + CELL[1] * 16

    # -- helpers -------------------------------------------------------------
    def enter_room(self, room):
        self.f.word(0xA0, room)
        self.f.word(0x048E, room)

    def place(self, subtype):
        f, x, y = self.f, self.x, self.y
        f.put(0x0DD0 + SLOT, 9)
        f.put(0x0E20 + SLOT, 0xAF)
        f.put(0x0E30 + SLOT, subtype)
        f.put(0x0D10 + SLOT, x & 255)
        f.put(0x0D30 + SLOT, x >> 8)
        f.put(0x0D00 + SLOT, y & 255)
        f.put(0x0D20 + SLOT, y >> 8)
        f.word(0x0FD8, x)
        f.word(0x0FDA, y)
        f.call("SkyElev_D8LeverSwitch_Prep", x=SLOT, long_return=True)
        self.assertEqual(f.get(0x0DD0 + SLOT), 9, "control must stay present after prep")

    def link_below(self, *, hammer=False, sword=True):
        """Link just south of the control, facing north, weapon hitbox on it."""
        f = self.f
        f.word(0x22, self.x)
        f.word(0x20, self.y + 0x0C)
        f.put(0x2F, 0)
        f.put(0x7EF359, 1)
        f.put(USEY1, HAMMER if hammer else 0)
        f.put(0x3C, 4 if sword else 0)
        f.put(0x44, 0xF5 if (sword or hammer) else 0x80)
        f.put(0x45, 3)

    def run_frame(self):
        f = self.f
        f.put(0x0DF0 + SLOT, 0)  # cooldown elapsed
        f.put(SFX2, 0)
        f.put(SFX3, 0)
        f.cpu.db = 0x31
        f.call("Sprite_LeverSwitch_Long", x=SLOT, long_return=True)
        return f.get(SFX2), f.get(SFX3)

    def channel(self, n):
        return self.f.get(SWITCH_RAM + n)

    def goron_roll_beside(self, state=2, dx=-16):
        f = self.f
        f.put(MASK, GORON)
        f.put(ROLL_STATE, state)
        f.put(USEY1, 0)
        f.put(0x3C, 0)
        f.put(0x44, 0x80)  # no sword hitbox while rolling
        f.word(0x22, (self.x + dx) & 0xFFFF)
        f.word(0x20, self.y - 8)
        f.put(0xEE, 0)

    def punch(self):
        f = self.f
        f.put(0x0DF0 + SLOT, 0)
        f.put(SFX2, 0)
        f.put(SFX3, 0)
        f.cpu.db = 0x7E
        f.cpu.mf = f.cpu.xf = True
        f.cpu.y = SLOT
        native_run(f, f.addr("Goron_HitMineswitch_Near"))
        f.cpu.db = 0x31
        return f.get(SFX2), f.get(SFX3)

    # -- Hammer stake ----------------------------------------------------------
    def test_hammer_on_stake_flips_its_channel(self):
        self.place(STAKE)
        self.link_below(hammer=True, sword=False)
        _, sfx3 = self.run_frame()
        self.assertEqual(self.channel(STAKE & 7), 1, "Hammer hit sets channel 2")
        self.assertEqual(sfx3, SWITCH_SFX)
        self.assertEqual(self.f.get(0x0D80 + SLOT), 1, "stake shows its on state")
        self.assertEqual(self.channel(STAKE), 0, "no write to SwitchRam[subtype]")
        self.assertEqual(self.f.get(0x0DD0 + SLOT), 9, "stake survives the Hammer")
        self.assertEqual(self.f.get(0x0CE2 + SLOT), 0, "no queued damage")
        self.run_frame()
        self.assertEqual(self.channel(STAKE & 7), 0, "second Hammer hit sets it back")

    def test_sword_on_stake_clinks(self):
        self.place(STAKE)
        self.link_below(sword=True)
        sfx2, _ = self.run_frame()
        self.assertEqual(sfx2, CLINK)
        self.assertEqual(self.channel(STAKE & 7), 0)
        self.assertEqual(self.channel(STAKE), 0)

    def test_hammer_while_masked_clinks(self):
        self.place(STAKE)
        self.link_below(hammer=True, sword=False)
        self.f.put(MASK, GORON)
        sfx2, _ = self.run_frame()
        self.assertEqual(sfx2, CLINK)
        self.assertEqual(self.channel(STAKE & 7), 0)

    def test_stake_in_bombchu_room_still_takes_the_hammer(self):
        # $D7/$D9 make every $AF a stationary Bombchu target on prep.
        self.enter_room(0xD7)
        self.place(STAKE)
        self.link_below(hammer=True, sword=False)
        self.run_frame()
        self.assertEqual(self.channel(STAKE & 7), 1)

    # -- Goron roll bumper -----------------------------------------------------
    def test_goron_roll_into_bumper_flips_its_channel_and_bounces(self):
        for state in (2, 3):  # roll, spiked roll
            with self.subTest(roll_state=state):
                self.f.put(SWITCH_RAM + (BUMPER & 7), 0)
                self.place(BUMPER)
                self.goron_roll_beside(state)
                _, sfx3 = self.run_frame()
                self.assertEqual(self.channel(BUMPER & 7), 1, "roll sets channel 3")
                self.assertEqual(sfx3, SWITCH_SFX)
                self.assertEqual(self.f.get(ROLL_STATE), 4, "Goron Link bounces off")
                self.assertEqual(self.channel(BUMPER), 0, "no write to SwitchRam[subtype]")

    def test_goron_walking_into_bumper_does_nothing(self):
        self.place(BUMPER)
        self.goron_roll_beside(state=0)
        self.run_frame()
        self.assertEqual(self.channel(BUMPER & 7), 0)

    def test_roll_out_of_reach_does_nothing(self):
        self.place(BUMPER)
        self.goron_roll_beside(state=2, dx=-48)
        self.run_frame()
        self.assertEqual(self.channel(BUMPER & 7), 0)
        self.assertEqual(self.f.get(ROLL_STATE), 2)

    def test_sword_on_bumper_clinks(self):
        self.place(BUMPER)
        self.link_below(sword=True)
        sfx2, _ = self.run_frame()
        self.assertEqual(sfx2, CLINK)
        self.assertEqual(self.channel(BUMPER & 7), 0)

    def test_hammer_on_bumper_clinks(self):
        self.place(BUMPER)
        self.link_below(hammer=True, sword=False)
        sfx2, _ = self.run_frame()
        self.assertEqual(sfx2, CLINK)
        self.assertEqual(self.channel(BUMPER & 7), 0)

    # -- Goron punch scan --------------------------------------------------------
    def test_goron_punch_leaves_stake_and_bumper_alone(self):
        for sub in (STAKE, BUMPER):
            with self.subTest(subtype=hex(sub)):
                self.place(sub)
                self.f.put(MASK, GORON)
                self.f.put(ROLL_STATE, 0)
                sfx2, sfx3 = self.punch()
                self.assertEqual(sfx2, CLINK)
                self.assertNotEqual(sfx3, SWITCH_SFX)
                self.assertEqual(self.channel(sub & 7), 0)
                self.assertEqual(self.channel(sub), 0)

    def test_goron_roll_scan_is_silent_on_stake_and_bumper(self):
        # The roll/bonk scan also calls Goron_HitMineswitch_Near; the bumper's
        # own contact check owns the roll, so the scan must not clink or write.
        for sub in (STAKE, BUMPER):
            with self.subTest(subtype=hex(sub)):
                self.place(sub)
                self.f.put(MASK, GORON)
                self.f.put(ROLL_STATE, 2)
                sfx2, sfx3 = self.punch()
                self.assertEqual((sfx2, sfx3), (0, 0))
                self.assertEqual(self.channel(sub & 7), 0)
                self.assertEqual(self.channel(sub), 0)
                self.assertEqual(self.f.get(0x0DF0 + SLOT), 0, "no cooldown set")

    # -- controls: ordinary levers unchanged -------------------------------------
    def test_subtype_boundaries_stay_ordinary(self):
        # $07 and $18 sit just outside the form-switch range: ordinary levers
        # that take the sword and write SwitchRam[subtype].
        for sub in (0x07, 0x18):
            with self.subTest(subtype=hex(sub)):
                self.f.put(SWITCH_RAM + sub, 0)
                self.place(sub)
                self.link_below(sword=True)
                _, sfx3 = self.run_frame()
                self.assertEqual(sfx3, SWITCH_SFX)
                self.assertEqual(self.channel(sub), 1)
                self.assertEqual(self.f.get(0x0803), 0x37, "lever palette")

    def test_express_lever_subtype_1e_unchanged(self):
        # $87 express lever: before the Brakeman rescue a hit buzzes, stays off.
        self.f.put(0x7EF448, 0)
        self.place(0x1E)
        self.assertEqual(self.f.get(0x0D80 + SLOT), 2, "express lever prep (off)")
        self.link_below(hammer=True, sword=False)
        sfx2, _ = self.run_frame()
        self.assertEqual(sfx2, 0x3C, "refusal buzz")
        self.assertEqual(self.f.get(0x0D80 + SLOT), 2)
        self.assertEqual(self.f.get(0x7EF448), 0)


    def test_ordinary_lever_still_flips_on_sword(self):
        self.place(LEVER)
        self.link_below(sword=True)
        _, sfx3 = self.run_frame()
        self.assertEqual(sfx3, SWITCH_SFX)
        self.assertEqual(self.channel(LEVER), 1)

    def test_ordinary_lever_still_flips_on_punch(self):
        self.place(LEVER)
        self.f.put(MASK, GORON)
        _, sfx3 = self.punch()
        self.assertEqual(sfx3, SWITCH_SFX)
        self.assertEqual(self.channel(LEVER), 1)

    # -- drawing: existing lever tiles, one palette row per kind -----------------
    def test_draw_uses_lever_tiles_with_distinct_palettes(self):
        f = self.f
        for sub, props in ((LEVER, 0x37), (STAKE, 0x3D), (BUMPER, 0x3B)):
            for state, chr_ in ((0, 0x66), (1, 0x64)):
                with self.subTest(subtype=hex(sub), state=state):
                    f.put(SWITCH_RAM + (sub & 7), state)
                    self.place(sub)
                    f.put(0x0DF0 + SLOT, 1)  # cooldown: draw only, no hit
                    f.put(0x44, 0x80)
                    f.cpu.db = 0x31
                    f.call("Sprite_LeverSwitch_Long", x=SLOT, long_return=True)
                    self.assertEqual((f.get(0x0802), f.get(0x0803)), (chr_, props))
                    self.assertEqual(f.get(0x0A00) & 0x02, 0x02, "16x16 entry")


if __name__ == "__main__":
    unittest.main()
