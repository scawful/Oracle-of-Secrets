#!/usr/bin/env python3
"""Compiled 65816 LakeSNES & structural tests for Light World Twinrova ($2E).

Verifies:
  1. Deterministic 512-byte 4BPP asset generation vs Sprites/NPCs/Data/glacia_lw_witches.4bpp.
  2. Clean Bank $32 / Bank $6D ($6DCB00+) footprint, %Set_Sprite_Properties ($2E) table entries,
     and non-collision with Sprite_Loomi ($2F), Tail Pond ($E6), and Twinrova ($CE).
  3. _Prep gates: D5 crystal suppression (Crystals & $04), GameState >= 2, LW-only (SavedWorld==0),
     outdoor-only (INDOORS==0), authorized areas ($06/$07), and non-repeating SRAM bits ($7EF483).
  4. Slot-2 2-stage NMI VRAM uploader ($5A00/$5B00, 256 B/f): NmiArbiter_TrySpend yield on full
     VBlank budget, clean DMA restoration ($4302=$0ADC), and abort on area/indoor switch.
  5. Full OW $06 Glacia Courtyard scene lifecycle (Day & Night, hidden off-box -> descent 48->4px ->
     dialogue $023B visible during module $0E/$02 -> fire/ice vanish flash -> twin PoofGarnish
     at Koume/Kotake coords -> GlaciaWitchesFlags=$01 -> lock release -> non-repeating _Prep).
  6. Full OW $07 Mountain ambush gating on !SideQuest_OldManMountain ($7EF3D7:$10), FollowerId==4,
     GoldstarOwned, or CourtyardDone, plus screen-seam interruption lock release without consuming flag.
  7. Live-build symbol/hook verification against Roms/oos168x.sfc when present.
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
from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))
import build_glacia_lw_witches_art as gfx_witches  # noqa: E402

SPR_Y, SPR_X, SPR_YH, SPR_XH = 0x0D00, 0x0D10, 0x0D20, 0x0D30
SPR_ACTION, SPR_MISCA, SPR_MISCB = 0x0D80, 0x0DA0, 0x0DB0
SPR_STATE, SPR_SUBTYPE = 0x0DD0, 0x0E30
SPR_MISCC, SPR_MISCD, SPR_MISCG = 0x0DE0, 0x0DF0, 0x0ED0
SPR_TIMERA = 0x0E00
CAM_X, CAM_Y = 0x00E2, 0x00E8
OAM, OAM_HI = 0x0800, 0x0A20

SRAM_CRYSTALS = 0x7EF37A
SRAM_GAMESTATE = 0x7EF3C5
SRAM_SAVEDWORLD = 0x7EF3CA
SRAM_FOLLOWER = 0x7EF3CC
SRAM_SIDEQUEST = 0x7EF3D7
SRAM_GOLDSTAR = 0x7EF3A9
SRAM_WITCH_FLAGS = 0x7EF483

WRAM_VRAM_STATE = 0x7F5ACC
WRAM_LAST_AREA = 0x7F5ACD
WRAM_LAST_IND = 0x7F5ACE
WRAM_FLASH_STEP = 0x7F5ACF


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

; Stub target for NMI budget arbiter (intercepted by LakeSnes Harness)
NmiArbiter_TrySpend = $68FE00

org $308000
incsrc "Core/sprite_new_table.asm"

namespace Oracle
  org $328000
  Bank32_TestBefore:
  incsrc "Sprites/NPCs/glacia_lw_witches.asm"
  Bank32_TestAfter:
  assert Bank32_TestAfter == Bank32_TestBefore, "glacia_lw_witches consumed Bank $32 cursor bytes"
namespace off
"""


