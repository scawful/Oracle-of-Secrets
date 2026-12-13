; =========================================================
;  Item Selection Code

; Decides which function to jump to.
Menu_ItemIndex:
  db $00
  ;  Bow,     Boomerang, Hookshot, Bombs,      Powder,     Bottle 1
  db $03,     $02,       $0E,      $01,        $0A,        $0B
  ;  Hammer,  Lamp,      Fire Rod, Ice Rod,    Mirror,     Bottle 2
  db $04,     $09,       $05,      $06,        $14,        $0B
  ;  Ocarina, Book,      Somaria,  Fishing,      Feather,    Bottle3
  db $08,     $0C,       $12,      $0D,        $07,        $0B
  ;  Deku,    Zora,      Wolf,     Bunny Hood, Stone Mask, Bottle4
  db $11,     $0F,       $08,      $10,        $13,        $0B
  ;  $19: Portal Rod cell, same routine as the Fishing
  ;  Rod ($0D, LinkItem_FishingRodAndPortalRod picks the rod by $0202)
  db $0D

; =========================================================
  db $0E ; $1A Goldstar uses the existing hookshot/chain handler
  db $0D ; $1B Byrna shares the rod action, with separate ownership
  db $01 ; $1C Bombchu: native bomb action
  db $0E ; $1D Switch Hook: native chain action
  db $00 ; $1E Garo: Equipment binding only
  db $0D ; $1F Clockwork Beetle (col 21 row 1, Bank $69 dispatch via $0D)
  db $0E ; $20 Switch Hook      (col 21 row 2, native chain action via Items/switch_hook.asm)
  db $0D ; $21 Lens of Truth    (col 21 row 3, Bank $69 dispatch via $0D)
  db $0D ; $22 Tempest Harp     (col 21 row 4, Bank $69 dispatch via $0D)
Menu_ItemIndex_End:

; Decides which graphics is drawn
Menu_AddressIndex:
  db $7EF340 ; Bow
  db $7EF341 ; Boomerang
  db $7EF342 ; Hookshot / Goldstar
  db $7EF343 ; Bombs
  db $7EF344 ; Powder
  db $7EF35C ; Bottle 1

  db $7EF34B ; Hammer
  db $7EF34A ; Lamp
  db $7EF345 ; Fire Rod
  db $7EF346 ; Ice Rod
  db $7EF353 ; Magic Mirror
  db $7EF35D ; Bottle 2

  db $7EF34C ; Ocarina ; shovel 7EF34F
  db $7EF34E ; Book of Secrets
  db $7EF350 ; Cane of Somaria
  db $7EF351 ; Fishing Rod / Portal Rod
  db $7EF34D ; Roc's Feather
  db $7EF35E ; Bottle 3

  db $7EF349 ; Deku Mask
  db $7EF347 ; Zora Mask
  db $7EF358 ; Wolf Mask
  db $7EF348 ; Bunny Hood
  db $7EF352 ; Stone Mask
  db $7EF35F ; Bottle #4
  db PortalRodOwned&$FF ; $19 Portal Rod ($7EF3A6)
  db GoldstarOwned&$FF ; $1A
  db ByrnaOwned&$FF    ; $1B
  db BombchuOwned&$FF  ; $1C
  db SwitchHookOwned&$FF ; $1D
  db GaroMaskOwned&$FF ; $1E
  db ClockworkBeetleOwned&$FF ; $1F ($7EF45A)
  db ThunderRodOwned&$FF      ; $20 ($7EF45B)
  db LensOfTruthOwned&$FF     ; $21 ($7EF45C)
  db FaroresWindOwned&$FF     ; $22 ($7EF45D)

; =========================================================

