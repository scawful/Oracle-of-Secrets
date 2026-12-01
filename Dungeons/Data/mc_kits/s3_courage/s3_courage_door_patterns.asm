; Generated s3_courage 4-tile MC DFR1 patterns & lookup.
; Strictly isolated inside Bank 0x63 ($63B800..$63BDFF).

pushpc
org $63B800 ; @manifest-org-bank=0x63

S3CourageArt_Passage_N:
  dw $287E, $287F, $2880, $2880, $687F, $687E
  dw $0881, $0882, $0883, $0883, $4882, $4881
  dw $0884, $0885, $FFFF, $FFFF, $4885, $4884
  dw $0886, $0887, $FFFF, $FFFF, $0888, $4886
S3CourageArt_Passage_S:
  dw $8886, $8887, $FFFF, $FFFF, $8888, $C886
  dw $8884, $8885, $FFFF, $FFFF, $C885, $C884
  dw $8881, $8882, $8883, $8883, $C882, $C881
  dw $A87E, $A87F, $2880, $2880, $E87F, $E87E
S3CourageArt_Passage_W:
  dw $2889, $288A, $288B, $288C
  dw $088D, $088E, $088F, $0891
  dw $0880, $0892, $FFFF, $FFFF
  dw $0880, $0892, $FFFF, $FFFF
  dw $888D, $888E, $888F, $0893
  dw $A889, $A88A, $A88B, $A88C
S3CourageArt_Passage_E:
  dw $688C, $688B, $688A, $6889
  dw $4891, $488F, $488E, $488D
  dw $FFFF, $FFFF, $4892, $0880
  dw $FFFF, $FFFF, $4892, $0880
  dw $4893, $C88F, $C88E, $C88D
  dw $E88C, $E88B, $E88A, $E889
S3CourageArt_Key_N:
  dw $287E, $287F, $2880, $2880, $687F, $687E
  dw $0881, $0882, $0883, $0883, $4882, $4881
  dw $0884, $0885, $0898, $4898, $4885, $4884
  dw $0886, $0887, $0899, $4899, $0888, $4886
S3CourageArt_Key_S:
  dw $8886, $8887, $8899, $C899, $8888, $C886
  dw $8884, $8885, $8898, $C898, $C885, $C884
  dw $8881, $8882, $8883, $8883, $C882, $C881
  dw $A87E, $A87F, $2880, $2880, $E87F, $E87E
S3CourageArt_Key_W:
  dw $2889, $288A, $288B, $288C
  dw $088D, $088E, $088F, $0891
  dw $0880, $0892, $089A, $089B
  dw $0880, $0892, $889A, $889B
  dw $888D, $888E, $888F, $0893
  dw $A889, $A88A, $A88B, $A88C
S3CourageArt_Key_E:
  dw $688C, $688B, $688A, $6889
  dw $4891, $488F, $488E, $488D
  dw $489B, $489A, $4892, $0880
  dw $C89B, $C89A, $4892, $0880
  dw $4893, $C88F, $C88E, $C88D
  dw $E88C, $E88B, $E88A, $E889
S3CourageArt_Bigkey_N:
  dw $287E, $287F, $2880, $2880, $687F, $687E
  dw $0881, $0882, $0883, $0883, $4882, $4881
  dw $0884, $0885, $089C, $489C, $4885, $4884
  dw $0886, $0887, $089E, $489E, $0888, $4886
S3CourageArt_Bigkey_S:
  dw $8886, $8887, $089F, $489F, $8888, $C886
  dw $8884, $8885, $889C, $C89C, $C885, $C884
  dw $8881, $8882, $8883, $8883, $C882, $C881
  dw $A87E, $A87F, $2880, $2880, $E87F, $E87E
S3CourageArt_Shutter_N:
  dw $287E, $287F, $2880, $2880, $687F, $687E
  dw $0881, $0882, $0883, $0883, $4882, $4881
  dw $0884, $0885, $0894, $4894, $4885, $4884
  dw $0886, $0887, $0895, $4895, $0888, $4886
S3CourageArt_Shutter_S:
  dw $8886, $8887, $8895, $C895, $8888, $C886
  dw $8884, $8885, $8894, $C894, $C885, $C884
  dw $8881, $8882, $8883, $8883, $C882, $C881
  dw $A87E, $A87F, $2880, $2880, $E87F, $E87E
S3CourageArt_Shutter_W:
  dw $2889, $288A, $288B, $288C
  dw $088D, $088E, $088F, $0891
  dw $0880, $0892, $0896, $0897
  dw $0880, $0892, $8896, $8897
  dw $888D, $888E, $888F, $0893
  dw $A889, $A88A, $A88B, $A88C
