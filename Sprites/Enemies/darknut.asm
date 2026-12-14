; =========================================================
; Sprite Properties
; =========================================================

!SPRID              = Sprite_Darknut
!NbrTiles           = 07  ; 4 death poof + 3 body + 1 shadow (allocates 8 slots)
!Harmless           = 00  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 12  ; Number of Health the sprite have
!Damage             = 01  ; bump damage class 0-9 (Core/early_game_balance.asm): 01 = half heart
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 00  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 01 = small shadow, 00 = no shadow
!Shadow             = 00  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 00  ; Unused in this template (can be 0 to 7)
!Hitbox             = 12  ; 00 to 31, can be viewed in sprite draw tool
!Persist            = 00  ; 01 = your sprite continue to live offscreen
!Statis             = 00  ; 00 = is sprite is alive?, (kill all enemies room)
!CollisionLayer     = 00  ; 01 = will check both layer for collision
!CanFall            = 00  ; 01 sprite can fall in hole, 01 = can't fall
!DeflectArrow       = 00  ; 01 = deflect arrows
!WaterSprite        = 00  ; 01 = can only walk shallow water
!Blockable          = 00  ; 01 = can be blocked by link's shield?
!Prize              = 02  ; 00-15 = the prize pack the sprite will drop from
!Sound              = 00  ; 01 = Play different sound when taking damage
!Interaction        = 00  ; ?? No documentation
!Statue             = 00  ; 01 = Sprite is statue
!DeflectProjectiles = 00  ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 00  ; 01 = Impervious to arrows
!ImpervSwordHammer  = 00  ; 01 = Impervious to sword and hammer attacks
!Boss               = 00  ; 00 = normal sprite, 01 = sprite is a boss

%Set_Sprite_Properties(Sprite_Darknut_Prep, Sprite_Darknut_Long)

Sprite_Darknut_Long:
{
  JML .fast|$800000
.fast
  PHB : PHK : PLB
  ; Keep drawing the body while SpriteModule_Die ($0DD0 == 6) counts SprTimerA
  ; down from $1F to $0A (in Region A slots after SpriteDeath_DrawPoof).
  LDA.w SprState, X : CMP.b #$06 : BNE .draw
    LDA.w SprTimerA, X : CMP.b #$0A : BCC .dying
  .draw
  JSR Sprite_Darknut_Draw : BCS .dying
    JSL Sprite_DrawShadow|$800000
  .dying
  JSL Sprite_CheckActive|$800000 : BCC .SpriteIsNotActive
    JSR Sprite_Darknut_Main
  .SpriteIsNotActive
  PLB
  RTL
}

Sprite_Darknut_Prep:
{
  PHB : PHK : PLB
  LDA.l Sword : BEQ +
    DEC A
  +
  AND.b #$03 : TAY
  LDA.w .health, Y : STA.w SprHealth, X
if !DISABLE_MASKS == 0
  ; Subtype 1 = armored (Masks/garo_mask.asm); subtype 0 is unchanged.
  JSL Darknut_PrepDefense
else
  LDA.b #$80 : STA.w SprDefl, X
  LDA.b #%01100000 : STA.w SprTileDie, X
endif
  STZ.w SprMiscA, X
  STZ.w SprMiscD, X
  STZ.w SprMiscF, X
  STZ.w SprTimerE, X
  ; Stagger the first patrol turn per slot so a group does not move in step.
  TXA : ASL #3 : CLC : ADC.b #$20 : STA.w SprTimerC, X
  JSL GetRandomInt : AND.b #$03 : JSR Darknut_SetFacing
  PLB
  RTL

  ; Three sword hits at sword levels 1-3, two at level 4.
  .health
    db $06, $0C, $14, $20
}

