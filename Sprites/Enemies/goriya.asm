; =========================================================
; Goriya Sprite Properties
; =========================================================

!SPRID              = Sprite_Goriya
!NbrTiles           = 06  ; 4 death poof + 2 body + 1 shadow (allocates 7 slots)
!Harmless           = 00  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 08  ; Number of Health the sprite have
!Damage             = 01  ; bump damage class 0-9 (Core/early_game_balance.asm): 01 = half heart
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 00  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 01 = small shadow, 00 = no shadow
!Shadow             = 00  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 00  ; Unused in this template (can be 0 to 7)
!Hitbox             = 00  ; 00 to 31, can be viewed in sprite draw tool
!Persist            = 00  ; 01 = your sprite continue to live offscreen
!Statis             = 00  ; 00 = is sprite is alive?, (kill all enemies room)
!CollisionLayer     = 00  ; 01 = will check both layer for collision
!CanFall            = 00  ; 01 sprite can fall in hole, 01 = can't fall
!DeflectArrow       = 00  ; 01 = deflect arrows
!WaterSprite        = 00  ; 01 = can only walk shallow water
!Blockable          = 00  ; 01 = can be blocked by link's shield?
!Prize              = 01  ; 00-15 = the prize pack the sprite will drop from (1 = hearts)
!Sound              = 00  ; 01 = Play different sound when taking damage
!Interaction        = 00  ; ?? No documentation
!Statue             = 00  ; 01 = Sprite is statue
!DeflectProjectiles = 00  ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 00  ; 01 = Impervious to arrows
!ImpervSwordHammer  = 00  ; 01 = Impervious to sword and hammer attacks
!Boss               = 00  ; 00 = normal sprite, 01 = sprite is a boss

; The body, projectile and their local ROM tables share the FastROM mirror.
%Set_Sprite_Properties(Sprite_Goriya_Prep, Sprite_Goriya_Long|$800000)

GoriyaMovementSpeed    = 12
!Goriya_ChaseSpeed     = 16
!Goriya_DetectRange    = $68
!Goriya_ThrowRange     = $78
!Goriya_AlertDuration  = $60
!Goriya_WaitDuration   = $60  ; longest stand-still while the boomerang is out
!Goriya_WindupTime     = 20   ; frames of tell before the throw
!Goriya_ThrowCooldown  = $78  ; plus 0-63 random
!Goriya_RetryCooldown  = $30  ; after a cancelled or failed throw
!Goriya_BoomSpeed      = $20
!Goriya_BoomOutTime    = $28
!Goriya_BoomRetTime    = $50
!Goriya_BoomBump       = $01  ; boomerang bump damage class (half heart)
!Goriya_CatchDist      = 12
!Goriya_FarRange       = $50  ; alerted: walk toward Link beyond this
!Goriya_NearRange      = $28  ; alerted: back away inside this
!Goriya_LaneWidth      = $0A  ; alerted: "in line with Link" tolerance
!Goriya_CombatStep     = 24   ; frames per alerted movement decision
!Goriya_PauseTime      = $18  ; patrol pause, plus 0-31 random

; Sprite state:
;   SprAction  facing 0=Up 1=Down 2=Left 3=Right (also the frame pair)
;   SprMiscB   move direction 0-3, or 4 = standing in the throw stance
;   SprMiscE   mirror of the facing
;   SprMiscD   throw phase: 0 none, 1 wind-up, 2 waiting for the boomerang
;   SprMiscF   1 = patrol pause (stand and look around)
;   SprMiscG   OAM palette bits
;   SprTimerC  direction / stance timer
;   SprTimerD  throw cooldown (Goriya) or flight timer (boomerang)
;   SprTimerE  alert timer
; Boomerang (subtype 1): SprMiscA = thrower slot, SprMiscC = 1 when returning.

Sprite_Goriya_Long:
{
  PHB : PHK : PLB
  ; Keep drawing the body while SpriteModule_Die ($0DD0 == 6) counts SprTimerA
  ; down from $1F to $0A (in Region A slots after SpriteDeath_DrawPoof).
  LDA.w SprState, X : CMP.b #$06 : BNE .draw
    LDA.w SprTimerA, X : CMP.b #$0A : BCC .dying
  .draw
  ; Subtype 1 is the thrown boomerang; subtype 0 and subtypes 2+ are Goriya variants.
  LDA.w SprSubtype, X : CMP.b #$01 : BEQ .boomerang_draw
    JSR Sprite_Goriya_Draw : BCS .draw_done
    JSL Sprite_DrawShadow
    BRA .draw_done
  .boomerang_draw
    JSR Sprite_Boomerang_Draw
  .draw_done
  .dying
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    JSR Sprite_Goriya_Main
  .SpriteIsNotActive
  PLB
  RTL
}

