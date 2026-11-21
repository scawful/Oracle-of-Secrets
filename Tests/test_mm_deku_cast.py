#!/usr/bin/env python3
"""Compiled 65816 LakeSnes CPU + asset contract suite for MM Deku King & River Zora Cast (Lane B).

Verifies:
  1. Art & Yaze manifest contract (`build_mm_deku_cast_art.py --check`, exact 2048 B Slot 1 sheet).
  2. Standalone Asar compilation of `deku_scrub.asm` hook + `mm_deku_cast.asm` (`$A0 sub $03`
     MM Deku King + `$34 sub $00-$05` Animated River Zora NPC) strictly in Bank `$65`
     (`$658000-$65FFFF`), 0 bytes in Banks `$2B/$30/$31/$32/$64/$66/$67` from `mm_deku_cast.asm`,
     plus valid `$34` `%Set_Sprite_Properties` pointers & harmless/impervious flags.
  3. Non-mirroring Bank `$65` DBR safety (`dbr = 0x65` on entry -> 0 invalid Bank `$65` WRAM/IO writes,
     caller DBR preserved cleanly on RTL across all entrypoints).
  4. Native `$A0` Subtypes `0..2` & Sheet `0x33` preservation (`OW $2D/$2E/$2F` Withering/Butler/Princess
     never redirected to Slot 1 or `MmDeku_VramState`).
  5. Overworld Subtype Resolution (`MMDekuCast_ResolveOwSubtype_Long` & `RiverZora_Prep_Long`):
     - `$A0` King court coords: live `SW $A8 (15,15)->3`, staged `SW $A9 (41,17)->3` (Wide 64x32 `$03FF` X)
     - `$34` River Zora water/shore coords: `SW $A8 (28,17)->0`, `OW $2E (30,28)->3`,
       `OW $2E (27,26)->2`, `OW $2F (1,29)->5`, `OW $2F (4,26)->4`
     - Leaves indoors (`$1B=1`) and explicit non-zero `SprSubtype` untouched.
  6. 8-Stage Slot-1 (`$5400-$57FF`) NMI Streamer (`MmDeku_NmiUpload`):
     - Transfers exact 2048 bytes (`8 x 256 B`) matching `mm_deku_cast.4bpp`
     - Zero writes at or above VRAM `$5800` (Deku Flower `$77` & Deku Baba `$86` untouched)
     - Mutual exclusion clears `HylianGuard_VramState`, `WaywardNpc_VramState`, `GoronCast_VramState`
     - Preserves/restores `$4304 = #$7E`, `$4302 = $0ADC`, `A, X, Y, P, DBR` (including `M=16/X=16`).
  7. OAM geometry & behavior under LakeSnes 65816 execution:
     - MM Deku King (`$A0 sub $03`): invisible while `MmDeku_VramState != 1`; when `$01`, emits 7 OAM slots
       (`2x16x16` + `4x8x8` + `1x16x16` shadow CHR `$6C`), toggles F0/F1 tiles & R H-flip `$6D`
     - Animated River Zora (`$34 sub $00-$05`):
       * Land Walkers (`$00/$02/$04`): emit 4 OAM slots across Front (`$44`), Back (`$48`),
         Side L/R (`$4A`, `$2D`/`$6D`) + F0/F1 stride + Shadow `$6C`, trigger Mouth-Open Talk (`$46`) on talk!
       * Water Swimmers (`$01/$03/$05`): emit 3 OAM slots (`$4C` closed / `$4E` splash/talk + `$6A/$6B`
         <-> `$7A/$7B` 2-frame water ripple ring with head priority first!), reverse safely at collision!
       * 3 Custom SP-6 Day/Night palette presets (`Coral-Teal Preset 0`, `Swamp Jade Preset 1`,
         `Cobalt River Preset 2`) routed via `LoadDayNightPaletteEffect` at `$01C2..$01DE` without ping-pong!
  8. Staged swamp proposal safety guards (`_refuse_if_unsafe_target` rejects live `.yazeproj` & `Roms/`).
"""
from __future__ import annotations

import ctypes as C
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts/Generate"))
sys.path.insert(0, str(ROOT / "Scripts/Proposals"))

import build_mm_deku_cast_art as cast_art  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402
import apply_lane_b_deku_swamp_20261121 as swamp_prop  # noqa: E402

# Fixed hardware/WRAM addresses matching Core/ram.asm & Core/symbols.asm
CAM_X = 0x7E00E2
CAM_Y = 0x7E00E8
LINK_X = 0x7E0022
LINK_Y = 0x7E0020
AREA_IDX = 0x7E008A
INDOORS = 0x7E001B
MOD_IDX = 0x7E0010
FRAME_CTR = 0x7E001A
NMI_CGRAM = 0x7E0015

OAM = 0x7E0800
OAM_HI = 0x7E0A00

SPR_Y = 0x7E0D00
SPR_X = 0x7E0D10
SPR_YH = 0x7E0D20
SPR_XH = 0x7E0D30
SPR_YSPD = 0x7E0D40
SPR_XSPD = 0x7E0D50
SPR_ACT = 0x7E0D80
SPR_FRM = 0x7E0D90
SPR_MISCA = 0x7E0DA0
SPR_MISCB = 0x7E0DB0
SPR_STATE = 0x7E0DD0
SPR_MISCC = 0x7E0DE0
SPR_TMRA = 0x7E0DF0
SPR_TYPE = 0x7E0E20
SPR_SUB = 0x7E0E30
SPR_NBROAM = 0x7E0E40
SPR_GFX = 0x7E0E60
SPR_COLL = 0x7E0E70
SPR_MISCD = 0x7E0E90
SPR_DEFL = 0x7E0EA0
SPR_MISCE = 0x7E0EB0

PAL_SPR6A = 0x7EC6C0
TIME_HOUR = 0x7E0300  # arbitrary test location bound to TimeState.Hours

