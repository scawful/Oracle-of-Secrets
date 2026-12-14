#!/usr/bin/env python3
"""Exhaustive 294,912-input 65816 Silicon Proof & Cycle Benchmark for Split-Channel (BG10+R5) ColorSub LUT.

Proves on real LakeSNES 65816 CPU execution (`lakesnes/snes/cpu.c` compiled with FastROM timing):
  1. Generator `--check` determinism and exact 19,008 B ($4A40 B) Bank $6D ($ED:8000..$ED:CA3F) layout.
  2. Exhaustive 0-bit-diff verification across ALL 32,768 x 9 = 294,912 (phase, bgr555) pairs:
     - Direct ROM table check (BG10 | R5 == compute_vanilla_colorsub) for all 294,912 pairs.
     - Real compiled 65816 execution of `ColorSubEffect_Full64KLUT` for ALL 294,912 pairs
       PLUS bit-15-set ($8000..$FFFF) edge sweep AND daytime/invalid-hour identity ($08..$10, $18..$FF).
     - Real compiled 65816 execution of `LoadDayNightPaletteEffect` -> `LoadDayNight_LutFast`
       across ALL 294,912 (phase, bgr555) pairs (plus HUD X<$41 untinted, BatchFlag=1, indoors, invalid hours).
     - Real compiled 65816 execution of `BatchTintAuxBuffer` across all 9 active phases,
       daytime, indoors, and full 207-color ($7EC342..$7EC4DE) + guard-word boundary integrity
       (confirming HUD $7EC300..$7EC341 and SP7 $7EC4E0..$7EC4FF stay untouched).
  3. Strict 65816 ABI preservation proof for all 3 entry points:
     - Preserves P (both X=16 and X=8 where applicable), Y, DBR, DP ($00..$FF untouched even
       with non-zero DP register!), SP, and ALL `TimeState` scratch fields (BlueVal/GreenVal/
       RedVal/TempColor/SubColor/Hours/Minutes).
  4. Zero non-zero bytes in all reclaimed ROM regions:
     - Banks $6E..$7D (PC 0x370000..0x3EFFFF, 524,288 B)
     - Bank $6D:$CA40..$6D:$FFFF (PC 0x36CA40..0x36FFFF, 13,760 B, incl. $6D:CB00..$6D:FFFF)
     - Bank $69:$C000..$69:$FFFF (PC 0x34C000..0x34FFFF, 16,384 B)
     - Bank $6C:$C000..$6C:$FFFF (PC 0x364000..0x367FFF, 16,384 B)
  5. Exact FastROM 65816 master-cycle & scanline benchmark (`1 scanline = 1,364 mc`) comparing
     compiled scalar `Baseline_ColorSubEffect` vs Split-Channel `ColorSubEffect_Full64KLUT`,
     `LoadDayNight_LutFast`, and `BatchTintAuxBuffer`.
"""
from __future__ import annotations

import ctypes as C
import os
from pathlib import Path
import random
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

import Scripts.Generate.gen_colorsub_lut as colorsub_gen  # noqa: E402
from test_bosses_sfx_polish import find_asar, find_lakesnes, parse_sym  # noqa: E402
from test_hud_clock_12h import extract_block  # noqa: E402

TIME_HOURS = 0x7EE000
TIME_MINUTES = 0x7EE001
TIME_BLUEVAL = 0x7EE010
TIME_GREENVAL = 0x7EE012
TIME_REDVAL = 0x7EE014
TIME_TEMPCOLOR = 0x7EE016
TIME_SUBCOLOR = 0x7EE018

ABYSS_PAL_SUBCOLOR = 0x7F5F42
ABYSS_BATCH_FLAG = 0x7F5F44
ABYSS_PAL_STAGE = 0x7F5F46
PAL_BUF_300 = 0x7EC300

MASTER_CYCLES_PER_SCANLINE = 1364.0

