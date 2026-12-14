; =========================================================
; Business Scrub

!SPRID              = Sprite_BusinessScrub
!BusinessScrub_DmgTableRow = $7F6140 ; DMGTABLE ($7F6000) + ($14 * 16)
!NbrTiles           = 08  ; 4 death poof + max 4 body + 1 shadow (allocates 9 slots)
!Harmless           = 00  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 08  ; Number of Health the sprite have
!Damage             = 01  ; Bump damage class 1 ($06F427: 1/2 heart on all mails)
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 00  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 01 = small shadow, 00 = no shadow
!Shadow             = 00  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 00  ; Unused in this template (can be 0 to 7)
!Hitbox             = 03  ; 00 to 31, can be viewed in sprite draw tool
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

%Set_Sprite_Properties(Sprite_BusinessScrub_Prep, Sprite_BusinessScrub_Long)

Sprite_BusinessScrub_Long:
{
  PHB : PHK : PLB
  ; Keep drawing the body while SpriteModule_Die ($0DD0 == 6) counts SprTimerA
  ; down from $1F to $0A (in Region A slots after SpriteDeath_DrawPoof).
  LDA.w SprState, X : CMP.b #$06 : BNE .draw_body
    LDA.w SprTimerA, X : CMP.b #$0A : BCC .normal_scrub
  .draw_body
  LDA.w WORLDFLAG : BNE .draw_eon
    JSR Sprite_BusinessScrub_Draw
    BCS .normal_scrub
    BRA .after_draw
  .draw_eon
    JSR Sprite_EonScrub_Draw
    BCS .normal_scrub
  .after_draw
  LDA.w SprSubtype, X : CMP.b #$01 : BNE .normal_scrub
    JSL Sprite_DrawShadow
  .normal_scrub
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    LDA.w WORLDFLAG : BNE .eon
      JSR Sprite_BusinessScrub_Main
      BRA .SpriteIsNotActive
    .eon
    JSR Sprite_EonScrub_Main
  .SpriteIsNotActive
  PLB
  RTL
}

; =========================================================

Sprite_BusinessScrub_Prep:
{
  PHB : PHK : PLB
  ; Populate $7F6140..$7F614F (vanilla sprite $14 HintTile has zero sword/arrow
  ; damage classes, preventing direct sword kills and blocking OW $10 return).
  PHX
  LDX.b #$0F
  .dmg_loop
    LDA.w .dmg_row, X
    STA.l !BusinessScrub_DmgTableRow, X
    DEX : BPL .dmg_loop
  PLX
  LDA.w SprSubtype, X : CMP.b #$01 : BEQ .pea_shot
    LDA.b #$FF : STA.w SprMiscE, X ; No active PeaShot child yet
    STZ.w SprMiscF, X              ; Not subdued yet
    ; Indoors, keep the scrub alive off-camera. The template sets $0CAA bit 6
    ; (die indoors), and Sprite_PrepOAMCoord ($06E485) kills a sprite that is
    ; more than $40 px off-screen horizontally unless $0CAA bit 7 is set, so in
    ; a 4-quadrant room ($19) the scrub died on its first frame whenever Link
    ; entered another quadrant. Overworld scrubs keep the vanilla despawn.
    LDA.b $1B : BEQ .done
      LDA.w $0CAA, X : ORA.b #$80 : STA.w $0CAA, X
    BRA .done
  .pea_shot
    LDA.b #$06 : STA.w SprAction, X ; Pea Shot State
    LDA.b #$20 : STA.w SprPrize, X
    LDA.b #$FF : STA.w SprHealth, X ; Stay alive on sword deflect so nut reflects back
  .done
  PLB
  RTL

  .dmg_row
    db $03, $01, $01, $01, $01, $01, $01, $03
    db $01, $01, $02, $03, $03, $03, $01, $07
}

; =========================================================

