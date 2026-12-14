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

    def test_oam_kill_frame_write_is_counted_not_failed(self) -> None:
        kill = dict(oam_kill_frame_pc=0x06DCA5, oam_kill_frame_addr=0x082C, oam_kill_frame_base=0x0800,
                    oam_kill_frame_size=32, oam_kill_frame_sprite=0x0503, oam_kill_frame_e40=0x0B,
                    oam_kill_frame_state=6, oam_kill_frame_slots=1 << 3)
        with mock.patch.dict(os.environ, {}):
            os.environ.pop("OOS_TRIPWIRE_OAM_KILL_FRAME_STRICT", None)
            mon = tw.TripwireMonitor()
        self.assertFalse(mon.config.oam_kill_frame_strict)
        # Boot code before the title is not counted.
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=1, module=0x00, **kill)))
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=2, module=0x07, room=0x1A, **kill)))
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(
            frame=3, module=0x07, **{**kill, "oam_kill_frame_slots": 0b11})))
        self.assertFalse(mon.tripped)
        summary = tw.receipt_summary(mon)[tw.OAM_KILL_FRAME_OVERRUN]
        self.assertEqual((summary["count"], summary["frames"]), (3, 2))
        first = summary["first"]
        self.assertEqual((first["frame"], first["pc"], first["sprite_type"], first["sprite_slot"]),
                         (2, "$06DCA5", 0x05, 3))
        self.assertEqual((first["slots_past"], first["state"], first["shadow_routine"]), (4, 6, True))
        self.assertEqual(summary["last"]["frame"], 3)
        # A hard overrun in the same frame as a kill-frame write still trips.
        hit = mon.check_frame(tw.FrameSnapshot(
            frame=4, module=0x07, oam_alloc_overrun_pc=0x30CE02, oam_alloc_overrun_addr=0x0808,
            oam_alloc_overrun_base=0x0800, oam_alloc_overrun_size=8, oam_alloc_overrun_sprite=0x1403,
            oam_alloc_overrun_state=9, **kill))
        assert hit is not None
        self.assertEqual(hit.name, tw.TRIPWIRE_OAM_ALLOC_OVERRUN)
        self.assertEqual(hit.details["state"], 9)
        self.assertEqual(tw.receipt_summary(mon)[tw.OAM_KILL_FRAME_OVERRUN]["count"], 4)
        # Strict mode restores the hard failure; a fresh monitor reports zero.
        with mock.patch.dict(os.environ, {"OOS_TRIPWIRE_OAM_KILL_FRAME_STRICT": "1"}):
            strict = tw.TripwireMonitor()
        self.assertIsNone(strict.check_frame(tw.FrameSnapshot(frame=1, module=0x07)))
        shit = strict.check_frame(tw.FrameSnapshot(frame=2, module=0x07, **kill))
        assert shit is not None
        self.assertEqual(shit.name, tw.TRIPWIRE_OAM_ALLOC_OVERRUN)
        self.assertTrue(shit.details["kill_frame"])
        self.assertEqual(tw.receipt_summary(tw.make_monitor(True))[tw.OAM_KILL_FRAME_OVERRUN]["count"], 0)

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

    def test_ee_change_allows_village_hole_drop_and_pit_falls(self) -> None:
        # Village cliff ledge-hop into registered hole -> room $FE
        # (integrated-1213/tester/runs/i2/run.json, usdasm/bank_07.asm:1967,2017-2052,4342).
        mon = tw.TripwireMonitor()
        # Settled in Kalyxo village (OW area $23) before ledge drop.
        self.assertIsNone(
            mon.check_frame(tw.FrameSnapshot(frame=1, module=0x09, sub=0, area=0x23, room=0x0104, ee=0))
        )
        # LinkState_HoppingSouthOW ($5D=$0B) sets $EE=$02 on takeoff while module=$09, sub=0.
        self.assertIsNone(
            mon.check_frame(
                tw.FrameSnapshot(frame=2, module=0x09, sub=0, area=0x23, room=0x0104, ee=2, link_state=0x0B)
            )
        )
        # Landing onto the hole sets $5D=$01 (LinkState_Pits), $5B=1 (SLIP), and STZ $EE (2 -> 0).
        self.assertIsNone(
            mon.check_frame(
                tw.FrameSnapshot(
                    frame=3, module=0x09, sub=0, area=0x23, room=0x0104, ee=0, link_state=0x01, fall_state=1
                )
            )
        )
        # Falling into the hole ($5B=2) and transitioning via module $11 to room $FE.
        self.assertIsNone(
            mon.check_frame(
                tw.FrameSnapshot(
                    frame=4, module=0x09, sub=0, area=0x23, room=0x0104, ee=0, link_state=0x01, fall_state=2
                )
            )
        )
        self.assertIsNone(
            mon.check_frame(
                tw.FrameSnapshot(
                    frame=5, module=0x11, sub=7, area=0x00, room=0x00FE, ee=0, link_state=0x01, fall_state=3
                )
            )
        )
        self.assertIsNone(
            mon.check_frame(tw.FrameSnapshot(frame=6, module=0x07, sub=0, area=0x00, room=0x00FE, ee=0))
        )
        self.assertFalse(mon.tripped)

        # Horizontal/diagonal OW ledge hops ($5D=$0C/$0D/$0E) landing on solid ground ($5D=$00) pass.
        for hop_state in (0x0C, 0x0D, 0x0E):
            mon_hop = tw.TripwireMonitor()
            self.assertIsNone(mon_hop.check_frame(tw.FrameSnapshot(frame=1, module=0x09, sub=0, area=0x23, ee=0)))
            self.assertIsNone(
                mon_hop.check_frame(
                    tw.FrameSnapshot(frame=2, module=0x09, sub=0, area=0x23, ee=2, link_state=hop_state)
                )
            )
            self.assertIsNone(
                mon_hop.check_frame(tw.FrameSnapshot(frame=3, module=0x09, sub=0, area=0x23, ee=0, link_state=0x00))
            )
            self.assertFalse(mon_hop.tripped)

        # Underworld pit fall changing $EE (e.g. dual-tier drop) passes.
        mon_pit = tw.TripwireMonitor()
        self.assertIsNone(
            mon_pit.check_frame(
                tw.FrameSnapshot(frame=1, module=0x07, sub=0, room=0x013B, ee=0, link_state=0x01, fall_state=2)
            )
        )
        self.assertIsNone(
            mon_pit.check_frame(
                tw.FrameSnapshot(frame=2, module=0x07, sub=0, room=0x013B, ee=1, link_state=0x02, fall_state=0)
            )
        )
        self.assertFalse(mon_pit.tripped)

        # Control: unexplained $EE flip while settled on OW ($5D=0, $5B=0) still trips.
        mon_ctrl_ow = tw.TripwireMonitor()
        self.assertIsNone(mon_ctrl_ow.check_frame(tw.FrameSnapshot(frame=1, module=0x09, sub=0, area=0x23, ee=0)))
        hit_ow = mon_ctrl_ow.check_frame(tw.FrameSnapshot(frame=2, module=0x09, sub=0, area=0x23, ee=2))
        self.assertIsNotNone(hit_ow)
        assert hit_ow is not None
        self.assertEqual(hit_ow.name, tw.TRIPWIRE_EE_UNEXPECTED_CHANGE)
        self.assertEqual(hit_ow.details["prev_ee"], 0)
        self.assertEqual(hit_ow.details["ee"], 2)
        self.assertEqual(hit_ow.details["link_state"], 0)
        self.assertEqual(hit_ow.details["fall_state"], 0)

        # Control: non-pit/non-ledge Link state (e.g. $5D=$02 recoil) does not mask $EE corruption.
        mon_ctrl_rec = tw.TripwireMonitor()
        self.assertIsNone(
            mon_ctrl_rec.check_frame(tw.FrameSnapshot(frame=1, module=0x07, sub=0, room=0xCE, ee=0, link_state=0x02))
        )
        hit_rec = mon_ctrl_rec.check_frame(
            tw.FrameSnapshot(frame=2, module=0x07, sub=0, room=0xCE, ee=1, link_state=0x02)
        )
        self.assertIsNotNone(hit_rec)
        assert hit_rec is not None
        self.assertEqual(hit_rec.name, tw.TRIPWIRE_EE_UNEXPECTED_CHANGE)

    def test_ee_change_near_a_pit_is_not_a_fall(self) -> None:
        # Core/ram.asm SLIP: 1 is proximity only. Keep checking ordinary walking.
        for slip in (1, 0xFF, 2, 3):
            with self.subTest(slip=slip):
                mon = tw.TripwireMonitor()
                self.assertIsNone(mon.check_frame(tw.FrameSnapshot(
                    frame=1, module=0x07, room=0xCE, ee=0, link_state=0, fall_state=slip)))
                hit = mon.check_frame(tw.FrameSnapshot(frame=2, module=0x07, room=0xCE, ee=1))
                if slip in (2, 3):
                    self.assertIsNone(hit)
                else:
                    self.assertIsNotNone(hit)
                    self.assertEqual(hit.name, tw.TRIPWIRE_EE_UNEXPECTED_CHANGE)

    def test_ee_pit_and_ledge_runtime_wram_reads(self) -> None:
        rt = _FakeRuntime()
        rt.w8(tw.WRAM_MODULE, 0x09)
        rt.w8(tw.WRAM_SUB, 0)
        rt.w8(tw.WRAM_AREA, 0x23)
        rt.w16(tw.WRAM_ROOM, 0x0104)
        mon = tw.TripwireMonitor()

        # Frame 1: settled on village cliff ($EE=0, $5D=0, $5B=0).
        rt.frames_run = 1
        self.assertIsNone(mon.check_runtime(rt))

        # Frame 2: south ledge hop takeoff ($5D=$0B, $EE=2) -> allowed.
        rt.frames_run = 2
        rt.w8(tw.WRAM_LINK_STATE, 0x0B)
        rt.w8(tw.WRAM_LAYER_EE, 2)
        self.assertIsNone(mon.check_runtime(rt))

        # Frame 3: land on hole ($5D=$01, $5B=1, $EE=0) -> allowed.
        rt.frames_run = 3
        rt.w8(tw.WRAM_LINK_STATE, 0x01)
        rt.w8(tw.WRAM_FALL_STATE, 1)
        rt.w8(tw.WRAM_LAYER_EE, 0)
        self.assertIsNone(mon.check_runtime(rt))

        # Frame 4: settled back to normal ($5D=0, $5B=0, $EE=0) -> allowed.
        rt.frames_run = 4
        rt.w8(tw.WRAM_LINK_STATE, 0x00)
        rt.w8(tw.WRAM_FALL_STATE, 0)
        self.assertIsNone(mon.check_runtime(rt))

        # Frame 5 (control): unexplained $EE flip with $5D=0, $5B=0 -> trips.
        rt.frames_run = 5
        rt.w8(tw.WRAM_LAYER_EE, 1)
        hit = mon.check_runtime(rt)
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
    def test_maku_entry_black_screen_diagnostic(self):
        # i63 on 91c67bba stayed dark in the room $012 landing wipe.
        with mock.patch.dict(os.environ, OOS_TRIPWIRE_BLACK_SCREEN="0"):
            self.assertFalse(tw.make_monitor(True).config.enable_black_screen)
        with mock.patch.dict(os.environ, OOS_TRIPWIRE_BLACK_SCREEN="1"):
            monitor = tw.make_monitor(True)
            self.assertIsNone(tw.make_monitor(False))

        def frame(i, dark=True):
            return tw.FrameSnapshot(frame=i, module=7, room=0x12, sub=15,
                                    forced_blank=dark, brightness=0 if dark else 15)

        # A visible frame between two short fades resets the streak.
        for i in range(1, 602):
            self.assertIsNone(monitor.check_frame(frame(i, i != 601)))
        for i in range(602, 1502):
            self.assertIsNone(monitor.check_frame(frame(i)))
        hit = monitor.check_frame(frame(1502))
        self.assertIsNotNone(hit)
        self.assertEqual(hit.name, tw.TRIPWIRE_BLACK_SCREEN)
        self.assertEqual(hit.details["streak_frames"], 901)
        self.assertEqual(hit.details["room"], 0x12)
        self.assertEqual(tw.receipt_summary(monitor)["hit"]["frame"], 1502)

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


