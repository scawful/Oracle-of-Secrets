; =========================================================
; Change Link's sprite by setting $BC to the gfx bank

; InitializeMemoryAndSRAM
org $008827 : JSL StartupMasks ; @hook module=Masks name=StartupMasks kind=jsl target=StartupMasks

; Link Sprite hook before game starts
org $008A01 : LDA $BC

; =========================================================
; Change Link's palette based on $02B2 (mask value)

; Palettes_Load_LinkArmorAndGloves
org $1BEDF9 ; @hook module=Masks
  JSL Palette_ArmorAndGloves ; 4bytes
  RTL                        ; 1byte
  NOP #$01

; Palettes_Load_LinkGloves
org $1BEE1B ; @hook module=Masks
  JSL Palette_ArmorAndGloves_part_two
  RTL

; =========================================================

; GameOver_DelayBeforeIris
org $09F347 : JSL ForceResetMask_GameOver ; @hook module=Masks name=ForceResetMask_GameOver kind=jsl target=ForceResetMask_GameOver

; Module17_SaveAndQuit
org $09F7B5 : JSL ForceResetMask_SaveAndQuit ; @hook module=Masks name=ForceResetMask_SaveAndQuit kind=jsl target=ForceResetMask_SaveAndQuit

; =========================================================
; EXPANDED SPACE

org $3A8000
StartupMasks:
{
  if !SPECIAL_OVERWORLD_PALETTE_ENABLED == 1
  JSL Oracle_SpecialOverworldPaletteReset
  endif
  ; vanilla: bring the screen into force blank after NMI
  LDA.b #$80 : STA $13

  ; set links sprite bank
  LDA #$10 : STA $BC
if defined("WARDROBE_WRAM_DEFINED")
  LDA.b #$00 : STA.l WardrobeMenu_Active
endif
  JSL DekuStick_Drop
if defined("EXTRA_MASKS_DEFINED")
  LDA.b #$00 : STA.l FierceDeity_SwordActive
  JSL ExtraMasks_ClearAll|$800000
endif
if defined("MERMAID_FORM_DEFINED")
  JSL Mermaid_ClearState
endif
if defined("FORM_ABILITIES_DEFINED")
  JSL FormAbilities_ClearAll|$800000
endif
  ; Volatile state shared by the Garo/Bombchu/Switch Hook/Gust Jar prototypes.
  PHX
  LDX.b #$11
  .clear_prototypes
  STZ.w $07EE, X
  DEX : BPL .clear_prototypes
  LDX.b #$0E
  .clear_glide_gust
  STZ.w $0271, X
  DEX : BPL .clear_glide_gust
if defined("MINISH_HOP_WRAM_DEFINED")
  LDA.b #$00
  LDX.b #(MinishHop_WramEnd-MinishHop_WramStart-1)
  .clear_minish_hop
  STA.l MinishHop_WramStart, X
  DEX : BPL .clear_minish_hop
endif
if defined("MINISH_WARPS_WRAM_DEFINED")
  LDA.b #$00
  LDX.b #(MinishReturn_WramEnd-MinishReturn_WramStart-1)
  .clear_minish_return
  STA.l MinishReturn_WramStart, X
  DEX : BPL .clear_minish_return
  LDA.b #$FF : STA.l MinishReturn_PendingFacing
endif
  PLX
  RTL
}

PlayerTransform:
{
  LDY.b #$04 : LDA.b #$23
  JSL AddTransformationCloud
  LDA.b #$14 : STA.w $0CF8
  JSL $0DBB67 ; Link_CalculateSFXPan
  ORA.w $0CF8
  STA $012E
  RTL
}

ResetToLinkGraphics:
{
  STZ.b DekuFloating
  JSL GaroMask_Clear
if defined("EXTRA_MASKS_DEFINED")
  JSL ExtraMasks_ClearAll|$800000
endif
if defined("MERMAID_FORM_DEFINED")
  JSL Mermaid_ClearState
endif
if defined("FORM_ABILITIES_DEFINED")
  JSL FormAbilities_ClearAll|$800000
endif
if !ENABLE_HORSE_FORM == 1
  JSL HorseForm_ClearState
endif
if defined("KORL_MOUNT_DEFINED")
  JSL KORL_ClearState
endif
  JSL LinkGraphics_IsD8 : BCS .normal
  LDA $0FFF : ORA.l SavedWorld : BNE +
  .normal
    STZ !CurrentMask
    LDA.b #$10 : STA.w !LinkGraphics
    JMP ++
  +
  LDA.b #$06 : STA.w !CurrentMask
  LDA.b #$3B : STA.w !LinkGraphics
  ; Growing back from Minish (or dropping a mask) in the Dark World without
  ; the Moon Pearl must restore bunny state indoors too: Minish room loads
  ; clear $02E0/$56 while tiny, and vanilla only re-checks MoonPearl on load.
  LDA.l MoonPearl : BNE ++
    LDA.b #$01 : STA.w $02E0 : STA.b $56
    LDA.b #$17 : STA.b $5D
  ++
  JSL Palette_ArmorAndGloves
  RTL
}

; D8 uses the normal Minish Cap player sheet even while its temporary
; entrance/return is still bound to the Abyss. Keep the real world/return
; state intact. The full dungeon ID owns all floors, including the boss.
; M8; X/Y/DBR/D unchanged. C=1 only indoors with dungeon ID $0004.
LinkGraphics_IsD8:
{
  LDA.b $1B : BEQ .other
  LDA.w $040D : BNE .other
  LDA.w $040C : CMP.b #$04 : BNE .other
  SEC : RTL
  .other
  CLC : RTL
}

; Cosmetic base forms only: never remove an intentional mask, including
; small Minish. Avoid reloading the palette every frame once normal.
; M8/X8, matching the native dungeon and clock callers. C reports D8.
LinkGraphics_ApplyD8Base:
{
  JSL LinkGraphics_IsD8 : BCC .other
  LDA.w !CurrentMask : BEQ .base
  CMP.b #$06 : BNE .done
  BRA .restore
  .base
if defined("WARDROBE_DEFINED")
  JSL Wardrobe_GetHumanBank|$800000
  CMP.b !LinkGraphics : BEQ .done
else
  LDA.b !LinkGraphics : CMP.b #$10 : BEQ .done
endif
  .restore
  STZ.w !CurrentMask
  LDA.b #$10 : STA.b !LinkGraphics
  PHX : PHY
  JSL Palette_ArmorAndGloves
  PLY : PLX
  .done
  SEC : RTL
  .other
  CLC : RTL
}

ForceResetMask_GameOver:
{
  JSL DekuStick_Drop
if defined("EXTRA_MASKS_DEFINED")
  JSL ExtraMasks_ClearAll|$800000
endif
if defined("MERMAID_FORM_DEFINED")
  JSL Mermaid_ClearState
endif
  JSL LinkGraphics_ApplyD8Base
if defined("KORL_MOUNT_DEFINED")
  JSL KORL_ClearState
endif
if defined("POST_B1_WRAM_DEFINED")
  LDA.b #$00
  STA.l FaroreSwap_Active
  STA.l FaroreSwap_PartnerReady
endif
if defined("MINISH_WARPS_WRAM_DEFINED")
  LDA.b #$00 : STA.l MinishReturn_Valid : STA.l MinishReturn_ExitHold : STA.l MinishOosr_Pending : STA.l MinishTinyRoom_Active
  LDA.b #$FF : STA.l MinishReturn_PendingFacing
endif
  STZ.w !ZoraDiving
  LDA $02B2 : BEQ .still_link
    CMP.b #$06 : BEQ .gbc_link
      JSL ResetToLinkGraphics
      JMP .still_link
    .gbc_link
    JSL UpdateGbcPalette
    LDA #$3B : STA $BC   ; change link's sprite
  .still_link
  LDA.b #$30
  STA.b $98
  RTL
}

ForceResetMask_SaveAndQuit:
{
  ; Always return to human Link ($02B2=0, $BC=$10) on Save & Quit so stale
  ; Dark World GBC form or mask sheets never bleed into Title / File Select.
  JSL DekuStick_Drop
if defined("EXTRA_MASKS_DEFINED")
  JSL ExtraMasks_ClearAll|$800000
endif
if defined("MERMAID_FORM_DEFINED")
  JSL Mermaid_ClearState
endif
  STZ.w !ZoraDiving
  STZ.b DekuFloating
  JSL GaroMask_Clear
if !ENABLE_HORSE_FORM == 1
  JSL HorseForm_ClearState
endif
if defined("KORL_MOUNT_DEFINED")
  JSL KORL_ClearState
endif
if defined("WARDROBE_WRAM_DEFINED")
  LDA.b #$00 : STA.l WardrobeMenu_Active
endif
if defined("MINISH_WARPS_WRAM_DEFINED")
  LDA.b #$00 : STA.l MinishReturn_Valid : STA.l MinishReturn_ExitHold : STA.l MinishOosr_Pending : STA.l MinishTinyRoom_Active
  LDA.b #$FF : STA.l MinishReturn_PendingFacing
endif
  STZ.w !CurrentMask
  LDA.b #$10 : STA.w !LinkGraphics
  JSL Palette_ArmorAndGloves
  LDA.b #$10 : STA.w !LinkGraphics
  LDA.b #$0F : STA.b $95
  RTL
}

; =========================================================

