; =========================================================
; Ganondorf finale — 3-phase sorcerer duel (Room $00) -> Beast Ganon hand-off
;
; After Kydreeok dies in room $00, room tag $3D (Triforce door) calls
; Ganondorf_DoorGate. The gate spawns Ganondorf ($D3) once and keeps the
; door shut until both Ganondorf and Ganon Beast are defeated.
;
; Phases (by remaining hits SprMiscF out of 9; 3 hits per stun):
;   Phase 1 (9..7): Classic Dead Man's Volley ($10 orb, 1-3 returns), single
;                   cast bat after stun, floor-edge collapse stomp.
;   Phase 2 (6..4): Relentless Sorcerer — charge-surge telegraph SFX, faster
;                   volley glide ($0C) & 2-3 returns, 4-way Shockwave Ground-
;                   Stomp, Telegraphed Teleport Feint after stomp, Twin-Bat Sweep.
;   Phase 3 (3..1): Desperate Surge — fastest volley glide ($10), twin flanking
;                   dark-magic bolts on every return stroke, 8-way Shockwave
;                   Ground-Stomp, 3-Bat V-Formation Swarm -> Beast Ganon hand-off!
;
; Original 32x40 art: one $1800 sheet, plus the vanilla $800 falling-floor slot.
; Source art and generated OAM tables: Data/graphics/ganondorf/ and
; Scripts/Generate/build_ganondorf_art.py.
; Lives in free bank $2A, so it costs no bank $30-$32 bytes.
; =========================================================

