; =========================================================
; Happy Mask Salesman / Curio Peddler Split ($E8)
; =========================================================
; Indoor Real Happy Mask Salesman (Room $011F / $1B != 0 && SprSubtype == 0):
;   - Streams 2,048 B linear 4BPP sheet (Data/graphics/npcs/mm_hms.4bpp) via
;     8-stage Slot 1 NMI DMA ($5400-$57FF, <= 256 B/frame) from Bank $66.
;   - Loads 30 B BGR555 C1-A Royal Violet + Deep Ink (#181020) palette into
;     conflict-free SP6 Row 14 ($7EC4C2/$7EC6C2, OAM attr $2D; never touches
;     Link SP7 or Sword/Shield SP5).
;   - Draws outlined MM HMS (F0/F1) + Giant Backpack (8 x 16x16 OAM slots)
;     and preserves the Song of Healing / Bunny Hood / Stone Mask states 0..10.
;
; Curio Peddler (OW $10 / outdoors $1B == 0 OR SprSubtype != 0):
;   - Draws existing Mask Salesman sheet $4E tiles ($80/$82/$84/$A0, SP4)
;     without touching Slot 1 or SP6.
;   - Dispatches Yoshi Doll Step $01 starter via Items/trading_quest.asm
;     using existing vanilla placeholder message IDs only (zero dialogue prose).
; =========================================================

!MM_HMS_NMI_UPLOAD  = 1
!MM_HMS_NMI_DEFINED = 1

if not(defined("MM_HMS_WRAM_DEFINED"))
  MmHms_VramState = $7F57C4
  MmHms_LastArea  = $7F57C5
  MmHms_LastInd   = $7F57C6
  MmHms_PalSynced = $7F57C7
endif
!MmHms_PalBufSp6   = $7EC4C0 ; PALB_SPR6A
!MmHms_PalCgramSp6 = $7EC6C0 ; PAL_SPR6A

; Existing harmless placeholder message ID constants for Curio Peddler.
!PeddlerMsg_OfferYoshi   = $00E5
!PeddlerMsg_HoldingYoshi = $00E9
!PeddlerMsg_PostTrade    = $0028

!SPRID              = Sprite_MaskSalesman
!NbrTiles           = 07 ; 8 OAM slots (4 HMS 16x16 + 4 Pack 16x16; Peddler uses 4)
!Harmless           = 01  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 00  ; Number of Health the sprite have
!Damage             = 00  ; Bump damage class 0-9 ($06F427; harmless sprite)
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 01  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 01  ; 01 = small shadow, 00 = no shadow
!Shadow             = 01  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 04  ; Universal SP4 fallback for Peddler (MM HMS uses SP6 $2D)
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

%Set_Sprite_Properties(Sprite_MaskSalesman_Prep, Sprite_MaskSalesman_Long)

Sprite_MaskSalesman_Long:
{
  PHB : PHK : PLB
  LDA.b $1B : BEQ .peddler
  LDA.w SprSubtype, X : BNE .peddler
    JSL MmHms_Draw_Long
    JSL Sprite_CheckActive : BCC .SpriteIsNotActive
      JSR Sprite_MaskSalesman_Main
    BRA .SpriteIsNotActive
.peddler
  JSR Sprite_MaskSalesman_Draw
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    %PlayAnimation(0, 1, 16)
    JSL MmHms_PeddlerMain_Long
  .SpriteIsNotActive
  PLB
  RTL
}

Sprite_MaskSalesman_Prep:
{
  PHB : PHK : PLB
  LDA.b $1B : BEQ .done
  LDA.w SprSubtype, X : BNE .done
    JSL MmHms_Prep_Long
.done
  PLB
  RTL
}

Sprite_MaskSalesman_Main:
{
  JSL Sprite_PlayerCantPassThrough
if defined("TAIL_POND_SCENE_ENABLED")
  ; Room setup can replace SP7 while the Deku sheet remains selected. Restore
  ; both copies once on the first playable frame in Deku form, after the fade.
  LDA.b $10 : CMP.b #$07 : BNE .dispatch
  LDA.b $11 : BNE .dispatch
  LDA.w $02B2 : CMP.b #$01 : BEQ .deku
    STZ.w SprMiscF,X
    BRA .dispatch
  .deku
  LDA.w SprMiscF,X : BNE .dispatch
  INC.w SprMiscF,X
  PHX : JSL UpdateDekuPalette : PLX
  .dispatch
endif

  LDA.w SprAction, X
  JSL JumpTableLocal

  dw InquiryHandler
  dw NoOcarina
  dw HasOcarina
  dw TeachLinkSong
  dw InquiryHandler   ; 0x04 retired: Bunny Hood sale moved to the Toto Ranch Cucco Roundup
  dw OfferStoneMask
  dw PlayerSaidNoToMask
  dw PlayerHasAllMasks
  dw InquiryHandler   ; 0x08 retired: Bunny Hood purchase (Sprites/NPCs/ranch_cucco_roundup.asm)
  dw BoughtStoneMask
  dw NotEnoughMoney
if defined("TAIL_POND_SCENE_ENABLED")
  dw HealingPerformance
  dw ShowDekuMask
  dw ExplainDekuMask
endif

  ; 0x00
  InquiryHandler:
  {
    %PlayAnimation(0, 1, 16)
if defined("TAIL_POND_SCENE_ENABLED")
    LDA.w SprTimerD,X : BNE .didnt_converse
endif
    ; Player owns the Ocarina ($7EF34C >= 1) and has not yet learned Song of Healing
    LDA.l $7EF34C : BEQ .shop_prompt
if defined("OCARINA_SONGS_ENGINE_INCLUDED")
      LDA.b #$01 : JSL Ocarina_SongLearned_Bank6A : BCC .has_ocarina
else
      CMP.b #$02 : BCC .has_ocarina
endif
    .shop_prompt
if defined("TAIL_POND_SCENE_ENABLED")
    ; The lesson can be heard again until Link plays his answer.
    LDA.l DekuVillageQuestFlags : BIT.b #!DekuVillage_Cursed : BEQ +
      LDA.l Flute : BNE .has_ocarina
    +
endif
      ; Player has no Ocarina or already knows Song of Healing
      ; Do you want to buy a mask?
      %ShowSolicitedMessage($E5) : BCC .didnt_converse
        LDA $1CE8 : BNE .player_said_no

        ; Player wants to buy a mask
if defined("OCARINA_SONGS_ENGINE_INCLUDED")
        LDA.b #$01 : JSL Ocarina_SongLearned_Bank6A : BCS .has_song_healing
else
        LDA.l $7EF34C : CMP.b #$02 : BCS .has_song_healing
endif

          ; No Ocarina yet
          %GotoAction(1)
          RTS

    .has_ocarina
    %GotoAction(2)
    RTS

    .has_song_healing
      ; The Bunny Hood is earned at Toto Ranch (decisions.org 2026-11-25), not sold here.
      LDA.l $7EF352 : CMP.b #$01 : BCS .has_stone_mask
      %GotoAction(5)
      RTS
    .has_stone_mask
      %GotoAction(7)
      RTS

    .player_said_no
      %GotoAction(6)
    .didnt_converse
    RTS
  }

  ; 0x01 - Link has not yet gotten the Ocarina
  NoOcarina:
  {
    %PlayAnimation(0, 1, 16)
    ; Set journal flag: Met Mask Salesman (hint to get Ocarina)
    LDA.l SideQuestProg : ORA.b #$01 : STA.l SideQuestProg
    %ShowUnconditionalMessage($E9) ; Go get the Ocarina first!
    %GotoAction(0)
    RTS
  }

  ; 0x02 - Link has the Ocarina, waiting for Link to talk to Mask Salesman
  HasOcarina:
  {
    %PlayAnimation(0, 1, 16)
    %ShowSolicitedMessage($081) : BCC .wait_talk ; Must actually converse before teaching!
      %GotoAction(3)
    .wait_talk
    RTS
  }

  ; 0x03 - Teach Song of Healing (Song 1)
  TeachLinkSong:
  {
    LDA.b $10 : CMP.b #$0E : BEQ .wait_dialog ; Wait until $081 text box closes
if defined("OCARINA_SONGS_ENGINE_INCLUDED")
    LDA.b #$01 : JSL Ocarina_GrantSong_Long
else
    LDA.l $7EF34C : CMP.b #$02 : BCS .flute_ok
      LDA.b #$02 : STA.l $7EF34C
    .flute_ok
    LDA.l SideQuestProg2 : ORA.b #$04 : STA.l SideQuestProg2
endif
if defined("TAIL_POND_SCENE_ENABLED")
    ; Let the demonstration finish before another conversation or ocarina cast.
    LDA.l Ocarina_CooldownTable : STA.w SprTimerD,X : STA.l Ocarina_Cooldown
    LDA.w $012C : BNE +
      LDA.b #$F2 : STA.w $012C
      LDA.b #$01 : STA.l Ocarina_BgmDucked
    +
endif
    LDA.b #$13 : STA.w $012E ; Centered Song of Healing learned sound
    %GotoAction(0)
    .wait_dialog
    RTS
  }

if defined("TAIL_POND_SCENE_ENABLED")
  ; Started only by Link playing Healing near the Salesman, including on a return visit.
  HealingPerformance:
    %PlayAnimation(0, 1, 13)
    LDA.w SprTimerD,X : BNE .wait
    PHX : JSL TailPond_HealCurse : PLX
    LDA.b #24 : STA.w SprTimerD,X ; let the transformation cloud clear
    %GotoAction($0C)
    .wait
    RTS

  ShowDekuMask:
    LDA.w SprTimerD,X : BNE .wait
    STZ.w $02E4
    LDA.b #24 : STA.w SprTimerD,X
    %GotoAction($0D)
    LDY.b #$11 : STZ.w $02E9
    PHX : JSL Link_ReceiveItem : PLX
    .wait
    RTS

  ExplainDekuMask:
    ; Vanilla skips item text in shop $011F ($08C562). Show the existing mask
    ; instructions after the player has had a moment to see the raised item.
    LDA.w SprTimerD,X : BNE .wait
    %GotoAction(0)
    %ShowUnconditionalMessage($0065)
    .wait
    RTS
endif

  ; 0x05 - Offer Stone Mask
  OfferStoneMask:
  {
    %PlayAnimation(0, 1, 16)
    %ShowUnconditionalMessage($082) ; Stone Mask for 650 rupees?
    %GotoAction(9)
    RTS
  }

  ; 0x06 - Player said no to buying a mask
  PlayerSaidNoToMask:
  {
    %PlayAnimation(0, 1, 16)
    %ShowUnconditionalMessage($E8)
    %GotoAction(0)
    RTS
  }

  ; 0x07 - Player has all the masks
  PlayerHasAllMasks:
  {
    %PlayAnimation(0, 1, 16)
    %ShowUnconditionalMessage($028)
    %GotoAction(0)
    RTS
  }

  BoughtStoneMask:
  {
    %PlayAnimation(0, 1, 16)
    LDA $1CE8 : BNE .player_said_no
      REP #$20
      LDA.l $7EF360 : CMP.w #$352 ; 850 rupees
      SEP #$30
      BCC .not_enough_rupees

        LDY #$19 ; Stone Mask
        STZ.w $02E9
        PHX
        JSL Link_ReceiveItem
        PLX

        REP #$20
        LDA.l $7EF360
        SEC : SBC.w #$352 ; Subtract 850 rupees
        STA.l $7EF360
        SEP #$30

        %ShowUnconditionalMessage($055)
        %GotoAction(0)
        RTS

      .not_enough_rupees
      %GotoAction($0A)
      RTS
    .player_said_no
    %GotoAction(6)
    RTS
  }

  NotEnoughMoney:
  {
    %PlayAnimation(0, 1, 16)
    %ShowUnconditionalMessage($029)
    %GotoAction(0)
    RTS
  }
}

Sprite_MaskSalesman_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    RTS
.on_screen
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

  RTS


.start_index
  db $00, $04
.nbr_of_tiles
  db 3, 3
.x_offsets
  dw -4, 12, 0, 0
  dw 4, -12, 0, 0
.y_offsets
  dw -8, -8, 0, -11
  dw -8, -8, 0, -10
.chr
  db $82, $84, $A0, $80
  db $82, $84, $A0, $80
.properties
  db $39, $39, $39, $39
  db $79, $79, $79, $39
.sizes
  db $02, $02, $02, $02
  db $02, $02, $02, $02

}

