!D8Farore_A6WorldX = $0C38
!D8Farore_A6WorldY = $1440
!D8Farore_A6Layer  = 0

; Relocated to reclaimed Bank $6A ($6AD000..$6ADFFF) so Bank $30 stays untouched.
; Bank $6A sits in $40-$7D (no $0000-$1FFF WRAM mirror when DBR=$6A): every
; entry establishes DBR=$00 via PHB : PEA $0000 : PLB : PLB, reads Bank $6A
; tables with long addressing (LDA.l), and restores PLB before RTL.
pushpc
org $6AD000

D8Farore_FollowStart:
D8Farore_Follow:
{
  PHP : PHB : PEA $0000 : PLB : PLB
  SEP #$30

  ; Tick Hold-on-Plate debounce timer
  LDA.l D8Farore_HoldTouchGrace : BEQ +
    DEC : STA.l D8Farore_HoldTouchGrace
  +

  ; --- Active Hold-on-Plate state ---
  LDA.l D8Farore_HoldActive : BNE + : JMP .not_holding : +
    LDA.l D8Farore_HoldRoomLo : CMP.b $A0 : BEQ .hold_same_room
      LDA.b #$00 : STA.l D8Farore_HoldActive
      JMP .not_holding
    .hold_same_room
    STZ.w SprGfx,X
    STZ.w SprMiscA,X
    LDA.b #$00 : STA.l D8Farore_StuckTimer
    LDA.b #$01 : STA.w $0642          ; hold vanilla floor pressure switch state

    ; Release requires grace == 0, same floor, and Link touching (<14px) or [A] within 20px
    LDA.l D8Farore_HoldTouchGrace : BNE .hold_exit
    LDA.w SprFloor,X : CMP.b $EE : BNE .hold_exit
    JSR .position
    REP #$20
    LDA.b $22 : SEC : SBC.b $08 : BPL + : EOR.w #$FFFF : INC : +
    STA.b $00
    LDA.b $20 : SEC : SBC.b $0A : BPL + : EOR.w #$FFFF : INC : +
    CMP.b $00 : BCS + : LDA.b $00 : +
    STA.b $00
    CMP.w #$000E : BCC .release_hold
    CMP.w #$0015 : BCS .hold_stay
    SEP #$20
    LDA.b $F6 : AND.b #$80 : BNE .release_hold_8
    .hold_exit
    JMP .done
    .hold_stay
    SEP #$20
    JMP .done
    .release_hold
    SEP #$20
    .release_hold_8
    LDA.b #$00 : STA.l D8Farore_HoldActive
    LDA.b #$14 : STA.l D8Farore_HoldTouchGrace
    LDA.b #$2C : STA.w $012F
    BRL .follow_check_idle

  .not_holding
  STZ.w SprGfx,X ; never leave a walking frame during holds/blocked movement

  ; Check manual [A] Hold-on-Plate latch when Link stands beside Farore on a switch
  LDA.l D8Farore_HoldTouchGrace : BEQ + : BRL .follow_check_idle : +
  LDA.b $5D : BEQ + : JMP .hold : +
  LDA.w SprFloor,X : CMP.b $EE : BEQ + : BRL .layer_mismatch : +
  LDA.b $F6 : AND.b #$80 : BNE + : BRL .follow_check_idle : +
    JSR .position
    REP #$20
    LDA.b $22 : SEC : SBC.b $08 : BPL + : EOR.w #$FFFF : INC : +
    STA.b $00
    LDA.b $20 : SEC : SBC.b $0A : BPL + : EOR.w #$FFFF : INC : +
    CMP.b $00 : BCS + : LDA.b $00 : +
    CMP.w #$0015
    SEP #$20
    BCS .follow_check_idle
    JSR D8Farore_ProbeSpriteOnPlate : BCC .talk_npc
      LDA.b #$01 : STA.l D8Farore_HoldActive
      LDA.b $A0  : STA.l D8Farore_HoldRoomLo
      LDA.b #$18 : STA.l D8Farore_HoldTouchGrace
      LDA.b #$00 : STA.l D8Farore_StuckTimer
      LDA.b #$01 : STA.w $0642
      LDA.b #$2B : STA.w $012F
      STZ.w SprMiscA,X
      JMP .done
  .talk_npc
    STZ.w SprGfx,X
    STZ.w SprMiscA,X
    LDA.b #$18 : STA.l D8Farore_HoldTouchGrace
    LDY.b #$00 : LDA.b #$70
    JSL Sprite_ShowSolicitedMessageIfPlayerFacing
    JMP .done

  .follow_check_idle
  LDA.b $5D : BEQ + : JMP .hold : + ; don't chase while Link uses a special movement state
  LDA.w SprFloor,X : CMP.b $EE : BEQ .same_layer

  .layer_mismatch
  STZ.w SprMiscA,X
  LDA.l D8Farore_StuckTimer : INC : STA.l D8Farore_StuckTimer
  CMP.b #$2D : BCC .done_jmp
    LDA.b #$00 : STA.l D8Farore_StuckTimer
    JSL D8Farore_JoinBehind
  .done_jmp
  JMP .done

  .same_layer
  ; Start outside 40px ($0029), stop once both axes fit 32px ($0020).
  ; Use 2px/frame catch-up (two validated 1px substeps) when max(|dx|,|dy|) > 64px.
  JSR .position
  REP #$20
  LDA.b $22 : SEC : SBC.b $08 : BPL + : EOR.w #$FFFF : INC : +
  STA.b $00
  LDA.b $20 : SEC : SBC.b $0A : BPL + : EOR.w #$FFFF : INC : +
  CMP.b $00 : BCS + : LDA.b $00 : +
  STA.b $00
  CMP.w #$0021 : BCS + : JMP .settled : +
  CMP.w #$0029 : BCS .engage
  SEP #$20
  LDA.w SprMiscA,X : BNE .step_prep
  JMP .done

.engage
  SEP #$20
  LDA.b #$01 : STA.w SprMiscA,X

.step_prep
  ; Substep count: 2 when max(|dx|,|dy|) > 64 ($0041+), else 1.
  ; Push moved_flag ($02,S) first, then remaining substeps ($01,S).
  REP #$20
  LDA.b $00 : CMP.w #$0041
  SEP #$20
  LDA.b #$00 : PHA                    ; stack[2]: moved_flag (bit0)
  LDA.b #$01 : BCC + : INC : +
  PHA                                 ; stack[1]: remaining substeps (1 or 2)

.substep_loop
  JSR .position
  REP #$20
  LDA.b $22 : SEC : SBC.b $08
  BPL .right
  EOR.w #$FFFF : INC : CMP.w #$0021 : BCC .try_y
  DEC.b $08 : BRA .check_x
.right
  CMP.w #$0021 : BCC .try_y
  INC.b $08
.check_x
  SEP #$20
  JSL D8Farore_CheckFootprintLong : BCS .retry_y
  JSR .commit
  LDA $02,S : ORA.b #$01 : STA $02,S
  BRA .try_y
.retry_y
  JSR .position
.try_y
  REP #$20
  LDA.b $20 : SEC : SBC.b $0A
  BPL .down
  EOR.w #$FFFF : INC : CMP.w #$0021 : BCC .substep_next
  DEC.b $0A : BRA .check_y
.down
  CMP.w #$0021 : BCC .substep_next
  INC.b $0A
.check_y
  SEP #$20
  JSL D8Farore_CheckFootprintLong : BCS .substep_next
  JSR .commit
  LDA $02,S : ORA.b #$01 : STA $02,S

.substep_next
  SEP #$20
  LDA $01,S : DEC : STA $01,S : BNE .substep_loop

  PLY                                 ; discard remaining substeps (0)
  PLA                                 ; pull moved_flag -> Z set iff 0
  BNE .did_move
    ; Blocked on both X and Y while trying to follow -> increment 45f stuck rejoin timer
    STZ.w SprGfx,X
    LDA.l D8Farore_StuckTimer : INC : STA.l D8Farore_StuckTimer
    CMP.b #$2D : BCC .done
      LDA.b #$00 : STA.l D8Farore_StuckTimer
      JSL D8Farore_JoinBehind
    BRA .done

.did_move
  LDA.b #$00 : STA.l D8Farore_StuckTimer
  ; 4-direction walk animation using Farore's existing frames 0..6:
  ; Determine dominant axis between |dx| and |dy|.
  JSR .position
  REP #$20
  LDA.b $22 : SEC : SBC.b $08 : BPL + : EOR.w #$FFFF : INC : +
  STA.b $00                           ; |dx|
  LDA.b $20 : SEC : SBC.b $0A : BPL + : EOR.w #$FFFF : INC : +
  CMP.b $00 : BCC .anim_horiz         ; |dy| < |dx| -> East/West
  ; Vertical dominant (|dy| >= |dx|)
  LDA.b $20 : SEC : SBC.b $0A : BPL .anim_south
  ; North: frames 3 / 4
  SEP #$20
  LDA.b $1A : LSR #3 : AND.b #$01 : CLC : ADC.b #$03
  BRA .set_gfx
.anim_south
  ; South: frames 1 / 2
  SEP #$20
  LDA.b $1A : LSR #3 : AND.b #$01 : INC
  BRA .set_gfx
.anim_horiz
  ; East/West: alternate 0 / 6
  SEP #$20
  LDA.b $1A : LSR #3 : AND.b #$01 : BEQ .set_gfx
    LDA.b #$06
.set_gfx
  STA.w SprGfx,X
  BRA .done

.settled
  SEP #$20
  STZ.w SprMiscA,X
  STZ.w SprGfx,X
  LDA.b #$00 : STA.l D8Farore_StuckTimer
  BRA .done

.hold
  STZ.w SprMiscA,X
  STZ.w SprGfx,X
.done
  PLB : PLP : RTL

.position
  LDA.w SprX,X  : STA.b $08
  LDA.w SprXH,X : STA.b $09
  LDA.w SprY,X  : STA.b $0A
  LDA.w SprYH,X : STA.b $0B
  RTS

.commit
  LDA.b $08 : STA.w SprX,X
  LDA.b $09 : STA.w SprXH,X
  LDA.b $0A : STA.w SprY,X
  LDA.b $0B : STA.w SprYH,X
  RTS
}

