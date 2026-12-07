; =========================================================
;  Menu - Headsup Display

org $0DFB91 ; UpdateHUDBuffer ; @hook module=Menu
  JSL HUD_Update
  RTS

newIgnoreItemBox: ; UpdateHUDBuffer_skip_item
  JSL HUD_Update_ignore_item
  RTS

org $0DDD21 ; RefillLogic_heart_refill_done ; @hook module=Menu
  JSR newIgnoreItemBox

org $0DFC09 ; UpdateHUDBuffer_skip_hearts ; @hook module=Menu
  JSL HUD_Update_ignore_health
  RTS

; Preserve vanilla RefreshIcon_long's JSR UpdateHUD : JSR RebuildHUD ($0DDB85..8A).
; UpdateHUDBuffer ($0DFB91) already dispatches to JSL HUD_Update cleanly on
; both paths; a 4-byte JSL here previously left $70 $FA (BVS loop) at $0DDB89
; and skipped both UpdateEquippedItem ($0303) and RebuildHUD ($0DFA70).
org $0DDB85 ; RefreshIcon_long ; @hook module=Menu
  JSR $DFA9 ; UpdateHUD (runs UpdateHUDBuffer -> JSL HUD_Update + updates $0303)
  JSR $FA70 ; RebuildHUD (copies HUD template, UpdateHUDBuffer, INC $16)
assert pc() == $0DDB8B

org $0DFDAB ; UpdateHUDBuffer_UpdateHearts ; @hook module=Menu
  JSL HUD_UpdateHearts_long
  RTS

; Partial hearts draw position
org $0DF14F ; AnimateHeartRefill
  SEP   #$30
  LDA.b #$44 : STA $00
  LDA.b #$C7 : STA $01
  LDA.b #$7E : STA $02

