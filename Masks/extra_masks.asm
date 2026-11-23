; ==============================================================================
; Equipment 3x3 Extra Masks (#7 Stalfos, #8 Frog, #9 Fierce Deity) &
; Extra Magic Rings (#7 Mana, #8 Charge, #9 Whisp) Runtime (Bank $6C:D000..$6C:FFFF)
; ==============================================================================
; Lives exclusively in Bank $6C:D000..$6C:FFFF (12 KiB right after Wardrobe
; $6CC000..$6CC707), keeping Bank $2B / Bank $2D delta minimal!
;
; Strictly disjoint resources:
;   - Mask 4BPP Sheets + SP-7 Palettes: Banks $7B (Stalfos), $7C (Frog), $7D (Fierce Deity)
;     via Core/Generated/extra_mask_sheets.asm ($XX:8000..EFFF sheet, $XX:F000..F01F SP-7).
;   - SRAM ($7EF466..$7EF46A, FreeBlock_Dreams checksummed):
;       StalfosMaskOwned ($7EF466), FrogMaskOwned ($7EF467), FierceDeityMaskOwned ($7EF468),
;       FOUNDRINGS_EX ($7EF469), MAGICRINGS_EX ($7EF46A).
;       RingSlot1 ($7EF3A3) holds $08=Mana, $09=Charge, $0A=Whisp.
;   - Volatile WRAM ($7ECF00..$7ECF1F in UNUSED_7EC900).
;
; Bank $6C (>= $40) does NOT mirror low WRAM ($0000-$1FFF). Every routine either
; uses 24-bit .l / DP .b addressing or explicitly switches DBR=$7E (restoring
; caller DBR before exit), and preserves caller M/X widths.
; ==============================================================================

if not(defined("EQUIP_EXTRA_SRAM_DEFINED"))
  StalfosMaskOwned     = $7EF466
  FrogMaskOwned        = $7EF467
  FierceDeityMaskOwned = $7EF468
  FOUNDRINGS_EX        = $7EF469
  MAGICRINGS_EX        = $7EF46A
  !RingEx_Mana         = $01
  !RingEx_Charge       = $02
  !RingEx_Whisp        = $04
  !RingEx_AllMask      = $07
endif

if not(defined("EXTRA_MASK_WRAM_DEFINED"))
  ExtraMask_WramStart  = $7ECF00
  StalfosBone_Active   = $7ECF00
  StalfosBone_Timer    = $7ECF01
  StalfosBone_Dir      = $7ECF02
  StalfosBone_XLo      = $7ECF03
  StalfosBone_XHi      = $7ECF04
  StalfosBone_YLo      = $7ECF05
  StalfosBone_YHi      = $7ECF06
  StalfosBone_Cooldown = $7ECF07
  StalfosBone_AreaKey  = $7ECF08
  FrogTongue_State     = $7ECF09
  FrogTongue_Length    = $7ECF0A
  FrogTongue_Dir       = $7ECF0B
  FrogTongue_TipXLo    = $7ECF0C
  FrogTongue_TipXHi    = $7ECF0D
  FrogTongue_TipYLo    = $7ECF0E
  FrogTongue_TipYHi    = $7ECF0F
  FrogTongue_Cooldown  = $7ECF10
  FrogTongue_GrabSlot  = $7ECF11
  HelixBeam_Active     = $7ECF12
  HelixBeam_Timer      = $7ECF13
  HelixBeam_Dir        = $7ECF14
  HelixBeam_XLo        = $7ECF15
  HelixBeam_XHi        = $7ECF16
  HelixBeam_YLo        = $7ECF17
  HelixBeam_YHi        = $7ECF18
  HelixBeam_AreaKey    = $7ECF19
  HelixBeam_SpinPhase  = $7ECF1A
  ManaRing_Timer       = $7ECF1B
  FrogTongue_Hold      = $7ECF1C
  HelixTempest_Timer   = $7ECF1D
  HelixTempest_Dist    = $7ECF1E
  HelixTempest_WaveMask = $7ECF1F
  HelixTempest_SavedDir = $7ECF20
  HelixTempest_AreaKey = $7ECF21
  HelixTempest_XLo     = $7ECF22
  HelixTempest_XHi     = $7ECF23
  HelixTempest_YLo     = $7ECF24
  HelixTempest_YHi     = $7ECF25
  ExtraMask_WramEnd    = $7ECF28
endif

!EXTRA_MASKS_DEFINED    = 1

!MaskID_Stalfos         = $0B
!MaskID_Frog            = $0C
!MaskID_FierceDeity     = $0D

!MaskBank_Stalfos       = $7B
!MaskBank_Frog          = $7C
!MaskBank_FierceDeity   = $7D
!MaskPal_Offset         = $F000

!RingID_Mana            = $08
!RingID_Charge          = $09
!RingID_Whisp           = $0A

!ExtraOamAllocB         = $0DBA84 ; vanilla OAM_AllocateFromRegionB (behind Link)
!ExtraOamAllocC         = $0DBA88 ; vanilla OAM_AllocateFromRegionC (front of Link)
!ExtraOamAllocD         = $0DBA8C ; vanilla OAM_AllocateFromRegionD (preserves DBR)

!StalfosBone_Frames     = 32      ; 32 * 3 px = 96 px range
!StalfosBone_Damage     = 4
!StalfosBone_CD         = 14

!FrogTongue_MaxLen      = 56      ; 56 px elastic reach (7 frames out, 3 hold, 7 back)
!FrogTongue_Step        = 8
!FrogTongue_HoldFrames  = 3
!FrogTongue_CD          = 18

!HelixBeam_Frames       = 40      ; 40 * 4 px = 160 px fast beam
!HelixBeam_Speed        = 4
!HelixBeam_Damage       = 8
!HelixBeam_MpCost       = 4

!HelixTempest_MpCost    = 8       ; Fierce Deity Y ability: 8 MP 360-deg spin + 4 radial beams
!HelixTempest_Frames    = 28
!HelixTempest_SpinEnd   = 13      ; Timer 28..13 spins Link 360 deg x2
!HelixTempest_SlashDmg  = 10
!HelixTempest_WaveDmg   = 8
!HelixTempest_MaxDist   = 112

!ManaRing_Interval      = 96      ; +1 MP every 96 frames (~1.6s) up to $80

; ==============================================================================
; Vanilla Hooks (minimal, byte-asserted, zero Bank $2B/$2D bloat)
; ==============================================================================
pushpc

; 1. Sprite_AttemptDamageToLinkPlusRecoil ($06F3DB): Stalfos undead immunity + Whisp bubble/spike guard.
;    Replaces 6 bytes: LDA.w $031F : ORA.w $037B (followed by BNE .no_damage at $06F3E1).
org $06F3DB ; @hook module=Masks name=ExtraMasks_ContactDamageGuard kind=jsl target=ExtraMasks_ContactDamageGuard expected_m=8 expected_x=8 protected_size=6
  assert read3($06F3DB) == $031FAD && read3($06F3DE) == $037B0D, "Sprite_AttemptDamageToLinkPlusRecoil entry moved"
  JSL ExtraMasks_ContactDamageGuard|$800000
  NOP #2
assert pc() == $06F3E1

; 2. Link_HandleVelocity shallow-water slosh check ($07E2AB): Frog Mask Amphibian Wet Stride.
;    Replaces 7 bytes: LDA.b $5E : STA.b $00 : LDA.w $0351 (followed by BEQ .reset_recoils at $07E2B2).
org $07E2AB ; @hook module=Masks name=FrogMask_WetStrideCheck kind=jsl target=FrogMask_WetStrideCheck expected_m=8 expected_x=8 protected_size=7
  assert read4($07E2AB) == $00855EA5 && read3($07E2AF) == $0351AD, "Link_HandleVelocity slosh check moved"
  JSL FrogMask_WetStrideCheck|$800000
  NOP #3
assert pc() == $07E2B2

; 3. HandleSwordControls spin-attack charge timer ($079E4C): Charge Ring 2x spin charge ($79).
;    Replaces 4 bytes: INC.b $79 : LDA.b $79 (followed by CMP.b #$30 at $079E50).
org $079E4C ; @hook module=Items name=ChargeRing_TickSpinCharge kind=jsl target=ChargeRing_TickSpinCharge expected_m=8 expected_x=8 protected_size=4
  assert read4($079E4C) == $79A579E6, "HandleSwordControls spin-charge INC $79 moved"
  JSL ChargeRing_TickSpinCharge|$800000
assert pc() == $079E50

; 4. Sprite_15_Antifairy / Sprite_77_Antifairy magic drain ($06A522): Whisp Ring bubble drain guard.
;    Replaces 4 bytes: LDA.l $7EF36E.
org $06A522 ; @hook module=Items name=WhispRing_AntifairyDrain kind=jml target=WhispRing_AntifairyDrain expected_m=8 expected_x=8 protected_size=4
  assert read4($06A522) == $7EF36EAF, "Antifairy magic drain load moved"
  JML WhispRing_AntifairyDrain|$800000
assert pc() == $06A526

; 5. Sprite_D1_BunnyBeam curse hit ($1D863A): Whisp Ring jinx/curse guard.
;    Replaces 5 bytes: STZ.w $0DD0,X : LDA.b #$80.
org $1D863A ; @hook module=Items name=WhispRing_BunnyBeamGuard kind=jml target=WhispRing_BunnyBeamGuard expected_m=8 expected_x=8 protected_size=5
  assert read3($1D863A) == $0DD09E && read2($1D863D) == $80A9, "BunnyBeam hit sequence moved"
  JML WhispRing_BunnyBeamGuard|$800000
  NOP
assert pc() == $1D863F

; ==============================================================================
; Bank $6C:D000..$6C:FFFF Exclusive Code & Tables (12 KiB slice after Wardrobe)
; ==============================================================================
org $6CD000 ; @manifest-org-bank=$6C
ExtraMasks_Bank6CStart:

; ------------------------------------------------------------------------------
; 1. EQUIPMENT 3x3 MENU HELPERS (slots 29..34: Stalfos, Frog, FD, Mana, Charge, Whisp)
; ------------------------------------------------------------------------------

; In: M/X=8, A = slot (29..34 / $1D..$22). Out: A = 1 if owned else 0, Z reflects A. Keeps X/Y/DBR.
EquipExt_Owned:
{
  CMP.b #$1D : BNE .chk_frog
    LDA.l StalfosMaskOwned : CMP.b #$01 : BEQ .yes
    BRA .no
.chk_frog
  CMP.b #$1E : BNE .chk_fd
    LDA.l FrogMaskOwned : CMP.b #$01 : BEQ .yes
    BRA .no
.chk_fd
  CMP.b #$1F : BNE .chk_mana
    LDA.l FierceDeityMaskOwned : CMP.b #$01 : BEQ .yes
    BRA .no
.chk_mana
  CMP.b #$20 : BNE .chk_charge
    LDA.l MAGICRINGS_EX : AND.b #!RingEx_Mana : BNE .yes
    BRA .no
.chk_charge
  CMP.b #$21 : BNE .chk_whisp
    LDA.l MAGICRINGS_EX : AND.b #!RingEx_Charge : BNE .yes
    BRA .no
.chk_whisp
  CMP.b #$22 : BNE .no
    LDA.l MAGICRINGS_EX : AND.b #!RingEx_Whisp : BNE .yes
.no
  LDA.b #$00
  RTL
.yes
  LDA.b #$01
  RTL
}

; In: M/X=8, A = owned (0/1), Y = slot (29..34 / $1D..$22), X = slot*2 (low byte).
; Draws 2x2 tilemap for slots 29..34 directly into $7E1108 + Menu_Equipment_Pos[slot].
; Out: SEP #$30, preserves caller DBR.
EquipExt_DrawSlotIcon:
{
  PHB : PHK : PLB
  PHA                                   ; 1,S = owned flag (0/1)
  REP #$30
  TYA : AND.w #$00FF
  ASL : TAX
  LDA.l Menu_Equipment_Pos, X : TAX     ; X = tilemap offset
  SEP #$20
  PLA : BEQ .blank
  REP #$20
  TYA : AND.w #$00FF : SEC : SBC.w #$001D
  ASL #3 : TAY                          ; Y = (slot - 29) * 8
  LDA.w EquipExt_IconGfx+0, Y : STA.l $7E1108, X
  LDA.w EquipExt_IconGfx+2, Y : STA.l $7E110A, X
  LDA.w EquipExt_IconGfx+4, Y : STA.l $7E1148, X
  LDA.w EquipExt_IconGfx+6, Y : STA.l $7E114A, X
  SEP #$30
  PLB
  RTL
.blank
  REP #$20
  LDA.w #$20F5
  STA.l $7E1108, X
  STA.l $7E110A, X
  STA.l $7E1148, X
  STA.l $7E114A, X
  SEP #$30
  PLB
  RTL
}

; 6 x 4-word (8 B) tilemaps for Row 3 Masks (29..31) & Row 3 Unique-Corner Rings (32..34):
;   - Stalfos Mask (4t, Pal 2 Warm Ivory; AHE $066/$067/$076/$077 on $01C/$028/$02D/$030)
;   - Frog Mask (2t H-flip, Pal 7 Green; orig_frog on $048/$050)
;   - Fierce Deity Mask (2t H-flip, Pal 3 Blue/White; Thunder Wool 14px shape on $056/$061)
;   - Mana Ring (Pal 3 band + Pal 7 TL Magic Drop $148)
;   - Charge Ring (Pal 5 band + Pal 5 TL Lightning Bolt $16E)
;   - Whisp Ring (Pal 4 band + Pal 3 TL Ward/Skull $16F)
EquipExt_IconGfx:
  dw $281C, $2828, $282D, $2830 ; 29 Stalfos Mask
  dw $3C48, $7C48, $3C50, $7C50 ; 30 Frog Mask
  dw $2C56, $6C56, $2C61, $6C61 ; 31 Fierce Deity Mask (credit: Thunder Wool shape)
  dw $3D48, $2C4A, $AC49, $AC4A ; 32 Mana Ring   (Pal 3 band + Pal 7 TL $148)
  dw $356E, $344A, $B449, $B44A ; 33 Charge Ring (Pal 5 band + Pal 5 TL $16E)
  dw $2D6F, $304A, $B049, $B04A ; 34 Whisp Ring  (Pal 4 band + Pal 3 TL $16F)

; HUD Y-box icon table for Extra Masks ($0023 Stalfos, $0024 Frog, $0025 Fierce Deity).
; Note: HUD Pal 2 ($28xx) matches Equipment Menu Pal 2 ($28xx) warm bone ivory for Stalfos!
ExtraMasks_HudIconGfx:
  dw $281C, $2828, $282D, $2830 ; $23 Stalfos Mask (HUD Pal 2 warm bone ivory)
  dw $3C48, $7C48, $3C50, $7C50 ; $24 Frog Mask    (emerald green)
  dw $2C56, $6C56, $2C61, $6C61 ; $25 Fierce Deity (azure/white)

; Draw worn Extra Mask icon into HUD Y-box ($7EC776/$7EC778/$7EC7B6/$7EC7B8).
; In:  M16/X16, X = virtual HUD item ID ($0023..$0025).
; Out: M16/X16, preserves Y, DBR.
ExtraMasks_HudDrawY_Long:
{
  TXA : SEC : SBC.w #$0023 : ASL #3 : TAX
  LDA.l ExtraMasks_HudIconGfx+0, X : STA.l $7EC776
  LDA.l ExtraMasks_HudIconGfx+2, X : STA.l $7EC778
  LDA.l ExtraMasks_HudIconGfx+4, X : STA.l $7EC7B6
  LDA.l ExtraMasks_HudIconGfx+6, X : STA.l $7EC7B8
  RTL
}

; Draws footer name ($7E1692, 14 tiles) for slots 29..34, and for Row 3 Rings (32..34)
; also draws the centered 18-tile description on Row 23 ($7E1000+menu_offset(23,7)),
; strictly clear of Row 3 cursor boxes (which end at Row 22).
; In: M/X=8, $7E020B = slot (29..34). Out: SEP #$30, preserves DBR.
EquipExt_DrawNameAndDesc:
{
  PHB : PHP
  SEP #$30
  LDA.l $7E020B : SEC : SBC.b #$1D : CMP.b #$06 : BCS .done
  PHA                                   ; 1,S = ext index 0..5
  LDA.b #$7E : PHA : PLB                ; DBR = $7E for menu tilemap writes
  REP #$30
  LDA $01,S : AND.w #$00FF : ASL : TAX
  LDA.l EquipExt_NamePtrs, X : TAX
  LDY.w #$0000
.name_loop
  LDA.l $6C0000, X : STA.w $1692, Y
  INX #2 : INY #2 : CPY.w #$001C : BCC .name_loop
  SEP #$30
  PLA : CMP.b #$03 : BCC .done          ; 0..2 = masks (footer only), 3..5 = rings (+row 23 desc)
  SEC : SBC.b #$03
  REP #$30
  AND.w #$00FF : ASL : TAX
  LDA.l EquipExt_RingDescPtrs, X : TAX
  LDY.w #$0000
.desc_loop
  LDA.l $6C0000, X : STA.w $1000+menu_offset(23,7), Y
  INX #2 : INY #2 : CPY.w #$0024 : BCC .desc_loop
.done
  SEP #$30
  PLP : PLB
  RTL
}

EquipExt_NamePtrs:
  dw EquipExt_Name29, EquipExt_Name30, EquipExt_Name31
  dw EquipExt_Name32, EquipExt_Name33, EquipExt_Name34
EquipExt_RingDescPtrs:
  dw EquipExt_Desc32, EquipExt_Desc33, EquipExt_Desc34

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
  '.' = $256A
  ':' = $256B
  '_' = $20F5
EquipExt_Name29: dw "_STALFOS_MASK_"
EquipExt_Name30: dw "__FROG_MASK___"
EquipExt_Name31: dw "_FIERCE_DEITY_"
EquipExt_Name32: dw "__MANA_RING___"
EquipExt_Name33: dw "_CHARGE_RING__"
EquipExt_Name34: dw "__WHISP_RING__"

; 18-tile centered Row 23 descriptions (cols 7..24, clear of Row 3 boxes ending Row 22)
EquipExt_Desc32: dw "__REGENERATES_MP__"
EquipExt_Desc33: dw "_FAST_SPIN_CHARGE_"
EquipExt_Desc34: dw "_JINX_._SPIKE_SAFE"
pulltable

; ------------------------------------------------------------------------------
; 2. MASK LIFECYCLE, BINDING, AND PALETTE DISPATCH ($0B Stalfos, $0C Frog, $0D FD)
; ------------------------------------------------------------------------------

; Clears all volatile Extra Mask / Ring WRAM ($7ECF00..$7ECF27) and releases any
; active Frog Tongue / Helix Tempest stance locks cleanly.
; Preserves A (16-bit), X (16-bit), Y (16-bit), DBR, P.
ExtraMasks_ClearAll:
{
  PHP : REP #$30 : PHA : PHX
  SEP #$20
  ; Release movement/facing lock only if Frog Tongue or Helix Tempest held it!
  LDA.l FrogTongue_State : ORA.l HelixTempest_Timer : BEQ .clr_wram
    LDA.b #$00 : STA.l $7E02E4
    LDA.l $7E0050 : AND.b #$FE : STA.l $7E0050
.clr_wram
  LDX.w #(ExtraMask_WramEnd-ExtraMask_WramStart-1)
  LDA.b #$00
.clr
  STA.l ExtraMask_WramStart, X
  DEX : BPL .clr
  LDA.b #$FF : STA.l FrogTongue_GrabSlot
  REP #$30 : PLX : PLA : PLP
  RTL
}

; Called from MaskBinding_Get when BoundMask is 7..9.
; In: M/X=8, A = BoundMask (7..9). Out: A = validated BoundMask (7..9) or 0, Z reflects A. Keeps X/Y.
ExtraMasks_BindingGet:
{
  CMP.b #$07 : BNE .chk8
    LDA.l StalfosMaskOwned : CMP.b #$01 : BNE .none
    LDA.b #$07 : RTL
.chk8
  CMP.b #$08 : BNE .chk9
    LDA.l FrogMaskOwned : CMP.b #$01 : BNE .none
    LDA.b #$08 : RTL
.chk9
  CMP.b #$09 : BNE .none
    LDA.l FierceDeityMaskOwned : CMP.b #$01 : BNE .none
    LDA.b #$09 : RTL
.none
  LDA.b #$00
  RTL
}

; Called from Palette_ArmorAndGloves when !CurrentMask is $0B, $0C, or $0D.
; Sets $BC to $7B/$7C/$7D and uploads SP-7 from $XX:F000 via Mask_LoadSp7PaletteTimed.
; In: M/X=8, A = !CurrentMask ($0B/$0C/$0D). Out: SEP #$30, preserves X/Y/DBR.
ExtraMasks_ApplyPalette:
{
  PHP : REP #$10 : PHX : PHY : PHB
  SEP #$20
  SEC : SBC.b #!MaskID_Stalfos
  CMP.b #$03 : BCS .done
  REP #$20 : AND.w #$00FF : TAX : SEP #$20
  LDA.l ExtraMasks_BankTable, X
  STA.b $BC                             ; set active Link 4BPP bank ($7B/$7C/$7D)
  LDX.w #!MaskPal_Offset                ; $F000 in mask bank (32 B w/ $0000 word-0)
  ; Mask_LoadSp7PaletteTimed preserves DP/DBR/X/Y/P; A = bank, X = offset (M=8, X=16).
  JSL Mask_LoadSp7PaletteTimed
.done
  REP #$10 : PLB : PLY : PLX : PLP
  RTL
}

ExtraMasks_BankTable:
  db !MaskBank_Stalfos, !MaskBank_Frog, !MaskBank_FierceDeity

; ------------------------------------------------------------------------------
; 3. GAMEPLAY HOOKS (Contact Guard, Wet Stride, Melee Boost, Helix Beam, Rings)
; ------------------------------------------------------------------------------

; Hook at $06F3DB (Sprite_AttemptDamageToLinkPlusRecoil, M/X=8, X=sprite slot, DBR=$06).
; Replaces LDA.w $031F : ORA.w $037B (followed by BNE .no_damage at $06F3E1).
; Returns A != 0 (Z=0) to block both contact damage AND recoil. Keeps X/Y/DBR.
ExtraMasks_ContactDamageGuard:
{
  LDA.l $7E031F
  ORA.l $7E037B
  BNE .blocked

  ; 1. Stalfos Mask ($0B) Undead Faction Disguise: undead sprites deal no contact damage/recoil.
  LDA.l $7E02B2 : CMP.b #!MaskID_Stalfos : BNE .chk_whisp
  LDA.l StalfosMaskOwned : CMP.b #$01 : BNE .chk_whisp
    LDA.l $7E0E20, X
    JSR ExtraMasks_IsUndeadSprite_Near
    BCS .blocked

.chk_whisp
  ; 2. Whisp Ring ($0A): immune to Antifairy/Bubble ($15,$77,$82), BunnyBeam ($D1), Spike Blocks ($7D,$8A).
  LDA.l RingSlot1 : CMP.b #!RingID_Whisp : BNE .allow
    LDA.l $7E0E20, X
    JSR ExtraMasks_IsWhispHazard_Near
    BCS .blocked

.allow
  LDA.b #$00
  RTL
.blocked
  LDA.b #$01
  RTL
}

; In: M/X=8, A = sprite type ($0E20,X). Out: C=1 if undead faction, C=0 otherwise. Keeps X/Y/DBR.
ExtraMasks_IsUndeadSprite_Near:
{
  PHX
  LDX.b #(Stalfos_UndeadTableEnd-Stalfos_UndeadTable-1)
.loop
  CMP.l Stalfos_UndeadTable, X : BEQ .yes
  DEX : BPL .loop
  PLX : CLC : RTS
.yes
  PLX : SEC : RTS
}

; Exact verified vanilla ALTTP + Oracle undead sprite IDs (usdasm bank_06/1E + registry.csv):
;   $02 StalfosHead, $19 Poe, $7C GreenStalfos, $85 YellowStalfos, $8B Gibdo,
;   $91 StalfosKnight, $A7 Stalfos (+thrown bone), $B4 Oracle NightPoe, $D3 Stal
Stalfos_UndeadTable:
  db $02, $19, $7C, $85, $8B, $91, $A7, $B4, $D3
Stalfos_UndeadTableEnd:

; In: M/X=8, A = sprite type. Out: C=1 if Whisp Ring bubble/jinx/spike hazard. Keeps X/Y/DBR.
ExtraMasks_IsWhispHazard_Near:
{
  PHX
  LDX.b #(Whisp_HazardTableEnd-Whisp_HazardTable-1)
.loop
  CMP.l Whisp_HazardTable, X : BEQ .yes
  DEX : BPL .loop
  PLX : CLC : RTS
.yes
  PLX : SEC : RTS
}

; Verified vanilla bubble/jinx/spike hazard sprites:
;   $15 Antifairy, $77 Antifairy, $7D BigSpike, $82 AntifairyCircle, $8A SpikeBlock, $D1 BunnyBeam
Whisp_HazardTable:
  db $15, $77, $7D, $82, $8A, $D1
Whisp_HazardTableEnd:

; Hook at $07E2AB (Link_HandleVelocity, M/X=8, DBR=$07).
; Replaces LDA.b $5E : STA.b $00 : LDA.w $0351 (followed by BEQ .reset_recoils at $07E2B2).
; Frog Mask ($0C) suppresses shallow-water/bog slosh ($0351 == $01) for full dry-land speed!
FrogMask_WetStrideCheck:
{
  LDA.b $5E : STA.b $00
  LDA.l $7E0351
  CMP.b #$01 : BNE .done                ; keep $00 (dry) and $02 (tall grass) untouched
  LDA.l $7E02B2 : CMP.b #!MaskID_Frog : BNE .slosh
  LDA.l FrogMaskOwned : CMP.b #$01 : BNE .slosh
    LDA.b #$00                          ; Z=1 -> BEQ .reset_recoils (full speed in shallow water!)
    RTL
.slosh
  LDA.b #$01
.done
  ORA.b #$00                            ; ensure Z reflects A
  RTL
}

; Called from MagicRing_CheckForPower ($06EDC0, M/X=8, A = calculated damage).
; Fierce Deity Mask ($0D) boosts melee sword classes 1..3 by +$10 (clamped <= $E8).
; Keeps X/Y/DBR.
ExtraMasks_FierceDeityMeleeBoost:
{
  PHA
  LDA.l $7E02B2 : CMP.b #!MaskID_FierceDeity : BNE .keep
  LDA.l FierceDeityMaskOwned : CMP.b #$01 : BNE .keep
  LDA.l $7E0CF2 : CMP.b #$04 : BCS .keep
                  CMP.b #$01 : BCC .keep
  PLA
  CMP.b #$01 : BCC .ret                 ; preserve $00 immunity
  CMP.b #$E9 : BCS .ret                 ; preserve $E9..$FF special damage codes
  CLC : ADC.b #$10
  CMP.b #$E9 : BCC .ret
    LDA.b #$E8                          ; clamp safely below special codes
.ret
  RTL
.keep
  PLA
  RTL
}

; Called from MagicRing_CheckForLight ($079C77, M/X=8) on every sword swing!
; If wearing owned Fierce Deity Mask ($0D) and MP >= 4 (and no Helix Beam already flying),
; spends 4 MP and fires a fast glowing Double Helix Energy Beam at ANY HP (even low HP!).
; Out: C=1 if Helix Beam fired (suppressing duplicate vanilla sword beam), C=0 otherwise.
; Keeps X/Y/DBR.
ExtraMasks_TryFireHelixBeam:
{
  LDA.l $7E02B2 : CMP.b #!MaskID_FierceDeity : BNE .no
  LDA.l FierceDeityMaskOwned : CMP.b #$01 : BNE .no
  LDA.l HelixBeam_Active : BNE .no
  LDA.l MagicPower : CMP.b #!HelixBeam_MpCost : BCC .no

  ; Spend 4 MP (works at any HP — distinct from Light Ring!)
  SEC : SBC.b #!HelixBeam_MpCost : STA.l MagicPower

  LDA.b #$01 : STA.l HelixBeam_Active
  LDA.b #!HelixBeam_Frames : STA.l HelixBeam_Timer
  LDA.b $2F : AND.b #$06 : STA.l HelixBeam_Dir
  LDA.b #$00 : STA.l HelixBeam_SpinPhase

  ; Spawn at Link center (LinkX + 8, LinkY + 8)
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : STA.l HelixBeam_XLo
  LDA.b $20 : CLC : ADC.w #$0008 : STA.l HelixBeam_YLo
  SEP #$20

  ; Area/room stamp so room transitions cancel stale beams
  LDA.b $1B : BNE .in_room
    LDA.b $8A : BRA .stamp
.in_room
  LDA.b $A0
.stamp
  STA.l HelixBeam_AreaKey
  LDA.b #$37 : STA.l $7E012E            ; SFX2.37 (HandleSwordControls) Master Sword energy beam
  SEC
  RTL
.no
  CLC
  RTL
}

; Called from MagicRings_CheckForHeart ($07810C, M/X=8, once per frame).
; Mana Ring (!RingID_Mana = $08): +1 MP every 96 frames (~1.6s), capped at $80.
; Keeps X/Y/DBR.
ExtraRings_CheckMana:
{
  LDA.l RingSlot1 : CMP.b #!RingID_Mana : BNE .reset
  LDA.l MagicPower : CMP.b #$80 : BCS .reset
  LDA.l ManaRing_Timer : INC A
  CMP.b #!ManaRing_Interval : BCC .store
    LDA.b #$00 : STA.l ManaRing_Timer
    LDA.l MagicPower : INC A : STA.l MagicPower
    RTL
.store
  STA.l ManaRing_Timer
  RTL
.reset
  LDA.b #$00 : STA.l ManaRing_Timer
  RTL
}

; Hook at $079E4C (HandleSwordControls, M/X=8).
; Charge Ring (!RingID_Charge = $09): increments vanilla spin-charge timer $79 twice
; per frame (24 frames vs 48), stopping squarely on $30 so the vanilla charged-spin
; chime + sparkle at $079E50 always fire cleanly!
ChargeRing_TickSpinCharge:
{
  INC.b $79
  LDA.l RingSlot1 : CMP.b #!RingID_Charge : BNE .done
  LDA.b $79
  CMP.b #$30 : BEQ .done                ; never skip the exact $30 charged trigger
  CMP.b #$40 : BCS .done                ; respect vanilla $40 cap
    INC.b $79
.done
  LDA.b $79                             ; replay displaced LDA.b $79 for CMP #$30
  RTL
}

; Hook at $06A522 (Sprite_15_Antifairy / Sprite_77_Antifairy, M/X=8, DBR=$06).
; Whisp Ring (!RingID_Whisp = $0A) prevents Bubble/Antifairy magic drain & SFX!
WhispRing_AntifairyDrain:
{
  LDA.l RingSlot1 : CMP.b #!RingID_Whisp : BNE .vanilla
    JML $06A538                         ; .dont_drain_magic
.vanilla
  LDA.l $7EF36E
  JML $06A526
}

; Hook at $1D863A (Sprite_D1_BunnyBeam, M/X=8, DBR=$1D, X=sprite slot).
; Whisp Ring (!RingID_Whisp = $0A) blocks BunnyBeam jinx/curse state!
WhispRing_BunnyBeamGuard:
{
  LDA.l RingSlot1 : CMP.b #!RingID_Whisp : BNE .vanilla
    JML $1D8647                         ; .no_hit (curse blocked!)
.vanilla
  STZ.w $0DD0, X                        ; caller DBR=$1D mirrors low WRAM
  LDA.b #$80
  JML $1D863F
}

; Optional Vasu appraisal + unfound helper for FOUNDRINGS_EX -> MAGICRINGS_EX.
; Called from MagicRing_GrantUnfound only when all 6 base rings ($3F) are exhausted.
; In: M/X=8, stack untouched. Out: C=1 if an EX ring bit was granted into FOUNDRINGS_EX, else C=0.
ExtraRings_GrantUnfoundEx:
{
  ; Refuse if any EX ring already awaits appraisal
  LDA.l MAGICRINGS_EX : EOR.b #$FF : AND.l FOUNDRINGS_EX : AND.b #!RingEx_AllMask : BNE .none
  ; Find unfound & unowned EX ring candidates (bits $01/$02/$04)
  LDA.l FOUNDRINGS_EX : ORA.l MAGICRINGS_EX : EOR.b #$FF : AND.b #!RingEx_AllMask : BEQ .none
  ; Pick lowest available bit cleanly (deterministic & fast)
  BIT.b #!RingEx_Mana : BNE .pick_mana
  BIT.b #!RingEx_Charge : BNE .pick_charge
    LDA.b #!RingEx_Whisp : BRA .store
.pick_mana
    LDA.b #!RingEx_Mana : BRA .store
.pick_charge
    LDA.b #!RingEx_Charge
.store
  ORA.l FOUNDRINGS_EX : STA.l FOUNDRINGS_EX
  SEC : RTL
.none
  CLC : RTL
}

; ------------------------------------------------------------------------------
; 4. STALFOS BONE TOSS, FROG ELASTIC TONGUE LASH, & FIERCE DEITY HELIX BEAM
; ------------------------------------------------------------------------------

; Internal gameplay controllability guard. In: M/X=8, DBR=$7E. Out: C=1 ok, C=0 blocked.
ExtraMasks_CanAct_Near:
{
  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
              CMP.b #$09 : BEQ .mod_ok
              CMP.b #$0B : BNE .no
.mod_ok
  LDA.b $11 : ORA.b $6C : ORA.b $5D : ORA.b $46 : BNE .no
  LDA.w $0FFC : ORA.w $02E4 : ORA.w $0301 : ORA.w $037A : BNE .no
  LDA.w $0308 : ORA.w $0376 : ORA.w $0377 : BNE .no
  SEC : RTS
.no
  CLC : RTS
}

; Called from MaskBinding_Tick (M/X=8) every gameplay frame.
; Handles Y-button activation for:
;   - Stalfos ($0B): 8-direction Boomerang-style Bone Toss (vanilla $2F/$3F bone)
;   - Frog ($0C):    4-direction mouth-anchored Elastic Tongue Lash
;   - Fierce Deity ($0D): 8 MP Helix Tempest Spin (360-deg vortex + 4 radial Helix Beams)
; Preserves X, Y, DBR.
ExtraMasks_YActionTick:
{
  PHP : PHX : PHY : PHB
  SEP #$30
  LDA.b #$7E : PHA : PLB                ; DBR = $7E for WRAM access

  LDA.w $02B2
  CMP.b #!MaskID_Stalfos : BEQ .stalfos
  CMP.b #!MaskID_Frog : BNE + : BRL .frog : +
  CMP.b #!MaskID_FierceDeity : BNE + : BRL .fierce_deity : +
  BRL .done

.stalfos
  LDA.l StalfosMaskOwned : CMP.b #$01 : BEQ + : BRL .done : +
  LDA.b $F4 : AND.b #$40 : BNE + : BRL .done : +
  LDA.b #$40 : TRB.b $F4                ; Stalfos owns Y while transformed
  JSR ExtraMasks_CanAct_Near : BCS + : BRL .done : +
  LDA.l StalfosBone_Active : BEQ + : BRL .done : +
  LDA.l StalfosBone_Cooldown : BEQ + : BRL .done : +

  LDA.b #$01 : STA.l StalfosBone_Active
  LDA.b #!StalfosBone_Frames : STA.l StalfosBone_Timer
  LDA.b #!StalfosBone_CD : STA.l StalfosBone_Cooldown

  ; 8-direction Boomerang-style aim from held D-pad ($F0 & $0F), fallback to $2F facing.
  LDA.b $F0 : AND.b #$0F : TAX
  LDA.l Stalfos_DpadToDir8, X
  BPL .sb_store_dir
    LDA.b $2F : LSR A : AND.b #$03 : TAX
    LDA.l Stalfos_FacingToDir8, X
.sb_store_dir
  STA.l StalfosBone_Dir

  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : STA.l StalfosBone_XLo
  LDA.b $20 : CLC : ADC.w #$0008 : STA.l StalfosBone_YLo
  SEP #$20
  LDA.b $1B : BNE .sb_room
    LDA.b $8A : BRA .sb_stamp
.sb_room
  LDA.b $A0
.sb_stamp
  STA.l StalfosBone_AreaKey
  LDA.b #$02 : STA.w $012E              ; SFX2.02 (Stalfos_ThrowBone) bone throw whoosh
  BRL .done

.frog
  LDA.l FrogMaskOwned : CMP.b #$01 : BEQ + : BRL .done : +
  LDA.b $F4 : AND.b #$40 : BNE + : BRL .done : +
  LDA.b #$40 : TRB.b $F4                ; Frog owns Y while transformed
  JSR ExtraMasks_CanAct_Near : BCS + : BRL .done : +
  LDA.l FrogTongue_State : BEQ + : BRL .done : +
  LDA.l FrogTongue_Cooldown : BEQ + : BRL .done : +

  LDA.b #$01 : STA.l FrogTongue_State   ; extending
  LDA.b #!FrogTongue_Step : STA.l FrogTongue_Length
  LDA.b #$00 : STA.l FrogTongue_Hold
  LDA.b #!FrogTongue_CD : STA.l FrogTongue_Cooldown
  LDA.b #$FF : STA.l FrogTongue_GrabSlot
  LDA.b $2F : AND.b #$06 : STA.l FrogTongue_Dir
  ; Brief crisp stance lock so Frog Link stays planted behind his mouth-anchored tongue.
  LDA.b #$01 : TSB.b $50 : STA.w $02E4
  LDA.b #$02 : STA.w $02E3
  JSR FrogTongue_UpdateTip_Near
  LDA.b #$0A : STA.w $012E              ; SFX2.0A (Ancilla1F_Hookshot) snappy elastic tongue whip
  BRL .done

.fierce_deity
  LDA.l FierceDeityMaskOwned : CMP.b #$01 : BEQ + : BRL .done : +
  LDA.b $F4 : AND.b #$40 : BNE + : BRL .done : +
  LDA.b #$40 : TRB.b $F4                ; Fierce Deity owns Y (Helix Tempest Spin)
  JSR ExtraMasks_CanAct_Near : BCS + : BRL .done : +
  LDA.l HelixTempest_Timer : BEQ + : BRL .done : +
  LDA.l MagicPower : CMP.b #!HelixTempest_MpCost : BCS .fd_mp_ok
    LDA.b #$3C : STA.w $012E            ; SFX2.3C insufficient MP buzz
    BRA .done
.fd_mp_ok
  SEC : SBC.b #!HelixTempest_MpCost : STA.l MagicPower

  LDA.b #!HelixTempest_Frames : STA.l HelixTempest_Timer
  LDA.b #$08 : STA.l HelixTempest_Dist
  LDA.b #$0F : STA.l HelixTempest_WaveMask ; all 4 radial beams (U, D, L, R) active
  LDA.b $2F : AND.b #$06 : STA.l HelixTempest_SavedDir
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : STA.l HelixTempest_XLo
  LDA.b $20 : CLC : ADC.w #$0008 : STA.l HelixTempest_YLo
  SEP #$20
  LDA.b $1B : BNE .fd_room
    LDA.b $8A : BRA .fd_stamp
.fd_room
  LDA.b $A0
.fd_stamp
  STA.l HelixTempest_AreaKey
  LDA.b #$01 : TSB.b $50 : STA.w $02E4  ; lock stance briefly for spin burst
  LDA.b #$02 : STA.w $02E3
  LDA.b #$37 : STA.w $012E              ; SFX2.37 Master Sword energy burst
  LDA.b #$2A : STA.w $012F              ; SFX3.2A radial tempest spin shimmer

.done
  PLB : PLY : PLX : PLP
  RTL
}

; Held D-pad ($F0 & $0F: bit0=R, bit1=L, bit2=D, bit3=U) -> 8-way direction (0=U..7=UL, $FF=fallback).
Stalfos_DpadToDir8:
  ;     00   01R  02L  03RL 04D  05DR 06DL 07   08U  09UR 0AUL 0B   0CUD 0D   0E   0F
  db $FF, $02, $06, $FF, $04, $03, $05, $FF, $00, $01, $07, $FF, $FF, $FF, $FF, $FF
; Link $2F>>1 (0=U, 1=D, 2=L, 3=R) -> 8-way dir (0=U, 4=D, 6=L, 2=R).
Stalfos_FacingToDir8:
  db $00, $04, $06, $02

; Per-frame runtime tick called from LinkMain_FrameHook (M/X=8).
; Preserves A/X/Y/DBR/P.
ExtraMasks_FrameTick:
{
  PHP : REP #$30 : PHA : PHX : PHY : PHB
  SEP #$30
  LDA.b #$7E : PHA : PLB                ; DBR = $7E for WRAM/Sprite access

  ; Cooldowns
  LDA.l StalfosBone_Cooldown : BEQ + : DEC : STA.l StalfosBone_Cooldown : +
  LDA.l FrogTongue_Cooldown  : BEQ + : DEC : STA.l FrogTongue_Cooldown  : +

  ; Whisp Ring passive jinx/curse guard: suppress temporary BunnyBeam curse trigger ($03F6)
  LDA.l RingSlot1 : CMP.b #!RingID_Whisp : BNE .after_whisp
    STZ.w $03F6
.after_whisp

  ; Stalfos Mask passive undead aggro pacification (within 80 px)
  LDA.w $02B2 : CMP.b #!MaskID_Stalfos : BNE .after_undead
  LDA.l StalfosMaskOwned : CMP.b #$01 : BNE .after_undead
    JSR Stalfos_PacifyUndead_Near
.after_undead

  ; Active projectiles, tongue lash, and Fierce Deity Helix Tempest Spin
  LDA.l StalfosBone_Active : BEQ + : JSR StalfosBone_Tick_Near  : +
  LDA.l FrogTongue_State   : BEQ + : JSR FrogTongue_Tick_Near   : +
  LDA.l HelixBeam_Active   : BEQ + : JSR HelixBeam_Tick_Near    : +
  LDA.l HelixTempest_Timer : BEQ + : JSR HelixTempest_Tick_Near : +

  REP #$30 : PLB : PLY : PLX : PLA : PLP
  RTL
}

; Damps chase velocity of active nearby undead sprites so they ignore Stalfos Link.
; In: M/X=8, DBR=$7E. Uses DP $00-$03.
Stalfos_PacifyUndead_Near:
{
  LDY.b #$0F
.loop
  LDA.w SprState, Y : CMP.b #$09 : BNE .next
  LDA.w SprRecoil, Y : BNE .next        ; don't freeze hit knockback
  LDA.w SprType, Y
  JSR ExtraMasks_IsUndeadSprite_Near : BCC .next

  ; Check Manhattan distance |sprX - LinkX| < 80 && |sprY - LinkY| < 80
  LDA.w SprX, Y : STA.b $00 : LDA.w SprXH, Y : STA.b $01
  REP #$20
  LDA.b $00 : SEC : SBC.b $22
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #80 : BCS .next_sep
  SEP #$20
  LDA.w SprY, Y : STA.b $00 : LDA.w SprYH, Y : STA.b $01
  REP #$20
  LDA.b $00 : SEC : SBC.b $20
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #80 : BCS .next_sep
  SEP #$20

  ; Undead ally peacefully ignores disguised Stalfos Link
  LDA.b #$00
  STA.w SprYSpeed, Y
  STA.w SprXSpeed, Y
  BRA .next

.next_sep
  SEP #$20
.next
  DEY : BMI .done
  BRL .loop
.done
  RTS
}

; Shared helper: flip Crystal Switch sprite in slot Y (M/X=8, DBR=$7E).
ExtraMasks_FlipCrystalSwitch_Near:
{
  LDA.w SprRecoil, Y : BNE .already
  LDA.b #$14 : STA.w SprRecoil, Y
  LDA.l $7EC172 : EOR.b #$01 : STA.l $7EC172
  LDA.b $1B : BEQ +
    LDA.b #$16 : STA.b $11              ; trigger vanilla UW red/blue barrier swap
  +
  LDA.b #$25 : STA.w $012F              ; SFX3.25 crystal switch chime
.already
  RTS
}

; Shared helper: apply projectile damage (A = dmg) + recoil along dir ($06 = 0,2,4,6) to sprite Y.
; In: M/X=8, DBR=$7E, Y = sprite slot, A = damage, $06 = direction (0,2,4,6).
ExtraMasks_DamageSprite_Near:
{
  STA.b $07
  LDA.w SprHealth, Y : SEC : SBC.b $07
  BEQ .kill : BCC .kill
    STA.w SprHealth, Y
    LDA.b #$10 : STA.w SprRecoil, Y     ; hit flash + recoil frames
    LDA.b #$08 : STA.w $012F            ; SFX3.08 (Sprite_ApplyCalculatedDamage) enemy hit
    BRA .knock
.kill
  LDA.b #$00 : STA.w SprHealth, Y
  LDA.b #$06 : STA.w SprState, Y        ; vanilla normal death state
  LDA.b #$0F : STA.w SprDeath, Y        ; death animation countdown
  LDA.b #$08 : STA.w $012F              ; SFX3.08 enemy kill hit
.knock
  LDX.b $06
  LDA.l ExtraMasks_RecoilY, X : STA.w SprYRecoil, Y
  LDA.l ExtraMasks_RecoilX, X : STA.w SprXRecoil, Y
  RTS
}

; Recoil speed tables indexed by $2F facing (0=U, 2=D, 4=L, 6=R)
ExtraMasks_RecoilY:
  db $E0, $00, $20, $00, $00, $00, $00, $00
ExtraMasks_RecoilX:
  db $00, $00, $00, $00, $E0, $00, $20, $00

; Shared hitbox test: checks if point ($00..$01 X, $02..$03 Y) is within 14 px of
; sprite Y center (SprX+8, SprY+8). In: M/X=8, DBR=$7E. Out: C=1 overlap, C=0 miss.
ExtraMasks_HitSpritePoint_Near:
{
  LDA.w SprState, Y : CMP.b #$09 : BNE .miss
  LDA.w SprPause, Y : ORA.w SprDeath, Y : BNE .miss
  LDA.w SprFloor, Y : CMP.b $EE : BNE .miss

  LDA.w SprX, Y : STA.b $04 : LDA.w SprXH, Y : STA.b $05
  REP #$20
  LDA.b $04 : CLC : ADC.w #$0008 : SEC : SBC.b $00
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #14 : BCS .miss_sep
  SEP #$20
  LDA.w SprY, Y : STA.b $04 : LDA.w SprYH, Y : STA.b $05
  REP #$20
  LDA.b $04 : CLC : ADC.w #$0008 : SEC : SBC.b $02
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #14 : BCS .miss_sep
  SEP #$20
  SEC : RTS
.miss_sep
  SEP #$20
.miss
  CLC : RTS
}

; 8-direction signed velocity tables for Stalfos Bone (0=U, 1=UR, 2=R, 3=DR, 4=D, 5=DL, 6=L, 7=UL)
Stalfos_VelX16:
  dw $0000, $0002, $0003, $0002, $0000, $FFFE, $FFFD, $FFFE
Stalfos_VelY16:
  dw $FFFD, $FFFE, $0000, $0002, $0003, $0002, $0000, $FFFE
; Map 8-way dir (0..7) -> cardinal recoil index (0=U, 2=D, 4=L, 6=R)
Stalfos_Dir8ToRecoil:
  db $00, $06, $06, $02, $02, $04, $04, $00

; Stalfos Bone Toss per-frame tick (8-direction Boomerang flight; DBR=$7E, M/X=8).
StalfosBone_Tick_Near:
{
  ; Cancel on room/area change
  LDA.b $1B : BNE .chk_rm
    LDA.b $8A : BRA .cmp_key
.chk_rm
  LDA.b $A0
.cmp_key
  CMP.l StalfosBone_AreaKey : BEQ +
    BRL .kill_bone
  +

  ; Advance along 8-way velocity (cardinal 3 px/f, diagonal 2,2 px/f)
  LDA.l StalfosBone_Dir : AND.b #$07 : ASL A : TAX
  REP #$20
  LDA.l StalfosBone_XLo : CLC : ADC.l Stalfos_VelX16, X : STA.l StalfosBone_XLo : STA.b $00
  LDA.l StalfosBone_YLo : CLC : ADC.l Stalfos_VelY16, X : STA.l StalfosBone_YLo : STA.b $02
  SEP #$20

  ; Scan sprites for crystal switch ($1E) or hittable foe
  LDY.b #$0F
.scan
  JSR ExtraMasks_HitSpritePoint_Near : BCS +
    BRL .next
  +
  LDA.w SprType, Y : CMP.b #$1E : BNE .not_sw
    JSR ExtraMasks_FlipCrystalSwitch_Near
    BRA .kill_bone
.not_sw
  ; Ignore pickups ($D8..$EB), harmless ($0E40 bit 7), impervious ($0E60 bit 6)
  CMP.b #$D8 : BCS .next
  LDA.w SprNbrOAM, Y : BMI .next
  LDA.w SprGfxProps, Y : BIT.b #$40 : BNE .next
    LDA.l StalfosBone_Dir : AND.b #$07 : TAX
    LDA.l Stalfos_Dir8ToRecoil, X : STA.b $06
    LDA.b #!StalfosBone_Damage
    JSR ExtraMasks_DamageSprite_Near
    BRA .kill_bone
.next
  DEY : BPL .scan

  ; Decrement flight timer (~96 px range)
  LDA.l StalfosBone_Timer : DEC A : STA.l StalfosBone_Timer
  BNE .ret
.kill_bone
  LDA.b #$00 : STA.l StalfosBone_Active : STA.l StalfosBone_Timer
.ret
  RTS
}

; Mouth-anchored Frog Tongue root offsets (world coords relative to LinkX $22 / LinkY $20)
; Indexed by FrogTongue_Dir (0=U, 2=D, 4=L, 6=R).
FrogTongue_MouthOffX16:
  dw $0004, $0004, $FFFC, $000C         ; U:+4, D:+4, L:-4, R:+12
FrogTongue_MouthOffY16:
  dw $FFFC, $000B, $0008, $0008         ; U:-4, D:+11, L:+8, R:+8

; Recomputes FrogTongue_TipX/Y (center of tip 8x8 tile) from Frog's actual mouth + Length along Dir.
; In: M/X=8, DBR=$7E.
FrogTongue_UpdateTip_Near:
{
  LDA.l FrogTongue_Length : SEC : SBC.b #$04 : BPL + : LDA.b #$04 : +
  STA.b $04 : STZ.b $05                 ; $04 = dist from mouth root to tip center
  LDA.l FrogTongue_Dir : AND.b #$06 : TAX
  REP #$20
  LDA.b $22 : CLC : ADC.l FrogTongue_MouthOffX16, X : CLC : ADC.w #$0004 : STA.b $00
  LDA.b $20 : CLC : ADC.l FrogTongue_MouthOffY16, X : CLC : ADC.w #$0004 : STA.b $02
  TXA
  CMP.w #$0000 : BEQ .u
  CMP.w #$0002 : BEQ .d
  CMP.w #$0004 : BEQ .l
    ; Right
    LDA.b $00 : CLC : ADC.b $04 : STA.l FrogTongue_TipXLo
    LDA.b $02 : STA.l FrogTongue_TipYLo
    SEP #$20 : RTS
.u
    LDA.b $00 : STA.l FrogTongue_TipXLo
    LDA.b $02 : SEC : SBC.b $04 : STA.l FrogTongue_TipYLo
    SEP #$20 : RTS
.d
    LDA.b $00 : STA.l FrogTongue_TipXLo
    LDA.b $02 : CLC : ADC.b $04 : STA.l FrogTongue_TipYLo
    SEP #$20 : RTS
.l
    LDA.b $00 : SEC : SBC.b $04 : STA.l FrogTongue_TipXLo
    LDA.b $02 : STA.l FrogTongue_TipYLo
    SEP #$20 : RTS
}

; Frog Elastic Tongue Lash per-frame tick (DBR=$7E, M/X=8).
; States: 1=extending, 3=brief 3-frame snap hold, 2=retracting.
FrogTongue_Tick_Near:
{
  ; Cancel cleanly if player unmasked off Frog or lost control
  LDA.w $02B2 : CMP.b #!MaskID_Frog : BNE .abort
  LDA.b $11 : ORA.b $6C : ORA.b $46 : BNE .abort

  ; Keep Frog Link planted cleanly behind his tongue while lashing
  LDA.b #$01 : TSB.b $50 : STA.w $02E4
  LDA.b #$02 : STA.w $02E3

  LDA.l FrogTongue_State
  CMP.b #$01 : BEQ .extending
  CMP.b #$03 : BEQ .holding
  CMP.b #$02 : BNE .abort
    BRL .retracting
.abort
  LDA.b #$00 : STA.l FrogTongue_State : STA.l FrogTongue_Length : STA.l FrogTongue_Hold
  LDA.b #$FF : STA.l FrogTongue_GrabSlot
  STZ.w $02E4
  LDA.b #$01 : TRB.b $50
  RTS

.holding
  JSR FrogTongue_UpdateTip_Near
  LDA.l FrogTongue_Hold : BEQ .end_hold
  DEC A : STA.l FrogTongue_Hold
  BNE .hold_wait
.end_hold
  LDA.b #$02 : STA.l FrogTongue_State   ; transition hold -> smooth retract
.hold_wait
  RTS

.extending
  LDA.l FrogTongue_Length : CLC : ADC.b #!FrogTongue_Step
  CMP.b #!FrogTongue_MaxLen : BCC .len_ok
    LDA.b #!FrogTongue_MaxLen
    STA.l FrogTongue_Length
    LDA.b #$03 : STA.l FrogTongue_State ; brief crisp hold at max reach
    LDA.b #!FrogTongue_HoldFrames : STA.l FrogTongue_Hold
    BRA .check_tip
.len_ok
  STA.l FrogTongue_Length

.check_tip
  JSR FrogTongue_UpdateTip_Near
  REP #$20
  LDA.l FrogTongue_TipXLo : STA.b $00
  LDA.l FrogTongue_TipYLo : STA.b $02
  SEP #$20

  ; Scan active sprites: 1) Pickups ($D8..$E5), 2) Crystal Switch ($1E), 3) Light foes (stun+nudge)
  LDY.b #$0F
.scan
  JSR ExtraMasks_HitSpritePoint_Near : BCS +
    BRL .next
  +
  LDA.w SprType, Y

  ; 1. Floor Pickups ($D8..$E5: Heart, Rupees, Bombs, Magic, Arrows, Fairy, Keys)
  CMP.b #$D8 : BCC .not_pickup
  CMP.b #$E6 : BCS .not_pickup
    TYA : STA.l FrogTongue_GrabSlot
    LDA.b #$02 : STA.l FrogTongue_State ; retract pickup straight to Link!
    LDA.b #$0B : STA.w $012F            ; chirp SFX
    BRL .pull_grabbed

.not_pickup
  ; 2. Crystal Switch ($1E)
  CMP.b #$1E : BNE .not_switch
    JSR ExtraMasks_FlipCrystalSwitch_Near
    LDA.b #$03 : STA.l FrogTongue_State
    LDA.b #$02 : STA.l FrogTongue_Hold
    RTS

.not_switch
  ; 3. Light/normal foes: stun + nudge
  LDA.w SprNbrOAM, Y : BMI .next        ; skip harmless NPCs
  LDA.w SprGfxProps, Y : BIT.b #$40 : BNE .next ; skip impervious
  LDA.w SprTileDie, Y : BIT.b #$02 : BNE .next  ; skip bosses
    LDA.b #$0B : STA.w SprState, Y      ; vanilla frozen/stunned state
    LDA.b #$40 : STA.w SprTimerA, Y
    LDA.b #$30 : STA.w SprStunTimer, Y
    LDA.b #$0A : STA.w SprRecoil, Y
    LDA.l FrogTongue_Dir : AND.b #$06 : TAX
    LDA.l ExtraMasks_RecoilY, X : STA.w SprYRecoil, Y
    LDA.l ExtraMasks_RecoilX, X : STA.w SprXRecoil, Y
    JSR FrogTongue_NudgeSprite_Near
    LDA.b #$28 : STA.w $012E            ; SFX2.28 (SpriteModule_Stunned) enemy stun
    LDA.b #$03 : STA.l FrogTongue_State
    LDA.b #$02 : STA.l FrogTongue_Hold
    RTS

.next
  DEY : BMI +
    BRL .scan
  +
  RTS

.retracting
  LDA.l FrogTongue_Length : SEC : SBC.b #!FrogTongue_Step
  BEQ .finish : BCC .finish
    STA.l FrogTongue_Length
    JSR FrogTongue_UpdateTip_Near
.pull_grabbed
    LDA.l FrogTongue_GrabSlot : BMI .ret
    TAY
    LDA.w SprState, Y : CMP.b #$09 : BNE .drop_grab
      ; Pull grabbed pickup cleanly with tongue tip
      REP #$20
      LDA.l FrogTongue_TipXLo : SEC : SBC.w #$0004
      SEP #$20 : STA.w SprX, Y : XBA : STA.w SprXH, Y
      REP #$20
      LDA.l FrogTongue_TipYLo : SEC : SBC.w #$0004
      SEP #$20 : STA.w SprY, Y : XBA : STA.w SprYH, Y
      RTS
.drop_grab
    LDA.b #$FF : STA.l FrogTongue_GrabSlot
.ret
    RTS

.finish
  ; Snap grabbed pickup straight to Link's body so vanilla collects it immediately!
  LDA.l FrogTongue_GrabSlot : BMI .finish_clear
  TAY
  LDA.w SprState, Y : CMP.b #$09 : BNE .finish_clear
    LDA.b $22 : STA.w SprX, Y
    LDA.b $23 : STA.w SprXH, Y
    LDA.b $20 : STA.w SprY, Y
    LDA.b $21 : STA.w SprYH, Y
.finish_clear
  LDA.b #$00 : STA.l FrogTongue_State : STA.l FrogTongue_Length : STA.l FrogTongue_Hold
  LDA.b #$FF : STA.l FrogTongue_GrabSlot
  STZ.w $02E4
  LDA.b #$01 : TRB.b $50
  RTS
}