Palette_ArmorAndGloves:
{
if defined("EXTRA_MASKS_DEFINED")
  ; Whenever leaving Fierce Deity ($0D) while its Double Helix Sword tiles are loaded,
  ; cleanly restore Link's real equipped sword graphics & SP-5 palette.
  LDA.w !CurrentMask : CMP.b #$0D : BEQ .fd_keep_sword
  LDA.l FierceDeity_SwordActive : BEQ .fd_keep_sword
    JSL FierceDeity_RestoreVanillaSword|$800000
.fd_keep_sword
endif
  LDA !CurrentMask : CMP.b #$01 : BEQ .deku_mask
                     CMP.b #$02 : BEQ .zora_mask
                     CMP.b #$03 : BEQ .wolf_mask
                     CMP.b #$04 : BEQ .bunny_hood
                     CMP.b #$05 : BEQ .minish_form
                     CMP.b #$06 : BEQ .gbc_form
                     CMP.b #$07 : BEQ .moosh_form
                     CMP.b #$08 : BEQ .garo_form
if !ENABLE_HORSE_FORM == 1
                     CMP.b #$09 : BEQ .horse_form
endif
                     CMP.b #$0A : BEQ .farore_form
if defined("EXTRA_MASKS_DEFINED")
                     CMP.b #$0B : BCC .original_sprite
                     CMP.b #$0E : BCC .extra_mask_form
endif
if defined("MERMAID_FORM_DEFINED")
                     CMP.b #$0E : BEQ .mermaid_form
endif
                        JMP   .original_sprite

  .deku_mask
  LDA.b #$35 : STA $BC
  JSL UpdateDekuPalette
  RTL

  .zora_mask
  LDA.b #$36 : STA $BC
  JSL UpdateZoraPalette
  RTL

  .wolf_mask
  LDA.b #$38 : STA $BC
  JSL $38F000
  RTL

  .bunny_hood
  LDA.b #$37 : STA $BC
  JSL $37F000
  RTL

  .minish_form
  LDA.b #$39 : STA $BC : JMP .original_palette

if defined("MERMAID_FORM_DEFINED")
  .mermaid_form
  LDA.b #$3B : STA.b $BC
endif
  .gbc_form
  JSL UpdateGbcPalette
  RTL

  .moosh_form
  JSL UpdateMooshPalette
  RTL

  .garo_form
  LDA.b #$42 : STA.b $BC
  JSL UpdateGaroPalette
  RTL

if !ENABLE_HORSE_FORM == 1
  .horse_form
  LDA.b #$10 : STA.b $BC
  JSL UpdateHorsePalette
  JMP .original_palette
endif

  .farore_form
  LDA.b #$61 : STA.b $BC
  JSL UpdateFarorePalette
  RTL

if defined("EXTRA_MASKS_DEFINED")
  .extra_mask_form
  JSL ExtraMasks_ApplyPalette|$800000
  RTL
endif

  .original_sprite
if defined("WARDROBE_DEFINED")
  JSL Wardrobe_ApplyHumanGfxAndPalette|$800000
  BCC .default_human
    SEP #$30
    RTL
.default_human
endif
  ; Load Original Sprite Location
  LDA.b #$10 : STA $BC

  .original_palette
if defined("KORL_MOUNT_DEFINED")
  JSL KORL_RefreshPaletteIfMounted
endif
  REP #$21
  JSL Tunic_GetWorn ; worn colour; keeps P, so carry stays clear
  JSL $1BEDFF ; Read Original Palette Code
  RTL

  .part_two
  SEP #$30
    REP   #$30
    LDA.w #$0000  ; Ignore glove color modifier $7EF354
    JSL   $1BEE21 ; Read Original Palette Code
  SEP #$30
  RTL

  PHX : PHY : PHA
  ; Load armor palette
  PHB : PHK : PLB

  REP #$20

  ; Check what Link's armor value is.
  LDA $7EF35B : AND.w #$00FF : TAX

  LDA $1BEC06, X : AND.w #$00FF : ASL A : ADC.w #$F000 : STA $00
  REP #$10

  LDA.w #$01E2 ; Target SP-7 (sprite palette 6)
  LDX.w #$000E ; Palette has 15 colors

  TXY : TAX

  LDA.b $BC : AND #$00FF : STA $02

  .loop
    LDA [$00]
    JSL ColorBgFix
    STA $7EC300, X : STA $7EC500, X
    INC $00 : INC $00
    INX #2
  DEY : BPL .loop

  SEP #$30

  PLB
  INC $15
  PLA : PLY : PLX
  RTL
}

; Shared Day/Night + Indoor ($1B) aware SP-7 mask palette loader.
; Entry: M=8, X=16, X = 16-bit source palette table offset, A = 8-bit source bank.
; Writes 16 BGR555 words to aux ($7EC4E0..$7EC4FF) and live ($7EC6E0..$7EC6FF)
; CGRAM buffers, skipping ColorSubEffect on literal $0000 (transparent/black),
; and increments $15. Preserves DP, DBR, $00-$01, X, Y, and P.
Mask_LoadSp7PaletteTimed:
{
  PHP : PHD : PHB
  SEP #$20 : REP #$10
  PHA : PLB
  PEA.w $0000 : PLD
  REP #$30
  PHX : PHY
  LDA.b $00 : PHA
  STX.b $00
  LDY.w #$001E
  .loop
    LDA ($00), Y
    BEQ .store_black
    PHY
    PHA
    TYA : CLC : ADC.w #$01E0 : TAX
    PLA
    JSL LoadDayNightPaletteEffect
    REP #$30
    PLY
    TYX : STA.l $7EC6E0, X
    BRA .next
  .store_black
    TYX : STA.l $7EC4E0, X : STA.l $7EC6E0, X
  .next
    DEY : DEY : BPL .loop
  PLA : STA.b $00
  SEP #$20
  INC.b $15
  REP #$30
  PLY : PLX
  PLB : PLD : PLP
  RTL
}

; =========================================================
; Overworld Palette Persist

Oracle_CgramAuxToMain_Impl:
{
  ; Copies the auxiliary CGRAM buffer to the main one
  ; Causes NMI to reupload the palette.
  REP #$20
  LDX.b #$00

  .loop
    LDA $7EC300, X : STA $7EC500, X
    LDA $7EC340, X : STA $7EC540, X
    LDA $7EC380, X : STA $7EC580, X
    LDA $7EC3C0, X : STA $7EC5C0, X
    LDA $7EC400, X : STA $7EC600, X
    LDA $7EC440, X : STA $7EC640, X
    LDA $7EC480, X : STA $7EC680, X
    ; This final 64-byte block contains OBJ palettes 6 AND 7. Only
    ; Link's palette 7 belongs to the active mask; always refresh palette 6
    ; for lifted terrain and other environment sprites across world loads.
    CPX.b #$20 : BCC .copy_environment_palette
    LDA.w !CurrentMask : AND.w #$00FF
if !ENABLE_HORSE_FORM == 1
    BEQ .copy_environment_palette
    CMP.w #$0009 : BEQ .copy_environment_palette
    BRA .has_mask_palette
else
    BNE .has_mask_palette
endif
    .copy_environment_palette
      LDA $7EC4C0, X : STA $7EC6C0, X
    .has_mask_palette
  INX #2 : CPX.b #$40 : BNE .loop

  SEP #$20

  ; Fix BG color: Apply time tinting after aux->main copy
  ; Only when outdoors ($1B = 0)
  ; NOTE: Overworld_LoadPalettes does NOT load palette 0 (BG color), so aux buffer
  ; at offset 0 contains garbage. Must load from Pool_BGColorTable instead.
  LDA.b $1B : BNE .skip_bg_fix

  ; Module05_LoadFile ($0281F6) and Module1B_SpawnSelect ($0281ED re-entry)
  ; call Interface_PrepAndDisplayMessage ($10 = $0E, $010C = $05/$1B) right
  ; before Underworld_LoadPalettes with $1B = 0. Keep SetBGandFixedColorBlack
  ; intact instead of overwriting CGRAM 0 with overworld grass green.
  LDA.b $10 : CMP.b #$05 : BEQ .skip_bg_fix
              CMP.b #$1B : BEQ .skip_bg_fix
              CMP.b #$0E : BNE .refresh_bg
    LDA.w $010C : CMP.b #$05 : BEQ .skip_bg_fix
                  CMP.b #$1B : BEQ .skip_bg_fix
  .refresh_bg
  ; The helper widens the word index and restores the normal X=8 ABI.
  JSL RefreshOverworldBackdrop
  .skip_bg_fix

  ; tell NMI to upload new CGRAM data
  INC $15
  RTL
}

pushpc
org $02C769 ; Hook vanilla Overworld_CopyPalettesToCache ; @hook module=Masks
  JSL Oracle_CgramAuxToMain_Impl
  RTS
assert pc() <= $02C76E
pullpc

; =========================================================

LinkState_ResetMaskAnimated:
{
  ; Menu exit: if Link is currently wearing a player-bound mask form and the
  ; player selected a DIFFERENT mask binding in Equipment Menu, de-poof back
  ; to base Link (with transformation cloud + SFX + HUD refresh).
  ; Non-bound forms (Human $00, Minish $05, GBC $06, Moosh $07, Horse $09,
  ; Farore $0A), doorway transitions ($6C != 0), and Zora swimming/diving are
  ; always preserved safely.
  PHP : PHB : REP #$30 : PHA : PHX : PHY
  SEP #$30
  LDA.b #$00 : PHA : PLB

if defined("TAIL_POND_WITCHES_DEFINED")
  LDA.l DekuVillageQuestFlags : BIT.b #!DekuVillage_Cursed : BEQ +
  JMP .done
  +
endif
  ; Never de-poof inside a doorway transition.
  LDA.b $6C : BNE .done

  ; 1. Stone Mask ($55 != 0 while in base Link $00, GBC $06, or Mermaid $0E form).
  LDA.w !CurrentMask : BEQ .chk_stone
  CMP.b #$06 : BEQ .chk_stone
if defined("MERMAID_FORM_DEFINED")
  CMP.b #$0E : BEQ .chk_stone
endif
  BRA .chk_mask_form

  .chk_stone
  LDA.b $55 : BEQ .done
  JSL MaskBinding_Get
  CMP.b #$05 : BEQ .done                ; still bound to Stone Mask -> keep on
    JSL StoneMask_TakeOff
    JSL HUD_RefreshLong
    BRA .done

  .chk_mask_form
  ; Map active worn bound mask (!CurrentMask) to its BoundMask slot (1..9):
  ;   $01..$04 -> 1..4 (Deku/Zora/Wolf/Bunny)
  ;   $08      -> 6    (Garo)
  ;   $0B..$0D -> 7..9 (Stalfos/Frog/Fierce Deity)
  ; Any other form ($05 Minish, $07 Moosh, $09 Horse, $0A Farore) stays intact.
  LDA.w !CurrentMask
  CMP.b #$05 : BCC .mapped_worn
  CMP.b #$08 : BNE .chk_extra_worn
    LDA.b #$06 : BRA .mapped_worn
  .chk_extra_worn
if defined("EXTRA_MASKS_DEFINED")
  CMP.b #$0B : BCC .done
  CMP.b #$0E : BCS .done
    SEC : SBC.b #$04                    ; $0B->7, $0C->8, $0D->9
    BRA .mapped_worn
else
  BRA .done
endif

  .mapped_worn
  PHA                                   ; 1,S = currently worn BoundMask ID (1..9)
  ; Safety: never unmask Zora ($02) while swimming/diving in deep water!
  CMP.b #$02 : BNE .cmp_binding
  LDA.b $5D : CMP.b #$04 : BEQ .pop_done
  LDA.w $0345 : ORA.w !ZoraDiving : BNE .pop_done

  .cmp_binding
  JSL MaskBinding_Get                   ; A = newly selected validated BoundMask (0..9)
  CMP $01,S : BEQ .pop_done
    PLA
    JSL PlayerTransform
    STZ.b $5D
    STZ.w $02F5
    JSL ResetToLinkGraphics
    JSL HUD_RefreshLong
    BRA .done

  .pop_done
  PLA
  .done
  REP #$30 : PLY : PLX : PLA : PLB : PLP
  RTL
}

