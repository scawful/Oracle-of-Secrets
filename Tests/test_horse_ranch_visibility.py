"""Exercise the stationary horse's sprite dispatch on a compiled cartridge."""
import sys
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

# test_mask_abilities_phase1 (source branch) is not on master; same helpers live here.
from _lakesnes_cache import find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402
from test_mask_abilities_phase2 import _parse_sym, _resolve_rom_and_sym, _run_until  # noqa: E402


class RanchHorseVisibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rom, symbols = _resolve_rom_and_sym()
        cls.rom = rom.read_bytes()
        cls.labels = _parse_sym(symbols)
        cls.lib = load_lakesnes_lib(lakesnes=find_lakesnes(), cpu_cls=Cpu)

    def setUp(self):
        self.f = Fixture(self.lib, self.rom, self.labels)
        self.addCleanup(self.f.close)
        self.f.stubs.clear()
        self.f.put(0x10, 9)
        self.f.put(0x0AA3, 6)
        self.f.ram[0xC2FC:0xC300] = bytes.fromhex("4f494a50")
        self.f.put(0x0DD0, 9)
        self.f.put(0x0E20, 0x2D)
        self.f.put(self.symbol("Horse_NpcActive"), 1)

    def symbol(self, name):
        return self.labels["Oracle_" + name]

    def dispatch(self, stops, **args):
        # Each probe stops inside the sprite and starts the next call with a fresh stack.
        self.f.cpu.sp = 0x1FF
        return _run_until(self.f, self.symbol("Sprite_HorseNPC_Long"), db=0x30,
                          stop_addrs=tuple(self.symbol(name) for name in stops), **args)

    def test_first_draw_uses_committed_pose_for_current_facing(self):
        draw = "Sprite_HorseNPC_Draw"
        check = "Sprite_CheckActive"
        for anchor in (0, 1):
            self.f.put(self.symbol("Horse_HasAnchor"), anchor)
            for direction, pose in ((0, 12), (2, 13), (4, 14), (6, 14)):
                self.f.put(self.symbol("Horse_AnchorDir"), direction)
                states = [(0xFF, 0)] + [(pose | 0x80, stage) for stage in range(1, 8)]
                stale_pose = 13 if pose == 12 else 12
                for resident, stage in states + [(stale_pose, 0), (pose, 0)]:
                    with self.subTest(anchor=anchor, direction=direction, resident=resident, stage=stage):
                        self.f.put(self.symbol("Horse_NpcUploadedFrame"), resident)
                        # Before Main updates the request, it may still match the old facing.
                        self.f.put(self.symbol("Horse_NpcFrame"), stale_pose if resident == stale_pose else pose)
                        self.f.put(0x023E, stage)
                        expected = draw if resident == pose else check
                        self.assertEqual(self.dispatch((check, draw)), self.symbol(expected))
                        self.assertEqual(self.f.get(self.symbol("Horse_NpcActive")), 1)
                        self.assertEqual(self.f.get(0x0DD0), 9)

    def test_waiting_horse_still_reaches_interaction(self):
        self.f.put(self.symbol("Horse_NpcUploadedFrame"), 0xFF)
        main = "Sprite_HorseNPC_Main"

        self.f.put(0x0F00, 1)  # Vanilla sprite pause needs SprDefl bit 7 for an active slot.
        self.f.put(0x0CAA, 0x12)
        self.assertEqual(self.dispatch((main, "Sprite_HorseNPC_Draw")), self.symbol(main))
        self.assertEqual(self.f.get(0x0CAA), 0x92)
        self.f.put(0x10, 0x0E)
        self.f.put(0x11, 1)  # Items still pauses interaction.
        self.assertEqual(self.dispatch((main, "Sprite_HorseNPC_Draw")), "RETURN")

    def test_other_owners_keep_their_dispatch(self):
        stops = ("Sprite_HorseNPC_Draw", "Sprite_CheckActive", "FloaterBoySpriteCheck")
        self.f.put(self.symbol("Horse_NpcUploadedFrame"), 0xFF)
        self.f.put(0x0DA0, 0xF1)
        self.assertEqual(self.dispatch(stops), self.symbol("FloaterBoySpriteCheck"))
        self.f.put(0x0DA0, 0)
        self.f.put(0x0DD1, 9)
        self.f.put(0x0E21, 0xE3)  # A fairy shares these tiles. Actor safety exits early.
        self.assertEqual(self.dispatch(stops), "RETURN")
        self.f.put(0x0DD1, 0)
        self.f.put(0x8A, 1)
        self.f.put(self.symbol("Horse_HasAnchor"), 1)
        self.f.put(self.symbol("Horse_AnchorArea"), 1)
        self.f.put(self.symbol("Horse_OffState"), 0xA1)
        self.assertEqual(self.dispatch(stops), "RETURN")
        self.f.put(self.symbol("Horse_OffState"), 0xA2)
        self.assertEqual(self.dispatch(stops), self.symbol("Sprite_HorseNPC_Draw"))
        self.f.put(0x02B2, 9)  # Same-tick mount despawns the stationary actor.
        self.assertEqual(self.dispatch(stops), "RETURN")
        self.assertEqual(self.f.get(self.symbol("Horse_NpcActive")), 0)


if __name__ == "__main__":
    unittest.main()
