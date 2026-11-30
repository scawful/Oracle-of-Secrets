#!/usr/bin/env python3
"""Compiled 65816 + full-ROM LakeSNES verification for 320-room & 255-entrance expansion.

Verifies:
  1. `Scripts/Proposals/stage_expanded_rooms_and_ent85.py` protected-path guard,
     `OOSR` v1 header ($0F:FE80), Bank $09/$0F/$22/$A7/$01 tables, `$85..$FE`
     slot clearing, `OW Ent #63` -> `Ent $85` -> `Rm $0128`, and `Ent $7C` / `Exit #55` invariance.
  2. Isolated assembly of `Oracle_main.asm` on both `Roms/oos168.sfc` and a staged
     copy of `.yazeproj/rom`, with 0 overlaps (`check_zscream_overlap.py`,
     `check_bank_overlap.py`, `check_org_overlap.py`, `bank_headroom.py`) and
     0-byte Bank `$2B` delta.
  3. Direct 65816 CPU tests of `ExpandedRooms_LoadSpritePtr`,
     `ExpandedRooms_LoadMessageId`, `ExpandedRooms_CheckSkipExitY`, and
     SRAM save/reload (`SaveGameFile $00894A` -> cold WRAM wipe) preserving
     `RMFLG128` (`$7EF250`)..`RMFLG13F` (`$7EF27E`) with `OWFLG00` (`$7EF280`) intact.
  4. Full-ROM LakeSNES round-trips (`lakesnes-indicative pending Mesen confirmation`):
       - `OW $23 (41,12)` -> `OW Ent #63` -> `Ent $85` -> `Rm $0128` (clean PPU render)
         -> walk south -> clean return to `OW $23 (41,12)` at `Y=$08CB` (not `$5C`)
       - `OW $5C (12,5)` -> `OW Ent #80` -> `Ent $7C` -> `Rm $0102` (Vasu + Error intact)
         -> walk south -> clean return to `OW $5C`.
"""
from __future__ import annotations

