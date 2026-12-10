#!/usr/bin/env python3
"""Compiled 65816 LakeSNES tests for general staged HUD/CGRAM transfer timing:
  - $00805D HudTransfer_FrameReady hook (Core/nmi_arbiter.asm, Bank $6C)
  - $008B82 HUD_NMIUpload_Dispatch staged phases ($10 CHR <=64B -> $11 112B
    -> $12 170B including both icon rows -> $13 48B + row26)
  - FormHud_NmiUploadStep_Long (<=64B/frame X/Y/Header CHR step)
  - TradingQuest_NmiMenuChr_Long invalidating HudActionChrCache on Journal load
  - DMA0 B-bus target: every HUD path writes VRAM ($2118) even when channel 0
    still holds the previous NMI's OAM setup ($4300=$0400), as it does whenever
    NmiArbiter_BeginVBlank skips the vanilla sprite block ($0089EF) on $16 frames
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "Tests"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from _lakesnes_cache import find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu  # noqa: E402
from test_mask_abilities_phase2 import NmiDmaFixture, _parse_sym, _resolve_rom_and_sym, _run_until  # noqa: E402


def _lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


class BBusNmiDmaFixture(NmiDmaFixture):
    """NmiDmaFixture that also records DMA0's ($4300, $4301) at each $420B trigger."""

    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.dma0_modes: list[tuple[int, int]] = []

    def write(self, a: int, v: int) -> None:
        if (a >> 16) in (0x00, 0x80) and (a & 0xFFFF) == 0x420B and (v & 0x01):
            self.dma0_modes.append((self.hw_regs.get(0x4300, 0), self.hw_regs.get(0x4301, 0)))
        super().write(a, v)


class HudTransferTimingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom_path, cls.sym_path = _resolve_rom_and_sym()
        cls.rom = cls.rom_path.read_bytes()
        cls.syms = _parse_sym(cls.sym_path)
        cls.lib = load_lakesnes_lib(lakesnes=find_lakesnes(), cpu_cls=Cpu)

    def _sym(self, name: str) -> int:
        addr = self.syms.get(f"Oracle_{name}", self.syms.get(name))
        self.assertIsNotNone(addr, f"Missing symbol {name}")
        return addr

    def _fx(self) -> BBusNmiDmaFixture:
        f = BBusNmiDmaFixture(self.lib, self.rom, self.syms)
        f.put(0x10, 0x09)
        f.put(0x11, 0x00)
        f.put(0x12, 0x01)
        f.put(0x13, 0x0F)
        f.put(0x1B, 0x00)
        f.put(0x0710, 0x00)
        f.word(0x0219, 0x6040)
        return f

    def _run_frame_ready(self, f: NmiDmaFixture) -> None:
        """Execute HudTransfer_FrameReady until it jumps to MainGameLoop ($008034)."""
        f.put(0x12, 0x01)
        # Stub $008034 by stopping right at PC == $008034 via _run_until stop_pcs
        cpu = f.cpu
        cpu.e = False
        cpu.mf = True
        cpu.xf = True
        cpu.i = True
        cpu.d = False
        cpu.db = 0x00
        cpu.dp = 0x0000
        cpu.sp = 0x01FF
        target = self._sym("HudTransfer_FrameReady") | 0x800000
        cpu.k = (target >> 16) & 0xFF
        cpu.pc = target & 0xFFFF
        for _ in range(5000):
            pc24 = (cpu.k << 16) | cpu.pc
            if pc24 in (0x008034, 0x808034):
                return
            f.lib.cpu_runOpcode(f.p)
        raise AssertionError(f"HudTransfer_FrameReady did not reach $008034 (at ${cpu.k:02X}:{cpu.pc:04X})")

    def _run_hud_nmi_dispatch(
        self, f: BBusNmiDmaFixture, dma0_mode: tuple[int, int] = (0x01, 0x18)
    ) -> list[tuple[int, int, int, bytes]]:
        """Simulate vanilla $008B6B..$008B81 DMA0 setup and invoke HUD_NMIUpload_Dispatch.

        Vanilla $008B6B..$008B7F never writes DMA0MODE: it inherits $1801 from the
        sprite block ($0089EF) or, when that block is skipped, $0400 from the
        previous NMI's OAM DMA ($008BB3). ``dma0_mode`` is that inherited pair."""
        f.dma_transfers.clear()
        f.dma0_modes.clear()
        # Pre-program VMAIN=$80, DMA0 mode, VMADD=[$0219], src=$7E:C700, len=$014A
        f.write(0x002115, 0x80)
        f.write(0x004300, dma0_mode[0])
        f.write(0x004301, dma0_mode[1])
        vaddr = f.get(0x0219) | (f.get(0x021A) << 8)
        f.write(0x002116, vaddr & 0xFF)
        f.write(0x002117, (vaddr >> 8) & 0xFF)
        f.write(0x004302, 0x00)
        f.write(0x004303, 0xC7)
        f.write(0x004304, 0x7E)
        f.write(0x004305, 0x4A)
        f.write(0x004306, 0x01)
        res = _run_until(f, self._sym("HUD_NMIUpload_Dispatch") | 0x800000, db=0x00, m16=False, x16=True)
        self.assertEqual(res, "RETURN")
        # Vanilla $008BAE STZ $15 (M16) clears both $15 and $16
        f.put(0x15, 0x00)
        f.put(0x16, 0x00)
        return list(f.dma_transfers)

    def test_01_hooks_emitted_and_bank6c_bounds(self) -> None:
        fr = self._sym("HudTransfer_FrameReady")
        self.assertGreaterEqual(fr, 0x6CB800)
        self.assertLess(fr, 0x6CC000)
        pc_805d = _lorom_pc(0x00805D)
        expected = b"\x5C" + (fr | 0x800000).to_bytes(3, "little")
        self.assertEqual(self.rom[pc_805d : pc_805d + 4], expected)

    def test_02_defer_hud_off_cgram_and_cgram_off_scroll(self) -> None:
        f = self._fx()
        try:
            stage = self._sym("HudTransfer_Stage")
            cgram_p = self._sym("HudTransfer_CgramPending")

            # Case A: Mask switch ($15=1 + $16=1, $17=0) -> $15 runs alone, $16 deferred to Stage $10
            f.put(0x15, 1)
            f.put(0x16, 1)
            f.put(0x17, 0)
            self._run_frame_ready(f)
            self.assertEqual(f.get(0x12), 0)
            self.assertEqual(f.get(0x15), 1, "CGRAM $15 must run immediately on Frame 0")
            self.assertEqual(f.get(0x16), 0, "HUD $16 must defer off $15 CGRAM frame")
            self.assertEqual(f.get(stage), 0x10)
            self.assertEqual(f.get(cgram_p), 0)

            # Frame 1 ($15 cleared by NMI): Stage $10 arms $16=1!
            f.put(0x15, 0)
            self._run_frame_ready(f)
            self.assertEqual(f.get(0x16), 1)
            self.assertEqual(f.get(stage), 0x10)

            # Case B: Scroll + Mask switch ($15=1 + $16=1 + $17=3) -> $17 alone, $15 deferred, $16 deferred
            f.put(stage, 0)
            f.put(cgram_p, 0)
            f.put(0x15, 1)
            f.put(0x16, 1)
            f.put(0x17, 3)
            self._run_frame_ready(f)
            self.assertEqual(f.get(0x17), 3)
            self.assertEqual(f.get(0x15), 0, "CGRAM $15 must defer off $17=3 OW scroll frame")
            self.assertEqual(f.get(0x16), 0, "HUD $16 must defer off $17=3 OW scroll frame")
            self.assertEqual(f.get(cgram_p), 1)
            self.assertEqual(f.get(stage), 0x10)

            # Next frame ($17=0): $15 flushes ALONE, $16 still defers!
            f.put(0x17, 0)
            self._run_frame_ready(f)
            self.assertEqual(f.get(0x15), 1)
            self.assertEqual(f.get(cgram_p), 0)
            self.assertEqual(f.get(0x16), 0)
            self.assertEqual(f.get(stage), 0x10)

            # Following frame ($15=0): $16 arms Stage $10!
            f.put(0x15, 0)
            self._run_frame_ready(f)
            self.assertEqual(f.get(0x16), 1)
            self.assertEqual(f.get(stage), 0x10)

            # Case C: Forced blank ($13=$80) flushes staged pass immediately!
            f.put(cgram_p, 1)
            f.put(stage, 0x11)
            f.put(0x13, 0x80)
            f.put(0x15, 0)
            f.put(0x16, 0)
            self._run_frame_ready(f)
            self.assertEqual(f.get(0x15), 1)
            self.assertEqual(f.get(0x16), 1)
            self.assertEqual(f.get(cgram_p), 0)
            self.assertEqual(f.get(stage), 0x00)
        finally:
            f.close()

    def test_03_staged_zora_trade_cape_pass_caps_per_vblank_dma_and_matches_vram(self) -> None:
        f = self._fx()
        try:
            stage = self._sym("HudTransfer_Stage")
            repeat = self._sym("HudTransfer_Repeat")
            # Seed distinctive HUD rows 0-4 ($7EC700..$7EC849) and row 26 corners/clock ($7EC84A..$7EC863)
            for i in range(0x14A):
                f.put(0x7EC700 + i, (0x21 + i) & 0xFF)
            for i in range(26):
                f.put(0x7EC84A + i, (0x80 + i) & 0xFF)
            f.put(0x7EC73A, 0x20)  # HUD visible
            f.put(0x02B2, 0x02)    # Zora Mask (X=Barrier 64B + Y=Fin 64B!)
            f.put(0x7EE000, 12)    # 12:05 Sun
            f.put(0x7EE001, 5)
            f.put(self._sym("TradingQuestStep"), 1)
            f.put(0x7EF34D, 2)     # Roc's Cape L2
            f.put(self._sym("HudChrCache"), 0)
            f.put(self._sym("HudTradeChrCache"), 0)
            f.put(self._sym("HudActionChrCache"), 0)
            f.put(self._sym("HudChrContext"), 0)

            # Frame 0: Mask switch ($15=1 + $16=1) -> defers $16, runs $15
            f.put(0x15, 1)
            f.put(0x16, 1)
            self._run_frame_ready(f)
            self.assertEqual(f.get(0x16), 0)
            self.assertEqual(f.get(stage), 0x10)
            f.put(0x15, 0)

            # Step through staged frames until Stage returns to 0
            per_frame_bytes = []
            all_transfers = []
            for step_idx in range(12):
                self._run_frame_ready(f)
                if f.get(0x16) == 0:
                    break
                dmas = self._run_hud_nmi_dispatch(f)
                tot = sum(sz for _, _, sz, _ in dmas)
                per_frame_bytes.append(tot)
                all_transfers.extend(dmas)
                self.assertLessEqual(tot, 170, f"Staged frame {step_idx} exceeded 170 B cap: {dmas}")
                if f.get(stage) == 0:
                    break

            self.assertEqual(f.get(stage), 0, f"Staged HUD pass did not finish: stage=${f.get(stage):02X}")
            self.assertEqual(f.get(repeat), 0)
            # Verify ALL expected VRAM targets were uploaded across the staged frames:
            vram_sizes = {}
            for va, _, sz, _ in all_transfers:
                vram_sizes[va] = sz
            for exp_va, exp_sz in (
                (0x70A0, 32),   # Sun/Moon
                (0x7FF0, 32),   # FormHud X/Y headers
                (0x7908, 32),   # FormHud X top (Zora Barrier)
                (0x79D8, 32),   # FormHud X bot
                (0x79C0, 16),   # FormHud Y TL (Zora Fin)
                (0x79D0, 16),   # FormHud Y TR
                (0x7990, 32),   # FormHud Y bot
                (0x7820, 32),   # Trading Quest top
                (0x78A0, 32),   # Trading Quest bot
                (0x7200, 64),   # Roc's Cape L2
                (0x6040, 112),  # Prefix before the X icon
                (0x6078, 170),  # Both rows of X and Y
                (0x60CD, 48),   # Tail of upper tilemap
                (0x6342, 10),   # Row 26 rupees
                (0x635C, 4),    # Row 26 keys
                (0x634D, 12),   # Row 26 clock
            ):
                self.assertEqual(vram_sizes.get(exp_va), exp_sz, f"Missing/wrong DMA for VRAM ${exp_va:04X}: {vram_sizes}")

            # Verify HudActionChrCache == $45 (Zora Barrier + Fin) & JournalIconChrCache invalidated
            self.assertEqual(f.get(self._sym("HudActionChrCache")), 0x45)
            self.assertEqual(f.get(self._sym("HudChrCache")) & 0x0F, 0x0D)  # Sun(1) | Headers(4) | Cape(8)
            self.assertEqual(f.get(self._sym("HudTradeChrCache")), 1)
            self.assertEqual(f.get(self._sym("JournalIconChrCache")), 0)

            # Warm refresh still completes in three tilemap frames.
            f.put(0x16, 1)
            warm_bytes = []
            for _ in range(6):
                self._run_frame_ready(f)
                if f.get(0x16) == 0:
                    break
                dmas = self._run_hud_nmi_dispatch(f)
                warm_bytes.append(sum(sz for _, _, sz, _ in dmas))
                if f.get(stage) == 0:
                    break
            self.assertEqual(warm_bytes, [112, 170, 74])
        finally:
            f.close()

    def test_04_repeat_coalescing_and_journal_chr_invalidates_form_hud(self) -> None:
        f = self._fx()
        try:
            stage = self._sym("HudTransfer_Stage")
            repeat = self._sym("HudTransfer_Repeat")
            f.put(0x7EC73A, 0x20)
            f.put(0x02B2, 0x00)
            f.put(0x7EE000, 12)  # Daytime Sun (tag 1) matches HudChrCache=$05
            f.put(self._sym("HudChrCache"), 0x05)
            f.put(self._sym("HudActionChrCache"), 0xE0)
            f.put(self._sym("HudChrContext"), 0x09)
            f.put(self._sym("HudNmiLastSub"), 0x00)

            # Start pass (Stage $10 -> falls through to $11 -> sets $12)
            f.put(0x16, 1)
            self._run_frame_ready(f)
            self._run_hud_nmi_dispatch(f)
            self.assertEqual(f.get(stage), 0x12)

            # New $16=1 arrives mid-pass -> must coalesce via HudTransfer_Repeat!
            f.put(0x16, 1)
            self._run_frame_ready(f)
            self.assertEqual(f.get(repeat), 1)
            self._run_hud_nmi_dispatch(f)  # Stage $12 -> $13
            self.assertEqual(f.get(stage), 0x13)
            self._run_frame_ready(f)
            self._run_hud_nmi_dispatch(f)  # Stage $13 sees repeat -> restarts at $10!
            self.assertEqual(f.get(stage), 0x10)
            self.assertEqual(f.get(repeat), 0)

            # TradingQuest_NmiMenuChr_Long uploading Journal Book must zero HudActionChrCache!
            f.put(0x10, 0x0E)
            f.put(0x0116, 0x22)
            f.put(self._sym("JournalIconChrCache"), 0)
            f.put(self._sym("HudActionChrCache"), 0x45)
            res = _run_until(f, self._sym("TradingQuest_NmiMenuChr_Long"), db=0x00, m16=True, x16=False)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.get(self._sym("JournalIconChrCache")), 1)
            self.assertEqual(f.get(self._sym("HudActionChrCache")), 0)
        finally:
            f.close()


    def test_05_hud_paths_rearm_dma0_vram_mode_after_skipped_sprite_block(self) -> None:
        """D4 RC e5323c73: keys 0->1 reached $7EC856 but VRAM $635D kept $2490, and X/Y item
        icons showed the new item's top tiles over the old item's bottom tiles, because
        staged $12/$13 inherited DMA0=$0400 (OAM) and wrote $2104. Every DMA0 trigger
        from the $008B82 dispatcher must target $2118 in mode $01."""
        stage = self._sym("HudTransfer_Stage")

        def assert_vram_mode(f: BBusNmiDmaFixture, label: str) -> None:
            self.assertTrue(f.dma0_modes, f"{label}: no DMA0 trigger recorded")
            for mode in f.dma0_modes:
                self.assertEqual(mode, (0x01, 0x18), f"{label}: DMA0 ($4300,$4301)={mode}, want VRAM $1801")

        # A. Warm staged pass (rows 0-4 + row 26 keys) on inherited OAM setup.
        f = self._fx()
        try:
            f.put(0x7EC73A, 0x20)
            f.put(0x02B2, 0x00)
            f.put(0x7EE000, 12)
            f.put(self._sym("HudChrCache"), 0x05)
            f.put(self._sym("HudActionChrCache"), 0xE0)
            f.put(self._sym("HudChrContext"), 0x09)
            f.put(self._sym("HudNmiLastSub"), 0x00)
            f.put(0x16, 1)
            seen: dict[int, int] = {}
            for step_idx in range(6):
                self._run_frame_ready(f)
                if f.get(0x16) == 0:
                    break
                dmas = self._run_hud_nmi_dispatch(f, dma0_mode=(0x00, 0x04))
                for (va, _, _, _), mode in zip(dmas, f.dma0_modes):
                    if va == 0x6078:
                        self.assertEqual(mode, (0x01, 0x18), "HUD rows 2-4 (X/Y icon bottom tiles, Y stand) went to OAM")
                    if va == 0x635C:
                        self.assertEqual(mode, (0x01, 0x18), "Row 26 key icon+digit went to OAM")
                assert_vram_mode(f, f"staged frame {step_idx}")
                for va, _, sz, _ in dmas:
                    seen[va] = sz
                if f.get(stage) == 0:
                    break
            self.assertEqual(f.get(stage), 0)
            for exp_va, exp_sz in ((0x6040, 112), (0x6078, 170), (0x60CD, 48), (0x6342, 10), (0x635C, 4), (0x634D, 12)):
                self.assertEqual(seen.get(exp_va), exp_sz, f"VRAM ${exp_va:04X}: {seen}")
        finally:
            f.close()

        # B. Native unstaged path (Stage 0, $16=1: fades / $0710!=0 frames).
        f = self._fx()
        try:
            f.put(0x7EC73A, 0x20)
            f.put(stage, 0x00)
            f.put(0x16, 0x01)
            self._run_hud_nmi_dispatch(f, dma0_mode=(0x00, 0x04))
            assert_vram_mode(f, "native HUD_NMIUpload")
        finally:
            f.close()

        # C. Clock-only minute tick ($16=2, clean buffer, same mode/sub/hide).
        f = self._fx()
        try:
            f.put(0x7EC73A, 0x20)
            f.put(0x10, 0x09)
            f.put(0x11, 0x00)
            f.put(0x17, 0x00)
            f.put(stage, 0x00)
            f.put(self._sym("HudBufferDirty"), 0x00)
            f.put(self._sym("HudNmiLastMode"), 0x09)
            f.put(self._sym("HudNmiLastSub"), 0x00)
            f.put(self._sym("HudNmiLastHide"), 0x20)
            f.put(self._sym("HudChrCache"), 0x05)
            f.put(0x7EE001, 7)
            f.put(0x16, 0x02)
            dmas = self._run_hud_nmi_dispatch(f, dma0_mode=(0x00, 0x04))
            self.assertEqual([(va, sz) for va, _, sz, _ in dmas], [(0x634D, 12)])
            assert_vram_mode(f, "clock-only")
        finally:
            f.close()

    def test_06_rebind_publishes_complete_icons_even_when_requeued(self) -> None:
        # Published tilemap after each VBlank, including both complete X/Y quads.
        # Give every byte a distinctive value to catch row, source or destination errors.
        f = self._fx()
        try:
            base = 0x6060  # Exercise the movable upper HUD, not fixed VRAM literals.
            f.word(0x0219, base)
            f.put(self._sym("HudTransfer_Stage"), 0x11)
            f.put(0x7EC73A, 0x20)
            f.put(0x7EE000, 12)
            f.put(self._sym("HudChrCache"), 0x05)
            f.put(self._sym("HudActionChrCache"), 0xE0)
            f.put(self._sym("HudChrContext"), 0x09)
            original = bytes(0x14A)
            bound = bytes(i % 251 + 1 for i in range(0x14A))
            queued = bytes(255 - b for b in bound)
            published = bytearray(original)
            for frame, expected in enumerate((original, bound, bound, bound, queued, queued)):
                if frame in (0, 2):
                    source = bound if frame == 0 else queued
                    f.ram[0xC700:0xC84A] = source
                if frame == 2:
                    f.put(0x16, 1)  # New request after the first icon commit.
                self._run_frame_ready(f)
                dmas = self._run_hud_nmi_dispatch(f, dma0_mode=(0x00, 0x04))
                for (dest, src, size, _), mode in zip(dmas, f.dma0_modes):
                    if base <= dest < base + len(original) // 2:
                        offset = 2 * (dest - base)
                        self.assertEqual(mode, (1, 0x18))
                        self.assertEqual(src, 0x7EC700 + offset)
                        self.assertLessEqual(offset + size, len(original))
                        published[offset:offset + size] = f.ram[0xC700 + offset:0xC700 + offset + size]
                for offset in (0x70, 0x76, 0xB0, 0xB6):
                    self.assertEqual(published[offset:offset+4], expected[offset:offset+4],
                                     f"frame {frame}, HUD buffer offset ${offset:02X}")
            self.assertEqual(published, queued)
            self.assertEqual(f.get(self._sym("HudTransfer_Stage")), 0)
        finally:
            f.close()

if __name__ == "__main__":
    unittest.main(verbosity=2)
