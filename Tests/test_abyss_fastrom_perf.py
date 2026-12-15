#!/usr/bin/env python3
"""Compiled 65816 + full-ROM LakeSNES verification for Wave 3:
Eon Abyss Perf + Selective High-Bank FastROM ($420D=#$01) + SH2-F3/F4/F5.

Reads a prebuilt compiled ROM and matching WLA .sym from `OOS_TEST_ROM` /
`OOS_TEST_SYM` (or sibling `.sym`/`.sfc`), leaving shared `Roms/`, `.yazeproj/`,
`.cache/`, `Dungeons/generated/`, and working-tree files untouched. Skips with
a clear reason when unset (or raises `FileNotFoundError` when
`OOS_TEST_ROM_REQUIRED=1` or an explicit path is missing).

Timing / lag numbers from LakeSNES are explicitly reported as
`lakesnes-indicative (pending Mesen confirmation)`.
"""
from __future__ import annotations

import ctypes as C
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LAKESNES = Path("/Users/scawful/src/hobby/lakesnes")
SCRIPTS_BUILD_DIR = REPO_ROOT / "Scripts" / "Build"
TESTS_DIR = REPO_ROOT / "Tests"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))
if str(SCRIPTS_BUILD_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_BUILD_DIR))

from check_org_overlap import extract_slices as _extract_org_slices  # noqa: E402
from bank_budgets import BANK2B_FREE_FLOOR  # noqa: E402

# Controller bitmask matching lakesnes/snes/input.h
BTN_B = 0
BTN_Y = 1
BTN_SEL = 2
BTN_START = 3
BTN_UP = 4
BTN_DOWN = 5
BTN_LEFT = 6
BTN_RIGHT = 7
BTN_A = 8

WAIT_LOOP_LO = 0x008030
WAIT_LOOP_HI = 0x008040

# LowRAM / WRAM constants grounded in Overworld/time_system.asm & Core/symbols.asm
ADDR_MODE = 0x7E0010
ADDR_SUBMODE = 0x7E0011
ADDR_INIDISP_MIRROR = 0x7E0013
ADDR_FRAME = 0x7E001A
ADDR_INDOORS = 0x7E001B
ADDR_TM = 0x7E001C
ADDR_TS = 0x7E001D
ADDR_LINK_Y = 0x7E0020
ADDR_LINK_X = 0x7E0022
ADDR_LINK_DIR = 0x7E002F
ADDR_AREA = 0x7E008A
ADDR_CGWSEL = 0x7E0099
ADDR_CGADSUB = 0x7E009A
ADDR_HDMA = 0x7E009B
ADDR_ROOM = 0x7E00A0
ADDR_EXIT_IDX = 0x7E010E
ADDR_GAME_SUB = 0x7E00B0
ADDR_LINK_GFX = 0x7E00BC
ADDR_SCR_X = 0x7E00E2
ADDR_SCR_Y = 0x7E00E8
ADDR_VBLANK_BUDGET = 0x7E0230
ADDR_VBLANK_SPENT = 0x7E0232
ADDR_SLOT1_ACTIVE = 0x7E022F
ADDR_CURRENT_MASK = 0x7E02B2
ADDR_IN_DUNGEON = 0x7E040C
ADDR_BIRD_STATE = 0x7E0AF4
ADDR_OAM_BUF = 0x7E0800
ADDR_PAL_AUX = 0x7EC300
ADDR_PAL_LIVE = 0x7EC500
ADDR_PAL_SP7_LIVE = 0x7EC6E0
ADDR_TIME_HOURS = 0x7EE000
ADDR_TIME_MINS = 0x7EE001
ADDR_TIME_SPEED = 0x7EE002
ADDR_STORM_ACTIVE = 0x7EE00E
ADDR_TIME_SUBCOLOR = 0x7EE018
ADDR_STORY2 = 0x7EF3C8
ADDR_SAVED_WORLD = 0x7EF3CA
ADDR_FOLLOWER = 0x7EF3CC
ADDR_KORL_MOUNTED = 0x7FF3D4
ADDR_KORL_ANCHOR = 0x7FF3DB
ADDR_KORL_AREA = 0x7FF3DC
ADDR_KORL_X = 0x7FF3DE
ADDR_KORL_Y = 0x7FF3E0
ADDR_KORL_MARKER = 0x7FF3E2
ADDR_KORL_DOCK_STATE = 0x7FF3EC
ADDR_KORL_DOCK_UP = 0x7FF3EF
ADDR_KORL_DOCK_CLEAR = 0x7FF3F0
ADDR_KORL_DOCK_OAM = 0x7FF3F2


C_HARNESS_SRC = r"""
#include <stdint.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

#include "snes/snes.h"
#include "snes/cpu.h"
#include "snes/ppu.h"
#include "snes/cart.h"

typedef struct {
  Snes* snes;
  CpuReadHandler orig_read;
  CpuWriteHandler orig_write;
  CpuIdleHandler orig_idle;
} AbyssCtx;

static AbyssCtx* g_hook_ctx = NULL;
static uint64_t g_act_mc = 0;
static uint64_t g_wait_mc = 0;
static uint64_t g_nmi_mc = 0;
static int g_saw_wait = 0;
static int g_lag = 0;
static int g_prev_vblank = 0;

static void record_step(Snes* snes, uint32_t pc24, bool prev_vb, uint64_t dt) {
  bool in_wait = !prev_vb && ((pc24 >= 0x008030u && pc24 <= 0x008040u) || snes->cpu->waiting);
  if (!prev_vb) {
    if (in_wait) {
      g_saw_wait = 1;
      g_wait_mc += dt;
    } else {
      g_act_mc += dt;
    }
  }
  if (snes->inNmi) {
    g_nmi_mc += dt;
  }
  if (!prev_vb && snes->inVblank) {
    g_lag = !(g_saw_wait || in_wait);
  }
  g_prev_vblank = snes->inVblank ? 1 : 0;
}

static uint8_t wrapped_read(void* mem, uint32_t adr) {
  Snes* snes = (Snes*)mem;
  bool prev_vb = snes->inVblank;
  uint64_t prev_cyc = snes->cycles;
  uint32_t pc24 = ((uint32_t)snes->cpu->k << 16) | snes->cpu->pc;
  uint8_t val = g_hook_ctx->orig_read(mem, adr);
  record_step(snes, pc24, prev_vb, snes->cycles - prev_cyc);
  return val;
}

static void wrapped_write(void* mem, uint32_t adr, uint8_t val) {
  Snes* snes = (Snes*)mem;
  bool prev_vb = snes->inVblank;
  uint64_t prev_cyc = snes->cycles;
  uint32_t pc24 = ((uint32_t)snes->cpu->k << 16) | snes->cpu->pc;
  g_hook_ctx->orig_write(mem, adr, val);
  record_step(snes, pc24, prev_vb, snes->cycles - prev_cyc);
}

static void wrapped_idle(void* mem, bool waiting) {
  Snes* snes = (Snes*)mem;
  bool prev_vb = snes->inVblank;
  uint64_t prev_cyc = snes->cycles;
  uint32_t pc24 = ((uint32_t)snes->cpu->k << 16) | snes->cpu->pc;
  g_hook_ctx->orig_idle(mem, waiting);
  record_step(snes, pc24, prev_vb, snes->cycles - prev_cyc);
}

AbyssCtx* abyss_create(const uint8_t* rom, int len) {
  AbyssCtx* ctx = (AbyssCtx*)calloc(1, sizeof(AbyssCtx));
  if (!ctx) return NULL;
  ctx->snes = snes_init();
  if (!ctx->snes) { free(ctx); return NULL; }
  if (!snes_loadRom(ctx->snes, rom, len)) {
    snes_free(ctx->snes);
    free(ctx);
    return NULL;
  }
  ctx->orig_read = ctx->snes->cpu->read;
  ctx->orig_write = ctx->snes->cpu->write;
  ctx->orig_idle = ctx->snes->cpu->idle;
  snes_reset(ctx->snes, true);
  return ctx;
}

void abyss_destroy(AbyssCtx* ctx) {
  if (!ctx) return;
  if (ctx->snes) snes_free(ctx->snes);
  free(ctx);
}

void abyss_reset(AbyssCtx* ctx, bool hard) {
  snes_reset(ctx->snes, hard);
}

void abyss_set_button(AbyssCtx* ctx, int btn, bool pressed) {
  snes_setButtonState(ctx->snes, 1, btn, pressed);
}

void abyss_clear_buttons(AbyssCtx* ctx) {
  for (int b = 0; b < 12; b++) snes_setButtonState(ctx->snes, 1, b, false);
}

uint8_t abyss_rb(AbyssCtx* ctx, uint32_t addr24) {
  return snes_read(ctx->snes, addr24);
}

void abyss_wb(AbyssCtx* ctx, uint32_t addr24, uint8_t val) {
  snes_write(ctx->snes, addr24, val);
}

int abyss_get_fastmem(AbyssCtx* ctx) {
  return ctx->snes->fastMem ? 1 : 0;
}

uint64_t abyss_measure_cpu_read(AbyssCtx* ctx, uint32_t addr24, uint8_t* out_val) {
  uint64_t c0 = ctx->snes->cycles;
  uint8_t v = snes_cpuRead(ctx->snes, addr24);
  uint64_t c1 = ctx->snes->cycles;
  if (out_val) *out_val = v;
  return c1 - c0;
}

uint16_t abyss_get_cgram_word(AbyssCtx* ctx, int idx) {
  return ctx->snes->ppu->cgram[idx & 0xFF];
}

void abyss_run_frames(AbyssCtx* ctx, int n) {
  for (int i = 0; i < n; i++) snes_runFrame(ctx->snes);
}

void abyss_run_measured_frame(AbyssCtx* ctx, uint64_t* out_act, uint64_t* out_wait,
                              uint64_t* out_nmi, int* out_lag) {
  Snes* s = ctx->snes;
  g_hook_ctx = ctx;
  g_act_mc = 0;
  g_wait_mc = 0;
  g_nmi_mc = 0;
  g_saw_wait = 0;
  g_lag = 0;
  g_prev_vblank = s->inVblank ? 1 : 0;
  s->cpu->read = wrapped_read;
  s->cpu->write = wrapped_write;
  s->cpu->idle = wrapped_idle;
  snes_runFrame(s);
  s->cpu->read = ctx->orig_read;
  s->cpu->write = ctx->orig_write;
  s->cpu->idle = ctx->orig_idle;
  if (out_act) *out_act = g_act_mc;
  if (out_wait) *out_wait = g_wait_mc;
  if (out_nmi) *out_nmi = g_nmi_mc;
  if (out_lag) *out_lag = g_lag;
}

static bool pc_in_list(uint32_t pc24, const uint32_t* stops, int n_stops) {
  for (int i = 0; i < n_stops; i++) {
    if (stops[i] == pc24) return true;
  }
  return false;
}

int abyss_call_sub(AbyssCtx* ctx, uint32_t target24, int is_jsl,
                   uint16_t a, uint16_t x, uint16_t y,
                   bool m8, bool x8, uint8_t db,
                   const uint32_t* stop_pcs, int n_stops,
                   int max_steps,
                   uint16_t* out_a, uint16_t* out_x, uint16_t* out_y,
                   uint8_t* out_db, uint16_t* out_sp, uint8_t* out_flags,
                   uint64_t* out_mc) {
  Snes* s = ctx->snes;
  Cpu* c = s->cpu;
  uint64_t c0 = s->cycles;
  uint32_t sentinel = ((target24 & 0xFF0000u) | 0xFFFEu);

  c->e = false;
  c->i = true;
  c->d = false;
  c->mf = m8;
  c->xf = x8;
  c->c = false;
  c->z = false;
  c->v = false;
  c->n = false;
  c->dp = 0;
  c->db = db;
  c->a = a;
  c->x = x8 ? (x & 0xFFu) : x;
  c->y = x8 ? (y & 0xFFu) : y;
  c->waiting = false;
  c->stopped = false;
  c->nmiWanted = false;
  c->irqWanted = false;
  c->intWanted = false;

  if (is_jsl) {
    uint32_t stub = 0x001F00u;
    snes_write(s, stub + 0, 0x22); /* JSL target24 */
    snes_write(s, stub + 1, target24 & 0xFFu);
    snes_write(s, stub + 2, (target24 >> 8) & 0xFFu);
    snes_write(s, stub + 3, (target24 >> 16) & 0xFFu);
    snes_write(s, stub + 4, 0xDB); /* STP */
    c->k = 0x00;
    c->pc = 0x1F00;
    c->sp = 0x01FF;
  } else {
    /* JSR target via stacked $FFFD return address -> stops cleanly at Bank:FFFE */
    snes_write(s, 0x0001FEu, 0xFD);
    snes_write(s, 0x0001FFu, 0xFF);
    c->k = (uint8_t)((target24 >> 16) & 0xFFu);
    c->pc = (uint16_t)(target24 & 0xFFFFu);
    c->sp = 0x01FD;
  }

  int rc = -1;
  for (int step = 0; step < max_steps; step++) {
    uint32_t pc24 = ((uint32_t)c->k << 16) | c->pc;
    if (!is_jsl && pc24 == sentinel) { rc = 0; break; }
    if (n_stops > 0 && pc_in_list(pc24, stop_pcs, n_stops)) { rc = 0; break; }
    snes_runCpuCycle(s);
    if (c->stopped) { rc = 0; break; }
  }
  if (out_a) *out_a = c->a;
  if (out_x) *out_x = c->x;
  if (out_y) *out_y = c->y;
  if (out_db) *out_db = c->db;
  if (out_sp) *out_sp = c->sp;
  if (out_flags) *out_flags = (uint8_t)((c->c ? 1 : 0) | (c->z ? 2 : 0) | (c->mf ? 0x20 : 0) | (c->xf ? 0x10 : 0));
  if (out_mc) *out_mc = s->cycles - c0;
  c->stopped = false;
  return rc;
}

void abyss_exec_snippet(AbyssCtx* ctx, const uint8_t* code, int len,
                        uint8_t bank, uint16_t addr16,
                        uint16_t a, uint16_t x, uint16_t y,
                        bool m8, bool x8, uint8_t db,
                        uint16_t* out_a, uint64_t* out_mc) {
  Snes* s = ctx->snes;
  Cpu* c = s->cpu;
  /* Patch into WRAM $7E:1F20 if bank==0x00, or unused ROM cart RAM test buffer via JML;
     actually callers pass a bank that maps (e.g. $00:1F20 or cart ROM free region in test). */
  uint32_t base = ((uint32_t)bank << 16) | addr16;
  for (int i = 0; i < len; i++) snes_write(s, base + (uint32_t)i, code[i]);
  c->e = false; c->i = true; c->d = false;
  c->mf = m8; c->xf = x8;
  c->dp = 0; c->db = db;
  c->a = a; c->x = x; c->y = y;
  c->sp = 0x01FF; c->k = bank; c->pc = addr16;
  c->stopped = false; c->waiting = false;
  uint64_t c0 = s->cycles;
  for (int step = 0; step < 50000; step++) {
    snes_runCpuCycle(s);
    if (c->stopped) break;
  }
  if (out_a) *out_a = c->a;
  if (out_mc) *out_mc = s->cycles - c0;
}
"""


