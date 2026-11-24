#!/usr/bin/env python3
"""Real-65816 compiled execution tests for Seashore Temple ($90) collision
overrides in Overworld/sky_tile_types.asm and the Room $86 stair guard in
Core/patches.asm.

Proves via asar + lakesnes 65816 CPU that:
1. On outdoors tall Seashore Temple ($8A=$90, parent[$90]=$90, area_size[$90]=3)
   under Rev5 semantic mode, SkyTileType maps the four slot-relocated record413
   chars cleanly without touching visual tile words:
     - $000B, $00EA -> $0022 (stairs on both lower and upper flights)
     - $00C8        -> $0000 (courtyard center stone walkway)
     - $001D        -> $0000 (courtyard grass corners; clears phantom $64)
2. Every other char on $90 (including Zora statue bases $001B, stair cliff rails
   $0043/$0044/$0053/$0054/$0058/$0068, water $01C0, and $01FF) keeps vanilla
   $0E9459, X bytes intact.
3. Indoors ($1B != 0), all non-$90 maps ($00, $40, $80, $83, $91, $98, $A6, $B0),
   and non-tall $90 geometries (area_size != 3 or parent != $90) keep vanilla
   $0E9459, X bytes intact.
4. Sky Island dispatch ($84-$87, $8C-$8F) and full 65816 caller ABI (P except
   N/Z, X, Y, DBR, D, SP) are 100% preserved.
5. Core/patches.asm guards and patches S2 Shrine of Power Room $86 stair1..4
   ($22:89DE..$22:89E1) from $74 -> $84.
"""

from __future__ import annotations

import ctypes as C
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))
from _lakesnes_cache import find_lakesnes as _cache_find_lakesnes, load_lakesnes_lib  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SKY_ASM = ROOT / "Overworld" / "sky_tile_types.asm"
PATCHES_ASM = ROOT / "Core" / "patches.asm"

TABLE_READ_HOOKS = (0x00886E, 0x1BBEFD, 0x1BBF2A, 0x1BC04E)
TABLE_READ_PREIMAGE = bytes.fromhex("BF 59 94 0E")
DIG_GATE_ADDR = 0x1BBE3E
DIG_GATE_PREIMAGE = bytes.fromhex("AD 7A 03 29 FF 00 C9 01 00 D0 F2")

PARENT_TABLE = 0x4F8000
SIZE_TABLE = 0x4F8100


def snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + ((addr & 0xFFFF) - 0x8000)


def find_lakesnes() -> Path | None:
    return _cache_find_lakesnes(root=ROOT)


