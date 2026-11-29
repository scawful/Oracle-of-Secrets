; graveyard_cavern Minish Cap DFR1 door frames & lookup ($65AA00..$65B000).
pushpc
org $65AA00
GraveyardArt_Passage_N:
  dw $0880, $0881, $0882, $0883, $8884, $4880
  dw $8885, $C886, $C887, $8888, $8889, $C885
  dw $888A, $488B, $FFFF, $FFFF, $088B, $C88A
  dw $088C, $888D, $FFFF, $FFFF, $C88D, $488C
GraveyardArt_Passage_S:
  dw $888C, $088D, $7FFF, $7FFF, $488D, $C88C
  dw $088A, $C88B, $7FFF, $7FFF, $888B, $488A
  dw $0885, $4886, $4887, $0888, $0889, $4885
  dw $8880, $8881, $8882, $8883, $0884, $C880
GraveyardArt_Passage_W:
  dw $0880, $488E, $488F, $0890
  dw $0891, $C892, $8893, $4894
  dw $0895, $C896, $FFFF, $FFFF
  dw $0897, $4898, $FFFF, $FFFF
  dw $8899, $489A, $0893, $C894
  dw $8880, $C88E, $C88F, $8890
GraveyardArt_Passage_E:
  dw $4890, $088F, $088E, $4880
  dw $0894, $C893, $8892, $4891
  dw $BFFF, $BFFF, $8896, $4895
  dw $BFFF, $BFFF, $0898, $4897
  dw $8894, $4893, $089A, $C899
  dw $C890, $888F, $888E, $C880
GraveyardArt_Key_N:
  dw $0880, $0881, $0882, $0883, $8884, $4880
  dw $8885, $C886, $C887, $8888, $8889, $C885
  dw $888A, $488B, $CC9B, $8C9D, $088B, $C88A
  dw $088C, $888D, $4C9E, $0C9F, $C88D, $488C
GraveyardArt_Key_S:
  dw $888C, $088D, $CC9F, $8C9E, $488D, $C88C
  dw $088A, $C88B, $4C9D, $0C9B, $888B, $488A
  dw $0885, $4886, $4887, $0888, $0889, $4885
  dw $8880, $8881, $8882, $8883, $0884, $C880
GraveyardArt_Key_W:
  dw $0880, $488E, $488F, $0890
  dw $0891, $C892, $8893, $4894
  dw $0895, $C896, $CCA0, $8CA1
  dw $0897, $4898, $4CA2, $0CA3
  dw $8899, $489A, $0893, $C894
  dw $8880, $C88E, $C88F, $8890
GraveyardArt_Key_E:
  dw $4890, $088F, $088E, $4880
  dw $0894, $C893, $8892, $4891
  dw $CCA1, $8CA0, $8896, $4895
  dw $4CA3, $0CA2, $0898, $4897
  dw $8894, $4893, $089A, $C899
  dw $C890, $888F, $888E, $C880
GraveyardArt_Shutter_N:
  dw $0880, $0881, $0882, $0883, $8884, $4880
  dw $8885, $C886, $C887, $8888, $8889, $C885
  dw $888A, $488B, $0CA4, $0CA5, $088B, $C88A
  dw $088C, $888D, $8CA6, $8CA7, $C88D, $488C
GraveyardArt_Shutter_S:
  dw $888C, $088D, $0CA4, $0CA5, $488D, $C88C
  dw $088A, $C88B, $8CA6, $8CA7, $888B, $488A
  dw $0885, $4886, $4887, $0888, $0889, $4885
  dw $8880, $8881, $8882, $8883, $0884, $C880
GraveyardArt_Shutter_W:
  dw $0880, $488E, $488F, $0890
  dw $0891, $C892, $8893, $4894
  dw $0895, $C896, $8CA8, $CCA9
  dw $0897, $4898, $8CAA, $CCAC
  dw $8899, $489A, $0893, $C894
  dw $8880, $C88E, $C88F, $8890
GraveyardArt_Shutter_E:
  dw $4890, $088F, $088E, $4880
  dw $0894, $C893, $8892, $4891
  dw $8CA8, $CCA9, $8896, $4895
  dw $8CAA, $CCAC, $0898, $4897
  dw $8894, $4893, $089A, $C899
  dw $C890, $888F, $888E, $C880
GraveyardArt_Cracked_N:
  dw $9440, $D441, $9440, $D441, $9440, $D441
  dw $1442, $D443, $1442, $D443, $1442, $D443
  dw $5444, $D445, $94AD, $D4AE, $5444, $D445
  dw $D446, $9447, $D4AF, $94B0, $D446, $9447
GraveyardArt_Cracked_S:
  dw $5446, $1447, $54AF, $14B0, $5446, $1447
  dw $D444, $5445, $14AD, $54AE, $D444, $5445
  dw $9442, $5443, $9442, $5443, $9442, $5443
  dw $1440, $5441, $1440, $5441, $1440, $5441
GraveyardArt_Cracked_W:
  dw $D448, $544C, $544F, $1450
  dw $5451, $9452, $5453, $9454
  dw $D448, $544C, $94AD, $D4AF
  dw $5451, $9452, $D4AE, $94B0
  dw $D448, $544C, $544F, $1450
  dw $5451, $9452, $5453, $9454
GraveyardArt_Cracked_E:
  dw $5450, $144F, $144C, $9448
  dw $D454, $1453, $D452, $1451
  dw $94AF, $D4AD, $144C, $9448
  dw $D4B0, $94AE, $D452, $1451
  dw $5450, $144F, $144C, $9448
  dw $D454, $1453, $D452, $1451
GraveyardArt_Grandexit_S:
  dw $888C, $088D, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $488D, $C88C
  dw $888C, $088D, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $488D, $C88C
  dw $888C, $088D, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $488D, $C88C
  dw $088A, $C88B, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $7FFF, $888B, $488A
  dw $0885, $4886, $4887, $4887, $4887, $0888, $0888, $0888, $0889, $4885
  dw $8880, $8881, $8882, $8882, $8882, $8883, $8883, $8883, $0884, $C880
GraveyardArt_StairUp_N:
  dw $9440, $D441, $9440, $D441, $9440, $D441
  dw $1442, $D443, $1442, $D443, $1442, $D443
  dw $5444, $D445, $082E, $082F, $5444, $D445
  dw $D446, $9447, $083E, $083F, $D446, $9447
GraveyardArt_StairDown_N:
  dw $9440, $D441, $9440, $D441, $9440, $D441
  dw $1442, $D443, $1442, $D443, $1442, $D443
  dw $5444, $D445, $09EF, $09EF, $5444, $D445
  dw $D446, $9447, $0819, $081A, $D446, $9447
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
