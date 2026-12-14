; =========================================================
; Switch Track sprite

!SPRID              = Sprite_SwitchTrack
!NbrTiles           = 02  ; Number of tiles used in a frame
!Harmless           = 00  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 01  ; Number of Health the sprite have
!Damage             = 00  ; Bump damage class 0-9 ($06F427; non-hostile track switch)
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 00  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 01 = small shadow, 00 = no shadow
!Shadow             = 00  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 00  ; Unused in this template (can be 0 to 7)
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

; D8 sky-pipe rooms swap this sprite for a static pipe (Dungeons/sky_elevation.asm).
%Set_Sprite_Properties(SkyElev_D8RotatingTrack_Prep, SkyElev_D8RotatingTrack_Long)

Sprite_RotatingTrack_Long:
{
  PHB : PHK : PLB
  ; During a stair load the collision map still describes the old room.
  ; Wait for ordinary gameplay before dispatching or drawing these points.
  LDA.w SprAction, X : CMP.b #$FF : BNE .draw
    JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    JSR SwitchTrack_ResolveTile : BCC .SpriteIsNotActive
    JSR Sprite_RotatingTrack_Main
  .draw
if defined("MINECART_4BPP_NMI_UPLOAD")
  JSL Minecart_EnsureVramLoaded|$800000
endif
  JSR Sprite_RotatingTrack_Draw
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    JSR Sprite_RotatingTrack_Main
  .SpriteIsNotActive
  PLB
  RTL
}

Sprite_RotatingTrack_Prep:
{
  PHB : PHK : PLB
  LDA.b #$80 : STA.w SprDefl, X

  ; Channel 5 follows the Lift Engineer's rescue (Dungeons/d6_crew_systems.asm).
  LDA.w SprSubtype, X : CMP.b #$05 : BNE .not_engineer_channel
    JSL D6CrewSystems_EngineerChannelSync
  .not_engineer_channel

  LDA.b $11 : BEQ .room_ready
    LDA.b #$FF : STA.w SprAction, X
    PLB
    RTL
  .room_ready
  JSR SwitchTrack_ResolveTile
if defined("MINECART_4BPP_NMI_UPLOAD")
  BCC +
    JSL Minecart_EnsureVramLoaded|$800000
  +
endif
  PLB
  RTL
}

SwitchTrack_ResolveTile:
{
  ; Setup Minecart position to look for tile IDs
  ; We use AND #$F8 to clamp to a 8x8 grid.
  ; The switch tile sits under the sprite's own top-left 8x8 cell: room
  ; sprites land on 16-px rows, and the rails a cart turns onto run on the
  ; same row (room $77 junction at (44,38)). CheckTrackSpritePresence in
  ; minecart.asm matches the sprite on that row. The zero operand keeps the
  ; routine's size (it was #$08, the cell above the sprite).
  LDA.w SprY, X : AND #$F8 : SEC : SBC.b #$00 : STA.b $00
  LDA.w SprYH, X : STA.b $01

  LDA.w SprX, X : AND #$F8 : STA.b $02
  LDA.w SprXH, X : STA.b $03

  ; Fetch tile attributes based on current coordinates
  LDA.b #$00 : JSL Sprite_GetTileAttr

  LDA.w SPRTILE : SEC : SBC.b #$D0
  ; Only switch tiles $D0-$D3 are valid. A sprite placed over any other tile
  ; would index past the 4-entry jump table in Main (room $77 crashed here),
  ; so remove it instead.
  CMP.b #$04 : BCC .valid_tile
    STZ.w SprState, X
    CLC
    RTS
  .valid_tile
  STA.w SprAction, X
  SEC
  RTS
}

; =========================================================
; Modes
; 0 = TopLeft -> TopRight
; 1 = TopRight -> BottomRight
; 2 = BottomRight -> BottomLeft
; 3 = BottomLeft -> TopLeft

; The state of each switch: 32B ($0240..$025F) strictly after NmiArbiter ($022C..$023F) and before switch_hook ($0268).
SwitchRam = $0240

Sprite_RotatingTrack_Main:
{
  ; Get the subtype of the track so that we can get its on/off state.
  LDA.w SprSubtype, X : TAY

  LDA.w SprAction, X
  JSL UseImplicitRegIndexedLocalJumpTable

  dw TopLeftToTopRight
  dw BottomLeftToTopLeft
  dw TopRightToBottomRight
  dw BottomRightToBottomLeft

  ; 00 = TopLeft -> TopRight
  TopLeftToTopRight:
  {
    JSR D6Yard_ReadPoints : BNE .part2
      LDA.b #$00 : STA.w SprFrame, X
      RTS
    .part2
    LDA.b #$01 : STA.w SprFrame, X
    RTS
  }

  ; 01 = BottomLeft -> TopLeft
  BottomLeftToTopLeft:
  {
    LDA.w SwitchRam, Y : BNE .part2_c
      LDA.b #$03 : STA.w SprFrame, X
      RTS
    .part2_c
    LDA.b #$00 : STA.w SprFrame, X
    RTS
  }

  ; 02 = TopRight -> BottomRight
  TopRightToBottomRight:
  {
    LDA.w SwitchRam, Y : BNE .part2_a
      LDA.b #$01 : STA.w SprFrame, X
      RTS
    .part2_a
    LDA.b #$02 : STA.w SprFrame, X
    RTS
  }

  ; 03 = BottomRight -> BottomLeft
  BottomRightToBottomLeft:
  {
    LDA.w SwitchRam, Y : BEQ .part2_b
      LDA.b #$03 : STA.w SprFrame, X
      RTS
    .part2_b
    LDA.b #$02 : STA.w SprFrame, X
    RTS
  }
}

Sprite_RotatingTrack_Draw:
{
  JSL Sprite_PrepOamCoord
  LDA.b #$04 : JSL OAM_AllocateFromRegionB

  LDA $0DC0, X : CLC : ADC $0D90, X : TAY;Animation Frame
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

  LDA $00 : STA ($90), Y
  AND.w #$0100 : STA $0E
  INY
  LDA $02 : STA ($90), Y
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

  LDA.b #$02 : ORA $0F : STA ($92), Y ; store size in oam buffer

  PLY : INY

  PLX : DEX : BPL .nextTile

  PLX

  RTS

  .start_index
    db $00, $01, $02, $03
  .nbr_of_tiles
    db 0, 0, 0, 0
  .chr
    db $44
    db $44
    db $44
    db $44
  .properties
    db $3D
    db $7D
    db $FD
    db $BD
}