; State:
;   SprAction (= SprMiscC = SprMiscE)  facing: 0 right, 1 left, 2 down, 3 up
;   SprTimerD   alert timer (0 = patrol)
;   SprMiscA    attack phase: 0 none, 1 wind-up, 2 lunge, 3 recover (guard down)
;   SprTimerC   attack phase timer / patrol segment timer
;   SprTimerE   lunge cooldown
;   SprMiscD    frames until the next re-face; $11+ = sliding along a wall
;   SprMiscF    patrol: 0 walking, 1 standing
!Darknut_WalkSpeed     = $06
!Darknut_StalkSpeed    = $0C
!Darknut_StrafeSpeed   = $08
!Darknut_BackstepSpeed = $06
!Darknut_LungeSpeed    = $20
!Darknut_WindupTime    = 14
!Darknut_LungeTime     = 18
!Darknut_RecoverTime   = 28
!Darknut_LungeCooldown = $30
!Darknut_ClinkCooldown = $18
!Darknut_HoldRange     = $18  ; stop advancing this close to Link
!Darknut_LungeRange    = $38  ; lunge when Link is nearer than this, in front
!Darknut_LungeAcross   = $0C  ; ... and this close to the sword's lane
!Darknut_PauseTime     = $20
!Darknut_WalkBump      = $01  ; bump damage class: half heart
!Darknut_LungeBump     = $03  ; bump damage class: one heart in green mail

Sprite_Darknut_Main:
{
  ; Line-of-sight probe, throttled to every 8th frame per slot. It runs while
  ; the alert timer is low so a Darknut that still sees Link never drops out.
  LDA.w SprTimerD, X : CMP.b #$20 : BCS .no_probe
  TXA : EOR.b $1A : AND.b #$07 : BNE .no_probe
    JSR Darknut_CheckLineOfSight : BCC .no_probe
      LDA.w SprTimerD, X : BNE .already_alert
        PHX
        LDA.b #$04 : JSL SpriteSFX_QueueSFX3WithPan
        PLX
      .already_alert
      LDA.b #$90 : STA.w SprTimerD, X
  .no_probe

  ; Inline fast-exit for Sprite_DamageFlash_Long on non-flashing frames.
  LDA.w SprDeath, X : BNE .do_flash
    STZ.w SprFlash, X : BRA .after_flash
  .do_flash
    JSL Sprite_DamageFlash_Long|$800000
  .after_flash

  ; Sword clash: two points on the blade (tip, middle) are checked every frame.
  ; The guard is down during the recover phase after a lunge (SprMiscA = 3).
  LDA.w SprRecoil, X : PHA
  LDA.w SprMiscA, X : CMP.b #$03 : BEQ .guard_down
if defined("HYLIAN_GUARD_NMI_UPLOAD")
    JSL Darknut_ParryWeapon|$800000
else
    LDA.b #$00 : JSL Sprite_Darknut_WeaponHitbox
    JSL Guard_ParrySwordAttacks
    LDA.b #$01 : JSL Sprite_Darknut_WeaponHitbox
    JSL Guard_ParrySwordAttacks
endif
  .guard_down
  PLA : BNE .no_clink
  LDA.w SprRecoil, X : BEQ .no_clink
    ; A clink cancels the attack, keeps the Darknut alert, delays its next lunge.
    JSR Darknut_CancelAttack
    LDA.b #$FF : STA.w SprTimerD, X
    LDA.b #!Darknut_ClinkCooldown : STA.w SprTimerE, X
  .no_clink

  LDA.w SprRecoil, X : BEQ .not_recoiling
    JSL Sprite_CheckIfRecoiling|$800000
    LDA.w SprRecoil, X : BEQ .not_recoiling
      JSR Darknut_CancelAttack
      RTS
  .not_recoiling

  ; Skip Sprite_Move + heavy Sprite_CheckTileCollision (~6k mc) when stationary,
  ; and skip Sprite_CheckTileCollision on unobstructed subpixel-only frames where
  ; (SprX, SprY) did not change (~62.5% of walking frames at WalkSpeed=$06).
  LDA.w SprXSpeed, X : ORA.w SprYSpeed, X : BEQ .stationary_move
    LDA.w SprX, X : STA.b $00
    LDA.w SprY, X : STA.b $01
    JSL Sprite_Move|$800000
    LDA.w SprCollision, X : BNE .do_tile_col
    LDA.w SprX, X : CMP.b $00 : BNE .do_tile_col
    LDA.w SprY, X : CMP.b $01 : BEQ .after_tile_col
  .do_tile_col
    JSL Sprite_CheckTileCollision
    BRA .after_tile_col
  .stationary_move
    STZ.w SprCollision, X
  .after_tile_col

  ; Taking damage triggers alert (fast-exit on non-attack or >64px frames; P2-safe).
  LDA.w SprDeath, X : BMI .no_hit
  LDA.b $EE : CMP.w SprFloor, X : BNE .no_hit
  LDA.l $7FF400 : CMP.b #$7C : BEQ .call_dmg
  LDA.b $44 : CMP.b #$80 : BEQ .no_hit
  LDA.b $22 : SEC : SBC.w SprX, X : CLC : ADC.b #$40 : CMP.b #$80 : BCS .no_hit
  LDA.b $20 : SEC : SBC.w SprY, X : CLC : ADC.b #$40 : CMP.b #$80 : BCS .no_hit
.call_dmg
if !DISABLE_MASKS == 0
  JSL Darknut_CheckDamage : BCC .no_hit ; armored: Garo counter only
else
  JSL Sprite_CheckDamageFromPlayer : BCC .no_hit
endif
    LDA.b #$FF : STA.w SprTimerD, X
    JSR Darknut_CancelAttack
  .no_hit
  ; Fast-exit pre-guard for Sprite_CheckDamageToPlayer (exact cadence + 36px AABB).
  LDA.w $037B : ORA.w SprDeath, X : BNE .after_touch
  TXA : EOR.b $1A : AND.b #$03 : BNE .after_touch
  LDA.b $22 : SEC : SBC.w SprX, X : CLC : ADC.b #$24 : CMP.b #$48 : BCS .after_touch
  LDA.b $20 : SEC : SBC.w SprY, X : CLC : ADC.b #$24 : CMP.b #$48 : BCS .after_touch
    JSL Sprite_CheckDamageToPlayer
  .after_touch

  ; SprTimerA triggers chase (used by vanilla guard routines)
  LDA.w SprTimerA, X : BEQ .no_hurry
    LDA.b #$90 : STA.w SprTimerD, X
  .no_hurry

  LDA.w SprMiscA, X : BEQ .no_attack
    JSR Darknut_Attack
    BRA .animate
  .no_attack
  LDA.w SprTimerD, X : BEQ .calm
    JSR Darknut_Stalk
    BRA .animate
  .calm
  JSR Darknut_Patrol
  .animate
  JSR Darknut_SyncFrame

  ; Darknut_SyncFrame already clamps SprFrame into the 2-frame pair for SprAction
  ; (0=R:6-7, 1=L:4-5, 2=D:2-3, 3=U:0-1); toggle LSB every 10 frames directly.
  LDA.w SprTimerB, X : BNE .anim_done
    LDA.b #10 : STA.w SprTimerB, X
    LDA.w SprFrame, X : EOR.b #$01 : STA.w SprFrame, X
  .anim_done
  RTS
}

