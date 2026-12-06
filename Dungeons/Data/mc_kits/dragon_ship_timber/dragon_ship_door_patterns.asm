; Generated dragon_ship_timber 4-tile MC DFR1 patterns & lookup.
; Strictly isolated inside Bank 0x71 ($71D600..$71DFFF).

pushpc
org $71D600 ; @manifest-org-bank=0x71

DragonShipArt_Passage_N:
  dw $FFFF, $28C1, $2880, $2881, $68C1, $FFFF
  dw $0882, $0883, $0884, $0885, $4883, $4882
  dw $0886, $0887, $FFFF, $FFFF, $4887, $4886
  dw $0888, $0889, $FFFF, $FFFF, $4889, $4888
DragonShipArt_Passage_S:
  dw $8888, $8889, $FFFF, $FFFF, $C889, $C888
  dw $8886, $8887, $FFFF, $FFFF, $C887, $C886
  dw $8882, $8883, $8884, $8885, $C883, $C882
  dw $FFFF, $A8C1, $A880, $A881, $E8C1, $FFFF
DragonShipArt_Passage_W:
  dw $FFFF, $288A, $288B, $28AA
  dw $08CB, $0894, $0895, $08A1
  dw $089A, $08A8, $FFFF, $FFFF
  dw $089B, $08A9, $FFFF, $FFFF
  dw $08C7, $8894, $8895, $88A1
  dw $FFFF, $A88A, $A88B, $A8AA
DragonShipArt_Passage_E:
  dw $68AA, $688B, $688A, $FFFF
  dw $48A1, $4895, $4894, $48CB
  dw $FFFF, $FFFF, $48A8, $489A
  dw $FFFF, $FFFF, $48A9, $489B
  dw $C8A1, $C895, $C894, $48C7
  dw $E8AA, $E88B, $E88A, $FFFF
DragonShipArt_Shutter_N:
  dw $FFFF, $28C1, $2880, $2881, $68C1, $FFFF
  dw $0882, $0883, $0884, $0885, $4883, $4882
  dw $0886, $0887, $189C, $589C, $4887, $4886
  dw $0888, $0889, $189E, $589E, $4889, $4888
DragonShipArt_Shutter_S:
  dw $8888, $8889, $989E, $D89E, $C889, $C888
  dw $8886, $8887, $989C, $D89C, $C887, $C886
  dw $8882, $8883, $8884, $8885, $C883, $C882
  dw $FFFF, $A8C1, $A880, $A881, $E8C1, $FFFF
DragonShipArt_Shutter_W:
  dw $FFFF, $288A, $288B, $28AA
  dw $08CB, $0894, $0895, $08A1
  dw $089A, $08A8, $98A6, $98A7
  dw $089B, $08A9, $18A6, $18A7
  dw $08C7, $8894, $8895, $88A1
  dw $FFFF, $A88A, $A88B, $A8AA
DragonShipArt_Shutter_E:
  dw $68AA, $688B, $688A, $FFFF
  dw $48A1, $4895, $4894, $48CB
  dw $D8A7, $D8A6, $48A8, $489A
  dw $58A7, $58A6, $48A9, $489B
  dw $C8A1, $C895, $C894, $48C7
  dw $E8AA, $E88B, $E88A, $FFFF
DragonShipArt_StairUp_N:
  dw $28C0, $28C1, $2880, $2881, $68C1, $68C0
  dw $0882, $0883, $0884, $0885, $4883, $4882
  dw $0886, $0887, $082E, $082F, $4887, $4886
  dw $0888, $0889, $083E, $083F, $4889, $4888
DragonShipArt_StairDown_N:
  dw $28C0, $28C1, $2880, $2881, $68C1, $68C0
  dw $0882, $0883, $0884, $0885, $4883, $4882
  dw $0886, $0887, $09EF, $09EF, $4887, $4886
  dw $0888, $0889, $0819, $081A, $4889, $4888
DragonShipArt_Key_N:
  dw $FFFF, $28C1, $2880, $2881, $68C1, $FFFF
  dw $0882, $0883, $0884, $0885, $4883, $4882
  dw $0886, $0887, $0877, $4877, $4887, $4886
  dw $0888, $0889, $0878, $4878, $4889, $4888
DragonShipArt_Key_S:
  dw $8888, $8889, $0877, $4877, $C889, $C888
  dw $8886, $8887, $0878, $4878, $C887, $C886
  dw $8882, $8883, $8884, $8885, $C883, $C882
  dw $FFFF, $A8C1, $A880, $A881, $E8C1, $FFFF
