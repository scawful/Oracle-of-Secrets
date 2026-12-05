; The two authored room64 soldiers patrol while the blade is confiscated.
; Exact initial positions acquire transient markers; no extra sprite or SRAM.
; Bank $73 does not mirror LowRAM, so helpers bind DB=$00 explicitly and only
; map Bank $73 transiently around local ROM table reads.

!D3Prison_PatrolUpper = $E3
!D3Prison_PatrolLower = $E4

; Guard_Main entry: native M8/X8, DP0, DB05, X=sprite slot.
D3Prison_PatrolDispatch:
{
  ; Fast reject outside D3 Prison Room $0064 so castle/overworld $41-$43 guards
  ; skip 4 stack pushes + 2 nested JSLs every frame.
  LDA.b $A0 : CMP.b #$64 : BNE .fast_native
  LDA.b $1B : BEQ .fast_native
  LDA.b $A1 : BNE .fast_native
  PHP : PHX : PHY : PHB
  LDA.b #$00 : PHA : PLB
  JSL D3Prison_PatrolInit : BCC .native
  JSL D3Prison_GuardMain
  SEP #$30
  PLB : PLY : PLX : PLP
  JML $05C226 ; native RTS, with its original caller still on the stack
  .native
  PLB : PLY : PLX : PLP
  .fast_native
  LDA.w SprGfx, X : PHA
  JML $05C22B
}

; Public helper contract: native M8/X8, DP0, X=slot 0..15; A is scratch.
D3Prison_PatrolContext:
{
  PHP
  LDA.b $1B : CMP.b #$01 : BNE .no
  LDA.l $7E040C : CMP.b #$10 : BNE .no
  LDA.b $A1 : BNE .no
  LDA.b $A0 : CMP.b #$64 : BNE .no
  LDA.l $7E0E20, X : CMP.b #$41 : BNE .no
  LDA.l $7E0DD0, X : CMP.b #$09 : BNE .no
  LDA.l CastleAmbushFlags : AND.b #$0F
  CMP.b #!CastleAmbush_HasBeenCaptured : BNE .no
  LDA.l Sword : BNE .no
  JSL D3Prison_ShouldResumeCell : BCC .no
  PLP : SEC : RTL
  .no
  PLP : CLC : RTL
}

; C=1 only for an acquired patrol. Idempotent after the first room tick.
D3Prison_PatrolInit:
{
  PHP : PHB
  LDA.b #$00 : PHA : PLB
  JSL D3Prison_PatrolContext : BCC .no
  JSR D3Prison_PatrolOwned : BCS .yes
  LDA.w SprSubtype, X : BNE .no
  LDA.w SprXH, X : CMP.b #$08 : BNE .no
  LDA.w SprY, X : CMP.b #$60 : BNE .no
  LDA.w SprYH, X : CMP.b #$0C : BEQ .upper
  CMP.b #$0D : BNE .no
  LDA.w SprX, X : CMP.b #$80 : BNE .no
  LDA.b #!D3Prison_PatrolLower : STA.w SprSubtype, X
  LDA.b #$78 : STA.w SprY, X
  BRA .init
  .upper
  LDA.w SprX, X : CMP.b #$F0 : BNE .no
  LDA.b #!D3Prison_PatrolUpper : STA.w SprSubtype, X
  LDA.b #$80 : STA.w SprY, X
  .init
  STZ.w SprMiscC, X : STZ.w SprMiscE, X ; native direction0 = right
  STZ.w SprMiscD, X                    ; manual patrol animation phase
  STZ.w SprAction, X
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.b #$0B : STA.w SprGfx, X
  .yes
  PLB : PLP : SEC : RTL
  .no
  PLB : PLP : CLC : RTL
}

; Private M8/X8 predicate. Caller supplies LowRAM-mirrored DB=$00.
D3Prison_PatrolOwned:
{
  LDA.w SprSubtype, X : CMP.b #!D3Prison_PatrolUpper : BEQ .yes
  CMP.b #!D3Prison_PatrolLower : BNE .no
  .yes
  SEC : RTS
  .no
  CLC : RTS
}

D3Prison_PatrolUnfrozen:
{
  LDA.b $10 : CMP.b #$07 : BNE .no
  LDA.b $11 : ORA.w $02E4 : ORA.w $0FFC : ORA.w $0FC1
  BNE .no
  SEC : RTS
  .no
  CLC : RTS
}