; ==========================================================
; HUD cell addresses. The 2-item HUD layout (HUD_LAYOUT_02/03) widens the
; item box to cols 23-29 (X icon cols 24-25, gap col 26, Y icon cols 27-28,
; counts in the box's bottom border on row 3), moves the magic box three tiles
; left (cols 18-22) and moves rupees and keys to the screen's bottom corners
; through HudCornerBuffer.

if not(defined("HudHalfMagic"))
  !HudHalfMagic   = $7EC72A             ; row 0, cols 21-22 (magic box top)
  !HudMagicFill   = $7EC766             ; row 1, cols 19-22
  !HudYCount      = $7EC7F6             ; row 3, cols 27-28 (under the Y icon)
  !HudYCountRest0 = $A014               ; box bottom strip
  !HudYCountRest1 = $207E               ; box bottom piece
  !HudRupeeDigits = HudCornerBuffer+4   ; BG3 row 26, cols 4-6
  !HudKeyIcon     = HudCornerBuffer+$0A ; BG3 row 26, col 28
  !HudKeyDigit    = HudCornerBuffer+$0C ; BG3 row 26, col 29
endif
!FloorTop = $7EC7DE                   ; row 3, col 15 (centered, HUD_LAYOUT_02)
!FloorBot = !FloorTop+$40

; ==========================================================
; Main HUD Update Loop

org $2E8000
if !DISABLE_ITEMS == 0
HUD_Update:
  JML HUD_Update_Impl
  .ignore_item
  JML HUD_Update_Impl_ignore_item
  .ignore_health
  JML HUD_Update_Impl_ignore_health
HUD_UpdateItemBox_long:
  JSR HUD_UpdateItemBox : RTL
HUD_ItemBoxItem_long:
  JSR HUD_ItemBoxItem : RTL
HexToDecimal_long:
  JSR HexToDecimal : RTL
else
HUD_Update:
{
  PHP ; Save caller's P register
    JSL DreamWisdom_HUDHidden : BCC .draw  ; the Wisdom scene keeps it blank
      PLP
      RTL
    .draw
  JSR HUD_UpdateItemBox

  SEP #$30

  ; need to draw partial heart still though.
  LDA.b #$FD : STA $0A
  LDA.b #$F9 : STA $0B
  LDA.b #$0D : STA $0C

  LDA.b #$44 : STA $07
  LDA.b #$C7 : STA $08
  LDA.b #$7E : STA $09

  REP #$30

  ; Load Capacity health.
  LDA $7EF36C : AND.w #$00FF : STA $00 : STA $02 : STA $04

  ; First, just draw all the empty hearts (capacity health)
  JSR HUD_UpdateHearts

  SEP #$30

  LDA.b #$03 : STA $0A
  LDA.b #$FA : STA $0B
  LDA.b #$0D : STA $0C

  LDA.b #$44 : STA $07
  LDA.b #$C7 : STA $08
  LDA.b #$7E : STA $09

  ; Branch if at full health
  LDA $7EF36C : CMP $7EF36D : BEQ .healthUpdated
    ; Seems absurd to have a branch of zero bytes, right?
    SEC : SBC #$04 : CMP $7EF36D : BCS .healthUpdated

  .healthUpdated

  ; A = actual health + 0x03;
  LDA $7EF36D : CLC : ADC.b #$03

  REP #$30

  AND.w #$00FC : STA $00 : STA $04

  LDA $7EF36C : AND.w #$00FF : STA $02

  ; filling in the full and partially filled hearts (actual health)
  JSR HUD_UpdateHearts

  BRA .after_ignore_entry ; Skip alternate entry's PHP on fall-through

  .ignore_health ; *$6FC09 ALTERNATE ENTRY POINT ; reentry hook
  PHP ; Save caller's P register for alternate entry

  .after_ignore_entry

  REP #$30

  ; Magic amount indicator (normal, 1/2, or 1/4)
  LDA $7EF37B : AND.w #$00FF : CMP.w #$0001 : BCC .normal_magic_meter
    ; draw 1/2 or 1/4 magic meter
    LDA.w #$2851 : STA !HudHalfMagic
    LDA $7EF37B : AND.w #$00FF : CMP.w #$0002 : BCC .draw_half_magic
      LDA.w #$2894 : BRA .write_magic_denom
    .draw_half_magic
      LDA.w #$28FA
    .write_magic_denom
    STA !HudHalfMagic+2

  .normal_magic_meter

  ; check player magic (ranges from 0 to 0x7F)
  ; X = ((MP & 0xFF)) + 7) & 0xFFF8)
  LDA $7EF36E : AND.w #$00FF : CLC : ADC #$0007 : AND.w #$FFF8 : TAX

  ; these four writes draw the magic power bar based on how much MP you have
  LDA.l (MagicTilemap)+0, X : STA !HudMagicFill
  LDA.l (MagicTilemap)+2, X : STA !HudMagicFill+2
  LDA.l (MagicTilemap)+4, X : STA !HudMagicFill+4
  LDA.l (MagicTilemap)+6, X : STA !HudMagicFill+6

  JSL HUD_CodexCells                    ; X icon/count, corner icons (both paths)
  JSL DrawClockToHudLong                ; ensure HudClockBuffer populated on rebuild

  ; Load how many rupees the player has
  LDA $7EF362

  JSR HexToDecimal

  REP #$30

  ; The tile index for the first rupee digit
  LDA $03 : AND.w #$00FF : ORA.w #$2400 : STA !HudRupeeDigits

  ; The tile index for the second rupee digit
  LDA $04 : AND.w #$00FF : ORA.w #$2400 : STA !HudRupeeDigits+2

  ; The tile index for the third rupee digit
  LDA $05 : AND.w #$00FF : ORA.w #$2400 : STA !HudRupeeDigits+4

  ; Clear digit tiles
  LDA #!HudYCountRest0 : STA !HudYCount
  LDA #!HudYCountRest1 : STA !HudYCount+2

  ; Check if the user has bombs equipped
  JSR HUD_ItemBoxItem : LDA $7EF33F, X : AND.w #$00FF
  CPX.w #$0004 : BEQ .bomb_count
  CPX.w #$001C : BNE .not_bombs
    LDA.l BombchuAmmo : AND.w #$00FF
    CMP.w #!BOMBCHU_AMMO_MAX+1 : BCC .draw_bomb_count
    LDA.w #$0000
    BRA .draw_bomb_count
  BRA .not_bombs
  .bomb_count
    ; Number of bombs Link has.
    LDA $7EF343 : AND.w #$00FF
  .draw_bomb_count
    JSR HexToDecimal
    REP #$30

    ; The tile index for the first bomb digit
    LDA $04 : AND.w #$00FF : ORA.w #$2400 : STA !HudYCount

    ; The tile index for the second bomb digit
    LDA $05 : AND.w #$00FF : ORA.w #$2400 : STA !HudYCount+2

  .not_bombs

  ; Check if the user has arrows equipped
  JSR HUD_ItemBoxItem : LDA $7EF33F, X : AND.w #$00FF
  CPX.w #$0001 : BNE .not_arrows

    ; Number of Arrows Link has.
    LDA $7EF377 : AND.w #$00FF

    ; converts hex to up to 3 decimal digits
    JSR HexToDecimal
    REP #$30

    ; The tile index for the first arrow digit
    LDA $04 : AND.w #$00FF : ORA.w #$2400 : STA !HudYCount

    ; The tile index for the second arrow digit
    LDA $05 : AND.w #$00FF : ORA.w #$2400 : STA !HudYCount+2

  .not_arrows
  LDA.w #$007F : STA $05

  ; Load number of Keys Link has
  LDA $7EF36F : AND.w #$00FF : CMP.w #$00FF : BEQ .no_keys
    JSR HexToDecimal
  .no_keys

  REP #$30

  ; The key digit, which is optionally drawn.
  ; Also check to see if the key spot is blank
  LDA $05 : AND.w #$00FF : ORA.w #$2400 : STA !HudKeyDigit
  CMP.w #$247F : BNE .dont_blank_key_icon
    ; If the key digit is blank, also blank out the key icon.
    STA !HudKeyIcon

  .dont_blank_key_icon

  PLP ; Restore caller's P register
  RTL
}
endif