; Nudges sprite Y by +/- 4 px along FrogTongue_Dir (M/X=8, DBR=$7E).
FrogTongue_NudgeSprite_Near:
{
  LDA.w SprX, Y : STA.b $04 : LDA.w SprXH, Y : STA.b $05
  LDA.w SprY, Y : STA.b $06 : LDA.w SprYH, Y : STA.b $07
  LDA.l FrogTongue_Dir : AND.b #$06
  REP #$20 : AND.w #$0006
  CMP.w #$0000 : BEQ .nu
  CMP.w #$0002 : BEQ .nd
  CMP.w #$0004 : BEQ .nl
    LDA.b $04 : CLC : ADC.w #$0004 : STA.b $04 : BRA .store
.nu
    LDA.b $06 : SEC : SBC.w #$0004 : STA.b $06 : BRA .store
.nd
    LDA.b $06 : CLC : ADC.w #$0004 : STA.b $06 : BRA .store
.nl
    LDA.b $04 : SEC : SBC.w #$0004 : STA.b $04
.store
  SEP #$20
  LDA.b $04 : STA.w SprX, Y : LDA.b $05 : STA.w SprXH, Y
  LDA.b $06 : STA.w SprY, Y : LDA.b $07 : STA.w SprYH, Y
  RTS
}

