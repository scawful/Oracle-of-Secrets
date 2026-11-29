; hos_timber_a Minish Cap DFR1 door frames & lookup ($45B700..$45BFFF).
pushpc
org $45B700
HosArt_Passage_N:
  dw $8801, $C802, $8803, $C803, $8802, $C801
  dw $8804, $C805, $8806, $8806, $8805, $C804
  dw $8807, $C809, $FFFF, $FFFF, $8809, $C807
  dw $880A, $C80B, $FFFF, $FFFF, $880C, $C80A
HosArt_Passage_S:
  dw $080A, $480B, $FFFF, $FFFF, $080C, $480A
  dw $0807, $4809, $FFFF, $FFFF, $0809, $4807
  dw $0804, $4805, $0806, $0806, $0805, $4804
  dw $0801, $4802, $0803, $4803, $0802, $4801
HosArt_Passage_W:
  dw $480D, $480E, $080F, $4810
  dw $C811, $C812, $8813, $C814
  dw $4816, $4817, $FFFF, $FFFF
  dw $C816, $4817, $FFFF, $FFFF
  dw $4811, $4812, $0813, $481B
  dw $C80D, $C80E, $880F, $C810
HosArt_Passage_E:
  dw $0810, $480F, $080E, $080D
  dw $881B, $C813, $8812, $8811
  dw $FFFF, $FFFF, $0817, $0816
  dw $FFFF, $FFFF, $0817, $8816
  dw $0814, $4813, $0812, $0811
  dw $8810, $C80F, $880E, $880D
HosArt_Key_N:
  dw $8801, $C802, $8803, $C803, $8802, $C801
  dw $8804, $C805, $8806, $8806, $8805, $C804
  dw $8807, $C809, $CC1C, $8C1C, $8809, $C807
  dw $880A, $C80B, $4C1D, $0C1D, $880C, $C80A
HosArt_Key_S:
  dw $080A, $480B, $CC1D, $8C1D, $080C, $480A
  dw $0807, $4809, $4C1C, $0C1C, $0809, $4807
  dw $0804, $4805, $0806, $0806, $0805, $4804
  dw $0801, $4802, $0803, $4803, $0802, $4801
HosArt_Key_W:
  dw $480D, $480E, $080F, $4810
  dw $C811, $C812, $8813, $C814
  dw $4816, $4817, $CC1E, $8C1F
  dw $C816, $4817, $4C1E, $0C1F
  dw $4811, $4812, $0813, $481B
  dw $C80D, $C80E, $880F, $C810
HosArt_Key_E:
  dw $0810, $480F, $080E, $080D
  dw $881B, $C813, $8812, $8811
  dw $CC1F, $8C1E, $0817, $0816
  dw $4C1F, $0C1E, $0817, $8816
  dw $0814, $4813, $0812, $0811
  dw $8810, $C80F, $880E, $880D
HosArt_Shutter_N:
  dw $8801, $C802, $8803, $C803, $8802, $C801
  dw $8804, $C805, $8806, $8806, $8805, $C804
  dw $8807, $C809, $CC20, $CC21, $8809, $C807
  dw $880A, $C80B, $4C22, $4C23, $880C, $C80A
HosArt_Shutter_S:
  dw $080A, $480B, $CC20, $CC21, $080C, $480A
  dw $0807, $4809, $4C22, $4C23, $0809, $4807
  dw $0804, $4805, $0806, $0806, $0805, $4804
  dw $0801, $4802, $0803, $4803, $0802, $4801
HosArt_Shutter_W:
  dw $480D, $480E, $080F, $4810
  dw $C811, $C812, $8813, $C814
  dw $4816, $4817, $4C24, $0C25
  dw $C816, $4817, $4C26, $CC27
  dw $4811, $4812, $0813, $481B
  dw $C80D, $C80E, $880F, $C810
HosArt_Shutter_E:
  dw $0810, $480F, $080E, $080D
  dw $881B, $C813, $8812, $8811
  dw $4C24, $0C25, $0817, $0816
  dw $4C26, $CC27, $0817, $8816
  dw $0814, $4813, $0812, $0811
  dw $8810, $C80F, $880E, $880D
HosArt_Cracked_N:
  dw $8828, $C829, $8828, $C829, $8828, $C829
  dw $882A, $882B, $882A, $882B, $882A, $882B
  dw $082C, $082D, $0830, $4831, $082C, $082D
  dw $8832, $8833, $8834, $8835, $8832, $8833
HosArt_Cracked_S:
  dw $0832, $0833, $0834, $0835, $0832, $0833
  dw $882C, $882D, $8830, $C831, $882C, $882D
  dw $082A, $082B, $082A, $082B, $082A, $082B
  dw $0828, $4829, $0828, $4829, $0828, $4829
HosArt_Cracked_W:
  dw $C836, $8837, $4838, $C839
  dw $483A, $483B, $883C, $C83D
  dw $C836, $8837, $C880, $C881
  dw $483A, $483B, $8882, $C883
  dw $C836, $8837, $4838, $C839
  dw $483A, $483B, $883C, $C83D
HosArt_Cracked_E:
  dw $8839, $0838, $C837, $8836
  dw $883D, $C83C, $083B, $083A
  dw $8881, $8880, $C837, $8836
  dw $8883, $C882, $083B, $083A
  dw $8839, $0838, $C837, $8836
  dw $883D, $C83C, $083B, $083A
HosArt_Grandexit_S:
  dw $080A, $480B, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $080C, $480A
  dw $080A, $480B, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $080C, $480A
  dw $080A, $480B, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $080C, $480A
  dw $0807, $4809, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $FFFF, $0809, $4807
  dw $0804, $4805, $0806, $0806, $0806, $0806, $0806, $0806, $0805, $4804
  dw $0801, $4802, $0803, $0803, $0803, $4803, $4803, $4803, $0802, $4801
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
