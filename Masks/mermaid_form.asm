; =========================================================
; Mermaid Link Form (ID $0E) — Bank $71
; Automatic underwater form for Eon Abyss areas $70..$75 and $78..$7D.
; Uses literal Capcom OOA spr_link Row 11 tiles + GameboyLinkPalette SP-7.
; =========================================================

!MERMAID_FORM_ID = $0E
if not(defined("FlipRoll_UploadedTag"))
  !FlipRoll_UploadedTag = $7FF3BB
endif

pushpc
org $71EC00 ; @manifest-org-bank=$71

; Returns C=1 when on Overworld ($1B == 0) in an Abyss underwater area
; ($70..$75 or $78..$7D), OR indoors ($1B != 0) inside Jabu-Jabu
; ($0130..$0134 or $0140..$0144) while deep-swimming ($5D == $04).
; Returns C=0 otherwise. Preserves A (full 16-bit), X, Y, DBR, and caller M/X flags.
Mermaid_IsUnderwaterArea:
{
  PHP
  REP #$20
  PHA
  SEP #$20
  LDA.b $1B : BNE .indoors
  LDA.b $8A
  CMP.b #$70 : BCC .no
  CMP.b #$76 : BCC .yes        ; $70..$75 (Underwater Area + Octobos Arena)
  CMP.b #$78 : BCC .no
  CMP.b #$7E : BCC .yes        ; $78..$7D (Underwater Area)
.no
  REP #$20
  PLA
  PLP
  CLC
  RTL
.indoors
  ; Inside Jabu-Jabu ($0130..$0134 / $0140..$0144), deep-swimming ($5D == $04)
  ; activates GBC Mermaid swimming form ($0E).
  LDA.b $5D : CMP.b #$04 : BNE .no
  REP #$20
  LDA.b $A0
  CMP.w #$0130 : BCC .no
  CMP.w #$0135 : BCC .yes
  CMP.w #$0140 : BCC .no
  CMP.w #$0145 : BCC .yes
  BRA .no
.yes
  REP #$20
  PLA
  PLP
  SEC
  RTL
}

; Reset volatile Mermaid Link DMA/bubble WRAM state (8/16-bit M safe).
Mermaid_ClearState:
{
  PHP
  SEP #$20
  LDA.b #$FF : STA.l Mermaid_UploadedFrame
  LDA.b #$00 : STA.l Mermaid_BubbleTimer
  PLP
  RTL
}

; Frame-tick maintainer called from LinkMain_FrameHook (any M/X, any DBR).
; - On Abyss underwater areas ($70..$75, $78..$7D) or swimming indoors in Jabu-Jabu
;   ($0130..$0134 / $0140..$0144, $5D == $04): auto-activates Mermaid ($0E) when
;   Link is in base ($00) or GBC ($06) form; never hijacks explicit masks/mounts.
; - Elsewhere: cleanly restores GBC ($06) on Abyss dry land ($40..$7F) or Abyss
;   indoors ($7EF3CA != 0), or Human ($00) on Light World / non-Abyss indoors.
Mermaid_Maintain:
{
  PHP
  SEP #$20
  LDA.b $1B : BNE .check_indoors
  LDA.b $8A
  CMP.b #$40 : BCC .chk_restore_only
  CMP.b #$80 : BCS .chk_restore_only
  JSL Mermaid_IsUnderwaterArea|$800000
  BCC .not_underwater
  BRA .in_water
.check_indoors
  JSL Mermaid_IsUnderwaterArea|$800000
  BCS .in_water
.chk_restore_only
  LDA.w !CurrentMask : CMP.b #!MERMAID_FORM_ID : BEQ .not_underwater
  PLP
  RTL
.in_water

  LDA.w !CurrentMask
  CMP.b #!MERMAID_FORM_ID : BEQ .ensure_gbc_sheet
  CMP.b #$00 : BEQ .enter_mermaid
  CMP.b #$06 : BEQ .enter_mermaid
  BRA .done                    ; Preserve Zora ($02), Fierce Deity ($0D), etc.

.ensure_gbc_sheet
  LDA.b $BC : CMP.b #$3B : BEQ .done
.enter_mermaid
  LDA.b #!MERMAID_FORM_ID : STA.w !CurrentMask
  LDA.b #$3B : STA.b $BC
  LDA.b #$FF : STA.l Mermaid_UploadedFrame
  JSL UpdateGbcPalette
  BRA .done

.not_underwater
  LDA.w !CurrentMask
  CMP.b #!MERMAID_FORM_ID : BNE .done
  LDA.b #$FF : STA.l Mermaid_UploadedFrame
  LDA.b $1B : BNE .restore_indoors
  LDA.b $8A
  CMP.b #$40 : BCC .restore_human
  CMP.b #$80 : BCS .restore_human
.restore_gbc
    LDA.b #$06 : STA.w !CurrentMask
    LDA.b #$3B : STA.b $BC
    JSL UpdateGbcPalette
    BRA .done
.restore_indoors
  ; In Eon Abyss interiors ($7EF3CA != 0), climbing out of Jabu water onto dry
  ; floor restores GBC Link ($06); in Light World interiors restore Human ($00).
  LDA.l $7EF3CA : BNE .restore_gbc
.restore_human
  STZ.w !CurrentMask
  LDA.b #$10 : STA.b $BC
  JSL Palette_ArmorAndGloves

.done
  PLP
  RTL
}