; Fierce Deity Double Helix Energy Beam per-frame tick (B sword swing; DBR=$7E, M/X=8).
HelixBeam_Tick_Near:
{
  LDA.b $1B : BNE .chk_rm
    LDA.b $8A : BRA .cmp_key
.chk_rm
  LDA.b $A0
.cmp_key
  CMP.l HelixBeam_AreaKey : BEQ +
    BRL .kill_beam
  +

  LDA.l HelixBeam_SpinPhase : INC A : STA.l HelixBeam_SpinPhase
  LDA.l HelixBeam_Dir : AND.b #$06
  REP #$20 : AND.w #$0006
  CMP.w #$0000 : BEQ .mv_u
  CMP.w #$0002 : BEQ .mv_d
  CMP.w #$0004 : BEQ .mv_l
    LDA.l HelixBeam_XLo : CLC : ADC.w #!HelixBeam_Speed : STA.l HelixBeam_XLo : BRA .moved
.mv_u
    LDA.l HelixBeam_YLo : SEC : SBC.w #!HelixBeam_Speed : STA.l HelixBeam_YLo : BRA .moved
.mv_d
    LDA.l HelixBeam_YLo : CLC : ADC.w #!HelixBeam_Speed : STA.l HelixBeam_YLo : BRA .moved
.mv_l
    LDA.l HelixBeam_XLo : SEC : SBC.w #!HelixBeam_Speed : STA.l HelixBeam_XLo
.moved
  LDA.l HelixBeam_XLo : STA.b $00
  LDA.l HelixBeam_YLo : STA.b $02
  SEP #$20

  LDY.b #$0F
.scan
  JSR ExtraMasks_HitSpritePoint_Near : BCS +
    BRL .next
  +
  LDA.w SprType, Y : CMP.b #$1E : BNE .not_sw
    JSR ExtraMasks_FlipCrystalSwitch_Near
    BRA .kill_beam
.not_sw
  CMP.b #$D8 : BCS .next
  LDA.w SprNbrOAM, Y : BMI .next
  LDA.w SprGfxProps, Y : BIT.b #$40 : BNE .next
    LDA.l HelixBeam_Dir : STA.b $06
    LDA.b #!HelixBeam_Damage
    JSR ExtraMasks_DamageSprite_Near
    BRA .kill_beam
.next
  DEY : BPL .scan

  LDA.l HelixBeam_Timer : DEC A : STA.l HelixBeam_Timer
  BNE .ret
.kill_beam
  LDA.b #$00 : STA.l HelixBeam_Active : STA.l HelixBeam_Timer
.ret
  RTS
}

