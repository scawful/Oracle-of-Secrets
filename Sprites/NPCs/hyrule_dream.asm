; Dream 0 (Zelda's memory) lines, defined here because this file assembles
; before Sprites/NPCs/maple.asm (Sprites/all_sprites.asm include order).
!MapleMsg_MemoryZelda    = $0253
!MapleMsg_MemoryReceipt  = $0254
; Dream 0 Zelda: the MC sheet (dream_wisdom.asm loads it into slot 3).
!HD_FrameMemZelda        = 13

Sprite_HyruleDream_Prep:
{
    ; Wisdom scene actors (subtypes $D1/$D2, Sprites/NPCs/dream_wisdom.asm),
    ; Power scene actors ($D3/$D4, Sprites/NPCs/dream_power.asm)
    LDA.w SprSubtype, X : CMP.b #!DreamWisdom_SubCaptain : BCC .by_room
        CMP.b #!DreamPower_SubKing : BCC .wisdom
          JMP DreamPower_Prep
        .wisdom
      JMP DreamWisdom_Prep
    .by_room
  LDA.b ROOM : CMP.b #$51 : BEQ .king
               CMP.b #$60 : BEQ .soldier
               LDA.b #$00 : JMP .done
  .king
  ; Dream 0 (Dream_Memory, CurrentDream 3): Zelda stands in the king's place
  ; (action 0) so the king stays hidden. DreamReturn_IsDreaming gates it to
  ; the dream itself.
  JSL DreamReturn_IsDreaming : BCC .king_actor
  LDA.w CurrentDream : CMP.b #$03 : BNE .king_actor
  LDA.b #$00 : JMP .done
  .king_actor
  LDA.b #$01 : JMP .done
  .soldier
  LDA.b #$02
  .done
  STA.w SprAction, X
  RTS
}

Sprite_HyruleDream_Main:
{
    LDA.w SprSubtype, X : CMP.b #!DreamWisdom_SubCaptain : BCC .by_room
        CMP.b #!DreamPower_SubKing : BCC .wisdom
          JMP DreamPower_Main
        .wisdom
      JMP DreamWisdom_Main
    .by_room
  %SpriteJumpTable(Zelda_Idle,
                   King_Idle,
                   Soldier_Idle,
                   Memory_Speak,
                   Memory_Grant,
                   Memory_Done)

  Zelda_Idle:
  {
    STZ.w SprFrame, X
    ; Dream 0 (Dream_Memory): Zelda speaks 0x253 once, then Memory_Grant.
    JSL DreamReturn_IsDreaming : BCC .done
    LDA.w CurrentDream : CMP.b #$03 : BNE .done
    LDA.b #!HD_FrameMemZelda : STA.w SprFrame, X
    LDA.l DreamMemoryFlags : AND.b #!DreamMemory_Done : BNE .done
      %GotoAction(3)
      LDA.b #$00 : STA.w SprTimerA, X
    .done
    RTS
  }

  ; Action 3 (Dream 0 only): Zelda's line 0x253. The grant follows on the
  ; next action once the timer runs out. The timer is a stand-in for the
  ; text box's length; the native check confirms the 0x254 timing.
  Memory_Speak:
  {
    LDA.b #!HD_FrameMemZelda : STA.w SprFrame, X
    LDA.w SprTimerA, X : BNE .wait
      PHX
      %ShowUnconditionalMessage(!MapleMsg_MemoryZelda)
      PLX
      LDA.b #$C0 : STA.w SprTimerA, X
      %GotoAction(4)
    .wait
    RTS
  }

  ; Action 4 (Dream 0 only): the Song of Time grant (Maple_FinishSongOfTime_Long,
  ; SFX3 $27), the Done bit (once only), then the receipt 0x254.
  Memory_Grant:
  {
    LDA.b #!HD_FrameMemZelda : STA.w SprFrame, X
    LDA.w SprTimerA, X : BNE .wait
      PHX                                  ; the grant and the message may clobber X (sprite slot)
if defined("OCARINA_SONGS_ENGINE_INCLUDED")
      JSL Maple_FinishSongOfTime_Long
endif
      LDA.l DreamMemoryFlags : ORA.b #!DreamMemory_Done : STA.l DreamMemoryFlags
      %ShowUnconditionalMessage(!MapleMsg_MemoryReceipt)
      PLX
      %GotoAction(5)
    .wait
    RTS
  }

  Memory_Done:
  {
    LDA.b #!HD_FrameMemZelda : STA.w SprFrame, X
    RTS
  }

  King_Idle:
  {
    LDA.b #$01 : STA.w SprFrame, X
    RTS
  }

  Soldier_Idle:
  {
    LDA.b #$02 : STA.w SprFrame, X
    RTS
  }
}

; Dream 0 Zelda's colours in OBJ palette 4 (DreamMemory_ZeldaPal, the MC
; sheet's 16 words). The room's own palette loads after the stage can put
; the old Zelda colours back, so check one word each frame and rewrite both
; buffers when it differs (as horse.asm does for its cached colour).
; M = 8, X = slot (preserved).
HyruleDream_SyncMemZeldaPal:
{
  PHX
  REP #$30
  LDA.l PAL_SPR4A+$1C : CMP.l DreamMemory_ZeldaPal+$1C : BEQ .done
    LDX.w #$001E
    .copy
      LDA.l DreamMemory_ZeldaPal, X : STA.l PALB_SPR4A, X : STA.l PAL_SPR4A, X
      DEX : DEX : BPL .copy
    SEP #$30
    LDA.b #$01 : STA.b $15                ; palette upload
  .done
  SEP #$30
  PLX
  RTS
}

Sprite_HyruleDream_Draw:
{
  LDA.w SprFrame, X : CMP.b #!HD_FrameMemZelda : BNE +
    JSR HyruleDream_SyncMemZeldaPal
  +
  JSL Sprite_PrepOamCoord
  JSL Sprite_OAM_AllocateDeferToPlayer

  LDA.w SprFrame, X : TAY ;Animation Frame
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

  ; Frames 0 Zelda, 1 King, 2 Soldier (room actors). Wisdom scene
  ; (dream_wisdom.asm): 3 Captain stand-in (the soldier, head lowered),
  ; 4 Farore standing, 5 her step, head facing left toward the Captain,
  ; 6 her hand on the Captain's shoulder: new body $CE + hand $F1
  ; (DreamWisdom_LoadReachGfx), head bowed 1 px; 3 pieces = the $73 OAM
  ; budget (sheet $55 in slot 3: her chars +$40; poses: wisdom_scene
  ; farore_poses, pose B).
  ; Power scene (dream_power.asm): the king is frame 1 (sheet $35 in slot 2);
  ; Farore 7 back to the camera, 8/9 her walk up, 10 facing the camera
  ; (farore.asm frames 5, 3, 4 and 0 with sheet $55 in slot 3: chars +$40).
  ; Wisdom fall (dream_power.asm): 11 empty (one piece pushed off screen:
  ; Farore gone, a man blinking out), 12 Kydrog's silhouette (his pirate
  ; frame, kydrog.asm, with sheet $42 in slot 1: chars -$80; OBJ palette 6).
  .start_index
  db $00, $03, $07
    db $0A, $0D, $0F, $11
    db $14, $16, $18, $1A
    db $1C, $1D
    db $23 ; 13 Dream 0 Zelda (MC sheet in slot 3: head $C6, body $E6)
    db $25, $29, $2D ; 14-16 Kydreeok heads: up, mid, down (Dream 3)
    db $31 ; 17 Ocarina still (Dream 3): HUD tile art in slot 3, chars $C0/$C1/$D0/$D1
  .nbr_of_tiles
  db 2, 3, 2
    db 2, 1, 1, 2
    db 1, 1, 1, 1
    db 0, 5
    db 1
    db 3, 3, 3
    db 0
  .x_offsets
  dw -8, 8, 0
  dw -8, 8, -8, 8
  dw -4, 4, 0
    dw -4, 4, 0
    dw 0, 1
    dw 0, 1
    dw 0, -8, 0
    dw 0, 0
    dw 0, 0
    dw 0, 0
    dw 0, 0
    dw 0
    dw -8, 8, 8, -8, -8, 8
    dw 0, 0
    dw -28, -28, 28, 28
    dw -28, -28, 28, 28
    dw -28, -28, 28, 28
    dw 0
  .y_offsets
  dw -4, -4, -14
  dw -16, -16, 0, 0
  dw -4, -4, -14
    dw -2, -2, -10
    dw 4, -7
    dw 4, -7
    dw 4, 6, -6
    dw -8, 4
    dw -8, 4
    dw 4, -7
    dw -8, 4
    dw 240
    dw -12, -12, 4, 4, 20, 20
    dw -12, -4 ; the sheet's body tile repeats the head's lower 8 rows
    dw -36, -20, -36, -20
    dw -16, 0, -16, 0
    dw 4, 20, 4, 20
    dw -24
  .chr
  db $A8, $A8, $84
  db $8E, $8E, $AE, $AE
  db $A4, $A4, $A6
    db $A4, $A4, $A6
    db $EA, $C6
    db $C8, $C6
    db $CE, $F1, $C6
    db $CA, $EC
    db $CA, $CC
    db $CC, $CA
    db $E8, $EA
    db $00
    db $4C, $4E, $6E, $6C, $68, $6A
    db $C6, $E6
    db $40, $60, $40, $60
    db $42, $62, $42, $62
    db $44, $64, $44, $64
    db $C0
  .properties
  db $39, $79, $39
  db $39, $79, $39, $79
  db $39, $79, $39
    db $39, $79, $39
    db $3B, $3B
    db $7B, $3B
    db $3B, $3B, $3B
    db $3B, $3B
    db $3B, $3B
    db $7B, $3B
    db $3B, $3B
    db $3B
    db $3D, $3D, $3D, $3D, $3D, $3D
    db $39, $39 ; OBJ palette 4 = the sheet's palette (dream_wisdom.asm)
    db $3D, $3D, $7D, $7D
    db $3D, $3D, $7D, $7D
    db $3D, $3D, $7D, $7D
    db $3D
  .sizes
  db $02, $02, $02
  db $02, $02, $02, $02
  db $02, $02, $02
    db $02, $02, $02
    db $02, $02
    db $02, $02
    db $02, $00, $02
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02
    db $00
    db $02, $02, $02, $02, $02, $02
    db $02, $02
    db $02, $02, $02, $02
    db $02, $02, $02, $02
    db $02, $02, $02, $02
    db $02
}
