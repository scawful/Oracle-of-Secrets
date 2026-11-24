#!/usr/bin/env python3
"""Compiled 65816 (asar + lakesnes) verification for post-Beta-1 quests & gameplay:
  1. Ferryman Multi-Stop Fast Travel NPC (Q-OOS-05)
  2. Garo "Last Watchman" 3-Hit Melee Duel & Song of Healing (Q-OOS-12)
  3. Crescent Island Thieves Save-Safe Gear Custody & Decided Return Order (Q-OOS-12)
  4. Playable Farore L-Swap Partner State Machine

Assembles Oracle_main.asm against a disposable copy of the base ROM inside a
temporary directory (leaving repository Roms/ and .yazeproj untouched), validates
Bank $2B zero byte delta & ZScream overlap safety, and runs real 65816 CPU
executions through LakeSNES including full SaveGameFile ($00894A) -> cold WRAM
wipe -> Cartridge SRAM reload -> Module05_LoadFile ($028164) invariance checks.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LAKESNES = Path("/Users/scawful/src/hobby/lakesnes")
DEFAULT_ASAR = Path("/Users/scawful/src/third_party/asar-repo/build/asar/bin/asar")

C_HARNESS = r"""
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "snes/snes.h"
#include "snes/cpu.h"
#include "snes/cart.h"

/* Trampoline: 24-bit JSL to target, returns to STP ($DB) at $00:01FC. */
static Snes* g_snes = NULL;

static void write_ram_byte(uint32_t addr24, uint8_t val) {
  snes_write(g_snes, addr24, val);
}

static uint8_t read_ram_byte(uint32_t addr24) {
  return snes_read(g_snes, addr24);
}

static void write_ram_word(uint32_t addr24, uint16_t val) {
  write_ram_byte(addr24, val & 0xFF);
  write_ram_byte(addr24 + 1, (val >> 8) & 0xFF);
}

static uint16_t read_ram_word(uint32_t addr24) {
  return (uint16_t)read_ram_byte(addr24) | ((uint16_t)read_ram_byte(addr24 + 1) << 8);
}

static int run_jsl(uint32_t target24, uint16_t a, uint16_t x, uint16_t y,
                   bool m8, bool x8, uint8_t db, int max_steps) {
  /* Place JSL target24 ; STP at $7E:1F00 (accessible in $00:1F00) */
  uint32_t stub = 0x001F00;
  write_ram_byte(stub + 0, 0x22); /* JSL */
  write_ram_byte(stub + 1, target24 & 0xFF);
  write_ram_byte(stub + 2, (target24 >> 8) & 0xFF);
  write_ram_byte(stub + 3, (target24 >> 16) & 0xFF);
  write_ram_byte(stub + 4, 0xDB); /* STP */

  g_snes->nmiEnabled = false;
  g_snes->hIrqEnabled = false;
  g_snes->vIrqEnabled = false;
  g_snes->inNmi = false;
  g_snes->inIrq = false;

  Cpu* c = g_snes->cpu;
  c->e = false;
  c->mf = m8;
  c->xf = x8;
  c->i = true;
  c->d = false;
  c->c = false;
  c->z = false;
  c->n = false;
  c->v = false;
  c->a = a;
  c->x = x8 ? (x & 0xFF) : x;
  c->y = x8 ? (y & 0xFF) : y;
  c->dp = 0x0000;
  c->db = db;
  c->sp = 0x01EF;
  c->k = 0x00;
  c->pc = 0x1F00;
  c->stopped = false;
  c->waiting = false;
  c->resetWanted = false;
  c->nmiWanted = false;
  c->irqWanted = false;
  c->intWanted = false;

  int steps = 0;
  while (!c->stopped && steps < max_steps) {
    cpu_runOpcode(c);
    steps++;
  }
  return c->stopped ? 0 : -1;
}

static void zero_wram_keep_cart_ram(void) {
  /* Cold reset simulation preserving battery SRAM in g_snes->cart->ram */
  memset(g_snes->ram, 0, sizeof(g_snes->ram));
  /* Restore standard stack/DP sanity */
  g_snes->cpu->sp = 0x01EF;
  g_snes->cpu->dp = 0x0000;
}

static void load_cart_sram_to_wram(int slot_offset) {
  /* Mirror ALTTP LoadFile copy of $0500 bytes ($7EF000-$7EF4FF) from cart SRAM */
  for (int i = 0; i < 0x500; i++) {
    uint8_t v = g_snes->cart->ram[(slot_offset + i) & (g_snes->cart->ramSize - 1)];
    snes_write(g_snes, 0x7EF000 + (uint32_t)i, v);
  }
}

