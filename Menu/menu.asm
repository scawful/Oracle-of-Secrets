; =========================================================
;       The Legend of Zelda: Oracle of Secrets
;        ------------ Custom Menu ------------
;
;  - Navigate between two menus with L and R
;  - New item layout and draw routines
;  - Detailed quest status screen
;  - Player name, location names
;  - Custom HUD with new magic meter
;
;  Significant thanks to Kan for helping me craft this menu!
; =========================================================

pushpc
; Free ROM in Bank 00
org $0098AB : db $6C
org $0098AC : db $64

; Module RunInterface 0E.01: Item Menu
org $00F877 : db Menu_Entry>>0
org $00F883 : db Menu_Entry>>8
org $00F88F : db Menu_Entry>>16

; NMI_DoUpdates.skip_sprite_updates
; Stored to VMADDR
org $808B6B : LDX.w #$6040

; UpdateEquippedItem
org $8DDFB2 : LDA.l Menu_ItemIndex, X
pullpc

; =========================================================
; With page 3 the old Ring Box (state $09) is reachable only through A+Y on Items
; (the Y block below overrides A's close). Drop the Y block and the Ring Box code.
!MENU_DROP_RING_BOX = 1

; =========================================================
; Menu Bank

org $2D8000
incsrc "menu_gfx_table.asm"
incsrc "menu_text.asm"
incsrc "menu_palette.asm"

; =========================================================
; CONSTANTS

!MENU_STATE_INIT_GRAPHICS       = $00
!MENU_STATE_UPLOAD_RIGHT        = $01
!MENU_STATE_UPLOAD_LEFT         = $02
!MENU_STATE_SCROLL_DOWN         = $03
!MENU_STATE_ITEM_SCREEN         = $04
!MENU_STATE_SCROLL_TO           = $05
!MENU_STATE_STATS_SCREEN        = $06
!MENU_STATE_SCROLL_FROM         = $07
!MENU_STATE_SCROLL_UP           = $08
!MENU_STATE_RING_BOX            = $09
!MENU_STATE_HELP_POPUP          = $09
!MENU_STATE_EXIT                = $0A
!MENU_STATE_INIT_SCROLL_DOWN    = $0B
!MENU_STATE_MAGIC_BAG           = $0C
!MENU_STATE_SONG_MENU           = $0D
!MENU_STATE_JOURNAL             = $0E
!MENU_STATE_SUBMENU_RETURN      = $0F
!MENU_STATE_SPOIL_POPUP         = $11

; =========================================================
; SUBROUTINE TABLE

Menu_Entry:
{
  PHB : PHK : PLB
  LDA.w $0200 : ASL : TAX
  JSR (.vectors,X)

  SEP #$20
  ; Keep $0710 nonzero on every frame inside Module $0E.01 (open, scroll,
  ; pages, submenus) while world actors are frozen so Link/sprite NMI overhead
  ; stays skipped. Clear $0710 when leaving $0E.01 unless leaving with a $17 DMA.
  LDA.b $10 : CMP.b #$0E : BNE .leave_menu
  LDA.b $11 : CMP.b #$01 : BNE .leave_menu
  LDA.w $0710 : BNE .dma_ready
  INC.w $0710
  BRA .dma_ready
.leave_menu
  LDA.b $17 : BNE .dma_ready
  STZ.w $0710
.dma_ready
  PLB
  RTL

  .vectors
    dw Menu_InitGraphics       ; 00
    dw Menu_UploadRight        ; 01
    dw Menu_UploadLeft         ; 02
    dw Menu_ScrollDown         ; 03
    ; Page 3 wrappers (Menu/menu_page3.asm): same slots, same size.
    dw Menu_Page3_ItemScreen   ; 04
    dw Menu_Page3_ScrollTo     ; 05
    dw Menu_Page3_StatsScreen  ; 06
    dw Menu_Page3_ScrollFrom   ; 07 (redraws Items first)
    dw Menu_ScrollUp           ; 08
if !MENU_DROP_RING_BOX == 1
    dw Menu_HelpPopup          ; 09 (Select Context Help Popup across all 4 pages)
else
    dw Menu_RingBox            ; 09
endif
    dw Menu_Exit               ; 0A
    dw Menu_InitiateScrollDown ; 0B
    dw Menu_MagicBag           ; 0C
    dw Menu_SongMenu           ; 0D
    dw Menu_Journal            ; 0E
    dw Menu_SubmenuReturn      ; 0F
    dw Menu_HelpPopup          ; 10 (reserved pad slot; soaring uses Mode 7 map)
    dw Menu_SpoilPopup         ; 11 (Map & Spoils detail/use popup)
}

; =========================================================
; 00 MENU INIT GRAPHICS

Menu_InitGraphics:
{
  JSL GoldstarInventory_Migrate
  JSL MaskBinding_MigrateSelection
  LDA.w $0780 : STA.w $00
  JSR Menu_PortalRod_SyncOwned
  JSL DismissRodFromMenu               ; clears any active Y or X fishing session
if defined("COL21_ITEMS_DEFINED")
  JSL Lens_PrepareMenuOpen|$800000
  BCC + : RTS : +                     ; let NMI deliver the Shrine cover first
endif
  JSL ItemBindings_EffectiveItem       ; catches active X-bound bottle/hammer too
  CMP.b #$06 : BEQ .bottle
  CMP.b #$0C : BEQ .bottle
  CMP.b #$12 : BEQ .bottle
  CMP.b #$18 : BEQ .bottle
  CMP.b #$15 : BEQ .wolf_shovel
  CMP.b #$07 : BEQ .wolf_shovel ; Hammer cell: clear swing flags $3A bit 6 / $50 bit 0
  BRA +
  .bottle
    LDA $3A : AND.b #$80 : STA $3A
    LDA $50 : AND.b #$FE : STA $50
    LDA.b #$80 : STA $44 : STA $45
  BRA +
  .wolf_shovel
    LDA.b $3A : AND.b #$80 : STA.b $3A
    LDA.b $50 : AND.b #$FE : STA.b $50
  +
  STZ.w $030D ; SWEAT
  STZ.w $0300 ; ITEMSTEP
  STZ.w $037A ; USEY2
  STZ.w $0301 ; USEY1
  STZ.w $020C ; Stats Screen Cursor Index
  JSL Menu_Bindings_Open                ; Y item kept apart from the cursor
  INC $0200
}

; =========================================================
; 01 MENU UPLOAD RIGHT

incsrc "menu_draw.asm"

Menu_UploadRight:
{
  JSL MenuFlow_UploadRightV2_Long       ; Quest, Equipment, or Map (0 B Bank $2B delta)

  SEP #$30
  LDA.b #$23 : STA.w $0116
  LDA.b #$01 : STA.b $17
  INC.w $0200
  RTS
}

; =========================================================
; 02 MENU UPLOAD LEFT

Menu_UploadLeft:
{
  JSR Menu_DrawBackground
  JSR DrawYItems
  JSR Menu_DrawSelect
  JSR Menu_DrawItemName
  ; INSERT PALETTE -------

  REP #$30
  LDX.w #$3C              ; CGRAM colors 1..31, starting at $7EC502
  .loop
    LDA.l Menu_Palette, X
    STA.l $7EC502, X
    DEX : DEX
  BPL .loop
  SEP #$30
  ;-----------------------

  LDA.b #$22 : STA.w $0116
  LDA.b #$01 : STA.b $17 : STA.b $15 ; added for palette
  INC.w $0200
  RTS
}

; =========================================================
; 03 MENU SCROLL DOWN

Menu_Scroll:
  dw 0, -3, -5, -7, -10, -12, -15, -20
  dw -28, -40, -50, -60, -75, -90, -100
  dw -125, -150, -175, -190, -200, -210
  dw -220, -225, -230, -232, -234, -238

Menu_ScrollDown:
{
  LDA.b #$11 : STA.w $012F
  SEP #$10
  REP #$20

  LDX.w MenuScrollLevelV
  INX : INX
  LDA.w Menu_Scroll, X
  STA.b $EA
  CMP.w #$FF12 : BNE .notDoneScrolling
    JMP Menu_InitItemScreen

  .notDoneScrolling
  STX.w MenuScrollLevelV
  RTS
}

; =========================================================
; 04 MENU ITEM SCREEN

incsrc "menu_select_item.asm"

Menu_CheckForSpecialMenus:
{
    LDA.w $0202 : CMP.b #!MENU_STATE_JOURNAL : BNE ++
      LDA.b $F6 : BIT.b #$80 : BEQ ++
        JSR Menu_CheckJournalUnlocked : BCC ++
        JSR Menu_DeleteCursor
        JSL Journal_OpenDefault_Long
        SEC : RTS ; Return Carry Set
    ++

    ; X Button: Open Journal from anywhere (when not consumed by Items X-bind)
    LDA.b $F6 : BIT.b #$40 : BEQ .no_x_journal
      JSR Menu_CheckJournalUnlocked : BCC .no_x_journal
      JSR Menu_DeleteCursor
      JSL Journal_OpenDefault_Long
      SEC : RTS ; Return Carry Set
    .no_x_journal

if !MENU_DROP_RING_BOX == 0
    ; Y Button: Open Ring Box from anywhere
    LDA.b $F4 : BIT.b #$40 : BEQ .no_y_rings
      JSR Menu_CheckRingsUnlocked : BCC .no_y_rings
      JSR Menu_DeleteCursor
      JSR Menu_DrawRingBox
      STZ.w $020B
      LDA.b #!MENU_STATE_RING_BOX : STA.w $0200 ; Ring Box
      SEC : RTS ; Return Carry Set
    .no_y_rings
endif

  CLC : RTS ; Return Carry Clear
}


Menu_ItemScreen:
{
  SEP #$30
  JSR Menu_CheckHScroll
  SEP #$30
  LDA.w $0200 : CMP.b #!MENU_STATE_ITEM_SCREEN : BEQ .active
  JMP .exit                           ; no cursor/equipment edits after a turn/close
.active
  INC $0207
  JSL Menu_Bindings_Input              ; A/Y bind Y, X binds X; B/Start close above
  LDA.w $0202 : BNE .have_item
  LDA.b $F4 : AND.b #$03 : BEQ .do_no_input
  AND.b #$01 : BNE .empty_turn
  LDA.b #$FF
.empty_turn
  JSR Menu_Page3_Turn
  JMP .exit
.have_item
  LDA.w $0202 : BEQ .do_no_input
    ; Scroll through joypad 1 inputs
    ASL : TAY : LDA.b $F4
    LSR : BCS .move_right
    LSR : BCS .move_left
    LSR : BCS .move_down
    LSR : BCS .move_up
      JSR Menu_CheckForSpecialMenus
      BCS .exit ; Skip drawing cursor if submenu opened
  .do_no_input
  BRA .no_inputs

  .move_right
  LDA.b #$01 : JSR Menu_CustomGridTryPageTurn : BCC .right_in_row
  JMP .exit
.right_in_row
  JSR Menu_DeleteCursor
  JSR Menu_FindNextItem
  BRA .draw_cursor

  .move_left
  LDA.b #$FF : JSR Menu_CustomGridTryPageTurn : BCC .left_in_row
  JMP .exit
.left_in_row
  JSR Menu_DeleteCursor
  JSR Menu_FindPrevItem
  BRA .draw_cursor

  .move_down
  JSR Menu_DeleteCursor
  JSR Menu_FindNextDownItem
  BRA .draw_cursor

  .move_up
  JSR Menu_DeleteCursor
  JSR Menu_FindNextUpItem
  BRA .draw_cursor

  .draw_cursor
  JSR Menu_PortalRod_CellToItem ; a move that ends on cell $13 = Portal Rod
  LDA.b #$20 : STA.w $012F ; cursor move sound effect

  .no_inputs
  SEP #$30
  ; Masks are on page 3, not in the grid: no grid cursor while one is the
  ; Y item. The name bar still shows it.
  LDA.w $0202 : JSR Menu_Page3_IsMaskItem : BCS .no_grid_cursor
  LDA.w $0202 : ASL : TAY
  REP #$10
  LDX.w Menu_ItemCursorPositions-2, Y
  JSR Menu_DrawCursor
  .no_grid_cursor
  JSL Menu_Bindings_DrawMarkers

  JSR Menu_DrawItemName
  SEP #$20
  .exit
  LDA.b #$22 : STA.w $0116
  LDA.b #$01 : STA.b $17

  RTS
}

; =========================================================
; 05 MENU SCROLL TO

Menu_ScrollTo:
{
  SEP #$20
  JSR Menu_ScrollHorizontal : BCC .not_done
    JSR Menu_Quest_Init
    JSR Menu_RefreshQuestScreen
    INC.w $0200
  .not_done
  RTS
}

; =========================================================
; 06 MENU STATS SCREEN

incsrc "menu_scroll.asm"

Menu_StatsScreen:
{
  JMP Menu_QuestScreen
}

; =========================================================
; 07 MENU SCROLL FROM

Menu_ScrollFrom:
{
  JSR Menu_ScrollHorizontal : BCC .not_done
    JSR Menu_RefreshInventoryScreen
    JMP Menu_InitItemScreen
  .not_done
  SEP #$20               ; Restore 8-bit A if scroll not done
  RTS
}

; =========================================================
; 08 MENU SCROLL UP

Menu_ScrollUp:
{
  SEP #$10
  REP #$20

  LDX.w MenuScrollLevelV
  LDA.w Menu_Scroll, X
  STA.b $EA : BNE .notDoneScrolling
    STZ.b $E4
    LDA.w #!MENU_STATE_EXIT : STA.w $0200
    RTS

  .notDoneScrolling
  DEX : DEX : STX.w MenuScrollLevelV
  RTS
}

; =========================================================
; CHECK BOTTLE

Menu_CheckBottle:
{
  LDA.w $0202 : CMP.b #$06 : BNE .not_first
    LDA.b #$0001 : JMP .prepare_bottle
  .not_first

  LDA.w $0202 : CMP.b #!MENU_STATE_MAGIC_BAG : BNE .not_second
    LDA.b #$0002 : JMP .prepare_bottle
  .not_second

  LDA.w $0202 : CMP.b #$12 : BNE .not_third
    LDA.b #$0003 : JMP .prepare_bottle
  .not_third

  LDA.w $0202 : CMP.b #$18 : BNE .not_any
    LDA.b #$0004
  .prepare_bottle
  STA.l BottleIndex
  .not_any
  RTS
}

; =========================================================
; 0A MENU EXIT

Menu_Exit:
{
  JSL Menu_Bindings_Close              ; before the bottle and $0303 reads
  JSL LinkState_ResetMaskAnimated
  JSR Menu_CheckBottle
  REP #$20

  ; reset submodule
  STZ $0200

  ; go back to the submodule we came from
  LDA.w $010C : STA.b $10

  ; Check H-Scroll ($E4) to see if we are on the Quest Screen
  ; If $E4 is not 0, we are likely on the Quest Screen (256)
  ; In that case, skip item selection.
  LDA.b $E4 : BNE .quest_screen_exit

  ; set $0303 by using $0202 to index table on exit
  ; set $0304 (8-bit only) to prevent item + 1 animation exploits without clobbering $0305
  SEP #$20
  LDX $0202
  LDA.w Menu_ItemIndex, X : STA $0303 : STA.w $0304
  REP #$20

  .quest_screen_exit

  LDX.b #$3E
  .loop
    LDA.l $7EC300, X
    STA.l $7EC500, X
    DEX : DEX
  BPL .loop

  INC.b $15
  INC.b $16

  SEP #$20 ; Restore M=8 before return (REP #$20 at line 432 set M=16)
  JSL SwordSlots_ExitReload            ; heavy/story swap made in Equipment
  JSL Supply_ProcessPendingExitAction
  JSL MenuMapTravel_ExitAction       ; Map request from the Map page
  ; Clear shared menu cursor ($020B): vanilla LinkItem_FireAndIceRod ($07:9F03)
  ; tests LDA $020B : BNE .exit and blocks both rods if Equipment/Quest/Map left it nonzero.
  STZ.w $020B
  RTS
}

; =========================================================
; REFRESH SCREENS
; =========================================================

Menu_RefreshQuestScreen:
{
  JMP Menu_Quest_Draw
}

Menu_RefreshInventoryScreen:
{
  JSR Menu_DrawBackground
  JSR DrawYItems
  JSR Menu_DrawSelect
  JSR Menu_DrawItemName

  ; Palette restore if needed (mimicking Menu_UploadLeft)
  REP #$30
  LDX.w #$3C              ; CGRAM colors 1..31, starting at $7EC502
  .loop
    LDA.l Menu_Palette, X
    STA.l $7EC502, X
    DEX : DEX
  BPL .loop
  SEP #$30

  RTS
}

; =========================================================
; 0B MENU COPY TO RIGHT

Menu_InitiateScrollDown:
{
  JSL Menu_Bindings_Close              ; RebuildHUD_long reads $0202
  REP #$20

  ; Clear out the whole buffer.
  LDX.b #$FE ; $1700-17FF

  .loop
    LDA.w #$387F
    STA.w $1000, X : STA.w $1100, X
    STA.w $1200, X : STA.w $1300, X
    STA.w $1400, X : STA.w $1500, X
    STA.w $1600, X : STA.w $1700, X
    DEX : DEX : BNE .loop

  ; TODO: The BPL wasn't working so figure out why and
  ; fix it instead of doing this abomination.
  STA.w $1000 : STA.w $1100
  STA.w $1200 : STA.w $1300
  STA.w $1400 : STA.w $1500
  STA.w $1600 : STA.w $1700

  SEP #$20

  JSL RebuildHUD_long

  ; Draw one frame of the clock so it doesn't just
  ; pop in when scrolling down.
  JSL DrawClockToHudLong

  ; The whole HUD fits on 4 rows so I'm only going to
  ; copy 4 here. Also we start 2 in because thats the
  ; left we need to go.

  LDX.b #$3A
  .loop1
    LDA $7EC702, X : STA $1082, X
  DEX : BNE .loop1

  LDX.b #$3A
  .loop2
    LDA $7EC742, X : STA $10C2, X
  DEX : BNE .loop2

  LDX.b #$3A
  .loop3
    LDA $7EC782, X : STA $1102, X
  DEX : BNE .loop3

  LDX.b #$3A
  .loop4
    LDA $7EC7C2, X : STA $1142, X
  DEX : BNE .loop4

  ; Bottom row 26 (rupees cols 2-6, keys cols 28-29, 12h clock cols 13-18) so
  ; the closing scroll shows them before HUD_NMIUpload takes over again.
  LDX.b #$09
  .loop_rupees
    LDA.l HudCornerBuffer, X : STA $1684, X
  DEX : BPL .loop_rupees
  LDX.b #$03
  .loop_keys
    LDA.l HudCornerBuffer+$0A, X : STA $16B8, X
  DEX : BPL .loop_keys
  LDX.b #$0B
  .loop_clock
    LDA.l HudClockBuffer, X : STA $169A, X
  DEX : BPL .loop_clock

  ; $17 = 1 ($0116 = $24) uploads the entire 2 KiB HUD tilemap (rows 0-4 + row 26),
  ; so clear RebuildHUD_long's redundant $16 DMA and re-arm mounted Epona carrots.
  STZ.b $16
if defined("ENABLE_HORSE_FORM")
if !ENABLE_HORSE_FORM == 1
  LDA.l Horse_HudState : BPL +
    LDA.b #$8F : STA.l Horse_HudState
  +
endif
endif
  LDA.b #$24 : STA.w $0116
  LDA.b #$01 : STA.b $17
  LDA.b #!MENU_STATE_SCROLL_UP : STA.w $0200
  LDA.b #$12 : STA.w $012F ; play menu exit sound effect

  RTS
}

; =========================================================
; SUBMENU GRID NAVIGATION
; Inputs:
;   X = Address of Cursor Position Table
;   Y = Max Index (Exclusive)
; Uses:
;   $00-$01 (Scratch for table pointer)
;   $020B   (Cursor Index)
; =========================================================

Menu_HandleGridNavigation:
{
  STX $00              ; Save Table Pointer (16-bit, callers set REP #$10)
  SEP #$30             ; 8-bit A and X/Y for navigation

  TYA                  ; Max Index to A (low byte of Y)
  PHA                  ; Save Max

  LDA.b $F4
  LSR : BCS .move_right
  LSR : BCS .move_left
  LSR : BCS .move_down
  LSR : BCS .move_up
  PLA                  ; Clean stack
  CLC : RTS

  .move_up
  .move_right
    JSR .delete_cursor
    PLA                ; Get Max
    STA $02            ; Store Max
    INC.w $020B
    LDA.w $020B : CMP $02 : BCC .done
      STZ.w $020B      ; Wrap to 0
    BRA .done

  .move_down
  .move_left
    JSR .delete_cursor
    PLA                ; Get Max
    STA $02            ; Store Max
    LDA.w $020B : BEQ .wrap_to_max
      DEC.w $020B
      BRA .done
    .wrap_to_max
      ; Wrap from 0 to max-1
      LDA $02 : DEC : STA.w $020B
    BRA .done

  .delete_cursor
    REP #$30
    LDA.w $020B : ASL : TAY
    LDA ($00), Y : TAX
    JSR Menu_DeleteCursor_AltEntry  ; This does SEP #$30 internally
    RTS

  .done
    SEC : RTS
}

; =========================================================
; 0C MENU MAGIC BAG

Menu_MagicBag:
{
  JSR Menu_DrawMagicBag
  JSR Menu_DrawMagicItems
  SEP #$20             ; 8-bit A

  INC $0207

  REP #$10             ; 16-bit X/Y for pointer load
  LDX.w #Menu_MagicBagCursorPositions
  LDY.w #$0006
  JSR Menu_HandleGridNavigation

  JSR DrawCollectibleNamesAndCount
  LDA.w $020B
  ASL : TAY
  REP #$10
  LDX.w Menu_MagicBagCursorPositions, Y
  JSR Menu_DrawCursor
  JSR MagicBag_ConsumeItem
  JSR Submenu_Return
  SEP #$20                     ; Ensure 8-bit A mode

  ; Trigger VRAM tilemap upload
  LDA.b #$22 : STA.w $0116
  LDA.b #$01 : STA.b $17
  RTS
}

Menu_MagicBagCursorPositions:
  dw menu_offset(8,6)   ; banana
  dw menu_offset(8,10)  ; pineapple
  dw menu_offset(8,14)  ; goron rock meat
  dw menu_offset(12,6)  ; seashells
  dw menu_offset(12,10) ; honeycombs
  dw menu_offset(12,14) ; deku sticks

MagicBag_ConsumeItem:
{
    ; Check for A button press
    LDA.b $F6 : BIT.b #$80 : BEQ .exit

    REP #$30
    ; Calculate SRAM address for current item (4 bytes per entry)
    LDA.w $020B : AND.w #$00FF : CMP.w #$0006 : BCS .invalid_cursor
    ASL #2 : TAX
    LDA.l .sram_addresses, X : STA $00
    LDA.l .sram_addresses+2, X : STA $02
    SEP #$30

    ; Handle Consumption
    PHB : LDA $02 : PHA : PLB
    LDA ($00) : BEQ .error_dbr

    ; Call Handler
    JSL Link_ConsumeMagicBagItem
    BCC .failed_use_dbr

    ; Check if handler queued a deferred action for menu exit (A=1)
    CMP.b #$01 : BEQ .deferred_use

    ; Success -> Decrement
    LDA ($00) : DEC A : STA ($00)
    PLB

    ; Sound: crisp heart/restore chime (SFX3.$0B; replaces partial heart-container $35)
    LDA.b #$0B : STA.w $012F
    BRA .exit

.deferred_use
    PLB
    ; Subtle confirm tick (SFX3.$20)
    LDA.b #$20 : STA.w $012F
    ; Trigger menu scroll up to return to gameplay
    LDA.b #!MENU_STATE_SCROLL_UP : STA.w $0200
    BRA .exit

.failed_use_dbr
.error_dbr
    PLB                        ; Restore data bank (was pushed at line 597)
    BRA .error
.invalid_cursor
    SEP #$30
.error
    ; Error Sound
    LDA.b #$3C : STA.w $012E
    BRA .exit

.exit
    RTS

.sram_addresses
    dd Bananas
    dd Pineapples
    dd RockMeat
    dd Seashells
    dd Honeycomb
    dd DekuSticks
}

; =========================================================
; 0D MENU SONG MENU

; Six-song navigation lists learned songs only (Ocarina_SongLearned_Long:
; SongBits when active, else the legacy count). Songs can be learned out of
; order (Soaring after D1, decisions.org 2026-11-23), so the cursor skips
; unlearned songs. Right/Up advances to the next learned song and wraps;
; Left/Down stops at the lowest learned song. No learned song: no cursor,
; direction input ignored.
Menu_SongMenu:
{
  REP #$30
  JSR Menu_DrawMusicNotes
  SEP #$30

  ; A = CurrentSong if learned, else the lowest learned song, else 0.
  JSL Ocarina_ValidSong_Long
  CMP.b #$00 : BNE .songs_available
    STZ.w CurrentSong
    JSR Menu_DrawItemName
    SEP #$30
    BRA .input_done
  .songs_available
  STA.w CurrentSong

  LDA.b $F4 : AND.b #$0F : BEQ .draw
    PHA
    LDA.w CurrentSong : ASL : TAY
    REP #$30
    LDX.w Menu_SongIconCursorPositions-2, Y
    JSR Menu_DeleteCursor_AltEntry ; returns with SEP #$30
    PLA
    LSR : BCS .next ; Right
    LSR : BCS .prev ; Left
    LSR : BCS .prev ; Down
    ; Up
    .next
    ; CurrentSong is learned, so the scan always ends (at worst on itself).
    LDA.w CurrentSong
    .next_scan
      INC : CMP.b #$07 : BCC .next_check
        LDA.b #$01 ; wrap to song 1
      .next_check
      JSL Ocarina_SongLearned_Long : BCC .next_scan
    STA.w CurrentSong
    BRA .draw
    .prev
    LDA.w CurrentSong
    .prev_scan
      DEC : BEQ .draw ; no lower learned song: stay
      JSL Ocarina_SongLearned_Long : BCC .prev_scan
    STA.w CurrentSong

  .draw
  JSR Menu_DrawItemName
  SEP #$30
  LDA.w CurrentSong : ASL : TAY
  REP #$10
  LDX.w Menu_SongIconCursorPositions-2, Y
  JSR Menu_DrawCursor

  .input_done
  SEP #$30
  JSL UpdateFluteSong_Long ; save the bounded selection in this file
  SEP #$20
  JSR Submenu_Return
  SEP #$20

  LDA.b #$22 : STA.w $0116
  LDA.b #$01 : STA.b $17

  RTS
}
Menu_SongIconCursorPositions:
  dw menu_offset(8,2),menu_offset(8,5),menu_offset(8,8)
  dw menu_offset(8,12),menu_offset(8,15),menu_offset(8,18)

; =========================================================
; 09 SELECT CONTEXT HELP POPUP (all 4 pages)

if !MENU_DROP_RING_BOX == 1
Menu_HelpPopup:
{
  SEP #$30
  ; Start closes the entire menu cleanly.
  LDA.b $F4 : BIT.b #$10 : BEQ .no_start
    LDA.b #!MENU_STATE_INIT_SCROLL_DOWN : STA.w $0200
    RTS
  .no_start
  ; Select ($20) or B ($80) dismisses help and redraws the underlying page.
  LDA.b $F4 : BIT.b #$A0 : BEQ .stay
    LDA.b #$12 : STA.w $012F
    LDA.b $E5 : BNE .right_page
      JSR Menu_RefreshInventoryScreen
      LDA.b #$22 : STA.w $0116
      LDA.b #$01 : STA.b $17
      LDA.b #!MENU_STATE_ITEM_SCREEN : STA.w $0200
      RTS
    .right_page
    LDA.w MenuScrollLevelH : AND.b #$FE
    CMP.b #$20 : BEQ .redraw_equip
    CMP.b #$40 : BEQ .redraw_map
      JSR Menu_Quest_Draw
      BRA .right_done
    .redraw_equip
      JSR Menu_Equipment_Draw
      BRA .right_done
    .redraw_map
      JSR MenuMapTravel_Draw
    .right_done
    SEP #$30
    LDA.b #$23 : STA.w $0116
    LDA.b #$01 : STA.b $17
    LDA.b #!MENU_STATE_STATS_SCREEN : STA.w $0200
    RTS
  .stay
  RTS
}
endif

; =========================================================
; 11 MAP & SPOILS DETAIL / USE POPUP

Menu_SpoilPopup:
{
  SEP #$30
  ; Start closes the entire menu cleanly.
  LDA.b $F4 : BIT.b #$10 : BEQ .no_start
    LDA.b #!MENU_STATE_INIT_SCROLL_DOWN : STA.w $0200
    RTS
  .no_start
  ; B cancels back to Map & Spoils.
  LDA.b $F4 : BIT.b #$80 : BEQ .no_b
    LDA.b #$12 : STA.w $012F
    BRA .close_popup
  .no_b
  ; A on a usable spoil consumes via MagicBag_ConsumeItem and closes popup.
  LDA.b $F6 : BIT.b #$80 : BEQ .stay
  LDA.w $020B : DEC : CMP.b #$06 : BCS .stay
  JSL MenuSpoil_IsUsable_Long : BCC .stay
  LDA.w $020B : PHA
  DEC : STA.w $020B
  JSR MagicBag_ConsumeItem
  SEP #$30
  PLA : STA.w $020B
  ; Deferred uses (Honeycomb / Deku Stick) already set $0200 = SCROLL_UP.
  LDA.w $0200 : CMP.b #!MENU_STATE_SPOIL_POPUP : BNE .stay
.close_popup
  JSR MenuMapTravel_Draw
  SEP #$30
  LDA.b #$23 : STA.w $0116
  LDA.b #$01 : STA.b $17
  LDA.b #!MENU_STATE_STATS_SCREEN : STA.w $0200
.stay
  RTS
}

; =========================================================
; 09 MENU RING BOX

if !MENU_DROP_RING_BOX == 0
Menu_RingBox:
{
  JSR Menu_DrawRingBox
  JSR Menu_DrawMagicRingsInBox
  JSR Menu_DrawRingBoxPrompt
  SEP #$20             ; 8-bit A
  INC $0207

  REP #$10             ; 16-bit X/Y for pointer load
  LDX.w #Menu_RingIconCursorPositions
  LDY.w #$0006
  JSR Menu_HandleGridNavigation

  JSR DrawMagicRingNames
  LDA.w $020B : ASL : TAY
  REP #$10
  LDX.w Menu_RingIconCursorPositions, Y
  JSR Menu_DrawCursor
  JSR RingMenu_Controls
  SEP #$20

  LDA.b #$22 : STA.w $0116
  LDA.b #$01 : STA.b $17

  RTS
}

Menu_RingIconCursorPositions:
  dw menu_offset(8,6)
  dw menu_offset(8,10)
  dw menu_offset(8,14)
  dw menu_offset(12,6)
  dw menu_offset(12,10)
  dw menu_offset(12,14)
endif

RingMenu_StoreRingToSlotStack:
{
  ; One ring (decisions.org 2026-09-28): the new ring replaces the worn one.
  STA.l RingSlot1
  RTS
}

if !MENU_DROP_RING_BOX == 0
RingMenu_Controls:
{
  ; Load the current ring selected (0-5) into A
  REP #$30
  LDA.w $020B
  AND.w #$00FF
  SEP #$30
  ; Set the current ring to the cursor position
  TAY                     ; Transfer A to Y for indexing
  LDA.b $F6 : BIT.b #$80 : BEQ .no_a  ; A button: Select ring
    LDA .rings, Y         ; Load the ring bitmask
    AND.l MAGICRINGS      ; Check if the ring is owned
    BEQ .no_a             ; If not, skip setting the ring
      INY #2
      TYA                 ; Transfer Y to A
      JSR RingMenu_StoreRingToSlotStack
      LDA.b #$20 : STA.w $012F  ; Play subtle equip tick (SFX3.$20)
  .no_a

  ; Y button: Close ring menu, return to previous screen
  LDA.b $F4 : BIT.b #$40 : BEQ .no_y
    LDA.b #$12 : STA.w $012F  ; Play close sound
    LDA.b #!MENU_STATE_SUBMENU_RETURN : STA.w $0200
    RTS
  .no_y

  ; X button: Open Journal from ring menu
  LDA.b $F6 : BIT.b #$40 : BEQ .no_x
    JSR Menu_CheckJournalUnlocked : BCC .no_x
    LDA.b #!MENU_STATE_JOURNAL : STA.w $0200
    REP #$20
    LDA.w #$0000 : STA.l JournalState
    JSL Menu_DrawJournal
    SEP #$30
    RTS
  .no_x

  ; Start button: Close the entire menu
  LDA.b $F4 : BIT.b #$10 : BEQ .no_start
    LDA.b #!MENU_STATE_SCROLL_UP : STA.w $0200
  .no_start
  RTS

  .rings
    db $20, $10, $08, $04, $02, $01
}
endif

Menu_Journal:
{
  SEP #$30
  ; B ($F4 bit 7) exits back to the calling pause menu page; Start ($F4 bit 4) closes menu.
  LDA.b $F4 : BIT.b #$80 : BNE .return_pressed
  BIT.b #$10 : BNE .close_menu

  JSL Journal_Handler
  BRA .continue

  .close_menu
    REP #$20
    LDA.w #$FF12 : STA.b $EA            ; restore pause-menu BG3 vertical scroll
    SEP #$30
    LDA.b #!MENU_STATE_INIT_SCROLL_DOWN : STA.w $0200
    RTS

  .return_pressed
    REP #$20
    LDA.w #$FF12 : STA.b $EA            ; restore pause-menu BG3 vertical scroll
    SEP #$30
    LDA.b #$12 : STA.w $012F            ; Play menu close sound
    ; Check which side we came from using $E5 (high byte of $E4)
    ; $E4 = $0000 for left (Items), $0100 for right (Quest/Equipment/Map)
    LDA.b $E5 : BNE .return_to_right
      LDA.b #!MENU_STATE_SUBMENU_RETURN : STA.w $0200
      BRA .continue
    .return_to_right
      JSR Menu_Page3_JournalReturn      ; Quest ($00), Equipment ($20), or Map ($40)
      SEP #$30
      LDA.b #!MENU_STATE_STATS_SCREEN : STA.w $0200

  .continue
  SEP #$30
  LDA.b $E5 : BNE .quest_side
    LDA.b #$22 : BRA .set_vram          ; Left side (inventory)
  .quest_side
    LDA.b #$23                          ; Right side (Quest / Equipment / Map)
  .set_vram
  STA.w $0116
  LDA.b #$01 : STA.b $17
  RTS
}

Menu_SubmenuReturn:
{
  STZ.w $0116 ; Clear VRAM flag to prevent partial upload
  JSR Menu_RefreshInventoryScreen
  LDA.b #$22 : STA.w $0116
  LDA.b #$01 : STA.b $17 : STA.b $15
  LDA.b #!MENU_STATE_ITEM_SCREEN : STA.w $0200 ; Set state to Item Screen
  RTS
}

Submenu_Return:
{
  ; Return to the item menu if they press B or A
  LDA.b $F4 : BIT.b #$80 : BNE .return
  LDA.b $F6 : BIT.b #$80 : BEQ +
.return
    LDA.b #!MENU_STATE_SUBMENU_RETURN : STA.w $0200
  +

  ; Close the menu if the player presses start
  LDA.b $F4 : BIT.b #$10 : BEQ +
    LDA.b #!MENU_STATE_SCROLL_UP : STA.w $0200
  +
  RTS
}

; =========================================================
; LOCKED SUBMENU CHECKS (menu-hide-rings-journal-early)
; Both preserve A, X, Y and the M/X widths. Result in carry.

; Ring Box: unlocked once any ring is owned (appraised).
; Out: C set = unlocked. Reads MAGICRINGS ($7EF3A2) bits 0-5.
Menu_CheckRingsUnlocked:
{
  PHP
  SEP #$20
  PHA
  LDA.l MAGICRINGS : AND.b #$3F
if defined("EXTRA_MASKS_DEFINED")
  ORA.l MAGICRINGS_EX
endif
  CMP.b #$01 ; C = any ring bit set
  PLA                                         ; keeps C
  BCS .unlocked
    PLP : CLC : RTS
  .unlocked
  PLP : SEC : RTS
}

; Journal / Quest Book: always unlocked as the player's live SRAM progress logbook.
; Out: C set = unlocked. Preserves A, X, Y and M/X widths.
Menu_CheckJournalUnlocked:
{
  SEC : RTS
}

menu_frame: incbin "tilemaps/menu_frame.tilemap"
; quest_icons (128 bytes) lives in bank $2E after menu_journal.asm: bank $2D is full.
incsrc "menu_map_names.asm"
  incsrc "menu_quest.asm"
  incsrc "menu_page3.asm" ; end of bank $2D, after the map names
  ; menu_item_bindings.asm is in bank $2B (Items/all_items.asm): bank $2D is
  ; full. Long wrappers for the two $2D routines it calls; DBR stays $2D.
  Menu_RefreshInventoryScreen_Long:
    JSR Menu_RefreshInventoryScreen : RTL
  Menu_DrawBackground_Long:
    JSR Menu_DrawBackground : RTL
  Menu_Page3_IsMaskItem_Long:
    JSR Menu_Page3_IsMaskItem : RTL
  ; Long wrappers for Menu/menu_cursor_flow.asm (bank $2B); DBR stays $2D.
  Menu_Quest_Init_Long:
    JSR Menu_Quest_Init : RTL
  Menu_Quest_Draw_Long:
    JSR Menu_Quest_Draw : RTL
  Menu_Equipment_Init_Long:
    JSR Menu_Equipment_Init : RTL
  Menu_Equipment_Draw_Long:
    JSR Menu_Equipment_Draw : RTL
  MenuMapTravel_Draw_Long:
    JSR MenuMapTravel_Draw : RTL
  Menu_Equipment_Owned_Long:
    JSR Menu_Equipment_Owned : RTL
  DrawMenuItem_Long:
    JSR DrawMenuItem : RTL
  Menu_Equipment_Cursor_Long:
    JSR Menu_Equipment_Cursor : RTL
  Menu_Quest_Number3_Long:
    JSR Menu_Quest_Number3 : RTL
  Menu_OracleTreasureOwned_Long:
    JSR Menu_OracleTreasureOwned : RTL
%log_end("Menu/menu.asm", !LOG_MENU)
incsrc "menu_hud.asm"
%log_end("Menu/menu_hud.asm", !LOG_MENU)
incsrc "menu_journal.asm"
%log_end("Menu/menu_journal.asm", !LOG_MENU)
; Read with LDA.l from Menu_DrawQuestIcons (bank $2D).
quest_icons: incbin "tilemaps/quest_icons.tilemap"
; Read with LDA.l from Menu_UploadLeft and the palette restore (bank $2D).
Menu_Palette:
  dw hexto555($814f16)
  dw hexto555($552903)
  dw hexto555($000000)
  dw hexto555($000000) ; transparent
  dw hexto555($d51d00)
  dw hexto555($f9f9f9)
  dw hexto555($000000)
  dw hexto555($000000) ; transparent
  dw hexto555($d0a050)
  dw hexto555($f9f9f9)
  dw hexto555($000000)
  dw hexto555($000000) ; transparent
  dw hexto555($5987e0)
  dw hexto555($f9f9f9)
  dw hexto555($000000)
  dw hexto555($000000) ; transparent
  dw hexto555($7b7b83)
  dw hexto555($bbbbbb)
  dw hexto555($000000)
  dw hexto555($000000) ; transparent
  ; Existing gold artwork keeps its original palette5 colors.
  dw hexto555($a58100)
  dw hexto555($dfb93f)
  dw hexto555($000000)
  dw hexto555($000000) ; transparent
  ; Frame palette6 is preserved exactly (brown outline, dark blue fill).
  dw hexto555($814f16)
  dw hexto555($013e6e)
  dw hexto555($000000)
  dw hexto555($000000) ; transparent
  dw hexto555($15cd34)
  dw hexto555($f9f9f9)
  dw hexto555($000000)
assert pc()-Menu_Palette == 31*2, "Items palette must fit CGRAM colors 1..31"
; Core/act3_dialogue_pack.asm owns $2E9E00-$2EA7FF (Act III Story & Peacetime Dialogue Pack);
; Manhandla/Impa/Business Scrub own $2EA800-$2EAFFF, D7 Farore $2EB000-$2EB3FF,
; D8 code $2EB800-$2EBFFF; its stage 2/3 graphics start at $2EC000.
assert pc() <= $2E9E00, "Menu bank $2E reached Act3Dialogue ($2E9E00)"
