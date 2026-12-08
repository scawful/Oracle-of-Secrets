; =========================================================
; Sea Zora NPC Handler (Multi-Variant Dispatcher)
;
; NARRATIVE ROLE: Central dispatcher for all Zora NPC variants. Routes
;   to the appropriate draw/main routines based on location and world.
;   Variants: Kalyxo Zora NPCs, Abyss residents, and the Zora
;   Princess in D4 (Zora Temple).
;
; TERMINOLOGY: "Zora" = Zora (dispatcher)
;   - "Sea Zora" - Kalyxo NPCs
;   - "Eon Zora" - Abyss NPCs
;   - "Zora Princess" - D4 boss room, gives Zora Mask
;   - "Eon Zora Elder" - Subtype 1, Sea Shrine guide
;
; VARIANT DETECTION (via SprMiscG):
;   0x00: Sea Zora (default) - WORLDFLAG = 0, SprSubtype = 0
;   0x01: Zora Princess - ROOM = 0x105
;   0x02: Eon Zora - WORLDFLAG = 1
;   0x03: Eon Zora Elder - SprSubtype = 1
;
; ROUTING LOGIC (Sprite_Zora_Long):
;   1. Check ROOM = 0x105 → Zora Princess (SprMiscG = 1)
;   2. Check ROOM = 0x09A & INDOORS → Keeper Sea Zora (SprMiscG = 0)
;   3. Check SprSubtype != 0 → Eon Zora Elder (SprMiscG = 3, Abyss & LW)
;   4. Check WORLDFLAG = 1 → Eon Zora (SprMiscG = 2)
;   5. Default → Sea Zora / LyraTempleZora on OW $90 (SprMiscG = 0)
;
; SEA ZORA STATES:
;   0: Forward - Face player
;   1: Right - Face right
;   2: Left - Face left
;
; SEA ZORA MESSAGES:
;   0x1A4 - Default dialogue (face forward)
;   0x1A5 - Alternative dialogue (face sideways)
;   0x1A6 - Post-D4 dialogue (Crystals bit 5 set)
;   Flippers gift: shrine keeper in room $9A, no Flippers, 0x22E then item $1E
;
; FLAGS READ:
;   Flippers - gift given once
;   ROOM - Zora Temple boss room (0x105); Shrine of Wisdom keeper room (0x9A)
;   WORLDFLAG - Kalyxo (0) vs Eon Abyss (1)
;   Crystals bit 0x20 - D4 (Zora Temple) complete
;   SprSubtype - Elder variant detection
;
; RELATED:
;   - zora_princess.asm (D4 Song of Healing, Zora Mask)
;   - eon_zora.asm (Abyss variant logic)
;   - eon_zora_elder.asm (Sea Shrine guide)
;   - Docs/Technical/sram_flag_analysis.md
; =========================================================

Sprite_Zora_Long:
{
  JSL D4Refuge_IsActor : BCC .not_refuge_actor_d4
  JML D4Refuge_Long
  .not_refuge_actor_d4
  JSL D4Zora_IsRescueActor : BCC .legacy_d4
  JML D4Zora_Long
  .legacy_d4
  PHB : PHK : PLB
  if defined("EON_JABU_QUEST")
    JSL EonJabu_Route : BCC .ordinary_zora
      PLB : RTL
    .ordinary_zora
  endif

  if defined("SEA_ZORA_CAST_NMI_UPLOAD")
    LDA.w SprSubtype, X
    CMP.b #!Sub_SeaZora_First : BCC .not_sea_zora_cast
    CMP.b #!Sub_SeaZora_Last+1 : BCS .not_sea_zora_cast
      PLB
      JML SeaZoraCast_LongHook
    .not_sea_zora_cast
  endif

  ; Check what Zora we are drawing
  REP #$30
  LDA.w ROOM : CMP.w #$0105 : BNE .not_princess
    SEP #$30
    JSR Sprite_ZoraPrincess_Draw
    LDA.b #$01 : STA.w SprMiscG, X
    JMP +
  .not_princess
  ; Shrine of Wisdom keeper (room $9A, Eon Abyss): keep the Sea Zora path so
  ; the Flippers gift in Zora_HandleDialogue runs. A still holds ROOM here.
  CMP.w #$009A : BNE .not_keeper
    LDA.w INDOORS : AND.w #$00FF : BNE .eon_draw
  .not_keeper
  SEP #$30
  LDA.w SprSubtype, X : BNE .special_zora
  LDA.w WORLDFLAG : BEQ .sea_zora
    JSR Sprite_EonZora_Draw
    JSL Sprite_DrawShadow
    LDA.b #$02 : STA.w SprMiscG, X
    JMP +
  .eon_draw
  SEP #$30
  LDA.w SprSubtype, X : BNE .special_zora
  .sea_zora
    JSL LyraTempleZora_IsActor : BCC .sea_draw
    JSL LyraTempleZora_Draw : BCS .skip_sea_shadow
      LDA.w SprNbrOAM, X : PHA
      AND.b #$E0 : ORA.b #$02 : STA.w SprNbrOAM, X
      JSL Sprite_DrawShadow
      PLA : STA.w SprNbrOAM, X
      BRA .skip_sea_shadow
    .sea_draw
    JSR Sprite_Zora_Draw : BCS .skip_sea_shadow
    .sea_shadow
    JSL Sprite_DrawShadow
    .skip_sea_shadow
    STZ.w SprMiscG, X
    JMP +
  .special_zora
  JSR Sprite_EonZoraElder_Draw
  LDA.b #$03 : STA.w SprMiscG, X
  +
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    JSR Sprite_Zora_Handler
  .SpriteIsNotActive

  PLB
  RTL
}