; Action states in SprAction ($0D80, X):
;   0 = Patrol horizontally & scan sight strip (SprXSpeed = 1 when stepping)
;   3 = Alert pause (12 frames, whistle SFX3=$04, lock Link, raise halberd -2px)
;   4 = Fast chase toward Link (2 px/f, SprXSpeed = 2, halberd lunge thrust, 60f failsafe)
;       -> opens !Msg_GuardCaptureTaunt ($01CC)
;   5 = Post-dialogue arrest commit -> clear locks & D3Prison_PatrolCaught ($65)
D3Prison_GuardMain:
{
  JSL $05C676 ; Guard_HandleAllAnimation_long; preserves X and DB
  PHP : PHB
  SEP #$30
  LDA.b #$00 : PHA : PLB
  LDA.w SprAction, X : BEQ .state_patrol
  CMP.b #$03 : BEQ .state_alert
  CMP.b #$04 : BNE + : JMP .state_chase : +
  CMP.b #$05 : BNE + : JMP .state_commit : +
  STZ.w SprAction, X

  .state_patrol
  STZ.w SprXSpeed, X
  JSL D3Prison_PatrolStep
  JSL D3Prison_PatrolCanSee : BCC .done
  LDA.b #$03 : STA.w SprAction, X
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.b #$01 : STA.w $02E4 : STA.w $0FFC : STA.w $0FC1
  LDA.b #$0C : STA.w SprTimerA, X
  LDA.w $012F : BNE +
    LDA.b #$04 : STA.w $012F
  +
  STZ.w SprMiscD, X
  LDA.b #$00
  JSR D3Prison_PatrolFaceLink
  BRA .done

  .abort_locks
  STZ.w $02E4 : STZ.w $0FFC : STZ.w $0FC1
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  STZ.w SprAction, X
  .done
  PLB : PLP
  RTL

  .state_alert
  JSL D3Prison_PatrolContext : BCC .abort_locks
  JSR D3Prison_PatrolOwned : BCC .abort_locks
  LDA.b $10 : CMP.b #$07 : BNE .done
  LDA.b $11 : BNE .done
  LDA.b #$01 : STA.w $02E4 : STA.w $0FFC : STA.w $0FC1
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.b #$00
  JSR D3Prison_PatrolFaceLink
  DEC.w SprTimerA, X : BNE .done
  LDA.b #$04 : STA.w SprAction, X
  LDA.b #$02 : STA.w SprXSpeed, X
  LDA.b #$3C : STA.w SprTimerA, X
  BRA .done

  .state_commit
  JSL D3Prison_PatrolContext : BCC .abort_locks
  JSR D3Prison_PatrolOwned : BCC .abort_locks
  LDA.b $10 : CMP.b #$07 : BNE .done
  LDA.b $11 : BNE .done
  STZ.w $02E4 : STZ.w $0FFC : STZ.w $0FC1
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  STZ.w SprAction, X
  JSL D3Prison_PatrolCaught
  BRA .done

  .state_chase
  JSL D3Prison_PatrolContext : BCS + : JMP .abort_locks : +
  JSR D3Prison_PatrolOwned : BCS + : JMP .abort_locks : +
  LDA.b $10 : CMP.b #$07 : BEQ + : JMP .done : +
  LDA.b $11 : BEQ + : JMP .done : +
  LDA.b #$01 : STA.w $02E4 : STA.w $0FFC : STA.w $0FC1
  LDA.b #$02 : STA.w SprXSpeed, X
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA
  SEP #$20
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  STA.b $04
  LDA.b $22 : SEC : SBC.b $04
  JSR .step_delta
  SEP #$20
  STA.w SprX, X : XBA : STA.w SprXH, X
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  STA.b $04
  LDA.b $20 : SEC : SBC.b $04
  JSR .step_delta
  SEP #$20
  STA.w SprY, X : XBA : STA.w SprYH, X
  REP #$20
  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  LDA.b #$02
  JSR D3Prison_PatrolFaceLink
  BCS .open_dialogue
  DEC.w SprTimerA, X : BEQ .open_dialogue
  BRL .done

  .open_dialogue
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.b #$05 : STA.w SprAction, X
  REP #$20
  LDA.w #!Msg_GuardCaptureTaunt
  JSR D3Prison_ShowSceneMessage
  SEP #$30
  BRL .done

  .step_delta
  BEQ .sd_same
  BMI .sd_neg
  CMP.w #$0002 : BCC +
    LDA.w #$0002
  +
  CLC : ADC.b $04
  RTS
  .sd_neg
  EOR.w #$FFFF : INC A
  CMP.w #$0002 : BCC +
    LDA.w #$0002
  +
  EOR.w #$FFFF : INC A
  CLC : ADC.b $04
  RTS
  .sd_same
  LDA.b $04
  RTS
}

