#!/usr/bin/env python3
"""Compiled 65816 LakeSNES verification for Goron punch vs. 10-frame crystal cooldown.

Reuses the controller-branch approach from
`~/src/hobby/oracle-of-secrets-scratch/beta-review-01a26756/wisdom/earned/switch/punch.py`
against real assembled 65816 code:
  - Core/Generated/extra_mask_sheets.asm + Masks/goron_mask.asm + Masks/extra_masks.asm
  - LinkItem_CheckForSwordSwing_Masks (extracted from Masks/mask_routines.asm at $079CD9)
  - Vanilla Sprite_1E_CrystalSwitch ($06B8D0), Sprite_CheckIfActive_Bank06 ($06D9EC),
    zero-damage weapon hit ($06EE15), Module07_16_UpdatePegs ($02972A), and
    Underworld_FlipCrystalPegAttribute ($01C22A)

Proves that a single Goron punch executes strictly 4 hit checks (Goron_PunchTimer 7..4),
finishing with 6+ frames of the 10-frame post-flip cooldown ($0EA0 = $0A from row 550)
still remaining for both tapped and continuously held B, indoors and outdoors.

Failing example: on master without row550_final.diff ($0EA0 seeded to $14), the Goron
punch tests fail with a second spurious flip at pre-decrement $0EA0 == $0B.
With row550_final.diff applied, all tests pass.

Bounded 65816 CPU verification only (no emulator gameplay, rendering, or ROM writes).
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
from d4_compiled_fight_check import Cpu, Fixture

PEG_BANKS = (0x7F2000, 0x7F2800, 0x7F3000, 0x7F3800)
SLOT_COORDS = ((5168, 4272), (5504, 4320), (5504, 4224))
FACE_OFFSETS = ((0, 18), (0, -16), (16, 0), (-16, 0))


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
    asar = shutil.which("asar") or str(ROOT.parent / "z3dk/build/src/z3asm/bin/z3asm")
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


class CrystalCooldownFixture(Fixture):
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.stubs = {}
        self.step = -1
        self.watch_slot = 0
        self.events: list[tuple[int, str]] = []
        self.hit_trace: list[tuple[int, int, int]] = []
        self.tracked: dict[int, str] = {}
        for sym in (
            "Goron_HandleBButton",
            "Goron_HitAtPoint_Near",
            "ExtraMasks_FlipCrystalSwitch_Near",
            "Sprite_1E_CrystalSwitch_Flip",
            "Underworld_FlipCrystalPegAttribute",
            "Sprite_ZeroDamageHit_06EE15",
        ):
            addr = self.addr(sym)
            assert addr is not None, f"Missing symbol {sym}"
            self.tracked[addr & 0x7FFFFF] = sym

    def word16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def set_word(self, addr: int, val: int):
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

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
                tag = self.tracked[pc24]
                if tag == "Goron_HitAtPoint_Near":
                    self.hit_trace.append(
                        (self.step, self.get(0x7ECF00), self.get(0x0EA0 + self.watch_slot))
                    )
                self.events.append((self.step, tag))
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"{label}: exceeded {limit} opcodes at ${c.k:02X}{c.pc:04X}")

    def setup_scene(
        self,
        slot: int = 0,
        face: int = 0,
        color: int = 0,
        off: int = 0,
        layer: int = 0,
        indoors: int = 1,
        mask: int = 0x0B,
        sword: int = 0,
    ):
        self.watch_slot = slot
        sx, sy = SLOT_COORDS[slot]
        dx, dy = FACE_OFFSETS[face // 2]
        for addr, val in (
            (0xA0, 138),
            (0x40C, 20),
            (0x22, sx + dx + off),
            (0x20, sy + dy),
            (0xFC2, sx + dx + off),
            (0xFC4, sy + dy),
            (0xE2, sx - 88),
            (0xE8, sy - 88),
        ):
            self.set_word(addr, val)
        for addr, val in (
            (0x10, 7 if indoors else 9),
            (0x1B, indoors),
            (0x2F, face),
            (0xEE, 0),
            (0x7EC172, color),
            (0x7EF075, 0x85),
            (0x02B2, mask),
            (0x7EF466, 1),
            (0x7EF36D, 24),
            (0x7EF359, sword),
            (0x24, 0xFF),
        ):
            self.put(addr, val)
        for addr, val in (
            (0xDD0, 9),
            (0xE20, 0x1E),
            (0xD10, sx & 0xFF),
            (0xD30, (sx >> 8) & 0xFF),
            (0xD00, sy & 0xFF),
            (0xD20, (sy >> 8) & 0xFF),
            (0xDF0, 28),
            (0xF20, layer),
            (0xB6B, 0x04),
        ):
            self.put(addr + slot, val)
        for bank in PEG_BANKS:
            self.set_word(bank, 0x6766)
            self.set_word(bank + 2, 0x6865)


class TestGoronPunchCrystalCooldown(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="oos-goron-crystal-cpu-")
        lib = load_lakesnes_lib(lakesnes=find_lakesnes(), root=ROOT, cpu_cls=Cpu)
        assert lib is not None
        cls.lib = lib
        cls.rom, cls.labels = _assemble(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def make_fx(self) -> CrystalCooldownFixture:
        fx = CrystalCooldownFixture(self.lib, self.rom, self.labels)
        self.addCleanup(fx.close)
        return fx

    def run_trial(
        self,
        *,
        slot: int = 0,
        face: int = 0,
        color: int = 0,
        pad: str = "tap",
        press_frames: tuple[int, ...] = (0,),
        off: int = 0,
        layer: int = 0,
        indoors: int = 1,
        mask: int = 0x0B,
        sword: int = 0,
        schedule: str = "active",
        order: str = "link_main",
        frames: int = 75,
    ) -> dict:
        fx = self.make_fx()
        fx.setup_scene(
            slot=slot,
            face=face,
            color=color,
            off=off,
            layer=layer,
            indoors=indoors,
            mask=mask,
            sword=sword,
        )
        flips: list[int] = []
        updates: list[int] = []
        released: list[int] = []
        prev = color
        first_press = min(press_frames) if press_frames else frames
        for t in range(frames):
            fx.step = t
            fx.put(0x1A, t & 0xFF)
            fx.put(0xFA0, slot)
            if pad == "already-held":
                fresh, held = False, True
            elif pad == "hold":
                fresh, held = (t in press_frames), (t >= first_press)
            else:
                fresh = t in press_frames
                held = fresh
            fx.put(0xF4, 0x80 if fresh else 0x00)
            fx.put(0xF0, 0x80 if held else 0x00)
            if fx.get(0x11) == 0:
                if order == "link_main":
                    fx.run_jsl("ExtraMasks_FrameTick", db=0x07)
                    fx.run_jsl("Link_CheckForSwordSwing_Entry", db=0x07)
                else:
                    fx.run_jsl("Link_CheckForSwordSwing_Entry", db=0x07)
                    fx.run_jsl("ExtraMasks_FrameTick", db=0x07)
            else:
                self.assertEqual(fx.get(0x11), 0x16)
                fx.run_jsl("Module07_16_UpdatePegs_Entry", db=0x02, limit=150000)
                if fx.get(0x11) == 0:
                    updates.append(t)
                if schedule == "continuous":
                    fx.run_jsl("ExtraMasks_FrameTick", db=0x07)
            fx.run_jsl("Sprite_1E_Tick_Entry", x=slot, db=0x06)
            curr = fx.get(0x7EC172)
            if curr != prev:
                flips.append(t)
                prev = curr
            self.assertEqual(fx.get(0x7EF075), 0x85)
            if fx.get(0x11) == 0 and fx.get(0x0EA0 + slot) == 0:
                released.append(t)
        return {
            "fx": fx,
            "flips": flips,
            "updates": updates,
            "released": released,
            "final_color": prev,
            "hit_trace": fx.hit_trace,
            "events": fx.events,
        }

    def assert_pegs_toggled(self, fx: CrystalCooldownFixture, count: int):
        want = 0x6667 if (count % 2) else 0x6766
        for bank in PEG_BANKS:
            self.assertEqual(fx.word16(bank), want)
            self.assertEqual(fx.word16(bank + 2), 0x6865)

    def test_goron_punch_tapped_single_flip_all_facings_and_modes(self):
        # Fails on master without row550_final.diff ($0EA0=$14 produces 2 flips).
        for indoors in (1, 0):
            for face in (0, 2, 4, 6):
                for color in (0, 1):
                    slot = (face // 2) % 3
                    with self.subTest(indoors=indoors, face=face, color=color, slot=slot):
                        r = self.run_trial(slot=slot, face=face, color=color, pad="tap", indoors=indoors)
                        self.assertEqual([tm for _, tm, _ in r["hit_trace"]], [7, 6, 5, 4])
                        self.assertEqual([rc for _, _, rc in r["hit_trace"]], [0, 9, 8, 7])
                        self.assertEqual(r["flips"], [7])
                        self.assertEqual(r["updates"], [23] if indoors else [])
                        self.assertEqual(r["final_color"], color ^ 1)
                        self.assertEqual(
                            [t for t, k in r["events"] if k == "Sprite_1E_CrystalSwitch_Flip"], []
                        )
                        self.assertEqual(
                            len([t for t, k in r["events"] if k == "ExtraMasks_FlipCrystalSwitch_Near"]),
                            4,
                        )
                        self.assertEqual(r["fx"].get(0x7ECF00), 0)
                        self.assertEqual(r["released"][-1], 74)
                        self.assert_pegs_toggled(r["fx"], 1 if indoors else 0)

    def test_goron_punch_held_b_strictly_4_hit_frames_and_single_flip(self):
        # Holding B across all 75 frames never extends or retriggers the 4-frame hit window.
        # Fails on master without row550_final.diff.
        for order in ("link_main", "punch_py"):
            for indoors, schedule in ((1, "active"), (1, "continuous"), (0, "active")):
                with self.subTest(order=order, indoors=indoors, schedule=schedule):
                    r = self.run_trial(
                        slot=0, face=0, color=0, pad="hold", indoors=indoors, schedule=schedule, order=order
                    )
                    t_hit = 7 if order == "link_main" else 6
                    want_recoils = [0, 10, 10, 10] if (indoors and schedule == "continuous") else [0, 9, 8, 7]
                    self.assertEqual([tm for _, tm, _ in r["hit_trace"]], [7, 6, 5, 4])
                    self.assertEqual([rc for _, _, rc in r["hit_trace"]], want_recoils)
                    self.assertEqual(r["flips"], [t_hit])
                    self.assertEqual(r["updates"], [t_hit + 16] if indoors else [])
                    self.assertEqual(
                        [t for t, k in r["events"] if k == "Sprite_1E_CrystalSwitch_Flip"], []
                    )
                    self.assertEqual(r["fx"].get(0x7ECF00), 0)
                    self.assert_pegs_toggled(r["fx"], 1 if indoors else 0)

    def test_negative_controls_already_held_miss_and_wrong_layer(self):
        r_held = self.run_trial(slot=2, face=2, color=1, pad="already-held", indoors=1)
        self.assertEqual(r_held["hit_trace"], [])
        self.assertEqual(r_held["flips"], [])
        self.assertEqual(r_held["updates"], [])
        self.assertEqual(r_held["fx"].get(0x7ECF00), 0)
        self.assert_pegs_toggled(r_held["fx"], 0)

        for label, kwargs in (("out_of_range", {"off": 14}), ("wrong_layer", {"layer": 1})):
            with self.subTest(case=label):
                r = self.run_trial(slot=1, face=6, color=0, pad="hold", indoors=1, **kwargs)
                self.assertEqual([tm for _, tm, _ in r["hit_trace"]], [7, 6, 5, 4])
                self.assertEqual(
                    [t for t, k in r["events"] if k == "ExtraMasks_FlipCrystalSwitch_Near"], []
                )
                self.assertEqual(r["flips"], [])
                self.assertEqual(r["updates"], [])
                self.assert_pegs_toggled(r["fx"], 0)

    def test_goron_punch_repeated_combo_and_deliberate_second_punch(self):
        # Press during active frame (Goron_PunchTimer == 4 at t=26) is rejected by CMP #$04 : BCS .exit.
        r_early = self.run_trial(slot=0, face=0, color=0, pad="tap", press_frames=(0, 26), frames=95)
        self.assertEqual([t for t, _, _ in r_early["hit_trace"]], [7, 24, 25, 26])
        self.assertEqual(r_early["flips"], [7])
        self.assertEqual(r_early["updates"], [23])
        self.assertEqual(r_early["fx"].get(0x7ECF01) & 1, 0)
        self.assert_pegs_toggled(r_early["fx"], 1)

        # Earliest accepted combo press (Goron_PunchTimer == 3 at t=27): 6f windup clears the remaining
        # 6f of the 10f cooldown, so Punch #2 lands its first hit after $0EA0 == 0 (1 flip per punch).
        r_combo = self.run_trial(slot=0, face=0, color=0, pad="tap", press_frames=(0, 27), frames=95)
        self.assertEqual([t for t, _, _ in r_combo["hit_trace"]], [7, 24, 25, 26, 34, 51, 52, 53])
        self.assertEqual(r_combo["flips"], [7, 34])
        self.assertEqual(r_combo["updates"], [23, 50])
        self.assertEqual(r_combo["fx"].get(0x7ECF01) & 1, 1)
        self.assert_pegs_toggled(r_combo["fx"], 2)

        # Deliberate 2nd punch well after cooldown expires ($0EA0 == 0 at t=32, 2nd press at t=40).
        r_second = self.run_trial(slot=0, face=0, color=0, pad="tap", press_frames=(0, 40), frames=95)
        self.assertEqual([t for t, _, _ in r_second["hit_trace"]], [7, 24, 25, 26, 47, 64, 65, 66])
        self.assertEqual(r_second["flips"], [7, 47])
        self.assertEqual(r_second["updates"], [23, 63])
        self.assert_pegs_toggled(r_second["fx"], 2)

        # Outdoors earliest accepted combo press (Goron_PunchTimer == 3 at t=11).
        r_ow = self.run_trial(
            slot=0, face=0, color=0, pad="tap", press_frames=(0, 11), indoors=0, frames=60
        )
        self.assertEqual([t for t, _, _ in r_ow["hit_trace"]], [7, 8, 9, 10, 18, 19, 20, 21])
        self.assertEqual(r_ow["flips"], [7, 18])
        self.assertEqual(r_ow["updates"], [])
        self.assertEqual(r_ow["fx"].get(0x7ECF01) & 1, 1)

    def test_vanilla_sword_hit_on_crystal_switch_control(self):
        # Unmasked Link with Fighter Sword takes the vanilla $079CD9 + $06EE15 ($0EA0=$0F) path.
        for pad in ("tap", "hold"):
            for color in (0, 1):
                with self.subTest(pad=pad, color=color):
                    r = self.run_trial(
                        slot=0, face=0, color=color, pad=pad, indoors=1, mask=0x00, sword=1, frames=60
                    )
                    self.assertEqual(r["flips"], [5])
                    self.assertEqual(r["updates"], [21])
                    self.assertEqual(r["final_color"], color ^ 1)
                    self.assertEqual(
                        [t for t, k in r["events"] if k == "Sprite_ZeroDamageHit_06EE15"], [0]
                    )
                    self.assertEqual(
                        [t for t, k in r["events"] if k == "Sprite_1E_CrystalSwitch_Flip"], [5]
                    )
                    self.assertEqual(r["hit_trace"], [])
                    self.assertEqual(
                        [t for t, k in r["events"] if k == "Goron_HandleBButton"], []
                    )
                    self.assertEqual(
                        [t for t, k in r["events"] if k == "ExtraMasks_FlipCrystalSwitch_Near"], []
                    )
                    self.assertEqual(r["fx"].get(0x7ECF00), 0)
                    self.assertEqual(r["fx"].get(0x012F), 0x25)
                    self.assert_pegs_toggled(r["fx"], 1)

    def test_unpatched_recoil_20_causes_second_flip_control(self):
        # Direct compiled control on Sprite_1E_CrystalSwitch ($06B930):
        # seeding $0EA0=$14 (pre-row-550) flips a second time at pre-dec $0B (t=24);
        # seeding $0EA0=$0A (row 550) never hits $0B and stays at 1 flip.
        for seed, want_countdown, want_updates, want_color, want_swaps in (
            (0x14, [24], [15, 40], 0, 2),
            (0x0A, [], [15], 1, 1),
        ):
            with self.subTest(seed=hex(seed)):
                fx = self.make_fx()
                fx.setup_scene(slot=0, face=0, color=0, indoors=1)
                fx.put(0x0EA0, seed)
                fx.put(0x7EC172, 1)
                fx.put(0x11, 0x16)
                updates: list[int] = []
                for t in range(60):
                    fx.step = t
                    fx.put(0x1A, t & 0xFF)
                    fx.put(0xFA0, 0)
                    if fx.get(0x11) == 0x16:
                        fx.run_jsl("Module07_16_UpdatePegs_Entry", db=0x02, limit=150000)
                        if fx.get(0x11) == 0:
                            updates.append(t)
                    fx.run_jsl("Sprite_1E_Tick_Entry", x=0, db=0x06)
                self.assertEqual(
                    [t for t, k in fx.events if k == "Sprite_1E_CrystalSwitch_Flip"], want_countdown
                )
                self.assertEqual(updates, want_updates)
                self.assertEqual(fx.get(0x7EC172), want_color)
                self.assert_pegs_toggled(fx, want_swaps)


if __name__ == "__main__":
    unittest.main()
