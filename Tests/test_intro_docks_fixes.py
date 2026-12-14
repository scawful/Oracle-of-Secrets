#!/usr/bin/env python3
"""Compiled 65816 + LakeSNES PPU regression suite for Wave 3 Intro & Docks fixes.

Covers:
  1. Bug 1 — Impa (`Sprites/NPCs/impa.asm` + `spr64`): reverted to OBJ4 (`pal=4`,
     `$09A8FA=$04`, `$0DB359+$76=$49`, `$1BD264`/`$1BD2DC` untouched at `$14A5`) so
     SNES `$2131` CGADSUB rain color math blends Impa Follower (`$01`) & NPC (`$76`).
  2. Bug 2 — Intro Farore (`OW $2A`, `Spr $73`): renders cleanly when Wayward
     travel skips `GameState < 2`.
  3. Bug 3 — Intro Stalfos (`OW $23`, `$3F` & `$42`): Slot 1 stays `$0D` (`$80`
     TutorialGuard) with `Slot1_ActiveOwner == 0` when Wayward skips `GameState < 2`.
  4. Bug 4 — Kalyxo Docks (`OW $30/$31`): `Sprites/NPCs/ferryman.asm` 4x4-block
     `$7FDF80` cell indexing + `sprSet $3C` (`[$4B,$57,$62,$56]` -> global
     `[$BE,$CA,$D5,$C9]`) via `Scripts/Proposals/stage_intro_docks_fixes.py`,
     plus `$32 -> $31` scroll transition and dry-run/protected-path guards.
"""
from __future__ import annotations

import ctypes as C
import hashlib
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
MAIN_CHECKOUT = Path("/Users/scawful/src/hobby/oracle-of-secrets")
LIVE_YAZE_DIR = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj")
DEFAULT_LAKESNES = Path("/Users/scawful/src/hobby/lakesnes")
DEFAULT_ASAR = Path("/Users/scawful/src/third_party/asar-repo/build/asar/bin/asar")

sys.path.insert(0, str(REPO_ROOT / "Scripts" / "Proposals"))
sys.path.insert(0, str(REPO_ROOT / "Scripts" / "Tools"))
import scene_intent_common as sic  # noqa: E402
import stage_intro_docks_fixes as sidf  # noqa: E402
sys.path.insert(0, str(REPO_ROOT / "Tests"))
import test_oosx_stage_a_expansion as oosx_t  # noqa: E402


CPU_SHIM_C = r"""
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "snes/snes.h"
#include "snes/cpu.h"
#include "snes/cart.h"

static Snes* g_snes = NULL;

static int run_jsl(uint32_t target24, uint16_t a, uint16_t x, uint16_t y,
                   bool m8, bool x8, uint8_t db, int max_steps) {
  uint32_t stub = 0x001F00;
  snes_write(g_snes, stub + 0, 0x22);
  snes_write(g_snes, stub + 1, target24 & 0xFF);
  snes_write(g_snes, stub + 2, (target24 >> 8) & 0xFF);
  snes_write(g_snes, stub + 3, (target24 >> 16) & 0xFF);
  snes_write(g_snes, stub + 4, 0xDB);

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

int main(int argc, char** argv) {
  if (argc < 2) return 2;
  FILE* rf = fopen(argv[1], "rb");
  if (!rf) return 2;
  fseek(rf, 0, SEEK_END);
  long rlen = ftell(rf);
  fseek(rf, 0, SEEK_SET);
  uint8_t* rdata = (uint8_t*)malloc((size_t)rlen);
  if (fread(rdata, 1, (size_t)rlen, rf) != (size_t)rlen) return 2;
  fclose(rf);

  g_snes = snes_init();
  if (!snes_loadRom(g_snes, rdata, (int)rlen)) return 2;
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
    } else if (strcmp(cmd, "WB") == 0) {
      unsigned int adr, val;
      sscanf(line, "%*s %x %x", &adr, &val);
      snes_write(g_snes, adr, (uint8_t)val);
    } else if (strcmp(cmd, "WW") == 0) {
      unsigned int adr, val;
      sscanf(line, "%*s %x %x", &adr, &val);
      snes_write(g_snes, adr, (uint8_t)(val & 0xFF));
      snes_write(g_snes, adr + 1, (uint8_t)((val >> 8) & 0xFF));
    } else if (strcmp(cmd, "RB") == 0) {
      unsigned int adr;
      sscanf(line, "%*s %x", &adr);
      printf("VAL %02X\n", snes_read(g_snes, adr));
    } else if (strcmp(cmd, "JSL") == 0) {
      unsigned int target, a, x, y, m8, x8, db, max_steps;
      sscanf(line, "%*s %x %x %x %x %u %u %x %u",
             &target, &a, &x, &y, &m8, &x8, &db, &max_steps);
      int rc = run_jsl(target, (uint16_t)a, (uint16_t)x, (uint16_t)y,
                       m8 != 0, x8 != 0, (uint8_t)db, (int)max_steps);
      Cpu* c = g_snes->cpu;
      printf("RET %d A=%04X X=%04X Y=%04X C=%d\n",
             rc, c->a, c->x, c->y, c->c ? 1 : 0);
    }
    fflush(stdout);
  }
  snes_free(g_snes);
  return 0;
}
"""

