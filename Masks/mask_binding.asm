; Independent mask binding. Included in bank $3A.
; $0202 remains the normal item. $0303 is the effective action for vanilla
; Link_HandleYItem, and $0304 retains vanilla in-flight action bookkeeping.
; All entry points use 8-bit A/X/Y unless documented otherwise.

; Return a validated binding (1-9), or 0. Keep X/Y. No unowned activation.
MaskBinding_Get:
{
  PHX
  LDA.l BoundMask : BEQ .none
  CMP.b #$06 : BEQ .garo
if defined("EXTRA_MASKS_DEFINED")
  BCC .legacy
  CMP.b #$0A : BCS .none
  JSL ExtraMasks_BindingGet|$800000
  PLX : CMP.b #$00 : RTL
.legacy
else
  BCS .none
endif
  DEC : TAX
  LDA.l .ownership, X : TAX
  LDA.l $7EF300, X : BEQ .none
  LDA.l BoundMask
  PLX : CMP.b #$00 : RTL
  .garo
  ; This is a new save byte: only the defined owned value enables the form.
  LDA.l GaroMaskOwned : CMP.b #$01 : BNE .none
  LDA.b #$06 : PLX : CMP.b #$00 : RTL
  .none
  LDA.b #$00 : PLX : CMP.b #$00 : RTL
  .ownership
  db $49, $47, $58, $48, $52
}

; Page-3 selection/marker value in the legacy mask-item ID range.
MaskBinding_SelectedItem:
{
  JSL MaskBinding_Get : BEQ .done
  CMP.b #$06 : BNE +
  LDA.b #$1E : RTL
  +
  CLC : ADC.b #$12
  .done
  RTL
}

; Old saves can have a mask in $0202. Preserve it as the R binding and
; choose the first owned normal item (or none). Never index beyond a table.
MaskBinding_MigrateSelection:
{
  PHX : PHY
if !DISABLE_ITEMS == 0
  ; The separate supply is an old-save byte. Keep valid counts, including
  ; empty, and discard invalid data without granting ammunition or ownership.
  LDA.l BombchuAmmo : CMP.b #!BOMBCHU_AMMO_MAX+1 : BCC .ammo_valid
  LDA.b #$00 : STA.l BombchuAmmo
  .ammo_valid
endif
  LDA.w $0202 : CMP.b #$1E : BNE +
  LDA.b #$06 : STA.l BoundMask
  BRA .choose
  +
  LDA.w $0202 : CMP.b #$13 : BCC .done
  CMP.b #Menu_ItemIndex_End-Menu_ItemIndex : BCS .choose
  CMP.b #$18 : BCS .done
  SEC : SBC.b #$12 : STA.l BoundMask
  .choose
  LDX.b #$01
  .scan
  LDA.l ItemBindingSavedVersion : CMP.b #$01 : BNE +
  TXA : CMP.l ItemBindingSavedX : BEQ .next
  +
  CPX.b #$1E : BEQ .next
  CPX.b #$13 : BCC .check
  CPX.b #$18 : BCC .next
  .check
  TXA : DEC : TAX
  LDA.l Menu_AddressLong, X : TAY
  INX
  PHX : CPX.b #$1F : TYX : BCS .sram_f4
  LDA.l $7EF300, X : BRA .got_val
  .sram_f4
  LDA.l $7EF400, X
  .got_val
  PLX
  ; New independent ownership bytes may contain garbage in old saves.
  ; Match the menu/use checks: only exact 1 owns Byrna/Bombchu/Switch Hook.
  CPX.b #$1B : BCC .ordinary
  CMP.b #$01 : BEQ .found
  BRA .next
  .ordinary
  CMP.b #$00 : BNE .found
  .next
  INX : CPX.b #Menu_ItemIndex_End-Menu_ItemIndex : BCC .scan
  LDX.b #$00
  .found
  STX.w $0202
  .done
  PLY : PLX : RTL
}

; Equal-sized replacement for the wolf/flute dispatch test in bank $07.
; Z set means Ocarina. Active Wolf ($03) and Moosh ($07) never open Ocarina.
MaskBinding_IsOcarina:
{
  LDA.w !CurrentMask : CMP.b #$03 : BEQ .not_ocarina
  CMP.b #$07 : BNE .item
  .not_ocarina
  LDA.b #$01 : RTL
  .item
  LDA.w $0202 : CMP.b #$0D : RTL
}

