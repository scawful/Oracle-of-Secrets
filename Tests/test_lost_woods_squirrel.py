#!/usr/bin/env python3
"""Compiled 65816 LakeSNES verification for Lost Woods Squirrel ($5A on OW $29)."""
from __future__ import annotations

import ctypes as C
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))

from _lakesnes_cache import load_lakesnes_lib
from d4_compiled_fight_check import Cpu

OAM = 0x0800
OAM_HI = 0x0A00
UPINCSTEP = 0x0412
LASTSPRSET0 = 0x7EC2FC
PAL_SPRA = 0x7EC600
GAMEMODE = 0x10
SUBMODE = 0x11
INIDISPQ = 0x13
UPDPALFLAG = 0x15
INDOORS = 0x1B
LINK_Y = 0x20
LINK_X = 0x22
OWSCR = 0x8A
CAM_Y = 0xE8
CAM_X = 0xE2

SPR_Y = 0x0D00
SPR_X = 0x0D10
SPR_YH = 0x0D20
SPR_XH = 0x0D30
SPR_YVEL = 0x0D40
SPR_XVEL = 0x0D50
SPR_MISCA = 0x0DA0
SPR_STATE = 0x0DD0
SPR_MISCC = 0x0DE0
SPR_TIMERA = 0x0DF0
SPR_TIMERB = 0x0E00
SPR_OAMHARM = 0x0E40
SPR_PROPS = 0x0E60
SPR_MISCD = 0x0E90
SPR_OAMPROP = 0x0F50
SPR_F60 = 0x0F60
SPR_HEIGHT = 0x0F70
SPR_CAA = 0x0CAA


def lorom_pc(addr: int) -> int:
    return ((addr & 0x7F0000) >> 1) | (addr & 0x7FFF)


