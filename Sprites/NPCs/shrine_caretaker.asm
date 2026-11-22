; Room $00F7 uses the existing elder ($16) to give the Moon Pearl.
; Vanilla has already drawn the elder and checked sprite activity here.
; Placed in Bank $62 low half ($628000..$62BFFF); inherits Bank $05's WRAM-mirrored DBR.
pushpc
assert read4($05F0DB) == $1EF4F322, "Elder barrier call moved"
assert read4($05F1DC) == $4A4A1AA5, "Elder animation entry moved"

org $05F0DB ; @hook module=Sprites name=ShrineCaretaker_Elder kind=jml target=ShrineCaretaker_Elder expected_m=8 expected_x=8
  JML ShrineCaretaker_Elder
assert pc() == $05F0DF
pullpc

ShrineCaretaker_Elder:
{
  ; Preserve the stock barrier's input registers and carry on the shared path.
  PHP : PHA
  LDA.b INDOORS : BEQ .vanilla
  LDA.b ROOMH : BNE .vanilla
  LDA.b ROOM : CMP.b #$F7 : BNE .vanilla
  PLA : PLP
  JSL Sprite_BehaveAsBarrier

  LDA.l MoonPearl : BNE .animate
  LDA.b JOY1B_NEW : BPL .animate
  JSL Sprite_CheckDamageToPlayerSameLayer : BCC .animate
  JSL CheckIfLinkIsBusy : BCS .animate

  ; Same direction mapping as the native solicited conversation helper.
  JSL Sprite_DirectionToFacePlayer
  PHX : TYX
  LDA.l ShrineCaretaker_Facing, X
  PLX
  CMP.b DIR : BNE .animate

  STZ.w $02E9 ; Receive from a person, with the usual held-item pose.
  LDY.b #$1F  ; Moon Pearl receipt and message.
  PHX : JSL Link_ReceiveItem : PLX

.animate
  JML $05F1DC ; Elder_Animate returns via the original sprite wrapper.

.vanilla
  PLA : PLP
  JSL Sprite_BehaveAsBarrier
  JML $05F0DF ; Original elder dialogue dispatcher.
}

ShrineCaretaker_Facing:
  db $04, $06, $00, $02