; Fierce Deity Y Ability — Helix Tempest Spin per-frame tick (DBR=$7E, M/X=8).
; First 16 frames (Timer 28..13): 360-deg spin burst + 32px melee vortex (10 dmg).
; Full 28 frames (Dist 8..112): 4 expanding radial Helix Beams (U, D, L, R; 8 dmg each).
HelixTempest_SpinDirs:
  db $02, $04, $00, $06                 ; D -> L -> U -> R crisp 360 spin
HelixTempest_WaveBits:
  db $01, $02, $04, $08
HelixTempest_WaveRecoil:
  db $00, $02, $04, $06                 ; U, D, L, R

HelixTempest_Tick_Near:
{
  ; Cancel on room/area change, transition, or leaving Fierce Deity mask
  LDA.b $1B : BNE .chk_rm
    LDA.b $8A : BRA .cmp_key
.chk_rm
  LDA.b $A0
.cmp_key
  CMP.l HelixTempest_AreaKey : BEQ + : BRL .abort : +
  LDA.b $11 : BEQ + : BRL .abort : +

  LDA.l HelixTempest_Timer
  CMP.b #!HelixTempest_SpinEnd : BCC .after_spin

  ; 1. Spin burst phase (Timer 28..13): rotate Link facing + 32px melee AoE slash!
  LDA.w $02B2 : CMP.b #!MaskID_FierceDeity : BNE .release_spin
  LDA.b #$01 : TSB.b $50 : STA.w $02E4
  LDA.b #$02 : STA.w $02E3
  LDA.l HelixTempest_Timer : LSR A : AND.b #$03 : TAX
  LDA.l HelixTempest_SpinDirs, X : STA.b $2F

  ; Melee vortex AoE on frames 28..20 (32 px radius around Link center)
  LDA.l HelixTempest_Timer : CMP.b #$14 : BCC .after_aoe
    JSR HelixTempest_MeleeAoE_Near
.after_aoe
  ; On exact last spin frame (Timer == 13), restore facing & unlock stance!
  LDA.l HelixTempest_Timer : CMP.b #!HelixTempest_SpinEnd : BNE .after_spin
.release_spin
    LDA.l HelixTempest_SavedDir : STA.b $2F
    STZ.w $02E4
    LDA.b #$01 : TRB.b $50

.after_spin
  ; 2. Advance 4 radial Helix Beams (+4 px/frame up to 112 px) and test hits!
  LDA.l HelixTempest_Dist : CLC : ADC.b #$04
  CMP.b #!HelixTempest_MaxDist+1 : BCC .dist_ok
    LDA.b #$00 : STA.l HelixTempest_WaveMask
    BRA .tick_timer
.dist_ok
  STA.l HelixTempest_Dist
  LDA.l HelixTempest_WaveMask : BEQ .tick_timer

  ; Test each active radial direction k=0..3 (0=U, 1=D, 2=L, 3=R)
  LDX.b #$00
.wave_loop
  STX.b $0C
  LDA.l HelixTempest_WaveBits, X : STA.b $0D
  LDA.l HelixTempest_WaveMask : BIT.b $0D : BEQ .wave_next
    JSR HelixTempest_CalcWavePos_Near   ; writes ($00..$01 X, $02..$03 Y)
    LDY.b #$0F
.w_spr
    JSR ExtraMasks_HitSpritePoint_Near : BCS +
      BRL .w_spr_next
    +
    LDA.w SprType, Y : CMP.b #$1E : BNE .w_not_sw
      JSR ExtraMasks_FlipCrystalSwitch_Near
      BRA .w_consume
.w_not_sw
    CMP.b #$D8 : BCS .w_spr_next
    LDA.w SprRecoil, Y : BNE .w_spr_next ; respect melee spin / hit i-frames so wave flies past!
    LDA.w SprNbrOAM, Y : BMI .w_spr_next
    LDA.w SprGfxProps, Y : BIT.b #$40 : BNE .w_spr_next
      LDX.b $0C
      LDA.l HelixTempest_WaveRecoil, X : STA.b $06
      LDA.b #!HelixTempest_WaveDmg
      JSR ExtraMasks_DamageSprite_Near
.w_consume
      LDA.l HelixTempest_WaveMask : EOR.b $0D : STA.l HelixTempest_WaveMask
      BRA .wave_next
.w_spr_next
    DEY : BPL .w_spr
.wave_next
  LDX.b $0C : INX : CPX.b #$04 : BCC .wave_loop

.tick_timer
  LDA.l HelixTempest_Timer : DEC A : STA.l HelixTempest_Timer
  BNE .ret
.abort
  LDA.l HelixTempest_Timer : CMP.b #!HelixTempest_SpinEnd : BCC .clr_only
    LDA.l HelixTempest_SavedDir : STA.b $2F
    STZ.w $02E4
    LDA.b #$01 : TRB.b $50
.clr_only
  LDA.b #$00
  STA.l HelixTempest_Timer
  STA.l HelixTempest_WaveMask
  STA.l HelixTempest_Dist
.ret
  RTS
}

