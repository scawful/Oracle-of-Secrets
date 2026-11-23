; =========================================================
; Garo Master prototype. Y standing still opens a timed contact parry, then
; Y counters. Y while walking toward Link's facing is a short sword lunge;
; Y again during the lunge is a Roc's Cape style forward jump, and holding Y
; at/past the apex unfurls a full low-gravity Roc's Cape Glide (also entered
; by holding Y while airborne from a Roc's Feather hop). A d-pad tap away
; from Link's facing while the guard is open is a short evasive leap.
; Player art by Herowho (garomaster.1.zspr); palette 1 retained.
; Gameplay entries use M/X=8; LinkMain_FrameHook owns full preservation.
; State is volatile. Local lunge/glide JSRs remain in this bank.
; =========================================================

; Volatile Cape Glide scratch in vanilla free RAM ($0224-$027F, zero SRAM).
; StartupMasks clears $0271-$027F on boot; GlideTick clears on landing/cancel.
!GARO_GLIDE_VISUALS_DEFINED = 1
GaroGlideTimer = $0271 ; 0 = ready, 1..54 = active glide frames, $80 = spent this jump
GaroGlideTick  = $0272 ; active glide frame counter (phase/wave/bob/streak cadence)
!GaroGlideFrames     = 54  ; ~54 glide frames: crosses 5-7.5 tile gaps cleanly
!GaroGlideFwdSpeed   = $18 ; holding forward toward $2F (1.50 px/frame sweeping glide)
!GaroGlideBaseSpeed  = $13 ; neutral coast along $2F (1.1875 px/frame smooth glide)
!GaroGlideBrakeSpeed = $06 ; holding backward opposite $2F (0.375 px/frame air-brake)
!GaroGlideSteer      = $0C ; nimble perpendicular steering (+/- 0.75 px/frame)
!GaroGlideOamAllocB  = $0DBA84 ; vanilla OAM_AllocateFromRegionB (strictly behind Link)

; Called once by LinkMain_FrameHook (Masks/mask_routines.asm).
; M/X=8, DBR=$07. The shared wrapper owns the displaced instructions and
; full register/flags preservation. Keep local lunge/glide JSRs in this bank.
GaroMask_FrameTick:
{
  ; The cooldown also runs while inactive: a leap is vanilla recoil, which
  ; fails CanAct for its whole flight, and its cooldown must outlast it.
  LDA.w GaroCooldown : BEQ +
  DEC.w GaroCooldown
  +
  JSR GaroMask_LungeTick
  JSR GaroMask_GlideTick
  JSL GaroMask_CanAct : BCS .active
  JSL GaroMask_Clear
  BRA .done
  .active
  LDA.w GaroGuardTimer : BEQ +
  DEC.w GaroGuardTimer
  +
  LDA.w GaroCounterTimer : BEQ +
  BMI .counter_live
  DEC.w GaroCounterTimer
  BRA +
  .counter_live
  ; Bit 7 = a counter slash is live (set only by GaroMask_CounterInput). It
  ; ends when vanilla resets the sword ($3A bit 7 clear) or the slash turns
  ; into a spin charge, poke or spin ($3C >= 9, unsigned).
  LDA.b $3A : BPL .counter_done
  LDA.b $3C : CMP.b #$09 : BCC +
  .counter_done
  STZ.w GaroCounterTimer
  +
  .done
  RTL
}

UpdateGaroPalette:
{
  PHP : REP #$10 : SEP #$20
  LDX.w #GaroMasterPalette&$FFFF
  LDA.b #GaroMasterPalette>>16
  JSL Mask_LoadSp7PaletteTimed
  PLP
  RTL
}

GaroMasterPalette:
  dw $0000
  incbin "gfx/garo_master_palette.bgr555"
assert pc()-GaroMasterPalette == $20

; Ends a guard or counter. The cooldown and a lunge are left to end on their
; own; the startup hook clears the whole prototype range.
GaroMask_Clear:
{
  STZ.w GaroGuardTimer
  STZ.w GaroCounterTimer
  RTL
}

; Carry set only during normal controllable gameplay. A guard does not survive
; doorway movement, text, transitions, recoil, swimming, lifting, or a cutscene.
GaroMask_CanAct:
{
  LDA.w !CurrentMask : CMP.b #$08 : BNE .no
  LDA.l GaroMaskOwned : CMP.b #$01 : BNE .no
  LDA.b $10 : CMP.b #$07 : BEQ .module_ok
  CMP.b #$09 : BEQ .module_ok
  CMP.b #$0B : BNE .no
  .module_ok
  LDA.b $11 : ORA.b $6C : ORA.b $5D : BNE .no
  LDA.w $0FFC : ORA.w $02E4 : ORA.w $0301 : ORA.w $037A : BNE .no
  LDA.w $0308 : ORA.w $0376 : ORA.w $0377 : BNE .no
  LDA.b $46 : BNE .no
  SEC : RTL
  .no
  CLC : RTL
}

GaroMask_Tick:
{
  JSL GaroMask_CanAct : BCS .active
  JML GaroMask_Clear
  .active
  LDA.w GaroGuardTimer : BEQ +
  JSR GaroMask_TryLeap
  +
  LDA.b $F4 : AND.b #$40 : BEQ .done
  ; LinkState_Default runs the Y-item tick before its sword-input handler.
  ; Leave a counter press for that later hook; the effective Y action is 0.
  LDA.w GaroCounterTimer : BNE .done
  ; Y never dispatches the selected normal item while this form is active.
  LDA.b #$40 : TRB.b $F4
  LDA.w GaroCooldown : BNE .done
  LDA.b $3C : BNE .done
  LDA.b $3A : AND.b #$C0 : BNE .done
  JSR GaroMask_TryLunge : BCS .done
  LDA.b #$0C : STA.w GaroGuardTimer
  LDA.b #$20 : STA.w GaroCooldown
  LDA.b #$05 : STA.w $012E ; guard cue; the same clink confirms contact
  .done
  RTL
}