; =========================================================
; Bank $66 MM HMS (+Pack) & Curio Peddler Implementation
; =========================================================
; Bank $66 never mirrors low WRAM or PPU/DMA I/O into $0000-$7FFF.
; Every routine avoids PHK : PLB and uses 24-bit .l addressing
; (or PEA.w $0000 : PLB : PLB around direct-page OAM / engine calls).
; =========================================================
pushpc
org $66C000 ; @manifest-org-bank=$66
; The $66C000 slice boundary is asserted at TradingQuest_BankEnd (Items/trading_quest.asm).

MmHms_Bank66Start:

; ---------------------------------------------------------
; Sync 30-byte BGR555 C1-A palette into SP6 Row 14 C1..C15
; (PALB_SPR6A+2 & PAL_SPR6A+2) + INC $7E0015.
; Preserves X, Y, DBR. Entry/exit: M=8, X=8.
; ---------------------------------------------------------
MmHms_SyncPalette_Near:
{
  PHX : PHY
  REP #$30
  LDY.w #$0000
.loop
  TYX
  LDA.l MmHms_PaletteStart, X
  PHA
  TYA : CLC : ADC.w #$01C2 : TAX
  PLA
  JSL LoadDayNightPaletteEffect
  TYX
  STA.l !MmHms_PalCgramSp6+2, X
  INY : INY
  CPY.w #$001E : BCC .loop
  SEP #$30
  PLY : PLX
  LDA.b #$01 : STA.l MmHms_PalSynced
  LDA.l $7E0015 : INC : STA.l $7E0015
  RTS
}

