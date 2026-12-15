#!/usr/bin/env python3
"""Compiled 65816 LakeSNES verification for Sky Elevation fixes, Deliverable 3
(Loomi & Wind Tribe NPC progression + 4F rescue + Tempest Harp ceremony), and
Deliverable 4 (OW $87 Ent 0x29 Tempest Harp gate + Farore reaction beat).
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))

from _lakesnes_cache import find_lakesnes, load_lakesnes_lib
from d4_compiled_fight_check import Cpu, Fixture

# Direct WRAM / SRAM mirror addresses (matching Core/sram.asm & Core/symbols.asm)
SKY_QUEST_FLAGS = 0x7EF484
CRYSTALS = 0x7EF37A
TEMPEST_HARP_OWNED = 0x7EF45D
ROCS_CAPE_OWNED = 0x7EF34D
ROCS_CAPE_TIMER = 0x7FF3FA
ROCS_CAPE_STATE = 0x7FF3FC
INTRO_DONE_7EF300 = 0x7EF300
SPR_SUBTYPE = 0x7E0E30
SPR_MISC_D = 0x7E0E90

ELEV_FLAGS = 0x7F5FB3
ELEV_UPDRAFT_Z = 0x7F5FB4
ELEV_LAYER_GRACE = 0x7F5FB5
ELEV_SHAFT_DST_ROOM = 0x7F5FB6
ELEV_SHAFT_DST_X = 0x7F5FB8
ELEV_SHAFT_DST_Y = 0x7F5FB9
ELEV_SHAFT_DST_EE = 0x7F5FBA

GATE_SHATTER_TMR = 0x7ECFEE
GATE_BEAT_PENDING = 0x7ECFEF
GATE_CEREMONY_TMR = 0x7ECFF0
TEMPEST_STATE = 0x7F5FD1

# Test instrumentation scratch in tail unused $7F5FE0..$7F5FEF
TEST_CAPE_ELIGIBLE = 0x7F5FE0
TEST_B5DC_COUNT = 0x7F5FE1
TEST_SOLICIT_LO = 0x7F5FE2
TEST_SOLICIT_HI = 0x7F5FE3
TEST_SOLICIT_COUNT = 0x7F5FE4
TEST_SOLICIT_ALLOW = 0x7F5FE5
TEST_UNCOND_LO = 0x7F5FE6
TEST_UNCOND_HI = 0x7F5FE7
TEST_UNCOND_COUNT = 0x7F5FE8
TEST_OAM_ALLOC_COUNT = 0x7F5FE9
TEST_OAM_LAST_BYTES = 0x7F5FEA
TEST_OOSR2_COUNT = 0x7F5FEB
TEST_CAPE_CLEAR_COUNT = 0x7F5FEC
TEST_FORBID_COUNT = 0x7F5FED
TEST_CAPE_IS_ACTIVE = 0x7F5FEE
TEST_CAPE_BOOST_COUNT = 0x7F5FEF


def _assemble(folder: Path) -> tuple[bytes, dict[str, int]]:
    image = bytearray(0x400000)

    # UnderworldSyncBG1and2Scroll ($02:BB7B -> PC 0x013B7B):
    image[0x013B7B:0x013B88] = bytes.fromhex("C220A5E285E0A5E885E6E22060")
    # $02:8EC3 -> PC 0x010EC3 (Hera check + DEC $A4 + PlayBlip head):
    image[0x010EC3:0x010ECE] = bytes.fromhex("C9A7F011C6A4A9018DA004")
    # $07:8867 -> PC 0x038867:
    image[0x038867:0x03886F] = bytes.fromhex("A901855DA904855E")
    # $07:9427 -> PC 0x039427:
    image[0x039427:0x03942B] = bytes.fromhex("64506446")
    # $07:9520 -> PC 0x039520:
    image[0x039520:0x039527] = bytes.fromhex("8B4BAB228EA10D")
    # $09:87A0 -> PC 0x0487A0:
    image[0x0487A0:0x0487A4] = bytes.fromhex("22EDD400")
    # $07:D998 -> PC 0x03D998:
    image[0x03D998:0x03D9A0] = bytes.fromhex("54DC54DC54DC54DC")

    # Overworld/entrances.asm ($02:EEF7 -> PC 0x016EF7, $1B:C954/$1B:C95B -> PC 0x0DC954/0x0DC95B)
    image[0x016EF7:0x016EFE] = bytes.fromhex("A9A40D9F00207E")
    image[0x016F1A:0x016F1E] = bytes.fromhex("9F02207E")
    image[0x016F26:0x016F29] = bytes.fromhex("9C9606")
    image[0x0DC954:0x0DC957] = bytes.fromhex("A9A40D")
    image[0x0DC95B:0x0DC95E] = bytes.fromhex("A9A60D")

    # Map16 definitions at $3D8000 (PC 0x1E8000):
    def set_tile16(tid: int, bl: int, br: int) -> None:
        base = 0x1E8000 + tid * 8
        image[base + 4 : base + 6] = bl.to_bytes(2, "little")
        image[base + 6 : base + 8] = br.to_bytes(2, "little")

    set_tile16(0x25F, 0x0114, 0x0109)  # OW $87 Ent 0x29 left
    set_tile16(0x264, 0x0109, 0x0114)  # OW $87 Ent 0x29 right
    set_tile16(0xD87, 0x00BE, 0x00BF)  # OW $84 Loomi Temple left
    set_tile16(0xD88, 0x00BF, 0x00BE)  # OW $84 Loomi Temple right

    # Vanilla entrance tables at $1B:B96F / $1B:BA71 / $1B:BB73
    def set_ent(row: int, ow: int, mpos: int, eid: int) -> None:
        image[0x0DB96F + row * 2 : 0x0DB96F + row * 2 + 2] = ow.to_bytes(2, "little")
        image[0x0DBA71 + row * 2 : 0x0DBA71 + row * 2 + 2] = mpos.to_bytes(2, "little")
        image[0x0DBB73 + row] = eid

    set_ent(98, 0x0087, 0x049E, 0x29)
    set_ent(127, 0x0084, 0x039E, 0x87)

    rom_path = folder / "sky_prog_gate.sfc"
    rom_path.write_bytes(image)
    (folder / "Data").symlink_to(ROOT / "Data")

    asm = folder / "sky_prog_gate.asm"
    asm.write_text(f"""lorom