; Compute radial Helix wave world pos ($00=X16, $02=Y16) for dir X (0=U, 1=D, 2=L, 3=R).
; Preserves $0C/$0D. M8/X8, DBR=$7E.
HelixTempest_CalcWavePos_Near:
{
  LDA.l HelixTempest_Dist : STA.b $08 : STZ.b $09
  REP #$20
  LDA.l HelixTempest_XLo : STA.b $00
  LDA.l HelixTempest_YLo : STA.b $02
  TXA : AND.w #$0003
  BEQ .u
  CMP.w #$0001 : BEQ .d
  CMP.w #$0002 : BEQ .l
    LDA.b $00 : CLC : ADC.b $08 : STA.b $00 : SEP #$20 : RTS
.u
    LDA.b $02 : SEC : SBC.b $08 : STA.b $02 : SEP #$20 : RTS
.d
    LDA.b $02 : CLC : ADC.b $08 : STA.b $02 : SEP #$20 : RTS
.l
    LDA.b $00 : SEC : SBC.b $08 : STA.b $00 : SEP #$20 : RTS
}

; 360-deg melee blade vortex check (radius 32 px around Link center, 10 dmg). M8/X8, DBR=$7E.
HelixTempest_MeleeAoE_Near:
{
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : STA.b $00
  LDA.b $20 : CLC : ADC.w #$0008 : STA.b $02
  SEP #$20
  LDY.b #$0F
.loop
  LDA.w SprState, Y : CMP.b #$09 : BEQ + : BRL .next : +
  LDA.w SprPause, Y : ORA.w SprDeath, Y : ORA.w SprRecoil, Y : BEQ + : BRL .next : +
  LDA.w SprFloor, Y : CMP.b $EE : BEQ + : BRL .next : +
  LDA.w SprX, Y : STA.b $04 : LDA.w SprXH, Y : STA.b $05
  REP #$20
  LDA.b $04 : CLC : ADC.w #$0008 : SEC : SBC.b $00
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #32 : BCS .next_sep
  SEP #$20
  LDA.w SprY, Y : STA.b $04 : LDA.w SprYH, Y : STA.b $05
  REP #$20
  LDA.b $04 : CLC : ADC.w #$0008 : SEC : SBC.b $02
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #32 : BCS .next_sep
  SEP #$20

  LDA.w SprType, Y : CMP.b #$1E : BNE .not_sw
    JSR ExtraMasks_FlipCrystalSwitch_Near
    BRA .next
.not_sw
  CMP.b #$D8 : BCS .next
  LDA.w SprNbrOAM, Y : BMI .next
  LDA.w SprGfxProps, Y : BIT.b #$40 : BNE .next
    LDA.b $2F : AND.b #$06 : STA.b $06
    LDA.b #!HelixTempest_SlashDmg
    JSR ExtraMasks_DamageSprite_Near
    BRA .next
.next_sep
  SEP #$20
.next
  DEY : BMI .done
  BRL .loop
.done
  RTS
}

