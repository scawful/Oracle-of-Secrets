#!/usr/bin/env python3
"""Compiled 65816 LakeSNES verification for Goron roll vs. row 550 crystal cooldown.

Assembles real 65816 code from:
  - Core/Generated/extra_mask_sheets.asm + Masks/goron_mask.asm + Masks/extra_masks.asm
  - LinkItem_CheckForSwordSwing_Masks (extracted from Masks/mask_routines.asm)
  - Vanilla Sprite_1E_CrystalSwitch ($06B8D0), Sprite_CheckIfActive_Bank06 ($06D9EC),
    zero-damage weapon hit ($06EE15), Module07_16_UpdatePegs ($02972A),
    Underworld_FlipCrystalPegAttribute ($01C22A), Link_CheckForSwordSwing ($079CD9),
    and vanilla SubVelocityValues ($07E227) for Goron_GetSubVel.

Failing examples on master + row550_final.diff (without the Goron roll latch):
  1. Dry-ground outdoor roll ($28 = 2.5 px/f) entering a $1E switch at the leading
     edge (dx = -13) still overlaps (dx = +12) when the 10-frame cooldown ($0EA0) hits 0
     and flips a second time in one pass.
  2. Slosh/heavy-grass roll ($1E = 1.875 px/f) indoors or outdoors double-flips in one pass.
  3. Slow roll (stairs $0A = 0.625 px/f) or grazing slide holding contact across the
     cooldown flips 3-4+ times in a single uninterrupted roll.
  4. Late wall bonk (.trigger_bonk, Masks/goron_mask.asm:617-618) on an odd $1A frame
     after $0EA0 expires triggers a second flip even when .roll_hit skips.
  5. Bounce-back / steering reversal back through the switch in the same roll double-flips.

With the Goron roll latch (reusing row 550's HelixTempest_HitCrystal_Long and
HelixTempest_ResetCastHits_Long in Bank $7B, +18 B in $7B, 0 B in $6C), every roll
case flips each crystal switch at most once per roll, a deliberate second roll after
uncurl flips again, two distinct switches in one roll each flip once (with same-tick
indoor peg parity), and Goron punch + vanilla sword controls stay single-flip.

Bounded 65816 CPU verification only (no emulator play, rendering, or ROM writes).
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "Tests"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from _lakesnes_cache import find_lakesnes, load_lakesnes_lib
from d4_compiled_fight_check import Fixture

PEG_BANKS = (0x7F2000, 0x7F2800, 0x7F3000, 0x7F3800)
PEG_SAMPLE_OFFSETS = (0x000, 0x333, 0x7FF)

# Direction tables keyed by LinkFaceDir ($00=U, $02=D, $04=L, $06=R).
DIR_UNIT = {0: (0, -1), 2: (0, 1), 4: (-1, 0), 6: (1, 0)}
HIT_OFF = {0: (8, -10), 2: (8, 24), 4: (-8, 8), 6: (24, 8)}
DPAD_BIT = {0: 0x08, 2: 0x04, 4: 0x02, 6: 0x01}

# Vanilla SubVelocityValues ($07E227, usdasm/bank_07.asm:19850-19875)
SUB_VELOCITY_VALUES = bytes([
    0x18, 0x10, 0x0A, 0x18, 0x10, 0x08, 0x08, 0x04,
    0x0C, 0x10, 0x09, 0x19, 0x14, 0x0D, 0x10, 0x08,
    0x40, 0x2A, 0x10, 0x08, 0x04, 0x02, 0x30, 0x18,
    0x20, 0x15,
])


def _extract_brace_block(path: Path, label: str) -> str:
    txt = path.read_text(encoding="utf-8", errors="replace")
    m = re.search(rf"^[ \t]*{re.escape(label)}:\s*\n[ \t]*\{{(.*?)^[ \t]*\}}", txt, re.M | re.S)
    assert m, f"Block {label} not found in {path}"
    return m.group(1)


def _assemble(folder: Path) -> tuple[bytes, dict[str, int]]:
    image = bytearray(0x400000)

    def put_rom(snes_addr: int, data: bytes):
        pc = (((snes_addr >> 16) & 0x7F) * 0x8000) + ((snes_addr & 0xFFFF) - 0x8000)
        image[pc : pc + len(data)] = data

    # Exact vanilla hook preimages asserted by Masks/extra_masks.asm
    put_rom(0x06F3DB, bytes.fromhex("AD 1F 03 0D 7B 03"))
    put_rom(0x07E2AB, bytes.fromhex("A5 5E 85 00 AD 51 03"))
    put_rom(0x079E4C, bytes.fromhex("E6 79 A5 79"))
    put_rom(0x06A522, bytes.fromhex("AF 6E F3 7E"))
    put_rom(0x1D863A, bytes.fromhex("9E D0 0D A9 80"))
    put_rom(0x00D2FC, bytes.fromhex("E2 30 AB 6B"))
    put_rom(0x1BED24, bytes.fromhex("E2 30 E6 15 6B"))
    put_rom(0x0DACE0, bytes.fromhex("AF 59 F3 7E"))
    put_rom(0x0DA5DB, bytes.fromhex("A5 5D 29 FF 00"))

    # Vanilla SubVelocityValues ($07E227, mirrored at $87E227 for Goron_GetSubVel)
    put_rom(0x07E227, SUB_VELOCITY_VALUES)

    # Ancilla_TileCollisionBehaviorClass1.interaction ($088853)
    tile_tbl = bytearray(256)
    tile_tbl[0x01] = 0x01
    tile_tbl[0x08] = 0x08
    tile_tbl[0x20] = 0x00
    put_rom(0x088853, bytes(tile_tbl))

    sword_hook_body = _extract_brace_block(
        ROOT / "Masks/mask_routines.asm", "LinkItem_CheckForSwordSwing_Masks"
    )

    rom_path = folder / "fixture.sfc"
    rom_path.write_bytes(image)
    asm = folder / "fixture.asm"
    asm.write_text(f"""lorom