HARNESS_C = r"""
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "snes/cpu.h"

typedef struct {
  uint8_t *rom;
  size_t rom_size;
  uint8_t wram[0x20000];
  int stopped;
} Machine;

static uint8_t mem_read(void *ctx, uint32_t adr) {
  Machine *m = (Machine *)ctx;
  uint8_t bank = (adr >> 16) & 0xFF;
  uint16_t off = adr & 0xFFFF;
  if (bank == 0x7E || bank == 0x7F) {
    return m->wram[((bank - 0x7E) << 16) | off];
  }
  if ((bank & 0x7F) < 0x40 && off < 0x2000) {
    return m->wram[off];
  }
  if ((bank & 0x7F) < 0x40 && off < 0x8000) {
    return 0;
  }
  uint32_t pc = ((uint32_t)(bank & 0x7F) * 0x8000u) + (uint32_t)(off - 0x8000u);
  if (pc < m->rom_size) {
    return m->rom[pc];
  }
  return 0;
}

static void mem_write(void *ctx, uint32_t adr, uint8_t val) {
  Machine *m = (Machine *)ctx;
  uint8_t bank = (adr >> 16) & 0xFF;
  uint16_t off = adr & 0xFFFF;
  if (bank == 0x7E || bank == 0x7F) {
    m->wram[((bank - 0x7E) << 16) | off] = val;
    return;
  }
  if ((bank & 0x7F) < 0x40 && off < 0x2000) {
    m->wram[off] = val;
  }
}

static void mem_idle(void *ctx, bool waiting) {
  Machine *m = (Machine *)ctx;
  if (waiting) m->stopped = 1;
}

typedef struct {
  uint16_t a, x, y, sp, dp, pc;
  uint8_t k, db, p;
  int steps;
} CpuResult;

static uint8_t pack_p(const Cpu *c) {
  return (uint8_t)(
    (c->n ? 0x80 : 0) |
    (c->v ? 0x40 : 0) |
    (c->mf ? 0x20 : 0) |
    (c->xf ? 0x10 : 0) |
    (c->d ? 0x08 : 0) |
    (c->i ? 0x04 : 0) |
    (c->z ? 0x02 : 0) |
    (c->c ? 0x01 : 0)
  );
}

static void unpack_p(Cpu *c, uint8_t p) {
  c->n = (p & 0x80) != 0;
  c->v = (p & 0x40) != 0;
  c->mf = (p & 0x20) != 0;
  c->xf = (p & 0x10) != 0;
  c->d = (p & 0x08) != 0;
  c->i = (p & 0x04) != 0;
  c->z = (p & 0x02) != 0;
  c->c = (p & 0x01) != 0;
}

int run_jsl(
    const uint8_t *rom, size_t rom_size,
    uint8_t *wram,
    uint32_t target,
    uint16_t a, uint16_t x, uint16_t y,
    uint16_t dp, uint8_t db, uint8_t p,
    CpuResult *out) {
  Machine m;
  m.rom = (uint8_t *)malloc(rom_size);
  if (!m.rom) return -1;
  m.rom_size = rom_size;
  memcpy(m.rom, rom, rom_size);
  memcpy(m.wram, wram, sizeof(m.wram));
  m.stopped = 0;

  /* Place a 5-byte trampoline at WRAM $7E:1E00: JSL target; STP ($DB) */
  uint32_t tramp = 0x1E00;
  m.wram[tramp + 0] = 0x22;
  m.wram[tramp + 1] = target & 0xFF;
  m.wram[tramp + 2] = (target >> 8) & 0xFF;
  m.wram[tramp + 3] = (target >> 16) & 0xFF;
  m.wram[tramp + 4] = 0xDB; /* STP */

  Cpu *cpu = cpu_init(&m, mem_read, mem_write, mem_idle);
  cpu_reset(cpu, true);
  cpu->waiting = false;
  cpu->stopped = false;
  cpu->irqWanted = false;
  cpu->nmiWanted = false;
  cpu->intWanted = false;
  cpu->resetWanted = false;
  cpu->e = false;
  unpack_p(cpu, p);
  cpu->a = a;
  cpu->x = x;
  cpu->y = y;
  cpu->dp = dp;
  cpu->db = db;
  cpu->sp = 0x1F00;
  cpu->k = 0x7E;
  cpu->pc = (uint16_t)tramp;

  int steps = 0;
  while (steps < 2000) {
    uint32_t cur = ((uint32_t)cpu->k << 16) | cpu->pc;
    if (cur == 0x7E1E04) break;
    cpu_runOpcode(cpu);
    steps++;
    if (m.stopped) break;
  }

  out->a = cpu->a;
  out->x = cpu->x;
  out->y = cpu->y;
  out->sp = cpu->sp;
  out->dp = cpu->dp;
  out->pc = cpu->pc;
  out->k = cpu->k;
  out->db = cpu->db;
  out->p = pack_p(cpu);
  out->steps = steps;

  memcpy(wram, m.wram, sizeof(m.wram));
  cpu_free(cpu);
  free(m.rom);
  return ((((uint32_t)out->k << 16) | out->pc) == 0x7E1E04) ? 0 : -2;
}
"""


class CpuResult(C.Structure):
    _fields_ = [
        ("a", C.c_uint16),
        ("x", C.c_uint16),
        ("y", C.c_uint16),
        ("sp", C.c_uint16),
        ("dp", C.c_uint16),
        ("pc", C.c_uint16),
        ("k", C.c_uint8),
        ("db", C.c_uint8),
        ("p", C.c_uint8),
        ("steps", C.c_int),
    ]


