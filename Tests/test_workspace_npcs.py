#!/usr/bin/env python3
"""Asar + LakeSnes compiled 65816 tests for the 3 Master Art Workspace NPCs:
  1. Custom Green Great Fairy ($C8 — Sprites/NPCs/great_fairy.asm)
  2. GBC World Tingle ($22, WORLDFLAG!=0 — Sprites/NPCs/tingle.asm + gbc_tingle_gfx.asm)
  3. Minish Cap Punching Goron ($F2 Subtype 2 — Sprites/NPCs/goron.asm + punching_goron_gfx.asm)

Verifies:
  - Byte-exact 4BPP assets vs deterministic generators and embedded ROM bytes.
  - Hook safety & vanilla preservation ($C8 Subtype 0 -> $1DC21A, Tingle LW WORLDFLAG=0,
    Goron Subtype 0 LW/Eon/D6 Bombchu).
  - Custom Great Fairy OBJ5 aux3[$03] emerald palette sync without touching Mirror Shield
    ($7EC4B0), Subtype 1/2 custom blessing/event flow, 3-stage NMI DMA, and 6-tile mirrored
    29x48 OAM emission + 9-bit clipping.
  - GBC World Tingle WORLDFLAG=1 dispatch, 4-stage NMI DMA, sinusoidal SP1 Red Heart Balloon,
    all 5 poses with H-flipped hat swap, and 4-frame pop sparkles.
  - Minish Cap Punching Goron Subtype 2 prep/action-6 animation cycle (58f), 7-stage NMI DMA
    (preserving NightPoe $5EC0/$5EE0), and 2x2 LW SP4 OAM + rising rock dust ($E8/$EA).
  - End-to-end NMI tail-call chain from DekuBaba_NmiUpload -> GreatFairy -> GbcTingle -> PunchGoron.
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
import build_great_fairy_art as gfx_gf  # noqa: E402
import build_gbc_tingle_art as gfx_tingle  # noqa: E402
import build_punching_goron_art as gfx_goron  # noqa: E402

SPR_Y, SPR_X, SPR_YH, SPR_XH = 0x0D00, 0x0D10, 0x0D20, 0x0D30
SPR_ACTION, SPR_FRAME, SPR_MISCA, SPR_MISCB, SPR_GFX = 0x0D80, 0x0D90, 0x0DA0, 0x0DB0, 0x0DC0
SPR_STATE, SPR_SUBTYPE, SPR_HEIGHT = 0x0DD0, 0x0E30, 0x0F70
CAM_X, CAM_Y = 0x00E2, 0x00E8
OAM, OAM_HI = 0x0800, 0x0A20

WORLDFLAG = 0x7E0FFF
PALB_SPR5A = 0x7EC4A0
PALB_SPR5B = 0x7EC4B0
PAL_SPR5A = 0x7EC6A0

OBJ5_PAL_TAG, GF_PAL_SYNCED, GF_PAL_IND = 0x7F57E0, 0x7F57E1, 0x7F57E2
LASTSPRSET3 = 0x7EC2FF
UPINCSTEP = 0x0412
DB_VRAM_STATE = 0x7F57F2

AUX3_03_WORDS = (0x7FFF, 0x237E, 0x1175, 0x369E, 0x14A5, 0x1B71, 0x1E60)
GORON_OBJ5_WORDS = (0x7FFF, 0x1F5F, 0x1596, 0x369E, 0x14A5, 0x1237, 0x0000)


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
incsrc "Core/sram.asm"
incsrc "Core/structs.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

WORLDFLAG   = $7E0FFF
LASTSPRSET3 = $7EC2FF
PALB_SPR5A  = $7EC4A0
PAL_SPR5A   = $7EC6A0

; Stub targets for standalone assembly (intercepted by LakeSnes Harness)
Sprite_CheckActive = $30FE00
D6ChuActor_IsRoom = $30FE10
D6ChuActor_IsLoadedRoom = $30FE14
HeavySword_LupoGoronTalk = $30FE18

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

org $308000
incsrc "Core/sprite_new_table.asm"

org $328000
incsrc "Sprites/NPCs/punching_goron_gfx.asm"
incsrc "Sprites/NPCs/gbc_tingle_gfx.asm"
incsrc "Sprites/NPCs/great_fairy.asm"
incsrc "Sprites/Enemies/deku_baba.asm"

org $37F200
incsrc "Sprites/NPCs/tingle.asm"

org $2C8000
incsrc "Sprites/NPCs/goron.asm"
"""


