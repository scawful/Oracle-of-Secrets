; =========================================================
; Ganondorf cinematics and combat feel (bank $2B tail, $2BE800-$2BEFFF)
;
; Included from Sprites/Bosses/ganondorf.asm right after the relocated
; falling-floor sheet. Bank $2A is full, so the arrival, phase-change and
; death sequences, the hit-stop and the stun sparks live here and are reached
; by JSL. Every public entry is M=8 X=8 with X = the Ganondorf slot and keeps X.
; Entries that read local tables set DBR=$2B themselves (bank < $40, so .w
; sprite tables still hit the low-WRAM mirror).
;
; Beats (60 frames = 1 s), following ~/.context/knowledge/hobby/oracle-boss-pacing.md:
;   Arrival (action 0, both arenas):
;     setup     music fades to silence, Link is held ($02E4), silhouette row
;     gather    80f hidden: dark sparks sweep in toward the spawn point,
;               quake in the last 40f
;     strike    violet COLDATA flash + lightning, kneeling silhouette appears
;     rise      80f: flicker in, palette fades up, height 0 -> $10,
;               kneel -> stand -> ready -> half -> raised; at $16 a radial
;               power burst and the battle theme (Ganondorf_PlayTheme)
;     release   Link is freed; Float with a short opening breather
;   Hit-stop: every counted sword hit freezes all sprites ($0FC1) 6f; a phase
;     change 22f; the killing blow 30f. CsDir_TriggerHitStop re-arms $0FC1 each
;     frame from CsDir_FrameTick (Link_Main clears it at the top of every frame).
;   Phase change (hits 6 and 3, rule 9 "stage changes are events"):
;     magenta flash + quake, Ganondorf's live hazards are cleared, a radial
;     burst, then a surge: he rises to $20 in the raised pose, his palette
;     burns white and cools back, sparks lift off his robe, and nothing
;     attacks for $A0 frames (SprTimerA/SprTimerD both $A0).
;   Stun: two sparks orbit his head (OAM slot 6, free in the hurt frame).
;   Hit grace (rule 8): a cast never starts while Link is still flashing.
;   Death ($FF frames after a 30f white hit-stop, music fades out):
;     $FF-$B0 throes: rises to $18, white-hot strobe, fiery bursts + blasts
;     $AF-$71 burn-out: palette chars to a black silhouette, bursts continue
;     $70     climax: white flash behind the silhouette, ring of sparks,
;             boss-dying cry
;     $6F-$01 unravel: the silhouette bleaches white and sheds rising sparks;
;             at $30 the teleport hiss, then Ganondorf_Draw flickers him out.
;             Keep $012C (the phantom) and Sanctum $0000 share this; their
;             existing timer-0 endings (Keep victory, beast hand-off) remain.
;
; Cosmetic children are Sprite_GanonBall action 2 (harmless dissipation):
;   SprMiscE 0 = stationary flare (ball art -> spark -> blink)
;   SprMiscE 6 = moving spark (spark -> blink); DissipateMain moves MiscE 2 and 6
;   (3 is a dissipating bat, which must stay put).
; They share OBJ palette 6, so they darken, bleach and fade with the body.
; Spawns stop at !GCine_FxCap live sprites; a full room skips the effect.
; CPU budget (Mesen frame-ready profile, Keep $012C, 2026-12-08): the fight
; frame already uses ~210 of 262 scanlines with Ganondorf alone, and each live
; spark adds ~7. At 9-12 sparks the phase change and death dropped frames
; (tripwire lag), so at most 6 live sprites (Ganondorf + 5) and 4-spark rings.
; =========================================================

!GCine_FxCap = 6
!GCine_Spark = $06

GanonCine_Bank2BStart:

; ---------------------------------------------------------
; Public entries


; Long, action 0 only. C set = draw Ganondorf this frame.
GanonCine_IntroVisible:
{
  LDA.w SprMiscA, X : CMP.b #$02 : BCC .hide
  LDA.w SprTimerA, X : CMP.b #$40 : BCC .show
  LDA.b $1A : AND.b #$02 : BEQ .hide
  .show
  SEC
  RTL
  .hide
  CLC
  RTL
}

