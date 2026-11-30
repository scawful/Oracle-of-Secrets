; =============================================================================
; Overworld/act1_redrock_gate.asm - temporary Act I beta gate to Red Rock Desert
; [ACT1_REDROCK_GATE_REMOVE]
;
; Red Rock Desert (LW $36/$37/$3E/$3F) is Act II content: it opens after D3
; Kalyxo Castle (decisions.org 2026-11-24 "Red Rock Desert & D6"). In Act I the
; only way in is the wooden bridge from Beach Path ($35, area tiles 29..31,
; rows 13..14) into $36. Until the D3 crystal is set, this seals the bridge's
; west mouth with a 2x2 boulder (Tile16 $36D/$36E/$374/$375 at 28..29,
; 13..14; tile type $55) in the $7E2000 Map16 buffer, the same runtime pattern as
; Overworld/courage_island_gate.asm. The map data in the ROM is not changed.
; Pegasus Boots arrive in Act I (between D2 and D3) and break $57 rock piles,
; so the gate uses the $55 boulder: dashing bonks off it and lifting it needs
; the Glove, which comes after D5.
;
; Removal: set !ENABLE_ACT1_REDROCK_GATE = 0 in Util/macros.asm (then
; `python3 Scripts/Build/set_feature_flags.py`), or delete this file and every
; line tagged [ACT1_REDROCK_GATE_REMOVE].
;
; Entry from LinkMain_FrameHook (M=8). Preserves A, X, Y, P, DBR and DP.
; =============================================================================

!RedRockGate_Area  = $35
; Map16 buffer offsets: (row*64 + column)*2, precomputed (asar math is left to right).
!RedRockGate_OffTL = $06B8 ; area tile (28,13)
!RedRockGate_OffTR = $06BA ; (29,13)
!RedRockGate_OffBL = $0738 ; (28,14)
!RedRockGate_OffBR = $073A ; (29,14)

RedRockGate_FrameTick:
{
  PHP
  REP #$20
  PHA
  SEP #$20
  LDA.b $10 : CMP.b #$09 : BNE .idle            ; overworld module only
  LDA.b $1B : ORA.b $11 : ORA.b $14 : BNE .idle  ; outdoors, idle, stripe queue free
  LDA.b $8A : CMP.b #!RedRockGate_Area : BNE .idle
  LDA.l Crystals : AND.b #!Crystal_D3_KalyxoCastle : BNE .idle

  REP #$20
  LDA.l $7E2000+!RedRockGate_OffTL : CMP.w #$036D : BNE .seal
  LDA.l $7E2000+!RedRockGate_OffBR : CMP.w #$0375 : BNE .seal

.idle
  REP #$20
  PLA
  PLP
  RTL

.seal
  REP #$30
  PHX : PHY : PHB : PHD
  PEA.w $0000 : PLB : PLB
  PEA.w $0000 : PLD
  LDX.b $00 : PHX : LDX.b $02 : PHX : LDX.b $0C : PHX
  LDA.w #$036D : LDX.w #!RedRockGate_OffTL : JSL Overworld_DrawMap16_Persist
  REP #$30
  LDA.w #$036E : LDX.w #!RedRockGate_OffTR : JSL Overworld_DrawMap16_Persist
  REP #$30
  LDA.w #$0374 : LDX.w #!RedRockGate_OffBL : JSL Overworld_DrawMap16_Persist
  REP #$30
  LDA.w #$0375 : LDX.w #!RedRockGate_OffBR : JSL Overworld_DrawMap16_Persist
  REP #$30
  PLX : STX.b $0C : PLX : STX.b $02 : PLX : STX.b $00
  SEP #$20
  LDA.b #$01 : STA.b $14
  REP #$30
  PLD : PLB : PLY : PLX
  BRL .idle
}
