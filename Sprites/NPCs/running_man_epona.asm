; =========================================================
; Running Man ($74) Epona Anti-Loop & Anti-Cheese Hooks
; (Included from Sprites/all_sprites.asm, Bank $32)
;
; Keeps Bank $2B untouched (0 bytes in Bank $2B, 0 new WRAM).
; Uses SprTimerB, X ($0E00, X — auto-decremented each active frame
; by the sprite engine, unused by vanilla Sprite_74_RunningBoy) as
; a post-talk cooldown timer.
;
; Hooks into vanilla Sprite_74_RunningBoy ($05:E8A2..$05:E9CC):
;   1. $05:E8D1 (inner $07 caught hitbox check):
;      Skip contact trigger while SprTimerB, X > 0 so closing $00A6
;      can never immediately re-trigger an infinite dialogue loop.
;   2. $05:E904 (RunningBoy_Idle outer scare check):
;      When Epona is mounted (!CurrentMask == #$09), widen scare
;      detection to same-layer |dx| < $58 (88px) & |dy| < $48 (72px)
;      so he spots Epona coming before she can bridge the narrow
;      vanilla $0D->$07 gap. On foot stays 100% vanilla.
;   3. $05:E92B (RunningBoy_Idle slow-jog warmup timer):
;      When Epona is mounted, clear SprTimerA/SprMiscA/$0D90 so he
;      skips the 32-frame speed=24 jog and immediately sprints at
;      speed=54 (3.375 px/f > Epona top spur $32 = 3.125 px/f).
;   4. $05:E9A5 (RunningBoy_Caught exit):
;      Arm SprTimerB, X = #$3C (60 active frames immunity), restore
;      SprAction from $0DB0, X, and if Epona is mounted halt
;      Horse_SpurTimer/Horse_Momentum and kick him straight into
;      full-speed sprint flee away from Epona if he was idle.
;   5. $05:E998 (RunningBoy_Caught message) and $05:E9BD (RunAway
;      speed): Bunny Hood rematch. After the Toto Ranch Cucco roundup
;      (TotoCuccoRoundupFlags bits 0..2), Link wearing the Bunny Hood
;      ($02B2 == $04) races a runner who sprints at half speed (27 =
;      1.7 px/f < bunny walk $20 = 2 px/f). The first tag shows the
;      rematch line and pays 50 rupees once (bit 3).
; =========================================================

!RunningBoy_CurrentMask  = $02B2 ; !CurrentMask (defined later in Masks/all_masks.asm)
!RunningBoy_HorseMaskId  = $09
!RunningBoy_TalkCooldown = $3C   ; 60 active frames (1.0s) post-talk immunity
!RunningBoy_EponaScareX  = $0058 ; 88 px (~5.5 tiles) horizontal Epona scare radius
!RunningBoy_EponaScareY  = $0048 ; 72 px (~4.5 tiles) vertical Epona scare radius
!RunningBoy_BunnyHoodId  = $04
!RunningBoy_MsgCaught    = $00A6 ; vanilla "you caught me" line
!RunningBoy_MsgRematch   = $0188 ; PLACEHOLDER until proposed message $0254 is approved
!RunningBoy_RematchPrize = 50    ; rupees, paid once

pushpc

assert read1($05E8BC) == $22 && read3($05E8BD) == $1EF4F3, "Unexpected preimage at $05E8BC (RunningBoy barrier)"
org $05E8BC ; @hook module=Sprites name=RunningBoy_BarrierGuard kind=jsl target=RunningBoy_BarrierGuard expected_m=8 expected_x=8
  JSL RunningBoy_BarrierGuard

assert read1($05E8D1) == $22 && read3($05E8D2) == $06F129, "Unexpected preimage at $05E8D1 (RunningBoy contact)"
org $05E8D1 ; @hook module=Sprites name=RunningBoy_CheckCaught kind=jsl target=RunningBoy_CheckCaught expected_m=8 expected_x=8
  JSL RunningBoy_CheckCaught

assert read1($05E904) == $22 && read3($05E905) == $06F129, "Unexpected preimage at $05E904 (RunningBoy_Idle scare)"
org $05E904 ; @hook module=Sprites name=RunningBoy_CheckScare kind=jsl target=RunningBoy_CheckScare expected_m=8 expected_x=8
  JSL RunningBoy_CheckScare

assert read2($05E92B) == $20A9 && read3($05E92D) == $0DF09D, "Unexpected preimage at $05E92B (RunningBoy_Idle timer)"
org $05E92B ; @hook module=Sprites name=RunningBoy_SetStartTimer kind=jsl target=RunningBoy_SetStartTimer expected_m=8 expected_x=8
  JSL RunningBoy_SetStartTimer
  NOP

assert read3($05E9A5) == $0DB0BD && read3($05E9A8) == $0D809D, "Unexpected preimage at $05E9A5 (RunningBoy_Caught exit)"
org $05E9A5 ; @hook module=Sprites name=RunningBoy_AfterCaught kind=jsl target=RunningBoy_AfterCaught expected_m=8 expected_x=8
  JSL RunningBoy_AfterCaught
  NOP #2

assert read2($05E998) == $A6A9 && read2($05E99A) == $00A0 && read4($05E99C) == $05E21922, "Unexpected preimage at $05E998 (RunningBoy_Caught message)"
org $05E998 ; @hook module=Sprites name=RunningBoy_CaughtMessage kind=jsl target=RunningBoy_CaughtMessage expected_m=8 expected_x=8
  JSL RunningBoy_CaughtMessage
  NOP #4

assert read3($05E9BD) == $E8AAB9 && read3($05E9C0) == $0D509D && read3($05E9C3) == $E8AEB9 && read3($05E9C6) == $0D409D, "Unexpected preimage at $05E9BD (RunningMan_RunAway speed)"
org $05E9BD ; @hook module=Sprites name=RunningBoy_SetRunSpeed kind=jsl target=RunningBoy_SetRunSpeed expected_m=8 expected_x=8
  JSL RunningBoy_SetRunSpeed
  NOP #8

pullpc

; ---------------------------------------------------------
; RunningBoy_RematchActive
; Entry: M=8. Exit: Z clear (BNE taken) when Link wears the Bunny Hood
; and all 3 Toto Ranch Cuccos are home. Clobbers A.
; ---------------------------------------------------------
RunningBoy_RematchActive:
{
  LDA.l $7E02B2 : CMP.b #!RunningBoy_BunnyHoodId : BNE .no
  LDA.l TotoCuccoRoundupFlags : AND.b #!CuccoRoundup_All
  CMP.b #!CuccoRoundup_All : BNE .no
    LDA.b #$01
    RTS
.no
  LDA.b #$00
  RTS
}

; ---------------------------------------------------------
; RunningBoy_CaughtMessage ($05:E998)
; Entry: M=8, X=8, DBR=$05, X=sprite slot. Shows the caught line;
; the first Bunny Hood rematch tag shows the rematch line and pays
; the prize once. Exit: message queued (vanilla carry use is moot).
; ---------------------------------------------------------
RunningBoy_CaughtMessage:
{
  JSR RunningBoy_RematchActive : BEQ .vanilla
  LDA.l TotoCuccoRoundupFlags : AND.b #!CuccoRoundup_RunnerRematch : BNE .vanilla
    LDA.l TotoCuccoRoundupFlags : ORA.b #!CuccoRoundup_RunnerRematch
    STA.l TotoCuccoRoundupFlags
    REP #$20
    LDA.l $7EF360 : CLC : ADC.w #!RunningBoy_RematchPrize
    CMP.w #1000 : BCC + : LDA.w #999 : +
    STA.l $7EF360
    SEP #$20
    LDA.b #!RunningBoy_MsgRematch&$FF
    LDY.b #!RunningBoy_MsgRematch>>8
    JML $05E219 ; Sprite_ShowMessageUnconditional

.vanilla
  LDA.b #!RunningBoy_MsgCaught&$FF
  LDY.b #!RunningBoy_MsgCaught>>8
  JML $05E219 ; Sprite_ShowMessageUnconditional
}

; ---------------------------------------------------------
; RunningBoy_SetRunSpeed ($05:E9BD)
; Entry: M=8, X=8, DBR=$05, X=sprite slot, Y=run direction (0..3).
; Sets SprXSpeed/SprYSpeed from RunningBoySpeedX/Y ($05:E8AA/$05:E8AE);
; halves them during the Bunny Hood rematch. Preserves X and Y.
; ---------------------------------------------------------
RunningBoy_SetRunSpeed:
{
  LDA.w $E8AA, Y : STA.w SprXSpeed, X ; RunningBoySpeedX (DBR = $05)
  LDA.w $E8AE, Y : STA.w SprYSpeed, X ; RunningBoySpeedY

  JSR RunningBoy_RematchActive : BEQ .done
    LDA.w SprXSpeed, X : CMP.b #$80 : ROR A : STA.w SprXSpeed, X
    LDA.w SprYSpeed, X : CMP.b #$80 : ROR A : STA.w SprYSpeed, X
.done
  RTL
}

; ---------------------------------------------------------
; RunningBoy_BarrierGuard ($05:E8BC)
; Entry: M=8, X=8, DBR=$05, X=sprite slot.
; Lets mounted Epona pass instead of snagging on Running Man's
; barrier box; on foot delegates to Sprite_BehaveAsBarrier ($1E:F4F3).
; ---------------------------------------------------------
RunningBoy_BarrierGuard:
{
  LDA.l $7E02B2 : CMP.b #!RunningBoy_HorseMaskId : BEQ .allow_epona_pass
  JML $1EF4F3 ; Sprite_BehaveAsBarrier

.allow_epona_pass
  RTL
}

; ---------------------------------------------------------
; RunningBoy_CheckCaught ($05:E8D1)
; Entry: M=8, X=8, DBR=$05, X=sprite slot.
; Exit : Carry set if caught, Carry clear if immune or no overlap.
; ---------------------------------------------------------
RunningBoy_CheckCaught:
{
  LDA.w SprTimerB, X : BNE .immune
  JML $06F129 ; Sprite_CheckDamageToLink_same_layer_long

.immune
  CLC
  RTL
}

; ---------------------------------------------------------
; RunningBoy_CheckScare ($05:E904)
; Entry: M=8, X=8, DBR=$05, X=sprite slot.
; Exit : Carry set if Link scares the runner, Carry clear otherwise.
; Preserves X, DBR, and all DP bytes.
; ---------------------------------------------------------
RunningBoy_CheckScare:
{
  LDA.w !RunningBoy_CurrentMask : CMP.b #!RunningBoy_HorseMaskId : BNE .vanilla

  ; Same-layer check matching Sprite_CheckDamageToLink_same_layer
  LDA.b $EE : CMP.w $0F20, X : BNE .not_scared

  ; |SprX_16 - LinkX_16| < !RunningBoy_EponaScareX
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $22
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #!RunningBoy_EponaScareX
  SEP #$20
  BCS .not_scared

  ; |SprY_16 - LinkY_16| < !RunningBoy_EponaScareY
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b $20
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #!RunningBoy_EponaScareY
  SEP #$20
  BCS .not_scared

  SEC
  RTL

.not_scared
  CLC
  RTL

.vanilla
  JML $06F129 ; Sprite_CheckDamageToLink_same_layer_long
}

; ---------------------------------------------------------
; RunningBoy_SetStartTimer ($05:E92B)
; Entry: M=8, X=8, DBR=$05, X=sprite slot.
; Skips the 32-frame slow jog when Epona is mounted.
; ---------------------------------------------------------
RunningBoy_SetStartTimer:
{
  LDA.w !RunningBoy_CurrentMask : CMP.b #!RunningBoy_HorseMaskId : BNE .vanilla

  STZ.w SprTimerA, X
  STZ.w SprMiscA, X
  STZ.w $0D90, X
  RTL

.vanilla
  LDA.b #$20
  STA.w SprTimerA, X
  RTL
}

; ---------------------------------------------------------
; RunningBoy_AfterCaught ($05:E9A5)
; Entry: M=8, X=8, DBR=$05, X=sprite slot.
; Arms post-talk immunity, restores SprAction, and when Epona
; is mounted halts gallop momentum and kicks him into sprint flee.
; ---------------------------------------------------------
RunningBoy_AfterCaught:
{
  LDA.b #!RunningBoy_TalkCooldown
  STA.w SprTimerB, X

  LDA.w $0DB0, X
  STA.w SprAction, X

  LDA.w !RunningBoy_CurrentMask : CMP.b #!RunningBoy_HorseMaskId : BNE .done

  ; Drop Epona out of spur/gallop so she doesn't stay glued to his hitbox.
  LDA.b #$00
  STA.l Horse_SpurTimer
  STA.l Horse_Momentum

  ; Skip any remaining slow-jog warmup so he immediately sprints at speed=54.
  STZ.w SprTimerA, X

  ; If he was Idle when bumped, kick him directly into RunLeft/RunRight away
  ; from Epona's X coordinate.
  LDA.w SprAction, X : BNE .done

  JSL $06EACD ; Sprite_IsRightOfLink_long -> Y=0 (Link right -> flee Left), Y=1 (Link left -> flee Right)
  TYA : CLC : ADC.b #$02
  STA.w SprMiscE, X
  STA.w SprMiscC, X
  TYA : INC A
  STA.w SprAction, X
  STZ.w SprMiscA, X
  STZ.w $0D90, X
  STZ.w SprYSpeed, X

.done
  RTL
}

print "End of running_man_epona.asm       ", pc
