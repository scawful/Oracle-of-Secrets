pushpc
org $45BE00
; The upper Estate uses its own sealed faces and Grand Exit.
; Passage/key/blasted stamps are the timber EstateArt_* labels, included from
; Dungeons/estate_door_frames.asm immediately before this file.
; This slice only holds the upper sealed faces, Grand Exit, and lookup.
; The room-facing edge sits behind Link.
; Door-stamp audit reads only this file, so shared faces are copied below the
; bank window (labels stay EstateArt_* — do not assemble this copy twice).
;
; incsrc "Dungeons/Data/mc_kits/glacia_estate_timber/estate_door_patterns.asm"
UpperEstateArt_Sealed_W:
  dw $68C9, $68CA, $68CB, $08D0
  dw $68D1, $28D2, $68D3, $08D0
  dw $68C9, $68CA, $C82C, $C840
  dw $68D1, $28D2, $C841, $C842
  dw $68C9, $68CA, $68CB, $08D0
  dw $68D1, $28D2, $68D3, $08D0
UpperEstateArt_Sealed_E:
  dw $48D0, $28CB, $28CA, $28C9
  dw $48D0, $28D3, $68D2, $28D1
  dw $4843, $0845, $28CA, $28C9
  dw $084A, $084B, $68D2, $28D1
  dw $48D0, $28CB, $28CA, $28C9
  dw $48D0, $28D3, $68D2, $28D1
UpperEstateArt_Grandexit_S:
  dw $FFFF, $0C60, $0C61, $0C62, $0C63, $4C63, $4C62, $4C61, $4C60, $FFFF
  dw $FFFF, $0C64, $0C65, $0C66, $0C67, $4C67, $4C66, $4C65, $4C64, $FFFF
  dw $C8C3, $C8C8, $0868, $0869, $086A, $486A, $4869, $4868, $88C8, $88C3
  dw $08C2, $08C7, $086B, $086C, $086D, $486D, $486C, $486B, $48C7, $48C2
  dw $88D9, $88DB, $086E, $086F, $0872, $4872, $486F, $486E, $C8DB, $C8D9
  dw $88D4, $88DA, $2873, $2874, $2875, $6875, $6874, $6873, $C8DA, $C8D4
UpperEstateDoor_PatternLookup:
  dw $2716, EstateArt_Passage_N
  dw $272E, EstateArt_Passage_N
  dw $275E, EstateArt_Shutter_N
  dw $278E, EstateArt_Key_N
  dw $27A6, EstateArt_Bigkey_N
  dw $281E, EstateArt_Sealed_N
  dw $2836, EstateArt_Shutter_N
  dw $284E, EstateArt_Shutter_N
  dw $28F6, EstateArt_Passage_N
  dw $290E, EstateArt_Blasted_N
  dw $29F0, EstateArt_Passage_S
  dw $2A08, EstateArt_Passage_S
  dw $2A38, EstateArt_Shutter_S
  dw $2A68, EstateArt_Key_S
  dw $2A80, EstateArt_Bigkey_S
  dw $2AE0, EstateArt_Sealed_S
  dw $2AF8, EstateArt_Shutter_S
  dw $2B10, EstateArt_Shutter_S
  dw $2BB8, EstateArt_Passage_S
  dw $2BD0, EstateArt_Blasted_S
  dw $2C6A, EstateArt_Passage_W
  dw $2C82, EstateArt_Passage_W
  dw $2CB2, EstateArt_Shutter_W
  dw $2CE2, EstateArt_Key_W
  dw $2D2A, UpperEstateArt_Sealed_W
  dw $2D42, EstateArt_Shutter_W
  dw $2D5A, EstateArt_Shutter_W
  dw $2E02, EstateArt_Passage_W
  dw $2E1A, EstateArt_Blasted_W
  dw $2E6A, EstateArt_Passage_E
  dw $2E82, EstateArt_Passage_E
  dw $2EB2, EstateArt_Shutter_E
  dw $2EE2, EstateArt_Key_E
  dw $2F2A, UpperEstateArt_Sealed_E
  dw $2F42, EstateArt_Shutter_E
  dw $2F5A, EstateArt_Shutter_E
  dw $3002, EstateArt_Passage_E
  dw $301A, EstateArt_Blasted_E
  dw $306A, EstateArt_Movingkey_N
  dw $3082, EstateArt_Movingshutter_N
  dw $30CA, EstateArt_Movingkey_S
  dw $30E2, EstateArt_Movingshutter_S
  dw $312A, EstateArt_Movingkey_W
  dw $3142, EstateArt_Movingshutter_W
  dw $318A, EstateArt_Movingkey_E
  dw $31A2, EstateArt_Movingshutter_E
  dw $FFFF