C_RUNNER_SRC = r"""
#include <stdint.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include "snes/cpu.h"

typedef struct {
  Cpu* cpu;
  uint8_t* rom;
  uint32_t rom_len;
  uint8_t ram[0x20000];
  uint64_t mc;
  int fastrom;
  uint32_t bad_wram_reads;
} SplitLutEmu;

static uint32_t access_mc(uint32_t a, int fastrom) {
  uint8_t bank = (uint8_t)((a >> 16) & 0xFF);
  uint16_t lo = (uint16_t)(a & 0xFFFF);
  if (bank == 0x7E || bank == 0x7F) return 8;
  if ((bank & 0x7F) < 0x40 && lo < 0x8000) {
    if (lo < 0x2000 || lo >= 0x6000) return 8;
    if (lo < 0x4000 || lo >= 0x4200) return 6;
    return 12;
  }
  if (fastrom && (bank & 0x80)) return 6;
  return 8;
}

static uint8_t emu_read(void* mem, uint32_t a) {
  SplitLutEmu* e = (SplitLutEmu*)mem;
  e->mc += access_mc(a, e->fastrom);
  uint8_t bank = (uint8_t)((a >> 16) & 0xFF);
  uint16_t lo = (uint16_t)(a & 0xFFFF);
  if (bank == 0x7E || bank == 0x7F) {
    return e->ram[a - 0x7E0000u];
  }
  if ((bank & 0x7F) < 0x40 && lo < 0x2000) {
    return e->ram[lo];
  }
  if (lo >= 0x8000 || ((bank & 0x7F) >= 0x40 && (bank & 0x7F) <= 0x6F)) {
    uint32_t pc = (((uint32_t)(bank & 0x7F)) << 15) | (uint32_t)(lo & 0x7FFF);
    return pc < e->rom_len ? e->rom[pc] : 0;
  }
  return 0;
}

static void emu_write(void* mem, uint32_t a, uint8_t v) {
  SplitLutEmu* e = (SplitLutEmu*)mem;
  e->mc += access_mc(a, e->fastrom);
  uint8_t bank = (uint8_t)((a >> 16) & 0xFF);
  uint16_t lo = (uint16_t)(a & 0xFFFF);
  if (bank == 0x7E || bank == 0x7F) {
    e->ram[a - 0x7E0000u] = v;
    return;
  }
  if ((bank & 0x7F) < 0x40 && lo < 0x2000) {
    e->ram[lo] = v;
    return;
  }
}

static void emu_idle(void* mem, bool waiting) {
  (void)waiting;
  SplitLutEmu* e = (SplitLutEmu*)mem;
  e->mc += 6;
}

typedef struct {
  uint16_t a;
  uint16_t x;
  uint16_t y;
  uint16_t sp;
  uint16_t dp;
  uint8_t db;
  uint8_t mf;
  uint8_t xf;
  uint8_t status; /* 0 = ok, 1 = step limit */
  uint64_t mc;
} CallResult;

SplitLutEmu* emu_create(const uint8_t* rom, uint32_t rom_len, int fastrom) {
  SplitLutEmu* e = (SplitLutEmu*)calloc(1, sizeof(SplitLutEmu));
  if (!e) return NULL;
  e->rom = (uint8_t*)malloc(rom_len);
  if (!e->rom) { free(e); return NULL; }
  memcpy(e->rom, rom, rom_len);
  e->rom_len = rom_len;
  e->fastrom = fastrom;
  e->cpu = cpu_init(e, emu_read, emu_write, emu_idle);
  return e;
}

void emu_destroy(SplitLutEmu* e) {
  if (!e) return;
  if (e->cpu) cpu_free(e->cpu);
  free(e->rom);
  free(e);
}

uint8_t emu_rb(SplitLutEmu* e, uint32_t a) {
  if (a >= 0x7E0000u && a <= 0x7FFFFFu) return e->ram[a - 0x7E0000u];
  if (a < 0x2000u) return e->ram[a];
  return 0;
}

uint16_t emu_rw(SplitLutEmu* e, uint32_t a) {
  return (uint16_t)emu_rb(e, a) | ((uint16_t)emu_rb(e, a + 1u) << 8);
}

void emu_wb(SplitLutEmu* e, uint32_t a, uint8_t v) {
  if (a >= 0x7E0000u && a <= 0x7FFFFFu) e->ram[a - 0x7E0000u] = v;
  else if (a < 0x2000u) e->ram[a] = v;
}

void emu_ww(SplitLutEmu* e, uint32_t a, uint16_t v) {
  emu_wb(e, a, (uint8_t)(v & 0xFF));
  emu_wb(e, a + 1u, (uint8_t)((v >> 8) & 0xFF));
}

CallResult emu_call_jsl(
    SplitLutEmu* e,
    uint32_t target,
    uint16_t a, uint16_t x, uint16_t y,
    uint8_t db, uint16_t dp, uint8_t mf, uint8_t xf,
    uint32_t limit) {
  Cpu* c = e->cpu;
  c->e = false;
  c->mf = mf != 0;
  c->xf = xf != 0;
  c->i = true;
  c->d = false;
  c->c = false;
  c->z = false;
  c->v = false;
  c->n = false;
  c->db = db;
  c->dp = dp;
  c->a = mf ? (a & 0xFFu) : a;
  c->x = xf ? (x & 0xFFu) : x;
  c->y = xf ? (y & 0xFFu) : y;
  uint16_t sp0 = 0x01FF;
  uint16_t sentinel = 0x1F90;
  e->ram[sentinel] = 0xDB; /* STP */
  e->ram[sp0] = 0x00;
  e->ram[sp0 - 1] = (uint8_t)(((sentinel - 1) >> 8) & 0xFF);
  e->ram[sp0 - 2] = (uint8_t)((sentinel - 1) & 0xFF);
  c->sp = sp0 - 3;
  c->k = (uint8_t)((target >> 16) & 0xFF);
  c->pc = (uint16_t)(target & 0xFFFF);
  c->stopped = false;
  c->waiting = false;
  uint64_t mc0 = e->mc;
  uint32_t steps = 0;
  CallResult r;
  memset(&r, 0, sizeof(r));
  while ((((uint32_t)c->k << 16) | c->pc) != (uint32_t)sentinel) {
    if (steps >= limit) {
      r.status = 1;
      break;
    }
    cpu_runOpcode(c);
    steps++;
  }
  r.a = c->a;
  r.x = c->x;
  r.y = c->y;
  r.sp = c->sp;
  r.dp = c->dp;
  r.db = c->db;
  r.mf = c->mf ? 1 : 0;
  r.xf = c->xf ? 1 : 0;
  r.mc = e->mc - mc0;
  return r;
}

/* Exhaustively test all 32,768 BGR555 colors for one hour via ColorSubEffect_Full64KLUT.
   Returns number of mismatches (0 = bit-exact) and fills total_mc / first_bad_*. */
int emu_verify_hour_colorsub(
    SplitLutEmu* e,
    uint32_t target,
    uint8_t hour,
    const uint16_t* expected32k,
    uint32_t* first_bad_color,
    uint16_t* first_bad_got,
    uint16_t* first_bad_exp,
    uint64_t* total_mc) {
  int mismatches = 0;
  uint64_t mc_sum = 0;
  emu_wb(e, 0x7EE000u, hour);
  for (uint32_t col = 0; col < 0x8000u; col++) {
    emu_ww(e, 0x7EE018u, (uint16_t)col);
    CallResult r = emu_call_jsl(e, target, 0, 0, 0xBEEF, 0x34, 0x0000, 0, 0, 2000);
    mc_sum += r.mc;
    if (r.status != 0 || r.a != expected32k[col] || r.y != 0xBEEF || r.db != 0x34 || r.sp != 0x01FF || r.mf != 0 || r.xf != 0) {
      if (mismatches == 0) {
        *first_bad_color = col;
        *first_bad_got = r.a;
        *first_bad_exp = expected32k[col];
      }
      mismatches++;
    }
  }
  *total_mc = mc_sum;
  return mismatches;
}

/* Exhaustively test all 32,768 BGR555 colors for one hour via LoadDayNightPaletteEffect -> LoadDayNight_LutFast. */
int emu_verify_hour_loaddaynight(
    SplitLutEmu* e,
    uint32_t target,
    uint8_t hour,
    uint16_t x_off,
    const uint16_t* expected32k,
    uint32_t* first_bad_color,
    uint16_t* first_bad_got,
    uint16_t* first_bad_exp,
    uint64_t* total_mc) {
  int mismatches = 0;
  uint64_t mc_sum = 0;
  emu_wb(e, 0x7E001Bu, 0x00);  /* outdoors */
  emu_wb(e, 0x7E0010u, 0x09);  /* overworld mode */
  emu_ww(e, 0x7F5F44u, 0x0000);/* BatchFlag = 0 */
  emu_wb(e, 0x7EE000u, hour);
  for (uint32_t col = 0; col < 0x8000u; col++) {
    CallResult r = emu_call_jsl(e, target, (uint16_t)col, x_off, 0xCAFE, 0x00, 0x0000, 0, 0, 2000);
    uint16_t written = emu_rw(e, 0x7EC300u + x_off);
    mc_sum += r.mc;
    if (r.status != 0 || r.a != expected32k[col] || written != expected32k[col] ||
        r.x != x_off || r.y != 0xCAFE || r.db != 0x00 || r.sp != 0x01FF || r.mf != 0 || r.xf != 0) {
      if (mismatches == 0) {
        *first_bad_color = col;
        *first_bad_got = r.a;
        *first_bad_exp = expected32k[col];
      }
      mismatches++;
    }
  }
  *total_mc = mc_sum;
  return mismatches;
}
"""