; Clamp SprFrame into the 2-frame pair matching SprAction (0=R:6-7, 1=L:4-5, 2=D:2-3, 3=U:0-1).
Darknut_SyncFrame:
{
  LDA.w SprAction, X : AND.b #$03 : TAY
  LDA.w .base_frame, Y : STA.b $00
  LDA.w SprFrame, X : CMP.b $00 : BCC .reset
  SEC : SBC.b $00 : CMP.b #$02 : BCC .ok
.reset
  LDA.b $00 : STA.w SprFrame, X
.ok
  RTS
.base_frame
  db $06, $04, $02, $00
}

; 16-bit line-of-sight prober with 7-step tile solidity raycast.
; Out: Carry set if Link is spotted with clear LOS, clear otherwise. X preserved.
Darknut_CheckLineOfSight:
{
  LDA.b $55 : BEQ .no_cape ; Link invisible under Magic Cape
    CLC : RTS
.no_cape
  LDA.b $1B : BEQ .layer_ok ; Overworld has no indoor floor split
    LDA.w SprFloor, X : CMP.b $EE : BEQ .layer_ok
      CLC : RTS
.layer_ok
  ; 16-bit signed dx = LinkX - SprX ($00), dy = LinkY - SprY ($02)
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  EOR.w #$FFFF : INC A : CLC : ADC.b $22 : STA.b $00
  CLC : ADC.w #$007F : CMP.w #$00FF : BCS .no_sight_16
  SEP #$20

  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  EOR.w #$FFFF : INC A : CLC : ADC.b $20 : STA.b $02
  CLC : ADC.w #$007F : CMP.w #$00FF : BCS .no_sight_16

  ; Close proximity (< 24px on both axes) senses Link regardless of facing
  LDA.b $00 : CLC : ADC.w #$0017 : CMP.w #$002F : BCS .check_facing
  LDA.b $02 : CLC : ADC.w #$0017 : CMP.w #$002F : BCC .in_cone

.check_facing
  SEP #$20
  LDA.w SprAction, X : AND.b #$03
  BEQ .face_right
  CMP.b #$01 : BEQ .face_left
  CMP.b #$02 : BEQ .face_down
.face_up
  REP #$20
  LDA.b $02 : BEQ .in_cone : BPL .no_sight_16
  BRA .in_cone
.face_down
  REP #$20
  LDA.b $02 : BMI .no_sight_16
  BRA .in_cone
.face_left
  REP #$20
  LDA.b $00 : BEQ .in_cone : BPL .no_sight_16
  BRA .in_cone
.face_right
  REP #$20
  LDA.b $00 : BPL .in_cone
.no_sight_16
  SEP #$20
.no_sight
  CLC
  RTS

.in_cone
  ; Signed step_x = dx / 8 ($08), step_y = dy / 8 ($0A)
  LDA.b $00
  CMP.w #$8000 : ROR A
  CMP.w #$8000 : ROR A
  CMP.w #$8000 : ROR A
  STA.b $08
  LDA.b $02
  CMP.w #$8000 : ROR A
  CMP.w #$8000 : ROR A
  CMP.w #$8000 : ROR A
  STA.b $0A

  ; Preserve cached sprite world coordinates around Probe_CheckTileSolidity
  LDA.w $0FD8 : PHA
  LDA.w $0FDA : PHA

  ; Start ray at sprite center (SprX+8, SprY+8) in $0C/$0E
  SEP #$20
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  CLC : ADC.w #$0008 : STA.b $0C
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  CLC : ADC.w #$0008 : STA.b $0E
  SEP #$20

  LDY.b #$07 ; 7 interior sample points (1/8 .. 7/8)
.ray_loop
  REP #$20
  LDA.b $0C : CLC : ADC.b $08 : STA.b $0C : STA.w $0FD8
  LDA.b $0E : CLC : ADC.b $0A : STA.b $0E : STA.w $0FDA
  SEP #$20
  PHY
  JSL Probe_CheckTileSolidity
  PLY
  BCC .step_clear
    LDA.w $0FA5 : CMP.b #$09 : BNE .blocked ; deep water does not block sight
.step_clear
  DEY : BNE .ray_loop

  REP #$20
  PLA : STA.w $0FDA
  PLA : STA.w $0FD8
  SEP #$20
  SEC
  RTS

.blocked
  REP #$20
  PLA : STA.w $0FDA
  PLA : STA.w $0FD8
  SEP #$20
  CLC
  RTS
}

