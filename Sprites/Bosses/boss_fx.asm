; =========================================================
; BossFx: shared boss screen effects (DESIGN M1 wave, M5 palette seek, M7 mosaic)
;
; Any boss or set piece may use these. One owner at a time; the owner calls
; BossFx_Tick once per frame after its BG scroll shadows ($0120 etc.) are final.
;
;   BossFx_WaveStart  A = target amplitude (px, 0-15), Y = speed (sine steps/frame).
;                     Carry clear = HDMA ch6 refused (someone else owns it).
;   BossFx_WaveSet    A = target amplitude, Y = speed. Amplitude ramps 1 px / 4 f.
;   BossFx_PalSeek    A = first CGRAM colour, Y = count (1-8), $00-$02 = long
;                     pointer to the target colours, $03 = frames per step.
;                     Each step moves every R/G/B component 1 toward the target.
;   BossFx_PalFlash   A = frames per step for the decay: the seek colours go
;                     white now and seek back (lightning).
;   BossFx_MosaicPulse A = peak size (1-15): BG1+BG2 mosaic up then down, 2 f/step.
;   BossFx_ShearSet   A = target twist (0-16), Y = swing speed (1-8). Needs the
;                     wave running. The sky tilts about the screen's middle row
;                     (top one way, bottom the other, up to 28 px at the edges)
;                     and the tilt swings back and forth: a vortex twist.
;                     Period 256/speed frames; the twist ramps 1 per 4 frames.
;   BossFx_DriftSet   A = signed sky slide, px/frame (-4..4). 0 = settle back
;                     to a multiple of 32 px (the room's sky pattern repeats).
;   BossFx_ColumnStart A = main-screen layers, Y = sub-screen layers (bit 0 =
;                     BG1, bit 1 = BG2) to cut out inside a vertical column of
;                     light. Carry clear = refused (ch5 or window 2 in use).
;                     Inside the column those layers vanish and the colour math
;                     shows the fixed colour: this needs a room that adds the
;                     subscreen to the backdrop (D8 sky: TM BG2, TS BG1, CGADSUB $20).
;   BossFx_ColumnSet  A = screen X of the column's centre, Y = half width (0 = hidden).
;   BossFx_ColumnSpan A = first lit scanline, Y = last lit scanline + 1 (0..224).
;                     Stored only: the next ColumnSet/ColumnLR builds it. The
;                     start is the full height (0, 224); a cut column stops at
;                     a shield, a band lights only its rows.
;   BossFx_ColumnLR   A = left screen X, Y = right screen X (inclusive; $FF/$00
;                     = hidden): a lit span set by its edges (a side band).
;   BossFx_ColumnColor $00/$01/$02 = R/G/B (0-31) of the light.
;   BossFx_ColumnStop masks, ch5 and fixed colour back as they were.
;   BossFx_Tick       per frame: mosaic, palette, wave ramp + HDMA table.
;   BossFx_Release    stop everything (HDMA ch6 off, mosaic 0). Palette stays.
;   BossFx_RoomLoaded Part00_RoomSprites: release if a fight left anything on.
;
; Column: HDMA channel 5, mode $01 to $2128/$2129 (window 2; vanilla ch7 owns
; window 1 in some rooms). Table: up to 5 entries (hidden rows above, lit rows,
; hidden rows below, each split at 112 lines) + $00, double buffered at
; $7FA2C0/$7FA2D0: each build fills the buffer the frame on screen is not
; reading and points ch5 at it for the next frame.
;
; Hardware: HDMA channel 6, mode $02 (write twice) to $210D BG1HOFS, table in
; bank $7F, double buffered (the frame being shown never reads the table being
; written). Channel 5 stays free for the Lens of Truth; channel 7 is vanilla's.
; 112 visible entries of 2 lines; one sine step per entry (period 64 lines).
; The plain wave is an unrolled build (about 10 lines of CPU a frame); the
; twist adds a Bresenham step per entry (about 25 lines while it runs).
; The NMI already writes $9B to $420C every frame.
;
; Calling convention: JSL, M=8 X=8 in and out; X and Y kept; any DBR (every
; hardware/low-WRAM access is long). Scratch $00-$0D.
; =========================================================

; WRAM $7FA000-$7FA3FF (vanilla UNUSED_7F74D8 block, Core/ram.asm).
BossFx_Row3      = $7FA000 ; 144 x 3 B: amp * sin(k) words at the tables' 3-byte stride
; $7FA1B0-$7FA2AE spare (D8Fx uses $7FA1B0-$7FA1BF).
BossFx_WaveLastStage = $7FA2AF ; last seen BossFx_HostStage (forces immediate rebuild on change)
BossFx_WaveTick      = $7FA2B0 ; 30 Hz alternate-frame counter (odd = rebuild, even = skip)
BossFx_WaveDirty     = $7FA2B1 ; nonzero = force immediate HDMA wave rebuild this frame
BossFx_ShearTarget = $7FA2B2 ; twist target (0-16)
BossFx_ShearPeak   = $7FA2B3 ; current twist peak
BossFx_ShearSpeed  = $7FA2B4 ; swing phase step per frame
BossFx_ShearPhase  = $7FA2B5 ; swing phase (sine index = phase / 8)
BossFx_DriftVel    = $7FA2B6 ; signed px/frame
BossFx_Drift       = $7FA2B8 ; word: sky slide added to $0120
; $7FA2C0-$7FA3DF spare (the old 2-byte-stride row cache).
BossFx_Marker    = $7FA3E0 ; word: !BossFx_MarkerVal while BossFx owns something
BossFx_Buf       = $7FA3E2 ; 0 = table A was built last, 1 = table B
BossFx_Amp       = $7FA3E3 ; current amplitude, px
BossFx_AmpTarget = $7FA3E4
BossFx_Speed     = $7FA3E5
BossFx_Phase     = $7FA3E6
BossFx_RampTick  = $7FA3E7
BossFx_WaveOn    = $7FA3E8 ; 1 = ch6 is ours
BossFx_MosLevel  = $7FA3E9
BossFx_MosPeak   = $7FA3EA ; nonzero while rising
BossFx_PalIdx    = $7FA3EB
BossFx_PalCount  = $7FA3EC ; 0 = no seek running
BossFx_PalStep   = $7FA3ED
BossFx_PalTick   = $7FA3EE
BossFx_HostStage = $7FA3EF ; free for the owner (D8: storm stage)
BossFx_PalTarget = $7FA3F0 ; 8 words

; WRAM $7FA2C0-$7FA2DF: legacy non-repeat column tables (now hosted in RepA/B).
BossFx_ColTblA   = $7FA2C0
BossFx_ColTblB   = $7FA2D0
; WRAM $7FA400-$7FA40F: the light column.
BossFx_ColTop    = $7FA400 ; first lit scanline
BossFx_ColL      = $7FA401 ; window 2 left
BossFx_ColR      = $7FA402 ; window 2 right
BossFx_ColBot    = $7FA403 ; last lit scanline + 1
BossFx_ColBuf    = $7FA404 ; 0 = table A was built last, 1 = B
BossFx_ColMode   = $7FA405 ; 0 = solid/tell, 1 = vertical translucent beam+pulse, 2 = horizontal translucent band
BossFx_ColPulse  = $7FA406 ; screen scanline center of descending sunlight pulse (0 = off)
BossFx_ColOn     = $7FA407 ; 1 = ch5 + window 2 are ours
BossFx_ColMain   = $7FA408 ; TMW bits we set
BossFx_ColSub    = $7FA409 ; TSW bits we set
BossFx_ColFix    = $7FA40A ; 3 B: saved $9C-$9E
assert BossFx_ColFix+3 <= $7FA410, "BossFx column state left $7FA400-$7FA40F"

; WRAM $7FA700-$7FAAFF: double-buffered HDMA tables for window-2 light beams (512 B stride).
BossFx_ColRepA   = $7FA700
BossFx_ColRepB   = $7FA900
assert BossFx_ColRepB+$0200 <= $7FB000, "BossFx column repeat tables left $7FA700-$7FAFFF"

; WRAM $7FA420-$7FA6DF: the wave tables (double buffered).
BossFx_TblA      = $7FA420 ; 337 B: 112 x (hdr $02, lo, hi) + $00
BossFx_TblB      = $7FA580 ; 337 B

!BossFx_MarkerVal = $4642 ; 'BF'
!BossFx_Entries   = 112
!BossFx_TblSize   = ((!BossFx_Entries*3)+1)
!BossFx_RowWords  = (!BossFx_Entries+32)
assert BossFx_Row3+(!BossFx_RowWords*3) <= BossFx_WaveLastStage, "BossFx row cache overlaps the wave/twist state"
assert BossFx_TblA+!BossFx_TblSize <= BossFx_TblB, "BossFx table A overlaps B"
assert BossFx_TblB+!BossFx_TblSize <= $7FA6E0, "BossFx table B left $7FA420-$7FA6DF"
assert BossFx_PalTarget+16 == $7FA400, "BossFx state left $7FA000-$7FA3FF"

; ---------------------------------------------------------

BossFx_WaveStart:
{
  PHA : PHY : PHX
  LDA.b $9B : AND.b #$40 : BEQ .free
    LDA.l BossFx_WaveOn : BEQ .busy
    BRL .ours
  .busy
    PLX : PLY : PLA
    CLC
    RTL
  .free
  JSR BossFx_Claim
  ; Headers and terminators in both tables, values = plain scroll.
  REP #$30
  LDX.w #$0000
  .hdr
    LDA.w #$0002 : STA.l BossFx_TblA, X : STA.l BossFx_TblB, X
    LDA.l $7E0120 : STA.l BossFx_TblA+1, X : STA.l BossFx_TblB+1, X
    INX #3
    CPX.w #(!BossFx_Entries*3) : BCC .hdr
  SEP #$20
  LDA.b #$00 : STA.l BossFx_TblA, X : STA.l BossFx_TblB, X
  STA.l BossFx_Amp : STA.l BossFx_Phase : STA.l BossFx_RampTick : STA.l BossFx_Buf
  STA.l BossFx_ShearPeak : STA.l BossFx_ShearTarget : STA.l BossFx_ShearPhase
  STA.l BossFx_DriftVel : STA.l BossFx_Drift : STA.l BossFx_Drift+1
  STA.l BossFx_WaveTick
  LDA.l BossFx_HostStage : STA.l BossFx_WaveLastStage
  SEP #$30
  JSR BossFx_BuildRows
  LDA.b #$02 : STA.l $004360             ; write twice, direct, A -> B
  LDA.b #$0D : STA.l $004361             ; BG1HOFS
  LDA.b #BossFx_TblA>>16 : STA.l $004364
  LDA.b #BossFx_TblA>>0  : STA.l $004362
  LDA.b #BossFx_TblA>>8  : STA.l $004363
  LDA.b #$01 : STA.l BossFx_WaveOn : STA.l BossFx_WaveDirty
  LDA.b $9B : ORA.b #$40 : STA.b $9B
  .ours
  PLX : PLY : PLA
}
BossFx_WaveSet:
{
  CMP.l BossFx_AmpTarget : BEQ +
    STA.l BossFx_AmpTarget
    JSR BossFx_MarkDirty
  +
  PHA
  TYA : CMP.l BossFx_Speed : BEQ +
    STA.l BossFx_Speed
    JSR BossFx_MarkDirty
  +
  PLA
  SEC
  RTL
}

BossFx_ShearSet:
{
  CMP.b #$11 : BCC + : LDA.b #$10 : +
  CMP.l BossFx_ShearTarget : BEQ +
    STA.l BossFx_ShearTarget
    JSR BossFx_MarkDirty
  +
  PHA
  TYA : CMP.l BossFx_ShearSpeed : BEQ +
    STA.l BossFx_ShearSpeed
    JSR BossFx_MarkDirty
  +
  PLA
  RTL
}

BossFx_DriftSet:
{
  CMP.l BossFx_DriftVel : BEQ +
    STA.l BossFx_DriftVel
    JSR BossFx_MarkDirty
  +
  RTL
}

BossFx_MarkDirty:
{
  PHA : LDA.b #$01 : STA.l BossFx_WaveDirty : PLA
  RTS
}

; Marks BossFx as owner (cold WRAM is garbage: the marker gates every release).
BossFx_Claim:
{
  REP #$20
  LDA.l BossFx_Marker : CMP.w #!BossFx_MarkerVal : BEQ .have
    LDA.w #!BossFx_MarkerVal : STA.l BossFx_Marker
    SEP #$20
    LDA.b #$00
    STA.l BossFx_WaveOn : STA.l BossFx_MosLevel : STA.l BossFx_MosPeak
    STA.l BossFx_PalCount : STA.l BossFx_HostStage
    STA.l BossFx_AmpTarget : STA.l BossFx_Speed : STA.l BossFx_Amp
    STA.l BossFx_ShearPeak : STA.l BossFx_ShearTarget : STA.l BossFx_ShearSpeed
    STA.l BossFx_DriftVel : STA.l BossFx_Drift : STA.l BossFx_Drift+1
    STA.l BossFx_WaveTick : STA.l BossFx_WaveDirty : STA.l BossFx_WaveLastStage
    STA.l BossFx_ColOn
    RTS
  .have
  SEP #$20
  RTS
}

; ---------------------------------------------------------

BossFx_PalSeek:
{
  PHX : PHY : PHA
  JSR BossFx_Claim
  PLA : STA.l BossFx_PalIdx
  TYA : CMP.b #$09 : BCC + : LDA.b #$08 : +
  STA.l BossFx_PalCount
  LDA.b $03 : STA.l BossFx_PalStep : STA.l BossFx_PalTick
  LDA.l BossFx_PalCount : ASL A : TAY
  .copy
    DEY
    LDA.b [$00], Y : TYX : STA.l BossFx_PalTarget, X
    TYA : BNE .copy
  PLY : PLX
  RTL
}

BossFx_PalFlash:
{
  PHX : PHY
  STA.l BossFx_PalStep : STA.l BossFx_PalTick
  LDA.l BossFx_PalCount : BEQ .done
  REP #$30
  AND.w #$00FF : ASL A : STA.b $00         ; byte count = count * 2
  LDA.l BossFx_PalIdx : AND.w #$00FF : ASL A : TAX
  LDY.w #$0000
  .flash_loop
    ; 3-tier high-contrast electric lightning flash (sky/mid/rim) so clouds stay
    ; readable during Storm flashes without flat-white palette blowout.
    LDA.w #$7FFF
    CPY.w #$0006 : BCS +
      TYA : PHX : TAX : LDA.l BossFx_FlashPal, X : PLX
    +
    STA.l $7EC500, X : STA.l $7EC300, X
    INX #2 : INY #2
    CPY.b $00 : BCC .flash_loop
  SEP #$30
  INC.b $15
  .done
  PLY : PLX
  RTL
}
BossFx_FlashPal: dw $6E52, $7B7B, $7FFF

BossFx_MosaicPulse:
{
  PHA
  JSR BossFx_Claim
  PLA
  AND.b #$0F : STA.l BossFx_MosPeak
  RTL
}

; ---------------------------------------------------------

BossFx_Tick:
{
  PHX : PHY
  REP #$20
  LDA.l BossFx_Marker : CMP.w #!BossFx_MarkerVal
  SEP #$20
  BEQ + : BRL .out : +

  ; Mosaic: +1 every 2 frames up to the peak, then back to 0.
  LDA.b $1A : AND.b #$01 : BNE .mos_done
  LDA.l BossFx_MosPeak : BEQ .mos_fall
    LDA.l BossFx_MosLevel : INC A : STA.l BossFx_MosLevel
    CMP.l BossFx_MosPeak : BCC .mos_write
    LDA.b #$00 : STA.l BossFx_MosPeak
    BRA .mos_write
  .mos_fall
  LDA.l BossFx_MosLevel : BEQ .mos_done
    DEC A : STA.l BossFx_MosLevel
  .mos_write
  LDA.l BossFx_MosLevel : BEQ .mos_off
    ASL #4 : ORA.b #$03 : STA.b $95
    BRA .mos_done
  .mos_off
    STZ.b $95
  .mos_done

  LDA.l BossFx_PalCount : BEQ .pal_done
    LDA.l BossFx_PalTick : DEC A : STA.l BossFx_PalTick : BNE .pal_done
    LDA.l BossFx_PalStep : STA.l BossFx_PalTick
    JSR BossFx_PalStepAll
  .pal_done

  LDA.l BossFx_WaveOn : BEQ .out
    JSR BossFx_WaveFrame
  .out
  PLY : PLX
  RTL
}

; One seek step for every colour; stops the seek once nothing moved. M=8 X=8 in/out.
; Fast-exits when BossFx_PalCount == 0, skips already-converged colours, and only
; triggers $15 CGRAM refresh when at least one RGB channel actually moved.
BossFx_PalStepAll:
{
  LDA.l BossFx_PalCount : BNE + : RTS : +
  REP #$30
  AND.w #$00FF : STA.b $08
  LDA.l BossFx_PalIdx : AND.w #$00FF : ASL A : STA.b $0A   ; CGRAM byte offset
  STZ.b $06                                                ; components moved
  STZ.b $0C                                                ; target byte offset
  .colour
    LDX.b $0A
    LDA.l $7EC500, X : STA.b $00
    LDX.b $0C
    LDA.l BossFx_PalTarget, X
    CMP.b $00 : BEQ .col_next                              ; colour already converged
    STA.b $02
    LDX.w #$0000
    .comp
      LDA.b $00 : AND.l BossFx_CompMask, X : STA.b $04
      LDA.b $02 : AND.l BossFx_CompMask, X
      CMP.b $04 : BEQ .comp_next
      BCC .down
        LDA.b $00 : CLC : ADC.l BossFx_CompStep, X
        BRA .moved
      .down
        LDA.b $00 : SEC : SBC.l BossFx_CompStep, X
      .moved
      STA.b $00
      INC.b $06
    .comp_next
      INX #2 : CPX.w #$0006 : BCC .comp
    LDX.b $0A
    LDA.b $00 : STA.l $7EC500, X : STA.l $7EC300, X
    .col_next
    INC.b $0A : INC.b $0A
    INC.b $0C : INC.b $0C
    DEC.b $08 : BNE .colour
  SEP #$30
  LDA.b $06 : BEQ .stop
    INC.b $15
    RTS
  .stop
  STA.l BossFx_PalCount
  RTS
}

BossFx_CompMask: dw $001F, $03E0, $7C00
BossFx_CompStep: dw $0001, $0020, $0400

; Amplitude ramp, row rebuild on change, 30 Hz alternate-frame HDMA table build + flip.
; Rebuilds immediately on start, amplitude/twist ramp, target/speed change, stage change,
; or ch6 re-enable; skips odd-parity live rebuilds while keeping active HDMA table intact.
; M=8 X=8 in/out.
BossFx_WaveFrame:
{
  LDA.l BossFx_HostStage : CMP.l BossFx_WaveLastStage : BEQ +
    STA.l BossFx_WaveLastStage
    LDA.b #$01 : STA.l BossFx_WaveDirty
  +
  LDA.l BossFx_RampTick : INC A : AND.b #$03 : STA.l BossFx_RampTick : BNE .ramped
  LDA.l BossFx_Amp : CMP.l BossFx_AmpTarget : BEQ .ramped
    BCC .up
      DEC A : BRA .set
    .up
      INC A
    .set
    STA.l BossFx_Amp
    JSR BossFx_BuildRows
    LDA.b #$01 : STA.l BossFx_WaveDirty
  .ramped
  LDA.l BossFx_RampTick : BNE .twist_ramped
  LDA.l BossFx_ShearPeak : CMP.l BossFx_ShearTarget : BEQ .twist_ramped
    BCC +
      DEC A : BRA ++
    +
      INC A
    ++
    STA.l BossFx_ShearPeak
    LDA.b #$01 : STA.l BossFx_WaveDirty
  .twist_ramped

  ; Drift: slide, or settle 1 px/frame to the nearest multiple of 32.
  REP #$20
  LDA.l BossFx_DriftVel : AND.w #$00FF : BEQ .settle
    EOR.w #$0080 : SEC : SBC.w #$0080
    CLC : ADC.l BossFx_Drift : STA.l BossFx_Drift
    BRA .drift_done
  .settle
  LDA.l BossFx_Drift : AND.w #$001F : BEQ .drift_done
    CMP.w #$0010
    LDA.l BossFx_Drift
    BCC +
      INC A : BRA ++
    +
      DEC A
    ++
    STA.l BossFx_Drift
  .drift_done
  SEP #$20

  ; Flat, still and settling at 0: hand the scroll back to NMI (no CPU cost).
  LDA.l BossFx_Amp : ORA.l BossFx_AmpTarget
  ORA.l BossFx_ShearPeak : ORA.l BossFx_ShearTarget : ORA.l BossFx_DriftVel : BNE .live
  LDA.l BossFx_Drift : AND.b #$1F : BNE .live
    STA.l BossFx_Drift : STA.l BossFx_Drift+1
    LDA.b $9B : AND.b #$BF : STA.b $9B
    RTS
  .live

  ; 30 Hz frame-split: rebuild on odd WaveTick or whenever dirty / ch6 waking up;
  ; on skipped frames the active double-buffered HDMA table stays live and intact.
  LDA.l BossFx_WaveTick : INC A : STA.l BossFx_WaveTick
  LDA.l BossFx_WaveDirty : BNE .do_build
  LDA.b $9B : AND.b #$40 : BEQ .do_build
  LDA.l BossFx_WaveTick : AND.b #$01 : BNE .do_build
    RTS
  .do_build
  LDA.b #$00 : STA.l BossFx_WaveDirty

  LDA.l BossFx_Phase : CLC : ADC.l BossFx_Speed : AND.b #$1F : STA.l BossFx_Phase
  LDA.l BossFx_ShearPhase : CLC : ADC.l BossFx_ShearSpeed : STA.l BossFx_ShearPhase
  JSR BossFx_TwistSetup                  ; $0A/$0C/$0E, $08 = 0 when there is no twist
  PHB
  REP #$30
  LDA.l $7E0120 : CLC : ADC.l BossFx_Drift : STA.b $00
  LDA.l BossFx_Phase : AND.w #$001F : STA.b $06
  ASL A : CLC : ADC.b $06 : TAX           ; X = phase * 3 (row cache index)
  LDY.w #BossFx_TblB-BossFx_TblA         ; Y = the back buffer
  LDA.l BossFx_Buf : AND.w #$0001 : BEQ +
    LDY.w #$0000                          ; B was built last: build A
  +
  STY.b $04
  PEA.w $7F7F : PLB : PLB
  LDA.b $08 : BEQ + : BRL .twist : +
  ; Plain wave, unrolled 8x14 = 112 entries (saves 126 B in Bank $75 for ~0.07 scanlines at 30 Hz).
  LDA.w #$0008 : STA.b $02
  .w14
  !BossFx_k = 0
  while !BossFx_k < 14
    LDA.w (BossFx_Row3+(!BossFx_k*3))&$FFFF, X : CLC : ADC.b $00
    STA.w (BossFx_TblA+1+(!BossFx_k*3))&$FFFF, Y
    !BossFx_k #= !BossFx_k+1
  endwhile
  DEC.b $02 : BEQ .built
    TXA : CLC : ADC.w #(14*3) : TAX
    TYA : CLC : ADC.w #(14*3) : TAY
    BRL .w14
  .twist
  ; Top entry starts E px against the twist; each carry out of the 16-bit
  ; error steps the base 1 px with it ($0E = 0 adds 1, $FFFE takes 1).
  LDA.w #!BossFx_Entries : STA.b $02
  LDA.b $00 : SEC : SBC.b $08 : STA.b $00
  .tentry
    LDA.w BossFx_Row3&$FFFF, X : CLC : ADC.b $00 : STA.w (BossFx_TblA+1)&$FFFF, Y
    LDA.b $0A : CLC : ADC.b $0C : STA.b $0A : BCC +
      LDA.b $00 : ADC.b $0E : STA.b $00
    +
    INX #3
    INY #3
    DEC.b $02 : BNE .tentry
  .built
  SEP #$20
  LDA.l BossFx_Buf : EOR.b #$01 : STA.l BossFx_Buf
  REP #$20
  ; Point ch6 at the table just built; the next frame shows it.
  LDA.b $04 : CLC : ADC.w #BossFx_TblA : STA.l $004362
  PLB
  SEP #$30
  LDA.b $9B : ORA.b #$40 : STA.b $9B
  RTS
}

; Twist for this frame. M=8 X=8 in/out. Out (16-bit words): $08 = signed start
; offset E (0 = no twist), $0A = error ($8000), $0C = slope per entry (1/65536 px),
; $0E = 0 (twist steps +1) or $FFFE (steps -1). Keeps X/Y.
BossFx_TwistSetup:
{
  STZ.b $08 : STZ.b $09
  LDA.l BossFx_ShearPeak : BNE + : RTS : +
  PHX
  ASL A : STA.b $07                       ; 2 * peak
  LDA.l BossFx_ShearPhase : LSR #3 : TAX
  LDA.l BossFx_Sine, X : STA.b $06
  BPL + : EOR.b #$FF : INC A : +
  STA.l $004202
  LDA.b $07 : STA.l $004203
  NOP #4
  REP #$20
  LDA.l $004216 : ASL #3 : STA.b $0C      ; |sin| * 2 * peak * 8: 1/2 px per entry at 16
  SEP #$20
  XBA : STA.l $004202                     ; slope / 256
  LDA.b #56 : STA.l $004203               ; 56 entries from the middle row
  STZ.b $0A : LDA.b #$80 : STA.b $0B      ; error $8000 (round to nearest)
  STZ.b $0E : STZ.b $0F
  NOP #2
  LDA.l $004217 : STA.b $08               ; E px = slope * 56 / 65536
  BIT.b $06 : BPL .pos
    ; Twist the other way: start +E, step -1.
    REP #$20
    LDA.b $08 : EOR.w #$FFFF : INC A : STA.b $08
    LDA.w #$FFFE : STA.b $0E
    SEP #$20
  .pos
  PLX
  RTS
}

; Row[k] = Amp * sin(2 pi k / 32), k = 0..143 (repeats every 32). M=8 X=8 in/out.
BossFx_BuildRows:
{
  LDA.l BossFx_Amp : ASL A : STA.b $07   ; |sine| * 2*amp / 256 = amp * sin
  LDX.b #$00
  .k
    PHX
    TXA : AND.b #$1F : TAX
    LDA.l BossFx_Sine, X : STA.b $06
    BPL + : EOR.b #$FF : INC A : +
    STA.l $004202
    LDA.b $07 : STA.l $004203
    NOP #4                                ; product after 8 cycles
    LDA.l $004217
    BIT.b $06 : BPL + : EOR.b #$FF : INC A : +
    STA.b $05
    PLX
    REP #$30
    LDA.b $05 : AND.w #$00FF : CMP.w #$0080 : BCC + : ORA.w #$FF00 : +
    STA.b $04
    STX.b $0C
    TXA : ASL A : CLC : ADC.b $0C : TAX   ; 3-byte stride
    LDA.b $04 : STA.l BossFx_Row3, X
    LDX.b $0C
    SEP #$30
    INX : CPX.b #32 : BCC .k
  ; One sine period is computed; the rest repeats it (phase + 112 never wraps).
  REP #$30
  LDX.w #$0000
  .rep
    LDA.l BossFx_Row3, X : STA.l BossFx_Row3+(32*3), X
    INX #3
    CPX.w #(!BossFx_RowWords-32)*3 : BCC .rep
  SEP #$30
  RTS
}

; sin(2 pi k / 32) * 127
BossFx_Sine:
  db 0, 25, 49, 71, 90, 106, 117, 125
  db 127, 125, 117, 106, 90, 71, 49, 25
  db 0, -25, -49, -71, -90, -106, -117, -125
  db -127, -125, -117, -106, -90, -71, -49, -25

; ---------------------------------------------------------
; Light column (window 2 cut-out over the fixed colour)

BossFx_ColumnStart:
{
  PHX : PHY : PHA
  JSR BossFx_Claim
  LDA.l BossFx_ColOn : BEQ + : BRL .ours : +
  LDA.b $9B : AND.b #$20 : BEQ + : BRL .busy : + ; ch5: Lens of Truth or DreamFX
  LDA.b $97 : BEQ + : BRL .busy : +    ; another window user
  LDA.b $96 : AND.b #$CC : BEQ + : BRL .busy : + ; window 2 already on BG1/BG2
  LDA $01, S : AND.b #$03 : STA.l BossFx_ColMain
  TYA : AND.b #$03 : STA.l BossFx_ColSub
  LDA.b #$00 : STA.l BossFx_ColTop : STA.l BossFx_ColR : STA.l BossFx_ColBuf
  STA.l BossFx_ColMode : STA.l BossFx_ColPulse
  LDA.b #224 : STA.l BossFx_ColBot
  LDA.b #$FF : STA.l BossFx_ColL
  LDA.b $9C : STA.l BossFx_ColFix
  LDA.b $9D : STA.l BossFx_ColFix+1
  LDA.b $9E : STA.l BossFx_ColFix+2
  LDA.b #$01 : STA.l $004350           ; two registers, direct, A -> B
  LDA.b #$28 : STA.l $004351           ; WH2/WH3
  LDA.b #BossFx_ColTblA>>16 : STA.l $004354
  JSR BossFx_ColBuild                  ; hidden until the first ColumnSet
  LDA.l BossFx_ColMain : ORA.l BossFx_ColSub : TAX
  LDA.b $96 : ORA.l BossFx_ColWinBits, X : STA.b $96
  LDA.b $1E : ORA.l BossFx_ColMain : STA.b $1E
  LDA.b $1F : ORA.l BossFx_ColSub : STA.b $1F
  LDA.b $9B : ORA.b #$20 : STA.b $9B
  LDA.b #$01 : STA.l BossFx_ColOn
  .ours
  PLA : PLY : PLX
  SEC
  RTL
  .busy
  PLA : PLY : PLX
  CLC
  RTL
}

BossFx_ColumnSet:
{
  PHX : PHY
  STA.b $00
  TYA : BEQ .hide
  STA.b $01
  LDA.b $00 : SEC : SBC.b $01 : BCS + : LDA.b #$00 : +
  STA.b $02                            ; left
  LDA.b $00 : CLC : ADC.b $01 : BCC + : LDA.b #$00 : + ; right edge + 1
  DEC A : STA.b $03                    ; right ($FF when clamped)
  BRA .write
  .hide
  LDA.b #$FF : STA.b $02 : STZ.b $03
  .write
  LDA.b $02 : STA.l BossFx_ColL
  LDA.b $03 : STA.l BossFx_ColR
  JSR BossFx_ColBuild
  PLY : PLX
  RTL
}

BossFx_ColumnSpan:
{
  STA.l BossFx_ColTop
  PHA
  TYA : STA.l BossFx_ColBot
  PLA
  RTL
}

BossFx_ColumnLR:
{
  PHX : PHY
  STA.l BossFx_ColL
  TYA : STA.l BossFx_ColR
  JSR BossFx_ColBuild
  PLY : PLX
  RTL
}

; Sets column mode (A: 0=solid, 1=vertical translucent beam, 2=horizontal translucent band)
; and descending pulse scanline Y before BossFx_ColumnSet / BossFx_ColumnLR. M=8 X=8.
BossFx_ColumnMode_Long:
  STA.l BossFx_ColMode
  TYA : STA.l BossFx_ColPulse
  RTL

; Window table from ColTop/ColBot/ColL/ColR into ColRepA/B (Modes 0/1/2, Bank $FE). M=8 X=8.
BossFx_ColBuild:
  JSL BossFx_ColBuild_BankFE_Long
  RTS

; A = region-B slots left after the carrier. Flushes queued puffs over Link
; directly into Region B without re-running Manta_DrawPuffsPass. M=8 X=8.
Manta_DrawPuffsBehindLink_Long:
{
  BEQ .out
  STA.b $0A
  LDA.l D8Fx_RegBPuffCnt : BEQ .out
  CMP.b $0A : BCC + : LDA.b $0A : +
  STA.b $0A                            ; $0A = min(queue_cnt, avail)
  ASL #2
  JSL $0DBA84|$800000                  ; SpriteDraw_AllocateOAMFromRegionB
  LDX.b $0A : DEX
  .ext
    TXA : TAY : LDA.l D8Fx_RegBPuffE, X : STA.b ($92), Y
    DEX : BPL .ext
  PHB
  REP #$30
  LDA.b $0A : AND.w #$00FF : ASL #2 : DEC A
  LDX.w #D8Fx_RegBPuffX&$FFFF
  LDY.b $90
  MVN $7E, $7F
  SEP #$30
  PLB
  .out
  RTL
}

BossFx_ColumnColor:
{
  LDA.b $00 : AND.b #$1F : ORA.b #$20 : STA.b $9C
  LDA.b $01 : AND.b #$1F : ORA.b #$40 : STA.b $9D
  LDA.b $02 : AND.b #$1F : ORA.b #$80 : STA.b $9E
  RTL
}

BossFx_ColumnStop:
{
  PHX
  JSR BossFx_ColumnOff
  PLX
  RTL
}

; M=8 X=8; uses X. Needs the marker checked by the caller (Claim/Release do).
BossFx_ColumnOff:
{
  LDA.l BossFx_ColOn : BEQ .done
  LDA.l $004351 : CMP.b #$28 : BNE .no_ch5
  LDA.l $004354 : CMP.b #BossFx_ColTblA>>16 : BNE .no_ch5
    LDA.b $9B : AND.b #$DF : STA.b $9B
  .no_ch5
  LDA.l BossFx_ColMain : ORA.l BossFx_ColSub : TAX
  LDA.l BossFx_ColWinBits, X : EOR.b #$FF : AND.b $96 : STA.b $96
  LDA.l BossFx_ColMain : EOR.b #$FF : AND.b $1E : STA.b $1E
  LDA.l BossFx_ColSub  : EOR.b #$FF : AND.b $1F : STA.b $1F
  LDA.l BossFx_ColFix   : STA.b $9C
  LDA.l BossFx_ColFix+1 : STA.b $9D
  LDA.l BossFx_ColFix+2 : STA.b $9E
  LDA.b #$00 : STA.l BossFx_ColOn : STA.l BossFx_ColMode : STA.l BossFx_ColPulse
  .done
  RTS
}

BossFx_ColWinBits: db $00, $08, $80, $88 ; W12SEL window-2 enable: BG1 $08, BG2 $80

; ---------------------------------------------------------

; Part00_RoomSprites (room load): the host stage byte starts at 0 in every
; room, even when the marker is cold, then the same release runs.
BossFx_RoomLoaded:
  PHA
  LDA.b #$00 : STA.l BossFx_HostStage
  JSR D8Fx_ClearWram
  PLA
BossFx_Release:
{
  PHX
  JSR D8Fx_ClearWram
  REP #$20
  LDA.l BossFx_Marker : CMP.w #!BossFx_MarkerVal
  SEP #$20
  BNE .done
    LDA.l BossFx_WaveOn : BEQ .no_wave
      ; Only drop ch6 if it still points at our tables.
      LDA.l $004361 : CMP.b #$0D : BNE .no_wave
      LDA.l $004364 : CMP.b #BossFx_TblA>>16 : BNE .no_wave
        LDA.b $9B : AND.b #$BF : STA.b $9B
    .no_wave
    JSR BossFx_ColumnOff
    LDA.l BossFx_MosLevel : ORA.l BossFx_MosPeak : BEQ .no_mos
      STZ.b $95
    .no_mos
    LDA.b #$00
    STA.l BossFx_WaveOn : STA.l BossFx_MosLevel : STA.l BossFx_MosPeak
    STA.l BossFx_PalCount : STA.l BossFx_HostStage
    STA.l BossFx_Marker : STA.l BossFx_Marker+1
  .done
  PLX
  RTL
}

; =========================================================
; D8 Twin Cloud Mantas Visual Telegraphing, Hit-Flash & Death FX (Bank $75 tail)
; All routines use .l for WRAM/$7E/$7F and Bank $75 tables (DBR-independent).
; Every emitted OAM piece stays inside Region A with OBJ priority 2 (never < 2);
; SP-4 ($7EC480/$7EC680, Link shadow + Gust Jar) is never written.
; =========================================================

; Shared Round-5 WRAM contract (read-only for this lane; defined in Core/symbols.asm by sibling lane).
if not(defined("D8R5_BankSlide"))
  !D8R5_BankSlide = $7ED4FD ; bits 0..5 countdown, bit 6: 0=Gale bank / 1=Mother HIGH surge, bit 7: 0=+X / 1=-X to Pad
endif
if not(defined("D8R5_BankThrow"))
  !D8R5_BankThrow = $7ED4FE ; throw-off grace active when nonzero
endif

; Spare BossFx WRAM slice ($7FA1B0..$7FA1BF; BossFx_WaveLastStage begins at $7FA2AF).
D8Fx_GalePalState  = $7FA1B0 ; 1B: cached Gale SP-3 state (0 = normal D8Boss_GalePal, 1 = white-gold hit-flash)
D8Fx_GaleDeathTmr  = $7FA1B1 ; 1B: 48 -> 0 multi-beat Gale defeat strobe + radial bursts
D8Fx_GaleDeathX    = $7FA1B2 ; 2B: Gale world X at defeat
D8Fx_GaleDeathY    = $7FA1B4 ; 2B: Gale world Y at defeat
D8Fx_PopSparkTmr   = $7FA1B6 ; 1B: 12 -> 0 puff-strip radial spark timer
D8Fx_PopSparkX     = $7FA1B7 ; 2B: popped puff world X
D8Fx_PopSparkY     = $7FA1B9 ; 2B: popped puff world Y
D8Fx_HitSparkTmr   = $7FA1BB ; 1B: 12 -> 0 sword/orb impact starburst timer
D8Fx_HitSparkX     = $7FA1BC ; 2B: impact world X
D8Fx_HitSparkY     = $7FA1BE ; 2B: impact world Y
D8Fx_TinkKind      = $7FA1C0 ; 1B: 0=metal/ward clink, 1=armored cloud bounce
D8Fx_BreakTmr      = $7FA1C1 ; 1B: 16 -> 0 radial shield-break shatter timer
D8Fx_BreakX        = $7FA1C2 ; 2B: shield-break world X
D8Fx_BreakY        = $7FA1C4 ; 2B: shield-break world Y
D8Fx_BehindCache   = $7FA1C6 ; 1B: cached per-frame Manta_BehindId result (shared with Bank $2E)
D8Fx_RegBPuffCnt   = $7FA1C7 ; 1B: 0..10 queued Region-B puffs overlapping Link this frame
D8Fx_RegBPuffX     = $7FA1C8 ; 10B: queued OAM X low bytes
D8Fx_RegBPuffY     = $7FA1D2 ; 10B: queued OAM Y bytes
D8Fx_RegBPuffT     = $7FA1DC ; 10B: queued OAM tile bytes
D8Fx_RegBPuffP     = $7FA1E6 ; 10B: queued OAM props bytes
D8Fx_RegBPuffE     = $7FA1F0 ; 10B: queued OAM size/high-X ext bytes ($02/$03)
D8Fx_WramEnd       = $7FA1FA
assert D8Fx_WramEnd <= BossFx_WaveLastStage, "D8Fx WRAM overlapped BossFx wave/twist state"
assert (D8Fx_WramEnd-D8Fx_GalePalState) <= $80, "D8Fx_ClearWram DEX:BPL range exceeded 128 B"

; Clears D8Fx runtime WRAM ($7FA1B0..$7FA1F9). M=8 X=8 in/out; preserves A/X/Y.
D8Fx_ClearWram:
{
  PHA : PHX
  LDX.b #(D8Fx_WramEnd-D8Fx_GalePalState)-1
  LDA.b #$00
  .clr
    STA.l D8Fx_GalePalState, X
    DEX : BPL .clr
  PLX : PLA
  RTS
}

D8Fx_Reset_Long:
{
  JSR D8Fx_ClearWram
  RTL
}

; Syncs BG2 scroll shadows immediately before Sprite_D8Boss_Draw runs so lag frames
; after $02:87FC cannot flash Solar Mother's top-left horn in the bottom-right corner.
; Any M/X; P preserved.
D8Fx_SetArenaCamAndBg2_Long:
{
  PHP
  REP #$20
  LDA.l Manta_OriginX : STA.b $E2
  LDA.l Manta_OriginY : STA.b $E8
  LDA.l Manta_Bg2ScrollActive : AND.w #$00FF : BEQ .done
  LDA.b $10 : CMP.w #$0207 : BEQ .done     ; never hijack Module07_02 door fade
    LDA.l Manta_Bg2Hofs : CLC : ADC.l $7E011A : STA.l $7E011E
    LDA.l Manta_Bg2Vofs : CLC : ADC.l $7E011C : STA.l $7E0122
  .done
  PLP
  RTL
}

; Gale SP-3 hit-flash & restore ($7EC464..$7EC477 / $7EC664..$7EC677, indices 2..11 ONLY).
; Strictly gated on armor stripped (Manta_PuffMask+1 == 0) OR Gale defeat burst (D8Fx_GaleDeathTmr >= 24).
; CGRAM dirty-flag cached in D8Fx_GalePalState: skips CGRAM writes & $15 when desired == cached.
; Keeps index 0-1, indices 12..15 (Green Mini Gyorgs), and SP-4 ($7EC480/$7EC680) 100% untouched!
; Entry/exit: M=8 X=8, X = boss sprite slot (preserved); Y preserved.
D8Fx_SyncGalePal_Long:
{
  ; Fast exit (98%+ of frames): already normal, not flashing, not in death strobe.
  LDA.l D8Fx_GalePalState : ORA.l Manta_Flash+1 : ORA.l D8Fx_GaleDeathTmr : BNE .eval
    RTL
  .eval
  PHX
  LDA.l $7E0000+SprAction, X : CMP.b #!MACT_Combat : BNE .want_norm
  LDA.l D8Fx_GaleDeathTmr : CMP.b #24 : BCS .chk_phase
  LDA.l Manta_State+1 : CMP.b #!MState_Dead : BEQ .want_norm
  LDA.l Manta_PuffMask+1 : BNE .want_norm ; armored (puffs > 0): never flash Gale SP-3
  LDA.l Manta_Flash+1 : BEQ .want_norm
  .chk_phase
  LDA.b $1A : AND.b #$02 : BEQ .want_norm
    LDA.b #$01 : BRA .apply
  .want_norm
  LDA.b #$00
  .apply
  CMP.l D8Fx_GalePalState : BEQ .done
  STA.l D8Fx_GalePalState
  TAX : BNE .load_flash
    REP #$20
    LDX.b #$12
    .norm_loop
      LDA.l D8Boss_GalePal+4, X
      STA.l $7EC464, X : STA.l $7EC664, X
      DEX #2 : BPL .norm_loop
    BRA .commit
  .load_flash
    REP #$20
    LDX.b #$12
    .flash_loop
      LDA.l D8Fx_GaleFlashPal, X
      STA.l $7EC464, X : STA.l $7EC664, X
      DEX #2 : BPL .flash_loop
  .commit
  SEP #$20
  INC.b $15
  .done
  PLX
  RTL
}

; SP-3 indices 2..11 white-gold hit-flash ramp (outline, 5 azure steps, 3 silver steps, eye).
D8Fx_GaleFlashPal:
  dw $3A5F, $7FFF, $7FFF, $67FF, $4BFF, $2F3F, $7FFF, $7BFF, $5F9F, $7FFF

; Arms 12f puff-strip pop burst from Manta_UpdatePuffs (M=16 X=8, X=puff*2 kept, M=16 out).
D8Fx_ArmPopSpark_Long:
{
  LDA.l Manta_PuffX, X : STA.l D8Fx_PopSparkX
  LDA.l Manta_PuffY, X : STA.l D8Fx_PopSparkY
  SEP #$20
  LDA.b #12 : STA.l D8Fx_PopSparkTmr
  REP #$20
  RTL
}

; Arms 10f impact starburst at Manta X (0/1) center (M=8 X=8 in/out, X/Y kept).
D8Fx_ArmHitSpark_Long:
{
  PHX
  TXA : ASL A : TAX
  REP #$20
  LDA.l Manta_X, X : STA.l D8Fx_HitSparkX
  LDA.l Manta_Y, X : STA.l D8Fx_HitSparkY
  SEP #$20
  LDA.b #10 : STA.l D8Fx_HitSparkTmr
  PLX
  RTL
}

; Arms 48f multi-beat Gale defeat strobe & radial explosion FX when X == 1 (M=8 X=8, X/Y kept).
; Leaves Manta_Flash+1 (>0 from killing blow) intact so Manta_OpenSky_Long rescues Link onto Pad!
D8Fx_ArmGaleDeath_Long:
{
  CPX.b #$01 : BNE .done
    LDA.b #48 : STA.l D8Fx_GaleDeathTmr
    REP #$20
    LDA.l Manta_X+2 : STA.l D8Fx_GaleDeathX
    LDA.l Manta_Y+2 : STA.l D8Fx_GaleDeathY
    SEP #$20
  .done
  RTL
}

; Per-frame combat FX tick (from Manta_RunCombat). M=8 X=8; preserves X/Y.
D8Fx_TickCombatFx_Long:
{
  LDA.l D8Fx_PopSparkTmr : BEQ + : DEC A : STA.l D8Fx_PopSparkTmr : +
  LDA.l D8Fx_HitSparkTmr : BEQ + : DEC A : STA.l D8Fx_HitSparkTmr : +
  LDA.l D8Fx_BreakTmr    : BEQ + : DEC A : STA.l D8Fx_BreakTmr    : +
  ; Decay dead Gale's killing-blow Manta_Flash+1 (22 -> 0) since Manta_TickOne skips !MState_Dead.
  LDA.l Manta_State+1 : CMP.b #!MState_Dead : BNE .chk_gd
    LDA.l Manta_Flash+1 : BEQ .chk_gd : DEC A : STA.l Manta_Flash+1
  .chk_gd
  LDA.l D8Fx_GaleDeathTmr : BEQ .done
    CMP.b #24 : BEQ .big_boom
    CMP.b #36 : BEQ .boom
    CMP.b #12 : BEQ .boom
    CMP.b #30 : BEQ .crackle
    CMP.b #18 : BNE .dec
    .crackle : LDA.b #$21 : BRA .sfx
    .big_boom : LDA.b #$1E : BRA .qb
    .boom : LDA.b #$12
    .qb : STA.l BossKit_Quake : LDA.b #$0C
    .sfx : STA.l $7E012E
    .dec : LDA.l D8Fx_GaleDeathTmr : DEC A : STA.l D8Fx_GaleDeathTmr
  .done
  RTL
}

; Shared world-space OAM emitters (M=8 X=8).
; In: $00/$02 = world center (16b), $0A/$0B = signed dx/dy (8b), $08 = tile, $0C = props.
; Preserves X, Y, $00-$03, $0A-$0B, $0E-$0F. Clobbers A, $04-$07, $09.
D8Fx_EmitWorld8:
  STZ.b $09
  LDA.b #$04 : BRA D8Fx_EmitWorldCommon
D8Fx_EmitWorld16:
  LDA.b #$02 : STA.b $09
  LDA.b #$08
D8Fx_EmitWorldCommon:
{
  PHY
  REP #$20
  AND.w #$00FF : STA.b $06
  LDA.b $0A : AND.w #$00FF : CMP.w #$0080 : BCC + : ORA.w #$FF00 : +
  CLC : ADC.b $00 : SEC : SBC.b $E2 : SEC : SBC.b $06 : STA.b $04
  LDA.b $0B : AND.w #$00FF : CMP.w #$0080 : BCC + : ORA.w #$FF00 : +
  CLC : ADC.b $02 : SEC : SBC.b $E8 : SEC : SBC.b $06 : STA.b $06
  SEP #$20
  JSL Manta_EmitOamSized_Long|$800000
  PLY
  RTS
}

; Emits symmetric pair (+$0A,+$0B) and (-$0A,-$0B) as 8x8 or 16x16.
D8Fx_EmitPair8:
  JSR D8Fx_EmitWorld8
  JSR D8Fx_NegAB
  JMP D8Fx_EmitWorld8
D8Fx_EmitPair16:
  JSR D8Fx_EmitWorld16
  JSR D8Fx_NegAB
  JMP D8Fx_EmitWorld16
D8Fx_NegAB:
  LDA.b $0A : EOR.b #$FF : INC A : STA.b $0A
  LDA.b $0B : EOR.b #$FF : INC A : STA.b $0B
  RTS

; Emits 4 diagonal 16x16 pieces at (±$0F, ±$0F/2) using $00/$02, $08, $0C.
D8Fx_EmitRadial4Diag:
  LDA.b $0F : STA.b $0A : LSR A : STA.b $0B
  JSR D8Fx_EmitPair16                      ; (+r,+ry), (-r,-ry)
  LDA.b $0A : EOR.b #$FF : INC A : STA.b $0A
  JMP D8Fx_EmitPair16                      ; (+r,-ry), (-r,+ry)

; Emits center 16x16 !MTile_StrikeFlash alternating gold/cyan every 2f.
D8Fx_EmitCenterFlash:
  STZ.b $0A : STZ.b $0B
  LDA.b #!MTile_StrikeFlash : STA.b $08
  LDA.b $1A : AND.b #$02 : BEQ + : LDA.b #!MProp_Strike : BRA ++ : + : LDA.b #!MProp_Solar : ++
  STA.b $0C
  JMP D8Fx_EmitWorld16

; Shared cascading explosion loop (DBR-independent). In: A=table base (0 Gale, 8 Mother),
; X=count (4 or 8), $0F=phase (0..7). Uses $0A-$0C, $0E, Y.
D8Fx_EmitCascade:
{
  STA.b $0E                                ; table base (0 or 8)
  PHX                                      ; $01,S = count (4 or 8)
  LDY.b #$00
  .loop
    TYA
    CPX.b #$04 : BNE + : ASL A : +         ; 4-pt strides by 2, 8-pt strides by 1
    CLC : ADC.b $0F : AND.b #$07 : ORA.b $0E : TAX
    LDA.l D8Fx_BurstDX, X : STA.b $0A
    LDA.l D8Fx_BurstDY, X : STA.b $0B
    TYA : AND.b #$03 : TAX
    LDA.l D8Fx_BurstTiles, X : STA.b $08
    TYA : EOR.b $1A : AND.b #$02 : ASL #5 : ORA.l D8Fx_BurstProps, X : STA.b $0C
    JSR D8Fx_EmitWorld16
    LDA $01, S : TAX
    INY : TYA : CMP $01, S : BCC .loop
  PLX
  RTS
}

; Emits one 8x8 reticle corner bracket X (0=TL, 1=TR, 2=BL, 3=BR) at radius $0E, props $0F.
D8Fx_EmitCorner:
{
  LDA.b $0E : STA.b $0A : STA.b $0B
  TXA : AND.b #$01 : BNE + : LDA.b $0E : EOR.b #$FF : INC A : STA.b $0A : +
  TXA : AND.b #$02 : BNE + : LDA.b $0E : EOR.b #$FF : INC A : STA.b $0B : +
  LDA.b #!MTile_StrikeCorner : STA.b $08
  LDA.l D8Fx_CornerFlip, X : ORA.b $0F : STA.b $0C
  JMP D8Fx_EmitWorld8
}

; Loads Manta_X[Y] and face-anchored Y (Manta_Y - 22 Mother, -10 Gale) into $00/$02
; under DBR=$7E. M=8 X=8 in/out; preserves Y.
D8Fx_LoadMantaXY:
{
  TYA : ASL A : TAX
  REP #$20
  LDA.w Manta_X&$FFFF, X : STA.b $00
  LDA.w Manta_Y&$FFFF, X : SEC : SBC.w #10
  CPX.b #$00 : BNE + : SEC : SBC.w #12 : +
  STA.b $02
  SEP #$20
  RTS
}

; Target Signifiers ("tell what I need to hit") in Region A (prio 2). M=8 X=8; keeps X/Y/DBR.
;   - Staggered Manta: 4-corner pulsing reticle (radius 12<->16 every 8f, gold/cyan swap).
;   - Mother HP-floor (Withdraw==1 -> Gale) / Caster / Shield-Charged target:
;     pulsing !MTile_StrikeRing + 2 spinning diagonal corner brackets!
; Optimized with zero-push idle fast-exit, DBR=$7E .w reads, deferred X/Y loads, and inlined caster check.
D8Fx_DrawTargetSignifiers_Long:
{
  LDA.l Manta_EclTmr : ORA.l Manta_ShieldChg : BNE .run
  LDA.l Manta_Withdraw : CMP.b #$01 : BEQ .run
  LDA.l Manta_State+0 : CMP.b #!MState_Staggered : BEQ .run
  LDA.l Manta_State+1 : CMP.b #!MState_Staggered : BEQ .run
  .chk_bare
  LDA.l Manta_PuffMask+0 : BEQ .bare_only
  LDA.l Manta_PuffMask+1 : BEQ .bare_only
    RTL
  .bare_only
  JML D8Fx_DrawBareSignifiers_Bank7A_Long|$800000
  .run
  PHB : PHX : PHY
  LDA.b #$7E : PHA : PLB
  LDY.b #$00
  .loop
    TYX
    LDA.w Manta_HP&$FFFF, X : BNE + : BRL .next : +
    LDA.w Manta_State&$FFFF, X : CMP.b #!MState_Dead : BNE + : BRL .next : +
    CMP.b #!MState_Staggered : BNE .chk_lock
      LDA.w Manta_Timer&$FFFF, X : CMP.b #40 : BCS +
        LDA.b $1A : AND.b #$04 : BNE + : BRL .next
      +
      JSR D8Fx_LoadMantaXY
      LDA.b $1A : LSR #3 : AND.b #$03 : TAX
      LDA.l D8Fx_ReticleR, X : STA.b $0E
      LDA.b $1A : AND.b #$08 : BEQ + : LDA.b #!MProp_Strike : BRA ++ : + : LDA.b #!MProp_Solar : ++
      STA.b $0F
      LDX.b #$03
      .c4 : JSR D8Fx_EmitCorner : DEX : BPL .c4
      BRA .next

    .chk_lock
    CPY.b #$01 : BNE .chk_cast
      LDA.w Manta_Withdraw&$FFFF : CMP.b #$01 : BEQ .do_lock
    .chk_cast
    TYA : STA.b $0F
    LDA.w Manta_EclTmr&$FFFF : BEQ .chk_sh
      LDA.w Manta_LightCaster&$FFFF : CMP.b $0F : BEQ .do_lock
    .chk_sh
    LDA.w Manta_ShieldChg&$FFFF : BEQ .next
    LDA.w Manta_ShieldTgt&$FFFF : CMP.b $0F : BNE .next
    .do_lock
    JSR D8Fx_LoadMantaXY
    LDX.b #!MProp_Solar
    CPY.b #$01 : BEQ .have_lp
      LDA.b $1A : AND.b #$04 : BEQ .have_lp
      LDX.b #!MProp_Strike
    .have_lp
    STX.b $0F
    LDA.w Manta_ShieldChg&$FFFF : BEQ .ring_pulse
    TYA : CMP.w Manta_ShieldTgt&$FFFF : BEQ .emit_ring
    .ring_pulse
    LDA.b $1A : AND.b #$08 : BEQ .spin_corners
    .emit_ring
      STZ.b $0A : STZ.b $0B
      LDA.b #!MTile_StrikeRing : STA.b $08
      LDA.b $0F : STA.b $0C
      JSR D8Fx_EmitWorld16
    .spin_corners
    LDA.b #13 : STA.b $0E
    LDA.b $1A : AND.b #$04 : BNE .diag_b
      LDX.b #$00 : JSR D8Fx_EmitCorner
      LDX.b #$03 : JSR D8Fx_EmitCorner
      BRA .next
    .diag_b
      LDX.b #$01 : JSR D8Fx_EmitCorner
      LDX.b #$02 : JSR D8Fx_EmitCorner
    .next
    INY : CPY.b #$02 : BCS .done
    BRL .loop
  .done
  PLY : PLX : PLB
  BRL .chk_bare
}

; Combat impact, Gale multi-beat death & banking-to-Pad warning OAM FX (Region A, prio 2).
; M=8 X=8; preserves X/Y/DBR. Delegates Tink / ShieldBreak / R6 cues to Bank $7A only when active.
D8Fx_DrawCombatFx_Long:
{
  LDA.l D8Fx_GaleDeathTmr : ORA.l D8Fx_PopSparkTmr : ORA.l D8Fx_HitSparkTmr
  ORA.l !D8R5_BankSlide : BNE .run
    BRL .chk_r6
  .run
  PHB : PHX : PHY
  LDA.b #$7E : PHA : PLB
  ; 1. Gale multi-beat death burst (48 -> 0)
  LDA.l D8Fx_GaleDeathTmr : BEQ .chk_pop
  STA.b $0E
  REP #$20
  LDA.l D8Fx_GaleDeathX : STA.b $00
  LDA.l D8Fx_GaleDeathY : STA.b $02
  SEP #$20
  LDA.b $0E : CMP.b #25 : BCC .gale_radial
    LSR #2 : AND.b #$07 : STA.b $0F
    LDA.b #$00 : LDX.b #$04 : JSR D8Fx_EmitCascade
    BRA .chk_pop
  .gale_radial
    CMP.b #$07 : BCS + : LDA.b $1A : AND.b #$01 : BEQ .chk_pop : +
    LDA.b #25 : SEC : SBC.b $0E : ASL A : STA.b $0F ; r = 2..48 px
    LDA.b $0E : CMP.b #13 : BCC .gale_dissip
      LDA.b #!MTile_Blast : STA.b $08 : LDA.b #!MProp_Solar : STA.b $0C
      JSR D8Fx_EmitRadial4Diag
      STZ.b $0A : LDA.b $0F : STA.b $0B
      LDA.b #!MTile_StrikeFlash : STA.b $08 : LDA.b #!MProp_Strike : STA.b $0C
      JSR D8Fx_EmitPair16
      BRA .chk_pop
    .gale_dissip
      LDA.b #!MTile_PuffB : STA.b $08 : LDA.b #!MProp_Gale : STA.b $0C
      JSR D8Fx_EmitRadial4Diag
      STZ.b $0A : LDA.b $0F : STA.b $0B
      LDA.b #!MTile_ShieldSpark : STA.b $08 : LDA.b #!MProp_Solar : STA.b $0C
      JSR D8Fx_EmitPair8

  .chk_pop
  ; 2. Puff-strip radial pop sparks (12 -> 0)
  LDA.l D8Fx_PopSparkTmr : BEQ .chk_hit
    STA.b $0E
    REP #$20
    LDA.l D8Fx_PopSparkX : STA.b $00 : LDA.l D8Fx_PopSparkY : STA.b $02
    SEP #$20
    LDA.b #13 : SEC : SBC.b $0E : ASL A : STA.b $0A : STA.b $0B
    LDA.b #!MTile_ShieldSpark : STA.b $08 : LDA.b #!MProp_Solar : STA.b $0C
    JSR D8Fx_EmitPair8

  .chk_hit
  ; 3. Sword / orb impact starburst (12 -> 0)
  LDA.l D8Fx_HitSparkTmr : BEQ .chk_bank
    STA.b $0E
    REP #$20
    LDA.l D8Fx_HitSparkX : STA.b $00 : LDA.l D8Fx_HitSparkY : STA.b $02
    SEP #$20
    LDA.b $0E : CMP.b #$07 : BCC + : JSR D8Fx_EmitCenterFlash : +
    LDA.b #13 : SEC : SBC.b $0E : ASL A : STA.b $0A
    EOR.b #$FF : INC A : STA.b $0B
    LDA.b #!MTile_ShieldSpark : STA.b $08 : LDA.b #!MProp_Solar : STA.b $0C
    JSR D8Fx_EmitPair8

  .chk_bank
  ; 5. Banking / HIGH-Surge Jump-to-Pad Warning Cue (!D8R5_BankSlide != 0):
  ;    Pulsing directional chevron ($8F) + trailing spark ($9F) beside Link toward bit-7 Pad side,
  ;    plus a flashing target ring ($8D) on the Cloud Pad (all Region A, prio 2).
  LDA.w !D8R5_BankSlide&$FFFF : BNE + : BRL .done : +
    STA.b $0E                              ; bit 7: 0 = slide Right/+X, 1 = slide Left/-X
    LDA.b $1A : AND.b #$02 : BEQ + : LDA.b #!MProp_Strike : BRA ++ : + : LDA.b #!MProp_Solar : ++
    STA.b $0F
    REP #$20
    LDA.b $22 : CLC : ADC.w #$0008 : STA.b $00
    LDA.b $20 : CLC : ADC.w #$0004 : STA.b $02
    SEP #$20
    ; Step 0, 3, 6, 9 px outward every 2f -> lead 12..21 px, trail 6..15 px
    LDA.b $1A : LSR A : AND.b #$03 : STA.b $0A
    ASL A : CLC : ADC.b $0A : CLC : ADC.b #12
    BIT.b $0E : BPL .bank_r
      EOR.b #$FF : INC A : STA.b $0A       ; Slide Left (-X): chevron ($00 flip) at -lead
      LDA.b $0F : STA.b $0C
      BRA .bank_chev
    .bank_r
      STA.b $0A                            ; Slide Right (+X): H-flip chevron ($40) at +lead
      LDA.b $0F : ORA.b #$40 : STA.b $0C
    .bank_chev
    LDA.b #-4 : STA.b $0B
    LDA.b #!MTile_StrikeCorner : STA.b $08
    JSR D8Fx_EmitWorld8
    LDA.b $0A : BIT.b $0E : BPL + : CLC : ADC.b #$06 : BRA ++ : + : SEC : SBC.b #$06 : ++
    STA.b $0A
    LDA.b #!MTile_ShieldSpark : STA.b $08
    LDA.b $0F : STA.b $0C
    JSR D8Fx_EmitWorld8
    ; Cloud Pad beacon ring ($8D) while pad is up/fading (Manta_PadState < 2)
    LDA.w Manta_PadState&$FFFF : CMP.b #$02 : BCS .done
    REP #$20
    LDA.w Manta_CloudPadX&$FFFF : BEQ .done16
    STA.b $00
    LDA.w Manta_CloudPadY&$FFFF : SEC : SBC.w #$0006 : STA.b $02
    SEP #$20
    STZ.b $0A : STZ.b $0B
    LDA.b #!MTile_StrikeRing : STA.b $08
    LDA.b $0F : STA.b $0C
    JSR D8Fx_EmitWorld16
    BRA .done
  .done16
  SEP #$20
  .done
  PLY : PLX : PLB
  .chk_r6
  LDA.l D8Fx_BreakTmr : BNE .go_r6
  LDA.l Manta_TinkTmr : CMP.b #11 : BCS .go_r6
  LDA.l Manta_MPat : CMP.b #$02 : BNE + ; !MPat_Tell (defined later in d8_boss_ground.asm:122)
    LDA.l Manta_RideState : CMP.b #$01 : BEQ .go_r6
    .ret_r6
    RTL
  +
  BCS .ret_r6
  LDA.l Manta_Stance : BNE +
    LDA.l Manta_PuffMask+0 : ORA.l Manta_HP+1 : BNE .ret_r6
    LDA.l Manta_Phase2 : BEQ .ret_r6
  +
  LDA.l Manta_RideState : CMP.b #$03 : BEQ .ret_r6
  .go_r6
  JML D8Fx_DrawR6CombatFx_Bank7A_Long|$800000
}

; Mother Finale multi-beat cascading explosions & dissipation (Region A, prio 2).
; Called in Sprite_D8Boss_Draw .draw_sanctuary BEFORE allocating Region B for Sanctuary Cloud.
; Entry: M=8 X=8, A = SprAction, X. Preserves X/Y.
D8Fx_DrawFinaleBursts_Long:
{
  PHX : PHY
  CMP.b #!MACT_Hold : BNE + : BRL .done : +
  STA.b $0F
  LDA.l Manta_BlowTimer : BNE + : BRL .done : +
  STA.b $0E
  REP #$20
  LDA.l Manta_X+0 : STA.b $00
  LDA.l Manta_Y+0 : SEC : SBC.l Manta_OriginY
  CMP.w #$0030 : BCS + : LDA.w #$0030 : +
  CMP.w #$00B8 : BCC + : LDA.w #$00B8 : +
  CLC : ADC.l Manta_OriginY : STA.b $02
  SEP #$20

  LDA.b $0F : CMP.b #!MACT_Sanctuary : BEQ .beat1
  LDA.b $0E : CMP.b #100 : BCS .beat1
  CMP.b #40 : BCS .beat2
    ; Beat 3 (39..1): expanding radiant golden-white nova -> cloud dissipation
    CMP.b #$09 : BCS + : LDA.b $1A : AND.b #$02 : BEQ .done : +
    LDA.b #40 : SEC : SBC.b $0E : ASL A
    CMP.b #64 : BCC + : LDA.b #64 : +
    STA.b $0F
    LDA.b $0E : CMP.b #20 : BCC .dissip
      JSR D8Fx_EmitCenterFlash
      LDA.b #!MTile_Blast : STA.b $08 : LDA.b #!MProp_Solar : STA.b $0C
      JSR D8Fx_EmitRadial4Diag
      LDA.b $0F : STA.b $0A : STZ.b $0B
      LDA.b #!MTile_PuffB : STA.b $08 : LDA.b #!MProp_Solar : STA.b $0C
      JSR D8Fx_EmitPair16
      BRA .done
    .dissip
      LDA.b #!MTile_PuffB : STA.b $08 : LDA.b #!MProp_Gale : STA.b $0C
      JSR D8Fx_EmitRadial4Diag
      LDA.b $0F : STA.b $0A : STZ.b $0B
      LDA.b #!MTile_ShieldSpark : STA.b $08 : LDA.b #!MProp_Solar : STA.b $0C
      JSR D8Fx_EmitPair8
      BRA .done
  .beat1
    LDA.b $0E : LSR #2 : AND.b #$07 : STA.b $0F
    LDA.b #$08 : LDX.b #$04 : JSR D8Fx_EmitCascade
    BRA .done
  .beat2
    LDA.b $0E : LSR A : AND.b #$07 : STA.b $0F
    LDA.b #$08 : LDX.b #$08 : JSR D8Fx_EmitCascade
  .done
  PLY : PLX
  RTL
}

D8Fx_CornerFlip: db $00, $40, $80, $C0
D8Fx_ReticleR:   db 12, 14, 16, 14
D8Fx_BurstTiles: db !MTile_Blast, !MTile_StrikeFlash, !MTile_PuffB, !MTile_Debris
D8Fx_BurstProps: db !MProp_Solar, !MProp_Strike, !MProp_Solar, !MProp_Solar
D8Fx_BurstDX:    db -20, 20, -12, 14,  0, -24, 24,  0 ; +0 Gale 64x48
                 db -52, 52, -28, 28,  0, -44, 44,  0 ; +8 Mother 160x96
D8Fx_BurstDY:    db -14,-12,  14, 12,-16,   4,  4, 16 ; +0 Gale
                 db  -8, -8, -22,-22,  0,  18, 18,-12 ; +8 Mother

print "Bank75 BossFx+D8Fx End:          ", pc, " (", dec($760000-pc()), " B free in Bank $75 tail)"