; 0-2 - Spitting
; 3-6 - Spinning
; 7-7 - Crouching
; 8-9 - Dazed
; 10-12 - Pea Shooter Anim
; 13 - Hiding
Sprite_BusinessScrub_Main:
{
  LDA.w SprAction, X
  JSL JumpTableLocal

  dw BusinessScrub_Hiding         ; 00
  dw BusinessScrub_Attack         ; 01
  dw BusinessScrub_PostAttack     ; 02
  dw BusinessScrub_Recoil         ; 03
  dw BusinessScrub_Dazed          ; 04
  dw BusinessScrub_Subdued        ; 05

  dw BusinessScrub_PeaShot        ; 06
  dw BusinessScrub_HidingDefeated ; 07

  ; 0x00
  BusinessScrub_Hiding:
  {
    %StartOnFrame(13)
    %PlayAnimation(13,13,1)

    JSL Sprite_PlayerCantPassThrough
    JSL Sprite_CheckDamageFromPlayer
    LDA.w SprState, X : CMP.b #$09 : BNE .done
    JSR CheckForPeaShotRedirect
    LDA.w SprAction, X : BNE .done
    LDA.w $0F00, X : BNE .done ; off-camera (kept alive by $0CAA bit 7): stay hidden

    JSL Sprite_IsBelowPlayer : TYA
    BNE .done
      ; Player is south (in front of scrub): pop up if far enough away.
      JSR BusinessScrub_DistToPlayer : CMP.b #$24 : BCC .done
        LDA.b #$20 : STA.w SprTimerA, X
        STZ.w SprFrame, X
        %GotoAction(1)
    .done
    RTS
  }

  ; 0x01
  BusinessScrub_Attack:
  {
    %StartOnFrame(0)
    %PlayAnimation(0,2,8)

    JSL Sprite_PlayerCantPassThrough
    JSL Sprite_CheckDamageFromPlayer
    LDA.w SprState, X : CMP.b #$09 : BNE .done
    JSR CheckForPeaShotRedirect
    LDA.w SprAction, X : CMP.b #$01 : BNE .done

    ; Duck back into bush if Link circles behind (north) or gets close (< $20).
    JSL Sprite_IsBelowPlayer : TYA : BNE .duck
    JSR BusinessScrub_DistToPlayer : CMP.b #$20 : BCC .duck

    LDA.w SprTimerA, X : BNE .done
      JSR SpawnPeaShot
      LDA.b #$F0 : STA.w SprTimerA, X
      INC.w SprAction, X
    .done
    RTS

    .duck
    %GotoAction(0)
    RTS
  }

  ; 0x02
  BusinessScrub_PostAttack:
  {
    %StartOnFrame(0)
    %PlayAnimation(0,0,4)

    JSL Sprite_PlayerCantPassThrough
    JSL Sprite_CheckDamageFromPlayer
    LDA.w SprState, X : CMP.b #$09 : BNE .done
    JSR CheckForPeaShotRedirect
    LDA.w SprAction, X : CMP.b #$02 : BNE .done

    ; Duck back into bush if Link circles behind (north), approaches close (< $20),
    ; or post-attack timer expires.
    JSL Sprite_IsBelowPlayer : TYA : BNE .duck
    JSR BusinessScrub_DistToPlayer : CMP.b #$20 : BCC .duck
    LDA.w SprTimerA, X : BNE .done
    .duck
    %GotoAction(0)
    .done
    RTS
  }

  ; 0x03
  BusinessScrub_Recoil:
  {
    %StartOnFrame(3)
    %PlayAnimation(3,6,6)

    JSL Sprite_PlayerCantPassThrough

    ; Play the spinning animation for a bit before proceeding
    LDA.w SprTimerA, X : BNE .not_done
      LDA #$20 : STA.w SprTimerA, X ; Brief daze after the short spin.
      INC.w SprAction, X
    .not_done

    RTS
  }

  ; 0x04
  BusinessScrub_Dazed:
  {
    %StartOnFrame(8)
    %PlayAnimation(8,9,11)

    JSL Sprite_PlayerCantPassThrough

    LDA.w SprTimerA, X : BNE .not_done
      %SetHarmless(1)
      INC.w SprAction, X
    .not_done

    RTS
  }

  ; 0x05
  BusinessScrub_Subdued:
  {
    %StartOnFrame(7)
    %PlayAnimation(7,7,1)
    JSL Sprite_PlayerCantPassThrough

    LDA.w SprMiscF, X : BNE .no_talk
      JSR BusinessScrub_ShowSubduedMessage : BCC .no_talk
        JSR BusinessScrub_GivePrize
        LDA.b #$01 : STA.w SprMiscF, X
        STZ.w SprPrize, X
        LDA.b #$06 : STA.w SprState, X
        LDA.b #$1F : STA.w SprTimerA, X
    .no_talk

    RTS
  }

  ; 0x06
  BusinessScrub_PeaShot:
  {
    %StartOnFrame(10)
    %PlayAnimation(10,12,3)

    JSL BusinessScrub_PeaShotContact

    JSL Sprite_MoveVert
    JSL Sprite_CheckTileCollision
    LDA.w SprCollision, X : BEQ .no_collision
      STZ.w SprState, X
    .no_collision

    JSL Sprite_CheckDamageFromPlayer : BCC .no_damage
      ; Apply force in the opposite direction and restore nut HP so deflects never kill it
      LDA.b #$FF : STA.w SprHealth, X
      LDA #-16 : STA.w SprYSpeed, X
    .no_damage
    RTS
  }

  ; 0x07
  BusinessScrub_HidingDefeated:
  {
    %StartOnFrame(13)
    %PlayAnimation(13,13,1)

    JSL Sprite_PlayerCantPassThrough

    RTS
  }
}