; A = facing (0 = right, 1 = left, 2 = down, 3 = up).
Darknut_SetFacing:
{
  STA.w SprAction, X
  STA.w SprMiscC, X
  STA.w SprMiscE, X
  RTS
}

; A = speed, Y = direction. Writes only the axis that direction lies on.
Darknut_SetDirSpeed:
{
  CPY.b #$02 : BCS .vertical
    CPY.b #$01 : BNE .store_x
      EOR.b #$FF : INC A
    .store_x
    STA.w SprXSpeed, X
    RTS
  .vertical
  CPY.b #$03 : BNE .store_y
    EOR.b #$FF : INC A
  .store_y
  STA.w SprYSpeed, X
  RTS
}

; A = speed. Walk straight along the current facing.
Darknut_MoveFacing:
{
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  LDY.w SprAction, X
  JMP Darknut_SetDirSpeed
}

Darknut_CancelAttack:
{
  STZ.w SprMiscA, X
  STZ.w SprMiscD, X
  LDA.b #!Darknut_WalkBump : STA.w SprBump, X
  RTS
}

; Pick a facing that differs from the current one.
Darknut_RandomFacing:
{
  JSL GetRandomInt : AND.b #$03
  CMP.w SprAction, X : BNE .differs
    EOR.b #$01
  .differs
  JMP Darknut_SetFacing
}

