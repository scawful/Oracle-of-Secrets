!GARRISON_WIND_BELL_DEFINED = 1
!D8Farore_A6WorldX = $0C38
!D8Farore_A6WorldY = $1440
!D8Farore_A6Layer  = 0
; Indoor off-plate [A]-talk message ID. $FFFF suppresses speech until scawful
; approves a dedicated indoor companion line (TOWER_OFF_PLATE_TEXT_1211.md:
; $0070 is the Castle Meadow Blade telepathy line and must not fire in D8).
!D8Farore_OffPlateMsg = $FFFF

; Regular ALTTP follower breadcrumb ring buffer (reuses vanilla $7E1A00..$7E1A77
; and $02CF/$02D3 while $7EF3CC == 0, which always holds in D8):
;   $1A00..$1A13 = TrailYL (20 entries)   $1A14..$1A27 = TrailYH (20 entries)
;   $1A28..$1A3B = TrailXL (20 entries)   $1A3C..$1A4F = TrailXH (20 entries)
;   $1A50..$1A63 = TrailZ  (20 entries)   $1A64..$1A77 = TrailAttr ($10 | floor<<2 | dir)
;   $02CF        = Read index R (0..19)   $02D3        = Write index W (0..19)
;   SprMiscA,X   = 0 unseeded/catch-up, 1 seeded breadcrumb trail active
!D8Farore_TrailSize = $14             ; 20 entries (matches vanilla Follower_BasicMover)
!D8Farore_TrailLag  = $0F             ; 15 steps behind Link (~22.5px, exact vanilla SBC #$0F)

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
  ; preserve Playable Farore's facing (D8Farore_LastDir) and re-seed trail.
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

  ; Royal Garrison Wind-Bell gallery: stay grounded in East gallery across
  ; wooden louvers (never chase/teleport across louvers) and run Wind-Bell tick.
  JSL GarrisonBell_IsRoom : BCC .not_garrison
    JSL GarrisonBell_Tick
    JSR D8Farore_ApplyRestingPose
    JMP .done
  .not_garrison

  ; --- Active Hold-on-Plate / Grounded Sitting state ---
  LDA.l D8Farore_HoldActive : BNE + : JMP .not_holding : +
    LDA.l D8Farore_HoldRoomLo : CMP.b $A0 : BEQ .hold_same_room
      LDA.b #$00 : STA.l D8Farore_HoldActive
      STZ.w SprMiscA,X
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
    STZ.w SprMiscA,X                  ; re-seed trail cleanly on resume
    JSR D8Farore_ApplyIdlePose
    BRL .follow_check_idle

  .not_holding
  ; Check manual [A] Hold-on-Plate latch or NPC talk when Link stands beside Farore
  LDA.l D8Farore_HoldTouchGrace : BEQ + : BRL .follow_check_idle : +
  LDA.b $5D : BEQ + : JMP .hold : +
  LDA.w SprFloor,X : CMP.b $EE : BEQ + : BRL .follow_check_idle : +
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
if !D8Farore_OffPlateMsg != $FFFF
    LDY.b #(!D8Farore_OffPlateMsg>>8) : LDA.b #(!D8Farore_OffPlateMsg&$FF)
    JSL Sprite_ShowMessageUnconditional
endif
    JMP .done

  .follow_check_idle
  LDA.b $5D : ORA.b $5B : BEQ + : JMP .hold : + ; hold safe idle pose during pit pull/fall or special Link state
  LDA.l $7EF3CC : BEQ + : JMP .catchup_check : + ; defensive guard: never touch ring if vanilla follower active
  LDA.w SprMiscA,X : BNE .trail_active
    JMP .catchup_check

; -----------------------------------------------------------------------------
; Active Regular-Follower Breadcrumb Trail ($7E1A00..$7E1A77, $02CF/$02D3)
; -----------------------------------------------------------------------------
.trail_active
  ; Validate ring indices and ensure Farore still stands near ring[R] (<= 4px).
  LDY.w $02CF : CPY.b #!D8Farore_TrailSize : BCC + : JMP .trail_reset : +
  LDA.w $02D3 : CMP.b #!D8Farore_TrailSize : BCC + : JMP .trail_reset : +
  JSR .position                       ; $08=Fx, $0A=Fy
  LDA.w $1A28,Y : STA.b $00
  LDA.w $1A3C,Y : STA.b $01
  LDA.w $1A00,Y : STA.b $02
  LDA.w $1A14,Y : STA.b $03
  REP #$20
  LDA.b $08 : SEC : SBC.b $00 : BPL + : EOR.w #$FFFF : INC : +
  CMP.w #$0005 : BCC + : SEP #$20 : JMP .trail_reset : +
  LDA.b $0A : SEC : SBC.b $02 : BPL + : EOR.w #$FFFF : INC : +
  CMP.w #$0005 : BCC + : SEP #$20 : JMP .trail_reset : +
  SEP #$20

  ; Record Link's grounded step relative to ring[W]. In ALTTP, $24 (LINKZ) is
  ; $FF (or $00) while grounded and $01..$EF while airborne (matches $09:A11A).
  LDA.b $24 : BEQ .link_grounded
  CMP.b #$F0 : BCS .link_grounded
    BRL .trail_check_step
.link_grounded
  LDY.w $02D3
  LDA.w $1A28,Y : STA.b $00
  LDA.w $1A3C,Y : STA.b $01
  LDA.w $1A00,Y : STA.b $02
  LDA.w $1A14,Y : STA.b $03
  REP #$20
  ; Reject room-wrap or >16px teleport jumps into catch-up mode.
  LDA.b $22 : EOR.b $00 : AND.w #$FE00 : BEQ + : SEP #$20 : JMP .trail_reset : +
  LDA.b $20 : EOR.b $02 : AND.w #$FE00 : BEQ + : SEP #$20 : JMP .trail_reset : +
  LDA.b $22 : SEC : SBC.b $00 : STA.b $04
  BPL + : EOR.w #$FFFF : INC : +
  STA.b $08                           ; |dx|
  CMP.w #$0011 : BCC + : SEP #$20 : JMP .trail_reset : +
  LDA.b $20 : SEC : SBC.b $02 : STA.b $06
  BPL + : EOR.w #$FFFF : INC : +
  STA.b $0A                           ; |dy|
  CMP.w #$0011 : BCC + : SEP #$20 : JMP .trail_reset : +
  ORA.b $08 : BNE .record_step
  SEP #$20
  BRA .trail_check_step

.record_step
  SEP #$20
  ; Tie-break 45-degree diagonal with Link's facing ($2F >> 1).
  LDA.b $2F : AND.b #$06 : LSR A : STA.b $00
  JSR D8Farore_DirFromDelta           ; A = stepDir (0..3)
  STA.b $01
  LDA.b $EE : AND.b #$03 : ASL #2 : ORA.b #$10 : ORA.b $01
  STA.b $02                           ; TrailAttr = $10 | floor<<2 | dir
  LDY.w $02D3 : INY : CPY.b #!D8Farore_TrailSize : BNE + : LDY.b #$00 : +
  ; Never overwrite unread R slot if Farore is pit-blocked.
  CPY.w $02CF : BEQ .trail_check_step
  STY.w $02D3
  LDA.b $20 : STA.w $1A00,Y
  LDA.b $21 : STA.w $1A14,Y
  LDA.b $22 : STA.w $1A28,Y
  LDA.b $23 : STA.w $1A3C,Y
  LDA.b #$00 : STA.w $1A50,Y
  LDA.b $02 : STA.w $1A64,Y

.trail_check_step
  ; Compute buffered = (W - R + 20) mod 20. Advance R iff buffered >= 15 (vanilla lag).
  LDA.w $02D3 : SEC : SBC.w $02CF
  BPL + : CLC : ADC.b #!D8Farore_TrailSize : +
  CMP.b #!D8Farore_TrailLag : BCS .trail_advance
    ; Resting at trailing lag: if floor mismatches (e.g. Link dropped off a ledge
    ; without walking stairs), tick 45-frame rejoin; otherwise hold directional idle.
    LDA.w SprFloor,X : CMP.b $EE : BEQ + : JMP .layer_mismatch : +
    LDA.b #$00 : STA.l D8Farore_StuckTimer
    JSR D8Farore_ApplyIdlePose
    JMP .done

.trail_advance
  LDY.w $02CF : INY : CPY.b #!D8Farore_TrailSize : BNE + : LDY.b #$00 : +
  LDA.w $1A64,Y : PHA                 ; stack[2] = Tattr
  PHY                                 ; stack[1] = nextR
  LDA.w $1A28,Y : STA.b $08
  LDA.w $1A3C,Y : STA.b $09
  LDA.w $1A00,Y : STA.b $0A
  LDA.w $1A14,Y : STA.b $0B

  ; Pit-only safety probe at lower foot (Tx+8, Ty+16) AND mid-foot (Tx+8, Ty+12)
  ; on Tfloor so Farore never steps onto or overhangs a vanilla pit ($20) or a
  ; ForcedDropPit ($E3, e.g. Room $A6's NW top-left boss drop hole), while keeping
  ; 16px bridges and doorways walkable.
  REP #$20
  LDA.b $08 : CLC : ADC.w #$0008 : STA.b $02
  LDA.b $0A : CLC : ADC.w #$0010 : STA.b $00
  SEP #$20
  LDA $02,S : LSR #2 : AND.b #$03     ; Tfloor
  PHX : JSL Sprite_GetTileAttr : PLX
  LDA.w $0FA5
  CMP.b #$20 : BEQ .trail_pit_blocked
  CMP.b #$E3 : BEQ .trail_pit_blocked
  REP #$20
  LDA.b $08 : CLC : ADC.w #$0008 : STA.b $02
  LDA.b $0A : CLC : ADC.w #$000C : STA.b $00
  SEP #$20
  LDA $02,S : LSR #2 : AND.b #$03     ; Tfloor
  PHX : JSL Sprite_GetTileAttr : PLX
  LDA.w $0FA5
  CMP.b #$20 : BEQ .trail_pit_blocked
  CMP.b #$E3 : BNE .trail_commit
.trail_pit_blocked
    PLY : PLA
    JSR D8Farore_ApplyIdlePose
    JMP .stuck_tick

.trail_commit
  PLY                                 ; Y = nextR (stack[1] = Tattr)
  ; Load target (Tx, Ty) -> ($00, $02) and advance R = nextR.
  LDA.w $1A28,Y : STA.b $00
  LDA.w $1A3C,Y : STA.b $01
  LDA.w $1A00,Y : STA.b $02
  LDA.w $1A14,Y : STA.b $03
  STY.w $02CF                         ; advance R = nextR

  ; Delta = target ($00,$02) - current (SprX,SprY)
  REP #$20
  LDA.w SprX,X : AND.w #$00FF : STA.b $04
  LDA.w SprXH,X : AND.w #$00FF : XBA : ORA.b $04 : STA.b $04
  LDA.b $00 : SEC : SBC.b $04 : STA.b $04
  BPL + : EOR.w #$FFFF : INC : +
  STA.b $08                           ; |sdx|

  LDA.w SprY,X : AND.w #$00FF : STA.b $06
  LDA.w SprYH,X : AND.w #$00FF : XBA : ORA.b $06 : STA.b $06
  LDA.b $02 : SEC : SBC.b $06 : STA.b $06
  BPL + : EOR.w #$FFFF : INC : +
  STA.b $0A                           ; |sdy|
  SEP #$20

  ; Commit new grounded position & per-step floor from trail entry.
  LDA.b $00 : STA.w SprX,X
  LDA.b $01 : STA.w SprXH,X
  LDA.b $02 : STA.w SprY,X
  LDA.b $03 : STA.w SprYH,X
  PLA : STA.b $01                     ; $01 = Tattr
  LSR #2 : AND.b #$03 : STA.w SprFloor,X
  LDA.b #$00 : STA.l D8Farore_StuckTimer

  ; Resolve step facing (actual step delta; tie-break with stored breadcrumb dir).
  LDA.b $01 : AND.b #$03 : STA.b $00
  JSR D8Farore_DirFromDelta
  JMP .store_walk_dir

.trail_reset
  STZ.w SprMiscA,X

; -----------------------------------------------------------------------------
; Unseeded / Catch-up Mode (after L-swap across a room, chasm jump, or reset)
; -----------------------------------------------------------------------------
.catchup_check
  LDA.w SprFloor,X : CMP.b $EE : BEQ .catchup_same_layer

.layer_mismatch
  STZ.w SprMiscA,X
  JSR D8Farore_ApplyIdlePose
.stuck_tick
  LDA.l D8Farore_StuckTimer : INC : STA.l D8Farore_StuckTimer
  CMP.b #$2D : BCC .done_jmp
    LDA.b #$00 : STA.l D8Farore_StuckTimer
    JSL D8Farore_JoinBehind
.done_jmp
  JMP .done

.catchup_same_layer
  JSR .position
  REP #$20
  LDA.b $22 : SEC : SBC.b $08 : BPL + : EOR.w #$FFFF : INC : +
  STA.b $00
  LDA.b $20 : SEC : SBC.b $0A : BPL + : EOR.w #$FFFF : INC : +
  CMP.b $00 : BCS + : LDA.b $00 : +
  STA.b $00                           ; max(|dx|, |dy|)
  CMP.w #$0021 : BCS .catchup_walk
    ; Within 32px on same floor -> seed breadcrumb trail cleanly and rest idle!
    SEP #$20
    LDA.b #$00 : STA.l D8Farore_StuckTimer
    JSR D8Farore_SeedTrail
    JSR D8Farore_ApplyIdlePose
    JMP .done

.catchup_walk
  ; Collision-checked 1px/f (or 2px/f when >= 49px) approach until within <= 24px.
  ; Stack[2] = moved_bits (01=W, 02=E, 04=N, 08=S), Stack[1] = remaining substeps.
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
  LDA $02,S : ORA.b #$01 : STA $02,S  ; bit 0 = moved West
  BRA .try_y
.right
  CMP.w #$0015 : BCC .try_y
  INC.b $08
  SEP #$20
  JSL D8Farore_CheckFootprintLong : BCS .retry_y
  JSR .commit
  LDA $02,S : ORA.b #$02 : STA $02,S  ; bit 1 = moved East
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
  LDA $02,S : ORA.b #$04 : STA $02,S  ; bit 2 = moved North
  BRA .substep_next
.down
  CMP.w #$0015 : BCC .substep_next
  INC.b $0A
  SEP #$20
  JSL D8Farore_CheckFootprintLong : BCS .substep_next
  JSR .commit
  LDA $02,S : ORA.b #$08 : STA $02,S  ; bit 3 = moved South

.substep_next
  SEP #$20
  LDA $01,S : DEC : STA $01,S : BEQ + : BRL .substep_loop : +

  PLY                                 ; discard remaining substeps (0)
  PLA                                 ; pull moved_bits -> Z set iff 0
  BNE .did_move
    JSR D8Farore_ApplyIdlePose
    BRL .stuck_tick

.did_move
  STA.b $06                           ; save moved_bits (01=W, 02=E, 04=N, 08=S)
  LDA.b #$00 : STA.l D8Farore_StuckTimer

  ; If catch-up closed within <= 24px, lock onto the breadcrumb trail right away.
  JSR .position
  REP #$20
  LDA.b $22 : SEC : SBC.b $08 : BPL + : EOR.w #$FFFF : INC : +
  STA.b $00
  LDA.b $20 : SEC : SBC.b $0A : BPL + : EOR.w #$FFFF : INC : +
  CMP.b $00 : BCS + : LDA.b $00 : +
  CMP.w #$0019
  SEP #$20
  BCS .resolve_catchup_dir
    LDA.b $06 : PHA
    JSR D8Farore_SeedTrail
    PLA : STA.b $06

.resolve_catchup_dir
  ; Resolve 4-way facing from actual movement (no moonwalking on wall slides):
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
  LDA.l D8Farore_WalkPhaseOff,X       ; 0=Idle, 1=WalkA, 0=Idle, 2=WalkB
  CLC : ADC.b $07
  PLX
  STA.w SprGfx,X
  BRA .done

.hold
  ; Keep SprMiscA,X intact across transient special states ($5D != 0); any
  ; teleport/pit-respawn jump will auto-reset on resume via the >16px guard.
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

; Resolves 4-way facing (0=Up, 1=Down, 2=Left, 3=Right) from 16-bit signed
; deltas ($04=dx, $06=dy) and magnitudes ($08=|dx|, $0A=|dy|).
; On exact 45-degree diagonal or zero delta, returns fallback dir in $00 (0..3).
; Entry/Exit: M/X=8, DBR=$00, preserves X/Y.
D8Farore_DirFromDelta:
{
  REP #$20
  LDA.b $08 : ORA.b $0A : BEQ .fallback
  LDA.b $08 : CMP.b $0A : BEQ .fallback
  BCC .vertical
    LDA.b $04 : BMI .left
      SEP #$20 : LDA.b #$03 : RTS     ; Right
    .left
      SEP #$20 : LDA.b #$02 : RTS     ; Left
.vertical
    LDA.b $06 : BMI .up
      SEP #$20 : LDA.b #$01 : RTS     ; Down
    .up
      SEP #$20 : LDA.b #$00 : RTS     ; Up
.fallback
  SEP #$20
  LDA.b $00 : AND.b #$03
  RTS
}

; Seeds the 20-entry vanilla follower ring ($7E1A00..$7E1A77, $02CF=0, $02D3=N)
; linearly from Farore (SprX/Y,X) to Link ($22,$20) using exact integer Bresenham
; stepping so room entry and trail handoffs never jump or stall.
; Entry/Exit: M/X=8, DBR=$00, preserves X. Clobbers $00..$0B, Y.
D8Farore_SeedTrail:
{
  LDA.l $7EF3CC : BEQ + : RTS : +     ; never clobber an active vanilla follower
  LDA.w SprX,X  : STA.b $08
  LDA.w SprXH,X : STA.b $09
  LDA.w SprY,X  : STA.b $0A
  LDA.w SprYH,X : STA.b $0B

  STZ.b $02                           ; bit0: dx<0, bit1: dy<0
  REP #$20
  LDA.b $22 : EOR.b $08 : AND.w #$FE00 : BEQ + : SEP #$20 : RTS : +
  LDA.b $20 : EOR.b $0A : AND.w #$FE00 : BEQ + : SEP #$20 : RTS : +
  LDA.b $22 : SEC : SBC.b $08 : BPL .dx_pos
    EOR.w #$FFFF : INC
    SEP #$20 : INC.b $02 : REP #$20   ; set bit 0 (dx < 0)
.dx_pos
  CMP.w #$0021 : BCC + : SEP #$20 : RTS : +
  STA.b $04                           ; |dx| (0..32)
  LDA.b $20 : SEC : SBC.b $0A : BPL .dy_pos
    EOR.w #$FFFF : INC
    SEP #$20 : INC.b $02 : INC.b $02 : REP #$20 ; set bit 1 (dy < 0) without clobbering A
.dy_pos
  CMP.w #$0021 : BCC + : SEP #$20 : RTS : +
  SEP #$20
  STA.b $05                           ; |dy| (0..32)

  ; dist = max(|dx|, |dy|). Seed span N = 0 if 0, 14 if >= 20, else dist - dist/4.
  CMP.b $04 : BCS + : LDA.b $04 : +
  BEQ .n_ready
  CMP.b #$14 : BCC .scale_n
    LDA.b #$0E : BRA .n_ready
.scale_n
  STA.b $00
  LSR #2 : STA.b $01
  LDA.b $00 : SEC : SBC.b $01
  BNE + : INC : +
  CMP.b #$0F : BCC .n_ready
    LDA.b #$0E
.n_ready
  STA.b $06                           ; $06 = N (0..14)

  ; TrailAttr = $10 | (floor << 2) | dir
  LDA.l D8Farore_LastDir : AND.b #$03 : STA.b $07
  LDA.b $EE : AND.b #$03 : ASL #2 : ORA.b #$10 : ORA.b $07
  STA.b $07

  STZ.w $02CF                         ; R = 0
  LDA.b $06 : STA.w $02D3             ; W = N
  LDA.b #$01 : STA.w SprMiscA,X       ; trail active

  STZ.b $00                           ; errX = 0
  STZ.b $01                           ; errY = 0
  LDY.b #$00
.seed_loop
  CPY.b $06 : BEQ .seed_end_exact
  LDA.b $0A : STA.w $1A00,Y
  LDA.b $0B : STA.w $1A14,Y
  LDA.b $08 : STA.w $1A28,Y
  LDA.b $09 : STA.w $1A3C,Y
  LDA.b #$00 : STA.w $1A50,Y
  LDA.b $07 : STA.w $1A64,Y

  ; Bresenham X step
  LDA.b $00 : CLC : ADC.b $04
.adj_x
  CMP.b $06 : BCC .adj_x_done
  SEC : SBC.b $06
  PHA
  LDA.b $02 : LSR A : BCS .dec_x
    REP #$20 : INC.b $08 : SEP #$20 : BRA .adj_x_next
.dec_x
    REP #$20 : DEC.b $08 : SEP #$20
.adj_x_next
  PLA
  BRA .adj_x
.adj_x_done
  STA.b $00

  ; Bresenham Y step
  LDA.b $01 : CLC : ADC.b $05
.adj_y
  CMP.b $06 : BCC .adj_y_done
  SEC : SBC.b $06
  PHA
  LDA.b $02 : BIT.b #$02 : BNE .dec_y
    REP #$20 : INC.b $0A : SEP #$20 : BRA .adj_y_next
.dec_y
    REP #$20 : DEC.b $0A : SEP #$20
.adj_y_next
  PLA
  BRA .adj_y
.adj_y_done
  STA.b $01

  INY
  BRA .seed_loop

.seed_end_exact
  LDA.b $20 : STA.w $1A00,Y
  LDA.b $21 : STA.w $1A14,Y
  LDA.b $22 : STA.w $1A28,Y
  LDA.b $23 : STA.w $1A3C,Y
  LDA.b #$00 : STA.w $1A50,Y
  LDA.b $07 : STA.w $1A64,Y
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

; Generalized partner-swap / hold allowlist (D8 Sky Tower + Garrison Wind-Bell).
; Out: C=1 allowed (A=$01 D8 Tower, A=$02 Garrison Wind-Bell), C=0 disallowed (A=$00).
; Preserves X, Y, DBR, and P bits except N/Z/C.
D8Farore_IsPartnerAllowlisted:
{
  PHP : PHB : PEA $0000 : PLB : PLB
  SEP #$30
  LDA.b $1B : BEQ .no
  LDA.w $040C : CMP.b #$04 : BNE .check_garrison
  LDA.l $7EF37A : AND.b #$80 : BNE .no
    LDA.b #$01 : PLB : PLP : SEC : RTL
.check_garrison
  JSL GarrisonBell_IsRoom : BCC .no
    LDA.b #$02 : PLB : PLP : SEC : RTL
.no
  LDA.b #$00 : PLB : PLP : CLC : RTL
}

; Called by FaroreSwap_RestoreLink (Y = companion slot, M/X=8, DBR=$00).
; Preserves Playable Farore's facing ($2F) on conversion to sprite, grounds
; SprHeight=0, clears trail latch so next follow tick re-seeds cleanly, syncs
; render coords/priority, and latches seated HoldActive if restored on a plate
; (D8 Tower) or floor treadle (Garrison Wind-Bell gallery).
; Out: C=1 latched, C=0 not latched. Preserves X and Y.
D8Farore_CheckPlateAutoLatch:
{
  PHP : PHB : PEA $0000 : PLB : PLB
  SEP #$30
  JSL D8Farore_IsPartnerAllowlisted : BCC .no
  PHX
  TYX
  STZ.w SprHeight,X
  STZ.w SprMiscA,X
  LDA.b #$00 : STA.l D8Farore_Reserved
  LDA.b $2F : AND.b #$06 : LSR A
  STA.l D8Farore_LastDir
  STA.w SprMiscC,X
  JSL GarrisonBell_IsRoom : BCC .probe_d8
    JSL GarrisonBell_IsSpriteOnTreadle : BCS .do_latch
.probe_d8
  JSR D8Farore_ProbeSpriteOnPlate
  BCC .not_plate
.do_latch
    LDA.b #$01 : STA.l D8Farore_HoldActive
    LDA.b $A0  : STA.l D8Farore_HoldRoomLo
    LDA.b #$18 : STA.l D8Farore_HoldTouchGrace
    LDA.b #$00 : STA.l D8Farore_StuckTimer
    LDA.b #$01 : STA.w $0642
    LDA.b #$2B : STA.w $012F
    JSR D8Farore_ApplySitPose
    JSR D8Farore_SyncRenderStateLocal
    JSL GarrisonBell_OnSwapBackLatch
    PLX
    PLB : PLP : SEC : RTL
.not_plate
  JSR D8Farore_ApplyIdlePose
  JSR D8Farore_SyncRenderStateLocal
  JSL GarrisonBell_OnSwapBackRelease
  PLX
.no
  PLB : PLP : CLC : RTL
}

; Queried by RoomTag_SomariaSocketDoor ($24) in Dungeons/custom_tag.asm.
; In D8 Tower: C=1 iff Farore is actively holding a floor plate in this room.
; In Garrison Wind-Bell gallery: C=1 iff the brass bell is latched on its stay.
; Preserves DBR, D, X, Y, M/X widths, and Carry reports gate-held state.
D8Farore_IsHoldingPlate:
{
  PHP : PHB : PEA $0000 : PLB : PLB
  SEP #$30
  JSL GarrisonBell_IsRoom : BCC .check_d8
    JSL GarrisonBell_IsBellLatched : BCC .no
      PLB : PLP : SEC : RTL
.check_d8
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
; from Link's $2F, seeds the breadcrumb trail immediately, and syncs render
; coords/priority so frame 1 never pops or glitches. Never places on pits.
D8Farore_JoinBehind:
{
  PHP : PHB : PEA $0000 : PLB : PLB
  SEP #$30
  ; In Garrison Wind-Bell gallery, stage Farore on accessible East gallery
  ; ground across the wooden louvers instead of behind Link.
  JSL GarrisonBell_IsRoom : BCC .d8_join
    JSL GarrisonBell_Tick
    JSR D8Farore_SyncRenderStateLocal
    PLB : PLP : RTL
.d8_join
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
  JSR D8Farore_SeedTrail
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

; Called from D8Farore_Frame .wait during non-settled submodules ($11 != 0).
; On intra-room quadrant door scrolls ($10==$07, $11==$01 Module07_01_IntraroomTransition,
; e.g. $91 SW->SE or $A6 SW->NW) while actively following (not holding a plate,
; not L-swapped), hide Farore cleanly inside the doorway so she never freezes on
; the old side and immediately rejoins behind Link on the first settled frame in
; the new quadrant. Pit holewarp fades ($11==$06/$07/$08 in $A6) keep her visibly
; waiting at the safe edge of the hole until $A0 changes to $0096.
D8Farore_OnTransitionWait:
{
  PHP : PHB : PEA $0000 : PLB : PLB
  SEP #$30
  JSL GarrisonBell_OnTransitionWait
  LDA.b $10 : CMP.b #$07 : BNE .done
  LDA.b $11 : CMP.b #$01 : BNE .done
  LDA.l D8Farore_HoldActive : BNE .done
  LDA.l $7F5F6F : BNE .done           ; FaroreSwap_Active: keep Parked Link at saved spot
    STZ.w SprMiscB,X
    STZ.w SprMiscA,X
    LDA.b #$00 : STA.l D8Farore_StuckTimer
.done
  PLB : PLP : RTL
}

; Mirror Playable Farore's live facing ($2F) into D8Farore_LastDir while L-swapped
; and arm D8Farore_Reserved + clear SprMiscA so conversion back to companion is seamless.
; Preserves Parked Link pose ($10..$13) in SprGfx,X (defaulting to $11 Down if unset).
; In Garrison Wind-Bell gallery, ticks treadle & wooden louvers live as Farore walks.
D8Farore_SyncFromPlayable:
{
  PHP : PHB : PEA $0000 : PLB : PLB
  SEP #$30
  LDA.b $2F : AND.b #$06 : LSR A
  STA.l D8Farore_LastDir
  STA.w SprMiscC,X
  STZ.w SprMiscA,X
  STZ.w SprHeight,X
  STZ.w SprFrame,X
  LDA.w SprGfx,X : CMP.b #$10 : BCC .default_link_pose
  CMP.b #$14 : BCC .pose_ok
.default_link_pose
  LDA.b #$11 : STA.w SprGfx,X         ; Parked Link Down Idle fallback
.pose_ok
  LDA.b #$01 : STA.l D8Farore_Reserved
  JSL GarrisonBell_IsRoom : BCC .sync_done
    JSL GarrisonBell_Tick
.sync_done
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
; - Uses layer-matched OAM priority ($05 & #$30) and true v8 MC7 side-profile
;   body tiles ($A6 Stand, $AE Stride A, $E8 Stride B) for Left/Right poses.
; Preserves DP $00..$05, X, Y, DBR, and P for D8Farore_DrawGroundShadow.
; Returns C=1 iff current room is a D8 Farore member OR Garrison Wind-Bell gallery.
D8Farore_IsDrawMember:
{
  JSL D8Farore_IsMember : BCS .yes
  JSL GarrisonBell_IsRoom
.yes
  RTS
}

D8Farore_Draw:
{
  PHP : PHB : PEA $0000 : PLB : PLB
  SEP #$30
  JSR D8Farore_IsDrawMember : BCC .early_done
  JSL D8Farore_HideInBossArena : BCS .early_done
  JSL Sprite_PrepOamCoord : BCC +
.early_done
    PLB : PLP : RTL
+
  JSL Sprite_OAM_AllocateDeferToPlayer

  LDA.w SprGfx,X : CLC : ADC.w SprFrame,X
  CMP.b #$14 : BCC + : LDA.b #$00 : +
  STA.b $06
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

if defined("GARRISON_WIND_BELL_DEFINED")
  JSL GarrisonBell_IsRoom : BCC .done
    JSL GarrisonBell_DrawVisuals
endif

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
  JSR D8Farore_IsDrawMember : BCC .done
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
;   Idle -> WalkA -> Idle -> WalkB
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
  dw   0,   0, -16,  16,   0, -16, -24,  24 ; Link facing Left  ($2F=4, +-24px clears 24px sprite height)
  dw   0,   0, -16,  16,   0, -16, -24,  24 ; Link facing Right ($2F=6, +-24px clears 24px sprite height)

; 20-entry D8 Farore ($00..$0F) + Parked Idle Link ($10..$13) OAM pose tables:
;   Slot 2 ($5800..$5BFF):
;     $A8=FrontHead, $AA=FrontStand, $AC=BackStand,
;     $80=SideHead(L, v8), $82=FrontStep, $84=BackHead, $A0=BackStep,
;     $A6=SideStand(L, v8 MC7), $AE=SideStrideA(L, v8 MC7)
;   Slot 3 ($5C00..$5FFF):
;     $E8=SideStrideB(L, v8 MC7)
;     $CA/$CC=LinkDown Head/Body, $CE/$EA=LinkUp Head/Body, $EC/$EE=LinkSide(R) Head/Body
; Props omit priority bits ($0D = OBJ6+Page1, $4D = H-flip+OBJ6+Page1);
; D8Farore_Draw ORs ($05 & #$30) for layer-accurate priority.
D8Farore_HeadChr:
  db $A8, $A8, $A8 ; $00-$02 Down (Idle, WalkA, WalkB)
  db $84, $84, $84 ; $03-$05 Up   (Idle, WalkA, WalkB)
  db $80, $80, $80 ; $06-$08 Left (Idle, WalkA, WalkB)
  db $80, $80, $80 ; $09-$0B Right(Idle, WalkA, WalkB)
  db $A8, $84, $80, $80 ; $0C-$0F Sit/Hold (D, U, L, R)
  db $CE, $CA, $EC, $EC ; $10-$13 Parked Link Idle (U, D, L, R)

D8Farore_HeadProp:
  db $0D, $0D, $0D
  db $0D, $0D, $0D
  db $0D, $0D, $0D
  db $4D, $4D, $4D
  db $0D, $0D, $0D, $4D
  db $0D, $0D, $4D, $0D ; Link Side tiles face Right ($0D), H-flipped ($4D) for Left

D8Farore_HeadDx:
  db  0,  0,  0
  db  0,  0,  0
  db  0,  0,  0
  db  0,  0,  0
  db  0,  0,  0,  0
  db  0,  0,  0,  0

D8Farore_HeadDy:
  db -1,  0,  0
  db -1,  0,  0
  db -1,  0,  0
  db -1,  0,  0
  db  1,  1,  1,  1
  db  0,  0,  0,  0 ; Exact LinkOAM idle head Y+0

D8Farore_BodyChr:
  db $AA, $82, $82 ; $00-$02 Down (Stand, StepR, StepL)
  db $AC, $A0, $A0 ; $03-$05 Up   (Stand, StepR, StepL)
  db $A6, $AE, $E8 ; $06-$08 Left (SideStand, SideStrideA, SideStrideB)
  db $A6, $AE, $E8 ; $09-$0B Right(SideStand, SideStrideA, SideStrideB)
  db $AA, $AC, $A6, $A6 ; $0C-$0F Sit/Hold (D, U, L, R)
  db $EA, $CC, $EE, $EE ; $10-$13 Parked Link Idle (U, D, L, R)

D8Farore_BodyProp:
  db $0D, $0D, $4D ; $00-$02 Down (Stand, StepR, StepL H-flip)
  db $0D, $0D, $4D ; $03-$05 Up   (Stand, StepR, StepL H-flip)
  db $0D, $0D, $0D ; $06-$08 Left (unflipped facing Left)
  db $4D, $4D, $4D ; $09-$0B Right(H-flipped facing Right)
  db $0D, $0D, $0D, $4D ; $0C-$0F Sit/Hold (D, U, L unflipped, R H-flipped)
  db $0D, $0D, $4D, $0D ; $10-$13 Parked Link (U, D, R unflipped, L H-flipped)

D8Farore_BodyDx:
  db  0,  0,  0
  db  0,  0,  0
  db  0,  0,  0
  db  0,  0,  0
  db  0,  0,  0,  0
  db  0,  0,  0,  0

D8Farore_BodyDy:
  db 11, 11, 11
  db 11, 11, 11
  db 11, 11, 11
  db 11, 11, 11
  db 12, 12, 12, 12
  db  8,  8,  8,  8 ; Exact LinkOAM idle body Y+8 (boots align with $6C shadow at Y+17)

; 3 x 16x16 (384 B, 6 x 64 B rows) v8 MC7 side-profile body tiles facing Left,
; quantized from Masks/gfx/farore_link.4bpp (v8 MC15 -> colors 1..7, plane 3 = 0)
; to match farore_d8_low.4bpp and D8 OBJ6 Aux2[3] ($1BD50A) with zero pot bleed.
; Uploaded by farore_d8_graphics.asm to CHR $A6 ($5A60/$5B60), $AE ($5AE0/$5BE0),
; and $E8 ($5E80/$5F80).
D8Farore_SideBodyTiles:
  ; Block 0 ($A6): v8_side_stand (from farore_link $0400 sh=4, hflipped Left)
  db $00, $00, $00, $00, $01, $01, $03, $03, $07, $07, $06, $02, $04, $02, $0C, $06
  db $00, $00, $00, $00, $01, $00, $03, $00, $07, $00, $07, $00, $05, $00, $0F, $00
  db $00, $00, $00, $00, $F0, $F0, $18, $F8, $18, $F8, $30, $20, $18, $30, $6C, $78
  db $00, $00, $00, $00, $F0, $00, $F8, $00, $F8, $00, $F0, $00, $C8, $00, $BC, $00
  db $10, $0F, $0C, $07, $0F, $07, $07, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $1F, $00, $0F, $00, $08, $00, $07, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $0E, $FC, $3C, $F8, $F0, $E0, $E0, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $FE, $00, $FC, $00, $10, $00, $E0, $00, $00, $00, $00, $00, $00, $00, $00, $00
  ; Block 1 ($AE): v8_side_stride_a (from farore_link $0480 sh=3, hflipped Left)
  db $00, $00, $00, $00, $03, $03, $06, $07, $0F, $0F, $0F, $07, $08, $07, $10, $0F
  db $00, $00, $00, $00, $03, $00, $07, $00, $0F, $00, $0F, $00, $08, $00, $1F, $00
  db $00, $00, $00, $00, $E0, $E0, $30, $F0, $30, $30, $18, $10, $5C, $D8, $0C, $F8
  db $00, $00, $00, $00, $E0, $00, $F0, $00, $F0, $00, $E8, $00, $24, $00, $FC, $00
  db $30, $1F, $0C, $07, $3B, $19, $1C, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $3F, $00, $0F, $00, $27, $00, $1C, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $1E, $FC, $7C, $F8, $FC, $D8, $18, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $FE, $00, $FC, $00, $E4, $00, $18, $00, $00, $00, $00, $00, $00, $00, $00, $00
  ; Block 2 ($E8): v8_side_stride_b (from farore_link $45C0 sh=3, hflipped Left)
  db $00, $00, $00, $00, $03, $03, $06, $07, $08, $08, $18, $08, $11, $11, $13, $03
  db $00, $00, $00, $00, $03, $00, $07, $00, $0F, $00, $17, $00, $0F, $00, $1F, $00
  db $00, $00, $00, $00, $E0, $E0, $30, $F0, $B0, $F0, $E0, $C0, $30, $E0, $18, $F0
  db $00, $00, $00, $00, $E0, $00, $F0, $00, $F0, $00, $E0, $00, $10, $00, $F8, $00
  db $20, $1F, $18, $0F, $1B, $09, $0C, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $3F, $00, $1F, $00, $17, $00, $0C, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $38, $F0, $F0, $E0, $F0, $60, $60, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $F8, $00, $F0, $00, $90, $00, $60, $00, $00, $00, $00, $00, $00, $00, $00, $00
assert pc()-D8Farore_SideBodyTiles == $0180, "D8Farore_SideBodyTiles must be 384 B (3x16x16)"

D8Farore_FollowEnd:
assert pc() <= $6AE000, "Bank $6A D8Farore follow exceeded $6AD000-$6ADFFF"
pullpc

; Royal Garrison Wind-Bell Gate (Bank $2A tail $2AFB00-$2AFFFF, 1,280 B;
; strictly >= $2AFB00 so it never collides with Fortress D9 $2AF820-$2AFAFF).
pushpc
org $2AFB00 ; @manifest-org-bank=$2A
incsrc "Dungeons/garrison_wind_bell.asm"
assert pc() <= $2B0000, "Bank $2A Garrison Wind-Bell exceeded $2AFB00-$2AFFFF"
pullpc
