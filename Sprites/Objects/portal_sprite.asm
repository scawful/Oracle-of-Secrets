; =========================================================
; Portal Sprite
; =========================================================

!SPRID              = Sprite_Portal
!NbrTiles           = 01  ; 2 OAM slots (8 bytes): bolt orb+spark or open portal+hidden slot
!Harmless           = 00  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 00  ; Number of Health the sprite have
!Damage             = 00  ; Bump damage class 0-9 ($06F427; portal utility sprite)
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 00  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 01 = small shadow, 00 = no shadow
!Shadow             = 00  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 00  ; Unused in this Portal (can be 0 to 7)
!Hitbox             = 00  ; 00 to 31, can be viewed in sprite draw tool
!Persist            = 01  ; 01 = your sprite continue to live offscreen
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
!Boss               = 00  ; 00 = normal sprite, 01 = sprite is a boss
%Set_Sprite_Properties(Sprite_Portal_Prep, Sprite_Portal_Long)

Sprite_Portal_Long:
{
  PHB : PHK : PLB
  JSR Sprite_Portal_Draw
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    JSR Sprite_Portal_Main
  .SpriteIsNotActive
  PLB
  RTL
}

Sprite_Portal_Prep:
{
  PHB : PHK : PLB
  ; Bit 7 keeps the portal active off camera.
  LDA.b #$80 : STA.w SprDefl, X
  LDA.w SprHitbox, X : AND.b #$C0 : STA.w SprHitbox, X
  STZ.w SprTileDie, X
  LDA.b #$FF : STA.w SprBulletproof, X
  PLB
  RTL
}

if not(defined("PORTAL_POLISH_WRAM_DEFINED"))
  !PORTAL_POLISH_WRAM_DEFINED = 1
  Portal_WarpFxTimer   = $7ECF50 ; 1B: 16-frame warp sparkle burst countdown ($10..$00)
  Portal_WarpFxDstSlot = $7ECF51 ; 1B: destination portal slot (0..15, $FF = none)
  Portal_WarpFxColor   = $7ECF52 ; 1B: OAM palette/prio byte ($24 Blue / $22 Orange)
  Portal_ExitXLo       = $7ECF53 ; 1B: resolved safe exit X low byte
  Portal_ExitXHi       = $7ECF54 ; 1B: resolved safe exit X high byte
  Portal_ExitYLo       = $7ECF55 ; 1B: resolved safe exit Y low byte
  Portal_ExitYHi       = $7ECF56 ; 1B: resolved safe exit Y high byte
  Portal_WarpFxSrcSlot = $7ECF57 ; 1B: source portal slot (0..15, $FF = none)
endif

if not(defined("PORTAL_V2_WRAM_DEFINED"))
  !PORTAL_V2_WRAM_DEFINED = 1
  Portal_AimState        = $7ECF90
  Portal_AimHoldFrames   = $7ECF91
  Portal_AimDist         = $7ECF92
  Portal_AimDir          = $7ECF93
  Portal_AimXLo          = $7ECF94
  Portal_AimXHi          = $7ECF95
  Portal_AimYLo          = $7ECF96
  Portal_AimYHi          = $7ECF97
  Portal_AimValid        = $7ECF98
  Portal_AimColor        = $7ECF99
  Portal_AimBtnMode      = $7ECF9A
  Portal_AimCastTimer    = $7ECF9B
  Portal_BloomTimer      = $7ECF9C
  Portal_BloomSlot       = $7ECF9D
  Portal_VramLastOpen    = $7ECF9E
  Portal_VramLastRoom    = $7ECF9F
  Portal_TargetDist      = $7ECFA0
  Portal_BeetleCD        = $7ECFA1
  Portal_SprCD           = $7ECFA2 ; 16B
  Portal_AncCD           = $7ECFB2 ; 10B
  Portal_CooldownFrame   = $7ECFBC
  Portal_ExitDir         = $7ECFBD
endif

; =========================================================
; FREE RAM: 0x08

BluePortal_X      = $7E06F8
BluePortal_Y      = $7E06F9
OrangePortal_X    = $7E06FA
OrangePortal_Y    = $7E06FB

BlueActive        = $7E06FC
OrangeActive      = $7E06FD
; OrangePortal_Y_Low  = $7E06FE
; OrangePortal_Y_High = $7E06FF

OrangeSpriteIndex = $7E0633
BlueSpriteIndex   = $7E0632

