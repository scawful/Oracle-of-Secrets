; =========================================================
; Eon Abyss Business Scrub

; Frame Data
; 0 - Looking left
; 1 - Looking right
; 2 - Idle forward
; 3-6 Pea Shooting Mouth
; 7-10 - Getting Stunned
; 11-12 - Dazed

Sprite_EonScrub_Main:
{
  LDA.w SprAction, X
  JSL JumpTableLocal

  dw EonScrub_Stalking            ; 00
  dw EonScrub_Attack              ; 01
  dw EonScrub_PostAttack          ; 02
  dw EonScrub_Recoil              ; 03
  dw EonScrub_Dazed               ; 04
  dw EonScrub_Subdued             ; 05

  dw EonScrub_PeaShot             ; 06
  dw EonScrub_Defeated            ; 07

  EonScrub_Stalking:
  {
    LDA.w SprFrame, X : CMP.b #$02 : BCC .frame_ok
      STZ.w SprFrame, X
    .frame_ok
    %PlayAnimation(0,1,16)

    JSL Sprite_PlayerCantPassThrough
    JSL Sprite_CheckDamageFromPlayer
    LDA.w SprState, X : CMP.b #$09 : BNE .done
    JSR CheckForPeaShotRedirect
    LDA.w SprAction, X : BNE .done

    JSL Sprite_IsBelowPlayer : TYA
    BNE .done
      ; Player is south (in front of scrub): pop up if far enough away.
      JSR EonScrub_DistToPlayer : CMP.b #$24 : BCC .done
        LDA.b #$20 : STA.w SprTimerA, X
        LDA.b #$02 : STA.w SprFrame, X
        LDA.b #$05 : STA.w SprTimerB, X
        %GotoAction(1)
    .done
    RTS
  }

  EonScrub_Attack:
  {
    %StartOnFrame(2)
    LDA.w SprFrame, X : CMP.b #$07 : BCC .frame_ok
      LDA.b #$02 : STA.w SprFrame, X
    .frame_ok
    LDA.w SprTimerB, X : CMP.b #$06 : BCC .timer_ok
      LDA.b #$05 : STA.w SprTimerB, X
    .timer_ok
    %PlayAnimation(2,6,5)

    JSL Sprite_PlayerCantPassThrough
    JSL Sprite_CheckDamageFromPlayer
    LDA.w SprState, X : CMP.b #$09 : BNE .done
    JSR CheckForPeaShotRedirect
    LDA.w SprAction, X : CMP.b #$01 : BNE .done

    ; Duck back into bush if Link circles behind (north) or gets close (< $20).
    JSL Sprite_IsBelowPlayer : TYA : BNE .duck
    JSR EonScrub_DistToPlayer : CMP.b #$20 : BCC .duck

    LDA.w SprTimerA, X : BNE .done
      JSR EonScrub_SpawnPeaShot
      LDA.b #$F0 : STA.w SprTimerA, X
      INC.w SprAction, X
    .done
    RTS

    .duck
    STZ.w SprFrame, X
    %GotoAction(0)
    RTS
  }

  EonScrub_PostAttack:
  {
    %StartOnFrame(2)
    LDA.w SprFrame, X : CMP.b #$03 : BCC .frame_ok
      LDA.b #$02 : STA.w SprFrame, X
    .frame_ok
    %PlayAnimation(2,2,4)
    JSL Sprite_PlayerCantPassThrough
    JSL Sprite_CheckDamageFromPlayer
    LDA.w SprState, X : CMP.b #$09 : BNE .done
    JSR CheckForPeaShotRedirect
    LDA.w SprAction, X : CMP.b #$02 : BNE .done

    ; Duck back into bush if Link circles behind (north), approaches close (< $20),
    ; or post-attack timer expires.
    JSL Sprite_IsBelowPlayer : TYA : BNE .duck
    JSR EonScrub_DistToPlayer : CMP.b #$20 : BCC .duck
    LDA.w SprTimerA, X : BNE .done
    .duck
    STZ.w SprFrame, X
    %GotoAction(0)
    .done
    RTS
  }

  EonScrub_Recoil:
  {
    %StartOnFrame(7)
    LDA.w SprFrame, X : CMP.b #$0B : BCC .frame_ok
      LDA.b #$07 : STA.w SprFrame, X
    .frame_ok
    LDA.w SprTimerB, X : CMP.b #$07 : BCC .timer_ok
      LDA.b #$06 : STA.w SprTimerB, X
    .timer_ok
    %PlayAnimation(7,10,6)

    JSL Sprite_PlayerCantPassThrough

    ; Play the spinning animation for a bit before proceeding
    LDA.w SprTimerA, X : BNE .not_done
      LDA.b #$20 : STA.w SprTimerA, X
      INC.w SprAction, X
    .not_done

    RTS
  }

  EonScrub_Dazed:
  {
    %StartOnFrame(11)
    LDA.w SprFrame, X : CMP.b #$0D : BCC .frame_ok
      LDA.b #$0B : STA.w SprFrame, X
    .frame_ok
    %PlayAnimation(11,12,11)

    JSL Sprite_PlayerCantPassThrough

    LDA.w SprTimerA, X : BNE .not_done
      %SetHarmless(1)
      INC.w SprAction, X
    .not_done

    RTS
  }

  EonScrub_Subdued:
  {
    %StartOnFrame(2)
    LDA.w SprFrame, X : CMP.b #$03 : BCC .frame_ok
      LDA.b #$02 : STA.w SprFrame, X
    .frame_ok
    %PlayAnimation(2,2,1)

    JSL Sprite_PlayerCantPassThrough

    LDA.w SprMiscF, X : BNE .no_talk
      JSR BusinessScrub_ShowSubduedMessage : BCC .no_talk
      JSR DekuScrub_GiveRandomPrize
      LDA.b #$01 : STA.w SprMiscF, X
      STZ.w SprPrize, X
      LDA.b #$06 : STA.w SprState, X
      LDA.b #$1F : STA.w SprTimerA, X
    .no_talk
    RTS
  }

  EonScrub_PeaShot:
  {
    %StartOnFrame(13)
    LDA.w SprFrame, X : CMP.b #$0E : BCC .frame_ok
      LDA.b #$0D : STA.w SprFrame, X
    .frame_ok
    %PlayAnimation(13,13,3)

    JSL BusinessScrub_PeaShotContact

    JSL Sprite_MoveVert
    JSL Sprite_CheckTileCollision
    LDA.w SprCollision, X : BEQ .no_collision
      STZ.w SprState, X
    .no_collision

    JSL Sprite_CheckDamageFromPlayer : BCC .no_damage
      ; Apply force in the opposite direction and keep nut alive through sword deflect
      LDA.b #$FF : STA.w SprHealth, X
      LDA #-16 : STA.w SprYSpeed, X
    .no_damage
    RTS
  }

  EonScrub_Defeated:
  {
    LDA.w SprFrame, X : CMP.b #$02 : BCC .frame_ok
      STZ.w SprFrame, X
    .frame_ok
    %PlayAnimation(0,1,16)
    JSL Sprite_PlayerCantPassThrough
    RTS
  }
}


