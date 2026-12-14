"""Run the Tail Pond scene and healing route on a locally built Oracle image."""

from pathlib import Path
import sys
import unittest

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

from test_bosses_sfx_polish import CpuHarness, get_lakesnes_lib, parse_sym  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ROM = ROOT / "Roms" / "oos168x.sfc"


class SceneHarness(CpuHarness):
    def __init__(self, lib, rom, symbols):
        self.mmio = {}
        self.dma = []
        super().__init__(lib, rom, symbols)

    def write(self, addr, value):
        reg = addr & 0xFFFF
        if reg in (0x2116, 0x2117, 0x4302, 0x4303, 0x4304, 0x4305, 0x4306):
            self.mmio[reg] = value
        if reg == 0x420B:
            word = lambda lo: self.mmio[lo] | self.mmio[lo + 1] << 8
            self.dma.append(
                (word(0x2116), self.mmio[0x4304] << 16 | word(0x4302), word(0x4305))
            )
        super().write(addr, value)


@unittest.skipUnless(
    ROM.is_file() and ROM.with_suffix(".sym").is_file(),
    "requires a private assembled Oracle ROM and symbols",
)
class TailPondScene(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = get_lakesnes_lib()
        cls.rom = ROM.read_bytes()
        cls.labels = parse_sym(ROM.with_suffix(".sym"))

    def setUp(self):
        self.f = f = SceneHarness(self.lib, self.rom, self.labels)
        self.x = 3
        f.put(0x1B, 1)
        f.put16(0xA0, 0xE6)
        f.put16(0x010E, 0x2E)
        f.put(0x10, 7)
        f.put(0x9A, 0xB3)
        f.put(f.addr("SprSubtype") + self.x, 1)
        f.put(f.addr("MagicPowder"), 1)  # the D1 mushroom arms the Tail Pond curse
        f.put(f.addr("SprX") + self.x, 100)
        f.put(f.addr("SprY") + self.x, 80)
        f.put(f.addr("DekuVillageQuestFlags"), 0x14)
        for routine in (
            "PlayerTransform",
            "Palette_ArmorAndGloves",
            "ResetToLinkGraphics",
            "HUD_RefreshLong",
        ):
            f.add_stub(f.addr(routine), routine)
        f.add_stub(f.addr("OAM_AllocateFromRegionC"), "allocate", self.allocate)

    @staticmethod
    def allocate(f):
        f.put16(0x90, 0x800)
        f.put16(0x92, 0x900)

    def run_long(self, label, **kwargs):
        self.f.call_jsl(self.f.addr(label), x=self.x, db=0x30, **kwargs)

    def test_both_cave_entrances_and_unrelated_rooms(self):
        f = self.f
        for room, entrance, role, valid in [
            (0xE6, 0x2E, 1, True),
            (0xE6, 0x2F, 1, True),
            (0x1E6, 0x2E, 1, False),
            (0xE6, 1, 1, False),
            (0xE6, 0x12E, 1, False),
            (0xE6, 0x2E, 0, False),
        ]:
            with self.subTest(room=room, entrance=entrance, role=role):
                f.put16(0xA0, room)
                f.put16(0x10E, entrance)
                f.put(f.addr("SprSubtype") + self.x, role)
                self.run_long("TailPond_IsHusk")
                self.assertEqual(bool(f.cpu.c), valid)

    def test_preconditions_leave_control_free(self):
        f = self.f
        for addr, value in [
            (f.addr("MagicPowder"), 0),
            (f.addr("DekuMask"), 1),
            (f.addr("DekuMaskQuestDone"), 1),
            (f.addr("DekuVillageQuestFlags"), 0x20),
            (0x11, 1),
            (0x6C, 1),
            (0x5D, 1),
            (f.addr("SprX") + self.x, 8),
        ]:
            with self.subTest(addr=addr, value=value):
                old = f.get(addr)
                f.put(addr, value)
                self.run_long("TailPond_WitchScene")
                self.assertEqual(f.get(0x02E4), 0)
                self.assertEqual(f.get(f.addr("MmDeku_VramState")), 0)
                f.put(addr, old)

    def load_art(self):
        f = self.f
        self.run_long("TailPond_WitchScene")
        self.assertEqual(f.get(f.addr("MmDeku_VramState")), 0x80)
        self.assertEqual(f.get(0x02E4), 0)
        for stage in (0x81, 1):
            f.call_jsl(f.addr("MmDeku_ArbiterStage"), db=0, xf=False)
            self.assertEqual(f.get(f.addr("MmDeku_VramState")), stage)
        base = f.addr("TailPond_WitchGfx")
        self.assertEqual(
            f.dma,
            [
                (v, base + i * 64, 64)
                for i, v in enumerate(
                    (0x5600, 0x5700, 0x5620, 0x5720, 0x5640, 0x5740, 0x5660, 0x5760)
                )
            ],
        )

    def test_cast_draws_two_color_rows_then_releases_once(self):
        f = self.f
        self.load_art()
        self.run_long("TailPond_WitchScene")
        self.assertEqual(f.get(0x02E4), 1)
        self.assertEqual(f.get(0x9A), 0xA3)
        self.assertEqual(
            [f.get(0x802 + 4 * i) for i in range(8)], [0x60, 0x62, 0x64, 0x66] * 2
        )
        self.assertEqual(
            [f.get(0x803 + 4 * i) for i in range(8)], [0x27] * 4 + [0x29] * 4
        )
        self.assertEqual(
            [f.get(0x800 + 4 * i) for i in range(8)],
            [60, 76, 60, 76, 124, 140, 124, 140],
        )
        self.assertEqual(
            [f.get(0x801 + 4 * i) for i in range(8)],
            [112, 112, 128, 128, 112, 112, 128, 128],
        )
        for _ in range(47):
            self.run_long("TailPond_WitchScene")
        self.assertEqual([f.get(a) for a in (0x02E4, 0x037B, 0x0FFC)], [0, 0, 0])
        self.assertEqual(
            [f.get(a) for a in (0x02B2, 0xBC, f.addr("DekuVillageQuestFlags"))],
            [1, 0x35, 0x34],
        )
        self.assertEqual(f.get(0x9A), 0xB3)
        self.assertEqual(f.get(f.addr("DekuMaskQuestDone")), 0)
        self.run_long("TailPond_WitchScene")
        self.assertEqual([a for a, *_ in f.calls].count("PlayerTransform"), 1)

    def test_interruption_then_retry(self):
        f = self.f
        self.load_art()
        self.run_long("TailPond_WitchScene")
        f.put(0x11, 1)
        self.run_long("TailPond_WitchScene")
        self.assertEqual([f.get(a) for a in (0x02E4, 0x037B, 0x0FFC)], [0, 0, 0])
        self.assertEqual(f.get(f.addr("DekuVillageQuestFlags")), 0x14)
        f.put(0x11, 0)
        self.run_long("TailPond_WitchScene")
        self.assertEqual(f.get(0x02E4), 1)

    def test_restore_only_in_game_and_real_healing_cast(self):
        f = self.f
        f.put(f.addr("DekuVillageQuestFlags"), 0x34)
        for mode, expected in [(0, 0), (7, 1), (9, 1)]:
            f.put(0x10, mode)
            f.put(0x02B2, 0)
            self.run_long("TailPond_RestoreForm")
            self.assertEqual(f.get(0x02B2), expected)
        f.put(f.addr("CurrentSong"), 2)
        self.run_long("TailPond_OnHealingCast")
        self.assertEqual(f.get(f.addr("DekuMask")), 0)
        f.put(f.addr("CurrentSong"), 1)
        self.run_long("TailPond_OnHealingCast")
        self.assertEqual(
            [
                f.get(f.addr(k))
                for k in (
                    "DekuVillageQuestFlags",
                    "DekuMask",
                    "DekuMaskQuestDone",
                    "SongFlag",
                )
            ],
            [0x14, 1, 1, 1],
        )
        self.run_long("TailPond_OnHealingCast")
        self.assertEqual([a for a, *_ in f.calls].count("ResetToLinkGraphics"), 1)

    def test_salesman_waits_for_the_phrase_then_presents_mask_once(self):
        f, slot = self.f, self.x
        f.put16(0xA0, 0x011F)
        f.put(f.addr("DekuVillageQuestFlags"), 0x34)
        f.put(f.addr("CurrentSong"), 1)
        f.put(f.addr("SprState") + slot, 9)
        f.put(f.addr("SprType") + slot, 0xE8)
        f.put(f.addr("SprSubtype") + slot, 0)
        f.put16(0x22, 100)
        f.put16(0x20, 98)
        f.add_stub(f.addr("Link_ReceiveItem"), "receive_mask")
        self.run_long("TailPond_OnHealingCast")
        timer = f.addr("SprTimerD") + slot
        action = f.addr("SprAction") + slot
        self.assertEqual((f.get(action), f.get(timer), f.get(0x02E4)), (11, 160, 1))
        f.call_jsr(f.addr("HealingPerformance"), x=slot)
        self.assertEqual(f.get(f.addr("DekuMask")), 0)
        f.put(timer, 0)
        f.call_jsr(f.addr("HealingPerformance"), x=slot)
        self.assertEqual((f.get(action), f.get(timer), f.get(f.addr("DekuMask"))), (12, 24, 1))
        f.call_jsr(f.addr("ShowDekuMask"), x=slot)
        self.assertNotIn("receive_mask", [name for name, *_ in f.calls])
        f.put(timer, 0)
        f.call_jsr(f.addr("ShowDekuMask"), x=slot)
        self.assertEqual((f.get(action), f.get(0x02E4)), (13, 0))
        f.add_stub(f.addr("Sprite_ShowMessageUnconditional"), "mask_instructions")
        f.put(timer, 0)
        f.call_jsr(f.addr("ExplainDekuMask"), x=slot)
        self.assertEqual([name for name, *_ in f.calls].count("mask_instructions"), 1)
        self.run_long("TailPond_OnHealingCast")
        self.assertEqual([name for name, *_ in f.calls].count("receive_mask"), 1)
        self.assertEqual(f.get(action), 0)

    def test_r_and_equipped_ocarina_through_item_dispatch(self):
        f = self.f
        for name in (
            "Bombchu_Tick",
            "SwitchHook_Tick",
            "GaroMask_Tick",
            "ExtraMasks_YActionTick",
            "MaskBinding_MigrateSelection",
        ):
            f.add_stub(f.addr(name), name)
        f.put(f.addr("DekuVillageQuestFlags"), 0x34)
        f.put(0x02B2, 1)
        f.put(0xF6, 0x10)
        f.put(0x0202, 0x0D)
        self.run_long("MaskBinding_Tick")
        self.assertEqual((f.get(0x02B2), f.get(0xF6), f.get(0x0303)), (1, 0, 0x08))
        f.put(0x0202, 0)
        self.run_long("MaskBinding_Tick")
        self.assertEqual(f.get(0x0303), 0x11)


if __name__ == "__main__":
    unittest.main()
