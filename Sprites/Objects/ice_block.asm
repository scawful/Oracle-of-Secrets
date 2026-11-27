; =========================================================
; Pushable Ice Block
; =========================================================
; Glacia chute layouts use pit-only recovery. Other rooms retain sword reset.
; A sliding puzzle block that Link can push in cardinal directions.
; The block slides until it hits a wall or lands on a switch tile.
;
; Key Mechanics:
; - Direction Locking: Once Link starts pushing, the direction is locked
;   in SprMiscA until the block stops moving (speed = 0).
; - Side Validation: Link must be on the opposite side of the block from
;   the direction he's facing. Uses Sprite_DirectionToFacePlayer to
;   determine Link's relative position and validates against $26 (facing).
; - Switch Detection: Checks center point of block against switch tiles
;   ($23, $24, $25, $3B) to stop and activate switches.
; - Grid Stop: When the block hits a wall ahead of it, it snaps onto the
;   8px grid against the wall and stops (IceBlock_StopAtWall). Tile
;   collision uses probe set 9 (SprTileDie $9x): one pixel outside each edge
;   of the 16x16 graphic, so the wall is found when the block becomes flush
;   and the block is never drawn inside the wall.
;
; Sprite RAM Usage:
;   SprAction - Chute owner room low byte, or zero (five-room opt-in only)
;   SprMiscA - Locked push direction ($01=R, $02=L, $04=D, $08=U)
;   SprMiscC - Push state flag (set while being actively pushed)
;   SprMiscD-G - Cached initial position for damage reset
;   SprTimerA - Push momentum timer (keeps push active for 7 frames)
;   SprTimerB - %PlayAnimation frame timer
; =========================================================

; AF/BF pit rooms always active (DNG-01); GLACIA_CHUTES adds the five-bay chute path.
!D5_ACTIVE_ICE_CHUTES = 1

!SPRID              = $D5
!NbrTiles           = 05  ; OAM slots - 1: the draw writes 6 tiles (16x24 Minish Cap cube)
!Harmless           = 01  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 00  ; Number of Health the sprite have
!Damage             = 00  ; (08 is a whole heart), 04 is half heart
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 01  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 01 = small shadow, 00 = no shadow
!Shadow             = 00  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 00  ; Unused in this template (can be 0 to 7)
!Hitbox             = 03  ; 00 to 31, can be viewed in sprite draw tool
!Persist            = 00  ; 01 = your sprite continue to live offscreen
!Statis             = 01  ; 01 = not counted as an enemy (the block cannot die)
!CollisionLayer     = 00  ; 01 = will check both layer for collision
!CanFall            = 00  ; 01 sprite can fall in hole, 01 = can't fall
!DeflectArrow       = 00  ; 01 = deflect arrows
!WaterSprite        = 00  ; 01 = can only walk shallow water
!Blockable          = 00  ; 01 = can be blocked by link's shield?
!Prize              = 00  ; 00-15 = the prize pack the sprite will drop from
!Sound              = 00  ; 01 = Play different sound when taking damage
!Interaction        = 00  ; ?? No documentation
!Statue             = 01  ; 01 = Sprite is statue
!DeflectProjectiles = 01  ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 01  ; 01 = Impervious to arrows
!ImpervSwordHammer  = 00  ; 01 = Impervious to sword and hammer attacks
!Boss               = 00  ; 00 = normal sprite, 01 = sprite is a boss

%Set_Sprite_Properties(Sprite_IceBlock_Prep, Sprite_IceBlock_Long)

; =========================================================
; Main Entry Point - Called every frame
; Handles push state management and dispatches to main logic
; =========================================================
Sprite_IceBlock_Long:
{
  PHB : PHK : PLB

  LDA.w SprMiscC, X : BEQ .not_being_pushed
    STZ.w SprMiscC, X
    ; Keep Link's push state alive while this block or any active sibling is pushed.
    LDA.w SprTimerA, X : BNE .not_being_pushed
    JSL IceBlock_AnyOtherPushed_Long : BCS .not_being_pushed
      STZ.b LinkSpeedTbl
      STZ.b $48 ; Clear push actions bitfield
  .not_being_pushed

  LDA.w SprTimerA, X : BEQ .retain_momentum
    LDA.b #$01 : STA.w SprMiscC, X
    LDA.b #$84 : STA.b $48 ; Set statue and push block actions
    LDA.b #$04 : STA.b LinkSpeedTbl ; Slipping into pit speed
  .retain_momentum

  JSR IceBlock_DrawAllSorted
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    JSR Sprite_IceBlock_Main
  .SpriteIsNotActive
  PLB
  RTL
}

