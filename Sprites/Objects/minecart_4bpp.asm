; =============================================================================
; Minecarts ($A3) & SwitchTrack ($B0) 4BPP NMI VRAM & SP-6 CGRAM Uploader
;
; Bank $74 tail ($74D280..$74DCFF, after MapleEvent_Bank74End = $74D216; wall-kit streams own $74DD00+):
;   - 0 bytes added to Bank $2B / Bank $30 / Bank $32 / Bank $55 / Bank $5C / $70 / $71.
;   - Streams Data/graphics/sprites/minecart_switch.4bpp (2,048 B) into OBJ Slot 1
;     ($5400..$57FF, CHR $40..$7F) across 8 x 256 B/f stages via NmiArbiter_TrySpend.
;   - Syncs 15-color Iron+Brass+Emerald Data/graphics/sprites/minecart_switch.pal
;     into SP-6 ($7EC4C2..$7EC4DE / $7EC6C2..$7EC6DE), restoring C8..C15 on exit.
;   - Preserves 100% of Sprites/Objects/minecart.asm rail movement, passenger/Goron
;     Link mechanics, PolsVoice ($A4) SP-5, Mineswitch ($AF) SP-3, and SwitchTrack.
; =============================================================================

if not(defined("MINECART_4BPP_NMI_UPLOAD"))
  !MINECART_4BPP_NMI_UPLOAD = 1
endif

; Fallback WRAM equates for standalone Asar/LakeSNES harness tests
if not(defined("MINECART_CUCCO_CAT_WRAM_DEFINED"))
  Minecart_VramState   = $7F5AE0
  Minecart_LastRoomLo  = $7F5AE1
  Minecart_LastRoomHi  = $7F5AE2
  Minecart_LastInd     = $7F5AE3
  Minecart_PalApplied  = $7F5AE4
  Minecart_LastWorld   = $7F5AE5
  Cat_VramState        = $7F5AE6
  Cucco_VramState      = $7F5AEC
endif

pushpc
if defined("MapleEvent_Bank74End")
  assert MapleEvent_Bank74End <= $74D280, "MapleEvent overlapped Minecart4Bpp Bank $74 tail ($74D280)"
endif
assert read4($74D280) == $00000000 || read4($74D280) == $FFFFFFFF, "Bank $74 tail ($74D280) preimage is non-empty"

org $74D280 ; @manifest-org-bank=$74
Minecart4Bpp_Bank74Start:

; Checks whether current scene is a non-Abyss dungeon room with live $A3 or $B0.
; Entry: M=8, X=8 or 16, DBR=$00 (or any; uses long reads). Preserves X.
; Out: C=1 active, C=0 inactive.
Minecart_HasRoomActor:
{
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .no
  LDA.l $7E001B : BEQ .no
  PHP
  REP #$10
  PHX
  SEP #$30
  LDX.b #$0F
.scan
  LDA.l SprState, X : BEQ .next
    LDA.l SprType, X
    CMP.b #$A3 : BEQ .yes
    CMP.b #$B0 : BEQ .yes
.next
  DEX : BPL .scan
  REP #$10
  PLX
  PLP
.no
  CLC
  RTS
.yes
  REP #$10
  PLX
  PLP
  SEC
  RTS
}

; Writes Minecart 15-color SP-6 palette (C1..C15) to $7EC4C2 and $7EC6C2 buffers.
; Entry: M=8, X=8, DBR=$74 (or long). Preserves X, Y, P.
Minecart_WriteSp6Palette:
{
  PHP : PHX : PHY
  REP #$30
  LDY.w #$0000
.loop
  TYX
  LDA.l Minecart_PalStart+2, X
  STA.l PALB_SPR6A+2, X
  STA.l PAL_SPR6A+2, X
  INY #2
  CPY.w #30 : BCC .loop
  SEP #$30
  INC.b $15 ; NMICGRAM
  PLY : PLX : PLP
  RTS
}

; Called from Sprite_Minecart_Prep/Long and Sprite_RotatingTrack_Prep/Long.
; Preserves all caller registers (A, X, Y, P, DBR).
Minecart_EnsureVramLoaded:
{
  PHP
  REP #$30
  PHA : PHX : PHY : PHB
  PHK : PLB
  SEP #$30

  LDA.l $7EF3CA : CMP.b #$40 : BNE +
    BRL .done
  +
  LDA.l $7E001B : BNE +
    BRL .done
  +

  LDA.l Minecart_VramState : BEQ .arm
  LDA.l $7E00A0 : CMP.l Minecart_LastRoomLo : BNE .arm
  LDA.l $7E00A1 : CMP.l Minecart_LastRoomHi : BNE .arm
  LDA.l $7E001B : CMP.l Minecart_LastInd    : BNE .arm

  ; Re-verify SP-6 C1..C15 after room-transition palette fade finishes ($11 == 0)
  ; or if any subsystem cleared SP-6 C15 ($7EC6DE).
  LDA.l Minecart_PalApplied : BEQ .sync_pal_only
  CMP.b #$02 : BEQ .check_c15
  LDA.l $7E0011 : BNE .done
.sync_pal_only
  JSR Minecart_WriteSp6Palette
  LDA.l $7E0011 : BNE .pal_prefade
    LDA.b #$02 : BRA .store_pal_flag
.pal_prefade
  LDA.b #$01
.store_pal_flag
  STA.l Minecart_PalApplied
  BRA .done

.check_c15
  REP #$20
  LDA.l PAL_SPR6A+30 : CMP.l Minecart_PalStart+30
  SEP #$20
  BEQ .done
    JSR Minecart_WriteSp6Palette
    BRA .done

.arm
  LDA.l $7E00A0 : STA.l Minecart_LastRoomLo
  LDA.l $7E00A1 : STA.l Minecart_LastRoomHi
  LDA.l $7E001B : STA.l Minecart_LastInd
  LDA.l $7EF3CA : STA.l Minecart_LastWorld
  LDA.b #$80    : STA.l Minecart_VramState
  JSR Minecart_WriteSp6Palette
  LDA.l $7E0011 : BNE .arm_prefade
    LDA.b #$02 : BRA .arm_pal_done
.arm_prefade
  LDA.b #$01
.arm_pal_done
  STA.l Minecart_PalApplied

.done
  REP #$30
  PLB : PLY : PLX : PLA
  PLP
  RTL
}

