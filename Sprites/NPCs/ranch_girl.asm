; =========================================================
; Ranch Girl (Chicken Lady / Ocarina Quest)
;
; NARRATIVE ROLE: Toto Ranch girl, cursed into a Cucco by Twinrova.
;   Magic Powder reveals her briefly; she gives the Ocarina and names the
;   Mask Salesman (beat 10). The curse lifts when Twinrova falls (D5).
;   Canon: decisions.org ("Beat sheet crux 7").
;
; TERMINOLOGY: "Ranch Girl" = RanchGirl / ChickenLady
;   - Appears when Magic Powder hits the cursed Cucco
;   - Gives Ocarina (item 0x14)
;   - $7EF34C = 1 after receiving Ocarina (no songs yet)
;
; TECHNICAL NOTE: This sprite hooks into the existing ChickenLady
;   sprite at ROM address $1AFECF, extending vanilla ALTTP behavior.
;
; BEHAVIOR:
;   1. SprTimerA = 1 triggers message display
;   2. First visit: Show message 0x1BE, set SprMiscD = 1
;   3. SprMiscD = 1: Give Ocarina
;   4. Subsequent visits: Show message 0x10E
;
; MESSAGES:
;   0x1BE - First meeting (powder reveal, gives Ocarina, names the Mask
;           Salesman); replaces vanilla 0x17D, whose longer text does not
;           fit vanilla text region 2
;   0x10E - Already has Ocarina (curse reminder)
;   0x248 - Deku-cursed Link with the Ocarina (see the Mask Salesman;
;           page 2: come back once human again)
;   0x249 - Human Link returns after the curse: teaches Epona's Song
;   0x187/0x188/0x189/0x18B, 0x033 - Toto Ranch milk sale on later visits
;           (BottleMan's texts, replaces 0x10E)
;
; D5 CURSE LIFT (shipped; ENABLE_RANCH_MILK retired):
;   Live $7EF37A & !Crystal_D5_GlaciaEstate gates milk sales and the
;   auto SideQuest2_RanchGirl latch. The Ocarina is song-less; Epona's Song
;   is the post-curse return beat. No comment-only Twinrova check remains.
;
; FLAGS WRITTEN:
;   SideQuestProg2 |= 0x01 - Ranch Girl revealed (Ocarina given)
;   $7EF34C = 1 - Ocarina obtained (Lv1)
;   SideQuestProg2 |= !SideQuest2_EponaSong - Epona's Song, taught on a later
;     talk once human Link has lifted the Tail Pond curse (DekuMaskQuestDone)
;   MapIcon = !MapIcon_TailPond - Tail Pond objective (beat 10; moved here
;     from the Village Elder, dialogue audit D3)
;
; FLAGS READ:
;   $7EF34C - Check if already has Ocarina
;
; ITEMS GIVEN:
;   0x14 - Ocarina
;
; RELATED:
;   - mask_salesman.asm (requires Ocarina to proceed)
;   - vanilla ChickenLady ($1AFECF), Magic Powder trigger
;
; ROM HOOKS:
;   $1AFECF - ChickenLady main hook
;   $1AFEFF - End of hook space
; =========================================================

Sprite_ShowMessageMinimal = $05FA8E
; SpriteDraw_RaceGameLady already defined in windmill_guy.asm
Sprite_CheckIfActive_Bank1A = $1AF954

if not(defined("Crystal_D5_GlaciaEstate"))
  !Crystal_D5_GlaciaEstate = $04
endif
if not(defined("SideQuest2_RanchGirl"))
  !SideQuest2_RanchGirl = $01
endif

RanchGirl_Message:
{
if defined("WAYWARD_QUEST_HOOKS")
  JSL WaywardQuest_OnTalkMalon
endif
  LDA $7EF34C : CMP.b #$01 : BCS .has_ocarina
    ; Set journal flag: Ranch Girl revealed (curse permanently lifts at D5)
    LDA.l SideQuestProg2 : ORA.b #!SideQuest2_RanchGirl : STA.l SideQuestProg2
if defined("CUTSCENE_DIRECTOR_DEFINED")
    JSL RanchGirl_OcarinaFx|$800000
endif
    %ShowUnconditionalMessage($01BE)
    LDA #$01 : STA.w SprMiscD, X
    RTL
  .has_ocarina
  ; Epona's Song is the return beat (scawful 2026-11-30, option A): human
  ; Link learns it once the Song of Healing has lifted the Tail Pond curse.
if defined("TAIL_POND_WITCHES_DEFINED")
  LDA.l DekuVillageQuestFlags : BIT.b #!DekuVillage_Cursed : BEQ .not_cursed
    %ShowUnconditionalMessage($0248) ; Deku Link: see the Mask Salesman
    RTL
  .not_cursed
endif
  LDA.l SideQuestProg2 : AND.b #!SideQuest2_EponaSong : BNE .knows_epona
if defined("TAIL_POND_WITCHES_DEFINED")
  LDA.l DekuMaskQuestDone : BEQ .knows_epona
endif
if defined("OCARINA_SONGS_ENGINE_INCLUDED")
    LDA.b #$06 : JSL Ocarina_GrantSong_Long
else
    LDA.l SideQuestProg2 : ORA.b #!SideQuest2_EponaSong : STA.l SideQuestProg2
endif
    LDA.b #$1B : STA.w $012D ; SFX1.$1B Epona's Song learned (SFX1 has no pan bits)
if defined("CUTSCENE_DIRECTOR_DEFINED")
    JSL RanchGirl_EponaFx|$800000
endif
    %ShowUnconditionalMessage($0249) ; human return: Epona's Song
    RTL
  .knows_epona
  ; D5 (Twinrova) permanently lifts the curse and opens Toto Ranch milk sales.
  ; Pre-D5 visits show the existing curse reminder ($010E).
  LDA.l $7EF37A : AND.b #!Crystal_D5_GlaciaEstate : BNE .curse_lifted ; Crystals
    %ShowUnconditionalMessage($010E)
    RTL
  .curse_lifted
  LDA.l SideQuestProg2 : ORA.b #!SideQuest2_RanchGirl : STA.l SideQuestProg2
  ; Post-D5 visits: Toto Ranch milk for 30 Rupees (BottleMan offer $187,
  ; Buy/Reject). RanchGirl_TeachSong finishes the sale once the box closes.
  %ShowUnconditionalMessage($0187)
  LDA.b #$02 : STA.w SprMiscD, X
  RTL
}

RanchGirl_TeachSong:
{
  ; Automatic D5 curse lift when Twinrova falls (zero return-quest gating).
  LDA.l $7EF37A : AND.b #!Crystal_D5_GlaciaEstate : BEQ .skip_auto_lift ; Crystals
    LDA.l SideQuestProg2 : BIT.b #!SideQuest2_RanchGirl : BNE .skip_auto_lift
      ORA.b #!SideQuest2_RanchGirl : STA.l SideQuestProg2
  .skip_auto_lift
  LDA.w SprMiscD, X : CMP.b #$02 : BNE .no_sale
  LDA $10 : CMP.b #$0E : BEQ .running_dialog   ; offer still on screen
    STZ.w SprMiscD, X
    JSL RanchGirl_SellMilk_Long     ; Sprites/NPCs/ranch_milk.asm (bank $32)
    BRA .running_dialog
  .no_sale
  LDA.w SprMiscD, X : CMP.b #$01 : BNE .not_started
  LDA $10 : CMP.b #$0E : BEQ .running_dialog
  LDA $7EF34C : CMP.b #$01 : BCS .has_song

  ; Give Link the Ocarina
  LDY #$14
  ; Clear the item receipt ID
  STZ $02E9
  PHX
  JSL Link_ReceiveItem
  PLX

  LDA #$01 : STA $7EF34C ; Ocarina only (no songs yet)
  ; Song-less Ocarina: Epona's Song waits for the human return visit
  ; (RanchGirl_Message .has_ocarina).
  ; Beat 10: the Tail Pond objective starts at the Ocarina receipt.
  LDA.b #!MapIcon_TailPond : STA.l MapIcon
  STZ $030F              ; Clear active song selection
  STZ.w SprMiscD, X      ; Clear pending Ocarina handoff latch

  .not_started
  .running_dialog
  .has_song
  LDA.b $1A : LSR #4 : AND.b #$01 : STA.w $0DC0,X
if defined("WAYWARD_NPC_DRAW_MALON")
  JSL WaywardNpc_PowderMalonPostReveal_Long
endif

  RTL
}

pushpc

org $1AFECF ; @hook module=Sprites
ChickenLady:
{
  JSR .main
  RTL

  .main
  LDA.b #$01 : STA.w SprMiscC, X

if defined("WAYWARD_NPC_DRAW_MALON")
  JSL WaywardNpc_EnsureAndDrawMalon
else
  JSL SpriteDraw_RaceGameLady
endif
  JSR Sprite_CheckIfActive_Bank1A

  LDA.w SprTimerA, X : CMP.b #$01 : BNE .no_message
    JSL RanchGirl_Message
  .no_message
  JSL RanchGirl_TeachSong
  .return
  RTS
}

assert pc() <= $1AFEFF
pullpc
