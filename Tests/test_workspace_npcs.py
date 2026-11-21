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

GF_VRAM_STATE, GF_LAST_AREA, GF_LAST_IND, GF_PAL_SYNCED = 0x7F57E0, 0x7F57E1, 0x7F57E2, 0x7F57E3
GT_VRAM_STATE, GT_LAST_AREA, GT_LAST_IND = 0x7F57E4, 0x7F57E5, 0x7F57E6
PG_VRAM_STATE, PG_LAST_AREA, PG_LAST_IND = 0x7F57E7, 0x7F57E8, 0x7F57E9
DB_VRAM_STATE = 0x7F57F2

AUX3_03_WORDS = (0x7FFF, 0x237E, 0x1175, 0x369E, 0x14A5, 0x1B71, 0x1E60)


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
!DISABLE_ITEMS = 0
!SPECIAL_OVERWORLD_NATIVE = 0
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"
incsrc "Core/sram.asm"
incsrc "Core/structs.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

WORLDFLAG  = $7E0FFF
PALB_SPR5A = $7EC4A0
PAL_SPR5A  = $7EC6A0

; Stub targets for standalone assembly (intercepted by LakeSnes Harness)
Sprite_CheckActive = $30FE00
D6ChuActor_IsRoom = $30FE10
D6ChuActor_IsLoadedRoom = $30FE14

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
        # Seed pre-patch vanilla bytes expected by great_fairy.asm assertions
        buf = bytearray(0x200000)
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
        self.handlers: dict[str, object] = {}
        self.calls: list[str] = []
        self.dma_transfers: list[tuple[int, int, int]] = []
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
            return 0x6B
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
    # 1. Asset & ROM Byte Fidelity
    # ------------------------------------------------------------------
    def test_01_4bpp_assets_and_hooks_match_generators(self):
        gf_bytes = gfx_gf.build_bytes()
        gt_bytes = gfx_tingle.build_bytes()
        pg_bytes = gfx_goron.build_bytes()
        self.assertEqual(len(gf_bytes), 768)
        self.assertEqual(len(gt_bytes), 1024)
        self.assertEqual(len(pg_bytes), 1792)

        gf_pc = lorom_pc(self.labels["GreatFairy_GfxStart"])
        gt_pc = lorom_pc(self.labels["GbcTingle_GfxStart"])
        pg_pc = lorom_pc(self.labels["PunchGoron_GfxStart"])
        self.assertEqual(self.rom[gf_pc:gf_pc + 768], gf_bytes)
        self.assertEqual(self.rom[gt_pc:gt_pc + 1024], gt_bytes)
        self.assertEqual(self.rom[pg_pc:pg_pc + 1792], pg_bytes)

        # Verify Great Fairy hooks
        self.assertEqual(self.rom[lorom_pc(0x0DB080 + 0xC8)], 0x08)
        self.assertEqual(self.rom[lorom_pc(0x06BFF4)], 0x22)  # JSL GreatFairy_Long
        self.assertEqual(self.rom[lorom_pc(0x06BFF8)], 0x60)  # RTS
        self.assertEqual(self.rom[lorom_pc(0x1DC5D0)], 0x22)  # JSL GreatFairy_DrawLong
        self.assertEqual(self.rom[lorom_pc(0x1DC5D4)], 0x60)  # RTS

    # ------------------------------------------------------------------
    # 2. Custom Green Great Fairy ($C8)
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
        # Armed 3-stage NMI upload
        self.assertEqual(h.get(GF_VRAM_STATE), 0x80)
        # Synced all 7 OBJ5 emerald words to BOTH PALB_SPR5A+2 and PAL_SPR5A+2 + INC $15
        for i, w in enumerate(AUX3_03_WORDS):
            self.assertEqual(h.get16(PALB_SPR5A + 2 + i * 2), w)
            self.assertEqual(h.get16(PAL_SPR5A + 2 + i * 2), w)
        self.assertEqual(h.get(0x15), 1)
        # Mirror Shield high-half untouched!
        self.assertEqual(h.get16(PALB_SPR5B), 0x7B13)
        self.assertEqual(h.get16(PALB_SPR5B + 8), 0x373C)

        # Second call in same room does NOT re-increment NMICGRAM
        h.call_jsl(h.addr("GreatFairy_Long"), x=0)
        self.assertEqual(h.get(0x15), 1)

        # Transition to Room $115 re-arms VRAM and re-syncs palette
        h.put(0xA0, 0x15)
        h.put(0xA1, 0x01)
        h.call_jsl(h.addr("GreatFairy_Long"), x=0)
        self.assertEqual(h.get(GF_VRAM_STATE), 0x80)
        self.assertEqual(h.get(0x15), 2)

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
        h.put(GF_VRAM_STATE, 0x01)
        h.put(GF_LAST_AREA, 0x15)
        h.put(GF_LAST_IND, 0x81)
        h.talk_accept = True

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

        # Verify 6 mirrored 16x16 body tiles + 2x 8x8 ground shadow tiles ($6C/$6D, Prio 2 $28)
        expected_y = [100 - 16 - 24, 100 - 16 - 8, 100 - 16 + 8]
        expected_chr = [0x80, 0x82, 0x84]
        for row in range(3):
            lx, ly, lchr, lprop, lhi = h.oam_entry(row * 2)
            rx, ry, rchr, rprop, rhi = h.oam_entry(row * 2 + 1)
            self.assertEqual((lx, ly, lchr, lprop, lhi), (114, expected_y[row], expected_chr[row], 0x2B, 0x02))
            self.assertEqual((rx, ry, rchr, rprop, rhi), (127, expected_y[row], expected_chr[row], 0x6B, 0x02))
        self.assertEqual(h.oam_entry(6), (120, 110, 0x6C, 0x28, 0x00))
        self.assertEqual(h.oam_entry(7), (128, 110, 0x6D, 0x28, 0x00))

        # Verify Frame 1 selects $86/$88/$8A AND negative hover bob ($1A=$28 -> idx 5 -> -2px) sign-extends properly
        h.put(SPR_GFX, 0x02)
        h.put(0x1A, 0x28)  # ($28 >> 3) & 7 = 5 -> hover_bob[5] = -2 ($FE)
        h.call_jsl(h.addr("GreatFairy_DrawLong"), x=0)
        self.assertEqual([h.oam_entry(r * 2)[2] for r in range(3)], [0x86, 0x88, 0x8A])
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

    def test_04_great_fairy_3stage_nmi_dma(self):
        h = self.make_harness()
        h.put(0x10, 0x07)  # Indoors
        h.put16(0x0ADC, 0x3456)
        h.put(GF_VRAM_STATE, 0x80)
        gfx_base = h.addr("GreatFairy_GfxStart")

        expected_stages = [
            (0x81, [(0x5800, 0x000), (0x5900, 0x040), (0x5820, 0x080), (0x5920, 0x0C0)]),
            (0x82, [(0x5840, 0x100), (0x5940, 0x140), (0x5860, 0x180), (0x5960, 0x1C0)]),
            (0x01, [(0x5880, 0x200), (0x5980, 0x240), (0x58A0, 0x280), (0x59A0, 0x2C0)]),
        ]
        for next_state, pairs in expected_stages:
            h.dma_transfers.clear()
            h.call_jsl(h.addr("GreatFairy_NmiUpload"), mf=True, xf=False)
            self.assertEqual(h.get(GF_VRAM_STATE), next_state)
            self.assertEqual(h.dma_transfers, [(vm, gfx_base + off, 0x40) for vm, off in pairs])
            self.assertEqual(h.io[0x4304], 0x7E)
            self.assertEqual(h.io[0x4302] | (h.io[0x4303] << 8), 0x3456)

    # ------------------------------------------------------------------
    # 3. GBC World Tingle ($22)
    # ------------------------------------------------------------------
    def test_05_tingle_light_world_regression_and_gbc_world_dispatch(self):
        # Light World (WORLDFLAG = 0): native Tingle draw untouched, GbcTingle VRAM stays 0
        h = self.make_harness()
        h.put(WORLDFLAG, 0x00)
        h.put(SPR_STATE, 0x00)  # inactive so only Draw runs
        h.set_spr_pos(100, 96)
        h.call_jsl(h.addr("Sprite_Tingle_Long"), x=0)
        self.assertEqual(h.get(GT_VRAM_STATE), 0x00)
        # Native Tingle draws $E6/$C6 with prop $3B
        chrs = {h.oam_entry(0)[2], h.oam_entry(1)[2]}
        self.assertEqual(chrs, {0xC6, 0xE6})
        self.assertEqual(h.oam_entry(0)[3], 0x3B)

        # Eon Abyss / GBC World (WORLDFLAG = $40): arms VRAM, draws balloon+body+hats+sparkle!
        h2 = self.make_harness()
        h2.put(WORLDFLAG, 0x40)
        h2.put(0x8A, 0x5B)  # Eon Abyss map
        h2.set_spr_pos(100, 96)
        h2.call_jsl(h2.addr("Sprite_Tingle_Long"), x=0)
        self.assertEqual(h2.get(GT_VRAM_STATE), 0x80)

        # Run 4-stage NMI upload via DekuBaba_NmiUpload tail chain!
        h2.put(0x10, 0x09)
        h2.put16(0x0ADC, 0x2222)
        h2.put(DB_VRAM_STATE, 0x00)
        h2.put(GF_VRAM_STATE, 0x00)
        for st in (0x81, 0x82, 0x83, 0x01):
            h2.dma_transfers.clear()
            h2.call_jsl(h2.addr("DekuBaba_NmiUpload"), mf=True, xf=False)
            self.assertEqual(h2.get(GT_VRAM_STATE), st)
            self.assertEqual(len(h2.dma_transfers), 4)
            # Never touches NightPoe VRAM ($5EC0/$5EE0)
            for vm, _, _ in h2.dma_transfers:
                self.assertNotIn(vm, (0x5EC0, 0x5FC0, 0x5EE0, 0x5FE0))

        # Test Cheer + Sparkle (Action 3 = Talking) and Balloon sinusoidal bob
        h2.put(SPR_ACTION, 0x03)
        h2.put(0x1A, 0x10)  # bob idx = 4 -> -2 px
        h2.call_jsl(h2.addr("GbcTingle_Draw"), x=0)
        # Slot 0: Red Heart Balloon ($E0, SP1 $23) at (102, 96-26-2 = 68)
        self.assertEqual(h2.oam_entry(0), (102, 68, 0xE0, 0x23, 0x02))
        # Slot 1: Cheer body ($CA, DW SP4 $29) at (100, 96)
        self.assertEqual(h2.oam_entry(1), (100, 96, 0xCA, 0x29, 0x02))
        # Slots 2 & 3: Cheer hat ($F2/$F3, 8x8) at y=88
        self.assertEqual(h2.oam_entry(2), (100, 88, 0xF2, 0x29, 0x00))
        self.assertEqual(h2.oam_entry(3), (108, 88, 0xF3, 0x29, 0x00))
        # Slot 4: Sparkle ($E6/$E7/$F6/$F7, 8x8)
        self.assertIn(h2.oam_entry(4)[2], (0xE6, 0xE7, 0xF6, 0xF7))

        # Test Right Walk (Action 1): H-flipped ($69) swaps hat L/R order ($E5 left, $E4 right)
        h2.put(SPR_ACTION, 0x01)
        h2.put(0x1A, 0x00)
        h2.call_jsl(h2.addr("GbcTingle_Draw"), x=0)
        self.assertEqual(h2.oam_entry(1)[2:4], (0xCC, 0x69))
        self.assertEqual(h2.oam_entry(2)[2:4], (0xE5, 0x69))
        self.assertEqual(h2.oam_entry(3)[2:4], (0xE4, 0x69))

    # ------------------------------------------------------------------
    # 4. Minish Cap Punching Goron ($F2 Subtype 2) + Existing Goron Safety
    # ------------------------------------------------------------------
    def test_06_goron_existing_regression_safety(self):
        # Kalyxo Goron (sub=0, WORLDFLAG=0) draws native $8C/$AC, never arms PunchGoron VRAM
        h = self.make_harness()
        h.put(WORLDFLAG, 0x00)
        h.put(SPR_SUBTYPE, 0x00)
        h.set_spr_pos(112, 112)
        h.call_jsl(h.addr("Sprite_Goron_Long"), x=0)
        self.assertEqual(h.get(PG_VRAM_STATE), 0x00)
        self.assertEqual({h.oam_entry(i)[2] for i in range(4)}, {0x8C, 0xAC})

        # Eon Abyss Goron (sub=0, WORLDFLAG=$40) draws native Eon $8C, never arms PunchGoron VRAM
        h2 = self.make_harness()
        h2.put(WORLDFLAG, 0x40)
        h2.put(SPR_SUBTYPE, 0x00)
        h2.set_spr_pos(112, 112)
        h2.call_jsl(h2.addr("Sprite_Goron_Long"), x=0)
        self.assertEqual(h2.get(PG_VRAM_STATE), 0x00)
        self.assertEqual(h2.oam_entry(0)[2], 0x8C)

        # D6 Bombchu room guard overrides subtype cleanly
        h3 = self.make_harness()
        h3.d6_chu_room = True
        h3.put(SPR_SUBTYPE, 0x02)
        h3.set_spr_pos(112, 112)
        h3.call_jsl(h3.addr("Sprite_Goron_Long"), x=0)
        self.assertEqual(h3.get(PG_VRAM_STATE), 0x00)

    def test_07_punching_goron_subtype2_cycle_draw_and_7stage_nmi(self):
        h = self.make_harness()
        h.put(WORLDFLAG, 0x00)
        h.put(0x8A, 0x36)  # Goron Mines approach
        h.put(SPR_SUBTYPE, 0x02)
        h.put(SPR_STATE, 0x09)
        h.set_spr_pos(128, 120)

        # Prep sets Action=6, arms 7-stage NMI upload
        h.call_jsl(h.addr("Sprite_Goron_Prep"), x=0)
        self.assertEqual(h.get(SPR_ACTION), 0x06)
        self.assertEqual(h.get(PG_VRAM_STATE), 0x80)

        # Run full 7-stage NMI upload through DekuBaba -> GreatFairy -> GbcTingle -> PunchGoron!
        h.put(0x10, 0x09)
        h.put16(0x0ADC, 0x4321)
        all_vms = []
        for st in (0x81, 0x82, 0x83, 0x84, 0x85, 0x86, 0x01):
            h.dma_transfers.clear()
            h.call_jsl(h.addr("DekuBaba_NmiUpload"), mf=True, xf=False)
            self.assertEqual(h.get(PG_VRAM_STATE), st)
            self.assertEqual(len(h.dma_transfers), 4)
            all_vms.extend(vm for vm, _, _ in h.dma_transfers)
        self.assertEqual(len(all_vms), 28)  # 14 x 16x16 = 28 x 64B rows = 1,792 B
        # Never overlaps NightPoe ($5EC0/$5FC0/$5EE0/$5FE0)
        for forbidden in (0x5EC0, 0x5FC0, 0x5EE0, 0x5FE0):
            self.assertNotIn(forbidden, all_vms)

        # Verify full 58-frame punch rhythm + OAM tile output for F0, F1, F2, F3 (Dust A & B)
        seen_frames = set()
        for step in range(58):
            h.call_jsl(h.addr("PunchGoron_TickAnim"), x=0)
            seen_frames.add(h.get(SPR_FRAME))
        self.assertEqual(seen_frames, {0, 1, 2, 3})
        self.assertEqual(h.get(SPR_MISCA), 0)  # Wrapped cleanly at 58

        # Check F1 (Wind-Up $C8-$CE), F2 (Smash $E0-$E6), F3 Dust A ($E8) & Dust B ($EA)
        h.put(SPR_FRAME, 1)
        h.call_jsl(h.addr("PunchGoron_Draw"), x=0)
        self.assertEqual([h.oam_entry(i)[2] for i in range(4)], [0xC8, 0xCA, 0xCC, 0xCE])
        self.assertTrue(all(h.oam_entry(i)[3] == 0x29 for i in range(4)))

        h.put(SPR_FRAME, 2)
        h.call_jsl(h.addr("PunchGoron_Draw"), x=0)
        self.assertEqual([h.oam_entry(i)[2] for i in range(4)], [0xE0, 0xE2, 0xE4, 0xE6])

        h.put(SPR_FRAME, 3)
        h.put(SPR_MISCA, 48)  # Dust A ($E8)
        h.call_jsl(h.addr("PunchGoron_Draw"), x=0)
        self.assertEqual(h.oam_entry(4), (128 + 14, 120 - 14, 0xE8, 0x29, 0x02))

        h.put(SPR_MISCA, 54)  # Dust B ($EA) drifted up-right
        h.call_jsl(h.addr("PunchGoron_Draw"), x=0)
        self.assertEqual(h.oam_entry(4), (128 + 18, 120 - 18, 0xEA, 0x29, 0x02))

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
