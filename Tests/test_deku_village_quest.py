#!/usr/bin/env python3
"""Compiled 65816 LakeSnes CPU suite for Deku Mask Quest fixes & Expanded Deku Village Cast.

Verifies:
  1. `Sprites/NPCs/mask_salesman.asm`:
     - P1 fix: `HasOcarina` stays in Action 2 until player actually talks (`ShowSolicitedMessage`
       Carry SET), preventing frame-2 silent Song of Healing grant across the room.
     - `TeachLinkSong` waits while dialog module `$10 == #$0E`, then grants `$7EF34C = 2`,
       `SideQuestProg2 |= $04`, and plays Song of Healing `SFX2.$13`.
  2. `Sprites/NPCs/deku_scrub.asm`:
     - Action 0 (`EstadoInactivo`) reacts immediately to `SongFlag == 1` (returning from Mask Shop
       without re-talking) and latches both `SideQuestProg |= $04` & `SideQuestProg2 |= $10`.
     - Action 1 (`QuiereCuracion`) keeps `Sprite_PlayerCantPassThrough` solid and re-shows `$140`.
     - Action 3 (`Regalo`) preserves sprite slot `X` across `Link_ReceiveItem` clobber.
     - Action 4 (`Withered`) keeps `Sprite_PlayerCantPassThrough` solid.
  3. `Sprites/NPCs/mm_deku_cast.asm` (Bank $65):
     - Full `$A0` Subtypes `$03..$08` OW coordinate table resolution & Canopy Perch Goal tagging.
     - Deku Mask (`$02B2 == #$01`) vs Human Link form-awareness across all 6 archetypes:
       King (`$03`), Village Butler (`$04`), Village Princess (`$05`), Citizen (`$06`),
       Merchant (`$07`), Scout / Canopy Trial Goal Steward (`$08`).
     - Shy burrow (`F4` `$84/$94`), cautious peek (`F3` `$9E/$AE`), and cheerful pop-up / hop
       OAM tiles, attributes (`$2B`, `$23`, `$27`, `$3B/$7B`), and zero Bank `$65` DBR errors.
     - Persistent `DekuVillageQuestFlags` (`$7EF456`) Canopy Glide Trial -> Royal Blessing (+50
       Rupees + HP/MP restore, one-time) & Merchant Deku-kin supply gift (+20 Rupees, one-time).
"""
from __future__ import annotations

from pathlib import Path
import ctypes as C
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))
import test_mm_deku_cast as tmc  # noqa: E402

CURRENT_MASK = 0x7E02B2
SONG_FLAG = 0x7E030F  # wait: check exact SongFlag address in Core/ram.asm below!
DEKU_QUEST_FLAGS = 0x7EF456
RUPEES = 0x7EF360
MAX_HP = 0x7EF36C
CUR_HP = 0x7EF36D
CUR_MP = 0x7EF36E
OCARINA_LEVEL = 0x7EF34C
DEKU_MASK_DONE = 0x7EF301
SIDEQUEST_PROG = 0x7EF3D7
SIDEQUEST_PROG2 = 0x7EF3D8
SFX2_PORT = 0x7E012E
SFX3_PORT = 0x7E012F
SPR_TMRD = 0x7E0E00
SPR_MISCF = 0x7E0EC0


