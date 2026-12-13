; =========================================================
; Helmet ChuChu ($05) & Giant Helmet ChuChu Miniboss ($05 sub $01)
;
; Subtypes:
;   00 - Regular Helmet / Mask ChuChu (Gust Jar inhale or Hookshot removes armor)
;   01..03 - Giant Helmet ChuChu Miniboss, detached helmet, and spore orbs
;            (implemented in Bank $2B: Sprites/Enemies/giant_helmet_chuchu.asm)
;   04..FF - unassigned: run as the regular ChuChu. The giant code gives them
;            Prep's 3-slot window but draws the 11-slot miniboss body.
!HelmetChuchu_FirstUnassignedSub = $04
; =========================================================

; Bind Sheet 0xB0 (raw $3D) into Slot 1 of D1-exclusive dungeon spriteset 43
; (['0x92', '0x91'->'0xB0', '0x9D', '0xAE']) so Helmet ChuChus coexist cleanly
; alongside DekuBabas ($86, Slot 2 NMI), StretchMushrooms ($66, Slot 2 NMI),
; Puffstools ($B1, Slot 3 NMI), and dungeon enemies (Slot 0 0x92).
pushpc
assert read1($00DD04) == $1E || read1($00DD04) == $3D, "Dungeon spriteset 43 Slot 1 moved"
org $00DD04
  db $3D
pullpc

!SPRID              = Sprite_HelmetChuchu
!NbrTiles           = 07  ; 4 death poof + max 3 body + 1 shadow (allocates 8 slots)
!Harmless           = 00  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = $08 ; Number of Health the sprite have
!Damage             = 01  ; Bump damage class 1 ($06F427: 1/2 heart on all mails)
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
!Prize              = 00  ; 00-15 = the prize pack the sprite will drop from
!Sound              = 00  ; 01 = Play different sound when taking damage
!Interaction        = 00  ; ?? No documentation
!Statue             = 00  ; 01 = Sprite is statue
!DeflectProjectiles = 00  ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 00  ; 01 = Impervious to arrows
!ImpervSwordHammer  = 00  ; 01 = Impervious to sword and hammer attacks
!Boss               = 00  ; 00 = normal sprite, 01 = sprite is a boss

%Set_Sprite_Properties(Sprite_HelmetChuchu_Prep, Sprite_HelmetChuchu_Long)

Sprite_HelmetChuchu_Long:
{
  ; Bank $79 does not mirror low WRAM: run with DBR = $00 and read this
  ; file's tables with long addressing.
  PHB : PEA.w $0000 : PLB : PLB
  LDA.w SprSubtype, X : BEQ .regular
  CMP.b #!HelmetChuchu_FirstUnassignedSub : BCS .regular
    PLB
    JML Sprite_GiantChuchu_Long
  .regular
  ; Keep drawing the body while SpriteModule_Die ($0DD0 == 6) counts SprTimerA
  ; down from $1F to $0A (in Region A slots after SpriteDeath_DrawPoof).
  LDA.w SprState, X : CMP.b #$06 : BNE .draw
    LDA.w SprTimerA, X : CMP.b #$0A : BCC .dying
  .draw
  JSR Sprite_HelmetChuchu_Draw : BCS .dying
if defined("ABYSS_GBC_ENEMIES_NMI_DEFINED")
    JSL AbyssGbcEnm_Chuchu_PostDraw
endif
    JSL Sprite_DrawShadow
  .dying
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    JSR Sprite_HelmetChuchu_Main
  .SpriteIsNotActive
  PLB
  RTL
}

; =========================================================
; 0-1: No Helmet Green
; 2-3: Mask Red
; 4-5: Helmet Green

Sprite_HelmetChuchu_Prep:
{
  PHB : PEA.w $0000 : PLB : PLB ; DBR = $00, see Sprite_HelmetChuchu_Long
  LDA.w SprSubtype, X : BEQ .regular_prep
  CMP.b #!HelmetChuchu_FirstUnassignedSub : BCS .regular_prep
    PLB
    JML Sprite_GiantChuchu_Prep
  .regular_prep
  LDA.l Sword : BEQ +
    DEC A
  +
  PHX
  TAX
  LDA.l .health, X
  PLX
  STA.w SprHealth, X
  JSL GetRandomInt : AND.b #$02 : STA.w SprAction, X
  STZ.w SprMiscB, X
  STZ.w SprMiscD, X
  STZ.w SprMiscE, X
  LDA.w SprAction, X : BNE +
    LDA.b #$04 : STA.w SprFrame, X
  +
  CMP.b #$02 : BNE +
    LDA.b #$02 : STA.w SprFrame, X
  +
if defined("ABYSS_GBC_ENEMIES_NMI_DEFINED")
  JSL AbyssGbcEnm_Chuchu_InitColor
endif
  PLB
  RTL

  .health
    db $08, $0C, $0F, $10
}

; =========================================================

