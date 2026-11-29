; graveyard_cavern Minish Cap DFR1 door frames & lookup ($65AA00..$65B000).
pushpc
org $65AA00
GraveyardArt_Passage_N:
  dw $08C0, $88C1, $08C0, $08C0, $88C2, $08C0
  dw $88C3, $C8C4, $88C5, $88C7, $88C8, $C8C3
  dw $88C9, $48CA, $08CB, $08CB, $08CA, $C8C9
  dw $08CC, $88CD, $08CB, $08CB, $C8CD, $48CC
GraveyardArt_Passage_S:
  dw $88CC, $08CD, $88CB, $88CB, $48CD, $C8CC
  dw $08C9, $C8CA, $88CB, $88CB, $88CA, $48C9
  dw $08C3, $48C4, $08C5, $08C7, $08C8, $48C3
  dw $88C0, $08C1, $88C0, $88C0, $08C2, $88C0
GraveyardArt_Passage_W:
  dw $08C0, $48CE, $48CF, $08D0
  dw $48D1, $C8D4, $08D5, $48D6
  dw $08C0, $48D7, $08CB, $08CB
  dw $08C0, $48D8, $08CB, $08CB
  dw $48D9, $48DA, $88D5, $C8D6
  dw $08C0, $C8CE, $C8CF, $88D0
GraveyardArt_Passage_E:
  dw $48D0, $08CF, $08CE, $48C0
  dw $08D6, $48D5, $88D4, $08D1
  dw $48CB, $48CB, $08D7, $48C0
  dw $48CB, $48CB, $08D8, $48C0
  dw $88D6, $C8D5, $08DA, $08D9
  dw $C8D0, $88CF, $88CE, $48C0
GraveyardArt_Key_N:
  dw $08C0, $88C1, $08C0, $08C0, $88C2, $08C0
  dw $88C3, $C8C4, $88C5, $88C7, $88C8, $C8C3
  dw $88C9, $48CA, $CCDB, $8CDC, $08CA, $C8C9
  dw $08CC, $88CD, $4CDD, $0CDE, $C8CD, $48CC
GraveyardArt_Key_S:
  dw $88CC, $08CD, $CCDE, $8CDD, $48CD, $C8CC
  dw $08C9, $C8CA, $4CDC, $0CDB, $88CA, $48C9
  dw $08C3, $48C4, $08C5, $08C7, $08C8, $48C3
  dw $88C0, $08C1, $88C0, $88C0, $08C2, $88C0
GraveyardArt_Key_W:
  dw $08C0, $48CE, $48CF, $08D0
  dw $48D1, $C8D4, $08D5, $48D6
  dw $08C0, $48D7, $CCDF, $8CE0
  dw $08C0, $48D8, $4CE3, $0CE4
  dw $48D9, $48DA, $88D5, $C8D6
  dw $08C0, $C8CE, $C8CF, $88D0
GraveyardArt_Key_E:
  dw $48D0, $08CF, $08CE, $48C0
  dw $08D6, $48D5, $88D4, $08D1
  dw $CCE0, $8CDF, $08D7, $48C0
  dw $4CE4, $0CE3, $08D8, $48C0
  dw $88D6, $C8D5, $08DA, $08D9
  dw $C8D0, $88CF, $88CE, $48C0
GraveyardArt_Shutter_N:
  dw $08C0, $88C1, $08C0, $08C0, $88C2, $08C0
  dw $88C3, $C8C4, $88C5, $88C7, $88C8, $C8C3
  dw $88C9, $48CA, $0CE5, $0CE6, $08CA, $C8C9
  dw $08CC, $88CD, $8CE7, $8CE8, $C8CD, $48CC
GraveyardArt_Shutter_S:
  dw $88CC, $08CD, $0CE5, $0CE6, $48CD, $C8CC
  dw $08C9, $C8CA, $8CE7, $8CE8, $88CA, $48C9
  dw $08C3, $48C4, $08C5, $08C7, $08C8, $48C3
  dw $88C0, $08C1, $88C0, $88C0, $08C2, $88C0
