;===========================================================
; Lost Woods ($29) & Glacier Mist / Lost Sea ($BD) Loop Puzzles
;
; Lost Woods — LW $29 (Small 1x1):
;   East  $2A : free return to Forest Glade
;   North $21 : SE quadrant of Large $18 (ByScreen Up = +$2040)
;   South $31 : NE quadrant of Wide $30  (ByScreen Down = +$1840)
;   West  $28 : Small 1x1                (ByScreen Left = +$0040)
;   Combo: N($21) -> W($28) -> S($31) -> W($28) exits West to $28 with chime.
;
; Glacier Mist (Lost Sea) — SW $BD (Twin-Isle / Tower Island S, Small 1x1):
;   South     : hard-blocked by edge_guard.asm (row 7 outer edge, solid reef)
;   North $B5 : ALWAYS exits freely (clears combo; zero trap at any step!)
;   West  $BC : free return at Combo==0; mist-loops cleanly (x=0->31 open water)
;               when Combo>0 (advances on steps 1 & 2, resets on step 3)
;   East  $BE : Frost Glacier W — mist-loops on steps 0/1/2 (blocks KoRL
;               brute-force!); completes combo on step 3 with chime into $BE!
;   Combo: E($BE) -> W($BC) -> W($BC) -> E($BE) exits East to $BE with chime.
;
; Self-loop $84 invariant:
;   OverworldHandleTransitions ($02A9C4) has already applied
;   `$84 = ($84 & Mask[dir]) + ByScreen[dst_cell, dir]` using the neighbor's
;   size/quadrant BEFORE calling Oracle_LostWoods. On any self-loop back onto
;   a Small 1x1 area, $84 must be clamped back to the exact Small-to-Small
;   tilemap delta so $84 never carries stale +$0040/+$1000 quadrant offsets
;   into subsequent screens (e.g. $29 -> $2A -> Large 2x2 $23 Wayward Village).
;===========================================================

!NorthArea    = #$21
!WestArea     = #$28
!SouthArea    = #$31
!EastArea     = #$2A

!LS_Area      = #$BD
!LS_North     = #$B5
!LS_West      = #$BC
!LS_East      = #$BE

!ComboCounter = $1CF7 ; shared combo counter (cleared on every non-puzzle exit/entry)

; ==========================================================

; Gets the small/large map true ID of the current screen
Overworld_ActualScreenID = $02A5EC

