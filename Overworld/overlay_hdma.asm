; =============================================================================
; Lens-Safe Overworld Overlay HDMA Engine (HDMA Ch2 & Ch3 ONLY)
;
; Included inside Overworld/oosv_overlays.asm in Bank $5D ($5D:E000..$5D:FBFF).
;
; CRITICAL HARDWARE / ITEM SAFETY INVARIANTS:
;   - NEVER touches HDMA Ch7 ($9B & $80): Items/col21_items.asm:807 treats
;     $9B & $80 as a dark-room Lamp conflict and suppresses Lens of Truth.
;   - Uses ONLY HDMA Ch2 ($4320..$4324, $9B bit 2 = $04) and
;     HDMA Ch3 ($4330..$4334, $9B bit 3 = $08), both free in Module $09.
;   - Yields cleanly to Weather_OverworldTail Overcast ($9A=$B3 when $1D=0,
;     $8C=$FF) and clears $9B bits $0C whenever outside normal OW play or
;     when no HDMA preset is active.
;
; Supported OOSV_Profiles[slot].hdma_preset values:
;   0 = Disabled (clears $9B bits $0C if previously armed)
;   1 = Multi-band BG1HOFS ($210D, Ch2 mode 2 write-twice):
;       4 horizontal parallax slices (0.25x / 0.50x / 0.75x / 1.00x + drift)
;   2 = Day/night-reactive COLDATA ($2132, Ch2 mode 2 RG + Ch3 mode 0 B):
;       Keyed off TimeState.Hours (Dawn 5-7, Day 8-16, Dusk 17-19, Night 20-4),
;       forcing CGRAM[0] ($7EC300/$7EC500) = $0000 to prevent ColorSubEffect
;       washout on transparent BG1 sky pixels.
; =============================================================================

