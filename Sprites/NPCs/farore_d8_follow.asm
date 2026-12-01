!D8Farore_A6WorldX = $0C38
!D8Farore_A6WorldY = $1440
!D8Farore_A6Layer  = 0

; Pose indices (SprGfx,X for D8Farore_Draw, 0..15):
;   $00 Down Idle   $01 Down Walk A   $02 Down Walk B
;   $03 Up Idle     $04 Up Walk A     $05 Up Walk B
;   $06 Left Idle   $07 Left Walk A   $08 Left Walk B
;   $09 Right Idle  $0A Right Walk A  $0B Right Walk B
;   $0C Sit/Hold D  $0D Sit/Hold U    $0E Sit/Hold L  $0F Sit/Hold R
;
; Direction encoding (D8Farore_LastDir $7F5FA0 & SprMiscC,X):
;   0 = Up (North), 1 = Down (South), 2 = Left (West), 3 = Right (East)
;   Matches LinkFaceDir ($2F & #$06) >> 1 directly.
;
; Follow distances (natural regular-follower trail, ~1.25-1.6 tiles):
;   Stop  <= $0014 (20px), Start >= $001B (27px), 2px catch-up >= $0031 (49px).
;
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

  ; Keep companion strictly grounded (zero Z/floating height offset).
  STZ.w SprHeight,X

  ; Fresh conversion handoff from Playable Farore (L-swap -> companion sprite):
  ; preserve Playable Farore's facing (D8Farore_LastDir) and settle smoothly.
  LDA.l D8Farore_Reserved : BEQ .no_handoff
    LDA.b #$00
    STA.l D8Farore_Reserved
    STA.l D8Farore_StuckTimer
    STZ.w SprMiscA,X
    JSR D8Farore_ApplyRestingPose
  .no_handoff

  ; Tick Hold-on-Plate debounce timer
  LDA.l D8Farore_HoldTouchGrace : BEQ +
    DEC : STA.l D8Farore_HoldTouchGrace
  +

  ; --- Active Hold-on-Plate / Grounded Sitting state ---
  LDA.l D8Farore_HoldActive : BNE + : JMP .not_holding : +
    LDA.l D8Farore_HoldRoomLo : CMP.b $A0 : BEQ .hold_same_room
      LDA.b #$00 : STA.l D8Farore_HoldActive
      JSR D8Farore_ApplyIdlePose
      JMP .not_holding
    .hold_same_room
    STZ.w SprMiscA,X
    STZ.w SprHeight,X
    LDA.b #$00 : STA.l D8Farore_StuckTimer
    LDA.b #$01 : STA.w $0642          ; hold vanilla floor pressure switch state
    JSR D8Farore_ApplySitPose         ; grounded sitting posture preserving facing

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
    JSR D8Farore_ApplyIdlePose
    BRL .follow_check_idle

  .not_holding
  ; Check manual [A] Hold-on-Plate latch or NPC talk when Link stands beside Farore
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
    CMP.w #$0022
    SEP #$20
    BCS .follow_check_idle
    JSR D8Farore_FaceLink             ; naturally turn to face Link on interact/sit
    JSR D8Farore_ProbeSpriteOnPlate : BCC .talk_npc
      LDA.b #$01 : STA.l D8Farore_HoldActive
      LDA.b $A0  : STA.l D8Farore_HoldRoomLo
      LDA.b #$18 : STA.l D8Farore_HoldTouchGrace
      LDA.b #$00 : STA.l D8Farore_StuckTimer
      LDA.b #$01 : STA.w $0642
      LDA.b #$2B : STA.w $012F
      STZ.w SprMiscA,X
      STZ.w SprHeight,X
      JSR D8Farore_ApplySitPose
      JMP .done
  .talk_npc
    STZ.w SprMiscA,X
    JSR D8Farore_ApplyIdlePose
    LDA.b #$18 : STA.l D8Farore_HoldTouchGrace
    LDY.b #$00 : LDA.b #$70
    JSL Sprite_ShowMessageUnconditional
    JMP .done

  .follow_check_idle
  LDA.b $5D : BEQ + : JMP .hold : + ; hold natural facing pose during special Link states/pit fall
  LDA.w SprFloor,X : CMP.b $EE : BEQ .same_layer

  .layer_mismatch
  STZ.w SprMiscA,X
  JSR D8Farore_ApplyIdlePose
  LDA.l D8Farore_StuckTimer : INC : STA.l D8Farore_StuckTimer
  CMP.b #$2D : BCC .done_jmp
    LDA.b #$00 : STA.l D8Farore_StuckTimer
    JSL D8Farore_JoinBehind
  .done_jmp
  JMP .done

  .same_layer
  ; Start outside 26px ($001B), stop once both axes fit 20px ($0014).
  ; Use 2px/frame catch-up (two validated 1px substeps) when max(|dx|,|dy|) > 48px.
  JSR .position
  REP #$20
  LDA.b $22 : SEC : SBC.b $08 : BPL + : EOR.w #$FFFF : INC : +
  STA.b $00
  LDA.b $20 : SEC : SBC.b $0A : BPL + : EOR.w #$FFFF : INC : +
  CMP.b $00 : BCS + : LDA.b $00 : +
  STA.b $00
  CMP.w #$0015 : BCS + : JMP .settled : +
  CMP.w #$001B : BCS .engage
  SEP #$20
  LDA.w SprMiscA,X : BNE .step_prep
  JSR D8Farore_ApplyIdlePose
  JMP .done

.engage
  SEP #$20
  LDA.b #$01 : STA.w SprMiscA,X

.step_prep
  ; Substep count: 2 when max(|dx|,|dy|) > 48 ($0031+), else 1.
  ; Push moved_bits ($02,S: bit0=W, bit1=E, bit2=N, bit3=S) first,
  ; then remaining substeps ($01,S).
  REP #$20
  LDA.b $00 : CMP.w #$0031
  SEP #$20
  LDA.b #$00 : PHA                    ; stack[2]: moved_bits
  LDA.b #$01 : BCC + : INC : +
  PHA                                 ; stack[1]: remaining substeps (1 or 2)

.substep_loop
  JSR .position
  REP #$20
  LDA.b $22 : SEC : SBC.b $08
  BPL .right
  EOR.w #$FFFF : INC : CMP.w #$0015 : BCC .try_y
  DEC.b $08
  SEP #$20
  JSL D8Farore_CheckFootprintLong : BCS .retry_y
  JSR .commit
  LDA $02,S : ORA.b #$01 : STA $02,S ; bit 0 = moved West
  BRA .try_y
.right
  CMP.w #$0015 : BCC .try_y
  INC.b $08
  SEP #$20
  JSL D8Farore_CheckFootprintLong : BCS .retry_y
  JSR .commit
  LDA $02,S : ORA.b #$02 : STA $02,S ; bit 1 = moved East
  BRA .try_y
.retry_y
  JSR .position
.try_y
  REP #$20
  LDA.b $20 : SEC : SBC.b $0A
  BPL .down
  EOR.w #$FFFF : INC : CMP.w #$0015 : BCC .substep_next
  DEC.b $0A
  SEP #$20
  JSL D8Farore_CheckFootprintLong : BCS .substep_next
  JSR .commit
  LDA $02,S : ORA.b #$04 : STA $02,S ; bit 2 = moved North
  BRA .substep_next
.down
  CMP.w #$0015 : BCC .substep_next
  INC.b $0A
  SEP #$20
  JSL D8Farore_CheckFootprintLong : BCS .substep_next
  JSR .commit
  LDA $02,S : ORA.b #$08 : STA $02,S ; bit 3 = moved South

.substep_next
  SEP #$20
  LDA $01,S : DEC : STA $01,S : BEQ + : BRL .substep_loop : +

  PLY                                 ; discard remaining substeps (0)
  PLA                                 ; pull moved_bits -> Z set iff 0
  BNE .did_move
    ; Blocked on both X and Y while trying to follow -> keep facing, tick rejoin timer
    JSR D8Farore_ApplyIdlePose
    LDA.l D8Farore_StuckTimer : INC : STA.l D8Farore_StuckTimer
    CMP.b #$2D : BCS + : BRL .done : +
      LDA.b #$00 : STA.l D8Farore_StuckTimer
      JSL D8Farore_JoinBehind
    BRL .done

.did_move
  STA.b $06                           ; save moved_bits (01=W, 02=E, 04=N, 08=S)
  LDA.b #$00 : STA.l D8Farore_StuckTimer

  ; Resolve 4-way facing from actual movement (no moonwalking on wall slides):
  ; - Horizontal-only movement -> Left ($02) or Right ($03)
  ; - Vertical-only movement   -> Up ($00) or Down ($01)
  ; - Diagonal movement        -> dominant axis between |dx| and |dy|
  LDA.b $06 : AND.b #$0C : BEQ .pick_horiz
  LDA.b $06 : AND.b #$03 : BEQ .pick_vert
  JSR .position
  REP #$20
  LDA.b $22 : SEC : SBC.b $08 : BPL + : EOR.w #$FFFF : INC : +
  STA.b $00                           ; |dx|
  LDA.b $20 : SEC : SBC.b $0A : BPL + : EOR.w #$FFFF : INC : +
  CMP.b $00
  SEP #$20
  BCC .pick_horiz                     ; |dy| < |dx| -> East/West
.pick_vert
  LDA.b $06 : AND.b #$04 : BEQ .dir_down
    LDA.b #$00 : BRA .store_walk_dir  ; North (Up)
.dir_down
  LDA.b #$01 : BRA .store_walk_dir    ; South (Down)
.pick_horiz
  LDA.b $06 : AND.b #$01 : BEQ .dir_right
    LDA.b #$02 : BRA .store_walk_dir  ; West (Left)
.dir_right
  LDA.b #$03                          ; East (Right)
.store_walk_dir
  STA.l D8Farore_LastDir
  STA.w SprMiscC,X
  PHX
  TAX
  LDA.l D8Farore_IdlePoseByDir,X
  STA.b $07                           ; base idle pose (0=D, 3=U, 6=L, 9=R)
  LDA.b $1A : LSR #2 : AND.b #$03     ; 4-beat ALTTP stride (4f/beat, 16f full L+R cycle)
  TAX
  LDA.l D8Farore_WalkPhaseOff,X       ; 0=Idle(-6), 1=WalkA(-5), 0=Idle(-6), 2=WalkB(-5)
  CLC : ADC.b $07
  PLX
  STA.w SprGfx,X
  BRA .done

.settled
  SEP #$20
  STZ.w SprMiscA,X
  LDA.b #$00 : STA.l D8Farore_StuckTimer
  JSR D8Farore_ApplyIdlePose
  BRA .done

.hold
  STZ.w SprMiscA,X
  JSR D8Farore_ApplyIdlePose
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

; Sets SprGfx,X to grounded Sit/Hold pose if D8Farore_HoldActive != 0, else Idle pose.
; Entry/Exit: M/X=8, DBR=$00, preserves X.
D8Farore_ApplyRestingPose:
{
  LDA.l D8Farore_HoldActive : BNE D8Farore_ApplySitPose
}
; Fall through into D8Farore_ApplyIdlePose
D8Farore_ApplyIdlePose:
{
  PHX
  LDA.l D8Farore_LastDir : AND.b #$03 : TAX
  LDA.l D8Farore_IdlePoseByDir,X
  PLX
  STA.w SprGfx,X
  RTS
}

; Sets SprGfx,X to grounded Sit/Hold pose ($0C..$0F) matching D8Farore_LastDir.
; Entry/Exit: M/X=8, DBR=$00, preserves X.
D8Farore_ApplySitPose:
{
  PHX
  LDA.l D8Farore_LastDir : AND.b #$03 : TAX
  LDA.l D8Farore_SitPoseByDir,X
  PLX
  STA.w SprGfx,X
  RTS
}

; Turns D8Farore_LastDir & SprMiscC,X toward Link ($22,$20) along dominant axis.
; Entry/Exit: M/X=8, DBR=$00, preserves X. Clobbers $00..$05.
D8Farore_FaceLink:
{
  REP #$20
  LDA.w SprX,X : AND.w #$00FF : STA.b $00
  LDA.w SprXH,X : AND.w #$00FF : XBA : ORA.b $00 : STA.b $00
  LDA.w SprY,X : AND.w #$00FF : STA.b $02
  LDA.w SprYH,X : AND.w #$00FF : XBA : ORA.b $02 : STA.b $02

  LDA.b $22 : SEC : SBC.b $00 : BPL + : EOR.w #$FFFF : INC : +
  STA.b $04                           ; |dx|
  LDA.b $20 : SEC : SBC.b $02 : BPL + : EOR.w #$FFFF : INC : +
  CMP.b $04 : BCC .horiz
    LDA.b $20 : CMP.b $02 : BCC .up
      SEP #$20 : LDA.b #$01 : BRA .store
    .up
      SEP #$20 : LDA.b #$00 : BRA .store
  .horiz
    LDA.b $22 : CMP.b $00 : BCC .left
      SEP #$20 : LDA.b #$03 : BRA .store
    .left
      SEP #$20 : LDA.b #$02
  .store
  STA.l D8Farore_LastDir
  STA.w SprMiscC,X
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
; Preserves Playable Farore's facing ($2F) on conversion to sprite, grounds
; SprHeight=0, syncs render coordinates/priority, and latches seated HoldActive
; if restored Farore sits on a plate in an active D8 room.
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
  STZ.w SprHeight,X
  STZ.w SprMiscA,X
  LDA.b #$00 : STA.l D8Farore_Reserved
  LDA.b $2F : AND.b #$06 : LSR A
  STA.l D8Farore_LastDir
  STA.w SprMiscC,X
  JSR D8Farore_ProbeSpriteOnPlate
  BCC .not_plate
    LDA.b #$01 : STA.l D8Farore_HoldActive
    LDA.b $A0  : STA.l D8Farore_HoldRoomLo
    LDA.b #$18 : STA.l D8Farore_HoldTouchGrace
    LDA.b #$00 : STA.l D8Farore_StuckTimer
    LDA.b #$01 : STA.w $0642
    LDA.b #$2B : STA.w $012F
    JSR D8Farore_ApplySitPose
    JSR D8Farore_SyncRenderStateLocal
    PLX
    PLB : PLP : SEC : RTL
.not_plate
  JSR D8Farore_ApplyIdlePose
  JSR D8Farore_SyncRenderStateLocal
  PLX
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

; Join behind Link's current facing across 8 connected trailing/side candidates
; (24px behind, 16px behind, diagonals, 32px behind, sides). Initializes facing
; from Link's $2F and syncs render coords/priority immediately so frame 1 never
; pops or glitches. Never places on pits or across walls.
D8Farore_JoinBehind:
{
  PHP : PHB : PEA $0000 : PLB : PLB
  SEP #$30
  LDY.b #$00
.try
  PHY
  REP #$20
  TYA : AND.w #$0007 : ASL A : STA.b $00      ; Y * 2 (0..14)
  LDA.b $2F : AND.w #$0006 : ASL #3           ; dir * 16 (0, 16, 32, 48)
  ORA.b $00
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
  INY : CPY.b #$08 : BCC .try
  BRA .done
.place
  LDA.b $08 : STA.w SprX,X
  LDA.b $09 : STA.w SprXH,X
  LDA.b $0A : STA.w SprY,X
  LDA.b $0B : STA.w SprYH,X
  LDA.b #$01 : STA.w SprMiscB,X
  STZ.w SprMiscA,X
  STZ.w SprHeight,X
  LDA.b $2F : AND.b #$06 : LSR A
  STA.l D8Farore_LastDir
  STA.w SprMiscC,X
  JSR D8Farore_ApplyIdlePose
  JSR D8Farore_SyncRenderStateLocal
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
  SEC : SBC.w #$0008
  CMP $03,S : BCS + : LDA $03,S : +
  STA.b $08 : BRA .connection_probe
.connection_right
  CLC : ADC.w #$0008
  CMP $03,S : BCC + : LDA $03,S : +
  STA.b $08 : BRA .connection_probe
.connection_y
  LDA.b $0A : CMP $01,S : BEQ .connection_clear
  BCC .connection_down
  SEC : SBC.w #$0008
  CMP $01,S : BCS + : LDA $01,S : +
  STA.b $0A : BRA .connection_probe
.connection_down
  CLC : ADC.w #$0008
  CMP $01,S : BCC + : LDA $01,S : +
  STA.b $0A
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

; Mirror Playable Farore's live facing ($2F) into D8Farore_LastDir while L-swapped
; and arm D8Farore_Reserved so conversion back to companion sprite is seamless.
D8Farore_SyncFromPlayable:
{
  PHP : PHB : PEA $0000 : PLB : PLB
  SEP #$30
  LDA.b $2F : AND.b #$06 : LSR A
  STA.l D8Farore_LastDir
  STA.w SprMiscC,X
  STZ.w SprHeight,X
  LDA.b #$01 : STA.l D8Farore_Reserved
  PLB : PLP : RTL
}

; Synchronize $0FD8/$0FDA (16-bit render coords), $0B89,X (layer OAM priority),
; and SprHeight=0 after D8Farore_Frame mutates position/floor and before drawing.
; Guarantees zero 1-frame pop, zero shadow drift, and zero floating height.
D8Farore_SyncRenderState:
{
  PHP : PHB : PEA $0000 : PLB : PLB
  SEP #$30
  JSR D8Farore_SyncRenderStateLocal
  PLB : PLP : RTL
}

D8Farore_SyncRenderStateLocal:
{
  STZ.w SprHeight,X
  LDA.w SprGfxProps,X : AND.b #$DF : ORA.b #$10 : STA.w SprGfxProps,X ; 16x16 oval shadow ($6C)
  LDA.w SprX,X  : STA.w $0FD8
  LDA.w SprXH,X : STA.w $0FD9
  LDA.w SprY,X  : STA.w $0FDA
  LDA.w SprYH,X : STA.w $0FDB
  LDA.w SprFloor,X : CMP.b #$04 : BCC + : LDA.b #$00 : +
  PHX : TAX
  LDA.l D8Farore_FloorPrio,X
  PLX
  PHA
  LDA.w $0B89,X : AND.b #$CF : ORA $01,S : STA.w $0B89,X
  PLA
  RTS
}

; Grounded D8 Farore OAM Drawer (Bank $6A, called from Sprite_Farore_Draw when
; SprSubtype == #$D8).
; - Respects D8Farore_HideInBossArena (zero Region A touch in $0096)
; - Clips offscreen via Sprite_PrepOamCoord before allocating Region B/C via
;   Sprite_OAM_AllocateDeferToPlayer
; - Draws OAM Slot 0 = Head (front), Slot 1 = Body (middle), leaving Slot 2 for
;   D8Farore_DrawGroundShadow (back)
; - Uses layer-matched OAM priority ($05 & #$30) so Farore never floats above
;   bridges/door lintels, and Link-matched grounded Y offsets (-1/+11 idle,
;   0/+11 walk bob, +1/+12 grounded sit/hold) so conversion from Playable
;   Farore ($20 -> SprY) has zero vertical pop and boots meet shadow cleanly.
; Preserves DP $00..$05, X, Y, DBR, and P for D8Farore_DrawGroundShadow.
D8Farore_Draw:
{
  PHP : PHB : PEA $0000 : PLB : PLB
  SEP #$30
  JSL D8Farore_HideInBossArena : BCS .done
  JSL Sprite_PrepOamCoord : BCS .done
  JSL Sprite_OAM_AllocateDeferToPlayer

  LDA.w SprGfx,X : CLC : ADC.w SprFrame,X : AND.b #$0F : STA.b $06
  LDA.b $05 : AND.b #$30 : STA.b $07  ; layer-matched OAM priority ($20 floor 0 / $10 floor 1)

  PHX : PHY
  ; --- Slot 0: Head (frontmost so chin/ears cleanly overlap body collar) ---
  LDX.b $06
  LDA.l D8Farore_HeadChr,X  : STA.b $08
  LDA.l D8Farore_HeadProp,X : ORA.b $07 : STA.b $09
  LDA.l D8Farore_HeadDx,X   : JSR D8Farore_SignExt16 : STA.b $0C
  SEP #$20
  LDA.l D8Farore_HeadDy,X   : JSR D8Farore_SignExt16 : STA.b $0E
  SEP #$20
  LDY.b #$00
  JSR D8Farore_EmitOam16

  ; --- Slot 1: Body (middle layer, directly over Slot 2 shadow) ---
  LDX.b $06
  LDA.l D8Farore_BodyChr,X  : STA.b $08
  LDA.l D8Farore_BodyProp,X : ORA.b $07 : STA.b $09
  LDA.l D8Farore_BodyDx,X   : JSR D8Farore_SignExt16 : STA.b $0C
  SEP #$20
  LDA.l D8Farore_BodyDy,X   : JSR D8Farore_SignExt16 : STA.b $0E
  SEP #$20
  LDY.b #$04
  JSR D8Farore_EmitOam16
  PLY : PLX

.done
  PLB : PLP
  RTL
}

; Sign-extends 8-bit A -> 16-bit A (returns with M=16). Preserves X, Y.
D8Farore_SignExt16:
{
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  RTS
}

; Emits one 16x16 OAM entry at ($90)+Y (Y=0 or 4) and ext at ($92)+(Y>>2).
; In: M/X=8, DBR=$00, $00=baseScreenX16, $02=baseScreenY16 (preserved!),
;     $08=chr, $09=attr, $0C=dx16, $0E=dy16.
D8Farore_EmitOam16:
{
  REP #$20
  LDA.b $00 : CLC : ADC.b $0C : STA.b $0C
  CMP.w #$0100 : BCC .x_pos
  CMP.w #$FFF1 : BCC .offscreen
    LDA.w #$0003 : BRA .x_ext_ok      ; partial left clip (-15..-1): large + X-MSB
.x_pos
  LDA.w #$0002                        ; normal 16x16 (0..255)
.x_ext_ok
  SEP #$20
  STA.b $0B
  REP #$20
  LDA.b $02 : CLC : ADC.b $0E : STA.b $0E
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCS .offscreen_8

  LDA.b $0C : STA.b ($90),Y : INY
  LDA.b $0E : STA.b ($90),Y : INY
  LDA.b $08 : STA.b ($90),Y : INY
  LDA.b $09 : STA.b ($90),Y
  TYA : LSR #2 : TAY
  LDA.b $0B : STA.b ($92),Y
  RTS

.offscreen
  SEP #$20
.offscreen_8
  LDA.b #$00 : STA.b ($90),Y : INY
  LDA.b #$F0 : STA.b ($90),Y : INY
  LDA.b #$00 : STA.b ($90),Y : INY
  LDA.b #$00 : STA.b ($90),Y
  TYA : LSR #2 : TAY
  LDA.b #$02 : STA.b ($92),Y
  RTS
}

; Grounded D8 Farore shadow: full 16x16 vanilla NPC oval ($6C, !SmallShadow=00)
; at X+0, Y+17 ($11 -> oval rows Y+22..24 hugging boots at Y+22 stand / Y+23 sit,
; matching Link/Playable Farore's exact ground shadow line with zero pop).
; Matches 16x16 left-edge clip (-15..255) and preserves caller registers/P/DBR.
D8Farore_DrawGroundShadow:
{
  PHP : PHB : PEA $0000 : PLB : PLB
  JSL D8Farore_IsMember : BCC .done
  REP #$20
  LDA.b $00
  CMP.w #$0100 : BCC .visible_x
  CMP.w #$FFF1 : BCC .done
.visible_x
  STA.b $00
  SEP #$20
  LDA.b #$11
  JSL $06DC5C ; native SpriteDraw_Shadow_custom_long
.done
  PLB : PLP : RTL
}

; -----------------------------------------------------------------------------
; Bank $6A Lookup Tables (read with .l)
; -----------------------------------------------------------------------------

; Indexed by direction (0=Up, 1=Down, 2=Left, 3=Right)
D8Farore_IdlePoseByDir:
  db $03, $00, $06, $09
; 4-beat ALTTP walk cycle offsets added to D8Farore_IdlePoseByDir:
;   Idle(-6) -> WalkA(-5) -> Idle(-6) -> WalkB(-5)
D8Farore_WalkPhaseOff:
  db $00, $01, $00, $02
D8Farore_SitPoseByDir:
  db $0D, $0C, $0E, $0F

; Matches vanilla Sprite_TimersAndOAM .OAM_priority ($0684B9)
D8Farore_FloorPrio:
  db $20, $10, $30, $30

; 8 connected placement candidates per Link facing (0=U, 1=D, 2=L, 3=R), all multiples of 8px:
;   0: 24px behind, 1: 16px behind, 2-3: +-16px diag behind, 4: 32px behind,
;   5: tight diag behind, 6-7: +-16px beside Link (doorway/stairs fallback)
D8Farore_JoinDx:
  dw   0,   0, -16,  16,   0, -16, -16,  16 ; Link facing Up    ($2F=0)
  dw   0,   0, -16,  16,   0, -16, -16,  16 ; Link facing Down  ($2F=2)
  dw  24,  16,  24,  24,  32,  16,   0,   0 ; Link facing Left  ($2F=4)
  dw -24, -16, -24, -24, -32, -16,   0,   0 ; Link facing Right ($2F=6)
D8Farore_JoinDy:
  dw  24,  16,  24,  24,  32,  16,   0,   0 ; Link facing Up    ($2F=0)
  dw -24, -16, -24, -24, -32, -16,   0,   0 ; Link facing Down  ($2F=2)
  dw   0,   0, -16,  16,   0, -16, -16,  16 ; Link facing Left  ($2F=4)
  dw   0,   0, -16,  16,   0, -16, -16,  16 ; Link facing Right ($2F=6)

; 16-entry D8 Farore OAM pose tables (using remapped D8 Slot-2 tiles:
;   $A8=FrontHead, $AA=FrontStand, $AC=BackStand,
;   $80=SideHead(L), $82=FrontStep, $84=BackHead, $A0=BackStep)
; Props omit priority bits ($0D = OBJ6+Page1, $4D = H-flip+OBJ6+Page1);
; D8Farore_Draw ORs ($05 & #$30) for layer-accurate priority.
D8Farore_HeadChr:
  db $A8, $A8, $A8 ; $00-$02 Down (Idle, WalkA, WalkB)
  db $84, $84, $84 ; $03-$05 Up   (Idle, WalkA, WalkB)
  db $80, $80, $80 ; $06-$08 Left (Idle, WalkA, WalkB)
  db $80, $80, $80 ; $09-$0B Right(Idle, WalkA, WalkB)
  db $A8, $84, $80, $80 ; $0C-$0F Sit/Hold (D, U, L, R)

D8Farore_HeadProp:
  db $0D, $0D, $0D
  db $0D, $0D, $0D
  db $0D, $0D, $0D
  db $4D, $4D, $4D
  db $0D, $0D, $0D, $4D

D8Farore_HeadDx:
  db  0,  0,  0
  db  0,  0,  0
  db  0,  0,  0
  db  0,  0,  0
  db  0,  0,  0,  0

D8Farore_HeadDy:
  db -1,  0,  0
  db -1,  0,  0
  db -1,  0,  0
  db -1,  0,  0
  db  1,  1,  1,  1

D8Farore_BodyChr:
  db $AA, $82, $82 ; $00-$02 Down (Stand, StepR, StepL)
  db $AC, $A0, $A0 ; $03-$05 Up   (Stand, StepR, StepL)
  db $AA, $82, $82 ; $06-$08 Left (Stand, StepA, StepB)
  db $AA, $82, $82 ; $09-$0B Right(Stand, StepA, StepB)
  db $AA, $AC, $AA, $AA ; $0C-$0F Sit/Hold (D, U, L, R)

D8Farore_BodyProp:
  db $0D, $0D, $4D
  db $0D, $0D, $4D
  db $0D, $0D, $4D
  db $0D, $4D, $0D
  db $0D, $0D, $0D, $0D

D8Farore_BodyDx:
  db  0,  0,  0
  db  0,  0,  0
  db  0,  0,  0
  db  0,  0,  0
  db  0,  0,  0,  0

D8Farore_BodyDy:
  db 11, 11, 11
  db 11, 11, 11
  db 11, 11, 11
  db 11, 11, 11
  db 12, 12, 12, 12

D8Farore_FollowEnd:
assert pc() <= $6AE000, "Bank $6A D8Farore follow exceeded $6AD000-$6ADFFF"
pullpc
