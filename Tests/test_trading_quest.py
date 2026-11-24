#!/usr/bin/env python3
"""Compiled 65816 CPU + Menu integration tests for the Yoshi Doll Trading Quest Engine.

Covers:
  1. Core/sram.asm allocation ($7EF43D immediately after KorokCoveQuestFlags $7EF43C,
     FreeBlock_Dreams boundary update to $7EF43E / 97 bytes, !TradeStep_* constants,
     vanilla 5-page checksummed save range $7EF000-$7EF4FD).
  2. Bank $66 constraints (Items/trading_quest.asm uses pushpc/pullpc at $668000,
     @manifest-org-bank=$66, zero PHK/PLB or .w WRAM accesses, zero bytes in
     Banks $2B/$30/$31/$32, zero story/dialogue prose).
  3. Compiled 65816 execution on LakeSnes:
     - Old-save / unstarted ($7EF43D == $00) safety across every API & Menu draw
     - Start ($00 -> $01) idempotency
     - Full step chain transitions $00 -> $01 -> ... -> $0A (!TradeStep_SecretsSeal)
     - Bounds clamping & out-of-range garbage ($0B, $7F, $80, $FF) sanitization
     - TradingQuest_CanTrade_Long, TradingQuest_TryTrade_Long, TradingQuest_CheckNpcStage_Long
     - TradingQuest_GetIconTiles_Long for steps 0..10 + out-of-range (Steps $01..$0A
       stream dynamic 2bpp CHR into reclaimed blank-pendant tiles $104/$105/$114/$115
       at VRAM $7820/$78A0 — zero collision with $14B-$14E Chest/Key or $149-$14A carrots)
     - Upper-bank DBR safety (cpu.db = 0x66, 0x2D, 0x00) with zero non-WRAM writes
     - 5-page SRAM save/checksum/reset/reload persistence
     - Full MenuMapTravel_Draw + TradingQuest_DrawMenuSlot_Long integration on
       Map & Spoils rows 9..10 without touching Area Name, Mini-Map, Spoils, or borders.
"""
from __future__ import annotations

import ctypes as C
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from d4_compiled_fight_check import Cpu  # noqa: E402

SRAM_TRADING_STEP = 0x7EF43D
WRAM_TRADE_CHR_CACHE = 0x7EC87C
PANEL_BLANK = 0x3417
SPACE_TILE = 0x20F5
TRADE_STEP_MAX = 0x0A

EXPECTED_STEPS: list[tuple[int, str, str, tuple[int, int, int, int]]] = [
    (0x00, "!TradeStep_None", "", (0x20F5, 0x20F5, 0x20F5, 0x20F5)),
    (0x01, "!TradeStep_YoshiDoll", "YOSHI DOLL", (0x3D04, 0x3D05, 0x3D14, 0x3D15)),
    (0x02, "!TradeStep_VelvetCloak", "VELVET CLOAK", (0x2504, 0x2505, 0x2514, 0x2515)),
    (0x03, "!TradeStep_PocketWatch", "POCKET WATCH", (0x2904, 0x2905, 0x2914, 0x2915)),
    (0x04, "!TradeStep_GhostShroom", "GHOST SHROOM", (0x2D04, 0x2D05, 0x2D14, 0x2D15)),
    (0x05, "!TradeStep_ChateauBrew", "CHATEAU BREW", (0x2504, 0x2505, 0x2514, 0x2515)),
    (0x06, "!TradeStep_SecretDiary", "SECRET DIARY", (0x2504, 0x2505, 0x2514, 0x2515)),
    (0x07, "!TradeStep_LostMelody", "LOST MELODY", (0x3504, 0x3505, 0x3514, 0x3515)),
    (0x08, "!TradeStep_OwlQuill", "OWL QUILL", (0x2904, 0x2905, 0x2914, 0x2915)),
    (0x09, "!TradeStep_MothLantern", "MOTH LANTERN", (0x2904, 0x2905, 0x2914, 0x2915)),
    (0x0A, "!TradeStep_SecretsSeal", "SECRETS SEAL", (0x3504, 0x3505, 0x3514, 0x3515)),
]


def find_lakesnes() -> Path | None:
    env = os.environ.get("OOS_LAKESNES")
    cands = [Path(env)] if env else []
    cands.extend([
        ROOT.parent / "lakesnes",
        ROOT.parent.parent / "lakesnes",
        Path("/Users/scawful/src/hobby/lakesnes"),
    ])
    for cand in cands:
        if (cand / "snes" / "cpu.c").is_file():
            return cand
    return None


def find_asar() -> str | None:
    found = shutil.which("asar") or shutil.which("z3asm")
    if found:
        return found
    fallback = Path("/Users/scawful/src/third_party/asar-repo/build/asar/bin/asar")
    return str(fallback) if fallback.is_file() else None


_LAKESNES_LIB = None
_LAKESNES_TMP = None


def get_lakesnes_lib():
    global _LAKESNES_LIB, _LAKESNES_TMP
    if _LAKESNES_LIB is not None:
        return _LAKESNES_LIB
    src_root = find_lakesnes()
    if src_root is None:
        return None
    _LAKESNES_TMP = tempfile.TemporaryDirectory(prefix="oos-trade-lakesnes-")
    so_path = Path(_LAKESNES_TMP.name) / "libcpu.dylib"
    subprocess.run(
        [
            "cc", "-shared", "-fPIC", "-O2",
            str(src_root / "snes" / "cpu.c"),
            str(src_root / "snes" / "statehandler.c"),
            "-o", str(so_path),
        ],
        check=True,
    )
    lib = C.CDLL(str(so_path))
    lib.cpu_init.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p, C.c_void_p]
    lib.cpu_init.restype = C.POINTER(Cpu)
    lib.cpu_runOpcode.argtypes = [C.POINTER(Cpu)]
    lib.cpu_runOpcode.restype = C.c_int
    lib.cpu_free.argtypes = [C.POINTER(Cpu)]
    _LAKESNES_LIB = lib
    return lib


