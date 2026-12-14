#!/usr/bin/env python3
"""Compiled 65816 LakeSnes tests for Sea Zora + Shipyard Docker Cast (Bank $67):
  - Data/graphics/npcs/sea_zora_cast.4bpp + Yaze manifest parity check
  - Data/graphics/docks/docks_gE6_slot5.txt Slot 5 parity
  - Bank $67 placement ($678000-$67FFFF), zero PHK:PLB, zero bytes outside Bank $67
  - 8-stage Slot 1 NMI linear DMA ($5400-$57FF, 256 B/f, DekuBaba -> HylianGuard
    -> WaywardNpc -> SeaZoraCast), DBR=$00 / $4304=$7E / $4302=$0ADC preservation
  - Mutual exclusion on Slot 1 ($5400-$57FF) between SeaZoraCast, WaywardNpc, HylianGuard
  - OAM emission, per-piece mirror flags ($40), and facing H-flip across all 10 poses
    ($08 Guitarist F0/F1 strum, $09 Citizen F/S, $0A Sentinel/Swimmer,
    $0B Docker F/S, $0C Elder F/S) on Oracle universal LW SP2 ($25 / $65 H-flip)
  - Overworld selector table (SeaZoraCast_OwAreaTable) + regression preservation
    ($0105 Zora Princess, $009A Flippers Keeper, unlisted $B8 Subtype 0 passthrough)
  - Staged proposal dry-run safety guards (apply_lane_c_wisdom_coast_20261121.py)
"""
from __future__ import annotations

import ctypes as C
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from d4_compiled_fight_check import Cpu  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts/Generate"))
sys.path.insert(0, str(ROOT / "Scripts/Proposals"))
import build_indigogo_zoras_art as iz_art  # noqa: E402
import build_sea_zora_cast_art as sea_art  # noqa: E402
import build_docks_e6_props as docks_props  # noqa: E402
import sheet_codec  # noqa: E402
import sync_yaze_editable_art as ysync  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402
import apply_lane_c_wisdom_coast_20261121 as proposal  # noqa: E402

SPR_Y, SPR_X, SPR_YH, SPR_XH = 0x0D00, 0x0D10, 0x0D20, 0x0D30
SPR_ACTION, SPR_FRAME, SPR_MISCA, SPR_MISCB = 0x0D80, 0x0D90, 0x0DA0, 0x0DB0
SPR_STATE, SPR_SUBTYPE, SPR_PROPS0 = 0x0DD0, 0x0E30, 0x0E40
SPR_DEFL, SPR_TILEDIE, SPR_MISCE = 0x0CAA, 0x0B6B, 0x0EB0
ROOM = 0x00A0
CAM_X, CAM_Y = 0x00E2, 0x00E8
LINK_Y, LINK_X = 0x0020, 0x0022
OAM, OAM_HI = 0x0800, 0x0A20

SZ_VRAM_STATE = 0x7F57BE
SZ_LAST_AREA = 0x7F57BF
SZ_LAST_IND = 0x7F57C0
SZ_PAL_SYNCED = 0x7F57C1
SZ_PAL_IND = 0x7F57C2
SZ_PAL_HOUR = 0x7F57C3
HG_VRAM_STATE = 0x7F57D8
WW_VRAM_STATE = 0x7F57EA
DB_VRAM_STATE = 0x7F57F2

SUB_ELDER = 0x0C
SUB_GUITAR = 0x08
SUB_CITIZEN = 0x09
SUB_SENTINEL = 0x0A
SUB_DOCKER = 0x0B


def find_lakesnes() -> Path | None:
    for cand in (
        ROOT.parent / "lakesnes",
        ROOT.parent.parent / "lakesnes",
        Path("/Users/scawful/src/hobby/lakesnes"),
    ):
        if (cand / "snes" / "cpu.c").is_file():
            return cand
    return None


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
!OOS_UNITTEST_HYLIAN_GUARD = 1
incsrc "Core/sram.asm"
incsrc "Core/structs.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

ROOM        = $A0
ROOMH       = $A1
INDOORS     = $1B
WORLDFLAG   = $7E0FFF
LASTSPRSET3 = $7EC2FF
PALB_SPR5A  = $7EC4A0
PAL_SPR5A   = $7EC6A0
PALB_SPR6A  = $7EC4C0
PAL_SPR6A   = $7EC6C0
ChurchCast_Gfx = $008000

Sprite_CheckActive              = $30FE00
LoadDayNightPaletteEffect       = $30FE20
RanchGirl_SellMilk_Long         = $30FE30
TapRoll_IsRolling               = $30FE34
Hook_ApplyOverworldSpeed        = $30FE38
D4Refuge_IsActor                = $30FE40
D4Refuge_Long                   = $30FE44
D4Refuge_Prep                   = $30FE48
D4Zora_IsRescueActor            = $30FE50
D4Zora_Long                     = $30FE54
D4Zora_Prep                     = $30FE58
LyraTempleZora_IsActor          = $30FE60
LyraTempleZora_Draw             = $30FE64
Link_ReceiveItem                = $30FE6C
Sprite_Move                     = $30FE70
Sprite_BounceFromTileCollision  = $30FE74
MagicRing_GrantUnfound          = $30FE78
EonJabu_Route                   = $30FE80
EonJabu_ElderTalk               = $30FE84
EonJabu_PrepareVillageActor     = $30FE88
EonJabu_ResidentTalk            = $30FE8C
KORL_GrantUnlock                = $30FE90
Sprite_MoveHoriz                = $30FE94
Sprite_InvertSpeed_XY           = $30FE98