; =========================================================
; Change which mask forms have access to the sword.

pushpc
; Link_CheckForSwordSwing
org $079CD9 : JSL LinkItem_CheckForSwordSwing_Masks ; @hook module=Masks name=LinkItem_CheckForSwordSwing_Masks kind=jsl target=LinkItem_CheckForSwordSwing_Masks
pullpc

LinkItem_CheckForSwordSwing_Masks:
{
  ; Check if a Deku Stick is currently drawn
  LDA.l DekuStick_State : BEQ .check_masks

  ; Stick is drawn: sword swing is suppressed while holding a stick
  ; Check if B was newly pressed ($F4 bit 7) to stow the stick
  BIT.b $F4 : BPL .skip_sword

  ; B newly pressed -> stow the stick!
  JSL DekuStick_Stow

.skip_sword
  LDA.b #$10 ; Non-zero ensures BNE branches to EXIT_079CBE (skipping sword swing)
  RTL

.check_masks
  LDA.w !CurrentMask : CMP.b #$08 : BNE +
    JSL GaroMask_CounterInput
    BRA .return
  +
  LDA !CurrentMask : BEQ .return
      CMP.b #$04 : BEQ .return ; bunny hood keeps sword
        CMP.b #$06 : BEQ .return ; gbc link can use sword
          CMP.b #$0A : BEQ .return ; playable farore can use sword
if defined("MERMAID_FORM_DEFINED")
      CMP.b #$0E : BEQ .return ; mermaid link can use sword
endif
if defined("EXTRA_MASKS_DEFINED")
if defined("GORON_MASK_DEFINED")
      CMP.b #$0B : BNE +
        JSL Goron_HandleBButton
        LDA.b #$10 ; Non-zero ensures $079CDD BNE branches to EXIT_079CBE (skipping sword swing)
        RTL
      +
endif
      CMP.b #$0D : BEQ .return ; Fierce Deity ($0D) keeps Helix Sword
endif
if defined("FORM_ABILITIES_DEFINED")
        JSL FormAbilities_HandleBButton|$800000
        LDA.b #$10 ; Non-zero ensures $079CDD BNE branches to EXIT_079CBE (skipping sword swing)
        RTL
else
        LDA #$00
        RTL
endif
  .return
  LDA $3B : AND.b #$10 ; Restore Link_CheckForSwordSwing
  RTL
}

; =========================================================
; Common Mask Transformation Routine
; A = Mask ID
; Carry clear = no transform press/cant use mask

; Called every frame by the Y item handler of a mask (Deku, Zora, Wolf, Bunny)
; with A = that mask's form ID (1-4). The handler runs the form's own Y ability
; before this call; this routine only puts the mask on or takes it off.
; - Link (form 0, or GBC form 6 in the Dark World): Y or R puts the mask on.
; - Wearing this mask: R changes back. Y is left to the form's ability.
; - Minish (5) or Moosh (7): Y or R plays the error sound; masks do not work.
; - Does nothing unless this mask is the Y item ($0202 = ID + $12), so a stale
;   $0303 cannot put on a mask the HUD does not show.
Link_TransformMask:
{
  ; Central R controller owns transforms. Form handlers only run abilities.
  CLC : RTL
  PHB : PHK : PLB
  PHA                                    ; $01,S = mask ID
  CLC : ADC.b #$12 : CMP.w $0202 : BNE .ignore
  LDA.b $6C : BNE .ignore                ; in a doorway
  LDA.w $0FFC : BNE .ignore              ; menu locked (cutscene)

  LDA.w !CurrentMask : CMP $01,S : BEQ .worn
  CMP.b #$00 : BEQ .as_link
  CMP.b #$06 : BEQ .as_link              ; GBC Link is Link in the Dark World
if defined("MERMAID_FORM_DEFINED")
  CMP.b #$0E : BEQ .as_link              ; Mermaid Link is base form in Abyss underwater
endif
  CMP.b #$05 : BEQ .blocked              ; Minish
  CMP.b #$07 : BEQ .blocked              ; Moosh
  BRA .ignore                            ; another mask: MaskControl_CheckYItem changes it back

  .as_link
  JSR MaskInput_NewR : BCS .put_on
  JSR MaskInput_NewY : BCC .ignore
  .put_on
    JSL PlayerTransform
    PLA : STA.w !CurrentMask : TAX
    LDA.w .mask_gfx, X : STA.b $BC       ; set the mask gfx
    JSL Palette_ArmorAndGloves           ; set the palette
    PLB : CLC : RTL

  .worn
  JSR MaskInput_NewR : BCC .ignore
    JSL PlayerTransform
    STZ.b $5D
    STZ.w $02F5
    JSL ResetToLinkGraphics
    BRA .ignore

  .blocked
  JSR MaskInput_NewR : BCS .beep
  JSR MaskInput_NewY : BCC .ignore
  .beep
    %ErrorBeep()

  .ignore
  PLA : PLB : CLC : RTL

  .mask_gfx
    db $00, $35, $36, $38, $37, $39, $3A, $3B
}

; Carry set on a new R press this frame (no $1A filter, unlike CheckNewRButtonPress).
MaskInput_NewR:
{
  LDA.b $F6 : AND.b #$10 : BEQ .no
    SEC : RTS
  .no
  CLC : RTS
}

; Carry set on a new Y press this frame. Same test as vanilla CheckYButtonPress
; ($07B073): Y not already in use ($3A bit 6) and no damage timer ($46).
; It does not claim Y ($3A), because the press only changes the form.
MaskInput_NewY:
{
  BIT.b $3A : BVS .no
  LDA.b $46 : BNE .no
  LDA.b $F4 : AND.b #$40 : BEQ .no
    SEC : RTS
  .no
  CLC : RTS
}

; Stone Mask ($0202 = $17) is the vanilla Magic Cape (LinkItem_Cape, $0303 =
; $13): Y puts it on and takes it off. R now does the same, by turning a new R
; press into a new Y press for LinkItem_Cape this frame (same magic check,
; sound, poof and 20-frame delay as Y). Minish (5) and Moosh (7) cannot put it
; on (decisions.org: masks do not work while Minish): error sound, and the Y
; press is dropped. Taking it off works in every form.
; Called at the Link_HandleYItem entry (8-bit A/X/Y).
StoneMask_CheckR:
{
  LDA.w $0202 : CMP.b #$17 : BNE .done
  LDA.w !CurrentMask : BEQ .toggle       ; Link
  CMP.b #$06 : BEQ .toggle               ; GBC Link
if defined("MERMAID_FORM_DEFINED")
  CMP.b #$0E : BEQ .toggle               ; Mermaid Link
endif
  CMP.b #$05 : BEQ .blocked              ; Minish
  CMP.b #$07 : BEQ .blocked              ; Moosh
  RTS                                    ; a mask form: MaskControl changes it back
  .blocked
  LDA.b $55 : BNE .toggle                ; already on: it can still come off
  JSR MaskInput_NewR : BCS .beep
  LDA.b $F4 : AND.b #$40 : BEQ .done
  .beep
    LDA.b #$40 : TRB.b $F4
    %ErrorBeep()
    RTS
  .toggle
  JSR MaskInput_NewR : BCC .done
    LDA.b #$40 : TSB.b $F4
  .done
  RTS
}

; Vanilla Link_ForceUnequipCape ($07AE47, a JSR routine in bank 07): poof,
; SFX2.15, $02E2 = $20, clear $037B, $55 and $0360. 8-bit A. Keeps X, Y.
StoneMask_TakeOff:
{
  PHX : PHY
  LDY.b #$04 : LDA.b #$23                ; ANCILLA 23
  JSL AncillaAdd_CapePoof
  JSL $0DBB67                            ; Link_CalculateSFXPan
  ORA.b #$15 : STA.w $012E               ; SFX2.15 (cape off)
  LDA.b #$20 : STA.w $02E2
  STZ.w $037B
  STZ.b $55
  STZ.w $0360
  PLY : PLX
  RTL
}

; Link_HandleYItem entry hook ($079B0E), every frame in LinkState_Default.
; When Link wears a mask form (1-4) and the Y item ($0202) is no longer that
; mask, change back to Link. Waits while Link is in a doorway, the menu is
; locked, or Zora Link is diving. Minish, GBC and Moosh are not Y items and are
; left alone. Returns the vanilla A for the next CMP #$09 : BCC: $3C, or $09
; when $3C = 0 (vanilla branched past that test when $3C = 0).
MaskControl_CheckYItem:
{
  JSL DekuStick_CheckYPress
  JML MaskBinding_Tick
  JSR StoneMask_CheckR
  LDA.w !CurrentMask : BEQ .done
if !ENABLE_HORSE_FORM == 1
  CMP.b #$09 : BNE +
    ; Fallback when ENABLE_MASK_R_BINDING == 0: R dismounts and Y is disabled.
    LDA.b $F6 : AND.b #$10 : BEQ ++
      LDA.b #$10 : TRB.b $F6
      LDA.l Horse_State : BNE ++
      LDA.l HorseGame_State : BNE ++
        JSL HorseForm_Dismount
        LDA.b #$01
        RTL
    ++
    LDA.l $7EF3CC : BNE .horse_y_blocked
    LDA.w $0303 : CMP.b #$03 : BNE .horse_y_blocked
    LDA.l $7EF340 : BEQ .horse_y_blocked
    if defined("SLINGSHOT_BOW_FLAGS_DEFINED")
      LDA.l SlingshotBowFlags : BEQ +
      BIT.b #!FullBow_Owned : BEQ .horse_y_blocked
    +
    endif
    LDA.l $7EF377 : BEQ .horse_y_blocked
    BRA .done
  .horse_y_blocked
    LDA.b #$01
    RTL
  +
endif
if defined("JABU_WATER_DEFINED")
  CMP.b #$02 : BNE +
    JSL JabuWater_IsJabuRoom : BCC +
    JSL JabuWater_IsSwitchHookSelected : BCS .done
  +
endif
  CMP.b #$05 : BCS .done
  CLC : ADC.b #$12 : CMP.w $0202 : BEQ .done
  LDA.b $6C : BNE .done
  LDA.w $0FFC : BNE .done
  LDA.w !ZoraDiving : BNE .done
    ; No $5D/$02F5 writes here (the R path keeps the old unequip code):
    ; Link_HandleAPress may already have set a new state this frame.
    JSL PlayerTransform
    JSL ResetToLinkGraphics
    JSL HUD_RefreshLong                  ; the Y box showed the form until now
  .done
  LDA.b $3C : BNE .sword
    LDA.b #$09
  .sword
  RTL
}

