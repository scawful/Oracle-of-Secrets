; Possible material $64 in any quadrant of a Map16 on standalone Shrine beach.
; Generate from the saved source words at Build so moved or repainted pots still work.
!minish_beach_far = 0
if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
  if !SPECIAL_OVERWORLD_RESIDENT_ENABLED == 1
    if not(defined("SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED"))
      !minish_beach_far = 1
    elseif !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED == 0
      !minish_beach_far = 1
    endif
  endif
endif
if !minish_beach_far == 1
!MINISH_BEACH_FAR_PORTAL_TABLE = 1
MinishHop_FarPortalTiles91:
  !minish_row = 0
  while !minish_row < !SPECIAL_OVERWORLD_SEMANTIC_COUNT && read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!minish_row*12)) < $91
    !minish_row #= !minish_row+1
  endwhile
  !minish_id = 0
  while !minish_id < $1000
    !minish_byte = 0
    !minish_bit = 0
    while !minish_bit < 8
      !minish_words #= !LYRA_CURRENT_MAP16_DEFINITIONS+(!minish_id*8)
      if !minish_row < !SPECIAL_OVERWORLD_SEMANTIC_COUNT && read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!minish_row*12)) == $91 && read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!minish_row*12)+2) == !minish_id
        !minish_words #= !SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!minish_row*12)+4
        !minish_row #= !minish_row+1
      endif
      !minish_q = 0
      while !minish_q < 4
        !minish_attr #= $0E9459+(read2(!minish_words+(!minish_q*2))&$01FF)
        if read1(!minish_attr) == $64
          !minish_byte #= !minish_byte|(1<<!minish_bit)
        endif
        !minish_q #= !minish_q+1
      endwhile
      !minish_bit #= !minish_bit+1
      !minish_id #= !minish_id+1
    endwhile
    db !minish_byte
  endwhile
endif
