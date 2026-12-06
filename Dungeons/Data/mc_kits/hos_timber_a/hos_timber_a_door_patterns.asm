; hos_timber_a Minish Cap DFR1 door frames & lookup ($45B700..$45BE00).
pushpc
org $45B700
HosArt_Passage_N:
  dw $1401, $5402, $5403, $1404, $1402, $5401
  dw $D405, $9406, $D407, $9409, $D406, $9405
  dw $140A, $D40B, $140C, $140C, $940B, $540A
  dw $940D, $540E, $140C, $140C, $140E, $D40D
HosArt_Passage_S:
  dw $140D, $D40E, $140C, $140C, $940E, $540D
  dw $940A, $540B, $140C, $140C, $140B, $D40A
  dw $5405, $1406, $5407, $1409, $5406, $1405
  dw $9401, $D402, $D403, $9404, $9402, $D401
HosArt_Passage_W:
  dw $140D, $D40E, $1402, $5401
  dw $940A, $540B, $D406, $9405
  dw $940F, $1410, $140C, $140C
  dw $1411, $9412, $140C, $140C
  dw $140A, $D40B, $5406, $1405
  dw $940D, $540E, $9402, $D401
HosArt_Passage_E:
  dw $1401, $5402, $940E, $540D
  dw $D405, $9406, $140B, $D40A
  dw $140C, $140C, $5410, $D40F
  dw $140C, $140C, $D412, $5411
  dw $5405, $1406, $940B, $540A
  dw $9401, $D402, $140E, $D40D
HosArt_Key_N:
  dw $1401, $5402, $5403, $1404, $1402, $5401
  dw $D405, $9406, $D407, $9409, $D406, $9405
  dw $140A, $D40B, $4C13, $0C13, $940B, $540A
  dw $940D, $540E, $4C14, $0C14, $140E, $D40D
HosArt_Key_S:
  dw $140D, $D40E, $CC14, $8C14, $940E, $540D
  dw $940A, $540B, $CC13, $8C13, $140B, $D40A
  dw $5405, $1406, $5407, $1409, $5406, $1405
  dw $9401, $D402, $D403, $9404, $9402, $D401
HosArt_Key_W:
  dw $140D, $D40E, $1402, $5401
  dw $940A, $540B, $D406, $9405
  dw $940F, $1410, $CC16, $8C17
  dw $1411, $9412, $4C16, $0C17
  dw $140A, $D40B, $5406, $1405
  dw $940D, $540E, $9402, $D401
HosArt_Key_E:
  dw $1401, $5402, $940E, $540D
  dw $D405, $9406, $140B, $D40A
  dw $CC17, $8C16, $5410, $D40F
  dw $4C17, $0C16, $D412, $5411
  dw $5405, $1406, $940B, $540A
  dw $9401, $D402, $140E, $D40D
HosArt_Shutter_N:
  dw $1401, $5402, $5403, $1404, $1402, $5401
  dw $D405, $9406, $D407, $9409, $D406, $9405
  dw $140A, $D40B, $0C1B, $4C1C, $940B, $540A
  dw $940D, $540E, $0C1D, $CC1E, $140E, $D40D
HosArt_Shutter_S:
  dw $140D, $D40E, $0C1B, $4C1C, $940E, $540D
  dw $940A, $540B, $0C1D, $CC1E, $140B, $D40A
  dw $5405, $1406, $5407, $1409, $5406, $1405
  dw $9401, $D402, $D403, $9404, $9402, $D401
HosArt_Shutter_W:
  dw $140D, $D40E, $1402, $5401
  dw $940A, $540B, $D406, $9405
  dw $940F, $1410, $0C1F, $4C20
  dw $1411, $9412, $0C21, $0C22
  dw $140A, $D40B, $5406, $1405
  dw $940D, $540E, $9402, $D401
HosArt_Shutter_E:
  dw $1401, $5402, $940E, $540D
  dw $D405, $9406, $140B, $D40A
  dw $0C1F, $4C20, $5410, $D40F
  dw $0C21, $0C22, $D412, $5411
  dw $5405, $1406, $940B, $540A
  dw $9401, $D402, $140E, $D40D
HosArt_Cracked_N:
  dw $4823, $4824, $4823, $4824, $4823, $4824
  dw $C825, $8826, $C825, $8826, $C825, $8826
  dw $C827, $0828, $C829, $082A, $C827, $0828
  dw $882B, $C82C, $882D, $C830, $882B, $C82C
HosArt_Cracked_S:
  dw $082B, $482C, $082D, $4830, $082B, $482C
  dw $4827, $8828, $4829, $882A, $4827, $8828
  dw $4825, $0826, $4825, $0826, $4825, $0826
  dw $C823, $C824, $C823, $C824, $C823, $C824
HosArt_Cracked_W:
  dw $8831, $C832, $8833, $4834
  dw $8835, $4836, $0837, $C838
  dw $8831, $C832, $8839, $483A
  dw $8835, $4836, $083B, $C83C
  dw $8831, $C832, $8833, $4834
  dw $8835, $4836, $0837, $C838
HosArt_Cracked_E:
  dw $0834, $C833, $8832, $C831
  dw $8838, $4837, $0836, $C835
  dw $083A, $C839, $8832, $C831
  dw $883C, $483B, $0836, $C835
  dw $0834, $C833, $8832, $C831
  dw $8838, $4837, $0836, $C835
HosArt_Grandexit_S:
  dw $140D, $D40E, $140C, $140C, $140C, $140C, $140C, $140C, $940E, $540D
  dw $140D, $D40E, $140C, $140C, $140C, $140C, $140C, $140C, $940E, $540D
  dw $140D, $D40E, $140C, $140C, $140C, $140C, $140C, $140C, $940E, $540D
  dw $940A, $540B, $140C, $140C, $140C, $140C, $140C, $140C, $140B, $D40A
  dw $5405, $1406, $5407, $5407, $5407, $1409, $1409, $1409, $5406, $1405
  dw $9401, $D402, $D403, $D403, $D403, $9404, $9404, $9404, $9402, $D401
HosArt_StairUp_N:
  dw $1401, $5402, $5403, $1404, $1402, $5401
  dw $D405, $9406, $D407, $9409, $D406, $9405
  dw $140A, $D40B, $142E, $142F, $940B, $540A
  dw $940D, $540E, $143E, $143F, $140E, $D40D
HosArt_StairDown_N:
  dw $1401, $5402, $5403, $1404, $1402, $5401
  dw $D405, $9406, $D407, $9409, $D406, $9405
  dw $140A, $D40B, $140C, $140C, $940B, $540A
  dw $940D, $540E, $1419, $141A, $140E, $D40D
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
assert pc() <= $45BE00, "hos_timber_a DFR1 door patterns exceeded $45B700..$45BE00"
pullpc