; =========================================================
; Initialization - Called once when sprite spawns
; Caches initial position for damage reset
; =========================================================
Sprite_IceBlock_Prep:
{
  PHB : PHK : PLB
  ; Cache Sprite position
  LDA.w SprX, X : STA.w SprMiscD, X
  LDA.w SprY, X : STA.w SprMiscE, X
  LDA.w SprXH, X : STA.w SprMiscF, X
  LDA.w SprYH, X : STA.w SprMiscG, X
  ; SprDefl must be written here: the property macro always sets bit 6,
  ; which deletes a sprite 64px off camera. Bit 7 keeps the block active
  ; off camera, so a slide continues out of view instead of freezing.
  LDA.b #$80 : STA.w SprDefl, X
  JSR IceBlock_CF_LoadSolved
  JSL Sprite_Get_16_bit_Coords
  JSL IceBlock_CrossFloorPrep_Long
if !D5_ACTIVE_ICE_CHUTES == 1
  STZ.w SprMiscB, X
  STZ.w SprTimerC, X
if !ENABLE_D5_GLACIA_CHUTES == 1
  STZ.w SprAction,X
endif
  JSR IceBlock_IsPitRoom : BNE .ordinary_deflection
if !ENABLE_D5_GLACIA_CHUTES == 1
    LDA.b $A0 : STA.w SprAction,X
endif
    LDA.b #$84 : STA.w SprDefl, X
if !ENABLE_D5_GLACIA_CHUTES == 0
    ; Pilot rooms use the native simplified collision table: walls, slopes and fixed
    ; stops remain solid while pit20 is traversable. The center probe owns fall.
    ; CanFall stays0, so vanilla never deletes this puzzle actor as falling.
    LDA.w $0CAA, X : ORA.b #$08 : STA.w $0CAA, X
endif
  .ordinary_deflection
endif
  ; Tile probe set 9: probes 1px outside the 16x16 graphic (x-1/x+16,
  ; y-1/y+16), so wall stops line up with what the player sees.
  LDA.w SprTileDie, X : AND.b #$0F : ORA.b #$90 : STA.w SprTileDie, X
  PLB
  RTL
}

; =========================================================
; Main Logic - Handles movement, collision, and push detection
; =========================================================
Sprite_IceBlock_Main:
{
  JSL IceBlock_CE_PitDrop_Long
  BCC +
    RTS
  +
if !D5_ACTIVE_ICE_CHUTES == 1
if !ENABLE_D5_GLACIA_CHUTES == 1
  ; An old room's actor can survive into the scroll. Its $0642 pressure and
  ; center probe belong to its own room until native clears the slot.
  LDA.w SprAction,X : BEQ .ordinary_main
  CMP.b $A0 : BNE .skip_chute_frame
  LDA.b $A1 : BNE .skip_chute_frame
else
  JSR IceBlock_IsPitRoom : BNE .ordinary_main
endif
    JSR IceBlock_PitStep : BCC .ordinary_main
    .skip_chute_frame
      RTS
  .ordinary_main
endif
  %PlayAnimation(0, 0, 1)

  JSR Statue_BlockSprites
if !ENABLE_D5_GLACIA_CHUTES == 1
  LDA.w SprAction,X : BNE .check_firerod
elseif !D5_ACTIVE_ICE_CHUTES == 1
  JSR IceBlock_IsPitRoom : BEQ .check_firerod
endif
  JSL Sprite_CheckDamageFromPlayer : BCS .try_reset
.check_firerod
  JSL IceBlock_CheckFireRodReset_Long : BCC .no_damage
.try_reset
    ; Guard reset against solved $00CF and against sibling/Link spawn overlap.
    JSR IceBlock_CF_IsSolved : BCS .no_damage
    LDA.w SprMiscD, X : STA.b $00
    LDA.w SprMiscF, X : STA.b $01
    LDA.w SprMiscE, X : STA.b $02
    LDA.w SprMiscG, X : STA.b $03
    JSL IceBlock_FindOverlappingSibling_Long : BCS .no_damage
    JSL IceBlock_LinkAtSpawn_Long : BCS .no_damage
  .reset_feedback
    ; Poof at the old location before restoring the cached spawn. Both native
    ; helpers preserve X; SFX3 keeps the short reset cue separate from the slash.
    JSL Sprite_SpawnPoofGarnish
    LDA.b #$13 : JSL SpriteSFX_QueueSFX3WithPan ; native object toss cue
    LDA.w SprTimerA, X : ORA.w SprMiscC, X : BEQ .no_link_unlock
      JSL IceBlock_AnyOtherPushed_Long : BCS .no_link_unlock
        STZ.b $48
        STZ.b LinkSpeedTbl
    .no_link_unlock
    LDA.w SprMiscD, X : STA.w SprX, X
    LDA.w SprMiscE, X : STA.w SprY, X
    LDA.w SprMiscF, X : STA.w SprXH, X
    LDA.w SprMiscG, X : STA.w SprYH, X
    STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
    STZ.w SprXRound, X : STZ.w SprYRound, X
    STZ.w SprTimerA, X : STZ.w SprMiscA, X : STZ.w SprMiscC, X
    JSL Sprite_Get_16_bit_Coords
  .no_damage

  JSR IceBlock_CF_LiftGoalPot
  JSR IceBlock_ResetHoldSwitchIfFirst
  JSR Sprite_IceBlock_CheckForSwitch : BCC .no_switch
    STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
    LDA.b #$01 : STA.w $0642
    JSR IceBlock_CF_MarkSolved
  .no_switch

  JSL Sprite_Move
  JSL Sprite_Get_16_bit_Coords
if !D5_ACTIVE_ICE_CHUTES == 1
if !ENABLE_D5_GLACIA_CHUTES == 1
  LDA.w SprAction,X : BEQ .ordinary_collision
else
  JSR IceBlock_IsPitRoom : BNE .ordinary_collision
endif
    JSR IceBlock_PitStep : BCC .ordinary_collision
      RTS
  .ordinary_collision
endif
if !ENABLE_D5_GLACIA_CHUTES == 1
  LDA.b $A1 : BNE .ce_use_chute_col
  LDA.b $A0 : CMP.b #$CE : BNE .ce_use_chute_col
    JSL IceBlock_CE_ChuteCollision_Long
    BRA .ce_after_col
  .ce_use_chute_col
    JSR IceBlock_CheckChuteCollision
  .ce_after_col
else
  JSL IceBlock_CE_ChuteCollision_Long
endif
  ; ----udlr , u = up, d = down, l = left, r = right
  LDA.w SprCollision, X : AND.b #$0F : BEQ +
    JSR IceBlock_StopAtWall
    ; Hit a wall - clear direction only if we actually stop
    STZ.w SprMiscA, X
  +
if !D5_ACTIVE_ICE_CHUTES == 1 && !ENABLE_D5_GLACIA_CHUTES == 0
  JSR IceBlock_IsPitRoom : BNE .no_rail_stop
    JSR IceBlock_StopAtRail
  .no_rail_stop
endif
  JSL IceBlock_CheckSiblingCollision_Long

  ; If link is in contact, register a push with the sprite
  ; Must be pushing from correct side for the direction
  JSL Sprite_CheckDamageToPlayerSameLayer : BCC .NotInContact
    ; Check which side Link is on and validate push direction
    JSR IceBlock_ValidatePushSide : BCC .wrong_direction

    LDA.w SprMiscA, X : BNE .check_facing
      ; Refuse fresh push if a sibling $D5/$1C sits flush ahead in direction $26.
      JSL IceBlock_IsBlockedAhead_Long : BCS .wrong_direction
      ; No direction cached - lock to current facing
      LDA.b $26 : STA.w SprMiscA, X
      JSR Sprite_ApplyPush
      BRA .do_push
    .check_facing
    ; Direction is locked - only allow push if Link faces same direction
    LDA.b $26 : CMP.w SprMiscA, X : BNE .wrong_direction
    .do_push

    LDA.b #$07 : STA.w SprTimerA, X
    STZ.b $5E
    JSL Sprite_RepelDash
    JSL Sprite_CancelHookshot
    RTS

  .wrong_direction
    ; Link is pushing from wrong side - just repel, don't move block
    JSL Sprite_RepelDash
    RTS

  .NotInContact:

  ; Not in contact - only clear direction if block has stopped moving
  LDA.w SprXSpeed, X : ORA.w SprYSpeed, X : BNE .still_moving
    STZ.w SprMiscA, X  ; Block stopped, allow new direction
  .still_moving
  RTS
}