def compile_standalone() -> tuple[bytes, dict[str, int]]:
    asar = find_asar()
    if not asar:
        raise AssertionError("z3asm/asar binary required")
    with tempfile.TemporaryDirectory(prefix="oos-glacia-witches-") as tmp:
        td = Path(tmp)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(HARNESS_ASM, encoding="utf-8")
        rom.write_bytes(bytearray(0x400000))  # 4 MB LoROM buffer for Bank $6D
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
        self.msgs: list[int] = []
        self.sfx3: list[int] = []
        self.sparkles: list[tuple[int, int]] = []
        self.poofs: list[tuple[int, int]] = []
        self.vblank_budget_full = False
        self.prep_oam_offscreen = False
        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents
        self._install_stubs()

    def sym(self, name: str) -> int:
        return self.labels.get(name) or self.labels[f"Oracle_{name}"]

    def addr(self, name: str) -> int:
        return self.sym(name)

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
                src = (self.io.get(0x4302, 0)
                       | (self.io.get(0x4303, 0) << 8)
                       | (self.io.get(0x4304, 0) << 16))
                sz = self.io.get(0x4305, 0) | (self.io.get(0x4306, 0) << 8)
                self.dmas.append((vm, src, sz))

    def get(self, addr: int) -> int:
        return self.read(addr)

    def get16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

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

    def set_link_pos(self, x: int, y: int) -> None:
        self.put16(0x22, x)
        self.put16(0x20, y)

    def oam_entry(self, idx: int) -> tuple[int, int, int, int, int]:
        base = OAM + idx * 4
        x_lo = self.get(base)
        y = self.get(base + 1)
        tile = self.get(base + 2)
        attr = self.get(base + 3)
        ext = self.get(OAM_HI + idx)
        x = x_lo - 256 if (ext & 1) else x_lo
        return x, y, tile, attr, ext

    def _install_stubs(self) -> None:
        def stub_tryspend(h: "Harness") -> None:
            h.cpu.c = h.vblank_budget_full

        def stub_prep_oam(h: "Harness") -> None:
            if h.prep_oam_offscreen:
                h.cpu.c = True
                return
            h.cpu.c = False
            h.put16(0x90, OAM)
            h.put16(0x92, OAM_HI)
            slot = h.cpu.x & 0xFF
            sx = (h.get(SPR_X + slot) | (h.get(SPR_XH + slot) << 8)) - h.get16(CAM_X)
            sy = (h.get(SPR_Y + slot) | (h.get(SPR_YH + slot) << 8)) - h.get16(CAM_Y)
            h.put16(0x00, sx & 0xFFFF)
            h.put16(0x02, sy & 0xFFFF)

        def stub_alloc_oam(h: "Harness") -> None:
            # Clear OAM slots 0..11 to sentinel hidden Y=$F0 so stale data cannot masquerade
            for i in range(12):
                h.put(OAM + i * 4 + 1, 0xF0)

        def stub_show_msg(h: "Harness") -> None:
            msg_id = (h.cpu.a & 0xFF) | ((h.cpu.y & 0xFF) << 8)
            h.msgs.append(msg_id)
            h.put(0x010C, h.get(0x10))
            h.put(0x10, 0x0E)
            h.put(0x11, 0x02)

        def stub_sparkle(h: "Harness") -> None:
            if (h.get(0x1A) & 0x03) == 0:
                slot = h.cpu.x & 0xFF
                sx = h.get(SPR_X + slot) | (h.get(SPR_XH + slot) << 8)
                sy = h.get(SPR_Y + slot) | (h.get(SPR_YH + slot) << 8)
                h.sparkles.append((sx, sy))

        def stub_poof(h: "Harness") -> None:
            slot = h.cpu.x & 0xFF
            sx = h.get(SPR_X + slot) | (h.get(SPR_XH + slot) << 8)
            sy = h.get(SPR_Y + slot) | (h.get(SPR_YH + slot) << 8)
            h.poofs.append((sx, sy))

        def stub_sfx3(h: "Harness") -> None:
            h.sfx3.append(h.cpu.a & 0xFF)

        for sym_name, fn in (
            ("NmiArbiter_TrySpend", stub_tryspend),
            ("Sprite_PrepOamCoord", stub_prep_oam),
            ("Sprite_OAM_AllocateDeferToPlayer", stub_alloc_oam),
            ("Sprite_ShowMessageUnconditional", stub_show_msg),
            ("Sprite_SpawnSparkleGarnish", stub_sparkle),
            ("Sprite_SpawnPoofGarnish", stub_poof),
            ("Sound_SetSfx3PanLong", stub_sfx3),
        ):
            self.stubs[self.addr(sym_name) & 0x7FFFFF] = fn

    def call_jsl(self, target: int, *, a: int = 0, x: int = 0, y: int = 0,
                 mf: bool = True, xf: bool = True, dbr: int = 0, max_ops: int = 80000) -> None:
        c = self.cpu
        c.e = False
        c.mf, c.xf = mf, xf
        c.a, c.x, c.y = a, x, y
        c.db, c.dp = dbr, 0
        c.sp = 0x1FF0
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


