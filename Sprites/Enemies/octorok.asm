; =========================================================
; Sprite Properties
; =========================================================

!SPRID              = $08
!NbrTiles           = 06  ; 4 death poof + 1 body + 2 water ripple/shadow (allocates 7 slots)
!Harmless           = 00  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 02  ; Number of Health the sprite have (matches vanilla $08)
!Damage             = 01  ; Bump damage class (matches vanilla $08: 0.5/0.5/0.5 heart)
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
!Prize              = 02  ; 00-15 = the prize pack the sprite will drop from (matches vanilla $08)
!Sound              = 00  ; 01 = Play different sound when taking damage
!Interaction        = 00  ; ?? No documentation
!Statue             = 00  ; 01 = Sprite is statue
!DeflectProjectiles = 00  ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 00  ; 01 = Impervious to arrows
!ImpervSwordHammer  = 00  ; 01 = Impervious to sword and hammer attacks
!Boss               = 00  ; 00 = normal sprite, 01 = sprite is a boss

%Set_Sprite_Properties(Sprite_Octorok_Prep|$800000, Sprite_Octorok_Long|$800000)

Sprite_Octorok_Long:
{
  PHB : PHK : PLB
  ; While dying ($0DD0 == 6), SpriteModule_Die draws the death poof in Region A
  ; slots 0..3 and shifts $90/$92 past them while SprTimerA >= $0A. Keep drawing
  ; the body (without calling Sprite_OAM_AllocateDeferToPlayer) until $09 so
  ; the enemy flashes into the explosion with zero empty-frame vanish gap.
  LDA.w SprState, X : CMP.b #$06 : BNE .draw
    LDA.w SprTimerA, X : CMP.b #$0A : BCC .skip_draw
  .draw
  LDA.w SprNbrOAM, X : PHA
  JSR Sprite_Octorok_Draw : BCS .after_draw
    LDA.w SprSubtype, X : BEQ .draw_land_shadow
      REP #$20
      LDA.b $90 : CLC : ADC.w #$0004 : STA.b $90
      INC.b $92
      SEP #$20
      JSL Sprite_DrawWaterRipple
      BRA .after_draw
    .draw_land_shadow
    JSL Sprite_DrawShadow
  .after_draw
  PLA : STA.w SprNbrOAM, X
  .skip_draw
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    LDA.w SprSubtype, X : BEQ +
      JSR Sprite_WaterOctorok_Main
      JMP ++
    +
    JSR Sprite_Octorok_Main
    ++
  .SpriteIsNotActive
  PLB
  RTL
}

Sprite_Octorok_Prep:
{
  PHB : PHK : PLB
  LDA.w SprSubtype, X : BEQ .prep_done
    LDA.b #$04 : STA.w SprAction, X
    LDA.b #$08 : STA.w SprFrame, X
  .prep_done
  PLB
  RTL
}

Sprite_Octorok_Main:
{
  JSR Sprite_Octorok_Move

  ; TILETYPE 08
  LDA.l $7FF9C2,X : CMP.b #$08 : BEQ .water_tile
    ; TILETYPE 09
    CMP.b #$09 : BNE .not_water_tile
  .water_tile
    LDA.b #$01 : STA.w SprSubtype, X
    LDA.b #$04 : STA.w SprAction, X
    LDA.b #$08 : STA.w SprFrame, X
    STZ.w SprMiscG, X
    RTS
  .not_water_tile

  ; Clamp SprFrame to the 2-frame pair for current SprAction (0=D:0-1, 1=U:2-3, 2=L:4-5, 3=R:6-7).
  LDA.w SprAction, X : AND.b #$03 : ASL A : STA.b $00
  LDA.w SprFrame, X : CMP.b $00 : BCC .sync_frame
  SEC : SBC.b $00 : CMP.b #$02 : BCC .frame_synced
  .sync_frame
  LDA.b $00 : STA.w SprFrame, X
  .frame_synced

  ; Inline 2-frame toggle for current cardinal action (10-frame cadence).
  LDA.w SprTimerB, X : BNE .anim_done
    LDA.b #$0A : STA.w SprTimerB, X
    LDA.w SprFrame, X : EOR.b #$01 : STA.w SprFrame, X
  .anim_done
  RTS
}