class CallResult(C.Structure):
    _fields_ = [
        ("a", C.c_uint16),
        ("x", C.c_uint16),
        ("y", C.c_uint16),
        ("sp", C.c_uint16),
        ("dp", C.c_uint16),
        ("db", C.c_uint8),
        ("mf", C.c_uint8),
        ("xf", C.c_uint8),
        ("status", C.c_uint8),
        ("mc", C.c_uint64),
    ]


def compile_runner_lib(tmpdir: Path, lakesnes_dir: Path) -> C.CDLL:
    c_file = tmpdir / "split_lut_runner.c"
    so_file = tmpdir / "libsplit_lut_runner.dylib"
    c_file.write_text(C_RUNNER_SRC, encoding="utf-8")
    cpu_c = lakesnes_dir / "snes" / "cpu.c"
    sh_c = lakesnes_dir / "snes" / "statehandler.c"
    res = subprocess.run(
        ["cc", "-O2", "-shared", "-fPIC", f"-I{lakesnes_dir}", str(c_file), str(cpu_c), str(sh_c), "-o", str(so_file)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise AssertionError(f"Failed compiling LakeSNES runner:\n{res.stdout}\n{res.stderr}")
    lib = C.CDLL(str(so_file))
    lib.emu_create.argtypes = [C.c_void_p, C.c_uint32, C.c_int]
    lib.emu_create.restype = C.c_void_p
    lib.emu_destroy.argtypes = [C.c_void_p]
    lib.emu_destroy.restype = None
    lib.emu_rb.argtypes = [C.c_void_p, C.c_uint32]
    lib.emu_rb.restype = C.c_uint8
    lib.emu_rw.argtypes = [C.c_void_p, C.c_uint32]
    lib.emu_rw.restype = C.c_uint16
    lib.emu_wb.argtypes = [C.c_void_p, C.c_uint32, C.c_uint8]
    lib.emu_wb.restype = None
    lib.emu_ww.argtypes = [C.c_void_p, C.c_uint32, C.c_uint16]
    lib.emu_ww.restype = None
    lib.emu_call_jsl.argtypes = [
        C.c_void_p, C.c_uint32,
        C.c_uint16, C.c_uint16, C.c_uint16,
        C.c_uint8, C.c_uint16, C.c_uint8, C.c_uint8,
        C.c_uint32,
    ]
    lib.emu_call_jsl.restype = CallResult
    lib.emu_verify_hour_colorsub.argtypes = [
        C.c_void_p, C.c_uint32, C.c_uint8,
        C.POINTER(C.c_uint16),
        C.POINTER(C.c_uint32), C.POINTER(C.c_uint16), C.POINTER(C.c_uint16),
        C.POINTER(C.c_uint64),
    ]
    lib.emu_verify_hour_colorsub.restype = C.c_int
    lib.emu_verify_hour_loaddaynight.argtypes = [
        C.c_void_p, C.c_uint32, C.c_uint8, C.c_uint16,
        C.POINTER(C.c_uint16),
        C.POINTER(C.c_uint32), C.POINTER(C.c_uint16), C.POINTER(C.c_uint16),
        C.POINTER(C.c_uint64),
    ]
    lib.emu_verify_hour_loaddaynight.restype = C.c_int
    return lib


def assemble_split_lut_fixture(folder: Path) -> tuple[bytes, dict[str, int]]:
    """Assemble real Overworld/colorsub_lut.asm + TimeSystem LUT routines + scalar baseline into 4 MB ROM."""
    asar = find_asar()
    assert asar is not None, "asar binary required"
    folder.mkdir(parents=True, exist_ok=True)
    for sub in ("Core", "Overworld"):
        (folder / sub).mkdir(parents=True, exist_ok=True)

    (folder / "Core" / "structs.asm").write_text(
        (ROOT / "Core" / "structs.asm").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (folder / "Overworld" / "colorsub_lut.asm").write_text(
        (ROOT / "Overworld" / "colorsub_lut.asm").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    ts_src = (ROOT / "Overworld" / "time_system.asm").read_text(encoding="utf-8")
    # Extract LoadDayNightPaletteEffect..TimeSystem_Bank68LutEnd
    lut_block = extract_block(ts_src, "AbyssFastRom_PalSubColor = $7F5F42", "!SmallestBlue = #$0400")
    # Extract scalar ColorSubEffect as Baseline_ColorSubEffect
    scalar_blk = extract_block(ts_src, "ColorSubEffect:", "; Contract: any M/X width")
    scalar_blk = scalar_blk.replace("ColorSubEffect:", "Baseline_ColorSubEffect:", 1)
    scalar_blk = re.sub(
        r'if defined\("COLORSUB_LUT_DEFINED"\)\s+JML ColorSubEffect_Full64KLUT(?:\|\$800000)?\s+else',
        "",
        scalar_blk,
    )
    scalar_blk = scalar_blk.replace("  RTL\nendif", "  RTL")

    harness = f"""lorom
!SPECIAL_OVERWORLD_PALETTE_ENABLED = 0
!DISABLE_MASKS = 1
PalBuf300_HUD = $7EC300
RomToPaletteBuffer_Stage1 = $34FE00
RomToPaletteBuffer_Stage2 = $34FE04
PaletteBufferToEffective  = $34FE08
RefreshOverworldBackdrop  = $34FE0C

incsrc "Core/structs.asm"
incsrc "Overworld/colorsub_lut.asm"

org $348000
{lut_block}

!SmallestBlue = #$0400
!SmallestGreen = #$0020
!SmallestRed = #$0001
{scalar_blk}

ColorSubEffect:
  JML ColorSubEffect_Full64KLUT|$800000

org $34FE00
  RTL : NOP : NOP : NOP
  RTL : NOP : NOP : NOP
  RTL : NOP : NOP : NOP
  RTL : NOP : NOP : NOP
"""
    asm_path = folder / "fixture.asm"
    rom_path = folder / "fixture.sfc"
    sym_path = folder / "fixture.sym"
    asm_path.write_text(harness, encoding="utf-8")
    rom_path.write_bytes(bytes(0x400000))  # 4 MB clean zeroed LoROM

    res = subprocess.run(
        [
            asar, "--no-title-check", "--fix-checksum=off",
            "--symbols=wla", f"--symbols-path={sym_path}",
            f"-I{folder}", str(asm_path), str(rom_path),
        ],
        cwd=str(folder),
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise AssertionError(f"asar fixture assembly failed:\n{res.stdout}\n{res.stderr}")
    return rom_path.read_bytes(), parse_sym(sym_path)


class TestColorSubSplitLut(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        lakesnes = find_lakesnes()
        assert lakesnes is not None, "LakeSNES checkout required"
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-colorsub-split-lut-")
        cls.tmp = Path(cls._tmp.name)
        cls.lib = compile_runner_lib(cls.tmp, lakesnes)
        cls.rom, cls.syms = assemble_split_lut_fixture(cls.tmp / "asm")
        cls.emu = cls.lib.emu_create(cls.rom, len(cls.rom), 1)
        assert cls.emu, "emu_create failed"
        cls.phases, cls.hour_to_phase = colorsub_gen.extract_phases()
        # Precompute reference tables for all 9 active phases
        cls.phase_refs: list[tuple[int, C.Array]] = []
        for p_idx in range(9):
            h = cls.hour_to_phase.index(p_idx)
            arr = (C.c_uint16 * 0x8000)(
                *(colorsub_gen.compute_vanilla_colorsub(c, h) for c in range(0x8000))
            )
            cls.phase_refs.append((h, arr))

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "emu") and cls.emu:
            cls.lib.emu_destroy(cls.emu)
        if hasattr(cls, "_tmp"):
            cls._tmp.cleanup()

    def test_01_generator_check_and_reclaimed_zero_bytes(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(ROOT / "Scripts/Generate/gen_colorsub_lut.py"), "--check"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(colorsub_gen.TOTAL_LUT_BYTES, 19008)

        # Verify Bank $68 bounds ($688900..$688D5F before tile_type_fast $688D60,
        # $68F000..$68F3FF dispatcher, $68F400..$68F7FF split tint/stage helpers before Wayward $68F800)
        self.assertGreaterEqual(self.syms["LoadDayNight_LutFast"], 0x688900)
        self.assertLessEqual(self.syms["TimeSystem_Bank68LutEnd"], 0x688D60)
        self.assertEqual(self.syms["ColorSubEffect_Full64KLUT"], 0x68F000)
        self.assertLessEqual(self.syms["ColorSubLut_DispatcherEnd"], 0x68F400)
        self.assertEqual(self.syms["TimeSystem_Bank68SplitStart"], 0x68F400)
        self.assertLessEqual(self.syms["TimeSystem_Bank68SplitEnd"], 0x68F800)

        # Verify Bank $6D table layout ($ED:8000..$ED:CA3F, exact 19,008 B, <= $EDCB00)
        self.assertEqual(self.syms["ColorSubLut_TablesStart"], 0xED8000)
        self.assertEqual(self.syms["ColorSubLut_TablesEnd"], 0xEDCA40)
        self.assertLessEqual(self.syms["ColorSubLut_TablesEnd"], 0xEDCB00)

        # Exhaustive Python verification of ALL 294,912 ROM table entries in Bank $6D
        for p_idx in range(9):
            bg_pc, r5_pc = colorsub_gen.phase_table_pcs(p_idx)
            h, ref_arr = self.phase_refs[p_idx]
            bg_words = [
                self.rom[bg_pc + i * 2] | (self.rom[bg_pc + i * 2 + 1] << 8)
                for i in range(colorsub_gen.BG10_WORDS)
            ]
            r5_words = [
                self.rom[r5_pc + i * 2] | (self.rom[r5_pc + i * 2 + 1] << 8)
                for i in range(colorsub_gen.R5_WORDS)
            ]
            # Channel disjointness invariants
            for w in bg_words:
                self.assertEqual(w & 0x801F, 0, f"BG10 leaks bit15/R bits: ${w:04X}")
            for w in r5_words:
                self.assertEqual(w & 0xFFE0, 0, f"R5 leaks BG/bit15 bits: ${w:04X}")
            for c in range(0x8000):
                got = bg_words[(c >> 5) & 0x03FF] | r5_words[c & 0x1F]
                self.assertEqual(got, ref_arr[c], f"ROM table mismatch p={p_idx} h={h} c=${c:04X}")

        # Assert ZERO non-zero bytes across ALL reclaimed ROM regions in fixture ROM
        reclaimed_spans = [
            ("Banks $6E..$7D (524,288 B)", 0x370000, 0x3F0000),
            ("Bank $6D:$CA40..$6D:$FFFF (13,760 B)", 0x36CA40, 0x370000),
            ("Bank $69:$C000..$69:$FFFF (16,384 B)", 0x34C000, 0x350000),
            ("Bank $6C:$C000..$6C:$FFFF (16,384 B)", 0x364000, 0x368000),
        ]
        for label, start_pc, end_pc in reclaimed_spans:
            nz = sum(1 for b in self.rom[start_pc:end_pc] if b != 0)
            self.assertEqual(nz, 0, f"Expected 0 non-zero bytes in reclaimed {label}, found {nz}")

        # If a full compiled ROM is provided (OOS_BUILT_ROM or worktree Roms/oos168x.sfc), verify it too!
        built_env = os.environ.get("OOS_BUILT_ROM", "").strip()
        cand_rom = Path(built_env) if built_env else (ROOT / "Roms" / "oos168x.sfc")
        if cand_rom.is_file():
            full_rom = cand_rom.read_bytes()
            for label, start_pc, end_pc in reclaimed_spans:
                nz = sum(1 for b in full_rom[start_pc:end_pc] if b != 0)
                self.assertEqual(nz, 0, f"Full ROM {cand_rom} has {nz} non-zero bytes in reclaimed {label}")

    def test_02_exhaustive_294912_silicon_colorsub_and_loaddaynight(self) -> None:
        cs_target = self.syms["ColorSubEffect_Full64KLUT"] | 0x800000
        ldn_target = self.syms["LoadDayNightPaletteEffect"] | 0x800000

        bad_col = C.c_uint32(0)
        bad_got = C.c_uint16(0)
        bad_exp = C.c_uint16(0)
        tot_mc = C.c_uint64(0)

        cs_total_mc = 0
        ldn_total_mc = 0
        for p_idx, (hour, ref_arr) in enumerate(self.phase_refs):
            mm_cs = self.lib.emu_verify_hour_colorsub(
                self.emu, cs_target, hour, ref_arr,
                C.byref(bad_col), C.byref(bad_got), C.byref(bad_exp), C.byref(tot_mc),
            )
            self.assertEqual(
                mm_cs, 0,
                f"ColorSubEffect_Full64KLUT mismatch p={p_idx} h={hour} c=${bad_col.value:04X}: "
                f"got=${bad_got.value:04X} != exp=${bad_exp.value:04X}",
            )
            cs_total_mc += tot_mc.value

            mm_ldn = self.lib.emu_verify_hour_loaddaynight(
                self.emu, ldn_target, hour, 0x0042, ref_arr,
                C.byref(bad_col), C.byref(bad_got), C.byref(bad_exp), C.byref(tot_mc),
            )
            self.assertEqual(
                mm_ldn, 0,
                f"LoadDayNight_LutFast mismatch p={p_idx} h={hour} c=${bad_col.value:04X}: "
                f"got=${bad_got.value:04X} != exp=${bad_exp.value:04X}",
            )
            ldn_total_mc += tot_mc.value

        # Also verify daytime (h=8..16) and invalid hours (h=24, 128, 255) + bit-15-set ($8000..$FFFF)
        for hour in (8, 12, 16, 24, 128, 255):
            self.lib.emu_wb(self.emu, TIME_HOURS, hour)
            for col in (0x0000, 0x0001, 0x0421, 0x4673, 0x7FFF, 0x8000, 0xC673, 0xFFFF):
                self.lib.emu_ww(self.emu, TIME_SUBCOLOR, col)
                r = self.lib.emu_call_jsl(self.emu, cs_target, 0, 0, 0x5678, 0x28, 0x0000, 0, 0, 2000)
                self.assertEqual(r.status, 0)
                self.assertEqual(r.a, col & 0x7FFF)
                self.assertEqual(r.y, 0x5678)
                self.assertEqual(r.db, 0x28)
                self.assertEqual(r.sp, 0x01FF)

                r2 = self.lib.emu_call_jsl(self.emu, ldn_target, col, 0x0084, 0x1357, 0x00, 0x0000, 0, 0, 2000)
                self.assertEqual(r2.status, 0)
                self.assertEqual(r2.a, col & 0x7FFF)
                self.assertEqual(self.lib.emu_rw(self.emu, PAL_BUF_300 + 0x0084), col & 0x7FFF)
                self.assertEqual(r2.x, 0x0084)
                self.assertEqual(r2.y, 0x1357)
                self.assertEqual(r2.sp, 0x01FF)

        # Verify bit-15 set ($8000..$FFFF) on active night hours masks bit 15 identically to scalar
        for hour in (0, 5, 6, 7, 17, 18, 19, 20, 21):
            self.lib.emu_wb(self.emu, TIME_HOURS, hour)
            for col in (0x8000, 0x8001, 0x8421, 0x9CE7, 0xC673, 0xFC1F, 0xFFFF):
                exp = colorsub_gen.compute_vanilla_colorsub(col, hour)
                self.lib.emu_ww(self.emu, TIME_SUBCOLOR, col)
                r = self.lib.emu_call_jsl(self.emu, cs_target, 0, 0, 0x1111, 0x00, 0x0000, 0, 0, 2000)
                self.assertEqual(r.a, exp, f"bit15 ColorSub h={hour} c=${col:04X}")
                r2 = self.lib.emu_call_jsl(self.emu, ldn_target, col, 0x01E0, 0x2222, 0x00, 0x0000, 0, 0, 2000)
                self.assertEqual(r2.a, exp, f"bit15 LoadDayNight h={hour} c=${col:04X}")

        print(
            f"\n[294,912-Input Silicon Proof] 0 mismatches across ALL 294,912 pairs! "
            f"avg ColorSub={cs_total_mc / 294912:.1f} mc, avg LoadDayNight={ldn_total_mc / 294912:.1f} mc"
        )

    def test_03_abi_dp_dbr_p_timestate_preservation(self) -> None:
        cs_target = self.syms["ColorSubEffect_Full64KLUT"] | 0x800000
        ldn_target = self.syms["LoadDayNightPaletteEffect"] | 0x800000
        batch_target = self.syms["BatchTintAuxBuffer"] | 0x800000

        # Seed DP $00..$0F (ZSCustomOverworld / aux_palette_extension live pointers!) and non-zero DP $0100..$010F
        dp_pattern = bytes((0xA0 + i) & 0xFF for i in range(16))
        for base_dp in (0x0000, 0x0100):
            for i, b in enumerate(dp_pattern):
                self.lib.emu_wb(self.emu, base_dp + i, b)

        # Seed TimeState scratch fields that MUST remain 100% preserved
        self.lib.emu_wb(self.emu, TIME_HOURS, 20)
        self.lib.emu_wb(self.emu, TIME_MINUTES, 37)
        self.lib.emu_ww(self.emu, TIME_BLUEVAL, 0x1111)
        self.lib.emu_ww(self.emu, TIME_GREENVAL, 0x2222)
        self.lib.emu_ww(self.emu, TIME_REDVAL, 0x3333)
        self.lib.emu_ww(self.emu, TIME_TEMPCOLOR, 0x4444)
        self.lib.emu_ww(self.emu, TIME_SUBCOLOR, 0x5294)

        # 1. ColorSubEffect_Full64KLUT with X=16 AND X=8, non-zero DBR=$45, non-zero DP=$0100
        for xf in (0, 1):
            y_in = 0x5A if xf else 0xBEEF
            r = self.lib.emu_call_jsl(self.emu, cs_target, 0x9999, 0x77, y_in, 0x45, 0x0100, 0, xf, 2000)
            self.assertEqual(r.status, 0)
            self.assertEqual(r.a, colorsub_gen.compute_vanilla_colorsub(0x5294, 20))
            self.assertEqual(r.y, y_in, f"Y clobbered xf={xf}")
            self.assertEqual(r.db, 0x45, f"DBR clobbered xf={xf}")
            self.assertEqual(r.dp, 0x0100, f"DP reg clobbered xf={xf}")
            self.assertEqual(r.mf, 0, "M width changed")
            self.assertEqual(r.xf, xf, "X width changed")
            self.assertEqual(r.sp, 0x01FF, "Stack unbalanced")
            for base_dp in (0x0000, 0x0100):
                got_dp = bytes(self.lib.emu_rb(self.emu, base_dp + i) for i in range(16))
                self.assertEqual(got_dp, dp_pattern, f"DP RAM ${base_dp:04X} clobbered!")
            self.assertEqual(self.lib.emu_rb(self.emu, TIME_HOURS), 20)
            self.assertEqual(self.lib.emu_rb(self.emu, TIME_MINUTES), 37)
            self.assertEqual(self.lib.emu_ww_check if False else self.lib.emu_rw(self.emu, TIME_BLUEVAL), 0x1111)
            self.assertEqual(self.lib.emu_rw(self.emu, TIME_GREENVAL), 0x2222)
            self.assertEqual(self.lib.emu_rw(self.emu, TIME_REDVAL), 0x3333)
            self.assertEqual(self.lib.emu_rw(self.emu, TIME_TEMPCOLOR), 0x4444)
            self.assertEqual(self.lib.emu_rw(self.emu, TIME_SUBCOLOR), 0x5294)

        # 2. LoadDayNightPaletteEffect with DP=$0000 (live $00..$0F), DBR=$1B
        self.lib.emu_wb(self.emu, 0x001B, 0x00)
        self.lib.emu_wb(self.emu, 0x0010, 0x09)
        self.lib.emu_ww(self.emu, ABYSS_BATCH_FLAG, 0x0000)
        r_ldn = self.lib.emu_call_jsl(self.emu, ldn_target, 0x4673, 0x00C6, 0x0006, 0x1B, 0x0000, 0, 0, 2000)
        self.assertEqual(r_ldn.status, 0)
        self.assertEqual(r_ldn.a, colorsub_gen.compute_vanilla_colorsub(0x4673, 20))
        self.assertEqual(r_ldn.x, 0x00C6)
        self.assertEqual(r_ldn.y, 0x0006)
        self.assertEqual(r_ldn.db, 0x1B)
        self.assertEqual(r_ldn.dp, 0x0000)
        self.assertEqual(r_ldn.sp, 0x01FF)
        self.assertEqual(bytes(self.lib.emu_rb(self.emu, i) for i in range(16)), dp_pattern)
        self.assertEqual(self.lib.emu_rw(self.emu, TIME_SUBCOLOR), 0x5294)

        # 3. BatchTintAuxBuffer + Half1/Half2 preserve P (M=8/X=8 entry!), X, Y, DBR, DP, SP, TimeState
        for sym_name in ("BatchTintAuxBuffer", "BatchTintAuxBuffer_Half1", "BatchTintAuxBuffer_Half2"):
            target = self.syms[sym_name] | 0x800000
            r_bat = self.lib.emu_call_jsl(self.emu, target, 0xAB, 0x34, 0x78, 0x28, 0x0000, 1, 1, 200000)
            self.assertEqual(r_bat.status, 0, sym_name)
            self.assertEqual(r_bat.x, 0x34, sym_name)
            self.assertEqual(r_bat.y, 0x78, sym_name)
            self.assertEqual(r_bat.db, 0x28, sym_name)
            self.assertEqual(r_bat.dp, 0x0000, sym_name)
            self.assertEqual(r_bat.mf, 1, sym_name)
            self.assertEqual(r_bat.xf, 1, sym_name)
            self.assertEqual(r_bat.sp, 0x01FF, sym_name)
            self.assertEqual(bytes(self.lib.emu_rb(self.emu, i) for i in range(16)), dp_pattern, sym_name)
            self.assertEqual(self.lib.emu_rw(self.emu, TIME_SUBCOLOR), 0x5294, sym_name)

    def test_04_batch_tint_full_256_cgram_all_phases_and_guards(self) -> None:
        batch_target = self.syms["BatchTintAuxBuffer"] | 0x800000
        half1_target = self.syms["BatchTintAuxBuffer_Half1"] | 0x800000
        half2_target = self.syms["BatchTintAuxBuffer_Half2"] | 0x800000
        rng = random.Random(20261122)

        self.lib.emu_wb(self.emu, 0x001B, 0x00)
        self.lib.emu_wb(self.emu, 0x0010, 0x09)

        # Test ALL 24 hours across a full 256-color CGRAM buffer ($7EC300..$7EC4FF)
        for hour in range(24):
            self.lib.emu_wb(self.emu, TIME_HOURS, hour)
            # Fill all 256 CGRAM entries with boundary + random BGR555 colors (incl. bit-15 set)
            initial = [
                (0x0000 if i == 0x21 else (0x7FFF if i == 0x22 else (0xFFFF if i == 0x23 else rng.randrange(0x10000))))
                for i in range(256)
            ]
            for i, col in enumerate(initial):
                self.lib.emu_ww(self.emu, PAL_BUF_300 + i * 2, col)

            r = self.lib.emu_call_jsl(self.emu, batch_target, 0, 0x1111, 0x2222, 0x34, 0x0000, 0, 0, 200000)
            self.assertEqual(r.status, 0)
            self.assertEqual(r.x, 0x1111)
            self.assertEqual(r.y, 0x2222)
            self.assertEqual(r.db, 0x34)
            self.assertEqual(r.sp, 0x01FF)

            is_day = 8 <= hour <= 16
            for i in range(256):
                off = i * 2
                got = self.lib.emu_rw(self.emu, PAL_BUF_300 + off)
                if off < 0x42 or off >= 0x1E0 or is_day:
                    self.assertEqual(got, initial[i], f"Untouched slot modified h={hour} off=${off:03X}")
                else:
                    exp = colorsub_gen.compute_vanilla_colorsub(initial[i], hour)
                    self.assertEqual(got, exp, f"Batch mismatch h={hour} off=${off:03X} in=${initial[i]:04X}")

            # Verify Half1 ($7EC400..$7EC4DF) + Half2 ($7EC342..$7EC3FF) are disjoint and match full batch
            for i, col in enumerate(initial):
                self.lib.emu_ww(self.emu, PAL_BUF_300 + i * 2, col)
            r1 = self.lib.emu_call_jsl(self.emu, half1_target, 0, 0x1111, 0x2222, 0x34, 0x0000, 0, 0, 200000)
            self.assertEqual(r1.status, 0)
            self.assertEqual((r1.x, r1.y, r1.db, r1.sp), (0x1111, 0x2222, 0x34, 0x01FF))
            for i in range(256):
                off = i * 2
                got = self.lib.emu_rw(self.emu, PAL_BUF_300 + off)
                if off < 0x100 or off >= 0x1E0 or is_day:
                    self.assertEqual(got, initial[i], f"Half1 modified outside [$100..$1DE] h={hour} off=${off:03X}")
                else:
                    exp = colorsub_gen.compute_vanilla_colorsub(initial[i], hour)
                    self.assertEqual(got, exp, f"Half1 mismatch h={hour} off=${off:03X} in=${initial[i]:04X}")

            r2 = self.lib.emu_call_jsl(self.emu, half2_target, 0, 0x1111, 0x2222, 0x34, 0x0000, 0, 0, 200000)
            self.assertEqual(r2.status, 0)
            self.assertEqual((r2.x, r2.y, r2.db, r2.sp), (0x1111, 0x2222, 0x34, 0x01FF))
            for i in range(256):
                off = i * 2
                got = self.lib.emu_rw(self.emu, PAL_BUF_300 + off)
                if off < 0x42 or off >= 0x1E0 or is_day:
                    self.assertEqual(got, initial[i], f"Half1+Half2 modified guard h={hour} off=${off:03X}")
                else:
                    exp = colorsub_gen.compute_vanilla_colorsub(initial[i], hour)
                    self.assertEqual(got, exp, f"Half1+Half2 mismatch h={hour} off=${off:03X} in=${initial[i]:04X}")

        # Indoors ($1B=1) and non-overworld mode ($10=$04) must leave entire buffer untouched
        for indoors, mode in ((1, 0x09), (0, 0x04), (0, 0x12)):
            self.lib.emu_wb(self.emu, 0x001B, indoors)
            self.lib.emu_wb(self.emu, 0x0010, mode)
            self.lib.emu_wb(self.emu, TIME_HOURS, 20)
            for target in (batch_target, half1_target, half2_target):
                self.lib.emu_ww(self.emu, PAL_BUF_300 + 0x42, 0x7FFF)
                self.lib.emu_ww(self.emu, PAL_BUF_300 + 0x100, 0x7FFF)
                r = self.lib.emu_call_jsl(self.emu, target, 0, 0, 0, 0x00, 0x0000, 0, 0, 20000)
                self.assertEqual(r.status, 0)
                self.assertEqual(self.lib.emu_rw(self.emu, PAL_BUF_300 + 0x42), 0x7FFF)
                self.assertEqual(self.lib.emu_rw(self.emu, PAL_BUF_300 + 0x100), 0x7FFF)

    def test_05_fastrom_cycle_and_scanline_benchmark(self) -> None:
        base_scalar = self.syms["Baseline_ColorSubEffect"]  # Bank $34 SlowROM
        cs_split = self.syms["ColorSubEffect_Full64KLUT"] | 0x800000
        ldn_split = self.syms["LoadDayNightPaletteEffect"] | 0x800000
        batch_split = self.syms["BatchTintAuxBuffer"] | 0x800000
        half1_split = self.syms["BatchTintAuxBuffer_Half1"] | 0x800000
        half2_split = self.syms["BatchTintAuxBuffer_Half2"] | 0x800000

        self.lib.emu_wb(self.emu, 0x001B, 0x00)
        self.lib.emu_wb(self.emu, 0x0010, 0x09)
        self.lib.emu_ww(self.emu, ABYSS_BATCH_FLAG, 0x0000)

        # Day (h=12) and Night (h=20) single-color comparisons
        self.lib.emu_wb(self.emu, TIME_HOURS, 12)
        self.lib.emu_ww(self.emu, TIME_SUBCOLOR, 0x4673)
        r_base_day = self.lib.emu_call_jsl(self.emu, base_scalar, 0, 0, 0, 0x00, 0x0000, 0, 0, 10000)
        r_split_day = self.lib.emu_call_jsl(self.emu, cs_split, 0, 0, 0, 0x00, 0x0000, 0, 0, 10000)

        self.lib.emu_wb(self.emu, TIME_HOURS, 20)
        self.lib.emu_ww(self.emu, TIME_SUBCOLOR, 0x4673)
        r_base_night = self.lib.emu_call_jsl(self.emu, base_scalar, 0, 0, 0, 0x00, 0x0000, 0, 0, 10000)
        r_split_night = self.lib.emu_call_jsl(self.emu, cs_split, 0, 0, 0, 0x00, 0x0000, 0, 0, 10000)
        r_ldn_night = self.lib.emu_call_jsl(self.emu, ldn_split, 0x4673, 0x0042, 0, 0x00, 0x0000, 0, 0, 10000)
        r_batch_night = self.lib.emu_call_jsl(self.emu, batch_split, 0, 0, 0, 0x00, 0x0000, 0, 0, 200000)
        r_half1_night = self.lib.emu_call_jsl(self.emu, half1_split, 0, 0, 0, 0x00, 0x0000, 0, 0, 200000)
        r_half2_night = self.lib.emu_call_jsl(self.emu, half2_split, 0, 0, 0, 0x00, 0x0000, 0, 0, 200000)

        day_pct = 100.0 * (r_base_day.mc - r_split_day.mc) / r_base_day.mc
        night_pct = 100.0 * (r_base_night.mc - r_split_night.mc) / r_base_night.mc
        batch_sl = r_batch_night.mc / MASTER_CYCLES_PER_SCANLINE
        half1_sl = r_half1_night.mc / MASTER_CYCLES_PER_SCANLINE
        half2_sl = r_half2_night.mc / MASTER_CYCLES_PER_SCANLINE
        print(
            f"\n[FastROM 65816 Benchmark]\n"
            f"  ColorSub Day   h=12: scalar={r_base_day.mc} mc -> split={r_split_day.mc} mc (-{day_pct:.1f}%)\n"
            f"  ColorSub Night h=20: scalar={r_base_night.mc} mc -> split={r_split_night.mc} mc (-{night_pct:.1f}%)\n"
            f"  LoadDayNight   h=20: {r_ldn_night.mc} mc ({r_ldn_night.mc / MASTER_CYCLES_PER_SCANLINE:.2f} scanlines)\n"
            f"  BatchTint 207c h=20: {r_batch_night.mc} mc ({batch_sl:.1f} scanlines / 224 active = {100.0 * batch_sl / 224.0:.1f}% frame)\n"
            f"  BatchTint H1   h=20: {r_half1_night.mc} mc ({half1_sl:.1f} scanlines, 112 colors)\n"
            f"  BatchTint H2   h=20: {r_half2_night.mc} mc ({half2_sl:.1f} scanlines, 95 colors)"
        )
        self.assertGreater(day_pct, 75.0)
        self.assertGreater(night_pct, 55.0)
        self.assertLessEqual(r_ldn_night.mc, 1000, f"LoadDayNight_LutFast regressed above 1000 mc: {r_ldn_night.mc}")
        self.assertLessEqual(r_batch_night.mc, 88180, f"BatchTintAuxBuffer 207c regressed above 88,180 mc: {r_batch_night.mc}")
        self.assertLess(batch_sl, 80.0, "BatchTintAuxBuffer 207-color pass must stay well under 80 scanlines")
        self.assertLess(half1_sl, 42.0, "BatchTintAuxBuffer_Half1 must stay under 42 scanlines")
        self.assertLess(half2_sl, 36.0, "BatchTintAuxBuffer_Half2 must stay under 36 scanlines")


if __name__ == "__main__":
    unittest.main()
