; Sea Zora / Lyra Sea region door cells, called from Overworld_UseEntrance
; (.up_input_ok) by JSL. Lives in Bank $5F ($5FE600-$5FE7FF, between
; SpecialSoaring <= $5FE5A2 and FeatherFlip $5FE800).
; Entry: M=16, X=16, Y = Link's Tile16 cell, DBR in WRAM-mirror range.
; Exit:  carry clear = not ours (Y unchanged).
;        carry set, Z set = enter: Y = registered cell.
;        carry set, Z clear = the Shrine has rejected this approach.
pushpc
org $5FE600 ; @manifest-org-bank=$5F
SeaZoraRegion_DoorCell:
{
if defined("SPECIAL_OVERWORLD_SHRINE_BEACH")
if read2($1BBB71) == $069A ; Saved entrance $81, overworld map-position row 128.
  ; The player approaches from the sand. Measure the foot center rather than
  ; using the neighboring tile8 doorway pair; enter only on the drawn treads.
  LDA.w $040A : CMP.w #$0091 : BNE .other_areas
  ; Only intercept the three entrance-probe columns and rows around the mosaic.
  CPY.w #$0618 : BCC .shrine_not_ours
  CPY.w #$071E : BCS .shrine_not_ours
  TYA : AND.w #$007F : CMP.w #$0018 : BCC .shrine_not_ours
                        CMP.w #$001E : BCS .shrine_not_ours
  LDA.b $22 : CMP.w #$02C8 : BCC .outside_treads
              CMP.w #$02D8 : BCS .outside_treads
if defined("SPECIAL_OVERWORLD_SHRINE_RUINS")
  LDA.b $20 : CMP.w #$04B0 : BCC .outside_treads
              CMP.w #$04BD : BCS .outside_treads
else
  LDA.b $20 : CMP.w #$04BE : BCC .outside_treads
              CMP.w #$04CD : BCS .outside_treads
endif
  LDY.w #$069A : LDA.w #$0000 : SEC : RTL
  .outside_treads
  ; An off-center foot cannot enter. Leave the same scratch cell and exhausted
  ; index as a registration miss without searching both entrance tables.
  LDY.w #$7FFE : TYA : STA.b $00 : SEC : RTL
  .shrine_not_ours
  CLC : RTL
  .other_areas
endif
endif
  ; Sea Zora temple gate (OW $90, Ent $88 -> room $0145, cell $031E): key on
  ; the cell so it does not depend on ValidDoorTypesExpanded. A Link cell one
  ; tile right of the gate resolves to the registered cell.
  LDA.w $040A : CMP.w #$0090 : BNE .not_gate
    CPY.w #$0320 : BNE .gate_left
      LDY.w #$031E
    .gate_left
    CPY.w #$031E : BEQ .enter
    CLC : RTL
  .not_gate

  ; The saved entrance row selects the matching terrain revision.
  if read2($5E800A) == $00A0 && read2($5E810A) == $0596 && read1($5E8205) == $47
    !FishHouseLeft = $0596
    !FishHouseRight = $0598
  else
    !FishHouseLeft = $08CE
    !FishHouseRight = $08D0
  endif
  ; Fishing village (wide $A0/$A1, parent $A0; cell = row*$80 + col*2).
  ; The $A1 hut door ($00FB/$00FC at wide x39-40 y17, cells $08CE/$08D0)
  ; enters straight through the closed door (expanded row -> Ent $47,
  ; room $106 bottom-left house). This skips the OverworldDoorStyles
  ; open-door draw, whose $0DA4/$0DA6 art is broken (entrance audit F4).
  ; Drop the village part once F4 lands.
  CMP.w #$00A0 : BNE .not_village
    CPY.w #!FishHouseRight : BNE .hut_left
      LDY.w #!FishHouseLeft
    .hut_left
    CPY.w #!FishHouseLeft : BEQ .enter
    CLC : RTL
  .not_village

  ; Lyra Ship ($AD tall area, parent $AD; cell = row*$80 + col*2).
  ; Wide 32px upper cabin doorway ($07DD/$07DE/$07E1/$07E2 at x=14..17, y=21;
  ; dark opening spans X=$0AF0..$0B0F so Link's center $22+8 is inside iff
  ; $22 in [$0AE8..$0B07], covering cells $0A9C/$0A9E/$0AA0) -> Ent $8A ->
  ; Captain's Cabin room $0126 (expanded row #7, OOSX Exit row $50).
  CMP.w #$00AD : BNE .not_lyra_ship
    CPY.w #$0A9C : BCC .not_ours
    CPY.w #$0AA2 : BCS .not_ours
    LDA.b $22 : CMP.w #$0AE8 : BCC .not_ours
                CMP.w #$0B08 : BCS .not_ours
    LDY.w #$0A9E
    BRA .enter
  .not_lyra_ship

  ; Royal Garrison ($83/$8B tall area, parent $83; cell = row*$80 + col*2).
  ; Gatehouse Arch doorway at x=15..16, y=33 (cells $109C/$109E/$10A0; world
  ; opening X=$06F0..$070F so Link's $22 in [$06E8..$0707]) -> Ent $8B ->
  ; Wind-Bell Gallery room $0147 (expanded row #8, OOSX Exit row $51).
  CMP.w #$0083 : BNE .not_ours
    CPY.w #$109C : BCC .not_ours
    CPY.w #$10A2 : BCS .not_ours
    LDA.b $22 : CMP.w #$06E8 : BCC .not_ours
                CMP.w #$0708 : BCS .not_ours
    LDY.w #$109E
    BRA .enter
  .not_ours
  CLC : RTL

  .enter
  LDA.w #$0000 : SEC : RTL
}
SeaZoraRegion_DoorCell_End:
assert pc() <= $5FE800, "SeaZoraRegion_DoorCell overran FeatherFlip Bank $5F slot ($5FE800)"
pullpc
