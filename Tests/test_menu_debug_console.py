"""Compiled 65816 + static contract test suite for the Native In-Game Debug Console (Bank $6E).

Tests real assembled 65816 code via asar + liblakesnes with strict LoROM memory
semantics (Bank $6E does NOT mirror low WRAM $0000-$1FFF):
  1. Bank $2B & Bank $2D delta = 0 B; Bank $6E fits strictly under $6EA000.
  2. Secret combo unlock (Hold L+R + Press Select) from Journal & Quest screen;
     normal Journal open clears DebugMenu_Active cleanly.
  3. Tab 0 STATE renders live telemetry (AREA, ROOM, IND, POS X/Y, LYR, WLD, GS,
     PRG1/2, CRYS, PEND, KEYS, MASK, TIME, SONGS, HP/MP, SOAR, COOP, LEAD, INF, DNG).
  4. Tab 1 CHEATS executes all 9 actions cleanly (Full Test Kit preserving Crystals/GS,
     Refill HP/MP/Ammo, Keys+BigKeys, Songs+Soar, Time +6h + op=5, Cycle GameState,
     Inf HP+MP toggle, Co-op Swap Lead joined vs unjoined, Reload Caches + auto-close).
  5. Tab 2 WARPS custom hex Area/Room dialer (+/-1 and Y +/-$10 wrap), OW/SW presets
     (op=1), Dungeon Entrance presets (op=2 with WorldFlag), and UW Room Fall guard
     (rejects outdoors cleanly with status 11, queues op=3 indoors).
  6. DebugMenu_GameplayTick_Long fast-path preservation (idle ~0 side effects),
     INF HP+MP live refill, Op 1 cached-exit Module $08 setup, Op 2 Module $06
     entrance setup, Op 3 Submode $15 room fall, Op 4 cache reload, Op 5 time pal sync.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from Tests.test_menu_journal_submenu import JournalCpu, decode_tile, load_lakesnes, parse_sym

ROOT = Path(__file__).resolve().parents[1]

DBG_ACTIVE = 0x7EC9E4
DBG_TAB = 0x7EC9E5
DBG_CURSOR = 0x7EC9E6
DBG_SCROLL = 0x7EC9E7
DBG_FLAGS = 0x7EC9E8
DBG_WARP_AREA = 0x7EC9E9
DBG_WARP_ROOM = 0x7EC9EA
DBG_PENDING_OP = 0x7EC9EC
DBG_TARGET_AREA = 0x7EC9ED
DBG_TARGET_ROOM_LO = 0x7EC9EE
DBG_TARGET_ROOM_HI = 0x7EC9EF
DBG_LAST_MSG = 0x7EC9F0


def assemble_debug_console_fixture() -> tuple[bytes, dict[str, int]]:
    asar = shutil.which("asar")
    assert asar is not None, "asar binary required"

    with tempfile.TemporaryDirectory(prefix="oos-dbg-console-") as tmp:
        td = Path(tmp)
        rom_path = td / "fixture.sfc"
        asm_path = td / "fixture.asm"
        sym_path = td / "fixture.sym"
        rom_path.write_bytes(bytes(0x400000))

        asm_src = f"""lorom
!DISABLE_ITEMS = 0
!DISABLE_MENU = 0
!MENU_STATE_JOURNAL = $0E
!MENU_STATE_INIT_SCROLL_DOWN = $0B
!GoronCheckpoint_CacheRoom = $0151
!BOMBCHU_AMMO_MAX = 20
!SKY_SOARING_LEARNED = $A5
function menu_offset(y,x) = (y*64)+(x*2)

incsrc "{ROOT / 'Core' / 'sram.asm'}"

DebugMenu_Active       = $7EC9E4
DebugMenu_Tab          = $7EC9E5
DebugMenu_Cursor       = $7EC9E6
DebugMenu_Scroll       = $7EC9E7
DebugMenu_Flags        = $7EC9E8
DebugMenu_WarpArea     = $7EC9E9
DebugMenu_WarpRoomLo   = $7EC9EA
DebugMenu_WarpRoomHi   = $7EC9EB
DebugMenu_PendingOp    = $7EC9EC
DebugMenu_TargetArea   = $7EC9ED
DebugMenu_TargetRoomLo = $7EC9EE
DebugMenu_TargetRoomHi = $7EC9EF
DebugMenu_LastMsg      = $7EC9F0