; Action 0. Runs the whole arrival and hands over to Float.
GanonCine_Intro:
{
  PHB : PHK : PLB
  LDA.w SprMiscA, X : BEQ .setup
  CMP.b #$01 : BEQ .gather
  JMP .materialize

  .setup
    INC.w SprMiscA, X
    ; Module07_02 reloads palettes after Prep: refresh the fade target and
    ; start from a black silhouette row.
    JSL ApplyGanondorfPalette
    JSR GanonCine_BlackRow
    STZ.w SprHeight, X
    STZ.w SprFrame, X
    LDA.b #$01 : STA.w $02E4
    STZ.b $27 : STZ.b $28
    LDA.b #$35 : STA.w $012E ; low rumble under the silence
    LDA.b #$50 : STA.w SprTimerA, X
    PLB
    RTL

  .gather
    LDA.w SprTimerA, X : BEQ .strike
    CMP.b #$28 : BCS +
      JSR GanonCine_Quake
    +
    LDA.w SprTimerA, X : AND.b #$03 : BNE .gather_done
      ; One spark every 4 frames, sweeping around the spawn point.
      LDA.w SprTimerA, X : LSR #2 : AND.b #$07
      LDY.b #$00 : JSR GanonCine_SpawnDir
    .gather_done
    PLB
    RTL

  .strike
    JSR GanonCine_StopQuake
    INC.w SprMiscA, X
    LDA.b #$50 : STA.w SprTimerA, X
    LDA.b #!Ganon_FrameHurt : STA.w SprFrame, X ; kneeling silhouette
    LDA.b #$26 : STA.w $012F ; lightning
    LDA.b #$0C : STA.w $012E
    LDA.b #$0C : STA.b $0F
    LDA.b #$10 : LDY.b #$8C : JSR GanonCine_Fx ; 16f shake, 12f violet flash
    PLB
    RTL

  .materialize
    LDA.b $1A : AND.b #$01 : BNE +
      JSR GanonCine_FadeIn
      LDA.w SprHeight, X : CMP.b #$10 : BCS +
        INC.w SprHeight, X
    +
    LDA.w SprTimerA, X : BEQ .release
    LDY.b #$00
    .pose
      CMP.w .pose_at, Y : BCS .pose_found
      INY : CPY.b #$04 : BCC .pose
    .pose_found
    LDA.w .pose_frame, Y : STA.w SprFrame, X
    LDA.w SprTimerA, X : CMP.b #$16 : BNE .rise_done
      ; Reveal: radial power burst and the battle theme on the same beat.
      LDY.b #$01 : JSR GanonCine_SpawnRing
      LDA.b #$27 : STA.w $012F ; Agahnim charge
      JSL Ganondorf_PlayTheme
      STZ.b $0F
      LDA.b #$0C : LDY.b #$00 : JSR GanonCine_Fx ; shake only
    .rise_done
    PLB
    RTL

  .release
    STZ.w $02E4
    STZ.w SprMiscA, X
    STZ.w SprFrame, X
    LDA.b #$01 : STA.w SprAction, X
    LDA.b #$30 : STA.w SprTimerA, X
    LDA.b #$20 : STA.w SprTimerD, X
    PLB
    RTL

  ; Timer thresholds (descending) -> kneel, stand, ready, half, raised.
  .pose_at    : db $38, $28, $20, $18
  .pose_frame : db !Ganon_FrameHurt, !Ganon_FrameIdle, !Ganon_FrameReady
                db !Ganon_FrameHalf, !Ganon_FrameRaised
}