Sprite_HelmetChuchu_Main:
{
  JSL Sprite_DamageFlash_Long
  %SpriteJumpTable(GreenChuchu_Helmet,
                  GreenChuchu_NoHelmet,
                  RedChuchu_Masked,
                  RedChuchu_NoMask,
                  HelmetSubtype,
                  MaskSubtype)

  GreenChuchu_Helmet:
  {
    %StartOnFrame(4)
    %PlayAnimation(4, 5, 16)
    JSL HelmetChuchu_CheckGustInhale : BCS .pop_helmet
    JSR Sprite_CheckForHookshot : BCC +
      LDA.w SprFlash, X : BEQ +
      .pop_helmet
        STZ.w SprMiscE, X
        LDA.b #$32 : JSL Sound_SetSfx3PanLong
        %GotoAction(1)
    +
    JSL Sprite_CheckDamageFromPlayer
    JSR Sprite_Chuchu_Move
    RTS
  }

  GreenChuchu_NoHelmet:
  {
    %StartOnFrame(0)
    %PlayAnimation(0, 1, 16)
    LDA.w SprMiscD, X : BNE +
      JSR HelmetChuchu_SpawnHookshotDrag
      LDA.b #$01 : STA.w SprMiscD, X
    +
    JSL Sprite_CheckDamageFromPlayer
    JSR Sprite_Chuchu_Move
    RTS
  }

  RedChuchu_Masked:
  {
    %StartOnFrame(2)
    %PlayAnimation(2, 3, 16)
    JSL HelmetChuchu_CheckGustInhale : BCS .pop_mask
    JSR Sprite_CheckForHookshot : BCC +
      LDA.w SprFlash, X : BEQ +
      .pop_mask
        STZ.w SprMiscE, X
        LDA.b #$32 : JSL Sound_SetSfx3PanLong
        %GotoAction(3)
    +
    JSL Sprite_CheckDamageFromPlayer
    JSR Sprite_Chuchu_Move
    RTS
  }

  RedChuchu_NoMask:
  {
    %StartOnFrame(6)
    %PlayAnimation(6, 7, 16)
    LDA.w SprMiscD, X : BNE +
      JSR HelmetChuchu_SpawnHookshotDrag
      LDA.b #$01 : STA.w SprMiscD, X
    +
    JSL Sprite_CheckDamageFromPlayer
    JSR Sprite_Chuchu_Move
    RTS
  }

  HelmetSubtype:
  {
    %StartOnFrame(8)
    %PlayAnimation(8, 8, 16)
    JSL Sprite_Move
    JSL Sprite_CheckIfLifted
    JSL Sprite_CheckIfRecoiling
    JSL ThrownSprite_TileAndSpriteInteraction_long
    RTS
  }

  MaskSubtype:
  {
    %StartOnFrame(8)
    %PlayAnimation(9, 9, 16)
    JSL Sprite_Move
    JSL Sprite_CheckIfLifted
    JSL Sprite_CheckIfRecoiling
    JSL ThrownSprite_TileAndSpriteInteraction_long
    RTS
  }
}

HelmetChuchu_SpawnHookshotDrag:
{
  ; Based on the subtype either spawn the helmet or the mask
  PHX
  LDA.w SprAction, X : CMP.b #$01 : BEQ .spawn_helmet
                       CMP.b #$03 : BEQ .spawn_mask

  .spawn_helmet
  LDA.b #$05
  JSL Sprite_SpawnDynamically : BMI .no_space
    LDA.b #$05 : STA.w SprAction, Y
    JMP .prepare_mask
  .no_space
  JMP .no_space2

  .spawn_mask
  LDA.b #$05
  JSL Sprite_SpawnDynamically : BMI .no_space2
  LDA.b #$04 : STA.w SprAction, Y
  .prepare_mask
    JSL Sprite_SetSpawnedCoordinates
    LDA.b #$10 : STA.w SprHealth, Y
    LDA.b #$00 : STA.w SprMiscB, Y
    LDA.b #$80 : STA.w SprTimerA, Y
    LDA.b #$01 : STA.w SprNbrOAM,  Y
    TXA : AND.b #$03 : TAX
    LDA.l .speed_x, X : STA.w SprXSpeed, Y
    LDA.l .speed_y, X : STA.w SprYSpeed, Y
  .no_space2
  PLX
  RTS

  .speed_x
    db  16, -11, -16, 11

  .speed_y
    db   0,  11,   0, -11
}

; Based on Sprite_CancelHookshot
; This is the hookshot check for the helmet/mask chuchu
; Returns carry set if hookshotting active
Sprite_CheckForHookshot:
{
  PHX
  LDX.b #$0A
  .next_ancilla
  LDA.w $0C4A, X : CMP.b #$1F : BNE .not_hooker
    PLX
    SEC
    RTS
  .not_hooker
  DEX
  BPL .next_ancilla
  PLX
  CLC
  RTS
}

