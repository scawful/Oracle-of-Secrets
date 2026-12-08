; =============================================================================
; Minish Village (Lake) ($95) Extra 3bpp-LZ2 BG Sheet ($58)
; Sheet $58 (4x4 Giant Pink Mushroom House + green arched doorframe + dark
; doorway + west-pier floor switch) is 100% unreferenced across all 192 maps,
; dungeon rooms, sprites, and Special World native_source pages (0 px diff).
; Stored in Bank $5D ($5D:EC00..$5D:F0FF) between OOSV_Bank5DEnd and OOSG spill.
; =============================================================================
pushpc
pushns
namespace off

org $5DEC00 ; @manifest-org-bank=$5D
MinishVillage_Sheet58:
    incbin "../Data/graphics/minish_outdoor_props/g58_mush_landmarks.bin"
MinishVillage_SheetsEnd:
assert pc() <= $5DF100, "MinishVillage_Sheets exceeded Bank $5D slice ($5DEC00..$5DF0FF)"

pullns
pullpc