; Ganondorf_Stunned, after a counted hit that did not kill (SprMiscF > 0).
; C set = a phase change took over the state machine this frame.
GanonCine_OnHit:
{
  PHB : PHK : PLB
  LDA.b #$06 : JSR GanonCine_HitStop
  LDA.w SprMiscF, X : CMP.b #$06 : BEQ .phase
  CMP.b #$03 : BEQ .phase
    PLB
    CLC
    RTL
  .phase
  LDA.b #$16 : JSR GanonCine_HitStop
  LDA.b #$0E : STA.b $0F
  LDA.b #$1C : LDY.b #$9F : JSR GanonCine_Fx ; quake + magenta flash
  LDA.b #$26 : STA.w $012F
  LDA.b #$0C : STA.w $012E
  JSR GanonCine_ClearHazards
  LDA.b #$01 : STA.w SprAction, X
  LDA.b #$A0 : STA.w SprTimerA, X : STA.w SprTimerD, X
  STZ.w SprMiscA, X
  STZ.w SprMiscB, X
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  LDA.b #$FF : STA.w SprMiscD, X
  LDA.w SprCustom, X : AND.b #$03 : ORA.b #$40 : STA.w SprCustom, X ; bit 6 = surge
  LDA.w SprGfxProps, X : ORA.b #$40 : STA.w SprGfxProps, X
  LDA.b #!Ganon_FrameRaised : STA.w SprFrame, X
  LDY.b #$01 : JSR GanonCine_SpawnRing
  PLB
  SEC
  RTL
}

; Ganondorf_Float prologue. C set = this frame is consumed (caller returns).
GanonCine_FloatSurge:
{
  PHB : PHK : PLB
  LDA.w SprCustom, X : AND.b #$40 : BEQ .grace
  LDA.w SprTimerA, X : CMP.b #$60 : BCS .surge
    LDA.w SprCustom, X : AND.b #$BF : STA.w SprCustom, X
    BRA .grace
  .surge
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  LDA.b #!Ganon_FrameRaised : STA.w SprFrame, X
  LDA.w SprHeight, X : CMP.b #$20 : BCS +
    INC.w SprHeight, X
  +
  LDA.w SprTimerA, X : AND.b #$07 : BNE +
    JSR GanonCine_SpawnWisp
  +
  ; Palette flare: burn toward white for 16 frames, then cool back.
  LDA.w SprTimerA, X : CMP.b #$90 : BCC .cool
    LDA.b #$00 : JSR GanonCine_DeathPal
    BRA .consumed
  .cool
  LDA.b $1A : AND.b #$01 : BNE .consumed
    JSR GanonCine_FadeIn
  .consumed
  PLB
  SEC
  RTL

  .grace
  ; Hit grace: never start a cast while Link is still flashing from damage.
  LDA.w $031F : BEQ .free
  LDA.w SprTimerA, X : CMP.b #$10 : BCS .free
    LDA.b #$10 : STA.w SprTimerA, X
  .free
  PLB
  CLC
  RTL
}

; Ganondorf_Stunned .die. Starts action 6 with the killing-blow beat.
GanonCine_StartDeath:
{
  PHB : PHK : PLB
  LDA.b #$06 : STA.w SprAction, X
  LDA.b #$FF : STA.w SprTimerA, X
  LDA.w SprGfxProps, X : ORA.b #$40 : STA.w SprGfxProps, X
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  JSL Sprite_KillFriends
  LDA.b #$1E : JSR GanonCine_HitStop
  LDA.b #$10 : STA.b $0F
  LDA.b #$20 : LDY.b #$FF : JSR GanonCine_Fx ; white flash + heavy quake
  LDA.b #$F1 : STA.w $012C ; the theme fades: the silence is the cue
  LDA.b #$21 : STA.w $012F
  LDA.b #$0C : STA.w $012E
  PLB
  RTL
}

