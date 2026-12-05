; ============================================================================
; Overworld/courage_island_gate.asm — Shrine of Courage Island ($A6-$AF) Gate
;
; Seals the NE Temple stair foot (53..54, 9) (`$7E24EA`/`$7E24EC`) with solid
; stone block `#$08AC` until Link casts a resting Cane of Somaria cube (`$2C`)
; onto the Rune Plinth at (46, 11) (world center ~($0EE0, $08B0)).
; Solving plays SFX3.$1B ($012F), persists bit `$20` in
; `LyraCurrentTailFlags+$06` (`$7EF4C6`), and unseals `(53..54, 9)` back to
; carved temple stairs `#$0FAE` / `#$0FAF`.
;
; Host bank: Bank $67 upper free tail (`$67B800..$67BFFF`, after SeaZoraCast
; ends at `$679610` and strictly below OOST World-1 Tile16 hi at `$67C000`).
; Preserves all caller registers, DBR, DP, and P. Forces DBR=$00 & DP=$0000.
; ============================================================================

!COURAGE_GATE_DEFINED = 1

!CourageGate_FlagAddr   = LyraCurrentTailFlags+$06 ; $7EF4C6
!CourageGate_FlagBit    = $20
!CourageGate_MapParent  = $00A6

!CourageGate_SealTile   = $08AC
!CourageGate_OpenLeft   = $0FAE
!CourageGate_OpenRight  = $0FAF
!CourageGate_OffLeft    = $04EA ; (9 * 64 + 53) * 2
!CourageGate_OffRight   = $04EC ; (9 * 64 + 54) * 2

; Rune Plinth (46, 11) in parent $A6 (origin $0C00, $0800 -> $0EE0, $08B0):
; admit inclusive 16-bit box [$0ED4, $0EF4] x [$08A4, $08C4].
!CourageGate_PlinthMinX = $0ED4
!CourageGate_PlinthSpan = $0021
!CourageGate_PlinthMinY = $08A4

pushpc
org $67B800 ; @manifest-org-bank=$67
CourageGate_Bank67Start:

; ----------------------------------------------------------------------------
; Entry from LinkMain_FrameHook (`M=8`, caller preserves A/X/Y outside or inside).
; Preserves full A, X, Y, DBR, DP, and P.
; ----------------------------------------------------------------------------
CourageGate_FrameTick:
{
  PHP
  REP #$20
  PHA
  SEP #$20
  LDA.b $10 : CMP.b #$09 : BNE .fast_idle      ; Overworld module only
  LDA.b $1B : ORA.b $11 : ORA.b $14 : BNE .fast_idle ; outdoors, idle, stripe queue free
  REP #$20
  LDA.l $7E040A : CMP.w #!CourageGate_MapParent : BEQ .on_courage_island
.fast_idle
  REP #$20 : PLA : PLP
  RTL
.on_courage_island
  REP #$30
  PHX : PHY : PHB : PHD
  PEA.w $0000 : PLB : PLB
  PEA.w $0000 : PLD

  JSL CourageCrossing_Tick ; boardwalk over/under level, walls and deck priority

  LDA.l !CourageGate_FlagAddr : AND.w #$00FF
  BIT.w #!CourageGate_FlagBit : BNE .fast_exit ; once unsealed, ROM keeps stairs open

  ; Ensure stairs (53..54, 9) stay sealed while gate flag bit $20 == 0.
  LDA.l $7E2000+!CourageGate_OffLeft
  CMP.w #!CourageGate_SealTile : BNE .apply_seal
  LDA.l $7E2000+!CourageGate_OffRight
  CMP.w #!CourageGate_SealTile : BEQ .scan_somaria

.apply_seal
  ; Overworld_DrawMap16_Persist ($1BC97C) queues an unconditional VRAM stripe that
  ; aliases across 512px tilemap pages when off-screen (e.g. South Wreck Cove).
  ; Only queue VRAM stripes when gate (53..54, 9) at ($0F50..$0F6F, $0890..$089F)
  ; is near the active camera ($E2, $E8); otherwise update $7E2000 collision RAM.
  LDA.w #$0F70 : SEC : SBC.b $E2 : CMP.w #$0140 : BCS .seal_ram_only
  LDA.w #$08B0 : SEC : SBC.b $E8 : CMP.w #$0120 : BCS .seal_ram_only
  LDA.w #!CourageGate_SealTile : LDY.w #!CourageGate_SealTile
  BRL .draw_pair_and_exit

.seal_ram_only
  LDA.w #!CourageGate_SealTile
  STA.l $7E2000+!CourageGate_OffLeft
  STA.l $7E2000+!CourageGate_OffRight
.fast_exit
  BRL .exit

.scan_somaria
  ; Check Ancilla slots 4..0 for a settled, grounded Somaria cube ($2C) on plinth.
  SEP #$30
  LDX.b #$04
.next_slot
  LDA.w $0C4A, X : CMP.b #$2C : BNE .skip_slot
  LDA.w $0394, X : ORA.w $03C5, X : ORA.w $0380, X : BNE .skip_slot
  LDA.w $029E, X : BEQ .z_ok
  CMP.b #$FF : BNE .skip_slot
.z_ok
  LDA.w $0C18, X : XBA : LDA.w $0C04, X
  REP #$20
  SEC : SBC.w #!CourageGate_PlinthMinX
  CMP.w #!CourageGate_PlinthSpan
  SEP #$20
  BCS .skip_slot

  LDA.w $0C0E, X : XBA : LDA.w $0BFA, X
  REP #$20
  SEC : SBC.w #!CourageGate_PlinthMinY
  CMP.w #!CourageGate_PlinthSpan
  SEP #$20
  BCS .skip_slot

  ; Solved: persist flag bit $20, cue puzzle chime SFX3.$1B, and open stairs!
  LDA.l !CourageGate_FlagAddr : ORA.b #!CourageGate_FlagBit : STA.l !CourageGate_FlagAddr
  LDA.b #$1B : STA.w $012F
  REP #$30
  LDA.w #!CourageGate_OpenLeft : LDY.w #!CourageGate_OpenRight
  BRA .draw_pair_and_exit

.skip_slot
  DEX : BMI .exit
  BRL .next_slot

; Entry: M=X=0 (16-bit), DBR=DP=0, A = left Map16 tile ID, Y = right Map16 tile ID
.draw_pair_and_exit
  LDX.b $00 : PHX : LDX.b $02 : PHX : LDX.b $0C : PHX
  PHY
  LDX.w #!CourageGate_OffLeft
  JSL Overworld_DrawMap16_Persist
  REP #$30
  PLA
  LDX.w #!CourageGate_OffRight
  JSL Overworld_DrawMap16_Persist
  REP #$30
  PLX : STX.b $0C : PLX : STX.b $02 : PLX : STX.b $00
  SEP #$20
  LDA.b #$01 : STA.b $14

.exit
  REP #$30 : PLD : PLB : PLY : PLX : PLA : PLP
  RTL
}

incsrc "Overworld/courage_crossing.asm"
incsrc "Overworld/garo_valley_gate.asm"

CourageGate_Bank67End:
print "CourageGate Bank $67 end PC: ", pc, " (", dec(CourageGate_Bank67End-CourageGate_Bank67Start), " bytes)"
assert pc() <= $67C000, "CourageGate overlapped OOST World-1 Tile16 hi ($67C000)"
pullpc
