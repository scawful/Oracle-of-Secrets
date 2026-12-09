#!/usr/bin/env python3
"""End-to-end tests for 3BPP Option C ($DF-$FE per-world OOSG v1 window):
  1. OOSG v1 header ($0F:FED0..$0F:FEEF), plane-first SOA window tables ($5D:FC00..$5D:FD7F),
     fail-closed validation, ledger uniqueness/capacity, and HackManifest fields.
  2. Compiled 65816 CPU ABI & register/P preservation for all GfxSheet_GetPtr_* entry points
     across worlds 0..3 (LW/DW/Special/Dungeon), $8A >= $C0 fallback, $FF sentinel,
     EonOwl, AbyssGbc_RemapBg, WallSel_RemapBg, and Yaze-saved row retention.
  3. stage_gfx_sheet_reclaim.py dry-run, $D6 reclaim idempotency, --fold-f6, and path guards.
  4. Byte-identical LakeSNES VRAM ($0000-$7FFF words) before vs after Option C across
     LW (OW $30), DW (OW $63), Special (SW $90), D4 (Zora Temple), and WallSel kit (Glacia Estate)
     (lakesnes-indicative pending Mesen confirmation).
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

REPO_ROOT = Path(__file__).resolve().parents[1]
MAIN_CHECKOUT = Path("/Users/scawful/src/hobby/oracle-of-secrets")
TESTS_DIR = Path(__file__).resolve().parent
DEFAULT_LAKESNES = Path(os.environ.get("LAKESNES_DIR", "/Users/scawful/src/hobby/lakesnes"))
DEFAULT_ASAR = Path("/Users/scawful/src/third_party/asar-repo/build/asar/bin/asar")

for p in (TESTS_DIR, REPO_ROOT / "Scripts" / "Build", REPO_ROOT / "Scripts" / "Generate",
          REPO_ROOT / "Scripts" / "Proposals", REPO_ROOT / "Scripts" / "Tools"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import check_sprite_sheet_compat as cssc  # noqa: E402
import gfx_ledger  # noqa: E402
import generate_hack_manifest as ghm  # noqa: E402
import lz2  # noqa: E402
import scene_intent_common as sic  # noqa: E402
import sheet_codec  # noqa: E402
import sheet_overrides  # noqa: E402
import sheet_table  # noqa: E402
import stage_gfx_sheet_reclaim as reclaim  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402
from test_special_ow_quality import _assemble, _compile_lakesnes, _run_call, snes_to_pc  # noqa: E402


PPU_VRAM_SHIM_C = r"""
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <stdbool.h>
#include "snes.h"

typedef struct {
  Snes* snes;
} LsCtx;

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

uint8_t ls_read_wram(LsCtx* ctx, uint32_t addr24) {
  return ctx->snes->ram[addr24 & 0x1FFFF];
}

void ls_write_wram(LsCtx* ctx, uint32_t addr24, uint8_t val) {
  ctx->snes->ram[addr24 & 0x1FFFF] = val;
}