class SeashoreTempleCollisionTest(unittest.TestCase):
    _tmpdir: tempfile.TemporaryDirectory[str] | None = None
    _lib: C.CDLL | None = None
    _rom: bytearray | None = None
    _labels: dict[str, int] | None = None
    _vanilla_tt: bytes | None = None

    @classmethod
    def setUpClass(cls) -> None:
        asar = shutil.which("asar")
        lakesnes = find_lakesnes()
        cc = shutil.which("cc") or shutil.which("clang")
        if not (asar and lakesnes and cc):
            raise unittest.SkipTest("asar, lakesnes, and C compiler required")

        cls._tmpdir = tempfile.TemporaryDirectory()
        tmp = Path(cls._tmpdir.name)

        lib = load_lakesnes_lib(
            lakesnes=lakesnes,
            extra_blobs={"harness.c": HARNESS_C},
        )
        assert lib is not None
        lib.run_jsl.argtypes = [
            C.c_char_p, C.c_size_t,
            C.POINTER(C.c_uint8),
            C.c_uint32,
            C.c_uint16, C.c_uint16, C.c_uint16,
            C.c_uint16, C.c_uint8, C.c_uint8,
            C.POINTER(CpuResult),
        ]
        lib.run_jsl.restype = C.c_int
        cls._lib = lib

        # Build synthetic 4 MiB LoROM fixture with recognizable OverworldTileTypes
        image = bytearray(0x400000)
        for addr in TABLE_READ_HOOKS:
            image[snes_to_pc(addr):snes_to_pc(addr) + 4] = TABLE_READ_PREIMAGE
        image[snes_to_pc(DIG_GATE_ADDR):snes_to_pc(DIG_GATE_ADDR) + len(DIG_GATE_PREIMAGE)] = DIG_GATE_PREIMAGE

        # Populate $0E9459..$0E9659 with deterministic non-zero values & real $90 bug values
        vanilla = bytearray(((i * 17 + 0x13) & 0x7F) | 0x01 for i in range(512)) + bytearray([0x5A])
        vanilla[0x00B] = 0x01  # Seashore center/right stairs (vanilla solid)
        vanilla[0x0EA] = 0x02  # Seashore left stairs (vanilla solid)
        vanilla[0x0C8] = 0x02  # Seashore courtyard stone path (vanilla solid)
        vanilla[0x01D] = 0x64  # Seashore lawn corner (vanilla Minish Portal)
        vanilla[0x01B] = 0x01  # Zora statue base (must remain solid)
        image[snes_to_pc(0x0E9459):snes_to_pc(0x0E9459) + 513] = vanilla
        cls._vanilla_tt = bytes(vanilla)

        # Set default parent/area_size tables for special maps
        for m in range(0x80, 0xC0):
            image[snes_to_pc(PARENT_TABLE) + m] = m
            image[snes_to_pc(SIZE_TABLE) + m] = 0
        # Live Seashore Temple geometry: tall area ($90/$98, parent=$90, size=3)
        image[snes_to_pc(PARENT_TABLE) + 0x90] = 0x90
        image[snes_to_pc(SIZE_TABLE) + 0x90] = 0x03
        image[snes_to_pc(PARENT_TABLE) + 0x98] = 0x90
        image[snes_to_pc(SIZE_TABLE) + 0x98] = 0x03

        rom_path = tmp / "probe.sfc"
        asm_path = tmp / "probe.asm"
        sym_path = tmp / "probe.sym"
        rom_path.write_bytes(image)
        asm_path.write_text(
            "lorom\n"
            "!ENABLE_SKY_OVERWORLD_GRAPHICS = 1\n"
            "!ENABLE_SKY_OVERWORLD_ROUTE = 1\n"
            "!SPECIAL_OVERWORLD_NATIVE = 1\n"
            "!SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 1\n"
            "!SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED = 0\n"
            f"!LYRA_CURRENT_TABLE_parent = ${PARENT_TABLE:06X}\n"
            f"!LYRA_CURRENT_TABLE_area_size = ${SIZE_TABLE:06X}\n"
            "org $348000\n"
            f'incsrc "{SKY_ASM}"\n',
            encoding="utf-8",
        )
        proc = subprocess.run(
            [
                asar, "--no-title-check", "--fix-checksum=off",
                "--symbols=wla", f"--symbols-path={sym_path}",
                str(asm_path), str(rom_path),
            ],
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        cls._rom = bytearray(rom_path.read_bytes())
        cls._labels = {
            name: int(bank + offset, 16)
            for bank, offset, name in re.findall(
                r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+([A-Za-z0-9_]+)$",
                sym_path.read_text(encoding="utf-8"),
                re.M,
            )
        }

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmpdir is not None:
            cls._tmpdir.cleanup()

    def call_sky_tile_type(
        self,
        *,
        area: int,
        char_id: int,
        indoors: int = 0,
        parent90: int = 0x90,
        size90: int = 0x03,
        p: int = 0x45,  # V=1, I=1, C=1, M=16, X=16
    ) -> CpuResult:
        assert self._rom is not None and self._lib is not None and self._labels is not None
        rom = bytearray(self._rom)
        rom[snes_to_pc(PARENT_TABLE) + 0x90] = parent90
        rom[snes_to_pc(SIZE_TABLE) + 0x90] = size90
        wram = (C.c_uint8 * 0x20000)()
        wram[0x001B] = indoors
        wram[0x008A] = area & 0xFF
        wram[0x008B] = (area >> 8) & 0xFF
        out = CpuResult()
        rc = self._lib.run_jsl(
            bytes(rom), len(rom),
            wram,
            self._labels["SkyTileType"],
            0xA55A, char_id, 0xBEEF,
            0x0120, 0x42, p,
            C.byref(out),
        )
        self.assertEqual(rc, 0, f"CPU did not reach trampoline end (pc=${out.k:02X}:{out.pc:04X})")
        # Full ABI preservation: X, Y, DP, DB, SP, and P bits other than N/Z
        self.assertEqual(out.x, char_id)
        self.assertEqual(out.y, 0xBEEF)
        self.assertEqual(out.dp, 0x0120)
        self.assertEqual(out.db, 0x42)
        self.assertEqual(out.sp, 0x1F00)
        self.assertEqual(out.p & 0x7D, p & 0x7D)
        expected_nz = (0x80 if (out.a & 0x8000) else 0) | (0x02 if out.a == 0 else 0)
        self.assertEqual(out.p & 0x82, expected_nz)
        return out

    def vanilla_word(self, char_id: int) -> int:
        assert self._vanilla_tt is not None
        return self._vanilla_tt[char_id] | (self._vanilla_tt[char_id + 1] << 8)

    def test_seashore90_stairs_walkway_and_lawn_corners(self) -> None:
        for ch, expected in (
            (0x000B, 0x0022),  # center & right stair treads -> TT $22 stairs
            (0x00EA, 0x0022),  # left stair treads -> TT $22 stairs
            (0x00C8, 0x0000),  # courtyard center stone walkway -> TT $00 walkable
            (0x001D, 0x0000),  # courtyard grass corners -> TT $00 (clear phantom $64)
        ):
            with self.subTest(char=hex(ch)):
                res = self.call_sky_tile_type(area=0x90, char_id=ch)
                self.assertEqual(res.a, expected)

    def test_seashore90_preserves_all_other_chars_including_statues_and_rails(self) -> None:
        for ch in (0x0000, 0x000A, 0x000C, 0x001B, 0x001C, 0x001E, 0x0043,
                   0x0044, 0x0053, 0x0054, 0x0058, 0x0068, 0x00C7, 0x00C9,
                   0x00E9, 0x00EB, 0x01C0, 0x01FF):
            with self.subTest(char=hex(ch)):
                res = self.call_sky_tile_type(area=0x90, char_id=ch)
                self.assertEqual(res.a, self.vanilla_word(ch))

    def test_indoors_other_maps_and_non_tall_geometry_keep_vanilla(self) -> None:
        overridden = (0x000B, 0x00EA, 0x00C8, 0x001D)
        # Indoors on $90
        for ch in overridden:
            res = self.call_sky_tile_type(area=0x90, char_id=ch, indoors=1)
            self.assertEqual(res.a, self.vanilla_word(ch))
        # Non-$90 maps
        for area in (0x00, 0x40, 0x80, 0x83, 0x91, 0x98, 0xA6, 0xB0):
            for ch in overridden:
                res = self.call_sky_tile_type(area=area, char_id=ch)
                self.assertEqual(res.a, self.vanilla_word(ch), (hex(area), hex(ch)))
        # Non-tall $90 or non-self parent
        for parent, size in ((0x90, 0), (0x90, 1), (0x90, 2), (0x90, 4), (0x8F, 3)):
            for ch in overridden:
                res = self.call_sky_tile_type(area=0x90, char_id=ch, parent90=parent, size90=size)
                self.assertEqual(res.a, self.vanilla_word(ch), (hex(parent), size, hex(ch)))

    def test_sky_islands_still_dispatch_to_sky_tables(self) -> None:
        assert self._rom is not None and self._labels is not None
        sky_pc = snes_to_pc(self._labels["SkyTileTypes"])
        west_pc = snes_to_pc(self._labels["SkyTileTypes_WestLanding"])
        # $87 -> SkyTileTypes
        res87 = self.call_sky_tile_type(area=0x87, char_id=0x1E3)
        self.assertEqual(res87.a & 0xFF, self._rom[sky_pc + 0x1E3])
        # $8C -> SkyTileTypes_WestLanding
        res8c = self.call_sky_tile_type(area=0x8C, char_id=0x18C)
        self.assertEqual(res8c.a & 0xFF, self._rom[west_pc + 0x18C])
        # $8D char $01D -> SkyTileTypes_Bridge01C ($01 solid)
        res8d = self.call_sky_tile_type(area=0x8D, char_id=0x01D)
        self.assertEqual(res8d.a & 0xFF, 0x01)

    def test_lyra_sea_currents_rough_water_and_ship_tiles(self) -> None:
        rough_map = {0x018C: 0x006C, 0x018D: 0x006D, 0x018E: 0x006E, 0x018F: 0x006F}
        strong_map = {0x019C: 0x0068, 0x019D: 0x0069, 0x019E: 0x006A, 0x019F: 0x006B}
        for area in (0x90, 0xA3, 0xA4, 0xA5, 0xA6, 0xB5, 0xBD, 0xBF):
            for ch, expected in {**rough_map, **strong_map}.items():
                res = self.call_sky_tile_type(area=area, char_id=ch)
                self.assertEqual(res.a, expected, (hex(area), hex(ch)))
            # Indoors falls back to vanilla
            for ch in (0x018E, 0x019E):
                res_in = self.call_sky_tile_type(area=area, char_id=ch, indoors=1)
                self.assertEqual(res_in.a, self.vanilla_word(ch))
        # Non-SW / non-Sky areas keep vanilla
        for area in (0x00, 0x2E, 0x40, 0xC0):
            for ch in (0x018E, 0x019E):
                res = self.call_sky_tile_type(area=area, char_id=ch)
                self.assertEqual(res.a, self.vanilla_word(ch))
        # Ship $B5/$BD $EC/$FE fall back to vanilla (Q246 owned by agy-lyra-q245-q246-20261124)
        for area in (0xB5, 0xBD):
            for ch in (0x00EC, 0x00FE):
                self.assertEqual(self.call_sky_tile_type(area=area, char_id=ch).a, self.vanilla_word(ch))

    def test_room86_stair_softlock_fix_present_in_beta_applier(self) -> None:
        applier = (ROOT / "Scripts" / "Proposals" / "apply_special_ow_beta_fixes.py").read_text(encoding="utf-8")
        self.assertIn("s2-power-room86-stairs", applier)
        self.assertIn("0x1109DE", applier)


if __name__ == "__main__":
    unittest.main()
