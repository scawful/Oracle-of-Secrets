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
; $7FA1B0-$7FA2B1 spare.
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

; WRAM $7FA2C0-$7FA2DF: the column's two HDMA tables (16 B each).
BossFx_ColTblA   = $7FA2C0
BossFx_ColTblB   = $7FA2D0
; WRAM $7FA400-$7FA40F: the light column.
BossFx_ColTop    = $7FA400 ; first lit scanline
BossFx_ColL      = $7FA401 ; window 2 left
BossFx_ColR      = $7FA402 ; window 2 right
BossFx_ColBot    = $7FA403 ; last lit scanline + 1
BossFx_ColBuf    = $7FA404 ; 0 = table A was built last, 1 = B
BossFx_ColOn     = $7FA407 ; 1 = ch5 + window 2 are ours
BossFx_ColMain   = $7FA408 ; TMW bits we set
BossFx_ColSub    = $7FA409 ; TSW bits we set
BossFx_ColFix    = $7FA40A ; 3 B: saved $9C-$9E
assert BossFx_ColFix+3 <= $7FA410, "BossFx column state left $7FA400-$7FA40F"

; WRAM $7FA420-$7FA6DF: the wave tables (double buffered).
BossFx_TblA      = $7FA420 ; 337 B: 112 x (hdr $02, lo, hi) + $00
BossFx_TblB      = $7FA580 ; 337 B

!BossFx_MarkerVal = $4642 ; 'BF'
!BossFx_Entries   = 112
!BossFx_TblSize   = ((!BossFx_Entries*3)+1)
!BossFx_RowWords  = (!BossFx_Entries+32)
assert BossFx_Row3+(!BossFx_RowWords*3) <= BossFx_ShearTarget, "BossFx row cache overlaps the twist state"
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
  SEP #$30
  JSR BossFx_BuildRows
  LDA.b #$02 : STA.l $004360             ; write twice, direct, A -> B
  LDA.b #$0D : STA.l $004361             ; BG1HOFS
  LDA.b #BossFx_TblA>>16 : STA.l $004364
  LDA.b #BossFx_TblA>>0  : STA.l $004362
  LDA.b #BossFx_TblA>>8  : STA.l $004363
  LDA.b #$01 : STA.l BossFx_WaveOn
  LDA.b $9B : ORA.b #$40 : STA.b $9B
  .ours
  PLX : PLY : PLA
}
BossFx_WaveSet:
{
  STA.l BossFx_AmpTarget
  PHA
  TYA : STA.l BossFx_Speed
  PLA
  SEC
  RTL
}

BossFx_ShearSet:
{
  CMP.b #$11 : BCC + : LDA.b #$10 : +
  STA.l BossFx_ShearTarget
  PHA
  TYA : STA.l BossFx_ShearSpeed
  PLA
  RTL
}

BossFx_DriftSet:
{
  STA.l BossFx_DriftVel
  RTL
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
  AND.w #$00FF : TAY
  LDA.l BossFx_PalIdx : AND.w #$00FF : ASL A : TAX
  .white
    LDA.w #$7FFF : STA.l $7EC500, X : STA.l $7EC300, X
    INX #2
    DEY : BNE .white
  SEP #$30
  INC.b $15
  .done
  PLY : PLX
  RTL
}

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
BossFx_PalStepAll:
{
  REP #$30
  LDA.l BossFx_PalIdx : AND.w #$00FF : ASL A : STA.b $0A   ; CGRAM byte offset
  LDA.l BossFx_PalCount : AND.w #$00FF : STA.b $08
  STZ.b $06                                                ; components moved
  STZ.b $0C                                                ; target byte offset
  .colour
    LDX.b $0A
    LDA.l $7EC500, X : STA.b $00
    LDX.b $0C
    LDA.l BossFx_PalTarget, X : STA.b $02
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
    INX #2 : STX.b $0A
    INC.b $0C : INC.b $0C
    DEC.b $08 : BNE .colour
  SEP #$30
  INC.b $15
  LDA.b $06 : BNE .still
    STA.l BossFx_PalCount
  .still
  RTS
}

