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
  ExtraMask_WramEnd    = $7ECF20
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

!ExtraOamAllocD         = $0DBA8C ; vanilla OAM_AllocateFromRegionD (preserves DBR)

!StalfosBone_Frames     = 32      ; 32 * 3 px = 96 px range
!StalfosBone_Speed      = 3
!StalfosBone_Damage     = 4
!StalfosBone_CD         = 14

!FrogTongue_MaxLen      = 56      ; 56 px elastic reach (7 frames out, 7 frames back)
!FrogTongue_Step        = 8
!FrogTongue_CD          = 18

!HelixBeam_Frames       = 40      ; 40 * 4 px = 160 px fast beam
!HelixBeam_Speed        = 4
!HelixBeam_Damage       = 8
!HelixBeam_MpCost       = 4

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

; Clears all volatile Extra Mask / Ring WRAM ($7ECF00..$7ECF1F).
; Preserves A (16-bit), X (16-bit), Y (16-bit), DBR, P.
ExtraMasks_ClearAll:
{
  PHP : REP #$30 : PHA : PHX
  SEP #$20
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
; Handles Y-button activation for Stalfos Bone Toss ($0B) and Frog Tongue Lash ($0C).
; Preserves X, Y, DBR.
ExtraMasks_YActionTick:
{
  PHP : PHX : PHY : PHB
  SEP #$30
  LDA.b #$7E : PHA : PLB                ; DBR = $7E for WRAM access

  LDA.w $02B2
  CMP.b #!MaskID_Stalfos : BEQ .stalfos
  CMP.b #!MaskID_Frog : BEQ .frog
  BRL .done

.stalfos
  LDA.l StalfosMaskOwned : CMP.b #$01 : BNE .done_br
  LDA.b $F4 : AND.b #$40 : BEQ .done_br
  LDA.b #$40 : TRB.b $F4                ; Stalfos owns Y while transformed
  JSR ExtraMasks_CanAct_Near : BCC .done_br
  LDA.l StalfosBone_Active : BNE .done_br
  LDA.l StalfosBone_Cooldown : BNE .done_br

  LDA.b #$01 : STA.l StalfosBone_Active
  LDA.b #!StalfosBone_Frames : STA.l StalfosBone_Timer
  LDA.b #!StalfosBone_CD : STA.l StalfosBone_Cooldown
  LDA.b $2F : AND.b #$06 : STA.l StalfosBone_Dir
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
  BRA .done

.done_br
  BRA .done

.frog
  LDA.l FrogMaskOwned : CMP.b #$01 : BNE .done
  LDA.b $F4 : AND.b #$40 : BEQ .done
  LDA.b #$40 : TRB.b $F4                ; Frog owns Y while transformed
  JSR ExtraMasks_CanAct_Near : BCC .done
  LDA.l FrogTongue_State : BNE .done
  LDA.l FrogTongue_Cooldown : BNE .done

  LDA.b #$01 : STA.l FrogTongue_State   ; extending
  LDA.b #!FrogTongue_Step : STA.l FrogTongue_Length
  LDA.b #!FrogTongue_CD : STA.l FrogTongue_Cooldown
  LDA.b #$FF : STA.l FrogTongue_GrabSlot
  LDA.b $2F : AND.b #$06 : STA.l FrogTongue_Dir
  JSR FrogTongue_UpdateTip_Near
  LDA.b #$0A : STA.w $012E              ; SFX2.0A (Ancilla1F_Hookshot) snappy elastic tongue whip

.done
  PLB : PLY : PLX : PLP
  RTL
}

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

  ; Active projectiles & tongue lash
  LDA.l StalfosBone_Active : BEQ + : JSR StalfosBone_Tick_Near : +
  LDA.l FrogTongue_State   : BEQ + : JSR FrogTongue_Tick_Near  : +
  LDA.l HelixBeam_Active   : BEQ + : JSR HelixBeam_Tick_Near   : +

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
  DEY : BPL .loop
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

; Shared helper: apply projectile damage (A = dmg) + recoil along dir (X = 0,2,4,6) to sprite Y.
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

; Stalfos Bone Toss per-frame tick (DBR=$7E, M/X=8).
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

  ; Advance along direction by !StalfosBone_Speed (3 px/frame)
  LDA.l StalfosBone_Dir : AND.b #$06
  REP #$20 : AND.w #$0006
  CMP.w #$0000 : BEQ .mv_u
  CMP.w #$0002 : BEQ .mv_d
  CMP.w #$0004 : BEQ .mv_l
    LDA.l StalfosBone_XLo : CLC : ADC.w #!StalfosBone_Speed : STA.l StalfosBone_XLo : BRA .moved
.mv_u
    LDA.l StalfosBone_YLo : SEC : SBC.w #!StalfosBone_Speed : STA.l StalfosBone_YLo : BRA .moved
.mv_d
    LDA.l StalfosBone_YLo : CLC : ADC.w #!StalfosBone_Speed : STA.l StalfosBone_YLo : BRA .moved
.mv_l
    LDA.l StalfosBone_XLo : SEC : SBC.w #!StalfosBone_Speed : STA.l StalfosBone_XLo
.moved
  LDA.l StalfosBone_XLo : STA.b $00
  LDA.l StalfosBone_YLo : STA.b $02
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
    LDA.l StalfosBone_Dir : STA.b $06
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

; Recomputes FrogTongue_TipX/Y from Link center + FrogTongue_Length along FrogTongue_Dir.
; In: M/X=8, DBR=$7E.
FrogTongue_UpdateTip_Near:
{
  LDA.l FrogTongue_Length : STA.b $04 : STZ.b $05
  LDA.l FrogTongue_Dir : AND.b #$06
  REP #$20 : AND.w #$0006
  CMP.w #$0000 : BEQ .u
  CMP.w #$0002 : BEQ .d
  CMP.w #$0004 : BEQ .l
    ; Right
    LDA.b $22 : CLC : ADC.w #$0008 : CLC : ADC.b $04 : STA.l FrogTongue_TipXLo
    LDA.b $20 : CLC : ADC.w #$0008 : STA.l FrogTongue_TipYLo
    SEP #$20 : RTS
.u
    LDA.b $22 : CLC : ADC.w #$0008 : STA.l FrogTongue_TipXLo
    LDA.b $20 : CLC : ADC.w #$0008 : SEC : SBC.b $04 : STA.l FrogTongue_TipYLo
    SEP #$20 : RTS
.d
    LDA.b $22 : CLC : ADC.w #$0008 : STA.l FrogTongue_TipXLo
    LDA.b $20 : CLC : ADC.w #$0008 : CLC : ADC.b $04 : STA.l FrogTongue_TipYLo
    SEP #$20 : RTS
.l
    LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.b $04 : STA.l FrogTongue_TipXLo
    LDA.b $20 : CLC : ADC.w #$0008 : STA.l FrogTongue_TipYLo
    SEP #$20 : RTS
}

; Frog Elastic Tongue Lash per-frame tick (DBR=$7E, M/X=8).
FrogTongue_Tick_Near:
{
  ; Cancel cleanly if player unmasked off Frog or lost control
  LDA.w $02B2 : CMP.b #!MaskID_Frog : BNE .abort
  LDA.b $11 : ORA.b $6C : BNE .abort

  LDA.l FrogTongue_State
  CMP.b #$01 : BEQ .extending
  CMP.b #$02 : BNE .abort
    BRL .retracting
.abort
  LDA.b #$00 : STA.l FrogTongue_State : STA.l FrogTongue_Length
  LDA.b #$FF : STA.l FrogTongue_GrabSlot
  RTS

.extending
  LDA.l FrogTongue_Length : CLC : ADC.b #!FrogTongue_Step
  CMP.b #!FrogTongue_MaxLen : BCC .len_ok
    LDA.b #!FrogTongue_MaxLen
    STA.l FrogTongue_Length
    LDA.b #$02 : STA.l FrogTongue_State ; start retracting next frame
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
    BRA .pull_grabbed

.not_pickup
  ; 2. Crystal Switch ($1E)
  CMP.b #$1E : BNE .not_switch
    JSR ExtraMasks_FlipCrystalSwitch_Near
    LDA.b #$02 : STA.l FrogTongue_State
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
    ; Small immediate 4 px nudge away from Link along tongue dir
    JSR FrogTongue_NudgeSprite_Near
    LDA.b #$28 : STA.w $012E            ; SFX2.28 (SpriteModule_Stunned) enemy stun
    LDA.b #$02 : STA.l FrogTongue_State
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
  LDA.b #$00 : STA.l FrogTongue_State : STA.l FrogTongue_Length
  LDA.b #$FF : STA.l FrogTongue_GrabSlot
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

; Fierce Deity Double Helix Energy Beam per-frame tick (DBR=$7E, M/X=8).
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

; ------------------------------------------------------------------------------
; 5. POST-ANCILLA OAM RENDERING (Bone Toss, Frog Tongue Lash, Helix Beam)
; ------------------------------------------------------------------------------
; Called from GustJar_LinkPoseOamHook ($0DA435, post-Sprite/post-Ancilla) or tests.
; Uses Region D ($0DBA8C) and always-resident OBJ page-0 tiles; zero VRAM DMA!
; Preserves A, X, Y, DBR, P.
ExtraMasks_RenderOam:
{
  ; Ultra-fast idle check (~12 cycles when no extra-mask projectiles active).
  LDA.l StalfosBone_Active : ORA.l FrogTongue_State : ORA.l HelixBeam_Active : BNE .active
    RTL
.active
  PHP : REP #$30 : PHA : PHX : PHY : PHB
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  SEP #$30
  LDA.b #$7E : PHA : PLB                ; DBR = $7E so ($90),Y / ($92),Y hit OAM!

  LDA.l StalfosBone_Active : BEQ + : JSR StalfosBone_DrawOam_Near : +
  LDA.l FrogTongue_State   : BEQ + : JSR FrogTongue_DrawOam_Near  : +
  LDA.l HelixBeam_Active   : BEQ + : JSR HelixBeam_DrawOam_Near   : +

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

; 1 tiny spinning 8x8 bone OAM (Pal 2 ivory, Region D)
StalfosBone_DrawOam_Near:
{
  REP #$20
  LDA.l StalfosBone_XLo : SEC : SBC.w #$0004 : STA.b $00
  LDA.l StalfosBone_YLo : SEC : SBC.w #$0004 : STA.b $02
  SEP #$20
  JSR ExtraMasks_WorldToScreen_Near : BCC .skip
  LDA.b #$04 : JSL !ExtraOamAllocD      ; 1 OAM sprite
  LDY.b #$00
  LDA.b $00 : STA.b ($90), Y : INY
  LDA.b $01 : STA.b ($90), Y : INY
  LDA.b #$CE : STA.b ($90), Y : INY     ; always-resident OBJ page-0 compact bone/shard tile
  LDA.l StalfosBone_Timer : AND.b #$06 : ASL #5 : ORA.b #$24 ; spin H/V flip, prio 2, Pal 2
  STA.b ($90), Y
  LDY.b #$00 : LDA.b #$00 : STA.b ($92), Y
.skip
  RTS
}

; 3 tiny extending pink/red 8x8 tongue segments (base, mid, tip; Pal 1 red/pink, Region D)
FrogTongue_DrawOam_Near:
{
  ; Compute Link mouth screen coords ($08=X0, $09=Y0) and tip screen coords ($0A=Xt, $0B=Yt)
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0004 : STA.b $00
  LDA.b $20 : CLC : ADC.w #$0006 : STA.b $02
  SEP #$20
  JSR ExtraMasks_WorldToScreen_Near : BCS +
    BRL .skip
  +
  LDA.b $00 : STA.b $08 : LDA.b $01 : STA.b $09

  REP #$20
  LDA.l FrogTongue_TipXLo : SEC : SBC.w #$0004 : STA.b $00
  LDA.l FrogTongue_TipYLo : SEC : SBC.w #$0004 : STA.b $02
  SEP #$20
  JSR ExtraMasks_WorldToScreen_Near : BCS +
    BRL .skip
  +
  LDA.b $00 : STA.b $0A : LDA.b $01 : STA.b $0B

  LDA.b #$0C : JSL !ExtraOamAllocD      ; 3 OAM sprites (12 bytes)

  ; Segment 0 (tip @ 100%)
  LDY.b #$00
  LDA.b $0A : STA.b ($90), Y : INY
  LDA.b $0B : STA.b ($90), Y : INY
  LDA.b #$DF : STA.b ($90), Y : INY     ; rounded tip puff tile
  LDA.b #$22 : STA.b ($90), Y : INY     ; prio 2, Pal 1 (red/pink)

  ; Segment 1 (mid @ 50%: (X0 + Xt) / 2)
  LDA.b $08 : CLC : ADC.b $0A : ROR A : STA.b $0C
  STA.b ($90), Y : INY
  LDA.b $09 : CLC : ADC.b $0B : ROR A : STA.b $0D
  STA.b ($90), Y : INY
  LDA.b #$CF : STA.b ($90), Y : INY
  LDA.b #$22 : STA.b ($90), Y : INY

  ; Segment 2 (base @ 25%: (X0 + Xmid) / 2)
  LDA.b $08 : CLC : ADC.b $0C : ROR A : STA.b ($90), Y : INY
  LDA.b $09 : CLC : ADC.b $0D : ROR A : STA.b ($90), Y : INY
  LDA.b #$CF : STA.b ($90), Y : INY
  LDA.b #$22 : STA.b ($90), Y

  LDY.b #$00 : LDA.b #$00
  STA.b ($92), Y : INY
  STA.b ($92), Y : INY
  STA.b ($92), Y
.skip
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

ExtraMasks_Bank6CEnd:
assert pc() <= $6D0000, "Masks/extra_masks.asm exceeded Bank $6C slice ($6CD000..$6CFFFF)"
print "Bank6C ExtraMasks End:            ", pc, " (", dec($6D0000-pc()), " B free in slice, used ", dec(ExtraMasks_Bank6CEnd-ExtraMasks_Bank6CStart), " B)"
pullpc
