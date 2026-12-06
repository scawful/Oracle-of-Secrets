pushpc
org $45BE00
; The upper Estate uses its own sealed faces and Grand Exit. Other frames share the timber bank.
; The room-facing edge sits behind Link. Keep the inner jamb and lintel priority.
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
