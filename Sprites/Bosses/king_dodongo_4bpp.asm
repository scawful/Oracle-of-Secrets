; =============================================================================
; Goron Mines Boss - King Dodongo ($92, Room $00C8) 4BPP Slot-2 + SP-5 Engine
; =============================================================================
; Streams the clean 2,048 B Volcanic Armored King Dodongo Slot-2 sheet
; (Data/graphics/bosses/king_dodongo_slot2.4bpp) over 8 NMI frames (256 B/f)
; via MidframeGuards_NmiDispatch + NmiArbiter_TrySpend into VRAM $5800..$5BFF,
; keeps full multi-directional 4BPP sheet + .pal in ROM Bank $70, applies the
; 15-color Volcanic Armored Dodongo SP-5 palette to $7EC4A2/$7EC6A2, and skips
; leftover Helmasaur $CE/$CF/$DE/$AE/$C0..$C8 corner/mask sparkles in $00C8.
;
; ROM Partition: Bank $70 ($70B400..$70FFFF, after AbyssGbcEnm_Bank70End $70B333)
; WRAM Partition: $7F5AF0..$7F5AF3 (inside UNUSED_7F5A58..$7F5AFF)
; =============================================================================

!KING_DODONGO_NMI_UPLOAD = 1

if not(defined("KING_DODONGO_WRAM_DEFINED"))
  !KING_DODONGO_WRAM_DEFINED = 1
  KingDodongo_VramState  = $7F5AF0 ; 1B: 0=idle, $80..$87=NMI DMA stages, $01=live
  KingDodongo_LastRoomLo = $7F5AF1 ; 1B: cached $A0
  KingDodongo_LastRoomHi = $7F5AF2 ; 1B: cached $A1
  KingDodongo_PalApplied = $7F5AF3 ; 1B: 0=default/restored, 1=Volcanic SP-5 loaded
endif

pushpc

org $70B400 ; @manifest-org-bank=$70
KingDodongo_Bank70Start:

; Returns C=1 if indoors in Room $00C8, else C=0. Preserves X, Y. Uses 8-bit A.
KingDodongo_IsRoomC8:
{
  SEP #$20
  LDA.b $1B : BEQ .no
  LDA.b $A0 : CMP.b #$C8 : BNE .no
  LDA.b $A1 : BNE .no
    SEC
    RTS
  .no
  CLC
  RTS
}

; Preserves A, X, Y, P, DBR.
KingDodongo_EnsureLoaded:
{
  PHP : PHB : PHK : PLB
  REP #$30 : PHA : PHX : PHY
  SEP #$30

  JSR KingDodongo_IsRoomC8 : BCS .in_c8
    ; Outside Room $00C8: clear cached active flags cleanly.
    LDA.l KingDodongo_VramState : BEQ .exit
      LDA.b #$00
      STA.l KingDodongo_VramState
      STA.l KingDodongo_PalApplied
      BRA .exit

  .in_c8
  LDA.l KingDodongo_VramState : BEQ .arm
  LDA.b $A0 : CMP.l KingDodongo_LastRoomLo : BNE .arm
  LDA.b $A1 : CMP.l KingDodongo_LastRoomHi : BEQ .sync_pal

  .arm
  LDA.b $A0 : STA.l KingDodongo_LastRoomLo
  LDA.b $A1 : STA.l KingDodongo_LastRoomHi
  LDA.b #$80 : STA.l KingDodongo_VramState
  LDA.b #$00 : STA.l KingDodongo_PalApplied

  .sync_pal
  ; Write colors 1..15 (bytes +2..+30) to backup buffer PALB_SPR5A+2 ($7EC4A2).
  REP #$30
  LDX.w #$001C
  .pal_backup_loop
    LDA.l KingDodongo_PalData+2, X
    STA.l $7EC4A2, X
    DEX : DEX : BPL .pal_backup_loop
  SEP #$30

  ; During room fade-in ($11 != 0), vanilla builds $7EC6xx additively from $7EC4xx.
  ; Once normal dungeon play ($10 == $07, $11 == $00) is active, mirror once to $7EC6A2.
  LDA.b $10 : CMP.b #$07 : BNE .exit
  LDA.b $11 : BNE .exit
  LDA.l KingDodongo_PalApplied : BNE .exit
    REP #$30
    LDX.w #$001C
    .pal_live_loop
      LDA.l KingDodongo_PalData+2, X
      STA.l $7EC6A2, X
      DEX : DEX : BPL .pal_live_loop
    SEP #$30
    LDA.b #$01 : STA.l KingDodongo_PalApplied
    INC.b $15

  .exit
  REP #$30 : PLY : PLX : PLA
  PLB : PLP
  RTL
}

