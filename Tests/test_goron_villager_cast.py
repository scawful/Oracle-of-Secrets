#!/usr/bin/env python3
"""Compiled 65816 LakeSnes tests for Approved Option 1 Goron Villager Cast (Bank $64):
  - Data/graphics/npcs/goron_villager_cast.4bpp + Yaze manifest parity check
  - Bank $64 placement ($648000-$64FFFF), zero PHK:PLB, zero bytes outside Bank $64
  - 8-stage Slot 1 NMI linear DMA ($5400-$57FF, 256 B/f, DekuBaba -> HylianGuard
    -> WaywardNpc -> GoronCast), DBR=$00 / $4304=$7E / $4302=$0ADC preservation
  - Mutual exclusion on Slot 1 ($5400-$57FF) between GoronCast, WaywardNpc, HylianGuard
  - SP-6 15-color palette sync ($7EC4C2..$7EC4DE / $7EC6C2..$7EC6DE) + Day/Night tinting
    and zero contamination of SP-5 Mirror Shield ($7EC4B0) or C0 ($7EC4C0)
  - Pixel-lossless OAM emission & H-flip for all 4 villagers (Subtypes 3..6 Front + Side),
    idle breathe bob without shadow jitter, shadow gating during 8-frame VRAM load
  - Overworld runtime subtype selector (GoronCast_ResolveOwSubtype) + regression safety
    (D6Chu, WORLDFLAG!=0 Eon, Subtype 2 PunchingGoron, and unlisted Kalyxo foreman)
  - Staged proposal dry-run safety guards (Scripts/Proposals/apply_lane_a_goron_biome_20261121.py)
"""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from d4_compiled_fight_check import Cpu  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))
sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))
import build_goron_villager_cast_art as gfx_cast  # noqa: E402
import sync_yaze_editable_art as ysync  # noqa: E402
import apply_lane_a_goron_biome_20261121 as proposal  # noqa: E402
import stage_goron_npcs_20261122 as npc_stage  # noqa: E402

SPR_Y, SPR_X, SPR_YH, SPR_XH = 0x0D00, 0x0D10, 0x0D20, 0x0D30
SPR_ACTION, SPR_FRAME, SPR_MISCA, SPR_MISCB = 0x0D80, 0x0D90, 0x0DA0, 0x0DB0
SPR_MISCC, SPR_MISCD = 0x0DE0, 0x0E90
SPR_STATE, SPR_SUBTYPE, SPR_PROPS0 = 0x0DD0, 0x0E30, 0x0E40
CAM_X, CAM_Y = 0x00E2, 0x00E8
LINK_Y, LINK_X = 0x0020, 0x0022
OAM, OAM_HI = 0x0800, 0x0A20

WORLDFLAG = 0x7E0FFF
PALB_SPR5B = 0x7EC4B0
PALB_SPR6A = 0x7EC4C0
PAL_SPR6A = 0x7EC6C0
TIME_HOURS = 0x7EE000
SRAM_OW36_FLAG = 0x7EF280 + 0x36
SRAM_HAMMER = 0x7EF34B
SRAM_GLOVES = 0x7EF354
SRAM_CRYSTALS = 0x7EF37A
D6_CREW_FLAGS = 0x7EF448
SRAM_ROCK_MEAT = 0x7EF38F
SRAM_GARO_MASK = 0x7EF3AF
SRAM_GORON_MASK = 0x7EF466

GC_VRAM_STATE = 0x7F57B1
GC_LAST_AREA = 0x7F57B2
GC_LAST_IND = 0x7F57B3
GC_PAL_SYNCED = 0x7F57B4
GC_PAL_IND = 0x7F57B5
GC_PAL_HOUR = 0x7F57B6
WW_VRAM_STATE = 0x7F57EA
HG_VRAM_STATE = 0x7F57D8
DB_VRAM_STATE = 0x7F57F2
LENS_ACTIVE = 0x7F5FE2

SUB_PUNCH = 0x02
SUB_ELDER = 0x03
SUB_MM_KALYXO = 0x04
SUB_DARMANI = 0x05
SUB_SON = 0x06
SUB_BOULDER = 0x07

ROLE_DEFAULT = 0x00
ROLE_VILLAGE_ELDER = 0x01
ROLE_PUNCH_TRAINER = 0x02
ROLE_YOUNG_GORON = 0x03
ROLE_BOULDER_NAP = 0x04
ROLE_SCOUT_CLIFFS = 0x05
ROLE_SCOUT_SHRINE = 0x06
ROLE_GARO_RUMOR = 0x07
ROLE_DESERT_GUIDE = 0x08
ROLE_DARMANI_SPIRIT = 0x09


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
!NMI_ARBITER_DEFINED = 1
incsrc "Core/sram.asm"
incsrc "Core/structs.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

WORLDFLAG   = $7E0FFF
INDOORS     = $1B
ROOM        = $A0
ROOMH       = $A1
ChurchCast_Gfx = $008000
LASTSPRSET3 = $7EC2FF
PALB_SPR5A  = $7EC4A0
PAL_SPR5A   = $7EC6A0
PALB_SPR6A  = $7EC4C0
PAL_SPR6A   = $7EC6C0

Sprite_CheckActive      = $30FE00
D6ChuActor_IsRoom       = $30FE10
D6ChuActor_IsLoadedRoom = $30FE14
; WaywardVillager also compiles the ranch roundup. Its engine calls are
; outside this isolated cast harness and never execute in the Goron cases.
Sprite_Move                    = $30FE78
Sprite_MoveHoriz               = $30FE7B
Sprite_InvertSpeed_XY          = $30FE79
Sprite_BounceFromTileCollision = $30FE7A
Sprite_Darknut_WeaponHitbox    = $30FE7C
Link_ReceiveItem               = $0799AD
RanchGirl_SellMilk_Long = $30FE30
TapRoll_IsRolling       = $30FE34
Hook_ApplyOverworldSpeed = $30FE38
HeavySword_LupoGoronTalk = $30FE60
HeavySword_BiggoronTalk  = $30FE64
pushpc
org $30F800
incsrc "Sprites/NPCs/eon_goron_feast.asm"
pullpc
Lens_IsSpriteRevealed    = $30FE70
SongTint_Start           = $30FE74
!LENS_TRUESIGHT_API      = 1

org $30FE20
LoadDayNightPaletteEffect:
  PHA
  SEP #$20
  LDA.b $1B : BNE .raw
  LDA.b $10 : CMP.b #$05 : BCC .raw : CMP.b #$12 : BCS .raw
  LDA.l TimeState.Hours : CMP.b #$14 : BNE .raw
    REP #$20 : PLA
    AND.w #$7BDE : LSR A
    STA.l $7EC300, X
    RTL
.raw
  REP #$20 : PLA
  STA.l $7EC300, X
  RTL

org $548000
incsrc "Items/item_bindings.asm"

org $308000
incsrc "Core/sprite_new_table.asm"

org $328000
incsrc "Sprites/NPCs/punching_goron_gfx.asm"
incsrc "Sprites/NPCs/goron_villager_cast.asm"
incsrc "Sprites/NPCs/wayward_villager.asm"
incsrc "Sprites/Enemies/hylian_guard.asm"
incsrc "Sprites/Enemies/deku_baba.asm"

org $2C8000
incsrc "Sprites/NPCs/goron.asm"
incsrc "Sprites/NPCs/goron_d6_crew.asm"

org $00DB00
MmDeku_ArbiterStage:
SeaZoraCast_ArbiterStage:
MmHms_ArbiterStage:
Korok_NmiUpload:
HUD_NMIUpload:
  LDA.b #$00
  RTL
HUD_StripAndMoonTiles:
HUD_StripAndSunTiles:
  db $00, $00

