; =========================================================
; Pause Menu V2 Flow Helpers & Full-Screen Journal / Quest Book Submenu (Bank $2E)
; =========================================================
; Replaces the deferred static 3x2 KiB Journal tilemaps (journal_{begin,mid,end}.bin)
; with:
;   1. Bank $2E V2 Quest & Map & Spoils navigation/draw/flow helpers (keeping
;      Bank $2B delta = 0 B!).
;   2. Full-screen 32x28 BG3 Journal / Quest Book Submenu (!MENU_STATE_JOURNAL = $0E)
;      inspired by Dungeon Map & Zarby's Bestiary, with 3 live SRAM-driven tabs:
;        Tab 0: STORY  (12 main progression milestones, 8 visible rows, scrollable)
;        Tab 1: QUESTS (18 side quests & collections, 8 visible rows, scrollable)
;        Tab 2: TRADE  (featured active 2bpp trade card + 10-step scrollable chain)
;      Zero Dungeon Map hijack; zero mid-frame forced blank ($2100); uses q297
;      VBlank-safe $17=1 / $0710=1 single 2 KB DMA path with $EA=$0000 in Journal
;      and exact $EA=$FF12 restore on B / Start exit.
;
; Bank $2E mirrors low WRAM ($0000-$1FFF), so $1000-$17FF tilemap accesses work
; cleanly under both DBR=$2D and DBR=$2E.
; =========================================================

; ---------------------------------------------------------
; Part 1: Bank $2E Pause Menu Flow V2 Helpers (0 B Bank $2B delta)
; ---------------------------------------------------------

; Replaces MenuFlow_UploadRight in Menu_UploadRight (DBR = $2D).
; Keeps DBR=$2D for Bank $2D _Long wrappers; reads Bank $2E tables .l.
MenuFlow_UploadRightV2_Long:
{
  SEP #$30
  LDA.b #$00
  STA.l MenuFlow_CrossRow
  LDA.l MenuMapTravel_Pending : CMP.b #$03 : BEQ .map
  LDA.l MenuFlow_LastPage
  CMP.b #$01 : BEQ .quest
  CMP.b #$02 : BEQ .equip
  CMP.b #$03 : BEQ .map
.items_left
  REP #$20
  STZ.b $E4
  SEP #$20
  JSL Menu_Quest_Draw_Long
  SEP #$30
  RTL
.quest
  STZ.w MenuScrollLevelH
  REP #$20
  LDA.w #$0100 : STA.b $E4
  SEP #$20
  JSL Menu_Quest_Init_Long
  JSL Menu_Quest_Draw_Long
  SEP #$30
  RTL
.equip
  LDA.b #$20 : STA.w MenuScrollLevelH
  REP #$20
  LDA.w #$0100 : STA.b $E4
  SEP #$20
  JSL Menu_Equipment_Init_Long
  JSL Menu_Equipment_Draw_Long
  SEP #$30
  RTL
.map
  LDA.b #$40 : STA.w MenuScrollLevelH
  REP #$20
  LDA.w #$0100 : STA.b $E4
  SEP #$20
  JSL MenuMapV2_Init_Long
  JSL MenuMapTravel_Draw_Long
  SEP #$30
  RTL
}

; Replaces MenuFlow_Frame in Menu_Page3_StatsScreen (DBR = $2D).
; Records MenuFlow_LastPage (1=Quest, 2=Equipment, 3=Map) and Equipment/Map
; cursors (Map cells 0..11 -> MenuFlow_MapCursor 1..12).
MenuFlow_FrameV2_Long:
{
  SEP #$30
  LDA.w MenuScrollLevelH : AND.b #$FE
  CMP.b #$20 : BEQ .equip
  CMP.b #$40 : BEQ .map
  LDA.b #$01 : STA.l MenuFlow_LastPage
  RTL
.map
  LDA.b #$03 : STA.l MenuFlow_LastPage
  LDA.w $020B : CMP.b #$0C : BCS .done
  INC : STA.l MenuFlow_MapCursor
  RTL
.equip
  LDA.b #$02 : STA.l MenuFlow_LastPage
  LDA.w $020B : CMP.b #$1D : BCS .done
  INC : STA.l MenuFlow_EquipCursor
.done
  RTL
}

; Replaces MenuFlow_RecordTurn in MenuMapTravel_Turn (DBR = $2D).
; Preserves A, X, Y. Records source row ordinal for D-pad page-edge crossing.
MenuFlow_RecordTurnV2_Long:
{
  PHA : PHX : PHY
  CMP.b #$01 : BEQ +
  LDA.b #$1F
  BRA ++
+
  LDA.b #$00
++
  STA.l MenuFlow_CrossDir
  LDA.b $F6 : AND.b #$30 : BNE .clear   ; L/R: no row to keep
  LDA.w $0200 : CMP.b #$04 : BEQ .items
  LDA.w MenuScrollLevelH : CMP.b #$40 : BEQ .map
  CMP.b #$20 : BEQ .equip
  ; Quest: cell 7 (Trade at row 10) = top row (0); cells 0..6 (Songs/Journal) = bottom (3)
  LDA.w $020B : CMP.b #$07 : BEQ .top_row
  CMP.b #$07 : BCS .done
  LDA.b #$03 : BRA .store
.equip
  LDX.w $020B : CPX.b #$1D : BCS .clear
  LDA.l Menu_Equipment_Rows,X : TAX
  LDA.l MenuFlow_EquipOrd,X
  BRA .store
.map
  LDA.w $020B : BEQ .top_row            ; 0 = Map
  CMP.b #$0B : BEQ .top_row             ; 11 = Journal
  CMP.b #$0A : BEQ .bot_row             ; 10 = Trade
  CMP.b #$07 : BCS .top_row             ; 7..9 = Dungeon icons
.bot_row
  LDA.b #$03 : BRA .store               ; 1..6 = Spoils, 10 = Trade
.top_row
  LDA.b #$00 : BRA .store
.items
  LDX.b #$1B
.find
  LDA.l Menu_CustomGridItems,X : CMP.w $0202 : BEQ .found
  DEX : BPL .find
.clear
  LDA.b #$00 : STA.l MenuFlow_CrossRow
  BRA .done
.found
  TXA : LDX.b #$00
.div
  CMP.b #$07 : BCC .row
  SBC.b #$07 : INX : BRA .div
.row
  TXA
.store
  INC : STA.l MenuFlow_CrossRow
.done
  PLY : PLX : PLA
  RTL
}

; ---------------------------------------------------------
; Part 2: Quest Screen V2 (Songs 0..5 + Journal 6 + Trade 7)
; ---------------------------------------------------------
; Quest interactive cells ($020B):
;   0..5 = 6 Ocarina Songs (Row 21, cols 6,9,12,15,18,21)
;   6    = Journal / Quest Book (Row 21, col 24 — ALWAYS available)
;   7    = Active Trading Quest item (Row 10, col 12 — when TradingQuestStep in $01..$0A)

; Out: C set = Trade slot (cell 7) active. M=8, preserves X/Y.
QuestMenu_IsTradeActive_Near:
{
if !DISABLE_ITEMS == 0
  PHX : PHY
  JSL TradingQuest_IsActive_Long
  PLY : PLX
  RTS
else
  CLC : RTS
endif
}

; In: X = slot 0..5. Out: C set = song in slot X learned. M/X=8, preserves X/Y.
QuestMenu_SongSlotOwned_Near:
{
  LDA.l Menu_SongOrder, X
  JSL Ocarina_SongLearned_Long
  RTS
}

; Called by Menu_Quest_Init (DBR = $2D). Out: $020B set (0..7), M/X=8.
QuestMenu_Init_Long:
{
  SEP #$30
  JSL UpdateFluteSong_Long
  SEP #$30
  LDA.l MenuFlow_CrossRow : BEQ .memory
  CMP.b #$03 : BCS .bot_cross
    ; Crossed from top half: prefer active Trade (7) if active
    JSR QuestMenu_IsTradeActive_Near : BCC .bot_cross
    LDX.b #$07 : BRA .set
.bot_cross
  LDA.l MenuFlow_CrossDir : BNE .from_right
    ; Entered from left (Equipment -> Quest): first learned song, else Journal (6)
    LDX.b #$00
  .scan_up
    JSR QuestMenu_SongSlotOwned_Near : BCS .set
    INX : CPX.b #$06 : BCC .scan_up
    LDX.b #$06 : BRA .set
.from_right
  ; Entered from right (Map -> Quest): Journal (6) sits at right edge col 24
  LDX.b #$06 : BRA .set
.memory
  JSL MenuFlow_SongCell : BEQ .default_journal
  TAX : LDA.l Menu_SongSlot-2, X : TAX
  BRA .set
.default_journal
  LDX.b #$06
.set
  STX.w $020B
  RTL
}

; Called by Menu_Page3_StatsScreen on Quest when $F4 & $0F != 0 (DBR = $2D).
; Out: M/X=8. C set = handled internally (cursor moved or ignored);
;             C clear = page turn requested (A = $01 right / $FF left).
QuestMenu_Move_Long:
{
  SEP #$30
  LDA.b $F4 : AND.b #$0F : STA.b $04
  BIT.b #$03 : BNE .horiz

  ; Vertical (Up/Down): toggle between Bottom Row (0..6) and Active Trade (7)
  JSR QuestMenu_IsTradeActive_Near : BCC .stay
  LDA.w $020B : CMP.b #$07 : BEQ .trade_to_bot
    LDX.b #$07 : BRA .accept
.trade_to_bot
  ; Drop to bound/first learned song, else Journal (6)
  LDX.b #$00
.find_bot
  JSR QuestMenu_SongSlotOwned_Near : BCS .accept
  INX : CPX.b #$06 : BCC .find_bot
  LDX.b #$06 : BRA .accept

.horiz
  LDA.w $020B : CMP.b #$07 : BEQ .trade_horiz
  CMP.b #$06 : BCC .bot_horiz
  LDX.b #$06
  BRA .bot_step
.bot_horiz
  TAX
.bot_step
  LDA.b $04 : AND.b #$01 : BEQ .left
.right_loop
  INX : CPX.b #$06 : BEQ .accept        ; cell 6 (Journal) is always owned
  CPX.b #$07 : BCS .turn_right
  JSR QuestMenu_SongSlotOwned_Near : BCC .right_loop
  BRA .accept
.left
  DEX : BMI .turn_left
  JSR QuestMenu_SongSlotOwned_Near : BCC .left
  BRA .accept

.trade_horiz
  LDA.b $04 : AND.b #$01 : BNE .turn_right
.turn_left
  LDA.b #$FF : CLC : RTL
.turn_right
  LDA.b #$01 : CLC : RTL

.accept
  STX.w $020B
  STZ.w $0207
  LDA.b #$20 : STA.w $012F
.stay
  SEC : RTL
}