; Probes whether actor slot X stands over a pressure/weight plate tile ($23,$24,$25,$3B).
; Out: C=1 on plate, C=0 otherwise. M/X=8, DBR=$00. Clobbers $00..$07.
D8Farore_ProbeSpriteOnPlate:
{
  PHX : PHY
  REP #$20
  LDA.w SprX,X : AND.w #$00FF
  PHA
  LDA.w SprXH,X : AND.w #$00FF : XBA
  ORA $01,S : CLC : ADC.w #$0008 : STA.b $02
  PLA
  LDA.w SprY,X : AND.w #$00FF
  PHA
  LDA.w SprYH,X : AND.w #$00FF : XBA
  ORA $01,S : CLC : ADC.w #$000E : STA.b $00
  PLA
  SEP #$20
  LDA.w SprFloor,X : JSL Sprite_GetTileAttr
  PLY : PLX
  LDA.w $0FA5
  CMP.b #$23 : BEQ .hit
  CMP.b #$24 : BEQ .hit
  CMP.b #$25 : BEQ .hit
  CMP.b #$3B : BEQ .hit
  CLC : RTS
.hit
  SEC : RTS
}

; Called by FaroreSwap_RestoreLink (Y = companion slot, M/X=8, DBR=$00).
; Latches D8Farore_HoldActive if restored Farore sits on a plate in active D8 room.
; Out: C=1 latched, C=0 not latched. Preserves X and Y.
D8Farore_CheckPlateAutoLatch:
{
  PHP : PHB : PEA $0000 : PLB : PLB
  SEP #$30
  LDA.b $1B : BEQ .no
  LDA.w $040C : CMP.b #$04 : BNE .no
  LDA.l $7EF37A : AND.b #$80 : BNE .no
  PHX
  TYX
  JSR D8Farore_ProbeSpriteOnPlate
  PLX
  BCC .no
    LDA.b #$01 : STA.l D8Farore_HoldActive
    LDA.b $A0  : STA.l D8Farore_HoldRoomLo
    LDA.b #$18 : STA.l D8Farore_HoldTouchGrace
    LDA.b #$00 : STA.l D8Farore_StuckTimer
    LDA.b #$01 : STA.w $0642
    LDA.b #$2B : STA.w $012F
    PLB : PLP : SEC : RTL
.no
  PLB : PLP : CLC : RTL
}