Sprite_Goriya_Prep:
{
  PHB : PHK : PLB
  ; Health follows the sword level: three hits at first, two with better swords.
  LDA.l Sword : BEQ +
    DEC A
  +
  AND.b #$03 : TAY
  LDA.w .health, Y : STA.w SprHealth, X
  STZ.w SprMiscD, X
  STZ.w SprMiscF, X
  STZ.w SprTimerE, X
  ; Stagger the first turn per slot and start facing a random way.
  TXA : ASL #2 : CLC : ADC.b #$10 : STA.w SprTimerC, X
  JSL GetRandomInt : AND.b #$03
  STA.w SprMiscB, X
  STA.w SprAction, X
  STA.w SprMiscE, X

  ; Select per-instance OAM palette bits (palette << 1) in SprMiscG:
  ;   Subtypes 2..6 explicitly pick Red, Blue, Green, Sand, or Gold.
  ;   Default subtype 0 alternates by slot parity:
  ;     Desert (OW $36): Sand (Pal 6) / Red (Pal 3)
  ;     Elsewhere:       Red (Pal 3) / Blue (Pal 4; Teal in DW)
  LDA.w SprSubtype, X : CMP.b #$02 : BCC .auto_palette
    SEC : SBC.b #$02
    CMP.b #$05 : BCC +
      LDA.b #$00
    +
    TAY
    LDA.w .subtype_palettes, Y
    BRA .set_palette
  .auto_palette
  TXA : AND.b #$01 : TAY
  LDA.b $1B : BNE .default_pal
  LDA.b $8A : CMP.b #$36 : BEQ .desert_pal
  .default_pal
    LDA.w .default_palettes, Y
    BRA .set_palette
  .desert_pal
    LDA.w .desert_palettes, Y
  .set_palette
  STA.w SprMiscG, X
  PLB
  RTL

  .default_palettes
    db $06, $08                       ; Pal 3 (Red), Pal 4 (Blue/Teal)
  .desert_palettes
    db $0C, $06                       ; Pal 6 (Sand), Pal 3 (Red)
  .subtype_palettes
    db $06, $08, $0A, $0C, $02        ; Subtypes 2..6: Red, Blue, Green, Sand, Gold
  .health
    db $06, $08, $10, $18             ; by sword level 0-1, 2, 3, 4
}

