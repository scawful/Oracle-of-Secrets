; =========================================================
; Sprite Properties
; =========================================================

!SPRID              = Sprite_ThunderGhost
!NbrTiles           = 07  ; 4 death poof + 3 body + 1 shadow (allocates 8 slots)
!Harmless           = 00  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 10  ; Number of Health the sprite have
!Damage             = 01  ; bump damage class 0-9 (Core/early_game_balance.asm): 01 = half heart
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 00  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 01 = small shadow, 00 = no shadow
!Shadow             = 00  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 00  ; Unused in this template (can be 0 to 7)
!Hitbox             = 09  ; 00 to 31, can be viewed in sprite draw tool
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
!TG_HOURS_RAM    = $7EE000 ; TimeState.Hours
!TG_PALB_SPR5A  = $7EC4A0 ; Back buffer SP5 Low
!TG_PAL_SPR5A   = $7EC6A0 ; Active CGRAM buffer SP5 Low
!TG_PALETTE_AUX1 = $1BECC5 ; ZSCustomOverworld Palette_SpriteAux1 (uses LoadDayNightPaletteEffect)

%Set_Sprite_Properties(Sprite_ThunderGhost_Prep, Sprite_ThunderGhost_Long)

; =========================================================

Sprite_ThunderGhost_Long:
{
  PHB : PHK : PLB
  ; Outdoors Day/Night guard: restore area SpriteAux1 SP-5 if Wayward/Guard shifted it.
  LDA.w SprState, X : CMP.b #$06 : BEQ .check_draw
  LDA.w SprAction, X : CMP.b #$03 : BCS .check_draw
    JSR ThunderGhost_SyncDayNightPal
  .check_draw
  ; Keep drawing the body while SpriteModule_Die ($0DD0 == 6) counts SprTimerA
  ; down from $1F to $0A (in Region A slots after SpriteDeath_DrawPoof).
  LDA.w SprState, X : CMP.b #$06 : BNE .draw
    LDA.w SprTimerA, X : CMP.b #$0A : BCC +
  .draw
  JSR Sprite_ThunderGhost_Draw : BCS +
  LDA.w SprAction, X : CMP.b #$03 : BCS +
    JSL Sprite_DrawShadow
  +
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    JSR Sprite_ThunderGhost_Main
  .SpriteIsNotActive
  PLB
  RTL
}

ThunderGhost_SyncDayNightPal:
{
  LDA.b $1B : BNE .done
  LDA.l WorkspaceNpc_Obj5PalTag : BNE .do_sync
  LDA.l HylianGuard_PalSynced : CMP.b #$FF : BNE .do_sync
  LDA.l !TG_HOURS_RAM : CMP.w SprMiscF, X : BEQ .done
.do_sync
  LDA.b #$00 : STA.l WorkspaceNpc_Obj5PalTag
  LDA.b #$FF : STA.l HylianGuard_PalSynced
  LDA.l !TG_HOURS_RAM : STA.w SprMiscF, X
  PHX : PHY : PHB
  PEA.w $1B1B : PLB : PLB
  JSL !TG_PALETTE_AUX1
  REP #$30
  LDX.w #$000C
-
    LDA.l !TG_PALB_SPR5A+2, X
    STA.l !TG_PAL_SPR5A+2, X
    DEX #2
    BPL -
  SEP #$30
  PLB : PLY : PLX
  INC.b $15
.done
  RTS
}

Sprite_ThunderGhost_Prep:
{
  PHB : PHK : PLB
  LDA.l Sword : BEQ +
    DEC A
  +
  TAY
  LDA.w .health, Y : STA.w SprHealth, X
  LDA.b #$08 : STA.w SprTimerB, X
  LDA.b #$08 : STA.w SprTimerA, X
  ; First cast is staggered by slot so a group does not fire in the same frame.
  TXA : AND.b #$03 : ASL #5 : CLC : ADC.b #$30 : STA.w SprTimerC, X
  STZ.w SprTimerD, X
  TXA : AND.b #$01 : STA.w SprMiscC, X
  STZ.w SprMiscD, X
  STZ.w SprMiscE, X
  LDA.b #$FF : STA.w SprMiscF, X
  PLB
  RTL

  .health
    db $06, $0A, $10, $18
}

; =========================================================

Sprite_ThunderGhost_Main:
{
  %SpriteJumpTable(ThunderGhostFaceForward,
                   ThunderGhostLeft,
                   ThunderGhostRight,
                   CastThunderLeft,
                   CastThunderRight)

  ThunderGhostFaceForward:
  {
    %PlayAnimation(0, 1, 16)
    JSR Sprite_ThunderGhost_Move
    RTS
  }

  ThunderGhostLeft:
  {
    %PlayAnimation(2, 3, 16)
    JSR Sprite_ThunderGhost_Move
    RTS
  }

  ThunderGhostRight:
  {
    %PlayAnimation(4, 5, 16)
    JSR Sprite_ThunderGhost_Move
    RTS
  }

  ; Bolt children. The spawn code picks the frame (6-9) from the flight direction.
  CastThunderLeft:
  CastThunderRight:
  {
    JSR ThunderBolt_Fly
    RTS
  }
}