; =========================================================

Full        =  $3C5F
MostlyFull  =  $3C4D
KindaFull   =  $3C4E
HalfEmpty   =  $3C4F
AlmostEmpty = $3C5E
Empty       = $3C4C

MagicTilemap:
  dw Empty, Empty, Empty, Empty
  dw Empty, Empty, Empty, AlmostEmpty
  dw Empty, Empty, Empty, HalfEmpty
  dw Empty, Empty, Empty, KindaFull
  dw Empty, Empty, Empty, MostlyFull
  dw Empty, Empty, AlmostEmpty, Full
  dw Empty, Empty, HalfEmpty, Full
  dw Empty, Empty, KindaFull, Full
  dw Empty, Empty, MostlyFull, Full
  dw Empty, AlmostEmpty, Full, Full
  dw Empty, HalfEmpty, Full, Full
  dw Empty, KindaFull, Full, Full
  dw Empty, MostlyFull, Full, Full
  dw AlmostEmpty, Full, Full, Full
  dw HalfEmpty, Full, Full, Full
  dw KindaFull, Full, Full, Full
  dw MostlyFull, Full, Full, Full

; =========================================================
; $06FAFD-$06FB90 LOCAL
HUD_UpdateItemBox:
{
  SEP #$30
  ; Dost thou haveth the the bow?
  LDA $7EF340 : BEQ .no_bow
    CMP.b #$03 : BCC .no_silver_arrows
      ; Check how many arrows the player has:
      LDA   $7EF377 : BNE .silver_with_arrows
        LDX.b #$03
        BRA   .draw_bow_item_icon

    .no_silver_arrows

    LDX.b #$02
    LDA $7EF377 : BNE .draw_bow_item_icon
      LDX.b #$01
      BRA .draw_bow_item_icon
    .silver_with_arrows
    LDX.b #$04
    .draw_bow_item_icon
    ; Values of X correspond to how the icon will end up drawn:
    ; 0x01 - normal bow with no arrows
    ; 0x02 - normal bow with arrows
    ; 0x03 - silver bow with no silver arrows
    ; 0x04 - silver bow with silver arrows
    TXA : STA $7EF340

  .no_bow

  REP #$30
  JSR HUD_ItemBoxItem : BNE + : BRL .no_equipped_item : +
if defined("EXTRA_MASKS_DEFINED")
    CPX.w #$0023 : BCC .normal_item_lookup
    CPX.w #$0026 : BCS .normal_item_lookup
      JSL ExtraMasks_HudDrawY_Long|$800000
      if !DISABLE_ITEMS == 0
        JSL TradingQuest_UpdateHudSlot_Long
      endif
      RTS
    .normal_item_lookup
endif
    TXY
    LDA.l Menu_AddressIndex-1, X
    AND.w #$00FF : TAX
    LDA.l $7EF300, X : AND.w #$00FF
    TYX

    CPX.w #$0004 : BNE .bombs_not_equipped
      LDA.w #$0001

    .bombs_not_equipped

    CPX.w #$0006 : BNE .bottle1_not_equipped
      LDA.w #$0000 : JMP .load_bottle_content

    .bottle1_not_equipped

    CPX.w #$000C : BNE .bottle2_not_equipped
      LDA.w #$0001 : JMP .load_bottle_content

    .bottle2_not_equipped

    CPX.w #$0012 : BNE .bottle3_not_equipped
      LDA.w #$0002 : JMP .load_bottle_content

    .bottle3_not_equipped

    CPX.w #$0018 : BNE .bottle_not_equipped
      LDA.w #$0003

      .load_bottle_content

      TXY : TAX : LDA $7EF35C, X : AND.w #$00FF : TYX

    .bottle_not_equipped

    CPX.w #$000D : BNE .flute_not_equipped
      JSR HUD_OcarinaIconIndex

    .flute_not_equipped

    CPX.w #$0003 : BNE .hookshot_not_equipped
      LDA.w #$0000
    .hookshot_not_equipped

    CPX.w #$0010 : BNE .custom_rod_not_equipped
      LDA.w #$0000                ; Fishing Rod cell: Fishing Rod icon only
    .custom_rod_not_equipped

    ; Portal Rod cell ($19): the rod entry of HudItems, Portal Rod icon.
    CPX.w #$0019 : BNE .portal_rod_not_equipped
      LDX.w #$0010
      LDA.w #$0001
    .portal_rod_not_equipped

    CPX.w #$001A : BNE .not_goldstar_cell
    LDX.w #$0003 : LDA.w #$0001
    .not_goldstar_cell
    JSR HUD_DrawItem
if !DISABLE_ITEMS == 0
    JSL TradingQuest_UpdateHudSlot_Long
endif
    RTS

  .no_equipped_item
if defined("FORM_HUD_ICONS_DEFINED")
  JSL FormHud_TryDrawY_Long|$800000 : BCS .after_form_y
endif
  ; Restore the four empty item-box tiles from hud.tilemap after unmasking
  ; when there is no normal item selected (for example, an old mask-only save).
  LDA.w #$20AA
  STA.l $7EC776 : STA.l $7EC778 : STA.l $7EC7B6 : STA.l $7EC7B8
.after_form_y
if !DISABLE_ITEMS == 0
  JSL TradingQuest_UpdateHudSlot_Long
endif
  RTS
}

