#!/usr/bin/env python3
"""Compiled 65816 LakeSnes timing & parity tests for Swiftblade ($23) NMI upload.

Verifies Blade_SwiftTimingUpload (Sprites/NPCs/blade_brothers.asm) wired via
MidframeGuards_NmiDispatch (Core/nmi_uploads.asm) against stock Blade_NmiUpload
using CycleSnesHarness (Tests/test_nmi_arbiter_perf.py):
  - Exact symbol layout & compiled 6-tile idle delta ([3, 4, 11, 12, 19, 20]).
  - Idle swap (1 <-> 2) single-frame atomic upload (< 10,500 mc SlowROM vs
    stock ~34,310-34,694 mc) with byte-exact VRAM & arbiter-spend parity.
  - Bounded first load (0 -> 1, 0 -> 2; <= 4 tiles/VBlank, 12 frames, < 9,500 mc
    peak SlowROM vs stock ~27,394 mc) with byte-exact 48-tile VRAM & Blade_SyncRim.
  - Controls: constrained budget (256/79), palette rollover ($15=1),
    Nmi_CustomDmaUsed=1, absent/wrong-area ($8A=$2D), reload ($19=1/$1B=1/$0412=1),
    Swiftblade spin poses (3..10), Waveblade ($A0), and corrupt-cursor guard.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "Tests"
for _p in (ROOT, TESTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from test_bosses_sfx_polish import get_lakesnes_lib  # noqa: E402
from test_mask_abilities_phase2 import _parse_sym, _resolve_rom_and_sym  # noqa: E402
from test_nmi_arbiter_perf import (  # noqa: E402
    CycleSnesHarness,
    NMI_CUSTOM_DMA_USED,
    SLOT1_ARBITER_ACTIVE,
    VBLANK_BUDGET_REM,
    VBLANK_FRAME_SPENT,
)

BLADE_PENDING = 0x7F5ABD
BLADE_RESIDENT = 0x7F5ABE
BLADE_CURSOR = 0x7F5ABF

SPR_STATE = 0x0DD0
SPR_MISC_C = 0x0DE0
SPR_TYPE = 0x0E20
SPRID_BLADE_BROTHER = 0x87

EXPECTED_IDLE_DELTA = [3, 4, 11, 12, 19, 20]

# MidframeGuards_NmiDispatch continuations ($008B50 / $008B2A, title-range $008B67).
NMI_DISPATCH_EXITS = {0x008B50, 0x008B2A, 0x008B67}


def _lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def _read_u16_rom(rom: bytes, addr: int) -> int:
    pc = _lorom_pc(addr)
    return rom[pc] | (rom[pc + 1] << 8)


class SwiftbladeWaywardTimingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom_path, cls.sym_path = _resolve_rom_and_sym()
        cls.rom = cls.rom_path.read_bytes()
        cls.syms = _parse_sym(cls.sym_path)
        cls.lib = get_lakesnes_lib()
        dest_addr = cls._lookup("Blade_NmiUpload_dest")
        cls.dest_words = [_read_u16_rom(cls.rom, dest_addr + i * 2) for i in range(48)]

    @classmethod
    def _lookup(cls, name: str) -> int:
        addr = cls.syms.get(f"Oracle_{name}", cls.syms.get(name))
        if addr is None:
            raise AssertionError(f"Missing symbol: {name}")
        return addr

    def _make_harness(
        self,
        *,
        area: int = 0x23,
        budget: int = 736,
        arbiter_active: int = 1,
        custom_dma_used: int = 0,
        palette_flag: int = 0,
        reload_flag: int = 0,
        indoors: int = 0,
        sub0412: int = 0,
    ) -> CycleSnesHarness:
        h = CycleSnesHarness(self.lib, self.rom, self.syms, default_db=0x00)
        h.put(0x10, 0x09)
        h.put(0x11, 0x00)
        h.put(0x15, palette_flag)
        h.put(0x19, reload_flag)
        h.put(0x1B, indoors)
        h.put(0x8A, area)
        h.put(0x0412, sub0412)
        h.put16(0x0ADC, 0x2345)
        h.put(SLOT1_ARBITER_ACTIVE, arbiter_active)
        h.put(NMI_CUSTOM_DMA_USED, custom_dma_used)
        h.put16(VBLANK_BUDGET_REM, budget & 0xFFFF)
        h.put16(VBLANK_FRAME_SPENT, 0)
        # Seed DP $04..$09 with non-zero sentinels to verify full ABI restoration.
        h.put16(0x04, 0x1122)
        h.put16(0x06, 0x3344)
        h.put16(0x08, 0x5566)
        return h

    def _snapshot_blade_vram(self, h: CycleSnesHarness) -> list[bytes]:
        tiles: list[bytes] = []
        for vm in self.dest_words:
            off = (vm * 2) & 0xFFFF
            tiles.append(bytes(h.vram[off : off + 32]))
        return tiles

    def _call_upload(
        self,
        h: CycleSnesHarness,
        symbol: str,
        *,
        budget: int = 736,
        custom_dma_used: int | None = None,
    ) -> tuple[int, bool, int]:
        h.put16(VBLANK_BUDGET_REM, budget & 0xFFFF)
        h.put16(VBLANK_FRAME_SPENT, 0)
        if custom_dma_used is not None:
            h.put(NMI_CUSTOM_DMA_USED, custom_dma_used)
        dma0 = len(h.dma_writes)
        target = self._lookup(symbol) | 0x800000
        mc = h.run_jsl(target, x=0x0040, y=0x1234, db=0x00, mf=True, xf=False)
        # Verify strict MidframeGuards_NmiDispatch ABI invariants on every call.
        self.assertTrue(h.cpu.mf, f"{symbol} exited with M=16")
        self.assertFalse(h.cpu.xf, f"{symbol} exited with X=8")
        self.assertEqual(h.cpu.x, 0x0040, f"{symbol} clobbered X")
        self.assertEqual(h.cpu.y, 0x1234, f"{symbol} clobbered Y")
        self.assertEqual(h.cpu.db, 0x00, f"{symbol} clobbered DBR")
        self.assertEqual(h.get16(0x04), 0x1122, f"{symbol} clobbered DP $04")
        self.assertEqual(h.get16(0x06), 0x3344, f"{symbol} clobbered DP $06")
        self.assertEqual(h.get16(0x08), 0x5566, f"{symbol} clobbered DP $08")
        self.assertEqual(h.invalid_rom_wram_reads, [], f"{symbol} made invalid WRAM>$8000 reads")
        n_dma = len(h.dma_writes) - dma0
        if n_dma > 0:
            self.assertEqual(h._dma_bank[0], 0x7E, f"{symbol} failed to restore $4304=$7E")
            self.assertEqual(h._dma_src[0], 0x2345, f"{symbol} failed to restore $4302=$0ADC")
        return mc, bool(h.cpu.c), n_dma

    def _drain_transition(
        self,
        h: CycleSnesHarness,
        symbol: str,
        *,
        resident: int,
        pending: int,
        budget: int = 736,
        max_calls: int = 24,
        custom_dma_used: int = 0,
    ) -> list[dict[str, int | bool]]:
        h.put(BLADE_RESIDENT, resident)
        h.put(BLADE_PENDING, pending)
        h.put(BLADE_CURSOR, 0)
        calls: list[dict[str, int | bool]] = []
        for _ in range(max_calls):
            mc, carry, n_dma = self._call_upload(
                h, symbol, budget=budget, custom_dma_used=custom_dma_used
            )
            calls.append(
                {
                    "mc": mc,
                    "carry": carry,
                    "tiles": n_dma,
                    "spent": h.get16(VBLANK_FRAME_SPENT),
                    "rem": h.get16(VBLANK_BUDGET_REM),
                    "pending": h.get(BLADE_PENDING),
                    "resident": h.get(BLADE_RESIDENT),
                    "cursor": h.get(BLADE_CURSOR),
                }
            )
            if h.get(BLADE_PENDING) == 0:
                break
        self.assertEqual(h.get(BLADE_PENDING), 0, f"{symbol} did not finish in {max_calls} calls")
        self.assertEqual(h.get(BLADE_RESIDENT), pending)
        self.assertEqual(h.get(BLADE_CURSOR), 0)
        return calls

    def test_symbol_layout_and_idle_delta_table(self) -> None:
        self.assertEqual(self._lookup("Blade_Pending"), BLADE_PENDING)
        self.assertEqual(self._lookup("Blade_Resident"), BLADE_RESIDENT)
        self.assertEqual(self._lookup("Blade_Cursor"), BLADE_CURSOR)

        nmi_addr = self._lookup("Blade_NmiUpload")
        swift_addr = self._lookup("Blade_SwiftTimingUpload")
        swift_end = self._lookup("Blade_SwiftTimingEnd")
        self.assertLess(nmi_addr, 0x6DF800)
        self.assertGreaterEqual(swift_addr, 0x6DFC00)
        self.assertLessEqual(swift_end, 0x6E0000)

        poses_pc = _lorom_pc(self._lookup("Blade_Poses"))
        pose1 = self.rom[poses_pc : poses_pc + 32]
        pose2 = self.rom[poses_pc + 32 : poses_pc + 64]
        actual_delta = [i for i in range(32) if pose1[i] != pose2[i]]
        self.assertEqual(actual_delta, EXPECTED_IDLE_DELTA)

        # Verify MidframeGuards_NmiDispatch dispatches JSL Blade_SwiftTimingUpload|$800000.
        disp_pc = _lorom_pc(self._lookup("MidframeGuards_NmiDispatch"))
        target = swift_addr | 0x800000
        jsl_bytes = bytes([0x22, target & 0xFF, (target >> 8) & 0xFF, (target >> 16) & 0xFF])
        self.assertIn(jsl_bytes, self.rom[disp_pc : disp_pc + 0x400])

    def test_idle_swap_timing_and_vram_parity(self) -> None:
        for start_pose, end_pose in ((1, 2), (2, 1)):
            # Stock baseline control (failing example on Wayward: ~34.3-34.7k mc -> 16 black rows).
            h_stock = self._make_harness()
            self._drain_transition(h_stock, "Blade_NmiUpload", resident=0, pending=start_pose)
            stock_calls = self._drain_transition(
                h_stock, "Blade_NmiUpload", resident=start_pose, pending=end_pose
            )

            # Candidate Blade_SwiftTimingUpload.
            h_fast = self._make_harness()
            self._drain_transition(h_fast, "Blade_NmiUpload", resident=0, pending=start_pose)
            fast_calls = self._drain_transition(
                h_fast, "Blade_SwiftTimingUpload", resident=start_pose, pending=end_pose
            )

            self.assertEqual(sum(int(c["tiles"]) for c in stock_calls), 6)
            self.assertTrue(all(int(c["tiles"]) <= 3 for c in stock_calls))
            self.assertEqual(len(fast_calls), 1, "Idle swap should complete atomically in 1 VBlank")
            self.assertEqual(fast_calls[0]["tiles"], 6)
            self.assertEqual(fast_calls[0]["spent"], 480)
            self.assertEqual(fast_calls[0]["rem"], 736 - 480)
            self.assertTrue(fast_calls[0]["carry"])
            self.assertEqual(
                self._snapshot_blade_vram(h_fast),
                self._snapshot_blade_vram(h_stock),
                f"VRAM mismatch on idle {start_pose}->{end_pose}",
            )
            self.assertLess(
                max(int(c["mc"]) for c in stock_calls),
                14000,
                f"Bounded Blade_NmiUpload idle {start_pose}->{end_pose} exceeded ceiling",
            )
            self.assertLess(
                int(fast_calls[0]["mc"]),
                10500,
                f"Idle {start_pose}->{end_pose} too slow ({fast_calls[0]['mc']} mc SlowROM)",
            )

    def test_first_load_bounded_batch_and_vram_parity(self) -> None:
        for target_pose in (1, 2):
            h_stock = self._make_harness()
            stock_calls = self._drain_transition(
                h_stock, "Blade_NmiUpload", resident=0, pending=target_pose
            )

            h_fast = self._make_harness()
            # Seed slot 11 with wide rim tiles so Blade_SyncRim side-effect is proven on completion.
            h_fast.put(SPR_STATE + 11, 0x09)
            h_fast.put(SPR_TYPE + 11, SPRID_BLADE_BROTHER)
            h_fast.put(SPR_MISC_C + 11, 0x04)  # OAM byte offset = 4 * 4 = $10
            h_fast.put(0x0812, 0x80)
            h_fast.put(0x0816, 0x86)
            h_fast.put(0x081A, 0x8A)
            h_fast.put(0x081E, 0x82)
            h_fast.put(0x0822, 0xA0)
            h_fast.put(0x082E, 0xA8)

            fast_calls = self._drain_transition(
                h_fast, "Blade_SwiftTimingUpload", resident=0, pending=target_pose
            )

            self.assertEqual(len(fast_calls), 12)
            self.assertEqual(sum(int(c["tiles"]) for c in fast_calls), 48)
            self.assertEqual(sum(int(c["spent"]) for c in fast_calls), 48 * 80)
            self.assertTrue(all(int(c["tiles"]) <= 4 for c in fast_calls))
            self.assertTrue(all(bool(c["carry"]) for c in fast_calls))
            self.assertEqual(
                self._snapshot_blade_vram(h_fast),
                self._snapshot_blade_vram(h_stock),
                f"48-tile first load VRAM mismatch for pose {target_pose}",
            )
            # Blade_SyncRim restored standard idle outer tiles on completion.
            self.assertEqual(
                [h_fast.get(0x0812), h_fast.get(0x081E), h_fast.get(0x0822), h_fast.get(0x082E)],
                [0x84, 0x8E, 0xA4, 0xAE],
            )
            stock_peak = max(int(c["mc"]) for c in stock_calls)
            fast_peak = max(int(c["mc"]) for c in fast_calls)
            self.assertLess(stock_peak, 11000, f"Bounded Blade_NmiUpload first load peak {stock_peak} mc too high")
            self.assertLess(fast_peak, 9500, f"First load peak {fast_peak} mc exceeds safe headroom")

    def test_constrained_budget_palette_and_custom_dma_controls(self) -> None:
        # 256-unit cap splits 6-tile idle swap cleanly into 3 + 3 tiles (240 + 240 units).
        h_256 = self._make_harness()
        self._drain_transition(h_256, "Blade_NmiUpload", resident=0, pending=1)
        calls_256 = self._drain_transition(
            h_256, "Blade_SwiftTimingUpload", resident=1, pending=2, budget=256
        )
        self.assertEqual([c["tiles"] for c in calls_256], [3, 3])
        self.assertEqual([c["spent"] for c in calls_256], [240, 240])
        self.assertEqual([c["cursor"] for c in calls_256], [3, 0])

        # <80 budget denies cleanly without DMA or cursor mutation.
        h_low = self._make_harness(budget=79)
        h_low.put(BLADE_RESIDENT, 1)
        h_low.put(BLADE_PENDING, 2)
        h_low.put(BLADE_CURSOR, 0)
        _, carry_low, n_dma_low = self._call_upload(h_low, "Blade_SwiftTimingUpload", budget=79)
        self.assertFalse(carry_low)
        self.assertEqual(n_dma_low, 0)
        self.assertEqual(h_low.get(BLADE_PENDING), 2)
        self.assertEqual(h_low.get(BLADE_CURSOR), 0)
        self.assertEqual(h_low.get16(VBLANK_BUDGET_REM), 79)

        # Palette rollover ($15=1) defers cleanly via TrySpend without DMA.
        h_pal = self._make_harness(palette_flag=1)
        h_pal.put(BLADE_RESIDENT, 1)
        h_pal.put(BLADE_PENDING, 2)
        h_pal.put(BLADE_CURSOR, 0)
        _, carry_pal, n_dma_pal = self._call_upload(h_pal, "Blade_SwiftTimingUpload", budget=736)
        self.assertFalse(carry_pal)
        self.assertEqual(n_dma_pal, 0)
        self.assertEqual(h_pal.get(BLADE_CURSOR), 0)
        self.assertEqual(h_pal.get16(VBLANK_BUDGET_REM), 736)

        # Nmi_CustomDmaUsed=1 clamps single request <= 3 tiles (240 < 256) so it never starves.
        h_custom = self._make_harness(custom_dma_used=1)
        self._drain_transition(h_custom, "Blade_NmiUpload", resident=0, pending=1)
        calls_custom = self._drain_transition(
            h_custom, "Blade_SwiftTimingUpload", resident=1, pending=2, budget=736, custom_dma_used=1
        )
        self.assertEqual([c["tiles"] for c in calls_custom], [3, 3])
        self.assertEqual([c["spent"] for c in calls_custom], [240, 240])

    def test_absent_return_cancel_spin_and_waveblade_controls(self) -> None:
        # Area exit to Tail Pond ($2D): cancels pending without DMA; mid-upload invalidates resident.
        h_exit = self._make_harness(area=0x2D)
        h_exit.put(BLADE_RESIDENT, 2)
        h_exit.put(BLADE_PENDING, 1)
        h_exit.put(BLADE_CURSOR, 0)
        _, carry, n_dma = self._call_upload(h_exit, "Blade_SwiftTimingUpload")
        self.assertFalse(carry)
        self.assertEqual(n_dma, 0)
        self.assertEqual(h_exit.get(BLADE_PENDING), 0)
        self.assertEqual(h_exit.get(BLADE_RESIDENT), 2)

        h_mid = self._make_harness(area=0x2D)
        h_mid.put(BLADE_RESIDENT, 2)
        h_mid.put(BLADE_PENDING, 1)
        h_mid.put(BLADE_CURSOR, 3)
        _, carry, n_dma = self._call_upload(h_mid, "Blade_SwiftTimingUpload")
        self.assertFalse(carry)
        self.assertEqual(n_dma, 0)
        self.assertEqual(h_mid.get(BLADE_RESIDENT), 0)
        self.assertEqual(h_mid.get(BLADE_PENDING), 0)
        self.assertEqual(h_mid.get(BLADE_CURSOR), 0)

        # Incremental reload ($19=1), indoors ($1B=1), and active $0412 (<$10) fall back cleanly.
        for kw in ({"reload_flag": 1}, {"indoors": 1}, {"sub0412": 1}):
            h_inv = self._make_harness(**kw)
            h_inv.put(BLADE_RESIDENT, 1)
            h_inv.put(BLADE_PENDING, 2)
            h_inv.put(BLADE_CURSOR, 0)
            _, carry, n_dma = self._call_upload(h_inv, "Blade_SwiftTimingUpload")
            self.assertFalse(carry)
            self.assertEqual(n_dma, 0)
            self.assertEqual(h_inv.get(BLADE_PENDING), 0)

        # Waveblade ($A0) first load & idle swap fall back to stock Blade_NmiUpload unchanged.
        h_w_stock = self._make_harness(area=0xA0)
        self._drain_transition(h_w_stock, "Blade_NmiUpload", resident=0, pending=11)
        self._drain_transition(h_w_stock, "Blade_NmiUpload", resident=11, pending=12)
        h_w_fast = self._make_harness(area=0xA0)
        self._drain_transition(h_w_fast, "Blade_SwiftTimingUpload", resident=0, pending=11)
        self._drain_transition(h_w_fast, "Blade_SwiftTimingUpload", resident=11, pending=12)
        self.assertEqual(self._snapshot_blade_vram(h_w_fast), self._snapshot_blade_vram(h_w_stock))

        # Swiftblade spin poses (1 -> 10 wide -> 1) fall back unchanged to stock Blade_NmiUpload.
        h_s_stock = self._make_harness(area=0x23)
        self._drain_transition(h_s_stock, "Blade_NmiUpload", resident=0, pending=1)
        self._drain_transition(h_s_stock, "Blade_NmiUpload", resident=1, pending=10)
        self._drain_transition(h_s_stock, "Blade_NmiUpload", resident=10, pending=1)
        h_s_fast = self._make_harness(area=0x23)
        self._drain_transition(h_s_fast, "Blade_SwiftTimingUpload", resident=0, pending=1)
        self._drain_transition(h_s_fast, "Blade_SwiftTimingUpload", resident=1, pending=10)
        self._drain_transition(h_s_fast, "Blade_SwiftTimingUpload", resident=10, pending=1)
        self.assertEqual(self._snapshot_blade_vram(h_s_fast), self._snapshot_blade_vram(h_s_stock))

    def _run_dispatch(self, h: CycleSnesHarness, limit: int = 200000) -> int:
        """One NMI through MidframeGuards_NmiDispatch (entry ABI of $008B25)."""
        cpu = h.cpu
        cpu.e = False
        cpu.mf = True
        cpu.xf = False
        cpu.i = True
        cpu.d = False
        cpu.db = 0x00
        cpu.dp = 0x0000
        cpu.x = 0x0040
        cpu.y = 0x0000
        cpu.a = 0x0000
        cpu.sp = 0x01F0
        target = self._lookup("MidframeGuards_NmiDispatch") | 0x800000
        cpu.k = (target >> 16) & 0xFF
        cpu.pc = target & 0xFFFF
        cpu.stopped = False
        for _ in range(limit):
            pc = ((cpu.k << 16) | cpu.pc) & 0x7FFFFF
            if pc in NMI_DISPATCH_EXITS:
                self.assertEqual(cpu.sp, 0x01F0, "dispatcher stack imbalance")
                self.assertTrue(cpu.mf)
                self.assertFalse(cpu.xf)
                self.assertEqual(cpu.db, 0x00)
                self.assertEqual(cpu.x, 0x0040)
                return pc
            h.lib.cpu_runOpcode(h.p)
        raise AssertionError("Instruction ceiling in MidframeGuards_NmiDispatch")

    def _library_return_first_resident(self, *, custom_dma_used: int) -> tuple[int, int]:
        """Model the $49 -> $23 return recorded by the tester (v6 c34, f72209-f72261).

        Per frame, through the real NMI dispatcher: module $10 spotlight open
        (36 frames), module $09 sub $0A door walk (16 frames), then $09/$00 with
        control. Blade_Prep clears the resident pose at spotlight frame 1 and
        Blade_Draw requests pose 1 from spotlight frame 3 (as in the trace).
        Returns (frame index the pose became resident, control frame index).
        """
        h = self._make_harness(custom_dma_used=custom_dma_used)
        h.put(BLADE_RESIDENT, 0)
        h.put(BLADE_PENDING, 0)
        h.put(BLADE_CURSOR, 0)
        timeline = [(0x10, 0x01)] * 36 + [(0x09, 0x0A)] * 16 + [(0x09, 0x00)] * 40
        control = 52
        for i, (module, sub) in enumerate(timeline):
            h.put(0x10, module)
            h.put(0x11, sub)
            h.put16(VBLANK_BUDGET_REM, 608)
            h.put16(VBLANK_FRAME_SPENT, 0)
            h.put(NMI_CUSTOM_DMA_USED, custom_dma_used)
            if i >= 2 and h.get(BLADE_RESIDENT) != 1 and h.get(BLADE_CURSOR) == 0:
                h.put(BLADE_PENDING, 1)  # Blade_Draw .queue
            self._run_dispatch(h)
            if h.get(BLADE_RESIDENT) == 1:
                return i, control
        raise AssertionError("Swiftblade pose never became resident")

    def test_library_return_resident_before_control(self) -> None:
        # Failing example (row 614 cart ca70a66b1): uploads wait for $09/$00, so the
        # pose lands 12-16 NMIs after control. Fixed: it lands during the iris.
        for cdu in (0, 1):
            frame, control = self._library_return_first_resident(custom_dma_used=cdu)
            print(f"\n[swiftblade return] custom_dma_used={cdu}: resident at frame {frame}, "
                  f"control at {control} ({frame - control:+d} frames)", file=sys.stderr)
            self.assertLess(frame, control, "Swiftblade first pose still lands after control")
            self.assertLess(frame, 36, "first load should finish inside the spotlight")

        # VRAM parity: the spotlight first load equals the stock gameplay first load.
        h_stock = self._make_harness()
        self._drain_transition(h_stock, "Blade_NmiUpload", resident=0, pending=1)
        h_spot = self._make_harness()
        h_spot.put(0x10, 0x10)
        h_spot.put(0x11, 0x01)
        calls = self._drain_transition(h_spot, "Blade_SwiftTimingUpload", resident=0, pending=1)
        self.assertEqual(len(calls), 12)
        self.assertTrue(all(int(c["tiles"]) <= 4 for c in calls))
        self.assertEqual(self._snapshot_blade_vram(h_spot), self._snapshot_blade_vram(h_stock))

    def test_spotlight_gate_controls(self) -> None:
        # Spotlight with a resident pose (idle swap) is not streamed: stock cancel, no DMA.
        h = self._make_harness()
        h.put(0x10, 0x10)
        h.put(0x11, 0x01)
        h.put(BLADE_RESIDENT, 1)
        h.put(BLADE_PENDING, 2)
        h.put(BLADE_CURSOR, 0)
        _, carry, n_dma = self._call_upload(h, "Blade_SwiftTimingUpload")
        self.assertFalse(carry)
        self.assertEqual(n_dma, 0)
        self.assertEqual(h.get(BLADE_PENDING), 0)
        self.assertEqual(h.get(BLADE_RESIDENT), 1)

        # Door walk ($09/$0A), spotlight close ($0F), spotlight indoors, $19 reload and
        # another area: no Blade DMA through the dispatcher.
        cases = (
            {"module": 0x09, "sub": 0x0A},
            {"module": 0x0F, "sub": 0x01},
            {"module": 0x10, "sub": 0x01, "indoors": 1},
            {"module": 0x10, "sub": 0x01, "reload_flag": 1},
            {"module": 0x10, "sub": 0x01, "area": 0x2D},
        )
        for case in cases:
            kw = {k: v for k, v in case.items() if k not in ("module", "sub")}
            h = self._make_harness(**kw)
            h.put(0x10, case["module"])
            h.put(0x11, case["sub"])
            h.put(BLADE_RESIDENT, 0)
            h.put(BLADE_PENDING, 1)
            h.put(BLADE_CURSOR, 0)
            dma0 = len(h.dma_writes)
            self._run_dispatch(h)
            self.assertEqual(len(h.dma_writes) - dma0, 0, f"unexpected Blade DMA for {case}")
            self.assertEqual(h.get(BLADE_RESIDENT), 0, f"{case}")
            self.assertEqual(h.get(BLADE_CURSOR), 0, f"{case}")

        # The dispatcher spotlight path streams one bounded batch.
        h = self._make_harness()
        h.put(0x10, 0x10)
        h.put(0x11, 0x01)
        h.put(BLADE_RESIDENT, 0)
        h.put(BLADE_PENDING, 1)
        h.put(BLADE_CURSOR, 0)
        dma0 = len(h.dma_writes)
        self._run_dispatch(h)
        self.assertEqual(len(h.dma_writes) - dma0, 4)
        self.assertEqual(h.get(BLADE_CURSOR), 4)
        self.assertEqual(h.get(NMI_CUSTOM_DMA_USED), 1)

    def test_corrupt_cursor_guard(self) -> None:
        for res, pend, bad_cur in ((1, 2, 6), (0, 1, 48)):
            h = self._make_harness()
            h.put(BLADE_RESIDENT, res)
            h.put(BLADE_PENDING, pend)
            h.put(BLADE_CURSOR, bad_cur)
            _, carry, n_dma = self._call_upload(h, "Blade_SwiftTimingUpload")
            self.assertFalse(carry)
            self.assertEqual(n_dma, 0)
            self.assertEqual(h.get(BLADE_RESIDENT), pend)
            self.assertEqual(h.get(BLADE_PENDING), 0)
            self.assertEqual(h.get(BLADE_CURSOR), 0)

    def _ref_vram_for_pose(self, pose: int) -> list[bytes]:
        poses_pc = _lorom_pc(self._lookup("Blade_Poses"))
        rim_pc = _lorom_pc(self._lookup("Blade_RimIds"))
        is_wave = pose >= 11
        chr_pc = _lorom_pc(self._lookup("Blade_WaveChr" if is_wave else "Blade_SwiftChr"))
        pose_off = (pose - 1) * 32
        rim_off = 16 if is_wave else 0
        tiles: list[bytes] = []
        for i in range(32):
            tid = self.rom[poses_pc + pose_off + i]
            tiles.append(self.rom[chr_pc + tid * 32 : chr_pc + (tid + 1) * 32])
        for i in range(16):
            tid = self.rom[rim_pc + rim_off + i]
            tiles.append(self.rom[chr_pc + tid * 32 : chr_pc + (tid + 1) * 32])
        return tiles

    def test_spin_demo_and_waveblade_bounded_timing_and_vram_parity(self) -> None:
        """Row 614 regression: spin poses (1->10, 2..10->1) and Waveblade ($A0) stay bounded.

        Unfixed b102 Blade_NmiUpload burned 27,416-38,304 mc (9 tiles/call, 720 units)
        on spin poses and Waveblade transitions, causing 1-17 black top scanlines.
        Bounded Blade_NmiUpload caps at <= 3 tiles/VBlank, charges 160 units/tile
        (<= 480 units), keeps every call strictly < 14,000 mc (spin 1<->10 < 11,000 mc),
        and preserves byte-exact 48-tile VRAM parity + arbiter deny stack hygiene.
        """
        swift_seq = (
            (1, 10), (10, 1), (2, 3), (3, 4), (4, 5), (5, 6), (6, 7), (7, 8), (8, 9), (9, 10),
        )
        wave_seq = (
            (0, 11), (11, 12), (12, 13), (18, 19), (19, 20), (20, 11), (11, 20),
        )
        for area, seq in ((0x23, swift_seq), (0xA0, wave_seq)):
            for res, pend in seq:
                with self.subTest(area=f"${area:02X}", transition=f"{res}->{pend}"):
                    h = self._make_harness(area=area)
                    if res != 0:
                        self._drain_transition(h, "Blade_NmiUpload", resident=0, pending=res)
                    calls = self._drain_transition(
                        h, "Blade_SwiftTimingUpload", resident=res, pending=pend
                    )
                    peak_mc = max(int(c["mc"]) for c in calls)
                    max_tiles = max(int(c["tiles"]) for c in calls)
                    self.assertLessEqual(max_tiles, 3, f"{res}->{pend} exceeded 3-tile cap ({max_tiles})")
                    for c in calls:
                        self.assertEqual(
                            int(c["spent"]),
                            int(c["tiles"]) * 160,
                            f"{res}->{pend} arbiter spend mismatch: {c}",
                        )
                        self.assertLessEqual(int(c["spent"]), 480)
                    limit_mc = 11000 if (res, pend) in ((1, 10), (10, 1), (11, 20), (20, 11)) else 14000
                    self.assertLess(
                        peak_mc,
                        limit_mc,
                        f"Row 614 VBlank overrun on {res}->{pend}: {peak_mc} mc >= {limit_mc} mc",
                    )
                    self.assertEqual(
                        self._snapshot_blade_vram(h),
                        self._ref_vram_for_pose(pend),
                        f"VRAM mismatch on {res}->{pend}",
                    )

        # Arbiter deny / congestion controls directly on Blade_NmiUpload diff path (1 -> 10):
        # 1) Palette rollover ($15=1) denies after scan and cleanly unwinds pushed stack words.
        h_pal = self._make_harness(area=0x23, palette_flag=1)
        h_pal.put(BLADE_RESIDENT, 1)
        h_pal.put(BLADE_PENDING, 10)
        h_pal.put(BLADE_CURSOR, 0)
        mc_pal, carry_pal, n_pal = self._call_upload(h_pal, "Blade_NmiUpload", budget=736)
        self.assertFalse(carry_pal)
        self.assertEqual(n_pal, 0)
        self.assertEqual(h_pal.get(BLADE_CURSOR), 0)
        self.assertEqual(h_pal.get(BLADE_PENDING), 10)
        self.assertLess(mc_pal, 8000)

        # 2) Budget < 160 denies early without DMA or cursor mutation.
        h_low = self._make_harness(area=0x23, budget=159)
        h_low.put(BLADE_RESIDENT, 1)
        h_low.put(BLADE_PENDING, 10)
        h_low.put(BLADE_CURSOR, 0)
        _, carry_low, n_low = self._call_upload(h_low, "Blade_NmiUpload", budget=159)
        self.assertFalse(carry_low)
        self.assertEqual(n_low, 0)
        self.assertEqual(h_low.get(BLADE_CURSOR), 0)

        # 3) Nmi_CustomDmaUsed=1 clamps spin batch to 1 tile (160 < 256) so it never starves.
        h_cdu = self._make_harness(area=0x23, custom_dma_used=1)
        self._drain_transition(h_cdu, "Blade_NmiUpload", resident=0, pending=1)
        calls_cdu = self._drain_transition(
            h_cdu, "Blade_NmiUpload", resident=1, pending=10, budget=736, custom_dma_used=1
        )
        self.assertTrue(all(int(c["tiles"]) <= 1 for c in calls_cdu))
        self.assertTrue(all(int(c["spent"]) <= 160 for c in calls_cdu))
        self.assertLess(max(int(c["mc"]) for c in calls_cdu), 9000)
        self.assertEqual(self._snapshot_blade_vram(h_cdu), self._ref_vram_for_pose(10))


if __name__ == "__main__":
    unittest.main()