def _build_deku_quest_fixture() -> tuple[object, bytes, dict[str, int], Path]:
    lakesnes_dir = tmc.find_lakesnes_dir()
    if lakesnes_dir is None:
        raise unittest.SkipTest("lakesnes source directory not found")
    asar = shutil.which("asar")
    if not asar:
        raise unittest.SkipTest("asar not installed")

    # Resolve exact SongFlag & SideQuestProg addresses from Core/ram.asm / Core/sram.asm
    tmp = Path(tempfile.mkdtemp(prefix="oos_deku_quest_test_"))
    rom_path = tmp / "test.sfc"
    sym_path = tmp / "test.sym"
    asm_path = tmp / "harness.asm"
    rom_path.write_bytes(bytes(0x400000))

    asm_src = f"""
lorom
!ENABLE_OCARINA_SONG_TINT = 0
!TradeStep_YoshiDoll = $01

Sprite_DekuScrubNPCs = $A0
Sprite_RiverZora     = $34
Sprite_MaskSalesman  = $E8

AreaIndex       = $8A
FrameCounter    = $1A
SongFlag        = $FE
POSX            = $22
POSY            = $20
Crystals        = $7EF37A
SideQuestProg   = $7EF3D7
SideQuestProg2  = $7EF3D8
struct TimeState $7E0300
  .Hours: skip 1
endstruct
PAL_SPR6A       = $7EC6C0
PALB_SPR6A      = $7EC4C0

SprY            = $0D00
SprX            = $0D10
SprYH           = $0D20
SprXH           = $0D30
SprYSpeed       = $0D40
SprXSpeed       = $0D50
SprAction       = $0D80
SprFrame        = $0D90
SprMiscA        = $0DA0
SprMiscB        = $0DB0
SprState        = $0DD0
SprMiscC        = $0DE0
SprTimerA       = $0DF0
SprTimerB       = $0DF0
SprTimerD       = $0E00
SprType         = $0E20
SprSubtype      = $0E30
SprNbrOAM       = $0E40
SprGfxProps     = $0E60
SprCollision    = $0E70
SprMiscD        = $0E90
SprDefl         = $0EA0
SprMiscE        = $0EB0
SprMiscF        = $0EC0

macro Set_Sprite_Properties(prep, main)
  pushpc
  org $308000+(!SPRID*2)
    dw <prep>
  org $308200+(!SPRID*2)
    dw <main>
  pullpc
endmacro

macro PlayAnimation(first, last, speed)
  LDA.b #<first> : STA.w SprFrame, X
endmacro

macro GotoAction(act)
  LDA.b #<act> : STA.w SprAction, X
endmacro

macro ShowSolicitedMessage(msg)
  LDY.b #(<msg>)>>8
  LDA.b #<msg>
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing
endmacro

macro ShowUnconditionalMessage(msg)
  LDY.b #(<msg>)>>8
  LDA.b #<msg>
  JSL Sprite_ShowMessageUnconditional
endmacro

org $008000
Sprite_CheckActive:
  RTL
Sprite_PrepOamCoord:
  RTL
Sprite_OAM_AllocateDeferToPlayer:
  RTL
Sprite_DrawShadow:
  RTL
Sprite_PlayerCantPassThrough:
  RTL
Sprite_DirectionToFacePlayer:
  RTL
Sprite_ShowSolicitedMessageIfPlayerFacing:
  RTL
Sprite_ShowMessageUnconditional:
  RTL
Sprite_MoveLong:
  RTL
Sprite_CheckTileCollision:
  RTL
LoadDayNightPaletteEffect:
  RTL
Link_ReceiveItem:
  RTL
TradingQuest_GetStep_Long:
  LDA.b #$00
  RTL
TradingQuest_Start_Long:
  RTL
JumpTableLocal:
  ASL A
  TAY
  PLA : INC A : STA.b $00
  PLA : STA.b $01
  PLA : STA.b $02
  LDA.b $02 : PHA
  REP #$20
  LDA.b [$00], Y
  DEC A
  PHA
  SEP #$20
  RTL

org $0DBB67
Link_CalculateSFXPan:
  LDA.b #$00
  RTL

; Minimal Bank $65 MM Deku Cast + Bank $30 Deku Scrub + Bank $31 Mask Salesman
incsrc "{ROOT}/Sprites/NPCs/mm_deku_cast.asm"

org $309000
incsrc "{ROOT}/Sprites/NPCs/deku_scrub.asm"

org $319000
incsrc "{ROOT}/Sprites/NPCs/mask_salesman.asm"

org $30E000
TestDeku_Prep:
  JML Sprite_DekuScrub_Prep
TestDeku_Long:
  JML Sprite_DekuScrub_Long
TestHms_Main:
  PHB : PHK : PLB
  JSL TestHms_MainInner
  PLB
  RTL

org $31E000
TestHms_MainInner:
  PHB : PHK : PLB
  JSR Sprite_MaskSalesman_Main
  PLB
  RTL

org $66FFFF
  db $00
"""
    asm_path.write_text(asm_src)
    res = subprocess.run(
        [asar, "--no-title-check", "--symbols=wla", f"--symbols-path={sym_path}", str(asm_path), str(rom_path)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        errors="replace",
    )
    if res.returncode != 0:
        shutil.rmtree(tmp, ignore_errors=True)
        raise AssertionError(f"Asar compile failed:\n{res.stdout}\n{res.stderr}")

    labels: dict[str, int] = {}
    for m in re.finditer(r"(?m)^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4}) (\S+)$", sym_path.read_text()):
        labels[m.group(3)] = int(m.group(1) + m.group(2), 16)

    so_path = tmp / "lakesnes_cpu.so"
    subprocess.run(
        [
            "cc", "-O2", "-shared", "-fPIC",
            str(lakesnes_dir / "snes/cpu.c"),
            str(lakesnes_dir / "snes/statehandler.c"),
            "-I", str(lakesnes_dir),
            "-o", str(so_path),
        ],
        check=True,
    )
    lib = C.CDLL(str(so_path))
    lib.cpu_init.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p, C.c_void_p]
    lib.cpu_init.restype = C.POINTER(tmc.Cpu)
    lib.cpu_reset.argtypes = [C.POINTER(tmc.Cpu)]
    lib.cpu_runOpcode.argtypes = [C.POINTER(tmc.Cpu)]
    lib.cpu_runOpcode.restype = C.c_int
    lib.cpu_free.argtypes = [C.POINTER(tmc.Cpu)]
    return lib, rom_path.read_bytes(), labels, tmp


