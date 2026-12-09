; =========================================================
; Ganondorf Keep story gates (bank $6C overworld slice, Overworld/overworld.asm)
;
; Keep route: OW $0B East Arch (tile16 (42,6), entrance row $7F) -> Ent $75
; -> room $0030 -> North Curtain -> $012C (Light World Ganondorf). Leaving
; $0030 by its south exit (exit row $4E) returns Link under the East Arch.
; decisions.org: 2026-12-06 Q1 (the LW Ganondorf fight comes before D9) and
; 2026-12-09 item 9 (Keep required; one Ent $75 entrance on OW $0B).
;
; 1. The Keep door opens once Farore is rescued (GameState >= 3, post-D7).
;    That is when the Moblin siege starts on $0B and the courtyard guard says
;    a dread power stirs in the upper keep (msg $02A5).
; 2. D9 needs the Keep won: the Maku Seed opens the $0B -> $4B breach and the
;    Fortress of Secrets only after Ganondorf falls in $012C.
; =========================================================

; ---------------------------------------------------------
; Carry Set = the Keep's Ganondorf is defeated (GanondorfKeepBossSram bit 3).
; Entry/Exit: any M/X width; preserves A, X, Y, DB and M/X; returns C.
GanondorfKeep_IsWon:
{
  PHP
  SEP #$20
  PHA
  LDA.l GanondorfKeepBossSram : AND.b #!GanondorfKeep_Won : BEQ .no
    PLA : PLP : SEC : RTL
  .no
  PLA : PLP : CLC : RTL
}

; ---------------------------------------------------------
; Carry Set = Finale breach unlocked; Carry Clear = locked.
; Unlocked by the Maku Seed once the Keep is won, by Fortress completion
; (OOSPROG bit 7) or by the opened Fortress (OW event $4B bit 5).
; Entry/Exit: M=8, X=8, DB/X/Y preserved; clobbers A.
FinaleBreach_IsUnlocked:
{
  LDA.l MakuTreeQuest : AND.b #!MakuTree_HasSeed : BEQ .no_seed
    JSL GanondorfKeep_IsWon : BCS .unlocked
  .no_seed
  LDA.l OOSPROG : AND.b #!Story_FortressComplete : BNE .unlocked
  LDA.l $7EF280+$4B : AND.b #$20 : BNE .unlocked
    CLC
    RTL
  .unlocked
  SEC
  RTL
}

; ---------------------------------------------------------
; FindEntrance gate chain (Overworld/entrances.asm), called after the real
; entrance ID is selected and before STA $010E. A=entry, M=8, X=16, DP=0.
; C=1 keeps the entry; C=0 blocks it. Preserves A, X, Y, DB and M/X.
OverworldEntrance_GateAllowed:
{
if !DISABLE_DUNGEON == 0
  JSL D3Prison_WingEntranceAllowed : BCC .blocked
endif
  JML GanondorfKeep_EntranceAllowed ; tail call: returns C to our caller
  .blocked
  RTL
}

; Blocks only the outside Keep door (Ent $75 while outdoors) before
; GameState 3; one SFX2.$3C buzz per bump (throttled by $04B8, as the
; sealed D8 and intro doors do).
GanondorfKeep_EntranceAllowed:
{
  PHP
  SEP #$20
  PHA
  CMP.b #$75 : BNE .allowed
  LDA.l $7E001B : BNE .allowed
  LDA.l GameState : CMP.b #!GameState_FaroreRescued : BCS .allowed
    LDA.l $7E04B8 : BNE .quiet
      LDA.b #$01 : STA.l $7E04B8
      LDA.b #$3C : STA.l $7E012E
    .quiet
    PLA : PLP : CLC : RTL
  .allowed
  PLA : PLP : SEC : RTL
}
