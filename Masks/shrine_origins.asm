; Room $05 leads through a Minish-size hole to the Shrine's Pearl chamber ($F7).
; Room $F7 is single-plane, with its playable space in the SE quadrant.
; All coordinates below are Link's top-left position, not feet/tile origin.
; Placed in Bank $62 low half ($628000..$62BFFF); entry points switch DBR=$00.

pushpc
assert read4($0287C5) == $01C2FD22, "underworld room-tag call moved"
org $0287C5 ; @hook module=Masks name=Origins_RoomTags kind=jsl target=Origins_RoomTags expected_m=8 expected_x=8
  JSL Origins_RoomTags
assert pc() == $0287C9

; Native receipt $1F has written the Pearl before reaching this hook.
assert read4($098642) == $02D01FC0 && read2($098646) == $5664, "Pearl receipt hook moved"
org $098642 ; @hook module=Masks name=ShrinePearl_Receipt kind=jsl target=ShrinePearl_Receipt expected_m=8 expected_x=8
  JSL ShrinePearl_Receipt
  NOP #2
assert pc() == $098648
pullpc

ShrinePearl_Receipt:
{
  CPY.b #$1F : BNE .fast_done
  PHB : PEA.w $0000 : PLB : PLB
  PHP : SEP #$30
  STZ.b $56                          ; original Pearl receipt behavior
  LDA.b $1B : BEQ .done
  LDA.b $A1 : BNE .done
  LDA.b RoomIndex : CMP.b #$F7 : BNE .done
  LDA.w !CurrentMask : CMP.b #$05 : BNE .done
  LDA.l MoonPearl : BEQ .done
  LDA.l SavedWorld : BEQ .done
  STZ.w $02E0                        ; clear native bunny state, keep item pose
  PHX : PHY
  LDX.b #$0F
  .save
    LDA.b $00,X : PHA
  DEX : BPL .save
  JSL ResetToLinkGraphics
  JSL PlayerTransform
  SEP #$30
  LDX.b #$00
  .restore
    PLA : STA.b $00,X
  INX : CPX.b #$10 : BNE .restore
  PLY : PLX
  .done
  PLP : PLB
  .fast_done
  RTL
}

Origins_RoomTags:
{
  JSL $01C2FD ; Underworld_HandleRoomTags
  PHB : PEA.w $0000 : PLB : PLB
  PHP : SEP #$30
  LDA.b $11 : BNE .done
  LDA.b $A1 : BNE .done
  LDA.b RoomIndex : CMP.b #$05 : BEQ .entry
  CMP.b #$F7 : BNE .done
    JSR Origins_PearlChamberExit
    BRA .done
  .entry
    JSR Origins_TinyHole
  .done
  PLP : PLB
  RTL
}

Origins_TinyHole:
{
  LDA.w !CurrentMask : CMP.b #$05 : BNE .outside
  LDA.b $A9 : BEQ .outside
  LDA.b $AA : BNE .outside
  LDA.b $F0 : AND.b #$01 : BEQ .outside
  JSL MinishPortal_CanAct_Long : BCC .outside
  REP #$20
  LDA.b $22 : CMP.w #$0BC4 : BCC .reject : CMP.w #$0BD0 : BCS .reject
  LDA.b $20 : CMP.w #$0074 : BCC .reject : CMP.w #$007E : BCS .reject
  ; Stage the destination's local coordinates in the source room. The
  ; stock warp adds the room-column and room-row deltas during room load.
  LDA.w #$0B1C : STA.b $22
  LDA.w #$017C : STA.b $20
  SEP #$20
  INC.b $E9
  INC.w $0601 : INC.w $0603 : INC.w $0605 : INC.w $0607
  LDA.b #$02 : STA.b $AA
  REP #$20
  LDA.w #$0100 : STA.w $0610
  LDA.w #$0010 : STA.w $0612
  SEP #$20
  LDA.b #$F7 : JMP Origins_BeginWarp
  .reject
  SEP #$20
  .outside
  RTS
}

Origins_PearlChamberExit:
{
  JSL MinishPortal_CanAct_Long : BCS .active
  RTS
  .active
  LDA.l MoonPearl : BNE Origins_NorthReturn
  JMP Origins_TinyReturn
}

