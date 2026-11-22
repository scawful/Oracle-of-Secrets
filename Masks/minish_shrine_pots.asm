; The Shrine of Origins' three $11C pot footprints are four by four Tile8 cells.
; $40/$42/$44 queue a hop on the next frame; $50/$52/$54 own the running hop.
; Placed in Bank $62 low half ($628000..$62BFFF); tables use .l addressing
; and entry points swap DBR to $00 for LowRAM WRAM access.
MinishPot_ProbeStarts:
  dw 15*64+46, 20*64+8, 20*64+20
MinishPot_CenterX:
  dw 2936, 2632, 2728
MinishPot_CenterY:
  dw 116, 156, 156

; M/X=16 on entry. Carry allows the matched $27 rim during a hop or dismount.
MinishPot_Contact:
{
  PHB : PEA.w $0000 : PLB : PLB
  PHP : REP #$30 : PHX : PHY
  LDX.w #$0004
  .find
    LDA.b $BD : SEC : SBC.l MinishPot_ProbeStarts,X
    CMP.w #$00C4 : BCS .next
    AND.w #$003C : BEQ .matched
  .next
  DEX #2 : BPL .find
  BRA .solid

  .matched
  SEP #$30
  LDA.w MinishPortalTimer : BMI .passable
  CMP.b #$40 : BCS .passable
  JSL MinishPortal_CanAct_Long : BCC .solid
  LDA.b $F0 : AND.b #$0F : BEQ .solid
  LDA.w !CurrentMask : BEQ .start
  CMP.b #$05 : BEQ .start
  CMP.b #$06 : BNE .solid
  .start
  TXA : ORA.b #$40 : STA.w MinishPortalTimer
  .passable
  REP #$30
  PLY : PLX : PLP : PLB
  SEC : RTL
  .solid
  REP #$30
  PLY : PLX : PLP : PLB
  CLC : RTL
}

; Use native vertical recoil and steer toward the mouth. Cancel on room exit.
MinishPot_AdvanceHop:
{
  PHB : PEA.w $0000 : PLB : PLB
  PHP : SEP #$30
  LDA.b $10 : CMP.b #$07 : BNE .cancel
  LDA.b $A1 : BNE .cancel
  LDA.b RoomIndex : CMP.b #$05 : BNE .cancel
  LDA.w MinishPortalTimer : AND.b #$0F : TAX
  LDA.w MinishPortalTimer : AND.b #$10 : BEQ .launch
  LDA.b $4D : CMP.b #$02 : BNE .landed
    JSR MinishPot_Steer
    BRA .done
  .launch
  JSL MinishPortal_CanAct_Long : BCC .cancel
  TXA : ORA.b #$50 : STA.w MinishPortalTimer
  JSR MinishHop_Launch
  JSR MinishPot_Steer
  BRA .done
  .landed
  JSR MinishPot_AboveMouth : BCC .cancel
  LDA.b #$80 : STA.w MinishPortalTimer
  JSL MinishPortal_Toggle_Long
  BRA .done
  .cancel
  STZ.w MinishPortalTimer
  .done
  PLP : PLB
  RTL
}

; Start the native recoil arc before Link_ControlHandler runs.
; Entry: M=8, X=8, DBR=$00.
MinishHop_Launch:
{
  LDA.b #$02 : STA.b $5D : STA.b $4D
  LDA.b #$18 : STA.b $46
  LDA.b #$1C : STA.b $29 : STA.w $02C7
  LDA.b #$03 : STA.w $02C6
  STZ.b $24 : STZ.b $25
  STZ.b $30 : STZ.b $31 : STZ.b $6B
  RTS
}

MinishPot_Steer:
{
  PHP : REP #$20
  LDA.l MinishPot_CenterY,X : SEC : SBC.b $20
  JSR MinishPot_Speed
  STA.b $27
  REP #$20
  LDA.l MinishPot_CenterX,X : SEC : SBC.b $22
  JSR MinishPot_Speed
  STA.b $28
  PLP
  RTS
}

; Convert signed pixel distance to native velocity, capped at 3 px/frame.
MinishPot_Speed:
{
  CMP.w #$0003 : BCC .scale
  CMP.w #$8000 : BCS .negative
    LDA.w #$0030 : BRA .ready
  .negative
  CMP.w #$FFFD : BCS .scale
    LDA.w #$FFD0 : BRA .ready
  .scale
  ASL #4
  .ready
  SEP #$20
  RTS
}

MinishPot_StillOnPot:
{
  PHB : PEA.w $0000 : PLB : PLB
  PHP : SEP #$30
  LDA.b $A1 : BNE .no
  LDA.b RoomIndex : CMP.b #$05 : BNE .no
  LDX.b #$04
  .next
    JSR MinishPot_InReach : BCS .yes
    DEX #2 : BPL .next
  .no
  PLP : PLB
  CLC : RTL
  .yes
  PLP : PLB
  SEC : RTL
}

; Count body overlap at the rim for rearming.
MinishPot_InReach:
{
  PHP : REP #$20
  LDA.b $22 : SEC : SBC.l MinishPot_CenterX,X
  CLC : ADC.w #$0016 : CMP.w #$002D : BCS .no
  LDA.b $20 : SEC : SBC.l MinishPot_CenterY,X
  CLC : ADC.w #$0018 : CMP.w #$0031 : BCS .no
  PLP : SEC : RTS
  .no
  PLP : CLC : RTS
}

; Only the inner mouth is a valid landing. The rim merely keeps the pot
; latched while Link is standing on it or starting to step off.
MinishPot_AboveMouth:
{
  PHP : REP #$20
  LDA.b $22 : SEC : SBC.l MinishPot_CenterX,X
  CLC : ADC.w #$0008 : CMP.w #$0011 : BCS .no
  LDA.b $20 : SEC : SBC.l MinishPot_CenterY,X
  CLC : ADC.w #$0008 : CMP.w #$0011 : BCS .no
  PLP : SEC : RTS
  .no
  PLP : CLC : RTS
}