; 6x4 + Bottles cursor offsets indexed by logical item ID ($01..$22, unchanged for save compat).
; Absolute icon rows [11,14,17,20] -> cursor rows [6,9,12,15].
; Absolute icon cols [6,9,12,15,18,21,24] -> cursor cols [1,4,7,10,13,16,19].
; @table name=Menu_ItemCursorPositions stride=2 count=34 fields=tilemap_offset:u16 note="Item menu cursor tilemap byte offsets indexed by logical item ID $01-$22"
Menu_ItemCursorPositions:
  ; Logical IDs $01..$06
  dw menu_offset(6,1)   ; $01 Bow         (row 11, col 6)
  dw menu_offset(6,4)   ; $02 Boomerang   (row 11, col 9)
  dw menu_offset(6,7)   ; $03 Hookshot    (row 11, col 12)
  dw menu_offset(6,10)  ; $04 Bombs       (row 11, col 15)
  dw menu_offset(9,4)   ; $05 Powder      (row 14, col 9)
  dw menu_offset(6,19)  ; $06 Bottle 1    (row 11, col 24)

  ; Logical IDs $07..$0C
  dw menu_offset(9,1)   ; $07 Hammer      (row 14, col 6)
  dw menu_offset(12,1)  ; $08 Lamp        (row 17, col 6)
  dw menu_offset(9,7)   ; $09 Fire Rod    (row 14, col 12)
  dw menu_offset(9,10)  ; $0A Ice Rod     (row 14, col 15)
  dw menu_offset(15,10) ; $0B Mirror      (row 20, col 15)
  dw menu_offset(9,19)  ; $0C Bottle 2    (row 14, col 24)

  ; Logical IDs $0D..$12
  dw menu_offset(15,1)  ; $0D Ocarina     (row 20, col 6)
  dw menu_offset(12,4)  ; $0E Book        (row 17, col 9)
  dw menu_offset(12,7)  ; $0F Somaria     (row 17, col 12)
  dw menu_offset(15,7)  ; $10 Fishing Rod (row 20, col 12)
  dw menu_offset(15,4)  ; $11 Feather     (row 20, col 9)
  dw menu_offset(12,19) ; $12 Bottle 3    (row 17, col 24)

  ; Logical IDs $13..$18 (Masks $13..$17 live on Equipment; indices retained
  ; off-grid at row 18 so inactive slots do not share row 15 screen coords)
  dw menu_offset(18,1)  ; $13 Deku Mask (Equipment)
  dw menu_offset(18,4)  ; $14 Zora Mask (Equipment)
  dw menu_offset(18,7)  ; $15 Wolf Mask (Equipment)
  dw menu_offset(18,10) ; $16 Bunny Hood (Equipment)
  dw menu_offset(18,13) ; $17 Stone Mask (Equipment)
  dw menu_offset(15,19) ; $18 Bottle 4    (row 20, col 24)

  ; Logical ID $19 Portal Rod: Row 4 Col 6 (swapped with Tempest Harp)
  dw (15*64)+(16*2)     ; $19 Portal Rod  (row 20, col 21)
  dw (9*64)+(13*2)      ; $1A Goldstar    (row 14, col 18)
  dw (12*64)+(10*2)     ; $1B Byrna       (row 17, col 15)
  dw (6*64)+(13*2)      ; $1C Bombchu     (row 11, col 18)
  dw (12*64)+(13*2)     ; $1D Gust Jar    (row 17, col 18)
  dw (15*64)+(19*2)     ; $1E Garo Mask   (Equipment)
  dw (6*64)+(16*2)      ; $1F Clockwork Beetle (row 11, col 21)
  dw (9*64)+(16*2)      ; $20 Switch Hook      (row 14, col 21)
  dw (12*64)+(16*2)     ; $21 Lens of Truth    (row 17, col 21)
  dw (15*64)+(13*2)     ; $22 Tempest Harp     (row 20, col 18)
Menu_ItemCursorPositions_End:

; =========================================================

Menu_FindNextItem:
{
  LDA.b #$01
  JMP Menu_CustomGridMove
}

; =========================================================

Menu_FindPrevItem:
{
  LDA.b #$FF
  JMP Menu_CustomGridMove
}

; =========================================================

Menu_FindNextDownItem:
{
  LDA.b #$07
  JMP Menu_CustomGridMove
}

; =========================================================

Menu_FindNextUpItem:
{
  LDA.b #$F9
  JMP Menu_CustomGridMove
}


; =========================================================

Menu_DeleteCursor:
{
  REP   #$30
  LDX.w Menu_ItemCursorPositions-2, Y

Menu_DeleteCursor_AltEntry:
  LDA.w #$3417
  STA.w $1108, X : STA.w $110A, X : STA.w $110C, X : STA.w $110E, X
  STA.w $1148, X : STA.w $114E, X
  STA.w $1188, X : STA.w $118E, X
  STA.w $11C8, X : STA.w $11CA, X : STA.w $11CC, X : STA.w $11CE, X
  SEP   #$30
  STZ   $0207
  RTS
}

