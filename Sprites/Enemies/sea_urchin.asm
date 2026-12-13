; =========================================================
; Sprite Properties
; =========================================================

!SPRID              = Sprite_SeaUrchin
!SeaUrchin_DmgTableRow = $7F6AE0 ; DMGTABLE ($7F6000) + ($AE * 16)
!SEA_URCHIN_D4_NMI_UPLOAD = 1
!NbrTiles           = 05  ; 4 death poof + 1 body + 1 shadow (allocates 6 slots)
!Harmless           = 00  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 06  ; Number of Health the sprite have
!Damage             = 04  ; Bump damage class 4 ($06F427: 1 heart all mails; overridden to 01 below)
  ; Core/early_game_balance.asm: 4 HP, damage class 1 (half heart on any
  ; mail; class 4 above is 1 heart on any mail).
  !Health           = 04
  !Damage           = 01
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
!Blockable          = 01  ; 01 = can be blocked by link's shield?
!Prize              = 03  ; 00-15 = the prize pack the sprite will drop from
!Sound              = 00  ; 01 = Play different sound when taking damage
!Interaction        = 00  ; ?? No documentation
!Statue             = 00  ; 01 = Sprite is statue
!DeflectProjectiles = 00  ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 00  ; 01 = Impervious to arrows
!ImpervSwordHammer  = 00  ; 01 = Impervious to sword and hammer attacks
!Boss               = 00  ; 00 = normal sprite, 01 = sprite is a boss

%Set_Sprite_Properties(SkyElev_D8SeaUrchin_Prep, SkyElev_D8SeaUrchin_Long);

Sprite_SeaUrchin_Long:
{
  PHB : PHK : PLB
  ; Keep drawing the body while SpriteModule_Die ($0DD0 == 6) counts SprTimerA
  ; down from $1F to $0A (in Region A slots after SpriteDeath_DrawPoof).
  ; Skip Sprite_DrawShadow during that window so the shadow allocator cannot
  ; steal the four poof slots reserved via !NbrTiles / $0E60 (SprGfxProps)
  ; DeathAnimation=0 + Shadow bit.
  LDA.w SprState, X : CMP.b #$06 : BNE .draw
    LDA.w SprTimerA, X : CMP.b #$0A : BCC .dying
  .draw
  JSR Sprite_SeaUrchin_Draw : BCS .dying
    LDA.w SprState, X : CMP.b #$06 : BEQ .dying
    JSL Sprite_DrawShadow
  .dying
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    JSR Sprite_SeaUrchin_Main
  .SpriteIsNotActive
  PLB
  RTL
}

Sprite_SeaUrchin_Prep:
{
  PHB : PHK : PLB
  ; Populate $7F6AE0..$7F6AEF (vanilla sprite $AE has all-zero DMGTABLE row).
  ; Subclasses match Crab ($58): L1 sword=2 dmg (2 hits vs 4 HP), L2+ sword/arrow=1 hit,
  ; bomb=kill, Fire Rod=burn kill ($FA), Ice Rod=8 dmg (1 hit), boomerang/hookshot=stun.
  ; Eon Sea Urchin ($0FFF != 0) keeps SprDefl bit 2 (impervious to sword/hammer) while
  ; remaining killable by Fire Rod, Ice Rod, Arrows, Bombs, and thrown objects.
  PHX
  LDX.b #$0F
  .dmg_loop
    LDA.w .dmg_row, X
    STA.l !SeaUrchin_DmgTableRow, X
    DEX : BPL .dmg_loop
  PLX
  LDA #$01 : STA.w SprPrize, X
  LDA.w WORLDFLAG : BEQ +
    ; Eon Sea Urchin impervious to sword
    LDA.b #%10000100 : STA.w SprDefl, X
    LDA.b #$07 : STA.w SprPrize, X
  +
  JSL SeaUrchin_D4_RequestVram_Long
  PLB
  RTL

  .dmg_row
    db $03, $01, $01, $01, $01, $01, $01, $03
    db $01, $01, $02, $01, $03, $03, $01, $07
}

Sprite_SeaUrchin_Main:
{
  JSL SeaUrchin_D4_EnsureVram_Long
  %PlayAnimation(0,3,8)
  %PlayerCantPassThrough()
  %DoDamageToPlayerSameLayerOnContact()
  JSL Sprite_DamageFlash_Long
  JSL Sprite_CheckIfRecoiling
  ; Skip Move and BounceFromTileCollision when stationary (saves full dual-layer BG tile check).
  LDA.w SprXSpeed, X : ORA.w SprYSpeed, X : BEQ .stationary
    JSL Sprite_Move
    JSL Sprite_BounceFromTileCollision
    BRA .check_dmg
  .stationary
  STZ.w SprCollision, X
  .check_dmg
  JSL Sprite_CheckDamageFromPlayer
  RTS
}


Sprite_SeaUrchin_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    SEC
    RTS
  .on_screen
  LDA.w SprState, X : CMP.b #$06 : BEQ .alloc_done
    JSL Sprite_OAM_AllocateDeferToPlayer
  .alloc_done

  LDA.w SprState, X : CMP.b #$06 : BEQ .dying_flash
    LDA.w SprFlash, X : ASL A : BRA .apply_flash
  .dying_flash
    LDA.w SprFlash, X
  .apply_flash
  AND.b #$0E : STA.b $08

  ; Direct 1-tile OAM emit (zero PHX/PHA/PHY loop churn).
  LDA.w SprGfx, X : CLC : ADC.w SprFrame, X : AND.b #$07 : TAY
  JSL SeaUrchin_D4_ResolveChr_Long : BCC +
    RTS
  +
  LDA.w .properties, Y : EOR.b $08 : STA.b $07
  TYA : LSR A                              ; Carry = frame & 1 (-1px Y bob)
  LDY.b #$00
  LDA.b $00 : STA.b ($90), Y
  LDA.b $01 : AND.b #$01 : ORA.b #$02 : STA.b ($92), Y
  REP #$20
  LDA.b $02 : BCC .y_even
    DEC A
  .y_even
  INY
  STA.b ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC .on_screen_y
    LDA.b #$F0 : STA.b ($90), Y
  .on_screen_y
  INY
  LDA.b $06 : STA.b ($90), Y
  INY
  LDA.b $07 : STA.b ($90), Y
  CLC
  RTS

  .properties
    db $29, $29, $69, $69, $29, $29, $69, $69
}