; Portal Rod bolt. LinkItem_FirePortal spawns the portal sprite at Link's
; position in this action; the bolt flies straight in Link's facing direction
; and opens the portal on the last safe floor it crossed.
!PortalShotAction = $07
!PortalShotSpeed  = 6      ; px per frame
!PortalShotRange  = 64     ; 2-px units (= 128 px max range; < $80 keeps bit 7 free)

; Bolt state, per slot:
;   SprMiscA = bit 0: color of this cast (the $0FA6 value after the toggle)
;              bit 1: $0FA6 before the cast, restored by a fizzle
;   SprMiscB = distance flown (bits 0-6) | last-safe-found flag (bit 7)
;   SprMiscC = direction 0 up, 1 down, 2 left, 3 right
;   SprMiscD/E = last safe X lo/hi, SprMiscF/G = last safe Y lo/hi
PortalShot_Dist  = SprMiscB
PortalShot_SafeX = SprMiscD
PortalShot_SafeXH = SprMiscE
PortalShot_SafeY = SprMiscF
PortalShot_SafeYH = SprMiscG

Sprite_Portal_Main:
{
  LDA.w SprAction, X
  JSL   JumpTableLocal

  dw StateHandler
  dw BluePortal
  dw OrangePortal

  dw BluePortal_WarpDungeon
  dw OrangePortal_WarpDungeon

  dw BluePortal_WarpOverworld
  dw OrangePortal_WarpOverworld

  dw PortalShot ; !PortalShotAction

  StateHandler:
  {
    ; Reject before changing the live pair or publishing the new portal.
    JSR RejectOnTileCollision
    LDA.w SprState, X : BEQ .rejected
    JSR CheckForDismissPortal

    LDA $7E0FA6 : BNE .BluePortal
      LDA #$01 : STA $0307
      TXA : STA.w OrangeSpriteIndex
      LDA.w SprY, X : STA.w OrangePortal_X
      LDA.w SprX, X : STA.w OrangePortal_Y
      LDA.b #$01 : STA.w SprSubtype, X
      %GotoAction(2)
      RTS
    .BluePortal
    LDA #$02 : STA $0307
    TXA : STA.w BlueSpriteIndex
    LDA.w SprY, X : STA.w BluePortal_X
    LDA.w SprX, X : STA.w BluePortal_Y
    LDA.b #$02 : STA.w SprSubtype, X
    %GotoAction(1)
    .rejected
    RTS
  }

  BluePortal:
  {
    %StartOnFrame(0)
    %PlayAnimation(0,1,8)
    CLC

    JSR Portal_CheckCounterpart : BCC .blue_skip_trav
      JSR Portal_CheckWarpContext : BCC .blue_skip_trav
        JSL Portal_TickTravelers_Long
    .blue_skip_trav
    LDA.w SprTimerD, X : BNE .NoOverlap
    JSR Portal_CheckCounterpart : BCC .NoOverlap
      JSL Link_SetupHitBox
      JSL $0683EA          ; Sprite_SetupHitbox_long
      JSL CheckIfHitBoxesOverlap : BCC .NoOverlap
      CLC
      LDA $1B : BEQ .outdoors
      %GotoAction(3) ; BluePortal_WarpDungeon
    .NoOverlap
    RTS

    .outdoors
    %GotoAction(5) ; BluePortal_WarpOverworld
    RTS
  }

  OrangePortal:
  {
    %StartOnFrame(2)
    %PlayAnimation(2,3,8)
    CLC
    JSR Portal_CheckCounterpart : BCC .orange_skip_trav
      JSR Portal_CheckWarpContext : BCC .orange_skip_trav
        JSL Portal_TickTravelers_Long
    .orange_skip_trav
    LDA.w SprTimerD, X : BNE .NoOverlap
    JSR Portal_CheckCounterpart : BCC .NoOverlap
    JSL Link_SetupHitBox
    JSL $0683EA          ; Sprite_SetupHitbox_long

    JSL CheckIfHitBoxesOverlap : BCC .NoOverlap
    CLC

    LDA $1B : BEQ .outdoors
      %GotoAction(4) ; OrangePortal_WarpDungeon
      .NoOverlap
      RTS

    .outdoors
    %GotoAction(6) ; OrangePortal_WarpOverworld
    RTS
  }

  BluePortal_WarpDungeon:
  {
    JSR Portal_CheckCounterpart : BCS .valid_counterpart
      %GotoAction(1)
      RTS
    .valid_counterpart
    JSR Portal_CheckWarpContext : BCS .valid_context
      %GotoAction(1)
      RTS
    .valid_context
    JSL Portal_PrepareWarp_Long
    %GotoAction(1)
    RTS
  }

  OrangePortal_WarpDungeon:
  {
    JSR Portal_CheckCounterpart : BCS .valid_counterpart
      %GotoAction(2)
      RTS
    .valid_counterpart
    JSR Portal_CheckWarpContext : BCS .valid_context
      %GotoAction(2)
      RTS
    .valid_context
    JSL Portal_PrepareWarp_Long
    %GotoAction(2)
    RTS
  }

  BluePortal_WarpOverworld:
  {
    JSR Portal_CheckCounterpart : BCS .valid_counterpart
      %GotoAction(1)
      RTS
    .valid_counterpart
    JSR Portal_CheckWarpContext : BCS .valid_context
      %GotoAction(1)
      RTS
    .valid_context
    JSL Portal_PrepareWarp_Long
    %GotoAction(1)
    RTS
  }

  OrangePortal_WarpOverworld:
  {
    JSR Portal_CheckCounterpart : BCS .valid_counterpart
      %GotoAction(2)
      RTS
    .valid_counterpart
    JSR Portal_CheckWarpContext : BCS .valid_context
      %GotoAction(2)
      RTS
    .valid_context
    JSL Portal_PrepareWarp_Long
    %GotoAction(2)
    RTS
  }
}

