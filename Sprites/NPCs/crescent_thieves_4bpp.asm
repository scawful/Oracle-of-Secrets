; =============================================================================
; Crescent Island Thieves — Authentic Minish Cap 4BPP Cast (Slot 1 NMI Streamer)
;
; Host bank: Bank $6A ($6AA400..$6AAFFF, strictly after OcarinaEngine $6AA37F and
;            strictly below $6AB000). Zero bytes in Bank $2B/$30-$32.
; VRAM:      2,048 B linear 128x32 sheet -> Slot 1 ($5400..$57FF, CHR $40..$7F),
;            streamed 8 stages x 256 B/f via NmiArbiter_RunSlot1 (Owner $0B).
; Palette:   Existing live SP7 ($0E | OBJ page 1 = $0F), strictly excluding Link
;            Mail-tint indices 10..12 (zero CGRAM edits, 100% Day/Night safe).
; Cast:      T0 Chief (minish_npcs_02 c6r6), T1 Trader (c9r6),
;            T2 Trickster (minish_npcs_01 c3r6), T3 Brawler (c9r6), 2 frames each.
; =============================================================================

!CRESCENT_THIEVES_NMI_UPLOAD = 1

pushpc
org $6AA400 ; @manifest-org-bank=$6A
CrescentThieves4Bpp_Bank6AStart:

; -----------------------------------------------------------------------------
; CrescentThieves_EnsureVram
; Arms 8-stage Slot 1 linear 4BPP upload when outdoors on Crescent Island
; ($B3/$B4/$BB/$BC). Preserves full 16-bit A, X, Y, caller P, and DBR.
; -----------------------------------------------------------------------------
CrescentThieves_EnsureVram:
{
  PHP
  REP #$30
  PHA : PHX : PHY
  SEP #$30

  LDA.b $1B : BNE .done                    ; outdoors only
  LDA.b $8A
  CMP.b #$B3 : BEQ .area_ok
  CMP.b #$B4 : BEQ .area_ok
  CMP.b #$BB : BEQ .area_ok
  CMP.b #$BC : BNE .done

.area_ok
  REP #$30
  AND.w #$00FF : TAX                       ; X = (0 << 8) | area

if defined("NMI_ARBITER_DEFINED")
  LDY.w #$0000
  SEP #$20
  LDA.b #!Slot1Owner_CrescentThieves
  JSL Slot1_Acquire|$800000
  BCC .check_reload
    LDA.b $8A : STA.l CrescentThieves_LastArea
    BRA .done
.check_reload
  SEP #$20
  LDA.b $19 : BNE .rearm
  LDA.l $7E0412 : BEQ .done
  CMP.b #$10 : BCC .rearm
  BRA .done
.rearm
  LDA.b #$80
  STA.l CrescentThieves_VramState
  STA.l Slot1_Stage
  LDA.b $8A : STA.l CrescentThieves_LastArea
endif

.done
  REP #$30
  PLY : PLX : PLA
  PLP
  RTL
}

; Verify active Crescent Island outdoor context (M=8, X=16, DBR=$00).
CrescentThieves_CheckCtx:
{
  LDA.b $1B : BNE .bad
  LDA.b $8A
  CMP.l CrescentThieves_LastArea : BNE .bad
  CMP.b #$B3 : BEQ .ok
  CMP.b #$B4 : BEQ .ok
  CMP.b #$BB : BEQ .ok
  CMP.b #$BC : BNE .bad
.ok
  SEC : RTS
.bad
  CLC : RTS
}

; Stream one 256-byte linear chunk -> Slot 1 ($5400 + s*$80) (M=8, X=16, DBR=$00).
CrescentThieves_DmaOneStage:
{
  PHX : PHY
  LDA.b #$80 : STA.w $2115
  LDA.b #CrescentThieves_GfxStart>>16 : STA.w $4304

  REP #$20
  LDA.w #$1801 : STA.w $4300
  LDA.l CrescentThieves_VramState : AND.w #$0007
  XBA                                      ; s << 8 ($0000..$0700)
  PHA
  CLC : ADC.w #CrescentThieves_GfxStart&$FFFF : STA.w $4302
  PLA
  LSR A                                    ; s << 7 ($0000..$0380)
  CLC : ADC.w #$5400 : STA.w $2116
  LDA.w #$0100 : STA.w $4305               ; 256 B linear burst
  SEP #$20
  LDA.b #$01 : STA.w $420B

  LDA.l CrescentThieves_VramState : INC A
  CMP.b #$88 : BCC +
    LDA.b #$01                             ; Stage 7 complete -> live!
  +
  STA.l CrescentThieves_VramState
if defined("NMI_ARBITER_DEFINED")
  BPL .stage_done
    STA.l Slot1_Stage
    BRA .stage_sync_end
.stage_done
  PHA
  LDA.b #$00 : STA.l Slot1_Stage
  PLA
.stage_sync_end
endif

  ; Restore DMA0 defaults expected by vanilla NMI ($4304=$7E, $4302=$0ADC).
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w #$0ADC : STA.w $4302
  SEP #$20
  PLY : PLX
  RTS
}

; -----------------------------------------------------------------------------
; CrescentThieves_ArbiterStage
; Priority-3 NmiArbiter_RunSlot1 entry (M=8, X=16, DBR=$00; 256 B already spent).
; Exit: A = updated CrescentThieves_VramState (M=8, X=16, DBR=$00).
; -----------------------------------------------------------------------------
CrescentThieves_ArbiterStage:
{
  SEP #$20
  REP #$10
  JSR CrescentThieves_CheckCtx : BCC .abort
  LDA.l CrescentThieves_VramState
  BPL .ret_state
  CMP.b #$88 : BCS .abort
  LDA.b $19 : BNE .ret_state
  LDA.w $0412 : BEQ +
  CMP.b #$10 : BCC .ret_state
+
  JSR CrescentThieves_DmaOneStage
if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
endif
.ret_state
  LDA.l CrescentThieves_VramState
  RTL
.abort
  LDA.b #$00 : STA.l CrescentThieves_VramState
  RTL
}

; 2,048 bytes: 128x32 linear 4BPP sheet -> Slot 1 CHR $40..$7F ($5400..$57FF)
CrescentThieves_GfxStart:
  incbin "Data/graphics/npcs/crescent_thieves_mc.4bpp"
CrescentThieves_GfxEnd:

assert CrescentThieves_GfxEnd-CrescentThieves_GfxStart == $0800, "CrescentThieves 4BPP GFX must be 2048 bytes (128x32 linear)"
assert (CrescentThieves_GfxStart>>16) == ((CrescentThieves_GfxEnd-1)>>16), "CrescentThieves GFX DMA source crossed bank"

CrescentThieves4Bpp_Bank6AEnd:
print "CrescentThieves4Bpp Bank $6A end PC: ", pc, " (", dec(CrescentThieves4Bpp_Bank6AEnd-CrescentThieves4Bpp_Bank6AStart), " bytes)"
assert pc() <= $6AB000, "CrescentThieves4Bpp exceeded Bank $6A slice ($6AA400..$6AAFFF)"
pullpc