def _build_synthetic_oam_bytes(entries: list[tuple[int, int, int, int, bool]]) -> bytes:
    """Build a 544-byte OAM buffer; entries are (slot, signed_x, y, tile, large)."""
    buf = bytearray(544)
    for i in range(128):
        buf[i * 4 + 1] = 0xF0  # parked default
    for slot, x, y, tile, large in entries:
        x9 = x & 0x1FF
        buf[slot * 4] = x9 & 0xFF
        buf[slot * 4 + 1] = y & 0xFF
        buf[slot * 4 + 2] = tile & 0xFF
        buf[slot * 4 + 3] = 0x00
        hi_bits = ((x9 >> 8) & 1) | (2 if large else 0)
        buf[512 + (slot >> 2)] |= hi_bits << ((slot & 3) * 2)
    return bytes(buf)


def _write_synthetic_requirements(tmp_dir: str) -> Path:
    doc = {
        "schema": tw.SPRITE_REQUIREMENTS_SCHEMA,
        "sprites": [
            {"id": "0x03", "name": "Page0Sprite", "kind": "page0"},
            {"id": "0x09", "name": "DynamicSprite", "kind": "dynamic_vram"},
            {
                "id": "0x42",
                "name": "GreenSoldier",
                "kind": "static_sheet",
                "slot": 1,
                "allowed_sheets": ["0xBC"],
                "scope": "both",
                "alt_slot": {"slot": 3, "allowed_sheets": ["0x78"]},
                "overrides": [
                    {
                        "when": {"scope": "ow", "context_ids": ["0x23"], "phases": [0]},
                        "name": "IntroPatrol",
                        "slot": 1,
                        "allowed_sheets": ["0xAA"],
                        "alt_slot": None,
                    }
                ],
            },
            {
                "id": "0x07",
                "name": "BeanVendor",
                "kind": "static_sheet",
                "slot": 3,
                "allowed_sheets": ["0x9D"],
                "scope": "both",
                "overrides": [
                    {
                        "when": {"loaded_slot_not_in": {"slot": 3, "sheets": ["0x9D"]}},
                        "exempt": True,
                    }
                ],
            },
            {
                "id": "0x22",
                "name": "EmptyAllowedSprite",
                "kind": "static_sheet",
                "slot": 2,
                "allowed_sheets": ["0x00", "0xD3"],
                "scope": "both",
            },
        ],
    }
    path = Path(tmp_dir) / "sprite_requirements.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


