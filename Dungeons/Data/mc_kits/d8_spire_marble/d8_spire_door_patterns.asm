; Generated d8_spire_marble 4-tile MC DFR1 patterns & lookup.
; Strictly isolated inside Bank 0x70 ($70F400..$70F9FF).

pushpc
org $70F400 ; @manifest-org-bank=0x70

D8SpireArt_Passage_N:
  dw $FFFF, $289E, $289F, $28A0, $689E, $FFFF
  dw $08A1, $08A2, $08A3, $48A3, $48A2, $48A1
  dw $08A4, $08A5, $FFFF, $FFFF, $48A5, $48A4
  dw $08A6, $08A7, $FFFF, $FFFF, $48A7, $48A6
D8SpireArt_Passage_S:
  dw $88A6, $88A7, $FFFF, $FFFF, $C8A7, $C8A6
  dw $88A4, $88A5, $FFFF, $FFFF, $C8A5, $C8A4
  dw $88A1, $88A2, $88A3, $C8A3, $C8A2, $C8A1
  dw $FFFF, $A89E, $A89F, $A8A0, $E89E, $FFFF
D8SpireArt_Passage_W:
  dw $FFFF, $28A8, $28A9, $28AA
  dw $08AB, $08AC, $08AD, $08AE
  dw $08AF, $08B0, $FFFF, $FFFF
  dw $08B1, $88B0, $FFFF, $FFFF
  dw $88AB, $88AC, $88AD, $88AE
  dw $FFFF, $A8A8, $A8A9, $A8AA
D8SpireArt_Passage_E:
  dw $68AA, $68A9, $68A8, $FFFF
  dw $48AE, $48AD, $48AC, $48AB
  dw $FFFF, $FFFF, $48B0, $48AF
  dw $FFFF, $FFFF, $C8B0, $48B1
  dw $C8AE, $C8AD, $C8AC, $C8AB
  dw $E8AA, $E8A9, $E8A8, $FFFF
D8SpireArt_Shutter_N:
  dw $FFFF, $289E, $289F, $28A0, $689E, $FFFF
  dw $08A1, $08A2, $08A3, $48A3, $48A2, $48A1
  dw $08A4, $08A5, $08B2, $48B2, $48A5, $48A4
  dw $08A6, $08A7, $08B3, $48B3, $48A7, $48A6
D8SpireArt_Shutter_S:
  dw $88A6, $88A7, $88B3, $C8B3, $C8A7, $C8A6
  dw $88A4, $88A5, $88B2, $C8B2, $C8A5, $C8A4
  dw $88A1, $88A2, $88A3, $C8A3, $C8A2, $C8A1
  dw $FFFF, $A89E, $A89F, $A8A0, $E89E, $FFFF
D8SpireArt_Shutter_W:
  dw $FFFF, $28A8, $28A9, $28AA
  dw $08AB, $08AC, $08AD, $08AE
  dw $08AF, $08B0, $08B4, $08B6
  dw $08B1, $88B0, $88B4, $88B6
  dw $88AB, $88AC, $88AD, $88AE
  dw $FFFF, $A8A8, $A8A9, $A8AA
D8SpireArt_Shutter_E:
  dw $68AA, $68A9, $68A8, $FFFF
  dw $48AE, $48AD, $48AC, $48AB
  dw $48B6, $48B4, $48B0, $48AF
  dw $C8B6, $C8B4, $C8B0, $48B1
  dw $C8AE, $C8AD, $C8AC, $C8AB
  dw $E8AA, $E8A9, $E8A8, $FFFF
D8SpireArt_StairUp_N:
  dw $28BA, $289E, $289F, $28A0, $689E, $68BA
  dw $08A1, $08A2, $08A3, $48A3, $48A2, $48A1
  dw $08A4, $08A5, $082E, $082F, $48A5, $48A4
  dw $08A6, $08A7, $083E, $083F, $48A7, $48A6
D8SpireArt_StairDown_N:
  dw $28BA, $289E, $289F, $28A0, $689E, $68BA
  dw $08A1, $08A2, $08A3, $48A3, $48A2, $48A1
  dw $08A4, $08A5, $09EF, $09EF, $48A5, $48A4
  dw $08A6, $08A7, $0819, $081A, $48A7, $48A6
