; Boss overflow in the unused wardrobe/mask bank tails. Each wardrobe sheet and its
; mail palettes end at $xxF060 (Core/Generated/wardrobe_sheets.asm), leaving
; $xxF060..$xxFFFF (4000 B) per bank. Bank $73 $D000 is King Dodongo's chamber.
pushpc
org $75F060 ; @manifest-org-bank=$75
  ; HDMA ch6 wave/twist, palette seek, mosaic, ch5 window-2 light column.
  incsrc "boss_fx.asm"
  assert pc() <= $760000, "BossFx exceeded the Bank $75 tail ($75F060..$75FFFF)"
org $77F060 ; @manifest-org-bank=$77
  ; Twin Cloud Mantas ground rule + Sanctuary Cloud finale (JSL from bank $2E). Defines !MPat_*, so it comes first.
  incsrc "d8_boss_ground.asm"
  print "Bank77 D8 ground End:            ", hex(pc()), " (", dec($780000-pc()), " B free in Bank $77 tail)"
  assert pc() <= $780000, "D8 ground exceeded the Bank $77 tail ($77F060..$77FFFF)"
org $76F060 ; @manifest-org-bank=$76
  ; Twin Cloud Mantas helpers (the D8 bank $2E slots are full).
  incsrc "d8_boss_bank73.asm"
  print "Bank76 D8 helpers End:           ", hex(pc()), " (", dec($770000-pc()), " B free in Bank $76 tail)"
  assert pc() <= $770000, "D8 helpers exceeded the Bank $76 tail ($76F060..$76FFFF)"
org $79F060 ; @manifest-org-bank=$79
  ; Twin Cloud Mantas eclipse helpers + storm strike (the $76/$77 tails are full).
  incsrc "d8_boss_storm.asm"
  print "Bank79 D8 storm End:             ", hex(pc()), " (", dec($7A0000-pc()), " B free in Bank $79 tail)"
  assert pc() <= $7A0000, "D8 storm exceeded the Bank $79 tail ($79F060..$79FFFF)"
org $7AF060 ; @manifest-org-bank=$7A
  ; Twin Cloud Mantas Round-5 AI, Solo Aggro spacing, CGRAM cache, Cloud Pad/glide & Gale bank helpers (Bank $7A tail).
  incsrc "d8_boss_bank7a.asm"
  print "Bank7A D8 bank7a End:            ", hex(pc()), " (", dec($7B0000-pc()), " B free in Bank $7A tail)"
  assert pc() <= $7B0000, "D8 bank7a exceeded the Bank $7A tail ($7AF060..$7AFFFF)"
org $FEF060 ; @manifest-org-bank=$FE
  ; Twin Cloud Mantas FastROM Bank $FE tail (Wardrobe Slot 07 Tetra): Sky Beam HDMA builder, cold init & heart spawn.
  incsrc "d8_boss_bankfe.asm"
  print "BankFE D8 bankfe End:            ", hex(pc()), " (", dec($FEF600-pc()), " B free before $FEF600 kit streams)"
  assert pc() <= $FEF600, "D8 bankfe exceeded $FEF060..$FEF5FF ($FEF600.. = kit streams, gen_wall_profiles.py)"
pullpc
