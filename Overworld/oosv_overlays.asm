; =============================================================================
; OOSV v1 — Relocated Subscreen Overlay Map32 Streams & Unified Profile Table
;
; Relocates the 9 legacy subscreen overlay Map32 LC-LZ2 streams ($93-$97,
; $9C-$9F; deduping $97/$9D) out of Special Overworld map slots into Bank $5D
; ($5D:E000..$5D:FBFF, 7 KiB budget; Bank $5C is reserved for RevealPotItem
; pot-item lists in Core/ZS ROM MAP.txt) so those map slots can be reclaimed as
; playable Special Overworld screens without breaking any overlay loads.
;
; Exclusive resource:
;   - Bank $5D ($5D:E000..$5D:FBFF, PC 0x2EE000..0x2EFBFF)
;
; Binary Header Layout (32 bytes at $5D:E000..$5D:E01F):
;   +0x00 (4B): magic           = "OOSV" ($4F,$4F,$53,$56)
;   +0x04 (2B): version         = 1 ($0001)
;   +0x06 (2B): slot_count      = 16 ($0010, covers $90..$9F)
;   +0x08 (2B): base_overlay_id = $0090
;   +0x0A (2B): profile_stride  = 8 ($0008)
;   +0x0C (2B): flags           = $0001 (bit0=map32 relocated, bit1=profiles active)
;   +0x0E (2B): reserved0       = $0000
;   +0x10 (4B): map32_high_ptrs = dl OOSV_Map32HighPtrs : db $00 ($5D:E020)
;   +0x14 (4B): map32_low_ptrs  = dl OOSV_Map32LowPtrs  : db $00 ($5D:E050)
;   +0x18 (4B): profiles_ptr    = dl OOSV_Profiles      : db $00 ($5D:E080)
;   +0x1C (4B): reserved1       = $00000000
;
; Profile Entry Layout (8 bytes/slot, 16 slots = 128 bytes at $5D:E080..$5D:E0FF):
;   +0: cgadsub        (SNES $2131 mirror $9A: $72=fg half-add, $32=sunbeams add,
;                       $B2=shadow sub, $F2=shadow half-sub, $60=bg half-add, $20=bg add)
;   +1: cgwsel         (SNES $2130 mirror $99: $82=subscreen color math)
;   +2: scroll_mode    (0=static, 1=parallax, 2=drift)
;   +3: drift_vx       (signed int8 in 1/64 px/frame [$0400] units -> $0620/$E0)
;   +4: drift_vy       (signed int8 in 1/64 px/frame [$0400] units -> $0622/$E6)
;   +5: hdma_preset    (0=none, 1=Ch2 BG1HOFS parallax, 2=Ch2+Ch3 COLDATA gradient)
;   +6: coldata_preset (0=none, 1=LW DM $4020/$8040, 2=DW Lava $4A26/$874A)
;   +7: flags          (bit0=populated, bit1=backdrop_only, bit2=force_cgram0_black,
;                       bit3=gust_wind_x, bit4=reassert_ppu_on_bgcolor)
; =============================================================================

!OOSV_ENABLED            = 1
!OOSV_HEADER_ADDR        = $5DE000
!OOSV_BASE_ID            = $0090
!OOSV_SLOT_COUNT         = $0010
!OOSV_END_ID             = $00A0
!OOSV_MAP32_HIGH_PTRS    = $5DE020
!OOSV_MAP32_LOW_PTRS     = $5DE050
!OOSV_PROFILES_ADDR      = $5DE080

; Named CGADSUB presets & profile flag bits for Track 1 / future overlay authors
!OOSV_CGADSUB_FG_HALFADD = $72
!OOSV_CGADSUB_SUNBEAMS   = $32
!OOSV_CGADSUB_SHADOW_SUB = $B2
!OOSV_CGADSUB_SHADOW_HSUB = $F2
!OOSV_CGADSUB_BG_HALFADD = $60
!OOSV_CGADSUB_BG_ADD     = $20

!OOSV_FLAG_POPULATED     = $01
!OOSV_FLAG_BACKDROP      = $02
!OOSV_FLAG_FORCE_CGRAM0  = $04
!OOSV_FLAG_GUST          = $08
!OOSV_FLAG_REASSERT_PPU  = $10

pushpc
org $5DE000 ; @manifest-org-bank=$5D
assert read4($5DE000) == $00000000 || read4($5DE000) == $FFFFFFFF, "Bank $5D OOSV slot preimage is non-empty"

