; =========================================================
; Volatile Finale Boss Continue Checkpoint (Lane A: fortress-sanctum-gbc)
;
; Extracted from Overworld/finale_breach_portal.asm so Overworld breach
; portal logic (Lane B) and Kydreeok/Ganondorf/Beast Ganon continue
; checkpointing (Lane A) live in cleanly separated source files.
;
; Included in Bank $34 by Overworld/overworld.asm directly after
; Overworld/finale_breach_portal.asm and hooked at $028192 (Module05_LoadFile).
; =========================================================

; Volatile WRAM byte inside vanilla-unused $7EC132-$7EC13F
; (immediately after SpecialOverworld_VortexWorld = $7EC138).
FinaleContinueCheckpoint = $7EC139
!FinaleContinue_Magic    = $A5

; ---------------------------------------------------------
; Hook at $028192 (Module05_LoadFile) wrapping LoadCheckpointOrWorld.
; Entry: M=8, X=8, DB/DP unchanged.
; Armed in WRAM FinaleContinueCheckpoint ($7EC139) by
; Kydreeok_PostHealRestBeat / Kydreeok_Remnant after Song of Healing.
; On GameOver -> Continue ($010A != 0) while Kydreeok's kill flag ($7EF005
; bit 3) is set and Beast Ganon is not yet defeated (GanondorfFight != 2),
; reloads Entrance $7B (Room $0002 with underworld song bank $15 and the
; open pit plate directly into Room $0000 Ganondorf -> Beast Ganon) instead
; of kicking Link back to the Dark World overworld / Fortress entrance.
; Save & Quit / File Select ($010A == 0) clears the volatile flag and runs
; ordinary LoadCheckpointOrWorld unchanged.
FinaleContinue_LoadCheckpointOrWorld:
{
  LDA.l FinaleContinueCheckpoint : CMP.b #!FinaleContinue_Magic : BNE .pass_through
  ; Fresh file load (File Select / Save & Quit) has DEADLOAD ($010A) == 0:
  ; clear volatile checkpoint so new loads never hijack normal routing.
  LDA.w $010A : BEQ .clear_and_pass
  ; Require Kydreeok's saved kill flag (Room $0002 boss bit = $7EF005 bit 3)
  ; and Beast Ganon still undefeated (GanondorfFight != 2).
  LDA.l $7EF005 : AND.b #$08 : BEQ .clear_and_pass
  LDA.l GanondorfFight : CMP.b #$02 : BEQ .clear_and_pass

  ; Finale Continue active: run standard session resets, arm FinaleBeat, and
  ; reload Entrance $7B (Room $0002 with underworld song bank $15 + open plate
  ; directly into Room $0000 Ganondorf -> Beast Ganon).
  JSL Boat_ResetSession
  JSL ItemBindings_AdapterReset
  JSL ItemBindings_RestoreY
if !SPECIAL_OVERWORLD_NATIVE == 1
  JSL Lyra_TailEvent_MigrateSave
endif
  STZ.w GanondorfFight
  STZ.w BossReinject
  LDA.b #$60 : STA.w FinaleBeat
  LDA.b #$40 : STA.l SavedWorld
  LDA.b #$7B : STA.w $010E
  STZ.w $010F
  LDA.b #$01 : STA.w $010A    ; skip recaching nonexistent overworld exit
  STZ.w $04AA : STZ.w $04AB   ; select EntranceData ($7B), not SpawnPointData
  JML $028208                 ; LoadUnderworldRoomRebuildHUD

  .clear_and_pass
  LDA.b #$00 : STA.l FinaleContinueCheckpoint
  .pass_through
  JML LoadCheckpointOrWorld
}
