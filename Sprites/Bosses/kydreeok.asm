; =========================================================
; Kydreeok: final boss body ($7A), the fight director.
;
; The body is BG2 (moved through $0422/$0424 by MoveBody); the wings and
; legs are 8 OAM entries in region E; a ground shadow uses 3 region A
; entries while it flies. Two heads ($CF, kydreeok_head.asm) ride on
; necks from its shoulders.
;
; Frame budget: the body runs after the heads and calls BossKit_FrameEnd
; last (Sprites/Bosses/boss_kit.asm). New turns (BossDirector_Ready) and
; head regrowth ask BossKit_CanSpend first.
;
; Flight: crouch -> take off to !Kydreeok_CruiseAltitude -> glide after
; the player -> hover while the shadow flashes -> dive and land with an
; earthquake. SprHeight is the altitude; Kydreeok_SetAltitude raises the
; BG2 body with it, and Sprite_PrepOamCoord raises the wings, legs and
; head anchors.
;
; Pacing (scawful 2026-10-19, decisions.org "Kydreeok fight: three
; stages"): the body is the BossDirector (boss_director.asm). One head or
; the body holds the attack token; every attack has a telegraph, a punish
; window and a per-head cooldown, and a rest follows each turn.
;   Stage 1 Bite: two heads take turns biting; a bitten head lies stuck.
;   Stage 2 Fire: one head left; fire breath, then it pants out of sword
;     reach until a shot knocks it down. The body steps between 3 spots.
;   Stage 3 Sky: the dragon form, both heads regrow. Head turns, then a
;     flight and dive that slams both heads to the floor. A dead head
;     regrows after 20 s, with a rumble for the last 4 s.
; The turn code is in bank $3A at the end of this file.
; =========================================================

!SPRID              = Sprite_Kydreeok
!NbrTiles           = 02  ; Region A entries - 1: the 3-tile ground shadow
!Harmless           = 00  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 00  ; Number of Health the sprite have
!Damage             = 00  ; (08 is a whole heart), 04 is half heart
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 00  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 01 = small shadow, 00 = no shadow
!Shadow             = 00  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 00  ; Unused in this template (can be 0 to 7)
!Hitbox             = $07 ; 00 to 31, can be viewed in sprite draw tool
!Persist            = 00  ; 01 = your sprite continue to live offscreen
!Statis             = 00  ; 00 = is sprite is alive?, (kill all enemies room)
!CollisionLayer     = 00  ; 01 = will check both layer for collision
!CanFall            = 00  ; 01 sprite can fall in hole, 01 = can't fall
!DeflectArrow       = 00  ; 01 = deflect arrows
!WaterSprite        = 00  ; 01 = can only walk shallow water
!Blockable          = 00  ; 01 = can be blocked by link's shield?
!Prize              = 00  ; 00-15 = the prize pack the sprite will drop from
!Sound              = 00  ; 01 = Play different sound when taking damage
!Interaction        = 00  ; ?? No documentation
!Statue             = 00  ; 01 = Sprite is statue
!DeflectProjectiles = 00  ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 00  ; 01 = Impervious to arrows
!ImpervSwordHammer  = 00  ; 01 = Impervious to sword and hammer attacks
!Boss               = 01  ; 00 = normal sprite, 01 = sprite is a boss

!Kydreeok_CruiseAltitude = 32
!Kydreeok_SwoopAltitude  = 16

; Body actions (Sprite_Kydreeok_Main order).
!Kyd_Stand  = $01
!Kyd_Walk   = $02
!Kyd_Roar   = $03
!Kyd_Swoop  = $04 ; Stage 3 enraged low-altitude cross-arena swoop charge
!Kyd_Dead   = $05 ; old explosion death, unused since the Healing beat
!Kyd_Crouch = $06
!Kyd_Glide  = $08
; The Healing beat (decisions.org "Kydreeok healing"); every action from
; !Kyd_Wounded up is the end of the fight.
!Kyd_Wounded = $0A
!Kyd_Healing = $0B
!Kyd_Freed   = $0C
!Kyd_Dissolve = $0D
!Kyd_Gone    = $0E

; Head actions (Sprite_KydreeokHead_Main order, kydreeok_head.asm).
!KydHead_Rise      = $00
!KydHead_Idle      = $01
!KydHead_Bite      = $02 ; rear back, 2px rattle: the bite telegraph
!KydHead_Strike    = $03
!KydHead_Breath    = $04 ; rise, glow: the straight breath telegraph
!KydHead_Fire      = $05
!KydHead_Recover   = $06 ; Recover..Stunned are harmless to touch
!KydHead_Stuck     = $07
!KydHead_Pant      = $08
!KydHead_Stunned   = $09
!KydHead_Spit      = $0A ; glow: the fireball telegraph
!KydHead_Sweep     = $0B ; Stage 2/3 sweeping arc breath telegraph (harmful)
!KydHead_SweepFire = $0C ; Stage 2/3 sweeping 7-flame crescent arc (harmful)

; Turn codes in the stage patterns. Cooldown ids 0-7 = (slot * 2 + head subtype):
; Bite=0, Breath=1, Spit=2, Sweep/DualBreath=3.
!KydTurn_Bite       = 0
!KydTurn_Breath     = 1
!KydTurn_Spit       = 2
!KydTurn_Move       = 3
!KydTurn_Fly        = 4
!KydTurn_Sweep      = 5
!KydTurn_DualBreath = 6
!KydTurn_Swoop      = 7

; Kydreeok_Knob: A = knob, out A = its value in the current stage.
; Knobs 0-2 are the telegraphs of turn codes 0-2 (Sweep/DualBreath share knob 1).
!KydKnob_Stuck = 3
!KydKnob_Pant  = 4
!KydKnob_Stun  = 5
!KydKnob_Rest  = 6
!KydKnob_Cool  = 7

; Orders from Kydreeok_TakeTurn to the standing body.
!KydOrder_None = 0
!KydOrder_Walk = 1
!KydOrder_Fly  = 2
!KydOrder_Roar = 3

!Kyd_CrouchTime = 32 ; flight / swoop telegraph
!Kyd_DiveWarn   = 28 ; last glide frames: hover, the shadow flashes
!Kyd_SlamTime   = 48 ; heads stuck on the floor after a dive
!Kyd_WalkSpeed  = 24 ; 1.5 px a frame stomp

; BossDir_Var bytes (boss_director.asm).
Kydreeok_NextHead = BossDir_Var+0 ; subtype of the head whose turn is next
Kydreeok_Spot     = BossDir_Var+1 ; stage 2 spot, 0-3 (home, right, home, left)
Kydreeok_Flags    = BossDir_Var+2 ; bit 0: walk first; bit 1: combo follow-up; bit 2: swoop flight
Kydreeok_Regrow   = BossDir_Var+3 ; stage 3 regrow timer in 8-frame steps, 0 = off
Kydreeok_HomeX    = BossDir_Var+4 ; word: the spawn spot
Kydreeok_HomeY    = BossDir_Var+6 ; word

%Set_Sprite_Properties(Sprite_Kydreeok_Prep, Sprite_Kydreeok_Long)

Sprite_Kydreeok_Long:
{
  PHB : PHK : PLB
  ; Saved kill: Sprite_Kydreeok_Prep left a remnant, not a fight.
  LDA.w SprAction, X : CMP.b #!BossDefeatedRemnant : BNE .fight
    JSR Kydreeok_Remnant
    PLB
    RTL
  .fight
  ; The OAM parts follow the BG2 body: they stay through Kydrog's first
  ; line, blink with it at the end of the dissolve and are gone after.
  LDA.w SprAction, X : CMP.b #!Kyd_Gone : BCS .no_draw
  CMP.b #!Kyd_Dissolve : BNE .draw
  LDA.w SprTimerA, X : CMP.b #$10 : BCS .draw
  AND.b #$01 : BNE .no_draw
  .draw
  JSR Sprite_Kydreeok_Draw
  .no_draw
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    LDA.w BossReinject : BEQ .no_reinject
      JSR Kydreeok_Reinject
    .no_reinject
    JSR Sprite_Kydreeok_Main
    JSR Sprite_Kydreeok_CheckIfDead
    ; Stage 3: a lost head grows back on a fixed timer.
    JSL Kydreeok_RegrowTick : BCC .no_regrow
      JSR Kydreeok_SpawnHead
    .no_regrow
    JSL BossDirector_Tick
    ; Last boss work this frame: sample the load, run the earthquake.
    JSL BossKit_FrameEnd
  .SpriteIsNotActive
  LDA.w SprState, X : BNE .not_inactive
    JSR ApplyEndPalette
  .not_inactive
  PLB
  RTL
}

Sprite_Kydreeok_Prep:
{
  PHB : PHK : PLB
    ; Power dream stage (maple.asm): no boss, heads or final-boss music while
    ; a pendant dream runs.
    JSL DreamReturn_IsDreaming : BCC .not_dreaming
      STZ.w SprState, X
      PLB
      RTL
    .not_dreaming
  ; Kill flag (QUEUE205): Kydreeok_SaveKill set this room's boss bit
  ; ($0403 bit 7, loaded from the saved room word). No fight, heads or
  ; music: Kydreeok_Remnant hides the body and reopens the plate and the
  ; shutters once the room has loaded.
  LDA.w $0403 : BPL .alive
    LDA.b #!BossDefeatedRemnant : STA.w SprAction, X
    LDA.w SprHitbox, X : ORA.b #$40 : STA.w SprHitbox, X ; statis, as BossPrep_DefeatedRemnant
    ; A file load or Continue cleared the WRAM finale state: Ganondorf
    ; follows again after the same beat as Kydreeok_Gone. A Ganondorf
    ; beaten this session (2) keeps the door open; a stale fight (1, 3)
    ; starts over.
    LDA.w GanondorfFight : CMP.b #$02 : BEQ .finale_kept
      STZ.w GanondorfFight
      LDA.w FinaleBeat : BNE .finale_kept
        LDA.b #$60 : STA.w FinaleBeat
    .finale_kept
    PLB
    RTL
  .alive
  JSL BossKit_Reset
  JSL BossDirector_Reset
  ; Kydreeok alive on room load: the finale starts over (Ganondorf only follows a Kydreeok kill).
  STZ.w GanondorfFight : STZ.w BossReinject : STZ.w FinaleBeat
  ; The heads read the body from their first frame.
  TXA : STA.w Kydreeok_Id
  LDA.b #$40 : STA.w SprTimerA, X
  LDA.b #$08 : STA $36          ; Stores initial movement speeds
  LDA.b #$06 : STA $0428        ; Allows BG1 to move
  LDA.b #$09 : STA.w SprBump,   X ; bump damage type
  STZ.w SprHeight, X

  ; Home: the body walks back here after each landing and stage change.
  ; (MoveBody overwrites SprMiscB, so it lives in director RAM.)
  LDA.w SprX,  X : STA.l Kydreeok_HomeX
  LDA.w SprXH, X : STA.l Kydreeok_HomeX+1
  LDA.w SprY,  X : STA.l Kydreeok_HomeY
  LDA.w SprYH, X : STA.l Kydreeok_HomeY+1

  ; Intro: the room shakes while both heads grow out of the shoulders.
  LDA.b #$20 : STA.l BossKit_Quake
  LDA.b #$35 : JSL Sound_SetSfx2PanLong
  LDA.b #$00 : JSR Kydreeok_SpawnHead
  LDA.b #$01 : JSR Kydreeok_SpawnHead

  JSR ApplyPalette

  ; Final Boss theme 1F. Song $1F only exists in the underworld song bank;
  ; with another bank loaded its pointer runs into other song data and the
  ; SPC driver crashes (then module $19 hangs at $008891 waiting for $BBAA).
  ; $0136 is nonzero once Underworld_LoadSongBankIfNeeded has loaded that
  ; bank. Entrance $7B (song $15) loads it; if not, keep the current song.
  LDA.w $0136 : BEQ .keep_song
    LDA #$08 : STA $012C ; UW $08 Final Battle
  .keep_song

  PLB
  RTL
}

; Y = a head slot. Carry set while it holds a live Kydreeok head. A dead
; head's slot can be reused by a fireball or an explosion.
Kydreeok_HeadAlive:
{
  LDA.w SprState, Y : BEQ .no
  LDA.w SprType, Y : CMP.b #Sprite_KydreeokHead : BNE .no
    SEC
    RTS
  .no
  CLC
  RTS
}

; A = subtype (0 = left, 1 = right). Spawns a head on its shoulder;
; its Prep starts the rise.
Kydreeok_SpawnHead:
{
  PHA
  LDA.b #Sprite_KydreeokHead
  JSL Sprite_SpawnDynamically : BPL .spawned
    PLA
    RTS
  .spawned
  PLA : STA.w SprSubtype, Y : BNE .right
    TYA : STA.w Offspring1_Id
    BRA .place
  .right
    TYA : STA.w Offspring2_Id
  .place
  PHX
  TYX
  JSR KydreeokHead_Anchor
  LDA.b $04 : STA.w SprX, X
  LDA.b $05 : STA.w SprXH, X
  LDA.b $06 : STA.w SprY, X
  LDA.b $07 : STA.w SprYH, X
  STZ.w SprYRound, X
  STZ.w SprXRound, X
  JSL Sprite_KydreeokHead_Prep ; Sprite_SpawnDynamically skips Prep: HP, SprBump
  PLX
  RTS
}

Sprite_Kydreeok_CheckIfDead:
{
  ; Already dying: Kydreeok_Dead owns SprTimerA.
  LDA.w SprAction, X : CMP.b #!Kyd_Dead : BEQ .not_dead
  ; The wounded body and the Healing beat: the fight is over.
  CMP.b #!Kyd_Wounded : BCS .not_dead
  LDY.w Offspring1_Id : JSR Kydreeok_HeadAlive : BCS .not_dead
  LDY.w Offspring2_Id : JSR Kydreeok_HeadAlive : BCS .not_dead

  LDA.w SprMiscD, X : CMP.b #$02 : BEQ .dead
    ; Phase two: new graphics, a faster body, both heads grow back.
    LDA.b #$02 : STA.w SprMiscD, X
    LDA.b #$0A : STA $36
    LDY.b #$01 : JSR ApplyKydreeokGraphics
    LDA.b #$20 : STA.l BossKit_Quake
    LDA.b #$35 : JSL Sound_SetSfx2PanLong
    LDA.b #$00 : JSR Kydreeok_SpawnHead
    LDA.b #$01 : JSR Kydreeok_SpawnHead
    RTS
  .dead
    ; Both stage 3 heads down: Kydreeok stops fighting and waits, wounded,
    ; for the Song of Healing (decisions.org "Kydreeok healing").
    STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
    ; Clear active slam quake and lingering fireballs so Song of Healing plays cleanly.
    LDA.b #$00 : STA.l BossKit_Quake
    REP #$20
    STZ.w $011A : STZ.w $011C
    SEP #$20
    PHX
    LDX.b #$0F
    .clear_fireballs
      LDA.w SprState, X : BEQ .next_fb
      LDA.w SprType, X : CMP.b #$55 : BNE .next_fb
        STZ.w SprState, X
      .next_fb
      DEX : BPL .clear_fireballs
    PLX
    ; SongFlag stays set until a consumer clears it: a song played before
    ; this frame (in the fight or in the field) must not count.
    STZ.b SongFlag
    LDA.b #!Kyd_Wounded : STA.w SprAction, X
    LDA.b #$F1 : STA $012C ; fade the music out: the silence is the cue
  .not_dead
  RTS
}

; A = new altitude. Raises or lowers the BG2 body by the change; the OAM
; parts and the head anchors follow SprHeight.
; Out: A = altitude, Z set on the ground.
Kydreeok_SetAltitude:
{
  STA.b $00
  SEC : SBC.w SprHeight, X
  REP #$20
  %BossKit_Sext16()
  CLC : ADC.w $0424 : STA.w $0424
  SEP #$20
  LDA.b $00 : STA.w SprHeight, X
  RTS
}

Sprite_Kydreeok_Main:
{
  %SpriteJumpTable(Kydreeok_Start,
                  Kydreeok_Stand,
                  Kydreeok_Walk,
                  Kydreeok_Roar,
                  Kydreeok_Swoop,
                  Kydreeok_Dead,
                  Kydreeok_Crouch,
                  Kydreeok_TakeOff,
                  Kydreeok_Glide,
                  Kydreeok_Dive,
                  Kydreeok_Wounded,
                  Kydreeok_Healing,
                  Kydreeok_Freed,
                  Kydreeok_Dissolve,
                  Kydreeok_Gone)

  ; -------------------------------------------------------
  ; 0x00
  Kydreeok_Start:
  {
    %StartOnFrame(0)
    %PlayAnimation(0, 2, 10)

    LDA.w SprMiscD, X : BNE .go
      LDY #$00
      JSR ApplyKydreeokGraphics
      JSR ApplyPalette
      LDA.b #$01 : STA.w SprMiscD, X
    .go

    JSL Sprite_PlayerCantPassThrough

    LDA.w SprTimerA,            X : BNE .continue
      LDA #$40 : STA.w SprTimerA, X
      %GotoAction(1)
    .continue

    RTS
  }

  ; -------------------------------------------------------
  ; 0x01 - stand still and ask the director for the next order
  ; (Kydreeok_TakeTurn). Head attacks start from there too.
  Kydreeok_Stand:
  {
    %StartOnFrame(0)
    %PlayAnimation(0, 2, 10)

    STZ.w SprYSpeed, X : STZ.w SprXSpeed, X
    JSL MoveBody
    JSR StopIfOutOfBounds

    LDA.w SprTimerA, X : BNE .wait
    JSL Kydreeok_TakeTurn : BEQ .wait
    DEC A : BNE .not_walk
      LDA.b #$A0 : STA.w SprTimerA, X ; give up on a blocked spot
      %GotoAction(!Kyd_Walk)
      RTS
    .not_walk
    DEC A : BNE .roar
      LDA.b #!Kyd_CrouchTime : STA.w SprTimerA, X
      %GotoAction(!Kyd_Crouch)
      RTS
    .roar
      LDA.b #$3C : STA.w SprTimerA, X
      %GotoAction(!Kyd_Roar)
    .wait
    RTS
  }

  ; -------------------------------------------------------
  ; 0x02 - walk 1 px a frame to the stage spot (Kydreeok_WalkStep)
  Kydreeok_Walk:
  {
    %StartOnFrame(0)
    %PlayAnimation(0, 2, 10)

    JSL Kydreeok_WalkStep : BCS .arrived
    LDA.w SprTimerA, X : BEQ .arrived
      JSR StopIfOutOfBounds
      JSL MoveBody
      JSL Sprite_CheckDamageFromPlayer
      JSL Sprite_CheckDamageToPlayer
      RTS
    .arrived
    STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
    LDA.l Kydreeok_Flags : AND.b #$FE : STA.l Kydreeok_Flags
    LDA.b #$08 : STA.w SprTimerA, X
    %GotoAction(!Kyd_Stand)
    RTS
  }

  ; -------------------------------------------------------
  ; 0x03 - stage change: beat the wings while the room shakes
  Kydreeok_Roar:
  {
    %StartOnFrame(0)
    %PlayAnimation(0, 2, 04)

    LDA.w SprTimerA, X : BNE .roaring
      %GotoAction(!Kyd_Stand)
    .roaring
    RTS
  }

  ; -------------------------------------------------------
  ; 0x05 - old explosion death. Unused since the Healing beat
  ; (!Kyd_Wounded); kept for isolation.
  Kydreeok_Dead:
  {
    LDA $1C : ORA.b #$01 : STA $1C ;turn on BG2 (Body)
    ; Flicker the body every other frame using the timer
    LDA.w SprTimerA, X : AND.b #$01 : BEQ .flicker
      LDA $1C : AND.b #$FE : STA $1C ;turn off BG2 (Body)
    .flicker

    ; Killed in the air: sink back to the ground.
    LDA.w SprHeight, X : BEQ .grounded
      SEC : SBC.b #$02 : BPL .sinking
        LDA.b #$00
      .sinking
      JSR Kydreeok_SetAltitude
    .grounded

    ; One explosion every 8 frames somewhere on the body.
    LDA.w SprTimerA, X : AND.b #$07 : BNE .no_space
    LDA.b #$00
    JSL Sprite_SpawnDynamically : BMI .no_space
      LDA.b #$0B : STA.w $0AAA
      LDA.b #$04 : STA.w SprState,Y
      LDA.b #$03 : STA.w SprNbrOAM,Y
      LDA.b #$0C : STA.w SprProps,Y
      JSL GetRandomInt : AND.b #$3F : SEC : SBC.b #$20 : STA.b $00
      JSL GetRandomInt : AND.b #$1F : SEC : SBC.b #$28 : STA.b $01
      LDA.b $00
      REP #$20
      %BossKit_Sext16()
      CLC : ADC.w SprCachedX
      SEP #$20
      STA.w SprX,Y : XBA : STA.w SprXH,Y
      LDA.b $01
      REP #$20
      %BossKit_Sext16()
      CLC : ADC.w SprCachedY
      SEP #$20
      STA.w SprY,Y : XBA : STA.w SprYH,Y
      LDA.b #$1F : STA.w SprTimerA,Y : STA.w $0D90,Y
      LDA.b #$02 : STA.w $0F20,Y
      LDA.b #$0C : JSL Sound_SetSfx2PanLong
    .no_space
    LDA.w SprTimerA, X : BNE .continue
      STZ.w $0422
      STZ.w $0424
      LDA $1C : AND.b #$FE : STA $1C ;dismiss the body (BG2) for good: Ganondorf reuses its VRAM
      LDA.b #!FinaleBeat_Frames : STA.w FinaleBeat ; Kydreeok is down: start the placeholder beat
      LDA.b #$00 : STA.l BossKit_Quake
      REP #$20
      STZ.w $011A : STZ.w $011C
      SEP #$20
      STZ.w SprState, X ; GG
    .continue
    RTS
  }

  ; -------------------------------------------------------
  ; 0x04 - Stage 3 enraged low-altitude cross-arena swoop charge:
  ; skims at altitude 16, aggressively cuts across the player's lane
  ; while alternating live heads fire 3 staggered aimed fireballs,
  ; then drops into Kydreeok_Dive for a brief punish opening.
  Kydreeok_Swoop:
  {
    %StartOnFrame(0)
    %PlayAnimation(0, 2, 04)

    ; Re-steer slightly mid-swoop so Link must stay mobile
    LDA.w SprTimerA, X : CMP.b #$22 : BNE .keep_vel
      LDA.b #$22 : JSL Sprite_ApplySpeedTowardsPlayer
    .keep_vel

    JSR StopIfOutOfBounds
    JSL MoveBody
    JSL Sprite_CheckDamageToPlayer

    ; Gentle 1 px skim bob around swoop altitude
    LDA.b $1A : LSR A : LSR A : AND.b #$01 : CLC : ADC.b #!Kydreeok_SwoopAltitude
    JSR Kydreeok_SetAltitude

    ; Staggered 3-fireball barrage from alternating live heads
    LDA.w SprTimerA, X
    CMP.b #$34 : BEQ .shoot
    CMP.b #$20 : BEQ .shoot
    CMP.b #$0C : BNE .no_shoot
    .shoot
      JSR Kydreeok_SwoopFireball
    .no_shoot

    LDA.w SprTimerA, X : BNE .swooping
      %GotoAction(9) ; Brief touchdown slam into punish window
    .swooping
    RTS
  }

  ; -------------------------------------------------------
  ; 0x06 - crouch with the wings down before take-off (rapid wing rattle telegraph)
  Kydreeok_Crouch:
  {
    LDA.b #$02 : STA.w SprFrame, X
    LDA.w SprTimerA, X : CMP.b #$10 : BCS .hold_crouch
      LDA.b $1A : AND.b #$02 : STA.w SprFrame, X ; Wing-spread launch telegraph
    .hold_crouch
    JSL MoveBody

    JSL Sprite_CheckDamageFromPlayer
    JSL Sprite_CheckDamageToPlayer

    LDA.w SprTimerA, X : BNE .crouching
      LDA.b #$13 : STA.w $012D ; SFX1.$13 Large boss wing swoosh
      %GotoAction(7)
    .crouching
    RTS
  }

  ; -------------------------------------------------------
  ; 0x07 - beat the wings and climb 2 px a frame (swoop vs high glide)
  Kydreeok_TakeOff:
  {
    %StartOnFrame(0)
    %PlayAnimation(0, 2, 03)
    JSL MoveBody

    LDA.w SprHeight, X : CLC : ADC.b #$02
    JSR Kydreeok_SetAltitude
    LDA.l Kydreeok_Flags : AND.b #$04 : BEQ .high_climb
      ; Low-altitude cross-arena swoop!
      LDA.w SprHeight, X : CMP.b #!Kydreeok_SwoopAltitude : BCC .climbing
        LDA.b #$44 : STA.w SprTimerA, X
        LDA.b #$22 : JSL Sprite_ApplySpeedTowardsPlayer
        %GotoAction(!Kyd_Swoop)
        RTS
    .high_climb
    LDA.w SprHeight, X : CMP.b #!Kydreeok_CruiseAltitude : BCC .climbing
      LDA.b #$68 : STA.w SprTimerA, X
      LDA $36 : CLC : ADC.b #$0A
      JSL Sprite_ApplySpeedTowardsPlayer
      %GotoAction(8)
    .climbing
    RTS
  }

  ; -------------------------------------------------------
  ; 0x08 - glide briskly after the player, re-aiming every 16 frames,
  ; then hover for !Kyd_DiveWarn frames while the shadow flashes.
  Kydreeok_Glide:
  {
    %StartOnFrame(0)
    %PlayAnimation(0, 2, 06)

    LDA.w SprTimerA, X : CMP.b #!Kyd_DiveWarn : BCS .chase
      STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
      BRA .no_aim
    .chase
    LDA.b $1A : AND.b #$0F : BNE .no_aim
      LDA $36 : CLC : ADC.b #$0A
      JSL Sprite_ApplySpeedTowardsPlayer
    .no_aim
    JSR StopIfOutOfBounds
    JSL MoveBody

    ; Bob 2 px around the cruise altitude.
    LDA.b $1A : LSR A : LSR A : LSR A : AND.b #$07 : TAY
    LDA.w .bob, Y : CLC : ADC.b #!Kydreeok_CruiseAltitude
    JSR Kydreeok_SetAltitude

    LDA.w SprTimerA, X : BNE .gliding
      LDA.b #$26 : JSL Sound_SetSfx3PanLong ; Dive drop screech cue
      %GotoAction(9)
    .gliding
    RTS

    .bob
      db 0, 1, 2, 1, 0, -1, -2, -1
  }

  ; -------------------------------------------------------
  ; 0x09 - fold the wings and drop 4 px a frame; high-altitude Stage 3
  ; dives unleash a 4-way shockwave fireball ring on impact before the
  ; stuck-head sword window.
  Kydreeok_Dive:
  {
    LDA.b #$02 : STA.w SprFrame, X
    JSR StopIfOutOfBounds
    JSL MoveBody

    LDA.w SprHeight, X : SEC : SBC.b #$04 : BPL .falling
      LDA.b #$00
    .falling
    JSR Kydreeok_SetAltitude : BNE .airborne
      STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
      LDA.b #$18 : STA.l BossKit_Quake
      LDA.b #$0C : JSL Sound_SetSfx2PanLong
      JSL Sprite_CheckDamageToPlayer
      ; Full high-altitude dive unleashes a 4-way diagonal shockwave ring!
      LDA.l Kydreeok_Flags : AND.b #$04 : BNE .clear_swoop
        JSR Kydreeok_LandedRing
      .clear_swoop
      LDA.l Kydreeok_Flags : AND.b #$FB : STA.l Kydreeok_Flags
      ; Both heads slam onto the floor: the sword window.
      JSL Kydreeok_Landed
      LDA.b #!Kyd_SlamTime : STA.w SprTimerA, X
      %GotoAction(!Kyd_Stand)
    .airborne
    RTS
  }

  ; -------------------------------------------------------
  ; 0x0A - both heads are down. Killed in the air, the body first sinks
  ; to the floor. It stays still and harmless and dims for a moment
  ; every second until the Song of Healing is played. Other songs keep
  ; their normal effects and are left alone.
  Kydreeok_Wounded:
  {
    JSL Sprite_PlayerCantPassThrough
    LDA $1C : ORA.b #$01 : STA $1C ; body (BG2) on
    LDA.b $1A : AND.b #$38 : BNE .shown
      LDA $1A : AND.b #$02 : BEQ .shown
        LDA $1C : AND.b #$FE : STA $1C
    .shown

    LDA.w SprHeight, X : BEQ .grounded
      SEC : SBC.b #$02 : BPL .sinking
        LDA.b #$00
      .sinking
      JSR Kydreeok_SetAltitude
      RTS
    .grounded

    LDA.b SongFlag : CMP.b #$01 : BNE .no_song
      STZ.b SongFlag
      LDA.b #$80 : STA.w SprTimerA, X
      %GotoAction(!Kyd_Healing)
    .no_song
    RTS
  }

  ; -------------------------------------------------------
  ; 0x0B - the song lands: it washes the dragon white, then its own
  ; colors come back. The body stays for Kydrog's first line.
  Kydreeok_Healing:
  {
    LDA $1C : ORA.b #$01 : STA $1C
    LDA.b $1A : AND.b #$03 : BNE .no_step
      LDA.w SprTimerA, X : CMP.b #$40 : LDA.b #$00 : ROL A ; 1 = toward white
      JSL Kydreeok_FinalePal
    .no_step

    LDA.w SprTimerA, X : BNE .continue
      JSR ApplyPalette ; exact colors under the message
      ; BossKit_FrameEnd stops with the body: end a running quake here.
      LDA.b #$00 : STA.l BossKit_Quake
      REP #$20
      STZ.w $011A : STZ.w $011C
      SEP #$20
if defined("CUTSCENE_DIRECTOR_DEFINED")
      PHX : PHY
      LDA.b #$00 : LDX.b #$10 : LDY.b #$9F ; cyan-white Song of Healing wash
      JSL CsDir_TriggerFx|$800000
      LDA.b #!CsEmote_Sparkle : LDY.b #$30 : LDX.b #!CsSlot_Link
      JSL CsDir_SpawnEmote|$800000
      PLY : PLX
endif
      %ShowUnconditionalMessage($20F)
      %GotoAction(!Kyd_Freed)
    .continue
    RTS
  }

  ; -------------------------------------------------------
  ; 0x0C - runs once the first message box closes: start the dissolve.
  Kydreeok_Freed:
  {
    LDA.b #$50 : STA.w SprTimerA, X
    %GotoAction(!Kyd_Dissolve)
    RTS
  }

  ; -------------------------------------------------------
  ; 0x0D - the freed dragon fades to white, blinks out, and Kydrog
  ; speaks his second line over the empty room.
  Kydreeok_Dissolve:
  {
    LDA $1C : ORA.b #$01 : STA $1C
    LDA.w SprTimerA, X : CMP.b #$10 : BCS .shown
      AND.b #$01 : BEQ .shown
        LDA $1C : AND.b #$FE : STA $1C
    .shown
    LDA.b $1A : AND.b #$03 : BNE .no_step
      LDA.b #$01 : JSL Kydreeok_FinalePal
    .no_step

    LDA.w SprTimerA, X : BNE .continue
      LDA $1C : AND.b #$FE : STA $1C ;dismiss the body (BG2) for good: Ganondorf reuses its VRAM
      REP #$20
      STZ.w $0422
      STZ.w $0424
      SEP #$20
if defined("CUTSCENE_DIRECTOR_DEFINED")
      PHX : PHY
      LDA.b #$0C : LDX.b #$14 : LDY.b #$7F ; warm gold farewell pulse + subtle tremor
      JSL CsDir_TriggerFx|$800000
      LDA.b #!CsEmote_Note : LDY.b #$28 : LDX.b #!CsSlot_Link
      JSL CsDir_SpawnEmote|$800000
      PLY : PLX
endif
      %ShowUnconditionalMessage($210)
      %GotoAction(!Kyd_Gone)
    .continue
    RTS
  }

  ; -------------------------------------------------------
  ; 0x0E - second box closed: hand over to Ganondorf_DoorGate. Its beat
  ; rumbles the room for the last $40 frames before he appears.
  Kydreeok_Gone:
  {
    JSR ApplyPartPalette ; sprite palette 4 back from white
    LDA.b #$60 : STA.w FinaleBeat
    JSR Kydreeok_SaveKill ; kill flag (QUEUE205)
    JSR Kydreeok_OpenPlate
    JSR Kydreeok_PostHealRestBeat
    STZ.w SprState, X
    RTS
  }

}


; Fires one aimed fireball from alternating live heads during Kydreeok_Swoop.
; M=8 X=8; preserves X (body slot).
Kydreeok_SwoopFireball:
{
  LDA.l Kydreeok_NextHead : EOR.b #$01 : STA.l Kydreeok_NextHead
  BNE .try_right
    LDY.w Offspring1_Id : JSR Kydreeok_HeadAlive : BCS .fire
    LDY.w Offspring2_Id : JSR Kydreeok_HeadAlive : BCS .fire
    RTS
  .try_right
    LDY.w Offspring2_Id : JSR Kydreeok_HeadAlive : BCS .fire
    LDY.w Offspring1_Id : JSR Kydreeok_HeadAlive : BCS .fire
    RTS
  .fire
  LDA.w SprX, Y : STA.b $00
  LDA.w SprXH, Y : STA.b $01
  LDA.w SprY, Y : STA.b $02
  LDA.w SprYH, Y : STA.b $03
  LDA.w SprHeight, Y : STA.b $04
  JSL Sprite_SpawnFireball : BMI .done
    LDA.w SprDefl, Y : ORA.b #$08 : STA.w SprDefl, Y
    LDA.b #$04 : STA.w SprBump, Y
    PHX
    TYX
    LDA.b #$28 : JSL Sprite_ProjectSpeedTowardsPlayer
    LDA.b $01 : STA.w SprXSpeed, X
    LDA.b $00 : STA.w SprYSpeed, X
    PLX
    LDA.b #$0E : JSL Sound_SetSfx2PanLong
  .done
  RTS
}

; Stage 3 Dive impact: spawns a 4-way diagonal shockwave fireball ring.
; M=8 X=8; preserves X (body slot).
Kydreeok_LandedRing:
{
  LDA.l BossDir_Stage : CMP.b #$03 : BNE .exit
  LDA.b #$03 : STA.w $0FB5
  .ring_loop
    LDA.w SprX, X : STA.b $00
    LDA.w SprXH, X : STA.b $01
    LDA.w SprY, X : STA.b $02
    LDA.w SprYH, X : STA.b $03
    STZ.b $04
    JSL Sprite_SpawnFireball : BMI .next
      LDA.w SprDefl, Y : ORA.b #$08 : STA.w SprDefl, Y
      LDA.b #$04 : STA.w SprBump, Y
      PHX
      LDX.w $0FB5
      LDA.w .vx, X : STA.w SprXSpeed, Y
      LDA.w .vy, X : STA.w SprYSpeed, Y
      PLX
    .next
    DEC.w $0FB5
    BPL .ring_loop
  .exit
  RTS

  .vx : db  22, -22,  22, -22
  .vy : db  22,  22, -22, -22
}

; Kydreeok chamber (room $02): after the Song of Healing a 2x2 floor plate
; falls away south of the arena centre (room-local x $170-$18F, y $A0-$BF).
; Room $02's holewarp drops Link into room $00 at the same local X/Y, on
; floor clear of the torches and of Ganondorf's spawn ($170,$80). FinaleBeat
; is already set; it counts down in room $00 (Ganondorf_DoorGate).
; Garnish $03 places the pit at stored Y - $10. M=8 X=8; X = Kydreeok slot.
Kydreeok_OpenPlate:
{
  LDY.b #$03
  .tile
    PHY
    LDA.w .dx, Y : STA.b $04
    LDA.b $23 : AND.b #$FE : ORA.b #$01 : STA.b $05
    LDA.w .dy, Y : CLC : ADC.b #$10 : STA.b $06
    LDA.b $21 : AND.b #$FE : STA.b $07
    LDA.b #$1F : STA.b $08 ; garnish timer: the pit is placed at $1E
    LDA.b #$04 : STA.b $09 ; cap: the four plate tiles
    LDA.b #$03 : JSL BossKit_SpawnFx
    PLY
  DEY : BPL .tile
  LDA.b #$1F : STA.w $012E ; SFX2 $1F, vanilla falling tile
  RTS

  .dx : db $70, $80, $70, $80
  .dy : db $A0, $A0, $B0, $B0
}

; Post-Song-of-Healing rest beat (Kydreeok_Gone):
; Refills Link's hearts to max ($7EF36D = $7EF36C) and magic to full ($7EF36E = #$80),
; plays refill chime (SFX2.$0F), arms the volatile Finale continue checkpoint
; (FinaleContinueCheckpoint = #$A5), and spawns 2 healing fairies (Sprite $E3) gently
; left/right of Link (safe if all sprite slots are full).
; In: M=8 X=8, X = Kydreeok slot. Preserves X.
Kydreeok_PostHealRestBeat:
{
  LDA.l MaxHealth : STA.l CurrentHealth
  LDA.b #$80 : STA.l MagicPower
  LDA.b #$0F : STA.l SFX2
if !DISABLE_OVERWORLD == 0
  LDA.b #!FinaleContinue_Magic : STA.l FinaleContinueCheckpoint
endif
  LDA.b #$00 : JSR Kydreeok_SpawnRestFairy ; left of Link (-24px)
  LDA.b #$01 : JSR Kydreeok_SpawnRestFairy ; right of Link (+24px)
  RTS
}

; In: A = 0 (left fairy, -$18) or 1 (right fairy, +$18). Preserves X.
Kydreeok_SpawnRestFairy:
{
  PHA
  LDA.b #$E3
  JSL Sprite_SpawnDynamically : BPL .spawned
    PLA
    RTS
  .spawned
  PLA : PHA
  REP #$20
  AND.w #$0001 : BNE .right
    LDA.b $22 : SEC : SBC.w #$0018
    BRA .store_x
  .right
    LDA.b $22 : CLC : ADC.w #$0018
  .store_x
  SEP #$20
  STA.w SprX, Y : XBA : STA.w SprXH, Y
  REP #$20
  LDA.b $20 : SEC : SBC.w #$0008
  SEP #$20
  STA.w SprY, Y : XBA : STA.w SprYH, Y
  LDA.b $EE : STA.w SprFloor, Y
  LDA.b #$0C : STA.w SprHeight, Y
  LDA.b #$18 : STA.w SprTimerE, Y ; 24-frame grace before Fairy_Prancing auto-absorb
  PLA
  STA.w SprFrame, Y               ; alternating wing flap phase (0/1)
  EOR.b #$01 : STA.w SprMiscC, Y  ; matching SpritePrep_Fairy
  RTS
}

; Kill flag (QUEUE205). Same convention as the other custom bosses
; (Core/sprite_macros.asm SetBossDefeated, BossPrep_DefeatedRemnant): the
; room's boss bit, live in $0403 bit 7 and saved in the room word at
; $7EF000 + room*2, bit 11 (high byte bit 3; Core/ram.asm "Room flag
; data"). Native room exit copies $0403 to the room word; Save and Quit
; in the room does not, so write both (as d4_pressure_warden.asm).
; M=8 X=8; keeps X.
Kydreeok_SaveKill:
{
  %SetBossDefeated()
  PHX
  REP #$30
  LDA.b $A0 : ASL A : TAX
  SEP #$20
  LDA.l $7EF001, X : ORA.b #$08 : STA.l $7EF001, X
  SEP #$10
  PLX
  RTS
}

; Saved-kill remnant (Sprite_Kydreeok_Prep), every frame from
; Sprite_Kydreeok_Long; DBR set, M=8 X=8, X = slot. The room load turns
; the body layer ($1C bit 0) back on after Prep: keep it off, as
; Kydreeok_Gone left it. Once the load and the entry shutter are done,
; reopen the plate; BossDefeated_Remnant (Core/sprite_functions.asm)
; reopens the shutters and frees the slot.
Kydreeok_Remnant:
{
  LDA.b $1C : AND.b #$FE : STA.b $1C
  LDA.b $10 : CMP.b #$07 : BNE .wait
  LDA.b $11 : BNE .wait
if !DISABLE_OVERWORLD == 0
    LDA.b #!FinaleContinue_Magic : STA.l FinaleContinueCheckpoint
endif
    JSR Kydreeok_OpenPlate
    JSL BossDefeated_Remnant
  .wait
  RTS
}

; =========================================================
; Originally from Trinexx_MoveBody $1DB2E5
; Also used by Manhandla (manhandla.asm).

MoveBody:
{
  ; Handle the shell bg movement
  ; Trinexx_MoveBody
  LDA.w SprX, X : PHA
  LDA.w SprY, X : PHA

  JSL Sprite_Move

  PLA
  LDY.b #$00 : SEC : SBC.w SprY, X : STA.w $0310
  BPL .pos_y_low
  DEY

  .pos_y_low
  STY.w $0311

  ; -----------------------------------------------------

  PLA
  LDY.b #$00 : SEC : SBC.w SprX, X : STA.w $0312
  BPL .pos_x_low

  DEY

  .pos_x_low
  STY.w $0313

  ; -----------------------------------------------------

  LDA.b #$01 : STA.w $0428

  LDA.w SprY, X : SEC : SBC.b #$0C : STA.w SprMiscB, X

  LDA.w $0B08 : SEC : SBC.w SprX, X
                CLC : ADC.b #$02
                CMP.b #$04 : BCS .not_at_target

  LDA.w $0B09 : SEC : SBC.w SprY, X
                CLC : ADC.b #$02
                CMP.b #$04 : BCS .not_at_target

  .adjust_phase ; Unused?
  LDA.b #$30 : STA.w SprTimerA, X

  .not_at_target
  ; LayerEffect_Trinexx $0AFEF0
  REP   #$20
  LDA.w $0422 : CLC : ADC.w $0312 : STA.w $0422
  LDA.w $0424 : CLC : ADC.w $0310 : STA.w $0424
  STZ.w $0312 : STZ.w $0310
  SEP   #$20

  RTL
}

; =========================================================

; Keep the body inside the arena: drop the speed that would carry it past
; an edge; at the bottom edge turn it back up.
StopIfOutOfBounds:
{
  REP #$20
  LDA.w SprCachedX
  AND.w #$01FF ; room-local: the chamber is room $02
  CMP.w #$0118
  SEP #$20
  BCS .not_left
    LDA.w SprXSpeed, X : BPL .not_left
      STZ.w SprXSpeed, X : STZ.w SprXRound, X
  .not_left

  REP #$20
  LDA.w SprCachedX
  AND.w #$01FF ; room-local: the chamber is room $02
  CMP.w #$01D8
  SEP #$20
  BCC .not_right
    LDA.w SprXSpeed, X : BMI .not_right
      STZ.w SprXSpeed, X : STZ.w SprXRound, X
  .not_right

  REP #$20
  LDA.w SprCachedY
  AND.w #$01FF ; room-local: the chamber is room $02
  CMP.w #$0060 ; the raised heads stay on screen
  SEP #$20
  BCS .not_up
    LDA.w SprYSpeed, X : BPL .not_up
      STZ.w SprYSpeed, X : STZ.w SprYRound, X
  .not_up

  REP #$20
  LDA.w SprCachedY
  AND.w #$01FF ; room-local: the chamber is room $02
  CMP.w #$00D0
  SEP #$20
  BCC .not_down
    LDA.w SprYSpeed, X : BMI .not_down
      LDA.b #-10 : STA.w SprYSpeed, X
      STZ.w SprYRound, X
  .not_down
  RTS
}

; =========================================================
; Fairy revive (BossReinject, set by BossReinject_Set in ganondorf.asm): the game over
; module reloads sprite sheets over VRAM $5000 and restores the BG palettes, so the
; body goes missing. Re-inject graphics only; HP, stage, heads and timers are untouched.

Kydreeok_Reinject:
{
  STZ.w BossReinject
  LDY.b #$00
  LDA.w SprMiscD, X : CMP.b #$02 : BNE .sheet
    LDY.b #$01 ; phase 2 sheet
  .sheet
  JSR ApplyKydreeokGraphics
  JSR ApplyPalette
  ; The game over restore also rewrites the fade target, so copy it there too.
  PHX
  REP #$20
  LDX.b #$0C
  .copy
    LDA.l $7EC5E2, X : STA.l $7EC3E2, X
    DEX : DEX : BPL .copy
  SEP #$30
  PLX
  LDA.w SprAction, X : CMP.b #!Kyd_Dead : BEQ .dead ; the dying body manages BG2 itself
  CMP.b #!Kyd_Wounded : BCS .dead ; so do the wounded and healing bodies; after that it is gone
    LDA.b $1C : ORA.b #$01 : STA.b $1C
  .dead
  RTS
}

; =========================================================

ApplyPalette:
{
  REP #$20 ;Set A in 16bit mode

  ;note, this uses adresses like 7EC300 and not 7EC500 because the game
  ;will fade the colors into 7EC500 based on the colors found in 7EC300

  LDA #$7FFF : STA $7EC5E2 ;BG2
  LDA #$319B : STA $7EC5E4
  LDA #$15B6 : STA $7EC5E6
  LDA #$369E : STA $7EC5E8
  LDA #$14A5 : STA $7EC5EA
  LDA #$7E56 : STA $7EC5EC
  LDA #$65CA : STA $7EC5EE
  ; LDA #$14A5 : STA $7EC5F0
  ; LDA #$7E56 : STA $7EC5F2
  ; LDA #$65CA : STA $7EC5F4

  INC $15

  SEP #$20 ;Set A in 8bit mode

  ; Wings, legs and heads (sprite palette 4): the room loads the Dark World
  ; row there when entered from a Dark World area, which turns them green.
  JSR ApplyPartPalette

  RTS
}

; Sprite palette 4 colors 1-7, main and fade buffers, Light World row.
ApplyPartPalette:
{
  PHX
  REP #$20
  LDX.b #$0C
  .color
    LDA.l .colors, X
    STA.l $7EC682, X
    STA.l $7EC482, X
    DEX : DEX : BPL .color
  SEP #$20
  LDA.b #$01 : STA.b $15
  PLX
  RTS

  .colors
  dw $7FFF, $319B, $1596, $369E, $14A5, $7E56, $65CA
}

ApplyEndPalette:
{
  REP #$20 ;Set A in 16bit mode

  ;note, this uses adresses like 7EC300 and not 7EC500 because the game
  ;will fade the colors into 7EC500 based on the colors found in 7EC300

  LDA #$1084 : STA $7EC5E2 ;BG2
  LDA #$210D : STA $7EC5E4
  LDA #$3191 : STA $7EC5E6
  LDA #$4E78 : STA $7EC5E8
  LDA #$14A5 : STA $7EC5EA
  LDA #$7E56 : STA $7EC5EC
  LDA #$65CA : STA $7EC5EE
  ; LDA #$14A5 : STA $7EC5F0
  ; LDA #$7E56 : STA $7EC5F2
  ; LDA #$65CA : STA $7EC5F4

  INC $15

  SEP #$20 ;Set A in 8bit mode

  RTS
}

; =========================================================

Sprite_Kydreeok_Draw:
{
  JSL Sprite_PrepOamCoord
  JSR Kydreeok_DrawShadow

  ; Wings and legs: 8 entries (32 bytes) in region E, under the heads.
  LDA.b #$20
  JSL OAM_AllocateFromRegionE

  LDA $0DC0, X : CLC : ADC $0D90, X : TAY;Animation Frame
  LDA .start_index, Y : STA $06

  PHX
  LDX   .nbr_of_tiles, Y ;amount of tiles -1
  LDY.b #$00
  .next_tile

  PHX ; Save current Tile Index?
  TXA : CLC : ADC $06 ; Add Animation Index Offset

  PHA ; Keep the value with animation index offset?

  ASL A : TAX

  REP #$20

  LDA $00 : CLC : ADC .x_offsets, X : STA ($90), Y
  AND.w #$0100 : STA $0E
  INY
  LDA $02 : CLC : ADC .y_offsets, X : STA ($90), Y
  CLC   : ADC #$0010 : CMP.w #$0100
  SEP   #$20
  BCC   .on_screen_y

  LDA.b #$F0 : STA ($90), Y ;Put the sprite out of the way
  STA   $0E
  .on_screen_y

  PLX ; Pullback Animation Index Offset (without the *2 not 16bit anymore)
  INY
  LDA .chr, X : STA ($90), Y
  INY
  LDA .properties, X : STA ($90), Y

  PHY
  TYA : LSR #2 : TAY
  LDA.b #$02 : ORA $0F : STA ($92), Y ; store size in oam buffer
  PLY : INY
  PLX : DEX : BPL .next_tile

  PLX

  RTS

  .start_index
    db $00, $08, $10
  .nbr_of_tiles
    db 7, 7, 7
  .x_offsets
    dw -20, -20, 20, 20, -16, -16, 16, 16
    dw -20, -36, 20, 36, -16, -16, 16, 16
    dw -20, -20, 20, 20, -16, -16, 16, 16
  .y_offsets
    dw -52, -36, -52, -36, -8, 8, -8, 8
    dw -36, -36, -36, -36, -6, 10, -8, 8
    dw -36, -20, -36, -20, -8, 8, -6, 10
  .chr
    db $CE, $EE, $CE, $EE, $00, $20, $00, $20
    db $0E, $0C, $0E, $0C, $00, $20, $00, $20
    db $CC, $EC, $CC, $EC, $00, $20, $00, $20
  .properties
    db $39, $39, $79, $79, $39, $39, $79, $79
    db $39, $39, $79, $79, $39, $39, $79, $79
    db $39, $39, $79, $79, $39, $39, $79, $79
}

; Ground shadow while airborne: 3 overlapping vanilla big-shadow tiles
; ($6C, as SpriteDraw_BigShadow) in the body's region A entries.
; In: $00/$02 from Sprite_PrepOamCoord (raised by the altitude). Keeps them.
Kydreeok_DrawShadow:
{
  LDA.w SprHeight, X : BEQ .hide
  ; Dive warning: the shadow flashes while the body hovers.
  LDA.w SprAction, X : CMP.b #!Kyd_Glide : BNE .airborne
  LDA.w SprTimerA, X : CMP.b #!Kyd_DiveWarn : BCS .airborne
  LDA.b $1A : AND.b #$04 : BEQ .airborne
  .hide
    LDA.b #$F0
    LDY.b #$01 : STA ($90), Y
    LDY.b #$05 : STA ($90), Y
    LDY.b #$09 : STA ($90), Y
    RTS
  .airborne
  LDA.w SprHeight, X
  REP #$20
  AND.w #$00FF : CLC : ADC.b $02 : CLC : ADC.w #$000C : STA.b $0C
  SEP #$20

  PHX
  LDX.b #$02
  LDY.b #$00
  .tile
    LDA.w .offset_x, X
    REP #$20
    %BossKit_Sext16()
    CLC : ADC.b $00 : STA ($90), Y
    AND.w #$0100 : STA.b $0E
    INY
    LDA.b $0C : STA ($90), Y
    CLC : ADC.w #$0010 : CMP.w #$0100
    SEP #$20
    BCC .on_screen
      LDA.b #$F0 : STA ($90), Y
    .on_screen
    INY : LDA.b #$6C : STA ($90), Y
    INY : LDA.b #$28 : STA ($90), Y
    PHY
    TYA : LSR A : LSR A : TAY
    LDA.b $0F : ORA.b #$02 : STA ($92), Y
    PLY : INY
  DEX : BPL .tile
  PLX
  RTS

  .offset_x
    db -12, 0, 12
}

ApplyKydreeokGraphics:
{
  PHX
  REP #$20               ; A = 16, XY = 8
  LDX #$80 : STX $2100   ; turn the screen off (required)
  LDX #$80 : STX $2115   ; Set the video port register every time we write it increase by 1
  LDA #$5000 : STA $2116 ; Destination of the DMA $5800 in vram <- this need to be divided by 2
  LDA #$1801 : STA $4300 ; DMA Transfer Mode and destination register
                          ; "001 => 2 registers write once (2 bytes: p, p+1)"
  CPY #$01 : BEQ .phase2
    LDA.w #KydreeokGraphics : STA $4302
    LDX.b #KydreeokGraphics>>16 : STX $4304
    JMP .continue
  .phase2
  LDA.w #KydreeokPhase2Graphics : STA $4302
  LDX.b #KydreeokPhase2Graphics>>16 : STX $4304
  .continue
  LDA   #$2000 : STA $4305                ; Size of the transfer 4 sheets of $800 each
  LDX   #$01 : STX $420B                  ; Do the DMA
  SEP #$30
  LDA.b $13 : STA.w $2100                 ; Restore mirrored INIDISP ($13)
  PLX
  RTS
}

; Relocated from Bank $32 sprite code stream to dedicated Bank $57 asset slot
; (DMA-only via ApplyKydreeokGraphics; keeps >>16 == $57 shared, saves 16,384 B in Bank $32).
pushpc
org $578000
KydreeokGraphics_DataStart:
KydreeokGraphics:
  incbin kydreeok.bin

KydreeokPhase2Graphics:
  incbin kydreeok_phase2.bin
KydreeokGraphics_DataEnd:
assert pc() <= $57C000, "KydreeokGraphics overflowed $578000-$57BFFF"
pullpc

; =========================================================
; Kydreeok turn code (bank $3A, JSL). The pacing sheet is in AFS
; scratchpad/handoffs/kydreeok_stages_2026-10-19/PLAN.md.
; DBR stays $32 (WRAM mirror), so .w sprite RAM works; the tables here
; are read with .l. X = the calling sprite; X is kept.

pushpc
org $3AAA00

; Knob values by stage: rows are knobs (see !KydKnob_*), columns are
; stages 1, 2, 3. Frames. Tighter endgame cadence with sharp punish windows.
Kydreeok_KnobTable:
  db  34,  28,  24 ; 0 bite telegraph
  db  34,  32,  28 ; 1 breath / sweep telegraph
  db  24,  20,  18 ; 2 fireball telegraph
  db  56,  48,  36 ; 3 stuck after a bite
  db  64,  54,  40 ; 4 pant after a breath / sweep
  db  48,  44,  36 ; 5 knocked down by a shot
  db  44,  34,  24 ; 6 rest after a turn
  db 120,  90,  70 ; 7 same-attack cooldown

; Stage patterns (!KydTurn_*), repeated in order across 3 escalating phases:
;   Stage 1 (4): Alternating Bite, Aimed Spit, Bite, Breath
;   Stage 2 (4): Sweeping Arc Breath, Stomp Move, Lunge Bite, 3-Ball Spread
;   Stage 3 (6): Dual Cross-Breath, Bite, Enraged Swoop, 3-Ball Spread, Dive+Ring, Dual Cross-Breath
Kydreeok_PatternStart:
  db 0, 4, 8
Kydreeok_PatternLen:
  db 4, 4, 6
Kydreeok_Pattern:
  db !KydTurn_Bite, !KydTurn_Spit, !KydTurn_Bite, !KydTurn_Breath
  db !KydTurn_Sweep, !KydTurn_Move, !KydTurn_Bite, !KydTurn_Spit
  db !KydTurn_DualBreath, !KydTurn_Bite, !KydTurn_Swoop
  db !KydTurn_Spit, !KydTurn_Fly, !KydTurn_DualBreath

; Head action that starts each head cooldown slot (0=Bite, 1=Breath, 2=Spit, 3=Sweep).
Kydreeok_HeadAction:
  db !KydHead_Bite, !KydHead_Breath, !KydHead_Spit, !KydHead_Sweep

; Stage 2 spots: X offset from home for Kydreeok_Spot 0-3.
Kydreeok_SpotX:
  db 0, 52, 0, -52

; Y = a slot. Carry set while it holds a live Kydreeok head. A dying
; head (SprState 6, the death poof) counts as lost, so the next stage
; starts with the poof.
KydDir_HeadAlive:
{
  LDA.w SprState, Y : BEQ .no
  CMP.b #$06 : BEQ .no
  LDA.w SprType, Y : CMP.b #Sprite_KydreeokHead : BNE .no
    SEC
    RTS
  .no
  CLC
  RTS
}

; A = head subtype (Z set for the left head). Out: Y = its slot.
KydDir_HeadSlot:
{
  BNE .right
    LDY.w Offspring1_Id
    RTS
  .right
  LDY.w Offspring2_Id
  RTS
}

; Out: X = BossDir_Stage - 1 (stage 0 counts as stage 1).
KydDir_StageIndex:
{
  LDA.l BossDir_Stage : BEQ .first
    DEC A
  .first
  TAX
  RTS
}

; Out: A = the turn code at the current pattern step.
KydDir_TurnCode:
{
  PHX
  JSR KydDir_StageIndex
  LDA.l Kydreeok_PatternStart, X : CLC : ADC.l BossDir_Turn : TAX
  LDA.l Kydreeok_Pattern, X
  PLX
  RTS
}

; Advance the pattern step, wrapping at the stage's length.
KydDir_NextTurn:
{
  PHX
  JSR KydDir_StageIndex
  LDA.l BossDir_Turn : INC A : CMP.l Kydreeok_PatternLen, X : BCC .keep
    LDA.b #$00
  .keep
  STA.l BossDir_Turn
  PLX
  RTS
}

; A = frames. The rest becomes at least A.
KydDir_RaiseRest:
{
  CMP.l BossDir_Rest : BCC .keep
    STA.l BossDir_Rest
  .keep
  RTS
}

; Out: A bit 0 = the left head lives, bit 1 = the right head lives.
Kydreeok_AliveBits:
{
  PHY
  LDA.b #$00 : PHA
  LDY.w Offspring1_Id : JSR KydDir_HeadAlive : BCC .left_dead
    LDA.b #$01 : STA $01, S
  .left_dead
  LDY.w Offspring2_Id : JSR KydDir_HeadAlive : BCC .right_dead
    LDA $01, S : ORA.b #$02 : STA $01, S
  .right_dead
  PLA
  PLY
  ORA.b #$00
  RTL
}

; X = the body. Out: A = the stage: 3 in the dragon form, else 1 with
; both heads, 2 with one.
Kydreeok_CurrentStage:
{
  LDA.w SprMiscD, X : CMP.b #$02 : BNE .heads
    LDA.b #$03
    RTL
  .heads
  JSL Kydreeok_AliveBits : CMP.b #$03 : BNE .one_head
    LDA.b #$01
    RTL
  .one_head
  LDA.b #$02
  RTL
}

; A = knob (!KydKnob_* or a head turn code). Out: A = its value in the
; current stage. Keeps X and Y.
Kydreeok_Knob:
{
  PHX
  PHA
  ASL A : CLC : ADC $01, S : STA $01, S ; knob * 3
  JSR KydDir_StageIndex
  TXA : CLC : ADC $01, S : TAX
  PLA
  LDA.l Kydreeok_KnobTable, X
  PLX
  RTL
}

; The director, from Kydreeok_Stand. X = the body.
; Out: A = an order (!KydOrder_*), Z set for none.
Kydreeok_TakeTurn:
{
  ; A token held by a head that died or went back to idle is lost.
  LDA.l BossDir_Token : CMP.b #$FF : BEQ .token_ok
    TAY
    JSR KydDir_HeadAlive : BCC .lost
    LDA.w SprAction, Y : CMP.b #!KydHead_Bite : BCS .token_ok
    .lost
      LDA.b #36 : STA.b $01
      JSL BossDirector_Free
  .token_ok

  ; A new stage: roar, quake, a pause, then walk to the stage's spot.
  JSL Kydreeok_CurrentStage
  CMP.l BossDir_Stage : BEQ .same_stage
    PHA
    LDA.l BossDir_Stage : STA.b $00
    PLA : STA.l BossDir_Stage
    LDA.b #$00 : STA.l BossDir_Turn : STA.l Kydreeok_Spot
    LDA.l Kydreeok_Flags : AND.b #$F8 : ORA.b #$01 : STA.l Kydreeok_Flags
    LDA.b $00 : BNE .roar
      ; The fight starts: crisp intro pause, no roar.
      LDA.b #40 : JSR KydDir_RaiseRest
      LDA.b #!KydOrder_None
      RTL
    .roar
    LDA.b #75
    LDY.w SprMiscD, X : CPY.b #$02 : BNE .rest_set
      LDA.b #105
    .rest_set
    JSR KydDir_RaiseRest
    LDA.b #$20 : STA.l BossKit_Quake
    LDA.b #$35 : JSL Sound_SetSfx2PanLong
    LDA.b #!KydOrder_Roar
    RTL
  .same_stage

  ; Someone is mid-turn.
  LDA.l BossDir_Token : CMP.b #$FF : BEQ .free
    LDA.b #!KydOrder_None
    RTL
  .free

  ; Walk to the spot first (after a stage change or a landing). Moves
  ; happen during the rest, with a stomp.
  LDA.l Kydreeok_Flags : AND.b #$01 : BNE .walk
  JSR KydDir_TurnCode
  CMP.b #!KydTurn_Move : BNE .attack
    LDA.l Kydreeok_Spot : INC A : AND.b #$03 : STA.l Kydreeok_Spot
    JSR KydDir_NextTurn
    LDA.l Kydreeok_Flags : ORA.b #$01 : STA.l Kydreeok_Flags
  .walk
    LDA.b #$06 : STA.l BossKit_Quake
    LDA.b #!KydOrder_Walk
    RTL
  .attack

  ; Attacks wait for the rest, the hit grace and the frame budget.
  PHA
  JSL BossDirector_Ready : BCS .ready
    PLA
    LDA.b #!KydOrder_None
    RTL
  .ready
  PLA
  CMP.b #!KydTurn_Fly : BEQ .do_fly
  CMP.b #!KydTurn_Swoop : BEQ .do_swoop
  CMP.b #!KydTurn_DualBreath : BNE .head_turn
    ; Stage 3 Dual-Head Synchronized Crossing Breath (requires both heads alive & idle)
    JSL Kydreeok_AliveBits : CMP.b #$03 : BNE .dual_fallback
      LDY.w Offspring1_Id : LDA.w SprAction, Y : CMP.b #!KydHead_Idle : BNE .dual_wait
      LDY.w Offspring2_Id : LDA.w SprAction, Y : CMP.b #!KydHead_Idle : BNE .dual_wait
      LDA.b #$06 : JSL BossDirector_CoolLeft : BNE .dual_wait
      ; Primary left head takes token; right head runs in sync!
      LDA.w Offspring1_Id : JSL BossDirector_Take
      LDA.b #!KydTurn_Breath : JSL Kydreeok_Knob : STA.b $05
      LDY.w Offspring1_Id : JSR KydDir_LaunchSweepHead
      LDY.w Offspring2_Id : JSR KydDir_LaunchSweepHead
      LDA.b #$35 : JSL Sound_SetSfx2PanLong ; Twin-breath rumble telegraph
      JSR KydDir_NextTurn
      .dual_wait
      LDA.b #!KydOrder_None
      RTL
    .dual_fallback
    LDA.b #!KydTurn_Sweep ; One head left: fall back to single sweep + desperation opener
    BRA .head_turn

  .do_swoop
    LDA.l Kydreeok_Flags : ORA.b #$04 : STA.l Kydreeok_Flags
    BRA .launch_air
  .do_fly
    LDA.l Kydreeok_Flags : AND.b #$FB : STA.l Kydreeok_Flags
  .launch_air
    TXA : JSL BossDirector_Take
    JSR KydDir_NextTurn
    LDA.b #$13 : STA.w $012D ; SFX1.$13 Large boss wing swoosh telegraph
    LDA.b #!KydOrder_Fly
    RTL

  .head_turn
  ; Normalize turn code into head cooldown slot 0..3 (Bite=0, Breath=1, Spit=2, Sweep=3)
  CMP.b #!KydTurn_Sweep : BNE +
    LDA.b #$03
  +
  STA.b $02
  ; Desperation (stage 3, one head left): each head turn opens with a
  ; 3-ball spread; the pattern attack follows after a short rest.
  STZ.b $03
  LDA.l BossDir_Stage : CMP.b #$03 : BNE .pick
  JSL Kydreeok_AliveBits : CMP.b #$03 : BEQ .pick
    INC.b $03
    LDA.l Kydreeok_Flags : AND.b #$02 : BNE .pick
      LDA.b #!KydTurn_Spit : STA.b $02
  .pick
  ; The head whose turn it is, or the other one when it is dead.
  LDA.l Kydreeok_NextHead : JSR KydDir_HeadSlot : JSR KydDir_HeadAlive : BCS .have_head
    LDA.l Kydreeok_NextHead : EOR.b #$01 : STA.l Kydreeok_NextHead
    JSR KydDir_HeadSlot : JSR KydDir_HeadAlive : BCC .none
  .have_head
  ; Y = the head. It must be idle, and this attack off its cooldown (slot 0..7).
  LDA.w SprAction, Y : CMP.b #!KydHead_Idle : BNE .none
  LDA.w SprSubtype, Y : AND.b #$01 : STA.b $04
  LDA.b $02 : ASL A : ORA.b $04 : JSL BossDirector_CoolLeft : BNE .none
  TYA : JSL BossDirector_Take
  LDA.b $02 : STA.w SprMiscD, Y
  LDA.b #$00 : STA.w SprMiscG, Y
  ; Map slot 3 (Sweep) to Knob 1 (breath/sweep telegraph); slots 0-2 map 1:1.
  LDA.b $02 : CMP.b #$03 : BNE +
    LDA.b #!KydTurn_Breath
  +
  JSL Kydreeok_Knob : STA.w SprTimerA, Y
  PHX
  LDX.b $02
  LDA.l Kydreeok_HeadAction, X : STA.w SprAction, Y
  PLX
  LDA.l Kydreeok_NextHead : EOR.b #$01 : STA.l Kydreeok_NextHead
  LDA.b $03 : BEQ .advance
    ; Desperation: the opener keeps the step; the follow-up advances it.
    LDA.l Kydreeok_Flags : EOR.b #$02 : STA.l Kydreeok_Flags
    AND.b #$02 : BNE .none
    BRA .step
  .advance
  LDA.l Kydreeok_Flags : AND.b #$FD : STA.l Kydreeok_Flags
  .step
  JSR KydDir_NextTurn
  .none
  LDA.b #!KydOrder_None
  RTL
}

; From a head when its recovery ends. X = the head. If it holds the
; token: start that attack's cooldown and the rest (8 frames before a
; desperation follow-up), free the token.
Kydreeok_HeadDone:
{
  TXA : CMP.l BossDir_Token : BNE .not_holder
  LDA.b #!KydKnob_Cool : JSL Kydreeok_Knob : STA.b $00
  LDA.l Kydreeok_Flags : AND.b #$02 : BEQ .rest
    LDA.b #$08
    BRA .have_rest
  .rest
  LDA.b #!KydKnob_Rest : JSL Kydreeok_Knob
  .have_rest
  STA.b $01
  LDA.w SprMiscD, X : ASL A : STA.b $02
  LDA.w SprSubtype, X : AND.b #$01 : ORA.b $02
  JSL BossDirector_Release
  .not_holder
  RTL
}

; From the body when a dive lands. X = the body. Idle heads slam onto
; the floor and lie stuck; the token is freed with a long rest, and the
; body walks home next.
; Y = head slot, $05 = telegraph frames. Starts head Y in !KydHead_Sweep (slot 3).
KydDir_LaunchSweepHead:
{
  LDA.b #$03 : STA.w SprMiscD, Y
  LDA.b #$00 : STA.w SprMiscG, Y
  LDA.b $05 : STA.w SprTimerA, Y
  LDA.b #!KydHead_Sweep : STA.w SprAction, Y
  RTS
}

Kydreeok_Landed:
{
  LDY.w Offspring1_Id : LDA.b #-20 : JSR .slam
  LDY.w Offspring2_Id : LDA.b #20 : JSR .slam
  LDA.b #44 : STA.b $01
  JSL BossDirector_Free
  LDA.l Kydreeok_Flags : ORA.b #$01 : STA.l Kydreeok_Flags
  RTL

  ; Y = a head slot, A = its pose X offset.
  .slam
  PHA
  JSR KydDir_HeadAlive : BCC .skip
  LDA.w SprAction, Y : CMP.b #!KydHead_Idle : BNE .skip
    PLA : STA.w SprMiscE, Y
    LDA.b #36 : STA.w SprMiscF, Y
    LDA.b #!Kyd_SlamTime : STA.w SprTimerA, Y
    LDA.b #!KydHead_Stuck : STA.w SprAction, Y
    RTS
  .skip
  PLA
  RTS
}

; From Kydreeok_Walk. X = the body. Sets the speeds toward the stage
; spot (home, or home + Kydreeok_SpotX in stage 2).
; Carry set when the body is there.
Kydreeok_WalkStep:
{
  STZ.b $04
  LDA.b #$00
  PHA
  LDA.l BossDir_Stage : CMP.b #$02 : BNE .home
    PHX
    LDA.l Kydreeok_Spot : TAX
    LDA.l Kydreeok_SpotX, X : STA $02, S
    PLX
  .home
  PLA
  REP #$20
  %BossKit_Sext16()
  CLC : ADC.l Kydreeok_HomeX : STA.b $00
  SEP #$20

  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $00
  JSR .axis
  STA.w SprXSpeed, X

  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.l Kydreeok_HomeY
  JSR .axis
  STA.w SprYSpeed, X

  LDA.b $04 : CMP.b #$02
  RTL

  ; 16-bit A = position - target. Out: 8-bit A = speed; $04 counts the
  ; axes within 2 px.
  .axis
  CLC : ADC.w #$0002 : CMP.w #$0005
  SEP #$20
  BCS .far
    INC.b $04
    LDA.b #$00
    RTS
  .far
  XBA : BMI .plus
    LDA.b #-!Kyd_WalkSpeed
    RTS
  .plus
  LDA.b #!Kyd_WalkSpeed
  RTS
}

; From the body every frame. X = the body. In stage 3 a lost head grows
; back after 150 steps of 8 frames (20 s); the room rumbles in the last
; 4 s. Carry set: spawn the head, A = its subtype.
Kydreeok_RegrowTick:
{
  LDA.w SprAction, X : CMP.b #!Kyd_Dead : BEQ .off
  LDA.w SprMiscD, X : CMP.b #$02 : BNE .off
  JSL Kydreeok_AliveBits : CMP.b #$01 : BEQ .one_lost
  CMP.b #$02 : BNE .off
  .one_lost
  PHA
  LDA.l Kydreeok_Regrow : BNE .running
    LDA.b #90 : STA.l Kydreeok_Regrow
    BRA .no
  .running
  LDA.b $1A : AND.b #$07 : BNE .warn
    LDA.l Kydreeok_Regrow : DEC A : STA.l Kydreeok_Regrow : BNE .warn
      JSL BossKit_CanSpend : BCS .grow
        LDA.b #$01 : STA.l Kydreeok_Regrow
        BRA .no
      .grow
      ; The left head lives (bit 0): the right one (1) grows, and back.
      PLA : AND.b #$01
      SEC
      RTL
  .warn
  LDA.l Kydreeok_Regrow : CMP.b #26 : BCS .no
    LDA.b $1A : AND.b #$1F : BNE .no
      LDA.b #$08 : STA.l BossKit_Quake
      LDA.b #$35 : JSL Sound_SetSfx2PanLong
  .no
  PLA
  CLC
  RTL
  .off
  LDA.b #$00 : STA.l Kydreeok_Regrow
  CLC
  RTL
}

assert pc() <= $3AB000, "Kydreeok turn code crossed $3AB000"
pullpc
