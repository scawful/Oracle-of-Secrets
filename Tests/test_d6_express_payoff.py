#!/usr/bin/env python3
"""D6 Brakeman rescue payoff: the $87 express lever runs Track 3 at double speed.

Compiled-cartridge CPU test. Set OOS_TEST_ROM to a compiled oos168x.sfc with
its .sym beside it. Runs the real lever prep/main (sword hitbox and damage
branch included), the real Goron Mask punch switch routine and the real
Minecart_Move<dir> actions up to Sprite_MoveHoriz/Vert. No emulator session,
no save state and no ROM write.

Intent (dungeon_intent_review_2026-12-10/D6.md item 1): Link sees the
Brakeman on $87's island while the nearby express control refuses its fast
mode. After the rescue the same control engages, and the long Track 3 ride
past the island runs fast. The express state is D6CrewFlags bit4 ($7EF448),
not the shared scratch byte $36.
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

LEVER = 0      # lever actor slot
CART = 1       # cart actor slot
ORDINARY = 48  # !MinecartSpeed, 3 px/frame
EXPRESS = 96   # !D6CartExpressSpeed, 6 px/frame
CREW = 0x7EF448
RESCUED = 0x02  # D6CrewFlags bit1, Quarry Brakeman
EXPRESS_ON = 0x10  # D6CrewFlags bit4, express lever engaged
SUBTYPE = 0x1E  # !D6ExpressLever_Subtype
LEVER_CELL = (23, 20)  # $87 east apron, 3 cells below the channel 2 lever (23,17): out of one spin attack
ACTIONS = {"North": 2, "East": 3, "South": 4, "West": 5}
DIRS = {"North": 0, "East": 1, "South": 2, "West": 3}


class D6ExpressPayoff(unittest.TestCase):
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
        f.stubs.clear()  # real damage, collision and move code throughout
        f.cpu.db = 0x31
        f.put(0x1B, 1)  # indoors
        self.enter_room(0x87)
        x = 0x0E00 + LEVER_CELL[0] * 16
        y = 0x1000 + LEVER_CELL[1] * 16
        f.put(0x0DD0 + LEVER, 9)
        f.put(0x0E20 + LEVER, 0xAF)
        f.put(0x0E30 + LEVER, SUBTYPE)
        f.put(0x0D10 + LEVER, x & 255)
        f.put(0x0D30 + LEVER, x >> 8)
        f.put(0x0D00 + LEVER, y & 255)
        f.put(0x0D20 + LEVER, y >> 8)
        # Link below it, fighter sword swinging north (active frame 4).
        f.word(0x22, x)
        f.word(0x20, y + 0x0C)
        f.put(0x7EF359, 1)
        f.put(0x2F, 0)
        f.put(0x3C, 4)
        f.put(0x44, 0xF5)
        f.put(0x45, 3)

    # -- helpers -------------------------------------------------------------
    def enter_room(self, room):
        self.f.word(0xA0, room)
        self.f.word(0x048E, room)

    def prep_lever(self, flags):
        self.f.put(CREW, flags)
        self.f.call("SkyElev_D8LeverSwitch_Prep", x=LEVER, long_return=True)
        self.assertEqual(self.f.get(0x0DD0 + LEVER), 9, "express lever must always be present")
        return self.f.get(0x0D80 + LEVER)

    def sword_strike(self):
        f = self.f
        f.put(0x0DF0 + LEVER, 0)  # engine cooldown elapsed between swings
        f.put(0x012E, 0)
        f.put(0x012F, 0)
        f.call("Sprite_LeverSwitch_Main", x=LEVER)
        return f.get(0x012E), f.get(0x012F)

    def punch(self):
        f = self.f
        f.put(0x0DF0 + LEVER, 0)
        f.put(0x012E, 0)
        f.put(0x012F, 0)
        f.cpu.db = 0x7E
        f.cpu.mf = f.cpu.xf = True
        f.cpu.y = LEVER
        native_run(f, f.addr("Goron_HitMineswitch_Near"))
        f.cpu.db = 0x31
        return f.get(0x012E), f.get(0x012F)

    def ride_velocity(self, direction, column=56, track=3, room=0x87, row=26):
        """Run one real Minecart_Move<direction> update; return signed speed."""
        f = self.f
        self.enter_room(room)
        x = (room % 16) * 512 + column * 8
        y = (room // 16) * 512 + row * 8
        for name, value in (("SprType", 0xA3), ("SprState", 9), ("SprSubtype", track),
                            ("SprAction", ACTIONS[direction]), ("SprMiscB", DIRS[direction]),
                            ("SprX", x & 255), ("SprXH", x >> 8),
                            ("SprY", y & 255), ("SprYH", y >> 8)):
            f.spr(name, value, CART)
        f.put(0x35, 1)
        f.word(0x07EA, CART)
        f.put(0x07E8, track)
        f.put(0x0DE0 + CART, {"North": 0, "South": 1, "West": 2, "East": 3}[direction])
        f.word(0x22, x)
        f.word(0x20, y - 11)
        f.word(f.addr("SprCachedX"), x)
        f.word(f.addr("SprCachedY"), y)
        vertical = direction in ("North", "South")
        start = f.addr("Minecart_Move" + direction)
        move = f.addr("Sprite_MoveVert" if vertical else "Sprite_MoveHoriz")
        f.cpu.k, f.cpu.pc, f.cpu.x = start >> 16, start & 0xFFFF, CART
        f.cpu.mf = f.cpu.xf = True
        initial_sp = f.cpu.sp
        target = None
        for _ in range(4000):
            address = f.cpu.k << 16 | f.cpu.pc
            if address == move:
                sp = f.cpu.sp
                target = (f.get(sp + 3) << 16) | ((f.get(sp + 1) + (f.get(sp + 2) << 8) + 1) & 0xFFFF)
            if address == target:
                break
            f.lib.cpu_runOpcode(f.p)
        else:
            raise AssertionError("Sprite_Move did not return")
        self.assertFalse(f.bad_writes)
        self.assertEqual(f.cpu.sp, initial_sp)
        self.assertTrue(f.cpu.mf and f.cpu.xf)
        v = f.spr("SprYSpeed" if vertical else "SprXSpeed", slot=CART)
        return v - 256 if v >= 128 else v

    def assert_ride(self, expected, **kw):
        self.assertEqual(self.ride_velocity("West", **kw), -expected, "westbound")
        self.assertEqual(self.ride_velocity("East", **kw), expected, "eastbound")
        self.assertEqual(self.ride_velocity("South", column=44, row=40), expected, "southbound")
        self.assertEqual(self.ride_velocity("North", column=44, row=40), -expected, "northbound")

    # -- before the rescue: the control refuses ------------------------------
    def test_before_rescue_lever_buzzes_and_stays_off(self):
        self.assertEqual(self.prep_lever(0), 2, "lever starts in its off speed action")
        sfx2, sfx3 = self.sword_strike()
        self.assertEqual(sfx2, 0x3C, "refusal buzz")
        self.assertEqual(self.f.get(0x0D80 + LEVER), 2, "lever did not hold")
        self.assertEqual(self.f.get(CREW), 0)
        self.assert_ride(ORDINARY)

    def test_before_rescue_punch_buzzes(self):
        self.prep_lever(0)
        sfx2, _ = self.punch()
        self.assertEqual(sfx2, 0x3C)
        self.assertEqual((self.f.get(0x0D80 + LEVER), self.f.get(CREW)), (2, 0))

    # -- after the rescue: the same control runs the express -----------------
    def test_rescue_then_sword_runs_express(self):
        self.prep_lever(RESCUED)
        sfx2, sfx3 = self.sword_strike()
        self.assertEqual(sfx3, 0x1B, "engage chime")
        self.assertNotEqual(sfx2, 0x3C)
        self.assertEqual(self.f.get(0x0D80 + LEVER), 3)
        self.assertEqual(self.f.get(CREW), RESCUED | EXPRESS_ON)
        self.assert_ride(EXPRESS)

    def test_second_strike_returns_to_ordinary(self):
        self.prep_lever(RESCUED)
        self.sword_strike()
        _, sfx3 = self.sword_strike()
        self.assertEqual(sfx3, 0x25)
        self.assertEqual((self.f.get(0x0D80 + LEVER), self.f.get(CREW)), (2, RESCUED))
        self.assert_ride(ORDINARY)

    def test_rescue_then_punch_runs_express(self):
        self.prep_lever(RESCUED)
        _, sfx3 = self.punch()
        self.assertEqual(sfx3, 0x1B)
        self.assertEqual(self.f.get(CREW), RESCUED | EXPRESS_ON)
        self.assert_ride(EXPRESS)
        self.punch()
        self.assertEqual(self.f.get(CREW), RESCUED)

    def test_engaged_lever_reloads_on(self):
        self.assertEqual(self.prep_lever(RESCUED | EXPRESS_ON), 3)
        self.assertEqual(self.f.get(0x0D90 + LEVER), 1, "on frame")

    # -- scope ---------------------------------------------------------------
    def test_express_ignores_scratch_36(self):
        self.f.put(CREW, 0)
        self.f.put(0x36, 1)
        self.assert_ride(ORDINARY)
        self.f.put(CREW, RESCUED | EXPRESS_ON)
        self.f.put(0x36, 0)
        self.assert_ride(EXPRESS)

    def test_stale_engaged_bit_without_rescue_is_ordinary(self):
        self.f.put(CREW, EXPRESS_ON)
        self.assert_ride(ORDINARY)

    def test_other_tracks_and_rooms_keep_speed(self):
        self.f.put(CREW, RESCUED | EXPRESS_ON)
        self.assertEqual(self.ride_velocity("West", track=2), -ORDINARY)
        self.assertEqual(self.ride_velocity("West", room=0x97), -ORDINARY)
        self.assertEqual(self.ride_velocity("West", room=0x88), -EXPRESS)

    def test_channel_lever_unchanged(self):
        # An ordinary channel lever in the same room keeps its channel write.
        self.f.put(0x0E30 + LEVER, 2)
        self.f.put(0x0242, 0)
        self.prep_lever(RESCUED)
        _, sfx3 = self.sword_strike()
        self.assertEqual((sfx3, self.f.get(0x0242), self.f.get(CREW)), (0x25, 1, RESCUED))


if __name__ == "__main__":
    unittest.main(verbosity=2)