; =========================================================
; Stop At Wall - called when tile collision reports a wall
; =========================================================
; Stops only for a wall ahead in the direction of travel. With probe set 9
; the engine finds the wall when the block is flush and pushes it back 1px,
; so this rounds the moving axis onto the 8px grid toward the wall (up when
; moving right/down, down when moving left/up), then clears speed and
; subpixel remainders so the block rests flush.
IceBlock_StopAtWall:
{
  LDA.w SprXSpeed, X : BEQ .vertical
  BMI .left
    LDA.b #$01 : AND.w SprCollision, X : BEQ .done
      LDA.w SprX, X : CLC : ADC.b #$07 : AND.b #$F8 : STA.w SprX, X
      LDA.w SprXH, X : ADC.b #$00 : STA.w SprXH, X
      BRA .stop
  .left
    LDA.b #$02 : AND.w SprCollision, X : BEQ .done
      LDA.w SprX, X : AND.b #$F8 : STA.w SprX, X
      BRA .stop

  .vertical
  LDA.w SprYSpeed, X : BEQ .done
  BMI .up
    LDA.b #$04 : AND.w SprCollision, X : BEQ .done
      LDA.w SprY, X : CLC : ADC.b #$07 : AND.b #$F8 : STA.w SprY, X
      LDA.w SprYH, X : ADC.b #$00 : STA.w SprYH, X
      BRA .stop
  .up
    LDA.b #$08 : AND.w SprCollision, X : BEQ .done
      LDA.w SprY, X : AND.b #$F8 : STA.w SprY, X

  .stop
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  STZ.w SprXRound, X : STZ.w SprYRound, X
  .done
  RTS
}

; =========================================================
; Apply Push - Sets block velocity based on Link's facing direction
; Only applies if cached direction matches current facing
; =========================================================
Sprite_ApplyPush:
{
  ; Only apply the push if the facing direction
  ; and pushing direction agree with each other
  LDA.w SprMiscA, X : CMP.b $26 : BEQ .push
    RTS
  .push

  LDA $26 : CMP.b #$01 : BEQ .push_right
            CMP.b #$02 : BEQ .push_left
            CMP.b #$04 : BEQ .push_down
            CMP.b #$08 : BEQ .push_up

  .push_right
    LDA #16 : STA.w SprXSpeed, X : STZ.w SprYSpeed, X
    JMP +
  .push_left
    LDA #-16 : STA.w SprXSpeed, X : STZ.w SprYSpeed, X
    JMP +
  .push_down
    LDA #16 : STA.w SprYSpeed, X : STZ.w SprXSpeed, X
    JMP +
  .push_up
    LDA #-16 : STA.w SprYSpeed, X : STZ.w SprXSpeed, X
  +
  RTS
}

