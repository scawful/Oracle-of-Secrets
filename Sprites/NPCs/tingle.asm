; =========================================================
; Tingle (Map Merchant)
;
; NARRATIVE ROLE: Eccentric map salesman who sells dungeon maps for
;   rupees. Provides optional content that helps with dungeon navigation.
;   His appearance hints at broader Zelda universe connections.
;
; TERMINOLOGY: "Tingle" = Tingle
;   - Sells 7 Light World dungeon maps in sequence (TingleId 0-6, bits $01-$40)
;   - In Eon Abyss (WORLDFLAG != 0), GBC Tingle sells the Fortress of Secrets
;     map independently using TingleMaps ($7EF396) bit $80 + DungeonMapSet1 $0004
;     without advancing Light World TingleId.
;   - TingleId tracks which LW map is next
;   - TingleMaps bitfield tracks purchased maps (bits $01-$40 LW, bit $80 Fortress)
;
; STATES:
;   0: Forward - Face down, track player
;   1: Right - Face right, track player
;   2: Left - Face left, track player
;   3: MapPrompt - Show purchase prompt for current map
;   4: MapSales - Process purchase transaction
;   5: PlayerSaidNo - Rejection dialogue
;
; MESSAGES:
;   0x18D - Initial greeting ("Tingle, Tingle, Kooloo-Limpah!")
;   0x18E - Purchase successful
;   0x18F - Not enough rupees
;   0x190 - All maps purchased
;   0x191-0x197 - Individual map offers (dungeons 1-7; 0x197 placeholder for DW Fortress until approved)
;   0x198 - Player declined purchase
;
; MAP COSTS:
;   Map 0: 50 rupees  (bit 0x01)
;   Map 1: 75 rupees  (bit 0x02)
;   Map 2: 100 rupees (bit 0x04)
;   Map 3: 80 rupees  (bit 0x08)
;   Map 4: 90 rupees  (bit 0x10)
;   Map 5: 60 rupees  (bit 0x20)
;   Map 6: 120 rupees (bit 0x40)
;   DW Fortress (WORLDFLAG != 0): 150 rupees (bit 0x80, DungeonMapSet1 $0004)
;
; FLAGS READ/WRITTEN:
;   TingleId - Current map index (0-7)
;   TingleMaps - Bitfield of purchased maps
;   $7EF360 - Rupees (read and decremented)
;
; CHOICE HANDLING:
;   $1CE8 - Player response (0 = yes, non-zero = no)
;
; RELATED:
;   - sram.asm (TingleId, TingleMaps definitions)
;   - Core/messages.org (message text)
; =========================================================

