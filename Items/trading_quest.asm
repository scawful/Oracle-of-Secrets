; =========================================================
; Yoshi Doll Trading Quest Core Engine (Bank $66)
; =========================================================
; Mechanical chain state ($7EF43D, steps $00..$0A), HUD/menu
; icon lookup (Step 1 = preserved Yoshi Doll $14B-$14E),
; reusable oddball NPC trade helpers, and Map & Spoils page
; status card renderer (rows 9..10, cols 6..22).
;
; LoROM Bank $66 ($668000-$66FFFF) does NOT mirror low WRAM
; ($7E0000-$7E1FFF) or hardware I/O into $0000-$7FFF.
; Every routine here avoids PHK : PLB and accesses SRAM,
; WRAM tilemaps, and ROM tables via explicit 24-bit long
; (.l) addressing so callers work safely from any DBR.
; =========================================================

pushpc
org $668000 ; @manifest-org-bank=$66

; ---------------------------------------------------------
; Clamp raw step byte in A to $00..!TradeStep_Max.
; Out-of-range values (>= !TradeStep_Max+1) become $00.
; In/out: M=8, X/Y untouched.
; ---------------------------------------------------------
TradingQuest_ClampStep_Near:
{
  CMP.b #!TradeStep_Max+1 : BCC .valid
    LDA.b #!TradeStep_None
  .valid
  ORA.b #$00
  RTS
}

; ---------------------------------------------------------
; Read current Trading Quest step from SRAM ($7EF43D).
; In:  any M/X, any DBR.
; Out: M=8 (X/Y width & values preserved), C clear,
;      A = clamped step ($00..!TradeStep_Max), Z=1 iff $00.
; ---------------------------------------------------------
TradingQuest_GetStep_Long:
{
  SEP #$20
  LDA.l TradingQuestStep
  JSR TradingQuest_ClampStep_Near
  CLC
  RTL
}

; ---------------------------------------------------------
; Start chain at Step 1 (Yoshi Doll) when clamped step == $00.
; Idempotent when already active or complete ($01..$0A).
; In:  any M/X, any DBR.
; Out: M=8 (X/Y preserved),
;      C set   = started ($00 -> $01), A = $01
;      C clear = already active/complete, A = current step.
; ---------------------------------------------------------
TradingQuest_Start_Long:
{
  SEP #$20
  LDA.l TradingQuestStep
  JSR TradingQuest_ClampStep_Near
  BNE .already_started
    LDA.b #!TradeStep_YoshiDoll
    STA.l TradingQuestStep
    SEC
    RTL
  .already_started
  CLC
  RTL
}

; ---------------------------------------------------------
; Check whether Link currently holds `required_step`.
; Rejects $00 (!TradeStep_None) and >= !TradeStep_Max ($0A).
; In:  A = required_step (8-bit), any M/X, any DBR.
; Out: M=8 (X/Y preserved),
;      C set,   A = $01 (Z=0) if valid trade match
;      C clear, A = $00 (Z=1) otherwise.
; ---------------------------------------------------------
TradingQuest_CanTrade_Long:
{
  SEP #$20
  CMP.b #!TradeStep_YoshiDoll : BCC .no
  CMP.b #!TradeStep_Max : BCS .no
  PHA
  LDA.l TradingQuestStep
  JSR TradingQuest_ClampStep_Near
  CMP 1,S : BNE .mismatch
    PLA
    LDA.b #$01
    SEC
    RTL
  .mismatch
  PLA
.no
  LDA.b #$00
  CLC
  RTL
}

; ---------------------------------------------------------
; Advance TradingQuestStep by +1 up to !TradeStep_Max ($0A).
; Out-of-range garbage (> !TradeStep_Max) sanitizes to $00
; without promoting to an unearned step.
; In:  any M/X, any DBR.
; Out: M=8 (X/Y preserved),
;      C set   = advanced, A = new step ($01..$0A)
;      C clear = already at $0A or garbage sanitized to $00.
; ---------------------------------------------------------
TradingQuest_Advance_Long:
{
  SEP #$20
  LDA.l TradingQuestStep
  CMP.b #!TradeStep_Max : BCC .can_inc
    BEQ .at_max
      LDA.b #!TradeStep_None
      STA.l TradingQuestStep
      CLC
      RTL
    .at_max
    LDA.b #!TradeStep_Max
    CLC
    RTL
  .can_inc
  INC A
  STA.l TradingQuestStep
  SEC
  RTL
}

; ---------------------------------------------------------
; Reusable oddball NPC helper: check & advance atomically.
; In:  A = required_step ($01..$09), any M/X, any DBR.
; Out: M=8 (X/Y preserved),
;      C set   = matched & advanced, A = new step (required+1)
;      C clear = refused (SRAM untouched), A = current clamped step.
; ---------------------------------------------------------
TradingQuest_TryTrade_Long:
{
  SEP #$20
  JSL TradingQuest_CanTrade_Long
  BCC .refused
    JSL TradingQuest_Advance_Long
    RTL
  .refused
  JSL TradingQuest_GetStep_Long
  CLC
  RTL
}