!DISABLE_SPRITES = 1 ; mask-only crystal cooldown fixture
function menu_offset(r, c) = (r*64)+(c*2)

MagicPower      = $7EF36E
FOUNDRINGS      = $7EF3A1
MAGICRINGS      = $7EF3A2
RingSlot1       = $7EF3A3
DekuStick_State = $7E046D

SprY         = $0D00
SprX         = $0D10
SprYH        = $0D20
SprXH        = $0D30
SprYSpeed    = $0D40
SprXSpeed    = $0D50
SprAction    = $0D80
SprState     = $0DD0
SprTimerA    = $0DF0
SprType      = $0E20
SprNbrOAM    = $0E40
SprHealth    = $0E50
SprGfxProps  = $0E60
SprDeath     = $0E80
SprRecoil    = $0EA0
SprTileDie   = $0B6B
SprPause     = $0F00
SprFloor     = $0F20
SprYRecoil   = $0F30
SprXRecoil   = $0F40
SprStunTimer = $0B58

org $2DF000
Menu_Equipment_Pos:
  fillword $0000 : fill 29*2
  dw menu_offset(10,8), menu_offset(16,5), menu_offset(16,8)
  dw menu_offset(16,14), menu_offset(16,17), menu_offset(16,20)

; Sentinels and engine stubs for Masks/extra_masks.asm and Masks/goron_mask.asm
org $06A526 : LDA.b #$55 : RTL
org $06A538 : LDA.b #$AA : RTL
org $1D863F : LDA.b #$55 : RTL
org $1D8647 : LDA.b #$AA : RTL
org $098FBA : RTL
org $099395 : RTL
org $0DBA84 : RTL
org $0DBA88 : RTL
org $0DBA8C : RTL
org $05E219
Sprite_ShowMessageUnconditional:
  RTL
org $0DBA71
GetRandomInt:
  LDA.b #$00
  RTL
org $3A9000
Mask_LoadSp7PaletteTimed:
  RTL
org $348800
LoadDayNightPaletteEffect:
  STA.l $7EC300, X
  RTL
org $06E87B
Sprite_GetTileAttr_Stub:
  SEP #$30
  RTL
org $00D2C8
DecompressSwordGraphics_Stub:
  RTL
org $1BED03
Palettes_Load_Sword_Stub:
  RTL
org $008A12
VanillaLinkDma_Stub:
  RTL
org $008ADB
VanillaLinkDmaTail_Stub:
  RTL
org $0DAA18
LinkOAM_RunFinalAdjustments:
  RTL
org $1BBD7A
Test_OverworldTileAction:
  RTL
!Form_OWTileAct = Test_OverworldTileAction
org $6EE2FE
LooseRubble_Punch:
  RTL
org $6EE300
FormAbilities_CutBushAt_Long:
  RTL
D6CrewSystems_ExpressLeverOn:  ; mask-only fixture has no D6 crew systems: refuse
  CLC
  RTL
D6CrewSystems_ExpressLeverOff:
  RTL

incsrc "{(ROOT / 'Core/Generated/extra_mask_sheets.asm').as_posix()}"
!FORM_ABILITIES_DEFINED = 1
!EXTRA_MASKS_DEFINED = 1
incsrc "{(ROOT / 'Masks/goron_mask.asm').as_posix()}"
incsrc "{(ROOT / 'Masks/extra_masks.asm').as_posix()}"

; Vanilla Underworld_FlipCrystalPegAttribute ($01C22A, usdasm/bank_01.asm:12168)
org $01C22A
Underworld_FlipCrystalPegAttribute:
  REP #$10
  LDX.w #$07FF
.next_super
  LDA.l $7F2000,X : CMP.b #$66 : BEQ .do_a : CMP.b #$67 : BNE .no_a
.do_a
  EOR.b #$01 : STA.l $7F2000,X
.no_a
  LDA.l $7F2800,X : CMP.b #$66 : BEQ .do_b : CMP.b #$67 : BNE .no_b
.do_b
  EOR.b #$01 : STA.l $7F2800,X
.no_b
  LDA.l $7F3000,X : CMP.b #$66 : BEQ .do_c : CMP.b #$67 : BNE .no_c
.do_c
  EOR.b #$01 : STA.l $7F3000,X
.no_c
  LDA.l $7F3800,X : CMP.b #$66 : BEQ .do_d : CMP.b #$67 : BNE .no_d
.do_d
  EOR.b #$01 : STA.l $7F3800,X
.no_d
  DEX : BPL .next_super
  SEP #$10
  RTL

; Vanilla Module07_16_UpdatePegs ($02972A, usdasm/bank_02.asm:4411)
org $02971F
EXIT_02971F:
  RTS
Module07_16_UpdatePegs_Vectors:
  dw Module07_16_UpdatePegs_Step1
  dw Module07_16_UpdatePegs_Step1
  dw Module07_16_UpdatePegs_Step2
  dw Module07_16_UpdatePegs_Step3
  dw Module07_16_UpdatePegs_FinishUp
Module07_16_UpdatePegs:
  INC.b $B0
  LDA.b $B0 : AND.b #$03 : BNE EXIT_02971F
  LDA.b $B0 : LSR A : TAX
  JMP (Module07_16_UpdatePegs_Vectors, X)
