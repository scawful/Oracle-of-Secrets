#!/usr/bin/env python3
"""Compiled 65816 (LakeSnes) + hardware DMA/VRAM verification for Post-Beta-1 P1:
Eliminating Mid-Frame $2100 = #$80 Blanking & $4212 Spin-Waits.

Tests the real compiled ASM routines in:
  - Sprites/Bosses/wolfos.asm (`Wolfos_ApplyGraphics`, `Wolfos_Art4bpp`)
  - Sprites/Bosses/d8_boss.asm (`D8Boss_LoadGfx`, `D8Boss_LoadStage3Gfx`,
    `D8Boss_LoadDeathGfx`, `D8Boss_Open`, `D8Boss_Recoil`, `D8Boss_Break2Gfx`,
    `D8Boss_DeathGfx`)
  - Items/goldstar.asm (`LinkItem_BallChain_GfxTransfer`, `GoldstarHandleGfx`)
  - Oracle_main.asm Bank $69 NMI streamer (`MidframeGuards_NmiDispatch`,
    `Goldstar_NmiUpload`, `Wolfos_NmiUpload`, `D8Boss_NmiUpload`, hook `$008B25`)
  - Core/symbols.asm ($7F5F22..$7F5F41 WRAM slice)
  - Items/jump_feather.asm (dead guard fix at line 85)

Builds an isolated synthetic 4 MiB LoROM image in a temporary directory and runs
on LakeSnes's C 65816 core with hardware-accurate DMA + $2100/$4212 monitoring.
Zero writes to shared Roms/ or .yazeproj/rom.
"""
from __future__ import annotations

import ctypes as C
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "Tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "Tests"))

from d4_compiled_fight_check import Cpu  # noqa: E402

# Hardware & engine RAM locations
INIDISPQ = 0x0013
GAMEMODE = 0x0010
INDOORS = 0x001B
FRAME_CTR = 0x001A
LINK_DIR = 0x002F
OW_AREA = 0x008A
ROOM_ID_LO = 0x00A0
ROOM_ID_HI = 0x00A1
CUR_HP = 0x7EF36D

# Staged NMI WRAM slice ($7F5F22..$7F5F41)
WOLFOS_VRAM_STATE = 0x7F5F22
WOLFOS_LAST_AREA = 0x7F5F23
WOLFOS_LAST_IND = 0x7F5F24
D8BOSS_NMI_STATE = 0x7F5F25
GOLDSTAR_NMI_PENDING = 0x7F5F26
GOLDSTAR_HANDLE_SRC = 0x7F5F27

# D8 boss sprite RAM (slot X)
SPR_ACTION = 0x0D80
SPR_FRAME = 0x0D90
SPR_STATE = 0x0DD0
SPR_TIMERA = 0x0DF0
SPR_DEFL = 0x0CAA
SPR_MISCA = 0x0DA0
SPR_MISCB = 0x0DB0
SPR_MISCC = 0x0DE0

# NMI continuation points
ADDR_NMI_8B25 = 0x008B25
ADDR_NMI_8B2A = 0x008B2A
ADDR_NMI_8B50 = 0x008B50


def lorom_pc(addr: int) -> int:
    return (((addr >> 16) & 0x7F) << 15) | (addr & 0x7FFF)


def find_asar() -> str:
    found = shutil.which("asar")
    assert found, "asar binary required on PATH"
    return found


def find_lakesnes() -> Path:
    env = os.environ.get("LAKESNES_DIR", "").strip() or os.environ.get("OOS_LAKESNES", "").strip()
    cands = [Path(env)] if env else []
    cands.extend(
        [
            ROOT.parent / "lakesnes",
            ROOT.parent / "lakesnes" / "lakesnes",
            ROOT.parent.parent / "lakesnes",
            Path("/Users/scawful/src/hobby/lakesnes"),
        ]
    )
    for c in cands:
        if (c / "snes" / "cpu.c").is_file():
            return c
    raise AssertionError("Could not locate lakesnes/snes/cpu.c")


def _extract_bank69_nmi_block() -> str:
    txt = (ROOT / "Oracle_main.asm").read_text(encoding="utf-8").replace("\r\n", "\n")
    marker = 'if defined("GOLDSTAR_NMI_UPLOAD") || defined("WOLFOS_NMI_UPLOAD") || defined("D8BOSS_NMI_UPLOAD")'
    start = txt.index(marker)
    end_marker = 'assert pc() <= $69C000, "MidframeGuards Bank $69 NMI streamer overlapped ColorSub LUT ($69C000)"'
    end = txt.index(end_marker, start)
    tail = txt.index("endif", end) + len("endif")
    return txt[start:tail]


