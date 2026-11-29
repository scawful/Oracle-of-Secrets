; Generated s3_courage 4-tile MC DFR1 patterns & lookup.
; Strictly isolated inside Bank 0x70 ($70EE00..$70F3FF).

pushpc
org $70EE00 ; @manifest-org-bank=0x70

S3CourageArt_Passage_N:
  dw $2887, $2888, $2889, $2889, $6888, $6887
  dw $088A, $088B, $088C, $088C, $488B, $488A
  dw $088E, $088F, $FFFF, $FFFF, $488F, $488E
  dw $0891, $0892, $FFFF, $FFFF, $0893, $4891
S3CourageArt_Passage_S:
  dw $8891, $8892, $FFFF, $FFFF, $8893, $C891
  dw $888E, $888F, $FFFF, $FFFF, $C88F, $C88E
  dw $888A, $888B, $888C, $888C, $C88B, $C88A
  dw $A887, $A888, $2889, $2889, $E888, $E887
S3CourageArt_Passage_W:
  dw $2894, $2895, $2896, $2897
  dw $0898, $0899, $089A, $089B
  dw $0889, $089C, $FFFF, $FFFF
  dw $0889, $089C, $FFFF, $FFFF
  dw $8898, $8899, $889A, $089E
  dw $A894, $A895, $A896, $A897
S3CourageArt_Passage_E:
  dw $6897, $6896, $6895, $6894
  dw $489B, $489A, $4899, $4898
  dw $FFFF, $FFFF, $489C, $0889
  dw $FFFF, $FFFF, $489C, $0889
  dw $489E, $C89A, $C899, $C898
  dw $E897, $E896, $E895, $E894
S3CourageArt_Key_N:
  dw $2887, $2888, $2889, $2889, $6888, $6887
  dw $088A, $088B, $088C, $088C, $488B, $488A
  dw $088E, $088F, $08A4, $48A4, $488F, $488E
  dw $0891, $0892, $08A5, $48A5, $0893, $4891
S3CourageArt_Key_S:
  dw $8891, $8892, $88A5, $C8A5, $8893, $C891
  dw $888E, $888F, $88A4, $C8A4, $C88F, $C88E
  dw $888A, $888B, $888C, $888C, $C88B, $C88A
  dw $A887, $A888, $2889, $2889, $E888, $E887
S3CourageArt_Key_W:
  dw $2894, $2895, $2896, $2897
  dw $0898, $0899, $089A, $089B
  dw $0889, $089C, $08A6, $08A7
  dw $0889, $089C, $88A6, $88A7
  dw $8898, $8899, $889A, $089E
  dw $A894, $A895, $A896, $A897
S3CourageArt_Key_E:
  dw $6897, $6896, $6895, $6894
  dw $489B, $489A, $4899, $4898
  dw $48A7, $48A6, $489C, $0889
  dw $C8A7, $C8A6, $489C, $0889
  dw $489E, $C89A, $C899, $C898
  dw $E897, $E896, $E895, $E894
S3CourageArt_Bigkey_N:
  dw $2887, $2888, $2889, $2889, $6888, $6887
  dw $088A, $088B, $088C, $088C, $488B, $488A
  dw $088E, $088F, $08A8, $48A8, $488F, $488E
  dw $0891, $0892, $08AA, $48AA, $0893, $4891
S3CourageArt_Bigkey_S:
  dw $8891, $8892, $08AB, $48AB, $8893, $C891
  dw $888E, $888F, $88A8, $C8A8, $C88F, $C88E
  dw $888A, $888B, $888C, $888C, $C88B, $C88A
  dw $A887, $A888, $2889, $2889, $E888, $E887
S3CourageArt_Shutter_N:
  dw $2887, $2888, $2889, $2889, $6888, $6887
  dw $088A, $088B, $088C, $088C, $488B, $488A
  dw $088E, $088F, $089F, $489F, $488F, $488E
  dw $0891, $0892, $08A0, $48A0, $0893, $4891