def find_lakesnes() -> Path | None:
    env = os.environ.get("LAKESNES_DIR")
    for cand in ([Path(env)] if env else []) + [
        REPO_ROOT.parent / "lakesnes",
        DEFAULT_LAKESNES,
    ]:
        if cand is not None and (cand / "snes" / "snes.c").is_file():
            return cand
    return None


def parse_wla_symbols(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    section = ""
    for raw in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line
            continue
        if section == "[labels]":
            parts = line.split(None, 1)
            if len(parts) == 2 and ":" in parts[0] and ":" not in parts[1]:
                b_s, o_s = parts[0].split(":", 1)
                val = (int(b_s, 16) << 16) | int(o_s, 16)
                name = parts[1]
                labels[name] = val
                if name.startswith("Oracle_"):
                    labels.setdefault(name[7:], val)
    return labels


def lorom_pc(snes_addr: int) -> int:
    return ((snes_addr >> 16) & 0x7F) * 0x8000 + (snes_addr & 0x7FFF)


def read_rom24(rom: bytes, snes_addr: int) -> int:
    pc = lorom_pc(snes_addr)
    return rom[pc] | (rom[pc + 1] << 8) | (rom[pc + 2] << 16)


BANK2B_FREE_RE = re.compile(r"Bank2B Free Space:\s*(-?\d+)\s*bytes")
RECEIPT_BANK2B_RE = re.compile(r"\$2B\s+(-?\d+)\s+B\b")
BANK2B_MIN_FREE_BYTES = BANK2B_FREE_FLOOR
BANK2B_STREAM_START_PC = lorom_pc(0x2B8000)
BANK2B_STREAM_LIMIT_PC = lorom_pc(0x2BE000)
_SYM_SOURCE_ANCHORS = (
    "/Oracle_main.asm",
    "/Core/message.asm",
    "/Items/all_items.asm",
    "/Core/ram.asm",
)
_SYM_SOURCE_LINE_RE = re.compile(r"^([0-9A-Fa-f]+\s+[0-9A-Fa-f]+\s+)(.+)$")


def _resolve_rom_and_sym(
    env: dict[str, str] | None = None,
) -> tuple[Path, Path]:
    """Resolve compiled OOS_TEST_ROM / OOS_TEST_SYM; skip with reason when unset."""
    active_env = os.environ if env is None else env
    raw_rom = (active_env.get("OOS_TEST_ROM") or "").strip()
    raw_sym = (active_env.get("OOS_TEST_SYM") or "").strip()
    required = (active_env.get("OOS_TEST_ROM_REQUIRED") or "").strip() == "1"

    if not raw_rom and not raw_sym:
        msg = (
            "OOS_TEST_ROM and OOS_TEST_SYM are not set; point them to a compiled "
            "Oracle ROM and matching WLA .sym to run Abyss FastROM perf tests"
        )
        if required:
            raise FileNotFoundError(f"OOS_TEST_ROM_REQUIRED=1 but {msg}")
        raise unittest.SkipTest(msg)

    if raw_rom:
        rom_path = Path(raw_rom).expanduser()
        if not rom_path.is_file():
            raise FileNotFoundError(f"OOS_TEST_ROM does not exist: {rom_path}")
        if raw_sym:
            sym_path = Path(raw_sym).expanduser()
            if not sym_path.is_file():
                raise FileNotFoundError(f"OOS_TEST_SYM does not exist: {sym_path}")
            return rom_path, sym_path
        sibling_sym = rom_path.with_suffix(".sym")
        if sibling_sym.is_file():
            return rom_path, sibling_sym
        msg = (
            f"OOS_TEST_SYM is not set and no sibling .sym exists next to "
            f"OOS_TEST_ROM ({rom_path}); Abyss FastROM perf tests require "
            "a compiled ROM and matching WLA .sym"
        )
        if required:
            raise FileNotFoundError(f"OOS_TEST_ROM_REQUIRED=1 but {msg}")
        raise unittest.SkipTest(msg)

    sym_path = Path(raw_sym).expanduser()
    if not sym_path.is_file():
        raise FileNotFoundError(f"OOS_TEST_SYM does not exist: {sym_path}")
    sibling_rom = sym_path.with_suffix(".sfc")
    if sibling_rom.is_file():
        return sibling_rom, sym_path
    msg = (
        f"OOS_TEST_ROM is not set and no sibling .sfc exists next to "
        f"OOS_TEST_SYM ({sym_path}); Abyss FastROM perf tests require "
        "a compiled ROM and matching WLA .sym"
    )
    if required:
        raise FileNotFoundError(f"OOS_TEST_ROM_REQUIRED=1 but {msg}")
    raise unittest.SkipTest(msg)


def _normalize_sym_source_files(raw_sym: str, root: Path) -> str:
    """Normalize absolute build-root prefixes in WLA [source files] to repo-relative POSIX paths."""
    lines = raw_sym.splitlines()
    detected_prefix: str | None = None
    in_sources = False
    for line in lines:
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            in_sources = s == "[source files]"
            continue
        if not in_sources or not s or s.startswith(";"):
            continue
        m = _SYM_SOURCE_LINE_RE.match(s)
        if not m:
            continue
        norm = m.group(2).replace("\\", "/")
        for anchor in _SYM_SOURCE_ANCHORS:
            if norm.endswith(anchor):
                cand = norm[: -len(anchor) + 1]
                if cand.startswith("/"):
                    detected_prefix = cand
                    break
        if detected_prefix is not None:
            break

    root_prefixes: list[str] = []
    for p in (root.resolve().as_posix(), root.as_posix()):
        pref = p.rstrip("/") + "/"
        if pref not in root_prefixes:
            root_prefixes.append(pref)
    if detected_prefix is not None and detected_prefix not in root_prefixes:
        root_prefixes.insert(0, detected_prefix)

    out: list[str] = []
    in_sources = False
    for line in lines:
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            in_sources = s == "[source files]"
            out.append(line)
            continue
        if in_sources and s and not s.startswith(";"):
            m = _SYM_SOURCE_LINE_RE.match(s)
            if m:
                norm = m.group(2).replace("\\", "/")
                for pref in root_prefixes:
                    if norm.startswith(pref):
                        norm = norm[len(pref) :]
                        break
                while norm.startswith("./"):
                    norm = norm[2:]
                out.append(f"{m.group(1)}{norm}")
                continue
        out.append(line)
    return "\n".join(out) + ("\n" if raw_sym.endswith(("\n", "\r")) else "")


def _parse_bank2b_free_from_log(log_text: str) -> int | None:
    """Extract Asar's Bank2B Free Space diagnostic from build output."""
    m = BANK2B_FREE_RE.search(log_text)
    return int(m.group(1)) if m else None


def _load_matching_bank_headroom_receipt(
    receipt_path: Path, rom_sha256: str
) -> tuple[int | None, dict] | None:
    """Return (bank2b_free_bytes, check_entry) when receipt matches rom_sha256."""
    if not receipt_path.is_file():
        return None
    try:
        doc = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    out_sha = doc.get("artifacts", {}).get("output_rom", {}).get("sha256")
    if out_sha != rom_sha256:
        return None
    for entry in doc.get("checks", []):
        if entry.get("name") == "bank_headroom":
            m = RECEIPT_BANK2B_RE.search(str(entry.get("detail", "")))
            return (int(m.group(1)) if m else None), entry
    return None, {}


def _compute_bank2b_free_from_sym(sym_path: Path, root: Path) -> int | None:
    """Compute Bank $2B items-stream free bytes before $2BE000 from WLA .sym."""
    slices = _extract_org_slices(sym_path, root, min_bank=0x2B)
    stream = [
        sl for sl in slices
        if BANK2B_STREAM_START_PC <= sl.start_pc < BANK2B_STREAM_LIMIT_PC
    ]
    if not stream:
        return None
    return BANK2B_STREAM_LIMIT_PC - max(sl.end_pc for sl in stream)


def _discover_compiled_build_metadata(
    rom_path: Path,
    rom_bytes: bytes,
    env: dict[str, str] | None = None,
) -> tuple[Path | None, Path | None]:
    """Locate build log and SHA-256-matched build receipt for a prebuilt ROM."""
    active_env = os.environ if env is None else env
    rom_sha = hashlib.sha256(rom_bytes).hexdigest()

    env_log = (active_env.get("OOS_TEST_BUILD_LOG") or "").strip()
    log_path: Path | None = Path(env_log).expanduser() if env_log else None

    env_receipt = (active_env.get("OOS_TEST_BUILD_RECEIPT") or "").strip()
    receipt_path: Path | None = Path(env_receipt).expanduser() if env_receipt else None

    saw_sibling_receipt = False
    if receipt_path is None:
        for cand in (rom_path.with_suffix(".build.json"), Path(f"{rom_path}.build.json")):
            if cand.is_file():
                saw_sibling_receipt = True
                if _load_matching_bank_headroom_receipt(cand, rom_sha) is not None:
                    receipt_path = cand
                    break

    if log_path is None and not (saw_sibling_receipt and receipt_path is None):
        for cand in (rom_path.with_suffix(".asm.log"), Path(f"{rom_path}.asm.log")):
            if cand.is_file():
                log_path = cand
                break

    return log_path, receipt_path


def _resolve_bank2b_headroom(
    test_case: unittest.TestCase,
    *,
    rom_sha: str,
    norm_sym_path: Path,
    build_log_path: Path | None,
    build_receipt_path: Path | None,
    explicit_build_log: bool,
    explicit_build_receipt: bool,
    root: Path = REPO_ROOT,
) -> tuple[int, bool]:
    """Return (bank2b_free_bytes, should_run_bank_headroom_script)."""
    if explicit_build_log:
        test_case.assertIsNotNone(build_log_path)
        test_case.assertTrue(
            build_log_path is not None and build_log_path.is_file(),
            f"OOS_TEST_BUILD_LOG not found: {build_log_path}",
        )
        log_text = build_log_path.read_text(encoding="utf-8", errors="ignore")
        bank2b_free = _parse_bank2b_free_from_log(log_text)
        test_case.assertIsNotNone(bank2b_free, "Missing Bank2B Free Space diagnostic in build log")
        return int(bank2b_free), True

    if explicit_build_receipt or (build_receipt_path is not None and build_receipt_path.is_file()):
        test_case.assertIsNotNone(build_receipt_path)
        test_case.assertTrue(
            build_receipt_path is not None and build_receipt_path.is_file(),
            f"OOS_TEST_BUILD_RECEIPT not found: {build_receipt_path}",
        )
        parsed = _load_matching_bank_headroom_receipt(build_receipt_path, rom_sha)
        test_case.assertIsNotNone(
            parsed,
            f"Build receipt {build_receipt_path} does not match compiled ROM SHA-256",
        )
        bank2b_free, entry = parsed
        test_case.assertEqual(
            entry.get("name"),
            "bank_headroom",
            f"Receipt missing bank_headroom check: {build_receipt_path}",
        )
        test_case.assertEqual(entry.get("status"), "passed", f"Receipt bank_headroom check failed: {entry}")
        test_case.assertEqual(entry.get("exit_code"), 0, f"Receipt bank_headroom exit_code != 0: {entry}")
        test_case.assertIsNotNone(bank2b_free, f"Receipt bank_headroom detail missing $2B headroom: {entry}")
        return int(bank2b_free), False

    if build_log_path is not None and build_log_path.is_file():
        log_text = build_log_path.read_text(encoding="utf-8", errors="ignore")
        bank2b_free = _parse_bank2b_free_from_log(log_text)
        test_case.assertIsNotNone(bank2b_free, "Missing Bank2B Free Space diagnostic in sibling build log")
        return int(bank2b_free), True

    bank2b_free = _compute_bank2b_free_from_sym(norm_sym_path, root)
    test_case.assertIsNotNone(
        bank2b_free,
        "Missing Bank2B Free Space diagnostic (no build log, matching build receipt, or Bank $2B slices in .sym)",
    )
    return int(bank2b_free), False


def compile_abyss_lib(tmpdir: Path, lakesnes_dir: Path) -> C.CDLL:
    c_file = tmpdir / "abyss_harness.c"
    c_file.write_text(C_HARNESS_SRC, encoding="utf-8")
    lib_path = tmpdir / "libabyss_snes.dylib"
    c_srcs = sorted(str(p) for p in (lakesnes_dir / "snes").glob("*.c"))
    subprocess.run(
        [
            "cc", "-shared", "-fPIC", "-O2",
            f"-I{lakesnes_dir}",
            *c_srcs,
            str(c_file),
            "-o", str(lib_path),
        ],
        check=True,
    )
    lib = C.CDLL(str(lib_path))
    lib.abyss_create.argtypes = [C.c_char_p, C.c_int]
    lib.abyss_create.restype = C.c_void_p
    lib.abyss_destroy.argtypes = [C.c_void_p]
    lib.abyss_reset.argtypes = [C.c_void_p, C.c_bool]
    lib.abyss_set_button.argtypes = [C.c_void_p, C.c_int, C.c_bool]
    lib.abyss_clear_buttons.argtypes = [C.c_void_p]
    lib.abyss_rb.argtypes = [C.c_void_p, C.c_uint32]
    lib.abyss_rb.restype = C.c_uint8
    lib.abyss_wb.argtypes = [C.c_void_p, C.c_uint32, C.c_uint8]
    lib.abyss_get_fastmem.argtypes = [C.c_void_p]
    lib.abyss_get_fastmem.restype = C.c_int
    lib.abyss_measure_cpu_read.argtypes = [C.c_void_p, C.c_uint32, C.POINTER(C.c_uint8)]
    lib.abyss_measure_cpu_read.restype = C.c_uint64
    lib.abyss_get_cgram_word.argtypes = [C.c_void_p, C.c_int]
    lib.abyss_get_cgram_word.restype = C.c_uint16
    lib.abyss_run_frames.argtypes = [C.c_void_p, C.c_int]
    lib.abyss_run_measured_frame.argtypes = [
        C.c_void_p,
        C.POINTER(C.c_uint64), C.POINTER(C.c_uint64),
        C.POINTER(C.c_uint64), C.POINTER(C.c_int),
    ]
    lib.abyss_call_sub.argtypes = [
        C.c_void_p, C.c_uint32, C.c_int,
        C.c_uint16, C.c_uint16, C.c_uint16,
        C.c_bool, C.c_bool, C.c_uint8,
        C.POINTER(C.c_uint32), C.c_int, C.c_int,
        C.POINTER(C.c_uint16), C.POINTER(C.c_uint16), C.POINTER(C.c_uint16),
        C.POINTER(C.c_uint8), C.POINTER(C.c_uint16), C.POINTER(C.c_uint8),
        C.POINTER(C.c_uint64),
    ]
    lib.abyss_call_sub.restype = C.c_int
    return lib


class AbyssHarness:
    def __init__(self, lib: C.CDLL, rom_bytes: bytes):
        self.lib = lib
        self.rom_bytes = rom_bytes
        self.ctx = lib.abyss_create(rom_bytes, len(rom_bytes))
        assert self.ctx, "Failed to load ROM in LakeSNES"

    def close(self) -> None:
        if self.ctx:
            self.lib.abyss_destroy(self.ctx)
            self.ctx = None

    def reset(self, hard: bool = True) -> None:
        self.lib.abyss_reset(self.ctx, hard)

    def rb(self, addr: int) -> int:
        return int(self.lib.abyss_rb(self.ctx, addr))

    def rw(self, addr: int) -> int:
        return self.rb(addr) | (self.rb(addr + 1) << 8)

    def wb(self, addr: int, val: int) -> None:
        self.lib.abyss_wb(self.ctx, addr, val & 0xFF)

    def ww(self, addr: int, val: int) -> None:
        self.wb(addr, val & 0xFF)
        self.wb(addr + 1, (val >> 8) & 0xFF)

    def fastmem(self) -> int:
        return int(self.lib.abyss_get_fastmem(self.ctx))

    def measure_cpu_read(self, addr24: int) -> tuple[int, int]:
        out_v = C.c_uint8()
        mc = int(self.lib.abyss_measure_cpu_read(self.ctx, addr24, C.byref(out_v)))
        return mc, int(out_v.value)

    def cgram_word(self, idx: int) -> int:
        return int(self.lib.abyss_get_cgram_word(self.ctx, idx))

    def step_frames(self, n: int) -> None:
        self.lib.abyss_run_frames(self.ctx, n)

    def step_measured(self) -> dict[str, int]:
        act, wait, nmi = C.c_uint64(), C.c_uint64(), C.c_uint64()
        lag = C.c_int()
        self.lib.abyss_run_measured_frame(
            self.ctx, C.byref(act), C.byref(wait), C.byref(nmi), C.byref(lag)
        )
        return {
            "act": int(act.value),
            "wait": int(wait.value),
            "nmi": int(nmi.value),
            "lag": int(lag.value),
        }

    def measure_series(self, n: int, *, hold_btn: int | None = None) -> dict:
        self.lib.abyss_clear_buttons(self.ctx)
        if hold_btn is not None:
            self.lib.abyss_set_button(self.ctx, hold_btn, True)
        rows = [self.step_measured() for _ in range(n)]
        self.lib.abyss_clear_buttons(self.ctx)
        acts = [r["act"] for r in rows]
        lags = sum(r["lag"] for r in rows)
        return {
            "frames": n,
            "avg_act": sum(acts) // len(acts),
            "max_act": max(acts),
            "avg_nmi": sum(r["nmi"] for r in rows) // len(rows),
            "lags": lags,
            "rows": rows,
        }

    def call_jsl(
        self, target24: int, *, a: int = 0, x: int = 0, y: int = 0,
        m8: bool = True, x8: bool = True, db: int = 0x00,
        stop_pcs: tuple[int, ...] = (), max_steps: int = 200000,
    ) -> dict:
        return self._call_sub(target24, 1, a=a, x=x, y=y, m8=m8, x8=x8, db=db, stop_pcs=stop_pcs, max_steps=max_steps)

    def call_jsr(
        self, target24: int, *, a: int = 0, x: int = 0, y: int = 0,
        m8: bool = True, x8: bool = True, db: int = 0x00,
        stop_pcs: tuple[int, ...] = (), max_steps: int = 200000,
    ) -> dict:
        return self._call_sub(target24, 0, a=a, x=x, y=y, m8=m8, x8=x8, db=db, stop_pcs=stop_pcs, max_steps=max_steps)

    def _call_sub(
        self, target24: int, is_jsl: int, *, a: int, x: int, y: int,
        m8: bool, x8: bool, db: int, stop_pcs: tuple[int, ...], max_steps: int,
    ) -> dict:
        oa, ox, oy, osp = C.c_uint16(), C.c_uint16(), C.c_uint16(), C.c_uint16()
        odb, ofl = C.c_uint8(), C.c_uint8()
        omc = C.c_uint64()
        stops_arr = (C.c_uint32 * len(stop_pcs))(*stop_pcs) if stop_pcs else None
        rc = self.lib.abyss_call_sub(
            self.ctx, target24, is_jsl, a, x, y, m8, x8, db,
            stops_arr, len(stop_pcs), max_steps,
            C.byref(oa), C.byref(ox), C.byref(oy), C.byref(odb), C.byref(osp), C.byref(ofl), C.byref(omc),
        )
        assert rc == 0, f"Subroutine ${target24:06X} timed out (rc={rc})"
        return {
            "A": int(oa.value),
            "X": int(ox.value),
            "Y": int(oy.value),
            "DB": int(odb.value),
            "SP": int(osp.value),
            "C": bool(ofl.value & 1),
            "Z": bool(ofl.value & 2),
            "mc": int(omc.value),
        }

    def boot_to_gameplay(self) -> None:
        """Boot cold ROM with clean SRAM slot 1 through title/file-select into live gameplay."""
        self.reset(True)
        self.step_frames(20)
        buf = bytearray(0x500)
        buf[0x3E5] = 0xAA
        buf[0x3E6] = 0x55
        buf[0x3C5] = 0x02  # post-intro GameState
        buf[0x36C] = 0x18
        buf[0x36D] = 0x18
        for i, w in enumerate((0x0115, 0x0112, 0x0117, 0x0114)):
            buf[0x3D9 + i * 2] = w & 0xFF
            buf[0x3D9 + i * 2 + 1] = w >> 8
        tot = sum(buf[i] | (buf[i + 1] << 8) for i in range(0, 0x4FE, 2)) & 0xFFFF
        inv = (0x5A5A - tot) & 0xFFFF
        buf[0x4FE] = inv & 0xFF
        buf[0x4FF] = inv >> 8
        for off in (0, 0xF00):
            for i, v in enumerate(buf):
                self.wb(0x700000 + off + i, v)

        for frame in range(20, 2400):
            mode = self.rb(ADDR_MODE)
            sub = self.rb(ADDR_SUBMODE)
            if mode in (0x07, 0x09) and sub == 0x00:
                self.lib.abyss_clear_buttons(self.ctx)
                return
            self.lib.abyss_clear_buttons(self.ctx)
            if frame % 12 in (0, 1):
                if mode == 0x00 and sub >= 0x04:
                    self.lib.abyss_set_button(self.ctx, BTN_START, True)
                elif mode == 0x01 and sub == 0x05:
                    self.lib.abyss_set_button(self.ctx, BTN_A, True)
                elif mode == 0x01 and sub > 0x05:
                    self.lib.abyss_set_button(self.ctx, BTN_START, True)
                elif mode in (0x05, 0x14, 0x1B):
                    self.lib.abyss_set_button(self.ctx, BTN_A, True)
            self.step_frames(1)
        raise AssertionError(f"Timed out booting to gameplay; last mode=${self.rb(ADDR_MODE):02X}/${self.rb(ADDR_SUBMODE):02X}")

    def warp_overworld_area(self, *, world: int, via_room: int, hour: int = 11) -> int:
        """Load any outdoor overworld area via Module $08 exit table and settle to Module $09."""
        self.wb(ADDR_INDOORS, 0x00)
        self.wb(ADDR_SAVED_WORLD, world)
        self.wb(ADDR_FOLLOWER, 0x00)
        self.wb(ADDR_IN_DUNGEON, 0xFF)
        self.ww(ADDR_ROOM, via_room)
        self.wb(ADDR_HDMA, 0x00)
        self.wb(ADDR_MODE, 0x08)
        self.wb(ADDR_SUBMODE, 0x00)
        self.wb(ADDR_GAME_SUB, 0x00)
        for _ in range(240):
            self.step_frames(1)
            if self.rb(ADDR_MODE) == 0x09 and self.rb(ADDR_SUBMODE) == 0x00 and self.rb(ADDR_GAME_SUB) == 0x00:
                self.wb(ADDR_TIME_HOURS, hour)
                self.wb(ADDR_TIME_MINS, 0x00)
                self.step_frames(8)
                return self.rb(ADDR_AREA)
        raise AssertionError(f"Failed Module $08 warp to room=${via_room:04X}; mode=${self.rb(ADDR_MODE):02X}/${self.rb(ADDR_SUBMODE):02X}")


class TestAbyssFastRomPerf(unittest.TestCase):
    tmpdir: tempfile.TemporaryDirectory[str]
    rom_path: Path
    sym_path: Path
    rom_bytes: bytes
    labels: dict[str, int]
    build_log_path: Path | None
    build_receipt_path: Path | None
    _explicit_build_log: bool
    _explicit_build_receipt: bool
    build: dict
    lib: C.CDLL
    harness: AbyssHarness

    @classmethod
    def setUpClass(cls) -> None:
        cls.rom_path, cls.sym_path = _resolve_rom_and_sym()
        lakesnes_dir = find_lakesnes()
        if lakesnes_dir is None:
            raise unittest.SkipTest(
                "LakeSnes checkout required (set LAKESNES_DIR or clone ../lakesnes)"
            )
        cls.rom_bytes = cls.rom_path.read_bytes()
        cls.labels = parse_wla_symbols(cls.sym_path)
        cls._explicit_build_log = bool((os.environ.get("OOS_TEST_BUILD_LOG") or "").strip())
        cls._explicit_build_receipt = bool((os.environ.get("OOS_TEST_BUILD_RECEIPT") or "").strip())
        cls.build_log_path, cls.build_receipt_path = _discover_compiled_build_metadata(
            cls.rom_path, cls.rom_bytes
        )
        cls.build = {
            "rom_path": cls.rom_path,
            "rom_bytes": cls.rom_bytes,
            "sym_path": cls.sym_path,
            "labels": cls.labels,
        }
        cls.tmpdir = tempfile.TemporaryDirectory(prefix="oos-w3-abyss-fastrom-")
        try:
            td = Path(cls.tmpdir.name)
            cls.lib = compile_abyss_lib(td, lakesnes_dir)
            cls.harness = AbyssHarness(cls.lib, cls.rom_bytes)
        except Exception:
            cls.tmpdir.cleanup()
            raise

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "harness"):
            cls.harness.close()
        if hasattr(cls, "tmpdir"):
            cls.tmpdir.cleanup()

    def test_01_fastrom_header_register_bus_timing_and_dbr_safety(self) -> None:
        rom = self.build["rom_bytes"]
        self.assertEqual(rom[0x7FD5], 0x30, "Header $7FD5 must declare FastROM LoROM ($30)")
        self.assertEqual(rom[0x7FD7], 0x0C, "Header $7FD7 must declare 4MB ROM ($0C)")
        reset_vec = rom[0x7FFC] | (rom[0x7FFD] << 8)
        self.assertEqual(reset_vec, 0x8000, "Reset vector must stay at $008000")

        # Verify Reset $00802F hook JSLs FastRom_BootInit in $E8xxxx FastROM mirror
        pc_hook = lorom_pc(0x00802F)
        self.assertEqual(rom[pc_hook], 0x22)
        boot_init = self.build["labels"]["FastRom_BootInit"]
        self.assertGreaterEqual(boot_init, 0x688800)
        self.assertLess(boot_init, 0x688900)
        self.assertEqual(read_rom24(rom, 0x008030), boot_init | 0x800000)

        h = self.harness
        h.boot_to_gameplay()
        self.assertEqual(h.fastmem(), 1, "Cold boot must program $420D=#$01 (snes->fastMem=1)")

        # Exact hardware access-time proof: $00/$28 stay 8mc; $A8/$E8/$EE run at 6mc
        mc_00, _ = h.measure_cpu_read(0x008000)
        mc_28, _ = h.measure_cpu_read(0x288000)
        mc_a8, _ = h.measure_cpu_read(0xA88000)
        mc_e8, _ = h.measure_cpu_read(0xE88800)
        mc_ee, _ = h.measure_cpu_read(0xEE8000)
        self.assertEqual(mc_00, 8, "Vanilla bank $00 must remain SlowROM 8 mc")
        self.assertEqual(mc_28, 8, "Unmirrored bank $28 must read at 8 mc")
        self.assertEqual(mc_a8, 6, "FastROM mirror $A8 must read at 6 mc")
        self.assertEqual(mc_e8, 6, "FastROM mirror $E8 (Bank $68) must read at 6 mc")
        self.assertEqual(mc_ee, 6, "FastROM mirror $EE (ColorSub LUT) must read at 6 mc")

        # Critical pitfall check: executing FastRom_BootInit (PB=$E8) with DB=$00 accesses $00-$3F/$7E WRAM/MMIO cleanly
        h.wb(0x7E1F50, 0xA5)
        r = h.call_jsl(boot_init | 0x800000, m8=True, x8=True, db=0x00)
        self.assertEqual(r["DB"], 0x00, "FastRom_BootInit must preserve DBR=$00")
        self.assertEqual(h.fastmem(), 1)
        self.assertEqual(h.rb(0x7E1F50), 0xA5)
        print(f"[FastROM Bus] fastMem={h.fastmem()} $00={mc_00}mc $28={mc_28}mc $A8={mc_a8}mc $E8={mc_e8}mc $EE={mc_ee}mc")

    def test_02_fastrom_mirrors_wram_bank2b_overlap_and_lut_parity(self) -> None:
        # 1. Bank $2B must have 0 bytes added (>= BANK2B_FREE_FLOOR; see Tests/bank_budgets.py)
        raw_sym = self.sym_path.read_text(encoding="utf-8", errors="ignore")
        norm_sym = _normalize_sym_source_files(raw_sym, REPO_ROOT)
        nsym = Path(self.tmpdir.name) / "norm.sym"
        nsym.write_text(norm_sym, encoding="utf-8")

        rom_sha = hashlib.sha256(self.rom_bytes).hexdigest()
        bank2b_free, run_log_headroom = _resolve_bank2b_headroom(
            self,
            rom_sha=rom_sha,
            norm_sym_path=nsym,
            build_log_path=self.build_log_path,
            build_receipt_path=self.build_receipt_path,
            explicit_build_log=self._explicit_build_log,
            explicit_build_receipt=self._explicit_build_receipt,
        )
        self.assertGreaterEqual(
            bank2b_free,
            BANK2B_MIN_FREE_BYTES,
            f"Bank $2B headroom shrank: {bank2b_free} < {BANK2B_MIN_FREE_BYTES}",
        )

        # 2. All repo build overlap & headroom gates pass on compiled ROM.
        # Only check_org_overlap accepts --rom; it binds the .sym [rom checksum]
        # and build receipt to the cart under test. zscream/bank overlap read
        # the .sym alone, so the explicit nsym already scopes them to this cart.
        checks = [
            ("zscream_overlap", [sys.executable, "Scripts/Build/check_zscream_overlap.py", "--symbols", str(nsym)]),
            ("bank_overlap", [sys.executable, "Scripts/Build/check_bank_overlap.py", "--symbols", str(nsym)]),
            (
                "org_overlap",
                [
                    sys.executable, "Scripts/Build/check_org_overlap.py",
                    "--symbols", str(nsym),
                    "--root", str(REPO_ROOT),
                    "--rom", str(self.rom_path),
                ],
            ),
        ]
        if run_log_headroom and self.build_log_path is not None:
            checks.insert(
                0,
                ("bank_headroom", [sys.executable, "Scripts/Build/bank_headroom.py", "--log", str(self.build_log_path)]),
            )
        for name, cmd in checks:
            r = subprocess.run(cmd, cwd=REPO_ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            self.assertEqual(r.returncode, 0, f"{name} failed (rc={r.returncode}):\n{r.stdout}")

        # 3. Disjoint WRAM $7F5F42..$7F5F51 & ROM Bank $68 $688800..$68EFFF bounds
        labels = self.build["labels"]
        for sym in ("AbyssFastRom_PalSubColor", "AbyssFastRom_BatchFlag", "AbyssFastRom_PalStage"):
            addr = labels[sym]
            self.assertGreaterEqual(addr, 0x7F5F42, f"{sym} below $7F5F42")
            self.assertLessEqual(addr, 0x7F5F51, f"{sym} above $7F5F51")

        self.assertGreaterEqual(labels["LoadDayNight_LutFast"], 0x688900)
        self.assertLess(labels["TimeSystem_PalStage3"], 0x68F000)

        # 4. Entry mirror hooks route to $80+ FastROM banks
        rom = self.build["rom_bytes"]
        for site, expected_target in [
            (0x00802F, labels["FastRom_BootInit"] | 0x800000),
            (0x0089E0, labels["NmiArbiter_BeginVBlank"] | 0x800000),
            (0x008B25, labels["MidframeGuards_NmiDispatch"] | 0x800000),
            (0x068361, labels["HUD_ClockDisplay"] | 0x800000),
        ]:
            pc = lorom_pc(site)
            self.assertIn(rom[pc], (0x22, 0x5C), f"Expected JSL/JML at ${site:06X}")
            self.assertGreaterEqual(read_rom24(rom, site + 1), 0x800000)
            self.assertEqual(read_rom24(rom, site + 1), expected_target)

        # 5. LoadDayNightPaletteEffect (-> LoadDayNight_LutFast) + BatchTintAuxBuffer parity vs ColorSubEffect_Full64KLUT
        h = self.harness
        h.boot_to_gameplay()
        h.wb(ADDR_INDOORS, 0x00)
        h.wb(ADDR_MODE, 0x09)
        h.ww(labels["AbyssFastRom_BatchFlag"], 0x0000)
        pal_fx = labels["LoadDayNightPaletteEffect"] | 0x800000
        batch_tint = labels["BatchTintAuxBuffer"] | 0x800000
        cs_lut = labels["ColorSubEffect_Full64KLUT"] | 0x800000
        for hr, sample_cols in [
            (11, (0x0421, 0x7FFF, 0x1CE7, 0x5294)),
            (20, (0x0421, 0x7FFF, 0x1CE7, 0x5294)),
            (21, (0x0421, 0x7FFF, 0x1CE7, 0x5294)),
        ]:
            h.wb(ADDR_TIME_HOURS, hr)
            # Single-color LoadDayNightPaletteEffect parity across X<$41 (HUD untinted), BG X=$0042, and SP7 X=$01E0
            for x_idx, dest_addr in [(0x0020, 0x7EC320), (0x0042, 0x7EC342), (0x01E0, 0x7EC4E0)]:
                for col in sample_cols:
                    r_lut = h.call_jsl(pal_fx, a=col, x=x_idx, m8=False, x8=False, db=0x00)
                    got = r_lut["A"]
                    self.assertEqual(h.rw(dest_addr), got, f"dest mismatch h={hr} x={x_idx:#x}")
                    if x_idx < 0x41 or hr == 11:
                        self.assertEqual(got, col, f"expected raw col=${col:04X} h={hr} x={x_idx:#x}")
                    elif hr in (20, 21):
                        h.ww(ADDR_TIME_SUBCOLOR, col)
                        r_cs = h.call_jsl(cs_lut, m8=False, x8=False, db=0x00)
                        self.assertEqual(got, r_cs["A"], f"night h={hr} LUT parity col=${col:04X}")

        # Verify BatchFlag=1 bypasses <$01E0 BG slots (batch handles them) while still tinting >=$01E0 SP7
        h.wb(ADDR_TIME_HOURS, 20)
        h.ww(labels["AbyssFastRom_BatchFlag"], 0x0001)
        r_bg_skip = h.call_jsl(pal_fx, a=0x7FFF, x=0x0042, m8=False, x8=False, db=0x00)
        self.assertEqual(r_bg_skip["A"], 0x7FFF, "BatchFlag=1 must bypass <$01E0")
        h.ww(ADDR_TIME_SUBCOLOR, 0x7FFF)
        r_cs_ref = h.call_jsl(cs_lut, m8=False, x8=False, db=0x00)
        r_sp7 = h.call_jsl(pal_fx, a=0x7FFF, x=0x01E0, m8=False, x8=False, db=0x00)
        self.assertEqual(r_sp7["A"], r_cs_ref["A"], "BatchFlag=1 must still tint SP7 (>=$01E0)")
        h.ww(labels["AbyssFastRom_BatchFlag"], 0x0000)

        # Full BatchTintAuxBuffer pass at h=20 verifies exact tint of $7EC342..$7EC4DE vs scalar LUT
        h.wb(ADDR_TIME_HOURS, 20)
        for off in range(0x42, 0x1E0, 2):
            seed = ((off * 0x0107) ^ 0x1234) & 0x7FFF
            h.ww(ADDR_PAL_AUX + off, seed)
        h.call_jsl(batch_tint, m8=False, x8=False, db=0x00)
        for off in range(0x42, 0x1E0, 2):
            seed = ((off * 0x0107) ^ 0x1234) & 0x7FFF
            h.ww(ADDR_TIME_SUBCOLOR, seed)
            r_cs = h.call_jsl(cs_lut, m8=False, x8=False, db=0x00)
            self.assertEqual(h.rw(ADDR_PAL_AUX + off), r_cs["A"], f"BatchTintAuxBuffer mismatch off={off:#x}")

        # Indoors $1B=1 fast skip writes raw un-tinted input to aux RAM without calling ColorSub LUT
        h.wb(ADDR_INDOORS, 0x01)
        h.ww(ADDR_PAL_AUX + 0x42, 0x4321)
        r_ind = h.call_jsl(pal_fx, a=0x1111, x=0x0042, m8=False, x8=False, db=0x00)
        self.assertEqual(r_ind["A"], 0x1111)
        self.assertEqual(h.rw(ADDR_PAL_AUX + 0x42), 0x1111)
        h.wb(ADDR_INDOORS, 0x00)
        self.assertLess(r_ind["mc"], 600)

    def test_03_abyss_showcase_areas_scroll_bird_and_sh2_fixes(self) -> None:
        h = self.harness
        labels = self.build["labels"]
        h.boot_to_gameplay()

        # --- Part A: SH2-F3 GBC / Mask preservation (Moosh $07, Horse $09, Minish $05) ---
        link_anim_entry = labels.get("Link_HandleMovingAnimation_FullLongEntry", 0x07F176)
        stop_gbc = (0x02D8B0, 0x02ACBC, 0x07F176, 0x0ED1DE, link_anim_entry)
        saved_mode = h.rb(ADDR_MODE)
        for world, expected_normal in [(0x40, 0x06), (0x00, 0x00)]:
            for fn in (
                "LoadOverworld_CheckForGbcLink",
                "OverworldTransition_CheckForGbcLink",
                "LinkState_GameboyInDungeonEntrance",
                "MirrorWarp_PearlArrival",
                "LinkState_GameboyForm",
            ):
                addr = labels[fn]
                mode_for_fn = 0x15 if fn == "MirrorWarp_PearlArrival" else 0x09
                # Active animal/mask forms MUST survive all 5 GBC transition checks
                for mask_id in (0x01, 0x02, 0x03, 0x04, 0x05, 0x07, 0x09):
                    h.wb(ADDR_MODE, mode_for_fn)
                    h.wb(0x7EF357, 0x01)  # Moon Pearl present for MirrorWarp_PearlArrival
                    h.wb(ADDR_SAVED_WORLD, world)
                    h.wb(ADDR_INDOORS, 0x00)
                    h.wb(ADDR_CURRENT_MASK, mask_id)
                    h.wb(ADDR_LINK_GFX, 0x10)
                    h.call_jsl(addr, m8=True, x8=True, db=0x00, stop_pcs=stop_gbc)
                    self.assertEqual(
                        h.rb(ADDR_CURRENT_MASK), mask_id,
                        f"SH2-F3: {fn} clobbered mask=${mask_id:02X} in world=${world:02X}",
                    )
                # World switch check: Abyss ($40) converts $00->$06 across all 5 routines;
                # Light World ($00) restores $06->$00 on LoadOverworld / DungeonEntrance / CrossingWorlds.
                if world == 0x40 or fn in (
                    "LoadOverworld_CheckForGbcLink",
                    "LinkState_GameboyInDungeonEntrance",
                    "LinkState_GameboyForm",
                ):
                    start_mask = 0x00 if world == 0x40 else 0x06
                    h.wb(ADDR_MODE, mode_for_fn)
                    h.wb(0x7EF357, 0x01)
                    h.wb(ADDR_SAVED_WORLD, world)
                    h.wb(ADDR_INDOORS, 0x00)
                    h.wb(ADDR_CURRENT_MASK, start_mask)
                    h.wb(ADDR_LINK_GFX, 0x3B if start_mask == 0x06 else 0x10)
                    h.call_jsl(addr, m8=True, x8=True, db=0x00, stop_pcs=stop_gbc)
                    self.assertEqual(
                        h.rb(ADDR_CURRENT_MASK), expected_normal,
                        f"SH2-F3: {fn} failed form switch world=${world:02X} start=${start_mask:02X}",
                    )
        h.wb(ADDR_MODE, saved_mode)

        # --- Part B: SH2-F4 MidframeGuards NmiArbiter_ForceSpend / TrySpend ---
        nmi_custom_addr = labels.get("Nmi_CustomDmaUsed", 0x7F57D1)
        checked_uploaders = 0
        for name, substate, expected_cost in [
            ("Goldstar_NmiUpload", None, 64),
            ("Wolfos_NmiUpload", None, 256),
            ("D8Boss_NmiUpload", 0x80, 256),
            ("D8Boss_NmiUpload", 0xC8, 160),
        ]:
            if name not in labels:
                continue
            checked_uploaders += 1
            h.wb(ADDR_SLOT1_ACTIVE, 0x01)
            h.ww(ADDR_VBLANK_BUDGET, 2000)
            h.ww(ADDR_VBLANK_SPENT, 500)
            # Part A calls Mask_LoadSp7PaletteTimed (INC $15); clear TrySpend deferral
            # gates so clean-frame budget accounting is verified deterministically.
            h.wb(ADDR_SUBMODE, 0x00)
            h.wb(0x7E0015, 0x00)
            h.wb(0x7E0019, 0x00)
            h.wb(nmi_custom_addr, 0x00)
            h.wb(0x7F5F22, 0x00)
            h.wb(0x7F5F25, 0x00)
            h.wb(0x7F5F26, 0x00)
            if name == "Goldstar_NmiUpload":
                h.wb(ADDR_MODE, 0x07)
                h.wb(0x7F5F26, 0x01)  # Goldstar_NmiPending
                h.ww(0x7F5F27, labels["GFX_D6A0"] & 0xFFFF)
            elif name == "Wolfos_NmiUpload":
                h.wb(ADDR_MODE, 0x09)
                h.wb(ADDR_INDOORS, 0x00)
                h.wb(ADDR_AREA, 0x04)
                h.wb(0x7F5F22, 0x80)  # Wolfos_VramState
                h.wb(0x7F5F23, 0x04)  # Wolfos_LastArea
                h.wb(0x7F5F24, 0x00)  # Wolfos_LastInd
            elif name == "D8Boss_NmiUpload":
                h.wb(ADDR_MODE, 0x07)
                h.wb(ADDR_INDOORS, 0x01)
                h.ww(ADDR_ROOM, 0x0096)
                h.wb(0x7F5F25, substate)  # D8Boss_NmiState
            h.call_jsr(labels[name] | 0x800000, m8=True, x8=True, db=0x00)
            self.assertEqual(h.rw(ADDR_VBLANK_BUDGET), 2000 - expected_cost, f"SH2-F4 {name}({substate}) budget")
            self.assertEqual(h.rw(ADDR_VBLANK_SPENT), 500 + expected_cost, f"SH2-F4 {name}({substate}) spent")
        self.assertGreater(checked_uploaders, 0, "SH2-F4 expected at least one compiled NMI uploader")

        # CGRAM rollover ($15 != 0) must defer optional TrySpend uploaders cleanly by 1 frame
        if "Wolfos_NmiUpload" in labels:
            h.wb(ADDR_SLOT1_ACTIVE, 0x01)
            h.ww(ADDR_VBLANK_BUDGET, 2000)
            h.ww(ADDR_VBLANK_SPENT, 500)
            h.wb(ADDR_SUBMODE, 0x00)
            h.wb(0x7E0015, 0x01)
            h.wb(0x7E0019, 0x00)
            h.wb(nmi_custom_addr, 0x00)
            h.wb(ADDR_MODE, 0x09)
            h.wb(ADDR_INDOORS, 0x00)
            h.wb(ADDR_AREA, 0x04)
            h.wb(0x7F5F22, 0x80)  # Wolfos_VramState
            h.wb(0x7F5F23, 0x04)  # Wolfos_LastArea
            h.wb(0x7F5F24, 0x00)  # Wolfos_LastInd
            h.call_jsr(labels["Wolfos_NmiUpload"] | 0x800000, m8=True, x8=True, db=0x00)
            self.assertEqual(h.rw(ADDR_VBLANK_BUDGET), 2000, "SH2-F4 Wolfos_NmiUpload must defer on $15 != 0")
            self.assertEqual(h.rw(ADDR_VBLANK_SPENT), 500, "SH2-F4 Wolfos_NmiUpload must not spend on $15 != 0")
            self.assertEqual(h.rb(0x7F5F22), 0x80, "SH2-F4 Wolfos_NmiUpload must preserve VramState on deferral")
            h.wb(0x7E0015, 0x00)

        # --- Part C: SH2-F5 Docks $30/$31 subscreen & $9A cleared post-storm ---
        for dock_area in (0x30, 0x31):
            h.wb(ADDR_SAVED_WORLD, 0x00)
            h.wb(ADDR_INDOORS, 0x00)
            h.ww(ADDR_AREA, dock_area)
            h.wb(ADDR_STORY2, 0x00)       # Storm bit 7 cleared
            h.wb(ADDR_STORM_ACTIVE, 0x00)
            h.wb(ADDR_TS, 0x01)           # Stale subscreen TS
            h.wb(ADDR_CGADSUB, 0x72)      # Stale CGADSUB color math
            h.call_jsl(labels["ActivateSubScreen"] | 0x800000, m8=True, x8=True, db=0x00)
            self.assertEqual(h.rb(ADDR_TS), 0x00, f"SH2-F5 ActivateSubScreen TS on ${dock_area:02X}")

            h.wb(ADDR_TS, 0x01)
            h.wb(ADDR_CGADSUB, 0x72)
            h.wb(ADDR_STORM_ACTIVE, 0x00)
            h.call_jsr(labels["Overworld_ReloadSubscreenOverlay_Interupt"], m8=True, x8=False, db=0x02)
            self.assertEqual(h.rb(ADDR_TS), 0x00, f"SH2-F5 ReloadOverlay TS on ${dock_area:02X}")
            self.assertEqual(h.rb(ADDR_CGADSUB), 0x00, f"SH2-F5 ReloadOverlay $9A on ${dock_area:02X}")

            h.wb(ADDR_TS, 0x01)
            h.wb(ADDR_CGADSUB, 0x72)
            h.call_jsl(labels["Overworld_LoadBGColorAndSubscreenOverlay"], m8=False, x8=False, db=0x00)
            self.assertEqual(h.rb(ADDR_TS), 0x00, f"SH2-F5 LoadBGColor TS on ${dock_area:02X}")
            self.assertEqual(h.rb(ADDR_CGADSUB), 0x00, f"SH2-F5 LoadBGColor $9A on ${dock_area:02X}")

        # --- Part D: Live Eon Abyss Showcase across areas, scroll, day/night, GBC & bird ---
        h.boot_to_gameplay()
        metrics: list[tuple[str, dict]] = []
        abyss_warps = [
            ("ow40_idle_day", 0x0020, 0x40, 11, None),
            ("ow46_idle_day", 0x0024, 0x46, 11, None),
            ("ow4b_idle_day", 0x000C, 0x4B, 11, None),
            ("ow56_idle_day", 0x00F5, 0x56, 11, None),
            ("ow5c_idle_day", 0x000F, 0x5C, 11, None),
            ("ow63_idle_day", 0x00C9, 0x63, 11, None),
            ("ow63_walk_down", 0x00C9, 0x63, 11, BTN_DOWN),
            ("ow63_night_h20", 0x00C9, 0x63, 20, None),
            ("ow70_idle_day", 0x00F6, 0x70, 11, None),
        ]
        # Since 8489e1b8e, Masks/gbc_form.asm gives Mermaid Link ($0E) instead of
        # GBC Link ($06) on overworld areas where Mermaid_IsUnderwaterArea
        # (Masks/mermaid_form.asm) is true: $70-$75 and $78-$7D. The label is only
        # assembled when !MERMAID_FORM_DEFINED is set (Masks/all_masks.asm).
        mermaid_built = "Mermaid_IsUnderwaterArea" in labels

        def expected_abyss_mask(area: int) -> tuple[int, str]:
            if mermaid_built and (0x70 <= area <= 0x75 or 0x78 <= area <= 0x7D):
                return 0x0E, "Mermaid Link"
            return 0x06, "GBC Link"

        for tag, room, expected_area, hr, btn in abyss_warps:
            landed = h.warp_overworld_area(world=0x40, via_room=room, hour=hr)
            self.assertEqual(landed, expected_area, f"Expected Abyss area ${expected_area:02X}")
            want_mask, form_name = expected_abyss_mask(expected_area)
            self.assertEqual(
                h.rb(ADDR_CURRENT_MASK), want_mask, f"Expected {form_name} on ${expected_area:02X}"
            )
            sp7_before = [h.rw(ADDR_PAL_SP7_LIVE + i * 2) for i in range(16)]
            s = h.measure_series(45, hold_btn=btn)
            sp7_after = [h.rw(ADDR_PAL_SP7_LIVE + i * 2) for i in range(16)]
            self.assertEqual(s["lags"], 0, f"Lag frames in {tag} (lakesnes-indicative)")
            self.assertEqual(sp7_before, sp7_after, f"SP7 palette drifted in {tag}")
            metrics.append((tag, s))

        # Active $0AF4 Travel Bird flag in Abyss $63
        h.warp_overworld_area(world=0x40, via_room=0x00C9, hour=11)
        h.wb(ADDR_BIRD_STATE, 0x01)
        s_bird = h.measure_series(30)
        h.wb(ADDR_BIRD_STATE, 0x00)
        self.assertEqual(s_bird["lags"], 0, "Lag frame with $0AF4 bird active in Abyss $63")
        metrics.append(("ow63_bird_active", s_bird))

        # Screen transitions with aligned camera bounds ($40->$51 and $63->$65).
        # Both take the mosaic path (Module $09 sub $0D->$0E..$15->$16->$08->$00).
        # Measured on master 796decc1e/57468d37e (LakeSNES): $40->$51 returns to sub $00
        # at frame 198, $63->$65 at frame 178. Fade frames ($0D mosaic fade-out, $16
        # Module09_FadeBackInFromMosaic -> ApplyPaletteFilter $00E914) may lag: Link has
        # no control and the cost is the palette filter plus the room's sprites
        # (overseer ruling 2026-12-14). Lag is therefore counted only on frames where,
        # before and after the frame, Module is $09 and either
        #   - sub $00 (Module09_00_PlayerControl: Link has control, camera follows), or
        #   - sub $06/$14 (Overworld_RunScrollTransition: camera panning) with the
        #     INIDISP mirror $13 == $0F (screen fully lit; the mosaic path pans under
        #     forced blank $13 == $80, which is a fade frame, not a visible pan).
        # Any lag on those frames fails. After settling, Link keeps walking for
        # POST_SETTLE_FRAMES frames of player control so the strict check is not vacuous.
        SETTLE_LIMIT = 240
        POST_SETTLE_FRAMES = 30
        PAN_SUBMODES = (0x06, 0x14)

        def strict_frame_state() -> bool:
            if h.rb(ADDR_MODE) != 0x09:
                return False
            sub = h.rb(ADDR_SUBMODE)
            if sub == 0x00:
                return True
            return sub in PAN_SUBMODES and h.rb(ADDR_INIDISP_MIRROR) == 0x0F

        def measured_row() -> dict:
            strict_pre = strict_frame_state()
            sm_pre = h.rb(ADDR_SUBMODE)
            rm = h.step_measured()
            rm["sm_pre"] = sm_pre
            rm["sm_post"] = h.rb(ADDR_SUBMODE)
            rm["strict"] = strict_pre and strict_frame_state()
            return rm

        for s_tag, room, from_area, want_area, px, py, cx, cy, btn in [
            ("scroll_40_to_51", 0x0020, 0x40, 0x51, 0x02C0, 0x03E0, 0x0200, 0x031E, BTN_DOWN),
            ("scroll_63_to_65", 0x00C9, 0x63, 0x65, 0x09E0, 0x0890, 0x0900, 0x080B, BTN_RIGHT),
        ]:
            h.warp_overworld_area(world=0x40, via_room=room, hour=11)
            h.ww(ADDR_LINK_X, px)
            h.ww(ADDR_LINK_Y, py)
            h.ww(ADDR_SCR_X, cx)
            h.ww(ADDR_SCR_Y, cy)
            h.step_frames(2)
            h.lib.abyss_set_button(h.ctx, btn, True)
            s_rows = []
            settled = False
            for f_idx in range(SETTLE_LIMIT):
                rm = measured_row()
                s_rows.append(rm)
                if h.rb(ADDR_AREA) != from_area:
                    h.lib.abyss_clear_buttons(h.ctx)
                if f_idx > 15 and rm["sm_post"] == 0x00:
                    settled = True
                    break
            h.lib.abyss_clear_buttons(h.ctx)
            self.assertTrue(settled, f"{s_tag} did not settle to sub=$00 within {SETTLE_LIMIT} frames")
            self.assertEqual(h.rb(ADDR_AREA), want_area, f"{s_tag} landed in ${h.rb(ADDR_AREA):02X}")
            settle_frames = len(s_rows)
            h.lib.abyss_set_button(h.ctx, btn, True)
            for _ in range(POST_SETTLE_FRAMES):
                s_rows.append(measured_row())
            h.lib.abyss_clear_buttons(h.ctx)
            strict_rows = [x for x in s_rows if x["strict"]]
            self.assertGreaterEqual(
                len(strict_rows), POST_SETTLE_FRAMES,
                f"{s_tag} measured only {len(strict_rows)} player-control/visible-pan frames",
            )
            play_pan_lags = sum(1 for x in strict_rows if x["lag"])
            self.assertEqual(play_pan_lags, 0, f"{s_tag} had visible play/pan lag (lakesnes-indicative)")
            max_nmi = max(x["nmi"] for x in s_rows)
            self.assertLessEqual(max_nmi, 2500, f"{s_tag} NMI overrun risk: max_nmi={max_nmi}")
            acts = [x["act"] for x in strict_rows]
            metrics.append((s_tag, {
                "frames": settle_frames,
                "avg_act": sum(acts) // len(acts),
                "max_act": max(acts),
                "avg_nmi": sum(x["nmi"] for x in s_rows) // len(s_rows),
                "lags": play_pan_lags,
            }))

        # Check remaining Abyss regions ($50, $5B, $6A) steady idle frames (Module $09 ticks)
        h.warp_overworld_area(world=0x40, via_room=0x00C9, hour=11)
        for abyss_area in (0x50, 0x5B, 0x6A):
            h.wb(ADDR_AREA, abyss_area)
            s_a = h.measure_series(20)
            self.assertEqual(s_a["lags"], 0, f"Lag frame in Abyss area ${abyss_area:02X}")
            metrics.append((f"ow{abyss_area:02x}_steady", s_a))

        print("\n[LakeSnes Abyss FastROM — lakesnes-indicative (pending Mesen confirmation)]")
        for tag, s in metrics:
            print(f"  {tag:20s} avg_act={s['avg_act']:7d} max_act={s['max_act']:7d} avg_nmi={s['avg_nmi']:6d} lags={s['lags']}/{s['frames']}")

    def test_04_abyss_hourly_staging_plateau_and_abort(self) -> None:
        h = self.harness
        labels = self.build["labels"]
        pal_stage_addr = labels["AbyssFastRom_PalStage"]
        batch_flag_addr = labels["AbyssFastRom_BatchFlag"]

        h.boot_to_gameplay()
        h.warp_overworld_area(world=0x40, via_room=0x00C9, hour=11)

        # Plateau hours (11 -> 12) must skip redundant aux tint completely (0 lags, PalStage stays 0)
        h.wb(ADDR_TIME_HOURS, 11)
        h.wb(ADDR_TIME_MINS, 58)
        h.wb(ADDR_TIME_SPEED, 0x01)
        s_plat = h.measure_series(16)
        self.assertEqual(s_plat["lags"], 0, "Plateau 11->12 caused lag (lakesnes-indicative)")
        self.assertEqual(h.rb(pal_stage_addr), 0)
        self.assertEqual(h.rw(batch_flag_addr), 0)

        # Active transition rollovers (06->07, 07->08, 17->18, 19->20, 20->21) must complete with 0 lags
        for from_hr in (6, 7, 17, 19, 20):
            h.wb(ADDR_TIME_HOURS, from_hr)
            h.wb(ADDR_TIME_MINS, 59)
            h.wb(ADDR_TIME_SPEED, 0x01)
            prev_aux42 = h.rw(ADDR_PAL_AUX + 0x42) if from_hr == 19 else None
            s_hr = h.measure_series(16)
            self.assertEqual(s_hr["lags"], 0, f"Hourly {from_hr}->{from_hr+1} lagged (lakesnes-indicative)")
            self.assertEqual(h.rb(pal_stage_addr), 0, f"PalStage stuck after {from_hr}->{from_hr+1}")
            self.assertEqual(h.rw(batch_flag_addr), 0, f"BatchFlag stuck after {from_hr}->{from_hr+1}")
            if from_hr == 19:
                # 19->20 twilight tint updates aux/live BG colors away from 19:xx values
                self.assertNotEqual(h.rw(ADDR_PAL_AUX + 0x42), prev_aux42)
                self.assertNotEqual(h.cgram_word(0x41), 0x7FFF)

        # Mid-stage abort safety: if PalStage != 0 and player enters dungeon ($1B=1), next frame resets PalStage=0 cleanly
        h.wb(pal_stage_addr, 0x02)
        h.wb(ADDR_INDOORS, 0x01)
        h.call_jsl(labels["RunClock"] | 0x800000, m8=True, x8=True, db=0x00)
        self.assertEqual(h.rb(pal_stage_addr), 0)
        self.assertEqual(h.rw(batch_flag_addr), 0)
        h.wb(ADDR_INDOORS, 0x00)

    def test_05_lyra_resident_fast_exit_and_korl_docked_cull(self) -> None:
        h = self.harness
        labels = self.build["labels"]
        h.boot_to_gameplay()
        h.warp_overworld_area(world=0x40, via_room=0x00C9, hour=11)

        # 1. Lyra resident non-special fast bypass verification (when compiled):
        #    LW ($00) < 450 mc; DW/Abyss ($40/$63) OOST split-16K _NonW2 < 750 mc;
        #    Special OW ($80) takes full resident path (> 2x LW and > max non-special).
        if "Lyra_ResidentFull0" in labels:
            lyra_fn = labels["Lyra_ResidentFull0"]
            fast_mcs = []
            for area, max_mc in ((0x00, 450), (0x40, 750), (0x63, 750)):
                h.wb(ADDR_AREA, area)
                r = h.call_jsl(lyra_fn, a=0, x=0, y=0, m8=False, x8=False, db=0x00)
                self.assertLess(r["mc"], max_mc, f"Lyra_ResidentFull0 area=${area:02X} exceeded fast bypass limit? mc={r['mc']}")
                fast_mcs.append(r["mc"])
            h.wb(ADDR_AREA, 0x80)
            r_special = h.call_jsl(lyra_fn, a=0, x=0, y=0, m8=False, x8=False, db=0x00)
            self.assertGreater(r_special["mc"], fast_mcs[0] * 2,
                               f"Lyra_ResidentFull0 special area=$80 should take full resident path (fast={fast_mcs}, spec={r_special['mc']})")
            self.assertGreater(r_special["mc"], max(fast_mcs),
                               f"Lyra_ResidentFull0 special area=$80 should exceed non-special bypass (fast={fast_mcs}, spec={r_special['mc']})")
            print(f"[Lyra Resident <$80 Bypass — lakesnes-indicative] area00/40/63={fast_mcs} mc vs special80={r_special['mc']} mc")

        # 2. KORL_FrameEndDockedOam fast-exit & cross-world / viewport cull
        korl_fn = labels["KORL_FrameEndDockedOam"]
        # Case A: No anchor & clean state -> immediate fast-exit
        h.wb(ADDR_KORL_ANCHOR, 0x00)
        h.wb(ADDR_KORL_DOCK_CLEAR, 0x00)
        h.ww(ADDR_KORL_DOCK_OAM, 0x0000)
        r_no_anchor = h.call_jsl(korl_fn, m8=True, x8=True, db=0x00)
        self.assertLess(r_no_anchor["mc"], 600, f"KORL no-anchor fast-exit too slow: {r_no_anchor['mc']}")

        # Seed sentinel OAM $F0 across tail slots ($09F0..$09FC) and test cross-area cull (anchor=$00, player=$63)
        for off in range(0x01F0, 0x0200, 4):
            h.wb(ADDR_OAM_BUF + off + 1, 0xF0)
        h.ww(ADDR_KORL_MARKER, 0x4B4C)  # $4B4C ('KL') cold-init sentinel
        h.wb(ADDR_MODE, 0x09)
        h.wb(ADDR_SUBMODE, 0x00)
        h.wb(ADDR_INDOORS, 0x00)
        h.wb(ADDR_AREA, 0x63)
        h.wb(ADDR_KORL_MOUNTED, 0x00)
        h.wb(ADDR_KORL_ANCHOR, 0x01)
        h.wb(ADDR_KORL_AREA, 0x00)
        h.ww(ADDR_KORL_DOCK_OAM, 0x09F0)
        r_cross = h.call_jsl(korl_fn, m8=True, x8=True, db=0x00)
        self.assertLess(r_cross["mc"], 3500, f"KORL cross-area cull too slow: {r_cross['mc']}")
        self.assertEqual(h.rb(ADDR_OAM_BUF + 0x01F1), 0xF0, "Culled KORL must not draw OAM")

        # Same area ($63) but off-screen anchor X=$0400 vs camera $0800 -> bounding-box cull BEFORE 128-slot OAM scan
        h.wb(ADDR_KORL_AREA, 0x63)
        h.ww(ADDR_SCR_X, 0x0800)
        h.ww(ADDR_SCR_Y, 0x0800)
        h.ww(ADDR_KORL_X, 0x0400)
        h.ww(ADDR_KORL_Y, 0x0840)
        h.ww(ADDR_KORL_DOCK_OAM, 0x09F0)
        r_offscreen = h.call_jsl(korl_fn, m8=True, x8=True, db=0x00)
        self.assertLess(r_offscreen["mc"], 3500, f"KORL offscreen viewport cull too slow: {r_offscreen['mc']}")
        self.assertEqual(h.rb(ADDR_OAM_BUF + 0x01F1), 0xF0, "Offscreen culled KORL must not draw OAM")

        # Onscreen anchor draws docked boat into free OAM tail slots
        h.wb(ADDR_KORL_DOCK_CLEAR, 0x01)
        h.wb(ADDR_KORL_DOCK_STATE, 0xA2)
        h.wb(ADDR_KORL_DOCK_UP, 0x00)
        h.ww(ADDR_KORL_X, 0x0880)
        h.ww(ADDR_KORL_Y, 0x0860)
        r_onscreen = h.call_jsl(korl_fn, m8=True, x8=True, db=0x00)
        self.assertNotEqual(h.rw(ADDR_KORL_DOCK_OAM), 0x0000, "Onscreen KORL must populate KORL_DockOam")
        print(f"[KORL FastExit/Cull — lakesnes-indicative] no_anchor={r_no_anchor['mc']}mc cross_area={r_cross['mc']}mc offscreen={r_offscreen['mc']}mc onscreen={r_onscreen['mc']}mc")

    def test_06_palette_filter_bounce_runs_fastrom_mirror(self) -> None:
        """Mosaic fades step ApplyPaletteFilter through ApplyPaletteFilter_bounce ($02A2A0).

        Korok Cove entry ($17 -> $81, $11 = $17) lagged every other fade frame while the
        bounce ran the 200-colour filter from SlowROM $00E914. The bounce must run the
        same routine through the $80E914 FastROM mirror: identical WRAM, >= 10% fewer
        master clocks than the SlowROM entry. The unchanged SlowROM entry ($00E914,
        used by direct callers) is the control.
        """
        h = self.harness
        rom = self.build["rom_bytes"]
        if h.fastmem() != 1:
            h.boot_to_gameplay()
        self.assertEqual(h.fastmem(), 1, "Cold boot must program $420D=#$01")

        pal = 0x7EC000
        saved_pal = [h.rb(pal + i) for i in range(0x700)]
        saved_dp = [h.rb(0x7E0000 + i) for i in range(0x100)]
        h.wb(0x004200, 0x00)  # NMI off: a 230k mc call would otherwise absorb an NMI handler
        try:
            def seed(level: int, lighten: bool) -> None:
                for i in range(0x100):  # deterministic non-black targets with some black entries
                    colour = 0 if i % 11 == 0 else (i * 0x2D7B + 0x0421) & 0x7FFF
                    h.ww(0x7EC300 + 2 * i, colour)
                    h.ww(0x7EC500 + 2 * i, 0 if lighten else colour)
                h.ww(0x7EC007, level)
                h.ww(0x7EC009, 2 if lighten else 0)
                h.ww(0x7EC00B, 0 if lighten else 0x1F)
                h.wb(0x7E0015, 0x00)  # palette-upload flag (INC $15)
                h.wb(0x7E00B0, 0x00)  # fade substep (INC $B0 at the end of a fade)

            def snapshot() -> list[int]:
                return [h.rb(pal + i) for i in range(0x700)] + [h.rb(0x7E0000 + i) for i in (0x04, 0x05, 0x0C, 0x0D, 0x15, 0xB0, 0xB7, 0xB8)]

            ratios = []
            for level, lighten in ((0, False), (16, False), (30, True)):
                seed(level, lighten)
                slow = h.call_jsl(0x00E914, m8=True, x8=True, db=0x00)
                slow_wram = snapshot()
                seed(level, lighten)
                bounce = h.call_jsr(0x02A2A0, m8=True, x8=True, db=0x00)
                bounce_wram = snapshot()
                self.assertEqual(bounce_wram, slow_wram,
                                 f"bounce changed the filter result (level {level}, lighten {lighten})")
                self.assertEqual(bounce["DB"], 0x00, "bounce must restore DBR")
                self.assertEqual(bounce["SP"], 0x01FF, "bounce must balance the stack")
                ratios.append((level, slow["mc"], bounce["mc"]))
                self.assertLessEqual(
                    bounce["mc"], slow["mc"] * 0.9,
                    f"ApplyPaletteFilter_bounce still runs SlowROM: {bounce['mc']} mc vs $00E914 {slow['mc']} mc "
                    f"(level {level})")
        finally:
            for i, v in enumerate(saved_pal):
                h.wb(pal + i, v)
            for i, v in enumerate(saved_dp):
                h.wb(0x7E0000 + i, v)
            h.wb(0x004200, 0x81)  # FastRom_BootInit value: NMI + auto-joypad

        pc = lorom_pc(0x02A2A0)
        self.assertEqual(bytes(rom[pc:pc + 5]), bytes((0x22, 0x14, 0xE9, 0x80, 0x60)),
                         "ApplyPaletteFilter_bounce must be JSL $80E914 : RTS")
        print("[ApplyPaletteFilter bounce — lakesnes-indicative] "
              + " ".join(f"L{lv}: slow={s} bounce={b} ({100 * (s - b) / s:.1f}% saved)" for lv, s, b in ratios))


class AbyssFastRomResolverTests(unittest.TestCase):
    def test_unset_env_skips_with_reason(self) -> None:
        with self.assertRaises(unittest.SkipTest) as ctx:
            _resolve_rom_and_sym({})
        msg = str(ctx.exception)
        self.assertIn("OOS_TEST_ROM", msg)
        self.assertIn("OOS_TEST_SYM", msg)

    def test_required_env_raises_instead_of_skip(self) -> None:
        with self.assertRaises(FileNotFoundError):
            _resolve_rom_and_sym({"OOS_TEST_ROM_REQUIRED": "1"})

    def test_explicit_rom_and_sym_resolve(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rom = Path(tmp) / "cart.sfc"
            sym = Path(tmp) / "cart.sym"
            rom.write_bytes(b"\x00")
            sym.write_text("[labels]\n", encoding="utf-8")
            got_rom, got_sym = _resolve_rom_and_sym(
                {"OOS_TEST_ROM": str(rom), "OOS_TEST_SYM": str(sym)}
            )
            self.assertEqual((got_rom, got_sym), (rom, sym))

    def test_rom_only_uses_sibling_sym_or_skips(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rom = Path(tmp) / "cart.sfc"
            rom.write_bytes(b"\x00")
            with self.assertRaises(unittest.SkipTest) as ctx:
                _resolve_rom_and_sym({"OOS_TEST_ROM": str(rom)})
            self.assertIn("OOS_TEST_SYM", str(ctx.exception))
            with self.assertRaises(FileNotFoundError):
                _resolve_rom_and_sym({"OOS_TEST_ROM": str(rom), "OOS_TEST_ROM_REQUIRED": "1"})

            sym = rom.with_suffix(".sym")
            sym.write_text("[labels]\n", encoding="utf-8")
            self.assertEqual(
                _resolve_rom_and_sym({"OOS_TEST_ROM": str(rom)}),
                (rom, sym),
            )

    def test_missing_explicit_paths_raise_file_not_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing_rom = Path(tmp) / "missing.sfc"
            missing_sym = Path(tmp) / "missing.sym"
            with self.assertRaises(FileNotFoundError):
                _resolve_rom_and_sym(
                    {"OOS_TEST_ROM": str(missing_rom), "OOS_TEST_SYM": str(missing_sym)}
                )

    def test_normalize_sym_source_files_strips_external_root(self) -> None:
        raw = (
            "[labels]\n"
            "00:8000 Reset\n"
            "[source files]\n"
            "0000 11111111 /tmp/scratch-build/Core/message.asm\n"
            "0001 22222222 /tmp/scratch-build/.cache/special_overworld_native_data.asm\n"
            "[addr-to-line mapping]\n"
            "2b:8000 0000:0001\n"
        )
        expected = (
            "[labels]\n"
            "00:8000 Reset\n"
            "[source files]\n"
            "0000 11111111 Core/message.asm\n"
            "0001 22222222 .cache/special_overworld_native_data.asm\n"
            "[addr-to-line mapping]\n"
            "2b:8000 0000:0001\n"
        )
        self.assertEqual(_normalize_sym_source_files(raw, REPO_ROOT), expected)
        self.assertEqual(_normalize_sym_source_files(expected, REPO_ROOT), expected)


if __name__ == "__main__":
    unittest.main()