Origins_NorthReturn:
{
  LDA.b $F0 : AND.b #$08 : BEQ .outside
  REP #$20
  LDA.b $22 : CMP.w #$0FB4 : BCC .reject : CMP.w #$0FCD : BCS .reject
  LDA.b $20 : CMP.w #$1F12 : BCC .reject : CMP.w #$1F27 : BCS .reject
  ; The north doorway returns to the existing NW gallery in room $05.
  LDA.w #$0E78 : STA.b $22
  LDA.w #$1E88 : STA.b $20
  STZ.w $0614
  LDA.w #$0100 : STA.w $0616
  SEP #$20
  DEC.b $E3
  DEC.w $0609 : DEC.w $060B : DEC.w $060D : DEC.w $060F
  STZ.b $A9
  ; A returning visitor can still enter through the hole while small.
  LDA.w !CurrentMask : CMP.b #$05 : BNE .ready
    PHX : PHY
    JSL ResetToLinkGraphics
    SEP #$30
    PLY : PLX
  .ready
  JMP Origins_ReturnToShrine
  .reject
  SEP #$20
  .outside
  RTS
}

Origins_TinyReturn:
{
  LDA.w !CurrentMask : CMP.b #$05 : BNE .outside
  LDA.b $F0 : AND.b #$02 : BEQ .outside
  REP #$20
  LDA.b $22 : CMP.w #$0F14 : BCC .reject : CMP.w #$0F1E : BCS .reject
  LDA.b $20 : CMP.w #$1F78 : BCC .reject : CMP.w #$1F81 : BCS .reject
  LDA.w #$0FBE : STA.b $22
  LDA.w #$1E78 : STA.b $20
  SEP #$20
  JMP Origins_ReturnToShrine
  .reject
  SEP #$20
  .outside
  RTS
}

Origins_ReturnToShrine:
{
  DEC.b $E9
  DEC.w $0601 : DEC.w $0603 : DEC.w $0605 : DEC.w $0607
  STZ.b $AA
  REP #$20
  STZ.w $0610
  LDA.w #$0110 : STA.w $0612
  SEP #$20
  LDA.b #$05 : JMP Origins_BeginWarp
}

Origins_BeginWarp:
{
  LDX.b RoomIndex : STX.b $A2
  STA.b RoomIndex
  STZ.b $B0 : STZ.b $EE
  STZ.w MinishPortalTimer
  JSL MinishPortal_StopMotion_Long
  STZ.b $5D
  LDA.b #$33 : STA.w $012E
  LDA.b #$15 : STA.b $11
  RTS
}

; The shared portal timer's $60-$66 range is only live in the Pearl
; chamber. The pot uses $40-$54 and the regular portal uses $80-$83.
Origins_PlatformFrame:
{
  PHP : SEP #$20
  LDA.b $10 : CMP.b #$07 : BNE .fast_inactive
  LDA.b $A1 : BNE .fast_inactive
  LDA.b RoomIndex : CMP.b #$F7 : BEQ .in_room_enter
.fast_inactive
  PLP
  RTL
.in_room_enter
  PHB : PEA.w $0000 : PLB : PLB
  SEP #$30
  .in_room
  LDA.w MinishPortalTimer : AND.b #$F0 : CMP.b #$60 : BNE .try_start
    LDA.b $4D : CMP.b #$02 : BNE .finish
      LDA.w MinishPortalTimer : AND.b #$0F : TAX
      BRA .steer
  .finish
    STZ.w MinishPortalTimer
    BRA .done
  .try_start
  LDA.w !CurrentMask : CMP.b #$05 : BNE .done
  JSL MinishPortal_CanAct_Long : BCC .done
  LDA.b $F0 : AND.b #$0F : CMP.b #$01 : BEQ .right
  CMP.b #$02 : BNE .done
    LDX.b #$06 : BRA .look
  .right
    LDX.b #$02
  .look
  REP #$20
  LDA.b $20 : CMP.w #$1F70 : BCC .restore_a
    CMP.w #$1F89 : BCS .restore_a
  .next
  LDA.b $22 : SEC : SBC.l Origins_HopBand,X
  CMP.w #$000A : BCC .start
  DEX #2
  TXA : AND.w #$0002 : BEQ .next
  BRA .restore_a
  .start
  SEP #$20
  TXA : ORA.b #$60 : STA.w MinishPortalTimer
  JSR MinishHop_Launch

  .steer
  REP #$20
  LDA.l Origins_HopEnd,X : SEC : SBC.b $22
  JSR MinishPot_Speed ; returns M=8
  STA.b $28
  STZ.b $27
  BRA .done
  .restore_a
  SEP #$20
  .done
  PLB : PLP
  RTL
}

Origins_HopBand:
  dw $0F48, $0F88, $0F66, $0FA8 ; east from bank/stone, west from stone/bank
Origins_HopEnd:
  dw $0F6C, $0FAC, $0F44, $0F84
