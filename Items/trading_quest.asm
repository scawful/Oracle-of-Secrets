; =========================================================
; Yoshi Doll Trading Quest Core Engine (Bank $66)
; =========================================================
; Mechanical chain state ($7EF43D, steps $00..$0A), HUD/menu
; icon lookup (Steps $01..$0A stream 64-byte 2bpp icon tiles
; into reclaimed unused blank-pendant BG3 slots $104/$105/$114/$115
; at VRAM $7820 & $78A0 — zero collision with $14B-$14E TreasureChestGFX
; / BigChestKeyGFX or $149-$14A Epona carrots),
; reusable oddball NPC trade helpers, and Option M1 Map & Spoils
; Row 21 Col 24 slot renderer + $7E1692 footer helper.
;
; LoROM Bank $66 ($668000-$66FFFF) does NOT mirror low WRAM
; ($7E0000-$7E1FFF) or hardware I/O into $0000-$7FFF.
; Every routine here avoids PHK : PLB and accesses SRAM,
; WRAM tilemaps, PPU/DMA registers, and ROM tables via explicit
; 24-bit long (.l) addressing so callers work from any DBR.
; =========================================================

if not(defined("TRADING_QUEST_CHR_CACHE_DEFINED"))
  !TRADING_QUEST_CHR_CACHE_DEFINED = 1
  TradingQuestChrCache = $7EC87C