Sprite_Goriya_Main:
{
  LDA.w SprSubtype, X : CMP.b #$01 : BNE .goriya
    JMP BoomerangAttack
  .goriya
  JSR Goriya_SyncFrame
  LDA.w SprMiscB, X : CMP.b #$04 : BNE .not_stance
    LDA.w SprMiscD, X : CMP.b #$01 : BNE .hold_pose
      ; Wind-up tell: shuffle in place for a moment before the throw.
      LDA.b $1A : LSR #2 : AND.b #$01 : STA.b $00
      LDA.w SprAction, X : ASL A : ORA.b $00 : STA.w SprFrame, X
      JMP Sprite_Goriya_Move
  .not_stance
  LDA.w SprMiscF, X : BNE .hold_pose
    LDA.w SprTimerB, X : BNE .move
      LDA.w SprFrame, X : EOR.b #$01 : STA.w SprFrame, X
      LDA.b #$0A : STA.w SprTimerB, X
    .move
    JMP Sprite_Goriya_Move
  .hold_pose
  ; Standing pose: boomerang is out, or a patrol pause.
  LDA.w SprAction, X : ASL A : STA.w SprFrame, X
  JMP Sprite_Goriya_Move

  BoomerangAttack:
  {
    %PlayAnimation(0, 3, 2)

    JSL Sprite_Move
    JSL Sprite_SpawnSparkleGarnish
    ; No carry branch here: the contact check's return value is not a
    ; reliable "Link was hit" flag.
    JSL Sprite_CheckDamageToPlayer

    JSL Sprite_CheckDamageFromPlayer : BCC .no_weapon_hit
      LDA.w SprMiscC, X : BNE .no_weapon_hit
        JSR Boomerang_StartReturn
    .no_weapon_hit

    LDA.w SprMiscC, X : BNE .returning
      ; Outbound: turn back at a wall or at the end of the throw.
      JSL Sprite_CheckTileCollision|$800000
      LDA.w SprCollision, X : BNE .turn_back
      LDA.w SprTimerD, X : BNE .done
      .turn_back
        JSR Boomerang_StartReturn
      .done
      RTS

    .returning
    ; Homing back to the thrower. Walls are ignored so it cannot get stuck.
    LDA.w SprTimerD, X : BEQ .despawn
    LDY.w SprMiscA, X
    CPY.b #$10 : BCS .despawn
    LDA.w SprState, Y : CMP.b #$09 : BNE .despawn
    LDA.w SprType, Y : CMP.b #Sprite_Goriya : BNE .despawn
    LDA.w SprSubtype, Y : CMP.b #$01 : BNE .parent_ok
    .despawn
    STZ.w SprState, X
    RTS
    .parent_ok
    LDA.w SprX, Y : STA.b $04
    LDA.w SprXH, Y : STA.b $05
    LDA.w SprY, Y : STA.b $06
    LDA.w SprYH, Y : STA.b $07
    LDA.w SprX, X : STA.b $00
    LDA.w SprXH, X : STA.b $01
    LDA.w SprY, X : STA.b $02
    LDA.w SprYH, X : STA.b $03
    REP #$20
    LDA.b $00 : SEC : SBC.b $04 : BPL + : EOR.w #$FFFF : INC A : +
    CMP.w #!Goriya_CatchDist : BCS .not_caught
    LDA.b $02 : SEC : SBC.b $06 : BPL + : EOR.w #$FFFF : INC A : +
    CMP.w #!Goriya_CatchDist : BCS .not_caught
      SEP #$20
      ; Caught: cut the thrower's stand-still short.
      LDA.w SprMiscB, Y : CMP.b #$04 : BNE .despawn
        LDA.b #$01 : STA.w SprTimerC, Y
      BRA .despawn
    .not_caught
    SEP #$20
    ; Re-aim at the thrower every 4th frame ($04-$07 hold its position).
    TXA : EOR.b $1A : AND.b #$03 : BNE .keep_course
      LDA.b #!Goriya_BoomSpeed
      JSL Sprite_ProjectSpeedTowardsEntityLong
      LDA.b $00 : STA.w SprYSpeed, X
      LDA.b $01 : STA.w SprXSpeed, X
    .keep_course
    RTS
  }

  Boomerang_StartReturn:
  {
    LDA.b #$01 : STA.w SprMiscC, X
    LDA.b #!Goriya_BoomRetTime : STA.w SprTimerD, X
    JSL Sprite_InvertSpeed_XY
    RTS
  }
}

; Maps Sprite_DirectionToFacePlayer (0=Right, 1=Left, 2=Down, 3=Up)
; into Goriya cardinal direction (0=Up, 1=Down, 2=Left, 3=Right).
Goriya_FaceToDir:
  db $03, $02, $01, $00

; Keep SprFrame within the 2-frame pair for SprAction (0-1, 2-3, 4-5, 6-7)
; so direction changes snap immediately without moonwalking.
Goriya_SyncFrame:
{
  LDA.w SprAction, X : ASL A : STA.b $02
  LDA.w SprFrame, X : AND.b #$FE : CMP.b $02 : BEQ +
    LDA.b $02 : STA.w SprFrame, X
  +
  RTS
}

; Carry set if Link is within A pixels of this sprite on both X and Y axes.
Goriya_IsPlayerWithinRange:
{
  STA.b $04
  STZ.b $05
  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02
  LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $00 : SEC : SBC.b $22 : BPL + : EOR.w #$FFFF : INC A : +
  CMP.b $04 : BCS .out_of_range
  LDA.b $02 : SEC : SBC.b $20 : BPL + : EOR.w #$FFFF : INC A : +
  CMP.b $04 : BCS .out_of_range
  SEP #$20
  SEC
  RTS
  .out_of_range
  SEP #$20
  CLC
  RTS
}