void ls_read_vram(LsCtx* ctx, uint16_t* out_words) {
  memcpy(out_words, ctx->snes->ppu->vram, 0x8000 * sizeof(uint16_t));
}
"""

BTN = {"Start": 3, "Up": 4, "Down": 5, "Left": 6, "Right": 7, "A": 8}


def find_asar() -> Path | None:
    for cand in (
        Path(os.environ.get("ASAR_BIN", "")) if os.environ.get("ASAR_BIN") else None,
        Path(shutil.which("asar")) if shutil.which("asar") else None,
        DEFAULT_ASAR,
    ):
        if cand and cand.is_file():
            return cand
    return None


def find_base_rom() -> Path | None:
    for cand in (
        Path(os.environ.get("OOS_BASE_ROM", "")) if os.environ.get("OOS_BASE_ROM") else None,
        Path("/tmp/gfx_w4_baseline/ro_base_168.sfc"),
        REPO_ROOT / "Roms" / "oos168.sfc",
        MAIN_CHECKOUT / "Roms" / "oos168.sfc",
    ):
        if cand and cand.is_file():
            return cand
    return None


def find_lakesnes() -> Path | None:
    for cand in (DEFAULT_LAKESNES, REPO_ROOT.parent / "lakesnes", Path("/Users/scawful/src/hobby/LakeSnes")):
        if (cand / "snes" / "cpu.c").is_file() and (cand / "snes" / "ppu.c").is_file():
            return cand
    return None


def clone_tree_at_ref(dst: Path, ref: str | None) -> None:
    """Populate `dst` with either git archive `ref` or current REPO_ROOT dirty worktree."""
    dst.mkdir(parents=True, exist_ok=True)
    archive_ref = ref or "HEAD"
    proc = subprocess.run(["git", "-C", str(REPO_ROOT), "archive", archive_ref], stdout=subprocess.PIPE, check=True)
    subprocess.run(["tar", "-x", "-C", str(dst)], input=proc.stdout, check=True)
    if ref is None:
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


def build_rom_from_tree(tree_dir: Path, base_rom: Path, asar: Path, out_rom: Path, out_sym: Path) -> str:
    import hashlib
    z3ed = shutil.which("z3ed") or str(Path.home() / ".local" / "bin" / "z3ed")
    base_copy = out_rom.parent / f"ro_{out_rom.stem}.sfc"
    shutil.copy2(base_rom, base_copy)
    base_bytes = base_copy.read_bytes()
    is_rev5 = (
        len(base_bytes) >= 0x14700A
        and base_bytes[0x147000:0x147008] == b"OOSOW192"
        and int.from_bytes(base_bytes[0x147008:0x14700A], "little") == 5
    )
    proj_ctx: Path | None = None
    if is_rev5:
        spec_rel = "Data/graphics/source_sprite_sheets.json"
        spec_file = tree_dir / spec_rel
        proj_ctx = out_rom.parent / f"ctx_{out_rom.stem}.yaze"
        spec_sha1 = hashlib.sha1(spec_file.read_bytes()).hexdigest() if spec_file.is_file() else ""
        lines = [
            "[files]",
            f"rom_filename={base_copy.name}",
            f"code_folder={os.path.relpath(tree_dir, proj_ctx.parent)}",
            "[feature_flags]",
            "experimental_page_tile16=true",
        ]
        if spec_sha1:
            lines += [
                "[graphics_sheets]",
                f"source_spec={spec_rel}",
                f"source_spec_sha1={spec_sha1}",
            ]
        proj_ctx.write_text("\n".join(lines) + "\n", encoding="utf-8")
    lyra_cmd = [
        sys.executable, str(tree_dir / "Scripts" / "Build" / "lyra_native_loaders.py"),
        "--rom", str(base_copy),
        "--constants", str(tree_dir / ".cache" / "special_overworld_reader_constants.asm"),
        "--build-cache", str(tree_dir / ".cache"),
    ]
    if is_rev5 and proj_ctx is not None:
        lyra_cmd.extend(["--experimental-page-tile16", "--project-context", str(proj_ctx)])
    d4_cmd = [
        sys.executable, str(tree_dir / "Scripts" / "Rooms" / "d4_water_rooms.py"),
        "--derive-saved", "--root", str(tree_dir),
        "--source", str(base_copy), "--output", str(tree_dir / "Dungeons" / "generated"),
    ]
    if Path(z3ed).is_file():
        lyra_cmd.extend(["--z3ed", z3ed])
        d4_cmd.extend(["--z3ed", z3ed])
    subprocess.run(lyra_cmd, cwd=tree_dir, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    subprocess.run(d4_cmd, cwd=tree_dir, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    shutil.copyfile(base_copy, out_rom)
    res = subprocess.run(
        [str(asar), "--no-title-check", "--symbols=wla", f"--symbols-path={out_sym}", "Oracle_main.asm", str(out_rom)],
        cwd=tree_dir, check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    if res.returncode != 0:
        raise AssertionError(f"asar failed ({tree_dir}):\n{res.stdout}\n{res.stderr}")
    if (tree_dir / ".cache" / "special_overworld_native_source.json").is_file():
        seal_cmd = [
            sys.executable, str(tree_dir / "Scripts" / "Build" / "lyra_native_loaders.py"),
            "--rom", str(base_copy), "--seal-compiled", str(out_rom), "--symbols", str(out_sym),
            "--build-cache", str(tree_dir / ".cache"),
        ]
        if is_rev5 and proj_ctx is not None:
            seal_cmd.extend(["--experimental-page-tile16", "--project-context", str(proj_ctx)])
        if Path(z3ed).is_file():
            seal_cmd.extend(["--z3ed", z3ed])
        subprocess.run(seal_cmd, cwd=tree_dir, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if (tree_dir / ".cache" / "binaries" / "special-overworld-directory.bin").is_file():
            shutil.copyfile(base_copy, out_rom)
            res = subprocess.run(
                [str(asar), "--no-title-check", "--symbols=wla", f"--symbols-path={out_sym}", "Oracle_main.asm", str(out_rom)],
                cwd=tree_dir, check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            if res.returncode != 0:
                raise AssertionError(f"asar pass-2 failed ({tree_dir}):\n{res.stdout}\n{res.stderr}")
    return res.stdout + "\n" + res.stderr


class VramRunner:
    def __init__(self, lib: C.CDLL, rom_bytes: bytes):
        self.lib = lib
        self._buf = (C.c_uint8 * len(rom_bytes)).from_buffer_copy(rom_bytes)
        self.ctx = lib.ls_create(C.cast(self._buf, C.c_void_p), len(rom_bytes))
        assert self.ctx

    def close(self) -> None:
        if self.ctx:
            self.lib.ls_destroy(self.ctx)
            self.ctx = None

    def r8(self, addr: int) -> int:
        return self.lib.ls_read_wram(self.ctx, addr)

    def r16(self, addr: int) -> int:
        return self.r8(addr) | (self.r8(addr + 1) << 8)

    def w8(self, addr: int, val: int) -> None:
        self.lib.ls_write_wram(self.ctx, addr, val & 0xFF)

    def w16(self, addr: int, val: int) -> None:
        self.w8(addr, val & 0xFF)
        self.w8(addr + 1, (val >> 8) & 0xFF)

    def step(self, n: int = 1, buttons: list[str] | None = None) -> None:
        if buttons:
            for b in buttons:
                self.lib.ls_set_button(self.ctx, BTN[b], 1)
        for _ in range(n):
            self.lib.ls_run_frame(self.ctx)
        if buttons:
            for b in buttons:
                self.lib.ls_set_button(self.ctx, BTN[b], 0)

    def tap(self, btn: str, hold: int = 4, settle: int = 10) -> None:
        self.step(2)
        self.step(hold, [btn])
        self.step(settle)

    def until(self, pred, max_frames: int = 1500, step: int = 4) -> bool:
        for _ in range(0, max_frames, step):
            if pred():
                return True
            self.step(step)
        return pred()

    def dismiss_dialog(self) -> None:
        for _ in range(40):
            if self.r8(0x7E0010) == 0x0E:
                self.tap("A", 4, 12)
            elif self.r8(0x7E0010) in (0x07, 0x09, 0x0B) and self.r8(0x7E0011) == 0 and self.r8(0x7E0013) == 0x0F:
                self.step(6)
                if self.r8(0x7E0010) in (0x07, 0x09):
                    return
            else:
                self.step(6)

    def boot_new_game(self) -> None:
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
        # Step outside house once so intro story state settles cleanly
        self.w16(0x7E00A0, 0x0104)
        for a in (0x7E010A, 0x7E04AA, 0x7E009B, 0x7E0011, 0x7E00B0):
            self.w8(a, 0)
        self.w8(0x7E0013, 0x80)
        self.w8(0x7E0010, 0x08)
        assert self.until(lambda: self.r8(0x7E0010) in (0x09, 0x0B, 0x0E) and self.r8(0x7E0013) == 0x0F, 900, 2)
        self.dismiss_dialog()

    def ow_warp(self, rom_bytes: bytes, area: int, lx: int, ly: int) -> None:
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
        for addr in (0x7E03F0, 0x7E003A, 0x7E0300, 0x7E0301, 0x7E037A, 0x7E005D, 0x7E03EF, 0x7E02E4, 0x7E00B0, 0x7E0011, 0x7E009B):
            self.w8(addr, 0)
        self.w8(0x7E0013, 0x80)
        self.w8(0x7E0010, 0x08)
        assert self.until(lambda: self.r8(0x7E0010) in (0x09, 0x0B, 0x0E) and self.r8(0x7E0013) == 0x0F, 900, 2)
        self.dismiss_dialog()
        assert self.r8(0x7E0010) in (0x09, 0x0B)
        self.step(12)

    def dungeon_warp(self, entrance: int, expected_room: int) -> None:
        self.w8(0x7E010E, entrance & 0xFF)
        self.w8(0x7E010F, (entrance >> 8) & 0xFF)
        self.w8(0x7E010A, 1)
        self.w8(0x7E04AA, 0)
        self.w8(0x7E001B, 1)
        self.w8(0x7E0011, 0)
        self.w8(0x7E00B0, 0)
        self.w8(0x7E0010, 0x05)
        assert self.until(
            lambda: self.r8(0x7E0010) == 0x07
            and self.r8(0x7E0011) == 0
            and self.r8(0x7E0013) == 0x0F
            and self.r16(0x7E00A0) == expected_room,
            900, 2,
        )
        self.step(12)

    def vram_bytes(self) -> bytes:
        words = (C.c_uint16 * 0x8000)()
        self.lib.ls_read_vram(self.ctx, C.cast(words, C.c_void_p))
        return bytes(words)


class Gfx3BppWindowCompiledTests(unittest.TestCase):
    def test_65816_window_dispatch_abi_and_yaze_persistence(self) -> None:
        asar = find_asar()
        lakesnes = find_lakesnes()
        if asar is None or lakesnes is None:
            raise unittest.SkipTest("Missing asar or lakesnes sources")

        buf = bytearray(0x400000)

        def put_sheet(bank_pc: int, hi_pc: int, lo_pc: int, idx: int, snes24: int) -> None:
            buf[bank_pc + idx] = (snes24 >> 16) & 0xFF
            buf[hi_pc + idx] = (snes24 >> 8) & 0xFF
            buf[lo_pc + idx] = snes24 & 0xFF

        # Populate vanilla rows 0..$DE so !GfxSheet_BaseTable == 1 triggers cleanly
        for i in range(0xDF):
            put_sheet(0x004F80, 0x00505F, 0x00513E, i, 0x908000 + i * 0x10)
            put_sheet(0x11FD00, 0x11FE00, 0x11FF00, i, 0x908000 + i * 0x10)
        # Seed pre-existing Yaze/DragonShip rows on Bank $23
        put_sheet(0x11FD00, 0x11FE00, 0x11FF00, 0xFA, 0xA3F2A2)
        put_sheet(0x11FD00, 0x11FE00, 0x11FF00, 0xFB, 0xA3F6E8)
        put_sheet(0x11FD00, 0x11FE00, 0x11FF00, 0xFC, 0xA3A4BC)

        asm_src = f"""
