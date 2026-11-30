#!/usr/bin/env python3
"""Compiled 65816 LakeSNES & art tests for Running Man ($74, OW $00) Slot-3 4BPP sheet."""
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
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))
import build_mc_running_man_4bpp as rm4  # noqa: E402

SPR_ACTION = 0x0D80
SPR_FRAME = 0x0DC0
SPR_MISCC = 0x0DE0
SPR_TIMERA = 0x0DF0
SPR_MISCE = 0x0EB0
OAM = 0x0800
OAM_HI = 0x0A20

WRAM_VRAM_STATE = 0x7F5ADB
WRAM_LAST_AREA = 0x7F5ADC
WRAM_LAST_IND = 0x7F5ADD
WRAM_WORLD = 0x7EF3CA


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


HARNESS_ASM = r"""
lorom
incsrc "Util/macros.asm"
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"
!DISABLE_ITEMS = 0
!SPECIAL_OVERWORLD_NATIVE = 0
!NMI_ARBITER_DEFINED = 1
incsrc "Core/structs.asm"
incsrc "Core/ram.asm"

namespace Oracle
  incsrc "Core/sram.asm"
  incsrc "Core/symbols.asm"
namespace off

incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

NmiArbiter_TrySpend = $68FE00
SkyLoomi_Bank67End = $67AC00

SpriteDraw_Tabulated = $05DF75
Sprite_DrawShadow = $06DC54
Sprite_PrepOamCoord = $06E416
Sprite_OAM_AllocateDeferToPlayer = $06F864

org $05F800
Test_PrepCall:
  JSR $E896
  RTL

org $05F810
Test_DrawCall:
  JSR $EA4D
  RTL

namespace Oracle
  incsrc "Sprites/NPCs/running_man_4bpp.asm"
namespace off
"""


def compile_standalone() -> tuple[bytes, dict[str, int]]:
    asar = find_asar()
    if not asar:
        raise AssertionError("z3asm/asar binary required")
    with tempfile.TemporaryDirectory(prefix="oos-rm4bpp-") as tmp:
        td = Path(tmp)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(HARNESS_ASM, encoding="utf-8")
        buf = bytearray(0x400000)
        # Pre-seed input ROM with exact vanilla Bank $05 bytes checked by running_man_4bpp.asm.
        prep_off = lorom_pc(0x05E896)
        buf[prep_off : prep_off + 12] = bytes(
            [0xA9, 0x02, 0x9D, 0xB0, 0x0E, 0x9D, 0xE0, 0x0D, 0xFE, 0xA0, 0x0B, 0x60]
        )
        draw_off = lorom_pc(0x05EA4D)
        buf[draw_off : draw_off + 36] = bytes([
            0xA9, 0x02, 0x85, 0x06, 0x64, 0x07, 0xBD, 0xE0, 0x0D, 0x0A, 0x7D, 0xC0, 0x0D,
            0x0A, 0x0A, 0x0A, 0x0A, 0x69, 0xCD, 0x85, 0x08, 0xA9, 0xE9, 0x69, 0x00, 0x85, 0x09,
            0x22, 0x75, 0xDF, 0x05, 0x22, 0x54, 0xDC, 0x06, 0x60,
        ])
        rom.write_bytes(buf)
        cmd = [asar]
        if Path(asar).name != "z3asm":
            cmd.append("--no-title-check")
        cmd.extend([f"-I{ROOT}", "--symbols=wla", f"--symbols-path={sym}", str(src), str(rom)])
        res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, errors="replace")
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        return rom.read_bytes(), parse_sym(sym)


