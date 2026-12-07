; Generated d8_aether_sandstone 4-tile MC DFR1 patterns & lookup.
; Strictly isolated inside Bank 0x58 ($58D800..$58DFFF), clearing King Dodongo Bank $70 overlap.

pushpc
org $58D800 ; @manifest-org-bank=0x58

WindTribeArt_Passage_N:
  dw $FFFF, $28A7, $28A8, $28A8, $68A7, $FFFF
  dw $08A9, $08AA, $08AB, $08AB, $48AA, $48A9
  dw $08AC, $08AD, $FFFF, $FFFF, $48AD, $48AC
  dw $08AE, $08AF, $FFFF, $FFFF, $08B0, $48AE
WindTribeArt_Passage_S:
  dw $88AE, $88AF, $FFFF, $FFFF, $88B0, $C8AE
  dw $88AC, $88AD, $FFFF, $FFFF, $C8AD, $C8AC
  dw $88A9, $88AA, $88AB, $88AB, $C8AA, $C8A9
  dw $FFFF, $A8A7, $28A8, $28A8, $E8A7, $FFFF
WindTribeArt_Passage_W:
  dw $FFFF, $28B1, $28B2, $28B3
  dw $08B4, $08B5, $08B6, $08B7
  dw $08A8, $08B8, $FFFF, $FFFF
  dw $08A8, $08B8, $FFFF, $FFFF
  dw $88B4, $88B5, $88B6, $08B9
  dw $FFFF, $A8B1, $A8B2, $A8B3
WindTribeArt_Passage_E:
  dw $68B3, $68B2, $68B1, $FFFF
  dw $48B7, $48B6, $48B5, $48B4
  dw $FFFF, $FFFF, $48B8, $08A8
  dw $FFFF, $FFFF, $48B8, $08A8
  dw $48B9, $C8B6, $C8B5, $C8B4
  dw $E8B3, $E8B2, $E8B1, $FFFF
WindTribeArt_Shutter_N:
  dw $FFFF, $28A7, $28A8, $28A8, $68A7, $FFFF
  dw $08A9, $08AA, $08AB, $08AB, $48AA, $48A9
  dw $08AC, $08AD, $08BA, $48BA, $48AD, $48AC
  dw $08AE, $08AF, $08BB, $48BB, $08B0, $48AE
WindTribeArt_Shutter_S:
  dw $88AE, $88AF, $88BB, $C8BB, $88B0, $C8AE
  dw $88AC, $88AD, $88BA, $C8BA, $C8AD, $C8AC
  dw $88A9, $88AA, $88AB, $88AB, $C8AA, $C8A9
  dw $FFFF, $A8A7, $28A8, $28A8, $E8A7, $FFFF
WindTribeArt_Shutter_W:
  dw $FFFF, $28B1, $28B2, $28B3
  dw $08B4, $08B5, $08B6, $08B7
  dw $08A8, $08B8, $08BC, $08BD
  dw $08A8, $08B8, $88BC, $88BD
  dw $88B4, $88B5, $88B6, $08B9
  dw $FFFF, $A8B1, $A8B2, $A8B3
WindTribeArt_Shutter_E:
  dw $68B3, $68B2, $68B1, $FFFF
  dw $48B7, $48B6, $48B5, $48B4
  dw $48BD, $48BC, $48B8, $08A8
  dw $C8BD, $C8BC, $48B8, $08A8
  dw $48B9, $C8B6, $C8B5, $C8B4
  dw $E8B3, $E8B2, $E8B1, $FFFF
WindTribeArt_StairUp_N:
  dw $28BE, $28A7, $28A8, $28A8, $68A7, $68BE
  dw $08A9, $08AA, $08AB, $08AB, $48AA, $48A9
  dw $08AC, $08AD, $082E, $082F, $48AD, $48AC
  dw $08AE, $08AF, $083E, $083F, $08B0, $48AE
WindTribeArt_StairDown_N:
  dw $28BE, $28A7, $28A8, $28A8, $68A7, $68BE
  dw $08A9, $08AA, $08AB, $08AB, $48AA, $48A9
  dw $08AC, $08AD, $09EF, $09EF, $48AD, $48AC
  dw $08AE, $08AF, $0819, $081A, $08B0, $48AE