; Restores vanilla SP-5 (C1..C7 via Palette_SpriteAux3 + zeroes C8..C15) when leaving Room $00C8.
; Preserves A, X, Y, P, DBR.
KingDodongo_RestorePalette:
{
  PHP : PHB : PHK : PLB
  REP #$30 : PHA : PHX : PHY
  SEP #$30

  LDA.b #$00 : STA.l KingDodongo_VramState
  LDA.l KingDodongo_PalApplied : BEQ .done
  LDA.b #$00 : STA.l KingDodongo_PalApplied

  LDA.b $00 : PHA
  LDA.b $01 : PHA
  LDA.b $02 : PHA
  JSL Palette_SpriteAux3
  SEP #$30
  PLA : STA.b $02
  PLA : STA.b $01
  PLA : STA.b $00

  REP #$30
  LDX.w #$000E
  LDA.w #$0000
  .clear_upper
    STA.l $7EC4B0, X
    STA.l $7EC6B0, X
    DEX : DEX : BPL .clear_upper

  LDX.w #$000C
  .copy_lower
    LDA.l $7EC4A2, X
    STA.l $7EC6A2, X
    DEX : DEX : BPL .copy_lower
  SEP #$30
  INC.b $15

  .done
  REP #$30 : PLY : PLX : PLA
  PLB : PLP
  RTL
}

; Called from MidframeGuards_NmiDispatch ($008B25) when KingDodongo_VramState < 0.
; Returns SEC if 256 B DMA executed this frame, CLC if declined/yielded/idle.
KingDodongo_NmiUpload:
{
  PHP : PHB : PHK : PLB
  SEP #$30

  LDA.l KingDodongo_VramState : BMI .check_room
    .yield
    PLB : PLP
    CLC
    RTL

  .check_room
  JSR KingDodongo_IsRoomC8 : BCS .room_ok
    LDA.b #$00
    STA.l KingDodongo_VramState
    STA.l KingDodongo_PalApplied
    BRA .yield

  .room_ok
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
  ; VRAM word dest = $5800 + (stage << 7) (128 words = 256 B per stage)
  LDA.l KingDodongo_VramState : AND.w #$0007
  ASL #7 : CLC : ADC.w #$5800
  STA.l $2116

  ; ROM source addr = KingDodongo_Slot2Data + (stage << 8)
  LDA.l KingDodongo_VramState : AND.w #$0007
  XBA : CLC : ADC.w #KingDodongo_Slot2Data
  STA.l $4302

  LDA.w #$1801 : STA.l $4300
  LDA.w #$0100 : STA.l $4305

  SEP #$20
  LDA.b #KingDodongo_Slot2Data>>16 : STA.l $4304
  LDA.b #$01 : STA.l $420B

  ; Restore vanilla DMA0 defaults ($7E:0ADC) expected by ALTTP NMI handlers.
  LDA.b #$7E : STA.l $4304
  REP #$20 : LDA.w #$0ADC : STA.l $4302
  SEP #$30

  LDA.l KingDodongo_VramState : AND.b #$07
  CMP.b #$07 : BEQ .finished
    LDA.l KingDodongo_VramState : INC A : STA.l KingDodongo_VramState
    BRA .done_dma
  .finished
    LDA.b #$01 : STA.l KingDodongo_VramState

  .done_dma
  PLY : PLX
  PLB : PLP
  SEC
  RTL
}