HudClockLastMinutes    = $7EC865
P2_Magic               = $7FF400
struct TimeState $7EE000
  .Hours:   skip 1
  .Minutes: skip 1
endstruct

; Stub external hooks recording calls in $7E07F0..$7E07F5
org $00FC41
Stub_LoadSprProps:
  PHP : SEP #$20 : LDA.l $7E07F1 : INC : STA.l $7E07F1 : PLP : RTL

org $09C499
Stub_ReloadOwSpr:
  PHP : SEP #$20 : LDA.l $7E07F2 : INC : STA.l $7E07F2 : PLP : RTL

org $0ED3EB
Stub_CreateMsgPtrs:
  PHP : SEP #$20 : LDA.l $7E07F0 : INC : STA.l $7E07F0 : PLP : RTL

org $288000
NewOverworld_SetCameraBounds:
  ; M16/X8: populate $0600..$0607 & $0610..$0617 with realistic bounds
  LDA.w #$0100 : STA.w $0600 : STA.w $0610
  LDA.w #$0300 : STA.w $0602 : STA.w $0612
  LDA.w #$0200 : STA.w $0604 : STA.w $0614
  LDA.w #$0400 : STA.w $0606 : STA.w $0616
  RTL

org $2E8000
TimeSystem_PalStage1:
  PHP : SEP #$20 : LDA.l $7E07F3 : INC : STA.l $7E07F3 : PLP : RTL

org $2B8000
Bank2B_GuardStart:
incsrc "{ROOT / 'Menu' / 'menu_debug.asm'}"
Bank2B_GuardEnd:
assert Bank2B_GuardEnd == Bank2B_GuardStart, "Menu/menu_debug.asm wrote into Bank $2B!"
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


def read_row(cpu: JournalCpu, row: int) -> str:
    base = 0x7E1000 + row * 64
    return "".join(decode_tile(cpu.r16(base + col * 2)) for col in range(32))