; ------------------------------------------------------------------------------
; 5. POST-ANCILLA OAM RENDERING (Vanilla Bone, Mouth Frog Tongue, Helix Beam/Spin)
; ------------------------------------------------------------------------------
; Called from GustJar_LinkPoseOamHook ($0DA435, post-Sprite/post-Ancilla) or tests.
; Preserves A, X, Y, DBR, P.
ExtraMasks_RenderOam:
{
  ; Ultra-fast idle check (~16 cycles when no extra-mask abilities active).
  LDA.l StalfosBone_Active : ORA.l FrogTongue_State
  ORA.l HelixBeam_Active : ORA.l HelixTempest_Timer : BNE .active
    RTL
.active
  PHP : REP #$30 : PHA : PHX : PHY : PHB
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  SEP #$30
  LDA.b #$7E : PHA : PLB                ; DBR = $7E so ($90),Y / ($92),Y hit OAM!

  LDA.l StalfosBone_Active : BEQ + : JSR StalfosBone_DrawOam_Near  : +
  LDA.l FrogTongue_State   : BEQ + : JSR FrogTongue_DrawOam_Near   : +
  LDA.l HelixBeam_Active   : BEQ + : JSR HelixBeam_DrawOam_Near    : +
  LDA.l HelixTempest_Timer : BEQ + : JSR HelixTempest_DrawOam_Near : +

  REP #$30
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  PLB : PLY : PLX : PLA : PLP
  RTL
}