incsrc "Masks/mask_binding.asm"

pushpc
; Link_HandleYItem: LDA $3C : BEQ .sword_not_out (4 bytes)
org $079B0E ; @hook module=Masks name=MaskControl_CheckYItem kind=jsl target=MaskControl_CheckYItem
  JSL MaskControl_CheckYItem
assert pc() == $079B12
pullpc


Link_TransformMoosh:
{
  PHB : PHK : PLB
  LDA.b $1B : BEQ ++
    %ErrorBeep()
    JMP .done
  ++
  LDA.w !CurrentMask : CMP.b #$07 : BNE +
    JSL PlayerTransform
    JSL ResetToLinkGraphics
    PLB : RTL
  +
  LDA.b #$07 : STA.w !CurrentMask
  LDA.b #$33 : STA $BC
  JSL PlayerTransform
  JSL Palette_ArmorAndGloves
  .done
  PLB
  RTL
}

; =========================================================

; Modifies the value of the Y register before it indexes the table
; LinkOAM_AnimationStepDataOffsets
; This is used to change the animation during 0x0A (Using Quake Medallion)
DekuLink_SpinOrRecoil:
{
  LDA.w DekuFloating : BEQ .spin
    LDA.w !CurrentMask : CMP.b #$07 : BNE .not_moosh
if defined("FORM_ABILITIES_DEFINED")
      JML Moosh_SelectAirPose|$800000
else
      LDY.b #$1C
      JML Moosh_SelectHoverFrame
endif
    .not_moosh
    CMP.b #$01 : BNE .recoil
      ; Elevate airborne Deku Link to OBJ Priority 3 on overworld ($1B == 0)
      ; so body + petals render above high-priority BG1 bog water (SW $A8/$A9).
      LDA.b $1B : BNE .prio_done
        LDA.b $65 : ORA.b #$30 : STA.b $65
      .prio_done
      ; Dropped freefall ($03) removes overhead wings and shows startled recoil pose ($05).
      LDA.w DekuFloating : CMP.b #$03 : BEQ .recoil
        JSL DekuWings_DrawHoverOam
        ; Sync 0D Carrying leg-kick step [0, 1, 0, 4] with DekuWings_DrawHoverOam carry_dy.
        LDA.w DekuFloating : CMP.b #$02 : BEQ .carry_steady
          LDA.b FallTimer : CMP.b #$20 : BCC .carry_fast
            LDA.b $1A : LSR #3 : BRA .carry_step
          .carry_fast
          LDA.b $1A : LSR #2
          .carry_step
          AND.b #$03 : TAX
          LDA.l .carry_steps, X
          BRA .have_step
        .carry_steady
        LDA.b #$00
        .have_step
        STA.b $02
        LDY.b #$0D ; Carrying (arms raised gripping flower stalks)
        JML $0DA435
    .recoil
    STZ.b $02
    LDY.b #$05 ; Recoil (startled freefall or fallback)
    JML $0DA435
  .spin
  ; Moosh form configuration
  LDY.b #$1B ; Spin and die
  JML $0DA40B

  .carry_steps
    db $00, $01, $00, $04
}

pushpc
; Spin and die, LinkOAM_AnimationStepDataOffsets
org $0DA3FD ; @hook module=Masks
  JML DekuLink_SpinOrRecoil
pullpc

; Based on LinkItem_Quake.allow_quake
PrepareQuakeSpell:
{
  LDA.b #$0A : STA.b $5D ; Set Link to the hover state
  LDA.b #$00 : STA.b $3D ; Clear the animation timer

  LDA #$00 : STA.w $031C ; Clear the spin animation gfx
  STZ.w $031D ; Clear the spin animation step
  STZ.w $0324 ; Prevent multiple ancillae from being added
  STZ.b $46 ; Clear the link damage timer

  ; Set low and high of HOPVZ2
  ; Usually used as the hopping speed for diagonal jumps
  LDA.b #$28 : STA.w $0362 : STA.w $0363
  STZ.w $0364 ; Clear Z-coordinate for the jump

  STZ.w DekuFloating ; Clear the hover flag

  RTL
}

HandleMovement:
{
  ; Hover flight speed:
  ;   Gliding ($70=$01) cardinal: ~1.5 px/f (alternating 1/2 px via $1A & 1)
  ;   Gliding diagonal OR dropped freefall ($70=$03): 1 px/axis (1.41 px/f diagonal)
  ; Leaves $031C / $3D untouched so DekuLink_SpinOrRecoil / LinkState_UsingQuake stay clean.
  LDX.b #$00
  LDA.b DekuFloating : CMP.b #$03 : BEQ .mag_done
    LDA.b $F0 : AND.b #$0C : BEQ .cardinal
    LDA.b $F0 : AND.b #$03 : BNE .mag_done
    .cardinal
    LDA.b $1A : AND.b #$01 : TAX
  .mag_done

  LDA.b $F0 : AND.b #$08 : BEQ .not_up
    LDA.w $0B7E : CLC : ADC.w .neg_lo, X : STA.w $0B7E
    LDA.w $0B7F : ADC.b #$FF : STA.w $0B7F
    STZ.w LinkFaceDir
  .not_up
  LDA.b $F0 : AND.b #$04 : BEQ .not_down
    LDA.w $0B7E : CLC : ADC.w .pos_lo, X : STA.w $0B7E
    LDA.w $0B7F : ADC.b #$00 : STA.w $0B7F
    LDA.b #$02 : STA.w LinkFaceDir
  .not_down
  LDA.b $F0 : AND.b #$02 : BEQ .not_left
    LDA.w $0B7C : CLC : ADC.w .neg_lo, X : STA.w $0B7C
    LDA.w $0B7D : ADC.b #$FF : STA.w $0B7D
    LDA.b #$04 : STA.w LinkFaceDir
  .not_left
  LDA.b $F0 : AND.b #$01 : BEQ .not_right
    LDA.w $0B7C : CLC : ADC.w .pos_lo, X : STA.w $0B7C
    LDA.w $0B7D : ADC.b #$00 : STA.w $0B7D
    LDA.b #$06 : STA.w LinkFaceDir
  .not_right
  RTS

  .pos_lo
    db  1,  2
  .neg_lo
    db -1, -2
}

; =========================================================

DekuLink_HoverBasedOnInput:
{
  PHB : PHK : PLB

  ; Cache pre-move 16-bit coordinates for Link_HandleVelocityAndSandDrag ($00..$03) and camera ($3E..$41).
  LDA.b $20 : STA.b $3E : STA.b $00
  LDA.b $22 : STA.b $3F : STA.b $01
  LDA.b $21 : STA.b $40 : STA.b $02
  LDA.b $23 : STA.b $41 : STA.b $03
  STZ.b $2A : STZ.b $2B : STZ.b $6B : STZ.b $48

  JSR HandleMovement
  JSL Link_HandleVelocityAndSandDrag
  STZ.w $0B7C : STZ.w $0B7D : STZ.w $0B7E : STZ.w $0B7F
  ; Recompute 8-bit movement deltas ($30=dY, $31=dX) BEFORE cardinal wall collision!
  LDA.w LinkX : SEC : SBC.b $3F : STA.b $31
  LDA.w LinkY : SEC : SBC.b $3E : STA.b $30
  ; Suppress shallow-water foot splash ripples while hovering airborne.
  STZ.w $0351
  JSL Link_HandleCardinalCollision_Long

  STZ.w $0302
  JSL HandleIndoorCameraAndDoors
  JSL Link_CancelDash

  ; Final post-collision frame delta ($30/$31)
  LDA.w LinkX : SEC : SBC.b $3F : STA.b $31
  LDA.w LinkY : SEC : SBC.b $3E : STA.b $30

  ; Freefall drop mode ($70 == $03): accelerate Z downward until touchdown.
  LDA.b DekuFloating : CMP.b #$03 : BNE .hover_active
    JSR DekuHover_TickDrop
    PLB
    RTL

  .hover_active
  ; Single-tap Y ($F4 bit 6, not held $F0) drops one bomb per tap while hovering (Deku only).
  LDA.w DekuFloating : BEQ .no_bomb_drop
if defined("FORM_ABILITIES_DEFINED")
    LDA.w !CurrentMask : CMP.b #$01 : BNE .no_bomb_drop
endif
    LDA $F4 : AND #%01000000 : BEQ .no_bomb_drop
      LDY.b #$01 : LDA.b #$07 ; ANCILLA 07
      JSL $09811F ; AncillaAdd_Bomb
  .no_bomb_drop

  ; Manual B press ($F0 bit 7) drops out of hover immediately into crisp accelerating gravity fall.
  LDA.b $F0 : AND.b #%10000000 : BNE .trigger_drop

  ; Tick FallTimer ($5C) cleanly with $00 guard (no $00->$FF wrap); leaves new FallTimer in A.
  LDA.b $5C : BEQ .trigger_drop
  DEC A : STA.b $5C : BEQ .trigger_drop

  ; 3-phase Majora's Mask hover height + audio warning:
  ;   Phase 1 ($50..$FE): buoyant glide ($16->$14, -1 px per 64f while Z >= $09)
  ;   Phase 2a ($20..$4F): wilting warning (SFX2.$21 + -1 px per 16f while Z >= $09)
  ;   Phase 2b ($01..$1F): urgent panic cue (SFX2.$21 + -1 px per 8f while Z >= $09)
  CMP.b #$50 : BCC .chk_warn
    AND.b #$3F : BNE .done
    BRA .sink_one
  .chk_warn
  CMP.b #$20 : BCC .warn_urgent
    AND.b #$0F : BNE .done
    BRA .warn_sfx_sink
  .warn_urgent
  AND.b #$07 : BNE .done
  .warn_sfx_sink
  LDA.b #$21 : STA.w $012E
  .sink_one
  LDA.b $24 : CMP.b #$09 : BCC .done
    DEC.b $24
  .done
  PLB
  RTL

  .trigger_drop
  JSR DekuHover_StartDrop
  PLB
  RTL
}

; Transition from hover glide ($70=$01) into fast accelerating Z freefall ($70=$03).
DekuHover_StartDrop:
{
  ; If already grounded or negative Z sentinel ($FFxx), clean up immediately.
  LDA.b $25 : BMI .already_grounded
  LDA.b $24 : BEQ .already_grounded
  CMP.b #$F0 : BCS .already_grounded
    LDA.b #$03 : STA.b DekuFloating
    LDA.b #$02 : STA.b $4D ; vanilla airborne hop/fall flag while Z > 0
    STZ.b $25
    STZ.b $2C
    LDA.b #$E0 : STA.b $29 ; -2.00 px/f initial downward velocity
    LDA.b #$23 : STA.w $012F ; SFX3.$23 release swish
    RTS
  .already_grounded
  JMP DekuHover_CancelCleanup
}