; The item the Y button uses now.
; With FORM_HUD_ICONS_DEFINED, Option 2 HUD never shows worn mask faces on Y:
; only Stone Mask ($55) on base/GBC/Mermaid ($00/$06/$0E) stays as $0017;
; Minish ($05), Farore ($0A), Horse Bow ($01), Jabu Zora Switch Hook and Cursed
; Deku Ocarina resolve to normal item IDs; forms with Y action abilities or
; Wolf Shovel return X=0 so HUD_UpdateItemBox draws the ability icon and clears
; stale Bomb/Arrow ammo counts.
; In: 16-bit A/X/Y. Out: X = item ID to draw (Z from X). A is not kept.
HUD_ItemBoxItem:
{
if defined("FORM_HUD_ICONS_DEFINED")
  JSL FormHud_ItemBoxItem_Long|$800000
  RTS
else
  ; Stone uses the cape flag, not CurrentMask (Zora also uses $55).
  LDA.w !CurrentMask : AND.w #$00FF : BEQ .stone_check
  CMP.w #$0006 : BNE .form_check
  .stone_check
  LDA.b $55 : AND.w #$00FF : BEQ .form_check
    LDX.w #$0017 : RTS
  .form_check
if defined("TAIL_POND_WITCHES_DEFINED")
  LDA.l DekuVillageQuestFlags : BIT.w #!DekuVillage_Cursed : BEQ +
  LDX.w $0202 : CPX.w #$000D : BEQ .y_item
  +
endif
  LDA.w !CurrentMask : AND.w #$00FF : BEQ .y_item
  CMP.w #$0008 : BNE +
    LDX.w #$001E : RTS
  +
if defined("EXTRA_MASKS_DEFINED")
  CMP.w #$000B : BCC .legacy_form_check
  CMP.w #$000E : BCS .y_item
    CLC : ADC.w #$0018 : TAX             ; $0B->$23 Goron, $0C->$24 Frog, $0D->$25 Fierce Deity
    RTS
  .legacy_form_check
endif
  CMP.w #$0005 : BCS .y_item
    CLC : ADC.w #$0012 : TAX             ; Deku $13, Zora $14, Wolf $15, Bunny $16
    RTS
  .y_item
  LDX.w $0202
  RTS
endif
}

; Redraw the HUD buffer and upload it on the next NMI, without the template
; copy of RebuildHUD_long (that one also blanks the clock). Called when a
; mask form ends during play. Any register widths; keeps X, Y and DBR.
HUD_RefreshLong:
{
  PHP : PHB
  REP #$30 : PHX : PHY
  SEP #$20
  LDA.b #$0D : PHA : PLB                 ; HUD_DrawItem reads $0DFA93 with DBR
  JSL HUD_Update
  SEP #$20
  LDA.b #$01 : STA.b $16                 ; NMI uploads $7EC700 (HUD)
  REP #$30 : PLY : PLX
  PLB : PLP
  RTL
}

HUD_DrawItem:
{
  ; Seven entries cannot fit the vanilla five-entry $0DF859 allocation.
  ; Bypass its 16-bit pointer table and read the extended bank-$2E table long.
  CPX.w #$000D : BNE .not_ocarina
  JSR HUD_OcarinaIconIndex
  ASL #3 : TAX
  LDA.l HUD_OcarinaIcons,X : STA.l $7EC776
  LDA.l HUD_OcarinaIcons+2,X : STA.l $7EC778
  LDA.l HUD_OcarinaIcons+4,X : STA.l $7EC7B6
  LDA.l HUD_OcarinaIcons+6,X : STA.l $7EC7B8
  RTS
.not_ocarina
  ; Switch Hook lives in Col 21 slot $20 (Col21_HudDrawY_Long); slot $03 (A == 0)
  ; always draws regular Hookshot and A == 1 draws Goldstar Ball & Chain.
  ; Logical prototype items are beyond vanilla's 24-entry pointer table.
  CPX.w #$001B : BCC .ordinary
if defined("COL21_ITEMS_DEFINED")
  CPX.w #$001F : BCC .proto_icons
  CPX.w #$0023 : BCS .ordinary
    JSL Col21_HudDrawY_Long|$800000
    RTS
  .proto_icons
else
  CPX.w #$001F : BCS .ordinary
endif
  TXA : SEC : SBC.w #$001B : ASL #3 : TAX
  LDA.l .new_icons,X : STA.l $7EC776
  LDA.l .new_icons+2,X : STA.l $7EC778
  LDA.l .new_icons+4,X : STA.l $7EC7B6
  LDA.l .new_icons+6,X : STA.l $7EC7B8
  RTS
  .new_icons
  dw $2CDC,$2CDD,$2CEC,$2CED ; Byrna
  dw $2C7B,$2C8F,$2CAC,$2CAF ; Bombchu
  dw $28F2,$2930,$357E,$357F ; Gust Jar (S1/P1)
  dw $340D,$340E,$340F,$3425 ; Garo
  dw $24F5,$34F6,$24C0,$24F5 ; Switch Hook ($1F virtual X-HUD icon)
  .ordinary
  if defined("SLINGSHOT_MENU_HOOKS")
    CPX.w #$0001 : BNE +
    CMP.w #$0000 : BEQ +
    JSL Slingshot_TryDrawHudY : BCC +
      RTS
    +
  endif
  STA $02
  TXA : DEC A : ASL A : TAX
  LDA $FA93, X : STA $04
  LDA $02 : ASL #3 : TAY

  ; These addresses form the item box graphics.
  LDA ($04), Y : STA $7EC776 : INY #2
  LDA ($04), Y : STA $7EC778 : INY #2
  LDA ($04), Y : STA $7EC7B6 : INY #2
  LDA ($04), Y : STA $7EC7B8 : INY #2

  RTS
}

