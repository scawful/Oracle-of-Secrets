#!/usr/bin/env python3
"""Reusable in-process LakeSnes headless QA gauntlet runner for Oracle of Secrets.

Compiles Scripts/QA/gauntlet_shim.c against lakesnes/snes/*.c into a cached
shared library (zero Mesen2, >300 fps), boots either an existing
--rom or an isolated TemporaryDirectory assembly of --assemble-from <base_rom>,
runs deterministic gameplay scenarios from Scripts/QA/scenarios.py, verifies hardware
PPU/VRAM/OAM/CGRAM/timing invariants, and emits 256x224 PNG keyframes, labeled
contact sheets, and structured gauntlet_report.json.
"""
from __future__ import annotations

import argparse
import atexit
import bisect
import ctypes as C
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageDraw

try:
    import savestate_guard
except ImportError:
    _sg_qa_dir = str(Path(__file__).resolve().parent)
    if _sg_qa_dir not in sys.path:
        sys.path.insert(0, _sg_qa_dir)
    import savestate_guard

QA_DIR = Path(__file__).resolve().parent
REPO_ROOT = QA_DIR.parents[1]
if str(QA_DIR) not in sys.path:
    sys.path.insert(0, str(QA_DIR))

import settle_oracle as _settle_oracle

sys.path.insert(0, str(REPO_ROOT / "Scripts/Agents"))
from gameplay_cartridge import check_gameplay_sha, selection_path

DEFAULT_LAKESNES_CANDIDATES = (
    REPO_ROOT.parent / "lakesnes",
    REPO_ROOT.parent.parent / "lakesnes",
    Path("/Users/scawful/src/hobby/lakesnes"),
)
DEFAULT_ASAR_CANDIDATES = (
    Path("/Users/scawful/src/third_party/asar-repo/build/asar/bin/asar"),
)

_DEFAULT_PLAYABLE_MODULES = tuple(sorted(_settle_oracle.PLAYABLE_MODULES))
PLAYABLE_MODULES = _DEFAULT_PLAYABLE_MODULES
TIMING_STATUS_UNCONFIRMED = "unconfirmed_lakesnes_pending_mesen"

# Shared WRAM / SRAM addresses (matching Core/ram.asm & Core/sram.asm)
WRAM_MODULE = 0x7E0010
WRAM_SUB = 0x7E0011
WRAM_LAG = 0x7E0012
WRAM_BRIGHT = 0x7E0013
WRAM_FRAME = 0x7E001A
WRAM_INDOORS = 0x7E001B
WRAM_TMQ = 0x7E001C
WRAM_TSQ = 0x7E001D
WRAM_LINK_Y = 0x7E0020
WRAM_LINK_X = 0x7E0022
WRAM_LINK_Z = 0x7E0024
WRAM_LINK_DIR = 0x7E002F
WRAM_LINK_STATE = 0x7E005D
WRAM_AREA = 0x7E008A
WRAM_OVERLAY = 0x7E008C
WRAM_CGADSUBQ = 0x7E009A
WRAM_ROOM = 0x7E00A0
WRAM_LINK_GFX = 0x7E00BC
WRAM_BG2H = 0x7E00E2
WRAM_BG1H = 0x7E00E0
WRAM_BG1V = 0x7E00E6
WRAM_BG2V = 0x7E00E8
WRAM_CURRENT_ROOM_HDR0 = 0x7E0400
WRAM_SUBSCREEN_AREA = 0x7E040A
WRAM_CUR_BG_GFX = 0x7E0AA2
WRAM_CUR_SPR_GFX = 0x7E0AA3
WRAM_CUR_PAL_OVERRIDE = 0x7E0AB6
WRAM_MENU_MODE = 0x7E0200
WRAM_MASK = 0x7E02B2
WRAM_TEXT_SUB = 0x7E1CD4
WRAM_MSG_SUB = 0x7E1CD8
WRAM_CHOICE = 0x7E1CE8
WRAM_CHOICE_TIMER = 0x7E1CE9
WRAM_MESSAGE = 0x7E1CF0
WRAM_TILEMAPA = 0x7E2000

# Sprite tables (Bank 7E indexed by slot 0..15)
WRAM_SPR_Y = 0x7E0D00
WRAM_SPR_X = 0x7E0D10
WRAM_SPR_YH = 0x7E0D20
WRAM_SPR_XH = 0x7E0D30
WRAM_SPR_STATE = 0x7E0DD0
WRAM_SPR_TYPE = 0x7E0E20
WRAM_SPR_SUBTYPE = 0x7E0E30
WRAM_SPR_OAMPROP = 0x7E0F50

# Time system & Dynamic VRAM states
WRAM_TIME_HOURS = 0x7EE000
WRAM_TIME_MINS = 0x7EE001
WRAM_TIME_SPEED = 0x7EE002
WRAM_TIME_GFX_DIRTY = 0x7EE007

# SRAM mirror in WRAM ($7EF000-$7EF4FF)
SRAM_BASE = 0x7EF000
SRAM_BOW = 0x7EF340
SRAM_FLUTE = 0x7EF34C
SRAM_FLIPPERS = 0x7EF356
SRAM_PEARL = 0x7EF357
SRAM_SWORD = 0x7EF359
SRAM_SHIELD = 0x7EF35A
SRAM_MAX_HP = 0x7EF36C
SRAM_CUR_HP = 0x7EF36D
SRAM_ARROWS = 0x7EF377
SRAM_KYDROG_REMOVED = 0x7EF300
SRAM_INTRO_STATE = 0x7EF39E
SRAM_GAME_STATE = 0x7EF3C5
SRAM_OOSPROG2 = 0x7EF3C6
SRAM_SAVED_WORLD = 0x7EF3CA
SRAM_FOLLOWER_ID = 0x7EF3CC
SRAM_OOSPROG = 0x7EF3D6
SRAM_KORL_UNLOCKED = 0x7EF439
SRAM_SHEET_LIST = 0x7EFCC0

# SNES controller button bit indices matching lakesnes/main.c & input.c
BUTTON_BITS: dict[str, int] = {
    "B": 0,
    "Y": 1,
    "SELECT": 2,
    "START": 3,
    "UP": 4,
    "DOWN": 5,
    "LEFT": 6,
    "RIGHT": 7,
    "A": 8,
    "X": 9,
    "L": 10,
    "R": 11,
}