EonScrub_SpawnPeaShot:
{
  JMP SpawnPeaShot
}

; =========================================================

Sprite_EonScrub_Draw:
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

  LDA.w SprFrame, X : CLC : ADC.w SprGfx, X : CMP.b #$0E : BCC .frame_ok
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

  ; =========================================================

  .start_index
  db $00, $02, $04, $06, $08, $0A, $0C, $0E, $10, $12, $14, $16, $18, $1A
  .nbr_of_tiles
  db 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0
  .x_offsets
  dw 0, 0
  dw 0, 0
  dw 0, 0
  dw 0, 0
  dw 0, 0
  dw 0, 0
  dw 0, 0
  dw 0, 0
  dw 0, 0
  dw 0, 0
  dw 0, 0
  dw 0, 0
  dw 0, 0
  dw 0
  .y_offsets
  dw 0, -8
  dw 0, -8
  dw 0, -12
  dw 0, -12
  dw 0, -12
  dw 0, -12
  dw 0, -12
  dw 0, -12
  dw 0, -12
  dw 0, -8
  dw 0, -4
  dw 0, -16
  dw 0, -16
  dw 0
  .chr
  db $20, $0A
  db $20, $0A
  db $24, $0A
  db $22, $0A
  db $00, $0A
  db $02, $0A
  db $04, $0A
  db $08, $0A
  db $06, $0A
  db $28, $0A
  db $26, $0A
  db $2C, $0C
  db $2C, $0C
  db $2A
  .properties
db $33, $33
db $73, $33
db $33, $33
db $33, $33
db $33, $33
db $33, $33
db $33, $33
db $33, $33
db $33, $33
db $33, $33
db $33, $33
db $33, $33
db $73, $73
db $33
.sizes
db $02, $02
db $02, $02
db $02, $02
db $02, $02
db $02, $02
db $02, $02
db $02, $02
db $02, $02
db $02, $02
db $02, $02
db $02, $02
db $02, $02
db $02, $02
db $02
}
; 16-bit clamped Manhattan distance: A = min($FF, |SprX16 - POSX16| + |SprY16 - POSY16|).
EonScrub_DistToPlayer:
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