; Action 7: the bolt in flight. The flight code lives in the Items bank
; (PortalShot_Fly, Items/portal_rod.asm); bank $31 has no room for it.
PortalShot:
{
  JSL PortalShot_Fly : BCC .flying
    JMP StateHandler ; landed: accept with the bolt's own color
  .flying
  RTS
}

; Carry set only for a live portal of the opposite color in slot Y.
; The overlap and queued warp both check: a slot can disappear between frames.
Portal_CheckCounterpart:
{
  LDA.w SprSubtype, X : CMP.b #$02 : BEQ .from_blue
    CMP.b #$01 : BNE .invalid
    LDY.w BlueSpriteIndex
    LDA.b #$02
    BRA .check_slot
  .from_blue
    LDY.w OrangeSpriteIndex
    LDA.b #$01
  .check_slot
  CPY.b #$10 : BCS .invalid
  CMP.w SprSubtype, Y : BNE .invalid
  LDA.w SprType, Y : CMP.b #Sprite_Portal : BNE .invalid
  LDA.w SprState, Y : CMP.b #$09 : BNE .invalid
    SEC
    RTS
  .invalid
  CLC
  RTS
}

; Interim RC transport boundary: both full target coordinates must stay on
; Link's current 256px pages and inside the current 256x224 viewport. A full
; 16px landing must fit. Far/offscreen targets remain paired but cannot warp.
; Entry M=8/X=8, X=source, Y=validated counterpart. X/Y/DB/DP and all P except
; returned carry are preserved. A is scratch; this helper makes no RAM writes.
Portal_CheckWarpContext:
{
  PHP
  LDA.w SprXH, Y : CMP.b $23 : BNE .invalid
  LDA.w SprYH, Y : CMP.b $21 : BNE .invalid
  LDA.w SprFloor, Y : CMP.b $EE : BNE .invalid

  LDA.w SprYH, Y : XBA : LDA.w SprY, Y
  REP #$20
  SEC : SBC.b $E8 : CMP.w #$00D1 : BCS .invalid
  SEP #$20
  LDA.w SprXH, Y : XBA : LDA.w SprX, Y
  REP #$20
  SEC : SBC.b $E2 : CMP.w #$00F1 : BCS .invalid
  PLP
  SEC
  RTS
  .invalid
  PLP
  CLC
  RTS
}

CheckForDismissPortal:
{
  ; Blue starts a fresh pair; orange replaces orange and retains one blue.
  ; Derive ownership from live actors, never the cached count/slot handles.
  ; The old decrement-only path forgot the new blue and leaked every fifth cast.
  PHX
  PHY
  TXA : PHA ; Exclude this accepted source from the bounded identity scan.
  LDA.b #$FF : STA.w BlueSpriteIndex : STA.w OrangeSpriteIndex
  LDA.b #$01 : STA.w $06FE ; Count the accepted source before retained partners.
  LDX.b #$0F
  .next_slot
    TXA : CMP $01,S : BEQ .skip
    LDA.w SprState, X : CMP.b #$09 : BNE .skip
    LDA.w SprType, X : CMP.b #Sprite_Portal : BNE .skip
    LDA.w SprSubtype, X : CMP.b #$01 : BEQ .dismiss
                          CMP.b #$02 : BNE .skip
    LDA $7E0FA6 : BNE .dismiss ; A blue cast clears both previous colors.
    LDA.w BlueSpriteIndex : CMP.b #$FF : BNE .dismiss
      TXA : STA.w BlueSpriteIndex
      INC.w $06FE
      BRA .skip
    .dismiss
      STZ.w SprState, X
    .skip
    DEX : BPL .next_slot
  PLA
  PLY
  PLX
  RTS
}