; ---------------------------------------------------------
; Prep entry for Indoor Real HMS (forces fresh Slot 1 DMA & SP6 sync).
; Preserves X, Y, DBR. Entry/exit: M=8, X=8.
; ---------------------------------------------------------
MmHms_Prep_Long:
{
  SEP #$30
  LDA.l $7E00A0 : STA.l MmHms_LastArea
  LDA.l $7E00A1 : AND.b #$01 : ORA.b #$80 : STA.l MmHms_LastInd
if defined("NMI_ARBITER_DEFINED")
  PHP : REP #$30 : PHX : PHY
  SEP #$20
  LDA.b #$00 : JSL Slot1_InvalidateAll
  REP #$20
  LDA.l MmHms_LastInd : XBA : AND.w #$FF00
  PHA
  LDA.l MmHms_LastArea : AND.w #$00FF
  ORA 1, S : TAX
  PLA
  LDY.w #$0000
  SEP #$20
  LDA.b #!Slot1Owner_MmHms
  JSL Slot1_Acquire
  REP #$30 : PLY : PLX : PLP
else
  LDA.b #$80 : STA.l MmHms_VramState
endif
  JSR MmHms_SyncPalette_Near
  RTL
}

; ---------------------------------------------------------
; Ensure indoor Slot 1 DMA & SP6 palette match current room ($A0/$A1).
; Preserves X, Y, DBR. Entry/exit: M=8, X=8.
; ---------------------------------------------------------
MmHms_EnsureVramAndPal_Near:
{
  LDA.l MmHms_VramState : BEQ .need_arm
if defined("NMI_ARBITER_DEFINED")
  LDA.l Slot1_ActiveOwner : CMP.b #!Slot1Owner_MmHms : BNE .need_arm
endif
  LDA.l $7E00A0 : CMP.l MmHms_LastArea : BNE .need_arm
  LDA.l $7E00A1 : AND.b #$01 : ORA.b #$80
  CMP.l MmHms_LastInd : BNE .need_arm
  LDA.l MmHms_PalSynced : BNE .ok
    JSR MmHms_SyncPalette_Near
.ok
  RTS

.need_arm
  LDA.l $7E00A0 : STA.l MmHms_LastArea
  LDA.l $7E00A1 : AND.b #$01 : ORA.b #$80 : STA.l MmHms_LastInd
if defined("NMI_ARBITER_DEFINED")
  PHP : REP #$30 : PHX : PHY
  LDA.l MmHms_LastInd : XBA : AND.w #$FF00
  PHA
  LDA.l MmHms_LastArea : AND.w #$00FF
  ORA 1, S : TAX
  PLA
  LDY.w #$0000
  SEP #$20
  LDA.b #!Slot1Owner_MmHms
  JSL Slot1_Acquire
  REP #$30 : PLY : PLX : PLP
else
  LDA.b #$80 : STA.l MmHms_VramState
endif
  JSR MmHms_SyncPalette_Near
  RTS
}

