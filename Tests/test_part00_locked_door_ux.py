#!/usr/bin/env python3
"""Compiled 65816 LakeSNES tests for Part 00 Wayward Village ($23) closed-door lock UX:
- While GameState < 2, pushing UP on a closed Wayward ($23) house door ($00FB/$00FC,
  $05D8/$05D9, etc.) must keep the door visually closed (no open-door Tile16 stamp,
  no SFX3.$15 door creak, no $14 door timer), play debounced SFX2.$3C ($012E/$04B8),
  and reset the debounce when UP is released.
- Once GameState >= 2, Wayward ($23) doors swing open ($0126/$01A9, SFX3.$15) and
  enter normally.
- Link's House ($01 on OW $33) opens and enters normally even while GameState == 0,
  and Impa's Village Hole ($80 on OW $23) remains allowed while GameState == 0.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_expanded_rooms_and_entrances as er_test  # noqa: E402
import test_oosx_stage_a_expansion as oosx_t  # noqa: E402
import test_post_b1_progression_and_fixes as pb1  # noqa: E402


class Part00LockedDoorUxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = pb1.get_lakesnes_lib()
        env_rom = os.environ.get("OOS_PART00_COMPILED_ROM")
        env_sym = os.environ.get("OOS_PART00_COMPILED_SYM")
        cls._tmp = None
        if env_rom and env_sym and Path(env_rom).is_file() and Path(env_sym).is_file():
            cls.rom_bytes = Path(env_rom).read_bytes()
            cls.labels = pb1.parse_wla_symbols(Path(env_sym))
            return

        asar = er_test.find_asar()
        src_rom = er_test.find_base_rom()
        yaze_proj = er_test.DEFAULT_YAZE_PROJECT if er_test.DEFAULT_YAZE_PROJECT.is_file() else None
        if src_rom is None and yaze_proj is not None and (yaze_proj.parent / "rom").is_file():
            src_rom = yaze_proj.parent / "rom"
        if not asar or not src_rom:
            raise unittest.SkipTest("asar or base ROM missing")
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-part00-door-")
        tdir = Path(cls._tmp.name)
        rom_path, _sym_path, labels, _log = er_test.build_assembled_rom(
            tdir / "asm_build", src_rom, asar, project_yaze=yaze_proj
        )
        cls.rom_bytes = rom_path.read_bytes()
        cls.labels = labels

    @classmethod
    def tearDownClass(cls):
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def _label(self, name: str) -> int:
        return self.labels.get(f"Oracle_{name}") or self.labels[name]

    def _cpu(self) -> oosx_t.SramFullRomCpu:
        if not self.lib:
            self.skipTest("LakeSNES C library unavailable")
        return oosx_t.SramFullRomCpu(self.lib, self.rom_bytes, self.labels)

    @staticmethod
    def _put16(cpu: oosx_t.SramFullRomCpu, addr: int, val: int) -> None:
        cpu.put(addr, val & 0xFF)
        cpu.put(addr + 1, (val >> 8) & 0xFF)

    @staticmethod
    def _get16(cpu: oosx_t.SramFullRomCpu, addr: int) -> int:
        return cpu.get(addr) | (cpu.get(addr + 1) << 8)

    def _setup_closed_door(
        self,
        cpu: oosx_t.SramFullRomCpu,
        *,
        area: int,
        game_state: int,
        ax: int,
        ay: int,
        left_tid: int,
        right_tid: int,
        joy: int = 0x08,
        probe_right_half: bool = False,
    ) -> int:
        """Seed OW state for a closed wooden door at area-local (ax, ay) on a large area."""
        cpu.put(0x0010, 0x09)  # Overworld module
        cpu.put(0x0011, 0x00)
        cpu.put(0x001B, 0x00)  # Outdoors
        cpu.put(0x0014, 0x00)
        self._put16(cpu, 0x008A, area)
        self._put16(cpu, 0x040A, area)
        # Large 64x64 area coordinates rooted at (0, 0) for direct area-local addressing
        self._put16(cpu, 0x0708, 0x0000)
        self._put16(cpu, 0x070A, 0x03F0)
        self._put16(cpu, 0x070C, 0x0000)
        self._put16(cpu, 0x070E, 0x007E)
        # World pixels so Overworld_UseEntrance computes Y = ((ay * 64) + probe_x) * 2
        probe_x = ax + (1 if probe_right_half else 0)
        self._put16(cpu, 0x0020, ay * 16 - 7)
        self._put16(cpu, 0x0022, probe_x * 16 + 4)
        cpu.put(0x002F, 0x00)  # Facing UP
        cpu.put(0x00F0, joy)
        cpu.put(0x010E, 0xFF)
        cpu.put(0x012E, 0x00)
        cpu.put(0x012F, 0x00)
        cpu.put(0x04B8, 0x00)
        cpu.put(0x7EF3C5, game_state)  # GameState
        mpos = ((ay * 64) + ax) * 2
        self._put16(cpu, 0x7E2000 + mpos, left_tid)
        self._put16(cpu, 0x7E2000 + mpos + 2, right_tid)
        return mpos

    def test_01_part00_wayward_closed_doors_stay_closed_and_buzz_debounced(self):
        entry = self._label("Overworld_UseEntranceEntry")
        # Test both standard house ($00FB/$00FC) and palette-7 Tavern ($05D8/$05D9)
        # across both GameState == 0 and GameState == 1.
        for gs in (0, 1):
            for left_tid, right_tid in ((0x00FB, 0x00FC), (0x05D8, 0x05D9)):
                cpu = self._cpu()
                # Tavern front closed door at Wayward ($23) area-local (45, 40) -> mpos $145A
                mpos = self._setup_closed_door(
                    cpu,
                    area=0x0023,
                    game_state=gs,
                    ax=45,
                    ay=40,
                    left_tid=left_tid,
                    right_tid=right_tid,
                    joy=0x08,
                )
                # Frame 1: push UP -> door MUST stay closed, buzz SFX2.$3C once, set debounce $04B8
                cpu.call(entry)
                self.assertEqual(self._get16(cpu, 0x7E2000 + mpos), left_tid)
                self.assertEqual(self._get16(cpu, 0x7E2000 + mpos + 2), right_tid)
                self.assertEqual(cpu.get(0x012F), 0x00, "Must not play SFX3.$15 door creak")
                self.assertEqual(cpu.get(0x0014), 0x00, "Must not set door-open wait timer $14")
                self.assertEqual(cpu.get(0x010E), 0xFF, "Must not commit entrance")
                self.assertEqual(cpu.get(0x012E), 0x3C, "Must play SFX2.$3C locked buzz")
                self.assertEqual(cpu.get(0x04B8), 0x01, "Must arm debounce $04B8")
                self.assertEqual(cpu.get(0x0010), 0x09, "Must remain in Overworld module")

                # Frame 2: keep holding UP -> debounce suppresses repeat SFX2.$3C
                cpu.put(0x012E, 0x00)
                cpu.call(entry)
                self.assertEqual(self._get16(cpu, 0x7E2000 + mpos), left_tid)
                self.assertEqual(self._get16(cpu, 0x7E2000 + mpos + 2), right_tid)
                self.assertEqual(cpu.get(0x012E), 0x00, "Debounce must prevent buzz spam")
                self.assertEqual(cpu.get(0x04B8), 0x01)

                # Frame 3: release UP -> .no_door resets debounce $04B8 = 0
                cpu.put(0x00F0, 0x00)
                cpu.call(entry)
                self.assertEqual(cpu.get(0x04B8), 0x00, "Releasing UP must clear debounce $04B8")

                # Frame 4: press UP again -> buzzes SFX2.$3C cleanly again, still closed
                cpu.put(0x00F0, 0x08)
                cpu.call(entry)
                self.assertEqual(self._get16(cpu, 0x7E2000 + mpos), left_tid)
                self.assertEqual(self._get16(cpu, 0x7E2000 + mpos + 2), right_tid)
                self.assertEqual(cpu.get(0x012E), 0x3C)
                self.assertEqual(cpu.get(0x04B8), 0x01)

    def test_02_gamestate_ge_2_wayward_door_opens_and_enters_normally(self):
        entry = self._label("Overworld_UseEntranceEntry")
        for gs in (2, 3):
            cpu = self._cpu()
            # Wayward Tavern front closed door (45, 40), entrance $42 at (45, 39) mpos $13DA
            mpos = self._setup_closed_door(
                cpu,
                area=0x0023,
                game_state=gs,
                ax=45,
                ay=40,
                left_tid=0x00FB,
                right_tid=0x00FC,
                joy=0x08,
            )
            cpu.call(entry)
            self.assertEqual(self._get16(cpu, 0x7E2000 + mpos), 0x0126, "Left door half must open")
            self.assertEqual(self._get16(cpu, 0x7E2000 + mpos + 2), 0x01A9, "Right door half must open")
            self.assertEqual(cpu.get(0x012F), 0x15, "Must play SFX3.$15 door creak")
            self.assertEqual(cpu.get(0x0014), 0x01, "Must set door-open timer $14")
            self.assertEqual(cpu.get(0x012E), 0x00, "Must not play locked buzz")

            # Step 1 tile north onto the entrance cell (45, 39) -> Wayward_CheckR7Doors_Long + FindEntrance -> Ent $42
            self._put16(cpu, 0x0020, 39 * 16 - 7)
            self._put16(cpu, 0x0022, 45 * 16 + 4)
            cpu.put(0x0010, 0x09)
            cpu.put(0x010E, 0xFF)
            cpu.put(0x012E, 0x00)
            cpu.call(entry)
            self.assertEqual(cpu.get(0x010E), 0x42, f"GameState={gs} must enter Tavern Front Ent $42")
            self.assertEqual(cpu.get(0x0010), 0x0F, "Must transition to Underworld module $0F")

    def test_03_links_house_ow33_opens_and_enters_during_part00(self):
        entry = self._label("Overworld_UseEntranceEntry")
        cpu = self._cpu()
        # Link's House closed door on OW $33 at (27, 25) -> mpos $0CB6; entrance $01 at (27, 24)
        mpos = self._setup_closed_door(
            cpu,
            area=0x0033,
            game_state=0,
            ax=27,
            ay=25,
            left_tid=0x00FB,
            right_tid=0x00FC,
            joy=0x08,
        )
        cpu.call(entry)
        self.assertEqual(self._get16(cpu, 0x7E2000 + mpos), 0x0126, "Link's House must open in Part 00")
        self.assertEqual(self._get16(cpu, 0x7E2000 + mpos + 2), 0x01A9)
        self.assertEqual(cpu.get(0x012F), 0x15)
        self.assertEqual(cpu.get(0x012E), 0x00)

        # Step 1 tile north into Link's House entrance cell (27, 24) on OW $33 -> Ent $01
        self._put16(cpu, 0x0020, 24 * 16 - 7)
        self._put16(cpu, 0x0022, 27 * 16 + 4)
        self._put16(cpu, 0x7E2000 + ((24 * 64) + 27) * 2, 0x0F9B)  # OW $33 Link's House lintel L
        self._put16(cpu, 0x7E2000 + ((24 * 64) + 28) * 2, 0x0F9C)  # OW $33 Link's House lintel R
        cpu.put(0x0010, 0x09)
        cpu.put(0x010E, 0xFF)
        cpu.put(0x012E, 0x00)
        cpu.call(entry)
        self.assertEqual(cpu.get(0x010E), 0x01, "Link's House Ent $01 must enter in Part 00")
        self.assertEqual(cpu.get(0x0010), 0x0F, "Must transition to Underworld module $0F")

        # Also verify Part00_CheckIntroLockedEntrance directly allows Link's House ($01) & Impa Hole ($80)
        # while forbidding all 9 Wayward Village entrances ($1C/$40/$42/$43/$44/$46/$48/$49/$61) at GS=0.
        chk = self._label("Part00_CheckIntroLockedEntrance")
        for allowed_eid in (0x01, 0x39, 0x6D, 0x80):
            cpu = self._cpu()
            cpu.put(0x7EF3C5, 0x00)
            cpu.call(chk, a=allowed_eid, m8=True, x8=False)
            self.assertFalse(cpu.cpu.c, f"Entrance ${allowed_eid:02X} must be allowed in GameState=0")
            self.assertEqual(cpu.cpu.sp, 0x01FF)
        for locked_eid in (0x1C, 0x40, 0x42, 0x43, 0x44, 0x46, 0x48, 0x49, 0x61):
            cpu = self._cpu()
            cpu.put(0x7EF3C5, 0x00)
            cpu.call(chk, a=locked_eid, m8=True, x8=False)
            self.assertTrue(cpu.cpu.c, f"Entrance ${locked_eid:02X} must be locked in GameState=0")
            self.assertEqual(cpu.cpu.sp, 0x01FF)
            cpu = self._cpu()
            cpu.put(0x7EF3C5, 0x02)
            cpu.call(chk, a=locked_eid, m8=True, x8=False)
            self.assertFalse(cpu.cpu.c, f"Entrance ${locked_eid:02X} must unlock in GameState=2")
            self.assertEqual(cpu.cpu.sp, 0x01FF)

    def test_04_helper_preserves_registers_and_widths_on_allow_path(self):
        helper = self._label("Part00_CheckIntroClosedDoor")
        for area, gs in ((0x0033, 0), (0x0023, 2), (0x0023, 3), (0x002A, 0)):
            cpu = self._cpu()
            self._put16(cpu, 0x040A, area)
            cpu.put(0x7EF3C5, gs)
            cpu.put(0x04B8, 0x00)
            cpu.put(0x012E, 0x00)
            cpu.call(helper, a=0x0126, x=0x145A, y=0x01A9, m8=False, x8=False)
            self.assertFalse(cpu.cpu.c, f"area=${area:02X} gs={gs} must allow")
            self.assertFalse(cpu.cpu.mf, "Allow path must keep M=16")
            self.assertFalse(cpu.cpu.xf, "Allow path must keep X=16")
            self.assertEqual(cpu.cpu.sp, 0x01FF, "Allow path must balance stack")
            self.assertEqual(cpu.cpu.a, 0x0126, "Allow path must preserve 16-bit A (open left Tile16)")
            self.assertEqual(cpu.cpu.x, 0x145A, "Allow path must preserve 16-bit X (map16 index)")
            self.assertEqual(cpu.cpu.y, 0x01A9, "Allow path must preserve 16-bit Y (open right Tile16)")
            self.assertEqual(cpu.get(0x012E), 0x00)
            self.assertEqual(cpu.get(0x04B8), 0x00)

        # Forbid path: verify M=8, X=8, C=1, stack balanced, SFX2.$3C played once
        cpu = self._cpu()
        self._put16(cpu, 0x040A, 0x0023)
        cpu.put(0x7EF3C5, 0x00)
        cpu.put(0x04B8, 0x00)
        cpu.put(0x012E, 0x00)
        cpu.call(helper, a=0x0126, x=0x145A, y=0x01A9, m8=False, x8=False)
        self.assertTrue(cpu.cpu.c, "Forbid path must return C=1")
        self.assertTrue(cpu.cpu.mf, "Forbid path must return M=8")
        self.assertTrue(cpu.cpu.xf, "Forbid path must return X=8")
        self.assertEqual(cpu.cpu.sp, 0x01FF, "Forbid path must balance stack")
        self.assertEqual(cpu.get(0x012E), 0x3C)
        self.assertEqual(cpu.get(0x04B8), 0x01)


    def test_sick_boy_open_arch_requires_entrance_position_and_game_state(self):
        entry = self._label("Overworld_UseEntranceEntry")
        for row, col, game_state, right_tile, joy, expected in (
            (12, 41, 2, 0x05F5, 0x08, 0x40),
            (12, 42, 2, 0x05F5, 0x08, 0x40),
            (13, 41, 2, 0x05F5, 0x08, 0x40),
            (13, 42, 2, 0x05F5, 0x08, 0x40),
            (12, 41, 1, 0x05F5, 0x08, 0xFF),
            (12, 41, 2, 0x05F5, 0x00, 0xFF),
            (12, 41, 2, 0x0000, 0x08, 0xFF),
            (12, 40, 2, 0x05F5, 0x08, 0xFF),
        ):
            with self.subTest(row=row, col=col, game_state=game_state, joy=joy, right=right_tile):
                cpu = self._cpu()
                arch = self._setup_closed_door(
                    cpu,
                    area=0x23,
                    game_state=game_state,
                    ax=41,
                    ay=12,
                    left_tid=0x066A,
                    right_tid=0x07DC,
                    joy=joy,
                )
                self._put16(cpu, 0x7E2080 + arch, 0x03F6)
                self._put16(cpu, 0x7E2082 + arch, right_tile)
                self._put16(cpu, 0x0020, row * 16 - 7)
                self._put16(cpu, 0x0022, col * 16 + 4)
                cpu.call(entry)
                self.assertEqual(cpu.get(0x010E), expected)
                self.assertEqual(cpu.get(0x0010), 0x0F if expected == 0x40 else 0x09)
                self.assertEqual(self._get16(cpu, 0x7E2080 + arch), 0x03F6)
                self.assertEqual(self._get16(cpu, 0x7E2082 + arch), right_tile)
                self.assertEqual(cpu.cpu.sp, 0x01FF)

    def test_wayward_pal7_tavern_and_shop_open_and_enter_all_halves(self):
        """E42 Tavern (45,39) and E46 Village Shop (6,41) use real $05D8/$05D9 -> $03F6/$05F5."""
        entry = self._label("Overworld_UseEntranceEntry")
        for label, ax, ay, arch_l, arch_r, expected_eid in (
            ("Tavern_E42", 45, 39, 0x07F4, 0x07F9, 0x42),
            ("VillageShop_E46", 6, 41, 0x066A, 0x07DC, 0x46),
        ):
            # Step 1: Closed $05D8/$05D9 at (ax, ay+1) opens to $03F6/$05F5 at GameState >= 2
            cpu = self._cpu()
            mpos = self._setup_closed_door(
                cpu,
                area=0x0023,
                game_state=2,
                ax=ax,
                ay=ay + 1,
                left_tid=0x05D8,
                right_tid=0x05D9,
                joy=0x08,
            )
            cpu.call(entry)
            self.assertEqual(self._get16(cpu, 0x7E2000 + mpos), 0x03F6, f"{label} left must open to $03F6")
            self.assertEqual(self._get16(cpu, 0x7E2000 + mpos + 2), 0x05F5, f"{label} right must open to $05F5")
            self.assertEqual(cpu.get(0x012F), 0x15)
            self.assertEqual(cpu.get(0x0014), 0x01)

            # Step 2: All 4 probe cells (arch L/R + open-door row L/R) enter expected_eid;
            # GameState=1, neutral joypad, and mismatched right half must NOT enter.
            for row, col, gs, right_tid, joy, want in (
                (ay, ax, 2, 0x05F5, 0x08, expected_eid),
                (ay, ax + 1, 2, 0x05F5, 0x08, expected_eid),
                (ay + 1, ax, 2, 0x05F5, 0x08, expected_eid),
                (ay + 1, ax + 1, 2, 0x05F5, 0x08, expected_eid),
                (ay, ax, 1, 0x05F5, 0x08, 0xFF),
                (ay, ax, 2, 0x05F5, 0x00, 0xFF),
                (ay, ax, 2, 0x0000, 0x08, 0xFF),
            ):
                with self.subTest(door=label, row=row, col=col, gs=gs, right=hex(right_tid), joy=joy):
                    cpu = self._cpu()
                    arch = self._setup_closed_door(
                        cpu,
                        area=0x0023,
                        game_state=gs,
                        ax=ax,
                        ay=ay,
                        left_tid=arch_l,
                        right_tid=arch_r,
                        joy=joy,
                    )
                    self._put16(cpu, 0x7E2080 + arch, 0x03F6)
                    self._put16(cpu, 0x7E2082 + arch, right_tid)
                    self._put16(cpu, 0x0020, row * 16 - 7)
                    self._put16(cpu, 0x0022, col * 16 + 4)
                    cpu.call(entry)
                    self.assertEqual(cpu.get(0x010E), want)
                    self.assertEqual(cpu.get(0x0010), 0x0F if want == expected_eid else 0x09)
                    self.assertEqual(cpu.cpu.sp, 0x01FF)


if __name__ == "__main__":
    unittest.main()