; =========================================================
; Validate Push Side - Anti-cheat for push direction
; =========================================================
; Prevents players from manipulating the block by changing
; direction while in contact. Uses Sprite_DirectionToFacePlayer
; to determine Link's actual position relative to the block,
; then validates that his facing direction ($26) is appropriate.
;
; Example: If Link is standing to the RIGHT of the block,
; he must be facing LEFT ($02) to push it leftward.
;
; Returns: Carry set = valid push, Carry clear = invalid push
; Link facing ($26): $01 = right, $02 = left, $04 = down, $08 = up
; Sprite_DirectionToFacePlayer returns Y:
;   Y=0: Link is to the right of sprite  -> must face left ($02)
;   Y=1: Link is to the left of sprite   -> must face right ($01)
;   Y=2: Link is below sprite            -> must face up ($08)
;   Y=3: Link is above sprite            -> must face down ($04)
; =========================================================
IceBlock_ValidatePushSide:
{
  JSL Sprite_DirectionToFacePlayer  ; Y = Link's position relative to block
  LDA.b $26                         ; A = Link's facing direction
  CPY.b #$00 : BEQ .link_is_right
  CPY.b #$01 : BEQ .link_is_left
  CPY.b #$02 : BEQ .link_is_below
  CPY.b #$03 : BEQ .link_is_above
  BRA .invalid  ; Unknown direction

.link_is_right
  CMP.b #$02 : BEQ .valid  ; Must face left
  BRA .invalid

.link_is_left
  CMP.b #$01 : BEQ .valid  ; Must face right
  BRA .invalid

.link_is_below
  CMP.b #$08 : BEQ .valid  ; Must face up
  BRA .invalid

.link_is_above
  CMP.b #$04 : BEQ .valid  ; Must face down (fall through to invalid)

.invalid
  CLC
  RTS

.valid
  SEC
  RTS
}

; =========================================================
; Helper Routines
; =========================================================

if !D5_ACTIVE_ICE_CHUTES == 0
; Check if the tile beneath the sprite is the sliding ice
; Currently unused as it doesnt play well with the hitbox choices
IceBlock_CheckForGround:
{
  LDA.w SprY, X : CLC : ADC.b #$08 : STA.b $00
  LDA.w SprYH, X : ADC.b #$00 : STA.b $01
  LDA.w SprX, X : STA.b $02
  LDA.w SprXH, X : ADC.b #$00 : STA.b $03
  LDA.w SprFloor, X
  PHY
  JSL Sprite_GetTileAttr
  PLY

  LDA.w $0FA5 : CMP.b #$0E : BNE .stop
    SEC
    RTS
  .stop
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  CLC
  RTS
}
else
; M8/X8. Z set for an enabled room. Preserve the sprite slot in X.
IceBlock_IsPitRoom:
{
if !ENABLE_D5_GLACIA_CHUTES == 1
  LDA.b $A1 : BNE .outside
  PHX
  LDX.b #(Glacia_PitRooms_end-Glacia_PitRooms-2)
  LDA.b $A0
  .next
    CMP.l Glacia_PitRooms,X : BEQ .inside
    DEX : DEX : BPL .next
  PLX
  .outside
    LDA.b #$01 : RTS
  .inside
    PLX : LDA.b #$00 : RTS
else
  ; Shipped AF/BF pit rooms (DNG-01)
  LDA.b $A0
  CMP.b #$BF : BEQ .matching_low
  CMP.b #$AF : BNE .done
  .matching_low
    LDA.b $A1
  .done
  RTS
endif
}

; Shared center probe, same coordinates/plane as the existing goal check.
IceBlock_GetCenterAttr:
{
  LDA.w SprY, X : CLC : ADC.b #$08 : STA.b $00
  LDA.w SprYH, X : ADC.b #$00 : STA.b $01
  LDA.w SprX, X : CLC : ADC.b #$08 : STA.b $02
  LDA.w SprXH, X : ADC.b #$00 : STA.b $03
  LDA.w SprFloor, X
  JSL Sprite_GetTileAttr
  RTS
}

if !ENABLE_D5_GLACIA_CHUTES == 1
; Cardinal slides use one directional probe (set 9). Only a $20 at that probe
; needs the projectile table. Keep the native sprite response for rails, pot
; covers, slopes and crystal pegs ($66 lowered, $67 raised). The center probe
; starts the return. Preserve the slot's flags around the one native call.
IceBlock_CheckChuteCollision:
{
  LDA.w SprAction,X : BEQ .native
  LDA.w SprXSpeed,X : ORA.w SprYSpeed,X : BEQ .native
  JSR IceBlock_GetLeadingAttr
  LDA.w $0FA5 : CMP.b #$20 : BNE .native
  LDA.w SprDefl,X : PHA : ORA.b #$08 : STA.w SprDefl,X
  JSL Sprite_CheckTileCollision
  PLA : STA.w SprDefl,X
  RTS
  .native
  JSL Sprite_CheckTileCollision
  RTS
}

