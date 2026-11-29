; zora_jabu_chambers Minish Cap DFR1 door frames & lookup ($66B500..$66BB00).
pushpc
org $66B500
ZoraJabuArt_Passage_N:
  dw $08C0, $08C1, $48C2, $08C3, $88C4, $48C0
  dw $88C5, $C8C7, $88CA, $C8CB, $88CC, $C8C5
  dw $88CD, $48CE, $FFFF, $FFFF, $08CF, $C8CD
  dw $08D1, $88D4, $FFFF, $FFFF, $C8D4, $48D1
ZoraJabuArt_Passage_S:
  dw $88D1, $08D4, $7FFF, $7FFF, $48D4, $C8D1
  dw $08CD, $C8CE, $7FFF, $7FFF, $88CF, $48CD
  dw $08C5, $48C7, $08CA, $48CB, $08CC, $48C5
  dw $88C0, $88C1, $C8C2, $88C3, $08C4, $C8C0
ZoraJabuArt_Passage_W:
  dw $08D5, $48D6, $48D7, $08DA
  dw $08DB, $C8DC, $88DD, $48DE
  dw $88DF, $48E0, $FFFF, $FFFF
  dw $08E2, $C8E4, $FFFF, $FFFF
  dw $88E5, $48E6, $08E7, $C8DE
  dw $88D5, $C8D6, $C8D7, $88DA
ZoraJabuArt_Passage_E:
  dw $48DA, $08D7, $08D6, $48D5
  dw $08DE, $C8DD, $88DC, $48DB
  dw $BFFF, $BFFF, $08E0, $C8DF
  dw $BFFF, $BFFF, $88E4, $48E2
  dw $88DE, $48E7, $08E6, $C8E5
  dw $C8DA, $88D7, $88D6, $C8D5
ZoraJabuArt_Key_N:
  dw $08C0, $08C1, $48C2, $08C3, $88C4, $48C0
  dw $88C5, $C8C7, $88CA, $C8CB, $88CC, $C8C5
  dw $88CD, $48CE, $CCE8, $8CE9, $08CF, $C8CD
  dw $08D1, $88D4, $4CEA, $0CF0, $C8D4, $48D1
ZoraJabuArt_Key_S:
  dw $88D1, $08D4, $CCF0, $8CEA, $48D4, $C8D1
  dw $08CD, $C8CE, $4CE9, $0CE8, $88CF, $48CD
  dw $08C5, $48C7, $08CA, $48CB, $08CC, $48C5
  dw $88C0, $88C1, $C8C2, $88C3, $08C4, $C8C0
ZoraJabuArt_Key_W:
  dw $08D5, $48D6, $48D7, $08DA
  dw $08DB, $C8DC, $88DD, $48DE
  dw $88DF, $48E0, $CCF1, $8CF2
  dw $08E2, $C8E4, $4CF3, $0CF4
  dw $88E5, $48E6, $08E7, $C8DE
  dw $88D5, $C8D6, $C8D7, $88DA
ZoraJabuArt_Key_E:
  dw $48DA, $08D7, $08D6, $48D5
  dw $08DE, $C8DD, $88DC, $48DB
  dw $CCF2, $8CF1, $08E0, $C8DF
  dw $4CF4, $0CF3, $88E4, $48E2
  dw $88DE, $48E7, $08E6, $C8E5
  dw $C8DA, $88D7, $88D6, $C8D5
ZoraJabuArt_Shutter_N:
  dw $08C0, $08C1, $48C2, $08C3, $88C4, $48C0
  dw $88C5, $C8C7, $88CA, $C8CB, $88CC, $C8C5
  dw $88CD, $48CE, $0CF5, $0CF6, $08CF, $C8CD
  dw $08D1, $88D4, $8CF7, $8CF8, $C8D4, $48D1
ZoraJabuArt_Shutter_S:
  dw $88D1, $08D4, $0CF5, $0CF6, $48D4, $C8D1
  dw $08CD, $C8CE, $8CF7, $8CF8, $88CF, $48CD
  dw $08C5, $48C7, $08CA, $48CB, $08CC, $48C5
  dw $88C0, $88C1, $C8C2, $88C3, $08C4, $C8C0
ZoraJabuArt_Shutter_W:
  dw $08D5, $48D6, $48D7, $08DA
  dw $08DB, $C8DC, $88DD, $48DE
  dw $88DF, $48E0, $8CF9, $CCFA
  dw $08E2, $C8E4, $8CB5, $CCB6
  dw $88E5, $48E6, $08E7, $C8DE
  dw $88D5, $C8D6, $C8D7, $88DA
ZoraJabuArt_Shutter_E:
  dw $48DA, $08D7, $08D6, $48D5
  dw $08DE, $C8DD, $88DC, $48DB
  dw $8CF9, $CCFA, $08E0, $C8DF
  dw $8CB5, $CCB6, $88E4, $48E2
  dw $88DE, $48E7, $08E6, $C8E5
  dw $C8DA, $88D7, $88D6, $C8D5
ZoraJabuArt_Grandexit_S:
  dw $88D1, $08D4, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $48D4, $C8D1
  dw $88D1, $08D4, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $48D4, $C8D1
  dw $88D1, $08D4, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $48D4, $C8D1
  dw $08CD, $C8CE, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $88CF, $48CD
  dw $08C5, $48C7, $08CA, $08CA, $08CA, $48CB, $48CB, $48CB, $08CC, $48C5
  dw $88C0, $88C1, $C8C2, $C8C2, $C8C2, $88C3, $88C3, $88C3, $08C4, $C8C0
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
