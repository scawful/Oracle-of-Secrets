; =========================================================
; Overworld sprite proximity scan (FastROM, $669A00-$669BFF)
;
; Vanilla Sprite_ActivateWhenProximal_Horizontal/_Vertical ($09C5BB/$09C5FA)
; walk 22 cells along the newly exposed screen edge and call
; Overworld_ProximityMotivatedLoad ($09C6F5) for each one: two bounds checks,
; a long-pointer build and a $7FDF80 read, ~1.25k master clocks a cell in
; SlowROM. Sprite_Main runs one edge every scrolling frame (~31k mc), and
; nearly every cell is empty.
;
; This keeps the vanilla setup ($0C/$0E origin from $E2/$E8/$069E/$069F) and
; replaces only the 22-cell loop. It finds the run of in-area cells once and
; steps the $7FDF80 index directly. Same cells, same order, same test; a cell
; that holds a sprite still goes through vanilla
; Overworld_LoadProximaSpriteIfAlive ($09C739) with the same $00/$01.
;
; Cell index (vanilla $00/$01): hi = (dy >> 8) << 2 | (dx >> 8),
;   lo = (Y & $F0) | (X & $F0) >> 4, dx = X - $0FBC, dy = Y - $0FBE.
; Area origins $0FBC/$0FBE have zero low bytes ($09C4B2/$09C4C4 STZ, asserted
; below), so the X/Y low bytes equal the dx/dy low bytes.
;
; Entry: JML from the patched loop, M=8 X=8, DBR = $09 or $89 (WRAM mirror).
; Exit: JML to the vanilla loop's RTS, M=8 X=8; the varying coordinate ends
;   +$160 as in vanilla. A/X/Y/$00-$07 clobbered (vanilla clobbers them too).
; =========================================================

pushpc
org $669A00 ; @manifest-org-bank=$66
Overworld_ProximityScan_CodeStart:

; Horizontal scroll: fixed column X = $0E, rows from Y = $0C downward.
Overworld_ProximityScanH:
{
  REP #$30
  LDA.b $0E : SEC : SBC.w $0FBC : CMP.w $0FB8 : BCS .done
  TAX
  AND.w #$00F0 : LSR #4 : STA.b $00
  TXA : AND.w #$FF00 : TSB.b $00          ; $00 = column part of the index
  LDA.b $0C : SEC : SBC.w $0FBE           ; dy of the first cell
  LDX.w $0FBA
  JSR Overworld_ProximityScanRun : BCS .done
  PHA
  AND.w #$FF00 : ASL #2 : TSB.b $00
  PLA : AND.w #$00F0 : ORA.b $00 : TAX    ; X = first in-area cell
.cell
  LDA.l $7FDF80, X : AND.w #$00FF : BNE .load
.step
  TXA : CLC : ADC.w #$0010                ; next row
  BIT.w #$00F0 : BNE +
    ADC.w #$0300                          ; row nibble wrapped: next 256 px band
  +
  TAX
  DEY : BNE .cell
.done
  LDA.b $0C : CLC : ADC.w #$0160 : STA.b $0C
  SEP #$30
  JML $89C5F5                             ; vanilla Horizontal .exit RTS
.load
  JSR Overworld_ProximityScanLoad
  BRA .step
}

; Vertical scroll: fixed row Y = $0C, columns from X = $0E rightward.
Overworld_ProximityScanV:
{
  REP #$30
  LDA.b $0C : SEC : SBC.w $0FBE : CMP.w $0FBA : BCS .done
  TAX
  AND.w #$00F0 : STA.b $00
  TXA : AND.w #$FF00 : ASL #2 : TSB.b $00 ; $00 = row part of the index
  LDA.b $0E : SEC : SBC.w $0FBC           ; dx of the first cell
  LDX.w $0FB8
  JSR Overworld_ProximityScanRun : BCS .done
  PHA
  AND.w #$FF00 : TSB.b $00
  PLA : AND.w #$00F0 : LSR #4 : ORA.b $00 : TAX
.cell
  LDA.l $7FDF80, X : AND.w #$00FF : BNE .load
.step
  TXA : INC A                             ; next column
  BIT.w #$000F : BNE +
    CLC : ADC.w #$00F0                    ; column nibble wrapped: next 256 px band
  +
  TAX
  DEY : BNE .cell
.done
  LDA.b $0E : CLC : ADC.w #$0160 : STA.b $0E
  SEP #$30
  JML $89C5F5                             ; vanilla .exit RTS (same bank as $09C634)
.load
  JSR Overworld_ProximityScanLoad
  BRA .step
}