; Called only while the guard is open. A new d-pad press with no part of
; it toward Link's facing starts a leap: the vanilla sprite-bump recoil
; ($4D=1) aimed by that press, with a small hop and damage immunity ($037B)
; until vanilla lands it. This runs before LinkState_Default turns Link, so
; $2F is still the guarded facing and is kept: the usual move is a back-step
; from the enemy being faced, or a side-step. A held direction never
; triggers it, so turning to guard toward an enemy is unaffected.
; The hop is about 8 frames high, so it is meant to stay short of clearing
; a 16 px pit; Tests/native/garo_leap.py measures it. Vanilla resolves the
; landing tile as for any bump.
GaroMask_TryLeap:
{
  PHX
  LDA.b $3C : BNE .no
  LDA.b $3A : AND.b #$C0 : BNE .no
  LDA.b $F4 : AND.b #$0F : BEQ .no
  PHA
  LDA.b $2F : LSR A : TAX
  PLA : PHA
  AND.l GaroFacingBits, X : BNE .no_pull
  PLA : TAX
  LDA.l .speed_y, X : STA.b $27
  LDA.l .speed_x, X : STA.b $28
  ORA.b $27 : BEQ .no ; opposite directions cancel
  STZ.b $24 : STZ.b $25
  LDA.b #$08 : STA.b $29 : STA.w $02C7
  LDA.b #$03 : STA.w $02C6 ; the first landing ends it, without a bounce
  LDA.b #$0E : STA.b $46
  LDA.b #$01 : STA.b $4D : STA.w $037B
  STA.w $02F8 ; landing thud
  STZ.w GaroGuardTimer
  LDA.b #$30 : STA.w GaroCooldown
  LDA.b #$20 : STA.w $012E ; vanilla ledge-hop cue
  PLX : RTS
  .no_pull
  PLA
  .no
  PLX : RTS

  ; Indexed by the new d-pad press. $18 is the vanilla bump speed; diagonals $11.
  .speed_y
  db $00, $00, $00, $00, $18, $11, $11, $18
  db $E8, $EF, $EF, $E8, $00, $00, $00, $00
  .speed_x
  db $00, $18, $E8, $00, $00, $11, $EF, $00
  db $00, $11, $EF, $00, $00, $18, $E8, $00
}

; Indexed by $2F/2: up, down, left, right. D-pad bits: 3=U 2=D 1=L 0=R.
; The same values as vanilla LinkDirections26 ($078F61).
GaroFacingBits:
  db $08, $04, $02, $01
GaroOppositeBits:
  db $04, $08, $01, $02

!GaroLungeFrames = $0E

; Called on a Y press that would open a guard. Y while the d-pad holds
; exactly Link's facing starts a lunge: the vanilla Pegasus dash state
; ($5D=$11, Link_PerformDash $07B281) entered past its charge-up ($0374=0).
; Vanilla owns the dash speed, the sword-forward pose and its hitbox, dust,
; bonks and the steer-out exit; GaroMask_LungeTick only limits its length.
; A diagonal or a fresh turn this frame opens the guard instead.
; Carry set = lunge started.
GaroMask_TryLunge:
{
  PHX
  LDA.b $2F : LSR A : TAX
  LDA.b $F0 : AND.b #$0F : CMP.l GaroFacingBits, X : BNE .no
  LDA.l $7EF359 : BEQ .no
  CMP.b #$05 : BCS .no ; includes the smith-held $FF sentinel
  ; Link_PerformDash's own refusals: Somaria platform, moving floor, sliding.
  LDA.w $02F5 : ORA.w $0314 : ORA.w $02EC : BNE .no
  STZ.b $3B : STZ.w $0374
  LDA.b #$40 : STA.w $02F1
  LDA.b #$11 : STA.b $5D
  LDA.b #$01 : STA.w $0372
  STZ.b $3A
  STZ.w $0308 : STZ.w $0301
  STZ.b $48 : STZ.b $6B
  ; The charge-up normally sets these; it is skipped.
  STZ.b $30 : STZ.b $31
  LDA.b #$10 : STA.b $5E
  LDA.l GaroFacingBits, X : STA.b $26 : STA.b $67 : STA.w $0340
  ; The sword handler still runs this frame; a B press must not slash.
  LDA.b #$80 : TRB.b $F4
  LDA.b #!GaroLungeFrames : STA.w GaroLungeTimer
  LDA.b #$28 : STA.w GaroCooldown
  LDA.b #$23 : STA.w $012E ; vanilla dash cue
  PLX : SEC : RTS
  .no
  PLX : CLC : RTS
}

; From FrameTick, before Link's state dispatch. A lunge ends when its timer
; runs out, or turns into a cape hop on a Y press. Anything else that leaves
; the dash state (a bonk, steering out, a transition) was already cleaned up
; by vanilla, so only the timer is cleared.
GaroMask_LungeTick:
{
  LDA.w GaroLungeTimer : BEQ .done
  LDA.w !CurrentMask : CMP.b #$08 : BNE .stop
  LDA.b $5D : CMP.b #$11 : BNE .stop
  LDA.w $0372 : BEQ .stop
  LDA.b $F4 : AND.b #$40 : BEQ .tick
  LDA.b #$40 : TRB.b $F4
  JMP GaroMask_CapeHop
  .tick
  DEC.w GaroLungeTimer : BNE .done
  ; Out of time: stop as the dash would, without the bonk.
  JSL Link_CancelDash
  STZ.b $3A : STZ.b $3C : STZ.b $3D
  STZ.b $5D
  RTS
  .stop
  STZ.w GaroLungeTimer
  .done
  RTS
}