; ---------------------------------------------------------
; Draw Outlined MM HMS (F0/F1) + Giant Backpack via 8 x 16x16 OAM slots.
; OAM 0..3 = HMS (in front), OAM 4..7 = Giant Pack (behind), SP6 ($2D).
; Gated on MmHms_VramState == #$01 so zero half-uploaded tiles ever render.
; Entry/exit: M=8, X=8, caller DBR preserved.
; ---------------------------------------------------------
MmHms_Draw_Long:
{
  SEP #$30
  PHB : PEA.w $0000 : PLB : PLB
  JSR MmHms_EnsureVramAndPal_Near
  LDA.l MmHms_VramState : CMP.b #$01 : BNE .not_ready
  JSL Sprite_PrepOamCoord : BCS .not_ready
  JSL Sprite_OAM_AllocateDeferToPlayer

  LDA.w SprFrame, X : AND.b #$01
  BEQ .f0
    LDA.b #$08
.f0
  STA.b $06
  PHX ; save sprite slot X

  LDX.b #$00
  LDY.b #$00
.tile_loop
  PHX ; tile slot 0..7
  TXA : ASL A : TAX
  REP #$20
  LDA.b $00 : CLC : ADC.l MmHms_XOffsets, X : STA.b ($90), Y
  AND.w #$0100 : STA.b $0E
  INY
  LDA.b $02 : CLC : ADC.l MmHms_YOffsets, X : STA.b ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC .y_ok
    LDA.b #$F0 : STA.b ($90), Y
.y_ok
  INY
  LDA.b $01, S
  CLC : ADC.b $06 : TAX
  LDA.l MmHms_TileChr, X : STA.b ($90), Y
  INY
  LDA.b #$2D : STA.b ($90), Y ; Pri 2 | SP6 ($0C) | Page 1 ($01)
  PHY
  TYA : LSR #2 : TAY
  LDA.b #$02 : ORA.b $0F : STA.b ($92), Y
  PLY : INY
  PLX : INX : CPX.b #$08 : BCC .tile_loop

  PLX ; restore sprite slot X
if defined("TAIL_POND_SCENE_ENABLED")
  JSR MmHms_DrawLessonNote
endif
.not_ready
  PLB
  RTL
}

