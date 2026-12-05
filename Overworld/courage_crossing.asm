; ============================================================================
; Overworld/courage_crossing.asm — Shrine of Courage boardwalk over/under crossing
;
; Courage island (special overworld parent $A6, origin $0C00/$0800). The north-
; south boardwalk (cols 32..33) crosses an east-west forest trail (rows 26..27,
; cols 26..39). Link is either on the deck (upper) or on the trail (lower):
;
;   level    feet centre ($22+8, $20+16) on a deck-only cell  -> upper
;            feet centre on a trail-only cell                 -> lower
;            feet centre on a crossing cell (rows 26..27, cols 32..33) -> keep
;   walls    upper: cols 31 and 34, rows 25..28 are solid ($02)
;            lower: deck rows 25 and 28, cols 32..33 are solid ($02)
;   drawing  lower: deck cells rows 25..27, cols 32..33 are redrawn with the
;            BG priority bit ($2000) so the deck covers Link (OAM priority 2);
;            upper: redrawn normally. Map16 IDs in $7E2000 never change.
;
; The deck tiles are redrawn from the live Map16 ID through the normal
; Overworld_DrawMap16_Persist path; only the queued VRAM words gain $2000.
; No new Tile16 definitions, no ROM map data, no SRAM.
;
; Host: Bank $67 tail, incsrc'd from Overworld/courage_island_gate.asm.
; ============================================================================

!COURAGE_CROSSING_DEFINED = 1

; Volatile WRAM byte in vanilla-free UNUSED_7FF180, between HeavySword
; ($7FF3D0-$7FF3D2) and the KORL block ($7FF3D4-$7FF3F3). Not saved.
;   bit0 = Link on the lower trail
;   bit7 = deck tilemap state known (cleared whenever the crossing is off screen)
;   bit6 = deck currently drawn above Link (BG priority)
CourageCrossing_State = $7FF3D3

!CourageCrossing_LevelTop   = $0980 ; row 24 top    ($0800 + 24*16)
!CourageCrossing_LevelRows  = $0060 ; rows 24..29
!CourageCrossing_LevelLeft  = $0DA0 ; col 26 left   ($0C00 + 26*16)
!CourageCrossing_LevelCols  = $00E0 ; cols 26..39
!CourageCrossing_ProbeTop   = $0990 ; row 25 top    ($0800 + 25*16)
!CourageCrossing_ProbeCol8  = $01BE ; col 31 left / 8 (($0C00 + 31*16) >> 3)

