; =========================================================
; Mermaid, Maple and Librarian NPC

!SPRID              = Sprite_Mermaid
!NbrTiles           = 02  ; Number of tiles used in a frame
!Harmless           = 01  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 00  ; Number of Health the sprite have
!Damage             = 00  ; (08 is a whole heart), 04 is half heart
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

%Set_Sprite_Properties(Sprite_Mermaid_Prep, Sprite_Mermaid_Long)

Sprite_Mermaid_Long:
{
  PHB : PHK : PLB
  LDA.w SprMiscE, X : BEQ .MermaidDraw
         CMP.b #$02 : BEQ .LibrarianDraw
    JSR Sprite_Maple_Draw
    JMP .Continue
  .LibrarianDraw
  JSR Sprite_Librarian_Draw
  JMP .Continue
  .MermaidDraw
  JSR Sprite_Mermaid_Draw
  .Continue
  BCS + : JSL Sprite_DrawShadow : +
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    JSR Sprite_Mermaid_Main
  .SpriteIsNotActive
  PLB
  RTL
}


Sprite_Mermaid_Prep:
{
  PHB : PHK : PLB
  LDA.b #$80 : STA.w SprDefl, X
  LDA.b #$40 : STA.w SprTimerA, X
  LDA.b #$07 : STA.w SprHitbox, X

  ; Mermaid Sprite
  STZ.w SprMiscE, X

  ; Maple Sprite
  LDA.w SprSubtype, X : CMP.b #$01 : BNE +
    LDA.b #$01 : STA.w SprMiscE, X
  +

  ; Librarian Sprite
  CMP.b #$02 : BNE ++
    LDA.b #$02 : STA.w SprMiscE, X
  ++
  PLB
  RTL
}