Ganon_SetupActionHitbox = $06F57E ; SetupActionHitbox_long (Link's weapon box -> pos1)

!Ganon_HitsPerStun  = 3
!Ganon_TotalHits    = 9
!GANONDORF_NMI_UPLOAD = 1
!Ganondorf_SanctumRoom      = $0000 ; Sanctum ($0000): Ganondorf -> Beast Ganon (or direct Beast)
!Ganondorf_KeepRoom         = $012C ; LW Upper Kalyxo Castle Keep ($012C, OOSR v1 behind $0030 North Curtain)
!Ganondorf_KeepBossFlagLive = $80   ; $0403 bit 7 (vanilla room boss-defeated flag)
!Ganondorf_KeepBossFlagSram = $08   ; $7EF001+($012C*2) = $7EF259 bit 3 ($0403>>4)
!Ganondorf_KeepBossSramHi   = $7EF001+(!Ganondorf_KeepRoom*2) ; $7EF259 (RMFLG12C+1, checksummed room SRAM)
!Ganon_BallSpeed    = $14
!Ganon_BallSpeedMid = $18
!Ganon_BallSpeedEnd = $1C
!Ganon_BallSpeedMax = $2A
!Ganon_ReturnBoost  = $08
!Ganon_ReturnMax    = $34
!Ganon_GlideSpeed   = $08
!Ganon_GlideSpeedP2 = $0A
!Ganon_GlideSpeedP3 = $0C
!Ganon_BatSpeed     = $18
!Ganon_BatLifetime  = $60

!Ganon_FrameIdle     = 0
!Ganon_FrameCast     = 1
!Ganon_FrameHurt     = 2
!Ganon_FrameRelease  = 5
; Frames 6/7 remain in the source sheet for future side-art revisions.
!Ganon_FrameBackA    = 8
!Ganon_FrameChargeA  = 10
!Ganon_FrameReady    = 12
!Ganon_FrameHalf     = 13
!Ganon_FrameRaised   = 14
!Ganon_FrameGather   = 15
!Ganon_FrameWindup   = 16
!Ganon_FrameFollow   = 17
!Ganon_FrameRecover  = 18
!Ganon_FrameBat      = 19

pushpc

; Sprite_SpawnSecret's terrain secret $10 still selects vanilla Stal ($D3).
; This include replaces that slot with Ganondorf, so retire the old terrain
; spawn while the finale is enabled. Zero takes the existing no-actor exit
; before Sprite_SpawnDynamically; other secrets and the finale gate are intact.
assert read1($068203) == Sprite_Ganondorf, "Terrain Stal secret sprite changed"
org $068203 ; @hook module=Sprites kind=data protected_size=1 name=GanondorfRetireTerrainStal
  db $00

org $2A8000

; =========================================================
; Ganondorf ($D3)

!SPRID              = Sprite_Ganondorf
!NbrTiles           = 07  ; zero-based: up to 6 body + held ball + shadow
!Harmless           = 00
!HVelocity          = 00
!Health             = 00  ; set in prep; refilled each frame (hits are counted)
!Damage             = 04  ; contact damage class
!DeathAnimation     = 00
!ImperviousAll      = 01  ; cleared only while stunned
!SmallShadow        = 00
!Shadow             = 01
!Palette            = 00
!Hitbox             = 10  ; retain slice 1's $0A combat box (32x40 at -8/-8)
!Persist            = 01
!Statis             = 00
!CollisionLayer     = 01
!CanFall            = 00
!DeflectArrow       = 01
!WaterSprite        = 00
!Blockable          = 00
!Prize              = 00
!Sound              = 00
!Interaction        = 00
!Statue             = 00
!DeflectProjectiles = 00
!ImperviousArrow    = 00
!ImpervSwordHammer  = 00
!Boss               = 01
%Set_Sprite_Properties(Sprite_Ganondorf_Prep, Sprite_Ganondorf_Long)

Sprite_Ganondorf_Long:
{
  PHB : PHK : PLB
  ; BossReinject ($7E1EA7):
  ;   $00      = VRAM ready
  ;   $01      = fairy revive (Game Over reloaded sheets/palettes -> re-inject)
  ;   $80..$9F = Human Ganondorf NMI VBlank DMA stream in flight (32 x 256 B)
  ;   $C0..$D7 = Beast Ganon NMI VBlank DMA stream in flight (24 x 256 B)
  LDA.w BossReinject : BEQ .no_reinject
  BMI .streaming
    STZ.w BossReinject
    LDA.w SprAction, X : CMP.b #$08 : BCC .ganon_reinject
      JSR Beast_Reinject ; beast sheet + palette + malice colors
      BRA .check_stream
    .ganon_reinject
    JSL ApplyGanondorfGraphics
    JSL ApplyGanondorfPalette
  .check_stream
  LDA.w BossReinject : BMI .streaming
  .no_reinject
  ; Avoid a 1-frame Castle SP-6 flash on the first post-stream Intro frame:
  ; skip draw until Ganondorf_Intro refreshes ApplyGanondorfPalette + blacks $7EC6C2.
  LDA.w SprAction, X : BNE .draw_now
  LDA.w SprMiscA, X : BEQ .skip_first_draw
  .draw_now
  JSR Ganondorf_Draw
  .skip_first_draw
  JSL Sprite_CheckActive : BCC .not_active
    JSR Ganondorf_Main
  .not_active
  PLB
  RTL
  .streaming
  LDA.w SprAction, X : BNE .stream_exit
    LDA.b #$40 : STA.w SprTimerA, X ; hold full 64-frame Intro fade-in until VRAM DMA completes
  .stream_exit
  PLB
  RTL
}

; X = sprite slot. Also called by Ganondorf_DoorGate after a dynamic spawn.
Sprite_Ganondorf_Prep:
{
  PHB : PHK : PLB
  ; LW Upper Kalyxo Castle Keep ($012C): suppress respawn once defeated and
  ; keep room shutters unlocked cleanly on re-entry.
  JSR Ganondorf_IsKeepRoom : BCC .prep_alive
    LDA.w $0403 : BIT.b #!Ganondorf_KeepBossFlagLive : BNE .keep_already_defeated
    LDA.l !Ganondorf_KeepBossSramHi : BIT.b #!Ganondorf_KeepBossFlagSram : BEQ .prep_alive
  .keep_already_defeated
    LDA.w $0403 : ORA.b #!Ganondorf_KeepBossFlagLive : STA.w $0403
    LDA.l !Ganondorf_KeepBossSramHi : ORA.b #!Ganondorf_KeepBossFlagSram : STA.l !Ganondorf_KeepBossSramHi
    JSL RoomState_MarkSolved
    LDA.b #$01 : STA.w $0466
    STZ.w SprState, X
    PLB
    RTL
  .prep_alive
  ; Keep $012C (full 512x512): anchor Ganondorf dead-center on the Eye sanctuary
  ; ($0100, $00F0) from Frame 0 so Intro never spawns at an un-clamped SprYH=$04.
  JSR Ganondorf_IsKeepRoom : BCC .prep_pos_ok
    REP #$20
    LDA.b $22 : AND.w #$FE00 : CLC : ADC.w #$0100 : STA.b $00
    LDA.b $20 : AND.w #$FE00 : CLC : ADC.w #$00F0 : STA.b $02
    SEP #$20
    LDA.b $00 : STA.w SprX, X : LDA.b $01 : STA.w SprXH, X
    LDA.b $02 : STA.w SprY, X : LDA.b $03 : STA.w SprYH, X
  .prep_pos_ok
  LDA.b #$FF : STA.w SprHealth, X
  LDA.b #!Ganon_TotalHits : STA.w SprMiscF, X
  LDA.w SprGfxProps, X : ORA.b #$40 : STA.w SprGfxProps, X ; impervious
  LDA.w $0CAA, X : ORA.b #$80 : STA.w $0CAA, X ; bit 7: persist & stay active off-screen across 512x512 Keep $012C
  LDA.b #$10 : STA.w SprHeight, X
  LDA.b #$FF : STA.w SprMiscD, X ; no ball yet
  STZ.w SprAction, X
  STZ.w SprFrame, X
  STZ.w SprMiscA, X ; Float escape target; overwritten by the stun hit counter
  STZ.w SprMiscB, X ; no return stroke during the initial front-facing cast
  STZ.w SprMiscG, X
  ; SprCustom ($1CC0,X): bits 0-1 = movement mode, bit 7 = frozen rear return.
  ; The existing per-sprite array is otherwise unused; no shared RAM is added.
  STZ.w SprCustom, X ; 0 clockwise/pursuit, 1 counterclockwise/glide, 2 weave
  STZ.w SprSubtype, X ; four falling-floor edges, independent of the hit counter
  STZ.w SprTimerD, X
  STZ.w SprTimerB, X
  STZ.w SprMiscE, X
  STZ.w SprMiscC, X ; logical return: 0 front, 1 right, 2 left, 3 back
  LDA.b #$40 : STA.w SprTimerA, X
  ; Final-boss theme $1F only exists in the underworld song bank ($0136 != 0).
  ; Guard like kydreeok.asm so an overworld song bank cannot crash the SPC driver
  ; and hang Module19_02_LoadMusicAndScreen at $008891.
  ; LW Upper Kalyxo Castle Keep ($012C) plays UW $0C (WW Ganondorf);
  ; Sanctum finale ($0000) plays UW $08 (Final Battle).
  LDA.w $0136 : BEQ .keep_song
    JSR Ganondorf_IsKeepRoom : BCC .finale_song
      LDA.b #$0C : BRA .play_song
    .finale_song
      LDA.b #$08
    .play_song
    STA.w $012C
  .keep_song
  STZ.w BossReinject
  ; Sanctum ($0000) direct Beast Ganon entry when GanondorfFight == $03 is
  ; pre-armed: skip redundant Human Ganondorf 8 KiB DMA and jump straight to Beast_Init!
  ; LW Upper Kalyxo Castle Keep ($012C) always runs standalone Human/Phantom Ganondorf.
  LDA.b $A0 : ORA.b $A1 : BNE .human_gfx
  LDA.l GanondorfFight : CMP.b #$03 : BNE .human_gfx
    JSR Beast_Init
    BRA .prep_done
  .human_gfx
  JSL ApplyGanondorfGraphics
  JSL ApplyGanondorfPalette
  ; Start black on screen; Ganondorf_Intro fades the live row up to the
  ; fade-target copy that ApplyGanondorfPalette also wrote.
  PHX
  REP #$20
  LDA.w #$0000
  LDX.b #$1C
  .black
    STA.l $7EC6C2, X
    DEX : DEX : BPL .black
  SEP #$20
  PLX
  .prep_done
  PLB
  RTL
}

; Long entry point for direct Beast Ganon initialization on slot X (Sanctum $0000).
; Entry/Exit: M=8, X=8, X = sprite slot. Sets GanondorfFight = $03 and starts Beast_Init.
Ganondorf_PrepBeastDirect:
{
  PHB : PHK : PLB
  LDA.w $0136 : BEQ .keep_song
    LDA.b #$08 : STA.w $012C ; UW $08 Final Battle
  .keep_song
  STZ.w BossReinject
  LDA.b #$03 : STA.l GanondorfFight
  JSR Beast_Init
  PLB
  RTL
}

; Carry set if current room ($A0/$A1) is LW Upper Kalyxo Castle Keep ($012C).
; Entry/Exit: M=8, X=8, A clobbered.
Ganondorf_IsKeepRoom:
{
  LDA.b $A1 : CMP.b #(!Ganondorf_KeepRoom>>8) : BNE .no
  LDA.b $A0 : CMP.b #(!Ganondorf_KeepRoom&$FF) : BEQ .yes
  .no
  CLC
  RTS
  .yes
  SEC
  RTS
}

; Carry set if current room ($A0/$A1) is a valid Ganondorf arena ($0000 or $012C).
; Entry/Exit: M=8, X=8, A clobbered.
Ganondorf_IsArenaRoom:
{
  LDA.b $A0 : ORA.b $A1 : BEQ .yes
  JMP Ganondorf_IsKeepRoom
  .yes
  SEC
  RTS
}

Ganondorf_Main:
{
  LDA.b #$FF : STA.w SprHealth, X ; damage is counted in SprMiscF, never by HP
  LDA.w SprAction, X : CMP.b #$08 : BCC .ganondorf
    JMP Beast_Main ; actions 8-15 = the beast (ganon_beast.asm)
  .ganondorf
  %SpriteJumpTable(Ganondorf_Intro,
                   Ganondorf_Float,
                   Ganondorf_Cast,
                   Ganondorf_WaitBall,
                   Ganondorf_Stunned,
                   Ganondorf_CastBat,
                   Ganondorf_Dead,
                   Ganondorf_Stomp)

  ; 0: appear (flicker / fade in from black into GanondorfPalette)
  Ganondorf_Intro:
  {
    ; Module07_02 room palette load overwrites $7EC4C2/$7EC6C2 after Sprite_Ganondorf_Prep;
    ; refresh ApplyGanondorfPalette and zero live SP-6 once active post-stream.
    LDA.w SprMiscA, X : BNE .pal_ready
      INC.w SprMiscA, X
      JSL ApplyGanondorfPalette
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
    .pal_ready
    JSR Ganondorf_Bob
    LDA.b $1A : AND.b #$01 : BNE .hold
      JSR Ganondorf_FadeIn
    .hold
    LDA.w SprTimerA, X : BNE .wait
      %GotoAction(1)
      STZ.w SprMiscA, X
      LDA.b #$40 : STA.w SprTimerA, X
    .wait
    RTS
  }

  ; 1: stately figure-8 hover with regal poise hold before casting.
  ;    Enforces One-Demand-at-a-Time (defers cast while bats/shards are active).
  Ganondorf_Float:
  {
    JSR Ganondorf_Bob
    LDA.w SprTimerA, X : BEQ .hover
    CMP.b #$09 : BCS .hover
      ; Brief 8-frame raise-hand poise right before casting (keeps movement lively).
      STZ.w SprXSpeed, X
      STZ.w SprYSpeed, X
      LDA.b #!Ganon_FrameIdle : STA.w SprFrame, X
      BRA .check_contact
    .hover
    JSR Ganondorf_Chase
    .check_contact
    LDA.w SprTimerD, X : BNE .contact_done
      JSL Sprite_CheckDamageToPlayer
    .contact_done
    ; Keep $012C Close-Range Dark Repulse Punishment: if Link crowds inside < $3C px
    ; while Ganondorf is unstunned (outside post-warp grace), counter immediately with
    ; a telegraphed Dark Repulse slam + radial shockwave + cross-arena Feint-Warp!
    LDA.w SprTimerD, X : BNE .check_timer
    JSR Ganondorf_IsKeepRoom : BCC .check_timer
      JSR Ganondorf_GetLaunchGap
      REP #$20
      LDA.b $0C : CMP.w #$003C
      SEP #$20
      BCS .check_timer
        JSR Ganondorf_StartStomp
        RTS
    .check_timer
    LDA.w SprTimerA, X : BNE .wait
      JSR Ganondorf_HasActiveHazards : BCC .ready_cast
        LDA.b #$0C : STA.w SprTimerA, X ; wait for bats/shards to clear
        RTS
      .ready_cast
      JSR Ganondorf_GetLaunchGap
      ; Soft camera-aware cast leash in 512x512 Keep $012C: if Ganondorf roamed across
      ; the chamber outside Link's viewport (|dx| >= $74 or |dy| >= $5C), smoothly
      ; glide back into Link's frame before raising his hand (never cast off-screen!).
      JSR Ganondorf_IsKeepRoom : BCC .chk_min_gap
        REP #$20
        LDA.b $08 : CMP.w #$0074 : BCS .pull_in_frame
        LDA.b $0A : CMP.w #$005C : BCC .chk_min_gap_16
        .pull_in_frame
        SEP #$20
        LDA.b #$12 : STA.b $0E
        JSR Ganondorf_ApplyFloatVelocity
        JSR Ganondorf_MoveClamped
        RTS
      .chk_min_gap
      REP #$20
      .chk_min_gap_16
      LDA.b $0C : CMP.w #$0028
      SEP #$20
      BCC .wait ; keep receding calmly if Link is right underneath
      %GotoAction(2)
      STZ.w SprMiscA, X
      STZ.w SprMiscB, X
      STZ.w SprXSpeed, X
      STZ.w SprYSpeed, X
      LDA.b #!Ganon_FrameReady : STA.w SprFrame, X
      LDA.b #$38 : STA.w SprTimerA, X ; 3-beat 56f cast telegraph + 10f lock-in hold
    .wait
    RTS
  }

  ; 2: 3-beat cast telegraph (56f): lift (18f) -> charge orb (23f) -> 10f lock-in
  ;    windup hold -> release at timer $04.
  Ganondorf_Cast:
  {
    JSR Ganondorf_Bob
    LDA.w SprTimerA, X : CMP.b #$05 : BCC .release
    CMP.b #$10 : BCC .windup      ; $0F..$05: 10f lock-in hold before launch
    CMP.b #$27 : BCC .charge      ; $26..$10: 23f overhead orb charge
    CMP.b #$2D : BCC .gather
    CMP.b #$32 : BCC .raised
    CMP.b #$35 : BCC .half
      LDA.b #!Ganon_FrameReady : BRA .set_pose
    .half
      LDA.b #!Ganon_FrameHalf : BRA .set_pose
    .raised
      LDA.b #!Ganon_FrameRaised : BRA .set_pose
    .gather
      LDA.b #!Ganon_FrameGather : BRA .set_pose
    .windup
      LDA.b #!Ganon_FrameWindup : BRA .set_pose
    .charge
      ; Charge-surge audio telegraph on entering the charge peak.
      LDA.w SprTimerA, X : CMP.b #$25 : BNE .charge_frame
      LDA.w SprMiscF, X : CMP.b #$07 : BCS .charge_frame
        LDA.b #$25 : JSL SpriteSFX_QueueSFX3WithPan
      .charge_frame
      LDA.b $1A : LSR #3 : AND.b #$01
      CLC : ADC.b #!Ganon_FrameChargeA
    .set_pose
      STA.w SprFrame, X
      RTS
    .release
    ; Commit the cast instead of aborting into a Float cancel-loop.
    ; If Link rushed close (<$34 px in Keep $012C any phase, or <$1C px in Sanctum P2/P3),
    ; punish immediately with a Dark Repulse stomp counter!
    JSR Ganondorf_GetLaunchGap
    JSR Ganondorf_IsKeepRoom : BCC .sanctum_rush
      REP #$20
      LDA.b $0C : CMP.w #$0034
      SEP #$20
      BCS .commit_ball
        JSR Ganondorf_StartStomp
        RTS
    .sanctum_rush
    REP #$20
    LDA.b $0C : CMP.w #$001C
    SEP #$20
    BCS .commit_ball
    LDA.w SprMiscF, X : CMP.b #$07 : BCS .commit_ball
      JSR Ganondorf_StartStomp
      RTS
    .commit_ball
    JSR Ganondorf_SpawnBall
    .ball_spawned
    BCC .cancel
    LDA.b #!Ganon_FrameRelease : STA.w SprFrame, X
    ; Enter rally immediately so a close reflection can already stun him.
    %GotoAction(3)
    LDA.b #$10 : STA.w SprTimerC, X
    RTS
    .cancel
    %GotoAction(1)
    LDA.b #$14 : STA.w SprTimerA, X
    STZ.w SprMiscA, X
    STZ.w SprMiscB, X
    STZ.w SprFrame, X
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    RTS
  }

  ; 3: rally in progress; the ball moves us to Stunned when it lands
  Ganondorf_WaitBall:
  {
    JSR Ganondorf_Bob
    JSR Ganondorf_VolleyMove
    LDA.w SprTimerD, X : BNE .contact_done
    JSL Sprite_CheckDamageToPlayer
    .contact_done
    ; The first cast stays front-facing; later returns face the outgoing ball.
    LDA.w SprMiscB, X : BEQ .first_cast
      JSR Ganondorf_SetVolleyPose
      BRA .check_ball
    .first_cast
    LDA.w SprTimerC, X : BEQ .pose
    CMP.b #$0D : BCS .first_release
    CMP.b #$07 : BCS .first_follow
      LDA.b #!Ganon_FrameRecover : BRA .pose
    .first_follow
      LDA.b #!Ganon_FrameFollow : BRA .pose
    .first_release
      LDA.b #!Ganon_FrameRelease
    .pose
    STA.w SprFrame, X
    .check_ball
    LDY.w SprMiscD, X : BMI .ball_gone
    LDA.w SprState, Y : BEQ .ball_gone
    LDA.w SprType, Y : CMP.b #Sprite_GanonBall : BNE .ball_gone
    LDA.w SprAction, Y : BNE .ball_gone ; fragments and dissipation end the rally
      RTS
    .ball_gone
    LDA.b #$FF : STA.w SprMiscD, X
    JSR Ganondorf_StartStomp
    RTS
  }

  ; 4: grounded and vulnerable to the sword
  Ganondorf_Stunned:
  {
    LDA.b #$02 : STA.w SprFrame, X
    STZ.w SprHeight, X
    JSL Sprite_CheckDamageFromPlayer : BCC .no_hit
      DEC.w SprMiscF, X : BEQ .die
      ; Unmistakable escalation tell when crossing into Phase 2 (6) or Phase 3 (3).
      LDA.w SprMiscF, X : CMP.b #$06 : BEQ .phase_shift
      CMP.b #$03 : BNE .check_stun_hits
      .phase_shift
        LDA.b #$25 : JSL SpriteSFX_QueueSFX3WithPan
        LDA.b #$0C : JSL SpriteSFX_QueueSFX2WithPan
      .check_stun_hits
      DEC.w SprMiscA, X : BEQ .cast_bat
    .no_hit
    LDA.w SprTimerA, X : BNE .exit
    .cast_bat
    JSR Ganondorf_StartBatCast
    .exit
    RTS

    .die
    %GotoAction(6)
    LDA.b #$C0 : STA.w SprTimerA, X
    LDA.b #$35 : STA.w $012E ; room rumble, same as the arrival
    LDA.w SprGfxProps, X : ORA.b #$40 : STA.w SprGfxProps, X
    JSL Sprite_KillFriends
    RTS
  }

  ; 5: remain human, telegraph a cast, then release independent bat(s).
  ; Phase 1: 1 aimed bat at $18. Phase 2: +1 flanking bat at $14.
  ; Phase 3: 3-bat V-swarm ($18 center, $15 left flank, $12 right flank).
  ; Relocation happens only after the cast has finished, outside a live rally.
  Ganondorf_CastBat:
  {
    JSR Ganondorf_Bob
    ; Brief phase-shift rumble at start of recovery when entering Phase 2 (6) or Phase 3 (3).
    LDA.w SprMiscF, X : CMP.b #$06 : BEQ .shift_quake
    CMP.b #$03 : BNE .no_shift_quake
    .shift_quake
      LDA.w SprTimerA, X : CMP.b #$24 : BCC .stop_shift_quake
        JSR Ganondorf_Quake
        BRA .no_shift_quake
      .stop_shift_quake
      CMP.b #$23 : BNE .no_shift_quake
        JSR Ganondorf_StopQuake
    .no_shift_quake
    LDA.w SprTimerA, X : BEQ .recover
    CMP.b #$25 : BCS .ready
    CMP.b #$19 : BCS .windup
    CMP.b #$18 : BNE .check_extra_bats
      JSR Ganondorf_SpawnBat
    .bat_spawned
      BRA .released
    .check_extra_bats
    ; Phase 2 (hits 4..6): second angled bat at timer $14.
    LDA.w SprMiscF, X : CMP.b #$07 : BCS .released
    CMP.b #$04 : BCC .phase3_bats
      LDA.w SprTimerA, X : CMP.b #$14 : BNE .released
        LDA.b #$01 : JSR Ganondorf_SpawnAngledBat
        BRA .released
    .phase3_bats
    ; Phase 3 (hits 1..3): twin angled flank bats at timers $15 and $12!
    LDA.w SprTimerA, X : CMP.b #$15 : BNE .check_p3_right
      LDA.b #$00 : JSR Ganondorf_SpawnAngledBat
      BRA .released
    .check_p3_right
    CMP.b #$12 : BNE .released
      LDA.b #$01 : JSR Ganondorf_SpawnAngledBat
    .released
    LDA.w SprTimerA, X : CMP.b #$11 : BCS .release
    CMP.b #$09 : BCS .follow
      LDA.b #!Ganon_FrameRecover : BRA .pose
    .ready
      LDA.b #!Ganon_FrameReady : BRA .pose
    .windup
      LDA.b #!Ganon_FrameWindup : BRA .pose
    .release
      LDA.b #!Ganon_FrameRelease : BRA .pose
    .follow
      LDA.b #!Ganon_FrameFollow
    .pose
    STA.w SprFrame, X
    RTS
    .recover
      JSR Ganondorf_StopQuake
      ; Phase 2/3 Teleport Feint: leave an afterimage decoy before relocating!
      LDA.w SprMiscF, X : CMP.b #$07 : BCS .reloc_now
        LDA.b #$05 : JSR GanonMagic_Spawn
        LDA.b #$29 : JSL SpriteSFX_QueueSFX3WithPan
      .reloc_now
      JSR Ganondorf_Relocate
      JSR Ganondorf_TrySpawnKeese
      LDA.b #$10 : STA.w SprHeight, X
      ; Return to Float with a clean breather instead of chaining into Stomp.
      LDA.w SprCustom, X : AND.b #$03 : INC A : CMP.b #$03 : BCC .bat_mode_ok
        LDA.b #$00
      .bat_mode_ok
      STA.w SprCustom, X
      %GotoAction(1)
      LDA.b #$58
      LDY.w SprMiscF, X : CPY.b #$07 : BCS .bat_cd_ok
        LDA.b #$4C
        CPY.b #$04 : BCS .bat_cd_ok
          LDA.b #$40
      .bat_cd_ok
      STA.w SprTimerA, X
    RTS
  }

  ; 6: death scene, $C0 frames. Frozen in the hurt pose the whole time.
  ;   $C0-$A9 flash white, room rumbles
  ;   $A8-$30 fade to a black silhouette (one step every other frame)
  ;   $2F-$01 rumble stops, silhouette flickers out (Ganondorf_Draw)
  ;   $00     door opens
  Ganondorf_Dead:
  {
    LDA.b #$02 : STA.w SprFrame, X
    LDA.w SprTimerA, X : BNE .run
      ; Room $012C (LW Upper Kalyxo Castle Keep): standalone Human/Phantom
      ; Ganondorf volley duel finishes with boss explosion SFX, vanilla dying
      ; puff burst (SprState=$06), room boss-defeated persistence ($0403|$80 &
      ; $7EF259|$08 + RoomState solved bit), OBJ Pal 6 restore, and shutter
      ; unlock — without spawning Beast Ganon or mutating Sanctum's
      ; GanondorfFight ($7E1EA6) or checkpoint.
      JSR Ganondorf_IsKeepRoom : BCC .sanctum_handoff
        JSR Ganondorf_StopQuake
        JSR Ganondorf_ClearFallingPits
        JSL Sprite_KillFriends
        JSR Ganondorf_RestoreObjPal6
        LDA.b #$0C : STA.w $012E ; boss defeat explosion SFX (SFX2.$0C Explosion)
        LDA.b #$1B : STA.w $012F ; victory / shutter-unlock chime
        LDA.w $0136 : BEQ .keep_song_dead
          LDA.b #$10 : STA.w $012C ; restore Kalyxo Castle BGM ($10)
        .keep_song_dead
        LDA.w $0403 : ORA.b #!Ganondorf_KeepBossFlagLive : STA.w $0403
        LDA.l !Ganondorf_KeepBossSramHi : ORA.b #!Ganondorf_KeepBossFlagSram : STA.l !Ganondorf_KeepBossSramHi
        JSL RoomState_MarkSolved
        REP #$20
        STZ.w $0468 : STZ.w $068E : STZ.w $0690
        SEP #$20
        LDA.b #$05 : STA.b $11   ; animate room shutters open
        LDA.b #$01 : STA.w $0466
        LDA.b #$06 : STA.w SprState, X ; vanilla Sprite_Dying puff burst
        LDA.b #$20 : STA.w SprTimerA, X
        RTS
      .sanctum_handoff
      ; Hand-off: the beast takes over. No free slot: stay here, retry next frame.
      JSR Beast_Spawn : BCS .beast
        RTS
      .beast
      JSR Ganondorf_StopQuake
      LDA.b #$03 : STA.l GanondorfFight ; beast alive: door stays shut
      STZ.w SprState, X
      RTS
    .run
    CMP.b #$30 : BCC .quiet
    JSR Ganondorf_Quake
    LDA.w SprTimerA, X : CMP.b #$A9 : BCC .to_black
      LDA.b #$00 : JSR Ganondorf_DeathPal
      RTS
    .to_black
    LDA.b $1A : AND.b #$01 : BNE .exit
      LDA.b #$01 : JSR Ganondorf_DeathPal
    .exit
    RTS
    .quiet
    JSR Ganondorf_StopQuake
    RTS
  }
}

Ganondorf_StartBatCast:
{
  %GotoAction(5)
  LDA.b #$30 : STA.w SprTimerA, X
  LDA.w SprGfxProps, X : ORA.b #$40 : STA.w SprGfxProps, X
  STZ.w SprMiscB, X
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  LDA.b #!Ganon_FrameReady : STA.w SprFrame, X
  LDA.b #$10 : STA.w SprHeight, X
  RTS
}

; Hover height $0C-$14, one pixel every 4 frames.
Ganondorf_Bob:
{
  LDA.b $1A : AND.b #$03 : BNE .exit
  LDA.w SprMiscE, X : BNE .down
    INC.w SprHeight, X
    LDA.w SprHeight, X : CMP.b #$14 : BCC .exit
      INC.w SprMiscE, X
      RTS
  .down
    DEC.w SprHeight, X
    LDA.w SprHeight, X : CMP.b #$0D : BCS .exit
      STZ.w SprMiscE, X
  .exit
  RTS
}

; Carry set if any active bat (SprAction=3) or dark shard (SprAction=1) exists.
; Enforces Gyorg Pair's "One Demand at a Time" rule before starting a new cast.
Ganondorf_HasActiveHazards:
{
  LDY.b #$0F
  .scan
    LDA.w SprState, Y : BEQ .next
    LDA.w SprType, Y : CMP.b #Sprite_GanonBall : BNE .next
    LDA.w SprAction, Y : CMP.b #$01 : BEQ .busy
    CMP.b #$03 : BEQ .busy
    .next
    DEY : BPL .scan
  CLC
  RTS
  .busy
  SEC
  RTS
}

; Autonomous 8-waypoint arena patrol table (spans central/upper Eye carpet &
; walkways, clear of Keep $012C's 4 corner pit pockets). SprMiscA bits 0-2 hold
; the active waypoint (0..7) and bit 7 flips CW/CCW direction.
Ganondorf_Chase:
{
  ; If Link steps inside $38 px standoff, smoothly glide away from Link.
  ; If blocked by an arena edge, fall through to steer along the patrol table.
  JSR Ganondorf_GetLaunchGap
  REP #$20
  LDA.b $0C : CMP.w #$0038
  SEP #$20
  BCS .steer
    LDA.b #$0C : STA.b $0E
    JSR Ganondorf_ApplyFloatVelocity
    LDA.w SprXSpeed, X : EOR.b #$FF : INC A : STA.w SprXSpeed, X
    LDA.w SprYSpeed, X : EOR.b #$FF : INC A : STA.w SprYSpeed, X
    JSR Ganondorf_MoveClamped : BCS .edge_blocked
      BRL .pose
    .edge_blocked
    ; Blocked at edge while receding: advance patrol waypoint once per 16f and sweep around.
    LDA.b $1A : AND.b #$0F : BNE .steer
      LDA.w SprMiscA, X : AND.b #$80 : STA.b $00
      LDA.w SprMiscA, X : INC A : AND.b #$07 : ORA.b $00 : STA.w SprMiscA, X
  .steer
  LDA.w SprMiscA, X : AND.b #$07 : TAY
  JSR Ganondorf_IsKeepRoom : BCS .keep_wp
    ; Sanctum $0000 (single-quadrant): 8-bit local offsets
    LDA.w .wp_x, Y : SEC : SBC.w SprX, X : STA.b $04
    LDA.b #$00 : BCS .dx_ok : DEC A : .dx_ok : STA.b $05
    LDA.w .wp_y, Y : SEC : SBC.w SprY, X : STA.b $06
    LDA.b #$00 : BCS .dy_ok : DEC A : .dy_ok : STA.b $07
    BRA .check_arrive
  .keep_wp
  ; Keep $012C (full 512x512): 16-bit waypoints around central Eye sanctuary ($0100,$00EC)
  TYA : ASL A : TAY
  LDA.w SprX, X : STA.b $00 : LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02 : LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $22 : AND.w #$FE00 : CLC : ADC.w .keep_wp_x, Y
  SEC : SBC.b $00 : STA.b $04
  LDA.b $20 : AND.w #$FE00 : CLC : ADC.w .keep_wp_y, Y
  SEC : SBC.b $02 : STA.b $06
  SEP #$20
  .check_arrive
  ; Arrived within 10 px of waypoint? Advance to next CW/CCW table waypoint.
  LDA.b $05 : BEQ .chk_dx_pos : CMP.b #$FF : BNE .apply_vel
  .chk_dx_pos
  LDA.b $04 : BPL .abs_dx : EOR.b #$FF : INC A : .abs_dx
  CMP.b #$0A : BCS .apply_vel
  LDA.b $07 : BEQ .chk_dy_pos : CMP.b #$FF : BNE .apply_vel
  .chk_dy_pos
  LDA.b $06 : BPL .abs_dy : EOR.b #$FF : INC A : .abs_dy
  CMP.b #$0A : BCS .apply_vel
    LDA.w SprMiscA, X : BMI .ccw
      INC A : AND.b #$07 : STA.w SprMiscA, X
      BRA .apply_vel
    .ccw
      DEC A : AND.b #$07 : ORA.b #$80 : STA.w SprMiscA, X
  .apply_vel
  LDA.b #$0C
  LDY.w SprMiscF, X : CPY.b #$07 : BCS .spd_ok
    LDA.b #$0F
    CPY.b #$04 : BCS .spd_ok
      LDA.b #$12
  .spd_ok
  STA.b $0E
  JSR Ganondorf_ApplyFloatVelocity
  JSR Ganondorf_MoveClamped
  .pose
  JSR Ganondorf_CompareLinkY : BCC .back
    STZ.w SprFrame, X
    RTS
  .back
    LDA.b $1A : LSR #3 : AND.b #$01
    CLC : ADC.b #!Ganon_FrameBackA : STA.w SprFrame, X
    RTS

  ; Sanctum $0000 1-quadrant waypoints
  .wp_x : db $74, $94, $98, $88, $74, $60, $50, $54
  .wp_y : db $68, $74, $84, $98, $9C, $98, $84, $74
  ; Keep $012C 512x512 full-octagon sweeping patrol ring (all 4 crimson carpet arms & quadrants)
  .keep_wp_x : dw $0100, $015C, $0178, $0158, $0100, $00A4, $0088, $00A8
  .keep_wp_y : dw $0088, $00A4, $0100, $0150, $0158, $0150, $0100, $00A4
}

; Launch position matches SpawnBall exactly, including the hovering height.
; Returns signed 16-bit deltas in $04/$06 and approximate gap in $0C.
; Internal ABI: A/X/Y enter 8-bit; only A widens temporarily, X is preserved.
Ganondorf_GetLaunchGap:
{
  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : SEC : SBC.w SprHeight, X : STA.b $02
  LDA.w SprYH, X : SBC.b #$00 : STA.b $03
  REP #$20
  LDA.b $02 : SEC : SBC.w #$0020 : STA.b $02
  SEP #$20
  JSR Ganondorf_ScoreLaunchPoint
  RTS
}

; $00/$02 = launch point. max(abs(dx),abs(dy)) + floor(min/2) avoids
; multiplication and leaves enough reachable space at the arena center.
Ganondorf_ScoreLaunchPoint:
{
  REP #$20
  LDA.b $22 : SEC : SBC.b $00 : STA.b $04 : BPL .x_positive
    EOR.w #$FFFF : INC A
  .x_positive
  STA.b $08
  LDA.b $20 : SEC : SBC.b $02 : STA.b $06 : BPL .y_positive
    EOR.w #$FFFF : INC A
  .y_positive
  STA.b $0A
  CMP.b $08 : BCS .y_larger
    LSR A : CLC : ADC.b $08
    BRA .store
  .y_larger
  LDA.b $08 : LSR A : CLC : ADC.b $0A
  .store
  STA.b $0C
  SEP #$20
  RTS
}

; Remaining hits select the same three stages as projectile launch speed.
; $08/$0A are 16-bit minimum/maximum, leaving launch deltas $04/$06 intact.
Ganondorf_GetSpacingBand:
{
  LDY.b #$00
  LDA.w SprMiscF, X : CMP.b #$07 : BCS .stage_ready
    INY
    CMP.b #$04 : BCS .stage_ready
      INY
  .stage_ready
  LDA.w .minimum, Y : STA.b $08
  STZ.b $09
  LDA.w .maximum, Y : STA.b $0A
  STZ.b $0B
  RTS

  .minimum : db $50, $58, $58
  .maximum : db $88, $90, $90
}

; Carry set only when the current launch gap is in the inclusive stage band.
Ganondorf_CheckCastSpacing:
{
  JSR Ganondorf_GetLaunchGap
  JSR Ganondorf_GetSpacingBand
  REP #$20
  LDA.b $0C : CMP.b $08 : BCC .invalid
  CMP.b $0A : BEQ .valid
  BCS .invalid
  .valid
  SEP #$20
  SEC
  RTS
  .invalid
  SEP #$20
  CLC
  RTS
}

; $04/$06 = signed 16-bit target deltas, $0E = axis speed. This avoids the
; vanilla projection helper's signed low-byte limits at the opposite edges.
Ganondorf_ApplyFloatVelocity:
{
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  LDA.b $04 : ORA.b $05 : BEQ .y_axis
    LDA.b $05 : BMI .left
      LDA.b $0E : STA.w SprXSpeed, X
      BRA .y_axis
    .left
    LDA.b $0E : EOR.b #$FF : INC A : STA.w SprXSpeed, X
  .y_axis
  LDA.b $06 : ORA.b $07 : BEQ .done
    LDA.b $07 : BMI .up
      LDA.b $0E : STA.w SprYSpeed, X
      RTS
    .up
    LDA.b $0E : EOR.b #$FF : INC A : STA.w SprYSpeed, X
  .done
  RTS
}

; Carry clear when Link is above the boss's ground position, set otherwise.
; Compare full coordinates without changing the 8-bit sprite index.
Ganondorf_CompareLinkY:
{
  LDA.w SprY, X : STA.b $00
  LDA.w SprYH, X : STA.b $01
  REP #$20
  LDA.b $20 : CMP.b $00
  SEP #$20
  RTS
}

Ganondorf_FreezeReturnPose:
{
  LDA.w SprCustom, X : AND.b #$03 : STA.w SprCustom, X
  JSR Ganondorf_CompareLinkY : BCS .done
    LDA.w SprCustom, X : ORA.b #$80 : STA.w SprCustom, X
  .done
  RTS
}

Ganondorf_TurnClockwise:
{
  LDA.w SprXSpeed, X : PHA
  LDA.w SprYSpeed, X : EOR.b #$FF : INC A : STA.w SprXSpeed, X
  PLA : STA.w SprYSpeed, X
  RTS
}

Ganondorf_TurnCounterclockwise:
{
  LDA.w SprXSpeed, X : PHA
  LDA.w SprYSpeed, X : STA.w SprXSpeed, X
  PLA : EOR.b #$FF : INC A : STA.w SprYSpeed, X
  RTS
}

; Change horizontal direction every 64 frames; keep the slow vertical pursuit.
Ganondorf_Weave:
{
  LDA.b $1A : AND.b #$40 : BNE .left
    LDA.b #!Ganon_GlideSpeed
    BRA .set
  .left
    LDA.b #!Ganon_GlideSpeed : EOR.b #$FF : INC A
  .set
  STA.w SprXSpeed, X
  RTS
}

; Keep every movement mode inside the existing north-arena anchors. Construct
; full positions so a low-byte underflow cannot wrap to the opposite edge.
; Carry set when clamping blocked the movement; Float can choose an escape.
Ganondorf_MoveClamped:
{
  JSR GanonMagic_TryAfterimage
  JSL Sprite_Move
  ; Room $012C octagonal arena insets X=$48..$A8 (span $60) & Y=$68..$B8 (span $50)
  ; so overhead rally-ball spawns stay clear of NW/NE diagonal wall chamfers.
  JSR Ganondorf_IsKeepRoom
  PHP
  REP #$20
  STZ.b $08
  SEP #$20
  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  PLP : PHP
  REP #$20
  BCS .keep_x_bounds
    LDA.b $22 : AND.w #$FF00 : ORA.w #$0038 : STA.b $02
    LDA.w #$0070 : STA.b $04
    BRA .chk_x
  .keep_x_bounds
    ; Full 512x512 Keep $012C wide octagonal arena: [X0+$0070 .. X0+$0190] (span $0120)
    LDA.b $22 : AND.w #$FE00 : CLC : ADC.w #$0070 : STA.b $02
    LDA.w #$0120 : STA.b $04
  .chk_x
  LDA.b $00 : CMP.b $02 : BCS .x_max
    LDA.b $02 : STA.b $00
    LDA.w #$0001 : STA.b $08
  .x_max
  LDA.b $02 : CLC : ADC.b $04 : CMP.b $00 : BCS .x_store
    STA.b $00
    LDA.w #$0001 : STA.b $08
  .x_store
  SEP #$20
  LDA.b $00 : STA.w SprX, X
  LDA.b $01 : STA.w SprXH, X
  LDA.w SprY, X : STA.b $00
  LDA.w SprYH, X : STA.b $01
  PLP
  REP #$20
  BCS .keep_y_bounds
    LDA.b $20 : AND.w #$FF00 : ORA.w #$0058 : STA.b $02
    LDA.w #$0060 : STA.b $04
    BRA .chk_y
  .keep_y_bounds
    ; Full 512x512 Keep $012C wide octagonal arena: [Y0+$0078 .. Y0+$0168] (span $00F0)
    LDA.b $20 : AND.w #$FE00 : CLC : ADC.w #$0078 : STA.b $02
    LDA.w #$00F0 : STA.b $04
  .chk_y
  LDA.b $00 : CMP.b $02 : BCS .y_max
    LDA.b $02 : STA.b $00
    LDA.w #$0001 : STA.b $08
  .y_max
  LDA.b $02 : CLC : ADC.b $04 : CMP.b $00 : BCS .y_store
    STA.b $00
    LDA.w #$0001 : STA.b $08
  .y_store
  SEP #$20
  LDA.b $00 : STA.w SprY, X
  LDA.b $01 : STA.w SprYH, X
  LDA.b $08 : BEQ .unblocked
    SEC
    RTS
  .unblocked
  CLC
  RTS
}

Ganondorf_SpawnBall:
{
  LDA.b #Sprite_GanonBall : JSL Sprite_SpawnDynamically : BPL .spawned
    BRL .no_slot
  .spawned
    ; Body center is x+8. A 16px ball at x has the same center.
    LDA.w SprX, X : STA.w SprX, Y
    LDA.w SprXH, X : STA.w SprXH, Y
    ; Match the held OAM ball at (0,-32), including 16-bit borrow.
    LDA.w SprY, X : SEC : SBC.w SprHeight, X : STA.b $00
    LDA.w SprYH, X : SBC.b #$00 : STA.b $01
    LDA.b $00 : SEC : SBC.b #$20 : STA.w SprY, Y
    LDA.b $01 : SBC.b #$00 : STA.w SprYH, Y
    LDA.w SprFloor, X : STA.w SprFloor, Y
    LDA.b #$00
    STA.w SprHeight, Y
    STA.w SprAction, Y
    STA.w SprMiscA, Y   ; rally count (Link's returns)
    STA.w SprMiscB, Y   ; 0 = heading to Link, 1 = heading to Ganondorf
    ; Open slowly; restore the original launch speed for the last three hits.
    LDA.b #!Ganon_BallSpeed : STA.w SprMiscE, Y
    LDA.w SprMiscF, X : CMP.b #$07 : BCS .speed_ready
      LDA.b #!Ganon_BallSpeedMid : STA.w SprMiscE, Y
      LDA.w SprMiscF, X : CMP.b #$04 : BCS .speed_ready
        LDA.b #!Ganon_BallSpeedEnd : STA.w SprMiscE, Y
    .speed_ready
    TXA : STA.w SprMiscD, Y ; parent slot
    ; Phase-escalated rally returns: P1 = 1-2, P2 = 2-3, P3 = 2-4.
    JSL GetRandomInt : AND.b #$03 : BNE .returns_base
      INC A
    .returns_base
    PHA
    LDA.w SprMiscF, X : CMP.b #$07 : BCS .returns_p1
      CMP.b #$04 : BCS .returns_p2
        ; Phase 3: add +1 (2..4 returns)
        PLA : INC A : PHA
        BRA .returns_done
      .returns_p1
      ; Phase 1: cap at 2 returns (1..2) to teach the volley rhythm cleanly
      PLA : CMP.b #$03 : BCC .returns_push
        LDA.b #$02
      BRA .returns_push
      .returns_p2
      ; Phase 2: floor at 2 returns (2..3)
      PLA : CMP.b #$02 : BCS .returns_push
        LDA.b #$02
      .returns_push
      PHA
    .returns_done
    PLA
    STA.w SprMiscC, Y   ; Ganondorf's returns left
    TYA : STA.w SprMiscD, X
    PHX
    TYX
    JSR GanonBall_AimAtLink
    PLX
    LDA.b #$29 : JSL SpriteSFX_QueueSFX3WithPan
    SEC
    RTS
  .no_slot
  LDA.b #$FF : STA.w SprMiscD, X
  CLC
  RTS
}

Ganondorf_Draw:
{
  LDA.w SprAction, X : CMP.b #$08 : BCC .ganondorf
    JMP Beast_Draw
  .ganondorf
  ; Death scene: flicker only in the last $30 frames.
  LDA.w SprAction, X : CMP.b #$06 : BNE .draw
  LDA.w SprTimerA, X : CMP.b #$30 : BCS .draw
    LDA.b $1A : AND.b #$02 : BEQ .skip
  .draw
  JSR Ganon_DrawFrame
  JSL Sprite_DrawShadow
  .skip
  RTS
}

; Vary the glide while the ball is active. Never teleport during a live volley.
; Returns get an uninterrupted stroke; stale vanish timers are cleared.
; Phase-scaled glide speed: P1 = $08, P2 = $0C, P3 = $10.
Ganondorf_VolleyMove:
{
  STZ.w SprTimerD, X
  LDA.w SprTimerC, X : BNE .done
  LDA.b #!Ganon_GlideSpeed
  LDY.w SprMiscF, X : CPY.b #$07 : BCS .speed_ok
    LDA.b #!Ganon_GlideSpeedP2
    CPY.b #$04 : BCS .speed_ok
      LDA.b #!Ganon_GlideSpeedP3
  .speed_ok
  PHA
  ; Within $44 px standoff: glide laterally (Weave) instead of parking or crowding Link.
  JSR Ganondorf_GetLaunchGap
  REP #$20
  LDA.b $0C : CMP.w #$0044
  SEP #$20
  PLA
  BCS .full_orbit
    STZ.w SprYSpeed, X
    JSR Ganondorf_Weave
    BRA .move
  .full_orbit
  JSL Sprite_ApplySpeedTowardsPlayer
  LDA.w SprCustom, X : AND.b #$03 : BEQ .clockwise
    CMP.b #$01 : BEQ .counterclockwise
      JSR Ganondorf_Weave
      BRA .move
  .clockwise
  JSR Ganondorf_TurnClockwise
  BRA .move
  .counterclockwise
  JSR Ganondorf_TurnCounterclockwise
  .move
  JSR Ganondorf_MoveClamped
  .done
  RTS
}

; Pick a fair cross-arena anchor: never telefrag Link and avoid reusing the
; current anchor so Teleport Feints always visibly relocate. Grants brief
; contact grace via SprTimerD. Preserves X.
Ganondorf_Relocate:
{
  JSR Ganondorf_IsKeepRoom : BCS .keep_relocate
  ; Sanctum $0000 (1-quadrant): SprMiscA,X = best anchor index, $0E/$0F = best score.
  JSL GetRandomInt : AND.b #$03 : STA.w SprMiscA, X
  REP #$20
  STZ.b $0E
  SEP #$20
  LDY.b #$03
  .next
    LDA.w .x, Y : SEC : SBC.w SprX, X : BPL .dx_pos
      EOR.b #$FF : INC A
    .dx_pos
    CMP.b #$11 : BCS .score
    LDA.w .y, Y : SEC : SBC.w SprY, X : BPL .dy_pos
      EOR.b #$FF : INC A
    .dy_pos
    CMP.b #$11 : BCC .skip
    .score
    LDA.w .x, Y : STA.b $00
    LDA.b $23 : STA.b $01
    LDA.w .y, Y : STA.b $02
    LDA.b $21 : STA.b $03
    JSR Ganondorf_ScoreLaunchPoint
    REP #$20
    LDA.b $0C : CMP.b $0E : BCC .not_better
      STA.b $0E
      SEP #$20
      TYA : STA.w SprMiscA, X
    .not_better
    SEP #$20
    .skip
    DEY : BPL .next
  LDY.w SprMiscA, X
  LDA.w .x, Y : STA.w SprX, X
  LDA.b $23 : STA.w SprXH, X
  LDA.w .y, Y : STA.w SprY, X
  LDA.b $21 : STA.w SprYH, X
  BRA .reloc_finish

  .keep_relocate
  ; Keep $012C (512x512): pick central vantage perch farthest from Link using 16-bit X0/Y0.
  JSL GetRandomInt : AND.b #$03 : STA.w SprMiscA, X
  REP #$20
  STZ.b $0E
  SEP #$20
  LDY.b #$03
  .knext
    PHY
    TYA : ASL A : TAY
    REP #$20
    LDA.b $22 : AND.w #$FE00 : CLC : ADC.w .kx, Y : STA.b $00
    LDA.b $20 : AND.w #$FE00 : CLC : ADC.w .ky, Y : STA.b $02
    SEP #$20
    PLY
    JSR Ganondorf_ScoreLaunchPoint
    REP #$20
    LDA.b $0C : CMP.b $0E : BCC .knot_better
      STA.b $0E
      SEP #$20
      TYA : STA.w SprMiscA, X
    .knot_better
    SEP #$20
    DEY : BPL .knext
  LDA.w SprMiscA, X : ASL A : TAY
  REP #$20
  LDA.b $22 : AND.w #$FE00 : CLC : ADC.w .kx, Y : STA.b $00
  LDA.b $20 : AND.w #$FE00 : CLC : ADC.w .ky, Y : STA.b $02
  SEP #$20
  LDA.b $00 : STA.w SprX, X : LDA.b $01 : STA.w SprXH, X
  LDA.b $02 : STA.w SprY, X : LDA.b $03 : STA.w SprYH, X

  .reloc_finish
  STZ.w $0D70, X ; X subpixel
  STZ.w $0D60, X ; Y subpixel
  LDA.b #$18 : STA.w SprTimerD, X ; brief post-teleport contact grace
  ; Seed next autonomous patrol waypoint & CW/CCW direction after relocation.
  JSL GetRandomInt : AND.b #$87 : STA.w SprMiscA, X
  RTS

  ; Sanctum $0000 1-quadrant perches
  .x : db $70, $58, $90, $70
  .y : db $74, $84, $84, $94
  ; Keep $012C 512x512 cross-octagon Feint-Warp perches (N/W/E/S carpet arms)
  .kx : dw $0100, $0088, $0178, $0100
  .ky : dw $008C, $0100, $0100, $0150
}

Ganondorf_StartStomp:
{
  %GotoAction(7)
  STZ.w SprMiscG, X
  STZ.w SprMiscB, X
  STZ.w SprTimerD, X
  LDA.b #$25 : JSL SpriteSFX_QueueSFX3WithPan ; unmistakable Dark Repulse rise surge!
  LDA.b #$1E ; crisp 18-20f rise + apex telegraph
  LDY.w SprMiscF, X : CPY.b #$07 : BCS .timer_ok
    LDA.b #$24 ; P2/P3: higher $30 leap + apex lock-in hold
  .timer_ok
  STA.w SprTimerA, X
  LDA.b #!Ganon_FrameCast : STA.w SprFrame, X
  LDA.w SprGfxProps, X : ORA.b #$40 : STA.w SprGfxProps, X
  RTS
}

; Rise, lock-in hold at apex (12f), slam, then recover.
; Phase 2/3 rise higher ($30), unleash a 4-way/8-way shockwave burst on impact,
; and execute a telegraphed Teleport Feint (afterimage decoy + relocate) on rise.
Ganondorf_Stomp:
{
  LDA.w SprMiscG, X : CMP.b #$02 : BNE .not_recover
    JMP .recover
  .not_recover
  CMP.b #$01 : BEQ .descend
    LDA.b #$28
    LDY.w SprMiscF, X : CPY.b #$07 : BCS .peak_ok
      LDA.b #$30 ; higher dramatic leap in Phase 2/3
    .peak_ok
    CMP.w SprHeight, X : BCC .at_top : BEQ .at_top
      LDA.b #!Ganon_FrameCast : STA.w SprFrame, X
      INC.w SprHeight, X
      BRA .check_ascend_timer
    .at_top
      ; 12f aerial apex lock-in hold: clear visual Windup pose before slam!
      LDA.b #!Ganon_FrameWindup : STA.w SprFrame, X
    .check_ascend_timer
    LDA.w SprTimerA, X : BNE .done
      INC.w SprMiscG, X
      LDA.b #!Ganon_FrameRelease : STA.w SprFrame, X
    .done
    RTS
  .descend
  LDA.w SprHeight, X : SEC : SBC.b #$04 : BCC .impact
    STA.w SprHeight, X
    BNE .done
  .impact
  STZ.w SprHeight, X
  LDA.b #$02 : STA.w SprMiscG, X
  LDA.b #$18 : STA.w SprTimerA, X
  LDA.b #!Ganon_FrameHurt : STA.w SprFrame, X
  LDA.b #$07 : STA.w $012D ; vanilla Ganon landing thud
  LDA.b #$0C : JSL SpriteSFX_QueueSFX2WithPan
  JSR Ganondorf_SpawnSmashPlumes
  JSR Ganondorf_SpawnFloorCollapse
  ; Dark Repulse radial shockwave: Keep $012C fires 4-way in P1/P2 & 8-way in P3;
  ; Sanctum $0000 preserves P1 parity (0 in P1, 4 in P2, 8 in P3).
  LDA.w SprMiscF, X : CMP.b #$04 : BCC .wave8
  CMP.b #$07 : BCC .wave4
    JSR Ganondorf_IsKeepRoom : BCC .done
    BRA .wave4
  .wave8
    LDA.b #$08 : JSR Ganondorf_SpawnStompWave
    RTS
  .wave4
    LDA.b #$04 : JSR Ganondorf_SpawnStompWave
  RTS
  .recover
  JSL Sprite_CheckDamageToPlayer
  LDA.w SprTimerA, X : BEQ .rise_again
    AND.b #$03 : BNE .shake_only
      LDA.w SprMiscB, X : BEQ .shake_only
        DEC.w SprMiscB, X
        LDA.b #$03 : SEC : SBC.w SprMiscB, X : TAY
        LDA.w SprSubtype, X : DEC A
        JSR Ganondorf_SpawnKeepPitSub
    .shake_only
    LDA.w SprTimerA, X : AND.b #$01 : ASL A : TAY
    REP #$20
    LDA.w .shake, Y : STA.w $011C
    SEP #$20
    RTS
  .rise_again
  STZ.w $011C
  STZ.w $011D
  STZ.w SprMiscB, X
  LDA.b #$10 : STA.w SprHeight, X
  ; Guarantee a different movement pattern for the next rally. Clear the
  ; completed return's rear-art flag without sharing the stomp substate.
  LDA.w SprCustom, X : AND.b #$03 : INC A : CMP.b #$03 : BCC .mode_ready
    LDA.b #$00
  .mode_ready
  STA.w SprCustom, X
  %GotoAction(1)
  ; Telegraphed Cross-Arena Teleport Feint after stomp recovery (ALL phases in Keep $012C;
  ; P2/P3 in Sanctum $0000) — creates real full-room spacing & forces pit-leaping!
  LDA.w SprMiscF, X : CMP.b #$07 : BCC .do_feint
    JSR Ganondorf_IsKeepRoom : BCC .p1_cd
  .do_feint
    LDA.b #$05 : JSR GanonMagic_Spawn ; decoy afterimage at stomp site
    JSR Ganondorf_Relocate
    LDA.b #$29 : JSL SpriteSFX_QueueSFX3WithPan
    LDA.w SprMiscF, X : CMP.b #$04 : BCC .p3_cd
    CMP.b #$07 : BCC .p2_cd
      LDA.b #$48 : STA.w SprTimerA, X
      RTS
    .p3_cd
      LDA.b #$38 : STA.w SprTimerA, X
      RTS
    .p2_cd
    LDA.b #$44 : STA.w SprTimerA, X
    RTS
  .p1_cd
  LDA.b #$58 : STA.w SprTimerA, X
  RTS

  .shake : dw 1, -1
}

; Spawn twin expanding 16x16 ground-smash shockwave/dust plumes at Ganondorf's feet.
; Uses action=2 (harmless dissipation) with SprMiscE=$02 and SprSubtype=0(L)/1(R). Keeps X.
Ganondorf_SpawnSmashPlumes:
{
  LDA.b #$01 : STA.b $0D ; 1 = right plume (H-flip), 0 = left plume
  .next
    LDA.b #Sprite_GanonBall : JSL Sprite_SpawnDynamically : BPL .spawned
      RTS
    .spawned
    LDA.b $0D : BNE .right_pos
      LDA.w SprX, X : SEC : SBC.b #$0C : STA.w SprX, Y
      LDA.w SprXH, X : SBC.b #$00 : STA.w SprXH, Y
      LDA.b #$EE : STA.w SprXSpeed, Y ; drift left
      BRA .common
    .right_pos
      LDA.w SprX, X : CLC : ADC.b #$0C : STA.w SprX, Y
      LDA.w SprXH, X : ADC.b #$00 : STA.w SprXH, Y
      LDA.b #$12 : STA.w SprXSpeed, Y ; drift right
    .common
    LDA.w SprY, X : CLC : ADC.b #$04 : STA.w SprY, Y
    LDA.w SprYH, X : ADC.b #$00 : STA.w SprYH, Y
    LDA.w SprFloor, X : STA.w SprFloor, Y
    LDA.b #$00
    STA.w SprHeight, Y : STA.w SprYSpeed, Y
    STA.w SprXRound, Y : STA.w SprYRound, Y
    STA.w SprFlash, Y : STA.w SprPause, Y
    STA.w SprDeath, Y : STA.w SprDmgTaken, Y : STA.w SprRecoil, Y
    LDA.b #$FF : STA.w SprMiscD, Y
    LDA.b #$02 : STA.w SprAction, Y : STA.w SprMiscE, Y
    LDA.b $0D : STA.w SprSubtype, Y
    LDA.b #$0E : STA.w SprTimerA, Y
    LDA.b #$C0 : STA.w SprGfxProps, Y
    LDA.b #$46 : STA.w SprDefl, Y
    LDA.b #$40 : STA.w SprHitbox, Y
    LDA.b #$80 : STA.w SprNbrOAM, Y ; 1 tile, harmless
    DEC.b $0D : BMI .done
      JMP .next
  .done
  RTS
}

; Spawn A (4 = diagonals, 8 = diagonals + cardinals) radial dark-magic shockwave
; shards on Phase 2/3 stomp impact. Keeps X.
Ganondorf_SpawnStompWave:
{
  DEC A : STA.b $0D
  .next
    LDA.b #$2C : JSR GanonBall_AllocShard : BCC .done
    PHX
    LDX.b $0D
    LDA.w .vx, X : STA.w SprXSpeed, Y
    LDA.w .vy, X : STA.w SprYSpeed, Y
    PLX
    DEC.b $0D : BPL .next
  .done
  RTS

  ; Entries 0..3 = 4 diagonals (Phase 2); 4..7 = 4 cardinals (Phase 3 8-way ring)
  .vx : db $14, $EC, $14, $EC, $1C, $E4, $00, $00
  .vy : db $14, $14, $EC, $EC, $00, $00, $1C, $E4
}

Ganondorf_SpawnFloorCollapse:
{
  LDA.w SprSubtype, X : CMP.b #$04 : BCS .done
  ; Full 512x512 Keep $012C starts 100% solid and dynamically crumbles 4 symmetric
  ; 32x32 px OoT-style pit pockets around the central Eye sanctuary on Stomp impact.
  JSR Ganondorf_IsKeepRoom : BCS .keep_pits
  ; Sanctum $0000: vanilla Overlords $0C..$0F crumble the 4 outer platform rims.
  LDY.b #$07
  .next
  LDA.w OverlordId, Y : BEQ .free
    DEY : BPL .next
    RTS
  .free
  LDA.w SprSubtype, X : INC.w SprSubtype, X
  PHX
  TAX
  LDA.w .type, X : STA.w OverlordId, Y
  LDA.w .x, X : STA.w OverlordX, Y
  LDA.b $23 : STA.w OverlordXH, Y
  LDA.w .y, X : STA.w OverlordY, Y
  LDA.b $21 : STA.w OverlordYH, Y
  LDA.b #$00
  STA.w OverlordTimerA, Y
  STA.w OverlordTimerB, Y
  STA.w OverlordTimerC, Y
  PLX
  .done
  RTS

  ; LW Upper Kalyxo Castle Keep ($012C): spawn 4 symmetric 32x32 px (2x2 Garnish $03)
  ; crumbling pit pockets strictly inside the Agahnim octagonal floor (>=2 tiles clear
  ; of every diagonal chamfer and leaving the South Shutter S6 lane x=12..19, y=54..57 solid).
  ; Staggered 1 sub-tile every 4 frames during Ganondorf_Stomp.recover (SprMiscB = 3..0)
  ; so at most ONE Garnish03_FallingTile hits CMP #$1E (24 B stripe) per VBlank (0 overrun).
  .keep_pits
  LDA.w SprSubtype, X : INC.w SprSubtype, X
  LDY.b #$00
  JSR Ganondorf_SpawnKeepPitSub
  LDA.b #$03 : STA.w SprMiscB, X
  LDA.b #$1F : STA.w $012E ; crumble tile SFX2 ($1F)
  RTS

  .type   : db $0C, $0D, $0E, $0F
  .x      : db $18, $D8, $D8, $18
  .y      : db $28, $28, $D8, $D8
  ; 16-bit full-room 512x512 offsets for 4 symmetric 32x32 px OoT crumble pockets
  ; (NW/NE/SW/SE at tiles 18..21 & 42..45, cleanly off Eye sanctuary, carpet, braziers, pots)
  .keep_x : dw $0090, $0150, $0090, $0150
  .keep_y : dw $0090, $0090, $0150, $0150
  .keep_dx: db $00, $10, $00, $10
  .keep_dy: db $10, $10, $20, $20 ; includes +$10 SpawnFallingTile Y bias
}

; Spawn one 16x16 Garnish $03 falling floor sub-tile for Keep $012C (16-bit full-room coords).
; Entry: A = pocket index (0..3), Y = sub-tile index (0..3), X = boss slot.
; Preserves X. Keeps $7FF90E = #$1F (vanilla-legal 4-entry .char,Y index).
Ganondorf_SpawnKeepPitSub:
{
  PHX
  ASL A : TAX
  REP #$20
  LDA.b $22 : AND.w #$FE00 : CLC : ADC.w Ganondorf_SpawnFloorCollapse_keep_x, X : STA.b $00
  LDA.b $20 : AND.w #$FE00 : CLC : ADC.w Ganondorf_SpawnFloorCollapse_keep_y, X : STA.b $02
  SEP #$20
  LDX.b #$1D
  .find_garnish
    LDA.l $7FF800, X : BEQ .got_garnish
    DEX : BPL .find_garnish
    PLX
    RTS
  .got_garnish
  LDA.b #$03 : STA.l $7FF800, X ; Garnish03_FallingTile
  LDA.b $00 : CLC : ADC.w Ganondorf_SpawnFloorCollapse_keep_dx, Y : STA.l $7FF83C, X
  LDA.b $01 : ADC.b #$00 : STA.l $7FF878, X
  LDA.b $02 : CLC : ADC.w Ganondorf_SpawnFloorCollapse_keep_dy, Y : STA.l $7FF81E, X
  LDA.b $03 : ADC.b #$00 : STA.l $7FF85A, X
  LDA.b #$1F : STA.l $7FF90E, X : STA.w $0FB4
  PLX
  RTS
}

; Clear any in-flight Garnish $03 crumbling floor tiles on Keep $012C defeat
; so no pit opens after Ganondorf explodes. Preserves X/Y.
Ganondorf_ClearFallingPits:
{
  PHX
  LDX.b #$1D
  .loop
    LDA.l $7FF800, X : CMP.b #$03 : BNE .next
      LDA.b #$00 : STA.l $7FF800, X
    .next
    DEX : BPL .loop
  PLX
  RTS
}

; Two return poses plus a draw-only recoil. Freeze front/rear for the entire
; stroke; SprMiscC retains all four logical directions for aiming and recoil.
; Side frames remain dormant in the source art. The first cast stays front.
Ganondorf_SetVolleyPose:
{
  LDA.w SprCustom, X : BMI .rear
  LDA.w SprTimerC, X : BEQ .front_rest
  CMP.b #$0D : BCS .front_windup
  CMP.b #$09 : BCS .front_release
  CMP.b #$05 : BCS .front_follow
    LDA.b #!Ganon_FrameRecover : BRA .front_set
  .front_windup
    LDA.b #!Ganon_FrameWindup : BRA .front_set
  .front_release
    LDA.b #!Ganon_FrameRelease : BRA .front_set
  .front_follow
    LDA.b #!Ganon_FrameFollow : BRA .front_set
  .front_rest
    LDA.b #!Ganon_FrameIdle
  .front_set
  STA.w SprFrame, X
  RTS
  .rear
  LDY.b #$00
  LDA.w SprCustom, X : BPL .facing_ready
    INY
  .facing_ready
  LDA.w .rest, Y : STA.w SprFrame, X
  LDA.w SprTimerC, X : BEQ .done
    CMP.b #$09 : BCC .follow
      LDA.w .windup, Y
      BRA .set
    .follow
    LDA.w .followthrough, Y
    .set
    STA.w SprFrame, X
  .done
  RTS

  .rest          : db 0, 8
  .windup        : db 1, 8
  .followthrough : db 5, 9
}

; =========================================================
; Energy ball ($46)

!SPRID              = Sprite_GanonBall
!NbrTiles           = 01
!Harmless           = 00
!HVelocity          = 01
!Health             = 00
!Damage             = 01  ; native class1: half-heart; class2 is zero damage
!DeathAnimation     = 01
!ImperviousAll      = 01  ; only the reflect check below touches the sword
!SmallShadow        = 00
!Shadow             = 00
!Palette            = 00
!Hitbox             = 00
!Persist            = 00
!Statis             = 01  ; never holds the room tag
!CollisionLayer     = 00
!CanFall            = 00
!DeflectArrow       = 00
!WaterSprite        = 00
!Blockable          = 00
!Prize              = 00
!Sound              = 00
!Interaction        = 00
!Statue             = 00
!DeflectProjectiles = 00
!ImperviousArrow    = 01
!ImpervSwordHammer  = 01
!Boss               = 00
%Set_Sprite_Properties(Sprite_GanonBall_Prep, Sprite_GanonBall_Long)

Sprite_GanonBall_Long:
{
  PHB : PHK : PLB
  JSR GanonBall_Draw
  JSL Sprite_CheckActive : BCC .not_active
    JSR GanonBall_Main
  .not_active
  PLB
  RTL
}

; Only reached if a room places the ball; it needs a parent, so remove it.
Sprite_GanonBall_Prep:
{
  STZ.w SprState, X
  RTL
}

incsrc "ganondorf_ball_effects.asm"
incsrc "ganondorf_bat.asm"
incsrc "ganondorf_magic.asm"

; Carry set = Link's Master Sword (or better) hit the ball this frame.
; Guards match vanilla Sprite_CheckDamageFromLink for the Agahnim ball ($7B).
GanonBall_CheckSwordReflect:
{
  LDA.l $7EF359 : CMP.b #$02 : BCC .no
  LDA.b $EE : CMP.w SprFloor, X : BNE .no
  LDA.b $44 : CMP.b #$80 : BEQ .no
  LDA.b $3C : CMP.b #$09 : BPL .no
  JSL Ganon_SetupActionHitbox  ; Link's sword -> pos1
  JSL Sprite_SetupHitBox       ; ball -> pos2
  JSL CheckIfHitBoxesOverlap : BCC .no
    INC.w SprMiscA, X
    LDA.b #$01 : STA.w SprMiscB, X
    LDA.b #$04 : STA.w SprTimerC, X ; 4f crisp deflect hit-stop on sword blade
    JSR GanonBall_SpeedUp
    JSR GanonBall_AimAtGanondorf
    LDA.b #$05 : JSR GanonMagic_Spawn ; bright deflect afterimage flash
    LDA.b #$05 : JSL SpriteSFX_QueueSFX2WithPan
    LDA.b #$29 : JSL SpriteSFX_QueueSFX3WithPan
    SEC
    RTS
  .no
  CLC
  RTS
}

GanonBall_SpeedUp:
{
  LDY.w SprMiscD, X : CPY.b #$10 : BCS .p1
    LDA.w SprMiscF, Y : CMP.b #$07 : BCS .p1
      LDA.b #$05 : BRA .add
  .p1
  LDA.b #$04
  .add
  CLC : ADC.w SprMiscE, X
  CMP.b #!Ganon_BallSpeedMax : BCC .store
    LDA.b #!Ganon_BallSpeedMax
  .store
  STA.w SprMiscE, X
  RTS
}

; X = ball. Its velocity has just been aimed toward Link. Freeze the parent's
; return direction here, rather than reusing a chase direction from before casting.
GanonBall_SetReturnFacing:
{
  LDA.w SprXSpeed, X : BPL .x_positive
    EOR.b #$FF : INC A
  .x_positive
  STA.b $00
  LDA.w SprYSpeed, X : BPL .y_positive
    EOR.b #$FF : INC A
  .y_positive
  CMP.b $00 : BCS .vertical
  LDA.w SprXSpeed, X : BMI .left
    LDA.b #$01
    BRA .set
  .left
    LDA.b #$02
    BRA .set
  .vertical
  LDA.w SprYSpeed, X : BMI .back
    LDA.b #$00
    BRA .set
  .back
    LDA.b #$03
  .set
  LDY.w SprMiscD, X
  STA.w SprMiscC, Y
  LDA.b #$01 : STA.w SprMiscB, Y
  LDA.b #$10 : STA.w SprTimerC, Y
  PHX
  TYX
  JSR Ganondorf_FreezeReturnPose
  JSR Ganondorf_SetVolleyPose
  PLX
  RTS
}

; Spawn up to 2 VRAM-safe Page-0 plain Keese ($11, SprSubtype=0) during Keep $012C
; Phase 2/3 when no active hazards/shockwaves are running and total sprites < 5.
; Plain Keese have zero trailing flame sprites (0 lag frames, 0 Page-1 OAM conflicts). Keeps X.
Ganondorf_TrySpawnKeese:
{
  JSR Ganondorf_IsKeepRoom : BCC .done
  LDA.w SprMiscF, X : CMP.b #$07 : BCS .done ; Phase 2/3 only
  JSR Ganondorf_HasActiveHazards : BCS .done ; never stack on shockwaves/bats
  ; Count live Keese ($00, cap < 2) and total active sprites ($01, cap < 5).
  STZ.b $00
  STZ.b $01
  LDY.b #$0F
  .count
    LDA.w SprState, Y : BEQ .cnext
    INC.b $01
    LDA.w SprType, Y : CMP.b #$11 : BNE .cnext
      INC.b $00
    .cnext
    DEY : BPL .count
  LDA.b $00 : CMP.b #$02 : BCS .done
  LDA.b $01 : CMP.b #$05 : BCS .done
  LDA.b #$11 : JSL Sprite_SpawnDynamically : BMI .done
    LDA.w SprX, X : STA.w SprX, Y
    LDA.w SprXH, X : STA.w SprXH, Y
    LDA.w SprY, X : SEC : SBC.b #$10 : STA.w SprY, Y
    LDA.w SprYH, X : SBC.b #$00 : STA.w SprYH, Y
    LDA.w SprFloor, X : STA.w SprFloor, Y
    LDA.b #$00 : STA.w SprSubtype, Y ; Plain Keese (Page-0, 0 trailing flames, drops hearts/magic)
  .done
  RTS
}

; Point the ball at Link using full 16-bit deltas (512x512 room safe).
GanonBall_AimAtLink:
{
  LDA.b $22 : STA.b $04
  LDA.b $23 : STA.b $05
  LDA.b $20 : STA.b $06
  LDA.b $21 : STA.b $07
  LDA.w SprMiscE, X : JSL Sprite_ProjectSpeedTowardsEntityLong
  LDA.b $00 : STA.w SprYSpeed, X
  LDA.b $01 : STA.w SprXSpeed, X
  RTS
}

; Point the ball at Ganondorf's body center (x+8, y-height-8) with a crisp
; counter-drive speed boost so Link's reflection rockets across the 512px room.
GanonBall_AimAtGanondorf:
{
  LDY.w SprMiscD, X
  LDA.w SprX, Y : CLC : ADC.b #$08 : STA.b $04
  LDA.w SprXH, Y : ADC.b #$00 : STA.b $05
  LDA.w SprY, Y : SEC : SBC.w SprHeight, Y : STA.b $06
  LDA.w SprYH, Y : SBC.b #$00 : STA.b $07
  LDA.w SprMiscE, X : CLC : ADC.b #!Ganon_ReturnBoost
  CMP.b #!Ganon_ReturnMax : BCC .spd_ok
    LDA.b #!Ganon_ReturnMax
  .spd_ok
  JSL Sprite_ProjectSpeedTowardsEntityLong
  LDA.b $00 : STA.w SprYSpeed, X
  LDA.b $01 : STA.w SprXSpeed, X
  RTS
}

; =========================================================
; Shared OAM draw (pattern from Twinrova). Frame = SprFrame:
;   0 idle, 1 cast, 2 hurt, 3-4 ball, 5 release, 6-7 side, 8-9 rear,
;   10-11 cast with an overhead ball. Left reuses right with OAM H-flips.

Ganon_DrawFrame:
{
  JSL Sprite_PrepOamCoord
  ; Keep world coordinates, hitboxes and the ground shadow fixed during recoil.
  REP #$20
  LDA.b $00 : PHA
  LDA.b $02 : PHA
  SEP #$20
  JSR Ganon_ApplyReturnKick
  JSR Ganon_AllocateOam

  LDY.w SprFrame, X
  LDA.w .start_index, Y : STA.b $06
  ; Shift SprFlash into palette bits 3..1 so EOR cycles damage palettes cleanly
  ; without corrupting nametable bit 0 or flip/priority bits.
  LDA.w SprFlash, X : ASL A : AND.b #$0E : STA.b $08

  PHX
  LDX.w .nbr_of_tiles, Y
  LDY.b #$00
  .next_tile
  PHX
  TXA : CLC : ADC.b $06
  PHA
  ASL A : TAX

  REP #$20
  LDA.b $00 : CLC : ADC.w .x_offsets, X : STA.b ($90), Y
  AND.w #$0100 : STA.b $0E
  INY
  LDA.b $02 : CLC : ADC.w .y_offsets, X : STA.b ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC .on_screen_y
    LDA.b #$F0 : STA.b ($90), Y
    STA.b $0E
  .on_screen_y

  PLX
  INY
  LDA.w .chr, X : STA.b ($90), Y
  INY
  LDA.w .properties, X : EOR.b $08 : STA.b ($90), Y

  PHY
  TYA : LSR #2 : TAY
  LDA.w .sizes, X : ORA.b $0F : STA.b ($92), Y
  PLY : INY

  PLX : DEX : BPL .next_tile

  PLX
  REP #$20
  PLA : STA.b $02
  PLA : STA.b $00
  SEP #$20
  RTS

  incsrc "ganondorf_frames.asm"
}

; The engine has already reserved each sprite's ordinary OAM region. Large
; passive ghosts and multiple wake nodes retain it instead of crowding the
; small defer-to-Link region used by the live boss and volley.
Ganon_AllocateOam:
{
  LDA.w SprType, X : CMP.b #Sprite_GanonBall : BNE .defer
  LDA.w SprAction, X : CMP.b #$04 : BCS .ordinary
  .defer
  JSL Sprite_OAM_AllocateDeferToPlayer
  .ordinary
  RTS
}

Ganon_ApplyReturnKick:
{
  LDA.w SprType, X : CMP.b #Sprite_Ganondorf : BNE .done
  LDA.w SprAction, X : CMP.b #$04 : BEQ .stun_shudder
  CMP.b #$03 : BNE .done
  LDA.w SprMiscB, X : BEQ .done
  LDA.w SprTimerC, X : BEQ .done
  LDY.w SprMiscC, X
  CMP.b #$09 : BCC .follow
    TYA : CLC : ADC.b #$04 : TAY
  .follow
  TYA : ASL A : TAY
  REP #$20
  LDA.b $00 : CLC : ADC.w .x_offsets, Y : STA.b $00
  LDA.b $02 : CLC : ADC.w .y_offsets, Y : STA.b $02
  SEP #$20
  .done
  RTS

  ; Telegraph impending recovery during the final $24 frames of stun.
  .stun_shudder
  LDA.w SprTimerA, X : BEQ .done
  CMP.b #$25 : BCS .done
    LDA.b $1A : AND.b #$02 : TAY
    REP #$20
    LDA.b $00 : CLC : ADC.w .shudder, Y : STA.b $00
    SEP #$20
  RTS

  .x_offsets : dw 0, 2, -2, 0, 0, -2, 2, 0
  .y_offsets : dw 2, 0, 0, -2, -2, 0, 0, 2
  .shudder   : dw -1, 1
}

; =========================================================
; Room tag $3D gate. Reached from maple.asm's DreamReturn_GanonDoorGate when
; the vanilla tag would open the Triforce door (every enemy dead).
; Carry set = keep the door shut.

Ganondorf_DoorGate:
{
  LDA.b $A0 : ORA.b $A1 : BNE .open
  LDA.l GanondorfFight : CMP.b #$02 : BEQ .open
  PHX : PHY
  LDX.b #$0F
  .scan ; a live Ganondorf or Ganon Beast (SprType == Sprite_Ganondorf) means wait
    LDA.w SprState, X : BEQ .next
    LDA.w SprType, X : CMP.b #Sprite_Ganondorf : BEQ .wait
    .next
    DEX : BPL .scan
  ; No live boss in room $00: if FinaleBeat was cleared by Save & Quit or a stale
  ; GanondorfFight (1 or 3) reloaded room $00 directly after Kydreeok died
  ; ($7EF005 bit 3), re-arm the beat so room $00 never softlocks empty with the door shut.
  LDA.w FinaleBeat : BNE .have_beat
    LDA.l $7EF005 : AND.b #$08 : BEQ .wait
    LDA.b #$40 : STA.w FinaleBeat
  .have_beat
  JSR Finale_BeatRumble
  LDA.w FinaleBeat : CMP.b #$01 : BEQ .go
    DEC.w FinaleBeat
    BRA .wait
  .go
  LDX.b #$00 ; spawn copies slot 0's position; overwritten below
  LDA.b #Sprite_Ganondorf : JSL Sprite_SpawnDynamically : BMI .full
    TYX
    LDA.b #$70 : STA.w SprX, X
    LDA.b $23 : STA.w SprXH, X ; Link's room quadrant
    LDA.b #$80 : STA.w SprY, X
    LDA.b $21 : STA.w SprYH, X
    LDA.b $EE : STA.w SprFloor, X
    JSL Sprite_Ganondorf_Prep
    LDA.l GanondorfFight : CMP.b #$03 : BEQ .full
      LDA.b #$01 : STA.l GanondorfFight
  .full
  .wait
  PLY : PLX
  .shut
  SEC
  RTL
  .open
  CLC
  RTL
}

; Last $40 frames of the beat: the room rumbles, then stops as he appears.
; M=8 X=8; clobbers A and X.
Finale_BeatRumble:
{
  LDA.w FinaleBeat : CMP.b #$41 : BCS .done
  CMP.b #$01 : BNE .shake
    REP #$20
    STZ.w $011A : STZ.w $011C
    SEP #$20
    RTS
  .shake
  CMP.b #$40 : BNE .no_sfx
    LDA.b #$35 : STA.w $012E ; same rumble as Kydreeok's intro
  .no_sfx
  REP #$20
  LDA.b $1A : AND.w #$0001 : ASL A : TAX
  LDA.l $01C961, X : STA.w $011A ; vanilla quake offsets
  LDA.l $01C965, X : STA.w $011C
  SEP #$20
  .done
  RTS
}


; =========================================================
; Fairy revive hook. GameOver_ResituateLink ($09F742) is the last step of the fairy path
; (it hands Module12 back to the previous module); the room is not reloaded and sprites keep
; their state. Replaces `LDA.b #$90 : STA.w $031F` (A9 90 8D 1F 03 in the base ROM).
; Room $0000, Kydreeok's chamber $0002, and LW Upper Kalyxo Castle Keep $012C:
; Kydreeok and Ganondorf see BossReinject on their next frame.

BossReinject_Set:
{
  LDA.b #$90 : STA.w $031F ; original
  LDA.b $A1 : BEQ .page0
  CMP.b #(!Ganondorf_KeepRoom>>8) : BNE .not_finale_room
  LDA.b $A0 : CMP.b #(!Ganondorf_KeepRoom&$FF) : BEQ .set
  BRA .not_finale_room
  .page0
  LDA.b $A0
  AND.b #$FD : BNE .not_finale_room ; room $0000, or Kydreeok's chamber $0002
  .set
    LDA.b #$01 : STA.w BossReinject
  .not_finale_room
  RTL
}

pushpc
org $09F773 ; @hook module=Sprites name=BossReinject_Set kind=jsl target=BossReinject_Set expected_m=8 expected_x=8
  JSL BossReinject_Set : NOP
  assert pc() == $09F778
pullpc

; =========================================================
; Graphics -> second OBJ name table (VRAM $5000), like Twinrova.
; Zero mid-frame forced blank: if INIDISP mirror $13 has forced-blank bit 7 set
; ($13 & $80 != 0), DMA synchronously; on bright display ($13 & $80 == 0), arm
; BossReinject = #$80 so Core/nmi_uploads.asm streams 32 x 256 B safely in VBlank!

ApplyGanondorfGraphics:
{
  LDA.b $13 : BMI .sync_blank
    LDA.b #$80 : STA.w BossReinject
    RTL
  .sync_blank
  PHX
  REP #$20
  LDX.b #$80 : STX.w $2115
  LDA.w #$5000 : STA.w $2116
  LDA.w #$1801 : STA.w $4300
  LDA.w #GanondorfGraphics : STA.w $4302
  LDX.b #GanondorfGraphics>>16 : STX.w $4304
  LDA.w #$1800 : STA.w $4305
  LDX.b #$01 : STX.w $420B
  ; Kydreeok replaced both OBJ pages. Restore vanilla falling-floor sheet $33
  ; in the upper slot before the native falling-tile garnishes need it.
  LDA.w #$5C00 : STA.w $2116
  LDA.w #GanondorfFloorGraphics : STA.w $4302
  LDX.b #GanondorfFloorGraphics>>16 : STX.w $4304
  LDA.w #$0800 : STA.w $4305
  LDX.b #$01 : STX.w $420B
  SEP #$30
  STZ.w BossReinject
  PLX
  RTL
}

; Called from Core/nmi_uploads.asm (MidframeGuards_NmiDispatch, Bank $69) during
; real NMI VBlank when BossReinject ($7E1EA7) has bit 7 set:
;   $80..$9F -> Human Ganondorf (24x256 B GanondorfGraphics + 8x256 B FloorGraphics)
;   $C0..$D7 -> Beast Ganon     (24x256 B BeastGraphics -> VRAM $5000..$5BFF)
; Entry: M=8, X=16, DBR=$00. Exit: M=8, X=16, DBR=$00, C=1 DMA done, C=0 aborted/deferred.
Ganondorf_NmiUpload:
{
  LDA.b $1B : BEQ .abort
  LDA.b $A0 : ORA.b $A1 : BEQ .room_ok
  LDA.b $A1 : CMP.b #(!Ganondorf_KeepRoom>>8) : BNE .abort
  LDA.b $A0 : CMP.b #(!Ganondorf_KeepRoom&$FF) : BEQ .room_ok
.abort
  STZ.w BossReinject
  CLC : RTL

.room_ok
  ; Defer while room transition/shutter submodule ($11), stripes ($14), CGRAM ($15),
  ; or vanilla incremental sprite VRAM upload ($19 = $50..$5F) is active so
  ; Graphics_IncrementalVRAMUpload finishes before Ganondorf owns VRAM $5000..$5FFF.
  LDA.b $11 : ORA.b $14 : ORA.b $15 : ORA.b $19 : BEQ +
    CLC : RTL
  +
  if defined("NMI_ARBITER_DEFINED")
    REP #$20 : LDA.w #$0100 : JSL NmiArbiter_TrySpend|$800000 : SEP #$20
    BCC +
      CLC : RTL
    +
  endif
  LDA.w BossReinject : BIT.b #$40 : BNE .beast

  ; --- Human Ganondorf ($80..$9F: 32 x $0100 B = 8,192 B) ---
  AND.b #$3F : CMP.b #$18 : BCS .ganon_floor
    REP #$20
    AND.w #$003F : XBA               ; stage * $0100 (ROM bytes)
    PHA : LSR A : CLC : ADC.w #$5000 : STA.w $2116 ; stage * $0080 (VRAM words)
    PLA : CLC : ADC.w #GanondorfGraphics : STA.w $4302
    SEP #$20
    LDA.b #GanondorfGraphics>>16 : STA.w $4304
    BRA .fire_ganon
.ganon_floor
    SEC : SBC.b #$18
    REP #$20
    AND.w #$0007 : XBA               ; sub * $0100 (ROM bytes)
    PHA : LSR A : CLC : ADC.w #$5C00 : STA.w $2116 ; sub * $0080 (VRAM words)
    PLA : CLC : ADC.w #GanondorfFloorGraphics : STA.w $4302
    SEP #$20
    LDA.b #GanondorfFloorGraphics>>16 : STA.w $4304
.fire_ganon
  JSR .fire_dma
  LDA.w BossReinject : INC A : CMP.b #$A0 : BCC .store_done
    LDA.b #$00
.store_done
  STA.w BossReinject
  SEC : RTL

.beast
  ; --- Beast Ganon ($C0..$DF: 32 x $0100 B = 8,192 B -> VRAM $5000..$5FFF) ---
  AND.b #$3F
  REP #$20
  AND.w #$003F : XBA                 ; stage * $0100 (ROM bytes)
  PHA : LSR A : CLC : ADC.w #$5000 : STA.w $2116 ; stage * $0080 (VRAM words)
  PLA : CLC : ADC.w #BeastGraphics : STA.w $4302
  SEP #$20
  LDA.b #BeastGraphics>>16 : STA.w $4304
  JSR .fire_dma
  LDA.w BossReinject : INC A : CMP.b #$E0 : BCC .store_done
    LDA.b #$00
  BRA .store_done

.fire_dma
  REP #$20
  LDA.w #$1801 : STA.w $4300
  LDA.w #$0100 : STA.w $4305
  SEP #$20
  LDA.b #$80 : STA.w $2115
  LDA.b #$01 : STA.w $420B
  RTS
}

; =========================================================
; Finale palette fades.

; Steps each 5-bit channel of A colors in the live buffer ($7EC500+X) by 2
; toward the colors at [$00],Y.
; In: M=16 X=16, DBR=$2A, A=color count, X=buffer offset of the first color,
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

; One fade step for Ganondorf's live row toward GanondorfPalette directly.
Ganondorf_FadeIn:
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

; Death scene palette step for Ganondorf's live row (OBJ palette 6, colors 1-15).
; In: M=8 X=8, A=0 step toward white, else toward black. Keeps X.
Ganondorf_DeathPal:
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

; Vanilla quake offsets on BG layers, same as Finale_BeatRumble. M=8 X=8, keeps X.
Ganondorf_Quake:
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

Ganondorf_StopQuake:
{
  REP #$20
  STZ.w $011A : STZ.w $011C
  SEP #$20
  RTS
}

Ganondorf_DeathWhite:
  dw $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF
  dw $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF
Ganondorf_DeathBlack:
  dw $0000, $0000, $0000, $0000, $0000, $0000, $0000, $0000
  dw $0000, $0000, $0000, $0000, $0000, $0000, $0000

; OBJ palette 6, colors 1-15. Palette 4 belongs to the vanilla shadows.
; Update both live and fade-target buffers;
; NMI performs the CGRAM upload. Color 0 remains transparent.
ApplyGanondorfPalette:
{
  PHP : REP #$30 : PHX
  LDX.w #$001C
  .color
    LDA.l GanondorfPalette+2, X
    STA.l $7EC6C2, X
    STA.l $7EC4C2, X
    DEX : DEX : BPL .color
  SEP #$20
  LDA.b #$01 : STA.b $15
  PLX : PLP
  RTL
}

; Restore OBJ palette 6 ($7EC4C2/$7EC6C2 + $7EC4D2/$7EC6D2) from the current
; room's SpriteAux2 + SpriteEnvironment tables so Ganondorf_DeathPal never
; leaves SP-6 faded black after Keep $012C defeat. M=8 X=8, preserves X/Y/DBR.
Ganondorf_RestoreObjPal6:
{
  PHB : PHX : PHY
  LDA.b #$00 : PHA : PLB ; Bank $1B palette loaders read $0AA8/$0AAE/$0AB1 in Bank $00
  LDA.w $0AA8 : PHA : LDA.w $0AA9 : PHA
  REP #$20 : STZ.w $0AA8 : SEP #$20
  JSL $1BECE4 ; Palettes_Load_SpriteAux2 -> $7EC4C2..$7EC4CE
  JSL $1BED6E ; Palettes_Load_SpriteEnvironment -> $7EC4D2..$7EC4DE
  REP #$30
  LDX.w #$001C
  .copy
    LDA.l $7EC4C2, X
    STA.l $7EC6C2, X
    DEX : DEX : BPL .copy
  SEP #$30
  PLA : STA.w $0AA9 : PLA : STA.w $0AA8
  LDA.b #$01 : STA.b $15
  PLY : PLX : PLB
  RTS
}

; Finale Maku Seed raise cutscene decoupled to Core/finale_cutscenes.asm (Bank $6D).

  incsrc "ganon_beast.asm"

GanondorfPalette:
  incbin ganondorf.pal

GanondorfGraphics:
  incbin ganondorf.bin

print "End of Ganondorf (bank $2A)        ", pc
assert pc() <= $2B0000, "Ganondorf code left bank $2A"
assert pc() <= $2AF000, "Ganondorf reached the Dream 0 Zelda sheet at $2AF000 (Sprites/NPCs/dream_wisdom.asm)"
pullpc

; Relocate 2 KiB vanilla falling-floor sheet ($0800 B, 24-bit DMA only) into
; verified-empty Bank $2B tail ($2BE000..$2BE7FF) so 4-page 8 KiB BeastGraphics
; fits cleanly inside Bank $2A below $2AF000.
pushpc
org $2BE000
GanondorfFloorGraphics:
  incbin ganondorf_floor.bin
assert pc() <= $2BE800, "GanondorfFloorGraphics exceeded $2BE800"
pullpc
