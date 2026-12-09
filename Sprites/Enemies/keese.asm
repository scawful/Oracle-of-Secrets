; Keese and Vampire Bat Sprite
; Subtype:
;  00 - Ice
;  01 - Fire
;  02 - Vampire Bat

!SPRID              = $11
!NbrTiles           = 08  ; Number of tiles used in a frame
!Harmless           = 00  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 01  ; 1 HP (dies with standard death poof + prize drop)
!Damage             = 00  ; Bump damage class, not raw damage: 0 = quarter heart, 1 = half heart
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 00  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 01 = small shadow, 00 = no shadow
!Shadow             = 01  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 00  ; Unused in this template (can be 0 to 7)
!Hitbox             = 00  ; 00 to 31, can be viewed in sprite draw tool
!Persist            = 00  ; 01 = your sprite continue to live offscreen
!Statis             = 00  ; 00 = is sprite is alive?, (kill all enemies room)
!CollisionLayer     = 00  ; 01 = will check both layer for collision
!CanFall            = 00  ; 01 sprite can fall in hole, 01 = can't fall
!DeflectArrow       = 00  ; 01 = deflect arrows
!WaterSprite        = 00  ; 01 = can only walk shallow water
!Blockable          = 00  ; 01 = can be blocked by link's shield?
!Prize              = 03  ; 00-15 = the prize pack the sprite will drop from
!Sound              = 00  ; 01 = Play different sound when taking damage
!Interaction        = 00  ; ?? No documentation
!Statue             = 00  ; 01 = Sprite is statue
!DeflectProjectiles = 00  ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 00  ; 01 = Impervious to arrows
!ImpervSwordHammer  = 00  ; 01 = Impervious to sword and hammer attacks
!Boss               = 00  ; 00 = normal sprite, 01 = sprite is a boss

%Set_Sprite_Properties(Sprite_Keese_Prep, Sprite_Keese_Long)

; Flight tuning. Speed 16 is one pixel per frame; ranges are |dx| + |dy|.
!Keese_WakeRange   = $50  ; a rested, perched Keese takes off inside this
!Keese_SwoopRange  = $70  ; a flying Keese may dive at Link inside this
!Keese_SwoopSpeed  = 20
!Keese_SwoopTime   = 64   ; frames in one dive
!Keese_SwoopCommit = 40   ; the last frames of a dive fly straight (no re-aim)
!Keese_TrailTime   = $18  ; fire/ice trail time at the start of the straight part
!Keese_FlameLife   = $50  ; frames a fire Keese flame stays on the floor
!Keese_FlameCap    = 3    ; live flames per fire Keese
!Keese_RestTime    = $40  ; shortest perch before it can take off again

Sprite_Keese_Long:
{
  LDA.w SprSubtype, X : CMP.b #$03 : BNE .legacy_d4
  LDA.w ROOM : CMP.b #$46 : BNE .legacy_d4
  LDA.w ROOM+1 : BNE .legacy_d4
  JML D4Warden_Long
  .legacy_d4
  ; Bank $79 does not mirror low WRAM: run with DBR = $00 and read this
  ; file's tables (and vampire_bat.asm's) with long addressing.
  PHB : PEA.w $0000 : PLB : PLB
  LDA.w SprSubtype, X : CMP.b #$02 : BEQ .vampire_bat
    ; Keep drawing Keese while SpriteModule_Die ($0DD0 == 6) counts SprTimerA
    ; down from $1F to $0A (in Region A slots after SpriteDeath_DrawPoof).
    LDA.w SprState, X : CMP.b #$06 : BNE .keese_draw
      LDA.w SprTimerA, X : CMP.b #$0A : BCC .keese_check_active
    .keese_draw
    JSR Sprite_Keese_Draw : BCS .keese_check_active
      JSL Sprite_DrawShadow
    .keese_check_active
    JSL Sprite_CheckActive : BCC .SpriteIsNotActive
      JSR Sprite_Keese_Main
    .SpriteIsNotActive
    PLB
    RTL

  .vampire_bat
  ; Vampire Bat's draw routine calls Sprite_OAM_AllocateDeferToPlayer; keep it
  ; visible during pre-poof sparkles (>= $10) then yield before explosion ($0F).
  LDA.w SprState, X : CMP.b #$06 : BNE .bat_draw
    LDA.w SprTimerA, X : CMP.b #$10 : BCC .bat_done
  .bat_draw
  JSR Sprite_VampireBat_Draw
  JSL Sprite_DrawShadow
  JSL Sprite_CheckActive : BCC .bat_done
    JSR Sprite_VampireBat_Main
  .bat_done
  PLB
  RTL
}