OOSV_Header:
  db "OOSV"                       ; +0x00: magic
  dw $0001                        ; +0x04: version = 1
  dw !OOSV_SLOT_COUNT             ; +0x06: slot_count = 16 ($90..$9F)
  dw !OOSV_BASE_ID                ; +0x08: base_overlay_id = $0090
  dw $0008                        ; +0x0A: profile_stride = 8 bytes
  dw $0003                        ; +0x0C: flags (bit0=map32 relocated, bit1=profiles active)
  dw $0000                        ; +0x0E: reserved0
  dl OOSV_Map32HighPtrs : db $00  ; +0x10: High Map32 pointer table
  dl OOSV_Map32LowPtrs  : db $00  ; +0x14: Low Map32 pointer table
  dl OOSV_Profiles      : db $00  ; +0x18: Unified Overlay Profile Table
  dd $00000000                    ; +0x1C: reserved1
assert pc() == $5DE020

; 16 x 3-byte 24-bit LoROM pointers to LC-LZ2 compressed Map32 High streams
; ($000000 = unpopulated spare slot -> Lyra_SubHigh falls back to legacy/native)
OOSV_Map32HighPtrs:
  dl $000000                      ; $90 (spare)
  ; Un-reclaimed overlays ($93-$97, $9D-$9F, plus $91 aliasing $9E) still own
  ; their physical maps. Bind each to the base ROM's live native Map32 stream
  ; so Yaze Map32 dictionary repacks never leave OOSV pointing at stale indices.
  ; Keep $9C (Fortress Lava bg, blanked 2026-11-16) on its frozen incbin.
  dl read3($02F94D+($9E*3))       ; $91 Minish outdoor sunbeams (reuses live $9E canopy stream)
  dl $000000                      ; $92 (spare)
  dl read3($02F94D+($93*3))       ; $93 Triforce curtain, current native high stream
  dl read3($02F94D+($94*3))       ; $94 Sky clouds (!SKY_CLOUD_OVERLAY), current native high stream
  dl read3($02F94D+($95*3))       ; $95 Sky bg / Death Mountain, current native high stream
  dl read3($02F94D+($96*3))       ; $96 Pyramid / Red Rock bg, current native high stream
  dl read3($02F94D+($97*3))       ; $97 Fog 1, current native high stream
  dl $000000                      ; $98 (spare)
  dl $000000                      ; $99 (spare)
  dl $000000                      ; $9A (spare)
  dl $000000                      ; $9B (spare)
  dl OOSV_Stream_9C_High          ; $9C Lava bg
  dl read3($02F94D+($9D*3))       ; $9D Fog 2 / Alpine Snow, current native high stream
  dl read3($02F94D+($9E*3))       ; $9E Tree canopy, current native high stream
  dl read3($02F94D+($9F*3))       ; $9F Rain, current native high stream
assert pc() == $5DE050

; 16 x 3-byte 24-bit LoROM pointers to LC-LZ2 compressed Map32 Low streams
OOSV_Map32LowPtrs:
  dl $000000                      ; $90 (spare)
  dl read3($02FB2D+($9E*3))       ; $91 Minish outdoor sunbeams (reuses live $9E canopy stream)
  dl $000000                      ; $92 (spare)
  dl read3($02FB2D+($93*3))       ; $93 Triforce curtain, current native low stream
  dl read3($02FB2D+($94*3))       ; $94 Sky clouds (!SKY_CLOUD_OVERLAY), current native low stream
  dl read3($02FB2D+($95*3))       ; $95 Sky bg / Death Mountain, current native low stream
  dl read3($02FB2D+($96*3))       ; $96 Pyramid / Red Rock bg, current native low stream
  dl read3($02FB2D+($97*3))       ; $97 Fog 1, current native low stream
  dl $000000                      ; $98 (spare)
  dl $000000                      ; $99 (spare)
  dl $000000                      ; $9A (spare)
  dl $000000                      ; $9B (spare)
  dl OOSV_Stream_9C_Low           ; $9C Lava bg
  dl read3($02FB2D+($9D*3))       ; $9D Fog 2 / Alpine Snow, current native low stream
  dl read3($02FB2D+($9E*3))       ; $9E Tree canopy, current native low stream
  dl read3($02FB2D+($9F*3))       ; $9F Rain, current native low stream
assert pc() == $5DE080

