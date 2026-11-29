; hos_timber_a Minish Cap DFR1 door frames & lookup ($45B700..$45BFFF).
pushpc
org $45B700
HosArt_Passage_N:
  dw $9401, $D402, $9403, $D403, $9402, $D401
  dw $9404, $D405, $9406, $9406, $9405, $D404
  dw $9407, $D409, $140A, $140A, $9409, $D407
  dw $940B, $D40C, $140A, $140A, $940D, $D40B
HosArt_Passage_S:
  dw $140B, $540C, $140A, $140A, $140D, $540B
  dw $1407, $5409, $140A, $140A, $1409, $5407
  dw $1404, $5405, $1406, $1406, $1405, $5404
  dw $1401, $5402, $1403, $5403, $1402, $5401
HosArt_Passage_W:
  dw $540E, $540F, $1410, $5411
  dw $D412, $D413, $9414, $D416
  dw $5417, $541B, $140A, $140A
  dw $D417, $541B, $140A, $140A
  dw $5412, $5413, $1414, $541C
  dw $D40E, $D40F, $9410, $D411
HosArt_Passage_E:
  dw $1411, $5410, $140F, $140E
  dw $941C, $D414, $9413, $9412
  dw $140A, $140A, $141B, $1417
  dw $140A, $140A, $141B, $9417
  dw $1416, $5414, $1413, $1412
  dw $9411, $D410, $940F, $940E
HosArt_Key_N:
  dw $9401, $D402, $9403, $D403, $9402, $D401
  dw $9404, $D405, $9406, $9406, $9405, $D404
  dw $9407, $D409, $4C1F, $0C1F, $9409, $D407
  dw $940B, $D40C, $4C20, $0C20, $940D, $D40B
HosArt_Key_S:
  dw $140B, $540C, $CC20, $8C20, $140D, $540B
  dw $1407, $5409, $CC1F, $8C1F, $1409, $5407
  dw $1404, $5405, $1406, $1406, $1405, $5404
  dw $1401, $5402, $1403, $5403, $1402, $5401
HosArt_Key_W:
  dw $540E, $540F, $1410, $5411
  dw $D412, $D413, $9414, $D416
  dw $5417, $541B, $CC23, $8C24
  dw $D417, $541B, $4C23, $0C24
  dw $5412, $5413, $1414, $541C
  dw $D40E, $D40F, $9410, $D411
HosArt_Key_E:
  dw $1411, $5410, $140F, $140E
  dw $941C, $D414, $9413, $9412
  dw $CC24, $8C23, $141B, $1417
  dw $4C24, $0C23, $141B, $9417
  dw $1416, $5414, $1413, $1412
  dw $9411, $D410, $940F, $940E
HosArt_Shutter_N:
  dw $9401, $D402, $9403, $D403, $9402, $D401
  dw $9404, $D405, $9406, $9406, $9405, $D404
  dw $9407, $D409, $0C25, $4C26, $9409, $D407
  dw $940B, $D40C, $0C27, $CC28, $940D, $D40B
HosArt_Shutter_S:
  dw $140B, $540C, $0C25, $4C26, $140D, $540B
  dw $1407, $5409, $0C27, $CC28, $1409, $5407
  dw $1404, $5405, $1406, $1406, $1405, $5404
  dw $1401, $5402, $1403, $5403, $1402, $5401
HosArt_Shutter_W:
  dw $540E, $540F, $1410, $5411
  dw $D412, $D413, $9414, $D416
  dw $5417, $541B, $0C29, $4C2A
  dw $D417, $541B, $0C2B, $0C2C
  dw $5412, $5413, $1414, $541C
  dw $D40E, $D40F, $9410, $D411
HosArt_Shutter_E:
  dw $1411, $5410, $140F, $140E
  dw $941C, $D414, $9413, $9412
  dw $0C29, $4C2A, $141B, $1417
  dw $0C2B, $0C2C, $141B, $9417
  dw $1416, $5414, $1413, $1412
  dw $9411, $D410, $940F, $940E
HosArt_Cracked_N:
  dw $942D, $D430, $942D, $D430, $942D, $D430
  dw $9431, $9432, $9431, $9432, $9431, $9432
  dw $1433, $1434, $1435, $5436, $1433, $1434
  dw $9437, $9438, $9439, $943A, $9437, $9438
HosArt_Cracked_S:
  dw $1437, $1438, $1439, $143A, $1437, $1438
  dw $9433, $9434, $9435, $D436, $9433, $9434
  dw $1431, $1432, $1431, $1432, $1431, $1432
  dw $142D, $5430, $142D, $5430, $142D, $5430
HosArt_Cracked_W:
  dw $D43B, $943C, $543D, $D480
  dw $5481, $5482, $9483, $D484
  dw $D43B, $943C, $D485, $D486
  dw $5481, $5482, $9487, $D488
  dw $D43B, $943C, $543D, $D480
  dw $5481, $5482, $9483, $D484
HosArt_Cracked_E:
  dw $9480, $143D, $D43C, $943B
  dw $9484, $D483, $1482, $1481
  dw $9486, $9485, $D43C, $943B
  dw $9488, $D487, $1482, $1481
  dw $9480, $143D, $D43C, $943B
  dw $9484, $D483, $1482, $1481