WLA_LABEL_RE = re.compile(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$")


class GauntletDmaEvent(C.Structure):
    _fields_ = [
        ("frame", C.c_uint32),
        ("vpos", C.c_uint16),
        ("in_vblank", C.c_uint8),
        ("channel", C.c_uint8),
        ("b_adr", C.c_uint8),
        ("mode", C.c_uint8),
        ("reserved", C.c_uint8 * 2),
        ("src_addr24", C.c_uint32),
        ("dst_vram_word", C.c_uint16),
        ("pad16", C.c_uint16),
        ("size", C.c_uint32),
        ("pc24", C.c_uint32),
    ]


class GauntletFrameStats(C.Structure):
    _fields_ = [
        ("frame_index", C.c_uint32),
        ("reserved0", C.c_uint32),
        ("total_mc", C.c_uint64),
        ("active_mc", C.c_uint64),
        ("nmi_mc", C.c_uint64),
        ("nmi_dma_bytes", C.c_uint32),
        ("midframe_dma_bytes", C.c_uint32),
        ("forced_blank_pc", C.c_uint32),
        ("slot1_last_src", C.c_uint32),
        ("slot1_last_pc", C.c_uint32),
        ("slot3_last_src", C.c_uint32),
        ("slot3_last_pc", C.c_uint32),
        ("vblank_end_vpos", C.c_uint16),
        ("vblank_end_hpos", C.c_uint16),
        ("midframe_forced_blank_lines", C.c_uint16),
        ("forced_blank_vpos", C.c_uint16),
        ("slot1_dma_count", C.c_uint16),
        ("slot3_dma_count", C.c_uint16),
        ("lag_frame", C.c_uint8),
        ("lag_byte_at_nmi", C.c_uint8),
        ("inidisp_end", C.c_uint8),
        ("brightness", C.c_uint8),
        ("forced_blank", C.c_uint8),
        ("cgadsub", C.c_uint8),
        ("cgwsel", C.c_uint8),
        ("tm", C.c_uint8),
        ("ts", C.c_uint8),
        ("ppu_mode", C.c_uint8),
        ("fast_mem", C.c_uint8),
        ("range_over", C.c_uint8),
        ("time_over", C.c_uint8),
        ("mosaic_size", C.c_uint8),
        ("mosaic_layers", C.c_uint8),
        ("nmi_sampled", C.c_uint8),
        ("end_pc", C.c_uint32),
        ("wild_pc", C.c_uint32),
        ("oam_overflow_pc", C.c_uint32),
        ("oam_overflow_addr", C.c_uint16),
        ("reserved2", C.c_uint16),
        ("spc_wait_ops", C.c_uint32),
        ("active_ops", C.c_uint32),
        ("active_display_ppu_dma_bytes", C.c_uint32),
        ("active_display_ppu_dma_pc", C.c_uint32),
        ("active_display_ppu_dma_vpos", C.c_uint16),
        ("active_display_ppu_dma_count", C.c_uint16),
        ("oam_alloc_overrun_pc", C.c_uint32),
        ("oam_alloc_overrun_addr", C.c_uint16),
        ("oam_alloc_overrun_base", C.c_uint16),
        ("oam_alloc_overrun_size", C.c_uint16),
        ("oam_alloc_overlap_base", C.c_uint16),
        ("oam_alloc_overlap_size", C.c_uint16),
        ("oam_alloc_overlap_with", C.c_uint16),
        ("oam_alloc_overlap_with_size", C.c_uint16),
        ("oam_alloc_overlap_sprite", C.c_uint16),
        ("oam_alloc_count", C.c_uint32),
        ("oam_alloc_overrun_sprite", C.c_uint16),
        ("oam_alloc_overrun_e40", C.c_uint16),
        ("oam_alloc_overlap_caller", C.c_uint32),
        ("oam_alloc_overlap_with_caller", C.c_uint32),
        ("oam_alloc_overrun_caller", C.c_uint32),
        ("oam_kill_frame_pc", C.c_uint32),
        ("oam_kill_frame_addr", C.c_uint16),
        ("oam_kill_frame_base", C.c_uint16),
        ("oam_kill_frame_size", C.c_uint16),
        ("oam_kill_frame_sprite", C.c_uint16),
        ("oam_kill_frame_e40", C.c_uint8),
        ("oam_kill_frame_state", C.c_uint8),
        ("oam_kill_frame_slots", C.c_uint16),
        ("oam_alloc_overrun_state", C.c_uint16),
        ("oam_absorb_shadow_slots", C.c_uint16),
        ("oam_absorb_shadow_pc", C.c_uint32),
        ("oam_absorb_shadow_addr", C.c_uint16),
        ("oam_absorb_shadow_base", C.c_uint16),
        ("oam_absorb_shadow_size", C.c_uint16),
        ("oam_absorb_shadow_sprite", C.c_uint16),
        ("oam_absorb_shadow_e40", C.c_uint8),
        ("oam_absorb_shadow_state", C.c_uint8),
        ("reserved4", C.c_uint16),
    ]


class GauntletPpuSnapshot(C.Structure):
    _fields_ = [
        ("obj_tile_adr1", C.c_uint16),
        ("obj_tile_adr2", C.c_uint16),
        ("bg_tilemap_adr", C.c_uint16 * 4),
        ("bg_tile_adr", C.c_uint16 * 4),
        ("bg_hscroll", C.c_uint16 * 4),
        ("bg_vscroll", C.c_uint16 * 4),
        ("inidisp", C.c_uint8),
        ("brightness", C.c_uint8),
        ("forced_blank", C.c_uint8),
        ("obj_size", C.c_uint8),
        ("obj_priority", C.c_uint8),
        ("mode", C.c_uint8),
        ("bg3_priority", C.c_uint8),
        ("tm", C.c_uint8),
        ("ts", C.c_uint8),
        ("tmw", C.c_uint8),
        ("tsw", C.c_uint8),
        ("cgwsel", C.c_uint8),
        ("cgadsub", C.c_uint8),
        ("fixed_r", C.c_uint8),
        ("fixed_g", C.c_uint8),
        ("fixed_b", C.c_uint8),
        ("overscan", C.c_uint8),
        ("interlace", C.c_uint8),
        ("range_over", C.c_uint8),
        ("time_over", C.c_uint8),
    ]


class GauntletCpuState(C.Structure):
    _fields_ = [
        ("a", C.c_uint16),
        ("x", C.c_uint16),
        ("y", C.c_uint16),
        ("sp", C.c_uint16),
        ("pc", C.c_uint16),
        ("dp", C.c_uint16),
        ("k", C.c_uint8),
        ("db", C.c_uint8),
        ("mf", C.c_uint8),
        ("xf", C.c_uint8),
        ("e", C.c_uint8),
        ("waiting", C.c_uint8),
        ("stopped", C.c_uint8),
        ("fast_mem", C.c_uint8),
        ("frame_count", C.c_uint32),
        ("cycles", C.c_uint64),
    ]


_SHIM_TMP_DIR: tempfile.TemporaryDirectory | None = None
_SHIM_LIB: C.CDLL | None = None


def find_lakesnes(explicit: Path | None = None) -> Path:
    candidates: list[Path] = []
    if explicit is not None:
        candidates.append(explicit)
    if os.environ.get("OOS_LAKESNES"):
        candidates.append(Path(os.environ["OOS_LAKESNES"]))
    candidates.extend(DEFAULT_LAKESNES_CANDIDATES)
    for cand in candidates:
        if (cand / "snes" / "snes.c").is_file():
            return cand
    raise FileNotFoundError("Could not locate lakesnes/snes checkout (set OOS_LAKESNES)")


def find_asar(explicit: str | None = None) -> Path:
    if explicit:
        p = Path(explicit)
        if p.is_file():
            return p
    if os.environ.get("ASAR_BIN") and Path(os.environ["ASAR_BIN"]).is_file():
        return Path(os.environ["ASAR_BIN"])
    for cand in DEFAULT_ASAR_CANDIDATES:
        if cand.is_file():
            return cand
    found = shutil.which("asar") or shutil.which("z3asm")
    if found:
        return Path(found)
    raise FileNotFoundError("Could not locate asar assembler (set ASAR_BIN)")


def find_z3ed() -> Path | None:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Tools"))
    from oracle_render import resolve_tool
    try:
        return resolve_tool()
    except FileNotFoundError:
        return None


def _configure_shim_signatures(lib: C.CDLL) -> C.CDLL:
    lib.gauntlet_create.argtypes = []
    lib.gauntlet_create.restype = C.c_void_p

    lib.gauntlet_destroy.argtypes = [C.c_void_p]
    lib.gauntlet_destroy.restype = None

    lib.gauntlet_load_rom.argtypes = [C.c_void_p, C.POINTER(C.c_uint8), C.c_int]
    lib.gauntlet_load_rom.restype = C.c_int

    lib.gauntlet_reset.argtypes = [C.c_void_p, C.c_int]
    lib.gauntlet_reset.restype = None

    lib.gauntlet_load_sram.argtypes = [C.c_void_p, C.POINTER(C.c_uint8), C.c_int]
    lib.gauntlet_load_sram.restype = C.c_int

    lib.gauntlet_save_sram.argtypes = [C.c_void_p, C.POINTER(C.c_uint8), C.c_int]
    lib.gauntlet_save_sram.restype = C.c_int

    lib.gauntlet_state_size.argtypes = [C.c_void_p]
    lib.gauntlet_state_size.restype = C.c_int

    lib.gauntlet_save_state.argtypes = [C.c_void_p, C.POINTER(C.c_uint8), C.c_int]
    lib.gauntlet_save_state.restype = C.c_int

    lib.gauntlet_load_state.argtypes = [C.c_void_p, C.POINTER(C.c_uint8), C.c_int]
    lib.gauntlet_load_state.restype = C.c_int

    lib.gauntlet_set_button.argtypes = [C.c_void_p, C.c_int, C.c_int, C.c_int]
    lib.gauntlet_set_button.restype = None

    lib.gauntlet_set_buttons_mask.argtypes = [C.c_void_p, C.c_int, C.c_uint16]
    lib.gauntlet_set_buttons_mask.restype = None

    lib.gauntlet_run_frame.argtypes = [C.c_void_p, C.POINTER(GauntletFrameStats)]
    lib.gauntlet_run_frame.restype = None

    lib.gauntlet_run_frames.argtypes = [C.c_void_p, C.c_int, C.POINTER(GauntletFrameStats)]
    lib.gauntlet_run_frames.restype = C.c_int

    lib.gauntlet_get_pixels_rgba.argtypes = [C.c_void_p, C.POINTER(C.c_uint8)]
    lib.gauntlet_get_pixels_rgba.restype = None

    lib.gauntlet_get_pixels_xrgb.argtypes = [C.c_void_p, C.POINTER(C.c_uint8)]
    lib.gauntlet_get_pixels_xrgb.restype = None

    lib.gauntlet_wram_ptr.argtypes = [C.c_void_p]
    lib.gauntlet_wram_ptr.restype = C.POINTER(C.c_uint8)

    lib.gauntlet_vram_ptr.argtypes = [C.c_void_p]
    lib.gauntlet_vram_ptr.restype = C.POINTER(C.c_uint16)

    lib.gauntlet_oam_ptr.argtypes = [C.c_void_p]
    lib.gauntlet_oam_ptr.restype = C.POINTER(C.c_uint16)

    lib.gauntlet_high_oam_ptr.argtypes = [C.c_void_p]
    lib.gauntlet_high_oam_ptr.restype = C.POINTER(C.c_uint8)

    lib.gauntlet_cgram_ptr.argtypes = [C.c_void_p]
    lib.gauntlet_cgram_ptr.restype = C.POINTER(C.c_uint16)

    lib.gauntlet_rom_ptr.argtypes = [C.c_void_p]
    lib.gauntlet_rom_ptr.restype = C.POINTER(C.c_uint8)

    lib.gauntlet_rom_size.argtypes = [C.c_void_p]
    lib.gauntlet_rom_size.restype = C.c_uint32

    lib.gauntlet_read_wram8.argtypes = [C.c_void_p, C.c_uint32]
    lib.gauntlet_read_wram8.restype = C.c_uint8

    lib.gauntlet_read_wram16.argtypes = [C.c_void_p, C.c_uint32]
    lib.gauntlet_read_wram16.restype = C.c_uint16

    lib.gauntlet_write_wram8.argtypes = [C.c_void_p, C.c_uint32, C.c_uint8]
    lib.gauntlet_write_wram8.restype = None

    lib.gauntlet_write_wram16.argtypes = [C.c_void_p, C.c_uint32, C.c_uint16]
    lib.gauntlet_write_wram16.restype = None

    lib.gauntlet_read_bus8.argtypes = [C.c_void_p, C.c_uint32]
    lib.gauntlet_read_bus8.restype = C.c_uint8

    lib.gauntlet_write_bus8.argtypes = [C.c_void_p, C.c_uint32, C.c_uint8]
    lib.gauntlet_write_bus8.restype = None

    lib.gauntlet_get_ppu_snapshot.argtypes = [C.c_void_p, C.POINTER(GauntletPpuSnapshot)]
    lib.gauntlet_get_ppu_snapshot.restype = None

    lib.gauntlet_get_cpu_state.argtypes = [C.c_void_p, C.POINTER(GauntletCpuState)]
    lib.gauntlet_get_cpu_state.restype = None

    lib.gauntlet_get_dma_log.argtypes = [
        C.c_void_p, C.POINTER(GauntletDmaEvent), C.c_int, C.POINTER(C.c_uint32)
    ]
    lib.gauntlet_get_dma_log.restype = C.c_int

    lib.gauntlet_get_pc_trail.argtypes = [
        C.c_void_p, C.POINTER(C.c_uint32), C.c_int, C.POINTER(C.c_uint32)
    ]
    lib.gauntlet_get_pc_trail.restype = C.c_int

    lib.gauntlet_oam_kill_frame_match.argtypes = [
        C.c_uint8, C.c_uint8, C.c_uint16, C.c_uint32, C.c_uint32, C.c_int
    ]
    lib.gauntlet_oam_kill_frame_match.restype = C.c_int

    lib.gauntlet_oam_absorb_shadow_match.argtypes = [
        C.c_uint8, C.c_uint8, C.c_uint16, C.c_uint16, C.c_uint32, C.c_uint32, C.c_int, C.c_uint32
    ]
    lib.gauntlet_oam_absorb_shadow_match.restype = C.c_int

    lib.gauntlet_debug_call_long.argtypes = [
        C.c_void_p, C.c_uint32, C.c_uint16, C.c_uint8, C.c_int, C.POINTER(GauntletFrameStats)
    ]
    lib.gauntlet_debug_call_long.restype = C.c_int
    return lib


def compile_shim(lakesnes_dir: Path | None = None, build_dir: Path | None = None) -> C.CDLL:
    global _SHIM_LIB, _SHIM_TMP_DIR
    # Route drivers can preload a receipt-pinned library before opening a console.
    if build_dir is None and _SHIM_LIB is not None:
        return _SHIM_LIB

    ls = find_lakesnes(lakesnes_dir).resolve()
    snes_dir = ls / "snes"
    shim_c = QA_DIR / "gauntlet_shim.c"
    if not shim_c.is_file():
        raise FileNotFoundError(f"Missing C shim source: {shim_c}")

    extra_sources = [shim_c] + [
        snes_dir / f"{name}.c"
        for name in ("snes", "snes_other", "apu", "spc", "dsp", "ppu", "dma", "cart", "input")
    ]
    # Packaged QA checkouts may omit Tests, and Windows lacks POSIX flock.
    cache_module = REPO_ROOT / "Tests" / "_lakesnes_cache.py"
    if build_dir is None and os.name == "posix" and cache_module.is_file():
        # Drivers may import tools from several checkouts into the same Python.
        spec = importlib.util.spec_from_file_location("_gauntlet_cache", cache_module)
        cache = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cache)
        # The cache supplies cpu.c and statehandler.c itself. Each process
        # still creates independent consoles, memory, inputs and checkpoints.
        so_path = cache.get_lakesnes_path(
            ls, extra_sources=extra_sources, extra_cflags=("-O3", f"-I{snes_dir}"),
            bind_toolchain=True,
        )
        _SHIM_LIB = _configure_shim_signatures(C.CDLL(str(so_path)))
        return _SHIM_LIB

    if build_dir is None:
        _SHIM_TMP_DIR = tempfile.TemporaryDirectory(prefix="oos-lakesnes-shim-")
        atexit.register(_SHIM_TMP_DIR.cleanup)
        out_dir = Path(_SHIM_TMP_DIR.name)
    else:
        build_dir.mkdir(parents=True, exist_ok=True)
        out_dir = build_dir
    ext = ".dylib" if sys.platform == "darwin" else ".so"
    so_path = out_dir / f"libgauntlet_lakesnes{ext}"
    c_sources = [*extra_sources, snes_dir / "cpu.c", snes_dir / "statehandler.c"]
    cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("clang") or "cc"
    subprocess.run(
        [cc, "-shared", "-fPIC", "-O3", f"-I{snes_dir}", *c_sources, "-o", str(so_path)],
        check=True,
        capture_output=True,
        text=True,
    )
    lib = _configure_shim_signatures(C.CDLL(str(so_path)))
    if build_dir is None:
        _SHIM_LIB = lib
    return lib


