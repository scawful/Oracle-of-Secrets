#!/usr/bin/env python3
"""LakeSNES 65816 unit tests for Core/nmi_arbiter.asm VBlank DMA budget, deferral,
4x256B AnimBG staging, $17=$06 ZSOW reservation/deferral, and transition gating.
"""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lakesnes_cache import Cpu, load_lakesnes_lib  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def find_asar() -> str | None:
    return shutil.which("z3asm") or shutil.which("asar")


def parse_sym(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
        if m and ":" not in m.group(3):
            labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


def lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def build_arbiter_rom() -> tuple[bytes, dict[str, int]]:
    asar = find_asar()
    if not asar:
        raise AssertionError("z3asm or asar binary required")

    asm_source = """
lorom
incsrc "Util/macros.asm"
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"
!ENABLE_HORSE_FORM = 0
incsrc "Core/structs.asm"
incsrc "Core/ram.asm"
namespace Oracle
  incsrc "Core/sram.asm"
  incsrc "Core/symbols.asm"
namespace off

; Stubs for external calls referenced by Core/nmi_arbiter.asm
org $3F8000
namespace Oracle
HUD_NMIUpload:
  LDA.b #$01 : RTL
HUD_StripAndSunTiles:
  fillbyte $11 : fill 32
HUD_StripAndMoonTiles:
  fillbyte $22 : fill 32
FormHud_NmiUploadStep_Long:
  CLC : RTL
TradingQuest_NmiHudChr_Long:
  RTL
RocsCape_HudIconNmiUpload:
  RTL
HylianGuard_ArbiterStage:
  LDA.b #$81 : RTL
namespace off

; Sentinel at $008034 (MainGameLoop target of HudTransfer_FrameReady JML $008034)
org $008034
MainGameLoop_Sentinel:
  RTL

; Include the real Core/nmi_arbiter.asm directly
!HYLIAN_GUARD_NMI_UPLOAD = 1
!HYLIAN_GUARD_WRAM_DEFINED = 1
namespace Oracle
  incsrc "Core/nmi_arbiter.asm"
namespace off
"""
    with tempfile.TemporaryDirectory(prefix="oos-vblank-budget-") as tmp:
        td = Path(tmp)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(asm_source, encoding="utf-8")
        buf = bytearray(0x400000)
        # Hook preimages asserted by Core/nmi_arbiter.asm
        buf[lorom_pc(0x00805D) : lorom_pc(0x008061)] = bytes([0x64, 0x12, 0x80, 0xD3])
        buf[lorom_pc(0x0089E0) : lorom_pc(0x0089E7)] = bytes([0xC2, 0x10, 0xA9, 0x80, 0x8D, 0x15, 0x21])
        buf[lorom_pc(0x0089EC) : lorom_pc(0x0089EF)] = bytes([0x4C, 0x67, 0x8B])
        buf[lorom_pc(0x00FA06) : lorom_pc(0x00FA0B)] = bytes([0x64, 0x16, 0x9C, 0x10, 0x07])
        rom.write_bytes(buf)
        cmd = [asar]
        if Path(asar).name != "z3asm":
            cmd.append("--no-title-check")
        cmd.extend([f"-I{ROOT}", "--symbols=wla", f"--symbols-path={sym}", str(src), str(rom)])
        res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, errors="replace")
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        return rom.read_bytes(), parse_sym(sym)