; Vanilla gates the dash sword pose on story progress. A Garo lunge already
; validated sword ownership, so its pose must not depend on that story byte.
; Other dashes retain the displaced load and its zero/nonzero result.
pushpc
org $079104 ; @hook module=Masks name=GaroMask_DashSword kind=jsl target=GaroMask_DashSword
assert read4($079104) == $7EF3C5AF, "Dash sword story load moved"
  JSL GaroMask_DashSword
assert pc() == $079108
pullpc

GaroMask_DashSword:
{
  LDA.l GameState : BNE .done
  LDA.w GaroLungeTimer
  .done
  RTL
}

; Y during a lunge: a Roc's Cape style forward jump. It is the Roc's Feather
; jump (Items/jump_feather.asm: recoil state $5D=2, ledge hop $4D=2, $46=$20,
; height $24), aimed along the lunge with a faster carry ($18 vs $10), plus
; damage immunity ($037B) until vanilla lands it. $5D=2 also skips spike
; damage (CheckIfJumpingForSpikeDamage). The recoil state checks the floor
; only on landing, so the jump carries Link over pits and lava it clears.
GaroMask_CapeHop:
{
  STZ.w GaroLungeTimer
  JSL Link_CancelDash
  STZ.b $3A : STZ.b $3C : STZ.b $3D
  STZ.b $30 : STZ.b $31
  STZ.b $24 : STZ.b $25
  LDA.b $2F : LSR A : TAX
  LDA.l .speed_y, X : STA.b $27
  LDA.l .speed_x, X : STA.b $28
  LDA.l GaroFacingBits, X : STA.b $67 : STA.w $0340
  LDA.b #$24 : STA.b $29 : STA.w $02C7
  LDA.b #$03 : STA.w $02C6 ; the first landing ends it, without a bounce
  LDA.b #$20 : STA.b $46
  LDA.b #$02 : STA.b $5D : STA.b $4D
  LDA.b #$01 : STA.w $037B
  STA.w $02F8 ; landing thud
  LDA.b #$40 : STA.w GaroCooldown
  LDA.b #$20 : STA.w $012E ; vanilla ledge-hop cue
  RTS

  ; Indexed by $2F/2: up, down, left, right.
  .speed_y
  db $E8, $18, $00, $00
  .speed_x
  db $00, $00, $E8, $18
}