; Updates SprAction, SprMiscB, SprMiscE, and SprTimerC on tile collision.
Goriya_HandleTileCollision:
{
  JSL Sprite_CheckTileCollision|$800000
  LDA.w SprCollision, X : BEQ .no_collision
    LDA.w SprMiscB, X : CMP.b #$04 : BEQ .no_collision   ; the throw stance does not turn
    JSL GetRandomInt : AND.b #$03
    CMP.w SprAction, X : BNE +
      EOR.b #$01
    +
    STA.w SprAction, X
    STA.w SprMiscB, X
    STA.w SprMiscE, X
    STZ.w SprMiscF, X
    LDA.b #60
    LDY.w SprTimerE, X : BEQ +
      LDA.b #24
    +
    STA.w SprTimerC, X
  .no_collision
  RTS
}

; Spawns the boomerang. Carry set when thrown, clear when no slot was free.
Goriya_BoomerangAttack:
{
  LDA.b #Sprite_Goriya
  JSL Sprite_SpawnDynamically : BMI .no_slot
    LDA.b #$09 : STA.w $012E            ; SFX2.09 Boomerang fwish (not SFX3.09 Enemy Death!)
    LDA.b #$01 : STA.w SprSubtype, Y
    LDA.b #$04 : STA.w SprAction, Y
    TXA : STA.w SprMiscA, Y           ; parent Goriya slot
    LDA.w SprX, X : STA.w SprX, Y
    LDA.w SprY, X : STA.w SprY, Y
    LDA.w SprXH, X : STA.w SprXH, Y
    LDA.w SprYH, X : STA.w SprYH, Y
    LDA.w SprFloor, X : STA.w SprFloor, Y
    LDA.b #$00
    STA.w SprNbrOAM, Y                ; 1 OAM slot (4 bytes), harmful
    STA.w SprHitbox, Y
    STA.w SprMiscC, Y                 ; 0 = outward flight
    LDA.b #$40 : STA.w $0E60, Y       ; ImperviousAll
    LDA.b #$56 : STA.w SprDefl, Y     ; active + deflect projectiles/sword/arrows
    LDA.b #$01 : STA.w SprTileDie, Y  ; cannot fall in holes
    LDA.b #$FF : STA.w SprBulletproof, Y
    LDA.b #$40 : STA.w SprHealth, Y
    LDA.b #!Goriya_BoomBump : STA.w SprBump, Y
    LDA.b #!Goriya_BoomOutTime : STA.w SprTimerD, Y
    PHX
    TYX
    LDA.b #!Goriya_BoomSpeed
    JSL Sprite_ApplySpeedTowardsPlayer
    PLX
    SEC
    RTS
  .no_slot
  CLC
  RTS
}

; Start or refresh the alert. On the first frame of an alert the current
; patrol leg ends at once, so the Goriya reacts instead of finishing its walk.
Goriya_Alert:
{
  LDA.w SprTimerE, X : BNE .refresh
    STZ.w SprMiscF, X
    LDA.w SprMiscB, X : CMP.b #$04 : BEQ .refresh
      STZ.w SprTimerC, X
  .refresh
  LDA.b #!Goriya_AlertDuration : STA.w SprTimerE, X
  RTS
}

