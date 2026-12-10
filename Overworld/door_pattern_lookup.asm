; M16/X16, DP0. Inputs are the two masked Tile8 door words in $00/$02.
; Keep the original final probe at index zero so an unsuccessful search
; returns the same accumulator, carry, negative flag and X=$FFFE.
OverworldDoor_MatchPattern:
{
  PHP : CLD
  PEA.w $0002
  PEA.w ValidDoorTypesExpanded_high-ValidDoorTypesExpanded_low
.search
  LDA $03,S : CMP $01,S : BCS .last
  CLC : ADC $01,S : LSR : AND.w #$FFFE : TAX
  LDA.b $00 : CMP.l ValidDoorTypesExpanded_low|$800000, X
  BCC .lower : BNE .higher
  LDA.b $02 : CMP.l ValidDoorTypesExpanded_high|$800000, X
  BEQ .found : BCC .lower
.higher
  TXA : INC #2 : STA $03,S : BRA .search
.lower
  TXA : STA $01,S : BRA .search
.found
  PLA : PLA : PLP
  LDA.b $02 : CMP.b $02 : RTL
.last
  PLA : PLA : PLP
  LDX.w #$0000
  LDA.b $00 : CMP.l ValidDoorTypesExpanded_low|$800000, X : BNE .miss
  LDA.b $02 : CMP.l ValidDoorTypesExpanded_high|$800000, X : BEQ .first
.miss
  LDX.w #$FFFE
.first
  RTL
}

; =========================================================
; OverworldDoorStyles + Wayward 2-row MC door helpers (Bank $6C slice)
; =========================================================
OverworldDoor_FindOpenStyle:
{
  PHX
  LDA.l $7E2002, X : PHA
  LDA.l $7E2000, X : PHA
  LDX.w #OverworldDoorStyles_end-OverworldDoorStyles-8
  .next
    LDA.l OverworldDoorStyles+0, X : CMP 1, S : BNE .skip
    LDA.l OverworldDoorStyles+2, X : CMP 3, S : BEQ .found
  .skip
    TXA : SEC : SBC.w #$0008 : TAX
  BPL .next
  PLA : PLA : PLX
  CLC
  RTL

  .found
  PLA : PLA
  LDA.l OverworldDoorStyles+6, X : TAY
  LDA.l OverworldDoorStyles+4, X
  PLX
  SEC
  RTL
}

OverworldDoorStyles:
  ;  closed L, closed R, open L, open R
  dw $00FB, $00FC, $0126, $01A9 ; house door
  dw $075D, $075E, $0126, $01A9 ; house door, palette 6 panel ($06, $4B)
  dw $05D8, $05D9, $03F6, $05F5 ; house door, palette 7 frame ($23 houses)
  dw $0B82, $0B83, $01BB, $0476 ; Kalyxo boat cabin ($38); $38's sheet lacks FE/FF
OverworldDoorStyles_end:

OverworldDoor_ExitOpen:
{
  JSL OverworldDoor_FindOpenStyle : BCC .skip
  PHY
  STA.l $7E2000, X
  JSL Overworld_MemorizeMap16Change
  PLA
  JML $02EF1A ; STA $7E2002,X, memorize, STZ $0696

  .skip
  JML $02EF26 ; STZ $0696
}

; Wayward $23, M=16/X=16. Link can probe the arch or the open row below it
; at the Sick Boy cottage. Both halves resolve to the registered $40 cell.
; Only the open palette-7 door pair qualifies. FindEntrance still checks
; the intro and follower gates. A miss leaves Y unchanged.
Wayward_CheckSickBoyDoor:
{
  CPY.w #$0652 : BEQ .check_open
  CPY.w #$0654 : BEQ .check_open
  CPY.w #$06D2 : BEQ .check_open
  CPY.w #$06D4 : BNE .miss
.check_open
  LDA.l $7E26D2 : CMP.w #$03F6 : BNE .miss
  LDA.l $7E26D4 : CMP.w #$05F5 : BNE .miss
  LDY.w #$0652
  SEC : RTL
.miss
  CLC : RTL
}