incsrc "Core/nmi_arbiter.asm"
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
    _TMP = tempfile.TemporaryDirectory(prefix="oos-goron-lakesnes-")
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
    with tempfile.TemporaryDirectory(prefix="oos-goron-cast-") as tmp:
        td = Path(tmp)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(HARNESS_ASM, encoding="utf-8")
        # Allocate 4 MiB LoROM so Bank $64 ($320000..$327FFF) fits cleanly
        buf = bytearray(0x400000)
        buf[lorom_pc(0x00805D):lorom_pc(0x008061)] = bytes([0x64, 0x12, 0x80, 0xD3])
        buf[lorom_pc(0x0089E0):lorom_pc(0x0089E7)] = bytes([0xC2, 0x10, 0xA9, 0x80, 0x8D, 0x15, 0x21])
        buf[lorom_pc(0x0089EC):lorom_pc(0x0089EF)] = bytes([0x4C, 0x67, 0x8B])
        buf[lorom_pc(0x00FA06):lorom_pc(0x00FA0B)] = bytes([0x64, 0x16, 0x9C, 0x10, 0x07])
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
        # Data/overworld/sprite_sets_night_p2_vram.asm (base_oos168 anchor preimages via hylian_guard.asm)
        for snes_a, val16 in (
            (0x2896EC, 0xCF2F), (0x2896EE, 0xCF3C), (0x2896F0, 0xCF43),
            (0x28971C, 0xD00C), (0x289722, 0xD038),
        ):
            buf[lorom_pc(snes_a):lorom_pc(snes_a) + 2] = bytes([val16 & 0xFF, val16 >> 8])
        for snes_term in (0x09CF3B, 0x09CF42, 0x09CF52, 0x09D01E, 0x09D047):
            buf[lorom_pc(snes_term)] = 0xFF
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
        self.d6_chu_room = False
        self.rand_val = 0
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
        # Enforce real LoROM Bank $40-$6F constraint: MMIO ONLY exists on banks < $40 (DBR=$00)!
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
                # Copy actual ROM bytes into simulated VRAM byte array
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

    def add_stub(self, name: str, handler) -> None:
        self.add_stub_addr(self.addr(name), name, handler)

    def _install_stubs(self) -> None:
        if "Sprite_CheckActive" not in self.labels:
            return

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

        def d6_chu(h: "Harness") -> None:
            h.cpu.c = h.d6_chu_room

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

        def get_rand(h: "Harness") -> None:
            h.cpu.a = (h.cpu.a & 0xFF00) | (h.rand_val & 0xFF)

        def lens_revealed(h: "Harness") -> None:
            if h.get(LENS_ACTIVE) == 0:
                h.cpu.c = False
                return
            slot = h.cpu.x & 0xFF
            sx = ((h.get(SPR_X + slot) | (h.get(SPR_XH + slot) << 8)) + 8) & 0xFFFF
            sy = ((h.get(SPR_Y + slot) | (h.get(SPR_YH + slot) << 8)) + 8) & 0xFFFF
            lx = (h.get16(LINK_X) + 8) & 0xFFFF
            ly = (h.get16(LINK_Y) + 8) & 0xFFFF
            dx = abs(((sx - lx + 0x8000) & 0xFFFF) - 0x8000)
            dy = abs(((sy - ly + 0x8000) & 0xFFFF) - 0x8000)
            h.cpu.c = (dx <= 44 and dy <= 44)

        for name, addr, fn in [
            ("Sprite_CheckActive", self.addr("Sprite_CheckActive"), check_active),
            ("D6ChuActor_IsRoom", self.addr("D6ChuActor_IsRoom"), d6_chu),
            ("D6ChuActor_IsLoadedRoom", self.addr("D6ChuActor_IsLoadedRoom"), d6_chu),
            ("Sprite_PrepOamCoord", self.addr("Sprite_PrepOamCoord"), prep_oam),
            ("Sprite_OAM_AllocateDeferToPlayer", self.addr("Sprite_OAM_AllocateDeferToPlayer"), nop),
            ("Sprite_PlayerCantPassThrough", self.addr("Sprite_PlayerCantPassThrough"), nop),
            ("Sprite_ShowSolicitedMessageIfPlayerFacing", self.addr("Sprite_ShowSolicitedMessageIfPlayerFacing"), solicit_msg),
            ("Sprite_DrawShadow", self.addr("Sprite_DrawShadow"), draw_shadow),
            ("JumpTableLocal", self.addr("JumpTableLocal"), jump_table_local),
            ("GetRandomInt", self.addr("GetRandomInt"), get_rand),
            ("HeavySword_LupoGoronTalk", self.addr("HeavySword_LupoGoronTalk"), nop),
            ("Lens_IsSpriteRevealed", self.addr("Lens_IsSpriteRevealed"), lens_revealed),
            ("SongTint_Start", self.addr("SongTint_Start"), nop),
            ("Sprite_SpawnPoofGarnish", 0x05AB9C, nop),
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
        c.sp = 0x1FFF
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
            x = self.get(base + 0)
            y = self.get(base + 1)
            chr_id = self.get(base + 2)
            prop = self.get(base + 3)
            hi = self.get(OAM_HI + i)
            out.append((x, y, chr_id, prop, hi))
        return out


class GoronVillagerCastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rom, cls.labels, cls.log = build_rom()
        cls.lib = lakesnes_lib()

    def make_h(self) -> Harness:
        if self.lib is None:
            self.skipTest("lakesnes not found")
        return Harness(self.lib, self.rom, self.labels)

    def test_art_and_manifest_parity(self):
        self.assertEqual(gfx_cast.check_outputs(gfx_cast.builtin_sheet_grid()), 0)
        entry = ysync.get_asset_entry("goron_villager_cast")
        ok, detail = ysync.check_asset(entry, root=ROOT)
        self.assertTrue(ok, detail)
        self.assertEqual(len(gfx_cast.GORON_SP6_WORDS), 16)

    def test_bank64_placement_and_zero_phk_plb(self):
        asm_src = (ROOT / "Sprites/NPCs/goron_villager_cast.asm").read_text()
        code_only = "\n".join(line.split(";", 1)[0] for line in asm_src.splitlines())
        self.assertNotIn("PHK : PLB", code_only)
        self.assertNotIn("PHK:PLB", code_only)
        start = self.labels["GoronCast_Bank64Start"]
        end = self.labels["GoronCast_Bank64End"]
        self.assertGreaterEqual(start, 0x648000)
        self.assertLessEqual(end, 0x650000)
        gfx_pc = lorom_pc(self.labels["GoronCast_GfxStart"])
        expected_4bpp = (ROOT / "Data/graphics/npcs/goron_villager_cast.4bpp").read_bytes()
        self.assertEqual(bytes(self.rom[gfx_pc:gfx_pc + 2048]), expected_4bpp)
        ow_tbl_pc = lorom_pc(self.labels["GoronCast_OwAreaTable"])
        # Populated 14 x 8-byte OW table (5 OW $36 + 7 SW $B0 + Biggoron $B2 + ContractPlaque $BA) + 16 B $FF tail
        expected_rows = [
            (0x36, SUB_MM_KALYXO, 0x00, ROLE_DESERT_GUIDE,   0x0CC0, 0x0CD0),
            (0x36, SUB_ELDER,     0x00, ROLE_VILLAGE_ELDER,  0x0CD0, 0x0E70),
            (0x36, SUB_SON,       0x02, ROLE_YOUNG_GORON,    0x0CE0, 0x0F40),
            (0x36, SUB_BOULDER,   0x00, ROLE_BOULDER_NAP,    0x0EC0, 0x0D50),
            (0x36, SUB_MM_KALYXO, 0x01, ROLE_GARO_RUMOR,     0x0DA0, 0x0EC0),
            (0xB0, SUB_ELDER,     0x00, ROLE_VILLAGE_ELDER,  0x00B0, 0x0EC0),
            (0xB0, SUB_MM_KALYXO, 0x00, ROLE_PUNCH_TRAINER,  0x00E0, 0x0F10),
            (0xB0, SUB_SON,       0x01, ROLE_YOUNG_GORON,    0x0060, 0x0F10),
            (0xB0, SUB_MM_KALYXO, 0x00, ROLE_SCOUT_SHRINE,   0x00A0, 0x0D40),
            (0xB0, SUB_MM_KALYXO, 0x02, ROLE_SCOUT_CLIFFS,   0x02C0, 0x0D50),
            (0xB0, SUB_BOULDER,   0x00, ROLE_BOULDER_NAP,    0x0260, 0x0EF0),
            (0xB0, SUB_DARMANI,   0x00, ROLE_DARMANI_SPIRIT, 0x0300, 0x0CC0),
            (0xB2, SUB_MM_KALYXO, 0x00, 0x0A,                0x0520, 0x0CC8),  # Biggoron voice
            (0xB2, SUB_MM_KALYXO, 0x00, 0x0B,                0x0520, 0x0F28),  # Garrison contract plaque
        ]
        expected_tbl = b"".join(struct.pack("<BBBBHH", *r) for r in expected_rows)
        self.assertEqual(len(expected_tbl), 14 * 8)
        self.assertEqual(bytes(self.rom[ow_tbl_pc:ow_tbl_pc + len(expected_tbl)]), expected_tbl)
        self.assertEqual(self.rom[ow_tbl_pc + 14 * 8], 0xFF)
        self.assertTrue(all(b == 0xFF for b in self.rom[ow_tbl_pc + 14 * 8:ow_tbl_pc + 128]))

    def test_nmi_8_stage_dma_and_mutual_exclusion(self):
        h = self.make_h()
        h.put(0x10, 0x09)  # Overworld gameplay module
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x36)
        h.put(SPR_SUBTYPE, SUB_ELDER)
        h.put(SPR_STATE, 0x09)
        h.put16(0x0ADC, 0x1234)
        h.put(0x4304, 0x7E)

        # Simulate stale Wayward / HylianGuard Slot-1 states — Slot1_Claim in Prep must clear them
        h.put(WW_VRAM_STATE, 0x01)
        h.put(HG_VRAM_STATE, 0x01)

        h.run_jsl(self.labels["Sprite_Goron_Prep"], x=0)
        self.assertEqual(h.get(SPR_PROPS0) & 0x1F, 0x07)
        self.assertEqual(h.get(GC_VRAM_STATE), 0x80)
        self.assertEqual(h.get(GC_LAST_AREA), 0x36)
        self.assertEqual(h.get(WW_VRAM_STATE), 0x00)
        self.assertEqual(h.get(HG_VRAM_STATE), 0x00)

        # Non-gameplay module ($0E dialogue) must fast-exit without DMA
        h.put(0x10, 0x0E)
        h.run_jsl(self.labels["DekuBaba_NmiUpload"], dbr=0x00)
        self.assertEqual(len(h.dma_transfers), 0)
        self.assertEqual(h.get(GC_VRAM_STATE), 0x80)

        # Switch back to gameplay module ($09) -> 8 NMI ticks stream 2,048 B linear to $5400-$57FF
        h.put(0x10, 0x09)
        for step in range(8):
            h.put(self.labels["Nmi_CustomDmaUsed"], 0x00)
            h.run_jsl(self.labels["DekuBaba_NmiUpload"], dbr=0x00)
            self.assertEqual(h.get(0x4304), 0x7E)
            self.assertEqual(h.get16(0x4302), 0x1234)
            expected_vm = 0x5400 + (step << 7)
            vm, src, sz = h.dma_transfers[-1]
            self.assertEqual((vm, sz), (expected_vm, 0x0100))

        self.assertEqual(h.get(GC_VRAM_STATE), 0x01)
        expected_4bpp = (ROOT / "Data/graphics/npcs/goron_villager_cast.4bpp").read_bytes()
        self.assertEqual(bytes(h.vram[0xA800:0xB000]), expected_4bpp)

        # Mutual exclusion in reverse: WaywardNpc & HylianGuard legacy adoption clears GoronCast_VramState
        h.put(self.labels["Nmi_CustomDmaUsed"], 0x00)
        h.put(self.labels["Slot1_Stage"], 0x00)
        h.put(WW_VRAM_STATE, 0x80)
        h.run_jsl(self.labels["DekuBaba_NmiUpload"], dbr=0x00)
        self.assertEqual(h.get(GC_VRAM_STATE), 0x00)

        h.put(self.labels["Nmi_CustomDmaUsed"], 0x00)
        h.put(self.labels["Slot1_Stage"], 0x00)
        h.put(GC_VRAM_STATE, 0x01)
        h.put(HG_VRAM_STATE, 0x80)
        h.run_jsl(self.labels["DekuBaba_NmiUpload"], dbr=0x00)
        self.assertEqual(h.get(GC_VRAM_STATE), 0x00)

    def test_zscustomoverworld_resets_goron_cast_vram_and_palette(self):
        zs_src = (ROOT / "Overworld/ZSCustomOverworld.asm").read_text()
        self.assertIn('defined("GORON_CAST_WRAM_DEFINED")', zs_src)
        self.assertIn("STA.l Oracle_GoronCast_VramState", zs_src)
        self.assertIn("STA.l Oracle_GoronCast_PalSynced", zs_src)

    def test_sp6_palette_and_day_night_tint(self):
        h = self.make_h()
        h.put(0x10, 0x09)
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x36)
        h.put(TIME_HOURS, 12)
        h.put(PALB_SPR5B, 0xAA)  # Mirror Shield sentinel
        h.put(PALB_SPR6A, 0x55)  # SP-6 C0 sentinel
        h.put(SPR_SUBTYPE, SUB_MM_KALYXO)

        h.run_jsl(self.labels["Sprite_Goron_Prep"], x=0)
        self.assertEqual(h.get(PALB_SPR5B), 0xAA)
        self.assertEqual(h.get(PALB_SPR6A), 0x55)
        for i in range(1, 16):
            self.assertEqual(h.get16(PALB_SPR6A + i * 2), gfx_cast.GORON_SP6_WORDS[i])
            self.assertEqual(h.get16(PAL_SPR6A + i * 2), gfx_cast.GORON_SP6_WORDS[i])

        # Night hour ($14 = 20:00) outdoors triggers re-tint via LoadDayNightPaletteEffect
        h.put(TIME_HOURS, 0x14)
        h.run_jsl(self.labels["GoronCast_LongHook"], x=0, dbr=0x2C)
        self.assertEqual(h.get(GC_PAL_HOUR), 0x14)
        self.assertEqual(h.get16(PALB_SPR6A + 2), (gfx_cast.GORON_SP6_WORDS[1] & 0x7BDE) >> 1)

    def test_goron_scroll_palette_handoff(self):
        tick = self.labels["GoronCast_LongHook"]
        for area, scroll, fade in ((0x36, 0x14, 0x16), (0xB0, 0x25, 0x29)):
            for hour in (12, 0x14):
                expected = [
                    (w & 0x7BDE) >> 1 if hour == 0x14 else w
                    for w in gfx_cast.GORON_SP6_WORDS
                ]
                with self.subTest(area=area, hour=hour):
                    h = self.make_h()
                    h.put(0x10, 9)
                    h.put(0x8A, area)
                    h.put(TIME_HOURS, hour)
                    h.put(SPR_SUBTYPE, SUB_MM_KALYXO)
                    h.run_jsl(self.labels["Sprite_Goron_Prep"])
                    # Re-enter the same area with a warm cache and black live row.
                    for i in range(1, 16):
                        h.put16(PAL_SPR6A + 2 * i, 0)
                    h.put(0x11, scroll)
                    h.run_jsl(tick)
                    for i in range(1, 8):
                        h.put16(PALB_SPR6A + 2 * i, 0x1234)
                    h.put(0x11, fade)
                    h.put(0xB0, 1)
                    h.put(0x7EC007, 31)
                    dma = h.get(0x15)
                    h.run_jsl(tick)
                    self.assertEqual(h.get(0x15), dma)
                    for i in range(1, 16):
                        self.assertEqual(h.get16(PALB_SPR6A + 2 * i), expected[i])
                        self.assertEqual(h.get16(PAL_SPR6A + 2 * i), 0)
                    # A second actor/tick cannot erase the filter's progress.
                    h.put16(PAL_SPR6A + 2, 0x0421)
                    for sub in (fade, 8):
                        h.put(0x11, sub)
                        h.run_jsl(tick)
                        self.assertEqual(h.get16(PAL_SPR6A + 2), 0x0421)
                        self.assertEqual(h.get(0x15), dma)
                    h.put(0x11, 0)
                    for _ in range(2):
                        h.run_jsl(tick)
                        self.assertEqual(h.get16(PAL_SPR6A + 2), expected[1])
                        self.assertEqual(h.get(0x15), (dma + 1) & 0xFF)

        # Control: late spawn during a partial fade ($7EC007 < 31) keeps live row until idle.
        h = self.make_h()
        h.put(0x10, 9)
        h.put(0x8A, 0x36)
        h.put(TIME_HOURS, 12)
        h.put(SPR_SUBTYPE, SUB_MM_KALYXO)
        h.run_jsl(self.labels["Sprite_Goron_Prep"])
        h.put(GC_PAL_IND, 0xFF)
        h.put(0x11, 0x16)
        h.put(0xB0, 1)
        h.put(0x7EC007, 10)
        h.put16(PAL_SPR6A + 2, 0x0421)
        dma = h.get(0x15)
        h.run_jsl(tick)
        self.assertEqual(h.get16(PAL_SPR6A + 2), 0x0421)
        self.assertEqual(h.get(0x15), dma)
        h.put(0x11, 0)
        h.run_jsl(tick)
        self.assertEqual(h.get16(PAL_SPR6A + 2), gfx_cast.GORON_SP6_WORDS[1])
        self.assertEqual(h.get(0x15), (dma + 1) & 0xFF)

        # Control: clean mine exit ($10=$10, $11=$01) and same-area return ($10=$09, $11=$0A).
        for module, sub in ((0x10, 0x01), (0x09, 0x0A)):
            with self.subTest(control_module=module, sub=sub):
                h = self.make_h()
                h.put(0x10, module)
                h.put(0x11, sub)
                h.put(0x8A, 0x36)
                h.put(TIME_HOURS, 12)
                h.put(SPR_SUBTYPE, SUB_MM_KALYXO)
                h.run_jsl(self.labels["Sprite_Goron_Prep"])
                for i in range(1, 16):
                    self.assertEqual(h.get16(PALB_SPR6A + 2 * i), gfx_cast.GORON_SP6_WORDS[i])
                    self.assertEqual(h.get16(PAL_SPR6A + 2 * i), gfx_cast.GORON_SP6_WORDS[i])
                self.assertEqual(h.get(0x15), 1)

        # Control: non-cast subtypes (0, 2, 8) exit GoronCast_LongHook before palette sync.
        for sub in (0, 2, 8):
            with self.subTest(noncast_subtype=sub):
                h = self.make_h()
                h.put(0x10, 9)
                h.put(0x11, 0x29)
                h.put(0x8A, 0xB0)
                h.put(0xB0, 1)
                h.put(0x7EC007, 31)
                h.put(GC_PAL_IND, 0xFF)
                h.put16(PALB_SPR6A + 2, 0x1234)
                h.put16(PAL_SPR6A + 2, 0x5678)
                h.put(SPR_SUBTYPE, sub)
                h.run_jsl(tick)
                self.assertEqual(h.get16(PALB_SPR6A + 2), 0x1234)
                self.assertEqual(h.get16(PAL_SPR6A + 2), 0x5678)
                self.assertEqual(h.get(GC_PAL_IND), 0xFF)
                self.assertEqual(h.get(0x15), 0)

    def test_all_four_subtypes_oam_and_hflip(self):
        h = self.make_h()
        h.put(0x10, 0x09)
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x36)
        h.put(SPR_STATE, 0x09)
        h.put16(CAM_X, 0x0100)
        h.put16(CAM_Y, 0x0100)
        h.set_spr_pos(0x0150, 0x0160, slot=0)
        h.put16(LINK_X, 0x0150)
        h.put16(LINK_Y, 0x0190)  # Link below Goron -> Front facing

        # 1) While VRAM is NOT live ($80), no OAM tiles or shadow must draw
        h.put(SPR_SUBTYPE, SUB_ELDER)
        h.run_jsl(self.labels["Sprite_Goron_Prep"], x=0)
        h.put16(OAM, 0xDEAD)
        h.run_jsl(self.labels["Sprite_Goron_Long"], x=0)
        self.assertNotIn("Sprite_DrawShadow", h.calls)
        self.assertEqual(h.get16(OAM), 0xDEAD)

        # Verify per-subtype OAM slot reservation counts (including Sub 7 Curled Boulder = 8)
        for sub, exp_oam in [
            (SUB_ELDER, 7),
            (SUB_MM_KALYXO, 7),
            (SUB_DARMANI, 9),
            (SUB_SON, 4),
            (SUB_BOULDER, 8),
        ]:
            h.put(SPR_SUBTYPE, sub)
            h.run_jsl(self.labels["Sprite_Goron_Prep"], x=0)
            self.assertEqual(h.get(SPR_PROPS0) & 0x1F, exp_oam)

        # Mark Slot 1 live directly after verifying Prep armed $80
        h.put(GC_VRAM_STATE, 0x01)

        # Expected non-hidden tile specs per (subtype, spr_misc_a facing)
        cases = [
            (SUB_ELDER, 0, [(0x4C, 0x50, 0x40, 0x2D, 2), (0x4C, 0x60, 0x60, 0x2D, 2),
                            (0x5C, 0x50, 0x42, 0x2D, 0), (0x5C, 0x58, 0x52, 0x2D, 0),
                            (0x5C, 0x60, 0x62, 0x2D, 0), (0x5C, 0x68, 0x72, 0x2D, 0)]),
            (SUB_ELDER, 2, [(0x54, 0x50, 0x40, 0x6D, 2), (0x54, 0x60, 0x60, 0x6D, 2),
                            (0x4C, 0x50, 0x42, 0x6D, 0), (0x4C, 0x58, 0x52, 0x6D, 0),
                            (0x4C, 0x60, 0x62, 0x6D, 0), (0x4C, 0x68, 0x72, 0x6D, 0)]),
            (SUB_MM_KALYXO, 0, [(0x4C, 0x50, 0x43, 0x2D, 2), (0x4C, 0x60, 0x63, 0x2D, 2),
                                (0x5C, 0x50, 0x45, 0x2D, 0), (0x5C, 0x58, 0x55, 0x2D, 0),
                                (0x5C, 0x60, 0x65, 0x2D, 0), (0x5C, 0x68, 0x75, 0x2D, 0)]),
            (SUB_DARMANI, 1, [(0x4C, 0x4E, 0x46, 0x2D, 2), (0x4C, 0x5E, 0x66, 0x2D, 2),
                              (0x5C, 0x4E, 0x48, 0x2D, 0), (0x5C, 0x56, 0x58, 0x2D, 0),
                              (0x5C, 0x5E, 0x68, 0x2D, 0), (0x5C, 0x66, 0x78, 0x2D, 0),
                              (0x54, 0x6E, 0x7E, 0x2D, 0), (0x5C, 0x6E, 0x7F, 0x2D, 0)]),
            (SUB_DARMANI, 2, [(0x54, 0x4E, 0x46, 0x6D, 2), (0x54, 0x5E, 0x66, 0x6D, 2),
                              (0x4C, 0x4E, 0x48, 0x6D, 0), (0x4C, 0x56, 0x58, 0x6D, 0),
                              (0x4C, 0x5E, 0x68, 0x6D, 0), (0x4C, 0x66, 0x78, 0x6D, 0),
                              (0x54, 0x6E, 0x7E, 0x6D, 0), (0x4C, 0x6E, 0x7F, 0x6D, 0)]),
            (SUB_SON, 0, [(0x50, 0x5A, 0x49, 0x2D, 2), (0x50, 0x6A, 0x69, 0x2D, 0),
                          (0x58, 0x6A, 0x6A, 0x2D, 0)]),
            (SUB_SON, 2, [(0x50, 0x5A, 0x49, 0x6D, 2), (0x58, 0x6A, 0x69, 0x6D, 0),
                          (0x50, 0x6A, 0x6A, 0x6D, 0)]),
        ]
        for sub, facing, expected in cases:
            h.calls.clear()
            h.put(SPR_SUBTYPE, sub)
            h.put(SPR_MISCA, facing)
            h.put(0x1A, 0x00)  # breathe phase 0
            h.put(SPR_FRAME, 0)
            h.run_jsl(self.labels["GoronCast_LongHook"], x=0, dbr=0x2C)
            self.assertIn("Sprite_DrawShadow", h.calls)
            got = h.oam_slots(len(expected))
            self.assertEqual(got, expected, f"Mismatch sub={sub} facing={facing}")

    def test_ow_subtype_selector_and_regression_preservation(self):
        h = self.make_h()
        h.put(0x10, 0x09)
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x36)

        # The unlisted Red Rock foreman beside the approach keeps subtype 0.
        h.put(SPR_SUBTYPE, 0)
        h.set_spr_pos(0x0D30, 0x0E30, slot=0)
        h.run_jsl(self.labels["Sprite_Goron_Prep"], x=0)
        self.assertEqual(h.get(SPR_SUBTYPE), 0)
        self.assertEqual(h.get(SPR_PROPS0) & 0x1F, 4)  # KalyxoGoron = 4 OAM slots
        self.assertEqual(h.get(GC_VRAM_STATE), 0x00)

        # 2) Verify populated OW $36 & SW $B0 cast resolution (within +-15 px tolerance)
        #    OW $36 (26,44) -> $0DA0,$0EC0 -> Sub 4 MM Kalyxo, facing 1, Role 7 GaroRumor (Sub 5 reserved exclusively for Darmani!)
        h.set_spr_pos(0x0DA4, 0x0EBC, slot=1)
        h.put(SPR_SUBTYPE + 1, 0)
        h.run_jsl(self.labels["Sprite_Goron_Prep"], x=1)
        self.assertEqual(h.get(SPR_SUBTYPE + 1), SUB_MM_KALYXO)
        self.assertEqual(h.get(SPR_MISCA + 1), 0x01)
        self.assertEqual(h.get(SPR_MISCB + 1), ROLE_GARO_RUMOR)
        self.assertEqual(h.get(GC_VRAM_STATE), 0x80)

        #    SW $B0 (48,12) -> $0300,$0CC0 -> Sub 5 Darmani Spirit, facing 0, Role 9 DarmaniSpirit
        h.put(GC_VRAM_STATE, 0x00)
        h.put(0x8A, 0xB0)
        h.set_spr_pos(0x0300, 0x0CC0, slot=6)
        h.put(SPR_STATE + 6, 0x09)
        h.put(SPR_SUBTYPE + 6, 0)
        h.put(SRAM_GORON_MASK, 0x00)
        h.run_jsl(self.labels["Sprite_Goron_Prep"], x=6)
        self.assertEqual(h.get(SPR_SUBTYPE + 6), SUB_DARMANI)
        self.assertEqual(h.get(SPR_MISCA + 6), 0x00)
        self.assertEqual(h.get(SPR_MISCB + 6), ROLE_DARMANI_SPIRIT)
        self.assertEqual(h.get(SPR_STATE + 6), 0x09)
        self.assertEqual(h.get(GC_VRAM_STATE), 0x80)
        h.put(0x8A, 0x36)

        #    SW $B0 (14,49) -> $00E0,$0F10 -> Sub 4 MM Kalyxo Sparring Trainer (Slot 1, frees Slot 3)
        h.put(GC_VRAM_STATE, 0x00)
        h.put(0x8A, 0xB0)
        h.set_spr_pos(0x00E0, 0x0F10, slot=4)
        h.put(SPR_SUBTYPE + 4, 0)
        h.run_jsl(self.labels["Sprite_Goron_Prep"], x=4)
        self.assertEqual(h.get(SPR_SUBTYPE + 4), SUB_MM_KALYXO)
        self.assertEqual(h.get(SPR_MISCB + 4), ROLE_PUNCH_TRAINER)
        self.assertEqual(h.get(GC_VRAM_STATE), 0x80)

        #    SW $B0 (38,47) -> $0260,$0EF0 -> Sub 7 Curled Boulder, Role 4 BoulderNap
        h.set_spr_pos(0x0260, 0x0EF0, slot=5)
        h.put(SPR_SUBTYPE + 5, 0)
        h.run_jsl(self.labels["Sprite_Goron_Prep"], x=5)
        self.assertEqual(h.get(SPR_SUBTYPE + 5), SUB_BOULDER)
        self.assertEqual(h.get(SPR_MISCB + 5), ROLE_BOULDER_NAP)
        self.assertEqual(h.get(SPR_PROPS0 + 5) & 0x1F, 8)
        self.assertEqual(h.get(GC_VRAM_STATE), 0x80)

        # 3) Explicit Subtype 2 PunchingGoron & WORLDFLAG=1 EonGoron preserve existing paths
        h.put(0x8A, 0x36)
        h.put(GC_VRAM_STATE, 0x00)
        h.put(SPR_SUBTYPE + 2, 2)
        h.run_jsl(self.labels["Sprite_Goron_Prep"], x=2)
        self.assertEqual(h.get(SPR_ACTION + 2), 0x06)
        self.assertEqual(h.get(SPR_PROPS0 + 2) & 0x1F, 5)
        self.assertEqual(h.get(GC_VRAM_STATE), 0x00)

        h.put(WORLDFLAG, 1)
        h.put(SPR_SUBTYPE + 3, 0)
        h.run_jsl(self.labels["Sprite_Goron_Prep"], x=3)
        self.assertEqual(h.get(SPR_PROPS0 + 3) & 0x1F, 2)
        self.assertEqual(h.get(GC_VRAM_STATE), 0x00)

    def test_proposal_staging_safeguards(self):
        # Strictly forbid writing inside live .yazeproj or Roms/
        for mod in (proposal, npc_stage):
            with self.assertRaises(RuntimeError):
                mod.validate_safe_write_target(Path("/tmp/Oracle-of-Secrets.yazeproj/rom"))
            with self.assertRaises(RuntimeError):
                mod.validate_safe_write_target(ROOT / "Roms" / "staged.sfc")
            with self.assertRaises(RuntimeError):
                mod.validate_safe_write_target(ROOT / "staged_out")
        kits_summary = proposal.verify_staged_kits_and_refs()
        self.assertIn("mc_mine_timber", kits_summary["kits"])
        self.assertIn("mc_deepwood_lava", kits_summary["kits"])
        self.assertIn("mc_earth_boulders", kits_summary["kits"])
        self.assertIn("mc_sandstone", kits_summary["kits"])
        self.assertEqual(set(proposal.GORON_CAVE_SCOPED_ROOMS) & set(proposal.ABYSS_VOLCANIC_EXCLUDED), set())
        self.assertEqual(set(proposal.SHRINE_ROOMS) & set(proposal.ABYSS_VOLCANIC_EXCLUDED), set())
        self.assertEqual(set(proposal.D6_ROOMS) & set(proposal.ABYSS_VOLCANIC_EXCLUDED), set())

    def test_ai_facing_idle_bob_and_solicited_dialogue(self):
        h = self.make_h()
        h.put(0x10, 0x09)
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x36)
        h.put(GC_VRAM_STATE, 0x01)
        h.put(GC_LAST_AREA, 0x36)
        h.put(self.labels["Slot1_ActiveOwner"], 0x03)
        h.put(SPR_STATE, 0x09)
        h.put16(CAM_X, 0x0100)
        h.put16(CAM_Y, 0x0100)
        h.set_spr_pos(0x0150, 0x0160, slot=0)
        h.talk_accept = True

        # Walk Link around Goron: right -> facing 1, left -> facing 2, below -> facing 0
        for sub, lx, ly, exp_face, exp_msg in [
            (SUB_ELDER, 0x0168, 0x0160, 1, 0x01B0),
            (SUB_MM_KALYXO, 0x0138, 0x0160, 2, 0x01B1),
            (SUB_DARMANI, 0x0150, 0x0178, 0, 0x01A7),
            (SUB_SON, 0x0150, 0x0178, 0, 0x01A8),
        ]:
            h.msg_log.clear()
            h.shadow_coords.clear()
            h.put(SPR_SUBTYPE, sub)
            h.put(0x1A, 0x20)  # breathe bob frame 1 ($20 >> 5 & 1 == 1)
            h.put(SPR_FRAME, 1)
            h.put16(LINK_X, lx)
            h.put16(LINK_Y, ly)
            h.run_jsl(self.labels["GoronCast_LongHook"], x=0, dbr=0x2C)
            self.assertEqual(h.get(SPR_MISCA), exp_face)
            self.assertEqual(h.msg_log, [exp_msg])
            # Grounded shadow coords at Sprite_DrawShadow stay at $0050,$0060 while body bobs -1px
            self.assertEqual(h.shadow_coords, [(0x0050, 0x0060)])
        self.assertEqual(h.oam_slots(1)[0][1], 0x59)  # SUB_SON Y0-6-1 = 0x60-7 = 0x59

    def test_curled_boulder_goron_full_lifecycle(self):
        """Subtype 7 Curled Boulder: rest -> approach shake + $4E dust -> pop awake -> talk -> recurl."""
        h = self.make_h()
        h.put(0x10, 0x09)
        h.put(0x1B, 0x00)
        h.put(0x8A, 0xB0)
        h.put(SPR_STATE, 0x09)
        h.put(SPR_SUBTYPE, SUB_BOULDER)
        h.put16(CAM_X, 0x0100)
        h.put16(CAM_Y, 0x0100)
        h.set_spr_pos(0x0150, 0x0160, slot=0)
        h.run_jsl(self.labels["Sprite_Goron_Prep"], x=0)
        h.put(SPR_MISCB, ROLE_BOULDER_NAP)
        h.put(GC_VRAM_STATE, 0x01)

        # 1) Link far away (100px): stays curled (Action 0) and draws 6-tile boulder ($4B..$6D)
        h.put16(LINK_X, 0x01B4)
        h.put16(LINK_Y, 0x0160)
        h.run_jsl(self.labels["Sprite_Goron_Long"], x=0)
        self.assertEqual(h.get(SPR_ACTION), 0x00)
        self.assertEqual([t[2] for t in h.oam_slots(6)], [0x4B, 0x4D, 0x5D, 0x6B, 0x6C, 0x6D])

        # 2) Link approaches within 32px -> triggers Action 1 (Shaking) + rumble SFX ($21)
        h.put16(LINK_X, 0x0170)
        h.put16(LINK_Y, 0x0160)
        h.run_jsl(self.labels["Sprite_Goron_Long"], x=0)
        self.assertEqual(h.get(SPR_ACTION), 0x01)
        self.assertEqual(h.get(SPR_MISCD), 18)
        self.assertEqual(h.get(0x012E), 0x21)

        # 3) During shaking: emits 6 boulder tiles (with +-1px shake) + 7th OAM dust puff CHR $4E,
        #    while grounded shadow remains exact ($0050, $0060)!
        h.shadow_coords.clear()
        h.run_jsl(self.labels["Sprite_Goron_Long"], x=0)
        slots = h.oam_slots(7)
        self.assertEqual([t[2] for t in slots], [0x4B, 0x4D, 0x5D, 0x6B, 0x6C, 0x6D, 0x4E])
        self.assertIn(slots[0][0], (0x4B, 0x4D))  # 0x4C +- 1px rattle
        self.assertEqual(h.shadow_coords, [(0x0050, 0x0060)])

        # 4) Advance remaining shake frames -> pops into Action 2 (Awake MM Kalyxo + pop SFX $20)
        for _ in range(18):
            h.run_jsl(self.labels["Sprite_Goron_Long"], x=0)
        self.assertEqual(h.get(SPR_ACTION), 0x02)
        self.assertEqual(h.get(0x012F), 0x20)

        # 5) Awake draws MM Kalyxo body ($43/$63/$45/$55/$65/$75) + dust puff while settling,
        #    faces Link right (1), and responds to solicited talk ($02BC <5 RockMeat, $01E1 fallback >=5)
        h.talk_accept = True
        h.put(SRAM_ROCK_MEAT, 2)
        h.run_jsl(self.labels["Sprite_Goron_Long"], x=0)
        self.assertEqual([t[2] for t in h.oam_slots(6)], [0x43, 0x63, 0x45, 0x55, 0x65, 0x75])
        self.assertEqual(h.get(SPR_MISCA), 1)
        self.assertEqual(h.msg_log[-1], 0x02BC)

        h.put(SRAM_ROCK_MEAT, 5)
        for _ in range(10):  # finish pop-settle timer
            h.run_jsl(self.labels["Sprite_Goron_Long"], x=0)
        self.assertEqual(h.msg_log[-1], 0x01E1)

        # 6) Link walks >= 84px away -> transitions to Action 3 (Recurling) -> returns to Action 0
        h.talk_accept = False
        h.put16(LINK_X, 0x01C0)
        h.run_jsl(self.labels["Sprite_Goron_Long"], x=0)
        self.assertEqual(h.get(SPR_ACTION), 0x03)
        for _ in range(14):
            h.run_jsl(self.labels["Sprite_Goron_Long"], x=0)
        self.assertEqual(h.get(SPR_ACTION), 0x00)

    def test_role_progress_dialogue_and_young_bounce(self):
        """All 8 Goron roles react to Mines-opened, RockMeat, GaroMaskOwned, and Gloves."""
        h = self.make_h()
        h.put(0x10, 0x09)
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x36)
        h.put(GC_VRAM_STATE, 0x01)
        h.put(GC_LAST_AREA, 0x36)
        h.put(self.labels["Slot1_ActiveOwner"], 0x03)
        h.put(SPR_STATE, 0x09)
        h.put16(CAM_X, 0x0100)
        h.put16(CAM_Y, 0x0100)
        h.set_spr_pos(0x0150, 0x0160, slot=0)
        h.put16(LINK_X, 0x0150)
        h.put16(LINK_Y, 0x0174)
        h.talk_accept = True

        # Village Elder: pre-mines $01E0 -> post-mines $01E4
        h.put(SPR_SUBTYPE, SUB_ELDER)
        h.put(SPR_MISCB, ROLE_VILLAGE_ELDER)
        h.put(SRAM_OW36_FLAG, 0x00)
        h.msg_log.clear()
        h.run_jsl(self.labels["GoronCast_LongHook"], x=0, dbr=0x2C)
        self.assertEqual(h.msg_log, [0x01E0])
        h.put(SRAM_OW36_FLAG, 0x20)
        h.msg_log.clear()
        h.run_jsl(self.labels["GoronCast_LongHook"], x=0, dbr=0x2C)
        self.assertEqual(h.msg_log, [0x01E4])

        # Outpost Camp Elder (same role, SW area $B8): own line pre-mines, shared $01E4 after
        h.put(0x8A, 0xB8)
        for ow_flag, exp_camp in ((0x00, 0x02BA), (0x20, 0x01E4)):
            h.put(SRAM_OW36_FLAG, ow_flag)
            h.msg_log.clear()
            h.run_jsl(self.labels["GoronCast_LongHook"], x=0, dbr=0x2C)
            self.assertEqual(h.msg_log, [exp_camp], f"camp elder ow36={ow_flag:#x}")
        h.put(0x8A, 0x36)

        # Young Goron: playful 2px bounce near Link + RockMeat reaction ($02BB -> $01E1 fallback)
        h.put(SPR_SUBTYPE, SUB_SON)
        h.put(SPR_MISCB, ROLE_YOUNG_GORON)
        h.put(0x1A, 0x10)  # ($10 >> 4) & 1 == 1 -> 2px hop
        h.put(SRAM_ROCK_MEAT, 1)
        h.msg_log.clear()
        h.run_jsl(self.labels["GoronCast_LongHook"], x=0, dbr=0x2C)
        self.assertEqual(h.get(SPR_MISCC), 0x02)
        self.assertEqual(h.msg_log, [0x02BB])
        h.put(SRAM_ROCK_MEAT, 5)
        h.msg_log.clear()
        h.run_jsl(self.labels["GoronCast_LongHook"], x=0, dbr=0x2C)
        self.assertEqual(h.msg_log, [0x01E1])

        # Garo-Rumor Scout (Sub 4): pre-mask $02BD -> post-GaroMaskOwned $01E4 (fallback)
        h.put(SPR_SUBTYPE, SUB_MM_KALYXO)
        h.put(SPR_MISCB, ROLE_GARO_RUMOR)
        h.put(SRAM_GARO_MASK, 0x00)
        h.msg_log.clear()
        h.run_jsl(self.labels["GoronCast_LongHook"], x=0, dbr=0x2C)
        self.assertEqual(h.msg_log, [0x02BD])
        h.put(SRAM_GARO_MASK, 0x01)
        h.msg_log.clear()
        h.run_jsl(self.labels["GoronCast_LongHook"], x=0, dbr=0x2C)
        self.assertEqual(h.msg_log, [0x01E4])

        # Rock-Meat Scouts (Cliffs & Shrine) + Desert Guide: own default line, fallback variant
        for role, sram_addr, pre_val, post_val, exp_pre, exp_post in [
            (ROLE_SCOUT_CLIFFS, SRAM_ROCK_MEAT, 0, 5, 0x02C0, 0x01E1),
            (ROLE_SCOUT_SHRINE, SRAM_ROCK_MEAT, 3, 5, 0x01B2, 0x01E1),
            (ROLE_DESERT_GUIDE, SRAM_OW36_FLAG, 0x00, 0x20, 0x02B9, 0x01E2),
        ]:
            h.put(SPR_SUBTYPE, SUB_MM_KALYXO)
            h.put(SPR_MISCB, role)
            h.put(sram_addr, pre_val)
            h.msg_log.clear()
            h.run_jsl(self.labels["GoronCast_LongHook"], x=0, dbr=0x2C)
            self.assertEqual(h.msg_log, [exp_pre], f"pre role={role}")
            h.put(sram_addr, post_val)
            h.msg_log.clear()
            h.run_jsl(self.labels["GoronCast_LongHook"], x=0, dbr=0x2C)
            self.assertEqual(h.msg_log, [exp_post], f"post role={role}")

        # Punching Trainer (Sub 2 OW role): Gloves=0 -> $02BE, Gloves=1 -> $02BF
        h.put(SPR_SUBTYPE, SUB_PUNCH)
        h.put(SPR_MISCB, ROLE_PUNCH_TRAINER)
        h.put(SRAM_GLOVES, 0)
        h.msg_log.clear()
        h.run_jsl(self.labels["GoronCast_PunchTalkHook"], x=0, dbr=0x2C)
        self.assertEqual(h.msg_log, [0x02BE])
        h.put(SRAM_GLOVES, 1)
        h.msg_log.clear()
        h.run_jsl(self.labels["GoronCast_PunchTalkHook"], x=0, dbr=0x2C)
        self.assertEqual(h.msg_log, [0x02BF])

    def test_foreman_talk_ignores_meat_and_legacy_gate_state(self):
        h = self.make_h()
        h.put(0x10, 0x09)
        h.put(0x8A, 0x36)
        h.put(SPR_STATE, 0x09)
        h.set_spr_pos(0x0D30, 0x0E30, slot=0)
        h.talk_accept = True
        for event, meat in ((0, 0), (0, 4), (0, 5), (0x20, 5)):
            with self.subTest(event=event, meat=meat):
                h.put(SRAM_OW36_FLAG, event)
                h.put(SRAM_ROCK_MEAT, meat)
                h.run_jsl(self.labels["Sprite_Goron_Prep"], x=0)
                self.assertEqual(h.get(SPR_ACTION), 2)
                for action in (0, 1, 2):
                    h.put(SPR_ACTION, action)
                    h.msg_log.clear()
                    h.run_jsl(self.labels["Sprite_Goron_Long"], x=0)
                    self.assertEqual(h.msg_log, [0x02B8])
                    self.assertEqual(h.get(0x04C6), 0)
                    self.assertEqual(h.get(SRAM_OW36_FLAG), event)
                    self.assertEqual(h.get(SRAM_ROCK_MEAT), meat)

    def test_lupo_5e_greatblade_and_55_singing_deterministic(self):
        """DW $5E north peak Goron (SprYH < 7) ALWAYS starts in Action 3; DW $55 ALWAYS starts in Action 4."""
        h = self.make_h()
        h.put(0x1B, 0x00)
        h.put(WORLDFLAG, 0x40)

        for rval in (0, 1):
            h.rand_val = rval
            # 1) DW $5E North Peak Greatblade Goron (41,5) -> world_y=$0650 (SprYH=$06 < $07)
            h.put(0x8A, 0x5E)
            h.put(SPR_SUBTYPE, 0x00)
            h.set_spr_pos(0x0E90, 0x0650, slot=0)
            h.run_jsl(self.labels["Sprite_Goron_Prep"], x=0)
            self.assertEqual(h.get(SPR_ACTION), 0x03, f"Lupo north Goron failed with rand={rval}")

            # 2) DW $55 Singing Goron must NEVER fall through into GetRandomInt
            h.put(0x8A, 0x55)
            h.put(SPR_SUBTYPE + 1, 0x00)
            h.set_spr_pos(0x0A40, 0x04E0, slot=1)
            h.run_jsl(self.labels["Sprite_Goron_Prep"], x=1)
            self.assertEqual(h.get(SPR_ACTION + 1), 0x04, f"Area $55 singing Goron failed with rand={rval}")

        # The untouched south Goron (26,56) still supports randomized Punch.
        h.rand_val = 1
        h.put(0x8A, 0x5E)
        h.put(SPR_SUBTYPE + 2, 0x00)
        h.set_spr_pos(0x0DA0, 0x0980, slot=2)
        h.run_jsl(self.labels["Sprite_Goron_Prep"], x=2)
        self.assertEqual(h.get(SPR_ACTION + 2), 0x05)

        for world_x, world_y in ((0x0CC0, 0x07D0), (0x0D50, 0x0880)):
            h.set_spr_pos(world_x, world_y, slot=2)
            h.run_jsl(self.labels["Sprite_Goron_Prep"], x=2)
            self.assertEqual(h.get(SPR_ACTION + 2), 0x03)

    def test_red_rock_roles_react_to_hammer_and_d6_clear(self):
        """Red Rock & Canyon elders/guides/foreman react to Hammer ($7EF34B) and D6 Clear ($7EF37A & $01)."""
        h = self.make_h()
        h.put(0x10, 0x09)
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x36)
        h.put(WORLDFLAG, 0x00)
        h.put(SPR_STATE, 0x09)
        h.put16(CAM_X, 0x0C80)
        h.put16(CAM_Y, 0x0DC0)
        h.set_spr_pos(0x0D00, 0x0E20, slot=0)
        h.put16(LINK_X, 0x0D00)
        h.put16(LINK_Y, 0x0E30)
        h.put(SRAM_OW36_FLAG, 0x20)
        h.talk_accept = True

        # Village Elder: Hammer=1 -> $01E1, Crystals=$01 -> $01E4.
        # Desert Guide shares those variants (fallback).
        for sub, role, exp_hammer, exp_clear in (
            (SUB_ELDER, ROLE_VILLAGE_ELDER, 0x01E1, 0x01E4),
            (SUB_MM_KALYXO, ROLE_DESERT_GUIDE, 0x01E1, 0x01E4),
        ):
            h.put(SPR_SUBTYPE, sub)
            h.put(SPR_MISCB, role)
            h.put(SRAM_CRYSTALS, 0x00)
            h.put(SRAM_HAMMER, 0x01)
            h.msg_log.clear()
            h.run_jsl(self.labels["GoronCast_LongHook"], x=0, dbr=0x2C)
            self.assertEqual(h.msg_log, [exp_hammer], f"hammer role={role}")

            h.put(SRAM_CRYSTALS, 0x01)
            h.msg_log.clear()
            h.run_jsl(self.labels["GoronCast_LongHook"], x=0, dbr=0x2C)
            self.assertEqual(h.msg_log, [exp_clear], f"d6 clear role={role}")

        # OW $36 Entrance Foreman in Action 2 (KalyxoGoron_MinesOpened, SprMiscD=0)
        h.put(SPR_SUBTYPE, 0x00)
        h.put(SPR_MISCB, 0x00)
        h.put(SPR_ACTION, 0x02)
        h.put(SPR_MISCD, 0x00)
        for ham, crys, expected in ((0, 0x00, 0x02B8), (1, 0x76, 0x01E1), (1, 0x77, 0x01E4)):
            h.put(SRAM_HAMMER, ham)
            h.put(SRAM_CRYSTALS, crys)
            h.msg_log.clear()
            h.run_jsl(self.labels["Sprite_Goron_Long"], x=0)
            self.assertEqual(h.msg_log, [expected])

    def test_d6_indoor_foreman_and_b2_crew_avoid_slot1_dma_and_track_progress(self):
        """D6 $98 Foreman and $D7 B2 crew use KalyxoGoron Slot 2 draw (no Slot 1 DMA) and react to Hammer/D6."""
        # 1) Room $98 Entry Shift Foreman (D6ChuActor_IsRoom=False, detected via GoronCast_IsD6CrewRoom)
        h98 = self.make_h()
        h98.d6_chu_room = False
        h98.put(0x10, 0x07)
        h98.put(0x1B, 0x01)
        h98.put(0xA1, 0x00)
        h98.put(0xA0, 0x98)
        h98.put(0x048F, 0x00)
        h98.put(0x048E, 0x98)
        h98.put(WORLDFLAG, 0x00)
        h98.put(SPR_STATE, 0x09)
        h98.put(SPR_SUBTYPE, 0x00)
        h98.put16(CAM_X, 0x1000)
        h98.put16(CAM_Y, 0x1200)
        h98.set_spr_pos(0x1170, 0x1390, slot=0)
        h98.put16(LINK_X, 0x1170)
        h98.put16(LINK_Y, 0x13A0)
        h98.talk_accept = True

        h98.run_jsl(self.labels["Sprite_Goron_Prep"], x=0)
        self.assertEqual(h98.get(GC_VRAM_STATE), 0x00)
        self.assertEqual(h98.get(SPR_PROPS0) & 0x1F, 0x04)

        for ham, crys, ticks, exp_bob, exp_msg in (
            (0, 0x76, 0x20, 1, 0x02C2),
            (1, 0x76, 0x10, 1, 0x01E1),
            (1, 0x77, 0x10, 0, 0x01E4),
        ):
            h98.put(SRAM_HAMMER, ham)
            h98.put(SRAM_CRYSTALS, crys)
            h98.put(0x1A, ticks)
            h98.msg_log.clear()
            h98.run_jsl(self.labels["Sprite_Goron_Long"], x=0)
            self.assertEqual(h98.get(GC_VRAM_STATE), 0x00)
            self.assertEqual(h98.get(SPR_FRAME), 0x00)
            self.assertEqual(h98.get(SPR_MISCC), exp_bob)
            self.assertEqual(h98.msg_log, [exp_msg])

        # 2) Room $D7 B2 Deep Rail Crew (D6ChuActor_IsRoom=True)
        hd7 = self.make_h()
        hd7.d6_chu_room = True
        hd7.put(0x10, 0x07)
        hd7.put(0x1B, 0x01)
        hd7.put(0xA1, 0x00)
        hd7.put(0xA0, 0xD7)
        hd7.put(0x048F, 0x00)
        hd7.put(0x048E, 0xD7)
        hd7.put(WORLDFLAG, 0x00)
        hd7.put(SPR_STATE, 0x09)
        hd7.put(SPR_SUBTYPE, 0x00)
        hd7.put16(CAM_X, 0x0E00)
        hd7.put16(CAM_Y, 0x1A00)
        hd7.set_spr_pos(0x0EC0, 0x1B10, slot=0)
        hd7.put16(LINK_X, 0x0EC0)
        hd7.put16(LINK_Y, 0x1B20)
        hd7.talk_accept = True

        hd7.run_jsl(self.labels["Sprite_Goron_Prep"], x=0)
        self.assertEqual(hd7.get(GC_VRAM_STATE), 0x00)
        self.assertEqual(hd7.get(SPR_STATE), 0x09)
        # The trapped Blast Veteran always says the approved rescue line $02C3;
        # hearing it frees him (D6CrewFlags bit3) with one chime.
        for ham, crys, exp_msg in ((0, 0x76, 0x02C3), (1, 0x76, 0x02C3), (1, 0x77, 0x02C3)):
            hd7.put(SRAM_HAMMER, ham)
            hd7.put(SRAM_CRYSTALS, crys)
            hd7.msg_log.clear()
            hd7.put(0x012F, 0x00)
            hd7.run_jsl(self.labels["Sprite_Goron_Long"], x=0)
            self.assertEqual(hd7.get(GC_VRAM_STATE), 0x00)
            self.assertEqual(hd7.msg_log, [exp_msg])
            self.assertEqual(hd7.get(D6_CREW_FLAGS), 0x08)
            self.assertEqual(hd7.get(0x012F), 0x1B if ham == 0 else 0x00)
        # Next load: he has left for the hub.
        hd7.put(SPR_STATE, 0x09)
        hd7.run_jsl(self.labels["Sprite_Goron_Prep"], x=0)
        self.assertEqual(hd7.get(SPR_STATE), 0x00)

    def test_d6_crew_rescue_hub_return_and_lever(self):
        """$98 Foreman marks bit0; returned crew appear per bit and stay silent; $87 Brakeman frees bit1; ch3 lever follows bit1."""
        def hub(sub, flags):
            h = self.make_h()
            for addr, val in ((0x10, 0x07), (0x1B, 0x01), (0xA1, 0x00), (0xA0, 0x98),
                              (0x048F, 0x00), (0x048E, 0x98), (WORLDFLAG, 0x00),
                              (SPR_STATE, 0x09), (SPR_SUBTYPE, sub), (D6_CREW_FLAGS, flags)):
                h.put(addr, val)
            h.put16(CAM_X, 0x1000)
            h.put16(CAM_Y, 0x1200)
            h.set_spr_pos(0x1170, 0x1390, slot=0)
            h.put16(LINK_X, 0x1170)
            h.put16(LINK_Y, 0x13A0)
            h.talk_accept = True
            h.run_jsl(self.labels["Sprite_Goron_Prep"], x=0)
            return h

        # Foreman (subtype 0) always present; his $02C2 records the briefing.
        h = hub(0x00, 0x00)
        self.assertEqual(h.get(SPR_STATE), 0x09)
        h.put(SRAM_CRYSTALS, 0x76)
        h.run_jsl(self.labels["Sprite_Goron_Long"], x=0)
        self.assertEqual(h.msg_log, [0x02C2])
        self.assertEqual(h.get(D6_CREW_FLAGS), 0x01)

        # Returned crew: absent until rescued, then present and silent.
        for sub, bit in ((0x04, 0x02), (0x06, 0x04), (0x02, 0x08)):
            self.assertEqual(hub(sub, 0x0F & ~bit).get(SPR_STATE), 0x00, hex(sub))
            h = hub(sub, bit)
            self.assertEqual(h.get(SPR_STATE), 0x09, hex(sub))
            h.run_jsl(self.labels["Sprite_Goron_Long"], x=0)
            self.assertEqual(h.msg_log, [])
            self.assertEqual(h.get(D6_CREW_FLAGS), bit)

        # $87 Quarry Brakeman and $B9 Lift Engineer: rescue sets their bits.
        for room, bit in ((0x87, 0x02), (0xB9, 0x04)):
            h = self.make_h()
            for addr, val in ((0x10, 0x07), (0x1B, 0x01), (0xA1, 0x00), (0xA0, room),
                              (0x048F, 0x00), (0x048E, room), (WORLDFLAG, 0x00),
                              (SPR_STATE, 0x09), (SPR_SUBTYPE, 0x00), (D6_CREW_FLAGS, 0x01)):
                h.put(addr, val)
            h.put16(CAM_X, 0x1000)
            h.put16(CAM_Y, 0x1200)
            h.set_spr_pos(0x1170, 0x1390, slot=0)
            h.put16(LINK_X, 0x1170)
            h.put16(LINK_Y, 0x13A0)
            h.talk_accept = True
            h.run_jsl(self.labels["Sprite_Goron_Prep"], x=0)
            self.assertEqual(h.get(SPR_STATE), 0x09)
            self.assertEqual(h.get(GC_VRAM_STATE), 0x00)
            h.run_jsl(self.labels["Sprite_Goron_Long"], x=0)
            self.assertEqual(h.msg_log, [0x02C3])
            self.assertEqual(h.get(D6_CREW_FLAGS), 0x01 | bit)
            h.run_jsl(self.labels["Sprite_Goron_Prep"], x=0)
            self.assertEqual(h.get(SPR_STATE), 0x00)

        # Hub lever ch3 in $98 follows bit1; other channels and rooms ignore it.
        for room, sub, flags, keep in ((0x98, 3, 0x00, 0), (0x98, 3, 0x02, 1),
                                       (0x98, 2, 0x00, 1), (0x87, 3, 0x00, 1)):
            h = self.make_h()
            h.put(0x048F, 0x00)
            h.put(0x048E, room)
            h.put(SPR_SUBTYPE, sub)
            h.put(D6_CREW_FLAGS, flags)
            h.run_jsl(self.labels["GoronCast_D6HubLeverVisible"], x=0)
            self.assertEqual(int(bool(h.cpu.c)), keep, (hex(room), sub, flags))

    def test_darmani_lens_reveal_and_song_of_healing(self):
        for button in ("Y", "X"):
            with self.subTest(ocarina=button):
                self.check_darmani_reward(button)

    def check_darmani_reward(self, button):
        h = self.make_h()
        h.put(0x10, 0x09)
        h.put(0x1B, 0x00)
        h.put(0x8A, 0xB0)
        h.put(0xEE, 0x00)
        h.put(SPR_SUBTYPE, 0x00)
        h.put(SPR_STATE, 0x09)
        h.put(SRAM_GORON_MASK, 0x00)
        h.put16(CAM_X, 0x0280)
        h.put16(CAM_Y, 0x0C40)
        h.set_spr_pos(0x0300, 0x0CC0, slot=0)  # SW $B1 NE Twin-Pillar Altar (48,12)

        h.run_jsl(self.labels["Sprite_Goron_Prep"], x=0)
        self.assertEqual(h.get(SPR_SUBTYPE), SUB_DARMANI)
        self.assertEqual(h.get(SPR_MISCB), ROLE_DARMANI_SPIRIT)
        self.assertEqual(h.get(SPR_ACTION), 0x00)
        h.put(GC_VRAM_STATE, 0x01)

        # 1) Unseen (Lens=0, even within 20px with Talk+Healing): no draw, no shadow, no solid, no talk, no mask grant
        h.put(LENS_ACTIVE, 0x00)
        h.put16(LINK_X, 0x0300)
        h.put16(LINK_Y, 0x0CD4)
        h.talk_accept = True
        h.put(0x02B2, 0x00)
        h.put(0x0202, 0x21 if button == "X" else 0x0D)  # Lens stays on Y for the X cast
        h.put(self.labels["ItemBindingButton"], 2 if button == "X" else 1)
        h.put(self.labels["ItemBindingLogical"], 0x0D)
        h.put(self.labels["ItemBindingAction"], 0x08)
        h.put(0x0303, 0x08)
        h.put(0x0304, 0x08)
        h.put(0x030F, 0x01)
        h.put(0xFE, 0x01)
        h.put(0x3A, 0x40)
        h.put(0x03F0, 0x80)
        h.put16(OAM, 0xDEAD)
        h.calls.clear()
        h.shadow_coords.clear()
        h.msg_log.clear()
        h.run_jsl(self.labels["GoronCast_LongHook"], x=0, dbr=0x2C)
        self.assertEqual(h.get(SPR_ACTION), 0x00)
        self.assertEqual(h.get16(OAM), 0xDEAD)
        self.assertEqual(h.shadow_coords, [])
        self.assertNotIn("Sprite_PlayerCantPassThrough", h.calls)
        self.assertEqual(h.msg_log, [])
        self.assertEqual(h.get(SRAM_GORON_MASK), 0x00)

        # 2) Lens ON outside 44px range -> stays unseen
        h.put(0xFE, 0x00)
        h.put(0x03F0, 0x00)
        h.put(LENS_ACTIVE, 0x01)
        h.put16(LINK_X, 0x0360)  # +96 px
        h.put16(LINK_Y, 0x0CC0)
        h.run_jsl(self.labels["GoronCast_LongHook"], x=0, dbr=0x2C)
        self.assertEqual(h.get(SPR_ACTION), 0x00)

        # 3) Lens ON within 20px -> latches Action 1 + reveal SFX $1B + poof
        h.put16(LINK_X, 0x0300)
        h.put16(LINK_Y, 0x0CD4)
        h.put(0x012F, 0x00)
        h.calls.clear()
        h.run_jsl(self.labels["GoronCast_LongHook"], x=0, dbr=0x2C)
        self.assertEqual(h.get(SPR_ACTION), 0x01)
        self.assertEqual(h.get(0x012F), 0x1B)
        self.assertIn("Sprite_SpawnPoofGarnish", h.calls)

        # 4) Turn Lens OFF (Pause Menu swap to Ocarina): stays manifested, draws 8 pieces + shadow, talks $02C1
        h.put(LENS_ACTIVE, 0x00)
        h.calls.clear()
        h.shadow_coords.clear()
        h.msg_log.clear()
        h.run_jsl(self.labels["GoronCast_LongHook"], x=0, dbr=0x2C)
        self.assertEqual(h.get(SPR_ACTION), 0x01)
        self.assertIn("Sprite_PlayerCantPassThrough", h.calls)
        self.assertEqual(len(h.shadow_coords), 1)
        self.assertEqual(len(h.oam_slots(8)), 8)
        self.assertEqual(h.oam_slots(1)[0][2], 0x46)  # GoronCast_PieceDarmani top 16x16
        self.assertEqual(h.msg_log, [0x02C1])

        # 5) Wolf Link ($02B2=3) Song of Healing is refused cleanly
        h.put(0x02B2, 0x03)
        h.put(0xFE, 0x01)
        h.put(0x03F0, 0x80)
        h.run_jsl(self.labels["GoronCast_LongHook"], x=0, dbr=0x2C)
        self.assertEqual(h.get(SRAM_GORON_MASK), 0x00)

        # 6) Human Link fresh Song of Healing -> grants GoronMaskOwned ($7EF466=1) + SFX + despawns Darmani
        h.put(0x02B2, 0x00)
        h.put(0xFE, 0x01)
        h.put(0x03F0, 0x80)
        h.put(0x012E, 0x00)
        h.put(0x012F, 0x00)
        h.calls.clear()
        h.run_jsl(self.labels["GoronCast_LongHook"], x=0, dbr=0x2C)
        self.assertEqual(h.get(SRAM_GORON_MASK), 0x01)
        self.assertEqual(h.get(0xFE), 0x00)
        self.assertEqual(h.get(SPR_STATE), 0x00)
        self.assertEqual(h.get(0x012E), 0x21)
        self.assertEqual(h.get(0x012F), 0x2D)
        self.assertIn("Sprite_SpawnPoofGarnish", h.calls)

        # 7) Re-prepping SW $B1 after owning Goron Mask hides Darmani immediately
        h.put(SPR_SUBTYPE, 0x00)
        h.put(SPR_STATE, 0x09)
        h.run_jsl(self.labels["Sprite_Goron_Prep"], x=0)
        self.assertEqual(h.get(SPR_STATE), 0x00)


class HotFloorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        asar = shutil.which("asar")
        if not asar:
            raise unittest.SkipTest("asar binary required")
        cls.lib = lakesnes_lib()
        with tempfile.TemporaryDirectory(prefix="oos-hotfloor-") as td_s:
            td = Path(td_s)
            asm, rom, sym = td / "hf.asm", td / "hf.sfc", td / "hf.sym"
            asm.write_text("""
lorom
incsrc "Dungeons/hot_floor.asm"
org $07DDCA
TileBehavior_SpikeFloor:
  LDA.w #$BEEF : STA.l $7F5700
  RTS
org $07FF00
Test_CallHotFloor:
  JSR TileBehavior_HotFloor
  RTL
""", encoding="utf-8")
            rom.write_bytes(bytearray(0x200000))
            res = subprocess.run(
                [asar, "--no-title-check", "-I" + str(ROOT), "--symbols=wla",
                 f"--symbols-path={sym}", str(asm), str(rom)],
                cwd=str(ROOT), capture_output=True, text=True, errors="replace",
            )
            assert res.returncode == 0, f"asar failed:\n{res.stdout}\n{res.stderr}"
            cls.rom = rom.read_bytes()
            cls.labels = parse_sym(sym)

    def test_hot_floor_goron_and_garo_safe_human_hurts(self):
        # Static vectors & sprite tile class checks
        vec_pc = lorom_pc(0x07D7D8 + 0xDE * 2)
        self.assertEqual(
            self.rom[vec_pc] | (self.rom[vec_pc + 1] << 8),
            self.labels["TileBehavior_HotFloor"] & 0xFFFF,
        )
        self.assertEqual(self.rom[lorom_pc(0x1DF6CF + 0xDE)], 0x00)

        if self.lib is None:
            self.skipTest("lakesnes not found")

        for mask_form, expected_dmg in ((0x0B, 0x0000), (0x08, 0x0000), (0x00, 0xBEEF)):
            h = Harness(self.lib, self.rom, self.labels)
            h.put(0x02B2, mask_form)
            h.put(0x5D, 0x00)
            h.put(0x35, 0x00)
            h.put16(0x7F5700, 0x0000)
            h.run_jsl(self.labels["Test_CallHotFloor"], m8=False, x8=False, dbr=0x07)
            self.assertFalse(h.cpu.mf, f"Mask ${mask_form:02X} leaked 8-bit M flag!")
            self.assertEqual(h.get16(0x7F5700), expected_dmg, f"Unexpected damage for mask ${mask_form:02X}")


if __name__ == "__main__":
    unittest.main()
