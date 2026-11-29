; graveyard_cavern Minish Cap DFR1 door frames & lookup ($65AA00..$65B000).
pushpc
org $65AA00
GraveyardArt_Passage_N:
  dw $08C0, $08C1, $48C2, $08C3, $88C4, $48C0
  dw $88C5, $C8C7, $C8C8, $88C9, $88CA, $C8C5
  dw $88CB, $48CC, $08CD, $08CD, $08CC, $C8CB
  dw $08CE, $88CF, $08CD, $08CD, $C8CF, $48CE
GraveyardArt_Passage_S:
  dw $88CE, $08CF, $88CD, $88CD, $48CF, $C8CE
  dw $08CB, $C8CC, $88CD, $88CD, $88CC, $48CB
  dw $08C5, $48C7, $48C8, $08C9, $08CA, $48C5
  dw $88C0, $88C1, $C8C2, $88C3, $08C4, $C8C0
GraveyardArt_Passage_W:
  dw $08C0, $48D0, $48D1, $08D4
  dw $08D5, $C8D6, $88D7, $48D8
  dw $88D9, $C8DA, $08CD, $08CD
  dw $08DB, $48DC, $08CD, $08CD
  dw $48DD, $48DE, $08D7, $C8D8
  dw $88DF, $C8D0, $C8D1, $88D4
GraveyardArt_Passage_E:
  dw $48D4, $08D1, $08D0, $48C0
  dw $08D8, $C8D7, $88D6, $48D5
  dw $48CD, $48CD, $88DA, $C8D9
  dw $48CD, $48CD, $08DC, $48DB
  dw $88D8, $48D7, $08DE, $08DD
  dw $C8D4, $88D1, $88D0, $C8DF
GraveyardArt_Key_N:
  dw $08C0, $08C1, $48C2, $08C3, $88C4, $48C0
  dw $88C5, $C8C7, $C8C8, $88C9, $88CA, $C8C5
  dw $88CB, $48CC, $CCE0, $8CE3, $08CC, $C8CB
  dw $08CE, $88CF, $4CE4, $0CE5, $C8CF, $48CE
GraveyardArt_Key_S:
  dw $88CE, $08CF, $CCE5, $8CE4, $48CF, $C8CE
  dw $08CB, $C8CC, $4CE3, $0CE0, $88CC, $48CB
  dw $08C5, $48C7, $48C8, $08C9, $08CA, $48C5
  dw $88C0, $88C1, $C8C2, $88C3, $08C4, $C8C0
GraveyardArt_Key_W:
  dw $08C0, $48D0, $48D1, $08D4
  dw $08D5, $C8D6, $88D7, $48D8
  dw $88D9, $C8DA, $CCE6, $8CE7
  dw $08DB, $48DC, $4CE8, $0CE9
  dw $48DD, $48DE, $08D7, $C8D8
  dw $88DF, $C8D0, $C8D1, $88D4
GraveyardArt_Key_E:
  dw $48D4, $08D1, $08D0, $48C0
  dw $08D8, $C8D7, $88D6, $48D5
  dw $CCE7, $8CE6, $88DA, $C8D9
  dw $4CE9, $0CE8, $08DC, $48DB
  dw $88D8, $48D7, $08DE, $08DD
  dw $C8D4, $88D1, $88D0, $C8DF
GraveyardArt_Shutter_N:
  dw $08C0, $08C1, $48C2, $08C3, $88C4, $48C0
  dw $88C5, $C8C7, $C8C8, $88C9, $88CA, $C8C5
  dw $88CB, $48CC, $0CEA, $4CF0, $08CC, $C8CB
  dw $08CE, $88CF, $8CF1, $CCF2, $C8CF, $48CE
GraveyardArt_Shutter_S:
  dw $88CE, $08CF, $0CEA, $4CF0, $48CF, $C8CE
  dw $08CB, $C8CC, $8CF1, $CCF2, $88CC, $48CB
  dw $08C5, $48C7, $48C8, $08C9, $08CA, $48C5
  dw $88C0, $88C1, $C8C2, $88C3, $08C4, $C8C0
