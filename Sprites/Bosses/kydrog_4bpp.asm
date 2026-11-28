; =============================================================================
; Captain Kydrog ($7B NPC / $CB D7 Boss) 4BPP Linear Sheets + SP-4 Palette Engine
; =============================================================================
; Streams Kydrog's polished 15-color 4BPP art (Data/graphics/bosses/kydrog.4bpp,
; 6,144 B = spr40 / spr43 / spr47) at 256 B/f via MidframeGuards_NmiDispatch +
; NmiArbiter_TrySpend, and cleanly loads/restores SP-4 ($7EC482/$7EC682):
;   - Mode 1 (Glade Ambush NPC $7B): 2,048 B spr43 -> Slot 1 ($5400..$57FF)
;   - Mode 2 (D7 Boss $CB, Room $00A4): 6,144 B across Slots 2/1/3 ($5800 FIRST,
;     then $5400, then $5C00) so Front/Back Boss frames appear 4BPP in <= 8f.
;   - Legacy 0x42 NPC mode: skips Slot 1 VRAM overwrite while applying SP-4 and
;     restoring vanilla SP-4 via Palette_MainSpr on despawn / scene exit.
;
; ROM Partition: Bank $71 ($719800..$71DFFF, before Mermaid_GfxData $71E000)
; WRAM Partition: $7F5AF5..$7F5AFA (inside UNUSED_7F5A58..$7F5AFF)
; =============================================================================

!KYDROG_NMI_UPLOAD = 1

if not(defined("KYDROG_4BPP_WRAM_DEFINED"))
  !KYDROG_4BPP_WRAM_DEFINED = 1
  Kydrog4bpp_VramState   = $7F5AF5 ; 1B: 0=idle, $80..$97=NMI DMA stages, $01=live
  Kydrog4bpp_Mode        = $7F5AF6 ; 1B: 0=none/pal-only, 1=NPC Slot1, 2=D7 Boss Slots1..3
  Kydrog4bpp_LastLocLo   = $7F5AF7 ; 1B: cached $8A outdoors or $A0 indoors
  Kydrog4bpp_LastLocHi   = $7F5AF8 ; 1B: cached $00 outdoors or ($80|$A1) indoors
  Kydrog4bpp_PalApplied  = $7F5AF9 ; 1B: 0=vanilla/restored, 1=Kydrog SP-4 loaded
  Kydrog4bpp_StageEnd    = $7F5AFA ; 1B: exclusive NMI stage ($88 or $98)
endif

pushpc

org $719800 ; @manifest-org-bank=$71
Kydrog_Bank71Start:

; Returns 8-bit A = locLo, X = locHi. Preserves Y. Expects M=8, X=8.
Kydrog4bpp_GetLocationKey:
{
  LDA.b $1B : BEQ .outdoors
    LDA.b $A1 : AND.b #$01 : ORA.b #$80 : TAX
    LDA.b $A0
    RTS
  .outdoors
  LDX.b #$00
  LDA.b $8A
  RTS
}

; Writes Kydrog_PalData (colors 1..15) into $7EC482..$7EC49E, and mirrors to
; $7EC682..$7EC69E once active play ($11 == $00) begins. Preserves Y. M/X=8 on entry/exit.
Kydrog4bpp_ApplyPalette:
{
  PHY
  REP #$30
  LDX.w #$001C
  .backup_loop
    LDA.l Kydrog_PalData+2, X
    STA.l $7EC482, X
    DEX : DEX : BPL .backup_loop
  SEP #$30

  LDA.b $11 : BNE .done
  LDA.l Kydrog4bpp_PalApplied : BNE .done
    REP #$30
    LDX.w #$001C
    .live_loop
      LDA.l Kydrog_PalData+2, X
      STA.l $7EC682, X
      DEX : DEX : BPL .live_loop
    SEP #$30
    LDA.b #$01 : STA.l Kydrog4bpp_PalApplied
    INC.b $15

  .done
  PLY
  RTS
}

; Restores vanilla SP-4 (C1..C7 via Palette_MainSpr + zeroes C8..C15) when leaving
; Kydrog or after Kydrog NPC completes. Internal helper; expects DBR=$71, M/X=8.
Kydrog4bpp_RestorePaletteInternal:
{
  LDA.b #$00
  STA.l Kydrog4bpp_VramState
  STA.l Kydrog4bpp_Mode

  LDA.l Kydrog4bpp_PalApplied : BEQ .ret
  LDA.b #$00 : STA.l Kydrog4bpp_PalApplied

  ; Preserve caller scratch $00..$02 around Palette_MainSpr ($1BEC9E).
  LDA.b $00 : PHA
  LDA.b $01 : PHA
  LDA.b $02 : PHA
  JSL Palette_MainSpr
  SEP #$30
  PLA : STA.b $02
  PLA : STA.b $01
  PLA : STA.b $00

  ; Clear SP-4 upper 4BPP rows (C8..C15) and refresh lower C1..C7 display row.
  REP #$30
  LDX.w #$000E
  LDA.w #$0000
  .clear_upper
    STA.l $7EC490, X
    STA.l $7EC690, X
    DEX : DEX : BPL .clear_upper

  LDX.w #$000C
  .copy_lower
    LDA.l $7EC482, X
    STA.l $7EC682, X
    DEX : DEX : BPL .copy_lower
  SEP #$30
  INC.b $15

  .ret
  RTS
}