; Called at start of Menu_QuestScreen (DBR = $2D).
; Out: M/X=8. C set = input consumed (bound song or opened Journal).
QuestMenu_Frame_Long:
{
  SEP #$30
  INC.w $0207                           ; cursor blink
  LDA.w $020B : CMP.b #$06 : BEQ .on_journal
  CMP.b #$07 : BEQ .on_trade
  BCS .none

  ; Cells 0..5: Song (A or Y binds song to Ocarina)
  LDA.b $F6 : BMI .bind
  LDA.b $F4 : AND.b #$40 : BEQ .none
.bind
  LDX.w $020B : LDA.l Menu_SongOrder, X
  STA.w CurrentSong
  STA.l SavedOcarinaSong
  LDA.l ItemBindingSavedVersion : CMP.b #$01 : BNE .equip_y
  LDA.l ItemBindingSavedX : CMP.b #$0D : BEQ .song_sfx
.equip_y
  LDA.b #$0D : STA.w $0202
  STA.l ItemBindingMenuY
.song_sfx
  STZ.w $0207
  LDA.b #$20 : STA.w $012F
  SEC : RTL

.on_journal
  LDA.b $F6 : BPL .none                 ; A opens Journal
  JSL Journal_OpenDefault_Long
  SEC : RTL

.on_trade
  LDA.b $F6 : BPL .none                 ; A opens Journal on TRADE tab
  JSR QuestMenu_IsTradeActive_Near : BCC .none
  JSL Journal_OpenTrade_Long
  SEC : RTL

.none
  ; Secret Debug Console unlock on Quest screen:
  ; Hold L+R ($F2 & $30 == $30) + Press Select ($F4 & $20) or X ($F6 & $40, RetroArch-safe)
  LDA.b $F2 : AND.b #$30 : CMP.b #$30 : BNE .no_dbg
  LDA.b $F4 : BIT.b #$20 : BNE .open_dbg
  LDA.b $F6 : BIT.b #$40 : BEQ .no_dbg
.open_dbg
    JSL DebugMenu_Open_Long
    SEC : RTL
.no_dbg
  CLC : RTL
}

; Called at end of Menu_Quest_Draw (DBR = $2D).
; Draws Journal Book (21,24), Active Trade (10,12), equipped song red box,
; active Gold C4 cursor on $020B (0..7), and $7E1692 footer label. Out: M/X=8.
QuestMenu_DrawExtra_Long:
{
  REP #$30
  ; Always draw Journal / Quest Book icon at abs (21,24)
  LDX.w #menu_offset(21,24)
  JSL JournalBook_DrawIcon_Long
if !DISABLE_ITEMS == 0
  ; Draw active Trading Quest icon at abs (10,12), or PANEL_BLANK if inactive
  LDX.w #menu_offset(10,12)
  JSL TradingQuest_DrawIconAt_Long
endif

  SEP #$30
  LDA.w $0200 : CMP.b #$06 : BEQ + : BRL .done : +
  LDA.w MenuScrollLevelH : BEQ + : BRL .done : +

  ; Validate $020B (if Trade inactive or >7, clamp to Journal cell 6)
  LDA.w $020B : CMP.b #$07 : BNE .chk_range
    JSR QuestMenu_IsTradeActive_Near : BCS .cur_ok
    LDA.b #$06 : STA.w $020B : BRA .cur_ok
.chk_range
  CMP.b #$07 : BCC .cur_ok
    LDA.b #$06 : STA.w $020B
.cur_ok

  ; Equipped song red 4x4 C4 frame
  LDA.w CurrentSong : DEC : CMP.b #$06 : BCS .no_marker
  INC : JSL Ocarina_SongLearned_Long : BCC .no_marker
  TAX : LDA.l Menu_SongSlot-1, X
  ASL : TAX
  REP #$30
  LDA.l Menu_DrawMusicNotes_positions, X : TAX
  LDA.w #$2400
  JSL Menu_C4_DrawEquipBox_Long
  SEP #$30
.no_marker

  ; Active blinking Gold C4 L-brackets on $020B
  LDA.w $0207 : AND.b #$20 : BNE .draw_footer
  LDA.w $020B : CMP.b #$06 : BEQ .cur_journal
  CMP.b #$07 : BEQ .cur_trade
  ASL : TAX
  REP #$30
  LDA.l Menu_DrawMusicNotes_positions, X : TAX
  BRA .do_cursor
.cur_journal
  REP #$30
  LDX.w #menu_offset(17,20)             ; DrawMenuItem offset -> abs (21,24)
  BRA .do_cursor
.cur_trade
  REP #$30
  LDX.w #menu_offset(6,8)               ; DrawMenuItem offset -> abs (10,12)
.do_cursor
  JSL Menu_C4_DrawEquipCursor_Long
  SEP #$30

.draw_footer
  LDA.w $020B : CMP.b #$06 : BEQ .footer_journal
  CMP.b #$07 : BEQ .footer_trade
  ; Song footer (0..5)
  TAX : LDA.l Menu_SongOrder, X : DEC
  REP #$30
  AND.w #$00FF : ASL #5 : TAX
  LDY.w #$0000
.song_char
  LDA.l Menu_SongNames, X
  PHX : TYX : STA.l $7E1692, X : PLX
  INX #2 : INY #2 : CPY.w #$001C : BCC .song_char
  SEP #$30
  RTL

.footer_journal
  LDA.b #$0B
  JSL MenuMap_DrawTopFooter_Long        ; writes "__QUEST_BOOK__" to $7E1692
  SEP #$30
  RTL

.footer_trade
if !DISABLE_ITEMS == 0
  JSL TradingQuest_DrawFooter_Long
endif
.done
  SEP #$30
  RTL
}

; ---------------------------------------------------------
; Part 3: Map & Spoils V2 (12 cells: 0 Map, 1..6 Spoils, 7..9 Dungeon, 10 Trade, 11 Journal)
; ---------------------------------------------------------
; DrawMenuItem offsets (absolute minus 4,4):
;   0     = World/Dungeon Map at abs (13,17) -> menu_offset(9,13)
;   1..6  = 6 Magic Bag Spoils at abs (21, 6/9/12/15/18/21)
;   7     = Chest Key          at abs (16,16) -> menu_offset(12,12)
;   8     = Big Key            at abs (16,19) -> menu_offset(12,15)
;   9     = Treasure           at abs (16,22) -> menu_offset(12,18)
;   10    = Trading Quest      at abs (21,24) -> menu_offset(17,20) (Option M1 unchanged!)
;   11    = Journal/Quest Book at abs (13,21) -> menu_offset(9,17)
MenuMapV2_Pos:
  dw menu_offset(9,13)
  dw menu_offset(17,2),menu_offset(17,5),menu_offset(17,8)
  dw menu_offset(17,11),menu_offset(17,14),menu_offset(17,17)
  dw menu_offset(12,12),menu_offset(12,15),menu_offset(12,18)
  dw menu_offset(17,20)
  dw menu_offset(9,17)

MenuMapV2_Init_Long:
{
  SEP #$30
  STZ.w $0207
  LDA.b #$FF : STA.l TradingQuestChrCache
  LDA.b #$00 : STA.l MenuMapTravel_Pending
  LDA.l MenuFlow_CrossRow : BEQ .memory
  PHA
  LDA.b #$00 : STA.l MenuFlow_CrossRow
  PLA
  CMP.b #$03 : BCC .top_cross
  LDA.l MenuFlow_CrossDir : BNE .bot_right
    LDA.b #$01 : BRA .set
.bot_right
  LDA.b #$0A : JSL MenuMap_CellOwned_Long : BCS .set
  LDA.b #$06 : BRA .set
.top_cross
  LDA.l MenuFlow_CrossDir : BEQ .top_left
    LDA.b #$0B : BRA .set               ; right edge of Top row = Journal (11)
.top_left
  LDA.b #$00 : BRA .set                 ; left edge of Top row = Map (0)
.memory
  LDA.l MenuFlow_MapCursor : BEQ .top_left
  CMP.b #$0D : BCS .top_left
  DEC
  JSL MenuMap_CellOwned_Long : BCC .top_left
.set
  STA.w $020B
  RTL
}

; Called by MenuMapTravel_Draw (DBR = $2D). Out: M/X=8.
MenuMapV2_Draw_Long:
{
  JSL MenuMap_DrawMiniMap_Long

  ; Horizontal wood divider at row 19, cols 6..25
  REP #$30
  LDX.w #$0026
  LDA.w #$217A
.hdiv
  STA.w $1000+menu_offset(19,6), X
  DEX #2 : BPL .hdiv

  ; Draw Map (0) + 6 Magic Bag Spoils (1..6) using MenuMapV2_Pos
  SEP #$30
  LDA.b #$7E : STA.b $0A
  LDA.b #$01 : STA.w MenuItemValueSpoof
  REP #$30
  LDX.w #$0000
.icons
  PHX
  LDA.l MenuFlow_MapGfx, X : TAY
  LDA.l MenuMapV2_Pos, X : TAX
  LDA.w #MenuItemValueSpoof
  JSL DrawMenuItem_Long
  PLX
  INX #2 : CPX.w #$000E : BCC .icons

  ; Draw Journal / Quest Book icon (cell 11) at abs (13,21)
  LDX.w #menu_offset(13,21)
  JSL JournalBook_DrawIcon_Long

  SEP #$30
  LDA.w $020B : JSL MenuMap_CellOwned_Long : BCS +
    LDA.b #$00 : STA.w $020B
+
  STA.b $02
  LDA.w $0207 : AND.b #$20 : BNE .no_cursor
  REP #$30
  LDA.b $02 : AND.w #$00FF : ASL : TAX
  LDA.l MenuMapV2_Pos, X : TAX
  JSL Menu_Equipment_Cursor_Long
.no_cursor
  SEP #$30
  JSL MenuMap_DrawFooter_Long
  RTL
}

