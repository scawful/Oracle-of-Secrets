; zora_jabu_chambers Minish Cap DFR1 door frames & lookup ($66B500..$66BB00).
pushpc
org $66B500
ZoraJabuArt_Passage_N:
  dw $88C0, $C8C1, $88C2, $C8C2, $88C1, $C8C0
  dw $88C3, $C8C4, $88C5, $88C5, $88C4, $C8C3
  dw $88C7, $08CA, $08CB, $08CB, $48CA, $C8C7
  dw $88CC, $C8CD, $08CB, $08CB, $88CE, $C8CC
ZoraJabuArt_Passage_S:
  dw $08CC, $48CD, $88CB, $88CB, $08CE, $48CC
  dw $08C7, $88CA, $88CB, $88CB, $C8CA, $48C7
  dw $08C3, $48C4, $08C5, $08C5, $08C4, $48C3
  dw $08C0, $48C1, $08C2, $48C2, $08C1, $48C0
ZoraJabuArt_Passage_W:
  dw $48CF, $08D1, $08D4, $48D5
  dw $C8D6, $C8D7, $88DA, $C8DB
  dw $48DC, $48DD, $08CB, $08CB
  dw $C8DC, $48DD, $08CB, $08CB
  dw $48D6, $48D7, $08DA, $48DE
  dw $C8CF, $88D1, $88D4, $C8D5
ZoraJabuArt_Passage_E:
  dw $08D5, $48D4, $48D1, $08CF
  dw $88DB, $C8DA, $88D7, $88D6
  dw $48CB, $48CB, $08DD, $08DC
  dw $48CB, $48CB, $08DD, $88DC
  dw $08DE, $48DA, $08D7, $08D6
  dw $88D5, $C8D4, $C8D1, $88CF
ZoraJabuArt_Key_N:
  dw $88C0, $C8C1, $88C2, $C8C2, $88C1, $C8C0
  dw $88C3, $C8C4, $88C5, $88C5, $88C4, $C8C3
  dw $88C7, $08CA, $CCDF, $8CDF, $48CA, $C8C7
  dw $88CC, $C8CD, $4CE0, $0CE0, $88CE, $C8CC
ZoraJabuArt_Key_S:
  dw $08CC, $48CD, $CCE0, $8CE0, $08CE, $48CC
  dw $08C7, $88CA, $4CDF, $0CDF, $C8CA, $48C7
  dw $08C3, $48C4, $08C5, $08C5, $08C4, $48C3
  dw $08C0, $48C1, $08C2, $48C2, $08C1, $48C0
ZoraJabuArt_Key_W:
  dw $48CF, $08D1, $08D4, $48D5
  dw $C8D6, $C8D7, $88DA, $C8DB
  dw $48DC, $48DD, $CCE2, $8CE4
  dw $C8DC, $48DD, $4CE2, $0CE4
  dw $48D6, $48D7, $08DA, $48DE
  dw $C8CF, $88D1, $88D4, $C8D5
ZoraJabuArt_Key_E:
  dw $08D5, $48D4, $48D1, $08CF
  dw $88DB, $C8DA, $88D7, $88D6
  dw $CCE4, $8CE2, $08DD, $08DC
  dw $4CE4, $0CE2, $08DD, $88DC
  dw $08DE, $48DA, $08D7, $08D6
  dw $88D5, $C8D4, $C8D1, $88CF
ZoraJabuArt_Shutter_N:
  dw $88C0, $C8C1, $88C2, $C8C2, $88C1, $C8C0
  dw $88C3, $C8C4, $88C5, $88C5, $88C4, $C8C3
  dw $88C7, $08CA, $4CE5, $4CE6, $48CA, $C8C7
  dw $88CC, $C8CD, $CCE7, $CCE8, $88CE, $C8CC