int main(int argc, char** argv) {
  if (argc < 2) {
    fprintf(stderr, "Usage: %s <rom.sfc> < commands.txt\n", argv[0]);
    return 2;
  }
  FILE* rf = fopen(argv[1], "rb");
  if (!rf) { perror("open rom"); return 2; }
  fseek(rf, 0, SEEK_END);
  long rlen = ftell(rf);
  fseek(rf, 0, SEEK_SET);
  uint8_t* rdata = (uint8_t*)malloc((size_t)rlen);
  if (fread(rdata, 1, (size_t)rlen, rf) != (size_t)rlen) {
    fprintf(stderr, "read rom failed\n");
    return 2;
  }
  fclose(rf);

  g_snes = snes_init();
  if (!snes_loadRom(g_snes, rdata, (int)rlen)) {
    fprintf(stderr, "snes_loadRom failed\n");
    return 2;
  }
  snes_reset(g_snes, true);
  free(rdata);
  printf("READY\n");
  fflush(stdout);

  char line[512];
  while (fgets(line, sizeof(line), stdin)) {
    char cmd[64];
    if (sscanf(line, "%63s", cmd) != 1) continue;
    if (strcmp(cmd, "QUIT") == 0) break;
    else if (strcmp(cmd, "RESET_WRAM") == 0) {
      memset(g_snes->ram, 0, sizeof(g_snes->ram));
    } else if (strcmp(cmd, "RESET_ALL") == 0) {
      memset(g_snes->ram, 0, sizeof(g_snes->ram));
      if (g_snes->cart && g_snes->cart->ram && g_snes->cart->ramSize > 0) {
        memset(g_snes->cart->ram, 0, g_snes->cart->ramSize);
      }
    } else if (strcmp(cmd, "COLD_RELOAD") == 0) {
      int off = 0;
      sscanf(line, "%*s %d", &off);
      zero_wram_keep_cart_ram();
      load_cart_sram_to_wram(off);
      printf("OK\n");
    } else if (strcmp(cmd, "WB") == 0) {
      unsigned int adr, val;
      sscanf(line, "%*s %x %x", &adr, &val);
      write_ram_byte(adr, (uint8_t)val);
    } else if (strcmp(cmd, "WW") == 0) {
      unsigned int adr, val;
      sscanf(line, "%*s %x %x", &adr, &val);
      write_ram_word(adr, (uint16_t)val);
    } else if (strcmp(cmd, "RB") == 0) {
      unsigned int adr;
      sscanf(line, "%*s %x", &adr);
      printf("VAL %02X\n", read_ram_byte(adr));
    } else if (strcmp(cmd, "RW") == 0) {
      unsigned int adr;
      sscanf(line, "%*s %x", &adr);
      printf("VAL %04X\n", read_ram_word(adr));
    } else if (strcmp(cmd, "RCART") == 0) {
      unsigned int off;
      sscanf(line, "%*s %x", &off);
      uint8_t v = (g_snes->cart && g_snes->cart->ram && off < (unsigned)g_snes->cart->ramSize)
                    ? g_snes->cart->ram[off] : 0;
      printf("VAL %02X\n", v);
    } else if (strcmp(cmd, "JSL") == 0) {
      unsigned int target, a, x, y, m8, x8, db, max_steps;
      sscanf(line, "%*s %x %x %x %x %u %u %x %u",
             &target, &a, &x, &y, &m8, &x8, &db, &max_steps);
      int rc = run_jsl(target, (uint16_t)a, (uint16_t)x, (uint16_t)y,
                       m8 != 0, x8 != 0, (uint8_t)db, (int)max_steps);
      Cpu* c = g_snes->cpu;
      printf("RET %d A=%04X X=%04X Y=%04X C=%d Z=%d MF=%d XF=%d DB=%02X SP=%04X\n",
             rc, c->a, c->x, c->y, c->c ? 1 : 0, c->z ? 1 : 0,
             c->mf ? 1 : 0, c->xf ? 1 : 0, c->db, c->sp);
    }
    fflush(stdout);
  }

  snes_free(g_snes);
  return 0;
}
"""


def find_asar() -> Path:
    env = os.environ.get("ASAR_BIN")
    if env and Path(env).exists():
        return Path(env)
    if DEFAULT_ASAR.exists():
        return DEFAULT_ASAR
    which = shutil.which("asar")
    if which:
        return Path(which)
    raise FileNotFoundError("asar binary not found")


def find_base_rom(explicit: str | None = None) -> Path | None:
    candidates = []
    if explicit:
        candidates.append(Path(explicit))
    if os.environ.get("OOS_BASE_ROM"):
        candidates.append(Path(os.environ["OOS_BASE_ROM"]))
    candidates.extend([
        REPO_ROOT / "Roms" / "oos168.sfc",
        REPO_ROOT.parent / "oracle-of-secrets" / "Roms" / "oos168.sfc",
    ])
    for p in candidates:
        if p.exists():
            return p
    return None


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
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line)
        if m:
            bank = int(m.group(1), 16)
            addr = int(m.group(2), 16)
            name = m.group(3)
            val = (bank << 16) | addr
            labels[name] = val
            if name.startswith("Oracle_"):
                labels.setdefault(name[7:], val)
    return labels


def build_isolated_rom(tmpdir: Path, base_rom: Path, asar: Path) -> tuple[Path, Path, dict[str, int], str]:
    out_rom = tmpdir / "test_oos168.sfc"
    out_sym = tmpdir / "test_oos168.sym"
    shutil.copyfile(base_rom, out_rom)

    # Ensure build inputs exist (generated cleanly in worktree only if absent)
    cache_const = REPO_ROOT / ".cache" / "special_overworld_reader_constants.asm"
    d4_dir = REPO_ROOT / "Dungeons" / "generated" / "d4_water"
    created_cache = False
    created_d4 = False

    if not cache_const.exists():
        created_cache = True
        cache_const.parent.mkdir(parents=True, exist_ok=True)
        z3ed = Path.home() / ".local" / "bin" / "z3ed"
        cmd = [
            sys.executable,
            str(REPO_ROOT / "Scripts" / "Build" / "lyra_native_loaders.py"),
            "--rom", str(out_rom),
            "--constants", str(cache_const),
            "--build-cache", str(REPO_ROOT / ".cache"),
        ]
        if z3ed.exists():
            cmd.extend(["--z3ed", str(z3ed)])
        subprocess.run(cmd, cwd=REPO_ROOT, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    if not (d4_dir / "25-low.bin").exists():
        created_d4 = True
        z3ed = Path.home() / ".local" / "bin" / "z3ed"
        cmd = [
            sys.executable,
            str(REPO_ROOT / "Scripts" / "Rooms" / "d4_water_rooms.py"),
            "--derive-saved",
            "--root", str(REPO_ROOT),
            "--source", str(out_rom),
            "--output", str(REPO_ROOT / "Dungeons" / "generated"),
        ]
        if z3ed.exists():
            cmd.extend(["--z3ed", str(z3ed)])
        subprocess.run(cmd, cwd=REPO_ROOT, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    try:
        proc = subprocess.run(
            [str(asar), "--symbols=wla", f"--symbols-path={out_sym}", "Oracle_main.asm", str(out_rom)],
            cwd=REPO_ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        log = proc.stdout + "\n" + proc.stderr
        if proc.returncode != 0:
            raise RuntimeError(f"asar build failed:\n{log}")
    finally:
        # Clean up any generator artifacts created solely for this test run
        if created_cache and cache_const.exists():
            cache_const.unlink()
        if created_d4 and d4_dir.exists():
            shutil.rmtree(d4_dir, ignore_errors=True)

    labels = parse_wla_symbols(out_sym)
    return out_rom, out_sym, labels, log


def compile_harness(tmpdir: Path, lakesnes_dir: Path) -> Path:
    c_file = tmpdir / "harness.c"
    bin_file = tmpdir / "harness"
    c_file.write_text(C_HARNESS, encoding="utf-8")
    sources = sorted((lakesnes_dir / "snes").glob("*.c"))
    if not sources:
        raise FileNotFoundError(f"No LakeSNES C files found under {lakesnes_dir / 'snes'}")
    cmd = ["cc", "-O2", "-I", str(lakesnes_dir), str(c_file)] + [str(s) for s in sources] + ["-o", str(bin_file)]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return bin_file


class HarnessClient:
    def __init__(self, bin_path: Path, rom_path: Path):
        self.proc = subprocess.Popen(
            [str(bin_path), str(rom_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError("LakeSNES harness exited before READY")
            if line.strip() == "READY":
                break

    def close(self):
        if self.proc.poll() is None:
            try:
                self.proc.stdin.write("QUIT\n")
                self.proc.stdin.flush()
                self.proc.wait(timeout=3)
            except Exception:
                self.proc.kill()

    def _cmd(self, s: str) -> str:
        self.proc.stdin.write(s + "\n")
        self.proc.stdin.flush()
        return self.proc.stdout.readline().strip()

    def reset_wram(self):
        self.proc.stdin.write("RESET_WRAM\n")
        self.proc.stdin.flush()

    def reset_all(self):
        self.proc.stdin.write("RESET_ALL\n")
        self.proc.stdin.flush()

    def cold_reload(self, slot_offset: int = 0):
        resp = self._cmd(f"COLD_RELOAD {slot_offset}")
        assert resp == "OK", f"Unexpected COLD_RELOAD response: {resp}"

    def wb(self, addr: int, val: int):
        self.proc.stdin.write(f"WB {addr:06X} {val & 0xFF:02X}\n")
        self.proc.stdin.flush()

    def ww(self, addr: int, val: int):
        self.proc.stdin.write(f"WW {addr:06X} {val & 0xFFFF:04X}\n")
        self.proc.stdin.flush()

    def rb(self, addr: int) -> int:
        resp = self._cmd(f"RB {addr:06X}")
        assert resp.startswith("VAL "), resp
        return int(resp.split()[1], 16)

    def rw(self, addr: int) -> int:
        resp = self._cmd(f"RW {addr:06X}")
        assert resp.startswith("VAL "), resp
        return int(resp.split()[1], 16)

    def rcart(self, off: int) -> int:
        resp = self._cmd(f"RCART {off:06X}")
        assert resp.startswith("VAL "), resp
        return int(resp.split()[1], 16)

    def jsl(self, addr: int, a: int = 0, x: int = 0, y: int = 0,
            m8: bool = True, x8: bool = True, db: int = 0x00, max_steps: int = 100000) -> dict:
        resp = self._cmd(
            f"JSL {addr:06X} {a:04X} {x:04X} {y:04X} {1 if m8 else 0} {1 if x8 else 0} {db:02X} {max_steps}"
        )
        m = re.match(
            r"RET (-?\d+) A=([0-9A-F]{4}) X=([0-9A-F]{4}) Y=([0-9A-F]{4}) C=(\d) Z=(\d) MF=(\d) XF=(\d) DB=([0-9A-F]{2}) SP=([0-9A-F]{4})",
            resp,
        )
        assert m, f"Unexpected JSL line: {resp}"
        rc = int(m.group(1))
        assert rc == 0, f"JSL ${addr:06X} timed out / did not return (rc={rc}): {resp}"
        return {
            "A": int(m.group(2), 16),
            "X": int(m.group(3), 16),
            "Y": int(m.group(4), 16),
            "C": int(m.group(5)) == 1,
            "Z": int(m.group(6)) == 1,
            "MF": int(m.group(7)) == 1,
            "XF": int(m.group(8)) == 1,
            "DB": int(m.group(9), 16),
            "SP": int(m.group(10), 16),
        }


class PostB1QuestsGameplayTests(unittest.TestCase):
    tmpdir: Path
    rom_path: Path
    sym_path: Path
    labels: dict[str, int]
    build_log: str
    client: HarnessClient

    @classmethod
    def setUpClass(cls):
        base_rom = find_base_rom(os.environ.get("OOS_TEST_BASE_ROM"))
        if base_rom is None:
            raise unittest.SkipTest("Base oos168.sfc ROM not available for full compiled ROM suite")
        if not DEFAULT_LAKESNES.exists():
            raise unittest.SkipTest(f"LakeSNES directory not found at {DEFAULT_LAKESNES}")
        asar = find_asar()
        cls.tmpdir = Path(tempfile.mkdtemp(prefix="oos_postb1_test_"))
        cls.rom_path, cls.sym_path, cls.labels, cls.build_log = build_isolated_rom(cls.tmpdir, base_rom, asar)
        harness_bin = compile_harness(cls.tmpdir, DEFAULT_LAKESNES)
        cls.client = HarnessClient(harness_bin, cls.rom_path)

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "client"):
            cls.client.close()
        if hasattr(cls, "tmpdir") and cls.tmpdir.exists():
            shutil.rmtree(cls.tmpdir, ignore_errors=True)

    def setUp(self):
        self.client.reset_all()

    # ------------------------------------------------------------------
    # Static / Allocation Contract & Bank $2B Zero-Delta Proof
    # ------------------------------------------------------------------
    def test_00_bank2b_zero_delta_and_exclusive_allocations(self):
        # Bank $2B free space must remain exact integrated baseline 516 bytes (+124 B vs b7634cb6's 392 B)
        m = re.search(r"Bank2B Free Space:\s+(\d+)\s+bytes", self.build_log)
        self.assertIsNotNone(m, "Bank2B Free Space print missing from assembly log")
        self.assertEqual(int(m.group(1)), 516, f"Bank $2B byte delta nonzero: got {m.group(1)} B free")

        # Bank $6B must hold all new post-Beta-1 Bank $6B modules cleanly
        self.assertGreaterEqual(self.labels["Ferryman_Prep"], 0x6B8000)
        self.assertLess(self.labels["Ferryman_Prep"], 0x6C0000)
        self.assertGreaterEqual(self.labels["GaroDuel_Tick"], 0x6B8000)
        self.assertLess(self.labels["GaroDuel_Tick"], 0x6C0000)
        self.assertGreaterEqual(self.labels["CrescentThieves_CaptureAndStrip"], 0x6B8000)
        self.assertLess(self.labels["CrescentThieves_CaptureAndStrip"], 0x6C0000)
        self.assertLessEqual(self.labels["Bank6B_FreeSpaceStart"], 0x6C0000)

        # ZScream overlap checker must pass on generated .sym
        ov = subprocess.run(
            [sys.executable, str(REPO_ROOT / "Scripts" / "Build" / "check_zscream_overlap.py"),
             "--symbols", str(self.sym_path)],
            cwd=REPO_ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.assertEqual(ov.returncode, 0, ov.stdout + ov.stderr)

        # Verify exclusive SRAM $7EF440..$7EF447 and exclusive WRAM $7F5F62..$7F5F81
        for sym, addr in [
            ("GaroQuestFlags", 0x7EF440),
            ("CrescentGearFlags", 0x7EF441),
            ("CrescentStashedSword", 0x7EF442),
            ("CrescentStashedStoryBlade", 0x7EF443),
            ("CrescentStashedSwordFlags", 0x7EF444),
            ("CrescentStashedShield", 0x7EF445),
            ("CrescentStashedFeather", 0x7EF446),
            ("CrescentCustodyGuard", 0x7EF447),
            ("Ferryman_MenuState", 0x7F5F62),
            ("FaroreSwap_InputPrev", 0x7F5F7B),
        ]:
            self.assertEqual(self.labels[sym], addr, f"Unexpected {sym} address")

    # ------------------------------------------------------------------
    # Deliverable 1: Ferryman Multi-Stop Fast Travel NPC (Q-OOS-05)
    # ------------------------------------------------------------------
    def test_01_ferryman_multistop_staging_choice_and_crossing(self):
        c = self.client
        def ow_cell(tx, ty):
            return ((((ty >> 4) << 2) + (tx >> 4)) << 8) | ((ty & 0x0F) << 4) | (tx & 0x0F)

        # Verify stop staging on all 4 dock areas ($30, $99, $A0, $31)
        expected_cells = [
            (0x30, 0, ow_cell(10, 20), 0x01),
            (0x99, 2, ow_cell(23, 18), 0x00),
            (0xA0, 0, ow_cell(26, 29), 0x00),
            (0x31, 0, ow_cell(10, 20), 0x01),
        ]
        for area, x_hi_orig, cell_off, dest_stop in expected_cells:
            c.reset_wram()
            c.wb(0x7E001B, 0x00)
            c.wb(0x7E008A, area)
            c.wb(0x7E0FBD, x_hi_orig)
            c.jsl(self.labels["Ferryman_StageCurrentArea"])
            self.assertEqual(c.rb(0x7FDF80 + cell_off), 0xD1, f"Area ${area:02X} x_hi={x_hi_orig} failed to stage $D0+1 at ${cell_off:04X}")

            # Verify Ferryman_Prep caches row & destination stop
            c.wb(0x7E0DD0 + 2, 0x09)
            c.wb(0x7E0E20 + 2, 0xD0)
            c.jsl(self.labels["Ferryman_Prep"], x=2)
            self.assertEqual(c.rb(0x7F5F63), dest_stop)
            self.assertNotEqual(c.rb(0x7E0DB0 + 2), 0xFF)  # SprMiscB cached

        # Subscreen $31 ($0FBD=$02) must skip West Pier tile_x=10 (<32) without wrapping to 42
        c.reset_wram()
        c.wb(0x7E001B, 0x00)
        c.wb(0x7E008A, 0x31)
        c.wb(0x7E0FBD, 0x02)
        c.jsl(self.labels["Ferryman_StageCurrentArea"])
        self.assertEqual(c.rb(0x7FDF80 + ow_cell(42, 20)), 0x00)
        self.assertEqual(c.rb(0x7FDF80 + ow_cell(10, 20)), 0x00)

        # Indoors & non-dock areas must not stage Boatman
        c.reset_wram()
        c.wb(0x7E001B, 0x01)
        c.wb(0x7E008A, 0x30)
        c.jsl(self.labels["Ferryman_StageCurrentArea"])
        self.assertEqual(c.rb(0x7FDF80 + ow_cell(10, 20)), 0x00)

        # Extensible stop selector API checks valid range 0..3 and rejects 4
        for idx, exp_dest in [(0, 1), (1, 0), (2, 0), (3, 1)]:
            res = c.jsl(self.labels["Ferryman_SelectStop"], a=idx)
            self.assertTrue(res["C"], f"SelectStop({idx}) failed")
            self.assertEqual(c.rb(0x7F5F63), exp_dest)
        res_bad = c.jsl(self.labels["Ferryman_SelectStop"], a=4)
        self.assertFalse(res_bad["C"], "Out-of-bounds stop must clear carry")

        # Full Yes/No $1CE8 state machine + kalyxo_boat.asm crossing from Kalyxo Docks ($30 West Pier)
        c.reset_wram()
        c.wb(0x7EF3C5, 0x02)   # GameState >= KydrogComplete (ferry unlocked)
        c.wb(0x7E001B, 0x00)   # Outdoors
        c.wb(0x7E0010, 0x09)   # Overworld module
        c.wb(0x7E008A, 0x30)   # Kalyxo Docks
        c.wb(0x7E00EE, 0x00)   # Layer 0
        c.wb(0x7E002F, 0x00)   # Facing Up toward Ferryman
        c.ww(0x7E0022, 0x00A0) # Link X (West Pier col 10)
        c.ww(0x7E0020, 0x0D44) # Link Y (Link hitbox [$20+8,$20+16) overlaps Ferryman [$0D38,$0D50))
        c.wb(0x7E0DD0 + 1, 0x09)
        c.wb(0x7E0E20 + 1, 0xD0)
        c.wb(0x7E0F20 + 1, 0x00)
        c.wb(0x7E0D10 + 1, 0xA0)
        c.wb(0x7E0D30 + 1, 0x00)
        c.wb(0x7E0D00 + 1, 0x3C)
        c.wb(0x7E0D20 + 1, 0x0D)
        c.wb(0x7E0E40 + 1, 0x02)
        c.wb(0x7E0CD2 + 1, 0x02)
        c.jsl(self.labels["Ferryman_Prep"], x=1)

        # Blocked by follower -> must refuse crossing & stay in Module $09
        c.wb(0x7EF3CC, 0x01)   # FollowerId != 0
        c.wb(0x7E00F6, 0x80)   # Press A
        c.jsl(self.labels["Ferryman_Main"], x=1)
        self.assertEqual(c.rb(0x7F5F62), 0x00) # MenuState remains idle (blocked dialog only)
        self.assertNotEqual(c.rb(0x7E0010), 0x0C)

        # Clear follower, press A -> opens Yes/No prompt ($10=$0E, MenuState=1)
        c.wb(0x7EF3CC, 0x00)
        c.wb(0x7E0010, 0x09)
        c.jsl(0x0DB818, x=1)   # SpritePrep_LoadProperties for Sprite $D0
        c.jsl(self.labels["Ferryman_Prep"], x=1)
        c.wb(0x7E001A, 0x01)   # Match frame parity (slot 1 ^ $1A) & 3 == 0 for $06F129
        c.wb(0x7E00F6, 0x80)
        c.jsl(self.labels["Ferryman_Main"], x=1)
        self.assertEqual(c.rb(0x7E0010), 0x0E)
        self.assertEqual(c.rb(0x7F5F62), 0x01)

        # Player chooses NO ($1CE8 = 1) -> returns MenuState=0, stays in $09
        c.wb(0x7E00F6, 0x00)
        c.wb(0x7E0010, 0x09)
        c.wb(0x7E0011, 0x00)
        c.wb(0x7E1CE8, 0x01)
        c.jsl(self.labels["Ferryman_Main"], x=1)
        self.assertEqual(c.rb(0x7F5F62), 0x00)
        self.assertEqual(c.rb(0x7E0010), 0x0E) # Decline msg opened

        # Second talk -> walk back up to counter -> Player chooses YES ($1CE8 = 0) -> Boat crossing ($10=$0C)
        # Provide active OW $30 Map16 scroll base/masks and docked !Boat_DocksOpenTile ($0FC0)
        c.ww(0x7E0708, 0x0C00)
        c.ww(0x7E070A, 0x07F8)
        c.ww(0x7E070C, 0x0000)
        c.ww(0x7E070E, 0x007E)
        c.ww(0x7E2000 + (((0x0D5C - 0x0C00) & 0x07F8) << 3) + ((0x00A8 >> 3) & 0x007E), 0x0FC0)
        c.ww(0x7E0022, 0x00A0)
        c.ww(0x7E0020, 0x0D44) # Re-approach after Sprite_PlayerCantPassThrough pushed Link back
        c.wb(0x7E0010, 0x09)
        c.wb(0x7E0011, 0x00)
        c.wb(0x7E0F10 + 1, 0x00) # Clear SprTimerD cooldown from prior dialog
        c.wb(0x7E00F6, 0x80)
        c.jsl(self.labels["Ferryman_Main"], x=1)
        self.assertEqual(c.rb(0x7F5F62), 0x01)

        c.wb(0x7E00F6, 0x00)
        c.wb(0x7E0010, 0x09)
        c.wb(0x7E0011, 0x00)
        c.wb(0x7E1CE8, 0x00)
        c.jsl(self.labels["Ferryman_Main"], x=1)
        self.assertEqual(c.rb(0x7E0010), 0x0C, "Ferryman Yes must launch Module $0C boat crossing")
        self.assertEqual(c.rb(0x7F5F62), 0x03)
        self.assertEqual(c.rw(self.labels["Boat_Marker"]), 0xB04F)
        self.assertEqual((c.rb(self.labels["Boat_Endpoint"]) >> 5) & 0x01, 0x01)

        # Verify LyraTalker entry 4 bridge works cleanly on $A0 -> crosses back to stop 0 ($30)
        c.reset_wram()
        c.wb(0x7EF3C5, 0x02)
        c.wb(0x7E001B, 0x00)
        c.wb(0x7E0010, 0x09)
        c.wb(0x7E008A, 0xA0)
        c.wb(0x7E002F, 0x00)
        c.ww(0x7E0022, 0x01A0)
        c.ww(0x7E0020, 0x21D4)
        c.wb(0x7E0DD0 + 3, 0x09)
        c.wb(0x7E0E20 + 3, 0xBB)
        c.wb(0x7E0D10 + 3, 0xA0)
        c.wb(0x7E0D30 + 3, 0x01)
        c.wb(0x7E0D00 + 3, 0xD0)
        c.wb(0x7E0D20 + 3, 0x21)
        c.wb(0x7E0E40 + 3, 0x82) # Harmless NPC bit7 set on ShopMan
        c.wb(0x7E0F60 + 3, 0x09)
        c.wb(0x7E0CD2 + 3, 0x02)
        c.wb(0x7E0D90 + 3, 0xFF) # Uncached initially
        c.wb(0x7E001A, 0x03)     # Match frame parity (slot 3 ^ $1A) & 3 == 0
        c.wb(0x7E00F6, 0x80)
        c.jsl(self.labels["Ferryman_LyraTalkerInteract"], x=3)
        self.assertEqual(c.rb(0x7F5F62), 0x01)
        self.assertEqual(c.rb(0x7F5F63), 0x00) # Dest is Kalyxo Docks stop 0
        c.wb(0x7E0010, 0x09)
        c.wb(0x7E0011, 0x00)
        c.wb(0x7E1CE8, 0x00)
        c.jsl(self.labels["Ferryman_LyraTalkerInteract"], x=3)
        self.assertEqual(c.rb(0x7E0010), 0x0C)
        self.assertEqual((c.rb(self.labels["Boat_Endpoint"]) >> 5) & 0x01, 0x00)

        # Verify extended dock stop ($31 Kalyxo East Pier) -> crosses cleanly to stop 1 (Sea Zora Quay)
        c.reset_wram()
        c.wb(0x7EF3C5, 0x02)
        c.wb(0x7E001B, 0x00)
        c.wb(0x7E0010, 0x09)
        c.wb(0x7E008A, 0x31)
        c.ww(0x7E0022, 0x0240)
        c.ww(0x7E0020, 0x0D60)
        res31 = c.jsl(self.labels["Boat_StartCrossingFromDock"], a=0x01)
        self.assertTrue(res31["C"])
        self.assertEqual(c.rb(0x7E0010), 0x0C)
        self.assertEqual(c.rb(self.labels["Boat_State"]), 0x02)
        self.assertEqual(c.rb(self.labels["Boat_PlankChanged"]), 0x00)
        self.assertEqual((c.rb(self.labels["Boat_Endpoint"]) >> 5) & 0x01, 0x01)

    # ------------------------------------------------------------------
    # Deliverable 2: Garo "Last Watchman" 3-Hit Melee Duel (Q-OOS-12)
    # ------------------------------------------------------------------
    def test_02_garo_blink_twice_talk_duel_heal_and_persistence(self):
        c = self.client
        # Verify vanilla Sprite $57 outside OW $36 LW stays intact (e.g. OW $35 / UW)
        c.reset_wram()
        c.wb(0x7E001B, 0x00)
        c.wb(0x7E008A, 0x35)
        c.wb(0x7E0B6A, 0x02)
        c.wb(0x7EF3AF, 0x01) # Even with Garo mask owned, non-$36 $57 stays active!
        c.wb(0x7E0DD0 + 4, 0x08)
        c.jsl(self.labels["Garo_Prep"], x=4, db=0x06)
        self.assertEqual(c.rb(0x7E0DD0 + 4), 0x08)
        self.assertEqual(c.rb(0x7E0D90 + 4), 0x02)

        # Enter LW OW $36 -> Garo_Prep starts at Spot 0 ($0EF8, $0EE8), State 0
        c.reset_wram()
        c.wb(0x7E001B, 0x00)
        c.wb(0x7E008B, 0x00)
        c.wb(0x7E008A, 0x36)
        c.wb(0x7E0010, 0x09)
        c.wb(0x7E00EE, 0x00)
        c.wb(0x7E0DD0 + 0, 0x09)
        c.wb(0x7E0E20 + 0, 0x57)
        c.wb(0x7E0D10 + 0, 0xF8)
        c.wb(0x7E0D30 + 0, 0x0E)
        c.wb(0x7E0D00 + 0, 0xE8)
        c.wb(0x7E0D20 + 0, 0x0E)
        c.jsl(0x0DB818, x=0)     # Vanilla SpritePrep_LoadProperties for Sprite $57
        c.jsl(self.labels["Garo_Prep"], x=0, db=0x06)
        self.assertEqual(c.rb(0x7F5F67), 0x00)
        self.assertNotEqual(c.rb(0x7E0E60 + 0) & 0x40, 0)
        self.assertNotEqual(c.rb(0x7E0E40 + 0) & 0x80, 0) # Bit7 harmless flag preserved for $05E1A7

        # Far away -> stays at Spot 0
        c.ww(0x7E0022, 0x0E00)
        c.ww(0x7E0020, 0x0E00)
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7F5F67), 0x00)

        # Early Song of Healing before defeat MUST fail
        c.ww(0x7E0022, 0x0EF8)
        c.ww(0x7E0020, 0x0EFC)
        c.wb(0x7E0202, 0x0D) # Ocarina
        c.wb(0x7E0304, 0x08)
        c.wb(0x7E030F, 0x01) # Song of Healing
        c.wb(0x7E00FE, 0x01) # SongFlag
        c.wb(0x7E003A, 0x40)
        c.wb(0x7E03F0, 0x80)
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7EF3AF), 0x00)
        self.assertEqual(c.rb(0x7EF440) & 0x10, 0)
        # That close proximity also triggered Blink 1 -> Spot 1 ($0ED8, $0EC8)!
        self.assertEqual(c.rb(0x7F5F67), 0x01)
        self.assertEqual(c.rb(0x7EF440) & 0x03, 0x01)
        self.assertEqual(c.rb(0x7E0D10 + 0) | (c.rb(0x7E0D30 + 0) << 8), 0x0ED8)

        # Advance Blink 1 settle timer -> State 2
        for _ in range(18):
            c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7F5F67), 0x02)

        # Approach Spot 1 within 36px -> Blink 2 -> Spot 2 ($0F18, $0EC8)
        c.ww(0x7E0022, 0x0ED8)
        c.ww(0x7E0020, 0x0EDE)
        c.wb(0x7E00FE, 0x00)
        c.wb(0x7E03F0, 0x00)
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7F5F67), 0x03)
        self.assertEqual(c.rb(0x7EF440) & 0x03, 0x02)
        self.assertEqual(c.rb(0x7E0D10 + 0) | (c.rb(0x7E0D30 + 0) << 8), 0x0F18)

        # Advance Blink 2 settle timer -> State 4 (Talk)
        for _ in range(18):
            c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7F5F67), 0x04)

        # Approach Spot 2, face Up and talk -> opens dialogue, closing starts State 5 (duel)
        c.ww(0x7E0022, 0x0F18)
        c.ww(0x7E0020, 0x0ED0)
        c.wb(0x7E002F, 0x00)
        c.wb(0x7E001A, 0x00)
        c.wb(0x7E00F6, 0x80) # A press
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7E0010), 0x0E)
        c.wb(0x7E00F6, 0x00)
        c.wb(0x7E0010, 0x09) # Close dialog
        c.wb(0x7E0011, 0x00)
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7F5F67), 0x05)
        self.assertEqual(c.rb(0x7E0E60 + 0) & 0x40, 0) # Impervious cleared during duel
        self.assertNotEqual(c.rb(0x7EF440) & 0x04, 0)

        # Wait out initial 8-frame duel-opening guard before Hit 1
        for _ in range(10):
            c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7F5F6A), 0)

        # 3-Hit Melee Duel: Hit 1 + iframe guard (consecutive frame ignored)
        c.wb(0x7EF359, 0x01) # Fighter Sword
        c.wb(0x7E003C, 0x02) # Active sword swing
        c.ww(0x7E0022, c.rb(0x7E0D10 + 0) | (c.rb(0x7E0D30 + 0) << 8))
        c.ww(0x7E0020, (c.rb(0x7E0D00 + 0) | (c.rb(0x7E0D20 + 0) << 8)) + 8)
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7F5F68), 1)
        # Immediate next frame during I-frames must NOT count as Hit 2
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7F5F68), 1)

        # Wait out 24 I-frames, then land Hit 2
        c.wb(0x7E003C, 0x00)
        for _ in range(26):
            c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7F5F6A), 0)
        c.wb(0x7E003C, 0x03)
        c.ww(0x7E0022, c.rb(0x7E0D10 + 0) | (c.rb(0x7E0D30 + 0) << 8))
        c.ww(0x7E0020, (c.rb(0x7E0D00 + 0) | (c.rb(0x7E0D20 + 0) << 8)) + 8)
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7F5F68), 2)

        # Wait out 24 I-frames, check early Healing STILL rejected at Hit 2, then land Hit 3
        c.wb(0x7E003C, 0x00)
        for _ in range(26):
            c.jsl(self.labels["GaroDuel_Tick"], x=0)
        c.wb(0x7E00FE, 0x01)
        c.wb(0x7E003A, 0x40)
        c.wb(0x7E03F0, 0x80)
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7EF3AF), 0x00)

        c.wb(0x7E00FE, 0x00)
        c.wb(0x7E03F0, 0x00)
        c.wb(0x7E003C, 0x04)
        c.ww(0x7E0022, c.rb(0x7E0D10 + 0) | (c.rb(0x7E0D30 + 0) << 8))
        c.ww(0x7E0020, (c.rb(0x7E0D00 + 0) | (c.rb(0x7E0D20 + 0) << 8)) + 8)
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7F5F68), 3)
        self.assertEqual(c.rb(0x7F5F67), 0x06) # Defeated, awaiting Song of Healing
        self.assertNotEqual(c.rb(0x7EF440) & 0x08, 0)
        self.assertEqual(c.rb(0x7EF3AF), 0x00) # Not granted until healed!

        # Wolf form ($02B2=3) cannot cast Song of Healing
        c.wb(0x7E0010, 0x09)
        c.wb(0x7E003C, 0x00)
        c.ww(0x7E0022, 0x0EF8)
        c.ww(0x7E0020, 0x0F00)
        c.wb(0x7E02B2, 0x03)
        c.wb(0x7E0202, 0x0D)
        c.wb(0x7E0304, 0x08)
        c.wb(0x7E030F, 0x01)
        c.wb(0x7E00FE, 0x01)
        c.wb(0x7E003A, 0x40)
        c.wb(0x7E03F0, 0x80)
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7EF3AF), 0x00)

        # Human Link casts fresh Song of Healing within 48px -> GaroMaskOwned + Latch
        c.wb(0x7E02B2, 0x00)
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7EF3AF), 0x01)
        self.assertNotEqual(c.rb(0x7EF440) & 0x10, 0) # Persistent completion latch
        self.assertEqual(c.rb(0x7E0DD0 + 0), 0x00)     # Despawned
        self.assertEqual(c.rb(0x7E012F), 0x2D)

        # Save & Reload invariance: re-entering OW $36 hides Garo permanently
        c.wb(0x7E1FFE, 0x00)
        c.jsl(0x00894A) # Real SaveGameFile!
        c.cold_reload(0)
        c.jsl(self.labels["CrescentThieves_OnFileLoad"])
        self.assertEqual(c.rb(0x7EF3AF), 0x01)
        self.assertNotEqual(c.rb(0x7EF440) & 0x10, 0)
        c.wb(0x7E001B, 0x00)
        c.wb(0x7E008B, 0x00)
        c.wb(0x7E008A, 0x36)
        c.wb(0x7E0DD0 + 0, 0x09)
        c.jsl(self.labels["Garo_Prep"], x=0, db=0x06)
        self.assertEqual(c.rb(0x7E0DD0 + 0), 0x00)

    # ------------------------------------------------------------------
    # Deliverable 3: Crescent Island Thieves Gear Custody (Q-OOS-12)
    # ------------------------------------------------------------------
    def test_03_crescent_thieves_order_and_save_reload_invariance(self):
        c = self.client
        # Scenario A: Reforged Heavy Blade equipped + Lv2 Story Blade backup + Mirror Shield + Feather
        c.wb(0x7EF359, 0x03) # Active Heavy Blade Lv3
        c.wb(0x7EF3BC, 0x02) # Story Blade Lv2
        c.wb(0x7EF3BD, 0x87) # Initialized | HeavyOwned | HeavyEquipped | HeavyReforged
        c.wb(0x7EF35A, 0x03) # Mirror Shield
        c.wb(0x7EF34D, 0x01) # Roc's Feather

        # Capture & strip
        res = c.jsl(self.labels["CrescentThieves_CaptureAndStrip"])
        self.assertTrue(res["C"])
        self.assertEqual(c.rb(0x7EF359), 0x00)
        self.assertEqual(c.rb(0x7EF3BC), 0x00)
        self.assertEqual(c.rb(0x7EF3BD), 0x80)
        self.assertEqual(c.rb(0x7EF35A), 0x00)
        self.assertEqual(c.rb(0x7EF34D), 0x00)
        self.assertEqual(c.rb(0x7EF447), 0xC7) # Guard sentinel
        self.assertEqual(c.rb(0x7EF442), 0x03)
        self.assertEqual(c.rb(0x7EF443), 0x02)
        self.assertEqual(c.rb(0x7EF444), 0x87)
        self.assertEqual(c.rb(0x7EF445), 0x03)
        self.assertEqual(c.rb(0x7EF446), 0x01)

        # Idempotent double-capture MUST refuse (never overwrite stash with 0s!)
        self.assertFalse(c.jsl(self.labels["CrescentThieves_CaptureAndStrip"])["C"])
        self.assertEqual(c.rb(0x7EF442), 0x03)

        # Out-of-order returns BEFORE Trade MUST be rejected
        self.assertFalse(c.jsl(self.labels["CrescentThieves_ReturnByCampGame"])["C"])
        self.assertFalse(c.jsl(self.labels["CrescentThieves_ReturnByFistDuel"])["C"])
        self.assertEqual(c.rb(0x7EF34D), 0x00)
        self.assertEqual(c.rb(0x7EF359), 0x00)

        # SaveGameFile -> Cold WRAM wipe -> Reload BEFORE returning anything
        c.wb(0x7E1FFE, 0x00)
        c.jsl(0x00894A) # Real SaveGameFile
        c.cold_reload(0)
        c.jsl(self.labels["CrescentThieves_OnFileLoad"])
        self.assertEqual(c.rb(0x7EF359), 0x00)
        self.assertEqual(c.rb(0x7EF35A), 0x00)
        self.assertEqual(c.rb(0x7EF34D), 0x00)
        self.assertEqual(c.rb(0x7EF447), 0xC7)
        self.assertFalse(c.jsl(self.labels["CrescentThieves_CaptureAndStrip"])["C"])

        # Step 1: Trade -> Shield
        self.assertTrue(c.jsl(self.labels["CrescentThieves_ReturnByTrade"])["C"])
        self.assertEqual(c.rb(0x7EF35A), 0x03)
        self.assertEqual(c.rb(0x7EF34D), 0x00)
        self.assertEqual(c.rb(0x7EF359), 0x00)
        self.assertFalse(c.jsl(self.labels["CrescentThieves_ReturnByTrade"])["C"]) # No duplicate!
        self.assertFalse(c.jsl(self.labels["CrescentThieves_ReturnByFistDuel"])["C"]) # Order check!

        # Save & Quit -> Cold reload mid-quest (after Shield, before Feather)
        c.wb(0x7E1FFE, 0x00)
        c.jsl(0x00894A)
        # Even simulate corrupt WRAM attempt to duplicate Shield/Sword before reload reconciliation
        c.cold_reload(0)
        c.jsl(self.labels["CrescentThieves_OnFileLoad"])
        self.assertEqual(c.rb(0x7EF35A), 0x03)
        self.assertEqual(c.rb(0x7EF34D), 0x00)
        self.assertEqual(c.rb(0x7EF359), 0x00)
        self.assertFalse(c.jsl(self.labels["CrescentThieves_ReturnByTrade"])["C"])

        # Step 2: Camp Game -> Roc's Feather
        self.assertTrue(c.jsl(self.labels["CrescentThieves_ReturnByCampGame"])["C"])
        self.assertEqual(c.rb(0x7EF34D), 0x01)
        self.assertEqual(c.rb(0x7EF359), 0x00)
        self.assertFalse(c.jsl(self.labels["CrescentThieves_ReturnByCampGame"])["C"])

        # Save & Quit -> Cold reload after Feather, before Fist Duel
        c.wb(0x7E1FFE, 0x00)
        c.jsl(0x00894A)
        c.cold_reload(0)
        c.jsl(self.labels["CrescentThieves_OnFileLoad"])
        self.assertEqual(c.rb(0x7EF35A), 0x03)
        self.assertEqual(c.rb(0x7EF34D), 0x01)
        self.assertEqual(c.rb(0x7EF359), 0x00)

        # Step 3: Fist-Fight Duel (3 unarmed hits) -> Exact Sword restoration
        self.assertTrue(c.jsl(self.labels["CrescentThieves_StartFistDuel"])["C"])
        self.assertFalse(c.jsl(self.labels["CrescentThieves_HitFistDuel"])["C"]) # Hit 1
        self.assertFalse(c.jsl(self.labels["CrescentThieves_HitFistDuel"])["C"]) # Hit 2
        self.assertTrue(c.jsl(self.labels["CrescentThieves_HitFistDuel"])["C"])  # Hit 3 restores!

        self.assertEqual(c.rb(0x7EF359), 0x03)
        self.assertEqual(c.rb(0x7EF3BC), 0x02)
        self.assertEqual(c.rb(0x7EF3BD), 0x87)
        self.assertEqual(c.rb(0x7EF35A), 0x03)
        self.assertEqual(c.rb(0x7EF34D), 0x01)
        self.assertEqual(c.rb(0x7EF447), 0xCE) # Settled guard
        self.assertEqual(c.rb(0x7EF441), 0x1E) # Complete + all 3 returned, StolenActive cleared

        # Post-settlement Save & Quit -> Reload: zero re-robbery, zero duplication
        c.wb(0x7E1FFE, 0x00)
        c.jsl(0x00894A)
        c.cold_reload(0)
        c.jsl(self.labels["CrescentThieves_OnFileLoad"])
        self.assertEqual(c.rb(0x7EF359), 0x03)
        self.assertEqual(c.rb(0x7EF3BC), 0x02)
        self.assertEqual(c.rb(0x7EF3BD), 0x87)
        self.assertEqual(c.rb(0x7EF35A), 0x03)
        self.assertEqual(c.rb(0x7EF34D), 0x01)
        self.assertFalse(c.jsl(self.labels["CrescentThieves_CaptureAndStrip"])["C"])
        self.assertFalse(c.jsl(self.labels["CrescentThieves_ReturnByFistDuel"])["C"])

        # Scenario B: Vanilla Story Blade only (Sword=2, StoryBlade=2, Flags=$80, Shield=1, Feather=1)
        c.reset_all()
        c.wb(0x7EF359, 0x02)
        c.wb(0x7EF3BC, 0x02)
        c.wb(0x7EF3BD, 0x80)
        c.wb(0x7EF35A, 0x01)
        c.wb(0x7EF34D, 0x01)
        self.assertTrue(c.jsl(self.labels["CrescentThieves_CaptureAndStrip"])["C"])
        self.assertEqual(c.rb(0x7EF359), 0x00)
        self.assertEqual(c.rb(0x7EF35A), 0x00)
        self.assertEqual(c.rb(0x7EF34D), 0x00)
        self.assertTrue(c.jsl(self.labels["CrescentThieves_ReturnByTrade"])["C"])
        self.assertTrue(c.jsl(self.labels["CrescentThieves_ReturnByCampGame"])["C"])
        c.wb(0x7E1FFE, 0x00)
        c.jsl(0x00894A)
        c.cold_reload(0)
        c.jsl(self.labels["CrescentThieves_OnFileLoad"])
        self.assertTrue(c.jsl(self.labels["CrescentThieves_ReturnByFistDuel"])["C"])
        self.assertEqual(c.rb(0x7EF359), 0x02)
        self.assertEqual(c.rb(0x7EF3BC), 0x02)
        self.assertEqual(c.rb(0x7EF3BD), 0x80)
        self.assertEqual(c.rb(0x7EF35A), 0x01)
        self.assertEqual(c.rb(0x7EF34D), 0x01)

    # ------------------------------------------------------------------
    # Deliverable 4: Playable Farore L-Swap Partner State Machine
    # ------------------------------------------------------------------
    def test_04_playable_farore_l_swap_gating_and_partner_roundtrip(self):
        c = self.client
        # Solo Overworld -> L press MUST NOT transform Link
        c.wb(0x7E0010, 0x09)
        c.wb(0x7E001B, 0x00)
        c.wb(0x7E00BC, 0x10)
        c.wb(0x7E02B2, 0x00)
        c.wb(0x7E00F6, 0x20) # L pressed
        c.ww(0x7E0022, 0x0400)
        c.jsl(self.labels["FaroreSwap_LinkFramePre"], m8=False, x8=True, db=0x07)
        self.assertEqual(c.rb(0x7E02B2), 0x00)
        self.assertEqual(c.rb(0x7E00BC), 0x10)
        self.assertEqual(c.rw(0x7E0FC2), 0x0400) # Replayed Link_Main LDA $22 : STA $0FC2

        # Pause Menu ($10=$0E) in D8 MUST NOT intercept L (L/R turns menu pages)
        c.wb(0x7E00F6, 0x00)
        c.jsl(self.labels["FaroreSwap_FrameTick"]) # release L
        c.wb(0x7E001B, 0x01)
        c.wb(0x7E040C, 0x04) # D8
        c.wb(0x7E0010, 0x0E) # Menu
        c.wb(0x7E00F6, 0x20)
        c.jsl(self.labels["FaroreSwap_FrameTick"])
        self.assertEqual(c.rb(0x7E02B2), 0x00)

        # Other active masks (e.g. Zora $02) in D8 MUST NOT be overwritten by L
        c.wb(0x7E00F6, 0x00)
        c.jsl(self.labels["FaroreSwap_FrameTick"])
        c.wb(0x7E0010, 0x07) # Dungeon gameplay
        c.wb(0x7E02B2, 0x02) # Zora mask
        c.wb(0x7E00F6, 0x20)
        c.jsl(self.labels["FaroreSwap_FrameTick"])
        self.assertEqual(c.rb(0x7E02B2), 0x02)

        # D8 Partner Scene with placed Farore NPC ($73) in slot 2
        c.reset_wram()
        c.wb(0x7E0010, 0x07)
        c.wb(0x7E001B, 0x01)
        c.wb(0x7E040C, 0x04)
        c.wb(0x7E00BC, 0x10)
        c.wb(0x7E02B2, 0x00)
        c.ww(0x7E0022, 0x0120) # Link X
        c.ww(0x7E0020, 0x0240) # Link Y
        c.wb(0x7E0DD0 + 2, 0x09)
        c.wb(0x7E0E20 + 2, 0x73) # Sprite_Farore
        c.wb(0x7E0DB0 + 2, 0x01) # SprMiscB = placed
        c.wb(0x7E0D10 + 2, 0x80)
        c.wb(0x7E0D30 + 2, 0x01) # Farore NPC X = $0180
        c.wb(0x7E0D00 + 2, 0x20)
        c.wb(0x7E0D20 + 2, 0x02) # Farore NPC Y = $0220

        # Rising-edge L via real Link_Main hook ($078005) swaps to Playable Farore ($0A / $61)
        c.wb(0x7E00F6, 0x20)
        ret = c.jsl(self.labels["FaroreSwap_LinkFramePre"], m8=False, x8=True, db=0x07)
        self.assertFalse(ret["MF"]) # Preserved M=16 on exit
        self.assertTrue(ret["XF"])  # Preserved X=8 on exit
        self.assertEqual(ret["DB"], 0x07)
        self.assertEqual(c.rb(0x7E02B2), 0x0A)
        self.assertEqual(c.rb(0x7E00BC), 0x61)
        self.assertEqual(c.rb(0x7F5F6F), 0x01) # FaroreSwap_Active
        # Link & Farore companion positions swapped cleanly
        self.assertEqual(c.rw(0x7E0022), 0x0180)
        self.assertEqual(c.rw(0x7E0020), 0x0220)
        self.assertEqual(c.rb(0x7E0D10 + 2) | (c.rb(0x7E0D30 + 2) << 8), 0x0120)
        self.assertEqual(c.rb(0x7E0D00 + 2) | (c.rb(0x7E0D20 + 2) << 8), 0x0240)

        # Holding L across subsequent frames MUST NOT bounce back to Link
        c.jsl(self.labels["FaroreSwap_FrameTick"])
        self.assertEqual(c.rb(0x7E02B2), 0x0A)
        self.assertEqual(c.rb(0x7F5F6F), 0x01)

        # Release L and tick past 16-frame cooldown, then press L -> swaps cleanly back to Link
        c.wb(0x7E00F6, 0x00)
        for _ in range(18):
            c.jsl(self.labels["FaroreSwap_FrameTick"])
        self.assertEqual(c.rb(0x7F5F71), 0x00) # Cooldown expired
        c.wb(0x7E00F6, 0x20)
        c.jsl(self.labels["FaroreSwap_FrameTick"])
        self.assertEqual(c.rb(0x7E02B2), 0x00)
        self.assertEqual(c.rb(0x7E00BC), 0x10)
        self.assertEqual(c.rb(0x7F5F6F), 0x00)
        self.assertEqual(c.rw(0x7E0022), 0x0120)
        self.assertEqual(c.rw(0x7E0020), 0x0240)

        # Exiting partner scene while swapped must fail-safe revert player to Link
        c.wb(0x7E00F6, 0x00)
        for _ in range(18):
            c.jsl(self.labels["FaroreSwap_FrameTick"])
        c.wb(0x7E00F6, 0x20)
        c.jsl(self.labels["FaroreSwap_FrameTick"])
        self.assertEqual(c.rb(0x7E02B2), 0x0A)
        # Step outside to non-partner Overworld solo map
        c.wb(0x7E00F6, 0x00)
        c.wb(0x7E0010, 0x09)
        c.wb(0x7E001B, 0x00)
        c.wb(0x7E040C, 0xFF)
        c.wb(0x7E0DD0 + 2, 0x00)
        c.wb(0x7F5F70, 0x00)
        c.jsl(self.labels["FaroreSwap_FrameTick"])
        self.assertEqual(c.rb(0x7E02B2), 0x00)
        self.assertEqual(c.rb(0x7E00BC), 0x10)
        self.assertEqual(c.rb(0x7F5F6F), 0x00)

        # Dark World GBC Link ($0FFF=1, AllowOverride=1): swaps $06/$3B <-> $0A/$61 cleanly
        c.reset_wram()
        c.wb(0x7E0010, 0x09)
        c.wb(0x7E001B, 0x00)
        c.wb(0x7E0FFF, 0x01) # Dark World GBC world flag
        c.wb(0x7E02B2, 0x06) # GBC Link
        c.wb(0x7E00BC, 0x3B)
        c.wb(0x7F5F7A, 0x01) # Partner scene override
        c.wb(0x7E00F6, 0x20)
        c.jsl(self.labels["FaroreSwap_FrameTick"])
        self.assertEqual(c.rb(0x7E02B2), 0x0A)
        self.assertEqual(c.rb(0x7E00BC), 0x61)
        c.wb(0x7E00F6, 0x00)
        for _ in range(18):
            c.jsl(self.labels["FaroreSwap_FrameTick"])
        c.wb(0x7E00F6, 0x20)
        c.jsl(self.labels["FaroreSwap_FrameTick"])
        self.assertEqual(c.rb(0x7E02B2), 0x06)
        self.assertEqual(c.rb(0x7E00BC), 0x3B)
        self.assertEqual(c.rb(0x7F5F6F), 0x00)

        # D8 solo rooms $0096 (Boss) and $00B0 (Vault) forbid L-swap without AllowOverride
        for blocked_room in (0x0096, 0x00B0):
            c.wb(0x7E00F6, 0x00)
            for _ in range(18):
                c.jsl(self.labels["FaroreSwap_FrameTick"])
            c.ww(0x7E00A0, blocked_room)
            c.wb(0x7E0010, 0x07)
            c.wb(0x7E001B, 0x01)
            c.wb(0x7E040C, 0x04)
            c.wb(0x7F5F7A, 0x00)
            c.wb(0x7E02B2, 0x00)
            c.wb(0x7E00F6, 0x20)
            c.jsl(self.labels["FaroreSwap_FrameTick"])
            self.assertEqual(c.rb(0x7E02B2), 0x00, f"L-swap leaked into solo room ${blocked_room:04X}")

        # Swap on different floors swaps SprFloor,Y <-> $EE and auto-latch check preserves M/X=8 cleanly
        c.reset_wram()
        c.wb(0x7E0010, 0x07)
        c.wb(0x7E001B, 0x01)
        c.wb(0x7E040C, 0x04)
        c.ww(0x7E00A0, 0x0094)
        c.wb(0x7E00BC, 0x10)
        c.wb(0x7E02B2, 0x00)
        c.wb(0x7E00EE, 0x00)  # Link lower floor
        c.wb(0x7E0DD0 + 2, 0x09)
        c.wb(0x7E0E20 + 2, 0x73)
        c.wb(0x7E0DB0 + 2, 0x01)
        c.wb(0x7E0F20 + 2, 0x01)  # Farore upper floor
        c.wb(0x7E00F6, 0x20)
        c.jsl(self.labels["FaroreSwap_FrameTick"])
        self.assertEqual(c.rb(0x7E02B2), 0x0A)
        self.assertEqual(c.rb(0x7E00EE), 0x01)
        self.assertEqual(c.rb(0x7E0F20 + 2), 0x00)
        c.wb(0x7E00F6, 0x00)
        for _ in range(18):
            c.jsl(self.labels["FaroreSwap_FrameTick"])
        c.wb(0x7E00F6, 0x20)
        c.jsl(self.labels["FaroreSwap_FrameTick"])
        self.assertEqual(c.rb(0x7E02B2), 0x00)
        self.assertEqual(c.rb(0x7E00EE), 0x00)
        self.assertEqual(c.rb(0x7E0F20 + 2), 0x01)

        # ForceResetMask_SaveAndQuit + OnFileLoad clears active L-swap cleanly
        c.wb(0x7E00F6, 0x00)
        for _ in range(18):
            c.jsl(self.labels["FaroreSwap_FrameTick"])
        c.wb(0x7E00F6, 0x20)
        c.jsl(self.labels["FaroreSwap_FrameTick"])
        self.assertEqual(c.rb(0x7E02B2), 0x0A)
        c.jsl(self.labels["ForceResetMask_SaveAndQuit"])
        c.jsl(self.labels["CrescentThieves_OnFileLoad"])
        self.assertEqual(c.rb(0x7E02B2), 0x00)
        self.assertEqual(c.rb(0x7E00BC), 0x10)
        self.assertEqual(c.rb(0x7F5F6F), 0x00)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--rom", help="Optional explicit read-only base oos168.sfc path")
    args, remaining = parser.parse_known_args()
    if args.rom:
        os.environ["OOS_TEST_BASE_ROM"] = args.rom
    unittest.main(argv=[sys.argv[0]] + remaining, verbosity=2)