Sprite_Octorok_Move:
{
  LDA.w SprDeath, X : BEQ .no_flash
    JSL Sprite_DamageFlash_Long
    BRA .after_flash
  .no_flash
    STZ.w SprFlash, X
  .after_flash
  JSL Sprite_CheckIfRecoiling
  JSL Sprite_Move
  JSL Sprite_CheckDamageFromPlayer
  JSL Sprite_CheckDamageToPlayer

  ; Set the SprAction based on the direction
  LDA.w SprMiscC, X : AND.b #$03 : TAY
  LDA.w .direction, Y : STA.w SprAction, X

  LDA.w SprMiscF, X : AND.b #$01 : BNE .octorok_used_barrage
    LDA.w SprMiscC, X : AND.b #$02 : ASL A : STA.b $00
    INC.w SprDelay, X
    LDA.w SprDelay, X
    LSR A
    LSR A
    LSR A
    AND.b #$03
    ORA.b $00
    STA.w SprGfx, X

    LDA.w SprTimerA, X : BNE .wait
      INC.w SprMiscF,X

      LDY.w SprType,X
      LDA.w .timer-8,Y : STA.w SprTimerA,X

      RTS

  .wait
  ; Y still holds (SprMiscC & $03) from above.
  LDA.w .speed_x, Y : STA.w SprXSpeed, X
  LDA.w .speed_y, Y : STA.w SprYSpeed, X

  ; Stagger tile collision across 4 frames per sprite slot (1/4 Octoroks/frame).
  ; Max unprobed step is 6 px (4 * 1.5 px/f), under an 8x8 collision tile.
  TXA : EOR.b $1A : AND.b #$03 : BNE .no_collision
  JSL Sprite_CheckTileCollision
  LDA.w $0E70, X : BEQ .no_collision
    LDA.w SprMiscC,X : EOR.b #$01 : STA.w SprMiscC,X
    BRA .exit
  .no_collision
  RTS

  .octorok_used_barrage
  STZ.w SprXSpeed, X : STZ.w SprYSpeed,X
  LDA.w SprTimerA, X : BNE Octorock_ShootEmUp
    INC.w SprMiscF, X
    LDA.w SprMiscC, X
    PHA
    JSL GetRandomInt : AND.b #$3F : ADC.b #$30 : STA.w SprTimerA, X
    AND.b #$03 : STA.w SprMiscC, X
    PLA
    CMP.w SprMiscC, X : BEQ .exit
      EOR.w SprMiscC, X : BNE .exit
        LDA.b #$08 : STA.w SprTimerB,X
  .exit
  RTS

  .direction
    db   3,   2,   0,   1

  .speed_x
    db  24, -24,   0,   0

  .speed_y
    db   0,   0,  24, -24

  .timer
    db  60, 128, 160, 128
}

Octorock_ShootEmUp:
{
  ; Use SprMiscD as a flag to shoot 4 ways for awhile before going back to single shot
  LDA.w SprMiscD, X : BEQ .continue
    LDA.w SprTimerD, X : BNE .four_ways_active
      STZ.w SprMiscD, X
  .continue
  JSL GetRandomInt : AND.b #$1F : BNE .single_shot
    LDA.b #$01 : STA.w SprMiscD, X
    LDA.b #$20 : STA.w SprTimerD, X
  .four_ways_active
    JSR Octorok_Shoot4Ways
    RTS
  .single_shot
  JSR Octorok_ShootSingle
  RTS
}

; =========================================================

Sprite_WaterOctorok_Main:
{
  JSR Sprite_WaterOctorok_Attack

  LDA.w SprAction, X : CMP.b #$04 : BEQ .hidden
    AND.b #$03 : ASL A : STA.b $00
    LDA.w SprFrame, X : CMP.b $00 : BCC .sync_frame
    SEC : SBC.b $00 : CMP.b #$02 : BCC .frame_synced
    .sync_frame
    LDA.b $00 : STA.w SprFrame, X
    .frame_synced
    LDA.w SprTimerB, X : BNE .done
      LDA.b #$0A : STA.w SprTimerB, X
      LDA.w SprFrame, X : EOR.b #$01 : STA.w SprFrame, X
    .done
    RTS

  .hidden
    LDA.b #$08 : STA.w SprFrame, X
    LDA.w SprTimerB, X : BNE .done
      LDA.b #$0A : STA.w SprTimerB, X
    RTS
}