; 16 x 8-byte Unified Overlay Profile Table (active runtime source of truth
; for Overworld_ReloadSubscreenOverlay, Overworld_LoadBGColorAndSubscreenOverlay,
; OverlayDrift_FogOrSnow, and OverlayHdma_Update).
; Columns: cgadsub, cgwsel, scroll_mode, drift_vx, drift_vy, hdma_preset, coldata_preset, flags
OOSV_Profiles:
  db $00, $00, $00, $00, $00, $00, $00, $00 ; $90 (spare)
  db $32, $82, $01, $00, $00, $01, $00, $01 ; $91 Minish outdoor sunbeams ($32 add + Ch2 BG1HOFS parallax)
  db $00, $00, $00, $00, $00, $00, $00, $00 ; $92 (spare)
  db $72, $82, $00, $00, $00, $00, $00, $01 ; $93 Triforce curtain
if !ENABLE_SKY_OVERLAY_SOURCE_PROFILE == 1
  db $60, $82, $01, $00, $00, $00, $00, $13 ; $94 Sky clouds (backdrop half-add + reassert PPU)
else
  db $72, $82, $00, $00, $00, $00, $00, $01 ; $94 Legacy bridge/MS2
endif
  db $20, $82, $01, $00, $00, $00, $01, $03 ; $95 Sky bg / Death Mountain (coldata_preset=1 $4020/$8040)
  db $20, $82, $01, $00, $00, $00, $00, $03 ; $96 Pyramid / Red Rock bg
  db $72, $82, $02, $08, $08, $00, $00, $01 ; $97 Fog 1 (+0.125 X, +0.125 Y)
  db $00, $00, $00, $00, $00, $00, $00, $00 ; $98 (spare)
  db $00, $00, $00, $00, $00, $00, $00, $00 ; $99 (spare)
  db $00, $00, $00, $00, $00, $00, $00, $00 ; $9A (spare)
  db $00, $00, $00, $00, $00, $00, $00, $00 ; $9B (spare)
  db $20, $82, $00, $00, $00, $00, $02, $03 ; $9C Lava bg (coldata_preset=2 $4A26/$874A)
  db $72, $82, $02, $0A, $DC, $00, $00, $09 ; $9D Fog 2 / Alpine Snow (+$2800/+$5800 gust X, -$9000 Y)
  db $72, $82, $00, $00, $00, $00, $00, $01 ; $9E Tree canopy
  db $72, $82, $02, $00, $00, $00, $00, $01 ; $9F Rain (RainAnimation drives scroll)
assert pc() == $5DE100

; Relocated LC-LZ2 compressed Map32 High/Low streams (1,431 bytes total)
OOSV_Stream_93_High: incbin "data/overlays/ov_93_high.bin"
OOSV_Stream_93_Low:  incbin "data/overlays/ov_93_low.bin"
OOSV_Stream_94_High: incbin "data/overlays/ov_94_high.bin"
OOSV_Stream_94_Low:  incbin "data/overlays/ov_94_low.bin"
OOSV_Stream_95_High: incbin "data/overlays/ov_95_high.bin"
OOSV_Stream_95_Low:  incbin "data/overlays/ov_95_low.bin"
OOSV_Stream_96_High: incbin "data/overlays/ov_96_high.bin"
OOSV_Stream_96_Low:  incbin "data/overlays/ov_96_low.bin"
OOSV_Stream_97_High: incbin "data/overlays/ov_97_high.bin"
OOSV_Stream_97_Low:  incbin "data/overlays/ov_97_low.bin"
OOSV_Stream_9C_High: incbin "data/overlays/ov_9c_high.bin"
OOSV_Stream_9C_Low:  incbin "data/overlays/ov_9c_low.bin"
OOSV_Stream_9E_High: incbin "data/overlays/ov_9e_high.bin"
OOSV_Stream_9E_Low:  incbin "data/overlays/ov_9e_low.bin"
OOSV_Stream_9F_High: incbin "data/overlays/ov_9f_high.bin"
OOSV_Stream_9F_Low:  incbin "data/overlays/ov_9f_low.bin"

OOSV_DataEnd:

; =============================================================================
; Bank $5C Runtime Trampoline Targets for Lyra_SubHigh / Lyra_SubLow /
; Lyra_TailEvent_MigrateSave (keeps $46C000..$46CC37 reader addresses exact).
; =============================================================================
if !SPECIAL_OVERWORLD_NATIVE == 1

