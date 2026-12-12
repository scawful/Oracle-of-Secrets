"""Unit tests for Scripts/QA/settle_oracle.py."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "Scripts" / "QA"))

from settle_oracle import (  # noqa: E402
    Sample,
    SettleClass,
    classify_sample,
    is_playable_settled,
    reject_force_sub0_for_proof,
    wait_until_settled,
)


def _s(mod: int, sub: int, bright: int = 0x0F, room: int | None = 0x56, frame: int = 0) -> Sample:
    return Sample(module=mod, submodule=sub, bright=bright, room=room, indoors=1, frame=frame)


class SettleOracleTests(unittest.TestCase):
    def test_unknown_room_cannot_prove_a_named_destination(self) -> None:
        unknown = _s(7, 0, room=None)
        self.assertTrue(is_playable_settled(unknown))
        for room in (0x70, 0):
            with self.subTest(room=room):
                observed = _s(7, 0, room=room)
                self.assertTrue(is_playable_settled(observed, expected_room=room))
                self.assertFalse(is_playable_settled(observed, expected_room=room, require_indoors=False))
                self.assertFalse(is_playable_settled(unknown, expected_room=room))
                self.assertEqual(classify_sample(unknown, expected_room=room), SettleClass.NOT_SETTLED)
                result = wait_until_settled([unknown, unknown], expected_room=room, stable_frames=2)
                self.assertFalse(result.ok)
                self.assertEqual(result.stable_frames, 0)

    def test_missing_room_resets_destination_stability(self) -> None:
        samples = [_s(7, 0, room=room, frame=i) for i, room in enumerate((0x70, None, 0x70, 0x70))]
        result = wait_until_settled(samples, expected_room=0x70, stable_frames=2)
        self.assertTrue(result.ok)
        self.assertEqual(result.frames_waited, 4)

    def test_settled_underworld(self) -> None:
        samples = [_s(7, 0, frame=i) for i in range(8)]
        result = wait_until_settled(samples, expected_room=0x56, stable_frames=4)
        self.assertTrue(result.ok)
        self.assertEqual(result.settle_class, SettleClass.SETTLED)

    def test_fade_stall_sub_15(self) -> None:
        samples = [_s(7, 0x15, bright=0, frame=i) for i in range(200)]
        result = wait_until_settled(samples, fade_stall_frames=50, stable_frames=4)
        self.assertFalse(result.ok)
        self.assertEqual(result.settle_class, SettleClass.FADE_STALL)

    def test_mod_1b_module_27(self) -> None:
        samples = [_s(0x1B, 0, bright=0, room=0, frame=i) for i in range(10)]
        result = wait_until_settled(samples, stable_frames=2)
        self.assertFalse(result.ok)
        self.assertIn(result.settle_class, (SettleClass.MOD_1B, SettleClass.MODULE_27))

    def test_wrong_room(self) -> None:
        samples = [_s(7, 0, room=0x10, frame=i) for i in range(8)]
        result = wait_until_settled(samples, expected_room=0x56, stable_frames=2)
        self.assertFalse(result.ok)
        self.assertEqual(result.settle_class, SettleClass.WRONG_ROOM)

    def test_file_select(self) -> None:
        samples = [_s(0x02, 0, bright=0, room=0, frame=i) for i in range(5)]
        result = wait_until_settled(samples, stable_frames=2)
        self.assertFalse(result.ok)
        self.assertEqual(result.settle_class, SettleClass.FILE_SELECT)

    def test_force_sub0_cannot_prove(self) -> None:
        samples = [_s(7, 0, frame=i) for i in range(8)]
        result = wait_until_settled(samples, force_sub0_mode=True, stable_frames=2)
        self.assertFalse(result.ok)
        self.assertEqual(result.settle_class, SettleClass.FORCE_SUB0_DIAGNOSTIC)
        self.assertIsNotNone(
            reject_force_sub0_for_proof(force_sub0_mode=True, climb_proven=True)
        )

    def test_classify_fade(self) -> None:
        sc = classify_sample(_s(7, 0x21, bright=0), frames_in_state=200, fade_stall_frames=100)
        self.assertEqual(sc, SettleClass.FADE_STALL)


if __name__ == "__main__":
    unittest.main()