; ---------------------------------------------------------
; Reusable oddball NPC 3-stage check helper.
; In:  A = required_step ($01..$09), any M/X, any DBR.
; Out: M=8 (X/Y preserved),
;      A = $00, C clear (Z=1): invalid req or player before step
;      A = $01, C set   (Z=0): player holds exact required item
;      A = $02, C clear (Z=0): player already traded past step.
; ---------------------------------------------------------
TradingQuest_CheckNpcStage_Long:
{
  SEP #$20
  CMP.b #!TradeStep_YoshiDoll : BCC .pre
  CMP.b #!TradeStep_Max : BCS .pre
  PHA
  LDA.l TradingQuestStep
  JSR TradingQuest_ClampStep_Near
  CMP 1,S : BEQ .ready
  BCS .past
    PLA
  .pre
    LDA.b #$00
    CLC
    RTL
  .ready
    PLA
    LDA.b #$01
    SEC
    RTL
  .past
    PLA
    LDA.b #$02
    CLC
    RTL
}

; ---------------------------------------------------------
; Resolve 2x2 SNES BG3 tilemap words for step A ($00..$0A).
; Writes 4 little-endian 16-bit tile words (TL, TR, BL, BR)
; into DP $00..$07. Out-of-range steps clamp to $00 (blank).
; In:  A = step (8-bit), any M/X, any DBR.
; Out: M/X=8, 8-bit X preserved, Y untouched,
;      $00-$01 = TL, $02-$03 = TR, $04-$05 = BL, $06-$07 = BR,
;      C set,   A = step ($01..$0A) if active icon
;      C clear, A = $00 if step 0 / out of range ($20F5 blank).
; ---------------------------------------------------------
TradingQuest_GetIconTiles_Long:
{
  SEP #$30
  PHX
  JSR TradingQuest_ClampStep_Near
  PHA
  REP #$30
  AND.w #$00FF : ASL #3 : TAX
  LDA.l TradingQuest_IconTable+0, X : STA.b $00
  LDA.l TradingQuest_IconTable+2, X : STA.b $02
  LDA.l TradingQuest_IconTable+4, X : STA.b $04
  LDA.l TradingQuest_IconTable+6, X : STA.b $06
  SEP #$30
  PLA
  PLX
  CMP.b #$01
  RTL
}

; ---------------------------------------------------------
; Map & Spoils page display slot (rows 9..10, cols 6..22).
; Drawn cleanly above Mini-Map (rows 11..18, cols 6..13) and
; Area Name (rows 11..12, cols 15..26); zero overlap with
; dungeon icons or the 6 Spoils slots. Preserves DP $00-$09.
; When TradingQuestStep == 0 (or invalid), clears slot to $3417.
; In:  any M/X, any DBR.
; Out: M/X=8, DP $00-$09 preserved.
; ---------------------------------------------------------
TradingQuest_DrawMenuSlot_Long:
{
  REP #$30
  LDA.b $00 : PHA
  LDA.b $02 : PHA
  LDA.b $04 : PHA
  LDA.b $06 : PHA
  LDA.b $08 : PHA

  JSL TradingQuest_GetStep_Long         ; M=8, A = clamped step ($00..$0A)
  BEQ .clear_slot

  STA.b $08
  JSL TradingQuest_GetIconTiles_Long    ; $00..$07 = TL/TR/BL/BR words
  REP #$30

  ; 2x2 icon at abs (9,6..7) .. (10,6..7)
  LDA.b $00 : STA.l $7E1000+menu_offset(9,6)
  LDA.b $02 : STA.l $7E1000+menu_offset(9,7)
  LDA.b $04 : STA.l $7E1000+menu_offset(10,6)
  LDA.b $06 : STA.l $7E1000+menu_offset(10,7)

  ; Header "TRADE_QUEST:" on row 9, cols 9..20 (12 tiles)
  LDX.w #$0016
.hdr_loop
  LDA.l TradingQuest_HeaderLabel, X
  STA.l $7E1000+menu_offset(9,9), X
  DEX #2 : BPL .hdr_loop

  ; 14-char mechanical item label on row 10, cols 9..22 (28 bytes per entry)
  LDA.b $08 : AND.w #$00FF
  ASL #2 : STA.b $00
  ASL #3 : SEC : SBC.b $00
  STA.b $02                             ; $02 = source byte offset (step * 28)
  LDY.w #$0000                          ; Y = dest tilemap byte offset (0..26)
.name_loop
  LDX.b $02
  LDA.l TradingQuest_NameTable, X
  TYX
  STA.l $7E1000+menu_offset(10,9), X
  INC.b $02 : INC.b $02
  INY #2 : CPY.w #$001C : BCC .name_loop
  BRA .done

.clear_slot
  REP #$30
  LDA.w #$3417
  STA.l $7E1000+menu_offset(9,6)
  STA.l $7E1000+menu_offset(9,7)
  STA.l $7E1000+menu_offset(10,6)
  STA.l $7E1000+menu_offset(10,7)
  LDX.w #$001A                          ; 14 tiles (cols 9..22 on rows 9..10)
.clear_loop
  CPX.w #$0018 : BCS .clear_row10_only
    STA.l $7E1000+menu_offset(9,9), X
.clear_row10_only
  STA.l $7E1000+menu_offset(10,9), X
  DEX #2 : BPL .clear_loop

.done
  REP #$30
  PLA : STA.b $08
  PLA : STA.b $06
  PLA : STA.b $04
  PLA : STA.b $02
  PLA : STA.b $00
  SEP #$30
  RTL
}