; NMI Link DMA prefix entered from TapRoll_LinkDmaPrefix.native.
; Entry invariants: M=8, X=16, DBR=$00, VMAIN ($2115)=$80, DMA0=$1801.
; - Non-Mermaid (!CurrentMask != $0E): clears both DMA tags ($FF), sets
;   VMADDR=$4100, and exits to vanilla Link DMA at $008A12.
; - Mermaid (!CurrentMask == $0E): computes directional frame 0..5 (Up/Down/Side x 2)
;   plus +6 when deep swimming ($5D == $04). Streams 2 x 128 B bursts into VRAM
;   $4000/$4100 on frame change (0 B on cache hit) and exits to $008A5C with
;   exact continuation invariants Y=$4050, X=$0040.
Mermaid_LinkDmaPrefix:
{
  LDA.w !CurrentMask : CMP.b #!MERMAID_FORM_ID : BEQ .active
    LDA.b #$FF
    STA.l Mermaid_UploadedFrame
    STA.l !FlipRoll_UploadedTag
if defined("GORON_MASK_DEFINED")
    JML Goron_LinkDmaPrefix
else
    LDY.w #$4100 : STY.w $2116
    JML $008A12
endif

.active
  ; Map $2F & $06 (0=Up, 2=Down, 4=Left, 6=Right) -> base 0, 2, 4, 4.
  LDA.b $2F : AND.b #$06
  CMP.b #$04 : BCC +
    LDA.b #$04
  +
  PHA
  ; Alternating swim stroke bit from (($1A >> 3) & 1).
  LDA.b $1A : AND.b #$08 : BEQ +
    LDA.b #$01 : BRA ++
  +
    LDA.b #$00
  ++
  CLC : ADC 1, S : STA 1, S
  ; Deep water swimming ($5D == $04) uses Tile 0 slots (frames 6..11).
  LDA.b $5D : CMP.b #$04 : BNE +
    LDA 1, S : CLC : ADC.b #$06 : STA 1, S
  +
  PLA
  CMP.l Mermaid_UploadedFrame : BEQ .cache_hit
    STA.l Mermaid_UploadedFrame
    PHA
    LDA.b #$FF : STA.l !FlipRoll_UploadedTag
    PLA
    XBA : LDA.b #$00            ; C = frame * 256
    REP #$20
    CLC : ADC.w #Mermaid_GfxData
    TAY                         ; Y = low 16 bits in Bank $71
    SEP #$20
    LDA.b #Mermaid_GfxData>>16 : STA.w $4304

    ; Burst 1 — Top rows of Tile 0 + Tile 1 (128 B) -> VRAM $4000..$403F
    LDX.w #$4000 : STX.w $2116
    STY.w $4302
    LDX.w #$0080 : STX.w $4305
    LDA.b #$01 : STA.w $420B

    ; Burst 2 — Bottom rows of Tile 0 + Tile 1 (128 B) -> VRAM $4100..$413F
    LDX.w #$4100 : STX.w $2116
    REP #$20
    TYA : CLC : ADC.w #$0080 : STA.w $4302
    SEP #$20
    LDX.w #$0080 : STX.w $4305
    LDA.b #$01 : STA.w $420B

.cache_hit
  LDY.w #$4050 : STY.w $2116
  LDX.w #$0040
  JML $008A5C
}

Mermaid_Bank71End:
assert pc() <= $71F700, "Mermaid form code overflowed into the D7 ship kit slice ($71F700, gen_wall_profiles.py)"
pullpc