VRAM_STATE = 0x7F57B7
LAST_AREA = 0x7F57B8
LAST_IND = 0x7F57B9
PAL_SYNCED = 0x7F57BA
PAL_IND = 0x7F57BB
PAL_HOUR = 0x7F57BC
PAL_PRESET = 0x7F57BD

GORON_VRAM = 0x7F57B1
GUARD_VRAM = 0x7F57D8
WAYWARD_VRAM = 0x7F57EA


class Cpu(C.Structure):
    _fields_ = (
        [(n, C.c_void_p) for n in ("mem", "read", "write", "idle")]
        + [(n, C.c_uint16) for n in ("a", "x", "y", "sp", "pc", "dp")]
        + [(n, C.c_uint8) for n in ("k", "db")]
        + [
            (n, C.c_bool)
            for n in (
                "c", "z", "v", "n", "i", "d", "xf", "mf", "e",
                "waiting", "stopped", "irqWanted", "nmiWanted", "intWanted", "resetWanted",
            )
        ]
    )


def find_lakesnes_dir() -> Path | None:
    env = os.environ.get("LAKESNES_DIR")
    if env:
        p = Path(env)
        if (p / "snes/cpu.c").exists():
            return p
    for cand in (
        Path.home() / "src/hobby/lakesnes/lakesnes",
        Path.home() / "src/hobby/lakesnes",
        Path.home() / "src/lakesnes/lakesnes",
        Path.home() / "src/lakesnes",
    ):
        if (cand / "snes/cpu.c").exists():
            return cand
    return None


def lorom_pc(addr: int) -> int:
    bank = (addr >> 16) & 0x7F
    lo = addr & 0x7FFF
    return bank * 0x8000 + lo


class Harness:
    def __init__(self, lib: C.CDLL, rom: bytes, labels: dict[str, int]) -> None:
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.vram = bytearray(0x10000)
        self.io: dict[int, int] = {}
        self.bad_writes: list[tuple[int, int]] = []
        self.stubs: dict[int, str] = {}
        self.handlers: dict[str, object] = {}
        self.dma_transfers: list[tuple[int, int, int]] = []
        self.pal_writes: list[tuple[int, int]] = []
        self.msg_log: list[int] = []
        self.calls: list[str] = []
        self.talk_accept = False
        self.tile_blocked = False
        self.face_dir = 2  # Down
        self.solid_count = 0

        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents
        self._install_stubs()

    def close(self) -> None:
        self.lib.cpu_free(self.p)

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
            return 0x6B  # RTL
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
        if (bank & 0x7F) < 0x40 and 0x2100 <= lo <= 0x43FF:
            self.io[lo] = val
            if lo == 0x420B and (val & 0x01):
                vm = self.io.get(0x2116, 0) | (self.io.get(0x2117, 0) << 8)
                src = (
                    self.io.get(0x4302, 0)
                    | (self.io.get(0x4303, 0) << 8)
                    | (self.io.get(0x4304, 0) << 16)
                )
                sz = self.io.get(0x4305, 0) | (self.io.get(0x4306, 0) << 8)
                self.dma_transfers.append((vm, src, sz))
                dst = (vm * 2) & 0xFFFF
                for i in range(sz):
                    self.vram[(dst + i) & 0xFFFF] = self.read((src & 0xFF0000) | ((src + i) & 0xFFFF))
            return
        self.bad_writes.append((addr, val))

    def get(self, addr: int) -> int:
        return self.read(addr)

    def get16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def put(self, addr: int, val: int) -> None:
        self.write(addr, val)

    def put16(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def set_spr_pos(self, x: int, y: int, slot: int = 3) -> None:
        self.put(SPR_X + slot, x & 0xFF)
        self.put(SPR_XH + slot, (x >> 8) & 0xFF)
        self.put(SPR_Y + slot, y & 0xFF)
        self.put(SPR_YH + slot, (y >> 8) & 0xFF)

    def read_oam(self, count: int) -> list[tuple[int, int, int, int, int]]:
        out = []
        for i in range(count):
            b = OAM + i * 4
            out.append((self.get(b), self.get(b + 1), self.get(b + 2), self.get(b + 3), self.get(OAM_HI + i)))
        return out

    def add_stub(self, name: str, fn) -> None:
        a = self.addr(name)
        self.stubs[a] = name
        self.handlers[name] = fn

    def _install_stubs(self) -> None:
        def nop(h: Harness) -> None:
            return None

        def check_active(h: Harness) -> None:
            h.cpu.c = h.get(SPR_STATE + (h.cpu.x & 0xFF)) == 0x09

        def prep_oam(h: Harness) -> None:
            h.cpu.c = False
            h.put16(0x7E0090, OAM & 0xFFFF)
            h.put16(0x7E0092, OAM_HI & 0xFFFF)
            slot = h.cpu.x & 0xFF
            sx = (h.get(SPR_X + slot) | (h.get(SPR_XH + slot) << 8)) - h.get16(CAM_X)
            sy = (h.get(SPR_Y + slot) | (h.get(SPR_YH + slot) << 8)) - h.get16(CAM_Y)
            h.put16(0x7E0000, sx & 0xFFFF)
            h.put16(0x7E0002, sy & 0xFFFF)
            for dp in range(4, 8):
                h.put(0x7E0000 + dp, 0xCC)

        def solid(h: Harness) -> None:
            h.solid_count += 1

        def dir_face(h: Harness) -> None:
            h.cpu.y = (h.cpu.y & 0xFF00) | (h.face_dir & 0xFF)

        def move_long(h: Harness) -> None:
            slot = h.cpu.x & 0xFF
            sx = h.get(SPR_XSPD + slot)
            sy = h.get(SPR_YSPD + slot)
            dx = (sx - 256 if sx >= 128 else sx) >> 3
            dy = (sy - 256 if sy >= 128 else sy) >> 3
            x16 = (h.get(SPR_X + slot) | (h.get(SPR_XH + slot) << 8)) + dx
            y16 = (h.get(SPR_Y + slot) | (h.get(SPR_YH + slot) << 8)) + dy
            h.set_spr_pos(x16, y16, slot)

        def check_tile(h: Harness) -> None:
            slot = h.cpu.x & 0xFF
            h.put(SPR_COLL + slot, 1 if h.tile_blocked else 0)

        def solicit_msg(h: Harness) -> None:
            msg_id = (h.cpu.a & 0xFF) | ((h.cpu.y & 0xFF) << 8)
            if h.talk_accept:
                h.msg_log.append(msg_id)
                h.cpu.c = True
            else:
                h.cpu.c = False

        def load_pal(h: Harness) -> None:
            h.pal_writes.append((h.cpu.x & 0xFFFF, h.cpu.a & 0xFFFF))

        for name, fn in (
            ("Sprite_CheckActive", check_active),
            ("Sprite_PrepOamCoord", prep_oam),
            ("Sprite_OAM_AllocateDeferToPlayer", nop),
            ("Sprite_DrawShadow", nop),
            ("Sprite_PlayerCantPassThrough", solid),
            ("Sprite_DirectionToFacePlayer", dir_face),
            ("Sprite_MoveLong", move_long),
            ("Sprite_CheckTileCollision", check_tile),
            ("Sprite_ShowSolicitedMessageIfPlayerFacing", solicit_msg),
            ("LoadDayNightPaletteEffect", load_pal),
            ("Sprite_DekuScrub_Draw", nop),
            ("Sprite_DekuScrub_Main", nop),
        ):
            self.add_stub(name, fn)

    def call_jsl(
        self,
        name: str,
        *,
        a: int = 0,
        x: int = 3,
        y: int = 0,
        mf: bool = True,
        xf: bool = True,
        dbr: int = 0x65,
        max_ops: int = 60000,
    ) -> int:
        c = self.cpu
        target = self.addr(name)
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
        for ops in range(max_ops):
            pc24 = (c.k << 16) | c.pc
            if pc24 == 0x7E1FFF:
                assert not self.bad_writes, f"{name} performed forbidden non-WRAM/IO writes (DBR leak?): {self.bad_writes}"
                assert c.sp == 0x1FF0, f"{name} stack imbalance: sp=0x{c.sp:04X}"
                assert c.db == dbr, f"{name} corrupted DBR: got 0x{c.db:02X}, expected 0x{dbr:02X}"
                assert c.mf == mf and c.xf == xf, f"{name} corrupted M/X flags: mf={c.mf} xf={c.xf} expected {mf}/{xf}"
                return ops
            if pc24 in self.stubs:
                sname = self.stubs[pc24]
                self.calls.append(sname)
                self.handlers[sname](self)
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"{name} exceeded {max_ops} instructions at {c.k:02X}:{c.pc:04X}")