; Input: M8/X8, DB=$00, DP=0, X=slot, A=SprMiscD increment (0 or 2).
; Updates facing/head/step frame; returns C=1 iff |dx|<=14 and |dy|<=14.
D3Prison_PatrolFaceLink:
{
  CLC : ADC.w SprMiscD, X : STA.w SprMiscD, X
  PHY
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA
  SEP #$20
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  STA.b $04
  LDA.b $22 : SEC : SBC.b $04 : STA.b $00 ; $00 = signed dx
  BPL + : EOR.w #$FFFF : INC A : +
  STA.b $04                               ; $04 = |dx|
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  STA.b $02
  LDA.b $20 : SEC : SBC.b $02 : STA.b $02 ; $02 = signed dy
  BPL + : EOR.w #$FFFF : INC A : +        ; A = |dy|
  CMP.b $04 : BCC .horiz
  BEQ .horiz
    LDY.b #$02
    LDA.b $02 : BPL .dir_set
    INY
    BRA .dir_set
  .horiz
    LDY.b #$00
    LDA.b $00 : BPL .dir_set
    INY
  .dir_set
  SEP #$20
  TYA : STA.w SprMiscC, X : STA.w SprMiscE, X
  LDA.w SprMiscD, X : LSR #3 : AND.b #$03 : STA.b $04
  TYA : ASL #2 : ORA.b $04 : TAY
  PHB : PHK : PLB : LDA.w .chase_frames, Y : PLB
  STA.w SprGfx, X
  REP #$20
  LDA.b $00 : CLC : ADC.w #$000E : CMP.w #$001D : BCS .far
  LDA.b $02 : CLC : ADC.w #$000E : CMP.w #$001D : BCC .close
  .far
  CLC
  BRA .restore
  .close
  SEC
  .restore
  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  PLY
  RTS
  .chase_frames
  ; usdasm GuardBodySteps $05C339: 0=right, 1=left, 2=down, 3=up.
  db $0B, $0C, $0D, $0C
  db $04, $05, $06, $05
  db $00, $01, $02, $03
  db $07, $08, $09, $0A
}

; Advance one pixel per active tick, turning immediately on the inclusive
; endpoint. Only X position, facing, phase and frame change; DP is untouched.
D3Prison_PatrolStep:
{
  PHP : PHY : PHB
  LDA.b #$00 : PHA : PLB
  JSL D3Prison_PatrolContext : BCS +
    JMP .done
  +
  JSR D3Prison_PatrolOwned : BCS +
    JMP .done
  +
  JSR D3Prison_PatrolUnfrozen : BCS +
    JMP .done
  +
  LDY.b #$00
  LDA.w SprSubtype, X : CMP.b #!D3Prison_PatrolUpper : BEQ +
    LDY.b #$02
  +
  LDA.w SprMiscC, X : BNE .left
  REP #$20
  PHB : PHK : PLB : LDA.w .right_edge, Y : PLB : PHA
  SEP #$20
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  INC A
  CMP $01, S : BCC .store_right
    PLA
    JSR .store_x
    LDA.b #$01 : STA.w SprMiscC, X : STA.w SprMiscE, X
    BRA .animate
  .store_right
  STA $01, S : PLA
  JSR .store_x
  BRA .animate
  .left
  REP #$20
  PHB : PHK : PLB : LDA.w .left_edge, Y : PLB : PHA
  SEP #$20
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  DEC A
  CMP $01, S : BEQ .turn_right
  BCS .store_left
  .turn_right
    PLA
    JSR .store_x
    STZ.w SprMiscC, X : STZ.w SprMiscE, X
    BRA .animate
  .store_left
  STA $01, S : PLA
  JSR .store_x
  .animate
  LDA.b #$01 : STA.w SprXSpeed, X
  INC.w SprMiscD, X
  LDA.w SprMiscD, X : LSR #3 : AND.b #$03 : TAY
  LDA.w SprMiscC, X : BEQ .right_frame
    PHB : PHK : PLB : LDA.w .left_frames, Y : PLB
    BRA .frame
  .right_frame
  PHB : PHK : PLB : LDA.w .right_frames, Y : PLB
  .frame
  STA.w SprGfx, X
  .done
  PLB : PLY : PLP
  RTL
  .store_x
  SEP #$20
  STA.w SprX, X : XBA : STA.w SprXH, X
  RTS
  .left_edge
  dw $0840, $0880
  .right_edge
  dw $0980, $09B0
  ; usdasm GuardBodySteps $05C339: direction0 right, direction1 left.
  .right_frames
  db $0B, $0C, $0D, $0C
  .left_frames
  db $04, $05, $06, $05
}