S3CourageArt_Shutter_E:
  dw $688C, $688B, $688A, $6889
  dw $4891, $488F, $488E, $488D
  dw $4897, $4896, $4892, $0880
  dw $C897, $C896, $4892, $0880
  dw $4893, $C88F, $C88E, $C88D
  dw $E88C, $E88B, $E88A, $E889
S3CourageArt_StairUp_N:
  dw $287E, $287F, $2880, $2880, $687F, $687E
  dw $0881, $0882, $0883, $0883, $4882, $4881
  dw $0884, $0885, $082E, $082F, $4885, $4884
  dw $0886, $0887, $083E, $083F, $0888, $4886
S3CourageArt_StairDown_N:
  dw $287E, $287F, $2880, $2880, $687F, $687E
  dw $0881, $0882, $0883, $0883, $4882, $4881
  dw $0884, $0885, $09EF, $09EF, $4885, $4884
  dw $0886, $0887, $0819, $081A, $0888, $4886
S3CourageArt_Sealed_N:
  dw $34C0, $34C1, $34C0, $34C1, $34C0, $34C1
  dw $14C2, $14C3, $1464, $1465, $14C2, $14C3
  dw $14C4, $14C5, $1466, $1467, $14C4, $14C5
  dw $1450, $1451, $1450, $1451, $1450, $1451
S3CourageArt_Sealed_S:
  dw $1452, $1453, $1452, $1453, $1452, $1453
  dw $14C6, $14C7, $1468, $1469, $14C6, $14C7
  dw $14C8, $14C9, $146A, $146B, $14C8, $14C9
  dw $34CC, $34CD, $34CC, $34CD, $34CC, $34CD
S3CourageArt_Blasted_N:
  dw $34C0, $34C1, $34C0, $34C1, $34C0, $34C1
  dw $14C2, $14C3, $146C, $146D, $14C2, $14C3
  dw $14C4, $14C5, $146E, $146F, $14C4, $14C5
  dw $1450, $1451, $FFFF, $FFFF, $1450, $1451
S3CourageArt_Blasted_S:
  dw $1452, $1453, $FFFF, $FFFF, $1452, $1453
  dw $14C6, $14C7, $1472, $1473, $14C6, $14C7
  dw $14C8, $14C9, $1474, $1475, $14C8, $14C9
  dw $34CC, $34CD, $34CC, $34CD, $34CC, $34CD
S3CourageArt_Sealed_W:
  dw $34CE, $34CF, $34D1, $3455
  dw $14D2, $14D3, $14D4, $1456
  dw $14CE, $1476, $1477, $1455
  dw $14D2, $1478, $1479, $1456
  dw $14CE, $14CF, $14D1, $1455
  dw $34D2, $34D3, $34D4, $3456
S3CourageArt_Sealed_E:
  dw $7455, $74D1, $74CF, $74CE
  dw $5456, $54D4, $54D3, $54D2
  dw $5455, $5477, $5476, $54CE
  dw $5456, $5479, $5478, $54D2
  dw $5455, $54D1, $54CF, $54CE
  dw $7456, $74D4, $74D3, $74D2
S3CourageArt_Blasted_W:
  dw $34CE, $34CF, $34D1, $3455
  dw $14D2, $14D3, $14D4, $1456
  dw $14CE, $147A, $147B, $FFFF
  dw $14D2, $147C, $147D, $FFFF
  dw $14CE, $14CF, $14D1, $1455
  dw $34D2, $34D3, $34D4, $3456
S3CourageArt_Blasted_E:
  dw $7455, $74D1, $74CF, $74CE
  dw $5456, $54D4, $54D3, $54D2
  dw $FFFF, $547B, $547A, $54CE
  dw $FFFF, $547D, $547C, $54D2
  dw $5455, $54D1, $54CF, $54CE
  dw $7456, $74D4, $74D3, $74D2
S3CourageArt_Grandexit_S:
  dw $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF
  dw $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF
  dw $1452, $1453, $08A0, $08A1, $08A2, $48A2, $48A1, $48A0, $1452, $1453
  dw $14C6, $14C7, $08A3, $08A4, $0880, $0880, $48A4, $48A3, $14C6, $14C7
  dw $14C8, $14C9, $08A5, $08A6, $08A7, $08A8, $08A9, $08AA, $14C8, $14C9
  dw $34CC, $34CD, $28AB, $28B0, $28B1, $28B2, $28B3, $28B4, $34CC, $34CD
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

assert pc() <= $63BE00, "s3_courage DFR1 patterns exceeded $63B800-$63BDFF"
pullpc