IceBlock_GetLeadingAttr:
else
; Pilot layouts use the projectile table and manually stop on rails and pots.
IceBlock_StopAtRail:
endif
{
  LDA.w SprXSpeed, X : BEQ .vertical
  LDA.w SprY, X : CLC : ADC.b #$08 : STA.b $00
  LDA.w SprYH, X : ADC.b #$00 : STA.b $01
  LDA.w SprXSpeed, X : BMI .left
    LDA.w SprX, X : CLC : ADC.b #$10 : STA.b $02
    LDA.w SprXH, X : ADC.b #$00 : STA.b $03
    BRA .probe
  .left
    LDA.w SprX, X : SEC : SBC.b #$01 : STA.b $02
    LDA.w SprXH, X : SBC.b #$00 : STA.b $03
    BRA .probe
  .vertical
  LDA.w SprYSpeed, X : BNE .has_y
    RTS
  .has_y
  LDA.w SprX, X : CLC : ADC.b #$08 : STA.b $02
  LDA.w SprXH, X : ADC.b #$00 : STA.b $03
  LDA.w SprYSpeed, X : BMI .up
    LDA.w SprY, X : CLC : ADC.b #$10 : STA.b $00
    LDA.w SprYH, X : ADC.b #$00 : STA.b $01
    BRA .probe
  .up
    LDA.w SprY, X : SEC : SBC.b #$01 : STA.b $00
    LDA.w SprYH, X : SBC.b #$00 : STA.b $01
  .probe
  LDA.w SprFloor, X
  JSL Sprite_GetTileAttr
if !ENABLE_D5_GLACIA_CHUTES == 1
  RTS
else
  LDY.w $0FA5 : CPY.b #$02 : BEQ .stop
  ; Inner 8px dungeon wall border (attr $04 in BF) is passable in the projectile table.
  CPY.b #$04 : BEQ .stop
  ; An unlifted pot (manipulable attr $70-$7F) also stops the block here.
  CPY.b #$70 : BCC .done
  CPY.b #$80 : BCS .done
  .stop
    ; Snap toward the free side. Rounding into the rail let a held re-push
    ; walk the block 8 px per cycle until it crossed the rail.
    LDA.w SprXSpeed, X : BEQ .snap_y : BMI .snap_x_up
      LDA.w SprX, X : AND.b #$F8 : STA.w SprX, X : BRA .zero
    .snap_x_up
      LDA.w SprX, X : CLC : ADC.b #$07 : AND.b #$F8 : STA.w SprX, X
      LDA.w SprXH, X : ADC.b #$00 : STA.w SprXH, X : BRA .zero
    .snap_y
    LDA.w SprYSpeed, X : BMI .snap_y_up
      LDA.w SprY, X : AND.b #$F8 : STA.w SprY, X : BRA .zero
    .snap_y_up
      LDA.w SprY, X : CLC : ADC.b #$07 : AND.b #$F8 : STA.w SprY, X
      LDA.w SprYH, X : ADC.b #$00 : STA.w SprYH, X
    .zero
    STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
    STZ.w SprXRound, X : STZ.w SprYRound, X
    STZ.w SprMiscA, X
  .done
  RTS
endif
}

; Enabled pit-reset rooms only. MiscB=1 hides a returning block once TimerC reaches zero.
; Carry set means the ordinary push/damage/switch path must not run this frame.
IceBlock_PitStep:
{
  LDA.w SprMiscB, X : BNE .falling
  JSR IceBlock_GetCenterAttr
  LDA.w $0FA5 : CMP.b #$20 : BEQ .begin_fall
    CLC
    RTS
  .begin_fall
  LDA.w SprMiscC, X : ORA.w SprTimerA, X : BEQ .released
    STZ.b LinkSpeedTbl
    LDA.b $48 : AND.b #$7B : STA.b $48
  .released
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  STZ.w SprXRound, X : STZ.w SprYRound, X
  STZ.w SprTimerA, X : STZ.w SprMiscA, X : STZ.w SprMiscC, X
  LDA.b #$01 : STA.w SprMiscB, X
  LDA.b #$10 : STA.w SprTimerC, X
  JSR IceBlock_ClearHoldSwitchIfOnly
  .falling
  LDA.w SprTimerC, X : BNE .waiting
  LDA.w SprMiscD, X : STA.w SprX, X
  LDA.w SprMiscE, X : STA.w SprY, X
  LDA.w SprMiscF, X : STA.w SprXH, X
  LDA.w SprMiscG, X : STA.w SprYH, X
  JSL Sprite_Get_16_bit_Coords
  ; Geometric occupancy is independent of Link's damage/invulnerability flags.
  REP #$20
  LDA.b $22 : SEC : SBC.w SprCachedX : CLC : ADC.w #$0018
  CMP.w #$0031 : BCS .clear
  LDA.b $20 : SEC : SBC.w SprCachedY : CLC : ADC.w #$0020
  CMP.w #$0041 : BCC .occupied
  .clear
  LDA.w SprCachedX : STA.b $00
  LDA.w SprCachedY : STA.b $02
  SEP #$20
  JSL IceBlock_FindOverlappingSibling_Long : BCS .occupied
  STZ.w SprMiscB, X
  JSL Sprite_SpawnPoofGarnish
  LDA.b #$13 : JSL SpriteSFX_QueueSFX3WithPan
  .occupied
  SEP #$20
  .waiting
  SEC
  RTS
}
endif