; =========================================================
; Roc's Cape Glide (Garo Mask).
; Entered seamlessly from:
;   1. GaroMask_CapeHop (Lunge -> Y -> hold Y at/past apex), OR
;   2. Roc's Feather jump or Ledge Hop ($5D=2, $4D=2 while wearing Garo Mask -> hold Y).
; Runs in FrameTick immediately before vanilla LinkState_Recoil ($0786B5):
;   - 3-phase buoyant Z velocity curve (Link_HandleChangeInZVelocity subtracts 2/frame):
;       Phase 1 (ticks 1..2): $29=$02 -> $00 (crisp cape-unfurl updraft air-catch)
;       Phase 1 (ticks 3..5): $29=$00 -> $FE (-0.125 px/f soft settle)
;       Phase 2 (cruise):     $29=$FF/$FE alternating (-0.1875..-0.25 px/f airy float)
;       Phase 3 (last 10f):   $29=$FD (rem 6..10) -> $FB (rem 1..5) smooth lift taper
;   - Responsive air control along facing $2F:
;       Forward held = $18 (1.50 px/f), Neutral = $13 (1.1875 px/f),
;       Backward held = $06 (0.375 px/f precision air-brake),
;       Perpendicular steer = +/- $0C (0.75 px/f).
;   - Vanilla Link_HandleDiagonalCollision + Link_HandleCardinalCollision run
;     every frame ($46 kept < $21), preventing wall clipping or tunneling.
;   - Releasing Y (or timer expiry) smoothly restores fall gravity ($29=$FA),
;     damps carry by half, and latches GaroGlideTimer=$80 (no mid-fall re-glide).
;   - Visuals (pose $16 L/R / $0E U/D + Region B billowing 16x16 SP-7 Garo Cape
;     tile $07 + sleek directional $C2/$CC breeze streaks) run post-Ancilla in
;     GaroGlide_LinkPoseOamHook ($0DA435) and GaroGlide_NmiUpload ($4070/$4170).
GaroMask_GlideTick:
{
  ; Must wear owned Garo Mask in live airborne hop state ($5D=2, $4D=2).
  LDA.w !CurrentMask : CMP.b #$08 : BNE .reset
  LDA.l GaroMaskOwned : CMP.b #$01 : BNE .reset
  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BNE .reset
  .mod_ok
  LDA.b $11 : ORA.b $6C : BNE .reset
  LDA.w $0FFC : ORA.w $02E4 : BNE .reset
  LDA.b $5D : CMP.b #$02 : BNE .reset
  LDA.b $4D : CMP.b #$02 : BNE .reset

  LDA.w GaroGlideTimer
  BEQ .check_enter
  BMI .done ; $80 = already glided/cancelled this jump; let vanilla land cleanly

  ; Active glide: require Y still held and height >= 2 px above ground.
  LDA.b $F0 : AND.b #$40 : BEQ .cancel
  LDA.b $24 : BMI .cancel
  CMP.b #$02 : BCC .cancel
  DEC.w GaroGlideTimer : BEQ .cancel
  BRA .apply_glide

  .reset
  STZ.w GaroGlideTimer
  STZ.w GaroGlideTick
  .done
  RTS

  .cancel
  ; Release Y or timer expiry: smooth natural gravity handoff & damped carry
  ; so narrow platform landings feel crisp without an abrupt brick-drop.
  LDA.b #$80 : STA.w GaroGlideTimer
  STZ.w GaroGlideTick
  LDA.b #$02 : STA.b $46
  LDA.b #$FA : STA.b $29
  LDA.b $27 : CMP.b #$80 : ROR A : STA.b $27
  LDA.b $28 : CMP.b #$80 : ROR A : STA.b $28
  RTS

  .check_enter
  ; Hold Y ($F0 bit 6) once airborne ($24 >= 6) at/past hop apex ($29 <= 4).
  LDA.b $F0 : AND.b #$40 : BEQ .done
  LDA.b $24 : BMI .done
  CMP.b #$06 : BCC .done
  LDA.b $29 : BMI .engage
  CMP.b #$05 : BCS .done

  .engage
  LDA.b #!GaroGlideFrames : STA.w GaroGlideTimer
  STZ.w GaroGlideTick
  LDA.b #$03 : STA.w $02C6 ; single clean landing, no bounce
  LDA.b #$01 : STA.w $037B ; damage immunity throughout glide
  LDA.b #$07 : STA.w $012E ; SFX2.07 crisp cape-unfurl whoosh

  .apply_glide
  INC.w GaroGlideTick
  LDA.b #$08 : STA.b $46   ; keep recoil state live & < $21 for per-frame collision
  LDA.b #$03 : STA.w $02C6 ; keep no-bounce landing
  LDA.b #$01 : STA.w $037B ; keep damage immunity
  STZ.b $6B                ; prevent vanilla corner-bounce velocity inversion

  ; 3-phase buoyant Z velocity curve (vanilla subtracts 2/frame right after this).
  LDA.w GaroGlideTick
  CMP.b #$03 : BCS .chk_settle
    LDA.b #$02 : BRA .set_vz ; ticks 1..2: cape-unfurl updraft catch (net 0 px/f)
  .chk_settle
  CMP.b #$06 : BCS .chk_taper
    LDA.b #$00 : BRA .set_vz ; ticks 3..5: gentle float settle (net -0.125 px/f)
  .chk_taper
  LDA.w GaroGlideTimer
  CMP.b #$06 : BCS .chk_taper_early
    LDA.b #$FB : BRA .set_vz ; rem 1..5: final lift fade (net -0.4375 px/f)
  .chk_taper_early
  CMP.b #$0B : BCS .cruise_vz
    LDA.b #$FD : BRA .set_vz ; rem 6..10: early lift taper (net -0.3125 px/f)
  .cruise_vz
  LDA.w GaroGlideTick : AND.b #$04 : BEQ .cruise_high
    LDA.b #$FE : BRA .set_vz ; airy breathing -0.25 px/f
  .cruise_high
    LDA.b #$FF               ; airy breathing -0.1875 px/f
  .set_vz
  STA.b $29

  ; Forward air-throttle / neutral coast / air-brake along facing $2F.
  PHX
  LDA.b $2F : AND.b #$06 : LSR A : TAX ; X: 0=Up, 1=Down, 2=Left, 3=Right
  LDA.b $F0 : AND.l GaroFacingBits, X : BEQ .chk_brake
    LDA.b #!GaroGlideFwdSpeed : BRA .sign_fwd
  .chk_brake
  LDA.b $F0 : AND.l GaroOppositeBits, X : BEQ .base_fwd
    LDA.b #!GaroGlideBrakeSpeed : BRA .sign_fwd
  .base_fwd
  LDA.b #!GaroGlideBaseSpeed
  .sign_fwd
  ; Even X (0=Up, 2=Left) uses negative velocity; odd X (1=Down, 3=Right) positive.
  PHA
  TXA : AND.b #$01 : BNE .pos_fwd
    PLA : EOR.b #$FF : INC A : BRA .apply_axes
  .pos_fwd
  PLA
  .apply_axes
  CPX.b #$02 : BCS .horiz_facing

  ; Vertical facing (0=Up, 1=Down): forward in $27, steer X in $28.
  STA.b $27
  LDA.b $F0 : AND.b #$02 : BEQ .chk_steer_r
    LDA.b #-!GaroGlideSteer : BRA .set_sx
  .chk_steer_r
  LDA.b $F0 : AND.b #$01 : BEQ .no_sx
    LDA.b #!GaroGlideSteer : BRA .set_sx
  .no_sx
  LDA.b #$00
  .set_sx
  STA.b $28
  BRA .axes_done

  .horiz_facing
  ; Horizontal facing (2=Left, 3=Right): forward in $28, steer Y in $27.
  STA.b $28
  LDA.b $F0 : AND.b #$08 : BEQ .chk_steer_d
    LDA.b #-!GaroGlideSteer : BRA .set_sy
  .chk_steer_d
  LDA.b $F0 : AND.b #$04 : BEQ .no_sy
    LDA.b #!GaroGlideSteer : BRA .set_sy
  .no_sy
  LDA.b #$00
  .set_sy
  STA.b $27

  .axes_done
  PLX

  ; Single subtle wind-rustle cue as Phase 3 lift-fade begins (remaining == 10).
  LDA.w GaroGlideTimer : CMP.b #$0A : BNE .exit
  LDA.w $012E : BNE .exit
  LDA.b #$09 : STA.w $012E ; SFX2.09 soft lift-fade rustle
  .exit
  RTS
}

; Computes billowing cape wave index 0..2 (ping-pong 0->1->2->1) in 8-bit A only.
; Touches NO index registers — safe for both X=8 (OAM) and X=16 (NMI) callers.
; Entry: M=8, DBR < $40 (WRAM visible). Exit: A = 0, 1, or 2.
GaroGlide_ComputeWave:
{
  LDA.w GaroGlideTimer : CMP.b #$0B : BCC .fast_flutter
  LDA.w GaroGlideTick : CMP.b #$06 : BCC .unfurl_open
    LSR #2 : BRA .pingpong
  .fast_flutter
  LDA.w GaroGlideTick : LSR A
  .pingpong
  AND.b #$03 : CMP.b #$03 : BNE .ok
    LDA.b #$01
  .ok
  RTS
  .unfurl_open
  LDA.b #$00
  RTS
}

