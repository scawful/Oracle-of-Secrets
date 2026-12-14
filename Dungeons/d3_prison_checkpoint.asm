; Captured death/continue returns to cell65 (scawful, 2026-10-19).
; Restart the unfinished escape unarmed; retain the backed-up blade for its
; table actor. The cold file load cannot depend on the previous room or $1B.

; C=1 for captured or reclaimed, but not escaped/pending/malformed states.
; Native mode, DP=0; preserve P except C, X/Y/DB/SP. A is scratch.
D3Prison_ShouldResumeCell:
{
  PHP
  SEP #$20
  LDA.l CastleAmbushFlags : AND.b #$07
  CMP.b #!CastleAmbush_HasBeenCaptured : BNE .no
  LDA.l CastleAmbushFlags : AND.b #!CastleAmbush_SwordMask
  LSR #4
  BEQ .no
  CMP.b #$05 : BCS .no
  LDA.l Sword : CMP.b #$05 : BCS .no ; includes smith-held $FF
  PLP
  SEC
  RTL
  .no
  PLP
  CLC
  RTL
}

; Object_KeyBlock enters inside OpenItemChest with M16/X16, DP0 and its
; PHB/PHA/PHY still on the stack. Preserve X/Y/DB and return through the native
; exits that unwind that stack; never RTL from this long-jump replacement.
; Only cell65 in D3 is sealed for a valid unfinished captured transaction.
D3Prison_CellKeyBlockGate:
{
  LDA.l $7E00A0 : CMP.w #$0065 : BNE .ordinary
  LDA.l $7E001B : AND.w #$00FF : CMP.w #$0001 : BNE .ordinary
  LDA.l $7E040C : AND.w #$00FF : CMP.w #$0010 : BNE .ordinary
  JSL D3Prison_ShouldResumeCell : BCS .denied
  .ordinary
  LDA.l $7EF36F : AND.w #$00FF : BEQ .denied
  LDA.l $7EF36F
  DEC A
  STA.l $7EF36F
  JML $01EBA6 ; .open_big_key_lock: set room flag and redraw
  .denied
  JML $01EBE1 ; .cannot_open_big_key_lock: unwind and return Carry clear
}

; Restart only a valid unfinished escape. Keep the backed-up sword and bit80;
; do not recapture (which would replace the backup with the current sword).
; Idempotent for already-unarmed Link. Eligibility remains read-only above.
D3Prison_RestartEscape:
{
  PHP
  SEP #$20
  JSL D3Prison_ShouldResumeCell : BCC .no
  LDA.l CastleAmbushFlags : AND.b #$F7
  STA.l CastleAmbushFlags
  LDA.b #$00 : STA.l Sword
  PLP
  SEC
  RTL
  .no
  PLP
  CLC
  RTL
}

; Accepted Game Over choice / Module17 Save & Quit, before SaveGameFile.
; Replay native cleanup first: its STA $005E consumes incoming A.
D3Prison_RestartBeforeSave:
{
  JSL $0BFFBF ; ResetSomeThingsAfterDeath
  PHP
  REP #$20
  PHA
  JSL D3Prison_RestartEscape
  REP #$20
  PLA
  PLP
  RTL
}

