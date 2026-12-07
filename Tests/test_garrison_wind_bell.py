#!/usr/bin/env python3
"""Compiled 65816 & contract tests for Royal Garrison Wind-Bell Gate (Q8 Opt A).

Assembles `Sprites/NPCs/farore_d8_follow.asm` + `Dungeons/garrison_wind_bell.asm`
(or loads `OOS_TEST_ROM` / `OOS_TEST_SYM` when verifying an isolated full ROM build)
and executes the compiled 65816 code on the cached LakeSnes CPU core to prove:
  1. Bank $2A ($2AFB00-$2AFFFF) & Bank $6A ($6AD000-$6ADFFF) + WRAM ($7ECFFC-$7ECFFF)
     bounds and zero SRAM additions (vanilla room-flag $0403 bit $20 / $7EF15B bit $02).
  2. Generalized partner-swap allowlist (`D8Farore_IsPartnerAllowlisted`) & 16-bit
     `GarrisonBell_IsRoom` room guards preserving A/X/Y/DBR.
  3. Full Wind-Bell Gate puzzle loop:
     - Opposite-sides start (Link West threshold, Farore East gallery)
     - Closed-louver Gust Jar blast -> ribbon flutter, no latch
     - L-swap to Playable Farore -> step onto treadle -> louvers swing open (unlimited time)
     - Step off treadle -> louvers knock shut -> step back on -> louvers reopen
     - Swap back to Link (`D8Farore_CheckPlateAutoLatch`) -> Farore stays seated, louvers open
     - Off-axis (wrong dir / wrong Y) & weak (Tier 1) blasts -> ribbon flutter, no latch
     - Charged Eastward blast (Tier >= 2) through open louvers -> bell rings & latches on stay,
       persists room flag, unlocks shutter/gate
     - Farore steps off treadle after ringing -> louvers shut, bell & gate stay latched!
     - Never teleports Farore across louvers via D8 45f stuck rejoin.
  4. Room exit, save-and-reopen persistence, and accessible-ground reset (`GarrisonBell_ResetToAccessibleGround`).
  5. D8 Tower ($04, rooms $90-$B0) regression negative controls (100% unchanged).
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import sys
import tempfile
import unittest

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

from _lakesnes_cache import Cpu, load_lakesnes_lib  # noqa: E402
from test_farore_d8_follower import (  # noqa: E402
    FaroreFollowerFixture,
    ROOT,
    _assemble_farore_fixture,
    _pos,
    _setup_d8_room,
    _stage_companion,
)

GARRISON_ROOM = 0x0147
GARRISON_VAULT_ROOM = 0x0148
GARRISON_SRAM_HI = 0x7EF321 + ((GARRISON_ROOM - 0x0140) * 2)  # $7EF32F (ExtendedRoomFlags_140[$0147]+1)
BASE_X = (GARRISON_ROOM & 0x0F) * 0x200                       # $0E00
BASE_Y = (GARRISON_ROOM >> 4) * 0x200                         # $2800

# Exclusive WRAM ($7ECFFC-$7ECFFF)
WRAM_STATE = 0x7ECFFC
WRAM_ROOM_LO = 0x7ECFFD
WRAM_ANIM_TMR = 0x7ECFFE
WRAM_FLAGS = 0x7ECFFF

# State bits
STATE_INIT = 0x01
STATE_LOUVERS_OPEN = 0x02
STATE_BELL_LATCHED = 0x04
STATE_FLUTTER = 0x08
STATE_GATE_OPEN = 0x10

# Flag bits
FLAG_ON_TREADLE = 0x01
FLAG_REJ_CLOSED = 0x02
FLAG_REJ_WEAK = 0x04
FLAG_REJ_OFFAXIS = 0x08
FLAG_BELL_HIT = 0x10
FLAG_RESET_DONE = 0x80

# Gust Jar volatile WRAM ($0273-$027E)
GUST_STATE = 0x0273
GUST_TIER = 0x0276
GUST_DIR = 0x0277
GUST_WAVE_TMR = 0x027A
GUST_WAVE_XL = 0x027B
GUST_WAVE_YL = 0x027D

# Farore L-swap WRAM
CURRENT_MASK = 0x02B2
LINK_GFX = 0xBC
SWAP_ACTIVE = 0x7F5F6F
SWAP_SAVED_MASK = 0x7F5F72
SWAP_SAVED_GFX = 0x7F5F73
HOLD_ACTIVE = 0x7F5F92
HOLD_ROOM_LO = 0x7F5F95


def _parse_wla_sym(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for m in re.finditer(
        r"(?m)^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$",
        sym_path.read_text(encoding="utf-8"),
    ):
        addr = int(m[1] + m[2], 16)
        name = m[3]
        labels[name] = addr
        if name.startswith("Oracle_"):
            labels[name[len("Oracle_"):]] = addr
    return labels


def _setup_garrison_room(
    f: FaroreFollowerFixture,
    *,
    link_x: int = BASE_X + 0x78,
    link_y: int = BASE_Y + 0x80,
    dungeon_id: int = 0x26,
) -> None:
    f.put(0x10, 0x07)          # Module 07 (Indoors)
    f.put(0x11, 0x00)          # Settled gameplay
    f.put(0x1B, 0x01)          # INDOORS = 1
    f.put(0x040C, dungeon_id)  # Non-D8 interior
    f.word(0xA0, GARRISON_ROOM)
    f.word(0x22, link_x)
    f.word(0x20, link_y)
    f.put(0x2F, 0x06)          # Facing East toward louvers
    f.put(0xEE, 0x00)          # Floor 0
    f.put(0x5D, 0x00)
    f.put(0x0468, 0x01)        # Shutter locked initially
    f.put(0x068E, 0x01)
    f.put(0x0690, 0x01)
    f.put(0x0466, 0x00)
    f.put(0x0403, 0x00)
    f.put(GARRISON_SRAM_HI, 0x00)
    f.put(SWAP_ACTIVE, 0x00)
    f.put(CURRENT_MASK, 0x00)
    f.put(LINK_GFX, 0x00)
    f.put(HOLD_ACTIVE, 0x00)
    f.put(WRAM_STATE, 0x00)
    f.put(WRAM_ROOM_LO, 0x00)
    f.put(WRAM_ANIM_TMR, 0x00)
    f.put(WRAM_FLAGS, 0x00)
    f.put(GUST_STATE, 0x00)
    f.put(GUST_WAVE_TMR, 0x00)
    f.put(0x012E, 0x00)
    f.put(0x012F, 0x00)


def _set_gust_blast(
    f: FaroreFollowerFixture,
    *,
    wave_x: int,
    wave_y: int,
    direction: int = 6,
    tier: int = 2,
    timer: int = 12,
) -> None:
    f.put(GUST_STATE, 0x02)
    f.put(GUST_DIR, direction)
    f.put(GUST_TIER, tier)
    f.put(GUST_WAVE_TMR, timer)
    f.word(GUST_WAVE_XL, wave_x)
    f.word(GUST_WAVE_YL, wave_y)


class TestGarrisonWindBell(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-garrison-bell-")
        cls.lib = load_lakesnes_lib(cpu_cls=Cpu)
        env_rom = os.environ.get("OOS_TEST_ROM")
        env_sym = os.environ.get("OOS_TEST_SYM")
        if env_rom and env_sym:
            cls.rom = Path(env_rom).read_bytes()
            cls.labels = _parse_wla_sym(Path(env_sym))
            cls.using_full_rom = True
        else:
            cls.rom, cls.labels = _assemble_farore_fixture(Path(cls._tmp.name))
            cls.using_full_rom = False

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def _fixture(self) -> FaroreFollowerFixture:
        return FaroreFollowerFixture(self.lib, self.rom, self.labels)

    def test_source_bank_and_wram_bounds(self) -> None:
        bell_src = (ROOT / "Dungeons/garrison_wind_bell.asm").read_text(encoding="utf-8")
        follow_src = (ROOT / "Sprites/NPCs/farore_d8_follow.asm").read_text(encoding="utf-8")

        code_only = "\n".join(line.split(";", 1)[0] for line in bell_src.splitlines())
        self.assertIn("!GarrisonBell_Room          = $0147", code_only)
        self.assertIn("!GarrisonBell_VaultRoom     = $0148", code_only)
        self.assertIn("GarrisonBell_State          = $7ECFFC", code_only)
        self.assertIn("GarrisonBell_Flags          = $7ECFFF", code_only)
        for forbidden in ("$7ECFF7", "$7ECFF8", "$7ECFF9", "$7ECFFA", "$7ECFFB"):
            self.assertNotIn(forbidden, code_only)
        self.assertIn("org $2AFB00 ; @manifest-org-bank=$2A", follow_src)
        self.assertIn('incsrc "Dungeons/garrison_wind_bell.asm"', follow_src)
        self.assertIn("assert pc() <= $2B0000", follow_src)

        bell_start = self.labels["GarrisonBell_CodeStart"]
        bell_end = self.labels["GarrisonBell_CodeEnd"]
        self.assertEqual(bell_start, 0x2AFB00)
        self.assertLessEqual(bell_end, 0x2B0000)
        self.assertLess(bell_end - bell_start, 1280)

        follow_start = self.labels["D8Farore_FollowStart"]
        follow_end = self.labels["D8Farore_FollowEnd"]
        self.assertEqual(follow_start, 0x6AD000)
        self.assertLessEqual(follow_end, 0x6AE000)

    def test_partner_allowlist_and_room_guards(self) -> None:
        f = self._fixture()
        try:
            # 1. Garrison room $00AD (non-D8 interior) -> IsRoom C=1, Allowlisted C=1 A=2
            _setup_garrison_room(f)
            f.cpu.a = 0x5A3C
            f.cpu.y = 0x09
            f.cpu.db = 0x30
            f.call("GarrisonBell_IsRoom", a=0x3C, x=0x06, long_return=True)
            self.assertTrue(f.cpu.c)
            self.assertEqual((f.cpu.a, f.cpu.x, f.cpu.y, f.cpu.db), (0x5A3C, 0x06, 0x09, 0x30))

            f.call("D8Farore_IsPartnerAllowlisted", a=0x3C, x=0x06, long_return=True)
            self.assertTrue(f.cpu.c)
            self.assertEqual(f.cpu.a & 0xFF, 0x02)
            self.assertEqual((f.cpu.x, f.cpu.y, f.cpu.db), (0x06, 0x09, 0x30))

            # 2. Low-byte alias $0047 -> must NOT match $0147
            f.word(0xA0, 0x0047)
            f.call("GarrisonBell_IsRoom", long_return=True)
            self.assertFalse(f.cpu.c)
            f.call("D8Farore_IsPartnerAllowlisted", long_return=True)
            self.assertFalse(f.cpu.c)

            # 2b. D5 Glacia Estate Boss Drop Antechamber $00AD ($040C=$12) MUST NOT match! (P0 regression guard)
            _setup_garrison_room(f, dungeon_id=0x12)
            f.word(0xA0, 0x00AD)
            f.call("GarrisonBell_IsRoom", long_return=True)
            self.assertFalse(f.cpu.c, "D5 Glacia $00AD must NEVER trigger Garrison Wind-Bell!")
            f.call("D8Farore_IsPartnerAllowlisted", long_return=True)
            self.assertFalse(f.cpu.c, "D5 Glacia $00AD must NEVER allowlist Playable Farore!")
            f.call("D8Farore_IsMember", long_return=True)
            self.assertFalse(f.cpu.c, "D5 Glacia $00AD must NEVER trigger D8Farore_IsMember!")
            _setup_garrison_room(f)

            # 3. Outdoors ($1B=0) with $A0=$00AD -> must NOT match
            f.word(0xA0, GARRISON_ROOM)
            f.put(0x1B, 0x00)
            f.call("GarrisonBell_IsRoom", long_return=True)
            self.assertFalse(f.cpu.c)
            f.call("D8Farore_IsPartnerAllowlisted", long_return=True)
            self.assertFalse(f.cpu.c)

            # 4. D8 Sky Tower ($040C=$04, pre-crystal) -> IsRoom C=0, Allowlisted C=1 A=1
            for d8_room in (0x0090, 0x0091, 0x0095, 0x00A0, 0x00A6, 0x00A7, 0x00B0):
                _setup_d8_room(f, room=d8_room)
                f.call("GarrisonBell_IsRoom", long_return=True)
                self.assertFalse(f.cpu.c, f"D8 room {d8_room:#06x} falsely matched Garrison")
                f.call("D8Farore_IsPartnerAllowlisted", long_return=True)
                self.assertTrue(f.cpu.c)
                self.assertEqual(f.cpu.a & 0xFF, 0x01)

            # 5. D8 post-crystal ($7EF37A & $80) -> disallowed
            _setup_d8_room(f, room=0x0091)
            f.put(0x7EF37A, 0x80)
            f.call("D8Farore_IsPartnerAllowlisted", long_return=True)
            self.assertFalse(f.cpu.c)

            # 6. $00AD inside D8 ($040C=$04) -> GarrisonBell_IsRoom stays C=0
            _setup_d8_room(f, room=GARRISON_ROOM)
            f.call("GarrisonBell_IsRoom", long_return=True)
            self.assertFalse(f.cpu.c)
        finally:
            f.close()

    def test_full_puzzle_swap_treadle_negative_controls_and_bell_latch(self) -> None:
        f = self._fixture()
        try:
            _setup_garrison_room(f)
            _stage_companion(f, slot=6, room=GARRISON_ROOM, x=0, y=0, placed=0)
            f.cpu.x = 6
            f.cpu.db = 0x30

            # 1. First tick auto-initializes room and places Farore on East gallery ground
            f.call("D8Farore_Follow", long_return=True)
            self.assertEqual(f.cpu.db, 0x30)
            self.assertEqual(f.get(0x0DB6), 1, "Farore should be placed on East gallery")
            self.assertEqual(_pos(f, 6), (BASE_X + 0xC0, BASE_Y + 0x98))
            self.assertEqual(f.get(WRAM_STATE), STATE_INIT)
            self.assertEqual(f.get(0x0468), 1, "Shutter must start locked")

            # 2. Negative control: Tier 3 Eastward blast while wooden louvers are SHUT
            _set_gust_blast(f, wave_x=BASE_X + 0x9C, wave_y=BASE_Y + 0x78, direction=6, tier=3)
            f.call("D8Farore_Follow", long_return=True)
            self.assertTrue(f.get(WRAM_FLAGS) & FLAG_REJ_CLOSED)
            self.assertTrue(f.get(WRAM_STATE) & STATE_FLUTTER)
            self.assertFalse(f.get(WRAM_STATE) & STATE_BELL_LATCHED)
            self.assertEqual(f.get(0x012E), 0x09, "Closed-louver blast should flutter ribbon SFX")
            self.assertEqual(f.get(0x0468), 1, "Shutter must stay locked on closed louvers")
            self.assertEqual(_pos(f, 6), (BASE_X + 0xC0, BASE_Y + 0x98))
            f.put(GUST_STATE, 0x00)

            # 3. Swap to Playable Farore (L-swap): parked Link at slot 6, Farore at ($22,$20)
            f.put(SWAP_ACTIVE, 0x01)
            f.put(CURRENT_MASK, 0x0A)
            f.word(0x22, BASE_X + 0xC0)
            f.word(0x20, BASE_Y + 0x98)
            f.put(0x0D16, (BASE_X + 0x78) & 0xFF)
            f.put(0x0D36, (BASE_X + 0x78) >> 8)
            f.put(0x0D06, (BASE_Y + 0x80) & 0xFF)
            f.put(0x0D26, (BASE_Y + 0x80) >> 8)
            f.put(0x0DC6, 0x13)  # Parked Link facing Right

            # Off treadle -> louvers stay shut
            f.put(0x012F, 0x00)
            f.call("D8Farore_SyncFromPlayable", long_return=True)
            self.assertFalse(f.get(WRAM_STATE) & STATE_LOUVERS_OPEN)
            self.assertEqual(f.get(0x0DC6), 0x13, "Parked Link pose must be preserved")

            # Walk Playable Farore onto treadle -> louvers swing open & hold indefinitely
            f.word(0x22, BASE_X + 0xC0)
            f.word(0x20, BASE_Y + 0x78)  # feet center ($C8, $86) inside [$B8..$D8]x[$70..$90]
            f.call("D8Farore_SyncFromPlayable", long_return=True)
            self.assertTrue(f.get(WRAM_STATE) & STATE_LOUVERS_OPEN)
            self.assertTrue(f.get(WRAM_FLAGS) & FLAG_ON_TREADLE)
            self.assertEqual(f.get(0x012F), 0x2B, "Louvers open SFX expected")

            # Unlimited time on treadle: 120 frames later, louvers remain open
            f.put(0x012F, 0x00)
            for _ in range(120):
                f.call("D8Farore_SyncFromPlayable", long_return=True)
            self.assertTrue(f.get(WRAM_STATE) & STATE_LOUVERS_OPEN)
            self.assertEqual(f.get(0x012F), 0x00, "No repeat open SFX while standing still")

            # Step off treadle -> louvers knock shut
            f.word(0x20, BASE_Y + 0x98)
            f.call("D8Farore_SyncFromPlayable", long_return=True)
            self.assertFalse(f.get(WRAM_STATE) & STATE_LOUVERS_OPEN)
            self.assertFalse(f.get(WRAM_FLAGS) & FLAG_ON_TREADLE)
            self.assertEqual(f.get(0x012F), 0x2C, "Louvers shut SFX expected")

            # Step back onto treadle -> louvers reopen
            f.put(0x012F, 0x00)
            f.word(0x20, BASE_Y + 0x78)
            f.call("D8Farore_SyncFromPlayable", long_return=True)
            self.assertTrue(f.get(WRAM_STATE) & STATE_LOUVERS_OPEN)
            self.assertEqual(f.get(0x012F), 0x2B)

            # 4. Swap back to Link leaving Farore on treadle -> CheckPlateAutoLatch latches Hold
            f.put(SWAP_ACTIVE, 0x00)
            f.put(CURRENT_MASK, 0x00)
            f.word(0x22, BASE_X + 0x78)
            f.word(0x20, BASE_Y + 0x80)
            f.put(0x0D16, (BASE_X + 0xC0) & 0xFF)
            f.put(0x0D36, (BASE_X + 0xC0) >> 8)
            f.put(0x0D06, (BASE_Y + 0x78) & 0xFF)
            f.put(0x0D26, (BASE_Y + 0x78) >> 8)
            f.put(0x2F, 0x04)  # Farore facing West
            f.cpu.y = 6
            f.call("D8Farore_CheckPlateAutoLatch", long_return=True)
            self.assertTrue(f.cpu.c, "Swapping back with Farore on treadle must latch")
            self.assertEqual(f.get(HOLD_ACTIVE), 1)
            self.assertEqual(f.get(0x0DC6), 0x0E, "Farore seated facing Left")
            self.assertTrue(f.get(WRAM_STATE) & STATE_LOUVERS_OPEN)

            # Before bell rings, D8Farore_IsHoldingPlate must stay C=0 in Garrison
            f.call("D8Farore_IsHoldingPlate", long_return=True)
            self.assertFalse(f.cpu.c, "Gate must NOT unlock until bell is rung")

            # 5. Off-axis & weak negative controls while louvers are OPEN
            # 5a. Wrong direction (North = 0)
            f.put(0x012E, 0x00)
            f.put(WRAM_STATE, f.get(WRAM_STATE) & ~STATE_FLUTTER)
            _set_gust_blast(f, wave_x=BASE_X + 0x78, wave_y=BASE_Y + 0x78, direction=0, tier=3)
            f.call("D8Farore_Follow", long_return=True)
            self.assertTrue(f.get(WRAM_FLAGS) & FLAG_REJ_OFFAXIS)
            self.assertTrue(f.get(WRAM_STATE) & STATE_FLUTTER)
            self.assertFalse(f.get(WRAM_STATE) & STATE_BELL_LATCHED)
            self.assertEqual(f.get(0x012E), 0x09)

            # 5b. Eastward but Y outside louver aperture ($2850 < $2860)
            f.put(0x012E, 0x00)
            f.put(WRAM_STATE, f.get(WRAM_STATE) & ~STATE_FLUTTER)
            _set_gust_blast(f, wave_x=BASE_X + 0xB0, wave_y=BASE_Y + 0x50, direction=6, tier=3)
            f.call("D8Farore_Follow", long_return=True)
            self.assertTrue(f.get(WRAM_FLAGS) & FLAG_REJ_OFFAXIS)
            self.assertFalse(f.get(WRAM_STATE) & STATE_BELL_LATCHED)

            # 5c. Weak Tier 1 blast aimed straight through open louvers
            f.put(0x012E, 0x00)
            f.put(WRAM_STATE, f.get(WRAM_STATE) & ~STATE_FLUTTER)
            _set_gust_blast(f, wave_x=BASE_X + 0xB0, wave_y=BASE_Y + 0x78, direction=6, tier=1)
            f.call("D8Farore_Follow", long_return=True)
            self.assertTrue(f.get(WRAM_FLAGS) & FLAG_REJ_WEAK)
            self.assertTrue(f.get(WRAM_STATE) & STATE_FLUTTER)
            self.assertFalse(f.get(WRAM_STATE) & STATE_BELL_LATCHED)
            self.assertEqual(f.get(0x012E), 0x09)
            self.assertEqual(f.get(0x0468), 1)
            # Both characters stay untouched for another try
            self.assertEqual((f.get(0x22) | (f.get(0x23) << 8), f.get(0x20) | (f.get(0x21) << 8)),
                             (BASE_X + 0x78, BASE_Y + 0x80))
            self.assertEqual(_pos(f, 6), (BASE_X + 0xC0, BASE_Y + 0x78))

            # 6. Approaching charged Tier 2 blast before louver & inside louver gap -> no false reject
            f.put(WRAM_STATE, f.get(WRAM_STATE) & ~STATE_FLUTTER)
            for wx in (BASE_X + 0x78, BASE_X + 0x8C, BASE_X + 0x9C):
                _set_gust_blast(f, wave_x=wx, wave_y=BASE_Y + 0x78, direction=6, tier=2)
                f.call("D8Farore_Follow", long_return=True)
                self.assertEqual(f.get(WRAM_FLAGS) & (FLAG_REJ_CLOSED | FLAG_REJ_WEAK | FLAG_REJ_OFFAXIS), 0)
                self.assertFalse(f.get(WRAM_STATE) & STATE_BELL_LATCHED)

            # 7. Charged Tier 2 Eastward blast reaches brass bell ($0EB0) -> RING & LATCH!
            f.put(0x012F, 0x00)
            _set_gust_blast(f, wave_x=BASE_X + 0xB0, wave_y=BASE_Y + 0x78, direction=6, tier=2)
            f.call("D8Farore_Follow", long_return=True)
            self.assertTrue(f.get(WRAM_FLAGS) & FLAG_BELL_HIT)
            self.assertTrue(f.get(WRAM_STATE) & STATE_BELL_LATCHED)
            self.assertTrue(f.get(WRAM_STATE) & STATE_GATE_OPEN)
            self.assertFalse(f.get(WRAM_STATE) & STATE_FLUTTER)
            self.assertEqual(f.get(WRAM_ANIM_TMR), 0x3C)
            self.assertEqual(f.get(0x012F), 0x1B, "Bell ring chime SFX expected")
            self.assertTrue(f.get(0x0403) & 0x20, "Live room flag $0403 bit 5 must be set")
            self.assertTrue(f.get(GARRISON_SRAM_HI) & 0x02, "OOSR v2 SRAM room flag $7EF32F bit 1 must be set")
            self.assertEqual((f.get(0x0468), f.get(0x068E), f.get(0x0690)), (0, 0, 0))
            self.assertEqual((f.get(0x11), f.get(0x0466)), (0x05, 0x01))

            f.call("D8Farore_IsHoldingPlate", long_return=True)
            self.assertTrue(f.cpu.c, "Bell latched must satisfy RoomTag $24 gate query")

            # 8. Farore swaps back & steps OFF treadle -> louvers shut, bell & gate STAY LATCHED!
            f.put(0x11, 0x00)
            f.put(GUST_STATE, 0x00)
            f.put(SWAP_ACTIVE, 0x01)
            f.put(CURRENT_MASK, 0x0A)
            f.put(HOLD_ACTIVE, 0x00)
            f.word(0x22, BASE_X + 0xC0)
            f.word(0x20, BASE_Y + 0x98)
            f.put(0x012F, 0x00)
            f.call("D8Farore_SyncFromPlayable", long_return=True)
            self.assertFalse(f.get(WRAM_STATE) & STATE_LOUVERS_OPEN)
            self.assertEqual(f.get(0x012F), 0x2C, "Louvers knock shut when Farore steps off")
            self.assertTrue(f.get(WRAM_STATE) & STATE_BELL_LATCHED, "Bell must stay latched!")
            self.assertTrue(f.get(WRAM_STATE) & STATE_GATE_OPEN, "Gate must stay unlocked!")
            f.call("GarrisonBell_IsBellLatched", long_return=True)
            self.assertTrue(f.cpu.c)

            # 9. Swap back to Link with Farore off treadle -> 60 frames must NEVER teleport her across louvers
            f.put(SWAP_ACTIVE, 0x00)
            f.put(CURRENT_MASK, 0x00)
            f.word(0x22, BASE_X + 0x78)
            f.word(0x20, BASE_Y + 0x80)
            f.put(0x0D16, (BASE_X + 0xC0) & 0xFF)
            f.put(0x0D36, (BASE_X + 0xC0) >> 8)
            f.put(0x0D06, (BASE_Y + 0x98) & 0xFF)
            f.put(0x0D26, (BASE_Y + 0x98) >> 8)
            for _ in range(60):
                f.call("D8Farore_Follow", long_return=True)
            self.assertEqual(_pos(f, 6), (BASE_X + 0xC0, BASE_Y + 0x98))
            self.assertTrue(f.get(WRAM_STATE) & STATE_BELL_LATCHED)
        finally:
            f.close()

    def test_room_exit_save_reopen_persistence_and_accessible_reset(self) -> None:
        f = self._fixture()
        try:
            _setup_garrison_room(f)
            _stage_companion(f, slot=6, room=GARRISON_ROOM, x=BASE_X + 0xC0, y=BASE_Y + 0x78, placed=1)
            f.cpu.x = 6
            # Simulate already-rung bell in room
            f.put(WRAM_STATE, STATE_INIT | STATE_LOUVERS_OPEN | STATE_BELL_LATCHED | STATE_GATE_OPEN)
            f.put(WRAM_ROOM_LO, GARRISON_ROOM & 0xFF)
            f.put(WRAM_ANIM_TMR, 0x20)
            f.put(0x0403, 0x20)
            f.put(GARRISON_SRAM_HI, 0x02)

            # 1. Leave room to $0010 -> OnTransitionWait clears transient WRAM, preserves SRAM flag
            f.word(0xA0, 0x0010)
            f.put(0x11, 0x02)
            f.call("D8Farore_OnTransitionWait", long_return=True)
            self.assertEqual(f.get(WRAM_STATE), 0x00)
            self.assertEqual(f.get(WRAM_ANIM_TMR), 0x00)
            self.assertEqual(f.get(WRAM_ROOM_LO), 0xFF)
            self.assertEqual(f.get(GARRISON_SRAM_HI), 0x02, "SRAM persistence bit must survive exit")

            # 2. Simulate save & reopen: clear ALL volatile WRAM and live $0403, keep ONLY SRAM bit
            _setup_garrison_room(f)
            f.put(GARRISON_SRAM_HI, 0x02)
            _stage_companion(f, slot=6, room=GARRISON_ROOM, x=0, y=0, placed=0)
            f.call("D8Farore_Follow", long_return=True)
            self.assertTrue(f.get(WRAM_STATE) & STATE_BELL_LATCHED, "Save reopen must restore latched bell")
            self.assertTrue(f.get(WRAM_STATE) & STATE_GATE_OPEN)
            self.assertTrue(f.get(0x0403) & 0x20)
            self.assertEqual((f.get(0x0468), f.get(0x068E), f.get(0x0690), f.get(0x0466)), (0, 0, 0, 1))
            self.assertEqual(f.get(0x11), 0x05, "Closed trap shutters must fire $11=$05 on persisted re-entry")
            self.assertEqual(_pos(f, 6), (BASE_X + 0xC0, BASE_Y + 0x98))

            # If shutters are already open (0,0,0), persisted re-entry must NOT re-trigger $11=$05
            _setup_garrison_room(f)
            f.put(0x0468, 0x00)
            f.put(0x068E, 0x00)
            f.put(0x0690, 0x00)
            f.put(GARRISON_SRAM_HI, 0x02)
            _stage_companion(f, slot=6, room=GARRISON_ROOM, x=0, y=0, placed=0)
            f.call("D8Farore_Follow", long_return=True)
            self.assertEqual(f.get(0x11), 0x00, "Already-open shutters must not re-fire $11=$05")

            # 3. Accessible-ground reset while swapped into Playable Farore (unlatched case)
            _setup_garrison_room(f)
            _stage_companion(f, slot=6, room=GARRISON_ROOM, x=BASE_X + 0x50, y=BASE_Y + 0x50, placed=1, floor=1)
            f.put(SWAP_ACTIVE, 0x01)
            f.put(SWAP_SAVED_MASK, 0x00)
            f.put(SWAP_SAVED_GFX, 0x00)
            f.put(CURRENT_MASK, 0x0A)
            f.put(LINK_GFX, 0x61)
            f.put(HOLD_ACTIVE, 0x01)
            f.put(0xEE, 0x01)
            f.word(0x22, BASE_X + 0xF0)
            f.word(0x20, BASE_Y + 0x40)
            f.put(WRAM_STATE, STATE_INIT | STATE_LOUVERS_OPEN | STATE_FLUTTER)
            f.cpu.x = 6
            f.call("GarrisonBell_ResetToAccessibleGround", long_return=True)

            self.assertEqual(f.get(SWAP_ACTIVE), 0x00, "Reset must restore Link form cleanly")
            self.assertEqual(f.get(CURRENT_MASK), 0x00)
            # Real ResetToLinkGraphics restores $BC=$10 (vanilla Link bank); standalone stub leaves saved $00.
            self.assertIn(f.get(LINK_GFX), (0x00, 0x10))
            self.assertEqual(f.get(0xEE), 0x00)
            self.assertEqual(f.get(0x2F), 0x06)
            self.assertEqual((f.get(0x22) | (f.get(0x23) << 8), f.get(0x20) | (f.get(0x21) << 8)),
                             (BASE_X + 0x78, BASE_Y + 0x80))
            self.assertEqual(_pos(f, 6), (BASE_X + 0xC0, BASE_Y + 0x98))
            self.assertEqual(f.get(0x0F26), 0x00)  # SprFloor = 0
            self.assertEqual(f.get(0x0F76), 0x00)  # SprHeight = 0
            self.assertEqual(f.get(HOLD_ACTIVE), 0x00)
            self.assertEqual(f.get(WRAM_STATE), STATE_INIT)
            self.assertEqual(f.get(WRAM_FLAGS), FLAG_RESET_DONE)

            # 4. Accessible-ground reset AFTER bell rung preserves BellLatched & GateOpen
            f.put(GARRISON_SRAM_HI, 0x02)
            f.call("GarrisonBell_ResetToAccessibleGround", long_return=True)
            self.assertEqual(f.get(WRAM_STATE), STATE_INIT | STATE_BELL_LATCHED | STATE_GATE_OPEN)
            self.assertTrue(f.get(0x0403) & 0x20)
        finally:
            f.close()

    def test_d8_tower_regression_negative_control(self) -> None:
        f = self._fixture()
        try:
            # D8 Room $0091: Farore follow, plate auto-latch, IsHoldingPlate, and Garrison WRAM untouched
            _setup_d8_room(f, room=0x0091, link_x=0x140, link_y=0x100)
            _stage_companion(f, slot=6, room=0x0091, x=0x100, y=0x100, placed=1)
            f.put(WRAM_STATE, 0x00)
            f.put(WRAM_FLAGS, 0x00)
            f.cpu.x = 6
            f.cpu.db = 0x30
            f.call("D8Farore_Follow", long_return=True)
            self.assertEqual(_pos(f, 6), (0x102, 0x100), "D8 catch-up movement must remain unchanged")
            self.assertEqual(f.get(WRAM_STATE), 0x00, "D8 must never mutate GarrisonBell WRAM")
            self.assertEqual(f.get(WRAM_FLAGS), 0x00)

            # Even at Garrison treadle local coords ($C0,$78), D8 CheckPlateAutoLatch MUST still require plate tile
            _stage_companion(f, slot=6, room=0x0091, x=0x02C0, y=0x1278, placed=1)
            f.tile = lambda x, y: 0x00
            f.cpu.y = 6
            f.call("D8Farore_CheckPlateAutoLatch", long_return=True)
            self.assertFalse(f.cpu.c, "D8 plain floor must NOT trigger Garrison treadle box")

            # On D8 plate tile $24 -> auto-latches and IsHoldingPlate returns C=1
            f.tile = lambda x, y: 0x24
            f.cpu.y = 6
            f.call("D8Farore_CheckPlateAutoLatch", long_return=True)
            self.assertTrue(f.cpu.c)
            self.assertEqual(f.get(HOLD_ACTIVE), 1)
            f.call("D8Farore_IsHoldingPlate", long_return=True)
            self.assertTrue(f.cpu.c)
            self.assertEqual(f.get(WRAM_STATE), 0x00)

            # Garrison swap-back OFF treadle on plain floor returns C=0 and knocks louvers shut
            _setup_garrison_room(f)
            f.tile = lambda x, y: 0x00
            _stage_companion(f, slot=6, room=GARRISON_ROOM, x=BASE_X + 0xC0, y=BASE_Y + 0x98, placed=1)
            f.put(WRAM_STATE, STATE_INIT | STATE_LOUVERS_OPEN)
            f.put(0x012F, 0x00)
            f.cpu.y = 6
            f.call("D8Farore_CheckPlateAutoLatch", long_return=True)
            self.assertFalse(f.cpu.c)
            self.assertFalse(f.get(WRAM_STATE) & STATE_LOUVERS_OPEN)
            self.assertEqual(f.get(0x012F), 0x2C)
        finally:
            f.close()

    def test_draw_member_gate_garrison_vs_d8_and_nonmember(self) -> None:
        f = self._fixture()
        try:
            # Garrison $0147 -> D8Farore_Draw allocates OAM & renders Head+Body
            _setup_garrison_room(f)
            _stage_companion(f, slot=6, room=GARRISON_ROOM, x=BASE_X + 0xC0, y=BASE_Y + 0x98, placed=1)
            f.word(0xE2, BASE_X)
            f.word(0xE8, BASE_Y + 0x10)
            f.put(0x90, 0x00)
            f.put(0x91, 0x08)
            f.put(0x92, 0x00)
            f.put(0x93, 0x0A)
            f.cpu.x = 6
            f.alloc_calls = 0
            f.call("D8Farore_Draw", long_return=True)
            self.assertEqual(f.alloc_calls, 1, "Garrison $0147 must draw companion Farore / Parked Link")

            # D5 Glacia Estate Boss Drop $00AD ($040C=$12) -> D8Farore_Draw MUST stay 100% inert!
            _setup_garrison_room(f, dungeon_id=0x12)
            f.word(0xA0, 0x00AD)
            f.alloc_calls = 0
            f.call("D8Farore_Draw", long_return=True)
            self.assertEqual(f.alloc_calls, 0, "D5 Glacia $00AD must NOT draw Farore!")

            # Ordinary room $0020 -> D8Farore_Draw does nothing
            _setup_garrison_room(f)
            f.word(0xA0, 0x0020)
            f.alloc_calls = 0
            f.call("D8Farore_Draw", long_return=True)
            self.assertEqual(f.alloc_calls, 0, "Non-member room $0020 must NOT draw D8/Garrison Farore")

            # D8 boss room $0096 -> D8Farore_Draw stays hidden
            _setup_d8_room(f, room=0x0096)
            f.alloc_calls = 0
            f.call("D8Farore_Draw", long_return=True)
            self.assertEqual(f.alloc_calls, 0, "D8 boss room $0096 must stay hidden")
        finally:
            f.close()

    def test_live_rom_full_path_stage_frame_gfx_swap_and_reset(self) -> None:
        """Full live-ROM path proof (breaker P0-1): D8Farore_IsMember -> HeaderPalette ->
        D8Farore_Stage -> D8Farore_Prep -> D8Farore_Frame (NO bypass!) ->
        FaroreSwap_FrameTick (L-press swap to Farore) -> treadle -> L-press swap back ->
        D8Farore_Frame -> Gust Jar bell latch -> OnTransitionWait ($11=$06 reset caller).
        """
        if not self.using_full_rom:
            # Verify source wiring in standalone mode; full 65816 execution runs under OOS_TEST_ROM.
            gfx_src = (ROOT / "Sprites/NPCs/farore_d8_graphics.asm").read_text(encoding="utf-8")
            comp_src = (ROOT / "Sprites/NPCs/farore_d8_companion.asm").read_text(encoding="utf-8")
            form_src = (ROOT / "Masks/farore_form.asm").read_text(encoding="utf-8")
            bell_src = (ROOT / "Dungeons/garrison_wind_bell.asm").read_text(encoding="utf-8")
            self.assertIn("JSL GarrisonBell_IsRoom : BCS .yes", gfx_src)
            self.assertIn("CMP.w #!GarrisonBell_Room : BEQ .follow", comp_src)
            self.assertIn("JSL D8Farore_IsPartnerAllowlisted : BCS .yes", form_src)
            self.assertIn("JSL GarrisonBell_ResetToAccessibleGround", bell_src)
            return

        f = self._fixture()
        try:
            # Stub PPU/DMA-touching transform helpers so real Masks/farore_form.asm executes cleanly.
            noop_stubs = {
                self.labels["PlayerTransform"],
                self.labels["Palette_ArmorAndGloves"],
                self.labels["ResetToLinkGraphics"],
            }

            def _run_with_noop(limit: int = 200000):
                steps = 0
                while steps < limit:
                    pc = (f.cpu.k << 16) | f.cpu.pc
                    if pc in noop_stubs:
                        # Execute RTL manually (pull 24-bit return address + 1)
                        sp = f.cpu.sp
                        lo = f.ram[(sp + 1) & 0xFFFF]
                        hi = f.ram[(sp + 2) & 0xFFFF]
                        bank = f.ram[(sp + 3) & 0xFFFF]
                        f.cpu.sp = (sp + 3) & 0xFFFF
                        ret = ((hi << 8) | lo) + 1
                        f.cpu.k = bank
                        f.cpu.pc = ret & 0xFFFF
                        steps += 1
                        continue
                    if pc in f.stubs or pc == 0x00FFF0:
                        break
                    f.lib.cpu_runOpcode(f.p)
                    steps += 1

            # 1. Enter Room $00AD ($040C = $26 Garrison interior): verify D8Farore_IsMember + HeaderPalette
            _setup_garrison_room(f, dungeon_id=0x26)
            f.word(0x048E, GARRISON_ROOM)
            f.call("D8Farore_IsMember", long_return=True)
            self.assertTrue(f.cpu.c, "D8Farore_IsMember must return C=1 in Garrison $00AD")

            # Verify D8Farore_Presence returns 1 (follow/active) for $00AD (M=16 entry ABI)
            sp = f.cpu.sp
            f.ram[sp] = 0x00
            f.ram[sp - 1] = 0xFF
            f.ram[sp - 2] = 0xEF
            f.cpu.sp = (sp - 3) & 0xFFFF
            paddr = self.labels["D8Farore_Presence"]
            f.cpu.k = paddr >> 16
            f.cpu.pc = paddr & 0xFFFF
            f.cpu.a = GARRISON_ROOM
            f.cpu.mf = False
            f.cpu.xf = True
            _run_with_noop()
            self.assertEqual(f.cpu.a & 0xFF, 0x01, "D8Farore_Presence must return 1 in $00AD")

            # 2. D8Farore_Stage spawns Sprite_Farore ($73, Subtype $D8) in slot $02
            f.put(0x02, 0x02)
            f.call("D8Farore_Stage", long_return=True)
            self.assertEqual(f.get(0x02), 0x03, "D8Farore_Stage must advance slot counter $02")
            slot = 2
            self.assertEqual(f.get(0x0DD0 + slot), 0x08)
            self.assertEqual(f.get(0x0E20 + slot), 0x73)
            self.assertEqual(f.get(0x0E30 + slot), 0xD8)

            # 3. D8Farore_Prep initializes slot and transitions to live state 9
            f.cpu.x = slot
            f.call("D8Farore_Prep", x=slot, long_return=True)
            f.put(0x0DD0 + slot, 0x09)

            # 4. Real D8Farore_Frame (NOT bypassed!) keeps Farore alive & stages her on East gallery!
            f.call("D8Farore_Frame", x=slot, long_return=True)
            self.assertTrue(f.cpu.c, "D8Farore_Frame must return C=1 (draw) in $0147")
            self.assertEqual(f.get(0x0DD0 + slot), 0x09, "D8Farore_Frame must NOT delete Farore on frame 1")
            self.assertEqual(f.get(0x0DB0 + slot), 0x01, "SprMiscB must be placed")
            self.assertEqual(_pos(f, slot), (BASE_X + 0xC0, BASE_Y + 0x98))

            # 5. Real Masks/farore_form.asm L-swap (`FaroreSwap_FrameTick`) activates Playable Farore!
            f.put(0x7F5F71, 0x00)  # Cooldown = 0
            f.put(0x7F5F7B, 0x00)  # InputPrev = 0
            f.put(0xF6, 0x20)      # Rising-edge L button
            # Run FaroreSwap_FrameTick via manual step loop that handles noop_stubs
            sp = f.cpu.sp
            f.ram[sp] = 0x00
            f.ram[sp - 1] = 0xFF
            f.ram[sp - 2] = 0xEF
            f.cpu.sp = (sp - 3) & 0xFFFF
            addr = self.labels["FaroreSwap_FrameTick"]
            f.cpu.k = addr >> 16
            f.cpu.pc = addr & 0xFFFF
            f.cpu.mf = True
            f.cpu.xf = True
            _run_with_noop()
            self.assertEqual(f.get(SWAP_ACTIVE), 0x01, "L-press in $0147 must swap to Playable Farore")
            self.assertEqual(f.get(CURRENT_MASK), 0x0A)
            self.assertEqual((f.get(0x22) | (f.get(0x23) << 8), f.get(0x20) | (f.get(0x21) << 8)),
                             (BASE_X + 0xC0, BASE_Y + 0x98))
            self.assertEqual(_pos(f, slot), (BASE_X + 0x78, BASE_Y + 0x80))

            # 6. Walk Playable Farore onto treadle -> D8Farore_SyncFromPlayable opens louvers
            f.word(0x20, BASE_Y + 0x78)
            f.call("D8Farore_SyncFromPlayable", x=slot, long_return=True)
            self.assertTrue(f.get(WRAM_STATE) & STATE_LOUVERS_OPEN)

            # 7. Real L-press swap BACK to Link via FaroreSwap_FrameTick -> auto-latches HoldActive!
            f.put(0x7F5F71, 0x00)
            f.put(0x7F5F7B, 0x00)
            f.put(0xF6, 0x20)
            sp = f.cpu.sp
            f.ram[sp] = 0x00
            f.ram[sp - 1] = 0xFF
            f.ram[sp - 2] = 0xEF
            f.cpu.sp = (sp - 3) & 0xFFFF
            f.cpu.k = addr >> 16
            f.cpu.pc = addr & 0xFFFF
            f.cpu.mf = True
            f.cpu.xf = True
            _run_with_noop()
            self.assertEqual(f.get(SWAP_ACTIVE), 0x00, "Second L-press must restore Link")
            self.assertEqual(f.get(HOLD_ACTIVE), 0x01, "Farore on treadle must auto-latch on swap back")
            self.assertTrue(f.get(WRAM_STATE) & STATE_LOUVERS_OPEN)

            # 8. Real D8Farore_Frame with charged Eastward Gust Jar blast latches bell!
            _set_gust_blast(f, wave_x=BASE_X + 0xB0, wave_y=BASE_Y + 0x78, direction=6, tier=2)
            f.call("D8Farore_Frame", x=slot, long_return=True)
            self.assertTrue(f.get(WRAM_STATE) & STATE_BELL_LATCHED)
            self.assertTrue(f.get(0x0403) & 0x20)
            self.assertTrue(f.get(GARRISON_SRAM_HI) & 0x02)

            # 8b. Prove D8Farore_Draw ACTUALLY emits JSL GarrisonBell_DrawVisuals in compiled ROM!
            draw_start = self.labels["D8Farore_Draw"]
            draw_pc = (((draw_start >> 16) & 0x7F) << 15) | (draw_start & 0x7FFF)
            vis_addr = self.labels["GarrisonBell_DrawVisuals"]
            jsl_bytes = bytes([0x22, vis_addr & 0xFF, (vis_addr >> 8) & 0xFF, (vis_addr >> 16) & 0xFF])
            self.assertIn(
                jsl_bytes,
                self.rom[draw_pc : draw_pc + 0xE0],
                "Compiled D8Farore_Draw must emit JSL GarrisonBell_DrawVisuals!",
            )

            # 8c. Bank $61 GarrisonBell_DrawVisuals OAM proof through REAL OAM_AllocateFromRegionB ($0DBA84)
            f.word(0xE2, BASE_X)
            f.word(0xE8, BASE_Y + 0x10)
            f.word(0x00, 0x1234)
            f.word(0x02, 0x5678)
            f.word(0x90, 0x0820)
            f.word(0x92, 0x0A28)
            f.put(WRAM_ANIM_TMR, 0x00)
            f.call("GarrisonBell_DrawVisuals", long_return=True)
            self.assertEqual(f.get(0x0802), 0xC4, "Open louver upper tile must be $C4")
            self.assertEqual(f.get(0x0806), 0xC4, "Open louver lower tile must be $C4")
            self.assertEqual(f.get(0x080A), 0xC6, "Idle ribbon tile must be $C6")
            self.assertEqual(f.get(0x080C), 0xC2, "Latched bell X must cant +2px East ($C2)")
            self.assertEqual(f.get(0x080E), 0xC0, "Brass bell tile must be $C0")
            self.assertEqual(f.get(0x080F), 0x63, "Latched bell must be canted/H-flipped ($63)")
            self.assertEqual(f.get(0x00) | (f.get(0x01) << 8), 0x1234, "DP $00 preserved for shadow")
            self.assertEqual(f.get(0x90) | (f.get(0x91) << 8), 0x0820, "DP $90 preserved for shadow")

            # Shut louvers + Fluttering ribbon check (second Region B alloc -> $0810..$081F)
            f.put(WRAM_STATE, STATE_INIT | STATE_FLUTTER)
            f.put(WRAM_ANIM_TMR, 0x0C)
            f.call("GarrisonBell_DrawVisuals", long_return=True)
            self.assertEqual(f.get(0x0812), 0xC2, "Shut louver tile must be $C2")
            self.assertEqual(f.get(0x0818), 0x8E, "Fluttering ribbon X must shift +2px ($8E)")
            self.assertEqual(f.get(0x081A), 0xC8, "Fluttering ribbon tile must be $C8")
            self.assertEqual(f.get(0x081C), 0xC0, "Idle unlatched bell X must be $C0")
            self.assertEqual(f.get(0x081F), 0x23, "Idle unlatched bell attr must be $23")
            f.put(WRAM_STATE, STATE_INIT | STATE_LOUVERS_OPEN | STATE_BELL_LATCHED | STATE_GATE_OPEN)

            # 8c. D5 Glacia $00AD negative control on real live ROM!
            _setup_garrison_room(f, dungeon_id=0x12)
            f.word(0xA0, 0x00AD)
            f.word(0x048E, 0x00AD)
            f.call("D8Farore_IsMember", long_return=True)
            self.assertFalse(f.cpu.c, "Live ROM D8Farore_IsMember must be C=0 in D5 $00AD!")
            _setup_garrison_room(f, dungeon_id=0x26)
            f.word(0x048E, GARRISON_ROOM)
            f.put(GARRISON_SRAM_HI, 0x02)

            # 9. Doorway wipes ($0F) & stairs ($06/$08) must NEVER teleport Link ($20/$22)
            for non_reset_submod in (0x0F, 0x06, 0x07, 0x08):
                f.put(0x11, non_reset_submod)
                f.word(0x22, BASE_X + 0x44)
                f.word(0x20, BASE_Y + 0xCC)
                f.put(WRAM_FLAGS, 0x00)
                f.call("D8Farore_OnTransitionWait", x=slot, long_return=True)
                self.assertEqual(
                    (f.get(0x22) | (f.get(0x23) << 8), f.get(0x20) | (f.get(0x21) << 8)),
                    (BASE_X + 0x44, BASE_Y + 0xCC),
                    f"Submodule ${non_reset_submod:02X} must NOT overwrite Link's coords",
                )
                self.assertEqual(f.get(WRAM_FLAGS) & FLAG_RESET_DONE, 0)

            # 10. Real ROM caller for GarrisonBell_ResetToAccessibleGround via Module07_14 ($11=$14)
            # Breaker P0-1 regression proof: pit fall while Playable Farore is active MUST restore
            # Farore SP-6 ($7EC4C2), Link OBJ Page 0, Link SP-7 ($7EC4E2), and arm CGRAM upload ($15!=0)!
            f.put(0x11, 0x14)
            f.put(SWAP_ACTIVE, 0x01)
            f.put(0x7F5F76, 0x00)  # SavedMask = Link
            f.put(0x7F5F77, 0x00)  # SavedGfx = Link
            f.put(0x15, 0x00)      # CGRAM upload flag clear before reset
            f.word(0x7EC4C2, 0x55AA)
            f.word(0x7EC4E2, 0x66BB)
            f.word(0x22, BASE_X + 0xF0)
            f.word(0x20, BASE_Y + 0x40)
            f.call("D8Farore_OnTransitionWait", x=slot, long_return=True)
            self.assertEqual(f.get(WRAM_FLAGS), FLAG_RESET_DONE)
            self.assertEqual(f.get(SWAP_ACTIVE), 0x00, "Pit fall must clear FaroreSwap_Active")
            self.assertNotEqual(f.get(0x15), 0x00, "Pit fall as Farore must trigger CGRAM upload ($15!=0)")
            self.assertNotEqual(
                f.get(0x7EC4C2) | (f.get(0x7EC4C3) << 8),
                0x55AA,
                "Pit fall as Farore must restore Farore SP-6 aux palette",
            )
            self.assertNotEqual(
                f.get(0x7EC4E2) | (f.get(0x7EC4E3) << 8),
                0x66BB,
                "Pit fall as Farore must restore Link SP-7 aux palette",
            )
            self.assertEqual((f.get(0x22) | (f.get(0x23) << 8), f.get(0x20) | (f.get(0x21) << 8)),
                             (BASE_X + 0x78, BASE_Y + 0x80))
            self.assertEqual(_pos(f, slot), (BASE_X + 0xC0, BASE_Y + 0x98))
            self.assertTrue(f.get(WRAM_STATE) & STATE_BELL_LATCHED, "Reset must preserve latched bell")

            # 11. Breaker P1-2 regression proof: re-entering SOLVED $0147 clears $0468 & flags $068C
            # BEFORE Underworld_LoadDoors draws 0x18 shutters -> N0 draws OPEN on scroll, 0 $11=$05 freeze!
            f.put(0x11, 0x00)
            f.put(WRAM_STATE, 0x00)
            f.word(0x0403, 0x0000)
            f.put(GARRISON_SRAM_HI, 0x02)
            f.word(0x0468, 0x0001)
            f.word(0x068E, 0x0000)
            f.word(0x0690, 0x0000)
            f.word(0x068C, 0x0000)
            f.word(0x1980, 0x0018)
            def _call_m16x16(sym_name: str, x_val: int = 0, y_val: int = 0) -> None:
                sp = f.cpu.sp
                f.ram[sp] = 0x00
                f.ram[sp - 1] = 0xFF
                f.ram[sp - 2] = 0xEF
                f.cpu.sp = (sp - 3) & 0xFFFF
                caddr = self.labels[sym_name]
                f.cpu.k = caddr >> 16
                f.cpu.pc = caddr & 0xFFFF
                f.cpu.x = x_val
                f.cpu.y = y_val
                f.cpu.db = 0x00
                f.cpu.mf = False
                f.cpu.xf = False
                _run_with_noop()

            _call_m16x16("RoomState_InitShutters")
            self.assertEqual(f.get(0x0468) | (f.get(0x0469) << 8), 0x0000,
                             "Solved $0147 RoomState_InitShutters must clear $0468 before LoadDoors")
            _call_m16x16("RoomState_FlagSolvedShutter", x_val=0, y_val=0)
            self.assertNotEqual(f.get(0x068C) | (f.get(0x068D) << 8), 0x0000,
                                "Solved $0147 RoomState_FlagSolvedShutter must flag N0 0x18 open in $068C")
            f.cpu.mf = True
            f.cpu.xf = True
            f.call("D8Farore_Frame", x=slot, long_return=True)
            self.assertEqual(f.get(0x11), 0x00,
                             "Solved $0147 re-entry must NOT trigger $11=$05 shutter-slam freeze")

            # 12. OOSR v2 cardinal door proof ($0147 N0 -> $0148 S6 and $0148 S6 -> $0147 N0)
            def _call_cardinal(room_id: int, quad_x: int, quad_y: int, direction: int, xh: int, yh: int):
                f.word(0xA0, room_id)
                f.word(0x048E, room_id)
                f.put(0xA9, quad_x)
                f.put(0xAA, quad_y)
                f.put(0x23, xh)
                f.put(0xE3, xh)
                f.put(0x21, yh)
                f.put(0xE9, yh)
                sp = f.cpu.sp
                f.ram[sp] = 0x00
                f.ram[sp - 1] = 0xFF
                f.ram[sp - 2] = 0xEF
                f.cpu.sp = (sp - 3) & 0xFFFF
                caddr = self.labels["OOSR_ResolveCardinalDoor"]
                f.cpu.k = caddr >> 16
                f.cpu.pc = caddr & 0xFFFF
                f.cpu.a = direction
                f.cpu.db = 0x02
                f.cpu.mf = True
                f.cpu.xf = True
                _run_with_noop()
                return f.get(0xA0) | (f.get(0xA1) << 8), f.get(0x23), f.get(0x21)

            dst_n, xh_n, yh_n = _call_cardinal(GARRISON_ROOM, 0, 0, 3, 0x0E, 0x28)
            self.assertEqual(dst_n, GARRISON_VAULT_ROOM, "$0147 N0 must resolve to $0148 (v2 ExtHeaderPtrs)")
            self.assertEqual((xh_n, yh_n), (0x10, 0x2A), "$0147 N0 -> $0148 camera X/Y shift must be (+2, +2)")

            dst_s, xh_s, yh_s = _call_cardinal(GARRISON_VAULT_ROOM, 0, 2, 2, 0x10, 0x2A)
            self.assertEqual(dst_s, GARRISON_ROOM, "$0148 S6 must resolve back to $0147 (v2 ExtHeaderPtrs)")
            self.assertEqual((xh_s, yh_s), (0x0E, 0x28), "$0148 S6 -> $0147 camera X/Y shift must be (-2, -2)")

            # Verify Ent $8B NW-quad ScrollEdge ($0F:8658 -> PC $078658) is [R,R,R,R+1] = 28 28 28 29 0E 0E 0E 0F
            self.assertEqual(
                self.rom[0x078658:0x078660],
                bytes([0x28, 0x28, 0x28, 0x29, 0x0E, 0x0E, 0x0E, 0x0F]),
                "Ent $8B ScrollEdge must be NW-quad ($28,$28,$28,$29,$0E,$0E,$0E,$0F)",
            )
        finally:
            f.close()


if __name__ == "__main__":
    unittest.main()