; Per-frame Z gravity step during dropped freefall ($70=$03).
; Integrates 8.8 signed Z ($24:$2C) using 4.4 velocity $29 (-4/f to -$60 = -6.00 px/f).
DekuHover_TickDrop:
{
  LDA.b $25 : BMI .landed
  LDA.b $29 : SEC : SBC.b #$04
  CMP.b #$A0 : BCS .vel_ok
    LDA.b #$A0
  .vel_ok
  STA.b $29
  STA.b $00
  ORA.b #$00 : BPL .vel_pos ; Refresh N flag after CMP #$A0 before testing velocity sign!
    LDA.b #$FF : BRA .vel_hi
  .vel_pos
  LDA.b #$00
  .vel_hi
  STA.b $01
  REP #$20
  LDA.b $00 : ASL #4 : STA.b $00 ; $00/$01 = signed 8.8 Z delta
  SEP #$20
  LDA.b $24 : XBA
  LDA.b $2C
  REP #$20
  CLC : ADC.b $00
  BMI .landed_16
    SEP #$20
    STA.b $2C
    XBA
    STA.b $24
    STZ.b $25
    RTS
  .landed_16
  SEP #$20
  .landed
  ; Touchdown: spawn landing dust puff ($1E) + play landing thud SFX2.$21, then restore control.
  LDY.b #$00 : LDA.b #$1E
  JSL $098FC1 ; AncillaAdd_DashDust_charging
  LDA.b #$21 : STA.w $012E
  ; fall through to DekuHover_CancelCleanup
}

; Shared clean hover termination (called on drop touchdown, grounded B-cancel, and transitions).
; Resets Link state, spin/hover latches, subpixel Z, and restores grounded sentinel ($FF).
DekuHover_CancelCleanup:
{
  ; Reset LinkState to Default; DekuWings_NmiUpload restores $4070/$4170 cleanly.
  JSL Moosh_EndHover
  STZ.b DekuFloating

  STZ.w $0324 : STZ.w $031C : STZ.w $031D
  STZ.b $50 : STZ.b $3D : STZ.b $4D
  STZ.w SprFreeze
  STZ.w $011A : STZ.w $011B : STZ.w $011C : STZ.w $011D

  LDY.b #$00

  LDA.b $3C : BEQ .no_sword_charge
    LDA.b $F0 : AND.b #$80 : TAY
  .no_sword_charge

  STY.b $3A
  STZ.b $5E
  STZ.b $2C
  LDA.b #$FF : STA.b $24 : STA.b $25 : STA.b $29
  RTS
}

DekuLink_CheckForDash:
{
  LDA.w !CurrentMask : CMP.b #$01 : BNE +
    STZ.b $F2
  +
  LDA.b #$00
  STA.b $4F
  RTL
}

DekuLink_SkipPitSlip:
{
  LDA.b $5D : CMP.b #$0A : BEQ .exit
              CMP.b #$05
              RTL
  .exit
  LDA.b #$00
  RTL
}

pushpc

; Underworld pit slip hooks (Horizontal & Vertical)
org $07C729 : JSL DekuLink_SkipPitSlip ; @hook module=Masks name=DekuLink_SkipPitSlip kind=jsl target=DekuLink_SkipPitSlip
org $07BCEE : JSL DekuLink_SkipPitSlip ; @hook module=Masks name=DekuLink_SkipPitSlip kind=jsl target=DekuLink_SkipPitSlip
; Overworld pit slip hooks (Vertical & Horizontal)
org $07BECC ; @hook module=Masks name=DekuLink_SkipPitSlip_OwV kind=jsl target=DekuLink_SkipPitSlip
  assert read4($07BECC) == $05C95DA5, "Expected OW vertical pit slip check at $07BECC"
  JSL DekuLink_SkipPitSlip
org $07C903 ; @hook module=Masks name=DekuLink_SkipPitSlip_OwH kind=jsl target=DekuLink_SkipPitSlip
  assert read4($07C903) == $05C95DA5, "Expected OW horizontal pit slip check at $07C903"
  JSL DekuLink_SkipPitSlip

org $088399 : dw Ancilla0E_MagicBubble

org $08FFDA ; Bank 08 Free space ; @hook module=Masks
  Ancilla0E_MagicBubble:
    JSL Ancilla0E_MagicBubbleLong
    RTS

org $07903F : JSL DekuLink_CheckForDash ; @hook module=Masks name=DekuLink_CheckForDash kind=jsl target=DekuLink_CheckForDash

pullpc

DekuLink_ShootBubbleOrStartHover:
{
  ; If we are standing on a deku flower, do the hover
  LDA.b $71 : BEQ +
    JSL PrepareQuakeSpell
    RTL
  +
  ; Otherwise, shoot the magic bubble
  LDA.b #$0E
  JSL AncillaAdd_MagicBubbleShot
  JSL MagicBubbleSwapDynamicGfx
if defined("FORM_ABILITIES_DEFINED")
  JSL DekuBubble_TriggerCastPose|$800000
endif
  RTL
}

Ancilla_SFX3_Near:
  JSR Ancilla_SFX_Near
  STA.w $012F
  RTS

Ancilla_SFX_Near:
  STA.w $0CF8
  JSL Link_CalculateSFXPan
  ORA.w $0CF8
  RTS

Ancilla_SFX2_Pan:
  JSR Ancilla_SFX_SetPan
  STA.w $012E
  RTS

Ancilla_SFX3_Pan:
  JSR Ancilla_SFX_SetPan
  STA.w $012F
  RTS

Ancilla_SFX_SetPan:
  STA.w $0CF8
  JSL Ancilla_CalculateSFXPan
  ORA.w $0CF8
  RTS

Ancilla_CheckBasicSpriteCollision:
{
  LDY.b #$0F

  .next_sprite
  TYA
  EOR.b $1A
  AND.b #$03

  ORA.w $0F00, Y
  ORA.w $0EF0, Y
  BNE .skip

  LDA.w SprState, Y : CMP.b #$09 : BCC .skip

  LDA.w SprDefl, Y : AND.b #$02 : BNE .sprite_ignores_priority

  LDA.w $0280, X : BNE .skip

  .sprite_ignores_priority
  LDA.w AnciLayer, X : CMP.w $0F20, Y : BNE .skip

  ; ANCILLA 2C
  LDA.w AnciType, X : CMP.b #$2C : BNE .not_somaria_block

  ; SPRITE 1E
  LDA.w $0E20, Y : CMP.b #$1E : BEQ .skip

  ; SPRITE 90
  CMP.b #$90  : BEQ .skip

  .not_somaria_block
  JSR Ancilla_CheckBasicSpriteCollision_Single

  .skip
  DEY
  BPL .next_sprite

  CLC

  RTS
}

; =========================================================

Ancilla_CheckBasicSpriteCollision_Single:
{
  JSR Ancilla_SetupBasicHitBox

  PHY
  PHX

  TYX
  JSL Sprite_SetupHitBoxLong

  PLX
  PLY

  JSL CheckIfHitBoxesOverlap
  BCC .fail

  ; SPRITE 92
  LDA.w $0E20, Y : CMP.b #$92 : BNE .not_king_helma

  LDA.w SprMiscB, Y : CMP.b #$03 : BCC .success

  .not_king_helma
  ; SPRITE 80
  LDA.w $0E20, Y : CMP.b #$80 : BNE .dont_reverse_fire_snake

  LDA.w SprTimerE, Y : BNE .dont_reverse_fire_snake

  LDA.b #$18 : STA.w SprTimerE, Y

  LDA.w SprMiscC, Y : EOR.b #$01 : STA.w SprMiscC, Y

  .dont_reverse_fire_snake
  LDA.w SprBulletproof, Y : BNE .fail

  LDA.w AnciX, X : SEC : SBC.b #$08 : STA.b $04

  LDA.w AnciXH, X : SBC.b #$00 : STA.b $05

  LDA.w AnciY, X : SEC : SBC.b #$08
  PHP

  SEC : SBC.w AnciHeight, X : STA.b $06

  LDA.w AnciYH, X : SBC.b #$00

  PLP
  SBC.b #$00
  STA.b $07

  LDA.b #$50

  PHY
  PHX

  TYX
  JSL Sprite_ProjectSpeedTowardsEntityLong

  PLX
  PLY

  LDA.b $00 : EOR.b #$FF : STA.w SprYRecoil, Y
  LDA.b $01 : EOR.b #$FF : STA.w SprXRecoil, Y

  PHX

  LDA.w AnciType, X

  TYX
  JSL Ancilla_CheckDamageToSprite

  PLX

  .success
  PLA
  PLA

  SEC

  RTS

  .fail
  CLC

  RTS
}

Ancilla_SetupBasicHitBox:
{
  LDA.w AnciX, X : SEC : SBC.b #$08 : STA.b $00
  LDA.w AnciXH, X : SBC.b #$00 : STA.b $08
  LDA.w AnciY, X : SEC : SBC.b #$08
  PHP

  SEC : SBC.w AnciHeight, X : STA.b $01

  LDA.w AnciYH, X : SBC.b #$00

  PLP
  SBC.b #$00 : STA.b $09

  LDA.b #$0F : STA.b $02
  LDA.b #$0F : STA.b $03

  RTS
}

Ancilla_Move_X:
{
  TXA
  CLC
  ADC.b #$0A
  TAX

  JSR Ancilla_Move_Y

  BRL Ancilla_RestoreIndex
}

Ancilla_Move_Y:
{
  LDA.w $0C22, X

  ASL A
  ASL A
  ASL A
  ASL A

  CLC : ADC.w $0C36, X : STA.w $0C36, X

  LDY.b #$00

  LDA.w $0C22, X
  PHP

  LSR A
  LSR A
  LSR A
  LSR A

  PLP
  BPL .other_way

  ORA.b #$F0
  DEY

  .other_way
  ADC.w AnciY, X : STA.w AnciY, X

  TYA
  ADC.w AnciYH, X : STA.w AnciYH, X

  RTS
}

Ancilla_Move_Z:
{
  LDA.w AnciZSpeed, X

  ASL A
  ASL A
  ASL A
  ASL A

  CLC : ADC.w AnciHeightH, X : STA.w AnciHeightH, X

  LDY.b #$00

  LDA.w AnciZSpeed, X
  PHP

  LSR A
  LSR A
  LSR A
  LSR A

  PLP
  BPL .other_way

  ORA.b #$F0
  DEY

  .other_way
  ADC.w AnciHeight, X : STA.w AnciHeight, X

  RTS
}

Ancilla_Killa:
  PLA
  PLA
  STZ.w AnciType, X
  RTS