; Common regular/spawn entrance join, before drawing/header/sprite loading.
; Native M8/X16, DB02, DP0. Replace LDA80/STA45 and return with that A/N/Z.
D3Prison_ApplyCellProfile:
{
  PHP
  LDA.b $10 : CMP.b #$05 : BNE .native
  ; Guard #043: never hijack Eon Abyss (SavedWorld!=0) or non-Castle Mirror warps
  ; into Light World cell $065. Underworld_LoadEntrance already loaded $040C/$010E.
  LDA.l SavedWorld : BNE .native
  LDA.l $7E040C : CMP.b #$10 : BNE .native
  REP #$20
  LDA.l $7E010E : CMP.w #$0032
  SEP #$20
  BNE .native
  JSL D3Prison_ShouldResumeCell : BCS .apply
  .native
  PLP
  LDA.b #$80 : STA.b $45
  RTL
  .apply
  JSL D3Prison_RestartEscape ; also repair older reclaimed saves on cold load
  PHB
  PEA $7E7E : PLB : PLB
  REP #$20
  LDA.w #$0032 : STA.w $010E ; runtime exit bookkeeping, not saved SpawnPoint
  LDA.w #$0065 : STA.b $A0 : STA.w $048E
  LDA.w #$0CD0
  STA.b $E8 : STA.b $E6 : STA.w $0122 : STA.w $0124
  ; Keep Link at screenX120 while exposing the neighboring cell to the east.
  LDA.w #$0A58
  STA.b $E2 : STA.b $E0 : STA.w $011E : STA.w $0120
  LDA.w #$0A00 ; room bounds stay fixed while the current scroll moves
  STA.w $0608 : STA.w $060A : STA.w $060C
  ; Shifted room65 layout: tile26,35, inside the shared cell.
  LDA.w #$0D18 : STA.b $20
  LDA.w #$0AD0 : STA.b $22
  ; $0618/A are vertical: shift -0040 with Y scroll; $061C/E keep X bounds.
  LDA.w #$0147 : STA.w $0618
  LDA.w #$0149 : STA.w $061A
  LDA.w #$00D7 : STA.w $061C
  LDA.w #$00D9 : STA.w $061E
  LDA.w #$01F8 : STA.b $EC
  LDA.w #$1DEE : STA.w $0696
  LDA.w #$0000
  STA.w $0698 : STA.w $0610 : STA.w $0614 : STA.w $04AA
  LDA.w #$0110 : STA.w $0612
  LDA.w #$0100 : STA.w $0616
  ; Entrance32's full camera bounds translated one room row (+0200 Y).
  LDA.w #$0D00 : STA.w $0600
  LDA.w #$0C00 : STA.w $0602
  LDA.w #$0D10 : STA.w $0604 : STA.w $0606
  LDA.w #$0B00 : STA.w $060E
  SEP #$20
  LDA.b #$00
  STA.b $2F : STA.b $A4 : STA.b $6C
  STA.b $EE : STA.w $0476
  STA.b $A9
  ; Cell65 layout7 is wide and tall; Module05 does not recalculate this.
  LDA.b #$02 : STA.b $A6 : STA.b $A7 : STA.b $AA
  ; Oracle main02 matches the vanilla Zelda cell sheets (vanilla main04).
  LDA.b #$02 : STA.w $0AA1
  LDA.b #$10 : STA.w $0132 : STA.w $040C
  PLB
  PLP
  LDA.b #$80 : STA.b $45
  RTL
}

; Module05 checkpoint resume (moved from Bank $34 Overworld/goron_checkpoint.asm).
; M8/X8, DB/DP unchanged. C=1: caller JMLs $028208 (LoadUnderworldRoomRebuildHUD);
; C=0: fall through to Spawn_GoronCheckpoint / native load. A is scratch.
D3Prison_TryResumeLoadCheckpoint:
{
  PHP
  SEP #$20
  ; Guard #043: never hijack Eon Abyss / Dark World loads or in-dungeon Mirror
  ; warps in other dungeons into Light World Kalyxo Castle prison.
  JSR .can_resume : BCC .not_pending
  JSL D3Prison_ShouldResumeCell : BCC .not_captured
    LDA.b #$32
    BRA .arm_entrance
  .not_captured
  JSL D3Prison_ShouldResumeHall : BCC .not_pending
    LDA.b #$28
    BRA .arm_entrance
  .not_pending
  ; Spawn_Prison is a saved selector, not an entrance number. Its vanilla
  ; record still names room80. Only an unfinished capture owns entrance32.
  LDA.l SpawnPoint : CMP.b #!Spawn_Prison : BNE .no
  LDA.l CastleAmbushFlags
  AND.b #(!CastleAmbush_HasBeenCaptured|!CastleAmbush_HasEscaped)
  CMP.b #!CastleAmbush_HasBeenCaptured : BEQ .captured_prison
    LDA.b #!Spawn_Sanctuary : STA.l SpawnPoint
    BRA .no
  .captured_prison
    JSR .can_resume : BCC .no
    LDA.b #$32
  .arm_entrance
    STA.l $7E010E
    LDA.b #$01 : STA.l $7E010A ; Skip recaching a nonexistent overworld exit
    LDA.b #$00
    STA.l $7E010F
    STA.l $7E04AA
    STA.l $7E04AB              ; Select EntranceData, not SpawnPointData
    PLP
    SEC
    RTL
  .no
    PLP
    CLC
    RTL
  .can_resume
    LDA.l SavedWorld : BNE .disallow
    LDA.l $7E001B : BEQ .allow
      LDA.l $7E040C : BEQ .allow
      CMP.b #$10 : BEQ .allow
      CMP.b #$FF : BEQ .allow
    .disallow
    CLC : RTS
    .allow
    SEC : RTS
}

pushpc
org $09F540 ; @hook module=Dungeons name=D3Prison_RestartBeforeSave kind=jsl target=D3Prison_RestartBeforeSave expected_m=8 expected_x=8
  JSL D3Prison_RestartBeforeSave
assert pc() == $09F544
org $02DADB ; @hook module=Dungeons name=D3Prison_ApplyCellProfile kind=jsl target=D3Prison_ApplyCellProfile expected_m=8 expected_x=16
  JSL D3Prison_ApplyCellProfile
assert pc() == $02DADF
pullpc