def _extract_goldstar_gfx_transfer_block() -> str:
    txt = (ROOT / "Items/goldstar.asm").read_text(encoding="utf-8")
    start = txt.index("!GOLDSTAR_NMI_UPLOAD = 1")
    end_marker = 'assert GFX_D680>>16 == (GFX_D6C0End-1)>>16'
    end = txt.index("\n", txt.index(end_marker, start))
    return txt[start:end]


def _build_compiled_rom() -> tuple[bytes, dict[str, int]]:
    asar = find_asar()
    bank69_block = _extract_bank69_nmi_block()
    goldstar_block = _extract_goldstar_gfx_transfer_block()

    asm_source = f"""
lorom
incsrc "Config/feature_flags.asm"
incsrc "Core/sram.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

!ENABLE_OCARINA_SONG_TINT = 1
!SongTint_Healing = $01
SongTint_Start = $2BFF00

; Low-RAM aliases matching Core/ram.asm
POSY     = $0020
POSYH    = $0021
POSX     = $0022
POSXH    = $0023
BRANDISH = $02DA

; Stubs for engine helpers outside included files
Sprite_CheckActive                        = $30FE00
Sprite_DamageFlash_Long                   = $30FE10
Sprite_CheckIfRecoiling                   = $30FE20
Sprite_InvertSpeed_XY                     = $30FE30
BossKit_FxAtSprite                        = $30FE40
BossKit_FxAtOffset                        = $30FE50
Sprite_Move                               = $30FE60
Sprite_BounceFromTileCollision            = $30FE70
Link_SetupHitBox                          = $30FE80
NewMainSprFunction                        = $308000
NewSprPrepFunction                        = $308010
NewSprRoutinesLong                        = $309000
NewSprPrepRoutinesLong                    = $309400

org JumpTableLocal
  REP #$30
  AND.w #$00FF : ASL A : TAY
  PLA : INC A : STA.b $00
  SEP #$20
  PLA : STA.b $02 : PHA
  REP #$20
  LDA.b [$00], Y : DEC A : PHA
  SEP #$30
  RTL

; Real Items/goldstar.asm LinkItem_BallChain_GfxTransfer + GoldstarHandleGfx in Bank $2B
org $2B89D5
{goldstar_block}

; Real Sprites/Bosses/wolfos.asm in Bank $31
org $318000
incsrc "Sprites/Bosses/wolfos.asm"
Test_CallWolfosApply:
  PHB : PHK : PLB
  JSR Wolfos_ApplyGraphics
  PLB
  RTL

; Real Sprites/Bosses/d8_boss.asm (places code $2EB800..$2EBFFF, Stage1 $2BE000, Stage2+/Death $2EC000)
org $2C8000
incsrc "Sprites/Bosses/d8_boss.asm"
pushpc
org $2EBEE0
Test_CallD8LoadStage3:
  PHB : PHK : PLB
  JSR D8Boss_LoadStage3Gfx
  PLB
  RTL
Test_CallD8LoadDeath:
  PHB : PHK : PLB
  JSR D8Boss_LoadDeathGfx
  PLB
  RTL
Test_CallD8Open:
  PHB : PHK : PLB
  JSR D8Boss_Open
  PLB
  RTL
Test_CallD8Recoil:
  PHB : PHK : PLB
  JSR D8Boss_Recoil
  PLB
  RTL
assert pc() <= $2EC000
pullpc

; Real Oracle_main.asm Bank $69 NMI streamer + $008B25 hook
{bank69_block}
"""

    with tempfile.TemporaryDirectory(prefix="oos-midframe-asm-") as td:
        tmp = Path(td)
        rom_path = tmp / "midframe_test.sfc"
        rom = bytearray(0x400000)  # 4 MiB LoROM up to Bank $7F
        # Preimage asserted at $008B25: LDA.w $0AF4 : BEQ $008B50
        rom[lorom_pc(ADDR_NMI_8B25) : lorom_pc(ADDR_NMI_8B25) + 5] = bytes.fromhex(
            "ADF40AF026"
        )
        rom_path.write_bytes(rom)

        src_path = tmp / "main.asm"
        src_path.write_text(asm_source, encoding="utf-8")
        sym_path = tmp / "midframe_test.sym"

        res = subprocess.run(
            [
                asar,
                "--no-title-check",
                "-I" + str(ROOT),
                "--symbols=wla",
                f"--symbols-path={sym_path}",
                str(src_path),
                str(rom_path),
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            errors="replace",
        )
        if res.returncode != 0:
            raise AssertionError(
                f"asar assembly failed (rc={res.returncode}):\n{res.stdout}\n{res.stderr}"
            )
        labels: dict[str, int] = {}
        for m in re.finditer(
            r"(?m)^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$",
            sym_path.read_text(encoding="utf-8", errors="replace"),
        ):
            labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
        return rom_path.read_bytes(), labels


class MidframeDmaHarness:
    """LakeSnes C CPU harness with accurate SNES VRAM DMA + $2100/$4212 monitors."""

    _lib = None
    _tmp_dir = None

    @classmethod
    def get_lib(cls):
        if cls._lib is not None:
            return cls._lib
        lakesnes = find_lakesnes()
        cls._tmp_dir = tempfile.TemporaryDirectory(prefix="oos-midframe-cpu-")
        dll = Path(cls._tmp_dir.name) / "cpu.dylib"
        subprocess.run(
            [
                "cc",
                "-shared",
                "-fPIC",
                "-O2",
                str(lakesnes / "snes" / "cpu.c"),
                str(lakesnes / "snes" / "statehandler.c"),
                "-o",
                str(dll),
            ],
            check=True,
        )
        lib = C.CDLL(str(dll))
        lib.cpu_init.restype = C.POINTER(Cpu)
        lib.cpu_runOpcode.argtypes = [C.POINTER(Cpu)]
        lib.cpu_free.argtypes = [C.POINTER(Cpu)]
        cls._lib = lib
        return lib

    def __init__(self, rom: bytes, labels: dict[str, int]) -> None:
        self.lib = self.get_lib()
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)  # $7E:0000..$7F:FFFF
        self.vram = bytearray(0x10000)  # 64 KiB SNES VRAM
        self.hw_regs: dict[int, int] = {}
        self.inidisp_writes: list[int] = []
        self.hvstat_reads: int = 0
        self.dma_transfers: list[tuple[int, int, int]] = []  # (vram_word, src_snes, count)
        self.bad_hw_accesses: list[tuple[str, int]] = []
        self.stubs: dict[int, object] = {}

        # DMA / PPU shadow registers
        self._vmain = 0x80
        self._vmadd = 0x0000
        self._dmap0 = 0x00
        self._bbad0 = 0x00
        self._a1t0 = 0x0000
        self._a1b0 = 0x00
        self._das0 = 0x0000

        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(
            lambda _, a: self._on_read(a)
        )
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(
            lambda _, a, v: self._on_write(a, v)
        )
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = self.lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents
        for flag in (
            "c",
            "z",
            "v",
            "n",
            "i",
            "d",
            "e",
            "waiting",
            "stopped",
            "irqWanted",
            "nmiWanted",
            "intWanted",
            "resetWanted",
        ):
            setattr(self.cpu, flag, False)
        self.cpu.mf = True
        self.cpu.xf = True
        self.cpu.dp = 0
        self.cpu.sp = 0x1FF
        self.cpu.db = 0x7E

        # Stub out external engine helpers with clean defaults
        for sym in (
            "Sprite_PrepOamCoord",
            "Sprite_OAM_AllocateDeferToPlayer",
            "Sprite_CheckDamageFromPlayer",
            "Sprite_CheckDamageToPlayer",
            "Sprite_AttemptDamageToPlayerPlusRecoil",
            "CheckIfHitBoxesOverlap",
            "Sprite_SpawnDynamically",
            "Sprite_SetSpawnedCoordinates",
            "Sprite_KillFriends",
            "SpriteSFX_QueueSFX2WithPan",
            "SpriteSFX_QueueSFX3WithPan",
            "Sprite_CheckActive",
            "Sprite_DamageFlash_Long",
            "Sprite_CheckIfRecoiling",
            "Sprite_InvertSpeed_XY",
            "BossKit_FxAtSprite",
            "BossKit_FxAtOffset",
            "Sprite_Move",
            "Sprite_BounceFromTileCollision",
            "Link_SetupHitBox",
        ):
            if sym in self.labels:
                self.stubs[self.labels[sym]] = lambda _h: None

    def close(self) -> None:
        if getattr(self, "p", None):
            self.lib.cpu_free(self.p)
            self.p = None

    def addr(self, name: str) -> int:
        return self.labels[name]

    @staticmethod
    def ram_offset(a: int) -> int | None:
        bank = (a >> 16) & 0xFF
        lo = a & 0xFFFF
        if bank in (0x7E, 0x7F):
            return a - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def get(self, a: int) -> int:
        off = self.ram_offset(a)
        assert off is not None, f"Non-RAM read {a:06X}"
        return self.ram[off]

    def get16(self, a: int) -> int:
        return self.get(a) | (self.get(a + 1) << 8)

    def put(self, a: int, v: int) -> None:
        off = self.ram_offset(a)
        assert off is not None, f"Non-RAM write {a:06X}"
        self.ram[off] = v & 0xFF

    def put16(self, a: int, v: int) -> None:
        self.put(a, v & 0xFF)
        self.put(a + 1, (v >> 8) & 0xFF)

    def _read_bus_byte(self, a: int) -> int:
        off = self.ram_offset(a)
        if off is not None:
            return self.ram[off]
        if (a & 0x8000) or ((a >> 16) & 0x7F) >= 0x40:
            pc = lorom_pc(a)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def _on_read(self, a: int) -> int:
        if a in self.stubs:
            return 0x6B  # RTL
        off = self.ram_offset(a)
        if off is not None:
            return self.ram[off]
        bank = (a >> 16) & 0xFF
        lo = a & 0xFFFF
        if 0x2100 <= lo <= 0x43FF:
            if (bank & 0x7F) >= 0x40:
                self.bad_hw_accesses.append(("read_non_mirrored_bank", a))
                return 0
            if lo == 0x4212:
                self.hvstat_reads += 1
                return 0x00  # Active display (never VBlank unless forced)
            return self.hw_regs.get(lo, 0)
        if a & 0x8000:
            pc = lorom_pc(a)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def _on_write(self, a: int, v: int) -> None:
        off = self.ram_offset(a)
        if off is not None:
            self.ram[off] = v
            return
        bank = (a >> 16) & 0xFF
        lo = a & 0xFFFF
        if 0x2100 <= lo <= 0x43FF:
            if (bank & 0x7F) >= 0x40:
                self.bad_hw_accesses.append(("write_non_mirrored_bank", a))
                return
            self.hw_regs[lo] = v
            if lo == 0x2100:
                self.inidisp_writes.append(v)
            elif lo == 0x2115:
                self._vmain = v
            elif lo == 0x2116:
                self._vmadd = (self._vmadd & 0xFF00) | v
            elif lo == 0x2117:
                self._vmadd = (self._vmadd & 0x00FF) | (v << 8)
            elif lo == 0x4300:
                self._dmap0 = v
            elif lo == 0x4301:
                self._bbad0 = v
            elif lo == 0x4302:
                self._a1t0 = (self._a1t0 & 0xFF00) | v
            elif lo == 0x4303:
                self._a1t0 = (self._a1t0 & 0x00FF) | (v << 8)
            elif lo == 0x4304:
                self._a1b0 = v
            elif lo == 0x4305:
                self._das0 = (self._das0 & 0xFF00) | v
            elif lo == 0x4306:
                self._das0 = (self._das0 & 0x00FF) | (v << 8)
            elif lo == 0x420B and (v & 0x01):
                self._execute_dma0()

    def _execute_dma0(self) -> None:
        count = self._das0 if self._das0 != 0 else 0x10000
        start_vmadd = self._vmadd
        src_start = (self._a1b0 << 16) | self._a1t0
        # Mode 1 -> VRAM port $18 ($2118/$2119)
        if self._bbad0 == 0x18 and (self._dmap0 & 0x07) == 0x01:
            addr = self._a1t0
            vm = self._vmadd
            for i in range(count):
                b = self._read_bus_byte((self._a1b0 << 16) | ((addr + i) & 0xFFFF))
                byte_idx = ((vm & 0x7FFF) * 2) + (i & 1)
                self.vram[byte_idx] = b
                if i & 1:
                    vm = (vm + 1) & 0x7FFF
            self._vmadd = vm
        self._a1t0 = (self._a1t0 + count) & 0xFFFF
        self._das0 = 0
        self.dma_transfers.append((start_vmadd, src_start, count))

    def clear_monitors(self) -> None:
        self.inidisp_writes.clear()
        self.hvstat_reads = 0
        self.dma_transfers.clear()
        self.bad_hw_accesses.clear()

    def call_jsl(self, target: str | int, x: int = 0, a: int = 0, db: int = 0x7E) -> None:
        entry = self.addr(target) if isinstance(target, str) else target
        sp = self.cpu.sp
        self.ram[sp] = 0x00
        self.ram[sp - 1] = 0x6F
        self.ram[sp - 2] = 0xFF
        self.cpu.sp = sp - 3
        self.cpu.k = (entry >> 16) & 0xFF
        self.cpu.pc = entry & 0xFFFF
        self.cpu.db = db
        self.cpu.dp = 0
        self.cpu.mf = True
        self.cpu.xf = True
        self.cpu.a = a & 0xFFFF
        self.cpu.x = x & 0xFFFF
        self.cpu.y = 0
        for _ in range(120000):
            pc = (self.cpu.k << 16) | self.cpu.pc
            if pc == 0x007000:
                if self.bad_hw_accesses:
                    raise AssertionError(f"Bad hardware access: {self.bad_hw_accesses}")
                return
            if pc in self.stubs:
                self.stubs[pc](self)
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Instruction ceiling in {target}")

    def run_nmi_8b25(self, gamemode: int = 0x07, bird_flag: int = 0x00) -> int:
        """Execute one frame through $008B25 with exact vanilla NMI entry state.

        Returns continuation address ($008B50 or $008B2A) and asserts register/DMA ABI.
        """
        self.put(GAMEMODE, gamemode)
        self.put16(0x0AF4, bird_flag & 0xFF)
        self.hw_regs[0x2115] = 0x80
        self._vmain = 0x80
        self.hw_regs[0x4300] = 0x01
        self.hw_regs[0x4301] = 0x18
        self._dmap0 = 0x01
        self._bbad0 = 0x18
        self.hw_regs[0x4304] = 0x7E
        self._a1b0 = 0x7E

        self.cpu.k = 0x00
        self.cpu.pc = 0x8B25
        self.cpu.db = 0x00
        self.cpu.dp = 0x0000
        self.cpu.mf = True   # M=8
        self.cpu.xf = False  # X=16
        self.cpu.x = 0x0040
        self.cpu.y = 0x0000
        self.cpu.a = 0x0000
        self.cpu.sp = 0x01F0

        for _ in range(60000):
            pc = (self.cpu.k << 16) | self.cpu.pc
            if pc in (ADDR_NMI_8B50, ADDR_NMI_8B2A):
                if self.bad_hw_accesses:
                    raise AssertionError(f"Bad hardware access in NMI: {self.bad_hw_accesses}")
                assert self.cpu.mf is True, "NMI exit must restore M=8"
                assert self.cpu.xf is False, "NMI exit must restore X=16"
                assert self.cpu.db == 0x00, f"NMI exit corrupted DBR={self.cpu.db:02X}"
                assert self.cpu.x == 0x0040, f"NMI exit corrupted X={self.cpu.x:04X}"
                assert self._a1b0 == 0x7E, f"NMI exit corrupted $4304={self._a1b0:02X}"
                assert (self._dmap0 & 0x07) == 0x01 and self._bbad0 == 0x18
                assert self._vmain == 0x80
                return pc
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError("Instruction ceiling in MidframeGuards_NmiDispatch")