; Helper: convert world ($00..$01 X, $02..$03 Y) to screen ($00 X, $01 Y); C=1 onscreen.
ExtraMasks_WorldToScreen_Near:
{
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2
  CMP.w #$00F8 : BCS .off
  STA.b $04
  LDA.b $02 : SEC : SBC.b $E8
  CMP.w #$00E0 : BCS .off
  STA.b $06
  SEP #$20
  LDA.b $04 : STA.b $00
  LDA.b $06 : STA.b $01
  SEC : RTS
.off
  SEP #$20
  CLC : RTS
}

; Literal vanilla ALTTP Stalfos Bone: 2 mirrored 8x8 OAM halves (exact SpriteDraw_StalfosBone
; frames from usdasm/bank_1E.asm:2769-2779, streamed into VRAM $4090 tiles $09/$0A).
; Uses OAM Pal 1 ($02 = PaletteData.sprite_00: pure white/bone-ivory/shadow, constant LW+DW!).
; Table entry per frame (8 bytes): dx0, dy0, tile0, attr0, dx1, dy1, tile1, attr1.
StalfosBone_OamFrames:
  db $FC, $FE, $09, $A2, $04, $02, $09, $62 ; Frame 0: (-4,-2) $2F vf,  (+4,+2) $2F hf
  db $FC, $02, $09, $22, $04, $FE, $09, $E2 ; Frame 1: (-4,+2) $2F --,  (+4,-2) $2F hf|vf
  db $02, $FC, $0A, $62, $FE, $04, $0A, $A2 ; Frame 2: (+2,-4) $3F hf,  (-2,+4) $3F vf
  db $FE, $FC, $0A, $22, $02, $04, $0A, $E2 ; Frame 3: (-2,-4) $3F --,  (+2,+4) $3F hf|vf

StalfosBone_DrawOam_Near:
{
  REP #$20
  LDA.l StalfosBone_XLo : SEC : SBC.w #$0004 : STA.b $00
  LDA.l StalfosBone_YLo : SEC : SBC.w #$0004 : STA.b $02
  SEP #$20
  JSR ExtraMasks_WorldToScreen_Near : BCC .skip

  LDA.b #$08 : JSL !ExtraOamAllocC      ; 2 OAM sprites (8 bytes, top prio)
  LDA.l StalfosBone_Timer : LSR A : AND.b #$03 : ASL #3 : TAX
  LDY.b #$00

  ; Half 0
  LDA.b $00 : CLC : ADC.l StalfosBone_OamFrames+0, X : STA.b ($90), Y : INY
  LDA.b $01 : CLC : ADC.l StalfosBone_OamFrames+1, X : STA.b ($90), Y : INY
  LDA.l StalfosBone_OamFrames+2, X : STA.b ($90), Y : INY
  LDA.l StalfosBone_OamFrames+3, X : STA.b ($90), Y : INY

  ; Half 1
  LDA.b $00 : CLC : ADC.l StalfosBone_OamFrames+4, X : STA.b ($90), Y : INY
  LDA.b $01 : CLC : ADC.l StalfosBone_OamFrames+5, X : STA.b ($90), Y : INY
  LDA.l StalfosBone_OamFrames+6, X : STA.b ($90), Y : INY
  LDA.l StalfosBone_OamFrames+7, X : STA.b ($90), Y

  LDY.b #$00 : LDA.b #$00
  STA.b ($92), Y : INY
  STA.b ($92), Y
.skip
  RTS
}