; Ganondorf_Dead while SprTimerA != 0.
GanonCine_DeathTick:
{
  PHB : PHK : PLB
  LDA.w SprTimerA, X : CMP.b #$60 : BCC .calm
    JSR GanonCine_Quake
    BRA .beat
  .calm
  ; Settle the BG once; the climax shake (CsDir, $70-$59) clears itself.
  CMP.b #$5F : BNE .beat
    JSR GanonCine_StopQuake
  .beat
  LDA.w SprTimerA, X : CMP.b #$B0 : BCC .after_throes
  ; --- throes: rise, white-hot strobe, fiery bursts ---
  LDA.w SprHeight, X : CMP.b #$18 : BCS +
    LDA.b $1A : AND.b #$03 : BNE +
      INC.w SprHeight, X
  +
  LDA.b $1A : AND.b #$04 : BEQ .strobe_cool
    LDA.b #$00 : JSR GanonCine_DeathPal
    BRA .bursts
  .strobe_cool
    JSR GanonCine_FadeIn
  .bursts
  LDA.w SprTimerA, X : AND.b #$07 : BNE .exit
    JSR GanonCine_SpawnBurst
    LDA.w SprTimerA, X : AND.b #$0F : BNE .exit
      LDA.b #$0C : STA.w $012E
  .exit
  PLB
  RTL

  .after_throes
  CMP.b #$70 : BCC .unravel
  BNE .char
    ; Climax: white flash behind the black silhouette.
    LDA.b #$14 : STA.b $0F
    LDA.b #$18 : LDY.b #$FF : JSR GanonCine_Fx
    LDA.b #$22 : STA.w $012F ; boss dying
    LDY.b #$01 : JSR GanonCine_SpawnRing
    PLB
    RTL
  .char
  LDA.b $1A : AND.b #$01 : BNE +
    LDA.b #$01 : JSR GanonCine_DeathPal
  +
  LDA.w SprTimerA, X : AND.b #$07 : BNE .exit
    JSR GanonCine_SpawnBurst
    BRA .exit

  .unravel
  CMP.b #$30 : BNE +
    LDA.b #$28 : STA.w $012F ; the phantom tears away
  +
  LDA.b $1A : AND.b #$01 : BNE +
    LDA.b #$00 : JSR GanonCine_DeathPal
  +
  LDA.w SprTimerA, X : AND.b #$03 : BNE .exit
    JSR GanonCine_SpawnWisp
    BRA .exit
}

; Ganondorf_Draw, after Ganon_DrawFrame. ($90)/($92) still hold this sprite's
; OAM block and $00/$02 its screen origin. Stunned only: two sparks orbit his
; head on alternate frames in OAM slot 6 (the hurt frame uses slots 0-5 and
; Sprite_DrawShadow owns slot 7).
GanonCine_DrawStunFx:
{
  LDA.w SprAction, X : CMP.b #$04 : BEQ .stunned
    RTL
  .stunned
  PHB : PHK : PLB
  STZ.b $0E
  LDA.b $1A : AND.b #$01 : BEQ +
    LDA.b #$10 : STA.b $0E
  +
  LDA.b $1A : LSR A : CLC : ADC.b $0E : AND.b #$1F : TAY
  LDA.w .orbit_x, Y : STA.b $0C
  LDA.w .orbit_y, Y : STA.b $0D
  REP #$20
  LDA.b $0C : AND.w #$00FF : CMP.w #$0080 : BCC +
    ORA.w #$FF00
  +
  CLC : ADC.b $00 : STA.b $0A
  LDA.b $0D : AND.w #$00FF : CMP.w #$0080 : BCC +
    ORA.w #$FF00
  +
  CLC : ADC.b $02 : SEC : SBC.w #$001C : STA.b $08
  LDA.b $0A : CLC : ADC.w #$0010 : CMP.w #$0110 : BCS .off
  LDA.b $08 : CLC : ADC.w #$0010 : CMP.w #$0100 : BCS .off
  SEP #$20
  LDY.b #$18
  LDA.b $0A : STA.b ($90), Y : INY
  LDA.b $08 : STA.b ($90), Y : INY
  LDA.b $1A : AND.b #$08 : BEQ +
    LDA.b #GanonSpark_TileB-GanonSpark_TileA
  +
  CLC : ADC.b #GanonSpark_TileA
  STA.b ($90), Y : INY
  LDA.b #$3D : STA.b ($90), Y
  LDY.b #$06
  LDA.b $0B : AND.b #$01 : ORA.b #$02 : STA.b ($92), Y
  PLB
  RTL
  .off
  SEP #$20
  PLB
  RTL

  .orbit_x
    db 0, 2, 4, 6, 8, 9, 10, 11, 11, 11, 10, 9, 8, 6, 4, 2
    db 0, -2, -4, -6, -8, -9, -10, -11, -11, -11, -10, -9, -8, -6, -4, -2
  .orbit_y
    db 4, 4, 4, 3, 3, 2, 2, 1, 0, -1, -2, -2, -3, -3, -4, -4
    db -4, -4, -4, -3, -3, -2, -2, -1, 0, 1, 2, 2, 3, 3, 4, 4
}