def extract_block(text: str, label: str) -> str:
    start = text.index(label + ":")
    opened = text.index("{", start)
    depth = 1
    i = opened + 1
    while depth:
        depth += (text[i] == "{") - (text[i] == "}")
        i += 1
    return text[start:i] + "\n"


def parse_sym(sym_path: Path) -> tuple[dict[str, int], dict[int, list[str]]]:
    labels: dict[str, int] = {}
    sources: dict[int, str] = {}
    banks_by_src: dict[int, set[int]] = {}
    section = None
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if not s or s.startswith(";"):
            continue
        if s.startswith("["):
            section = s
            continue
        if section == "[source files]":
            m = re.match(r"^([0-9A-Fa-f]+)\s+[0-9A-Fa-f]+\s+(.+)$", s)
            if m:
                sources[int(m.group(1), 16)] = m.group(2)
        elif section == "[labels]":
            m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", s)
            if m and ":" not in m.group(3):
                labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
        elif section == "[addr-to-line mapping]":
            m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+([0-9A-Fa-f]+):", s)
            if m:
                bank = int(m.group(1), 16)
                src_id = int(m.group(3), 16)
                banks_by_src.setdefault(src_id, set()).add(bank)
    src_banks = {
        idx: sorted(banks) for idx, banks in banks_by_src.items()
    }
    return labels, {sources[k]: v for k, v in src_banks.items() if k in sources}


