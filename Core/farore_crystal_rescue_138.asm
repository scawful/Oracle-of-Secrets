; Farore's crystal rescue lines: replace the text of vanilla placeholder $0138
; (the D7 Lyra Ship rescue, Dungeons/d7_farore_rescue.asm !D7Farore_Msg).
; Act II story batch v2 FCRY, approved by scawful 2026-12-06 ("Yes, use it";
; decisions.org "APPROVED Act II story batch text v2 as written"). Source:
; AFS handoffs/act2_story_batch/STORY_BATCH_v2.org. Keeps $0138's
; [S:02][P:01][W:02] prefix; every line fits the 168 px text stripe.
;   1 You heard me through the / blade. I could not stay hidden / while you fought.
;   2 Kydrog's spirit fled into the / Abyss. Without me, he cannot / break the seal.
;   3 This ship is no place to talk. / Hold on!
; Bytes from `z3ed message-encode` + $7F.
; Pointer installed by MinishTutorialPointers (Core/minish_tutorials.asm).
; Lives in the Bank $6A Lyra Arrive slice (Dungeons/sky_d8_eighth_essence.asm,
; $6AF800-$6AFFFF, the D7 escape scenes' home): Bank $2F has no room left after
; the expanded messages ($2FFE00 cap), and the vanilla in-place edit is refused
; by z3ed (message-import-bundle --apply loads the ROM without the project's
; page-Tile16 admission). The renderer reads it with LDA [$04],Y, any bank.

FaroreCrystalRescue_138:
  db $7A, $02, $6D, $01, $6B, $02, $18, $28, $2E, $59, $21, $1E, $1A, $2B, $1D, $59
  db $26, $1E, $59, $2D, $21, $2B, $28, $2E, $20, $21, $59, $2D, $21, $1E, $75, $1B
  db $25, $1A, $1D, $1E, $41, $59, $08, $59, $1C, $28, $2E, $25, $1D, $59, $27, $28
  db $2D, $59, $2C, $2D, $1A, $32, $59, $21, $22, $1D, $1D, $1E, $27, $76, $30, $21
  db $22, $25, $1E, $59, $32, $28, $2E, $59, $1F, $28, $2E, $20, $21, $2D, $41, $7E
  db $73, $0A, $32, $1D, $2B, $28, $20, $51, $2C, $59, $2C, $29, $22, $2B, $22, $2D
  db $59, $1F, $25, $1E, $1D, $59, $22, $27, $2D, $28, $59, $2D, $21, $1E, $73, $00
  db $1B, $32, $2C, $2C, $41, $59, $16, $22, $2D, $21, $28, $2E, $2D, $59, $26, $1E
  db $42, $59, $21, $1E, $59, $1C, $1A, $27, $27, $28, $2D, $73, $1B, $2B, $1E, $1A
  db $24, $59, $2D, $21, $1E, $59, $2C, $1E, $1A, $25, $41, $7E, $73, $13, $21, $22
  db $2C, $59, $2C, $21, $22, $29, $59, $22, $2C, $59, $27, $28, $59, $29, $25, $1A
  db $1C, $1E, $59, $2D, $28, $59, $2D, $1A, $25, $24, $41, $73, $07, $28, $25, $1D
  db $59, $28, $27, $3E, $7F