Ancilla_BoundsCheck:
{
  LDY.w AnciLayer, X
  LDA.w .data, Y : STA.b $04
  LDY.w AnciOamBuf, X
  LDA.w AnciX, X : SEC : SBC.b $E2 : CMP.b #$F4 : BCS Ancilla_Killa
    STA.b $00

  LDA.w AnciY, X : SEC : SBC.b $E8 : CMP.b #$F0 : BCS Ancilla_Killa
    STA.b $01
    RTS

  .data
    db $20, $10
}

; =========================================================

print pc
AncillaAdd_MagicBubbleShot:
{
  LDY.b #$03
  STA.b $00

  JSL Ancilla_CheckForAvailableSlot : BPL .free_slot
    LDA.b $00 : CMP.b #$01 : BEQ .no_refund_magic
      LDX.b #$02
      JSL Refund_Magic
    .no_refund_magic
    BRL .exit_a
  .free_slot
  INY #4 ; Increment ancilla slot, due to 0x1E
  PHB
  PHK
  PLB

  PHX

  LDA.b $00 : CMP.b #$01 : BEQ .no_sfx
    PHY
    LDA.b #$05
    JSR Ancilla_SFX3_Near
    PLY
  .no_sfx
  LDA.b $00 : STA.w AnciType, Y

  TAX

  ; LDA.w AncillaObjectAllocation, X : STA.w AnciOAMNbr, Y
  LDA.b #$0C : STA.w AnciOAMNbr, Y
  LDA.b #$03 : STA.w AnciTimerA, Y
  LDA.b #$00 : STA.w AnciMiscB, Y : STA.w AnciMiscC, Y
  STA.w $0280, Y : STA.w $028A, Y
  LDA.b $2F : LSR A : STA.w AnciMiscD, Y

  TAX
  PHY : PHX
  TYX
  JSL Ancilla_CheckInitialTile_A
  PLX : PLY

  BCS .disperse_on_spawn


  LDA.w $0022 : CLC : ADC.w .init_check_offset_x_low, X : STA.w AnciX, Y
  LDA.w $0023 : ADC.w .init_check_offset_x_high, X : STA.w AnciXH, Y
  LDA.w $0020 : CLC : ADC.w .init_check_offset_y_low, X : STA.w AnciY, Y
  LDA.w $0021 : ADC.w .init_check_offset_y_high, X : STA.w AnciYH, Y

  ; ANCILLA 01
  LDA.w AnciType, Y : CMP.b #$01 : BEQ .is_somaria_bullet
    LDA.w .flame_speed_x, X : STA.w AnciYSpeed, Y
    LDA.w .flame_speed_y, X

    BRA .speed_set
  .is_somaria_bullet
  LDA.l $7EF359
  DEC A
  DEC A

  ASL A
  ASL A

  STA.b $0F

  TXA : CLC : ADC.b $0F : TAX

  LDA.w SomariaBulletSpeedX, X : STA.w AnciYSpeed, Y
  LDA.w SomariaBulletSpeedY, X


  .speed_set
  STA.w AnciXSpeed, Y

  LDA.w $00EE : STA.w AnciLayer, Y
  LDA.w $0476 : STA.w AnciMiscJ, Y

  PLX
  PLB

  .exit_a
  RTL

  .disperse_on_spawn
  ; ANCILLA 01
  LDA.w AnciType, Y : CMP.b #$01 : BNE .not_bullet

    LDA.b #$04 ; ANCILLA 04
    STA.w AnciType, Y

    LDA.b #$07 : STA.w AnciTimerA, Y
    LDA.b #$10 : STA.w AnciOAMNbr, Y

    BRA .exit_b


  .not_bullet
  LDA.b #$01 : STA.w AnciMiscB, Y
  LDA.b #$1F : STA.w AnciTimerA, Y
  LDA.b #$08 : STA.w AnciOAMNbr, Y

  ; SFX2.2A
  LDA.b #$2A : JSR Ancilla_SFX2_Pan

  .exit_b
  PLX
  PLB

  RTL

  .init_check_offset_x_low
    db   0,   0,  -8,  16

  .init_check_offset_x_high
    db   0,   0,  -1,   0

  .init_check_offset_y_low
    db  -8,  16,   3,   3

  .init_check_offset_y_high
    db  -1,   0,   0,   0

  .flame_speed_x
    db   0,   0, -64,  64

  .flame_speed_y
    db -64,  64,   0
}

; =========================================================

Ancilla0E_MagicBubbleLong:
{
  PHP
  PHB
  PHK : PLB
  JSR Ancilla_MagicBubbleShot
  PLB
  PLP
  RTL
}

Ancilla_MagicBubbleShot:
{
  LDA.w AnciMiscB, X : BEQ MagicBubbleShot_Moving

  JMP.w MagicBubbleShot_Halted

  #MagicBubbleShot_Moving:
  LDA.b $11 : BNE .draw

  STZ.w $0385, X

  JSR Ancilla_Move_X
  JSR Ancilla_Move_Y

  JSL Ancilla_CheckSpriteCollision_long
  BCS .collision

  ; -------------------------------------------------------

  LDA.w AnciMiscD, X : ORA.b #$08 : STA.w AnciMiscD, X

  JSL Ancilla_CheckTileCollision_long
  PHP

  LDA.w $03E4, X : STA.w $0385, X

  PLP
  BCS .collision

  LDA.w AnciMiscD, X : ORA.b #$0C : STA.w AnciMiscD, X
  LDA.w $028A, X : STA.b $74

  JSL Ancilla_CheckTileCollision_long
  PHP

  LDA.b $74 : STA.w $028A, X

  PLP
  BCC .no_collision

  .collision
  INC.w AnciMiscB, X

  LDA.b #$1F : STA.w AnciTimerA, X
  LDA.b #$08 : STA.w AnciOAMNbr, X

  LDA.b #$2A ; SFX3.2A
  JSR Ancilla_SFX3_Pan

  ; ---------------------------------------------------------

  .no_collision
  INC.w AnciMiscC, X

  LDA.w AnciMiscD, X : AND.b #$F3 : STA.w AnciMiscD, X
    LDA.w $0385, X : STA.w $0333
    AND.b #$F0 : CMP.b #$C0 : BEQ .torch
      LDA.w $03E4, X : STA.w $0333
      AND.b #$F0 : CMP.b #$C0 : BNE .draw

  .torch
  ; PHX
  ; JSL Underworld_LightTorch
  ; PLX

  ; ---------------------------------------------------------

  .draw
  JSR AncillaDraw_MagicBubbleShot

  RTS
}

; =========================================================

AncillaDraw_MagicBubbleShot:
{
  JSR Ancilla_BoundsCheck

  LDA.w $0280, X
  BEQ .default_priority
    LDA.b #$30
    TSB.b $04
  .default_priority
  LDA.w AnciMiscC, X : AND.b #$0C : STA.b $02

  PHX

  LDX.b #$02
  LDY.b #$00

  .next_object
  STX.b $03

  TXA
  ORA.b $02
  TAX

  LDA.b $00 : CLC : ADC.w .offset_x, X : STA.b ($90), Y
  LDA.b $01 : CLC : ADC.w .offset_y, X : INY : STA.b ($90), Y

  LDX.b $03
  LDA.w .char, X : INY : STA.b ($90), Y

  ; Palette
  LDA.b $04 : ORA.b #$0A : INY : STA.b ($90), Y

  PHY

  TYA
  LSR A
  LSR A
  TAY

  LDA.b #$00 : STA.b ($92), Y

  PLY
  INY

  DEX
  BPL .next_object

  PLX

  RTS

  .offset_x
    db   7,   0,   8,   0
    db   8,   4,   0,   0
    db   2,   8,   0,   0
    db   1,   4,   9,   0

  .offset_y
    db   1,   4,   9,   0
    db   7,   0,   8,   0
    db   8,   4,   0,   0
    db   2,   8,   0,   0

  .char
    db $8D, $9D, $9C
}

#SomariaBulletSpeedX:
  db   0,   0, -40,  40
  db   0,   0, -48,  48
  db   0,   0, -64,  64

#SomariaBulletSpeedY:
  db -40,  40,   0,   0
  db -48,  48,   0,   0
  db -64,  64,   0,   0

; =========================================================

MagicBubbleShot_Dissipate:
{
  LDA.w AnciType, X

  STZ.w AnciType, X

  ; ANCILLA 2F
  CMP.b #$2F : BEQ .no_burn
    ; OW 40
    LDA.b $8A : CMP.b #$40 : BNE .no_burn
      ; TILETYPE 43
      LDA.w $03E4, X : CMP.b #$43 : BNE .no_burn
        ; PHX
        ; JSL FireRodShot_BecomeSkullWoodsFire
        ; PLX
  .no_burn
  JSL RestoreCaneBlockHammerGfx
  RTS
}


Ancilla_RestoreIndex:
{
  LDX.w $0FA0

  RTS
}

; =========================================================

MagicBubbleShot_Halted:
{
  JSR Ancilla_CheckBasicSpriteCollision
  JSR Ancilla_BoundsCheck

  INC.w $02C3 ; block anim step
  LDA.w $02C3 : CMP.b #$02 : BNE +
    STZ.w $02C3
  +

  LDY.b #$00
  LDA.w AnciTimerA, X : BEQ MagicBubbleShot_Dissipate

  LSR A
  LSR A
  LSR A
  BEQ .dying

  TAX

  LDA.b $00
  STA.b ($90), Y

  LDA.b $01
  INY
  STA.b ($90), Y

  LDA.w .char-1, X
  INY
  STA.b ($90), Y

  LDA.b #$0A : ORA.b $04 : INY : STA.b ($90), Y

  LDA.b #$02 : STA.b ($92)

  BRL Ancilla_RestoreIndex

  .dying
  TYA
  STA.b ($92), Y

  INY
  STA.b ($92), Y

  DEY

  LDA.b $00 : STA.b ($90), Y

  CLC : ADC.b #$08
  LDY.b #$04 : STA.b ($90), Y

  LDA.b $01 : CLC : ADC.b #$FD
  LDY.b #$01 : STA.b ($90), Y

  LDY.b #$05 : STA.b ($90), Y

  ; Character
  LDA.b #$A4 : LDY.b #$02 : STA.b ($90), Y

  INC A
  LDY.b #$06
  STA.b ($90), Y

  ; Palette
  LDA.b #$0A : ORA.b $04 : LDY.b #$03 : STA.b ($90), Y

  LDY.b #$07
  STA.b ($90), Y

  RTS

  .char
  ; db $A2, $A0, $8E
  db $0C, $0C, $0C
}

