#!/usr/bin/env python3
"""Twin Cloud Mantas ($C3, Room $0096) OAM budget guard (CPU harness test, not play).

Runs the real assembled boss code (same harness and ROM builder as
test_twin_cloud_mantas.py) for many frames with the AI free-running, while periodically
forcing Mother/Gale states, armor masks, ride states and bolt/vortex/eclipse timers, and
checks every frame against the SNES sprite limits:

  * 128 OAM entries total (boss Region A $0800..$087F = 32 slots + Region B $09D0..$09FF = 12)
  * 32 slivers per scanline policy (hardware cap 34), counting Link as two stacked 16x16 pieces

J-01 (Justin promo review, 2026-12-14) reported "general OAM issues" from the Dec 2 build.
The Dec 6 Gale Dive fix (e9f348bb7) already brought the known overflow under the cap; this
guard keeps the whole fight under it.
"""
from __future__ import annotations

import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "Tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "Tests"))

import test_twin_cloud_mantas as tcm  # noqa: E402

REGIONS = ((0x0800, 0x0A00, 32), (0x09D0, 0x0A74, 12))
MAX_LINE_SLIVERS = 32  # repo policy for the boss alone
HW_LINE_SLIVERS = 34  # SNES hardware cap, boss + Link
MAX_BOSS_ENTRIES = 44  # 32 Region-A + 12 Region-B slots
MAX_TOTAL_ENTRIES_WITH_LINK = 128
CAM_X = 0x0C00
CAM_Y = 0x1200
FRAMES_PER_SEED = 700
SEEDS = (1, 2)


