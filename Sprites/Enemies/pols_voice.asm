; =========================================================
; Sprite Properties
; =========================================================

!SPRID              = Sprite_PolsVoice
!NbrTiles           = 06  ; 4 death poof + max 2 body + 1 shadow (allocates 7 slots)
!Harmless           = 00  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 08  ; Hit points (sword 1 deals 2, so four hits)
!Damage             = 01  ; Bump damage class, not raw damage: 0 = quarter heart, 1 = half heart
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
!Prize              = 01  ; 00-15 = the prize pack the sprite will drop from
!Sound              = 00  ; 01 = Play different sound when taking damage
!Interaction        = 00  ; ?? No documentation
!Statue             = 00  ; 01 = Sprite is statue
!DeflectProjectiles = 00  ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 00  ; 01 = Impervious to arrows
!ImpervSwordHammer  = 00  ; 01 = Impervious to sword and hammer attacks
!Boss               = 00  ; 00 = normal sprite, 01 = sprite is a boss

%Set_Sprite_Properties(Sprite_PolsVoice_Prep, Sprite_PolsVoice_Long)

; Hop tuning. Horizontal speed 16 is one pixel per frame. Lift is the starting
; upward speed in 1/16 pixel per frame; gravity takes 2 off it every frame.
!PolsVoice_HopSpeed    = 16   ; hop aimed at Link
!PolsVoice_FleeSpeed   = 20   ; hop away after being hit
!PolsVoice_SmallHop    = $14  ; about 7 px high, 20 frames in the air
!PolsVoice_BigHop      = $20  ; about 17 px high, 32 frames in the air
!PolsVoice_NoticeRange = $0070 ; |dx| + |dy| inside which it hops at Link
!PolsVoice_ChainPause  = 6    ; ground time between hops of one chain
!PolsVoice_RestMin     = 24   ; shortest rest after a chain (plus 0-31)
!PolsVoice_HitPause    = 8    ; ground time before hopping away from a hit

Sprite_PolsVoice_Long:
{
  JML .fast|$800000
.fast
  PHB : PHK : PLB
  ; Keep drawing the body while SpriteModule_Die ($0DD0 == 6) counts SprTimerA
  ; down from $1F to $0A (in Region A slots after SpriteDeath_DrawPoof).
  LDA.w SprState, X : CMP.b #$06 : BNE .draw
    LDA.w SprTimerA, X : CMP.b #$0A : BCC .dying
  .draw
  JSR Sprite_PolsVoice_Draw : BCS .dying
    JSL Sprite_DrawShadow|$800000
  .dying
  JSL Sprite_CheckActive|$800000 : BCC .SpriteIsNotActive
    JSR Sprite_PolsVoice_Main
  .SpriteIsNotActive
  PLB
  RTL
}

Sprite_PolsVoice_Prep:
{
  PHB : PHK : PLB
  STZ.w SprDefl, X
  STZ.w SprTileDie, X
  STZ.w SprMiscB, X  ; hops left in the current chain
  STZ.w SprMiscD, X  ; set by a hit: the next hop goes away from Link
  STZ.w SprTimerF, X ; vertical speed
  ; Stagger the first hop so a group does not jump in step
  JSL GetRandomInt : AND.b #$1F : CLC : ADC.b #$20 : STA.w SprTimerC, X
  PLB
  RTL
}