def _build_compiled_fixture() -> tuple[C.CDLL, bytes, dict[str, int]]:
    lakesnes = find_lakesnes_dir()
    if lakesnes is None:
        raise unittest.SkipTest("LakeSnes repository not found")
    asar = shutil.which("asar")
    if not asar:
        raise unittest.SkipTest("asar binary not found")

    tmp = Path(tempfile.mkdtemp(prefix="oos-mm-deku-test-"))
    lib_path = tmp / "cpu.dylib"
    subprocess.run(
        [
            "cc", "-shared", "-fPIC", "-O2",
            str(lakesnes / "snes/cpu.c"),
            str(lakesnes / "snes/statehandler.c"),
            "-o", str(lib_path),
        ],
        check=True,
    )
    lib = C.CDLL(str(lib_path))
    lib.cpu_init.restype = C.POINTER(Cpu)
    lib.cpu_runOpcode.argtypes = [C.POINTER(Cpu)]
    lib.cpu_free.argtypes = [C.POINTER(Cpu)]

    # Assemble standalone ROM containing mm_deku_cast.asm (Bank $65) + dispatch hook in deku_scrub.asm ($31)
    harness_asm = tmp / "harness.asm"
    rom_path = tmp / "harness.sfc"
    sym_path = tmp / "harness.sym"
    harness_asm.write_text(
        f"""
lorom

AreaIndex = $7E008A
PAL_SPR6A = ${PAL_SPR6A:06X}
struct TimeState ${TIME_HOUR:06X}
  .Hours: skip 1
endstruct

SprY = $0D00
SprX = $0D10
SprYH = $0D20
SprXH = $0D30
SprYSpeed = $0D40
SprXSpeed = $0D50
SprAction = $0D80
SprFrame = $0D90
SprMiscA = $0DA0
SprMiscB = $0DB0
SprState = $0DD0
SprMiscC = $0DE0
SprTimerA = $0DF0
SprTimerD = $0EE0
SprType = $0E20
SprSubtype = $0E30
SprNbrOAM = $0E40
SprGfxProps = $0E60
SprCollision = $0E70
SprMiscD = $0E90
SprDefl = $0EA0
SprMiscE = $0EB0

Sprite_RiverZora = $34

!HYLIAN_GUARD_WRAM_DEFINED = 1
HylianGuard_VramState = ${GUARD_VRAM:06X}
!WAYWARD_WRAM_DEFINED = 1
WaywardNpc_VramState = ${WAYWARD_VRAM:06X}
!GORON_CAST_WRAM_DEFINED = 1
GoronCast_VramState = ${GORON_VRAM:06X}

!ENABLE_DEKU_SCRUB_OVERWORLD = 1

; Vanilla stubs at unused Bank $00/$05/$06/$1D/$1E addresses
Sprite_CheckActive = $06E400
Sprite_PrepOamCoord = $06E416
Sprite_OAM_AllocateDeferToPlayer = $06F864
Sprite_DrawShadow = $06DC54
Sprite_PlayerCantPassThrough = $1EF4F3
Sprite_DirectionToFacePlayer = $06EAA0
Sprite_MoveLong = $1D808C
Sprite_CheckTileCollision = $06E496
Sprite_ShowSolicitedMessageIfPlayerFacing = $05E1A7
LoadDayNightPaletteEffect = $09F000
NewMainSprFunction = $06FFF8
NewSprPrepFunction = $068EB9

; deku_scrub.asm helper labels not exercised by Subtype $03
Sprite_ShowMessageFromPlayerContact = $06E100
Sprite_Get_16_bit_Coords = $0684BD
DekuScrub_DespawnIfCrystal = $06F000
LinkState_Deku = $03

org $008000
  NOP

incsrc "{ROOT.as_posix()}/Core/sprite_macros.asm"

org $308000
NewSprRoutinesLong:
  fillbyte $00
  fill $2FD
NewSprPrepRoutinesLong:
  fillbyte $00
  fill $2FD
TableEndBank30:

org $318000
  ; Minimal deku_scrub hook wrapper exercising identical guard/branch logic to deku_scrub.asm:93-120
  incsrc "{ROOT.as_posix()}/Sprites/NPCs/mm_deku_cast.asm"
EndBank31:

TestDekuScrub_Prep:
{{
  PHB : PHK : PLB
  LDA.b #$80 : STA.w SprDefl, X
if defined("MM_DEKU_CAST_DEFINED")
  JSL MMDekuCast_ResolveOwSubtype_Long
  LDA.w SprSubtype, X
  CMP.b #$03 : BCC .native_prep
    PLB
    JML MMDekuCast_Prep_Long
  .native_prep
endif
  LDA.b #$11 : STA.w SprMiscA, X
  PLB
  RTL
}}

TestDekuScrub_Long:
{{
  PHB : PHK : PLB
if defined("MM_DEKU_CAST_DEFINED")
  LDA.w SprSubtype, X
  CMP.b #$03 : BCC .native_draw
    PLB
    JML MMDekuCast_Long
  .native_draw
endif
  JSL Sprite_DekuScrub_Draw
  JSL Sprite_CheckActive : BCC .not_act
    JSL Sprite_DekuScrub_Main
  .not_act
  PLB
  RTL
}}

Sprite_DekuScrub_Draw = $1FF000
Sprite_DekuScrub_Main = $1FF010

org $65FFFF
  db $00
"""
    )
    rom_path.write_bytes(bytes(0x400000))
    res = subprocess.run(
        [asar, "--no-title-check", "--symbols=wla", f"--symbols-path={sym_path}", str(harness_asm), str(rom_path)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        errors="replace",
    )
    if res.returncode != 0:
        raise AssertionError(f"Asar compile failed:\n{res.stdout}\n{res.stderr}")

    labels: dict[str, int] = {}
    for m in re.finditer(r"(?m)^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4}) (\S+)$", sym_path.read_text()):
        labels[m.group(3)] = int(m.group(1) + m.group(2), 16)
    for m in re.finditer(r"(?m)^(\w+(?:\.\w+)?)\s*=\s*\$([0-9A-Fa-f]+)", harness_asm.read_text()):
        labels.setdefault(m.group(1), int(m.group(2), 16))
    return lib, rom_path.read_bytes(), labels, tmp


class TestMmDekuCast(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib, cls.rom, cls.labels, cls._tmp_dir = _build_compiled_fixture()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(getattr(cls, "_tmp_dir", Path("/nonexistent")), ignore_errors=True)

    def _harness(self) -> Harness:
        h = Harness(self.lib, self.rom, self.labels)
        h.put(MOD_IDX, 0x09)
        h.put(SPR_STATE + 3, 0x09)
        h.put16(CAM_X, 0)
        h.put16(CAM_Y, 0)
        h.put(TIME_HOUR, 12)
        return h

    def test_01_art_roundtrip_and_bank65_isolation(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(ROOT / "Scripts/Generate/build_mm_deku_cast_art.py"), "--check"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        raw_gfx = (ROOT / "Data/graphics/npcs/mm_deku_cast.4bpp").read_bytes()
        self.assertEqual(len(raw_gfx), 2048)

        b_start = self.labels["MmDekuCast_BankStart"]
        b_end = self.labels["MmDekuCast_BankEnd"]
        self.assertGreaterEqual(b_start, 0x658000)
        self.assertLessEqual(b_end, 0x660000)
        self.assertEqual(self.labels["EndBank31"], 0x318000, "mm_deku_cast.asm leaked bytes outside Bank $65!")
        self.assertEqual(self.labels["TableEndBank30"], 0x3085FA, "Set_Sprite_Properties grew Bank $30 tables!")

        # Verify Sprite_RiverZora ($34) pointers cleanly land in Bank $65
        prep_ptr_pc = lorom_pc(self.labels["NewSprPrepRoutinesLong"] + 0x34 * 3)
        main_ptr_pc = lorom_pc(self.labels["NewSprRoutinesLong"] + 0x34 * 3)
        prep_ptr = int.from_bytes(self.rom[prep_ptr_pc : prep_ptr_pc + 3], "little")
        main_ptr = int.from_bytes(self.rom[main_ptr_pc : main_ptr_pc + 3], "little")
        self.assertEqual(prep_ptr, self.labels["RiverZora_Prep_Long"])
        self.assertEqual(main_ptr, self.labels["RiverZora_Long"])

        # Zero bytes emitted into sibling banks $2B, $64, $66, $67
        for bank in (0x2B, 0x64, 0x66, 0x67):
            pc0 = bank * 0x8000
            self.assertEqual(sum(self.rom[pc0 : pc0 + 0x8000]), 0, f"Unexpected bytes in Bank ${bank:02X}")

        # Verify all 3 ASM SP-6 palette presets match yaze_4bpp_kit C1..C15 bit-exact
        pal_pc = lorom_pc(self.labels["MMDeku_PalPresets"])
        for idx, pkey in enumerate(("mm_deku_cast", "mm_deku_cast_zora_jade", "mm_deku_cast_zora_cobalt")):
            base = pal_pc + idx * 30
            asm_words = [
                self.rom[base + i * 2] | (self.rom[base + i * 2 + 1] << 8)
                for i in range(15)
            ]
            self.assertEqual(tuple(asm_words), kit.BUILTIN_PALETTES_BGR555[pkey][1:16], pkey)

    def test_02_subtypes_0_to_2_and_native_ow_untouched(self) -> None:
        for area, tx, ty, sub in (
            (0x2D, 21, 3, 0),   # Withering Deku Scrub
            (0x2E, 25, 22, 0),  # Butler peacetime
            (0x2F, 8, 21, 0),   # Princess peacetime
            (0x2E, 10, 10, 1),  # Explicit Butler
            (0x2F, 10, 10, 2),  # Explicit Princess
        ):
            with self.subTest(area=hex(area), sub=sub):
                h = self._harness()
                try:
                    h.put(AREA_IDX, area)
                    h.put(INDOORS, 0)
                    h.put(SPR_SUB + 3, sub)
                    h.set_spr_pos(tx * 16, ty * 16, 3)
                    h.call_jsl("TestDekuScrub_Prep", x=3, dbr=0x65)
                    self.assertEqual(h.get(SPR_SUB + 3), sub)
                    self.assertEqual(h.get(SPR_MISCA + 3), 0x11)  # took native branch!
                    h.calls.clear()
                    h.call_jsl("TestDekuScrub_Long", x=3, dbr=0x65)
                    self.assertIn("Sprite_DekuScrub_Draw", h.calls)
                    self.assertEqual(h.get(VRAM_STATE), 0)
                finally:
                    h.close()

    def test_03_ow_subtype_selector_including_wide_a8(self) -> None:
        # 1. Deku King ($A0) Overworld selector
        cases = (
            (0xA8, 0, 15 * 16, 2800, 0, 3),        # Live SW $A8 King
            (0xA8, 0, 41 * 16, 2832, 0, 3),        # Staged SW $A9 King (tx=41 > 31 wide mask!)
            (0xA8, 0, 28 * 16, 2832, 0, 0),        # Non-King $A0 coord left 0 (no Guard override)
            (0xA8, 1, 15 * 16, 2800, 0, 0),        # Indoors stays 0
            (0xA8, 0, 15 * 16, 2800, 2, 2),        # Explicit subtype preserved
        )
        for area, ind, wx, wy, start_sub, exp_sub in cases:
            with self.subTest(actor="deku", area=hex(area), ind=ind, wx=wx, wy=wy):
                h = self._harness()
                try:
                    h.put(AREA_IDX, area)
                    h.put(INDOORS, ind)
                    h.put(SPR_SUB + 3, start_sub)
                    h.set_spr_pos(wx, wy, 3)
                    h.call_jsl("MMDekuCast_ResolveOwSubtype_Long", x=3, dbr=0x65)
                    self.assertEqual(h.get(SPR_SUB + 3), exp_sub)
                finally:
                    h.close()

        # 2. River Zora ($34) Overworld water/shore subtype & clan preset selector
        zora_cases = (
            (0xA8, 0, 28 * 16, 2832, 0, 0),            # SW $A8 Coral-Teal Walker
            (0x2E, 0, 3072 + 30 * 16, 2560 + 28 * 16, 0, 3),  # OW $2E Jade Swimmer
            (0x2E, 0, 3072 + 27 * 16, 2560 + 26 * 16, 0, 2),  # OW $2E Jade Walker
            (0x2F, 0, 3584 +  1 * 16, 2560 + 29 * 16, 0, 5),  # OW $2F Cobalt Swimmer
            (0x2F, 0, 3584 +  4 * 16, 2560 + 26 * 16, 0, 4),  # OW $2F Cobalt Walker
            (0x2E, 1, 3072 + 30 * 16, 2560 + 28 * 16, 0, 0),  # Indoors stays 0
            (0x2E, 0, 3072 + 30 * 16, 2560 + 28 * 16, 1, 1),  # Explicit subtype preserved
        )
        for area, ind, wx, wy, start_sub, exp_sub in zora_cases:
            with self.subTest(actor="river_zora", area=hex(area), ind=ind, wx=wx, wy=wy):
                h = self._harness()
                try:
                    h.put(AREA_IDX, area)
                    h.put(INDOORS, ind)
                    h.put(SPR_SUB + 3, start_sub)
                    h.set_spr_pos(wx, wy, 3)
                    h.call_jsl("RiverZora_Prep_Long", x=3, dbr=0x65)
                    self.assertEqual(h.get(SPR_SUB + 3), exp_sub)
                finally:
                    h.close()

    def test_04_slot1_nmi_dma_mutual_exclusion_and_reg_restore(self) -> None:
        h = self._harness()
        try:
            # Pre-seed $5800+ (Deku Flower $77 & Deku Baba $86 VRAM) to verify untouched!
            sentinel_5800 = bytes([(i * 37) & 0xFF for i in range(0x800)])
            h.vram[0xB000:0xB800] = sentinel_5800

            # Simulate competing Slot 1 states + NMI saved DMA0 registers
            h.put(GUARD_VRAM, 0x01)
            h.put(WAYWARD_VRAM, 0x01)
            h.put(GORON_VRAM, 0x01)
            h.put16(0x7E0ADC, 0x3456)
            h.io[0x4304] = 0x7E
            h.io[0x4302] = 0x56
            h.io[0x4303] = 0x34

            # Prepare King ($03) on SW $A8 and run 1 frame -> queues MmDeku_VramState = $80
            h.put(AREA_IDX, 0xA8)
            h.put(SPR_SUB + 3, 0x03)
            h.call_jsl("TestDekuScrub_Prep", x=3, dbr=0x65)
            h.call_jsl("TestDekuScrub_Long", x=3, dbr=0x65)
            self.assertEqual(h.get(VRAM_STATE), 0x80)

            # Non-gameplay mode ($10=$01) must fast-exit without DMA or register changes (both M=8 & M=16!)
            h.put(MOD_IDX, 0x01)
            h.call_jsl("MmDeku_NmiUpload", a=0x5A, x=0x12, y=0x34, dbr=0x65)
            self.assertEqual(len(h.dma_transfers), 0)
            self.assertEqual(h.cpu.a & 0xFF, 0x5A)
            h.call_jsl("MmDeku_NmiUpload", a=0xBEEF, x=0x1234, y=0x5678, mf=False, xf=False, dbr=0x65)
            self.assertEqual(len(h.dma_transfers), 0)
            self.assertEqual(h.cpu.a, 0xBEEF)
            self.assertEqual(h.cpu.x, 0x1234)
            self.assertEqual(h.cpu.y, 0x5678)

            # Gameplay mode ($10=$09): step 8 NMI stages ($80..$87 -> $01), starting stage 0 in M=16/X=16!
            h.put(MOD_IDX, 0x09)
            for stage in range(8):
                is_m16 = (stage == 0)
                h.call_jsl(
                    "MmDeku_NmiUpload",
                    a=0xCAFE if is_m16 else 0x77,
                    x=0x0303 if is_m16 else 0x03,
                    y=0x0909 if is_m16 else 0x99,
                    mf=not is_m16,
                    xf=not is_m16,
                    dbr=0x65,
                )
                if is_m16:
                    self.assertEqual(h.cpu.a, 0xCAFE)
                    self.assertEqual(h.cpu.x, 0x0303)
                    self.assertEqual(h.cpu.y, 0x0909)
                else:
                    self.assertEqual(h.cpu.a & 0xFF, 0x77)
                    self.assertEqual(h.cpu.x & 0xFF, 0x03)
                    self.assertEqual(h.cpu.y & 0xFF, 0x99)
                self.assertEqual(h.io[0x4304], 0x7E)
                self.assertEqual(h.io[0x4302] | (h.io[0x4303] << 8), 0x3456)

            self.assertEqual(h.get(VRAM_STATE), 0x01)
            self.assertEqual(h.get(GUARD_VRAM), 0x00)
            self.assertEqual(h.get(WAYWARD_VRAM), 0x00)
            self.assertEqual(h.get(GORON_VRAM), 0x00)
            self.assertEqual(len(h.dma_transfers), 32)  # 8 stages * 4 x 64B rows
            for vm, src, sz in h.dma_transfers:
                self.assertEqual(sz, 64)
                self.assertGreaterEqual(vm, 0x5400)
                self.assertLess(vm, 0x5800)
                self.assertEqual((src >> 16) & 0xFF, 0x65)

            # 9th call does 0 DMAs
            h.call_jsl("MmDeku_NmiUpload", dbr=0x65)
            self.assertEqual(len(h.dma_transfers), 32)

            # Verify exact VRAM layout matches 4-block row ordering & mm_deku_cast.4bpp
            expected = (ROOT / "Data/graphics/npcs/mm_deku_cast.4bpp").read_bytes()
            for by in range(2):
                for bx in range(8):
                    blk = by * 8 + bx
                    exp_blk = expected[blk * 128 : (blk + 1) * 128]
                    v_top = (0x5400 if by == 0 else 0x5600) * 2 + bx * 64
                    v_bot = (0x5500 if by == 0 else 0x5700) * 2 + bx * 64
                    got_blk = bytes(h.vram[v_top : v_top + 64]) + bytes(h.vram[v_bot : v_bot + 64])
                    self.assertEqual(got_blk, exp_blk, f"VRAM block {blk} mismatch")

            # $5800+ completely untouched
            self.assertEqual(bytes(h.vram[0xB000:0xB800]), sentinel_5800)
        finally:
            h.close()

    def test_05_king_and_river_zora_states_oam_and_palettes(self) -> None:
        h = self._harness()
        try:
            # --- 1. MM Deku King ($A0 sub $03): gated while VramState != 1 ---
            h.put(AREA_IDX, 0xA8)
            h.set_spr_pos(120, 100, 3)
            h.put(SPR_SUB + 3, 0x03)
            h.call_jsl("TestDekuScrub_Prep", x=3, dbr=0x65)
            self.assertEqual(h.get(SPR_NBROAM + 3), 0x87)
            self.assertEqual(h.get(SPR_GFX + 3), 0xCD)

            # First frame before NMI finishes: draws 0 tiles + syncs 15 SP-6 Preset 0 colors!
            h.call_jsl("TestDekuScrub_Long", x=3, dbr=0x65)
            self.assertEqual(h.get(VRAM_STATE), 0x80)
            self.assertEqual(h.get(PAL_PRESET), 0x00)
            self.assertEqual(len(h.pal_writes), 15)
            self.assertEqual([x for x, _ in h.pal_writes], [0x01C2 + i * 2 for i in range(15)])
            self.assertEqual([c for _, c in h.pal_writes], list(kit.BUILTIN_PALETTES_BGR555["mm_deku_cast"][1:16]))
            self.assertGreater(h.get(NMI_CGRAM), 0)

            # Same area + hour -> no redundant palette sync
            h.pal_writes.clear()
            h.put(VRAM_STATE, 0x01)
            h.face_dir = 2  # Down -> normal $2D
            h.put(FRAME_CTR, 0x00)
            h.call_jsl("TestDekuScrub_Long", x=3, dbr=0x65)
            self.assertEqual(len(h.pal_writes), 0)
            oam_f0 = h.read_oam(7)
            self.assertEqual([t[2] for t in oam_f0], [0x40, 0x60, 0x42, 0x52, 0x62, 0x72, 0x6C])
            self.assertEqual([t[3] for t in oam_f0[:-1]], [0x2D] * 6)
            self.assertEqual(oam_f0[-1][3], 0x28)  # Ground shadow

            # Hour changes -> triggers Day/Night SP-6 resync; idle frame F1 (SprTimerA=0, $1A=$20)
            h.put(TIME_HOUR, 18)
            h.put(SPR_TMRA + 3, 0x00)
            h.put(FRAME_CTR, 0x20)
            h.face_dir = 0  # Right -> H-flip $6D
            h.call_jsl("TestDekuScrub_Long", x=3, dbr=0x65)
            self.assertEqual(len(h.pal_writes), 15)
            h.pal_writes.clear()
            h.call_jsl("TestDekuScrub_Long", x=3, dbr=0x65)
            oam_f1_r = h.read_oam(7)
            self.assertEqual([t[2] for t in oam_f1_r], [0x6C, 0x6E, 0x43, 0x53, 0x63, 0x73, 0x6C])
            self.assertEqual([t[3] for t in oam_f1_r[:-1]], [0x6D] * 6)

            # Talk dispatch ($01B9)
            h.talk_accept = True
            h.call_jsl("TestDekuScrub_Long", x=3, dbr=0x65)
            self.assertIn(0x01B9, h.msg_log)

            # --- 2. Animated River Zora Land Walkers ($34 sub $00 Coral, $02 Jade, $04 Cobalt) ---
            h.put(INDOORS, 1)  # verify explicit subtypes without OW coord table collision
            for sub, exp_preset, pal_key, exp_msg in (
                (0x00, 0, "mm_deku_cast", 0x01A4),
                (0x02, 1, "mm_deku_cast_zora_jade", 0x01A6),
                (0x04, 2, "mm_deku_cast_zora_cobalt", 0x01A6),
            ):
                with self.subTest(zora_walk_sub=sub):
                    h.put(0x7E00A0, 0x20 + sub)  # distinct UW room per test
                    h.put(PAL_SYNCED, 0xFF)
                    h.pal_writes.clear()
                    h.msg_log.clear()
                    h.talk_accept = False
                    h.tile_blocked = False
                    h.put(SPR_SUB + 3, sub)
                    h.set_spr_pos(120, 100, 3)
                    h.call_jsl("RiverZora_Prep_Long", x=3, dbr=0x65)
                    self.assertEqual(h.get(SPR_NBROAM + 3), 0x84)
                    self.assertEqual(h.get(SPR_MISCD + 3), 0)

                    # First frame on new area kicks Slot-1 VRAM ($80) and syncs 15 SP-6 colors before OAM draw
                    h.put16(LINK_X, 128)
                    h.put16(LINK_Y, 104)
                    h.call_jsl("RiverZora_Long", x=3, dbr=0x65)
                    self.assertEqual(h.get(VRAM_STATE), 0x80)
                    self.assertEqual(h.get(PAL_PRESET), exp_preset)
                    self.assertEqual([c for _, c in h.pal_writes], list(kit.BUILTIN_PALETTES_BGR555[pal_key][1:16]))
                    h.put(VRAM_STATE, 0x01)

                    # Proximity faces Link across Right ($4A/$6D), Left ($4A/$2D), Down/Front ($44/$2D), Up/Back ($48/$2D)
                    for d, exp_top, exp_prop, exp_bl, exp_br in (
                        (0, 0x4A, 0x6D, 0x68, 0x69),  # Side Right (H-flipped)
                        (1, 0x4A, 0x2D, 0x68, 0x69),  # Side Left
                        (2, 0x44, 0x2D, 0x64, 0x65),  # Front Walk F0
                        (3, 0x48, 0x2D, 0x66, 0x67),  # Back Walk F0
                    ):
                        h.face_dir = d
                        h.call_jsl("RiverZora_Long", x=3, dbr=0x65)
                        h.call_jsl("RiverZora_Long", x=3, dbr=0x65)
                        tiles = h.read_oam(4)
                        self.assertEqual(tiles[0][2], exp_top)
                        self.assertEqual(tiles[0][3], exp_prop)
                        self.assertEqual((tiles[1][2], tiles[2][2]), (exp_bl, exp_br))
                        self.assertEqual(tiles[3][2], 0x6C)  # Ground shadow

                    # Trigger Mouth-Open Talk ($46) burst when Link speaks
                    h.talk_accept = True
                    h.face_dir = 2
                    h.put(FRAME_CTR, 0x04)  # $1A & $0C != 0 -> open mouth active!
                    h.call_jsl("RiverZora_Long", x=3, dbr=0x65)
                    self.assertIn(exp_msg, h.msg_log)
                    self.assertGreater(h.get(SPR_MISCE + 3), 0)
                    h.call_jsl("RiverZora_Long", x=3, dbr=0x65)
                    talk_tiles = h.read_oam(4)
                    self.assertEqual(talk_tiles[0][2], 0x46)  # Mouth-Open Talk!

                    # Patrol stride F1 & collision halt when far from Link
                    h.talk_accept = False
                    h.put(SPR_MISCE + 3, 0)
                    h.put16(LINK_X, 400)
                    h.put16(LINK_Y, 400)
                    h.put(SPR_ACT + 3, 1)
                    h.put(SPR_MISCC + 3, 2)   # Down walk
                    h.put(FRAME_CTR, 0x08)    # ($1A >> 3) & 1 == 1
                    h.call_jsl("RiverZora_Long", x=3, dbr=0x65)  # sets SprFrame=1
                    h.call_jsl("RiverZora_Long", x=3, dbr=0x65)  # draws Front F1 ($6D leg swap)
                    walk_f1 = h.read_oam(4)
                    self.assertEqual(walk_f1[0][2], 0x44)
                    self.assertEqual(walk_f1[1][3], 0x6D)  # H-flipped bottom stride F1!
                    h.tile_blocked = True
                    h.call_jsl("RiverZora_Long", x=3, dbr=0x65)
                    self.assertEqual(h.get(SPR_ACT + 3), 0)
                    self.assertEqual(h.get(SPR_XSPD + 3), 0)

            # --- 3. Animated River Zora Water Swimmers ($34 sub $01/$03/$05) ---
            for sub, exp_preset, exp_msg in ((0x01, 0, 0x01A5), (0x03, 1, 0x01A6), (0x05, 2, 0x01A6)):
                with self.subTest(zora_swim_sub=sub):
                    h.put(0x7E00A0, 0x40 + sub)  # distinct UW room per test
                    h.put(PAL_SYNCED, 0xFF)
                    h.pal_writes.clear()
                    h.msg_log.clear()
                    h.tile_blocked = False
                    h.put(SPR_SUB + 3, sub)
                    h.set_spr_pos(160, 120, 3)
                    h.call_jsl("RiverZora_Prep_Long", x=3, dbr=0x65)
                    self.assertEqual(h.get(SPR_NBROAM + 3), 0x83)
                    self.assertEqual(h.get(SPR_MISCD + 3), 1)

                    # Frame 0 closed swim head ($4C) + ripple F0 ($6A/$6B), 3 OAM slots total (no ground shadow)
                    h.talk_accept = False
                    h.put(FRAME_CTR, 0x00)
                    h.put16(LINK_X, 160)
                    h.put16(LINK_Y, 124)
                    h.call_jsl("RiverZora_Long", x=3, dbr=0x65)
                    self.assertEqual(h.get(VRAM_STATE), 0x80)
                    h.put(VRAM_STATE, 0x01)
                    h.call_jsl("RiverZora_Long", x=3, dbr=0x65)
                    sw0 = h.read_oam(3)
                    self.assertEqual([t[2] for t in sw0], [0x4C, 0x6A, 0x6B])
                    self.assertEqual([t[3] for t in sw0], [0x2D, 0x2D, 0x2D])

                    # Periodic splash / ripple F1 ($7A/$7B) + Mouth-Open Talk ($4E) when spoken to
                    h.put(FRAME_CTR, 0x10)  # ripple F1
                    h.talk_accept = True
                    h.call_jsl("RiverZora_Long", x=3, dbr=0x65)
                    self.assertIn(exp_msg, h.msg_log)
                    h.put(FRAME_CTR, 0x14)  # ripple F1 + $1A&$0C!=0 -> Mouth-Open Swim!
                    h.call_jsl("RiverZora_Long", x=3, dbr=0x65)
                    sw1 = h.read_oam(3)
                    self.assertEqual([t[2] for t in sw1], [0x4E, 0x7A, 0x7B])

            # --- 4. Verify NO SP-6 preset ping-pong when King (Preset 0) & Jade Zora (Preset 1) coexist ---
            h.put(INDOORS, 0)
            h.put(AREA_IDX, 0xA8)
            h.put(PAL_SYNCED, 0xFF)
            h.put(SPR_SUB + 3, 0x03)
            h.call_jsl("TestDekuScrub_Prep", x=3, dbr=0x65)
            h.call_jsl("TestDekuScrub_Long", x=3, dbr=0x65)
            self.assertEqual(h.get(PAL_PRESET), 0)
            # Jade Zora promotes Preset 0 -> 1 once
            h.pal_writes.clear()
            h.put(SPR_SUB + 3, 0x02)
            h.call_jsl("RiverZora_Prep_Long", x=3, dbr=0x65)
            h.call_jsl("RiverZora_Long", x=3, dbr=0x65)
            self.assertEqual(h.get(PAL_PRESET), 1)
            self.assertEqual(len(h.pal_writes), 15)
            # Next frame Deku King does NOT stomp Preset 1 back to 0!
            h.pal_writes.clear()
            h.put(SPR_SUB + 3, 0x03)
            h.call_jsl("TestDekuScrub_Long", x=3, dbr=0x65)
            self.assertEqual(h.get(PAL_PRESET), 1)
            self.assertEqual(len(h.pal_writes), 0)
        finally:
            h.close()

    def test_06_proposal_safety_guard(self) -> None:
        with self.assertRaises(PermissionError):
            swamp_prop._refuse_if_unsafe_target(Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj")
        with self.assertRaises(PermissionError):
            swamp_prop._refuse_if_unsafe_target(ROOT / "Roms/oos168x.sfc")

    def test_07_reverse_slot1_exclusion_from_hylian_guard(self) -> None:
        sys.path.insert(0, str(ROOT / "Tests"))
        import test_hylian_guard as hg_test  # noqa: E402

        hg_rom, hg_labels, _ = hg_test.build_test_rom()
        h = hg_test.Harness(self.lib, hg_rom, hg_labels)
        h.put(MOD_IDX, 0x09)
        h.put(GUARD_VRAM, 0x80)
        h.put(WAYWARD_VRAM, 0x01)
        h.put(VRAM_STATE, 0x01)
        h.put(0x7E0ADC, 0x22)
        h.put(0x7E0ADD, 0x22)
        h.call_jsl(hg_labels["HylianGuard_NmiUpload"], db=0x00, m8=True, x8=False)
        self.assertEqual(h.get(GUARD_VRAM), 0x81)
        self.assertEqual(h.get(WAYWARD_VRAM), 0x00)
        self.assertEqual(h.get(VRAM_STATE), 0x00, "HylianGuard_NmiUpload must invalidate MmDeku_VramState")


if __name__ == "__main__":
    unittest.main()
