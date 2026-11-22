; Goron Mines' retaining walls leave one additional Tile8 sill at these doors.
; Preserve the native persistent slot, key handling, registers and flags.

assert read4($01BEAF) == $7F20419F, "$98 closed door attribute stamp moved"
assert read4($01BEB3) == $7F20819F, "$98 closed door attribute stamp moved"

pushpc
org $01BEAF ; @hook module=Dungeons name=D6HubGate_StampContact kind=jml target=D6HubGate_StampContact expected_m=16 expected_x=16
  JML D6HubGate_StampContact
  NOP #4
assert pc() == $01BEB7
pullpc

; A = doubled $F0+slot attribute; X = door tile offset. The $98 north
; key door occupies persistent slot 2 and contact is one row farther in.
D6HubGate_StampContact:
{
  STA.l $7F2041,X
  STA.l $7F2081,X
  PHP
  CPX.w #$010E : BNE .resume
  CMP.w #$F2F2 : BNE .resume
  PHA
  LDA.b $A0 : CMP.w #$0098 : BNE .restore
  PLA
  STA.l $7F20C1,X
  BRA .resume

.restore
  PLA
.resume
  PLP
  JML $01BEB7
}

assert read4($01BF47) == $7F20419F, "Open south door attribute stamp moved"
pushpc
org $01BF47 ; @hook module=Dungeons name=D6HubGate_OpenSouthSill kind=jsl target=D6HubGate_OpenSouthSill expected_m=16 expected_x=16
  JSL D6HubGate_OpenSouthSill
assert pc() == $01BF4B
pullpc

; Extend the open stamp to the inward row of the $88 entrance sill and
; the two interior south sills in $98.
D6HubGate_OpenSouthSill:
{
  STA.l $7F2041,X
  PHP
  CMP.w #$8080 : BNE .return
  CPX.w #$0E8E : BEQ .hub
  CPX.w #$068E : BEQ .enclosure
  CPX.w #$06AE : BNE .return
.enclosure
  PHA
  LDA.b $A0 : CMP.w #$0098 : BRA .room_check
.hub
  PHA
  LDA.b $A0 : CMP.w #$0088
.room_check
  BNE .restore
  PLA
  STA.l $7F2001,X
  BRA .return
.restore
  PLA
.return
  PLP
  RTL
}

; Preserve the normal room-table scan. The $88 shaft has no fall target.
; The $98 floor drop to $B9 opens when the player has the Hammer.
; M/X are both 16-bit at both native continuations.
D6HubGate_PitRule:
{
  LDA.b $A0
  CMP.w #$0088 : BEQ .damage
  CMP.w #$0098 : BNE .scan
  LDA.l $7EF34B : AND.w #$00FF : BEQ .loading_hall_reset
  LDA.b $A0
.scan
  LDX.w #(RoomsWithPitDamage_Ext_end-RoomsWithPitDamage_Ext)-2
  JML $0794AA

.loading_hall_reset
  ; Returning by cart can set the native recovery point on the rail.
  ; Recover on the lower-west apron and preserve its source quadrant.
  LDA.l $7EC184 : AND.w #$01FF : CMP.w #$0138 : BCC .damage
  LDA.l $7EC186 : AND.w #$01FF : CMP.w #$0068 : BCS .damage
  LDA.l $7EC186 : AND.w #$FE00 : ORA.w #$0090 : STA.l $7EC186
  LDA.l $7EC184 : AND.w #$FE00 : ORA.w #$0178 : STA.l $7EC184
.damage
  JML $079502
}
