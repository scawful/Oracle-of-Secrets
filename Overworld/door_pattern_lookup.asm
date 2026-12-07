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
  dw $05D8, $05D9, $0126, $01A9 ; house door, palette 7 ($23 entrance $42)
  dw $0B82, $0B83, $01BB, $0476 ; Kalyxo boat cabin ($38); $38's sheet lacks FE/FF
  dw $07ED, $07EE, $07EF, $07F3 ; Wayward Village ($23) MC cream-wall house door (top row)
  dw $0AAE, $0ABA, $0ACE, $0AD2 ; Wayward Village ($23) MC dark-wall house door (top row)
OverworldDoorStyles_end:

Wayward_TryOpenShiftedDoor:
{
  LDA.l $7E040A : CMP.w #$0023 : BNE .no
  TYX
  JSL OverworldDoor_FindOpenStyle : BCS .yes
  CPY.w #$0002 : BCC .restore_no
  DEY : DEY : TYX
  JSL OverworldDoor_FindOpenStyle : BCS .yes
  INY : INY
.restore_no
  TYX : LDA.l $7E2000, X : ASL #3 : TAX
.no
  CLC : RTL
.yes
  SEC : RTL
}

Wayward_DrawOpenBottomRow:
{
  CMP.w #$07EF : BEQ .do
  CMP.w #$0ACE : BNE .done
.do
  LDA.w #$0BD7 : STA.l $7E2080, X
  LDY.w #$0080 : JSL Overworld_DrawMap16_Anywhere
  LDA.w #$0BDA : STA.l $7E2082, X
  LDY.w #$0082 : JSL Overworld_DrawMap16_Anywhere
.done
  RTL
}

OverworldDoor_ExitOpen:
{
  JSL OverworldDoor_FindOpenStyle : BCC .skip
  PHY
  PHA
  STA.l $7E2000, X
  JSL Overworld_MemorizeMap16Change
  PLA
  CMP.w #$07EF : BEQ .wayward_bot
  CMP.w #$0ACE : BNE .finish_top
  .wayward_bot
    PHX : TXA : CLC : ADC.w #$0080 : TAX
    LDA.w #$0BD7 : STA.l $7E2000, X : JSL Overworld_MemorizeMap16Change
    INX : INX
    LDA.w #$0BDA : STA.l $7E2000, X : JSL Overworld_MemorizeMap16Change
    PLX
  .finish_top
  PLA
  JML $02EF1A ; STA $7E2002,X, memorize, STZ $0696

  .skip
  JML $02EF26 ; STZ $0696
}