; Called on room or area transitions (ZSCustomOverworld, custom_gfx, water_collision).
; Resets VRAM cache and scrubs SP-6 C8..C15 if Minecart palette was active.
; Preserves all caller registers (A, X, Y, P, DBR).
Minecart_CleanupOnRoomOrAreaChange:
{
  PHP
  REP #$30
  PHA : PHX
  SEP #$30
  LDA.b #$00
  STA.l Minecart_VramState
  STA.l Cat_VramState
  STA.l Cucco_VramState
  LDA.l Minecart_PalApplied : BEQ .done
    LDA.b #$00 : STA.l Minecart_PalApplied
    REP #$30
    LDX.w #$0000
    LDA.w #$0000
  .clr_loop
    STA.l PALB_SPR6A+16, X
    STA.l PAL_SPR6A+16, X
    INX #2
    CPX.w #16 : BCC .clr_loop
    SEP #$30
    INC.b $15 ; NMICGRAM
.done
  REP #$30
  PLX : PLA
  PLP
  RTL
}

; Called from MidframeGuards_NmiDispatch ($008B25) when Minecart_VramState < 0.
; Entry contract: M=8, X=16, DBR=$00, VMAIN=$80, DMA0=$1801.
; Out: C=1 if 256 B DMA executed (caller restores $4304=#$7E, X=#$0040); C=0 otherwise.
Minecart_NmiUpload:
{
  JSR Minecart_HasRoomActor : BCC .abort_clear
  LDA.b $A0 : CMP.l Minecart_LastRoomLo : BNE .abort_clear
  LDA.b $A1 : CMP.l Minecart_LastRoomHi : BNE .abort_clear
  LDA.b $1B : CMP.l Minecart_LastInd    : BNE .abort_clear

  LDA.l Minecart_VramState : BPL .ret_clc

  REP #$20
  LDA.w #$0100 ; 256 B stage
  JSL NmiArbiter_TrySpend|$800000
  SEP #$20
  BCS .ret_clc ; denied this frame -> keep state armed

  LDA.b #Minecart_GfxStart>>16 : STA.w $4304

  ; Stage s = Minecart_VramState & #$07 (0..7)
  ; VRAM word = $5400 + (s * 128), DMA0 source = Minecart_GfxStart + (s * 256)
  REP #$20
  LDA.l Minecart_VramState : AND.w #$0007
  PHA
  XBA                                      ; s * 256
  CLC : ADC.w #Minecart_GfxStart&$FFFF : STA.w $4302
  PLA
  ASL #7                                   ; s * 128 words
  CLC : ADC.w #$5400 : STA.w $2116
  SEP #$20

  LDX.w #$0100 : STX.w $4305
  LDA.b #$01   : STA.w $420B

  ; Restore shared DMA0 defaults ($4304=#$7E, $4302=$0ADC)
  LDA.b #$7E   : STA.w $4304
  REP #$20
  LDA.w #$0ADC : STA.w $4302
  SEP #$20

  LDA.l Minecart_VramState : INC A
  CMP.b #$88 : BCC .more_stages
    LDA.b #$01
.more_stages
  STA.l Minecart_VramState
  SEC
  RTL

.abort_clear
  LDA.b #$00 : STA.l Minecart_VramState
.ret_clc
  CLC
  RTL
}

; 2,048 bytes: 128x32 linear 4BPP sheet -> Slot 1 CHR $40..$7F ($5400..$57FF)
Minecart_GfxStart:
  incbin "Data/graphics/sprites/minecart_switch.4bpp"
Minecart_GfxEnd:

; 32 bytes: 15-color Iron+Brass+Emerald SP-6 palette (C0=$0000, C1..C15 BGR555)
Minecart_PalStart:
  incbin "Data/graphics/sprites/minecart_switch.pal"
Minecart_PalEnd:

assert Minecart_GfxEnd-Minecart_GfxStart == $0800, "minecart_switch.4bpp must be 2048 bytes"
assert Minecart_PalEnd-Minecart_PalStart == $0020, "minecart_switch.pal must be 32 bytes"
assert (Minecart_GfxStart>>16) == ((Minecart_GfxEnd-1)>>16), "Minecart GFX DMA source crossed bank"

Minecart4Bpp_Bank74End:
print "Minecart4Bpp Bank $74 end PC: ", pc, " (", dec(Minecart4Bpp_Bank74End-Minecart4Bpp_Bank74Start), " bytes)"
assert pc() <= $74DD00, "Minecart4Bpp ran into Bank $74 wall-kit streams ($74DD00, gen_wall_profiles STREAM_BANK_RANGES)"
pullpc