ZoraJabuArt_Shutter_S:
  dw $08CC, $48CD, $4CE5, $4CE6, $08CE, $48CC
  dw $08C7, $88CA, $CCE7, $CCE8, $C8CA, $48C7
  dw $08C3, $48C4, $08C5, $08C5, $08C4, $48C3
  dw $08C0, $48C1, $08C2, $48C2, $08C1, $48C0
ZoraJabuArt_Shutter_W:
  dw $48CF, $08D1, $08D4, $48D5
  dw $C8D6, $C8D7, $88DA, $C8DB
  dw $48DC, $48DD, $0CE9, $4CEA
  dw $C8DC, $48DD, $CCF0, $4CF1
  dw $48D6, $48D7, $08DA, $48DE
  dw $C8CF, $88D1, $88D4, $C8D5
ZoraJabuArt_Shutter_E:
  dw $08D5, $48D4, $48D1, $08CF
  dw $88DB, $C8DA, $88D7, $88D6
  dw $0CE9, $4CEA, $08DD, $08DC
  dw $CCF0, $4CF1, $08DD, $88DC
  dw $08DE, $48DA, $08D7, $08D6
  dw $88D5, $C8D4, $C8D1, $88CF
ZoraJabuArt_Grandexit_S:
  dw $08CC, $48CD, $88CB, $88CB, $88CB, $88CB, $88CB, $88CB, $08CE, $48CC
  dw $08CC, $48CD, $88CB, $88CB, $88CB, $88CB, $88CB, $88CB, $08CE, $48CC
  dw $08CC, $48CD, $88CB, $88CB, $88CB, $88CB, $88CB, $88CB, $08CE, $48CC
  dw $08C7, $88CA, $88CB, $88CB, $88CB, $88CB, $88CB, $88CB, $C8CA, $48C7
  dw $08C3, $48C4, $08C5, $08C5, $08C5, $08C5, $08C5, $08C5, $08C4, $48C3
  dw $08C0, $48C1, $08C2, $08C2, $08C2, $48C2, $48C2, $48C2, $08C1, $48C0
ZoraJabuArt_StairUp_N:
  dw $8880, $C881, $8880, $C881, $8880, $C881
  dw $8882, $8883, $8882, $8883, $8882, $8883
  dw $0884, $0885, $082E, $082F, $0884, $0885
  dw $8886, $8887, $083E, $083F, $8886, $8887
ZoraJabuArt_StairDown_N:
  dw $8880, $C881, $8880, $C881, $8880, $C881
  dw $8882, $8883, $8882, $8883, $8882, $8883
  dw $0884, $0885, $09EF, $09EF, $0884, $0885
  dw $8886, $8887, $0819, $081A, $8886, $8887