; Called once per frame from Weather_OverworldTail ($02A4C9, M=8, X=8).
; Preserves M=8, X=8, DBR, D, and Y; clobbers A/X only inside PHP/PLP? No,
; saves/restores A/X/Y/P cleanly so caller state is 100% invariant.
OverlayHdma_Update:
{
  PHP : REP #$30 : PHA : PHX : PHY
  SEP #$30

  ; Active only in Module $09 (Overworld), outdoors ($1B == 0), with BG1
  ; subscreen enabled ($1D != 0), in normal play ($11 == 0) or scroll ($05..$08).
  LDA.b $10 : CMP.b #$09 : BNE .disable
  LDA.b $1B : BNE .disable
  LDA.b $1D : BEQ .disable
  LDA.b $11 : BEQ .submode_ok
  CMP.b #$05 : BCC .disable
  CMP.b #$09 : BCS .disable
.submode_ok:

  ; Yield cleanly to Weather_OverworldTail Overcast ($9A == $B3, $8C == $FF).
  LDA.b $8C
  CMP.b #!OOSV_BASE_ID : BCC .disable
  CMP.b #!OOSV_END_ID  : BCS .disable
  SEC : SBC.b #!OOSV_BASE_ID
  ASL #3 : TAX                          ; X = slot * 8 (0..120)

  ; Require populated profile (flags bit 0) and non-zero hdma_preset (+5).
  LDA.l OOSV_Profiles+7, X
  BIT.b #!OOSV_FLAG_POPULATED : BEQ .disable
  LDA.l OOSV_Profiles+5, X
  BEQ .disable
  CMP.b #$01 : BEQ .preset_bg1hofs
  CMP.b #$02 : BNE .disable
    JMP .preset_coldata

.disable:
  ; Only clear $9B bits $0C when we armed them (or defensively if active).
  LDA.l OverlayHdma_ActivePreset : BEQ .done
    LDA.b #$0C : TRB.b $9B
    LDA.b #$00 : STA.l OverlayHdma_ActivePreset
.done:
  REP #$30 : PLY : PLX : PLA : PLP
  RTL

; -----------------------------------------------------------------------------
; Preset 1: Multi-band BG1HOFS ($210D) parallax slices on HDMA Ch2 (mode 2)
; Table layout in OverlayHdma_Bg1Table ($7EDD88..$7EDD94, 13 bytes):
;   Band 0 (48 lines, $30): (BG2HOFS >> 2) + drift_delta  (0.25x)
;   Band 1 (56 lines, $38): (BG2HOFS >> 1) + drift_delta  (0.50x)
;   Band 2 (64 lines, $40): (BG2HOFS*3 >> 2) + drift_delta (0.75x)
;   Band 3 (56 lines, $38): BG1HOFS ($E0)                 (1.00x)
;   Terminator: $00
; -----------------------------------------------------------------------------
.preset_bg1hofs:
  ; Disarm Ch3 if switching from Preset 2 -> Preset 1
  LDA.b #$08 : TRB.b $9B

  ; Write scanline counts & terminator (M=8)
  LDA.b #$30 : STA.l OverlayHdma_Bg1Table+0
  LDA.b #$38 : STA.l OverlayHdma_Bg1Table+3
  LDA.b #$40 : STA.l OverlayHdma_Bg1Table+6
  LDA.b #$38 : STA.l OverlayHdma_Bg1Table+9
  LDA.b #$00 : STA.l OverlayHdma_Bg1Table+12

  ; Compute parallax band X offsets in 16-bit:
  ; drift_delta = BG1HOFS ($E0) - BG2HOFS ($E2)
  REP #$20
  LDA.b $E0 : SEC : SBC.b $E2 : PHA     ; stack: drift_delta (2B)

  ; Band 0: (BG2HOFS >> 2) + drift_delta
  LDA.b $E2 : LSR #2 : CLC : ADC $01,S
  STA.l OverlayHdma_Bg1Table+1

  ; Band 1: (BG2HOFS >> 1) + drift_delta
  LDA.b $E2 : LSR : CLC : ADC $01,S
  STA.l OverlayHdma_Bg1Table+4

  ; Band 2: ((BG2HOFS >> 1) + (BG2HOFS >> 2)) + drift_delta
  LDA.b $E2 : LSR : PHA                 ; BG2 >> 1
  LSR : CLC : ADC $01,S                 ; (BG2 >> 1) + (BG2 >> 2)
  CLC : ADC $03,S                       ; + drift_delta
  STA.l OverlayHdma_Bg1Table+7
  PLA                                   ; pop (BG2 >> 1)

  ; Band 3: BG1HOFS ($E0)
  PLA                                   ; pop drift_delta
  LDA.b $E0 : STA.l OverlayHdma_Bg1Table+10

  ; Configure HDMA Ch2 ($4320 = mode 2, $4321 = $0D BG1HOFS, $4322-$4324 = WRAM table)
  LDA.w #$0D02 : STA.l $004320
  LDA.w #OverlayHdma_Bg1Table&$FFFF : STA.l $004322
  SEP #$20
  LDA.b #OverlayHdma_Bg1Table>>16 : STA.l $004324
  LDA.b #$04 : TSB.b $9B
  LDA.b #$01 : STA.l OverlayHdma_ActivePreset
  BRA .done

; -----------------------------------------------------------------------------
; Preset 2: Day/night-reactive COLDATA ($2132) sky gradient on HDMA Ch2 + Ch3
;   Ch2 ($4320 = mode 2, $4321 = $32): R + G channel pairs per band
;   Ch3 ($4330 = mode 0, $4331 = $32): B channel per band
; Forces CGRAM[0] ($7EC300/$7EC500) = $0000 to avoid ColorSubEffect washout.
; -----------------------------------------------------------------------------
.preset_coldata:
  ; Select time-of-day table index (0=Dawn 5..7, 2=Day 8..16, 4=Dusk 17..19, 6=Night 20..4)
  LDA.l TimeState.Hours
  CMP.b #5  : BCC .tod_night
  CMP.b #8  : BCC .tod_dawn
  CMP.b #17 : BCC .tod_day
  CMP.b #20 : BCC .tod_dusk
.tod_night:
  LDX.b #$06 : BRA .tod_ready
.tod_dawn:
  LDX.b #$00 : BRA .tod_ready
.tod_day:
  LDX.b #$02 : BRA .tod_ready
.tod_dusk:
  LDX.b #$04
.tod_ready:
  REP #$20
  LDA.w #$3202 : STA.l $004320          ; Ch2: mode 2 write-twice -> $2132 COLDATA
  LDA.l OverlayHdma_ColdataRGPtrs, X : STA.l $004322
  LDA.w #$3200 : STA.l $004330          ; Ch3: mode 0 write-once  -> $2132 COLDATA
  LDA.l OverlayHdma_ColdataBPtrs, X  : STA.l $004332

  ; Force CGRAM[0] = $0000 on gradient screens (prevents washout under CGWSEL=$82, CGADSUB=$60)
  LDA.l $7EC500 : BEQ .cgram0_ok
    LDA.w #$0000
    STA.l $7EC300
    STA.l $7EC500
    SEP #$20
    INC.b $15
    BRA .arm_ch23
.cgram0_ok:
  SEP #$20
.arm_ch23:
  LDA.b #OverlayHdma_ColdataRG_Day>>16
  STA.l $004324
  STA.l $004334
  LDA.b #$0C : TSB.b $9B
  LDA.b #$02 : STA.l OverlayHdma_ActivePreset
  JMP .done
}