!SPRID              = $22
!Tingle_FortressMapBit    = $80    ; TingleMaps ($7EF396) bit 7 -> Fortress of Secrets ($040C == $1A)
!Tingle_FortressMapMask   = $0004  ; DungeonMapSet1 ($7EF368) mask for $040C == $1A (Ganon's Tower slot)
!Tingle_FortressCost      = 150    ; Rupee cost for GBC Tingle's Fortress of Secrets map
!Tingle_FortressPromptMsg = $0197  ; Safe existing map-offer placeholder until dedicated Fortress line is approved
!NbrTiles           = 05  ; Max 5 GBC Tingle OAM slots (balloon+body+hat2+sparkle; shadow is +1); Prep trims LW=2
!Harmless           = 01  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 00  ; Number of Health the sprite have
!Damage             = 00  ; Bump damage class 0-9 ($06F427; harmless sprite)
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 00  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 01 = small shadow, 00 = no shadow
!Shadow             = 00  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 00  ; Unused in this template (can be 0 to 7)
!Hitbox             = 02  ; 00 to 31, can be viewed in sprite draw tool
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

%Set_Sprite_Properties(Sprite_Tingle_Prep, Sprite_Tingle_Long)

Sprite_Tingle_Long:
{
  PHB : PHK : PLB
  LDA.b $1B : BNE .SpriteIsNotActive
  LDA.w WORLDFLAG : BEQ .light_world
    JSL GbcTingle_EnsureVram
    JSL GbcTingle_Draw
    BRA .after_draw
  .light_world
  JSR Sprite_Tingle_Draw
  .after_draw
  BCS .skip_shadow
    JSL Sprite_DrawShadow
  .skip_shadow
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    JSR Sprite_Tingle_Main
  .SpriteIsNotActive
  PLB
  RTL
}

Sprite_Tingle_Prep:
{
  PHB : PHK : PLB
  LDA.b $1B : BEQ .outdoors_prep
    STZ.w SprState, X
    PLB
    RTL
  .outdoors_prep
  ; Per-world OAM slot budget ($0E40,X, preserving top 3 flags $E0):
  ;   Light World = 2 tiles (+ shadow), Eon Abyss GBC Tingle = 5 tiles (+ shadow).
  LDA.w WORLDFLAG : BNE .dw_oam
    LDA.b #$02 : BRA .set_oam
  .dw_oam
  LDA.b #$05
  .set_oam
  STA.b $00
  LDA.w SprNbrOAM, X : AND.b #$E0 : ORA.b $00 : STA.w SprNbrOAM, X
  PLB
  RTL
}

Sprite_Tingle_Main:
{
  JSL Sprite_PlayerCantPassThrough
  LDA.w SprAction, X
  JSL JumpTableLocal

  dw Tingle_Forward
  dw Tingle_Right
  dw Tingle_Left
  dw Tingle_MapPrompt
  dw Tingle_MapSales
  dw Tingle_PlayerSaidNo

  Tingle_Forward:
  {
    %PlayAnimation(0,0,10)
    JSR Sprite_Tingle_TrackPlayer
    RTS
  }

  Tingle_Right:
  {
    %PlayAnimation(1,1,10)
    JSR Sprite_Tingle_TrackPlayer
    RTS
  }

  Tingle_Left:
  {
    %PlayAnimation(2,2,10)
    JSR Sprite_Tingle_TrackPlayer
    RTS
  }

  Tingle_MapPrompt:
  {
    %PlayAnimation(0,0,10)
    LDA $1CE8 : BNE .said_no
      LDA.w WORLDFLAG : BNE .fortress_prompt
      PHX
      LDA.l TingleId : ASL : TAX
      LDY.b #$01
      LDA.w .message_ids, X
      JSL Sprite_ShowMessageUnconditional
      PLX
      LDA.l TingleId : CMP.b #$07 : BEQ +
        %GotoAction(4)
        RTS
      +
      %GotoAction(0)
      RTS
    .fortress_prompt
      ; Eon Abyss GBC Tingle sells the Fortress of Secrets map independently
      ; via TingleMaps ($7EF396) bit $80 without touching LW TingleId.
      LDA.l TingleMaps : AND.b #!Tingle_FortressMapBit : BNE .fortress_sold_out
        %ShowUnconditionalMessage(!Tingle_FortressPromptMsg)
        %GotoAction(4)
        RTS
      .fortress_sold_out
      %ShowUnconditionalMessage($0190) ; All maps purchased
      %GotoAction(0)
      RTS
    .said_no
    %GotoAction(5)
    RTS
    .message_ids
    dw $0191
    dw $0192
    dw $0193
    dw $0194
    dw $0195
    dw $0196
    dw $0197
    dw $0190
  }

  Tingle_MapSales:
  {
    %PlayAnimation(0,0,10)
    LDA $1CE8 : BNE .said_no
      LDA.w WORLDFLAG : BEQ .lw_sale
        JMP Tingle_FortressSale
      .lw_sale
      REP #$20
      LDA.l TingleId : ASL : TAY
      LDA.l $7EF360 : CMP.w .cost, Y
      SEP #$30
      BCC .not_enough_rupees
        REP #$20
        LDA.l $7EF360 : SEC : SBC.w .cost, Y
        STA.l $7EF360
        PHA
        LDA.l DungeonMapSet1
        ORA.w .map_ownership, Y
        STA.l DungeonMapSet1
        PLA
        SEP #$30
        LDA.l TingleId : TAY
        LDA.l TingleMaps
        ORA.w .dungeon, Y
        STA.l TingleMaps
        LDA.l SideQuestProg2 : ORA.b #!SideQuest2_TingleMet : STA.l SideQuestProg2
        LDA.l TingleId : INC A : STA.l TingleId
        %ShowUnconditionalMessage($018E) ; Purchased
        STZ.w SprAction, X
        RTS
      .not_enough_rupees
      %ShowUnconditionalMessage($018F) ; Not enough rupees
      STZ.w SprAction, X
      RTS
    .said_no
    %GotoAction(5)
    RTS

    .cost
    dw 50
    dw 75
    dw 100
    dw 80
    dw 90
    dw 60
    dw 120
    .map_ownership
    dw $0200
    dw $0400
    dw $0080
    dw $0010
    dw $0040
    dw $0100
    dw $0008
    .dungeon
    db 01
    db 02
    db 04
    db 08
    db 16
    db 32
    db 64
  }

  ; Eon Abyss GBC Tingle (WORLDFLAG != 0) Fortress of Secrets map sale.
  ; Sets TingleMaps ($7EF396) bit $80 and DungeonMapSet1 ($7EF368) mask $0004
  ; independently without advancing Light World TingleId.
  Tingle_FortressSale:
  {
    LDA.l TingleMaps : AND.b #!Tingle_FortressMapBit : BNE .already_owned
    REP #$20
    LDA.l $7EF360 : CMP.w #!Tingle_FortressCost
    BCC .not_enough
      SEC : SBC.w #!Tingle_FortressCost
      STA.l $7EF360
      LDA.l DungeonMapSet1
      ORA.w #!Tingle_FortressMapMask
      STA.l DungeonMapSet1
      SEP #$20
      LDA.l TingleMaps : ORA.b #!Tingle_FortressMapBit : STA.l TingleMaps
      LDA.l SideQuestProg2 : ORA.b #!SideQuest2_TingleMet : STA.l SideQuestProg2
      %ShowUnconditionalMessage($018E) ; Purchased
      STZ.w SprAction, X
      RTS
    .not_enough
    SEP #$20
    %ShowUnconditionalMessage($018F) ; Not enough rupees
    STZ.w SprAction, X
    RTS
    .already_owned
    %ShowUnconditionalMessage($0190) ; All maps purchased
    STZ.w SprAction, X
    RTS
  }

  Tingle_PlayerSaidNo:
  {
    %ShowUnconditionalMessage($0198)
    STZ.w SprAction, X
    RTS
  }
}

Sprite_Tingle_TrackPlayer:
{
  %ShowSolicitedMessage($018D) : BCC +
    LDA.l SideQuestProg2 : ORA.b #!SideQuest2_TingleMet : STA.l SideQuestProg2
    %GotoAction(3)
    RTS
  +
  JSL Sprite_IsBelowPlayer : TYA : BEQ .below
    JSL Sprite_IsToRightOfPlayer : TYA : BNE .right
      LDA.b #$02 : STA.w SprAction, X
        JMP +
    .right
    LDA.b #$01 : STA.w SprAction, X
    JMP +
  .below
  STZ.w SprAction, X
  +
  RTS
}

Sprite_Tingle_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    SEC
    RTS
  .on_screen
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
  CLC
  RTS

  .start_index
  db $00, $02, $04
  .nbr_of_tiles
  db 1, 1, 1
  .x_offsets
  dw 0, 0
  dw 0, 0
  dw 0, 0
  .y_offsets
  dw -16, 0
  dw -16, 0
  dw -16, 0
  .chr
  db $C6, $E6
  db $C4, $E4
  db $C4, $E4
  .properties
  db $3B, $3B
  db $3B, $3B
  db $7B, $7B
  .sizes
  db $02, $02
  db $02, $02
  db $02, $02
}