; =========================================================
; Post-Ancilla LinkOAM Pose & Billowing Cape Renderer.
; Called from GustJar_LinkPoseOamHook ($0DA435) when !GustJarState == 0.
; Entry: M=8, X=8, DBR=$0D; Y = LinkOAM pose, $02 = anim step.
; Exit:  M=8, X=8, DBR=$0D; preserves X and zero-page $00..$0F (except $02=0 when active);
;        overrides Y to $16 (Left/Right forward swoop) or $0E (Up/Down tucked glide),
;        both of which natively hide Shield ($FF) across all 4 directions.
GaroGlide_LinkPoseOamHook:
{
  LDA.w GaroGlideTimer : BEQ .inactive
  BMI .inactive
  LDA.w !CurrentMask : CMP.b #$08 : BNE .inactive
  LDA.l GaroMaskOwned : CMP.b #$01 : BNE .inactive
  LDA.b $5D : CMP.b #$02 : BNE .inactive
  LDA.b $4D : CMP.b #$02 : BNE .inactive
  LDA.w $02E0 : BNE .inactive ; never override bunny state

  ; Override LinkOAM pose: L/R -> $16 (forward swoop), U/D -> $0E (tall hood/tucked feet).
  LDY.b #$16
  LDA.b $2F : CMP.b #$04 : BCS +
    LDY.b #$0E
  +
  STZ.b $02

  JSR GaroGlide_DrawCapeOAM
  .inactive
  RTL
}

; Draws billowing 16x16 SP-7 Garo Cape (tile $07, streamed via GaroGlide_NmiUpload)
; + 2 sleek directional 8x8 wind streaks ($C2 horiz / $CC vert, Pal 2) in Region B
; ($0DBA84, strictly behind Link).
; Keeps DBR=$0D (< $40) so ($90),Y / ($92),Y target OAM WRAM cleanly; reads local
; Bank $42 tables via .l long addressing. Preserves X, Y, DBR, and DP $00..$0F.
GaroGlide_DrawCapeOAM:
{
  PHX : PHY
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  SEP #$20

  ; Gameplay modules only, no submodule transition, Link visible.
  LDA.b $11 : BNE .exit_near
  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BNE .exit_near
  .mod_ok
  LDA.b $4B : CMP.b #$0C : BEQ .exit_near
  LDA.b $55 : BEQ .visible
  .exit_near
  BRL .exit

  .visible
  ; AirZ ($06/$07) matching LinkOAM_DrawPose ($0DA97C..$0DA98C).
  LDA.b $25 : BMI .neg_z
    LDA.b $24 : BRA .have_z
  .neg_z
  LDA.b $24 : CMP.b #$F0 : BCC .have_z
    LDA.b #$00
  .have_z
  STA.b $06 : STZ.b $07

  ; 16-bit screen anchor: $00/$01 = LinkSX16, $02/$03 = LinkSY16 - AirZ.
  REP #$20
  LDA.b $22 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $20 : SEC : SBC.b $E8 : SEC : SBC.b $06 : STA.b $02
  SEP #$20

  ; Base BG priority from layer $EE -> $04 (Cape SP-7) and $05 (Wind Pal 2).
  LDA.b $EE : AND.b #$03 : TAX
  LDA.l .prio_tbl, X
  PHA
  ORA.b #$0E : STA.b $04 ; BG prio | SP-7 (Garo Master purple/gold/crimson)
  PLA
  ORA.b #$04 : STA.b $05 ; BG prio | Pal 2 (crisp breeze streaks)

  ; Wave (0..2) -> vertical bob_y ($06: 0, -1, +1); streak drift ($07: 0..3).
  JSR GaroGlide_ComputeWave : TAX
  LDA.l .bob_tbl, X : STA.b $06
  LDA.w GaroGlideTick : LSR A : AND.b #$03 : STA.b $07
  LDA.b $2F : AND.b #$06 : STA.b $08

  CMP.b #$04 : BCS .side_facing
    BRL .up_down
  .side_facing

  ; --- Left ($04) / Right ($06): 1x 16x16 streaming cape + 2x 8x8 $C2 streaks ---
  LDA.b #$0C : JSL !GaroGlideOamAllocB ; 3 OAM slots strictly behind Link
  LDY.b #$00 : LDX.b #$00

  LDA.b $08 : CMP.b #$04 : BNE .face_right

  ; Facing Left: cape streams RIGHT at dx=+8, dy=+5+bob (normal).
  LDA.b #$08 : STA.b $0A
  LDA.b #$05 : CLC : ADC.b $06 : STA.b $0B
  LDA.b #$07 : STA.b $0C
  LDA.b $04  : STA.b $0D
  LDA.b #$02 : STA.b $0E
  JSR .emit_slot

  ; Trailing breeze streaks behind cape tip (x=+22+drift, +20+(drift^2)).
  LDA.b #$16 : CLC : ADC.b $07 : STA.b $0A
  LDA.b #$08 : STA.b $0B
  LDA.b #$C2 : STA.b $0C
  LDA.b $05  : STA.b $0D
  STZ.b $0E
  JSR .emit_slot

  LDA.b $07 : EOR.b #$02 : CLC : ADC.b #$14 : STA.b $0A
  LDA.b #$0E : STA.b $0B
  JSR .emit_slot
  BRL .exit

  .face_right
  ; Facing Right: cape streams LEFT at dx=-8, dy=+5+bob (H-flipped).
  LDA.b #-8  : STA.b $0A
  LDA.b #$05 : CLC : ADC.b $06 : STA.b $0B
  LDA.b #$07 : STA.b $0C
  LDA.b $04  : ORA.b #$40 : STA.b $0D
  LDA.b #$02 : STA.b $0E
  JSR .emit_slot

  ; Trailing breeze streaks behind cape tip (x=-14-drift, -12-(drift^2)).
  LDA.b #-14 : SEC : SBC.b $07 : STA.b $0A
  LDA.b #$08 : STA.b $0B
  LDA.b #$C2 : STA.b $0C
  LDA.b $05  : ORA.b #$40 : STA.b $0D
  STZ.b $0E
  JSR .emit_slot

  LDA.b $07 : EOR.b #$02 : STA.b $09
  LDA.b #-12 : SEC : SBC.b $09 : STA.b $0A
  LDA.b #$0E : STA.b $0B
  JSR .emit_slot
  BRL .exit

  .up_down
  ; --- Up ($00) / Down ($02): 2x symmetric 16x16 cape wings + 2x 8x8 $CC streaks ---
  LDA.b #$10 : JSL !GaroGlideOamAllocB ; 4 OAM slots strictly behind Link
  LDY.b #$00 : LDX.b #$00

  ; Cape base Y: Down = +5+bob (high mantle behind shoulders), Up = +8+bob.
  LDA.b #$08
  LDX.b $08 : BEQ +
    LDA.b #$05
  +
  CLC : ADC.b $06 : STA.b $09
  LDX.b #$00

  ; Slot 0: Left wing (normal, dx=-7)
  LDA.b #-7  : STA.b $0A
  LDA.b $09  : STA.b $0B
  LDA.b #$07 : STA.b $0C
  LDA.b $04  : STA.b $0D
  LDA.b #$02 : STA.b $0E
  JSR .emit_slot

  ; Slot 1: Right wing (H-flipped, dx=+7)
  LDA.b #$07 : STA.b $0A
  LDA.b $09  : STA.b $0B
  LDA.b $04  : ORA.b #$40 : STA.b $0D
  JSR .emit_slot

  ; Slots 2 & 3: Vertical trailing wind streaks ($CC, Pal 2).
  LDA.b #$CC : STA.b $0C
  LDA.b $05  : STA.b $0D
  STZ.b $0E

  LDA.b $08 : BNE .face_down
  ; Facing Up: streaks trail BELOW mantle (+21+drift, +19+(drift^2)).
  LDA.b #-5  : STA.b $0A
  LDA.b #$15 : CLC : ADC.b $07 : STA.b $0B
  JSR .emit_slot

  LDA.b #$0D : STA.b $0A
  LDA.b $07 : EOR.b #$02 : CLC : ADC.b #$13 : STA.b $0B
  JSR .emit_slot
  BRA .exit

  .face_down
  ; Facing Down: streaks trail ABOVE mantle (-3-drift, -1-(drift^2)).
  LDA.b #-5  : STA.b $0A
  LDA.b #-3  : SEC : SBC.b $07 : STA.b $0B
  JSR .emit_slot

  LDA.b #$0D : STA.b $0A
  LDA.b $07 : EOR.b #$02 : STA.b $09
  LDA.b #-1  : SEC : SBC.b $09 : STA.b $0B
  JSR .emit_slot

  .exit
  REP #$20
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  PLY : PLX
  RTS

  ; Writes 1 OAM slot with clean 16-bit screen-edge clipping.
  ; In:  M=8, X=8, DBR=$0D; $00/$01=BaseSX16, $02/$03=BaseSY16,
  ;      $0A=signed dx, $0B=signed dy, $0C=tile, $0D=attr, $0E=size ($00/$02),
  ;      Y=OAM low offset, X=hi-table slot index.
  ; Out: M=8, X=8; Y+=4, X+=1; preserves $00..$09, $0C..$0E.
  .emit_slot
  LDA.b $0B
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $02
  PHA ; 1,S = SY16
  CLC : ADC.w #$000F : CMP.w #$00EF : BCS .off_pop1
  SEP #$20
  LDA.b $0A
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $00
  PHA ; 1,S = SX16, 3,S = SY16
  CLC : ADC.w #$000F : CMP.w #$010F : BCS .off_pop2
  SEP #$20
  PLA : STA.b ($90), Y : INY ; X low
  PLA : AND.b #$01 : ORA.b $0E : STA.b $0F ; hi byte = X-MSB | size
  PLA : STA.b ($90), Y : INY ; Y low
  PLA                        ; discard SY16 hi
  LDA.b $0C : STA.b ($90), Y : INY
  LDA.b $0D : STA.b ($90), Y : INY
  PHY : TXA : TAY
  LDA.b $0F : STA.b ($92), Y
  PLY : INX
  RTS

  .off_pop2
  PLA
  .off_pop1
  PLA
  SEP #$20
  LDA.b #$00 : STA.b ($90), Y : INY
  LDA.b #$F0 : STA.b ($90), Y : INY
  LDA.b #$00 : STA.b ($90), Y : INY
  LDA.b #$00 : STA.b ($90), Y : INY
  PHY : TXA : TAY
  LDA.b #$01 : STA.b ($92), Y
  PLY : INX
  RTS

  .prio_tbl : db $20, $30, $20, $20
  .bob_tbl  : db $00, $FF, $01
}