; 16-bit A/X/Y. Returns 0 for an unlearned ocarina, otherwise song 1-6.
; The caller may run before the file-load validator, so bound both values here.
HUD_OcarinaIconIndex:
{
  ; Same rule as UpdateFluteSong_Long, without writing CurrentSong.
  SEP #$20
  JSL Ocarina_ValidSong_Long
  REP #$20
  AND.w #$00FF
  RTS
}

HUD_OcarinaIcons:
  dw $30D4,$30D5,$30E4,$30E5 ; Unlearned: grey
  ; The instrument takes the selected song's color, the same palette as
  ; that song's note in the menu (QuarterNoteGFX, menu_gfx_table.asm).
  dw $2CD4,$2CD5,$2CE4,$2CE5 ; Healing: blue
  dw $3CD4,$3CD5,$3CE4,$3CE5 ; Storms: green
  dw $24D4,$24D5,$24E4,$24E5 ; Soaring: red
  ; HUD palettes 2 and 5 are the menu's 5 and 2 (native 2026-11-18), so
  ; Time and Secrets swap numbers to keep the menu note's color.
  dw $34D4,$34D5,$34E4,$34E5 ; Time: ivory/tan
  dw $28D4,$28D5,$28E4,$28E5 ; Secrets: gold
  dw $20D4,$20D5,$20E4,$20E5 ; Epona: bronze
assert pc()-HUD_OcarinaIcons == 7*8, "Ocarina HUD requires grey plus six songs"

; =========================================================

HUD_UpdateHearts:
{
  ; Draws hearts in a painfully slow loop
  LDX.w #$0000

  .next_heart
  LDA.b $00 : CMP.w #$0008 : BCC .less_than_one_heart
    ; Notice no SEC was needed since carry is assumedly set.
    SBC.w #$0008 : STA.b $00
    LDY.w #$0004
    JSR   .draw_heart
    INX   #2
    BRA   .next_heart
  .less_than_one_heart

  CMP.w #$0005 : BCC .half_heart_or_less
    LDY.w #$0004
    BRA   .draw_heart
  .half_heart_or_less

  CMP.w #$0001 : BCC .empty_heart
    LDY.w #$0002
    BRA   .draw_heart
  .empty_heart
  RTS

  .draw_heart
  ; Compare number of hearts so far on current line to 10
  CPX.w #$0014 : BCC .no_line_change
    ; if not, we have to move down one tile in the tilemap
    LDX.w #$0000
    LDA.b $07 : CLC : ADC.w #$0040 : STA.b $07
  .no_line_change

  LDA.b [$0A], Y : TXY : STA.b [$07], Y
  RTS
}

HUD_UpdateHearts_long:
{
  JSR HUD_UpdateHearts
  RTL
}

; =========================================================

HexToDecimal:
{
  REP   #$30
  STZ   $0003
  LDX.w #$0000
  LDY.w #$0002
  .next_digit
  CMP $F9F9, Y : BCC .next_lowest_10s_place
    SEC : SBC $F9F9, Y
    INC $03,         X
    BRA .next_digit
  .next_lowest_10s_place
    INX   : DEY #2
    BPL   .next_digit
    STA   $05
    SEP   #$30
    LDX.b #$02
  .set_next_digit_tile
    LDA   $03, X : CMP.b #$7F
    BEQ   .blank_digit
    ORA.b #$90
  .blank_digit
    STA $03, X
    DEX : BPL .set_next_digit_tile
    RTS
}

