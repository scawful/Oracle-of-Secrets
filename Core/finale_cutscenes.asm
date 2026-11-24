; =========================================================
; Finale Cutscenes & Ending Sequences (Lane B: kalyxo-siege-finale-cutscene)
;
; Owns dedicated Bank $6D slice ($6DE000..$6DFFFF, strictly after
; Sprites/NPCs/glacia_lw_witches.asm and strictly before Bank $6E).
; Decouples end-game cutscene ASM from Sprites/Bosses/ganondorf.asm (Bank $2A)
; so boss mechanics/art (Lane A) and finale cutscenes (Lane B) assemble
; independently with zero ROM bank collisions.
; =========================================================

pushpc

if !DISABLE_SPRITES == 0
  if defined("GlaciaWitches_Bank6DEnd")
    assert GlaciaWitches_Bank6DEnd <= $6DE000, "GlaciaWitches overran Finale Cutscenes Bank $6D slice ($6DE000)"
  endif
endif

org $6DE000 ; @manifest-org-bank=$6D
  incsrc "Core/finale_seed_raise.asm"

  print "End of Finale Cutscenes (bank $6D) ", pc
  assert pc() <= $6E0000, "Core/finale_cutscenes.asm exceeded Bank $6D slice ($6DE000..$6DFFFF)"

pullpc
