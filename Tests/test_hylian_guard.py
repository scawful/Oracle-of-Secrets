#!/usr/bin/env python3
"""Asar + LakeSnes compiled 65816 tests for Multi-Tier Minish Cap Hylian Spear Guards."""
from __future__ import annotations

import argparse
import ctypes as C
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lakesnes_cache import find_lakesnes as _cache_find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))
import build_hylian_guard_art as guard_art  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402

SPR_Y, SPR_X, SPR_YH, SPR_XH = 0x0D00, 0x0D10, 0x0D20, 0x0D30
SPR_YSPD, SPR_XSPD = 0x0D40, 0x0D50
SPR_ACTION, SPR_FRAME = 0x0D80, 0x0D90
SPR_GFX, SPR_MISCC = 0x0DC0, 0x0DE0
SPR_TYPE, SPR_SUBTYPE, SPR_NBROAM = 0x0E20, 0x0E30, 0x0E40
SPR_FLASH = 0x0B89
SPR_ROOM = 0x0E90  # SprMiscD / SprRoom in stalfos_patrol

OAM_BUF = 0x0800
OAM_HI_BUF = 0x0A20

VRAM_STATE = 0x7F57D8
LAST_AREA = 0x7F57D9
LAST_IND = 0x7F57DA
PAL_SYNCED = 0x7F57DB
PAL_IND = 0x7F57DC
CACHE_FRAME = 0x7F57DE
CACHE_VAL = 0x7F57DF
PAL_C7 = 0x7F57E4

PALB_SPR5A = 0x7EC4A0
PALB_SPR5B = 0x7EC4B0
PAL_SPR5A = 0x7EC6A0

EXPECTED_INDIGO_WORDS = (0x7FFF, 0x32FB, 0x1D93, 0x369E, 0x14A5, 0x69AE, 0x40E7)


def find_lakesnes() -> Path | None:
    return _cache_find_lakesnes(root=ROOT)


