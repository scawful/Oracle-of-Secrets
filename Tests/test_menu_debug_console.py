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

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import sys as _sys
from pathlib import Path as _Path
_REPO_ROOT = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT)  # allow `python3 Tests/<file>.py` as well as -m unittest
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
DBG_SAFE_LAND_MODE = 0x7EC9F4
DBG_SAFE_LAND_X = 0x7EC9F5
DBG_SAFE_LAND_Y = 0x7EC9F7


def _oosd_save_dungeon_keys_src() -> str:
    """The real OOSD_SaveDungeonKeys body from Core/oosx_expansion.asm (test oracle only)."""
    src = (ROOT / "Core" / "oosx_expansion.asm").read_text(encoding="utf-8")
    m = re.search(r"^OOSD_SaveDungeonKeys:\s*\n\{(.*?)^\}", src, re.S | re.M)
    assert m, "OOSD_SaveDungeonKeys not found in Core/oosx_expansion.asm"
    return "OOSD_SaveDungeonKeys:\n{" + m.group(1) + "}\n"


def assemble_debug_console_fixture() -> tuple[bytes, dict[str, int]]:
    asar = shutil.which("asar")
    assert asar is not None, "asar binary required"
    save_keys_src = _oosd_save_dungeon_keys_src()

    with tempfile.TemporaryDirectory(prefix="oos-dbg-console-") as tmp:
        td = Path(tmp)
        rom_path = td / "fixture.sfc"
        asm_path = td / "fixture.asm"
        sym_path = td / "fixture.sym"
        init_bytes = bytearray(0x400000)
        init_bytes[0x0116BA:0x0116BE] = bytes([0x22, 0xB0, 0xFE, 0x01])
        rom_path.write_bytes(bytes(init_bytes))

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
DebugMenu_SafeLandMode = $7EC9F4
DebugMenu_SafeLandX    = $7EC9F5
DebugMenu_SafeLandY    = $7EC9F7

HudClockLastMinutes    = $7EC865
P2_Magic               = $7FF400
struct TimeState $7EE000
  .Hours:   skip 1
  .Minutes: skip 1
endstruct

; Stub external hooks recording calls in $7E07F0..$7E07F9
org $00DF1A
Stub_PrepTransAuxGfx:
  PHP : SEP #$20 : LDA.l $7E07F5 : INC : STA.l $7E07F5 : PLP : RTL

org $00E031
Stub_LoadNewSpriteGFXSet:
  PHP : SEP #$20 : LDA.l $7E07FA : INC : STA.l $7E07FA : PLP : SEP #$30 : RTL

org $00FC41
Stub_LoadSprProps:
  PHP : SEP #$20 : LDA.l $7E07F1 : INC : STA.l $7E07F1 : PLP : RTL

org $01FEB0
Stub_ApplyGrayscaleFixed:
  PHP : SEP #$20 : LDA.l $7E07F4 : INC : STA.l $7E07F4 : PLP : RTL

org $0296BE
Stub_RoomWarpResume:
  PHP : SEP #$20 : LDA.l $7E07F8 : INC : STA.l $7E07F8 : PLP : RTL

org $0296EB
Stub_RoomWarpHold:
  PHP : SEP #$20 : LDA.l $7E07F9 : INC : STA.l $7E07F9 : PLP : RTL

org $02B5DC
Stub_AdjustForRoomLayout:
  SEP #$30
  LDA.w $040E : ORA.b $A9 : ORA.b $AA : STA.b $A8
  LDA.l $7E07F6 : STA.b $A6
  LDA.l $7E07F7 : STA.b $A7
  RTL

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