class TestTripwireWave1Additions(unittest.TestCase):
    """L329 Wave 1 rules: lag_streak, offscreen_oam, sprite_sheet_mismatch (all default off)."""

    def test_new_rules_default_off_and_env_opt_in(self) -> None:
        env_clean = {
            k: v for k, v in os.environ.items()
            if k not in ("OOS_TRIPWIRE_LAG_STREAK", "OOS_TRIPWIRE_OFFSCREEN_OAM", "OOS_TRIPWIRE_SPRITE_SHEET")
        }
        with mock.patch.dict(os.environ, env_clean, clear=True):
            cfg = tw.TripwireConfig()
            self.assertFalse(cfg.enable_lag_streak)
            self.assertFalse(cfg.enable_offscreen_oam)
            self.assertFalse(cfg.enable_sprite_sheet_mismatch)

            # Default monitor ignores lag streaks, offscreen OAM, and sheet mismatches.
            mon = tw.TripwireMonitor(cfg)
            for f in range(1, 10):
                self.assertIsNone(
                    mon.check_frame(
                        tw.FrameSnapshot(
                            frame=f,
                            module=0x07,
                            sub=0,
                            room=0x20,
                            lag_frame=True,
                            nmi_sampled=True,
                            oam_entries=[{"slot": 0, "x": 100, "y": 10}],
                            sprite_slots=[(0, 0x09, 0x42)],
                            loaded_sprite_sheets=[0x80, 0x90, 0xA0, 0xB0],
                        )
                    )
                )
            self.assertFalse(mon.tripped)

        with mock.patch.dict(os.environ, {**env_clean, "OOS_TRIPWIRE_LAG_STREAK": "1"}, clear=True):
            cfg = tw.TripwireConfig()
            self.assertTrue(cfg.enable_lag_streak)
            self.assertFalse(cfg.enable_offscreen_oam)
            self.assertFalse(cfg.enable_sprite_sheet_mismatch)

        with mock.patch.dict(os.environ, {**env_clean, "OOS_TRIPWIRE_OFFSCREEN_OAM": "1"}, clear=True):
            cfg = tw.TripwireConfig()
            self.assertFalse(cfg.enable_lag_streak)
            self.assertTrue(cfg.enable_offscreen_oam)
            self.assertFalse(cfg.enable_sprite_sheet_mismatch)

        with mock.patch.dict(os.environ, {**env_clean, "OOS_TRIPWIRE_SPRITE_SHEET": "1"}, clear=True):
            cfg = tw.TripwireConfig()
            self.assertFalse(cfg.enable_lag_streak)
            self.assertFalse(cfg.enable_offscreen_oam)
            self.assertTrue(cfg.enable_sprite_sheet_mismatch)

    def test_lag_streak_triggers_via_lag_frame_and_resets(self) -> None:
        mon = tw.TripwireMonitor(tw.TripwireConfig(enable_lag_streak=True, lag_streak_frames=4))
        # Title screen never arms lag_streak.
        for f in range(1, 7):
            self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=f, module=0x00, lag_frame=True, nmi_sampled=True)))

        # Enter gameplay: 3 lag frames clean, non-lag resets streak.
        for f in range(7, 10):
            self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=f, module=0x07, lag_frame=True, nmi_sampled=True)))
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=10, module=0x07, lag_frame=False, nmi_sampled=True)))

        # 3 lag frames then nmi_sampled=False (forced-blank DMA) resets streak.
        for f in range(11, 14):
            self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=f, module=0x07, lag_frame=True, nmi_sampled=True)))
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=14, module=0x07, lag_frame=True, nmi_sampled=False)))

        # Non-gameplay module ($14 attract/demo) resets streak.
        for f in range(15, 18):
            self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=f, module=0x07, lag_frame=True, nmi_sampled=True)))
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=18, module=0x14, lag_frame=True, nmi_sampled=True)))

        # 3 lag frames then discontinuity resets streak.
        for f in range(19, 22):
            self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=f, module=0x07, lag_frame=True, nmi_sampled=True)))
        mon.notify_discontinuity()

        # 3 lag frames clean, 4th consecutive lag frame trips.
        for f in range(22, 25):
            self.assertIsNone(
                mon.check_frame(
                    tw.FrameSnapshot(frame=f, module=0x07, sub=0, room=0x44, frame_1a=0x55, lag_frame=True, nmi_sampled=True)
                )
            )
        hit = mon.check_frame(
            tw.FrameSnapshot(frame=25, module=0x07, sub=0, room=0x44, pc=0x008034, frame_1a=0x55, lag_frame=True, nmi_sampled=True)
        )
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit.name, tw.TRIPWIRE_LAG_STREAK)
        self.assertEqual(hit.details["streak_frames"], 4)
        self.assertEqual(hit.details["limit_frames"], 4)
        self.assertEqual(hit.details["frame_1a"], 0x55)
        self.assertFalse(hit.details["in_transition"])
        self.assertEqual(hit.details["pc"], "$008034")

        # Transition exemption skips sub != 0 and still catches settled sub == 0.
        mon_ex = tw.TripwireMonitor(
            tw.TripwireConfig(enable_lag_streak=True, lag_streak_frames=4, lag_streak_exempt_transitions=True)
        )
        for f in range(1, 7):
            self.assertIsNone(
                mon_ex.check_frame(tw.FrameSnapshot(frame=f, module=0x07, sub=1, lag_frame=True, nmi_sampled=True))
            )
        for f in range(7, 10):
            self.assertIsNone(
                mon_ex.check_frame(tw.FrameSnapshot(frame=f, module=0x07, sub=0, lag_frame=True, nmi_sampled=True))
            )
        hit_ex = mon_ex.check_frame(tw.FrameSnapshot(frame=10, module=0x07, sub=0, lag_frame=True, nmi_sampled=True))
        self.assertIsNotNone(hit_ex)
        assert hit_ex is not None
        self.assertEqual(hit_ex.name, tw.TRIPWIRE_LAG_STREAK)

    def test_lag_streak_frame_1a_fallback_and_check_runtime(self) -> None:
        mon = tw.TripwireMonitor(tw.TripwireConfig(enable_lag_streak=True, lag_streak_frames=4))
        # Advancing $7E001A stays clean.
        for f in range(1, 6):
            self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=f, module=0x09, frame_1a=f)))
        # 4 consecutive stalled $7E001A frames trip on the 4th stall (frame 9).
        for f in range(6, 9):
            self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=f, module=0x09, frame_1a=5)))
        hit = mon.check_frame(tw.FrameSnapshot(frame=9, module=0x09, frame_1a=5))
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit.name, tw.TRIPWIRE_LAG_STREAK)
        self.assertEqual(hit.details["streak_frames"], 4)

        # Runtime path reads stats.lag_frame + stats.nmi_sampled and dumps artifacts.
        with tempfile.TemporaryDirectory(prefix="oos-tw-lag-") as tmp:
            rt = _FakeRuntime()
            rt.w8(tw.WRAM_MODULE, 0x07)
            rt.w8(tw.WRAM_FRAME_1A, 0x22)
            mon_rt = tw.TripwireMonitor(
                tw.TripwireConfig(enable_lag_streak=True, lag_streak_frames=4, dump_dir=Path(tmp))
            )
            stats_lag = SimpleNamespace(
                end_pc=0x008034, wild_pc=0, spc_wait_ops=0, active_ops=100,
                oam_overflow_pc=0, oam_overflow_addr=0, lag_frame=1, nmi_sampled=1,
            )
            for f in range(1, 4):
                rt.frames_run = f
                self.assertIsNone(mon_rt.check_runtime(rt, stats_lag))
            rt.frames_run = 4
            hit_rt = mon_rt.check_runtime(rt, stats_lag)
            self.assertIsNotNone(hit_rt)
            assert hit_rt is not None
            self.assertEqual(hit_rt.name, tw.TRIPWIRE_LAG_STREAK)
            self.assertTrue(Path(hit_rt.artifacts["report"]).is_file())

    def test_offscreen_oam_bounds_parked_left_wrap_and_gating(self) -> None:
        mon = tw.TripwireMonitor(tw.TripwireConfig(enable_offscreen_oam=True))
        # Valid bounds, parked slots (Y >= $E0), and left-edge wrap (-16..-1) all pass.
        valid_entries = [
            {"slot": 0, "x": 0, "y": 24, "tile": 0x10},
            {"slot": 1, "x": 255, "y": 216, "tile": 0x11},
            {"slot": 2, "x": -16, "y": 100, "tile": 0x12},   # x9 = 496
            {"slot": 3, "x": -1, "y": 100, "tile": 0x13},    # x9 = 511
            {"slot": 4, "x": -128, "y": 0xE0, "tile": 0x00}, # parked
            {"slot": 5, "x": -200, "y": 0xF0, "tile": 0x00}, # parked
        ]
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=1, module=0x07, sub=0, oam_entries=valid_entries)))

        # Gated out during non-playable modules and transitions (sub != 0).
        bad_hud = [{"slot": 7, "x": 120, "y": 23, "tile": 0x20}]
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=2, module=0x0E, sub=0, oam_entries=bad_hud)))
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=3, module=0x07, sub=1, oam_entries=bad_hud)))

        # Y = 23 (above top bound 24) trips in settled play.
        hit_top = mon.check_frame(
            tw.FrameSnapshot(
                frame=4,
                module=0x07,
                sub=0,
                room=0x28,
                oam_entries=[
                    {"slot": 0, "x": 100, "y": 100},
                    {"slot": 7, "x": 120, "y": 23, "tile": 0x20},
                    {"slot": 8, "x": -200, "y": 0xF0},
                ],
            )
        )
        self.assertIsNotNone(hit_top)
        assert hit_top is not None
        self.assertEqual(hit_top.name, tw.TRIPWIRE_OFFSCREEN_OAM)
        self.assertEqual(hit_top.details["violation_count"], 1)
        self.assertEqual(hit_top.details["active_oam"], 2)
        self.assertEqual(hit_top.details["sample"]["slot"], 7)
        self.assertEqual(hit_top.details["sample"]["y"], 23)
        self.assertEqual(hit_top.details["pc"], "$008034")

        # Y = 217 (below 216, < $E0) trips.
        mon_bot = tw.TripwireMonitor(tw.TripwireConfig(enable_offscreen_oam=True))
        hit_bot = mon_bot.check_frame(
            tw.FrameSnapshot(frame=1, module=0x09, sub=0, oam_entries=[{"slot": 3, "x": 80, "y": 217}])
        )
        self.assertIsNotNone(hit_bot)
        assert hit_bot is not None
        self.assertEqual(hit_bot.details["sample"]["y"], 217)

        # X = -17 (x9 = 495, past left-edge clip) and X = -256 (x9 = 256) both trip.
        for bad_x, expected_x9 in ((-17, 495), (-256, 256)):
            mon_x = tw.TripwireMonitor(tw.TripwireConfig(enable_offscreen_oam=True))
            hit_x = mon_x.check_frame(
                tw.FrameSnapshot(frame=1, module=0x09, sub=0, oam_entries=[{"slot": 2, "x": bad_x, "y": 100}])
            )
            self.assertIsNotNone(hit_x)
            assert hit_x is not None
            self.assertEqual(hit_x.details["sample"]["x"], bad_x)
            self.assertEqual(hit_x.details["sample"]["x9"], expected_x9)

        # Raw 544-byte OAM buffer decoding catches X = -17 with high-table X MSB set.
        oam_raw = _build_synthetic_oam_bytes([(1, 120, 100, 0x10, False), (9, -17, 100, 0x22, True)])
        mon_raw = tw.TripwireMonitor(tw.TripwireConfig(enable_offscreen_oam=True))
        hit_raw = mon_raw.check_frame(tw.FrameSnapshot(frame=1, module=0x07, sub=0, oam_bytes=oam_raw))
        self.assertIsNotNone(hit_raw)
        assert hit_raw is not None
        self.assertEqual(hit_raw.details["sample"]["slot"], 9)
        self.assertEqual(hit_raw.details["sample"]["x"], -17)
        self.assertEqual(hit_raw.details["sample"]["x9"], 495)
        self.assertTrue(hit_raw.details["sample"]["large"])

        # Custom bounds (both positive and negative oam_x_min) are honored.
        mon_neg = tw.TripwireMonitor(tw.TripwireConfig(enable_offscreen_oam=True, oam_x_min=-32))
        self.assertIsNone(
            mon_neg.check_frame(tw.FrameSnapshot(frame=1, module=0x09, sub=0, oam_entries=[{"slot": 0, "x": -24, "y": 100}]))
        )
        self.assertIsNotNone(
            mon_neg.check_frame(tw.FrameSnapshot(frame=2, module=0x09, sub=0, oam_entries=[{"slot": 0, "x": -33, "y": 100}]))
        )

        # check_runtime passes only_visible=False to read_oam_entries so off-screen X entries are seen.
        class _OamRuntime(_FakeRuntime):
            def __init__(self):
                super().__init__()
                self.seen_only_visible: list[bool] = []

            def read_oam_entries(self, *, only_visible: bool = False):
                self.seen_only_visible.append(only_visible)
                return [SimpleNamespace(index=5, x=-20, y=100, tile=0x20, large=True)]

        rt = _OamRuntime()
        rt.w8(tw.WRAM_MODULE, 0x07)
        rt.w8(tw.WRAM_SUB, 0)
        rt.frames_run = 12
        mon_rt = tw.TripwireMonitor(tw.TripwireConfig(enable_offscreen_oam=True))
        hit_rt = mon_rt.check_runtime(rt)
        self.assertEqual(rt.seen_only_visible, [False])
        self.assertIsNotNone(hit_rt)
        assert hit_rt is not None
        self.assertEqual(hit_rt.name, tw.TRIPWIRE_OFFSCREEN_OAM)
        self.assertEqual(hit_rt.details["sample"]["slot"], 5)

    def test_sprite_sheet_mismatch_at_spawn_synthetic_json(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-tw-reqs-") as tmp:
            req_path = _write_synthetic_requirements(tmp)

            # 1. Mismatch on spawn trips with full diagnostic payload.
            mon = tw.TripwireMonitor(
                tw.TripwireConfig(enable_sprite_sheet_mismatch=True, sprite_requirements_path=req_path)
            )
            hit = mon.check_frame(
                tw.FrameSnapshot(
                    frame=10,
                    module=0x07,
                    sub=0,
                    indoors=1,
                    room=0x28,
                    spriteset=0x05,
                    sprite_slots=[(4, 0x09, 0x42)],
                    loaded_sprite_sheets=[0x80, 0x90, 0xA0, 0xB0],
                    slot_nonblank_counts=[20, 20, 20, 20],
                )
            )
            self.assertIsNotNone(hit)
            assert hit is not None
            self.assertEqual(hit.name, tw.TRIPWIRE_SPRITE_SHEET_MISMATCH)
            self.assertEqual(hit.details["sprite_slot"], 4)
            self.assertEqual(hit.details["sprite_id"], "$42")
            self.assertEqual(hit.details["required_slot"], 1)
            self.assertEqual(hit.details["allowed_sheets"], ["$BC"])
            self.assertEqual(hit.details["loaded_sheet"], "$90")
            self.assertEqual(hit.details["pc"], "$008034")

            # 2. Primary match, alt_slot match, page0, dynamic_vram, unmapped, exempt, empty-allowed, and custom_slot pass.
            mon_ok = tw.TripwireMonitor(
                tw.TripwireConfig(enable_sprite_sheet_mismatch=True, sprite_requirements_path=req_path)
            )
            # Primary match (0x42 needs slot 1 == 0xBC)
            self.assertIsNone(
                mon_ok.check_frame(
                    tw.FrameSnapshot(
                        frame=1, module=0x07, sub=0, indoors=1, room=0x01,
                        sprite_slots=[(0, 0x09, 0x42)],
                        loaded_sprite_sheets=[0x80, 0xBC, 0xA0, 0xB0],
                    )
                )
            )
            # Alt slot match (0x42 alt_slot 3 == 0x78)
            self.assertIsNone(
                mon_ok.check_frame(
                    tw.FrameSnapshot(
                        frame=2, module=0x07, sub=0, indoors=1, room=0x02,
                        sprite_slots=[(1, 0x09, 0x42)],
                        loaded_sprite_sheets=[0x80, 0x90, 0xA0, 0x78],
                    )
                )
            )
            # Page-0 (0x03), dynamic_vram (0x09), unmapped (0xFE), exempt override (0x07), empty-allowed (0x22)
            self.assertIsNone(
                mon_ok.check_frame(
                    tw.FrameSnapshot(
                        frame=3, module=0x07, sub=0, indoors=1, room=0x03,
                        sprite_slots=[(0, 0x09, 0x03), (1, 0x09, 0x09), (2, 0x09, 0xFE), (3, 0x09, 0x07), (4, 0x09, 0x22)],
                        loaded_sprite_sheets=[None, None, None, 0x88],
                        slot_nonblank_counts=[0, 0, 0, 20],
                    )
                )
            )
            # Phase-0 OW area 0x23 override accepts 0xAA in slot 1 for 0x42
            self.assertIsNone(
                mon_ok.check_frame(
                    tw.FrameSnapshot(
                        frame=4, module=0x09, sub=0, indoors=0, area=0x23, ow_phase=0,
                        sprite_slots=[(0, 0x09, 0x42)],
                        loaded_sprite_sheets=[0x80, 0xAA, 0xA0, 0xB0],
                    )
                )
            )
            # Custom streamed VRAM slot (loaded=None, nonblank >= 16) is skipped per scene_check.py custom_slot guard.
            self.assertIsNone(
                mon_ok.check_frame(
                    tw.FrameSnapshot(
                        frame=5, module=0x07, sub=0, indoors=1, room=0x05,
                        sprite_slots=[(0, 0x09, 0x42)],
                        loaded_sprite_sheets=[0x80, None, 0xA0, 0xB0],
                        slot_nonblank_counts=[20, 16, 20, 20],
                    )
                )
            )

            # 3. Truly blank required slot (loaded=None, nonblank=0) still trips.
            mon_blank = tw.TripwireMonitor(
                tw.TripwireConfig(enable_sprite_sheet_mismatch=True, sprite_requirements_path=req_path)
            )
            hit_blank = mon_blank.check_frame(
                tw.FrameSnapshot(
                    frame=1, module=0x07, sub=0, indoors=1, room=0x05,
                    sprite_slots=[(0, 0x09, 0x42)],
                    loaded_sprite_sheets=[0x80, None, 0xA0, 0xB0],
                    slot_nonblank_counts=[20, 0, 20, 20],
                )
            )
            self.assertIsNotNone(hit_blank)
            assert hit_blank is not None
            self.assertEqual(hit_blank.details["loaded_sheet"], "blank")

    def test_sprite_sheet_mismatch_spawn_lifecycle_deferrals_and_resets(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-tw-life-") as tmp:
            req_path = _write_synthetic_requirements(tmp)

            # Spawn-only + pause menu preservation + respawn detection.
            mon = tw.TripwireMonitor(
                tw.TripwireConfig(enable_sprite_sheet_mismatch=True, sprite_requirements_path=req_path)
            )
            # Frame 1: valid spawn in slot 0
            self.assertIsNone(
                mon.check_frame(
                    tw.FrameSnapshot(
                        frame=1, module=0x07, sub=0, indoors=1, room=0x10,
                        sprite_slots=[(0, 0x09, 0x42)],
                        loaded_sprite_sheets=[0x80, 0xBC, 0xA0, 0xB0],
                    )
                )
            )
            # Frame 2: sheets change mid-room, no new spawn -> does NOT trip.
            self.assertIsNone(
                mon.check_frame(
                    tw.FrameSnapshot(
                        frame=2, module=0x07, sub=0, indoors=1, room=0x10,
                        sprite_slots=[(0, 0x09, 0x42)],
                        loaded_sprite_sheets=[0x80, 0x90, 0xA0, 0xB0],
                    )
                )
            )
            # Frame 3-4: pause menu round-trip preserves live sprite state -> no spurious re-check.
            self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=3, module=0x0E, sub=0, room=0x10)))
            self.assertIsNone(
                mon.check_frame(
                    tw.FrameSnapshot(
                        frame=4, module=0x07, sub=0, indoors=1, room=0x10,
                        sprite_slots=[(0, 0x09, 0x42)],
                        loaded_sprite_sheets=[0x80, 0x90, 0xA0, 0xB0],
                    )
                )
            )
            # Frame 5: dying state ($02) ignored; Frame 6: respawn ($09) with bad sheets trips!
            self.assertIsNone(
                mon.check_frame(
                    tw.FrameSnapshot(
                        frame=5, module=0x07, sub=0, indoors=1, room=0x10,
                        sprite_slots=[(0, 0x02, 0x42)],
                        loaded_sprite_sheets=[0x80, 0x90, 0xA0, 0xB0],
                    )
                )
            )
            hit_respawn = mon.check_frame(
                tw.FrameSnapshot(
                    frame=6, module=0x07, sub=0, indoors=1, room=0x10,
                    sprite_slots=[(0, 0x09, 0x42)],
                    loaded_sprite_sheets=[0x80, 0x90, 0xA0, 0xB0],
                )
            )
            self.assertIsNotNone(hit_respawn)
            assert hit_respawn is not None
            self.assertEqual(hit_respawn.name, tw.TRIPWIRE_SPRITE_SHEET_MISMATCH)

            # Transition (sub != 0) & forced_blank defer evaluation until settled unblanked play.
            mon_def = tw.TripwireMonitor(
                tw.TripwireConfig(enable_sprite_sheet_mismatch=True, sprite_requirements_path=req_path)
            )
            self.assertIsNone(
                mon_def.check_frame(
                    tw.FrameSnapshot(
                        frame=1, module=0x07, sub=1, indoors=1, room=0x11,
                        sprite_slots=[(2, 0x09, 0x42)],
                        loaded_sprite_sheets=[0x80, 0x90, 0xA0, 0xB0],
                    )
                )
            )
            self.assertIsNone(
                mon_def.check_frame(
                    tw.FrameSnapshot(
                        frame=2, module=0x07, sub=0, indoors=1, room=0x11, forced_blank=True,
                        sprite_slots=[(2, 0x09, 0x42)],
                        loaded_sprite_sheets=[0x80, 0x90, 0xA0, 0xB0],
                    )
                )
            )
            hit_settled = mon_def.check_frame(
                tw.FrameSnapshot(
                    frame=3, module=0x07, sub=0, indoors=1, room=0x11, forced_blank=False,
                    sprite_slots=[(2, 0x09, 0x42)],
                    loaded_sprite_sheets=[0x80, 0x90, 0xA0, 0xB0],
                )
            )
            self.assertIsNotNone(hit_settled)

            # Init state ($08) defers 1 settled frame so 1-frame NMI DMA uploads can land.
            mon_init = tw.TripwireMonitor(
                tw.TripwireConfig(enable_sprite_sheet_mismatch=True, sprite_requirements_path=req_path)
            )
            self.assertIsNone(
                mon_init.check_frame(
                    tw.FrameSnapshot(
                        frame=1, module=0x07, sub=0, indoors=1, room=0x12,
                        sprite_slots=[(1, 0x08, 0x42)],
                        loaded_sprite_sheets=[0x80, 0x90, 0xA0, 0xB0],
                    )
                )
            )
            # NMI DMA lands on frame 2 -> passes!
            self.assertIsNone(
                mon_init.check_frame(
                    tw.FrameSnapshot(
                        frame=2, module=0x07, sub=0, indoors=1, room=0x12,
                        sprite_slots=[(1, 0x09, 0x42)],
                        loaded_sprite_sheets=[0x80, 0xBC, 0xA0, 0xB0],
                    )
                )
            )
            # Load module ($06) resets spawn state so slot 1 + $42 is checked fresh in next room.
            self.assertIsNone(mon_init.check_frame(tw.FrameSnapshot(frame=3, module=0x06, sub=0)))
            self.assertIsNone(
                mon_init.check_frame(
                    tw.FrameSnapshot(
                        frame=4, module=0x07, sub=0, indoors=1, room=0x12,
                        sprite_slots=[(1, 0x08, 0x42)],
                        loaded_sprite_sheets=[0x80, 0x90, 0xA0, 0xB0],
                    )
                )
            )
            # Still wrong sheet after 1-frame init deferral -> trips on frame 5.
            hit_after_init = mon_init.check_frame(
                tw.FrameSnapshot(
                    frame=5, module=0x07, sub=0, indoors=1, room=0x12,
                    sprite_slots=[(1, 0x08, 0x42)],
                    loaded_sprite_sheets=[0x80, 0x90, 0xA0, 0xB0],
                )
            )
            self.assertIsNotNone(hit_after_init)

    def test_sprite_sheet_mismatch_runtime_lazy_scene_check_and_compat_fallback(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-tw-rt-") as tmp:
            req_path = _write_synthetic_requirements(tmp)

            # 1. check_runtime only invokes sheet resolver on static-sheet sprite spawns.
            resolver_calls: list[int] = []

            def fake_resolver(_rt: object, spriteset: int):
                resolver_calls.append(spriteset)
                return ([0x80, 0x90, 0xA0, 0xB0], [20, 20, 20, 20], [0x80, 0x90, 0xA0, 0xB0])

            rt = _FakeRuntime()
            rt.w8(tw.WRAM_MODULE, 0x07)
            rt.w8(tw.WRAM_SUB, 0)
            rt.w8(tw.WRAM_INDOORS, 1)
            rt.w16(tw.WRAM_ROOM, 0x0040)
            rt.w8(tw.WRAM_SPRSET1, 0x12)
            # Spawn only a Page-0 sprite (0x03) first -> resolver must NOT be called.
            rt.w8(tw.WRAM_SPR_STATE + 0, 0x09)
            rt.w8(tw.WRAM_SPR_ID + 0, 0x03)

            mon = tw.TripwireMonitor(
                tw.TripwireConfig(
                    enable_sprite_sheet_mismatch=True,
                    sprite_requirements_path=req_path,
                    sprite_sheet_resolver=fake_resolver,
                )
            )
            rt.frames_run = 1
            self.assertIsNone(mon.check_runtime(rt))
            self.assertEqual(resolver_calls, [])

            # Now spawn a static-sheet sprite (0x42) in slot 4 -> resolver runs once and trips.
            rt.w8(tw.WRAM_SPR_STATE + 4, 0x09)
            rt.w8(tw.WRAM_SPR_ID + 4, 0x42)
            rt.frames_run = 2
            hit = mon.check_runtime(rt)
            self.assertEqual(resolver_calls, [0x12])
            self.assertIsNotNone(hit)
            assert hit is not None
            self.assertEqual(hit.name, tw.TRIPWIRE_SPRITE_SHEET_MISMATCH)
            self.assertEqual(hit.details["spriteset"], 0x12)

            # 2. _resolve_runtime_sprite_sheets reuses scene_check SheetIndex + caches Page-1 VRAM bytes.
            slot_holds_calls = 0

            class _FakeSheetIndex:
                def __init__(self, rom: bytes):
                    self.rom = rom

                def blockset(self, spriteset: int) -> list[int]:
                    return [0x80, 0xBC, 0xA0, 0xB0]

                def slot_holds(self, chars: list[tuple[int, ...]]) -> tuple[int | None, int, int]:
                    nonlocal slot_holds_calls
                    slot_holds_calls += 1
                    tag = chars[0][0]
                    if tag == 1:
                        return (0x80, 10, 20)  # 10 >= max(4, 5) -> match
                    if tag == 2:
                        return (0xBC, 3, 20)   # 3 < max(4, 5) -> None
                    if tag == 3:
                        return (0xA0, 2, 4)    # 2 < max(4, 1) -> None
                    return (0xB0, 16, 16)

            fake_sc = SimpleNamespace(
                DEFAULT_OBSEL_PAGE1=0x5000,
                SheetIndex=_FakeSheetIndex,
                decode_vram_tile=lambda vram, word_addr: (vram[(word_addr & 0x7FFF) * 2],),
                canon3=lambda px: px,
            )
            page1_vram = bytearray(0x2000)
            for s_idx, tag in enumerate((1, 2, 3, 4)):
                page1_vram[s_idx * 64 * 32] = tag

            class _VramRuntime:
                rom_bytes = bytes(0x6000)

                def ppu_snapshot(self):
                    return {"obj_tile_adr2": 0x5000}

                def read_vram_bytes(self, byte_addr: int, byte_count: int) -> bytes:
                    assert byte_addr == 0xA000 and byte_count == 0x2000
                    return bytes(page1_vram)

            mon_sc = tw.TripwireMonitor(
                tw.TripwireConfig(enable_sprite_sheet_mismatch=True, sprite_requirements_path=req_path)
            )
            with mock.patch.object(tw, "_try_import_scene_check", return_value=fake_sc), \
                 mock.patch.dict(tw._SHEET_INDEX_CACHE, {}, clear=True):
                res1 = mon_sc._resolve_runtime_sprite_sheets(_VramRuntime(), 0x05)
                res2 = mon_sc._resolve_runtime_sprite_sheets(_VramRuntime(), 0x05)
            self.assertEqual(res1, ((0x80, None, None, 0xB0), (20, 20, 4, 16), (0x80, 0xBC, 0xA0, 0xB0)))
            self.assertEqual(res2, res1)
            self.assertEqual(slot_holds_calls, 4)  # second call hit _vram_slot_cache

            # 3. Compat-module fallback works when Data/qa/sprite_requirements.json is absent.
            fake_cssc = SimpleNamespace(
                PAGE0_INDEPENDENT_SPRITES={0x03: "Page0Fallback"},
                DYNAMIC_VRAM_SPRITES={0x09: {"name": "DynFallback"}},
                SPRITE_SHEET_RULES={
                    0x42: {"name": "SoldierFallback", "slot": 1, "sheets": {0xBC}, "scope": "both", "alt_slot": None},
                    0xAE: {"name": "SeaUrchin", "slot": 3, "sheets": {0x8C}, "scope": "both", "alt_slot": None},
                    0xAF: {"name": "DynOnlyTest", "slot": 3, "sheets": {0x82}, "scope": "both", "alt_slot": None},
                },
                SPRITE_OVERRIDES={
                    0xAE: [{
                        "when": {"scope": "dungeon", "context_ids": frozenset({0x34, 0x35})},
                        "exempt": True,
                        "dynamic_vram": {"name": "SeaUrchin_D4", "reads_slots": set(), "vram_slots": {3}},
                    }],
                    0xAF: [{
                        "when": {"scope": "dungeon", "context_ids": frozenset({0x35})},
                        "exempt": False,
                        "dynamic_vram": {"name": "DynOnlyTest_D4", "reads_slots": set(), "vram_slots": {3}},
                    }],
                },
            )
            reqs_fb = tw.SpriteSheetRequirements.from_compat_module(fake_cssc)
            self.assertIsNone(reqs_fb.resolve(0x03, "dungeon", 0x10))
            self.assertIsNone(reqs_fb.resolve(0x09, "dungeon", 0x10))
            self.assertEqual(reqs_fb.resolve(0x42, "dungeon", 0x10), ("SoldierFallback", 1, frozenset({0xBC}), None))
            self.assertIsNone(reqs_fb.resolve(0xAE, "dungeon", 0x35))
            self.assertEqual(reqs_fb.resolve(0xAE, "dungeon", 0x10), ("SeaUrchin", 3, frozenset({0x8C}), None))
            self.assertIsNone(reqs_fb.resolve(0xAF, "dungeon", 0x35))
            self.assertEqual(reqs_fb.resolve(0xAF, "dungeon", 0x10), ("DynOnlyTest", 3, frozenset({0x82}), None))

            # 4. If repo Data/qa/sprite_requirements.json is present, default loader parses it cleanly.
            if tw.DEFAULT_SPRITE_REQUIREMENTS_PATH.is_file():
                reqs_real = tw.load_sprite_sheet_requirements()
                self.assertEqual(Path(reqs_real.source).name, "sprite_requirements.json")
                self.assertIsNone(reqs_real.resolve(0x03, "dungeon", 0x10))
                resolved_42 = reqs_real.resolve(0x42, "dungeon", 0x10)
                self.assertIsNotNone(resolved_42)
                assert resolved_42 is not None
                self.assertEqual(resolved_42[1], 1)
                self.assertIn(0xBC, resolved_42[2])
                self.assertIsNone(reqs_real.resolve(0xAE, "dungeon", 0x34))
                self.assertIsNone(reqs_real.resolve(0xAE, "dungeon", 0x35))
                resolved_ae_10 = reqs_real.resolve(0xAE, "dungeon", 0x10)
                self.assertIsNotNone(resolved_ae_10)
                assert resolved_ae_10 is not None
                self.assertEqual(resolved_ae_10[1], 3)
                self.assertIn(0x8C, resolved_ae_10[2])
                self.assertIsNone(reqs_real.resolve(0x1D, "dungeon", 0x0075, spr_gfx=0x5E))
                self.assertIsNone(reqs_real.resolve(0x1D, "dungeon", 0x0084, spr_gfx=0x5E))
                self.assertIsNone(reqs_real.resolve(0x1D, "dungeon", 0x0085, spr_gfx=0x5E))
                self.assertIsNone(reqs_real.resolve(0x1D, "dungeon", 0x0086, spr_gfx=0x5E))
                resolved_1d_84_61 = reqs_real.resolve(0x1D, "dungeon", 0x0084, spr_gfx=0x61)
                self.assertIsNotNone(resolved_1d_84_61)
                assert resolved_1d_84_61 is not None
                self.assertEqual(resolved_1d_84_61[1], 3)
                self.assertIn(0x8E, resolved_1d_84_61[2])
                resolved_1d_73_5e = reqs_real.resolve(0x1D, "dungeon", 0x0073, spr_gfx=0x5E)
                self.assertIsNotNone(resolved_1d_73_5e)
                assert resolved_1d_73_5e is not None
                self.assertEqual(resolved_1d_73_5e[1], 3)
                self.assertIn(0x8E, resolved_1d_73_5e[2])


if __name__ == "__main__":
    unittest.main()