DekuLink_CancelBeforeTransition:
{
  LDA.w DekuFloating : BEQ +
    PHY
    JSR DekuHover_CancelCleanup
    PLY
  +
  STZ.b $27
  STZ.b $28
  RTL
}

pushpc
org $07F452 ; @hook module=Masks
  JSL DekuLink_CancelBeforeTransition
pullpc

MagicBubbleGfx:
  incbin "gfx/magic_bubble.bin"

MagicBubbleSwapDynamicGfx:
{
  PHX
  PHP

  REP #$30

  LDX #$01BE
  --
  LDA.l MagicBubbleGfx, X : STA.l $7EA480, X
  DEX : DEX
  BPL --

  PLP
  PLX
  RTL
}

pushpc

; Magic Bubble Ancilla damage class
org $06EC8C : db $01

; =========================================================

LinkOAM_SetEquipmentVRAMOffsets = $0DABE6
LinkOAM_DrawShadow = $0DA857

org $0DA780
LinkOAM_DrawShield:
{
  REP #$30
  JSL LinkOAM_CheckForDrawShield

  NOP #3
  BEQ .no_shield
    LDA.l $7EF35A : AND.w #$00FF : BEQ .no_shield
      JSR LinkOAM_SetEquipmentVRAMOffsets
      BCC .shield_continue
  .no_shield
  BRL LinkOAM_DrawShadow

  .shield_continue
}
assert pc() <= $0DA79C

; Hide sword while deku hover
org $0DA5EA
  CMP.w #$0009

pullpc

; Only Human ($00) and GBC Link ($06) draw a passive Shield
LinkOAM_CheckForDrawShield:
{
  LDA.w !CurrentMask : AND.w #$00FF : BEQ .chk_equip
  CMP.w #$0006 : BEQ .chk_equip
  .no_shield
  LDA.w #$0000
  RTL
  .chk_equip
  JSL HeavySword_Active : BCS .no_shield  ; heavy sword: no shield draw
if !DISABLE_ITEMS == 0
  JSL FeatherFlip_IsActive : BCS .no_shield ; Roc's Feather flip: hide shield
  JSL TapRoll_IsActive     : BCS .no_shield ; Minish Cap tap-roll: hide shield
  JSL RocsCape_IsActive    : BCS .no_shield ; Roc's Cape glide: hide shield
endif
  .shield
  LDA.w #$0001
  RTL
}

pushpc

; LinkItem_Mirror world check ($07A94F): vanilla bytes. The mirror warps only
; Eon Abyss -> Kalyxo. The old all-pendants two-way override is removed
; (scawful 2026-12-06: "stupid restriction incorrect leave them as normal").
org $07A94F : LDA.b $8A : AND.b #$40 ; @hook module=Masks name=MirrorWorldCheckVanilla kind=patch
assert pc() == $07A953

pullpc

CheckNewRButtonPress:
{
  ; F6 is the NEW input from the current frame
  ; For the AXLR buttons
  ; $1A is a timer which increases every frame the game is not lagging
  LDA $F6 : BIT #$10 : BEQ .fail
    LDA $1A : AND #$0F : BEQ .fail
      SEC
      RTL
  .fail
  CLC
  RTL
}

pushpc
org $07800F ; @hook module=Masks name=LinkMain_FrameHook kind=jsl target=LinkMain_FrameHook expected_m=16 expected_exit_m=8
; usdasm/bank_07.asm:Link_Main ($07800F-$078013). M=16, DBR=$07; the inherited
; index width is preserved. Replaces SEP #$20 / STZ $0FC1, replayed by the helper. Single owner of this
; site: other per-frame Link work must chain from LinkMain_FrameHook.
  JSL LinkMain_FrameHook|$800000
  NOP
assert pc() == $078014
pullpc

; Link_Main reaches this once per frame before Link_ControlHandler, including
; the CapePoof and other no-control frames. Preserve full A/X/Y/DBR and
; precisely the flags after the displaced SEP.
LinkMain_FrameHook:
{
  %a8()
  STZ.w $0FC1
  PHP
  %m16()
  PHA : PHX : PHY : PHB
  %m8()
if defined("TAIL_POND_WITCHES_DEFINED")
  JSL TailPond_RestoreForm|$800000
endif
  ; Universal anti-stuck DekuFloating guard: if damage, ledge-hop, or a transition
  ; exited LinkState $0A outside DekuHover_CancelCleanup, clear DekuFloating cleanly.
  LDA.b DekuFloating : BEQ +
  LDA.b $5D : CMP.b #$0A : BEQ +
    STZ.b DekuFloating
  +
  JSL MinishPortal_Maintain|$800000
  JSL Origins_PlatformFrame|$800000
if defined("MINISH_WARPS_DEFINED")
  JSL MinishWarp_Tick|$800000
endif
if !ENABLE_HORSE_FORM == 1
  JSL HorseForm_FrameTick|$800000
endif
if !ENABLE_BETA1_TEMP_UNLOCKS == 1 ; [BETA1_TEMP_REMOVE_FOR_1_0]
  JSL Beta1_TempUnlocks_Tick|$800000 ; [BETA1_TEMP_REMOVE_FOR_1_0]
endif ; [BETA1_TEMP_REMOVE_FOR_1_0]
if !ENABLE_ACT1_REDROCK_GATE == 1 ; [ACT1_REDROCK_GATE_REMOVE]
  JSL RedRockGate_FrameTick|$800000 ; [ACT1_REDROCK_GATE_REMOVE]
endif ; [ACT1_REDROCK_GATE_REMOVE]
if defined("KORL_MOUNT_DEFINED")
  JSL KORL_FrameTick|$800000
endif
  JSL D7Galleon_OverworldTick|$800000
if defined("LYRA_SEA_QUESTS_DEFINED")
  JSL LyraQuests_FrameTick|$800000
endif
if defined("COURAGE_GATE_DEFINED")
  JSL CourageGate_FrameTick|$800000
  JSL GaroValleyGate_FrameTick|$800000
endif
  JSL GaroMask_FrameTick|$800000
if defined("EXTRA_MASKS_DEFINED")
  JSL ExtraMasks_FrameTick|$800000
endif
if defined("FORM_ABILITIES_DEFINED")
  JSL FormAbilities_FrameTick|$800000
endif
if defined("MERMAID_FORM_DEFINED")
  JSL Mermaid_Maintain|$800000
endif
if defined("OCARINA_SONGS_ENGINE_INCLUDED")
  JSL Ocarina_FrameTick_Long|$800000
endif
if defined("WARDROBE_DEFINED")
  JSL Wardrobe_CheckRoomTrigger|$800000
endif
if !DISABLE_ITEMS == 0
  JSL GustJar_FrameTick|$800000
  JSL FeatherFlip_FrameTick|$800000
  JSL TapRoll_FrameTick|$800000
if defined("COL21_ITEMS_DEFINED")
  JSL Col21Items_FrameTick|$800000
endif
if defined("MIRROR_SHIELD_LIGHT_DEFINED")
  JSL MirrorLight_FrameTick|$800000
endif
endif
  JSL DekuStick_Main|$800000
if defined("CONSUMABLE_HARVEST_DEFINED")
  JSL ConsumableHarvest_FrameTick|$800000
endif
if defined("MAPLE_EVENT_NMI_DEFINED")
  JSL MapleEvent_FrameTick|$800000
endif
if defined("CUTSCENE_DIRECTOR_DEFINED")
  JSL CsDir_FrameTick|$800000
  JSL CineFx_FrameTick|$800000 ; hit-stop $0FC1 + flash colour math, after layer effects
endif
  PLB
  %m16()
  PLY : PLX : PLA
  PLP
  RTL
}

; =========================================================
; Minish portal, automatic. User steering 2026-10-18 changes the earlier
; stand-still dwell to walk-on activation with leave-tile rearming.
; Called from LinkState_CheckForMinishForm (tile $64 handler, 8-bit A/X/Y).
; The tile handler can run several times in one frame (one call per touching
; detection point), so contact is handled once per frame ($1A).
; $80 is latched contact. LinkMain_FrameHook advances it before collision.
; A partial Tile16 (only one quadrant is $64) misses some probes, so absence
; is counted only after the whole 16x16 under Link has no $64 quadrant.
; Four eligible frames off that cell rearm the latch. Pauses and action
; states freeze the count; GBC state $17 remains eligible.
; No new WRAM. The cell is re-read from Link's position.

MinishPortal_Maintain:
{
  ; Preserve Origins stepping stones ($60..$66) cleanly.
  LDA.w MinishPortalTimer : AND.b #$F0 : CMP.b #$60 : BEQ .ordinary
  LDA.l MinishHop_State : BEQ .chk_legacy_40
    JSL MinishHop_Maintain|$800000
    RTL
  .chk_legacy_40
  LDA.w MinishPortalTimer : AND.b #$E0 : CMP.b #$40 : BNE .ordinary
    JSL MinishPot_AdvanceHop|$800000
    RTL
  .ordinary
  ; CapePoof freezes input, but vanilla finish-up still applies velocity.
  ; The old stand-still trigger hid this. Cancel motion throughout our poof;
  ; the collision caller can rewrite direction after the initial toggle.
  LDA.w MinishPortalTimer : BPL .sample
  LDA.w $02E1 : BEQ .sample
    JSR MinishPortal_StopMotion
    RTL
  .sample
if defined("SPECIAL_OVERWORLD_SHRINE_BEACH")
  ; The beach pot has a walkable rim. Its native $64 collision starts the
  ; hop; free walking never needs a directional search for a nearby portal.
  LDA.b $1B : BNE .check_actions
  LDA.b $8A : CMP.b #$91 : BNE .check_actions
  LDA.w MinishPortalTimer : BEQ .exit
  .check_actions
endif
  JSR MinishPortal_CanAct : BCC .exit
  LDA.w MinishPortalTimer : BPL .try_pre_probe
  ; An older save state can contain the former $FF latch. Keep it latched.
  CMP.b #$FF : BNE .count_absence
    LDA.b #$80 : STA.w MinishPortalTimer
  .count_absence
  LDA.b $1B : BEQ .outdoors_absence
    JSL MinishPot_StillOnPot|$800000 : BCS .still_here
    BRA .age
  .outdoors_absence
  JSR MinishPortal_StillOnPortal : BCS .still_here
  JSL MinishHop_StillNearTarget|$800000 : BCS .still_here
  .age
  INC.w MinishPortalTimer
  LDA.w MinishPortalTimer : CMP.b #$84 : BCC .exit
    STZ.w MinishPortalTimer
    JSL MinishHop_ClearLatchTarget|$800000
  .exit
  RTL
  .still_here
    LDA.b #$80 : STA.w MinishPortalTimer
    RTL
  .try_pre_probe
  LDA.w MinishPortalTimer : BNE .exit
    JSL MinishHop_ProbePreCollision|$800000
    RTL
}