; Out: $04 = |dx| (capped $FF), $05 = |dy|, $06 = Link's side on X
; (0 right, 1 left), $07 = Link's side on Y (2 below, 3 above).
Darknut_LinkDeltas:
{
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $22 : STA.b $08
  BPL .dx_positive
    EOR.w #$FFFF : INC A
  .dx_positive
  CMP.w #$0100 : BCC .dx_ok
    LDA.w #$00FF
  .dx_ok
  STA.b $0C
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b $20 : SEC : SBC.w #$0008 : STA.b $0A
  BPL .dy_positive
    EOR.w #$FFFF : INC A
  .dy_positive
  CMP.w #$0100 : BCC .dy_ok
    LDA.w #$00FF
  .dy_ok
  STA.b $0E
  SEP #$20
  LDA.b $0C : STA.b $04
  LDA.b $0E : STA.b $05
  LDY.b #$00
  LDA.b $09 : BMI .link_right
    INY
  .link_right
  STY.b $06
  LDY.b #$02
  LDA.b $0B : BMI .link_below
    INY
  .link_below
  STY.b $07
  RTS
}

; Face Link along the axis he is farther away on; the current axis keeps an
; 8 px advantage so the Darknut does not flip facing on a diagonal.
Darknut_FaceLink:
{
  LDA.w SprAction, X : CMP.b #$02 : BCS .facing_vertical
    LDA.b $04 : CLC : ADC.b #$08 : BCS .horizontal
    CMP.b $05 : BCC .vertical
  .horizontal
  LDA.b $06
  JMP Darknut_SetFacing
  .facing_vertical
  LDA.b $05 : CLC : ADC.b #$08 : BCS .vertical
  CMP.b $04 : BCC .horizontal
  .vertical
  LDA.b $07
  JMP Darknut_SetFacing
}

; Alerted: keep the sword pointed at Link, close to sword range, side-step into
; his lane, slide along walls, lunge when he stands in front of the blade.
Darknut_Stalk:
{
  JSR Darknut_LinkDeltas
  LDA.w SprMiscD, X : BNE .keep_facing
    JSR Darknut_FaceLink
    LDA.b #$10 : STA.w SprMiscD, X
    BRA .faced
  .keep_facing
  DEC.w SprMiscD, X
  .faced
  ; $08 = distance along the facing, $09 = across it,
  ; $0A = Link's side along it, $0B = Link's side across it.
  LDA.w SprAction, X : CMP.b #$02 : BCS .map_vertical
    LDA.b $04 : STA.b $08
    LDA.b $05 : STA.b $09
    LDA.b $06 : STA.b $0A
    LDA.b $07 : STA.b $0B
    BRA .mapped
  .map_vertical
  LDA.b $05 : STA.b $08
  LDA.b $04 : STA.b $09
  LDA.b $07 : STA.b $0A
  LDA.b $06 : STA.b $0B
  .mapped
  LDY.w SprAction, X
  LDA.w SprCollision, X : AND.w Darknut_FacingBit, Y : BEQ .no_wall
    LDA.w SprMiscD, X : CMP.b #$11 : BCC .start_slide
      ; Already sliding and blocked again: turn around.
      TYA : EOR.b #$01 : JSR Darknut_SetFacing
      BRA .slide
    .start_slide
    LDA.b $0B : JSR Darknut_SetFacing
    LDA.b #$20 : STA.w SprMiscD, X
    BRA .slide
  .no_wall
  LDA.w SprMiscD, X : CMP.b #$11 : BCC .not_sliding
    .slide
    LDA.b #!Darknut_StalkSpeed
    JMP Darknut_MoveFacing
  .not_sliding
  ; Lunge when Link stands in the lane in front of the sword.
  LDA.w SprTimerE, X : BNE .no_lunge
  LDA.b $0A : CMP.w SprAction, X : BNE .no_lunge
  LDA.b $09 : CMP.b #!Darknut_LungeAcross : BCS .no_lunge
  LDA.b $08 : CMP.b #!Darknut_LungeRange : BCS .no_lunge
    LDA.b #$01 : STA.w SprMiscA, X
    LDA.b #!Darknut_WindupTime : STA.w SprTimerC, X
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    RTS
  .no_lunge
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  LDA.b $0A : CMP.w SprAction, X : BNE .no_advance
  LDA.b $08 : CMP.b #!Darknut_HoldRange : BCC .no_advance
    LDY.w SprAction, X
    LDA.b #!Darknut_StalkSpeed : JSR Darknut_SetDirSpeed
  .no_advance
  LDA.b $09 : CMP.b #$04 : BCC .no_strafe
    LDY.b $0B
    LDA.b #!Darknut_StrafeSpeed : JSR Darknut_SetDirSpeed
  .no_strafe
  RTS
}

