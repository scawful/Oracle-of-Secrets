"""Compiled 65816 + static contract test suite for Pause Menu V2 & Full-Screen Journal.

Verifies on real assembled 65816 code (via asar + liblakesnes CPU):
  1. Bank $2B delta = 0 B (zero bytes emitted to Bank $2B by Menu/menu_journal.asm or Items/trading_quest.asm).
  2. Overworld HUD Trade icon slot ($7EC75C/$7EC75E/$7EC79C/$7EC79E) + NMI CHR streamer + hidden-HUD blanking.
  3. Pause Menu Journal Book 2bpp CHR upload ($121/$122/$13B/$13C -> VRAM $7908/$79D8), disjoint from Slingshot & Game Over.
  4. Quest Screen V2 (6 Songs + Journal Book (21,24) + Active Trade (10,12), 4-way navigation, A->Journal/Trade, footers).
  5. Map & Spoils V2 (12 cells, 3-row 2D navigation outdoors & indoors, Journal (13,21), Trade (21,24)).
  6. Full-Screen 32x28 BG3 Journal Submenu (Tab 0 STORY, Tab 1 QUESTS w/ all 5 SRAM eval modes, Tab 2 TRADE w/ 2x2 card &
     spoiler-free chain, scrolling/wrapping, UP/DN badges, L/R/Left/Right tab cycling, and $EA=$0000/$FF12 contracts).
"""
from __future__ import annotations

import ctypes as C
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRAM_TRADING_STEP = 0x7EF43D

PANEL_BLANK = 0x3417
HUD_BLANK = 0x207F


def load_lakesnes():
    from Tests.test_trading_quest import get_lakesnes_lib
    lib = get_lakesnes_lib()
    if lib is None:
        raise unittest.SkipTest("lakesnes source tree not found")
    return lib


def extract_block(text: str, label: str) -> str:
    m = re.search(rf"^{re.escape(label)}:\s*\n\{{.*?^\}}", text, re.S | re.M)
    if not m:
        raise AssertionError(f"Block {label} not found")
    return m.group(0)


def parse_sym(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    section = ""
    for raw in sym_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            continue
        if section == "labels":
            m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line)
            if m:
                labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


def decode_tile(w: int) -> str:
    t = w & 0x03FF
    if 0x150 <= t <= 0x169:
        return chr(ord("A") + (t - 0x150))
    if 0x170 <= t <= 0x179:
        return chr(ord("0") + (t - 0x170))
    if t == 0x16A:
        return "."
    if t == 0x16B:
        return ":"
    if t == 0x111:
        return "!"
    if t == 0x03F:
        return "-"
    if t in (0x017, 0x0F5, 0x07F):
        return " "
    if t == 0x17B:
        return "#"
    if t == 0x019:
        return ">" if (w & 0x4000) else "<"
    return "?"