class Harness:
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.stubs: dict[int, object] = {}
        self.io: dict[int, int] = {}
        self.dmas: list[tuple[int, int, int]] = []
        self.vram_slots: dict[int, bytes] = {}
        self.vblank_budget_full = False
        self.tryspend_calls: list[int] = []
        self.screen = (0x0080, 0x0070)
        self.offscreen = False
        self.shadow_calls: list[tuple[int, int, int]] = []
        self.vanilla_tabulated_calls: list[tuple[int, int]] = []
        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents
        self._install_stubs()

    def addr(self, name: str) -> int:
        return self.labels.get(name) or self.labels[f"Oracle_{name}"]

    @staticmethod
    def ram_offset(addr: int) -> int | None:
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return addr - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def read(self, addr: int) -> int:
        if (addr & 0x7FFFFF) in self.stubs:
            return 0x6B  # RTL
        off = self.ram_offset(addr)
        if off is not None:
            return self.ram[off]
        lo = addr & 0xFFFF
        if lo in self.io:
            return self.io[lo]
        if addr & 0x8000:
            pc = lorom_pc(addr)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def write(self, addr: int, val: int) -> None:
        val &= 0xFF
        off = self.ram_offset(addr)
        if off is not None:
            self.ram[off] = val
            return
        lo = addr & 0xFFFF
        if 0x2100 <= lo <= 0x43FF:
            self.io[lo] = val
            if lo == 0x420B and (val & 0x01):
                vm = self.io.get(0x2116, 0) | (self.io.get(0x2117, 0) << 8)
                src = (
                    self.io.get(0x4302, 0)
                    | (self.io.get(0x4303, 0) << 8)
                    | (self.io.get(0x4304, 0) << 16)
                )
                sz = self.io.get(0x4305, 0) | (self.io.get(0x4306, 0) << 8)
                self.dmas.append((vm, src, sz))
                pc = lorom_pc(src)
                self.vram_slots[vm] = self.rom[pc : pc + sz]

    def get(self, addr: int) -> int:
        return self.read(addr)

    def get16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def put(self, addr: int, val: int) -> None:
        self.write(addr, val)

    def put16(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def _install_stubs(self) -> None:
        def stub_tryspend(h: "Harness") -> None:
            h.tryspend_calls.append(h.cpu.a & 0xFFFF)
            h.cpu.c = h.vblank_budget_full

        def stub_prep_oam(h: "Harness") -> None:
            h.cpu.c = h.offscreen
            h.put16(0x00, h.screen[0] & 0xFFFF)
            h.put16(0x02, h.screen[1] & 0xFFFF)
            h.put(0x05, 0x20)

        def stub_alloc_oam(h: "Harness") -> None:
            h.put16(0x90, OAM)
            h.put16(0x92, OAM_HI)

        def stub_shadow(h: "Harness") -> None:
            h.shadow_calls.append((h.cpu.x & 0xFF, h.get16(0x00), h.get16(0x02)))

        def stub_vanilla_tab(h: "Harness") -> None:
            h.vanilla_tabulated_calls.append((h.get(0x06), h.get(0x07)))

        for sym_name, fn in (
            ("NmiArbiter_TrySpend", stub_tryspend),
            ("Sprite_PrepOamCoord", stub_prep_oam),
            ("Sprite_OAM_AllocateDeferToPlayer", stub_alloc_oam),
            ("Sprite_DrawShadow", stub_shadow),
            ("SpriteDraw_Tabulated", stub_vanilla_tab),
        ):
            self.stubs[self.addr(sym_name) & 0x7FFFFF] = fn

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
        max_ops: int = 50000,
    ) -> None:
        c = self.cpu
        c.e = False
        c.mf, c.xf = mf, xf
        c.a, c.x, c.y = a, x, y
        c.db, c.dp = dbr, 0
        sentinel = 0x7E1FFE
        self.ram[0x1FF0] = (sentinel >> 16) & 0xFF
        self.ram[0x1FEF] = (sentinel >> 8) & 0xFF
        self.ram[0x1FEE] = sentinel & 0xFF
        c.sp = 0x1FED
        c.k = (target >> 16) & 0xFF
        c.pc = target & 0xFFFF
        for _ in range(max_ops):
            pc24 = (c.k << 16) | c.pc
            if pc24 == 0x7E1FFF:
                return
            masked = pc24 & 0x7FFFFF
            if masked in self.stubs:
                self.stubs[masked](self)
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"call_jsl(${target:06X}) exceeded {max_ops} ops at ${c.k:02X}:{c.pc:04X}")


