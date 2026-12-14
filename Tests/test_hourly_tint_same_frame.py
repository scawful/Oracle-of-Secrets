#!/usr/bin/env python3
"""Compiled full-ROM check (LakeSNES): an hourly re-tint reaches CGRAM on one frame.

F10 (tester 69eb79ab, v4 r1 a25, check 27): on LW OW at 17..21:00, Link's
SP-7 (and sword/shield SP-5 C9-C15) took the new tint 2 frames before the
BG and HUD. Cause: TimeSystem_PalStage2 runs Overworld_LoadAreaPalettes,
whose sword/shield/armor loaders also store into the CGRAM mirror
($7EC5xx, vanilla $1BEF88) and INC $15, while BG/HUD wait for Stage 4.

Reads a prebuilt ROM + .sym from OOS_TEST_ROM / OOS_TEST_SYM (same resolver
as test_abyss_fastrom_perf). No shared files are touched. The harness boots a
fixture save and warps; it is a headless unit check, not earned play.
"""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from Tests import test_abyss_fastrom_perf as perf  # noqa: E402

BG_ROWS = range(0x00, 0x80)    # BG + HUD palettes (CGRAM 0..127)
SPR_ROWS = range(0x80, 0x100)  # OBJ palettes (CGRAM 128..255)
WATCH_FRAMES = 12              # S1..S4 plus margin at speed $01
START_BTN = perf.BTN_START


class HourlyTintSameFrameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom_path, cls.sym_path = perf._resolve_rom_and_sym()
        lakesnes_dir = perf.find_lakesnes()
        if lakesnes_dir is None:
            raise unittest.SkipTest("LakeSnes checkout required (set LAKESNES_DIR)")
        cls.labels = perf.parse_wla_symbols(cls.sym_path)
        cls.tmpdir = tempfile.TemporaryDirectory(prefix="oos-hourly-tint-")
        try:
            cls.lib = perf.compile_abyss_lib(Path(cls.tmpdir.name), lakesnes_dir)
            cls.h = perf.AbyssHarness(cls.lib, cls.rom_path.read_bytes())
            cls.h.boot_to_gameplay()
            cls.area = cls.h.warp_overworld_area(world=0x00, via_room=0x0104, hour=11)
        except Exception:
            cls.tmpdir.cleanup()
            raise

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "h"):
            cls.h.close()
        cls.tmpdir.cleanup()

    # -- helpers ---------------------------------------------------------
    def _cgram(self) -> list[int]:
        return [self.h.cgram_word(i) for i in range(256)]

    def _settle(self) -> None:
        h = self.h
        h.wb(perf.ADDR_TIME_SPEED, 0xFF)
        h.step_frames(4)
        self.assertEqual(h.rb(self.labels["AbyssFastRom_PalStage"]), 0)

    def _cross(self, from_hr: int, *, on_frame=None) -> list[tuple[int, int, int]]:
        """Set from_hr:59, tick 1 min / 2 frames, return [(frame, bg_n, spr_n)]."""
        h = self.h
        self._settle()
        h.wb(perf.ADDR_TIME_HOURS, from_hr)
        h.wb(perf.ADDR_TIME_MINS, 59)
        h.wb(perf.ADDR_TIME_SPEED, 0x01)
        prev = self._cgram()
        rows = []
        for f in range(WATCH_FRAMES):
            if on_frame is not None:
                on_frame(f)
            h.step_frames(1)
            cur = self._cgram()
            bg = sum(1 for i in BG_ROWS if cur[i] != prev[i])
            spr = sum(1 for i in SPR_ROWS if cur[i] != prev[i])
            if bg or spr:
                rows.append((f, bg, spr))
            prev = cur
        h.wb(perf.ADDR_TIME_SPEED, 0xFF)
        self.assertEqual(h.rb(perf.ADDR_TIME_HOURS), (from_hr + 1) % 24,
                         f"clock did not cross {from_hr}:59 (harness frozen?)")
        return rows

    def _assert_one_frame(self, from_hr: int, rows) -> None:
        bg_frames = [f for f, bg, _ in rows if bg]
        spr_frames = [f for f, _, spr in rows if spr]
        self.assertTrue(bg_frames and spr_frames,
                        f"{from_hr}->{from_hr + 1}: no re-tint seen {rows}")
        self.assertEqual(
            bg_frames, spr_frames,
            f"{from_hr}->{from_hr + 1}: sprite CGRAM frames {spr_frames} != "
            f"BG/HUD CGRAM frames {bg_frames} (rows {rows})")
        self.assertEqual(len(bg_frames), 1,
                         f"{from_hr}->{from_hr + 1}: re-tint spread over {rows}")

    # -- tests -----------------------------------------------------------
    def test_01_dusk_hours_retint_sprites_with_bg(self) -> None:
        """F10: 16:59->17 .. 20:59->21 on LW OW, Link idle."""
        self.assertEqual(self.h.rb(perf.ADDR_SAVED_WORLD), 0x00)
        for from_hr in (16, 17, 18, 19, 20):
            with self.subTest(hour=from_hr + 1):
                self._assert_one_frame(from_hr, self._cross(from_hr))

    def test_02_day_to_night_and_dawn_controls(self) -> None:
        """21->22 (last active night step) and 5:59->6:00->7:00->8:00."""
        for from_hr in (21, 5, 6, 7):
            with self.subTest(hour=(from_hr + 1) % 24):
                self._assert_one_frame(from_hr, self._cross(from_hr))

    def test_03_plateau_hours_do_not_touch_cgram(self) -> None:
        """Controls: 11->12 and 22->23 keep the same phase, so no upload at all."""
        for from_hr in (11, 22):
            with self.subTest(hour=from_hr + 1):
                self.assertEqual(self._cross(from_hr), [])

    def test_04_stage2_keeps_earlier_upload_request(self) -> None:
        """Stage 2 restores $15 to its entry value; it must not drop a pending request."""
        h = self.h
        stage = self.labels["AbyssFastRom_PalStage"]
        self._settle()
        h.wb(perf.ADDR_TIME_HOURS, 18)
        try:
            for entry in (0x00, 0x01):
                h.wb(stage, 0x02)
                h.wb(0x7E0015, entry)
                h.call_jsl(self.labels["TimeSystem_PalStageStep"] | 0x800000,
                           m8=True, x8=True, db=0x00)
                self.assertEqual(h.rb(stage), 0x03)
                self.assertEqual(h.rb(0x7E0015), entry, f"$15 entry {entry} not preserved")
        finally:
            # abyss_call_sub leaves the CPU outside the main loop: cold boot again.
            h.boot_to_gameplay()
            h.warp_overworld_area(world=0x00, via_room=0x0104, hour=11)

    def _menu_crossing(self) -> dict:
        """START on the hour-change frame (menu opens between Stage 2 and 3),
        close it, and record when Link SP-7 and the BG first took the new tint."""
        cached = getattr(type(self), "_menu_result", None)
        if cached is not None:
            return cached
        h = self.h
        stage = self.labels["AbyssFastRom_PalStage"]
        # Two plain crossings: colours that no loader reloads (colour 8 of
        # rows 2-8, transparent in 3bpp halves) are re-tinted by BatchTint on
        # every active hour, so they depend on history. Compare the rest.
        self._cross(17)
        self._cross(18)
        ref_a = self._cgram()
        self._cross(17)
        self._cross(18)
        ref_b = self._cgram()
        history = {i for i in range(256) if ref_a[i] != ref_b[i]}
        self.assertTrue(all(i % 8 == 0 for i in history), sorted(history))
        self._cross(17)               # palette tinted for 18:xx
        pre = self._cgram()
        self._settle()
        h.wb(perf.ADDR_TIME_HOURS, 18)
        h.wb(perf.ADDR_TIME_MINS, 59)
        h.wb(perf.ADDR_TIME_SPEED, 0x01)
        for _ in range(4):            # minute ticks on even $1A: wait for Stage 1
            h.step_frames(1)
            if h.rb(stage) == 0x02:
                break
        self.assertEqual(h.rb(stage), 0x02)
        h.wb(perf.ADDR_TIME_SPEED, 0xFF)
        link = range(0xF1, 0x100)
        bg = range(0x20, 0x80)
        first_link = first_bg = None
        frame = 0

        def step(n: int = 1) -> None:
            nonlocal first_link, first_bg, frame
            for _ in range(n):
                h.step_frames(1)
                frame += 1
                cur = self._cgram()
                if first_link is None and any(cur[i] != pre[i] for i in link):
                    first_link = frame
                if first_bg is None and any(cur[i] != pre[i] for i in bg):
                    first_bg = frame

        h.lib.abyss_set_button(h.ctx, START_BTN, True)
        opened = False
        for _ in range(60):
            step()
            if h.rb(perf.ADDR_MODE) == 0x0E:
                opened = True
                break
        h.lib.abyss_clear_buttons(h.ctx)
        if not opened:
            self.skipTest("item menu did not open in the harness")
        self.assertNotEqual(h.rb(stage), 0x00, "stage finished before the menu opened")
        step(60)
        for _ in range(240):          # close: tap START until back in $09/$00
            if h.rb(perf.ADDR_MODE) == 0x09 and h.rb(perf.ADDR_SUBMODE) == 0x00:
                break
            h.lib.abyss_set_button(h.ctx, START_BTN, True)
            step(2)
            h.lib.abyss_clear_buttons(h.ctx)
            step(10)
        self.assertEqual((h.rb(perf.ADDR_MODE), h.rb(perf.ADDR_SUBMODE)), (0x09, 0x00))
        step(8)
        self.assertEqual(h.rb(stage), 0x00, "staged re-tint did not finish after the menu")
        self.assertIsNotNone(first_bg)
        result = {"first_link": first_link, "first_bg": first_bg, "after": self._cgram(),
                  "ref": ref_b, "history": history}
        type(self)._menu_result = result
        return result

    def test_05_menu_opened_on_hour_change_resumes_whole(self) -> None:
        """After the menu closes, CGRAM equals an undisturbed 18:59->19:00
        crossing (fully re-tinted, not half)."""
        r = self._menu_crossing()
        after, ref, history = r["after"], r["ref"], r["history"]
        diff = [i for i in range(256) if after[i] != ref[i] and i not in history]
        self.assertEqual(diff, [], "after menu, CGRAM differs from an undisturbed 19:00: "
                         + str([(hex(i), hex(after[i]), hex(ref[i])) for i in diff[:16]]))

    @unittest.expectedFailure
    def test_06_menu_open_does_not_show_stage2_sprites_early(self) -> None:
        """KNOWN, pre-existing (v3 r4 and v5 r2 too): the item menu requests its
        own CGRAM uploads while Stage 2's sword/shield/Link mirror writes wait
        for Stage 4, so Link's CGRAM takes the new tint in the menu (~90 frames
        before the BG; on-screen visibility not checked). Needs Stage 2 to stop
        writing the mirror (hook $1BEF88 or snapshot/restore); see
        oracle-of-secrets-scratch/f10-dusk-tint-1214/RESULT.md."""
        r = self._menu_crossing()
        self.assertEqual(r["first_link"], r["first_bg"],
                         f"Link SP-7 re-tinted on frame {r['first_link']}, BG on {r['first_bg']}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