; =========================================================

; Shared by BusinessScrub_Subdued and EonScrub_Subdued (both in Bank $30).
; Temporarily widens only the hitbox index ($1F) to $09 (24x24, off_y=-4 h=24,
; bottom +20 -> talk band dy<=12, matching Vasu/Ferryman/Village Dog) while
; preserving SprHitbox upper flags ($E0) and keeping combat !Hitbox=$03 in
; hostile actions 0..4. Without this, !Hitbox=$03 (bottom +17) leaves only a
; 2 px south talk band (dy=8..9) past Sprite_PlayerCantPassThrough (dy=8), so
; standing flush at dy=10..11 misses talk and releases into Tap-Roll recoil.
; Entry/Exit: M=8, X=8, X=sprite slot; returns C=1 if $12D shown, C=0 otherwise.
BusinessScrub_ShowSubduedMessage:
{
  LDA.w SprHitbox, X : PHA
  AND.b #$E0 : ORA.b #$09 : STA.w SprHitbox, X
  %ShowSolicitedMessage($12D)
  BCS .shown
    PLA : STA.w SprHitbox, X
    CLC : RTS
  .shown
  PLA : STA.w SprHitbox, X
  SEC : RTS
}

; D1 Mushroom Grotto's Secret Scroll (scawful 2026-12-02, "A: Business Scrub"):
; the room $0019 scrub (indoors only) gives receipt $33 until ScrollsFound bit 0
; is set (ItemReceipt_SecretScroll sets it); afterwards, and everywhere else,
; the usual random prize. Entry/Exit: M=8, X=8, X = sprite slot
; (Link_ReceiveItem keeps X, as DekuScrub_GiveRandomPrize already relies on).
BusinessScrub_GivePrize:
{
  LDA.b $1B : BEQ .random                       ; indoors only ($A0/$A1 persists on OW exit)
  LDA.b $A1 : BNE .random                       ; room ID high byte
  LDA.b $A0 : CMP.b #$19 : BNE .random          ; room ID low byte
  LDA.l ScrollsFound : AND.b #!Scroll_D1_MushroomGrotto : BNE .random
    LDY.b #$33 : STZ $02E9
    JSL Link_ReceiveItem
    RTS
  .random
  JMP DekuScrub_GiveRandomPrize
}

DekuScrub_GiveRandomPrize:
{
  JSL GetRandomInt : AND.b #$03
  TAY
  LDA.w .prizes, Y
  TAY : STZ $02E9
  JSL Link_ReceiveItem

  RTS

  .prizes
    ; heart arrow  10 arrows  magic
    db $42,  $43,   $44,       $45
}

CheckForPeaShotRedirect:
{
  ; Validate per-slot child tracker SprMiscE, X (never global Offspring1_Id).
  LDY.w SprMiscE, X
  BMI .done
  CPY.b #$10 : BCS .done
  LDA.w SprState, Y : CMP.b #$09 : BNE .done
  LDA.w SprType, Y : CMP.b #Sprite_BusinessScrub : BNE .done
  LDA.w SprSubtype, Y : CMP.b #$01 : BNE .done
  LDA.w SprYSpeed, Y : BPL .done ; Must be reflected northward (< 0)

  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $08

  LDA.b #$04 : STA.b $02
  STZ.b $03

  LDA.w SprY, X : STA.b $01
  LDA.w SprYH, X : STA.b $09

  PHX
  TYX
  JSL Sprite_SetupHitBox
  PLX

  JSL CheckIfHitBoxesOverlap : BCC .done
    JSL BusinessScrub_BeginRecoil
  .done
  RTS
}