ZoraJabuDoor_PatternLookup:
  dw $2716, ZoraJabuArt_Passage_N
  dw $272E, ZoraJabuArt_Passage_N
  dw $2746, ZoraJabuArt_Passage_N
  dw $2866, ZoraJabuArt_Passage_N
  dw $28AE, ZoraJabuArt_Passage_N
  dw $28C6, ZoraJabuArt_Passage_N
  dw $28F6, ZoraJabuArt_Passage_N
  dw $309A, ZoraJabuArt_Passage_N
  dw $29F0, ZoraJabuArt_Passage_S
  dw $2A08, ZoraJabuArt_Passage_S
  dw $2A20, ZoraJabuArt_Passage_S
  dw $2B28, ZoraJabuArt_Passage_S
  dw $2B70, ZoraJabuArt_Passage_S
  dw $2B88, ZoraJabuArt_Passage_S
  dw $2BB8, ZoraJabuArt_Passage_S
  dw $2C6A, ZoraJabuArt_Passage_W
  dw $2C82, ZoraJabuArt_Passage_W
  dw $2C9A, ZoraJabuArt_Passage_W
  dw $2D72, ZoraJabuArt_Passage_W
  dw $2DBA, ZoraJabuArt_Passage_W
  dw $2DD2, ZoraJabuArt_Passage_W
  dw $2E02, ZoraJabuArt_Passage_W
  dw $2E32, ZoraJabuArt_Passage_W
  dw $2E6A, ZoraJabuArt_Passage_E
  dw $2E82, ZoraJabuArt_Passage_E
  dw $2E9A, ZoraJabuArt_Passage_E
  dw $2F72, ZoraJabuArt_Passage_E
  dw $2FBA, ZoraJabuArt_Passage_E
  dw $2FD2, ZoraJabuArt_Passage_E
  dw $3002, ZoraJabuArt_Passage_E
  dw $275E, ZoraJabuArt_Shutter_N
  dw $2806, ZoraJabuArt_Shutter_N
  dw $2836, ZoraJabuArt_Shutter_N
  dw $284E, ZoraJabuArt_Shutter_N
  dw $30B2, ZoraJabuArt_Shutter_N
  dw $2A38, ZoraJabuArt_Shutter_S
  dw $2AB0, ZoraJabuArt_Shutter_S
  dw $2AC8, ZoraJabuArt_Shutter_S
  dw $2AF8, ZoraJabuArt_Shutter_S
  dw $2B10, ZoraJabuArt_Shutter_S
  dw $2CB2, ZoraJabuArt_Shutter_W
  dw $2D12, ZoraJabuArt_Shutter_W
  dw $2D42, ZoraJabuArt_Shutter_W
  dw $2D5A, ZoraJabuArt_Shutter_W
  dw $2EB2, ZoraJabuArt_Shutter_E
  dw $2F12, ZoraJabuArt_Shutter_E
  dw $2F42, ZoraJabuArt_Shutter_E
  dw $2F5A, ZoraJabuArt_Shutter_E
  dw $2776, ZoraJabuArt_Key_N
  dw $278E, ZoraJabuArt_Key_N
  dw $2A50, ZoraJabuArt_Key_S
  dw $2A68, ZoraJabuArt_Key_S
  dw $2CCA, ZoraJabuArt_Key_W
  dw $2CE2, ZoraJabuArt_Key_W
  dw $2ECA, ZoraJabuArt_Key_E
  dw $2EE2, ZoraJabuArt_Key_E
  dw $27A6, ZoraJabuArt_Passage_N
  dw $2A80, ZoraJabuArt_Passage_S
  dw $27BE, ZoraJabuArt_Shutter_N
  dw $27D6, ZoraJabuArt_Shutter_N
  dw $27EE, ZoraJabuArt_Shutter_N
  dw $2A98, ZoraJabuArt_Shutter_S
  dw $2CFA, ZoraJabuArt_Shutter_W
  dw $2EFA, ZoraJabuArt_Shutter_E
  dw $281E, ZoraJabuArt_Shutter_N
  dw $2AE0, ZoraJabuArt_Shutter_S
  dw $2D2A, ZoraJabuArt_Shutter_W
  dw $2F2A, ZoraJabuArt_Shutter_E
  dw $290E, ZoraJabuArt_Passage_N
  dw $2926, ZoraJabuArt_Passage_N
  dw $2BD0, ZoraJabuArt_Passage_S
  dw $2BE8, ZoraJabuArt_Passage_S
  dw $2E1A, ZoraJabuArt_Passage_W
  dw $301A, ZoraJabuArt_Passage_E
  dw $306A, ZoraJabuArt_Key_N
  dw $3082, ZoraJabuArt_Shutter_N
  dw $30CA, ZoraJabuArt_Key_S
  dw $30E2, ZoraJabuArt_Shutter_S
  dw $312A, ZoraJabuArt_Key_W
  dw $3142, ZoraJabuArt_Shutter_W
  dw $318A, ZoraJabuArt_Key_E
  dw $31A2, ZoraJabuArt_Shutter_E
  dw $FFFF
assert pc() <= $66BB00, "zora_jabu_chambers DFR1 door patterns exceeded $66B500..$66BB00"
pullpc