S3CourageArt_Shutter_S:
  dw $8891, $8892, $88A0, $C8A0, $8893, $C891
  dw $888E, $888F, $889F, $C89F, $C88F, $C88E
  dw $888A, $888B, $888C, $888C, $C88B, $C88A
  dw $A887, $A888, $2889, $2889, $E888, $E887
S3CourageArt_Shutter_W:
  dw $2894, $2895, $2896, $2897
  dw $0898, $0899, $089A, $089B
  dw $0889, $089C, $08A1, $08A3
  dw $0889, $089C, $88A1, $88A3
  dw $8898, $8899, $889A, $089E
  dw $A894, $A895, $A896, $A897
S3CourageArt_Shutter_E:
  dw $6897, $6896, $6895, $6894
  dw $489B, $489A, $4899, $4898
  dw $48A3, $48A1, $489C, $0889
  dw $C8A3, $C8A1, $489C, $0889
  dw $489E, $C89A, $C899, $C898
  dw $E897, $E896, $E895, $E894
S3CourageArt_StairUp_N:
  dw $2887, $2888, $2889, $2889, $6888, $6887
  dw $088A, $088B, $088C, $088C, $488B, $488A
  dw $088E, $088F, $082E, $082F, $488F, $488E
  dw $0891, $0892, $083E, $083F, $0893, $4891
S3CourageArt_StairDown_N:
  dw $2887, $2888, $2889, $2889, $6888, $6887
  dw $088A, $088B, $088C, $088C, $488B, $488A
  dw $088E, $088F, $09EF, $09EF, $488F, $488E
  dw $0891, $0892, $0819, $081A, $0893, $4891
S3CourageArt_Sealed_N:
  dw $34C0, $34C1, $34C0, $34C1, $34C0, $34C1
  dw $14C2, $14C3, $1467, $1468, $14C2, $14C3
  dw $14C4, $14C5, $1469, $146A, $14C4, $14C5
  dw $1452, $1453, $1452, $1453, $1452, $1453
S3CourageArt_Sealed_S:
  dw $1456, $1459, $1456, $1459, $1456, $1459
  dw $14C6, $14C7, $146B, $146D, $14C6, $14C7
  dw $14C9, $14CC, $146E, $146F, $14C9, $14CC
  dw $34CD, $34CE, $34CD, $34CE, $34CD, $34CE
S3CourageArt_Blasted_N:
  dw $34C0, $34C1, $34C0, $34C1, $34C0, $34C1
  dw $14C2, $14C3, $1472, $1473, $14C2, $14C3
  dw $14C4, $14C5, $1474, $1475, $14C4, $14C5
  dw $1452, $1453, $FFFF, $FFFF, $1452, $1453
S3CourageArt_Blasted_S:
  dw $1456, $1459, $FFFF, $FFFF, $1456, $1459
  dw $14C6, $14C7, $1476, $1477, $14C6, $14C7
  dw $14C9, $14CC, $1478, $1479, $14C9, $14CC
  dw $34CD, $34CE, $34CD, $34CE, $34CD, $34CE
S3CourageArt_Sealed_W:
  dw $34CF, $34D1, $34D2, $345A
  dw $14D3, $14D4, $14D5, $145B
  dw $14CF, $147B, $147D, $145A
  dw $14D3, $147E, $0881, $145B
  dw $14CF, $14D1, $14D2, $145A
  dw $34D3, $34D4, $34D5, $345B
S3CourageArt_Sealed_E:
  dw $745A, $74D2, $74D1, $74CF
  dw $545B, $54D5, $54D4, $54D3
  dw $545A, $547D, $547B, $54CF
  dw $545B, $4881, $547E, $54D3
  dw $545A, $54D2, $54D1, $54CF
  dw $745B, $74D5, $74D4, $74D3
S3CourageArt_Blasted_W:
  dw $34CF, $34D1, $34D2, $345A
  dw $14D3, $14D4, $14D5, $145B
  dw $14CF, $0883, $0884, $FFFF
  dw $14D3, $0885, $0886, $FFFF
  dw $14CF, $14D1, $14D2, $145A
  dw $34D3, $34D4, $34D5, $345B