; 3-Row 2D Navigation on Map & Spoils (called via MenuMap_Move_Long & MenuMapTravel_Move).
; Rows:
;   Row 0 (Top): [0=Map (col 17), 11=Journal (col 21)]
;   Row 1 (Mid): [7=ChestKey (col 16), 8=BigKey (col 19), 9=Treasure (col 22)] (skipped if none owned)
;   Row 2 (Bot): [1..6 Spoils (cols 6..21), 10=Trade (col 24) if active]
; Out: M/X=8, C set = page turn (A=$01 right / $FF left), C clear = handled/idle.
MenuMapV2_Move_Long:
{
  PHB : PHK : PLB
  SEP #$30
  LDA.w $020B : JSL MenuMap_CellOwned_Long : BCS .valid
    LDA.b #$00 : STA.w $020B
.valid
  LDA.b $F4 : AND.b #$0F : BNE .has_dir
  PLB : CLC : RTL
.has_dir
  STA.b $04                             ; $04 = D-pad bits (1=R, 2=L, 4=D, 8=U)
  BIT.b #$03 : BNE .horiz

  ; --- Vertical navigation ---
  ; Compute current column ($06) from MenuMapV2_CellCol[$020B]
  LDX.w $020B
  LDA.w .cell_col, X : STA.b $06
  LDA.w .cell_row, X : STA.b $08        ; current row (0, 1, or 2)

  ; Pick target row by stepping Down (+1 mod 3) or Up (-1 mod 3), skipping empty Row 1
.step_vrow
  LDA.b $04 : BIT.b #$04 : BEQ .go_up
    LDA.b $08 : INC : CMP.b #$03 : BCC .vrow_ok
    LDA.b #$00 : BRA .vrow_ok
.go_up
    LDA.b $08 : DEC : BPL .vrow_ok
    LDA.b #$02
.vrow_ok
  STA.b $08
  ; Scan candidate cells in target row $08 for nearest owned by |col - $06|
  TAX
  LDA.w .row_start, X : TAY
  LDA.w .row_end, X : STA.b $09
  LDA.b #$FF : STA.b $07 : STA.b $05    ; best_dist, best_cell
.scan_v
  LDA.w .row_order, Y : JSL MenuMap_CellOwned_Long : BCC .next_v
  TAX
  LDA.w .cell_col, X : SEC : SBC.b $06 : BCS .abs_ok
  EOR.b #$FF : INC
.abs_ok
  CMP.b $07 : BCS .next_v
  STA.b $07
  STX.b $05
.next_v
  INY : CPY.b $09 : BCC .scan_v
  LDA.b $05 : CMP.b #$FF : BEQ .step_vrow ; empty middle row outdoors -> skip to next row!
  BRA .accept

  ; --- Horizontal navigation ---
.horiz
  LDX.w $020B
  LDA.w .cell_row, X : TAX
  LDA.w .row_start, X : TAY
  LDA.w .row_end, X : STA.b $09
  ; Find current cell in .row_order
.find_h
  LDA.w .row_order, Y : CMP.w $020B : BEQ .step_h
  INY : CPY.b $09 : BCC .find_h
  BRA .turn_right
.step_h
  LDA.b $04 : BIT.b #$01 : BNE .h_right
.h_left
  TYA : CMP.w .row_start, X : BEQ .turn_left
  DEY
  LDA.w .row_order, Y : JSL MenuMap_CellOwned_Long : BCC .h_left
  BRA .accept
.h_right
  INY : CPY.b $09 : BCS .turn_right
  LDA.w .row_order, Y : JSL MenuMap_CellOwned_Long : BCC .h_right

.accept
  STA.w $020B
  STZ.w $0207
  LDA.b #$20 : STA.w $012F
  PLB : CLC : RTL
.turn_left
  LDA.b #$FF : PLB : SEC : RTL
.turn_right
  LDA.b #$01 : PLB : SEC : RTL

; Indexed by cell ID 0..11:
.cell_row
  db 0, 2,2,2,2,2,2, 1,1,1, 2, 0
.cell_col
  db 17, 6,9,12,15,18,21, 16,19,22, 24, 21
; Row tables (row 0 = top, row 1 = dungeon middle, row 2 = spoils+trade bottom):
.row_start
  db 0, 2, 5
.row_end
  db 2, 5, 12
.row_order
  db 0, 11                              ; Row 0: Map, Journal
  db 7, 8, 9                            ; Row 1: ChestKey, BigKey, Treasure
  db 1, 2, 3, 4, 5, 6, 10               ; Row 2: 6 Spoils, Trade
}

; ---------------------------------------------------------
; Part 4: Full-Screen 32x28 Journal / Quest Book Submenu (Bank $2E)
; ---------------------------------------------------------

!JRN_PAL_WHITE  = $2400                 ; Pal 1 crisp white on opaque black
!JRN_PAL_GRAY   = $3000                 ; Pal 4 muted silver-gray on opaque black
!JRN_PAL_GOLD   = $3400                 ; Pal 5 bright gold on opaque black
!JRN_PIP_DONE   = $3D7B                 ; Pal 7 green beveled pip
!JRN_PIP_ACTV   = $357B                 ; Pal 5 gold beveled pip
!JRN_PIP_OPEN   = $317B                 ; Pal 4 gray beveled pip
!JRN_ARROW_R    = $7419                 ; Pal 5 gold right-pointing triangle
!JRN_ARROW_L    = $3419                 ; Pal 5 gold left-pointing triangle
!JRN_STORY_CNT  = 13
!JRN_QUEST_CNT  = 19
!JRN_TRADE_CNT  = 10
!JRN_VIS_LIST   = 8
!JRN_VIS_TRADE  = 5

; Open Journal on Tab 0 (STORY). Sets $0200 = !MENU_STATE_JOURNAL & $EA = $FF00
; (BG3VOFS = -256 = Y=256 = exact Row 0 pixel 0 of Pause Menu BG3 bottom half).
; In: any M/X, any DBR. Out: M/X=8, DBR preserved.
Journal_OpenDefault_Long:
{
  SEP #$30
  LDA.b #$00
  STA.l DebugMenu_Active
  STA.l Journal_Tab
  STA.l Journal_Cursor
  STA.l Journal_Scroll
  STA.l JournalState
  STZ.w $0207
  REP #$20
  LDA.w #$FF00 : STA.b $EA              ; full-screen 32x28 BG3 origin (rows 0..27 of $7E1000)
  SEP #$20
  LDA.b #!MENU_STATE_JOURNAL : STA.w $0200
  LDA.b #$11 : STA.w $012F
  JSL Menu_DrawJournal
  SEP #$30
  LDA.b $E5 : BNE .up_right
    LDA.b #$22 : BRA .up_set
.up_right
  LDA.b #$23
.up_set
  STA.w $0116
  LDA.b #$01 : STA.b $17
  RTL
}

; Open Journal directly on Tab 2 (TRADE), focusing active trade step.
; In: any M/X, any DBR. Out: M/X=8, DBR preserved.
Journal_OpenTrade_Long:
{
  SEP #$30
  LDA.b #$00 : STA.l DebugMenu_Active
  LDA.b #$02 : STA.l Journal_Tab
  LDA.b #$00 : STA.l JournalState
  STZ.w $0207
  JSR Journal_FocusTradeCursor_Near
  REP #$20
  LDA.w #$FF00 : STA.b $EA              ; full-screen 32x28 BG3 origin (rows 0..27 of $7E1000)
  SEP #$20
  LDA.b #!MENU_STATE_JOURNAL : STA.w $0200
  LDA.b #$11 : STA.w $012F
  JSL Menu_DrawJournal
  SEP #$30
  LDA.b $E5 : BNE .up_right
    LDA.b #$22 : BRA .up_set
.up_right
  LDA.b #$23
.up_set
  STA.w $0116
  LDA.b #$01 : STA.b $17
  RTL
}

; Set Journal_Cursor & Journal_Scroll to focus the current active trade step.
; In/out: M/X=8.
Journal_FocusTradeCursor_Near:
{
  LDA.b #$00 : STA.l Journal_Cursor : STA.l Journal_Scroll
if !DISABLE_ITEMS == 0
  JSL TradingQuest_GetStep_Long         ; A = clamped step $00..$0A
  BEQ .done
  DEC                                   ; 0..9
  STA.l Journal_Cursor
  CMP.b #!JRN_VIS_TRADE : BCC .done
  SEC : SBC.b #(!JRN_VIS_TRADE-1)
  STA.l Journal_Scroll
endif
.done
  RTS
}

; Per-frame input handler inside !MENU_STATE_JOURNAL (called from Menu_Journal).
; Handles L/R/Left/Right tab switches and Up/Down scrolling. Out: M/X=8, DBR preserved.
Journal_Handler:
{
  PHB : PHK : PLB
  SEP #$30

  ; Route to native Debug Console (Bank $6E) when active or unlocked via L+R+Select or L+R+X
  LDA.l DebugMenu_Active : BEQ .chk_dbg_combo
    PLB : JML DebugMenu_Handler_Long
.chk_dbg_combo
  LDA.b $F2 : AND.b #$30 : CMP.b #$30 : BNE .normal_journal
  LDA.b $F4 : BIT.b #$20 : BNE .open_dbg_jrn
  LDA.b $F6 : BIT.b #$40 : BEQ .normal_journal
.open_dbg_jrn
    PLB : JML DebugMenu_Open_Long
.normal_journal

  ; Tab Left: L ($F6 bit 5) or D-pad Left ($F4 bit 1)
  LDA.b $F6 : BIT.b #$20 : BNE .tab_prev
  LDA.b $F4 : BIT.b #$02 : BNE .tab_prev

  ; Tab Right: R ($F6 bit 4) or D-pad Right ($F4 bit 0)
  LDA.b $F6 : BIT.b #$10 : BNE .tab_next
  LDA.b $F4 : BIT.b #$01 : BNE .tab_next

  ; Row Up ($F4 bit 3) / Down ($F4 bit 2)
  LDA.b $F4 : BIT.b #$08 : BNE .row_up
  BIT.b #$04 : BNE .row_down
  PLB : RTL

.tab_prev
  LDA.l Journal_Tab : DEC : BPL .set_tab
  LDA.b #$02 : BRA .set_tab
.tab_next
  LDA.l Journal_Tab : INC : CMP.b #$03 : BCC .set_tab
  LDA.b #$00
.set_tab
  STA.l Journal_Tab
  CMP.b #$02 : BNE .tab_zero_cur
    JSR Journal_FocusTradeCursor_Near
    BRA .tab_sfx
.tab_zero_cur
  LDA.b #$00 : STA.l Journal_Cursor : STA.l Journal_Scroll
.tab_sfx
  LDA.b #$06 : STA.w $012F              ; page turn SFX
  JSL Menu_DrawJournal
  SEP #$30 : PLB : RTL

.row_up
  JSR Journal_GetTabBounds_Near         ; $0A = count, $0B = visible
  LDA.l Journal_Cursor : BEQ .wrap_bot
    DEC : BRA .apply_row
.wrap_bot
  LDA.b $0A : DEC : BRA .apply_row

.row_down
  JSR Journal_GetTabBounds_Near         ; $0A = count, $0B = visible
  LDA.l Journal_Cursor : INC : CMP.b $0A : BCC .apply_row
  LDA.b #$00

.apply_row
  STA.l Journal_Cursor
  ; Clamp Journal_Scroll so scroll <= cursor < scroll + visible
  CMP.l Journal_Scroll : BCS .chk_below
    STA.l Journal_Scroll
    BRA .row_redraw
.chk_below
  LDA.l Journal_Scroll : CLC : ADC.b $0B
  DEC
  CMP.l Journal_Cursor : BCS .row_redraw
    LDA.l Journal_Cursor : SEC : SBC.b $0B : INC
    STA.l Journal_Scroll
.row_redraw
  LDA.b #$20 : STA.w $012F              ; cursor move SFX
  JSL Menu_DrawJournal
  SEP #$30 : PLB : RTL
}

; Out: $0A = total entries in Journal_Tab, $0B = visible window rows. M/X=8.
Journal_GetTabBounds_Near:
{
  LDA.l Journal_Tab
  CMP.b #$01 : BEQ .q
  CMP.b #$02 : BEQ .t
  LDA.b #!JRN_STORY_CNT : STA.b $0A
  LDA.b #!JRN_VIS_LIST  : STA.b $0B
  RTS
.q
  LDA.b #!JRN_QUEST_CNT : STA.b $0A
  LDA.b #!JRN_VIS_LIST  : STA.b $0B
  RTS
.t
  LDA.b #!JRN_TRADE_CNT : STA.b $0A
  LDA.b #!JRN_VIS_TRADE : STA.b $0B
  RTS
}