; =========================================================

Menu_InitItemScreen:
{
  JSR Menu_SplitValidateSelection
  LDA.w $0202 : STA.l MenuFlow_ItemsCursor
  STZ.w $0207
  LDA.b #$04 : STA.w $0200
  RTS
  SEP   #$30
  LDY.w $0202 : BNE .all_good
    ; Loop through the SRM of each item to see if we have
    ; one of them so we can start with that one selected.
    .lookForAlternateItem
    LDY.b #$00

    .loop
      INY : CPY.b #$19 : BCS .bad  ; Only 24 items (1-24), stop at 25
        TYA : TAX : DEX            ; X = Y - 1 (for table index)
        LDA.l Menu_AddressLong, X : TAX
        LDA.l $7EF300, X
    BEQ .loop

    STY.w $0202
    BRA .all_good

    .bad
    ; If we made it here that means there are no items
    ; available but one was still selected. This should
    ; never happen under normal vanilla circumstances.
    STZ.w $0202
    LDA.b #$00 : STA.l MenuFlow_ItemsCursor

    STZ   $0207
    LDA.b #$04
    STA.w $0200
    RTS

  .all_good
  ; Double check we still have the item that was selected.
  ; This is to prevent a bug where we can get stuck in an
  ; infinite loop later on.
  TYA : TAX : DEX                  ; X = Y - 1 (for table index)
  LDA.l Menu_AddressLong, X : TAX
  LDA.l $7EF300, X
  CMP.b #$01 : BCC .lookForAlternateItem
    LDA.w $0202 : STA.l MenuFlow_ItemsCursor
    STZ   $0207
    LDA.b #$04
    STA.w $0200
    RTS
}

; =========================================================

Menu_AddressLong:
  db $40 ; Bow
  db $41 ; Boomerang
  db $42 ; Hookshot
  db $43 ; Bombs
  db $44 ; Powder
  db $5C ; Bottle 1

  db $4B ; Hammer
  db $4A ; Lamp
  db $45 ; Fire Rod
  db $46 ; Ice Rod
  db $53 ; Magic Mirror
  db $5D ; Bottle 2

  db $4C ; Ocarina (formerly shovel 4F)
  db $4E ; Book
  db $50 ; Cane of Somaria
  db $51 ; Fishing Rod
  db $4D ; Roc's Feather
  db $5E ; Bottle 3

  db $49 ; Deku Mask
  db $47 ; Zora Mask
  db $58 ; Wolf Mask
  db $48 ; Bunny Hood
  db $52 ; Stone Mask
  db $5F ; Bottle 4
  db PortalRodOwned&$FF ; $19 Portal Rod ($7EF3A6)
  db GoldstarOwned&$FF ; $1A
  db ByrnaOwned&$FF    ; $1B
  db BombchuOwned&$FF  ; $1C
  db SwitchHookOwned&$FF ; $1D
  db GaroMaskOwned&$FF ; $1E
  db ClockworkBeetleOwned&$FF ; $1F ($7EF45A)
  db ThunderRodOwned&$FF      ; $20 ($7EF45B)
  db LensOfTruthOwned&$FF     ; $21 ($7EF45C)
  db FaroresWindOwned&$FF     ; $22 ($7EF45D)

GotoNextItem_Local:
{
  ; Load our currently equipped item, and move to the next one
  ; If we reach our limit (21), set it back to the bow and arrow slot.
  LDA $0202 : INC A : CMP.b #$18 : BCC .dont_reset
    LDA.b #$01
  .dont_reset
  ; Otherwise try to equip the item in the next slot
  STA $0202
  RTS
}

DoWeHaveThisItem_Override:
{
if defined("COL21_ITEMS_DEFINED")
  LDA.w $0202
  JSL Col21_AnyItemOwned_Long|$800000
  RTL
else
  LDY.w $0202 : LDX.w Menu_AddressLong-1, Y
  LDA.l $7EF300, X : CMP.b #$00 : BNE .have_this_item
    CLC
    RTL
  .have_this_item
  SEC
  RTL
endif
}

TryEquipNextItem_Override:
{
  .keep_looking
    JSR GotoNextItem_Local
  JSL DoWeHaveThisItem_Override : BCC .keep_looking
  RTS
}