; Direct disable helper (M=8, X=8 safe; preserves A/X/Y/P).
OverlayHdma_Disable:
{
  PHP : SEP #$20 : PHA
  LDA.b #$0C : TRB.b $9B
  LDA.b #$00 : STA.l OverlayHdma_ActivePreset
  PLA : PLP
  RTL
}

; =============================================================================
; Day/Night COLDATA ($2132) Gradient Tables (Bank $5D)
;   COLDATA bitmasks: R = $20|r, G = $40|g, B = $80|b (0..31 per channel)
; =============================================================================
OverlayHdma_ColdataRGPtrs:
  dw OverlayHdma_ColdataRG_Dawn
  dw OverlayHdma_ColdataRG_Day
  dw OverlayHdma_ColdataRG_Dusk
  dw OverlayHdma_ColdataRG_Night

OverlayHdma_ColdataBPtrs:
  dw OverlayHdma_ColdataB_Dawn
  dw OverlayHdma_ColdataB_Day
  dw OverlayHdma_ColdataB_Dusk
  dw OverlayHdma_ColdataB_Night

; Dawn (05:00-07:59): deep lavender zenith -> warm rose-amber horizon
OverlayHdma_ColdataRG_Dawn:
  db $28, $26, $44
  db $28, $2B, $47
  db $28, $31, $4B
  db $28, $36, $4F
  db $28, $3A, $53
  db $18, $3D, $57
  db $00
OverlayHdma_ColdataB_Dawn:
  db $28, $8E
  db $28, $8F
  db $28, $8E
  db $28, $8C
  db $28, $8B
  db $18, $8A
  db $00

; Day (08:00-16:59): rich azure zenith -> bright pale cyan horizon
OverlayHdma_ColdataRG_Day:
  db $28, $22, $48
  db $28, $25, $4D
  db $28, $29, $52
  db $28, $2D, $56
  db $28, $32, $5A
  db $18, $36, $5D
  db $00
OverlayHdma_ColdataB_Day:
  db $28, $96
  db $28, $98
  db $28, $9A
  db $28, $9C
  db $28, $9D
  db $18, $9E
  db $00

; Dusk (17:00-19:59): twilight indigo zenith -> burnt sunset orange horizon
OverlayHdma_ColdataRG_Dusk:
  db $28, $25, $43
  db $28, $2B, $45
  db $28, $31, $47
  db $28, $37, $4A
  db $28, $3B, $4D
  db $18, $3E, $50
  db $00
OverlayHdma_ColdataB_Dusk:
  db $28, $90
  db $28, $8D
  db $28, $8A
  db $28, $87
  db $28, $85
  db $18, $83
  db $00

; Night (20:00-04:59): deep midnight indigo -> muted slate-blue horizon
OverlayHdma_ColdataRG_Night:
  db $28, $21, $41
  db $28, $21, $42
  db $28, $22, $43
  db $28, $23, $45
  db $28, $24, $47
  db $18, $26, $49
  db $00
OverlayHdma_ColdataB_Night:
  db $28, $86
  db $28, $88
  db $28, $8A
  db $28, $8C
  db $28, $8E
  db $18, $90
  db $00