Sprite_Keese_Prep:
{
  LDA.w SprSubtype, X : CMP.b #$03 : BNE .legacy_d4
  LDA.w ROOM : CMP.b #$46 : BNE .legacy_d4
  LDA.w ROOM+1 : BNE .legacy_d4
  JML D4Warden_Prep
  .legacy_d4
  PHB : PEA.w $0000 : PLB : PLB ; DBR = $00, see Sprite_Keese_Long
  JSL D4Warden_RestoreKeeseDamageTable_Long
  LDA.b #$80 : STA.w SprDefl, X
  LDA.b #$30 : STA.w SprTimerC, X
  LDA.w SprSubtype, X : CMP.b #$02 : BNE +
    LDA.b #$20 : STA.w SprHealth, X
    BRA ++
  +
  LDA.b #$03 : STA.w SprPrize, X
  STZ.w SprMiscE, X
  ; A Keese that Link never walks up to still takes off after 2 to 4 seconds
  JSL GetRandomInt : ORA.b #$80 : STA.w SprTimerD, X
  ++
  PLB
  RTL
}

; SprAction: 0 = perched, 1 = flying.
; SprMiscE:  flying leg, 0 = wander, 1 = dive at Link. (SprMiscB picks the
;            alternate sheet in the draw routine; do not use it for state.)
; SprTimerA: frames left in the current leg.
; SprTimerC: perched = rest left before it may take off; flying = trail time.
; SprTimerD: perched = time until it takes off anyway; flying = flight time.
Sprite_Keese_Main:
{
  LDA.w SprAction, X
  JSL JumpTableLocal

  dw Keese_Idle
  dw Keese_FlyAround

  Keese_Idle:
  {
    STZ.w SprFrame, X
    ; A perched Keese can be hit and hurts to touch
    JSL Sprite_CheckDamageToPlayer
    JSL Sprite_CheckDamageFromPlayer
    JSL Sprite_DamageFlash_Long

    LDA.w SprTimerC, X : BNE .stay
    LDA.w SprTimerD, X : BEQ .take_off
    JSR Keese_DistToPlayer : CMP.b #!Keese_WakeRange : BCS .stay
      .take_off
      LDA.b #$01 : STA.w SprAction, X
      ; 96 to 223 frames in the air
      JSL GetRandomInt : AND.b #$7F : CLC : ADC.b #$60 : STA.w SprTimerD, X
      STZ.w SprTimerA, X
      ; Counts as "just dived", so the first leg is a flutter, not a dive
      LDA.b #$01 : STA.w SprMiscE, X
    .stay
    RTS
  }

  Keese_FlyAround:
  {
    ; Flap faster while diving
    LDA.w SprMiscE, X : BEQ .slow_flap
      %PlayAnimation(0,5,4)
      BRA .flap_done
    .slow_flap
    %PlayAnimation(0,5,8)
    .flap_done

    JSL Sprite_CheckDamageToPlayer
    JSL Sprite_CheckDamageFromPlayer
    JSL Sprite_DamageFlash_Long

    JSL Sprite_BounceFromTileCollision
    ; A dive that hits a wall stops aiming and keeps the bounced heading
    LDA.w SprCollision, X : BEQ .no_wall
      STZ.w SprMiscE, X
    .no_wall

    LDA.w SprTimerA, X : BNE .leg_running
      JSR Keese_NextLeg
      LDA.w SprAction, X : BEQ .done ; perched
    .leg_running

    LDA.w SprMiscE, X : BEQ .move
      ; Dive: re-aim every 8 frames at first, then fly straight so a
      ; sidestep gets Link out of the way
      LDA.w SprTimerA, X : CMP.b #!Keese_SwoopCommit : BCC .committed
        AND.b #$07 : BNE .move
          LDA.b #!Keese_SwoopSpeed
          JSL Sprite_ApplySpeedTowardsPlayer
          BRA .move
      .committed
      CMP.b #!Keese_SwoopCommit-1 : BNE .move
        LDA.b #!Keese_TrailTime : STA.w SprTimerC, X
    .move
    JSR Sprite_Keese_Attack
    JSL Sprite_Move
    .done
    RTS
  }
}

; Pick the next leg of a flight, or perch when the flight time is used up.
Keese_NextLeg:
{
  LDA.w SprTimerD, X : BNE .keep_flying
    STZ.w SprAction, X
    STZ.w SprMiscE, X
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    STZ.w SprFrame, X
    LDA.b #!Keese_RestTime : STA.w SprTimerC, X
    JSL GetRandomInt : ORA.b #$80 : STA.w SprTimerD, X
    RTS
  .keep_flying

  ; Never two dives in a row, and only when Link is close enough to reach
  LDA.w SprMiscE, X : BNE .wander
  JSR Keese_DistToPlayer : CMP.b #!Keese_SwoopRange : BCS .wander
    LDA.b #$01 : STA.w SprMiscE, X
    LDA.b #!Keese_SwoopTime : STA.w SprTimerA, X
    LDA.b #!Keese_SwoopSpeed
    JSL Sprite_ApplySpeedTowardsPlayer
    RTS
  .wander
  STZ.w SprMiscE, X
  JSL GetRandomInt : AND.b #$07
  PHX
  TAX ; heading 0-7 (the tables are in bank $79: index them with X)
  LDA.l .wander_y, X : TAY
  LDA.l .wander_x, X
  PLX
  STA.w SprXSpeed, X
  TYA : STA.w SprYSpeed, X
  ; 32 to 63 frames
  JSL GetRandomInt : AND.b #$1F : CLC : ADC.b #$20 : STA.w SprTimerA, X
  RTS

  .wander_x
    db  12,   9,   0,  -9, -12,  -9,   0,   9
  .wander_y
    db   0,   9,  12,   9,   0,  -9, -12,  -9
}