class TestGlaciaLwTwinrovaCompiled(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom, cls.labels = compile_standalone()
        cls.lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu, optional=False)

    def _new_harness(self) -> Harness:
        return Harness(self.lib, self.rom, self.labels)

    def _setup_ow(self, h: Harness, area: int, *, x: int, y: int, cam_x: int, cam_y: int) -> None:
        h.put(0x10, 0x09)
        h.put(0x11, 0x00)
        h.put(0x1B, 0x00)
        h.put(0x8A, area)
        h.put(SRAM_SAVEDWORLD, 0x00)
        h.put(SRAM_GAMESTATE, 0x02)
        h.put(SRAM_CRYSTALS, 0x00)
        h.put(SRAM_WITCH_FLAGS, 0x00)
        h.put(SPR_STATE, 0x09)
        h.set_spr_pos(x, y, slot=0)
        h.put16(CAM_X, cam_x)
        h.put16(CAM_Y, cam_y)
        h.put16(0x0ADC, 0xBEEF)

    def _stream_vram(self, h: Harness) -> None:
        nmi = h.addr("GlaciaWitches_NmiUpload")
        for _ in range(4):
            if h.get(WRAM_VRAM_STATE) == 0x01:
                break
            h.call_jsl(nmi, mf=True, xf=False, dbr=0x00)

    def test_art_4bpp_parity_and_vectors(self) -> None:
        asset = (ROOT / "Sprites" / "NPCs" / "Data" / "glacia_lw_witches.4bpp").read_bytes()
        self.assertEqual(len(asset), 512)
        if gfx_witches.DEFAULT_SRC.exists():
            self.assertEqual(asset, gfx_witches.build_blocks_from_png(gfx_witches.DEFAULT_SRC))
        gfx_addr = self.labels.get("GlaciaWitches_GfxStart") or self.labels["Oracle_GlaciaWitches_GfxStart"]
        bank_addr = self.labels.get("GlaciaWitches_Bank6DStart") or self.labels["Oracle_GlaciaWitches_Bank6DStart"]
        prep_sym = self.labels.get("Sprite_GlaciaWitches_Prep") or self.labels["Oracle_Sprite_GlaciaWitches_Prep"]
        long_sym = self.labels.get("Sprite_GlaciaWitches_Long") or self.labels["Oracle_Sprite_GlaciaWitches_Long"]
        gfx_pc = lorom_pc(gfx_addr)
        self.assertEqual(self.rom[gfx_pc:gfx_pc + 512], asset)
        self.assertGreaterEqual(bank_addr, 0x6DCB00)

        # Verify %Set_Sprite_Properties ($2E) table entries
        sid = 0x2E
        self.assertEqual(self.rom[lorom_pc(0x0DB080 + sid)], 0x80 | 12)  # !Harmless=1, !NbrTiles=12
        prep_ptr = int.from_bytes(self.rom[lorom_pc(self.labels["NewSprPrepRoutinesLong"] + sid * 3):][:3], "little")
        long_ptr = int.from_bytes(self.rom[lorom_pc(self.labels["NewSprRoutinesLong"] + sid * 3):][:3], "little")
        self.assertEqual(prep_ptr, prep_sym)
        self.assertEqual(long_ptr, long_sym)

    def _sym(self, name: str) -> int:
        return self.labels.get(name) or self.labels[f"Oracle_{name}"]

    def test_prep_gating_and_d5_suppression(self) -> None:
        prep = self._sym("Sprite_GlaciaWitches_Prep")

        # 1. OW $06 pre-D5 eligible -> active, subtype 0, arms Slot-2 VRAM ($80)
        h = self._new_harness()
        self._setup_ow(h, 0x06, x=0x0CA0, y=0x0110, cam_x=0x0C00, cam_y=0x0050)
        h.call_jsl(prep, x=0, dbr=0x06)
        self.assertEqual(h.get(SPR_STATE), 0x09)
        self.assertEqual(h.get(SPR_SUBTYPE), 0x00)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x80)
        self.assertEqual(h.get(WRAM_LAST_AREA), 0x06)

        # 2. D5 Crystal ($04) cleared -> immediate despawn, 0 VRAM arm
        h = self._new_harness()
        self._setup_ow(h, 0x06, x=0x0CA0, y=0x0110, cam_x=0x0C00, cam_y=0x0050)
        h.put(SRAM_CRYSTALS, 0x04)
        h.call_jsl(prep, x=0, dbr=0x06)
        self.assertEqual(h.get(SPR_STATE), 0x00)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x00)

        # 3. Completed SRAM bit -> despawns
        h = self._new_harness()
        self._setup_ow(h, 0x06, x=0x0CA0, y=0x0110, cam_x=0x0C00, cam_y=0x0050)
        h.put(SRAM_WITCH_FLAGS, 0x01)
        h.call_jsl(prep, x=0, dbr=0x06)
        self.assertEqual(h.get(SPR_STATE), 0x00)

        # 4. Eon Abyss / Indoors / Pre-GameState2 / Tail Pond $E6 / OW $05 rejected
        for kwargs in (
            {"area": 0x06, "world": 0x40},
            {"area": 0x06, "ind": 0x01},
            {"area": 0x06, "gs": 0x01},
            {"area": 0xE6},
            {"area": 0x05},
        ):
            h = self._new_harness()
            self._setup_ow(h, kwargs["area"], x=0x0CA0, y=0x0110, cam_x=0x0C00, cam_y=0x0050)
            if "world" in kwargs:
                h.put(SRAM_SAVEDWORLD, kwargs["world"])
            if "ind" in kwargs:
                h.put(0x1B, kwargs["ind"])
            if "gs" in kwargs:
                h.put(SRAM_GAMESTATE, kwargs["gs"])
            h.call_jsl(prep, x=0, dbr=0x06)
            self.assertEqual(h.get(SPR_STATE), 0x00, f"failed gate for {kwargs}")

    def test_nmi_slot2_streaming_and_vblank_budget_yield(self) -> None:
        h = self._new_harness()
        self._setup_ow(h, 0x06, x=0x0CA0, y=0x0110, cam_x=0x0C00, cam_y=0x0050)
        h.call_jsl(self._sym("Sprite_GlaciaWitches_Prep"), x=0, dbr=0x06)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x80)

        nmi = self._sym("GlaciaWitches_NmiUpload")
        # Budget exhausted -> yield cleanly (CLC, state stays $80, 0 DMAs)
        h.vblank_budget_full = True
        h.call_jsl(nmi, mf=True, xf=False, dbr=0x00)
        self.assertFalse(h.cpu.c)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x80)
        self.assertEqual(h.dmas, [])

        # Uncrowded -> Stage 1 ($5A00, 256 B) then Stage 2 ($5B00, 256 B) -> $01 live
        h.vblank_budget_full = False
        h.call_jsl(nmi, mf=True, xf=False, dbr=0x00)
        self.assertTrue(h.cpu.c)
        self.assertTrue(h.cpu.mf)
        self.assertFalse(h.cpu.xf)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x81)
        self.assertEqual(h.io.get(0x4302), 0xEF)  # $0ADC low byte restored
        self.assertEqual(h.io.get(0x4303), 0xBE)  # $0ADC high byte restored

        h.call_jsl(nmi, mf=True, xf=False, dbr=0x00)
        self.assertTrue(h.cpu.c)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x01)
        gfx = self._sym("GlaciaWitches_GfxStart")
        self.assertEqual(
            h.dmas,
            [
                (0x5A00, gfx, 0x0100),
                (0x5B00, gfx + 0x0100, 0x0100),
            ],
        )

        # Area switch during pending upload aborts cleanly
        h.put(WRAM_VRAM_STATE, 0x80)
        h.put(0x8A, 0x00)
        h.call_jsl(nmi, mf=True, xf=False, dbr=0x00)
        self.assertFalse(h.cpu.c)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x00)

    def test_courtyard_full_lifecycle_day_and_night(self) -> None:
        prep = self._sym("Sprite_GlaciaWitches_Prep")
        main = self._sym("Sprite_GlaciaWitches_Long")

        for label, hour in (("day", 0x0C), ("night", 0x14)):
            h = self._new_harness()
            self._setup_ow(h, 0x06, x=0x0CA0, y=0x0110, cam_x=0x0C00, cam_y=0x0050)
            hours_addr = self.labels.get("TimeState.Hours") or self.labels.get("TimeState_Hours") or 0x7E0301
            h.put(hours_addr, hour)
            h.call_jsl(prep, x=0, dbr=0x06)
            self._stream_vram(h)
            self.assertEqual(h.get(WRAM_VRAM_STATE), 0x01)

            # Link outside trigger box -> silent, 0 OAM, 0 locks
            h.set_link_pos(0x0C40, 0x0110)
            h.put(0x0801, 0xF0)
            h.call_jsl(main, x=0, dbr=0x06)
            self.assertEqual(h.get(SPR_ACTION), 0x00)
            self.assertEqual(h.get(0x02E4), 0x00)
            self.assertEqual(h.get(0x0801), 0xF0)

            # Link steps inside courtyard box -> locks + Action 1 Descent
            h.set_link_pos(0x0CA0, 0x0118)
            h.put(0x1A, 0x00)
            h.call_jsl(main, x=0, dbr=0x06)
            self.assertEqual(h.get(SPR_ACTION), 0x01, label)
            self.assertEqual(h.get(0x02E4), 0x01)
            self.assertEqual(h.get(0x037B), 0x01)
            self.assertEqual(h.get(0x0FFC), 0x01)
            self.assertEqual(h.get(SPR_MISCG), 0x01)
            self.assertEqual(h.get(0x2F), 0x00)
            self.assertEqual(h.sfx3, [0x28])

            # Step through descent (36f) + hover beat (12f) -> dialogue triggers
            for f in range(52):
                h.put(0x1A, f & 0xFF)
                h.call_jsl(main, x=0, dbr=0x06)
                if h.msgs:
                    break
            self.assertEqual(h.msgs, [0x023B])
            self.assertEqual(h.sfx3, [0x28, 0x36])
            self.assertEqual(h.get(SPR_ACTION), 0x03)
            self.assertGreater(len(h.sparkles), 0)
            # Controller coordinates must stay preserved after garnish FX calls
            self.assertEqual(h.get(SPR_X) | (h.get(SPR_XH) << 8), 0x0CA0)
            self.assertEqual(h.get(SPR_Y) | (h.get(SPR_YH) << 8), 0x0110)

            # While textbox modal ($10=$0E, $11=$02) is active: witches STILL draw 10 OAM slots
            # symmetrically around (8,18) [sx=136] and (13,18) [sx=216]!
            h.call_jsl(main, x=0, dbr=0x06)
            self.assertEqual(h.get(SPR_STATE), 0x09)
            self.assertEqual(h.get(0x02E4), 0x01)
            oam = [h.oam_entry(i) for i in range(10)]
            for i in range(10):
                self.assertLess(oam[i][1], 0xE0, f"slot {i} hidden unexpectedly: {oam[i]}")
            # Verify Koume SP3 ($27) tiles $A0,$A2,$A4,$A6 and Kotake SP4 ($29) tiles $A0,$A2,$A4,$A6
            self.assertEqual([oam[i][2] for i in range(4)], [0xA0, 0xA2, 0xA4, 0xA6])
            self.assertEqual([oam[i][3] for i in range(4)], [0x27, 0x27, 0x27, 0x27])
            self.assertEqual([oam[i][2] for i in range(4, 8)], [0xA0, 0xA2, 0xA4, 0xA6])
            self.assertEqual([oam[i][3] for i in range(4, 8)], [0x29, 0x29, 0x29, 0x29])
            self.assertEqual(oam[8][2], 0x6C)  # Kotake ground shadow
            self.assertEqual(oam[9][2], 0x6C)  # Koume ground shadow

            # Dismiss textbox -> resume OW ($10=$09, $11=$00) -> 24f fire/ice flash -> dual poofs
            h.put(0x10, 0x09)
            h.put(0x11, 0x00)
            seen_flash_attrs = set()
            for f in range(30):
                h.put(0x1A, f & 0xFF)
                h.call_jsl(main, x=0, dbr=0x06)
                if h.get(SPR_STATE) == 0x00:
                    break
                seen_flash_attrs.add(h.oam_entry(0)[3])
                seen_flash_attrs.add(h.oam_entry(4)[3])

            self.assertIn(0x23, seen_flash_attrs)
            self.assertIn(0x25, seen_flash_attrs)
            self.assertEqual(len(h.poofs), 2)
            # Koume (8,18) center=$0C88, Kotake (13,18) center=$0CD8
            self.assertEqual(h.poofs[0][0], 0x0C88)
            self.assertEqual(h.poofs[1][0], 0x0CD8)
            self.assertEqual(h.get(SRAM_WITCH_FLAGS), 0x01)
            self.assertEqual(h.get(0x02E4), 0x00)
            self.assertEqual(h.get(0x037B), 0x00)
            self.assertEqual(h.get(0x0FFC), 0x00)
            self.assertEqual(h.get(SPR_STATE), 0x00)

            # Re-prep must stay suppressed
            h.put(SPR_STATE, 0x09)
            h.call_jsl(prep, x=0, dbr=0x06)
            self.assertEqual(h.get(SPR_STATE), 0x00)

    def test_mountain_ow07_story_hooks_and_seam_interruption_safety(self) -> None:
        prep = self._sym("Sprite_GlaciaWitches_Prep")
        main = self._sym("Sprite_GlaciaWitches_Long")

        # Without Old Man / Goldstar / Courtyard flags, OW $07 stays dormant even inside box
        h = self._new_harness()
        self._setup_ow(h, 0x07, x=0x0F80, y=0x0150, cam_x=0x0E80, cam_y=0x00C0)
        h.call_jsl(prep, x=0, dbr=0x06)
        self.assertEqual(h.get(SPR_STATE), 0x09)
        self.assertEqual(h.get(SPR_SUBTYPE), 0x01)
        self.assertEqual(h.get(WRAM_VRAM_STATE), 0x00)
        h.set_link_pos(0x0F80, 0x0150)
        h.call_jsl(main, x=0, dbr=0x06)
        self.assertEqual(h.get(SPR_ACTION), 0x00)
        self.assertEqual(h.get(0x02E4), 0x00)

        # Each story hook enables Encounter 2 cleanly
        for name, addr, val in (
            ("SideQuest_OldManMountain", SRAM_SIDEQUEST, 0x10),
            ("Follower_OldMan", SRAM_FOLLOWER, 0x04),
            ("GoldstarOwned", SRAM_GOLDSTAR, 0x01),
            ("CourtyardDone", SRAM_WITCH_FLAGS, 0x01),
        ):
            h = self._new_harness()
            self._setup_ow(h, 0x07, x=0x0F80, y=0x0150, cam_x=0x0E80, cam_y=0x00C0)
            h.put(addr, val)
            h.call_jsl(prep, x=0, dbr=0x06)
            self._stream_vram(h)
            h.set_link_pos(0x0F80, 0x0150)
            h.call_jsl(main, x=0, dbr=0x06)
            self.assertEqual(h.get(SPR_ACTION), 0x01, name)

        # Run one OW $07 trigger to completion -> sets bit 1 ($02) without clearing CourtyardDone
        h = self._new_harness()
        self._setup_ow(h, 0x07, x=0x0F80, y=0x0150, cam_x=0x0E80, cam_y=0x00C0)
        h.put(SRAM_SIDEQUEST, 0x10)
        h.put(SRAM_WITCH_FLAGS, 0x01)
        h.call_jsl(prep, x=0, dbr=0x06)
        self._stream_vram(h)
        h.set_link_pos(0x0F80, 0x0150)
        for f in range(55):
            h.put(0x1A, f & 0xFF)
            h.call_jsl(main, x=0, dbr=0x06)
            if h.msgs:
                break
        self.assertEqual(h.msgs, [0x023C])
        h.put(0x10, 0x09)
        h.put(0x11, 0x00)
        for f in range(30):
            h.put(0x1A, f & 0xFF)
            h.call_jsl(main, x=0, dbr=0x06)
            if h.get(SPR_STATE) == 0x00:
                break
        self.assertEqual(h.get(SRAM_WITCH_FLAGS), 0x03)
        self.assertEqual(h.poofs[0][0], 0x0F68)  # (22,21) center
        self.assertEqual(h.poofs[1][0], 0x0FA8)  # (26,21) center

        # Screen-seam interruption during Action 1 releases locks & does NOT latch done bit
        h = self._new_harness()
        self._setup_ow(h, 0x06, x=0x0CA0, y=0x0110, cam_x=0x0C00, cam_y=0x0050)
        h.call_jsl(prep, x=0, dbr=0x06)
        self._stream_vram(h)
        h.set_link_pos(0x0CA0, 0x0118)
        h.call_jsl(main, x=0, dbr=0x06)
        self.assertEqual(h.get(0x02E4), 0x01)
        h.put(0x11, 0x01)  # simulate Overworld seam scroll interruption
        h.call_jsl(main, x=0, dbr=0x06)
        self.assertEqual(h.get(0x02E4), 0x00)
        self.assertEqual(h.get(0x037B), 0x00)
        self.assertEqual(h.get(0x0FFC), 0x00)
        self.assertEqual(h.get(SPR_ACTION), 0x00)
        self.assertEqual(h.get(SRAM_WITCH_FLAGS), 0x00)

        # Foreign lock safety: never clobber another scene's $02E4 if SprMiscG == 0
        h = self._new_harness()
        self._setup_ow(h, 0x06, x=0x0CA0, y=0x0110, cam_x=0x0C00, cam_y=0x0050)
        h.put(0x02E4, 0x01)
        h.put(SRAM_CRYSTALS, 0x04)
        h.call_jsl(main, x=0, dbr=0x06)
        self.assertEqual(h.get(SPR_STATE), 0x00)
        self.assertEqual(h.get(0x02E4), 0x01)

    def test_staging_script_guards_and_legacy_cycle(self) -> None:
        sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))
        import stage_lw_twinrova_encounters as stage  # noqa: E402

        self.assertIsNotNone(stage.is_protected_write_target(Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc")))
        self.assertIsNotNone(stage.is_protected_write_target(ROOT / "Roms" / "oos168x.sfc"))
        self.assertIsNotNone(stage.is_protected_write_target(stage.LIVE_YAZE_DIR / "oos168.sfc"))
        self.assertIsNone(stage.is_protected_write_target(Path("/tmp/disposable_lw_twinrova.sfc")))

        # Build a tiny 2MB synthetic legacy ROM (no OOSOW192 header) and verify stage -> idempotent -> revert
        rom = bytearray(b"\xFF" * 0x200000)
        # Assign unique Bank $09 pointers ($09:C800 + idx*2) outside target slack
        base_pc = 0x048000 + (0xC800 - 0x8000)
        cursor = base_pc
        for phase in (0, 1, 2):
            tbl = stage.OW_SPR_PTRS_EXPANDED[phase]
            for map_id in range(0xA0):
                ptr16 = stage.pc_to_snes16_bank09(cursor)
                rom[tbl + map_id * 2 : tbl + map_id * 2 + 2] = ptr16.to_bytes(2, "little")
                if map_id == 0x06 and phase == 1:
                    entries = b"\x18\x0E\xD0\xFF"
                elif map_id == 0x07 and phase == 1:
                    entries = b"\x18\x0F\xCD\xFF"
                else:
                    entries = b"\xFF"
                rom[cursor : cursor + len(entries)] = entries
                cursor += len(entries)
        self.assertLess(cursor, stage.SLACK_MIN_PC)
        self.assertFalse(stage.is_native_overworld_rom(rom))

        res1 = stage.apply_placements(rom, revert=False)
        self.assertEqual(res1["backend"], "legacy_bank09")
        self.assertTrue(all(a["status"] == "staged" for a in res1["actions"]))
        snap = bytes(rom)

        res2 = stage.apply_placements(rom, revert=False)
        self.assertTrue(all(a["status"] == "already_staged" for a in res2["actions"]))
        self.assertEqual(bytes(rom), snap)

        res3 = stage.apply_placements(rom, revert=True)
        self.assertTrue(all(a["status"] == "reverted" for a in res3["actions"]))
        for map_id, ph in ((0x06, 1), (0x06, 2), (0x07, 1), (0x07, 2)):
            _, list_pc = stage.decode_ow_sprite_ptr(rom, map_id, ph)
            entries = stage.read_ow_sprite_entries(rom, list_pc)
            self.assertFalse(any(sid == 0x2E for _, _, sid in entries))

    def test_full_build_hooks_if_present(self) -> None:
        sym_path = ROOT / "Roms" / "oos168x.sym"
        rom_path = ROOT / "Roms" / "oos168x.sfc"
        if not (sym_path.exists() and rom_path.exists()):
            return
        syms = parse_sym(sym_path)
        for key in (
            "Oracle_GlaciaWitches_NmiUpload",
            "Oracle_GlaciaWitches_VramState",
            "Oracle_Sprite_GlaciaWitches_Prep",
            "Oracle_Sprite_GlaciaWitches_Long",
        ):
            self.assertIn(key, syms)


if __name__ == "__main__":
    unittest.main()