def assemble_trading_fixture() -> tuple[bytes, dict[str, int], dict[str, list[int]]]:
    asar = find_asar()
    assert asar is not None, "asar binary required"

    menu_map_travel = (ROOT / "Menu" / "menu_map_travel.asm").read_text(encoding="utf-8")
    menu_draw = (ROOT / "Menu" / "menu_draw.asm").read_text(encoding="utf-8")
    menu_v5_ext = (ROOT / "Menu" / "menu_v5_ext.asm").read_text(encoding="utf-8")
    menu_map_names = (ROOT / "Menu" / "menu_map_names.asm").read_text(encoding="utf-8")
    menu_journal = (ROOT / "Menu" / "menu_journal.asm").read_text(encoding="utf-8")
    ownership = (ROOT / "Core" / "oosx_expansion.asm").read_text(encoding="utf-8")
    receipt_masks = ownership.split("OOSX_ItemReceiptMasks:\n", 1)[1].split("assert pc()", 1)[0]

    draw_bg_block = extract_block(menu_draw, "Menu_DrawBackground")
    map_travel_draw_block = extract_block(menu_map_travel, "MenuMapTravel_Draw")
    map_area_name_block = extract_block(menu_map_travel, "MenuMapTravel_AreaName")
    resolve_name_block = extract_block(menu_v5_ext, "MenuMap_ResolveAreaNamePtr_Near")
    draw_area_right_block = extract_block(menu_v5_ext, "MenuMap_DrawAreaNameRight_Long")
    cell_owned_block = extract_block(menu_v5_ext, "MenuMap_CellOwned_Long")
    map_move_block = extract_block(menu_v5_ext, "MenuMap_Move_Long")
    map_move_v2_block = extract_block(menu_journal, "MenuMapV2_Move_Long")
    draw_top_footer_block = extract_block(menu_v5_ext, "MenuMap_DrawTopFooter_Long")

    with tempfile.TemporaryDirectory(prefix="oos-trade-asm-") as tmp:
        td = Path(tmp)
        rom_path = td / "fixture.sfc"
        asm_path = td / "fixture.asm"
        sym_path = td / "fixture.sym"
        # 4 MiB LoROM covers banks $00..$7F (including Bank $2D, $2E, $54, $66).
        rom_path.write_bytes(bytes(0x400000))

        # Copy included files cleanly into temp dir or use relative paths from ROOT
        asm_src = f"""lorom
!DISABLE_ITEMS = 0
!SPECIAL_OVERWORLD_NATIVE = 0
function menu_offset(y,x) = (y*64)+(x*2)

incsrc "{ROOT / 'Core' / 'sram.asm'}"
!TRADING_QUEST_CHR_CACHE_DEFINED = 1
TradingQuestChrCache = $7EC87C
HudTradeChrCache     = $7EC87D
JournalIconChrCache  = $7EC87E
HudBufferDirty       = $7EC870

org $2D8000
OOSX_ItemReceiptMasks:
{receipt_masks}
{extract_block(ownership, "OOSD_CheckBigKey_Long")}
{extract_block(ownership, "OOSD_CheckCompass_Long")}
menu_frame:
  incbin "{ROOT / 'Menu' / 'tilemaps' / 'menu_frame.tilemap'}"
{draw_bg_block}
Menu_DrawBigKey:
  RTS
Menu_DrawBigChestKey:
  RTS
Menu_OracleTreasureOwned_Long:
  SEP #$30
  STZ.b $02 : STZ.b $03
  RTL
Menu_Quest_Number3_Long:
  SEP #$30
  RTL
Menu_Equipment_CountLow:
  db $8B,$8D,$8F,$91,$93,$95
Menu_Equipment_SupplyNames:
  dw $2551,$2550,$255D,$2550,$255D,$2550,$20F5,$20F5,$20F5,$20F5,$20F5,$20F5,$20F5,$20F5
  dw $255F,$2558,$255D,$2554,$2550,$255F,$255F,$255B,$2554,$20F5,$20F5,$20F5,$20F5,$20F5
  dw $2561,$255E,$2552,$255A,$20F5,$255C,$2554,$2550,$2563,$20F5,$20F5,$20F5,$20F5,$20F5
  dw $2562,$2554,$2550,$2562,$2557,$2554,$255B,$255B,$20F5,$20F5,$20F5,$20F5,$20F5,$20F5
  dw $2557,$255E,$255D,$2554,$2568,$2552,$255E,$255C,$2551,$20F5,$20F5,$20F5,$20F5,$20F5
  dw $2553,$2554,$255A,$2564,$20F5,$2562,$2563,$2558,$2552,$255A,$20F5,$20F5,$20F5,$20F5
MenuMapV2_Draw_Long:
MenuFlow_MapDraw:
  SEP #$30
  LDA.w $020B : JSL MenuMap_CellOwned_Long : BCS +
  LDA.b #$00 : STA.w $020B
+
  STA.b $02
  JSL MenuMap_DrawFooter_Long
  RTL

; Map names & MenuMapTravel title in Bank $2D use the menu character table from menu_text.asm
pushtable
  'A' = $2550
  'B' = $2551
  'C' = $2552
  'D' = $2553
  'E' = $2554
  'F' = $2555
  'G' = $2556
  'H' = $2557
  'I' = $2558
  'J' = $2559
  'K' = $255A
  'L' = $255B
  'M' = $255C
  'N' = $255D
  'O' = $255E
  'P' = $255F
  'Q' = $2560
  'R' = $2561
  'S' = $2562
  'T' = $2563
  'U' = $2564
  'V' = $2565
  'W' = $2566
  'X' = $2567
  'Y' = $2568
  'Z' = $2569
  '_' = $20F5
{map_travel_draw_block}
{map_area_name_block}
  incsrc "{ROOT / 'Menu' / 'menu_map_names.asm'}"
pulltable

org $2E8800
{map_move_v2_block}

org $548800
{resolve_name_block}
{draw_area_right_block}
{cell_owned_block}
{map_move_block}
{draw_top_footer_block}
; SpecialOverworldLocationNameIndex & Names referenced by MenuMap_ResolveAreaNamePtr_Near
SpecialOverworldLocationNameIndex:
  fillbyte $00 : fill 64
SpecialOverworldLocationNames:
  dw $20F5, $20F5, $20F5, $20F5, $20F5, $20F5, $20F5, $20F5
  dw $20F5, $20F5, $20F5, $20F5, $20F5, $20F5, $20F5, $20F5

; Test Bank $2B remains untouched (0 bytes added when including trading_quest.asm)
org $2B8000
Bank2B_SentinelStart:
incsrc "{ROOT / 'Items' / 'trading_quest.asm'}"
Bank2B_SentinelEnd:
assert Bank2B_SentinelEnd == Bank2B_SentinelStart, "Items/trading_quest.asm emitted bytes into Bank $2B!"
"""
        asm_path.write_text(asm_src, encoding="utf-8")
        proc = subprocess.run(
            [asar, "--no-title-check", "--symbols=wla", f"--symbols-path={sym_path}", str(asm_path), str(rom_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0:
            raise AssertionError(f"asar failed:\n{proc.stdout}\n{proc.stderr}")
        labels, src_banks = parse_sym(sym_path)
        return rom_path.read_bytes(), labels, src_banks


class TradeCpu:
    def __init__(self, lib, rom: bytes, labels: dict[str, int]) -> None:
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.vram = bytearray(0x10000)
        self.io_regs: dict[int, int] = {}
        self.dma_log: list[tuple[int, int, int]] = []
        self.allow_dma = False
        self.bad_writes: list[tuple[int, int]] = []
        self.read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self.write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self.idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self.read_cb, self.write_cb, self.idle_cb)
        self.cpu = self.p.contents
        self.reset_cpu()

    def reset_cpu(self) -> None:
        c = self.cpu
        for flag in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped",
                     "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
            setattr(c, flag, False)
        c.mf = True
        c.xf = True
        c.dp = 0
        c.sp = 0x01FF
        c.a = 0
        c.x = 0
        c.y = 0
        c.db = 0x00

    def reset_ram(self) -> None:
        self.ram[:] = bytes(len(self.ram))
        self.vram[:] = bytes(len(self.vram))
        self.io_regs.clear()
        self.dma_log.clear()
        self.allow_dma = False
        self.bad_writes.clear()

    def close(self) -> None:
        self.lib.cpu_free(self.p)

    @staticmethod
    def ram_offset(addr: int) -> int | None:
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return addr - 0x7E0000
        # LoROM banks $00-$3F and $80-$BF mirror $7E:0000-$1FFF; banks $40-$6F do NOT!
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def read(self, addr: int) -> int:
        off = self.ram_offset(addr)
        if off is not None:
            return self.ram[off]
        if addr & 0x8000:
            pc = ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def _run_dma0(self) -> None:
        vmadd = self.io_regs.get(0x2116, 0) | (self.io_regs.get(0x2117, 0) << 8)
        dmap = self.io_regs.get(0x4300, 0)
        bbad = self.io_regs.get(0x4301, 0)
        src_lo = self.io_regs.get(0x4302, 0)
        src_hi = self.io_regs.get(0x4303, 0)
        src_bnk = self.io_regs.get(0x4304, 0)
        size = self.io_regs.get(0x4305, 0) | (self.io_regs.get(0x4306, 0) << 8)
        assert self.io_regs.get(0x2115, 0) == 0x80, "Unexpected VMAIN"
        assert dmap == 0x01 and bbad == 0x18, f"Expected word DMA0->VRAM ($1801), got {dmap:#x}/{bbad:#x}"
        src_addr = (src_bnk << 16) | (src_hi << 8) | src_lo
        self.dma_log.append((vmadd, src_addr, size))
        vram_byte = (vmadd * 2) & 0xFFFF
        for i in range(size):
            self.vram[(vram_byte + i) & 0xFFFF] = self.read(src_addr + i)

    def write(self, addr: int, val: int) -> None:
        off = self.ram_offset(addr)
        if off is not None:
            self.ram[off] = val & 0xFF
            return
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if self.allow_dma and (bank & 0x7F) < 0x40 and lo in (
            0x2115, 0x2116, 0x2117, 0x4300, 0x4301, 0x4302, 0x4303, 0x4304, 0x4305, 0x4306, 0x420B
        ):
            self.io_regs[lo] = val & 0xFF
            if lo == 0x420B and (val & 0x01):
                self._run_dma0()
            return
        self.bad_writes.append((addr, val & 0xFF))

    def r8(self, addr: int) -> int:
        return self.read(addr)

    def w8(self, addr: int, val: int) -> None:
        self.write(addr, val)

    def r16(self, addr: int) -> int:
        return self.read(addr) | (self.read(addr + 1) << 8)

    def w16(self, addr: int, val: int) -> None:
        self.write(addr, val & 0xFF)
        self.write(addr + 1, (val >> 8) & 0xFF)

    def call(
        self,
        name: str,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int = 0x66,
        long_call: bool = True,
        m8: bool = True,
        x8: bool = True,
        limit: int = 50000,
    ) -> tuple[int, bool, bool]:
        entry = self.labels[name]
        c = self.cpu
        c.k = entry >> 16
        c.pc = entry & 0xFFFF
        c.db = db
        c.mf = m8
        c.xf = x8
        c.dp = 0
        c.a = a & (0xFF if m8 else 0xFFFF)
        c.x = x & (0xFF if x8 else 0xFFFF)
        c.y = y & (0xFF if x8 else 0xFFFF)
        initial_sp = c.sp
        sentinel = (entry & 0xFF0000) | 0x7000
        frame = ([entry >> 16, 0x6F, 0xFF] if long_call else [0x6F, 0xFF])
        for b in frame:
            self.w8(c.sp, b)
            c.sp -= 1
        self.bad_writes.clear()
        for _ in range(limit):
            cur = (c.k << 16) | c.pc
            if cur == sentinel:
                assert c.sp == initial_sp, f"{name}: SP mismatch {c.sp:#x} != {initial_sp:#x}"
                assert not self.bad_writes, f"{name} (db={db:#04x}) non-WRAM writes: {self.bad_writes}"
                return c.a & 0xFF, bool(c.c), bool(c.z)
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"{name}: instruction ceiling reached at ${c.k:02X}:{c.pc:04X}")

    def decode_row(self, row: int, c0: int, c1: int) -> str:
        chars = []
        for col in range(c0, c1 + 1):
            w = self.r16(0x7E1000 + row * 64 + col * 2)
            if 0x2550 <= w <= 0x2569:
                chars.append(chr(ord("A") + (w - 0x2550)))
            elif w == 0x256A:
                chars.append(".")
            elif w == 0x256B:
                chars.append(":")
            elif 0x2570 <= w <= 0x2579:
                chars.append(chr(ord("0") + (w - 0x2570)))
            elif w in (PANEL_BLANK, SPACE_TILE):
                chars.append(" ")
            else:
                chars.append(f"[{w:04X}]")
        return "".join(chars)


def compute_alttp_sram_checksum(sram_5pages: bytes) -> int:
    """Vanilla SaveGameFile ($00899C) checksum: $5A5A - sum(16-bit words $7EF000..$7EF4FD)."""
    assert len(sram_5pages) == 0x500
    total = 0
    for off in range(0, 0x4FE, 2):
        total = (total + (sram_5pages[off] | (sram_5pages[off + 1] << 8))) & 0xFFFF
    return (0x5A5A - total) & 0xFFFF


class TradingQuestTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = get_lakesnes_lib()
        if cls.lib is None or find_asar() is None:
            raise unittest.SkipTest("LakeSnes or asar unavailable")
        cls.rom, cls.labels, cls.src_banks = assemble_trading_fixture()

    def setUp(self) -> None:
        self.cpu = TradeCpu(self.lib, self.rom, self.labels)
        self.addCleanup(self.cpu.close)

    def test_sram_allocation_bank66_and_source_contracts(self) -> None:
        sram_txt = (ROOT / "Core" / "sram.asm").read_text(encoding="utf-8")
        tq_txt = (ROOT / "Items" / "trading_quest.asm").read_text(encoding="utf-8")
        all_items_txt = (ROOT / "Items" / "all_items.asm").read_text(encoding="utf-8")
        map_travel_txt = (ROOT / "Menu" / "menu_map_travel.asm").read_text(encoding="utf-8")

        # 1. SRAM $7EF43D allocation immediately after KorokCoveQuestFlags = $7EF43C
        self.assertIn("KorokCoveQuestFlags       = $7EF43C", sram_txt)
        self.assertIn("TradingQuestStep          = $7EF43D", sram_txt)
        self.assertIn("FreeBlock_Dreams   = $7EF43E  ; 97 bytes [F43E,F49F)", sram_txt)
        self.assertIn("| $7EF43E  | $7EF49E  | 97    | Dreams prefix", sram_txt)
        self.assertIn("!TradeStep_Max            = $0A", sram_txt)
        self.assertIn("!TradeStep_Complete       = $0A", sram_txt)
        for step, const_name, _, _ in EXPECTED_STEPS:
            self.assertRegex(
                sram_txt,
                re.compile(rf"^{re.escape(const_name)}\s*=\s*\${step:02X}\b", re.MULTILINE),
            )
        # Verify strictly inside checksummed 5-page SRAM block ($7EF000-$7EF4FD)
        self.assertTrue(0x7EF000 <= SRAM_TRADING_STEP < 0x7EF4FE)

        # 2. Bank $66 placement, @manifest-org-bank=$66, and zero PHK/PLB or .w WRAM bugs
        self.assertIn("pushpc", tq_txt)
        self.assertIn("org $668000 ; @manifest-org-bank=$66", tq_txt)
        self.assertIn("assert pc() <= $670000", tq_txt)
        self.assertIn("pullpc", tq_txt)
        code_lines = [line.split(";", 1)[0] for line in tq_txt.splitlines()]
        code_only = "\n".join(code_lines)
        self.assertNotIn("PHK", code_only)
        self.assertNotIn("PLB", code_only)
        self.assertNotRegex(code_only, r"\.(?:w|W)\s+\$(?:7E|7F|1[0-7]|F4)")
        self.assertIn('incsrc "Items/trading_quest.asm"', all_items_txt)
        self.assertIn("JSL TradingQuest_DrawMenuSlot_Long", map_travel_txt)
        self.assertIn("if !DISABLE_ITEMS == 0", map_travel_txt)

        # 3. Symbol & addr-to-line proof: every TradingQuest symbol & emission lives strictly in Bank $66
        tq_banks = None
        for src, banks in self.src_banks.items():
            if src.endswith("Items/trading_quest.asm"):
                tq_banks = banks
        self.assertEqual(tq_banks, [0x66], f"Expected strictly Bank $66 emissions, got {tq_banks}")
        for sym in (
            "TradingQuest_GetStep_Long",
            "TradingQuest_IsActive_Long",
            "TradingQuest_Start_Long",
            "TradingQuest_CanTrade_Long",
            "TradingQuest_Advance_Long",
            "TradingQuest_TryTrade_Long",
            "TradingQuest_CheckNpcStage_Long",
            "TradingQuest_GetIconTiles_Long",
            "TradingQuest_DrawMenuSlot_Long",
            "TradingQuest_DrawFooter_Long",
            "TradingQuest_NmiMenuChr_Long",
            "TradingQuest_DynIconChr",
        ):
            self.assertIn(sym, self.labels)
            self.assertEqual(self.labels[sym] >> 16, 0x66, f"{sym} not in Bank $66")

        # Bank $00 NMI hook lives cleanly in Menu/menu_hud.asm (5 bytes at $00:8CDE)
        hud_txt = (ROOT / "Menu" / "menu_hud.asm").read_text(encoding="utf-8")
        self.assertIn("org $008CDE", hud_txt)
        self.assertIn("JSL TradingQuest_NmiMenuChr_Long : NOP", hud_txt)

        # End label <= $670000
        self.assertLessEqual(self.labels["TradingQuest_BankEnd"], 0x670000)

    def test_old_save_zero_state_and_clamping_contracts(self) -> None:
        # Old Beta 1 save: $7EF43D == $00 ("not started")
        self.cpu.reset_ram()
        self.assertEqual(self.cpu.r8(SRAM_TRADING_STEP), 0x00)
        a, c, z = self.cpu.call("TradingQuest_GetStep_Long", db=0x66)
        self.assertEqual((a, c, z), (0x00, False, True))

        # CanTrade & TryTrade must refuse every step (including 0, 1..9, $0A, $FF) when step == 0
        for req in (0x00, 0x01, 0x05, 0x09, 0x0A, 0x0B, 0xFF):
            a, c, z = self.cpu.call("TradingQuest_CanTrade_Long", a=req, db=0x66)
            self.assertEqual((a, c, z), (0x00, False, True), f"CanTrade({req:#x}) on step 0")
            a, c, _ = self.cpu.call("TradingQuest_TryTrade_Long", a=req, db=0x66)
            self.assertEqual((a, c), (0x00, False), f"TryTrade({req:#x}) on step 0")
            self.assertEqual(self.cpu.r8(SRAM_TRADING_STEP), 0x00)

        for req in range(1, TRADE_STEP_MAX):
            a, c, z = self.cpu.call("TradingQuest_CheckNpcStage_Long", a=req, db=0x66)
            self.assertEqual((a, c, z), (0x00, False, True))

        # Corrupted / out-of-range SRAM values ($0B, $7F, $80, $FF) clamp to $00
        for garbage in (0x0B, 0x10, 0x7F, 0x80, 0xFE, 0xFF):
            self.cpu.w8(SRAM_TRADING_STEP, garbage)
            a, c, z = self.cpu.call("TradingQuest_GetStep_Long", db=0x66)
            self.assertEqual((a, c, z), (0x00, False, True), f"garbage {garbage:#x} clamp failed")
            # GetStep is read-only
            self.assertEqual(self.cpu.r8(SRAM_TRADING_STEP), garbage)

            # CanTrade & CheckNpcStage refuse garbage cleanly
            for req in range(0, 12):
                a, c, z = self.cpu.call("TradingQuest_CanTrade_Long", a=req, db=0x66)
                self.assertEqual((a, c, z), (0x00, False, True))
                a, c, _ = self.cpu.call("TradingQuest_CheckNpcStage_Long", a=req, db=0x66)
                self.assertEqual((a, c), (0x00, False))

            # Advance_Long sanitizes out-of-range garbage to $00 without advancing to step 1 or $0A
            a, c, _ = self.cpu.call("TradingQuest_Advance_Long", db=0x66)
            self.assertEqual((a, c), (0x00, False))
            self.assertEqual(self.cpu.r8(SRAM_TRADING_STEP), 0x00)

    def test_full_step_chain_transitions_and_saturation(self) -> None:
        self.cpu.reset_ram()

        # Start_Long: $00 -> $01
        a, c, _ = self.cpu.call("TradingQuest_Start_Long", x=0x42, y=0x99, db=0x66)
        self.assertEqual((a, c), (0x01, True))
        self.assertEqual(self.cpu.r8(SRAM_TRADING_STEP), 0x01)
        self.assertEqual((self.cpu.cpu.x & 0xFF, self.cpu.cpu.y & 0xFF), (0x42, 0x99))

        # Start_Long is idempotent once started
        a, c, _ = self.cpu.call("TradingQuest_Start_Long", db=0x66)
        self.assertEqual((a, c), (0x01, False))
        self.assertEqual(self.cpu.r8(SRAM_TRADING_STEP), 0x01)

        # Advance 1 -> 2 -> ... -> 10 ($0A) via TryTrade_Long
        for step in range(1, TRADE_STEP_MAX):
            # Verify CanTrade & CheckNpcStage for every possible NPC req
            for npc_req in range(0, TRADE_STEP_MAX + 2):
                ca, cc, cz = self.cpu.call("TradingQuest_CanTrade_Long", a=npc_req, x=0x11, y=0x22, db=0x66)
                self.assertEqual((self.cpu.cpu.x & 0xFF, self.cpu.cpu.y & 0xFF), (0x11, 0x22))
                if npc_req == step:
                    self.assertEqual((ca, cc, cz), (0x01, True, False))
                else:
                    self.assertEqual((ca, cc, cz), (0x00, False, True))

                sa, sc, _ = self.cpu.call("TradingQuest_CheckNpcStage_Long", a=npc_req, db=0x66)
                if not (1 <= npc_req < TRADE_STEP_MAX) or step < npc_req:
                    self.assertEqual((sa, sc), (0x00, False))
                elif step == npc_req:
                    self.assertEqual((sa, sc), (0x01, True))
                else:
                    self.assertEqual((sa, sc), (0x02, False))

            # Mismatched TryTrade must NOT advance
            wrong_req = 1 if step != 1 else 2
            a, c, _ = self.cpu.call("TradingQuest_TryTrade_Long", a=wrong_req, db=0x66)
            self.assertEqual((a, c), (step, False))
            self.assertEqual(self.cpu.r8(SRAM_TRADING_STEP), step)

            # Exact TryTrade advances step -> step + 1
            a, c, _ = self.cpu.call("TradingQuest_TryTrade_Long", a=step, db=0x66)
            self.assertEqual((a, c), (step + 1, True))
            self.assertEqual(self.cpu.r8(SRAM_TRADING_STEP), step + 1)

        # At Step $0A (Complete): CanTrade($0A), TryTrade($0A), Advance_Long all saturate safely
        a, c, _ = self.cpu.call("TradingQuest_GetStep_Long", db=0x66)
        self.assertEqual((a, c), (TRADE_STEP_MAX, False))
        a, c, _ = self.cpu.call("TradingQuest_CanTrade_Long", a=TRADE_STEP_MAX, db=0x66)
        self.assertEqual((a, c), (0x00, False))
        a, c, _ = self.cpu.call("TradingQuest_Advance_Long", db=0x66)
        self.assertEqual((a, c), (TRADE_STEP_MAX, False))
        self.assertEqual(self.cpu.r8(SRAM_TRADING_STEP), TRADE_STEP_MAX)
        a, c, _ = self.cpu.call("TradingQuest_TryTrade_Long", a=TRADE_STEP_MAX, db=0x66)
        self.assertEqual((a, c), (TRADE_STEP_MAX, False))
        self.assertEqual(self.cpu.r8(SRAM_TRADING_STEP), TRADE_STEP_MAX)

        # Advance_Long direct linear walk 0 -> 1 -> ... -> $0A -> $0A
        self.cpu.reset_ram()
        for expected_next in range(1, TRADE_STEP_MAX + 1):
            a, c, _ = self.cpu.call("TradingQuest_Advance_Long", db=0x2D)
            self.assertEqual((a, c), (expected_next, True))
            self.assertEqual(self.cpu.r8(SRAM_TRADING_STEP), expected_next)
        a, c, _ = self.cpu.call("TradingQuest_Advance_Long", db=0x2D)
        self.assertEqual((a, c), (TRADE_STEP_MAX, False))

    def test_icon_lookup_yoshi_doll_and_all_steps(self) -> None:
        self.cpu.reset_ram()
        for step, _, _, expected_words in EXPECTED_STEPS:
            a, c, _ = self.cpu.call("TradingQuest_GetIconTiles_Long", a=step, x=0x5A, y=0x3C, db=0x66)
            self.assertEqual((self.cpu.cpu.x & 0xFF, self.cpu.cpu.y & 0xFF), (0x5A, 0x3C))
            got = (
                self.cpu.r16(0x7E0000),
                self.cpu.r16(0x7E0002),
                self.cpu.r16(0x7E0004),
                self.cpu.r16(0x7E0006),
            )
            self.assertEqual(got, expected_words, f"Icon mismatch for step {step}")
            if step == 0:
                self.assertEqual((a, c), (0x00, False))
            else:
                self.assertEqual((a, c), (step, True))
                # Every tile ID must fit HUD sheets $6A/$6B/$69 ($000..$17F) with BG3 priority bit ($2000)
                for w in got:
                    self.assertTrue(w & 0x2000, f"Missing BG3 priority on {w:#06x}")
                    self.assertLess(w & 0x03FF, 0x180, f"Tile {w:#06x} outside HUD sheets")
                tile_ids = [w & 0x03FF for w in got]
                self.assertEqual(tile_ids, [0x104, 0x105, 0x114, 0x115])
                self.assertTrue(set(tile_ids).isdisjoint({0x149, 0x14A, 0x14B, 0x14C, 0x14D, 0x14E}))

        # Verify Step 1 Yoshi Doll uses Pal 7 green ($3D04/$3D05/$3D14/$3D15)
        self.cpu.call("TradingQuest_GetIconTiles_Long", a=1, db=0x66)
        self.assertEqual(
            [self.cpu.r16(0x7E0000 + i * 2) for i in range(4)],
            [0x3D04, 0x3D05, 0x3D14, 0x3D15],
        )

        # Verify every active step $01..$0A has a distinct, non-empty 64-byte CHR payload
        chr_base = self.labels["TradingQuest_DynIconChr"]
        chr_pc = ((chr_base >> 16) & 0x7F) * 0x8000 + (chr_base & 0x7FFF)
        seen_chr = set()
        for step in range(1, TRADE_STEP_MAX + 1):
            payload = self.rom[chr_pc + (step - 1) * 64 : chr_pc + step * 64]
            self.assertEqual(len(payload), 64)
            self.assertTrue(any(payload), f"Step {step} dynamic CHR payload is empty")
            self.assertNotIn(payload, seen_chr, f"Duplicate dynamic CHR payload at step {step}")
            seen_chr.add(payload)

        # Out-of-range step lookups clamp to Step 0 blank ($20F5)
        for bad_step in (0x0B, 0x15, 0x80, 0xFF):
            a, c, _ = self.cpu.call("TradingQuest_GetIconTiles_Long", a=bad_step, db=0x66)
            self.assertEqual((a, c), (0x00, False))
            got = tuple(self.cpu.r16(0x7E0000 + i * 2) for i in range(4))
            self.assertEqual(got, (0x20F5, 0x20F5, 0x20F5, 0x20F5))

    def test_dynamic_chr_nmi_dma_and_cache_coherency(self) -> None:
        self.cpu.reset_ram()
        self.cpu.allow_dma = True
        chr_base = self.labels["TradingQuest_DynIconChr"]
        chr_pc = ((chr_base >> 16) & 0x7F) * 0x8000 + (chr_base & 0x7FFF)

        # Seed $7E0710 = 1 (set before NMI_UploadMenuTilemap runs)
        # 1. Outside menu ($10 != $0E): clears $0710, invalidates cache to $FF, performs zero DMAs
        self.cpu.w8(0x7E0710, 0x01)
        self.cpu.w8(0x7E0010, 0x09)
        self.cpu.w8(SRAM_TRADING_STEP, 0x03)
        self.cpu.call("TradingQuest_NmiMenuChr_Long", db=0x00, m8=False, x8=True, y=0x1234)
        self.assertEqual(self.cpu.r8(0x7E0710), 0x00)
        self.assertEqual(self.cpu.r8(WRAM_TRADE_CHR_CACHE), 0xFF)
        self.assertEqual(self.cpu.dma_log, [])

        # 2. Inside menu ($10 == $0E), Step $00: zero DMAs, caches $00
        self.cpu.w8(0x7E0010, 0x0E)
        self.cpu.w8(SRAM_TRADING_STEP, 0x00)
        self.cpu.call("TradingQuest_NmiMenuChr_Long", db=0x00, m8=False, x8=True)
        self.assertEqual(self.cpu.r8(WRAM_TRADE_CHR_CACHE), 0x00)
        self.assertEqual(self.cpu.dma_log, [])

        # 3. Steps $01..$0A inside menu: DMA0 streams 32B to $7820 ($104-$105) + 32B to $78A0 ($114-$115)
        for step in range(1, TRADE_STEP_MAX + 1):
            self.cpu.dma_log.clear()
            self.cpu.w8(SRAM_TRADING_STEP, step)
            self.cpu.call("TradingQuest_NmiMenuChr_Long", db=0x00, m8=False, x8=True)
            self.assertEqual(len(self.cpu.dma_log), 2)
            self.assertEqual((self.cpu.dma_log[0][0], self.cpu.dma_log[0][2]), (0x7820, 32))
            self.assertEqual((self.cpu.dma_log[1][0], self.cpu.dma_log[1][2]), (0x78A0, 32))
            self.assertEqual(self.cpu.r8(WRAM_TRADE_CHR_CACHE), step)

            expected_payload = self.rom[chr_pc + (step - 1) * 64 : chr_pc + step * 64]
            got_payload = (
                bytes(self.cpu.vram[0x7820 * 2 : 0x7820 * 2 + 32])
                + bytes(self.cpu.vram[0x78A0 * 2 : 0x78A0 * 2 + 32])
            )
            self.assertEqual(got_payload, expected_payload, f"VRAM CHR mismatch at step {step}")

            # Cache hit on repeat call -> zero duplicate DMA
            self.cpu.dma_log.clear()
            self.cpu.call("TradingQuest_NmiMenuChr_Long", db=0x00, m8=False, x8=True)
            self.assertEqual(self.cpu.dma_log, [])

        # 4. TradingQuest_Advance_Long invalidates TradingQuestChrCache ($FF)
        self.cpu.w8(SRAM_TRADING_STEP, 0x04)
        self.cpu.w8(WRAM_TRADE_CHR_CACHE, 0x04)
        self.cpu.call("TradingQuest_Advance_Long", db=0x66)
        self.assertEqual(self.cpu.r8(SRAM_TRADING_STEP), 0x05)
        self.assertEqual(self.cpu.r8(WRAM_TRADE_CHR_CACHE), 0xFF)

    def test_dbr_independence_and_sram_save_reload_persistence(self) -> None:
        # Execute under all representative caller DBR banks ($66, $2D, $00) + M/X=16 entry
        for db in (0x66, 0x2D, 0x00):
            self.cpu.reset_ram()
            self.cpu.call("TradingQuest_Start_Long", db=db, m8=False, x8=False)
            self.cpu.call("TradingQuest_TryTrade_Long", a=1, db=db, m8=False, x8=False)
            a, _, _ = self.cpu.call("TradingQuest_GetStep_Long", db=db, m8=False, x8=False)
            self.assertEqual(a, 0x02)

        # Simulate Save -> Power Off -> Reload using 5-page SRAM ($7EF000-$7EF4FF) + vanilla checksum
        self.cpu.reset_ram()
        for target in range(1, 7):  # Advance to Step 6 (Secret Diary)
            self.cpu.call("TradingQuest_Advance_Long", db=0x66)
        self.assertEqual(self.cpu.r8(SRAM_TRADING_STEP), 0x06)

        sram_off = SRAM_TRADING_STEP - 0x7E0000
        five_pages = bytearray(self.cpu.ram[0xF000:0xF500])
        checksum = compute_alttp_sram_checksum(bytes(five_pages))
        five_pages[0x4FE] = checksum & 0xFF
        five_pages[0x4FF] = (checksum >> 8) & 0xFF

        # Full WRAM wipe (simulates cold reboot)
        self.cpu.reset_ram()
        self.assertEqual(self.cpu.r8(SRAM_TRADING_STEP), 0x00)

        # Verify checksum valid and restore saved 5 pages into WRAM
        self.assertEqual(compute_alttp_sram_checksum(bytes(five_pages)),
                         five_pages[0x4FE] | (five_pages[0x4FF] << 8))
        self.cpu.ram[0xF000:0xF500] = five_pages
        self.assertEqual(self.cpu.ram[sram_off], 0x06)

        a, _, _ = self.cpu.call("TradingQuest_GetStep_Long", db=0x66)
        self.assertEqual(a, 0x06)
        self.cpu.call("TradingQuest_DrawMenuSlot_Long", db=0x2D)
        got_icon = (
            self.cpu.r16(0x7E1000 + 21 * 64 + 24 * 2),
            self.cpu.r16(0x7E1000 + 21 * 64 + 25 * 2),
            self.cpu.r16(0x7E1000 + 22 * 64 + 24 * 2),
            self.cpu.r16(0x7E1000 + 22 * 64 + 25 * 2),
        )
        self.assertEqual(got_icon, EXPECTED_STEPS[6][3])
        self.cpu.call("TradingQuest_DrawFooter_Long", db=0x2D)
        self.assertEqual(self.cpu.decode_row(26, 9, 22).strip(), "SECRET DIARY")

    def test_menu_integration_map_spoils_layout_and_hook_safety(self) -> None:
        # Run full MenuMapTravel_Draw + Bank $54/$2E Option M1/V2 navigation for step 0 and steps 1..10
        # 2-line Area Name wraps across rows 10..11 (1-line stays on row 11), keeping row 9 open PANEL_BLANK.
        for area_id, expected_r10, expected_r11 in ((0x23, "WAYWARD", "VILLAGE"), (0x00, "", "RANCH")):
            self.cpu.reset_ram()
            self.cpu.w8(0x7E001B, 0x00)  # outdoors
            self.cpu.w16(0x7E008A, area_id)

            # Seed DP scratch $00-$07 to ensure TradingQuest_DrawMenuSlot_Long preserves them
            for i in range(4):
                self.cpu.w16(0x7E0000 + i * 2, 0xA000 + i)

            # Step 0 (unstarted): cell 10 inactive, (21..22, 24..25) remains pure PANEL_BLANK ($3417)
            self.cpu.w8(SRAM_TRADING_STEP, 0x00)
            a, c, _ = self.cpu.call("TradingQuest_IsActive_Long", db=0x66)
            self.assertEqual((a, c), (0x00, False))
            self.cpu.w8(0x7E020B, 0x0A)  # Clamped back to 0 when step == 0
            self.cpu.call("MenuMapTravel_Draw", db=0x2D, long_call=False, m8=False, x8=False)
            self.assertEqual(self.cpu.r8(0x7E020B), 0x00)
            self.assertEqual(self.cpu.decode_row(6, 10, 21), " MAP SPOILS ")
            self.assertEqual(self.cpu.decode_row(10, 15, 26).strip(), expected_r10)
            self.assertEqual(self.cpu.decode_row(11, 15, 26).strip(), expected_r11)
            # Top margin row 9 stays completely open PANEL_BLANK (no top trade ribbon)
            for c_idx in range(5, 27):
                self.assertEqual(self.cpu.r16(0x7E1000 + 9 * 64 + c_idx * 2), PANEL_BLANK)
            for r, c_idx in ((21, 24), (21, 25), (22, 24), (22, 25)):
                self.assertEqual(self.cpu.r16(0x7E1000 + r * 64 + c_idx * 2), PANEL_BLANK)

            # Hovering Deku Stick (cell 6) on step 0: Right turns page cleanly
            self.cpu.w8(0x7E020B, 0x06)
            self.cpu.w8(0x7E00F4, 0x01)  # D-pad Right
            a, c, _ = self.cpu.call("MenuMap_Move_Long", db=0x2D)
            self.assertEqual((a, c), (0x01, True))

            # Test every active step 1..10 via MenuMapTravel_Draw with cell 10 hovered
            for step, _, expected_label, expected_words in EXPECTED_STEPS[1:]:
                self.cpu.w8(SRAM_TRADING_STEP, step)
                a, c, _ = self.cpu.call("TradingQuest_IsActive_Long", db=0x66)
                self.assertEqual((a, c), (step, True))

                # Step 6 -> Right -> Step 10, Left -> Step 6 (Option M1 bottom row 7th slot)
                self.cpu.w8(0x7E020B, 0x06)
                self.cpu.w8(0x7E00F4, 0x01)  # Right
                a, c, _ = self.cpu.call("MenuMap_Move_Long", db=0x2D)
                self.assertFalse(c)
                self.assertEqual(self.cpu.r8(0x7E020B), 0x0A)

                self.cpu.call("MenuMapTravel_Draw", db=0x2D, long_call=False, m8=False, x8=False)

                # Icon 2x2 at Option M1 Row 21 Col 24: (21,24), (21,25), (22,24), (22,25)
                got_icon = (
                    self.cpu.r16(0x7E1000 + 21 * 64 + 24 * 2),
                    self.cpu.r16(0x7E1000 + 21 * 64 + 25 * 2),
                    self.cpu.r16(0x7E1000 + 22 * 64 + 24 * 2),
                    self.cpu.r16(0x7E1000 + 22 * 64 + 25 * 2),
                )
                self.assertEqual(got_icon, expected_words, f"Menu icon mismatch step {step}")
                self.assertEqual(self.cpu.decode_row(26, 9, 22).strip(), expected_label)
                # Top margin row 9 remains completely open PANEL_BLANK
                for c_idx in range(5, 27):
                    self.assertEqual(self.cpu.r16(0x7E1000 + 9 * 64 + c_idx * 2), PANEL_BLANK)
                self.assertEqual(self.cpu.decode_row(10, 15, 26).strip(), expected_r10)
                self.assertEqual(self.cpu.decode_row(11, 15, 26).strip(), expected_r11)

                # Cell 10 -> Left -> Cell 6
                self.cpu.w8(0x7E00F4, 0x02)  # Left
                a, c, _ = self.cpu.call("MenuMap_Move_Long", db=0x2D)
                self.assertFalse(c)
                self.assertEqual(self.cpu.r8(0x7E020B), 0x06)

            # Calling TradingQuest_DrawMenuSlot_Long directly preserves DP $00-$07 and clears back to $3417 on step 0
            for i in range(4):
                self.cpu.w16(0x7E0000 + i * 2, 0xBEE0 + i)
            self.cpu.w8(SRAM_TRADING_STEP, 0x00)
            self.cpu.call("TradingQuest_DrawMenuSlot_Long", db=0x66)
            for i in range(4):
                self.assertEqual(self.cpu.r16(0x7E0000 + i * 2), 0xBEE0 + i)
            for r, c_idx in ((21, 24), (21, 25), (22, 24), (22, 25)):
                self.assertEqual(self.cpu.r16(0x7E1000 + r * 64 + c_idx * 2), PANEL_BLANK)


if __name__ == "__main__":
    unittest.main()