; ---------------------------------------------------------
; Master Full-Screen 32x28 Journal Renderer (Bank $2E).
; Writes $7E1000..$7E17FF completely with opaque BG3 tiles ($3417 + frame).
; Out: SEP #$30, DBR preserved.
; ---------------------------------------------------------
Menu_DrawJournal:
{
  PHB : PHK : PLB
  SEP #$30
  LDA.b #$00 : STA.l DebugMenu_Active
  STZ.w $0207

  ; Sanitize Journal_Tab / Cursor / Scroll in case of uninit WRAM
  LDA.l Journal_Tab : CMP.b #$03 : BCC .tab_ok
    LDA.b #$00 : STA.l Journal_Tab
.tab_ok
  JSR Journal_GetTabBounds_Near
  LDA.l Journal_Cursor : CMP.b $0A : BCC .cur_ok
    LDA.b #$00 : STA.l Journal_Cursor : STA.l Journal_Scroll
.cur_ok
  ; Clamp Journal_Scroll so scroll <= cursor < scroll + visible
  LDA.l Journal_Cursor : CMP.l Journal_Scroll : BCS .scr_hi
    STA.l Journal_Scroll : BRA .scr_ok
.scr_hi
  LDA.l Journal_Scroll : CLC : ADC.b $0B : DEC
  CMP.l Journal_Cursor : BCS .scr_ok
    LDA.l Journal_Cursor : SEC : SBC.b $0B : INC
    STA.l Journal_Scroll
.scr_ok

  ; 1. Draw full-screen 32x28 opaque Oracle double border frame
  JSR Journal_DrawFullFrame_Near

  ; 2. Draw Tab Header Bar (Row 2) + Control Legend (Row 24)
  JSR Journal_DrawTabs_Near

  REP #$30
  LDA.w #!JRN_PAL_GRAY : STA.b $06
  LDX.w #menu_offset(25,4)
  LDY.w #Journal_LegendStr
  JSR Journal_DrawCStr_Near

  ; 3. Dispatch active tab renderer
  SEP #$30
  LDA.l Journal_Tab
  CMP.b #$01 : BEQ .do_quests
  CMP.b #$02 : BEQ .do_trade
    JSR Journal_DrawStoryTab_Near
    BRA .done
.do_quests
    JSR Journal_DrawQuestsTab_Near
    BRA .done
.do_trade
    JSR Journal_DrawTradeTab_Near
.done
  SEP #$30
  PLB
  RTL
}

; ---------------------------------------------------------
; Draw opaque 32x28 Oracle Blue/Gold full-screen frame into $7E1000..$7E17FF.
; ---------------------------------------------------------
Journal_DrawFullFrame_Near:
{
  REP #$30
  ; Fill entire 2 KB buffer ($1000..$17FF) with opaque black $3417
  LDA.w #$3417
  LDX.w #$00FE
.fill_blk
  STA.w $1000, X : STA.w $1100, X : STA.w $1200, X : STA.w $1300, X
  STA.w $1400, X : STA.w $1500, X : STA.w $1600, X : STA.w $1700, X
  DEX #2 : BPL .fill_blk

  ; Top outer border (row 0) & inner gold border (row 1)
  LDX.w #$0036                          ; 28 interior cols (cols 2..29)
.top_bot
  LDA.w #$3831 : STA.w $1000+menu_offset(0,2), X
  LDA.w #$3821 : STA.w $1000+menu_offset(1,2), X
  LDA.w #$B821 : STA.w $1000+menu_offset(26,2), X
  LDA.w #$B831 : STA.w $1000+menu_offset(27,2), X
  ; Dividers on row 3 (below tabs) and row 22 (above region/controls)
  LDA.w #$217A
  STA.w $1000+menu_offset(3,2), X
  STA.w $1000+menu_offset(22,2), X
  DEX #2 : BPL .top_bot

  ; Corners (rows 0, 1, 26, 27)
  LDA.w #$3800 : STA.w $1000+menu_offset(0,0)
  LDA.w #$3801 : STA.w $1000+menu_offset(0,1)
  LDA.w #$7801 : STA.w $1000+menu_offset(0,30)
  LDA.w #$7800 : STA.w $1000+menu_offset(0,31)

  LDA.w #$3810 : STA.w $1000+menu_offset(1,0)
  LDA.w #$3811 : STA.w $1000+menu_offset(1,1)
  LDA.w #$7811 : STA.w $1000+menu_offset(1,30)
  LDA.w #$7810 : STA.w $1000+menu_offset(1,31)

  LDA.w #$B810 : STA.w $1000+menu_offset(26,0)
  LDA.w #$B811 : STA.w $1000+menu_offset(26,1)
  LDA.w #$F811 : STA.w $1000+menu_offset(26,30)
  LDA.w #$F810 : STA.w $1000+menu_offset(26,31)

  LDA.w #$B800 : STA.w $1000+menu_offset(27,0)
  LDA.w #$B801 : STA.w $1000+menu_offset(27,1)
  LDA.w #$F801 : STA.w $1000+menu_offset(27,30)
  LDA.w #$F800 : STA.w $1000+menu_offset(27,31)

  ; Vertical side edges on rows 2..25 (24 rows)
  LDX.w #menu_offset(2,0)
  LDY.w #24
.sides
  LDA.w #$3832 : STA.w $1000, X
  LDA.w #$3820 : STA.w $1002, X
  LDA.w #$7820 : STA.w $103C, X
  LDA.w #$7832 : STA.w $103E, X
  TXA : CLC : ADC.w #$0040 : TAX
  DEY : BNE .sides
  RTS
}

; ---------------------------------------------------------
; Draw Tab Header Bar on Row 2: [STORY]   [QUESTS]   [TRADE]
; Active tab highlighted in bright Gold ($35xx) with gold ▶...◀ arrows.
; ---------------------------------------------------------
Journal_DrawTabs_Near:
{
  SEP #$30
  ; Tab 0: STORY at col 4..8 (arrows at 3 and 9)
  LDA.l Journal_Tab : BNE .t0_off
    REP #$30
    LDA.w #!JRN_ARROW_R : STA.w $1000+menu_offset(2,3)
    LDA.w #!JRN_ARROW_L : STA.w $1000+menu_offset(2,9)
    LDA.w #!JRN_PAL_GOLD : BRA .t0_draw
.t0_off
  REP #$30
  LDA.w #!JRN_PAL_GRAY
.t0_draw
  STA.b $06
  LDX.w #menu_offset(2,4)
  LDY.w #Journal_Tab0Str
  JSR Journal_DrawCStr_Near

  ; Tab 1: QUESTS at col 13..18 (arrows at 12 and 19)
  SEP #$20
  LDA.l Journal_Tab : CMP.b #$01 : BNE .t1_off
    REP #$30
    LDA.w #!JRN_ARROW_R : STA.w $1000+menu_offset(2,12)
    LDA.w #!JRN_ARROW_L : STA.w $1000+menu_offset(2,19)
    LDA.w #!JRN_PAL_GOLD : BRA .t1_draw
.t1_off
  REP #$30
  LDA.w #!JRN_PAL_GRAY
.t1_draw
  STA.b $06
  LDX.w #menu_offset(2,13)
  LDY.w #Journal_Tab1Str
  JSR Journal_DrawCStr_Near

  ; Tab 2: TRADE at col 23..27 (arrows at 22 and 28)
  SEP #$20
  LDA.l Journal_Tab : CMP.b #$02 : BNE .t2_off
    REP #$30
    LDA.w #!JRN_ARROW_R : STA.w $1000+menu_offset(2,22)
    LDA.w #!JRN_ARROW_L : STA.w $1000+menu_offset(2,28)
    LDA.w #!JRN_PAL_GOLD : BRA .t2_draw
.t2_off
  REP #$30
  LDA.w #!JRN_PAL_GRAY
.t2_draw
  STA.b $06
  LDX.w #menu_offset(2,23)
  LDY.w #Journal_Tab2Str
  JSR Journal_DrawCStr_Near
  RTS
}

; ---------------------------------------------------------
; Draw null-terminated 1-byte ASCII string at Bank $2E address Y
; into $7E1000 + X using palette word in $06 ($2400/$3000/$3400).
; In: M/X=16, X = tilemap byte offset, Y = ROM string addr, $06 = pal word.
; Out: M/X=16, X advanced past written chars.
; ---------------------------------------------------------
Journal_DrawCStr_Near:
{
  SEP #$20
.loop
  LDA.w $0000, Y : BEQ .done
  INY
  JSR Journal_AsciiToTile_Near          ; returns 16-bit tile word in A (M=16)
  STA.w $1000, X
  INX #2
  SEP #$20
  BRA .loop
.done
  REP #$20
  RTS
}