; =========================================================
; NMI VRAM Streamer for Garo Master Billowing Cape (128 B -> VRAM $4070/$4170).
; Chained from GustJar_NmiUpload when !GustJarState == 0.
; Entry: M=8, X=16, DBR=$00; DMA0=$1801, VMAIN=$80.
; Exit:  A, X, Y, P, DBR preserved; $4304=#$7E & $4302=$0ADC cleanly restored.
; Fast-exits in 7 cycles (+RTL) whenever GaroGlideTimer == 0 or $80.
GaroGlide_NmiUpload:
{
  PHP : PHA
  LDA.w GaroGlideTimer : BEQ .exit_fast
  BMI .exit_fast
  LDA.w !CurrentMask : CMP.b #$08 : BNE .exit_fast
  LDA.l GaroMaskOwned : CMP.b #$01 : BNE .exit_fast
  LDA.b $5D : CMP.b #$02 : BNE .exit_fast
  LDA.b $4D : CMP.b #$02 : BNE .exit_fast
  LDA.b $10 : CMP.b #$07 : BEQ .upload
  CMP.b #$09 : BEQ .upload
  CMP.b #$0B : BEQ .upload
  .exit_fast
  PLA : PLP
  RTL

  .upload
  SEP #$20 : REP #$10
  PHX : PHY

  ; Select cape frame: Left/Right ($2F & 4) -> 0..2; Up/Down -> 3..5.
  JSR GaroGlide_ComputeWave
  PHA
  LDA.b $2F : AND.b #$04 : BNE .side_frame
    PLA : CLC : ADC.b #$03 : BRA .have_frame
  .side_frame
  PLA

  .have_frame
  REP #$20
  AND.w #$00FF : ASL #7
  CLC : ADC.w #GaroGlideCapeGfx : TAY
  SEP #$20

  LDA.b #GaroGlideCapeGfx>>16 : STA.w $4304

  ; Top row (64 B: TL + TR) -> VRAM $4070 (OAM tile $07 top)
  LDX.w #$4070 : STX.w $2116
  STY.w $4302
  LDX.w #$0040 : STX.w $4305
  LDA.b #$01 : STA.w $420B

  ; Bottom row (64 B: BL + BR) -> VRAM $4170 (OAM tile $07 bottom)
  LDX.w #$4170 : STX.w $2116
  REP #$20
  TYA : CLC : ADC.w #$0040 : STA.w $4302
  SEP #$20
  LDX.w #$0040 : STX.w $4305
  LDA.b #$01 : STA.w $420B

  ; Restore DMA0 bank ($7E) and animated BG tile source ($0ADC).
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20

  PLY : PLX
  .exit
  PLA : PLP
  RTL
}