; ---------------------------------------------------------
if defined("TAIL_POND_SCENE_ENABLED")
; One small OBJ in the existing pack upload. Each phrase rises from the
; performer: the Salesman's mouth during the lesson, Link during the answer.
MmHms_DrawLessonNote:
{
  LDA.w SprTimerD,X : BEQ .done
  DEC : EOR.b #$FF : AND.b #$1F : LSR : STA.b $08
  STZ.b $09
  LDA.w SprAction,X : BEQ .teacher
  CMP.b #$0B : BNE .done
  REP #$20
  LDA.b $22 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $20 : SEC : SBC.b $E8 : STA.b $02
  SEP #$20
.teacher
  REP #$20
  LDA.b $00 : CLC : ADC.w #16 : CMP.w #249 : BCS .clip
  STA.b $04
  LDA.b $02 : SEC : SBC.w #12 : SEC : SBC.b $08 : CMP.w #217 : BCS .clip
  STA.b $06
  SEP #$20
  LDA.b #4 : JSL OAM_AllocateFromRegionC
  LDY.b #0
  LDA.b $04 : STA ($90),Y : INY
  LDA.b $06 : STA ($90),Y : INY
  LDA.b #$4C : STA ($90),Y : INY
  LDA.b #$2D : STA ($90),Y
  LDY.b #0 : LDA.b #0 : STA ($92),Y
.done
  RTS
.clip
  SEP #$20 : RTS
}
endif