; Entry: M=8, X=8, D=$0000, DBR=$02, A = old $8A, X = destination cell ($04>>1).
;        $00 holds transition direction bitmask ($01/$02/$04/$08) — MUST preserve!
; Exit:  M=8, X=8, A = new parent area ID, $00 preserved, stack balanced.
org $A0F000
LostWoods:
{
  ; Dispatch puzzle areas ($29 Lost Woods, $BD Glacier Mist / Lost Sea)
  LDA.b $8A
  CMP.b #$29 : BEQ begincode
  CMP.b !LS_Area : BNE +
    JMP lost_sea
  +

  ; Else, return standard area ID (allow normal entry)
  if !SPECIAL_OVERWORLD_NATIVE == 1
  LyraCall_Parent_0 = pc()
  JSL.l Lyra_ReadParent
  else
  LDA.l Pool_Overworld_ActualScreenID_New, X
  endif
  STZ !ComboCounter
  RTL

  normalfinish:
    if !SPECIAL_OVERWORLD_NATIVE == 1
    LyraCall_Parent_1 = pc()
    JSL.l Lyra_ReadParent
    else
    LDA.l Pool_Overworld_ActualScreenID_New, X
    endif
    STZ !ComboCounter
    RTL

  ; ----------------------------------------------------------
  ; Lost Woods ($29): N($21) -> W($28) -> S($31) -> W($28)
  ; ----------------------------------------------------------
  begincode:
    ; Return freely to Forest Glade ($2A)
    CPX !EastArea : BEQ normalfinish

    LDA !ComboCounter
    BNE .combo1
      CPX !NorthArea : BNE RESOLVE_INCORRECT
      JMP UP_CORRECT

  .combo1:
    CMP #$01 : BNE .combo2
      CPX !WestArea : BNE RESOLVE_INCORRECT
      JMP LEFT_CORRECT

  .combo2:
    CMP #$02 : BNE .combo3
      CPX !SouthArea : BNE RESOLVE_INCORRECT
      JMP DOWN_CORRECT

  .combo3:
    ; Step 3: West ($28) completes the combo and exits with chime
    CMP #$03 : BNE RESOLVE_INCORRECT
      CPX !WestArea : BNE RESOLVE_INCORRECT
      LDA #$1B : STA $012F ; play fanfare
      JMP normalfinish

  RESOLVE_INCORRECT:
    STZ !ComboCounter
    CPX !NorthArea : BNE + : JMP CASE_UP   : +
    CPX !WestArea  : BNE + : JMP CASE_LEFT : +
    JMP CASE_DOWN

  ; ----------------------------------------------------------
  ; Glacier Mist / Lost Sea ($BD): E($BE) -> W($BC) -> W($BC) -> E($BE)
  ;   - North ($B5) ALWAYS exits freely at any combo state (zero trap).
  ;   - West ($BC) exits freely at Combo==0 (casual Stele visits unaffected).
  ;   - All mist loops use open-water E<->W wraps (x=31<->0); row-7 S stays sealed.
  ; ----------------------------------------------------------
  lost_sea:
    CPX !LS_North : BNE +
      JMP normalfinish
    +
    LDA !ComboCounter
    BNE .ls_combo1
      CPX !LS_West : BNE +
        JMP normalfinish
      +
      CPX !LS_East : BNE LS_INCORRECT
      JMP RIGHT_CORRECT

  .ls_combo1:
    CMP #$01 : BNE .ls_combo2
      CPX !LS_West : BNE LS_INCORRECT
      JMP LEFT_CORRECT

  .ls_combo2:
    CMP #$02 : BNE .ls_combo3
      CPX !LS_West : BNE LS_INCORRECT
      JMP LEFT_CORRECT

  .ls_combo3:
    ; Step 3: East ($BE Frost Glacier W) exits with chime.
    CMP #$03 : BNE LS_INCORRECT
      CPX !LS_East : BNE LS_INCORRECT
      LDA #$1B : STA $012F ; play fanfare
      JMP normalfinish

  LS_INCORRECT:
    STZ !ComboCounter
    CPX !LS_West : BNE + : JMP CASE_LEFT : +
    JMP CASE_RIGHT

  ; ----------------------------------------------------------
  ; Shared Small 1x1 self-loop coordinate shifts + exact $84 clamps
  ; ----------------------------------------------------------
  DOWN_CORRECT:
  {
    INC !ComboCounter
    CASE_DOWN:
    DEC $21
    DEC $21
    DEC $E7
    DEC $E7
    DEC $E9
    DEC $E9
    DEC $0611
    DEC $0611
    DEC $0613
    DEC $0613
    LDA $0700
    SEC
    SBC #$10
    STA $0700
    ; Exact Small-to-Small Down tilemap delta: ($84 & $003F) | $1800
    REP #$20
    LDA.b $84 : AND.w #$003F : ORA.w #$1800 : STA.b $84
    SEP #$20
    JMP all
  }

  UP_CORRECT:
  {
    INC !ComboCounter
    CASE_UP:
    INC $21
    INC $21
    INC $E7
    INC $E7
    INC $E9
    INC $E9
    INC $0611
    INC $0611
    INC $0613
    INC $0613
    LDA $0700
    CLC
    ADC #$10
    STA $0700
    ; Exact Small-to-Small Up tilemap delta: ($84 & $003F) | $1000
    REP #$20
    LDA.b $84 : AND.w #$003F : ORA.w #$1000 : STA.b $84
    SEP #$20
    JMP all
  }

  LEFT_CORRECT:
  {
    INC !ComboCounter
    CASE_LEFT:
    INC $23
    INC $23
    INC $E1
    INC $E1
    INC $E3
    INC $E3
    INC $0615
    INC $0615
    INC $0617
    INC $0617
    INC $0700
    INC $0700
    ; Exact Small-to-Small Left tilemap delta:
    ; Large/Wide West neighbors added +$0080 (bit 6 clear, carrying +$0080 into row);
    ; Small/Tall West neighbors added +$0040 (bit 6 set, row intact).
    REP #$20
    LDA.b $84 : BIT.w #$0040 : BNE +
      SEC : SBC.w #$0080
    +
    AND.w #$0F80 : ORA.w #$0040 : STA.b $84
    SEP #$20
    JMP all
  }

  RIGHT_CORRECT:
  {
    INC !ComboCounter
    CASE_RIGHT:
    DEC $23
    DEC $23
    DEC $E1
    DEC $E1
    DEC $E3
    DEC $E3
    DEC $0615
    DEC $0615
    DEC $0617
    DEC $0617
    DEC $0700
    DEC $0700
    ; Exact Small-to-Small Right tilemap delta: ($84 & $0F80) | $0060
    REP #$20
    LDA.b $84 : AND.w #$0F80 : ORA.w #$0060 : STA.b $84
    SEP #$20
  }

  all:
  {
    LDA.b $8A ; loop back to the same parent area
    RTL
  }
}

; =============================================================================
; LostWoods_RecalculateScroll (debug warp helper used by Util/item_cheat.asm)
; =============================================================================
; Recalculates BG1/BG2 scroll registers from Link's current coordinates ($20/$22)
; clamped to camera bounds ($0600-$0606).
; Entry/Exit: M=8, X unchanged, DBR preserved; A clobbered.
;   $E0/$E1 = BG1H (16-bit), $E2/$E3 = BG2H (16-bit)
;   $E6/$E7 = BG1V (16-bit), $E8/$E9 = BG2V (16-bit)
; =============================================================================
LostWoods_RecalculateScroll:
{
  PHB : PHK : PLB
  REP #$20

  ; Y scroll = clamp($20 - $0070, $0600, $0602)
  LDA.b $20
  SEC : SBC.w #$0070
  CMP.w $0600 : BCS .y_above_min
    LDA.w $0600
  .y_above_min
  CMP.w $0602 : BCC .y_below_max
    LDA.w $0602
  .y_below_max
  STA.b $E6
  STA.b $E8

  ; X scroll = clamp($22 - $0080, $0604, $0606)
  LDA.b $22
  SEC : SBC.w #$0080
  CMP.w $0604 : BCS .x_above_min
    LDA.w $0604
  .x_above_min
  CMP.w $0606 : BCC .x_below_max
    LDA.w $0606
  .x_below_max
  STA.b $E0
  STA.b $E2

  SEP #$20
  PLB
  RTL
}
