; triforce_sanctuary Minish Cap DFR1 door frames & lookup ($66BB00..$66BFFF).
pushpc
org $66BB00
TriforceArt_Passage_N:
  dw $8880, $8880, $8880, $8880, $8880, $8880
  dw $0881, $0882, $0881, $0882, $0881, $0882
  dw $8883, $C884, $08A6, $08A6, $8883, $C884
  dw $8885, $8885, $08A6, $08A6, $8885, $8885
TriforceArt_Passage_S:
  dw $0885, $0885, $88A6, $88A6, $0885, $0885
  dw $0883, $4884, $88A6, $88A6, $0883, $4884
  dw $8881, $8882, $8881, $8882, $8881, $8882
  dw $0880, $0880, $0880, $0880, $0880, $0880
TriforceArt_Passage_W:
  dw $4886, $889F, $C8A0, $88A1
  dw $4886, $C8A2, $88A3, $C8A4
  dw $4886, $48A5, $08A6, $08A6
  dw $4886, $C8A5, $08A6, $08A6
  dw $4886, $48A2, $08A3, $48A4
  dw $4886, $089F, $48A0, $08A1
TriforceArt_Passage_E:
  dw $C8A1, $88A0, $C89F, $0886
  dw $88A4, $C8A3, $88A2, $0886
  dw $48A6, $48A6, $08A5, $0886
  dw $48A6, $48A6, $88A5, $0886
  dw $08A4, $48A3, $08A2, $0886
  dw $48A1, $08A0, $489F, $0886
TriforceArt_Key_N:
  dw $8880, $8880, $8880, $8880, $8880, $8880
  dw $0881, $0882, $0881, $0882, $0881, $0882
  dw $8883, $C884, $4CB2, $0CB2, $8883, $C884
  dw $8885, $8885, $CCB3, $8CB3, $8885, $8885
TriforceArt_Grandexit_S:
  dw $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF
  dw $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF
  dw $0885, $C8A7, $08A6, $08A6, $08A6, $08A6, $08A6, $08A6, $88A7, $0885
  dw $0883, $48A8, $48A9, $08A6, $08A6, $08A6, $08A6, $08A9, $08A8, $4883
  dw $8881, $48AA, $08AB, $C8AC, $08AD, $48AD, $88AC, $48AB, $08AA, $C881
  dw $0880, $08AE, $08AF, $48B0, $08B1, $48B1, $08B0, $08AF, $48AE, $0880
TriforceArt_StairUp_N:
  dw $8880, $8880, $8880, $8880, $8880, $8880
  dw $0881, $0882, $0881, $0882, $0881, $0882
  dw $8883, $C884, $082E, $082F, $8883, $C884
  dw $8885, $8885, $083E, $083F, $8885, $8885
TriforceArt_StairDown_N:
  dw $8880, $8880, $8880, $8880, $8880, $8880
  dw $0881, $0882, $0881, $0882, $0881, $0882
  dw $8883, $C884, $09EF, $09EF, $8883, $C884
  dw $8885, $8885, $0819, $081A, $8885, $8885
TriforceDoor_PatternLookup:
  dw $2716, TriforceArt_Passage_N
  dw $272E, TriforceArt_Passage_N
  dw $2746, TriforceArt_Passage_N
  dw $2866, TriforceArt_Passage_N
  dw $28AE, TriforceArt_Passage_N
  dw $28C6, TriforceArt_Passage_N
  dw $28F6, TriforceArt_Passage_N
  dw $309A, TriforceArt_Passage_N
  dw $29F0, TriforceArt_Passage_S
  dw $2A08, TriforceArt_Passage_S
  dw $2A20, TriforceArt_Passage_S
  dw $2B28, TriforceArt_Passage_S
  dw $2B70, TriforceArt_Passage_S
  dw $2B88, TriforceArt_Passage_S
  dw $2BB8, TriforceArt_Passage_S
  dw $2C6A, TriforceArt_Passage_W
  dw $2C82, TriforceArt_Passage_W
  dw $2C9A, TriforceArt_Passage_W
  dw $2D72, TriforceArt_Passage_W
  dw $2DBA, TriforceArt_Passage_W
  dw $2DD2, TriforceArt_Passage_W
  dw $2E02, TriforceArt_Passage_W
  dw $2E32, TriforceArt_Passage_W
  dw $2E6A, TriforceArt_Passage_E
  dw $2E82, TriforceArt_Passage_E
  dw $2E9A, TriforceArt_Passage_E
  dw $2F72, TriforceArt_Passage_E
  dw $2FBA, TriforceArt_Passage_E
  dw $2FD2, TriforceArt_Passage_E
  dw $3002, TriforceArt_Passage_E
  dw $275E, TriforceArt_Passage_N
  dw $2806, TriforceArt_Passage_N
  dw $2836, TriforceArt_Passage_N
  dw $284E, TriforceArt_Passage_N
  dw $30B2, TriforceArt_Passage_N
  dw $2A38, TriforceArt_Passage_S
  dw $2AB0, TriforceArt_Passage_S
  dw $2AC8, TriforceArt_Passage_S
  dw $2AF8, TriforceArt_Passage_S
  dw $2B10, TriforceArt_Passage_S
  dw $2CB2, TriforceArt_Passage_W
  dw $2D12, TriforceArt_Passage_W
  dw $2D42, TriforceArt_Passage_W
  dw $2D5A, TriforceArt_Passage_W
  dw $2EB2, TriforceArt_Passage_E
  dw $2F12, TriforceArt_Passage_E
  dw $2F42, TriforceArt_Passage_E
  dw $2F5A, TriforceArt_Passage_E
  dw $2776, TriforceArt_Key_N
  dw $278E, TriforceArt_Key_N
  dw $2A50, TriforceArt_Passage_S
  dw $2A68, TriforceArt_Passage_S
  dw $2CCA, TriforceArt_Passage_W
  dw $2CE2, TriforceArt_Passage_W
  dw $2ECA, TriforceArt_Passage_E
  dw $2EE2, TriforceArt_Passage_E
  dw $27A6, TriforceArt_Passage_N
  dw $2A80, TriforceArt_Passage_S
  dw $27BE, TriforceArt_Passage_N
  dw $27D6, TriforceArt_Passage_N
  dw $27EE, TriforceArt_Passage_N
  dw $2A98, TriforceArt_Passage_S
  dw $2CFA, TriforceArt_Passage_W
  dw $2EFA, TriforceArt_Passage_E
  dw $281E, TriforceArt_Passage_N
  dw $2AE0, TriforceArt_Passage_S
  dw $2D2A, TriforceArt_Passage_W
  dw $2F2A, TriforceArt_Passage_E
  dw $290E, TriforceArt_Passage_N
  dw $2926, TriforceArt_Passage_N
  dw $2BD0, TriforceArt_Passage_S
  dw $2BE8, TriforceArt_Passage_S
  dw $2E1A, TriforceArt_Passage_W
  dw $301A, TriforceArt_Passage_E
  dw $306A, TriforceArt_Key_N
  dw $3082, TriforceArt_Passage_N
  dw $30CA, TriforceArt_Passage_S
  dw $30E2, TriforceArt_Passage_S
  dw $312A, TriforceArt_Passage_W
  dw $3142, TriforceArt_Passage_W
  dw $318A, TriforceArt_Passage_E
  dw $31A2, TriforceArt_Passage_E
  dw $FFFF
assert pc() <= $66BFFF, "triforce_sanctuary DFR1 door patterns exceeded $66BB00..$66BFFF"
pullpc
