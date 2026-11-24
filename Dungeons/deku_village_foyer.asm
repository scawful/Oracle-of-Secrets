; The saved waterfront binds entrance $A0 to the OOSR v2 foyer. A project
; editing v1 rooms can still build it without allocating in a Yaze room pool.
; Honor a foyer that has already been authored in a v2 project.
if read2($0F8140) == $014F
  if read2(ExpandedRooms_ExtHeaderPtrs+$1E) == 0
    assert read3(ExpandedRooms_ExtObjPtrs+$2D) == 0 && read3(ExpandedRooms_ExtDoorPtrs+$2D) == 0, "Incomplete Deku foyer room pointers"
    !deku_foyer_offset = 0
    while !deku_foyer_offset < 32
      assert read4($22FE80+!deku_foyer_offset) == 0, "Deku foyer allocation is occupied"
      !deku_foyer_offset #= !deku_foyer_offset+4
    endwhile
    pushpc
    org $22FE80
    DekuVillage_FoyerHeader:
      db $00,$05,$03,$0D,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00
    DekuVillage_FoyerObjects:
      db $E3,$00,$18,$90,$3E,$60,$90,$3E,$FF,$FF,$FF,$FF,$F0,$FF
    DekuVillage_FoyerDoors:
      db $61,$0A,$FF,$FF
    assert pc() == $22FEA0
    org $22FE1E
      dw DekuVillage_FoyerHeader
    assert pc() == $22FE20
    org $22FE4D
      dl DekuVillage_FoyerObjects
    assert pc() == $22FE50
    org $22FE7D
      dl DekuVillage_FoyerDoors
    assert pc() == $22FE80
    pullpc
  else
    assert read3(ExpandedRooms_ExtObjPtrs+$2D) != 0 && read3(ExpandedRooms_ExtDoorPtrs+$2D) != 0, "Incomplete authored Deku foyer"
  endif
endif