Sprite_Chuchu_Move:
{
  JSL Sprite_Move
  JSL Sprite_BounceFromTileCollision
  JSL Sprite_PlayerCantPassThrough
  JSL Sprite_CheckIfRecoiling

  LDA.w SprMiscB, X
  JSL JumpTableLocal

  dw BounceTowardPlayer
  dw RecoilFromPlayer

  BounceTowardPlayer:
  {
    JSL GetRandomInt : AND.b #$02 : STA $09 ; Speed
    JSL GetRandomInt : AND.b #$07 : STA $08 ; Height

    JSL Sprite_MoveAltitude
    DEC.w $0F80,X : DEC.w $0F80,X
    LDA.w SprHeight, X : BPL .aloft
      STZ.w SprHeight, X
      LDA.b $08 : STA.w $0F80, X ; set height from 08
      LDA.b $09
      JSL Sprite_ApplySpeedTowardsPlayer
    .aloft
    LDA.w SprHeight, X : BEQ .dontmove
      JSL Sprite_Move
    .dontmove

    ; Recoil waits on SprTimerC: %PlayAnimation reloads SprTimerB every time it hits 0.
    JSL Sprite_CheckDamageFromPlayer : BCC .no_damage
      INC.w SprMiscB, X
      LDA.b #$20 : STA.w SprTimerC, X
    .no_damage

    JSL Sprite_CheckDamageToPlayer : BCC .no_attack
      INC.w SprMiscB, X
      LDA.b #$20 : STA.w SprTimerC, X
    .no_attack

    RTS
  }

  RecoilFromPlayer:
  {
    JSL GetRandomInt : AND.b #$02 : STA $09 ; Speed
    LDA.w SprX, X : CLC : ADC $09 : STA $04
    LDA.w SprY, X : SEC : SBC $09 : STA $06
    LDA.w SprXH, X : ADC #$00 : STA $05
    LDA.w SprYH, X : ADC #$00 : STA $07
    LDA $09 : STA $00 : STA $01
    JSL Sprite_ProjectSpeedTowardsEntityLong

    LDA.w SprTimerC, X : BNE .not_done
      STZ.w SprMiscB, X
    .not_done

    RTS
  }
}

; =========================================================

Sprite_HelmetChuchu_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    SEC
    RTS
  .on_screen
  LDA.w SprState, X : CMP.b #$06 : BEQ .alloc_done
    JSL Sprite_OAM_AllocateDeferToPlayer
  .alloc_done

  LDA.w SprGfx, X : CLC : ADC.w SprFrame, X : CMP.b #$0A : BCC .frame_ok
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

  ; Slot-aware Sheet 0xB0 ($3D) offset: +$00 Slot 0 (OW/Abyss), +$40 Slot 1 (D1 spr=43), +$80 Slot 2.
  JSL HelmetChuchu_GetChrSlotOffset : STA $09

  PHX
  TYX : LDA.l .nbr_of_tiles, X : TAX ;amount of tiles -1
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
  LDA $02 : CLC : ADC.l .y_offsets, X : STA ($90), Y
  CLC : ADC #$0010 : CMP.w #$0100
  SEP #$20
  BCC .on_screen_y

  LDA.b #$F0 : STA ($90), Y ;Put the sprite out of the way
  STA $0E
  .on_screen_y

  PLX ; Pullback Animation Index Offset (without the *2 not 16bit anymore)
  INY
  LDA.l .chr, X : CLC : ADC $09 : STA ($90), Y
  INY
  LDA.l .properties, X : EOR $08 : STA ($90), Y

  PHY
  TYA : LSR #2 : TAY
  LDA.b #$02 : ORA $0F : STA ($92), Y ; store size in oam buffer
  PLY : INY
  PLX : DEX : BPL .nextTile

  PLX
  CLC
  RTS


  ; =======================================================
  ;         chr     prop
  ; Mask    $04     $37
  ; Helmet  $08     $3B

  .start_index
  db $00, $02, $03, $06, $08, $0A, $0C, $0E, $0F, $10
  .nbr_of_tiles
  db 1, 0, 2, 1, 1, 1, 1, 0, 0, 0
  .y_offsets
  dw 0, -8
  dw 0
  dw 0, -8, -8
  dw 0, -4
  dw 0, -8
  dw 0, -4
  dw 0, -8
  dw 0
  dw 0
  dw 0
  .chr
  ; No Helmet Green
  db $26, $16
  db $24
  ; Mask Red
  db $26, $16, $04
  db $24, $04
  ; Helmet Green
  db $26, $08
  db $24, $08
  ; No Helmet Red
  db $26, $16
  db $24
  ; Mask
  db $04
  ; Helmet
  db $08
  .properties
  db $2B, $2B
  db $2B
  db $25, $25, $27
  db $25, $27
  db $2B, $29
  db $2B, $29
  db $25, $25
  db $25
  ; mask
  db $27
  ; helmet
  db $29
}

