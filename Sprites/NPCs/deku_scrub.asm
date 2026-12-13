; =========================================================
; Deku Scrub NPCs (Multiple Variants)
;
; NARRATIVE ROLE: Transformation quest NPCs. The cursed Deku Scrub gives
;   Link the Deku Mask after being healed with the Song of Healing. The
;   Deku Butler and Princess appear in Tail Palace (D2) dungeon context
;   and have peacetime variants for post-dungeon content.
;
; TERMINOLOGY: "Deku Scrub" = DekuScrubNPCs
;   - "Withering Deku" - Cursed scrub who needs Song of Healing
;   - "Deku Butler" - Subtype 1, palace servant
;   - "Deku Princess" - Subtype 2, Tail Palace royalty
;   - Same Song of Healing -> mask pattern as the Zora Princess (D4)
;
; VARIANTS (via SprSubtype):
;   0x00: Default - Cursed/Withering Deku Scrub
;   0x01: Deku Butler - Tail Palace servant
;   0x02: Deku Princess - Tail Palace royalty
;
; AREA-SPECIFIC BEHAVIOR:
;   AreaIndex 0x2E: Deku Butler peacetime (state 7)
;   AreaIndex 0x2F: Deku Princess peacetime (state 8)
;
; STATES:
;   0: EstadoInactivo - Idle, show initial message
;   1: QuiereCuracion - Wait for Song of Healing
;   2: DarMascara - Play transformation, show thanks
;   3: Regalo - Give Deku Mask item
;   4: Withered - Post-quest withered appearance
;   5: DekuButler - Butler dialogue (0x80)
;   6: DekuPrincess - Princess dialogue (0xC3)
;   7: DekuButler_Peacetime - Post-D2 butler (0x1B9)
;   8: DekuPrincess_Peacetime - Post-D2 princess (0x1BA)
;
; MESSAGES:
;   0x80 - Deku Butler dialogue
;   0xC3 - Deku Princess dialogue
;   0x140 - Initial meeting ("Help me...")
;   0x141 - Thanks after healing
;   0x1B9 - Butler peacetime
;   0x1BA - Princess peacetime
;
; FLAGS READ:
;   $7EF301 - Deku Mask quest done
;   SongFlag - Check for Song of Healing played
;   Crystals bit 0x10 - Tail Palace cleared (despawn condition)
;
; FLAGS WRITTEN:
;   SideQuestProg |= 0x04 - Found withering Deku Scrub
;   SideQuestProg2 |= 0x10 - Deku Scrub soul freed
;   $7EF301 = 1 - Deku Mask obtained
;   MapIcon = 2 - Set after peacetime dialogue (not with !ENABLE_MAP_ICON_TIMELINE)
;
; ITEMS GIVEN:
;   0x11 - Deku Mask
;
; RELATED:
;   - mask_salesman.asm (teaches Song of Healing)
;   - zora_princess.asm (similar Song of Healing pattern)
;   - Tail Palace (D2 dungeon context)
; =========================================================

!SPRID              = Sprite_DekuScrubNPCs
!NbrTiles           = 06  ; Number of tiles used in a frame
!Harmless           = 01  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 00  ; Number of Health the sprite have
!Damage             = 00  ; Bump damage class 0-9 ($06F427; harmless sprite)
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 00  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 01 = small shadow, 00 = no shadow
!Shadow             = 00  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 00  ; Unused in this DekuScrub (can be 0 to 7)
!Hitbox             = 03  ; 00 to 31, can be viewed in sprite draw tool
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

%Set_Sprite_Properties(Sprite_DekuScrub_Prep, Sprite_DekuScrub_Long)

Sprite_DekuScrub_Long:
{
  PHB : PHK : PLB
if defined("MM_DEKU_CAST_DEFINED")
  LDA.w SprSubtype, X
  CMP.b #$03 : BCC .mm_native_draw
    PLB
    JML MMDekuCast_Long|$800000
  .mm_native_draw
endif
  JSR Sprite_DekuScrub_Draw
if defined("TAIL_POND_WITCHES_DEFINED")
  JSL TailPond_IsHusk : BCC .ordinary
  JSL TailPond_WitchScene
  PLB : RTL
.ordinary
endif
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    JSR Sprite_DekuScrub_Main
  .SpriteIsNotActive
  PLB
  RTL
}

