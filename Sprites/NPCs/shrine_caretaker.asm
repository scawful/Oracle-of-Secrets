; The elder ($16) awards the Moon Pearl in $00F7 and redeems the Seal in $011A.
; Vanilla has already drawn the elder and checked sprite activity here.
; Placed in Bank $62 low half ($628000..$62BFFF); inherits Bank $05's WRAM-mirrored DBR.
pushpc
assert read4($05F0DB) == $1EF4F322, "Elder barrier call moved"
assert read4($05F1DC) == $4A4A1AA5, "Elder animation entry moved"

org $05F0DB ; @hook module=Sprites name=ShrineCaretaker_Elder kind=jml target=ShrineCaretaker_Elder expected_m=8 expected_x=8
  JML ShrineCaretaker_Elder
assert pc() == $05F0DF
if defined("WAYWARD_WRAM_DEFINED")
assert read4($05F23A) == $068502A9, "Elder draw entry moved"
org $05F23A ; @hook module=Sprites name=ChurchCast_Draw kind=jml target=ChurchCast_Draw expected_m=8 expected_x=8
  JML ChurchCast_Draw
endif
pullpc

ShrineCaretaker_Elder:
{
  ; Preserve the stock barrier's input registers and carry on the shared path.
  PHP : PHA
  LDA.b INDOORS : BEQ .vanilla
  LDA.b ROOMH : BEQ .low_room
  CMP.b #$01 : BNE .vanilla
  LDA.b ROOM : CMP.b #$1A : BEQ .custom
  BRA .vanilla
.low_room
  LDA.b ROOM : CMP.b #$F7 : BEQ .custom
.vanilla
  PLA : PLP
  JSL Sprite_BehaveAsBarrier
  JML $05F0DF ; Original elder dialogue dispatcher.

.custom
  PLA : PLP
  JSL Sprite_BehaveAsBarrier
  LDA.b JOY1B_NEW : BPL .animate
  JSL Sprite_CheckDamageToPlayerSameLayer : BCC .animate
  JSL CheckIfLinkIsBusy : BCS .animate

  ; Same direction mapping as the native solicited conversation helper.
  JSL Sprite_DirectionToFacePlayer
  PHX : TYX
  LDA.l ShrineCaretaker_Facing, X
  PLX
  CMP.b DIR : BNE .animate

  LDA.b ROOMH : BNE .church
  LDA.l MoonPearl : BNE .animate
  LDY.b #$1F  ; Moon Pearl receipt and message.
  BRA .give

.church
  LDA.l TradingQuestStep : CMP.b #!TradeStep_SecretsSeal : BNE .animate
  ; The otherwise chestless chapel uses chest flag 1. Underworld_SaveRoomData
  ; shifts live $0402 right four bits: $0100 live becomes $0010 in SRAM.
  LDA.w $0403 : AND.b #$01 : BNE .animate
  LDA.l ChurchRoomFlags : AND.b #!Church_SealRedeemed : BNE .animate
  PHX
  LDX.b #$03
.find_slot
  LDA.l Bottle1,X : BEQ .has_slot
  DEX : BPL .find_slot
  PLX : BRA .animate
.has_slot
  PLX
  LDA.b #$01 : TSB.w $0403
  LDA.l ChurchRoomFlags : ORA.b #!Church_SealRedeemed : STA.l ChurchRoomFlags
  LDY.b #$16  ; Empty bottle: the native receipt picks the inventory slot.
.give
  STZ.w $02E9
  PHX : JSL Link_ReceiveItem : PLX
.animate
  JML $05F1DC ; Elder_Animate returns via the original sprite wrapper.
}

ShrineCaretaker_Facing:
  db $04, $06, $00, $02

if defined("WAYWARD_WRAM_DEFINED")
ChurchCast_Gfx:
  incbin "Data/graphics/npcs/church_cast.4bpp"
  assert pc()-ChurchCast_Gfx == $0400, "Church needs eight 16x16 tiles"
  fillbyte $00 : fill $0400 ; unused half of a standard Slot 1 pack
endif
