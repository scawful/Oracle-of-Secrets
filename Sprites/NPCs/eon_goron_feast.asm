!LupoRole_Greatblade = $01
!LupoRole_Cook       = $02
!LupoRole_Chief      = $03

; Called by $5E Eon Goron prep and talk (M/X=8, sprite slot in X).
; Match placed camp actors by their full world position in both game phases.
; The north-peak Greatblade rule applies to all its existing placements.
EonGoron_LupoRole:
{
  LDA.b $1B : BNE .ordinary
  LDA.w SprYH,X : CMP.b #$07 : BCC .blade
  BEQ .cook_row
  CMP.b #$08 : BNE .ordinary
  LDA.w SprY,X  : CMP.b #$80 : BNE .ordinary
  LDA.w SprXH,X : CMP.b #$0D : BNE .ordinary
  LDA.w SprX,X  : CMP.b #$50 : BNE .ordinary
  LDA.b #!LupoRole_Chief : RTL       ; parent $5E tile (21,40)
.cook_row
  LDA.w SprY,X  : CMP.b #$D0 : BNE .ordinary
  LDA.w SprXH,X : CMP.b #$0C : BNE .ordinary
  LDA.w SprX,X  : CMP.b #$C0 : BNE .ordinary
  LDA.b #!LupoRole_Cook : RTL        ; parent $5E tile (12,29)
.blade
  LDA.b #!LupoRole_Greatblade : RTL
.ordinary
  LDA.b #$00 : RTL
}

EonGoron_FeastCook:
{
  LDA.l EonGoronQuest : BMI .thanked
  LDA.l Crystals : AND.b #!Crystal_D6_GoronMines : BEQ .waiting
  LDA.l RockMeat : BEQ .empty
  CMP.b #$05 : BCC .short
  LDY.b #$02 : LDA.b #$26 : JSL Sprite_ShowSolicitedMessage
  BCC .done
  LDA.b #$00 : STA.l RockMeat      ; the feast takes the whole bag once
  LDA.l EonGoronQuest : ORA.b #$80 : STA.l EonGoronQuest
.done
  RTS
.waiting
  LDY.b #$01 : LDA.b #$B1 : BRA .show    ; Rock Meat needs the Power Glove
.empty
  LDY.b #$02 : LDA.b #$25 : BRA .show
.short
  LDY.b #$01 : LDA.b #$E0 : BRA .show    ; bring Rock Meat offerings
.thanked
  LDY.b #$01 : LDA.b #$E1                ; acknowledge the offerings
.show
  JSL Sprite_ShowSolicitedMessage
  RTS
}

EonGoron_FeastChief:
{
  LDA.l Gloves : CMP.b #$02 : BCS .thanked
  LDA.l EonGoronQuest : BPL .waiting
  LDA.l Crystals : AND.b #!Crystal_D6_GoronMines : BEQ .waiting
  LDA.l $7EF3C9 : AND.b #$20 : BEQ .waiting
  LDA.l SwordSlotFlags : AND.b #!SwordSlot_HeavyOwned : BEQ .waiting
  LDA.w SprMiscE,X : BNE .receive
  LDY.b #$01 : LDA.b #$E1 : JSL Sprite_ShowSolicitedMessage
  BCC .done
  INC.w SprMiscE,X                  ; give on next active frame after speech
.done
  RTS
.receive
  STZ.w SprMiscE,X : STZ.w $02E9
  LDY.b #$1C : PHX : JSL Link_ReceiveItem : PLX
  RTS
.waiting
  LDY.b #$01 : LDA.b #$B0 : BRA .show
.thanked
  LDY.b #$01 : LDA.b #$E1
.show
  JSL Sprite_ShowSolicitedMessage
  RTS
}