def assemble_journal_fixture() -> tuple[bytes, dict[str, int]]:
    asar = shutil.which("asar")
    assert asar is not None, "asar binary required"

    v5_ext = (ROOT / "Menu" / "menu_v5_ext.asm").read_text(encoding="utf-8")
    ocarina = (ROOT / "Items" / "ocarina.asm").read_text(encoding="utf-8")

    c4_frame = extract_block(v5_ext, "Menu_C4_DrawFrame_Near")
    c4_active = extract_block(v5_ext, "Menu_C4_DrawActiveL_Near")
    c4_box = extract_block(v5_ext, "Menu_C4_DrawEquipBox_Long")
    c4_cur = extract_block(v5_ext, "Menu_C4_DrawEquipCursor_Long")
    cell_owned = extract_block(v5_ext, "MenuMap_CellOwned_Long")
    top_footer = extract_block(v5_ext, "MenuMap_DrawTopFooter_Long")
    song_learned = extract_block(ocarina, "Ocarina_SongLearned_Long")

    song_tables = """Menu_SongOrder:
  db 6,1,2,3,4,5
Menu_SongSlot:
  db 1,2,3,4,5,0
Menu_SongNames:
  fillbyte $F5 : fill 192"""

    with tempfile.TemporaryDirectory(prefix="oos-journal-asm-") as tmp:
        td = Path(tmp)
        rom_path = td / "fixture.sfc"
        asm_path = td / "fixture.asm"
        sym_path = td / "fixture.sym"
        rom_path.write_bytes(bytes(0x400000))

        asm_src = f"""lorom
!DISABLE_ITEMS = 0
!SPECIAL_OVERWORLD_NATIVE = 0
!MENU_STATE_JOURNAL = $0E
!C4_Corner  = $012F
!C4_Horiz   = $014A
!C4_Vert    = $014B
!C4_ActiveL = $352B
function menu_offset(y,x) = (y*64)+(x*2)

incsrc "{ROOT / 'Core' / 'sram.asm'}"

!TRADING_QUEST_CHR_CACHE_DEFINED = 1
TradingQuestChrCache = $7EC87C
HudTradeChrCache     = $7EC87D
JournalIconChrCache  = $7EC87E
HudBufferDirty       = $7EC870
Journal_Tab          = $7EC9E1
Journal_Cursor       = $7EC9E2
Journal_Scroll       = $7EC9E3
DebugMenu_Active     = $7EC9E4
MAGICRINGS           = $7EF3A2
MenuFlow_LastPage    = $7EC9DC
MenuFlow_CrossRow    = $7EC9D8
MenuFlow_CrossDir    = $7EC9D9
MenuFlow_MapCursor   = $7EC9DA
MenuFlow_EquipCursor = $7EC9DB
MenuMapTravel_Pending = $7EC9D1
MenuScrollLevelH     = $1E71
MenuItemValueSpoof   = $7E0740
CurrentSong          = $030F
ItemBindingMenuY     = $7EC9D2

org $2B8000
Bank2B_Start:
MenuFlow_SongCell:
  SEP #$30
  LDA.b #$00
  RTL
MenuFlow_EquipOrd:
  db 0, 1, 2, 3
MenuFlow_MapGfx:
  dw $8000,$8000,$8000,$8000,$8000,$8000,$8000
{song_learned}
Bank2B_FixtureCodeEnd:

org $2D8000
Menu_DrawMusicNotes_positions:
  dw menu_offset(17,2),menu_offset(17,5),menu_offset(17,8)
  dw menu_offset(17,11),menu_offset(17,14),menu_offset(17,17)
{song_tables}
Menu_CustomGridItems:
  fillbyte $00 : fill 24
Menu_Equipment_Rows:
  fillbyte $00 : fill 29
Menu_Equipment_CountLow:
  db $8B,$8D,$8F,$91,$93,$95
Menu_Equipment_SupplyNames:
  fillbyte $20 : fill 168
Menu_Quest_Init_Long:
  JML QuestMenu_Init_Long
Menu_Quest_Draw_Long:
  RTL
Menu_Equipment_Init_Long:
  RTL
Menu_Equipment_Draw_Long:
  RTL
MenuMapTravel_Draw_Long:
  RTL
UpdateFluteSong_Long:
  RTL
DrawMenuItem_Long:
  RTL
Menu_Equipment_Cursor_Long:
  RTL
Menu_Quest_Number3_Long:
  SEP #$30 : RTL
Menu_OracleTreasureOwned_Long:
  SEP #$30 : STZ.b $02 : STZ.b $03 : RTL
MenuMap_DrawMiniMap_Long:
  SEP #$30 : RTL
DebugMenu_Open_Long:
  SEP #$30 : SEC : RTL
DebugMenu_Handler_Long:
  SEP #$30 : RTL

org $548800
{c4_frame}
{c4_active}
{c4_box}
{c4_cur}
{cell_owned}
{top_footer}

; Ensure neither Items/trading_quest.asm nor Menu/menu_journal.asm emits into Bank $2B!
org Bank2B_FixtureCodeEnd
Bank2B_GuardStart:
incsrc "{ROOT / 'Items' / 'trading_quest.asm'}"
Bank2B_GuardMid:
assert Bank2B_GuardMid == Bank2B_GuardStart, "trading_quest.asm wrote to Bank $2B!"

org $2E8400
incsrc "{ROOT / 'Menu' / 'menu_journal.asm'}"
assert pc() <= $2EB800, "Menu/menu_journal.asm exceeded Bank $2E headroom ($2EB800)"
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
        return rom_path.read_bytes(), parse_sym(sym_path)


class JournalCpu:
    def __init__(self, lib, rom: bytes, labels: dict[str, int]) -> None:
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.vram = bytearray(0x10000)
        self.io_regs: dict[int, int] = {}
        self.dma_log: list[tuple[int, int, int]] = []
        self.allow_dma = False
        self.read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self.write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self.idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self.read_cb, self.write_cb, self.idle_cb)
        self.cpu = self.p.contents
        self.reset_cpu()

    def reset_cpu(self) -> None:
        c = self.cpu
        for f in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped",
                  "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
            setattr(c, f, False)
        c.mf = True
        c.xf = True
        c.dp = 0
        c.sp = 0x01FF
        c.a = c.x = c.y = 0
        c.db = 0x2D

    def reset_ram(self) -> None:
        self.ram[:] = bytes(len(self.ram))
        self.vram[:] = bytes(len(self.vram))
        self.io_regs.clear()
        self.dma_log.clear()
        self.allow_dma = False

    def close(self) -> None:
        self.lib.cpu_free(self.p)

    @staticmethod
    def ram_offset(addr: int) -> int | None:
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return addr - 0x7E0000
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
        src = (
            (self.io_regs.get(0x4304, 0) << 16)
            | (self.io_regs.get(0x4303, 0) << 8)
            | self.io_regs.get(0x4302, 0)
        )
        size = self.io_regs.get(0x4305, 0) | (self.io_regs.get(0x4306, 0) << 8)
        self.dma_log.append((vmadd, src, size))
        vram_byte = (vmadd * 2) & 0xFFFF
        for i in range(size):
            self.vram[(vram_byte + i) & 0xFFFF] = self.read(src + i)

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
        db: int = 0x2D,
        m8: bool = True,
        x8: bool = True,
        max_steps: int = 40000,
    ) -> tuple[int, bool]:
        addr = self.labels[name]
        c = self.cpu
        self.reset_cpu()
        c.a, c.x, c.y, c.db = a, x, y, db
        c.mf, c.xf = m8, x8
        c.k = (addr >> 16) & 0xFF
        c.pc = addr & 0xFFFF
        # Push RTL sentinel $00:0000 (RTL increments PC by 1 -> $00:0001)
        c.sp = 0x01FC
        self.ram[0x01FF] = 0x00
        self.ram[0x01FE] = 0x00
        self.ram[0x01FD] = 0x00
        for _ in range(max_steps):
            self.lib.cpu_runOpcode(self.p)
            if c.k == 0x00 and c.pc == 0x0001:
                return (c.a & 0xFF if c.mf else c.a), bool(c.c)
        raise AssertionError(f"{name} did not RTL within {max_steps} steps (stuck at ${c.k:02X}:{c.pc:04X})")

    def decode_row(self, row: int, col_start: int = 0, col_end: int = 31) -> str:
        return "".join(
            decode_tile(self.r16(0x7E1000 + row * 64 + col * 2))
            for col in range(col_start, col_end + 1)
        )


class MenuJournalSubmenuTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = load_lakesnes()
        cls.rom, cls.labels = assemble_journal_fixture()
        cls.cpu = JournalCpu(cls.lib, cls.rom, cls.labels)

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "cpu"):
            cls.cpu.close()

    def setUp(self) -> None:
        self.cpu.reset_ram()

    def test_static_menu_contracts_and_zero_dungeon_map_hijack(self) -> None:
        menu_asm = (ROOT / "Menu" / "menu.asm").read_text(encoding="utf-8")
        page3_asm = (ROOT / "Menu" / "menu_page3.asm").read_text(encoding="utf-8")
        # Journal always unlocked (SEC : RTS)
        self.assertRegex(menu_asm, r"Menu_CheckJournalUnlocked:\s*\{\s*SEC\s*:\s*RTS\s*\}")
        # Menu_Journal restores $EA = $FF12 on B and Start exit
        jblock = extract_block(menu_asm, "Menu_Journal")
        self.assertIn("LDA.w #$FF12 : STA.b $EA", jblock)
        self.assertIn("JSL Journal_Handler", jblock)
        # Menu_Page3_JournalReturn handles Quest ($00), Equipment ($20 fallthrough), and Map & Spoils ($40)
        rblock = extract_block(page3_asm, "Menu_Page3_JournalReturn")
        self.assertIn("BEQ .quest", rblock)
        self.assertIn("CMP.b #$40 : BEQ .map", rblock)
        self.assertIn("JMP Menu_Page3_Draw", rblock)
        # Zero Dungeon Map hooks or forced-blank $2100 touched by menu_journal.asm code
        journal_asm = (ROOT / "Menu" / "menu_journal.asm").read_text(encoding="utf-8")
        journal_code = "\n".join(line.split(";", 1)[0] for line in journal_asm.splitlines())
        self.assertNotIn("$0AE", journal_code)
        self.assertNotIn("2100", journal_code)

    def test_hud_trade_slot_update_and_nmi_chr_caching(self) -> None:
        self.cpu.allow_dma = True
        self.cpu.w8(0x7E0010, 0x09)  # Overworld gameplay
        self.cpu.w8(0x7EC73A, 0x00)  # HUD visible

        # Step 0: transparent blank at $7EC75C/$7EC75E/$7EC79C/$7EC79E, 0 NMI DMAs
        self.cpu.w8(SRAM_TRADING_STEP, 0)
        self.cpu.call("TradingQuest_UpdateHudSlot_Long", db=0x2E)
        for addr in (0x7EC75C, 0x7EC75E, 0x7EC79C, 0x7EC79E):
            self.assertEqual(self.cpu.r16(addr), HUD_BLANK)
        self.cpu.call("TradingQuest_NmiHudChr_Long", db=0x00)
        self.assertEqual(self.cpu.dma_log, [])

        # Step 3 (Pocket Watch): Pal 5 gold in gameplay HUD ($3504/$3505/$3514/$3515)
        self.cpu.w8(SRAM_TRADING_STEP, 3)
        self.cpu.call("TradingQuest_UpdateHudSlot_Long", db=0x2E)
        got = [self.cpu.r16(a) for a in (0x7EC75C, 0x7EC75E, 0x7EC79C, 0x7EC79E)]
        self.assertEqual(got, [0x3504, 0x3505, 0x3514, 0x3515])
        self.assertEqual(self.cpu.r8(0x7EC870), 1)  # HudBufferDirty set
        self.assertEqual(self.cpu.r8(0x7E0016), 1)  # $16 HUD upload triggered

        # Steady frame: clears flags and verifies UpdateHudSlot does NOT re-dirty
        self.cpu.w8(0x7EC870, 0)
        self.cpu.w8(0x7E0016, 0)
        self.cpu.call("TradingQuest_UpdateHudSlot_Long", db=0x2E)
        self.assertEqual(self.cpu.r8(0x7EC870), 0)
        self.assertEqual(self.cpu.r8(0x7E0016), 0)

        # NMI CHR streamer uploads 64B ($7820+$78A0) once, then 0 DMAs on steady frame
        self.cpu.call("TradingQuest_NmiHudChr_Long", db=0x00)
        self.assertEqual(len(self.cpu.dma_log), 2)
        self.assertEqual([(vm, sz) for vm, _, sz in self.cpu.dma_log], [(0x7820, 32), (0x78A0, 32)])
        self.cpu.dma_log.clear()
        self.cpu.call("TradingQuest_NmiHudChr_Long", db=0x00)
        self.assertEqual(self.cpu.dma_log, [])

        # Hidden HUD ($7EC73A == $7F) blanks Trade slot even while step == 3
        self.cpu.w8(0x7EC73A, 0x7F)
        self.cpu.call("TradingQuest_UpdateHudSlot_Long", db=0x2E)
        for addr in (0x7EC75C, 0x7EC75E, 0x7EC79C, 0x7EC79E):
            self.assertEqual(self.cpu.r16(addr), HUD_BLANK)

    def test_journal_book_chr_upload_disjoint_and_cached(self) -> None:
        self.cpu.allow_dma = True
        self.cpu.w8(0x7E0010, 0x0E)  # Pause Menu
        self.cpu.w8(0x7E0116, 0x22)  # Active menu BG3 sheet state
        self.cpu.w8(SRAM_TRADING_STEP, 0)  # No trade item -> only Journal Book uploads

        self.cpu.call("TradingQuest_NmiMenuChr_Long", db=0x00, m8=False, x8=True)
        self.assertEqual(
            [(vm, sz) for vm, _, sz in self.cpu.dma_log],
            [(0x7908, 32), (0x79D8, 32), (0x7888, 16)],
        )
        self.assertEqual(self.cpu.r8(0x7EC87E), 1)
        # Verify VRAM bytes uploaded at $7908 ($121-$122), $79D8 ($13B-$13C), and $7888 ($111 '!') are non-zero
        self.assertGreater(sum(self.cpu.vram[0x7908 * 2 : 0x7908 * 2 + 32]), 0)
        self.assertGreater(sum(self.cpu.vram[0x79D8 * 2 : 0x79D8 * 2 + 32]), 0)
        self.assertEqual(
            bytes(self.cpu.vram[0x7888 * 2 : 0x7888 * 2 + 16]),
            bytes([0xCF, 0xFF, 0xCF, 0xFF, 0xCF, 0xFF, 0xCF, 0xFF, 0xFF, 0xFF, 0xCF, 0xFF, 0xCF, 0xFF, 0xFF, 0xFF]),
        )
        # Disjoint check: Slingshot ($125-$128 = VRAM word $7928..$7947) and HUD divider ($14F = $7A78) untouched!
        self.assertEqual(sum(self.cpu.vram[0x7928 * 2 : 0x7948 * 2]), 0)
        self.assertEqual(sum(self.cpu.vram[0x7A78 * 2 : 0x7A80 * 2]), 0)

        # Steady frame inside Pause Menu: 0 DMAs!
        self.cpu.dma_log.clear()
        self.cpu.call("TradingQuest_NmiMenuChr_Long", db=0x00, m8=False, x8=True)
        self.assertEqual(self.cpu.dma_log, [])

        # Leaving Pause Menu invalidates JournalIconChrCache back to 0
        self.cpu.w8(0x7E0010, 0x09)
        self.cpu.call("TradingQuest_NmiMenuChr_Long", db=0x00, m8=False, x8=True)
        self.assertEqual(self.cpu.r8(0x7EC87E), 0)

    def test_quest_screen_v2_navigation_icons_and_journal_launch(self) -> None:
        # Learn Songs 1..3 ($7EF34C = 4 -> songs 1,2,3 learned) + Trade step 3 (Pocket Watch)
        self.cpu.w8(0x7EF34C, 4)
        self.cpu.w8(SRAM_TRADING_STEP, 3)
        self.cpu.w8(0x7E0200, 0x06)  # Stats screen
        self.cpu.w8(0x7E1E71, 0x00)  # Quest page (MenuScrollLevelH)
        self.cpu.w8(0x7E020B, 0x06)  # Cursor on Journal Book (cell 6)

        # Draw extra icons + cursor + footer on Quest screen
        self.cpu.call("QuestMenu_DrawExtra_Long", db=0x2D)
        # Journal Book 2x2 at (21,24)
        self.assertEqual(
            [self.cpu.r16(0x7E1000 + r * 64 + c * 2) for r, c in ((21, 24), (21, 25), (22, 24), (22, 25))],
            [0x2921, 0x2922, 0x293B, 0x293C],
        )
        # Active Trade Pocket Watch 2x2 at (10,12)
        self.assertEqual(
            [self.cpu.r16(0x7E1000 + r * 64 + c * 2) for r, c in ((10, 12), (10, 13), (11, 12), (11, 13))],
            [0x2904, 0x2905, 0x2914, 0x2915],
        )
        self.assertEqual(self.cpu.decode_row(26, 9, 22).strip(), "QUEST BOOK")

        # Up from Journal (6) -> Active Trade (7)
        self.cpu.w8(0x7E00F4, 0x08)  # Up
        _, handled = self.cpu.call("QuestMenu_Move_Long", db=0x2D)
        self.assertTrue(handled)
        self.assertEqual(self.cpu.r8(0x7E020B), 7)

        # Footer on Trade (7) -> POCKET WATCH
        self.cpu.call("QuestMenu_DrawExtra_Long", db=0x2D)
        self.assertEqual(self.cpu.decode_row(26, 9, 22).strip(), "POCKET WATCH")

        # Pressing A on Trade (7) opens full-screen Journal directly on Tab 2 (TRADE) with $EA = $FF00!
        self.cpu.w16(0x7E00EA, 0xFF12)
        self.cpu.w8(0x7E00F6, 0x80)  # A pressed
        _, consumed = self.cpu.call("QuestMenu_Frame_Long", db=0x2D)
        self.assertTrue(consumed)
        self.assertEqual(self.cpu.r8(0x7E0200), 0x0E)
        self.assertEqual(self.cpu.r16(0x7E00EA), 0xFF00)
        self.assertEqual(self.cpu.r8(0x7EC9E1), 2)  # Tab 2 = TRADE
        self.assertEqual(self.cpu.r8(0x7EC9E2), 2)  # Step 3 -> index 2 focused!

        # Pressing A on Journal (6) opens full-screen Journal on Tab 0 (STORY)!
        self.cpu.w8(0x7E0200, 0x06)
        self.cpu.w8(0x7E020B, 0x06)
        self.cpu.w16(0x7E00EA, 0xFF12)
        self.cpu.w8(0x7E00F6, 0x80)
        _, consumed = self.cpu.call("QuestMenu_Frame_Long", db=0x2D)
        self.assertTrue(consumed)
        self.assertEqual(self.cpu.r8(0x7E0200), 0x0E)
        self.assertEqual(self.cpu.r16(0x7E00EA), 0xFF00)
        self.assertEqual(self.cpu.r8(0x7EC9E1), 0)  # Tab 0 = STORY

    def test_map_spoils_v2_three_row_navigation(self) -> None:
        # Indoors with ChestKey (7) + BigKey (8) owned, Trade (10) active
        self.cpu.w8(0x7E040C, 0x04)  # D1
        self.cpu.w16(0x7EF364, 0xFFFF)
        self.cpu.w16(0x7EF366, 0xFFFF)
        self.cpu.w8(SRAM_TRADING_STEP, 2)  # Trade active

        # Map (0) -> Right -> Journal (11) -> Right -> turn page right
        self.cpu.w8(0x7E020B, 0)
        self.cpu.w8(0x7E00F4, 0x01)
        _, turn = self.cpu.call("MenuMapV2_Move_Long", db=0x2D)
        self.assertFalse(turn)
        self.assertEqual(self.cpu.r8(0x7E020B), 11)

        self.cpu.w8(0x7E00F4, 0x01)
        a, turn = self.cpu.call("MenuMapV2_Move_Long", db=0x2D)
        self.assertTrue(turn)
        self.assertEqual(a, 0x01)

        # Journal (11, col 21) -> Down -> BigKey (8, col 19) -> Down -> Honeycomb (5, col 18) -> Right -> Deku (6) -> Right -> Trade (10)
        self.cpu.w8(0x7E020B, 11)
        self.cpu.w8(0x7E00F4, 0x04)  # Down
        _, turn = self.cpu.call("MenuMapV2_Move_Long", db=0x2D)
        self.assertFalse(turn)
        self.assertEqual(self.cpu.r8(0x7E020B), 8)

        self.cpu.w8(0x7E00F4, 0x04)  # Down
        _, turn = self.cpu.call("MenuMapV2_Move_Long", db=0x2D)
        self.assertFalse(turn)
        self.assertEqual(self.cpu.r8(0x7E020B), 5)

        self.cpu.w8(0x7E00F4, 0x01)  # Right -> Deku Stick (6)
        _, turn = self.cpu.call("MenuMapV2_Move_Long", db=0x2D)
        self.assertFalse(turn)
        self.assertEqual(self.cpu.r8(0x7E020B), 6)

        self.cpu.w8(0x7E00F4, 0x01)  # Right -> Trade (10)
        _, turn = self.cpu.call("MenuMapV2_Move_Long", db=0x2D)
        self.assertFalse(turn)
        self.assertEqual(self.cpu.r8(0x7E020B), 10)

        # Outdoors ($040C == $FF): Journal (11) -> Down skips empty Mid row straight to Deku Stick (6)
        self.cpu.w8(0x7E040C, 0xFF)
        self.cpu.w8(0x7E020B, 11)
        self.cpu.w8(0x7E00F4, 0x04)
        _, turn = self.cpu.call("MenuMapV2_Move_Long", db=0x2D)
        self.assertFalse(turn)
        self.assertEqual(self.cpu.r8(0x7E020B), 6)

    def test_spoiler_free_fresh_save_and_progressive_character_dream_unlocks(self) -> None:
        """Verify fresh save reveals ZERO dungeon/shrine/quest names until marked by character/dream/event."""
        # 1. Fresh save: Tab 0 STORY hides all 13 beats as "------------" / "----" / "AREA: UNDISCOVERED"
        self.cpu.call("Journal_OpenDefault_Long", db=0x2D)
        screen_story = "\n".join(self.cpu.decode_row(r, 2, 29) for r in range(28))
        for spoiler in (
            "MAKU TREE", "MUSHROOM GROTTO", "TAIL PALACE", "KALYXO CASTLE",
            "SHRINE OF WISDOM", "ZORA TEMPLE", "GLACIA ESTATE", "SHRINE OF POWER",
            "GORON MINES", "DREAD GALLEON", "DRAGON SHIP", "SKY ISLANDS",
            "SHRINE OF COURAGE", "AETHER SPIRE", "MAKU SEED", "FORTRESS",
        ):
            self.assertNotIn(spoiler, screen_story, f"Fresh save leaked {spoiler!r}!")
        self.assertIn("------------", self.cpu.decode_row(6, 5, 24))
        self.assertIn("----", self.cpu.decode_row(6, 24, 29))
        self.assertIn("AREA: UNDISCOVERED", self.cpu.decode_row(23, 2, 29))

        # 2. Fresh save: Tab 1 QUESTS hides all 19 side quests & collections
        self.cpu.w8(0x7E00F6, 0x10)  # R -> QUESTS
        self.cpu.call("Journal_Handler", db=0x2D)
        self.assertIn("SIDE QUESTS DONE: 00 OF 19", self.cpu.decode_row(4, 2, 29))
        self.assertIn("------------", self.cpu.decode_row(6, 5, 24))
        self.assertIn("----", self.cpu.decode_row(6, 24, 29))
        self.assertIn("AREA: UNDISCOVERED", self.cpu.decode_row(23, 2, 29))

        # 3. Impa intro ($7EF3C6 bit 0) marks ONLY MAKU TREE; D1 still masked!
        self.cpu.w8(0x7EF3C6, 0x01)
        self.cpu.call("Journal_OpenDefault_Long", db=0x2D)
        self.assertIn("MAKU TREE", self.cpu.decode_row(6, 5, 24))
        self.assertIn("OPEN", self.cpu.decode_row(6, 24, 29))
        self.assertIn("AREA: LAND OF TREE", self.cpu.decode_row(23, 2, 29))
        self.assertIn("------------", self.cpu.decode_row(8, 5, 24))

        # 4. Dream 1 ($7EF410 bit 0) marks SHRINE OF WISDOM as ACTV; Pack Peddler ($7EF43B bit 5) marks SHRINE OF POWER!
        self.cpu.w8(0x7EF410, 0x01)  # !Dream_Wisdom
        self.cpu.w8(0x7EF43B, 0x20)  # !WaywardQuest_PeddlerMet
        self.cpu.call("Journal_OpenDefault_Long", db=0x2D)
        # Row 4 (index 4 -> screen row 14) = SHRINE OF WISDOM ACTV
        self.assertIn("SHRINE OF WISDOM", self.cpu.decode_row(14, 5, 24))
        self.assertIn("ACTV", self.cpu.decode_row(14, 24, 29))
        # Row 7 (index 7 -> screen row 20) = SHRINE OF POWER OPEN
        self.assertIn("SHRINE OF POWER", self.cpu.decode_row(20, 5, 24))
        self.assertIn("OPEN", self.cpu.decode_row(20, 24, 29))

        # 5. Six Essences ($77) reveals DREAD GALLEON (D7), while SHRINE OF COURAGE / AETHER SPIRE / MAKU SEED stay hidden!
        self.cpu.w8(0x7EF37A, 0x77)
        self.cpu.call("Journal_OpenDefault_Long", db=0x2D)
        self.cpu.w8(0x7E00F6, 0x00)
        self.cpu.w8(0x7E00F4, 0x04)  # Scroll down to bottom (cursor 12, scroll 5)
        for _ in range(12):
            self.cpu.call("Journal_Handler", db=0x2D)
        # Scroll=5 -> visible indices 5..12: index 9 (slot 4, row 14) = DREAD GALLEON OPEN; index 10..12 masked!
        self.assertIn("DREAD GALLEON", self.cpu.decode_row(14, 5, 24))
        self.assertIn("OPEN", self.cpu.decode_row(14, 24, 29))
        self.assertIn("------------", self.cpu.decode_row(16, 5, 24))  # Shrine of Courage still hidden
        self.assertIn("------------", self.cpu.decode_row(18, 5, 24))  # Aether Spire still hidden
        self.assertIn("------------", self.cpu.decode_row(20, 5, 24))  # Maku Seed still hidden
        self.assertIn("AREA: UNDISCOVERED", self.cpu.decode_row(23, 2, 29))

        # 6. Clearing D7 ($08) reveals SHRINE OF COURAGE + AETHER SPIRE; all 8 Essences ($FF) reveals MAKU SEED!
        self.cpu.w8(0x7EF37A, 0xFF)
        self.cpu.w8(0x7EF374, 0x04)  # !Pendant_Courage earned -> DONE
        self.cpu.call("Menu_DrawJournal", db=0x2D)
        self.assertIn("DREAD GALLEON", self.cpu.decode_row(14, 5, 24))
        self.assertIn("DONE", self.cpu.decode_row(14, 24, 29))
        self.assertIn("SHRINE OF COURAGE", self.cpu.decode_row(16, 5, 24))
        self.assertIn("DONE", self.cpu.decode_row(16, 24, 29))
        self.assertIn("AETHER SPIRE", self.cpu.decode_row(18, 5, 24))
        self.assertIn("DONE", self.cpu.decode_row(18, 24, 29))
        self.assertIn("MAKU SEED", self.cpu.decode_row(20, 5, 24))
        self.assertIn("AREA: FORTRESS OF SECRETS", self.cpu.decode_row(23, 2, 29))

    def test_fullscreen_journal_tabs_sram_evaluation_and_scrolling(self) -> None:
        # Seed rich mid-game SRAM state using exact canonical Core/sram.asm addresses!
        self.cpu.w8(0x7EF3D4, 0x01)                      # MakuTreeQuest: Met
        self.cpu.w8(0x7EF37A, 0x02 | 0x10 | 0x40 | 0x20) # 4 Essences (D1..D4)
        self.cpu.w8(0x7EF374, 0x05)                      # 2 Pendants (Wisdom + Courage)
        self.cpu.w8(0x7EF3D8, 0x01 | 0x02 | 0x80)        # SideQuestProgress2: RanchOcarina + EponaSong + Archery DONE
        self.cpu.w8(0x7EF43B, 0x01 | 0x02)               # WaywardQuestFlags: Anju DONE, Postman ACTV
        self.cpu.w8(0x7EF3C4, 0x01)                      # RichardQuestFlags: started (reveals FIND RICHARD!!!)
        self.cpu.w8(0x7EF43C, 0x07)                      # KorokCoveQuestFlags: 3 of 5
        self.cpu.w8(0x7EF39B, 1)                         # MagicBeanProgress: spot 0 planted
        self.cpu.w8(0x7EF3C0, 1)                         # MagicBeanSpot1: spot 1 planted (2 of 4)
        self.cpu.w8(0x7EF456, 0x02)                      # DekuVillageQuestFlags: Canopy Trial ACTV!
        self.cpu.w8(0x7EF349, 1)                         # Masks: 4 legacy + 2 extra = 6 of 9!
        self.cpu.w8(0x7EF347, 1)
        self.cpu.w8(0x7EF358, 1)
        self.cpu.w8(0x7EF348, 1)
        self.cpu.w8(0x7EF466, 1)                         # StalfosMaskOwned
        self.cpu.w8(0x7EF468, 1)                         # FierceDeityMaskOwned
        self.cpu.w8(0x7EF3A2, 0x07)                      # MAGICRINGS: 3 legacy
        self.cpu.w8(0x7EF46A, 0x05)                      # MAGICRINGS_EX: 2 extra -> 5 of 9!
        self.cpu.w8(0x7EF34C, 6)                         # Songs 1..5 + Epona ($02 above) = 6 of 6 DONE!
        self.cpu.w8(SRAM_TRADING_STEP, 3)                # Trade Step 3: Pocket Watch

        # 1. Open Tab 0 (STORY)
        self.cpu.call("Journal_OpenDefault_Long", db=0x2D)
        self.assertEqual(self.cpu.r16(0x7E00EA), 0xFF00)
        # Verify opaque frame corners & zero transparent $207F cells across entire 32x28 screen
        self.assertEqual(self.cpu.r16(0x7E1000), 0x3800)
        for r in range(28):
            for c in range(32):
                self.assertNotEqual(self.cpu.r16(0x7E1000 + r * 64 + c * 2), HUD_BLANK, f"Transparent hole at {(r, c)}")
        self.assertIn(">STORY<", self.cpu.decode_row(2, 2, 29))
        self.assertIn("ESSENCE 4 OF 8 PEND 2 OF 3", self.cpu.decode_row(4, 2, 29))
        self.assertIn(">", self.cpu.decode_row(6, 3, 3))
        self.assertIn("MAKU TREE", self.cpu.decode_row(6, 5, 29))
        self.assertIn("DONE", self.cpu.decode_row(6, 24, 29))
        self.assertIn("SHRINE OF WISDOM", self.cpu.decode_row(14, 5, 24))
        self.assertIn("DONE", self.cpu.decode_row(14, 24, 29))
        self.assertIn("DN", self.cpu.decode_row(21, 26, 29))
        self.assertIn("AREA: LAND OF TREE", self.cpu.decode_row(23, 2, 29))

        # 2. Switch via R ($F6 bit 4) -> Tab 1 (QUESTS)
        self.cpu.w8(0x7E00F6, 0x10)
        self.cpu.w8(0x7E00F4, 0x00)
        self.cpu.call("Journal_Handler", db=0x2D)
        self.assertEqual(self.cpu.r8(0x7EC9E1), 1)
        self.assertIn(">QUESTS<", self.cpu.decode_row(2, 2, 29))
        self.assertIn("SIDE QUESTS DONE: 04 OF 19", self.cpu.decode_row(4, 2, 29))
        self.assertIn("RANCH OCARINA", self.cpu.decode_row(6, 5, 24))
        self.assertIn("DONE", self.cpu.decode_row(6, 24, 29))
        self.assertIn("POSTMAN PARCEL", self.cpu.decode_row(10, 5, 24))
        self.assertIn("ACTV", self.cpu.decode_row(10, 24, 29))
        # Entry .q04 (slot 4 -> row 14): "FIND RICHARD!!!" active & strictly clear of status
        self.assertEqual(self.cpu.decode_row(14, 6, 20), "FIND RICHARD!!!")
        self.assertEqual(self.cpu.decode_row(14, 21, 24), "    ")
        self.assertEqual(self.cpu.decode_row(14, 25, 28), "ACTV")
        self.assertIn("KOROK COVE", self.cpu.decode_row(16, 5, 24))
        self.assertIn("3 OF 5", self.cpu.decode_row(16, 22, 29))
        self.assertIn("MAGIC BEANS", self.cpu.decode_row(18, 5, 24))
        self.assertIn("2 OF 4", self.cpu.decode_row(18, 22, 29))

        # 3. Scroll down 16 rows -> verify DEKU CANOPY TRIAL (ACTV), MASKS FOUND (6 OF 9), OCARINA SONGS (DONE), MAGIC RINGS (5 OF 9)
        self.cpu.w8(0x7E00F6, 0x00)
        self.cpu.w8(0x7E00F4, 0x04)  # Down
        for _ in range(16):
            self.cpu.call("Journal_Handler", db=0x2D)
        self.assertEqual(self.cpu.r8(0x7EC9E2), 16)
        self.assertEqual(self.cpu.r8(0x7EC9E3), 9)
        self.assertIn("UP", self.cpu.decode_row(5, 26, 29))
        self.assertIn("DN", self.cpu.decode_row(21, 26, 29))
        # Scroll=9 -> slot 4 (entry 13, row 14) = DEKU CANOPY TRIAL; slot 5 (14, row 16) = MASKS FOUND;
        # slot 6 (15, row 18) = OCARINA SONGS; slot 7 (16, row 20) = MAGIC RINGS
        self.assertIn("DEKU CANOPY TRIAL", self.cpu.decode_row(14, 5, 24))
        self.assertIn("ACTV", self.cpu.decode_row(14, 24, 29))
        self.assertIn("MASKS FOUND", self.cpu.decode_row(16, 5, 24))
        self.assertIn("6 OF 9", self.cpu.decode_row(16, 22, 29))
        self.assertIn("OCARINA SONGS", self.cpu.decode_row(18, 5, 24))
        self.assertIn("DONE", self.cpu.decode_row(18, 24, 29))
        self.assertIn("MAGIC RINGS", self.cpu.decode_row(20, 5, 24))
        self.assertIn("5 OF 9", self.cpu.decode_row(20, 22, 29))

        # 4. Switch via R -> Tab 2 (TRADE): featured 2x2 icon card + spoiler-free character clues!
        self.cpu.w8(0x7E00F6, 0x10)
        self.cpu.w8(0x7E00F4, 0x00)
        self.cpu.call("Journal_Handler", db=0x2D)
        self.assertEqual(self.cpu.r8(0x7EC9E1), 2)
        self.assertIn(">TRADE<", self.cpu.decode_row(2, 2, 29))
        self.assertIn("TRADE CHAIN STEP: 03 OF 10", self.cpu.decode_row(4, 2, 29))
        # Featured 2x2 Pocket Watch at (7,4)
        self.assertEqual(
            [self.cpu.r16(0x7E1000 + r * 64 + c * 2) for r, c in ((7, 4), (7, 5), (8, 4), (8, 5))],
            [0x2904, 0x2905, 0x2914, 0x2915],
        )
        self.assertIn("HELD: POCKET WATCH", self.cpu.decode_row(6, 7, 29))
        self.assertIn("NEXT: WOODS SEEKER", self.cpu.decode_row(8, 7, 29))
        self.assertIn("CLUE: WOODS SEEKER", self.cpu.decode_row(23, 2, 29))
        self.assertIn("01 YOSHI DOLL", self.cpu.decode_row(12, 5, 24))
        self.assertIn("DONE", self.cpu.decode_row(12, 24, 29))
        self.assertIn("03 POCKET WATCH", self.cpu.decode_row(16, 5, 24))
        self.assertIn("HELD", self.cpu.decode_row(16, 24, 29))
        # Step 4 is spoiler-free!
        self.assertIn("04 ------------", self.cpu.decode_row(18, 5, 24))
        self.assertIn("----", self.cpu.decode_row(18, 24, 29))
        # Moving down to locked Step 4 shows CLUE: UNDISCOVERED
        self.cpu.w8(0x7E00F6, 0x00)
        self.cpu.w8(0x7E00F4, 0x04)
        self.cpu.call("Journal_Handler", db=0x2D)
        self.assertIn("CLUE: UNDISCOVERED", self.cpu.decode_row(23, 2, 29))

        # 5. L wraps back to QUESTS; R twice wraps TRADE -> STORY!
        self.cpu.w8(0x7E00F4, 0x00)
        self.cpu.w8(0x7E00F6, 0x10)  # R: 2 -> 0
        self.cpu.call("Journal_Handler", db=0x2D)
        self.assertEqual(self.cpu.r8(0x7EC9E1), 0)
        self.cpu.w8(0x7E00F6, 0x20)  # L: 0 -> 2
        self.cpu.call("Journal_Handler", db=0x2D)
        self.assertEqual(self.cpu.r8(0x7EC9E1), 2)


if __name__ == "__main__":
    unittest.main()