; M16/X16 original pointer ABI ($02F7E3 / $02F80E).
; Preserves X/Y/DBR/D and caller C/V; writes $C8..$CA; returns mid/bank in A.
macro OOSVSubOverlayImpl(name, old, selected, oosv_table)
<name>:
    PHP
    TXA : CMP.w #(!OOSV_BASE_ID*3) : BCC ?checkTail
    CMP.w #(!OOSV_END_ID*3) : BCS ?checkTail
    LDA.l <oosv_table>-(!OOSV_BASE_ID*3)+1, X
    BIT.w #$FF00 : BEQ ?legacy
    PLP
    LDA.l <oosv_table>-(!OOSV_BASE_ID*3), X : STA.b $C8
    LDA.l <oosv_table>-(!OOSV_BASE_ID*3)+1, X : STA.b $C9
    RTL
?checkTail:
    TXA : CMP.w #(!LYRA_CURRENT_FIRST*3) : BCC ?legacy
    CMP.w #(!LYRA_CURRENT_END*3) : BCS ?legacy
    PLP
    LDA.l <selected>, X : STA.b $C8
    LDA.l <selected>+1, X : STA.b $C9
    RTL
?legacy:
    PLP
    LDA.l <old>, X : STA.b $C8
    LDA.l <old>+1, X : STA.b $C9
    RTL
<name>_End:
endmacro

%OOSVSubOverlayImpl(OOSV_SubHigh_Impl, $02F94D, !LYRA_CURRENT_TABLE_map32_high, !OOSV_MAP32_HIGH_PTRS)
%OOSVSubOverlayImpl(OOSV_SubLow_Impl,  $02FB2D, !LYRA_CURRENT_TABLE_map32_low,  !OOSV_MAP32_LOW_PTRS)

; Migrates both $A0-$BF (LyraCurrentTailFlags $7EF4C0-$7EF4DF, marker $7EF4E0)
; and $80-$9F (SpecialEventFlags $7EF4A0-$7EF4BF, marker $7EF49F).
; Preserves full A/X and P, including hidden B, for every caller width.
OOSV_TailEvent_MigrateSave_Impl:
{
  PHP : REP #$30 : PHA : PHX
  SEP #$20
  LDA.l !LYRA_CURRENT_EVENT_VERSION
  CMP.b #!LYRA_CURRENT_EVENT_MARKER : BEQ .check_special
    LDX.w #$001F
    LDA.b #$00
    .clear
      STA.l !LYRA_CURRENT_EVENT_BASE, X
      DEX : BPL .clear
    LDA.b #!LYRA_CURRENT_EVENT_MARKER
    STA.l !LYRA_CURRENT_EVENT_VERSION
  .check_special
  LDA.l SpecialEventVersion
  CMP.b #!LYRA_CURRENT_EVENT_MARKER : BEQ .done
    LDX.w #$001F
    LDA.b #$00
    .clear_special
      STA.l SpecialEventFlags, X
      DEX : BPL .clear_special
    LDA.b #!LYRA_CURRENT_EVENT_MARKER
    STA.l SpecialEventVersion
  .done
  REP #$30 : PLX : PLA : PLP
  RTL
}

endif

; =============================================================================
; Track 1 — Table-Driven OOSV_Profiles Dispatch Helpers (Bank $5D)
; =============================================================================

; Called from Overworld_ReloadSubscreenOverlay ($02AF58, M=8, X=8).
; Input:  $8C = selected overlay ID.
; Output: $1C = $16 (OBJ+BG2+BG3 main), $99 = profile cgwsel (default $82),
;         A = profile cgadsub (for deferred $9A write), Y = $01 ($1D enable) or $00.
OOSV_ResolveReloadPpu:
{
  LDA.b #$16 : STA.b $1C
  LDY.b #$01
  LDA.b $8C
  CMP.b #!OOSV_BASE_ID : BCC .fallback
  CMP.b #!OOSV_END_ID  : BCS .fallback
  SEC : SBC.b #!OOSV_BASE_ID
  ASL #3 : TAX
  LDA.l OOSV_Profiles+7, X
  BIT.b #!OOSV_FLAG_POPULATED : BEQ .fallback
    LDA.l OOSV_Profiles+1, X : STA.b $99
    LDA.l OOSV_Profiles+0, X
    RTL
.fallback:
  LDA.b #$82 : STA.b $99
  LDA.b #$20
  LDX.b $11 : CPX.b #$23 : BEQ .ret
              CPX.b #$2C : BEQ .ret
    LDY.b #$00
.ret:
  RTL
}