lorom
!DISABLE_SPRITES = 0
!DISABLE_DUNGEON = 1
!ENABLE_MINISH_WORLD_CONTENT = 0
!WALLSEL_GFX = 1
org $5A8000
Oracle_AbyssGbc_RemapBg:
  ; When $7E040A == #$00EE and Y == #$EC, redirect $C8..$CA -> $CA9999
  PHA
  LDA.l $7E040A : CMP.b #$EE : BNE .ret
  CPY.w #$00EC : BNE .ret
  LDA.b #$99 : STA.b $C8 : STA.b $C9
  LDA.b #$CA : STA.b $CA
.ret:
  PLA : RTL

Oracle_EonOwl_ArrivalSheet:
  ; Caller has M=8, X=8, DB=$00. When $040A == #$77 and Y == #$10, rewrite Y -> #$12.
  CPY.b #$10 : BNE .owl_ret
  LDA.w $040A : CMP.b #$77 : BNE .owl_ret
  LDY.b #$12
.owl_ret:
  RTL

WallSel_RemapBg:
  ; When $7E0AA2 == #$17 and $C8..$C9 == $9999, rewrite -> $C51234
  PHA
  LDA.l $7E0AA2 : CMP.b #$17 : BNE .ws_ret
  LDA.b #$34 : STA.b $C8
  LDA.b #$12 : STA.b $C9
  LDA.b #$C5 : STA.b $CA
.ws_ret:
  PLA : RTL

incsrc "{REPO_ROOT / 'Core' / 'gfx_sheet_table.asm'}"

; Distinct pointers sharing global slot $DF across all 4 worlds + $FE in world=3
org $5DFC00+(0*32)+0 : db $C7
org $5DFCA0+(0*32)+0 : db $AA
org $5DFD40+(0*32)+0 : db $10

org $5DFC00+(1*32)+0 : db $C7
org $5DFCA0+(1*32)+0 : db $BB
org $5DFD40+(1*32)+0 : db $20

org $5DFC00+(2*32)+0 : db $C7
org $5DFCA0+(2*32)+0 : db $CC
org $5DFD40+(2*32)+0 : db $30

org $5DFC00+(3*32)+0 : db $C7
org $5DFCA0+(3*32)+0 : db $DD
org $5DFD40+(3*32)+0 : db $40

org $5DFC00+(3*32)+($FE-$DF) : db $C5
org $5DFCA0+(3*32)+($FE-$DF) : db $EE
org $5DFD40+(3*32)+($FE-$DF) : db $50

; Sky NPC sprite sheets ($F7 Loomi spr-rel $84, $F8 Wind Tribe spr-rel $85) in W2+W3
; sharing IDs with DW Windmill BG ($F7/$F8) in W1 without collision.
org $5DFC00+(1*32)+($F7-$DF) : db $C7
org $5DFCA0+(1*32)+($F7-$DF) : db $9F
org $5DFD40+(1*32)+($F7-$DF) : db $B9

org $5DFC00+(2*32)+($F7-$DF) : db $C4
org $5DFCA0+(2*32)+($F7-$DF) : db $80
org $5DFD40+(2*32)+($F7-$DF) : db $00

org $5DFC00+(3*32)+($F7-$DF) : db $C4
org $5DFCA0+(3*32)+($F7-$DF) : db $80
org $5DFD40+(3*32)+($F7-$DF) : db $00

