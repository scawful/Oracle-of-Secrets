; =========================================================
; Majora's Mask-Style Ground Deku Flower VRAM Streamer & 4BPP Art
; (Included from Sprites/all_sprites.asm, Bank $32, before pig_moblin.asm)
;
; Keeps Bank $2B untouched (0 bytes in Bank $2B).
; Uses 3 transient WRAM bytes in UNUSED_7F5000 ($7F57F5-$7F57F7).
; Streams 512 bytes (Data/graphics/items/deku_flower_pad.4bpp) in 2 staged
; VBlank frames (<= 256 B/frame) into Page 1 SP2 ($5800-$5B3F):
;   Stage 1 ($80 -> $81, 256 B): Open Launch Pad  -> $5800/$5900 ($80) & $5820/$5920 ($82)
;   Stage 2 ($81 -> $01, 256 B): Coiled Bud (F4)  -> $5A00/$5B00 ($A0) & $5A20/$5B20 ($A2)
;
; Zero VRAM overlap with MagicBean ($A4/$A6/$A8), NightPoe ($EC/$EE),
; LyraSea ($C8/$CA/$E8/$EA), PigMoblin ($C0-$C6/$CC-$CE/$E0-$E6),
; Whirlpool ($C4/$C6/$E4/$E6), Epona, GustJar, Bombchu, or LilyPad.
; Authored strictly in Universal OAM Palette 1 (SP1, attr $23/$63).
; =========================================================

!DEKU_LEAF_NMI_UPLOAD = 1

DekuLeaf_GfxCodeStart:

; ---------------------------------------------------------
; DekuLeaf_EnsureVramLoaded (called JSL from Sprite_DekuLeaf_Prep & Draw)
; Preserves A, X, Y, P, and DBR.
; ---------------------------------------------------------
DekuLeaf_EnsureVramLoaded:
{
  PHP : PHA : PHY
  SEP #$30

  LDA.l DekuLeaf_VramState : BEQ .need
  JSR .get_area_key
  CMP.l DekuLeaf_LastArea : BNE .need
  TYA : CMP.l DekuLeaf_LastInd : BNE .need
  PLY : PLA : PLP
  RTL

.need
  JSR .get_area_key
  STA.l DekuLeaf_LastArea
  TYA : STA.l DekuLeaf_LastInd
  LDA.b #$80 : STA.l DekuLeaf_VramState
  PLY : PLA : PLP
  RTL

; Out: A = area ($8A) outdoors or room low ($A0) indoors;
;      Y = $00 outdoors or ($80 | ($A1 & $01)) indoors. Preserves X.
.get_area_key
  LDA.b $1B : BNE .indoors
    LDA.b $8A
    LDY.b #$00
    RTS
.indoors
  LDA.b $A1 : AND.b #$01 : ORA.b #$80 : TAY
  LDA.b $A0
  RTS
}

; ---------------------------------------------------------
; 2-Frame Staged NMI VRAM Streamer — tail-called from PigMoblin_NmiUpload.
; Entry: M=8, X=16, DBR=$00; DMA0=$1801, VMAIN=$80. Peak DMA <= 256B/frame.
; Exit : A, X, Y, P, DBR preserved; $4304=$7E, $4302=$0ADC restored cleanly.
; ---------------------------------------------------------
DekuLeaf_NmiUpload:
{
  PHP : PHA
  LDA.l DekuLeaf_VramState : BPL .fast_exit

  ; Upload only during active settled gameplay ($11 == 0 in $07 Indoors, $09 OW,
  ; $0B Special OW) so dungeon door-transition spriteset DMA cannot overwrite
  ; $5800 after Stage 1 flips DekuLeaf_VramState from $80 to $81/$01.
  LDA.b $11 : BNE .fast_exit
  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
.fast_exit
  PLA : PLP
  if defined("DEKU_BABA_NMI_UPLOAD")
    JML DekuBaba_NmiUpload
  else
    RTL
  endif

.mod_ok
if defined("NMI_ARBITER_DEFINED")
  REP #$20
  LDA.w #256
  JSL NmiArbiter_TrySpend|$800000
  SEP #$20
  BCS .fast_exit
endif
  PHX : PHY
  LDA.b #DekuLeaf_PadGfxStart>>16 : STA.w $4304

  LDA.l DekuLeaf_VramState : CMP.b #$81 : BEQ .stage2

  ; --- Stage 1 ($80 -> $81): Open Pad 256B -> $5800/$5900 ($80) & $5820/$5920 ($82) ---
  LDX.w #$5800 : LDY.w #DekuLeaf_PadGfxStart+$0000 : JSR .dma_row
  LDX.w #$5900 : LDY.w #DekuLeaf_PadGfxStart+$0040 : JSR .dma_row
  LDX.w #$5820 : LDY.w #DekuLeaf_PadGfxStart+$0080 : JSR .dma_row
  LDX.w #$5920 : LDY.w #DekuLeaf_PadGfxStart+$00C0 : JSR .dma_row
  LDA.b #$81 : STA.l DekuLeaf_VramState
  BRA .restore

.stage2
  ; --- Stage 2 ($81 -> $01): Coiled Bud 256B -> $5A00/$5B00 ($A0) & $5A20/$5B20 ($A2) ---
  LDX.w #$5A00 : LDY.w #DekuLeaf_PadGfxStart+$0100 : JSR .dma_row
  LDX.w #$5B00 : LDY.w #DekuLeaf_PadGfxStart+$0140 : JSR .dma_row
  LDX.w #$5A20 : LDY.w #DekuLeaf_PadGfxStart+$0180 : JSR .dma_row
  LDX.w #$5B20 : LDY.w #DekuLeaf_PadGfxStart+$01C0 : JSR .dma_row
  LDA.b #$01 : STA.l DekuLeaf_VramState

.restore
if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
endif
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20
  PLY : PLX : PLA : PLP
if defined("NMI_ARBITER_DEFINED") && defined("DEKU_BABA_NMI_UPLOAD")
  JML DekuBaba_NmiUpload
else
  RTL
endif

.dma_row
  STX.w $2116
  STY.w $4302
  REP #$20
  LDA.w #$0040 : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B
  RTS
}

; 512 bytes = 4 x 16x16 blocks (Open Top/Bot + Coiled Bud Top/Bot), SP1 exact.
; Generated & verified by Scripts/Generate/build_deku_flower_art.py.
DekuLeaf_PadGfxStart:
  incbin "Data/graphics/items/deku_flower_pad.4bpp"
DekuLeaf_PadGfxEnd:

assert DekuLeaf_PadGfxEnd-DekuLeaf_PadGfxStart == $0200, "Deku flower pad GFX must be 512 bytes (4 x 16x16)"
assert (DekuLeaf_PadGfxStart>>16) == ((DekuLeaf_PadGfxEnd-1)>>16), "Deku flower pad DMA source crossed bank"

DekuLeaf_GfxCodeEnd:
print "Deku Flower MM GFX bytes: ", dec(DekuLeaf_GfxCodeEnd-DekuLeaf_GfxCodeStart)