Sprite_DekuScrub_Prep:
{
  PHB : PHK : PLB
  LDA.b #$80 : STA.w SprDefl, X
if defined("MM_DEKU_CAST_DEFINED")
  JSL MMDekuCast_ResolveOwSubtype_Long
  LDA.w SprSubtype, X
  CMP.b #$03 : BCC .mm_native_prep
    PLB
    JML MMDekuCast_Prep_Long
  .mm_native_prep
endif

  ; Peacetime Deku Scrub NPCs (overworld OW $2E Butler / OW $2F Princess only).
  ; Guard on outdoor ($1B == 0), GameState >= 2, and Tail Palace cleared
  ; (Crystals & #$10) so Part 0 or pre-D2 visits despawn cleanly instead of
  ; triggering post-D2 peacetime dialogue.
  LDA.b $1B : BNE .continue
  LDA.b AreaIndex : CMP.b #$2E : BEQ .peacetime_butler
                    CMP.b #$2F : BNE .continue
    ; OW $2F: Peacetime Deku Princess
    LDA.b #$08 : STA.w SprAction, X
    LDA.b #$04 : STA.w SprFrame, X
    BRA .check_peacetime_gate
  .peacetime_butler
    ; OW $2E: Peacetime Deku Butler
    LDA.b #$07 : STA.w SprAction, X
    LDA.b #$03 : STA.w SprFrame, X
  .check_peacetime_gate
    LDA.l $7EF3C5 : CMP.b #$02 : BCC .despawn_peacetime ; GameState ($7EF3C5)
    LDA.l Crystals  : AND.b #$10 : BEQ .despawn_peacetime ; !Crystal_D2_TailPalace
    JMP +
  .despawn_peacetime
    STZ.w SprState, X
    JMP +
  .continue
if defined("TAIL_POND_WITCHES_DEFINED")
  JSL TailPond_IsHusk : BCC .legacy_role
  LDA.b #$04 : STA.w SprAction,X
  LDA.b #$02 : STA.w SprFrame,X
  STZ.w SprMiscC,X
  PLB : RTL
.legacy_role
endif

  LDA.w SprSubtype, X : CMP.b #$01 : BEQ .DekuButler
                        CMP.b #$02 : BEQ .DekuPrincess
  LDA.l $7EF301 : BEQ +
    LDA.b #$04 : STA.w SprAction, X
    LDA.b #$02 : STA.w SprFrame, X
    JMP +
  .DekuButler
    LDA.b #$05 : STA.w SprAction, X
    LDA.b #$03 : STA.w SprFrame, X
    JMP ++
  .DekuPrincess
    LDA.b #$06 : STA.w SprAction, X
    LDA.b #$04 : STA.w SprFrame, X
    ++
    ; Check if tail palace is cleared
    LDA.l Crystals : AND #$10 : BEQ +
      STZ.w SprState, X
  +
  PLB
  RTL
}

Sprite_DekuScrub_Main:
{
  LDA.w SprAction, X
  JSL   JumpTableLocal

  dw EstadoInactivo
  dw QuiereCuracion
  dw DarMascara
  dw Regalo
  dw Withered
  dw DekuButler
  dw DekuPrincess

  dw DekuButler_Peacetime
  dw DekuPrinces_Peacetime

  EstadoInactivo:
  {
    %PlayAnimation(0, 1, 16)
    JSL Sprite_PlayerCantPassThrough
    JSR DekuScrub_CheckSongOfHealing : BCS .healed
    %ShowSolicitedMessage($140) : BCC .no_hablaba
      ; Set journal flag: Found withering Deku Scrub
      LDA.l SideQuestProg : ORA.b #$04 : STA.l SideQuestProg
      %GotoAction(1)
    .no_hablaba
    .healed
    RTS
  }

  QuiereCuracion:
  {
    %PlayAnimation(0, 1, 16)
    JSL Sprite_PlayerCantPassThrough
    JSR DekuScrub_CheckSongOfHealing : BCS .healed
      %ShowSolicitedMessage($140)
    .healed
    RTS
  }

  ; Shared Song of Healing trigger for Action 0 (returning from Mask Shop without
  ; re-talking) and Action 1 (waiting after talking). Returns Carry SET if triggered.
  DekuScrub_CheckSongOfHealing:
  {
    LDA.b SongFlag : CMP.b #$01 : BNE .ninguna_cancion
      STZ.b SongFlag
if !ENABLE_OCARINA_SONG_TINT == 1
      LDA.b #!SongTint_Healing : JSL SongTint_Start
endif
      ; Ensure both found & freed journal bits are latched cleanly
      LDA.l SideQuestProg  : ORA.b #$04 : STA.l SideQuestProg
      LDA.l SideQuestProg2 : ORA.b #$10 : STA.l SideQuestProg2
      LDA.b #$C0 : STA.w SprTimerD, X
      %GotoAction(2)
      SEC
      RTS
    .ninguna_cancion
    CLC
    RTS
  }

  DarMascara:
  {
    %PlayAnimation(0, 1, 16)
    JSL Sprite_PlayerCantPassThrough
    LDA.w SprTimerD, X : BNE +
      %ShowUnconditionalMessage($141)
      LDA.b #$C0 : STA.w SprTimerD, X
      %GotoAction(3)
    +
    RTS
  }

  Regalo:
  {
    JSL Sprite_PlayerCantPassThrough
    LDA.w SprTimerD, X : BNE +
      PHX
      LDY   #$11 : STZ $02E9     ; Give the Deku Mask
      JSL   Link_ReceiveItem
      PLX
      LDA.b #$01 : STA.l $7EF301
      %GotoAction(4)
    +
    RTS
  }

  Withered:
  {
    %PlayAnimation(2, 2, 10)
    JSL Sprite_PlayerCantPassThrough
    RTS
  }

  DekuButler:
  {
    JSR DekuButler_TickIdleFrame
    JSL Sprite_PlayerCantPassThrough
    %ShowSolicitedMessage($080)
    RTS
  }

  DekuPrincess:
  {
    JSR DekuPrincess_TickIdleFrame
    JSL Sprite_PlayerCantPassThrough
    %ShowSolicitedMessage($0C3)
    RTS
  }

  DekuButler_Peacetime:
  {
    JSR DekuButler_TickIdleFrame
    JSL Sprite_PlayerCantPassThrough
    %ShowSolicitedMessage($1B9) : BCC +
    +
    RTS
  }

  DekuPrinces_Peacetime:
  {
    JSR DekuPrincess_TickIdleFrame
    JSL Sprite_PlayerCantPassThrough
    %ShowSolicitedMessage($1BA) : BCC +
    +
    RTS
  }

  ; Gentle periodic 2-frame idle animation (64-frame cycle: 48f open, 16f blink+bob).
  ; Butler uses frames 3/5; Princess uses frames 4/6 offset by half a cycle ($20)
  ; so they blink naturally out of phase.
  DekuButler_TickIdleFrame:
  {
    LDA.b FrameCounter : AND.b #$3F : CMP.b #$30
    LDA.b #$03 : BCC + : LDA.b #$05 : +
    STA.w SprFrame, X
    RTS
  }

  DekuPrincess_TickIdleFrame:
  {
    LDA.b FrameCounter : CLC : ADC.b #$20 : AND.b #$3F : CMP.b #$30
    LDA.b #$04 : BCC + : LDA.b #$06 : +
    STA.w SprFrame, X
    RTS
  }
}

Sprite_DekuScrub_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    RTS
  .on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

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

  ; Frames: 0-1 Cursed, 2 Withered, 3 Butler 0, 4 Princess 0, 5 Butler 1, 6 Princess 1
  .start_index
    db $00, $04, $08, $0C, $10, $14, $18
  .nbr_of_tiles
    db 3, 3, 3, 3, 3, 3, 3
  .x_offsets
    dw 4, 4, -4, -4
    dw 4, -4, -4, 4
    dw -8, -8, 8, 8
    dw -4, 4, -4, 4
    dw -4, -4, 4, 4
    dw -4, 4, -4, 4
    dw -4, -4, 4, 4
  .y_offsets
    dw 4, -4, -4, 4
    dw 4, 4, -4, -4
    dw 4, -12, -12, 4
    dw -12, -12, 4, 4
    dw 4, -12, 4, -12
    dw 4, 4, -11, -11
    dw 4, -11, 4, -11
  .chr
    db $2E, $0E, $0E, $2E
    db $2C, $2C, $0C, $0C
    db $20, $00, $02, $22
    db $04, $05, $24, $25
    db $27, $07, $27, $07
    db $24, $25, $09, $09
    db $29, $07, $29, $07
  .properties
    db $3B, $7B, $3B, $7B
    db $3B, $7B, $3B, $7B
    db $3B, $3B, $3B, $3B
    db $3B, $3B, $3B, $3B
    db $3B, $3B, $7B, $7B
    db $3B, $3B, $3B, $7B
    db $3B, $3B, $7B, $7B
  .sizes
    db $02, $02, $02, $02
    db $02, $02, $02, $02
    db $02, $02, $02, $02
    db $02, $02, $02, $02
    db $02, $02, $02, $02
    db $02, $02, $02, $02
    db $02, $02, $02, $02

; .start_index
;   db $00, $04
; .nbr_of_tiles
;   db 3, 3
; .x_offsets
;   dw 4, -4, -4, 4
;   dw 4, -4, -4, 4
; .y_offsets
;   dw 0, 0, -8, -8
;   dw 0, 0, -8, -8
; .chr
;   db $2C, $2C, $0C, $0C
;   db $2E, $2E, $0E, $0E
; .properties
;   db $33, $73, $33, $73
;   db $33, $73, $33, $73
; .sizes
;   db $02, $02, $02, $02
;   db $02, $02, $02, $02
}

