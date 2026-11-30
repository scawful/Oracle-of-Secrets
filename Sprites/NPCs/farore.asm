; =========================================================
; Farore, Oracle of Secrets
;
; NARRATIVE ROLE: Central story character - the Oracle of Secrets. She
;   sealed the Abyss prison and bound her power into her guardian knight's
;   sword (the Meadow Blade, the seal's key). Kydrog, that fallen knight,
;   kidnaps her body in the intro to force the key open; Link frees her in
;   D7. At the Master Sword pedestal (beat 25) she releases her power from
;   the Meadow Blade into the Master Sword as Link pulls it.
;   Canon: Docs/Planning/Status/decisions.org ("Villain chain",
;   "Seal geography").
;
; TERMINOLOGY: "Farore" = Farore (Oracle of Secrets)
;   - NOT the Goddess Farore (though named after her)
;   - Her power is bound into the Meadow Blade (msg 0x70)
;
; CONTEXT-DEPENDENT BEHAVIOR:
;   - INDOORS: Uses HyruleDream draw/main (dream sequences)
;   - OUTDOORS: Uses standard Farore draw/main (overworld/cutscenes)
;
; STATES (Outdoor):
;   0: Intro start - Initial cutscene
;   1: Move up - Walking toward player
;   2: Move left - Walking toward player
;   3: Wait/message - Show dialogue, wait
;   4: Proceed - Cutscene continuation
;   5: Follow outdoor - Following Link (pre-Maku)
;   6: Follow Maku - Following Link (Maku area)
;   7: Wait for Kydrog - Imprisoned state
;
; MESSAGES:
;   0x0E - Initial meeting dialogue
;   0x70 - Meadow Blade telepathy (her spirit in the sword)
;   0x138 - Dragon Ship rescue dialogue
;   0x220+ (planned) - Post-D7 Hall of Secrets exposition
;
; FLAGS:
;   $B6 - Story state (0=intro, 1=Maku area, 2=waiting)
;   $7EF300 - Set after Kydrog encounter (removes sprites)
;
; RELATED:
;   - kydrog.asm (captures her in intro, anchor mechanic)
;   - maku_tree.asm (her sanctuary)
;   - hyrule_dream.asm (indoor dream variant)
;   - Docs/Planning/Status/decisions.org (story rulings)
;
; TODO:
;   - Add post-rescue states (8+) for Hall of Secrets NPC ($B6 = 3)
;   - Master Sword pedestal transfer scene (beat 25)
;   - IDEA: Branching dialogue if Link possesses the "Oracle Secrets" item.
; =========================================================
; Farore

!SPRID              = Sprite_Farore
!NbrTiles           = 2   ; Number of tiles used in a frame
!Harmless           = 00  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 0   ; Number of Health the sprite have
!Damage             = 0   ; (08 is a whole heart), 04 is half heart
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 00  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 00 = standard 16x16 oval shadow ($6C) matching Link
!Shadow             = 01  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 0   ; Unused in this template (can be 0 to 7)
!Hitbox             = 0   ; 00 to 31, can be viewed in sprite draw tool
!Persist            = 00  ; 01 = your sprite continue to live offscreen
!Statis             = 00  ; 00 = is sprite is alive?, (kill all enemies room)
!CollisionLayer     = 00  ; 01 = will check both layer for collision
!CanFall            = 00  ; 01 sprite can fall in hole, 01 = can't fall
!DeflectArrow       = 00  ; 01 = deflect arrows
!WaterSprite        = 00  ; 01 = can only walk shallow water
!Blockable          = 00  ; 01 = can be blocked by link's shield?
!Prize              = 0   ; 00-15 = the prize pack the sprite will drop from
!Sound              = 00  ; 01 = Play different sound when taking damage
!Interaction        = 00  ; ?? No documentation
!Statue             = 00  ; 01 = Sprite is statue
!DeflectProjectiles = 00  ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 00  ; 01 = Impervious to arrows
!ImpervSwordHammer  = 00  ; 01 = Impervious to sword and hammer attacks
!Boss               = 00  ; 00 = normal sprite, 01 = sprite is a boss

%Set_Sprite_Properties(Sprite_Farore_Prep, Sprite_Farore_Long)

Sprite_Farore_Long:
{
  PHB : PHK : PLB
if !ENABLE_D8_FARORE_GRAPHICS == 1
  LDA.w SprSubtype,X : CMP.b #D8Farore_Subtype : BNE +
    ; Park companion silently only while actively L-swapped into Farore ($0A)
    LDA.l $7F5F6F : CMP.b #$01 : BNE .d8_follow
    LDA.l $7E02B2 : CMP.b #$0A : BNE .d8_follow
      LDA.w SprMiscD,X : CMP.b $A0 : BNE .d8_follow
      LDA.w SprMiscE,X : CMP.b $A1 : BNE .d8_follow
        LDA.b #$01 : STA.l $7F5F70      ; FaroreSwap_PartnerReady
        BRA .SpriteIsNotActive
    .d8_follow
    JSL D8Farore_Frame : BCC .SpriteIsNotActive
    LDA.b #$01 : STA.l $7F5F70          ; FaroreSwap_PartnerReady
    JSR Sprite_Farore_Draw
    JSL D8Farore_DrawGroundShadow ; native glyph/palette at this body's foot anchor
    BRA .SpriteIsNotActive
  +
endif
  LDA.b INDOORS : BEQ .outdoors
    JSR Sprite_HyruleDream_Draw
    JSL Sprite_CheckActive : BCC .SpriteIsNotActive
      JSR Sprite_HyruleDream_Main
      JMP .SpriteIsNotActive
  .outdoors
  JSR Sprite_Farore_Draw
  JSR Farore_DrawOutdoorShadow
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
if defined("SKY_D8_GATE_DEFINED")
    LDA.b OWSCR : CMP.b #$87 : BNE .normal_outdoor
      JSL SkyD8Gate_FaroreMain|$800000
      BRA .SpriteIsNotActive
  .normal_outdoor
endif
    JSR Sprite_Farore_Main
  .SpriteIsNotActive
  PLB
  RTL
}

Farore_DrawOutdoorShadow:
{
  PHP
  REP #$20
  LDA.b $00
  CMP.w #$0100 : BCC .visible_x
  CMP.w #$FFF9 : BCC .done
.visible_x
  STA.b $00
  SEP #$20
  LDA.b #$0A
  JSL $06DC5C ; native SpriteDraw_Shadow_custom_long (full 16x16 oval at X+0, Y+10)
.done
  PLP
  RTS
}

Sprite_Farore_Prep:
{
  PHB : PHK : PLB
if !ENABLE_D8_FARORE_GRAPHICS == 1
  LDA.w SprSubtype,X : CMP.b #D8Farore_Subtype : BNE +
    JSL D8Farore_Prep
    BRA .PlayIntro
  +
endif
  LDA.b #$80 : STA.w SprDefl, X ; Don't kill Farore when she goes off screen
  LDA.b INDOORS : BEQ .outdoors
    JSR Sprite_HyruleDream_Prep
    JMP .PlayIntro
  .outdoors
  LDA.b OWSCR : CMP.b #$87 : BEQ .PlayIntro
  LDA.l $7EF300 : BEQ .PlayIntro
    STZ.w SprState, X ; Kill the sprite
  .PlayIntro
  PLB
  RTL
}

; Movement key bitwise ---- udlr

WALKSPEED = 14
STORY_STATE = $B6

Sprite_Farore_Main:
{
  LDA.w SprAction, X
  JSL JumpTableLocal

  dw IntroStart
  dw MoveUpTowardsFarore
  dw MoveLeftTowardsFarore
  dw WaitAndMessage
  dw Farore_ProceedWithCutscene
  dw FaroreFollowPlayer
  dw MakuArea_FaroreFollowPlayer
  dw MakuArea_FaroreWaitForKydrog

  ; 00
  IntroStart:
  {
    LDA #$01 : STA InCutScene
    LDA $B6 : CMP.b #$01 : BEQ .maku_area
              CMP.b #$02 : BEQ .waiting
      %GotoAction(1)
      RTS
    .maku_area
    %GotoAction(6)
    RTS

    .waiting
    %GotoAction(7)
    RTS
  }

  ; 01
  MoveUpTowardsFarore:
  {
    LDA.b #WALKSPEED : NOP : STA.b $57 ; Preserve the original instruction span
    LDA.b #$08 : STA.b $49 ; Auto-movement north

    ; Link's Y Position - Y = 6C
    LDA.b $20 : CMP.b #$9C : BCC .linkistoofar
      %GotoAction(2)
    .linkistoofar
    %PlayAnimation(6, 6, 8) ; Farore look towards Link
    RTS
  }

  ; 02
  MoveLeftTowardsFarore:
  {
    ; Move Link Left
    LDA.b #WALKSPEED : NOP : STA.b $57 ; Preserve the original instruction span
    LDA.b #$02 : STA.b $49

    ; Link's X position
    LDA.b $22 : CMP.b #$1A : BCS .linkistoofar
      STZ.b $49 ; kill automove
      LDA.b #$20
      STA.w SprTimerA, X ; set timer A to 0x10
      %PlayAnimation(0, 0, 8)
      %GotoAction(3)
    .linkistoofar
    RTS
  }

  ; 03
  WaitAndMessage:
  {
    %PlayAnimation(1, 2, 8)
    LDA.b #$15
    JSL Sprite_ApplySpeedTowardsPlayer
    JSL Sprite_MoveVert
    LDA.w SprTimerA, X : BNE +
      STZ $2F
      LDA #$00 : STA InCutScene
      ; Farore's greeting (msg $0E)
      %ShowUnconditionalMessage($0E)
      %GotoAction(4)
    +
    RTS
  }

  ; 04
  Farore_ProceedWithCutscene:
  {
    LDA.w SprTimerA, X : BNE ++
      %GotoAction(5)
    ++
    RTS
  }

  ; 05
  FaroreFollowPlayer:
  {
    LDA #$01 : STA InCutScene
    LDA.b #WALKSPEED : NOP : STA.b $57 ; Preserve the original instruction span
    LDA.b #$08 : STA.b $49 ; Auto-movement north
    %PlayAnimation(3, 4, 8)

    LDA.b #$15
    JSL Sprite_ApplySpeedTowardsPlayer
    JSL Sprite_MoveVert

    LDA #$02 : STA $7EF3C5   ; (0 - intro, 1 - pendants, 2 - crystals)
    ; Part 0 storm: rain and rain sound continue through this beat and the
    ; Abyss; the storm ends when Link is back on Kalyxo (Overworld/storm.asm).
    LDA #$01 : STA $B6 ; Set Story State
    JSL Sprite_LoadGfxProperties

    %GotoAction(6)
    RTS
  }

  ; 06
  MakuArea_FaroreFollowPlayer:
  {
    %PlayAnimation(3, 4, 8)

    LDA.b #$15
    JSL Sprite_ApplySpeedTowardsPlayer
    JSL Sprite_MoveVert

    %GotoAction(6)
    RTS
  }

  ; 07
  MakuArea_FaroreWaitForKydrog:
  {
    %PlayAnimation(5, 5, 8)
    RTS
  }
}

Sprite_Farore_Draw:
{
if !ENABLE_D8_FARORE_GRAPHICS == 1
  JSL D8Farore_HideInBossArena : BCC + : RTS : +
endif
  JSL Sprite_PrepOamCoord
  JSL Sprite_OAM_AllocateDeferToPlayer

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
  LDA .chr, X
if !ENABLE_D8_FARORE_GRAPHICS == 1
  JSL D8Farore_RemapTile
endif
  STA ($90), Y
  INY
  LDA .properties, X
if !ENABLE_D8_FARORE_GRAPHICS == 1
  JSL D8Farore_RemapPalette
endif
  STA ($90), Y

  PHY

  TYA : LSR #2 : TAY

  LDA .sizes, X : ORA $0F : STA ($92), Y ; store size in oam buffer

  PLY : INY

  PLX : DEX : BPL .nextTile

  PLX

  RTS

  .start_index
    db $00, $02, $04, $06, $08, $0A, $0C
  .nbr_of_tiles
    db 1, 1, 1, 1, 1, 1, 1
  .x_offsets
    dw 0, 0
    dw 0, 0
    dw 0, 0
    dw 0, 0
    dw 0, 0
    dw 0, 0
    dw 0, -1
  .y_offsets
    dw -8, 4
    dw -8, 4
    dw 4, -8
    dw -8, 4
    dw 4, -7
    dw -8, 4
    dw 4, -7
  .chr
    db $A8, $AA
    db $A8, $88
    db $AA, $A8
    db $8A, $8C
    db $8C, $8A
    db $8A, $AC
    db $AA, $86
  .properties
    db $3B, $3B
    db $3B, $7B
    db $3B, $3B
    db $3B, $3B
    db $7B, $3B
    db $3B, $3B
    db $3B, $7B
  .sizes
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02
}