; Mouth-anchored glossy Frog Tongue (contiguous 8px tiles from frog_tongue.4bpp at $09/$0A/$19/$1A).
; Uses OAM Pal 1 ($02 = PaletteData.sprite_00: glossy rose-pink #E07070, crimson #B02828, white, constant LW+DW!).
; Per-direction OAM spec (indexed by Dir>>1 = 0:U, 1:D, 2:L, 3:R):
FrogTongue_StepX:     db $00, $00, $F8, $08
FrogTongue_StepY:     db $F8, $08, $00, $00
FrogTongue_ShaftTile: db $1A, $1A, $0A, $0A ; V-shaft ($1A), H-shaft ($0A)
FrogTongue_TipTile:   db $19, $19, $09, $09 ; V-tip ($19),   H-tip ($09)
FrogTongue_ShaftAttr: db $22, $32, $32, $32 ; prio 3 + OAM Pal 1 ($32) renders pink OVER Frog's mouth on D/L/R!
FrogTongue_TipAttr:   db $A2, $32, $72, $32 ; V-flip U ($80), H-flip L ($40), prio 3 + OAM Pal 1 on D/L/R!

FrogTongue_DrawOam_Near:
{
  LDA.l FrogTongue_Length : LSR #3      ; seg count = 1..7
  BNE + : RTS : +
  CMP.b #$08 : BCC + : LDA.b #$07 : +
  STA.b $0A                             ; $0A = total segment count (1..7)

  ; Compute mouth screen origin ($08=sx, $09=sy) in 16-bit to check visibility cleanly.
  LDA.l FrogTongue_Dir : AND.b #$06 : TAX
  REP #$20
  LDA.b $22 : CLC : ADC.l FrogTongue_MouthOffX16, X : STA.b $00
  LDA.b $20 : CLC : ADC.l FrogTongue_MouthOffY16, X : STA.b $02
  SEP #$20
  JSR ExtraMasks_WorldToScreen_Near : BCS +
    RTS
  +
  LDA.b $00 : STA.b $08                 ; $08 = current sx
  LDA.b $01 : STA.b $09                 ; $09 = current sy

  ; Load direction index ($0B = 0..3) and allocate ($0A * 4) OAM bytes.
  ; Up uses Region B (behind Link's head); Down/Left/Right use Region C (in front of Frog's mouth!).
  LDA.l FrogTongue_Dir : LSR A : AND.b #$03 : STA.b $0B
  LDA.b $0A : ASL #2
  LDX.b $0B : BEQ .alloc_behind
    JSL !ExtraOamAllocC
    BRA .prep_loop
.alloc_behind
    JSL !ExtraOamAllocB

.prep_loop
  LDX.b $0B
  LDA.l FrogTongue_StepX, X     : STA.b $04
  LDA.l FrogTongue_StepY, X     : STA.b $05
  LDA.l FrogTongue_ShaftTile, X : STA.b $06
  LDA.l FrogTongue_ShaftAttr, X : STA.b $07
  LDA.l FrogTongue_TipTile, X   : STA.b $0C
  LDA.l FrogTongue_TipAttr, X   : STA.b $0D

  LDX.b #$00                            ; slot index 0..segs-1
  LDY.b #$00                            ; OAM byte offset 0,4,8..
.seg_loop
  ; Last segment (X == segs-1) draws bulbous tip; earlier segments draw continuous shaft.
  TXA : INC A : CMP.b $0A : BEQ .is_tip
    LDA.b $06 : STA.b $0E               ; tile = shaft
    LDA.b $07 : STA.b $0F               ; attr = shaft
    BRA .emit_seg
.is_tip
    LDA.b $0C : STA.b $0E               ; tile = tip
    LDA.b $0D : STA.b $0F               ; attr = tip
.emit_seg
  LDA.b $08 : STA.b ($90), Y : INY
  LDA.b $09 : CMP.b #$E0 : BCC + : LDA.b #$F0 : +
  STA.b ($90), Y : INY
  LDA.b $0E : STA.b ($90), Y : INY
  LDA.b $0F : STA.b ($90), Y : INY
  PHY : TXY : LDA.b #$00 : STA.b ($92), Y : PLY

  ; Advance sx/sy by +/-8 px along tongue axis; hide offscreen on wrap.
  LDA.b $04 : BEQ .adv_y
  BMI .adv_left
    LDA.b $08 : CLC : ADC.b $04 : STA.b $08
    BCC .adv_y
    LDA.b #$F0 : STA.b $09 : BRA .adv_next
.adv_left
    LDA.b $08 : CLC : ADC.b $04 : STA.b $08
    BCS .adv_y
    LDA.b #$F0 : STA.b $09 : BRA .adv_next
.adv_y
  LDA.b $05 : BEQ .adv_next
  BMI .adv_up
    LDA.b $09 : CLC : ADC.b $05 : STA.b $09
    BCC .adv_next
    LDA.b #$F0 : STA.b $09 : BRA .adv_next
.adv_up
    LDA.b $09 : CLC : ADC.b $05 : STA.b $09
    BCS .adv_next
    LDA.b #$F0 : STA.b $09
.adv_next
  INX : CPX.b $0A : BCS .seg_done
    BRL .seg_loop
.seg_done
  RTS
}

; 2 glowing oscillating helix-orb 8x8 OAM sprites (cyan Pal 3 + gold Pal 5, Region D)
HelixBeam_DrawOam_Near:
{
  REP #$20
  LDA.l HelixBeam_XLo : SEC : SBC.w #$0004 : STA.b $00
  LDA.l HelixBeam_YLo : SEC : SBC.w #$0004 : STA.b $02
  SEP #$20
  JSR ExtraMasks_WorldToScreen_Near : BCS +
    BRL .skip
  +
  LDA.b #$08 : JSL !ExtraOamAllocD      ; 2 OAM sprites

  ; Oscillation offset (-3, 0, +3, 0) perpendicular to flight axis
  LDA.l HelixBeam_SpinPhase : LSR A : AND.b #$03 : TAX
  LDA.l .wave_off, X : STA.b $04
  EOR.b #$FF : INC A : STA.b $05        ; opposite phase for strand B

  LDA.l HelixBeam_Dir : AND.b #$04 : BNE .horiz
    ; Vertical beam -> oscillate X
    LDA.b $00 : CLC : ADC.b $04 : STA.b $08
    LDA.b $01 : STA.b $09
    LDA.b $00 : CLC : ADC.b $05 : STA.b $0A
    LDA.b $01 : STA.b $0B
    BRA .emit
.horiz
    ; Horizontal beam -> oscillate Y
    LDA.b $00 : STA.b $08 : STA.b $0A
    LDA.b $01 : CLC : ADC.b $04 : STA.b $09
    LDA.b $01 : CLC : ADC.b $05 : STA.b $0B
.emit
  LDY.b #$00
  LDA.b $08 : STA.b ($90), Y : INY
  LDA.b $09 : STA.b ($90), Y : INY
  LDA.b #$8D : STA.b ($90), Y : INY     ; glowing spark/orb tile
  LDA.b #$26 : STA.b ($90), Y : INY     ; prio 2, Pal 3 (cyan)

  LDA.b $0A : STA.b ($90), Y : INY
  LDA.b $0B : STA.b ($90), Y : INY
  LDA.b #$8D : STA.b ($90), Y : INY
  LDA.b #$2A : STA.b ($90), Y           ; prio 2, Pal 5 (gold)

  LDY.b #$00 : LDA.b #$00
  STA.b ($92), Y : INY
  STA.b ($92), Y
.skip
  RTS
.wave_off
  db $FD, $00, $03, $00                 ; -3, 0, +3, 0 px
}

; Fierce Deity Helix Tempest Spin OAM (Region C, 6 sprites = 24 B):
;   - 2 orbiting cyan+gold blade vortex sparks around Link during spin burst
;   - 4 radial glowing cyan/gold Helix Energy Waves expanding U/D/L/R!
HelixTempest_OrbitX: db $00, $0A, $0E, $0A, $00, $F6, $F2, $F6
HelixTempest_OrbitY: db $F2, $F6, $00, $0A, $0E, $0A, $00, $F6

HelixTempest_DrawOam_Near:
{
  LDA.b #$18 : JSL !ExtraOamAllocC      ; 6 OAM sprites (24 bytes)
  LDX.b #$00 : LDY.b #$00               ; X = slot 0..5, Y = OAM offset 0..20

  ; 1. Two orbiting spin-vortex blades during Timer >= 13
  LDA.l HelixTempest_Timer : CMP.b #!HelixTempest_SpinEnd : BCS + : BRL .draw_waves : +
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0004 : STA.b $00
  LDA.b $20 : CLC : ADC.w #$0004 : STA.b $02
  SEP #$20
  JSR ExtraMasks_WorldToScreen_Near : BCS + : BRL .draw_waves : +
  LDA.b $00 : STA.b $08 : LDA.b $01 : STA.b $09

  ; Blade A (cyan Pal 3) at angle idx, Blade B (gold Pal 5) at (idx+4)&7
  LDA.l HelixTempest_Timer : AND.b #$07 : PHX : TAX
  LDA.b $08 : CLC : ADC.l HelixTempest_OrbitX, X : STA.b ($90), Y : INY
  LDA.b $09 : CLC : ADC.l HelixTempest_OrbitY, X : STA.b ($90), Y : INY
  LDA.b #$B7 : STA.b ($90), Y : INY
  LDA.b #$36 : STA.b ($90), Y : INY     ; prio 3, Pal 3 cyan
  PLX : PHY : TXY : LDA.b #$00 : STA.b ($92), Y : PLY : INX

  LDA.l HelixTempest_Timer : CLC : ADC.b #$04 : AND.b #$07 : PHX : TAX
  LDA.b $08 : CLC : ADC.l HelixTempest_OrbitX, X : STA.b ($90), Y : INY
  LDA.b $09 : CLC : ADC.l HelixTempest_OrbitY, X : STA.b ($90), Y : INY
  LDA.b #$B7 : STA.b ($90), Y : INY
  LDA.b #$3A : STA.b ($90), Y : INY     ; prio 3, Pal 5 gold
  PLX : PHY : TXY : LDA.b #$00 : STA.b ($92), Y : PLY : INX

.draw_waves
  ; 2. Four radial Helix Beams (k = 0..3: U, D, L, R)
  LDA.b #$00 : STA.b $0C
.w_loop
  CPX.b #$06 : BCC + : BRL .pad_done : +
  PHX
  LDX.b $0C
  LDA.l HelixTempest_WaveBits, X : STA.b $0D
  LDA.l HelixTempest_WaveMask : BIT.b $0D : BEQ .w_skip
    JSR HelixTempest_CalcWavePos_Near
    REP #$20
    LDA.b $00 : SEC : SBC.w #$0004 : STA.b $00
    LDA.b $02 : SEC : SBC.w #$0004 : STA.b $02
    SEP #$20
    JSR ExtraMasks_WorldToScreen_Near : BCC .w_skip
    PLX
    LDA.b $00 : STA.b ($90), Y : INY
    LDA.b $01 : STA.b ($90), Y : INY
    LDA.b #$8D : STA.b ($90), Y : INY
    ; Alternate cyan ($36) and gold ($3A) shimmer per frame + direction
    LDA.l HelixTempest_Timer : EOR.b $0C : AND.b #$02 : BEQ .w_cyan
      LDA.b #$3A : BRA .w_attr
.w_cyan
      LDA.b #$36
.w_attr
    STA.b ($90), Y : INY
    PHY : TXY : LDA.b #$00 : STA.b ($92), Y : PLY : INX
    BRA .w_next
.w_skip
  PLX
.w_next
  INC.b $0C : LDA.b $0C : CMP.b #$04 : BCC .w_loop

  ; Hide any unused allocated slots offscreen ($F0)
.pad_loop
  CPX.b #$06 : BCS .pad_done
  LDA.b #$00 : STA.b ($90), Y : INY
  LDA.b #$F0 : STA.b ($90), Y : INY
  LDA.b #$8D : STA.b ($90), Y : INY
  LDA.b #$26 : STA.b ($90), Y : INY
  PHY : TXY : LDA.b #$00 : STA.b ($92), Y : PLY : INX
  BRA .pad_loop
.pad_done
  RTS
}

; ------------------------------------------------------------------------------
; 6. NMI VRAM STREAMER (Literal Vanilla Stalfos Bone & Mouth-Anchored Frog Tongue)
; ------------------------------------------------------------------------------
; Chained from GustJar_NmiUpload when !GustJarState == 0.
; Entry: M=8, X=16, DBR=$00; DMA0=$1801, VMAIN=$80.
; Exit:  A, X, Y, P, DBR preserved; $4304=#$7E & $4302=$0ADC cleanly restored.
; Fast-exits in ~12 cycles when neither Stalfos Bone nor Frog Tongue is active.
ExtraMasks_NmiUpload:
{
  PHP : PHA
  LDA.l FrogTongue_State : ORA.l StalfosBone_Active : BEQ .fast_exit
  ; Stream OBJ VRAM only during gameplay modules ($07 Indoors, $09 OW, $0B Special OW).
  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
.fast_exit
  PLA : PLP
  RTL

.mod_ok
  ; Respect active vanilla item-prop DMA owners of VRAM $4090 ($0301/$037A).
  LDA.w $0301 : ORA.w $037A : BNE .fast_exit

  SEP #$20 : REP #$10
  PHX : PHY
  LDA.b #StalfosBoneGfx>>16 : STA.w $4304

  ; Frog Tongue takes priority if active (128 B -> $4090 top + $4190 bot).
  LDA.l FrogTongue_State : BEQ .upload_bone
    LDX.w #$4090 : STX.w $2116
    LDY.w #(FrogTongueGfx&$FFFF) : STY.w $4302
    LDX.w #$0040 : STX.w $4305
    LDA.b #$01 : STA.w $420B

    LDX.w #$4190 : STX.w $2116
    LDY.w #((FrogTongueGfx+$40)&$FFFF) : STY.w $4302
    LDX.w #$0040 : STX.w $4305
    LDA.b #$01 : STA.w $420B
    BRA .mark_and_restore

.upload_bone
  ; Literal vanilla ALTTP Stalfos Bone (64 B = 2x 8x8 -> $4090 tiles $09/$0A).
  LDX.w #$4090 : STX.w $2116
  LDY.w #(StalfosBoneGfx&$FFFF) : STY.w $4302
  LDX.w #$0040 : STX.w $4305
  LDA.b #$01 : STA.w $420B

.mark_and_restore
if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
  STA.l Nmi_CustomDmaUsed
endif
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20
  PLY : PLX
  PLA : PLP
  RTL
}

; Approved 4BPP world action sprites (generated by Scripts/Generate/build_action_4bpp_sprites.py)
StalfosBoneGfx:
  incbin "Data/graphics/items/stalfos_bone.4bpp"
StalfosBoneGfxEnd:
assert StalfosBoneGfxEnd-StalfosBoneGfx == $0040, "stalfos_bone.4bpp must be 64 B (2x 8x8)"

FrogTongueGfx:
  incbin "Data/graphics/items/frog_tongue.4bpp"
FrogTongueGfxEnd:
assert FrogTongueGfxEnd-FrogTongueGfx == $0080, "frog_tongue.4bpp must be 128 B (4x 8x8)"
assert (StalfosBoneGfx>>16) == ((FrogTongueGfxEnd-1)>>16), "ExtraMasks 4BPP DMA source crossed Bank $6C"

ExtraMasks_Bank6CEnd:
assert pc() <= $6D0000, "Masks/extra_masks.asm exceeded Bank $6C slice ($6CD000..$6CFFFF)"
print "Bank6C ExtraMasks End:            ", pc, " (", dec($6D0000-pc()), " B free in slice, used ", dec(ExtraMasks_Bank6CEnd-ExtraMasks_Bank6CStart), " B)"
pullpc