; SprAction: 0 = sitting on the ground, 1 = in the air.
; SprTimerC: ground time left before the next hop.
; SprMiscB:  hops left in the current chain (the last one is the tall one).
; SprMiscD:  nonzero after a sword hit; the next hop goes away from Link.
; SprTimerF: vertical speed, used by Sprite_MoveAltitude.
Sprite_PolsVoice_Main:
{
  JSR PolsVoice_CheckForFluteSong

  ; Inline fast-exit for Sprite_DamageFlash_Long.
  LDA.w SprDeath, X : BNE .do_flash
    STZ.w SprFlash, X : BRA .after_flash
  .do_flash
    JSL Sprite_DamageFlash_Long|$800000
  .after_flash

  ; Fast-exit pre-guard for Sprite_CheckDamageToPlayerSameLayer (cadence + 32px AABB).
  LDA.w $037B : ORA.w SprDeath, X : BNE .after_touch
  LDA.b $EE : CMP.w SprFloor, X : BNE .after_touch
  TXA : EOR.b $1A : AND.b #$03 : BNE .after_touch
  LDA.b $22 : SEC : SBC.w SprX, X : CLC : ADC.b #$20 : CMP.b #$40 : BCS .after_touch
  LDA.b $20 : SEC : SBC.w SprY, X : CLC : ADC.b #$20 : CMP.b #$40 : BCS .after_touch
    %DoDamageToPlayerSameLayerOnContact()
  .after_touch

  ; Fast-exit pre-guard for Sprite_CheckDamageFromPlayer (P2-safe + $44 + 64px AABB).
  LDA.w SprDeath, X : BMI .no_hit
  LDA.b $EE : CMP.w SprFloor, X : BNE .no_hit
  LDA.l $7FF400 : CMP.b #$7C : BEQ .call_dmg
  LDA.b $44 : CMP.b #$80 : BEQ .no_hit
  LDA.b $22 : SEC : SBC.w SprX, X : CLC : ADC.b #$40 : CMP.b #$80 : BCS .no_hit
  LDA.b $20 : SEC : SBC.w SprY, X : CLC : ADC.b #$40 : CMP.b #$80 : BCS .no_hit
.call_dmg
  JSL Sprite_CheckDamageFromPlayer : BCC .no_hit
    ; A hit ends the chain and sends the next hop away from Link
    LDA.b #$01 : STA.w SprMiscD, X
    STZ.w SprMiscB, X
    LDA.b #!PolsVoice_HitPause : STA.w SprTimerC, X
  .no_hit

  ; Sprite_CheckIfRecoiling moves the sprite itself during knockback, so the
  ; hop code must not also move it. Gravity still applies if it was hit mid-air.
  LDA.w SprRecoil, X : BEQ .not_recoiling
    JSL Sprite_CheckIfRecoiling|$800000
    LDA.w SprRecoil, X : BEQ .not_recoiling
      JSR PolsVoice_Fall
      RTS
  .not_recoiling

  %SpriteJumpTable(PolsVoice_MoveAround,
                   PolsVoice_HopAround)

  ; Sitting on the ground between hops
  PolsVoice_MoveAround:
  {
    ; Wiggle slowly while resting, quickly just before a hop
    LDA.w SprFrame, X : CMP.b #$04 : BCC .frame_ok
      STZ.w SprFrame, X
    .frame_ok
    LDA.w SprTimerC, X : CMP.b #$0C : BCS .slow_wiggle
      %PlayAnimation(0,3,3)
      BRA .wiggle_done
    .slow_wiggle
    %PlayAnimation(0,3,10)
    .wiggle_done

    LDA.w SprTimerC, X : BNE .wait
      JSR PolsVoice_Launch
    .wait
    RTS
  }

  ; In the air
  PolsVoice_HopAround:
  {
    LDA.b #$04 : STA.w SprFrame, X

    JSL Sprite_Move|$800000
    JSL Sprite_BounceFromTileCollision|$800000

    JSR PolsVoice_Fall : BCC .aloft
      STZ.w SprXSpeed, X
      STZ.w SprYSpeed, X
      STZ.w SprFrame, X
      %GotoAction(0)

      ; Short pause inside a chain or before fleeing, longer rest after one
      LDA.w SprMiscB, X : ORA.w SprMiscD, X : BEQ .rest
        LDA.b #!PolsVoice_ChainPause : STA.w SprTimerC, X
        RTS
      .rest
      JSL GetRandomInt : AND.b #$1F : CLC : ADC.b #!PolsVoice_RestMin
      STA.w SprTimerC, X
      ; Rest half as long while Link is close
      JSR PolsVoice_IsPlayerNear : BCC .aloft
        LSR.w SprTimerC, X
    .aloft
    RTS
  }
}

; Leave the ground: pick a direction and a hop height.
PolsVoice_Launch:
{
  LDA.w SprMiscD, X : BEQ .not_fleeing
    STZ.w SprMiscD, X
    STZ.w SprMiscB, X
    LDA.b #!PolsVoice_FleeSpeed
    JSL Sprite_ApplySpeedTowardsPlayer
    JSL Sprite_InvertSpeed_XY
    LDA.b #!PolsVoice_BigHop
    BRA .lift_off
  .not_fleeing

  ; Start a new chain of two or three hops when the last one is used up
  LDA.w SprMiscB, X : BNE .in_chain
    JSL GetRandomInt : AND.b #$01 : CLC : ADC.b #$02 : STA.w SprMiscB, X
  .in_chain
  DEC.w SprMiscB, X

  ; Near Link: three hops in four are aimed at him. Otherwise wander.
  JSR PolsVoice_IsPlayerNear : BCC .wander
  JSL GetRandomInt : AND.b #$03 : BEQ .wander
    LDA.b #!PolsVoice_HopSpeed
    JSL Sprite_ApplySpeedTowardsPlayer
    BRA .aimed
  .wander
  JSL GetRandomInt : AND.b #$07 : TAY
  LDA.w .wander_x, Y : STA.w SprXSpeed, X
  LDA.w .wander_y, Y : STA.w SprYSpeed, X
  .aimed

  ; The last hop of a chain is the tall one
  LDA.w SprMiscB, X : BEQ .tall
    LDA.b #!PolsVoice_SmallHop
    BRA .lift_off
  .tall
  LDA.b #!PolsVoice_BigHop

  .lift_off
  STA.w SprTimerF, X
  LDA.b #$04 : STA.w SprFrame, X
  %GotoAction(1)
  RTS

  .wander_x
    db  14,  10,   0, -10, -14, -10,   0,  10
  .wander_y
    db   0,  10,  14,  10,   0, -10, -14, -10
}