; C=1 for contact (both axes <=12px) or a 64px forward sight strip (Y<=12).
D3Prison_PatrolCanSee:
{
  PHP : PHB
  LDA.b #$00 : PHA : PLB
  JSL D3Prison_PatrolContext : BCC .early_no
  JSR D3Prison_PatrolOwned : BCC .early_no
  JSR D3Prison_PatrolUnfrozen : BCC .early_no
  LDA.b $EE : CMP.w SprFloor, X : BEQ .eligible
  .early_no
  PLB : PLP : CLC : RTL
  .eligible
  REP #$20
  LDA.b $00 : PHA
  LDA.b $02 : PHA
  LDA.b $04 : PHA
  SEP #$20
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  STA.b $00
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  STA.b $02
  LDA.b $22 : SEC : SBC.w #$0830 : CMP.w #$01A0 : BCS .no_far
  LDA.b $00 : SEC : SBC.w #$0830 : CMP.w #$01A0 : BCS .no_far
  BRA .check_y
  .no_far
  BRL .no
  .check_y
  SEP #$20
  LDA.w SprSubtype, X : CMP.b #!D3Prison_PatrolUpper : BNE .lower
  REP #$20
  LDA.b $20 : CMP.w #$0C30 : BCC .no
  CMP.w #$0CD0 : BCS .no
  LDA.b $02 : CMP.w #$0C30 : BCC .no
  CMP.w #$0CD0 : BCS .no
  BRA .delta
  .lower
  REP #$20
  LDA.b $20 : CMP.w #$0D30 : BCC .no
  CMP.w #$0DD0 : BCS .no
  LDA.b $02 : CMP.w #$0D30 : BCC .no
  CMP.w #$0DD0 : BCS .no
  .delta
  LDA.b $20 : SEC : SBC.b $02
  CLC : ADC.w #$000C : CMP.w #$0019 : BCS .no
  LDA.b $22 : SEC : SBC.b $00 : STA.b $04
  CLC : ADC.w #$000C : CMP.w #$0019 : BCC .yes ; contact behind too
  SEP #$20
  LDA.w SprMiscC, X : BEQ .right
  REP #$20
  LDA.b $04 : EOR.w #$FFFF : INC A
  BRA .range
  .right
  REP #$20
  LDA.b $04
  .range
  CMP.w #$0041 : BCC .yes
  .no
  REP #$20
  PLA : STA.b $04
  PLA : STA.b $02
  PLA : STA.b $00
  SEP #$20
  PLB : PLP : CLC : RTL
  .yes
  REP #$20
  PLA : STA.b $04
  PLA : STA.b $02
  PLA : STA.b $00
  SEP #$20
  PLB : PLP : SEC : RTL
}

D3Prison_PatrolCaught:
{
  PHP : PHX : PHY : PHB
  LDA.b #$00 : PHA : PLB
  JSL D3Prison_PatrolContext : BCC .no
  JSR D3Prison_PatrolOwned : BCC .no
  JSR D3Prison_PatrolUnfrozen : BCC .no
  JSL D3Prison_RestartEscape : BCC .no
  LDY.b #$0F
  .save_dp
    LDA.w $0000, Y : PHA
  DEY : BPL .save_dp
  JSL ResetToLinkGraphics
  SEP #$30
  STZ.w MinishPortalTimer : STZ.w MinishPortalFrame
  STZ.b $5D
  STZ.b $AE : STZ.b $AF
  LDA.b #$01 : STA.w $010A
  LDA.b #$32 : STA.w $010E
  STZ.w $010F : STZ.w $04AA : STZ.w $04AB
  JSL $02A1B1 ; saves keys/room flags and starts Module07_19 -> cell profile
  SEP #$30
  LDY.b #$00
  .restore_dp
    PLA : STA.w $0000, Y
  INY : CPY.b #$10 : BNE .restore_dp
  PLB : PLY : PLX : PLP
  SEC : RTL
  .no
  PLB : PLY : PLX : PLP
  CLC : RTL
}

pushpc
assert read4($05C227) == $480DC0BD, "Unexpected native Guard_Main prologue"
org $05C227 ; @hook module=Dungeons name=D3Prison_PatrolDispatch kind=jml target=D3Prison_PatrolDispatch expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8
  JML D3Prison_PatrolDispatch
assert pc() == $05C22B
pullpc