class TestRunningMan4Bpp(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom, cls.labels = compile_standalone()
        cls.lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu, optional=False)

    def _new(self) -> Harness:
        return Harness(self.lib, self.rom, self.labels)

    def test_4bpp_bundle_and_bank67_parity(self) -> None:
        ok, msg = rm4.check_bundle(root=ROOT)
        self.assertTrue(ok, msg)
        asset = (ROOT / rm4.OUT_4BPP).read_bytes()
        self.assertEqual(len(asset), 2048)

        gfx = self.labels.get("RunningMan_GfxStart") or self.labels["Oracle_RunningMan_GfxStart"]
        bank_start = self.labels.get("RunningMan_Bank67Start") or self.labels["Oracle_RunningMan_Bank67Start"]
        bank_end = self.labels.get("RunningMan_Bank67End") or self.labels["Oracle_RunningMan_Bank67End"]
        self.assertGreaterEqual(bank_start, 0x67AC00)
        self.assertLessEqual(bank_end, 0x67B800)
        self.assertEqual(self.rom[lorom_pc(gfx) : lorom_pc(gfx) + 2048], asset)

    def test_prep_hook_sets_vanilla_fields_and_arms_ow00_only(self) -> None:
        prep = self._new().addr("Test_PrepCall")

        # On LW OW $00: sets vanilla SprMiscE/C/$0BA0 and arms RunningMan_VramState = $80
        h = self._new()
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x00)
        h.put(WRAM_WORLD, 0x00)
        h.call_jsl(prep, x=3, dbr=0x05)
        self.assertEqual(h.get(SPR_MISCE + 3), 0x02)
        self.assertEqual(h.get(SPR_MISCC + 3), 0x02)
        self.assertEqual(h.get(0x0BA0 + 3), 0x01)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x80)
        self.assertEqual(h.get(WRAM_LAST_AREA), 0x00)
        self.assertEqual(h.get(WRAM_LAST_IND), 0x00)

        # Elsewhere (e.g., OW $23 or Indoors or Dark World): vanilla prep runs, Slot 3 stays idle
        for indoors, owscr, world in ((0x00, 0x23, 0x00), (0x01, 0x00, 0x00), (0x00, 0x00, 0x40)):
            h = self._new()
            h.put(0x1B, indoors)
            h.put(0x8A, owscr)
            h.put(WRAM_WORLD, world)
            h.call_jsl(prep, x=4, dbr=0x05)
            self.assertEqual(h.get(SPR_MISCE + 4), 0x02)
            self.assertEqual(h.get(SPR_MISCC + 4), 0x02)
            self.assertEqual(h.get(0x0BA0 + 4), 0x01)
            self.assertEqual(h.get(WRAM_VRAM_STATE), 0x00)

    def test_ensure_vram_preserves_caller_state_and_defers_during_incremental(self) -> None:
        ensure = self._new().addr("RunningMan_EnsureVramLoaded")

        h = self._new()
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x00)
        h.put(WRAM_WORLD, 0x00)
        h.call_jsl(ensure, a=0x1234, x=0x5678, y=0x9ABC, mf=False, xf=False, dbr=0x05)
        self.assertEqual((h.cpu.a, h.cpu.x, h.cpu.y, h.cpu.db), (0x1234, 0x5678, 0x9ABC, 0x05))
        self.assertFalse(h.cpu.mf)
        self.assertFalse(h.cpu.xf)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x80)

        # Active -> live (0x01), stays 0x01 when $19/$0412 are idle
        h.put(WRAM_VRAM_STATE, 0x01)
        h.call_jsl(ensure, a=0xBEEF, x=0x0002, y=0x0001, mf=False, xf=False, dbr=0x05)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x01)

        # Re-arms to 0x80 if vanilla incremental VRAM stream ($19 != 0 or $0412 in 1..15) is active
        h.put(0x0412, 0x07)
        h.call_jsl(ensure, a=0xBEEF, x=0x0002, y=0x0001, mf=False, xf=False, dbr=0x05)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x80)

        h.put(0x0412, 0x00)
        h.put(WRAM_VRAM_STATE, 0x01)
        h.put(0x19, 0x01)
        h.call_jsl(ensure)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x80)

    def test_nmi_upload_8_stages_slot3_and_respects_yield_budget_and_abort(self) -> None:
        ensure = self._new().addr("RunningMan_EnsureVramLoaded")
        nmi = self._new().addr("RunningMan_NmiUpload")
        asset = (ROOT / rm4.OUT_4BPP).read_bytes()

        h = self._new()
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x00)
        h.put(WRAM_WORLD, 0x00)
        h.put16(0x0ADC, 0x1E00)
        h.call_jsl(ensure)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x80)

        # Yield while vanilla $0412 in 1..15 or $19 != 0
        h.put(0x0412, 0x03)
        h.call_jsl(nmi, mf=True, xf=False)
        self.assertFalse(h.cpu.c)
        self.assertEqual(h.dmas, [])
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x80)
        h.put(0x0412, 0x00)

        # Yield cleanly if NMI VBlank budget is exhausted
        h.vblank_budget_full = True
        h.call_jsl(nmi, mf=True, xf=False)
        self.assertFalse(h.cpu.c)
        self.assertEqual(h.dmas, [])
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x80)
        h.vblank_budget_full = False

        # Stream all 8 stages into Slot 3 ($5C00..$5FFF)
        for stage in range(8):
            h.call_jsl(nmi, mf=True, xf=False)
            self.assertTrue(h.cpu.c, f"stage {stage} should run DMA")
            self.assertEqual(h.io.get(0x4304), 0x7E)
            self.assertEqual(h.io.get(0x4302), 0x00)
            self.assertEqual(h.io.get(0x4303), 0x1E)
            expected_state = 0x01 if stage == 7 else (0x81 + stage)
            self.assertEqual(h.get(WRAM_VRAM_STATE), expected_state)

        self.assertEqual(h.tryspend_calls, [256] * 9)  # 1 full-budget probe + 8 stages
        self.assertEqual([(vm, sz) for vm, _, sz in h.dmas], [(0x5C00 + s * 0x80, 256) for s in range(8)])
        rebuilt = b"".join(h.vram_slots[0x5C00 + s * 0x80] for s in range(8))
        self.assertEqual(rebuilt, asset)

        # Context abort clears state cleanly
        h2 = self._new()
        h2.put(0x1B, 0x00)
        h2.put(0x8A, 0x00)
        h2.put(WRAM_WORLD, 0x00)
        h2.call_jsl(ensure)
        h2.put(0x8A, 0x23)
        h2.call_jsl(nmi, mf=True, xf=False)
        self.assertFalse(h2.cpu.c)
        self.assertEqual(h2.get(WRAM_VRAM_STATE), 0x00)

    def test_draw_hook_poses_flip_clipping_and_fallback(self) -> None:
        draw = self._new().addr("Test_DrawCall")

        # 1) While VramState != $01 (still streaming $80..$87), suppress OAM + shadow
        h = self._new()
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x00)
        h.put(WRAM_WORLD, 0x00)
        h.call_jsl(draw, x=2, dbr=0x05)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x80)
        self.assertEqual(h.shadow_calls, [])
        self.assertEqual(h.vanilla_tabulated_calls, [])

        # 2) Active LW OW $00 + VramState==1: verify all 4 directions, X msb ($0100), and shadow
        expected_idle = {
            0: (0xC6, 0xE6, 0x29),  # Up
            1: (0xC0, 0xE0, 0x29),  # Down
            2: (0xCA, 0xEA, 0x69),  # Left (H-flipped Side0)
            3: (0xCA, 0xEA, 0x29),  # Right (unflipped Side0)
        }
        for direction, (top_chr, bot_chr, attr) in expected_idle.items():
            h = self._new()
            h.put(0x1B, 0x00)
            h.put(0x8A, 0x00)
            h.put(WRAM_WORLD, 0x00)
            h.put(WRAM_LAST_AREA, 0x00)
            h.put(WRAM_LAST_IND, 0x00)
            h.put(WRAM_VRAM_STATE, 0x01)
            h.screen = (0x0114, 0x0060)  # X >= 256 exercises X_msb bit 0
            h.put(SPR_ACTION + 2, 0x00)  # Idle
            h.put(SPR_MISCE + 2, direction)
            h.call_jsl(draw, x=2, dbr=0x05)

            # Slot 0: Top 16x16 (y_off = -16 => 0x50)
            self.assertEqual(h.get(OAM + 0), 0x14)
            self.assertEqual(h.get(OAM + 1), 0x50)
            self.assertEqual(h.get(OAM + 2), top_chr)
            self.assertEqual(h.get(OAM + 3), attr)
            self.assertEqual(h.get(OAM_HI + 0), 0x03)

            # Slot 1: Bottom 16x16 (y_off = 0 => 0x60)
            self.assertEqual(h.get(OAM + 4), 0x14)
            self.assertEqual(h.get(OAM + 5), 0x60)
            self.assertEqual(h.get(OAM + 6), bot_chr)
            self.assertEqual(h.get(OAM + 7), attr)
            self.assertEqual(h.get(OAM_HI + 1), 0x03)

            self.assertEqual(h.shadow_calls, [(2, 0x0114, 0x0060)])

        # 3) Sprint ping-pong frames ($1A >> 2) on Down and Left
        for direction, frames in (
            (1, [(0xC0, 0xE0, 0x29), (0xC2, 0xE2, 0x29), (0xC4, 0xE4, 0x29), (0xC2, 0xE2, 0x29)]),
            (2, [(0xCA, 0xEA, 0x69), (0xCC, 0xEC, 0x69), (0xCE, 0xEE, 0x69), (0xCC, 0xEC, 0x69)]),
        ):
            for step, (top_chr, bot_chr, attr) in enumerate(frames):
                h = self._new()
                h.put(0x1B, 0x00)
                h.put(0x8A, 0x00)
                h.put(WRAM_WORLD, 0x00)
                h.put(WRAM_VRAM_STATE, 0x01)
                h.put(SPR_ACTION + 1, 0x02)  # RunRight
                h.put(SPR_TIMERA + 1, 0x00)  # Sprinting ($1A >> 2)
                h.put(SPR_MISCE + 1, direction)
                h.put(0x1A, step << 2)
                h.call_jsl(draw, x=1, dbr=0x05)
                self.assertEqual(h.get(OAM + 2), top_chr)
                self.assertEqual(h.get(OAM + 3), attr)
                self.assertEqual(h.get(OAM + 6), bot_chr)
                self.assertEqual(h.get(OAM + 7), attr)

        # 4) Vertical clipping above top edge clamps OAM Y to $F0
        h = self._new()
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x00)
        h.put(WRAM_WORLD, 0x00)
        h.put(WRAM_VRAM_STATE, 0x01)
        h.screen = (0x0080, 0xFFE0)  # -32 => top=-48, bot=-32 (both offscreen above)
        h.call_jsl(draw, x=1, dbr=0x05)
        self.assertEqual(h.get(OAM + 1), 0xF0)
        self.assertEqual(h.get(OAM + 5), 0xF0)

        # 5) Offscreen from Sprite_PrepOamCoord skips drawing & shadow
        h = self._new()
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x00)
        h.put(WRAM_WORLD, 0x00)
        h.put(WRAM_VRAM_STATE, 0x01)
        h.offscreen = True
        h.call_jsl(draw, x=1, dbr=0x05)
        self.assertEqual(h.shadow_calls, [])

        # 6) Non-OW-$00 falls back cleanly to vanilla SpriteDraw_RunningBoy ($05EA53)
        for indoors, owscr, world in ((0x00, 0x23, 0x00), (0x01, 0x00, 0x00), (0x00, 0x00, 0x40)):
            h = self._new()
            h.put(0x1B, indoors)
            h.put(0x8A, owscr)
            h.put(WRAM_WORLD, world)
            h.call_jsl(draw, x=2, dbr=0x05)
            self.assertEqual(h.vanilla_tabulated_calls, [(2, 0)])
            self.assertEqual(len(h.shadow_calls), 1)


if __name__ == "__main__":
    unittest.main()