; Long, from LinkMain_FrameHook (Masks/mask_routines.asm), after CsDir_FrameTick.
; Runs after Underworld_HandleLayerEffect and Link_Main's STZ $0FC1, before any
; sprite. Any M/X/DBR; keeps X/Y.
;  - Hit-stop: re-arm the sprite freeze while CsDir_HitStopTmr runs.
;  - Flash: layer effects such as LayerEffect_Ganon ($0AFFAC, the Sanctum's
;    effect 7) rewrite CGADSUB every frame, which cut director flashes to one
;    frame. Hold the flash math ($23, CsDir_ArmFlashInternal) while it runs;
;    CsDir_RestoreFlash and the layer effect take $9A back afterwards.
CineFx_FrameTick:
{
if defined("CUTSCENE_DIRECTOR_DEFINED")
  PHP : SEP #$20
  LDA.l CsDir_HitStopTmr : BEQ .no_stop
    DEC : STA.l CsDir_HitStopTmr
    LDA.b #$01 : STA.l $7E0FC1
  .no_stop
  LDA.l CsDir_FlashTmr : BEQ .done
    LDA.b #$23 : STA.l $7E009A
  .done
  PLP
endif
  RTL
}

; ---------------------------------------------------------
; Local helpers (DBR=$2B, M=8 X=8, X = Ganondorf slot, X kept)

; A = frames. Global hit-stop: every sprite's AI and timers pause. Link_Main
; clears $0FC1 at the top of each frame, so CsDir_FrameTick re-arms it from
; CsDir_HitStopTmr; this also freezes the sprites still to run this frame.
; The longest pending request wins.
GanonCine_HitStop:
{
if defined("CUTSCENE_DIRECTOR_DEFINED")
  CMP.l CsDir_HitStopTmr : BCC .keep
    STA.l CsDir_HitStopTmr
  .keep
  LDA.b #$01 : STA.w SprFreeze
endif
  RTS
}

; A = shake frames, $0F = flash frames (0 = none), Y = COLDATA byte.
GanonCine_Fx:
{
if defined("CUTSCENE_DIRECTOR_DEFINED")
  PHX
  LDX.b $0F
  JSL CsDir_TriggerFx|$800000
  PLX
endif
  RTS
}

; Ganondorf's live attacks (rally ball, shards, bats) dissolve into their
; normal harmless puff; Keese pop. Puffs, wakes and afterimages finish on
; their own.
GanonCine_ClearHazards:
{
  STX.b $0E
  LDY.b #$0F
  .next
    CPY.b $0E : BEQ .skip
    LDA.w SprState, Y : BEQ .skip
    LDA.w SprType, Y : CMP.b #$11 : BEQ .keese
    CMP.b #Sprite_GanonBall : BNE .skip
      LDA.w SprAction, Y : CMP.b #$02 : BEQ .skip
      CMP.b #$04 : BCS .skip
        PHX : PHY : TYX
        JSL GanonBall_StartDissipationL
        PLY : PLX
        BRA .skip
    .keese
      LDA.b #$06 : STA.w SprState, Y
      LDA.b #$1F : STA.w SprTimerA, Y
  .skip
    DEY : BPL .next
  RTS
}