RejectOnTileCollision:
{
  LDA.w SprY, X : AND #$F8 : STA.b $00 : LDA.w SprYH, X : STA.b $01
  LDA.w SprX, X : AND #$F8 : STA.b $02 : LDA.w SprXH, X : STA.b $03

  ; Probe the portal's collision plane; overworld lookup ignores this argument.
  LDA.w SprFloor, X : JSL Sprite_GetTileAttr

  ; Load the tile index and validate via shared Bank $66 floor predicate
  LDA.w $0FA5 : JSL Portal_IsSafeFloor_Long : BCS .not_out_of_bounds

    ; Clear the sprite and make an error sound
    LDA #$3C ; SFX2.3C Error beep
    STA $012E ; Queue sound effect

    LDA #$00 : STA.w SprState, X

  .not_out_of_bounds
  RTS
}

Sprite_Portal_Draw:
{
  ; Pending/rejected placements own no visible tile yet.
  LDA.w SprAction, X : BNE .accepted
    RTS
  .accepted
  JSL Sprite_PrepOamCoord : BCC .check_viewport
    RTS
  .check_viewport
  ; Native Prep allows a wide margin for large sprites. This is one 16x16
  ; tile: do not consume a defer-to-Link slot when all of it is offscreen.
  REP #$20
  LDA $00 : CLC : ADC.w #$000F : CMP.w #$010F : BCS .clipped
  LDA $02 : CLC : ADC.w #$000F : CMP.w #$00EF : BCC .draw_on_screen
  .clipped
    SEP #$20
    RTS
  .draw_on_screen
  SEP #$20
  JSL Sprite_OAM_AllocateDeferToPlayer

  LDA.w SprAction, X : CMP.b #!PortalShotAction : BNE .open_portal
    JSL PortalShot_Draw_Long
    RTS
  .open_portal
  ; Use $4090 bloom tile $09 while active bloom targets this portal slot; otherwise $EE.
  LDA.b #$EE : STA $07
  LDA.l Portal_BloomTimer : BEQ .bloom_tile_ready
  TXA : CMP.l Portal_BloomSlot : BNE .bloom_tile_ready
  JSL Portal_IsSlot09Free_Long : BCC .bloom_tile_ready
    LDA.b #$09 : STA $07
  .bloom_tile_ready

  LDA $0DC0, X : CLC : ADC $0D90, X : TAY;Animation Frame
  LDA .start_index, Y : STA $06

  PHX
  LDX   .nbr_of_tiles, Y ;amount of tiles -1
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
  CLC   : ADC #$0010 : CMP.w #$0100
  SEP   #$20
  BCC   .on_screen_y

  LDA.b #$F0 : STA ($90), Y ;Put the sprite out of the way
  STA   $0E
  .on_screen_y

  PLX ; Pullback Animation Index Offset (without the *2 not 16bit anymore)
  INY
  LDA $07 : STA ($90), Y
  INY
  LDA .properties, X : STA ($90), Y

  PHY

  TYA : LSR #2 : TAY

  LDA.b #$02 : ORA $0F : STA ($92), Y ; store size in oam buffer

  PLY : INY

  PLX : DEX : BPL .nextTile

  PLX

  ; Hide OAM slot 1 (!NbrTiles = 01 allocates 8 bytes) on open portals
  LDY.b #$04 : LDA.b #$00 : STA ($90), Y
  INY        : LDA.b #$F0 : STA ($90), Y
  INY        : LDA.b #$00 : STA ($90), Y
  INY        :              STA ($90), Y
  LDY.b #$01 :              STA ($92), Y

  LDA.l Portal_WarpFxTimer : BEQ .done
    JSL Portal_DrawWarpBurst_Long
  .done
  RTS

  .start_index
    db $00, $01, $02, $03
  .nbr_of_tiles
    db 0, 0, 0, 0
  .x_offsets
    dw 0
    dw 0
    dw 0
    dw 0
  .y_offsets
    dw 0
    dw 0
    dw 0
    dw 0
  .chr
    db $EE
    db $EE
    db $EE
    db $EE
  .properties
    ; f0/f2: plain; f1/f3: H+V ($E4/$E2) = 180 deg turn so the swirl keeps
    ; spinning (H-only $64/$62 reverses the spiral each frame).
    db $24
    db $E4
    db $22
    db $E2
}