; Replaces $1E:856B entry. Always refreshes Slot 2 + SP-5 in Room $00C8.
; Room $00C8: advances $90/+$40, $92/+$10 and returns C=1 (skipping $CE/$CF/$DE sparkles).
; Elsewhere: advances $90/+$40 in 16-bit A and returns C=0 to run vanilla $1E:8575.
KingDodongo4bpp_EyeSparkleHook:
{
  JSL KingDodongo_EnsureLoaded|$800000
  SEP #$20
  LDA.b $1B : BEQ .vanilla
  LDA.b $A0 : CMP.b #$C8 : BNE .vanilla
  LDA.b $A1 : BNE .vanilla
    REP #$20
    LDA.b $90 : CLC : ADC.w #$0040 : STA.b $90
    LDA.b $92 : CLC : ADC.w #$0010 : STA.b $92
    SEP #$20
    SEC
    RTL
  .vanilla
  REP #$20
  LDA.b $90 : CLC : ADC.w #$0040 : STA.b $90
  CLC
  RTL
}

; Returns C=1 in Room $00C8 (to skip $1E:87F0 mask sparkle OAM), else C=0. Preserves A/X/Y.
KingDodongo4bpp_CheckRoomC8:
{
  PHP : SEP #$20
  LDA.b $1B : BEQ .no
  LDA.b $A0 : CMP.b #$C8 : BNE .no
  LDA.b $A1 : BNE .no
    PLP
    SEC
    RTL
  .no
  PLP
  CLC
  RTL
}

; Advances mask OAM pointers ($90 += $20, $92 += $08) and sets M=8 for $1E:86C6.
KingDodongo4bpp_AdvanceMaskOam:
{
  REP #$20
  LDA.b $90 : CLC : ADC.w #$0020 : STA.b $90
  LDA.b $92 : CLC : ADC.w #$0008 : STA.b $92
  SEP #$20
  RTL
}

KingDodongo_Slot2Data:
  incbin "../../Data/graphics/bosses/king_dodongo_slot2.4bpp"
KingDodongo_Slot2DataEnd:
assert KingDodongo_Slot2DataEnd == KingDodongo_Slot2Data+2048, "Expected 2048 B Slot 2 Dodongo art"

KingDodongo_4bppData:
  incbin "../../Data/graphics/bosses/king_dodongo.4bpp"
KingDodongo_4bppDataEnd:
assert KingDodongo_4bppDataEnd == KingDodongo_4bppData+14048, "Expected 14048 B compiled Dodongo art"

KingDodongo_PalData:
  incbin "../../Data/graphics/bosses/king_dodongo.pal"
KingDodongo_PalDataEnd:
assert KingDodongo_PalDataEnd == KingDodongo_PalData+32, "Expected 32 B Volcanic Dodongo palette"

KingDodongo_Bank70End:
assert pc() <= $710000, "KingDodongo Bank $70 overflowed into Bank $71 ($710000)"

; =============================================================================
; Bank $1E Hooks: Suppress leftover Helmasaur corner/mask sparkles in Room $00C8
; =============================================================================
assert read4($1E856B) == $90A520C2 && read4($1E856F) == $00406918 && read2($1E8573) == $9085, "Unexpected $1E:856B Helmasaur eye sparkle prologue"
org $1E856B ; @hook module=Sprites name=KingDodongo4bpp_EyeSparkleHook kind=jsl target=KingDodongo4bpp_EyeSparkleHook
  JSL KingDodongo4bpp_EyeSparkleHook|$800000
  BCC +
    RTS
  +
  NOP #3
assert pc() == $1E8575, "Expected $1E:8575 alignment after EyeSparkleHook"

assert read4($1E86AE) == $F02008A9 && read1($1E86B2) == $87 && read4($1E86C3) == $20E29285 && read2($1E86C7) == $10BD, "Unexpected $1E:86AE Helmasaur mask draw"
org $1E86AE ; @hook module=Sprites name=KingDodongo4bpp_MaskSparkleHook kind=jsl target=KingDodongo4bpp_CheckRoomC8
  JSL KingDodongo4bpp_CheckRoomC8|$800000
  BCS +
    LDA.b #$08 : JSR $87F0
  +
  JSL KingDodongo4bpp_AdvanceMaskOam|$800000
  NOP #10
assert pc() == $1E86C7, "Expected $1E:86C7 alignment after MaskSparkleHook"

pullpc