; Write dungeon floor indicator cells and set $16 only when any cell changed.
; Entered from FloorIndicator ($0AFD0C) with M=16, X=16, DBR=$0A (caller DBR on
; stack), X=$0000 (above ground) or $0002 (basement), Y=digit*2.
FloorIndicator_Draw_Impl:
{
  CPX.w #$0000 : BNE .basement
    LDA.w FloorIndicatorNumberHigh&$FFFF, Y : CMP.l !FloorTop   : BNE .write_above
    LDA.w #$250F                            : CMP.l !FloorTop+2 : BNE .write_above
    LDA.w FloorIndicatorNumberLow&$FFFF, Y  : CMP.l !FloorBot   : BNE .write_above
    LDA.w #$251F                            : CMP.l !FloorBot+2 : BEQ .clean
  .write_above
    LDA.w FloorIndicatorNumberHigh&$FFFF, Y : STA.l !FloorTop
    LDA.w #$250F                            : STA.l !FloorTop+2
    LDA.w FloorIndicatorNumberLow&$FFFF, Y  : STA.l !FloorBot
    LDA.w #$251F                            : STA.l !FloorBot+2
    BRA .dirty
  .basement
    LDA.w #$251E                            : CMP.l !FloorTop   : BNE .write_base
    LDA.w FloorIndicatorNumberHigh&$FFFF, Y : CMP.l !FloorTop+2 : BNE .write_base
    LDA.w #$2520                            : CMP.l !FloorBot   : BNE .write_base
    LDA.w FloorIndicatorNumberLow&$FFFF, Y  : CMP.l !FloorBot+2 : BEQ .clean
  .write_base
    LDA.w #$251E                            : STA.l !FloorTop
    LDA.w FloorIndicatorNumberHigh&$FFFF, Y : STA.l !FloorTop+2
    LDA.w #$2520                            : STA.l !FloorBot
    LDA.w FloorIndicatorNumberLow&$FFFF, Y  : STA.l !FloorBot+2
  .dirty
    SEP #$30
    PLB
    INC.b $16
    RTL
  .clean
    SEP #$30
    PLB
    RTL
}

; Clear both dungeon floor indicator cells and trigger BG3 NMI upload ($16)
; only if at least one cell is non-blank (avoids steady-frame $16 spam starving
; NMI AnimBG DMA under the 3,072 B VBlank budget in dungeons).
; Entered from FloorIndicator (.hide_indicator, $0AFD90) so Bank $0A stays <= $0AFDA8.
FloorIndicator_Hide_Impl:
{
  REP #$20
  LDA.w #$007F
  CMP.l !FloorTop   : BNE .clear
  CMP.l !FloorBot   : BNE .clear
  CMP.l !FloorTop+2 : BNE .clear
  CMP.l !FloorBot+2 : BEQ .already_hidden
.clear
  STA.l !FloorTop : STA.l !FloorBot : STA.l !FloorTop+2 : STA.l !FloorBot+2
  SEP #$30
  INC.b $16
  RTL
.already_hidden
  SEP #$30
  RTL
}

pushpc

org $008B82 ; @hook module=Menu name=HUD_NMIUploadHook kind=jsl target=HUD_NMIUpload expected_m=8 expected_x=16
  assert read1($008B82) == $A9 && read1($008B83) == $01 && read1($008B84) == $8D && read2($008B85) == $420B, "Expected HUD DMA trigger at $008B82"
if defined("NMI_ARBITER_DEFINED")
  JSL HUD_NMIUpload_Dispatch|$800000 : NOP
else
  JSL HUD_NMIUpload : NOP
endif
assert pc() == $008B87

if !DISABLE_ITEMS == 0
org $008CDE ; @hook module=Menu name=TradingQuest_NmiMenuChrHook kind=jsl target=TradingQuest_NmiMenuChr_Long expected_m=16 expected_x=8 expected_exit_m=8 expected_exit_x=8
  assert read1($008CDE) == $E2 && read1($008CDF) == $20 && read1($008CE0) == $9C && read2($008CE1) == $0710, "Expected NMI_UploadMenuTilemap tail at $008CDE"
  JSL TradingQuest_NmiMenuChr_Long : NOP
assert pc() == $008CE3
endif

; =========================================================

; $6FA93-$6FAFC DATA
org $0DFA93
HudItems:
{
  ;  bows,   boomerang, hookshot, bombs,   powder,  bottle1
  dw $F629,  $F651,     $F669,    $F679,   $F689,   $F751
  ;  hammer, lamp,      fire rod, ice rod, mirror,  bottle2
  dw $F701,  $F6F1,     $F6A1,    $F6B1,   $F7C1,   $F751
  ;  flute,  book,      somaria,  byrna,   feather, bottle3
  dw $F859,  $F741,     $F7A9,    $F8A9,   $F729,   $F751
  ;  deku,   zora,      wolf,     bunny,   stone,   bottle4
  dw $F6E1,  $F821,     $F6D1,    $F7B9,   $F811,   $F751
}

; F711