; Lay a trail while SprTimerC runs. The Keese keeps its own heading: this
; only drops the fire or ice behind it.
Sprite_Keese_Attack:
{
  LDA.w SprTimerC, X : BEQ .done
    LDA.w SprSubtype, X : BEQ .ice
      ; Fire: one flame every 8 frames
      LDA.w SprTimerC, X : AND.b #$07 : BNE .done
        LDA.b #!Keese_FlameLife : STA.b $08
        LDA.b #!Keese_FlameCap : STA.b $09
        LDA.b #$10 : JSL BossKit_FxAtSprite : BCC .done
          PHX
          LDA.b #$2A : JSL SpriteSFX_QueueSFX2WithPan
          PLX
          RTS
    .ice
    JSL Sprite_SpawnSparkleGarnish
    JSL BlindLaser_SpawnTrailGarnish
  .done
  RTS
}

Sprite_Keese_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    SEC
    RTS
  .on_screen
  LDA.w SprState, X : CMP.b #$06 : BEQ .alloc_done
    JSL Sprite_OAM_AllocateDeferToPlayer
  .alloc_done

  LDA.w SprFrame, X : CMP.b #$06 : BCC .frame_ok
    LDA.b #$00
  .frame_ok
  TAY ; Animation Frame
  PHX
  TYX ; the tables are in bank $79: index them with X
  LDA.l .start_index, X : STA $06
  PLX
  LDA.w SprState, X : CMP.b #$06 : BEQ .dying_flash
    LDA.w SprFlash, X : ASL A : BRA .apply_flash
  .dying_flash
    LDA.w SprFlash, X
  .apply_flash
  AND.b #$0E : STA $08
  LDA.w SprMiscB, X : STA $09
  LDA.w SprSubtype, X : CMP.b #$01 : BNE +
    LDA.b #$0A : EOR $08 : STA $08
  +

  PHX
  TYX : LDA.l .nbr_of_tiles, X : TAX ;amount of tiles -1
  LDY.b #$00
  .nextTile

  PHX ; Save current Tile Index?

  TXA : CLC : ADC $06 ; Add Animation Index Offset

  PHA ; Keep the value with animation index offset?

  ASL A : TAX

  REP #$20

  LDA $00 : CLC : ADC.l .x_offsets, X : STA ($90), Y
  AND.w #$0100 : STA $0E
  INY
  LDA $02 : CLC : ADC.l .y_offsets, X : STA ($90), Y
  CLC : ADC #$0010 : CMP.w #$0100
  SEP #$20
  BCC .on_screen_y

  LDA.b #$F0 : STA ($90), Y ;Put the sprite out of the way
  STA $0E
  .on_screen_y

  PLX ; Pullback Animation Index Offset (without the *2 not 16bit anymore)
  INY

  ; If SprMiscA != 0, then use 4th sheet
  LDA.b $09 : BEQ +
    LDA.l .chr_2, X : STA ($90), Y
    JMP ++
  +
  LDA.l .chr, X : STA ($90), Y
  ++
  INY
  LDA.l .properties, X : EOR $08 : STA ($90), Y

  PHY

  TYA : LSR #2 : TAY

  LDA.l .sizes, X : ORA $0F : STA ($92), Y ; store size in oam buffer

  PLY : INY

  PLX : DEX : BPL .nextTile

  PLX
  CLC
  RTS

  .start_index
  db $00, $01, $03, $04, $06, $08
  .nbr_of_tiles
  db 0, 1, 0, 1, 1, 0
  .x_offsets
  dw 0
  dw -4, 4
  dw 0
  dw -4, 4
  dw -4, 4
  dw 0
  .y_offsets
  dw 0
  dw 0, 0
  dw 0
  dw 0, 0
  dw 0, 0
  dw 0
  .chr
  db $80
  db $A2, $A2
  db $82
  db $84, $84
  db $A4, $A4
  db $A0
  .chr_2
  db $C0
  db $E2, $E2
  db $C2
  db $C4, $C4
  db $E4, $E4
  db $E0
  .properties
  db $35
  db $35, $75
  db $35
  db $35, $75
  db $35, $75
  db $35
  .sizes
  db $02
  db $02, $02
  db $02
  db $02, $02
  db $02, $02
  db $02
}
; 16-bit clamped Manhattan distance: A = min($FF, |SprX16 - POSX16| + |SprY16 - POSY16|).
Keese_DistToPlayer:
{
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b POSX
  BPL +
    EOR.w #$FFFF : INC A
  +
  CMP.w #$0100 : BCS .far_ff
  STA.b $00
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b POSY
  BPL +
    EOR.w #$FFFF : INC A
  +
  CLC : ADC.b $00
  CMP.w #$0100 : BCC .ok
  .far_ff
    LDA.w #$00FF
  .ok
  SEP #$20
  RTS
}