endif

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
; Check whether Trading Quest is currently active ($01..$0A).
; In:  any M/X, any DBR.
; Out: M=8 (X/Y preserved),
;      C set,   A = step ($01..$0A), Z=0 if active/complete
;      C clear, A = $00,            Z=1 if unstarted/out-of-range.
; ---------------------------------------------------------
TradingQuest_IsActive_Long:
{
  SEP #$20
  LDA.l TradingQuestStep
  JSR TradingQuest_ClampStep_Near
  BEQ .inactive
    SEC
    RTL
  .inactive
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
    LDA.b #$FF : STA.l TradingQuestChrCache : STA.l HudTradeChrCache
    JSL TradingQuest_UpdateHudSlot_Long
    LDA.b #!TradeStep_YoshiDoll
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
      LDA.b #$FF : STA.l TradingQuestChrCache : STA.l HudTradeChrCache
      JSL TradingQuest_UpdateHudSlot_Long
      LDA.b #!TradeStep_None
      CLC
      RTL
    .at_max
    LDA.b #!TradeStep_Max
    CLC
    RTL
  .can_inc
  INC A
  STA.l TradingQuestStep
  PHA
  LDA.b #$FF : STA.l TradingQuestChrCache : STA.l HudTradeChrCache
  JSL TradingQuest_UpdateHudSlot_Long
  PLA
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
; Option M1: Map & Spoils bottom-row slot 7 (row 21, col 24).
; Draws 2x2 icon at abs (21..22, 24..25) directly beside Deku Stick
; (col 21) without touching C4 cursor corners (20/23, 23/26) or rows 9..18.
; When TradingQuestStep == 0 (or invalid), clears slot to $3417 PANEL_BLANK.
; Preserves DP $00-$07.
; In:  any M/X, any DBR.
; Out: M/X=8, DP $00-$07 preserved.
; ---------------------------------------------------------
TradingQuest_DrawMenuSlot_Long:
{
  REP #$30
  LDA.b $00 : PHA
  LDA.b $02 : PHA
  LDA.b $04 : PHA
  LDA.b $06 : PHA

  JSL TradingQuest_GetStep_Long         ; M=8, A = clamped step ($00..$0A)
  BEQ .clear_slot

  JSL TradingQuest_GetIconTiles_Long    ; $00..$07 = TL/TR/BL/BR words
  REP #$30
  LDA.b $00 : STA.l $7E1000+menu_offset(21,24)
  LDA.b $02 : STA.l $7E1000+menu_offset(21,25)
  LDA.b $04 : STA.l $7E1000+menu_offset(22,24)
  LDA.b $06 : STA.l $7E1000+menu_offset(22,25)
  BRA .done

.clear_slot
  REP #$30
  LDA.w #$3417
  STA.l $7E1000+menu_offset(21,24)
  STA.l $7E1000+menu_offset(21,25)
  STA.l $7E1000+menu_offset(22,24)
  STA.l $7E1000+menu_offset(22,25)

.done
  REP #$30
  PLA : STA.b $06
  PLA : STA.b $04
  PLA : STA.b $02
  PLA : STA.b $00
  SEP #$30
  RTL
}

; ---------------------------------------------------------
; Draw centered 14-char mechanical item label into Map & Spoils footer
; ($7E1692..$7E16AD) for the current clamped TradingQuestStep ($00..$0A).
; Step $00 writes 14 blank ($20F5) tiles. Preserves DBR & DP $00-$03.
; In:  any M/X, any DBR.
; Out: M/X=8, DP $00-$03 preserved.
; ---------------------------------------------------------
TradingQuest_DrawFooter_Long:
{
  REP #$30
  LDA.b $00 : PHA
  LDA.b $02 : PHA

  JSL TradingQuest_GetStep_Long         ; M=8, A = clamped step ($00..$0A)
  REP #$30
  AND.w #$00FF
  ASL #2 : STA.b $00
  ASL #3 : SEC : SBC.b $00
  STA.b $02                             ; $02 = source byte offset (step * 28)
  LDY.w #$0000                          ; Y = dest byte offset (0..26)
.loop
  LDX.b $02
  LDA.l TradingQuest_NameTable, X
  TYX
  STA.l $7E1692, X
  INC.b $02 : INC.b $02
  INY #2 : CPY.w #$001C : BCC .loop

  PLA : STA.b $02
  PLA : STA.b $00
  SEP #$30
  RTL
}

; ---------------------------------------------------------
; Unified Map & Spoils $7E1692 footer renderer (delegated from MenuFlow_MapDraw).
; Keeps DBR preserved ($2D for Menu_Quest_Number3_Long) and accesses all
; ROM/RAM tables via 24-bit .l addressing.
; In: DP $02 = validated active cell (0..10), DBR = $2D. Out: M/X=8.
; ---------------------------------------------------------
MenuMap_DrawFooter_Long:
{
  SEP #$30
  LDA.b $02 : BEQ .top_footer
  CMP.b #$0A : BEQ .trade_footer
  CMP.b #$07 : BCS .top_footer

  ; Spoils (cells 1..6): name + 3-digit stock count in $7E1692 footer.
  DEC : STA.b $02                       ; supply slot 0..5
  TAX
  LDA.l Menu_Equipment_CountLow, X : TAX
  LDA.l $7EF300, X : STA.b $03          ; stock count 0..255
  REP #$30
  LDA.b $02 : AND.w #$00FF
  ASL #2 : STA.b $00
  ASL #3 : SEC : SBC.b $00 : STA.b $00  ; $00 = slot * 28
  LDX.w #$0000
.supply_footer
  PHX
  TXA : CLC : ADC.b $00 : TAX
  LDA.l Menu_Equipment_SupplyNames, X
  PLX
  STA.l $7E1692, X
  INX #2 : CPX.w #$001C : BCC .supply_footer

  LDA.b $03 : AND.w #$00FF
  LDX.w #$06A6
  JSL Menu_Quest_Number3_Long
  SEP #$30
  RTL

.trade_footer
  JML TradingQuest_DrawFooter_Long
.top_footer
  JML MenuMap_DrawTopFooter_Long
}

; ---------------------------------------------------------
; NMI BG3 CHR uploader hooked at NMI_UploadMenuTilemap tail ($00:8CDE).
; Runs replaced SEP #$20 : STZ $0710 first, invalidates cache outside
; Pause Menu ($10 != #$0E), and streams 64 bytes for Steps $01..$0A
; into reclaimed blank-pendant BG3 slots (zero Chest/Carrots overlap):
;   $104-$105 (32B -> VRAM $7820..$782F)
;   $114-$115 (32B -> VRAM $78A0..$78AF)
; Uses strictly 24-bit .l PPU/DMA access; zero DP clobbers; preserves Y.
; In:  M=16, X=8, DBR=$00. Out: M=8, X=8.
; ---------------------------------------------------------
TradingQuest_NmiMenuChr_Long:
{
  SEP #$30
  LDA.b #$00 : STA.l $7E0710
  LDA.l $7E0010 : CMP.b #$0E : BEQ .in_menu
    LDA.b #$FF : STA.l TradingQuestChrCache
    LDA.b #$00 : STA.l JournalIconChrCache
    RTL
.in_menu
  LDA.l TradingQuestStep
  JSR TradingQuest_ClampStep_Near
  BNE .need_dyn
    STA.l TradingQuestChrCache
    BRL .check_journal_chr
.need_dyn
  CMP.l TradingQuestChrCache : BNE + : BRL .check_journal_chr : +
  STA.l TradingQuestChrCache
  REP #$10
  PHY
  SEP #$20
  LDA.b #$80 : STA.l $002115
  LDA.b #TradingQuest_DynIconChr>>16 : STA.l $004304
  REP #$20
  LDA.w #$1801 : STA.l $004300
  LDA.l TradingQuestChrCache : AND.w #$00FF
  SEC : SBC.w #$0001 : ASL #6
  CLC : ADC.w #TradingQuest_DynIconChr&$FFFF
  TAY

  ; Tiles $104-$105 (TL/TR) -> VRAM $7820 (32 bytes)
  LDA.w #$7820 : STA.l $002116
  TYA : STA.l $004302
  LDA.w #$0020 : STA.l $004305
  SEP #$20
  LDA.b #$01 : STA.l $00420B

  ; Tiles $114-$115 (BL/BR) -> VRAM $78A0 (32 bytes)
  REP #$20
  LDA.w #$78A0 : STA.l $002116
  TYA : CLC : ADC.w #$0020 : STA.l $004302
  LDA.w #$0020 : STA.l $004305
  SEP #$20
  LDA.b #$01 : STA.l $00420B

  ; Invalidate gameplay HUD CHR cache so transparent HUD art re-uploads on menu close
  LDA.b #$FF : STA.l HudTradeChrCache
  PLY
  SEP #$30

.check_journal_chr
  ; Upload bespoke 64B Journal Book 2bpp icon ($121/$122/$13B/$13C -> VRAM $7908/$79D8)
  ; once per Pause Menu session ($0116 == $22 or $23). Leaves unit tests with $0116==0 untouched.
  LDA.l $7E0116
  CMP.b #$22 : BEQ .jchr_active
  CMP.b #$23 : BEQ .jchr_active
  RTL
.jchr_active
  LDA.l JournalIconChrCache : BEQ + : RTL : +
  LDA.b #$01 : STA.l JournalIconChrCache
  REP #$10
  PHY
  SEP #$20
  LDA.b #$80 : STA.l $002115
  LDA.b #JournalBook_IconChr>>16 : STA.l $004304
  REP #$20
  LDA.w #$1801 : STA.l $004300

  ; Tiles $121-$122 (TL/TR) -> VRAM $7908 (32 bytes)
  LDA.w #$7908 : STA.l $002116
  LDA.w #JournalBook_IconChr&$FFFF : STA.l $004302
  LDA.w #$0020 : STA.l $004305
  SEP #$20
  LDA.b #$01 : STA.l $00420B

  ; Tiles $13B-$13C (BL/BR) -> VRAM $79D8 (32 bytes)
  REP #$20
  LDA.w #$79D8 : STA.l $002116
  LDA.w #(JournalBook_IconChr+32)&$FFFF : STA.l $004302
  LDA.w #$0020 : STA.l $004305
  SEP #$20
  LDA.b #$01 : STA.l $00420B

  ; Tile $111 ('!' glyph for Journal text) -> VRAM $7888 (16 bytes)
  REP #$20
  LDA.w #$7888 : STA.l $002116
  LDA.w #JournalBang_Chr&$FFFF : STA.l $004302
  LDA.w #$0010 : STA.l $004305
  SEP #$20
  LDA.b #$01 : STA.l $00420B

  PLY
  SEP #$30
.done
  RTL
}

; ---------------------------------------------------------
; Draw active Trading Quest 2x2 icon at arbitrary BG3 tilemap byte offset X
; ($7E1000+X: +0/+2/+$40/+$42), or PANEL_BLANK ($3417) when step == 0.
; In: M/X=16, X = absolute byte offset in $7E1000, any DBR.
; Out: M/X=16, X/Y preserved.
; ---------------------------------------------------------
TradingQuest_DrawIconAt_Long:
{
  PHP : REP #$30 : PHX : PHY
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  SEP #$20
  LDA.l TradingQuestStep
  JSR TradingQuest_ClampStep_Near
  BEQ .blank
  PHX                                   ; preserve 16-bit X across SEP #$30 inside GetIconTiles
  JSL TradingQuest_GetIconTiles_Long
  REP #$30
  PLX
  LDA.b $00 : STA.l $7E1000, X
  LDA.b $02 : STA.l $7E1002, X
  LDA.b $04 : STA.l $7E1040, X
  LDA.b $06 : STA.l $7E1042, X
  BRA .exit
.blank
  REP #$30
  LDA.w #$3417
  STA.l $7E1000, X : STA.l $7E1002, X
  STA.l $7E1040, X : STA.l $7E1042, X
.exit
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  PLY : PLX : PLP
  RTL
}

; ---------------------------------------------------------
; Draw bespoke Open Quest Journal / Logbook 2x2 icon ($2921/$2922/$293B/$293C)
; at arbitrary BG3 tilemap byte offset X ($7E1000+X: +0/+2/+$40/+$42).
; In: M/X=16, X = absolute byte offset in $7E1000, any DBR.
; Out: M/X=16, X/Y preserved.
; ---------------------------------------------------------
JournalBook_DrawIcon_Long:
{
  PHP : REP #$30
  LDA.w #$2921 : STA.l $7E1000, X
  LDA.w #$2922 : STA.l $7E1002, X
  LDA.w #$293B : STA.l $7E1040, X
  LDA.w #$293C : STA.l $7E1042, X
  PLP
  RTL
}

; ---------------------------------------------------------
; Overworld / Gameplay HUD Active Trade Slot Updater.
; Writes 2x2 active Trade item icon into top HUD BG3 rows 1..2, cols 14..15
; ($7EC75C/$7EC75E/$7EC79C/$7EC79E — strictly clear of 20 Hearts cols 2..11,
; Magic Meter cols 18..22, X|Y Box cols 23..29, Floor Indicator rows 3..4).
; Clears to transparent blank ($207F) when TradingQuestStep == 0 or HUD hidden.
; Called from HUD_UpdateItemBox (Bank $2E) -> 0 B Bank $2B delta!
; In: any M/X, any DBR. Out: caller P, A, X, Y preserved.
; ---------------------------------------------------------
TradingQuest_UpdateHudSlot_Long:
{
  PHP : REP #$30 : PHA : PHX : PHY
  SEP #$20
  LDA.l $7EC73A : CMP.b #$7F : BEQ .want_blank
  LDA.l TradingQuestStep
  JSR TradingQuest_ClampStep_Near
  BEQ .want_blank

  REP #$30
  AND.w #$00FF : ASL #3 : TAX
  LDA.l TradingQuest_HudIconTable+0, X
  CMP.l $7EC75C : BNE .write_icon
  LDA.l TradingQuest_HudIconTable+2, X
  CMP.l $7EC75E : BNE .write_icon
  LDA.l TradingQuest_HudIconTable+4, X
  CMP.l $7EC79C : BNE .write_icon
  LDA.l TradingQuest_HudIconTable+6, X
  CMP.l $7EC79E : BEQ .exit

.write_icon
  LDA.l TradingQuest_HudIconTable+0, X : STA.l $7EC75C
  LDA.l TradingQuest_HudIconTable+2, X : STA.l $7EC75E
  LDA.l TradingQuest_HudIconTable+4, X : STA.l $7EC79C
  LDA.l TradingQuest_HudIconTable+6, X : STA.l $7EC79E
  BRA .mark_dirty

.want_blank
  REP #$30
  LDA.w #$207F
  CMP.l $7EC75C : BNE .write_blank
  CMP.l $7EC75E : BNE .write_blank
  CMP.l $7EC79C : BNE .write_blank
  CMP.l $7EC79E : BEQ .exit
.write_blank
  STA.l $7EC75C : STA.l $7EC75E
  STA.l $7EC79C : STA.l $7EC79E

.mark_dirty
  SEP #$20
  LDA.b #$01 : STA.l HudBufferDirty
  LDA.l $7E0010 : CMP.b #$0E : BEQ .exit
    LDA.b #$01 : STA.l $7E0016
.exit
  REP #$30 : PLY : PLX : PLA : PLP
  RTL
}

; ---------------------------------------------------------
; Gameplay HUD NMI Dynamic CHR Streamer for active Trade item ($104/$105/$114/$115).
; Called from HUD_NMIUpload (Overworld/time_system.asm) when $10 != $0E and HUD visible.
; Dirty-flagged via HudTradeChrCache ($7EC87D): 0 DMA bytes on steady gameplay frames!
; In: M=8, X=16, DBR=$00, VMAIN=$80, DMA0=$1801. Out: M=8, X=16.
; ---------------------------------------------------------
TradingQuest_NmiHudChr_Long:
{
  SEP #$20
  REP #$10
  LDA.l TradingQuestStep
  JSR TradingQuest_ClampStep_Near
  BNE .active
    STA.l HudTradeChrCache
    RTL
.active
  CMP.l HudTradeChrCache : BNE + : RTL : +
  STA.l HudTradeChrCache
  PHY
  LDA.b #$80 : STA.l $002115
  LDA.b #TradingQuest_HudIconChr>>16 : STA.l $004304
  REP #$20
  LDA.w #$1801 : STA.l $004300
  LDA.l HudTradeChrCache : AND.w #$00FF
  SEC : SBC.w #$0001 : ASL #6
  CLC : ADC.w #TradingQuest_HudIconChr&$FFFF
  TAY

  ; Tiles $104-$105 (TL/TR) -> VRAM $7820 (32 bytes)
  LDA.w #$7820 : STA.l $002116
  TYA : STA.l $004302
  LDA.w #$0020 : STA.l $004305
  SEP #$20
  LDA.b #$01 : STA.l $00420B

  ; Tiles $114-$115 (BL/BR) -> VRAM $78A0 (32 bytes)
  REP #$20
  LDA.w #$78A0 : STA.l $002116
  TYA : CLC : ADC.w #$0020 : STA.l $004302
  LDA.w #$0020 : STA.l $004305
  SEP #$20
  LDA.b #$01 : STA.l $00420B
if defined("NMI_ARBITER_DEFINED")
  REP #$20 : LDA.w #64 : JSL NmiArbiter_ForceSpend|$800000 : SEP #$20
endif
  ; Invalidate menu CHR cache so opaque-black menu art re-uploads on next Pause Menu open
  LDA.b #$FF : STA.l TradingQuestChrCache
  PLY
.done
  RTL
}

; Gameplay HUD Trade icon table (swaps Pal 2 <-> Pal 5 vs Menu_Palette to match
; gameplay HUD CGRAM, identical to HUD_OcarinaIcons in Menu/menu_hud.asm).
TradingQuest_HudIconTable:
  dw $207F, $207F, $207F, $207F ; $00 None (transparent HUD blank)
  dw $3D04, $3D05, $3D14, $3D15 ; $01 Yoshi Doll (Pal 7 Green/White)
  dw $2504, $2505, $2514, $2515 ; $02 Velvet Cloak (Pal 1 Crimson)
  dw $3504, $3505, $3514, $3515 ; $03 Pocket Watch (HUD Pal 5 = Menu Pal 2 Gold/White)
  dw $2D04, $2D05, $2D14, $2D15 ; $04 Ghost Shroom (Pal 3 Blue/White)
  dw $2504, $2505, $2514, $2515 ; $05 Chateau Brew (Pal 1 Ruby/White)
  dw $2504, $2505, $2514, $2515 ; $06 Secret Diary (Pal 1 Crimson/White)
  dw $2904, $2905, $2914, $2915 ; $07 Lost Melody  (HUD Pal 2 = Menu Pal 5 Gold)
  dw $3504, $3505, $3514, $3515 ; $08 Owl Quill    (HUD Pal 5 = Menu Pal 2 Tan/White)
  dw $3504, $3505, $3514, $3515 ; $09 Moth Lantern (HUD Pal 5 = Menu Pal 2 Bronze/White)
  dw $2904, $2905, $2914, $2915 ; $0A Secrets Seal (HUD Pal 2 = Menu Pal 5 Gold)
assert pc()-TradingQuest_HudIconTable == (!TradeStep_Max+1)*8, "TradingQuest_HudIconTable size mismatch"

; Bespoke 64-byte 2bpp Open Quest Journal / Logbook icon (Pal 2: warm tan leather
; cover, crisp arched white parchment pages, sepia script lines, dark spine).
; Dynamically streamed to reclaimed blank-pendant tiles $121/$122/$13B/$13C.
JournalBook_IconChr:
  db $FF,$FF,$FF,$FF,$C3,$FF,$C1,$BE,$DD,$A3,$C1,$BF,$DD,$A3,$C1,$BF ; TL $121
  db $FF,$FF,$FF,$FF,$C3,$FF,$83,$7D,$BB,$C5,$83,$FD,$BB,$C5,$83,$FD ; TR $122
  db $DD,$A3,$C1,$BF,$C1,$BE,$C3,$BD,$FF,$81,$FF,$80,$FF,$F8,$FF,$FF ; BL $13B
  db $BB,$C5,$83,$FD,$83,$7D,$C3,$BD,$FF,$81,$FF,$01,$FF,$1F,$FF,$FF ; BR $13C
assert pc()-JournalBook_IconChr == 64, "JournalBook_IconChr size mismatch"

; Crisp 16-byte 2bpp '!' exclamation glyph matching HUD font ($150-$179: index-2
; foreground on opaque index-3 black, 2px stroke rows 0..3 + 2x2 dot rows 5..6).
; Dynamically streamed to unused blank tile $111 (VRAM $7888) once per menu open.
JournalBang_Chr:
  db $CF,$FF,$CF,$FF,$CF,$FF,$CF,$FF,$FF,$FF,$CF,$FF,$CF,$FF,$FF,$FF ; '!' $111
assert pc()-JournalBang_Chr == 16, "JournalBang_Chr size mismatch"

; ---------------------------------------------------------
; Data-driven manifest tables (fixed stride; zero map hardcoding).
; All active Steps $01..$0A use dedicated reclaimed blank-pendant
; dynamic VRAM targets $104/$105/$114/$115 ($7820/$78A0).
; Preserves $14B-$14E TreasureChestGFX / BigChestKeyGFX untouched.
; ---------------------------------------------------------
TradingQuest_IconTable:
  dw $20F5, $20F5, $20F5, $20F5 ; $00 None (blank)
  dw $3D04, $3D05, $3D14, $3D15 ; $01 Yoshi Doll (Dyn $104/$105/$114/$115, Pal 7 Green/White)
  dw $2504, $2505, $2514, $2515 ; $02 Velvet Cloak (Dyn $104/$105/$114/$115, Pal 1 Crimson)
  dw $2904, $2905, $2914, $2915 ; $03 Pocket Watch (Dyn $104/$105/$114/$115, Pal 2 Gold/White)
  dw $2D04, $2D05, $2D14, $2D15 ; $04 Ghost Shroom (Dyn $104/$105/$114/$115, Pal 3 Blue/White)
  dw $2504, $2505, $2514, $2515 ; $05 Chateau Brew (Dyn $104/$105/$114/$115, Pal 1 Ruby/White)
  dw $2504, $2505, $2514, $2515 ; $06 Secret Diary (Dyn $104/$105/$114/$115, Pal 1 Crimson/White)
  dw $3504, $3505, $3514, $3515 ; $07 Lost Melody  (Dyn $104/$105/$114/$115, Pal 5 Gold)
  dw $2904, $2905, $2914, $2915 ; $08 Owl Quill    (Dyn $104/$105/$114/$115, Pal 2 Tan/White)
  dw $2904, $2905, $2914, $2915 ; $09 Moth Lantern (Dyn $104/$105/$114/$115, Pal 2 Bronze/White)
  dw $3504, $3505, $3514, $3515 ; $0A Secrets Seal (Dyn $104/$105/$114/$115, Pal 5 Gold)
assert pc()-TradingQuest_IconTable == (!TradeStep_Max+1)*8, "TradingQuest_IconTable size mismatch"

; ---------------------------------------------------------
; Concise centered 14-char mechanical UI footer labels ($20F5 blank fill).
; Strictly zero story/dialogue prose.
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
  '_' = $20F5

TradingQuest_NameTable:
  dw "______________" ; $00 None
  dw "__YOSHI_DOLL__" ; $01
  dw "_VELVET_CLOAK_" ; $02
  dw "_POCKET_WATCH_" ; $03
  dw "_GHOST_SHROOM_" ; $04
  dw "_CHATEAU_BREW_" ; $05
  dw "_SECRET_DIARY_" ; $06
  dw "_LOST_MELODY__" ; $07
  dw "__OWL_QUILL___" ; $08
  dw "_MOTH_LANTERN_" ; $09
  dw "_SECRETS_SEAL_" ; $0A
assert pc()-TradingQuest_NameTable == (!TradeStep_Max+1)*28, "TradingQuest_NameTable size mismatch"
pulltable

; ---------------------------------------------------------
; Dynamic 2bpp CHR payloads (64 bytes per step $01..$0A: TL=$104, TR=$105, BL=$114, BR=$115).
; ---------------------------------------------------------
; Menu & Journal Trade 2bpp CHR (opaque jet-black index-3 corners: zero overworld bleed)
TradingQuest_DynIconChr:
  ; $01 YOSHI DOLL (Authentic 16x16 Link's Awakening DX, Pal 7 Green/White)
  db $FF,$FF,$FF,$FF,$FE,$FF,$FF,$E7,$FF,$C1,$FF,$C0,$FF,$C1,$FE,$E7 ; TL $104
  db $FF,$FF,$FF,$FF,$5F,$FF,$6F,$BF,$7F,$9F,$EF,$1F,$7F,$9F,$7F,$BF ; TR $105
  db $F8,$FF,$FD,$FE,$FF,$F9,$FE,$FB,$FC,$FF,$FF,$FE,$FC,$FF,$FF,$FF ; BL $114
  db $FF,$7F,$FF,$77,$F7,$5F,$F7,$6F,$E7,$1F,$CF,$7F,$FF,$3F,$FF,$FF ; BR $115
  ; $02 VELVET CLOAK (Pal 1)
  db $F8,$FF,$F6,$F9,$FC,$F3,$FD,$E2,$FE,$E1,$FF,$C0,$FF,$C2,$FF,$C4 ; TL $104
  db $1F,$FF,$6F,$9F,$3F,$CF,$BF,$47,$7F,$87,$FF,$03,$FF,$43,$FF,$23 ; TR $105
  db $FF,$88,$FE,$89,$FF,$80,$FF,$84,$FF,$88,$CF,$F8,$C7,$FC,$E7,$FF ; BL $114
  db $FF,$11,$7F,$91,$FF,$01,$FF,$21,$FF,$11,$F3,$1F,$E3,$3F,$E7,$FF ; BR $115
  ; $03 POCKET WATCH (Pal 2)
  db $FF,$FC,$FF,$FB,$FF,$FC,$FE,$FD,$FF,$F0,$F8,$E7,$F1,$CF,$E1,$DF ; TL $104
  db $FF,$3F,$FF,$DF,$FF,$3F,$7F,$BF,$FF,$0F,$1F,$E7,$8F,$F3,$87,$FB ; TR $105
  db $E1,$DF,$E0,$DF,$E0,$DF,$F0,$CF,$F8,$E7,$FF,$F0,$FF,$FC,$FF,$FF ; BL $114
  db $E7,$FB,$67,$FB,$07,$FB,$0F,$F3,$1F,$E7,$FF,$0F,$FF,$3F,$FF,$FF ; BR $115
  ; $04 GHOST SHROOM (Pal 3)
  db $F8,$FF,$E3,$FC,$CE,$F1,$B2,$CD,$A1,$DE,$E1,$9E,$F3,$8C,$FF,$C0 ; TL $104
  db $1F,$FF,$C7,$3F,$73,$8F,$4D,$B3,$85,$7B,$87,$79,$CF,$31,$FF,$03 ; TR $105
  db $F8,$FF,$F8,$FF,$F9,$FE,$F9,$FE,$F8,$FF,$F0,$FF,$F8,$F7,$FF,$F8 ; BL $114
  db $1F,$FF,$1F,$FF,$9F,$7F,$9F,$7F,$1F,$FF,$0F,$FF,$1F,$EF,$FF,$1F ; BR $115
  ; $05 CHATEAU BREW (Pal 1)
  db $FC,$FF,$FD,$FE,$FC,$FF,$FF,$FC,$FE,$FD,$FE,$F9,$FC,$F3,$F9,$E6 ; TL $104
  db $3F,$FF,$BF,$7F,$3F,$FF,$FF,$3F,$FF,$3F,$FF,$1F,$FF,$0F,$FF,$07 ; TR $105
  db $FB,$E4,$FE,$E1,$FC,$E3,$FC,$E3,$FE,$E1,$FF,$E0,$FF,$F0,$FF,$F8 ; BL $114
  db $FF,$07,$1F,$E7,$CF,$37,$CF,$37,$1F,$E7,$FF,$07,$FF,$0F,$FF,$1F ; BR $115
  ; $06 SECRET DIARY (Pal 1)
  db $FF,$FF,$F0,$FF,$EF,$F0,$DE,$E1,$DC,$E3,$DC,$E3,$DE,$E1,$DF,$E0 ; TL $104
  db $FF,$FF,$07,$FF,$FB,$07,$3D,$C3,$1D,$E3,$9D,$63,$3D,$C3,$FD,$03 ; TR $105
  db $DC,$E3,$DF,$E0,$DF,$E0,$C0,$FF,$DF,$E0,$E0,$FF,$F9,$FF,$FB,$FF ; BL $114
  db $1D,$E3,$FD,$03,$FD,$03,$01,$FF,$FB,$07,$07,$FF,$FF,$FF,$FF,$FF ; BR $115
  ; $07 LOST MELODY (Pal 5)
  db $FF,$FF,$FC,$FF,$F8,$FF,$F9,$FE,$F9,$FF,$F9,$FF,$F9,$FF,$F9,$FF ; TL $104
  db $FF,$FF,$03,$FF,$03,$FF,$F3,$0F,$F3,$FF,$F3,$FF,$F3,$FF,$F3,$FF ; TR $105
  db $E1,$FF,$C1,$FF,$89,$F7,$99,$E7,$FF,$C3,$FF,$FF,$DF,$FF,$FF,$FF ; BL $114
  db $C3,$FF,$83,$FF,$13,$EF,$33,$CF,$FF,$87,$FF,$FF,$F7,$FF,$FF,$FF ; BR $115
  ; $08 OWL QUILL (Pal 2)
  db $FF,$FF,$FF,$FF,$FF,$FF,$FF,$FF,$FE,$FF,$FC,$FF,$F9,$FE,$F2,$FD ; TL $104
  db $E1,$FF,$C1,$FF,$89,$F7,$13,$EF,$27,$DF,$4F,$BF,$1F,$FF,$3F,$FF ; TR $105
  db $E4,$FB,$F9,$E6,$F3,$CD,$F7,$CB,$FF,$8F,$DF,$BF,$7F,$FF,$FF,$FF ; BL $114
  db $FF,$7F,$FF,$FF,$FF,$FF,$FF,$FF,$FF,$FF,$FF,$FF,$FF,$FF,$FF,$FF ; BR $115
  ; $09 MOTH LANTERN (Pal 2)
  db $FF,$FC,$FF,$FB,$FF,$F0,$FC,$E3,$FC,$EF,$FA,$CF,$F8,$DF,$F8,$DF ; TL $104
  db $FF,$3F,$FF,$DF,$FF,$0F,$3F,$C7,$3F,$F7,$5F,$F3,$1F,$FB,$1F,$FB ; TR $105
  db $FA,$DF,$FC,$CF,$FE,$ED,$FF,$E0,$FF,$F0,$F8,$E7,$FF,$F0,$FF,$FF ; BL $114
  db $5F,$FB,$3F,$F3,$7F,$B7,$FF,$07,$FF,$0F,$1F,$E7,$FF,$0F,$FF,$FF ; BR $115
  ; $0A SECRETS SEAL (Pal 5)
  db $F8,$FF,$E7,$F8,$DE,$E1,$DC,$E3,$BD,$C2,$B9,$C6,$B3,$CF,$A1,$DF ; TL $104
  db $1F,$FF,$E7,$1F,$7B,$87,$3B,$C7,$BD,$43,$9D,$63,$CD,$F3,$85,$FB ; TR $105
  db $AD,$D3,$C1,$FF,$DF,$E0,$EE,$F1,$F3,$FC,$F8,$FF,$FE,$FD,$FF,$FF ; BL $114
  db $B5,$CB,$83,$FF,$FB,$07,$77,$8F,$CF,$3F,$1F,$FF,$7F,$BF,$FF,$FF ; BR $115
assert pc()-TradingQuest_DynIconChr == (!TradeStep_Max)*64, "TradingQuest_DynIconChr size mismatch"

; Gameplay HUD Trade 2bpp CHR (transparent index-0 corners: floats cleanly over overworld)
TradingQuest_HudIconChr:
  ; $01 YOSHI DOLL (Authentic 16x16 Link's Awakening DX, Pal 7 Green/White)
  db $00,$00,$01,$01,$1A,$1B,$3F,$27,$7F,$41,$7F,$40,$7F,$41,$3E,$27 ; TL $104
  db $00,$00,$80,$80,$50,$F0,$60,$B0,$78,$98,$E8,$18,$70,$90,$70,$B0 ; TR $105
  db $18,$1F,$05,$06,$0F,$09,$0E,$0B,$04,$07,$03,$02,$04,$07,$07,$07 ; BL $114
  db $C0,$40,$FC,$74,$F4,$5C,$F4,$6C,$E4,$1C,$C8,$78,$F0,$30,$E0,$E0 ; BR $115
  ; $02 VELVET CLOAK (Pal 1)
  db $00,$07,$06,$09,$0C,$03,$1D,$02,$1E,$01,$3F,$00,$3F,$02,$3F,$04 ; TL $104
  db $00,$E0,$60,$90,$30,$C0,$B8,$40,$78,$80,$FC,$00,$FC,$40,$FC,$20 ; TR $105
  db $7F,$08,$7E,$09,$7F,$00,$7F,$04,$7F,$08,$0F,$38,$07,$3C,$00,$18 ; BL $114
  db $FE,$10,$7E,$90,$FE,$00,$FE,$20,$FE,$10,$F0,$1C,$E0,$3C,$00,$18 ; BR $115
  ; $03 POCKET WATCH (Pal 2)
  db $03,$00,$04,$00,$03,$00,$02,$01,$0F,$00,$18,$07,$31,$0F,$21,$1F ; TL $104
  db $C0,$00,$20,$00,$C0,$00,$40,$80,$F0,$00,$18,$E0,$8C,$F0,$84,$F8 ; TR $105
  db $21,$1F,$20,$1F,$20,$1F,$30,$0F,$18,$07,$0F,$00,$03,$00,$00,$00 ; BL $114
  db $E4,$F8,$64,$F8,$04,$F8,$0C,$F0,$18,$E0,$F0,$00,$C0,$00,$00,$00 ; BR $115
  ; $04 GHOST SHROOM (Pal 3)
  db $00,$07,$03,$1C,$0E,$31,$32,$4D,$21,$5E,$61,$1E,$73,$0C,$3F,$00 ; TL $104
  db $00,$E0,$C0,$38,$70,$8C,$4C,$B2,$84,$7A,$86,$78,$CE,$30,$FC,$00 ; TR $105
  db $18,$1F,$00,$07,$01,$06,$01,$06,$00,$07,$00,$0F,$08,$07,$07,$00 ; BL $114
  db $18,$F8,$00,$E0,$80,$60,$80,$60,$00,$E0,$00,$F0,$10,$E0,$E0,$00 ; BR $115
  ; $05 CHATEAU BREW (Pal 1)
  db $00,$03,$01,$02,$00,$03,$03,$00,$02,$01,$06,$01,$0C,$03,$19,$06 ; TL $104
  db $00,$C0,$80,$40,$00,$C0,$C0,$00,$C0,$00,$E0,$00,$F0,$00,$F8,$00 ; TR $105
  db $1B,$04,$1E,$01,$1C,$03,$1C,$03,$1E,$01,$1F,$00,$0F,$00,$07,$00 ; BL $114
  db $F8,$00,$18,$E0,$C8,$30,$C8,$30,$18,$E0,$F8,$00,$F0,$00,$E0,$00 ; BR $115
  ; $06 SECRET DIARY (Pal 1)
  db $00,$00,$00,$0F,$0F,$10,$1E,$21,$1C,$23,$1C,$23,$1E,$21,$1F,$20 ; TL $104
  db $00,$00,$00,$F8,$F8,$04,$3C,$C2,$1C,$E2,$9C,$62,$3C,$C2,$FC,$02 ; TR $105
  db $1C,$23,$1F,$20,$1F,$20,$00,$3F,$1F,$20,$00,$1F,$00,$06,$00,$04 ; BL $114
  db $1C,$E2,$FC,$02,$FC,$02,$00,$FE,$F8,$04,$00,$F8,$00,$00,$00,$00 ; BR $115
  ; $07 LOST MELODY (Pal 5)
  db $00,$00,$00,$03,$00,$07,$01,$06,$00,$06,$00,$06,$00,$06,$00,$06 ; TL $104
  db $00,$00,$00,$FC,$00,$FC,$F0,$0C,$00,$0C,$00,$0C,$00,$0C,$00,$0C ; TR $105
  db $00,$1E,$00,$3E,$08,$76,$18,$66,$3C,$00,$00,$00,$00,$20,$00,$00 ; BL $114
  db $00,$3C,$00,$7C,$10,$EC,$30,$CC,$78,$00,$00,$00,$00,$08,$00,$00 ; BR $115
  ; $08 OWL QUILL (Pal 2)
  db $00,$00,$00,$00,$00,$00,$00,$00,$00,$01,$00,$03,$01,$06,$02,$0D ; TL $104
  db $00,$1E,$00,$3E,$08,$76,$10,$EC,$20,$D8,$40,$B0,$00,$E0,$00,$C0 ; TR $105
  db $04,$1B,$19,$06,$32,$0C,$34,$08,$70,$00,$40,$20,$00,$80,$00,$00 ; BL $114
  db $80,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00 ; BR $115
  ; $09 MOTH LANTERN (Pal 2)
  db $03,$00,$04,$00,$0F,$00,$1C,$03,$10,$03,$32,$07,$20,$07,$20,$07 ; TL $104
  db $C0,$00,$20,$00,$F0,$00,$38,$C0,$08,$C0,$4C,$E0,$04,$E0,$04,$E0 ; TR $105
  db $22,$07,$30,$03,$12,$01,$1F,$00,$0F,$00,$18,$07,$0F,$00,$00,$00 ; BL $114
  db $44,$E0,$0C,$C0,$48,$80,$F8,$00,$F0,$00,$18,$E0,$F0,$00,$00,$00 ; BR $115
  ; $0A SECRETS SEAL (Pal 5)
  db $00,$07,$07,$18,$1E,$21,$1C,$23,$3D,$42,$39,$46,$30,$4C,$20,$5E ; TL $104
  db $00,$E0,$E0,$18,$78,$84,$38,$C4,$BC,$42,$9C,$62,$0C,$32,$04,$7A ; TR $105
  db $2C,$52,$00,$3E,$1F,$20,$0E,$11,$03,$0C,$00,$07,$02,$01,$00,$00 ; BL $114
  db $34,$4A,$00,$7C,$F8,$04,$70,$88,$C0,$30,$00,$E0,$40,$80,$00,$00 ; BR $115
assert pc()-TradingQuest_HudIconChr == (!TradeStep_Max)*64, "TradingQuest_HudIconChr size mismatch"

TradingQuest_BankEnd:
print "Bank66 TradingQuest End: ", pc, " (", dec($670000-pc()), " bytes free)"
assert pc() <= $66C000, "Items/trading_quest.asm reached MM HMS Bank $66 slice ($66C000)"
assert pc() <= $670000, "Items/trading_quest.asm exceeded Bank $66"
pullpc