; TODO: Cleanup this table
org $0DF629
  dw $20F5, $20F5, $20F5, $20F5 ; No bow
	dw $28BA, $28E9, $28E8, $28CB ; Empty bow
	dw $28BA, $28BB, $28CA, $28CB ; Bow and arrows
	dw $28BA, $28E9, $28E8, $28CB ; Empty silvers bow
	dw $28BA, $28BB, $24CA, $28CB ; Silver bow and arrows

; Boomerang
org $0DF651
  dw $20F5, $20F5, $20F5, $20F5 ; No boomerang
  dw $2CB8, $2CB9, $2CC9, $ACB9 ; Blue boomerang
	dw $24B8, $24B9, $24C9, $A4B9 ; Red boomerang

; Hookshot
org $0DF669
  dw $2CF5, $2CF6, $24C0, $2CF5 ; Hookshot (steel-blue claw + red handle)
  dw $2C17, $3531, $2D40, $3541 ; Ball & Chain

; Bombs (Unchanged)

; Powder
org $0DF689
  dw $20F5, $20F5, $20F5, $20F5 ; No powder
  dw $2444, $2445, $2446, $2447 ; Mushroom
	dw $283B, $283C, $283D, $283E ; Powder

; Hammer
org $0DF701
  dw $24B6, $24B7, $20C6, $24C7 ; Hammer
  dw $24B6, $24B7, $20C6, $24C7 ; Hammer

; Lamp
org $0DF6F1
  dw $24BC, $24BD, $24CC, $64CC

; Fire Rod
org $0DF6B1
 dw $2CB0, $2CBE, $2CC0, $2CC1

; Ice Rod
org $0DF6A1
 dw $24B0, $24B1, $24C0, $24C1

; Mirror
org $0DF7C9
  dw $2C62, $2C63, $2C72, $2C73 ; Mirror
  dw $2C62, $2C63, $2C72, $2C73 ; Mirror

; Ocarina
org $0DF859
  dw $30D4, $30D5, $30E4, $30E5 ; Grey: owned, no song learned
  dw $2CD4, $2CD5, $2CE4, $2CE5 ; Blue
  dw $2CD4, $2CD5, $2CE4, $2CE5 ; Blue
  dw $2CD4, $2CD5, $2CE4, $2CE5 ; Blue
  dw $2CD4, $2CD5, $2CE4, $2CE5 ; Blue

; Roc's Feather (L1) / Roc's Cape (L2)
org $0DF731
  dw $2840, $2841, $3C42, $3C43 ; Roc's Feather (L1)
  dw $2C40, $2C41, $2C42, $2C43 ; Roc's Cape (L2, Pal 3 on VRAM $7200..$721F)
assert pc() <= $0DF741, "HudItems Feather/Cape spilled into Book slot ($0DF741)"

; Bottles
org $0DF751
  dw $20F5, $20F5, $20F5, $20F5 ; No bottle
  dw $2044, $2045, $2046, $2047 ; Mushroom
  dw $2837, $2838, $2CC3, $2CD3 ; Empty bottle
  dw $24D2, $64D2, $24E2, $24E3 ; Red potion
  dw $3CD2, $7CD2, $3CE2, $3CE3 ; Green potion
  dw $2CD2, $6CD2, $2CE2, $2CE3 ; Blue potion
  dw $2855, $6855, $2C57, $2C5A ; Fairy
  dw $2837, $2838, $2839, $283A ; Bee
  dw $2837, $2838, $2839, $283A ; Good bee
  dw $2837, $2838, $3CF7, $3CF8 ; Magic Bean
  dw $2837, $2838, $3CFB, $3CFC ; Milk Bottle

org $0DF7A9
  dw $20F5, $20F5, $20F5, $20F5 ; No somaria
  dw $24DC, $24DD, $24EC, $24ED ; Cane of Somaria

org $0DF8A9
  dw $2082, $2883, $208B, $288C ; Fishing Rod (F2 brown wood + tan tip/white line)
  dw $2CF0, $24F1, $30EC, $2539 ; Portal Rod

; Deku (Quake)
org $0DF6E1
  dw $20F5, $20F5, $20F5, $20F5 ; No bombos
  dw $2066, $6066, $2076, $6076 ; Deku Mask

; Zora (Moon Pearl Slot)
org $0DF821
  dw $20F5, $20F5, $20F5, $20F5
  dw $2C88, $6C88, $2C89, $6C89
  dw $2C88, $6C88, $2C89, $6C89

; Wolf (Ether)
org $0DF6D1
  dw $3086, $7086, $3087, $7087
  dw $3086, $7086, $3087, $7087
  dw $3086, $7086, $3087, $7087

; Bunny (Cape Slot)
org $0DF7B9
  dw $3469, $7469, $3479, $7479
  dw $3469, $7469, $3479, $7479

; Stone Mask (Flippers Slot)
org $0DF811
  dw $20F5, $20F5, $20F5, $20F5
  dw $30B4, $30B5, $30C4, $30C5

; =========================================================
; $6FE77-$6FFC0

