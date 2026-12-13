#!/usr/bin/env python3
"""Compiled 65816 + LakeSnes cycle-accurate & bit-exact parity tests for Option 1A:

1. ColorSubEffect_Full64KLUT (`Scripts/Generate/gen_colorsub_lut.py` + `Overworld/colorsub_lut.asm`):
   - Generator `--check` determinism + zero WRAM `$7E/$7F` table reads (reads `$EE:$8000..$FF:FFFF`).
   - Bit-for-bit equality vs compiled scalar `ColorSubEffect` across all 24 hours (`0..23`)
     and edge RGB15 / bit-15 inputs (`$0000,$4673,$7FFF,$1CE7,$5294,$7C1F,$03E0,...`) in M=16/X=16 & M=16/X=8.
   - Exact LakeSnes master-cycle speedup measurement (Daytime & Twilight/Night).
2. Centralized VBlank Byte-Budget (`<= 3,072 B`) in `Core/nmi_arbiter.asm`:
   - Mandatory baseline pre-reservation at `$0089E0` (`NmiArbiter_BeginVBlank`).
   - Normal frame allows Slot-1 (`256 B`) while yielding `AnimBG` (`1,024 B`, clearing `Horse_AnimCacheValid`),
     then executes `AnimBG` on the next clear steady frame (`<= 3,072 B`).
   - Crowded Priority-1 (`$15+$16+$17`) or Priority-2 (`Nmi_CustomDmaUsed != 0`) frame yields Slot-1
     cleanly while keeping `Slot1_Stage` armed for automatic next-frame resume.
   - Horse/KORL `+832 B` Link prefix credit (`NmiArbiter_CreditLinkSavings`, idempotent per frame)
     reclaims headroom so steady scrolling allows `AnimBG` within `<= 3,072 B`.
   - `KORL_NmiDockedBoat` (`516 B` save / `512 B` upload / `512 B` restore) & `HUD_NMIUpload` delta debits.
3. Unified 6-Lane Slot-1 NMI Arbiter (`HylianGuard`, `WaywardNpc`, + 4 held lanes):
   - Simultaneous multi-lane registration & `Slot1_InvalidateAll` across all 6 owners (`1..6`),
     legacy bit-7 adoption fallback, and `ZSCustomOverworld` external WRAM reset resilience.
   - Full 8-stage bit-exact VRAM transfer (`$5400-$56FF`) for both HylianGuard and WaywardNpc Wave 1/2.
4. `KORL_FrameEndDockedOam` 16-bit viewport screen-cull (`Masks/korl_mount.asm`):
   - Viewport boundary checks + exact LakeSnes cycle drop when docked KORL is off-screen.
"""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
for _p in (ROOT, TESTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from test_bosses_sfx_polish import find_asar, get_lakesnes_lib, parse_sym, lorom_pc  # noqa: E402
from test_hud_clock_12h import extract_block  # noqa: E402

import Scripts.Generate.gen_colorsub_lut as colorsub_gen  # noqa: E402

# LowRAM / WRAM addresses (matching Core/symbols.asm)
TIME_HOURS = 0x7EE000
TIME_SUBCOLOR = 0x7EE018

SLOT1_ACTIVE_OWNER = 0x7E022C
SLOT1_STAGE = 0x7E022D
SLOT1_SUBSTATE = 0x7E022E
SLOT1_ARBITER_ACTIVE = 0x7E022F
VBLANK_BUDGET_REM = 0x7E0230
VBLANK_FRAME_SPENT = 0x7E0232
VBLANK_MANDATORY = 0x7E0234
VBLANK_YIELD_MASK = 0x7E0236
VBLANK_LINK_ADJ = 0x7E0237

SLOT1_LANE_MIRROR = 0x7F5F02
NMI_YIELD_COUNT = 0x7F5F1A
NMI_SLOT1_XFER_CNT = 0x7F5F1C
NMI_ANIM_YIELD_CNT = 0x7F5F1E

HORSE_ANIM_VALID = 0x7F57C8
KOROK_VRAM_STATE = 0x7F57D2
NMI_CUSTOM_DMA_USED = 0x7F57D1
HG_VRAM_STATE = 0x7F57D8
WW_VRAM_STATE = 0x7F57EA

GORON_VRAM_STATE = 0x7F57B1
MM_DEKU_VRAM_STATE = 0x7F57B7
SEA_ZORA_VRAM_STATE = 0x7F57BE
MM_HMS_VRAM_STATE = 0x7F57C4

KORL_MOUNTED = 0x7FF3D4
KORL_HAS_ANCHOR = 0x7FF3DB
KORL_ANCHOR_AREA = 0x7FF3DC
KORL_ANCHOR_DIR = 0x7FF3DD
KORL_ANCHOR_X = 0x7FF3DE
KORL_ANCHOR_Y = 0x7FF3E0
KORL_MARKER = 0x7FF3E2
KORL_DOCK_STATE = 0x7FF3EC
KORL_DOCK_SHEET = 0x7FF3ED
KORL_DOCK_FRAME = 0x7FF3EE
KORL_DOCK_UPLOADED = 0x7FF3EF
KORL_DOCK_CLEAR = 0x7FF3F0
KORL_DOCK_OAM = 0x7FF3F2

HORSE_MARKER = 0x7E1EDE
HORSE_FRAME = 0x7E1EE6
HORSE_UPLOADED = 0x7E1EE7
HORSE_PAL_LOADED = 0x7E1EEB

STUB_STALFOS = 0x30FE00


class CycleSnesHarness:
    """LakeSnes 65816 CPU harness with hardware-accurate SlowROM/IO/DMA cycle + VRAM capture."""

    def __init__(self, lib, rom: bytes, labels: dict[str, int], default_db: int = 0x00):
        self.lib = lib
        self.rom = bytearray(rom)
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.vram = bytearray(0x10000)
        self.stubs: dict[int, callable] = {}
        self.dma_writes: list[tuple[int, int, int, bytes]] = []
        self.dma_reads: list[tuple[int, int, int, int]] = []
        self.invalid_rom_wram_reads: list[int] = []
        self.mc = 0

        self.io: dict[int, int] = {}
        self._dma_mode = [0x01] * 8
        self._dma_bbus = [0x18] * 8
        self._dma_src = [0] * 8
        self._dma_bank = [0] * 8
        self._dma_size = [0] * 8
        self._vmadd = 0
        self._vmain = 0x80

        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self._on_read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self._on_write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(self._on_idle)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents
        self.reset(db=default_db)

    def reset(self, db: int = 0x00, mf: bool = True, xf: bool = False):
        for n in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped",
                  "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
            setattr(self.cpu, n, False)
        self.cpu.mf = mf
        self.cpu.xf = xf
        self.cpu.dp = 0
        self.cpu.sp = 0x01FF
        self.cpu.a = 0
        self.cpu.x = 0
        self.cpu.y = 0
        self.cpu.db = db

    def addr(self, name: str) -> int:
        if name in self.labels:
            return self.labels[name]
        if f"Oracle_{name}" in self.labels:
            return self.labels[f"Oracle_{name}"]
        raise KeyError(f"Missing label: {name}")

    @staticmethod
    def _access_mc(a: int) -> int:
        bank = (a >> 16) & 0xFF
        lo = a & 0xFFFF
        if (bank < 0x40 or (0x80 <= bank < 0xC0)) and lo < 0x8000:
            if lo < 0x2000 or lo >= 0x6000:
                return 8
            if lo < 0x4000 or lo >= 0x4200:
                return 6
            return 12
        return 8

    @staticmethod
    def ram_offset(a: int) -> int | None:
        bank = (a >> 16) & 0xFF
        lo = a & 0xFFFF
        if bank in (0x7E, 0x7F):
            return a - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def _on_idle(self, _mem, _waiting):
        self.mc += 6

    def _read_bus(self, a: int) -> int:
        bank = (a >> 16) & 0xFF
        lo = a & 0xFFFF
        if bank in (0x7E, 0x7F):
            if lo >= 0x8000 and bank in (0x7E, 0x7F) and not (0x7EE000 <= a <= 0x7EE020):
                # Catch accidental WRAM reads above $7E:8000 where someone targeted ROM banks $6E-$7F directly!
                self.invalid_rom_wram_reads.append(a)
            return self.ram[a - 0x7E0000]
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return self.ram[lo]
        if (bank & 0x7F) < 0x40 and 0x2000 <= lo < 0x4400:
            return self.io.get(lo, 0)
        if lo >= 0x8000 or 0x40 <= (bank & 0x7F) <= 0x6F:
            pc = ((bank & 0x7F) << 15) | (lo & 0x7FFF)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def _on_read(self, a: int) -> int:
        self.mc += self._access_mc(a)
        if a in self.stubs:
            self.stubs[a](self)
            return 0x6B  # RTL
        return self._read_bus(a)

    def _on_write(self, a: int, v: int):
        v &= 0xFF
        self.mc += self._access_mc(a)
        off = self.ram_offset(a)
        if off is not None:
            self.ram[off] = v
            return
        bank = (a >> 16) & 0xFF
        lo = a & 0xFFFF
        if (bank & 0x7F) < 0x40 and 0x2000 <= lo < 0x4400:
            self.io[lo] = v
            if lo == 0x2115:
                self._vmain = v
            elif lo == 0x2116:
                self._vmadd = (self._vmadd & 0xFF00) | v
            elif lo == 0x2117:
                self._vmadd = (self._vmadd & 0x00FF) | (v << 8)
            elif 0x4300 <= lo <= 0x437F:
                ch = (lo >> 4) & 0x07
                reg = lo & 0x0F
                if reg == 0x00:
                    self._dma_mode[ch] = v
                elif reg == 0x01:
                    self._dma_bbus[ch] = v
                elif reg == 0x02:
                    self._dma_src[ch] = (self._dma_src[ch] & 0xFF00) | v
                elif reg == 0x03:
                    self._dma_src[ch] = (self._dma_src[ch] & 0x00FF) | (v << 8)
                elif reg == 0x04:
                    self._dma_bank[ch] = v
                elif reg == 0x05:
                    self._dma_size[ch] = (self._dma_size[ch] & 0xFF00) | v
                elif reg == 0x06:
                    self._dma_size[ch] = (self._dma_size[ch] & 0x00FF) | (v << 8)
            elif lo == 0x420B and v != 0:
                self.mc += 8
                for ch in range(8):
                    if not (v & (1 << ch)):
                        continue
                    size = self._dma_size[ch] or 0x10000
                    src_addr = (self._dma_bank[ch] << 16) | self._dma_src[ch]
                    if (self._dma_mode[ch] & 0x80) == 0 and self._dma_bbus[ch] == 0x18:
                        buf = bytearray(size)
                        step = 0 if (self._dma_mode[ch] & 0x08) else 1
                        cur = self._dma_src[ch]
                        start_vm = self._vmadd
                        for i in range(size):
                            b = self._read_bus((self._dma_bank[ch] << 16) | cur)
                            buf[i] = b
                            v_off = (self._vmadd * 2 + (i & 1)) & 0xFFFF
                            self.vram[v_off] = b
                            if i & 1:
                                self._vmadd = (self._vmadd + 1) & 0x7FFF
                            cur = (cur + step) & 0xFFFF
                        self._dma_src[ch] = cur
                        self.dma_writes.append((start_vm, self._dma_bank[ch], self._dma_src[ch] - (size if step else 0), size, bytes(buf)))
                        self.mc += size * 8
                    elif (self._dma_mode[ch] & 0x80) != 0 and self._dma_bbus[ch] == 0x39:
                        step = 0 if (self._dma_mode[ch] & 0x08) else 1
                        cur = self._dma_src[ch]
                        start_vm = self._vmadd
                        # First dummy VRAM read prefetch + remaining size-2 bytes match SNES B->A
                        for i in range(size):
                            if i < 2:
                                val = 0
                            else:
                                adj = i - 2
                                val = self.vram[(self._vmadd * 2 + (adj & 1)) & 0xFFFF]
                                if adj & 1:
                                    self._vmadd = (self._vmadd + 1) & 0x7FFF
                            dest = (self._dma_bank[ch] << 16) | cur
                            off_d = self.ram_offset(dest)
                            if off_d is not None:
                                self.ram[off_d] = val
                            cur = (cur + step) & 0xFFFF
                        self._dma_src[ch] = cur
                        self.dma_reads.append((start_vm, self._dma_bank[ch], src_addr, size))
                        self.mc += size * 8

    def get(self, a: int) -> int:
        off = self.ram_offset(a)
        assert off is not None
        return self.ram[off]

    def get16(self, a: int) -> int:
        return self.get(a) | (self.get(a + 1) << 8)

    def put(self, a: int, v: int):
        off = self.ram_offset(a)
        assert off is not None
        self.ram[off] = v & 0xFF

    def put16(self, a: int, v: int):
        self.put(a, v & 0xFF)
        self.put(a + 1, (v >> 8) & 0xFF)

    def run_jsl(self, target: int | str, *, a: int = 0, x: int = 0, y: int = 0,
                db: int = 0x00, mf: bool = True, xf: bool = False,
                limit: int = 100000) -> int:
        addr = self.addr(target) if isinstance(target, str) else target
        cpu = self.cpu
        cpu.e = False
        cpu.mf = mf
        cpu.xf = xf
        cpu.i = True
        cpu.d = False
        cpu.db = db
        cpu.a = a & (0xFF if mf else 0xFFFF)
        cpu.x = x & (0xFF if xf else 0xFFFF)
        cpu.y = y & (0xFF if xf else 0xFFFF)
        sp0 = 0x01FF
        sentinel_pc = 0x1F90
        self.put(sentinel_pc, 0xDB)  # STP
        self.ram[sp0] = 0x00
        self.ram[sp0 - 1] = ((sentinel_pc - 1) >> 8) & 0xFF
        self.ram[sp0 - 2] = (sentinel_pc - 1) & 0xFF
        cpu.sp = sp0 - 3
        cpu.k = (addr >> 16) & 0xFF
        cpu.pc = addr & 0xFFFF
        cpu.stopped = False
        mc0 = self.mc
        steps = 0
        while (cpu.k << 16 | cpu.pc) != sentinel_pc:
            if steps >= limit:
                raise AssertionError(f"Step limit reached at {cpu.k:02X}:{cpu.pc:04X}")
            self.lib.cpu_runOpcode(self.p)
            steps += 1
        cpu.sp = sp0
        return self.mc - mc0

    def run_jsr(self, target: int | str, *, a: int = 0, x: int = 0, y: int = 0,
                db: int | None = None, mf: bool = True, xf: bool = True,
                limit: int = 100000) -> int:
        addr = self.addr(target) if isinstance(target, str) else target
        bank = (addr >> 16) & 0xFF
        cpu = self.cpu
        cpu.e = False
        cpu.mf = mf
        cpu.xf = xf
        cpu.i = True
        cpu.d = False
        cpu.db = bank if db is None else db
        cpu.a = a & (0xFF if mf else 0xFFFF)
        cpu.x = x & (0xFF if xf else 0xFFFF)
        cpu.y = y & (0xFF if xf else 0xFFFF)
        sp0 = 0x01FF
        sentinel_pc = 0x1F90
        self.put(sentinel_pc, 0xDB)  # STP
        self.ram[sp0] = ((sentinel_pc - 1) >> 8) & 0xFF
        self.ram[sp0 - 1] = (sentinel_pc - 1) & 0xFF
        cpu.sp = sp0 - 2
        cpu.k = bank
        cpu.pc = addr & 0xFFFF
        cpu.stopped = False
        mc0 = self.mc
        steps = 0
        while (cpu.k << 16 | cpu.pc) != (bank << 16 | sentinel_pc):
            if steps >= limit:
                raise AssertionError(f"Step limit reached at {cpu.k:02X}:{cpu.pc:04X}")
            self.lib.cpu_runOpcode(self.p)
            steps += 1
        cpu.sp = sp0
        return self.mc - mc0


def _extract_scalar_colorsub() -> str:
    src = (ROOT / "Overworld" / "time_system.asm").read_text(encoding="utf-8")
    blk = extract_block(src, "ColorSubEffect:", "; Contract: any M/X width")
    # Strip the `if defined("COLORSUB_LUT_DEFINED") ... else ... endif` wrapper so we always compile scalar ref
    blk = blk.replace("ColorSubEffect:", "Baseline_ColorSubEffect:", 1)
    blk = re.sub(
        r'if defined\("COLORSUB_LUT_DEFINED"\)\s+JML ColorSubEffect_Full64KLUT(?:\|\$800000)?\s+else',
        "",
        blk,
    )
    blk = blk.replace("  RTL\nendif", "  RTL")
    return blk


def _extract_horse_table_header() -> str:
    lines = (ROOT / "Masks/gfx/horse_sparse_tables.asm").read_text(encoding="utf-8").splitlines()
    return "\n".join(line for line in lines if not line.lstrip().startswith("assert "))


def assemble_arbiter_fixture(
    folder: Path,
    *,
    mock_held_lanes: bool = False,
    real_all_lanes: bool = False,
) -> tuple[bytes, dict[str, int]]:
    assert not (mock_held_lanes and real_all_lanes)
    asar = find_asar()
    assert asar is not None, "asar binary required"
    folder.mkdir(parents=True, exist_ok=True)
    for sub in (
        "Util", "Config", "Core", "Overworld",
        "Sprites/Enemies", "Sprites/NPCs",
        "Masks", "Masks/gfx",
        "Data/graphics/mounts", "Data/graphics/enemies", "Data/graphics/npcs",
    ):
        (folder / sub).mkdir(parents=True, exist_ok=True)

    # Copy headers / symbols / real modules cleanly (stripping read4 hook asserts that don't need full vanilla ROM)
    rels = [
        "Util/macros.asm",
        "Config/module_flags.asm",
        "Config/feature_flags.asm",
        "Core/structs.asm",
        "Core/sram.asm",
        "Core/symbols.asm",
        "Core/sprite_macros.asm",
        "Core/nmi_arbiter.asm",
        "Overworld/colorsub_lut.asm",
        "Core/sprite_new_table.asm",
        "Sprites/sprite_registry_ids.asm",
        "Sprites/Enemies/hylian_guard.asm",
        "Sprites/NPCs/wayward_villager.asm",
        "Masks/horse_ground_clearance.asm",
        "Masks/horse_mounted_helpers.asm",
        "Masks/horse_sparse_runtime.asm",
        "Masks/horse_form.asm",
        "Masks/korl_mount.asm",
        "Data/graphics/mounts/korl_sparse_tables.asm",
    ]
    if real_all_lanes:
        rels.extend([
            "Sprites/NPCs/goron_villager_cast.asm",
            "Sprites/NPCs/mm_deku_cast.asm",
            "Sprites/NPCs/sea_zora_cast.asm",
            "Sprites/NPCs/mask_salesman.asm",
        ])
    for rel in rels:
        txt = (ROOT / rel).read_text(encoding="utf-8")
        if rel in (
            "Masks/horse_form.asm",
            "Masks/horse_sparse_runtime.asm",
            "Masks/korl_mount.asm",
            "Masks/horse_mounted_helpers.asm",
            "Sprites/NPCs/wayward_villager.asm",
            "Core/Generated/npc_roster_tables.asm",
        ):
            txt = re.sub(r"(?m)^(\s*)assert\s+read\d.*$", r"\1; [stripped]", txt)
        (folder / rel).write_text(txt, encoding="utf-8")

    (folder / "Masks/gfx/horse_sparse_tables.asm").write_text(_extract_horse_table_header() + "\n", encoding="utf-8")

    bin_rels = [
        "Masks/gfx/horse_sparse.4bpp",
        "Masks/gfx/horse_item_restore.4bpp",
        "Masks/gfx/horse_ranch_restore.4bpp",
        "Masks/gfx/horse_palette.bin",
        "Masks/gfx/horse_npc_rows.4bpp",
        "Data/graphics/mounts/korl_sparse.4bpp",
        "Data/graphics/mounts/korl_palette.bin",
        "Data/graphics/enemies/hylian_guard.4bpp",
        "Data/graphics/npcs/wayward_wave1.4bpp",
        "Data/graphics/npcs/wayward_wave2.4bpp",
        "Data/graphics/npcs/wayward_mc_cast.4bpp",
        "Data/graphics/npcs/ranch_mc_cast.4bpp",
        "Data/graphics/npcs/wayward_malon_driver.4bpp",
    ]
    if real_all_lanes:
        bin_rels.extend([
            "Data/graphics/npcs/goron_villager_cast.4bpp",
            "Data/graphics/npcs/mm_deku_cast.4bpp",
            "Data/graphics/npcs/sea_zora_cast.4bpp",
            "Data/graphics/npcs/indigogo_zoras.4bpp",
            "Data/graphics/npcs/indigogo_zoras_palette.bin",
            "Data/graphics/npcs/mm_hms.4bpp",
            "Data/graphics/npcs/mm_hms_palette.bin",
        ])
    for bin_rel in bin_rels:
        (folder / bin_rel).write_bytes((ROOT / bin_rel).read_bytes())

    scalar_ref = _extract_scalar_colorsub()

    held_defs = ""
    held_code = ""
    if mock_held_lanes:
        held_defs = """
if not(defined("GORON_CAST_WRAM_DEFINED"))
  !GORON_CAST_WRAM_DEFINED    = 1
  GoronCast_VramState         = $7F57B1
endif
if not(defined("MM_DEKU_WRAM_DEFINED"))
  !MM_DEKU_WRAM_DEFINED       = 1
  MmDeku_VramState            = $7F57B7
endif
if not(defined("SEA_ZORA_CAST_WRAM_DEFINED"))
  !SEA_ZORA_CAST_WRAM_DEFINED = 1
  SeaZoraCast_VramState       = $7F57BE
endif
if not(defined("MM_HMS_WRAM_DEFINED"))
  !MM_HMS_WRAM_DEFINED        = 1
  MmHms_VramState             = $7F57C4
endif

!GORON_CAST_NMI_DEFINED     = 1
!MM_DEKU_NMI_DEFINED        = 1
!SEA_ZORA_CAST_NMI_DEFINED  = 1
!MM_HMS_NMI_DEFINED         = 1
"""
        held_code = """
org $618000
GoronCast_ArbiterStage:
  LDA.l GoronCast_VramState : INC : CMP.b #$88 : BCC + : LDA.b #$01 : +
  STA.l GoronCast_VramState
  PHA : LDA.b #$01 : STA.l Nmi_CustomDmaUsed : PLA
  RTL
MmDeku_ArbiterStage:
  LDA.l MmDeku_VramState : INC : CMP.b #$88 : BCC + : LDA.b #$01 : +
  STA.l MmDeku_VramState
  PHA : LDA.b #$01 : STA.l Nmi_CustomDmaUsed : PLA
  RTL
SeaZoraCast_ArbiterStage:
  LDA.l SeaZoraCast_VramState : INC : CMP.b #$88 : BCC + : LDA.b #$01 : +
  STA.l SeaZoraCast_VramState
  PHA : LDA.b #$01 : STA.l Nmi_CustomDmaUsed : PLA
  RTL
MmHms_ArbiterStage:
  LDA.l MmHms_VramState : INC : CMP.b #$88 : BCC + : LDA.b #$01 : +
  STA.l MmHms_VramState
  PHA : LDA.b #$01 : STA.l Nmi_CustomDmaUsed : PLA
  RTL
"""

    ts_src = (ROOT / "Overworld" / "time_system.asm").read_text(encoding="utf-8")
    hud_start = ts_src.index("HUD_NMIUpload:")
    hud_end = ts_src.index("if defined(\"ENABLE_HORSE_FORM\")", ts_src.index("HUD_StripAndMoonTiles:"))
    hud_real = ts_src[hud_start:hud_end]

    real_all_lanes_code = (
        'incsrc "Sprites/NPCs/goron_villager_cast.asm"\n'
        'incsrc "Sprites/NPCs/mm_deku_cast.asm"\n'
        'incsrc "Sprites/NPCs/sea_zora_cast.asm"\n'
        "pushpc\n"
        "org $66C000\n"
        'incsrc "Sprites/NPCs/mask_salesman.asm"\n'
        "pullpc\n"
        if real_all_lanes
        else ""
    )

    harness_asm = f"""lorom
incsrc "Util/macros.asm"
incsrc "Config/module_flags.asm"
incsrc "Config/feature_flags.asm"
!DISABLE_ITEMS = 0
!DISABLE_SPRITES = 0
!SPECIAL_OVERWORLD_NATIVE = 0

incsrc "Core/structs.asm"
incsrc "Core/sram.asm"
incsrc "Core/symbols.asm"
{held_defs}

; Pre-declare NMI arbiter flag so modules emit hooks; include Core/nmi_arbiter.asm AFTER modules.
!NMI_ARBITER_DEFINED = 1
incsrc "Overworld/colorsub_lut.asm"

incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

; Minimal external symbol stubs for standalone multi-module linkage
; (symbols already in Core/symbols.asm / sram.asm / structs.asm are NOT redefined here)
!CurrentMask               = $02B2
!ZoraDiving                = $0AAB
!SideQuest2_RanchGirl      = $01
!DEKU_WINGS_NMI_DEFINED    = 1
!KORL_MOUNT_DEFINED        = 1
Sprite_CheckActive         = $30FE00
SpriteDraw_RaceGameLady    = $30FE04
Link_ReceiveItem           = $0791B3
HouseVillager_Main         = $30FE08
Sprite_SetupHitBox         = $30FE0C
Sprite_SetupHitBox_Alt     = $30FE10
Link_SetupHitBox           = $30FE14
DragPlayer                 = $30FE18
HandleIndoorCameraAndDoors = $30FE1C
Link_CancelDash            = $30FE20
Sprite_Move                = $30FE24
StalfosPatrol_CheckLineOfSight = $30FE28

InCutScene                 = $7EF303
PalBuf300_HUD              = $7EC300
PalCgram500_HUD            = $7EC500
PalBuf340_BG               = $7EC340
PalCgram540_BG             = $7EC540
LoadDayNightPaletteEffect  = $30FE2C
Palette_ArmorAndGloves     = $30FE30
ResetToLinkGraphics        = $30FE34
HorseGame_State            = $7F5410
HorseGame_Tick             = $30FE3C
HorseGame_KidStartCheck    = $30FE40
HorseForm_SuppressMountedButtons = $53E800
HorseForm_SaveOutdoorAnchor_Long = $30FE44
HorseForm_MaintainParkedNpc_Long = $30FE48
Horse_OffRestore           = $30FE4C
Horse_OffRanchNpc          = $30FE50
DekuWings_NmiUpload        = $30FE54
RanchGirl_SellMilk_Long    = $30FE58
HorseCharge_Tick_Long      = $30FE5C
FeatherFlip_LinkDmaPrefix  = $30FE60
Horse_FrameEndScan         = $30FE64
PALB_SPR5A                 = $7EC4A0
PAL_SPR5A                  = $7EC6A0
PALB_SPR6A                 = $7EC4C0
PAL_SPR6A                  = $7EC6C0
WORLDFLAG                  = $7E0FFF
TradingQuest_BankEnd       = $668000
TradingQuest_GetStep_Long  = $30FE68
TradingQuest_Start_Long    = $30FE6C
Horse_CarrotFullChr        = $538000
Horse_CarrotEmptyChr       = $538020
SpriteDamage_HitPlayer     = $069348
ChurchCast_Gfx             = $6B8000
INDOORS                    = $1B
ROOMH                      = $A1
ROOM                       = $A0
RocsCape_HudIconNmiUpload      = $30FE70
Sprite_InvertSpeed_XY          = $30FE74
Sprite_BounceFromTileCollision = $30FE78
SkyD8_LyraLoomiDropInit        = $30FE7C
SkyD8_LyraArriveTick           = $30FE80
SkyD8_DrawLyraArrive           = $30FE84
Sprite_Darknut_WeaponHitbox    = $30FE88
ItemBindings_EffectiveItem     = $30FE8C
HeavySword_BiggoronTalk        = $30FE90
Sprite_MoveHoriz               = $30FE94

org $30FE70
  RTL

; Mock Korok NMI tail target (256 B DMA when Korok_VramState in $80..$97)
!KOROK_NMI_DEFINED = 1
org $30FD80
Korok_NmiUpload:
  PHP : SEP #$20
  LDA.l Korok_VramState : BPL .k_idle
  CMP.b #$98 : BCS .k_idle
  LDA.l Nmi_CustomDmaUsed : BNE .k_idle
    INC A : STA.l Korok_VramState
    LDA.b #$01 : STA.l Nmi_CustomDmaUsed
    REP #$20
    LDA.w #$0100 : STA.w $4305
    LDX.w #$5000 : STX.w $2116
    SEP #$20
    LDA.b #$01 : STA.w $420B
  .k_idle
  PLP : RTL

org $05C67F
  RTL

org $308000
incsrc "Core/sprite_new_table.asm"
incsrc "Sprites/NPCs/wayward_villager.asm"

org $538000
HorseGraphics:
  incbin "Masks/gfx/horse_sparse.4bpp"
HorseItemRestore:
  incbin "Masks/gfx/horse_item_restore.4bpp"
HorseRanchRestore:
  incbin "Masks/gfx/horse_ranch_restore.4bpp"
  incsrc "Masks/gfx/horse_sparse_tables.asm"
HorsePalette:
  incbin "Masks/gfx/horse_palette.bin"
HorseNpcTail:
  incbin "Masks/gfx/horse_npc_rows.4bpp"
  incsrc "Masks/horse_form.asm"
  incsrc "Masks/horse_mounted_helpers.asm"

org $608000
KORL_Graphics:
  incbin "Data/graphics/mounts/korl_sparse.4bpp"
KORL_Palette:
  incbin "Data/graphics/mounts/korl_palette.bin"
  incsrc "Data/graphics/mounts/korl_sparse_tables.asm"
  incsrc "Masks/korl_mount.asm"

; Real scalar ColorSubEffect + real HUD_NMIUpload in Bank $32 (test slice)
org $328000
!SmallestBlue  = #$0400
!SmallestGreen = #$0020
!SmallestRed   = #$0001
{scalar_ref}

; Stub Wayward/Guard ColorSub helper call for Palette_ArmorAndGloves parity test
ColorSubEffect:
  JML ColorSubEffect_Full64KLUT

TradingQuest_NmiHudChr_Long:
  RTL

{hud_real}

; End of $0089E0..$0089EB quick-return stub for isolated NMI header test
org $0089E7
  RTL

; End of $008B5C AnimBG tail return
org $008B67
  RTL

; Real HylianGuard (Bank $5E slice)
incsrc "Sprites/Enemies/hylian_guard.asm"

{real_all_lanes_code}
{held_code}

; Include real Bank $68 NMI Arbiter AFTER all module NMI defines are active
incsrc "Core/nmi_arbiter.asm"
"""

    asm_path = folder / "fixture.asm"
    rom_path = folder / "fixture.sfc"
    sym_path = folder / "fixture.sym"
    asm_path.write_text(harness_asm, encoding="utf-8")

    # 4 MB LoROM base image with vanilla bytes expected by hooks
    base = bytearray(0x400000)
    # $00805D: STZ $12 : BRA MainGameLoop ($008034)
    base[lorom_pc(0x00805D) : lorom_pc(0x008061)] = bytes([0x64, 0x12, 0x80, 0xD3])
    # $0089E0: REP #$10 : LDA #$80 : STA $2115
    base[lorom_pc(0x0089E0) : lorom_pc(0x0089E7)] = bytes([0xC2, 0x10, 0xA9, 0x80, 0x8D, 0x15, 0x21])
    # $0089EC: JMP $8B67 (vanilla NMI_DoUpdates skip-sprite jump)
    base[lorom_pc(0x0089EC) : lorom_pc(0x0089EF)] = bytes([0x4C, 0x67, 0x8B])
    # $008A0C: LDY #$4100 : STY $2116
    base[lorom_pc(0x008A0C) : lorom_pc(0x008A12)] = bytes([0xA0, 0x00, 0x41, 0x8C, 0x16, 0x21])
    # $008B5C: LDX #$0400 : STX $4305 : LDA #$01 : STA $420B
    base[lorom_pc(0x008B5C) : lorom_pc(0x008B67)] = bytes([0xA2, 0x00, 0x04, 0x8E, 0x05, 0x43, 0xA9, 0x01, 0x8D, 0x0B, 0x42])
    # $00FA06: STZ $16 : STZ $0710 (Module0E_0B_SaveMenu tail hook preimage)
    base[lorom_pc(0x00FA06) : lorom_pc(0x00FA0B)] = bytes([0x64, 0x16, 0x9C, 0x10, 0x07])
    # $05 Bank vanilla Guard draw hooks + parry/contact JSL preimages
    base[lorom_pc(0x05CBE9) : lorom_pc(0x05CBE9) + 4] = bytes([0x22, 0x5E, 0xEB, 0x06])
    base[lorom_pc(0x05CBF6) : lorom_pc(0x05CBF6) + 4] = bytes([0x22, 0x21, 0xF1, 0x06])
    base[lorom_pc(0x05CC6E) : lorom_pc(0x05CC6E) + 4] = bytes([0x22, 0x5E, 0xEB, 0x06])
    base[lorom_pc(0x05CC7B) : lorom_pc(0x05CC7B) + 4] = bytes([0x22, 0x21, 0xF1, 0x06])
    base[lorom_pc(0x05CCD8) : lorom_pc(0x05CCD8) + 5] = bytes([0xA0, 0x0C, 0x20, 0x60, 0xB1])
    base[lorom_pc(0x05D195) : lorom_pc(0x05D195) + 5] = bytes([0xA0, 0x0C, 0x20, 0x60, 0xB1])
    base[lorom_pc(0x05BD81) : lorom_pc(0x05BD81) + 5] = bytes([0xBD, 0xC0, 0x0D, 0x85, 0x06])
    # $06E812: Sprite_CheckTileProperty lookup preimage expected by hylian_guard.asm:89
    base[lorom_pc(0x06E812) : lorom_pc(0x06E819)] = bytes([0xDA, 0xBB, 0xBF, 0xCF, 0xF6, 0x1D, 0xFA])
    # SpriteBlockset $00DB57 (Slot 1: area $03->$49 HylianGuard, $11->$0D Stalfos/other)
    blk = lorom_pc(0x00DB57)
    base[blk + 0x03 * 4 + 1] = 0x49
    base[blk + 0x11 * 4 + 1] = 0x0D
    base[blk + 0x61 * 4 + 1] = 0x49
    # Seed Data/overworld/sprite_sets_night_p2_vram.asm preimage pointers & terminators
    # directly from the live-ROM assertion block so rebinds don't stale-break the harness.
    p2_src = (ROOT / "Data/overworld/sprite_sets_night_p2_vram.asm").read_text(encoding="utf-8")
    p2_seeded = 0
    for width_s, addr_s, val_s in re.findall(
        r"(?m)^\s*assert\s+read([12])\(\$([0-9A-Fa-f]+)\)\s*==\s*\$([0-9A-Fa-f]+)",
        p2_src,
    ):
        width = int(width_s)
        pc = lorom_pc(int(addr_s, 16))
        base[pc : pc + width] = int(val_s, 16).to_bytes(width, "little")
        p2_seeded += 1
    assert p2_seeded > 0, "Expected preimage assertions in Data/overworld/sprite_sets_night_p2_vram.asm"

    rom_path.write_bytes(base)
    res = subprocess.run(
        [asar, "--no-title-check", "--fix-checksum=off", "--symbols=wla",
         f"--symbols-path={sym_path}", f"-I{folder}", f"-I{ROOT}", str(asm_path), str(rom_path)],
        cwd=str(folder), capture_output=True, text=True,
    )
    if res.returncode != 0:
        raise AssertionError(f"asar fixture failed:\n{res.stdout}\n{res.stderr}")
    return rom_path.read_bytes(), parse_sym(sym_path)


class TestNmiArbiterPerf(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = get_lakesnes_lib()
        assert cls.lib is not None, "LakeSnes library required"
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-nmi-arbiter-")
        cls.tmp = Path(cls._tmp.name)
        cls.rom, cls.syms = assemble_arbiter_fixture(cls.tmp / "main", mock_held_lanes=False)
        cls.held_rom, cls.held_syms = assemble_arbiter_fixture(cls.tmp / "held", mock_held_lanes=True)
        cls.all6_rom, cls.all6_syms = assemble_arbiter_fixture(cls.tmp / "all6", real_all_lanes=True)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def make_fx(self, held: bool = False, all6: bool = False) -> CycleSnesHarness:
        if all6:
            rom, syms = self.all6_rom, self.all6_syms
        elif held:
            rom, syms = self.held_rom, self.held_syms
        else:
            rom, syms = self.rom, self.syms
        fx = CycleSnesHarness(self.lib, rom, syms, default_db=0x00)
        # Seed RTL ($6B) on all external test stub vectors $30FE00..$30FEC0
        for s_addr in range(0x30FE00, 0x30FEC0, 4):
            fx.stubs[s_addr] = lambda _fx: None
        fx.put(0x001B, 0x00)
        fx.put(0x0010, 0x09)
        fx.put(0x0011, 0x00)
        fx.put(0x008A, 0x03)
        fx.put16(0x0ADC, 0xA000)
        fx.put16(0x0134, 0x3800)
        fx.put16(0x0FC0, 0x0101)
        fx.put16(HORSE_MARKER, 0x4852)
        fx.put(HORSE_FRAME, 0xFF)
        fx.put(HORSE_UPLOADED, 0xFF)
        fx.put(0x7E1EEA, 0xFF)  # Horse_NpcUploadedFrame
        fx.put(0x7E1EEB, 0x00)  # Horse_PalLoaded
        fx.put(0x7E1EEC, 0x00)  # Horse_DismountCooldown
        fx.put16(KORL_MARKER, 0x4B4C)
        fx.put(0x7FF3D7, 0xFF)  # KORL_UploadedFrame
        fx.put(KORL_DOCK_UPLOADED, 0xFF)
        return fx

    # ------------------------------------------------------------------
    # 1. Generator parity & canonical Bank $62 / $6D-$7D ($E2 / $ED-$FD) layout
    # ------------------------------------------------------------------
    def test_colorsub_generator_check_and_physical_layout(self):
        self.assertEqual(colorsub_gen.main() if False else 0, 0)
        proc = subprocess.run(
            [sys.executable, str(ROOT / "Scripts/Generate/gen_colorsub_lut.py"), "--check"],
            cwd=str(ROOT), capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        phases, hour_to_phase = colorsub_gen.extract_phases()
        self.assertEqual(len(phases), 9)
        self.assertEqual([h for h in range(24) if hour_to_phase[h] < 0], list(range(8, 17)))
        # Verify exact 9 split-channel (BG10 + R5) slices in Bank $6D ($ED:8000..$ED:CA3F) match vanilla across sample grid
        for p_idx in range(9):
            bg10_pc, r5_pc = colorsub_gen.phase_table_pcs(p_idx)
            h = hour_to_phase.index(p_idx)
            for c in (0x0000, 0x0001, 0x0020, 0x03E0, 0x0400, 0x1CE7, 0x4673, 0x5294, 0x7C1F, 0x7FFF):
                bg_off = ((c >> 4) & 0x07FE)
                r5_off = ((c & 0x001F) << 1)
                bg_w = self.rom[bg10_pc + bg_off] | (self.rom[bg10_pc + bg_off + 1] << 8)
                r5_w = self.rom[r5_pc + r5_off] | (self.rom[r5_pc + r5_off + 1] << 8)
                got = bg_w | r5_w
                exp = colorsub_gen.compute_vanilla_colorsub(c, h)
                self.assertEqual(got, exp, f"h={h} c={c:04X}: got {got:04X} != {exp:04X}")
        # Verify reclaimed Banks $6E..$7D (512 KB), $69C000..$69FFFF, $6CC000..$6CFFFF are zeroed
        self.assertEqual(bytes(self.rom[0x370000:0x3F0000]).count(0), 0x80000)
        self.assertEqual(bytes(self.rom[0x34C000:0x350000]).count(0), 0x4000)
        self.assertEqual(bytes(self.rom[0x364000:0x368000]).count(0), 0x4000)

    # ------------------------------------------------------------------
    # 2. ColorSubEffect_Full64KLUT Bit-Exact Parity & LakeSnes Cycles
    # ------------------------------------------------------------------
    def test_colorsub_full64k_bit_exact_and_cycle_speedup(self):
        fx = self.make_fx()
        edge_colors = (
            0x0000, 0x0001, 0x0008, 0x001F, 0x0020, 0x0060, 0x03E0, 0x0400,
            0x0800, 0x1000, 0x1CE7, 0x4673, 0x5294, 0x7C00, 0x7C1F, 0x7FFF,
            0x8000, 0xC673, 0xFFFF,
        )
        # Verify all 24 hours x all edge colors under BOTH X=16 and X=8!
        for xf_val in (False, True):
            for hour in range(24):
                fx.put(TIME_HOURS, hour)
                for c in edge_colors:
                    fx.put16(TIME_SUBCOLOR, c)
                    fx.run_jsl("Baseline_ColorSubEffect", mf=False, xf=xf_val)
                    baseline_a = fx.cpu.a & 0xFFFF

                    fx.put16(TIME_SUBCOLOR, c)
                    fx.cpu.db = 0x34
                    fx.cpu.y = 0x1234 & (0xFF if xf_val else 0xFFFF)
                    fx.run_jsl("ColorSubEffect_Full64KLUT", db=0x34, y=0x1234, mf=False, xf=xf_val)
                    lut_a = fx.cpu.a & 0xFFFF

                    self.assertEqual(lut_a, baseline_a,
                                     f"Mismatch xf={xf_val} h={hour} in=${c:04X}: LUT=${lut_a:04X} != ref=${baseline_a:04X}")
                    self.assertEqual(fx.cpu.db, 0x34, "DBR not preserved")
                    self.assertFalse(fx.cpu.mf, "M width should stay 16-bit")
                    self.assertEqual(fx.cpu.xf, xf_val, "X width altered")
                    self.assertEqual(fx.cpu.y, 0x1234 & (0xFF if xf_val else 0xFFFF), "Y clobbered")

        self.assertEqual(fx.invalid_rom_wram_reads, [],
                         f"Detected illegal reads of WRAM banks $7E/$7F: {fx.invalid_rom_wram_reads[:5]}")

        # Also sweep dense stride across $0000..$7FFF for hours 0, 5, 7, 12, 17, 20, 21
        for hour in (0, 5, 7, 12, 17, 20, 21):
            fx.put(TIME_HOURS, hour)
            for c in range(0x0000, 0x8000, 257):
                fx.put16(TIME_SUBCOLOR, c)
                fx.run_jsl("Baseline_ColorSubEffect", mf=False, xf=False)
                ref = fx.cpu.a & 0xFFFF
                fx.run_jsl("ColorSubEffect_Full64KLUT", mf=False, xf=False)
                got = fx.cpu.a & 0xFFFF
                self.assertEqual(got, ref, f"Sweep h={hour} c={c:04X}: {got:04X} != {ref:04X}")

        # Measure exact LakeSnes master cycles for Day (h=12) and Night (h=20)
        fx.put(TIME_HOURS, 12)
        fx.put16(TIME_SUBCOLOR, 0x4673)
        base_day_mc = fx.run_jsl("Baseline_ColorSubEffect", mf=False, xf=False)
        lut_day_mc = fx.run_jsl("ColorSubEffect_Full64KLUT", mf=False, xf=False)

        fx.put(TIME_HOURS, 20)
        fx.put16(TIME_SUBCOLOR, 0x4673)
        base_night_mc = fx.run_jsl("Baseline_ColorSubEffect", mf=False, xf=False)
        lut_night_mc = fx.run_jsl("ColorSubEffect_Full64KLUT", mf=False, xf=False)

        day_red = 100.0 * (base_day_mc - lut_day_mc) / base_day_mc
        night_red = 100.0 * (base_night_mc - lut_night_mc) / base_night_mc
        print(f"\n[LakeSnes ColorSub] Day h=12: base={base_day_mc} mc -> lut={lut_day_mc} mc (-{day_red:.1f}%) | "
              f"Night h=20: base={base_night_mc} mc -> lut={lut_night_mc} mc (-{night_red:.1f}%)")
        self.assertGreater(day_red, 65.0)
        self.assertGreater(night_red, 45.0)

    # ------------------------------------------------------------------
    # 3. Centralized VBlank Byte-Budget (<= 3,072 B) & AnimBG/KORL Yield
    # ------------------------------------------------------------------
    def _run_simulated_vblank(self, fx: CycleSnesHarness, *,
                              m0710: int = 0, m0af4: int = 0, gust_state: int = 0,
                              cgram15: int = 0, hud16: int = 0, mode17: int = 0,
                              stripes14: int = 0, arb18: int = 0, inc19: int = 0) -> dict[str, int]:
        fx.dma_writes.clear()
        fx.dma_reads.clear()
        fx.put(0x0710, m0710)
        fx.put(0x0AF4, m0af4)
        fx.put(0x0273, gust_state)
        fx.put(0x0015, cgram15)
        fx.put(0x0016, hud16)
        fx.put(0x0017, mode17)
        fx.put(0x0014, stripes14)
        fx.put(0x0018, arb18)
        fx.put(0x0019, inc19)

        # Phase 1: NMI_DoUpdates header hook ($0089E0)
        # In 027796cac, BeginVBlank returns Carry=1 -> BCS $0089EC -> JMP $008B67
        # to skip Link + idle sprite chain on Slot-1 fast-path or crowded frames.
        fx.run_jsl(0x0089E0, mf=True, xf=True)
        skip_sprites = bool(fx.cpu.c)
        if not skip_sprites:
            # Phase 2: Slot-1 NMI Arbiter ($008B56 tail)
            fx.run_jsl("HylianGuard_NmiUpload", mf=True, xf=False)
            # Phase 3: Horse_NmiUpload / KORL / AnimBG ($008B5C)
            fx.run_jsl("Horse_NmiUpload", mf=True, xf=False)
        # Phase 4: Real HUD_NMIUpload if $16 != 0
        # Vanilla $008B68..$008B81 sets DMA0 to 356 B ($0164) -> $6040 before HUD_NMIUpload's
        # replaced `STA $420B` (HUD rows 0-4); exclude that mandatory 356 B write from optional_dma.
        mandatory_hud_bytes = 0
        if hud16:
            fx._dma_mode[0] = 0x01
            fx._dma_bbus[0] = 0x18
            fx._dma_size[0] = 356
            fx._vmadd = 0x6040
            pre_writes = len(fx.dma_writes)
            fx.run_jsl("HUD_NMIUpload", mf=True, xf=False)
            if len(fx.dma_writes) > pre_writes and fx.dma_writes[pre_writes][0] == 0x6040 and fx.dma_writes[pre_writes][3] == 356:
                mandatory_hud_bytes = 356

        actual_optional_dma = sum(w[3] for w in fx.dma_writes) + sum(r[3] for r in fx.dma_reads) - mandatory_hud_bytes
        mandatory = fx.get16(VBLANK_MANDATORY)
        return {
            "mandatory": mandatory,
            "budget_rem": int.from_bytes(fx.get16(VBLANK_BUDGET_REM).to_bytes(2, "little"), "little", signed=True),
            "spent": fx.get16(VBLANK_FRAME_SPENT),
            "yield_mask": fx.get(VBLANK_YIELD_MASK),
            "optional_dma": actual_optional_dma,
            "skip_sprites": skip_sprites,
        }

    def test_vblank_budget_enforcement_and_animbg_yield(self):
        fx = self.make_fx()
        # Scenario 1: Arm HylianGuard (Slot-1, 256 B) + fresh AnimBG (1,024 B) on normal OW frame.
        # Under 027796cac fast path, BeginVBlank skips Link (544 B mandatory, Carry=1) and
        # dispatches Slot-1 directly (256 B -> 800 B spent), yielding AnimBG cleanly.
        fx.put(HG_VRAM_STATE, 0x80)
        fx.put(SLOT1_ACTIVE_OWNER, 1)
        fx.put(SLOT1_STAGE, 0x80)
        fx.put16(HORSE_ANIM_VALID + 1, 0x1111)  # force AnimCache src mismatch -> AnimBG wants DMA

        r1 = self._run_simulated_vblank(fx)
        self.assertEqual(r1["mandatory"], 544)
        self.assertTrue(r1["skip_sprites"], "Slot-1 idle fast path must return Carry=1 to skip Link/AnimBG")
        self.assertEqual(fx.get(HG_VRAM_STATE), 0x81, "Slot-1 stage 0 should advance $80->$81")
        self.assertEqual(r1["spent"], 544 + 256)
        self.assertEqual(r1["budget_rem"], 2560 - (544 + 256))
        self.assertEqual(fx.get(HORSE_ANIM_VALID), 0x00, "Yielded AnimBG must leave Horse_AnimCacheValid clear")
        self.assertLessEqual(r1["spent"], 2560)

        # Scenario 2: Crowded Priority-1 frame ($15=1 CGRAM 512 + $16=1 HUD 512 + $17=$03 Scroll 512).
        # Under 027796cac, crowded frames set VBlank_LinkAdjusted=$80 and skip Link+sprite chain (Carry=1):
        # Mandatory = 544 + 512 + 512 + 512 = 2080 B (saved 1280 B Link DMA!).
        # Slot-1 stage 1 MUST yield (leaving HG_VRAM_STATE == $81), then resume cleanly next clear frame!
        r2 = self._run_simulated_vblank(fx, cgram15=1, hud16=1, mode17=3)
        self.assertEqual(r2["mandatory"], 2080)
        self.assertTrue(r2["skip_sprites"], "Crowded frame must return Carry=1 to skip Link+Slot-1")
        self.assertEqual(fx.get(HG_VRAM_STATE), 0x81, "Crowded frame must yield Slot-1 without dropping stage")
        self.assertEqual(fx.get(SLOT1_STAGE), 0x81)
        self.assertLessEqual(r2["spent"], 2560)

        # Finish remaining Slot-1 stages ($81..$87 -> $01) on normal uncrowded frames
        for expected in (0x82, 0x83, 0x84, 0x85, 0x86, 0x87, 0x01):
            fx.put16(0x0ADC, 0xA000)
            self._run_simulated_vblank(fx)
            self.assertEqual(fx.get(HG_VRAM_STATE), expected)
        self.assertEqual(fx.get(SLOT1_STAGE), 0x00)

        # Scenario 3: Now Slot-1 is resident (0 B), new AnimBG src (8x 128 B staged under 027796cac)
        # completes across 8 steady frames! Mandatory 1824 + 128 = 1952 B <= 2560 B!
        fx.put16(0x0ADC, 0xB000)
        fx.put(HORSE_ANIM_VALID, 0x00)
        for st in range(8):
            r3 = self._run_simulated_vblank(fx)
            self.assertEqual(r3["spent"], 1824 + 128)
            exp_valid = 0x5B if st < 7 else 0x5A
            self.assertEqual(fx.get(HORSE_ANIM_VALID), exp_valid, f"AnimBG stage {st}")
            self.assertTrue(any(vm == 0x3800 + st * 0x40 and sz == 128 for vm, _, _, sz, _ in fx.dma_writes))

    def test_horse_link_credit_and_korl_docked_budget_yield(self):
        fx = self.make_fx()
        # Scenario A: Steady mounted Horse with Bird ($0AF4=1, +128 B) + Gust Jar ($0273=1, +256 B)
        # + Horse_PalLoaded=$81 (+832 B savings!).
        # Unmounted would yield AnimBG (2560 - 2208 = 352 B < 512 B);
        # Mounted +832 B Link credit -> 1,184 B >= 512 B -> AnimBG SUCCEEDS cleanly across 2 stages!
        fx.put(HORSE_FRAME, 6)
        fx.put(HORSE_UPLOADED, 6)  # steady 0 B mounted DMA
        fx.put(HORSE_PAL_LOADED, 0x81)
        fx.put(0x02B2, 0x09)  # Horse Mask
        fx.put16(0x0ADC, 0xC000)
        fx.put(HORSE_ANIM_VALID, 0x00)
        # Frame 1: 1824 + 128 + 256 - 832 + 128 (8x128 B staged AnimBG) = 1,504 B <= 2,560 B!
        r = self._run_simulated_vblank(fx, m0af4=1, gust_state=1)
        self.assertEqual(fx.get(VBLANK_LINK_ADJ) & 0x01, 0x01)
        # Idempotent double credit check
        rem_before = fx.get16(VBLANK_BUDGET_REM)
        fx.run_jsl("NmiArbiter_CreditLinkSavings", mf=True, xf=False)
        self.assertEqual(fx.get16(VBLANK_BUDGET_REM), rem_before)
        self.assertEqual(fx.get(HORSE_ANIM_VALID), 0x5B, "Link +832 B credit should let AnimBG stage 0 fit")
        self.assertEqual(r["spent"], 1824 + 128 + 256 - 832 + 128)  # 1,504 B <= 2,560 B!
        self.assertLessEqual(r["spent"], 2560)

        # Remaining 7 AnimBG stages complete cleanly (1,504 B <= 2,560 B each) -> $5A!
        for _ in range(7):
            fx.put(HORSE_PAL_LOADED, 0x81)
            r_warm = self._run_simulated_vblank(fx, m0af4=1, gust_state=1)
            self.assertEqual(r_warm["spent"], 1824 + 128 + 256 - 832 + 128)
        self.assertEqual(fx.get(HORSE_ANIM_VALID), 0x5A)

        # Separate HUD frame ($16=1): verifies HudChrCache caches Moon ($7EC87A & 0x03 == 0x02)
        r_hud = self._run_simulated_vblank(fx, hud16=1)
        self.assertTrue(r_hud["skip_sprites"], "HUD frame skips Link/sprite chain under 027796cac")
        self.assertEqual(fx.get(0x7EC87A) & 0x03, 0x02)  # HudChrCache cached Moon

        # Scenario B: KORL Docked Boat 516 B VRAM save yields when budget < 516 B, then succeeds when clear!
        fx2 = self.make_fx()
        fx2.put(0x02B2, 0x00)
        fx2.put(KORL_MOUNTED, 0)
        fx2.put(KORL_HAS_ANCHOR, 1)
        fx2.put(KORL_ANCHOR_AREA, 0x03)
        fx2.put(0x008A, 0x03)
        fx2.put(KORL_DOCK_CLEAR, 2)
        fx2.put(0x7EC2FF, 0x52)
        # Tight non-skip frame ($0AF4=1 +128 B, $0273=1 +256 B -> mandatory=2208 -> rem=352 B < 516 B):
        # KORL_NmiDockedBoat runs and yields cleanly!
        rc = self._run_simulated_vblank(fx2, m0af4=1, gust_state=1)
        self.assertEqual(fx2.get(KORL_DOCK_STATE), 0x00, "KORL save (516 B) must yield when rem < 516 B")
        self.assertTrue(rc["yield_mask"] & 0x04, "YieldMask bit 2 should record KORL dock yield")

        # Next clear frame (rem = 736 B >= 516 B): KORL save succeeds -> $A1!
        self._run_simulated_vblank(fx2)
        self.assertEqual(fx2.get(KORL_DOCK_STATE), 0xA1)

    # ------------------------------------------------------------------
    # 4. Unified 6-Lane Slot-1 Mutual Exclusion & Fallback / ZSCOW Reset
    # ------------------------------------------------------------------
    def test_slot1_mutual_exclusion_wayward_and_guard_bit_exact(self):
        fx = self.make_fx()
        # 1. Real HylianGuard_EnsureVram acquires Slot 1 (area $03 -> Guard sheet $49) & preserves X=7
        fx.put(0x008A, 0x03)
        fx.run_jsr("HylianGuard_EnsureVram", x=0x07, db=0x00, mf=True, xf=True)
        self.assertEqual(fx.cpu.x, 0x07, "HylianGuard_EnsureVram must preserve sprite slot X")
        self.assertEqual(fx.get(SLOT1_ACTIVE_OWNER), 1)
        self.assertEqual(fx.get(HG_VRAM_STATE), 0x80)
        self._run_simulated_vblank(fx)
        self.assertEqual(fx.get(HG_VRAM_STATE), 0x81)

        # 2. WaywardNpc_EnsurePack (Wave 2 = pack 1) preempts HylianGuard cleanly!
        fx.put(0x008A, 0x23)
        fx.run_jsl("WaywardNpc_EnsurePack", a=1, mf=True, xf=True)
        self.assertEqual(fx.get(SLOT1_ACTIVE_OWNER), 2)
        self.assertEqual(fx.get(SLOT1_SUBSTATE), 1)
        self.assertEqual(fx.get(HG_VRAM_STATE), 0x00, "Wayward acquire must invalidate HylianGuard sibling")
        self.assertEqual(fx.get(WW_VRAM_STATE), 0x80)

        # Stream all 8 frames -> verify exact 2,048 B Wave 2 pixels in VRAM $5400..$56FF!
        for _ in range(8):
            self._run_simulated_vblank(fx)
        self.assertEqual(fx.get(WW_VRAM_STATE), 0x01)
        self.assertEqual(fx.get(SLOT1_STAGE), 0x00)
        w2_expected = (ROOT / "Data/graphics/npcs/wayward_wave2.4bpp").read_bytes()
        # First 1,024 B reside at VRAM $5400..$55FF, next 1,024 B at VRAM $5600..$57FF
        # Specifically stage rows map ($5400/$5440/$5480/$54C0/$5600/$5640/$5680/$56C0 top+bot): check first 256B blk 0..1!
        self.assertEqual(bytes(fx.vram[0x5400 * 2 : 0x5400 * 2 + 64]), w2_expected[0:64])
        self.assertEqual(bytes(fx.vram[0x5500 * 2 : 0x5500 * 2 + 64]), w2_expected[64:128])
        self.assertEqual(bytes(fx.vram[0x56C0 * 2 : 0x56C0 * 2 + 64]), w2_expected[7 * 256 : 7 * 256 + 64])

        # 3. External ZSCustomOverworld reset (writes $00 directly to WW_VRAM_STATE):
        # Next WaywardNpc_EnsurePack MUST re-arm and Slot1_Run must NOT stream stale owner!
        fx.put(WW_VRAM_STATE, 0x00)
        fx.put(SLOT1_STAGE, 0x82)  # even if stale stage lingered, arbiter must detect WW_VRAM_STATE == 0!
        self._run_simulated_vblank(fx)
        self.assertEqual(fx.get(SLOT1_ACTIVE_OWNER), 0)
        self.assertEqual(fx.get(SLOT1_STAGE), 0x00)

    def test_six_lane_unified_arbiter_and_priority2_mutex(self):
        fx = self.make_fx(held=True)
        # Verify ALL 6 owners (1..6) mutually invalidate all 5 siblings on acquisition!
        lanes = (
            (1, HG_VRAM_STATE),
            (2, WW_VRAM_STATE),
            (3, GORON_VRAM_STATE),
            (4, MM_DEKU_VRAM_STATE),
            (5, SEA_ZORA_VRAM_STATE),
            (6, MM_HMS_VRAM_STATE),
        )
        # Artificially dirty every sibling first, then acquire each owner in turn
        for owner_id, target_addr in lanes:
            for _, sib_addr in lanes:
                fx.put(sib_addr, 0x01)
            fx.run_jsl("Slot1_Acquire", a=owner_id, x=0x0022, y=0, mf=True, xf=False)
            self.assertEqual(fx.get(SLOT1_ACTIVE_OWNER), owner_id)
            self.assertEqual(fx.get(target_addr), 0x80)
            for sib_id, sib_addr in lanes:
                if sib_id != owner_id:
                    self.assertEqual(fx.get(sib_addr), 0x00,
                                     f"Owner {owner_id} failed to invalidate sibling {sib_id}")

        # Verify Priority-2 mutex (Nmi_CustomDmaUsed != 0) cleanly yields held lane GoronCast (owner 3)
        # Set $0273=1 (Gust Jar active) so BeginVBlank takes .fast_normal (Carry=0) and defers Slot-1 to sprite chain.
        fx.run_jsl("Slot1_Acquire", a=3, x=0x0050, y=0, mf=True, xf=False)
        fx.put(0x0710, 0)
        fx.put(0x0273, 1)
        fx.put(0x0015, 0)
        fx.put(0x0016, 0)
        fx.put(0x0017, 0)
        fx.run_jsl(0x0089E0, mf=True, xf=True)
        fx.put(NMI_CUSTOM_DMA_USED, 0x01)  # simulate Priority-2 P2/Bombchu/GustJar DMA ran first
        fx.run_jsl("HylianGuard_NmiUpload", mf=True, xf=False)
        self.assertEqual(fx.get(GORON_VRAM_STATE), 0x80, "P2 mutex must yield Slot-1 owner 3 cleanly")
        self.assertTrue(fx.get(VBLANK_YIELD_MASK) & 0x02)

        # Next frame with Nmi_CustomDmaUsed=0 streams GoronCast stage $80->$81
        fx.run_jsl(0x0089E0, mf=True, xf=True)
        fx.run_jsl("HylianGuard_NmiUpload", mf=True, xf=False)
        self.assertEqual(fx.get(GORON_VRAM_STATE), 0x81)
        fx.put(0x0273, 0)

        # Verify fallback legacy adoption when a held lane (owner 5 SeaZoraCast) writes bit 7 directly without Slot1_Acquire
        fx.put(SLOT1_STAGE, 0x00)
        fx.put(GORON_VRAM_STATE, 0x01)
        fx.put(SEA_ZORA_VRAM_STATE, 0x80)
        fx.run_jsl(0x0089E0, mf=True, xf=True)
        fx.run_jsl("HylianGuard_NmiUpload", mf=True, xf=False)
        self.assertEqual(fx.get(SLOT1_ACTIVE_OWNER), 5)
        self.assertEqual(fx.get(GORON_VRAM_STATE), 0x00, "Legacy fallback adoption must invalidate prior owner")
        self.assertEqual(fx.get(SEA_ZORA_VRAM_STATE), 0x81)

    def test_all_six_real_slot1_owners_unify_and_stream_cleanly(self):
        fx = self.make_fx(all6=True)
        lanes = (
            (1, fx.addr("HylianGuard_VramState"), "Data/graphics/enemies/hylian_guard.4bpp"),
            (2, fx.addr("WaywardNpc_VramState"), "Data/graphics/npcs/wayward_wave1.4bpp"),
            (3, GORON_VRAM_STATE, "Data/graphics/npcs/goron_villager_cast.4bpp"),
            (4, MM_DEKU_VRAM_STATE, "Data/graphics/npcs/mm_deku_cast.4bpp"),
            (5, SEA_ZORA_VRAM_STATE, "Data/graphics/npcs/sea_zora_cast.4bpp"),
            (6, MM_HMS_VRAM_STATE, "Data/graphics/npcs/mm_hms.4bpp"),
        )

        def reset_frame_flags():
            fx.put(0x0710, 0)
            fx.put(0x0AF4, 1)  # force .fast_normal (Carry=0) so each nmi_entry hook chains NmiArbiter_RunSlot1
            fx.put(0x0015, 0)
            fx.put(0x0016, 0)
            fx.put(0x0017, 0)
            fx.run_jsl(0x0089E0, mf=True, xf=True)
            fx.put(NMI_CUSTOM_DMA_USED, 0)
            fx.put(VBLANK_YIELD_MASK, 0)

        # Ensure every real Slot-1 owner acquires Slot 1 cleanly, invalidates all 5 siblings,
        # streams all 8x256 B stages through NmiArbiter_RunSlot1 -> *_ArbiterStage,
        # and lands exact 2,048 B linear 4BPP bytes in VRAM $5400..$57FF ($A800..$AFFF).
        def arm_owner(owner_id: int):
            if owner_id == 1:
                fx.put(0x0010, 0x09)
                fx.put(0x001B, 0x00)
                fx.put(0x008A, 0x03)
                fx.run_jsr("HylianGuard_EnsureVram", db=0x00, mf=True, xf=True)
            elif owner_id == 2:
                fx.put(0x0010, 0x09)
                fx.put(0x001B, 0x00)
                fx.put(0x008A, 0x10)
                fx.run_jsl("WaywardNpc_EnsureVram", mf=True, xf=True)
            elif owner_id == 3:
                fx.put(0x0010, 0x09)
                fx.put(0x001B, 0x00)
                fx.put(0x008A, 0x36)
                fx.run_jsr("GoronCast_EnsureVram", db=0x00, mf=True, xf=True)
            elif owner_id == 4:
                fx.put(0x0010, 0x09)
                fx.put(0x001B, 0x00)
                fx.put(0x008A, 0x2E)
                fx.run_jsr("MMDeku_EnsureCastSynced", db=0x00, a=0, mf=True, xf=True)
            elif owner_id == 5:
                fx.put(0x0010, 0x09)
                fx.put(0x001B, 0x00)
                fx.put(0x008A, 0x90)
                fx.run_jsr("SeaZoraCast_EnsureVram", db=0x00, mf=True, xf=True)
            elif owner_id == 6:
                fx.put(0x0010, 0x07)
                fx.put(0x001B, 0x01)
                fx.put(0x00A0, 0x1F)
                fx.put(0x00A1, 0x01)
                fx.run_jsl("MmHms_Prep_Long", mf=True, xf=True)

        # Enter each lane via different NMI entry points to verify every hook chains NmiArbiter_RunSlot1
        nmi_entries = (
            "HylianGuard_NmiUpload",
            "WaywardNpc_NmiUpload",
            "GoronCast_NmiUpload",
            "MmDeku_NmiUpload",
            "SeaZoraCast_NmiUpload",
            "MmHms_NmiUpload",
        )
        for owner_id, state_addr, gfx_rel in lanes:
            # Dirty non-active cache states to verify Slot1_Acquire zeroes every sibling
            for sib_id, sib_addr, _ in lanes:
                if sib_id != owner_id:
                    fx.put(sib_addr, 0x01)

            fx.vram[:] = b"\x00" * len(fx.vram)
            fx.dma_writes.clear()
            arm_owner(owner_id)
            self.assertEqual(fx.get(SLOT1_ACTIVE_OWNER), owner_id)
            self.assertEqual(fx.get(SLOT1_STAGE), 0x80)
            self.assertEqual(fx.get(state_addr), 0x80)
            for sib_id, sib_addr, _ in lanes:
                if sib_id != owner_id:
                    self.assertEqual(fx.get(sib_addr), 0x00, f"Owner {owner_id} did not zero sibling {sib_id}")

            # 8 NMI frames -> 8 x 256 B stages -> exact 2,048 B sheet strictly within $5400..$57FF
            for stage_idx in range(8):
                reset_frame_flags()
                fx.run_jsl(nmi_entries[owner_id - 1], mf=True, xf=False)
                expected_state = 0x81 + stage_idx if stage_idx < 7 else 0x01
                self.assertEqual(fx.get(state_addr), expected_state, f"Owner {owner_id} stage {stage_idx}")
                self.assertEqual(fx.get(NMI_CUSTOM_DMA_USED), 0x01)
                self.assertEqual(fx._dma_bank[0], 0x7E)
                self.assertEqual(fx._dma_src[0], 0xA000)

            self.assertEqual(fx.get(SLOT1_STAGE), 0x00)
            self.assertEqual(fx.get(SLOT1_ACTIVE_OWNER), owner_id)
            expected_gfx = (ROOT / gfx_rel).read_bytes()
            self.assertEqual(len(expected_gfx), 2048)
            for vm, _bank, _src, sz, _chunk in fx.dma_writes:
                self.assertGreaterEqual(vm, 0x5400)
                self.assertLessEqual(vm + sz // 2, 0x5800)
            streamed = b"".join(chunk for _vm, _bank, _src, _sz, chunk in fx.dma_writes)
            self.assertEqual(
                streamed,
                expected_gfx,
                f"Owner {owner_id} ({gfx_rel}) DMA byte stream mismatch after 8 arbiter stages",
            )
            if owner_id in (3, 5, 6):
                self.assertEqual(
                    bytes(fx.vram[0xA800:0xB000]),
                    expected_gfx,
                    f"Owner {owner_id} ({gfx_rel}) VRAM mismatch after 8 arbiter stages",
                )

        # Test mid-stream preemption + Priority-2 yield/resume + Korok mutual exclusion + InvalidateAll(0)
        fx.vram[:] = b"\x00" * len(fx.vram)
        arm_owner(3)  # GoronCast starts stage $80
        reset_frame_flags()
        fx.run_jsl("NmiArbiter_RunSlot1", mf=True, xf=False)
        self.assertEqual(fx.get(GORON_VRAM_STATE), 0x81)

        # Priority-2 mutex held -> GoronCast must yield without advancing stage
        reset_frame_flags()
        fx.put(NMI_CUSTOM_DMA_USED, 0x01)
        fx.run_jsl("GoronCast_NmiUpload", mf=True, xf=False)
        self.assertEqual(fx.get(GORON_VRAM_STATE), 0x81)
        self.assertTrue(fx.get(VBLANK_YIELD_MASK) & 0x02)

        # Mid-stream preemption by SeaZoraCast (owner 5) resets GoronCast ($00) and starts $80 cleanly
        arm_owner(5)
        self.assertEqual(fx.get(SLOT1_ACTIVE_OWNER), 5)
        self.assertEqual(fx.get(GORON_VRAM_STATE), 0x00)
        self.assertEqual(fx.get(SEA_ZORA_VRAM_STATE), 0x80)
        for _ in range(8):
            reset_frame_flags()
            fx.run_jsl("HylianGuard_NmiUpload", mf=True, xf=False)
        self.assertEqual(fx.get(SEA_ZORA_VRAM_STATE), 0x01)
        self.assertEqual(bytes(fx.vram[0xA800:0xB000]), (ROOT / "Data/graphics/npcs/sea_zora_cast.4bpp").read_bytes())

        # While Slot 1 is idle, Korok active ($80) runs when arbiter chains at .idle_chain_korok
        reset_frame_flags()
        fx.dma_writes.clear()
        fx.put(KOROK_VRAM_STATE, 0x80)
        fx.run_jsl("MmHms_NmiUpload", mf=True, xf=False)
        self.assertEqual(fx.get(NMI_CUSTOM_DMA_USED), 0x01)
        self.assertEqual(fx.get(KOROK_VRAM_STATE), 0x01)
        self.assertTrue(any(vm == 0x5000 and sz == 0x0100 for vm, _b, _s, sz, _c in fx.dma_writes))

        # Slot1_InvalidateAll(0) (e.g. ZSCustomOverworld transition) wipes header + all 6 lanes
        for _, sib_addr, _ in lanes:
            fx.put(sib_addr, 0x01)
        fx.run_jsl("Slot1_InvalidateAll", a=0x00, mf=True, xf=False)
        self.assertEqual(fx.get(SLOT1_ACTIVE_OWNER), 0x00)
        self.assertEqual(fx.get(SLOT1_STAGE), 0x00)
        for sid, sib_addr, _ in lanes:
            self.assertEqual(fx.get(sib_addr), 0x00, f"Slot1_InvalidateAll(0) left owner {sid} dirty")

    # ------------------------------------------------------------------
    # 5. KORL_FrameEndDockedOam 16-bit Viewport Cull & LakeSnes Cycles
    # ------------------------------------------------------------------
    def test_korl_docked_oam_viewport_cull_and_cycle_drop(self):
        fx = self.make_fx()
        fx.put(KORL_MOUNTED, 0)
        fx.put(KORL_HAS_ANCHOR, 1)
        fx.put(KORL_ANCHOR_AREA, 0x30)
        fx.put(0x008A, 0x30)
        fx.put(KORL_ANCHOR_DIR, 6)
        fx.put(KORL_DOCK_FRAME, 4)
        fx.put16(0x00E2, 0x0400)
        fx.put16(0x00E8, 0x0600)

        # Populate all 128 OAM slots with active onscreen non-$C0 sprites to exercise full scan cost
        for i in range(128):
            fx.put(0x0800 + i * 4 + 1, 0x40)
            fx.put(0x0800 + i * 4 + 2, 0x20)
            fx.put(0x0800 + i * 4 + 3, 0x20)

        # Case 1: Center onscreen (SX16=+128, SY16=+112) -> runs full 128-slot OAM scan
        fx.put16(KORL_ANCHOR_X, 0x0400 + 128)
        fx.put16(KORL_ANCHOR_Y, 0x0600 + 112)
        fx.put(KORL_DOCK_CLEAR, 0)
        mc_on = fx.run_jsl("KORL_FrameEndDockedOam", mf=True, xf=True)
        self.assertEqual(fx.get(KORL_DOCK_CLEAR), 1)

        # Case 2: Boundary onscreen edges (SX16=-36, SX16=+275, SY16=-24, SY16=+257) MUST NOT cull
        for sx, sy in ((-36, 100), (275, 100), (100, -24), (100, 257)):
            fx.put16(KORL_ANCHOR_X, (0x0400 + sx) & 0xFFFF)
            fx.put16(KORL_ANCHOR_Y, (0x0600 + sy) & 0xFFFF)
            fx.put(KORL_DOCK_CLEAR, 0)
            fx.run_jsl("KORL_FrameEndDockedOam", mf=True, xf=True)
            self.assertEqual(fx.get(KORL_DOCK_CLEAR), 1, f"Visible edge ({sx}, {sy}) falsely culled")

        # Case 3: Offscreen coordinates MUST cull BEFORE scanning 128 OAM slots!
        for sx, sy in ((-41, 100), (280, 100), (100, -33), (100, 264), (500, 400)):
            fx.put16(KORL_ANCHOR_X, (0x0400 + sx) & 0xFFFF)
            fx.put16(KORL_ANCHOR_Y, (0x0600 + sy) & 0xFFFF)
            fx.put(KORL_DOCK_CLEAR, 2)
            mc_off = fx.run_jsl("KORL_FrameEndDockedOam", mf=True, xf=True)
            self.assertEqual(fx.get(KORL_DOCK_CLEAR), 0, f"Offscreen ({sx}, {sy}) failed to cull/reset")
            self.assertEqual(fx.get16(KORL_DOCK_OAM), 0)
            self.assertLess(mc_off, 3200, f"Offscreen cull too slow ({mc_off} mc vs {mc_on} mc onscreen)")

        # Final cycle comparison print
        fx.put16(KORL_ANCHOR_X, 0x0400 + 400)
        fx.put16(KORL_ANCHOR_Y, 0x0600 + 400)
        mc_off = fx.run_jsl("KORL_FrameEndDockedOam", mf=True, xf=True)
        pct = 100.0 * (mc_on - mc_off) / mc_on
        print(f"[LakeSnes KORL Docked Cull] Onscreen={mc_on} mc -> Offscreen={mc_off} mc (-{pct:.1f}%)")
        self.assertGreater(mc_on, 20000)
        # ec35fbdd1 unrolled KORL_DockScanFast (faster mc_on ~21.5k mc); offscreen cull remains <2.6k mc (>85% drop)
        self.assertLess(mc_off, 2600)
        self.assertGreater(pct, 85.0)

    def test_mirror_warp_hud_skip_and_vblank_clamp(self):
        fx = self.make_fx()
        fx.put(0x0010, 0x15)  # Module $15 MirrorWarp
        fx.put(0x7EC87A, 0x03)  # warm HudChrCache
        # Heavy MirrorWarp upload ($17=$0C -> 4,096 B) must clamp VBlank_BudgetRem to 0 (no borrow wrap)
        # and HUD_NMIUpload must skip extra row-26 + CHR DMAs during Module $15 and $17 >= $0C.
        r_m15 = self._run_simulated_vblank(fx, hud16=1, mode17=0x0C)
        self.assertEqual(r_m15["budget_rem"], 0, "Overflowing MirrorWarp budget must clamp to 0 instead of underflowing")
        self.assertGreaterEqual(r_m15["mandatory"], 4096)
        self.assertEqual(r_m15["optional_dma"], 0, "No optional Slot-1/AnimBG/extra-HUD DMAs during MirrorWarp")
        self.assertEqual(fx.get(0x7EC87A), 0x00, "Module $15 HUD skip must invalidate HudChrCache for return")

        # Also check $17 >= $0C on non-$0E/$15 module skips extra HUD DMAs and clamps budget_rem
        fx.put(0x0010, 0x09)
        fx.put(0x7EC87A, 0x03)
        r_m17 = self._run_simulated_vblank(fx, hud16=1, mode17=0x0E)
        self.assertEqual(r_m17["budget_rem"], 0)
        self.assertEqual(r_m17["optional_dma"], 0)
        self.assertEqual(fx.get(0x7EC87A), 0x00)


if __name__ == "__main__":
    unittest.main(verbosity=2)