def parse_sym(path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    section = ""
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            continue
        if section != "labels" or " " not in line:
            continue
        loc, name = line.split(" ", 1)
        if ":" in loc and not name.startswith((".", "+", "-")):
            bk, off = loc.split(":", 1)
            labels[name.strip()] = (int(bk, 16) << 16) | int(off, 16)
    return labels


HARNESS_ASM = """lorom
!LOG_SPRITES = 0
incsrc "Util/macros.asm"
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"
!DISABLE_ITEMS = 0
!SPECIAL_OVERWORLD_NATIVE = 0
incsrc "Core/sram.asm"
incsrc "Core/structs.asm"
incsrc "Core/symbols.asm"

INDOORS     = $1B
OWSCR       = $8A
UPINCSTEP   = $0412
LASTSPRSET0 = $7EC2FC
PAL_SPRA    = $7EC600

Sprite_CheckActive = $30FE00
LoadDayNightPaletteEffect = $1BE800
GlaciaWitches_Bank6DEnd = $6DD800

incsrc "Sprites/NPCs/lost_woods_squirrel.asm"
"""


def build_rom() -> tuple[bytes, dict[str, int]]:
    asar = shutil.which("asar")
    if not asar:
        raise AssertionError("asar binary required")
    with tempfile.TemporaryDirectory(prefix="oos-lw-squirrel-") as tmp:
        td = Path(tmp)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(HARNESS_ASM, encoding="utf-8")
        buf = bytearray(0x400000)
        buf[lorom_pc(0x00E33A)] = 0x6B  # Bank $00 RTL trampoline
        buf[lorom_pc(0x068ED2):lorom_pc(0x068ED7)] = bytes.fromhex("20D1EAA910")
        buf[lorom_pc(0x059468):lorom_pc(0x05946D)] = bytes.fromhex("BD000ED041")
        rom.write_bytes(buf)
        res = subprocess.run(
            [asar, "--no-title-check", "-I" + str(ROOT), "--symbols=wla",
             f"--symbols-path={sym}", str(src), str(rom)],
            cwd=str(ROOT), capture_output=True, text=True, errors="replace",
        )
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        return rom.read_bytes(), parse_sym(sym)


class Harness:
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.stubs: dict[int, str] = {}
        self.rts_stubs: set[int] = set()
        self.handlers: dict[str, object] = {}
        self.stops: set[int] = set()
        self.link_to_right = True
        self.talk_accept = False
        self.check_active = True
        self.night_shift = False
        self.msg_log: list[int] = []
        self.sfx3_log: list[int] = []
        self.shadow_calls: list[int] = []
        self.barrier_calls: list[int] = []
        self.decomp_calls: list[tuple[int, int]] = []
        self.conv_calls: list[tuple[int, int, int, int, int, int]] = []
        self.inc_uploads: list[int] = []
        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents
        self._install_stubs()

    def addr(self, name: str) -> int:
        return self.labels[name]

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
        if addr in self.stubs:
            return 0x60 if addr in self.rts_stubs else 0x6B
        off = self.ram_offset(addr)
        if off is not None:
            return self.ram[off]
        if addr & 0x8000:
            pc = lorom_pc(addr)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def write(self, addr: int, val: int) -> None:
        off = self.ram_offset(addr)
        if off is not None:
            self.ram[off] = val & 0xFF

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

    def _add_stub(self, addr: int, name: str, handler, *, rts: bool = False) -> None:
        self.stubs[addr] = name
        self.handlers[name] = handler
        if rts:
            self.rts_stubs.add(addr)

    def _install_stubs(self) -> None:
        self._add_stub(self.addr("Sprite_IsToRightOfPlayer"), "IsRight",
                       lambda h: setattr(h.cpu, "y", 0 if h.link_to_right else 1))
        self._add_stub(self.addr("Sprite_CheckActive"), "CheckActive",
                       lambda h: setattr(h.cpu, "c", h.check_active))

        def prep_oam(h: "Harness") -> None:
            h.cpu.c = False
            slot = h.cpu.x & 0xFF
            sx = (h.get(SPR_X + slot) | (h.get(SPR_XH + slot) << 8)) - h.get16(CAM_X)
            sy = (h.get(SPR_Y + slot) | (h.get(SPR_YH + slot) << 8)) - h.get16(CAM_Y)
            h.put16(0x00, sx & 0xFFFF)
            h.put16(0x02, sy & 0xFFFF)
            h.put(0x05, h.get(SPR_OAMPROP + slot))

        def alloc_oam(h: "Harness") -> None:
            h.put16(0x90, OAM)
            h.put16(0x92, OAM_HI)

        def draw_shadow(h: "Harness") -> None:
            h.shadow_calls.append(h.get(0x05))

        def barrier(h: "Harness") -> None:
            h.barrier_calls.append(h.get(SPR_F60 + (h.cpu.x & 0xFF)))

        def solicit(h: "Harness") -> None:
            msg_id = (h.cpu.a & 0xFF) | ((h.cpu.y & 0xFF) << 8)
            if h.talk_accept:
                h.msg_log.append(msg_id)
                h.cpu.c = True
            else:
                h.cpu.c = False

        def sfx3(h: "Harness") -> None:
            h.sfx3_log.append(h.cpu.a & 0xFF)

        def daynight(h: "Harness") -> None:
            raw = h.cpu.a & 0xFFFF
            cgram_off = h.cpu.x & 0xFFFF
            tinted = (raw >> 1) & 0x3DEF if h.night_shift else raw
            h.put16(0x7EC300 + cgram_off, tinted)
            h.cpu.a = tinted

        def inc_vram(h: "Harness") -> None:
            step = h.get(UPINCSTEP)
            h.cpu.x = step  # real $00DEFF executes LDX.w $0412, clobbering X
            if step < 0x10:
                h.put(0x19, 0x50 + step)
                h.put(UPINCSTEP, step + 1)
                h.inc_uploads.append(step)

        self._add_stub(self.addr("Sprite_PrepOamCoord"), "PrepOam", prep_oam)
        self._add_stub(self.addr("Sprite_OAM_AllocateDeferToPlayer"), "AllocOam", alloc_oam)
        self._add_stub(self.addr("Sprite_DrawShadow"), "DrawShadow", draw_shadow)
        self._add_stub(self.addr("Sprite_PlayerCantPassThrough"), "Barrier", barrier)
        self._add_stub(self.addr("Sprite_ShowSolicitedMessageIfPlayerFacing"), "SolicitMsg", solicit)
        self._add_stub(self.addr("Sound_SetSfx3PanLong"), "Sfx3", sfx3)
        self._add_stub(self.addr("LoadDayNightPaletteEffect"), "DayNight", daynight)
        self._add_stub(0x00E772, "Decomp",
                       lambda h: (
                           h.decomp_calls.append((h.cpu.y & 0xFF, h.cpu.db)),
                           setattr(h, "last_decomp_dest", (h.get(0x00), h.get(0x01), h.get(0x02))),
                       ), rts=True)
        self._add_stub(0x00DFB8, "Conv3To4",
                       lambda h: h.conv_calls.append((
                           h.cpu.a & 0xFFFF, h.cpu.x & 0xFFFF, h.cpu.y & 0xFFFF,
                           h.get(0x02), h.get(0x05), h.cpu.db)), rts=True)
        self._add_stub(0x00DEFF, "IncVram", inc_vram)

    def run_from(self, entry: int, stop_addrs: set[int], *,
                 a: int = 0, x: int = 0, y: int = 0, dbr: int = 0, max_ops: int = 20000) -> int:
        c = self.cpu
        c.e = False
        c.mf, c.xf = True, True
        c.a, c.x, c.y = a, x, y
        c.db, c.dp = dbr, 0
        c.sp = 0x1FF0
        c.k = (entry >> 16) & 0xFF
        c.pc = entry & 0xFFFF
        for _ in range(max_ops):
            pc24 = (c.k << 16) | c.pc
            if pc24 in stop_addrs:
                return pc24
            if pc24 in self.stubs:
                self.handlers[self.stubs[pc24]](self)
                self.lib.cpu_runOpcode(self.p)
                continue
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"run_from(${entry:06X}) exceeded {max_ops} ops at ${c.k:02X}:{c.pc:04X}")