; ----------------------------------------------------------------------------
; Frame tick. Called from CourageGate_FrameTick on Courage island only
; (module $09, $1B|$11|$14 == 0, $040A == $00A6).
; Entry/exit: M=X=16, DBR=$00, DP=$0000. Clobbers A, X, Y. Preserves $00/$02/$0C.
; ----------------------------------------------------------------------------
CourageCrossing_Tick:
{
  ; 1. Level from Link's foot centre.
  LDA.b $20 : CLC : ADC.w #$0010
  SEC : SBC.w #!CourageCrossing_LevelTop
  CMP.w #!CourageCrossing_LevelRows : BCS .level_done
  LSR #4 : TAY                               ; 0..5 = rows 24..29
  LDA.b $22 : CLC : ADC.w #$0008
  SEC : SBC.w #!CourageCrossing_LevelLeft
  CMP.w #!CourageCrossing_LevelCols : BCS .level_done
  LSR #4 : TAX                               ; 0..13 = cols 26..39
  SEP #$20
  CPX.w #$0006 : BCC .trail_column
  CPX.w #$0008 : BCS .trail_column
  ; Deck columns 32..33: rows 24, 25, 28, 29 are deck-only.
  CPY.w #$0002 : BEQ .level_done8
  CPY.w #$0003 : BEQ .level_done8
  LDA.l CourageCrossing_State : AND.b #$FE : STA.l CourageCrossing_State
  BRA .level_done8
.trail_column
  ; Trail columns 26..31 and 34..39: rows 25..28 are trail-only.
  CPY.w #$0000 : BEQ .level_done8
  CPY.w #$0005 : BEQ .level_done8
  LDA.l CourageCrossing_State : ORA.b #$01 : STA.l CourageCrossing_State
.level_done8
  REP #$20
.level_done

  ; 2. Redraw only while the crossing ($0E00..$0E1F, $0990..$09BF) is on screen,
  ;    so the VRAM stripe never aliases across the 512px tilemap page.
  LDA.w #$0E20 : SEC : SBC.b $E2 : CMP.w #$0120 : BCS .hidden
  LDA.w #$09C0 : SEC : SBC.b $E8 : CMP.w #$0110 : BCS .hidden

  ; 3. Redraw when the drawn state is unknown or wrong, and every 64 frames
  ;    (heals a tilemap rebuilt by a menu or the world map).
  SEP #$20
  LDA.l CourageCrossing_State : BPL .redraw
  AND.b #$41 : BEQ .maybe_refresh
  CMP.b #$41 : BNE .redraw
.maybe_refresh
  LDA.b $1A : AND.b #$3F : BEQ .redraw
  REP #$30
  RTL

.hidden
  SEP #$20
  LDA.l CourageCrossing_State : AND.b #$01 : STA.l CourageCrossing_State
  REP #$30
  RTL

.redraw
  REP #$30
  LDX.b $00 : PHX : LDX.b $02 : PHX : LDX.b $0C : PHX
  LDY.w #$000A                               ; 6 cells, word index
.next_cell
  PHY
  TYX : LDA.l CourageCrossing_DeckOffsets, X : TAX
  LDA.w $1000 : PHA                          ; stripe entry this cell will use
  LDA.l $7E2000, X                           ; live Map16 ID (unchanged)
  JSL Overworld_DrawMap16_Persist
  REP #$30
  PLY
  LDA.l CourageCrossing_State : AND.w #$0001 : BEQ .cell_done
  LDA.w $1006, Y : ORA.w #$2000 : STA.w $1006, Y
  LDA.w $1008, Y : ORA.w #$2000 : STA.w $1008, Y
  LDA.w $100E, Y : ORA.w #$2000 : STA.w $100E, Y
  LDA.w $1010, Y : ORA.w #$2000 : STA.w $1010, Y
.cell_done
  PLY
  DEY #2 : BPL .next_cell
  PLX : STX.b $0C : PLX : STX.b $02 : PLX : STX.b $00

  SEP #$20
  LDA.l CourageCrossing_State : AND.b #$01 : BEQ .drawn_upper
  ORA.b #$40
.drawn_upper
  ORA.b #$80 : STA.l CourageCrossing_State
  LDA.b #$01 : STA.b $14
  REP #$30
  RTL
}

; $7E2000 offsets ((row * 64 + col) * 2) of the deck cells drawn above Link.
CourageCrossing_DeckOffsets:
  dw $0CC0, $0CC2 ; row 25, cols 32..33
  dw $0D40, $0D42 ; row 26
  dw $0DC0, $0DC2 ; row 27

; ----------------------------------------------------------------------------
; Collision filter. Called from Link_LookupTileType_Fast after the tile type
; lookup, only when $040A == $A6.
; Entry: M=X=8, A = tile type, DP $00 = probe Y px, $02 = probe X px >> 3.
; Exit:  M=X=8, A = tile type ($02 for a level wall). Clobbers X. Preserves
;        $00/$02/$06/$07 (Deku hover filter reads $06/$07 afterwards).
; ----------------------------------------------------------------------------
CourageCrossing_FilterTileType:
{
  PHA
  REP #$20
  LDA.b $00 : SEC : SBC.w #!CourageCrossing_ProbeTop
  CMP.w #$0040 : BCS .keep                   ; rows 25..28 only
  LSR #2 : AND.w #$000C : PHA                ; row * 4
  LDA.b $02 : SEC : SBC.w #!CourageCrossing_ProbeCol8
  CMP.w #$0008 : BCS .keep_pop               ; cols 31..34 only
  LSR : ORA $01, S : TAX                     ; row * 4 + col (0..15)
  PLA
  SEP #$20
  LDA.l CourageCrossing_State : LSR : BCC .lookup
  TXA : ORA.b #$10 : TAX                     ; lower level half of the table
.lookup
  LDA.l CourageCrossing_WallTable, X : BEQ .keep8
  PLA
  LDA.b #$02
  RTL
.keep_pop
  PLA
.keep
  SEP #$20
.keep8
  PLA
  RTL
}

; Index = level * 16 + (row - 25) * 4 + (col - 31). 1 = solid wall.
CourageCrossing_WallTable:
  ; upper (on the deck): cols 31 and 34 beside the deck, rows 25..28
  db 1, 0, 0, 1
  db 1, 0, 0, 1
  db 1, 0, 0, 1
  db 1, 0, 0, 1
  ; lower (on the trail): the deck ends above and below the crossing
  db 0, 1, 1, 0
  db 0, 0, 0, 0
  db 0, 0, 0, 0
  db 0, 1, 1, 0
