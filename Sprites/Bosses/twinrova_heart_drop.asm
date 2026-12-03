; The native $CE heart inherits the dying sprite's position plus 16px in Y.
; On $AC's south edge an orbiting sprite can die inside the wall. Use the
; crystal dais when the landing would fall on or beyond the south wall.
; @abi m8x8 -- Y = allocated heart slot, DB = $09, $02/$03 = death Y.
Twinrova_PlaceHeart:
{
  REP #$20
  LDA.b $A0 : CMP.w #$00AC : BNE .native
  LDA.b $02 : CLC : ADC.w #$0010
  CMP.w #$15D8 : BCC .native       ; solid wall at room y=472
  SEP #$20
  LDA.b #$78 : STA.w SprX, Y
  LDA.b #$19 : STA.w SprXH, Y      ; room x=376
  LDA.b #$88 : STA.w SprY, Y
  LDA.b #$15 : STA.w SprYH, Y      ; room y=392
  JML $09EE95                      ; native RTS
.native
  SEP #$20
  LDA.b $02 : CLC : ADC.b #$10
  JML $09EE8B                      ; store Y low, then propagate carry
}

pushpc
assert read1($008000) == $00 || read4($09EE86) == $691802A5, "Native $CE heart Y offset moved"
assert read1($008000) == $00 || read1($09EE8A) == $10, "Native $CE heart Y offset changed"
org $09EE86 ; @hook module=Sprites name=Twinrova_PlaceHeart kind=jml target=Twinrova_PlaceHeart expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=5
  JML Twinrova_PlaceHeart
  NOP
  assert pc() == $09EE8B
pullpc
