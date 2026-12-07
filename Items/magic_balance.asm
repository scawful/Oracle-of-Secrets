; ==============================================================================
; Items/magic_balance.asm — Magic Powder cost, Revive & Fairy Fountain refill
; ==============================================================================
; Included from Items/all_items.asm (Bank $2B stream, before $2BE000).
;
; 1. Magic Powder cost ($07B08D):
;    Vanilla ItemMagicCost.cost row X=$02 (LinkItem_Powder, $07A2AF) is
;    $08/$04/$02 (normal/half/quarter via $7EF37B). Halved to $04/$02/$01
;    (32 sprinkles per full $80 bar; Refund_Magic at $07B0E9 shares the table).
; 2. Game Over / Continue magic restore ($09F56A):
;    Hooks GameOver_FadeAndRevive's spawn HP store (STA.l $7EF36D) to restore
;    full magic ($7EF36E = #$80) and clear pending MagicRefill ($7EF373 = #$00).
;    Preserves Part00_ReviveGate ($09F5D4, which still reloads SRAM on
;    IntroState < 2) and leaves Fairy Bottle auto-revive ($09F6A4..$09F79A)
;    untouched.
; 3. Vanilla Fairy Fountain magic refill ($1DC475):
;    Inline 14-byte replacement in FairyCloud_ApproachLink (Sprite $C8 Subtype 0)
;    so vanilla Fairy Fountains refill both HeartRefill ($7EF372 = #$A0) and
;    MagicRefill ($7EF373 = #$80), matching great_fairy.asm Subtypes 1-2.
; ==============================================================================

pushpc

; 1. Halve Magic Powder cost: $08/$04/$02 -> $04/$02/$01 (preserves $7EF37B scaling)
assert read3($07B08D) == $020408, "Vanilla ItemMagicCost powder row moved"
org $07B08D ; @hook module=Items name=MagicBalance_PowderCost kind=data protected_size=3
  db $04, $02, $01
assert pc() == $07B090

; 2. Restore full magic on Game Over / Continue / Save & Quit revival
; Entry: M=8, X=8, DBR=$09, A = spawn HP (from MaxHealthBasedSpawnHP,X).
; Exit:  M=8, X=8, DBR=$09, A = spawn HP preserved for STA.w $04AA at $09F56E.
assert read4($09F56A) == $7EF36D8F, "Vanilla GameOver_FadeAndRevive HP store moved"
org $09F56A ; @hook module=Items name=MagicBalance_ReviveRestoreMagic kind=jsl target=MagicBalance_ReviveRestoreMagic expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
  JSL MagicBalance_ReviveRestoreMagic
assert pc() == $09F56E

; 3. Refill magic alongside hearts in vanilla Fairy Fountain (FairyCloud_ApproachLink)
; Entry: M=16, X=8, DBR=$1D. Exit: M=8, X=8, DBR=$1D (matches vanilla SEP #$20 at $1DC481).
assert read4($1DC475) == $1800A0A9 && read4($1DC479) == $7EF3726F && read4($1DC47D) == $7EF3728F && read2($1DC481) == $20E2, "Vanilla FairyCloud_ApproachLink refill moved"
org $1DC475 ; @hook module=Items name=MagicBalance_FairyFountainRefill kind=patch expected_m=16 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=14
  SEP #$20
  LDA.b #$A0
  STA.l $7EF372
  LDA.b #$80
  STA.l $7EF373
assert pc() == $1DC483

pullpc

; ==============================================================================
; Bank $2B routine (19 bytes, bounded by Items/all_items.asm assert pc() <= $2BE000)
; ==============================================================================

; ABI: M=8, X=8. Preserves A, X, Y, DBR. Long stores only.
MagicBalance_ReviveRestoreMagic:
{
  STA.l $7EF36D               ; displaced vanilla store: current HP = spawn HP
  PHA                         ; preserve spawn HP for caller's STA.w $04AA
  LDA.b #$80
  STA.l $7EF36E               ; full magic ($80) on Game Over / Continue
  LDA.b #$00
  STA.l $7EF373               ; clear stale pending magic refill
  PLA                         ; restore spawn HP
  RTL
}
