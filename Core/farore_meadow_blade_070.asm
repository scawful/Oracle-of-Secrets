; Farore's Meadow Blade line: replaces vanilla message $070 (the $56 big chest
; receipt in Kalyxo Castle). Option 1 "Voice from afar" from D3_TEXT_DRAFT_2026-11-30,
; picked by scawful 2026-11-30 ("1: Voice from afar (Recommended)"; decisions.org).
; Her location stays vague until D7; the blade's full-health light bursts are named.
;   1 [L]... can you hear me? / It is Farore. My voice / reaches you, not my hand.
;   2 That blade was forged to / hold the light. While your / heart is whole, it will
;   3 strike from afar. Keep / going, [L]. I am waiting.
; Speed/position codes copy vanilla $070. Bytes from `z3ed message-encode` + $7F.
; Pointer installed by MinishTutorialPointers (Core/minish_tutorials.asm).

FaroreMeadowBlade_070:
  db $6B, $02, $7A, $03, $6A, $41, $41, $41, $59, $1C, $1A, $27, $59, $32, $28, $2E
  db $59, $21, $1E, $1A, $2B, $59, $26, $1E, $3F, $75, $08, $2D, $59, $22, $2C, $59
  db $05, $1A, $2B, $28, $2B, $1E, $41, $59, $0C, $32, $59, $2F, $28, $22, $1C, $1E
  db $76, $2B, $1E, $1A, $1C, $21, $1E, $2C, $59, $32, $28, $2E, $42, $59, $27, $28
  db $2D, $59, $26, $32, $59, $21, $1A, $27, $1D, $41, $7E, $73, $13, $21, $1A, $2D
  db $59, $1B, $25, $1A, $1D, $1E, $59, $30, $1A, $2C, $59, $1F, $28, $2B, $20, $1E
  db $1D, $59, $2D, $28, $73, $21, $28, $25, $1D, $59, $2D, $21, $1E, $59, $25, $22
  db $20, $21, $2D, $41, $59, $16, $21, $22, $25, $1E, $59, $32, $28, $2E, $2B, $73
  db $21, $1E, $1A, $2B, $2D, $59, $22, $2C, $59, $30, $21, $28, $25, $1E, $42, $59
  db $22, $2D, $59, $30, $22, $25, $25, $7E, $73, $2C, $2D, $2B, $22, $24, $1E, $59
  db $1F, $2B, $28, $26, $59, $1A, $1F, $1A, $2B, $41, $59, $0A, $1E, $1E, $29, $73
  db $20, $28, $22, $27, $20, $42, $59, $6A, $41, $59, $08, $59, $1A, $26, $59, $30
  db $1A, $22, $2D, $22, $27, $20, $41, $7F