; Public JSL helper to restore vanilla SP-4 cleanly. Preserves A, X, Y, P, DBR.
Kydrog4bpp_RestorePalette:
{
  PHP : PHB : PHK : PLB
  REP #$30 : PHA : PHX : PHY
  SEP #$30
  JSR Kydrog4bpp_RestorePaletteInternal
  REP #$30 : PLY : PLX : PLA
  PLB : PLP
  RTL
}

; Public JSL entry for D7 Boss ($CB). Preserves A, X, Y, P, DBR.
Kydrog4bpp_EnsureBossLoaded:
{
  PHP : PHB : PHK : PLB
  REP #$30 : PHA : PHX : PHY
  SEP #$30
  LDY.b #$02
  BRA Kydrog4bpp_EnsureModeAndPalette
}

; Public JSL entry for Kydrog NPC ($7B).
; Entry A = 1 for Slot-1 spr43 mode (Glade Ambush), 0 for legacy 0x42 (SP-4 palette only).
; Preserves A, X, Y, P, DBR.
Kydrog4bpp_EnsureNpcLoaded:
{
  PHP : PHB : PHK : PLB
  REP #$30 : PHA : PHX : PHY
  SEP #$30
  AND.b #$01 : TAY

  LDA.l $7EF300 : BEQ .active
    JSR Kydrog4bpp_RestorePaletteInternal
    BRA Kydrog4bpp_ExitEnsure
  .active
  CPY.b #$00 : BNE Kydrog4bpp_EnsureModeAndPalette
    ; Legacy 0x42 Slot 3 pose: keep Slot 1 untouched while keeping SP-4 synced.
    LDA.b #$00
    STA.l Kydrog4bpp_VramState
    STA.l Kydrog4bpp_Mode
    JSR Kydrog4bpp_ApplyPalette
    BRA Kydrog4bpp_ExitEnsure
}

; Shared setup helper entered with DBR=$71, M/X=8, Y = desired Mode (1 or 2),
; and A/X/Y/P/DBR already pushed on stack.
Kydrog4bpp_EnsureModeAndPalette:
{
  JSR Kydrog4bpp_GetLocationKey ; A = locLo, X = locHi
  PHA
  LDA.l Kydrog4bpp_VramState : BEQ .arm
  TYA : CMP.l Kydrog4bpp_Mode : BNE .arm
  PLA
  CMP.l Kydrog4bpp_LastLocLo : BNE .arm_no_pop
  TXA : CMP.l Kydrog4bpp_LastLocHi : BEQ .sync_pal
  BRA .arm_save_loc

  .arm
  PLA
  .arm_no_pop
  STA.l Kydrog4bpp_LastLocLo
  TXA
  .arm_save_loc
  STA.l Kydrog4bpp_LastLocHi
  TYA : STA.l Kydrog4bpp_Mode
  CMP.b #$01 : BEQ .mode1_end
    LDA.b #$98
    BRA .set_end
  .mode1_end
    LDA.b #$88
  .set_end
  STA.l Kydrog4bpp_StageEnd
  LDA.b #$80 : STA.l Kydrog4bpp_VramState
  LDA.b #$00 : STA.l Kydrog4bpp_PalApplied

  .sync_pal
  JSR Kydrog4bpp_ApplyPalette
}

Kydrog4bpp_ExitEnsure:
{
  REP #$30 : PLY : PLX : PLA
  PLB : PLP
  RTL
}