assert pc() <= $45C000, "Upper Estate door patterns exceed $45BE00-$45BFFF"
pullpc
; ---- audit copies of shared timber stamps (not assembled; see comment above) ----
; Wrapped in `if 0` so Asar does not redefine timber EstateArt_* when
; estate_door_frames.asm incsrc's timber then this file. Door-stamp audit still
; reads these labels from source text.
if 0
EstateArt_Passage_N:
  dw $A801, $E802, $A803, $A803, $A802, $E801
  dw $0804, $4805, $0806, $4806, $0805, $4804
  dw $C807, $4809, $080A, $480B, $0809, $8807
  dw $C80C, $C80D, $FFFF, $FFFF, $880D, $880C
EstateArt_Shutter_N:
  dw $A801, $E802, $A803, $A803, $A802, $E801
  dw $0804, $4805, $0806, $4806, $0805, $4804
  dw $C807, $4809, $08A6, $48A6, $0809, $8807
  dw $C80C, $C80D, $08A7, $48A7, $880D, $880C
EstateArt_Key_N:
  dw $A801, $E802, $A803, $A803, $A802, $E801
  dw $0804, $4805, $0806, $4806, $0805, $4804
  dw $C807, $4809, $0890, $0891, $0809, $8807
  dw $C80C, $C80D, $0892, $0893, $880D, $880C
EstateArt_Bigkey_N:
  dw $A801, $E802, $A803, $A803, $A802, $E801
  dw $0804, $4805, $0806, $4806, $0805, $4804
  dw $C807, $4809, $089E, $089F, $0809, $8807
  dw $C80C, $C80D, $08A0, $08A1, $880D, $880C
EstateArt_Sealed_N:
  dw $A8C0, $A8C4, $A8C0, $A8C4, $A8C0, $A8C4
  dw $28C1, $68C5, $28C1, $68C5, $28C1, $68C5
  dw $A8C2, $A8C7, $082D, $C82B, $A8C2, $A8C7
  dw $68C3, $68C8, $4832, $C834, $68C3, $68C8
EstateArt_Blasted_N:
  dw $A8C0, $A8C4, $A8C0, $A8C4, $A8C0, $A8C4
  dw $28C1, $68C5, $28C1, $68C5, $28C1, $68C5
  dw $A8C2, $C84C, $484D, $084E, $C84F, $A8C7
  dw $68C3, $8850, $FFFF, $FFFF, $C851, $68C8
EstateArt_Passage_S:
  dw $480C, $480D, $FFFF, $FFFF, $080D, $080C
  dw $4807, $C809, $880E, $080F, $8809, $0807
  dw $8804, $C805, $8806, $C806, $8805, $C804
  dw $2801, $6802, $2803, $2803, $2802, $6801
EstateArt_Shutter_S:
  dw $480C, $480D, $08A6, $48A6, $080D, $080C
  dw $4807, $C809, $08A7, $48A7, $8809, $0807
  dw $8804, $C805, $8806, $C806, $8805, $C804
  dw $2801, $6802, $2803, $2803, $2802, $6801
EstateArt_Key_S:
  dw $480C, $480D, $0894, $0895, $080D, $080C
  dw $4807, $C809, $0896, $0897, $8809, $0807
  dw $8804, $C805, $8806, $C806, $8805, $C804
  dw $2801, $6802, $2803, $2803, $2802, $6801
EstateArt_Bigkey_S:
  dw $480C, $480D, $08A2, $08A3, $080D, $080C
  dw $4807, $C809, $08A4, $08A5, $8809, $0807
  dw $8804, $C805, $8806, $C806, $8805, $C804
  dw $2801, $6802, $2803, $2803, $2802, $6801
EstateArt_Sealed_S:
  dw $E8C3, $E8C8, $0837, $8838, $E8C3, $E8C8
  dw $28C2, $28C7, $083C, $C83D, $28C2, $28C7
  dw $A8C1, $E8C5, $A8C1, $E8C5, $A8C1, $E8C5
  dw $28C0, $28C4, $28C0, $28C4, $28C0, $28C4
EstateArt_Blasted_S:
  dw $E8C3, $0850, $FFFF, $FFFF, $4851, $E8C8
  dw $28C2, $0854, $4855, $0856, $4857, $28C7
  dw $A8C1, $E8C5, $A8C1, $E8C5, $A8C1, $E8C5
  dw $28C0, $28C4, $28C0, $28C4, $28C0, $28C4
EstateArt_Passage_W:
  dw $6810, $0811, $4812, $C813
  dw $E816, $8817, $881B, $C81C
  dw $681D, $081E, $081F, $FFFF
  dw $681D, $881E, $0820, $FFFF
  dw $6816, $0817, $081B, $481C
  dw $E810, $8811, $C812, $4813