S3CourageArt_Blasted_E:
  dw $745A, $74D2, $74D1, $74CF
  dw $545B, $54D5, $54D4, $54D3
  dw $FFFF, $4884, $4883, $54CF
  dw $FFFF, $4886, $4885, $54D3
  dw $545A, $54D2, $54D1, $54CF
  dw $745B, $74D5, $74D4, $74D3
S3CourageArt_Grandexit_S:
  dw $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF
  dw $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF
  dw $1456, $1459, $08B0, $08B1, $08B3, $48B3, $48B1, $48B0, $1456, $1459
  dw $14C6, $14C7, $08B4, $08B6, $0889, $0889, $48B6, $48B4, $14C6, $14C7
  dw $14C9, $14CC, $08BA, $08BB, $08BC, $08BD, $08BE, $08BF, $14C9, $14CC
  dw $34CD, $34CE, $2800, $2801, $2803, $2805, $2807, $2809, $34CD, $34CE
S3CourageDoor_PatternLookup:
  dw $2716, S3CourageArt_Passage_N
  dw $272E, S3CourageArt_Passage_N
  dw $275E, S3CourageArt_Shutter_N
  dw $278E, S3CourageArt_Key_N
  dw $27A6, S3CourageArt_Bigkey_N
  dw $27BE, S3CourageArt_Key_N
  dw $281E, S3CourageArt_Sealed_N
  dw $2836, S3CourageArt_Shutter_N
  dw $284E, S3CourageArt_Shutter_N
  dw $28F6, S3CourageArt_Passage_N
  dw $290E, S3CourageArt_Blasted_N
  dw $29F0, S3CourageArt_Passage_S
  dw $2A08, S3CourageArt_Passage_S
  dw $2A38, S3CourageArt_Shutter_S
  dw $2A68, S3CourageArt_Key_S
  dw $2A80, S3CourageArt_Bigkey_S
  dw $2A98, S3CourageArt_Key_S
  dw $2AE0, S3CourageArt_Sealed_S
  dw $2AF8, S3CourageArt_Shutter_S
  dw $2B10, S3CourageArt_Shutter_S
  dw $2BB8, S3CourageArt_Passage_S
  dw $2BD0, S3CourageArt_Blasted_S
  dw $2C6A, S3CourageArt_Passage_W
  dw $2C82, S3CourageArt_Passage_W
  dw $2CB2, S3CourageArt_Shutter_W
  dw $2CE2, S3CourageArt_Key_W
  dw $2CFA, S3CourageArt_Key_W
  dw $2D2A, S3CourageArt_Sealed_W
  dw $2D42, S3CourageArt_Shutter_W
  dw $2D5A, S3CourageArt_Shutter_W
  dw $2E02, S3CourageArt_Passage_W
  dw $2E1A, S3CourageArt_Blasted_W
  dw $2E6A, S3CourageArt_Passage_E
  dw $2E82, S3CourageArt_Passage_E
  dw $2EB2, S3CourageArt_Shutter_E
  dw $2EE2, S3CourageArt_Key_E
  dw $2EFA, S3CourageArt_Key_E
  dw $2F2A, S3CourageArt_Sealed_E
  dw $2F42, S3CourageArt_Shutter_E
  dw $2F5A, S3CourageArt_Shutter_E
  dw $3002, S3CourageArt_Passage_E
  dw $301A, S3CourageArt_Blasted_E
  dw $306A, S3CourageArt_Key_N
  dw $3082, S3CourageArt_Shutter_N
  dw $30CA, S3CourageArt_Key_S
  dw $30E2, S3CourageArt_Shutter_S
  dw $312A, S3CourageArt_Key_W
  dw $3142, S3CourageArt_Shutter_W
  dw $318A, S3CourageArt_Key_E
  dw $31A2, S3CourageArt_Shutter_E
  dw $FFFF

assert pc() <= $70F400, "s3_courage DFR1 patterns exceeded $70EE00-$70F3FF"
pullpc