SearchForEquippedItem_Override:
{
  PHB : PHK : PLB
  SEP   #$30
if defined("HORSE_MINIGAME_DEFINED")
  LDA.b $10 : CMP.b #$05 : BNE +
    JSL HorseGame_ResetSession
  +
endif
if defined("COL21_ITEMS_DEFINED")
  LDA.b $10 : CMP.b #$05 : BNE +
    JSL Col21Items_OnFileLoad|$800000
  +
endif
  JSR OneRing_MigrateSlots ; file load (Module05) and RefreshIcon
  ; $030F is volatile WRAM and survives a warm file switch (Save and Quit ->
  ; another file). Clear it so the loaded file's SavedOcarinaSong decides;
  ; otherwise the previous file's song would be written into this file.
  ; Harmless on RefreshIcon: the saved byte is kept in sync with $030F.
  STZ.w CurrentSong
  JSL UpdateFluteSong_Long ; restore/validate the saved song on file load

  JSL GoldstarInventory_Migrate
  ; This entry refreshes the gameplay Y item, while Menu_InitItemScreen
  ; searches for a browse cursor (which may freely land on the X item).
  LDA.l ItemBindingSavedVersion : CMP.b #$01 : BNE .select
  LDA.l ItemBindingSavedX : BEQ .select
  LDA.w $0202 : BEQ .ready             ; an intentional empty Y survives a refresh
  CMP.l ItemBindingSavedX : BNE .select
  LDA.l ItemBindingSavedY : CMP.l ItemBindingSavedX : BNE .restore
  LDA.b #$00
  .restore
  STA.w $0202 : BEQ .ready
  .select
  JSR Menu_SplitValidateSelection
  LDA.l ItemBindingSavedVersion : CMP.b #$01 : BNE .ready
  LDA.w $0202 : CMP.l ItemBindingSavedX : BNE .ready
  STZ.w $0202                          ; search found only the X item
  .ready
  REP #$30 : PLB : RTL
}

; One ring (decisions.org 2026-09-28): saves from before the rule can hold
; rings in RingSlot2/3. Keep one worn ring: an empty slot 1 takes slot 2's
; ring, else slot 3's; then clear slots 2-3. Nothing else writes slots 2-3
; with the flag on, so after the first run (file load) this changes nothing.
; 8-bit A. Keeps X, Y.
OneRing_MigrateSlots:
{
  LDA.l RingSlot1 : BNE .clear
    LDA.l RingSlot2 : BNE .move
    LDA.l RingSlot3 : BEQ .clear
    .move
    STA.l RingSlot1
  .clear
  LDA.b #$00 : STA.l RingSlot2 : STA.l RingSlot3
  RTS
}

pushpc

org $0DDEB0 ; @hook module=Menu
ItemMenu_CheckForOwnership:
{
  JSL DoWeHaveThisItem_Override
  RTS
}

org $0DE399 ; @hook module=Menu
SearchForEquippedItem:
{
  JSL SearchForEquippedItem_Override
  RTS
}
assert pc() <= $0DE3C7

pullpc


; Validate logical IDs, not physical cells. Used after old-save migration,
; file load and menu initialization, including Goldstar-only inventories.
Menu_SplitValidateSelection:
{
  SEP #$30
  LDA.w $0202 : JSR .owned : BCS .done
  LDY.b #$01
  .scan
  TYA : JSR .owned : BCS .found
  INY : CPY.b #Menu_ItemIndex_End-Menu_ItemIndex : BCC .scan
  LDY.b #$00
  .found
  STY.w $0202
  .done
  RTS
  .owned
if defined("COL21_ITEMS_DEFINED")
  JSL Col21_GridItemOwned_Long|$800000
  RTS
else
  CMP.b #$01 : BCC .no
  CMP.b #$1E : BCS .no
  CMP.b #$13 : BCC .check
  CMP.b #$18 : BCC .no
  .check
  CMP.b #$1B : BCC .ordinary
    TAX : DEX
    LDA.l Menu_AddressLong,X : TAX
    LDA.l $7EF300,X : CMP.b #$01 : BNE .no
    SEC : RTS
  .ordinary
  TAX : DEX
  LDA.l Menu_AddressLong, X : TAX
  LDA.l $7EF300, X : BEQ .no
  SEC : RTS
  .no
  CLC : RTS
endif
}

