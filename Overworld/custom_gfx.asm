; Legacy raw boat sheets for wide $38/$39 (Dragon Ship).
; Docks $30/$31 use ordinary graphics-sheet assignments. $8A = parent area.
CheckForChangeGraphicsNormalLoadBoat:
{
if !SPECIAL_OVERWORLD_RESOURCES_ENABLED == 1
  ; Existing blanked normal/map-close/Soaring callback owns direct VRAM DMA.
  JSL SpecialOverworldGraphicsNormalLoad
endif
  LDA.b $1B : BNE .not_korok_cove
  LDA.b $8A : CMP.b #$81 : BNE .not_korok_cove
    JSL ApplyKorokSpriteSheets
    BRA .check_boat
  .not_korok_cove
  LDA.b #$00 : STA.l Korok_VramState
  STA.l $7E0AA5
  .check_boat
if defined("DISABLE_SPRITES")
if !DISABLE_SPRITES == 0
  LDA.b $1B : BNE .boat
  LDA.b $8A : CMP.b #!GirlMakuArea : BNE .boat
    JSL GirlMaku_BlankedGraphics
  .boat
endif
endif
  LDA.b $1B : BNE .boat_area
  LDA $8A : CMP.b #$38 : BNE .boat_area
  .load
    PHB : PHK : PLB
    JSR ApplyGraphics1
    JSR ApplyGraphics2
    PLB
  .boat_area
  RTL
}

macro ApplyGraphicsSheet(sheet, dest)
  %ApplyGraphicsSpan(<sheet>, <dest>, $2000)
endmacro

; Same normal-load DMA path, also used for the six shared deck characters.
macro ApplyGraphicsSpan(sheet, dest, count)
  REP #$20                ; A = 16, XY = 8
  LDX #$80 : STX $2115    ; Set the video port register every time we write it increase by 1
  LDA #<dest> : STA $2116 ; Destination of the DMA $7800 in vram <- this need to be divided by 2
  LDA #$1801 : STA $4300  ; DMA Transfer Mode and destination register
                          ; "001 => 2 registers write once (2 bytes: p, p+1)"
  LDA.w #<sheet>     : STA $4302
  LDX.b #<sheet>>>16 : STX $4304
  LDA #<count> : STA $4305
  LDX #$01 : STX $420B    ; Execute the DMA
  SEP #$30
endmacro

ApplyGraphics1:
{
  %ApplyGraphicsSheet(BoatBitmap, $2C00)
  RTS
}

ApplyGraphics2:
{
  %ApplyGraphicsSheet(AdditionalBitmap, $5000)
  RTS
}

if not(defined("DEKU_LEAF_WRAM_DEFINED"))
  !DEKU_LEAF_WRAM_DEFINED = 1
  DekuLeaf_VramState = $7F57F5
endif

ApplyKorokSpriteSheets:
{
  PHP
  SEP #$30
  LDA.b $13 : AND.b #$80 : BEQ .stream_nmi

  ; Screen is genuinely in forced blank ($13 bit 7 set): immediate linear 6 KB DMA.
  ; Never write INIDISP ($2100) here; ALTTP unblanks after normal load completes.
  PHB : LDA.b #$00 : PHA : PLB
  LDA.b #$80 : STA.w $2115
  REP #$20
  LDA.w #$5000 : STA.w $2116
  LDA.w #$1801 : STA.w $4300
  LDA.w #KorokSpriteSheets : STA.w $4302
  LDA.w #$1800 : STA.w $4305
  SEP #$20
  LDA.b #KorokSpriteSheets>>16 : STA.w $4304
  LDA.b #$01 : STA.w $420B
  STA.l Korok_VramState
  STA.l $7E0AA5
  LDA.b #$00 : STA.l DekuLeaf_VramState
  if defined("DYNAMIC_VRAM_WRAM_DEFINED")
    STA.l DekuBaba_VramState
  endif
  if defined("MIDFRAME_NMI_WRAM_DEFINED")
    STA.l Wolfos_VramState
  endif
  if defined("GLACIA_WITCHES_WRAM_DEFINED")
    STA.l GlaciaWitches_VramState
  endif
  if defined("WIND_TRIBE_WRAM_DEFINED")
    STA.l WindTribe_VramState
  endif
  if defined("SKY_LOOMI_WRAM_DEFINED")
    STA.l SkyLoomi_VramState
  endif
  if defined("RUNNING_MAN_WRAM_DEFINED")
    STA.l RunningMan_VramState
  endif
  if defined("KYDROG_NMI_UPLOAD")
    JSL Kydrog4bpp_OnCustomGfxAndSlot1|$800000
  elseif defined("NMI_ARBITER_DEFINED")
    JSL Slot1_InvalidateAll|$800000
  endif
  PLB
  PLP
  RTL

  .stream_nmi
  ; Display is live: never force-blank mid-frame; stage 24x 256 B/f across NMI.
  ; Keep active stages ($80..$97) intact if EnsureSheets runs each frame.
  LDA.l Korok_VramState
  BMI .already_streaming
    LDA.b #$80 : STA.l Korok_VramState
  .already_streaming
  PLP
  RTL
}