D8SpireArt_Key_N:
  dw $FFFF, $289E, $289F, $28A0, $689E, $FFFF
  dw $08A1, $08A2, $08A3, $48A3, $48A2, $48A1
  dw $08A4, $08A5, $08BB, $48BB, $48A5, $48A4
  dw $08A6, $08A7, $08BC, $48BC, $48A7, $48A6
D8SpireArt_Key_S:
  dw $88A6, $88A7, $88BC, $C8BC, $C8A7, $C8A6
  dw $88A4, $88A5, $88BB, $C8BB, $C8A5, $C8A4
  dw $88A1, $88A2, $88A3, $C8A3, $C8A2, $C8A1
  dw $FFFF, $A89E, $A89F, $A8A0, $E89E, $FFFF
D8SpireArt_Key_W:
  dw $FFFF, $28A8, $28A9, $28AA
  dw $08AB, $08AC, $08AD, $08AE
  dw $08AF, $08B0, $08BD, $08BE
  dw $08B1, $88B0, $88BD, $88BE
  dw $88AB, $88AC, $88AD, $88AE
  dw $FFFF, $A8A8, $A8A9, $A8AA
D8SpireArt_Key_E:
  dw $68AA, $68A9, $68A8, $FFFF
  dw $48AE, $48AD, $48AC, $48AB
  dw $48BE, $48BD, $48B0, $48AF
  dw $C8BE, $C8BD, $C8B0, $48B1
  dw $C8AE, $C8AD, $C8AC, $C8AB
  dw $E8AA, $E8A9, $E8A8, $FFFF
D8SpireArt_Bigkey_N:
  dw $FFFF, $289E, $289F, $28A0, $689E, $FFFF
  dw $08A1, $08A2, $08A3, $48A3, $48A2, $48A1
  dw $08A4, $08A5, $08BF, $48BF, $48A5, $48A4
  dw $08A6, $08A7, $0800, $4800, $48A7, $48A6
D8SpireArt_Bigkey_S:
  dw $88A6, $88A7, $0801, $4801, $C8A7, $C8A6
  dw $88A4, $88A5, $88BF, $C8BF, $C8A5, $C8A4
  dw $88A1, $88A2, $88A3, $C8A3, $C8A2, $C8A1
  dw $FFFF, $A89E, $A89F, $A8A0, $E89E, $FFFF
D8SpireArt_Sealed_N:
  dw $F440, $B444, $F440, $B444, $F440, $B444
  dw $5441, $1445, $0889, $088A, $5441, $1445
  dw $9442, $D446, $088B, $088C, $9442, $D446
  dw $9443, $9443, $9443, $9443, $9443, $9443
D8SpireArt_Sealed_S:
  dw $1443, $1443, $1443, $1443, $1443, $1443
  dw $1442, $5446, $088D, $088E, $1442, $5446
  dw $D441, $9445, $088F, $0890, $D441, $9445
  dw $7440, $3444, $7440, $3444, $7440, $3444
D8SpireArt_Blasted_N:
  dw $F440, $B444, $F440, $B444, $F440, $B444
  dw $5441, $1445, $0891, $0892, $5441, $1445
  dw $9442, $D446, $0893, $0894, $9442, $D446
  dw $9443, $9443, $FFFF, $FFFF, $9443, $9443
D8SpireArt_Blasted_S:
  dw $1443, $1443, $FFFF, $FFFF, $1443, $1443
  dw $1442, $5446, $8893, $8894, $1442, $5446
  dw $D441, $9445, $8891, $8892, $D441, $9445
  dw $7440, $3444, $7440, $3444, $7440, $3444
D8SpireArt_Sealed_W:
  dw $F447, $B448, $7449, $744A
  dw $544B, $144C, $144D, $544A
  dw $D447, $0895, $0896, $544A
  dw $544B, $0897, $0898, $544A
  dw $D447, $9448, $5449, $544A
  dw $744B, $344C, $344D, $744A
D8SpireArt_Sealed_E:
  dw $344A, $3449, $F448, $B447
  dw $144A, $544D, $544C, $144B
  dw $144A, $4896, $4895, $9447
  dw $144A, $4898, $4897, $144B
  dw $144A, $1449, $D448, $9447
  dw $344A, $744D, $744C, $344B