; Queried by RoomTag_SomariaSocketDoor ($24) in Dungeons/custom_tag.asm.
; Preserves DBR, D, X, Y, M/X widths, and Carry reports plate-held state (C=1 held).
D8Farore_IsHoldingPlate:
{
  PHP : PHB : PEA $0000 : PLB : PLB
  SEP #$30
  LDA.b $1B : BEQ .no
  LDA.w $040C : CMP.b #$04 : BNE .no
  LDA.l D8Farore_HoldActive : BEQ .no
  LDA.l D8Farore_HoldRoomLo : CMP.b $A0 : BNE .no
  PHX
  LDX.b #$0F
  .scan
    LDA.w SprState,X : CMP.b #$09 : BNE .next
    LDA.w SprType,X  : CMP.b #Sprite_Farore : BNE .next
    LDA.w SprSubtype,X : CMP.b #$D8 : BNE .next
    LDA.w SprMiscB,X : BEQ .next
    LDA.w SprMiscD,X : CMP.b $A0 : BNE .next
      PLX
      PLB : PLP : SEC : RTL
  .next
    DEX : BPL .scan
  PLX
.no
  PLB : PLP : CLC : RTL
}

; Join behind Link's current facing, then diagonal behind candidates. Do not
; use a forward/on-Link fallback: a blocked doorway keeps the actor pending,
; and Frame retries normally when the player clears it. A6's wait anchor stays.
D8Farore_JoinBehind:
{
  PHP : PHB : PEA $0000 : PLB : PLB
  SEP #$30
  LDY.b #$00
.try
  PHY
  REP #$20
  TYA : AND.w #$00FF : STA.b $00
  LDA.b $2F : AND.w #$0006 : LSR : STA.b $02
  ASL : CLC : ADC.b $02 : CLC : ADC.b $00 : ASL
  PHX : TAX
  LDA.l D8Farore_JoinDx,X : CLC : ADC.b $22 : STA.b $08
  LDA.l D8Farore_JoinDy,X : CLC : ADC.b $20 : STA.b $0A
  PLX
  ; Reject room wrapping before native floor probes mask coordinates to 512px.
  LDA.b $08 : EOR.b $22 : AND.w #$FE00 : BNE .bounds_blocked
  LDA.b $0A : EOR.b $20 : AND.w #$FE00 : BNE .bounds_blocked
  LDA.b $08 : AND.w #$01FF : CMP.w #$01F1 : BCS .bounds_blocked
  LDA.b $0A : AND.w #$01FF : CMP.w #$01ED : BCS .bounds_blocked
  SEP #$20
  LDA.b $EE : STA.w SprFloor,X
  JSR .connected
  PLY : BCC .place
  BRA .next
.bounds_blocked
  SEP #$20
  PLY
.next
  INY : CPY.b #$03 : BCC .try
  BRA .done
.wait_anchor
  REP #$20
  LDA.w #!D8Farore_A6WorldX : STA.b $08
  LDA.w #!D8Farore_A6WorldY : STA.b $0A
  SEP #$20
  LDA.b #!D8Farore_A6Layer : STA.w SprFloor,X
  JSL D8Farore_CheckFootprintLong : BCS .done
.place
  LDA.b $08 : STA.w SprX,X
  LDA.b $09 : STA.w SprXH,X
  LDA.b $0A : STA.w SprY,X
  LDA.b $0B : STA.w SprYH,X
  LDA.b #$01 : STA.w SprMiscB,X
.done
  PLB : PLP : RTL
.connected
  REP #$20
  LDA.b $08 : PHA
  LDA.b $0A : PHA
  LDA.b $22 : STA.b $08
  LDA.b $20 : STA.b $0A
  SEP #$20
  JSL D8Farore_CheckFootprintLong : BCS .connection_blocked
.connection_step
  REP #$20
  LDA.b $08 : CMP $03,S : BEQ .connection_y
  BCC .connection_right
  SEC : SBC.w #$0008 : STA.b $08 : BRA .connection_probe
.connection_right
  CLC : ADC.w #$0008 : STA.b $08 : BRA .connection_probe
.connection_y
  LDA.b $0A : CMP $01,S : BEQ .connection_clear
  BCC .connection_down
  SEC : SBC.w #$0008 : STA.b $0A : BRA .connection_probe
.connection_down
  CLC : ADC.w #$0008 : STA.b $0A
.connection_probe
  SEP #$20
  JSL D8Farore_CheckFootprintLong : BCC .connection_step
.connection_blocked
  SEC : BRA .connection_restore
.connection_clear
  CLC
.connection_restore
  REP #$20
  PLA : STA.b $0A
  PLA : STA.b $08
  SEP #$20
  RTS
}

D8Farore_JoinDx:
  dw 0,-32,32, 0,-32,32, 32,32,32, -32,-32,-32
D8Farore_JoinDy:
  dw 32,32,32, -32,-32,-32, 0,-32,32, 0,-32,32

; Existing D8 frames are 16px wide, with the lower body ending at Y+19.
; Full 16x16 vanilla NPC oval shadow ($6C, !SmallShadow=00): center at X+0, Y+10.
D8Farore_DrawGroundShadow:
{
  PHP : PHB : PEA $0000 : PLB : PLB
  JSL D8Farore_IsMember : BCC .done
  REP #$20
  LDA.b $00
  CMP.w #$0100 : BCC .visible_x
  CMP.w #$FFF9 : BCC .done
.visible_x
  STA.b $00
  SEP #$20
  LDA.b #$0A
  JSL $06DC5C ; native SpriteDraw_Shadow_custom_long
.done
  PLB : PLP : RTL
}

D8Farore_FollowEnd:
assert pc() <= $6AE000, "Bank $6A D8Farore follow exceeded $6AD000-$6ADFFF"
pullpc
