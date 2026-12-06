; Generated d3_kalyxo_prison4f DFR1 stamps & lookup (Bank $71).

pushpc
org $71BD38

D3Prison4FArt_Passage_N:
  dw $FFFE, $280C, $281C, $281B, $680C, $FFFE
  dw $080B, $083A, $0829, $4829, $483A, $480B
  dw $080E, $081E, $0827, $0827, $481E, $480E
  dw $0834, $082A, $FFFF, $FFFF, $482A, $4834
D3Prison4FArt_Passage_S:
  dw $8834, $882A, $FFFF, $FFFF, $C82A, $C834
  dw $880E, $881E, $0827, $0827, $C81E, $C80E
  dw $880B, $883A, $8829, $C829, $C83A, $C80B
  dw $FFFE, $A80C, $A81C, $A81B, $E80C, $FFFE
D3Prison4FArt_Passage_W:
  dw $FFFE, $0828, $0823, $0830
  dw $2837, $0835, $0824, $0826
  dw $283F, $0820, $0827, $FFFF
  dw $2822, $8820, $0827, $FFFF
  dw $A837, $8835, $8824, $8826
  dw $FFFE, $8828, $8823, $8830
D3Prison4FArt_Passage_E:
  dw $4830, $4823, $4828, $FFFE
  dw $4826, $4824, $4835, $6837
  dw $FFFF, $0827, $4820, $683F
  dw $FFFF, $0827, $C820, $6822
  dw $C826, $C824, $C835, $E837
  dw $C830, $C823, $C828, $FFFE
D3Prison4FDoor_PatternLookup:
  dw $2716, D3Prison4FArt_Passage_N
  dw $28F6, D3Prison4FArt_Passage_N
  dw $272E, D3Prison4FArt_Passage_N
  dw $29F0, D3Prison4FArt_Passage_S
  dw $2BB8, D3Prison4FArt_Passage_S
  dw $2A08, D3Prison4FArt_Passage_S
  dw $2C6A, D3Prison4FArt_Passage_W
  dw $2E02, D3Prison4FArt_Passage_W
  dw $2C82, D3Prison4FArt_Passage_W
  dw $2E6A, D3Prison4FArt_Passage_E
  dw $3002, D3Prison4FArt_Passage_E
  dw $2E82, D3Prison4FArt_Passage_E
  dw $FFFF
assert pc() <= $71C000, "d3_prison4f_door_patterns.asm exceeded $71BD38-$71BFFF"
pullpc