def build_rom() -> tuple[bytes, dict[str, int], str]:
    asar = shutil.which("asar")
    if not asar:
        raise AssertionError("asar binary required")
    with tempfile.TemporaryDirectory(prefix="oos-ws-npcs-") as tmp:
        td = Path(tmp)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(HARNESS_ASM, encoding="utf-8")
        # Seed pre-patch vanilla bytes expected by great_fairy.asm & punching_goron_gfx.asm assertions
        buf = bytearray(0x200000)
        buf[lorom_pc(0x00E33A)] = 0x6B  # Bank $00 RTL trampoline
        buf[lorom_pc(0x00E772)] = 0x22  # Decompress_sprite_arbitrary (JSL GfxSheet_GetPtr_SprCA)
        buf[lorom_pc(0x00DFB8):lorom_pc(0x00DFBA)] = bytes([0x84, 0x0C])  # Do3To4Low16Bit (STY $0C)
        buf[lorom_pc(0x00DEFF)] = 0xAE  # Graphics_IncrementalVRAMUpload (LDX.w $0412)
        buf[lorom_pc(0x0DB080 + 0xC8)] = 0x04
        buf[lorom_pc(0x06BFF4):lorom_pc(0x06BFF9)] = bytes([0x22, 0x1A, 0xC2, 0x1D, 0x60])
        buf[lorom_pc(0x1DC5D0):lorom_pc(0x1DC5D4)] = bytes([0xA9, 0x00, 0xEB, 0xBD])
        rom.write_bytes(buf)
        res = subprocess.run(
            [asar, "--no-title-check", "-I" + str(ROOT), "--symbols=wla",
             f"--symbols-path={sym}", str(src), str(rom)],
            cwd=str(ROOT), capture_output=True, text=True, errors="replace",
        )
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        return rom.read_bytes(), parse_sym(sym), res.stdout + res.stderr


_LIB = None
_TMP = None


def lakesnes_lib():
    global _LIB, _TMP
    if _LIB is not None:
        return _LIB
    src = find_lakesnes()
    if src is None:
        return None
    _TMP = tempfile.TemporaryDirectory(prefix="oos-ws-lakesnes-")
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