SpawnPeaShot:
{
  LDA.b #Sprite_BusinessScrub
  JSL Sprite_SpawnDynamically : BMI .return ;89
.AltEntry
  LDA.b #$01 : STA.w $0E30, Y
  LDA.b #$06 : STA.w $0D80, Y
  LDA.b #$20 : STA.w SprPrize, Y
  LDA.b #$02 : STA.w SprMiscC, Y
  LDA.b #$01 : STA.w SprBump, Y
  LDA.b #$01 : STA.w SprNbrOAM, Y
  ; Initialize PeaShot frame at spawn so frame-0 draw (which runs before Main)
  ; emits a 1-tile nut inside the 2-slot (tile + shadow) OAM window instead of
  ; frame 0's multi-tile body (3 tiles in LW, 2 tiles in Eon Abyss).
  LDA.w WORLDFLAG : BNE .eon_frame
    LDA.b #$0A ; LW PeaShot frame 10 (1 tile)
    BRA .set_frame
  .eon_frame
    LDA.b #$0D ; EonScrub PeaShot frame 13 (1 tile)
  .set_frame
  STA.w SprFrame, Y
  LDA.b #$FF : STA.w SprHealth, Y ; Stay alive on sword deflect so nut reflects back
  LDA.w SprFloor, X : STA.w SprFloor, Y

  ; Track this child slot on the parent only (keep Offspring1_Id free for bosses).
  TYA : STA.w SprMiscE, X

  PHX
  ; Spawn Location
  REP #$20
  LDA.w SprCachedX
  SEP #$20
  STA.w SprX, Y : XBA : STA.w SprXH, Y

  REP #$20
  LDA.w SprCachedY : CLC : ADC.w #$000C
  SEP #$20
  STA.w SprY, Y : XBA : STA.w SprYH, Y

  TYX
  STZ.w SprXRound, X

  LDA.b #$10 : STA.w SprYSpeed, X
  STA.w SprYRound, X
  PLX

  .return
  RTS
}

; =========================================================

Sprite_BusinessScrub_Draw:
{
    JSL Sprite_PrepOamCoord : BCC .onscreen
      SEC
      RTS
    .onscreen
    STZ.b $0C
    LDA.w SprState, X : CMP.b #$06 : BEQ .dying_flash
      JSL Sprite_OAM_AllocateDeferToPlayer
      LDA.w $0B89, X : ASL A : BRA .apply_flash ; SprFlash
    .dying_flash
      LDA.w $0B89, X
    .apply_flash
    AND.b #$0E : STA.b $07

    LDA $0DC0, X : CLC : ADC $0D90, X : CMP.b #$0E : BCC .frame_ok
      LDA.b #$00
    .frame_ok
    TAY ; Animation Frame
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
    LDA .properties, X : ORA.b $0C : EOR.b $07 : STA ($90), Y

    PHY
    TYA : LSR #2 : TAY
    LDA .sizes, X : ORA $0F : STA ($92), Y ; store size in oam buffer
    PLY : INY
    PLX : DEX : BPL .nextTile

    PLX

    CLC
    RTS


  .start_index
    db $00, $03, $05, $07, $09, $0B, $0D, $0F, $11, $15, $19, $1A, $1B, $1C
  .nbr_of_tiles
    db 2, 1, 1, 1, 1, 1, 1, 1, 3, 3, 0, 0, 0, 1
  .x_offsets
    dw 0, 0, 8
    dw 0, 0
    dw 0, 0
    dw 0, 0
    dw 0, 0
    dw 0, 0
    dw 0, 0
    dw 0, 0
    dw 0, 0, -4, 12
    dw 0, 0, -4, 12
    dw 4
    dw 4
    dw 4
    dw 0, 0
  .y_offsets
    dw -8, 8, 8
    dw -8, 0
    dw -8, 0
    dw 0, -8
    dw 0, -16
    dw 0, -8
    dw -8, 0
    dw 0, -8
    dw 0, -8, -8, 0
    dw 0, -8, 0, -8
    dw 4
    dw 4
    dw 4
    dw 0, -4
  .chr
    db $84, $B4, $B5
    db $84, $94
    db $84, $A6
    db $AC, $9C
    db $A8, $88
    db $AA, $9A
    db $98, $A8
    db $AE, $9E
    db $AC, $9C, $87, $87
    db $AC, $9C, $87, $87
    db $86
    db $96
    db $97
    db $94, $84
  .properties
    db $2B, $2B, $2B
    db $2B, $2B
    db $2B, $2B
    db $2B, $2B
    db $2B, $2B
    db $2B, $2B
    db $6B, $6B
    db $2B, $2B
    db $2B, $2B, $2B, $2B
    db $2B, $2B, $2B, $2B
    db $2B
    db $2B
    db $2B
    db $2B, $2B
  .sizes
    db $02, $00, $00
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02, $00, $00
    db $02, $02, $00, $00
    db $00
    db $00
    db $00
    db $02, $02
}
; 16-bit clamped Manhattan distance: A = min($FF, |SprX16 - POSX16| + |SprY16 - POSY16|).
BusinessScrub_DistToPlayer:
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