class DekuQuestHarness(tmc.Harness):
    def __init__(self, lib: object, rom: bytes, labels: dict[str, int]) -> None:
        self.received_items: list[int] = []
        self.cant_pass_count = 0
        self.clobber_x_on_receive = True
        super().__init__(lib, rom, labels)
        # Un-stub real Sprite_DekuScrub_Draw & Sprite_DekuScrub_Main so real 65816 code runs!
        for real_fn in ("Sprite_DekuScrub_Draw", "Sprite_DekuScrub_Main"):
            a = self.labels.get(real_fn)
            if a in self.stubs:
                del self.stubs[a]
                self.handlers.pop(real_fn, None)
        self._register_extra_stubs()

    def _register_extra_stubs(self) -> None:
        def h_cant_pass(h):
            self.cant_pass_count += 1
            self.calls.append("Sprite_PlayerCantPassThrough")

        def h_uncond_msg(h):
            mid = ((h.cpu.y & 0xFF) << 8) | (h.cpu.a & 0xFF)
            self.msg_log.append(mid)
            self.calls.append(f"UncondMsg:${mid:04X}")

        def h_receive_item(h):
            self.received_items.append(h.cpu.y & 0xFF)
            if self.clobber_x_on_receive:
                h.cpu.x = 0x0F  # Intentionally clobber X to prove PHX/PLX safety!

        for name, fn in (
            ("Sprite_PlayerCantPassThrough", h_cant_pass),
            ("Sprite_ShowMessageUnconditional", h_uncond_msg),
            ("Link_ReceiveItem", h_receive_item),
        ):
            self.add_stub(name, fn)