; The bolt used to die on the tile it spawned on, including grass, because
; Sprite_CheckTileCollision flags many non-wall tiles. SprTimerC is a grace
; period. After that, only a projectile-solid tile (not shallow water) stops it.
ThunderBolt_Fly:
{
  JSL Sprite_CheckDamageToPlayer
  JSL Sprite_MoveLong
  LDA.w SprTimerA, X : BEQ .despawn
  LDA.w SprTimerC, X : BNE .alive
  JSR ThunderBolt_HitWall : BCS .despawn
  .alive
  RTS
  .despawn
  STZ.w SprState, X
  RTS
}

ThunderBolt_HitWall:
{
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  STA.w $0FD8
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  STA.w $0FDA
  SEP #$20
  JSL Probe_CheckTileSolidity : BCC .open
  LDA.w $0FA5 : CMP.b #$09 : BEQ .open
  SEC
  RTS
  .open
  CLC
  RTS
}

; SprMiscC = orbit direction (flips after each cast)
; SprMiscD = charge countdown (cast telegraph), SprMiscE = hover bob phase
; SprTimerC = cast cooldown, SprTimerD = recovery after a cast
Sprite_ThunderGhost_Move:
{
  JSL Sprite_DamageFlash_Long
  JSL Sprite_CheckIfRecoiling
  LDA.w SprRecoil, X : BEQ .not_recoiling
    ; Knocked back: no steering and no contact damage. A hit breaks the cast.
    LDA.w SprMiscD, X : BEQ +
      STZ.w SprMiscD, X
      LDA.b #$30 : STA.w SprTimerC, X
    +
    RTS
  .not_recoiling

  JSL Sprite_Move
  JSL Sprite_BounceFromTileCollision
  JSL Sprite_PlayerCantPassThrough

  ; Gentle hover bob cadence (8-step phase incremented every 4 frames)
  LDA.b $1A : AND.b #$03 : BNE .no_bob_step
    LDA.w SprMiscE, X : INC A : AND.b #$07 : STA.w SprMiscE, X
  .no_bob_step

  ; Charge: stand still facing Link for 40 frames, then release the fan.
  LDA.w SprMiscD, X : BEQ .not_charging
    ; Resolve a hit before the countdown can release the fan.
    JSL Sprite_CheckDamageFromPlayer : BCC .charge_tick
      STZ.w SprMiscD, X
      LDA.b #$30 : STA.w SprTimerC, X
      RTS
    .charge_tick
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    JSR ThunderGhost_FacePlayer
    DEC.w SprMiscD, X : BNE .contact_only
      JSL GetRandomInt : AND.b #$1F : CLC : ADC.b #$60 : STA.w SprTimerC, X
      LDA.b #$18 : STA.w SprTimerD, X
      LDA.w SprMiscC, X : EOR.b #$01 : STA.w SprMiscC, X
      PHX
      LDA.b #$2B : JSL SpriteSFX_QueueSFX2WithPan
      PLX
      JSR SpawnLightningAttack
    .contact_only
    JSL Sprite_CheckDamageToPlayer
    RTS

  .not_charging
  ; Recovery: hold still after the cast so Link has an opening.
  LDA.w SprTimerD, X : BEQ .not_recovering
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    JMP .damage_only
  .not_recovering

  ; Cooldown over and Link in range: start the charge (no random roll).
if defined("LENS_TRUESIGHT_API")
  JSL Lens_IsSpriteRevealed : BCS .cooldown_active
endif
  LDA.w SprTimerC, X : BNE .cooldown_active
    JSR ThunderGhost_DistToPlayer : CMP.b #$90 : BCS .cooldown_active
      LDA.b #$28 : STA.w SprMiscD, X
      PHX
      LDA.b #$27 : JSL SpriteSFX_QueueSFX3WithPan
      PLX
      STZ.w SprXSpeed, X
      STZ.w SprYSpeed, X
      JSR ThunderGhost_FacePlayer
      JMP .damage_only
  .cooldown_active

  LDA.w SprTimerA, X : BNE .Continue
    JSR ThunderGhost_FacePlayer
    LDA.b #$20 : STA.w SprTimerA, X
  .Continue

  LDA.b $1A : AND.b #$07 : BNE .skip_steer
    JSR ThunderGhost_DistToPlayer
    CMP.b #$2C : BCC .retreat
    CMP.b #$60 : BCS .approach
      ; Mid-range standoff ($2C..$5F): project approach vector and rotate 90 degrees to orbit
      LDA.b #$0C : JSL Sprite_ApplySpeedTowardsPlayer
      LDA.w SprXSpeed, X : PHA
      LDA.w SprMiscC, X : AND.b #$01 : BNE .orbit_ccw
        LDA.w SprYSpeed, X : EOR.b #$FF : INC A : STA.w SprXSpeed, X
        PLA : STA.w SprYSpeed, X
        BRA .skip_steer
      .orbit_ccw
        LDA.w SprYSpeed, X : STA.w SprXSpeed, X
        PLA : EOR.b #$FF : INC A : STA.w SprYSpeed, X
        BRA .skip_steer
    .retreat
      LDA.b #$0C : JSL Sprite_ApplySpeedTowardsPlayer
      LDA.w SprXSpeed, X : EOR.b #$FF : INC A : STA.w SprXSpeed, X
      LDA.w SprYSpeed, X : EOR.b #$FF : INC A : STA.w SprYSpeed, X
      BRA .skip_steer
    .approach
      LDA.b #$10 : JSL Sprite_ApplySpeedTowardsPlayer
  .skip_steer

  .damage_only
  JSL Sprite_CheckDamageFromPlayer
  JSL Sprite_CheckDamageToPlayer
  RTS
}