def parse_sym(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
        if m and ":" not in m.group(3):
            labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


def lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


HARNESS_ASM = r"""
lorom
incsrc "Util/macros.asm"
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"
!DISABLE_ITEMS = 0
!OOS_UNITTEST_HYLIAN_GUARD = 1

incsrc "Core/structs.asm"
incsrc "Core/sram.asm"
incsrc "Core/symbols.asm"
PALB_SPR5A = $7EC4A0
PAL_SPR5A  = $7EC6A0
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

; Stub D3 capture wrapper (the D3 prison is always built)
Guard_CheckDamageToLink_CaptureWrapper = $30FE10

; Synthetic LoadDayNightPaletteEffect matching Overworld/time_system.asm ABI (M=16, X=16):
; writes raw word outdoors at daytime/indoors/pause, or halves brightness at night hour $14 outdoors.
org $30FE20
LoadDayNightPaletteEffect:
  PHA
  SEP #$20
  LDA.b $1B : BNE .raw
  LDA.b $10 : CMP.b #$05 : BCC .raw : CMP.b #$12 : BCS .raw
  LDA.l TimeState.Hours : CMP.b #$14 : BNE .raw
    REP #$20 : PLA
    AND.w #$7BDE : LSR A
    STA.l $7EC300, X
    RTL
.raw
  REP #$20 : PLA
  STA.l $7EC300, X
  RTL

org $318000
incsrc "Sprites/Enemies/hylian_guard.asm"
incsrc "Sprites/Enemies/stalfos_patrol.asm"
"""


def build_test_rom() -> tuple[bytes, dict[str, int], str]:
    asar = shutil.which("asar")
    if not asar:
        raise AssertionError("asar binary required")
    with tempfile.TemporaryDirectory(prefix="oos-hylian-asm-") as tmp:
        td = Path(tmp)
        src, rom_path, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(HARNESS_ASM, encoding="utf-8")

        # 4MB LoROM image (covers Bank $5E at PC 0x2F0000..0x2F7FFF)
        base = bytearray(0x400000)

        # Seed exact vanilla Bank $05 guard bytes asserted by hylian_guard.asm
        # Both parry hooks replace JSL $06EB5E. The shared sprite-cast
        # fixture must carry these native bytes before assembling the hooks.
        for address in (0x05CBE9, 0x05CC6E):
            pc = lorom_pc(address)
            base[pc:pc + 4] = bytes.fromhex("22 5E EB 06")
        # $05:CCD8 ($44 draw): LDY #$0C : JSR $B160
        base[lorom_pc(0x05CCD8) : lorom_pc(0x05CCD8) + 5] = bytes([0xA0, 0x0C, 0x20, 0x60, 0xB1])
        # $05:D195 ($48 draw): LDY #$0C : JSR $B160
        base[lorom_pc(0x05D195) : lorom_pc(0x05D195) + 5] = bytes([0xA0, 0x0C, 0x20, 0x60, 0xB1])
        # $05:BD81 ($4B draw): LDA $0DC0, X : STA $06
        base[lorom_pc(0x05BD81) : lorom_pc(0x05BD81) + 5] = bytes([0xBD, 0xC0, 0x0D, 0x85, 0x06])
        # $05:CBE9 / $05:CC6E ($45 / $44 parry): JSL Guard_ParrySwordAttacks ($06EB5E)
        base[lorom_pc(0x05CBE9) : lorom_pc(0x05CBE9) + 4] = bytes([0x22, 0x5E, 0xEB, 0x06])
        base[lorom_pc(0x05CC6E) : lorom_pc(0x05CC6E) + 4] = bytes([0x22, 0x5E, 0xEB, 0x06])
        # $05:CBF6 / $05:CC7B ($45 / $44 body contact): JSL Sprite_CheckDamageToLink_long ($06F121)
        base[lorom_pc(0x05CBF6) : lorom_pc(0x05CBF6) + 4] = bytes([0x22, 0x21, 0xF1, 0x06])
        base[lorom_pc(0x05CC7B) : lorom_pc(0x05CC7B) + 4] = bytes([0x22, 0x21, 0xF1, 0x06])
        # $05:C67F: RTL (used by Bank $05 RTS trampoline in stalfos_patrol & Draw44/Draw48)
        base[lorom_pc(0x05C67F)] = 0x6B
        # $06:E812 (Sprite_CheckTileProperty): PHX : TYX : LDA.l $1DF6CF, X : PLX
        base[lorom_pc(0x06E812) : lorom_pc(0x06E812) + 7] = bytes([0xDA, 0xBB, 0xBF, 0xCF, 0xF6, 0x1D, 0xFA])
        # Vanilla GeneralizedSpriteTileInteraction ($1DF6CF): $00=walkable, $01/$09=solid, $08/$4B=00
        gsti_pc = lorom_pc(0x1DF6CF)
        for tt, val in ((0x00, 0x00), (0x01, 0x01), (0x08, 0x00), (0x09, 0x01), (0x4B, 0x00)):
            base[gsti_pc + tt] = val

        # Seed realistic SpriteBlockset entries at $00DB57 (4 bytes/entry, Slot 1 = byte +1):
        #   $03 OW Castle Field  -> Slot 1 = $49 (Sheet $BC Hylian)
        #   $04 OW Garrison      -> Slot 1 = $49 (Sheet $BC Hylian)
        #   $0E OW Ph2 Stalfos   -> Slot 1 = $0D (Sheet $80 Stalfos)
        #   $11 OW Wayward Ph0   -> Slot 1 = $0D (Sheet $80 Stalfos)
        #   $41 UW Castle $D0    -> Slot 1 = $49 (Sheet $BC Hylian)
        #   $61 UW Kalyxo Castle -> Slot 1 = $49 (Sheet $BC Hylian, >= $40 tests 16-bit X!)
        #   $64 UW Dragon Ship   -> Slot 1 = $0D (Sheet $80 Stalfos, >= $40!)
        blk_pc = lorom_pc(0x00DB57)
        for ss, slot1 in (
            (0x03, 0x49), (0x04, 0x49), (0x0E, 0x0D), (0x11, 0x0D),
            (0x41, 0x49), (0x61, 0x49), (0x64, 0x0D),
        ):
            base[blk_pc + ss * 4 + 1] = slot1

        rom_path.write_bytes(base)
        res = subprocess.run(
            [asar, "--no-title-check", "-I" + str(ROOT), "--symbols=wla",
             f"--symbols-path={sym}", str(src), str(rom_path)],
            cwd=str(ROOT), capture_output=True, text=True, errors="replace",
        )
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        return rom_path.read_bytes(), parse_sym(sym), res.stdout + res.stderr


def lakesnes_lib():
    return load_lakesnes_lib(root=ROOT, cpu_cls=Cpu, optional=True)


class Harness:
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.vram = bytearray(0x10000)
        self.io: dict[int, int] = {}
        self.dma_transfers: list[tuple[int, int, int, bytes]] = []
        self.stubs: dict[int, str] = {}
        self.stub_ops: dict[int, int] = {}
        self.calls: list[str] = []
        self.parry_points: list[tuple[int, int]] = []
        self.illegal_bank_accesses: list[tuple[str, int]] = []
        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents
        self._install_stubs()

    def _install_stubs(self) -> None:
        # JSL/JML targets returning RTL ($6B)
        for addr, name in (
            (0x06EB5E, "Guard_ParrySwordAttacks"),
            (0x06F121, "Sprite_CheckDamageToLink_long"),
            (0x30FE10, "Guard_CheckDamageToLink_CaptureWrapper"),
            (0x05CCE5, "Guard44_ShadowTail"),
            (0x05D1A9, "Guard48_ShadowTail"),
            (0x05BE05, "Guard4B_ShadowTail"),
            (0x05C68C, "Guard_DrawShadow"),
        ):
            self.stubs[addr] = name
            self.stub_ops[addr] = 0x6B
        # Bank $05 RTS targets returning RTS ($60)
        for addr, name in (
            (0x05B160, "Vanilla44_48_HeadDraw"),
            (0x05C6DE, "Guard_AnimateHead"),
            (0x05CA09, "Guard_AnimateBody"),
            (0x05CB64, "Guard_AnimateWeapon"),
        ):
            self.stubs[addr] = name
            self.stub_ops[addr] = 0x60

    @staticmethod
    def ram_offset(addr: int) -> int | None:
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return addr - 0x7E0000
        # Strict LoROM hardware rule: ONLY banks $00-$3F and $80-$BF mirror low WRAM!
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def read(self, addr: int) -> int:
        if addr in self.stubs:
            self.calls.append(self.stubs[addr])
            if addr == 0x06EB5E:
                bx = self.ram[0x0FAB]
                by = self.ram[0x0FAA]
                self.parry_points.append((
                    bx - 256 if bx >= 128 else bx,
                    by - 256 if by >= 128 else by,
                ))
            return self.stub_ops[addr]
        off = self.ram_offset(addr)
        if off is not None:
            return self.ram[off]
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if (bank & 0x7F) < 0x40 and 0x2100 <= lo <= 0x43FF:
            return self.io.get(lo, 0)
        if (bank & 0x7F) >= 0x40 and lo < 0x8000 and bank not in (0x7E, 0x7F):
            self.illegal_bank_accesses.append(("R", addr))
            return 0
        if lo >= 0x8000:
            pc = lorom_pc(addr)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def write(self, addr: int, val: int) -> None:
        val &= 0xFF
        off = self.ram_offset(addr)
        if off is not None:
            self.ram[off] = val
            return
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if (bank & 0x7F) < 0x40 and 0x2100 <= lo <= 0x43FF:
            self.io[lo] = val
            if lo == 0x420B and (val & 0x01):
                vm_word = self.io.get(0x2116, 0) | (self.io.get(0x2117, 0) << 8)
                src = (
                    self.io.get(0x4302, 0)
                    | (self.io.get(0x4303, 0) << 8)
                    | (self.io.get(0x4304, 0) << 16)
                )
                sz = self.io.get(0x4305, 0) | (self.io.get(0x4306, 0) << 8)
                data = bytes(self.read(src + i) for i in range(sz))
                self.dma_transfers.append((vm_word, src, sz, data))
                vbyte = (vm_word * 2) & 0xFFFF
                self.vram[vbyte : vbyte + sz] = data
            return
        if (bank & 0x7F) >= 0x40 and lo < 0x8000 and bank not in (0x7E, 0x7F):
            self.illegal_bank_accesses.append(("W", addr))

    def get(self, addr: int) -> int:
        return self.read(addr)

    def put(self, addr: int, val: int) -> None:
        self.write(addr, val)

    def get16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def put16(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def call_jsl(
        self,
        addr: int,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int = 0x05,
        m8: bool = True,
        x8: bool = True,
        nested_return: bool = False,
        max_steps: int = 8000,
    ) -> dict[str, int]:
        c = self.cpu
        c.e = False
        c.mf = m8
        c.xf = x8
        c.c = False
        c.z = False
        c.n = False
        c.v = False
        c.d = False
        c.i = True
        c.dp = 0x0000
        c.db = db
        c.a = a & (0xFF if m8 else 0xFFFF)
        c.x = x & (0xFF if x8 else 0xFFFF)
        c.y = y & (0xFF if x8 else 0xFFFF)
        # Push sentinel RTL return address $00:F000 (pc-1 = $EFFF)
        sp = 0x1FFF
        if nested_return:
            self.ram[sp] = 0x00
            self.ram[sp - 1] = 0xEF
            self.ram[sp - 2] = 0xFF
            sp -= 3
        self.ram[sp] = 0x00
        self.ram[sp - 1] = 0xEF
        self.ram[sp - 2] = 0xFF
        c.sp = sp - 3
        c.k = (addr >> 16) & 0xFF
        c.pc = addr & 0xFFFF

        for steps in range(max_steps):
            if c.k == 0x00 and c.pc == 0xF000:
                return {
                    "a": c.a, "x": c.x, "y": c.y, "db": c.db,
                    "c": int(bool(c.c)), "mf": int(bool(c.mf)), "xf": int(bool(c.xf)),
                    "sp": c.sp, "steps": steps,
                }
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Timeout calling ${addr:06X}, stopped at ${c.k:02X}:{c.pc:04X}")

    def setup_oam(self, sx: int = 100, sy: int = 100, prop: int = 0x20, slots: int = 8, slot: int = 0) -> None:
        self.put16(0x0000, sx & 0xFFFF)
        self.put16(0x0002, sy & 0xFFFF)
        self.put(0x0005, prop)
        self.put16(0x0090, OAM_BUF)
        self.put16(0x0092, OAM_HI_BUF)
        self.put(SPR_NBROAM + slot, slots)
        # Pre-fill OAM with sentinel garbage to ensure unused slots get cleanly hidden
        for i in range(slots * 4):
            self.put(OAM_BUF + i, 0xAA)
        for i in range(slots):
            self.put(OAM_HI_BUF + i, 0x00)
        # Sentinel on shadow slot right after allocated slots
        self.put(OAM_BUF + slots * 4 + 1, 0x77)

    def read_oam_slots(self, count: int) -> list[dict[str, int]]:
        out = []
        for i in range(count):
            b = OAM_BUF + i * 4
            hi = self.get(OAM_HI_BUF + i)
            x_lo = self.get(b)
            x9 = x_lo | ((hi & 1) << 8)
            if x9 >= 256:
                x9 -= 512
            out.append({
                "slot": i,
                "x": x9,
                "y": self.get(b + 1),
                "chr": self.get(b + 2),
                "prop": self.get(b + 3),
                "size": (hi >> 1) & 1,
                "hi": hi,
            })
        return out

    def stream_all_vram(self) -> None:
        self.put(0x0010, 0x07)  # Indoor/Gameplay module
        self.put16(0x0ADC, 0x1234)
        for _ in range(8):
            self.call_jsl(self.labels["HylianGuard_NmiUpload"], db=0x00, m8=True, x8=False)


def render_snes_oam_canvas(
    vram: bytes,
    oam_entries: list[dict[str, int]],
    indigo_words: tuple[int, ...],
    *,
    ox: int,
    oy: int,
    w: int = 36,
    h: int = 40,
) -> Image.Image:
    """Software-render real LakeSnes OAM entries using real DMA'd VRAM + live SNES palettes."""
    pals = {
        1: kit.palette_words_to_rgb(guard_art.SP1_WORDS),
        2: kit.palette_words_to_rgb(guard_art.LW_SP2_WORDS),
        4: kit.palette_words_to_rgb(guard_art.LW_SP4_WORDS),
        5: kit.palette_words_to_rgb((0,) + indigo_words + (0,) * 8),
    }
    cv = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = cv.load()

    # SNES priority: lower OAM slot draws ON TOP -> paint in reverse slot order!
    for ent in reversed(oam_entries):
        if ent["y"] == 0xF0:
            continue
        pal_id = (ent["prop"] >> 1) & 0x07
        pal = pals.get(pal_id, pals[1])
        hflip = bool(ent["prop"] & 0x40)
        vflip = bool(ent["prop"] & 0x80)
        page = ent["prop"] & 0x01
        size = 16 if ent["size"] else 8
        chr_base = ent["chr"]
        base_x = ent["x"] - ox
        base_y = ent["y"] - oy

        # Decode 1x1 (8x8) or 2x2 (16x16) tiles directly from VRAM!
        grid = kit.new_grid(size, size, 0)
        sub_dim = 2 if size == 16 else 1
        for ty in range(sub_dim):
            for tx in range(sub_dim):
                tid = (chr_base + ty * 16 + tx) & 0xFF
                voff = (0x4000 + page * 0x1000) * 2 + tid * 32
                t = kit.decode_tile_4bpp(vram, voff)
                for r in range(8):
                    grid[ty * 8 + r][tx * 8 : tx * 8 + 8] = t[r]

        for y in range(size):
            sy = (size - 1 - y) if vflip else y
            for x in range(size):
                sx = (size - 1 - x) if hflip else x
                v = grid[sy][sx]
                if v:
                    dx, dy = base_x + x, base_y + y
                    if 0 <= dx < w and 0 <= dy < h:
                        px[dx, dy] = pal[v] + (255,)
    return cv


def render_compiled_preview(out_path: Path) -> None:
    """Drive real LakeSnes 65816 code (NMI DMA + TryDraw/Draw44/Draw48/Draw4B) -> 4x PNG."""
    lib = lakesnes_lib()
    assert lib is not None, "LakeSnes library required for compiled preview"
    rom, labels, _ = build_test_rom()
    h = Harness(lib, rom, labels)
    h.put(0x001B, 0x01)
    h.put(0x00A0, 0x71)
    h.put(0x00A1, 0x00)
    h.put(0x0AA3, 0x61)  # Kalyxo Castle Sheet $BC
    # Natural game lifecycle: first TryDraw arms VRAM ($80), then 8 VBlank frames stream -> $01
    h.setup_oam(sx=100, sy=100, prop=0x20, slots=8, slot=0)
    h.put(SPR_TYPE, 0x42)
    h.call_jsl(labels["HylianGuard_TryDraw"], x=0, db=0x05)
    assert h.get(VRAM_STATE) == 0x80
    h.stream_all_vram()
    assert h.get(VRAM_STATE) == 0x01

    tiers = [
        ("Tier 1 -- Emerald Royal Guard ($42 / $4B | LW SP4 + SP1, 0 CGRAM writes)", 0x42, (74, 150, 74, 255)),
        ("Tier 2 -- Royal Cobalt & Silver Guard ($41 / $44 | LW SP2 + SP1, 0 CGRAM writes)", 0x41, (92, 96, 112, 255)),
        ("Tier 3 -- Midnight Indigo Royal Elite ($43 / $45 / $48 | SP5 C1..C7 + SP1)", 0x43, (82, 86, 104, 255)),
    ]
    scenarios = [
        ("Down Patrol",  2, 0, 0, 0, 0),
        ("Left Patrol",  1, 0, 0, 0, 0),
        ("Right Walk*",  0, 0, 0, 1, 0),
        ("Up Patrol",    3, 0, 0, 0, 0),
        ("Alert Raise",  2, 3, 0, 0, 0),
        ("Lunge Left",   1, 4, 0, 1, 0),
        ("Lunge Right",  0, 4, 0, 1, 0),
        ("Lunge Down",   2, 4, 0, 0, 0),
        ("Lunge Up",     3, 4, 0, 0, 0),
        ("Unarmed NPC",  2, 0, 8, 0, 0),
    ]

    scale = 4
    cw, ch = 36 * scale + 8, 40 * scale + 26
    W = 24 + len(scenarios) * cw
    H = 54 + len(tiers) * (ch + 24)
    board = Image.new("RGBA", (W, H), (18, 22, 32, 255))
    dr = ImageDraw.Draw(board)
    dr.rectangle([0, 0, W, 42], fill=(12, 16, 24, 255))
    dr.text((16, 8), "COMPILED 65816 + LAKESNES OAM/VRAM/CGRAM VERIFICATION -- HYLIAN SPEAR GUARDS V3 (4x)", fill=(255, 222, 102, 255))
    dr.text((16, 24), "Rendered directly from Asar Bank $5E ($5EE000) -> 8-stage NMI DMA ($5400-$57FF) -> HylianGuard_TryDraw OAM + PALB_SPR5A!", fill=(176, 208, 232, 255))

    for ti, (tlabel, sid, bg) in enumerate(tiers):
        ry = 50 + ti * (ch + 24)
        dr.text((16, ry), tlabel, fill=(196, 232, 255, 255))
        for pi, (plabel, facing, action, sub, moving, flash) in enumerate(scenarios):
            h.setup_oam(sx=100, sy=100, prop=0x20, slots=8, slot=0)
            h.put(SPR_TYPE, sid)
            h.put(SPR_MISCC, facing)
            h.put(SPR_ACTION, action)
            h.put(SPR_SUBTYPE, sub)
            h.put(SPR_XSPD, 16 if moving else 0)
            h.put(SPR_YSPD, 0)
            h.put(0x001A, 0x08 if moving else 0x00)
            h.put(SPR_FLASH, flash)
            res = h.call_jsl(labels["HylianGuard_TryDraw"], x=0, db=0x05)
            assert res["c"] == 1
            assert not h.illegal_bank_accesses

            indigo_live = tuple(h.get16(PALB_SPR5A + 2 + i * 2) for i in range(7))
            oam = h.read_oam_slots(8)
            fr = render_snes_oam_canvas(bytes(h.vram), oam, indigo_live, ox=90, oy=86)
            px0 = 16 + pi * cw
            py0 = ry + 16
            dr.rectangle([px0, py0, px0 + cw - 6, py0 + ch - 6], fill=bg, outline=(56, 66, 84, 255))
            dr.text((px0 + 4, py0 + 3), plabel, fill=(248, 250, 255, 255))
            board.alpha_composite(fr.resize((fr.width * scale, fr.height * scale), Image.Resampling.NEAREST), (px0 + 2, py0 + 18))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)


class TestHylianGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom, cls.labels, cls.asm_log = build_test_rom()
        cls.lib = lakesnes_lib()

    def _harness(self) -> Harness:
        if self.lib is None:
            self.skipTest("LakeSnes library not found")
        return Harness(self.lib, self.rom, self.labels)

    def test_01_art_generator_and_yaze_roundtrip(self) -> None:
        self.assertEqual(guard_art.check_sync(), 0)
        raw = guard_art.OUT_4BPP.read_bytes()
        self.assertEqual(len(raw), 2048)

        # Round-trip test via temp edited PNG and Yaze .bin (no mutation of repo files!)
        sheet = kit.compiled_4bpp_to_sheet(raw, guard_art.BLOCK_MAP, sheet_height=guard_art.SHEET_HEIGHT)
        with tempfile.TemporaryDirectory(prefix="oos-hylian-yaze-") as td:
            p = Path(td)
            tmp_png = p / "edit.png"
            tmp_bin = p / "edit.bin"
            # Toggle one pixel inside helm_down (page 1: x=8, y=36) from 1 -> 14
            sheet_mod = [row[:] for row in sheet]
            sheet_mod[36][8] = 14 if sheet_mod[36][8] != 14 else 1
            kit.save_editable_png(sheet_mod, tmp_png, guard_art.primary_strip_palette(), include_strip=True)
            dec_png = kit.decode_editable_png(tmp_png, guard_art.SHEET_HEIGHT, guard_art.primary_strip_palette())
            self.assertEqual(dec_png, sheet_mod)

            bin_bytes = kit.encode_yaze_4bpp_sheet(sheet_mod)
            self.assertEqual(len(bin_bytes), 4096)
            tmp_bin.write_bytes(bin_bytes)
            dec_bin = kit.decode_yaze_4bpp_sheet(tmp_bin.read_bytes(), expected_height=guard_art.SHEET_HEIGHT)
            self.assertEqual(dec_bin, sheet_mod)

            repacked = kit.sheet_to_compiled_4bpp(dec_bin, guard_art.BLOCK_MAP, compiled_bytes=2048, strict_gutters=True)
            self.assertNotEqual(repacked, raw)
            guard_art.validate_compiled_guardrails(repacked)

        # Verify guardrails reject red shoes/faces (SP4 idx 2/10, SP2 idx 10) & SP5 idx >= 8
        for name, x, y, bad_idx in (
            ("t1_red", 4, 4, 10),
            ("t1_coral", 4, 4, 2),
            ("t2_pink", 68, 4, 10),
            ("t3_hi_sp5", 4, 20, 9),
        ):
            bad_sheet = [row[:] for row in sheet]
            bad_sheet[y][x] = bad_idx
            with self.subTest(bad=name):
                with self.assertRaises(ValueError):
                    bad_raw = kit.sheet_to_compiled_4bpp(
                        bad_sheet, guard_art.BLOCK_MAP, compiled_bytes=2048, strict_gutters=True
                    )
                    guard_art.validate_compiled_guardrails(bad_raw)

    def test_02_bank5e_slice_and_stalfos_headroom(self) -> None:
        self.assertEqual(self.labels["HylianGuard_CodeStart"], 0x5EE000)
        self.assertLessEqual(self.labels["HylianGuard_CodeEnd"], 0x5EF000)
        gfx_len = self.labels["HylianGuard_GfxEnd"] - self.labels["HylianGuard_GfxStart"]
        self.assertEqual(gfx_len, 0x0800)

    def test_03_sheet_80_stalfos_completely_untouched(self) -> None:
        h = self._harness()
        h.put(0x7EF3C5, 0x02)  # GameState >= 2 so IntroPatrol routes to .vanilla
        h.put(0x001B, 0x01)
        h.put(0x00A0, 0xD5)    # Dragon Ship Room $0D5
        # Seed sentinel on PALB_SPR5A
        for i in range(16):
            h.put(PALB_SPR5A + i, 0x5A)

        for ss in (0x64, 0x0E, 0x11, 0x90, 0xFF):
            with self.subTest(sprset1=hex(ss)):
                h.put(0x0AA3, ss)
                h.put(SPR_TYPE, 0x43)  # Red Spear on Stalfos sheet $80
                h.setup_oam(sx=80, sy=90, prop=0x20, slots=8)
                res = h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
                self.assertEqual(res["c"], 0, f"SPRSET1=${ss:02X} must NOT trigger HylianGuard")
                self.assertEqual(h.get(VRAM_STATE), 0)
                self.assertEqual(h.get(0x0015), 0)
                self.assertEqual(bytes(h.ram[PALB_SPR5A - 0x7E0000 : PALB_SPR5A - 0x7E0000 + 16]), b"\x5A" * 16)
                self.assertEqual(h.illegal_bank_accesses, [])

    def test_04_nmi_8_stage_dma_bit_exact_and_register_restore(self) -> None:
        h = self._harness()
        h.put(VRAM_STATE, 0x80)
        h.put16(0x0ADC, 0xABCD)

        # Blocked on non-gameplay module $00
        h.put(0x0010, 0x00)
        res = h.call_jsl(self.labels["HylianGuard_NmiUpload"], a=0x42, x=0x1357, y=0x2468, db=0x00, m8=True, x8=False)
        self.assertEqual(len(h.dma_transfers), 0)
        self.assertEqual(h.get(VRAM_STATE), 0x80)
        self.assertEqual((res["a"], res["x"], res["y"], res["db"]), (0x42, 0x1357, 0x2468, 0x00))

        # Stream 8 stages across gameplay modules $07, $09, $0B
        mods = (0x07, 0x09, 0x0B, 0x07, 0x09, 0x0B, 0x07, 0x09)
        for stage, mod in enumerate(mods):
            h.put(0x0010, mod)
            before = len(h.dma_transfers)
            res = h.call_jsl(self.labels["HylianGuard_NmiUpload"], a=0x77, x=0x1122, y=0x3344, db=0x00, m8=True, x8=False)
            stage_dmas = h.dma_transfers[before:]
            self.assertEqual(len(stage_dmas), 4)
            self.assertEqual(sum(t[2] for t in stage_dmas), 256)
            self.assertEqual(h.io.get(0x4304), 0x7E)
            self.assertEqual(h.io.get(0x4302) | (h.io.get(0x4303) << 8), 0xABCD)
            self.assertEqual((res["a"], res["x"], res["y"], res["db"]), (0x77, 0x1122, 0x3344, 0x00))
            expected_state = 0x01 if stage == 7 else (0x81 + stage)
            self.assertEqual(h.get(VRAM_STATE), expected_state)
            self.assertEqual(h.illegal_bank_accesses, [])

        # Frame 9 must be a no-op
        before = len(h.dma_transfers)
        h.call_jsl(self.labels["HylianGuard_NmiUpload"], db=0x00, m8=True, x8=False)
        self.assertEqual(len(h.dma_transfers), before)

        # Verify every single 16x16 block in VRAM ($5400-$57FF) matches hylian_guard.4bpp bit-for-bit!
        raw = guard_art.OUT_4BPP.read_bytes()
        for blk_idx in range(16):
            row = blk_idx // 8
            col = blk_idx % 8
            v_top = (0x5400 + row * 0x200 + col * 0x20) * 2
            v_bot = v_top + 0x200
            got_block = bytes(h.vram[v_top : v_top + 64]) + bytes(h.vram[v_bot : v_bot + 64])
            exp_block = raw[blk_idx * 128 : (blk_idx + 1) * 128]
            self.assertEqual(got_block, exp_block, f"VRAM block {blk_idx} mismatch")

    def test_05_multi_tier_palettes_and_mirror_shield_preservation(self) -> None:
        h = self._harness()
        h.put(0x001B, 0x01)
        h.put(0x00A0, 0x71)  # Kalyxo Castle Room $071 ($41 + $42 + $43 + $4B all coexist!)
        h.put(0x00A1, 0x00)
        h.put(0x0AA3, 0x61)  # Sheet $BC (indoor >= $40)

        # Seed Mirror Shield PALB_SPR5B ($7EC4B0..$7EC4BF) & PALB_SPR5A[0..1] sentinels
        for i in range(16):
            h.put(PALB_SPR5B + i, 0xA5)
            h.put(PALB_SPR5A + i, 0x33)

        # First call arms VRAM and hides OAM (zero half-DMA flash)
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=8)
        h.put(SPR_TYPE, 0x42)
        res = h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(res["c"], 1)
        self.assertEqual(h.get(VRAM_STATE), 0x80)
        for ent in h.read_oam_slots(8):
            self.assertEqual(ent["y"], 0xF0, "Must hide OAM until 8-stage DMA completes")
        # Tier 1 Emerald MUST NOT touch PALB_SPR5A or $15!
        self.assertEqual(h.get(0x0015), 0)
        self.assertEqual(h.get(PALB_SPR5A + 2), 0x33)

        # Finish 8-stage DMA
        h.stream_all_vram()
        self.assertEqual(h.get(VRAM_STATE), 0x01)

        # Tier 1 Emerald ($42) -> Body SP4 ($29), Helmet SP1 ($23), 0 CGRAM writes
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=8)
        h.put(SPR_TYPE, 0x42)
        h.put(SPR_MISCC, 2)  # South
        res = h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(res["c"], 1)
        oam = h.read_oam_slots(8)
        self.assertEqual((oam[0]["chr"], oam[0]["prop"]), (0x46, 0x23))  # Halberd top front
        self.assertEqual((oam[1]["chr"], oam[1]["prop"]), (0x48, 0x23))  # Halberd shaft
        self.assertEqual((oam[2]["chr"], oam[2]["prop"]), (0x40, 0x23))  # Steel helm SP1
        self.assertEqual((oam[3]["chr"], oam[3]["prop"]), (0x4A, 0x29))  # Emerald body SP4
        self.assertEqual(h.get(0x0015), 0)

        # Tier 2 Cobalt ($41) -> Body SP2 ($25), Helmet SP1 ($23), 0 CGRAM writes
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=8)
        h.put(SPR_TYPE, 0x41)
        h.put(SPR_MISCC, 2)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        oam = h.read_oam_slots(8)
        self.assertEqual((oam[2]["chr"], oam[2]["prop"]), (0x40, 0x23))
        self.assertEqual((oam[3]["chr"], oam[3]["prop"]), (0x62, 0x25))  # Cobalt body SP2
        self.assertEqual(h.get(0x0015), 0)

        # Tier 3 Midnight Indigo ($43) -> Body SP5 ($2B), syncs PALB_SPR5A+2..+15 ONCE, preserves PALB_SPR5B!
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=8)
        h.put(SPR_TYPE, 0x43)
        h.put(SPR_MISCC, 2)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        oam = h.read_oam_slots(8)
        self.assertEqual((oam[2]["chr"], oam[2]["prop"]), (0x40, 0x23))
        self.assertEqual((oam[3]["chr"], oam[3]["prop"]), (0x6A, 0x2B))  # Indigo body SP5
        self.assertEqual(h.get(0x0015), 1)
        for i, w in enumerate(EXPECTED_INDIGO_WORDS):
            self.assertEqual(h.get16(PALB_SPR5A + 2 + i * 2), w)
            self.assertEqual(h.get16(PAL_SPR5A + 2 + i * 2), w)
        # Mirror Shield PALB_SPR5B ($7EC4B0..$7EC4BF) and C0 ($7EC4A0..A1) untouched!
        self.assertEqual(h.get(PALB_SPR5A), 0x33)
        self.assertEqual(h.get(PALB_SPR5A + 1), 0x33)
        self.assertEqual(bytes(h.ram[PALB_SPR5B - 0x7E0000 : PALB_SPR5B - 0x7E0000 + 16]), b"\xA5" * 16)

        # Second render in same room must NOT bump $15 again
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(h.get(0x0015), 1)

        # Moving from UW Room $000B -> OW Area $0B MUST re-arm VRAM and re-sync palette (no OW/UW aliasing!)
        h.put(0x001B, 0x01)
        h.put(0x00A0, 0x0B)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(h.get(0x0015), 2)
        h.stream_all_vram()
        h.put(0x001B, 0x00)
        h.put(0x008A, 0x0B)
        h.put(0x0AA3, 0x03)  # OW Castle Field $0B (Sheet $BC)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(h.get(VRAM_STATE), 0x80)
        self.assertEqual(h.get(0x0015), 3)
        self.assertEqual(h.illegal_bank_accesses, [])

    def test_06_directions_walk_alert_lunge_and_hitboxes(self) -> None:
        h = self._harness()
        h.put(0x001B, 0x00)
        h.put(0x008A, 0x0B)
        h.put(0x0AA3, 0x03)
        h.put(VRAM_STATE, 0x80)
        h.put(LAST_AREA, 0x0B)
        h.put(LAST_IND, 0x00)
        h.stream_all_vram()

        # North Patrol: Helmet (slot 0) + Body (slot 1) BEFORE Halberd (slots 2, 3) -> Halberd BEHIND!
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=8)
        h.put(SPR_TYPE, 0x41)
        h.put(SPR_MISCC, 3)  # North
        h.put(SPR_ACTION, 1)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        oam = h.read_oam_slots(8)
        self.assertEqual(oam[0]["chr"], 0x44)  # Helm Up
        self.assertEqual(oam[1]["chr"], 0x68)  # Cobalt Body Up
        self.assertEqual((oam[2]["chr"], oam[2]["prop"]), (0x46, 0x63))  # Halberd behind, H-flipped
        self.assertEqual((oam[3]["chr"], oam[3]["prop"]), (0x48, 0x63))
        for i in range(4, 8):
            self.assertEqual(oam[i]["y"], 0xF0)

        # Alert (SprAction == 3): raises upright halberd -2px Y
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=8)
        h.put(SPR_TYPE, 0x42)
        h.put(SPR_MISCC, 2)  # South
        h.put(SPR_ACTION, 3)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        oam = h.read_oam_slots(8)
        self.assertEqual(oam[0]["y"], 100 - 9 - 2)  # Raised -2px!

        # East Walk Step 2 (moving + $1A & 8): 1px bob up + H-flip + Side2 CHR ($4E)
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=8)
        h.put(SPR_TYPE, 0x42)
        h.put(SPR_MISCC, 0)  # East
        h.put(SPR_ACTION, 1)
        h.put(SPR_XSPD, 16)
        h.put(0x001A, 0x08)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        oam = h.read_oam_slots(8)
        self.assertEqual((oam[2]["chr"], oam[2]["prop"], oam[2]["y"]), (0x42, 0x63, 100 - 14 - 1))
        self.assertEqual((oam[3]["chr"], oam[3]["prop"], oam[3]["y"]), (0x4E, 0x69, 100 - 1))

        # Pursuit Lunge (SprAction == 4) in all 4 directions -> thrust CHR + two-point halberd parry
        expected_lunge = {
            0: (0x58, 0x63, 0x49, 0x63, [(24, 7), (17, 7)]),      # East
            1: (0x58, 0x23, 0x49, 0x23, [(-11, 7), (-4, 7)]),     # West
            2: (0x59, 0xA3, 0x48, 0x23, [(-1, 21), (-1, 14)]),    # South, V-flip tip!
            3: (0x59, 0x63, 0x48, 0x63, [(12, -14), (12, -6)]),   # North
        }
        for d, (t_chr, t_prop, r_chr, r_prop, want_parry) in expected_lunge.items():
            with self.subTest(lunge_dir=d):
                h.setup_oam(sx=100, sy=100, prop=0x20, slots=8)
                h.put(SPR_TYPE, 0x43)
                h.put(SPR_SUBTYPE, 0x00)
                h.put(SPR_MISCC, d)
                h.put(SPR_ACTION, 4)
                h.put(SPR_XSPD, 0)
                h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
                oam = h.read_oam_slots(8)
                t_slot, r_slot = (2, 3) if d == 3 else (0, 1)
                self.assertEqual((oam[t_slot]["chr"], oam[t_slot]["prop"], oam[t_slot]["size"]), (t_chr, t_prop, 0))
                self.assertEqual((oam[r_slot]["chr"], oam[r_slot]["prop"], oam[r_slot]["size"]), (r_chr, r_prop, 0))
                h.calls.clear()
                h.parry_points.clear()
                h.call_jsl(self.labels["HylianGuard_ParryWeapon"], x=0, db=0x05)
                self.assertEqual(h.calls, ["Guard_ParrySwordAttacks", "Guard_ParrySwordAttacks"])
                self.assertEqual(h.parry_points, want_parry)
                self.assertEqual(h.illegal_bank_accesses, [])

    def test_07_draw44_draw48_draw4b_and_unarmed_friendly_npc(self) -> None:
        h = self._harness()
        h.put(0x7EF3C5, 0x02)  # GameState >= 2
        h.put(0x001B, 0x01)
        h.put(0x00A0, 0x49)
        h.put(0x0AA3, 0x61)  # Sheet $BC
        h.put(VRAM_STATE, 0x80)
        h.put(LAST_AREA, 0x49)
        h.put(LAST_IND, 0x80)
        h.stream_all_vram()

        # $4B Green Recruit (2-slot OAM budget): draws Helmet + Emerald Body ONLY, preserves shadow slot!
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=2)
        h.put(SPR_TYPE, 0x4B)
        h.put(SPR_MISCC, 2)
        h.calls.clear()
        res = h.call_jsl(self.labels["HylianGuard_Draw4B"], x=0, db=0x05, nested_return=True)
        self.assertEqual(res["sp"], 0x1FFF)
        self.assertIn("Guard4B_ShadowTail", h.calls)
        oam2 = h.read_oam_slots(2)
        self.assertEqual((oam2[0]["chr"], oam2[0]["prop"]), (0x40, 0x23))
        self.assertEqual((oam2[1]["chr"], oam2[1]["prop"]), (0x4A, 0x29))
        self.assertEqual(h.get(OAM_BUF + 2 * 4 + 1), 0x77, "Shadow slot must not be clobbered")

        # $44 Blue Barrier (6-slot OAM budget): draws Cobalt Guard + jumps to $05CCE5
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=6)
        h.put(SPR_TYPE, 0x44)
        h.put(SPR_MISCC, 1)
        h.calls.clear()
        res = h.call_jsl(self.labels["HylianGuard_Draw44"], x=0, db=0x05, nested_return=True)
        self.assertEqual(res["sp"], 0x1FFF)
        self.assertIn("Guard44_ShadowTail", h.calls)
        oam6 = h.read_oam_slots(6)
        self.assertEqual(oam6[3]["chr"], 0x64)  # Cobalt Side1
        self.assertEqual((oam6[4]["y"], oam6[5]["y"]), (0xF0, 0xF0))
        self.assertEqual(h.get(OAM_BUF + 6 * 4 + 1), 0x77)

        # $48 Red Javelin (6-slot OAM budget): draws Indigo Guard + jumps to $05D1A9
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=6)
        h.put(SPR_TYPE, 0x48)
        h.put(SPR_MISCC, 2)
        h.put(SPR_GFX, 0x00)
        h.calls.clear()
        res = h.call_jsl(self.labels["HylianGuard_Draw48"], x=0, db=0x05, nested_return=True)
        self.assertEqual(res["sp"], 0x1FFF)
        self.assertIn("Guard48_ShadowTail", h.calls)
        oam6 = h.read_oam_slots(6)
        self.assertEqual((oam6[3]["chr"], oam6[3]["prop"]), (0x6A, 0x2B))  # Indigo Down

        # $44 fallback on Sheet $80 calls Vanilla44_48_HeadDraw ($05B160) cleanly!
        h.put(0x0AA3, 0x64)  # Sheet $80
        h.calls.clear()
        res = h.call_jsl(self.labels["HylianGuard_Draw44"], x=0, db=0x05, nested_return=True)
        self.assertEqual(res["sp"], 0x1FFC)
        self.assertIn("Vanilla44_48_HeadDraw", h.calls)
        self.assertNotIn("Guard44_ShadowTail", h.calls)

        # Friendly Unarmed NPC (SprSubtype & #$08 on Sheet $BC): 2 OAM tiles + parry/contact skipped!
        h.put(0x0AA3, 0x61)
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=8)
        h.put(SPR_TYPE, 0x41)
        h.put(SPR_SUBTYPE, 0x08)
        h.put(SPR_MISCC, 2)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        oam8 = h.read_oam_slots(8)
        self.assertEqual((oam8[0]["chr"], oam8[0]["prop"]), (0x40, 0x23))  # Helmet only
        self.assertEqual((oam8[1]["chr"], oam8[1]["prop"]), (0x62, 0x25))  # Cobalt Body only
        for i in range(2, 8):
            self.assertEqual(oam8[i]["y"], 0xF0)

        h.calls.clear()
        h.call_jsl(self.labels["IntroPatrol_GuardParry"], x=0, db=0x05)
        self.assertEqual(h.calls, [], "Friendly NPC must skip Guard_ParrySwordAttacks")
        res = h.call_jsl(self.labels["IntroPatrol_GuardContact"], x=0, db=0x05)
        self.assertEqual(h.calls, [], "Friendly NPC must skip contact damage & D3 capture")
        self.assertEqual(res["c"], 0)

        # Hostile Sheet $BC guard (SprSubtype == 0) uses two-point halberd parry & vanilla contact!
        h.put(SPR_SUBTYPE, 0x00)
        h.calls.clear()
        h.parry_points.clear()
        h.call_jsl(self.labels["IntroPatrol_GuardParry"], x=0, db=0x05)
        self.assertEqual(h.calls, ["Guard_ParrySwordAttacks", "Guard_ParrySwordAttacks"])
        h.calls.clear()
        h.call_jsl(self.labels["IntroPatrol_GuardContact"], x=0, db=0x05)
        self.assertEqual(len(h.calls), 1)

        # Sheet $80 Stalfos still executes single vanilla Guard_ParrySwordAttacks
        h.put(0x0AA3, 0x64)
        h.calls.clear()
        h.call_jsl(self.labels["IntroPatrol_GuardParry"], x=0, db=0x05)
        self.assertEqual(h.calls, ["Guard_ParrySwordAttacks"])
        self.assertEqual(h.illegal_bank_accesses, [])

    def test_08_damage_flash_priority_clipping_and_dp_preservation(self) -> None:
        h = self._harness()
        h.put(0x001B, 0x01)
        h.put(0x00A0, 0x71)
        h.put(0x0AA3, 0x61)
        h.put(VRAM_STATE, 0x80)
        h.put(LAST_AREA, 0x71)
        h.put(LAST_IND, 0x80)
        h.stream_all_vram()

        # Priority $30 + SprFlash = 3 (flash_xor = $06) + caller $04 sentinel ($AB)
        h.setup_oam(sx=120, sy=96, prop=0x30, slots=8, slot=3)
        h.put(0x0004, 0xAB)
        h.put(SPR_TYPE + 3, 0x42)
        h.put(SPR_MISCC + 3, 2)
        h.put(SPR_SUBTYPE + 3, 0x08)
        h.put(SPR_FLASH + 3, 0x03)
        res = h.call_jsl(self.labels["HylianGuard_TryDraw"], x=3, db=0x05)
        self.assertEqual(res["c"], 1)
        self.assertEqual(res["x"], 3)
        self.assertEqual(res["db"], 0x05)
        self.assertEqual(h.get(0x0004), 0xAB, "Caller $04 must be preserved")
        self.assertEqual(h.get16(0x0000), 120)
        self.assertEqual(h.get16(0x0002), 96)
        self.assertEqual(h.get(0x0005), 0x30)
        oam = h.read_oam_slots(4)
        # Base ($30 | $01) EOR $06 = $37; Helm SP1 ($02) -> $35; Body SP4 ($08) -> $3F
        self.assertEqual(oam[0]["prop"], 0x35)
        self.assertEqual(oam[1]["prop"], 0x3F)

        # True 9-bit negative X clipping: sx = -8 visible (hi bit0=1), sx = -20 hidden (Y=$F0)
        h.setup_oam(sx=-8, sy=80, prop=0x20, slots=8, slot=0)
        h.put(SPR_TYPE, 0x42)
        h.put(SPR_MISCC, 2)
        h.put(SPR_SUBTYPE, 0x08)
        h.put(SPR_FLASH, 0x00)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        oam = h.read_oam_slots(2)
        self.assertEqual(oam[1]["x"], -8)
        self.assertEqual(oam[1]["y"], 80)
        self.assertEqual(oam[1]["hi"], 0x03)  # size=16x16 ($02) | X9=$01

        h.setup_oam(sx=-20, sy=80, prop=0x20, slots=8, slot=0)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        oam = h.read_oam_slots(2)
        self.assertEqual(oam[0]["y"], 0xF0)
        self.assertEqual(oam[1]["y"], 0xF0)
        self.assertEqual(h.illegal_bank_accesses, [])

    def test_09_per_subtype_oam_slot_trim_preserves_flags_and_stalfos(self) -> None:
        h = self._harness()
        h.put(0x001B, 0x00)
        h.put(0x008A, 0x10)
        h.put(0x0AA3, 0x03)  # Sheet $BC Hylian
        h.put(VRAM_STATE, 0x80)
        h.put(LAST_AREA, 0x10)
        h.put(LAST_IND, 0x00)
        h.stream_all_vram()

        # Armed $42 guard: $0E40 trims 8 -> 4 while preserving top 3 flags ($A0)
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=8, slot=0)
        h.put(SPR_NBROAM, 0xA8)
        h.put(SPR_TYPE, 0x42)
        h.put(SPR_SUBTYPE, 0x00)
        h.put(SPR_MISCC, 2)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(h.get(SPR_NBROAM), 0xA4)
        # Old slots 4..7 were hidden ($F0) before trimming
        for s in range(4, 8):
            self.assertEqual(h.read_oam_slots(8)[s]["y"], 0xF0)

        # Unarmed friendly NPC guard (SprSubtype & $08): trims 8 -> 2 while preserving flags ($80)
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=8, slot=1)
        h.put(SPR_NBROAM + 1, 0x88)
        h.put(SPR_TYPE + 1, 0x41)
        h.put(SPR_SUBTYPE + 1, 0x08)
        h.put(SPR_MISCC + 1, 2)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=1, db=0x05)
        self.assertEqual(h.get(SPR_NBROAM + 1), 0x82)

        # Sheet $80 Stalfos untouched (returns C=0, keeps full 8 slots)
        h.put(0x0AA3, 0x0E)  # Sheet $80 Stalfos
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=0x08, slot=2)
        h.put(SPR_TYPE + 2, 0x42)
        res = h.call_jsl(self.labels["HylianGuard_TryDraw"], x=2, db=0x05)
        self.assertEqual(res["c"], 0)
        self.assertEqual(h.get(SPR_NBROAM + 2), 0x08)
        self.assertEqual(h.illegal_bank_accesses, [])

    def test_10_slot1_live_wayward_yield_invalidation_and_day_night_sp5(self) -> None:
        WW_VRAM_STATE = 0x7F57EA
        WW_LAST_AREA = 0x7F57EB
        TIME_HOURS = 0x7EE000

        h = self._harness()
        h.put(0x0010, 0x09)
        h.put(0x001B, 0x00)
        h.put(0x008A, 0x12)
        h.put(0x0AA3, 0x03)  # Sheet $BC
        h.put(TIME_HOURS, 0x0C)  # Noon daytime

        # Stale Wayward cache WITHOUT a live $30 sprite MUST NOT suppress HylianGuard on $12!
        h.put(WW_VRAM_STATE, 0x01)
        h.put(WW_LAST_AREA, 0x12)
        h.put(VRAM_STATE, 0x80)
        h.put(LAST_AREA, 0x12)
        h.put(LAST_IND, 0x00)
        h.stream_all_vram()
        self.assertEqual(h.get(WW_VRAM_STATE), 0x00, "HylianGuard_NmiUpload must invalidate WaywardNpc_VramState!")

        h.setup_oam(sx=100, sy=100, prop=0x20, slots=8, slot=0)
        h.put(SPR_TYPE, 0x43)
        h.put(SPR_MISCC, 2)
        res = h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(res["c"], 1)
        for i, w in enumerate(EXPECTED_INDIGO_WORDS):
            self.assertEqual(h.get16(PALB_SPR5A + 2 + i * 2), w)

        # Hour roll to $14 (8 PM night) outdoors re-tints Indigo SP5 via LoadDayNightPaletteEffect!
        nm_before = h.get(0x0015)
        h.put(TIME_HOURS, 0x14)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(h.get(0x0015), nm_before + 1)
        for i, w in enumerate(EXPECTED_INDIGO_WORDS):
            want = (w & 0x7BDE) >> 1
            self.assertEqual(h.get16(PALB_SPR5A + 2 + i * 2), want)
            self.assertEqual(h.get16(PAL_SPR5A + 2 + i * 2), want)

        # Live Wayward Traveler ($30) in slot 5 DOES yield Slot 1 outdoors on next frame!
        h.put(0x001A, 0x01)
        h.put(0x0DD0 + 5, 0x09)
        h.put(SPR_TYPE + 5, 0x30)
        res_yield = h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(res_yield["c"], 0)
        h.put(0x0DD0 + 5, 0x00)

        # Live Ranch Girl ($3D) yields Slot 1 on OW $00 only, not on OW $12
        h.put(0x001A, 0x02)
        h.put(0x0DD0 + 6, 0x09)
        h.put(SPR_TYPE + 6, 0x3D)
        res_not_00 = h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(res_not_00["c"], 1)
        h.put(0x001A, 0x03)
        h.put(0x008A, 0x00)
        res_on_00 = h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(res_on_00["c"], 0)
        self.assertEqual(h.illegal_bank_accesses, [])

    def test_11_zscustomoverworld_resets_all_dynamic_vram_caches(self) -> None:
        zso_src = (ROOT / "Overworld/ZSCustomOverworld.asm").read_text(encoding="utf-8")
        sym_src = (ROOT / "Core/symbols.asm").read_text(encoding="utf-8")
        self.assertIn("!DYNAMIC_VRAM_WRAM_DEFINED = 1", sym_src)
        for sym in (
            "Oracle_NightPoe_VramState",
            "Oracle_LyraSea_VramState",
            "Oracle_DekuBaba_VramState",
            "Oracle_DekuLeaf_VramState",
            "Oracle_PigMoblin_VramState",
            "Oracle_HylianGuard_VramState",
            "Oracle_HylianGuard_CacheVal",
            "Oracle_WorkspaceNpc_Obj5PalTag",
            "Oracle_HylianGuard_PalSynced",
            "Oracle_WaywardNpc_VramState",
        ):
            self.assertIn(f"STA.l {sym}", zso_src, f"Missing reset store for {sym} in Sprite_LoadGfxProperties_Interupt")

    def test_12_per_frame_cache_friendly_fastpath_and_oam_trim_budget(self) -> None:
        h = self._harness()
        h.put(0x0010, 0x09)
        h.put(0x001B, 0x00)
        h.put(0x008A, 0x10)
        h.put(0x0AA3, 0x03)  # Sheet $BC Hylian
        h.put(0x001A, 0x00)
        h.put(VRAM_STATE, 0x80)
        h.put(LAST_AREA, 0x10)
        h.put(LAST_IND, 0x00)
        h.stream_all_vram()

        # Hostile soldier (SprSubtype == 0) checks subtype BEFORE IsHylianSheet and never touches cache!
        h.put(SPR_SUBTYPE, 0x00)
        res_hostile = h.call_jsl(self.labels["HylianGuard_IsFriendlyNpc"], x=0, db=0x05)
        self.assertEqual(res_hostile["c"], 0)
        self.assertLessEqual(res_hostile["steps"], 6)
        self.assertEqual(h.get(CACHE_VAL), 0x00)

        # Unarmed friendly NPC guard evaluates IsHylianSheet when frame=0 even on fresh zeroed cache!
        h.put(SPR_SUBTYPE, 0x08)
        res_friendly = h.call_jsl(self.labels["HylianGuard_IsFriendlyNpc"], x=0, db=0x05)
        self.assertEqual(res_friendly["c"], 1)
        self.assertEqual(h.get(CACHE_VAL), 0x81)
        self.assertEqual(h.get(CACHE_FRAME), 0x00 ^ 0x03)

        # Mutate slot 5 to Wayward ($30) on SAME frame: cache hits without re-scanning sprite table!
        h.put(0x0DD0 + 5, 0x09)
        h.put(SPR_TYPE + 5, 0x30)
        res_cached = h.call_jsl(self.labels["HylianGuard_IsFriendlyNpc"], x=0, db=0x05)
        self.assertEqual(res_cached["c"], 1)
        self.assertLess(res_cached["steps"], res_friendly["steps"])

        # Clearing CACHE_VAL (transition reset) invalidates cache even when $1A/$0AA3 stay equal!
        h.put(CACHE_VAL, 0x00)
        res_reset = h.call_jsl(self.labels["HylianGuard_IsFriendlyNpc"], x=0, db=0x05)
        self.assertEqual(res_reset["c"], 0)
        self.assertEqual(h.get(CACHE_VAL), 0x80)

        # Removing Wayward and advancing $1A re-evaluates to C=1; swapping $0AA3 on same frame re-evaluates to C=0!
        h.put(0x0DD0 + 5, 0x00)
        h.put(0x001A, 0x04)
        res_next = h.call_jsl(self.labels["HylianGuard_IsFriendlyNpc"], x=0, db=0x05)
        self.assertEqual(res_next["c"], 1)
        h.put(0x0AA3, 0x0E)  # Sheet $80 Stalfos on SAME frame $1A=0x04!
        res_blk = h.call_jsl(self.labels["HylianGuard_IsFriendlyNpc"], x=0, db=0x05)
        self.assertEqual(res_blk["c"], 0)

        # Armed TryDraw steady-state + $92 high-byte page-crossing wrap check ($0AFE -> $0B02 -> $0AFE)!
        h.put(0x0AA3, 0x03)
        h.put(0x001A, 0x05)
        h.put(SPR_TYPE, 0x42)
        h.put(SPR_SUBTYPE, 0x00)
        h.put(SPR_MISCC, 2)
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=4)
        h.put16(0x0092, 0x0AFE)
        res_miss = h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(res_miss["c"], 1)
        self.assertEqual(h.get16(0x0092), 0x0AFE, "$92/$93 must be restored cleanly across page wrap")
        # Armed patrol order: 16x16 Halberd Top ($02), 8x8 Shaft ($00), 16x16 Helmet ($02), 16x16 Body ($02)
        self.assertEqual([h.get(0x0AFE + i) for i in range(4)], [0x02, 0x00, 0x02, 0x02])

        res_hit = h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(res_hit["c"], 1)
        self.assertLess(res_hit["steps"], res_miss["steps"])
        self.assertEqual(h.illegal_bank_accesses, [])

    def test_13_indigo_palette_transition_guard_and_self_heal(self) -> None:
        h = self._harness()
        h.put(0x0010, 0x09)
        h.put(0x001B, 0x00)
        h.put(0x008A, 0x1B)
        h.put(0x0AA3, 0x03)  # Sheet $BC
        h.put(0x7EE000, 0x08)  # Daytime 8 AM
        h.put(VRAM_STATE, 0x80)
        h.put(LAST_AREA, 0x1B)
        h.put(LAST_IND, 0x00)
        h.put(PAL_SYNCED, 0xFF)
        h.stream_all_vram()

        # Seed Aux1 colors (e.g. OW $1B SpriteAux1 before transition finishes)
        for i in range(7):
            h.put16(PALB_SPR5A + 2 + i * 2, 0x1E60)
            h.put16(PAL_SPR5A + 2 + i * 2, 0x5F47)

        # 1. During active transition ($11 != 0) or palette filter ($7EC005/$7EC007 != 0),
        #    MUST NOT write CGRAM or latch PAL_SYNCED!
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=8)
        h.put(SPR_TYPE, 0x43)  # Tier 3 Midnight Indigo
        h.put(0x0011, 0x06)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(h.get(PAL_SYNCED), 0xFF)
        self.assertEqual(h.get(0x0015), 0)
        self.assertEqual(h.get16(PAL_SPR5A + 14), 0x5F47)

        h.put(0x0011, 0x00)
        h.put(0x7EC005, 0x01)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(h.get(PAL_SYNCED), 0xFF)
        self.assertEqual(h.get(0x0015), 0)

        h.put(0x7EC005, 0x00)
        h.put(0x7EC007, 0x01)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(h.get(PAL_SYNCED), 0xFF)
        self.assertEqual(h.get(0x0015), 0)

        # 2. Once settled ($11 == 0, filters == 0), sync Indigo + store C7 sentinel
        h.put(0x7EC007, 0x00)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(h.get(PAL_SYNCED), 0x1B)
        self.assertEqual(h.get16(PAL_C7), 0x40E7)
        self.assertEqual(h.get(0x0015), 1)
        for i, w in enumerate(EXPECTED_INDIGO_WORDS):
            self.assertEqual(h.get16(PALB_SPR5A + 2 + i * 2), w)
            self.assertEqual(h.get16(PAL_SPR5A + 2 + i * 2), w)

        # Steady repeat frame does NOT re-bump $15
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(h.get(0x0015), 1)

        # 3. External clobber of PAL_SPR5A+14 or PALB_SPR5A+14 on SAME area/hour self-heals!
        h.put16(PAL_SPR5A + 14, 0x5F47)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(h.get(0x0015), 2)
        self.assertEqual(h.get16(PAL_SPR5A + 14), 0x40E7)

        h.put16(PALB_SPR5A + 14, 0x1E60)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(h.get(0x0015), 3)
        self.assertEqual(h.get16(PALB_SPR5A + 14), 0x40E7)

        # 4. Night tint ($14): sentinel tracks exact tinted C7 without loop churn
        h.put(0x7EE000, 0x14)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(h.get(0x0015), 4)
        self.assertEqual(h.get16(PAL_C7), (0x40E7 & 0x7BDE) >> 1)
        h.call_jsl(self.labels["HylianGuard_TryDraw"], x=0, db=0x05)
        self.assertEqual(h.get(0x0015), 4)
        self.assertEqual(h.illegal_bank_accesses, [])

    def test_14_water_collision_blocks_guards_only(self) -> None:
        h = self._harness()
        entry = self.labels["HylianGuard_CheckTileSolid"]

        # Guards ($41..$4B) treat deep water $08 and $4B as solid (A=1), preserve slot X
        for idx, spr_id in enumerate((0x41, 0x42, 0x43, 0x44, 0x45, 0x48, 0x4B)):
            slot = idx % 16
            h.put(SPR_TYPE + slot, spr_id)
            for tt, expected in ((0x00, 0), (0x01, 1), (0x08, 1), (0x09, 1), (0x4B, 1)):
                res = h.call_jsl(entry, x=slot, y=tt, db=0x06, m8=True, x8=True)
                self.assertEqual(res["x"], slot, f"Slot X clobbered for spr ${spr_id:02X}")
                self.assertEqual(res["a"], expected, f"Guard ${spr_id:02X} on tt=${tt:02X}")

        # Non-guards keep exact table values ($08/$4B stay walkable=0, e.g. Octorok $08)
        for slot, spr_id in enumerate((0x08, 0x09, 0x40, 0x4C, 0xA9)):
            h.put(SPR_TYPE + slot, spr_id)
            for tt, expected in ((0x00, 0), (0x01, 1), (0x08, 0), (0x09, 1), (0x4B, 0)):
                res = h.call_jsl(entry, x=slot, y=tt, db=0x06, m8=True, x8=True)
                self.assertEqual(res["x"], slot)
                self.assertEqual(res["a"], expected, f"Non-guard ${spr_id:02X} on tt=${tt:02X}")
        self.assertEqual(h.illegal_bank_accesses, [])

    def test_15_guard44_45_friendly_contact_and_two_point_parry(self) -> None:
        check_contact = self.labels["HylianGuard_CheckContact"]
        parry_weapon = self.labels["HylianGuard_ParryWeapon"]

        expected_contact_hook = bytes([
            0x22, check_contact & 0xFF, (check_contact >> 8) & 0xFF, ((check_contact >> 16) & 0xFF) | 0x80,
        ])
        expected_parry_hook = bytes([
            0x22, parry_weapon & 0xFF, (parry_weapon >> 8) & 0xFF, ((parry_weapon >> 16) & 0xFF) | 0x80,
        ])
        for hook_addr in (0x05CBF6, 0x05CC7B):
            pc = lorom_pc(hook_addr)
            self.assertEqual(self.rom[pc : pc + 4], expected_contact_hook, f"${hook_addr:06X}")
        for hook_addr in (0x05CBE9, 0x05CC6E):
            pc = lorom_pc(hook_addr)
            self.assertEqual(self.rom[pc : pc + 4], expected_parry_hook, f"${hook_addr:06X}")

        h = self._harness()
        h.put(0x001B, 0x01)
        h.put(0x001A, 0x01)

        # Unarmed friendly $44 and $45 on Sheet $BC skip body contact AND halberd parry!
        for slot, spr_id in ((2, 0x44), (3, 0x45)):
            h.put(0x0AA3, 0x61)  # Sheet $BC
            h.put(SPR_TYPE + slot, spr_id)
            h.put(SPR_SUBTYPE + slot, 0x08)

            h.calls.clear()
            res = h.call_jsl(check_contact, x=slot, db=0x05)
            self.assertEqual(h.calls, [], f"Friendly ${spr_id:02X} must skip Sprite_CheckDamageToLink_long")
            self.assertEqual(res["c"], 0)
            self.assertEqual(res["x"], slot)
            self.assertEqual(res["db"], 0x05)

            h.calls.clear()
            h.parry_points.clear()
            res_p = h.call_jsl(parry_weapon, x=slot, db=0x05)
            self.assertEqual(h.calls, [], f"Friendly ${spr_id:02X} must skip Guard_ParrySwordAttacks")
            self.assertEqual(res_p["x"], slot)

            # Hostile $44 / $45 (SprSubtype == 0) on Sheet $BC STILL hurts Link!
            h.put(SPR_SUBTYPE + slot, 0x00)
            h.calls.clear()
            h.call_jsl(check_contact, x=slot, db=0x05)
            self.assertEqual(h.calls, ["Sprite_CheckDamageToLink_long"])

            # Non-$BC Sheet $80 with SprSubtype == $08 STILL calls vanilla contact!
            h.put(0x0AA3, 0x64)
            h.put(SPR_SUBTYPE + slot, 0x08)
            h.calls.clear()
            h.call_jsl(check_contact, x=slot, db=0x05)
            self.assertEqual(h.calls, ["Sprite_CheckDamageToLink_long"])

        # Armed $45 lunge East (SprAction=4, SprMiscC=0) on Sheet $BC probes tip (24,7) then mid (17,7)
        h.put(0x0AA3, 0x61)
        h.put(SPR_TYPE + 4, 0x45)
        h.put(SPR_SUBTYPE + 4, 0x00)
        h.put(SPR_ACTION + 4, 4)
        h.put(SPR_MISCC + 4, 0)
        h.calls.clear()
        h.parry_points.clear()
        res_lunge = h.call_jsl(parry_weapon, x=4, db=0x05)
        self.assertEqual(res_lunge["x"], 4)
        self.assertEqual(h.calls, ["Guard_ParrySwordAttacks", "Guard_ParrySwordAttacks"])
        self.assertEqual(h.parry_points, [(24, 7), (17, 7)])
        self.assertEqual(h.illegal_bank_accesses, [])

    def test_16_night_p2_roster_source_contract(self) -> None:
        """Night p2 bound snapshot uses LoROM orgs, enforces --check, and clears Slot-1 contention."""
        import json
        import re
        import sys
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        sys.path.insert(0, str(root / "Scripts" / "Proposals"))
        sys.path.insert(0, str(root / "Scripts" / "Generate"))
        sys.path.insert(0, str(root / "Scripts" / "Validate"))
        import check_spriteset_slot_ownership as so  # noqa: E402
        import stage_post_b1_night_vram_and_pits as st  # noqa: E402
        import sync_sprite_sets_night_p2_vram as sync  # noqa: E402

        manifest_path = root / "Data/overworld/sprite_sets_night_p2_vram.json"
        asm_path = root / "Data/overworld/sprite_sets_night_p2_vram.asm"
        doc = json.loads(manifest_path.read_text(encoding="utf-8"))
        asm = asm_path.read_text(encoding="utf-8")
        self.assertEqual(doc["schema"], "oos-sprite-sets-night-p2-vram/v1")
        profiles = doc.get("profiles", {})
        self.assertTrue(profiles, "Manifest must register at least one known night roster profile")
        self.assertIn("base_oos168", profiles)

        anchor_snes = sync.pc_to_snes(st.OW_SPR_PTRS_EXPANDED[2] + sync.ANCHOR_MAP * 2)
        expected_map_order = [f"0x{m:02X}" for m in st.NIGHT_CONTENTION_MAPS]
        pal_snes_expected = sync.pc_to_snes(st.MAP_2F_P0_PAL_PC)

        for pname, pdoc in profiles.items():
            self.assertEqual(int(pdoc["anchor_ptr_table_snes"], 16), anchor_snes, pname)
            self.assertEqual([m["map_id"] for m in pdoc["maps"]], expected_map_order, pname)
            self.assertEqual(
                int(pdoc["anchor_ptr16"], 16),
                int(pdoc["maps"][0]["ptr_snes"].split(":")[1], 16),
                pname,
            )
            for m in pdoc["maps"]:
                list_pc = int(m["list_pc"], 16)
                list_snes = int(m["list_snes"], 16)
                ptr16 = int(m["ptr_snes"].split(":")[1], 16)
                self.assertEqual(list_snes, sync.pc_to_snes(list_pc), (pname, m["map_id"]))
                self.assertNotEqual(list_snes, list_pc, (pname, m["map_id"]))
                self.assertEqual(list_snes >> 16, st.DEFAULT_SPRITE_BANK, (pname, m["map_id"]))
                self.assertEqual(list_snes & 0xFFFF, ptr16, (pname, m["map_id"]))
                after_ids = [int(sid, 16) for sid in m["after_sprite_ids"]]
                entry_ids = [int(e["id"], 16) for e in m["entries"]]
                self.assertEqual(after_ids, entry_ids, (pname, m["map_id"]))
                self.assertFalse(
                    (set(after_ids) & so.SOLDIER_IDS) and (st.SPR_WOLFOS in after_ids),
                    f"Profile {pname} map {m['map_id']} retains Guard+Wolfos Slot-1 contention",
                )
            pal = pdoc["map_2f_p0_spr_pal"]
            self.assertEqual(pal["value"], f"0x{st.MAP_2F_TARGET_PAL:02X}", pname)
            self.assertEqual(int(pal["pc"], 16), st.MAP_2F_P0_PAL_PC, pname)
            self.assertEqual(int(pal["snes"], 16), pal_snes_expected, pname)

        # Tracked ASM uses the single-profile bound-snapshot contract (two-profile
        # if/elseif branching was retired in eb8a208b4 after bind_project_rosters in 2723d4381).
        asm_lines = asm.splitlines()
        self.assertGreaterEqual(len(asm_lines), 3)
        self.assertEqual(asm_lines[0], sync.BOUND_HEADER)
        self.assertEqual(asm_lines[1], "pushpc")
        self.assertEqual(asm_lines[-1], "pullpc")
        self.assertIsNone(re.search(r"^[ \t]*(?:if|elseif)[ \t]+read2\(", asm, re.M))
        self.assertNotIn("Unknown Map $1A p2 Bank $09 pointer", asm)

        block_re = re.compile(
            r"^[ \t]*;[ \t]*Map[ \t]+\$([0-9A-Fa-f]{2})[ \t]+p2[ \t]+\(\$09:([0-9A-Fa-f]{4})[ \t]*/[ \t]*PC[ \t]+\$([0-9A-Fa-f]{6})\)\n"
            r'[ \t]*assert[ \t]+read2\(\$([0-9A-Fa-f]{6})\)[ \t]*==[ \t]*\$([0-9A-Fa-f]{4}),[ \t]*"[^"]+"\n'
            r'[ \t]*assert[ \t]+read1\(\$([0-9A-Fa-f]{6})\)[ \t]*==[ \t]*\$FF,[ \t]*"[^"]+"\n'
            r"[ \t]*org[ \t]+\$([0-9A-Fa-f]{6})\n"
            r"((?:[ \t]*db[ \t]+\$[0-9A-Fa-f]{2},[ \t]*\$[0-9A-Fa-f]{2},[ \t]*\$[0-9A-Fa-f]{2}\n)+)"
            r"[ \t]*db[ \t]+\$FF[ \t]*$",
            re.M,
        )
        entry_re = re.compile(
            r"^[ \t]*db[ \t]+\$([0-9A-Fa-f]{2}),[ \t]*\$([0-9A-Fa-f]{2}),[ \t]*\$([0-9A-Fa-f]{2})[ \t]*$",
            re.M,
        )

        bound_maps: list[dict] = []
        expected_orgs: list[int] = []
        ptr_guards: list[tuple[int, int]] = []
        term_guards: list[int] = []
        for match in block_re.finditer(asm):
            map_id = int(match.group(1), 16)
            comment_ptr16 = int(match.group(2), 16)
            comment_pc = int(match.group(3), 16)
            ptr_table_snes = int(match.group(4), 16)
            ptr16 = int(match.group(5), 16)
            term_snes = int(match.group(6), 16)
            org_snes = int(match.group(7), 16)
            entries = [
                (int(e.group(1), 16), int(e.group(2), 16), int(e.group(3), 16))
                for e in entry_re.finditer(match.group(8))
            ]
            expected_table_snes = sync.pc_to_snes(st.OW_SPR_PTRS_EXPANDED[2] + map_id * 2)
            expected_list_pc = st.snes_to_pc((st.DEFAULT_SPRITE_BANK << 16) | ptr16)
            expected_list_snes = sync.pc_to_snes(expected_list_pc)
            expected_term_snes = sync.pc_to_snes(expected_list_pc + len(entries) * 3)
            self.assertEqual(comment_ptr16, ptr16, f"Map ${map_id:02X}")
            self.assertEqual(comment_pc, expected_list_pc, f"Map ${map_id:02X}")
            self.assertEqual(ptr_table_snes, expected_table_snes, f"Map ${map_id:02X}")
            self.assertEqual(org_snes, expected_list_snes, f"Map ${map_id:02X}")
            self.assertNotEqual(org_snes, expected_list_pc, f"Map ${map_id:02X}")
            self.assertEqual(org_snes >> 16, st.DEFAULT_SPRITE_BANK, f"Map ${map_id:02X}")
            self.assertEqual(term_snes, expected_term_snes, f"Map ${map_id:02X}")
            sids = {sid for _, _, sid in entries}
            self.assertFalse(
                (sids & so.SOLDIER_IDS) and (st.SPR_WOLFOS in sids),
                f"Bound snapshot map ${map_id:02X} retains Guard+Wolfos Slot-1 contention",
            )
            bound_maps.append(
                {
                    "map_id": map_id,
                    "ptr16": ptr16,
                    "list_pc": expected_list_pc,
                    "entries": entries,
                }
            )
            expected_orgs.append(org_snes)
            ptr_guards.append((ptr_table_snes, ptr16))
            term_guards.append(term_snes)

        self.assertEqual([m["map_id"] for m in bound_maps], list(st.NIGHT_CONTENTION_MAPS))
        expected_orgs.append(pal_snes_expected)
        org_addrs = [int(m.group(1), 16) for m in re.finditer(r"^\s*org \$([0-9A-Fa-f]{6})\s*$", asm, re.M)]
        self.assertEqual(org_addrs, expected_orgs)
        self.assertRegex(
            asm,
            rf"(?m)^[ \t]*org \${pal_snes_expected:06X}\n[ \t]*db \${st.MAP_2F_TARGET_PAL:02X}[ \t]*$",
        )

        # Verify build_rom.sh wires the required pre-assembly night_sprite_sets --check gate.
        build_sh = (root / "Scripts/Build/build_rom.sh").read_text(encoding="utf-8")
        self.assertRegex(
            build_sh,
            r'run_check\s+night_sprite_sets\s+1\s+python3\s+"\$repo_root/Scripts/Generate/sync_sprite_sets_night_p2_vram\.py"\s*\\\n\s*--root\s+"\$repo_root"\s+--rom\s+"\$base_rom"\s+--check',
        )

        # Verify Asar applies the bound snapshot on a matching ROM (control) and rejects
        # anchor drift, secondary pointer drift, and terminator drift (examples), and verify
        # sync_sprite_sets_night_p2_vram.py --check accepts a matching ROM (control) and
        # rejects mismatched pointers, unrecognized rosters, and Bank $09 overlaps (examples).
        asar = shutil.which("asar")
        if not asar:
            raise AssertionError("asar binary required")

        def _make_check_rom(map_specs: list[dict]) -> bytearray:
            rom_buf = bytearray(0x400000)
            empty_ptr16 = 0x8100
            rom_buf[st.snes_to_pc((st.DEFAULT_SPRITE_BANK << 16) | empty_ptr16)] = 0xFF
            for phase in range(3):
                table_pc = st.OW_SPR_PTRS_EXPANDED[phase]
                for area in range(0xA0):
                    off = table_pc + area * 2
                    rom_buf[off:off + 2] = empty_ptr16.to_bytes(2, "little")
            rom_buf[st.MAP_2F_P0_PAL_PC] = st.MAP_2F_TARGET_PAL
            for spec in map_specs:
                off = st.OW_SPR_PTRS_EXPANDED[2] + spec["map_id"] * 2
                rom_buf[off:off + 2] = spec["ptr16"].to_bytes(2, "little")
                pos = st.snes_to_pc((st.DEFAULT_SPRITE_BANK << 16) | spec["ptr16"])
                for y, x, sid in spec["entries"]:
                    rom_buf[pos:pos + 3] = bytes((y, x, sid))
                    pos += 3
                rom_buf[pos] = 0xFF
            return rom_buf

        with tempfile.TemporaryDirectory(prefix="oos-night-p2-guards-") as tmp:
            td = Path(tmp)
            stub_asm = td / "apply.asm"
            stub_rom = td / "test.sfc"
            stub_asm.write_text(
                'lorom\norg $008000\nincsrc "Data/overworld/sprite_sets_night_p2_vram.asm"\n',
                encoding="utf-8",
            )
            seed = bytearray(0x400000)
            for ptr_snes, ptr16 in ptr_guards:
                pc = lorom_pc(ptr_snes)
                seed[pc:pc + 2] = ptr16.to_bytes(2, "little")
            for term_snes in term_guards:
                seed[lorom_pc(term_snes)] = 0xFF
            seed[st.MAP_2F_P0_PAL_PC] = 0x01

            # Control (Asar): matching Bank $09 pointers + $FF terminators assemble cleanly.
            stub_rom.write_bytes(seed)
            ok = subprocess.run(
                [asar, "--no-title-check", "-I" + str(root), str(stub_asm), str(stub_rom)],
                cwd=str(root), capture_output=True, text=True, errors="replace",
            )
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            patched_rom = stub_rom.read_bytes()
            self.assertEqual(patched_rom[st.MAP_2F_P0_PAL_PC], st.MAP_2F_TARGET_PAL)
            for bmap in bound_maps:
                expected_bytes = bytearray()
                for y, x, sid in bmap["entries"]:
                    expected_bytes.extend((y, x, sid))
                expected_bytes.append(0xFF)
                start_pc = bmap["list_pc"]
                self.assertEqual(
                    patched_rom[start_pc:start_pc + len(expected_bytes)],
                    bytes(expected_bytes),
                    f"Map ${bmap['map_id']:02X} list bytes mismatch after Asar patch",
                )

            # Example (Asar): anchor pointer drift ($2896EC) -> assert read2 failure.
            bad_anchor = bytearray(seed)
            bad_anchor[lorom_pc(ptr_guards[0][0])] ^= 0x01
            stub_rom.write_bytes(bad_anchor)
            fail_anchor = subprocess.run(
                [asar, "--no-title-check", "-I" + str(root), str(stub_asm), str(stub_rom)],
                cwd=str(root), capture_output=True, text=True, errors="replace",
            )
            self.assertNotEqual(fail_anchor.returncode, 0)

            # Example (Asar): secondary pointer drift ($2896EE) -> assert read2 failure.
            bad_ptr = bytearray(seed)
            bad_ptr[lorom_pc(ptr_guards[1][0])] ^= 0x01
            stub_rom.write_bytes(bad_ptr)
            fail_ptr = subprocess.run(
                [asar, "--no-title-check", "-I" + str(root), str(stub_asm), str(stub_rom)],
                cwd=str(root), capture_output=True, text=True, errors="replace",
            )
            self.assertNotEqual(fail_ptr.returncode, 0)

            # Example (Asar): terminator drift ($FF cleared) -> assert read1 failure.
            bad_term = bytearray(seed)
            bad_term[lorom_pc(term_guards[0])] = 0x00
            stub_rom.write_bytes(bad_term)
            fail_term = subprocess.run(
                [asar, "--no-title-check", "-I" + str(root), str(stub_asm), str(stub_rom)],
                cwd=str(root), capture_output=True, text=True, errors="replace",
            )
            self.assertNotEqual(fail_term.returncode, 0)

            # Control (--check): ROM matching the bound snapshot passes API and CLI without mutation.
            matching_bytes = bytes(_make_check_rom(bound_maps))
            matching_rom = td / "matching.sfc"
            matching_rom.write_bytes(matching_bytes)
            ok_match, msg_match = sync.check_rom_snapshot(matching_rom, manifest_path, asm_path)
            self.assertTrue(ok_match, msg_match)
            self.assertIn("snapshot matches", msg_match)
            cli_ok = subprocess.run(
                [
                    sys.executable,
                    str(root / "Scripts/Generate/sync_sprite_sets_night_p2_vram.py"),
                    "--root", str(root),
                    "--rom", str(matching_rom),
                    "--check",
                ],
                cwd=str(root), capture_output=True, text=True, errors="replace",
            )
            self.assertEqual(cli_ok.returncode, 0, cli_ok.stdout + cli_ok.stderr)
            self.assertIn("snapshot matches", cli_ok.stdout)
            self.assertEqual(matching_rom.read_bytes(), matching_bytes)

            # Example (--check): mismatched base ROM pointers fail with actionable pointer diff and no mutation.
            base_specs = [
                {
                    "map_id": int(m["map_id"], 16),
                    "ptr16": int(m["ptr_snes"].split(":")[1], 16),
                    "entries": [
                        (int(e["y"]), int(e["x"]), int(e["id"], 16))
                        for e in m["entries"]
                    ],
                }
                for m in profiles["base_oos168"]["maps"]
            ]
            if base_specs[0]["ptr16"] == bound_maps[0]["ptr16"]:
                for idx, spec in enumerate(base_specs):
                    spec["ptr16"] = 0xD400 + idx * 0x20
            mismatched_bytes = bytes(_make_check_rom(base_specs))
            mismatched_rom = td / "mismatched.sfc"
            mismatched_rom.write_bytes(mismatched_bytes)
            ok_mismatch, msg_mismatch = sync.check_rom_snapshot(mismatched_rom, manifest_path, asm_path)
            self.assertFalse(ok_mismatch)
            self.assertIn("Map $1A p2", msg_mismatch)
            self.assertIn(f"$09:{base_specs[0]['ptr16']:04X}", msg_mismatch)
            self.assertIn(f"$09:{bound_maps[0]['ptr16']:04X}", msg_mismatch)
            self.assertIn("--bind-project-rosters", msg_mismatch)
            self.assertIn("dev_project_build.py", msg_mismatch)
            cli_mismatch = subprocess.run(
                [
                    sys.executable,
                    str(root / "Scripts/Generate/sync_sprite_sets_night_p2_vram.py"),
                    "--root", str(root),
                    "--rom", str(mismatched_rom),
                    "--check",
                ],
                cwd=str(root), capture_output=True, text=True, errors="replace",
            )
            self.assertEqual(cli_mismatch.returncode, 1, cli_mismatch.stdout + cli_mismatch.stderr)
            self.assertIn("Map $1A p2", cli_mismatch.stderr)
            self.assertEqual(mismatched_rom.read_bytes(), mismatched_bytes)

            # Example (--check): unrecognized night roster is rejected.
            bad_roster_specs = [
                {
                    "map_id": m["map_id"],
                    "ptr16": m["ptr16"],
                    "entries": list(m["entries"]),
                }
                for m in bound_maps
            ]
            y0, x0, _sid0 = bad_roster_specs[0]["entries"][0]
            bad_roster_specs[0]["entries"][0] = (y0, x0, 0x99)
            bad_roster_rom = td / "bad_roster.sfc"
            bad_roster_rom.write_bytes(_make_check_rom(bad_roster_specs))
            ok_bad_roster, msg_bad_roster = sync.check_rom_snapshot(bad_roster_rom, manifest_path, asm_path)
            self.assertFalse(ok_bad_roster)
            self.assertIn("Unrecognized night sprite roster", msg_bad_roster)

            # Example (--check): Bank $09 cross-phase pointer overlap is rejected.
            overlap_buf = _make_check_rom(bound_maps)
            overlap_off = st.OW_SPR_PTRS_EXPANDED[0] + 0x00 * 2
            overlap_buf[overlap_off:overlap_off + 2] = bound_maps[0]["ptr16"].to_bytes(2, "little")
            overlap_rom = td / "overlap.sfc"
            overlap_rom.write_bytes(overlap_buf)
            ok_overlap, msg_overlap = sync.check_rom_snapshot(overlap_rom, manifest_path, asm_path)
            self.assertFalse(ok_overlap)
            self.assertIn("overlaps $00 phase 0", msg_overlap)

        for rom_cand in (sync.resolve_yaze_rom(), sync.resolve_base_rom()):
            if rom_cand is None:
                continue
            staged = bytearray(rom_cand.read_bytes())
            st.apply_night_vram_fixes(staged)
            st.apply_map_2f_palette_parity(staged)
            self.assertEqual(staged[st.MAP_2F_P0_PAL_PC], st.MAP_2F_TARGET_PAL)
            rep = so.scan_spriteset_slot_ownership(bytes(staged), root=root)
            night = [c["key"] for c in rep["conflicts"] if c["kind"] == "night_hylianguard_vs_wolfos_slot1"]
            self.assertEqual(night, [], f"Night conflict remained on {rom_cand}")

    def test_17_fast_oam_parity_and_parry_broadphase(self) -> None:
        """Fast 8-bit OAM path matches clipped 9-bit path bit-for-bit; parry broad-phase is exact."""
        h = self._harness()
        h.put(0x001B, 0x01)
        h.put(0x00A0, 0x49)
        h.put(0x0AA3, 0x61)  # Sheet $BC
        h.put(VRAM_STATE, 0x80)
        h.put(LAST_AREA, 0x49)
        h.put(LAST_IND, 0x80)
        h.stream_all_vram()

        # 1. Exhaustive OAM parity: fast path (sx=100) vs clipped path (sx=11, delta +89)
        #    across all tiers, unarmed, all 4 directions, patrol/alert/lunge, walk steps, flash,
        #    and $92 page-crossing ($0AFE -> $0B01).
        draw_entry = self.labels["HylianGuard_TryDraw"] | 0x800000
        for spr_type, subtype, expected_slots in (
            (0x42, 0x00, 4),  # Tier 1 Emerald armed
            (0x41, 0x00, 4),  # Tier 2 Cobalt armed
            (0x43, 0x00, 4),  # Tier 3 Indigo armed
            (0x4B, 0x00, 2),  # Tier 1 Recruit unarmed
            (0x41, 0x08, 2),  # Friendly NPC unarmed
        ):
            actions = (1,) if expected_slots == 2 else (1, 3, 4)
            for action in actions:
                for direction in range(4):
                    for step in (0, 1):
                        for flash in (0, 3):
                            with self.subTest(t=hex(spr_type), sub=subtype, act=action, d=direction, step=step, fl=flash):
                                def run_draw(sx: int, sy: int, hi_base: int = OAM_HI_BUF) -> tuple[list[dict[str, int]], int]:
                                    h.setup_oam(sx=sx, sy=sy, prop=0x20, slots=8)
                                    h.put16(0x0092, hi_base)
                                    for j in range(8):
                                        h.put(hi_base + j, 0x00)
                                    h.put(SPR_TYPE, spr_type)
                                    h.put(SPR_SUBTYPE, subtype)
                                    h.put(SPR_ACTION, action)
                                    h.put(SPR_MISCC, direction)
                                    h.put(SPR_XSPD, 16 if step else 0)
                                    h.put(0x001A, 0x08 if step else 0x00)
                                    h.put(SPR_FLASH, flash)
                                    res = h.call_jsl(draw_entry, x=0, db=0x05)
                                    self.assertEqual(res["c"], 1)
                                    self.assertEqual(h.get16(0x0092), hi_base)
                                    out = []
                                    for idx in range(expected_slots):
                                        b = OAM_BUF + idx * 4
                                        hi = h.get(hi_base + idx)
                                        x9 = h.get(b) | ((hi & 1) << 8)
                                        if x9 >= 256:
                                            x9 -= 512
                                        out.append({
                                            "x": x9, "y": h.get(b + 1),
                                            "chr": h.get(b + 2), "prop": h.get(b + 3),
                                            "size": (hi >> 1) & 1, "hi": hi,
                                        })
                                    return out, res["steps"]

                                fast_oam, fast_steps = run_draw(100, 100, hi_base=0x0AFE)
                                clip_oam, _ = run_draw(11, 100, hi_base=0x0AFE)
                                for idx in range(expected_slots):
                                    self.assertEqual(fast_oam[idx]["hi"] & 1, 0)
                                    self.assertEqual(
                                        (fast_oam[idx]["x"], fast_oam[idx]["y"], fast_oam[idx]["chr"], fast_oam[idx]["prop"], fast_oam[idx]["size"]),
                                        (clip_oam[idx]["x"] + 89, clip_oam[idx]["y"], clip_oam[idx]["chr"], clip_oam[idx]["prop"], clip_oam[idx]["size"]),
                                    )
                                # Steady-state fast draw must stay lean and faster than clipped path
                                if spr_type == 0x42 and action == 1 and direction == 2 and step == 0 and flash == 0:
                                    h.setup_oam(sx=100, sy=100, prop=0x20, slots=4)
                                    h.put(SPR_TYPE, spr_type)
                                    h.put(SPR_SUBTYPE, subtype)
                                    h.put(SPR_ACTION, action)
                                    h.put(SPR_MISCC, direction)
                                    h.put(SPR_XSPD, 0)
                                    h.put(0x001A, 0x00)
                                    h.put(SPR_FLASH, 0)
                                    res_warm = h.call_jsl(draw_entry, x=0, db=0x05)
                                    self.assertLess(res_warm["steps"], 350)
                                    h.setup_oam(sx=11, sy=100, prop=0x20, slots=4)
                                    res_clip = h.call_jsl(draw_entry, x=0, db=0x05)
                                    self.assertLess(res_warm["steps"], res_clip["steps"] - 80)

        # 2. Fast-path exact screen corners (12, 15) and (235, 207) never clip or wrap!
        for sx, sy in ((12, 15), (235, 207)):
            for action in (1, 3, 4):
                for direction in range(4):
                    h.setup_oam(sx=sx, sy=sy, prop=0x20, slots=4)
                    h.put(SPR_TYPE, 0x43)
                    h.put(SPR_SUBTYPE, 0x00)
                    h.put(SPR_ACTION, action)
                    h.put(SPR_MISCC, direction)
                    h.put(SPR_XSPD, 16)
                    h.put(0x001A, 0x08)
                    h.put(SPR_FLASH, 0)
                    h.call_jsl(draw_entry, x=0, db=0x05)
                    for ent in h.read_oam_slots(4):
                        self.assertGreaterEqual(ent["x"], 0)
                        self.assertLessEqual(ent["x"], 255)
                        self.assertLess(ent["y"], 0xE0)
                        self.assertEqual(ent["hi"] & 1, 0)

        # 3. HylianGuard_ParryWeapon two-tier broad-phase (idle $44==$80 vs swing) & preconditions
        parry_entry = self.labels["HylianGuard_ParryWeapon"] | 0x800000
        def run_parry(
            dx: int,
            dy: int,
            *,
            z44: int = 0x00,
            frame: int = 0x00,
            z037b: int = 0x00,
            floor_diff: bool = False,
            invuln: int = 0,
            recoil: int = 0,
            stun: int = 0,
        ) -> list[str]:
            lx, ly = 0x0180, 0x0180
            sx_w, sy_w = (lx + dx) & 0xFFFF, (ly + dy) & 0xFFFF
            h.put16(0x0022, lx)
            h.put16(0x0020, ly)
            h.put(0x0D10, sx_w & 0xFF)
            h.put(0x0D30, (sx_w >> 8) & 0xFF)
            h.put(0x0D00, sy_w & 0xFF)
            h.put(0x0D20, (sy_w >> 8) & 0xFF)
            h.put(0x0044, z44)
            h.put(0x001A, frame)
            h.put(0x037B, z037b)
            h.put(0x00EE, 1 if floor_diff else 0)
            h.put(0x0F20, 0)
            h.put(0x0046, invuln)
            h.put(0x004D, recoil)
            h.put(0x0EF0, stun)
            h.put(SPR_TYPE, 0x43)
            h.put(SPR_SUBTYPE, 0x00)
            h.put(SPR_ACTION, 4)
            h.put(SPR_MISCC, 0)
            h.calls.clear()
            h.parry_points.clear()
            res = h.call_jsl(parry_entry, x=0, db=0x05)
            self.assertEqual(res["mf"], 1)
            self.assertEqual(res["xf"], 1)
            return list(h.calls)

        # Swing ($44 != $80): exact [-80..+79] boundaries execute both parry probes
        for dx, dy in ((0, 0), (79, 0), (-80, 0), (0, 79), (0, -80), (79, -80)):
            self.assertEqual(run_parry(dx, dy, z44=0x00), ["Guard_ParrySwordAttacks", "Guard_ParrySwordAttacks"], f"swing({dx},{dy})")
        for dx, dy in ((80, 0), (-81, 0), (0, 80), (0, -81), (120, 120)):
            self.assertEqual(run_parry(dx, dy, z44=0x00), [], f"swing-far({dx},{dy})")
        # Idle ($44 == $80): tight [-36..+35] box on even frames, skipped on odd frames & $037B
        for dx, dy in ((0, 0), (35, 0), (-36, 0), (0, 35), (0, -36)):
            self.assertEqual(run_parry(dx, dy, z44=0x80, frame=0), ["Guard_ParrySwordAttacks", "Guard_ParrySwordAttacks"], f"idle({dx},{dy})")
        for dx, dy in ((36, 0), (-37, 0), (0, 36), (0, -37), (60, 0)):
            self.assertEqual(run_parry(dx, dy, z44=0x80, frame=0), [], f"idle-far({dx},{dy})")
        self.assertEqual(run_parry(0, 0, z44=0x80, frame=1), [])
        self.assertEqual(run_parry(0, 0, z44=0x80, frame=0, z037b=1), [])
        # Vanilla preconditions skip immediately
        self.assertEqual(run_parry(0, 0, floor_diff=True), [])
        self.assertEqual(run_parry(0, 0, invuln=5), [])
        self.assertEqual(run_parry(0, 0, recoil=1), [])
        self.assertEqual(run_parry(0, 0, stun=0x80), [])
        self.assertEqual(h.illegal_bank_accesses, [])

    def test_18_transition_and_incvram_defer_no_partial_corrupt(self) -> None:
        """Never arm or advance Slot-1 DMA during $11!=0 transitions or $19!=0 incremental sprite reloads."""
        h = self._harness()
        draw_entry = self.labels["HylianGuard_TryDraw"] | 0x800000
        nmi_entry = self.labels["HylianGuard_NmiUpload"]
        h.put(0x0010, 0x09)    # Overworld module
        h.put(0x001B, 0x00)    # Outdoors
        h.put(0x008A, 0x1B)    # Kalyxo Castle Courtyard
        h.put(0x0AA3, 0x03)    # Sheet $BC (seeded in mock SpriteBlockset)
        h.put(SPR_TYPE, 0x4B)  # Green Recruit
        h.put(SPR_MISCC, 2)    # South

        # 1. During OW transition ($11 == $03): TryDraw MUST NOT arm VRAM and MUST hide OAM!
        h.put(0x0011, 0x03)
        h.put(0x0019, 0x00)
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=8)
        res = h.call_jsl(draw_entry, x=0, db=0x05)
        self.assertEqual(res["c"], 1)
        self.assertEqual(h.get(VRAM_STATE), 0x00, "Must not arm Slot-1 VRAM while $11 != 0")
        for ent in h.read_oam_slots(8):
            self.assertEqual(ent["y"], 0xF0)

        # 2. If a mid-stream upload ($81) is interrupted by $11 != 0 or $19 != 0:
        #    NmiUpload aborts back to $00 with ZERO DMA (never skips Stage 0 after vanilla overwrite!).
        for z11, z19 in ((0x06, 0x00), (0x00, 0x01)):
            h.put(0x0011, z11)
            h.put(0x0019, z19)
            h.put(VRAM_STATE, 0x81)
            before = len(h.dma_transfers)
            res_nmi = h.call_jsl(nmi_entry, a=0x5A, x=0x1234, y=0x5678, db=0x00, m8=True, x8=False)
            self.assertEqual(len(h.dma_transfers), before, f"Must skip DMA when $11={z11:#x} $19={z19:#x}")
            self.assertEqual(h.get(VRAM_STATE), 0x00, "Interrupted mid-stream must reset to $00")
            self.assertEqual((res_nmi["a"], res_nmi["x"], res_nmi["y"], res_nmi["db"]), (0x5A, 0x1234, 0x5678, 0x00))

        # 3. Once settled ($11 == 0, $19 == 0): arms $80 and streams all 8 stages bit-exact!
        h.put(0x0011, 0x00)
        h.put(0x0019, 0x00)
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=8)
        h.call_jsl(draw_entry, x=0, db=0x05)
        self.assertEqual(h.get(VRAM_STATE), 0x80)
        h.stream_all_vram()
        self.assertEqual(h.get(VRAM_STATE), 0x01)

        raw = guard_art.OUT_4BPP.read_bytes()
        for blk_idx in range(16):
            row, col = blk_idx // 8, blk_idx % 8
            v_top = (0x5400 + row * 0x200 + col * 0x20) * 2
            v_bot = v_top + 0x200
            got = bytes(h.vram[v_top : v_top + 64]) + bytes(h.vram[v_bot : v_bot + 64])
            self.assertEqual(got, raw[blk_idx * 128 : (blk_idx + 1) * 128], f"Block {blk_idx} mismatch")

        # 4. In-place $19 != 0 reload while steady-state live ($01) invalidates back to $00!
        h.put(0x0019, 0x01)
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=8)
        h.call_jsl(draw_entry, x=0, db=0x05)
        self.assertEqual(h.get(VRAM_STATE), 0x00)
        self.assertEqual(h.illegal_bank_accesses, [])

    def test_19_guard48_post_throw_keeps_oam_budget_and_hides_halberd(self) -> None:
        """$48 Red Javelin post-throw ($0DC0 >= $14) hides halberd slots without shrinking SprNbrOAM below 4."""
        h = self._harness()
        draw48 = self.labels["HylianGuard_Draw48"] | 0x800000
        h.put(0x001B, 0x01)
        h.put(0x00A0, 0x56)
        h.put(0x0AA3, 0x61)  # Sheet $BC
        h.put(VRAM_STATE, 0x80)
        h.put(LAST_AREA, 0x56)
        h.put(LAST_IND, 0x80)
        h.stream_all_vram()

        # Armed $48 ($0DC0 == $03, vanilla SprNbrOAM == $06): emits 4 tiles and trims to 4
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=6, slot=2)
        h.put(SPR_TYPE + 2, 0x48)
        h.put(SPR_SUBTYPE + 2, 0x00)
        h.put(SPR_MISCC + 2, 2)
        h.put(SPR_GFX + 2, 0x03)
        h.call_jsl(draw48, x=2, db=0x05, nested_return=True)
        self.assertEqual(h.get(SPR_NBROAM + 2) & 0x1F, 4)
        oam_armed = h.read_oam_slots(6)
        self.assertEqual([e["chr"] for e in oam_armed[:4]], [0x46, 0x48, 0x40, 0x6A])
        self.assertEqual([e["y"] for e in oam_armed[4:6]], [0xF0, 0xF0])

        # Post-throw $48 ($0DC0 == $14): emits 2 tiles (Helmet + Body), hides slots 2..3,
        # and MUST preserve SprNbrOAM == 4 so reloading spear never overflows OAM!
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=4, slot=2)
        h.put(SPR_GFX + 2, 0x14)
        h.call_jsl(draw48, x=2, db=0x05, nested_return=True)
        self.assertEqual(h.get(SPR_NBROAM + 2) & 0x1F, 4, "$48 post-throw must keep SprNbrOAM == 4")
        oam_post = h.read_oam_slots(4)
        self.assertEqual([e["chr"] for e in oam_post[:2]], [0x40, 0x6A])
        self.assertEqual([e["y"] for e in oam_post[2:4]], [0xF0, 0xF0], "Slots 2..3 must be hidden post-throw")
        self.assertEqual(h.get(OAM_BUF + 4 * 4 + 1), 0x77, "Shadow sentinel untouched")

        # Reloaded $48 ($0DC0 == $03): writes all 4 tiles safely inside preserved 4-slot allocation!
        h.setup_oam(sx=100, sy=100, prop=0x20, slots=4, slot=2)
        h.put(SPR_GFX + 2, 0x03)
        h.call_jsl(draw48, x=2, db=0x05, nested_return=True)
        self.assertEqual(h.get(SPR_NBROAM + 2) & 0x1F, 4)
        oam_reload = h.read_oam_slots(4)
        self.assertEqual([e["chr"] for e in oam_reload[:4]], [0x46, 0x48, 0x40, 0x6A])
        self.assertEqual(h.get(OAM_BUF + 4 * 4 + 1), 0x77, "Shadow sentinel untouched on reload")
        self.assertEqual(h.illegal_bank_accesses, [])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--render-preview", type=Path, default=None)
    args, remaining = parser.parse_known_args()
    if args.render_preview is not None:
        render_compiled_preview(args.render_preview)
        print(f"Rendered compiled LakeSnes preview -> {args.render_preview}")
        raise SystemExit(0)
    unittest.main(argv=[sys.argv[0]] + remaining)
