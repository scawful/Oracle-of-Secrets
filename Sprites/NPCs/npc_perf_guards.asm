; ==============================================================================
; Shared Vanilla NPC Performance Pre-Guards (Bank $66: $668F00..$668FFF)
; ==============================================================================
; Eliminates ~8,900 mc/frame per standing NPC when Link is far away or not
; pressing A by short-circuiting the two hottest vanilla NPC helper calls:
;
;   1. $05E1A7 (Sprite_ShowSolicitedMessageIfPlayerFacing):
;      Vanilla stores $1CF0/$1CF1, runs Sprite_CheckDamageToPlayerSameLayer
;      ($06F129, ~2,000 mc) + CheckIfPlayerBusy ($07F4D0, ~900 mc), and ONLY THEN
;      checks `LDA.b $F6 : BPL .clc` and `LDA.w $0F10,X : BNE .clc`.
;      Checking $F6 bit 7 and $0F10,X first (after storing $1CF0/$1CF1) is
;      bit-for-bit identical to vanilla (returns A = $0DE0,X, Carry = 0) while
;      cutting non-A frames from ~3,100 mc -> ~65 mc per NPC.
;
;   2. $1EF4F3 (Sprite_BehaveAsBarrier / Sprite_PlayerCantPassThrough):
;      Vanilla zeroes $0F60,X (hitbox 0 = 16x16) and runs $06F129 (~5,900 mc)
;      every frame even when Link is 200+ px away. When SprHeight ($0F70,X) == 0,
;      overlap with Link's 8x8 hitbox at ($22+4, $20+8) is impossible whenever
;      |SprX - $22| >= 40 ($28) or |SprY - $20| >= 40 ($28). Checking this
;      conservative 80x80 window first preserves $0F60,X, A = $0F60,X, Carry = 0,
;      X, Y, DBR, M/X, and all DP bytes while cutting far NPCs from ~6,700 mc -> ~110 mc.
;
; BANK $66 / $E6 INVARIANTS:
;   - Executed via FastROM mirror ($E68F00+, 6 mc/cycle).
;   - Banks $66/$E6 do NOT mirror low WRAM: NEVER execute PHK : PLB here!
;   - Both entrypoints inherit caller's DBR ($00..$3F or $7E, low WRAM mirrored),
;     matching vanilla $05E1A7 and $1EF4F3 entry contracts exactly.
; ==============================================================================

pushpc

; Hook 1: Vanilla Sprite_ShowSolicitedMessageIfPlayerFacing ($05E1A7, 6 bytes)
; Preimage: 8D F0 1C (STA $1CF0) 8C F1 1C (STY $1CF1) -> continues at $05E1AD (JSL $06F129)
org $05E1A7
  assert read4($05E1A7) == $8C1CF08D, "Unexpected preimage at $05E1A7 (Sprite_ShowSolicitedMessage)"
  assert read2($05E1AB) == $1CF1,     "Unexpected preimage at $05E1AB (Sprite_ShowSolicitedMessage)"
  JML NPCPerf_SolicitedMsgFast|$800000
  NOP : NOP
  assert pc() == $05E1AD

; Hook 2: Vanilla Sprite_BehaveAsBarrier / Sprite_PlayerCantPassThrough ($1EF4F3, 7 bytes)
; Preimage: BD 60 0F (LDA $0F60,X) 48 (PHA) 9E 60 0F (STZ $0F60,X) -> continues at $1EF4FA
org $1EF4F3
  assert read4($1EF4F3) == $480F60BD, "Unexpected preimage at $1EF4F3 (Sprite_BehaveAsBarrier)"
  assert read3($1EF4F7) == $0F609E,   "Unexpected preimage at $1EF4F7 (Sprite_BehaveAsBarrier)"
  JML NPCPerf_BarrierFast|$800000
  NOP : NOP : NOP
  assert pc() == $1EF4FA

; Resident FastROM-mirrorable slice in Bank $66 strictly between TradingQuest
; ($668C5F) and Menu/hud_form_icons.asm ($669000).
org $668F00 ; @manifest-org-bank=$66

NPCPerf_Bank66Start:

; Entry: M=8, X=8, A=msg_lo, Y=msg_hi, X=sprite slot, DBR < $40 or $7E.
NPCPerf_SolicitedMsgFast:
{
  STA.w $1CF0
  STY.w $1CF1
  LDA.b $F6 : BPL .fast_clc         ; A button not newly pressed -> guaranteed no-talk
  LDA.w $0F10, X : BNE .fast_clc    ; Talk cooldown timer nonzero -> guaranteed no-talk
  JML $05E1AD                       ; Full vanilla proximity/busy/facing check
.fast_clc
  LDA.w $0DE0, X                    ; Exact vanilla $05E1EB return value (SprMiscC, X)
  CLC
  RTL
}

; Entry: M=8, X=8, X=sprite slot, DBR < $40 or $7E. Zero DP bytes modified.
NPCPerf_BarrierFast:
{
  LDA.w $0F70, X : BNE .vanilla     ; Elevated/floating sprite -> exact vanilla hitbox
  LDA.w $0D30, X : XBA : LDA.w $0D10, X
  REP #$20
  SEC : SBC.b $22
  CLC : ADC.w #$0028                ; [-40, +40) -> [0, 80)
  CMP.w #$0050
  BCS .far16
  SEP #$20
  LDA.w $0D20, X : XBA : LDA.w $0D00, X
  REP #$20
  SEC : SBC.b $20
  CLC : ADC.w #$0028
  CMP.w #$0050
  BCS .far16
  SEP #$20
.vanilla
  LDA.w $0F60, X
  PHA
  STZ.w $0F60, X
  JML $1EF4FA
.far16
  SEP #$20
  LDA.w $0F60, X
  CLC
  RTL
}

NPCPerf_Bank66End:
print "NPCPerf Bank $66 end PC: ", pc, " (", dec(NPCPerf_Bank66End-NPCPerf_Bank66Start), " bytes, ", dec($669000-pc()), " B free before $669000)"
assert pc() <= $669000, "NPCPerf exceeded Bank $66 slice ($668F00..$668FFF before hud_form_icons $669000)"

pullpc