Sprite_WaterOctorok_Attack:
{
  LDA.w SprDeath, X : BEQ .no_flash
    JSL Sprite_DamageFlash_Long
    BRA .after_flash
  .no_flash
    STZ.w SprFlash, X
  .after_flash
  JSL Sprite_CheckDamageToPlayer

  LDA.w SprMiscG, X
  BEQ WaterOctorok_Hidden
  DEC A : BEQ WaterOctorok_PoppingUp
  DEC A : BEQ WaterOctorok_Attacking
  DEC A : BEQ WaterOctorok_Hiding
  RTS

  WaterOctorok_Hidden:
  {
    LDA.w SprTimerA, X : BEQ +
      RTS
    +

    ; 16-bit clamped Manhattan distance (>= $40) without 8-bit 256px wraparound.
    JSR Octorok_DistToPlayer
    CMP.b #$40 : BCC .not_close_enough ; LD < 64
      INC.w SprMiscG, X
      %SetTimerA($10)
    .not_close_enough
    RTS
  }

   WaterOctorok_PoppingUp:
   {
     JSL Sprite_CheckDamageFromPlayer
     LDA.w SprTimerA, X : BNE +
       INC.w SprMiscG, X
       %SetTimerA($20)
       JSL Sprite_DirectionToFacePlayer
       TYA : AND.b #$03 : STA.w SprMiscC, X : TAY
       LDA.w Sprite_Octorok_Move_direction, Y : STA.w SprAction, X
     +
     RTS
   }

   WaterOctorok_Attacking:
   {
     JSL Sprite_CheckDamageFromPlayer
     LDA.w SprTimerA, X : BNE +
       INC.w SprMiscG, X
       %SetTimerA($10)
       RTS
     +
     JSR Octorok_ShootSingle
     RTS
   }

   WaterOctorok_Hiding:
   {
     LDA.w SprTimerA, X : BNE +
       LDA.b #$04 : STA.w SprAction, X
       STZ.w SprMiscG, X
       %SetTimerA($40)
     +
     RTS
   }
}

; =========================================================

; Out: C=0 onscreen ([-16, 272) X and [-16, 240) Y), C=1 offscreen. M=8, X=8.
Octorok_CheckOnScreen:
{
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $E2
  CLC : ADC.w #$0010
  CMP.w #$0120 : BCS .offscreen
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b $E8
  CLC : ADC.w #$0010
  CMP.w #$0100
  .offscreen
  SEP #$20
  RTS
}

Octorok_ShootSingle:
{
  LDA.w SprTimerA, X : CMP.b #$1C : BNE .bide_time
    PHA
    JSR Octorok_CheckOnScreen : BCS .skip_spawn
      JSR Octorok_SpawnRock
    .skip_spawn
    PLA
  .bide_time
  LSR #3
  TAY
  LDA.w .mouth_anim_step, Y : STA.w SprMiscB, X
  RTS

  .mouth_anim_step
    db $00, $02, $02, $02
    db $01, $01, $01, $00
    db $00, $00, $00, $00
    db $02, $02, $02, $02
    db $02, $01, $01, $00
}

Octorok_Shoot4Ways:
{
  LDA.w SprTimerA, X
  PHA
  CMP.b #$80 : BCS .animate
    AND.b #$0F : BNE .delay_turn
    PHA
    LDY.w SprMiscC, X
    LDA.w .next_direction, Y : STA.w SprMiscC, X
    PLA
    .delay_turn
    CMP.b #$08 : BNE .animate
      JSR Octorok_CheckOnScreen : BCS .animate
        JSR Octorok_SpawnRock
  .animate
  PLA
  LSR #4
  TAY
  LDA.w .mouth_anim_step, Y : STA.w SprMiscB, X
  RTS

  .next_direction
    db $02, $03, $01, $00

  .mouth_anim_step
    db $02, $02, $02, $02
    db $02, $02, $02, $02
    db $01, $00
}

; =========================================================

Octorok_SpawnRock:
{
  LDA.b #$07 : JSL SpriteSFX_QueueSFX2WithPan
  LDA.b #$0C : JSL Sprite_SpawnDynamically : BMI .fired_a_blank
    ; Populate $00-$03 with parent Octorok coordinates and inherit floor layer.
    LDA.w SprX, X  : STA.b $00
    LDA.w SprXH, X : STA.b $01
    LDA.w SprY, X  : STA.b $02
    LDA.w SprYH, X : STA.b $03
    LDA.w SprFloor, X : STA.w SprFloor, Y

    PHX
    LDA.w SprMiscC, X : AND.b #$03 : TAX

    LDA.b $00 : CLC : ADC.w .offset_x_low, X  : STA.w SprX, Y
    LDA.b $01 : ADC.w .offset_x_high, X       : STA.w SprXH, Y
    LDA.b $02 : CLC : ADC.w .offset_y_low, X  : STA.w SprY, Y
    LDA.b $03 : ADC.w .offset_y_high, X       : STA.w SprYH, Y

    LDA.w .rock_speed_x, X : STA.w SprXSpeed, Y
    LDA.w .rock_speed_y, X : STA.w SprYSpeed, Y
    PLX
  .fired_a_blank
  RTS

  .offset_x_low
    db  12, -12,   0,   0

  .offset_x_high
    db   0,  -1,   0,   0

  .offset_y_low
    db   4,   4,  12, -12

  .offset_y_high
    db   0,   0,   0,  -1

  .rock_speed_x
    db  44, -44,   0,   0

  .rock_speed_y
    db   0,   0,  44, -44
}