; A = SprMiscE kind (0 flare, !GCine_Spark spark), $0F = lifetime.
; C set + Y = child at Ganondorf's body center with no speed.
GanonCine_SpawnFx:
{
  PHA
  LDA.b $0F : PHA
  STZ.b $0E
  LDY.b #$0F
  .count
    LDA.w SprState, Y : BEQ +
      INC.b $0E
    +
    DEY : BPL .count
  LDA.b $0E : CMP.b #!GCine_FxCap : BCS .full
  LDA.b #Sprite_GanonBall : JSL Sprite_SpawnDynamically : BMI .full
  PLA : STA.w SprTimerA, Y
  PLA : STA.w SprMiscE, Y
  LDA.w SprX, X : STA.w SprX, Y
  LDA.w SprXH, X : STA.w SprXH, Y
  LDA.w SprY, X : SEC : SBC.w SprHeight, X : STA.w SprY, Y
  LDA.w SprYH, X : SBC.b #$00 : STA.w SprYH, Y
  LDA.w SprFloor, X : STA.w SprFloor, Y
  LDA.b #$00
  STA.w SprHeight, Y : STA.w SprXSpeed, Y : STA.w SprYSpeed, Y
  STA.w SprXRound, Y : STA.w SprYRound, Y
  STA.w SprFlash, Y : STA.w SprPause, Y
  STA.w SprDeath, Y : STA.w SprDmgTaken, Y : STA.w SprRecoil, Y
  STA.w SprSubtype, Y : STA.w SprMiscB, Y : STA.w SprMiscC, Y
  LDA.b #$FF : STA.w SprMiscD, Y
  LDA.b #$02 : STA.w SprAction, Y
  LDA.b #$C0 : STA.w SprGfxProps, Y
  LDA.b #$46 : STA.w SprDefl, Y ; ignores weapons; survives KillFriends
  LDA.b #$40 : STA.w SprHitbox, Y
  LDA.b #$80 : STA.w SprNbrOAM, Y ; one tile, harmless
  SEC
  RTS
  .full
  PLA : PLA
  CLC
  RTS
}

; Y = child. Adds signed $0C to its X and signed $0D to its Y.
GanonCine_FxOffset:
{
  LDA.b $0C : BPL .xp
    CLC : ADC.w SprX, Y : STA.w SprX, Y
    LDA.w SprXH, Y : ADC.b #$FF : STA.w SprXH, Y
    BRA .y
  .xp
    CLC : ADC.w SprX, Y : STA.w SprX, Y
    LDA.w SprXH, Y : ADC.b #$00 : STA.w SprXH, Y
  .y
  LDA.b $0D : BPL .yp
    CLC : ADC.w SprY, Y : STA.w SprY, Y
    LDA.w SprYH, Y : ADC.b #$FF : STA.w SprYH, Y
    RTS
  .yp
    CLC : ADC.w SprY, Y : STA.w SprY, Y
    LDA.w SprYH, Y : ADC.b #$00 : STA.w SprYH, Y
    RTS
}

; A = direction 0-7 (E, SE, S, SW, W, NW, N, NE), Y = 0 converge / 1 burst.
; Converge: starts on a 40px ring and flies into the center (20 frames).
; Burst: starts at the center and flies out. A, X and Y are kept.
GanonCine_SpawnDir:
{
  PHA : PHY
  LDA.w .life, Y : STA.b $0F
  LDA.b #!GCine_Spark : JSR GanonCine_SpawnFx : BCC .fail
  PHX
  LDA $03, S : TAX ; direction (S+1 = X, S+2 = mode, S+3 = direction)
  LDA $02, S : BNE .out
    LDA.w .ox, X : STA.b $0C
    LDA.w .oy, X : STA.b $0D
    LDA.w .vx, X : EOR.b #$FF : INC A : STA.w SprXSpeed, Y
    LDA.w .vy, X : EOR.b #$FF : INC A : STA.w SprYSpeed, Y
    PLX
    JSR GanonCine_FxOffset
    BRA .ok
  .out
    LDA.w .vx, X : STA.w SprXSpeed, Y
    LDA.w .vy, X : STA.w SprYSpeed, Y
    PLX
  .ok
  PLY : PLA
  SEC
  RTS
  .fail
  PLY : PLA
  CLC
  RTS

  .life : db $14, $18
  .ox   : db  40,  28,   0, -28, -40, -28,   0,  28
  .oy   : db   0,  28,  40,  28,   0, -28, -40, -28
  .vx   : db $20, $16, $00, $EA, $E0, $EA, $00, $16
  .vy   : db $00, $16, $20, $16, $00, $EA, $E0, $EA
}