org $30FE40 : CLC : RTL
org $30FE50 : CLC : RTL
org $30FE60 : CLC : RTL
org $30FE64 : RTL
org $30FE6C : RTL
org $30FE70 : RTL
org $30FE74 : RTL
org $30FE78 : RTL
org $30FE80 : CLC : RTL
org $30FE84 : CLC : RTL
org $30FE88 : CLC : RTL
org $30FE8C : CLC : RTL
org $30FE90 : RTL
org $30FE94 : RTL
org $30FE98 : RTL

org $308000
incsrc "Core/sprite_new_table.asm"

org $328000
incsrc "Sprites/NPCs/sea_zora_cast.asm"
incsrc "Sprites/NPCs/wayward_villager.asm"
incsrc "Sprites/Enemies/hylian_guard.asm"
incsrc "Sprites/Enemies/deku_baba.asm"

org $2C8000
incsrc "Sprites/NPCs/eon_zora.asm"
incsrc "Sprites/NPCs/eon_zora_elder.asm"
incsrc "Sprites/NPCs/zora_princess.asm"
incsrc "Sprites/NPCs/zora.asm"
"""

_LIB = None
_TMP = None


def lakesnes_lib():
    global _LIB, _TMP
    if _LIB is not None:
        return _LIB
    src = find_lakesnes()
    if src is None:
        return None
    _TMP = tempfile.TemporaryDirectory(prefix="oos-seazora-lakesnes-")
    so = Path(_TMP.name) / "libcpu.dylib"
    subprocess.run(
        ["cc", "-shared", "-fPIC", "-O2",
         str(src / "snes" / "cpu.c"), str(src / "snes" / "statehandler.c"),
         "-o", str(so)],
        check=True,
    )
    lib = C.CDLL(str(so))
    lib.cpu_init.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p, C.c_void_p]
    lib.cpu_init.restype = C.POINTER(Cpu)
    lib.cpu_runOpcode.argtypes = [C.POINTER(Cpu)]
    lib.cpu_runOpcode.restype = C.c_int
    _LIB = lib
    return lib


def build_rom() -> tuple[bytes, dict[str, int], str]:
    asar = shutil.which("asar")
    if not asar:
        raise AssertionError("asar binary required")
    with tempfile.TemporaryDirectory(prefix="oos-seazora-cast-") as tmp:
        td = Path(tmp)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(HARNESS_ASM, encoding="utf-8")
        # 4 MiB LoROM covers up to Bank $7F (incl. Bank $67 = $338000..$33FFFF)
        buf = bytearray(0x400000)
        buf[lorom_pc(0x00E33A)] = 0x6B
        buf[lorom_pc(0x00E772)] = 0x22
        buf[lorom_pc(0x00DFB8):lorom_pc(0x00DFBA)] = bytes([0x84, 0x0C])
        buf[lorom_pc(0x00DEFF)] = 0xAE
        buf[lorom_pc(0x0DB080 + 0x3D)] = 0x82
        buf[lorom_pc(0x0DB080 + 0x4B)] = 0x04
        buf[lorom_pc(0x0DB080 + 0x41)] = 0x02
        buf[lorom_pc(0x05CCD8):lorom_pc(0x05CCDD)] = bytes([0xA0, 0x0C, 0x20, 0x60, 0xB1])
        buf[lorom_pc(0x05D195):lorom_pc(0x05D19A)] = bytes([0xA0, 0x0C, 0x20, 0x60, 0xB1])
        buf[lorom_pc(0x05BD81):lorom_pc(0x05BD86)] = bytes([0xBD, 0xC0, 0x0D, 0x85, 0x06])
        buf[lorom_pc(0x05CBE9):lorom_pc(0x05CBED)] = bytes([0x22, 0x5E, 0xEB, 0x06])
        buf[lorom_pc(0x05CC6E):lorom_pc(0x05CC72)] = bytes([0x22, 0x5E, 0xEB, 0x06])
        buf[lorom_pc(0x05CBF6):lorom_pc(0x05CBFA)] = bytes([0x22, 0x21, 0xF1, 0x06])
        buf[lorom_pc(0x05CC7B):lorom_pc(0x05CC7F)] = bytes([0x22, 0x21, 0xF1, 0x06])
        buf[lorom_pc(0x06E812):lorom_pc(0x06E819)] = bytes([0xDA, 0xBB, 0xBF, 0xCF, 0xF6, 0x1D, 0xFA])
        rom.write_bytes(buf)
        res = subprocess.run(
            [asar, "--no-title-check", "-I" + str(ROOT), "--symbols=wla",
             f"--symbols-path={sym}", str(src), str(rom)],
            cwd=str(ROOT), capture_output=True, text=True, errors="replace",
        )
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        return rom.read_bytes(), parse_sym(sym), res.stdout + res.stderr


class Harness:
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = bytearray(rom)
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.stubs: dict[int, str] = {}
        self.rts_stubs: set[int] = set()
        self.handlers: dict[str, object] = {}
        self.calls: list[str] = []
        self.dma_transfers: list[tuple[int, int, int]] = []
        self.vram = bytearray(0x10000)
        self.io: dict[int, int] = {}
        self.talk_accept = False
        self.msg_log: list[int] = []
        self.shadow_coords: list[tuple[int, int]] = []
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
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if (bank & 0x7F) < 0x40 and lo in self.io:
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
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if (bank & 0x7F) >= 0x40:
            raise AssertionError(f"Illegal MMIO write ${val:02X} to ${addr:06X} (DBR >= $40!)")
        if 0x2100 <= lo <= 0x43FF:
            self.io[lo] = val
            if lo == 0x420B and (val & 0x01):
                vm = self.io.get(0x2116, 0) | (self.io.get(0x2117, 0) << 8)
                src = (self.io.get(0x4302, 0)
                       | (self.io.get(0x4303, 0) << 8)
                       | (self.io.get(0x4304, 0) << 16))
                sz = self.io.get(0x4305, 0) | (self.io.get(0x4306, 0) << 8)
                self.dma_transfers.append((vm, src, sz))
                vbyte = vm * 2
                pc0 = lorom_pc(src)
                self.vram[vbyte:vbyte + sz] = self.rom[pc0:pc0 + sz]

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

    def add_stub_addr(self, addr: int, name: str, handler) -> None:
        self.stubs[addr] = name
        self.handlers[name] = handler

    def _install_stubs(self) -> None:
        def nop(h: "Harness") -> None:
            return None

        def check_active(h: "Harness") -> None:
            h.cpu.c = h.get(SPR_STATE + (h.cpu.x & 0xFF)) == 0x09

        def prep_oam(h: "Harness") -> None:
            h.cpu.c = False
            h.put16(0x90, OAM)
            h.put16(0x92, OAM_HI)
            slot = h.cpu.x & 0xFF
            sx = (h.get(SPR_X + slot) | (h.get(SPR_XH + slot) << 8)) - h.get16(CAM_X)
            sy = (h.get(SPR_Y + slot) | (h.get(SPR_YH + slot) << 8)) - h.get16(CAM_Y)
            h.put16(0x00, sx & 0xFFFF)
            h.put16(0x02, sy & 0xFFFF)

        def solicit_msg(h: "Harness") -> None:
            msg_id = (h.cpu.a & 0xFF) | ((h.cpu.y & 0xFF) << 8)
            if h.talk_accept:
                h.msg_log.append(msg_id)
                h.cpu.c = True
            else:
                h.cpu.c = False

        def jump_table_local(h: "Harness") -> None:
            idx = (h.cpu.a & 0xFF) * 2
            sp = h.cpu.sp
            ret_lo = h.ram[sp + 1]
            ret_hi = h.ram[sp + 2]
            ret_bk = h.ram[sp + 3]
            h.cpu.sp = (sp + 3) & 0xFFFF
            tbl_addr = (ret_bk << 16) | (((ret_lo | (ret_hi << 8)) + 1) & 0xFFFF)
            target = h.read(tbl_addr + idx) | (h.read(tbl_addr + idx + 1) << 8)
            h.cpu.k = ret_bk
            h.cpu.pc = target

        def draw_shadow(h: "Harness") -> None:
            h.shadow_coords.append((h.get16(0x00), h.get16(0x02)))

        for name, addr, fn in [
            ("Sprite_CheckActive", self.addr("Sprite_CheckActive"), check_active),
            ("Sprite_PrepOamCoord", self.addr("Sprite_PrepOamCoord"), prep_oam),
            ("Sprite_OAM_AllocateDeferToPlayer", self.addr("Sprite_OAM_AllocateDeferToPlayer"), nop),
            ("Sprite_PlayerCantPassThrough", self.addr("Sprite_PlayerCantPassThrough"), nop),
            ("Sprite_ShowSolicitedMessageIfPlayerFacing", self.addr("Sprite_ShowSolicitedMessageIfPlayerFacing"), solicit_msg),
            ("Sprite_IsBelowPlayer", self.addr("Sprite_IsBelowPlayer"), lambda h: setattr(h.cpu, "y", 0)),
            ("Sprite_IsToRightOfPlayer", self.addr("Sprite_IsToRightOfPlayer"), lambda h: setattr(h.cpu, "a", 0)),
            ("Sprite_DrawShadow", self.addr("Sprite_DrawShadow"), draw_shadow),
            ("JumpTableLocal", self.addr("JumpTableLocal"), jump_table_local),
            ("GetRandomInt", self.addr("GetRandomInt"), nop),
            ("Graphics_IncrementalVRAMUpload", 0x00DEFF, nop),
        ]:
            self.add_stub_addr(addr, name, fn)
        self.add_stub_addr(0x00E772, "Decompress_sprite_arbitrary", nop)
        self.rts_stubs.add(0x00E772)
        self.add_stub_addr(0x00DFB8, "Do3To4Low16Bit", nop)
        self.rts_stubs.add(0x00DFB8)

    def run_jsl(self, addr: int, *, a=0, x=0, y=0, m8=True, x8=True, dp=0, dbr=0) -> None:
        c = self.cpu
        c.e = False
        c.mf, c.xf = m8, x8
        c.a = a & 0xFFFF
        c.x = (x & 0xFF) if x8 else (x & 0xFFFF)
        c.y = (y & 0xFF) if x8 else (y & 0xFFFF)
        c.dp = dp
        c.db = dbr
        self.ram[0x1FFD] = 0xAD
        self.ram[0x1FFE] = 0xFE
        self.ram[0x1FFF] = 0x30
        c.sp = 0x1FFC
        c.k = (addr >> 16) & 0xFF
        c.pc = addr & 0xFFFF
        sentinel = 0x30FEAE
        for _ in range(300000):
            pc24 = (c.k << 16) | c.pc
            if pc24 == sentinel:
                return
            if pc24 in self.stubs:
                name = self.stubs[pc24]
                self.calls.append(name)
                self.handlers[name](self)
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Timeout running ${addr:06X}, last pc=${c.k:02X}:{c.pc:04X}")

    def oam_slots(self, count: int) -> list[tuple[int, int, int, int, int]]:
        out = []
        for i in range(count):
            base = OAM + i * 4
            out.append((
                self.get(base + 0),
                self.get(base + 1),
                self.get(base + 2),
                self.get(base + 3),
                self.get(OAM_HI + i),
            ))
        return out


class SeaZoraCastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rom, cls.labels, cls.log = build_rom()
        cls.lib = lakesnes_lib()

    def make_h(self) -> Harness:
        if self.lib is None:
            self.skipTest("lakesnes not found")
        return Harness(self.lib, self.rom, self.labels)

    def test_art_manifest_and_docks_e6_parity(self):
        self.assertEqual(sea_art.check_outputs(sea_art.builtin_sheet_grid()), 0)
        entry = ysync.get_asset_entry("sea_zora_cast")
        ok, detail = ysync.check_asset(entry, root=ROOT)
        self.assertTrue(ok, detail)
        self.assertEqual(docks_props.check_state(), 0)
        # Confirm Row 0 used tiles [0,3,5,6,8,9,10,11,14] in gE6 remain valid non-empty 3bpp
        g = sheet_codec.text_to_grid(docks_props.GE6_TXT.read_text())
        for ch_idx in (0, 3, 5, 6, 8, 9, 10, 11, 14):
            self.assertTrue(any(g[y][ch_idx * 8 + x] for y in range(8) for x in range(8)))

    def test_bank67_placement_and_zero_phk_plb(self):
        asm_src = (ROOT / "Sprites/NPCs/sea_zora_cast.asm").read_text()
        code_only = "\n".join(line.split(";", 1)[0] for line in asm_src.splitlines())
        self.assertNotIn("PHK : PLB", code_only)
        self.assertNotIn("PHK:PLB", code_only)
        start = self.labels["SeaZoraCast_Bank67Start"]
        end = self.labels["SeaZoraCast_Bank67End"]
        self.assertGreaterEqual(start, 0x678000)
        self.assertLessEqual(end, 0x680000)
        gfx_pc = lorom_pc(self.labels["SeaZoraCast_GfxStart"])
        expected_4bpp = (ROOT / "Data/graphics/npcs/sea_zora_cast.4bpp").read_bytes()
        self.assertEqual(bytes(self.rom[gfx_pc : gfx_pc + 2048]), expected_4bpp)
        ow_tbl_pc = lorom_pc(self.labels["SeaZoraCast_OwAreaTable"])
        # Active Sentinel ($A6 -> $0A at $0E70,$0B70), rest $FF
        self.assertEqual(bytes(self.rom[ow_tbl_pc : ow_tbl_pc + 7]),
                         bytes([0xA6, SUB_SENTINEL, 0x00, 0x70, 0x0E, 0x70, 0x0B]))
        # Sea Zora region cast (Q3 A): $90/$98 sentinel, $99 docker, $A2 citizen
        self.assertEqual(bytes(self.rom[ow_tbl_pc + 7 : ow_tbl_pc + 35]), bytes([
            0x90, SUB_SENTINEL, 0x00, 0x00, 0x01, 0xA0, 0x04,
            0x98, SUB_SENTINEL, 0x00, 0x00, 0x01, 0xA0, 0x04,
            0x99, SUB_DOCKER, 0x00, 0x10, 0x03, 0x60, 0x07,
            0xA2, SUB_CITIZEN, 0x00, 0xE0, 0x04, 0x70, 0x09,
        ]))
        # Fishing village citizen rows (e6ac94edc): $A0/$A1 at $02D0,$0930
        self.assertEqual(bytes(self.rom[ow_tbl_pc + 35 : ow_tbl_pc + 49]), bytes([
            0xA0, SUB_CITIZEN, 0x00, 0xD0, 0x02, 0x30, 0x09,
            0xA1, SUB_CITIZEN, 0x00, 0xD0, 0x02, 0x30, 0x09,
        ]))
        self.assertTrue(all(b == 0xFF for b in self.rom[ow_tbl_pc + 49 : ow_tbl_pc + 64]))

    def test_nmi_8_stage_dma_and_slot1_mutual_exclusion(self):
        h = self.make_h()
        h.put(0x10, 0x09)
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x91)
        h.put(SPR_SUBTYPE, SUB_ELDER)
        h.put(SPR_STATE, 0x09)
        h.put16(0x0ADC, 0x1234)
        h.put(0x4304, 0x7E)

        h.run_jsl(self.labels["Sprite_Zora_Prep"], x=0)
        self.assertEqual(h.get(SPR_PROPS0) & 0x1F, 6)
        self.assertEqual(h.get(SZ_VRAM_STATE), 0x80)
        self.assertEqual(h.get(SZ_LAST_AREA), 0x91)

        # Simulate stale Wayward / HylianGuard states; SeaZoraCast NMI must clear them
        h.put(WW_VRAM_STATE, 0x01)
        h.put(HG_VRAM_STATE, 0x01)

        # Non-gameplay module ($0E) must fast-exit without DMA
        h.put(0x10, 0x0E)
        h.run_jsl(self.labels["DekuBaba_NmiUpload"], dbr=0x00)
        self.assertEqual(len(h.dma_transfers), 0)
        self.assertEqual(h.get(SZ_VRAM_STATE), 0x80)

        # Stream 8 bursts x 256 B into VRAM $5400-$57FF during gameplay ($09)
        h.put(0x10, 0x09)
        for step in range(8):
            h.run_jsl(self.labels["DekuBaba_NmiUpload"], dbr=0x00)
            self.assertEqual(h.get(0x4304), 0x7E)
            self.assertEqual(h.get16(0x4302), 0x1234)
            vm, _src, sz = h.dma_transfers[-1]
            self.assertEqual((vm, sz), (0x5400 + (step << 7), 0x0100))
            if step == 0:
                self.assertEqual(h.get(WW_VRAM_STATE), 0x00)
                self.assertEqual(h.get(HG_VRAM_STATE), 0x00)

        self.assertEqual(h.get(SZ_VRAM_STATE), 0x01)
        expected_4bpp = (ROOT / "Data/graphics/npcs/sea_zora_cast.4bpp").read_bytes()
        self.assertEqual(bytes(h.vram[0xA800:0xB000]), expected_4bpp)

        # Bidirectional mutual exclusion: Wayward & HylianGuard clear SeaZoraCast_VramState
        h.put(WW_VRAM_STATE, 0x80)
        h.run_jsl(self.labels["DekuBaba_NmiUpload"], dbr=0x00)
        self.assertEqual(h.get(SZ_VRAM_STATE), 0x00)

        h.put(SZ_VRAM_STATE, 0x01)
        h.put(HG_VRAM_STATE, 0x80)
        h.run_jsl(self.labels["DekuBaba_NmiUpload"], dbr=0x00)
        self.assertEqual(h.get(SZ_VRAM_STATE), 0x00)

    def test_zscustomoverworld_resets_sea_zora_cast_vram(self):
        zs_src = (ROOT / "Overworld/ZSCustomOverworld.asm").read_text()
        self.assertIn('defined("SEA_ZORA_CAST_WRAM_DEFINED")', zs_src)
        self.assertIn("STA.l Oracle_SeaZoraCast_VramState", zs_src)
        self.assertIn("STA.l Oracle_SeaZoraCast_PalSynced", zs_src)

    def test_all_five_subtypes_oam_hflip_and_lw_sp2(self):
        h = self.make_h()
        h.put(0x10, 0x09)
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x91)
        h.put(SPR_STATE, 0x09)
        h.put16(CAM_X, 0x0100)
        h.put16(CAM_Y, 0x0100)
        h.set_spr_pos(0x0150, 0x0160, slot=0)
        h.put16(LINK_X, 0x0150)
        h.put16(LINK_Y, 0x0190)

        # Shadow and OAM stay suppressed while Slot 1 is streaming ($80)
        h.put(SPR_SUBTYPE, SUB_ELDER)
        h.run_jsl(self.labels["Sprite_Zora_Prep"], x=0)
        h.put16(OAM, 0xBEEF)
        h.run_jsl(self.labels["Sprite_Zora_Long"], x=0)
        self.assertNotIn("Sprite_DrawShadow", h.calls)
        self.assertEqual(h.get16(OAM), 0xBEEF)

        # OAM reservations (+1 shadow)
        for sub, exp_oam in [
            (SUB_ELDER, 6),
            (SUB_GUITAR, 8),
            (SUB_CITIZEN, 4),
            (SUB_SENTINEL, 4),
            (SUB_DOCKER, 10),
        ]:
            h.put(SPR_SUBTYPE, sub)
            h.run_jsl(self.labels["Sprite_Zora_Prep"], x=0)
            self.assertEqual(h.get(SPR_PROPS0) & 0x1F, exp_oam)

        h.put(SZ_VRAM_STATE, 0x01)
        # Base screen pos = ($50, $60) with SprFrame=0
        cases = [
            # Elder Front (symmetric wings with per-piece $40 flip on right wing)
            (SUB_ELDER, 0, 0, 0, [
                (0x50, 0x5B, 0x40, 0x25, 2),
                (0x50, 0x6B, 0x60, 0x25, 0),
                (0x58, 0x6B, 0x61, 0x25, 0),
                (0x48, 0x67, 0x70, 0x25, 0),
                (0x60, 0x67, 0x70, 0x65, 0),
            ]),
            # Elder Side Left (facing=2 -> flips $42/$62/$63 & swaps $62/$63 to 8,0)
            (SUB_ELDER, 2, 0, 0, [
                (0x50, 0x5B, 0x42, 0x65, 2),
                (0x58, 0x6B, 0x62, 0x65, 0),
                (0x50, 0x6B, 0x63, 0x65, 0),
            ]),
            # Guitarist F1 Strum ($73/$74 before $44 for OAM priority)
            (SUB_GUITAR, 1, 1, 0, [
                (0x48, 0x60, 0x71, 0x25, 0),
                (0x48, 0x68, 0x72, 0x25, 0),
                (0x50, 0x66, 0x73, 0x25, 0),
                (0x58, 0x66, 0x74, 0x25, 0),
                (0x50, 0x5A, 0x44, 0x25, 2),
                (0x50, 0x6A, 0x64, 0x25, 0),
                (0x58, 0x6A, 0x65, 0x25, 0),
            ]),
            # Citizen Side Right (facing=1 -> normal $25)
            (SUB_CITIZEN, 1, 0, 0, [
                (0x50, 0x5C, 0x48, 0x25, 2),
                (0x50, 0x6C, 0x68, 0x25, 0),
                (0x58, 0x6C, 0x69, 0x25, 0),
            ]),
            # Sentinel Patrol Front
            (SUB_SENTINEL, 0, 0, 0, [
                (0x50, 0x58, 0x4A, 0x25, 2),
                (0x50, 0x68, 0x6A, 0x25, 0),
                (0x58, 0x68, 0x6B, 0x25, 0),
            ]),
            # Sentinel Swimmer facing Right (MiscB=1, facing=1 -> H-flipped $65)
            (SUB_SENTINEL, 1, 0, 1, [
                (0x50, 0x5E, 0x4C, 0x65, 2),
                (0x48, 0x60, 0x75, 0x65, 0),
            ]),
            # Docker Side facing Left (raw $4E faces LEFT -> normal $25!)
            (SUB_DOCKER, 2, 0, 0, [
                (0x50, 0x50, 0x4E, 0x25, 2),
                (0x50, 0x60, 0x6E, 0x25, 2),
            ]),
            # Docker Front (9 pieces, cap at y=$50, boots at y=$68)
            (SUB_DOCKER, 0, 0, 0, [
                (0x50, 0x50, 0x76, 0x25, 0),
                (0x58, 0x50, 0x77, 0x25, 0),
                (0x50, 0x58, 0x6C, 0x25, 2),
                (0x48, 0x59, 0x78, 0x25, 0),
                (0x48, 0x61, 0x79, 0x25, 0),
                (0x60, 0x59, 0x78, 0x65, 0),
                (0x60, 0x61, 0x79, 0x65, 0),
                (0x50, 0x68, 0x7A, 0x25, 0),
                (0x58, 0x68, 0x7B, 0x25, 0),
            ]),
        ]
        for sub, facing, frame, miscb, expected in cases:
            h.calls.clear()
            h.put(SPR_SUBTYPE, sub)
            h.put(SPR_MISCA, facing)
            h.put(SPR_FRAME, frame)
            h.put(SPR_MISCB, miscb)
            h.run_jsl(self.labels["SeaZoraCast_LongHook"], x=0, dbr=0x2C)
            self.assertIn("Sprite_DrawShadow", h.calls)
            self.assertEqual(h.oam_slots(len(expected)), expected, f"Mismatch sub={sub} face={facing} miscb={miscb}")

    def test_ow_selector_swimmer_flag_and_vanilla_preservation(self):
        h = self.make_h()
        h.put(0x10, 0x09)
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x90)

        # 1) Unlisted OW Subtype 0 stays Subtype 0 (LW $1E & SW $90 default Sea Zoras safe!)
        h.put(SPR_SUBTYPE, 0)
        h.set_spr_pos(0x0180, 0x0240, slot=0)
        h.run_jsl(self.labels["Sprite_Zora_Prep"], x=0)
        self.assertEqual(h.get(SPR_SUBTYPE), 0)
        self.assertEqual(h.get(SZ_VRAM_STATE), 0x00)

        # 1b) Live OW table row for SW $A6 Sentinel dispatches automatically ($B5 untouched for Q246)
        #     Both Sprite_Zora_Prep and registered Sprite_ZoraPrincess_Prep survive $7EF302 != 0.
        h.put(0x8A, 0xA6)
        h.put(SPR_SUBTYPE, 0)
        h.set_spr_pos(0x0E70, 0x0B70, slot=0)
        h.run_jsl(self.labels["Sprite_Zora_Prep"], x=0)
        self.assertEqual(h.get(SPR_SUBTYPE), SUB_SENTINEL)
        self.assertEqual(h.get(SZ_VRAM_STATE), 0x80)

        for zora_done in (0x00, 0x01):
            h.put(SZ_VRAM_STATE, 0x00)
            h.put(0x7EF302, zora_done)
            h.put(SPR_STATE + 3, 0x09)
            h.put(SPR_SUBTYPE + 3, 0)
            h.put(SPR_DEFL + 3, 0xAA)
            h.put(SPR_TILEDIE + 3, 0x55)
            h.put(SPR_MISCE + 3, 0x77)
            h.set_spr_pos(0x0E70, 0x0B70, slot=3)
            h.run_jsl(self.labels["Sprite_ZoraPrincess_Prep"], x=3)
            self.assertEqual(h.get(SPR_STATE + 3), 0x09)
            self.assertEqual(h.get(SPR_SUBTYPE + 3), SUB_SENTINEL)
            self.assertEqual(h.get(SZ_VRAM_STATE), 0x80)
            self.assertEqual(h.get(SPR_DEFL + 3), 0x00)
            self.assertEqual(h.get(SPR_TILEDIE + 3), 0x00)
            self.assertEqual(h.get(SPR_MISCE + 3), 0x00)

        # Unlisted OW $90 still passes through Sprite_ZoraPrincess_Prep intact
        h.put(SZ_VRAM_STATE, 0x00)
        h.put(0x7EF302, 0x00)
        h.put(0x8A, 0x90)
        h.put(SPR_STATE + 3, 0x09)
        h.put(SPR_SUBTYPE + 3, 0)
        h.set_spr_pos(0x0180, 0x0240, slot=3)
        h.run_jsl(self.labels["Sprite_ZoraPrincess_Prep"], x=3)
        self.assertEqual(h.get(SPR_STATE + 3), 0x09)
        self.assertEqual(h.get(SPR_SUBTYPE + 3), 0)
        self.assertEqual(h.get(SZ_VRAM_STATE), 0x00)

        h.put(SZ_VRAM_STATE, 0x00)
        h.put(0x8A, 0x90)

        # 2) Patch OW table in disposable ROM copy with Swimmer bit ($80 | facing=1)
        tbl_pc = lorom_pc(self.labels["SeaZoraCast_OwAreaTable"])
        h.rom[tbl_pc : tbl_pc + 8] = bytes([0x90, SUB_SENTINEL, 0x81, 0x20, 0x03, 0x40, 0x02, 0xFF])
        h.set_spr_pos(0x0324, 0x023B, slot=1)  # within +-15px tolerance
        h.put(SPR_SUBTYPE + 1, 0)
        h.run_jsl(self.labels["Sprite_Zora_Prep"], x=1)
        self.assertEqual(h.get(SPR_SUBTYPE + 1), SUB_SENTINEL)
        self.assertEqual(h.get(SPR_MISCA + 1), 0x01)
        self.assertEqual(h.get(SPR_MISCB + 1), 0x01)
        self.assertEqual(h.get(SZ_VRAM_STATE), 0x80)

        # 3) Indoors Room $009A Flippers Keeper keeps $022E message intact (when Flippers not yet owned)
        h.put(SZ_VRAM_STATE, 0x00)
        h.put(0x1B, 0x01)
        h.put16(ROOM, 0x009A)
        h.put(0x7EF356, 0x00)
        h.put(SPR_SUBTYPE + 2, 0)
        h.put(SPR_STATE + 2, 0x09)
        h.talk_accept = True
        h.msg_log.clear()
        h.run_jsl(self.labels["Sprite_Zora_Long"], x=2)
        self.assertIn(0x022E, h.msg_log)
        self.assertEqual(h.get(SZ_VRAM_STATE), 0x00)

    def test_ai_facing_cadence_and_placeholder_messages(self):
        h = self.make_h()
        h.put(0x10, 0x09)
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x91)
        h.put(SZ_VRAM_STATE, 0x01)
        h.put(SZ_LAST_AREA, 0x91)
        h.put(SPR_STATE, 0x09)
        h.put16(CAM_X, 0x0100)
        h.put16(CAM_Y, 0x0100)
        h.set_spr_pos(0x0150, 0x0160, slot=0)
        h.talk_accept = True

        for sub, lx, ly, t1a, exp_face, exp_frame, exp_msg in [
            (SUB_ELDER, 0x0168, 0x0160, 0x20, 1, 1, 0x01A4),
            (SUB_GUITAR, 0x0138, 0x0160, 0x10, 2, 1, 0x01A5),
            (SUB_CITIZEN, 0x0150, 0x0178, 0x00, 0, 0, 0x01A5),
            (SUB_DOCKER, 0x0138, 0x0160, 0x20, 2, 1, 0x01A5),
        ]:
            h.msg_log.clear()
            h.shadow_coords.clear()
            h.put(SPR_SUBTYPE, sub)
            h.put(SPR_MISCB, 0)
            h.put(0x1A, t1a)
            h.put16(LINK_X, lx)
            h.put16(LINK_Y, ly)
            h.run_jsl(self.labels["SeaZoraCast_LongHook"], x=0, dbr=0x2C)
            self.assertEqual(h.get(SPR_MISCA), exp_face)
            self.assertEqual(h.get(SPR_FRAME), exp_frame)
            self.assertEqual(h.msg_log, [exp_msg])
            self.assertEqual(h.shadow_coords, [(0x0050, 0x0060)])

        # Guitarist keeps grounded Y (Piece 2 $73 at $66, Piece 4 $44 at $5A) even when frame==1; Docker bobs -1px ($4F)
        h.put(SPR_SUBTYPE, SUB_GUITAR)
        h.put(0x1A, 0x10)
        h.run_jsl(self.labels["SeaZoraCast_LongHook"], x=0, dbr=0x2C)
        self.assertEqual(h.oam_slots(5)[2][1], 0x66)
        self.assertEqual(h.oam_slots(5)[4][1], 0x5A)

        h.put(SPR_SUBTYPE, SUB_DOCKER)
        h.put(SPR_MISCA, 0)
        h.put(0x1A, 0x20)
        h.run_jsl(self.labels["SeaZoraCast_LongHook"], x=0, dbr=0x2C)
        self.assertEqual(h.oam_slots(1)[0][1], 0x4F)

        # Dialogue gating (d95cfcd4a / b2746deff): Flippers pre-D4 -> $01A4; post-D4 -> $01A6
        h.put(SPR_SUBTYPE, SUB_CITIZEN)
        h.put(SPR_MISCB, 0)
        h.put(0x1A, 0x00)
        h.put16(LINK_X, 0x0150)
        h.put16(LINK_Y, 0x0178)
        for flippers, crystals, exp_msg in [
            (0x01, 0x00, 0x01A4),
            (0x00, 0x20, 0x01A6),
        ]:
            h.msg_log.clear()
            h.put(0x7EF356, flippers)
            h.put(0x7EF37A, crystals)
            h.run_jsl(self.labels["SeaZoraCast_LongHook"], x=0, dbr=0x2C)
            self.assertEqual(h.msg_log, [exp_msg])

    def test_proposal_safeguards_and_contracts(self):
        with self.assertRaises(RuntimeError):
            proposal.validate_safe_write_target(Path("/tmp/Oracle-of-Secrets.yazeproj/rom"))
        with self.assertRaises(RuntimeError):
            proposal.validate_safe_write_target(ROOT / "Roms" / "staged.sfc")
        with self.assertRaises(RuntimeError):
            proposal.validate_safe_write_target(ROOT / "staged_out")
        contracts = proposal.verify_source_contracts()
        self.assertEqual(contracts["w1_glacier_disposition"]["assigned_to"], ["OW $02-$07", "SW $BE-$BF"])
        self.assertEqual(contracts["edge_guard_invariants"]["0x91"], "!EG_R|!EG_D")
        self.assertEqual(contracts["edge_guard_invariants"]["0x92"], "!EG_L|!EG_U")
        self.assertEqual(contracts["sea_zora_cast_4bpp_bytes"], 2048)
        self.assertTrue(contracts["docks_e6_synced"])

    def test_indigogo_zoras_editable_art_palette_roundtrip_and_bank67(self):
        # 1. Manifest registration & Bank $67 ROM embedding parity
        manifest = ysync.load_manifest()
        entry = ysync.get_asset_entry("indigogo_zoras", manifest)
        self.assertEqual(entry["category"], "npcs")
        self.assertTrue(entry["palette_spec"]["editable_palette"])
        self.assertEqual(entry["compiled_extra"], ["Data/graphics/npcs/indigogo_zoras_palette.bin"])
        self.assertEqual(entry["tile_layout"]["kind"], "custom_script")

        ok, msg = ysync.check_asset(entry, root=ROOT)
        self.assertTrue(ok, msg)

        gfx_addr = self.labels["IndigoGoZoras_GfxStart"]
        pal_addr = self.labels["IndigoGoZoras_PaletteStart"]
        self.assertEqual((gfx_addr >> 16) & 0xFF, 0x67)
        self.assertEqual((pal_addr >> 16) & 0xFF, 0x67)
        gfx_pc = lorom_pc(gfx_addr)
        pal_pc = lorom_pc(pal_addr)
        self.assertEqual(self.rom[gfx_pc : gfx_pc + 2048], (ROOT / entry["compiled_4bpp"]).read_bytes())
        self.assertEqual(self.rom[pal_pc : pal_pc + 30], (ROOT / entry["compiled_extra"][0]).read_bytes())

        # 2. Isolated round-trip edits: PNG pixel edit, Yaze 4BPP .bin edit, direct .pal edit, --palette, & PNG strip edit
        with tempfile.TemporaryDirectory(prefix="oos-iz1-test-") as td:
            stage = Path(td)
            for rel in (
                "Data/graphics/yaze_editable_manifest.json",
                entry["compiled_4bpp"],
                *entry["compiled_extra"],
                entry["editable_png"],
                entry["yaze_4bpp_bin"],
                entry["yaze_pal"],
            ):
                src = ROOT / rel
                dst = stage / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)

            sync_cli = [sys.executable, str(ROOT / "Scripts/Generate/sync_yaze_editable_art.py"), "--root", str(stage)]

            # A) 1px edit in PNG (--from-png) -> updates .4bpp, preserves _palette.bin, syncs .bin
            before_4bpp = (stage / entry["compiled_4bpp"]).read_bytes()
            before_pal30 = (stage / entry["compiled_extra"][0]).read_bytes()
            grid = kit.decode_editable_png(stage / entry["editable_png"], 32)
            grid[4][80] = 15  # spare tile region pixel
            edited_png = stage / "edited_px.png"
            kit.save_editable_png(grid, edited_png, iz_art.make_strip_rgb(iz_art.IZ1_PALETTE_WORDS, grid))
            res = subprocess.run([*sync_cli, "--import", "indigogo_zoras", "--from-png", str(edited_png)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertNotEqual((stage / entry["compiled_4bpp"]).read_bytes(), before_4bpp)
            self.assertEqual((stage / entry["compiled_extra"][0]).read_bytes(), before_pal30)
            ok, msg = ysync.check_asset(entry, root=stage)
            self.assertTrue(ok, msg)

            # B) 1px edit in Yaze 4BPP .bin (--from-yaze-4bpp) -> updates .4bpp & PNG
            mid_4bpp = (stage / entry["compiled_4bpp"]).read_bytes()
            bin_grid = kit.decode_yaze_4bpp_sheet((stage / entry["yaze_4bpp_bin"]).read_bytes(), expected_height=32)
            bin_grid[6][84] = 14
            edited_bin = stage / "edited.bin"
            edited_bin.write_bytes(kit.encode_yaze_4bpp_sheet(bin_grid))
            res = subprocess.run([*sync_cli, "--import", "indigogo_zoras", "--from-yaze-4bpp", str(edited_bin)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertNotEqual((stage / entry["compiled_4bpp"]).read_bytes(), mid_4bpp)
            ok, msg = ysync.check_asset(entry, root=stage)
            self.assertTrue(ok, msg)

            # C) Direct .pal edit + bare `Save & Sync` (--import indigogo_zoras) -> updates _palette.bin (30 B) & PNG strip
            words = list(iz_art.load_palette_words(stage / entry["yaze_pal"]))
            words[11] = 0x7E0C  # tweak C11 Indigo Gown Mid
            (stage / entry["yaze_pal"]).write_bytes(kit.encode_bgr555_pal(words))
            stale_ok, _ = ysync.check_asset(entry, root=stage)
            self.assertFalse(stale_ok)
            res = subprocess.run([*sync_cli, "--import", "indigogo_zoras"], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            updated_pal30 = (stage / entry["compiled_extra"][0]).read_bytes()
            self.assertEqual(struct.unpack("<15H", updated_pal30)[10], 0x7E0C)
            ok, msg = ysync.check_asset(entry, root=stage)
            self.assertTrue(ok, msg)

            # D) Explicit --from-yaze-4bpp + --palette <custom.pal>
            words2 = list(words)
            words2[13] = 0x1E9F  # tweak C13 Coral Sash
            custom_pal = stage / "custom.pal"
            custom_pal.write_bytes(kit.encode_bgr555_pal(words2))
            res = subprocess.run(
                [*sync_cli, "--import", "indigogo_zoras", "--from-yaze-4bpp", "--palette", str(custom_pal)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(struct.unpack("<15H", (stage / entry["compiled_extra"][0]).read_bytes())[12], 0x1E9F)
            ok, msg = ysync.check_asset(entry, root=stage)
            self.assertTrue(ok, msg)

            # E) RGBA + 8px strip edit (--from-png without --palette) updates both .pal & _palette.bin
            rgba_im = Image.open(stage / entry["editable_png"]).convert("RGBA")
            px = rgba_im.load()
            new_c15_rgb = kit.bgr555_to_rgb(kit.rgb_to_bgr555(255, 131, 65))
            old_c15_rgb = rgba_im.getpixel((80, 4))
            for py in range(32):
                for ppx in range(128):
                    if px[ppx, py] == old_c15_rgb:
                        px[ppx, py] = (*new_c15_rgb, 255)
            for sy in range(32, 40):
                for sx in range(15 * 8, 16 * 8):
                    px[sx, sy] = (*new_c15_rgb, 255)  # C15 -> 0x221F
            strip_png = stage / "strip_edit.png"
            rgba_im.save(strip_png)
            res = subprocess.run([*sync_cli, "--import", "indigogo_zoras", "--from-png", str(strip_png)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(iz_art.load_palette_words(stage / entry["yaze_pal"])[15], kit.rgb_to_bgr555(255, 131, 65))
            ok, msg = ysync.check_asset(entry, root=stage)
            self.assertTrue(ok, msg)


if __name__ == "__main__":
    unittest.main()