class TestLostWoodsSquirrel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rom, cls.labels = build_rom()
        cls.lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu, optional=True)
        if cls.lib is None:
            raise unittest.SkipTest("LakeSnes library not found")

    def make(self, slot: int = 5) -> Harness:
        h = Harness(self.lib, self.rom, self.labels)
        h.put(GAMEMODE, 0x09)
        h.put(INIDISPQ, 0x0F)
        h.put(UPINCSTEP, 0x10)
        h.put(LASTSPRSET0, 0x41)
        h.put16(CAM_X, 0x0100)
        h.put16(CAM_Y, 0x0A00)
        h.set_spr_pos(0x0180, 0x0A60, slot)
        h.put16(LINK_X, 0x01C0)  # Far away (> 48px) initially, to the right
        h.put16(LINK_Y, 0x0A60)
        h.put(SPR_STATE + slot, 0x09)
        return h

    def test_01_vanilla_passthrough_outside_area_29(self):
        for indoors, owscr in [(0, 0x2A), (1, 0x29), (0, 0xA5)]:
            h = self.make(5)
            h.put(INDOORS, indoors)
            h.put(OWSCR, owscr)
            stop = h.run_from(0x068ED2, {0x068ED7, 0x068EEF}, x=5, dbr=0x06)
            self.assertEqual(stop, 0x068ED7)
            self.assertEqual(h.cpu.a & 0xFF, 0x10)
            self.assertEqual(h.get(SPR_F60 + 5), 0x00)

            h.put(SPR_TIMERB + 5, 0)
            stop_m = h.run_from(0x059468, {0x05946D, 0x0594AE}, x=5, dbr=0x05)
            self.assertEqual(stop_m, 0x05946D)

            h.put(SPR_TIMERB + 5, 3)
            stop_m2 = h.run_from(0x059468, {0x05946D, 0x0594AE}, x=5, dbr=0x05)
            self.assertEqual(stop_m2, 0x0594AE)
            self.assertEqual(len(h.decomp_calls), 0)

    def test_02_prep_slot0_gfx_stop_at_4_and_daynight_palette(self):
        s = 5
        h = self.make(s)
        h.put(INDOORS, 0)
        h.put(OWSCR, 0x29)
        h.link_to_right = True
        stop = h.run_from(0x068ED2, {0x068ED7, 0x068EEF}, x=s, dbr=0x06)
        self.assertEqual(stop, 0x068EEF)
        self.assertEqual(h.get(SPR_OAMHARM + s), 0x81)
        self.assertEqual(h.get(SPR_PROPS + s), 0x40)
        self.assertEqual(h.get(SPR_OAMPROP + s), 0x61)
        self.assertEqual(h.get(SPR_F60 + s) & 0x1F, 0x0A)

        # Frame 1: decompresses 0x42, expands $7E7800 -> $7F0000, steps chunk 0 ($50), hides OAM until done
        stop_m = h.run_from(0x059468, {0x0594AE}, x=s, dbr=0x05)
        self.assertEqual(stop_m, 0x0594AE)
        self.assertEqual(h.decomp_calls, [(0x42, 0x00)])
        self.assertEqual(h.conv_calls, [(0x7800, 0x0000, 0x0040, 0x7E, 0x7E, 0x00)])
        self.assertEqual(h.inc_uploads, [0])
        self.assertEqual(h.get(LASTSPRSET0), 0x42)
        self.assertEqual(h.get(UPINCSTEP), 1)
        self.assertEqual(len(h.shadow_calls), 0)
        self.assertEqual(h.get16(PAL_SPRA + 2), 0x7FFF)
        self.assertEqual(h.get16(PAL_SPRA + 14), 0x1199)
        self.assertGreater(h.get(UPDPALFLAG), 0)

        # Complete chunks 1..3 simulating NMI clearing $19 each frame -> snaps $0412 from 4 -> $10
        for expected_step in (1, 2, 3):
            h.put(0x19, 0)
            h.run_from(0x059468, {0x0594AE}, x=s, dbr=0x05)
            if expected_step < 3:
                self.assertEqual(h.get(UPINCSTEP), expected_step + 1)
                self.assertEqual(len(h.shadow_calls), 0)
        self.assertEqual(h.inc_uploads, [0, 1, 2, 3])
        self.assertEqual(h.get(UPINCSTEP), 0x10)

        # Next frame ($19 cleared by NMI): draws tile $05, attr $61 (H-flip facing right) + shadow
        h.put(0x19, 0)
        h.run_from(0x059468, {0x0594AE}, x=s, dbr=0x05)
        self.assertEqual(h.ram[OAM + 2], 0x05)
        self.assertEqual(h.ram[OAM + 3], 0x61)
        self.assertEqual(h.ram[OAM_HI] & 0x03, 0x02)
        self.assertEqual(len(h.shadow_calls), 1)
        self.assertEqual(h.shadow_calls[0] & 0x30, 0x20)

        # Verify UPINCSTEP in Slots 1..3 range (e.g. 0x07) with LASTSPRSET0==0x42 is NOT clobbered to 0x10
        h.put(UPINCSTEP, 0x07)
        h.put(0x19, 0)
        h.run_from(0x059468, {0x0594AE}, x=s, dbr=0x05)
        self.assertEqual(h.get(UPINCSTEP), 0x07)
        h.put(UPINCSTEP, 0x10)

        # Night tint resync when TimeState.Hours changes
        h.night_shift = True
        h.put(h.labels.get("TimeState.Hours", 0x7EE000), 22)
        h.run_from(0x059468, {0x0594AE}, x=s, dbr=0x05)
        self.assertEqual(h.get16(PAL_SPRA + 2), (0x7FFF >> 1) & 0x3DEF)

    def test_03_approach_double_hop_facing_and_solicited_talk(self):
        s = 5
        h = self.make(s)
        h.put(INDOORS, 0)
        h.put(OWSCR, 0x29)
        h.run_from(0x068ED2, {0x068EEF}, x=s, dbr=0x06)
        # Preload Slot 0 completed state
        h.put(LASTSPRSET0, 0x42)
        h.put(UPINCSTEP, 0x10)
        h.put(0x19, 0)

        # Move Link within 48 px on the LEFT -> facing unflipped ($21) + welcome double hop
        h.link_to_right = False
        h.put16(LINK_X, 0x0168)
        h.put16(LINK_Y, 0x0A60)
        h.run_from(0x059468, {0x0594AE}, x=s, dbr=0x05)
        self.assertEqual(h.get(SPR_MISCD + s), 0x01)
        self.assertEqual(h.get(SPR_MISCC + s), 0x01)
        self.assertEqual(h.sfx3_log, [0x17])
        self.assertEqual(h.ram[OAM + 3], 0x21)

        # Advance hop frames -> reaches height >= 4 using hopping CHR $21
        peak_heights = []
        for _ in range(12):
            h.run_from(0x059468, {0x0594AE}, x=s, dbr=0x05)
            peak_heights.append((h.get(SPR_HEIGHT + s), h.ram[OAM + 2]))
        self.assertTrue(any(ht >= 4 and tile == 0x21 for ht, tile in peak_heights))

        # Solicited talk opens approved message $0299, installs its Bank $6D pointer, and triggers excited hop
        h.talk_accept = True
        h.run_from(0x059468, {0x0594AE}, x=s, dbr=0x05)
        self.assertEqual(h.msg_log, [0x0299])
        ptr_addr = 0x7F71C0 + (0x0299 * 3)
        msg_ptr = h.get(ptr_addr) | (h.get(ptr_addr + 1) << 8) | (h.get(ptr_addr + 2) << 16)
        self.assertEqual(msg_ptr, self.labels["LwSquirrel_Msg299"])
        self.assertEqual(h.read(msg_ptr), 0x7A)  # [S:02] prefix
        self.assertGreaterEqual(len(h.sfx3_log), 2)
        self.assertGreater(len(h.barrier_calls), 0)
        self.assertTrue(all((f60 & 0x1F) == 0x0A for f60 in h.barrier_calls))

        # Inactive frame (e.g. textbox open) renders only and skips barrier/talk
        prev_barriers = len(h.barrier_calls)
        h.check_active = False
        h.run_from(0x059468, {0x0594AE}, x=s, dbr=0x05)
        self.assertEqual(len(h.barrier_calls), prev_barriers)
        self.assertEqual(h.msg_log, [0x0299])

    def test_04_fresh_ow_load_upincstep_zero_sets_decomp_ptr(self):
        s = 5
        h = self.make(s)
        h.put(INDOORS, 0)
        h.put(OWSCR, 0x29)
        h.put(UPINCSTEP, 0x00)  # Fresh OW load leaves $0412 idle at 0
        h.put(0x00, 0xFF)
        h.put(0x01, 0xFF)
        h.put(0x02, 0xFF)
        h.run_from(0x068ED2, {0x068EEF}, x=s, dbr=0x06)

        h.run_from(0x059468, {0x0594AE}, x=s, dbr=0x05)
        self.assertEqual(h.decomp_calls, [(0x42, 0x00)])
        self.assertEqual(getattr(h, "last_decomp_dest", None), (0x00, 0x78, 0x7E))
        self.assertEqual(h.get(UPINCSTEP), 1)
        for _ in range(3):
            h.put(0x19, 0)
            h.run_from(0x059468, {0x0594AE}, x=s, dbr=0x05)
        self.assertEqual(h.get(UPINCSTEP), 0x10)
        self.assertEqual(h.inc_uploads, [0, 1, 2, 3])


if __name__ == "__main__":
    unittest.main(verbosity=2)
