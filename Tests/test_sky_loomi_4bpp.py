#!/usr/bin/env python3
"""Compiled 65816 LakeSNES & art tests for Sky Loomi ($2F) Slot-1 4BPP NMI uploader."""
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
from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))
import build_sky_loomi_4bpp as loom4  # noqa: E402

SPR_Y, SPR_X, SPR_YH, SPR_XH = 0x0D00, 0x0D10, 0x0D20, 0x0D30
SPR_ACTION, SPR_STATE, SPR_SUBTYPE = 0x0D80, 0x0DD0, 0x0E30
SPR_FRAME = 0x0D90
OAM, OAM_HI = 0x0800, 0x0A20

SLOT1_ACTIVE_OWNER = 0x7E022C
SLOT1_STAGE = 0x7E022D
SLOT1_SUBSTATE = 0x7E022E
SLOT1_LANE_MIRROR = 0x7F5F02
SLOT1_LANE_AREA = 0x7F5F0E
WRAM_VRAM_STATE = 0x7F5AD8
WRAM_LAST_AREA = 0x7F5AD9
WRAM_LAST_IND = 0x7F5ADA
OWNER_SKY_LOOMI = 9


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
!NMI_CUSTOM_DMA_WRAM_DEFINED = 1
incsrc "Core/structs.asm"
incsrc "Core/ram.asm"

namespace Oracle
  incsrc "Core/sram.asm"
  incsrc "Core/symbols.asm"
namespace off

incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

NmiArbiter_TrySpend = $68FE00
Slot1_Acquire = $68FE20
Nmi_CustomDmaUsed = $7E073E
Sprite_CheckActive = $069200

org $308000
incsrc "Core/sprite_new_table.asm"

namespace Oracle
  org $328000
  incsrc "Sprites/NPCs/sky_loomi.asm"
