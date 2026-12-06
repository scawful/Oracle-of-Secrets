; Watch-log completion grants the existing Sky Soaring destination token.
; Included by default with Special Overworld Soaring. Default target is bound
; to the approved Garrison Owl Sky Soaring message ($0287, decisions.org
; 2026-11-15). Callers/tests may override to $FFFF to verify zero-emission
; unbound behavior. $0000-$000A are engine/save/choice helpers, never targets.
!SKY_SOARING_WATCH_LOG_MESSAGE ?= $0287

if !SKY_SOARING_WATCH_LOG_MESSAGE != $FFFF
assert !SKY_SOARING_WATCH_LOG_MESSAGE >= $000B && !SKY_SOARING_WATCH_LOG_MESSAGE < $FFFF, "Sky watch log needs an explicit non-helper message binding"

; Native initialization clears $1CD0-$1CEF once per conversation. $1CEB is
; otherwise unused (Core/ram.asm JUNK_7E1CEB); choice-helper reparses do NOT
; clear it. It is transient message state, not a new saved progression flag.
; 00=unrelated, 01=original watch log, 02=its terminator acknowledged.
SkyWatchLog_State = $7E1CEB

pushpc
assert read4($0EC4A4) == $7FA930C2 && read1($0EC4A8) == $38, "Watch-log text initialization ABI moved"
org $0EC4A4 ; @hook module=Items name=SkyWatchLog_Initialize kind=jml target=SkyWatchLog_Initialize
  JML SkyWatchLog_Initialize
  NOP
assert pc() == $0EC4A9

assert read4($0ED275) == $D48D04A9 && read1($0ED279) == $1C, "Watch-log terminator ABI moved"
org $0ED275 ; @hook module=Items name=SkyWatchLog_Acknowledge kind=jml target=SkyWatchLog_Acknowledge
  JML SkyWatchLog_Acknowledge
  NOP
assert pc() == $0ED27A

assert read4($0ECA61) == $641CD89C && read1($0ECA65) == $11, "Watch-log finalization ABI moved"
org $0ECA61 ; @hook module=Items name=SkyWatchLog_Finalize kind=jml target=SkyWatchLog_Finalize
  JML SkyWatchLog_Finalize
  NOP
assert pc() == $0ECA66
pullpc

SkyWatchLog_Initialize:
{
  ; Native $0EC4A4: M8/X8, DBR=$0E, DP=0; indexes preserved until the
  ; displaced REP makes them 16-bit. Save C/V across the identity comparisons.
  PHP
  STZ.w $1CEB
  LDA.b $10 : CMP.b #$0E : BNE .done
  LDA.b $11 : CMP.b #$02 : BNE .done
  LDA.b $1B : BNE .done
  LDA.w $010C : CMP.b #$0B : BNE .done
  REP #$20
  LDA.w $1CF0 : CMP.w #!SKY_SOARING_WATCH_LOG_MESSAGE : BNE .done
  SEP #$20
  LDA.b #$01 : STA.l SkyWatchLog_State
  .done
  PLP
  REP #$30 : LDA.w #$387F ; displaced initialization, including N/Z/M/X
  JML $0EC4A9
}

SkyWatchLog_Acknowledge:
{
  ; Only RenderText_Terminate reaches this after its delay and final input.
  ; Choice accept/refuse closes via other sites, so it cannot qualify a read.
  ; Entry M8/X8, DBR=$0E, DP=0; displaced LDA supplies the outgoing A/N/Z.
  PHP
  LDA.l SkyWatchLog_State : CMP.b #$01 : BNE .done
  LDA.b #$02 : STA.l SkyWatchLog_State
  .done
  PLP
  LDA.b #$04 : STA.w $1CD4
  JML $0ED27A
}

SkyWatchLog_Finalize:
{
  ; Native window cleanup, M8/X8, DBR=$0E, DP=0. Preserve A/P/X/Y/DBR;
  ; restore both displaced clears before its normal module-return sequence.
  ; Never read $1CF0 here: native choice drawing reuses it for $09/$0A, etc.
  PHP : PHA
  LDA.l SkyWatchLog_State : PHA
  STZ.w $1CEB             ; consume on every close, including refusal
  PLA : CMP.b #$02 : BNE .done
  LDA.b $10 : CMP.b #$0E : BNE .done
  LDA.b $11 : CMP.b #$02 : BNE .done
  LDA.b $1B : BNE .done
  LDA.w $010C : CMP.b #$0B : BNE .done
  LDA.l SkySoaringLearned : CMP.b #!SKY_SOARING_LEARNED : BEQ .done
  LDA.b #!SKY_SOARING_LEARNED : STA.l SkySoaringLearned
  .done
  PLA : PLP
  STZ.w $1CD8 : STZ.b $11
  JML $0ECA66
}
assert pc() <= $2BE000, "Watch-log lifecycle code reached the D8 boss owner"
endif

; =========================================================
; Garrison Owl ($8B) Sky Soaring Unlock Helper (Bank $6A)
; Grants SkySoaringLearned ($7EF3B2 = $A5) when Song of Soaring
; ($7EF34C >= 4) is owned, with NO Sword Lv4 guard (decisions.org:280-302).
; Entry/Exit: M/X preserved. Returns C=1 if owned/granted, C=0 if missing Soaring.
; =========================================================
if defined("ENABLE_SKY_OVERWORLD_ROUTE") || defined("SKY_WATCH_LOG_GARRISON_HELPER")
pushpc
org $6A9000
SkyWatchLog_GrantFromGarrisonOwl:
{
  PHP
  SEP #$30
if defined("OCARINA_SONGS_ENGINE_INCLUDED")
  LDA.b #$03 : JSL Ocarina_SongLearned_Bank6A : BCC .no_song
else
  LDA.l $7EF34C : CMP.b #$04 : BCC .no_song ; Flute ($7EF34C) >= 4 -> Song of Soaring owned
endif
  LDA.l SkySoaringLearned : CMP.b #!SKY_SOARING_LEARNED : BEQ .learned
    LDA.b #!SKY_SOARING_LEARNED : STA.l SkySoaringLearned
    LDA.b #$3E : STA.l $7E012E            ; centered Song of Soaring jingle on first Sky unlock
  .learned
  PLP
  SEC
  RTL
  .no_song
  PLP
  CLC
  RTL
}
assert pc() <= $6A9100
pullpc
endif