Sprite_Zora_Prep:
{
  if defined("SEA_ZORA_CAST_NMI_UPLOAD")
    JML SeaZoraCast_PrepHook
  else
    PHB : PHK : PLB
    PLB
    RTL
  endif
}

Sprite_Zora_Handler:
{
  LDA.w SprMiscG, X
  CMP.b #$01 : BNE .not_princess
    JSR Sprite_ZoraPrincess_Main
    RTS
  .not_princess

  JSL JumpTableLocal

  dw Sprite_Zora_Main
  dw Sprite_ZoraPrincess_Main
  dw Sprite_EonZora_Main
  dw Sprite_EonZoraElder_Main
}

Sprite_Zora_Main:
{
  JSR Zora_TrackHeadToPlayer
  JSL Sprite_PlayerCantPassThrough

  JSR Zora_HandleDialogue

  LDA.w SprAction, X
  JSL JumpTableLocal

  dw Zora_Forward
  dw Zora_Right
  dw Zora_Left

  Zora_Forward:
  {
    %PlayAnimation(0,0,10)
    RTS
  }

  Zora_Right:
  {
    %PlayAnimation(1,1,10)
    RTS
  }

  Zora_Left:
  {
    %PlayAnimation(2,2,10)
    RTS
  }
}

Zora_TrackHeadToPlayer:
{
  JSL Sprite_IsBelowPlayer : TYA : BEQ .forward
    JSL Sprite_IsToRightOfPlayer : TYA : BNE .left
      LDA.b #$01 : BRA .store
    .left
    LDA.b #$02 : BRA .store
  .forward
  LDA.b #$00
  .store
  STA.w SprAction, X
  RTS
}

Zora_HandleDialogue:
{
  ; Flippers gift (decisions.org 2026-11-18): the shrine keeper in Shrine of
  ; Wisdom room $9A gives them when Link has none.
  ; $22E plays first (approved Flippers gift line); the item is given on the
  ; next active frame, after the message box closes. SprMiscE = gift pending.
  LDA.w SprMiscE, X : BEQ .no_pending
    STZ.w SprMiscE, X
    LDA.l Flippers : BNE .no_pending
    ; Flippers alone let Link swim; King of Red Lions unlocks at Farore's
    ; Lyra Ship meeting (Dungeons/d7_cove_ship.asm -> KORL_GrantUnlock).
    LDY.b #$1E : STZ.w $02E9
    PHX : JSL Link_ReceiveItem : PLX
    RTS
  .no_pending
  LDA.b $1B : BEQ .no_gift              ; INDOORS ($7E001B)
  REP #$20
  LDA.b $A0 : CMP.w #$009A              ; ROOM ($7E00A0)
  SEP #$20
  BNE .no_gift
  LDA.l Flippers : BNE .keeper_after_gift
    %ShowSolicitedMessage($022E)
    BCC +
      INC.w SprMiscE, X
    +
    RTS
  .keeper_after_gift
    ; Once the Shrine of Wisdom Keeper has given Link the Flippers, never
    ; fall through to the side-facing $01A5 ("You can't swim, can you?").
    LDA.l Crystals : AND.b #!Crystal_D4_ZoraTemple : BNE .keeper_post_d4
      LDA.b #$A4 : BRA .keeper_show
    .keeper_post_d4
    LDA.b #$A6
    .keeper_show
    LDY.b #$01
    JSL Sprite_ShowSolicitedMessageIfPlayerFacing
    RTS
  .no_gift
  if defined("D4_LIVING_WATER_DEFINED")
    JSL D4Quest_HandleSeaZoraDialogue
    RTS
  else
    LDA.l Crystals : AND.b #$20 : BEQ +++
      %ShowSolicitedMessage($01A6)
      JMP +
    +++
    LDA.w SprAction, X : BEQ ++
      %ShowSolicitedMessage($01A5)
    JMP +
    ++
    %ShowSolicitedMessage($01A4)
    +
    RTS
  endif
}

Sprite_Zora_Draw:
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
  dw -8, 0
  dw -8, 0
  dw -8, 0
  .chr
  db $DE, $EE
  db $DC, $EC
  db $DC, $EC
  .properties
  db $35, $35
  db $35, $35
  db $75, $75
  .sizes
  db $02, $02
  db $02, $02
  db $02, $02
}
