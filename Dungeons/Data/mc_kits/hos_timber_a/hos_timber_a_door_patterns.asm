; hos_timber_a Minish Cap DFR1 door frames & lookup ($45B700..$45BFFF).
pushpc
org $45B700
HosArt_Passage_N:
  dw $4801, $4802, $4803, $4804, $4801, $4805
  dw $C806, $C807, $C809, $8809, $880A, $880B
  dw $C80C, $C80D, $080E, $080E, $880F, $0810
  dw $8811, $8812, $080E, $080E, $8813, $C814
HosArt_Passage_S:
  dw $0811, $0812, $080E, $080E, $0813, $4814
  dw $480C, $480D, $080E, $080E, $080F, $8810
  dw $4806, $4807, $4809, $0809, $080A, $080B
  dw $C801, $C802, $C803, $C804, $C801, $C805
HosArt_Passage_W:
  dw $8816, $C817, $881B, $481C
  dw $881D, $C81E, $C81F, $4820
  dw $8821, $C822, $080E, $080E
  dw $8823, $4822, $080E, $080E
  dw $8816, $4824, $4825, $4826
  dw $8827, $4828, $0829, $C82A
HosArt_Passage_E:
  dw $081C, $C81B, $8817, $C816
  dw $0820, $881F, $881E, $C81D
  dw $080E, $080E, $8822, $C821
  dw $080E, $080E, $0822, $C823
  dw $0826, $0825, $0824, $C816
  dw $882A, $4829, $0828, $C827
HosArt_Key_N:
  dw $4801, $4802, $4803, $4804, $4801, $4805
  dw $C806, $C807, $C809, $8809, $880A, $880B
  dw $C80C, $C80D, $4C2B, $0C2B, $880F, $0810
  dw $8811, $8812, $4C2C, $0C2C, $8813, $C814
HosArt_Key_S:
  dw $0811, $0812, $CC2C, $8C2C, $0813, $4814
  dw $480C, $480D, $CC2B, $8C2B, $080F, $8810
  dw $4806, $4807, $4809, $0809, $080A, $080B
  dw $C801, $C802, $C803, $C804, $C801, $C805
HosArt_Key_W:
  dw $8816, $C817, $881B, $481C
  dw $881D, $C81E, $C81F, $4820
  dw $8821, $C822, $CC2D, $8C30
  dw $8823, $4822, $4C2D, $0C30
  dw $8816, $4824, $4825, $4826
  dw $8827, $4828, $0829, $C82A
HosArt_Key_E:
  dw $081C, $C81B, $8817, $C816
  dw $0820, $881F, $881E, $C81D
  dw $CC30, $8C2D, $8822, $C821
  dw $4C30, $0C2D, $0822, $C823
  dw $0826, $0825, $0824, $C816
  dw $882A, $4829, $0828, $C827
HosArt_Shutter_N:
  dw $4801, $4802, $4803, $4804, $4801, $4805
  dw $C806, $C807, $C809, $8809, $880A, $880B
  dw $C80C, $C80D, $0C31, $4C32, $880F, $0810
  dw $8811, $8812, $0C33, $CC34, $8813, $C814
HosArt_Shutter_S:
  dw $0811, $0812, $0C31, $4C32, $0813, $4814
  dw $480C, $480D, $0C33, $CC34, $080F, $8810
  dw $4806, $4807, $4809, $0809, $080A, $080B
  dw $C801, $C802, $C803, $C804, $C801, $C805
HosArt_Shutter_W:
  dw $8816, $C817, $881B, $481C
  dw $881D, $C81E, $C81F, $4820
  dw $8821, $C822, $0C35, $4C36
  dw $8823, $4822, $0C37, $0C38
  dw $8816, $4824, $4825, $4826
  dw $8827, $4828, $0829, $C82A
HosArt_Shutter_E:
  dw $081C, $C81B, $8817, $C816
  dw $0820, $881F, $881E, $C81D
  dw $0C35, $4C36, $8822, $C821
  dw $0C37, $0C38, $0822, $C823
  dw $0826, $0825, $0824, $C816
  dw $882A, $4829, $0828, $C827
HosArt_Cracked_N:
  dw $4801, $4805, $4801, $4805, $4801, $4805
  dw $C806, $880B, $C806, $880B, $C806, $880B
  dw $C80C, $0810, $C839, $083A, $C80C, $0810
  dw $8811, $C814, $883B, $C83C, $8811, $C814
HosArt_Cracked_S:
  dw $0811, $4814, $083B, $483C, $0811, $4814
  dw $480C, $8810, $4839, $883A, $480C, $8810
  dw $4806, $080B, $4806, $080B, $4806, $080B
  dw $C801, $C805, $C801, $C805, $C801, $C805
HosArt_Cracked_W:
  dw $8816, $C817, $881B, $481C
  dw $8827, $4828, $0829, $C82A
  dw $8816, $C817, $883D, $4880
  dw $8827, $4828, $0881, $C882
  dw $8816, $C817, $881B, $481C
  dw $8827, $4828, $0829, $C82A
HosArt_Cracked_E:
  dw $081C, $C81B, $8817, $C816
  dw $882A, $4829, $0828, $C827
  dw $0880, $C83D, $8817, $C816
  dw $8882, $4881, $0828, $C827
  dw $081C, $C81B, $8817, $C816
  dw $882A, $4829, $0828, $C827
HosArt_Grandexit_S:
  dw $0811, $0812, $080E, $080E, $080E, $080E, $080E, $080E, $0813, $4814
  dw $0811, $0812, $080E, $080E, $080E, $080E, $080E, $080E, $0813, $4814
  dw $0811, $0812, $080E, $080E, $080E, $080E, $080E, $080E, $0813, $4814
  dw $480C, $480D, $080E, $080E, $080E, $080E, $080E, $080E, $080F, $8810
  dw $4806, $4807, $4809, $4809, $4809, $0809, $0809, $0809, $080A, $080B
  dw $C801, $C802, $C803, $C803, $C803, $C804, $C804, $C804, $C801, $C805
HosArt_StairUp_N:
  dw $4840, $4841, $4840, $4841, $4840, $4841
  dw $C842, $8843, $C842, $8843, $C842, $8843
  dw $C844, $0845, $082E, $082F, $C844, $0845
  dw $8846, $C847, $083E, $083F, $8846, $C847
HosArt_StairDown_N:
  dw $4840, $4841, $4840, $4841, $4840, $4841
  dw $C842, $8843, $C842, $8843, $C842, $8843
  dw $C844, $0845, $09EF, $09EF, $C844, $0845
  dw $8846, $C847, $0819, $081A, $8846, $C847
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
  dw $27BE, HosArt_Key_N
  dw $27D6, HosArt_Key_N
  dw $2A50, HosArt_Key_S
  dw $2A68, HosArt_Key_S
  dw $2CCA, HosArt_Key_W
  dw $2CE2, HosArt_Key_W
  dw $2ECA, HosArt_Key_E
  dw $2EE2, HosArt_Key_E
  dw $27A6, HosArt_Passage_N
  dw $2A80, HosArt_Passage_S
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
