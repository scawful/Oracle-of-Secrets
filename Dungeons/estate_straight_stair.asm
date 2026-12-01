; Straight-stair interior for kit stair stamps (Bank $2C; Bank $45 is full).
; Included by Dungeons/abyss_gbc_interiors.asm after the Bank $45 block.
;
; Kit stair stamps hold the spiral stair interior (vanilla $02E/$02F/$03E/$03F
; up, $019/$01A down; no frame cell uses these tiles). A straight stair (stamp
; face bit 14, set by EstateDoor_KitStair) swaps it for vanilla's straight steps
; ($007/$017 up, $016 down), keeping the stamp word's palette, priority and
; flips and mirroring the right-hand column.
; Entry M=16, X=16, A = stamp word (JSL from EstateDoor_LintelPriority).
; Exit A = word. Preserves X/Y.
; Stack: $04 LintelPriority return, $06 column counter, $08 sample offset,
; $0A total rows, $0C face.
EstateDoor_StraightStep:
{
  PHA
  LDA $0E,S : AND.w #$4000 : BEQ .keep
  PHX
  ; Stack: $01 X, $03 word.
  LDA $03,S : AND.w #$03FF
  LDX.w #10
.find
  CMP.l .from,X : BEQ .swap
  DEX #2 : BPL .find
  PLX
.keep
  PLA : RTL
.swap
  LDA $03,S : AND.w #$FC00 : ORA.l .to,X : EOR.l .mirror,X : STA $03,S
  PLX : PLA : RTL
.from
  dw $002E, $002F, $003E, $003F, $0019, $001A
.to
  dw $0007, $0007, $0017, $0017, $0016, $0016
.mirror
  dw $0000, $4000, $0000, $4000, $0000, $4000
}

; Grand exit origin for the 10x6 kit frame (JSL from EstateDoor_GrandExit; Bank $45 is full).
; Entry M=16, X=16, $08 = vanilla obj2656 tilemap offset. Exit $08 moved down 2 rows
; (skips vanilla rows 0..1), or 4 rows for D3 Kalyxo castle ($92 main, $93 halls) so the
; pillar tops meet the bottom wall's top edge (scawful 2026-12-01: "pull those forward").
; Preserves X/Y.
EstateDoor_GrandExitOrigin:
{
  LDA.b $08 : CLC : ADC.w #$0100 : STA.b $08
  PHX : PHY
  SEP #$30 : JSL WallSel_GetSyncStyle : REP #$30
  PLY : PLX
  AND.w #$00FF : CMP.w #$0092 : BEQ .drop
  CMP.w #$0093 : BNE .done
.drop
  LDA.b $08 : CLC : ADC.w #$0100 : STA.b $08
.done
  RTL
}

; Called (JSL) from EstateDoor_SpiralStair in bank $45, which is full.
; The 6x4 frame fills the 4-deep kit wall (rows 0-3 from the stair origin),
; so its throat is row 3. Vanilla stair attributes use the $06B0 entry
; (origin - 1 row) and cover rows -1..2, which leaves the throat as wall and
; Link cannot step in. Move the entry down one row so $5E reaches the throat;
; this also aligns the entry wall-priority rows ($01F528) with the frame.
; A = #$1148 (UP, counter $047E) / #$1160 (DOWN, counter $0480). Keeps A/X/Y.
EstateDoor_ShiftStairEntry:
  PHX : PHA
  CMP.w #$1148 : BEQ .up
  LDA.l $7E0480 : BRA .shift
.up
  LDA.l $7E047E
.shift
  TAX
  LDA.l $7E06AE,X : CLC : ADC.w #$0040 : STA.l $7E06AE,X
  PLA : PLX
  RTL