GraveyardArt_Shutter_W:
  dw $08C0, $48D0, $48D1, $08D4
  dw $08D5, $C8D6, $88D7, $48D8
  dw $88D9, $C8DA, $0CF3, $4CF4
  dw $08DB, $48DC, $8CF5, $CCF6
  dw $48DD, $48DE, $08D7, $C8D8
  dw $88DF, $C8D0, $C8D1, $88D4
GraveyardArt_Shutter_E:
  dw $48D4, $08D1, $08D0, $48C0
  dw $08D8, $C8D7, $88D6, $48D5
  dw $0CF3, $4CF4, $88DA, $C8D9
  dw $8CF5, $CCF6, $08DC, $48DB
  dw $88D8, $48D7, $08DE, $08DD
  dw $C8D4, $88D1, $88D0, $C8DF
GraveyardArt_Cracked_N:
  dw $5440, $5441, $5440, $5441, $5440, $5441
  dw $D442, $9443, $D442, $9443, $D442, $9443
  dw $9444, $D445, $94F7, $D4F8, $9444, $D445
  dw $D446, $9447, $D4F9, $94FA, $D446, $9447
GraveyardArt_Cracked_S:
  dw $5446, $1447, $54F9, $14FA, $5446, $1447
  dw $1444, $5445, $14F7, $54F8, $1444, $5445
  dw $5442, $1443, $5442, $1443, $5442, $1443
  dw $D440, $D441, $D440, $D441, $D440, $D441
GraveyardArt_Cracked_W:
  dw $5448, $144C, $544F, $D450
  dw $1451, $9452, $5453, $5454
  dw $5448, $144C, $94F7, $D4F9
  dw $1451, $9452, $D4F8, $94FA
  dw $5448, $144C, $544F, $D450
  dw $1451, $9452, $5453, $5454
GraveyardArt_Cracked_E:
  dw $9450, $144F, $544C, $1448
  dw $1454, $1453, $D452, $5451
  dw $94F9, $D4F7, $544C, $1448
  dw $D4FA, $94F8, $D452, $5451
  dw $9450, $144F, $544C, $1448
  dw $1454, $1453, $D452, $5451
GraveyardArt_Grandexit_S:
  dw $88CE, $08CF, $88CD, $88CD, $88CD, $88CD, $88CD, $88CD, $48CF, $C8CE
  dw $88CE, $08CF, $88CD, $88CD, $88CD, $88CD, $88CD, $88CD, $48CF, $C8CE
  dw $88CE, $08CF, $88CD, $88CD, $88CD, $88CD, $88CD, $88CD, $48CF, $C8CE
  dw $08CB, $C8CC, $88CD, $88CD, $88CD, $88CD, $88CD, $88CD, $88CC, $48CB
  dw $08C5, $48C7, $48C8, $48C8, $48C8, $08C9, $08C9, $08C9, $08CA, $48C5
  dw $88C0, $88C1, $C8C2, $C8C2, $C8C2, $88C3, $88C3, $88C3, $08C4, $C8C0
GraveyardArt_StairUp_N:
  dw $5440, $5441, $5440, $5441, $5440, $5441
  dw $D442, $9443, $D442, $9443, $D442, $9443
  dw $9444, $D445, $082E, $082F, $9444, $D445
  dw $D446, $9447, $083E, $083F, $D446, $9447
GraveyardArt_StairDown_N:
  dw $5440, $5441, $5440, $5441, $5440, $5441
  dw $D442, $9443, $D442, $9443, $D442, $9443
  dw $9444, $D445, $09EF, $09EF, $9444, $D445
  dw $D446, $9447, $0819, $081A, $D446, $9447