class Harness:
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.stubs: dict[int, str] = {}
        self.rts_stubs: set[int] = set()
        self.handlers: dict[str, object] = {}
        self.calls: list[str] = []
        self.dma_transfers: list[tuple[int, int, int]] = []
        self.decomp_calls: list[tuple[int, int, int, int, int]] = []
        self.conv_calls: list[tuple[int, int, int, int, int, int]] = []
        self.inc_uploads: list[int] = []
        self.io: dict[int, int] = {}
        self.talk_accept = False
        self.d6_chu_room = False
        self.sfx2_log: list[int] = []
        self.msg_log: list[int] = []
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
                self.dma_transfers.append((vm, src, sz))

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

        def jump_table_local(h: "Harness") -> None:
            # Emulate ALTTP JumpTableLocal ($008781): stack has 24-bit return addr - 1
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

        def solicit_msg(h: "Harness") -> None:
            msg_id = (h.cpu.a & 0xFF) | ((h.cpu.y & 0xFF) << 8)
            if h.talk_accept:
                h.msg_log.append(msg_id)
                h.cpu.c = True
            else:
                h.cpu.c = False

        def sfx2(h: "Harness") -> None:
            h.sfx2_log.append(h.cpu.a & 0xFF)

        def d6_chu(h: "Harness") -> None:
            h.cpu.c = h.d6_chu_room

        def ret_zero_y(h: "Harness") -> None:
            h.cpu.y = 0

        def decomp_spr(h: "Harness") -> None:
            h.decomp_calls.append((
                h.cpu.y & 0xFF, h.get(0x00), h.get(0x01), h.get(0x02), h.cpu.db
            ))

        def conv_3to4(h: "Harness") -> None:
            h.conv_calls.append((
                h.cpu.a & 0xFFFF, h.cpu.x & 0xFFFF, h.cpu.y & 0xFFFF,
                h.get(0x02), h.get(0x05), h.cpu.db
            ))

        def inc_vram(h: "Harness") -> None:
            step = h.get(UPINCSTEP)
            if step < 0x10:
                h.put(0x19, 0x50 + step)
                h.put(0x0118, 0x00)
                h.put(0x0119, (step * 2) & 0xFF)
                h.put(UPINCSTEP, step + 1)
                h.inc_uploads.append(step)

        self.add_stub("Sprite_CheckActive", check_active)
        self.add_stub("Sprite_PrepOamCoord", prep_oam)
        self.add_stub("Sprite_OAM_AllocateDeferToPlayer", nop)
        self.add_stub("Sprite_DrawShadow", nop)
        self.add_stub("Sprite_PlayerCantPassThrough", nop)
        self.add_stub("Sprite_ShowSolicitedMessageIfPlayerFacing", solicit_msg)
        self.add_stub("Sound_SetSfx2PanLong", sfx2)
        self.add_stub("D6ChuActor_IsRoom", d6_chu)
        self.add_stub("D6ChuActor_IsLoadedRoom", d6_chu)
        self.add_stub("GetRandomInt", nop)
        self.add_stub("Sprite_IsBelowPlayer", ret_zero_y)
        self.add_stub("Sprite_IsToRightOfPlayer", ret_zero_y)
        self.add_stub("Sprite_ShowMessageUnconditional", nop)
        self.add_stub_addr(0x1DC21A, "Vanilla_BigFairy_Main", nop)
        self.add_stub_addr(0x06DC54, "Vanilla_Sprite_DrawShadow", nop)
        # Native 3BPP vanilla ALTTP loader stubs ($00E772/$00DFB8 return via RTS -> $00E33A RTL)
        self.add_stub_addr(0x00E772, "Decompress_sprite_arbitrary", decomp_spr)
        self.rts_stubs.add(0x00E772)
        self.add_stub_addr(0x00DFB8, "Do3To4Low16Bit", conv_3to4)
        self.rts_stubs.add(0x00DFB8)
        self.add_stub_addr(0x00DEFF, "Graphics_IncrementalVRAMUpload", inc_vram)
        # JumpTableLocal ($008781) custom direct-dispatch
        self.stubs[0x008781] = "JumpTableLocal"
        self.handlers["JumpTableLocal"] = jump_table_local

    def call_jsl(self, target: int, *, a: int = 0, x: int = 0, y: int = 0,
                 mf: bool = True, xf: bool = True, dbr: int = 0, max_ops: int = 50000) -> int:
        c = self.cpu
        c.e = False
        c.mf, c.xf = mf, xf
        c.a, c.x, c.y = a, x, y
        c.db, c.dp = dbr, 0
        c.sp = 0x1FF0
        # Push sentinel return address $7E:1FFF (3 bytes for RTL)
        sentinel = 0x7E1FFE
        self.ram[0x1FF0] = (sentinel >> 16) & 0xFF
        self.ram[0x1FEF] = (sentinel >> 8) & 0xFF
        self.ram[0x1FEE] = sentinel & 0xFF
        c.sp = 0x1FED
        c.k = (target >> 16) & 0xFF
        c.pc = target & 0xFFFF
        cycles = 0
        for _ in range(max_ops):
            pc24 = (c.k << 16) | c.pc
            if pc24 == 0x7E1FFF:
                return cycles
            if pc24 in self.stubs:
                name = self.stubs[pc24]
                self.calls.append(name)
                if name == "JumpTableLocal":
                    self.handlers[name](self)
                    continue
                self.handlers[name](self)
                # Return via RTL from stub
                cycles += self.lib.cpu_runOpcode(self.p)
                continue
            cycles += self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"call_jsl(${target:06X}) exceeded {max_ops} ops at ${c.k:02X}:{c.pc:04X}")

    def oam_entry(self, slot: int) -> tuple[int, int, int, int, int]:
        base = OAM + slot * 4
        return (
            self.ram[base],
            self.ram[base + 1],
            self.ram[base + 2],
            self.ram[base + 3],
            self.ram[OAM_HI + slot],
        )