class TestMidframeNmiUploads(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom, cls.labels = _build_compiled_rom()

    def make(self) -> MidframeDmaHarness:
        h = MidframeDmaHarness(self.rom, self.labels)
        self.addCleanup(h.close)
        return h

    def test_source_contracts_no_midframe_blank_or_spinwait(self) -> None:
        def strip_comments(txt: str) -> str:
            return "\n".join(line.split(";", 1)[0] for line in txt.splitlines())

        wolfos_src = strip_comments(
            (ROOT / "Sprites/Bosses/wolfos.asm").read_text(encoding="utf-8")
        )
        self.assertNotIn("$2100", wolfos_src, "wolfos.asm must never write $2100")

        d8_src = (ROOT / "Sprites/Bosses/d8_boss.asm").read_text(encoding="utf-8")
        load_gfx = strip_comments(
            d8_src[d8_src.index("D8Boss_LoadGfx:") : d8_src.index("D8Boss_LoadStage3Gfx:")]
        )
        self.assertNotIn("LDX.b #$0F : STX.w $2100", load_gfx)
        self.assertIn("LDX.b $13 : STX.w $2100", load_gfx)
        stage3_fn = strip_comments(
            d8_src[d8_src.index("D8Boss_LoadStage3Gfx:") : d8_src.index("D8Boss_LoadDeathGfx:")]
        )
        death_fn = strip_comments(
            d8_src[d8_src.index("D8Boss_LoadDeathGfx:") : d8_src.index("D8Boss_LoadPalette:")]
        )
        self.assertNotIn("$2100", stage3_fn)
        self.assertNotIn("$2100", death_fn)

        gs_src = (ROOT / "Items/goldstar.asm").read_text(encoding="utf-8")
        gs_xfer = strip_comments(
            gs_src[gs_src.index("LinkItem_BallChain_GfxTransfer:") : gs_src.index("GoldstarHandleGfx:")]
        )
        self.assertNotIn("$4212", gs_xfer)
        self.assertNotIn("$420B", gs_xfer)

        feather_src = (ROOT / "Items/jump_feather.asm").read_text(encoding="utf-8")
        self.assertNotIn('if defined("SpecialSoaring_CodeEnd")', feather_src)
        self.assertIn('defined("SpecialSoaring_Count")', feather_src)
        self.assertIn("assert pc() == $5FE800", feather_src)

        sym_src = (ROOT / "Core/symbols.asm").read_text(encoding="utf-8")
        self.assertIn("Wolfos_VramState         = $7F5F22", sym_src)
        self.assertIn("D8Boss_NmiState          = $7F5F25", sym_src)
        self.assertIn("Goldstar_NmiPending      = $7F5F26", sym_src)
        self.assertIn("assert MidframeGuards_WramEnd <= $7F5F42", sym_src)

    def test_wolfos_live_spawn_streams_16_nmi_frames_without_blanking(self) -> None:
        ice_4bpp = (ROOT / "Data/graphics/sprites/ice_wolfos.4bpp").read_bytes()
        self.assertEqual(len(ice_4bpp), 4096)

        h = self.make()
        h.put(INIDISPQ, 0x0F)
        h.put(INDOORS, 0x00)
        h.put(OW_AREA, 0x04)
        h.call_jsl("Test_CallWolfosApply")

        self.assertEqual(h.inidisp_writes, [], "Live Wolfos spawn must not write $2100")
        self.assertEqual(h.dma_transfers, [], "Live Wolfos spawn must defer DMA to NMI")
        self.assertEqual(h.get(WOLFOS_VRAM_STATE), 0x80)

        for frame in range(16):
            h.clear_monitors()
            cont = h.run_nmi_8b25(gamemode=0x09)
            self.assertEqual(cont, ADDR_NMI_8B50)
            self.assertEqual(h.inidisp_writes, [])
            self.assertEqual(len(h.dma_transfers), 1)
            vmadd, _, count = h.dma_transfers[0]
            self.assertEqual(vmadd, 0x5800 + frame * 0x0080)
            self.assertEqual(count, 256)

        self.assertEqual(h.get(WOLFOS_VRAM_STATE), 0x01)
        self.assertEqual(bytes(h.vram[0xB000:0xC000]), ice_4bpp)

        # Second spawn in the same cached area does not restart streaming
        h.clear_monitors()
        h.call_jsl("Test_CallWolfosApply")
        self.assertEqual(h.get(WOLFOS_VRAM_STATE), 0x01)
        self.assertEqual(h.dma_transfers, [])

        # Leaving the area mid-stream cleanly aborts instead of overwriting VRAM
        h.put(OW_AREA, 0x25)
        h.call_jsl("Test_CallWolfosApply")
        self.assertEqual(h.get(WOLFOS_VRAM_STATE), 0x80)
        h.put(OW_AREA, 0x1B)
        h.clear_monitors()
        cont = h.run_nmi_8b25(gamemode=0x09)
        self.assertEqual(cont, ADDR_NMI_8B50)
        self.assertEqual(h.dma_transfers, [])
        self.assertEqual(h.get(WOLFOS_VRAM_STATE), 0x00)

    def test_wolfos_blanked_fast_path_runs_only_when_inidispq_bit7_set(self) -> None:
        ice_4bpp = (ROOT / "Data/graphics/sprites/ice_wolfos.4bpp").read_bytes()
        h = self.make()
        h.put(INIDISPQ, 0x80)
        h.put(OW_AREA, 0x04)
        h.call_jsl("Test_CallWolfosApply")

        self.assertEqual(h.inidisp_writes, [])
        self.assertEqual(len(h.dma_transfers), 1)
        self.assertEqual(h.dma_transfers[0][0], 0x5800)
        self.assertEqual(h.dma_transfers[0][2], 4096)
        self.assertEqual(bytes(h.vram[0xB000:0xC000]), ice_4bpp)
        self.assertEqual(h.get(WOLFOS_VRAM_STATE), 0x01)

    def test_d8boss_loadgfx_restores_inidispq_and_clears_nmi_state(self) -> None:
        for shadow in (0x06, 0x0F, 0x80):
            h = self.make()
            h.put(INIDISPQ, shadow)
            h.put(ROOM_ID_LO, 0x96)
            h.put(ROOM_ID_HI, 0x00)
            h.put(D8BOSS_NMI_STATE, 0x85)
            h.call_jsl("D8Boss_LoadGfx")
            self.assertEqual(h.inidisp_writes, [0x80, shadow])
            self.assertEqual(h.get(D8BOSS_NMI_STATE), 0x00)
            self.assertEqual(len(h.dma_transfers), 3)

        # Non-boss room ($95) is a clean no-op
        h2 = self.make()
        h2.put(INIDISPQ, 0x0F)
        h2.put(ROOM_ID_LO, 0x95)
        h2.put(D8BOSS_NMI_STATE, 0x01)
        h2.call_jsl("D8Boss_LoadGfx")
        self.assertEqual(h2.inidisp_writes, [])
        self.assertEqual(h2.dma_transfers, [])
        self.assertEqual(h2.get(D8BOSS_NMI_STATE), 0x01)

    def test_d8boss_stage3_and_death_nmi_streaming_bit_exact_no_midframe_blank(self) -> None:
        break2_expected = (
            (ROOT / "Sprites/Bosses/d8_boss_row6_b2.bin").read_bytes()
            + (ROOT / "Sprites/Bosses/d8_boss_stage3.bin").read_bytes()
            + (ROOT / "Sprites/Bosses/d8_boss_rowE_b2.bin").read_bytes()
        )
        death_expected = (ROOT / "Sprites/Bosses/d8_boss_death.bin").read_bytes()
        self.assertEqual(len(break2_expected), 5120)
        self.assertEqual(len(death_expected), 2208)

        h = self.make()
        h.put(INIDISPQ, 0x0F)
        h.put(INDOORS, 0x01)
        h.put(ROOM_ID_LO, 0x96)
        h.put(ROOM_ID_HI, 0x00)

        # Phase 3 / Break 2: 20 VBlank stages x 256 B = 5,120 B to VRAM $5600..$5FFF
        h.call_jsl("Test_CallD8LoadStage3")
        self.assertEqual(h.inidisp_writes, [])
        self.assertEqual(h.dma_transfers, [])
        self.assertEqual(h.get(D8BOSS_NMI_STATE), 0x80)

        for frame in range(20):
            h.clear_monitors()
            cont = h.run_nmi_8b25(gamemode=0x07)
            self.assertEqual(cont, ADDR_NMI_8B50)
            self.assertEqual(h.inidisp_writes, [])
            self.assertEqual(len(h.dma_transfers), 1)
            vmadd, _, count = h.dma_transfers[0]
            self.assertEqual(vmadd, 0x5600 + frame * 0x0080)
            self.assertEqual(count, 256)

        self.assertEqual(h.get(D8BOSS_NMI_STATE), 0x01)
        self.assertEqual(bytes(h.vram[0xAC00:0xC000]), break2_expected)

        # Death: 8 x 256 B + 1 x 160 B = 2,208 B to VRAM $5000..$544F
        h.clear_monitors()
        h.call_jsl("Test_CallD8LoadDeath")
        self.assertEqual(h.inidisp_writes, [])
        self.assertEqual(h.dma_transfers, [])
        self.assertEqual(h.get(D8BOSS_NMI_STATE), 0xC0)

        for frame in range(9):
            h.clear_monitors()
            cont = h.run_nmi_8b25(gamemode=0x07)
            self.assertEqual(cont, ADDR_NMI_8B50)
            self.assertEqual(h.inidisp_writes, [])
            self.assertEqual(len(h.dma_transfers), 1)
            vmadd, _, count = h.dma_transfers[0]
            self.assertEqual(vmadd, 0x5000 + frame * 0x0080)
            self.assertEqual(count, 160 if frame == 8 else 256)

        self.assertEqual(h.get(D8BOSS_NMI_STATE), 0x02)
        self.assertEqual(bytes(h.vram[0xA000:0xA8A0]), death_expected)

        # Pre-staging integration check: D8Boss_Open credit #2 on stage 1 immediately
        # arms Break2 NMI stream cleanly before 32-frame D8Boss_Recoil starts.
        h2 = self.make()
        h2.put(INIDISPQ, 0x0F)
        h2.put(INDOORS, 0x01)
        h2.put(ROOM_ID_LO, 0x96)
        h2.put(SPR_ACTION + 0, 0x03)  # Open
        h2.put(SPR_MISCA + 0, 0x01)   # Stage 1 -> finishing Stage 1 queues Stage 3
        h2.put(SPR_MISCB + 0, 0x01)   # 1 prior hit -> next credit hits quota 2
        h2.stubs[self.labels["Sprite_CheckDamageFromPlayer"]] = lambda fx: setattr(fx.cpu, "c", True)
        h2.call_jsl("Test_CallD8Open", x=0)
        self.assertEqual(h2.get(SPR_ACTION + 0), 0x04)  # Recoil
        self.assertEqual(h2.get(D8BOSS_NMI_STATE), 0x80)
        self.assertEqual(h2.inidisp_writes, [])

        # Leaving room $96 aborts active D8Boss stream cleanly
        h2.put(ROOM_ID_LO, 0x95)
        h2.clear_monitors()
        cont = h2.run_nmi_8b25(gamemode=0x07)
        self.assertEqual(cont, ADDR_NMI_8B50)
        self.assertEqual(h2.dma_transfers, [])
        self.assertEqual(h2.get(D8BOSS_NMI_STATE), 0x00)

    def test_goldstar_eliminates_4212_spinwait_and_streams_in_1_nmi(self) -> None:
        gfx_d680 = self.rom[lorom_pc(self.labels["GFX_D680"]) : lorom_pc(self.labels["GFX_D680"]) + 32]
        gfx_d6a0 = self.rom[lorom_pc(self.labels["GFX_D6A0"]) : lorom_pc(self.labels["GFX_D6A0"]) + 32]
        gfx_d6c0 = self.rom[lorom_pc(self.labels["GFX_D6C0"]) : lorom_pc(self.labels["GFX_D6C0"]) + 32]

        for direction, expected_handle in ((0x00, gfx_d6a0), (0x04, gfx_d6c0)):
            h = self.make()
            h.put(INIDISPQ, 0x0F)
            h.put(LINK_DIR, direction)
            h.call_jsl("LinkItem_BallChain_GfxTransfer")

            self.assertEqual(h.hvstat_reads, 0, "Goldstar must never spin-wait on $4212")
            self.assertEqual(h.inidisp_writes, [])
            self.assertEqual(h.dma_transfers, [], "VRAM DMA must be deferred to NMI")
            self.assertEqual(h.get(GOLDSTAR_NMI_PENDING), 0x01)
            self.assertTrue(h.cpu.mf and h.cpu.xf, "Must return M=8, X=8 cleanly")

            h.clear_monitors()
            cont = h.run_nmi_8b25(gamemode=0x07)
            self.assertEqual(cont, ADDR_NMI_8B50)
            self.assertEqual(h.get(GOLDSTAR_NMI_PENDING), 0x00)
            self.assertEqual(len(h.dma_transfers), 2)
            self.assertEqual(h.dma_transfers[0][0], 0x41E0)
            self.assertEqual(h.dma_transfers[0][2], 32)
            self.assertEqual(h.dma_transfers[1][0], 0x40E0)
            self.assertEqual(h.dma_transfers[1][2], 32)
            self.assertEqual(bytes(h.vram[0x83C0:0x83E0]), expected_handle)
            self.assertEqual(bytes(h.vram[0x81C0:0x81E0]), gfx_d680)

    def test_nmi_module_gating_and_travel_bird_passthrough(self) -> None:
        h = self.make()
        h.put(INIDISPQ, 0x0F)
        h.put(OW_AREA, 0x04)
        h.call_jsl("Test_CallWolfosApply")
        self.assertEqual(h.get(WOLFOS_VRAM_STATE), 0x80)

        # Module $0E (Submenu) must not overwrite OBJ VRAM
        h.clear_monitors()
        cont = h.run_nmi_8b25(gamemode=0x0E)
        self.assertEqual(cont, ADDR_NMI_8B50)
        self.assertEqual(h.dma_transfers, [])
        self.assertEqual(h.get(WOLFOS_VRAM_STATE), 0x80)

        # Active Travel Bird ($0AF4 != 0) must still dispatch to $008B2A cleanly
        h.clear_monitors()
        cont_bird = h.run_nmi_8b25(gamemode=0x09, bird_flag=0x01)
        self.assertEqual(cont_bird, ADDR_NMI_8B2A)
        self.assertEqual(len(h.dma_transfers), 1)
        self.assertEqual(h.get(WOLFOS_VRAM_STATE), 0x81)


if __name__ == "__main__":
    unittest.main()