MinishPortal_GetTileType = $00882E

; Carry set when the probed 16x16 is Minish-passable, or indoors.
; Rejects any water/pit/ledge quadrant and single-corner mixed solids such as
; Abyss $330 (three $02 + one $65) while allowing Lost Woods tree edges
; ($0033 / $0069 = 2x$65 + 2x$02) and Toadstool Woods bridge endpoints
; ($041F / $0113 = 2x$65 + 2x$48). The solid half of a 2x2 edge still blocks
; natively via TileBehavior_StandardCollision.
; JSL from LinkState_CheckMinishTile. Entry/exit M=16 X=16. Restores $00-$07.
MinishTile_AllQuadrants:
{
  LDA.b $1B : AND.w #$00FF : BNE .yes
  LDA.b $00 : PHA
  LDA.b $02 : PHA
  LDA.b $04 : PHA
  LDA.b $06 : PHA
  ; Mask to the 16x16 origin (top-left quadrant) so ORA #$0008 / #$0001 in
  ; MinishPortal_ReadQuadrant probes all four distinct quadrants even when
  ; the caller hit a right or bottom quadrant first.
  LDA 7,s : AND.w #$FFF0 : STA.b $04
  LDA 5,s : AND.w #$FFFE : STA.b $06
  PHX : PHY
  LDY.w #$0000
  LDX.w #$0003
  .next
    JSR MinishPortal_ReadQuadrant
    CMP.w #$0065 : BEQ .walk_ok
    CMP.w #$0048 : BEQ .walk_ok
    CMP.w #$0000 : BEQ .walk_ok
    CMP.w #$0001 : BEQ .solid_ok
    CMP.w #$0002 : BNE .no
    BRA .solid_ok
  .walk_ok
    INY
  .solid_ok
    DEX : BPL .next
  CPY.w #$0002 : BCC .no
  PLY : PLX
  PLA : STA.b $06
  PLA : STA.b $04
  PLA : STA.b $02
  PLA : STA.b $00
  .yes
  SEC
  RTL
  .no
  PLY : PLX
  PLA : STA.b $06
  PLA : STA.b $04
  PLA : STA.b $02
  PLA : STA.b $00
  CLC
  RTL
}

; Pass-through Minish wall ($65) tactile cue: while Minish Link ($05) actively
; squeezes through a same-room $65 seam (d-pad held), emit periodic soft leaf/
; brush rustle SFX (SFX2.$1F) + subtle rustle particle without moving the camera.
; Entry/Exit: M=16, X=16 (called from LinkState_CheckMinishTile). Preserves A/X/Y/P.
MinishTile_PassThroughCue:
{
  PHP
  SEP #$30
  PHA : PHX : PHY
  LDA.l $7E02B2 : CMP.b #$05 : BNE .done      ; Minish form only (not Moosh $07)
  LDA.b $F0 : AND.b #$0F : BEQ .done          ; only when walking/pushing through
  LDA.b $1A : AND.b #$0F : BNE .done          ; throttle to every 16 frames
    LDA.b #$1F : STA.l $7E012E                ; SFX2.$1F soft bush/leaf rustle
    LDY.b #$04 : LDA.b #$26                   ; A = ancilla $26 sparkle, Y = last slot
    JSL $0993C2                               ; subtle leaf/dust rustle particle
  .done
  PLY : PLX : PLA
  PLP
  RTL
}

; Carry set when the 16x16 under Link's body still contains a $64 quadrant.
; Indoors returns clear (dungeon Minish is the room tag, not this tile).
; Entry/exit M=8. Clobbers A. Preserves X/Y via the caller's frame hook.
MinishPortal_StillOnPortal:
{
  LDA.b $1B : BNE .no
  PHP
  REP #$30
  LDA.b $00 : PHA
  LDA.b $02 : PHA
  LDA.b $04 : PHA
  LDA.b $06 : PHA
  LDA.b $20 : CLC : ADC.w #$0010 : AND.w #$FFF0 : STA.b $04
  LDA.b $22 : CLC : ADC.w #$0008 : AND.w #$FFF0 : LSR : LSR : LSR : STA.b $06
  LDX.w #$0003
  .next
    JSR MinishPortal_ReadQuadrant
    CMP.w #$0064 : BEQ .yes
    DEX : BPL .next
  PLA : STA.b $06
  PLA : STA.b $04
  PLA : STA.b $02
  PLA : STA.b $00
  PLP
  .no
  CLC
  RTS
  .yes
  PLA : STA.b $06
  PLA : STA.b $04
  PLA : STA.b $02
  PLA : STA.b $00
  PLP
  SEC
  RTS
}

; In: X = quadrant, $04 = Y pixels, $06 = X/8. Out: A = type, M=16, X/Y/$04/$06 kept.
MinishPortal_ReadQuadrant:
{
  PHX : PHY
  LDA.b $06 : PHA          ; Overworld_GetTileTypeAtLocation ($00882E) clobbers DP $06
  LDA.b $04 : STA.b $00
  LDA.b $06 : STA.b $02
  TXA : AND.w #$0001 : BEQ .no_x
    LDA.b $02 : ORA.w #$0001 : STA.b $02
  .no_x
  TXA : AND.w #$0002 : BEQ .no_y
    LDA.b $00 : ORA.w #$0008 : STA.b $00
  .no_y
  PHB
  PEA.w $0000 : PLB : PLB
  JSL MinishPortal_GetTileType
  PLB
  REP #$30
  AND.w #$00FF
  STA.b $00                ; preserve tile type across $06 restore
  PLA : STA.b $06
  LDA.b $00
  PLY : PLX
  RTS
}

MinishPortal_Tick:
{
  PHX : PHY
  ; False-positive guard: $8A == $90 (Zora arch) & $8A == $AD (Kydrog ship) reuse Tile8 0x01D.
  LDA.b $1B : BNE .legacy_contact
  LDA.b $8A
  CMP.b #$90 : BEQ .exit
  CMP.b #$AD : BEQ .exit
  LDA.l MinishHop_State : BNE .exit
  JSR MinishPortal_CanAct : BCC .exit
  LDA.b $1A : CMP.w MinishPortalFrame : BEQ .exit
  STA.w MinishPortalFrame

  LDA.w !CurrentMask : BEQ .ow_contact
  CMP.b #$05 : BEQ .ow_contact           ; Minish: grow
  CMP.b #$06 : BNE .exit                 ; GBC: shrink; other forms do nothing
  .ow_contact
  LDA.w MinishPortalTimer : BMI .refresh
    JSL MinishHop_QueueOWFromTick
    BRA .exit

  .legacy_contact
  JSR MinishPortal_CanAct : BCC .exit
  LDA.b $1A : CMP.w MinishPortalFrame : BEQ .exit
  STA.w MinishPortalFrame

  LDA.w !CurrentMask : BEQ .contact
  CMP.b #$05 : BEQ .contact              ; Minish: grow
  CMP.b #$06 : BNE .exit                 ; GBC: shrink; other forms do nothing
  .contact
  LDA.w MinishPortalTimer : BMI .refresh
    LDA.b #$80 : STA.w MinishPortalTimer
    JSR MinishPortal_Toggle
    BRA .exit
  .refresh
  LDA.b #$80 : STA.w MinishPortalTimer
  .exit
  PLY : PLX
  RTL
}

; Carry set only while normal gameplay can sample the portal. The frame hook
; and collision callback share this guard so freezes cannot look like leaving.
; A/X/Y=8; DBR is a WRAM-mirrored bank. Clobbers only A and flags.
MinishPortal_CanAct:
{
  LDA.l GameState : BEQ .no
  LDA.b $10 : CMP.b #$07 : BEQ .module_ok
  CMP.b #$09 : BEQ .module_ok
  CMP.b #$0B : BNE .no
  .module_ok
  LDA.b $11 : ORA.b $6C : ORA.b $46 : ORA.b $4D : BNE .no
  LDA.w $0FFC : ORA.w $02E4 : ORA.w $02E1 : BNE .no
  LDA.w $0301 : ORA.w $037A : ORA.w $0308 : BNE .no
  LDA.w $0376 : ORA.w $0377 : BNE .no
  ; GBC Link (the Abyss form before the Moon Pearl) walks in the permabunny
  ; state $17. Preserve access to the Origins portal before the Pearl.
  LDA.b $5D : BEQ .state_ok
  CMP.b #$17 : BNE .no
  .state_ok
  LDA.b $3C : BNE .no
  SEC : RTS
  .no
  CLC : RTS
}

; Clear movement intent, velocity and last-frame deltas, not subpixel position.
MinishPortal_StopMotion:
{
  STZ.b $67 : STZ.b $26
  STZ.b $27 : STZ.b $28
  STZ.b $30 : STZ.b $31
  RTS
}

; Shrink (Link or GBC Link) or grow (Minish) with the transform poof.
; Keeps $00-$0F: the tile detection that called us still uses them for the
; next detection points, and the palette loader writes $00-$02.
MinishPortal_Toggle:
{
  LDX.b #$0F
  .save
    LDA.b $00, X : PHA
  DEX : BPL .save
  JSL PlayerTransform
  JSR MinishPortal_StopMotion
  LDA.w !CurrentMask : CMP.b #$05 : BEQ .grow
    LDA.b #$05 : STA.w !CurrentMask
    JSL Palette_ArmorAndGloves           ; $BC = $39, Link's own palette
    BRA .restore
  .grow
  JSL ResetToLinkGraphics                ; Link, or GBC Link in the Dark World
  .restore
  SEP #$30
  LDX.b #$00
  .load
    PLA : STA.b $00, X
  INX : CPX.b #$10 : BNE .load
  RTS
}

; Long wrappers for Shrine of Origins Bank $62 modules.
MinishPortal_CanAct_Long:
  JSR MinishPortal_CanAct : RTL
MinishPortal_StopMotion_Long:
  JSR MinishPortal_StopMotion : RTL
MinishPortal_Toggle_Long:
  JSR MinishPortal_Toggle : RTL

CheckNewLButtonPress:
{
  ; L button is bit 5 ($20) of $F6
  LDA $F6 : BIT #$20 : BEQ .fail
    LDA $1A : AND #$0F : BEQ .fail
      SEC
      RTL
  .fail
  CLC
  RTL
}

  incsrc "Masks/horse_mounted_bow.asm"

if !ENABLE_D8_FARORE_GRAPHICS == 1
assert pc() <= $3A9800, "Mask routines reached D8 Farore graphics support"
endif
assert pc() <= $3AA000, "Mask routines reached the ice block code allocation"
print "End of mask_routines.asm          ", pc

; LinkOAM_DrawShield _0DA780
