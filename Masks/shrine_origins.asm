; Moon Pearl ($1F) receipt handler in Girl Maku Dream-Root (OOSR $014C).
; Canon (decisions.org 2026-11-26 Option 1): Room $00F7 returned to Wind Tribe
; Temple; Room $0005 stays an optional Temporal Pyramid vault.
; Placed in Bank $62 low half ($628000..$62BFFF); entry points switch DBR=$00.

pushpc
; Native receipt $1F has written the Pearl before reaching this hook.
assert read4($098642) == $02D01FC0 && read2($098646) == $5664, "Pearl receipt hook moved"
org $098642 ; @hook module=Masks name=ShrinePearl_Receipt kind=jsl target=ShrinePearl_Receipt expected_m=8 expected_x=8
  JSL ShrinePearl_Receipt
  NOP #2
assert pc() == $098648
pullpc

ShrinePearl_Receipt:
{
  CPY.b #$1F : BNE .fast_done
  PHB : PEA.w $0000 : PLB : PLB
  PHP : SEP #$30
  STZ.b $56                          ; original Pearl receipt behavior
  LDA.b $1B : BEQ .done
  REP #$20
  LDA.b RoomIndex : CMP.w #$014C
  SEP #$20
  BNE .done
  LDA.w !CurrentMask : CMP.b #$05 : BEQ .mask_ok
  CMP.b #$06 : BNE .done
  .mask_ok
  LDA.l MoonPearl : BEQ .done
  LDA.l SavedWorld : BEQ .done
  STZ.w $02E0                        ; clear native bunny state, keep item pose
  PHX : PHY
  LDX.b #$0F
  .save
    LDA.b $00,X : PHA
  DEX : BPL .save
  JSL ResetToLinkGraphics
  JSL PlayerTransform
  SEP #$30
  LDX.b #$00
  .restore
    PLA : STA.b $00,X
  INX : CPX.b #$10 : BNE .restore
  PLY : PLX
  .done
  PLP : PLB
  .fast_done
  RTL
}

; Retired no-op: Masks/mask_routines.asm still JSLs this from LinkMain_FrameHook.
; The $00F7 $6C hop-gap frame is gone ($00F7 returned to Wind Tribe Temple).
Origins_PlatformFrame:
{
  RTL
}