D8SpireArt_Blasted_W:
  dw $F447, $B448, $7449, $744A
  dw $544B, $144C, $144D, $544A
  dw $D447, $0899, $089A, $FFFF
  dw $544B, $089B, $089C, $FFFF
  dw $D447, $9448, $5449, $544A
  dw $744B, $344C, $344D, $744A
D8SpireArt_Blasted_E:
  dw $344A, $3449, $F448, $B447
  dw $144A, $544D, $544C, $144B
  dw $FFFF, $489A, $4899, $9447
  dw $FFFF, $489C, $489B, $144B
  dw $144A, $1449, $D448, $9447
  dw $344A, $744D, $744C, $344B
D8SpireArt_Grandexit_S:
  dw $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF
  dw $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF
  dw $1443, $1443, $0802, $0803, $0804, $4804, $4803, $4802, $1443, $1443
  dw $1442, $5446, $0805, $0806, $0807, $4807, $4806, $4805, $1442, $5446
  dw $D441, $9445, $0809, $080A, $080B, $480B, $480A, $4809, $D441, $9445
  dw $7440, $3444, $280C, $280C, $280E, $680E, $280C, $280C, $7440, $3444
D8SpireDoor_PatternLookup:
  dw $2716, D8SpireArt_Passage_N
  dw $272E, D8SpireArt_Passage_N
  dw $275E, D8SpireArt_Shutter_N
  dw $278E, D8SpireArt_Key_N
  dw $27A6, D8SpireArt_Bigkey_N
  dw $27BE, D8SpireArt_Key_N
  dw $281E, D8SpireArt_Sealed_N
  dw $2836, D8SpireArt_Shutter_N
  dw $284E, D8SpireArt_Shutter_N
  dw $28F6, D8SpireArt_Passage_N
  dw $290E, D8SpireArt_Blasted_N
  dw $29F0, D8SpireArt_Passage_S
  dw $2A08, D8SpireArt_Passage_S
  dw $2A38, D8SpireArt_Shutter_S
  dw $2A68, D8SpireArt_Key_S
  dw $2A80, D8SpireArt_Bigkey_S
  dw $2A98, D8SpireArt_Key_S
  dw $2AE0, D8SpireArt_Sealed_S
  dw $2AF8, D8SpireArt_Shutter_S
  dw $2B10, D8SpireArt_Shutter_S
  dw $2BB8, D8SpireArt_Passage_S
  dw $2BD0, D8SpireArt_Blasted_S
  dw $2C6A, D8SpireArt_Passage_W
  dw $2C82, D8SpireArt_Passage_W
  dw $2CB2, D8SpireArt_Shutter_W
  dw $2CE2, D8SpireArt_Key_W
  dw $2CFA, D8SpireArt_Key_W
  dw $2D2A, D8SpireArt_Sealed_W
  dw $2D42, D8SpireArt_Shutter_W
  dw $2D5A, D8SpireArt_Shutter_W
  dw $2E02, D8SpireArt_Passage_W
  dw $2E1A, D8SpireArt_Blasted_W
  dw $2E6A, D8SpireArt_Passage_E
  dw $2E82, D8SpireArt_Passage_E
  dw $2EB2, D8SpireArt_Shutter_E
  dw $2EE2, D8SpireArt_Key_E
  dw $2EFA, D8SpireArt_Key_E
  dw $2F2A, D8SpireArt_Sealed_E
  dw $2F42, D8SpireArt_Shutter_E
  dw $2F5A, D8SpireArt_Shutter_E
  dw $3002, D8SpireArt_Passage_E
  dw $301A, D8SpireArt_Blasted_E
  dw $306A, D8SpireArt_Key_N
  dw $3082, D8SpireArt_Shutter_N
  dw $30CA, D8SpireArt_Key_S
  dw $30E2, D8SpireArt_Shutter_S
  dw $312A, D8SpireArt_Key_W
  dw $3142, D8SpireArt_Shutter_W
  dw $318A, D8SpireArt_Key_E
  dw $31A2, D8SpireArt_Shutter_E
  dw $FFFF

assert pc() <= $70FA00, "d8_spire_marble DFR1 patterns exceeded $70F400-$70F9FF"
pullpc