Sprite_IceBlock_CheckForSwitch:
{
if !D5_ACTIVE_ICE_CHUTES == 1
  JSR IceBlock_GetCenterAttr
else
  ; Check center point of block for switch tile
  LDA.w SprY, X : CLC : ADC.b #$08 : STA.b $00
  LDA.w SprYH, X : ADC.b #$00 : STA.b $01
  LDA.w SprX, X : CLC : ADC.b #$08 : STA.b $02
  LDA.w SprXH, X : ADC.b #$00 : STA.b $03
  LDA.w SprFloor, X

  JSL Sprite_GetTileAttr
endif

  LDA.w $0FA5
  CMP.b #$23 : BEQ .on_switch
  CMP.b #$24 : BEQ .on_switch
  CMP.b #$25 : BEQ .on_switch
  CMP.b #$3B : BEQ .on_switch

  CLC
  RTS

.on_switch
  SEC
  RTS
}

; Block other sprites from passing through this block
; Applies recoil to sprites that collide with the ice block
Statue_BlockSprites:
{
  LDY.b #$0F

  .next
  ; SPRITE 1C / D5 (don't recoil other statues or sibling ice blocks)
  LDA.w SprType, Y : CMP.b #$1C : BEQ .skip
    CMP.b #$D5 : BEQ .skip
    CPY.w SprSlot : BEQ .skip
      TYA : EOR.b $1A : AND.b #$01 : BNE .skip
        LDA.w SprState, Y : CMP.b #$09 : BCC .skip

  LDA.w SprX, Y : STA.b $04
  LDA.w SprXH, Y : STA.b $05
  LDA.w SprY, Y : STA.b $06
  LDA.w SprYH, Y : STA.b $07

  REP #$20

  LDA.w SprCachedX 
  SEC : SBC.b $04 
  CLC : ADC.w #$000C : CMP.w #$0018 : BCS .skip

  LDA.w SprCachedY 
  SEC : SBC.b $06 
  CLC : ADC.w #$000C : CMP.w #$0024 : BCS .skip

  SEP #$20

  LDA.b #$04 : STA.w $0EA0, Y

  PHY
  LDA.b #$20
  JSL Sprite_ProjectSpeedTowardsEntityLong
  PLY

  LDA.b $00 : STA.w SprYRecoil, Y
  LDA.b $01 : STA.w SprXRecoil, Y

  .skip
  SEP #$20

  DEY
  BPL .next

  RTS
}

; Clear $0642 once per frame before any active block checks its switch.
; Sprite_Main walks slots 15..0, so skip the clear if any higher-slot active
; Statue ($1C) or non-falling IceBlock ($D5) already cleared/evaluated $0642.
IceBlock_ResetHoldSwitchIfFirst:
{
  PHY
  LDY.b #$0F
.scan
  CPY.w SprSlot : BEQ .clear : BCC .clear
  LDA.w SprState, Y : CMP.b #$09 : BNE .next
  LDA.w SprType, Y : CMP.b #$1C : BEQ .keep
  CMP.b #$D5 : BNE .next
  LDA.w SprMiscB, Y : BEQ .keep
.next
  DEY : BPL .scan
.clear
  STZ.w $0642
.keep
  PLY
  RTS
}

if !D5_ACTIVE_ICE_CHUTES == 1
; When an IceBlock begins falling into a pit, clear $0642 only if no other
; active Statue ($1C) or non-falling IceBlock ($D5) exists in the room.
IceBlock_ClearHoldSwitchIfOnly:
{
  PHY
  LDY.b #$0F
.scan
  CPY.w SprSlot : BEQ .next
  LDA.w SprState, Y : CMP.b #$09 : BNE .next
  LDA.w SprType, Y : CMP.b #$1C : BEQ .keep
  CMP.b #$D5 : BNE .next
  LDA.w SprMiscB, Y : BEQ .keep
.next
  DEY : BPL .scan
  STZ.w $0642
.keep
  PLY
  RTS
}
endif

; =========================================================
; Drawing - Renders the 16x16 ice block using 4 8x8 tiles
; =========================================================
Sprite_IceBlock_Draw:
{
  JSL Sprite_PrepOamCoord
  LDA.w $0F00, X : BEQ .on_screen_oam
    JSL Sprite_OAM_AllocateDeferToPlayer
    LDY.b #$15
    LDA.b #$F0
    .hide_offscreen
    STA ($90), Y
    DEY : DEY : DEY : DEY
    BPL .hide_offscreen
    RTS
  .on_screen_oam
if !D5_ACTIVE_ICE_CHUTES == 1
  LDA.w SprMiscB, X : BEQ .visible
    LDA.w SprTimerC, X : BNE .sink
      ; This sprite reserves six deferred entries. Hide them explicitly;
      ; an early return alone leaves the preceding sink frame in OAM.
      JSL Sprite_OAM_AllocateDeferToPlayer
      LDY.b #$15
      LDA.b #$F0
      .hide_returning
      STA ($90), Y
      DEY : DEY : DEY : DEY
      BPL .hide_returning
      RTS
    .sink
    LDA.b #$10 : SEC : SBC.w SprTimerC, X : LSR A
    CLC : ADC.b $02 : STA.b $02
    BCC .sink_no_carry
      INC.b $03
    .sink_no_carry
  .visible
endif
  JSL Sprite_OAM_AllocateDeferToPlayer

  LDA $0DC0, X : CLC : ADC.w SprFrame, X : TAY;Animation Frame
  LDA .start_index, Y : STA $06

  PHX
  LDX .nbr_of_tiles, Y ;amount of tiles -1
  LDY.b #$00
  .nextTile

  PHX ; Save current Tile Index?

  TXA : CLC : ADC $06 ; Add Animation Index Offset

  PHA ; Keep the value with animation index offset?

  ASL A : TAX

  REP #$20

  LDA $00 : CLC : ADC .x_offsets, X : STA ($90), Y
  AND.w #$0100 : STA $0E
  INY
  LDA $02 : CLC : ADC .y_offsets, X : STA ($90), Y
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
  LDA .properties, X : STA ($90), Y

  PHY

  TYA : LSR #2 : TAY

  LDA .sizes, X : ORA $0F : STA ($92), Y ; store size in oam buffer

  PLY : INY

  PLX : DEX : BPL .nextTile

  PLX

  RTS

  .start_index
  db $00
  .nbr_of_tiles
  db 5
  .x_offsets
  dw 0, 8, 0, 8, 0, 8
  .y_offsets
  dw -8, -8, 0, 0, 8, 8
  .chr
  db $E8, $E9, $F8, $F9, $E0, $F0
  .properties
  db $25, $25, $25, $25, $25, $25
  .sizes
  db $00, $00, $00, $00, $00, $00
}

; =========================================================
; Room CF stays solved
; =========================================================
; CF has door slots 0-2 only, so the vanilla room-save door bit of slot 3
; ($1000 in RMFLG0CF $7EF19E, mirrored in $0400) is free; D6 room D7 uses the
; same slot-3 bit ($7EF1AE). Vanilla saves and reloads it with the room word.
; Solving sets it. Later entries reload the block on the goal (48,104), lift
; the goal pot once to reveal the switch, and IceBlock_CF_ReadHoldSwitch
; (hooked at $01C568) reports the HoldDoor switch as pressed, so
; both shutters stay open. A fourth CF door would collide with this bit.
!IceBlockCF_Room   = $CF
!IceBlockCF_GoalX  = 48   ; room px, block top-left on the goal switch
!IceBlockCF_GoalY  = 104
!IceBlockCF_PotX   = 48   ; room px, goal pot that covers the switch
!IceBlockCF_PotY   = 112

; Carry set when this is room CF and the solved bit is saved. M8.
IceBlock_CF_IsSolved:
{
  LDA.b $A0 : CMP.b #!IceBlockCF_Room : BNE .no
  LDA.b $A1 : BNE .no
  LDA.l RMFLG0CF+1 : AND.b #$10 : BEQ .no ; bit $1000 of the room word
  SEC
  RTS
  .no
  CLC
  RTS
}

; HoldDoor read at $01C568 (M16 X16): Stone_ReadHoldSwitch, then report the
; switch pressed in solved CF. Callers branch on Z, so every exit sets it.
IceBlock_CF_ReadHoldSwitch:
{
  JSL Stone_ReadHoldSwitch
  PHA
  LDA.b $A0 : CMP.w #!IceBlockCF_Room : BNE .ordinary
  LDA.l RMFLG0CF : BIT.w #$1000 : BEQ .ordinary
    PLA
    LDA.w #$0001
    RTL
  .ordinary
  PLA
  RTL
}

; Prep: place the block and its sword-reset cache on the goal, unless another
; active $D5 block already occupies the goal spot.
IceBlock_CF_LoadSolved:
{
  JSR IceBlock_CF_IsSolved : BCC .done
  TXA : STA.b $0E
  LDY.b #$0F
.check_goal_occ
  CPY.b $0E : BEQ .next_goal
  LDA.w SprState, Y : BEQ .next_goal
  LDA.w SprType, Y : CMP.b #$D5 : BNE .next_goal
  LDA.w SprX, Y : CMP.b #!IceBlockCF_GoalX : BNE .next_goal
  LDA.w SprY, Y : CMP.b #!IceBlockCF_GoalY : BEQ .done
.next_goal
  DEY : BPL .check_goal_occ
    LDA.b #!IceBlockCF_GoalX : STA.w SprX, X : STA.w SprMiscD, X
    LDA.b #!IceBlockCF_GoalY : STA.w SprY, X : STA.w SprMiscE, X
    LDA.b #((!IceBlockCF_Room&$0F)*2) : STA.w SprXH, X : STA.w SprMiscF, X
    LDA.b #((!IceBlockCF_Room>>4)*2) : STA.w SprYH, X : STA.w SprMiscG, X
  .done
  RTS
}

; Main: on the first active frame of a solved entry, lift the goal pot with
; the vanilla routine so the switch tile and its attribute return. Runs once:
; the lifted cell becomes a switch attribute, not a pot ($7x).
IceBlock_CF_LiftGoalPot:
{
  LDA.b $10 : CMP.b #$07 : BNE .done
  LDA.b $11 : BNE .done
  JSR IceBlock_CF_IsSolved : BCC .done
  LDA.l $7F2000+((!IceBlockCF_PotY/8)*64)+(!IceBlockCF_PotX/8)
  AND.b #$F0 : CMP.b #$70 : BNE .done
    PHX
    REP #$20
    LDA.b $20 : PHA
    LDA.b $22 : PHA
    SEP #$20
    LDA.b $2F : PHA
    LDA.b $EE : PHA
    REP #$20
    ; Facing up probes (Y+3, X+7): aim inside the 16x16 pot cell, BG1.
    LDA.w #((!IceBlockCF_Room>>4)*$200)+!IceBlockCF_PotY+5 : STA.b $20
    LDA.w #((!IceBlockCF_Room&$0F)*$200)+!IceBlockCF_PotX+1 : STA.b $22
    SEP #$20
    STZ.b $2F : STZ.b $EE
    PHB : LDA.b #$07 : PHA : PLB
    JSL $01D9EC ; Underworld_LiftAndReplaceLiftable, exits M8 X8
    PLB
    PLA : STA.b $EE
    PLA : STA.b $2F
    REP #$20
    PLA : STA.b $22
    PLA : STA.b $20
    SEP #$20
    PLX
  .done
  RTS
}

; Main: the block is on the switch. Save the CF solved bit in the live room
; word and the save mirror, so it persists with or without a room exit.
IceBlock_CF_MarkSolved:
{
  ; Only in normal play: a BF->CF transition frame must not set the bit.
  LDA.b $10 : CMP.b #$07 : BNE .done
  LDA.b $11 : BNE .done
  LDA.b $A0 : CMP.b #!IceBlockCF_Room : BNE .done
  LDA.b $A1 : BNE .done
    REP #$20
    LDA.w $0400 : ORA.w #$1000 : STA.w $0400
    LDA.l RMFLG0CF : ORA.w #$1000 : STA.l RMFLG0CF
    SEP #$20
  .done
  RTS
}

; =========================================================
; Y-Sorted Multi-Block Draw (Bank $3A local)
; =========================================================

; M8/X8. Highest active $D5 slot draws all active $D5 slots south-to-north so
; 16x24 blocks overlap cleanly when stacked vertically.
IceBlock_DrawAllSorted:
{
  LDA.w SprState, X : CMP.b #$09 : BEQ .active
    JMP Sprite_IceBlock_Draw
.active
  TXA : STA.b $0E
  LDY.b #$0F
.check_higher
  CPY.b $0E : BEQ .is_highest : BCC .is_highest
  LDA.w SprState, Y : CMP.b #$09 : BNE .next_higher
  LDA.w SprType, Y : CMP.b #$D5 : BNE .next_higher
    RTS
.next_higher
  DEY : BPL .check_higher

.is_highest
  PHX
  STZ.b $0A : STZ.b $0B ; drawn bitmask across slots 0..15
.select_next
  LDA.b #$FF : STA.b $0E ; best slot ($FF = none)
  STZ.b $0C : STZ.b $0D ; best 16-bit Y
  LDY.b #$0F
.scan
  LDA.w SprState, Y : CMP.b #$09 : BNE .skip
  LDA.w SprType, Y : CMP.b #$D5 : BNE .skip
  TYA : AND.b #$07 : TAX
  LDA.w .bit8, X
  CPY.b #$08 : BCS .chk_hi
    BIT.b $0A : BNE .skip
    BRA .cmp_y
.chk_hi
    BIT.b $0B : BNE .skip
.cmp_y
  LDA.b $0E : BMI .take
  LDA.w SprYH, Y : CMP.b $0D
  BCC .skip
  BNE .take
  LDA.w SprY, Y : CMP.b $0C
  BCC .skip
.take
  STY.b $0E
  LDA.w SprY, Y : STA.b $0C
  LDA.w SprYH, Y : STA.b $0D
.skip
  DEY : BPL .scan

  LDY.b $0E : BMI .finished
  LDA.b $0A : ORA.b $0B : PHA
  TYA : AND.b #$07 : TAX
  LDA.w .bit8, X
  CPY.b #$08 : BCS .set_hi
    ORA.b $0A : STA.b $0A
    BRA .draw_one
.set_hi
    ORA.b $0B : STA.b $0B
.draw_one
  PLA : TAY
  LDA.b $0A : PHA
  LDA.b $0B : PHA
  LDA.w SprSlot : PHA
  LDX.b $0E
  STX.w SprSlot
  JSL Sprite_Get_16_bit_Coords
  TYA : BNE .need_oam
  LDA.w $0FB3 : BEQ .have_oam
.need_oam
  LDA.b #$18
  LDY.w $0FB3 : BEQ .alloc_a
  LDY.w SprFloor, X : BEQ .alloc_d
    JSL OAM_AllocateFromRegionF
    BRA .have_oam
.alloc_d
    JSL OAM_AllocateFromRegionD
    BRA .have_oam
.alloc_a
    JSL OAM_AllocateFromRegionA
.have_oam
  JSR Sprite_IceBlock_Draw
  PLA : STA.w SprSlot
  PLA : STA.b $0B
  PLA : STA.b $0A
  JMP .select_next
.finished
  PLX
  JSL Sprite_Get_16_bit_Coords
  RTS
.bit8
  db $01, $02, $04, $08, $10, $20, $40, $80
}