Module07_16_UpdatePegs_Step1:
  REP #$10
  LDX.w #$0100 : LDY.w #$0080
  LDA.l $7EC172 : BEQ .blue1
  TYX : LDY.w #$0100
.blue1
  BRA Underworld_UpdatePegGFXBuffer
Module07_16_UpdatePegs_Step2:
  REP #$10
  LDX.w #$0080 : LDY.w #$0100
  LDA.l $7EC172 : BEQ .blue2
  TYX : LDY.w #$0080
.blue2
  BRA Underworld_UpdatePegGFXBuffer
Module07_16_UpdatePegs_Step3:
  REP #$10
  LDX.w #$0000 : LDY.w #$0180
  LDA.l $7EC172 : BEQ Underworld_UpdatePegGFXBuffer
  TYX : LDY.w #$0000
Underworld_UpdatePegGFXBuffer:
  STY.b $0E
  PHB
  LDA.b #$7F : PHA : PLB
  REP #$20
  LDY.w #$0000
.next_blue
  LDA.l $7EB340,X : STA.w $0000,Y
  INX : INX : INY : INY
  CPY.w #$0080 : BNE .next_blue
  LDX.b $0E
.next_orange
  LDA.l $7EB340,X : STA.w $0000,Y
  INX : INX : INY : INY
  CPY.w #$0100 : BNE .next_orange
  SEP #$30
  PLB
  LDA.b #$17 : STA.b $17
  RTS
Module07_16_UpdatePegs_FinishUp:
  JSL Underworld_FlipCrystalPegAttribute
  STZ.b $B0
  STZ.b $11
  RTS
Module07_16_UpdatePegs_Entry:
  JSR Module07_16_UpdatePegs
  RTL

; Vanilla Sprite_1E_CrystalSwitch ($06B8D0, usdasm/bank_06.asm:10665)
org $06B8CE
CrystalSwitch_Palette:
  db $02, $04
Sprite_1E_CrystalSwitch:
  LDA.w $0F50,X : AND.b #$F1 : STA.w $0F50,X
  LDA.l $7EC172 : AND.b #$01 : TAY
  LDA.w CrystalSwitch_Palette,Y : ORA.w $0F50,X : STA.w $0F50,X
  JSR SpriteDraw_AllocateOAMDeferToPlayer_Stub
  JSR SpriteDraw_SingleLarge_Stub
  JSR Sprite_CheckIfActive_Bank06
  JSR Sprite_CheckDamageToLink_Stub
  BCC .not_touching
  JSL Sprite_CancelHookshot_Stub
  STZ.b $5E
  JSL Sprite_RepelDash_Stub
.not_touching
  LDA.w $0DF0,X : BNE .no_sparkle
  LDA.b $1A : AND.b #$07 : STA.b $00 : STZ.b $01
  JSL GetRandomInt
  AND.b #$07 : STA.b $02 : STZ.b $03
  JSL GarnishSpawn_Sparkle_Stub
  LDA.b #$1F : STA.w $0DF0,X
.no_sparkle
  LDA.w $0EA0,X : BNE .transitioning
  LDA.b $3C : DEC A : CMP.b #$08 : BPL .exit
  JSR Sprite_CheckDamageFromLink_Stub
.exit
  RTS
.transitioning
  DEC.w $0EA0,X
  CMP.b #$0B : BNE Sprite_1E_NoColorChange
Sprite_1E_CrystalSwitch_Flip:
  LDA.l $7EC172 : EOR.b #$01 : STA.l $7EC172
  LDA.b #$16 : STA.b $11
  LDA.b #$25 : JSL SpriteSFX_QueueSFX3WithPan_Stub
Sprite_1E_NoColorChange:
  RTS
Sprite_1E_Tick_Entry:
  PHB : PHK : PLB
  LDA.w $0DD0,X : BEQ .inactive
  LDA.b $11 : BNE .skip_timers
  LDA.w $0DF0,X : BEQ .skip_timers
    DEC.w $0DF0,X
.skip_timers
  JSR Sprite_1E_CrystalSwitch
.inactive
  PLB
  RTL
SpriteDraw_AllocateOAMDeferToPlayer_Stub:
  RTS
SpriteDraw_SingleLarge_Stub:
  RTS
Sprite_CheckDamageToLink_Stub:
  CLC : RTS
Sprite_CheckDamageFromLink_Stub:
  LDA.b $3C : BEQ .no_sword
  CMP.b #$09 : BCS .no_sword
  LDA.l $7EF359 : BEQ .no_sword
  LDA.b #$02 : STA.w $0CF2
  LDA.b #$00
  JSL Sprite_ZeroDamageHit_06EE15
.no_sword
  RTS
Sprite_CancelHookshot_Stub:
  RTL
Sprite_RepelDash_Stub:
  RTL
GarnishSpawn_Sparkle_Stub:
  RTL
SpriteSFX_QueueSFX3WithPan_Stub:
  STA.w $012F
  RTL

; Vanilla Sprite_CheckIfActive_Bank06 ($06D9EC, usdasm/bank_06.asm:17090)
org $06D9EC
Sprite_CheckIfActive_Bank06:
  LDA.w $0DD0,X : CMP.b #$09 : BNE .inactive
  LDA.w $0FC1 : BNE .inactive
  LDA.b $11 : BNE .inactive
  LDA.w $0CAA,X : BMI .active
  LDA.w $0F00,X : BEQ .active
.inactive
  PLA : PLA