Sprite_Goriya_Move:
{
  JSL Sprite_DamageFlash_Long
  JSL Sprite_CheckDamageToPlayer
  JSL Sprite_CheckDamageFromPlayer : BCC .no_damage
    JSR Goriya_Alert
    ; A hit during the wind-up cancels the throw.
    LDA.w SprMiscD, X : CMP.b #$01 : BNE .no_damage
      STZ.w SprMiscD, X
      LDA.w SprAction, X : AND.b #$03 : STA.w SprMiscB, X
      STZ.w SprTimerC, X
      %SetTimerD(!Goriya_RetryCooldown)
  .no_damage
  ; Sprite_CheckIfRecoiling moves the sprite itself while it is knocked back,
  ; so the normal movement below must not also run on those frames.
  LDA.w SprRecoil, X : BEQ .move
    JSL Sprite_CheckIfRecoiling
    LDA.w SprRecoil, X : BEQ .move
      RTS
  .move
  LDA.w SprXSpeed, X : ORA.w SprYSpeed, X : BEQ .barrier
    JSL Sprite_Move
  .barrier
  ; The barrier forces hitbox 0, whose first test is |LinkX - cached X| <= 11.
  ; Use its identical 16-bit X test before entering the long barrier routine.
  REP #$20
  LDA.b $22 : SEC : SBC.w SprCachedX : CLC : ADC.w #11 : CMP.w #23
  SEP #$20
  BCS .terrain
    JSL Sprite_PlayerCantPassThrough
  .terrain
  JSR Goriya_HandleTileCollision

  ; Alert when Link enters detection range.
  LDA.b #!Goriya_DetectRange
  JSR Goriya_IsPlayerWithinRange : BCC .not_detected
    JSR Goriya_Alert
  .not_detected

  ; Throw stance: wind-up, then throw, then stand until the catch or timeout.
  LDA.w SprMiscB, X : CMP.b #$04 : BNE .not_stance
    LDA.w SprTimerC, X : BEQ .stance_done
      JMP Goriya_Wait
    .stance_done
    LDA.w SprMiscD, X : CMP.b #$01 : BNE .stance_over
      ; Wind-up finished: throw.
      JSR Goriya_BoomerangAttack : BCC .throw_failed
        LDA.b #$02 : STA.w SprMiscD, X
        %SetTimerC(!Goriya_WaitDuration)
        JSL GetRandomInt : AND.b #$3F : CLC : ADC.b #!Goriya_ThrowCooldown : STA.w SprTimerD, X
        JMP Goriya_Wait
      .throw_failed
      %SetTimerD(!Goriya_RetryCooldown)
    .stance_over
    STZ.w SprMiscD, X
    BRA .pick_new_dir
  .not_stance

  ; Start a throw when alerted, cooled down and Link is in throw range.
  LDA.w SprTimerE, X : BEQ .check_dir_timer
  LDA.w SprTimerD, X : BNE .check_dir_timer
  LDA.b #!Goriya_ThrowRange
  JSR Goriya_IsPlayerWithinRange : BCC .check_dir_timer
    LDA.b #$04 : STA.w SprMiscB, X
    LDA.b #$01 : STA.w SprMiscD, X
    STZ.w SprMiscF, X
    %SetTimerC(!Goriya_WindupTime)
    JMP Goriya_Wait

  .check_dir_timer
  LDA.w SprTimerC, X : BNE .apply_move

  .pick_new_dir
  LDA.w SprTimerE, X : BEQ .patrol_dir
    JSR Goriya_PickCombatDir
    BRA .apply_move
  .patrol_dir
  JSR Goriya_PickPatrolDir

  .apply_move
  LDA.w SprMiscF, X : BEQ .walking
    ; Patrol pause: stand and look the way it will walk next.
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    LDA.w SprMiscB, X : AND.b #$03
    STA.w SprAction, X
    STA.w SprMiscE, X
    JMP Goriya_SyncFrame
  .walking
  LDA.w SprTimerE, X : BEQ +
    LDA.b #!Goriya_ChaseSpeed
    BRA .have_speed
  +
  LDA.b #GoriyaMovementSpeed
  .have_speed
  ; Preserve speeds outside $00-$03 because JumpTableLocal clobbers $00-$03.
  STA.b $08
  EOR.b #$FF : INC A : STA.b $09
  LDA.w SprMiscB, X : AND.b #$03
  STA.w SprAction, X
  STA.w SprMiscE, X
  JSL JumpTableLocal

  dw Goriya_MoveUp
  dw Goriya_MoveDown
  dw Goriya_MoveLeft
  dw Goriya_MoveRight

  Goriya_MoveUp:
  {
    LDA.b $09 : STA.w SprYSpeed, X
    STZ.w SprXSpeed, X
    JMP Goriya_SyncFrame
  }

  Goriya_MoveDown:
  {
    LDA.b $08 : STA.w SprYSpeed, X
    STZ.w SprXSpeed, X
    JMP Goriya_SyncFrame
  }

  Goriya_MoveLeft:
  {
    STZ.w SprYSpeed, X
    LDA.b $09 : STA.w SprXSpeed, X
    JMP Goriya_SyncFrame
  }

  Goriya_MoveRight:
  {
    STZ.w SprYSpeed, X
    LDA.b $08 : STA.w SprXSpeed, X
    JMP Goriya_SyncFrame
  }

  Goriya_Wait:
  {
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    JSL Sprite_DirectionToFacePlayer
    LDA.w Goriya_FaceToDir, Y
    STA.w SprAction, X
    STA.w SprMiscE, X
    JMP Goriya_SyncFrame
  }
}