!KOROK_NMI_DEFINED = 1
Korok_NmiUpload:
{
  PHP
  SEP #$30
  LDA.l Korok_VramState
  BPL .idle
  CMP.b #$98 : BCC +
    JMP .mark_ready
  +
  LDA.l Nmi_CustomDmaUsed : BEQ .run_dma
  .idle
  PLP
  RTL

  .run_dma
  PHB : LDA.b #$00 : PHA : PLB
  LDA.l Korok_VramState : SEC : SBC.b #$80  ; A = 0..23
  TAX
  LDA.b #$80 : STA.w $2115
  REP #$20
  TXA : AND.w #$00FF
  XBA                                     ; stage * $0100
  PHA
  LSR : CLC : ADC.w #$5000 : STA.w $2116  ; VRAM word $5000 + stage * $80
  PLA : CLC : ADC.w #KorokSpriteSheets : STA.w $4302
  LDA.w #$1801 : STA.w $4300
  LDA.w #$0100 : STA.w $4305
  SEP #$20
  LDA.b #KorokSpriteSheets>>16 : STA.w $4304
  LDA.b #$01 : STA.w $420B
  STA.l Nmi_CustomDmaUsed

  ; Restore DMA0 source bank ($7E) and address ($0ADC) for vanilla $008B5C AnimBG
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20

  ; Invalidate Slot-1 ($5400+) at stage 8 and Slot-2 ($5800+) at stage 16 so
  ; partial Korok streams never expose corrupted tiles on live frames.
  CPX.b #$08 : BNE .not_slot1_start
    if defined("NMI_ARBITER_DEFINED")
      LDA.b #$00 : JSL Slot1_InvalidateAll|$800000
    endif
  .not_slot1_start
  CPX.b #$10 : BNE .not_slot2_start
    LDA.b #$00 : STA.l DekuLeaf_VramState
    if defined("DYNAMIC_VRAM_WRAM_DEFINED")
      STA.l DekuBaba_VramState
    endif
    if defined("MIDFRAME_NMI_WRAM_DEFINED")
      STA.l Wolfos_VramState
    endif
    if defined("GLACIA_WITCHES_WRAM_DEFINED")
      STA.l GlaciaWitches_VramState
    endif
  .not_slot2_start

  TXA : INC A : CMP.b #24 : BCS .complete
    CLC : ADC.b #$80
    STA.l Korok_VramState
    PLB
    PLP
    RTL
  .complete
  PLB
  .mark_ready
  LDA.b #$01
  STA.l Korok_VramState
  STA.l $7E0AA5
  LDA.b #$00 : STA.l DekuLeaf_VramState
  if defined("DYNAMIC_VRAM_WRAM_DEFINED")
    STA.l DekuBaba_VramState
  endif
  if defined("MIDFRAME_NMI_WRAM_DEFINED")
    STA.l Wolfos_VramState
  endif
  if defined("GLACIA_WITCHES_WRAM_DEFINED")
    STA.l GlaciaWitches_VramState
  endif
  if defined("WIND_TRIBE_WRAM_DEFINED")
    STA.l WindTribe_VramState
  endif
  if defined("SKY_LOOMI_WRAM_DEFINED")
    STA.l SkyLoomi_VramState
  endif
  if defined("RUNNING_MAN_WRAM_DEFINED")
    STA.l RunningMan_VramState
  endif
  if defined("KYDROG_NMI_UPLOAD")
    JSL Kydrog4bpp_OnCustomGfxAndSlot1|$800000
  elseif defined("NMI_ARBITER_DEFINED")
    JSL Slot1_InvalidateAll|$800000
  endif
  PLP
  RTL
}

; Relocated from Bank $34 Overworld code stream to dedicated upper asset banks
; (DMA-only via ApplyGraphics1/2 and ApplyKorokSpriteSheets/Korok_NmiUpload; saves 24,576 B in Bank $34).
pushpc
org $57C000
OverworldBoatGfx_DataStart:
BoatBitmap:
  incbin "Data/graphics/overworld/boat_bg.4bpp"
AdditionalBitmap:
  incbin "Data/graphics/overworld/boat_obj.4bpp"
OverworldBoatGfx_DataEnd:
assert pc() <= $580000, "OverworldBoatGfx overflowed $57C000-$57FFFF"

org $59C000
KorokSpriteSheets_DataStart:
KorokSpriteSheets:
  incbin "Data/graphics/npcs/korok_spirits.4bpp"
KorokSpriteSheets_DataEnd:
assert pc() <= $59D800, "KorokSpriteSheets overflowed $59C000-$59D7FF"
pullpc

if defined("DISABLE_SPRITES")
if !DISABLE_SPRITES == 0
  incsrc "girl_maku_gfx.asm"
endif
endif