GraveyardDoor_PatternLookup:
  dw $2716, GraveyardArt_Passage_N
  dw $272E, GraveyardArt_Passage_N
  dw $2746, GraveyardArt_Passage_N
  dw $2866, GraveyardArt_Passage_N
  dw $28AE, GraveyardArt_Passage_N
  dw $28C6, GraveyardArt_Passage_N
  dw $28F6, GraveyardArt_Passage_N
  dw $309A, GraveyardArt_Passage_N
  dw $29F0, GraveyardArt_Passage_S
  dw $2A08, GraveyardArt_Passage_S
  dw $2A20, GraveyardArt_Passage_S
  dw $2B28, GraveyardArt_Passage_S
  dw $2B70, GraveyardArt_Passage_S
  dw $2B88, GraveyardArt_Passage_S
  dw $2BB8, GraveyardArt_Passage_S
  dw $2C6A, GraveyardArt_Passage_W
  dw $2C82, GraveyardArt_Passage_W
  dw $2C9A, GraveyardArt_Passage_W
  dw $2D72, GraveyardArt_Passage_W
  dw $2DBA, GraveyardArt_Passage_W
  dw $2DD2, GraveyardArt_Passage_W
  dw $2E02, GraveyardArt_Passage_W
  dw $2E32, GraveyardArt_Passage_W
  dw $2E6A, GraveyardArt_Passage_E
  dw $2E82, GraveyardArt_Passage_E
  dw $2E9A, GraveyardArt_Passage_E
  dw $2F72, GraveyardArt_Passage_E
  dw $2FBA, GraveyardArt_Passage_E
  dw $2FD2, GraveyardArt_Passage_E
  dw $3002, GraveyardArt_Passage_E
  dw $275E, GraveyardArt_Shutter_N
  dw $2806, GraveyardArt_Shutter_N
  dw $2836, GraveyardArt_Shutter_N
  dw $284E, GraveyardArt_Shutter_N
  dw $30B2, GraveyardArt_Shutter_N
  dw $2A38, GraveyardArt_Shutter_S
  dw $2AB0, GraveyardArt_Shutter_S
  dw $2AC8, GraveyardArt_Shutter_S
  dw $2AF8, GraveyardArt_Shutter_S
  dw $2B10, GraveyardArt_Shutter_S
  dw $2CB2, GraveyardArt_Shutter_W
  dw $2D12, GraveyardArt_Shutter_W
  dw $2D42, GraveyardArt_Shutter_W
  dw $2D5A, GraveyardArt_Shutter_W
  dw $2EB2, GraveyardArt_Shutter_E
  dw $2F12, GraveyardArt_Shutter_E
  dw $2F42, GraveyardArt_Shutter_E
  dw $2F5A, GraveyardArt_Shutter_E
  dw $2776, GraveyardArt_Key_N
  dw $278E, GraveyardArt_Key_N
  dw $2A50, GraveyardArt_Key_S
  dw $2A68, GraveyardArt_Key_S
  dw $2CCA, GraveyardArt_Key_W
  dw $2CE2, GraveyardArt_Key_W
  dw $2ECA, GraveyardArt_Key_E
  dw $2EE2, GraveyardArt_Key_E
  dw $27A6, GraveyardArt_Passage_N
  dw $2A80, GraveyardArt_Passage_S
  dw $27BE, GraveyardArt_Cracked_N
  dw $27D6, GraveyardArt_Cracked_N
  dw $27EE, GraveyardArt_Cracked_N
  dw $2A98, GraveyardArt_Cracked_S
  dw $2CFA, GraveyardArt_Cracked_W
  dw $2EFA, GraveyardArt_Cracked_E
  dw $281E, GraveyardArt_Cracked_N
  dw $2AE0, GraveyardArt_Cracked_S
  dw $2D2A, GraveyardArt_Cracked_W
  dw $2F2A, GraveyardArt_Cracked_E
  dw $290E, GraveyardArt_Passage_N
  dw $2926, GraveyardArt_Passage_N
  dw $2BD0, GraveyardArt_Passage_S
  dw $2BE8, GraveyardArt_Passage_S
  dw $2E1A, GraveyardArt_Passage_W
  dw $301A, GraveyardArt_Passage_E
  dw $306A, GraveyardArt_Key_N
  dw $3082, GraveyardArt_Shutter_N
  dw $30CA, GraveyardArt_Key_S
  dw $30E2, GraveyardArt_Shutter_S
  dw $312A, GraveyardArt_Key_W
  dw $3142, GraveyardArt_Shutter_W
  dw $318A, GraveyardArt_Key_E
  dw $31A2, GraveyardArt_Shutter_E
  dw $FFFF
assert pc() <= $65B000, "graveyard_cavern DFR1 door patterns exceeded $65AA00..$65B000"
pullpc