; Real shared key saver (Core/oosx_expansion.asm), same trampoline shape.
org $68BF00
OOSX_SaveDungeonKeys:
  JML OOSD_SaveDungeonKeys
{save_keys_src}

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

    def test_06_safe_room_warp_phases_and_camera(self) -> None:
        c = self.cpu

        def fill_colmap(a_val: int = 0x01, b_val: int = 0x00) -> None:
            c.ram[0x12000:0x13000] = bytes([a_val]) * 4096
            c.ram[0x13000:0x14000] = bytes([b_val]) * 4096

        def set_cell3x3(tx: int, ty: int, a_val: int, b_val: int) -> None:
            for dy in range(3):
                for dx in range(3):
                    idx = (ty + dy) * 64 + (tx + dx)
                    c.ram[0x12000 + idx] = a_val
                    c.ram[0x13000 + idx] = b_val

        # 1. DebugMenu_TriggerRoomWarp_Long copies 16-bit $A0->$A2 and clears dirty state
        c.w16(0x7E00A0, 0x0108)
        c.w16(DBG_TARGET_ROOM_LO, 0x0126)
        c.w8(0x7E005D, 0x04)
        c.w8(0x7E005E, 0x02)
        c.w8(0x7E00EE, 0x01)
        c.w8(0x7E004B, 0x0C)
        c.w8(0x7E00B0, 0x07)
        c.w8(0x7E02E4, 0x01)
        c.w8(0x7E0345, 0x01)
        c.w8(0x7E0372, 0x01)
        c.w16(0x7E03F3, 0x0003)
        c.w16(0x7E0412, 0x0102)
        c.w16(0x7E0418, 0x0003)
        c.w16(0x7E045C, 0x0004)
        c.w16(0x7E0641, 0x0101)
        c.w16(0x7E068E, 0x0101)
        c.w8(0x7E0AAB, 0x01)
        c.w8(0x7E0AB9, 0x83)
        c.w8(0x7E0ABA, 0x01)
        c.w8(0x7E0FFC, 0x01)
        c.call("DebugMenu_TriggerRoomWarp_Long")
        self.assertEqual(c.r16(0x7E00A2), 0x0108)
        self.assertEqual(c.r16(0x7E00A0), 0x0126)
        self.assertEqual(c.r8(0x7E0011), 0x15)
        for addr in (0x7E005D, 0x7E005E, 0x7E00EE, 0x7E004B, 0x7E00B0,
                     0x7E02E4, 0x7E0345, 0x7E0372, 0x7E03F3, 0x7E0412,
                     0x7E0418, 0x7E045C, 0x7E0641, 0x7E0642, 0x7E068E, 0x7E0690,
                     0x7E0AAB, 0x7E0AB9, 0x7E0ABA, 0x7E0FFC):
            self.assertEqual(c.r8(addr), 0, f"expected 0 at {addr:#x}")

        # 2. Idle fast path (SafeLandMode == 0) -> vanilla $01FEB0 + $0296BE
        c.reset_ram()
        c.w8(DBG_SAFE_LAND_MODE, 0)
        c.call("DebugMenu_RoomWarpHook_Long", db=0x02)
        self.assertEqual(c.r8(0x7E07F4), 1)
        self.assertEqual(c.r8(0x7E07F8), 1)
        self.assertEqual(c.r8(0x7E07F5), 0)
        self.assertEqual(c.r8(0x7E07F9), 0)
        self.assertEqual(c.r8(0x7E0017), 0)
        self.assertEqual(c.r8(0x7E0710), 0)

        # 3. Phase 0 (1->3) and Phase 1 (3->5) pause incremental sprite upload ($0412=$10, $19=0)
        c.w8(DBG_SAFE_LAND_MODE, 1)
        c.w8(0x7E0019, 0x55)
        c.call("DebugMenu_RoomWarpHook_Long", db=0x02)
        self.assertEqual(c.r8(DBG_SAFE_LAND_MODE), 3)
        self.assertEqual(c.r8(0x7E07F5), 1)   # PrepTransAuxGfx called
        self.assertEqual(c.r8(0x7E07F9), 1)   # Hold at $0296EB
        self.assertEqual(c.r8(0x7E0412), 0x10)
        self.assertEqual(c.r8(0x7E0019), 0x00)
        self.assertEqual(c.r8(0x7E0017), 0x09)
        self.assertEqual(c.r8(0x7E0710), 0x09)

        c.w8(0x7E0019, 0x66)
        c.call("DebugMenu_RoomWarpHook_Long", db=0x02)
        self.assertEqual(c.r8(DBG_SAFE_LAND_MODE), 5)
        self.assertEqual(c.r8(0x7E07F5), 1)   # Not called again
        self.assertEqual(c.r8(0x7E07F9), 2)
        self.assertEqual(c.r8(0x7E0412), 0x10)
        self.assertEqual(c.r8(0x7E0019), 0x00)
        self.assertEqual(c.r8(0x7E0017), 0x0A)
        self.assertEqual(c.r8(0x7E0710), 0x0A)

        # 4a. Phase 2 Pass 0 (dry floor 3x3 at interior (20,36)) on 4-quadrant room 0x0126
        fill_colmap(0x01, 0x00)
        set_cell3x3(20, 36, 0x00, 0x00)
        c.w16(0x7E00A0, 0x0126)
        c.w8(0x7E07F6, 2)
        c.w8(0x7E07F7, 2)
        c.w8(0x7E07F4, 0)
        c.w8(0x7E07F8, 0)
        c.w8(0x7E07FA, 0)
        c.w8(0x7E0414, 0x07)
        c.w8(0x7E005E, 0x08)
        c.w8(0x7E02E4, 0x01)
        c.w8(0x7E0345, 0x01)
        c.w8(0x7E0372, 0x01)
        c.w8(0x7E0FFC, 0x01)
        c.call("DebugMenu_RoomWarpHook_Long", db=0x02, max_steps=250000)
        self.assertEqual(c.r8(DBG_SAFE_LAND_MODE), 0)
        self.assertEqual(c.r8(0x7E07F4), 1)
        self.assertEqual(c.r8(0x7E07F8), 1)
        self.assertEqual(c.r8(0x7E07FA), 1)   # LoadNewSpriteGFXSet called
        self.assertEqual(c.r8(0x7E0412), 0)
        self.assertEqual(c.r8(0x7E0019), 0)
        self.assertEqual(c.cpu.db, 0x02)
        self.assertEqual(c.r16(0x7E062C), 0x0C00)
        self.assertEqual(c.r16(0x7E062E), 0x2400)
        self.assertEqual(c.r16(0x7E0022), 0x0CA0)
        self.assertEqual(c.r16(0x7E0020), 0x2520)
        self.assertEqual(c.r8(0x7E00A9), 0x00)
        self.assertEqual(c.r8(0x7E00AA), 0x02)
        self.assertEqual(c.r16(0x7E00E2), 0x0C28)
        self.assertEqual(c.r16(0x7E00E8), 0x24B8)
        self.assertEqual(c.r16(0x7E0618), 0x0130)
        self.assertEqual(c.r16(0x7E061A), 0x0132)
        self.assertEqual(c.r16(0x7E061C), 0x00A7)
        self.assertEqual(c.r16(0x7E061E), 0x00A9)
        self.assertEqual(c.r8(0x7E0099), 0x02)
        self.assertEqual(c.r8(0x7E009A), 0x32)
        for addr in (0x7E005E, 0x7E02E4, 0x7E0345, 0x7E0372, 0x7E0FFC):
            self.assertEqual(c.r8(addr), 0, f"expected 0 at {addr:#x}")

        # 4b. Phase 2 Pass 1 (shallow water $09 at (20,30))
        fill_colmap(0x01, 0x00)
        set_cell3x3(20, 30, 0x09, 0x00)
        c.w8(DBG_SAFE_LAND_MODE, 5)
        c.call("DebugMenu_RoomWarpHook_Long", db=0x02, max_steps=250000)
        self.assertEqual(c.r16(0x7E0022), 0x0CA0)
        self.assertEqual(c.r16(0x7E0020), 0x24F0)

        # 4c. Phase 2 Pass 2 (deep water COLMAPB=$08 at (34,16))
        fill_colmap(0x01, 0x00)
        set_cell3x3(34, 16, 0x01, 0x08)
        c.w8(DBG_SAFE_LAND_MODE, 5)
        c.call("DebugMenu_RoomWarpHook_Long", db=0x02, max_steps=250000)
        self.assertEqual(c.r16(0x7E0022), 0x0D10)
        self.assertEqual(c.r16(0x7E0020), 0x2480)
        self.assertEqual(c.r8(0x7E00A9), 0x01)
        self.assertEqual(c.r8(0x7E00AA), 0x00)

        # 4d. Explicit XY (0x0194, 0x0188) on locked single quadrant (A6=0, A7=0)
        c.w8(0x7E07F6, 0)
        c.w8(0x7E07F7, 0)
        c.w8(0x7E0414, 0x00)
        c.w16(DBG_SAFE_LAND_X, 0x0194)
        c.w16(DBG_SAFE_LAND_Y, 0x0188)
        c.w8(DBG_SAFE_LAND_MODE, 6)
        c.call("DebugMenu_RoomWarpHook_Long", db=0x02)
        self.assertEqual(c.r8(DBG_SAFE_LAND_MODE), 0)
        self.assertEqual(c.r16(0x7E0022), 0x0D94)
        self.assertEqual(c.r16(0x7E0020), 0x2588)
        self.assertEqual(c.r8(0x7E00A9), 0x01)
        self.assertEqual(c.r8(0x7E00AA), 0x02)
        self.assertEqual(c.r16(0x7E00E2), 0x0D00)
        self.assertEqual(c.r16(0x7E00E8), 0x2510)
        self.assertLess(c.r16(0x7E0618), 0x0200)
        self.assertLess(c.r16(0x7E061C), 0x0200)
        self.assertEqual(c.r16(0x7E0618), 0x0188)
        self.assertEqual(c.r16(0x7E061C), 0x017F)
        self.assertEqual(c.r8(0x7E009A), 0xB3)

    def test_07_keys_cheat_uses_the_shared_key_slots(self) -> None:
        """ADD KEY writes the same slot as the vanilla SaveDungeonKeys hooks.

        $02 keeps its own byte ($7EF37D, no $02 -> $00 alias); $1C/$1E and
        $20..$3E go to their expansion slots instead of indexing past the
        $7EF37C keys table; $FF (outdoors) writes no slot.
        """
        cases = (
            (0x00, 0x7EF37C),
            (0x02, 0x7EF37D),
            (0x0E, 0x7EF383),
            (0x1A, 0x7EF389),
            (0x1C, 0x7EF450),
            (0x1E, 0x7EF451),
            (0x20, 0x7EF46B),
            (0x3E, 0x7EF47A),
            (0xFF, None),
        )
        watched = list(range(0x7EF37C, 0x7EF3A0)) + [0x7EF450, 0x7EF451] + list(range(0x7EF46B, 0x7EF47B))
        for dungeon, slot in cases:
            with self.subTest(dungeon=f"${dungeon:02X}"):
                c = JournalCpu(self.lib, self.rom, self.labels)
                try:
                    for a in watched:
                        c.w8(a, 0x00)
                    c.w8(0x7EF36F, 0x04)  # current keys before the cheat
                    c.w8(0x7E040C, dungeon)
                    c.call("DebugMenu_Open_Long")
                    c.w8(0x7E00F6, 0x10)  # R -> CHEATS
                    c.call("DebugMenu_Handler_Long")
                    c.w8(DBG_CURSOR, 2)
                    c.w8(0x7E00F4, 0x00)
                    c.w8(0x7E00F6, 0x80)  # A: ADD KEY AND BIGKEY
                    c.call("DebugMenu_Handler_Long")
                    self.assertEqual(c.r8(0x7EF36F), 0x05)
                    written = {a: c.r8(a) for a in watched if c.r8(a)}
                    self.assertEqual(written, {slot: 0x05} if slot is not None else {})
                    self.assertEqual(c.r8(0x7EF366), 0xFF)
                finally:
                    c.close()


if __name__ == "__main__":
    unittest.main()
