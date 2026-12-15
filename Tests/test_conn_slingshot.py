#!/usr/bin/env python3
"""Comprehensive compiled + LakeSNES verification suite for Conn's Slingshot -> Full Bow.

Covers:
  1. Asset & manifest integrity: slingshot.2bpp (64 B), Yaze-editable 4bpp
     receipt/hand/pebbles payloads, tunic-invariance of SlingshotHandGfx,
     Bank $2B 0 B delta (shared `BANK2B_FREE_FLOOR`, Tests/bank_budgets.py), Bank $68 `$689000..$689FFF` headroom,
     and ZScream/bank/org/menu validators.
  2. Compiled 65816 CPU verification (`FullRomCpu` over full Asar-built ROM):
     - Slingshot_GetActiveTier (0/1/2/3 + legacy `$7EF3C3==0` migration)
     - Item receipt progression `$4E -> $0B -> $3B` (chest overflow bypass,
       starter 10 ammo, Silver Arrow non-downgrade, receipt GFX `$3B` -> `$7E:BD40`,
       held receipt message bypass, wide SP1 `$32` draw, MinishCapLinkSheet restore)
     - NMI VBlank DMA via `MidframeGuards_NmiDispatch` (`$008B25`):
       320 B pebble+drop upload (`$42A0/$43A0/$4630/$4730`) & 320 B arrow restore
     - Menu & HUD rendering + Codex cache invalidation (`DrawYItems`,
       `Menu_DrawItemName` `"__SLINGSHOT___"`, `HUD_DrawItem`, `HUD_CodexCells`,
       `Slingshot_GetCodexBowKey`)
     - Pebble 64-frame cap, clean wall despawn (`$0C4A==0`, not `$0A`),
       Crystal Switch / Eye Statue compatibility, halved damage (`2..$3F`, min 1,
       `$40` preserved), Silver Arrow suppression in Slingshot tier
     - Mounted Epona Bow gating (blocked in Slingshot tier, enabled in Full Bow)
  3. Staged chest proposal script `Scripts/Proposals/apply_slingshot_bow_chests.py`
     (`--dry-run`, `--stage-dir`, idempotent re-run, protected-path refusal).
  4. Full-system LakeSNES live boot & PPU visual proofs
     (`lakesnes-indicative pending Mesen confirmation`): D1 Mushroom Grotto
     (`Ent $26 -> Rm $004A`) Slingshot HUD, Menu Slingshot icon & `"SLINGSHOT"`,
     firing stone pebbles (live Ancilla `$09` + VRAM `$42A0/$43A0` + `$7E:9800`),
     and upgrading to Full Bow & Arrow (`$0B`) + firing arrows.
"""
from __future__ import annotations

import ctypes as C
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
MAIN_REPO = Path("/Users/scawful/src/hobby/oracle-of-secrets")
BASE_ROM = Path(os.environ.get("OOS_BASE_ROM", str(MAIN_REPO / "Roms" / "oos168.sfc")))
LAKESNES_DIR = Path("/Users/scawful/src/hobby/lakesnes")
ASAR_BIN = Path("/Users/scawful/src/third_party/asar-repo/build/asar/bin/asar")
Z3ED_BIN = Path.home() / ".local" / "bin" / "z3ed"

sys.path.insert(0, str(ROOT / "Tests"))
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))

import apply_slingshot_bow_chests as chest_stager  # noqa: E402
import generate_showcase_srm as gsrm  # noqa: E402
from test_w3_epona_unlocks_menu import FullRomCpu, stage_test_build_sources  # noqa: E402
import test_oosx_stage_a_expansion as oosx_t  # noqa: E402
from d4_compiled_fight_check import Cpu  # noqa: E402
from bank_budgets import BANK2B_FREE_FLOOR  # noqa: E402


