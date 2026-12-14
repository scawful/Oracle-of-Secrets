#!/usr/bin/env python3
"""Compiled 65816 CPU tests for [issue:d4-water-stair-arrival] (QUEUE628).

Verifies:
1. NmiArbiter_Mode17Bytes[$09/$0A] accurately reserves 4096 B (unchanged controls
   preserved). On the mode $0A frame ($0710=$0A) NmiArbiter_BeginVBlank returns
   C=0; the sprite/AnimBG skip is taken by the vanilla $00:89E7 LDA $0710 : BEQ
   fall-through to JMP .skip_sprite_updates. The next frame's budget is reset, and
   $11 != 0 still denies optional AnimBG DMA even with 736 B free.
2. Path A (PowerStairQueueBg at $02:8E1D): all D4 stair/fall submodules ($06/$07/
   $0E/$11) and Power Shrine ($074->$075) populate the full 512 B overlap tail
   ($7F:1E00..$7F:1FFF -> VRAM $3B00..$3BFF) from $7E:($0ADC) with 0 extra VBlank B,
   while non-$3B00, outdoors, overworld, and non-phase controls stay untouched.
3. Path B (AbyssGbc_SyncStyle -> AnimBg_UploadVramForceBlank, bank $44): style-boundary door
   crossings ($37 W0 -> $36 and $36 -> $37) write all 1024 B of VRAM $3B00..$3CFF
   while force-blank ($2100=$80) is active and 0 VBlank DMA bytes are spent, while
   same-style ($35 -> $36) and invalid-phase controls write 0 VRAM bytes.
"""
from __future__ import annotations

from pathlib import Path
import struct
import sys
import tempfile
from typing import Callable
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))

from _lakesnes_cache import Cpu, load_lakesnes_lib  # noqa: E402
from test_d4_zora_dark_walls import _assemble_d4_wallsel_and_gfx  # noqa: E402
from test_vblank_dma_budget import ArbiterHarness, build_arbiter_rom, lorom_pc  # noqa: E402


class VramHarness(ArbiterHarness):
    """Extends ArbiterHarness with 64 KB VRAM and force-blank enforcement."""

    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.vram = bytearray(0x10000)
        self.inidisp = 0x0F
        self.vmain = 0x00
        self.vram_writes = 0
        self.vram_writes_unblanked = 0
        self.pc_hooks: dict[int, Callable[[], None]] = {}

    def write(self, addr: int, val: int) -> None:
        val &= 0xFF
        if self.ram_off(addr) is not None:
            super().write(addr, val)
            return
        lo = addr & 0xFFFF
        if lo == 0x2100:
            self.inidisp = val
        elif lo == 0x2115:
            self.vmain = val
        elif lo == 0x2116:
            self.vram_addr = (self.vram_addr & 0x7F00) | val
        elif lo == 0x2117:
            self.vram_addr = (self.vram_addr & 0x00FF) | ((val & 0x7F) << 8)
        elif lo == 0x2118:
            self.vram[(self.vram_addr * 2) & 0xFFFF] = val
            self.vram_writes += 1
            if self.inidisp != 0x80:
                self.vram_writes_unblanked += 1
            if (self.vmain & 0x80) == 0:
                self.vram_addr = (self.vram_addr + 1) & 0x7FFF
        elif lo == 0x2119:
            self.vram[((self.vram_addr * 2) + 1) & 0xFFFF] = val
            self.vram_writes += 1
            if self.inidisp != 0x80:
                self.vram_writes_unblanked += 1
            if (self.vmain & 0x80) != 0:
                self.vram_addr = (self.vram_addr + 1) & 0x7FFF
        else:
            super().write(addr, val)

    def call_jsl(
        self,
        target: int,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        mf: bool = True,
        xf: bool = True,
        dbr: int = 0,
        max_steps: int = 50000,
    ) -> None:
        c = self.cpu
        c.a, c.x, c.y = a & 0xFFFF, x & 0xFFFF, y & 0xFFFF
        c.sp, c.dp, c.db = 0x01F0, 0x0000, dbr & 0xFF
        c.mf, c.xf, c.e, c.d, c.c = mf, xf, False, False, False
        c.k = (target >> 16) & 0xFF
        c.pc = target & 0xFFFF
        sentinel = 0x3F7000
        self.w8(c.sp, (sentinel >> 16) & 0xFF); c.sp -= 1
        self.w8(c.sp, ((sentinel - 1) >> 8) & 0xFF); c.sp -= 1
        self.w8(c.sp, (sentinel - 1) & 0xFF); c.sp -= 1
        for _ in range(max_steps):
            cur = ((c.k << 16) | c.pc) & 0x7FFFFF
            if cur == sentinel:
                if c.sp != 0x01F0:
                    raise AssertionError(f"Stack drift at 0x{target:06X}: sp=0x{c.sp:04X}")
                return
            hook = self.pc_hooks.get(cur)
            if hook is not None:
                hook()
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Timeout calling 0x{target:06X} (stuck at 0x{c.k:02X}:{c.pc:04X})")

    def close(self) -> None:
        self.lib.cpu_free(self.p)