GraveyardArt_Shutter_W:
  dw $08C0, $48CE, $48CF, $08D0
  dw $48D1, $C8D4, $08D5, $48D6
  dw $08C0, $48D7, $8CE9, $CCEA
  dw $08C0, $48D8, $8CF0, $CCF1
  dw $48D9, $48DA, $88D5, $C8D6
  dw $08C0, $C8CE, $C8CF, $88D0
GraveyardArt_Shutter_E:
  dw $48D0, $08CF, $08CE, $48C0
  dw $08D6, $48D5, $88D4, $08D1
  dw $8CE9, $CCEA, $08D7, $48C0
  dw $8CF0, $CCF1, $08D8, $48C0
  dw $88D6, $C8D5, $08DA, $08D9
  dw $C8D0, $88CF, $88CE, $48C0
GraveyardArt_Cracked_N:
  dw $5440, $5441, $5440, $5441, $5440, $5441
  dw $1442, $D443, $1442, $D443, $1442, $D443
  dw $9444, $D445, $94F2, $D4F3, $9444, $D445
  dw $1446, $9447, $14F4, $94F5, $1446, $9447
GraveyardArt_Cracked_S:
  dw $9446, $1447, $94F4, $14F5, $9446, $1447
  dw $1444, $5445, $14F2, $54F3, $1444, $5445
  dw $9442, $5443, $9442, $5443, $9442, $5443
  dw $D440, $D441, $D440, $D441, $D440, $D441
GraveyardArt_Cracked_W:
  dw $9448, $544C, $544F, $1450
  dw $1451, $D452, $5453, $5454
  dw $9448, $544C, $94F2, $14F4
  dw $1451, $D452, $D4F3, $94F5
  dw $9448, $544C, $544F, $1450
  dw $1451, $D452, $5453, $5454
GraveyardArt_Cracked_E:
  dw $5450, $144F, $144C, $D448
  dw $1454, $1453, $9452, $5451
  dw $54F4, $D4F2, $144C, $D448
  dw $D4F5, $94F3, $9452, $5451
  dw $5450, $144F, $144C, $D448
  dw $1454, $1453, $9452, $5451
GraveyardArt_Grandexit_S:
  dw $88CC, $08CD, $88CB, $88CB, $88CB, $88CB, $88CB, $88CB, $48CD, $C8CC
  dw $88CC, $08CD, $88CB, $88CB, $88CB, $88CB, $88CB, $88CB, $48CD, $C8CC
  dw $88CC, $08CD, $88CB, $88CB, $88CB, $88CB, $88CB, $88CB, $48CD, $C8CC
  dw $08C9, $C8CA, $88CB, $88CB, $88CB, $88CB, $88CB, $88CB, $88CA, $48C9
  dw $08C3, $48C4, $08C5, $08C5, $08C5, $08C7, $08C7, $08C7, $08C8, $48C3
  dw $88C0, $08C1, $88C0, $88C0, $88C0, $88C0, $88C0, $88C0, $08C2, $88C0
GraveyardArt_StairUp_N:
  dw $5440, $5441, $5440, $5441, $5440, $5441
  dw $1442, $D443, $1442, $D443, $1442, $D443
  dw $9444, $D445, $082E, $082F, $9444, $D445
  dw $1446, $9447, $083E, $083F, $1446, $9447
GraveyardArt_StairDown_N:
  dw $5440, $5441, $5440, $5441, $5440, $5441
  dw $1442, $D443, $1442, $D443, $1442, $D443
  dw $9444, $D445, $09EF, $09EF, $9444, $D445
  dw $1446, $9447, $0819, $081A, $1446, $9447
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
  dw $281E, GraveyardArt_Shutter_N
  dw $2AE0, GraveyardArt_Shutter_S
  dw $2D2A, GraveyardArt_Shutter_W
  dw $2F2A, GraveyardArt_Shutter_E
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