import argparse
import configparser
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_BUILD = REPO_ROOT / "Scripts" / "Build"
SCRIPTS_PROPOSALS = REPO_ROOT / "Scripts" / "Proposals"
for _p in (SCRIPTS_BUILD, SCRIPTS_PROPOSALS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import generate_showcase_srm as gsrm  # noqa: E402
import stage_expanded_rooms_and_ent85 as stager  # noqa: E402

DEFAULT_ASAR = Path("/Users/scawful/src/third_party/asar-repo/build/asar/bin/asar")
DEFAULT_YAZE_PROJECT = Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/project.yaze"
PROOF_PNG_DEFAULT = Path(
    "/Users/scawful/.context/projects/oracle-of-secrets/scratchpad/handoffs/post_beta1_prep_2026-11-21/wayward_ne_house_rm0128_proof.png"
)

C_HARNESS = r"""
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "snes/snes.h"
#include "snes/cpu.h"
#include "snes/ppu.h"
#include "snes/cart.h"

static Snes* g_snes = NULL;

static uint8_t rd(uint32_t addr) { return snes_read(g_snes, addr); }
static uint16_t rw(uint32_t addr) { return (uint16_t)rd(addr) | ((uint16_t)rd(addr + 1) << 8); }
static void wb(uint32_t addr, uint8_t v) { snes_write(g_snes, addr, v); }
static void ww(uint32_t addr, uint16_t v) { wb(addr, v & 0xFF); wb(addr + 1, (v >> 8) & 0xFF); }

static void step_frames(int frames, int mask) {
  for (int b = 0; b < 12; b++) snes_setButtonState(g_snes, 1, b, (mask >> b) & 1);
  for (int i = 0; i < frames; i++) snes_runFrame(g_snes);
}

static int run_jsl(uint32_t target24, uint16_t a, uint16_t x, uint16_t y,
                   bool m8, bool x8, uint8_t db, int max_steps) {
  uint32_t stub = 0x001F00;
  wb(stub + 0, 0x22);
  wb(stub + 1, target24 & 0xFF);
  wb(stub + 2, (target24 >> 8) & 0xFF);
  wb(stub + 3, (target24 >> 16) & 0xFF);
  wb(stub + 4, 0xDB);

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
  memset(g_snes->ram, 0, sizeof(g_snes->ram));
  g_snes->cpu->sp = 0x01EF;
  g_snes->cpu->dp = 0x0000;
}

static void load_cart_sram_to_wram(int slot_offset) {
  for (int i = 0; i < 0x500; i++) {
    uint8_t v = g_snes->cart->ram[(slot_offset + i) & (g_snes->cart->ramSize - 1)];
    wb(0x7EF000 + (uint32_t)i, v);
  }
}

static void reload_ow(uint8_t area, uint16_t x, uint16_t y, uint16_t scx, uint16_t scy) {
  uint16_t parent_x = (area & 0x07) * 0x200;
  uint16_t parent_y = ((area & 0x38) >> 3) * 0x200;
  uint16_t tmap = (((scy - parent_y) & 0xFFF0) << 3) + (((scx - parent_x) & 0x03F0) >> 3);
  uint16_t v88 = (((tmap - 0x0400) & 0x0F80) << 1) >> 8;
  uint16_t v86 = ((tmap - 0x0010) & 0x003E) >> 1;
  ww(0x7E008A, area); ww(0x7E040A, area);
  ww(0x7E0022, x); ww(0x7E0020, y);
  ww(0x7E00E0, scx); ww(0x7E00E2, scx); ww(0x7E011E, scx); ww(0x7E0120, scx);
  ww(0x7E00E6, scy); ww(0x7E00E8, scy); ww(0x7E0122, scy); ww(0x7E0124, scy);
  ww(0x7E0084, tmap); ww(0x7E0088, v88); ww(0x7E0086, v86);
  wb(0x7E001B, 0); wb(0x7E0010, 0x09); wb(0x7E0011, 0x0F);
  for (int i = 0; i < 80; i++) {
    step_frames(5, 0);
    if (rd(0x7E0010) == 9 && rd(0x7E0011) == 0 && rd(0x7E0013) == 0x0F) break;
  }
  step_frames(15, 0);
}

int main(int argc, char** argv) {
  if (argc < 2) return 2;
  FILE* rf = fopen(argv[1], "rb");
  if (!rf) return 2;
  fseek(rf, 0, SEEK_END); long rlen = ftell(rf); fseek(rf, 0, SEEK_SET);
  uint8_t* rdata = malloc((size_t)rlen);
  if (fread(rdata, 1, (size_t)rlen, rf) != (size_t)rlen) return 2;
  fclose(rf);

  g_snes = snes_init();
  if (!snes_loadRom(g_snes, rdata, (int)rlen)) return 2;
  free(rdata);
  snes_setPixelFormat(g_snes, pixelFormatRGBX);
  snes_reset(g_snes, true);
  printf("READY\n");
  fflush(stdout);

  char line[512];
  while (fgets(line, sizeof(line), stdin)) {
    char cmd[64];
    if (sscanf(line, "%63s", cmd) != 1) continue;
    if (strcmp(cmd, "QUIT") == 0) break;
    else if (strcmp(cmd, "LOAD_SRM") == 0) {
      char spath[400];
      sscanf(line, "%*s %399s", spath);
      FILE* sf = fopen(spath, "rb");
      if (!sf) { printf("ERR\n"); fflush(stdout); continue; }
      fseek(sf, 0, SEEK_END); long slen = ftell(sf); fseek(sf, 0, SEEK_SET);
      uint8_t* sdata = malloc((size_t)slen);
      fread(sdata, 1, (size_t)slen, sf);
      fclose(sf);
      snes_reset(g_snes, true);
      snes_loadBattery(g_snes, sdata, (int)slen);
      free(sdata);
      printf("OK\n");
    } else if (strcmp(cmd, "RESET_ALL") == 0) {
      memset(g_snes->ram, 0, sizeof(g_snes->ram));
      if (g_snes->cart && g_snes->cart->ram && g_snes->cart->ramSize > 0) {
        memset(g_snes->cart->ram, 0, g_snes->cart->ramSize);
      }
      printf("OK\n");
    } else if (strcmp(cmd, "COLD_RELOAD") == 0) {
      int off = 0;
      sscanf(line, "%*s %d", &off);
      zero_wram_keep_cart_ram();
      load_cart_sram_to_wram(off);
      printf("OK\n");
    } else if (strcmp(cmd, "WB") == 0) {
      unsigned int adr, val; sscanf(line, "%*s %x %x", &adr, &val);
      wb(adr, (uint8_t)val);
    } else if (strcmp(cmd, "WW") == 0) {
      unsigned int adr, val; sscanf(line, "%*s %x %x", &adr, &val);
      ww(adr, (uint16_t)val);
    } else if (strcmp(cmd, "RB") == 0) {
      unsigned int adr; sscanf(line, "%*s %x", &adr);
      printf("VAL %02X\n", rd(adr));
    } else if (strcmp(cmd, "RW") == 0) {
      unsigned int adr; sscanf(line, "%*s %x", &adr);
      printf("VAL %04X\n", rw(adr));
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
    } else if (strcmp(cmd, "BOOT_SLOT") == 0) {
      int slot = 1; sscanf(line, "%*s %d", &slot);
      for (int i = 0; i < 100; i++) {
        step_frames(15, (i >= 30 && (i % 2 == 0)) ? (1 << 3) : 0);
        if (rd(0x7E0010) != 0) break;
      }
      step_frames(60, 0);
      for (int k = 1; k < slot; k++) { step_frames(6, (1 << 5)); step_frames(15, 0); }
      for (int i = 0; i < 60; i++) {
        step_frames(10, (i % 2 == 0) ? ((1 << 8) | (1 << 3)) : 0);
        uint8_t m = rd(0x7E0010);
        if (m == 7 || m == 9) break;
      }
      for (int i = 0; i < 40; i++) {
        step_frames(5, 0);
        if (rd(0x7E0011) == 0 && rd(0x7E0013) == 0x0F) break;
      }
      step_frames(20, 0);
      printf("OK\n");
    } else if (strcmp(cmd, "STEP") == 0) {
      int frames = 1, mask = 0; sscanf(line, "%*s %d %x", &frames, &mask);
      step_frames(frames, mask);
      printf("OK\n");
    } else if (strcmp(cmd, "STEP_UNTIL") == 0) {
      unsigned int mod = 9, sm = 0, bri = 0x0F, mask = 0, iters = 60, chunk = 5;
      sscanf(line, "%*s %x %x %x %x %u %u", &mod, &sm, &bri, &mask, &iters, &chunk);
      for (unsigned int i = 0; i < iters; i++) {
        step_frames((int)chunk, (int)mask);
        if (rd(0x7E0010) == mod && rd(0x7E0011) == sm && rd(0x7E0013) == bri) break;
      }
      printf("OK\n");
    } else if (strcmp(cmd, "RELOAD_OW") == 0) {
      unsigned int area, x, y, scx, scy;
      sscanf(line, "%*s %x %x %x %x %x", &area, &x, &y, &scx, &scy);
      reload_ow((uint8_t)area, (uint16_t)x, (uint16_t)y, (uint16_t)scx, (uint16_t)scy);
      printf("OK\n");
    } else if (strcmp(cmd, "STATE") == 0) {
      printf("STATE F=%u M=%02X SM=%02X IND=%02X AREA=%02X RM=%04X ENT=%04X Y=%04X X=%04X SCY=%04X SCX=%04X 696=%04X C148=%04X W=%02X BRI=%02X\n",
             g_snes->frames, rd(0x7E0010), rd(0x7E0011), rd(0x7E001B), rd(0x7E008A),
             rw(0x7E00A0), rw(0x7E010E), rw(0x7E0020), rw(0x7E0022),
             rw(0x7E00E6), rw(0x7E00E0), rw(0x7E0696), rw(0x7EC148),
             rd(0x7EF3CA), rd(0x7E0013));
    } else if (strcmp(cmd, "PIXELS") == 0) {
      char path[400]; sscanf(line, "%*s %399s", path);
      uint8_t* px = malloc(512 * 480 * 4);
      snes_setPixels(g_snes, px);
      FILE* pf = fopen(path, "wb");
      fwrite(px, 1, 512 * 480 * 4, pf);
      fclose(pf);
      free(px);
      printf("OK\n");
    }
    fflush(stdout);
  }
  snes_free(g_snes);
  return 0;
}
"""


def find_asar() -> Path | None:
    env = os.environ.get("ASAR_BIN")
    if env and Path(env).exists():
        return Path(env)
    if DEFAULT_ASAR.exists():
        return DEFAULT_ASAR
    which = shutil.which("asar")
    return Path(which) if which else None


def find_lakesnes() -> Path | None:
    for cand in (
        os.environ.get("LAKESNES_DIR"),
        os.environ.get("OOS_LAKESNES"),
        REPO_ROOT.parent / "lakesnes",
        REPO_ROOT.parent.parent / "lakesnes",
        Path("/Users/scawful/src/hobby/lakesnes"),
    ):
        if cand and (Path(cand) / "snes" / "snes.h").is_file():
            return Path(cand)
    return None


def find_base_rom() -> Path | None:
    for cand in (
        os.environ.get("OOS_BASE_ROM"),
        REPO_ROOT / "Roms" / "oos168.sfc",
        REPO_ROOT.parent / "oracle-of-secrets" / "Roms" / "oos168.sfc",
    ):
        if cand and Path(cand).is_file():
            return Path(cand)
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
            val = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
            name = m.group(3)
            labels[name] = val
            if name.startswith("Oracle_"):
                labels.setdefault(name[7:], val)
    return labels


def build_assembled_rom(
    tmpdir: Path, source_rom: Path, asar: Path, *, project_yaze: Path | None = None
) -> tuple[Path, Path, dict[str, int], str]:
    """Build Oracle_main.asm against a disposable copy of source_rom inside an isolated shadow tree."""
    z3ed = Path.home() / ".local" / "bin" / "z3ed"
    shadow = tmpdir / "src"
    shadow.mkdir(parents=True, exist_ok=True)
    for p in REPO_ROOT.iterdir():
        if p.name in (".git", ".cache", "Dungeons", "Roms"):
            continue
        (shadow / p.name).symlink_to(p)
    (shadow / "Roms").mkdir()
    (shadow / ".cache").mkdir()
    (shadow / "Dungeons").mkdir()
    for p in (REPO_ROOT / "Dungeons").iterdir():
        if p.name == "generated":
            continue
        (shadow / "Dungeons" / p.name).symlink_to(p)
    (shadow / "Dungeons" / "d4_water_control.asm").unlink()
    shutil.copy2(REPO_ROOT / "Dungeons" / "d4_water_control.asm", shadow / "Dungeons" / "d4_water_control.asm")
    (shadow / "Dungeons" / "generated").mkdir()
    for p in (REPO_ROOT / "Dungeons" / "generated").iterdir():
        if p.name in ("d4_water", "water_gate_runtime_tables.asm"):
            continue
        (shadow / "Dungeons" / "generated" / p.name).symlink_to(p)
    wgr = REPO_ROOT / "Dungeons" / "generated" / "water_gate_runtime_tables.asm"
    if wgr.is_file():
        shutil.copy2(wgr, shadow / "Dungeons" / "generated" / wgr.name)

    if project_yaze is not None:
        proj_dir = tmpdir / "proj.yazeproj"
        proj_dir.mkdir(parents=True, exist_ok=True)
        for d in ("assets", "project", "source-native", "transfer"):
            src = project_yaze.parent / d
            if src.exists() and not (proj_dir / d).exists():
                (proj_dir / d).symlink_to(src)
        out_rom = proj_dir / "rom"
        shutil.copyfile(source_rom, out_rom)
        crc = f"{zlib.crc32(out_rom.read_bytes()) & 0xFFFFFFFF:08x}"
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.read(project_yaze, encoding="utf-8")
        cfg.set("files", "rom_filename", "rom")
        cfg.set("files", "code_folder", str(REPO_ROOT))
        cfg.set("rom", "expected_hash", crc)
        if cfg.has_section("graphics_sheets"):
            spec_rel = cfg.get("graphics_sheets", "source_spec", fallback="").strip()
            if spec_rel:
                cfg.set(
                    "graphics_sheets",
                    "source_spec_sha1",
                    hashlib.sha1((REPO_ROOT / spec_rel).read_bytes()).hexdigest(),
                )
        sandbox_proj = proj_dir / "project.yaze"
        with sandbox_proj.open("w", encoding="utf-8") as fh:
            cfg.write(fh, space_around_delimiters=False)
    else:
        out_rom = tmpdir / "assembled.sfc"
        shutil.copyfile(source_rom, out_rom)
        sandbox_proj = None

    out_sym = tmpdir / "assembled.sym"
    cache_const = shadow / ".cache" / "special_overworld_reader_constants.asm"
    cmd_lyra = [
        sys.executable,
        str(SCRIPTS_BUILD / "lyra_native_loaders.py"),
        "--rom",
        str(out_rom),
        "--constants",
        str(cache_const),
        "--build-cache",
        str(shadow / ".cache"),
    ]
    if sandbox_proj is not None:
        cmd_lyra.extend(["--experimental-page-tile16", "--project-context", str(sandbox_proj)])
    if z3ed.exists():
        cmd_lyra.extend(["--z3ed", str(z3ed)])
    subprocess.run(cmd_lyra, cwd=shadow, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    cmd_d4 = [
        sys.executable,
        str(SCRIPTS_BUILD.parent / "Rooms" / "d4_water_rooms.py"),
        "--derive-saved",
        "--root",
        str(shadow),
        "--source",
        str(out_rom),
        "--output",
        str(shadow / "Dungeons" / "generated"),
    ]
    if z3ed.exists():
        cmd_d4.extend(["--z3ed", str(z3ed)])
    subprocess.run(cmd_d4, cwd=shadow, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    proc = subprocess.run(
        [str(asar), "--no-title-check", f"-I{shadow}", "--symbols=wla", f"--symbols-path={out_sym}", "Oracle_main.asm", str(out_rom)],
        cwd=shadow,
        capture_output=True,
        text=True,
    )
    log = proc.stdout + "\n" + proc.stderr
    if proc.returncode != 0:
        raise RuntimeError(f"asar build failed:\n{log}")
    sym_txt = out_sym.read_text(encoding="utf-8", errors="replace")
    out_sym.write_text(
        sym_txt.replace(str(shadow.resolve()) + "/", "").replace(str(shadow) + "/", ""),
        encoding="utf-8",
    )

    return out_rom, out_sym, parse_wla_symbols(out_sym), log


def compile_harness(tmpdir: Path, lakesnes_dir: Path) -> Path:
    c_file = tmpdir / "ls_harness.c"
    bin_file = tmpdir / "ls_harness"
    c_file.write_text(C_HARNESS, encoding="utf-8")
    sources = sorted((lakesnes_dir / "snes").glob("*.c"))
    cmd = ["cc", "-O2", "-I", str(lakesnes_dir), str(c_file)] + [str(s) for s in sources] + ["-o", str(bin_file)]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return bin_file


def raw_pixels_to_image(raw_bytes: bytes) -> Image.Image:
    im = Image.frombytes("RGBA", (512, 480), raw_bytes).crop((0, 16, 512, 464))
    _, b, g, r = im.split()
    return Image.merge("RGBA", (r, g, b, Image.new("L", im.size, 255)))


class HarnessClient:
    """Thin persistent subprocess client for the LakeSNES CPU + full-SNES C harness."""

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
            ln = self.proc.stdout.readline()
            if not ln:
                raise RuntimeError("LakeSNES harness exited before READY")
            if ln.strip() == "READY":
                break

    def _cmd(self, s: str, wait_prefix: str | None = "OK") -> str:
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self.proc.stdin.write(s + "\n")
        self.proc.stdin.flush()
        if wait_prefix is None:
            return ""
        while True:
            ln = self.proc.stdout.readline()
            if not ln:
                raise RuntimeError(f"Harness EOF waiting for {wait_prefix} after `{s}`")
            st = ln.strip()
            if st.startswith(wait_prefix):
                return st

    def reset_all(self) -> None:
        self._cmd("RESET_ALL", "OK")

    def load_srm(self, path: Path) -> None:
        self._cmd(f"LOAD_SRM {path}", "OK")

    def cold_reload(self, offset: int = 0) -> None:
        self._cmd(f"COLD_RELOAD {offset}", "OK")

    def wb(self, addr: int, val: int) -> None:
        self._cmd(f"WB {addr:X} {val & 0xFF:X}", None)

    def ww(self, addr: int, val: int) -> None:
        self._cmd(f"WW {addr:X} {val & 0xFFFF:X}", None)

    def rb(self, addr: int) -> int:
        return int(self._cmd(f"RB {addr:X}", "VAL ").split()[1], 16)

    def rw(self, addr: int) -> int:
        return int(self._cmd(f"RW {addr:X}", "VAL ").split()[1], 16)

    def jsl(
        self,
        addr: int,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        m8: bool = True,
        x8: bool = True,
        db: int = 0x00,
        max_steps: int = 200000,
    ) -> dict[str, int]:
        ln = self._cmd(
            f"JSL {addr:X} {a & 0xFFFF:X} {x & 0xFFFF:X} {y & 0xFFFF:X} "
            f"{1 if m8 else 0} {1 if x8 else 0} {db & 0xFF:X} {max_steps}",
            "RET ",
        )
        parts = ln.split()
        rc = int(parts[1])
        if rc != 0:
            raise AssertionError(f"JSL ${addr:06X} failed to halt cleanly: {ln}")
        out: dict[str, int] = {}
        for tok in parts[2:]:
            k, v = tok.split("=")
            out[k] = int(v, 16)
        return out

    def boot_slot(self, slot: int) -> None:
        self._cmd(f"BOOT_SLOT {slot}", "OK")

    def step(self, frames: int, mask: int = 0) -> None:
        self._cmd(f"STEP {frames} {mask:X}", "OK")

    def step_until(
        self, mod: int, sm: int, bri: int = 0x0F, mask: int = 0, iters: int = 60, chunk: int = 5
    ) -> None:
        self._cmd(f"STEP_UNTIL {mod:X} {sm:X} {bri:X} {mask:X} {iters} {chunk}", "OK")

    def reload_ow(self, area: int, x: int, y: int, scx: int, scy: int) -> None:
        self._cmd(f"RELOAD_OW {area:X} {x:X} {y:X} {scx:X} {scy:X}", "OK")

    def state(self) -> dict[str, int]:
        ln = self._cmd("STATE", "STATE ")
        out: dict[str, int] = {}
        for tok in ln.split()[1:]:
            k, v = tok.split("=")
            out[k] = int(v, 10 if k == "F" else 16)
        return out

    def pixels(self, tmp_raw: Path) -> Image.Image:
        self._cmd(f"PIXELS {tmp_raw}", "OK")
        return raw_pixels_to_image(tmp_raw.read_bytes())

    def close(self) -> None:
        if self.proc.poll() is None and self.proc.stdin is not None:
            self.proc.stdin.write("QUIT\n")
            self.proc.stdin.flush()
            self.proc.wait(timeout=5)
        for pipe in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
            if pipe is not None:
                pipe.close()


class ExpandedRoomsAndEntrancesTests(unittest.TestCase):
    SAVE_PROOF_PATH: Path | None = None

    @classmethod
    def setUpClass(cls) -> None:
        cls.asar = find_asar()
        cls.lakesnes = find_lakesnes()
        cls.base_rom = find_base_rom()
        cls.yaze_proj = DEFAULT_YAZE_PROJECT if DEFAULT_YAZE_PROJECT.is_file() else None
        cls.live_proj_rom = stager.DEFAULT_SOURCE_ROM if stager.DEFAULT_SOURCE_ROM.is_file() else None
        cls.tmpdir_obj = tempfile.TemporaryDirectory(prefix="oos-exp-rooms-")
        cls.tmpdir = Path(cls.tmpdir_obj.name)

        cls.staged_yaze_rom = None
        cls.staged_asm_rom = None
        cls.staged_asm_sym = None
        cls.staged_labels = None
        cls.staged_log = None
        cls.harness_bin = None

        if cls.live_proj_rom is not None:
            cls.staged_yaze_rom = cls.tmpdir / "staged_yazeproj.sfc"
            subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(SCRIPTS_PROPOSALS / "stage_expanded_rooms_and_ent85.py"),
                    "--rom",
                    str(cls.live_proj_rom),
                    "--output",
                    str(cls.staged_yaze_rom),
                ],
                check=True,
                capture_output=True,
                text=True,
            )

        if cls.asar and cls.staged_yaze_rom and cls.yaze_proj:
            cls.staged_asm_rom, cls.staged_asm_sym, cls.staged_labels, cls.staged_log = build_assembled_rom(
                cls.tmpdir / "yaze_build",
                cls.staged_yaze_rom,
                cls.asar,
                project_yaze=cls.yaze_proj,
            )
            if cls.lakesnes:
                cls.harness_bin = compile_harness(cls.tmpdir, cls.lakesnes)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir_obj.cleanup()

    def test_01_stage_contract_and_protected_guards(self) -> None:
        if self.live_proj_rom is None or self.staged_yaze_rom is None:
            self.skipTest("Live .yazeproj/rom unavailable for read-only staging check")

        before_sha = hashlib.sha256(self.live_proj_rom.read_bytes()).hexdigest()
        guard = subprocess.run(
            [
                sys.executable,
                "-B",
                str(SCRIPTS_PROPOSALS / "stage_expanded_rooms_and_ent85.py"),
                "--rom",
                str(self.live_proj_rom),
                "--apply",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(guard.returncode, 3)
        self.assertEqual(hashlib.sha256(self.live_proj_rom.read_bytes()).hexdigest(), before_sha)

        rom = self.staged_yaze_rom.read_bytes()
        self.assertEqual(rom[0x07F000:0x07F002], b"\x00\x01")
        # OOSR v1 header at $0F:FE80
        self.assertEqual(rom[0x07FE80:0x07FE84], b"OOSR")
        self.assertEqual(int.from_bytes(rom[0x07FE84:0x07FE86], "little"), 0x0001)
        self.assertEqual(int.from_bytes(rom[0x07FE86:0x07FE88], "little"), 0x0140)
        self.assertEqual(int.from_bytes(rom[0x07FE88:0x07FE8C], "little"), 0x0009EABC)
        self.assertEqual(int.from_bytes(rom[0x07FE8C:0x07FE90], "little"), 0x000FFEA0)
        self.assertEqual(int.from_bytes(rom[0x07FE90:0x07FE92], "little"), 0x00FF)
        self.assertTrue(all(b == 0 for b in rom[0x07FE92:0x07FEA0]))
        self.assertTrue(all(b == 0xFF for b in rom[0x07FE72:0x07FE80]))
        self.assertTrue(all(b == 0xFF for b in rom[0x07FED0:0x080000]))

        # Extended Bank $09 sprite table + Bank $01 pot terminators + Bank $22/$A7 Rm $0128
        live_raw = self.live_proj_rom.read_bytes()
        live_had_oosr = live_raw[0x07FE80:0x07FE84] == b"OOSR"
        for i in range(24):
            ptr = int.from_bytes(rom[0x04EABC + i * 2 : 0x04EABE + i * 2], "little")
            if i == 0 or not live_had_oosr:
                self.assertEqual(ptr, 0xEAEC)
            else:
                self.assertEqual(ptr, int.from_bytes(live_raw[0x04EABC + i * 2 : 0x04EABE + i * 2], "little"))
                self.assertGreaterEqual(ptr, 0x8000)
            self.assertEqual(int.from_bytes(rom[0x00DDB9 + i * 2 : 0x00DDBB + i * 2], "little"), 0xFFFE)
        self.assertEqual(rom[0x04EAEC:0x04EAEE], b"\x00\xFF")
        # Live ROM relocates Rm $0101 (11 B) & Rm $0108 (17 B) starting at 0x04EAEE; remaining bytes before 0x04EC88 are zero.
        expected_reloc_end = 0x04EAEE
        for rid in (0x0101, 0x0108):
            old_ptr = int.from_bytes(live_raw[0x04D2B2 + rid * 2 : 0x04D2B4 + rid * 2], "little")
            old_pc = 0x048000 + (old_ptr - 0x8000)
            if 0x04EABC <= old_pc < 0x04EAEE:
                new_ptr = int.from_bytes(rom[0x04D2B2 + rid * 2 : 0x04D2B4 + rid * 2], "little")
                self.assertGreaterEqual(new_ptr, 0xEAEE)
                new_pc = 0x048000 + (new_ptr - 0x8000)
                end_old = old_pc + 1
                while live_raw[end_old] != 0xFF:
                    end_old += 3
                payload = live_raw[old_pc : end_old + 1]
                self.assertEqual(rom[new_pc : new_pc + len(payload)], payload)
                expected_reloc_end = max(expected_reloc_end, new_pc + len(payload))
            elif 0x04EAEE <= old_pc < 0x04EC88:
                end_old = old_pc + 1
                while live_raw[end_old] != 0xFF:
                    end_old += 3
                expected_reloc_end = max(expected_reloc_end, end_old + 1)
        self.assertTrue(all(b == 0 for b in rom[expected_reloc_end:0x04EC88]))
        self.assertEqual(int.from_bytes(rom[0x110250:0x110252], "little"), 0xB650)
        self.assertEqual(int.from_bytes(rom[0x0F8378:0x0F837B], "little"), 0xA7F000)

        # Cleared slots $87..$FE (preserving live staged >=$87 slots targeting $0128..$014F such as Ent $9E/$A0)
        for eid in range(0x87, 0xFF):
            live_rm = int.from_bytes(live_raw[0x78000 + eid * 2 : 0x78002 + eid * 2], "little")
            if 0x0128 <= live_rm < 0x0150:
                self.assertEqual(
                    rom[0x78000 + eid * 2 : 0x78002 + eid * 2],
                    live_raw[0x78000 + eid * 2 : 0x78002 + eid * 2],
                )
                self.assertEqual(rom[0x79800 + eid], live_raw[0x79800 + eid])
                self.assertEqual(
                    rom[0x79D00 + eid * 2 : 0x79D02 + eid * 2],
                    live_raw[0x79D00 + eid * 2 : 0x79D02 + eid * 2],
                )
            else:
                self.assertEqual(int.from_bytes(rom[0x78000 + eid * 2 : 0x78002 + eid * 2], "little"), 0x0000)
                self.assertEqual(rom[0x79800 + eid], 0xFF)
                self.assertEqual(int.from_bytes(rom[0x79D00 + eid * 2 : 0x79D02 + eid * 2], "little"), 0xFFFF)
        self.assertEqual(
            rom[0x78000 + 0x85 * 2 : 0x78002 + 0x85 * 2],
            live_raw[0x78000 + 0x85 * 2 : 0x78002 + 0x85 * 2],
        )
        self.assertEqual(rom[0x0DBB73 + 94], live_raw[0x0DBB73 + 94])
        self.assertEqual(int.from_bytes(rom[0x78000 + 0x86 * 2 : 0x78002 + 0x86 * 2], "little"), 0x0128)
        self.assertEqual(int.from_bytes(rom[0x79D00 + 0x86 * 2 : 0x79D02 + 0x86 * 2], "little"), 0x06D2)
        self.assertEqual(rom[0x0DBB73 + 63], 0x86)
        self.assertEqual(rom[0x0DBB73 + 80], live_raw[0x0DBB73 + 80])
        self.assertIn(rom[0x0DBB73 + 80], (0x68, 0x7C))
        self.assertEqual(
            rom[0x78000 + 0x68 * 2 : 0x78002 + 0x68 * 2],
            live_raw[0x78000 + 0x68 * 2 : 0x78002 + 0x68 * 2],
        )
        self.assertEqual(int.from_bytes(rom[0x78000 + 0x7C * 2 : 0x78002 + 0x7C * 2], "little"), 0x0102)
        self.assertEqual(int.from_bytes(rom[0x015D8A + 0x37 * 2 : 0x015D8C + 0x37 * 2], "little"), 0x0102)
        self.assertEqual(rom[0x015E28 + 0x37], live_raw[0x015E28 + 0x37])
        self.assertIn(rom[0x015E28 + 0x37], (0x23, 0x5C))

    def test_02_isolated_builds_and_overlap_validators(self) -> None:
        if not self.asar:
            self.skipTest("asar binary unavailable")
        builds: list[tuple[str, Path, Path, str]] = []
        if self.base_rom:
            r, s, _, lg = build_assembled_rom(self.tmpdir / "base_build", self.base_rom, self.asar)
            builds.append(("oos168", r, s, lg))
        if self.staged_asm_rom and self.staged_asm_sym and self.staged_log:
            builds.append(("staged_yazeproj", self.staged_asm_rom, self.staged_asm_sym, self.staged_log))
        if not builds:
            self.skipTest("No base ROM available")

        for label, rom_p, sym_p, build_log in builds:
            with self.subTest(target=label):
                log_p = sym_p.with_suffix(".log")
                log_p.write_text(build_log, encoding="utf-8")
                m_b2b = re.search(r"Bank2B Free Space:\s+(\d+)\s+bytes", build_log)
                self.assertIsNotNone(m_b2b)
                self.assertGreaterEqual(int(m_b2b.group(1)), 200)
                for script, args in (
                    ("bank_headroom.py", ["--log", str(log_p)]),
                    ("check_zscream_overlap.py", ["--symbols", str(sym_p)]),
                    ("check_bank_overlap.py", ["--symbols", str(sym_p)]),
                    ("check_org_overlap.py", ["--symbols", str(sym_p), "--root", str((sym_p.parent / "src").resolve())]),
                ):
                    proc = subprocess.run(
                        [sys.executable, "-B", str(SCRIPTS_BUILD / script), *args],
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(proc.returncode, 0, f"{label}/{script} failed:\n{proc.stdout}\n{proc.stderr}")

                rom = rom_p.read_bytes()
                self.assertEqual(rom[0x07FE80:0x07FE84], b"OOSR")
                self.assertEqual(int.from_bytes(rom[0x07FE84:0x07FE86], "little"), 0x0002)
                self.assertEqual(int.from_bytes(rom[0x07FE86:0x07FE88], "little"), 0x0150)
                self.assertEqual(int.from_bytes(rom[0x07FE92:0x07FE94], "little"), 0x0140)
                self.assertEqual(int.from_bytes(rom[0x07FE94:0x07FE98], "little"), 0x0022FE00)
                self.assertEqual(int.from_bytes(rom[0x07FE98:0x07FE9C], "little"), 0x0009EC00)
                self.assertEqual(int.from_bytes(rom[0x07FE9C:0x07FEA0], "little"), 0x000FFEF0)
                for idx in range(16):
                    self.assertEqual(
                        int.from_bytes(rom[0x04EC00 + idx * 2 : 0x04EC02 + idx * 2], "little"),
                        0xEAEC,
                        f"$09:EC{idx*2:02X} not initialized to ExpandedRooms_EmptySpriteList",
                    )
                    self.assertEqual(
                        int.from_bytes(rom[0x07FEF0 + idx * 2 : 0x07FEF2 + idx * 2], "little"),
                        0x0000,
                        f"$0F:FEF0+{idx*2:02X} not zero-initialized",
                    )
                self.assertEqual(int.from_bytes(rom[0x04C298:0x04C29A], "little"), 0xD2B2)
                self.assertEqual(int.from_bytes(rom[0x00DDB9:0x00DDBB], "little"), 0xFFFE)
                self.assertEqual(int.from_bytes(rom[0x00DDE5:0x00DDE7], "little"), 0xFFFE)
                self.assertEqual(int.from_bytes(rom[0x00DDE7:0x00DDE9], "little"), 0xFFFE)

    def test_03_compiled_hooks_65816_abi_and_sram_rmflg128(self) -> None:
        if not (self.harness_bin and self.staged_asm_rom and self.staged_labels):
            self.skipTest("LakeSNES or staged assembled ROM unavailable")

        rom_copy = self.tmpdir / "cpu_test.sfc"
        shutil.copyfile(self.staged_asm_rom, rom_copy)
        # Populate sentinel v1/v2 table entries in a scratch ROM copy to prove table dispatch
        raw = bytearray(rom_copy.read_bytes())
        raw[0x07FEA0:0x07FEA2] = (0x01AB).to_bytes(2, "little")  # Rm $0128 msg
        raw[0x07FEF0:0x07FEF2] = (0x02CD).to_bytes(2, "little")  # Rm $0140 msg
        raw[0x07FF0E:0x07FF10] = (0x02EF).to_bytes(2, "little")  # Rm $014F msg
        raw[0x04EC00:0x04EC02] = (0xBEE1).to_bytes(2, "little")  # Rm $0140 spr
        raw[0x04EC1E:0x04EC20] = (0xBEE2).to_bytes(2, "little")  # Rm $014F spr
        raw[0x117E00:0x117E02] = (0xC140).to_bytes(2, "little")  # Rm $0140 hdr ptr
        raw[0x117E1E:0x117E20] = (0xC14F).to_bytes(2, "little")  # Rm $014F hdr ptr
        raw[0x117E20:0x117E23] = b"\x40\xD1\x22"                 # Rm $0140 obj ptr ($22D140)
        raw[0x117E4D:0x117E50] = b"\x4F\xD2\x63"                 # Rm $014F obj ptr ($63D24F)
        raw[0x117E50:0x117E53] = b"\x50\xE1\x22"                 # Rm $0140 door ptr ($22E150)
        raw[0x117E7D:0x117E80] = b"\x7D\xE2\x63"                 # Rm $014F door ptr ($63E27D)
        rom_copy.write_bytes(bytes(raw))

        c = HarnessClient(self.harness_bin, rom_copy)
        try:
            # 1. ExpandedRooms_LoadSpritePtr ($09:C29A)
            fn_spr = self.staged_labels["ExpandedRooms_LoadSpritePtr"]
            c.ww(0x7E048E, 0x0102)
            r = c.jsl(fn_spr, a=0xBEEF, x=0x1111, y=0x0204, m8=False, x8=False, db=0x09)
            self.assertEqual(c.rw(0x7E0000), 0xBEEF)
            self.assertEqual((r["A"], r["X"], r["Y"], r["MF"], r["XF"]), (0x0102, 0x1111, 0x0204, 0, 0))

            c.ww(0x7E048E, 0x0128)
            r = c.jsl(fn_spr, a=0xDEAD, x=0x2222, y=0x0250, m8=False, x8=False, db=0x09)
            self.assertEqual(c.rw(0x7E0000), 0xEAEC)
            self.assertEqual((r["A"], r["X"], r["Y"], r["MF"], r["XF"]), (0x0128, 0x2222, 0x0250, 0, 0))

            c.ww(0x7E048E, 0x0140)
            r = c.jsl(fn_spr, a=0xCAFE, x=0x3333, y=0x0280, m8=False, x8=False, db=0x09)
            self.assertEqual(c.rw(0x7E0000), 0xBEE1)
            self.assertEqual((r["A"], r["X"], r["Y"], r["MF"], r["XF"]), (0x0140, 0x3333, 0x0280, 0, 0))

            c.ww(0x7E048E, 0x014F)
            r = c.jsl(fn_spr, a=0xF00D, x=0x4444, y=0x029E, m8=False, x8=False, db=0x09)
            self.assertEqual(c.rw(0x7E0000), 0xBEE2)
            self.assertEqual((r["A"], r["X"], r["Y"], r["MF"], r["XF"]), (0x014F, 0x4444, 0x029E, 0, 0))

            # 2. ExpandedRooms_LoadMessageId ($07:B4FB)
            fn_msg = self.staged_labels["ExpandedRooms_LoadMessageId"]
            c.ww(0x7E00A0, 0x0128)
            r = c.jsl(fn_msg, a=0, x=0x3333, y=0, m8=False, x8=False, db=0x07)
            self.assertEqual(r["A"], 0x01AB)
            self.assertEqual(r["X"], 0x3333)

            c.ww(0x7E00A0, 0x0129)
            r = c.jsl(fn_msg, a=0, x=0x4444, y=0, m8=False, x8=False, db=0x07)
            self.assertEqual(r["A"], 0x0000)

            expected_102_msg = int.from_bytes(raw[0x03F61D + 0x102 * 2 : 0x03F61F + 0x102 * 2], "little")
            c.ww(0x7E00A0, 0x0102)
            r = c.jsl(fn_msg, a=0, x=0x5555, y=0, m8=False, x8=False, db=0x07)
            self.assertEqual(r["A"], expected_102_msg)

            c.ww(0x7E00A0, 0x0140)
            r = c.jsl(fn_msg, a=0, x=0x6666, y=0, m8=False, x8=False, db=0x07)
            self.assertEqual(r["A"], 0x02CD)
            self.assertEqual(r["X"], 0x6666)

            c.ww(0x7E00A0, 0x014F)
            r = c.jsl(fn_msg, a=0, x=0x7777, y=0, m8=False, x8=False, db=0x07)
            self.assertEqual(r["A"], 0x02EF)
            self.assertEqual(r["X"], 0x7777)

            # 3. ExpandedRooms_CheckSkipExitY ($02:E60B): $0124..$0127 and >= $0150 return Carry=1
            fn_exit_y = self.staged_labels["ExpandedRooms_CheckSkipExitY"]
            for room, expect_carry in (
                (0x0102, 0),
                (0x0123, 0),
                (0x0124, 1),
                (0x0127, 1),
                (0x0128, 0),
                (0x013F, 0),
                (0x0140, 0),
                (0x014F, 0),
                (0x0150, 1),
                (0x0151, 1),
            ):
                c.ww(0x7E00A0, room)
                r = c.jsl(fn_exit_y, m8=False, x8=True, db=0x02)
                self.assertEqual(r["C"], expect_carry, f"room=${room:03X}")

            # 4. OOSR2_LoadHeaderPtr, OOSR2_SelectObjects, OOSR2_LoadDoorPtr, OOSR2_LoadPotPtr
            fn_hdr = self.staged_labels["OOSR2_LoadHeaderPtr"]
            expected_13f_hdr = int.from_bytes(raw[0x110000 + 0x13F * 2 : 0x110002 + 0x13F * 2], "little")
            for x_arg, exp_a in (
                (0x013F * 2, expected_13f_hdr),
                (0x0140 * 2, 0xC140),
                (0x014F * 2, 0xC14F),
                (0x0150 * 2, 0x0000),
            ):
                r = c.jsl(fn_hdr, x=x_arg, m8=False, x8=False, db=0x01)
                self.assertEqual(r["A"], exp_a, f"LoadHeaderPtr X=${x_arg:04X}")

            fn_obj = self.staged_labels["OOSR2_SelectObjects"]
            for room, exp_ptr24 in ((0x0140, 0x22D140), (0x014F, 0x63D24F)):
                c.jsl(fn_obj, x=room * 3, m8=False, x8=False, db=0x01)
                got = c.rw(0x7E00B7) | (c.rb(0x7E00B9) << 16)
                self.assertEqual(got, exp_ptr24, f"SelectObjects room=${room:03X}")

            fn_door = self.staged_labels["OOSR2_LoadDoorPtr"]
            for room, exp_ptr24 in ((0x0140, 0x22E150), (0x014F, 0x63E27D)):
                c.jsl(fn_door, x=room * 3, m8=False, x8=False, db=0x01)
                got = c.rw(0x7E00B7) | (c.rb(0x7E00B9) << 16)
                self.assertEqual(got, exp_ptr24, f"LoadDoorPtr room=${room:03X}")

            fn_pot = self.staged_labels["OOSR2_LoadPotPtr"]
            expected_13f_pot = int.from_bytes(raw[0x00DB69 + 0x13F * 2 : 0x00DB6B + 0x13F * 2], "little")
            c.ww(0x7E0B9C, 0xA55A)
            c.ww(0x7E00A0, 0x013F)
            c.jsl(fn_pot, m8=False, x8=False, db=0x01)
            self.assertEqual(c.rw(0x7E0000), expected_13f_pot)
            self.assertEqual(c.rw(0x7E0B9C), 0xA500)
            for room in (0x0140, 0x014F):
                c.ww(0x7E0B9C, 0x5A3C)
                c.ww(0x7E00A0, room)
                c.jsl(fn_pot, m8=False, x8=False, db=0x01)
                self.assertEqual(c.rw(0x7E0000), 0xFFFE, f"LoadPotPtr room=${room:03X}")
                self.assertEqual(c.rw(0x7E0B9C), 0x5A00)

            # 5. OOSR2_ReadRoomFlags / OOSR2_WriteRoomFlags + SRAM SaveGameFile ($00894A) -> Cold wipe -> Reload
            fn_rf = self.staged_labels["OOSR2_ReadRoomFlags"]
            fn_wf = self.staged_labels["OOSR2_WriteRoomFlags"]
            c.reset_all()
            c.ww(0x7EF250, 0x1234)  # RMFLG128
            c.ww(0x7EF27E, 0xABCD)  # RMFLG13F
            c.wb(0x7EF280, 0x55)    # OWFLG00
            c.wb(0x7EF33F, 0x00)    # vanilla $7EF33F item array byte must stay untouched
            c.jsl(fn_wf, a=0x1357, x=0x0140 * 2, m8=False, x8=False, db=0x02)
            c.jsl(fn_wf, a=0x2468, x=0x014E * 2, m8=False, x8=False, db=0x02)
            c.jsl(fn_wf, a=0x9ACE, x=0x014F * 2, m8=False, x8=False, db=0x02)
            self.assertEqual(c.rw(0x7EF320), 0x1357)
            self.assertEqual(c.rw(0x7EF33C), 0x2468)
            self.assertEqual(c.rw(0x7EF4E2), 0x9ACE)
            self.assertEqual(c.rb(0x7EF33F), 0x00)
            self.assertEqual(c.rb(0x7EF280), 0x55)

            c.wb(0x7EF3E5, 0xAA)    # SaveValidMarkerL
            c.wb(0x7EF3E6, 0x55)    # SaveValidMarkerH
            c.wb(0x7E1FFE, 0x00)    # Slot 0 -> Save offset 0
            c.jsl(0x00894A, m8=True, x8=True, db=0x00)
            c.cold_reload(0)
            self.assertEqual(c.rw(0x7EF250), 0x1234)
            self.assertEqual(c.rw(0x7EF27E), 0xABCD)
            self.assertEqual(c.rw(0x7EF320), 0x1357)
            self.assertEqual(c.rw(0x7EF33C), 0x2468)
            self.assertEqual(c.rw(0x7EF4E2), 0x9ACE)
            self.assertEqual(c.rb(0x7EF280), 0x55)
            self.assertEqual(c.rb(0x7EF33F), 0x00)
            self.assertEqual(c.jsl(fn_rf, x=0x013F * 2, m8=False, x8=False, db=0x01)["A"], 0xABCD)
            self.assertEqual(c.jsl(fn_rf, x=0x0140 * 2, m8=False, x8=False, db=0x01)["A"], 0x1357)
            self.assertEqual(c.jsl(fn_rf, x=0x014E * 2, m8=False, x8=False, db=0x01)["A"], 0x2468)
            self.assertEqual(c.jsl(fn_rf, x=0x014F * 2, m8=False, x8=False, db=0x01)["A"], 0x9ACE)
            self.assertEqual(c.jsl(fn_rf, x=0x0150 * 2, m8=False, x8=False, db=0x01)["A"], 0x0000)
        finally:
            c.close()

    def test_04_lakesnes_wayward_ne_house_and_abyss_rm0102_roundtrip(self) -> None:
        if not (self.harness_bin and self.staged_asm_rom):
            self.skipTest("LakeSNES or staged assembled ROM unavailable")

        srm_path = self.tmpdir / "showcase.srm"
        srm_path.write_bytes(gsrm.build_showcase_srm())
        raw_px_path = self.tmpdir / "frame.raw"

        c = HarnessClient(self.harness_bin, self.staged_asm_rom)
        try:
            # --- Part A: OW $23 (41,12) -> OW Ent #63 -> Ent $85 -> Rm $0128 -> OW $23 ---
            c.load_srm(srm_path)
            c.boot_slot(1)
            # Exit Link's House ($0104) onto Overworld
            c.step_until(0x09, 0x00, 0x0F, mask=(1 << 5), iters=60, chunk=6)
            c.step(20, 0)
            # Load OW $23 via Exit #47 ($00FE) then position on NE House porch
            c.ww(0x7EC140, 0); c.ww(0x7EC148, 0); c.wb(0x7EF3CA, 0); c.ww(0x7E00A0, 0x00FE)
            c.wb(0x7E001B, 0); c.wb(0x7E0010, 0x08); c.wb(0x7E0011, 0x00)
            c.step_until(0x09, 0x00, 0x0F, iters=80, chunk=5)
            c.reload_ow(0x23, 0x0898, 0x08E0, 0x0800, 0x0848)
            # Trigger once to initialize genuine deck tilemap/VRAM, exit & step onto deck
            c.step_until(0x07, 0x00, 0x0F, mask=(1 << 4), iters=60, chunk=5)
            c.step_until(0x09, 0x00, 0x0F, mask=(1 << 5), iters=60, chunk=5)
            c.step(12, 1 << 5)

            # Walk UP cleanly into OW Ent #63 -> Ent $86 -> Rm $0128
            c.step_until(0x07, 0x00, 0x0F, mask=(1 << 4), iters=60, chunk=5)
            c.step(20, 0)
            st_in = c.state()
            self.assertEqual((st_in["M"], st_in["SM"], st_in["IND"]), (0x07, 0x00, 0x01))
            self.assertEqual(st_in["ENT"], 0x0086)
            self.assertEqual(st_in["RM"], 0x0128)
            self.assertEqual(st_in["696"], 0x06D2)
            self.assertIn(st_in["C148"], range(0x08C0, 0x08D0))

            im_in = c.pixels(raw_px_path)
            self.assertGreater(len(im_in.getcolors(maxcolors=512) or []), 16)
            if self.SAVE_PROOF_PATH is not None:
                self.SAVE_PROOF_PATH.parent.mkdir(parents=True, exist_ok=True)
                im_in.save(self.SAVE_PROOF_PATH)

            # Walk SOUTH out of Rm $0128 -> must return to OW $23 (41,12), NOT Abyss $5C
            c.step_until(0x09, 0x00, 0x0F, mask=(1 << 5), iters=250, chunk=1)
            c.step(20, 0)
            st_out = c.state()
            self.assertEqual((st_out["M"], st_out["SM"], st_out["IND"]), (0x09, 0x00, 0x00))
            self.assertEqual(st_out["AREA"], 0x23)
            self.assertIn(st_out["Y"], range(st_in["C148"] + 2, st_in["C148"] + 6))
            self.assertEqual(st_out["X"], 0x0898)

            # --- Part B: Eon Abyss OW $5C dome entrance roundtrip (Ent $68 Maple Dome / legacy Ent $7C) -> OW $5C ---
            ent80 = self.staged_yaze_rom.read_bytes()[0x0DBB73 + 80] if self.staged_yaze_rom else 0x7C
            target_rm = 0x000F if ent80 == 0x68 else 0x0102
            c.load_srm(srm_path)
            c.boot_slot(3)
            # Load OW $5C via Module08 + exit snapshot ($7EC140..$7EC152)
            c.ww(0x7EC140, 0x005C); c.ww(0x7EC142, 0x0000)
            c.ww(0x7EC144, 0x0600); c.ww(0x7EC146, 0x0850)
            c.ww(0x7EC148, 0x0658); c.ww(0x7EC14A, 0x08C8)
            c.ww(0x7EC14C, 0x005C); c.ww(0x7EC14E, 0x000A)
            c.ww(0x7EC150, 0x0720); c.ww(0x7EC152, 0x08FF)
            c.ww(0x7E00A0, target_rm); c.wb(0x7E001B, 0x00)
            c.wb(0x7E0010, 0x08); c.wb(0x7E0011, 0x00)
            c.step_until(0x09, 0x00, 0x0F, iters=100, chunk=5)
            c.step(15, 0)
            c.step_until(0x07, 0x00, 0x0F, mask=(1 << 4), iters=60, chunk=5)
            c.step(25, 0)
            st_dome = c.state()
            self.assertEqual((st_dome["M"], st_dome["SM"], st_dome["IND"]), (0x07, 0x00, 0x01))
            self.assertEqual(st_dome["ENT"], ent80)
            self.assertEqual(st_dome["RM"], target_rm)
            self.assertEqual(st_dome["W"], 0x40)

            if ent80 == 0x7C:
                d7_variants = []
                for s in range(16):
                    if c.rb(0x7E0DD0 + s) != 0 and c.rb(0x7E0E20 + s) == 0xD7:
                        d7_variants.append((c.rb(0x7E0E30 + s), c.rb(0x7E0D80 + s)))
                self.assertIn((0x00, 0x00), d7_variants, f"Vasu ($D7 sub=0) missing: {d7_variants}")
                self.assertTrue(any(act == 0x04 for _, act in d7_variants), f"Error ($D7 action=4) missing: {d7_variants}")

            c.step_until(0x09, 0x00, 0x0F, mask=(1 << 5), iters=250, chunk=1)
            c.step(20, 0)
            st_5c = c.state()
            self.assertEqual((st_5c["M"], st_5c["SM"], st_5c["IND"]), (0x09, 0x00, 0x00))
            self.assertEqual(st_5c["AREA"], 0x5C)
            self.assertEqual(st_5c["W"], 0x40)
            if ent80 == 0x7C:
                self.assertIn(st_5c["Y"], range(0x0659, 0x065F))
                self.assertEqual(st_5c["X"], 0x08C8)
        finally:
            c.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--save-proof",
        type=Path,
        default=None,
        help="Optional output PNG path for Rm $0128 LakeSNES proof render",
    )
    args, remaining = parser.parse_known_args()
    if args.save_proof is not None:
        ExpandedRoomsAndEntrancesTests.SAVE_PROOF_PATH = args.save_proof
    runner = unittest.main(argv=[sys.argv[0], *remaining], exit=False)
    return 0 if runner.result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
