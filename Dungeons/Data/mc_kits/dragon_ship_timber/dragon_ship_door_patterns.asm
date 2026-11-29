; Generated dragon_ship_timber 4-tile MC DFR1 patterns & lookup.
; Strictly isolated inside Bank 0x71 ($71D600..$71DFFF).

pushpc
org $71D600 ; @manifest-org-bank=0x71

DragonShipArt_Passage_N:
  dw $2881, $2883, $2884, $2885, $2886, $2887
  dw $0888, $0889, $088A, $088B, $088C, $088E
  dw $0891, $0892, $FFFF, $FFFF, $0893, $4891
  dw $0894, $0895, $FFFF, $FFFF, $0896, $4894
DragonShipArt_Passage_S:
  dw $8894, $C896, $FFFF, $FFFF, $C895, $C894
  dw $8891, $C893, $FFFF, $FFFF, $C892, $C891
  dw $C88E, $C88C, $C88B, $C88A, $C889, $C888
  dw $E887, $E886, $E885, $E884, $E883, $E881
DragonShipArt_Passage_W:
  dw $2897, $2898, $2899, $289A
  dw $089B, $089C, $089E, $089F
  dw $08A0, $08A1, $FFFF, $FFFF
  dw $08A3, $08A4, $FFFF, $FFFF
  dw $08A5, $08A6, $08A7, $08A8
  dw $28AA, $28AB, $A899, $A89A
DragonShipArt_Passage_E:
  dw $689A, $6899, $6898, $6897
  dw $489F, $489E, $489C, $489B
  dw $FFFF, $FFFF, $48A1, $48A0
  dw $FFFF, $FFFF, $48A4, $48A3
  dw $48A8, $48A7, $48A6, $48A5
  dw $E89A, $E899, $68AB, $68AA
DragonShipArt_Shutter_N:
  dw $2881, $2883, $2884, $2885, $2886, $2887
  dw $0888, $0889, $088A, $088B, $088C, $088E
  dw $0891, $0892, $08AD, $08AF, $0893, $4891
  dw $0894, $0895, $08B0, $08B1, $0896, $4894
DragonShipArt_Shutter_S:
  dw $8894, $C896, $C8B1, $C8B0, $C895, $C894
  dw $8891, $C893, $C8AF, $C8AD, $C892, $C891
  dw $C88E, $C88C, $C88B, $C88A, $C889, $C888
  dw $E887, $E886, $E885, $E884, $E883, $E881
DragonShipArt_Shutter_W:
  dw $2897, $2898, $2899, $289A
  dw $089B, $089C, $089E, $089F
  dw $08A0, $08A1, $08B3, $08B4
  dw $08A3, $08A4, $08BA, $08BB
  dw $08A5, $08A6, $08A7, $08A8
  dw $28AA, $28AB, $A899, $A89A
DragonShipArt_Shutter_E:
  dw $689A, $6899, $6898, $6897
  dw $489F, $489E, $489C, $489B
  dw $48B4, $48B3, $48A1, $48A0
  dw $48BB, $48BA, $48A4, $48A3
  dw $48A8, $48A7, $48A6, $48A5
  dw $E89A, $E899, $68AB, $68AA
DragonShipArt_StairUp_N:
  dw $2881, $2883, $2884, $2885, $2886, $2887
  dw $0888, $0889, $088A, $088B, $088C, $088E
  dw $0891, $0892, $082E, $082F, $0893, $4891
  dw $0894, $0895, $083E, $083F, $0896, $4894
DragonShipArt_StairDown_N:
  dw $2881, $2883, $2884, $2885, $2886, $2887
  dw $0888, $0889, $088A, $088B, $088C, $088E
  dw $0891, $0892, $09EF, $09EF, $0893, $4891
  dw $0894, $0895, $0819, $081A, $0896, $4894
DragonShipArt_Key_N:
  dw $2881, $2883, $2884, $2885, $2886, $2887
  dw $0888, $0889, $088A, $088B, $088C, $088E
  dw $0891, $0892, $081D, $081E, $0893, $4891
  dw $0894, $0895, $081F, $0820, $0896, $4894