; Patrol: walk a leg, then sometimes stop, look another way, and walk that way.
Goriya_PickPatrolDir:
{
  LDA.w SprMiscF, X : BEQ .maybe_pause
    ; Pause over: walk the way it was looking.
    STZ.w SprMiscF, X
    BRA .set_walk_time
  .maybe_pause
  JSL GetRandomInt : AND.b #$01 : BEQ .new_leg
    LDA.b #$01 : STA.w SprMiscF, X
    JSR .random_turn
    JSL GetRandomInt : AND.b #$1F : CLC : ADC.b #!Goriya_PauseTime : STA.w SprTimerC, X
    RTS
  .new_leg
  JSR .random_turn
  .set_walk_time
  JSL GetRandomInt : AND.b #$3F : CLC : ADC.b #$20 : STA.w SprTimerC, X
  RTS

  .random_turn
  JSL GetRandomInt : AND.b #$03
  CMP.w SprMiscB, X : BNE +
    EOR.b #$02            ; same way again: turn onto the other axis instead
  +
  STA.w SprMiscB, X
  RTS
}

; Alerted movement: close in when far, step into line with Link,
; back off when Link is on top of it, otherwise sidestep.
Goriya_PickCombatDir:
{
  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02
  LDA.w SprYH, X : STA.b $03
  LDY.b #$03                 ; Link is to the right
  REP #$20
  LDA.b $22 : SEC : SBC.b $00 : BPL +
    EOR.w #$FFFF : INC A
    LDY.b #$02               ; Link is to the left
  +
  STA.b $00                  ; |dx|
  STY.b $04
  LDY.b #$01                 ; Link is below
  LDA.b $20 : SEC : SBC.b $02 : BPL +
    EOR.w #$FFFF : INC A
    LDY.b #$00               ; Link is above
  +
  STA.b $02                  ; |dy|
  STY.b $05
  ; $06 = distance on the longer axis, $08 = on the shorter axis,
  ; $0A / $0B = the direction toward Link on each.
  CMP.b $00 : BCS .y_major
    LDA.b $00 : STA.b $06 : LDA.b $02 : STA.b $08
    SEP #$20
    LDA.b $04 : STA.b $0A : LDA.b $05 : STA.b $0B
    BRA .choose
  .y_major
    LDA.b $02 : STA.b $06 : LDA.b $00 : STA.b $08
    SEP #$20
    LDA.b $05 : STA.b $0A : LDA.b $04 : STA.b $0B
  .choose
  REP #$20
  LDA.b $06 : CMP.w #!Goriya_FarRange : BCS .toward_major
  LDA.b $08 : CMP.w #!Goriya_LaneWidth : BCS .toward_minor
  LDA.b $06 : CMP.w #!Goriya_NearRange : BCC .away
    ; In line at a good distance: sidestep.
    SEP #$20
    JSL GetRandomInt : AND.b #$01 : STA.b $00
    LDA.b $0B : AND.b #$02 : ORA.b $00
    BRA .set
  .away
    SEP #$20
    LDA.b $0A : EOR.b #$01
    BRA .set
  .toward_minor
    SEP #$20
    LDA.b $0B
    BRA .set
  .toward_major
    SEP #$20
    LDA.b $0A
  .set
  STA.w SprMiscB, X
  %SetTimerC(!Goriya_CombatStep)
  RTS
}

; Slot-aware Goriya sheet: Sheet 0xAB (raw $38) normally sits in Slot 3 (chr
; $C0-$E7). Courage rooms with Wolfos (Slots 2+3) or Crystal Switch keep AB in
; another slot, so the draw adds a delta to every chr. Slot 3 is checked first,
; so every existing spriteset (AB in Slot 3, or no AB at all) keeps delta $00.
; Out: A = chr delta ($00 Slot 3, $C0 Slot 2, $80 Slot 1, $40 Slot 0).
; Entry/Exit: M=8, X=8, DBR < $40. Preserves X and Y.
Goriya_GetChrSlotDelta:
{
  PHX : PHY
  LDA.w $0AA3 : CMP.b #$90 : BCS .slot3
  REP #$30
  AND.w #$00FF : ASL #2 : TAX
  SEP #$20
  LDA.l $00DB57+3, X : CMP.b #$38 : BEQ .slot3_16
  LDA.l $00DB57+2, X : CMP.b #$38 : BEQ .slot2_16
  LDA.l $00DB57+1, X : CMP.b #$38 : BEQ .slot1_16
  LDA.l $00DB57+0, X : CMP.b #$38 : BEQ .slot0_16
.slot3_16
  SEP #$10
.slot3
  PLY : PLX
  LDA.b #$00
  RTS
.slot2_16
  SEP #$10
  PLY : PLX
  LDA.b #$C0
  RTS
.slot1_16
  SEP #$10
  PLY : PLX
  LDA.b #$80
  RTS
.slot0_16
  SEP #$10
  PLY : PLX
  LDA.b #$40
  RTS
}