WindTribeArt_Key_N:
  dw $FFFF, $28A7, $28A8, $28A8, $68A7, $FFFF
  dw $08A9, $08AA, $08AB, $08AB, $48AA, $48A9
  dw $08AC, $08AD, $08BF, $48BF, $48AD, $48AC
  dw $08AE, $08AF, $0800, $4800, $08B0, $48AE
WindTribeArt_Key_S:
  dw $88AE, $88AF, $8800, $C800, $88B0, $C8AE
  dw $88AC, $88AD, $88BF, $C8BF, $C8AD, $C8AC
  dw $88A9, $88AA, $88AB, $88AB, $C8AA, $C8A9
  dw $FFFF, $A8A7, $28A8, $28A8, $E8A7, $FFFF
WindTribeArt_Key_W:
  dw $FFFF, $28B1, $28B2, $28B3
  dw $08B4, $08B5, $08B6, $08B7
  dw $08A8, $08B8, $0801, $0802
  dw $08A8, $08B8, $8801, $8802
  dw $88B4, $88B5, $88B6, $08B9
  dw $FFFF, $A8B1, $A8B2, $A8B3
WindTribeArt_Key_E:
  dw $68B3, $68B2, $68B1, $FFFF
  dw $48B7, $48B6, $48B5, $48B4
  dw $4802, $4801, $48B8, $08A8
  dw $C802, $C801, $48B8, $08A8
  dw $48B9, $C8B6, $C8B5, $C8B4
  dw $E8B3, $E8B2, $E8B1, $FFFF
WindTribeArt_Bigkey_N:
  dw $FFFF, $28A7, $28A8, $28A8, $68A7, $FFFF
  dw $08A9, $08AA, $08AB, $08AB, $48AA, $48A9
  dw $08AC, $08AD, $0803, $4803, $48AD, $48AC
  dw $08AE, $08AF, $0804, $4804, $08B0, $48AE
WindTribeArt_Bigkey_S:
  dw $88AE, $88AF, $0805, $4805, $88B0, $C8AE
  dw $88AC, $88AD, $8803, $C803, $C8AD, $C8AC
  dw $88A9, $88AA, $88AB, $88AB, $C8AA, $C8A9
  dw $FFFF, $A8A7, $28A8, $28A8, $E8A7, $FFFF
WindTribeArt_Sealed_N:
  dw $3440, $3441, $3440, $3441, $3440, $3441
  dw $1448, $1449, $148F, $1490, $1448, $1449
  dw $1450, $1451, $1491, $1492, $1450, $1451
  dw $1454, $1455, $1454, $1455, $1454, $1455
WindTribeArt_Sealed_S:
  dw $1442, $1443, $1442, $1443, $1442, $1443
  dw $144A, $144B, $1493, $1494, $144A, $144B
  dw $1452, $1453, $1495, $1496, $1452, $1453
  dw $3456, $3457, $3456, $3457, $3456, $3457
WindTribeArt_Blasted_N:
  dw $3440, $3441, $3440, $3441, $3440, $3441
  dw $1448, $1449, $1497, $1498, $1448, $1449
  dw $1450, $1451, $1499, $149A, $1450, $1451
  dw $1454, $1455, $FFFF, $FFFF, $1454, $1455
WindTribeArt_Blasted_S:
  dw $1442, $1443, $FFFF, $FFFF, $1442, $1443
  dw $144A, $144B, $149B, $149C, $144A, $144B
  dw $1452, $1453, $149D, $149E, $1452, $1453
  dw $3456, $3457, $3456, $3457, $3456, $3457
WindTribeArt_Sealed_W:
  dw $3444, $3445, $3446, $3447
  dw $144C, $144D, $144E, $144F
  dw $1444, $149F, $14A0, $1447
  dw $144C, $14A1, $14A2, $144F
  dw $1444, $1445, $1446, $1447
  dw $344C, $344D, $344E, $344F