class TestMantaOamBudget(unittest.TestCase):
    # Reuse the mantas harness builder and helpers without re-running its tests.
    make = tcm.TestTwinCloudMantas.make
    _put16 = tcm.TestTwinCloudMantas._put16
    _get16 = tcm.TestTwinCloudMantas._get16
    _tick_boss = tcm.TestTwinCloudMantas._tick_boss

    @classmethod
    def setUpClass(cls) -> None:
        cls.rom, cls.labels = tcm._build_mantas_test_rom()

    def _setup_fight(self):
        h = self.make()
        h.put(tcm.GAMEMODE, 0x07)
        h.put(tcm.SUBMODULE, 0x00)
        h.put(tcm.INDOORS, 0x01)
        h.put(tcm.ROOM_LO, 0x96)
        h.put(tcm.ROOM_HI, 0x00)
        h.put(tcm.SPR_STATE + 0, 0x09)
        h.put(tcm.SPR_XL + 0, 0x00)
        h.put(tcm.SPR_XH + 0, 0x0D)
        h.put(tcm.SPR_YL + 0, 0x00)
        h.put(tcm.SPR_YH + 0, 0x13)
        h.put(tcm.CURRENT_HP, 0x20)
        h.put(tcm.MIRROR_SHIELD, 0x03)
        h.call_jsl("Sprite_D8Boss_Prep", x=0)
        h.put(tcm.MANTA_INTRO_STEP, 5)
        h.put(tcm.SPR_ACTION + 0, 2)  # !MACT_Combat
        self._tick_boss(h, 1)
        self._put16(h, 0x00E2, CAM_X)
        self._put16(h, 0x00E8, CAM_Y)
        self._put16(h, tcm.MANTA_ORIGIN_X, CAM_X)
        self._put16(h, tcm.MANTA_ORIGIN_Y, CAM_Y)
        h.put(tcm.MANTA_HP + 0, 6)
        h.put(tcm.MANTA_HP + 1, 6)
        return h

    def _frame(self, h, frame: int, link: tuple[int, int]):
        """One game frame (PreLinkOam + boss); returns (boss entries, peak slivers, line, entries incl. Link)."""
        h.put(tcm.FRAME_CTR, frame & 0xFF)
        h.put(0x0FE2, 0xD0)
        h.put(0x0FE3, 0x01)
        for off in range(0x0800, 0x0880, 4):
            h.put(off + 1, 0xF0)
        for off in range(0x09D0, 0x0A00, 4):
            h.put(off + 1, 0xF0)
        h.call_jsl("Manta_PreLinkOam_Long", x=0)
        h.call_jsl("Sprite_D8Boss_Long", x=0)
        boss = []
        for base, ext_base, count in REGIONS:
            for slot in range(count):
                y = h.get(base + slot * 4 + 1)
                if y >= 0xF0:
                    continue
                ext = h.get(ext_base + slot)
                boss.append((h.get(base + slot * 4), y, 16 if (ext & 0x02) else 8))
        lx, ly = link[0] - CAM_X, link[1] - CAM_Y
        # Link: body+head 16x16 over legs 16x16 (two stacked pieces; 4 slivers on a shared line).
        link_pieces = [(lx, ly - 8, 16), (lx, ly + 8, 16)]
        everything = boss + link_pieces
        peak, peak_line, boss_peak = 0, 0, 0
        for line in range(224):
            n = sum(sz // 8 for _x, y, sz in everything if y <= line < y + sz)
            boss_peak = max(boss_peak, sum(sz // 8 for _x, y, sz in boss if y <= line < y + sz))
            if n > peak:
                peak, peak_line = n, line
        self.boss_peak = max(getattr(self, "boss_peak", 0), boss_peak)
        return boss, peak, peak_line, len(everything)

    def _soak(self, seed: int):
        self.boss_peak = 0
        h = self._setup_fight()
        rnd = random.Random(seed)
        worst = (0, "")
        worst_entries = (0, "")
        for fr in range(1, FRAMES_PER_SEED + 1):
            if fr % 150 == 0:
                k = rnd.choice((0, 1))
                h.put(tcm.MANTA_STATE + k, rnd.choice((0, 1, 2, 3)))
                h.put(tcm.MANTA_PUFF_MASK + k, rnd.choice((0x00, 0x03, 0x07)))
                h.put(tcm.MANTA_HP + 0, 6)
                h.put(tcm.MANTA_HP + 1, 6)
                h.put(tcm.MANTA_RIDE_STATE, rnd.choice((0, 3, 3)))
            if fr % 250 == 0:
                h.put(tcm.MANTA_BOLT_TMR, 30)
                h.put(tcm.MANTA_VORTEX_TMR, 20)
                h.put(tcm.MANTA_ECL_TMR, 40)
            if h.get(tcm.MANTA_RIDE_STATE) == 3:
                lx = self._get16(h, tcm.MANTA_CLOUD_PAD_X)
                ly = self._get16(h, tcm.MANTA_CLOUD_PAD_Y) - 12
            else:
                lx = self._get16(h, tcm.MANTA_X) + rnd.randint(-20, 20)
                ly = self._get16(h, tcm.MANTA_Y)
            self._put16(h, tcm.LINK_X, lx)
            self._put16(h, tcm.LINK_Y, ly)
            boss, peak, line, total = self._frame(h, fr, (lx, ly))
            tag = (
                f"seed={seed} frame={fr} line={line} M_state={h.get(tcm.MANTA_STATE)} "
                f"G_state={h.get(tcm.MANTA_STATE + 1)} armor={h.get(tcm.MANTA_PUFF_MASK):02X}/"
                f"{h.get(tcm.MANTA_PUFF_MASK + 1):02X} ride={h.get(tcm.MANTA_RIDE_STATE)}"
            )
            if peak > worst[0]:
                worst = (peak, tag)
            if len(boss) > worst_entries[0]:
                worst_entries = (len(boss), tag)
        return worst, worst_entries

    def test_free_running_fight_stays_inside_snes_oam_limits(self) -> None:
        for seed in SEEDS:
            worst, worst_entries = self._soak(seed)
            print(f"seed {seed}: peak slivers/line incl. Link {worst[0]}, boss-only {self.boss_peak}, boss entries {worst_entries[0]}")
            self.assertLessEqual(
                worst[0], HW_LINE_SLIVERS, f"scanline sliver overrun incl. Link (cap {HW_LINE_SLIVERS}): {worst[1]}"
            )
            self.assertLessEqual(
                self.boss_peak, MAX_LINE_SLIVERS, f"boss-only scanline slivers over policy {MAX_LINE_SLIVERS}"
            )
            self.assertLessEqual(
                worst_entries[0], MAX_BOSS_ENTRIES, f"boss OAM entry overrun: {worst_entries[1]}"
            )
            self.assertLessEqual(worst_entries[0] + 2, MAX_TOTAL_ENTRIES_WITH_LINK)


if __name__ == "__main__":
    unittest.main()