def parse_wla_symbols(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    in_labels = False
    for raw in sym_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if line == "[labels]":
            in_labels = True
            continue
        if line.startswith("[") and line.endswith("]"):
            in_labels = False
            continue
        if not in_labels or not line or line.startswith(";"):
            continue
        m = WLA_LABEL_RE.match(line)
        if m:
            bank = int(m.group(1), 16)
            addr = int(m.group(2), 16)
            labels[m.group(3)] = (bank << 16) | addr
    return labels


class SymbolIndex:
    """Fast nearest-symbol lookup for 24-bit SNES addresses."""

    def __init__(self, labels: dict[str, int] | None = None):
        self.labels = labels or {}
        by_addr: list[tuple[int, str]] = sorted(
            ((addr, name) for name, addr in self.labels.items() if (addr & 0xFFFF) >= 0x8000 or ((addr >> 16) & 0x7F) >= 0x40),
            key=lambda item: item[0],
        )
        self._addrs = [item[0] for item in by_addr]
        self._names = [item[1] for item in by_addr]

    def resolve(self, addr24: int, max_delta: int = 0x1000) -> str:
        if not self._addrs:
            return f"${addr24:06X}"
        idx = bisect.bisect_right(self._addrs, addr24) - 1
        if idx >= 0:
            base = self._addrs[idx]
            delta = addr24 - base
            if ((base >> 16) & 0x7F) == ((addr24 >> 16) & 0x7F) and 0 <= delta <= max_delta:
                name = self._names[idx]
                return f"{name}+${delta:X}" if delta else name
        return f"${addr24:06X}"


def sha256_bytes(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def parse_buttons_mask(buttons: str | list[str] | tuple[str, ...]) -> int:
    if not buttons:
        return 0
    if isinstance(buttons, str):
        tokens = [tok.strip().upper() for tok in re.split(r"[,+\s]+", buttons) if tok.strip()]
    else:
        tokens = [str(tok).strip().upper() for tok in buttons if str(tok).strip()]
    mask = 0
    for tok in tokens:
        if tok not in BUTTON_BITS:
            raise ValueError(f"Unknown SNES button {tok!r}")
        mask |= 1 << BUTTON_BITS[tok]
    return mask


@dataclass
class OamEntry:
    index: int
    x: int
    y: int
    tile: int
    page: int
    palette: int
    priority: int
    hflip: bool
    vflip: bool
    large: bool
    visible: bool

    @property
    def chr_word(self) -> int:
        return self.tile | (self.page << 8)

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "x": self.x,
            "y": self.y,
            "tile": self.tile,
            "page": self.page,
            "palette": self.palette,
            "priority": self.priority,
            "hflip": self.hflip,
            "vflip": self.vflip,
            "large": self.large,
            "visible": self.visible,
        }


def make_minimal_sram(slot: int = 1, *, total_bytes: int = 0x2000) -> bytes:
    """Create a minimal valid 8 KiB ALTTP/OOS SRAM image with a sealed 0x5A5A save slot."""
    if slot < 1 or slot > 3:
        raise ValueError(f"slot must be 1..3, got {slot}")
    sram = bytearray(total_bytes)
    slot_block = bytearray(0x500)
    # Vanilla InitializeSaveFile invariants ($0CDBF6-$0CDC0B) required by File Select
    slot_block[0x20C:0x20E] = (0xF000).to_bytes(2, "little")
    slot_block[0x20E:0x210] = (0xF000).to_bytes(2, "little")
    slot_block[0x3E5:0x3E7] = (0x55AA).to_bytes(2, "little")  # SaveFileValidity
    slot_block[0x405:0x407] = (0xFFFF).to_bytes(2, "little")  # DeathsMaxed init
    slot_block[0x30F] = 0x01  # Part00Flags (first wake done)
    slot_block[0x3C6] = 0x10  # OOSPROG2 bed-block cleared
    slot_block[0x36C] = 0x18  # MaxHealth (3 hearts)
    slot_block[0x36D] = 0x18  # CurrentHealth
    slot_block[0x36F] = 0xFF  # CurrentKeys outdoors sentinel
    # Encoded ALTTP file-select name 'LINK  ': L=0x0B, I=0x5F, N=0x0D, K=0x0A, space=0x59
    for i, c in enumerate((0x0B, 0x5F, 0x0D, 0x0A, 0x59, 0x59)):
        w = ((c & 0xF0) << 1) | (c & 0x0F)
        slot_block[0x3D9 + i * 2 : 0x3D9 + i * 2 + 2] = w.to_bytes(2, "little")
    word_sum = sum(int.from_bytes(slot_block[off:off + 2], "little") for off in range(0, 0x4FE, 2)) & 0xFFFF
    inv = (0x5A5A - word_sum) & 0xFFFF
    slot_block[0x4FE] = inv & 0xFF
    slot_block[0x4FF] = (inv >> 8) & 0xFF

    primary_off = (slot - 1) * 0x500
    backup_off = 0x0F00 + primary_off
    sram[primary_off:primary_off + 0x500] = slot_block
    if backup_off + 0x500 <= total_bytes:
        sram[backup_off:backup_off + 0x500] = slot_block
    return bytes(sram)


def decode_oam_entries(oam_words: list[int], high_oam: bytes, *, only_visible: bool = False) -> list[OamEntry]:
    entries: list[OamEntry] = []
    for i in range(128):
        w0 = oam_words[i * 2]
        w1 = oam_words[i * 2 + 1]
        hi_byte = high_oam[i >> 2]
        hi_bits = (hi_byte >> ((i & 3) * 2)) & 0x03
        x_low = w0 & 0xFF
        y = (w0 >> 8) & 0xFF
        x = x_low - 256 if (hi_bits & 0x01) else x_low
        large = bool(hi_bits & 0x02)
        tile = w1 & 0xFF
        attr = (w1 >> 8) & 0xFF
        page = attr & 0x01
        palette = (attr >> 1) & 0x07
        priority = (attr >> 4) & 0x03
        hflip = bool(attr & 0x40)
        vflip = bool(attr & 0x80)
        size_px = 16 if large else 8
        visible = (y < 224 or y >= 240) and (x + size_px > 0 and x < 256) and not (y >= 224 and y < 248)
        # In ALTTP/OOS hidden sprites use Y=$F0 (240); an 8/16px sprite at Y=240 wraps to top only if >= 241..255 with 16px, Y=240 is strictly offscreen on 224-line NTSC!
        if y == 0xF0:
            visible = False
        if only_visible and not visible:
            continue
        entries.append(
            OamEntry(
                index=i,
                x=x,
                y=y,
                tile=tile,
                page=page,
                palette=palette,
                priority=priority,
                hflip=hflip,
                vflip=vflip,
                large=large,
                visible=visible,
            )
        )
    return entries


def analyze_rgba_frame(rgba: bytes, dark_threshold: int = 12) -> dict[str, Any]:
    if len(rgba) != 256 * 224 * 4:
        raise ValueError(f"Expected 256x224 RGBA buffer ({256*224*4} B), got {len(rgba)}")
    leading_black = 0
    leading_active = True
    dark_rows = 0
    dark_flags = [False] * 224
    non_black_pixels = 0
    total_luma = 0
    colors: set[tuple[int, int, int]] = set()
    mv = memoryview(rgba)
    for y in range(224):
        row_off = y * 256 * 4
        row_dark = True
        for x in range(256):
            p = row_off + x * 4
            r, g, b = mv[p], mv[p + 1], mv[p + 2]
            if r > dark_threshold or g > dark_threshold or b > dark_threshold:
                row_dark = False
                non_black_pixels += 1
            total_luma += r + g + b
            if len(colors) < 512:
                colors.add((r, g, b))
        if row_dark:
            dark_rows += 1
            dark_flags[y] = True
            if leading_active:
                leading_black += 1
        else:
            leading_active = False

    # Interior horizontal black bands (contiguous dark rows strictly between non-dark rows)
    mid_band_max = 0
    mid_band_y = -1
    mid_black_total = 0
    last_lit = 223
    while last_lit >= 0 and dark_flags[last_lit]:
        last_lit -= 1
    run_len = 0
    run_start = -1
    for y in range(leading_black, last_lit + 1):
        if dark_flags[y]:
            if run_len == 0:
                run_start = y
            run_len += 1
            mid_black_total += 1
            if run_len > mid_band_max:
                mid_band_max = run_len
                mid_band_y = run_start
        else:
            run_len = 0

    total_px = 256 * 224
    return {
        "leading_black_scanlines": leading_black,
        "midframe_black_band_max_rows": mid_band_max,
        "midframe_black_band_y": mid_band_y,
        "midframe_black_rows_total": mid_black_total,
        "total_dark_scanlines": dark_rows,
        "all_black": dark_rows == 224,
        "non_black_ratio": round(non_black_pixels / total_px, 4),
        "mean_luma": round(total_luma / (total_px * 3), 2),
        "distinct_colors_capped": len(colors),
    }


def save_png(rgba: bytes, out_path: Path, *, scale: int = 1) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.frombytes("RGBA", (256, 224), rgba)
    if scale > 1:
        img = img.resize((256 * scale, 224 * scale), Image.Resampling.NEAREST)
    img.save(out_path, format="PNG")
    return out_path


@dataclass
class ContactPanel:
    label: str
    subtitle: str
    rgba: bytes
    status: str = "PASS"  # PASS | FAIL | INFO


def make_contact_sheet(
    panels: list[ContactPanel],
    out_path: Path,
    *,
    cols: int = 3,
    scale: int = 2,
    title: str = "Oracle of Secrets LakeSnes QA Gauntlet",
) -> Path | None:
    if not panels:
        return None
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pw = 256 * scale
    ph = 224 * scale
    header_h = 34
    label_h = 36
    pad = 10
    rows = (len(panels) + cols - 1) // cols
    sheet_w = pad + cols * (pw + pad)
    sheet_h = header_h + pad + rows * (ph + label_h + pad)
    canvas = Image.new("RGBA", (sheet_w, sheet_h), (20, 22, 28, 255))
    draw = ImageDraw.Draw(canvas)
    draw.text((pad, 10), title, fill=(240, 240, 245, 255))

    badge_colors = {
        "PASS": (42, 168, 92, 255),
        "FAIL": (208, 64, 64, 255),
        "INFO": (72, 130, 210, 255),
    }

    for idx, panel in enumerate(panels):
        r = idx // cols
        c = idx % cols
        x0 = pad + c * (pw + pad)
        y0 = header_h + pad + r * (ph + label_h + pad)
        img = Image.frombytes("RGBA", (256, 224), panel.rgba)
        if scale > 1:
            img = img.resize((pw, ph), Image.Resampling.NEAREST)
        canvas.paste(img, (x0, y0))
        border = badge_colors.get(panel.status, (120, 120, 130, 255))
        draw.rectangle([x0 - 1, y0 - 1, x0 + pw, y0 + ph], outline=border, width=2)
        draw.rectangle([x0, y0 + ph, x0 + pw, y0 + ph + label_h], fill=(32, 35, 44, 255))
        badge_w = 42
        draw.rectangle([x0 + 4, y0 + ph + 4, x0 + 4 + badge_w, y0 + ph + 18], fill=border)
        draw.text((x0 + 9, y0 + ph + 5), panel.status[:4], fill=(255, 255, 255, 255))
        draw.text((x0 + 52, y0 + ph + 5), panel.label[:56], fill=(240, 240, 245, 255))
        draw.text((x0 + 4, y0 + ph + 20), panel.subtitle[:76], fill=(185, 195, 210, 255))

    canvas.save(out_path, format="PNG")
    return out_path


@dataclass
class BuildResult:
    rom_path: Path
    sym_path: Path
    rom_bytes: bytes
    rom_sha256: str
    symbols: dict[str, int]
    base_rom_revision: int
    build_seconds: float
    log_text: str


def _detect_special_ow_revision(rom_bytes: bytes) -> int:
    off = ((0x28 & 0x7F) * 0x8000) + (0xF000 - 0x8000)
    if off + 10 <= len(rom_bytes) and rom_bytes[off:off + 8] == b"OOSOW192":
        return int.from_bytes(rom_bytes[off + 8:off + 10], "little")
    return 0


def assemble_isolated_rom(
    base_rom: Path,
    work_dir: Path,
    *,
    repo_root: Path = REPO_ROOT,
    asar_bin: Path | None = None,
    z3ed_bin: Path | None = None,
    yaze_project: Path | None = None,
    stamp_version: bool = False,
) -> BuildResult:
    """Assemble Oracle_main.asm against a disposable copy of base_rom inside work_dir.

    Never writes to repo_root, Roms/, or live .yazeproj/.
    """
    t0 = time.monotonic()
    asar = find_asar(str(asar_bin) if asar_bin else None)
    z3ed = z3ed_bin or find_z3ed()
    base_bytes = base_rom.read_bytes()
    rev = _detect_special_ow_revision(base_bytes)

    shadow = work_dir / "src"
    shadow.mkdir(parents=True, exist_ok=True)
    for entry in repo_root.iterdir():
        if entry.name in (".git", ".cache", "Dungeons", "Roms"):
            continue
        dst = shadow / entry.name
        if not dst.exists():
            dst.symlink_to(entry)

    (shadow / "Roms").mkdir(exist_ok=True)
    if (shadow / "Oracle_main.asm").is_symlink():
        (shadow / "Oracle_main.asm").unlink()
    shutil.copy2(repo_root / "Oracle_main.asm", shadow / "Oracle_main.asm")

    (shadow / "Dungeons").mkdir(exist_ok=True)
    for entry in (repo_root / "Dungeons").iterdir():
        if entry.name == "generated":
            continue
        dst = shadow / "Dungeons" / entry.name
        if not dst.exists():
            dst.symlink_to(entry)
    if (shadow / "Dungeons" / "d4_water_control.asm").is_symlink():
        (shadow / "Dungeons" / "d4_water_control.asm").unlink()
    shutil.copy2(repo_root / "Dungeons" / "d4_water_control.asm", shadow / "Dungeons" / "d4_water_control.asm")

    (shadow / "Dungeons" / "generated").mkdir(exist_ok=True)
    for entry in (repo_root / "Dungeons" / "generated").iterdir():
        if entry.name in ("d4_water", "water_gate_runtime_tables.asm"):
            continue
        dst = shadow / "Dungeons" / "generated" / entry.name
        if not dst.exists():
            dst.symlink_to(entry)
    wt_src = repo_root / "Dungeons" / "generated" / "water_gate_runtime_tables.asm"
    if wt_src.is_file():
        shutil.copy2(wt_src, shadow / "Dungeons" / "generated" / "water_gate_runtime_tables.asm")

    cache_dir = shadow / ".cache"
    cache_dir.mkdir(exist_ok=True)

    source_copy = work_dir / "base_ro_copy.sfc"
    out_rom = work_dir / "gauntlet_built.sfc"
    out_sym = work_dir / "gauntlet_built.sym"
    source_copy.write_bytes(base_bytes)
    out_rom.write_bytes(base_bytes)

    logs: list[str] = []

    if stamp_version:
        r_stamp = subprocess.run(
            [sys.executable, str(repo_root / "Scripts/Build/version_stamp.py"), "--rom", str(out_rom)],
            capture_output=True, text=True, check=True,
        )
        if r_stamp.stdout:
            logs.append(r_stamp.stdout.strip())

    # Prepare native overworld constants inside shadow/.cache
    lyra_args = [
        sys.executable,
        str(repo_root / "Scripts/Build/lyra_native_loaders.py"),
        "--rom", str(source_copy),
        "--constants", str(cache_dir / "special_overworld_reader_constants.asm"),
        "--build-cache", str(cache_dir),
    ]
    if z3ed is not None:
        lyra_args.extend(["--z3ed", str(z3ed)])

    if rev == 5:
        # Build a disposable project descriptor inside work_dir referencing repo_root's
        # read-only source_spec + our isolated source_copy ROM.
        spec_rel = "Data/graphics/source_sprite_sheets.json"
        spec_sha1 = hashlib.sha1((repo_root / spec_rel).read_bytes()).hexdigest()
        disp_proj = work_dir / "disposable_project.yaze"
        disp_proj.write_text(
            "\n".join([
                "[files]",
                f"rom_filename={source_copy}",
                f"code_folder={repo_root}",
                "[graphics_sheets]",
                f"source_spec={spec_rel}",
                f"source_spec_sha1={spec_sha1}",
                "[feature_flags]",
                "experimental_page_tile16=true",
                "[rom_addresses]",
                "overworld_anim_palette_extension_pc=0x22FE40",
                "overworld_anim_palette_extension_count=0x000010",
                "overworld_anim_palette_extension_abi=0x000001",
                "overworld_main_palette_extension_pc=0x22F400",
                "overworld_main_palette_extension_count=0x000010",
                "overworld_main_palette_extension_abi=0x000001",
                "overworld_aux_palette_extension_pc=0x22F900",
                "overworld_aux_palette_extension_count=0x000020",
                "overworld_aux_palette_extension_abi=0x000001",
                # Required when main/aux/anim extensions are declared: SOW maps such as
                # $81 use area_palette $56 (legacy 00–1E + extension count $38 → max $56).
                "overworld_palette_set_extension_pc=0x22FF20",
                "overworld_palette_set_extension_count=0x000038",
                "overworld_palette_set_extension_abi=0x000001",
            ]) + "\n",
            encoding="utf-8",
        )
        lyra_args.extend(["--experimental-page-tile16", "--project-context", str(disp_proj)])

    r_lyra = subprocess.run(lyra_args, capture_output=True, text=True)
    if r_lyra.returncode != 0:
        raise RuntimeError(f"lyra_native_loaders failed ({r_lyra.returncode}):\n{r_lyra.stdout}\n{r_lyra.stderr}")
    logs.append(r_lyra.stdout.strip())

    # Generate isolated D4 water gate binaries in shadow/Dungeons/generated/
    if z3ed is not None:
        r_d4 = subprocess.run(
            [
                sys.executable,
                str(repo_root / "Scripts/Rooms/d4_water_rooms.py"),
                "--derive-saved",
                "--root", str(shadow),
                "--source", str(source_copy),
                "--output", str(shadow / "Dungeons" / "generated"),
                "--z3ed", str(z3ed),
            ],
            capture_output=True, text=True,
        )
        if r_d4.returncode != 0:
            raise RuntimeError(f"d4_water_rooms failed ({r_d4.returncode}):\n{r_d4.stdout}\n{r_d4.stderr}")

    def _run_asar() -> subprocess.CompletedProcess[str]:
        res = subprocess.run(
            [
                str(asar),
                "--no-title-check",
                f"-I{shadow}",
                "--symbols=wla",
                f"--symbols-path={out_sym}",
                str(shadow / "Oracle_main.asm"),
                str(out_rom),
            ],
            cwd=str(shadow),
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"asar failed ({res.returncode}):\n{res.stdout}\n{res.stderr}")
        return res

    r_asar = _run_asar()
    logs.append(r_asar.stdout.strip())

    if (cache_dir / "special_overworld_native_source.json").is_file():
        seal_args = [
            sys.executable,
            str(repo_root / "Scripts/Build/lyra_native_loaders.py"),
            "--rom", str(source_copy),
            "--seal-compiled", str(out_rom),
            "--symbols", str(out_sym),
            "--build-cache", str(cache_dir),
        ]
        if z3ed is not None:
            seal_args.extend(["--z3ed", str(z3ed)])
        if rev == 5:
            seal_args.extend(["--experimental-page-tile16", "--project-context", str(work_dir / "disposable_project.yaze")])
        r_seal = subprocess.run(seal_args, capture_output=True, text=True)
        if r_seal.returncode != 0:
            raise RuntimeError(f"lyra seal failed:\n{r_seal.stdout}\n{r_seal.stderr}")
        if (cache_dir / "binaries" / "special-overworld-directory.bin").is_file():
            out_rom.write_bytes(base_bytes)
            if stamp_version:
                subprocess.run(
                    [sys.executable, str(repo_root / "Scripts/Build/version_stamp.py"), "--rom", str(out_rom)],
                    capture_output=True, text=True, check=True,
                )
            r_asar = _run_asar()
            logs.append(r_asar.stdout.strip())

    rom_bytes = out_rom.read_bytes()
    symbols = parse_wla_symbols(out_sym)
    return BuildResult(
        rom_path=out_rom,
        sym_path=out_sym,
        rom_bytes=rom_bytes,
        rom_sha256=sha256_bytes(rom_bytes),
        symbols=symbols,
        base_rom_revision=rev,
        build_seconds=round(time.monotonic() - t0, 3),
        log_text="\n".join(logs),
    )


class LakeSnesRuntime:
    """High-speed in-process full-SNES LakeSnes runtime with OOS scenario helpers."""

    def __init__(
        self,
        rom_bytes: bytes,
        *,
        symbols: dict[str, int] | None = None,
        lakesnes_dir: Path | None = None,
        artifacts_dir: Path | None = None,
        tripwires: Any = None,
    ):
        self.rom_bytes = bytes(rom_bytes)
        if (selection_path().parent.parent.exists() or "OOS_GAMEPLAY_SELECTION" in os.environ
                or "OOS_NATIVE_SESSION_RECORD_ID" in os.environ):
            check_gameplay_sha(sha256_bytes(self.rom_bytes))
        self.lib = compile_shim(lakesnes_dir)
        self.sym_index = SymbolIndex(symbols)
        self.artifacts_dir = artifacts_dir
        self.tripwires = None
        self.frame_observer = None
        self._ctx: int | None = None
        self._px_buf = (C.c_uint8 * (256 * 224 * 4))()
        self._boot_state: bytes | None = None
        self.frames_run = 0
        self.wall_seconds = 0.0
        self.open()
        if tripwires is not None:
            self.attach_tripwires(tripwires)

    def attach_tripwires(self, monitor: Any | None) -> None:
        self.tripwires = monitor
        if monitor is not None and hasattr(monitor, "config"):
            banks = min(128, (len(self.rom_bytes) + 0x7FFF) // 0x8000)
            if banks > 0:
                monitor.config.rom_bank_count = banks

    def open(self) -> "LakeSnesRuntime":
        if self._ctx is not None:
            return self
        ctx = self.lib.gauntlet_create()
        if not ctx:
            raise RuntimeError("gauntlet_create failed")
        buf = (C.c_uint8 * len(self.rom_bytes)).from_buffer_copy(self.rom_bytes)
        ok = self.lib.gauntlet_load_rom(ctx, buf, len(self.rom_bytes))
        if not ok:
            self.lib.gauntlet_destroy(ctx)
            raise RuntimeError("gauntlet_load_rom failed")
        self._ctx = ctx
        self.rom_sha256 = sha256_bytes(self.rom_bytes)
        self._opened_at = self.frames_run
        self.input_evidence = {}
        self._input_log = os.environ.get("OOS_LAKESNES_INPUT_LOG")
        self._runtime_id = uuid.uuid4().hex if self._input_log else None
        try:
            self._record_input("rom", sha256=self.rom_sha256, bytes=len(self.rom_bytes))
        except OSError:
            self.close()
            raise
        return self

    def _record_input(self, event_name: str, **details) -> None:
        """One observation per kind and console, including drivers that never call close()."""
        event = {"frame": self.frames_run - self._opened_at, **details}
        self.input_evidence[event_name] = event
        if self._input_log:
            # One append per event, shared by nested workers and independent search consoles.
            line = json.dumps({"runtime": self._runtime_id, "event": event_name, **event}) + "\n"
            with open(self._input_log, "ab", buffering=0) as log:
                log.write(line.encode())

    def _record_load(self, kind: str, data: bytes) -> None:
        key = "seed" if self.frames_run == self._opened_at and "seed" not in self.input_evidence else "first_reload"
        if key not in self.input_evidence:
            self._record_input(key, kind=kind, sha256=sha256_bytes(data), bytes=len(data))

    def _record_write(self, addr: int, val: int, width: int) -> None:
        if "first_wram_write" not in self.input_evidence:
            self._record_input("first_wram_write", address=addr, value=val, width=width)
        # gauntlet_write_wram8 aliases addresses into the 128 KiB WRAM buffer.
        if ("first_hp_write" not in self.input_evidence
                and ((SRAM_CUR_HP - addr) & 0x1FFFF) < width):
            self._record_input("first_hp_write", address=addr, value=val, width=width)

    def close(self) -> None:
        if self._ctx is not None:
            self.lib.gauntlet_destroy(self._ctx)
            self._ctx = None

    def __enter__(self) -> "LakeSnesRuntime":
        return self.open()

    def __exit__(self, *_exc) -> None:
        self.close()

    def _check_open(self) -> int:
        if self._ctx is None:
            raise RuntimeError("LakeSnesRuntime is closed")
        return self._ctx

    def reset(self, *, hard: bool = True) -> None:
        self.lib.gauntlet_reset(self._check_open(), 1 if hard else 0)
        if self.tripwires is not None and hasattr(self.tripwires, "reset"):
            # A reset (e.g. boot_to_playable) re-arms the title baseline but must
            # never erase a hit that already happened in this run.
            latched = getattr(self.tripwires, "first_hit", None)
            self.tripwires.reset()
            if latched is not None:
                self.tripwires.first_hit = latched

    def load_sram(self, sram_bytes: bytes) -> bool:
        buf = (C.c_uint8 * len(sram_bytes)).from_buffer_copy(sram_bytes)
        loaded = bool(self.lib.gauntlet_load_sram(self._check_open(), buf, len(sram_bytes)))
        if loaded:
            self._record_load("sram", sram_bytes)
        return loaded

    def read_sram(self) -> bytes:
        ctx = self._check_open()
        needed = self.lib.gauntlet_save_sram(ctx, None, 0)
        if needed <= 0:
            return b""
        buf = (C.c_uint8 * needed)()
        got = self.lib.gauntlet_save_sram(ctx, buf, needed)
        return bytes(buf[:got])

    def save_state(self) -> bytes:
        ctx = self._check_open()
        needed = self.lib.gauntlet_state_size(ctx)
        buf = (C.c_uint8 * needed)()
        got = self.lib.gauntlet_save_state(ctx, buf, needed)
        if got <= 0:
            raise RuntimeError("gauntlet_save_state failed")
        blob = bytes(buf[:got])
        savestate_guard.register_live_snapshot(blob, rom_sha256=self.rom_sha256)
        return blob

    def load_state(
        self,
        state_blob: bytes,
        *,
        state_path: Path | str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        savestate_guard.require_matching_savestate_bytes(
            state_blob,
            rom_sha256=self.rom_sha256,
            state_path=state_path,
            metadata=metadata,
        )
        ctx = self._check_open()
        buf = (C.c_uint8 * len(state_blob)).from_buffer_copy(state_blob)
        if not self.lib.gauntlet_load_state(ctx, buf, len(state_blob)):
            raise RuntimeError("gauntlet_load_state failed")
        self._record_load("state", state_blob)
        if self.tripwires is not None and hasattr(self.tripwires, "notify_discontinuity"):
            self.tripwires.notify_discontinuity()

    def load_state_file(
        self,
        state_path: Path | str,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        sp = Path(state_path)
        meta = savestate_guard.require_matching_savestate(
            sp,
            rom_sha256=self.rom_sha256,
            metadata=metadata,
        )
        self.load_state(sp.read_bytes(), state_path=sp, metadata=metadata)
        return meta

    def u8(self, addr: int) -> int:
        return int(self.lib.gauntlet_read_wram8(self._check_open(), addr))

    def u16(self, addr: int) -> int:
        return int(self.lib.gauntlet_read_wram16(self._check_open(), addr))

    def w8(self, addr: int, val: int) -> None:
        self.lib.gauntlet_write_wram8(self._check_open(), addr, val & 0xFF)
        self._record_write(addr, val & 0xFF, 1)

    def w16(self, addr: int, val: int) -> None:
        self.lib.gauntlet_write_wram16(self._check_open(), addr, val & 0xFFFF)
        self._record_write(addr, val & 0xFFFF, 2)

    def apply_writes(self, writes: list[dict[str, Any]]) -> None:
        for item in writes:
            addr = int(item["addr"], 0) if isinstance(item["addr"], str) else int(item["addr"])
            cur = self.u8(addr)
            if "value" in item:
                v = item["value"]
                cur = int(v, 0) if isinstance(v, str) else int(v)
            if "set_bits" in item:
                v = item["set_bits"]
                cur |= int(v, 0) if isinstance(v, str) else int(v)
            if "clear_bits" in item:
                v = item["clear_bits"]
                cur &= ~(int(v, 0) if isinstance(v, str) else int(v))
            self.w8(addr, cur & 0xFF)

    def read_wram_block(self, start_addr: int, length: int) -> bytes:
        ctx = self._check_open()
        ptr = self.lib.gauntlet_wram_ptr(ctx)
        off = ((start_addr >> 16) & 1) * 0x10000 + (start_addr & 0xFFFF)
        return bytes(C.string_at(C.addressof(ptr.contents) + off, length))

    def read_vram_words(self, word_addr: int, word_count: int) -> list[int]:
        ctx = self._check_open()
        ptr = self.lib.gauntlet_vram_ptr(ctx)
        start = word_addr & 0x7FFF
        return [int(ptr[(start + i) & 0x7FFF]) for i in range(word_count)]

    def read_vram_bytes(self, byte_addr: int, byte_count: int) -> bytes:
        word_start = (byte_addr >> 1) & 0x7FFF
        word_count = (byte_count + 1) // 2
        words = self.read_vram_words(word_start, word_count)
        out = bytearray(word_count * 2)
        for i, w in enumerate(words):
            out[i * 2] = w & 0xFF
            out[i * 2 + 1] = (w >> 8) & 0xFF
        return bytes(out[:byte_count])

    def read_cgram_words(self) -> list[int]:
        ptr = self.lib.gauntlet_cgram_ptr(self._check_open())
        return [int(ptr[i]) for i in range(256)]

    def read_oam_entries(self, *, only_visible: bool = False) -> list[OamEntry]:
        ctx = self._check_open()
        oam_ptr = self.lib.gauntlet_oam_ptr(ctx)
        hoam_ptr = self.lib.gauntlet_high_oam_ptr(ctx)
        oam_words = [int(oam_ptr[i]) for i in range(256)]
        high_oam = bytes(hoam_ptr[i] for i in range(32))
        return decode_oam_entries(oam_words, high_oam, only_visible=only_visible)

    def scene_dump(self) -> dict[str, Any]:
        """Raw buffers of the current paused frame for Scripts/QA/scene_check.py (read only)."""
        ctx = self._check_open()
        vram_ptr = self.lib.gauntlet_vram_ptr(ctx)
        vram = bytes(C.string_at(C.addressof(vram_ptr.contents), 0x10000))
        cgram = bytes(C.string_at(C.addressof(self.lib.gauntlet_cgram_ptr(ctx).contents), 512))
        oam = bytes(C.string_at(C.addressof(self.lib.gauntlet_oam_ptr(ctx).contents), 512))
        high = bytes(C.string_at(C.addressof(self.lib.gauntlet_high_oam_ptr(ctx).contents), 32))
        return {
            "rgba": self.screenshot_rgba(),
            "vram": vram,
            "cgram": cgram,
            "oam": oam + high,
            "wram": self.read_wram_block(0x7E0000, 0x2000),
            "save": self.read_wram_block(0x7EF000, 0x500),
            "ppu": self.ppu_snapshot(),
        }

    def ppu_snapshot(self) -> dict[str, Any]:
        snap = GauntletPpuSnapshot()
        self.lib.gauntlet_get_ppu_snapshot(self._check_open(), C.byref(snap))
        return {
            "inidisp": snap.inidisp,
            "brightness": snap.brightness,
            "forced_blank": bool(snap.forced_blank),
            "mode": snap.mode,
            "bg3_priority": bool(snap.bg3_priority),
            "tm": snap.tm,
            "ts": snap.ts,
            "cgwsel": snap.cgwsel,
            "cgadsub": snap.cgadsub,
            "obj_size": snap.obj_size,
            "obj_tile_adr1": snap.obj_tile_adr1,
            "obj_tile_adr2": snap.obj_tile_adr2,
            "bg_tilemap_adr": list(snap.bg_tilemap_adr),
            "bg_tile_adr": list(snap.bg_tile_adr),
            "bg_hscroll": list(snap.bg_hscroll),
            "bg_vscroll": list(snap.bg_vscroll),
            "fixed_rgb": [snap.fixed_r, snap.fixed_g, snap.fixed_b],
            "range_over": bool(snap.range_over),
            "time_over": bool(snap.time_over),
        }

    def cpu_state(self) -> dict[str, Any]:
        st = GauntletCpuState()
        self.lib.gauntlet_get_cpu_state(self._check_open(), C.byref(st))
        return {
            "pc": ((st.k & 0xFF) << 16) | st.pc,
            "a": st.a,
            "x": st.x,
            "y": st.y,
            "sp": st.sp,
            "db": st.db,
            "fast_mem": bool(st.fast_mem),
            "frames": st.frame_count,
            "cycles": st.cycles,
        }

    def dma_log(self, max_events: int = 128) -> list[dict[str, Any]]:
        buf = (GauntletDmaEvent * max_events)()
        total = C.c_uint32(0)
        n = self.lib.gauntlet_get_dma_log(self._check_open(), buf, max_events, C.byref(total))
        events: list[dict[str, Any]] = []
        for i in range(n):
            e = buf[i]
            events.append({
                "frame": e.frame,
                "vpos": e.vpos,
                "in_vblank": bool(e.in_vblank),
                "channel": e.channel,
                "b_adr": e.b_adr,
                "src_addr24": e.src_addr24,
                "src_sym": self.sym_index.resolve(e.src_addr24),
                "dst_vram_word": e.dst_vram_word,
                "size": e.size,
                "pc24": e.pc24,
                "pc_sym": self.sym_index.resolve(e.pc24),
            })
        return events

    def pc_trail(self, max_pcs: int = 256) -> list[int]:
        buf = (C.c_uint32 * max_pcs)()
        total = C.c_uint32(0)
        n = self.lib.gauntlet_get_pc_trail(self._check_open(), buf, max_pcs, C.byref(total))
        return [int(buf[i]) for i in range(n)]

    def set_buttons(self, buttons: str | list[str] | tuple[str, ...], player: int = 1) -> None:
        mask = parse_buttons_mask(buttons)
        self.lib.gauntlet_set_buttons_mask(self._check_open(), player, mask)

    def step(self, frames: int = 1, buttons: str | list[str] | tuple[str, ...] = "") -> list[GauntletFrameStats]:
        if frames <= 0:
            return []
        ctx = self._check_open()
        if self.tripwires is None and self.frame_observer is None:
            self.set_buttons(buttons)
            arr = (GauntletFrameStats * frames)()
            t0 = time.monotonic()
            self.lib.gauntlet_run_frames(ctx, frames, arr)
            self.wall_seconds += time.monotonic() - t0
            self.frames_run += frames
            if buttons:
                self.set_buttons("")
            return [arr[i] for i in range(frames)]

        if self.tripwires is not None and self.tripwires.tripped:
            return []

        out: list[GauntletFrameStats] = []
        self.set_buttons(buttons)
        try:
            for _ in range(frames):
                st = GauntletFrameStats()
                t0 = time.monotonic()
                self.lib.gauntlet_run_frame(ctx, C.byref(st))
                self.wall_seconds += time.monotonic() - t0
                self.frames_run += 1
                out.append(st)
                if self.frame_observer is not None:
                    self.frame_observer(self, st, buttons)
                if self.tripwires is not None and self.tripwires.check_runtime(self, st) is not None:
                    break
        finally:
            if buttons:
                self.set_buttons("")
        return out

    def tap(self, button: str, hold_frames: int = 4, settle_frames: int = 8) -> list[GauntletFrameStats]:
        out = self.step(2)
        out.extend(self.step(hold_frames, button))
        out.extend(self.step(settle_frames))
        return out

    def screenshot_rgba(self) -> bytes:
        self.lib.gauntlet_get_pixels_rgba(self._check_open(), self._px_buf)
        return bytes(self._px_buf)

    def save_screenshot(self, out_path: Path, *, scale: int = 1) -> Path:
        return save_png(self.screenshot_rgba(), out_path, scale=scale)

    def probe(self, *, with_pixels: bool = False) -> dict[str, Any]:
        ppu = self.ppu_snapshot()
        info: dict[str, Any] = {
            "module": self.u8(WRAM_MODULE),
            "sub": self.u8(WRAM_SUB),
            "bright_q": self.u8(WRAM_BRIGHT),
            "indoors": self.u8(WRAM_INDOORS),
            "area": self.u8(WRAM_AREA),
            "room": self.u16(WRAM_ROOM),
            "x": self.u16(WRAM_LINK_X),
            "y": self.u16(WRAM_LINK_Y),
            "z": self.u16(WRAM_LINK_Z),
            "dir": self.u8(WRAM_LINK_DIR),
            "mask": self.u8(WRAM_MASK),
            "link_gfx": self.u8(WRAM_LINK_GFX),
            "saved_world": self.u8(SRAM_SAVED_WORLD),
            "game_state": self.u8(SRAM_GAME_STATE),
            "follower": self.u8(SRAM_FOLLOWER_ID),
            "overlay": self.u8(WRAM_OVERLAY),
            "cur_bg_gfx": self.u8(WRAM_CUR_BG_GFX),
            "cur_spr_gfx": self.u8(WRAM_CUR_SPR_GFX),
            "cur_pal_override": self.u8(WRAM_CUR_PAL_OVERRIDE),
            "msg_sub": self.u8(WRAM_MSG_SUB),
            "message": self.u16(WRAM_MESSAGE),
            "ppu": ppu,
        }
        if with_pixels:
            rgba = self.screenshot_rgba()
            info["pixels"] = analyze_rgba_frame(rgba)
            info["rgba"] = rgba
        return info

    def _until(self, pred: Callable[[], bool], max_frames: int, step_size: int = 8) -> int:
        spent = 0
        while spent < max_frames:
            if self.tripwires is not None and self.tripwires.tripped:
                return spent
            if pred():
                return spent
            chunk = min(step_size, max_frames - spent)
            self.step(chunk)
            spent += chunk
            if self.tripwires is not None and self.tripwires.tripped:
                return spent
        return spent

    @staticmethod
    def is_settled_playable_state(
        module: int,
        sub: int,
        bright: int,
        *,
        msg_sub: int | None = None,
        quiet_message: bool = False,
    ) -> bool:
        """Return True iff WRAM ($7E0010/$7E0011/$7E0013[, $7E1CD8]) is a settled playable frame."""
        return _settle_oracle.is_settled_playable_state(
            module,
            sub,
            bright,
            msg_sub=msg_sub,
            quiet_message=quiet_message,
            playable_modules=None if PLAYABLE_MODULES is _DEFAULT_PLAYABLE_MODULES else PLAYABLE_MODULES,
        )

    def is_settled_playable(self, *, quiet_message: bool = False) -> bool:
        """Return True iff the runtime is on a settled playable frame."""
        return LakeSnesRuntime.is_settled_playable_state(
            self.u8(WRAM_MODULE),
            self.u8(WRAM_SUB),
            self.u8(WRAM_BRIGHT),
            msg_sub=self.u8(WRAM_MSG_SUB) if quiet_message else None,
            quiet_message=quiet_message,
        )

    def _is_settled_playable(self, *, quiet_message: bool = False) -> bool:
        return self.is_settled_playable(quiet_message=quiet_message)

    def _select_spawn_choice(self, choice: int = 0) -> None:
        self._until(
            lambda: self.u8(WRAM_MODULE) != 0x1B
            or (self.u8(WRAM_MSG_SUB) == 1 and self.u8(WRAM_TEXT_SUB) == 3 and self.u8(WRAM_CHOICE_TIMER) == 0),
            480, 4,
        )
        if self.u8(WRAM_MODULE) != 0x1B:
            return
        if choice:
            for _ in range(3):
                if self.u8(WRAM_CHOICE) == choice or self.u8(WRAM_MODULE) != 0x1B:
                    break
                self.tap("DOWN", 4, 10)
        if self.u8(WRAM_MODULE) == 0x1B:
            self.tap("A", 4, 12)

    def _leave_spawn_select(self) -> None:
        for _ in range(4):
            if self._is_settled_playable():
                return
            if self.u8(WRAM_MODULE) == 0x1B:
                self._select_spawn_choice(0)
            self._until(lambda: self._is_settled_playable() or self.u8(WRAM_MODULE) == 0x1B, 480, 8)

    def boot_to_playable(self, *, slot: int = 1, use_cache: bool = True, seed_sram: bool = True) -> dict[str, Any]:
        """Boot cold from reset through Title -> File Select -> Gameplay ($07/$09/$0B)."""
        if use_cache and self._boot_state is not None:
            self.load_state(self._boot_state)
            return self.probe()

        if seed_sram:
            seed = make_minimal_sram(slot=slot)
            if not self.load_sram(seed):
                raise RuntimeError(
                    f"boot_to_playable rejected seed SRAM for slot {slot} "
                    f"(load_sram returned False, size={len(seed)})"
                )
        self.reset(hard=True)
        self._until(
            lambda: (self.u8(WRAM_MODULE), self.u8(WRAM_SUB)) == (0x00, 0x08)
            or self.u8(WRAM_MODULE) in (0x01, 0x07, 0x09, 0x1B),
            1800, 16,
        )
        if self.u8(WRAM_MODULE) == 0x00:
            self.tap("START", 4, 12)
        self._until(
            lambda: (self.u8(WRAM_MODULE) == 0x01 and self.u8(WRAM_SUB) >= 0x05)
            or self.u8(WRAM_MODULE) in (0x07, 0x09, 0x1B),
            600, 8,
        )
        if self.u8(WRAM_MODULE) == 0x01:
            for _ in range(max(0, slot - 1)):
                self.tap("DOWN", 4, 8)
            self.tap("START", 4, 14)
            # If empty slot opened name entry / confirm, confirm through.
            for _ in range(28):
                mod = self.u8(WRAM_MODULE)
                if mod in PLAYABLE_MODULES or mod == 0x1B:
                    break
                if mod == 0x01:
                    self.tap("START", 4, 10)
                    if self.u8(WRAM_MODULE) == 0x01:
                        self.tap("A", 4, 10)
                elif mod == 0x04:
                    # Name registration screen: submit via START (moves to END -> A or submits)
                    self.tap("START", 4, 8)
                    self.tap("A", 4, 10)
                elif mod in (0x0D, 0x0E) or self.u8(WRAM_MSG_SUB) != 0:
                    self.tap("START" if mod == 0x0D else "A", 4, 10)
                else:
                    self.step(12)
        if self.u8(WRAM_MODULE) == 0x1B:
            self._leave_spawn_select()
        self._until(lambda: self._is_settled_playable() or self.u8(WRAM_MODULE) == 0x0E or self.u8(WRAM_MSG_SUB) != 0, 1200, 8)
        # Dismiss any opening text (Experiment / Arrival / Bed wake-up)
        for _ in range(20):
            if self._is_settled_playable() and self.u8(WRAM_MSG_SUB) == 0:
                break
            mod = self.u8(WRAM_MODULE)
            if mod == 0x0D:
                self.tap("START", 4, 12)
            elif mod == 0x0E or self.u8(WRAM_MSG_SUB) != 0:
                self.tap("A", 4, 10)
            else:
                self.step(12)
        self._until(self._is_settled_playable, 600, 8)
        if not self._is_settled_playable():
            hit = getattr(self.tripwires, "first_hit", None) if self.tripwires is not None else None
            tw_note = f" (tripwire {hit.name} @frame {hit.frame}: {hit.reason})" if hit is not None else ""
            raise RuntimeError(
                f"boot_to_playable failed to settle in gameplay: module=0x{self.u8(WRAM_MODULE):02X} "
                f"sub=0x{self.u8(WRAM_SUB):02X} bright=0x{self.u8(WRAM_BRIGHT):02X}{tw_note}"
            )
        if use_cache:
            self._boot_state = self.save_state()
        return self.probe()

    def load_overworld(self, via_room: int, expected_area: int | None = None, *, max_frames: int = 900) -> dict[str, Any]:
        """Trigger ALTTP Overworld exit load (Module $08) via via_room."""
        if expected_area is not None and 0 <= expected_area < 0x80:
            world = expected_area & 0x40
            self.w8(SRAM_SAVED_WORLD, world)
            self.w8(0x7E0FFF, 1 if world else 0)
        self.w8(WRAM_INDOORS, 0)
        self.w16(WRAM_ROOM, via_room)
        for addr in (0x7E010A, 0x7E04AA, 0x7E009B, WRAM_SUB, 0x7E00B0):
            self.w8(addr, 0)
        self.w8(WRAM_BRIGHT, 0x80)
        self.w8(WRAM_MODULE, 0x08)
        self._until(
            lambda: self.u8(WRAM_MODULE) in (0x09, 0x0B)
            and self.u8(WRAM_SUB) == 0
            and self.u8(WRAM_BRIGHT) == 0x0F
            and (expected_area is None or self.u8(WRAM_AREA) == expected_area),
            max_frames, 4,
        )
        self.step(6)
        return self.probe()

    def enter_entrance(self, entrance: int, expected_room: int | None = None, *, max_frames: int = 900) -> dict[str, Any]:
        """Trigger ALTTP Underworld entrance load (Module $05)."""
        self.w8(0x7E010E, entrance & 0xFF)
        self.w8(0x7E010F, (entrance >> 8) & 0xFF)
        self.w8(0x7E010A, 1)
        self.w8(0x7E04AA, 0)
        self.w8(WRAM_INDOORS, 1)
        self.w8(WRAM_SUB, 0)
        self.w8(0x7E00B0, 0)
        self.w8(WRAM_MODULE, 0x05)
        self._until(
            lambda: self.u8(WRAM_MODULE) == 0x07
            and self.u8(WRAM_SUB) == 0
            and self.u8(WRAM_BRIGHT) == 0x0F
            and (expected_room is None or self.u16(WRAM_ROOM) == expected_room),
            max_frames, 4,
        )
        self.step(8)
        return self.probe()

    def set_link_pos(self, x: int, y: int, direction: int | None = None) -> None:
        self.w16(WRAM_LINK_X, x)
        self.w16(WRAM_LINK_Y, y)
        if direction is not None:
            self.w8(WRAM_LINK_DIR, direction)

    def dismiss_dialogue(self, max_taps: int = 12) -> None:
        for _ in range(max_taps):
            if self.u8(WRAM_MODULE) != 0x0E and self.u8(WRAM_MSG_SUB) == 0:
                break
            self.tap("A", 4, 8)

    def list_active_sprites(self) -> list[dict[str, int]]:
        sprites: list[dict[str, int]] = []
        for idx in range(16):
            st = self.u8(WRAM_SPR_STATE + idx)
            if st == 0:
                continue
            sx = self.u8(WRAM_SPR_X + idx) | (self.u8(WRAM_SPR_XH + idx) << 8)
            sy = self.u8(WRAM_SPR_Y + idx) | (self.u8(WRAM_SPR_YH + idx) << 8)
            sprites.append({
                "slot": idx,
                "state": st,
                "type": self.u8(WRAM_SPR_TYPE + idx),
                "subtype": self.u8(WRAM_SPR_SUBTYPE + idx),
                "x": sx,
                "y": sy,
                "oam_prop": self.u8(WRAM_SPR_OAMPROP + idx),
            })
        return sprites

    def hold_with_stats(self, buttons: str, frames: int) -> dict[str, Any]:
        stats_list = self.step(frames, buttons)
        active_mcs = [s.active_mc for s in stats_list]
        nmi_mcs = [s.nmi_mc for s in stats_list]
        vblank_ends = [s.vblank_end_vpos for s in stats_list]
        lag_frames = [s for s in stats_list if s.lag_frame]
        fb_lines = sum(s.midframe_forced_blank_lines for s in stats_list)
        max_fb = max((s.midframe_forced_blank_lines for s in stats_list), default=0)
        fb_pcs = sorted({
            self.sym_index.resolve(s.forced_blank_pc)
            for s in stats_list
            if s.forced_blank_pc
        })
        max_dma = max((s.nmi_dma_bytes for s in stats_list), default=0)
        mid_dma_total = sum(s.midframe_dma_bytes for s in stats_list)
        active_ppu_dma_bytes = sum(s.active_display_ppu_dma_bytes for s in stats_list)
        active_ppu_dma_count = sum(s.active_display_ppu_dma_count for s in stats_list)
        active_ppu_dma_pcs = sorted({
            self.sym_index.resolve(s.active_display_ppu_dma_pc)
            for s in stats_list
            if s.active_display_ppu_dma_pc
        })
        active_ppu_vpos = [s.active_display_ppu_dma_vpos for s in stats_list if s.active_display_ppu_dma_count]
        return {
            "frames": frames,
            "timing_status": TIMING_STATUS_UNCONFIRMED,
            "lag_frames": len(lag_frames),
            "active_mc_min": min(active_mcs, default=0),
            "active_mc_max": max(active_mcs, default=0),
            "active_mc_avg": round(sum(active_mcs) / len(active_mcs), 1) if active_mcs else 0.0,
            "nmi_mc_max": max(nmi_mcs, default=0),
            "vblank_end_vpos_max": max(vblank_ends, default=0),
            "midframe_forced_blank_lines_total": fb_lines,
            "midframe_forced_blank_lines_max": max_fb,
            "forced_blank_pcs": fb_pcs,
            "nmi_dma_bytes_max": max_dma,
            "midframe_dma_bytes_total": mid_dma_total,
            "active_display_ppu_dma_bytes_total": active_ppu_dma_bytes,
            "active_display_ppu_dma_count": active_ppu_dma_count,
            "active_display_ppu_dma_pcs": active_ppu_dma_pcs,
            "active_display_ppu_dma_vpos_min": min(active_ppu_vpos, default=0),
            "range_over_frames": sum(1 for s in stats_list if s.range_over),
            "time_over_frames": sum(1 for s in stats_list if s.time_over),
            "fast_mem": bool(stats_list[-1].fast_mem) if stats_list else False,
            "last_stats": {
                "inidisp": stats_list[-1].inidisp_end if stats_list else 0,
                "cgadsub": stats_list[-1].cgadsub if stats_list else 0,
                "tm": stats_list[-1].tm if stats_list else 0,
                "ts": stats_list[-1].ts if stats_list else 0,
            },
        }


def run_gauntlet(
    *,
    rom_path: Path | None = None,
    assemble_from: Path | None = None,
    scenario_filter: list[str] | None = None,
    out_dir: Path | None = None,
    stamp_version: bool = False,
    label: str = "run",
    tripwires: bool = False,
) -> dict[str, Any]:
    import scenarios as scenarios_mod  # noqa: E402
    import tripwires as tripwires_mod  # noqa: E402

    if (rom_path is None) == (assemble_from is None):
        raise ValueError("Specify exactly one of rom_path or assemble_from")

    symbols: dict[str, int] = {}
    build_info: dict[str, Any] = {"mode": "rom" if rom_path else "assembled"}

    with tempfile.TemporaryDirectory(prefix="oos-qa-gauntlet-") as tmp_str:
        tmp_dir = Path(tmp_str)
        if assemble_from is not None:
            built = assemble_isolated_rom(
                assemble_from,
                tmp_dir,
                stamp_version=stamp_version,
            )
            rom_bytes = built.rom_bytes
            symbols = built.symbols
            build_info.update({
                "base_rom": str(assemble_from),
                "base_rom_revision": built.base_rom_revision,
                "rom_sha256": built.rom_sha256,
                "build_seconds": built.build_seconds,
            })
        else:
            assert rom_path is not None
            rom_bytes = rom_path.read_bytes()
            sym_cand = rom_path.with_suffix(".sym")
            if sym_cand.is_file():
                symbols = parse_wla_symbols(sym_cand)
            build_info.update({
                "rom_path": str(rom_path),
                "rom_sha256": sha256_bytes(rom_bytes),
                "base_rom_revision": _detect_special_ow_revision(rom_bytes),
            })

        if out_dir is not None:
            out_dir.mkdir(parents=True, exist_ok=True)

        selected = scenarios_mod.select_scenarios(scenario_filter)
        results: list[dict[str, Any]] = []
        all_panels: list[ContactPanel] = []

        t_start = time.monotonic()
        monitor = tripwires_mod.make_monitor(
            tripwires, dump_dir=(out_dir / "tripwire") if out_dir is not None else None
        )
        with LakeSnesRuntime(rom_bytes, symbols=symbols, artifacts_dir=out_dir, tripwires=monitor) as rt:
            for sc_def in selected:
                res = scenarios_mod.execute_scenario(sc_def, rt, out_dir=out_dir, run_label=label)
                results.append(res)
                for p in res.pop("_panels", []):
                    all_panels.append(p)

            fps = round(rt.frames_run / max(rt.wall_seconds, 1e-6), 1)
            perf_summary = {
                "frames_run": rt.frames_run,
                "emulation_seconds": round(rt.wall_seconds, 3),
                "effective_fps": fps,
                "wall_seconds": round(time.monotonic() - t_start, 3),
                "timing_status": TIMING_STATUS_UNCONFIRMED,
            }

        contact_sheets: list[str] = []
        if out_dir is not None and all_panels:
            sheet_all = make_contact_sheet(
                all_panels,
                out_dir / f"contact_sheet_{label}.png",
                cols=3,
                scale=2,
                title=f"OOS LakeSnes QA Gauntlet ({label}) | SHA {build_info['rom_sha256'][:12]} | {perf_summary['effective_fps']} fps",
            )
            if sheet_all is not None:
                contact_sheets.append(str(sheet_all))

        passed = sum(1 for r in results if r["passed"])
        failed = len(results) - passed
        report = {
            "tool": "lakesnes-qa-gauntlet",
            "label": label,
            "timing_status": TIMING_STATUS_UNCONFIRMED,
            "build": build_info,
            "performance": perf_summary,
            "total_scenarios": len(results),
            "passed": passed,
            "failed": failed,
            "contact_sheets": contact_sheets,
            "scenarios": results,
            **tripwires_mod.receipt_summary(monitor),
        }
        if out_dir is not None:
            (out_dir / f"gauntlet_report_{label}.json").write_text(
                json.dumps(report, indent=2) + "\n",
                encoding="utf-8",
            )
            (out_dir / "gauntlet_report.json").write_text(
                json.dumps(report, indent=2) + "\n",
                encoding="utf-8",
            )
        return report


def format_text_report(report: dict[str, Any]) -> str:
    b = report["build"]
    p = report["performance"]
    lines = [
        f"lakesnes-qa-gauntlet ({report['label']}) sha256={b['rom_sha256'][:16]} rev={b.get('base_rom_revision')}",
        f"perf: {p['frames_run']} frames in {p['emulation_seconds']}s ({p['effective_fps']} fps), total {p['wall_seconds']}s [timing={report.get('timing_status', TIMING_STATUS_UNCONFIRMED)}]",
        f"scenarios: {report['passed']}/{report['total_scenarios']} passed, {report['failed']} failed",
        f"tripwires: {report.get('tripwires', 'off')}"
        + (f" HIT {report['hit']['name']} @frame {report['hit']['frame']}: {report['hit']['reason']}"
           if report.get("hit") else "")
        + (f" (vanilla kill-frame OAM writes counted: {report['oam_kill_frame_overrun']['count']})"
           if (report.get("oam_kill_frame_overrun") or {}).get("count") else "")
        + (f" (vanilla absorbable shadow OAM writes counted: {report['oam_absorb_shadow_overrun']['count']})"
           if (report.get("oam_absorb_shadow_overrun") or {}).get("count") else ""),
    ]
    for sc in report["scenarios"]:
        tag = "PASS" if sc["passed"] else "FAIL"
        lines.append(f"[{tag}] {sc['id']}: {sc['summary']}")
        for f in sc.get("findings", []):
            lines.append(f"  - ({f['severity']}) {f['code']}: {f['message']}")
    for sheet in report.get("contact_sheets", []):
        lines.append(f"contact_sheet: {sheet}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Oracle of Secrets LakeSnes Headless QA Gauntlet")
    src_grp = parser.add_mutually_exclusive_group(required=True)
    src_grp.add_argument("--rom", type=Path, help="Existing compiled SFC ROM (read-only)")
    src_grp.add_argument("--assemble-from", type=Path, help="Base ROM to assemble current worktree onto in TemporaryDirectory")
    parser.add_argument("--scenario", default="", help="Comma-separated scenario IDs to run (default: all)")
    parser.add_argument("--out-dir", type=Path, default=None, help="Directory for PNG keyframes, contact sheets, and gauntlet_report.json")
    parser.add_argument("--label", default="baseline", help="Label for output report/contact sheet")
    parser.add_argument("--stamp-version", action="store_true", help="Run version_stamp.py on temporary copy when assembling")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if any scenario fails")
    import tripwires as tripwires_mod  # noqa: E402
    tripwires_mod.add_cli_flag(parser)
    args = parser.parse_args(argv)

    wanted = [s.strip() for s in args.scenario.split(",") if s.strip()] or None
    report = run_gauntlet(
        rom_path=args.rom,
        assemble_from=args.assemble_from,
        scenario_filter=wanted,
        out_dir=args.out_dir,
        stamp_version=args.stamp_version,
        label=args.label,
        tripwires=args.tripwires,
    )
    if args.format == "json":
        sys.stdout.write(json.dumps(report, indent=2) + "\n")
    else:
        sys.stdout.write(format_text_report(report))
    if report.get("hit"):
        return 1
    if args.strict and report["failed"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