incsrc "{ROOT / 'Util/macros.asm'}"
incsrc "{ROOT / 'Core/structs.asm'}"
incsrc "{ROOT / 'Core/ram.asm'}"

!DISABLE_DUNGEON = 0
!DISABLE_ITEMS = 0
!DISABLE_SPRITES = 0
!SPECIAL_OVERWORLD_NATIVE = 0
!SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 0
!ENABLE_SKY_OVERWORLD_ROUTE = 1
!ENABLE_D3_PRISON_SEQUENCE = 0
!ENABLE_HORSE_FORM = 0
!ENABLE_D8_FARORE_GRAPHICS = 0
!D8Farore_Subtype = $D8

namespace Oracle
{{
incsrc "{ROOT / 'Core/link.asm'}"
incsrc "{ROOT / 'Core/sram.asm'}"
incsrc "{ROOT / 'Core/symbols.asm'}"
incsrc "{ROOT / 'Core/sprite_macros.asm'}"
incsrc "{ROOT / 'Sprites/sprite_registry_ids.asm'}"

!ROCS_CAPE_BOOST_FRAMES = 52
InCutScene             = $7EF303
NewSprRoutinesLong     = $308000
NewSprPrepRoutinesLong = $308800
NewMainSprFunction     = $309000
NewSprPrepFunction     = $309010
RocsCape_Bank65End     = $65EB00
D6HubGate_PitRule      = $0794B0

TEST_CAPE_ELIGIBLE    = $7F5FE0
TEST_B5DC_COUNT       = $7F5FE1
TEST_SOLICIT_LO       = $7F5FE2
TEST_SOLICIT_HI       = $7F5FE3
TEST_SOLICIT_COUNT    = $7F5FE4
TEST_SOLICIT_ALLOW    = $7F5FE5
TEST_UNCOND_LO        = $7F5FE6
TEST_UNCOND_HI        = $7F5FE7
TEST_UNCOND_COUNT     = $7F5FE8
TEST_OAM_ALLOC_COUNT  = $7F5FE9
TEST_OAM_LAST_BYTES   = $7F5FEA
TEST_OOSR2_COUNT      = $7F5FEB
TEST_CAPE_CLEAR_COUNT = $7F5FEC
TEST_FORBID_COUNT     = $7F5FED
TEST_CAPE_IS_ACTIVE   = $7F5FEE
TEST_CAPE_BOOST_COUNT = $7F5FEF

Sprite_CheckActive    = $069100
Sprite_MoveVert       = $069120

; Vanilla & shared external stubs
org $008781 : RTL
org $00D4ED : RTL
org $00FC41 : RTL ; Sprite_LoadGfxProperties
org $06EA12 : RTL ; Sprite_ApplySpeedTowardsPlayer
org $0794B0 : RTL ; D6HubGate_PitRule
org $02B5DC
  PHP : SEP #$20
  LDA.l TEST_B5DC_COUNT : INC A : STA.l TEST_B5DC_COUNT
  LDA.b $A9 : ASL A : ORA.b $AA : STA.b $A6
  PLP : RTL

org $05E1A7
  PHP : SEP #$20
  PHA
  STA.l TEST_SOLICIT_LO
  TYA : STA.l TEST_SOLICIT_HI
  LDA.l TEST_SOLICIT_COUNT : INC A : STA.l TEST_SOLICIT_COUNT
  LDA.l TEST_SOLICIT_ALLOW : BEQ .deny
    LDA.b #$0E : STA.b $10
    PLA : PLP : SEC : RTL
.deny
  PLA : PLP : CLC : RTL

org $05E219
  PHP : SEP #$20
  STA.l TEST_UNCOND_LO
  TYA : STA.l TEST_UNCOND_HI
  LDA.l TEST_UNCOND_COUNT : INC A : STA.l TEST_UNCOND_COUNT
  PLP : RTL

org $069100 : SEC : RTL
org $069120 : RTL

org $069140
Stub_PrepOamCoord:
  LDA.b #$40 : STA.b $00 : STA.b $02
  CLC : RTL
Stub_OamAllocDefer:
  RTL
Stub_DrawShadow:
  RTL
Stub_DrawShadowCustom:
  RTL
Stub_DirectionToFacePlayer:
  LDY.b #$03 : RTL ; player north of the trailing actor
Stub_PlayerCantPassThrough:
  RTL

org $06DC5C : JML Stub_DrawShadowCustom
org $06E416 : JML Stub_PrepOamCoord
org $06F864 : JML Stub_OamAllocDefer
org $06DC54 : JML Stub_DrawShadow
org $06EAA0 : JML Stub_DirectionToFacePlayer
org $06EB30 : JML Stub_DirectionToFacePlayer
org $1EF4F3 : JML Stub_PlayerCantPassThrough
org $0DA18E : RTL

org $0DBA88
  PHP : SEP #$20
  STA.l TEST_OAM_LAST_BYTES
  LDA.l TEST_OAM_ALLOC_COUNT : INC A : STA.l TEST_OAM_ALLOC_COUNT
  REP #$20
  LDA.w #$0800 : STA.b $90
  LDA.w #$0A20 : STA.b $92
  PLP : RTL

org $0EDD40 : RTL
org $0FFDAA
  PHP : SEP #$20
  LDA.l TEST_FORBID_COUNT : INC A : STA.l TEST_FORBID_COUNT
  PLP : RTL
org $1BC983 : RTL

org $33F000
SkyRoom_BlankOrPipe:
  LDA.w #$1D00 : RTL
SkyRoom_CliffRemap:
  dw $0000
SkyRoom_Clouds:
  dw $0000, $0000
SkyRoom_CloudsEnd:

org $6C8000
OOSR2_WriteRoomFlags:
  PHP : SEP #$20
  LDA.l TEST_OOSR2_COUNT : INC A : STA.l TEST_OOSR2_COUNT
  PLP : RTL

org $2B9500
ItemReceipt_KeepGoldstar:
  LDA.b #$01 : STA.b [$00] : RTL

; Cross-module stubs required by Overworld/entrances.asm, sky_wind_tribe.asm, and sky_elevation.asm
SeaZoraCast_Bank67End = $679600
org $34F000
SeaZoraRegion_DoorCell:
  CLC : RTL
TravelDest_VisitZoraApproach:
  RTL
; The Castle/Keep gate chain allows the Sky entrances exercised here.
OverworldEntrance_GateAllowed:
  SEC : RTL
Sprite_SeaUrchin_Long:
Sprite_SeaUrchin_Prep:
Sprite_RotatingTrack_Long:
Sprite_RotatingTrack_Prep:
Sprite_LeverSwitch_Long:
Sprite_LeverSwitch_Prep:
  RTL

; Include target modules in same logical order as Oracle_main.asm
org $70E000
incsrc "{ROOT / 'Dungeons/sky_d8_gate.asm'}"

org $349500
incsrc "{ROOT / 'Overworld/entrances.asm'}"
incsrc "{ROOT / 'Overworld/door_pattern_lookup.asm'}"

org $328000
Sprite_HyruleDream_Draw:
  RTS
Sprite_HyruleDream_Main:
  RTS
Sprite_HyruleDream_Prep:
  RTS
incsrc "{ROOT / 'Sprites/NPCs/sky_loomi.asm'}"
incsrc "{ROOT / 'Sprites/NPCs/sky_wind_tribe.asm'}"
incsrc "{ROOT / 'Sprites/NPCs/farore.asm'}"
incsrc "{ROOT / 'Sprites/NPCs/farore_sky_follow.asm'}"
assert pc() <= $330000

org $65E000
RocsCape_ContextEligible_Near:
  LDA.l TEST_CAPE_ELIGIBLE : BEQ .no
    SEC : RTS
.no
  CLC : RTS
RocsCape_ContextEligible_Long:
  LDA.l TEST_CAPE_ELIGIBLE : BEQ .no
    SEC : RTL
.no
  CLC : RTL
RocsCape_IsActive:
  LDA.l TEST_CAPE_IS_ACTIVE : BEQ .no
    SEC : RTL
.no
  CLC : RTL
RocsCape_ApplyUpdraftBoost:
  PHA
  LDA.l TEST_CAPE_BOOST_COUNT : INC A : STA.l TEST_CAPE_BOOST_COUNT
  PLA : RTL
RocsCape_Clear:
  PHA
  LDA.l TEST_CAPE_CLEAR_COUNT : INC A : STA.l TEST_CAPE_CLEAR_COUNT
  PLA : RTL

incsrc "{ROOT / 'Dungeons/sky_elevation.asm'}"

; Driver entrypoints at $7D8000 (JSL target -> _Done)
org $7D8000
Drive_TriggerUpdraft:
  SEP #$30
  JSL SkyElev_Tramp_Updraft
Drive_TriggerUpdraft_Done:
  NOP

Drive_TryAscentShaft:
  SEP #$30
  JSL SkyElev_Tramp_Ascent
Drive_TryAscentShaft_Done:
  NOP

Drive_LandingFromShaft:
  SEP #$30
  JSL SkyElev_LandingFromShaft
Drive_LandingFromShaft_Done:
  NOP

Drive_ItemReceiptUpgrade:
  JSL RocsCape_ItemReceiptUpgrade
Drive_ItemReceiptUpgrade_Done:
  NOP

Drive_ItemReceiptGfx:
  SEP #$30
  JSL RocsCape_ItemReceiptGfx
Drive_ItemReceiptGfx_Done:
  NOP

Drive_LoomiPrep:
  SEP #$30
  JSL Sprite_Loomi_Prep
Drive_LoomiPrep_Done:
  NOP

Drive_LoomiLong:
  SEP #$30
  JSL Sprite_Loomi_Long
Drive_LoomiLong_Done:
  NOP

Drive_WindTribePrep:
  SEP #$30
  JSL Sprite_WindTribe_Prep
Drive_WindTribePrep_Done:
  NOP

Drive_WindTribeLong:
  SEP #$30
  JSL Sprite_WindTribe_Long
Drive_WindTribeLong_Done:
  NOP

Drive_FarorePrep:
  SEP #$30
  JSL Sprite_Farore_Prep
Drive_FarorePrep_Done:
  NOP

Drive_FaroreLong:
  SEP #$30
  JSL Sprite_Farore_Long
Drive_FaroreLong_Done:
  NOP

Drive_UseEntrance:
  SEP #$30
  JSL Overworld_UseEntranceEntry
Drive_UseEntrance_Done:
  NOP

Drive_GateRenderOam:
  SEP #$30
  JSL SkyD8Gate_RenderOam
Drive_GateRenderOam_Done:
  NOP

Drive_GateOnTempestStrike:
  SEP #$30
  JSL SkyD8Gate_OnTempestStrike
Drive_GateOnTempestStrike_Done:
  NOP

Drive_GateFrameTick:
  SEP #$30
  JSL SkyD8Gate_FrameTick
Drive_GateFrameTick_Done:
  NOP

Drive_QuestGetStage:
  SEP #$30
  JSL SkyQuest_GetStage
Drive_QuestGetStage_Done:
  NOP

org $58EF00
SkyElev_Tramp_Updraft:
  JSR SkyElev_TriggerUpdraft_Near
  RTL
SkyElev_Tramp_Ascent:
  JSR SkyElev_TryAscentShaft_Near
  RTL
}}
""", encoding="utf-8")

    sym_path = folder / "sky_prog_gate.sym"
    res = subprocess.run(
        ["asar", "--no-title-check", "--symbols=wla", f"--symbols-path={sym_path}", str(asm), str(rom_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"asar failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")

    syms: dict[str, int] = {}
    in_labels = False
    for line in sym_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s == "[labels]":
            in_labels = True
            continue
        if s.startswith("["):
            in_labels = False
            continue
        if in_labels and ":" in s:
            loc, name = s.split(None, 1)
            bank, off = loc.split(":")
            syms[name] = (int(bank, 16) << 16) | int(off, 16)
    return rom_path.read_bytes(), syms


class SkyGateRig(Fixture):
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)

    def read(self, a: int) -> int:
        bank = (a >> 16) & 0xFF
        lo = a & 0xFFFF
        if bank == 0x7E:
            return self.ram[lo]
        if bank == 0x7F:
            return self.ram[0x10000 + lo] if lo < 0x10000 else 0
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return self.ram[lo]
        if a & 0x8000:
            pc = ((a >> 16) & 0x7F) * 0x8000 + (a & 0x7FFF)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def write(self, a: int, v: int) -> None:
        bank = (a >> 16) & 0xFF
        lo = a & 0xFFFF
        if bank == 0x7E:
            self.ram[lo] = v & 0xFF
            return
        if bank == 0x7F:
            if lo < 0x10000:
                self.ram[0x10000 + lo] = v & 0xFF
            return
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            self.ram[lo] = v & 0xFF

    def read16(self, a: int) -> int:
        return self.read(a) | (self.read(a + 1) << 8)

    def write16(self, a: int, v: int) -> None:
        self.write(a, v & 0xFF)
        self.write(a + 1, (v >> 8) & 0xFF)

    def run_proc(
        self,
        label: str,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        m8: bool = True,
        x8: bool = True,
        db: int = 0x00,
        max_steps: int = 50000,
    ) -> Cpu:
        key = label if label in self.labels else f"Oracle_{label}"
        done_key = f"{label}_Done" if f"{label}_Done" in self.labels else f"Oracle_{label}_Done"
        entry = self.labels[key] & 0xFFFFFF
        done_addr = self.labels[done_key] & 0xFFFFFF
        self.cpu.k = (entry >> 16) & 0xFF
        self.cpu.pc = entry & 0xFFFF
        self.cpu.a = a & 0xFFFF
        self.cpu.x = x & 0xFFFF
        self.cpu.y = y & 0xFFFF
        self.cpu.mf = m8
        self.cpu.xf = x8
        self.cpu.nf = False
        self.cpu.zf = False
        self.cpu.cf = False
        self.cpu.vf = False
        self.cpu.db = db & 0xFF
        self.cpu.dp = 0
        self.cpu.sp = 0x01FF
        self.cpu.e = False
        self.cpu.stopped = False
        for _ in range(max_steps):
            pc24 = ((self.cpu.k & 0xFF) << 16) | (self.cpu.pc & 0xFFFF)
            if pc24 == done_addr:
                return self.cpu
            self.lib.cpu_runOpcode(self.p)
        pc24 = ((self.cpu.k & 0xFF) << 16) | (self.cpu.pc & 0xFFFF)
        raise AssertionError(f"{label} did not stop at {done_addr:#x}; last pc={pc24:#x}")


class TestSkyProgressionAndGate(unittest.TestCase):
    lib = None
    rom: bytes = b""
    syms: dict[str, int] = {}
    _tmp: tempfile.TemporaryDirectory[str] | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if find_lakesnes() is None:
            raise unittest.SkipTest("liblakesnes not found")
        cls.lib = load_lakesnes_lib()
        cls._tmp = tempfile.TemporaryDirectory()
        cls.rom, cls.syms = _assemble(Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def _new_fx(self) -> SkyGateRig:
        return SkyGateRig(self.lib, self.rom, self.syms)

    def test_01_elevation_updraft_requires_rocs_cape_context_eligibility(self) -> None:
        fix = self._new_fx()
        fix.write(TEST_CAPE_ELIGIBLE, 0)
        fix.write(0x7E005D, 0x00)
        fix.run_proc("Drive_TriggerUpdraft")
        self.assertEqual(fix.read(ELEV_FLAGS) & 0x01, 0)
        self.assertEqual(fix.read(ELEV_UPDRAFT_Z), 0)
        self.assertEqual(fix.read(0x7E005D), 0x00)

        fix.write(TEST_CAPE_ELIGIBLE, 1)
        fix.run_proc("Drive_TriggerUpdraft")
        self.assertEqual(fix.read(ELEV_FLAGS) & 0x01, 0x01)
        self.assertEqual(fix.read(ELEV_UPDRAFT_Z), 0x12)
        self.assertEqual(fix.read(0x7E0024), 0x06)
        self.assertEqual(fix.read(ROCS_CAPE_STATE), 0x0A)
        self.assertEqual(fix.read(ROCS_CAPE_TIMER), 52)
        self.assertEqual(fix.read(0x7E005D), 0x02)

    def test_02_elevation_ascent_table_coord_match_and_013f_vent_unlock(self) -> None:
        fix = self._new_fx()
        fix.write(0x7E0010, 0x07)
        fix.write(ROCS_CAPE_OWNED, 0x02)
        fix.write16(0x7E00A0, 0x013B)
        fix.write16(0x7E0022, 0x16A0)
        fix.write16(0x7E0020, 0x26A0)
        fix.run_proc("Drive_TryAscentShaft")
        self.assertEqual(fix.read(0x7E0011), 0x00)
        self.assertEqual(fix.read16(0x7E00A0), 0x013B)

        fix.write16(0x7E0022, 0x1600 + 49 * 8 - 8)
        fix.write16(0x7E0020, 0x2600 + 15 * 8 - 16)
        fix.run_proc("Drive_TryAscentShaft")
        self.assertEqual(fix.read(0x7E0011), 0x07)
        self.assertEqual(fix.read16(0x7E00A0), 0x013F)
        self.assertEqual(fix.read16(ELEV_SHAFT_DST_ROOM), 0x013F)
        self.assertEqual(fix.read(ELEV_SHAFT_DST_X), 12)
        self.assertEqual(fix.read(ELEV_SHAFT_DST_Y), 48)
        self.assertEqual(fix.read(ELEV_SHAFT_DST_EE), 0)

        # $013F return vent (49, 19) locked until !SkyQuest_Rescued4F
        fix.write(0x7E0011, 0x00)
        fix.write(ELEV_FLAGS, 0x00)
        fix.write(SKY_QUEST_FLAGS, 0x00)
        fix.write16(0x7E00A0, 0x013F)
        fix.write16(0x7E0022, 0x1E00 + 49 * 8 - 8)
        fix.write16(0x7E0020, 0x2600 + 19 * 8 - 16)
        fix.run_proc("Drive_TryAscentShaft")
        self.assertEqual(fix.read(0x7E0011), 0x00)
        self.assertEqual(fix.read16(0x7E00A0), 0x013F)

        fix.write(SKY_QUEST_FLAGS, 0x01)
        fix.run_proc("Drive_TryAscentShaft")
        self.assertEqual(fix.read(0x7E0011), 0x07)
        self.assertEqual(fix.read16(0x7E00A0), 0x00F7)
        self.assertEqual(fix.read16(ELEV_SHAFT_DST_ROOM), 0x00F7)
        self.assertEqual(fix.read(ELEV_SHAFT_DST_X), 15)
        self.assertEqual(fix.read(ELEV_SHAFT_DST_Y), 42)

    def test_03_elevation_cross_quadrant_e1_landing_camera_snap(self) -> None:
        fix = self._new_fx()
        fix.write(ELEV_FLAGS, 0x04)
        fix.write16(0x7E00A0, 0x013F)
        fix.write(ELEV_SHAFT_DST_X, 12)
        fix.write(ELEV_SHAFT_DST_Y, 48)
        fix.write(ELEV_SHAFT_DST_EE, 0)
        fix.run_proc("Drive_LandingFromShaft")
        self.assertEqual(fix.read(0x7E00A9), 0)
        self.assertEqual(fix.read(0x7E00AA), 2)
        self.assertEqual(fix.read16(0x7E0022), 0x1E60)
        self.assertEqual(fix.read16(0x7E0020), 0x2780)
        self.assertEqual(fix.read16(0x7E00E2), 0x1E00)
        self.assertEqual(fix.read16(0x7E00E8), 0x2710)
        self.assertEqual(fix.read16(0x7E060C), 0x1E00)
        self.assertEqual(fix.read16(0x7E060E), 0x1F00)
        self.assertEqual(fix.read16(0x7E0600), 0x2700)
        self.assertEqual(fix.read16(0x7E0602), 0x2600)
        self.assertEqual(fix.read16(0x7E0604), 0x2710)
        self.assertEqual(fix.read(0x7E0011), 0x00)
        self.assertGreaterEqual(fix.read(TEST_B5DC_COUNT), 1)

    def test_04_rocs_cape_sp2_receipt_art_and_upgrade(self) -> None:
        receipt_bin = (ROOT / "Data/graphics/item_receipts/rocs_cape.4bpp").read_bytes()
        self.assertEqual(len(receipt_bin), 128)
        fix = self._new_fx()
        fix.write16(0x7E00A0, 0x012E)
        fix.write(ROCS_CAPE_OWNED, 0x00)
        fix.write16(0x7E0000, 0xF34D)
        fix.write(0x7E0002, 0x7E)
        fix.run_proc("Drive_ItemReceiptUpgrade", a=0x01, y=0x21)
        self.assertEqual(fix.read(ROCS_CAPE_OWNED), 0x02)

        fix.write(0x7E02D8, 0x21)
        fix.run_proc("Drive_ItemReceiptGfx")
        copied = bytes(fix.read(0x7EBD40 + i) for i in range(128))
        self.assertEqual(copied, receipt_bin)

    def test_05_loomi_wind_tribe_allowed_locations_and_prep_rosters(self) -> None:
        fix = self._new_fx()
        fix.write(0x7E001B, 0x01)
        fix.write16(0x7E00A0, 0x0001)
        fix.write(0x7E0DD0, 0x09)
        fix.run_proc("Drive_LoomiPrep", x=0x00)
        self.assertEqual(fix.read(0x7E0DD0), 0x00)

        fix.write16(0x7E00A0, 0x013F)
        fix.write(0x7E0D10, 0x80)
        fix.write(0x7E0D30, 0x01)
        fix.write(0x7E0D00, 0x60)
        fix.write(0x7E0D20, 0x00)
        fix.write(0x7E0DD0, 0x09)
        fix.write(SPR_SUBTYPE, 0x00)
        fix.write(SKY_QUEST_FLAGS, 0x00)
        fix.run_proc("Drive_LoomiPrep", x=0x00)
        self.assertEqual(fix.read(0x7E0DD0), 0x09)
        self.assertEqual(fix.read(SPR_SUBTYPE), 0x00)

        fix.write(SKY_QUEST_FLAGS, 0x01)
        fix.write(0x7E0DD0, 0x09)
        fix.write(SPR_SUBTYPE, 0x00)
        fix.run_proc("Drive_LoomiPrep", x=0x00)
        self.assertEqual(fix.read(0x7E0DD0), 0x00)

        # $0129 Elder Gentari (15, 6) -> $07; Emissary (12, 8) hidden pre-rescue
        fix.write16(0x7E00A0, 0x0129)
        fix.write(0x7E0D10, 0xF0)
        fix.write(0x7E0D30, 0x00)
        fix.write(0x7E0D00, 0x60)
        fix.write(0x7E0D20, 0x00)
        fix.write(0x7E0DD0, 0x09)
        fix.write(SPR_SUBTYPE, 0x00)
        fix.write(SKY_QUEST_FLAGS, 0x00)
        fix.run_proc("Drive_LoomiPrep", x=0x00)
        self.assertEqual(fix.read(0x7E0DD0), 0x09)
        self.assertEqual(fix.read(SPR_SUBTYPE), 0x07)

        fix.write(0x7E0D10, 0xC0)
        fix.write(0x7E0D00, 0x80)
        fix.write(0x7E0DD0, 0x09)
        fix.write(SPR_SUBTYPE, 0x00)
        fix.run_proc("Drive_LoomiPrep", x=0x00)
        self.assertEqual(fix.read(0x7E0DD0), 0x00)

        fix.write(SKY_QUEST_FLAGS, 0x01)
        fix.write(0x7E0DD0, 0x09)
        fix.write(SPR_SUBTYPE, 0x00)
        fix.run_proc("Drive_LoomiPrep", x=0x00)
        self.assertEqual(fix.read(0x7E0DD0), 0x09)
        self.assertEqual(fix.read(SPR_SUBTYPE), 0x00)

        fix.write16(0x7E00A0, 0x013F)
        fix.write(0x7E0DD0, 0x09)
        fix.write(SPR_SUBTYPE, 0x01)
        fix.run_proc("Drive_WindTribePrep", x=0x00)
        self.assertEqual(fix.read(0x7E0DD0), 0x09)

    def test_06_4f_rescue_and_129_harp_ceremony_and_wind_tribe_states(self) -> None:
        fix = self._new_fx()
        fix.write(0x7E001B, 0x01)
        fix.write(TEST_SOLICIT_ALLOW, 0x01)

        fix.write16(0x7E00A0, 0x0129)
        fix.write(0x7E0DD0, 0x09)
        fix.write(SPR_SUBTYPE, 0x07)
        fix.run_proc("Drive_LoomiLong", x=0x00)
        self.assertEqual(fix.read(TEMPEST_HARP_OWNED), 0x00)
        self.assertEqual(fix.read(SKY_QUEST_FLAGS), 0x00)
        self.assertEqual(fix.read(TEST_SOLICIT_COUNT), 0x01)

        fix.write16(0x7E00A0, 0x013F)
        fix.write(SPR_SUBTYPE, 0x00)
        fix.write(SPR_MISC_D, 0x00)
        fix.run_proc("Drive_LoomiLong", x=0x00)
        self.assertEqual(fix.read(SKY_QUEST_FLAGS), 0x01)
        self.assertEqual(fix.read16(TEST_SOLICIT_LO), 0x0281)
        self.assertEqual(fix.read(0x7E012F), 0x1B)
        self.assertEqual(fix.read(0x7E012E), 0x2C)
        self.assertEqual(fix.read(GATE_CEREMONY_TMR), 48)
        self.assertEqual(fix.read(SPR_MISC_D), 0x01)

        fix.write(0x7E0010, 0x07)
        fix.write(GATE_CEREMONY_TMR, 0x00)
        fix.run_proc("Drive_LoomiLong", x=0x00)
        self.assertEqual(fix.read(0x7E0DD0), 0x00)

        fix.write(0x7E0DD0, 0x09)
        fix.write(SPR_MISC_D, 0x00)
        fix.write(SPR_SUBTYPE, 0x07)
        fix.write16(0x7E00A0, 0x0129)
        fix.run_proc("Drive_LoomiLong", x=0x00)
        self.assertEqual(fix.read(TEMPEST_HARP_OWNED), 0x01)
        self.assertEqual(fix.read16(TEST_SOLICIT_LO), 0x0282)
        self.assertEqual(fix.read(SKY_QUEST_FLAGS), 0x03)
        self.assertEqual(fix.read(0x7E012F), 0x0F)
        self.assertEqual(fix.read(0x7E012E), 0x2C)
        self.assertEqual(fix.read(GATE_CEREMONY_TMR), 48)

        fix.write(TEST_SOLICIT_COUNT, 0x00)
        for indoor, area_or_room in ((0, 0x84), (0, 0x85), (0, 0x86), (1, 0x00F7), (1, 0x0129), (1, 0x013F)):
            fix.write(0x7E001B, indoor)
            if indoor:
                fix.write16(0x7E00A0, area_or_room)
            else:
                fix.write(0x7E008A, area_or_room)
            fix.run_proc("Drive_WindTribeLong", x=0x00)
        self.assertEqual(fix.read(TEST_SOLICIT_COUNT), 6)
        # Text pack #1 replaced the $013B placeholder: the last talk ($013F temple,
        # harp owned and flags $03 = stage 2) uses !SkyMsg_WindTribeSanct2.
        self.assertEqual(fix.read16(TEST_SOLICIT_LO), 0x02DE)

        fix.write(SKY_QUEST_FLAGS, 0x00)
        fix.write(TEMPEST_HARP_OWNED, 0x00)
        fix.write(CRYSTALS, 0x00)
        cpu = fix.run_proc("Drive_QuestGetStage")
        self.assertEqual(cpu.a & 0xFF, 0)
        fix.write(SKY_QUEST_FLAGS, 0x01)
        cpu = fix.run_proc("Drive_QuestGetStage")
        self.assertEqual(cpu.a & 0xFF, 1)
        fix.write(TEMPEST_HARP_OWNED, 0x01)
        cpu = fix.run_proc("Drive_QuestGetStage")
        self.assertEqual(cpu.a & 0xFF, 2)
        fix.write(SKY_QUEST_FLAGS, 0x07)
        cpu = fix.run_proc("Drive_QuestGetStage")
        self.assertEqual(cpu.a & 0xFF, 3)
        fix.write(CRYSTALS, 0x80)
        cpu = fix.run_proc("Drive_QuestGetStage")
        self.assertEqual(cpu.a & 0xFF, 4)

    def test_07_ow87_seal_oam_door_block_tempest_unseal_and_farore_beat(self) -> None:
        fix = self._new_fx()
        fix.write(0x7E001B, 0x00)
        fix.write(0x7E0010, 0x09)
        fix.write(0x7E008A, 0x87)
        fix.write16(0x7E040A, 0x0087)
        fix.write16(0x7E070A, 0x01F0)
        fix.write16(0x7E070E, 0x003E)
        fix.write16(0x7E00E2, 0x0E80)
        fix.write16(0x7E00E8, 0x0020)

        fix.write16(0x7E0000, 0x1234)
        fix.write16(0x7E000E, 0xBEEF)
        cpu = fix.run_proc("Drive_GateRenderOam", db=0x0D)
        self.assertEqual(fix.read(TEST_OAM_ALLOC_COUNT), 1)
        self.assertEqual(fix.read(TEST_OAM_LAST_BYTES), 0x20)
        self.assertEqual(cpu.db, 0x0D)
        self.assertEqual(fix.read16(0x7E0000), 0x1234)
        self.assertEqual(fix.read16(0x7E000E), 0xBEEF)

        fix.write16(0x7E249E, 0x025F)
        fix.write16(0x7E24A0, 0x0264)
        fix.write16(0x7E0020, 0x0090)
        fix.write16(0x7E0022, 0x00F8)
        fix.write(0x7E002F, 0x00)
        fix.write(0x7E00F0, 0x08)
        fix.run_proc("Drive_UseEntrance")
        self.assertEqual(fix.read(0x7E0010), 0x09)
        self.assertEqual(fix.read(0x7E010E), 0x00)
        self.assertEqual(fix.read(0x7E012E), 0x3C)
        self.assertEqual(fix.read(TEST_FORBID_COUNT), 0x00)

        fix.write16(0x7E040A, 0x0084)
        fix.write16(0x7E239E, 0x0D87)
        fix.write16(0x7E23A0, 0x0D88)
        fix.write16(0x7E0020, 0x0070)
        fix.write16(0x7E0022, 0x00F8)
        fix.run_proc("Drive_UseEntrance")
        self.assertEqual(fix.read(0x7E0010), 0x0F)
        self.assertEqual(fix.read(0x7E010E), 0x87)

        fix.write(0x7E0010, 0x09)
        fix.write(0x7E010E, 0x00)
        fix.write16(0x7E040A, 0x0087)
        fix.write16(0x7E0022, 0x0E00)
        fix.write16(0x7E0020, 0x0090)
        fix.run_proc("Drive_GateOnTempestStrike")
        self.assertEqual(fix.read(SKY_QUEST_FLAGS) & 0x04, 0)

        fix.write16(0x7E0022, 0x0EF0)
        fix.write16(0x7E0020, 0x00B8)
        fix.run_proc("Drive_GateOnTempestStrike")
        self.assertEqual(fix.read(SKY_QUEST_FLAGS) & 0x04, 0x04)
        self.assertEqual(fix.read(GATE_SHATTER_TMR), 40)
        self.assertEqual(fix.read(GATE_BEAT_PENDING), 1)
        self.assertEqual(fix.read(0x7E012D), 0x09)
        self.assertEqual(fix.read(0x7E012E), 0x2C)
        self.assertEqual(fix.read(0x7E012F), 0x02)

        for _ in range(40):
            fix.run_proc("Drive_GateFrameTick")
        self.assertEqual(fix.read(GATE_SHATTER_TMR), 0)
        self.assertEqual(fix.read16(0x7E011A), 0)

        fix.write16(0x7E0020, 0x0090)
        fix.write16(0x7E0022, 0x0104)
        fix.run_proc("Drive_UseEntrance")
        self.assertEqual(fix.read(0x7E0010), 0x0F)
        self.assertEqual(fix.read(0x7E010E), 0x29)

        fix.write(INTRO_DONE_7EF300, 0x01)
        fix.write(0x7E008A, 0x80)
        fix.write(0x7E0DD0, 0x09)
        fix.run_proc("Drive_FarorePrep", x=0x00)
        self.assertEqual(fix.read(0x7E0DD0), 0x00)

        fix.write(0x7E008A, 0x87)
        fix.write(0x7E0DD0, 0x09)
        fix.run_proc("Drive_FarorePrep", x=0x00)
        self.assertEqual(fix.read(0x7E0DD0), 0x09)

        fix.write(0x7E0010, 0x09)
        fix.write(0x7E0011, 0x00)
        fix.write(0x7EF303, 0x00)
        # The map coordinate loads a slot. Only real steps make it visible.
        fix.write16(0x7E0022, 0x0EF8)
        for y in range(0xB0, 0xA0, -1):
            fix.write16(0x7E0020, y)
            fix.run_proc("Drive_FaroreLong", x=0)
        self.assertEqual(fix.read(0x7E0D00), 0xB0)
        self.assertEqual(fix.read(0x7E0D10), 0xF8)
        self.assertEqual(fix.read(0x7E0D30), 0x0E)
        self.assertEqual(fix.read(0x7EF303), 0x00)
        self.assertEqual(fix.read(GATE_BEAT_PENDING), 0x00)
        self.assertEqual(fix.read(TEST_UNCOND_COUNT), 0x01)
        self.assertEqual(fix.read16(TEST_UNCOND_LO), 0x0285)

        # Facing away with fresh A does nothing, then face back toward her.
        fix.write(0x7E00F6, 0x80)
        fix.write(0x7E002F, 0)
        fix.run_proc("Drive_FaroreLong", x=0x00)
        self.assertEqual(fix.read(TEST_UNCOND_COUNT), 1)
        fix.write(0x7E002F, 2)
        fix.run_proc("Drive_FaroreLong", x=0)
        self.assertEqual(fix.read(TEST_UNCOND_COUNT), 2)
        self.assertEqual(fix.read16(TEST_UNCOND_LO), 0x0285)

        fix.write(SKY_QUEST_FLAGS, 0x00)
        fix.write(0x7E0010, 0x09)
        fix.run_proc("Drive_FaroreLong", x=0x00)
        self.assertEqual(fix.read(TEST_UNCOND_COUNT), 3)
        self.assertEqual(fix.read16(TEST_UNCOND_LO), 0x0284)

    def test_08_sky_trail_turn_stop_and_other_follower(self) -> None:
        fix = self._new_fx()
        fix.write(0x7E0010, 9)
        fix.write(0x7E008A, 0x87)
        fix.write(0x7E0DD0, 9)
        fix.run_proc("Drive_FarorePrep", x=0)
        track = [(3824, 270-i, 0) for i in range(24)]
        track += [(3825+i, 247, 6) for i in range(20)]
        for i, (x, y, face) in enumerate(track):
            fix.write16(0x7E0022, x)
            fix.write16(0x7E0020, y)
            fix.write(0x7E002F, face)
            fix.run_proc("Drive_FaroreLong", x=0)
            if i >= 15:
                self.assertEqual(fix.read16(0x7E0FD8), track[i-15][0])
                self.assertEqual(fix.read16(0x7E0FDA), track[i-15][1])
                self.assertEqual(fix.read(0x7E0DE0), track[i-15][2] // 2)
        for _ in range(24):
            fix.run_proc("Drive_FaroreLong", x=0)
        self.assertEqual(fix.read16(0x7E0FD8), track[-16][0])
        fix.write(0x7EF3CC, 1)
        fix.write(0x7E02CF, 4)
        fix.write(0x7E02D3, 7)
        trail = range(0x7E1A00, 0x7E1A78)
        before = bytes(map(fix.read, trail))
        for x in range(3810, 3830):
            fix.write16(0x7E0022, x)
            fix.run_proc("Drive_FaroreLong", x=0)
        self.assertEqual(bytes(map(fix.read, trail)), before)
        self.assertEqual([fix.read(a) for a in (0x7EF3CC, 0x7E02CF, 0x7E02D3)], [1, 4, 7])
        self.assertEqual(fix.read(0x7E0DA0), 0)


    def test_09_seal_draws_the_visible_part_of_each_edge_sprite(self) -> None:
        fix = self._new_fx()
        fix.write(0x7E0010, 9)
        fix.write(0x7E008A, 0x87)
        # First crest at phase zero is at world ($0EF8, $0084). The SNES
        # displays an 8x8 sprite down to x/y = -7; X has a ninth OAM bit.
        for x in (-8, -7, -1, 0, 247, 248, 255, 256):
            for y in (-8, -7, -1, 0, 223, 224):
                with self.subTest(x=x, y=y):
                    fix.write16(0x7E00E2, (0x0EF8 - x) & 0xFFFF)
                    fix.write16(0x7E00E8, (0x0084 - y) & 0xFFFF)
                    fix.run_proc("Drive_GateRenderOam", db=0x0D)
                    slot = [fix.read(0x7E0800 + i) for i in range(4)]
                    size_and_x_high = fix.read(0x7E0A20)
                    if -7 <= x <= 255 and -7 <= y <= 223:
                        self.assertEqual(slot, [x & 255, y & 255, 0x8D, 0x34])
                        self.assertEqual(size_and_x_high, int(x < 0))
                    else:
                        self.assertEqual(slot, [0, 0xF0, 0x8D, 0])
                        self.assertEqual(size_and_x_high, 0)


if __name__ == "__main__":
    unittest.main()