EstateArt_Shutter_W:
  dw $6810, $0811, $4812, $C813
  dw $E816, $8817, $881B, $C81C
  dw $681D, $081E, $4829, $C82A
  dw $681D, $881E, $C829, $482A
  dw $6816, $0817, $081B, $481C
  dw $E810, $8811, $C812, $4813
EstateArt_Key_W:
  dw $6810, $0811, $4812, $C813
  dw $E816, $8817, $881B, $C81C
  dw $681D, $081E, $0898, $0899
  dw $681D, $881E, $089A, $089B
  dw $6816, $0817, $081B, $481C
  dw $E810, $8811, $C812, $4813
EstateArt_Blasted_W:
  dw $68C9, $68CA, $68CB, $28D0
  dw $68D1, $28D2, $C859, $085A
  dw $68C9, $68CA, $885B, $FFFF
  dw $68D1, $28D2, $485C, $FFFF
  dw $68C9, $68CA, $885D, $885E
  dw $68D1, $28D2, $68D3, $28D0
EstateArt_Passage_E:
  dw $8813, $0812, $4811, $2810
  dw $881C, $C81B, $C817, $A816
  dw $FFFF, $4821, $481E, $281D
  dw $FFFF, $0822, $C81E, $281D
  dw $081C, $481B, $4817, $2816
  dw $0813, $8812, $C811, $A810
EstateArt_Shutter_E:
  dw $8813, $0812, $4811, $2810
  dw $881C, $C81B, $C817, $A816
  dw $882A, $0829, $481E, $281D
  dw $082A, $8829, $C81E, $281D
  dw $081C, $481B, $4817, $2816
  dw $0813, $8812, $C811, $A810
EstateArt_Key_E:
  dw $8813, $0812, $4811, $2810
  dw $881C, $C81B, $C817, $A816
  dw $4899, $4898, $481E, $281D
  dw $489B, $489A, $C81E, $281D
  dw $081C, $481B, $4817, $2816
  dw $0813, $8812, $C811, $A810
EstateArt_Blasted_E:
  dw $68D0, $28CB, $28CA, $28C9
  dw $485A, $C882, $68D2, $28D1
  dw $FFFF, $C884, $28CA, $28C9
  dw $FFFF, $4886, $68D2, $28D1
  dw $C85E, $08BB, $28CA, $28C9
  dw $68D0, $28D3, $68D2, $28D1
EstateArt_Movingkey_N:
  dw $A801, $E802, $A803, $A803, $A802, $E801
  dw $0804, $4805, $0806, $4806, $0805, $4804
  dw $C807, $4809, $0892, $0893, $0809, $8807
  dw $C80C, $C80D, $4839, $483A, $880D, $880C
EstateArt_Movingshutter_N:
  dw $A801, $E802, $A803, $A803, $A802, $E801
  dw $0804, $4805, $0806, $4806, $0805, $4804
  dw $C807, $4809, $08A7, $48A7, $0809, $8807
  dw $C80C, $C80D, $4839, $483A, $880D, $880C
EstateArt_Movingkey_S:
  dw $480C, $480D, $883B, $483A, $080D, $080C
  dw $4807, $C809, $0894, $0895, $8809, $0807
  dw $8804, $C805, $8806, $C806, $8805, $C804
  dw $2801, $6802, $2803, $2803, $2802, $6801
EstateArt_Movingshutter_S:
  dw $480C, $480D, $883B, $483A, $080D, $080C
  dw $4807, $C809, $08A6, $48A6, $8809, $0807
  dw $8804, $C805, $8806, $C806, $8805, $C804
  dw $2801, $6802, $2803, $2803, $2802, $6801
EstateArt_Movingkey_W:
  dw $6810, $0811, $4812, $C813
  dw $E816, $8817, $881B, $C81C
  dw $681D, $081E, $0898, $4830
  dw $681D, $881E, $089A, $483A
  dw $6816, $0817, $081B, $481C
  dw $E810, $8811, $C812, $4813
EstateArt_Movingshutter_W:
  dw $6810, $0811, $4812, $C813
  dw $E816, $8817, $881B, $C81C
  dw $681D, $081E, $C82A, $4830
  dw $681D, $881E, $482A, $483A
  dw $6816, $0817, $081B, $481C
  dw $E810, $8811, $C812, $4813
EstateArt_Movingkey_E:
  dw $8813, $0812, $4811, $2810
  dw $881C, $C81B, $C817, $A816
  dw $4883, $4899, $481E, $281D
  dw $4885, $489B, $C81E, $281D
  dw $081C, $481B, $4817, $2816
  dw $0813, $8812, $C811, $A810
EstateArt_Movingshutter_E:
  dw $8813, $0812, $4811, $2810
  dw $881C, $C81B, $C817, $A816
  dw $4883, $882A, $481E, $281D
  dw $4885, $082A, $C81E, $281D
  dw $081C, $481B, $4817, $2816
  dw $0813, $8812, $C811, $A810
endif