ThunderGhost_FacePlayer:
{
  JSL Sprite_IsToRightOfPlayer : CPY.b #$01 : BNE .ToRight
    %GotoAction(1)
    RTS
  .ToRight
  %GotoAction(2)
  RTS
}

; Three bolts: one aimed at Link, one rotated to each side (about 27 degrees).
; Each spawn stands alone, so a full sprite table only drops the bolts that
; do not fit.
SpawnLightningAttack:
{
  LDA.b #$00 : JSR ThunderGhost_SpawnBolt
  LDA.b #$01 : JSR ThunderGhost_SpawnBolt
  LDA.b #$02 : JSR ThunderGhost_SpawnBolt
  RTS
}

; A = fan slot (0 = aimed, 1 / 2 = rotated). X = ghost slot (preserved).
ThunderGhost_SpawnBolt:
{
  PHA
  LDA.b #Sprite_ThunderGhost
  JSL Sprite_SpawnDynamically : BPL .spawned
    PLA
    RTS
  .spawned
  ; Y = bolt slot. The bolt starts on the ghost; its art is centred on its hitbox.
  PLA : STA.w SprMiscA, Y
  LDA.w SprX, X : STA.w SprX, Y
  LDA.w SprXH, X : STA.w SprXH, Y
  LDA.w SprY, X : STA.w SprY, Y
  LDA.w SprYH, X : STA.w SprYH, Y
  LDA.w SprFloor, X : STA.w SprFloor, Y
  LDA.b #$02 : STA.w SprHitbox, Y
  LDA.b #$02 : STA.w SprNbrOAM, Y     ; 3 tiles
  LDA.b #$40 : STA.w SprGfxProps, Y
  LDA.b #$56 : STA.w SprDefl, Y
  LDA.b #$01 : STA.w SprTileDie, Y
  LDA.b #$FF : STA.w SprBulletproof, Y
  LDA.b #$40 : STA.w SprHealth, Y
  LDA.b #$03 : STA.w SprBump, Y       ; class 3: 1 heart / half / quarter by mail
  STA.w SprAction, Y : STA.w SprSubtype, Y
  LDA.b #$40 : STA.w SprTimerA, Y     ; lifetime: 64 frames (about 128 px)
  LDA.b #$0C : STA.w SprTimerC, Y     ; wall-check grace
  LDA.b #$00
  STA.w SprTimerB, Y
  STA.w SprCollision, Y
  STA.w SprXRound, Y
  STA.w SprYRound, Y
  STA.w SprGfx, Y

  PHX
  TYX
  LDA.b #$20 : JSL Sprite_ApplySpeedTowardsPlayer
  LDA.w SprMiscA, X : BEQ .aimed
    JSR ThunderBolt_RotateFan
  .aimed
  ; Frame 6 down-left, 7 down-right, 8 up-left, 9 up-right.
  LDA.b #$06 : STA.w SprFrame, X
  LDA.b #$03 : STA.w SprAction, X
  LDA.w SprXSpeed, X : BMI .flying_left
    INC.w SprFrame, X
    INC.w SprAction, X
  .flying_left
  LDA.w SprYSpeed, X : BPL .flying_down
    INC.w SprFrame, X : INC.w SprFrame, X
  .flying_down
  LDA.w SprAction, X : STA.w SprSubtype, X
  PLX
  RTS
}