; Lunge attack: wind-up (step back) -> lunge -> recover (guard down).
Darknut_Attack:
{
  LDA.w SprMiscA, X : CMP.b #$02 : BEQ .lunge
  BCS .recover
  ; Phase 1, wind-up: hold the frame and step back so the lunge reads.
  LDA.b #$02 : STA.w SprTimerB, X
  LDA.w SprTimerC, X : BEQ .start_lunge
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    LDA.w SprAction, X : EOR.b #$01 : TAY
    LDA.b #!Darknut_BackstepSpeed
    JMP Darknut_SetDirSpeed
  .start_lunge
  INC.w SprMiscA, X
  LDA.b #!Darknut_LungeTime : STA.w SprTimerC, X
  LDA.b #!Darknut_LungeBump : STA.w SprBump, X
  PHX
  LDA.b #$02 : JSL SpriteSFX_QueueSFX2WithPan
  PLX
  .lunge
  ; Phase 2: charge straight ahead until time runs out or a wall stops it.
  LDA.w SprTimerB, X : CMP.b #$04 : BCC .fast_anim
    LDA.b #$03 : STA.w SprTimerB, X
  .fast_anim
  LDY.w SprAction, X
  LDA.w SprCollision, X : AND.w Darknut_FacingBit, Y : BNE .end_lunge
  LDA.w SprTimerC, X : BEQ .end_lunge
    LDA.b #!Darknut_LungeSpeed
    JMP Darknut_MoveFacing
  .end_lunge
  LDA.b #$03 : STA.w SprMiscA, X
  LDA.b #!Darknut_RecoverTime : STA.w SprTimerC, X
  LDA.b #!Darknut_WalkBump : STA.w SprBump, X
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  RTS
  .recover
  ; Phase 3: guard down. Frozen, cannot parry, sword deals no damage.
  LDA.b #$02 : STA.w SprTimerB, X
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  LDA.w SprTimerC, X : BNE .still_recovering
    JSR Darknut_CancelAttack
    JSL GetRandomInt : AND.b #$1F : CLC : ADC.b #!Darknut_LungeCooldown : STA.w SprTimerE, X
  .still_recovering
  RTS
}

; Calm: walk a segment, stand and glance in a new direction, repeat.
Darknut_Patrol:
{
  STZ.w SprMiscD, X
  LDA.w SprMiscF, X : BNE .paused
    LDY.w SprAction, X
    LDA.w SprCollision, X : AND.w Darknut_FacingBit, Y : BEQ .no_wall
      JSR Darknut_RandomFacing
      BRA .walk
    .no_wall
    LDA.w SprTimerC, X : BNE .walk
      INC.w SprMiscF, X
      LDA.b #!Darknut_PauseTime : STA.w SprTimerC, X
      BRA .stand
    .walk
    LDA.b #!Darknut_WalkSpeed
    JMP Darknut_MoveFacing
  .paused
  LDA.w SprTimerC, X : BEQ .resume
  CMP.b #$10 : BNE .stand
    JSR Darknut_RandomFacing
  .stand
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  LDA.b #$02 : STA.w SprTimerB, X
  RTS
  .resume
  STZ.w SprMiscF, X
  JSL GetRandomInt : AND.b #$3F : CLC : ADC.b #$30 : STA.w SprTimerC, X
  LDA.b #!Darknut_WalkSpeed
  JMP Darknut_MoveFacing
}