PPU_SHIM_C = r"""
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <stdbool.h>
#include "snes.h"

typedef struct {
  Snes* snes;
  uint8_t pixels[512 * 4 * 480];
} LsCtx;

typedef struct {
  uint8_t forcedBlank;
  uint8_t brightness;
  uint8_t tm;
  uint8_t ts;
  uint8_t cgwsel;
  uint8_t cgadsub;
} LsPpuState;

LsCtx* ls_create(const uint8_t* rom, int rom_len) {
  LsCtx* ctx = (LsCtx*)calloc(1, sizeof(LsCtx));
  ctx->snes = snes_init();
  snes_setPixelFormat(ctx->snes, pixelFormatXRGB);
  if (!snes_loadRom(ctx->snes, rom, rom_len)) {
    snes_free(ctx->snes);
    free(ctx);
    return NULL;
  }
  return ctx;
}

void ls_destroy(LsCtx* ctx) {
  if (!ctx) return;
  snes_free(ctx->snes);
  free(ctx);
}

void ls_set_button(LsCtx* ctx, int btn, int pressed) {
  snes_setButtonState(ctx->snes, 1, btn, pressed != 0);
}

void ls_run_frame(LsCtx* ctx) {
  snes_runFrame(ctx->snes);
}

void ls_render_frame(LsCtx* ctx, uint8_t* out_rgb) {
  snes_setPixels(ctx->snes, ctx->pixels);
  for (int y = 0; y < 224; y++) {
    int src_row = y * 2 + 16;
    const uint8_t* row = &ctx->pixels[src_row * 2048];
    uint8_t* dst = &out_rgb[y * 256 * 3];
    for (int x = 0; x < 256; x++) {
      const uint8_t* p = &row[x * 8];
      dst[x * 3 + 0] = p[2];
      dst[x * 3 + 1] = p[1];
      dst[x * 3 + 2] = p[0];
    }
  }
}

uint8_t ls_read_wram(LsCtx* ctx, uint32_t addr24) {
  return ctx->snes->ram[addr24 & 0x1FFFF];
}

void ls_write_wram(LsCtx* ctx, uint32_t addr24, uint8_t val) {
  ctx->snes->ram[addr24 & 0x1FFFF] = val;
}

uint16_t ls_read_cgram_word(LsCtx* ctx, uint8_t idx) {
  return ctx->snes->ppu->cgram[idx];
}

void ls_read_oam(LsCtx* ctx, uint16_t* oam_out, uint8_t* high_out) {
  memcpy(oam_out, ctx->snes->ppu->oam, 0x100 * sizeof(uint16_t));
  memcpy(high_out, ctx->snes->ppu->highOam, 0x20);
}

void ls_get_ppu_state(LsCtx* ctx, LsPpuState* out) {
  Ppu* p = ctx->snes->ppu;
  out->forcedBlank = p->forcedBlank ? 1 : 0;
  out->brightness = p->brightness;
  uint8_t tm = 0, ts = 0;
  for (int i = 0; i < 5; i++) {
    if (p->layer[i].mainScreenEnabled) tm |= (1 << i);
    if (p->layer[i].subScreenEnabled) ts |= (1 << i);
  }
  out->tm = tm;
  out->ts = ts;
  out->cgwsel = (p->clipMode << 6) | (p->preventMathMode << 4) | (p->addSubscreen ? 2 : 0) | (p->directColor ? 1 : 0);
  uint8_t cgad = (p->subtractColor ? 0x80 : 0) | (p->halfColor ? 0x40 : 0);
  for (int i = 0; i < 6; i++) {
    if (p->mathEnabled[i]) cgad |= (1 << i);
  }
  out->cgadsub = cgad;
}
"""


# Items/all_items.asm "Bank2B Free Space" must not drop below this.
BANK2B_FREE_FLOOR = 1388

class LsPpuState(C.Structure):
    _fields_ = [
        ("forcedBlank", C.c_uint8),
        ("brightness", C.c_uint8),
        ("tm", C.c_uint8),
        ("ts", C.c_uint8),
        ("cgwsel", C.c_uint8),
        ("cgadsub", C.c_uint8),
    ]


BTN = {"Start": 3, "Up": 4, "Down": 5, "Left": 6, "Right": 7, "A": 8}


def find_asar() -> Path | None:
    for cand in (
        Path(os.environ.get("ASAR_BIN", "")) if os.environ.get("ASAR_BIN") else None,
        DEFAULT_ASAR,
        Path(shutil.which("asar")) if shutil.which("asar") else None,
    ):
        if cand and cand.is_file():
            return cand
    return None


def find_base_rom() -> Path | None:
    for cand in (
        Path(os.environ.get("OOS_BASE_ROM", "")) if os.environ.get("OOS_BASE_ROM") else None,
        REPO_ROOT / "Roms" / "oos168.sfc",
        REPO_ROOT.parent / "oracle-of-secrets" / "Roms" / "oos168.sfc",
        REPO_ROOT.parent.parent / "oracle-of-secrets" / "Roms" / "oos168.sfc",
        MAIN_CHECKOUT / "Roms" / "oos168.sfc",
    ):
        if cand and cand.is_file():
            return cand
    return None


def parse_wla_labels(sym_path: Path) -> dict[str, int]:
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


def clone_worktree_to(dst: Path):
    """Clone tracked HEAD + current dirty/untracked worktree files into `dst` without touching REPO_ROOT."""
    dst.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(["git", "-C", str(REPO_ROOT), "archive", "HEAD"], stdout=subprocess.PIPE, check=True)
    subprocess.run(["tar", "-x", "-C", str(dst)], input=proc.stdout, check=True)
    st = subprocess.check_output(["git", "-C", str(REPO_ROOT), "status", "--porcelain"], text=True)
    for line in st.splitlines():
        status = line[:2]
        rel = line[3:].split(" -> ")[-1].strip()
        target = dst / rel
        if status.strip().startswith("D"):
            if target.exists():
                target.unlink()
            continue
        src = REPO_ROOT / rel
        if src.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)