; Y = mode (see GanonCine_SpawnDir). Four cardinal sparks in opposite pairs
; (E+W, then S+N), so a ring the sprite cap cuts short stays symmetric. Keeps X.
GanonCine_SpawnRing:
{
  LDA.b #$03
  .next
    PHA
    PHY
    TAY : LDA.w .dirs, Y
    PLY
    JSR GanonCine_SpawnDir
    PLA
    BCC .done
    DEC A : BPL .next
  .done
  RTS

  .dirs : db 6, 2, 4, 0 ; read from index 3 down: E, W, S, N
}

; A rising spark from a random point on the lower robe.
GanonCine_SpawnWisp:
{
  LDA.b #$14 : STA.b $0F
  LDA.b #!GCine_Spark : JSR GanonCine_SpawnFx : BCC .done
  JSL GetRandomInt : AND.b #$1F : SEC : SBC.b #$10 : STA.b $0C
  JSL GetRandomInt : AND.b #$0F : SEC : SBC.b #$04 : STA.b $0D
  JSR GanonCine_FxOffset
  JSL GetRandomInt : AND.b #$07 : SEC : SBC.b #$04 : STA.w SprXSpeed, Y
  LDA.b #$E8 : STA.w SprYSpeed, Y
  .done
  RTS
}

; A stationary flare at a random point on the body.
GanonCine_SpawnBurst:
{
  LDA.b #$0E : STA.b $0F
  LDA.b #$00 : JSR GanonCine_SpawnFx : BCC .done
  JSL GetRandomInt : AND.b #$1F : SEC : SBC.b #$10 : STA.b $0C
  JSL GetRandomInt : AND.b #$1F : SEC : SBC.b #$18 : STA.b $0D
  JSR GanonCine_FxOffset
  .done
  RTS
}

; Vanilla quake offsets on the BG layers (same table as Ganondorf_Quake).
GanonCine_Quake:
{
  PHX
  REP #$20
  LDA.b $1A : AND.w #$0001 : ASL A : TAX
  LDA.l $01C961, X : STA.w $011A
  LDA.l $01C965, X : STA.w $011C
  SEP #$20
  PLX
  RTS
}

GanonCine_StopQuake:
{
  REP #$20
  STZ.w $011A : STZ.w $011C
  SEP #$20
  RTS
}

; Live OBJ palette 6 row to black (the fade-target copy is untouched).
GanonCine_BlackRow:
{
  PHX
  REP #$20
  LDA.w #$0000
  LDX.b #$1C
  .black
    STA.l $7EC6C2, X
    DEX : DEX : BPL .black
  SEP #$20
  PLX
  RTS
}

; ---------------------------------------------------------
; Finale palette fades (moved from bank $2A).

; One fade step of Ganondorf's live row toward GanondorfPalette.
GanonCine_FadeIn:
{
  PHX
  REP #$30
  LDA.w #GanondorfPalette+2 : STA.b $00
  LDA.w #(GanondorfPalette+2)>>16 : STA.b $02
  LDX.w #$01C2 : LDA.w #$000F : JSR Finale_PalStepN
  SEP #$30
  LDA.b #$01 : STA.b $15
  PLX
  RTS
}