; ---------------------------------------------------------
; Curio Peddler interaction (OW $10 / outdoors OR SprSubtype != 0).
; Triggers TradingQuest_Start_Long (Step $00 -> $01 Yoshi Doll) via
; existing placeholder message ID constants (zero dialogue prose).
; Preserves X, caller DBR. Entry/exit: M=8, X=8.
; ---------------------------------------------------------
MmHms_PeddlerMain_Long:
{
  SEP #$30
  PHB : PEA.w $0000 : PLB : PLB
  JSL Sprite_PlayerCantPassThrough
  JSL TradingQuest_GetStep_Long
  BNE .already_started
    %ShowSolicitedMessage(!PeddlerMsg_OfferYoshi) : BCC .done
      JSL TradingQuest_Start_Long
      BRA .done
.already_started
  CMP.b #!TradeStep_YoshiDoll : BNE .post_trade
    %ShowSolicitedMessage(!PeddlerMsg_HoldingYoshi)
    BRA .done
.post_trade
  %ShowSolicitedMessage(!PeddlerMsg_PostTrade)
.done
  PLB
  RTL
}

; ---------------------------------------------------------
; 8-Frame Staged Slot 1 NMI VRAM Streamer (<= 256 B/frame).
; Tail-called from WaywardNpc_NmiUpload (Bank $34).
; Uploads 2,048 B linear mm_hms.4bpp -> VRAM $5400-$57FF across $80..$87 -> $01.
; Preserves A, X, Y, P, DBR; restores $4304=$7E, $4302=$0ADC cleanly.
; ---------------------------------------------------------
MmHms_NmiUpload:
if defined("NMI_ARBITER_DEFINED")
  JML NmiArbiter_RunSlot1

