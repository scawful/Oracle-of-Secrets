; =========================================================
; Overworld pad gate (!ENABLE_LUPO_PAD_GATE; name kept for hooks/tests)
;
; History: 2026-10-12 this file gated the Hall of Secrets courtyard pad
; (LW $02 -> DW $42) on the D5 crystal. scawful 2026-11-22 removed that gate:
; "if the player can reach it they can go in". DW $42 is the pyramid area,
; not Lupo Mountain (Lupo is planned toward $5E in the east).
;
; Pads are tiles (tile type $4B), not a table; the destination is area ^ $40
; at the same X/Y (MirrorWarp_Initialize, $02B236).
;
; Hook: TileDetect_MainHandler outdoor warp attempt, $07D151, reached only
; after the vanilla position window and the $031F/$4D checks:
;   vanilla  LDA.w $02DB : BNE $07D159 : JSR Mirror_TryToWarp
;   patched  JSL LupoPadGate_Check : NOP : JSR Mirror_TryToWarp
; Latch: NOWARP ($7E02DB) is the vanilla warp-tile latch. The refusal sets
; it; the vanilla STZ.w $02DB at $07D15C clears it on the first frame Link is
; off the pad, so the beep plays once per step onto the pad.
;
; Included from Overworld/overworld.asm (bank $34 free space) only when the
; flag is on.
; =========================================================

; ---------------------------------------------------------
; RTL = vanilla warp attempt (falls into JSR Mirror_TryToWarp).
; Latched or refused: drops the JSL return and JMLs to $07D159, the old BNE
; target (BRL .clear_tall_grass_flag).
; Entry M=8, X=8, DB=$07. Clobbers A. Keeps X, Y and the M/X widths.
;
; Gates:
;   - LW $0B -> DW $4B (Kalyxo Castle -> Fortress of Secrets breach): requires
;     FinaleBreach_IsUnlocked (Maku Seed / Fortress opened / Fortress cleared).
;   - LW $03 -> DW $43 and LW $07 -> DW $47 (volcano mouths): refuse.
;     DW $43/$47 back to the Light World still warp (return-only).
;   - DW $4B -> LW $0B and all other pads (e.g. LW $02 -> DW $42,
;     LW $25 -> DW $65): always allowed.
; 2026-09-27 pad ruling: remove the volcano entries or make them return-only.
; The tiles stay until the map edit; this is the return-only code path.
LupoPadGate_Check:
{
  LDA.l NOWARP : BNE .no_warp                         ; vanilla: latched
  LDA.b $8A
  CMP.b #$0B : BEQ .check_breach                      ; LW $0B -> DW $4B
  CMP.b #$03 : BEQ .refuse                            ; LW $03 -> DW $43 volcano
  CMP.b #$07 : BEQ .refuse                            ; LW $07 -> DW $47 volcano
  BRA .warp                                           ; return pads and the kept shrines stay vanilla

  .check_breach
  JSL FinaleBreach_IsUnlocked : BCS .warp

  .refuse
    LDA.b #$01 : STA.l NOWARP                         ; hold until Link steps off
    LDA.b #$3C : STA.l SFX2                           ; SFX2.3C error beep
  .no_warp
  PLA : PLA : PLA                                     ; drop the JSL return
  JML $07D159
  .warp
  RTL
}

pushpc

; TileDetect_MainHandler: LDA.w $02DB : BNE $07D159 (5 bytes).
org $07D151 ; @hook module=Overworld name=LupoPadGate kind=jsl target=LupoPadGate_Check expected_m=8 expected_x=8
  JSL LupoPadGate_Check : NOP
assert pc() == $07D156

pullpc