.active
  RTS

; Vanilla zero-damage weapon hit ($06EE15, usdasm/bank_06.asm:21475)
org $06EE15
Sprite_ZeroDamageHit_06EE15:
  CMP.b #$00 : BNE .non_zero_damage
  LDA.w $0CF2 : CMP.b #$0A : BEQ .clear_done
  LDA.w SprTileDie,X : AND.b #$04 : BNE .early_phase_helma
  STZ.w $02E3
.clear_done
.non_zero_damage
  RTL
.early_phase_helma
  LDA.b #$00
  LDY.w $0CF2 : CPY.b #$0D : BCS .set_iframe_timer
  LDY.w $0E20,X
  LDA.b #$14 : CPY.b #$09 : BEQ .set_iframe_timer
  LDA.b #$0F : CPY.b #$53 : BEQ .eleven_frames_of_armos
  CPY.b #$18 : BNE .set_iframe_timer
.eleven_frames_of_armos
  LDA.b #$0B
.set_iframe_timer
  STA.w $0EA0,X
  RTL

; Vanilla Link_CheckForSwordSwing ($079CD9, usdasm/bank_07.asm:5978) with mask hook
org $079CBE
EXIT_079CBE:
  RTS
org $079CD9
Link_CheckForSwordSwing:
  JSL LinkItem_CheckForSwordSwing_Masks
  BNE EXIT_079CBE
  BIT.b $3A
  BMI .pressing_b
  BIT.b $F4
  BPL EXIT_079CBE
  LDA.b #$80
  TSB.b $3A
  LDA.b #$01
  TSB.b $50
  STZ.b $2E
.pressing_b
  BIT.b $F0
  BMI .holding_b
  LDA.b #$01
  TSB.b $3A
.holding_b
  INC.b $3C
  LDA.b $3C
  CMP.b #$09
  BCC .done
  STZ.b $3C
  LDA.b #$81
  TRB.b $3A
.done
  RTS
Link_CheckForSwordSwing_Entry:
  JSR Link_CheckForSwordSwing
  RTL

; Extracted LinkItem_CheckForSwordSwing_Masks from Masks/mask_routines.asm
org $30F200
DekuStick_Stow:
  RTL
GaroMask_CounterInput:
  RTL
FormAbilities_HandleBButton:
  RTL