; =========================================================

; 0-1 : Walking Up
; 2-3 : Walking Down
; 4-5 : Walking Left
; 6-7 : Walking Right
Sprite_Goriya_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    SEC
    RTS
  .on_screen
  LDA.w SprState, X : CMP.b #$06 : BEQ .alloc_done
    JSL Sprite_OAM_AllocateDeferToPlayer
  .alloc_done

  LDA.w SprGfx, X : CLC : ADC.w SprFrame, X : TAY
  CPY.b #$08 : BCC +
    LDY.b #$00
  +
  TYA : ASL : INC : STA.b $06 ; head index; body immediately precedes it

  ; Combine per-instance OAM palette (SprMiscG) with damage flash cycling.
  ; Sprite_TimersAndOAM pre-shifts SprFlash during dying ($0DD0 == 6).
  LDA.w SprMiscG, X : BNE +
    LDA.b #$0C                        ; default Sand palette (Pal 6)
  +
  STA.b $08
  LDA.w SprState, X : CMP.b #$06 : BEQ .dying_flash
    LDA.w SprFlash, X : ASL A : BRA .apply_flash
  .dying_flash
    LDA.w SprFlash, X
  .apply_flash
  EOR.b $08 : AND.b #$0E : STA.b $08

  JSR Goriya_GetChrSlotDelta : STA.b $09  ; chr delta when Sheet AB is not Slot 3

  ; Both 16x16 pieces share X. OAM order is head, then body.
  PHX
  LDX.b $06
  LDY.b #$00
  LDA.b $00 : STA ($90), Y
  LDY.b #$04 : STA ($90), Y
  LDA.b $01 : AND.b #$01 : ORA.b #$02
  LDY.b #$00 : STA ($92), Y
  INY : STA ($92), Y

  LDY.b #$00
.next_piece
  INY
  PHX
  TXA : ASL : TAX
  REP #$20
  LDA.b $02 : CLC : ADC.w .y_offsets, X : STA ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC .on_screen_y
    LDA.b #$F0 : STA ($90), Y
.on_screen_y
  PLX : INY
  LDA.w .chr, X : CLC : ADC.b $09 : STA ($90), Y : INY
  LDA.w .properties, X : ORA.b $08 : STA ($90), Y
  DEX : INY : CPY.b #$08 : BCC .next_piece
  PLX
  CLC
  RTS

  .y_offsets
    dw 0, -9
    dw 0, -9
    dw 0, -10
    dw 0, -10
    dw 0, -10
    dw 0, -9
    dw 0, -9
    dw -1, -10
  .chr
    ; Body  Head
    db $E4, $C0
    db $E4, $C0
    db $E6, $C2
    db $E6, $C2
    db $E2, $C4
    db $E0, $C4
    db $E2, $C4
    db $E0, $C4
  .properties
    ; Palette bits cleared so SprMiscG / SprFlash control the OAM palette row.
    db $21, $21
    db $61, $21
    db $21, $21
    db $61, $21
    db $21, $21
    db $21, $21
    db $61, $61
    db $61, $61
}

Sprite_Boomerang_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    SEC
    RTS
  .on_screen
  LDA.w SprState, X : CMP.b #$06 : BEQ .alloc_done
    JSL Sprite_OAM_AllocateDeferToPlayer
  .alloc_done

  PHX
  LDA.w SprFrame, X : AND.b #$03 : TAX
  LDY.b #$00
  REP #$20
  LDA.b $00 : STA ($90), Y : AND.w #$0100 : STA.b $0E
  INY
  LDA.b $02 : STA ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC .on_screen_y
    LDA.b #$F0 : STA ($90), Y
    STA.b $0E
  .on_screen_y
  INY
  LDA.b #$26 : STA ($90), Y
  INY
  LDA.w .properties, X : STA ($90), Y
  LDY.b #$00
  LDA.b #$02 : ORA.b $0F : STA ($92), Y
  PLX
  CLC
  RTS

  .properties
    db $22, $A2, $E2, $62
}