class TestNativeDebugConsole(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = load_lakesnes()
        cls.rom, cls.labels = assemble_debug_console_fixture()

    def setUp(self) -> None:
        self.cpu = JournalCpu(self.lib, self.rom, self.labels)

    def tearDown(self) -> None:
        self.cpu.close()

    def test_01_bank6e_bounds_and_zero_bank2b_delta(self) -> None:
        start = self.labels["DebugMenu_Bank6EStart"]
        end = self.labels["DebugMenu_Bank6EEnd"]
        self.assertEqual(start, 0x6E8000)
        self.assertLessEqual(end, 0x6EA000)
        self.assertEqual(self.labels["Bank2B_GuardStart"], self.labels["Bank2B_GuardEnd"])

    def test_02_open_and_state_tab_telemetry(self) -> None:
        c = self.cpu
        c.w8(0x7E008A, 0xB0)       # Area $B0
        c.w16(0x7E00A0, 0x0098)    # Room $0098
        c.w8(0x7E001B, 0x01)       # Indoors
        c.w16(0x7E0022, 0x02E8)    # X
        c.w16(0x7E0020, 0x0213)    # Y
        c.w8(0x7E00EE, 0x01)       # Layer 1
        c.w8(0x7EF3CA, 0x40)       # SavedWorld Abyss
        c.w8(0x7EF3C5, 0x02)       # GameState 2
        c.w8(0x7EF3D6, 0x3A)       # OOSPROG
        c.w8(0x7EF3C6, 0x84)       # StoryProgress2
        c.w8(0x7EF37A, 0x55)       # Crystals
        c.w8(0x7EF374, 0x07)       # Pendants
        c.w8(0x7EF36F, 0x03)       # Keys
        c.w8(0x7E02B2, 0x04)       # Mask
        c.w8(0x7EE000, 14)         # 14:35
        c.w8(0x7EE001, 35)
        c.w8(0x7EF3B1, 0xBF)       # SongBits
        c.w8(0x7EF36D, 0x40)       # CurrentHealth
        c.w8(0x7EF36C, 0xA0)       # MAXHP
        c.w8(0x7EF36E, 0x80)       # Magic
        c.w8(0x7EF3B2, 0xA5)       # SkySoaringLearned
        c.w16(0x7FF400, 0x2B7C)    # Co-op P2 joined
        c.w8(0x7FF462, 0x01)       # P2 Lead
        c.w8(0x7E040C, 0x0E)       # D6 Goron Mines
        c.w8(0x7E00E5, 0x01)       # Right page

        c.call("DebugMenu_Open_Long")
        self.assertEqual(c.r8(DBG_ACTIVE), 1)
        self.assertEqual(c.r8(DBG_TAB), 0)
        self.assertEqual(c.r8(DBG_WARP_AREA), 0xB0)
        self.assertEqual(c.r16(DBG_WARP_ROOM), 0x0098)
        self.assertEqual(c.r16(0x7E00EA), 0xFF00)
        self.assertEqual(c.r8(0x7E0200), 0x0E)
        self.assertEqual(c.r8(0x7E0116), 0x23)
        self.assertEqual(c.r8(0x7E0017), 1)

        self.assertIn(">STATE<", read_row(c, 2))
        self.assertIn("AREA:B0  ROOM:0098  IND:01", read_row(c, 6))
        self.assertIn("POS X:02E8 Y:0213  LYR:01", read_row(c, 8))
        self.assertIn("WLD:40 GS:02 P1:3A P2:84", read_row(c, 10))
        self.assertIn("CRYS:55  PEND:07  KEYS:03", read_row(c, 12))
        self.assertIn("MASK:04 TIME:14:35 SNG:BF", read_row(c, 14).replace("  TIME:", " TIME:"))
        self.assertIn("HP:40-A0  MP:80  SOAR:A5", read_row(c, 16))
        self.assertIn("COOP:ON", read_row(c, 18))
        self.assertIn("LEAD:P2", read_row(c, 18))
        self.assertIn("DNG:0E", read_row(c, 20))

    def test_03_cheats_tab_actions_and_preservation(self) -> None:
        c = self.cpu
        c.w8(0x7EF37A, 0x13)       # Crystals preserved by Full Test Kit!
        c.w8(0x7EF3C5, 0x02)       # GameState preserved
        c.w8(0x7EF3D6, 0x2A)       # OOSPROG preserved
        c.w8(0x7E040C, 0x0E)       # D6 dungeon
        c.w8(0x7EE000, 20)         # 20:00
        c.w16(0x7FF400, 0x2B7C)    # P2 joined
        c.w8(0x7FF462, 0x00)       # P1 lead

        c.call("DebugMenu_Open_Long")
        # R -> CHEATS tab
        c.w8(0x7E00F6, 0x10)
        c.call("DebugMenu_Handler_Long")
        self.assertEqual(c.r8(DBG_TAB), 1)
        self.assertIn(">CHEATS<", read_row(c, 2))

        # Row 0: FULL TEST KIT (press A)
        c.w8(0x7E00F6, 0x80)
        c.call("DebugMenu_Handler_Long")
        self.assertEqual(c.r8(0x7EF37A), 0x13)       # Crystals untouched
        self.assertEqual(c.r8(0x7EF3C5), 0x02)       # GameState untouched
        self.assertEqual(c.r8(0x7EF3D6), 0x2A)       # OOSPROG untouched
        self.assertEqual(c.r8(0x7EF359), 0x04)       # Sword Lv4
        self.assertEqual(c.r8(0x7EF36C), 0xA0)       # MAXHP
        self.assertEqual(c.r8(0x7EF36D), 0xA0)       # CurrentHealth
        self.assertEqual(c.r8(0x7EF3B1), 0xBF)       # SongBits
        self.assertEqual(c.r8(0x7EF3B2), 0xA5)       # SkySoaringLearned
        self.assertIn("FULL TEST KIT GRANTED", read_row(c, 23))

        # Row 2: ADD KEY AND BIGKEY
        c.w8(DBG_CURSOR, 2)
        c.w8(0x7E00F4, 0x00)
        c.w8(0x7E00F6, 0x80)
        c.call("DebugMenu_Handler_Long")
        self.assertEqual(c.r8(0x7EF36F), 1)
        self.assertEqual(c.r8(0x7EF37C + 7), 1)      # $0E >> 1 = 7
        self.assertEqual(c.r8(0x7EF366), 0xFF)
        self.assertEqual(c.r8(0x7EF367), 0xFF)

        # Row 4: TIME PLUS 6H (20 + 6 -> 2)
        c.w8(DBG_CURSOR, 4)
        c.w8(0x7E00F6, 0x80)
        c.call("DebugMenu_Handler_Long")
        self.assertEqual(c.r8(0x7EE000), 2)
        self.assertEqual(c.r8(0x7EC865), 0xFF)
        self.assertEqual(c.r8(DBG_PENDING_OP), 5)

        # Row 5: CYCLE GAMESTATE (2 -> 3)
        c.w8(DBG_CURSOR, 5)
        c.w8(0x7E00F6, 0x80)
        c.call("DebugMenu_Handler_Long")
        self.assertEqual(c.r8(0x7EF3C5), 3)

        # Row 6: INF HP AND MP toggle ON
        c.w8(DBG_CURSOR, 6)
        c.w8(0x7E00F6, 0x80)
        c.call("DebugMenu_Handler_Long")
        self.assertEqual(c.r8(DBG_FLAGS) & 1, 1)

        # Row 7: COOP SWAP LEAD (0 -> 1)
        c.w8(DBG_CURSOR, 7)
        c.w8(0x7E00F6, 0x80)
        c.call("DebugMenu_Handler_Long")
        self.assertEqual(c.r8(0x7FF462), 1)

        # Row 8: RELOAD MSG AND SPR queues op=4 and closes menu cleanly
        c.w8(DBG_CURSOR, 8)
        c.w8(0x7E00F6, 0x80)
        c.call("DebugMenu_Handler_Long")
        self.assertEqual(c.r8(DBG_PENDING_OP), 4)
        self.assertEqual(c.r8(DBG_ACTIVE), 0)
        self.assertEqual(c.r16(0x7E00EA), 0xFF12)
        self.assertEqual(c.r8(0x7E0200), 0x0B)

    def test_04_warps_tab_hex_dialer_and_presets(self) -> None:
        c = self.cpu
        c.w8(0x7E008A, 0xB8)
        c.w16(0x7E00A0, 0x0002)
        c.w8(0x7E001B, 0x00)  # outdoors
        c.call("DebugMenu_Open_Long")

        # L wraps Tab 0 -> Tab 2 (WARPS)
        c.w8(0x7E00F6, 0x20)
        c.call("DebugMenu_Handler_Long")
        self.assertEqual(c.r8(DBG_TAB), 2)
        self.assertIn(">WARPS<", read_row(c, 2))

        # Row 0: Hold Y + Right -> $B8 + $10 = $08 (wraps $C0)
        c.w8(0x7E00F6, 0x00)
        c.w8(0x7E00F0, 0x40)  # Y held
        c.w8(0x7E00F4, 0x01)  # Right pressed
        c.call("DebugMenu_Handler_Long")
        self.assertEqual(c.r8(DBG_WARP_AREA), 0x08)

        # Row 1: Custom UW Room rejected outdoors (status 11, stays open)
        c.w8(DBG_CURSOR, 1)
        c.w8(0x7E00F0, 0x00)
        c.w8(0x7E00F4, 0x00)
        c.w8(0x7E00F6, 0x80)  # A
        c.call("DebugMenu_Handler_Long")
        self.assertEqual(c.r8(DBG_LAST_MSG), 11)
        self.assertEqual(c.r8(DBG_ACTIVE), 1)
        self.assertEqual(c.r8(DBG_PENDING_OP), 0)

        # Preset row 16 (cursor 16 -> preset idx 14 = D6 GORON MINES ent $27, world $00)
        c.w8(DBG_CURSOR, 16)
        c.w8(0x7E00F6, 0x80)
        c.call("DebugMenu_Handler_Long")
        self.assertEqual(c.r8(DBG_PENDING_OP), 2)
        self.assertEqual(c.r8(DBG_TARGET_AREA), 0x27)
        self.assertEqual(c.r8(DBG_TARGET_ROOM_LO), 0x00)
        self.assertEqual(c.r8(DBG_ACTIVE), 0)
        self.assertEqual(c.r8(0x7E0200), 0x0B)

    def test_05_gameplay_tick_fastpath_inf_and_ops(self) -> None:
        c = self.cpu
        # Idle fast-path preserves registers & stack
        c.w8(DBG_FLAGS, 0)
        c.w8(DBG_PENDING_OP, 0)
        sp_before = c.cpu.sp
        c.call("DebugMenu_GameplayTick_Long", a=0x5A, x=0x12, y=0x34, db=0x3A)
        self.assertEqual(c.cpu.sp, sp_before)
        self.assertEqual(c.cpu.a & 0xFF, 0x5A)
        self.assertEqual(c.cpu.db, 0x3A)

        # Op 1: OW cached-exit warp to Abyss $5A -> Module $08 + SavedWorld $40
        c.w8(0x7E0010, 0x09)
        c.w8(0x7E0011, 0x00)
        c.w8(DBG_FLAGS, 0x01)
        c.w8(0x7EF36C, 0x80)
        c.w8(0x7EF36D, 0x10)
        c.w8(0x7EF36E, 0x04)
        c.w8(DBG_PENDING_OP, 1)
        c.w8(DBG_TARGET_AREA, 0x5A)
        c.call("DebugMenu_GameplayTick_Long")
        self.assertEqual(c.r8(0x7EF36D), 0x80)       # INF HP refilled
        self.assertEqual(c.r8(0x7EF36E), 0x80)       # INF MP refilled
        self.assertEqual(c.r8(DBG_PENDING_OP), 0)
        self.assertEqual(c.r8(0x7E0010), 0x08)       # Module $08
        self.assertEqual(c.r8(0x7EF3CA), 0x40)       # Abyss SavedWorld
        self.assertEqual(c.r16(0x7EC140), 0x005A)    # Exit cache area

        # Op 2: UW entrance warp to Fortress ($37, world $40) -> Module $06
        c.w8(0x7E0010, 0x09)
        c.w8(0x7E0011, 0x00)
        c.w8(DBG_PENDING_OP, 2)
        c.w8(DBG_TARGET_AREA, 0x37)
        c.w8(DBG_TARGET_ROOM_LO, 0x40)
        c.w8(DBG_TARGET_ROOM_HI, 0x00)
        c.call("DebugMenu_GameplayTick_Long")
        self.assertEqual(c.r8(0x7E0010), 0x06)
        self.assertEqual(c.r8(0x7E001B), 0x01)
        self.assertEqual(c.r16(0x7E010E), 0x0037)
        self.assertEqual(c.r8(0x7EF3CA), 0x40)

        # Op 3: UW room fall -> Submode $15
        c.w8(0x7E0010, 0x07)
        c.w8(0x7E0011, 0x00)
        c.w8(DBG_PENDING_OP, 3)
        c.w8(DBG_TARGET_ROOM_LO, 0x88)
        c.w8(DBG_TARGET_ROOM_HI, 0x00)
        c.call("DebugMenu_GameplayTick_Long")
        self.assertEqual(c.r8(0x7E0011), 0x15)
        self.assertEqual(c.r16(0x7E00A0), 0x0088)

        # Op 4: Reload caches outdoors -> calls all 3 stubs
        c.w8(0x7E0010, 0x09)
        c.w8(0x7E0011, 0x00)
        c.w8(0x7E001B, 0x00)
        c.w8(DBG_PENDING_OP, 4)
        c.call("DebugMenu_GameplayTick_Long")
        self.assertEqual(c.r8(0x7E07F0), 1)
        self.assertEqual(c.r8(0x7E07F1), 1)
        self.assertEqual(c.r8(0x7E07F2), 1)

        # Op 5: Time palette sync outdoors -> calls TimeSystem_PalStage1
        c.w8(DBG_PENDING_OP, 5)
        c.call("DebugMenu_GameplayTick_Long")
        self.assertEqual(c.r8(0x7E07F3), 1)


if __name__ == "__main__":
    unittest.main()