; Ganondorf's live row (OBJ palette 6, colors 1-15) one step toward white
; (A = 0) or black (A != 0). Keeps X.
GanonCine_DeathPal:
{
  PHX
  REP #$30
  AND.w #$00FF : BEQ .white
    LDA.w #Ganondorf_DeathBlack : BRA .target
  .white
  LDA.w #Ganondorf_DeathWhite
  .target
  STA.b $00
  LDA.w #Ganondorf_DeathWhite>>16 : STA.b $02
  LDX.w #$01C2 : LDA.w #$000F : JSR Finale_PalStepN
  SEP #$30
  LDA.b #$01 : STA.b $15
  PLX
  RTS
}

; Long form for bank $2A callers (Ganondorf_DeathPal stub, beast death).
Ganondorf_DeathPalL:
{
  PHB : PHK : PLB
  JSR GanonCine_DeathPal
  PLB
  RTL
}

; Steps each 5-bit channel of A colors in the live buffer ($7EC500+X) by 2
; toward the colors at [$00],Y.
; In: M=16 X=16, DBR=$2B, A=color count, X=buffer offset of the first color,
;     $00-$02 = long pointer to the target colors. Scratch $04-$0F.
Finale_PalStepN:
{
  STA.b $0E
  LDY.w #$0000
  .color
    LDA.l $7EC500, X : STA.b $04
    LDA.b [$00], Y : STA.b $06
    STZ.b $08
    PHY
    LDY.w #$0004
    .channel
      LDA.b $06 : AND.w .mask, Y : STA.b $0C
      LDA.b $04 : AND.w .mask, Y
      CMP.b $0C : BEQ .set
      BCS .down
        CLC : ADC.w .step, Y
        CMP.b $0C : BCC .set
        BRA .target
      .down
        SEC : SBC.w .step, Y : BCC .target
        CMP.b $0C : BCS .set
      .target
      LDA.b $0C
      .set
      ORA.b $08 : STA.b $08
      DEY : DEY : BPL .channel
    PLY
    LDA.b $08 : STA.l $7EC500, X
    INX : INX : INY : INY
    DEC.b $0E : BNE .color
  RTS

  .mask : dw $001F, $03E0, $7C00
  .step : dw $0002, $0040, $0800
}

; One fade step for the freed Kydreeok: body (BG2 palette 7) and parts
; (sprite palette 4), colors 1-7. Called every 4th frame by kydreeok.asm.
; In: A (8-bit) = 0 toward its own colors, nonzero toward white.
Kydreeok_FinalePal:
{
  PHP : PHB : PHK : PLB
  REP #$30
  PHX
  AND.w #$00FF : BEQ .own
    LDA.w #.white : STA.b $00 : PHA
    BRA .go
  .own
    LDA.w #.parts : PHA
    LDA.w #.body : STA.b $00
  .go
  LDA.w #.body>>16 : STA.b $02
  LDX.w #$00E2 : LDA.w #$0007 : JSR Finale_PalStepN
  PLA : STA.b $00
  LDX.w #$0182 : LDA.w #$0007 : JSR Finale_PalStepN
  PLX
  SEP #$20
  LDA.b #$01 : STA.b $15
  PLB : PLP
  RTL

  .body  : dw $7FFF, $319B, $15B6, $369E, $14A5, $7E56, $65CA ; kydreeok.asm ApplyPalette
  .parts : dw $7FFF, $319B, $1596, $369E, $14A5, $7E56, $65CA ; kydreeok.asm ApplyPartPalette
  .white : dw $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF
}

Ganondorf_DeathWhite:
  dw $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF
  dw $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF
Ganondorf_DeathBlack:
  dw $0000, $0000, $0000, $0000, $0000, $0000, $0000, $0000
  dw $0000, $0000, $0000, $0000, $0000, $0000, $0000

; OBJ palette 6, colors 0-15 (read with long addressing).
GanondorfPalette:
  incbin ganondorf.pal

print "End of Ganondorf cinema (bank $2B) ", pc