; Rotate the bolt's speed vector with whole-number math (X = bolt slot).
; A = 1: (x - y/2, y + x/2)    A = 2: (x + y/2, y - x/2)
; Input components are at most 32, so the sums stay inside a signed byte.
ThunderBolt_RotateFan:
{
  PHA
  LDA.w SprXSpeed, X : CMP.b #$80 : ROR A : STA.b $00   ; x / 2, sign kept
  LDA.w SprYSpeed, X : CMP.b #$80 : ROR A : STA.b $01   ; y / 2, sign kept
  PLA : CMP.b #$01 : BNE .other_side
    LDA.w SprXSpeed, X : SEC : SBC.b $01 : STA.w SprXSpeed, X
    LDA.w SprYSpeed, X : CLC : ADC.b $00 : STA.w SprYSpeed, X
    RTS
  .other_side
  LDA.w SprXSpeed, X : CLC : ADC.b $01 : STA.w SprXSpeed, X
  LDA.w SprYSpeed, X : SEC : SBC.b $00 : STA.w SprYSpeed, X
  RTS
}

; =========================================================

Sprite_ThunderGhost_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    SEC
    RTS
  .on_screen
  LDA.w SprState, X : CMP.b #$06 : BEQ .alloc_done
    JSL Sprite_OAM_AllocateDeferToPlayer
  .alloc_done
  LDA.w SprGfx, X : CLC : ADC.w SprFrame, X : CMP.b #$0A : BCC +
    LDA.b #$00
  +
  TAY
  LDA.w .start_index, Y : STA $06
  LDA.w SprState, X : CMP.b #$06 : BEQ .dying_flash
    LDA.w SprFlash, X : ASL A : BRA .apply_flash
  .dying_flash
    LDA.w SprFlash, X
  .apply_flash
  AND.b #$0E : STA $08
  ; Ghost body only (SprAction < 3): hover bob + charge-up telegraph jitter/flicker
  LDA.w SprAction, X : CMP.b #$03 : BCS .no_body_fx
    LDA.w SprMiscE, X : AND.b #$07 : ASL A
    PHX
    TAX
    REP #$20
    LDA.w .bob_offsets, X
    CLC : ADC.b $02 : STA.b $02
    SEP #$20
    PLX
    ; Charge flicker: slow at first, fast in the last 16 frames before the cast.
    LDA.w SprMiscD, X : BEQ .no_body_fx
      CMP.b #$10 : BCS .slow_flicker
        LDA.b $1A : AND.b #$02 : BRA .test_flicker
      .slow_flicker
        LDA.b $1A : AND.b #$04
      .test_flicker
      BEQ .no_body_fx
        LDA.b $08 : EOR.b #$08 : STA.b $08
        REP #$20
        LDA.b $00 : EOR.w #$0001 : STA.b $00
        SEP #$20
  .no_body_fx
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

  .bob_offsets
  dw 0, -1, -2, -3, -2, -1, 0, 1

  .start_index
  db $00, $03, $06, $09, $0C, $0F, $12, $15, $18, $1B
  .nbr_of_tiles
  db 2, 2, 2, 2, 2, 2, 2, 2, 2, 2
  .x_offsets
  dw 0, 0, 8
  dw 8, 0, 0
  dw 0, 0, 8
  dw 0, 0, 8
  dw 0, 8, 0
  dw 0, 8, 0
  ; bolt frames 6-9, drawn on the bolt's own position
  dw 0, 4, -4
  dw 0, 4, 12
  dw 0, 4, -4
  dw 0, 4, 12
  .y_offsets
  dw -8, 0, -8
  dw -8, 0, -8
  dw 0, -8, -8
  dw 0, -8, -8
  dw 0, -8, -8
  dw 0, -8, -8
  dw 0, 12, 8
  dw 0, 12, 8
  dw 0, -4, 0
  dw 0, -4, 0
  .chr
  db $3A, $02, $3B
  db $3A, $02, $3B
  db $20, $00, $01
  db $22, $10, $11
  db $20, $00, $01
  db $22, $10, $11
  db $28, $2A, $2B
  db $28, $2A, $2B
  db $28, $2A, $2B
  db $28, $2A, $2B
  .properties
  db $2B, $2B, $2B
  db $6B, $6B, $6B
  db $2B, $2B, $2B
  db $2B, $2B, $2B
  db $6B, $6B, $6B
  db $6B, $6B, $6B
  db $2B, $2B, $2B
  db $6B, $6B, $6B
  db $AB, $AB, $AB
  db $EB, $EB, $EB
  .sizes
  db $00, $02, $00
  db $00, $02, $00
  db $02, $00, $00
  db $02, $00, $00
  db $02, $00, $00
  db $02, $00, $00
  db $02, $00, $00
  db $02, $00, $00
  db $02, $00, $00
  db $02, $00, $00
}
; 16-bit clamped Manhattan distance: A = min($FF, |SprX16 - POSX16| + |SprY16 - POSY16|).
ThunderGhost_DistToPlayer:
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