; 6x4 + Bottles grid (28 cells, logical item IDs unchanged for battery-save compatibility):
;   Row 1: Bow($01) Boomerang($02) Hookshot($03) Bombs($04) Bombchu($1C)  Beetle($1F) | Bottle1($06)
;   Row 2: Hammer($07) Powder($05) FireRod($09)  IceRod($0A) Goldstar($1A) Thunder($20)| Bottle2($0C)
;   Row 3: Lamp($08) Book($0E)     Somaria($0F)  Byrna($1B) GustJar($1D)  Lens($21)   | Bottle3($12)
;   Row 4: Ocarina($0D) Feather($11) Fishing($10) Mirror($0B) TempestHarp($22) Portal($19) | Bottle4($18)
Menu_CustomGridItems:
  db $01,$02,$03,$04,$1C,$1F,$06
  db $07,$05,$09,$0A,$1A,$20,$0C
  db $08,$0E,$0F,$1B,$1D,$21,$12
  db $0D,$11,$10,$0B,$22,$19,$18

; X = zero-based physical cell; C set and A = its owned logical ID.
; Keeps X/Y, uses $01. Invalid Byrna/Col21 values are not ownership.
Menu_CustomGridOwned:
{
if defined("COL21_ITEMS_DEFINED")
  LDA.w Menu_CustomGridItems,X
  JSL Col21_GridItemOwned_Long|$800000
  RTS
else
  PHX
  LDA.w Menu_CustomGridItems,X : BEQ .no
  STA.b $01
  CMP.b #$1B : BCC .ordinary
    TAX : DEX
    LDA.w Menu_AddressLong,X : TAX
    LDA.l $7EF300,X : CMP.b #$01 : BNE .no
    BRA .yes
  .ordinary
  TAX : DEX
  LDA.w Menu_AddressLong,X : TAX
  LDA.l $7EF300,X : BEQ .no
  .yes
  LDA.b $01
  PLX : SEC : RTS
  .no
  PLX : CLC : RTS
endif
}

; A = $01 right or $FF left. C clear: an owned cell remains before the edge;
; C set: the existing page turn began. Never changes the logical Y item.
; Uses $00-$01, destroys A/X, keeps Y for Menu_DeleteCursor, M/X=8, DBR=$2D.
Menu_CustomGridTryPageTurn:
{
  SEP #$30
  STA.b $00
  LDX.b #$00
.locate
  LDA.w Menu_CustomGridItems,X : CMP.w $0202 : BEQ .scan
  INX : CPX.b #$1C : BCC .locate
  BRA .turn                           ; no cursor/empty grid still has page access
.scan
  LDA.b $00 : CMP.b #$01 : BNE .left
  LDA.w .columns,X : CMP.b #$06 : BEQ .turn
  INX : BRA .owned
.left
  LDA.w .columns,X : BEQ .turn
  DEX
.owned
  JSR Menu_CustomGridOwned : BCC .scan
  CLC : RTS
.turn
  LDA.b $00
  JMP Menu_Page3_Turn
.columns
  db 0,1,2,3,4,5,6, 0,1,2,3,4,5,6, 0,1,2,3,4,5,6, 0,1,2,3,4,5,6
}

; A = +1/-1/+7/-7. Vertical empty-cell fallback scans +1 for DOWN and -1 for UP.
; Search is bounded to 28 cells; an empty inventory leaves selection intact.
; Uses $00-$01, destroys X/Y; entry and exit M/X=8 like the old helpers.
Menu_CustomGridMove:
{
  SEP #$30
  STA.b $00
  LDX.b #$00
  .locate
  LDA.w Menu_CustomGridItems,X : CMP.w $0202 : BEQ .located
  INX : CPX.b #$1C : BCC .locate
  LDX.b #$1B
  LDA.b #$01 : STA.b $00
  .located
  LDY.b #$1C
  .scan
  TXA : CLC : ADC.b $00 : BMI .wrap_low
  CMP.b #$1C : BCC .candidate
  SBC.b #$1C
  BRA .candidate
  .wrap_low
  CLC : ADC.b #$1C
  .candidate
  TAX
  JSR Menu_CustomGridOwned : BCS .found
  LDA.b $00 : CMP.b #$07 : BEQ .fallback_fwd
  CMP.b #$F9 : BNE .again
  LDA.b #$FF : STA.b $00
  BRA .again
  .fallback_fwd
  LDA.b #$01 : STA.b $00
  .again
  DEY : BNE .scan
  RTS
  .found
  STA.w $0202
  RTS
}