DragonShipArt_Key_W:
  dw $FFFF, $288A, $288B, $28AA
  dw $08CB, $0894, $0895, $08A1
  dw $089A, $08A8, $0879, $087D
  dw $089B, $08A9, $8879, $887D
  dw $08C7, $8894, $8895, $88A1
  dw $FFFF, $A88A, $A88B, $A8AA
DragonShipArt_Key_E:
  dw $68AA, $688B, $688A, $FFFF
  dw $48A1, $4895, $4894, $48CB
  dw $487D, $4879, $48A8, $489A
  dw $C87D, $C879, $48A9, $489B
  dw $C8A1, $C895, $C894, $48C7
  dw $E8AA, $E88B, $E88A, $FFFF
DragonShipArt_Bigkey_N:
  dw $FFFF, $28C1, $2880, $2881, $68C1, $FFFF
  dw $0882, $0883, $0884, $0885, $4883, $4882
  dw $0886, $0887, $087E, $487E, $4887, $4886
  dw $0888, $0889, $087F, $487F, $4889, $4888
DragonShipArt_Bigkey_S:
  dw $8888, $8889, $089F, $489F, $C889, $C888
  dw $8886, $8887, $887E, $C87E, $C887, $C886
  dw $8882, $8883, $8884, $8885, $C883, $C882
  dw $FFFF, $A8C1, $A880, $A881, $E8C1, $FFFF
DragonShipArt_Sealed_N:
  dw $34C0, $34C1, $34C0, $34C1, $34C0, $34C1
  dw $14C2, $1460, $1461, $1462, $14C2, $14C3
  dw $14C4, $1463, $1464, $1465, $1466, $14C5
  dw $144E, $144F, $144E, $144F, $144E, $144F
DragonShipArt_Sealed_S:
  dw $1450, $1451, $1450, $1451, $1450, $1451
  dw $94C4, $9463, $9464, $9465, $9466, $94C5
  dw $94C2, $9460, $9461, $9462, $94C2, $94C3
  dw $B4C0, $B4C1, $B4C0, $B4C1, $B4C0, $B4C1
DragonShipArt_Blasted_N:
  dw $34C0, $34C1, $34C0, $34C1, $34C0, $34C1
  dw $14C2, $1467, $1468, $146D, $146E, $14C3
  dw $14C4, $146F, $1470, $1471, $1472, $14C5
  dw $144E, $144F, $144E, $144F, $144E, $144F
DragonShipArt_Blasted_S:
  dw $1450, $1451, $1450, $1451, $1450, $1451
  dw $94C4, $946F, $9470, $9471, $9472, $94C5
  dw $94C2, $9467, $9468, $946D, $946E, $94C3
  dw $B4C0, $B4C1, $B4C0, $B4C1, $B4C0, $B4C1
DragonShipArt_Sealed_W:
  dw $34C7, $34C8, $34CA, $3452
  dw $14CB, $14CC, $14CD, $1454
  dw $14C7, $1473, $1474, $1452
  dw $14CB, $9473, $9474, $1454
  dw $14C7, $14C8, $14CA, $1452
  dw $34CB, $34CC, $34CD, $3454
DragonShipArt_Sealed_E:
  dw $7452, $74CA, $74C8, $74C7
  dw $5454, $54CD, $54CC, $54CB
  dw $5452, $5474, $5473, $54C7
  dw $5454, $D474, $D473, $54CB
  dw $5452, $54CA, $54C8, $54C7
  dw $7454, $74CD, $74CC, $74CB
DragonShipArt_Blasted_W:
  dw $34C7, $34C8, $34CA, $3452
  dw $14CB, $14CC, $14CD, $1454
  dw $14C7, $1475, $1476, $FFFF
  dw $14CB, $9475, $9476, $FFFF
  dw $14C7, $14C8, $14CA, $1452
  dw $34CB, $34CC, $34CD, $3454
DragonShipArt_Blasted_E:
  dw $7452, $74CA, $74C8, $74C7
  dw $5454, $54CD, $54CC, $54CB
  dw $FFFF, $5476, $5475, $54C7
  dw $FFFF, $D476, $D475, $54CB
  dw $5452, $54CA, $54C8, $54C7
  dw $7454, $74CD, $74CC, $74CB
DragonShipArt_Grandexit_S:
  dw $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF
  dw $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF
  dw $1450, $1451, $8888, $8889, $08A0, $08A0, $C889, $C888, $1450, $1451
  dw $94C4, $94C5, $8886, $8887, $08A0, $08A0, $C887, $C886, $94C4, $94C5
  dw $94C2, $94C3, $8882, $8883, $8884, $8885, $C883, $C882, $94C2, $94C3
  dw $B4C0, $B4C1, $A8C0, $A8C1, $A880, $A881, $E8C1, $E8C0, $B4C0, $B4C1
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
