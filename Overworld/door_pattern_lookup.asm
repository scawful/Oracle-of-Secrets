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
