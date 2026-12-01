; Sea Zora region door cells (skeleton), called from Overworld_UseEntrance
; (.up_input_ok) by JSL. Lives in Bank $6B because Bank $34 is full.
; Entry: M=16, X=16, Y = Link's Tile16 cell, DBR in WRAM-mirror range.
; Exit:  carry clear = not ours (Y unchanged).
;        carry set, A=0 = enter: Y = registered cell, caller JMPs FindEntrance.
;        carry set, A=1 = no door: caller BRLs .no_door.
SeaZoraRegion_DoorCell:
{
  ; Sea Zora temple gate (OW $90, Ent $88 -> room $0140, cell $031E): key on
  ; the cell so it does not depend on ValidDoorTypesExpanded. A Link cell one
  ; tile right of the gate resolves to the registered cell.
  LDA.w $040A : CMP.w #$0090 : BNE .not_gate
    CPY.w #$0320 : BNE .gate_left
      LDY.w #$031E
    .gate_left
    CPY.w #$031E : BEQ .enter
    CLC : RTL
  .not_gate

  ; Fishing village (wide $A0/$A1, parent $A0; cell = row*$80 + col*2).
  ; The $A1 hut door ($00FB/$00FC at wide x39-40 y17, cells $08CE/$08D0)
  ; enters straight through the closed door (expanded row -> Ent $47,
  ; room $106 bottom-left house). This skips the OverworldDoorStyles
  ; open-door draw, whose $0DA4/$0DA6 art is broken (entrance audit F4).
  ; The two stamped huts (doors $083E/$0840 and $0694/$0696) are scenery:
  ; no open-door draw, no entrance. Drop the village part once F4 lands.
  CMP.w #$00A0 : BNE .not_ours
    CPY.w #$08D0 : BNE .hut_left
      LDY.w #$08CE
    .hut_left
    CPY.w #$08CE : BEQ .enter
    CPY.w #$083E : BEQ .no_door
    CPY.w #$0840 : BEQ .no_door
    CPY.w #$0694 : BEQ .no_door
    CPY.w #$0696 : BEQ .no_door
  .not_ours
  CLC : RTL

  .enter
  LDA.w #$0000 : SEC : RTL

  .no_door
  LDA.w #$0001 : SEC : RTL
}