LinkItem_CheckForSwordSwing_Masks:
{{
{sword_hook_body}
}}
""")
    sym_path = folder / "fixture.sym"
    asar = shutil.which("asar") or shutil.which("z3asm")
    assert asar, "asar/z3asm not found on PATH"
    res = subprocess.run(
        [
            asar,
            "--no-title-check",
            "--fix-checksum=off",
            f"-I{ROOT}",
            "--symbols=wla",
            f"--symbols-path={sym_path}",
            str(asm),
            str(rom_path),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        errors="replace",
    )
    assert res.returncode == 0, f"asar failed:\n{res.stdout}\n{res.stderr}"
    labels: dict[str, int] = {}
    for line in sym_path.read_text().splitlines():
        if ":" in line and " " in line:
            addr_s, name = line.strip().split(" ", 1)
            if ":" in addr_s:
                b, o = addr_s.split(":", 1)
                try:
                    labels[name.strip()] = (int(b, 16) << 16) | int(o, 16)
                except ValueError:
                    pass
    return rom_path.read_bytes(), labels


class GoronRollCrystalFixture(Fixture):
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.stubs = {}
        self.step = -1
        self.subpix = 0
        self.switch_slots: list[int] = []
        self.flips: list[int] = []
        self.events: list[tuple[int, str]] = []
        self.tracked: dict[int, str] = {}
        for sym in (
            "Goron_HandleBButton",
            "Goron_HitAtPoint_Near",
            "HelixTempest_HitCrystal_Long",
            "HelixTempest_ResetCastHits_Long",
            "ExtraMasks_FlipCrystalSwitch_Near",
            "Sprite_1E_CrystalSwitch_Flip",
            "Underworld_FlipCrystalPegAttribute",
            "Sprite_ZeroDamageHit_06EE15",
        ):
            addr = self.addr(sym)
            if addr is not None:
                self.tracked[addr & 0x7FFFFF] = sym

    def word16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def run_jsl(
        self,
        label: str | int,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int = 0x07,
        m16: bool = False,
        x16: bool = False,
        limit: int = 60000,
    ):
        c = self.cpu
        c.mf = not m16
        c.xf = not x16
        c.a = a & (0xFFFF if m16 else 0xFF)
        c.x = x & (0xFFFF if x16 else 0xFF)
        c.y = y & (0xFFFF if x16 else 0xFF)
        c.db = db
        c.dp = 0
        entry = label if isinstance(label, int) else self.addr(label)
        assert entry is not None, f"Missing label {label}"
        c.k, c.pc = entry >> 16, entry & 0xFFFF
        sp = c.sp
        self.put(sp, 0x01)
        self.put(sp - 1, 0x6F)
        self.put(sp - 2, 0xFF)
        c.sp -= 3
        for _ in range(limit):
            pc = (c.k << 16) | c.pc
            if c.k == 0x01 and c.pc == 0x7000:
                assert c.sp == sp, f"{label}: stack imbalance {c.sp:#x} != {sp:#x}"
                assert not self.bad_writes, f"{label}: bad writes {self.bad_writes}"
                return c.a, c.c, c.z
            pc24 = pc & 0x7FFFFF
            if pc24 in self.tracked:
                self.events.append((self.step, self.tracked[pc24]))
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"{label}: exceeded {limit} opcodes at ${c.k:02X}{c.pc:04X}")

    def setup_scene(
        self,
        switches: list[tuple[int, int, int, int]],
        link_x: int,
        link_y: int,
        face: int = 6,
        color: int = 0,
        indoors: int = 1,
        mask: int = 0x0B,
        sword: int = 0,
        mp: int = 0x10,
    ):
        self.step = -1
        self.subpix = 0
        self.flips.clear()
        self.events.clear()
        self.switch_slots = sorted({s[0] for s in switches}, reverse=True)

        self.run_jsl("ExtraMasks_ClearAll")
        self.word(0x7ECF58, 0x0000)  # HelixTempest_CrystalHits
        self.put(0x7ECF5A, 0x00)     # HelixTempest_CrystalRefresh

        self.put(0x10, 0x07 if indoors else 0x09)
        self.put(0x11, 0x00)
        self.put(0x1B, indoors)
        self.put(0x8A, 0x20)
        self.word(0xA0, 0x008A)
        self.word(0x040C, 0x0014)
        self.put(0xEE, 0x00)
        self.put(0x2F, face)
        self.word(0x22, link_x)
        self.word(0x20, link_y)
        self.put(0x02B2, mask)
        self.put(0x7EF466, 0x01)     # GoronMaskOwned
        self.put(0x7EF468, 0x01)     # FierceDeityMaskOwned
        self.put(0x7EF36E, mp)       # MagicPower
        self.put(0x7EF359, sword)    # Sword level
        self.put(0x7EC172, color & 1)
        self.put(0xB0, 0x00)

        peg_tile = 0x66 + (color & 1)
        for bank in PEG_BANKS:
            for off in PEG_SAMPLE_OFFSETS:
                self.put(bank + off, peg_tile)

        for slot in range(16):
            self.put(0x0DD0 + slot, 0x00)
            self.put(0x0EA0 + slot, 0x00)

        for slot, sx, sy, layer in switches:
            self.put(0x0DD0 + slot, 0x09)          # SprState = active
            self.put(0x0E20 + slot, 0x1E)          # SprType = CrystalSwitch
            self.put(0x0D10 + slot, sx & 0xFF)     # SprX
            self.put(0x0D30 + slot, (sx >> 8) & 0xFF)
            self.put(0x0D00 + slot, sy & 0xFF)     # SprY
            self.put(0x0D20 + slot, (sy >> 8) & 0xFF)
            self.put(0x0F20 + slot, layer)         # SprFloor
            self.put(0x0B6B + slot, 0x04)          # SprTileDie (zero-damage hit bit)
            self.put(0x0E40 + slot, 0x02)          # SprNbrOAM
            self.put(0x0EA0 + slot, 0x00)          # SprRecoil
            self.put(0x0F00 + slot, 0x00)          # SprPause
            self.put(0x0E80 + slot, 0x00)          # SprDeath

    def step_frame(
        self,
        f0: int = 0,
        f4: int = 0,
        vel_idx: int = 0,
        clamp_bounds: tuple[int | None, int | None, int | None, int | None] | None = None,
        move_override=None,
        run_sword: bool = False,
    ):
        self.step += 1
        self.put(0x1A, self.step & 0xFF)
        before = self.get(0x7EC172)

        if self.get(0x11) == 0x16:
            # Real Module07_16_UpdatePegs freezes Link_Main; Sprite_CheckIfActive returns early.
            self.run_jsl("Module07_16_UpdatePegs_Entry", db=0x02)
            for slot in self.switch_slots:
                self.run_jsl("Sprite_1E_Tick_Entry", x=slot, db=0x06)
        else:
            self.put(0xF0, f0)
            self.put(0xF4, f4)
            self.put(0xF2, 0x00)
            self.put(0xF6, 0x00)

            self.run_jsl("ExtraMasks_FrameTick", db=0x7E)
            if run_sword:
                self.run_jsl("Link_CheckForSwordSwing_Entry", db=0x07)
            self.run_jsl("ExtraMasks_YActionTick", db=0x7E)

            if move_override is not None:
                dx, dy = move_override(self.step)
            else:
                dpad = self.get(0xF0) & 0x0F
                vel, _, _ = self.run_jsl("Goron_GetSubVel", x=vel_idx, db=0x07)
                vel &= 0xFF
                dx = dy = 0
                if dpad and vel:
                    acc = self.subpix + ((vel & 0x0F) << 4)
                    carry = 1 if acc >= 0x100 else 0
                    self.subpix = acc & 0xFF
                    px = (vel >> 4) + carry
                    if dpad & 0x01:
                        dx += px
                    if dpad & 0x02:
                        dx -= px
                    if dpad & 0x04:
                        dy += px
                    if dpad & 0x08:
                        dy -= px

            if dx or dy:
                nx = self.word16(0x22) + dx
                ny = self.word16(0x20) + dy
                if clamp_bounds is not None:
                    min_x, max_x, min_y, max_y = clamp_bounds
                    if min_x is not None and nx < min_x:
                        nx = min_x
                    if max_x is not None and nx > max_x:
                        nx = max_x
                    if min_y is not None and ny < min_y:
                        ny = min_y
                    if max_y is not None and ny > max_y:
                        ny = max_y
                self.word(0x22, nx)
                self.word(0x20, ny)

            for slot in self.switch_slots:
                self.run_jsl("Sprite_1E_Tick_Entry", x=slot, db=0x06)

        if self.get(0x7EC172) != before:
            self.flips.append(self.step)

    def start_position_for_leading_edge(
        self, sx: int, sy: int, face: int, lead_px: int
    ) -> tuple[int, int]:
        """Position Link so projected hit point reaches leading edge (dist=-13) after lead_px."""
        ux, uy = DIR_UNIT[face]
        hx, hy = HIT_OFF[face]
        cx, cy = sx + 8, sy + 8
        return (
            cx - hx - (13 + lead_px) * ux,
            cy - hy - (13 + lead_px) * uy,
        )

    def assert_indoor_peg_parity(self, tc: unittest.TestCase, expected_color: int):
        tc.assertEqual(self.get(0x11), 0, "Peg refresh submodule $11 must have settled")
        expected_tile = 0x66 + (expected_color & 1)
        for bank in PEG_BANKS:
            for off in PEG_SAMPLE_OFFSETS:
                tc.assertEqual(
                    self.get(bank + off),
                    expected_tile,
                    f"Peg tile ${bank + off:06X} out of sync with $7EC172={expected_color}",
                )


class TestGoronRollCrystalCooldown(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lib_path = find_lakesnes()
        if not lib_path:
            raise unittest.SkipTest("LakeSNES library not available")
        cls.lib = load_lakesnes_lib(lib_path)
        cls._tmp = tempfile.TemporaryDirectory(prefix="goron_roll_crystal_")
        cls.rom, cls.labels = _assemble(Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "_tmp"):
            cls._tmp.cleanup()

    def make_fx(self) -> GoronRollCrystalFixture:
        fx = GoronRollCrystalFixture(self.lib, self.rom, self.labels)
        self.addCleanup(fx.close)
        return fx

    def test_roll_through_switch_dry_ground_and_slosh_single_flip(self):
        """Dry ground ($28) and slosh ($1E) rolls through a $1E switch must flip once."""
        sx, sy = 5168, 4272
        slot = 2
        # Frame 8 + Frame 9 move lead_px=5 on dry ground ($28) and lead_px=3 on slosh ($1E).
        for vel_idx, lead_px, label in ((0x00, 5, "dry_$28"), (0x0C, 3, "slosh_$1E")):
            for indoors in (0, 1):
                for face in (0, 2, 4, 6):
                    for color in (0, 1):
                        with self.subTest(
                            terrain=label, indoors=indoors, face=face, color=color
                        ):
                            fx = self.make_fx()
                            lx, ly = fx.start_position_for_leading_edge(sx, sy, face, lead_px)
                            fx.setup_scene(
                                [(slot, sx, sy, 0)], lx, ly, face=face, color=color, indoors=indoors
                            )
                            # Press Y on frame 0, then hold Y straight across the switch.
                            for f in range(60):
                                fx.step_frame(f0=0x40, f4=0x40 if f == 0 else 0x00, vel_idx=vel_idx)

                            self.assertEqual(
                                len(fx.flips),
                                1,
                                f"Roll through switch flipped {len(fx.flips)}x at {fx.flips}",
                            )
                            self.assertEqual(fx.get(0x7EC172), color ^ 1)
                            self.assertEqual(fx.word16(0x7ECF58), 1 << slot)
                            if indoors:
                                fx.assert_indoor_peg_parity(self, color ^ 1)

    def test_roll_contact_held_across_cooldown_single_flip(self):
        """Slow roll (stairs $0A) and grazing slide held across 40+ active frames flip once."""
        sx, sy = 5168, 4272
        slot = 3

        # 1. Stairs ($0A = 0.625 px/f): 41+ active frames inside 27 px hitbox, crossing
        #    multiple 10-frame cooldowns AND State 2 -> State 3 spike eruption mid-contact.
        for indoors in (0, 1):
            with self.subTest(mode="stairs_$0A", indoors=indoors):
                fx = self.make_fx()
                lx, ly = fx.start_position_for_leading_edge(sx, sy, face=6, lead_px=1)
                fx.setup_scene([(slot, sx, sy, 0)], lx, ly, face=6, color=0, indoors=indoors, mp=0x10)
                saw_spiked = False
                for f in range(85):
                    fx.step_frame(f0=0x40, f4=0x40 if f == 0 else 0x00, vel_idx=0x02)
                    if fx.get(0x7ECF03) == 3:
                        saw_spiked = True
                self.assertTrue(saw_spiked, "Stairs roll must cross State 2 -> State 3 spike eruption")
                self.assertEqual(
                    len(fx.flips),
                    1,
                    f"Held stairs roll flipped {len(fx.flips)}x at {fx.flips}",
                )
                self.assertEqual(fx.get(0x7EC172), 1)
                if indoors:
                    fx.assert_indoor_peg_parity(self, 1)

        # 2. Grazing slide alongside switch (1 px every 2 active frames so StallCount < 2).
        for indoors in (0, 1):
            with self.subTest(mode="grazing_slide", indoors=indoors):
                fx = self.make_fx()
                # Start centered horizontally (hitX = sprCX), sweeping Y from -12 to +12.
                lx = sx + 8 - HIT_OFF[6][0]
                ly = sy + 8 - HIT_OFF[6][1] - 12
                fx.setup_scene([(slot, sx, sy, 0)], lx, ly, face=6, color=0, indoors=indoors)
                active = [0]

                def slow_graze(_step: int):
                    if fx.get(0x7ECF03) not in (2, 3):
                        return (0, 0)
                    active[0] += 1
                    return (0, 1 if active[0] % 2 == 0 else 0)

                for f in range(80):
                    fx.step_frame(
                        f0=0x40,
                        f4=0x40 if f == 0 else 0x00,
                        move_override=slow_graze,
                    )
                self.assertEqual(
                    len(fx.flips),
                    1,
                    f"Grazing roll across cooldown flipped {len(fx.flips)}x at {fx.flips}",
                )
                self.assertEqual(fx.get(0x7EC172), 1)
                if indoors:
                    fx.assert_indoor_peg_parity(self, 1)

    def test_roll_bonk_and_bounce_back_into_switch_single_flip(self):
        """Late wall bonk (.trigger_bonk), same-roll bounce-back, and deliberate 2nd roll."""
        sx, sy = 5168, 4272
        slot = 4

        # A. Late wall bonk on odd $1A frame right after $0EA0 decays to 0 (isolates .trigger_bonk).
        with self.subTest(case="late_odd_frame_bonk"):
            fx = self.make_fx()
            lx, ly = fx.start_position_for_leading_edge(sx, sy, face=6, lead_px=3)
            fx.setup_scene([(slot, sx, sy, 0)], lx, ly, face=6, color=0, indoors=1)
            # Wall at LinkX = 5156 (dx = +4 inside hitbox) stalls on F36 (even, $0EA0=1)
            # and triggers .trigger_bonk on F37 (odd, $0EA0=0).
            bonk_frame = None
            for f in range(60):
                prev_state = fx.get(0x7ECF03)
                fx.step_frame(
                    f0=0x40,
                    f4=0x40 if f == 0 else 0x00,
                    vel_idx=0x0C,
                    clamp_bounds=(None, 5156, None, None),
                )
                if prev_state in (2, 3) and fx.get(0x7ECF03) == 4:
                    bonk_frame = fx.step
            self.assertIsNotNone(bonk_frame, "Wall clamp must trigger .trigger_bonk (state 4)")
            self.assertEqual(bonk_frame & 1, 1, f"Bonk expected on odd $1A frame, got {bonk_frame}")
            self.assertEqual(
                len(fx.flips),
                1,
                f"Late .trigger_bonk caused extra flip: {fx.flips}",
            )
            self.assertEqual(fx.get(0x7ECF03), 0, "Bonk recoil must finish cleanly back to Idle")
            fx.assert_indoor_peg_parity(self, 1)

        # B. Bounce-back / steering reversal back through switch in the same roll -> still 1 flip.
        with self.subTest(case="same_roll_bounce_back"):
            fx = self.make_fx()
            lx, ly = fx.start_position_for_leading_edge(sx, sy, face=6, lead_px=5)
            fx.setup_scene([(slot, sx, sy, 0)], lx, ly, face=6, color=0, indoors=0)
            for f in range(65):
                if f == 0:
                    f0, f4 = 0x40, 0x40
                elif f < 36:
                    f0, f4 = 0x40, 0x00
                elif f == 36:
                    # Reverse direction to Left while keeping Y held in the same roll.
                    f0, f4 = 0x40 | DPAD_BIT[4], DPAD_BIT[4]
                else:
                    f0, f4 = 0x40 | DPAD_BIT[4], 0x00
                fx.step_frame(f0=f0, f4=f4, vel_idx=0x00)
            self.assertEqual(fx.get(0x7ECF05), 4, "Roll direction (Goron_RollDir) must have steered Left")
            self.assertEqual(
                len(fx.flips),
                1,
                f"Same-roll bounce-back double-flipped at {fx.flips}",
            )
            self.assertEqual(fx.get(0x7EC172), 1)

        # C. Deliberate second roll after releasing Y (uncurl -> idle -> new curl) flips again.
        with self.subTest(case="deliberate_second_roll_flips_again"):
            fx = self.make_fx()
            lx, ly = fx.start_position_for_leading_edge(sx, sy, face=6, lead_px=5)
            fx.setup_scene([(slot, sx, sy, 0)], lx, ly, face=6, color=0, indoors=1)
            # Roll #1: East through the switch (flips 0 -> 1).
            for f in range(52):
                fx.step_frame(f0=0x40, f4=0x40 if f == 0 else 0x00, vel_idx=0x00)
            self.assertEqual(len(fx.flips), 1)
            self.assertEqual(fx.get(0x7EC172), 1)
            fx.assert_indoor_peg_parity(self, 1)

            # Release Y to uncurl cleanly back to Idle (state 0).
            for _ in range(10):
                fx.step_frame(f0=0x00, f4=0x00, vel_idx=0x00)
            self.assertEqual(fx.get(0x7ECF03), 0, "Releasing Y must finish uncurl to Idle")

            # Turn Left and launch Roll #2 back through the switch (flips 1 -> 0).
            fx.put(0x2F, 4)
            for f in range(60):
                fx.step_frame(f0=0x40, f4=0x40 if f == 0 else 0x00, vel_idx=0x00)
            self.assertEqual(
                len(fx.flips),
                2,
                f"Deliberate second roll must flip once more, got flips={fx.flips}",
            )
            self.assertEqual(fx.get(0x7EC172), 0)
            fx.assert_indoor_peg_parity(self, 0)

    def test_roll_two_distinct_switches_and_stale_tempest_reset(self):
        """Two switches in one roll each flip once; same-tick indoor hits keep peg parity."""
        sx, sy = 5168, 4272

        # A. Staggered two switches (96 px apart) in one roll: each flips once, pegs stay synced.
        for indoors in (0, 1):
            with self.subTest(case="staggered_two_switches", indoors=indoors):
                fx = self.make_fx()
                lx, ly = fx.start_position_for_leading_edge(sx, sy, face=6, lead_px=5)
                fx.setup_scene(
                    [(2, sx, sy, 0), (5, sx + 96, sy, 0)],
                    lx,
                    ly,
                    face=6,
                    color=0,
                    indoors=indoors,
                )
                for f in range(105):
                    fx.step_frame(f0=0x40, f4=0x40 if f == 0 else 0x00, vel_idx=0x00)
                self.assertEqual(
                    len(fx.flips),
                    2,
                    f"Two distinct switches in one roll must flip twice total, got {fx.flips}",
                )
                self.assertEqual(fx.word16(0x7ECF58), (1 << 2) | (1 << 5))
                self.assertEqual(fx.get(0x7EC172), 0)
                if indoors:
                    fx.assert_indoor_peg_parity(self, 0)

        # B. Simultaneous two switches inside one hit point indoors: color & $11 cancel cleanly.
        with self.subTest(case="same_tick_two_switches_indoor_parity"):
            fx = self.make_fx()
            lx, ly = fx.start_position_for_leading_edge(sx, sy, face=6, lead_px=5)
            fx.setup_scene(
                [(2, sx, sy, 0), (5, sx, sy + 8, 0)],
                lx,
                ly,
                face=6,
                color=0,
                indoors=1,
            )
            for f in range(45):
                fx.step_frame(f0=0x40, f4=0x40 if f == 0 else 0x00, vel_idx=0x00)
            flip_calls = [s for s, tag in fx.events if tag == "ExtraMasks_FlipCrystalSwitch_Near"]
            self.assertEqual(
                len(flip_calls),
                2,
                f"Each overlapping switch must flip once on the same tick, got {flip_calls}",
            )
            self.assertEqual(flip_calls[0], flip_calls[1], "Both switches should flip on the same tick")
            self.assertEqual(fx.get(0x7EC172), 0)
            self.assertEqual(fx.word16(0x7ECF58), (1 << 2) | (1 << 5))
            fx.assert_indoor_peg_parity(self, 0)

        # C. Pre-seeded stale Tempest crystal bits ($FFFF) must clear when Goron roll launches.
        with self.subTest(case="stale_tempest_bits_cleared_on_roll_launch"):
            fx = self.make_fx()
            lx, ly = fx.start_position_for_leading_edge(sx, sy, face=6, lead_px=5)
            fx.setup_scene([(2, sx, sy, 0)], lx, ly, face=6, color=0, indoors=0)
            fx.word(0x7ECF58, 0xFFFF)
            for f in range(40):
                fx.step_frame(f0=0x40, f4=0x40 if f == 0 else 0x00, vel_idx=0x00)
            self.assertEqual(len(fx.flips), 1, "Roll launch must clear stale HelixTempest_CrystalHits")
            self.assertEqual(fx.word16(0x7ECF58), 1 << 2)

    def test_goron_punch_controls_single_flip_and_combo(self):
        """Control: Goron punch (row 590) stays single-flip and does not use roll bitset."""
        sx, sy = 5168, 4272
        slot = 0
        lx = sx - 16
        ly = sy
        for indoors in (0, 1):
            for hold_b in (False, True):
                with self.subTest(indoors=indoors, hold_b=hold_b):
                    fx = self.make_fx()
                    fx.setup_scene([(slot, sx, sy, 0)], lx, ly, face=6, color=0, indoors=indoors)
                    for f in range(45):
                        f4 = 0x80 if f == 0 else 0x00
                        f0 = 0x80 if (hold_b or f == 0) else 0x00
                        fx.step_frame(f0=f0, f4=f4, run_sword=True)
                    self.assertEqual(len(fx.flips), 1, f"Single punch flipped {fx.flips}")
                    self.assertEqual(fx.get(0x7EC172), 1)
                    self.assertEqual(fx.word16(0x7ECF58), 0, "Punch must not touch roll bitset")
                    if indoors:
                        fx.assert_indoor_peg_parity(self, 1)

        # Deliberate second punch after recovery + cooldown flips again.
        with self.subTest(case="combo_second_punch"):
            fx = self.make_fx()
            fx.setup_scene([(slot, sx, sy, 0)], lx, ly, face=6, color=0, indoors=1)
            for f in range(85):
                press = f in (0, 35)
                fx.step_frame(f0=0x80 if press else 0x00, f4=0x80 if press else 0x00, run_sword=True)
            self.assertEqual(len(fx.flips), 2, f"Two punches should flip twice, got {fx.flips}")
            self.assertEqual(fx.get(0x7EC172), 0)
            fx.assert_indoor_peg_parity(self, 0)

    def test_vanilla_sword_hit_control_single_flip(self):
        """Control: vanilla sword swing ($06EE15 -> $0EA0=$0F) still flips once cleanly."""
        sx, sy = 5168, 4272
        slot = 0
        fx = self.make_fx()
        fx.setup_scene([(slot, sx, sy, 0)], sx - 16, sy, face=6, color=0, indoors=1, mask=0, sword=1)
        for f in range(45):
            fx.step_frame(
                f0=0x80 if f == 0 else 0x00,
                f4=0x80 if f == 0 else 0x00,
                run_sword=True,
            )
        self.assertEqual(len(fx.flips), 1, f"Vanilla sword swing flipped {fx.flips}")
        self.assertEqual(fx.get(0x7EC172), 1)
        self.assertEqual(
            sum(1 for _, tag in fx.events if tag == "Sprite_ZeroDamageHit_06EE15"),
            1,
        )
        self.assertEqual(
            sum(1 for _, tag in fx.events if tag == "Sprite_1E_CrystalSwitch_Flip"),
            1,
        )
        fx.assert_indoor_peg_parity(self, 1)


if __name__ == "__main__":
    unittest.main()