WindTribeArt_Sealed_E:
  dw $7447, $7446, $7445, $7444
  dw $544F, $544E, $544D, $544C
  dw $5447, $54A0, $549F, $5444
  dw $544F, $54A2, $54A1, $544C
  dw $5447, $5446, $5445, $5444
  dw $744F, $744E, $744D, $744C
WindTribeArt_Blasted_W:
  dw $3444, $3445, $3446, $3447
  dw $144C, $144D, $144E, $144F
  dw $1444, $14A3, $14A4, $FFFF
  dw $144C, $14A5, $14A6, $FFFF
  dw $1444, $1445, $1446, $1447
  dw $344C, $344D, $344E, $344F
WindTribeArt_Blasted_E:
  dw $7447, $7446, $7445, $7444
  dw $544F, $544E, $544D, $544C
  dw $FFFF, $54A4, $54A3, $5444
  dw $FFFF, $54A6, $54A5, $544C
  dw $5447, $5446, $5445, $5444
  dw $744F, $744E, $744D, $744C
WindTribeDoor_PatternLookup:
  dw $2716, WindTribeArt_Passage_N
  dw $272E, WindTribeArt_Passage_N
  dw $275E, WindTribeArt_Shutter_N
  dw $278E, WindTribeArt_Key_N
  dw $27A6, WindTribeArt_Bigkey_N
  dw $27BE, WindTribeArt_Key_N
  dw $281E, WindTribeArt_Sealed_N
  dw $2836, WindTribeArt_Shutter_N
  dw $284E, WindTribeArt_Shutter_N
  dw $28F6, WindTribeArt_Passage_N
  dw $290E, WindTribeArt_Blasted_N
  dw $29F0, WindTribeArt_Passage_S
  dw $2A08, WindTribeArt_Passage_S
  dw $2A38, WindTribeArt_Shutter_S
  dw $2A68, WindTribeArt_Key_S
  dw $2A80, WindTribeArt_Bigkey_S
  dw $2A98, WindTribeArt_Key_S
  dw $2AE0, WindTribeArt_Sealed_S
  dw $2AF8, WindTribeArt_Shutter_S
  dw $2B10, WindTribeArt_Shutter_S
  dw $2BB8, WindTribeArt_Passage_S
  dw $2BD0, WindTribeArt_Blasted_S
  dw $2C6A, WindTribeArt_Passage_W
  dw $2C82, WindTribeArt_Passage_W
  dw $2CB2, WindTribeArt_Shutter_W
  dw $2CE2, WindTribeArt_Key_W
  dw $2CFA, WindTribeArt_Key_W
  dw $2D2A, WindTribeArt_Sealed_W
  dw $2D42, WindTribeArt_Shutter_W
  dw $2D5A, WindTribeArt_Shutter_W
  dw $2E02, WindTribeArt_Passage_W
  dw $2E1A, WindTribeArt_Blasted_W
  dw $2E6A, WindTribeArt_Passage_E
  dw $2E82, WindTribeArt_Passage_E
  dw $2EB2, WindTribeArt_Shutter_E
  dw $2EE2, WindTribeArt_Key_E
  dw $2EFA, WindTribeArt_Key_E
  dw $2F2A, WindTribeArt_Sealed_E
  dw $2F42, WindTribeArt_Shutter_E
  dw $2F5A, WindTribeArt_Shutter_E
  dw $3002, WindTribeArt_Passage_E
  dw $301A, WindTribeArt_Blasted_E
  dw $306A, WindTribeArt_Key_N
  dw $3082, WindTribeArt_Shutter_N
  dw $30CA, WindTribeArt_Key_S
  dw $30E2, WindTribeArt_Shutter_S
  dw $312A, WindTribeArt_Key_W
  dw $3142, WindTribeArt_Shutter_W
  dw $318A, WindTribeArt_Key_E
  dw $31A2, WindTribeArt_Shutter_E
  dw $FFFF

assert pc() <= $58E000, "d8_aether_sandstone DFR1 patterns exceeded $58D800-$58DFFF"
pullpc