MaskBinding_Tick:
{
  PHX : PHY
if !DISABLE_ITEMS == 0
  ; Shared gameplay tick; each tool owns its context/ownership guards.
  JSL Bombchu_Tick
  JSL SwitchHook_Tick
endif
  JSL GaroMask_Tick
if defined("EXTRA_MASKS_DEFINED")
  JSL ExtraMasks_YActionTick|$800000
endif
  JSL MaskBinding_MigrateSelection
  ; Consume R centrally so no item handler sees the same transform press.
  ; Hookshot/Goldstar slot separation is a separate integration prerequisite.
  ; Ignore activation during a doorway, cutscene or in-flight item.
  LDA.b $F6 : AND.b #$10 : BNE +
  JMP .route
  +
  LDA.b #$10 : TRB.b $F6
if defined("TAIL_POND_WITCHES_DEFINED")
  LDA.l DekuVillageQuestFlags : BIT.b #!DekuVillage_Cursed : BEQ +
  JMP .route
  +
endif
  LDA.b $6C : BEQ +
  JMP .route
  +
  LDA.w $0FFC : BEQ +
  JMP .route
  +
  LDA.b $5D : BEQ +
  JMP .route
  +                ; no unmasking while swimming/hovering
  LDA.b $3C : BEQ +
  JMP .route
  +                ; sword action
  LDA.b $3A : AND.b #$40 : BEQ +
  JMP .route
  +
  LDA.w $0301 : ORA.w $037A : BEQ +
  JMP .route
  +
  LDA.w !ZoraDiving : BEQ +
  JMP .route
  +
  LDA.b $46 : BEQ +
  JMP .route
  +
  LDA.w !CurrentMask : BEQ .as_link
  CMP.b #$06 : BEQ .as_link
if defined("MERMAID_FORM_DEFINED")
  CMP.b #$0E : BEQ .as_link
endif
  CMP.b #$08 : BEQ .take_off
  CMP.b #$07 : BEQ .take_off
if !ENABLE_HORSE_FORM == 1
  CMP.b #$09 : BNE +
    LDA.l Horse_State : BEQ .horse_chk_game
      BRL .consume_y
    .horse_chk_game
    LDA.l HorseGame_State : BEQ .horse_dismount
      BRL .consume_y
    .horse_dismount
    JSL HorseForm_Dismount
    BRL .consume_y
  +
endif
if defined("EXTRA_MASKS_DEFINED")
  CMP.b #$0B : BCC .chk_blocked
  CMP.b #$0E : BCC .take_off
.chk_blocked
endif
  CMP.b #$05 : BCS .blocked            ; Minish stays blocked
  ; An active form comes off first, regardless of the newly selected binding.
  .take_off
  JSL PlayerTransform
  JSL ResetToLinkGraphics
  BRA .consume_y

  .as_link
  LDA.b $55 : BEQ .put_on
  JSL StoneMask_TakeOff
  BRA .consume_y

  .put_on
  JSL MaskBinding_Get : BEQ .route
  CMP.b #$05 : BEQ .stone
  CMP.b #$06 : BNE +
  JSL PlayerTransform
  LDA.b #$08 : STA.w !CurrentMask
  JSL Palette_ArmorAndGloves
  BRA .consume_y
  +
if defined("EXTRA_MASKS_DEFINED")
  CMP.b #$07 : BCC .put_legacy
  CLC : ADC.b #$04                      ; 7->$0B Goron, 8->$0C Frog, 9->$0D Fierce Deity
  PHA
  JSL PlayerTransform
  PLA : STA.w !CurrentMask
  JSL Palette_ArmorAndGloves
  BRA .consume_y
.put_legacy
endif
  PHA
  JSL PlayerTransform
  PLA : STA.w !CurrentMask : TAX
  LDA.l .graphics-1, X : STA.b $BC
  JSL Palette_ArmorAndGloves
  BRA .consume_y

  .stone
  ; An inactive cape timer is not serviced while another item is routed.
  ; Clear that dormant delay on explicit activation, then let vanilla Cape
  ; validate magic, spawn effects and start its active timers.
  STZ.w $02E2
  LDA.b #$40 : TSB.b $F4
  LDA.b #$13 : JMP .set_action

  .blocked
  ; Preserve M3 recovery: a pre-existing cape can always be removed,
  ; even if another transition put Link into Minish or Moosh.
  LDA.b $55 : BEQ +
  JSL StoneMask_TakeOff
  BRA .consume_y
  +
  JSL MaskBinding_Get : BEQ .route
  %ErrorBeep()
  .consume_y
  ; R+Y changes form once; it must not also fire the newly exposed item.
  LDA.b #$40 : TRB.b $F4
  JSL ItemBindings_ConsumeX             ; R+X must not fire an owned X item
  JSL HUD_RefreshLong                   ; always refresh Y/X HUD box on R transform

  .route
  LDA.w !CurrentMask : BNE + : BRL .base_form : +
  CMP.b #$06 : BNE + : BRL .base_form : +
if defined("MERMAID_FORM_DEFINED")
  CMP.b #$0E : BNE + : BRL .base_form : +
endif
  CMP.b #$08 : BNE + : BRL .no_item : + ; Garo's Y ability is handled above
if defined("EXTRA_MASKS_DEFINED")
  CMP.b #$0B : BNE + : BRL .no_item : + ; Goron owns Y (Goron Roll & Spikes)
  CMP.b #$0C : BNE + : BRL .no_item : + ; Frog owns Y (Tongue Lash)
  CMP.b #$0D : BNE +                    ; Fierce Deity owns Y (Tempest); X routes Roc's Feather
    JSL ItemBindings_Route : BCC .fd_no_item
    BRL .set_action
  .fd_no_item
    BRL .no_item
  +
endif
  CMP.b #$07 : BNE .after_moosh_y
    ; Moosh uses Y for instant flutter takeoff and never routes Y/X items (e.g. Ocarina).
    LDA.b $5D : BNE .moosh_done
    LDA.b $F4 : AND.b #$40 : BEQ .moosh_done
      LDA.b #$40 : TRB.b $F4
if defined("FORM_ABILITIES_DEFINED")
      JSL Moosh_StartFlutter|$800000
else
      JSL PrepareQuakeSpell
endif
    .moosh_done
    BRL .no_item
  .after_moosh_y
if !ENABLE_HORSE_FORM == 1
  ; Mounted bow only: supports Bow on Y ($0202=$01) and Bow on X via ItemBindings_Route.
  CMP.b #$09 : BNE .after_horse_y
    LDA.l $7EF3CC : BNE .horse_no_item      ; follower owns $4200/$4220
    LDA.l $7EF340 : BEQ .horse_no_item
    if defined("SLINGSHOT_BOW_FLAGS_DEFINED")
      LDA.l SlingshotBowFlags : BEQ +
      BIT.b #!FullBow_Owned : BEQ .horse_no_item
    +
    endif
    LDA.l $7EF377 : BNE +
    LDA.l ItemBindingButton : BEQ .horse_no_item
  + JSL ItemBindings_Route : BCS .set_action
    LDA.w $0202 : CMP.b #$01 : BNE .horse_no_item
    LDA.b #$03 : BRA .set_action
  .horse_no_item
    BRL .no_item
  .after_horse_y
endif
if defined("FORM_ABILITIES_DEFINED")
  CMP.b #$01 : BCC .after_form_x
  CMP.b #$05 : BCS .after_form_x
    JSL FormAbilities_HandleXButton|$800000
    LDA.w !CurrentMask ; preserve A for TAIL_POND_WITCHES / JABU_WATER / .actions lookup
  .after_form_x
endif
if defined("TAIL_POND_WITCHES_DEFINED")
  CMP.b #$01 : BNE .normal_route
  LDA.l DekuVillageQuestFlags : BIT.b #!DekuVillage_Cursed : BEQ .deku_action
  JSL TailPond_CursedYAction : BCS .set_action ; Ocarina / Magic Powder
.deku_action
  LDA.b #$01
.normal_route
endif
if defined("JABU_WATER_DEFINED")
  CMP.b #$02 : BNE .not_jabu_zora
    JSL JabuWater_IsJabuRoom : BCC .not_jabu_zora
    JSL JabuWater_IsSwitchHookSelected : BCS .regular
  .not_jabu_zora
endif
  CMP.b #$05 : BCS .regular            ; preserve automatic Minish
  TAX
  LDA.l .actions-1, X : BRA .set_action
  .base_form
  LDA.b $55 : BEQ .regular
  LDA.b #$13 : BRA .set_action          ; Stone remains an effective Cape
  .regular
  JSL ItemBindings_Route : BCS .set_action
  LDX.w $0202 : CPX.b #Menu_ItemIndex_End-Menu_ItemIndex : BCS .no_item
if !DISABLE_ITEMS == 0
  LDA.w !CurrentMask : CMP.b #$05 : BNE .regular_lookup
    TXA : JSL ItemBindings_IsMinishAllowed_Long : BCC .no_item
  .regular_lookup
endif
  LDA.l Menu_ItemIndex, X : BRA .set_action
  .no_item
  LDA.b #$00
  .set_action
  CMP.w $0303 : BEQ .done
  STA.w $0303
  JSL HUD_RefreshLong
  .done
  PLY : PLX
  ; Restore the displaced LDA $3C / BEQ contract at $079B0E.
  LDA.b $3C : BNE .sword
  LDA.b #$09
  .sword
  RTL

  .actions
  db $11, $0F, $08, $10
  .graphics
  db $35, $36, $38, $37
}