Sprite_Darknut_Draw:
{
  JSL Sprite_PrepOamCoord|$800000 : BCC .on_screen
    SEC
    RTS
  .on_screen
  LDA.w SprState, X : CMP.b #$06 : BEQ .alloc_done
    JSL Sprite_OAM_AllocateDeferToPlayer|$800000
  .alloc_done

  LDA.w SprGfx, X : CLC : ADC $0D90, X : CMP.b #$08 : BCC .frame_ok
    LDA.b #$00
  .frame_ok
  TAY ; Animation Frame
  LDA DarknutDrawStartIndex, Y : STA $06
if !DISABLE_MASKS == 0
  JSL Darknut_DrawFlash ; armored subtype sets armor bit ($02) in $08
  LDA.b $08 : AND.b #$02 : STA.b $07
  LDA.w SprState, X : CMP.b #$06 : BEQ .dying_flash
    LDA.w SprFlash, X : ASL A : BRA .apply_flash
  .dying_flash
    LDA.w SprFlash, X
  .apply_flash
  AND.b #$0E : EOR.b $07 : STA.b $08
else
  LDA.w SprState, X : CMP.b #$06 : BEQ .dying_flash_no_mask
    LDA.w SprFlash, X : ASL A : BRA .apply_flash_no_mask
  .dying_flash_no_mask
    LDA.w SprFlash, X
  .apply_flash_no_mask
  AND.b #$0E : STA.b $08
endif
if defined("ABYSS_GBC_ENEMIES_NMI_DEFINED")
  ; Every Darknut .properties byte uses palette $08 (SP4); in Abyss ($7EF3CA==$40)
  ; AbyssGbcEnm_Darknut_FixProp remaps $08 -> $02 (SP1) == EOR #$0A (hoisted out of tile loop).
  LDA.l $7EF3CA : CMP.b #$40 : BNE .not_abyss_pal
    LDA.b $08 : EOR.b #$0A : STA.b $08
    ; Abyss sheet $8E holds the GBC knight in its own layout (one 16x16 per frame).
    TYA : JSL AbyssGbcEnm_Darknut_DrawBody
    CLC
    RTS
  .not_abyss_pal
endif

if defined("CASTLE_DARKNUT_LAYOUT")
  ; Keep the original six-byte footprint and all subsequent entry points.
  JMP.w CastleDarknut_SelectLayout : NOP #3
else
  PHX
  LDX DarknutDrawTileCounts, Y ;amount of tiles -1
  LDY.b #$00
endif
  .nextTile

  PHX ; Save current Tile Index?

  TXA : CLC : ADC $06 ; Add Animation Index Offset

  PHA ; Keep the value with animation index offset?

  ASL A : TAX

  REP #$20

  LDA $00 : CLC : ADC DarknutDrawXOffsets, X : STA ($90), Y
  AND.w #$0100 : STA $0E
  INY
  LDA $02 : CLC : ADC DarknutDrawYOffsets, X : STA ($90), Y
  CLC : ADC #$0010 : CMP.w #$0100
  SEP #$20
  BCC .on_screen_y

  LDA.b #$F0 : STA ($90), Y ;Put the sprite out of the way
  STA $0E
  .on_screen_y

  PLX ; Pullback Animation Index Offset (without the *2 not 16bit anymore)
  INY
  LDA .chr, X : STA ($90), Y
  INY
  LDA .properties, X
  EOR $08 : STA ($90), Y

  PHY

  TYA : LSR #2 : TAY

  LDA.w .sizes, X : ORA $0F : STA ($92), Y ; store size in oam buffer

  PLY : INY

  PLX : DEX : BPL .nextTile

  PLX
  CLC
  RTS

  .chr
  db $EF, $E6, $FF
  db $EF, $E6, $FF
  db $E2, $EF, $FF
  db $E2, $EF, $FF
  db $E0, $E8
  db $E4, $E8
  db $E0, $E8
  db $E4, $E8
  .properties
  db $B9, $39, $B9
  db $B9, $79, $B9
  db $39, $39, $39
  db $79, $39, $39
  db $39, $79
  db $39, $79
  db $79, $39
  db $79, $39
  .sizes
  db $00, $02, $00
  db $00, $02, $00
  db $02, $00, $00
  db $02, $00, $00
  db $02, $02
  db $02, $02
  db $02, $02
  db $02, $02
}

DarknutDrawStartIndex:
  db $00, $03, $06, $09, $0C, $0E, $10, $12
DarknutDrawTileCounts:
  db 2, 2, 2, 2, 1, 1, 1, 1
DarknutDrawXOffsets:
  dw 0, 0, 0
  dw 0, 0, 0
  dw 0, 0, 0
  dw 0, 0, 0
  dw 0, -12
  dw 0, -12
  dw 0, 12
  dw 0, 12
DarknutDrawYOffsets:
  dw -4, 0, -12
  dw -4, 0, -12
  dw 0, 12, 20
  dw 0, 12, 20
  dw 0, 8
  dw 0, 8
  dw 0, 8
  dw 0, 8

; Sword clash points relative to the sprite, two per facing (tip, middle).
; Index = facing * 2 + point: right, left, down, up.
DarknutWeaponBoxX:
  db 23, 15, -9, -1, 3, 3, 3, 3
DarknutWeaponBoxY:
  db 15, 15, 15, 15, 23, 15, -10, -3

; SprCollision bit for a wall in front of each facing.
Darknut_FacingBit:
  db $01, $02, $04, $08