DragonShipArt_Key_S:
  dw $8894, $C896, $C820, $C81F, $C895, $C894
  dw $8891, $C893, $C81E, $C81D, $C892, $C891
  dw $C88E, $C88C, $C88B, $C88A, $C889, $C888
  dw $E887, $E886, $E885, $E884, $E883, $E881
DragonShipArt_Key_W:
  dw $2897, $2898, $2899, $289A
  dw $089B, $089C, $089E, $089F
  dw $08A0, $08A1, $0821, $0822
  dw $08A3, $08A4, $0823, $0824
  dw $08A5, $08A6, $08A7, $08A8
  dw $28AA, $28AB, $A899, $A89A
DragonShipArt_Key_E:
  dw $689A, $6899, $6898, $6897
  dw $489F, $489E, $489C, $489B
  dw $4822, $4821, $48A1, $48A0
  dw $4824, $4823, $48A4, $48A3
  dw $48A8, $48A7, $48A6, $48A5
  dw $E89A, $E899, $68AB, $68AA
DragonShipArt_Bigkey_N:
  dw $2881, $2883, $2884, $2885, $2886, $2887
  dw $0888, $0889, $088A, $088B, $088C, $088E
  dw $0891, $0892, $0825, $4825, $0893, $4891
  dw $0894, $0895, $0826, $4826, $0896, $4894
DragonShipArt_Bigkey_S:
  dw $8894, $C896, $0827, $0828, $C895, $C894
  dw $8891, $C893, $8825, $C825, $C892, $C891
  dw $C88E, $C88C, $C88B, $C88A, $C889, $C888
  dw $E887, $E886, $E885, $E884, $E883, $E881
DragonShipArt_Sealed_N:
  dw $34C0, $34C1, $34C0, $34C1, $34C0, $34C1
  dw $14C3, $14C4, $1467, $146F, $14C3, $14C4
  dw $14C5, $14C7, $1470, $1471, $14C5, $14C7
  dw $1454, $1456, $1454, $1456, $1454, $1456
DragonShipArt_Sealed_S:
  dw $1457, $1458, $1457, $1458, $1457, $1458
  dw $14CA, $14CB, $1472, $1473, $14CA, $14CB
  dw $14CC, $14CD, $1474, $1475, $14CC, $14CD
  dw $34CE, $34CF, $34CE, $34CF, $34CE, $34CF
DragonShipArt_Blasted_N:
  dw $34C0, $34C1, $34C0, $34C1, $34C0, $34C1
  dw $14C3, $14C4, $1476, $1477, $14C3, $14C4
  dw $14C5, $14C7, $1478, $1479, $14C5, $14C7
  dw $1454, $1456, $FFFF, $FFFF, $1454, $1456
DragonShipArt_Blasted_S:
  dw $1457, $1458, $FFFF, $FFFF, $1457, $1458
  dw $14CA, $14CB, $08BC, $08BD, $14CA, $14CB
  dw $14CC, $14CD, $08BE, $08BF, $14CC, $14CD
  dw $34CE, $34CF, $34CE, $34CF, $34CE, $34CF
DragonShipArt_Sealed_W:
  dw $34D1, $34D2, $34D3, $3459
  dw $14D4, $14D5, $14D6, $145A
  dw $14D1, $0801, $080B, $1459
  dw $14D4, $080F, $0811, $145A
  dw $14D1, $14D2, $14D3, $1459
  dw $34D4, $34D5, $34D6, $345A
DragonShipArt_Sealed_E:
  dw $7459, $74D3, $74D2, $74D1
  dw $545A, $54D6, $54D5, $54D4
  dw $5459, $480B, $4801, $54D1
  dw $545A, $4811, $480F, $54D4
  dw $5459, $54D3, $54D2, $54D1
  dw $745A, $74D6, $74D5, $74D4
DragonShipArt_Blasted_W:
  dw $34D1, $34D2, $34D3, $3459
  dw $14D4, $14D5, $14D6, $145A
  dw $14D1, $0812, $0814, $FFFF
  dw $14D4, $081B, $081C, $FFFF
  dw $14D1, $14D2, $14D3, $1459
  dw $34D4, $34D5, $34D6, $345A