BossFx_CompMask: dw $001F, $03E0, $7C00
BossFx_CompStep: dw $0001, $0020, $0400

; Amplitude ramp, row rebuild on change, table into the back buffer, flip. M=8 X=8 in/out.
BossFx_WaveFrame:
{
  LDA.l BossFx_RampTick : INC A : AND.b #$03 : STA.l BossFx_RampTick : BNE .ramped
  LDA.l BossFx_Amp : CMP.l BossFx_AmpTarget : BEQ .ramped
    BCC .up
      DEC A : BRA .set
    .up
      INC A
    .set
    STA.l BossFx_Amp
    JSR BossFx_BuildRows
  .ramped
  LDA.l BossFx_RampTick : BNE .twist_ramped
  LDA.l BossFx_ShearPeak : CMP.l BossFx_ShearTarget : BEQ .twist_ramped
    BCC +
      DEC A : BRA ++
    +
      INC A
    ++
    STA.l BossFx_ShearPeak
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
  ; Plain wave, unrolled (about 18 cycles an entry; the sky scroll moves
  ; every frame in D8, so the table cannot be cached).
  !BossFx_k = 0
  while !BossFx_k < !BossFx_Entries
    LDA.w (BossFx_Row3+(!BossFx_k*3))&$FFFF, X : CLC : ADC.b $00
    STA.w (BossFx_TblA+1+(!BossFx_k*3))&$FFFF, Y
    !BossFx_k #= !BossFx_k+1
  endwhile
  BRA .built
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

; Window table from ColTop/ColBot/ColL/ColR into the back buffer; ch5 points
; at it from the next frame. M=8 X=8; uses X/Y, $00-$03.
BossFx_ColBuild:
{
  LDA.l BossFx_ColBuf : EOR.b #$01 : STA.l BossFx_ColBuf
  ASL #4 : TAX                         ; X = 0 (A) or 16 (B)
  TXY
  LDA.l BossFx_ColTop : STA.b $00
  LDA.b #$FF : STA.b $02 : STZ.b $03
  JSR .seg                             ; hidden rows above
  LDA.l BossFx_ColBot : CMP.b #225 : BCC + : LDA.b #224 : +
  SEC : SBC.l BossFx_ColTop : BCS + : LDA.b #$00 : +
  STA.b $00
  LDA.l BossFx_ColL : STA.b $02
  LDA.l BossFx_ColR : STA.b $03
  JSR .seg                             ; lit rows
  LDA.l BossFx_ColBot : CMP.b #225 : BCC + : LDA.b #224 : +
  EOR.b #$FF : SEC : ADC.b #224 : STA.b $00 ; 224 - bottom
  LDA.b #$FF : STA.b $02 : STZ.b $03
  JSR .seg                             ; hidden rows below
  LDA.b #$00 : STA.l BossFx_ColTblA, X ; end
  TYA : CLC : ADC.b #BossFx_ColTblA : STA.l $004352
  LDA.b #BossFx_ColTblA>>8 : STA.l $004353
  RTS

  ; $00 lines (split at 112) of L $02 / R $03.
  .seg
  LDA.b $00 : BEQ .sdone
  CMP.b #$71 : BCC + : LDA.b #$70 : +
  STA.l BossFx_ColTblA, X : STA.b $01
  LDA.b $02 : STA.l BossFx_ColTblA+1, X
  LDA.b $03 : STA.l BossFx_ColTblA+2, X
  INX #3
  LDA.b $00 : SEC : SBC.b $01 : STA.b $00
  BRA .seg
  .sdone
  RTS
}
assert (BossFx_ColTblA&$FF)+32 <= $100, "BossFx column tables cross a page"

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
  LDA.b #$00 : STA.l BossFx_ColOn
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
  PLA
BossFx_Release:
{
  PHX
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