class TestDekuVillageAndQuest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib, cls.rom, cls.labels, cls._tmp = _build_deku_quest_fixture()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def _h(self) -> DekuQuestHarness:
        h = DekuQuestHarness(self.lib, self.rom, self.labels)
        for slot in range(8):
            h.put(tmc.SPR_STATE + slot, 0x09)
        return h

    def test_01_mask_salesman_waits_for_talk_and_dialog_close(self) -> None:
        h = self._h()
        h.put(tmc.INDOORS, 1)
        h.put(tmc.MOD_IDX, 0x07)
        h.put(OCARINA_LEVEL, 0x01)  # Lv1 Ocarina (no Song of Healing yet)
        h.put(tmc.SPR_ACT + 2, 0x00)
        h.talk_accept = False

        # Frame 1: InquiryHandler sees Lv1 Ocarina -> GotoAction(2) HasOcarina
        h.call_jsl("TestHms_Main", x=2)
        self.assertEqual(h.get(tmc.SPR_ACT + 2), 0x02)
        self.assertEqual(h.get(OCARINA_LEVEL), 0x01)

        # Frame 2..4 (Link across the room, not talking): MUST stay in Action 2, NOT teach!
        for _ in range(3):
            h.call_jsl("TestHms_Main", x=2)
        self.assertEqual(h.get(tmc.SPR_ACT + 2), 0x02)
        self.assertEqual(h.get(OCARINA_LEVEL), 0x01)
        self.assertEqual(h.msg_log, [])

        # Now Link talks to Mask Salesman -> shows $081 and moves to Action 3 (TeachLinkSong)
        h.talk_accept = True
        h.call_jsl("TestHms_Main", x=2)
        self.assertEqual(h.msg_log, [0x0081])
        self.assertEqual(h.get(tmc.SPR_ACT + 2), 0x03)

        # While dialog box ($10 == $0E) is still open, TeachLinkSong waits cleanly
        h.put(tmc.MOD_IDX, 0x0E)
        h.call_jsl("TestHms_Main", x=2)
        self.assertEqual(h.get(OCARINA_LEVEL), 0x01)
        self.assertEqual(h.get(tmc.SPR_ACT + 2), 0x03)

        # Once dialog closes ($10 == $07), grants Song of Healing ($7EF34C=2) & SFX2.$13
        h.put(tmc.MOD_IDX, 0x07)
        h.call_jsl("TestHms_Main", x=2)
        self.assertEqual(h.get(OCARINA_LEVEL), 0x02)
        self.assertEqual(h.get(SIDEQUEST_PROG2) & 0x04, 0x04)
        self.assertEqual(h.get(SFX2_PORT), 0x13)
        self.assertEqual(h.get(tmc.SPR_ACT + 2), 0x00)

    def test_02_withering_scrub_song_in_action0_and_regalo_x_safety(self) -> None:
        h = self._h()
        h.put(tmc.AREA_IDX, 0x2D)
        h.put(tmc.SPR_SUB + 1, 0x00)
        h.call_jsl("TestDeku_Prep", x=1)
        self.assertEqual(h.get(tmc.SPR_ACT + 1), 0x00)

        # Returning from Mask Shop and playing Song of Healing immediately in Action 0!
        h.put(0x7E00FE, 0x01)  # SongFlag ($FE) = Song of Healing
        h.call_jsl("TestDeku_Long", x=1)
        self.assertEqual(h.get(0x7E00FE), 0x00)
        self.assertEqual(h.get(tmc.SPR_ACT + 1), 0x02)  # DarMascara
        self.assertEqual(h.get(SIDEQUEST_PROG) & 0x04, 0x04)
        self.assertEqual(h.get(SIDEQUEST_PROG2) & 0x10, 0x10)
        self.assertGreater(h.cant_pass_count, 0)

        # Advance DarMascara -> Regalo -> Withered while Link_ReceiveItem clobbers X=0x0F!
        h.put(SPR_TMRD + 1, 0x00)
        h.call_jsl("TestDeku_Long", x=1)
        self.assertIn(0x0141, h.msg_log)
        self.assertEqual(h.get(tmc.SPR_ACT + 1), 0x03)

        h.put(SPR_TMRD + 1, 0x00)
        h.call_jsl("TestDeku_Long", x=1)
        self.assertEqual(h.received_items, [0x11])  # Deku Mask
        self.assertEqual(h.get(DEKU_MASK_DONE), 0x01)
        self.assertEqual(h.get(tmc.SPR_ACT + 1), 0x04)  # Slot 1 updated, NOT clobbered slot 0x0F!
        self.assertEqual(h.get(tmc.SPR_ACT + 0x0F), 0x00)

        # Action 4 (Withered) keeps PlayerCantPassThrough solid
        prev_cp = h.cant_pass_count
        h.call_jsl("TestDeku_Long", x=1)
        self.assertGreater(h.cant_pass_count, prev_cp)

        # Also verify Action 1 (QuiereCuracion) stays solid & repeats $140 on talk
        h2 = self._h()
        h2.put(tmc.AREA_IDX, 0x2D)
        h2.put(tmc.SPR_SUB + 2, 0x00)
        h2.put(tmc.SPR_ACT + 2, 0x01)
        h2.talk_accept = True
        h2.call_jsl("TestDeku_Long", x=2)
        self.assertGreater(h2.cant_pass_count, 0)
        self.assertIn(0x0140, h2.msg_log)

    def test_03_ow_subtype_table_resolves_all_deku_village_archetypes(self) -> None:
        h = self._h()
        cases = (
            (44, 17, 0x03, 0),  # Deku King
            (39, 18, 0x04, 0),  # Village Butler
            (46, 19, 0x05, 0),  # Village Princess
            (20, 18, 0x06, 0),  # Citizen #1
            (8, 25, 0x06, 0),   # Citizen #2
            (45, 27, 0x06, 0),  # Citizen #3
            (16, 16, 0x07, 0),  # Merchant Scrub
            (7, 14, 0x08, 0),   # West Gate Scout (not Goal Steward)
            (18, 8, 0x08, 1),   # Canopy Perch Goal Steward (SprMiscD = 1!)
        )
        for tx, ty, exp_sub, exp_goal in cases:
            with self.subTest(tx=tx, ty=ty):
                h.put(tmc.INDOORS, 0)
                h.put(tmc.AREA_IDX, 0xA8)
                h.put(tmc.SPR_SUB + 4, 0x00)
                h.set_spr_pos(tx * 16, ty * 16, 4)
                h.call_jsl("TestDeku_Prep", x=4, dbr=0x65)
                self.assertEqual(h.get(tmc.SPR_SUB + 4), exp_sub)
                if exp_sub == 0x08:
                    self.assertEqual(h.get(tmc.SPR_MISCD + 4), exp_goal)
        self.assertEqual(h.bad_writes, [])

    def test_04_village_scrubs_human_burrow_vs_deku_popup_and_merchant_gift(self) -> None:
        h = self._h()
        h.put(tmc.INDOORS, 0)
        h.put(tmc.AREA_IDX, 0xA8)
        h.put(MAX_HP, 0x30)
        h.put(CUR_HP, 0x10)
        h.put(CUR_MP, 0x10)
        h.put16(RUPEES, 100)

        # --- Citizen ($06, SP-5 $2B): Human close -> Shy Burrow (F4); Deku close -> Pop-Up ---
        h.put(tmc.SPR_SUB + 1, 0x06)
        h.set_spr_pos(20 * 16, 18 * 16, 1)
        h.call_jsl("TestDeku_Prep", x=1, dbr=0x65)
        self.assertEqual(h.get(tmc.SPR_MISCE + 1), 0x2B)

        # Human Link stands close (16px away)
        h.put(CURRENT_MASK, 0x00)
        h.put16(tmc.LINK_X, 20 * 16 + 16)
        h.put16(tmc.LINK_Y, 18 * 16)
        h.face_dir = 2
        h.talk_accept = True
        h.call_jsl("TestDeku_Long", x=1, dbr=0x65)
        self.assertEqual(h.get(tmc.SPR_FRM + 1), 0x04)  # Shy Burrow-Down!
        self.assertIn(0x012D, h.msg_log)
        # Re-run to check F4 OAM emitted ($84 top + $94 bot + $6C shadow)
        h.talk_accept = False
        h.call_jsl("TestDeku_Long", x=1, dbr=0x65)
        oam_burrow = h.read_oam(3)
        self.assertEqual([t[2] for t in oam_burrow], [0x84, 0x94, 0x6C])
        self.assertEqual(oam_burrow[0][3], 0x2B)

        # Put on Deku Mask -> pops up cheerfully, never burrows!
        h.msg_log.clear()
        h.put(CURRENT_MASK, 0x01)
        h.put(tmc.FRAME_CTR, 0x00)
        h.talk_accept = True
        h.call_jsl("TestDeku_Long", x=1, dbr=0x65)
        self.assertIn(h.get(tmc.SPR_FRM + 1), (0x00, 0x01))
        self.assertIn(0x00C3, h.msg_log)
        self.assertGreater(h.get(tmc.SPR_TMRA + 1), 0)

        # --- Merchant ($07, SP-1 $23): Human -> Peek (F3); Deku -> one-time +20 Rupees + restore ---
        h.msg_log.clear()
        h.put(tmc.SPR_SUB + 2, 0x07)
        h.set_spr_pos(17 * 16, 15 * 16, 2)
        h.call_jsl("TestDeku_Prep", x=2, dbr=0x65)
        self.assertEqual(h.get(tmc.SPR_MISCE + 2), 0x23)

        h.put(CURRENT_MASK, 0x00)
        h.put16(tmc.LINK_X, 17 * 16 + 12)
        h.put16(tmc.LINK_Y, 15 * 16)
        h.talk_accept = True
        h.call_jsl("TestDeku_Long", x=2, dbr=0x65)
        self.assertEqual(h.get(tmc.SPR_FRM + 2), 0x03)  # Cautious Peek!
        self.assertIn(0x012D, h.msg_log)
        self.assertEqual(h.get16(RUPEES), 100)  # No gift to Human Link

        # Switch to Deku Link -> gets +20 Rupees + HP/MP refill once!
        h.msg_log.clear()
        h.put(CURRENT_MASK, 0x01)
        h.talk_accept = True
        h.call_jsl("TestDeku_Long", x=2, dbr=0x65)
        self.assertIn(0x0141, h.msg_log)
        self.assertEqual(h.get(DEKU_QUEST_FLAGS) & 0x10, 0x10)
        self.assertEqual(h.get16(RUPEES), 120)
        self.assertEqual(h.get(CUR_HP), 0x30)
        self.assertEqual(h.get(CUR_MP), 0x80)
        self.assertEqual(h.get(SFX3_PORT), 0x1B)

        # Talking again does NOT double-grant Rupees
        h.call_jsl("TestDeku_Long", x=2, dbr=0x65)
        self.assertEqual(h.get16(RUPEES), 120)
        self.assertEqual(h.bad_writes, [])

    def test_05_royal_court_butler_trial_to_king_blessing_arc(self) -> None:
        h = self._h()
        h.put(tmc.INDOORS, 0)
        h.put(tmc.AREA_IDX, 0xA8)
        h.put(tmc.VRAM_STATE, 0x01)
        h.put(MAX_HP, 0x40)
        h.put(CUR_HP, 0x18)
        h.put(CUR_MP, 0x20)
        h.put16(RUPEES, 970)  # Near cap to verify 999 clamp!

        # Prep Butler ($04), Princess ($05), Goal Steward ($08 @ 18,8), King ($03 @ 44,17)
        h.set_spr_pos(39 * 16, 18 * 16, 1)
        h.call_jsl("TestDeku_Prep", x=1, dbr=0x65)
        self.assertEqual(h.get(tmc.SPR_SUB + 1), 0x04)

        h.set_spr_pos(46 * 16, 19 * 16, 2)
        h.call_jsl("TestDeku_Prep", x=2, dbr=0x65)
        self.assertEqual(h.get(tmc.SPR_SUB + 2), 0x05)

        h.set_spr_pos(18 * 16, 8 * 16, 3)
        h.call_jsl("TestDeku_Prep", x=3, dbr=0x65)
        self.assertEqual(h.get(tmc.SPR_SUB + 3), 0x08)
        self.assertEqual(h.get(tmc.SPR_MISCD + 3), 0x01)

        h.set_spr_pos(44 * 16, 17 * 16, 4)
        h.call_jsl("TestDeku_Prep", x=4, dbr=0x65)
        self.assertEqual(h.get(tmc.SPR_SUB + 4), 0x03)

        # 1. Human Link at Butler & Princess -> cautious lines, zero quest bits set
        h.put(CURRENT_MASK, 0x00)
        h.talk_accept = True
        h.call_jsl("TestDeku_Long", x=1, dbr=0x65)
        h.call_jsl("TestDeku_Long", x=2, dbr=0x65)
        self.assertEqual(h.msg_log, [0x0080, 0x00C3])
        self.assertEqual(h.get(DEKU_QUEST_FLAGS), 0x00)

        # Verify Butler & Princess draw 5 OAM slots from Slot 0 $A6 without altering VramState
        h.put(tmc.VRAM_STATE, 0x00)
        h.put(tmc.FRAME_CTR, 0x00)
        h.talk_accept = False
        h.call_jsl("TestDeku_Long", x=1, dbr=0x65)
        self.assertEqual(h.get(tmc.VRAM_STATE), 0x00)
        self.assertEqual([t[2] for t in h.read_oam(5)], [0x04, 0x05, 0x24, 0x25, 0x6C])
        h.call_jsl("TestDeku_Long", x=2, dbr=0x65)
        self.assertEqual([t[2] for t in h.read_oam(5)], [0x07, 0x07, 0x27, 0x27, 0x6C])

        # 2. Deku Link talks to Butler -> starts Canopy Glide Trial (bit 1)
        h.msg_log.clear()
        h.put(CURRENT_MASK, 0x01)
        h.talk_accept = True
        h.call_jsl("TestDeku_Long", x=1, dbr=0x65)
        self.assertEqual(h.msg_log, [0x0140])
        self.assertEqual(h.get(DEKU_QUEST_FLAGS), 0x02)

        # 3. Deku Link talks to Princess -> warm Deku welcome ($01BA)
        h.msg_log.clear()
        h.call_jsl("TestDeku_Long", x=2, dbr=0x65)
        self.assertEqual(h.msg_log, [0x01BA])

        # 4. Deku Link talks to King before winning trial -> honored Deku guest ($01BA, bit 0)
        h.msg_log.clear()
        h.put(tmc.VRAM_STATE, 0x01)
        h.call_jsl("TestDeku_Long", x=4, dbr=0x65)
        self.assertEqual(h.msg_log, [0x01BA])
        self.assertEqual(h.get(DEKU_QUEST_FLAGS), 0x03)
        self.assertEqual(h.get16(RUPEES), 970)

        # 5. Deku Link glides to Canopy Perch & talks to Goal Steward -> latches TrialWon (bit 2)
        h.msg_log.clear()
        h.call_jsl("TestDeku_Long", x=3, dbr=0x65)
        self.assertEqual(h.msg_log, [0x0141])
        self.assertEqual(h.get(DEKU_QUEST_FLAGS) & 0x06, 0x06)
        self.assertEqual(h.get(SFX3_PORT), 0x1B)

        # 6. Butler now celebrates ($01B9) and directs Link to King
        h.msg_log.clear()
        h.call_jsl("TestDeku_Long", x=1, dbr=0x65)
        self.assertEqual(h.msg_log, [0x01B9])

        # 7. Deku King bestows Royal Blessing ($0141, bit 3, +50 Rupees clamped to 999, full HP/MP, SFX $29)
        h.msg_log.clear()
        h.call_jsl("TestDeku_Long", x=4, dbr=0x65)
        self.assertEqual(h.msg_log, [0x0141])
        self.assertEqual(h.get(DEKU_QUEST_FLAGS) & 0x0F, 0x0F)
        self.assertEqual(h.get16(RUPEES), 999)  # 970 + 50 clamped to 999
        self.assertEqual(h.get(CUR_HP), 0x40)
        self.assertEqual(h.get(CUR_MP), 0x80)
        self.assertEqual(h.get(SFX3_PORT), 0x29)

        # 8. Repeat King talk does not re-grant rupees or fanfare
        h.put(SFX3_PORT, 0x00)
        h.put16(RUPEES, 500)
        h.call_jsl("TestDeku_Long", x=4, dbr=0x65)
        self.assertEqual(h.get16(RUPEES), 500)
        self.assertEqual(h.get(SFX3_PORT), 0x00)
        self.assertEqual(h.bad_writes, [])

    def test_06_sheet_2b_packer_avoids_asm_banks_62_63_and_5d(self) -> None:
        """RETRO Change I regression guard: Sheet $2B packs into ASM-unowned Bank $5C high tail,
        never ASM-owned Bank $62 (minish_shrine_pots/ship_c3), Bank $63 (kits), or Bank $5D (OOSG)."""
        sys.path.insert(0, str(ROOT / "Scripts/Proposals"))
        import apply_lane_b_deku_swamp_20261121 as lane_b

        start = lane_b.SHEET_2B_PACK_PC_START
        end = lane_b.SHEET_2B_PACK_PC_END
        self.assertEqual(start, 0x2E7000)
        self.assertEqual(end, 0x2E8000)
        # Strictly outside Bank $5D (0x2E8000..0x2F0000), Bank $62 (0x310000..0x318000), Bank $63 (0x318000..0x320000)
        for forbidden_lo, forbidden_hi in ((0x2E8000, 0x2F0000), (0x310000, 0x318000), (0x318000, 0x320000)):
            self.assertTrue(end <= forbidden_lo or start >= forbidden_hi)

    def test_07_deku_village_roster_excludes_river_zora(self) -> None:
        """Scawful 2026-11-22 ruling: drop $34 River Zora from SW $A8/$A9 Deku Village roster."""
        src = (ROOT / "Scripts/Proposals/apply_lane_b_deku_swamp_20261121.py").read_text()
        self.assertNotIn('"sid": 0x34', src)
        asm = (ROOT / "Sprites/NPCs/mm_deku_cast.asm").read_text()
        self.assertNotIn("db $A8, 28, 16, $00", asm)
        self.assertNotIn("db $A8, 26, 11, $01", asm)

    def test_08_deku_village_draw_routines_preserve_gamemode_dp10_to_13(self) -> None:
        """Regression guard for Retroid Deku Village crash: NO draw routine in mm_deku_cast.asm
        may write outside ALTTP scratch DP ($00..$0F) into $10 GAMEMODE / $11 SUBMODULE /
        $12 NMIDONE / $13 INIDISPQ!"""
        h = self._h()
        h.put(tmc.VRAM_STATE, 0x01)
        h.put(tmc.INDOORS, 0x00)
        h.put(tmc.AREA_IDX, 0xA8)
        h.put16(0x7E00E2, 0x0000)
        h.put16(0x7E00E8, 0x0000)
        sentinels = {0x10: 0x09, 0x11: 0x00, 0x12: 0x01, 0x13: 0x0F}

        # Test all Deku Cast subtypes ($03 King, $04 Butler, $05 Princess, $06..$08 Scrubs Stand & Poses 1..5)
        for sub, frame, facing in (
            (0x03, 0, 2), (0x03, 1, 0),
            (0x04, 0, 2), (0x04, 1, 2),
            (0x05, 0, 2), (0x05, 1, 2),
            (0x06, 0, 2), (0x06, 1, 0), (0x07, 3, 2), (0x08, 5, 0),
        ):
            for dp, val in sentinels.items():
                h.put(0x7E0000 + dp, val)
            slot = 2
            h.put(0x7E0DD0 + slot, 0x09)
            h.put(0x7E0E20 + slot, 0xA0)
            h.put(tmc.SPR_SUB + slot, sub)
            h.set_spr_pos(0x0080, 0x0070, slot)
            h.call_jsl("MMDekuCast_Prep_Long", x=slot, dbr=0x65)
            h.put(0x7E0DC0 + slot, frame)
            h.put(0x7E0DE0 + slot, facing)
            h.call_jsl("MMDekuCast_Long", x=slot, dbr=0x65)
            for dp, val in sentinels.items():
                self.assertEqual(
                    h.get(0x7E0000 + dp), val,
                    f"Deku subtype ${sub:02X} frame={frame} facing={facing} clobbered DP ${dp:02X}!",
                )

        # Also test River Zora ($34) Walk, Mouth-Open Talk, and Swim!
        for sub, frame, facing, talk in ((0x00, 0, 2, 0), (0x00, 1, 0, 0), (0x00, 0, 2, 4), (0x01, 1, 2, 0)):
            for dp, val in sentinels.items():
                h.put(0x7E0000 + dp, val)
            slot = 3
            h.put(0x7E0DD0 + slot, 0x09)
            h.put(0x7E0E20 + slot, 0x34)
            h.put(tmc.SPR_SUB + slot, sub)
            h.set_spr_pos(0x0080, 0x0070, slot)
            h.call_jsl("RiverZora_Prep_Long", x=slot, dbr=0x65)
            h.put(0x7E0DC0 + slot, frame)
            h.put(0x7E0DE0 + slot, facing)
            h.put(0x7E0EB0 + slot, talk)
            h.put(0x7E001A, 0x04)
            h.call_jsl("RiverZora_Long", x=slot, dbr=0x65)
            for dp, val in sentinels.items():
                self.assertEqual(
                    h.get(0x7E0000 + dp), val,
                    f"RiverZora sub=${sub:02X} frame={frame} facing={facing} talk={talk} clobbered DP ${dp:02X}!",
                )
        self.assertEqual(h.bad_writes, [])


if __name__ == "__main__":
    unittest.main()
