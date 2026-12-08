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
;   +0: cgadsub        (SNES $2131 mirror $9A)
;   +1: cgwsel         (SNES $2130 mirror $99)
;   +2: scroll_mode    (0=static, 1=parallax, 2=drift)
;   +3: drift_vx       (signed 8-bit horizontal drift velocity)
;   +4: drift_vy       (signed 8-bit vertical drift velocity)
;   +5: hdma_preset    (0=none)
;   +6: coldata_preset (0=none)
;   +7: flags          (bit0=populated, bit1=backdrop_only, bit2=force_cgram0_black)
; =============================================================================

!OOSV_ENABLED         = 1
!OOSV_HEADER_ADDR     = $5DE000
!OOSV_BASE_ID         = $0090
!OOSV_SLOT_COUNT      = $0010
!OOSV_END_ID          = $00A0
!OOSV_MAP32_HIGH_PTRS = $5DE020
!OOSV_MAP32_LOW_PTRS  = $5DE050
!OOSV_PROFILES_ADDR   = $5DE080

pushpc
org $5DE000 ; @manifest-org-bank=$5D
assert read4($5DE000) == $00000000 || read4($5DE000) == $FFFFFFFF, "Bank $5D OOSV slot preimage is non-empty"

OOSV_Header:
  db "OOSV"                       ; +0x00: magic
  dw $0001                        ; +0x04: version = 1
  dw !OOSV_SLOT_COUNT             ; +0x06: slot_count = 16 ($90..$9F)
  dw !OOSV_BASE_ID                ; +0x08: base_overlay_id = $0090
  dw $0008                        ; +0x0A: profile_stride = 8 bytes
  dw $0001                        ; +0x0C: flags (bit 0 = map32 relocated)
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
  dl $000000                      ; $91 (spare)
  dl $000000                      ; $92 (spare)
  dl OOSV_Stream_93_High          ; $93 Triforce curtain
  dl OOSV_Stream_94_High          ; $94 Sky clouds (!SKY_CLOUD_OVERLAY)
  dl OOSV_Stream_95_High          ; $95 Sky bg / Death Mountain
  dl OOSV_Stream_96_High          ; $96 Pyramid / Red Rock bg
  dl OOSV_Stream_97_High          ; $97 Fog 1
  dl $000000                      ; $98 (spare)
  dl $000000                      ; $99 (spare)
  dl $000000                      ; $9A (spare)
  dl $000000                      ; $9B (spare)
  dl OOSV_Stream_9C_High          ; $9C Lava bg
  dl OOSV_Stream_97_High          ; $9D Fog 2 / Alpine Snow (deduped with $97)
  dl OOSV_Stream_9E_High          ; $9E Tree canopy
  dl OOSV_Stream_9F_High          ; $9F Rain
assert pc() == $5DE050

; 16 x 3-byte 24-bit LoROM pointers to LC-LZ2 compressed Map32 Low streams
OOSV_Map32LowPtrs:
  dl $000000                      ; $90 (spare)
  dl $000000                      ; $91 (spare)
  dl $000000                      ; $92 (spare)
  dl OOSV_Stream_93_Low           ; $93 Triforce curtain
  dl OOSV_Stream_94_Low           ; $94 Sky clouds (!SKY_CLOUD_OVERLAY)
  dl OOSV_Stream_95_Low           ; $95 Sky bg / Death Mountain
  dl OOSV_Stream_96_Low           ; $96 Pyramid / Red Rock bg
  dl OOSV_Stream_97_Low           ; $97 Fog 1
  dl $000000                      ; $98 (spare)
  dl $000000                      ; $99 (spare)
  dl $000000                      ; $9A (spare)
  dl $000000                      ; $9B (spare)
  dl OOSV_Stream_9C_Low           ; $9C Lava bg
  dl OOSV_Stream_97_Low           ; $9D Fog 2 / Alpine Snow (deduped with $97)
  dl OOSV_Stream_9E_Low           ; $9E Tree canopy
  dl OOSV_Stream_9F_Low           ; $9F Rain
assert pc() == $5DE080

; 16 x 8-byte Unified Overlay Profile Table (initialized to match current
; vanilla/Oracle behavior; Track 1 activates table-driven PPU dispatch).
; Columns: cgadsub, cgwsel, scroll_mode, drift_vx, drift_vy, hdma_preset, coldata_preset, flags
OOSV_Profiles:
  db $00, $00, $00, $00, $00, $00, $00, $00 ; $90 (spare)
  db $00, $00, $00, $00, $00, $00, $00, $00 ; $91 (spare)
  db $00, $00, $00, $00, $00, $00, $00, $00 ; $92 (spare)
  db $72, $82, $00, $00, $00, $00, $00, $01 ; $93 Triforce curtain
  db $60, $82, $01, $00, $00, $00, $00, $03 ; $94 Sky clouds (backdrop-only half-add)
  db $20, $82, $01, $00, $00, $00, $00, $03 ; $95 Sky bg / Death Mountain
  db $20, $82, $01, $00, $00, $00, $00, $03 ; $96 Pyramid / Red Rock bg
  db $72, $82, $01, $00, $00, $00, $00, $01 ; $97 Fog 1
  db $00, $00, $00, $00, $00, $00, $00, $00 ; $98 (spare)
  db $00, $00, $00, $00, $00, $00, $00, $00 ; $99 (spare)
  db $00, $00, $00, $00, $00, $00, $00, $00 ; $9A (spare)
  db $00, $00, $00, $00, $00, $00, $00, $00 ; $9B (spare)
  db $20, $82, $00, $00, $00, $00, $00, $03 ; $9C Lava bg
  db $72, $82, $01, $00, $00, $00, $00, $01 ; $9D Fog 2 / Alpine Snow
  db $72, $82, $00, $00, $00, $00, $00, $01 ; $9E Tree canopy
  db $72, $82, $02, $00, $00, $00, $00, $01 ; $9F Rain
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

OOSV_Bank5DEnd:
assert pc() <= $5DFC00, "OOSV v1 overlay table exceeded Bank $5D slice ($5D:E000..$5D:FBFF)"
pullpc