org $5DFC00+(2*32)+($F8-$DF) : db $C4
org $5DFCA0+(2*32)+($F8-$DF) : db $84
org $5DFD40+(2*32)+($F8-$DF) : db $80

org $5DFC00+(3*32)+($F8-$DF) : db $C4
org $5DFCA0+(3*32)+($F8-$DF) : db $84
org $5DFD40+(3*32)+($F8-$DF) : db $80

; OOSG v2 World 4 (Minish): $DF claimed, $E1 unclaimed.
org $5DFC00+(4*32)+0 : db $C8
org $5DFCA0+(4*32)+0 : db $91
org $5DFD40+(4*32)+0 : db $22
"""
        # Source-spec window_worlds as sheet_overrides.py emits them. The
        # fixture's !ENABLE_MINISH_WORLD_CONTENT = 0 drops the flagged rows.
        asm_src += "\n".join(sheet_overrides.world_select_lines(
            [(0x13, 4, "ENABLE_MINISH_WORLD_CONTENT"), (0xBE, 4, None)],
            [(0x0C9, 0, None), (0x104, 4, None), (0x150, 2, "ENABLE_MINISH_WORLD_CONTENT")],
        )) + "\n"
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            rom, labels = _assemble(td_p, "gfx_window", buf, asm_src)
            lib = _compile_lakesnes(td_p)

            def read24(fx: Fixture, dp: int) -> int:
                return fx.get(0x7E0000 + dp) | (fx.get(0x7E0000 + dp + 1) << 8) | (fx.get(0x7E0000 + dp + 2) << 16)

            empty_snes = labels["GfxSheet_EmptyStream"]

            # 1. All 4 worlds select distinct pointers for the SAME sheet $DF ($6C sprite-rel = $DF-$73)
            for indoors, area, expected in (
                (0x00, 0x00, 0xC7AA10),  # LW start
                (0x00, 0x30, 0xC7AA10),  # LW Docks
                (0x00, 0x3F, 0xC7AA10),  # LW boundary
                (0x00, 0x40, 0xC7BB20),  # DW start
                (0x00, 0x63, 0xC7BB20),  # DW
                (0x00, 0x7F, 0xC7BB20),  # DW boundary
                (0x00, 0x80, 0xC7CC30),  # Special start
                (0x00, 0x90, 0xC7CC30),  # Special Sky
                (0x00, 0xBF, 0xC7CC30),  # Special boundary
                (0x01, 0x00, 0xC7DD40),  # Dungeon ($1B=1) overrides LW $8A
                (0xFF, 0x90, 0xC7DD40),  # Dungeon ($1B!=0) overrides Special $8A
            ):
                for fn_name, y_arg, dp in (
                    ("GfxSheet_GetPtr_BgCA", 0xDF, 0xC8),
                    ("GfxSheet_GetPtr_Spr", 0xDF - 0x73, 0x00),
                    ("GfxSheet_GetPtr_SprCA", 0xDF - 0x73, 0xC8),
                ):
                    fx = Fixture(lib, rom, labels)
                    fx.put(0x7E001B, indoors)
                    fx.put(0x7E008A, area)
                    _run_call(fx, labels[fn_name], x=0x5A, y=y_arg, m16=False, x16=False, db=0x00, carry=True)
                    self.assertEqual(read24(fx, dp), expected, f"{fn_name} in=0x{indoors:02X} area=0x{area:02X}")
                    self.assertEqual(fx.cpu.x, 0x5A, f"{fn_name} clobbered X")
                    self.assertEqual(fx.cpu.y, y_arg, f"{fn_name} clobbered Y")
                    self.assertTrue(fx.cpu.mf and fx.cpu.xf and fx.cpu.c, f"{fn_name} did not restore P flags")
                    self.assertEqual(fx.cpu.dp, 0x0000, f"{fn_name} clobbered DP")

            # GfxSheet_GetPtr_Default preserves registers/P and loads global sheet $73 -> $00..$02
            fx = Fixture(lib, rom, labels)
            _run_call(fx, labels["GfxSheet_GetPtr_Default"], x=0x5A, y=0x33, m16=False, x16=False, db=0x00, carry=True)
            self.assertEqual(read24(fx, 0x00), 0x908000 + 0x73 * 0x10)
            self.assertEqual(fx.cpu.x, 0x5A)
            self.assertEqual(fx.cpu.y, 0x33)
            self.assertTrue(fx.cpu.mf and fx.cpu.xf and fx.cpu.c)

            # 2. Unclaimed window slot -> empty stream; $FF sentinel -> empty stream; $8A >= $C0 -> global fallback
            fx = Fixture(lib, rom, labels)
            fx.put(0x7E001B, 0x00)
            fx.put(0x7E008A, 0x30)
            _run_call(fx, labels["GfxSheet_GetPtr_BgCA"], y=0xE1, m16=False, x16=False, db=0x00)
            self.assertEqual(read24(fx, 0xC8), empty_snes)

            fx = Fixture(lib, rom, labels)
            _run_call(fx, labels["GfxSheet_GetPtr_Spr"], y=0xFF - 0x73, m16=False, x16=False, db=0x00)
            self.assertEqual(read24(fx, 0x00), empty_snes)

            # $8A = $C0 falls back safely to global Bank $23 ($FA -> Dragon Ship $A3F2A2)
            fx = Fixture(lib, rom, labels)
            fx.put(0x7E001B, 0x00)
            fx.put(0x7E008A, 0xC0)
            _run_call(fx, labels["GfxSheet_GetPtr_BgCA"], y=0xFA, m16=False, x16=False, db=0x00)
            self.assertEqual(read24(fx, 0xC8), 0xA3F2A2)

            # 3. Special $FA/$FB/$FC migrated into world=2 while $FE in world=3 resolves to $C5EE50
            for sid, exp in ((0xFA, 0xA3F2A2), (0xFB, 0xA3F6E8), (0xFC, 0xA3A4BC)):
                fx = Fixture(lib, rom, labels)
                fx.put(0x7E001B, 0x00)
                fx.put(0x7E008A, 0xB5)
                _run_call(fx, labels["GfxSheet_GetPtr_BgCA"], y=sid, m16=False, x16=False, db=0x00)
                self.assertEqual(read24(fx, 0xC8), exp)

            fx = Fixture(lib, rom, labels)
            fx.put(0x7E001B, 0x01)
            _run_call(fx, labels["GfxSheet_GetPtr_BgCA"], y=0xFE, m16=False, x16=False, db=0x00)
            self.assertEqual(read24(fx, 0xC8), 0xC5EE50)

            # 3b. Sprite-relative Loomi ($F7 -> Y=$84) & Wind Tribe ($F8 -> Y=$85) resolve cleanly
            #     in World 2 (Sky Islands) and World 3 (Temple Interior) without colliding with W1 DW Windmill.
            for indoors, area, spr_y, expected in (
                (0x00, 0x63, 0xF7 - 0x73, 0xC79FB9),  # W1 DW Windmill
                (0x00, 0x85, 0xF7 - 0x73, 0xC48000),  # W2 Sky Loomi
                (0x01, 0x90, 0xF7 - 0x73, 0xC48000),  # W3 Interior Loomi
                (0x00, 0x87, 0xF8 - 0x73, 0xC48480),  # W2 Sky Wind Tribe
                (0x01, 0x90, 0xF8 - 0x73, 0xC48480),  # W3 Interior Wind Tribe
            ):
                for fn_name, dp in (("GfxSheet_GetPtr_Spr", 0x00), ("GfxSheet_GetPtr_SprCA", 0xC8)):
                    fx = Fixture(lib, rom, labels)
                    fx.put(0x7E001B, indoors)
                    fx.put(0x7E008A, area)
                    _run_call(fx, labels[fn_name], x=0x3C, y=spr_y, m16=False, x16=False, db=0x00, carry=True)
                    self.assertEqual(read24(fx, dp), expected, f"{fn_name} in={indoors} area={area:02X} y={spr_y:02X}")
                    self.assertEqual(fx.cpu.x, 0x3C)
                    self.assertEqual(fx.cpu.y, spr_y)

            # 3c. OOSG v2 world-select: header, default map worlds identical to v1,
            #     a map moved to World 4, room overrides, flag-off rows dropped.
            hdr = rom[0x07FED0:0x07FEF0]
            self.assertEqual(hdr[0:4], b"OOSG")
            self.assertEqual(int.from_bytes(hdr[4:6], "little"), 2)
            self.assertEqual((hdr[6], hdr[7], hdr[8]), (0xDF, 32, 5))
            self.assertEqual(int.from_bytes(hdr[10:12], "little"), 0xA0)
            self.assertEqual(int.from_bytes(hdr[0x1C:0x20], "little"), 0x5DFDE0)
            self.assertEqual(labels["GfxSheet_EmptyStream"] - labels["GfxSheet_WindowIdx"], 46)
            maps, rooms = gfx_ledger.read_oosg_world_select(bytes(rom))
            self.assertEqual(maps, [4 if m == 0xBE else m >> 6 for m in range(0xC0)])
            self.assertEqual(rooms, {0x0C9: 0, 0x104: 4})
            sel = snes_to_pc(0x5DFDE0)
            self.assertEqual(rom[sel + 0xC2 + 6:sel + 0x122], b"\xFF" * (0x60 - 6))
            self.assertEqual(gfx_ledger.read_oosg_window_ptrs(bytes(rom))[4], {0xDF: snes_to_pc(0xC89122)})
            for indoors, room, area, sid, exp in (
                (0x00, 0x0000, 0xBE, 0xDF, 0xC89122),    # map $BE -> World 4 row
                (0x00, 0x0000, 0xBE, 0xE1, empty_snes),  # World 4 row unclaimed -> empty stream
                (0x00, 0x0000, 0xBF, 0xDF, 0xC7CC30),    # neighbour $BF stays World 2
                (0x00, 0x0000, 0x13, 0xDF, 0xC7AA10),    # flag-off map entry: World 0
                (0x01, 0x0104, 0x00, 0xDF, 0xC89122),    # room $104 -> World 4
                (0x01, 0x00C9, 0x40, 0xDF, 0xC7AA10),    # room $0C9 -> World 0
                (0x01, 0x0105, 0x00, 0xDF, 0xC7DD40),    # unlisted room: Dungeon
                (0x01, 0x0150, 0x00, 0xDF, 0xC7DD40),    # flag-off room entry: Dungeon
                (0x01, 0x0004, 0x00, 0xDF, 0xC7DD40),    # same low byte as $104: Dungeon
                (0x00, 0x0104, 0xFF, 0xFA, 0xA3F2A2),    # $8A >= $C0 -> global row
            ):
                for fn_name, y_arg, dp in (
                    ("GfxSheet_GetPtr_BgCA", sid, 0xC8),
                    ("GfxSheet_GetPtr_Spr", sid - 0x73, 0x00),
                    ("GfxSheet_GetPtr_SprCA", sid - 0x73, 0xC8),
                ):
                    fx = Fixture(lib, rom, labels)
                    fx.put(0x7E001B, indoors)
                    fx.put(0x7E00A0, room & 0xFF)
                    fx.put(0x7E00A1, room >> 8)
                    fx.put(0x7E008A, area)
                    _run_call(fx, labels[fn_name], x=0x5A, y=y_arg, m16=False, x16=False, db=0x00, carry=True)
                    msg = f"{fn_name} in={indoors} room=0x{room:03X} area=0x{area:02X} sid=0x{sid:02X}"
                    self.assertEqual(read24(fx, dp), exp, msg)
                    self.assertEqual(fx.cpu.x, 0x5A, msg)
                    self.assertEqual(fx.cpu.y, y_arg, msg)
                    self.assertTrue(fx.cpu.mf and fx.cpu.xf and fx.cpu.c, msg)
                    self.assertEqual(fx.cpu.dp, 0x0000, msg)

            # 4. EonOwl, AbyssGbc_RemapBg, WallSel_RemapBg hooks preserved cleanly
            fx = Fixture(lib, rom, labels)
            fx.put(0x7E040A, 0x77)
            _run_call(fx, labels["GfxSheet_GetPtr_SprCA"], y=0x10, m16=False, x16=False, db=0x00)
            self.assertEqual(read24(fx, 0xC8), 0x908000 + (0x12 + 0x73) * 0x10)

            fx = Fixture(lib, rom, labels)
            fx.put(0x7E001B, 0x01)
            fx.put(0x7E040A, 0xEE)
            fx.put(0x7E0AA2, 0x17)
            _run_call(fx, labels["GfxSheet_GetPtr_BgCA"], y=0xEC, m16=False, x16=False, db=0x00)
            self.assertEqual(read24(fx, 0xC8), 0xC51234)

            # 5. Staged Yaze edit preservation: simulate Yaze writing (world=0, $E5) = $C6ABCD onto ROM,
            #    re-assembling Core/gfx_sheet_table.asm on top, and verifying $C6ABCD persists!
            staged = bytearray(rom)
            yaze_idx = 0 * 32 + (0xE5 - 0xDF)
            staged[snes_to_pc(0x5DFC00) + yaze_idx] = 0xC6
            staged[snes_to_pc(0x5DFCA0) + yaze_idx] = 0xAB
            staged[snes_to_pc(0x5DFD40) + yaze_idx] = 0xCD
            reasm_src = f"""
