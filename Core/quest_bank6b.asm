; Bank $6B: Post-Beta-1 Quest Custody ($6BA000..$6BFFFF, zero bytes in Bank $2B)
pushpc
if !DISABLE_SPRITES == 0
  assert Garo_Bank6B_End <= $6BA000, "Garo overran CrescentThieves Bank $6B slice ($6BA000)"
endif
org $6BA000 ; @manifest-org-bank=$6B
  incsrc "../Items/crescent_thieves.asm"
  EonJabu_Sheet:
    incbin "../Data/graphics/npcs/eon_jabu_bg.lz2"
  EonJabu_Sheet5:
    incbin "../Data/graphics/npcs/eon_jabu_bg5.lz2"
  if !DISABLE_SPRITES == 0
    incsrc "../Sprites/Objects/ice_block_gfx.asm"
  endif
  incsrc "../Dungeons/glacia_proto_gates.asm"
  Bank6B_FreeSpaceStart:
  print "Bank6B Free Space: ", dec($6BB600-Bank6B_FreeSpaceStart), " bytes (before Weather $6BB600)"
  assert pc() <= $6BB600, "Quest Bank $6B overran Weather slice ($6BB600)"
  if !DISABLE_SPRITES == 0
    assert pc() <= $6BC000, "CrescentThieves overran Wayward MC Cast Bank $6B slice ($6BC000)"
  endif
  assert pc() <= $6C0000, "Bank $6B allocations exceeded $6BFFFF!"
pullpc