DragonShipArt_Blasted_E:
  dw $7459, $74D3, $74D2, $74D1
  dw $545A, $54D6, $54D5, $54D4
  dw $FFFF, $4814, $4812, $54D1
  dw $FFFF, $481C, $481B, $54D4
  dw $5459, $54D3, $54D2, $54D1
  dw $745A, $74D6, $74D5, $74D4
DragonShipArt_Grandexit_S:
  dw $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF
  dw $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF
  dw $1457, $1458, $8894, $082B, $082D, $082D, $482B, $C894, $1457, $1458
  dw $14CA, $14CB, $0831, $0832, $082D, $082D, $0833, $4831, $14CA, $14CB
  dw $14CC, $14CD, $C88E, $C88C, $C88B, $C88A, $0834, $C888, $14CC, $14CD
  dw $34CE, $34CF, $E887, $E886, $E885, $E884, $E883, $E881, $34CE, $34CF
DragonShipDoor_PatternLookup:
  dw $2716, DragonShipArt_Passage_N
  dw $272E, DragonShipArt_Passage_N
  dw $275E, DragonShipArt_Shutter_N
  dw $278E, DragonShipArt_Key_N
  dw $27A6, DragonShipArt_Bigkey_N
  dw $27BE, DragonShipArt_Key_N
  dw $281E, DragonShipArt_Sealed_N
  dw $2836, DragonShipArt_Shutter_N
  dw $284E, DragonShipArt_Shutter_N
  dw $28F6, DragonShipArt_Passage_N
  dw $290E, DragonShipArt_Blasted_N
  dw $29F0, DragonShipArt_Passage_S
  dw $2A08, DragonShipArt_Passage_S
  dw $2A38, DragonShipArt_Shutter_S
  dw $2A68, DragonShipArt_Key_S
  dw $2A80, DragonShipArt_Bigkey_S
  dw $2A98, DragonShipArt_Key_S
  dw $2AE0, DragonShipArt_Sealed_S
  dw $2AF8, DragonShipArt_Shutter_S
  dw $2B10, DragonShipArt_Shutter_S
  dw $2BB8, DragonShipArt_Passage_S
  dw $2BD0, DragonShipArt_Blasted_S
  dw $2C6A, DragonShipArt_Passage_W
  dw $2C82, DragonShipArt_Passage_W
  dw $2CB2, DragonShipArt_Shutter_W
  dw $2CE2, DragonShipArt_Key_W
  dw $2CFA, DragonShipArt_Key_W
  dw $2D2A, DragonShipArt_Sealed_W
  dw $2D42, DragonShipArt_Shutter_W
  dw $2D5A, DragonShipArt_Shutter_W
  dw $2E02, DragonShipArt_Passage_W
  dw $2E1A, DragonShipArt_Blasted_W
  dw $2E6A, DragonShipArt_Passage_E
  dw $2E82, DragonShipArt_Passage_E
  dw $2EB2, DragonShipArt_Shutter_E
  dw $2EE2, DragonShipArt_Key_E
  dw $2EFA, DragonShipArt_Key_E
  dw $2F2A, DragonShipArt_Sealed_E
  dw $2F42, DragonShipArt_Shutter_E
  dw $2F5A, DragonShipArt_Shutter_E
  dw $3002, DragonShipArt_Passage_E
  dw $301A, DragonShipArt_Blasted_E
  dw $306A, DragonShipArt_Key_N
  dw $3082, DragonShipArt_Shutter_N
  dw $30CA, DragonShipArt_Key_S
  dw $30E2, DragonShipArt_Shutter_S
  dw $312A, DragonShipArt_Key_W
  dw $3142, DragonShipArt_Shutter_W
  dw $318A, DragonShipArt_Key_E
  dw $31A2, DragonShipArt_Shutter_E
  dw $FFFF

assert pc() <= $71E000, "dragon_ship_timber DFR1 patterns exceeded $71D600-$71DFFF"
pullpc