; Called from Overworld_LoadBGColorAndSubscreenOverlay ($0BFEB6, M=16, X=16).
; Input:  A = active overlay ID ($8C & $00FF; already filtered != $9F, != $FF).
; Preserves M=16, X=16 and A (overlay ID). Applies coldata_preset ($9C/$9D)
; and optional TM/CGWSEL/CGADSUB re-assertion (flags bit 4).
OOSV_ApplyBgColorProfile:
{
  PHA
  CMP.w #!OOSV_BASE_ID : BCC .done
  CMP.w #!OOSV_END_ID  : BCS .done
  SEC : SBC.w #!OOSV_BASE_ID
  ASL #3 : TAX
  SEP #$20
  LDA.l OOSV_Profiles+7, X
  BIT.b #!OOSV_FLAG_POPULATED : BEQ .done_m8
  BIT.b #!OOSV_FLAG_REASSERT_PPU : BEQ .check_coldata
    LDA.b #$16 : STA.b $1C
    LDA.l OOSV_Profiles+1, X : STA.b $99
    LDA.l OOSV_Profiles+0, X : STA.b $9A
.check_coldata:
  LDA.l OOSV_Profiles+6, X
  CMP.b #$01 : BEQ .coldata_lw_dm
  CMP.b #$02 : BEQ .coldata_dw_lava
  BRA .done_m8
.coldata_lw_dm:
  REP #$20
  LDA.w #$4020 : STA.b $9C
  LDA.w #$8040 : STA.b $9D
  PLA : RTL
.coldata_dw_lava:
  REP #$20
  LDA.w #$4A26 : STA.b $9C
  LDA.w #$874A : STA.b $9D
  PLA : RTL
.done_m8:
  REP #$20
.done:
  PLA : RTL
}

; Called from OverlayDrift_FogOrSnow ($02BD07 / $0EAF97, M=16, X=8, X = $8C).
; Preserves M=16, X=8, and X. Applies signed drift_vy (+4) -> $0622/$E6 and
; signed drift_vx (+3, with optional +$3000 gust on flags bit 3) -> $0620/$E0.
OOSV_ApplyOverlayDrift:
{
  CPX.b #!OOSV_BASE_ID : BCS +
    RTL
+ CPX.b #!OOSV_END_ID  : BCC +
    RTL
+ PHX
  SEP #$20
  TXA : SEC : SBC.b #!OOSV_BASE_ID
  ASL #3 : TAX
  LDA.l OOSV_Profiles+7, X
  BIT.b #!OOSV_FLAG_POPULATED : BNE +
    REP #$20 : PLX : RTL
+

  ; Vertical drift (drift_vy, signed int8 in $0400 = 1/64 px/frame units)
  LDA.l OOSV_Profiles+4, X : BEQ .do_vx
  BMI .vy_neg
    REP #$20 : AND.w #$00FF : XBA : ASL #2 : PHA
    LDA.w $0622 : CLC : ADC $01,S : STA.w $0622
    LDA.b $E6   :       ADC.w #$0000 : STA.b $E6
    PLA
    SEP #$20
    BRA .do_vx
.vy_neg:
    EOR.b #$FF : INC A
    REP #$20 : AND.w #$00FF : XBA : ASL #2 : PHA
    LDA.w $0622 : SEC : SBC $01,S : STA.w $0622
    LDA.b $E6   :       SBC.w #$0000 : STA.b $E6
    PLA
    SEP #$20

.do_vx:
  ; Horizontal drift (drift_vx, signed int8 in $0400 units; +$3000 gust if flags&$08 && $1A&$40)
  LDA.l OOSV_Profiles+3, X : BEQ .exit_m8
  BMI .vx_neg
    REP #$20 : AND.w #$00FF : XBA : ASL #2 : PHA
    LDA.l OOSV_Profiles+7, X : AND.w #!OOSV_FLAG_GUST : BEQ .vx_add
    LDA.b $1A : AND.w #$0040 : BEQ .vx_add
      LDA $01,S : CLC : ADC.w #$3000 : STA $01,S
.vx_add:
    LDA.w $0620 : CLC : ADC $01,S : STA.w $0620
    LDA.b $E0   :       ADC.w #$0000 : STA.b $E0
    PLA : PLX : RTL
.vx_neg:
    EOR.b #$FF : INC A
    REP #$20 : AND.w #$00FF : XBA : ASL #2 : PHA
    LDA.w $0620 : SEC : SBC $01,S : STA.w $0620
    LDA.b $E0   :       SBC.w #$0000 : STA.b $E0
    PLA : PLX : RTL

.exit_m8:
  REP #$20
  PLX
.done:
  RTL
}

incsrc "overlay_hdma.asm"

OOSV_Bank5DEnd:
assert pc() <= $5DEC00, "OOSV v1 overlay table exceeded Bank $5D slice ($5D:E000..$5D:EBFF; $5D:EC00..$5D:FBFF is sheet_overrides spill)"
pullpc
