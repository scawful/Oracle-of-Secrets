#!/usr/bin/env python3
"""Tripwire: the vanilla Save & Quit return to the title module is not a `module_zero` hit.

Vanilla ALTTP reaches module $00 from play only through GameOver_SaveAndQuit ($09F604),
whose JSL InitializeTriforceIntro ($0CF0E2) does STZ $10 / LDA #$0A : STA $11. Two
routes lead there through GameOver_FadeAndRevive with $B0 = 1:
  - pause menu: Module0E_0B_SaveMenu ($00FA2B) sets $10 = $17, $11 = $01, and
    Module17_01 ($09F7B1) counts $13 down, sets $B0 = 1 and JMPs FadeAndRevive;
  - Game Over menu: Module12 sub $09 (GameOver_SaveAndOrContinue, $09F4C1) falls into
    FadeAndRevive with the chosen $B0, and $B0 = 1 branches at $09F5A9.
Oracle keeps both routes (its hooks on the path, $09F51C/$09F5D4/$09F604/$09F7B5, are
JSLs that return). Tester run a23 (v4 r1 tape a) tripped `module_zero` with
prev_module $17 on an ordinary pause Save & Quit.

Monitor-only cases: synthetic FrameSnapshots, no ROM, emulator or savestate.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "QA"))

import tripwires as tw  # noqa: E402

FS = tw.FrameSnapshot


def _feed(mon: "tw.TripwireMonitor", frames: list[tuple[int, int]], start: int = 1) -> "tw.TripwireHit | None":
    """Feed (module, sub) frames; return the first hit."""
    for i, (module, sub) in enumerate(frames):
        hit = mon.check_frame(FS(frame=start + i, module=module, sub=sub, room=0x104))
        if hit is not None:
            return hit
    return None


BOOT_TO_PLAY = [(0x00, 0x00), (0x00, 0x01), (0x01, 0x00), (0x05, 0x00), (0x07, 0x00), (0x07, 0x00)]
# Pause Save & Quit: save menu $0E/$0B -> $17/$01 (counts $13 down) -> $00/$0A title.
PAUSE_SAVE_AND_QUIT = [(0x0E, 0x0B), (0x17, 0x01), (0x17, 0x01), (0x17, 0x01), (0x00, 0x0A)]
# Death Save & Quit: Game Over choice $12/$09 -> $00/$0A title.
DEATH_SAVE_AND_QUIT = [(0x12, 0x08), (0x12, 0x09), (0x12, 0x09), (0x00, 0x0A)]
# Title, file select, load, play again.
TITLE_TO_PLAY = [(0x00, 0x0A), (0x00, 0x0B), (0x00, 0x01), (0x01, 0x00), (0x05, 0x00), (0x07, 0x00)]


class SaveAndQuitAllowed(unittest.TestCase):
    """Fail before the fix (module_zero hit), pass after."""

    def test_pause_save_and_quit_reaches_title_and_continues(self) -> None:
        mon = tw.TripwireMonitor()
        hit = _feed(mon, BOOT_TO_PLAY + PAUSE_SAVE_AND_QUIT + TITLE_TO_PLAY)
        self.assertIsNone(hit, hit and hit.to_dict())
        self.assertFalse(mon.tripped)

    def test_death_save_and_quit_reaches_title_and_continues(self) -> None:
        mon = tw.TripwireMonitor()
        hit = _feed(mon, BOOT_TO_PLAY + DEATH_SAVE_AND_QUIT + TITLE_TO_PLAY)
        self.assertIsNone(hit, hit and hit.to_dict())

    def test_overworld_save_and_quit_twice(self) -> None:
        mon = tw.TripwireMonitor()
        play_ow = [(0x09, 0x00)] * 3
        frames = BOOT_TO_PLAY + play_ow + PAUSE_SAVE_AND_QUIT + TITLE_TO_PLAY + play_ow + DEATH_SAVE_AND_QUIT
        self.assertIsNone(_feed(mon, frames))

    def test_counted_in_receipt(self) -> None:
        mon = tw.TripwireMonitor()
        _feed(mon, BOOT_TO_PLAY + PAUSE_SAVE_AND_QUIT + TITLE_TO_PLAY + DEATH_SAVE_AND_QUIT)
        summary = tw.receipt_summary(mon)
        self.assertIsNone(summary["hit"])
        sq = summary[tw.SAVE_AND_QUIT_RETURN]
        self.assertEqual(sq["count"], 2)
        self.assertEqual(sq["first"]["prev_module"], "$17")
        self.assertEqual(sq["last"]["prev_module"], "$12")
        self.assertEqual(sq["last"]["prev_sub"], "$09")
        mon.reset()
        self.assertEqual(tw.receipt_summary(mon)[tw.SAVE_AND_QUIT_RETURN]["count"], 0)


class CrashToModuleZeroStillFails(unittest.TestCase):
    """Controls: a drop to $00 without the vanilla Save & Quit predecessor stays a hit."""

    def assert_module_zero(self, frames: list[tuple[int, int]], at: int) -> None:
        mon = tw.TripwireMonitor()
        hit = _feed(mon, frames)
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit.name, tw.TRIPWIRE_MODULE_ZERO)
        self.assertEqual(hit.frame, at)

    def test_dungeon_drop_to_zero(self) -> None:
        frames = BOOT_TO_PLAY + [(0x07, 0x00), (0x00, 0x00)]
        self.assert_module_zero(frames, len(frames))

    def test_dungeon_drop_to_title_sub_still_fails(self) -> None:
        # Even with $11 = $0A, $07 is not a Save & Quit predecessor.
        frames = BOOT_TO_PLAY + [(0x07, 0x00), (0x00, 0x0A)]
        self.assert_module_zero(frames, len(frames))

    def test_overworld_drop_to_zero(self) -> None:
        frames = BOOT_TO_PLAY + [(0x09, 0x00), (0x09, 0x00), (0x00, 0x0A)]
        self.assert_module_zero(frames, len(frames))

    def test_save_and_quit_module_wrong_sub(self) -> None:
        frames = BOOT_TO_PLAY + [(0x0E, 0x0B), (0x17, 0x01), (0x00, 0x00)]
        self.assert_module_zero(frames, len(frames))

    def test_game_over_outside_choice_sub(self) -> None:
        frames = BOOT_TO_PLAY + [(0x12, 0x05), (0x00, 0x0A)]
        self.assert_module_zero(frames, len(frames))

    def test_no_predecessor_after_discontinuity(self) -> None:
        mon = tw.TripwireMonitor()
        self.assertIsNone(_feed(mon, BOOT_TO_PLAY + [(0x17, 0x01)]))
        mon.notify_discontinuity()
        hit = mon.check_frame(FS(frame=100, module=0x00, sub=0x0A))
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit.name, tw.TRIPWIRE_MODULE_ZERO)

    def test_crash_after_save_and_quit_and_new_play(self) -> None:
        frames = BOOT_TO_PLAY + PAUSE_SAVE_AND_QUIT + TITLE_TO_PLAY + [(0x07, 0x00), (0x00, 0x00)]
        self.assert_module_zero(frames, len(frames))

    def test_file_select_drop_after_save_and_quit(self) -> None:
        # Title-gated rules rearm once the game leaves $00 again.
        frames = BOOT_TO_PLAY + PAUSE_SAVE_AND_QUIT + [(0x00, 0x0B), (0x01, 0x00), (0x00, 0x00)]
        self.assert_module_zero(frames, len(frames))

    def test_module_zero_switch_still_disables(self) -> None:
        mon = tw.TripwireMonitor(tw.TripwireConfig(enable_module_zero=False))
        self.assertIsNone(_feed(mon, BOOT_TO_PLAY + [(0x07, 0x00), (0x00, 0x00)]))


if __name__ == "__main__":
    unittest.main()