class D4WaterStairArrivalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu, optional=True)
        if cls.lib is None:
            raise unittest.SkipTest("lakesnes CPU library not found")
        cls.arb_rom, cls.arb_labels = build_arbiter_rom()
        with tempfile.TemporaryDirectory(prefix="oos-d4-water-arrival-") as tmp:
            raw_rom, cls.d4_labels, _ = _assemble_d4_wallsel_and_gfx(Path(tmp))
        rom = bytearray(raw_rom)
        # $02:8E21 already holds vanilla STA.w $0710; append RTL at $02:8E24 for hook call.
        rom[lorom_pc(0x028E24)] = 0x6B
        # $00:E221 stub: InitializeTilesets tail (SEP #$30 : LDA #$5A : STA.l $7E0270 : PLB : RTL).
        rom[lorom_pc(0x00E221) : lorom_pc(0x00E221) + 10] = bytes(
            [0xE2, 0x30, 0xA9, 0x5A, 0x8F, 0x70, 0x02, 0x7E, 0xAB, 0x6B]
        )
        # $00:D337 stub: DecompressAnimatedUnderworldTiles (sets $0134=$3B00, records Y in $0271).
        rom[lorom_pc(0x00D337) : lorom_pc(0x00D337) + 20] = bytes(
            [0xE2, 0x30, 0xA9, 0x00, 0x8F, 0x34, 0x01, 0x7E, 0xA9, 0x3B, 0x8F, 0x35, 0x01, 0x7E, 0x98, 0x8F, 0x71, 0x02, 0x7E, 0x6B]
        )
        cls.d4_rom = bytes(rom)

    # Vanilla NMI_DoUpdates bytes after the arbiter hook (usdasm bank_00 #_0089E7..#_0089EC):
    # LDA.w $0710 : BEQ .do_sprite_updates ($0089EF) : JMP.w .skip_sprite_updates ($8B67).
    VANILLA_0089E7 = bytes([0xAD, 0x10, 0x07, 0xF0, 0x03, 0x4C, 0x67, 0x8B])
    NMI_DO_SPRITES = 0x0089EF
    NMI_SKIP_SPRITES = 0x008B67

    def _run_nmi_sprite_decision(self, h: "VramHarness") -> tuple[int, bool, bool]:
        """Run the compiled $0089E0 hook (JSL NmiArbiter_BeginVBlank : BCS $0089EC) plus the
        vanilla $0089E7 tail. Returns (exit_pc, carry_at_0089E7, reached_0089E7)."""
        c = h.cpu
        c.sp, c.dp, c.db = 0x01F0, 0x0000, 0x00
        c.mf, c.xf, c.e, c.d, c.c = True, True, False, False, False
        c.k, c.pc = 0x00, 0x89E0
        carry_at_e7, reached_e7 = False, False
        for _ in range(50000):
            cur = ((c.k << 16) | c.pc) & 0x7FFFFF
            if cur == 0x0089E7:
                reached_e7, carry_at_e7 = True, bool(c.c)
            if cur in (self.NMI_DO_SPRITES, self.NMI_SKIP_SPRITES):
                self.assertEqual(c.sp, 0x01F0, "stack drift through BeginVBlank hook")
                return cur, carry_at_e7, reached_e7
            h.lib.cpu_runOpcode(h.p)
        raise AssertionError(f"NMI sprite decision did not resolve (stuck at {c.k:02X}:{c.pc:04X})")

    def test_01_mode09_0a_table_and_disproof_of_starvation(self) -> None:
        tbl = lorom_pc(self.arb_labels["Oracle_NmiArbiter_Mode17Bytes"])
        vals = struct.unpack_from("<25H", self.arb_rom, tbl)
        self.assertEqual(vals[0x09], 4096)
        self.assertEqual(vals[0x0A], 4096)
        # Unchanged control entries
        self.assertEqual((vals[0x00], vals[0x06], vals[0x08], vals[0x0B], vals[0x0C], vals[0x0D], vals[0x12]),
                         (0, 2048, 1024, 1024, 4096, 4096, 2048))

        hook = lorom_pc(0x0089E0)
        self.assertEqual(self.arb_rom[hook], 0x22)  # JSL NmiArbiter_BeginVBlank
        self.assertEqual(self.arb_rom[hook + 4 : hook + 6], bytes([0xB0, 0x06]))  # BCS $0089EC
        nmi_rom = bytearray(self.arb_rom)
        nmi_rom[lorom_pc(0x0089E7) : lorom_pc(0x0089E7) + len(self.VANILLA_0089E7)] = self.VANILLA_0089E7

        h = VramHarness(self.lib, bytes(nmi_rom), self.arb_labels)
        try:
            # Frame 1: $17=$0A, $0710=$0A -> mandatory 544+4096, budget clamps to 0.
            # BeginVBlank returns C=0 (it never sets VBlank_LinkAdjusted bit 7 while $0710 != 0),
            # so BCS falls through and the vanilla $00:89E7 LDA $0710 : BEQ takes the sprite skip.
            h.w8(0x10, 0x07); h.w8(0x11, 0x0E); h.w8(0x17, 0x0A); h.w8(0x0710, 0x0A)
            h.call_jsl(h.addr("NmiArbiter_BeginVBlank"), mf=True, xf=True)
            self.assertEqual(h.u16(h.addr("VBlank_MandatoryBytes")), 544 + 4096)
            self.assertEqual(h.u16(h.addr("VBlank_BudgetRem")), 0)
            self.assertFalse(h.cpu.c)
            self.assertEqual(h.u8(h.addr("VBlank_LinkAdjusted")) & 0x80, 0)
            self.assertEqual(h.u16(h.addr("NmiArbiter_AnimYieldCnt")), 0)
            exit_pc, carry_e7, reached_e7 = self._run_nmi_sprite_decision(h)
            self.assertTrue(reached_e7, "BCS must fall through to vanilla $0089E7 on the $0710=$0A frame")
            self.assertFalse(carry_e7)
            self.assertEqual(exit_pc, self.NMI_SKIP_SPRITES, "vanilla $0710 != 0 branch must skip sprite/AnimBG updates")

            # Frame 2: next idle frame completely resets budget (no starvation carried over).
            h.w8(0x11, 0x00); h.w8(0x17, 0x00); h.w8(0x0710, 0x00)
            h.call_jsl(h.addr("NmiArbiter_BeginVBlank"), mf=True, xf=True)
            self.assertEqual(h.u16(h.addr("VBlank_MandatoryBytes")), 544 + 1280)
            self.assertEqual(h.u16(h.addr("VBlank_BudgetRem")), 736)
            self.assertFalse(h.cpu.c)
            # Control: the same compiled path runs sprite updates on the idle frame.
            exit_pc, _, reached_e7 = self._run_nmi_sprite_decision(h)
            self.assertTrue(reached_e7)
            self.assertEqual(exit_pc, self.NMI_DO_SPRITES)

            # Frame 3: $11 != 0 denies AnimBG even with 736 B free.
            h.w8(0x11, 0x02)
            h.call_jsl(h.addr("NmiArbiter_BeginVBlank"), mf=True, xf=True)
            self.assertEqual(h.u16(h.addr("VBlank_BudgetRem")), 736)
            h.call_jsl(h.addr("NmiArbiter_TrySpendAnimBg"), mf=True, xf=False)
            self.assertTrue(h.cpu.c)
            self.assertEqual(h.u16(h.addr("NmiArbiter_AnimYieldCnt")), 1)
        finally:
            h.close()

    def test_02_path_a_d4_stair_arrivals_preserve_512b_anim_tail(self) -> None:
        cases = (
            (0x018, 0x0E, 0xA680),
            (0x045, 0x06, 0xAA80),
            (0x034, 0x07, 0xAE80),
            (0x08A, 0x11, 0xA680),
            (0x046, 0x0E, 0xAA80),
            (0x025, 0x06, 0xAE80),
            (0x026, 0x11, 0xA680),
        )
        for room, submod, phase in cases:
            h = VramHarness(self.lib, self.d4_rom, self.d4_labels)
            try:
                h.w8(0x10, 0x07); h.w8(0x11, submod); h.w8(0x1B, 0x01)
                h.w16(0xA0, room); h.w16(0x0134, 0x3B00); h.w16(0x0ADC, phase)
                h.ram[0x11000:0x11E00] = b"\x55" * 0xE00
                h.ram[0x11E00:0x12000] = b"\x00" * 0x200
                expected = bytes(((phase >> 8) ^ (i & 0xFF)) | 0x01 for i in range(0x200))
                h.ram[phase : phase + 0x200] = expected
                h.call_jsl(0x028E1D, dbr=0x02, mf=True, xf=True)
                self.assertEqual((h.u8(0x17), h.u8(0x0710)), (0x0A, 0x0A))
                self.assertEqual(bytes(h.ram[0x11E00:0x12000]), expected, f"room ${room:03X} sub ${submod:02X}")
                self.assertEqual(bytes(h.ram[0x11000:0x11E00]), b"\x55" * 0xE00)
                self.assertTrue(h.cpu.mf and h.cpu.xf and h.cpu.db == 0x02)
            finally:
                h.close()

    def test_03_path_a_power_shrine_and_negative_controls(self) -> None:
        # Power Shrine regression control ($074 -> $075, lava $7F:1EC0..$7F:1F3F)
        h = VramHarness(self.lib, self.d4_rom, self.d4_labels)
        try:
            h.w8(0x10, 0x07); h.w8(0x11, 0x0E); h.w8(0x1B, 0x01)
            h.w16(0xA0, 0x0075); h.w16(0xA2, 0x0074); h.w16(0x0134, 0x3B00); h.w16(0x0ADC, 0xAA80)
            lava = bytes(0x80 | (i & 0x7F) for i in range(0x80))
            h.ram[0xAA80 + 0xC0 : 0xAA80 + 0x140] = lava
            h.call_jsl(0x028E1D, dbr=0x02, mf=True, xf=True)
            self.assertEqual(bytes(h.ram[0x11EC0:0x11F40]), lava)
        finally:
            h.close()

        # Negative controls must leave $7F:1E00..$7F:1FFF untouched while still setting $17/$0710=$0A
        for mod, indoors, vram_dst, phase in (
            (0x09, 0x01, 0x3B00, 0xA680),  # overworld module
            (0x07, 0x00, 0x3B00, 0xA680),  # outdoors
            (0x07, 0x01, 0x3C00, 0xA680),  # non-$3B00 dest
            (0x07, 0x01, 0x3B00, 0x9000),  # overworld AnimBG phase
            (0x07, 0x01, 0x3B00, 0x0000),  # uninitialized phase
        ):
            h = VramHarness(self.lib, self.d4_rom, self.d4_labels)
            try:
                h.w8(0x10, mod); h.w8(0x11, 0x0E); h.w8(0x1B, indoors)
                h.w16(0x0134, vram_dst); h.w16(0x0ADC, phase)
                h.ram[0x11E00:0x12000] = b"\x33" * 0x200
                h.call_jsl(0x028E1D, dbr=0x02, mf=True, xf=True)
                self.assertEqual((h.u8(0x17), h.u8(0x0710)), (0x0A, 0x0A))
                self.assertEqual(bytes(h.ram[0x11E00:0x12000]), b"\x33" * 0x200)
            finally:
                h.close()

    def test_04_path_b_d4_37_to_36_style_sync_restores_full_1024b_vram(self) -> None:
        for prev_style, dst_room, expected_style, phase in (
            (0xFB, 0x0036, 0x85, 0xAE80),  # $37 W0 -> $36 Treasury
            (0x85, 0x0037, 0xFB, 0xA680),  # $36 -> $37 Spillway
        ):
            h = VramHarness(self.lib, self.d4_rom, self.d4_labels)
            try:
                h.w8(0x1B, 0x01); h.w8(0x7EF3CA, 0x00); h.w16(0xA0, dst_room)
                h.w8(0x0AA1, 0x01); h.w8(0x0AA2, 0x01); h.w8(0x13, 0x0F)
                h.w8(0x7F5408, prev_style); h.w16(0x0ADC, phase)
                expected = bytes(((phase >> 8) ^ (i & 0xFF)) | 0x01 for i in range(0x400))
                h.ram[phase : phase + 0x400] = expected

                def clobber_vram() -> None:
                    h.vram[0x7600:0x7800] = b"\x00" * 0x200
                    h.vram[0x7800:0x7A00] = b"\xEE" * 0x200

                h.pc_hooks[0x00E221] = clobber_vram
                h.call_jsl(h.addr("AbyssGbc_SyncStyle"), dbr=0x02, mf=True, xf=True)
                self.assertEqual((h.u8(0x0270), h.u8(0x0271)), (0x5A, 0x5D))
                self.assertEqual(h.u8(0x7F5408), expected_style)
                self.assertEqual(h.u8(0x13), 0x0F)
                self.assertEqual(h.vram_writes, 1024)
                self.assertEqual(h.vram_writes_unblanked, 0)
                self.assertEqual(bytes(h.vram[0x7600:0x7A00]), expected)
                self.assertEqual(h.dma_events, [])
            finally:
                h.close()

    def test_05_path_b_same_style_35_to_36_and_invalid_phase_controls(self) -> None:
        # Same-style control ($35 -> $36, $85 -> $85): no blanking, 0 VRAM writes.
        h = VramHarness(self.lib, self.d4_rom, self.d4_labels)
        try:
            h.w8(0x1B, 0x01); h.w8(0x7EF3CA, 0x00); h.w16(0xA0, 0x0036)
            h.w8(0x0AA1, 0x01); h.w8(0x0AA2, 0x01); h.w8(0x13, 0x0F)
            h.w8(0x7F5408, 0x85); h.w16(0x0ADC, 0xA680)
            h.call_jsl(h.addr("AbyssGbc_SyncStyle"), dbr=0x02, mf=True, xf=True)
            self.assertEqual((h.u8(0x0270), h.u8(0x0271), h.vram_writes, h.inidisp), (0x00, 0x00, 0, 0x0F))
        finally:
            h.close()

        # Invalid phase ($0ADC=$0000) skips VRAM upload cleanly after style reload.
        h = VramHarness(self.lib, self.d4_rom, self.d4_labels)
        try:
            h.w8(0x1B, 0x01); h.w8(0x7EF3CA, 0x00); h.w16(0xA0, 0x0036)
            h.w8(0x0AA1, 0x01); h.w8(0x0AA2, 0x01); h.w8(0x13, 0x0F)
            h.w8(0x7F5408, 0xFB); h.w16(0x0ADC, 0x0000)
            h.call_jsl(h.addr("AbyssGbc_SyncStyle"), dbr=0x02, mf=True, xf=True)
            self.assertEqual((h.u8(0x0270), h.u8(0x0271), h.vram_writes, h.u8(0x13)), (0x5A, 0x5D, 0, 0x0F))
        finally:
            h.close()


if __name__ == "__main__":
    unittest.main()
