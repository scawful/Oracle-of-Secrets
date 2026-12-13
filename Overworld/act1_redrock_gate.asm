; =============================================================================
; Overworld/act1_redrock_gate.asm - temporary Act I beta gate to Red Rock Desert
; [ACT1_REDROCK_GATE_REMOVE]
;
; STATUS: off since 2026-12-13. scawful: "B: open Red Rock now" (decisions.org
; red-rock-open-act1-20261213). !ENABLE_ACT1_REDROCK_GATE = 0, so this file is
; not assembled; Tests/test_act1_redrock_gate.py still assembles it directly.
; The description below is how it behaved while it was on.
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
; the Power Glove, which is in Shrine of Power beyond this rock. (Older notes
; said the Glove comes after D5. With the gate off, Shrine of Power and its Glove
; are reachable once Link has the Lamp (D1) and Feather (D2).)
;
; Lifting: with the Power Glove (big gray rock, glove level 1) the vanilla lift
; handler (Overworld_HandleLiftableTiles -> SmashRockPile_fromLift) replaces
; the 2x2 with the "big rock imprint" row of Map32UpdateTiles ($02AD02). The
; gate leaves that imprint alone, so a lifted rock stays gone until the area
; reloads its Map16 buffer from ROM. (Before 2026-12-13 the gate re-sealed on
; the next frame and drew the rock back under Link.)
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
; Top-left Tile16 of the lifted-rock imprint. Overworld/liftables_palette_fix.asm
; patches Map32UpdateTiles ($02AD02) after ZScream took the vanilla $0DCD; asar
; read2() sees the unpatched input byte, so use that file's define. Fixtures
; without it fall back to the cartridge byte.
if defined("Liftables_BigRockImprintTL")
  !RedRockGate_LiftedTL = !Liftables_BigRockImprintTL
else
  !RedRockGate_LiftedTL #= read2($02AD02)
endif
assert !RedRockGate_LiftedTL != $036D && !RedRockGate_LiftedTL != $0000, "Map32UpdateTiles big-rock imprint row moved"
assert read3($1BBFAF) == $036DC9, "Overworld_HandleLiftableTiles big-rock compare moved"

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
  LDA.l $7E2000+!RedRockGate_OffTL
  CMP.w #!RedRockGate_LiftedTL : BEQ .idle       ; lifted with the Glove: stay open
  CMP.w #$036D : BNE .seal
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