Sprite_Mermaid_Main:
{
  LDA.w SprMiscE, X
  JSL JumpTableLocal

  dw MermaidHandler
  dw MapleHandler
  dw LibrarianHandler

  MermaidHandler:
  {
    LDA.w SprAction, X
    JSL JumpTableLocal

    dw MermaidWait
    dw MermaidDive
    dw MermaidSwim

    MermaidWait:
    {
      %PlayAnimation(0,0, 20)
      JSL Sprite_PlayerCantPassThrough
      %ShowMessageOnContact($047) : BCC .didnt_talk
        LDA.w SprTimerA, X : BNE +
          LDA.b #$20 : STA.w SprTimerA, X
          INC.w SprAction, X
        +
      .didnt_talk
      RTS
    }

    MermaidDive:
    {
      %PlayAnimation(1,2, 14)
      LDA.w SprX, X : INC : STA.w SprX, X
      LDA.w SprTimerA, X : BNE +
        INC.w SprAction, X
        LDA.b #$04 : STA.w SprTimerA, X
      +
      RTS
    }

    MermaidSwim:
    {
      %PlayAnimation(3,3,20)
      JSL Sprite_Move
      LDA.b #10 : STA.w SprXSpeed, X
      JSR SpawnSplash
      LDA.w SprMiscD,X : BNE ++
        STZ.w SprState, X
      ++

      LDA.w SprTimerA, X : BEQ +
        LDA.b #-10 : STA.w SprYSpeed, X
        STZ.w SprXSpeed, X
        LDA.b #$01 : STA.w SprMiscD, X
        LDA.b #$04 : STA.w SprTimerA, X
      +
      RTS
    }
  }

  ; Song of Secrets quest grant placeholder until scawful approves dedicated text
  ; (see song_dialogue_alignment_proposals.md #10).
  !LibrarianMsg_TeachSongOfSecrets = $01A2
  ; Documented placeholder message ID pending scawful/ridoyie copy
  ; (matches Items/book_of_secrets.asm !BookMsg_D8_SkyTower):
  !LibrarianMsg_ScrollD8           = $023D

  LibrarianHandler:
  {
    LDA.w SprAction, X
    JSL JumpTableLocal

    dw LibrarianIdle
    dw Librarian_CheckResponse
    dw Librarian_OfferTranslation
    dw Librarian_TranslateScroll
    dw Librarian_FinishTranslation
    dw Librarian_FinishSongOfSecrets

    LibrarianIdle:
    {
      %PlayAnimation(0,1,16)
      JSL Sprite_PlayerCantPassThrough

      ; Sync legacy pre-patch scroll chests, then check if the player has any scrolls
      JSR Librarian_SyncLegacyScrolls
if defined("OCARINA_SONGS_ENGINE_INCLUDED")
      ; Song of Secrets (Song 5): if Link owns Ocarina and already translated
      ; >= 1 scroll (Scrolls != 0), talking to the Librarian teaches Song 5.
      JSL Librarian_CanTeachSongOfSecrets_Long : BCC .no_secrets_song
        %ShowSolicitedMessage(!LibrarianMsg_TeachSongOfSecrets) : BCC .secrets_wait
          LDA.b #$05 : STA.w SprAction, X
        .secrets_wait
        RTS
      .no_secrets_song
endif
      JSR Librarian_CheckForNoMaps : BCC +
        %ShowSolicitedMessage($012E)
        RTS
      +

      ; If all 8 scrolls are translated
      JSR Librarian_CheckForAllMaps : BCC ++
        %ShowSolicitedMessage($01A3)
        RTS
      ++

      ; Ah, another scroll!
      %ShowSolicitedMessage($01A0) : BCC +++
        INC.w SprAction, X
      +++

      RTS
    }

    Librarian_CheckResponse:
    {
      %PlayAnimation(0,1,16)
      LDA $1CE8 : BEQ .translate
                  CMP.b #$01 : BNE .finish
        ; Check for previous translation
        LDA.l Scrolls : BEQ .finish
          LDA.l PrevScroll
          STA.w SprMiscG, X
          %GotoAction(3)
          RTS
      .translate
      INC.w SprAction, X
      RTS
      .finish
      STZ.w SprAction, X
      RTS
    }

    ; Bitfields for ownership of various dungeon items
    ;   SET 2        SET 1
    ; xced aspm    wihb tg..
    ;   c - Hyrule Castle
    ;   x - Sewers
    ;   a - Agahnim's Tower
    ;
    ;   e - Eastern Palace
    ;   d - Desert Palace
    ;   h - Tower of Hera
    ;
    ;   p - Palace of Darkness (Mushroom Grotto)
    ;   s - Swamp Palace (Tail Palace)
    ;   w - Skull Woods  (Kalyxo Castle)
    ;   b - Thieves' Town (Zora Temple)
    ;   i - Ice Palace (Glacia Estate)
    ;   m - Misery Mire (Goron Mines)
    ;   t - Turtle Rock (Dragon Ship)
    ;   g - Ganon's Tower
    Librarian_OfferTranslation:
    {
      %PlayAnimation(0,1,16)
      JSL Sprite_PlayerCantPassThrough
      %ShowUnconditionalMessage($01A1)

      LDY.b #$00
      .check_next
        LDA.l Scrolls : AND.w .scroll_bits, Y : BNE .skip
        LDA.l ScrollsFound : AND.w .scroll_bits, Y : BEQ .skip
          LDA.l Scrolls : ORA.w .scroll_bits, Y : STA.l Scrolls
          TYA : STA.w SprMiscG, X
          INC.w SprAction, X
          RTS
      .skip
        INY
        CPY.b #.scroll_bits_end-.scroll_bits : BCC .check_next
      STZ.w SprAction, X
      RTS

      .scroll_bits
        db !Scroll_D1_MushroomGrotto
        db !Scroll_D2_TailPalace
        db !Scroll_D3_KalyxoCastle
        db !Scroll_D4_ZoraTemple
        db !Scroll_D5_GlaciaEstate
        db !Scroll_D6_GoronMines
        db !Scroll_D7_DragonShip
        db !Scroll_D8_SkyTower
      .scroll_bits_end
    }

    Librarian_TranslateScroll:
    {
      %PlayAnimation(0,1,16)

      PHX
      LDA.w SprMiscG, X
      STA.l PrevScroll
      ASL A : TAX
      LDA.w .scroll_messages+1, X : TAY
      LDA.w .scroll_messages, X
      JSL Sprite_ShowMessageUnconditional
      PLX

      INC.w SprAction, X

      RTS

      .scroll_messages
        dw $0199
        dw $019A
        dw $019B
        dw $019C
        dw $019D
        dw $019E
        dw $019F
        dw !LibrarianMsg_ScrollD8
    }

    Librarian_FinishTranslation:
    {
      %PlayAnimation(0,1,16)
      %ShowUnconditionalMessage($01A2)
if defined("OCARINA_SONGS_ENGINE_INCLUDED")
      JSL Librarian_CanTeachSongOfSecrets_Long : BCC .done_translate
        LDA.b #$05 : STA.w SprAction, X
        RTS
      .done_translate
endif
      STZ.w SprAction, X
      RTS
    }

    ; 05 - Runs on the first active frame after scroll/Song of Secrets message closes.
    ; Grants Song of Secrets (Song 5) via SongBits and plays centered SFX1.$19.
    Librarian_FinishSongOfSecrets:
    {
if defined("OCARINA_SONGS_ENGINE_INCLUDED")
      JSL Librarian_FinishSongOfSecrets_Long
endif
      STZ.w SprAction, X
      RTS
    }
  }
}

Librarian_CheckForAllMaps:
{
  LDA.l Scrolls : CMP.b #$FF : BEQ .all_scrolls
  CLC
  RTS
  .all_scrolls
  SEC
  RTS
}

Librarian_CheckForNoMaps:
{
  LDA.l ScrollsFound : BNE .not_no_maps
  LDA.l Scrolls : BNE .not_no_maps
  SEC
  RTS
  .not_no_maps
  CLC
  RTS
}

; Old-save compatibility: preserve scrolls found before this patch (DNGMAP set
; with TingleMaps clear) and already-translated Scrolls bits without letting
; Tingle-bought maps unlock untranslated scrolls. Preserves X/Y.
Librarian_SyncLegacyScrolls:
{
  PHX
  PHY
  LDY.b #$06
  .loop
    LDA.l ScrollsFound : AND.w .scroll_bits, Y : BNE .next
    LDA.l Scrolls : AND.w .scroll_bits, Y : BNE .mark_found
    LDA.l TingleMaps : AND.w .scroll_bits, Y : BNE .next
    TYA : ASL A : TAX
    REP #$20
    LDA.l DNGMAP1 : AND.w .map_masks, X
    SEP #$20
    BEQ .next
  .mark_found
    LDA.l ScrollsFound : ORA.w .scroll_bits, Y : STA.l ScrollsFound
  .next
    DEY : BPL .loop
  PLY
  PLX
  RTS

  .scroll_bits
    db !Scroll_D1_MushroomGrotto
    db !Scroll_D2_TailPalace
    db !Scroll_D3_KalyxoCastle
    db !Scroll_D4_ZoraTemple
    db !Scroll_D5_GlaciaEstate
    db !Scroll_D6_GoronMines
    db !Scroll_D7_DragonShip

  .map_masks
    dw $0200 ; D1 Mushroom Grotto
    dw $0400 ; D2 Tail Palace
    dw $0080 ; D3 Kalyxo Castle
    dw $0010 ; D4 Zora Temple
    dw $0040 ; D5 Glacia Estate
    dw $0100 ; D6 Goron Mines
    dw $0008 ; D7 Dragon Ship
}

Sprite_Mermaid_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .draw_on_screen
    SEC
    RTS
  .draw_on_screen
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
  db $00, $02, $04, $05
  .nbr_of_tiles
  db 1, 1, 0, 1
  .x_offsets
  dw 0, 0
  dw 4, -4
  dw 0
  dw 0, 0
  .y_offsets
  dw -8, 8
  dw -4, -4
  dw 4
  dw 0, 8
  .chr
  db $0E, $2E
  db $0B, $0C
  db $2B
  db $09, $29
  .properties
  db $79, $79
  db $79, $79
  db $79
  db $79, $79
  .sizes
  db $02, $02
  db $02, $02
  db $02
  db $02, $02
}

Sprite_Maple_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .draw_on_screen
    SEC
    RTS
  .draw_on_screen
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

  LDA $00 : STA ($90), Y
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

  LDA #$02 : ORA $0F : STA ($92), Y ; store size in oam buffer

  PLY : INY

  PLX : DEX : BPL .nextTile

  PLX

  CLC
  RTS


  .start_index
  db $00, $02
  .nbr_of_tiles
  db 1, 1
  .y_offsets
  dw -8, 0
  dw 0, -8
  .chr
  db $13, $23
  db $25, $15
  .properties
  db $39, $39
  db $39, $39
}

Sprite_Librarian_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .draw_on_screen
    SEC
    RTS
  .draw_on_screen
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
  db $00, $02
  .nbr_of_tiles
  db 1, 1
  .x_offsets
  dw 0, 0
  dw 0, 0
  .y_offsets
  dw 0, -10
  dw -9, 0
  .chr
  db $2A, $24
  db $24, $28
  .properties
  db $39, $39
  db $39, $39
  .sizes
  db $02, $02
  db $02, $02
}