class ArbiterHarness:
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.dma_events: list[tuple[int, int, int, int]] = []  # (vram_word, src24, size, badr)
        self.vram_addr = 0
        self.dma_regs = [[0] * 8 for _ in range(8)]
        self._rcb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._wcb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._icb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._rcb, self._wcb, self._icb)
        self.cpu = self.p.contents

    def addr(self, name: str) -> int:
        if name in self.labels:
            return self.labels[name]
        return self.labels[f"Oracle_{name}"]

    @staticmethod
    def ram_off(addr: int) -> int | None:
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return addr - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def read(self, addr: int) -> int:
        off = self.ram_off(addr)
        if off is not None:
            return self.ram[off]
        if addr & 0x8000:
            pc = lorom_pc(addr)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def write(self, addr: int, val: int) -> None:
        val &= 0xFF
        off = self.ram_off(addr)
        if off is not None:
            self.ram[off] = val
            return
        lo = addr & 0xFFFF
        if lo == 0x2116:
            self.vram_addr = (self.vram_addr & 0xFF00) | val
        elif lo == 0x2117:
            self.vram_addr = (self.vram_addr & 0x00FF) | (val << 8)
        elif 0x4300 <= lo <= 0x437F:
            ch = (lo >> 4) & 7
            reg = lo & 0xF
            if reg < 8:
                self.dma_regs[ch][reg] = val
        elif lo == 0x420B:
            for ch in range(8):
                if val & (1 << ch):
                    r = self.dma_regs[ch]
                    src24 = (r[4] << 16) | (r[3] << 8) | r[2]
                    sz = (r[6] << 8) | r[5]
                    if sz == 0:
                        sz = 65536
                    self.dma_events.append((self.vram_addr, src24, sz, r[1]))
                    r[5] = r[6] = 0

    def u8(self, addr: int) -> int:
        return self.read(addr)

    def u16(self, addr: int) -> int:
        return self.read(addr) | (self.read(addr + 1) << 8)

    def w8(self, addr: int, val: int) -> None:
        self.write(addr, val)

    def w16(self, addr: int, val: int) -> None:
        self.write(addr, val & 0xFF)
        self.write(addr + 1, (val >> 8) & 0xFF)

    def call_jsl(self, target: int, *, a: int = 0, x: int = 0, y: int = 0, mf: bool = True, xf: bool = True, dbr: int = 0) -> None:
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
        for _ in range(20000):
            cur = ((c.k << 16) | c.pc) & 0x7FFFFF
            if cur == sentinel:
                if c.sp != 0x01F0:
                    raise AssertionError(f"Stack drift at 0x{target:06X}: sp=0x{c.sp:04X}")
                return
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Timeout calling 0x{target:06X} (stuck at 0x{c.k:02X}:{c.pc:04X})")


class VBlankDmaBudgetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom, cls.labels = build_arbiter_rom()
        cls.lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu, optional=True)
        if cls.lib is None:
            raise unittest.SkipTest("lakesnes CPU library not found")

    def test_01_begin_vblank_hook_bytes_and_steady_fast_path(self) -> None:
        # Hook at $0089E0..$0089E6 must be JSL NmiArbiter_BeginVBlank|$800000 : BCS $0089EC : NOP
        pc = lorom_pc(0x0089E0)
        self.assertEqual(self.rom[pc], 0x22)
        self.assertEqual(self.rom[pc + 4], 0xB0)  # BCS
        self.assertEqual(self.rom[pc + 5], 0x06)  # +6 -> $0089EC
        self.assertEqual(self.rom[pc + 6], 0xEA)  # NOP

        h = ArbiterHarness(self.lib, self.rom, self.labels)
        h.call_jsl(h.addr("NmiArbiter_BeginVBlank"), y=0x1234, mf=True, xf=True)
        self.assertFalse(h.cpu.c, "Steady frame must not skip sprite updates")
        self.assertEqual(h.cpu.y & 0xFFFF, 0x1234, "BeginVBlank must preserve Y")
        self.assertEqual(h.u16(h.addr("VBlank_MandatoryBytes")), 544 + 1280)
        self.assertEqual(h.u16(h.addr("VBlank_BudgetRem")), 2560 - (544 + 1280))
        self.assertEqual(h.u8(0x0710), 0x00)

    def test_02_begin_vblank_skips_sprites_on_crowded_frames_without_mutating_0710(self) -> None:
        cases = [
            ("stripes14_dialogue", {0x14: 0x01, 0x10: 0x0E, 0x11: 0x02}, 544 + 512),
            ("cgram_plus_hud_owload", {0x15: 0x01, 0x16: 0x01, 0x10: 0x08}, 544 + 512 + 512),
            ("staged_hud_burst", {0x16: 0x01, 0x10: 0x09}, 544 + 512),
            ("ow_scroll_m17_03", {0x17: 0x03, 0x10: 0x09}, 544 + 512),
            ("heavy_mode17_text", {0x17: 0x02, 0x10: 0x0E}, 544 + 2016),
            ("inc_vram_19", {0x19: 0x01, 0x10: 0x09}, 544 + 512),
        ]
        for label, writes, expected_mand in cases:
            with self.subTest(case=label):
                h = ArbiterHarness(self.lib, self.rom, self.labels)
                for a, v in writes.items():
                    h.w8(a, v)
                if label == "staged_hud_burst":
                    h.w8(h.addr("HudTransfer_Stage"), 0x12)
                h.call_jsl(h.addr("NmiArbiter_BeginVBlank"), mf=True, xf=True)
                self.assertTrue(h.cpu.c, f"{label}: expected C=1 to skip Link+idle chain")
                self.assertEqual(h.u8(0x0710), 0x00, f"{label}: must NOT mutate $0710")
                self.assertEqual(h.u16(h.addr("VBlank_MandatoryBytes")), expected_mand)

    def test_03_pure_cgram_keeps_link_but_denies_optional_256b_and_m17_06_reserves_2k(self) -> None:
        # Pure CGRAM ($15=1, e.g. hourly palette rollover): Link stays active (C=0),
        # mandatory = 544+1280+512 = 2336 -> rem = 224 < 256 -> denies 256 B sprite uploaders!
        h = ArbiterHarness(self.lib, self.rom, self.labels)
        h.w8(0x10, 0x09)
        h.w8(0x15, 0x01)
        h.call_jsl(h.addr("NmiArbiter_BeginVBlank"), mf=True, xf=True)
        self.assertFalse(h.cpu.c, "Pure CGRAM frame must keep Link active")
        self.assertEqual(h.u16(h.addr("VBlank_MandatoryBytes")), 544 + 1280 + 512)
        self.assertEqual(h.u16(h.addr("VBlank_BudgetRem")), 224)

        h.call_jsl(h.addr("NmiArbiter_TrySpend"), a=256, mf=False, xf=False)
        self.assertTrue(h.cpu.c, "256 B optional DMA must yield on CGRAM rollover frame")

        # Mode $17 == $06 (ZSCustomOverworld NMI_UpdateChr_Bg2HalfAndAnimated, $0710=$06):
        h2 = ArbiterHarness(self.lib, self.rom, self.labels)
        h2.w8(0x17, 0x06)
        h2.w8(0x0710, 0x06)
        h2.call_jsl(h2.addr("NmiArbiter_BeginVBlank"), mf=True, xf=True)
        self.assertEqual(h2.u16(h2.addr("VBlank_MandatoryBytes")), 544 + 2048)
        self.assertEqual(h2.u16(h2.addr("VBlank_BudgetRem")), 0)

    def test_04_tryspend_gates_transitions_inc19_and_second_256b_streamer(self) -> None:
        # 1. Active transition ($10=$09, $11=$06) denies TrySpend
        h = ArbiterHarness(self.lib, self.rom, self.labels)
        h.w8(0x10, 0x09)
        h.w8(0x11, 0x06)
        h.call_jsl(h.addr("NmiArbiter_BeginVBlank"), mf=True, xf=True)
        h.call_jsl(h.addr("NmiArbiter_TrySpend"), a=256, mf=False, xf=False)
        self.assertTrue(h.cpu.c, "TrySpend must deny during OW transition $11 != 0")

        # 2. Castle room entry ($10=$07, $11=$0F) denies TrySpend
        h.w8(0x10, 0x07)
        h.w8(0x11, 0x0F)
        h.call_jsl(h.addr("NmiArbiter_TrySpend"), a=256, mf=False, xf=False)
        self.assertTrue(h.cpu.c, "TrySpend must deny during UW transition $11 != 0")

        # 3. Incremental reload ($19 != 0) denies TrySpend even when $11 == 0
        h.w8(0x11, 0x00)
        h.w8(0x19, 0x01)
        h.call_jsl(h.addr("NmiArbiter_TrySpend"), a=256, mf=False, xf=False)
        self.assertTrue(h.cpu.c, "TrySpend must deny when $19 != 0")

        # 4. Steady frame grants first 256 B, denies second 256 B after Nmi_CustomDmaUsed=1,
        #    while still allowing < 256 B (e.g. P2 128 B sword)
        h.w8(0x19, 0x00)
        h.call_jsl(h.addr("NmiArbiter_BeginVBlank"), mf=True, xf=True)
        h.call_jsl(h.addr("NmiArbiter_TrySpend"), a=256, mf=False, xf=False)
        self.assertFalse(h.cpu.c, "First 256 B on steady frame must succeed")
        h.w8(h.addr("Nmi_CustomDmaUsed"), 0x01)
        h.call_jsl(h.addr("NmiArbiter_TrySpend"), a=256, mf=False, xf=False)
        self.assertTrue(h.cpu.c, "Second 256 B after Nmi_CustomDmaUsed=1 must yield")
        h.call_jsl(h.addr("NmiArbiter_TrySpend"), a=128, mf=False, xf=False)
        self.assertFalse(h.cpu.c, "128 B follow-up (e.g. P2 sword) stays allowed within budget")

    def test_05_anim_bg_8x128b_staging_and_yield_preservation(self) -> None:
        h = ArbiterHarness(self.lib, self.rom, self.labels)
        h.w8(0x10, 0x09)
        h.w16(0x0ADC, 0x9000)
        h.w16(0x0134, 0x3C00)
        h.w8(0x4304, 0x7E)
        h.w16(0x4302, 0x9000)

        expected = [
            (0x3C00 + i * 0x40, 0x7E9000 + i * 0x80, 128, 0x5B if i < 7 else 0x5A, i + 1 if i < 7 else 0x00)
            for i in range(8)
        ]
        for idx, (exp_vram, exp_src, exp_sz, exp_valid, exp_sub) in enumerate(expected):
            h.dma_events.clear()
            h.call_jsl(h.addr("NmiArbiter_BeginVBlank"), mf=True, xf=True)
            h.call_jsl(h.addr("NmiArbiter_TrySpendAnimBg"), mf=True, xf=False)
            self.assertFalse(h.cpu.c, f"Stage {idx}: TrySpendAnimBg must grant 128 B")
            self.assertEqual(h.u16(h.addr("VBlank_BudgetRem")), 736 - 128)
            self.assertEqual(h.u8(h.addr("Nmi_CustomDmaUsed")), 1)
            h.call_jsl(h.addr("Horse_AnimBgEmitStaged_Long"), mf=True, xf=False)
            self.assertEqual(len(h.dma_events), 1)
            vram, src, sz, _ = h.dma_events[0]
            self.assertEqual((vram, src, sz), (exp_vram, exp_src, exp_sz), f"Stage {idx} mismatch")
            self.assertEqual(h.u8(h.addr("Horse_AnimCacheValid")), exp_valid)
            self.assertEqual(h.u8(h.addr("Slot1_ArbiterSpare")), exp_sub)

            # Mid-stream yield after stage 2 must preserve Horse_AnimCacheValid=$5B & sub-stage=3
            if idx == 2:
                h.call_jsl(h.addr("NmiArbiter_TrySpendAnimBg"), mf=True, xf=False)
                self.assertTrue(h.cpu.c, "Second AnimBG spend on same frame must yield via Nmi_CustomDmaUsed")
                self.assertEqual(h.u8(h.addr("Horse_AnimCacheValid")), 0x5B)
                self.assertEqual(h.u8(h.addr("Slot1_ArbiterSpare")), 0x03)

    def test_06_hud_transfer_defers_cgram_and_hud_off_visible_mode17_06(self) -> None:
        h = ArbiterHarness(self.lib, self.rom, self.labels)
        h.w8(0x10, 0x09)
        h.w8(0x11, 0x05)
        h.w8(0x13, 0x0F)   # visible screen
        h.w8(0x15, 0x01)   # CGRAM pending
        h.w8(0x16, 0x01)   # HUD pending
        h.w8(0x17, 0x06)   # ZSOW 4 KB sheet pair
        h.w8(0x0710, 0x06)
        h.w8(0x12, 0x01)

        # Call HudTransfer_FrameReady (exits via JML $008034 -> our RTL sentinel!)
        h.call_jsl(h.addr("HudTransfer_FrameReady"), mf=True, xf=True)
        self.assertEqual(h.u8(0x12), 0x00, "Must unlock NMI ($12=0)")
        self.assertEqual(h.u8(0x15), 0x00, "Must defer $15 off visible $17=$06")
        self.assertEqual(h.u8(h.addr("HudTransfer_CgramPending")), 0x01)
        self.assertEqual(h.u8(0x16), 0x00, "Must defer $16 off visible $17=$06")
        self.assertEqual(h.u8(h.addr("HudTransfer_Stage")), 0x10)

    def test_07_run_slot1_yields_on_active_transition(self) -> None:
        h = ArbiterHarness(self.lib, self.rom, self.labels)
        h.w8(0x10, 0x09)
        h.w8(0x11, 0x06)  # OW scroll active
        h.w8(h.addr("Slot1_ActiveOwner"), 0x01)
        h.w8(h.addr("Slot1_Stage"), 0x80)
        h.w8(h.addr("HylianGuard_VramState"), 0x80)
        h.call_jsl(h.addr("NmiArbiter_BeginVBlank"), mf=True, xf=True)
        self.assertFalse(h.cpu.c, "Must not early-dispatch Slot1 during active transition $11 != 0")
        h.call_jsl(h.addr("NmiArbiter_RunSlot1"), mf=True, xf=False)
        self.assertEqual(h.u8(h.addr("Slot1_Stage")), 0x80, "Must not advance Slot1 during $11 != 0")
        self.assertNotEqual(h.u8(h.addr("VBlank_YieldMask")) & 0x02, 0)

    def test_08_begin_vblank_early_dispatches_slot1_without_link_burst(self) -> None:
        h = ArbiterHarness(self.lib, self.rom, self.labels)
        h.w8(0x10, 0x09)
        h.w8(0x11, 0x00)
        h.w8(h.addr("Slot1_ActiveOwner"), 0x01)
        h.w8(h.addr("Slot1_Stage"), 0x80)
        h.w8(h.addr("HylianGuard_VramState"), 0x80)
        h.call_jsl(h.addr("NmiArbiter_BeginVBlank"), y=0x5678, mf=True, xf=True)
        self.assertTrue(h.cpu.c, "Early Slot1 dispatch must return C=1 to skip Link+idle chain")
        self.assertEqual(h.cpu.y & 0xFFFF, 0x5678, "Must preserve Y")
        self.assertEqual(h.u8(0x0710), 0x00, "Must NOT mutate $0710")
        self.assertEqual(h.u8(h.addr("Slot1_Stage")), 0x81, "Must advance Slot1 stage $80 -> $81")
        self.assertEqual(h.u8(h.addr("Nmi_CustomDmaUsed")), 0x01)
        self.assertEqual(h.u16(h.addr("VBlank_MandatoryBytes")), 544)
        self.assertEqual(h.u16(h.addr("VBlank_FrameSpent")), 544 + 256)

    def test_09_begin_vblank_never_skips_link_on_file_select(self) -> None:
        # File Select ($10=$01..$04) sets $14=1 every frame and relies on
        # NMI_UpdateChr_Link to upload Link's standing tiles into VRAM $4000.
        for mod in (0x01, 0x02, 0x03, 0x04):
            h = ArbiterHarness(self.lib, self.rom, self.labels)
            h.w8(0x10, mod)
            h.w8(0x14, 0x01)
            h.w8(0x0710, 0x00)
            h.call_jsl(h.addr("NmiArbiter_BeginVBlank"), mf=True, xf=True)
            self.assertFalse(h.cpu.c, f"Module ${mod:02X} must NOT skip Link DMA when $14=1")
            self.assertEqual(h.u8(h.addr("VBlank_LinkAdjusted")) & 0x80, 0)

        # Gameplay ($10=$09) still skips Link DMA on crowded $14=1 frames.
        h = ArbiterHarness(self.lib, self.rom, self.labels)
        h.w8(0x10, 0x09)
        h.w8(0x14, 0x01)
        h.w8(0x0710, 0x00)
        h.call_jsl(h.addr("NmiArbiter_BeginVBlank"), mf=True, xf=True)
        self.assertTrue(h.cpu.c, "Gameplay module $09 must still skip Link DMA when $14=1")


if __name__ == "__main__":
    unittest.main()