org $0DFE77
HUD_Tilemap:
  incbin tilemaps/hud.tilemap

; 2-item HUD layout template (HUD_LAYOUT_02/03): magic box cols 18-22, item
; box cols 23-29 with the strip glyph $014, no rupee/key cells on rows 1-2.
; Row 0, cols 18-29: magic box top, item box top (Col 24 = $29FE 'X', Col 27 = $29FF 'Y').
org $0DFE9B           ; HUD_Tilemap+$24, row 0, col 18
  dw $200B, $200C, $200C, $200C, $200C, $206C, $29FE, $2014, $2014, $29FF, $206E, $206F
; Row 1, cols 15-16: old rupee icon off.
org $0DFED5           ; HUD_Tilemap+$5E, row 1, col 15
  dw $207F, $207F
; Row 1, cols 18-29: magic meter, item box (col 26 = brown wood X|Y divider $214F).
org $0DFEDB           ; HUD_Tilemap+$64, row 1, col 18
  dw $201B, $20F5, $20F5, $20F5, $20F5, $20DE, $20AA, $20AA, $214F, $20AA, $20AA, $20DF
; Row 2, cols 18-29: magic box bottom, item box (col 26 = brown wood X|Y divider $214F).
org $0DFF1B           ; HUD_Tilemap+$A4, row 2, col 18
  dw $A00B, $A00C, $A00C, $A00C, $A00C, $20EE, $20AA, $20AA, $214F, $20AA, $20AA, $20EF
; Row 3, cols 2-6: old top-left clock cells blanked (clock moved to BG3 row 26 center).
org $0DFF3B           ; HUD_Tilemap+$C4, row 3, cols 2-6
  dw $207F, $207F, $207F, $207F, $207F
; Row 3, cols 23-29: item box bottom (counts overwrite cols 24-25 / 27-28).
org $0DFF65           ; HUD_Tilemap+$EE, row 3, col 23
  dw $207C, $207D, $A014, $A014, $A014, $207E, $201D
assert pc() <= HUD_Tilemap+$180 && HUD_Tilemap == $0DFE77

; #_02816A: JSL RebuildHUD_Keys

; LoadUnderworldRoomRebuildHUD:
; #_028118: LDA.b #$00 ; reset mosaic level

; ==========================================================

; $57CE0 DATA
org $0AFCE0
FloorIndicatorNumberHigh:
{
  dw $2508, $2509, $2509, $250A, $250B, $250C, $250D, $251D
  dw $E51C, $250E, $007F
}

; $57CF6 DATA
org $0AFCF6
FloorIndicatorNumberLow:
{
  dw $2518, $2519, $A509, $251A, $251B, $251C, $2518, $A51D
  dw $E50C, $A50E, $007F
}

; HUD buffer cells for the floor number: top row and the row below (defined above).

; *$57D0C-$57DA7 JUMP LOCATION (LONG)
org $0AFD0C
FloorIndicator:
{
  REP   #$30
  LDA   $04A0 : AND.w #$00FF : BEQ .hide_indicator
  INC   A : CMP.w #$00C0 : BNE .dont_disable
    ; if the count up timer reaches 0x00BF frames
    ; disable the floor indicator during the next frame.
    LDA.w #$0000
  .dont_disable

  STA   $04A0
  PHB   : PHK : PLB
  LDX.w #$0000

  ; check whether $A4[1] has a negative value
  ; $A3 has nothing to do with $A4
  LDA   $A3 : BMI .basement_floor

  ; check which floor Link is on.
  LDA   $A4 : BNE .not_floor_1F
  LDA   $A0 : CMP.w #$0002 : BEQ .sanctuary_rat_room
  SEP   #$20

  ; Check the world state
  LDA   $7EF3C5 : CMP.b #$02 : BCS .no_rain_state
    ; Ambient: $03 rain in the Part 0 boat rooms, else $05 stop
    ; (Overworld/weather_system.asm). Same 5 bytes as LDA #$05 : STA $012D.
    JSL Weather_FloorIndicatorSFX1 : NOP
  .no_rain_state
  REP #$20
  .not_floor_1F
  .sanctuary_rat_room
  LDA $A4 : AND.w #$00FF
  BRA .set_floor_indicator_number

  .basement_floor
  SEP   #$20
  ; turn off any ambient sound effects
  LDA.b #$05 : STA $012D
  REP   #$20
  INX   #2
  LDA   $A4 : ORA.w #$FF00 : EOR.w #$FFFF

  .set_floor_indicator_number

  ASL A : TAY
  JML FloorIndicator_Draw_Impl

assert pc() <= $0AFD90, "FloorIndicator exceeded .hide_indicator entry ($0AFD90)"
org $0AFD90
  .hide_indicator ; *$57D90 ALTERNATE ENTRY POINT

  JML FloorIndicator_Hide_Impl
}
assert pc() <= $0AFDA8, "FloorIndicator exceeded vanilla Bank $0A bounds"

pullpc
