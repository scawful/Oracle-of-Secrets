; Sealed-wall decor objects for kit rooms (Bank $73 OOSO slice; $45 and $2C
; are full). Included by Dungeons/Objects/expanded_objects.asm before its
; bank-end marker.
;
; Objects $FE7/$FE8 (4x3, N/S) and $FE9/$FEA (3x4, W/E) draw the bombable
; door's own tile data ($281E/$2AE0/$2D2A/$2F2A). In a room of an opted-in kit
; they draw a window of the kit's Sealed_* DFR1 stamp instead, so they match
; the kit's bombable door. Opted in: D2 Tail Palace (sync style $90). Every
; other room keeps the vanilla draw; add a kit's style only after its rooms
; are seen.

!SealedDecor_Style = $0090
!SealedDecor_On = 0
if defined("WALLSEL_GFX")
  if !WALLSEL_GFX == 1
    !SealedDecor_On = 1
  endif
endif

if !SealedDecor_On == 1
pushpc
assert read1($0199E6) == $A9 && read2($0199E7) == $0004 && read1($0199E9) == $4C && read2($0199EA) == $8D80
assert read1($0199EC) == $A9 && read2($0199ED) == $0003 && read1($0199EF) == $4C && read2($0199F0) == $97F0
assert read1($018D9D) == $60
org $0199E6 ; @hook module=Dungeons name=EstateDoor_SealedDecorNS kind=jml target=EstateDoor_SealedDecorNS expected_m=16 expected_x=16 protected_size=6
  JML EstateDoor_SealedDecorNS : NOP #2
org $0199EC ; @hook module=Dungeons name=EstateDoor_SealedDecorWE kind=jml target=EstateDoor_SealedDecorWE expected_m=16 expected_x=16 protected_size=6
  JML EstateDoor_SealedDecorWE : NOP #2
pullpc

; Entry: M=16, X=16, X = object data offset, Y = tilemap offset, rows at
; [$BF]/[$CB]/[$D7]/[$DA] (the vanilla routine's targets).
; Exit: RTS through bank $01 (the object loop JSR'd the vanilla entry).
EstateDoor_SealedDecorNS:
  PHY : PHX : LDA.w #$0000 : PHA : BRA EstateDoor_SealedDecor
EstateDoor_SealedDecorWE:
  PHY : PHX : LDA.w #$0002 : PHA
EstateDoor_SealedDecor:
{
  ; Stack: $01 shape (0 N/S, 2 W/E), $03 data offset, $05 tilemap offset.
  LDA.l $7EF3CA : AND.w #$00FF : CMP.w #$0040 : BNE + : JMP .vanilla : +
  SEP #$30
  JSL WallSel_GetSyncStyle
  REP #$30
  AND.w #$00FF : CMP.w #!SealedDecor_Style : BEQ + : JMP .vanilla : +
  LDX.w #$0000
.scan
  pushns : namespace off
  LDA.l WallSel_DoorFrameStyleTable,X
  pullns
  AND.w #$00FF : BNE + : JMP .vanilla : +
  CMP.w #!SealedDecor_Style : BEQ .entry
  TXA : CLC : ADC.w #13 : TAX : BRA .scan
.entry
  PHB
  ; Stack: $01 DB, $02 shape, $04 data offset, $06 tilemap offset.
  pushns : namespace off
  SEP #$20
  LDA.l WallSel_DoorFrameStyleTable+3,X : PHA : PLB
  REP #$20
  LDA.l WallSel_DoorFrameStyleTable+1,X : TAY
  pullns
.lookup
  LDA.w $0000,Y : CMP.w #$FFFF : BNE + : JMP .vanilla_plb : +
  CMP $04,S : BEQ .found
  INY #4 : BRA .lookup
.found
  ; First stamp word of the 4x3 / 3x4 window: N rows 0-2 cols 1-4, S rows 1-3
  ; cols 1-4 (6-word rows); W rows 1-4 cols 0-2, E rows 1-4 cols 1-3 (4-word rows).
  LDA $04,S
  CMP.w #$281E : BNE + : LDA.w #2 : BRA .start
+ CMP.w #$2AE0 : BNE + : LDA.w #14 : BRA .start
+ CMP.w #$2D2A : BNE + : LDA.w #8 : BRA .start
+ CMP.w #$2F2A : BEQ + : JMP .vanilla_plb
+ LDA.w #10
.start
  CLC : ADC.w $0002,Y : TAX
  LDA $06,S : TAY
  LDA $02,S : BNE .we
  LDA.w #4 : STA.b $0E
.ns_col
  LDA.w $0000,X : CMP.w #$FFFF : BEQ + : STA.b [$BF],Y
+ LDA.w $000C,X : CMP.w #$FFFF : BEQ + : STA.b [$CB],Y
+ LDA.w $0018,X : CMP.w #$FFFF : BEQ + : STA.b [$D7],Y
+ INX #2 : INY #2
  DEC.b $0E : BNE .ns_col
  BRA .done
.we
  LDA.w #3 : STA.b $0E
.we_col
  LDA.w $0000,X : CMP.w #$FFFF : BEQ + : STA.b [$BF],Y
+ LDA.w $0008,X : CMP.w #$FFFF : BEQ + : STA.b [$CB],Y
+ LDA.w $0010,X : CMP.w #$FFFF : BEQ + : STA.b [$D7],Y
+ LDA.w $0018,X : CMP.w #$FFFF : BEQ + : STA.b [$DA],Y
+ INX #2 : INY #2
  DEC.b $0E : BNE .we_col
.done
  PLB : PLA : PLA : PLA
  JML $018D9D                      ; RTS in bank $01
.vanilla_plb
  PLB
.vanilla
  PLA : BNE .vanilla_we
  PLX : PLY : LDA.w #$0004 : JML $0199E9
.vanilla_we
  PLX : PLY : LDA.w #$0003 : JML $0199EF
}
endif