; 6-frame 16x16 4BPP billowing Garo Cape art ($0300 = 768 B, generated by
; Scripts/Generate/build_garo_glide_cape_art.py).
GaroGlideCapeGfx:
  incbin "gfx/garo_glide_cape.4bpp"
GaroGlideCapeGfxEnd:
assert GaroGlideCapeGfxEnd-GaroGlideCapeGfx == $0300, "Garo cape GFX must be 6 x 128 B frames (768 B)"
assert (GaroGlideCapeGfx>>16) == ((GaroGlideCapeGfxEnd-1)>>16), "Garo cape GFX DMA source crosses Bank $42"

; Called by the existing contact-damage/Armor Ring hook after damage is queued.
; This deliberately does not catch floor damage or grant persistent immunity.
; Contact recoil has already been set, so CanAct's recoil guard is not used.
; The hook runs only on a real contact (vanilla $06F3DB passed its $031F/$037B
; gate), so the contact itself is the trigger. The queued damage is not
; tested: the Armor Ring halves a 1-damage bump to 0 before this runs.
GaroMask_ParryContact:
{
  PHP : PHA
  LDA.w !CurrentMask : CMP.b #$08 : BNE .done
  LDA.l GaroMaskOwned : CMP.b #$01 : BNE .done
  LDA.w GaroGuardTimer : BEQ .done
  LDA.b $11 : ORA.b $6C : ORA.b $5D : BNE .done
  LDA.w $0FFC : ORA.w $02E4 : BNE .done
  LDA.w $0308 : ORA.w $0376 : ORA.w $0377 : BNE .done
  STZ.w $0373
  STZ.b $46 : STZ.b $4D
  STZ.b $27 : STZ.b $28
  STZ.w GaroGuardTimer
  LDA.b #$20 : STA.w GaroCounterTimer
  LDA.b #$0C : STA.w $031F ; brief recovery from the blocked contact
  LDA.b #$05 : STA.w $012E
  .done
  PLA : PLP : RTL
}

; Runs at the existing sword-input hook AFTER the Y-item tick. A successful
; parry grants one Y-triggered normal sword slash; vanilla owns its animation,
; hitbox and damage. No equipment or synthetic sword state is installed.
GaroMask_CounterInput:
{
  JSL GaroMask_CanAct : BCC .done
  LDA.w GaroCounterTimer : BEQ .done
  BMI .done ; a counter slash is already live
  LDA.b $F4 : AND.b #$40 : BEQ .done
  LDA.b $3C : BNE .done
  LDA.b $3A : AND.b #$C0 : BNE .done
  LDA.l $7EF359 : BEQ .done
  CMP.b #$05 : BCS .done ; includes the smith-held $FF sentinel
  LDA.b #$40 : TRB.b $F4
  LDA.b #$80 : TSB.b $F4
  ; Mark this slash as the counter. FrameTick clears the mark when it ends.
  STA.w GaroCounterTimer
  LDA.b #$10 : STA.w GaroCooldown
  .done
  RTL
}

; =========================================================
; Point-blank counter reach.
; A parry happens at body contact, but the normal slash box sits past Link's
; body and can miss an enemy that already overlaps him. While a counter slash
; is live, the slash box also covers Link's body (X+0..15, Y+4..19), which
; contains his contact hurtbox (X+4, Y+8, 8x8) with 4 px to spare.
; Spin, dash and hammer/net boxes never reach this tail with index != 0.

ActionHitbox_SizeX = $06F4AE
ActionHitbox_SizeY = $06F530

pushpc
org $06F633
; @hook GaroMask_ActionHitboxSize kind=jsl target=GaroMask_ActionHitboxSize
; @source usdasm/bank_06.asm:SetupActionHitbox ($06F633-$06F63E)
; @assumption M/X=8, DBR=$06, X = ActionHitbox index (0 = hammer/net).
; Replaces both size loads; the helper replays them before any change.
assert read3($06F633) == $F4AEBD, "SetupActionHitbox size_x load moved"
assert read3($06F638) == $F530BD, "SetupActionHitbox size_y load moved"
  JSL GaroMask_ActionHitboxSize
  PLX
  RTS
  NOP #6
assert pc() == $06F63F
pullpc