; In: A = delta of the first cell along the scan, X = area size on that axis
;   ($0FB8/$0FBA). Out: carry clear, A = delta of the first in-area cell,
;   Y = in-area cells left (1..22); carry set when none of the 22 is inside.
; Deltas rise by 16 per cell; a negative start wraps into the area. Once a
; cell is past the far edge every later one is (size <= $0400).
Overworld_ProximityScanRun:
{
  STX.b $02
  LDY.w #$0016
.skip
  CMP.b $02 : BCC .inside
  ADC.w #$000F                            ; carry set: +16
  DEY : BNE .skip
  SEC
  RTS
.inside
  PHA
  LDA.b $02 : SEC : SBC 1, S : CLC : ADC.w #$000F : LSR #4
  STA.b $02                               ; cells before the far edge
  CPY.b $02 : BCC +
    TAY
  +
  PLA
  CLC
  RTS
}

; A cell holds a sprite: run vanilla Overworld_LoadProximaSpriteIfAlive
; (bank $09 JSR/RTS, M=8 X=8) with $00/$01 = cell index, as vanilla does.
; RTL gadget: Sprite_ProximityActivation's final RTL at $09C5B6.
Overworld_ProximityScanLoad:
{
  STX.b $00
  PHX : PHY
  SEP #$30
  PHK : PEA.w .loaded-1
  PEA.w $C5B6-1
  JML $89C739
.loaded
  REP #$30
  PLY : PLX
  RTS
}

Overworld_ProximityScan_CodeEnd:
print "Bank66 ProximityScan End:          ", pc, " (", dec($669C00-pc()), " B free before $669C00)"
assert pc() <= $669C00, "Overworld_ProximityScan overran $669BFF (kit streams start at $669C00)"

; Vanilla contracts this relies on.
assert read3($09C4B2) == $0FBC9C && read3($09C4C4) == $0FBE9C, "Overworld area origins no longer STZ low bytes"
assert read1($09C5B6) == $6B, "Sprite_ProximityActivation RTL gadget moved"
assert read1($09C5F5) == $60, "Sprite_ActivateWhenProximal_Horizontal exit moved"
assert read4($09C739) == $00A520C2, "Overworld_LoadProximaSpriteIfAlive moved"

assert read4($09C5E1) == $F52015A2 && read2($09C5E5) == $C2C6, "Sprite_ActivateWhenProximal_Horizontal loop moved"
org $09C5E1 ; @hook module=Overworld name=ProximityScanH kind=jml target=Overworld_ProximityScanH expected_m=8 expected_x=8 protected_size=6
  JML Overworld_ProximityScanH|$800000
  NOP #2
assert pc() == $09C5E7

assert read4($09C620) == $F52015A2 && read2($09C624) == $C2C6, "Sprite_ActivateWhenProximal_Vertical loop moved"
org $09C620 ; @hook module=Overworld name=ProximityScanV kind=jml target=Overworld_ProximityScanV expected_m=8 expected_x=8 protected_size=6
  JML Overworld_ProximityScanV|$800000
  NOP #2
assert pc() == $09C626

; Sprite_Main: run Sprite_ProximityActivation (setup + exits) from the FastROM mirror.
assert read4($06833B) == $09C58F22, "Sprite_Main Sprite_ProximityActivation call moved"
org $06833B ; @hook module=Overworld name=SpriteMain_ProximityFastRom kind=jsl target=$89C58F expected_m=8 expected_x=8 protected_size=4
  JSL $89C58F
assert pc() == $06833F
pullpc
