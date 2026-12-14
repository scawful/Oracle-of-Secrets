; ==============================================================================
; Equipment 3x3 Extra Masks (#7 Goron, #8 Frog, #9 MC Fierce Deity) &
; Extra Magic Rings (#7 Mana, #8 Charge, #9 Whisp) Runtime (Bank $6C:D000..$6C:F407)
; ==============================================================================
; The main mask code ends before the Tier 2 SPC upload at $6C:F408.
;
; Strictly disjoint resources:
;   - Mask 4BPP Sheets + SP-7 Palettes: Banks $7B (Goron), $7C (Frog), $7D (MC Fierce Deity)
;     via Core/Generated/extra_mask_sheets.asm:
;       $XX:8000..EFFF = 28 KiB 4BPP sheet, $XX:F000..F01F = SP-7 palette.
;       Bank $7B tail: Goron form code at $7B:F020 and Tempest crystal helpers at $7B:FF80.
;       Bank $7D tail: $7D:F020..F31F Double Helix Sword (24t = 768 B),
;                      $7D:F320..F325 SP-5 C9..C11 Sword Palette (6 B),
;                      $7D:F340..F4BF Double Helix Crescent & Astral Tempest VFX (384 B).
;   - SRAM ($7EF466..$7EF46A, FreeBlock_Dreams checksummed):
;       GoronMaskOwned ($7EF466), FrogMaskOwned ($7EF467), FierceDeityMaskOwned ($7EF468),
;       FOUNDRINGS_EX ($7EF469), MAGICRINGS_EX ($7EF46A).
;       RingSlot1 ($7EF3A3) holds $08=Mana, $09=Charge, $0A=Whisp.
;   - Volatile WRAM ($7ECF00..$7ECF2F in UNUSED_7EC900, strictly < $7ED000).
;
; Bank $6C (>= $40) does NOT mirror low WRAM ($0000-$1FFF). Every routine either
; uses 24-bit .l / DP .b addressing or explicitly switches DBR=$7E/$00 (restoring
; caller DBR before exit), and preserves caller M/X widths.
; ==============================================================================

if not(defined("EQUIP_EXTRA_SRAM_DEFINED"))
  GoronMaskOwned       = $7EF466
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
  ExtraMask_WramStart      = $7ECF00
  Goron_PunchTimer         = $7ECF00
  Goron_PunchHand          = $7ECF01
  Goron_PunchCombo         = $7ECF02
  Goron_RollState          = $7ECF03
  Goron_RollTimer          = $7ECF04
  Goron_RollDir            = $7ECF05
  Goron_SpikeMpTimer       = $7ECF06
  Goron_PrevX              = $7ECF07
  Goron_PrevY              = $7ECF08
  Goron_Frame              = $7ECF4B
  Goron_UploadedFrame      = $7ECF4C
  Goron_StallCount         = $7ECF4D
  Goron_AreaKey            = $7ECF4E
  Goron_PunchDir           = $7ECF4F
  FrogTongue_State         = $7ECF09
  FrogTongue_Length        = $7ECF0A
  FrogTongue_Dir           = $7ECF0B
  FrogTongue_TipXLo        = $7ECF0C
  FrogTongue_TipXHi        = $7ECF0D
  FrogTongue_TipYLo        = $7ECF0E
  FrogTongue_TipYHi        = $7ECF0F
  FrogTongue_Cooldown      = $7ECF10
  FrogTongue_GrabSlot      = $7ECF11
  HelixBeam_Active         = $7ECF12
  HelixBeam_Timer          = $7ECF13
  HelixBeam_Dir            = $7ECF14
  HelixBeam_XLo            = $7ECF15
  HelixBeam_XHi            = $7ECF16
  HelixBeam_YLo            = $7ECF17
  HelixBeam_YHi            = $7ECF18
  HelixBeam_AreaKey        = $7ECF19
  HelixBeam_SpinPhase      = $7ECF1A
  ManaRing_Timer           = $7ECF1B
  FrogTongue_Hold          = $7ECF1C
  HelixTempest_Timer       = $7ECF1D
  HelixTempest_Dist        = $7ECF1E
  HelixTempest_WaveMask    = $7ECF1F
  HelixTempest_SavedDir    = $7ECF20
  HelixTempest_AreaKey     = $7ECF21
  HelixTempest_XLo         = $7ECF22
  HelixTempest_XHi         = $7ECF23
  HelixTempest_YLo         = $7ECF24
  HelixTempest_YHi         = $7ECF25
  HelixBeam_BurstTimer     = $7ECF26
  HelixTempest_DiagMask    = $7ECF27
  HelixTempest_DiagDist    = $7ECF28
  HelixTempest_BurstTimer  = $7ECF29
  HelixTempest_BurstXLo    = $7ECF2A
  HelixTempest_BurstXHi    = $7ECF2B
  HelixTempest_BurstYLo    = $7ECF2C
  HelixTempest_BurstYHi    = $7ECF2D
  HelixTempest_Vaporized   = $7ECF2E
  HelixTempest_CrystalHits = $7ECF58
  HelixTempest_CrystalRefresh = $7ECF5A
  FierceDeity_SwordActive  = $7ECF2F
  ExtraMask_WramEnd        = $7ECF30
endif

if not(defined("RINGS_POLISH_WRAM_DEFINED"))
  RingsPolish_WramStart    = $7ECF40
  Ring_ActiveFlashTimer    = $7ECF40 ; 1B: 0..16f Link proc glint countdown
  Ring_ActiveFlashStyle    = $7ECF41 ; 1B: OAM palette bits ($02/$04/$06/$08)
  Ring_SfxCooldown         = $7ECF42 ; 1B: 0..32f anti-spam cooldown for ring SFX
  Ring_PrevEquipped        = $7ECF43 ; 1B: last RingSlot1 seen in FrameTick
  Ring_HeartTimer          = $7ECF44 ; 1B: 0..63 smooth +1 HP tick counter
  Ring_BlastBurstTimer     = $7ECF45 ; 1B: 0..12f Blast Bomb/Bombchu ember burst
  Ring_BlastBurstXLo       = $7ECF46 ; 1B: 16-bit world X of exploding Bomb/Bombchu
  Ring_BlastBurstXHi       = $7ECF47
  Ring_BlastBurstYLo       = $7ECF48 ; 1B: 16-bit world Y of exploding Bomb/Bombchu
  Ring_BlastBurstYHi       = $7ECF49
  Ring_ChargeReadyChime    = $7ECF4A ; 1B: 1-shot latch once $79 >= #$30
  RingsPolish_WramEnd      = $7ECF4B
  assert RingsPolish_WramEnd <= $7ECF50
endif

!EXTRA_MASKS_DEFINED    = 1

!MaskID_Goron           = $0B
!MaskID_Frog            = $0C
!MaskID_FierceDeity     = $0D

!MaskBank_Goron         = $7B
!MaskBank_Frog          = $7C
!MaskBank_FierceDeity   = $7D
!MaskPal_Offset         = $F000

!RingID_Power           = $02
!RingID_Armor           = $03
!RingID_Heart           = $04
!RingID_Light           = $05
!RingID_Blast           = $06
!RingID_Steadfast       = $07
!RingID_Mana            = $08
!RingID_Charge          = $09
!RingID_Whisp           = $0A

!HeartRing_Interval     = 64      ; +1 HP every 64 frames (~1.07s) up to MAXHP

!ExtraOamAllocB         = $0DBA84 ; vanilla OAM_AllocateFromRegionB (behind Link)
!ExtraOamAllocC         = $0DBA88 ; vanilla OAM_AllocateFromRegionC (front of Link)
!ExtraOamAllocD         = $0DBA8C ; vanilla OAM_AllocateFromRegionD (preserves DBR)
!ExtraGetTileAttr       = $06E87B ; vanilla Sprite_GetTileAttr (DBR-safe; Y=$00, X=$02, A=floor)
!ExtraAncillaTileTbl    = $088853 ; vanilla Ancilla_TileCollisionBehaviorClass1.interaction ($01=wall)
!ExtraDecompSwordLong   = $00D2C8 ; vanilla DecompressSwordGraphics
!ExtraLoadSwordPalLong  = $1BED03 ; vanilla Palettes_Load_Sword

!FrogTongue_MaxLen      = 56      ; 56 px elastic reach (7 frames out, 3 hold, 7 back)
!FrogTongue_Step        = 8
!FrogTongue_HoldFrames  = 3
!FrogTongue_CD          = 18

!HelixBeam_Frames       = 42      ; 42 * 4 px = 168 px fast crescent blade wave
!HelixBeam_Speed        = 4
!HelixBeam_Damage       = 8
!HelixBeam_MpCost       = 4
!HelixBeam_BurstFrames  = 4

!HelixTempest_MpCost    = 8       ; Fierce Deity Y: 8 MP Astral Cyclone + 8-Way Starburst Nova
!HelixTempest_Frames    = 46      ; 20f Phase 1 Spin (46..27 + release 26) + 25f Phase 2 8-Way Nova (25..1)
!HelixTempest_SpinEnd   = 26      ; Timer >= 26 spins 360 deg via Pose $0F + Double Helix Sword; unlocks at 26
!HelixTempest_SlashDmg  = 10
!HelixTempest_WaveDmg   = 8
!HelixTempest_DiagDmg   = 6
!HelixTempest_MaxDist   = 116
!HelixTempest_MaxDiag   = 84

!ManaRing_Interval      = 96      ; +1 MP every 96 frames (~1.6s) up to $80

; ==============================================================================
; Vanilla Hooks (minimal, byte-asserted, zero Bank $2B/$2D bloat)
; ==============================================================================
pushpc

; 1. Sprite_AttemptDamageToLinkPlusRecoil ($06F3DB): Goron spike armor + Whisp bubble/spike guard.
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

; 6. DecompressSwordGraphics ($00D2FC) exit: keep Double Helix Sword 4BPP in GFX_SWORD ($7E9000)
;    whenever Fierce Deity Mask ($0D) is worn across file loads, room/menu exits, or sword upgrades.
;    Replaces 4 bytes: SEP #$30 : PLB : RTL ($E2 $30 $AB $6B).
org $00D2FC ; @hook module=Masks name=FierceDeity_SyncSwordAfterDecomp kind=jml target=FierceDeity_SyncSwordAfterDecomp expected_m=16 expected_x=16 protected_size=4
  assert read4($00D2FC) == $6BAB30E2, "DecompressSwordGraphics exit moved"
  JML FierceDeity_SyncSwordAfterDecomp|$800000
assert pc() == $00D300

; 7. Palettes_Load_Sword ($1BED24) exit: keep Double Helix Sword SP-5 C9..C11 palette synced
;    while wearing Fierce Deity Mask ($0D) (leaves Farore's $1BED05 entry hook untouched!).
;    Replaces 5 bytes: SEP #$30 : INC.b $15 : RTL ($E2 $30 $E6 $15 $6B).
org $1BED24 ; @hook module=Masks name=FierceDeity_SwordPalExitHook kind=jml target=FierceDeity_SwordPalExitHook expected_m=16 expected_x=16 protected_size=5
  assert read4($1BED24) == $15E630E2 && read1($1BED28) == $6B, "Palettes_Load_Sword exit moved"
  JML FierceDeity_SwordPalExitHook|$800000
  NOP
assert pc() == $1BED29

; 8. LinkOAM_DrawSwordSwingTip ($0DACE0, M=16, X=16): suppress vanilla Master Sword 8x8
;    blade-tip overlay ($3E/$3F/$2F/$05) while wearing owned Fierce Deity ($0D) so the
;    Double Helix Sword renders cleanly without the Master Sword tip stamped on top!
;    Replaces 4 bytes: LDA.l $7EF359 ($AF $59 $F3 $7E).
org $0DACE0 ; @hook module=Masks name=FierceDeity_SuppressSwordTipOverlay kind=jsl target=FierceDeity_SuppressSwordTipOverlay expected_m=16 expected_x=16 protected_size=4
  assert read4($0DACE0) == $7EF359AF, "LinkOAM_DrawSwordSwingTip $7EF359 load moved"
  JSL FierceDeity_SuppressSwordTipOverlay|$800000
assert pc() == $0DACE4

; 9. LinkOAM_NoAux ($0DA5DB, M=16, X=16): force spinning sword draw (A=#$0003 -> .is_spinning_mode)
;    while Fierce Deity ($0D) performs Astral Helix Tempest Phase 1 (Pose $0F) so the Double
;    Helix Sword renders through all 8 spin angles cleanly!
;    Replaces 5 bytes: LDA.b $5D : AND.w #$00FF ($A5 $5D $29 $FF $00).
org $0DA5DB ; @hook module=Masks name=FierceDeity_SpinWeaponCheck kind=jsl target=FierceDeity_SpinWeaponCheck expected_m=16 expected_x=16 protected_size=5
  assert read4($0DA5DB) == $FF295DA5 && read1($0DA5DF) == $00, "LinkOAM_NoAux $5D spin check moved"
  JSL FierceDeity_SpinWeaponCheck|$800000
  NOP
assert pc() == $0DA5E0

; ==============================================================================
; Bank $6C:D000..$6C:FFFF Exclusive Code & Tables (12 KiB slice after Wardrobe)
; ==============================================================================
org $6CD000 ; @manifest-org-bank=$6C
ExtraMasks_Bank6CStart:

; ------------------------------------------------------------------------------
; 1. EQUIPMENT 3x3 MENU HELPERS (slots 29..34: Goron, Frog, FD, Mana, Charge, Whisp)
; ------------------------------------------------------------------------------

; In: M/X=8, A = slot (29..34 / $1D..$22). Out: A = 1 if owned else 0, Z reflects A. Keeps X/Y/DBR.
EquipExt_Owned:
{
  CMP.b #$1D : BNE .chk_frog
    LDA.l GoronMaskOwned : CMP.b #$01 : BEQ .yes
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

EquipExt_IconGfx:
  dw $281C, $2828, $282D, $2830 ; 29 Goron Mask
  dw $3C48, $7C48, $3C50, $7C50 ; 30 Frog Mask
  dw $2C56, $6C56, $2C61, $6C61 ; 31 Fierce Deity Mask (credit: Thunder Wool shape)
  dw $3D48, $2C4A, $AC49, $AC4A ; 32 Mana Ring   (Pal 3 band + Pal 7 TL $148)
  dw $356E, $344A, $B449, $B44A ; 33 Charge Ring (Pal 5 band + Pal 5 TL $16E)
  dw $2D6F, $304A, $B049, $B04A ; 34 Whisp Ring  (Pal 4 band + Pal 3 TL $16F)

; HUD Y-box icon table for Extra Masks ($0023 Goron, $0024 Frog, $0025 Fierce Deity).
; Note: HUD Pal 2 ($28xx) matches Equipment Menu Pal 2 ($28xx) warm Goron ochre!
ExtraMasks_HudIconGfx:
  dw $281C, $2828, $282D, $2830 ; $23 Goron Mask   (HUD Pal 2 warm Goron ochre)
  dw $3C48, $7C48, $3C50, $7C50 ; $24 Frog Mask    (emerald green)
  dw $2C56, $6C56, $2C61, $6C61 ; $25 Fierce Deity (azure/white)

ExtraMasks_HudDrawY_Long:
{
  TXA : SEC : SBC.w #$0023 : ASL #3 : TAX
  LDA.l ExtraMasks_HudIconGfx+0, X : STA.l $7EC776
  LDA.l ExtraMasks_HudIconGfx+2, X : STA.l $7EC778
  LDA.l ExtraMasks_HudIconGfx+4, X : STA.l $7EC7B6
  LDA.l ExtraMasks_HudIconGfx+6, X : STA.l $7EC7B8
  RTL
}

EquipExt_DrawNameAndDesc:
{
  PHB : PHP
  SEP #$30
  LDA.l $7E020B : SEC : SBC.b #$1D : CMP.b #$06 : BCS .done
  PHA
  LDA.b #$7E : PHA : PLB
  REP #$30
  LDA $01,S : AND.w #$00FF : ASL : TAX
  LDA.l EquipExt_NamePtrs, X : TAX
  LDY.w #$0000
.name_loop
  LDA.l $6C0000, X : STA.w $1692, Y
  INX #2 : INY #2 : CPY.w #$001C : BCC .name_loop
  SEP #$30
  PLA : CMP.b #$03 : BCC .done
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
EquipExt_Name29: dw "__GORON_MASK__"
EquipExt_Name30: dw "__FROG_MASK___"
EquipExt_Name31: dw "_FIERCE_DEITY_"
EquipExt_Name32: dw "__MANA_RING___"
EquipExt_Name33: dw "_CHARGE_RING__"
EquipExt_Name34: dw "__WHISP_RING__"

EquipExt_Desc32: dw "__REGENERATES_MP__"
EquipExt_Desc33: dw "_FAST_SPIN_CHARGE_"
EquipExt_Desc34: dw "NO_CURSE_OR_SPIKES"
pulltable

; ------------------------------------------------------------------------------
; 2. MASK LIFECYCLE, BINDING, PALETTE, & DOUBLE HELIX SWORD SYNC
; ------------------------------------------------------------------------------

; Clears all volatile Extra Mask / Ring WRAM ($7ECF00..$7ECF2E — preserving
; FierceDeity_SwordActive $7ECF2F so Palette_ArmorAndGloves restores vanilla sword
; cleanly when unmasking!) and releases any active Frog Tongue / Helix Tempest locks.
; Preserves A (16-bit), X (16-bit), Y (16-bit), DBR, P.
ExtraMasks_ClearAll:
{
  PHP : REP #$30 : PHA : PHX
  SEP #$20
if defined("GORON_MASK_DEFINED")
  JSL Goron_ClearState
endif
  ; Release movement/facing/vortex-armor/16-bit shake locks if Frog Tongue or Helix Tempest held them!
  LDA.l FrogTongue_State : ORA.l HelixTempest_Timer : BEQ .clr_wram
    LDA.b #$00
    STA.l $7E02E4
    LDA.l HelixTempest_Timer : BEQ .no_vortex_inv
      PHA
      LDA.b #$00
      STA.l $7E011A : STA.l $7E011B : STA.l $7E011C : STA.l $7E011D
      PLA
      CMP.b #!HelixTempest_SpinEnd : BCC .no_vortex_inv
        LDA.b #$00 : STA.l $7E037B
.no_vortex_inv
    LDA.l $7E0050 : AND.b #$FE : STA.l $7E0050
.clr_wram
  LDX.w #(FierceDeity_SwordActive-ExtraMask_WramStart-1)
  LDA.b #$00
.clr
  STA.l ExtraMask_WramStart, X
  DEX : BPL .clr
  LDA.b #$FF : STA.l FrogTongue_GrabSlot
  ; Rings only: Goron_Frame..Goron_PunchDir follow at RingsPolish_WramEnd, and
  ; Goron_ClearState above has already set Goron_UploadedFrame to $FF.
  LDX.w #(RingsPolish_WramEnd-RingsPolish_WramStart-1)
  LDA.b #$00
.clr_rings
  STA.l RingsPolish_WramStart, X
  DEX : BPL .clr_rings
  REP #$30 : PLX : PLA : PLP
  RTL
}

; Called from MaskBinding_Get when BoundMask is 7..9.
; In: M/X=8, A = BoundMask (7..9). Out: A = validated BoundMask (7..9) or 0, Z reflects A. Keeps X/Y.
ExtraMasks_BindingGet:
{
  CMP.b #$07 : BNE .chk8
    LDA.l GoronMaskOwned : CMP.b #$01 : BNE .none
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

; Copies 768 B ($0300) Double Helix Sword 4BPP (Bank $7D:F020) into GFX_SWORD ($7E9000..$7E92FF)
; and marks FierceDeity_SwordActive = 1. Preserves A(16), X(16), Y(16), DBR, P.
FierceDeity_CopySwordGfx_Near:
{
  PHP : REP #$30 : PHA : PHX : PHB
  LDX.w #$02FE
.copy
  LDA.l FierceDeity_SwordGfx, X
  STA.l $7E9000, X
  DEX #2 : BPL .copy
  SEP #$20
  LDA.b #$01 : STA.l FierceDeity_SwordActive
  REP #$30 : PLB : PLX : PLA : PLP
  RTS
}

; Writes Double Helix Sword SP-5 C9..C11 ($7D:F320: $7AEF, $7FF9, $590B) to CGRAM aux/live
; ($7EC4B2..$7EC4B7 / $7EC6B2..$7EC6B7) via LoadDayNightPaletteEffect (zero shield bleed!).
; Preserves A(16), X(16), Y(16), DP, DBR, P.
FierceDeity_ApplySwordPalette_Near:
{
  PHP : PHD : PHB : REP #$30 : PHA : PHX : PHY
  PEA.w $0000 : PLD
  LDY.w #$0004
.loop
  PHY
  TYX : LDA.l FierceDeity_SwordPal, X : PHA
  TYA : CLC : ADC.w #$01B2 : TAX
  PLA
  JSL LoadDayNightPaletteEffect
  REP #$30
  PLY
  TYX : STA.l $7EC6B2, X
  DEY #2 : BPL .loop
  SEP #$20
  INC.b $15
  REP #$30 : PLY : PLX : PLA : PLB : PLD : PLP
  RTS
}

; Hook at DecompressSwordGraphics exit ($00D2FC, M=16, X=16, caller B pushed on stack).
; Replaces SEP #$30 : PLB : RTL.
FierceDeity_SyncSwordAfterDecomp:
{
  SEP #$20
  LDA.l $7E02B2 : CMP.b #!MaskID_FierceDeity : BNE .vanilla
  LDA.l FierceDeityMaskOwned : CMP.b #$01 : BNE .vanilla
    JSR FierceDeity_CopySwordGfx_Near
.vanilla
  SEP #$30
  PLB
  RTL
}

; Hook at Palettes_Load_Sword exit ($1BED24, M=16, X=16).
; Replaces SEP #$30 : INC $15 : RTL.
FierceDeity_SwordPalExitHook:
{
  SEP #$20
  LDA.l $7E02B2 : CMP.b #!MaskID_FierceDeity : BNE .vanilla
  LDA.l FierceDeityMaskOwned : CMP.b #$01 : BNE .vanilla
    JSR FierceDeity_ApplySwordPalette_Near
.vanilla
  SEP #$30
  INC.b $15
  RTL
}

; Hook at LinkOAM_DrawSwordSwingTip ($0DACE0, M=16, X=16).
; Suppresses vanilla Master Sword 8x8 tip overlay ($3E/$3F/$2F/$05) while wearing owned
; Fierce Deity ($0D); returns real equipped sword level ($7EF359) otherwise.
FierceDeity_SuppressSwordTipOverlay:
{
  LDA.l $7E02B2 : AND.w #$00FF : CMP.w #!MaskID_FierceDeity : BNE .vanilla
  LDA.l FierceDeityMaskOwned : AND.w #$00FF : CMP.w #$0001 : BNE .vanilla
    LDA.w #$0000
    RTL
.vanilla
  LDA.l $7EF359
  RTL
}

; Starting Pose $0F spin ring offset in $02..$09 by ($2F >> 1): U=4($06), D=0($02), L=2($04), R=6($08).
ExtraMasks_SpinDirStart:
  db $04, $00, $02, $06

; Hook at LinkOAM_NoAux ($0DA5DB, M=16, X=16, DBR=$0D).
; Routes Pose $0F Double Helix Sword rendering via vanilla .check_sword during Fierce Deity spin!
FierceDeity_SpinWeaponCheck:
{
  LDA.l $7E02B2 : AND.w #$00FF : CMP.w #!MaskID_FierceDeity : BNE .vanilla
  LDA.l HelixTempest_Timer : AND.w #$00FF : CMP.w #!HelixTempest_SpinEnd : BCC .vanilla
  LDA.b $5D : ORA.w $02E0 : AND.w #$00FF : BNE .vanilla
    LDA.w #$0003
    RTL
.vanilla
  LDA.b $5D : AND.w #$00FF
  RTL
}

; Called from MirrorShield_RefreshColor8 ($0ED73C, M/X=8) on normal equipment refresh / shock recovery.
; Keeps Double Helix Sword SP-5 palette synced without touching electrocution zap/bunny frames.
; Preserves A/X/Y/DBR/P.
FierceDeity_RefreshSwordPalHook:
{
  PHP : PHA
  SEP #$20
  LDA.l $7E02B2 : CMP.b #!MaskID_FierceDeity : BNE .done
  LDA.l FierceDeityMaskOwned : CMP.b #$01 : BNE .done
    JSR FierceDeity_ApplySwordPalette_Near
.done
  PLA : PLP
  RTL
}

; Called from Palette_ArmorAndGloves when !CurrentMask != #$0D and FierceDeity_SwordActive != 0.
; Cleanly restores Link's equipped sword graphics ($00D2C8) & SP-5 palette ($1BED03).
; Preserves A(16), X(16), Y(16), DP $00..$0F, DBR, P.
FierceDeity_RestoreVanillaSword:
{
  PHP : REP #$30 : PHA : PHX : PHY : PHB
  SEP #$20
  LDA.b #$00 : STA.l FierceDeity_SwordActive
  ; Skip WRAM decompression during Save & Quit ($10 == $17) — file reload handles it.
  LDA.b $10 : CMP.b #$17 : BEQ .exit
  REP #$30
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  SEP #$30
  LDA.b #$00 : PHA : PLB
  JSL !ExtraDecompSwordLong
  SEP #$30
  JSL !ExtraLoadSwordPalLong
  REP #$30
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
.exit
  REP #$30 : PLB : PLY : PLX : PLA : PLP
  RTL
}

; Called from Palette_ArmorAndGloves when !CurrentMask is $0B, $0C, or $0D.
; Sets $BC to $7B/$7C/$7D and uploads SP-7 from $XX:F000 via Mask_LoadSp7PaletteTimed.
; When $0D (Fierce Deity), also loads Double Helix Sword 4BPP ($7E9000) & SP-5 palette!
; In: M/X=8, A = !CurrentMask ($0B/$0C/$0D). Out: SEP #$30, preserves X/Y/DBR.
ExtraMasks_ApplyPalette:
{
  PHP : REP #$10 : PHX : PHY : PHB
  SEP #$20
  SEC : SBC.b #!MaskID_Goron
  CMP.b #$03 : BCS .done
  REP #$20 : AND.w #$00FF : TAX : SEP #$20
  LDA.l ExtraMasks_BankTable, X
  STA.b $BC                             ; set active Link 4BPP bank ($7B/$7C/$7D)
  LDX.w #!MaskPal_Offset                ; $F000 in mask bank (32 B w/ $0000 word-0)
  JSL Mask_LoadSp7PaletteTimed
  LDA.b $BC : CMP.b #!MaskBank_FierceDeity : BNE .done
    JSR FierceDeity_CopySwordGfx_Near
    JSR FierceDeity_ApplySwordPalette_Near
.done
  REP #$10 : PLB : PLY : PLX : PLP
  RTL
}

ExtraMasks_BankTable:
  db !MaskBank_Goron, !MaskBank_Frog, !MaskBank_FierceDeity

; ------------------------------------------------------------------------------
; 3. GAMEPLAY HOOKS (Contact Guard, Wet Stride, Melee Boost, Helix Beam, Rings)
; ------------------------------------------------------------------------------

ExtraMasks_ContactDamageGuard:
{
  LDA.l $7E031F
  ORA.l $7E037B
  BNE .blocked

  ; 1. Goron Mask ($0B) Spiked Roll Contact Armor: spiked ball shrugs off bumps cleanly.
  LDA.l $7E02B2 : CMP.b #!MaskID_Goron : BNE .chk_whisp
  LDA.l GoronMaskOwned : CMP.b #$01 : BNE .chk_whisp
    LDA.l Goron_RollState : CMP.b #$03 : BEQ .blocked

.chk_whisp
  ; 2. Whisp Ring ($0A): immune to Antifairy/Bubble ($15,$77,$82), BunnyBeam ($D1), Spike Blocks ($7D,$8A).
  LDA.l RingSlot1 : CMP.b #!RingID_Whisp : BNE .allow
    LDA.l $7E0E20, X
    JSR ExtraMasks_IsWhispHazard_Near
    BCC .allow
      JSR Ring_OnWhispWard_Near
      BRA .blocked

.allow
  LDA.b #$00
  RTL
.blocked
  LDA.b #$01
  RTL
}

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

Whisp_HazardTable:
  db $15, $77, $7D, $82, $8A, $D1
Whisp_HazardTableEnd:

FrogMask_WetStrideCheck:
{
  LDA.b $5E : STA.b $00
  LDA.l $7E0351
  CMP.b #$01 : BNE .done
  LDA.l $7E02B2 : CMP.b #!MaskID_Frog : BNE .slosh
  LDA.l FrogMaskOwned : CMP.b #$01 : BNE .slosh
    LDA.b #$00
    RTL
.slosh
  LDA.b #$01
.done
  ORA.b #$00
  RTL
}

ExtraMasks_FierceDeityMeleeBoost:
{
  PHA
  LDA.l $7E02B2 : CMP.b #!MaskID_FierceDeity : BNE .keep
  LDA.l FierceDeityMaskOwned : CMP.b #$01 : BNE .keep
  LDA.l $7E0CF2 : CMP.b #$04 : BCS .keep
                  CMP.b #$01 : BCC .keep
  PLA
  CMP.b #$01 : BCC .ret
  CMP.b #$E9 : BCS .ret
  CLC : ADC.b #$10
  CMP.b #$E9 : BCC .ret
    LDA.b #$E8
.ret
  RTL
.keep
  PLA
  RTL
}

; Spawn offsets (16-bit) cleanly off the forked Double Helix Sword tip (+14 px from Link center)
; by $2F (0=U, 2=D, 4=L, 6=R) so the Crescent Wave peels ahead of the blade without covering it!
HelixBeam_SpawnOffX16:
  dw $0008, $0008, $FFFA, $0016
HelixBeam_SpawnOffY16:
  dw $FFFA, $0016, $0008, $0008

; Called from MagicRing_CheckForLight ($079C77, M/X=8) on every sword swing!
; If wearing owned Fierce Deity Mask ($0D) and MP >= 4 (and no Helix Beam already flying),
; spends 4 MP and fires a 16x16 Double Helix Crescent Blade Wave at ANY HP!
; Out: C=1 if Helix Beam fired (suppressing duplicate vanilla sword beam), C=0 otherwise.
; Keeps X/Y/DBR.
ExtraMasks_TryFireHelixBeam:
{
  LDA.l $7E02B2 : CMP.b #!MaskID_FierceDeity : BNE .no
  LDA.l FierceDeityMaskOwned : CMP.b #$01 : BNE .no
  LDA.l HelixBeam_Active : BNE .no
  LDA.l MagicPower : CMP.b #!HelixBeam_MpCost : BCC .no

  SEC : SBC.b #!HelixBeam_MpCost : STA.l MagicPower

  LDA.b #$01 : STA.l HelixBeam_Active
  LDA.b #!HelixBeam_Frames : STA.l HelixBeam_Timer
  LDA.b $2F : AND.b #$06 : STA.l HelixBeam_Dir
  LDA.b #$00
  STA.l HelixBeam_SpinPhase
  STA.l HelixBeam_BurstTimer

  ; Spawn 8 px ahead of Link center along $2F facing (right off the Double Helix blade tip!)
  PHX
  LDA.b $2F : AND.b #$06 : TAX
  REP #$20
  LDA.b $22 : CLC : ADC.l HelixBeam_SpawnOffX16, X : STA.l HelixBeam_XLo
  LDA.b $20 : CLC : ADC.l HelixBeam_SpawnOffY16, X : STA.l HelixBeam_YLo
  SEP #$20
  PLX

  LDA.b $1B : BNE .in_room
    LDA.b $8A : BRA .stamp
.in_room
  LDA.b $A0
.stamp
  STA.l HelixBeam_AreaKey
  LDA.b #$37 : STA.l $7E012E            ; SFX2.37 Master Sword energy beam
  SEC
  RTL
.no
  CLC
  RTL
}

ExtraRings_CheckMana:
{
  LDA.l RingSlot1 : CMP.b #!RingID_Mana : BNE .reset
  LDA.l MagicPower : CMP.b #$80 : BCS .reset
  LDA.l ManaRing_Timer : INC A
  CMP.b #!ManaRing_Interval : BCC .store
    LDA.b #$00 : STA.l ManaRing_Timer
    LDA.l MagicPower : INC A : STA.l MagicPower
    LDA.b #$08 : STA.l Ring_ActiveFlashTimer
    LDA.b #$04 : STA.l Ring_ActiveFlashStyle
    LDA.l $7E012F : BNE .done
      LDA.b #$1D : STA.l $7E012F        ; SFX3.$1D subtle magic meter pulse
.done
    RTL
.store
  STA.l ManaRing_Timer
  RTL
.reset
  LDA.b #$00 : STA.l ManaRing_Timer
  RTL
}

; Smooth +1 HP every 64 frames up to MAXHP while wearing Heart Ring ($04).
; Called from ExtraMasks_FrameTick during active gameplay ($10=$07/$09/$0B, CURHP > 0).
ExtraRings_CheckHeart_Near:
{
  LDA.l RingSlot1 : CMP.b #!RingID_Heart : BNE .reset
  LDA.l $7EF36D : BEQ .reset
  CMP.l $7EF36C : BCS .reset
  LDA.l Ring_HeartTimer : INC A
  CMP.b #!HeartRing_Interval : BCC .store
    LDA.b #$00 : STA.l Ring_HeartTimer
    LDA.l $7EF36D : INC A : STA.l $7EF36D
    LDA.b #$08 : STA.l Ring_ActiveFlashTimer
    LDA.b #$06 : STA.l Ring_ActiveFlashStyle
    LDA.w $012F : BNE .done
      LDA.b #$0D : STA.w $012F          ; SFX3.$0D soft HUD heart blip
.done
    RTS
.store
  STA.l Ring_HeartTimer
  RTS
.reset
  LDA.b #$00 : STA.l Ring_HeartTimer
  RTS
}

; Shared Whisp Ring ($0A) ward feedback: violet sparkle + gated SFX3.$30.
; DBR-agnostic (.l addressing); preserves X, Y, DBR.
Ring_OnWhispWard_Near:
{
  LDA.b #10 : STA.l Ring_ActiveFlashTimer
  LDA.b #$08 : STA.l Ring_ActiveFlashStyle
  LDA.l Ring_SfxCooldown : BNE .done
    LDA.b #$30 : STA.l $7E012F          ; SFX3.$30 magic ward zap/plop
    LDA.b #24 : STA.l Ring_SfxCooldown
.done
  RTS
}

; Power Ring ($02) strike feedback: gold glint + gated SFX3.$25. Preserves A/X/Y/DBR/P.
Ring_OnPowerStrike_Long:
{
  PHP : PHA
  SEP #$30
  LDA.b #$08 : STA.l Ring_ActiveFlashTimer
  LDA.b #$02 : STA.l Ring_ActiveFlashStyle
  LDA.l Ring_SfxCooldown : BNE .done
    LDA.b #$25 : STA.l $7E012F          ; SFX3.$25 heavy impact chime
    LDA.b #16 : STA.l Ring_SfxCooldown
.done
  PLA : PLP
  RTL
}

; Armor Ring ($03) parry feedback: blue parry glint + gated SFX2.$05. Preserves A/X/Y/DBR/P.
Ring_OnArmorParry_Long:
{
  PHP : PHA
  SEP #$30
  LDA.b #10 : STA.l Ring_ActiveFlashTimer
  LDA.b #$04 : STA.l Ring_ActiveFlashStyle
  LDA.l Ring_SfxCooldown : BNE .done
    LDA.b #$05 : STA.l $7E012E          ; SFX2.$05 shield/armor clink
    LDA.b #24 : STA.l Ring_SfxCooldown
.done
  PLA : PLP
  RTL
}

; Steadfast Ring ($07) brace feedback: steel blue brace glint + gated SFX2.$22. Preserves A/X/Y/DBR/P.
Ring_OnSteadfastBrace_Long:
{
  PHP : PHA
  SEP #$30
  LDA.b #$08 : STA.l Ring_ActiveFlashTimer
  LDA.b #$04 : STA.l Ring_ActiveFlashStyle
  LDA.l Ring_SfxCooldown : BNE .done
    LDA.b #$22 : STA.l $7E012E          ; SFX2.$22 firm stance thud
    LDA.b #16 : STA.l Ring_SfxCooldown
.done
  PLA : PLP
  RTL
}

; Light Ring ($05) sword beam glint when firing below full HP. Preserves A/X/Y/DBR/P.
Ring_OnLightBeam_Long:
{
  PHP : PHA
  SEP #$30
  LDA.b #$08 : STA.l Ring_ActiveFlashTimer
  LDA.b #$02 : STA.l Ring_ActiveFlashStyle
  PLA : PLP
  RTL
}

; Blast Ring ($06) Bomb/Bombchu ember burst at ancilla slot X + gated SFX2.$2A.
; DBR-agnostic; preserves X, Y, DBR.
Ring_TriggerBlastBurst_Near:
{
  LDA.l Ring_BlastBurstTimer : BNE .sfx_only
    LDA.l $7E0C04, X : STA.l Ring_BlastBurstXLo
    LDA.l $7E0C18, X : STA.l Ring_BlastBurstXHi
    LDA.l $7E0BFA, X : STA.l Ring_BlastBurstYLo
    LDA.l $7E0C0E, X : STA.l Ring_BlastBurstYHi
    LDA.b #12 : STA.l Ring_BlastBurstTimer
.sfx_only
  LDA.l Ring_SfxCooldown : BNE .done
    LDA.b #$2A : STA.l $7E012E          ; SFX2.$2A fire splash / Bombos spell
    LDA.b #24 : STA.l Ring_SfxCooldown
.done
  RTS
}

; Called from MagicRing_CheckForBlast ($06ECBF) when Bomb/Bombchu ($07) damages a sprite.
; Reads ancilla slot from $0FB6. Preserves X, Y, DBR, P.
Ring_OnBlastHit_Long:
{
  PHP : PHX
  SEP #$30
  LDA.l $7E0FB6
  CMP.b #$0A : BCS .sfx_fallback
    TAX
    JSR Ring_TriggerBlastBurst_Near
    BRA .done
.sfx_fallback
  LDA.l Ring_SfxCooldown : BNE .done
    LDA.b #$2A : STA.l $7E012E
    LDA.b #24 : STA.l Ring_SfxCooldown
.done
  PLX : PLP
  RTL
}

; Scans ancilla slots 0..9 for exploding Bomb/Bombchu ($0C4A == $07, $0C5E == $01)
; so empty-room detonations still emit the Blast ember burst + SFX2.$2A.
Ring_CheckBlastDetonation_Near:
{
  LDX.b #$09
.scan
  LDA.l $7E0C4A, X : CMP.b #$07 : BNE .next
  LDA.l $7E0C5E, X : CMP.b #$01 : BNE .next
    JSR Ring_TriggerBlastBurst_Near
    RTS
.next
  DEX : BPL .scan
  RTS
}

ChargeRing_TickSpinCharge:
{
  INC.b $79
  LDA.l RingSlot1 : CMP.b #!RingID_Charge : BNE .done
  LDA.b $79
  CMP.b #$30 : BEQ .chk_chime
  CMP.b #$40 : BCS .done
    INC.b $79
    LDA.b $79
.chk_chime
  CMP.b #$30 : BCC .done
  LDA.l Ring_ChargeReadyChime : BNE .done
    LDA.b #$01 : STA.l Ring_ChargeReadyChime
    LDA.b #12 : STA.l Ring_ActiveFlashTimer
    LDA.b #$02 : STA.l Ring_ActiveFlashStyle
    LDA.b #$2A : STA.l $7E012F          ; SFX3.$2A charged spin chime alongside SFX2.$37
.done
  LDA.b $79
  RTL
}

WhispRing_AntifairyDrain:
{
  LDA.l RingSlot1 : CMP.b #!RingID_Whisp : BNE .vanilla
    JSR Ring_OnWhispWard_Near
    JML $06A538
.vanilla
  LDA.l $7EF36E
  JML $06A526
}

WhispRing_BunnyBeamGuard:
{
  LDA.l RingSlot1 : CMP.b #!RingID_Whisp : BNE .vanilla
    JSR Ring_OnWhispWard_Near
    JML $1D8647
.vanilla
  STZ.w $0DD0, X
  LDA.b #$80
  JML $1D863F
}

ExtraRings_GrantUnfoundEx:
{
  LDA.l MAGICRINGS_EX : EOR.b #$FF : AND.l FOUNDRINGS_EX : AND.b #!RingEx_AllMask : BNE .none
  LDA.l FOUNDRINGS_EX : ORA.l MAGICRINGS_EX : EOR.b #$FF : AND.b #!RingEx_AllMask : BEQ .none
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
; 4. GORON ROLL, FROG TONGUE LASH, CRESCENT BEAM, & ASTRAL HELIX TEMPEST
; ------------------------------------------------------------------------------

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
; Handles Y-button activation for Goron ($0B), Frog ($0C), and Fierce Deity ($0D).
; Preserves X, Y, DBR.
ExtraMasks_YActionTick:
{
  PHP : PHX : PHY : PHB
  SEP #$30
  LDA.b #$7E : PHA : PLB

  LDA.w $02B2
  CMP.b #!MaskID_Goron : BEQ .goron
  CMP.b #!MaskID_Frog : BNE + : BRL .frog : +
  CMP.b #!MaskID_FierceDeity : BNE + : BRL .fierce_deity : +
  BRL .done

.goron
if defined("GORON_MASK_DEFINED")
  JSL Goron_YActionTick
endif
  BRL .done

.frog
  LDA.l FrogMaskOwned : CMP.b #$01 : BEQ + : BRL .done : +
  LDA.b $F4 : AND.b #$40 : BNE + : BRL .done : +
  LDA.b #$40 : TRB.b $F4
  JSR ExtraMasks_CanAct_Near : BCS + : BRL .done : +
  LDA.l FrogTongue_State : BEQ + : BRL .done : +
  LDA.l FrogTongue_Cooldown : BEQ + : BRL .done : +

  LDA.b #$01 : STA.l FrogTongue_State
  LDA.b #!FrogTongue_Step : STA.l FrogTongue_Length
  LDA.b #$00 : STA.l FrogTongue_Hold
  LDA.b #!FrogTongue_CD : STA.l FrogTongue_Cooldown
  LDA.b #$FF : STA.l FrogTongue_GrabSlot
  LDA.b $2F : AND.b #$06 : STA.l FrogTongue_Dir
  LDA.b #$01 : TSB.b $50 : STA.w $02E4
  LDA.b #$02 : STA.w $02E3
  JSR FrogTongue_UpdateTip_Near
  LDA.b #$0A : STA.w $012E
  BRL .done

.fierce_deity
  LDA.l FierceDeityMaskOwned : CMP.b #$01 : BEQ + : BRL .done : +
  LDA.b $F4 : AND.b #$40 : BNE + : BRL .done : +
  LDA.b #$40 : TRB.b $F4                ; Fierce Deity owns Y (Astral Helix Tempest)
  JSR ExtraMasks_CanAct_Near : BCS + : BRL .done : +
  LDA.l HelixTempest_Timer : BEQ + : BRL .done : +
  LDA.l MagicPower : CMP.b #!HelixTempest_MpCost : BCS .fd_mp_ok
    LDA.b #$3C : STA.w $012E            ; SFX2.3C insufficient MP buzz
    BRL .done
.fd_mp_ok
  SEC : SBC.b #!HelixTempest_MpCost : STA.l MagicPower

  LDA.b #!HelixTempest_Frames : STA.l HelixTempest_Timer
  LDA.b #$0A : STA.l HelixTempest_Dist
  LDA.b #$08 : STA.l HelixTempest_DiagDist
  LDA.b #$0F
  STA.l HelixTempest_WaveMask           ; 4 cardinal 16x16 crescents armed for climax
  STA.l HelixTempest_DiagMask           ; 4 diagonal 8x8 braided helix orbs armed
  LDA.b #$00
  STA.l HelixTempest_BurstTimer
  JSL HelixTempest_ResetCastHits_Long|$800000
  STA.l HelixBeam_Active
  STA.l HelixBeam_Timer
  STA.l HelixBeam_BurstTimer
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
  ; Phase 1 stance lock + brief vortex armor ($037B=1, cleanly cleared at SpinEnd/abort)
  LDA.b #$01 : TSB.b $50 : STA.w $02E4 : STA.w $037B
  LDA.b #$02 : STA.w $02E3
  LDA.b #$37 : STA.w $012E              ; SFX2.37 Master Sword astral burst
  LDA.b #$23 : STA.w $012F              ; SFX3.23 spin sword whoosh

.done
  PLB : PLY : PLX : PLP
  RTL
}

; Per-frame runtime tick called from LinkMain_FrameHook (M/X=8).
; Preserves A/X/Y/DBR/P.
ExtraMasks_FrameTick:
{
  PHP : REP #$20 : PHA : SEP #$20
  ; Fast idle exit before PHX/PHY/PHB when unequipped (RingSlot1 == 0 == Prev) and all timers/FX idle.
  LDA.l RingSlot1 : ORA.l Ring_PrevEquipped : BNE .full
  LDA.l $7E02B2 : CMP.b #!MaskID_Goron : BEQ .full
  LDA.l Goron_PunchTimer : ORA.l Goron_PunchCombo : ORA.l Goron_RollState
  ORA.l FrogTongue_Cooldown : ORA.l HelixTempest_BurstTimer
  ORA.l Ring_ActiveFlashTimer : ORA.l Ring_SfxCooldown : ORA.l Ring_BlastBurstTimer
  ORA.l Ring_ChargeReadyChime : ORA.l FrogTongue_State
  ORA.l HelixBeam_Active : ORA.l HelixBeam_BurstTimer : ORA.l HelixTempest_Timer : BNE .full
  REP #$20 : PLA : PLP
  RTL
.full
  REP #$10 : PHX : PHY : PHB
  SEP #$30
  LDA.b #$7E : PHA : PLB

  LDA.l FrogTongue_Cooldown  : BEQ + : DEC : STA.l FrogTongue_Cooldown  : +

  ; Decrement Tempest impact/vaporize burst timer when Tempest itself is idle
  LDA.l HelixTempest_BurstTimer : BEQ + : DEC : STA.l HelixTempest_BurstTimer : +

  ; Ring visual/SFX cooldown timers
  LDA.l Ring_ActiveFlashTimer : BEQ + : DEC A : STA.l Ring_ActiveFlashTimer : +
  LDA.l Ring_SfxCooldown      : BEQ + : DEC A : STA.l Ring_SfxCooldown      : +
  LDA.l Ring_BlastBurstTimer  : BEQ + : DEC A : STA.l Ring_BlastBurstTimer  : +

  ; Reset passive/charge ring state whenever RingSlot1 changes
  LDA.l RingSlot1 : CMP.l Ring_PrevEquipped : BEQ .same_ring
    STA.l Ring_PrevEquipped
    LDA.b #$00
    STA.l Ring_HeartTimer
    STA.l ManaRing_Timer
    STA.l Ring_ChargeReadyChime
.same_ring

  ; Clear Charge Ring 1-shot chime latch once spin charge resets or ring unequipped
  LDA.l Ring_ChargeReadyChime : BEQ .after_chg_reset
    LDA.l RingSlot1 : CMP.b #!RingID_Charge : BNE .clr_chg
    LDA.b $79 : CMP.b #$30 : BCS .after_chg_reset
.clr_chg
    LDA.b #$00 : STA.l Ring_ChargeReadyChime
.after_chg_reset

  ; Whisp Ring passive jinx/curse guard (clears BOTH $03F5 and $03F6!)
  LDA.l RingSlot1 : CMP.b #!RingID_Whisp : BNE .after_whisp
    LDA.w $03F5 : ORA.w $03F6 : BEQ .after_whisp
      STZ.w $03F5
      STZ.w $03F6
      JSR Ring_OnWhispWard_Near
.after_whisp

  ; Active-gameplay passive ticks: Heart Ring (+1 HP/64f), Mana Ring (+1 MP/96f),
  ; and Blast Ring empty-room Bomb/Bombchu detonation burst detector.
  LDA.b $11 : BNE .after_passive_rings
  LDA.b $10
  CMP.b #$07 : BEQ .ring_gameplay_ok
  CMP.b #$09 : BEQ .ring_gameplay_ok
  CMP.b #$0B : BNE .after_passive_rings
.ring_gameplay_ok
  LDA.l $7EF36D : BEQ .after_passive_rings
    JSR ExtraRings_CheckHeart_Near
    JSL ExtraRings_CheckMana|$800000
    LDA.l RingSlot1 : CMP.b #!RingID_Blast : BNE .after_passive_rings
      JSR Ring_CheckBlastDetonation_Near
.after_passive_rings

  ; Goron Mask ($0B) frame state & punch hitbox tick
if defined("GORON_MASK_DEFINED")
  LDA.w $02B2 : CMP.b #!MaskID_Goron : BNE .after_goron
    JSL Goron_FrameTick
.after_goron
endif

  LDA.l FrogTongue_State   : BEQ + : JSR FrogTongue_Tick_Near  : +
  LDA.l HelixBeam_Active : ORA.l HelixBeam_BurstTimer : BEQ + : JSR HelixBeam_Tick_Near : +
  LDA.l HelixTempest_Timer : BEQ + : JSR HelixTempest_Tick_Near : +

  REP #$30 : PLB : PLY : PLX : PLA : PLP
  RTL
}

ExtraMasks_FlipCrystalSwitch_Near:
{
  LDA.w SprRecoil, Y : BNE .already
  ; Sprite $1E decrements $0B to $0A on its toggle. This hit toggles now,
  ; so start at its post-toggle cooldown to avoid scheduling a second flip.
  LDA.b #$0A : STA.w SprRecoil, Y
  LDA.l $7EC172 : EOR.b #$01 : STA.l $7EC172
  LDA.b $1B : BEQ +
    LDA.b #$16 : STA.b $11
  +
  LDA.b #$25 : STA.w $012F
.already
  RTS
}

ExtraMasks_DamageSprite_Near:
{
  STA.b $07
  LDA.w SprHealth, Y : SEC : SBC.b $07
  BEQ .kill : BCC .kill
    STA.w SprHealth, Y
    LDA.b #$10 : STA.w SprRecoil, Y
    LDA.b #$08 : STA.w $012F
    BRA .knock
.kill
  LDA.b #$00 : STA.w SprHealth, Y
  LDA.b #$06 : STA.w SprState, Y
  LDA.b #$0F : STA.w SprDeath, Y
  LDA.b #$08 : STA.w $012F
.knock
  LDX.b $06
  LDA.l ExtraMasks_RecoilY, X : STA.w SprYRecoil, Y
  LDA.l ExtraMasks_RecoilX, X : STA.w SprXRecoil, Y
  RTS
}

ExtraMasks_RecoilY:
  db $E0, $00, $20, $00, $00, $00, $00, $00
ExtraMasks_RecoilX:
  db $00, $00, $00, $00, $E0, $00, $20, $00

ExtraMasks_HitSpritePoint_Near:
{
  LDA.w SprState, Y : CMP.b #$09 : BNE .miss
  LDA.w SprPause, Y : ORA.w SprDeath, Y : BNE .miss
  LDA.w SprFloor, Y : CMP.b $EE : BNE .miss
  LDA.w SprType, Y : CMP.b #$8A : BNE +      ; row 585: room-placed spike block ($0E90==0)
    LDA.w $0E90, Y : BEQ .miss               ; is never a mask-attack target
  +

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

; Long wrappers exported for Bank $7B Masks/goron_mask.asm (expects M/X=8, DBR=$7E)
ExtraMasks_FlipCrystalSwitch_Long:
  JSR ExtraMasks_FlipCrystalSwitch_Near
  RTL

ExtraMasks_DamageSprite_Long:
  JSR ExtraMasks_DamageSprite_Near
  RTL

ExtraMasks_HitSpritePoint_Long:
  JSR ExtraMasks_HitSpritePoint_Near
  RTL

; Airborne magic projectile solid-wall probe at world ($00..$01 = X16, $02..$03 = Y16).
; Uses vanilla Sprite_GetTileAttr ($06E87B) + Ancilla_TileCollisionBehaviorClass1 ($088853):
; returns C=1 iff tile is a solid wall/door/pillar (class == $01); passes freely over
; grass, floors, pits, deep/shallow water, and ledges!
; Preserves $00..$07, X, Y, DBR (M/X=8).
FierceDeity_IsWallPoint_Near:
{
  PHX : PHY
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  ; Sprite_GetTileAttr takes $00=Y16, $02=X16, A=$EE (floor).
  LDA 7,S : STA.b $02                   ; original $00 (X16) -> $02
  LDA 5,S : STA.b $00                   ; original $02 (Y16) -> $00
  SEP #$20
  LDA.b $EE
  JSL !ExtraGetTileAttr                 ; A = raw tile type; exits SEP #$30, DBR restored
  TAX
  LDA.l !ExtraAncillaTileTbl, X
  CMP.b #$01 : BEQ .solid
    REP #$20
    PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
    SEP #$20
    PLY : PLX : CLC : RTS
.solid
  REP #$20
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  PLY : PLX : SEC : RTS
}

; Checks whether active sprite slot Y is a vaporizable enemy projectile.
; In: M/X=8, DBR=$7E, Y=sprite slot. Out: C=1 enemy projectile, C=0 normal actor. Keeps X/Y/DBR.
HelixTempest_IsEnemyProjectile_Near:
{
  LDA.w SprType, Y
  ; Dual-mode sprites: ONLY vaporize when acting as a fired projectile!
  CMP.b #$55 : BNE .not_zora_fb
    LDA.w SprGfxProps, Y : BIT.b #$40 : BNE .yes ; Sprite_SpawnFireball sets $0E60 |= $40
    CLC : RTS
.not_zora_fb
  CMP.b #$9B : BEQ .chk_proj_flag       ; Wizzrobe Beam ($0DB0 != 0)
  CMP.b #$A7 : BEQ .chk_proj_flag       ; Stalfos Thrown Bone ($0DB0 != 0)
  PHX
  LDX.b #(HelixTempest_ProjTableEnd-HelixTempest_ProjTable-1)
.loop
  CMP.l HelixTempest_ProjTable, X : BEQ .yes_pop
  DEX : BPL .loop
  PLX : CLC : RTS
.chk_proj_flag
  LDA.w $0DB0, Y : BNE .yes
  CLC : RTS
.yes_pop
  PLX
.yes
  SEC : RTS
}

; Verified pure vanilla ALTTP enemy projectile sprite IDs (usdasm/bank_06.asm):
;   $0C Octorok Stone, $1B Arrow, $50 Cannonball, $89 Mothula Beam,
;   $B9 Pink Ball/Fireball, $D1 Bunny Beam
HelixTempest_ProjTable:
  db $0C, $1B, $50, $89, $B9, $D1
HelixTempest_ProjTableEnd:

FrogTongue_MouthOffX16:
  dw $0004, $0004, $FFFC, $000C
FrogTongue_MouthOffY16:
  dw $FFFC, $000B, $0008, $0008

FrogTongue_UpdateTip_Near:
{
  LDA.l FrogTongue_Length : SEC : SBC.b #$04 : BPL + : LDA.b #$04 : +
  STA.b $04 : STZ.b $05
  LDA.l FrogTongue_Dir : AND.b #$06 : TAX
  REP #$20
  LDA.b $22 : CLC : ADC.l FrogTongue_MouthOffX16, X : CLC : ADC.w #$0004 : STA.b $00
  LDA.b $20 : CLC : ADC.l FrogTongue_MouthOffY16, X : CLC : ADC.w #$0004 : STA.b $02
  TXA
  CMP.w #$0000 : BEQ .u
  CMP.w #$0002 : BEQ .d
  CMP.w #$0004 : BEQ .l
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

FrogTongue_Tick_Near:
{
  LDA.w $02B2 : CMP.b #!MaskID_Frog : BNE .abort
  LDA.b $11 : ORA.b $6C : ORA.b $46 : BNE .abort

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
  LDA.b #$02 : STA.l FrogTongue_State
.hold_wait
  RTS

.extending
  LDA.l FrogTongue_Length : CLC : ADC.b #!FrogTongue_Step
  CMP.b #!FrogTongue_MaxLen : BCC .len_ok
    LDA.b #!FrogTongue_MaxLen
    STA.l FrogTongue_Length
    LDA.b #$03 : STA.l FrogTongue_State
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

  LDY.b #$0F
.scan
  JSR ExtraMasks_HitSpritePoint_Near : BCS +
    BRL .next
  +
  LDA.w SprType, Y

  CMP.b #$D8 : BCC .not_pickup
  CMP.b #$E6 : BCS .not_pickup
    TYA : STA.l FrogTongue_GrabSlot
    LDA.b #$02 : STA.l FrogTongue_State
    LDA.b #$0B : STA.w $012F
    BRL .pull_grabbed

.not_pickup
  CMP.b #$1E : BNE .not_switch
    JSR ExtraMasks_FlipCrystalSwitch_Near
    LDA.b #$03 : STA.l FrogTongue_State
    LDA.b #$02 : STA.l FrogTongue_Hold
    RTS

.not_switch
  LDA.w SprNbrOAM, Y : BMI .next
  LDA.w SprGfxProps, Y : BIT.b #$40 : BNE .next
  LDA.w SprTileDie, Y : BIT.b #$02 : BNE .next
    LDA.b #$0B : STA.w SprState, Y
    LDA.b #$40 : STA.w SprTimerA, Y
    LDA.b #$30 : STA.w SprStunTimer, Y
    LDA.b #$0A : STA.w SprRecoil, Y
    LDA.l FrogTongue_Dir : AND.b #$06 : TAX
    LDA.l ExtraMasks_RecoilY, X : STA.w SprYRecoil, Y
    LDA.l ExtraMasks_RecoilX, X : STA.w SprXRecoil, Y
    JSR FrogTongue_NudgeSprite_Near
    LDA.b #$28 : STA.w $012E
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

; Upgraded Fierce Deity Double Helix Crescent Beam tick (DBR=$7E, M/X=8):
;   - Advances 4 px/f along $2F with real solid-wall collision + 4-frame burst dissipation!
;   - Skips melee-reeling foes (SprRecoil != 0) so close sword slashes don't waste the beam!
;   - Overkill cleave: killing a weak foe lets the crescent cleave straight through to foes behind!
HelixBeam_Tick_Near:
{
  ; Cancel immediately on room/area change
  LDA.b $1B : BNE .chk_rm
    LDA.b $8A : BRA .cmp_key
.chk_rm
  LDA.b $A0
.cmp_key
  CMP.l HelixBeam_AreaKey : BEQ +
    BRL .abort_all
  +

  ; If active beam already detonated, tick its 4-frame burst star and return!
  LDA.l HelixBeam_Active : BNE .moving
    LDA.l HelixBeam_BurstTimer : BEQ .ret_early
      DEC A : STA.l HelixBeam_BurstTimer
.ret_early
    RTS

.moving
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

  ; 1. Solid-wall collision check (flies cleanly over water/pits/ledges/grass!)
  JSR FierceDeity_IsWallPoint_Near : BCC .scan_sprites
    LDA.b #$2A : STA.w $012F            ; SFX3.2A energy burst dissipate on wall
    BRA .burst_beam

.scan_sprites
  LDY.b #$0F
.scan
  JSR ExtraMasks_HitSpritePoint_Near : BCS +
    BRL .next
  +
  LDA.w SprType, Y : CMP.b #$1E : BNE .not_sw
    JSR ExtraMasks_FlipCrystalSwitch_Near
    BRA .burst_beam
.not_sw
  CMP.b #$D8 : BCS .next
  LDA.w SprRecoil, Y : BNE .next        ; skip foes already reeling from close sword slash!
  LDA.w SprNbrOAM, Y : BMI .next
  LDA.w SprGfxProps, Y : BIT.b #$40 : BNE .next
    LDA.l HelixBeam_Dir : STA.b $06
    LDA.b #!HelixBeam_Damage
    JSR ExtraMasks_DamageSprite_Near
    ; Overkill cleave: if foe was killed (SprHealth == 0), crescent cleaves straight through!
    LDA.w SprHealth, Y : BEQ .next
    BRA .burst_beam
.next
  DEY : BPL .scan

  LDA.l HelixBeam_Timer : DEC A : STA.l HelixBeam_Timer
  BNE .ret
.abort_all
  LDA.b #$00
  STA.l HelixBeam_Active
  STA.l HelixBeam_Timer
  STA.l HelixBeam_BurstTimer
  RTS

.burst_beam
  LDA.b #$00 : STA.l HelixBeam_Active : STA.l HelixBeam_Timer
  LDA.b #!HelixBeam_BurstFrames : STA.l HelixBeam_BurstTimer
.ret
  RTS
}

; Upgraded Fierce Deity Y Ability — Astral Helix Tempest (DBR=$7E, M/X=8):
;   Phase 1 (Timer 42..26, 16 frames):
;     - 360-deg seamless Double Helix Cyclone Ring + brief vortex armor ($037B=1)
;     - Vaporizes nearby incoming enemy projectiles w/ spark burst + SFX3.2A
;     - 36 px melee cleave (10 dmg) + flips crystal switches + climax micro-tremor
;   Phase 2 (Timer 25..1, 25 frames):
;     - 4 Cardinal 16x16 Double Helix Crescent Waves (+4 px/f, 8 dmg, overkill cleave, wall burst!)
;     - 4 Diagonal 8x8 Braided Helix Orbs (+3,+-3 px/f, 6 dmg, wall burst!)
; Sets 16-bit signed BG shake ($011A/$011B = X, $011C/$011D = Y). M=8, DBR=$7E.
; Input: A = signed X offset, $00 = signed Y offset. Clobbers A.
HelixTempest_SetShake16_Near:
{
  STA.w $011A
  BPL .xp
    LDA.b #$FF : BRA .xh
.xp
    LDA.b #$00
.xh
  STA.w $011B
  LDA.b $00 : STA.w $011C
  BPL .yp
    LDA.b #$FF : BRA .yh
.yp
    LDA.b #$00
.yh
  STA.w $011D
  RTS
}

HelixTempest_ClearShake16_Near:
{
  STZ.w $011A : STZ.w $011B : STZ.w $011C : STZ.w $011D
  RTS
}

HelixTempest_WaveBits:
  db $01, $02, $04, $08

HelixTempest_WaveRecoil:
  db $00, $02, $04, $06                 ; U, D, L, R
HelixTempest_DiagRecoil:
  db $06, $06, $04, $04                 ; UR->R, DR->R, DL->L, UL->L

HelixTempest_Tick_Near:
{
  LDA.b $1B : BNE .chk_rm
    LDA.b $8A : BRA .cmp_key
.chk_rm
  LDA.b $A0
.cmp_key
  CMP.l HelixTempest_AreaKey : BEQ + : BRL .abort : +
  LDA.b $11 : BEQ .sub_ok
  CMP.b #$16 : BEQ .sub_ok              ; allow crystal-switch peg update mid-spin!
    BRL .abort
.sub_ok

  JSL HelixTempest_BeginTick_Long|$800000
  CMP.b #!HelixTempest_SpinEnd : BCS .phase1_spin
  BRL .phase2_nova

.phase1_spin
  ; Verify still wearing Fierce Deity during Phase 1 spin
  LDA.w $02B2 : CMP.b #!MaskID_FierceDeity : BEQ + : BRL .release_spin : +
  LDA.b #$01 : TSB.b $50 : STA.w $02E4 : STA.w $037B
  LDA.b #$02 : STA.w $02E3
  ; Keep Link facing steady on SavedDir (Pose $0F animates 360 deg via $02!)
  LDA.l HelixTempest_SavedDir : STA.b $2F
  ; Keep nova origin locked on Link center throughout the spin!
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : STA.l HelixTempest_XLo
  LDA.b $20 : CLC : ADC.w #$0008 : STA.l HelixTempest_YLo
  SEP #$20

  ; Mid-spin audio flourish on Timer == 36
  LDA.l HelixTempest_Timer : CMP.b #36 : BNE .no_mid_sfx
    LDA.b #$23 : STA.w $012F            ; SFX3.23 second spin-whoosh
.no_mid_sfx

  ; 16-bit sign-extended ±1 px climax tremor on Timer 28..27 (zero 255 px jump!)
  LDA.l HelixTempest_Timer : CMP.b #(!HelixTempest_SpinEnd+3) : BCS .no_shake
    CMP.b #!HelixTempest_SpinEnd : BEQ .no_shake
    STZ.b $00
    AND.b #$01 : BEQ .shake_neg
      LDA.b #$01 : BRA .store_shake
.shake_neg
      LDA.b #$FF
.store_shake
    JSR HelixTempest_SetShake16_Near
.no_shake

  ; Cyclone AoE: vaporize enemy projectiles + 36 px melee cleave + flip crystal switches!
  JSR HelixTempest_CycloneAoE_Near

  ; On exact last spin frame (Timer == SpinEnd), unlock stance + release 8-Way Starburst Nova!
  LDA.l HelixTempest_Timer : CMP.b #!HelixTempest_SpinEnd : BEQ .release_spin
  BRL .tick_timer

.release_spin
  LDA.l HelixTempest_SavedDir : STA.b $2F
  STZ.w $02E4
  STZ.w $037B
  LDA.b #$01 : TRB.b $50
  LDA.b #$01 : STA.b $00
  LDA.b #$02 : JSR HelixTempest_SetShake16_Near ; climax release beat 1 (+2,+1 px)
  LDA.b #$37 : STA.w $012E              ; SFX2.37 8-way astral starburst release!
  LDA.b #$26 : STA.w $012F              ; SFX3.26 shockwave release impact!
  BRL .tick_timer

.phase2_nova
  ; Climax shockwave tremor decay across Timer 25, 24, clearing cleanly at 23
  CMP.b #25 : BNE .chk_s24
    LDA.b #$FF : STA.b $00
    LDA.b #$FE : JSR HelixTempest_SetShake16_Near
    BRA .nova_waves
.chk_s24
  CMP.b #24 : BNE .chk_s23
    STZ.b $00
    LDA.b #$02 : JSR HelixTempest_SetShake16_Near
    BRA .nova_waves
.chk_s23
  CMP.b #23 : BNE .nova_waves
    JSR HelixTempest_ClearShake16_Near
.nova_waves
  ; --- 2A. Advance 4 Cardinal 16x16 Crescent Waves (+4 px/f up to 116 px) ---
  LDA.l HelixTempest_Dist : CLC : ADC.b #$04
  CMP.b #(!HelixTempest_MaxDist+1) : BCC .dist_ok
    LDA.b #$00 : STA.l HelixTempest_WaveMask
    BRA .phase2_diag
.dist_ok
  STA.w HelixTempest_Dist&$FFFF
  LDA.l HelixTempest_WaveMask : BEQ .phase2_diag

  LDX.b #$00
.wave_loop
  STX.b $0C
  LDA.l HelixTempest_WaveBits, X : STA.b $0D
  LDA.l HelixTempest_WaveMask : BIT.b $0D : BEQ .wave_next
    JSR HelixTempest_CalcWavePos_Near   ; ($00=X16, $02=Y16)
    ; Solid-wall check -> impact burst & consume wave!
    JSR FierceDeity_IsWallPoint_Near : BCC .w_scan
      JSR HelixTempest_TriggerBurst_Near
      BRA .w_consume
.w_scan
    LDY.b #$0F
.w_spr
    JSR ExtraMasks_HitSpritePoint_Near : BCS +
      BRL .w_spr_next
    +
    LDA.w SprType, Y : CMP.b #$1E : BNE .w_not_sw
      JSL HelixTempest_HitCrystal_Long|$800000
      BRA .w_consume
.w_not_sw
    CMP.b #$D8 : BCS .w_spr_next
    LDA.w SprRecoil, Y : BNE .w_spr_next
    LDA.w SprNbrOAM, Y : BMI .w_spr_next
    LDA.w SprGfxProps, Y : BIT.b #$40 : BNE .w_spr_next
      LDX.b $0C
      LDA.l HelixTempest_WaveRecoil, X : STA.b $06
      LDA.b #!HelixTempest_WaveDmg
      JSR ExtraMasks_DamageSprite_Near
      ; Overkill cleave: if foe was killed (SprHealth == 0), crescent cleaves through!
      LDA.w SprHealth, Y : BEQ .w_spr_next
      JSR HelixTempest_TriggerBurst_Near
.w_consume
      LDA.l HelixTempest_WaveMask : EOR.b $0D : STA.l HelixTempest_WaveMask
      BRA .wave_next
.w_spr_next
    DEY : BPL .w_spr
.wave_next
  LDX.b $0C : INX : CPX.b #$04 : BCC .wave_loop

.phase2_diag
  ; --- 2B. Advance 4 Diagonal Braided Helix Orbs (+3,+-3 px/f up to 84 px) ---
  LDA.l HelixTempest_DiagDist : CLC : ADC.b #$03
  CMP.b #(!HelixTempest_MaxDiag+1) : BCC .ddist_ok
    LDA.b #$00 : STA.l HelixTempest_DiagMask
    BRA .tick_timer
.ddist_ok
  STA.l HelixTempest_DiagDist
  LDA.l HelixTempest_DiagMask : BEQ .tick_timer

  LDX.b #$00
.diag_loop
  STX.b $0C
  LDA.l HelixTempest_WaveBits, X : STA.b $0D
  LDA.l HelixTempest_DiagMask : BIT.b $0D : BEQ .diag_next
    JSR HelixTempest_CalcDiagPos_Near   ; ($00=X16, $02=Y16)
    JSR FierceDeity_IsWallPoint_Near : BCC .d_scan
      BRA .d_consume
.d_scan
    LDY.b #$0F
.d_spr
    JSR ExtraMasks_HitSpritePoint_Near : BCS +
      BRL .d_spr_next
    +
    LDA.w SprType, Y : CMP.b #$1E : BNE .d_not_sw
      JSL HelixTempest_HitCrystal_Long|$800000
      BRA .d_consume
.d_not_sw
    CMP.b #$D8 : BCS .d_spr_next
    LDA.w SprRecoil, Y : BNE .d_spr_next
    LDA.w SprNbrOAM, Y : BMI .d_spr_next
    LDA.w SprGfxProps, Y : BIT.b #$40 : BNE .d_spr_next
      LDX.b $0C
      LDA.l HelixTempest_DiagRecoil, X : STA.b $06
      LDA.b #!HelixTempest_DiagDmg
      JSR ExtraMasks_DamageSprite_Near
.d_consume
      LDA.l HelixTempest_DiagMask : EOR.b $0D : STA.l HelixTempest_DiagMask
      BRA .diag_next
.d_spr_next
    DEY : BPL .d_spr
.diag_next
  LDX.b $0C : INX : CPX.b #$04 : BCC .diag_loop

.tick_timer
  LDA.l HelixTempest_Timer : DEC A : STA.l HelixTempest_Timer
  BNE .ret
.abort
  JSR HelixTempest_ClearShake16_Near
  LDA.l HelixTempest_Timer : CMP.b #!HelixTempest_SpinEnd : BCC .clr_only
    LDA.l HelixTempest_SavedDir : STA.b $2F
    STZ.w $02E4
    STZ.w $037B
    LDA.b #$01 : TRB.b $50
.clr_only
  LDA.b #$00
  STA.l HelixTempest_Timer
  STA.l HelixTempest_WaveMask
  STA.l HelixTempest_DiagMask
  STA.l HelixTempest_Dist
  STA.l HelixTempest_DiagDist
.ret
  RTS
}

; Records a 5-frame burst flash at ($00=X16, $02=Y16). Keeps X/Y/$0C/$0D.
HelixTempest_TriggerBurst_Near:
{
  REP #$20
  LDA.b $00 : STA.l HelixTempest_BurstXLo
  LDA.b $02 : STA.l HelixTempest_BurstYLo
  SEP #$20
  LDA.b #$05 : STA.l HelixTempest_BurstTimer
  RTS
}

; Cardinal wave world pos ($00=X16, $02=Y16) for dir X (0=U, 1=D, 2=L, 3=R). Preserves $0C/$0D.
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

; Diagonal orb world pos ($00=X16, $02=Y16) for dir X (0=UR, 1=DR, 2=DL, 3=UL). Preserves $0C/$0D.
HelixTempest_CalcDiagPos_Near:
{
  LDA.l HelixTempest_DiagDist : STA.b $08 : STZ.b $09
  REP #$20
  LDA.l HelixTempest_XLo : STA.b $00
  LDA.l HelixTempest_YLo : STA.b $02
  TXA : AND.w #$0003
  BEQ .ur
  CMP.w #$0001 : BEQ .dr
  CMP.w #$0002 : BEQ .dl
    ; UL: (-d, -d)
    LDA.b $00 : SEC : SBC.b $08 : STA.b $00
    LDA.b $02 : SEC : SBC.b $08 : STA.b $02
    SEP #$20 : RTS
.ur
    LDA.b $00 : CLC : ADC.b $08 : STA.b $00
    LDA.b $02 : SEC : SBC.b $08 : STA.b $02
    SEP #$20 : RTS
.dr
    LDA.b $00 : CLC : ADC.b $08 : STA.b $00
    LDA.b $02 : CLC : ADC.b $08 : STA.b $02
    SEP #$20 : RTS
.dl
    LDA.b $00 : SEC : SBC.b $08 : STA.b $00
    LDA.b $02 : CLC : ADC.b $08 : STA.b $02
    SEP #$20 : RTS
}

; 360-deg Astral Cyclone AoE (radius 36 px):
;   1) Vaporizes nearby enemy projectiles (Octorok stones, arrows, fireballs, Wizzrobe/Mothula beams!)
;   2) Flips crystal switches ($1E)
;   3) Deals 10 dmg melee cleave to surrounding foes
HelixTempest_CycloneAoE_Near:
{
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : STA.b $00
  LDA.b $20 : CLC : ADC.w #$0008 : STA.b $02
  SEP #$20
  LDY.b #$0F
.loop
  LDA.w SprState, Y : CMP.b #$09 : BEQ + : BRL .next : +
  LDA.w SprPause, Y : ORA.w SprDeath, Y : BEQ + : BRL .next : +
  LDA.w SprFloor, Y : CMP.b $EE : BEQ + : BRL .next : +

  LDA.w SprX, Y : STA.b $04 : LDA.w SprXH, Y : STA.b $05
  REP #$20
  LDA.b $04 : CLC : ADC.w #$0008 : SEC : SBC.b $00
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #36 : BCC + : BRL .next_sep : +
  SEP #$20
  LDA.w SprY, Y : STA.b $04 : LDA.w SprYH, Y : STA.b $05
  REP #$20
  LDA.b $04 : CLC : ADC.w #$0008 : SEC : SBC.b $02
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #36 : BCC + : BRL .next_sep : +
  SEP #$20

  ; 1. Enemy projectile vaporize! (Runs even on impervious projectiles like fireballs!)
  JSR HelixTempest_IsEnemyProjectile_Near : BCC .not_proj
    LDA.b #$00 : STA.w SprState, Y      ; vaporize projectile cleanly!
    LDA.l HelixTempest_Vaporized : INC A : STA.l HelixTempest_Vaporized
    LDA.w SprX, Y : STA.l HelixTempest_BurstXLo
    LDA.w SprXH, Y : STA.l HelixTempest_BurstXHi
    LDA.w SprY, Y : STA.l HelixTempest_BurstYLo
    LDA.w SprYH, Y : STA.l HelixTempest_BurstYHi
    LDA.b #$05 : STA.l HelixTempest_BurstTimer
    LDA.b #$2A : STA.w $012F            ; SFX3.2A astral deflect chime
    BRL .next

.not_proj
  LDA.w SprRecoil, Y : BEQ + : BRL .next : +
  LDA.w SprType, Y : CMP.b #$8A : BNE +      ; row 585: spare the room-placed spike block
    LDA.w $0E90, Y : BNE + : BRL .next
  +
  LDA.w SprType, Y : CMP.b #$1E : BNE .not_sw
    JSL HelixTempest_HitCrystal_Long|$800000
    BRA .next
.not_sw
  CMP.b #$D8 : BCS .next
  LDA.w SprNbrOAM, Y : BMI .next
  LDA.w SprGfxProps, Y : BIT.b #$40 : BNE .next
    ; Radial outward knockback direction (0=U, 2=D, 4=L, 6=R) along dominant axis from Link center
    REP #$20
    LDA.w SprX, Y : AND.w #$00FF : STA.b $04
    LDA.w SprXH, Y : XBA : AND.w #$FF00 : ORA.b $04
    CLC : ADC.w #$0008 : SEC : SBC.b $00
    STA.b $08
    BPL + : EOR.w #$FFFF : INC A : +
    STA.b $0A
    LDA.w SprY, Y : AND.w #$00FF : STA.b $04
    LDA.w SprYH, Y : XBA : AND.w #$FF00 : ORA.b $04
    CLC : ADC.w #$0008 : SEC : SBC.b $02
    STA.b $0C
    BPL + : EOR.w #$FFFF : INC A : +
    CMP.b $0A : BCC .knock_horiz
      LDX.b #$02
      LDA.b $0C : BPL + : LDX.b #$00 : +
      BRA .knock_set
.knock_horiz
    LDX.b #$06
    LDA.b $08 : BPL + : LDX.b #$04 : +
.knock_set
    SEP #$20
    STX.b $06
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
; 5. POST-ANCILLA OAM RENDERING (Frog Tongue, Crescent Beam, Astral Tempest)
; ------------------------------------------------------------------------------

ExtraMasks_RenderOam:
{
  LDA.l FrogTongue_State
  ORA.l HelixBeam_Active : ORA.l HelixBeam_BurstTimer
  ORA.l HelixTempest_Timer : ORA.l HelixTempest_BurstTimer
  ORA.l Ring_ActiveFlashTimer : ORA.l Ring_BlastBurstTimer : BNE .active
    RTL
.active
  PHP : REP #$30 : PHA : PHX : PHY : PHB
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  SEP #$30
  LDA.b #$7E : PHA : PLB

  LDA.l FrogTongue_State   : BEQ + : JSR FrogTongue_DrawOam_Near  : +
  LDA.l HelixBeam_Active : ORA.l HelixBeam_BurstTimer : BEQ + : JSR HelixBeam_DrawOam_Near : +
  LDA.l HelixTempest_Timer : ORA.l HelixTempest_BurstTimer : BEQ + : JSR HelixTempest_DrawOam_Near : +
  LDA.l Ring_ActiveFlashTimer : BEQ + : JSR Ring_DrawFlashOam_Near : +
  LDA.l Ring_BlastBurstTimer  : BEQ + : JSR Ring_DrawBlastBurstOam_Near : +

  REP #$30
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  PLB : PLY : PLX : PLA : PLP
  RTL
}

; Resolve Link's finalized BG priority ($65 & $30), falling back to $EE table when $65==0.
; Entry/Exit: M8/X8, DBR=$7E. Preserves X, Y. Returns priority bits ($10/$20/$30) in A.
ExtraMasks_GetLinkPrio_Near:
{
  LDA.b $65 : AND.b #$30 : BNE .done
    PHX
    LDA.b $EE : AND.b #$03 : TAX
    LDA.l ExtraMasks_OamPrioTbl, X
    PLX
.done
  RTS
}

; Bounded Region C ($0000..$0030) fixed-size allocator: uses !ExtraOamAllocC while headroom exists,
; else scans Region C for contiguous hidden ($F0) slots, else returns C=0 (skip).
; Entry: M8/X8, DBR=$7E, A = req_bytes ($04..$30).
; Exit:  M8/X8, C=1 ($90/$92 set) or C=0 (skip). Preserves $00..$0D, X.
ExtraMasks_AllocFrontOam_Near:
{
  PHX : PHY
  PHA
  REP #$20
  AND.w #$00FF : CLC : ADC.w $0FE4
  CMP.w #$0031
  SEP #$20
  BCS .scan_c
    PLA : JSL !ExtraOamAllocC
    PLY : PLX : SEC : RTS
.scan_c
  PLA : STA.b $0E
  STZ.b $0F
  REP #$10
  LDX.w #$0000
.loop
  CPX.w #$0030 : BCS .fail
  LDA.w $0801, X : CMP.b #$F0 : BNE .reset
    LDA.b $0F : CLC : ADC.b #$04 : STA.b $0F
    CMP.b $0E : BCS .found
    INX #4 : BRA .loop
.reset
  STZ.b $0F
  INX #4 : BRA .loop
.found
  REP #$20
  LDA.b $0E : AND.w #$00FF : SEC : SBC.w #$0004 : STA.b $0E
  TXA : SEC : SBC.b $0E
  TAX
  CLC : ADC.w #$0800 : STA.b $90
  TXA : LSR #2 : CLC : ADC.w #$0A20 : STA.b $92
  ; I1: advance the region offset past the claimed run (C: X<$30 -> $0FE4, else B -> $0FE2)
  TXA : CLC : ADC.b $0E : ADC.w #$0004
  CPX.w #$0030 : BCS .found_adv_b
    CMP.w $0FE4 : BCC .found_adv_done : STA.w $0FE4 : BRA .found_adv_done
.found_adv_b
  CMP.w $0FE2 : BCC .found_adv_done : STA.w $0FE2
.found_adv_done
  SEP #$30
  PLY : PLX : SEC : RTS
.fail
  SEP #$10
  PLY : PLX : CLC : RTS
}

; Clamped Region C allocator: allocates min(A_slots, ($0030 - $0FE4) >> 2) via !ExtraOamAllocC.
; Entry: M8/X8, DBR=$7E, A = desired slots (1..12).
; Exit:  M8/X8, A = actual slots (0..desired), C=1 if >0 else C=0. Preserves $00..$0D.
ExtraMasks_AllocC_Clamped_Near:
{
  PHA
  REP #$20
  LDA.w #$0030 : SEC : SBC.w $0FE4
  BMI .zero16
  BEQ .zero16
  LSR #2
  SEP #$20
  CMP 1, S : BCC .use_avail
    PLA : BRA .do_alloc
.use_avail
  TAX : PLA : TXA
.do_alloc
  PHA
  ASL #2
  JSL !ExtraOamAllocC
  PLA
  SEC : RTS
.zero16
  SEP #$20
  PLA
  LDA.b #$00
  CLC : RTS
}

; Clamped behind-Link allocator (Frog Tongue Up): uses Region B ($0DBA84) up to remaining
; headroom ($0200 - $0FE2), or when Region B is full scans slots #116..#127 ($01D0..$0200)
; for a contiguous hidden ($F0) run (protecting D8 carrier & $0AA0/$0AA1), else C=0.
; Entry: M8/X8, DBR=$7E, A = desired slots (1..7).
; Exit:  M8/X8, A = actual slots (0..desired), C=1 if >0 else C=0. Preserves $00..$0D.
ExtraMasks_AllocBehindOam_Clamped_Near:
{
  PHA
  REP #$20
  LDA.w #$0200 : SEC : SBC.w $0FE2
  BMI .scan_behind16
  BEQ .scan_behind16
  LSR #2
  SEP #$20
  CMP 1, S : BCC .use_avail_b
    PLA : BRA .do_alloc_b
.use_avail_b
  TAX : PLA : TXA
.do_alloc_b
  PHA
  ASL #2
  JSL !ExtraOamAllocB
  PLA
  SEC : RTS

.scan_behind16
  SEP #$20
  PLA : STA.b $0E               ; $0E = desired slots
  STZ.b $0F                     ; $0F = run slots
  REP #$10
  LDX.w #$01D0                  ; vanilla Region B = $01D0-$01FF
.sb_find
  CPX.w #$0200 : BCS .sb_fail
  LDA.w $0801, X : CMP.b #$F0 : BEQ .sb_got_start
  INX #4 : BRA .sb_find
.sb_got_start
  TXY
.sb_count
  INC.b $0F
  LDA.b $0F : CMP.b $0E : BCS .sb_done
  INX #4
  CPX.w #$0200 : BCS .sb_done
  LDA.w $0801, X : CMP.b #$F0 : BEQ .sb_count
.sb_done
  REP #$20
  TYA : CLC : ADC.w #$0800 : STA.b $90
  TYA : LSR #2 : CLC : ADC.w #$0A20 : STA.b $92
  ; I1: advance $0FE2 past the claimed run (start Y + run_slots*4)
  LDA.b $0F : AND.w #$00FF : ASL #2
  PHY : CLC : ADC 1, S : PLY      ; keeps $00..$0D intact
  CMP.w $0FE2 : BCC .sb_adv_done : STA.w $0FE2
.sb_adv_done
  SEP #$30
  LDA.b $0F
  SEC : RTS
.sb_fail
  SEP #$10
  LDA.b #$00
  CLC : RTS
}

Ring_SparkleAOffX: db $04, $06, $04, $00
Ring_SparkleAOffY: db $F4, $F8, $00, $F2
Ring_SparkleBOffX: db $F4, $F2, $F4, $F8
Ring_SparkleBOffY: db $00, $FE, $F4, $02

; Emits 2 orbiting resident spr07 sparkles ($C7/$D7) around Link during Ring_ActiveFlashTimer.
Ring_DrawFlashOam_Near:
{
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : STA.b $00
  LDA.b $20 : CLC : ADC.w #$0008 : STA.b $02
  SEP #$20
  JSR ExtraMasks_WorldToScreen_Near : BCS + : RTS : +
  LDA.b $00 : STA.b $08
  LDA.b $01 : STA.b $09

  JSR ExtraMasks_GetLinkPrio_Near : STA.b $05
  LDA.l Ring_ActiveFlashStyle : AND.b #$0E : ORA.b $05 : STA.b $03

  LDA.b #$C7 : STA.b $02
  LDA.l Ring_ActiveFlashTimer : AND.b #$02 : BEQ +
    LDA.b #$D7 : STA.b $02
  +
  LDA.b #$00 : STA.b $07                ; 8x8

  LDA.b #$08 : JSR ExtraMasks_AllocFrontOam_Near : BCS + : RTS : + ; 2 OAM sprites
  LDX.b #$00 : LDY.b #$00
  LDA.l Ring_ActiveFlashTimer : LSR A : AND.b #$03 : STA.b $0C

  PHX
  LDX.b $0C
  LDA.l Ring_SparkleAOffX, X : STA.b $0E
  LDA.l Ring_SparkleAOffY, X : STA.b $0F
  PLX
  JSR ExtraMasks_EmitRelOam_Near

  LDA.b $02 : EOR.b #$10 : STA.b $02    ; alternate $C7 <-> $D7 on opposite star!
  LDA.b $03 : ORA.b #$40 : STA.b $03    ; H-flip second sparkle
  PHX
  LDX.b $0C
  LDA.l Ring_SparkleBOffX, X : STA.b $0E
  LDA.l Ring_SparkleBOffY, X : STA.b $0F
  PLX
  JSR ExtraMasks_EmitRelOam_Near
  RTS
}

; Emits 4 expanding resident spr07 fire-ember sparkles ($CF/$C7, SP-1 Gold/Orange) on Blast detonation.
Ring_DrawBlastBurstOam_Near:
{
  REP #$20
  LDA.l Ring_BlastBurstXLo : CLC : ADC.w #$0004 : STA.b $00
  LDA.l Ring_BlastBurstYLo : CLC : ADC.w #$0004 : STA.b $02
  SEP #$20
  JSR ExtraMasks_WorldToScreen_Near : BCS + : RTS : +
  LDA.b $00 : STA.b $08
  LDA.b $01 : STA.b $09

  JSR ExtraMasks_GetLinkPrio_Near : ORA.b #$02 : STA.b $03 ; SP-1 Gold/Orange

  LDA.b #12 : SEC : SBC.l Ring_BlastBurstTimer : ASL A : CLC : ADC.b #$04 : STA.b $0A
  SEC : SBC.b #$04 : STA.b $0B          ; +dist - 4 (0..22)
  LDA.b #$FC : SEC : SBC.b $0A : STA.b $0C ; -dist - 4 (-8..-30)

  LDA.b #$00 : STA.b $07                ; 8x8

  LDA.b #$10 : JSR ExtraMasks_AllocFrontOam_Near : BCS + : RTS : + ; 4 OAM sprites
  LDX.b #$00 : LDY.b #$00
  LDA.b #$00 : STA.b $0D

.ember_loop
  LDA.b $0C : STA.b $0E
  LDA.b $0D : BIT.b #$01 : BEQ + : LDA.b $0B : STA.b $0E : +
  LDA.b $0C : STA.b $0F
  LDA.b $0D : BIT.b #$02 : BEQ + : LDA.b $0B : STA.b $0F : +

  LDA.b $0D : EOR.l Ring_BlastBurstTimer : AND.b #$01 : BEQ .spark_tile
    LDA.b #$CF : BRA .set_tile
.spark_tile
    LDA.b #$C7
.set_tile
  STA.b $02
  JSR ExtraMasks_EmitRelOam_Near
  INC.b $0D : LDA.b $0D : CMP.b #$04 : BCC .ember_loop
  RTS
}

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

FrogTongue_StepX:     db $00, $00, $F8, $08
FrogTongue_StepY:     db $F8, $08, $00, $00
FrogTongue_ShaftTile: db $1A, $1A, $0A, $0A
FrogTongue_TipTile:   db $19, $19, $09, $09
FrogTongue_ShaftAttr: db $22, $32, $32, $32
FrogTongue_TipAttr:   db $A2, $32, $72, $32

FrogTongue_DrawOam_Near:
{
  LDA.l FrogTongue_Length : LSR #3
  BNE + : RTS : +
  CMP.b #$08 : BCC + : LDA.b #$07 : +
  STA.b $0A

  LDA.l FrogTongue_Dir : AND.b #$06 : TAX
  REP #$20
  LDA.b $22 : CLC : ADC.l FrogTongue_MouthOffX16, X : STA.b $00
  LDA.b $20 : CLC : ADC.l FrogTongue_MouthOffY16, X : STA.b $02
  SEP #$20
  JSR ExtraMasks_WorldToScreen_Near : BCS +
    RTS
  +
  LDA.b $00 : STA.b $08
  LDA.b $01 : STA.b $09

  LDA.l FrogTongue_Dir : LSR A : AND.b #$03 : STA.b $0B
  LDA.b $0A
  LDX.b $0B : BEQ .alloc_behind
    JSR ExtraMasks_AllocC_Clamped_Near
    BRA .alloc_done
.alloc_behind
    JSR ExtraMasks_AllocBehindOam_Clamped_Near
.alloc_done
  BCS + : RTS : +
  STA.b $0A

.prep_loop
  LDX.b $0B
  LDA.l FrogTongue_StepX, X     : STA.b $04
  LDA.l FrogTongue_StepY, X     : STA.b $05
  LDA.l FrogTongue_ShaftTile, X : STA.b $06
  LDA.l FrogTongue_ShaftAttr, X : STA.b $07
  LDA.l FrogTongue_TipTile, X   : STA.b $0C
  LDA.l FrogTongue_TipAttr, X   : STA.b $0D

  STZ.b $00                     ; $00 = 0 (visible), 1 (clipped: hide all remaining segments)
  LDX.b #$00
  LDY.b #$00
.seg_loop
  TXA : INC A : CMP.b $0A : BEQ .is_tip
    LDA.b $06 : STA.b $0E
    LDA.b $07 : STA.b $0F
    BRA .emit_seg
.is_tip
    LDA.b $0C : STA.b $0E
    LDA.b $0D : STA.b $0F
.emit_seg
  LDA.b $00 : BNE .emit_hidden
  LDA.b $09 : CMP.b #$E0 : BCS .mark_hidden
    LDA.b $08 : STA.b ($90), Y : INY
    LDA.b $09 : STA.b ($90), Y : INY
    LDA.b $0E : STA.b ($90), Y : INY
    LDA.b $0F : STA.b ($90), Y : INY
    PHY : TXY : LDA.b #$00 : STA.b ($92), Y : PLY
    BRA .adv_xy
.mark_hidden
  LDA.b #$01 : STA.b $00
.emit_hidden
  LDA.b #$00 : STA.b ($90), Y : INY
  LDA.b #$F0 : STA.b ($90), Y : INY
  LDA.b $0E  : STA.b ($90), Y : INY
  LDA.b $0F  : STA.b ($90), Y : INY
  PHY : TXY : LDA.b #$01 : STA.b ($92), Y : PLY
  BRA .adv_next

.adv_xy
  LDA.b $04 : BEQ .adv_y
  BMI .adv_left
    LDA.b $08 : CLC : ADC.b $04 : STA.b $08
    BCC .adv_y
    LDA.b #$01 : STA.b $00 : BRA .adv_next
.adv_left
    LDA.b $08 : CLC : ADC.b $04 : STA.b $08
    BCS .adv_y
    LDA.b #$01 : STA.b $00 : BRA .adv_next
.adv_y
  LDA.b $05 : BEQ .adv_next
  BMI .adv_up
    LDA.b $09 : CLC : ADC.b $05 : STA.b $09
    BCC .adv_next
    LDA.b #$01 : STA.b $00 : BRA .adv_next
.adv_up
    LDA.b $09 : CLC : ADC.b $05 : STA.b $09
    BCS .adv_next
    LDA.b #$01 : STA.b $00
.adv_next
  INX : CPX.b $0A : BCS .seg_done
    BRL .seg_loop
.seg_done
  RTS
}

; Helper: emits 1 OAM sprite at (anchor $08 + s8($0E), anchor $09 + s8($0F)) with zero edge wrap.
; In: M/X=8, DBR=$7E, $08=cx(0..$F7), $09=cy(0..$DF), $0E=dx(s8), $0F=dy(s8),
;     $02=tile, $03=attr, $07=size($00=8x8, $02=16x16), X=oam_slot, Y=oam_byte_off.
; Out: X += 1, Y += 4, preserves $04..$06 & $08..$0D.
ExtraMasks_EmitRelOam_Near:
{
  LDA.b $0F : BPL .dy_pos
    LDA.b $09 : CLC : ADC.b $0F : BCC .offscreen
    BRA .chk_y
.dy_pos
  LDA.b $09 : CLC : ADC.b $0F : BCS .offscreen
.chk_y
  CMP.b #$E0 : BCS .offscreen
  STA.b $01

  LDA.b $0E : BPL .dx_pos
    LDA.b $08 : CLC : ADC.b $0E : BCS .x_nonneg
    CMP.b #$F0 : BCC .offscreen
    STA.b $00
    LDA.b $07 : ORA.b #$01 : BRA .emit
.dx_pos
  LDA.b $08 : CLC : ADC.b $0E : BCS .offscreen
.x_nonneg
  STA.b $00
  LDA.b $07
.emit
  PHA
  LDA.b $00 : STA.b ($90), Y : INY
  LDA.b $01 : STA.b ($90), Y : INY
  LDA.b $02 : STA.b ($90), Y : INY
  LDA.b $03 : STA.b ($90), Y : INY
  PLA
  PHY : TXY : STA.b ($92), Y : PLY
  INX
  RTS
.offscreen
ExtraMasks_EmitOffscreenOam_Near:
  LDA.b #$00 : STA.b ($90), Y : INY
  LDA.b #$F0 : STA.b ($90), Y : INY
  LDA.b $02 : STA.b ($90), Y : INY
  LDA.b $03 : STA.b ($90), Y : INY
  PHY : TXY : LDA.b #$01 : STA.b ($92), Y : PLY
  INX
  RTS
}

; Custom 4BPP Double Helix Crescent Beam OAM (Region C, SP-5 attr $3A/$7A/$BA/$FA):
;   - Impact Burst phase: 1 x 8x8 tile $1A (sparkling star)
;   - Horizontal active (L/R): 1 x 16x16 tile $07 (CrescentR) + 2 x 8x8 twirling orbs ($0A/$19)
;   - Vertical active (U/D):   2 x 8x8 mirrored tile $09 (16x8 Crescent) + 2 x 8x8 twirling orbs
HelixBeam_WaveOff:
  db $FD, $00, $03, $00                 ; -3, 0, +3, 0 px perpendicular helix weave

HelixBeam_DrawOam_Near:
{
  LDA.l HelixBeam_Active : BNE .draw_active

  ; --- Impact Burst Star (4 frames at detonation point) ---
  REP #$20
  LDA.l HelixBeam_XLo : SEC : SBC.w #$0004 : STA.b $00
  LDA.l HelixBeam_YLo : SEC : SBC.w #$0004 : STA.b $02
  SEP #$20
  JSR ExtraMasks_WorldToScreen_Near : BCS + : RTS : +
  LDA.b #$04 : JSR ExtraMasks_AllocFrontOam_Near : BCS + : RTS : +
  LDY.b #$00
  LDA.b $00 : STA.b ($90), Y : INY
  LDA.b $01 : STA.b ($90), Y : INY
  LDA.b #$1A : STA.b ($90), Y : INY     ; HELIX_BURST_8X8
  LDA.l HelixBeam_BurstTimer : AND.b #$01 : BEQ .b_norm
    LDA.b #$FA : BRA .b_attr            ; H+V flip shimmer
.b_norm
    LDA.b #$3A
.b_attr
  STA.b ($90), Y
  LDY.b #$00 : LDA.b #$00 : STA.b ($92), Y
  RTS

.draw_active
  ; Compute center screen position ($08=cx, $09=cy)
  REP #$20
  LDA.l HelixBeam_XLo : STA.b $00
  LDA.l HelixBeam_YLo : STA.b $02
  SEP #$20
  JSR ExtraMasks_WorldToScreen_Near : BCS + : RTS : +
  LDA.b $00 : STA.b $08
  LDA.b $01 : STA.b $09

  ; Oscillation offset $04 = wave(phase), $05 = -wave(phase), $06 = twirling orb tile ($0A/$19)
  LDA.l HelixBeam_SpinPhase : LSR A : AND.b #$03 : TAX
  LDA.l HelixBeam_WaveOff, X : STA.b $04
  EOR.b #$FF : INC A : STA.b $05
  LDA.l HelixBeam_SpinPhase : AND.b #$02 : BEQ .orb_f0
    LDA.b #$19 : BRA .orb_set
.orb_f0
    LDA.b #$0A
.orb_set
  STA.b $06

  LDA.l HelixBeam_Dir : AND.b #$04 : BNE .draw_horiz
  BRL .draw_vert

.draw_horiz
  ; 3 OAM sprites (12 B): 1x 16x16 CrescentR ($07) + 2x 8x8 trailing braided orbs
  LDA.b #$0C : JSR ExtraMasks_AllocFrontOam_Near : BCS + : RTS : +
  LDX.b #$00 : LDY.b #$00

  LDA.l HelixBeam_Dir : CMP.b #$04 : BEQ .h_left
    LDA.b #$3A : STA.b $03              ; Right: prio 3, SP-5
    LDA.b #$F4 : STA.b $0A              ; trail1 dx = -12
    LDA.b #$EC : STA.b $0B              ; trail2 dx = -20
    BRA .h_emit
.h_left
    LDA.b #$7A : STA.b $03              ; Left: prio 3, H-flip, SP-5
    LDA.b #$04 : STA.b $0A              ; trail1 dx = +4
    LDA.b #$0C : STA.b $0B              ; trail2 dx = +12
.h_emit
  ; Slot 0: 16x16 Crescent Wave centered at (cx-8, cy-8)
  LDA.b #$F8 : STA.b $0E : STA.b $0F
  LDA.b #$07 : STA.b $02
  LDA.b #$02 : STA.b $07                ; 16x16
  JSR ExtraMasks_EmitRelOam_Near

  ; Slot 1: trailing orb A (unfurls after SpinPhase >= 2 so it never covers Link's sword/face!)
  LDA.b $06 : STA.b $02
  LDA.b #$3A : STA.b $03
  LDA.b #$00 : STA.b $07                ; 8x8
  LDA.l HelixBeam_SpinPhase : CMP.b #$02 : BCS .h_orb_a
    JSR ExtraMasks_EmitOffscreenOam_Near
    BRA .h_slot2
.h_orb_a
  LDA.b $0A : STA.b $0E
  LDA.b #$FC : CLC : ADC.b $04 : STA.b $0F
  JSR ExtraMasks_EmitRelOam_Near

.h_slot2
  ; Slot 2: trailing orb B (unfurls after SpinPhase >= 4 so it never covers Link's face!)
  LDA.b $06 : EOR.b #$13 : STA.b $02    ; flips $0A <-> $19!
  LDA.b #$7A : STA.b $03
  LDA.l HelixBeam_SpinPhase : CMP.b #$04 : BCS .h_orb_b
    JSR ExtraMasks_EmitOffscreenOam_Near
    RTS
.h_orb_b
  LDA.b $0B : STA.b $0E
  LDA.b #$FC : CLC : ADC.b $05 : STA.b $0F
  JSR ExtraMasks_EmitRelOam_Near
  RTS

.draw_vert
  ; 4 OAM sprites (16 B): 2x 8x8 mirrored CrescentD ($09) + 2x 8x8 trailing braided orbs
  LDA.b #$10 : JSR ExtraMasks_AllocFrontOam_Near : BCS + : RTS : +
  LDA.l HelixBeam_Dir : BEQ .v_up
    ; Down: attr L=$3A, R=$7A; trail above (-12, -20)
    LDA.b #$3A : STA.b $0C
    LDA.b #$7A : STA.b $0D
    LDA.b #$F4 : STA.b $0A
    LDA.b #$EC : STA.b $0B
    BRA .v_emit
.v_up
    ; Up: V-flipped attr L=$BA, R=$FA; trail below (+4, +12)
    LDA.b #$BA : STA.b $0C
    LDA.b #$FA : STA.b $0D
    LDA.b #$04 : STA.b $0A
    LDA.b #$0C : STA.b $0B
.v_emit
  LDX.b #$00 : LDY.b #$00
  LDA.b #$00 : STA.b $07                ; all 4 slots are 8x8

  ; Slot 0: Left 8x8 half of 16x8 Vertical Crescent
  LDA.b #$F8 : STA.b $0E
  LDA.b #$FC : STA.b $0F
  LDA.b #$09 : STA.b $02
  LDA.b $0C : STA.b $03
  JSR ExtraMasks_EmitRelOam_Near

  ; Slot 1: Right 8x8 half (H-flipped)
  LDA.b #$00 : STA.b $0E
  LDA.b #$FC : STA.b $0F
  LDA.b #$09 : STA.b $02
  LDA.b $0D : STA.b $03
  JSR ExtraMasks_EmitRelOam_Near

  ; Slot 2: trailing orb A (unfurls after SpinPhase >= 2 so it never covers Link's sword/face!)
  LDA.b $06 : STA.b $02
  LDA.b #$3A : STA.b $03
  LDA.l HelixBeam_SpinPhase : CMP.b #$02 : BCS .v_orb_a
    JSR ExtraMasks_EmitOffscreenOam_Near
    BRA .v_slot3
.v_orb_a
  LDA.b #$FC : CLC : ADC.b $04 : STA.b $0E
  LDA.b $0A : STA.b $0F
  JSR ExtraMasks_EmitRelOam_Near

.v_slot3
  ; Slot 3: trailing orb B (unfurls after SpinPhase >= 4!)
  LDA.b $06 : EOR.b #$13 : STA.b $02
  LDA.b #$BA : STA.b $03
  LDA.l HelixBeam_SpinPhase : CMP.b #$04 : BCS .v_orb_b
    JSR ExtraMasks_EmitOffscreenOam_Near
    RTS
.v_orb_b
  LDA.b #$FC : CLC : ADC.b $05 : STA.b $0E
  LDA.b $0B : STA.b $0F
  JSR ExtraMasks_EmitRelOam_Near
  RTS
}

; Floor-inherited OAM priority bits ($EE & 3 -> 0=P2 $20, 1=P1 $10, 2=P3 $30, 3=P2 $20)
ExtraMasks_OamPrioTbl:
  db $20, $10, $30, $20

; Custom 4BPP Astral Helix Tempest OAM (Region C):
;   Phase 1 (Timer >= SpinEnd, 7 sprites = 28 B):
;     - 4x 16x16 Rotating, Expanding TempestArc Blades (tile $07, SP-5, 16-angle ring)
;     - 2x 8x8 Counter-Orbiting Braided Astral Orbs ($0A/$19, OBJ Pal 2 $04 canopy-exempt!)
;     - 1x 8x8 Projectile-Vaporize Burst Star ($1A, OBJ Pal 2) or offscreen
;   Phase 2 (Timer < SpinEnd, 10 sprites = 40 B):
;     - Up/Down 16x8 mirrored Crescents (4x 8x8 tile $09, SP-5 | floor_prio)
;     - Left/Right 16x16 Crescents (2x 16x16 tile $07, SP-5 | floor_prio)
;     - 4x Diagonal twirling Braided Helix Orbs ($0A/$19 alternating Pal 2 & SP-5) + $1A burst star
HelixTempest_BladeAttr:
  db $0A, $0A, $0A, $0A, $4A, $4A, $4A, $4A, $CA, $CA, $CA, $CA, $8A, $8A, $8A, $8A
HelixTempest_BladeX:
  ; Inner 16x16 ring (r_c=10 px, elapsed < 10)
  db $EE, $F0, $F2, $F6, $FA, $FE, $00, $02, $02, $00, $FE, $FA, $F6, $F2, $F0, $EE
  ; Outer 16x16 ring (r_c=15 px, elapsed >= 10)
  db $E9, $EC, $F0, $F5, $FB, $00, $04, $07, $07, $04, $00, $FB, $F5, $F0, $EC, $E9
HelixTempest_BladeY:
  ; Inner 16x16 ring
  db $F6, $F2, $F0, $EE, $EE, $F0, $F2, $F6, $FA, $FE, $00, $02, $02, $00, $FE, $FA
  ; Outer 16x16 ring
  db $F5, $F0, $EC, $E9, $E9, $EC, $F0, $F5, $FB, $00, $04, $07, $07, $04, $00, $FB
HelixTempest_OrbX:
  db $EA, $ED, $F2, $F8, $00, $06, $0B, $0E, $0E, $0B, $06, $00, $F8, $F2, $ED, $EA
HelixTempest_OrbY:
  db $F8, $F2, $ED, $EA, $EA, $ED, $F2, $F8, $00, $06, $0B, $0E, $0E, $0B, $06, $00

HelixTempest_DrawOam_Near:
{
  LDA.l HelixTempest_Timer : BNE .has_tempest
  ; Pure standalone burst flash if Tempest just finished
  LDA.l HelixTempest_BurstTimer : BNE + : RTS : +
  REP #$20
  LDA.l HelixTempest_BurstXLo : SEC : SBC.w #$0004 : STA.b $00
  LDA.l HelixTempest_BurstYLo : SEC : SBC.w #$0004 : STA.b $02
  SEP #$20
  JSR ExtraMasks_WorldToScreen_Near : BCS + : RTS : +
  JSR ExtraMasks_GetLinkPrio_Near : STA.b $05
  LDA.b #$04 : JSR ExtraMasks_AllocFrontOam_Near : BCS + : RTS : +
  LDY.b #$00
  LDA.b $00 : STA.b ($90), Y : INY
  LDA.b $01 : STA.b ($90), Y : INY
  LDA.b #$1A : STA.b ($90), Y : INY
  LDA.l HelixTempest_BurstTimer : AND.b #$01 : BEQ + : LDA.b #$C4 : BRA .st_ba
  + : LDA.b #$04
.st_ba
  ORA.b $05 : STA.b ($90), Y
  LDY.b #$00 : LDA.b #$00 : STA.b ($92), Y
  RTS

.has_tempest
  CMP.b #!HelixTempest_SpinEnd : BCS .draw_phase1
  BRL .draw_phase2

.draw_phase1
  ; --- PHASE 1: 4 Rotating Expanding Cyclone Blades + 2 Pal-2 Orbs + 1 Burst Slot (up to 7 sprites) ---
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : STA.b $00
  LDA.b $20 : CLC : ADC.w #$0008 : STA.b $02
  SEP #$20
  JSR ExtraMasks_WorldToScreen_Near : BCS + : RTS : +
  LDA.b $00 : STA.b $08                 ; $08 = Link center SX
  LDA.b $01 : STA.b $09                 ; $09 = Link center SY

  JSR ExtraMasks_GetLinkPrio_Near : STA.b $05 ; set AFTER WorldToScreen ($04/$05 clobber)!

  LDA.b #!HelixTempest_Frames : SEC : SBC.l HelixTempest_Timer : STA.b $04 ; elapsed 0..20
  LDA.b #$00
  LDX.b $04 : CPX.b #$0A : BCC + : LDA.b #$10 : +
  STA.b $06                             ; 0=inner (elapsed < 10), 16=outer (elapsed >= 10)

  LDA.b #$07 : JSR ExtraMasks_AllocC_Clamped_Near : BCS + : RTS : +
  PHA                                   ; 1,S = allocated slot cap (1..7)
  LDX.b #$00 : LDY.b #$00

  ; Slots 0..3: 4 rotating 16x16 TempestArc blades ($07)
  LDA.b #$07 : STA.b $02
  LDA.b #$02 : STA.b $07                ; 16x16
  LDA.b #$00 : STA.b $0C
.blade_loop
  TXA : CMP 1, S : BCC + : BRL .p1_done : +
  PHX
  LDA.b $0C : ASL #2
  CLC : ADC.b $04 : AND.b #$0F : TAX
  LDA.l HelixTempest_BladeAttr, X : ORA.b $05 : STA.b $03
  TXA : CLC : ADC.b $06 : TAX
  LDA.l HelixTempest_BladeX, X : STA.b $0E
  LDA.l HelixTempest_BladeY, X : STA.b $0F
  PLX
  JSR ExtraMasks_EmitRelOam_Near
  INC.b $0C : LDA.b $0C : CMP.b #$04 : BCC .blade_loop

  ; Slots 4..5: 2 counter-orbiting braided astral orbs in OBJ Pal 2 ($04 | prio)
  TXA : CMP 1, S : BCC + : BRL .p1_done : +
  LDA.b #$00 : STA.b $07                ; 8x8
  PHX
  LDA.b #$0F : SEC : SBC.b $04 : AND.b #$0F : TAX
  LDA.l HelixTempest_OrbX, X : STA.b $0E
  LDA.l HelixTempest_OrbY, X : STA.b $0F
  PLX
  LDA.l HelixTempest_Timer : AND.b #$02 : BEQ .p1_orb0
    LDA.b #$19 : BRA .p1_orb_set
.p1_orb0
    LDA.b #$0A
.p1_orb_set
  STA.b $02
  LDA.b #$04 : ORA.b $05 : STA.b $03
  JSR ExtraMasks_EmitRelOam_Near

  TXA : CMP 1, S : BCC + : BRL .p1_done : +
  PHX
  LDA.b #$0F : SEC : SBC.b $04 : CLC : ADC.b #$08 : AND.b #$0F : TAX
  LDA.l HelixTempest_OrbX, X : STA.b $0E
  LDA.l HelixTempest_OrbY, X : STA.b $0F
  PLX
  LDA.b $02 : EOR.b #$13 : STA.b $02
  LDA.b #$44 : ORA.b $05 : STA.b $03
  JSR ExtraMasks_EmitRelOam_Near

  ; Slot 6: Dedicated projectile-vaporize $1A burst star (OBJ Pal 2) or offscreen
  TXA : CMP 1, S : BCS .p1_done
  LDA.l HelixTempest_BurstTimer : BEQ .p1_no_burst
    PHX : PHY
    REP #$20
    LDA.l HelixTempest_BurstXLo : SEC : SBC.w #$0004 : STA.b $00
    LDA.l HelixTempest_BurstYLo : SEC : SBC.w #$0004 : STA.b $02
    SEP #$20
    JSR ExtraMasks_WorldToScreen_Near : BCC .p1_burst_off
    PLY : PLX
    LDA.b $00 : STA.b ($90), Y : INY
    LDA.b $01 : STA.b ($90), Y : INY
    LDA.b #$1A : STA.b ($90), Y : INY
    JSR ExtraMasks_GetLinkPrio_Near : STA.b $05
    LDA.l HelixTempest_BurstTimer : AND.b #$01 : BEQ + : LDA.b #$C4 : BRA .p1_ba
    + : LDA.b #$04
.p1_ba
    ORA.b $05 : STA.b ($90), Y
    PHY : TXY : LDA.b #$00 : STA.b ($92), Y : PLY
.p1_done
    PLA
    RTS
.p1_burst_off
    PLY : PLX
.p1_no_burst
  LDA.b #$1A : STA.b $02
  LDA.b #$04 : ORA.b $05 : STA.b $03
  JSR ExtraMasks_EmitOffscreenOam_Near
  PLA
  RTS

.draw_phase2
  ; --- PHASE 2: 8-Way Astral Starburst Nova (up to 10 sprites, clamped to Region C headroom) ---
  LDA.l HelixTempest_WaveMask : ORA.l HelixTempest_DiagMask : BNE + : RTS : +
  LDA.b #$0A : JSR ExtraMasks_AllocC_Clamped_Near : BCS + : RTS : +
  PHA                                   ; 1,S = allocated slot cap (1..10)
  LDX.b #$00 : LDY.b #$00               ; X = OAM slot 0..cap-1, Y = byte offset

  ; 2A. Up (k=0) & Down (k=1) mirrored 16x8 Crescents (2x 8x8 tile $09 each)
  LDA.b #$00 : STA.b $0C
.v_loop
  TXA : CMP 1, S : BCC + : BRL .pad_done : +
  PHX
  LDX.b $0C
  LDA.l HelixTempest_WaveBits, X : STA.b $0D
  LDA.l HelixTempest_WaveMask : BIT.b $0D : BEQ .v_skip
    JSR HelixTempest_CalcWavePos_Near
    JSR ExtraMasks_WorldToScreen_Near : BCC .v_skip
    PLX
    LDA.b $00 : STA.b $08
    LDA.b $01 : STA.b $09
    JSR ExtraMasks_GetLinkPrio_Near : STA.b $05
    ; Choose attr by dir (0=Up V-flip $8A/$CA | prio, 1=Down $0A/$4A | prio)
    LDA.b $0C : BNE .v_dn
      LDA.b #$8A : ORA.b $05 : STA.b $0A
      LDA.b #$CA : ORA.b $05 : STA.b $0B : BRA .v_emit
.v_dn
      LDA.b #$0A : ORA.b $05 : STA.b $0A
      LDA.b #$4A : ORA.b $05 : STA.b $0B
.v_emit
    LDA.b #$00 : STA.b $07
    LDA.b #$09 : STA.b $02
    LDA.b #$FC : STA.b $0F
    ; Left half (dx=-8, dy=-4)
    LDA.b #$F8 : STA.b $0E
    LDA.b $0A : STA.b $03
    JSR ExtraMasks_EmitRelOam_Near
    TXA : CMP 1, S : BCC + : BRL .pad_done : +
    ; Right half (dx=0, dy=-4)
    LDA.b #$00 : STA.b $0E
    LDA.b $0B : STA.b $03
    JSR ExtraMasks_EmitRelOam_Near
    BRA .v_next
.v_skip
  PLX
.v_next
  INC.b $0C : LDA.b $0C : CMP.b #$02 : BCS + : BRL .v_loop : +

  ; 2B. Left (k=2) & Right (k=3) 16x16 Crescents (1x 16x16 tile $07 each)
.h_loop
  TXA : CMP 1, S : BCC + : BRL .pad_done : +
  PHX
  LDX.b $0C
  LDA.l HelixTempest_WaveBits, X : STA.b $0D
  LDA.l HelixTempest_WaveMask : BIT.b $0D : BEQ .h_skip
    JSR HelixTempest_CalcWavePos_Near
    JSR ExtraMasks_WorldToScreen_Near : BCC .h_skip
    PLX
    LDA.b $00 : STA.b $08
    LDA.b $01 : STA.b $09
    JSR ExtraMasks_GetLinkPrio_Near : STA.b $05
    LDA.b #$F8 : STA.b $0E : STA.b $0F
    LDA.b #$07 : STA.b $02
    LDA.b #$02 : STA.b $07              ; 16x16
    LDA.b $0C : CMP.b #$02 : BEQ .hl_attr
      LDA.b #$0A : BRA .h_store
.hl_attr
      LDA.b #$4A
.h_store
    ORA.b $05 : STA.b $03
    JSR ExtraMasks_EmitRelOam_Near
    BRA .h_next
.h_skip
  PLX
.h_next
  INC.b $0C : LDA.b $0C : CMP.b #$04 : BCC .h_loop

  ; 2C. 4 Diagonal Twirling Braided Helix Orbs (k=0..3: alternate OBJ Pal 2 $04 & SP-5 $0A)
  LDA.b #$00 : STA.b $0C
.d_loop
  TXA : CMP 1, S : BCC + : BRL .pad_done : +
  PHX
  LDX.b $0C
  LDA.l HelixTempest_WaveBits, X : STA.b $0D
  LDA.l HelixTempest_DiagMask : BIT.b $0D : BEQ .d_skip
    JSR HelixTempest_CalcDiagPos_Near
    JSR ExtraMasks_WorldToScreen_Near : BCC .d_skip
    PLX
    LDA.b $00 : STA.b $08
    LDA.b $01 : STA.b $09
    JSR ExtraMasks_GetLinkPrio_Near : STA.b $05
    LDA.b #$FC : STA.b $0E : STA.b $0F
    LDA.b #$00 : STA.b $07              ; 8x8
    LDA.l HelixTempest_Timer : EOR.b $0C : AND.b #$02 : BEQ .d_f0
      LDA.b #$19 : BRA .d_tile
.d_f0
      LDA.b #$0A
.d_tile
    STA.b $02
    LDA.b $0C : AND.b #$01 : BNE .d_sp5
      LDA.b #$04 : BRA .d_attr
.d_sp5
      LDA.b #$0A
.d_attr
    ORA.b $05 : STA.b $03
    JSR ExtraMasks_EmitRelOam_Near
    BRA .d_next
.d_skip
  PLX
.d_next
  INC.b $0C : LDA.b $0C : CMP.b #$04 : BCC .d_loop

  ; 2D. If a Phase 2 wave/orb just burst on a wall/foe and a slot is free, draw $1A burst star (Pal 2)!
  TXA : CMP 1, S : BCC + : BRL .pad_done : +
  LDA.l HelixTempest_BurstTimer : BEQ .pad_loop
    PHX
    REP #$20
    LDA.l HelixTempest_BurstXLo : SEC : SBC.w #$0004 : STA.b $00
    LDA.l HelixTempest_BurstYLo : SEC : SBC.w #$0004 : STA.b $02
    SEP #$20
    JSR ExtraMasks_WorldToScreen_Near : BCC .b2_skip
    PLX
    LDA.b $00 : STA.b ($90), Y : INY
    LDA.b $01 : STA.b ($90), Y : INY
    LDA.b #$1A : STA.b ($90), Y : INY
    JSR ExtraMasks_GetLinkPrio_Near : STA.b $05
    LDA.l HelixTempest_BurstTimer : AND.b #$01 : BEQ .b2_n
      LDA.b #$C4 : BRA .b2_a
.b2_n
      LDA.b #$04
.b2_a
    ORA.b $05 : STA.b ($90), Y : INY
    PHY : TXY : LDA.b #$00 : STA.b ($92), Y : PLY : INX
    BRA .pad_loop
.b2_skip
    PLX

  ; Hide any unused allocated slots cleanly offscreen ($F0)
.pad_loop
  TXA : CMP 1, S : BCS .pad_done
  LDA.b #$00 : STA.b ($90), Y : INY
  LDA.b #$F0 : STA.b ($90), Y : INY
  LDA.b #$0A : STA.b ($90), Y : INY
  LDA.b #$2A : STA.b ($90), Y : INY
  PHY : TXY : LDA.b #$01 : STA.b ($92), Y : PLY : INX
  BRA .pad_loop
.pad_done
  PLA
  RTS
}

; ------------------------------------------------------------------------------
; 6. NMI VRAM STREAMER (Stalfos Bone, Frog Tongue, & Fierce Deity Double Helix VFX)
; ------------------------------------------------------------------------------
; Chained from GustJar_NmiUpload when !GustJarState == 0.
; Entry: M=8, X=16, DBR=$00; DMA0=$1801, VMAIN=$80.
; Exit:  A, X, Y, P, DBR preserved; $4304=#$7E & $4302=$0ADC cleanly restored.
; Fast-exits in ~16 cycles when no extra-mask VFX are active.
ExtraMasks_NmiUpload:
{
  PHP : PHA
  LDA.l FrogTongue_State
  ORA.l HelixBeam_Active : ORA.l HelixBeam_BurstTimer
  ORA.l HelixTempest_Timer : ORA.l HelixTempest_BurstTimer : BEQ .fast_exit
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

  ; 1. Fierce Deity Double Helix Crescent & Cyclone VFX (only while wearing $0D so
  ;    Link's Shield VRAM $4070/$4170 is 100% hidden and auto-restored on unmask!)
  LDA.l $7E02B2 : CMP.b #!MaskID_FierceDeity : BEQ + : BRL .chk_frog : +
  LDA.l HelixBeam_Active : ORA.l HelixBeam_BurstTimer
  ORA.l HelixTempest_Timer : ORA.l HelixTempest_BurstTimer : BNE + : BRL .chk_frog : +
    LDA.b #FierceDeity_VfxGfx>>16 : STA.w $4304 ; Bank $7D

    ; Slot A ($4070/$4170 = 16x16 tile $07): Phase 1 Cyclone Arc vs CrescentR!
    LDA.l HelixTempest_Timer : CMP.b #!HelixTempest_SpinEnd : BCC .fd_crescent
      LDY.w #(FierceDeity_VfxTempestArc&$FFFF)
      BRA .fd_dma_slot_a
.fd_crescent
      LDY.w #(FierceDeity_VfxCrescentR&$FFFF)
.fd_dma_slot_a
    LDX.w #$4070 : STX.w $2116
    STY.w $4302
    LDX.w #$0040 : STX.w $4305
    LDA.b #$01 : STA.w $420B

    LDX.w #$4170 : STX.w $2116
    REP #$20 : TYA : CLC : ADC.w #$0040 : STA.w $4302 : SEP #$20
    LDX.w #$0040 : STX.w $4305
    LDA.b #$01 : STA.w $420B

    ; Slot B ($4090/$4190 = $09 CrescentD_Half, $0A Orb_F0, $19 Orb_F1, $1A Burst)
    LDX.w #$4090 : STX.w $2116
    LDY.w #(FierceDeity_VfxProps&$FFFF) : STY.w $4302
    LDX.w #$0040 : STX.w $4305
    LDA.b #$01 : STA.w $420B

    LDX.w #$4190 : STX.w $2116
    LDY.w #((FierceDeity_VfxProps+$40)&$FFFF) : STY.w $4302
    LDX.w #$0040 : STX.w $4305
    LDA.b #$01 : STA.w $420B
    BRA .mark_and_restore

.chk_frog
  LDA.l FrogTongue_State : BEQ .restore_only
  LDA.b #FrogTongueGfx>>16 : STA.w $4304

  LDX.w #$4090 : STX.w $2116
  LDY.w #(FrogTongueGfx&$FFFF) : STY.w $4302
  LDX.w #$0040 : STX.w $4305
  LDA.b #$01 : STA.w $420B

  LDX.w #$4190 : STX.w $2116
  LDY.w #((FrogTongueGfx+$40)&$FFFF) : STY.w $4302
  LDX.w #$0040 : STX.w $4305
  LDA.b #$01 : STA.w $420B

.mark_and_restore
if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
  STA.l Nmi_CustomDmaUsed
endif
.restore_only
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20
  PLY : PLX
  PLA : PLP
  RTL
}

FrogTongueGfx:
  incbin "Data/graphics/items/frog_tongue.4bpp"
FrogTongueGfxEnd:
assert FrogTongueGfxEnd-FrogTongueGfx == $0080, "frog_tongue.4bpp must be 128 B (4x 8x8)"
assert (FrogTongueGfx>>16) == ((FrogTongueGfxEnd-1)>>16), "ExtraMasks 4BPP DMA source crossed Bank $6C"

; Goron ore wagon draw + rubble helpers (out of the full Bank $7B Goron tail).
incsrc "Sprites/Objects/goron_ore_wagon.asm"

; Dungeon Zora-dive AbilityFlags override called from CheckForMinishLift ($07:F8FF).
; Entry: M=8, X=8, any DBR. Preserves X, Y, DBR.
; Exit : C=0 when !ZoraDiving ($7E0AAB) == 0 (caller uses normal FormAbilities_AbilityFlagsMask).
;        C=1 when diving: A=#$C0 (Lift $40 + Grab/Chest/Sign $80; Boots $04 off) for masked Zora ($02)
;        indoors ($1B!=0); A=#$80 for non-Zora forms or Overworld ($1B==0).
ExtraMasks_ZoraDiveAbilityMask:
{
  LDA.l $7E0AAB : BEQ .not_diving
  LDA.l $7E02B2 : CMP.b #$02 : BNE .guard
  LDA.l $7E001B : BEQ .guard
  LDA.b #$C0
  SEC
  RTL
.guard
  LDA.b #$80
  SEC
  RTL
.not_diving
  CLC
  RTL
}

; Preserve dungeon Zora-dive speed ($5E = $08) after throwing a lifted object while diving indoors.
; Replaces STZ.w $0308 : STZ.b $48 : STZ.b $5E at $07B20B (followed by LDA.b $5D at $07B212).
; Entry: M=8, X=8, DP=$0000, DBR=$07 (from Link_HandleToss). Preserves X, Y, DBR.
ExtraMasks_ZoraDiveThrowSpeed:
{
  LDA.b #$00
  STA.l $7E0308
  STZ.b $48
  LDA.l $7E0AAB : BEQ .zero_speed              ; Only while !ZoraDiving != 0
  LDA.l $7E02B2 : CMP.b #$02 : BNE .zero_speed ; Only with Zora Mask equipped
  LDA.l $7E001B : BEQ .zero_speed              ; Indoors only (Overworld dive uses $5E=0)
  LDA.b $5D : BNE .zero_speed                  ; LinkState_Default ($00) only
  LDA.b #$08 : STA.b $5E                       ; Restore established dungeon Zora-dive speed ($08)
  RTL
.zero_speed
  STZ.b $5E
  RTL
}

ExtraMasks_Bank6CEnd:
assert pc() <= $6CF408, "Masks/extra_masks.asm crossed the Tier 2 SPC upload chain at $6CF408"
print "Bank6C ExtraMasks End:            ", pc, " (", dec($6CF408-pc()), " B free before SPC upload, used ", dec(ExtraMasks_Bank6CEnd-ExtraMasks_Bank6CStart), " B)"
pullpc

; The mask bank reserves its last 128 bytes for Tempest crystal contacts.
pushpc
org $7BFF80 ; @manifest-org-bank=$7B
; The cast starts with A=0, M=8.
HelixTempest_ResetCastHits_Long:
{
  STA.l HelixTempest_Vaporized
  STA.l HelixTempest_CrystalHits
  STA.l HelixTempest_CrystalHits+1
  RTL
}

; A switch can stay inside the cyclone and meet a later wave from the same cast.
; Return the timer in A with a fresh peg-swap record for this tick.
HelixTempest_BeginTick_Long:
{
  LDA.b #$00 : STA.l HelixTempest_CrystalRefresh
  LDA.l HelixTempest_Timer
  RTL
}

; Y = sprite slot, DBR = $7E, M/X = 8. Preserve X for the wave scan.
HelixTempest_HitCrystal_Long:
{
  LDA.w SprRecoil, Y : BNE .done
  PHX
  TYA : ASL : TAX
  REP #$20
  LDA.l .slot_bits, X
  TSB.w HelixTempest_CrystalHits&$FFFF
  BNE .already_hit
  SEP #$20 : PLX
  ; Two crystals can be struck by the same spin tick. Two color flips cancel,
  ; so the pending attribute swap must also cancel before its first step.
  LDA.b $1B : BEQ .flip
  LDA.l HelixTempest_CrystalRefresh : BEQ .first
  JSL ExtraMasks_FlipCrystalSwitch_Long|$800000
  STZ.b $11
  LDA.b #$00 : STA.l HelixTempest_CrystalRefresh
  RTL
.first
  LDA.b $11 : BNE .flip                 ; an existing refresh belongs to its original caller
  LDA.b #$01 : STA.l HelixTempest_CrystalRefresh
.flip
  JML ExtraMasks_FlipCrystalSwitch_Long|$800000
.already_hit
  SEP #$20 : PLX
.done
  RTL
.slot_bits
  dw $0001, $0002, $0004, $0008, $0010, $0020, $0040, $0080
  dw $0100, $0200, $0400, $0800, $1000, $2000, $4000, $8000
}

assert pc() <= $7C0000, "Tempest crystal helpers exceeded Bank $7B"
pullpc
