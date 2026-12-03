; Beach Cave Table Rock. Native $DD segments enter with 16-bit A/X/Y,
; DBR=$00 and X indexing RoomDrawObjectData. Preserve the native row advance.
pushpc
assert read4($0193FF) == $0E85B2A5, "Table Rock entry changed"
org $0193FF
  JML BeachCave_TableRockSegment
assert pc() == $019403
pullpc

BeachCave_TableRockSegment:
  LDA.b $B2 : STA.b $0E
  LDA.l $7EF3CA : AND.w #$00FF : BNE .ordinary
  LDA.b $A0 : CMP.w #$00FD : BEQ .rock
  CMP.w #$00FE : BNE .ordinary
.rock
  ; Row 4 low holds these six shades. Keep every native char, priority and flip.
  LDA.w $9B52,X : AND.w #$FBFF : STA.b [$BF],Y
.middle
  LDA.w $9B54,X : AND.w #$FBFF : STA.b [$C2],Y
  LDA.w $9B56,X : AND.w #$FBFF : STA.b [$C5],Y
  INY #4
  DEC.b $0E : BNE .middle
  LDA.w $9B58,X : AND.w #$FBFF : STA.b [$C2],Y
  JML $01941F
.ordinary
  JML $019403