; X and Y are free here: the caller's next instruction is PLX, and vanilla
; SetupActionHitbox already clobbers Y. Exits with M=8.
GaroMask_ActionHitboxSize:
{
  LDA.l ActionHitbox_SizeX, X : STA.b $02
  LDA.l ActionHitbox_SizeY, X : STA.b $03
  BIT.w GaroCounterTimer : BPL .done
  CPX.b #$00 : BEQ .done

  ; X axis: union of [$08:$00, +$02) and [Link X, +16).
  LDA.b $08 : XBA : LDA.b $00
  REP #$20
  PHA                                     ; 3,S after the next push = left
  LDA.b $02 : AND.w #$00FF : CLC : ADC $01, S
  PHA                                     ; 1,S = right
  LDA.b $22 : CMP $03, S : BCS +
    STA $03, S
  +
  LDA.b $22 : CLC : ADC.w #$0010 : CMP $01, S : BCC +
    STA $01, S
  +
  PLA : SEC : SBC $01, S
  SEP #$20 : STA.b $02
  REP #$20 : PLA
  SEP #$20 : STA.b $00 : XBA : STA.b $08

  ; Y axis: union of [$09:$01, +$03) and [Link Y+4, +16).
  LDA.b $09 : XBA : LDA.b $01
  REP #$20
  PHA
  LDA.b $03 : AND.w #$00FF : CLC : ADC $01, S
  PHA
  LDA.b $20 : CLC : ADC.w #$0004 : CMP $03, S : BCS +
    STA $03, S
  +
  LDA.b $20 : CLC : ADC.w #$0014 : CMP $01, S : BCC +
    STA $01, S
  +
  PLA : SEC : SBC $01, S
  SEP #$20 : STA.b $03
  REP #$20 : PLA
  SEP #$20 : STA.b $01 : XBA : STA.b $09
  .done
  RTL
}

; =========================================================
; Armored Darknut: sprite $1D (Sprite_Darknut) with room subtype 1.
; Its armor blocks every attack with a clink; only a live Garo counter slash
; (GaroCounterTimer bit 7, set by GaroMask_CounterInput) can hurt it.
; Ordinary Darknuts (subtype 0, every overworld placement) keep the original
; paths: each helper replays the replaced Darknut instructions unchanged.
; Armor bits: $0E60 bit 6 = no damage from any source, $0CAA bit 2 = sword
; and hammer clink, $0B6B bit 3 = arrows deflect.
; Callers run in bank $30 with DBR=$30, M/X=8, X = sprite slot.
if !DISABLE_SPRITES == 0

!DarknutArmoredSubtype = $01
!DarknutArmorPalette   = $02 ; ORed into OAM props: palette 4 -> 5

; Replaces LDA #$80 : STA SprDefl,X : LDA #$60 : STA SprTileDie,X in Prep.
Darknut_PrepDefense:
{
  LDA.b #$80 : STA.w SprDefl, X
  LDA.b #%01100000 : STA.w SprTileDie, X
  LDA.w SprSubtype, X : CMP.b #!DarknutArmoredSubtype : BNE .done
  JSR Darknut_SetArmor
  .done
  RTL
}

Darknut_SetArmor:
{
  LDA.w $0E60, X : ORA.b #$40 : STA.w $0E60, X
  LDA.w SprDefl, X : ORA.b #$04 : STA.w SprDefl, X
  LDA.w SprTileDie, X : ORA.b #$08 : STA.w SprTileDie, X
  RTS
}

; Replaces JSL Sprite_CheckDamageFromPlayer in Main; returns its carry.
; The armor drops only around this one check, and only for a live counter.
Darknut_CheckDamage:
{
  LDA.w SprSubtype, X : CMP.b #!DarknutArmoredSubtype : BEQ .armored
  JML Sprite_CheckDamageFromPlayer
  .armored
  BIT.w GaroCounterTimer : BPL .guarded
  LDA.w $0E60, X : AND.b #$BF : STA.w $0E60, X
  LDA.w SprDefl, X : AND.b #$FB : STA.w SprDefl, X
  .guarded
  JSL Sprite_CheckDamageFromPlayer
  PHP
  JSR Darknut_SetArmor
  PLP
  RTL
}

; Replaces LDA SprFlash,X : STA $08 in Draw.
Darknut_DrawFlash:
{
  LDA.w SprSubtype, X : CMP.b #!DarknutArmoredSubtype : BNE .plain
  LDA.w SprFlash, X : ORA.b #!DarknutArmorPalette : STA.b $08
  RTL
  .plain
  LDA.w SprFlash, X : STA.b $08
  RTL
}

; Every non-sword damage source (arrows that pass the deflect test, bombs,
; Bombchu, rods, boomerang, hookshot, thrown objects, medallions) reaches
; Sprite_ApplyCalculatedDamage. Vanilla leaves an invulnerable sprite there
; silently; an armored Darknut also clinks.
pushpc
org $06ED8E
; @hook GaroArmor_BlockedDamage kind=jsl target=GaroArmor_BlockedDamage
; @source usdasm/bank_06.asm:Sprite_ApplyCalculatedDamage ($06ED8E-$06ED94)
; @assumption M/X=8, X = sprite slot; DBR is the caller's (< $40).
; Replaces LDA $0E60,X : AND #$40 : BNE .exit_a; Z=0 takes the same exit.
assert read3($06ED8E) == $0E60BD, "ApplyCalculatedDamage invulnerable test moved"
assert read4($06ED91) == $0AD04029, "ApplyCalculatedDamage invulnerable exit moved"
  JSL GaroArmor_BlockedDamage
  BNE $06ED9F
  NOP
assert pc() == $06ED95
pullpc

GaroArmor_BlockedDamage:
{
  LDA.w $0E60, X : AND.b #$40 : BEQ .done
  LDA.w $0E20, X : CMP.b #Sprite_Darknut : BNE .blocked
  LDA.w SprSubtype, X : CMP.b #!DarknutArmoredSubtype : BNE .blocked
  LDA.w $012E : BNE .blocked
  LDA.b #$05 : STA.w $012E ; clink, the same cue as a sword tink
  .blocked
  LDA.b #$40 ; Z=0: vanilla's invulnerable exit
  .done
  RTL
}
endif
