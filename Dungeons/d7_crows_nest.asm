; =========================================================
; D7 crow's-nest lookout cue (room $0D5 gunwale)
;
; First visit to the north lookout pad in $D5 shows Farore's trapped-ship
; line ($00BF) once, then sets !D7Gal_CrowsNest. Called from ShipC3_FrameTick.
; Code lives in Bank $62 high half (after Ship C3 handler).
; =========================================================

!D7_CROWS_ROOM     = $00D5
!D7_CROWS_MSG      = $00BF   ; Farore Trapped Sign (already in ROM)
!D7_CROWS_Y_MAX    = $60     ; north stub / statue pad

pushpc
org $62C700 ; @manifest-org-bank=$62
; Entry: M/X arbitrary; preserves caller P. Called every underworld tags tick.
D7CrowsNest_FrameTick:
{
  PHP
  SEP #$30
  LDA.b $1B : BEQ .out
  LDA.b $A0 : CMP.b #!D7_CROWS_ROOM : BNE .out
  LDA.b $A1 : BNE .out
  LDA.l D7GalleonFlags : AND.b #!D7Gal_CrowsNest : BNE .out
  LDA.b $11 : ORA.b $14 : BNE .out
  LDA.b $20 : CMP.b #!D7_CROWS_Y_MAX : BCS .out
  ; Rooms are 512 px tall at a multiple of $200: $21 bit 0 set = south half
  ; (the lower cabin), so only the north half's pad counts.
  LDA.b $21 : AND.b #$01 : BNE .out
  ; ...and only the east half ($23 bit 0): the statue alcove. The west deck
  ; strip by the bookshelf also reaches Y < $60 and is not the lookout.
  LDA.b $23 : AND.b #$01 : BEQ .out
  LDA.l D7GalleonFlags : ORA.b #!D7Gal_CrowsNest : STA.l D7GalleonFlags
  LDA.b #!D7_CROWS_MSG : LDY.b #!D7_CROWS_MSG>>8
  JSL $05E219 ; Sprite_ShowMessageUnconditional
  .out
  PLP
  RTL
}
assert pc() <= $62C800, "D7 crow-nest cue overflowed WSR3 Bank $62 slice"
pullpc