HosArt_Grandexit_S:
  dw $140B, $540C, $140A, $140A, $140A, $140A, $140A, $140A, $140D, $540B
  dw $140B, $540C, $140A, $140A, $140A, $140A, $140A, $140A, $140D, $540B
  dw $140B, $540C, $140A, $140A, $140A, $140A, $140A, $140A, $140D, $540B
  dw $1407, $5409, $140A, $140A, $140A, $140A, $140A, $140A, $1409, $5407
  dw $1404, $5405, $1406, $1406, $1406, $1406, $1406, $1406, $1405, $5404
  dw $1401, $5402, $1403, $1403, $1403, $5403, $5403, $5403, $1402, $5401
HosArt_StairUp_N:
  dw $8840, $C841, $8840, $C841, $8840, $C841
  dw $8842, $8843, $8842, $8843, $8842, $8843
  dw $0844, $0845, $082E, $082F, $0844, $0845
  dw $8846, $8847, $083E, $083F, $8846, $8847
HosArt_StairDown_N:
  dw $8840, $C841, $8840, $C841, $8840, $C841
  dw $8842, $8843, $8842, $8843, $8842, $8843
  dw $0844, $0845, $09EF, $09EF, $0844, $0845
  dw $8846, $8847, $0819, $081A, $8846, $8847
HosDoor_PatternLookup:
  dw $2716, HosArt_Passage_N
  dw $272E, HosArt_Passage_N
  dw $2746, HosArt_Passage_N
  dw $2866, HosArt_Passage_N
  dw $28AE, HosArt_Passage_N
  dw $28C6, HosArt_Passage_N
  dw $28F6, HosArt_Passage_N
  dw $309A, HosArt_Passage_N
  dw $29F0, HosArt_Passage_S
  dw $2A08, HosArt_Passage_S
  dw $2A20, HosArt_Passage_S
  dw $2B28, HosArt_Passage_S
  dw $2B70, HosArt_Passage_S
  dw $2B88, HosArt_Passage_S
  dw $2BB8, HosArt_Passage_S
  dw $2C6A, HosArt_Passage_W
  dw $2C82, HosArt_Passage_W
  dw $2C9A, HosArt_Passage_W
  dw $2D72, HosArt_Passage_W
  dw $2DBA, HosArt_Passage_W
  dw $2DD2, HosArt_Passage_W
  dw $2E02, HosArt_Passage_W
  dw $2E32, HosArt_Passage_W
  dw $2E6A, HosArt_Passage_E
  dw $2E82, HosArt_Passage_E
  dw $2E9A, HosArt_Passage_E
  dw $2F72, HosArt_Passage_E
  dw $2FBA, HosArt_Passage_E
  dw $2FD2, HosArt_Passage_E
  dw $3002, HosArt_Passage_E
  dw $275E, HosArt_Shutter_N
  dw $2806, HosArt_Shutter_N
  dw $2836, HosArt_Shutter_N
  dw $284E, HosArt_Shutter_N
  dw $30B2, HosArt_Shutter_N
  dw $2A38, HosArt_Shutter_S
  dw $2AB0, HosArt_Shutter_S
  dw $2AC8, HosArt_Shutter_S
  dw $2AF8, HosArt_Shutter_S
  dw $2B10, HosArt_Shutter_S
  dw $2CB2, HosArt_Shutter_W
  dw $2D12, HosArt_Shutter_W
  dw $2D42, HosArt_Shutter_W
  dw $2D5A, HosArt_Shutter_W
  dw $2EB2, HosArt_Shutter_E
  dw $2F12, HosArt_Shutter_E
  dw $2F42, HosArt_Shutter_E
  dw $2F5A, HosArt_Shutter_E
  dw $2776, HosArt_Key_N
  dw $278E, HosArt_Key_N
  dw $2A50, HosArt_Key_S
  dw $2A68, HosArt_Key_S
  dw $2CCA, HosArt_Key_W
  dw $2CE2, HosArt_Key_W
  dw $2ECA, HosArt_Key_E
  dw $2EE2, HosArt_Key_E
  dw $27A6, HosArt_Passage_N
  dw $2A80, HosArt_Passage_S
  dw $27BE, HosArt_Cracked_N
  dw $27D6, HosArt_Cracked_N
  dw $27EE, HosArt_Cracked_N
  dw $2A98, HosArt_Cracked_S
  dw $2CFA, HosArt_Cracked_W
  dw $2EFA, HosArt_Cracked_E
  dw $281E, HosArt_Cracked_N
  dw $2AE0, HosArt_Cracked_S
  dw $2D2A, HosArt_Cracked_W
  dw $2F2A, HosArt_Cracked_E
  dw $290E, HosArt_Passage_N
  dw $2926, HosArt_Passage_N
  dw $2BD0, HosArt_Passage_S
  dw $2BE8, HosArt_Passage_S
  dw $2E1A, HosArt_Passage_W
  dw $301A, HosArt_Passage_E
  dw $306A, HosArt_Key_N
  dw $3082, HosArt_Shutter_N
  dw $30CA, HosArt_Key_S
  dw $30E2, HosArt_Shutter_S
  dw $312A, HosArt_Key_W
  dw $3142, HosArt_Shutter_W
  dw $318A, HosArt_Key_E
  dw $31A2, HosArt_Shutter_E
  dw $FFFF
assert pc() <= $45BFFF, "hos_timber_a DFR1 door patterns exceeded $45B700..$45BFFF"
pullpc