class TestWorkspaceNpcs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rom, cls.labels, cls.log = build_rom()
        cls.lib = lakesnes_lib()
        if cls.lib is None:
            raise unittest.SkipTest("LakeSnes source tree not found")

    def make_harness(self) -> Harness:
        return Harness(self.lib, self.rom, self.labels)

    # ------------------------------------------------------------------
    # 1. Native 3BPP Asset Fidelity & Zero Custom NMI Streamers
    # ------------------------------------------------------------------
    def test_01_native_3bpp_assets_and_hooks_match_generators(self):
        # All 3 Master Workspace NPCs now live in native 3BPP sheets ($AC, $FA, $FB) —
        # ZERO custom NMI streamers, ZERO raw 4BPP GFX binaries in Bank $32!
        self.assertEqual(gfx_gf.main(["--check"]), 0)
        self.assertEqual(gfx_tingle.main(["--check"]), 0)
        self.assertEqual(gfx_goron.main(["--check"]), 0)
        for removed in (
            "GreatFairy_NmiUpload", "GreatFairy_GfxStart",
            "GbcTingle_NmiUpload", "GbcTingle_GfxStart",
            "PunchGoron_NmiUpload", "PunchGoron_GfxStart",
        ):
            self.assertNotIn(removed, self.labels)

        # Verify Great Fairy hooks
        self.assertEqual(self.rom[lorom_pc(0x0DB080 + 0xC8)], 0x08)
        self.assertEqual(self.rom[lorom_pc(0x06BFF4)], 0x22)  # JSL GreatFairy_Long
        self.assertEqual(self.rom[lorom_pc(0x06BFF8)], 0x60)  # RTS
        self.assertEqual(self.rom[lorom_pc(0x1DC5D0)], 0x22)  # JSL GreatFairy_DrawLong
        self.assertEqual(self.rom[lorom_pc(0x1DC5D4)], 0x60)  # RTS

    # ------------------------------------------------------------------
    # 2. Custom Green Great Fairy ($C8 — Native 3BPP Sheet $AC / spr39)
    # ------------------------------------------------------------------
    def test_02_great_fairy_vanilla_preservation_and_emerald_palette_sync(self):
        h = self.make_harness()
        h.put(0x1B, 1)  # Indoors
        h.put(0xA0, 0x08)  # Room $008 (fairy_fountain_1)
        h.put(0xA1, 0x00)
        # Seed sentinel into Mirror Shield PALB_SPR5B ($7EC4B0) to verify ZERO clobber
        h.put16(PALB_SPR5B, 0x7B13)
        h.put16(PALB_SPR5B + 8, 0x373C)

        h.call_jsl(h.addr("GreatFairy_Long"), x=0)
        # Dispatched to vanilla BigFairy_Main for Subtype 0
        self.assertIn("Vanilla_BigFairy_Main", h.calls)
        # Synced all 7 OBJ5 emerald words to BOTH PALB_SPR5A+2 and PAL_SPR5A+2 + INC $15
        for i, w in enumerate(AUX3_03_WORDS):
            self.assertEqual(h.get16(PALB_SPR5A + 2 + i * 2), w)
            self.assertEqual(h.get16(PAL_SPR5A + 2 + i * 2), w)
        self.assertEqual(h.get(0x15), 1)
        self.assertEqual(h.get(GF_PAL_SYNCED), 0x08)
        self.assertEqual(h.get(GF_PAL_IND), 0x80)
        # Mirror Shield high-half untouched!
        self.assertEqual(h.get16(PALB_SPR5B), 0x7B13)
        self.assertEqual(h.get16(PALB_SPR5B + 8), 0x373C)

        # Second call in same room does NOT re-increment NMICGRAM
        h.call_jsl(h.addr("GreatFairy_Long"), x=0)
        self.assertEqual(h.get(0x15), 1)

        # Transition to Room $115 re-syncs palette cleanly
        h.put(0xA0, 0x15)
        h.put(0xA1, 0x01)
        h.call_jsl(h.addr("GreatFairy_Long"), x=0)
        self.assertEqual(h.get(0x15), 2)
        self.assertEqual(h.get(GF_PAL_SYNCED), 0x15)
        self.assertEqual(h.get(GF_PAL_IND), 0x81)

    def test_03_great_fairy_custom_subtypes_and_draw_6_mirrored_tiles(self):
        h = self.make_harness()
        h.put(0x1B, 1)
        h.put(0xA0, 0x15)
        h.put(0xA1, 0x01)
        h.put(SPR_STATE, 0x09)
        h.put(SPR_SUBTYPE, 0x01)  # Custom Blessing subtype
        h.put(0x7EF36C, 0x50)     # Max HP = 10 hearts
        h.put(0x7EF36D, 0x10)     # Low HP = 2 hearts
        h.put(0x7EF36E, 0x10)     # Low Magic
        h.put(0x7EF372, 0x20)     # Pending fill
        h.set_spr_pos(120, 100)
        h.put(SPR_HEIGHT, 16)
        h.talk_accept = True

        # Draws immediately on Frame 1 from native 3BPP Slot 2 (spr39/$AC) with 0 NMI wait!
        h.call_jsl(h.addr("GreatFairy_Long"), x=0)
        self.assertNotIn("Vanilla_BigFairy_Main", h.calls)
        self.assertEqual(h.msg_log, [0x015A])
        self.assertEqual(h.get(0x7EF36D), 0x50)  # Full HP restored
        self.assertEqual(h.get(0x7EF372), 0x00)
        self.assertEqual(h.get(0x7EF36E), 0x80)  # Full Magic restored
        self.assertEqual(h.sfx2_log, [0x31])
        self.assertEqual(h.get(SPR_ACTION), 1)
        # Clean 2x 8x8 shadow replaces vanilla $06DC54 (avoids indoor $7C/$7D bleed & priority flicker)
        self.assertNotIn("Vanilla_Sprite_DrawShadow", h.calls)

        # Verify 6 mirrored 16x16 body tiles ($8A/$8C/$8E in spr39/$AC) + 2x 8x8 ground shadow ($6C/$6D)
        expected_y = [100 - 16 - 24, 100 - 16 - 8, 100 - 16 + 8]
        expected_chr = [0x8A, 0x8C, 0x8E]
        for row in range(3):
            lx, ly, lchr, lprop, lhi = h.oam_entry(row * 2)
            rx, ry, rchr, rprop, rhi = h.oam_entry(row * 2 + 1)
            self.assertEqual((lx, ly, lchr, lprop, lhi), (114, expected_y[row], expected_chr[row], 0x2B, 0x02))
            self.assertEqual((rx, ry, rchr, rprop, rhi), (127, expected_y[row], expected_chr[row], 0x6B, 0x02))
        self.assertEqual(h.oam_entry(6), (120, 110, 0x6C, 0x28, 0x00))
        self.assertEqual(h.oam_entry(7), (128, 110, 0x6D, 0x28, 0x00))

        # Verify Frame 1 selects $AA/$AC/$AE AND negative hover bob ($1A=$28 -> idx 5 -> -2px) sign-extends properly
        h.put(SPR_GFX, 0x02)
        h.put(0x1A, 0x28)  # ($28 >> 3) & 7 = 5 -> hover_bob[5] = -2 ($FE)
        h.call_jsl(h.addr("GreatFairy_DrawLong"), x=0)
        self.assertEqual([h.oam_entry(r * 2)[2] for r in range(3)], [0xAA, 0xAC, 0xAE])
        self.assertEqual(h.oam_entry(0)[1], 100 - 16 - 2 - 24)  # 58 (NOT hidden $F0!)

        # Verify 9-bit left-edge X clipping: SprX = 2 -> Left tile X = -4 ($FC, HI=$03), Right tile X = +9 (HI=$02)
        h.set_spr_pos(2, 100)
        h.put(0x1A, 0x00)
        h.call_jsl(h.addr("GreatFairy_DrawLong"), x=0)
        self.assertEqual(h.oam_entry(0)[0], 0xFC)
        self.assertEqual(h.oam_entry(0)[4], 0x03)
        self.assertEqual(h.oam_entry(1)[0], 9)
        self.assertEqual(h.oam_entry(1)[4], 0x02)
        h.set_spr_pos(120, 100)

        # Verify Subtype 2 latches SprMiscB=1
        h.put(SPR_SUBTYPE, 0x02)
        h.put(SPR_MISCB, 0x00)
        h.call_jsl(h.addr("GreatFairy_Long"), x=0)
        self.assertEqual(h.get(SPR_MISCB), 0x01)

    def test_04_workspace_npcs_zero_custom_nmi_dma(self):
        # All 3 Workspace NPCs use native 3BPP (spr39/$AC + $FA/$FB via vanilla $00DEFF);
        # DekuBaba_NmiUpload exits cleanly with 0 DMAs when DekuBaba is idle!
        h = self.make_harness()
        h.put(0x10, 0x09)
        h.put16(0x0ADC, 0x3456)
        h.put(DB_VRAM_STATE, 0x00)
        h.call_jsl(h.addr("DekuBaba_NmiUpload"), mf=True, xf=False)
        self.assertEqual(h.dma_transfers, [])

    # ------------------------------------------------------------------
    # 3. GBC World Tingle ($22 — Native 3BPP Sheet $FB / spr $88)
    # ------------------------------------------------------------------
    def test_05_tingle_light_world_regression_and_gbc_world_dispatch(self):
        # Light World (WORLDFLAG = 0): native Tingle draw untouched, LASTSPRSET3 & OBJ5 untouched
        h = self.make_harness()
        h.put(WORLDFLAG, 0x00)
        h.put(SPR_STATE, 0x00)  # inactive so only Draw runs
        h.set_spr_pos(100, 96)
        h.call_jsl(h.addr("Sprite_Tingle_Long"), x=0)
        self.assertEqual(h.decomp_calls, [])
        self.assertEqual(h.get(OBJ5_PAL_TAG), 0x00)
        # Native Tingle draws $E6/$C6 with prop $3B
        chrs = {h.oam_entry(0)[2], h.oam_entry(1)[2]}
        self.assertEqual(chrs, {0xC6, 0xE6})
        self.assertEqual(h.oam_entry(0)[3], 0x3B)

        # Eon Abyss / GBC World (WORLDFLAG = $40): waits during transition ($11 != 0)
        h2 = self.make_harness()
        h2.put(WORLDFLAG, 0x40)
        h2.put(0x8A, 0x5B)  # Eon Abyss map
        h2.put(0x11, 0x02)  # Mid-transition
        h2.put16(PALB_SPR5B, 0x7B13)  # Mirror Shield sentinel
        h2.set_spr_pos(100, 96)
        h2.call_jsl(h2.addr("Sprite_Tingle_Long"), x=0)
        self.assertEqual(h2.decomp_calls, [])
        self.assertEqual(h2.get(LASTSPRSET3), 0x00)

        # Steady gameplay ($11 == 0): decompresses $88 ($FB) -> $7E7800 -> $7F1800 & queues chunk $0C!
        h2.put(0x11, 0x00)
        h2.call_jsl(h2.addr("Sprite_Tingle_Long"), x=0)
        self.assertEqual(h2.decomp_calls, [(0x88, 0x00, 0x78, 0x7E, 0x00)])
        self.assertEqual(h2.conv_calls, [(0x7800, 0x1800, 0x0040, 0x7E, 0x7E, 0x00)])
        self.assertEqual(h2.get(LASTSPRSET3), 0x88)
        self.assertEqual(h2.get(UPINCSTEP), 0x0D)
        self.assertEqual(h2.get(0x19), 0x5C)
        self.assertEqual(h2.get(OBJ5_PAL_TAG), 0x01)
        for i, w in enumerate(AUX3_03_WORDS):
            self.assertEqual(h2.get16(PALB_SPR5A + 2 + i * 2), w)
        self.assertEqual(h2.get16(PALB_SPR5B), 0x7B13)  # Mirror Shield untouched!

        # Same-frame re-entrancy guard ($19 != 0 must NOT advance $0412 or skip chunk!)
        h2.call_jsl(h2.addr("GbcTingle_EnsureVram"), x=0)
        self.assertEqual(h2.get(UPINCSTEP), 0x0D)
        self.assertEqual(h2.inc_uploads, [0x0C])

        # Finish remaining 3 vanilla VBlank chunks ($0D, $0E, $0F -> $10)
        for _ in range(3):
            h2.put(0x19, 0x00)  # VBlank flushed previous chunk
            h2.call_jsl(h2.addr("GbcTingle_EnsureVram"), x=0)
        self.assertEqual(h2.inc_uploads, [0x0C, 0x0D, 0x0E, 0x0F])
        self.assertEqual(h2.get(UPINCSTEP), 0x10)
        self.assertEqual(h2.get(0x19), 0x5F)
        # While final chunk $19 is still pending VBlank, Draw skips cleanly
        h2.put(OAM + 2, 0x00)
        h2.call_jsl(h2.addr("GbcTingle_Draw"), x=0)
        self.assertEqual(h2.get(OAM + 2), 0x00)

        # Final VBlank completes ($19 = 0) -> Test Cheer + Sparkle (Action 3) and Balloon bob!
        h2.put(0x19, 0x00)
        h2.put(SPR_ACTION, 0x03)
        h2.put(0x1A, 0x10)  # bob idx = 4 -> -2 px
        h2.call_jsl(h2.addr("GbcTingle_Draw"), x=0)
        # Slot 0: Red Heart Balloon ($E0, SP1 $23) at (102, 96-26-2 = 68)
        self.assertEqual(h2.oam_entry(0), (102, 68, 0xE0, 0x23, 0x02))
        # Slot 1: Cheer body ($CA, OBJ5 $2B) at (100, 96)
        self.assertEqual(h2.oam_entry(1), (100, 96, 0xCA, 0x2B, 0x02))
        # Slots 2 & 3: Cheer hat ($F2/$F3, 8x8, OBJ5 $2B) at y=88
        self.assertEqual(h2.oam_entry(2), (100, 88, 0xF2, 0x2B, 0x00))
        self.assertEqual(h2.oam_entry(3), (108, 88, 0xF3, 0x2B, 0x00))
        # Slot 4: Sparkle ($E6/$E7/$F6/$F7, 8x8, OBJ5 $2B)
        self.assertIn(h2.oam_entry(4)[2], (0xE6, 0xE7, 0xF6, 0xF7))
        self.assertEqual(h2.oam_entry(4)[3], 0x2B)

        # Test Right Walk (Action 1): H-flipped ($6B) swaps hat L/R order ($E5 left, $E4 right)
        h2.put(SPR_ACTION, 0x01)
        h2.put(0x1A, 0x00)
        h2.call_jsl(h2.addr("GbcTingle_Draw"), x=0)
        self.assertEqual(h2.oam_entry(1)[2:4], (0xCC, 0x6B))
        self.assertEqual(h2.oam_entry(2)[2:4], (0xE5, 0x6B))
        self.assertEqual(h2.oam_entry(3)[2:4], (0xE4, 0x6B))

    # ------------------------------------------------------------------
    # 4. Minish Cap Punching Goron ($F2 Subtype 2 — Native 3BPP Sheet $FA / spr $87)
    # ------------------------------------------------------------------
    def test_06_goron_existing_regression_safety(self):
        # Kalyxo Goron (sub=0, WORLDFLAG=0) draws native $8C/$AC, never loads $FA
        h = self.make_harness()
        h.put(WORLDFLAG, 0x00)
        h.put(SPR_SUBTYPE, 0x00)
        h.set_spr_pos(112, 112)
        h.call_jsl(h.addr("Sprite_Goron_Long"), x=0)
        self.assertEqual(h.decomp_calls, [])
        self.assertEqual(h.get(OBJ5_PAL_TAG), 0x00)
        self.assertEqual({h.oam_entry(i)[2] for i in range(4)}, {0x8C, 0xAC})

        # Eon Abyss Goron (sub=0, WORLDFLAG=$40) draws native Eon $8C, never loads $FA
        h2 = self.make_harness()
        h2.put(WORLDFLAG, 0x40)
        h2.put(SPR_SUBTYPE, 0x00)
        h2.set_spr_pos(112, 112)
        h2.call_jsl(h2.addr("Sprite_Goron_Long"), x=0)
        self.assertEqual(h2.decomp_calls, [])
        self.assertEqual(h2.oam_entry(0)[2], 0x8C)

        # D6 Bombchu room guard overrides subtype cleanly
        h3 = self.make_harness()
        h3.d6_chu_room = True
        h3.put(SPR_SUBTYPE, 0x02)
        h3.set_spr_pos(112, 112)
        h3.call_jsl(h3.addr("Sprite_Goron_Long"), x=0)
        self.assertEqual(h3.decomp_calls, [])

    def test_07_punching_goron_subtype2_cycle_draw_and_native_3bpp(self):
        h = self.make_harness()
        h.put(WORLDFLAG, 0x00)
        h.put(0x8A, 0x36)  # Goron Mines approach
        h.put(SPR_SUBTYPE, 0x02)
        h.put(SPR_STATE, 0x09)
        h.put16(PALB_SPR5B, 0x7B13)  # Mirror Shield sentinel
        h.set_spr_pos(128, 120)

        # Prep sets Action=6, syncs 7/7 lossless Goron OBJ5 pal, decompresses $87 ($FA), queues $0C
        h.call_jsl(h.addr("Sprite_Goron_Prep"), x=0)
        self.assertEqual(h.get(SPR_ACTION), 0x06)
        self.assertEqual(h.decomp_calls, [(0x87, 0x00, 0x78, 0x7E, 0x00)])
        self.assertEqual(h.conv_calls, [(0x7800, 0x1800, 0x0040, 0x7E, 0x7E, 0x00)])
        self.assertEqual(h.get(LASTSPRSET3), 0x87)
        self.assertEqual(h.get(UPINCSTEP), 0x0D)
        self.assertEqual(h.get(OBJ5_PAL_TAG), 0x02)
        for i, w in enumerate(GORON_OBJ5_WORDS):
            self.assertEqual(h.get16(PALB_SPR5A + 2 + i * 2), w)
            self.assertEqual(h.get16(PAL_SPR5A + 2 + i * 2), w)
        self.assertEqual(h.get16(PALB_SPR5B), 0x7B13)  # Mirror Shield untouched!

        # Finish remaining 3 vanilla chunks via Sprite_Goron_Long (which calls EnsureVram TWICE per
        # frame — proves $19 guard ensures strictly 1 chunk/frame with zero skipped chunks!)
        for _ in range(3):
            h.put(0x19, 0x00)
            h.call_jsl(h.addr("Sprite_Goron_Long"), x=0)
        self.assertEqual(h.inc_uploads, [0x0C, 0x0D, 0x0E, 0x0F])
        self.assertEqual(h.get(UPINCSTEP), 0x10)
        h.put(0x19, 0x00)  # Final VBlank done

        # Verify full 58-frame punch rhythm + OAM tile output for F0, F1, F2, F3 (Dust A & B)
        h.put(SPR_MISCA, 0)
        seen_frames = set()
        for _ in range(58):
            h.call_jsl(h.addr("PunchGoron_TickAnim"), x=0)
            seen_frames.add(h.get(SPR_FRAME))
        self.assertEqual(seen_frames, {0, 1, 2, 3})
        self.assertEqual(h.get(SPR_MISCA), 0)  # Wrapped cleanly at 58

        # Check F1 (Wind-Up $C8-$CE), F2 (Smash $E0-$E6), F3 Dust A ($E8) & Dust B ($EA), OBJ5 $2B
        h.put(SPR_FRAME, 1)
        h.call_jsl(h.addr("PunchGoron_Draw"), x=0)
        self.assertEqual([h.oam_entry(i)[2] for i in range(4)], [0xC8, 0xCA, 0xCC, 0xCE])
        self.assertTrue(all(h.oam_entry(i)[3] == 0x2B for i in range(4)))

        h.put(SPR_FRAME, 2)
        h.call_jsl(h.addr("PunchGoron_Draw"), x=0)
        self.assertEqual([h.oam_entry(i)[2] for i in range(4)], [0xE0, 0xE2, 0xE4, 0xE6])

        h.put(SPR_FRAME, 3)
        h.put(SPR_MISCA, 48)  # Dust A ($E8)
        h.call_jsl(h.addr("PunchGoron_Draw"), x=0)
        self.assertEqual(h.oam_entry(4), (128 + 14, 120 - 14, 0xE8, 0x2B, 0x02))

        h.put(SPR_MISCA, 54)  # Dust B ($EA) drifted up-right
        h.call_jsl(h.addr("PunchGoron_Draw"), x=0)
        self.assertEqual(h.oam_entry(4), (128 + 18, 120 - 18, 0xEA, 0x2B, 0x02))

    def test_08_per_variant_oam_slot_trims_for_goron_and_tingle(self):
        SPR_NBROAM = 0x0E40
        # Tingle LW -> 2 slots, DW -> 5 slots (preserving top 3 flags $80)
        h = self.make_harness()
        h.put(SPR_NBROAM, 0x85)
        h.put(WORLDFLAG, 0x00)
        h.call_jsl(h.addr("Sprite_Tingle_Prep"), x=0)
        self.assertEqual(h.get(SPR_NBROAM), 0x82)

        h.put(SPR_NBROAM, 0x85)
        h.put(WORLDFLAG, 0x40)
        h.call_jsl(h.addr("Sprite_Tingle_Prep"), x=0)
        self.assertEqual(h.get(SPR_NBROAM), 0x85)

        # Goron: Eon (DW) -> 2, Kalyxo (LW) -> 4, D6 Bombchu -> 4, PunchingGoron (Sub 2) -> 5
        h.put(SPR_NBROAM, 0x85)
        h.put(SPR_SUBTYPE, 0x00)
        h.put(WORLDFLAG, 0x40)
        h.call_jsl(h.addr("Sprite_Goron_Prep"), x=0)
        self.assertEqual(h.get(SPR_NBROAM), 0x82)

        h.put(SPR_NBROAM, 0x85)
        h.put(WORLDFLAG, 0x00)
        h.call_jsl(h.addr("Sprite_Goron_Prep"), x=0)
        self.assertEqual(h.get(SPR_NBROAM), 0x84)

        h.put(SPR_NBROAM, 0x85)
        h.d6_chu_room = True
        h.call_jsl(h.addr("Sprite_Goron_Prep"), x=0)
        self.assertEqual(h.get(SPR_NBROAM), 0x84)
        h.d6_chu_room = False

        h.put(SPR_NBROAM, 0x85)
        h.put(SPR_SUBTYPE, 0x02)
        h.call_jsl(h.addr("Sprite_Goron_Prep"), x=0)
        self.assertEqual(h.get(SPR_NBROAM), 0x85)


if __name__ == "__main__":
    unittest.main()