namespace off
"""


def compile_standalone() -> tuple[bytes, dict[str, int]]:
    asar = find_asar()
    if not asar:
        raise AssertionError("z3asm/asar binary required")
    with tempfile.TemporaryDirectory(prefix="oos-sl4bpp-") as tmp:
        td = Path(tmp)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(HARNESS_ASM, encoding="utf-8")
        rom.write_bytes(bytearray(0x400000))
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
        self.acquire_calls: list[tuple[int, int, int]] = []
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

    def put(self, addr: int, val: int) -> None:
        self.write(addr, val)

    def put16(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def set_spr_pos(self, x: int, y: int, slot: int = 0) -> None:
        self.put(SPR_X + slot, x & 0xFF)
        self.put(SPR_XH + slot, (x >> 8) & 0xFF)
        self.put(SPR_Y + slot, y & 0xFF)
        self.put(SPR_YH + slot, (y >> 8) & 0xFF)

    def _install_stubs(self) -> None:
        def stub_tryspend(h: "Harness") -> None:
            h.cpu.c = h.vblank_budget_full

        def stub_slot1_acquire(h: "Harness") -> None:
            owner = h.cpu.a & 0xFF
            area_ind = h.cpu.x & 0xFFFF
            area = area_ind & 0xFF
            ind = (area_ind >> 8) & 0xFF
            sub = h.cpu.y & 0xFF
            h.acquire_calls.append((owner, area_ind, sub))
            hit = (
                h.get(SLOT1_ACTIVE_OWNER) == owner
                and h.get(SLOT1_SUBSTATE) == sub
                and h.get(SLOT1_LANE_MIRROR + owner) != 0
                and h.get(SLOT1_LANE_AREA + owner) == area
                and h.get(WRAM_LAST_IND) == ind
                and h.get(WRAM_VRAM_STATE) != 0
            )
            if hit:
                h.cpu.c = False
                return
            h.put(SLOT1_ACTIVE_OWNER, owner)
            h.put(SLOT1_SUBSTATE, sub)
            h.put(SLOT1_STAGE, 0x80)
            h.put(SLOT1_LANE_MIRROR + owner, 0x80)
            h.put(SLOT1_LANE_AREA + owner, area)
            h.put(WRAM_VRAM_STATE, 0x80)
            h.cpu.c = True

        def stub_prep_oam(h: "Harness") -> None:
            h.cpu.c = False
            h.put16(0x90, OAM)
            h.put16(0x92, OAM_HI)
            h.put16(0x00, 0x0080)
            h.put16(0x02, 0x0070)

        def stub_noop(_: "Harness") -> None:
            return

        for sym_name, fn in (
            ("NmiArbiter_TrySpend", stub_tryspend),
            ("Slot1_Acquire", stub_slot1_acquire),
            ("Sprite_PrepOamCoord", stub_prep_oam),
            ("Sprite_OAM_AllocateDeferToPlayer", stub_noop),
            ("Sprite_DrawShadow", stub_noop),
            ("Sprite_CheckActive", stub_noop),
            ("Sprite_PlayerCantPassThrough", stub_noop),
            ("Sprite_DirectionToFacePlayer", stub_noop),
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


class TestSkyLoomi4Bpp(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom, cls.labels = compile_standalone()
        cls.lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu, optional=False)

    def _new(self) -> Harness:
        return Harness(self.lib, self.rom, self.labels)

    def test_4bpp_bundle_and_bank67_parity(self) -> None:
        ok, msg = loom4.check_4bpp_bundle(root=ROOT)
        self.assertTrue(ok, msg)
        asset = (ROOT / loom4.OUT_4BPP).read_bytes()
        gfx = self.labels.get("SkyLoomi_GfxStart") or self.labels["Oracle_SkyLoomi_GfxStart"]
        bank_start = self.labels.get("SkyLoomi_Bank67Start") or self.labels["Oracle_SkyLoomi_Bank67Start"]
        bank_end = self.labels.get("SkyLoomi_Bank67End") or self.labels["Oracle_SkyLoomi_Bank67End"]
        self.assertGreaterEqual(bank_start, 0x67A000)
        self.assertLessEqual(bank_end, 0x67AC00)
        self.assertEqual(self.rom[lorom_pc(gfx) : lorom_pc(gfx) + 2048], asset)

    def test_ensure_vram_preserves_caller_state_and_acquires_slot1(self) -> None:
        ensure = self._new().addr("SkyLoomi_EnsureVramLoaded")

        h = self._new()
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x86)
        h.put(0x00, 0x5A)
        h.call_jsl(ensure, a=0x1234, x=0xABCD, y=0x5678, mf=False, xf=False, dbr=0x32)
        self.assertEqual(h.cpu.a, 0x1234)
        self.assertEqual(h.cpu.x, 0xABCD)
        self.assertEqual(h.cpu.y, 0x5678)
        self.assertFalse(h.cpu.mf)
        self.assertFalse(h.cpu.xf)
        self.assertEqual(h.cpu.db, 0x32)
        self.assertEqual(h.get(0x00), 0x5A)
        self.assertEqual(h.acquire_calls[-1], (OWNER_SKY_LOOMI, 0x0086, 0))
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x80)
        self.assertEqual(h.get(WRAM_LAST_AREA), 0x86)
        self.assertEqual(h.get(WRAM_LAST_IND), 0x00)

        # Already live on OW $86 -> cache HIT preserves $01
        h.put(WRAM_VRAM_STATE, 0x01)
        h.put(SLOT1_LANE_MIRROR + OWNER_SKY_LOOMI, 0x01)
        h.put(SLOT1_STAGE, 0x00)
        h.call_jsl(ensure, a=0x99, x=0x03, y=0x11, mf=True, xf=True, dbr=0x32)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x01)

        # Room $00F7 indoor transition re-arms Slot 1 with ind=$80, area=$F7
        h.put(0x1B, 0x01)
        h.put16(0xA0, 0x00F7)
        h.call_jsl(ensure, mf=True, xf=True, dbr=0x32)
        self.assertEqual(h.acquire_calls[-1], (OWNER_SKY_LOOMI, 0x80F7, 0))
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x80)
        self.assertEqual(h.get(WRAM_LAST_AREA), 0xF7)
        self.assertEqual(h.get(WRAM_LAST_IND), 0x80)

    def test_nmi_8stage_upload_budget_yield_and_abort(self) -> None:
        h = self._new()
        prep = h.addr("Sprite_Loomi_Prep")
        nmi = h.addr("SkyLoomi_NmiUpload")
        gfx = h.addr("SkyLoomi_GfxStart")

        h.put(0x10, 0x09)
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x86)
        h.put(SPR_STATE, 0x09)
        h.put(SPR_SUBTYPE, 0x07)  # Elder Gentari
        h.set_spr_pos(9 * 16, 11 * 16)
        h.put16(0x0ADC, 0xCAFE)
        h.call_jsl(prep, x=0, dbr=0x32)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x80)
        self.assertEqual(h.get(SLOT1_ACTIVE_OWNER), OWNER_SKY_LOOMI)

        # Budget full -> yields cleanly
        h.vblank_budget_full = True
        h.call_jsl(nmi, mf=True, xf=False, dbr=0x00)
        self.assertFalse(h.cpu.c)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x80)
        self.assertEqual(h.dmas, [])

        # Stream all 8 stages -> $5400..$5780 (256 B each)
        h.vblank_budget_full = False
        for s in range(8):
            h.call_jsl(nmi, mf=True, xf=False, dbr=0x00)
            self.assertTrue(h.cpu.c)
            self.assertEqual(h.io.get(0x4304), 0x7E)
            self.assertEqual(h.io.get(0x4302), 0xFE)
            self.assertEqual(h.io.get(0x4303), 0xCA)
            expected_state = 0x01 if s == 7 else (0x80 | (s + 1))
            self.assertEqual(h.get(WRAM_VRAM_STATE), expected_state)
            self.assertEqual(h.get(SLOT1_LANE_MIRROR + OWNER_SKY_LOOMI), expected_state)

        self.assertEqual(h.dmas, [(0x5400 + s * 0x80, gfx + s * 0x100, 0x0100) for s in range(8)])
        uploaded = b"".join(h.vram_slots[0x5400 + s * 0x80] for s in range(8))
        self.assertEqual(uploaded, (ROOT / loom4.OUT_4BPP).read_bytes())

        # Area mismatch during pending upload aborts cleanly
        h.put(WRAM_VRAM_STATE, 0x80)
        h.put(0x8A, 0x00)
        h.call_jsl(nmi, mf=True, xf=False, dbr=0x00)
        self.assertFalse(h.cpu.c)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x00)

    def test_defer_and_rearm_across_incremental_vram_upload_and_arbiter_stage(self) -> None:
        h = self._new()
        ensure = h.addr("SkyLoomi_EnsureVramLoaded")
        nmi = h.addr("SkyLoomi_NmiUpload")
        arb = h.addr("SkyLoomi_ArbiterStage")
        gfx = h.addr("SkyLoomi_GfxStart")

        h.put(0x10, 0x07)
        h.put(0x1B, 0x01)
        h.put16(0xA0, 0x00F7)
        h.put16(0x0ADC, 0xCAFE)
        h.call_jsl(ensure, mf=True, xf=True, dbr=0x32)
        # Simulate live state, then vanilla incremental reload starts ($0412=$05, $19=$01)
        h.put(WRAM_VRAM_STATE, 0x01)
        h.put(SLOT1_LANE_MIRROR + OWNER_SKY_LOOMI, 0x01)
        h.put(SLOT1_STAGE, 0x00)
        h.put(0x19, 0x01)
        h.put(0x7E0412, 0x05)

        h.call_jsl(ensure, mf=True, xf=True, dbr=0x32)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x80)
        self.assertEqual(h.get(SLOT1_STAGE), 0x80)

        h.call_jsl(nmi, mf=True, xf=False, dbr=0x00)
        self.assertFalse(h.cpu.c)
        self.assertEqual(h.dmas, [])

        # ArbiterStage also defers safely while $19 != 0 or 0 < $0412 < $10
        h.put(0x19, 0x00)
        h.call_jsl(arb, mf=True, xf=False, dbr=0x00)
        self.assertEqual(h.cpu.a & 0xFF, 0x80)
        self.assertEqual(h.dmas, [])

        # Once $0412 reaches $10, ArbiterStage streams cleanly
        h.put(0x7E0412, 0x10)
        for s in range(8):
            h.call_jsl(arb, mf=True, xf=False, dbr=0x00)
            expected = 0x01 if s == 7 else (0x80 | (s + 1))
            self.assertEqual(h.cpu.a & 0xFF, expected)
        self.assertEqual(h.dmas, [(0x5400 + s * 0x80, gfx + s * 0x100, 0x0100) for s in range(8)])

    def test_room_013f_4f_rescue_peak_streams_all_8_stages(self) -> None:
        h = self._new()
        ensure = h.addr("SkyLoomi_EnsureVramLoaded")
        nmi = h.addr("SkyLoomi_NmiUpload")
        gfx = h.addr("SkyLoomi_GfxStart")

        h.put(0x10, 0x07)
        h.put(0x1B, 0x01)
        h.put16(0xA0, 0x013F)
        h.put16(0x0ADC, 0xCAFE)
        h.call_jsl(ensure, mf=True, xf=True, dbr=0x32)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x80)
        self.assertEqual(h.get(WRAM_LAST_AREA), 0x3F)
        self.assertEqual(h.get(WRAM_LAST_IND), 0x81)

        for s in range(8):
            h.call_jsl(nmi, mf=True, xf=False, dbr=0x00)
            self.assertTrue(h.cpu.c, f"$013F NMI stage {s} aborted")
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x01)
        self.assertEqual(h.dmas, [(0x5400 + s * 0x80, gfx + s * 0x100, 0x0100) for s in range(8)])


if __name__ == "__main__":
    unittest.main()