; ---------------------------------------------------------
; Icon tile table (4 SNES BG3 tilemap words per step: TL, TR, BL, BR).
; Tiles come strictly from existing HUD sheets $6A/$6B/$69; Step 1 uses
; preserved Yoshi Doll ($14B-$14E).
; ---------------------------------------------------------
TradingQuest_IconTable:
  dw $20F5, $20F5, $20F5, $20F5 ; $00 None (blank)
  dw $3D4B, $3D4C, $3D4D, $3D4E ; $01 Yoshi Doll ($14B-$14E, Pal 7)
  dw $2468, $6468, $2478, $6478 ; $02 Velvet Cloak ($068/$078 + H-flip, Pal 1)
  dw $3462, $3463, $3472, $3473 ; $03 Pocket Watch ($062/$063/$072/$073, Pal 5)
  dw $2C44, $2C45, $2C46, $2C47 ; $04 Ghost Shroom ($044-$047, Pal 3)
  dw $2437, $2438, $24FB, $24FC ; $05 Chateau Brew ($037/$038/$0FB/$0FC, Pal 1)
  dw $24A5, $24A6, $24D8, $24D9 ; $06 Secret Diary ($0A5/$0A6/$0D8/$0D9, Pal 1)
  dw $34AA, $346B, $347A, $346A ; $07 Lost Melody ($0AA/$06B/$07A/$06A, Pal 5)
  dw $3440, $3441, $3442, $3443 ; $08 Owl Quill ($040-$043, Pal 5)
  dw $28BC, $28BD, $28CC, $28CD ; $09 Moth Lantern ($0BC/$0BD/$0CC/$0CD, Pal 2)
  dw $3502, $3503, $3512, $3513 ; $0A Secrets Seal ($102/$103/$112/$113, Pal 5)
assert pc()-TradingQuest_IconTable == (!TradeStep_Max+1)*8, "TradingQuest_IconTable size mismatch"

; ---------------------------------------------------------
; Concise mechanical UI labels (strictly zero story/dialogue prose).
; ---------------------------------------------------------
pushtable
  'A' = $2550
  'B' = $2551
  'C' = $2552
  'D' = $2553
  'E' = $2554
  'F' = $2555
  'G' = $2556
  'H' = $2557
  'I' = $2558
  'J' = $2559
  'K' = $255A
  'L' = $255B
  'M' = $255C
  'N' = $255D
  'O' = $255E
  'P' = $255F
  'Q' = $2560
  'R' = $2561
  'S' = $2562
  'T' = $2563
  'U' = $2564
  'V' = $2565
  'W' = $2566
  'X' = $2567
  'Y' = $2568
  'Z' = $2569
  '.' = $256A
  ':' = $256B
  '0' = $2570
  '1' = $2571
  '2' = $2572
  '3' = $2573
  '4' = $2574
  '5' = $2575
  '6' = $2576
  '7' = $2577
  '8' = $2578
  '9' = $2579
  '_' = $3417

TradingQuest_HeaderLabel:
  dw "TRADE_QUEST:"
assert pc()-TradingQuest_HeaderLabel == 24, "TradingQuest_HeaderLabel must be 12 tiles"

TradingQuest_NameTable:
  dw "______________" ; $00 None
  dw "YOSHI_DOLL____" ; $01
  dw "VELVET_CLOAK__" ; $02
  dw "POCKET_WATCH__" ; $03
  dw "GHOST_SHROOM__" ; $04
  dw "CHATEAU_BREW__" ; $05
  dw "SECRET_DIARY__" ; $06
  dw "LOST_MELODY___" ; $07
  dw "OWL_QUILL_____" ; $08
  dw "MOTH_LANTERN__" ; $09
  dw "SECRETS_SEAL__" ; $0A
assert pc()-TradingQuest_NameTable == (!TradeStep_Max+1)*28, "TradingQuest_NameTable size mismatch"
pulltable

TradingQuest_BankEnd:
print "Bank66 TradingQuest End: ", pc, " (", dec($670000-pc()), " bytes free)"
assert pc() <= $670000, "Items/trading_quest.asm exceeded Bank $66"
pullpc