; Convert 8-bit ASCII byte in A to 16-bit SNES BG3 tile word (OR'd with $06).
; In: M=8, X=16, $06 = palette word. Out: M=16, X=16, A = tile word.
Journal_AsciiToTile_Near:
{
  CMP.b #$41 : BCC .not_alpha
  CMP.b #$5B : BCS .not_alpha
    SEC : SBC.b #$41
    REP #$20 : AND.w #$00FF : CLC : ADC.w #$0150 : ORA.b $06 : RTS
.not_alpha
  CMP.b #$30 : BCC .not_digit
  CMP.b #$3A : BCS .not_digit
    SEC : SBC.b #$30
    REP #$20 : AND.w #$00FF : CLC : ADC.w #$0170 : ORA.b $06 : RTS
.not_digit
  CMP.b #$3A : BNE .not_colon           ; ':'
    REP #$20 : LDA.w #$016B : ORA.b $06 : RTS
.not_colon
  CMP.b #$2E : BNE .not_dot             ; '.'
    REP #$20 : LDA.w #$016A : ORA.b $06 : RTS
.not_dot
  CMP.b #$2D : BNE .not_dash            ; '-'
    REP #$20 : LDA.w #$003F : ORA.b $06 : RTS
.not_dash
  CMP.b #$21 : BNE .space               ; '!' (dynamically uploaded to unused tile $111)
    REP #$20 : LDA.w #$0111 : ORA.b $06 : RTS
.space
  REP #$20 : LDA.w #$0017 : ORA.b $06 : RTS
}

; Draw 2-digit decimal number (00..99) in 8-bit A at $1000+X using palette $06.
; Leading zero suppressed to space if < 10 when carry clear; kept if carry set.
; In: M=8, X=16, A=val (0..99), $06=pal, C=pad_zero. Out: M=16, X+=4. Clobbers $00.
Journal_DrawDec2_Near:
{
  PHP                                   ; preserve C (pad_zero)
  LDY.w #$0000
.tens
  CMP.b #10 : BCC .tens_done
  SEC : SBC.b #10 : INY : BRA .tens
.tens_done
  STA.b $00                             ; save ones digit (0..9)
  TYA : BNE .emit_tens
  PLP : BCS .emit_zero
    REP #$20 : LDA.w #$0017 : ORA.b $06 : STA.w $1000, X
    BRA .emit_ones
.emit_zero
  LDA.b #$00 : BRA .tens_tile
.emit_tens
  PLP
.tens_tile
  REP #$20 : AND.w #$00FF : CLC : ADC.w #$0170 : ORA.b $06 : STA.w $1000, X
.emit_ones
  INX #2
  REP #$20
  LDA.b $00 : AND.w #$00FF : CLC : ADC.w #$0170 : ORA.b $06 : STA.w $1000, X
  INX #2
  RTS
}

; Clean popcount: In A (M=8). Out A = popcount (0..8). Clobbers $00, $01.
Journal_Pop8_Near:
{
  STA.b $00
  STZ.b $01
.loop
  LDA.b $00 : BEQ .done
  LSR : STA.b $00
  BCC .loop
  INC.b $01
  BRA .loop
.done
  LDA.b $01
  RTS
}

; ---------------------------------------------------------
; Entry Evaluator (reads live $7EFxxx SRAM flags for any entry table row).
; Table entry format (10 bytes per row):
;   +0: addr_lo (word, $F300..$F4FF in bank $7E)
;   +2: mode    (byte: 0=BIT_ANY, 1=EQ_VAL, 2=BIT_ACTIVE, 3=POPCOUNT, 4=SPECIAL)
;   +3: param1  (byte: bitmask / target val / done_mask / special_id)
;   +4: param2  (byte: active_mask / popcount_target / unused)
;   +5: pad     (byte: 0)
;   +6: name_ptr (word, Bank $2E null-term ASCII, <= 16 chars)
;   +8: area_ptr (word, Bank $2E null-term ASCII, <= 20 chars)
;
; In: M/X=16, Y = byte offset of 10-byte entry in Bank $2E.
; Out: M=8, X=16:
;   $0C = state (0=OPEN, 1=ACTV/PROGRESS, 2=DONE)
;   $0D = cur_count (for mode 3/4, else 0)
;   $0E = max_count (for mode 3/4, else 0 -> print text status)
; ---------------------------------------------------------
Journal_EvalEntry_Near:
{
  SEP #$20
  STZ.b $0C : STZ.b $0D : STZ.b $0E
  LDA.w $0002, Y                        ; mode
  BEQ .mode_bit_any
  CMP.b #$01 : BEQ .mode_eq
  CMP.b #$02 : BEQ .mode_bit_actv
  CMP.b #$03 : BEQ .mode_pop
  BRL .mode_special

.mode_bit_any
  LDX.w $0000, Y                        ; $F3xx..$F4xx
  LDA.l $7E0000, X
  AND.w $0003, Y : BEQ .ret
  LDA.b #$02 : STA.b $0C : RTS

.mode_eq
  LDX.w $0000, Y
  LDA.l $7E0000, X
  CMP.w $0003, Y : BNE .ret
  LDA.b #$02 : STA.b $0C : RTS

.mode_bit_actv
  LDX.w $0000, Y
  LDA.l $7E0000, X : STA.b $02
  AND.w $0003, Y : BEQ .chk_actv        ; param1 = done_mask
    LDA.b #$02 : STA.b $0C : RTS
.chk_actv
  LDA.b $02 : AND.w $0004, Y : BEQ .ret ; param2 = active_mask
    LDA.b #$01 : STA.b $0C : RTS

.mode_pop
  LDX.w $0000, Y
  LDA.l $7E0000, X
  AND.w $0003, Y                        ; mask
  JSR Journal_Pop8_Near
  STA.b $0D
  LDA.w $0004, Y : STA.b $0E            ; target count
  LDA.b $0D : BEQ .ret
  CMP.b $0E : BCS .pop_done
    LDA.b #$01 : STA.b $0C : RTS
.pop_done
  LDA.b #$02 : STA.b $0C : RTS

.mode_special
  LDA.w $0003, Y                        ; special ID (0..6)
  CMP.b #$07 : BCS .ret
  ASL : REP #$20 : AND.w #$00FF : TAX : SEP #$20
  JMP (.sp_tbl, X)
.sp_tbl
  dw .sp_beans, .sp_masks, .sp_songs, .sp_rings
  dw .sp_shrine_wis, .sp_shrine_pow, .sp_shrine_cou
.ret
  RTS

.sp_shrine_wis
  LDA.b #!Pendant_Wisdom : STA.b $00
  LDA.b #!Dream_Wisdom   : BRA .sp_shrine_eval
.sp_shrine_pow
  LDA.b #!Pendant_Power  : STA.b $00
  LDA.b #!Dream_Power    : BRA .sp_shrine_eval
.sp_shrine_cou
  LDA.b #!Pendant_Courage : STA.b $00
  LDA.b #!Dream_Courage
.sp_shrine_eval
  STA.b $01
  LDA.l Pendants : BIT.b $00 : BEQ .shrine_chk_dream
    LDA.b #$02 : STA.b $0C : RTS        ; Pendant earned -> DONE
.shrine_chk_dream
  LDA.l Dreams : BIT.b $01 : BEQ .ret
    LDA.b #$01 : STA.b $0C : RTS        ; Dream experienced -> ACTV

.sp_beans
  ; Count planted/grown spots across $7EF39B, $7EF3C0, $7EF3C1, $7EF3C2 (0..4)
  STZ.b $0D
  LDA.l MagicBeanProgress : BEQ + : INC.b $0D : +
  LDA.l MagicBeanSpot1    : BEQ + : INC.b $0D : +
  LDA.l MagicBeanSpot2    : BEQ + : INC.b $0D : +
  LDA.l MagicBeanSpot3    : BEQ + : INC.b $0D : +
  LDA.b #$04 : STA.b $0E
  BRL .sp_classify

.sp_masks
  ; Count all 9 masks: Deku, Zora, Wolf, Bunny, Stone, Garo, Stalfos, Frog, Fierce Deity
  STZ.b $0D
  LDA.l DekuMask             : BEQ + : INC.b $0D : +
  LDA.l ZoraMask             : BEQ + : INC.b $0D : +
  LDA.l WolfMask             : BEQ + : INC.b $0D : +
  LDA.l BunnyHood            : BEQ + : INC.b $0D : +
  LDA.l StoneMask            : BEQ + : INC.b $0D : +
  LDA.l GaroMaskOwned        : CMP.b #$01 : BNE + : INC.b $0D : +
  LDA.l StalfosMaskOwned     : CMP.b #$01 : BNE + : INC.b $0D : +
  LDA.l FrogMaskOwned        : CMP.b #$01 : BNE + : INC.b $0D : +
  LDA.l FierceDeityMaskOwned : CMP.b #$01 : BNE + : INC.b $0D : +
  LDA.b #$09 : STA.b $0E
  BRL .sp_classify

.sp_rings
  ; Count all 9 rings: 6 legacy (MAGICRINGS & $3F) + 3 extra (MAGICRINGS_EX & $07)
  LDA.l MAGICRINGS : AND.b #$3F
  JSR Journal_Pop8_Near : STA.b $0D
  LDA.l MAGICRINGS_EX : AND.b #$07
  JSR Journal_Pop8_Near : CLC : ADC.b $0D : STA.b $0D
  LDA.b #$09 : STA.b $0E
  BRL .sp_classify

.sp_songs
  ; Count 6 Ocarina songs via Ocarina_SongLearned_Long (1..6)
  STZ.b $0D
  LDX.w #$0001
.song_loop
  TXA
  PHX : PHY
  JSL Ocarina_SongLearned_Long
  PLY : PLX
  BCC .song_next
    INC.b $0D
.song_next
  INX : CPX.w #$0007 : BCC .song_loop
  LDA.b #$06 : STA.b $0E

.sp_classify
  LDA.b $0D : BNE + : RTS : +
  CMP.b $0E : BCS .sp_done
    LDA.b #$01 : STA.b $0C : RTS
.sp_done
  LDA.b #$02 : STA.b $0C : RTS
}

; ---------------------------------------------------------
; Spoiler-Free Discovery Gate for Tab 0 (STORY) and Tab 1 (QUESTS).
; Returns Carry SET (discovered: show title & area) or CLEAR (undiscovered:
; mask title to "------------", status "----", Row 23 "AREA: UNDISCOVERED").
; Rule: ANY active/completed progress ($0C != 0) is ALWAYS discovered;
;       otherwise an entry stays undiscovered until marked by a character,
;       story event, or dream in SRAM!
; In:  M=8, X=16, A = entry index (0..N-1), $0C = eval state (0/1/2).
; Out: M=8, X=16, C=1 discovered / C=0 undiscovered. Preserves $02..$0F.
; ---------------------------------------------------------
Journal_IsEntryDiscovered_Near:
{
  PHA
  LDA.b $0C : BEQ .check_tab            ; ACTV or DONE is always discovered
    PLA : SEC : RTS
.check_tab
  LDA.l Journal_Tab : BEQ .tab_story
    BRL .tab_quests

  ; --- Tab 0: STORY (13 canon beats, 1:1 with Overworld/world_map.asm + Dreams) ---
.tab_story
  PLA
  CMP.b #!JRN_STORY_CNT : BCC .idx_ok
    CLC : RTS
.idx_ok
  ASL : REP #$20 : AND.w #$00FF : TAX : SEP #$20
  JMP (.story_tbl, X)

.story_tbl
  dw .s00_maku, .s01_d1, .s02_d2, .s03_d3
  dw .s04_wis,  .s05_d4, .s06_d5, .s07_pow
  dw .s08_d6,   .s09_d7, .s10_cou,.s11_d8, .s12_seed

.s00_maku
  ; Marked once Impa intro starts/leaves house or Maku Tree met
  LDA.l StoryProgress2 : AND.b #(!Story2_ImpaIntro|!Story2_ImpaLeftHouse) : BNE .yes
  LDA.l StoryProgress  : AND.b #!Story_IntroComplete : BNE .yes
  LDA.l MakuTreeQuest  : BNE .yes
  BRA .no

.s01_d1
  ; Marked once Maku Tree met, Hall of Secrets flag set, or MapIcon >= 1
  LDA.l MakuTreeQuest : AND.b #!MakuTree_Met : BNE .yes
  LDA.l StoryProgress : AND.b #!Story_HallOfSecrets : BNE .yes
  LDA.l MapIcon : BNE .yes
  BRA .no

.s02_d2
  ; Marked once Ocarina obtained (beat 10), Elder pointed to Tail Pond, or MapIcon >= 2
  LDA.l Flute : BNE .yes
  LDA.l ElderGuideStage : BNE .yes
  LDA.l MapIcon : CMP.b #$02 : BCS .yes
  BRA .no

.s03_d3
  ; Marked once D2 cleared or Castle Ambush triggered
  LDA.l Crystals : AND.b #!Crystal_D2_TailPalace : BNE .yes
  LDA.l CastleAmbushFlags : BNE .yes
  BRA .no

.s04_wis
  ; Shrine of Wisdom: marked by Shrine quest flag, Dream 1, or post-D3 world open
  LDA.l StoryProgress : AND.b #!Story_PendantQuest : BNE .yes
  LDA.l Dreams : AND.b #!Dream_Wisdom : BNE .yes
  LDA.l Crystals : AND.b #!Crystal_D3_KalyxoCastle : BNE .yes
  BRA .no

.s05_d4
  ; Zora Temple: marked post-D3 or once Wisdom Pendant earned
  LDA.l Crystals : AND.b #!Crystal_D3_KalyxoCastle : BNE .yes
  LDA.l Pendants : AND.b #!Pendant_Wisdom : BNE .yes
  BRA .no

; Central return trampolines — within +-115 bytes of all .s00..s12 handlers!
.yes
  SEC : RTS
.no
  CLC : RTS

.s06_d5
  ; Glacia Estate: marked post-D3 (MapTimeline)
  LDA.l Crystals : AND.b #!Crystal_D3_KalyxoCastle : BNE .yes
  BRA .no

.s07_pow
  ; Shrine of Power: marked by Pack Peddler mountain hint, Dream 2, or post-D5
  LDA.l WaywardQuestFlags : AND.b #!WaywardQuest_PeddlerMet : BNE .yes
  LDA.l Dreams : AND.b #!Dream_Power : BNE .yes
  LDA.l Crystals : AND.b #!Crystal_D5_GlaciaEstate : BNE .yes
  BRA .no

.s08_d6
  ; Goron Mines: marked post-D3 or once Power Pendant earned
  LDA.l Crystals : AND.b #!Crystal_D3_KalyxoCastle : BNE .yes
  LDA.l Pendants : AND.b #!Pendant_Power : BNE .yes
  BRA .no

.s09_d7
  ; Dread Galleon: marked once first 6 Essences earned ($77) or Kaepora talked ($7EF3A7 bit 2)
  LDA.l Crystals : AND.b #$77 : CMP.b #$77 : BEQ .yes
  LDA.l $7EF3A7 : AND.b #$04 : BNE .yes
  BRA .no

.s10_cou
  ; Shrine of Courage: post-D7 (Somaria) or Dream 3
  LDA.l Crystals : AND.b #!Crystal_D7_DragonShip : BNE .yes
  LDA.l Dreams : AND.b #!Dream_Courage : BNE .yes
  BRA .no

.s11_d8
  ; Aether Spire (D8): marked post-D7 / Farore rescued / Courage Pendant earned
  LDA.l Crystals : AND.b #!Crystal_D7_DragonShip : BNE .yes
  LDA.l Pendants : AND.b #!Pendant_Courage : BNE .yes
  LDA.l GameState : CMP.b #!GameState_FaroreRescued : BCS .yes
  BRA .no

.s12_seed
  ; Maku Seed: marked once all 8 Essences earned ($FF)
  LDA.l Crystals : CMP.b #$FF : BNE +
    SEC : RTS
+ CLC : RTS

  ; --- Tab 1: QUESTS (19 side quests & collections) ---
.tab_quests
  PLA
  ; Special pre-completion discovery hooks for quests with separate intro/met flags
  CMP.b #$00 : BEQ .q_ranch_oca
  CMP.b #$0A : BEQ .q_ranch_arch
  CMP.b #$0F : BEQ .q_songs
  CMP.b #$10 : BEQ .q_rings
  CMP.b #$12 : BEQ .q_tingle
  CLC : RTS                             ; unstarted side quest -> undiscovered

.q_ranch_oca
  LDA.l SideQuestProgress : AND.b #!SideQuest_CursedCucco : BNE .q_yes
  CLC : RTS
.q_ranch_arch
  LDA.l SideQuestProgress2 : AND.b #!SideQuest2_EponaSong : BNE .q_yes
  CLC : RTS
.q_songs
  LDA.l Flute : BNE .q_yes
  CLC : RTS
.q_rings
  LDA.l RingSaveBlock : ORA.l FOUNDRINGS_EX : BNE .q_yes
  CLC : RTS
.q_tingle
  LDA.l SideQuestProgress2 : AND.b #!SideQuest2_TingleMet : BNE .q_yes
  CLC : RTS
.q_yes
  SEC : RTS
}

; ---------------------------------------------------------
; Shared Scrollable List Renderer for Tab 0 (STORY) and Tab 1 (QUESTS).
; In: $08 (16-bit) = base address of 10-byte entry table,
;     $0A (8-bit)  = total entries, $0B (8-bit) = visible rows (8).
; Draws rows 6, 8, 10, 12, 14, 16, 18, 20 + scroll UP/DN badges + Row 23 AREA detail.
; ---------------------------------------------------------
Journal_DrawListBody_Near:
{
  SEP #$30
  ; Scroll UP indicator at Row 5, cols 27..28 if Journal_Scroll > 0
  LDA.l Journal_Scroll : BEQ .no_up
    REP #$30
    LDA.w #!JRN_PAL_GOLD : STA.b $06
    LDX.w #menu_offset(5,27)
    LDY.w #Journal_UpStr
    JSR Journal_DrawCStr_Near
    SEP #$30
.no_up
  ; Scroll DN indicator at Row 21, cols 27..28 if Journal_Scroll + visible < count
  LDA.l Journal_Scroll : CLC : ADC.b $0B
  CMP.b $0A : BCS .no_dn
    REP #$30
    LDA.w #!JRN_PAL_GOLD : STA.b $06
    LDX.w #menu_offset(21,27)
    LDY.w #Journal_DnStr
    JSR Journal_DrawCStr_Near
    SEP #$30
.no_dn

  ; Loop visible slot i = 0..visible-1
  LDA.b #$00 : STA.b $0F                ; $0F = slot index (0..7)
.row_loop
  SEP #$30
  LDA.l Journal_Scroll : CLC : ADC.b $0F
  CMP.b $0A : BCC .entry_ok
    BRL .rows_done
.entry_ok
  STA.b $04                             ; $04 = entry index (0..N-1)

  ; Compute Y = table_base + entry_index * 10
  REP #$30
  LDA.b $04 : AND.w #$00FF
  ASL : STA.b $00                       ; *2
  ASL #2 : CLC : ADC.b $00              ; *8 + *2 = *10
  CLC : ADC.b $08 : TAY                 ; Y = &entry[idx]
  STY.b $04                             ; stash entry ptr in $04..$05 (reusing $04)

  ; Evaluate live SRAM state -> $0C (0/1/2), $0D (cur), $0E (max)
  JSR Journal_EvalEntry_Near

  ; Spoiler-free discovery gate: mask undiscovered entries as $0C = $FF!
  LDA.l Journal_Scroll : CLC : ADC.b $0F
  JSR Journal_IsEntryDiscovered_Near : BCS .entry_disc
    LDA.b #$FF : STA.b $0C              ; $FF = UNDISCOVERED
.entry_disc

  ; Compute screen row byte offset: menu_offset(6 + slot*2, 0) = $0180 + slot*$80
  REP #$30
  LDA.b $0F : AND.w #$00FF
  XBA : LSR                             ; slot * $80
  CLC : ADC.w #menu_offset(6,0)
  STA.b $02                             ; $02 = row byte offset

  ; Check if this slot is the selected Journal_Cursor
  SEP #$20
  LDA.l Journal_Scroll : CLC : ADC.b $0F
  CMP.l Journal_Cursor : BNE .not_sel
    REP #$20
    LDX.b $02
    LDA.w #!JRN_ARROW_R : STA.w $1000+6, X ; col 3 = Gold ▶ cursor
    LDA.w #!JRN_PAL_GOLD : STA.b $06    ; highlighted row in bright Gold!
    ; Also draw Row 23 AREA detail for this selected entry (UNDISCOVERED if masked!)
    PHX
    LDX.w #menu_offset(23,3)
    LDY.w #Journal_AreaPrefixStr
    JSR Journal_DrawCStr_Near
    SEP #$20
    LDA.b $0C : BMI .sel_area_undisc
      REP #$20
      LDY.b $04 : LDA.w $0008, Y : TAY  ; area_ptr
      BRA .sel_area_draw
.sel_area_undisc
    REP #$20
    LDY.w #Journal_UndiscStr
.sel_area_draw
    LDA.w #!JRN_PAL_WHITE : STA.b $06
    JSR Journal_DrawCStr_Near
    LDA.w #!JRN_PAL_GOLD : STA.b $06
    PLX
    BRA .draw_pip
.not_sel
  ; Unselected palette: DONE/ACTV -> White, OPEN/UNDISCOVERED -> Silver-Gray
  LDA.b $0C : BEQ .pal_open
  BMI .pal_open
    REP #$20 : LDA.w #!JRN_PAL_WHITE : BRA .set_pal
.pal_open
  REP #$20 : LDA.w #!JRN_PAL_GRAY
.set_pal
  STA.b $06

.draw_pip
  LDX.b $02
  SEP #$20
  LDA.b $0C : CMP.b #$02 : BEQ .pip_done
  CMP.b #$01 : BEQ .pip_actv
    REP #$20 : LDA.w #!JRN_PIP_OPEN : BRA .store_pip
.pip_actv
    REP #$20 : LDA.w #!JRN_PIP_ACTV : BRA .store_pip
.pip_done
    REP #$20 : LDA.w #!JRN_PIP_DONE
.store_pip
  STA.w $1000+8, X                      ; col 4 = color-coded pip ■

  ; Draw entry title at col 6 ($02 + 12) — spoiler-free "------------" if undiscovered!
  LDA.b $02 : CLC : ADC.w #12 : TAX
  SEP #$20
  LDA.b $0C : BMI .title_hidden
    REP #$20
    LDY.b $04 : LDA.w $0006, Y : TAY    ; name_ptr
    BRA .title_draw
.title_hidden
  REP #$20
  LDY.w #Journal_HiddenStr
.title_draw
  JSR Journal_DrawCStr_Near

  ; Draw right-aligned status at col 23..28 ($02 + 46)
  SEP #$20
  LDA.b $0C : BMI .st_undisc            ; undiscovered -> "----" even on count rows!
  LDA.b $0E : BNE .status_count         ; multi-count entry -> "N OF M" or "DONE"
  LDA.b $0C : CMP.b #$02 : BEQ .st_done
  CMP.b #$01 : BEQ .st_actv
    REP #$20
    LDA.w #!JRN_PAL_GRAY : STA.b $06
    LDA.b $02 : CLC : ADC.w #50 : TAX   ; col 25..28 = "OPEN"
    LDY.w #Journal_OpenStr
    JSR Journal_DrawCStr_Near
    BRL .next_row
.st_undisc
    REP #$20
    LDA.w #!JRN_PAL_GRAY : STA.b $06
    LDA.b $02 : CLC : ADC.w #50 : TAX   ; col 25..28 = "----"
    LDY.w #Journal_Dash4Str
    JSR Journal_DrawCStr_Near
    BRL .next_row
.st_actv
    REP #$20
    LDA.w #!JRN_PAL_GOLD : STA.b $06
    LDA.b $02 : CLC : ADC.w #50 : TAX   ; col 25..28 = "ACTV"
    LDY.w #Journal_ActvStr
    JSR Journal_DrawCStr_Near
    BRL .next_row
.st_done
    REP #$20
    LDA.w #!JRN_PAL_GOLD : STA.b $06
    LDA.b $02 : CLC : ADC.w #50 : TAX   ; col 25..28 = "DONE"
    LDY.w #Journal_DoneStr
    JSR Journal_DrawCStr_Near
    BRL .next_row

.status_count
  ; If cur >= max, display "DONE" in Gold; else "N OF M" at col 23..28
  LDA.b $0D : CMP.b $0E : BCS .st_done
  REP #$20
  LDA.b $0D : AND.w #$00FF : BEQ .cnt_gray
    LDA.w #!JRN_PAL_WHITE : BRA .cnt_pal
.cnt_gray
  LDA.w #!JRN_PAL_GRAY
.cnt_pal
  STA.b $06
  LDA.b $02 : CLC : ADC.w #46 : TAX     ; col 23 = digit N
  LDA.b $0D : AND.w #$00FF : CLC : ADC.w #$0170 : ORA.b $06 : STA.w $1000, X
  INX #2
  LDY.w #Journal_OfStr                  ; " OF "
  JSR Journal_DrawCStr_Near
  LDA.b $0E : AND.w #$00FF : CLC : ADC.w #$0170 : ORA.b $06 : STA.w $1000, X

.next_row
  SEP #$30
  INC.b $0F
  LDA.b $0F : CMP.b $0B : BCS .rows_done
  BRL .row_loop
.rows_done
  RTS
}

; ---------------------------------------------------------
; Tab 0: STORY (Main Progression Milestones)
; ---------------------------------------------------------
Journal_DrawStoryTab_Near:
{
  ; Banner Row 4: "ESSENCES N OF 8  PEND M OF 3"
  REP #$30
  LDA.w #!JRN_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(4,3)
  LDY.w #Journal_EssBannerStr           ; "ESSENCES "
  JSR Journal_DrawCStr_Near

  SEP #$20
  LDA.l Crystals
  JSR Journal_Pop8_Near                 ; 0..8
  REP #$20 : AND.w #$00FF : CLC : ADC.w #$0170 : ORA.w #!JRN_PAL_WHITE : STA.w $1000, X
  INX #2
  LDA.w #!JRN_PAL_GOLD : STA.b $06
  LDY.w #Journal_Of8PendStr             ; " OF 8  PEND "
  JSR Journal_DrawCStr_Near

  SEP #$20
  LDA.l Pendants : AND.b #$07
  JSR Journal_Pop8_Near                 ; 0..3
  REP #$20 : AND.w #$00FF : CLC : ADC.w #$0170 : ORA.w #!JRN_PAL_WHITE : STA.w $1000, X
  INX #2
  LDA.w #!JRN_PAL_GOLD : STA.b $06
  LDY.w #Journal_Of3Str                 ; " OF 3"
  JSR Journal_DrawCStr_Near

  ; Render 12 Story milestones
  LDA.w #Journal_StoryTable : STA.b $08
  SEP #$20
  LDA.b #!JRN_STORY_CNT : STA.b $0A
  LDA.b #!JRN_VIS_LIST  : STA.b $0B
  JSR Journal_DrawListBody_Near
  RTS
}

; ---------------------------------------------------------
; Tab 1: QUESTS (18 Live SRAM Side Quests & World Tasks)
; ---------------------------------------------------------
Journal_DrawQuestsTab_Near:
{
  ; Count completed quests across all 18 entries live!
  SEP #$30
  STZ.b $03                             ; $03 = done_count (0..18)
  STZ.b $0F                             ; $0F = loop index
.cnt_loop
  REP #$30
  LDA.b $0F : AND.w #$00FF
  ASL : STA.b $00
  ASL #2 : CLC : ADC.b $00
  CLC : ADC.w #Journal_QuestTable : TAY
  JSR Journal_EvalEntry_Near            ; M=8 out, $0C = 0/1/2
  LDA.b $0C : CMP.b #$02 : BNE .cnt_next
    INC.b $03
.cnt_next
  INC.b $0F
  LDA.b $0F : CMP.b #!JRN_QUEST_CNT : BCC .cnt_loop

  ; Banner Row 4: "SIDE QUESTS DONE: NN OF 19"
  REP #$30
  LDA.w #!JRN_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(4,3)
  LDY.w #Journal_QuestBannerStr         ; "SIDE QUESTS  DONE:"
  JSR Journal_DrawCStr_Near
  LDA.w #!JRN_PAL_WHITE : STA.b $06
  SEP #$20
  LDA.b $03 : SEC                       ; zero-pad to 2 digits
  JSR Journal_DrawDec2_Near
  LDA.w #!JRN_PAL_GOLD : STA.b $06
  LDY.w #Journal_Of19Str                ; " OF 19"
  JSR Journal_DrawCStr_Near

  ; Render 19 Side Quests
  LDA.w #Journal_QuestTable : STA.b $08
  SEP #$20
  LDA.b #!JRN_QUEST_CNT : STA.b $0A
  LDA.b #!JRN_VIS_LIST  : STA.b $0B
  JSR Journal_DrawListBody_Near
  RTS
}

; ---------------------------------------------------------
; Tab 2: TRADE (Featured Active Trade Item Card + 10-Step Scrollable Chain)
; ---------------------------------------------------------
Journal_DrawTradeTab_Near:
{
  ; Read clamped active TradingQuestStep ($00..$0A) -> $0B (clear of 16-bit $02..$03!)
  SEP #$30
if !DISABLE_ITEMS == 0
  JSL TradingQuest_GetStep_Long
else
  LDA.b #$00
endif
  STA.b $0B                             ; $0B = current step (0..10)

  ; Banner Row 4: "TRADE CHAIN STEP: NN OF 10"
  REP #$30
  LDA.w #!JRN_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(4,3)
  LDY.w #Journal_TradeBannerStr         ; "TRADE CHAIN STEP: "
  JSR Journal_DrawCStr_Near
  LDA.w #!JRN_PAL_WHITE : STA.b $06
  SEP #$20
  LDA.b $0B : SEC
  JSR Journal_DrawDec2_Near
  LDA.w #!JRN_PAL_GOLD : STA.b $06
  LDY.w #Journal_Of10Str                ; " OF 10"
  JSR Journal_DrawCStr_Near

  ; Featured Card (Rows 6..9): Gold C4 frame around 2x2 Active Trade Icon at (7,4)
  ; Menu_C4_DrawEquipBox_Long expects DrawMenuItem offset = (row-4, col-4) = (3,0)
  LDX.w #menu_offset(3,0)
  LDA.w #$3400                          ; Pal 5 Gold C4 thin rounded frame
  JSL Menu_C4_DrawEquipBox_Long
if !DISABLE_ITEMS == 0
  LDX.w #menu_offset(7,4)
  JSL TradingQuest_DrawIconAt_Long
endif

  ; Row 6 col 8: "HELD: <Item Name>" (clean 8px gap above Row 8 "NEXT:")
  LDA.w #!JRN_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(6,8)
  LDY.w #Journal_HeldStr                ; "HELD: "
  JSR Journal_DrawCStr_Near
  LDA.b $0B : AND.w #$00FF : ASL : TAY
  LDA.w Journal_TradeNamePtrs, Y : TAY
  LDA.w #!JRN_PAL_WHITE : STA.b $06
  JSR Journal_DrawCStr_Near

  ; Row 8 col 8: "NEXT: <Region Hint>"
  LDA.w #!JRN_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(8,8)
  LDY.w #Journal_NextStr                ; "NEXT: "
  JSR Journal_DrawCStr_Near
  LDA.b $0B : AND.w #$00FF : ASL : TAY
  LDA.w Journal_TradeLeadPtrs, Y : TAY
  LDA.w #!JRN_PAL_WHITE : STA.b $06
  JSR Journal_DrawCStr_Near

  ; Sub-divider at Row 10 (cols 2..29)
  LDX.w #$0036
  LDA.w #$217A
.sub_div
  STA.w $1000+menu_offset(10,2), X
  DEX #2 : BPL .sub_div

  ; Scroll UP/DN indicators for 5-row chain window (rows 12,14,16,18,20)
  SEP #$30
  LDA.l Journal_Scroll : BEQ .t_no_up
    REP #$30
    LDA.w #!JRN_PAL_GOLD : STA.b $06
    LDX.w #menu_offset(11,27)
    LDY.w #Journal_UpStr
    JSR Journal_DrawCStr_Near
    SEP #$30
.t_no_up
  LDA.l Journal_Scroll : CLC : ADC.b #!JRN_VIS_TRADE
  CMP.b #!JRN_TRADE_CNT : BCS .t_no_dn
    REP #$30
    LDA.w #!JRN_PAL_GOLD : STA.b $06
    LDX.w #menu_offset(21,27)
    LDY.w #Journal_DnStr
    JSR Journal_DrawCStr_Near
    SEP #$30
.t_no_dn

  ; Loop 5 visible chain rows (slot 0..4 -> screen rows 12, 14, 16, 18, 20)
  STZ.b $0F
.t_loop
  SEP #$30
  LDA.l Journal_Scroll : CLC : ADC.b $0F
  CMP.b #!JRN_TRADE_CNT : BCC .t_ok
    BRL .t_done
.t_ok
  STA.b $04                             ; $04 = step index 0..9 (step # = $04 + 1)
  INC : STA.b $05                       ; $05 = step_num 1..10

  ; Row byte offset = menu_offset(12 + slot*2, 0) = $0300 + slot*$80
  REP #$30
  LDA.b $0F : AND.w #$00FF
  XBA : LSR
  CLC : ADC.w #menu_offset(12,0)
  STA.b $02

  ; Compare step_num ($05) vs active step ($0B):
  ;   $05 < $0B -> DONE (or $05 == $0B == 10 -> DONE)
  ;   $05 == $0B -> HELD
  ;   $05 > $0B -> LOCK (spoiler-free)
  SEP #$20
  LDA.b $05 : CMP.b $0B : BCC .st_done
  BEQ .chk_max_done
    LDA.b #$00 : BRA .st_set            ; 0 = locked
.chk_max_done
  CMP.b #!TradeStep_Max : BEQ .st_done
    LDA.b #$01 : BRA .st_set            ; 1 = held
.st_done
  LDA.b #$02                            ; 2 = done
.st_set
  STA.b $0C

  ; Cursor highlight + Row 23 AREA detail
  LDA.b $04 : CMP.l Journal_Cursor : BNE .t_not_sel
    REP #$20
    LDX.b $02
    LDA.w #!JRN_ARROW_R : STA.w $1000+6, X
    LDA.w #!JRN_PAL_GOLD : STA.b $06
    ; Row 23 CLUE detail for highlighted trade step
    LDX.w #menu_offset(23,3)
    LDY.w #Journal_CluePrefixStr
    JSR Journal_DrawCStr_Near
    LDA.b $0C : AND.w #$00FF : BEQ .area_locked
      LDA.b $05 : AND.w #$00FF : ASL : TAY
      LDA.w Journal_TradeLeadPtrs, Y : TAY
      BRA .area_draw
    .area_locked
      LDY.w #Journal_UndiscStr
    .area_draw
    LDA.w #!JRN_PAL_WHITE : STA.b $06
    JSR Journal_DrawCStr_Near
    LDA.w #!JRN_PAL_GOLD : STA.b $06
    BRA .t_pip
.t_not_sel
  REP #$20
  LDA.b $0C : AND.w #$00FF : BEQ .t_pal_gray
    LDA.w #!JRN_PAL_WHITE : BRA .t_pal_set
.t_pal_gray
  LDA.w #!JRN_PAL_GRAY
.t_pal_set
  STA.b $06

.t_pip
  LDX.b $02
  SEP #$20
  LDA.b $0C : CMP.b #$02 : BEQ .tp_done
  CMP.b #$01 : BEQ .tp_held
    REP #$20 : LDA.w #!JRN_PIP_OPEN : BRA .tp_store
.tp_held
    REP #$20 : LDA.w #!JRN_PIP_ACTV : BRA .tp_store
.tp_done
    REP #$20 : LDA.w #!JRN_PIP_DONE
.tp_store
  STA.w $1000+8, X

  ; Draw 2-digit step number "01".."10" at col 6 ($02 + 12)
  LDA.b $02 : CLC : ADC.w #12 : TAX
  SEP #$20
  LDA.b $05 : SEC
  JSR Journal_DrawDec2_Near

  ; Draw item name at col 9 ($02 + 18) — spoiler-free "------------" if locked!
  LDA.b $02 : CLC : ADC.w #18 : TAX
  SEP #$20
  LDA.b $0C : BNE .t_show_name
    REP #$20
    LDY.w #Journal_HiddenStr
    JSR Journal_DrawCStr_Near
    BRA .t_status
.t_show_name
  REP #$20
  LDA.b $05 : AND.w #$00FF : ASL : TAY
  LDA.w Journal_TradeNamePtrs, Y : TAY
  JSR Journal_DrawCStr_Near

.t_status
  SEP #$20
  LDA.b $0C : CMP.b #$02 : BEQ .ts_done
  CMP.b #$01 : BEQ .ts_held
    REP #$20
    LDA.w #!JRN_PAL_GRAY : STA.b $06
    LDA.b $02 : CLC : ADC.w #50 : TAX
    LDY.w #Journal_Dash4Str
    JSR Journal_DrawCStr_Near
    BRA .t_next
.ts_held
    REP #$20
    LDA.w #!JRN_PAL_GOLD : STA.b $06
    LDA.b $02 : CLC : ADC.w #50 : TAX
    LDY.w #Journal_HeldTagStr
    JSR Journal_DrawCStr_Near
    BRA .t_next
.ts_done
    REP #$20
    LDA.w #!JRN_PAL_GOLD : STA.b $06
    LDA.b $02 : CLC : ADC.w #50 : TAX
    LDY.w #Journal_DoneStr
    JSR Journal_DrawCStr_Near

.t_next
  SEP #$30
  INC.b $0F
  LDA.b $0F : CMP.b #!JRN_VIS_TRADE : BCS .t_done
  BRL .t_loop
.t_done
  RTS
}

; ---------------------------------------------------------
; Part 5: Compact Functional Data Tables (Bank $2E)
; Strictly existing area/item/quest UI labels — zero story/lore prose.
; Uses pushtable : cleartable so Menu/menu_text.asm's custom character table
; NEVER shifts our 1-byte ASCII strings!
; ---------------------------------------------------------
pushtable
cleartable

; UI chrome strings (null-terminated standard ASCII)
Journal_Tab0Str:        db "STORY",0
Journal_Tab1Str:        db "QUESTS",0
Journal_Tab2Str:        db "TRADE",0
Journal_LegendStr:      db "L.R:TAB  UD:MOVE  B:BACK",0
Journal_AreaPrefixStr:  db "AREA: ",0
Journal_CluePrefixStr:  db "CLUE: ",0
Journal_EssBannerStr:   db "ESSENCE ",0
Journal_Of8PendStr:     db " OF 8 PEND ",0
Journal_Of3Str:         db " OF 3",0
Journal_QuestBannerStr: db "SIDE QUESTS DONE: ",0
Journal_Of19Str:        db " OF 19",0
Journal_TradeBannerStr: db "TRADE CHAIN STEP: ",0
Journal_Of10Str:        db " OF 10",0
Journal_HeldStr:        db "HELD: ",0
Journal_NextStr:        db "NEXT: ",0
Journal_DoneStr:        db "DONE",0
Journal_ActvStr:        db "ACTV",0
Journal_OpenStr:        db "OPEN",0
Journal_HeldTagStr:     db "HELD",0
Journal_Dash4Str:       db "----",0
Journal_OfStr:          db " OF ",0
Journal_UpStr:          db "UP",0
Journal_DnStr:          db "DN",0
Journal_HiddenStr:      db "------------",0
Journal_UndiscStr:      db "UNDISCOVERED",0

; Tab 0: STORY Milestones (13 canon entries x 10 bytes = 130 B)
; Power, Wisdom, Courage shrines are separate events; D7 = Dread Galleon;
; Sky Islands removed as pseudo-dungeon (Aether Spire = D8).
; Format: dw sram_addr_lo : db mode, param1, param2, 0 : dw name_ptr, area_ptr
Journal_StoryTable:
  dw MakuTreeQuest&$FFFF : db 0, !MakuTree_Met, 0, 0             : dw .n00, .a00
  dw Crystals&$FFFF      : db 0, !Crystal_D1_MushroomGrotto,0,0  : dw .n01, .a01
  dw Crystals&$FFFF      : db 0, !Crystal_D2_TailPalace, 0, 0    : dw .n02, .a02
  dw Crystals&$FFFF      : db 0, !Crystal_D3_KalyxoCastle, 0, 0  : dw .n03, .a03
  dw Pendants&$FFFF      : db 4, 4, 0, 0                         : dw .n04, .a04
  dw Crystals&$FFFF      : db 0, !Crystal_D4_ZoraTemple, 0, 0    : dw .n05, .a05
  dw Crystals&$FFFF      : db 0, !Crystal_D5_GlaciaEstate, 0, 0  : dw .n06, .a06
  dw Pendants&$FFFF      : db 4, 5, 0, 0                         : dw .n07, .a07
  dw Crystals&$FFFF      : db 0, !Crystal_D6_GoronMines, 0, 0    : dw .n08, .a08
  dw Crystals&$FFFF      : db 0, !Crystal_D7_DragonShip, 0, 0    : dw .n09, .a09
  dw Pendants&$FFFF      : db 4, 6, 0, 0                         : dw .n10, .a10
  dw Crystals&$FFFF      : db 0, !Crystal_D8_Sky, 0, 0           : dw .n11, .a11
  dw MakuTreeQuest&$FFFF : db 0, !MakuTree_HasSeed, 0, 0         : dw .n12, .a12
assert (pc()-Journal_StoryTable) == !JRN_STORY_CNT*10

.n00 db "MAKU TREE",0
.n01 db "MUSHROOM GROTTO",0
.n02 db "TAIL PALACE",0
.n03 db "KALYXO CASTLE",0
.n04 db "SHRINE OF WISDOM",0
.n05 db "ZORA TEMPLE",0
.n06 db "GLACIA ESTATE",0
.n07 db "SHRINE OF POWER",0
.n08 db "GORON MINES",0
.n09 db "DREAD GALLEON",0
.n10 db "SHRINE OF COURAGE",0
.n11 db "AETHER SPIRE",0
.n12 db "MAKU SEED",0

.a00 db "LAND OF TREE",0
.a01 db "TOADSTOOL WOODS",0
.a02 db "TAIL POND",0
.a03 db "KALYXO CASTLE",0
.a04 db "ZORA COAST",0
.a05 db "SUNKEN CITY",0
.a06 db "SNOW MOUNTAIN",0
.a07 db "MT. CRENEL",0
.a08 db "GORON MINES",0
.a09 db "LYRA SEA",0
.a10 db "COURAGE JUNGLE",0
.a11 db "SKY TOWER",0
.a12 db "FORTRESS OF SECRETS",0

; Tab 1: QUESTS & Collections (19 entries x 10 bytes = 190 B)
; Spoiler-free: unstarted entries stay masked until discovered/started!
Journal_QuestTable:
  dw SideQuestProgress2&$FFFF    : db 0, !SideQuest2_RanchGirl, 0, 0      : dw .q00, .r00
  dw WaywardQuestFlags&$FFFF     : db 0, !WaywardQuest_AnjuDone, 0, 0     : dw .q01, .r01
  dw WaywardQuestFlags&$FFFF     : db 2, !WaywardQuest_PostDone, $06, 0   : dw .q02, .r02
  dw WaywardQuestFlags&$FFFF     : db 0, !WaywardQuest_CarpDone, 0, 0     : dw .q03, .r03
  dw RichardQuestFlags&$FFFF     : db 2, !Richard_Rewarded, $07, 0        : dw .q04, .r04
  dw KorokCoveQuestFlags&$FFFF   : db 3, !KorokCove_FoundMask, 5, 0       : dw .q05, .r05
  dw MagicBeanProgress&$FFFF     : db 4, 0, 4, 0                          : dw .q06, .r06
  dw GaroQuestFlags&$FFFF        : db 2, !GaroQuest_Complete, $0F, 0      : dw .q07, .r07
  dw CrescentGearFlags&$FFFF     : db 2, !Crescent_QuestComplete,$0F,0    : dw .q08, .r08
  dw EonGoronQuest&$FFFF         : db 2, $A0, $1F, 0                      : dw .q09, .r09
  dw SideQuestProgress2&$FFFF    : db 0, $80, 0, 0                        : dw .q10, .r10
  dw SideQuestProgress&$FFFF     : db 0, !SideQuest_SwapDiamond, 0, 0     : dw .q11, .r11
  dw $F439                       : db 0, $01, 0, 0                        : dw .q12, .r12
  dw DekuVillageQuestFlags&$FFFF : db 2, !DekuVillage_KingBlessed, $07, 0 : dw .q13, .r13
  dw DekuMask&$FFFF              : db 4, 1, 9, 0                          : dw .q14, .r14
  dw Flute&$FFFF                 : db 4, 2, 6, 0                          : dw .q15, .r15
  dw MAGICRINGS&$FFFF            : db 4, 3, 9, 0                          : dw .q16, .r16
  dw ScrollsFound&$FFFF          : db 3, $FF, 8, 0                        : dw .q17, .r17
  dw TingleMaps&$FFFF            : db 3, $FF, 8, 0                        : dw .q18, .r18
assert (pc()-Journal_QuestTable) == !JRN_QUEST_CNT*10

.q00 db "RANCH OCARINA",0
.q01 db "ANJU CUCCOS",0
.q02 db "POSTMAN PARCEL",0
.q03 db "CARPENTER TEST",0
.q04 db "FIND RICHARD!!!",0
.q05 db "KOROK COVE",0
.q06 db "MAGIC BEANS",0
.q07 db "GARO WATCHMAN",0
.q08 db "CRESCENT CAMP",0
.q09 db "EON GORON CAMP",0
.q10 db "RANCH ARCHERY",0
.q11 db "SWAP DIAMOND",0
.q12 db "KING OF LIONS",0
.q13 db "DEKU CANOPY TRIAL",0
.q14 db "MASKS FOUND",0
.q15 db "OCARINA SONGS",0
.q16 db "MAGIC RINGS",0
.q17 db "SECRET SCROLLS",0
.q18 db "TINGLE MAPS",0

.r00 db "LOOM RANCH",0
.r01 db "WAYWARD VILLAGE",0
.r02 db "VILLAGE TO RANCH",0
.r03 db "WAYWARD VILLAGE",0
.r04 db "WAYWARD VILLAGE",0
.r05 db "KOROK COVE",0
.r06 db "KALYXO BEAN SPOTS",0
.r07 db "RED ROCK DESERT",0
.r08 db "CRESCENT ATOLL",0
.r09 db "EON ABYSS",0
.r10 db "LOOM RANCH",0
.r11 db "EON ABYSS",0
.r12 db "ZORA QUAY",0
.r13 db "DEKU VILLAGE",0
.r14 db "KALYXO",0
.r15 db "KALYXO",0
.r16 db "RING APPRAISER",0
.r17 db "ANCIENT RUINS",0
.r18 db "TINGLE MAPS",0

; Tab 2: TRADE Names & Spoiler-Free Character Clues (Steps $00..$0A, <= 14 chars)
Journal_TradeNamePtrs:
  dw .tn00, .tn01, .tn02, .tn03, .tn04, .tn05, .tn06, .tn07, .tn08, .tn09, .tn10
.tn00 db "NONE YET",0
.tn01 db "YOSHI DOLL",0
.tn02 db "VELVET CLOAK",0
.tn03 db "POCKET WATCH",0
.tn04 db "GHOST SHROOM",0
.tn05 db "CHATEAU BREW",0
.tn06 db "SECRET DIARY",0
.tn07 db "LOST MELODY",0
.tn08 db "OWL QUILL",0
.tn09 db "MOTH LANTERN",0
.tn10 db "SECRETS SEAL",0

Journal_TradeLeadPtrs:
  dw .tl00, .tl01, .tl02, .tl03, .tl04, .tl05, .tl06, .tl07, .tl08, .tl09, .tl10
.tl00 db "MASK COLLECTOR",0
.tl01 db "VILLAGE CHILD",0
.tl02 db "CHILLY RANCHER",0
.tl03 db "WOODS SEEKER",0
.tl04 db "BREWMASTER",0
.tl05 db "WEARY TRAVELER",0
.tl06 db "HIDDEN SCHOLAR",0
.tl07 db "COASTAL SINGER",0
.tl08 db "FOREST KEEPER",0
.tl09 db "TOWER WATCHER",0
.tl10 db "CHAIN COMPLETE",0

pulltable