; =========================================================

Sprite_Octorok_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    SEC
    RTS
  .on_screen
  LDA.w SprState, X : CMP.b #$06 : BEQ .alloc_done
    ; Sprite_TimersAndOAM sized SprNbrOAM for the death poof (7 slots). Allocate
    ; 2 slots for land (body + shadow) or 3 for water (body + 2 ripple slots),
    ; keeping SprNbrOAM clamped across Sprite_DrawShadow until .after_draw.
    LDA.w SprNbrOAM, X
    AND.b #$E0
    LDY.w SprSubtype, X : BEQ .two_tiles
      ORA.b #$02
      BRA .store_tiles
    .two_tiles
      ORA.b #$01
    .store_tiles
    STA.w SprNbrOAM, X
    JSL Sprite_OAM_AllocateDeferToPlayer
  .alloc_done

  LDA.w SprFrame, X : CMP.b #$09 : BCC .frame_ok
    LDA.b #$00
  .frame_ok
  TAY ; Animation Frame

  LDA.w WORLDFLAG : BNE .abyss_pal
    JSR Sprite_Octorok_DrawKalyxo
    RTS
  .abyss_pal
    JSR Sprite_Octorok_DrawAbyss
    RTS
}

Sprite_Octorok_DrawKalyxo:
{
  STZ.b $0B
  LDA.w SprSubtype, X : BNE .water_pal
    LDA.b #$08 ; Universal OBJ Pal 4 (coral-red/tan)
    BRA .got_pal
  .water_pal
    LDA.b #$04 ; Universal OBJ Pal 2 (blue/cyan)
  .got_pal
  STA.b $07
  JMP Sprite_Octorok_DrawTiles
}

Sprite_Octorok_DrawAbyss:
{
  LDA.b #$01 : STA.b $0B
  LDA.b #$0C ; Eon Abyss Aux OBJ Pal 6
  STA.b $07
  ; falls into Sprite_Octorok_DrawTiles
}

Sprite_Octorok_DrawTiles:
{
  ; Sprite_TimersAndOAM pre-shifts SprFlash during dying ($0DD0 == 6), whereas
  ; Sprite_DamageFlash_Long stores raw 0..7 in SprFlash while active.
  LDA.w SprState, X : CMP.b #$06 : BEQ .dying_flash
    LDA.w SprFlash, X : ASL A : BRA .apply_flash
  .dying_flash
    LDA.w SprFlash, X
  .apply_flash
  AND.b #$0E : EOR.b $07 : STA.b $08

  ; Direct 1-tile 16x16 OAM emit (zero PHX/PHA/PHY loop churn).
  LDA .chr, Y : STA.b $06
  LDA .properties, Y : ORA.b $08 : STA.b $07
  LDA.b $0B : BEQ .keep_priority
    LDA.b $07 : AND.b #$CF : ORA.b #$20 : STA.b $07
  .keep_priority

  LDY.b #$00
  LDA.b $00 : STA ($90), Y
  LDA.b $01 : AND.b #$01 : ORA.b #$02 : STA ($92), Y
  REP #$20
  LDA.b $02 : INY : STA ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC .on_screen_y
    LDA.b #$F0 : STA ($90), Y
  .on_screen_y
  INY : LDA.b $06 : STA ($90), Y
  INY : LDA.b $07 : STA ($90), Y
  CLC
  RTS

  .chr
  db $80
  db $80
  db $82
  db $82
  db $A0
  db $A2
  db $A0
  db $A2
  db $AA ; Water Octorok
  .properties
  ; Keep land Octoroks above dense OW grass/sub-layer blends; palette bits set in $08.
  db $21
  db $61
  db $21
  db $61
  db $21
  db $21
  db $61
  db $61
  db $31 ; Water Octorok
}

; Out: A = min($FF, |SprX16 - POSX16| + |SprY16 - POSY16|), preserves X.
Octorok_DistToPlayer:
{
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $22
  BPL .dx_pos
    EOR.w #$FFFF : INC A
  .dx_pos
  STA.b $00
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b $20
  BPL .dy_pos
    EOR.w #$FFFF : INC A
  .dy_pos
  CLC : ADC.b $00
  CMP.w #$0100 : BCC .fit
    LDA.w #$00FF
  .fit
  SEP #$20
  RTS
}
