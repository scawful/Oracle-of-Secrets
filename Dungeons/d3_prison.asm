; D3 Kalyxo Castle prison sequence (Bank $73 tail $73E000..$73FFFF, zero bytes emitted in Bank $2C).
; Stays 100% no-op while !ENABLE_D3_PRISON_SEQUENCE == 0.
if !ENABLE_D3_PRISON_SEQUENCE == 1
pushpc
org $73E000 ; @manifest-org-bank=$73
  incsrc "Dungeons/d3_prison_state.asm"
  incsrc "Dungeons/d3_prison_checkpoint.asm"
  incsrc "Dungeons/d3_prison_blade.asm"
  incsrc "Dungeons/d3_prison_dialogue.asm"
  incsrc "Dungeons/d3_prison_hall.asm"
  incsrc "Dungeons/d3_prison_pending_exit.asm"
  incsrc "Dungeons/d3_prison_wing.asm"
  incsrc "Dungeons/d3_prison_boss_gate.asm"
  incsrc "Dungeons/d3_prison_patrol.asm"
  incsrc "Dungeons/d3_prison_thief.asm"
  incsrc "Dungeons/d3_prison_objects.asm"
assert pc() <= $740000, "D3 prison exceeded bank $73 tail ($73E000-$73FFFF)"
pullpc
endif
