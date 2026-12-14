"""Kydreeok plan values pinned (finale-1214; overseer-l ruling restores PLAN.md after Q333).

scawful approved the three-stage plan on 2026-10-19 (AFS kydreeok_stages_2026-10-19/PLAN.md section 3).
Commit 8483c3a62 (Q333) later cut every telegraph below it (bite 24, spit 18, dive shadow 28 frames in
stage 3) without a recorded ruling, which made blind stage 3 unreadable. Rest, stuck, pant and cooldown
stay as Q333 left them; only the warning frames are held at the approved plan.
"""
from __future__ import annotations

import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "Sprites" / "Bosses" / "kydreeok.asm").read_text(encoding="utf-8")

# rows 0-2 of Kydreeok_KnobTable (bite, breath/sweep, fireball) by stage 1..3: approved PLAN.md section 3
PLAN_FLOOR = {0: (40, 32, 28), 1: (40, 40, 32), 2: (28, 24, 24)}
PLAN_DIVE_WARN = 40
PLAN_CROUCH = 40


def knob_rows() -> list[tuple[int, int, int]]:
    body = SRC.split("Kydreeok_KnobTable:", 1)[1]
    rows = re.findall(r"^\s*db\s+(\d+),\s*(\d+),\s*(\d+)\b", body, re.M)[:8]
    return [tuple(int(x) for x in r) for r in rows]


class KydreeokTelegraphFloor(unittest.TestCase):
    def test_telegraph_rows_hold_plan_floor(self) -> None:
        rows = knob_rows()
        self.assertEqual(len(rows), 8)
        for knob, floor in PLAN_FLOOR.items():
            for stage, (got, want) in enumerate(zip(rows[knob], floor), start=1):
                self.assertGreaterEqual(got, want, f"knob {knob} stage {stage}: {got} frames < plan {want}")

    def test_dive_and_crouch_warning(self) -> None:
        dive = int(re.search(r"^!Kyd_DiveWarn\s*=\s*(\d+)", SRC, re.M).group(1))
        crouch = int(re.search(r"^!Kyd_CrouchTime\s*=\s*(\d+)", SRC, re.M).group(1))
        self.assertGreaterEqual(dive, PLAN_DIVE_WARN)
        self.assertGreaterEqual(crouch, PLAN_CROUCH)

    def test_glide_timer_leaves_chase_before_hover(self) -> None:
        # Glide loads SprTimerA = $68; the hover (shadow flash) must not swallow the whole glide.
        dive = int(re.search(r"^!Kyd_DiveWarn\s*=\s*(\d+)", SRC, re.M).group(1))
        glide = int(re.search(r"LDA\.b #\$([0-9A-F]{2}) : STA\.w SprTimerA, X\s*\n\s*LDA \$36 : CLC : ADC\.b #\$0A", SRC).group(1), 16)
        self.assertGreaterEqual(glide - dive, 48, "chase must keep at least 48 frames before the shadow hover")

    def test_pace_rows(self) -> None:
        # stuck/pant/stun stay as Q333 left them; rest and cooldown are the approved plan values.
        rows = knob_rows()
        self.assertEqual(rows[3:6], [(56, 48, 36), (64, 54, 40), (48, 44, 36)])
        self.assertEqual(rows[6:], [(90, 75, 45), (240, 180, 120)])


if __name__ == "__main__":
    unittest.main()