def build_isolated_worktree_rom(
    tmp_dir: Path,
    base_rom: Path,
    asar: Path,
    name: str,
    *,
    with_yaze_ctx: bool = False,
    patch_wayward_gs2_guard: bool = False,
    stage_sprset_3c: bool = True,
) -> tuple[Path, Path, dict[str, int], str]:
    if (
        not with_yaze_ctx
        and not patch_wayward_gs2_guard
        and oosx_t._detect_native_ow_revision(base_rom) == 5
    ):
        # Revision5 base (Roms/oos168.sfc since 2026-12-06) without the live
        # project: the ordinary native-overworld stage below refuses it
        # (lyra_native_loaders.py "Ordinary Build requires the installed
        # revision3 or revision4 special-overworld format"). With no source
        # patch the workspace equals the checkout, so build through the shared
        # harness, which binds a .yazeproj copy, passes
        # --experimental-page-tile16 and rebinds the night rosters like a Yaze
        # Build (row 573, d5fa38ade; as 2b98c09d6/9bcbb406d).
        out_rom = tmp_dir / f"{name}.sfc"
        out_sym = tmp_dir / f"{name}.sym"
        log, _shadow, shadow_td = oosx_t._shadow_assemble(
            base_rom, out_rom, out_sym, str(asar), None
        )
        shadow_td.cleanup()
        if stage_sprset_3c:
            staged = sidf.plan_or_stage(
                out_rom, stage_dir=tmp_dir / f"stage_{name}", output_name=f"{name}_staged.sfc", overwrite=True
            )
            out_rom = Path(staged["staged"])
        return out_rom, out_sym, parse_wla_labels(out_sym), log

    ws = (tmp_dir / f"ws_{name}").resolve()
    clone_worktree_to(ws)
    if patch_wayward_gs2_guard:
        wv_path = ws / "Sprites" / "NPCs" / "wayward_villager.asm"
        wv = wv_path.read_text()
        idx = wv.find("WaywardTravel_Tick:")
        brace = wv.find("{", idx)
        assert idx != -1 and brace != -1
        wv = wv[: brace + 1] + "\n  LDA.l GameState : CMP.b #$02 : BCS + : RTL : +\n" + wv[brace + 1 :]
        wv_path.write_text(wv)

    (ws / ".cache").mkdir(exist_ok=True)
    (ws / "Roms").mkdir(exist_ok=True)
    out_rom = tmp_dir / f"{name}.sfc"
    out_sym = tmp_dir / f"{name}.sym"

    z3ed = shutil.which("z3ed") or str(Path.home() / ".local" / "bin" / "z3ed")
    proj_copy = None
    lyra_rom = base_rom
    lyra_cmd = [
        sys.executable, str(ws / "Scripts" / "Build" / "lyra_native_loaders.py"),
        "--rom", str(lyra_rom),
        "--constants", str(ws / ".cache" / "special_overworld_reader_constants.asm"),
        "--build-cache", str(ws / ".cache"),
    ]
    if with_yaze_ctx and (LIVE_YAZE_DIR / "project.yaze").is_file() and (LIVE_YAZE_DIR / "rom").is_file():
        proj_copy = (tmp_dir / f"proj_{name}").resolve()
        proj_copy.mkdir(parents=True, exist_ok=True)
        sha = hashlib.sha1((ws / "Data" / "graphics" / "source_sprite_sheets.json").read_bytes()).hexdigest()
        ptxt = (LIVE_YAZE_DIR / "project.yaze").read_text(errors="replace")
        ptxt = ptxt.replace("../../../../src/hobby/oracle-of-secrets", str(ws))
        ptxt = ptxt.replace("Data/graphics/d4_zora_sprite_sheets.json", "Data/graphics/source_sprite_sheets.json")
        ptxt = ptxt.replace("ec8bb9e3fbc5320b8ebdd98df972a42606c07a8c", sha)
        (proj_copy / "project.yaze").write_text(ptxt)
        shutil.copy2(LIVE_YAZE_DIR / "rom", proj_copy / "rom")
        for sib in LIVE_YAZE_DIR.iterdir():
            if sib.name not in ("project.yaze", "rom", ".git", ".cache"):
                (proj_copy / sib.name).symlink_to(sib.resolve())
        lyra_rom = proj_copy / "rom"
        lyra_cmd[lyra_cmd.index("--rom") + 1] = str(lyra_rom)
        lyra_cmd.extend(["--experimental-page-tile16", "--project-context", str(proj_copy / "project.yaze")])
    if Path(z3ed).is_file():
        lyra_cmd.extend(["--z3ed", z3ed])
    subprocess.run(lyra_cmd, cwd=ws, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    shutil.copy2(base_rom, out_rom)
    d4_cmd = [
        sys.executable, str(ws / "Scripts" / "Rooms" / "d4_water_rooms.py"),
        "--derive-saved", "--root", str(ws),
        "--source", str(out_rom), "--output", str(ws / "Dungeons" / "generated"),
    ]
    if Path(z3ed).is_file():
        d4_cmd.extend(["--z3ed", z3ed])
    subprocess.run(d4_cmd, cwd=ws, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    r_asar = subprocess.run(
        [str(asar), "--no-title-check", "--symbols=wla", f"--symbols-path={out_sym}", "Oracle_main.asm", str(out_rom)],
        cwd=ws, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    if r_asar.returncode != 0:
        raise RuntimeError(f"asar failed:\n{r_asar.stdout}\n{r_asar.stderr}")

    if (ws / ".cache" / "special_overworld_native_source.json").is_file():
        seal_cmd = [
            sys.executable, str(ws / "Scripts" / "Build" / "lyra_native_loaders.py"),
            "--rom", str(base_rom), "--seal-compiled", str(out_rom), "--symbols", str(out_sym),
            "--build-cache", str(ws / ".cache"),
        ]
        if proj_copy is not None:
            seal_cmd.extend(["--experimental-page-tile16", "--project-context", str(proj_copy / "project.yaze")])
        if Path(z3ed).is_file():
            seal_cmd.extend(["--z3ed", z3ed])
        subprocess.run(seal_cmd, cwd=ws, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if (ws / ".cache" / "binaries" / "special-overworld-directory.bin").is_file():
            shutil.copy2(base_rom, out_rom)
            r_asar2 = subprocess.run(
                [str(asar), "--no-title-check", "--symbols=wla", f"--symbols-path={out_sym}", "Oracle_main.asm", str(out_rom)],
                cwd=ws, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            if r_asar2.returncode != 0:
                raise RuntimeError(f"asar2 failed:\n{r_asar2.stdout}\n{r_asar2.stderr}")
            r_asar = r_asar2

    if stage_sprset_3c:
        staged = sidf.plan_or_stage(
            out_rom, stage_dir=tmp_dir / f"stage_{name}", output_name=f"{name}_staged.sfc", overwrite=True
        )
        out_rom = Path(staged["staged"])

    return out_rom, out_sym, parse_wla_labels(out_sym), r_asar.stdout + "\n" + r_asar.stderr


class CpuClient:
    def __init__(self, bin_path: Path, rom_path: Path):
        self.proc = subprocess.Popen(
            [str(bin_path), str(rom_path)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1,
        )
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError("CPU harness exited before READY")
            if line.strip() == "READY":
                break

    def close(self):
        try:
            if self.proc.poll() is None:
                try:
                    self.proc.stdin.write("QUIT\n")
                    self.proc.stdin.flush()
                    self.proc.wait(timeout=3)
                except Exception:
                    self.proc.kill()
                    self.proc.wait()
        finally:
            for s in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
                if s is not None:
                    try:
                        s.close()
                    except Exception:
                        pass

    def reset_wram(self):
        self.proc.stdin.write("RESET_WRAM\n")
        self.proc.stdin.flush()

    def wb(self, addr: int, val: int):
        self.proc.stdin.write(f"WB {addr:06X} {val & 0xFF:02X}\n")
        self.proc.stdin.flush()

    def ww(self, addr: int, val: int):
        self.proc.stdin.write(f"WW {addr:06X} {val & 0xFFFF:04X}\n")
        self.proc.stdin.flush()

    def rb(self, addr: int) -> int:
        self.proc.stdin.write(f"RB {addr:06X}\n")
        self.proc.stdin.flush()
        resp = self.proc.stdout.readline().strip()
        assert resp.startswith("VAL "), resp
        return int(resp.split()[1], 16)

    def jsl(self, target: int, a: int = 0, x: int = 0, y: int = 0, m8: bool = True, x8: bool = True, max_steps: int = 200000) -> dict[str, int]:
        self.proc.stdin.write(f"JSL {target:06X} {a:04X} {x:04X} {y:04X} {1 if m8 else 0} {1 if x8 else 0} {(target >> 16) & 0xFF:02X} {max_steps}\n")
        self.proc.stdin.flush()
        resp = self.proc.stdout.readline().strip()
        m = re.match(r"^RET\s+(-?\d+)\s+A=([0-9A-Fa-f]+)\s+X=([0-9A-Fa-f]+)\s+Y=([0-9A-Fa-f]+)\s+C=(\d+)", resp)
        assert m, f"Unexpected JSL response: {resp}"
        rc = int(m.group(1))
        assert rc == 0, f"JSL ${target:06X} timed out"
        return {"A": int(m.group(2), 16), "X": int(m.group(3), 16), "Y": int(m.group(4), 16), "C": int(m.group(5))}


class PpuRunner:
    def __init__(self, lib, rom_bytes: bytes):
        self.lib = lib
        self._buf = (C.c_uint8 * len(rom_bytes)).from_buffer_copy(rom_bytes)
        self.ctx = lib.ls_create(C.cast(self._buf, C.c_void_p), len(rom_bytes))
        assert self.ctx

    def close(self):
        if self.ctx:
            self.lib.ls_destroy(self.ctx)
            self.ctx = None

    def r8(self, addr: int) -> int:
        return self.lib.ls_read_wram(self.ctx, addr)

    def r16(self, addr: int) -> int:
        return self.r8(addr) | (self.r8(addr + 1) << 8)

    def w8(self, addr: int, val: int):
        self.lib.ls_write_wram(self.ctx, addr, val & 0xFF)

    def w16(self, addr: int, val: int):
        self.w8(addr, val & 0xFF)
        self.w8(addr + 1, (val >> 8) & 0xFF)

    def step(self, n: int = 1, buttons: list[str] | None = None):
        if buttons:
            for b in buttons:
                self.lib.ls_set_button(self.ctx, BTN[b], 1)
        for _ in range(n):
            self.lib.ls_run_frame(self.ctx)
        if buttons:
            for b in buttons:
                self.lib.ls_set_button(self.ctx, BTN[b], 0)

    def tap(self, btn: str, hold: int = 4, settle: int = 10):
        self.step(2)
        self.step(hold, [btn])
        self.step(settle)

    def until(self, pred, max_frames: int = 1500, step: int = 4) -> bool:
        for _ in range(0, max_frames, step):
            if pred():
                return True
            self.step(step)
        return pred()

    def dismiss_dialog(self):
        for _ in range(40):
            if self.r8(0x7E0010) == 0x0E:
                self.tap("A", 4, 12)
            elif self.r8(0x7E0010) in (0x09, 0x0B) and self.r8(0x7E0011) == 0 and self.r8(0x7E0013) == 0x0F:
                self.step(6)
                if self.r8(0x7E0010) == 0x09:
                    return
            else:
                self.step(6)

    def boot_new_game(self):
        assert self.until(lambda: (self.r8(0x7E0010), self.r8(0x7E0011)) == (0x00, 0x08), 1800, 8)
        self.tap("Start", 4, 16)
        self.until(lambda: self.r8(0x7E0010) == 0x01 and self.r8(0x7E0011) >= 0x05, 400, 4)
        self.tap("A", 4, 24)
        for _ in range(90):
            m, s = self.r8(0x7E0010), self.r8(0x7E0011)
            if m == 0x07 and s == 0 and self.r8(0x7E0013) == 0x0F:
                break
            if m == 0x01:
                self.tap("Start", 4, 20)
            elif m == 0x04:
                self.tap("A", 4, 10)
                self.tap("Start", 4, 12)
            elif m in (0x0D, 0x0C, 0x0E, 0x14, 0x17, 0x19):
                self.tap("Start", 4, 8)
                self.tap("A", 4, 8)
            else:
                self.step(16)
        assert self.until(lambda: self.r8(0x7E0010) in (0x07, 0x09) and self.r8(0x7E0011) == 0 and self.r8(0x7E0013) == 0x0F, 900, 4)
        self.w8(0x7EF36C, 0x18)
        self.w8(0x7EF36D, 0x18)
        self.w8(0x7EF39E, 0x02)
        self.w8(0x7EF3C6, 0x90)
        self.w8(0x7EF30F, 0x01)
        # Step outside house once so intro dialog finishes cleanly
        self.w16(0x7E00A0, 0x0104)
        for a in (0x7E010A, 0x7E04AA, 0x7E009B, 0x7E0011, 0x7E00B0):
            self.w8(a, 0)
        self.w8(0x7E0013, 0x80)
        self.w8(0x7E0010, 0x08)
        assert self.until(lambda: self.r8(0x7E0010) in (0x09, 0x0B, 0x0E) and self.r8(0x7E0013) == 0x0F, 900, 2)
        self.dismiss_dialog()

    def native_ow_warp(self, rom_bytes: bytes, area: int, lx: int, ly: int, gs: int | None = None):
        parent = sic.area_parent_id(rom_bytes, area)
        sz = rom_bytes[0x1788D + parent]
        par_x = (parent & 7) * 512
        par_y = (parent >> 3) * 512
        w = 1024 if sz in (1, 2) else 512
        h = 1024 if sz in (1, 3) else 512
        max_sx = par_x + w - 256
        max_sy = par_y + h - 224
        x, y = par_x + lx, par_y + ly
        sx = max(par_x, min(max_sx, x - 0x78))
        sy = max(par_y, min(max_sy, y - 0x50))
        tm_origin = (((sy - par_y) & 0xFFF0) << 3) | (((sx - par_x) & 0xFFF0) >> 3)

        self.w16(0x7EC140, area)
        self.w16(0x7EC142, 0x0016)
        self.w16(0x7EC144, sy)
        self.w16(0x7EC146, sx)
        self.w16(0x7EC148, y)
        self.w16(0x7EC14A, x)
        self.w16(0x7EC14C, parent)
        self.w16(0x7EC14E, tm_origin)
        self.w16(0x7EC150, y + 0x1F)
        self.w16(0x7EC152, x + 0x07)
        self.w16(0x7EC154, par_y)
        self.w16(0x7EC156, max_sy)
        self.w16(0x7EC158, par_x)
        self.w16(0x7EC15A, max_sx)
        self.w16(0x7EC15C, par_y)
        self.w16(0x7EC15E, max_sy)
        self.w16(0x7EC160, par_x)
        self.w16(0x7EC162, max_sx)
        self.w16(0x7EC164, 0x2000)
        for addr in range(0x7EC166, 0x7EC172, 2):
            self.w16(addr, 0)

        self.w16(0x7E0696, 0)
        self.w16(0x7E0698, 0)
        self.w16(0x7E00A0, 0x0151)
        self.w16(0x7E010A, 0)
        self.w16(0x7E04AA, 0)
        self.w16(0x7E0FFF, 0)
        self.w8(0x7EF3CA, 0)
        if gs is not None:
            self.w8(0x7EF3C5, gs)
        for addr in (0x7E03F0, 0x7E003A, 0x7E0300, 0x7E0301, 0x7E037A, 0x7E005D, 0x7E03EF, 0x7E02E4, 0x7E00B0, 0x7E0011, 0x7E009B):
            self.w8(addr, 0)
        self.w8(0x7E0013, 0x80)
        self.w8(0x7E0010, 0x08)
        assert self.until(lambda: self.r8(0x7E0010) in (0x09, 0x0B, 0x0E) and self.r8(0x7E0013) == 0x0F, 900, 2)
        self.dismiss_dialog()
        assert self.r8(0x7E0010) in (0x09, 0x0B)

    def read_visible_oam(self) -> list[dict[str, int]]:
        oam = (C.c_uint16 * 256)()
        hi = (C.c_uint8 * 32)()
        self.lib.ls_read_oam(self.ctx, C.cast(oam, C.c_void_p), C.cast(hi, C.c_void_p))
        entries = []
        for i in range(128):
            w0, w1 = oam[i * 2], oam[i * 2 + 1]
            y = (w0 >> 8) & 0xFF
            if 0 <= y < 224:
                x_lo = w0 & 0xFF
                attr = (w1 >> 8) & 0xFF
                hb = (hi[i >> 2] >> ((i & 3) * 2)) & 0x3
                x = x_lo - 256 if (hb & 1) else x_lo
                entries.append({
                    "i": i, "x": x, "y": y, "tile": w1 & 0xFF,
                    "page": attr & 1, "pal": (attr >> 1) & 7, "sz": 16 if (hb & 2) else 8,
                })
        return entries

    def ppu_state(self) -> LsPpuState:
        st = LsPpuState()
        self.lib.ls_get_ppu_state(self.ctx, C.byref(st))
        return st

    def render_rgb(self) -> bytes:
        rgb = (C.c_uint8 * (256 * 224 * 3))()
        self.lib.ls_render_frame(self.ctx, C.cast(rgb, C.c_void_p))
        return bytes(rgb)


class TestIntroDocksFixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asar = find_asar()
        cls.base_rom = find_base_rom()
        cls.lakesnes = DEFAULT_LAKESNES if (DEFAULT_LAKESNES / "snes").is_dir() else None
        if cls.asar is None or cls.base_rom is None or cls.lakesnes is None:
            raise unittest.SkipTest("Missing asar, oos168.sfc, or lakesnes C sources")

        cls._tmpdir_obj = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls._tmpdir_obj.name)

        # 1. Pure worktree ROM (matches `Oracle_main.asm` + `impa.asm` + `spr64` + `ferryman.asm`)
        cls.rom_wt, cls.sym_wt, cls.labels_wt, cls.log_wt = build_isolated_worktree_rom(
            cls.tmp, cls.base_rom, cls.asar, "worktree", with_yaze_ctx=False, stage_sprset_3c=True,
        )
        cls.bytes_wt = cls.rom_wt.read_bytes()

        # 2. Combined Wayward GS<2 guard + worktree fixes (for Intro Farore & Intro Stalfos PPU proof)
        has_yaze = (LIVE_YAZE_DIR / "rom").is_file() and (LIVE_YAZE_DIR / "project.yaze").is_file()
        ref_rom = (LIVE_YAZE_DIR / "rom") if has_yaze else cls.base_rom
        cls.rom_comb, cls.sym_comb, cls.labels_comb, _ = build_isolated_worktree_rom(
            cls.tmp, ref_rom, cls.asar, "combined",
            with_yaze_ctx=has_yaze, patch_wayward_gs2_guard=True, stage_sprset_3c=True,
        )
        cls.bytes_comb = cls.rom_comb.read_bytes()

        # Compile CPU + PPU LakeSNES harnesses
        sources = sorted((cls.lakesnes / "snes").glob("*.c"))
        cpu_c = cls.tmp / "cpu_shim.c"
        cpu_c.write_text(CPU_SHIM_C)
        cls.cpu_bin = cls.tmp / "cpu_harness"
        subprocess.run(
            ["cc", "-O2", f"-I{cls.lakesnes}", str(cpu_c), *[str(s) for s in sources], "-o", str(cls.cpu_bin)],
            check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )

        ppu_c = cls.tmp / "ppu_shim.c"
        ppu_c.write_text(PPU_SHIM_C)
        ppu_so = cls.tmp / "liblakesnes_ppu.dylib"
        subprocess.run(
            ["cc", "-shared", "-fPIC", "-O2", f"-I{cls.lakesnes / 'snes'}", str(ppu_c), *[str(s) for s in sources], "-o", str(ppu_so)],
            check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        lib = C.CDLL(str(ppu_so))
        lib.ls_create.argtypes = [C.c_void_p, C.c_int]
        lib.ls_create.restype = C.c_void_p
        lib.ls_destroy.argtypes = [C.c_void_p]
        lib.ls_set_button.argtypes = [C.c_void_p, C.c_int, C.c_int]
        lib.ls_run_frame.argtypes = [C.c_void_p]
        lib.ls_render_frame.argtypes = [C.c_void_p, C.c_void_p]
        lib.ls_read_wram.argtypes = [C.c_void_p, C.c_uint32]
        lib.ls_read_wram.restype = C.c_uint8
        lib.ls_write_wram.argtypes = [C.c_void_p, C.c_uint32, C.c_uint8]
        lib.ls_read_cgram_word.argtypes = [C.c_void_p, C.c_uint8]
        lib.ls_read_cgram_word.restype = C.c_uint16
        lib.ls_read_oam.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p]
        lib.ls_get_ppu_state.argtypes = [C.c_void_p, C.POINTER(LsPpuState)]
        cls.ppu_lib = lib

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "_tmpdir_obj"):
            cls._tmpdir_obj.cleanup()

    def test_01_bank_headroom_and_clean_allocations(self):
        m2b = re.search(r"Bank2B Free Space:\s+(\d+)\s+bytes", self.log_wt)
        self.assertIsNotNone(m2b, "Missing Bank2B Free Space line")
        # Regression floor: master beefc496 measures 1388 B free (was 516 B at 9846d8ac).
        self.assertGreaterEqual(int(m2b.group(1)), BANK2B_FREE_FLOOR, "Bank $2B free space shrank")
        # Verify Bank $69 $698800..$69BFFF wasn't consumed unnecessarily (all base ROM zeros/pad)
        self.assertNotIn("Impa_ConvertFollowerGfx", self.labels_wt)
        # Verify Impa $01/$76 OBJ4 bytes & untouched OBJ3B entries ($14A5) in pure worktree build
        pc = lambda s: ((s >> 16) & 0x7F) * 0x8000 + (s & 0x7FFF)
        self.assertEqual(self.bytes_wt[pc(0x09A8FA)], 0x04)
        self.assertEqual(self.bytes_wt[pc(0x0DB359 + 0x76)], 0x49)
        self.assertEqual(int.from_bytes(self.bytes_wt[pc(0x1BD264) : pc(0x1BD264) + 2], "little"), 0x14A5)
        self.assertEqual(int.from_bytes(self.bytes_wt[pc(0x1BD2DC) : pc(0x1BD2DC) + 2], "little"), 0x14A5)

    def test_02_impa_spr64_reverted_and_blends_under_storm_rain(self):
        rel = "Core/Generated/source_sprite_sheets/sheets/spr64.bin"
        self.assertEqual((REPO_ROOT / rel).stat().st_size, 629, f"{rel} should be 629 B identity sheet")
        jrel = "Data/graphics/source_sprite_sheets.json"
        data = json.loads((REPO_ROOT / jrel).read_text())
        sheets = data["sheets"]
        entry64 = next(e for e in sheets if e.get("sprite_sheet") == "0x64")
        self.assertTrue(entry64.get("identity"), f"{jrel} 0x64 must be identity override")
        for gid in ("0xE6", "0xE9", "0xFA", "0xFB"):
            self.assertTrue(any(e.get("global_sheet") == gid for e in sheets), f"{jrel} lost global {gid}")
        self.assertTrue(any(e.get("sprite_sheet") == "0x39" for e in sheets), f"{jrel} lost sprite 0x39")

        r = PpuRunner(self.ppu_lib, self.bytes_wt)
        try:
            r.boot_new_game()
            # d91b87c1 stages Impa on Loom Beach sand at tile (27,42) = local (432,672) (spot A)
            # and filters her old NW ledge entry; stand Link just south of her.
            r.native_ow_warp(self.bytes_wt, 0x33, 432, 712, gs=0)
            r.w8(0x7EF3CC, 0x00)
            r.step(20)
            ppu_npc = r.ppu_state()
            self.assertEqual(ppu_npc.ts, 0x01, "Storm rain subscreen BG1 should be active on TS")
            self.assertEqual(ppu_npc.cgadsub, 0x72, "OBJ4..7 + BG1 half-color math ($72) expected")
            oam_npc = r.read_visible_oam()
            impa_npc_tiles = [o for o in oam_npc if o["page"] == 0 and o["tile"] in (0x20, 0x22, 0x30, 0x32)]
            self.assertGreaterEqual(len(impa_npc_tiles), 1, f"Expected Impa NPC tiles, got OAM={oam_npc}")
            self.assertTrue(all(o["pal"] == 4 for o in impa_npc_tiles), f"Impa NPC must use OBJ4 (pal=4): {impa_npc_tiles}")

            # Follower ($01) under rain
            r.w8(0x7EF3CC, 0x01)
            r.native_ow_warp(self.bytes_wt, 0x23, 88, 720, gs=1)
            r.step(20)
            ppu_fol = r.ppu_state()
            self.assertEqual(ppu_fol.cgadsub, 0x72)
            oam_fol = r.read_visible_oam()
            impa_fol_tiles = [o for o in oam_fol if o["page"] == 0 and o["tile"] in (0x20, 0x22, 0x30, 0x32)]
            self.assertGreaterEqual(len(impa_fol_tiles), 1, f"Expected Impa Follower tiles, got OAM={oam_fol}")
            self.assertTrue(all(o["pal"] == 4 for o in impa_fol_tiles), f"Impa Follower must use OBJ4 (pal=4): {impa_fol_tiles}")
        finally:
            r.close()

    def test_03_intro_farore_and_stalfos_ppu_combined(self):
        r = PpuRunner(self.ppu_lib, self.bytes_comb)
        try:
            r.boot_new_game()
            r.w8(0x7EF3CC, 0x01)
            r.w8(0x7EE000, 9)
            r.w8(0x7EE001, 30)

            # Bug 2: Intro Farore ($73) on OW $2A at 9:30 AM
            r.native_ow_warp(self.bytes_comb, 0x2A, 290, 224, gs=1)
            r.step(24)
            spr_2a = [r.r8(0x7E0E20 + s) for s in range(16) if r.r8(0x7E0DD0 + s)]
            self.assertIn(0x73, spr_2a, f"Expected Intro Farore $73 active on OW $2A, got {spr_2a}")
            oam_2a = r.read_visible_oam()
            self.assertGreaterEqual(len(oam_2a), 4)

            # Bug 3: Intro Stalfos ($42 patrol + $3F blockers) on OW $23 at 9:30 AM -> Slot 1 uncorrupted!
            r.native_ow_warp(self.bytes_comb, 0x23, 384, 680, gs=1)
            r.step(24)
            self.assertEqual(r.r8(0x7E022C), 0, "Slot1_ActiveOwner must stay 0 during GS=1 intro")
            self.assertEqual(r.r8(0x7EC2F8 + 5), 0x0D, "VRAM Slot 1 must remain TutorialGuard sheet $0D ($80)")
            spr_23 = [r.r8(0x7E0E20 + s) for s in range(16) if r.r8(0x7E0DD0 + s)]
            self.assertIn(0x42, spr_23, f"Expected $42 IntroPatrol guard active on OW $23, got {spr_23}")
            oam_23 = r.read_visible_oam()
            skeleton_tiles = [o for o in oam_23 if o["page"] == 1 and o["pal"] == 6 and o["tile"] in (0x40, 0x42, 0x46, 0x4E)]
            shield_tiles = [o for o in oam_23 if o["page"] == 1 and o["pal"] == 4 and o["tile"] in (0x00, 0x28, 0x29, 0x39, 0x2A, 0x3A)]
            self.assertTrue(skeleton_tiles and shield_tiles, f"Expected skeleton+shield OAM for IntroStalfos: {oam_23}")
        finally:
            r.close()

    def test_04_ferryman_4x4_cell_staging_and_docks_scroll(self):
        # Compiled 65816 CPU verification of Ferryman_StageCurrentArea across all stops & $0FBD origins
        def ow_cell(tx: int, ty: int) -> int:
            return ((((ty >> 4) << 2) + (tx >> 4)) << 8) | ((ty & 0x0F) << 4) | (tx & 0x0F)

        c = CpuClient(self.cpu_bin, self.rom_wt)
        try:
            for area, x_hi, exp_cell in (
                (0x30, 0x00, ow_cell(10, 20)),
                (0x31, 0x00, ow_cell(10, 20)),
                (0x99, 0x02, ow_cell(23, 18)),
            ):
                c.reset_wram()
                c.wb(0x7E001B, 0x00)
                c.wb(0x7E008A, area)
                c.wb(0x7E0FBD, x_hi)
                c.jsl(self.labels_wt["Ferryman_StageCurrentArea"])
                self.assertEqual(c.rb(0x7FDF80 + exp_cell), 0xD1, f"Area ${area:02X} x_hi={x_hi} cell=${exp_cell:04X}")

            # Subscreen $31 origin ($0FBD=$02) must NOT wrap tile_x=10 (<32) to tile_x=42, and must preserve ZP $00-$03
            c.reset_wram()
            c.wb(0x7E001B, 0x00)
            c.wb(0x7E008A, 0x31)
            c.wb(0x7E0FBD, 0x02)
            for zp, val in enumerate((0x11, 0x22, 0x33, 0x44)):
                c.wb(0x7E0000 + zp, val)
            c.jsl(self.labels_wt["Ferryman_StageCurrentArea"])
            self.assertEqual(c.rb(0x7FDF80 + ow_cell(42, 20)), 0x00)
            self.assertEqual(c.rb(0x7FDF80 + ow_cell(10, 20)), 0x00)
            for zp, val in enumerate((0x11, 0x22, 0x33, 0x44)):
                self.assertEqual(c.rb(0x7E0000 + zp), val)

            # Verify zero-page $00-$03 preserved & indoor skip
            c.reset_wram()
            c.wb(0x7E001B, 0x00)
            c.wb(0x7E008A, 0x30)
            for zp, val in enumerate((0xAA, 0xBB, 0xCC, 0xDD)):
                c.wb(0x7E0000 + zp, val)
            c.jsl(self.labels_wt["Ferryman_StageCurrentArea"])
            for zp, val in enumerate((0xAA, 0xBB, 0xCC, 0xDD)):
                self.assertEqual(c.rb(0x7E0000 + zp), val)

            c.reset_wram()
            c.wb(0x7E001B, 0x01)
            c.wb(0x7E008A, 0x30)
            c.jsl(self.labels_wt["Ferryman_StageCurrentArea"])
            self.assertEqual(c.rb(0x7FDF80 + ow_cell(10, 20)), 0x00)
        finally:
            c.close()

        # Full LakeSNES PPU render of Kalyxo Docks (Ferryman $D0 at West Pier (160, 3392) + sprSet $3C sheets + $32->$31 scroll)
        r = PpuRunner(self.ppu_lib, self.bytes_comb)
        try:
            r.boot_new_game()
            r.w8(0x7EF3CC, 0x00)
            r.native_ow_warp(self.bytes_comb, 0x30, 160, 320, gs=1)
            r.step(16)
            vram = [r.r8(0x7EC2F8 + k) for k in range(8)]
            self.assertEqual(vram[4:], [0x4B, 0x57, 0x62, 0x56], f"Unexpected Docks sprite sheets: {[hex(x) for x in vram]}")
            ferry_slots = [s for s in range(16) if r.r8(0x7E0DD0 + s) and r.r8(0x7E0E20 + s) == 0xD0]
            self.assertEqual(len(ferry_slots), 1, "Expected 1 Ferryman ($D0) on OW $30 West Pier")
            fs = ferry_slots[0]
            fx = r.r8(0x7E0D10 + fs) | (r.r8(0x7E0D30 + fs) << 8)
            fy = r.r8(0x7E0D00 + fs) | (r.r8(0x7E0D20 + fs) << 8)
            self.assertEqual((fx, fy), (160, 3392), f"Ferryman misplaced: ({fx},{fy}) != (160,3392)")
            oam_docks = r.read_visible_oam()
            ferry_oam = [o for o in oam_docks if o["page"] == 1 and o["pal"] == 4 and o["tile"] in (0x00, 0x10)]
            self.assertGreaterEqual(len(ferry_oam), 2, f"Expected Ferryman OAM on page 1 (Slot 0 $BE) pal 4 (OBJ4): {oam_docks}")

            # Smooth West transition $32 -> $31 (Wide parent $30)
            r.native_ow_warp(self.bytes_comb, 0x32, 32, 144, gs=1)
            for _ in range(20):
                if r.r8(0x7E008A) == 0x30 and r.r8(0x7E0010) == 0x09 and r.r8(0x7E0011) == 0:
                    break
                r.step(8, ["Left"])
            self.assertTrue(r.until(lambda: r.r8(0x7E0010) == 0x09 and r.r8(0x7E0011) == 0, 240, 4))
            self.assertEqual(r.r8(0x7E008A), 0x30)
            px = r.r8(0x7E0022) | (r.r8(0x7E0023) << 8)
            self.assertGreaterEqual(px, 512)
            self.assertLess(px, 1024, f"Expected Link inside OW $31 [512..1023], got px={px}")
            rgb = r.render_rgb()
            self.assertGreater(len(set(rgb)), 20)
        finally:
            r.close()

    def test_05_stage_intro_docks_fixes_guards_and_idempotency(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            src = td_p / "input.sfc"
            shutil.copy2(self.base_rom, src)
            before_sha = hashlib.sha256(src.read_bytes()).hexdigest()

            # Protected targets strictly refused
            for bad in (
                LIVE_YAZE_DIR,
                LIVE_YAZE_DIR / "rom",
                MAIN_CHECKOUT / "Roms",
                REPO_ROOT / "Roms" / "oos168.sfc",
                REPO_ROOT / "DevBuilds",
                REPO_ROOT / "Scripts",
                Path("/Applications/yaze.app"),
                Path.home() / ".yaze" / "tmp",
            ):
                with self.assertRaises(PermissionError, msg=f"Expected refusal for {bad}"):
                    sidf.validate_safe_write_target(bad)

            # Default dry-run performs 0 writes
            dr = sidf.plan_or_stage(src)
            self.assertEqual(dr["mode"], "dry-run")
            self.assertEqual(dr["writes_performed"], 0)
            self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(), before_sha)

            # --stage-dir writes patched ROM cleanly, leaving input untouched
            sdir = td_p / "out_stage"
            res = sidf.plan_or_stage(src, stage_dir=sdir)
            self.assertEqual(res["mode"], "stage")
            self.assertTrue(res["applied_patch"])
            self.assertEqual(res["global_target"], ["0xBE", "0xCA", "0xD5", "0xC9"])
            self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(), before_sha)

            staged_rom = Path(res["staged"])
            self.assertEqual(staged_rom.read_bytes()[sidf.SPRSET_3C_PC : sidf.SPRSET_3C_PC + 4], sidf.SPRSET_3C_AFTER)

            # Refuses overwrite without flag; idempotent with --overwrite
            with self.assertRaises(FileExistsError):
                sidf.plan_or_stage(src, stage_dir=sdir)
            res2 = sidf.plan_or_stage(staged_rom, stage_dir=sdir, output_name="staged2.sfc")
            self.assertFalse(res2["applied_patch"])
            self.assertEqual(res2["state"], "already_applied")


if __name__ == "__main__":
    unittest.main()