SNES_HARNESS_C = r"""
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

int main(int argc, char** argv) {
  if (argc < 2) return 2;
  FILE* rf = fopen(argv[1], "rb");
  if (!rf) return 2;
  fseek(rf, 0, SEEK_END); long rlen = ftell(rf); fseek(rf, 0, SEEK_SET);
  uint8_t* rdata = (uint8_t*)malloc((size_t)rlen);
  if (fread(rdata, 1, (size_t)rlen, rf) != (size_t)rlen) return 2;
  fclose(rf);

  g_snes = snes_init();
  if (!snes_loadRom(g_snes, rdata, (int)rlen)) return 2;
  free(rdata);
  snes_setPixelFormat(g_snes, pixelFormatXRGB); // [B, G, R, 0]
  snes_reset(g_snes, true);
  printf("READY\n");
  fflush(stdout);

  char line[512];
  while (fgets(line, sizeof(line), stdin)) {
    char cmd[64];
    if (sscanf(line, "%63s", cmd) != 1) continue;
    if (strcmp(cmd, "QUIT") == 0) break;
    else if (strcmp(cmd, "LOAD_SRM") == 0) {
      char spath[400]; sscanf(line, "%*s %399s", spath);
      FILE* sf = fopen(spath, "rb");
      if (!sf) { printf("ERR\n"); fflush(stdout); continue; }
      fseek(sf, 0, SEEK_END); long slen = ftell(sf); fseek(sf, 0, SEEK_SET);
      uint8_t* sdata = (uint8_t*)malloc((size_t)slen);
      fread(sdata, 1, (size_t)slen, sf);
      fclose(sf);
      snes_reset(g_snes, true);
      snes_loadBattery(g_snes, sdata, (int)slen);
      free(sdata);
      printf("OK\n");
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
    } else if (strcmp(cmd, "RBUF") == 0) {
      unsigned int adr, cnt; sscanf(line, "%*s %x %u", &adr, &cnt);
      for (unsigned int i = 0; i < cnt; i++) printf("%02X", rd(adr + i));
      printf("\n");
    } else if (strcmp(cmd, "VRAM_READ") == 0) {
      unsigned int wadr, wcnt; sscanf(line, "%*s %x %u", &wadr, &wcnt);
      for (unsigned int i = 0; i < wcnt; i++) {
        uint16_t w = g_snes->ppu->vram[(wadr + i) & 0x7FFF];
        printf("%02X%02X", w & 0xFF, (w >> 8) & 0xFF);
      }
      printf("\n");
    } else if (strcmp(cmd, "OAM_DUMP") == 0) {
      for (int i = 0; i < 128; i++) {
        uint16_t lo = g_snes->ppu->oam[i * 2];
        uint16_t hi = g_snes->ppu->oam[i * 2 + 1];
        uint8_t x = lo & 0xFF, y = lo >> 8;
        uint8_t ch = hi & 0xFF, attr = hi >> 8;
        if (y < 224 && (ch == 0x2A || ch == 0x2B || ch == 0x2C || ch == 0x2D || ch == 0x3A || ch == 0x3B || ch == 0x3C || ch == 0x3D)) {
          printf("(%d:%u,%u,ch=%02X,at=%02X) ", i, x, y, ch, attr);
        }
      }
      printf("\n");
    } else if (strcmp(cmd, "JSL") == 0) {
      unsigned int target, a, x, y, m8, x8, db, max_steps;
      sscanf(line, "%*s %x %x %x %x %u %u %x %u",
             &target, &a, &x, &y, &m8, &x8, &db, &max_steps);
      bool prev_nmi = g_snes->nmiEnabled;
      bool prev_hirq = g_snes->hIrqEnabled;
      bool prev_virq = g_snes->vIrqEnabled;
      Cpu saved_cpu = *g_snes->cpu;
      uint8_t saved_stub[5];
      for (int i = 0; i < 5; i++) saved_stub[i] = rd(0x001F00 + i);
      int rc = run_jsl(target, (uint16_t)a, (uint16_t)x, (uint16_t)y,
                       m8 != 0, x8 != 0, (uint8_t)db, (int)max_steps);
      Cpu ret_cpu = *g_snes->cpu;
      *g_snes->cpu = saved_cpu;
      g_snes->nmiEnabled = prev_nmi;
      g_snes->hIrqEnabled = prev_hirq;
      g_snes->vIrqEnabled = prev_virq;
      for (int i = 0; i < 5; i++) wb(0x001F00 + i, saved_stub[i]);
      printf("RET %d A=%04X X=%04X Y=%04X C=%d Z=%d\n",
             rc, ret_cpu.a, ret_cpu.x, ret_cpu.y, ret_cpu.c ? 1 : 0, ret_cpu.z ? 1 : 0);
    } else if (strcmp(cmd, "WARP_ENT") == 0) {
      unsigned int ent, indoors; sscanf(line, "%*s %x %u", &ent, &indoors);
      ww(0x7E010E, (uint16_t)ent);
      wb(0x7E001B, (uint8_t)indoors);
      wb(0x7E0010, indoors ? 0x06 : 0x08);
      wb(0x7E0011, 0x00);
      wb(0x7E0013, 0x00);
      for (int i = 0; i < 80; i++) {
        step_frames(5, 0);
        uint8_t m = rd(0x7E0010), sm = rd(0x7E0011), bri = rd(0x7E0013);
        if (m == (indoors ? 0x07 : 0x09) && sm == 0x00 && bri == 0x0F) break;
      }
      step_frames(15, 0);
      printf("OK\n");
    } else if (strcmp(cmd, "STEP") == 0) {
      int frames = 1, mask = 0; sscanf(line, "%*s %d %x", &frames, &mask);
      step_frames(frames, mask);
      printf("OK\n");
    } else if (strcmp(cmd, "STEP_UNTIL_MOD") == 0) {
      unsigned int mod, max_chunks; sscanf(line, "%*s %x %u", &mod, &max_chunks);
      for (unsigned int i = 0; i < max_chunks; i++) {
        step_frames(4, 0);
        if (rd(0x7E0010) == mod && rd(0x7E0011) == 0x00 && rd(0x7E0013) == 0x0F) break;
      }
      step_frames(6, 0);
      printf("OK\n");
    } else if (strcmp(cmd, "STATE") == 0) {
      printf("STATE F=%u M=%02X SM=%02X IND=%02X RM=%04X Y=%04X X=%04X BOW=%02X FLG=%02X AMMO=%02X SEL=%02X\n",
             g_snes->frames, rd(0x7E0010), rd(0x7E0011), rd(0x7E001B),
             rw(0x7E00A0), rw(0x7E0020), rw(0x7E0022),
             rd(0x7EF340), rd(0x7EF3C3), rd(0x7EF377), rd(0x7E0202));
    } else if (strcmp(cmd, "PIXELS") == 0) {
      char path[400]; sscanf(line, "%*s %399s", path);
      uint8_t* px = (uint8_t*)malloc(512 * 480 * 4);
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


def _parse_sym(sym_path: Path) -> tuple[dict[str, int], dict[str, int]]:
    labels: dict[str, int] = {}
    defines: dict[str, int] = {}
    in_labels = False
    for raw in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = raw.strip()
        if s == "[labels]":
            in_labels = True
            continue
        if s.startswith("["):
            in_labels = False
            continue
        if in_labels:
            m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", s)
            if m:
                labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels, defines


def _lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def _decode_snes_frame_png(raw_bgra_path: Path, png_path: Path) -> tuple[Image.Image, int]:
    """Decode 512x480 LakeSNES XRGB ([B, G, R, 0]) dump into 256x224 RGB PNG."""
    raw = raw_bgra_path.read_bytes()
    img = Image.new("RGB", (256, 224))
    px = img.load()
    non_black = 0
    for y in range(224):
        src_row = (y * 2 + 16) * 2048
        for x in range(256):
            off = src_row + x * 8
            b, g, r = raw[off], raw[off + 1], raw[off + 2]
            px[x, y] = (r, g, b)
            if r or g or b:
                non_black += 1
    png_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(png_path)
    return img, non_black


class LakeSnesSession:
    """Thin stdin/stdout driver for full-SNES LakeSNES PPU/WRAM/VRAM checks."""

    def __init__(self, bin_path: Path, rom_path: Path):
        self.proc = subprocess.Popen(
            [str(bin_path), str(rom_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        assert self.proc.stdout is not None
        lines: list[str] = []
        for _ in range(32):
            line = self.proc.stdout.readline()
            if not line:
                break
            s = line.strip()
            lines.append(s)
            if s == "READY":
                return
        raise RuntimeError(f"LakeSNES harness failed to start: {lines!r}")

    def cmd(self, text: str) -> str:
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self.proc.stdin.write(text + "\n")
        self.proc.stdin.flush()
        return self.proc.stdout.readline().strip()

    def write_only(self, text: str) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(text + "\n")
        self.proc.stdin.flush()

    def close(self) -> None:
        try:
            if self.proc.stdin and not self.proc.stdin.closed:
                self.proc.stdin.write("QUIT\n")
                self.proc.stdin.flush()
                self.proc.stdin.close()
            if self.proc.stdout and not self.proc.stdout.closed:
                self.proc.stdout.close()
            if self.proc.stderr and not self.proc.stderr.closed:
                self.proc.stderr.close()
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()


class ConnSlingshotTests(unittest.TestCase):
    _tmp_path: Path
    _work_dir: Path
    _rom_path: Path
    _rom: bytes
    _labels: dict[str, int]
    _build_log: str
    _cpu_lib: C.CDLL
    _harness_bin: Path
    _proof_dir: Path

    @classmethod
    def setUpClass(cls) -> None:
        if not BASE_ROM.is_file():
            raise unittest.SkipTest(f"RO base ROM not found: {BASE_ROM}")
        if not ASAR_BIN.is_file():
            raise unittest.SkipTest(f"Asar not found: {ASAR_BIN}")
        if not Z3ED_BIN.is_file():
            raise unittest.SkipTest(f"z3ed CLI not found: {Z3ED_BIN}")

        scratch = tempfile.TemporaryDirectory(prefix="oos_slingshot_")
        cls.addClassCleanup(scratch.cleanup)
        cls._tmp_path = Path(scratch.name)
        proof_env = os.environ.get("OOS_SLINGSHOT_PROOF_DIR")
        cls._proof_dir = Path(proof_env) if proof_env else (cls._tmp_path / "proofs")
        cls._proof_dir.mkdir(parents=True, exist_ok=True)

        # Build both CPU shared library and full SNES PPU screenshot driver
        cpu_so = cls._tmp_path / "liblakesnes_cpu.so"
        subprocess.run(
            [
                "cc", "-shared", "-fPIC", "-O2",
                str(LAKESNES_DIR / "snes/cpu.c"),
                str(LAKESNES_DIR / "snes/statehandler.c"),
                "-o", str(cpu_so),
            ],
            check=True,
        )
        cls._cpu_lib = C.CDLL(str(cpu_so))
        cls._cpu_lib.cpu_init.restype = C.POINTER(Cpu)

        harness_src = cls._tmp_path / "snes_harness.c"
        harness_src.write_text(SNES_HARNESS_C, encoding="utf-8")
        cls._harness_bin = cls._tmp_path / "snes_harness"
        snes_srcs = [str(p) for p in sorted((LAKESNES_DIR / "snes").glob("*.c"))]
        subprocess.run(
            ["cc", "-O2", f"-I{LAKESNES_DIR}", str(harness_src), *snes_srcs, "-o", str(cls._harness_bin)],
            check=True,
        )

        # Isolated full ROM build inside tempdir (never touches Roms/ or live .yazeproj)
        if oosx_t._detect_native_ow_revision(BASE_ROM) == 5:
            # Revision5 base (Roms/oos168.sfc since 2026-12-06): the path below
            # passes --experimental-page-tile16 but binds a project only when
            # OOS_PROJECT_CONTEXT/YAZE_PROJECT_FILE is set, so lyra_native_loaders.py
            # refuses it ("Experimental native Build requires managed cache and
            # project context"). Build through the shared harness, which binds a
            # .yazeproj copy like a Yaze Build (row 573, d5fa38ade; as
            # 2b98c09d6/9bcbb406d), and normalize the shadow's scratch-prefixed
            # .sym sources so the overlap allowlists match.
            rom = cls._tmp_path / "oos168x.sfc"
            sym_path = rom.with_suffix(".sym")
            stdout, shadow, shadow_td = oosx_t._shadow_assemble(
                BASE_ROM, rom, sym_path, str(ASAR_BIN), str(Z3ED_BIN)
            )
            cls.addClassCleanup(shadow_td.cleanup)
            cls._work_dir = shadow
            cls._rom_path = rom
            cls._rom = rom.read_bytes()
            cls._build_log = stdout
            cls._labels, _ = _parse_sym(sym_path)
            cls._overlap_sym = cls._tmp_path / "oos168x.norm.sym"
            cls._overlap_sym.write_text(
                oosx_t._normalize_sym_source_files(
                    sym_path.read_text(encoding="utf-8", errors="replace"), ROOT
                ),
                encoding="utf-8",
            )
            return

        work = cls._tmp_path / "src"
        stage_test_build_sources(ROOT, work)
        (work / "Roms").mkdir(exist_ok=True)
        (work / ".cache").mkdir(exist_ok=True)
        rom = work / "Roms" / "oos168x.sfc"
        shutil.copy2(BASE_ROM, rom)
        rom.chmod(0o644)

        lyra_cmd = [
            sys.executable, "Scripts/Build/lyra_native_loaders.py",
            "--rom", str(rom),
            "--constants", ".cache/special_overworld_reader_constants.asm",
            "--build-cache", ".cache",
            "--z3ed", str(Z3ED_BIN),
        ]
        rom_hdr = rom.read_bytes()
        if (
            len(rom_hdr) >= 0x14700A
            and rom_hdr[0x147000:0x147008] == b"OOSOW192"
            and int.from_bytes(rom_hdr[0x147008:0x14700A], "little") == 5
        ):
            lyra_cmd.append("--experimental-page-tile16")
            proj_ctx = os.environ.get("OOS_PROJECT_CONTEXT") or os.environ.get("YAZE_PROJECT_FILE")
            if proj_ctx:
                import hashlib as _hl
                src_proj = Path(proj_ctx).resolve()
                proj_dir = cls._tmp_path / "proj_ctx"
                proj_dir.mkdir(exist_ok=True)
                for extra in ("manifest.json", "assets"):
                    src_extra = src_proj.parent / extra
                    dst_extra = proj_dir / extra
                    if src_extra.is_dir() and not dst_extra.exists():
                        shutil.copytree(src_extra, dst_extra)
                    elif src_extra.is_file() and not dst_extra.exists():
                        shutil.copy2(src_extra, dst_extra)
                spec_rel = "Data/graphics/source_sprite_sheets.json"
                spec_sha1 = _hl.sha1((work / spec_rel).read_bytes()).hexdigest()
                ptxt = src_proj.read_text(encoding="utf-8")
                ptxt = re.sub(r"^code_folder=.*$", f"code_folder={work}", ptxt, flags=re.M)
                ptxt = re.sub(r"^assets_folder=.*$", f"assets_folder={work}", ptxt, flags=re.M)
                ptxt = re.sub(r"^patches_folder=.*$", f"patches_folder={work}", ptxt, flags=re.M)
                ptxt = re.sub(r"^custom_objects_folder=.*$", f"custom_objects_folder={work / 'Dungeons/Objects/Data'}", ptxt, flags=re.M)
                if re.search(r"^source_spec=", ptxt, flags=re.M):
                    ptxt = re.sub(r"^source_spec=.*$", f"source_spec={spec_rel}", ptxt, flags=re.M)
                elif "[graphics_sheets]" in ptxt:
                    ptxt = ptxt.replace("[graphics_sheets]\n", f"[graphics_sheets]\nsource_spec={spec_rel}\n")
                if re.search(r"^source_spec_sha1=", ptxt, flags=re.M):
                    ptxt = re.sub(r"^source_spec_sha1=.*$", f"source_spec_sha1={spec_sha1}", ptxt, flags=re.M)
                elif "[graphics_sheets]" in ptxt:
                    ptxt = ptxt.replace(f"source_spec={spec_rel}\n", f"source_spec={spec_rel}\nsource_spec_sha1={spec_sha1}\n")
                tmp_proj = proj_dir / "project.yaze"
                tmp_proj.write_text(ptxt, encoding="utf-8")
                lyra_cmd.extend(["--project-context", str(tmp_proj)])
        subprocess.run(lyra_cmd, cwd=work, check=True, stdout=subprocess.DEVNULL)
        subprocess.run(
            [
                sys.executable, "Scripts/Rooms/d4_water_rooms.py", "--derive-saved",
                "--root", str(work), "--source", str(rom),
                "--output", str(work / "Dungeons/generated"),
                "--z3ed", str(Z3ED_BIN),
            ],
            cwd=work, check=True, stdout=subprocess.DEVNULL,
        )
        subprocess.run(
            [
                sys.executable, "Scripts/Generate/generate_water_fill_table.py",
                "--rom", str(rom), "--count-width", "8",
                "--out-asm", str(work / "Dungeons/generated/water_fill_table.asm"),
            ],
            cwd=work, check=True, stdout=subprocess.DEVNULL,
        )
        res = subprocess.run(
            [str(ASAR_BIN), "--no-title-check", "--symbols=wla", "Oracle_main.asm", str(rom)],
            cwd=work, capture_output=True, text=True,
        )
        if res.returncode != 0:
            raise AssertionError(f"Asar full build failed:\n{res.stdout}\n{res.stderr}")

        cls._work_dir = work
        cls._rom_path = rom
        cls._rom = rom.read_bytes()
        cls._build_log = res.stdout + "\n" + res.stderr
        cls._labels, _ = _parse_sym(rom.with_suffix(".sym"))
        cls._overlap_sym = rom.with_suffix(".sym")

    def _new_cpu(self) -> FullRomCpu:
        cpu = FullRomCpu(self._cpu_lib, self._rom, self._labels)
        cpu.clear_ram()
        return cpu

    # ------------------------------------------------------------------
    # 1. Assets, Manifest, Bank Budgets & Validators
    # ------------------------------------------------------------------
    def test_assets_manifest_and_bank_headroom(self) -> None:
        gfx_dir = ROOT / "Data/graphics/items"
        self.assertEqual((gfx_dir / "slingshot.2bpp").stat().st_size, 64)
        def _tile_indices(raw: bytes) -> set[int]:
            found: set[int] = set()
            for tile in range(len(raw) // 32):
                t = raw[tile * 32 : (tile + 1) * 32]
                for row in range(8):
                    bp0, bp1 = t[row * 2], t[row * 2 + 1]
                    bp2, bp3 = t[16 + row * 2], t[16 + row * 2 + 1]
                    for col in range(8):
                        sh = 7 - col
                        found.add(
                            ((bp0 >> sh) & 1)
                            | (((bp1 >> sh) & 1) << 1)
                            | (((bp2 >> sh) & 1) << 2)
                            | (((bp3 >> sh) & 1) << 3)
                        )
            return found

        receipt = (gfx_dir / "slingshot_receipt.4bpp").read_bytes()
        self.assertEqual(len(receipt), 128)
        rcpt_idx = _tile_indices(receipt)
        # SP1 (OAM Pal 1, prop $32): rich dark timber (A/B/7) + crisp charcoal outline (D/5) + elastic (9/E/F), no bright-yellow 6 flood
        self.assertIn(13, rcpt_idx, f"SlingshotReceiptGfx missing SP1 dark outline (13): {sorted(rcpt_idx)}")
        self.assertNotIn(6, rcpt_idx, f"SlingshotReceiptGfx should avoid pale lemon-yellow index 6: {sorted(rcpt_idx)}")

        hand = (gfx_dir / "slingshot_hand.4bpp").read_bytes()
        self.assertEqual(len(hand), 192)
        hand_idx = _tile_indices(hand)
        # Hardware Link held Bow/Slingshot OAM tile $09 uses global OAM Pal 1 (prop $22/$62/$A2/$E2),
        # matching Slingshot_BowHandRestore ({9, 10, 11, 13, 14}) — tunic/mask-invariant dark timber + crisp outline!
        self.assertIn(13, hand_idx, f"SlingshotHandGfx missing SP1 charcoal outline (13): {sorted(hand_idx)}")
        self.assertTrue({10, 11}.issubset(hand_idx), f"SlingshotHandGfx missing dark timber wood (10/11): {sorted(hand_idx)}")
        self.assertNotIn(6, hand_idx, f"SlingshotHandGfx must not use bright yellow SP1 index 6: {sorted(hand_idx)}")

        pebbles = (gfx_dir / "slingshot_pebbles.4bpp").read_bytes()
        self.assertEqual(len(pebbles), 320)

        manifest = json.loads((ROOT / "Data/graphics/yaze_editable_manifest.json").read_text(encoding="utf-8"))
        entries = manifest.get("assets", manifest.get("entries", []))
        by_id = {e["id"]: e for e in entries if isinstance(e, dict) and "id" in e}
        for req in ("slingshot_receipt", "slingshot_hand", "slingshot_pebbles"):
            self.assertIn(req, by_id)
        self.assertEqual(by_id["slingshot_hand"]["palette_spec"]["primary"], "sp1_universal")
        self.assertEqual(by_id["slingshot_receipt"]["palette_spec"]["primary"], "sp1_universal")

        # Sync check for Yaze-editable 4bpp art (all entries)
        sync_res = subprocess.run(
            [sys.executable, "Scripts/Generate/sync_yaze_editable_art.py", "--check"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(sync_res.returncode, 0, sync_res.stdout + sync_res.stderr)

        # Menu icon generator check + Dungeon Map "LEVEL" / Game Over zero-clobber census
        menu_res = subprocess.run(
            [sys.executable, "Scripts/Generate/menu_icon_overrides.py", "--base-rom", str(BASE_ROM), "--check"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(menu_res.returncode, 0, menu_res.stdout + menu_res.stderr)

        sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))
        import lz2  # noqa: E402
        import menu_icon_overrides as mio  # noqa: E402

        base_bytes = BASE_ROM.read_bytes()
        base_69, _ = mio.decomp(base_bytes, mio.ptr(base_bytes, 0x69 + 0x73))
        out_69, _ = lz2.decompress((ROOT / "Core/Generated/menu_icons/sheets/spr69.bin").read_bytes(), max_output=0x800)
        slingshot_2bpp = (gfx_dir / "slingshot.2bpp").read_bytes()
        for q, tid in enumerate((0x125, 0x126, 0x127, 0x128)):
            _, off = mio.tile_location(tid)
            self.assertEqual(out_69[off : off + 16], slingshot_2bpp[q * 16 : (q + 1) * 16])
        # Verify Dungeon Map "LEVEL" tiles ($132/$133/$138/$13A/$142/$143/$149/$14A) & Yoshi Doll ($14B-$14E) untouched
        for prot_tid in (0x132, 0x133, 0x138, 0x13A, 0x142, 0x143, 0x149, 0x14A, 0x14B, 0x14C, 0x14D, 0x14E):
            _, off = mio.tile_location(prot_tid)
            self.assertEqual(out_69[off : off + 16], base_69[off : off + 16], f"Protected tile ${prot_tid:03X} clobbered")
        # Verify Game Over $69 protection patch (f8c99b43) at $009038: STZ $0710 : RTS
        self.assertEqual(self._rom[_lorom_pc(0x009038) : _lorom_pc(0x009038) + 4], bytes((0x9C, 0x10, 0x07, 0x60)))

        # Bank $2B delta MUST remain <= 0 B (>= BANK2B_FREE_FLOOR, Tests/bank_budgets.py)
        m_2b = re.search(r"Bank2B Free Space:\s*(\d+)\s*bytes", self._build_log)
        self.assertIsNotNone(m_2b, self._build_log)
        self.assertGreaterEqual(int(m_2b.group(1)), BANK2B_FREE_FLOOR)

        # Bank $68 bounds and overlap scripts
        self.assertGreaterEqual(self._labels["Oracle_Slingshot_CodeStart"], 0x689000)
        self.assertLessEqual(self._labels["Oracle_Slingshot_CodeEnd"], 0x68A000)

        # Same .sym as before for an ordinary build (the scripts' default
        # Roms/oos168x.sym); the normalized one for a revision5 shadow build.
        sym_rel = str(self._overlap_sym)
        for cmd in (
            [sys.executable, "Scripts/Build/check_zscream_overlap.py", "--symbols", sym_rel],
            [sys.executable, "Scripts/Build/check_bank_overlap.py", "--symbols", sym_rel],
            [sys.executable, "Scripts/Build/check_org_overlap.py", "--symbols", sym_rel, "--root", str(self._work_dir)],
            [str(Z3ED_BIN), "oracle-menu-validate", f"--project={ROOT}"],
        ):
            r = subprocess.run(cmd, cwd=self._work_dir, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{cmd} failed:\n{r.stdout}\n{r.stderr}")

    # ------------------------------------------------------------------
    # 2. Tier Query & Legacy Save Migration
    # ------------------------------------------------------------------
    def test_active_tier_and_legacy_migration(self) -> None:
        cpu = self._new_cpu()
        try:
            # 0: unowned
            cpu.put(0x7EF340, 0)
            cpu.put(0x7EF3C3, 0)
            cpu.run_jsr(cpu.addr("Slingshot_GetActiveTier"), db=0x00, m8=True, x8=True)
            self.assertEqual(cpu.cpu.a & 0xFF, 0)

            # 1: Slingshot active
            cpu.put(0x7EF340, 2)
            cpu.put(0x7EF3C3, 0x81)
            cpu.run_jsr(cpu.addr("Slingshot_GetActiveTier"), db=0x00, m8=True, x8=True)
            self.assertEqual(cpu.cpu.a & 0xFF, 1)

            # Slingshot_IsActiveLong C=1 and preserves A/X/Y/M/X
            cpu.cpu.a = 0x1234
            cpu.cpu.x = 0x0055
            cpu.cpu.y = 0x0066
            cpu.run_jsl(cpu.addr("Slingshot_IsActiveLong"), db=0x7E, m8=False, x8=False)
            self.assertTrue(cpu.cpu.c)
            self.assertEqual((cpu.cpu.a, cpu.cpu.x, cpu.cpu.y), (0x1234, 0x0055, 0x0066))

            # 2: Full Bow active (even with Slingshot bit still present)
            cpu.put(0x7EF340, 2)
            cpu.put(0x7EF3C3, 0x83)
            cpu.run_jsr(cpu.addr("Slingshot_GetActiveTier"), db=0x00, m8=True, x8=True)
            self.assertEqual(cpu.cpu.a & 0xFF, 2)
            cpu.run_jsl(cpu.addr("Slingshot_IsActiveLong"), db=0x7E, m8=False, x8=False)
            self.assertFalse(cpu.cpu.c)

            # 3: Silver Arrows active
            cpu.put(0x7EF340, 4)
            cpu.put(0x7EF3C3, 0x83)
            cpu.run_jsr(cpu.addr("Slingshot_GetActiveTier"), db=0x00, m8=True, x8=True)
            self.assertEqual(cpu.cpu.a & 0xFF, 3)

            # Legacy save migration ($7EF340 != 0, $7EF3C3 == 0 -> Full Bow $82)
            cpu.put(0x7EF340, 2)
            cpu.put(0x7EF3C3, 0)
            cpu.run_jsr(cpu.addr("Slingshot_GetActiveTier"), db=0x00, m8=True, x8=True)
            self.assertEqual(cpu.cpu.a & 0xFF, 2)
            self.assertEqual(cpu.get(0x7EF3C3), 0x82)
        finally:
            cpu.close()

    # ------------------------------------------------------------------
    # 3. Item Receipt Progression ($4E -> $0B -> $3B)
    # ------------------------------------------------------------------
    def test_receipt_progression(self) -> None:
        cpu = self._new_cpu()
        try:
            # Test Slingshot_ChestOverflowCheck ($07B590): $4E skips alternates and jumps to $07B5B4 -> Link_ReceiveItem
            cpu.stub(0x0799AD, "Link_ReceiveItem")
            cpu.put(0x7E000C, 0x4E)
            cpu.put(0x7E02E9, 0x00)
            cpu.run_jsr(0x07B590, bank=0x07, db=0x00, m8=True, x8=True)
            self.assertIn("Link_ReceiveItem", cpu.calls)
            self.assertEqual(cpu.get(0x7E0003), 0x4E)

            # Test AncillaAdd_ItemReceipt entry for $4E -> sets flags, ammo 10, $7EF340=2, hand WRAM, NMI pending=1, $7E:BD40
            cpu.clear_ram()
            cpu.stub(0x0987BC, "AncillaAdd_ItemReceipt_Resume", rts=True)
            cpu.put(0x7E02D8, 0x4E)
            cpu.put(0x7EF340, 0x00)
            cpu.put(0x7EF377, 0x00)
            cpu.put(0x7EF3C3, 0x00)
            cpu.run_jsr(0x098600, bank=0x09, db=0x00, m8=True, x8=True)
            self.assertEqual(cpu.get(0x7EF3C3), 0x81)
            self.assertEqual(cpu.get(0x7EF340), 0x02)
            self.assertEqual(cpu.get(0x7EF377), 10)
            self.assertEqual(cpu.get(cpu.addr("Slingshot_NmiPending")), 1)
            self.assertEqual(cpu.get(cpu.addr("Slingshot_VramTier")), 1)
            hand_gfx = (ROOT / "Data/graphics/items/slingshot_hand.4bpp").read_bytes()
            self.assertEqual(bytes(cpu.ram[0x9800 : 0x9800 + 192]), hand_gfx)
            rec_gfx = (ROOT / "Data/graphics/items/slingshot_receipt.4bpp").read_bytes()
            self.assertEqual(bytes(cpu.ram[0xBD40 : 0xBD40 + 128]), rec_gfx)

            # Held receipt dialogue suppressed & wide SP1 $32 OAM drawn cleanly
            cpu.put(0x7E0C5E + 2, 0x4E)
            cpu.stub(0x08C5F9, "MsgCheckResume", rts=True)
            cpu.cpu.x = 2
            cpu.run_jsr(0x08C5BA, bank=0x08, db=0x00, m8=True, x8=True)
            self.assertIn("MsgCheckResume", cpu.calls)

            cpu.calls.clear()
            cpu.put(0x7E0090, 0x00)
            cpu.put(0x7E0091, 0x08)  # $0800
            cpu.put(0x7E0092, 0x20)
            cpu.put(0x7E0093, 0x0A)  # $0A20
            cpu.put(0x7E0000, 0x40)
            cpu.put(0x7E0002, 0x50)
            cpu.put(0x7E0001, 0x00)
            cpu.put(0x7E0003, 0x00)
            cpu.put(0x7E0C5E + 2, 0x4E)
            cpu.put(0x7E0BF0 + 2, 0x00)
            sp_before = cpu.cpu.sp
            cpu.cpu.x = 2
            cpu.run_jsr(0x08C690, bank=0x08, db=0x00, m8=True, x8=True)
            self.assertEqual(cpu.cpu.sp, sp_before)  # balanced PHX .. PLX : RTS
            self.assertEqual(bytes(cpu.ram[0x0800:0x0804]), bytes((0x50, 0x40, 0x24, 0x32)))
            self.assertEqual(cpu.ram[0x0A20], 0x02)

            # Upgrade to D3 Full Bow & Arrow ($0B) restores MinishCapLinkSheet+$1800 and queues NMI=2
            cpu.put(cpu.addr("Slingshot_PrevBowTmp"), 0x02)
            cpu.put(0x7EF377, 0x03)
            cpu.cpu.y = 0x0B
            cpu.run_jsl(cpu.addr("Slingshot_PostReceiptSram"), db=0x00, m8=True, x8=True)
            self.assertEqual(cpu.get(0x7EF3C3), 0x83)
            self.assertEqual(cpu.get(0x7EF340), 0x02)
            self.assertEqual(cpu.get(0x7EF377), 10)
            self.assertEqual(cpu.get(cpu.addr("Slingshot_NmiPending")), 2)
            self.assertEqual(cpu.get(cpu.addr("Slingshot_VramTier")), 2)
            orig_hand_pc = _lorom_pc(self._labels["Oracle_Slingshot_BowHandRestore"])
            self.assertEqual(bytes(cpu.ram[0x9800 : 0x9800 + 192]), self._rom[orig_hand_pc : orig_hand_pc + 192])

            # Picking up $0B while already holding Silver Arrows ($04) MUST NOT downgrade $7EF340
            cpu.put(cpu.addr("Slingshot_PrevBowTmp"), 0x04)
            cpu.put(0x7EF340, 0x02)  # even if native $0B path wrote 2 beforehand
            cpu.cpu.y = 0x0B
            cpu.run_jsl(cpu.addr("Slingshot_PostReceiptSram"), db=0x00, m8=True, x8=True)
            self.assertEqual(cpu.get(0x7EF340), 0x04)

            # Picking up Silver Arrows ($3B)
            cpu.put(0x7EF3C3, 0x81)
            cpu.put(cpu.addr("Slingshot_PrevBowTmp"), 0x02)
            cpu.cpu.y = 0x3B
            cpu.run_jsl(cpu.addr("Slingshot_PostReceiptSram"), db=0x00, m8=True, x8=True)
            self.assertEqual(cpu.get(0x7EF3C3), 0x83)
            self.assertEqual(cpu.get(cpu.addr("Slingshot_NmiPending")), 2)
        finally:
            cpu.close()

    # ------------------------------------------------------------------
    # 4. MidframeGuards NMI Dispatch & DMA Byte Verification
    # ------------------------------------------------------------------
    def test_nmi_dma_upload_and_restore(self) -> None:
        cpu = self._new_cpu()
        try:
            cpu.stub(0x008B50, "Nmi_Continue", rts=False)
            cpu.stub(0x008B2A, "Nmi_Bird", rts=False)
            cpu.put(0x7E0010, 0x07)  # Dungeon module
            cpu.put(0x7E0AF4, 0x00)
            cpu.put(cpu.addr("Slingshot_NmiPending"), 1)
            cpu.io[0x4304 - 0x2000] = 0x7E
            cpu.io[0x2115 - 0x2000] = 0x80
            cpu.io[0x4300 - 0x2000] = 0x01
            cpu.io[0x4301 - 0x2000] = 0x18

            # Enter MidframeGuards_NmiDispatch via $008B25 JML until stub $008B50
            cpu.cpu.db = 0x00
            cpu.cpu.mf = True
            cpu.cpu.xf = False
            cpu.cpu.x = 0x0040
            cpu.cpu.k = 0x00
            cpu.cpu.pc = 0x8B25
            for _ in range(5000):
                cur = (cpu.cpu.k << 16) | cpu.cpu.pc
                if cur == 0x008B50:
                    break
                cpu._read(None, 0)  # no-op? no, run opcode directly:
                cpu.lib.cpu_runOpcode(cpu.p)
            else:
                self.fail("Did not reach $008B50")

            self.assertEqual(cpu.get(cpu.addr("Slingshot_NmiPending")), 0)
            self.assertEqual(cpu.io[0x4304 - 0x2000], 0x7E)
            total_dma = sum(sz for _, _, sz, _ in cpu.dma_transfers)
            self.assertEqual(total_dma, 320)
            vram_targets = [(v, sz) for v, _, sz, _ in cpu.dma_transfers]
            self.assertEqual(vram_targets, [(0x42A0, 128), (0x43A0, 128), (0x4630, 32), (0x4730, 32)])

            # Now test restore mode (pending = 2)
            cpu.dma_transfers.clear()
            cpu.put(cpu.addr("Slingshot_NmiPending"), 2)
            cpu.cpu.k = 0x00
            cpu.cpu.pc = 0x8B25
            cpu.cpu.mf = True
            cpu.cpu.xf = False
            cpu.cpu.x = 0x0040
            for _ in range(5000):
                if ((cpu.cpu.k << 16) | cpu.cpu.pc) == 0x008B50:
                    break
                cpu.lib.cpu_runOpcode(cpu.p)
            else:
                self.fail("Did not reach $008B50 on restore")

            self.assertEqual(cpu.get(cpu.addr("Slingshot_NmiPending")), 0)
            self.assertEqual(sum(sz for _, _, sz, _ in cpu.dma_transfers), 320)
            self.assertEqual(
                [(v, sz) for v, _, sz, _ in cpu.dma_transfers],
                [(0x42A0, 128), (0x43A0, 128), (0x4630, 32), (0x4730, 32)],
            )
            self.assertEqual(cpu.io[0x4304 - 0x2000], 0x7E)

            # Slingshot_OnRoomGfxLoad ($00:E3FA): $0AAA==0 with matching Slingshot_VramTier skips GFX sync & NMI queue
            hand_gfx = (ROOT / "Data/graphics/items/slingshot_hand.4bpp").read_bytes()
            cpu.clear_ram()
            cpu.stub(0x80E3FF, "Graphics_LoadChrHalfSlot_Resume", rts=False)
            cpu.put(0x7E0010, 0x07)
            cpu.put(0x7EF340, 2)
            cpu.put(0x7EF3C3, 0x81)
            cpu.put16(0x7E0AAA, 0x0000)
            cpu.put(cpu.addr("Slingshot_VramTier"), 0x01)
            cpu.put(cpu.addr("Slingshot_NmiPending"), 0x00)
            cpu.cpu.a = 0x005A
            cpu.cpu.x = 0x0000
            sp_before = cpu.cpu.sp
            cpu.run_jsl(0x00E3FA, db=0x00, m8=True, x8=True)
            self.assertEqual(cpu.cpu.sp, sp_before)
            self.assertEqual(cpu.cpu.a & 0xFF, 0x5A)
            self.assertEqual(cpu.get(cpu.addr("Slingshot_VramTier")), 0x01)
            self.assertEqual(cpu.get(cpu.addr("Slingshot_NmiPending")), 0x00)
            self.assertNotIn("Graphics_LoadChrHalfSlot_Resume", cpu.calls)
            self.assertEqual(cpu.bad_writes, [])

            # When $0AAA==0 and Slingshot_VramTier mismatches active tier (e.g. 2->1 after warp/SRAM update), syncs ONCE then skips subsequent frames
            cpu.put(cpu.addr("Slingshot_VramTier"), 0x02)
            cpu.put(cpu.addr("Slingshot_NmiPending"), 0x00)
            cpu.run_jsl(0x00E3FA, db=0x00, m8=True, x8=True)
            self.assertEqual(cpu.cpu.sp, sp_before)
            self.assertEqual(cpu.get(cpu.addr("Slingshot_VramTier")), 0x01)
            self.assertEqual(cpu.get(cpu.addr("Slingshot_NmiPending")), 0x01)
            self.assertEqual(bytes(cpu.ram[0x9800 : 0x9800 + 192]), hand_gfx)
            self.assertNotIn("Graphics_LoadChrHalfSlot_Resume", cpu.calls)
            # Clear pending NMI (simulating VBlank upload) and confirm second $0AAA==0 frame does NOT re-queue
            cpu.put(cpu.addr("Slingshot_NmiPending"), 0x00)
            cpu.run_jsl(0x00E3FA, db=0x00, m8=True, x8=True)
            self.assertEqual(cpu.get(cpu.addr("Slingshot_NmiPending")), 0x00)

            # When $0AAA != 0 (actual CHR half-slot room load), tier resets & syncs then resumes $80:E3FF with X == $0AAA
            cpu.put16(0x7E0AAA, 0x0005)
            cpu.put(cpu.addr("Slingshot_VramTier"), 0x01)
            cpu.put(cpu.addr("Slingshot_NmiPending"), 0x00)
            cpu.run_jsl(0x00E3FA, db=0x00, m8=True, x8=True)
            self.assertEqual(cpu.cpu.sp, sp_before)
            self.assertEqual(cpu.cpu.x & 0xFF, 0x05)
            self.assertEqual(cpu.get(cpu.addr("Slingshot_VramTier")), 0x01)
            self.assertEqual(cpu.get(cpu.addr("Slingshot_NmiPending")), 0x01)
            self.assertEqual(bytes(cpu.ram[0x9800 : 0x9800 + 192]), hand_gfx)
            self.assertIn("Graphics_LoadChrHalfSlot_Resume", cpu.calls)
            self.assertEqual(cpu.bad_writes, [])
        finally:
            cpu.close()

    # ------------------------------------------------------------------
    # 5. Menu & HUD Rendering + Codex Cache Key
    # ------------------------------------------------------------------
    def test_menu_hud_and_codex_cache(self) -> None:
        cpu = self._new_cpu()
        try:
            menu_db = cpu.addr("Menu_DrawItemName") >> 16
            # Menu_DrawItemName ($0202=1): "__SLINGSHOT___" in Tier 1, Bow in Tier 2
            cpu.put(0x7E0202, 0x01)
            cpu.put(0x7EF340, 0x02)
            cpu.put(0x7EF3C3, 0x81)
            cpu.run_jsr(cpu.addr("Menu_DrawItemName"), db=menu_db, m8=True, x8=True)
            sl_pc = _lorom_pc(cpu.addr("SlingshotMenuNameWords"))
            self.assertEqual(bytes(cpu.ram[0x1692 : 0x1692 + 28]), self._rom[sl_pc : sl_pc + 28])

            cpu.put(0x7EF3C3, 0x83)
            cpu.run_jsr(cpu.addr("Menu_DrawItemName"), db=menu_db, m8=True, x8=True)
            self.assertNotEqual(bytes(cpu.ram[0x1692 : 0x1692 + 28]), self._rom[sl_pc : sl_pc + 28])

            # HUD_DrawItem (Y box) & HUD_CodexCells (X box) draw $2925/$2926/$2927/$2928 in Tier 1
            cpu.put(0x7EF3C3, 0x81)
            cpu.put(0x7EF340, 0x02)
            cpu.put(0x7EF377, 15)
            cpu.cpu.a = 0x0002
            cpu.cpu.x = 0x0001
            hud_db = cpu.addr("HUD_DrawItem") >> 16
            cpu.run_jsr(cpu.addr("HUD_DrawItem"), bank=hud_db, db=hud_db, m8=False, x8=False)
            self.assertEqual(
                (cpu.get16(0x7EC776), cpu.get16(0x7EC778), cpu.get16(0x7EC7B6), cpu.get16(0x7EC7B8)),
                (0x2925, 0x2926, 0x2927, 0x2928),
            )

            # X-box unmounted Slingshot
            cpu.put(0x7EF3B9, 0x01)
            cpu.put(0x7EF3BB, 0x01)  # ItemBindingSavedX = Bow slot
            cpu.put(0x7E02B2, 0x00)
            cpu.run_jsl(cpu.addr("HUD_CodexCells"), db=0x7E, m8=False, x8=False)
            self.assertEqual(
                (cpu.get16(0x7EC770), cpu.get16(0x7EC772), cpu.get16(0x7EC7B0), cpu.get16(0x7EC7B2)),
                (0x2925, 0x2926, 0x2927, 0x2928),
            )

            # Codex bow key invalidates between Slingshot ($81) and Full Bow ($83)
            cpu.put(0x7EF340, 0x02)
            cpu.put(0x7EF3C3, 0x81)
            cpu.run_jsl(cpu.addr("Slingshot_GetCodexBowKey"), db=0x00, m8=True, x8=True)
            k1 = cpu.cpu.a & 0xFF
            cpu.put(0x7EF3C3, 0x83)
            cpu.run_jsl(cpu.addr("Slingshot_GetCodexBowKey"), db=0x00, m8=True, x8=True)
            k2 = cpu.cpu.a & 0xFF
            self.assertNotEqual(k1, k2)
        finally:
            cpu.close()

    # ------------------------------------------------------------------
    # 6. Pebble Physics, Range Cap, Impact & Damage Scaling
    # ------------------------------------------------------------------
    def test_pebble_physics_and_damage(self) -> None:
        cpu = self._new_cpu()
        try:
            # Range timer init (64 in Tier 1, 0 in Tier 2)
            cpu.put(0x7EF340, 0x02)
            cpu.put(0x7EF3C3, 0x81)
            cpu.cpu.x = 3
            cpu.run_jsl(cpu.addr("Slingshot_OnAddArrow"), db=0x00, m8=True, x8=True)
            self.assertEqual(cpu.get(cpu.addr("Slingshot_PebbleTimers") + 3), 64)
            self.assertEqual(cpu.get(0x7E0C5E + 3), 8)

            cpu.put(0x7EF3C3, 0x83)
            cpu.cpu.x = 3
            cpu.run_jsl(cpu.addr("Slingshot_OnAddArrow"), db=0x00, m8=True, x8=True)
            self.assertEqual(cpu.get(cpu.addr("Slingshot_PebbleTimers") + 3), 0)

            # Tick countdown: 2 -> 1 stays alive ($08A166), 1 -> 0 despawns ($08A24A)
            cpu.stub(0x08A166, "ArrowMove", rts=True)
            cpu.stub(0x08A15A, "SilverSparkle", rts=True)
            cpu.put(0x7EF3C3, 0x81)
            cpu.put(0x7EF340, 0x04)  # even if high bit set, Tier 1 suppresses sparkle & counts down
            cpu.put(0x7E0C4A + 2, 0x09)
            cpu.put(0x7E0C5E + 2, 0x08)
            cpu.put(cpu.addr("Slingshot_PebbleTimers") + 2, 2)
            cpu.cpu.x = 2
            cpu.run_jsr(0x08A152, bank=0x08, db=0x00, m8=True, x8=True)
            self.assertEqual(cpu.get(cpu.addr("Slingshot_PebbleTimers") + 2), 1)
            self.assertEqual(cpu.get(0x7E0C4A + 2), 0x09)
            self.assertNotIn("SilverSparkle", cpu.calls)

            cpu.cpu.x = 2
            cpu.run_jsr(0x08A152, bank=0x08, db=0x00, m8=True, x8=True)
            self.assertEqual(cpu.get(cpu.addr("Slingshot_PebbleTimers") + 2), 0)
            self.assertEqual(cpu.get(0x7E0C4A + 2), 0x00)
            self.assertEqual(cpu.get(0x7E0C5E + 2), 0x00)

            # Wall impact in Slingshot tier despawns cleanly ($0C4A=0, not wall arrow $0A) & plays $08 clink
            cpu.put(0x7E0C4A + 1, 0x09)
            cpu.put(0x7E0C5E + 1, 0x08)
            cpu.put(0x7E03A9 + 1, 0xFF)
            cpu.put(0x7E012E, 0x00)
            cpu.put(cpu.addr("Slingshot_PebbleTimers") + 1, 20)
            cpu.cpu.x = 1
            cpu.cpu.y = 0
            cpu.run_jsr(0x08A206, bank=0x08, db=0x00, m8=True, x8=True)
            self.assertEqual(cpu.get(0x7E0C4A + 1), 0x00)
            self.assertEqual(cpu.get(cpu.addr("Slingshot_PebbleTimers") + 1), 0)
            self.assertEqual(cpu.get(0x7E012E), 0x08)

            # Damage scaling ($0CF2==6 only, < $40 halved, 1 preserved, $40 preserved)
            for tier_flg, class_id, dmg_in, prev_hp, exp_dmg in (
                (0x81, 0x06, 0x08, 0x00, 0x04),
                (0x81, 0x06, 0x02, 0x00, 0x01),
                (0x81, 0x06, 0x01, 0x00, 0x01),
                (0x81, 0x06, 0x40, 0x00, 0x40),
                (0x81, 0x04, 0x08, 0x00, 0x08),
                (0x83, 0x06, 0x08, 0x00, 0x08),
            ):
                cpu.put(0x7EF340, 0x02)
                cpu.put(0x7EF3C3, tier_flg)
                cpu.ram[0x0CF2] = class_id
                cpu.ram[0x0CE2 + 1] = prev_hp
                cpu.cpu.a = dmg_in
                cpu.cpu.x = 1
                cpu.run_jsl(cpu.addr("Slingshot_ScaleDamage"), db=0x00, m8=True, x8=True)
                self.assertEqual(cpu.ram[0x0CE2 + 1], exp_dmg)

            # Silver Arrow damage branch at $06ECC9 blocked in Tier 1, allowed in Tier 3
            cpu.put(0x7EF3C3, 0x81)
            cpu.put(0x7EF340, 0x04)
            cpu.run_jsl(cpu.addr("Slingshot_CheckSilverArrow"), db=0x00, m8=True, x8=True)
            self.assertFalse(cpu.cpu.c)

            cpu.put(0x7EF3C3, 0x83)
            cpu.put(0x7EF340, 0x04)
            cpu.run_jsl(cpu.addr("Slingshot_CheckSilverArrow"), db=0x00, m8=True, x8=True)
            self.assertTrue(cpu.cpu.c)
        finally:
            cpu.close()

    # ------------------------------------------------------------------
    # 7. Epona Mounted Bow Gating
    # ------------------------------------------------------------------
    def test_epona_mounted_bow_gating(self) -> None:
        cpu = self._new_cpu()
        try:
            cpu.put(0x7EF3CC, 0x00)
            cpu.put(0x7E02B2, 0x09)
            cpu.put(0x7E0202, 0x01)
            cpu.put(0x7EF340, 0x02)
            cpu.put(0x7EF377, 20)

            # Blocked in Slingshot tier ($81)
            cpu.put(0x7EF3C3, 0x81)
            cpu.put(0x7E00F4, 0x40)
            cpu.run_jsr(cpu.addr("HorseForm_SuppressMountedButtons"), db=0x7E, m8=True, x8=True)
            self.assertEqual(cpu.get(0x7E00F4) & 0x40, 0x00)

            cpu.put(0x7EF3B9, 0x01)
            cpu.put(0x7EF3BB, 0x01)
            cpu.run_jsl(cpu.addr("HUD_CodexCells"), db=0x7E, m8=False, x8=False)
            self.assertEqual(cpu.get16(0x7EC770), 0x20AA)  # empty while mounted in Slingshot tier

            # Allowed once Full Bow owned ($83)
            cpu.put(0x7EF3C3, 0x83)
            cpu.put(0x7E00F4, 0x40)
            cpu.run_jsr(cpu.addr("HorseForm_SuppressMountedButtons"), db=0x7E, m8=True, x8=True)
            self.assertEqual(cpu.get(0x7E00F4) & 0x40, 0x40)
        finally:
            cpu.close()

    # ------------------------------------------------------------------
    # 8. Staged Chest Proposal Script
    # ------------------------------------------------------------------
    def test_staged_chest_proposal(self) -> None:
        s_dir = self._tmp_path / "chest_stage"

        # Verify BOTH unpatched base ROM ($01:E96E) and compiled OOSX ROM ($68:B880)
        for label, rom_path in (("base", BASE_ROM), ("compiled", self._rom_path)):
            raw = rom_path.read_bytes()
            table_pc, _, _ = chest_stager.resolve_active_chest_table(raw)
            out = s_dir / f"{label}_staged.sfc"
            # Dry-run writes nothing
            rc = chest_stager.main(["--rom", str(rom_path), "--dry-run", "--json"])
            self.assertEqual(rc, 0)
            self.assertFalse(out.exists())

            # Stage produces updated chests at Rm $002A slot[13]=$4E and Rm $0066 slot[37]=$0B
            rc = chest_stager.main([
                "--rom", str(rom_path),
                "--stage-dir", str(s_dir),
                "--output-name", out.name,
            ])
            self.assertEqual(rc, 0)
            staged_bytes = out.read_bytes()
            self.assertEqual(staged_bytes[table_pc + 13 * 3 + 2], 0x4E)
            self.assertEqual(staged_bytes[table_pc + 37 * 3 + 2], 0x0B)

            # Idempotent re-stage produces identical bytes
            out2 = s_dir / f"{label}_staged2.sfc"
            rc = chest_stager.main([
                "--rom", str(out),
                "--stage-dir", str(s_dir),
                "--output-name", out2.name,
            ])
            self.assertEqual(rc, 0)
            self.assertEqual(out2.read_bytes(), staged_bytes)

            # Compare-and-swap --revert reproduces original input bytes bit-for-bit
            rev = s_dir / f"{label}_reverted.sfc"
            orig_d1 = raw[table_pc + 13 * 3 + 2]
            rc = chest_stager.main([
                "--rom", str(out),
                "--revert",
                "--d1-restore", f"0x{orig_d1:02X}",
                "--stage-dir", str(s_dir),
                "--output-name", rev.name,
            ])
            self.assertEqual(rc, 0)
            self.assertEqual(rev.read_bytes(), raw)

            # Idempotent re-revert produces identical bytes
            rev2 = s_dir / f"{label}_reverted2.sfc"
            rc = chest_stager.main([
                "--rom", str(rev),
                "--revert",
                "--d1-restore", f"0x{orig_d1:02X}",
                "--stage-dir", str(s_dir),
                "--output-name", rev2.name,
            ])
            self.assertEqual(rc, 0)
            self.assertEqual(rev2.read_bytes(), raw)

        # Protected target refusal (.yazeproj / Roms)
        self.assertIsNotNone(chest_stager.is_protected_write_target(MAIN_REPO / "Roms/oos168.sfc"))
        self.assertIsNotNone(
            chest_stager.is_protected_write_target(
                Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"
            )
        )

    # ------------------------------------------------------------------
    # 9. Full-System LakeSNES Live-Boot & PPU Visual Proofs
    # ------------------------------------------------------------------
    def test_lakesnes_visual_proofs(self) -> None:
        # Stage ROM with D1/D3 chests updated
        staged_dir = self._tmp_path / "live_stage"
        rc = chest_stager.main([
            "--rom", str(self._rom_path),
            "--stage-dir", str(staged_dir),
            "--output-name", "slingshot_live.sfc",
        ])
        self.assertEqual(rc, 0)
        staged_rom = staged_dir / "slingshot_live.sfc"

        srm_path = self._tmp_path / "showcase.srm"
        srm_path.write_bytes(gsrm.build_showcase_srm())

        hand_gfx = (ROOT / "Data/graphics/items/slingshot_hand.4bpp").read_bytes()
        pebbles_gfx = (ROOT / "Data/graphics/items/slingshot_pebbles.4bpp").read_bytes()
        orig_hand_pc = _lorom_pc(self._labels["Oracle_Slingshot_BowHandRestore"])
        orig_hand = self._rom[orig_hand_pc : orig_hand_pc + 192]

        sess = LakeSnesSession(self._harness_bin, staged_rom)
        try:
            self.assertEqual(sess.cmd(f"LOAD_SRM {srm_path}"), "OK")
            self.assertEqual(sess.cmd("BOOT_SLOT 1"), "OK")

            # Equip Conn's Slingshot (10 pebbles) and warp into D1 Mushroom Grotto (Ent $26 -> Rm $004A)
            sess.write_only("WB 7EF340 02")
            sess.write_only("WB 7EF377 0A")
            sess.write_only("WB 7EF3C3 81")
            sess.write_only("WB 7E0202 01")
            sess.write_only("WB 7EF3BA 01")
            self.assertEqual(sess.cmd("WARP_ENT 26 1"), "OK")

            # Walk into open D1 Mushroom Grotto courtyard and face right
            self.assertEqual(sess.cmd("STEP 44 0010"), "OK")
            self.assertEqual(sess.cmd("STEP 18 0040"), "OK")
            self.assertEqual(sess.cmd("STEP 3 0080"), "OK")
            self.assertEqual(sess.cmd("STEP 6 0000"), "OK")
            state = sess.cmd("STATE")
            self.assertIn("M=07", state, state)
            self.assertIn("RM=004A", state, state)
            self.assertIn("FLG=81", state, state)

            # Verify live WRAM & PPU VRAM carry SlingshotHandGfx and SlingshotPebblesGfx
            self.assertEqual(bytes.fromhex(sess.cmd("RBUF 7E9800 192")), hand_gfx)
            v42a0 = bytes.fromhex(sess.cmd("VRAM_READ 42A0 64"))
            v43a0 = bytes.fromhex(sess.cmd("VRAM_READ 43A0 64"))
            v4630 = bytes.fromhex(sess.cmd("VRAM_READ 4630 16"))
            v4730 = bytes.fromhex(sess.cmd("VRAM_READ 4730 16"))
            self.assertEqual(v42a0, pebbles_gfx[0:128])
            self.assertEqual(v43a0, pebbles_gfx[128:256])
            self.assertEqual(v4630, pebbles_gfx[256:288])
            self.assertEqual(v4730, pebbles_gfx[288:320])

            # Capture 1: D1 Slingshot HUD
            raw_hud = self._tmp_path / "hud.bgra"
            self.assertEqual(sess.cmd(f"PIXELS {raw_hud}"), "OK")
            _, px_hud = _decode_snes_frame_png(raw_hud, self._proof_dir / "01_d1_slingshot_hud.png")
            self.assertGreater(px_hud, 15000)

            # Open Menu (Start = bit 3 = 0x0008), select Bow/Slingshot slot (cell 1) & capture
            self.assertEqual(sess.cmd("STEP 4 0008"), "OK")
            self.assertEqual(sess.cmd("STEP_UNTIL_MOD 0E 40"), "OK")
            self.assertEqual(sess.cmd("STEP 15 0000"), "OK")
            sl_pc = _lorom_pc(self._labels["Oracle_SlingshotMenuNameWords"])
            self.assertEqual(bytes.fromhex(sess.cmd("RBUF 7E1692 28")), self._rom[sl_pc : sl_pc + 28])

            raw_menu = self._tmp_path / "menu.bgra"
            self.assertEqual(sess.cmd(f"PIXELS {raw_menu}"), "OK")
            _, px_menu = _decode_snes_frame_png(raw_menu, self._proof_dir / "02_menu_slingshot_icon.png")
            self.assertGreater(px_menu, 10000)

            # Close Menu (Start) back to D1 Mushroom Grotto
            self.assertEqual(sess.cmd("STEP 4 0008"), "OK")
            self.assertEqual(sess.cmd("STEP_UNTIL_MOD 07 40"), "OK")
            self.assertEqual(sess.cmd("STEP 10 0000"), "OK")

            # Fire stone pebble with Y (bit 1 = 0x0002) and step until draw animation spawns projectile
            self.assertEqual(sess.cmd("STEP 3 0002"), "OK")
            anc_ids = b""
            for _ in range(30):
                self.assertEqual(sess.cmd("STEP 1 0000"), "OK")
                anc_ids = bytes.fromhex(sess.cmd("RBUF 7E0C4A 10"))
                if 0x09 in anc_ids:
                    break
            self.assertIn(0x09, anc_ids, f"No pebble projectile active in $0C4A: {anc_ids.hex()}")
            # Advance 10 frames past the 4 invisible pull-back frames ($0C5E 8->0) so pebble flies cleanly
            self.assertEqual(sess.cmd("STEP 10 0000"), "OK")
            anc_ids = bytes.fromhex(sess.cmd("RBUF 7E0C4A 10"))
            timers_adr = self._labels["Oracle_Slingshot_PebbleTimers"]
            timers = bytes.fromhex(sess.cmd(f"RBUF {timers_adr:06X} 10"))
            self.assertIn(0x09, anc_ids, f"Pebble disappeared prematurely: {anc_ids.hex()}")
            idx = anc_ids.index(0x09)
            self.assertGreater(timers[idx], 35)
            oam_pebble = sess.cmd("OAM_DUMP")
            self.assertTrue(len(oam_pebble) > 0, "Expected visible pebble OAM tile in VRAM $42A0/$43A0 range")

            raw_fire = self._tmp_path / "fire.bgra"
            self.assertEqual(sess.cmd(f"PIXELS {raw_fire}"), "OK")
            _, px_fire = _decode_snes_frame_png(raw_fire, self._proof_dir / "03_d1_slingshot_fire_pebble.png")
            self.assertGreater(px_fire, 15000)

            # Let pebble expire naturally (64 frames max -> zero embedded wall arrow $0A)
            self.assertEqual(sess.cmd("STEP 75 0000"), "OK")
            anc_after = bytes.fromhex(sess.cmd("RBUF 7E0C4A 10"))
            self.assertNotIn(0x09, anc_after)
            self.assertNotIn(0x0A, anc_after)

            # Upgrade to Full Bow & Arrow ($0B) as awarded by D3 Kalyxo Castle
            sess.write_only("WB 7E02D8 0B")
            sess.write_only("WB 7EF340 02")
            prev_tmp = self._labels["Oracle_Slingshot_PrevBowTmp"]
            sess.write_only(f"WB {prev_tmp:06X} 02")
            post_jsl = self._labels["Oracle_Slingshot_PostReceiptSram"]
            ret = sess.cmd(f"JSL {post_jsl:06X} 0 0 B 1 1 0 5000")
            self.assertTrue(ret.startswith("RET 0 "), ret)
            self.assertEqual(sess.cmd("STEP 12 0000"), "OK")

            # Verify hand & VRAM restored cleanly to Full Bow & Arrow
            self.assertEqual(bytes.fromhex(sess.cmd("RBUF 7E9800 192")), orig_hand)
            v42a0_bow = bytes.fromhex(sess.cmd("VRAM_READ 42A0 64"))
            v43a0_bow = bytes.fromhex(sess.cmd("VRAM_READ 43A0 64"))
            self.assertNotEqual(v42a0_bow, pebbles_gfx[0:128])
            self.assertNotEqual(v43a0_bow, pebbles_gfx[128:256])

            raw_bow_hud = self._tmp_path / "bow_hud.bgra"
            self.assertEqual(sess.cmd(f"PIXELS {raw_bow_hud}"), "OK")
            _, px_bhud = _decode_snes_frame_png(raw_bow_hud, self._proof_dir / "04_d3_bow_upgrade_hud.png")
            self.assertGreater(px_bhud, 15000)

            # Open Menu -> confirm Bow & Arrow icon + "BOW" text
            self.assertEqual(sess.cmd("STEP 4 0008"), "OK")
            self.assertEqual(sess.cmd("STEP_UNTIL_MOD 0E 40"), "OK")
            self.assertEqual(sess.cmd("STEP 15 0000"), "OK")
            self.assertNotEqual(bytes.fromhex(sess.cmd("RBUF 7E1692 28")), self._rom[sl_pc : sl_pc + 28])

            raw_bow_menu = self._tmp_path / "bow_menu.bgra"
            self.assertEqual(sess.cmd(f"PIXELS {raw_bow_menu}"), "OK")
            _, px_bmenu = _decode_snes_frame_png(raw_bow_menu, self._proof_dir / "05_d3_bow_upgrade_menu.png")
            self.assertGreater(px_bmenu, 10000)

            # Close Menu & fire full arrow (`Y`), confirming timer remains 0 (unlimited arrow range)
            self.assertEqual(sess.cmd("STEP 4 0008"), "OK")
            self.assertEqual(sess.cmd("STEP_UNTIL_MOD 07 40"), "OK")
            self.assertEqual(sess.cmd("STEP 10 0000"), "OK")
            self.assertEqual(sess.cmd("STEP 3 0002"), "OK")
            anc_bow = b""
            for _ in range(30):
                self.assertEqual(sess.cmd("STEP 1 0000"), "OK")
                anc_bow = bytes.fromhex(sess.cmd("RBUF 7E0C4A 10"))
                if 0x09 in anc_bow:
                    break
            self.assertIn(0x09, anc_bow, f"No arrow active in $0C4A: {anc_bow.hex()}")
            self.assertEqual(sess.cmd("STEP 10 0000"), "OK")
            anc_bow = bytes.fromhex(sess.cmd("RBUF 7E0C4A 10"))
            timers_bow = bytes.fromhex(sess.cmd(f"RBUF {timers_adr:06X} 10"))
            self.assertIn(0x09, anc_bow, f"Arrow disappeared prematurely: {anc_bow.hex()}")
            self.assertEqual(timers_bow[anc_bow.index(0x09)], 0)
            oam_arrow = sess.cmd("OAM_DUMP")
            self.assertTrue(len(oam_arrow) > 0, "Expected visible arrow OAM tile")

            raw_bow_fire = self._tmp_path / "bow_fire.bgra"
            self.assertEqual(sess.cmd(f"PIXELS {raw_bow_fire}"), "OK")
            _, px_bfire = _decode_snes_frame_png(raw_bow_fire, self._proof_dir / "06_d3_bow_fire_arrow.png")
            self.assertGreater(px_bfire, 15000)
        finally:
            sess.close()


if __name__ == "__main__":
    unittest.main()
