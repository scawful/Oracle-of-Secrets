; =========================================================
; Slot-aware chr base for sprites whose tiles live on sprite sheet $B0
; (raw SpriteBlockset id $3D): Booki ($CC) and ThunderGhost ($CD).
; Row 602 (2026-12-14): both sprites drew fixed Slot-0 chr numbers, which
; showed another sheet's tiles in every room that keeps $B0 in Slot 1-3
; (Goron Storage $010D, Hall of Secrets, D1/D2 spritesets).
;
; Same idea as HelmetChuchu_GetChrSlotOffset (giant_helmet_chuchu.asm), but
; it looks for $B0 only and also checks Slot 3.
;
; Out: A = chr base of the slot that holds $B0 in the active spriteset
;      ($0AA3 -> $00DB57 + 4*set): $00 Slot 0, $40 Slot 1, $80 Slot 2, $C0 Slot 3.
;      $00 when no slot holds $B0 or $0AA3 >= $90 (current behaviour).
; Entry/Exit: M=8, X=8, any DBR (long reads only). Preserves X and Y (Y is never touched).
; Carry/flags are not part of the contract. Costs ~45 cycles incl. JSL/RTL.
; =========================================================
Sprite_SheetB0_GetChrSlotOffset:
{
  PHX
  LDA.l $7E0AA3 : CMP.b #$90 : BCS .none
  REP #$30
  AND.w #$00FF : ASL #2 : TAX
  SEP #$20
  LDA.l $00DB57, X : CMP.b #$3D : BEQ .slot0
  LDA.l $00DB58, X : CMP.b #$3D : BEQ .slot1
  LDA.l $00DB59, X : CMP.b #$3D : BEQ .slot2
  LDA.l $00DB5A, X : CMP.b #$3D : BEQ .slot3
  SEP #$10
.none
  PLX
  LDA.b #$00
  RTL
.slot0
  SEP #$10 : PLX
  LDA.b #$00
  RTL
.slot1
  SEP #$10 : PLX
  LDA.b #$40
  RTL
.slot2
  SEP #$10 : PLX
  LDA.b #$80
  RTL
.slot3
  SEP #$10 : PLX
  LDA.b #$C0
  RTL
}
