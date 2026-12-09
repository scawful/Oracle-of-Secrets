#!/usr/bin/env python3
"""Unit tests for Scripts/QA/tripwires.py."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

QA_DIR = Path(__file__).resolve().parents[1]
if str(QA_DIR) not in sys.path:
    sys.path.insert(0, str(QA_DIR))

import tripwires as tw  # noqa: E402


class _FakeSymIndex:
    def resolve(self, addr24: int) -> str:
        return f"sym_{addr24:06X}"


class _FakeRuntime:
    def __init__(self, *, wram: bytearray | None = None, trail: list[int] | None = None):
        self.wram = wram if wram is not None else bytearray(0x20000)
        self._trail = list(trail or [0x008034, 0x02BB7B, 0x02BB85])
        self.frames_run = 0
        self.sym_index = _FakeSymIndex()
        self.artifacts_dir: Path | None = None

    def u8(self, addr: int) -> int:
        off = ((addr >> 16) & 1) * 0x10000 + (addr & 0xFFFF)
        return self.wram[off]

    def u16(self, addr: int) -> int:
        return self.u8(addr) | (self.u8(addr + 1) << 8)

    def w8(self, addr: int, val: int) -> None:
        off = ((addr >> 16) & 1) * 0x10000 + (addr & 0xFFFF)
        self.wram[off] = val & 0xFF

    def w16(self, addr: int, val: int) -> None:
        self.w8(addr, val & 0xFF)
        self.w8(addr + 1, (val >> 8) & 0xFF)

    def save_state(self) -> bytes:
        return b"LSSF_FAKE_STATE_BLOB"

    def read_wram_block(self, start_addr: int, length: int) -> bytes:
        off = ((start_addr >> 16) & 1) * 0x10000 + (start_addr & 0xFFFF)
        return bytes(self.wram[off : off + length])

    def pc_trail(self, max_pcs: int = 256) -> list[int]:
        return self._trail[-max_pcs:]

    def cpu_state(self) -> dict[str, int]:
        return {"pc": self._trail[-1] if self._trail else 0x008034, "a": 0, "x": 0, "y": 0, "sp": 0x01FF}

    def save_screenshot(self, out_path: Path) -> Path:
        out_path.write_bytes(b"\x89PNG\r\n\x1a\nFAKE")
        return out_path


class TestTripwireRules(unittest.TestCase):
    def test_module_zero_allowed_during_title_trips_after_leaving(self) -> None:
        mon = tw.TripwireMonitor()
        # Title screen frames stay clean
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=1, module=0x00)))
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=2, module=0x00)))
        # Enter gameplay
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=3, module=0x07, room=0x98)))
        # Sudden drop back to module 0 trips immediately
        hit = mon.check_frame(tw.FrameSnapshot(frame=4, module=0x00, room=0x98))
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit.name, tw.TRIPWIRE_MODULE_ZERO)
        self.assertEqual(hit.frame, 4)
        self.assertTrue(mon.tripped)
        # Subsequent frames do not overwrite first_hit
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=5, module=0x00)))
        self.assertIs(mon.first_hit, hit)

    def test_pc_out_of_range_end_pc_and_wild_pc(self) -> None:
        # Valid LoROM slow and fast banks pass
        self.assertTrue(tw.is_known_code_pc(0x008034, rom_bank_count=64))
        self.assertTrue(tw.is_known_code_pc(0x808034, rom_bank_count=64))
        self.assertTrue(tw.is_known_code_pc(0x3FFFFF, rom_bank_count=64))
        self.assertFalse(tw.is_known_code_pc(0x7E0010, rom_bank_count=64))
        self.assertFalse(tw.is_known_code_pc(0x002100, rom_bank_count=64))
        self.assertFalse(tw.is_known_code_pc(0x408000, rom_bank_count=64))

        # Mid-frame wild_pc from shim trips even if end_pc recovered
        mon = tw.TripwireMonitor(tw.TripwireConfig(rom_bank_count=64))
        hit = mon.check_frame(tw.FrameSnapshot(frame=10, module=0x07, pc=0x008034, wild_pc=0x7E0500))
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit.name, tw.TRIPWIRE_PC_OUT_OF_RANGE)
        self.assertEqual(hit.details["bad_pc"], "$7E0500")

        # Extra code range override allows an explicitly permitted WRAM range
        mon2 = tw.TripwireMonitor(tw.TripwireConfig(extra_code_ranges=((0x7E0500, 0x7E05FF),)))
        self.assertIsNone(mon2.check_frame(tw.FrameSnapshot(frame=1, module=0x07, pc=0x7E0510)))

    def test_spc_handshake_hang_threshold_and_reset(self) -> None:
        mon = tw.TripwireMonitor(tw.TripwireConfig(spc_hang_frames=60))
        # 60 consecutive frames in $00:8891-8894 does not trip yet
        for f in range(1, 61):
            pc = 0x008891 + (f % 4)
            self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=f, module=0x07, pc=pc)))
        # Leaving SPC loop resets streak
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=61, module=0x07, pc=0x008034)))
        # 61 consecutive frames in FastROM mirror $80:8891-8894 trips on frame 61 of streak
        for idx in range(1, 61):
            self.assertIsNone(
                mon.check_frame(
                    tw.FrameSnapshot(
                        frame=61 + idx,
                        module=0x07,
                        pc=0x008034,
                        spc_wait_ops=5000,
                        active_ops=6000,
                    )
                )
            )
        hit = mon.check_frame(
            tw.FrameSnapshot(
                frame=122,
                module=0x07,
                pc=0x808892,
                spc_wait_ops=5000,
                active_ops=6000,
            )
        )
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit.name, tw.TRIPWIRE_SPC_HANDSHAKE_HANG)
        self.assertEqual(hit.details["streak_frames"], 61)

    def test_aa1_change_mid_room_trips_but_transition_allowed(self) -> None:
        mon = tw.TripwireMonitor()
        # Room transition allows $0AA1 to update
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=1, module=0x05, sub=1, room=0x00, aa1=0x00)))
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=2, module=0x07, sub=0, room=0xDB, aa1=0x16)))
        # Settled in same room: $0AA1 mutation trips (like $DB OAM overflow -> $0AA1=$02)
        hit = mon.check_frame(tw.FrameSnapshot(frame=3, module=0x07, sub=0, room=0xDB, aa1=0x02))
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit.name, tw.TRIPWIRE_AA1_CHANGED)
        self.assertEqual(hit.details["prev_aa1"], 0x16)
        self.assertEqual(hit.details["aa1"], 0x02)

    def test_oam_overflow_both_shim_pc_and_slot_index(self) -> None:
        mon = tw.TripwireMonitor()
        # Slot 127 is valid
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=1, module=0x07, oam_index_written=127)))
        # Slot 128 trips
        hit = mon.check_frame(tw.FrameSnapshot(frame=2, module=0x07, oam_index_written=128))
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit.name, tw.TRIPWIRE_OAM_OVERFLOW)

        # C shim oam_overflow_pc trips
        mon2 = tw.TripwireMonitor()
        hit2 = mon2.check_frame(
            tw.FrameSnapshot(frame=5, module=0x07, oam_overflow_pc=0x1E9120, oam_overflow_addr=0x0AA1)
        )
        self.assertIsNotNone(hit2)
        assert hit2 is not None
        self.assertEqual(hit2.name, tw.TRIPWIRE_OAM_OVERFLOW)
        self.assertEqual(hit2.details["oam_overflow_addr"], "$0AA1")

    def test_oam_overflow_ignores_cold_boot_wram_clear_but_catches_real_overflows(self) -> None:
        # Vanilla cold-boot WRAM zero loop ($00/$80:87CB-$87E5) in module $00 before
        # leaving title does not false-trip on STA $0800,X ($00:87D1 -> $0BFE/$0A50).
        mon = tw.TripwireMonitor()
        self.assertIsNone(
            mon.check_frame(
                tw.FrameSnapshot(frame=110, module=0x00, oam_overflow_pc=0x0087D1, oam_overflow_addr=0x0BFE)
            )
        )
        self.assertIsNone(
            mon.check_frame(
                tw.FrameSnapshot(frame=111, module=0x00, oam_overflow_pc=0x8087D1, oam_overflow_addr=0x0A50)
            )
        )
        self.assertFalse(mon.tripped)

        # Once gameplay starts, real OAM overflows still trip immediately.
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=200, module=0x07, room=0x00DB)))
        hit_game = mon.check_frame(
            tw.FrameSnapshot(frame=201, module=0x07, room=0x00DB, oam_overflow_pc=0x1E9120, oam_overflow_addr=0x0AA1)
        )
        self.assertIsNotNone(hit_game)
        assert hit_game is not None
        self.assertEqual(hit_game.name, tw.TRIPWIRE_OAM_OVERFLOW)
        self.assertEqual(hit_game.details["oam_overflow_pc"], "$1E9120")

        # Even during module $00 before leaving title, a non-clear PC OAM write still trips.
        mon_title = tw.TripwireMonitor()
        hit_title = mon_title.check_frame(
            tw.FrameSnapshot(frame=150, module=0x00, oam_overflow_pc=0x1E9120, oam_overflow_addr=0x0AA1)
        )
        self.assertIsNotNone(hit_title)
        assert hit_title is not None
        self.assertEqual(hit_title.name, tw.TRIPWIRE_OAM_OVERFLOW)

        # After leaving title, even $0087D1 in module $00 trips (e.g. if module_zero is disabled).
        mon_post = tw.TripwireMonitor(tw.TripwireConfig(enable_module_zero=False))
        self.assertIsNone(mon_post.check_frame(tw.FrameSnapshot(frame=1, module=0x07)))
        hit_post = mon_post.check_frame(
            tw.FrameSnapshot(frame=2, module=0x00, oam_overflow_pc=0x0087D1, oam_overflow_addr=0x0BFE)
        )
        self.assertIsNotNone(hit_post)
        assert hit_post is not None
        self.assertEqual(hit_post.name, tw.TRIPWIRE_OAM_OVERFLOW)

    def test_oam_alloc_overrun_and_overlap_after_title(self) -> None:
        # Overrun is on by default; switched off it never trips.
        with mock.patch.dict(os.environ, {"OOS_TRIPWIRE_OAM_OVERRUN": "0"}):
            self.assertFalse(tw.TripwireConfig().enable_oam_alloc_overrun)
        with mock.patch.dict(os.environ, {}):
            os.environ.pop("OOS_TRIPWIRE_OAM_OVERRUN", None)
            self.assertTrue(tw.TripwireConfig().enable_oam_alloc_overrun)
        quiet = tw.TripwireMonitor(tw.TripwireConfig(enable_oam_alloc_overrun=False))
        self.assertIsNone(quiet.check_frame(tw.FrameSnapshot(frame=1, module=0x09)))
        self.assertIsNone(quiet.check_frame(tw.FrameSnapshot(
            frame=2, module=0x09, oam_alloc_overrun_pc=0x6C89BD, oam_alloc_overrun_size=32)))
        # Before leaving the title nothing trips (boot code is not sprite-engine).
        mon = tw.TripwireMonitor(tw.TripwireConfig(enable_oam_alloc_overrun=True))
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(
            frame=1, module=0x00, oam_alloc_overrun_pc=0x06DCA5, oam_alloc_overrun_size=28)))
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=2, module=0x09)))
        hit = mon.check_frame(tw.FrameSnapshot(
            frame=3, module=0x09, area=0x23, oam_alloc_overrun_pc=0x6C89BD, oam_alloc_overrun_addr=0x0A00,
            oam_alloc_overrun_base=0x09E4, oam_alloc_overrun_size=32,
            oam_alloc_overrun_sprite=0x2D0A, oam_alloc_overrun_e40=0x87))
        assert hit is not None
        self.assertEqual(hit.name, tw.TRIPWIRE_OAM_ALLOC_OVERRUN)
        self.assertEqual(hit.details["sprite_type"], 0x2D)
        self.assertEqual(hit.details["base"], "$09E4")

        mon2 = tw.TripwireMonitor()
        self.assertIsNone(mon2.check_frame(tw.FrameSnapshot(frame=1, module=0x09)))
        hit2 = mon2.check_frame(tw.FrameSnapshot(
            frame=2, module=0x09, oam_alloc_overlap_base=0x1D0, oam_alloc_overlap_size=32,
            oam_alloc_overlap_with=0x1D0, oam_alloc_overlap_with_size=36, oam_alloc_overlap_sprite=0x2D0A))
        assert hit2 is not None
        self.assertEqual(hit2.name, tw.TRIPWIRE_OAM_ALLOC_OVERLAP)
        self.assertEqual(hit2.details["sprite_slot"], 10)

        off = tw.TripwireMonitor(tw.TripwireConfig(enable_oam_alloc=False))
        self.assertIsNone(off.check_frame(tw.FrameSnapshot(frame=1, module=0x09)))
        self.assertIsNone(off.check_frame(tw.FrameSnapshot(
            frame=2, module=0x09, oam_alloc_overlap_base=0x1D0, oam_alloc_overlap_size=32)))

    def test_ee_change_requires_stair_or_door_event(self) -> None:
        mon = tw.TripwireMonitor()
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=1, module=0x07, sub=0, room=0xCE, ee=0)))
        # Legitimate change with stair event (TACTSTAIR != 0)
        self.assertIsNone(
            mon.check_frame(tw.FrameSnapshot(frame=2, module=0x07, sub=0, room=0xCE, ee=1, tact_stair=1))
        )
        # Settle on layer 1 with stair cleared
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=3, module=0x07, sub=0, room=0xCE, ee=1)))
        # Legitimate change with horizontal door flag
        self.assertIsNone(
            mon.check_frame(tw.FrameSnapshot(frame=4, module=0x07, sub=0, room=0xCE, ee=0, hdoor=2))
        )
        # Settle on layer 0 with door cleared
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=5, module=0x07, sub=0, room=0xCE, ee=0)))
        # Unexpected $EE flip without stair/door/transition trips
        hit = mon.check_frame(tw.FrameSnapshot(frame=6, module=0x07, sub=0, room=0xCE, ee=1))
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit.name, tw.TRIPWIRE_EE_UNEXPECTED_CHANGE)
        self.assertEqual(hit.details["prev_ee"], 0)
        self.assertEqual(hit.details["ee"], 1)

    def test_hp_drop_configurable_threshold(self) -> None:
        mon = tw.TripwireMonitor(tw.TripwireConfig(max_hp_drop=8))  # 1 heart max
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=1, module=0x07, hp=48, max_hp=48)))
        # Drop of exactly 8 (== threshold) is allowed
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=2, module=0x07, hp=40, max_hp=48)))
        # Drop of 16 (> threshold 8) trips
        hit = mon.check_frame(tw.FrameSnapshot(frame=3, module=0x07, hp=24, max_hp=48))
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit.name, tw.TRIPWIRE_HP_DROP)
        self.assertEqual(hit.details["drop"], 16)
        self.assertEqual(hit.details["threshold"], 8)

    def test_first_hit_dumps_state_wram_pc_trail_and_report(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-tw-test-") as tmp:
            dump_dir = Path(tmp)
            rt = _FakeRuntime(trail=[0x02BB64, 0x02BB79, 0x02BB85, 0x02BB88])
            rt.w8(tw.WRAM_MODULE, 0x07)
            rt.w16(tw.WRAM_ROOM, 0x0098)
            rt.w8(tw.SRAM_MAX_HP, 72)
            rt.w8(tw.SRAM_CUR_HP, 72)

            mon = tw.TripwireMonitor(tw.TripwireConfig(dump_dir=dump_dir, raise_on_hit=True))
            rt.frames_run = 1
            stats_ok = SimpleNamespace(
                end_pc=0x008034, wild_pc=0, spc_wait_ops=0, active_ops=100,
                oam_overflow_pc=0, oam_overflow_addr=0,
            )
            self.assertIsNone(mon.check_runtime(rt, stats_ok))

            # Trigger module-0 reset on frame 70
            rt.frames_run = 70
            rt.w8(tw.WRAM_MODULE, 0x00)
            with self.assertRaises(tw.TripwireTriggered) as ctx:
                mon.check_runtime(rt, stats_ok)

            hit = ctx.exception.hit
            self.assertEqual(hit.name, tw.TRIPWIRE_MODULE_ZERO)
            self.assertEqual(hit.frame, 70)
            for key in ("state", "wram", "pc_trail", "screenshot", "report"):
                self.assertIn(key, hit.artifacts)
                self.assertTrue(Path(hit.artifacts[key]).is_file(), f"missing artifact {key}")

            wram_bytes = Path(hit.artifacts["wram"]).read_bytes()
            self.assertEqual(len(wram_bytes), 0x20000)

            trail_data = json.loads(Path(hit.artifacts["pc_trail"]).read_text(encoding="utf-8"))
            self.assertEqual(trail_data["tripwire"], tw.TRIPWIRE_MODULE_ZERO)
            self.assertEqual(trail_data["count"], 4)
            self.assertEqual(trail_data["trail"][-1]["pc"], "$02BB88")
            self.assertEqual(trail_data["trail"][-1]["symbol"], "sym_02BB88")

            report_data = json.loads(Path(hit.artifacts["report"]).read_text(encoding="utf-8"))
            self.assertEqual(report_data["hit"]["name"], tw.TRIPWIRE_MODULE_ZERO)
            self.assertEqual(report_data["wram_summary"]["room"], 0x0098)

    def test_notify_discontinuity_prevents_false_delta_trip(self) -> None:
        mon = tw.TripwireMonitor()
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=1, module=0x07, room=0x98, aa1=0x10, ee=0, hp=72, max_hp=72)))
        mon.notify_discontinuity()
        # Loading a state with different aa1, ee, hp does not false-trip
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=2, module=0x07, room=0x98, aa1=0x22, ee=1, hp=24, max_hp=72)))


class TestTripwireRunnerWiring(unittest.TestCase):
    """Review 2026-12-02 HIGH 5: tripwires must be switchable and must fail runs."""

    def test_receipt_records_off_when_not_attached(self) -> None:
        self.assertEqual(tw.receipt_summary(None), {"tripwires": "off"})
        self.assertFalse(tw.tripped(None))
        self.assertIsNone(tw.make_monitor(False))

    def test_receipt_records_hit(self) -> None:
        mon = tw.make_monitor(True)
        self.assertEqual(tw.receipt_summary(mon)["hit"], None)
        mon.check_frame(tw.FrameSnapshot(frame=1, module=0x07, room=0x10))
        mon.check_frame(tw.FrameSnapshot(frame=2, module=0x00, room=0x10))
        summary = tw.receipt_summary(mon)
        self.assertEqual(summary["tripwires"], "on")
        self.assertEqual(summary["hit"]["name"], tw.TRIPWIRE_MODULE_ZERO)
        self.assertTrue(tw.tripped(mon))

    def test_runtime_reset_keeps_latched_hit(self) -> None:
        import lakesnes_gauntlet as lg

        mon = tw.make_monitor(True)
        mon.check_frame(tw.FrameSnapshot(frame=1, module=0x07))
        mon.check_frame(tw.FrameSnapshot(frame=2, module=0x00))
        rt = lg.LakeSnesRuntime.__new__(lg.LakeSnesRuntime)
        rt.lib = SimpleNamespace(gauntlet_reset=lambda ctx, hard: None)
        rt._ctx = 1
        rt.tripwires = mon
        rt.reset(hard=True)
        self.assertTrue(mon.tripped)

    def test_gauntlet_main_exits_nonzero_on_hit_without_strict(self) -> None:
        import contextlib
        import io
        from unittest import mock

        import lakesnes_gauntlet as lg

        report = {
            "label": "t", "build": {"rom_sha256": "0" * 64}, "timing_status": "x",
            "performance": {"frames_run": 1, "emulation_seconds": 0, "effective_fps": 0, "wall_seconds": 0},
            "total_scenarios": 1, "passed": 1, "failed": 0, "scenarios": [], "contact_sheets": [],
            "tripwires": "on", "frames_checked": 2,
            "hit": {"name": "module_zero", "frame": 2, "reason": "r", "details": {}, "artifacts": {}},
        }
        with mock.patch.object(lg, "run_gauntlet", return_value=report) as run, \
             contextlib.redirect_stdout(io.StringIO()):
            rc = lg.main(["--rom", "/nonexistent.sfc", "--tripwires"])
        self.assertEqual(rc, 1)
        self.assertTrue(run.call_args.kwargs["tripwires"])


if __name__ == "__main__":
    unittest.main()