; Apply vertical speed and gravity. Carry set on the frame it touches down.
PolsVoice_Fall:
{
  JSL Sprite_MoveAltitude|$800000
  DEC.w SprTimerF, X : DEC.w SprTimerF, X
  LDA.w SprHeight, X : BMI .landed
    CLC
    RTS
  .landed
  STZ.w SprHeight, X
  STZ.w SprHeightS, X
  STZ.w SprTimerF, X
  SEC
  RTS
}

; Carry set when Link is within !PolsVoice_NoticeRange (16-bit |dx| + |dy|).
PolsVoice_IsPlayerNear:
{
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b POSX
  BPL +
    EOR.w #$FFFF : INC A
  +
  STA.b $00
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b POSY
  BPL +
    EOR.w #$FFFF : INC A
  +
  CLC : ADC.b $00
  CMP.w #!PolsVoice_NoticeRange
  SEP #$20
  BCC .near
    CLC
    RTS
  .near
  SEC
  RTS
}

PolsVoice_CheckForFluteSong:
{
  ; If the player plays the flute, defeat via standard death sequence
  LDA.b SongFlag : BEQ +
    LDA.b #$06 : STA.w SprState, X
    LDA.b #$1F : STA.w SprTimerA, X
    PHX
    LDA.b #$09 : JSL SpriteSFX_QueueSFX3WithPan
    PLX
  +
  RTS
}

; =========================================================

Sprite_PolsVoice_Draw:
{
  JSL Sprite_PrepOamCoord|$800000 : BCC .on_screen
    SEC
    RTS
  .on_screen
  LDA.w SprState, X : CMP.b #$06 : BEQ .alloc_done
    JSL Sprite_OAM_AllocateDeferToPlayer|$800000
  .alloc_done
  LDA.w SprGfx, X : CLC : ADC.w SprFrame, X : CMP.b #$05 : BCC .frame_ok
    LDA.b #$00
  .frame_ok
  TAY
  LDA.w .start_index, Y : STA $06
  LDA.w SprState, X : CMP.b #$06 : BEQ .dying_flash
    LDA.w SprFlash, X : ASL A : BRA .apply_flash
  .dying_flash
    LDA.w SprFlash, X
  .apply_flash
  AND.b #$0E : STA $08
  ; Fast interior 1-tile emit for grounded frames 0..3 (x_off=0, y_off=0, size=$02).
  LDA .nbr_of_tiles, Y : BNE .slow_oam
  REP #$20
  LDA.b $00 : CMP.w #$00F1 : BCS .slow_oam_sep
  LDA.b $02 : CMP.w #$00E0 : BCS .slow_oam_sep
  SEP #$20
  PHX
  LDX.b $06
  LDA.b $00 : LDY.b #$00 : STA ($90), Y
  LDA.b $02 : INY : STA ($90), Y
  LDA .chr, X : INY : STA ($90), Y
  LDA .properties, X : EOR $08 : INY : STA ($90), Y
  LDA.b #$02 : LDY.b #$00 : STA ($92), Y
  PLX
  CLC
  RTS
.slow_oam_sep
  SEP #$20
.slow_oam
  PHX
  LDX .nbr_of_tiles, Y
  LDY.b #$00
  .nextTile
    PHX
    TXA : CLC : ADC $06
    PHA
    ASL A : TAX
    REP #$20
    LDA $00 : CLC : ADC .x_offsets, X : STA ($90), Y
    AND.w #$0100 : STA $0E
    INY
    LDA $02 : CLC : ADC .y_offsets, X : STA ($90), Y
    CLC : ADC #$0010 : CMP.w #$0100
    SEP #$20
    BCC .on_screen_y
      LDA.b #$F0 : STA ($90), Y : STA $0E
    .on_screen_y
    PLX
    INY
    LDA .chr, X : STA ($90), Y
    INY
    LDA .properties, X : EOR $08 : STA ($90), Y
    PHY
    TYA : LSR #2 : TAY
    LDA .sizes, X : ORA $0F : STA ($92), Y
    PLY : INY
    PLX : DEX : BPL .nextTile
  PLX
  CLC
  RTS

  .start_index
    db $00, $01, $02, $03, $04
  .nbr_of_tiles
    db 0, 0, 0, 0, 1
  .x_offsets
    dw 0
    dw 0
    dw 0
    dw 0
    dw 0, 0
  .y_offsets
    dw 0
    dw 0
    dw 0
    dw 0
    dw -4, -20
  .chr
    db $6C
    db $6A
    db $6C
    db $6A
    db $6E, $4E
  .properties
    db $3B
    db $3B
    db $3B
    db $7B
    db $3B, $3B
  .sizes
    db $02
    db $02
    db $02
    db $02
    db $02, $02
}