; Arbiter-invoked 1-stage (256 B) VRAM uploader.
; Entry: M=8, X=16, DBR=$00. Returns updated MmHms_VramState in A (M=8, X=16, DBR=$00).
MmHms_ArbiterStage:
endif
{
if defined("NMI_ARBITER_DEFINED")
  LDA.l $7E0010 : CMP.b #$07 : BNE .arbiter_abort
  LDA.l $7E001B : BNE .arbiter_room_ok
.arbiter_abort
  LDA.b #$00 : STA.l MmHms_VramState
  RTL
.arbiter_room_ok
  REP #$30
  PHX : PHY
  SEP #$20
else
  PHP : SEP #$20 : PHA
  LDA.l MmHms_VramState : BPL .fast_exit
  LDA.l $7E0010 : CMP.b #$07 : BNE .fast_exit
  LDA.l $7E001B : BNE .mod_ok
.fast_exit
  PLA : PLP
if defined("KOROK_NMI_DEFINED")
  JML Korok_NmiUpload
else
  RTL
endif

.mod_ok
if defined("HYLIAN_GUARD_WRAM_DEFINED")
  LDA.b #$00 : STA.l HylianGuard_VramState
endif
if defined("WAYWARD_WRAM_DEFINED")
  LDA.b #$00 : STA.l WaywardNpc_VramState
endif
if defined("GORON_CAST_WRAM_DEFINED")
  LDA.b #$00 : STA.l GoronCast_VramState
endif
if defined("MM_DEKU_WRAM_DEFINED")
  LDA.b #$00 : STA.l MmDeku_VramState
endif
if defined("SEA_ZORA_CAST_WRAM_DEFINED")
  LDA.b #$00 : STA.l SeaZoraCast_VramState
endif
  REP #$30
  PHA : PHX : PHY
  SEP #$20
endif

  LDA.b #$80 : STA.l $002115
  LDA.b #MmHms_GfxStart>>16 : STA.l $004304

  LDA.l MmHms_VramState : AND.b #$07
  PHA ; save stage 0..7
  REP #$20
  AND.w #$0007
  PHA
  ASL A : TAX
  PLA : XBA : CLC : ADC.w #MmHms_GfxStart&$FFFF : TAY
  LDA.l .stage_vram, X : STA.l $002116
  LDA.w #$1801 : STA.l $004300
  TYA : STA.l $004302
  LDA.w #$0100 : STA.l $004305
  SEP #$20
  LDA.b #$01 : STA.l $00420B

  PLA
  CMP.b #$07 : BEQ .mark_live
    ORA.b #$80 : INC A : STA.l MmHms_VramState
    BRA .restore
.mark_live
  LDA.b #$01 : STA.l MmHms_VramState

.restore
if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
endif
  LDA.b #$7E : STA.l $004304
  REP #$20
  LDA.l $7E0ADC : STA.l $004302
if defined("NMI_ARBITER_DEFINED")
  REP #$30
  PLY : PLX
  SEP #$20
  LDA.l MmHms_VramState
  RTL
else
  REP #$30
  PLY : PLX : PLA
  SEP #$20
  PLA : PLP
  RTL
endif

.stage_vram
  dw $5400, $5480, $5500, $5580, $5600, $5680, $5700, $5780
}

MmHms_XOffsets:
  dw -3, 13, -3, 13, 5, 21, 5, 21
MmHms_YOffsets:
  dw -16, -16, 0, 0, -16, -16, 0, 0
MmHms_TileChr:
  ; Frame 0 (HMS $40/$42/$60/$62, Pack $48/$4A/$68/$6A)
  db $40, $42, $60, $62, $48, $4A, $68, $6A
  ; Frame 1 (HMS $44/$46/$64/$66, Pack $48/$4A/$68/$6A)
  db $44, $46, $64, $66, $48, $4A, $68, $6A

MmHms_GfxStart:
  incbin "Data/graphics/npcs/mm_hms.4bpp"
MmHms_GfxEnd:
assert MmHms_GfxEnd-MmHms_GfxStart == $0800, "mm_hms.4bpp must be 2048 bytes"
assert (MmHms_GfxStart>>16) == ((MmHms_GfxEnd-1)>>16), "MmHms DMA source crossed bank"

MmHms_PaletteStart:
  incbin "Data/graphics/npcs/mm_hms_palette.bin"
MmHms_PaletteEnd:
assert MmHms_PaletteEnd-MmHms_PaletteStart == $001E, "mm_hms_palette.bin must be 30 bytes (C1..C15)"

MmHms_Bank66End:
print "Bank66 MmHms End: ", pc, " (", dec($66CB80-pc()), " bytes free before $66CB80)"
assert pc() <= $66CB80, "Sprites/NPCs/mask_salesman.asm Bank $66 slice exceeded $66C000-$66CB7F"
pullpc