lorom
!DISABLE_SPRITES = 0
!DISABLE_DUNGEON = 1
!ENABLE_MINISH_WORLD_CONTENT = 0
!WALLSEL_GFX = 0
org $5A8000
Oracle_AbyssGbc_RemapBg:
  RTL
Oracle_EonOwl_ArrivalSheet:
  RTL
incsrc "{REPO_ROOT / 'Core' / 'gfx_sheet_table.asm'}"
"""
            rom2, _ = _assemble(td_p, "yaze_persist", staged, reasm_src)
            ptrs = gfx_ledger.read_oosg_window_ptrs(rom2)
            self.assertEqual(ptrs[0][0xDF], snes_to_pc(0xC7AA10))
            self.assertEqual(ptrs[0][0xE5], snes_to_pc(0xC6ABCD))
            # A staged v2 base keeps its World 4 rows and world-select block.
            self.assertEqual(ptrs[4], {0xDF: snes_to_pc(0xC89122)})
            self.assertEqual(gfx_ledger.read_oosg_world_select(rom2), (maps, rooms))

            # 6. A staged v1 base (yaze-saved v1 header + 4-world tables) upgrades to v2:
            #    rows copied into the stride-$A0 planes, World 4 empty, default world-select.
            v1 = bytearray(buf)
            v1[0x07FED0:0x07FEF0] = (
                b"OOSG" + (1).to_bytes(2, "little") + bytes((0xDF, 32, 4, 0))
                + (0x80).to_bytes(2, "little") + (0x5DFC00).to_bytes(4, "little")
                + (0x23FD00).to_bytes(4, "little") + (0x23FE00).to_bytes(4, "little")
                + (0x23FF00).to_bytes(4, "little") + bytes(4)
            )
            for w, slot, ptr in ((0, 0xE5 - 0xDF, 0xC6ABCD), (3, 0xFE - 0xDF, 0xC5EE50), (2, 0, 0xC7CC30)):
                for plane, shift in ((0, 16), (1, 8), (2, 0)):
                    v1[snes_to_pc(0x5DFC00) + plane * 0x80 + w * 32 + slot] = (ptr >> shift) & 0xFF
            rom3, _ = _assemble(td_p, "oosg_v1_upgrade", v1, reasm_src)
            self.assertEqual(int.from_bytes(rom3[0x07FED4:0x07FED6], "little"), 2)
            ptrs3 = gfx_ledger.read_oosg_window_ptrs(rom3)
            self.assertEqual(ptrs3[0], {0xE5: snes_to_pc(0xC6ABCD)})
            self.assertEqual(ptrs3[2], {0xDF: snes_to_pc(0xC7CC30)})
            self.assertEqual(ptrs3[3], {0xFE: snes_to_pc(0xC5EE50)})
            self.assertEqual(ptrs3[4], {})
            self.assertEqual(gfx_ledger.read_oosg_world_select(rom3), ([m >> 6 for m in range(0xC0)], {}))

    def test_stage_gfx_sheet_reclaim_safety_and_fold_f6(self) -> None:
        base_rom = find_base_rom()
        if base_rom is None:
            raise unittest.SkipTest("Missing oos168.sfc")

        # Protected paths must refuse unconditionally
        for bad in (
            MAIN_CHECKOUT / "Roms" / "oos168.sfc",
            Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"),
        ):
            with self.assertRaises(reclaim.StagingSafetyError):
                reclaim.check_protected_write_path(bad)

        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "reclaim_test.sfc"
            shutil.copyfile(base_rom, work)
            before_bytes = work.read_bytes()

            # Dry-run writes nothing
            rc = reclaim.main(["--rom", str(work)])
            self.assertEqual(rc, 0)
            self.assertEqual(work.read_bytes(), before_bytes)

            # Real apply repoints $D6 ($63 -> $61), then second apply is a 0-change no-op
            buf = bytearray(before_bytes)
            repointed, f6_applied, _, _ = reclaim.apply_reclaim(buf, fold_f6=False)
            self.assertGreater(len(repointed), 0)
            self.assertFalse(f6_applied)
            repointed2, _, _, _ = reclaim.apply_reclaim(buf, fold_f6=False)
            self.assertEqual(repointed2, [])

            # Fold Pit22 $F6 into sheet $64 slots (4, 7, 16) on a ROM where OW $22 slot 4 == $F6
            gf6 = REPO_ROOT / "Data" / "graphics" / "pit22" / "gF6.txt"
            buf_f6 = bytearray(before_bytes)
            if buf_f6[reclaim.OW22_SLOT4_PC] != 0xF6:
                with self.assertRaises(reclaim.StagingInvariantError):
                    reclaim.apply_reclaim(bytearray(before_bytes), fold_f6=True, gf6_path=gf6)
                buf_f6[reclaim.OW22_SLOT4_PC] = 0xF6
            _, did_f6, old_len, new_len = reclaim.apply_reclaim(buf_f6, fold_f6=True, gf6_path=gf6)
            self.assertTrue(did_f6)
            self.assertIsNotNone(old_len)
            self.assertIsNotNone(new_len)
            new_snes = sheet_table.ptr(bytes(buf_f6), 0x64)
            new_pc = sheet_table.pc(new_snes)
            self.assertGreaterEqual(new_pc, 0x118000)
            self.assertLess(new_pc + new_len, 0x11C000)
            self.assertEqual(buf_f6[reclaim.OW22_SLOT4_PC], 0x64)
            # Round-trip decompressed sheet $64 confirms all 3 gF6 tiles landed at (4, 7, 16)
            raw64, _ = lz2.decompress(bytes(buf_f6), new_pc, max_output=0x600)
            self.assertEqual(len(raw64), 0x600)
            src_grid = sheet_codec.text_to_grid(gf6.read_text(encoding="utf-8"))
            dst_grid = sheet_codec.sheet_to_grid(raw64)
            for tidx in reclaim.F6_TILE_INDICES:
                c, r = tidx % 16, tidx // 16
                for ty in range(8):
                    for tx in range(8):
                        self.assertEqual(dst_grid[r * 8 + ty][c * 8 + tx], src_grid[r * 8 + ty][c * 8 + tx])

    def test_world_aware_sprite_sheet_compat_for_sky_and_dungeon_windows(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "Data" / "graphics").mkdir(parents=True)
            (root / "Data" / "graphics" / "source_sprite_sheets.json").write_text(
                json.dumps({
                    "sheets": [
                        {"global_sheet": "0xDF", "source": "sky_overworld/gDF_cliffs.txt", "worlds": [2]},
                        {"global_sheet": "0xDF", "source": "d4_zora/atlas-DF.txt", "worlds": [3]},
                        {"global_sheet": "0xF7", "source": "abyss_windmill/gF7.txt", "worlds": [1]},
                        {"global_sheet": "0xF7", "source": "sprites/gF7_loomi.txt", "worlds": [2, 3]},
                        {"global_sheet": "0xF8", "source": "sprites/gF8_wind_tribe.txt", "worlds": [2, 3]},
                    ]
                }),
                encoding="utf-8",
            )
            by_world = cssc.load_custom_3bpp_sprite_sheets_by_world(root)
            self.assertEqual(by_world[0], set())
            self.assertEqual(by_world[1], set())
            self.assertEqual(by_world[2], {0xF7, 0xF8})
            self.assertEqual(by_world[3], {0xDF, 0xF7, 0xF8})
            # $F7/$F8 pass in W2 and W3 spritesets, but fail in W1 (where $F7/$F8 are BG windmill sheets)
            self.assertEqual(cssc._check_sheet_format([0xB0, 0x80, 0xF7, 0xF8], by_world[2]), [])
            self.assertEqual(cssc._check_sheet_format([0xB0, 0x80, 0xF7, 0xF8], by_world[3]), [])
            self.assertEqual(len(cssc._check_sheet_format([0xB0, 0x80, 0xF7, 0xF8], by_world[1])), 2)
            # $DF passes in W3 (D4 Zora sprite), fails in W2 (Sky Cloud Cliffs BG)
            self.assertEqual(cssc._check_sheet_format([0xDF, 0x00, 0x00, 0x00], by_world[3]), [])
            self.assertEqual(len(cssc._check_sheet_format([0xDF, 0x00, 0x00, 0x00], by_world[2])), 1)

    def test_oosg_manifest_and_lakesnes_vram_identical_before_vs_after(self) -> None:
        asar = find_asar()
        base_rom = find_base_rom()
        lakesnes = find_lakesnes()
        if asar is None or base_rom is None or lakesnes is None:
            raise unittest.SkipTest("Missing asar, oos168.sfc, or lakesnes C sources")

        # Determine exact pre-Option-C baseline commit (merge-base with post-b1/beta2-integrated-20261121)
        before_ref = os.environ.get("OOS_BEFORE_REF")
        if not before_ref:
            try:
                mb = subprocess.check_output(
                    ["git", "-C", str(REPO_ROOT), "merge-base", "HEAD", "post-b1/beta2-integrated-20261121"],
                    text=True,
                ).strip()
                head = subprocess.check_output(["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], text=True).strip()
                before_ref = mb if mb and (mb != head or subprocess.check_output(["git", "-C", str(REPO_ROOT), "status", "--porcelain"], text=True).strip()) else "HEAD^1"
            except subprocess.CalledProcessError:
                before_ref = "b44f73da"

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            before_tree = td_p / "before_tree"
            after_tree = td_p / "after_tree"
            clone_tree_at_ref(before_tree, before_ref)
            clone_tree_at_ref(after_tree, None)

            before_rom = td_p / "before.sfc"
            before_sym = td_p / "before.sym"
            after_rom = td_p / "after.sfc"
            after_sym = td_p / "after.sym"
            before_log = build_rom_from_tree(before_tree, base_rom, asar, before_rom, before_sym)
            after_log = build_rom_from_tree(after_tree, base_rom, asar, after_rom, after_sym)

            # 1. Verify Bank $2B delta == 0 B
            m_before = re.search(r"Bank2B Free Space:\s+(\d+)\s+bytes", before_log)
            m_after = re.search(r"Bank2B Free Space:\s+(\d+)\s+bytes", after_log)
            self.assertIsNotNone(m_before)
            self.assertIsNotNone(m_after)
            self.assertEqual(int(m_after.group(1)), int(m_before.group(1)), "Bank $2B delta must be 0 B")

            # 2. Verify compiled OOSG header + window pointers + manifest consistency
            after_bytes = after_rom.read_bytes()
            before_bytes = before_rom.read_bytes()
            self.assertEqual(after_bytes[0x07FED0:0x07FED4], b"OOSG")
            self.assertEqual(int.from_bytes(after_bytes[0x07FED4:0x07FED6], "little"), 1)
            self.assertEqual(after_bytes[0x07FED6:0x07FED9], bytes((0xDF, 32, 4)))
            self.assertEqual(int.from_bytes(after_bytes[0x07FEDA:0x07FEDC], "little"), 128)
            self.assertEqual(int.from_bytes(after_bytes[0x07FEDC:0x07FEE0], "little"), 0x005DFC00)
            self.assertEqual(int.from_bytes(after_bytes[0x07FEE0:0x07FEE4], "little"), 0x0023FD00)
            self.assertEqual(int.from_bytes(after_bytes[0x07FEE4:0x07FEE8], "little"), 0x0023FE00)
            self.assertEqual(int.from_bytes(after_bytes[0x07FEE8:0x07FEEC], "little"), 0x0023FF00)

            ptrs = gfx_ledger.read_oosg_window_ptrs(after_bytes)
            for sid in (0xE3, 0xE4, 0xE5, 0xE6, 0xF6, 0xFA):
                self.assertIn(sid, ptrs[0])
            for sid in (0xF7, 0xF8, 0xFA, 0xFB):
                self.assertIn(sid, ptrs[1])
            for sid in (0xE4, 0xE5, 0xE6, 0xE7, 0xEB, 0xEC, 0xED, 0xEE, 0xEF, 0xF0, 0xF1, 0xF2, 0xF5, 0xF9):
                self.assertIn(sid, ptrs[2])
            for sid in (0xDF, 0xE0, 0xE1, 0xE2, 0xE7, 0xE8, 0xE9, 0xEA, 0xF3, 0xF4, 0xFA, 0xFB, 0xFD, 0xFE):
                self.assertIn(sid, ptrs[3])

            is_rev5 = (
                len(base_rom.read_bytes()) >= 0x14700A
                and base_rom.read_bytes()[0x147000:0x147008] == b"OOSOW192"
                and int.from_bytes(base_rom.read_bytes()[0x147008:0x14700A], "little") == 5
            )
            manifest = ghm.generate_manifest(
                after_tree,
                rom_path=after_rom,
                dev_rom_path=base_rom,
                experimental_page_tile16=is_rev5,
            )
            self.assertEqual(
                manifest["graphics_sheet_regions"]["allocation_regions"],
                [
                    {"start": "0x5DA000", "end": "0x5DC000"},
                    {"start": "0x5DE000", "end": "0x5DFC00"},
                ],
            )
            win = manifest["graphics_sheet_window"]
            self.assertEqual(win["header_snes"], "0x0FFED0")
            self.assertEqual(win["window_tables_snes"], "0x5DFC00")
            self.assertEqual(win["window_tables_pc"], "0x2EFC00")
            self.assertEqual(win["window_tables_size"], 480)
            self.assertEqual(win["header_version"], 2)
            self.assertEqual(win["world_count"], 5)
            self.assertEqual(win["plane_stride"], 160)
            # Claimed window row bytes are tracked in owned_banks["0x5D"] + reserved_sheets;
            # OOSG header $0FFED0..$0FFEF0 is protected in protected_regions; unclaimed slots stay writable.
            prot_ranges = [(int(r["start"], 16), int(r["end"], 16)) for r in manifest["protected_regions"]["regions"]]
            is_protected = lambda a: any(lo <= a < hi for lo, hi in prot_ranges)
            self.assertTrue(is_protected(0x0FFED0))
            self.assertTrue(is_protected(0x0FFEEF))
            bank5d = next(b for b in manifest["owned_banks"]["banks"] if b["bank"] == "0x5D")
            self.assertEqual(bank5d["ownership"], "shared")
            claimed_5d_starts = {
                int(r["start"], 16)
                for r in bank5d["regions"]
                if r["source"].startswith(("Core/Generated/", "Dungeons/"))
            }
            self.assertIn(0x5DFC04, claimed_5d_starts)     # LW $E3 claimed
            self.assertNotIn(0x5DFC00, claimed_5d_starts)  # LW $DF unclaimed
            lw_reserved = set(win["worlds"][0]["reserved_sheets"])
            self.assertIn("0xE3", lw_reserved)
            self.assertNotIn("0xDF", lw_reserved)

            # 3. Compile LakeSNES PPU VRAM shim and prove byte-identical VRAM across all 4 worlds
            shim_c = td_p / "vram_shim.c"
            shim_c.write_text(PPU_VRAM_SHIM_C)
            shim_so = td_p / "libvram_shim.dylib"
            sources = sorted((lakesnes / "snes").glob("*.c"))
            subprocess.run(
                ["cc", "-shared", "-fPIC", "-O2", f"-I{lakesnes / 'snes'}", str(shim_c),
                 *[str(s) for s in sources], "-o", str(shim_so)],
                check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
            lib = C.CDLL(str(shim_so))
            lib.ls_create.argtypes = [C.c_void_p, C.c_int]
            lib.ls_create.restype = C.c_void_p
            lib.ls_destroy.argtypes = [C.c_void_p]
            lib.ls_set_button.argtypes = [C.c_void_p, C.c_int, C.c_int]
            lib.ls_run_frame.argtypes = [C.c_void_p]
            lib.ls_read_wram.argtypes = [C.c_void_p, C.c_uint32]
            lib.ls_read_wram.restype = C.c_uint8
            lib.ls_write_wram.argtypes = [C.c_void_p, C.c_uint32, C.c_uint8]
            lib.ls_read_vram.argtypes = [C.c_void_p, C.c_void_p]

            scenes = [
                ("LW_OW_30_Docks", lambda r, b: r.ow_warp(b, 0x30, 256, 256)),
                ("DW_OW_63_Swamp", lambda r, b: r.ow_warp(b, 0x63, 256, 256)),
                ("Special_SW_90", lambda r, b: r.ow_warp(b, 0x90, 256, 256)),
                ("Dungeon_D4_ZoraTemple", lambda r, b: r.dungeon_warp(0x25, 0x0028)),
                ("Dungeon_WallSel_GlaciaKit", lambda r, b: r.dungeon_warp(0x34, 0x00DB)),
            ]
            rb = VramRunner(lib, before_bytes)
            ra = VramRunner(lib, after_bytes)
            try:
                rb.boot_new_game()
                ra.boot_new_game()
                for name, action in scenes:
                    with self.subTest(scene=name):
                        action(rb, before_bytes)
                        action(ra, after_bytes)
                        vb = rb.vram_bytes()
                        va = ra.vram_bytes()
                        if vb != va:
                            diffs = [i for i in range(len(vb)) if vb[i] != va[i]]
                            self.fail(
                                f"LakeSNES VRAM mismatch in {name} (lakesnes-indicative): "
                                f"{len(diffs)} differing bytes, first at byte 0x{diffs[0]:04X} "
                                f"(word 0x{diffs[0] >> 1:04X}): before=0x{vb[diffs[0]]:02X} after=0x{va[diffs[0]]:02X}"
                            )
            finally:
                rb.close()
                ra.close()


if __name__ == "__main__":
    unittest.main()