; Called from MidframeGuards_NmiDispatch ($008B25) when Kydrog4bpp_VramState < 0.
; Returns SEC if 256 B DMA executed this frame, CLC if declined/yielded/idle.
Kydrog4bpp_NmiUpload:
{
  PHP : PHB : PHK : PLB
  SEP #$30

  LDA.l Kydrog4bpp_VramState : BMI .check_mode
    .yield
    PLB : PLP
    CLC
    RTL

  .abort_clear
    LDA.b #$00
    STA.l Kydrog4bpp_VramState
    STA.l Kydrog4bpp_Mode
    BRA .yield

  .check_mode
  LDA.l Kydrog4bpp_Mode
  CMP.b #$01 : BEQ .check_loc
  CMP.b #$02 : BNE .abort_clear

  .check_loc
  JSR Kydrog4bpp_GetLocationKey ; A = locLo, X = locHi
  CMP.l Kydrog4bpp_LastLocLo : BNE .abort_clear
  TXA : CMP.l Kydrog4bpp_LastLocHi : BNE .abort_clear

  if defined("NMI_ARBITER_DEFINED")
    REP #$20
    LDA.w #256
    JSL NmiArbiter_TrySpend|$800000
    SEP #$20
    BCS .yield
  endif

  PHX : PHY
  LDA.b #$80 : STA.l $2115

  REP #$30
  LDA.l Kydrog4bpp_VramState : SEC : SBC.w #$0080 : AND.w #$001F
  ASL A : TAX

  LDA.l Kydrog4bpp_BossVramDests, X
  TAY
  SEP #$20
  LDA.l Kydrog4bpp_Mode : CMP.b #$01 : BNE .use_vram_dest
    REP #$20
    TYA : SEC : SBC.w #$0400 : TAY ; Mode 1 redirects spr43 stages ($5800) -> Slot 1 ($5400)
  .use_vram_dest
  REP #$20
  TYA : STA.l $2116

  LDA.l Kydrog4bpp_BossRomSources, X : STA.l $4302
  LDA.w #$1801 : STA.l $4300
  LDA.w #$0100 : STA.l $4305

  SEP #$20
  LDA.b #Kydrog_4bppData>>16 : STA.l $4304
  LDA.b #$01 : STA.l $420B

  ; Restore vanilla DMA0 defaults ($7E:0ADC).
  LDA.b #$7E : STA.l $4304
  REP #$20 : LDA.w #$0ADC : STA.l $4302
  SEP #$30

  LDA.l Kydrog4bpp_VramState : INC A
  CMP.l Kydrog4bpp_StageEnd : BCC .more
    LDA.b #$01
  .more
  STA.l Kydrog4bpp_VramState

  PLY : PLX
  PLB : PLP
  SEC
  RTL
}

; Replaces JSL Slot1_InvalidateAll|$800000 in Overworld/custom_gfx.asm with 0 extra bytes
; in Bank $34 ($34BC00 limit). Preserves caller DBR and A=$00.
Kydrog4bpp_OnCustomGfxAndSlot1:
{
  PHP : PHB : PHK : PLB
  REP #$30 : PHA : PHX : PHY
  SEP #$30
  if defined("KING_DODONGO_WRAM_DEFINED")
    LDA.b #$00
    STA.l KingDodongo_VramState
    STA.l KingDodongo_PalApplied
  endif
  JSR Kydrog4bpp_RestorePaletteInternal
  REP #$30 : PLY : PLX : PLA
  PLB : PLP
  if defined("NMI_ARBITER_DEFINED")
    JML Slot1_InvalidateAll|$800000
  else
    RTL
  endif
}

; 24 x 256 B DMA stages for Mode 2 (spr43 Slot 2 first, then spr40 Slot 1, then spr47 Slot 3)
Kydrog4bpp_BossVramDests:
  dw $5800, $5880, $5900, $5980, $5A00, $5A80, $5B00, $5B80
  dw $5400, $5480, $5500, $5580, $5600, $5680, $5700, $5780
  dw $5C00, $5C80, $5D00, $5D80, $5E00, $5E80, $5F00, $5F80

Kydrog4bpp_BossRomSources:
  dw Kydrog_4bppData+$0800, Kydrog_4bppData+$0900, Kydrog_4bppData+$0A00, Kydrog_4bppData+$0B00
  dw Kydrog_4bppData+$0C00, Kydrog_4bppData+$0D00, Kydrog_4bppData+$0E00, Kydrog_4bppData+$0F00
  dw Kydrog_4bppData+$0000, Kydrog_4bppData+$0100, Kydrog_4bppData+$0200, Kydrog_4bppData+$0300
  dw Kydrog_4bppData+$0400, Kydrog_4bppData+$0500, Kydrog_4bppData+$0600, Kydrog_4bppData+$0700
  dw Kydrog_4bppData+$1000, Kydrog_4bppData+$1100, Kydrog_4bppData+$1200, Kydrog_4bppData+$1300
  dw Kydrog_4bppData+$1400, Kydrog_4bppData+$1500, Kydrog_4bppData+$1600, Kydrog_4bppData+$1700

Kydrog_4bppData:
  incbin "../../Data/graphics/bosses/kydrog.4bpp"
Kydrog_4bppDataEnd:
assert Kydrog_4bppDataEnd == Kydrog_4bppData+6144, "Expected 6144 B Kydrog 4BPP sheet (spr40/43/47)"

Kydrog_PalData:
  incbin "../../Data/graphics/bosses/kydrog.pal"
Kydrog_PalDataEnd:
assert Kydrog_PalDataEnd == Kydrog_PalData+32, "Expected 32 B Kydrog SP-4 palette"

Kydrog_Bank71End:
assert pc() <= $71E000, "Kydrog Bank $71 overflowed Mermaid_GfxData ($71E000)"

pullpc
