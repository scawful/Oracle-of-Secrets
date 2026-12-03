; D3 hall ambush scene and runtime phase gates (scawful, 2026-10-19).
; Driven by the existing cooperative player-control callback so the sprite
; engine never runs an arbitrary entrance warp out from under itself.
; Bank $73 does not mirror LowRAM, so D3Prison_PlayerControl binds DB=$00 and
; D3Prison_MoveGuard briefly maps Bank $73 only for .left_frames / .up_frames.

!D3Prison_GuardLead = $D3
!D3Prison_GuardRear = $D4

; C=1 while blade receipt armed the hall ambush and Link still holds Sword=2.
; Preserve P except Carry, X/Y/DB. Native DP=0. A is scratch.
D3Prison_ShouldResumeHall:
{
  PHP
  SEP #$20
  LDA.l CastleAmbushFlags : AND.b #$0F
  CMP.b #!CastleAmbush_AmbushPending : BNE .no
  LDA.l Sword : BEQ .no : CMP.b #$05 : BCS .no
  PLP : SEC : RTL
  .no
  PLP : CLC : RTL
}

; Called after Link_Main in the existing cooperative player callback.
; Preserve P, X/Y and DB; native module callback permits scratch A/DP.
D3Prison_PlayerControl:
{
  PHP
  REP #$10
  PHX : PHY : PHB
  LDA.b #$00 : PHA : PLB
  SEP #$30
  JSR D3Prison_InPlayerControl : BCS +
    JMP .done
  +
  ; An indoor load cancels any abandoned outdoor-message queue.
  LDA.b #$00 : STA.l D3Prison_ExitMessage : STA.l D3Prison_ExitMessage+1
  LDA.b $A0 : CMP.b #$56 : BEQ +
    JMP .done
  +
  JSR D3Prison_FindGuards : BCC .not_running
  JSL D3Prison_ShouldResumeHall : BCS .tick
  JMP .release
  .not_running
  JSR D3Prison_ReleaseGuards
  JSL D3Prison_ShouldResumeHall : BCS +
    JMP .done
  +
  ; $56 SW entry hall, on the way back from the blade chest (decisions.org
  ; 2026-10-18 #1, scawful 2026-11-30 "Keep it in $56"). No direction test:
  ; a pending death/continue enters from the south and must still arrest.
  LDA.b $EE : ORA.b $5D : BEQ +
    JMP .done
  +
  LDA.w $02E4 : ORA.w $0FFC : BEQ + ; another scene owns Link
    JMP .done
  +
  REP #$20
  LDA.b $22 : CMP.w #$0C20 : BCC .outside
  CMP.w #$0CE0 : BCS .outside
  LDA.b $20 : CMP.w #$0B20 : BCC .outside
  CMP.w #$0BE0 : BCS .outside
  SEP #$20
  JSR D3Prison_StageGuards : BCC .done
  .tick
  ; The pair owns these locks only after both slots have been acquired.
  LDA.b #$01 : STA.w $02E4 : STA.w $0FFC : STA.w $0FC1
  LDA.w SprTimerF, X : CMP.b #$C1 : BCS .capture
  INC.w SprTimerF, X
  LDA.w SprTimerF, X : CMP.b #$C0 : BCS .taunt
  PHY
  JSR D3Prison_MoveGuard
  PLY
  LDA.w SprTimerF, X : STA.w SprTimerF, Y
  TYX
  JSR D3Prison_MoveGuard
  BRA .done
  .taunt
  JSL D3Prison_ShowCaptureTaunt
  BRA .done
  .capture
  JSL D3Prison_Capture : BCC .release
  ; Save the current room flags and keys through the native mirror fade.
  JSR D3Prison_ReleaseGuards
  STZ.b $AE : STZ.b $AF
  LDA.b #$01 : STA.w $010A
  LDA.b #$32 : STA.w $010E
  STZ.w $010F : STZ.w $04AA : STZ.w $04AB
  JSL $02A1B1 ; Mirror_SaveRoomData -> Module07_19 -> Module05 cell profile
  BRA .done
  .release
  JSR D3Prison_ReleaseGuards
  BRA .done
  .outside
  SEP #$20
  .done
  PLB
  REP #$10
  PLY : PLX
  PLP
  RTL
}

; Both exact markers are required; ordinary blue guards never own the scene.
; C=1, X=leader, Y=rear. Called with M8/X8 and DB=$00.
D3Prison_FindGuards:
{
  LDX.b #$0F
  .lead
    LDA.w SprState, X : CMP.b #$09 : BNE .next_lead
    LDA.w SprType, X : CMP.b #$41 : BNE .next_lead
    LDA.w SprSubtype, X : CMP.b #!D3Prison_GuardLead : BEQ .find_rear
  .next_lead
    DEX : BPL .lead
  CLC : RTS
  .find_rear
  LDY.b #$0F
  .rear
    LDA.w SprState, Y : CMP.b #$09 : BNE .next_rear
    LDA.w SprType, Y : CMP.b #$41 : BNE .next_rear
    LDA.w SprSubtype, Y : CMP.b #!D3Prison_GuardRear : BEQ .found
  .next_rear
    DEY : BPL .rear
  CLC : RTS
  .found
  SEC : RTS
}

D3Prison_StageGuards:
{
  LDX.b #$0F
  .first
    LDA.w SprState, X : BEQ .have_first
    DEX : BPL .first
  CLC : RTS
  .have_first
  TXY
  .second
    DEY : BMI .no_room
    LDA.w SprState, Y : BNE .second
  PHX : PHY
  JSR D3Prison_InitGuard
  LDA.b #!D3Prison_GuardLead : STA.w SprSubtype, X
  LDA.b #$F0 : STA.w SprX, X
  LDA.b #$88 : STA.w SprY, X
  PLY : PHY : TYX
  JSR D3Prison_InitGuard
  LDA.b #!D3Prison_GuardRear : STA.w SprSubtype, X
  LDA.b #$F8 : STA.w SprX, X
  LDA.b #$98 : STA.w SprY, X
  PLY : PLX
  SEC : RTS
  .no_room
  CLC : RTS
}

D3Prison_InitGuard:
{
  LDA.b #$41 : STA.w SprType, X
  JSL $0DB818 ; native reset + properties + palette, before custom staging
  LDA.b #$09 : STA.w SprState, X
  LDA.b #$0C : STA.w SprXH, X
  LDA.b #$0B : STA.w SprYH, X
  LDA.b #$01 : STA.w SprMiscC, X : STA.w SprMiscE, X
  LDA.b #$01 : STA.w $0BA0, X ; no damage/recoil while the scene owns this guard
  LDA.b #$04 : STA.w SprGfx, X
  LDA.w $0F50, X : AND.b #$CF : ORA.b #$20 : STA.w $0F50, X ; OAM prio <= 2
  LDA.b #$FF : STA.w $0BC0, X ; not a saved room-list death slot
  STZ.w $0CBA, X : STZ.w SprFloor, X
  RTS
}

; Walk west from the $56 SW hall east door, then approach north, then hold
; before fade. Non-zero speed lets HylianGuard_TryDrawCore run its walk stride.
D3Prison_MoveGuard:
{
  LDA.w SprTimerF, X : CMP.b #$61 : BCS .north
  DEC.w SprX, X
  LDA.b #$01 : STA.w SprMiscC, X : STA.w SprMiscE, X
  LDA.b #$F8 : STA.w SprXSpeed, X
  STZ.w SprYSpeed, X
  LDA.w SprTimerF, X : LSR #3 : AND.b #$03 : TAY
  PHB : PHK : PLB : LDA.w .left_frames, Y : PLB
  STA.w SprGfx, X
  RTS
  .north
  CMP.b #$81 : BCS .hold
  LDA.w SprY, X
  BNE .no_y_borrow
    DEC.w SprYH, X
  .no_y_borrow
  DEC A
  STA.w SprY, X
  LDA.b #$03 : STA.w SprMiscC, X : STA.w SprMiscE, X
  STZ.w SprXSpeed, X
  LDA.b #$F8 : STA.w SprYSpeed, X
  LDA.w SprTimerF, X : LSR #3 : AND.b #$03 : TAY
  PHB : PHK : PLB : LDA.w .up_frames, Y : PLB
  STA.w SprGfx, X
  RTS
  .hold
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  RTS
  .left_frames
  db $04, $05, $06, $05
  .up_frames
  db $07, $08, $09, $0A
}

; Release a full or partial pair. A survivor's exact type/subtype proves
; scene ownership; ordinary room guards and unrelated locks stay untouched.
D3Prison_ReleaseGuards:
{
  LDY.b #$00
  LDX.b #$0F
  .next
  LDA.w SprType, X : CMP.b #$41 : BNE .skip
  LDA.w SprSubtype, X : CMP.b #!D3Prison_GuardLead : BEQ .owned
  CMP.b #!D3Prison_GuardRear : BNE .skip
  .owned
  STZ.w SprState, X : STZ.w SprSubtype, X
  INY
  .skip
  DEX : BPL .next
  TYA : BEQ .done
    STZ.w $02E4 : STZ.w $0FFC : STZ.w $0FC1
  .done
  RTS
}

; Module07 checks Select before Link_Main. Only pending arrest is vetoed;
; captured/reclaimed players may save normally through the cell checkpoint.
D3Prison_SelectGate:
{
  PHP
  JSL D3Prison_ShouldResumeHall : BCC .native
  JSR D3Prison_InDungeon : BCC .native
  PLP
  LDA.b #$00
  RTL
  .native
  PLP
  LDA.b $F0 : AND.b #$20
  RTL
}

; The native item handler tests SFX3C after this long call. Reject only an
; active D3 transaction; the hall itself calls native02A1B1 directly to fade.
D3Prison_MirrorGate:
{
  PHP
  SEP #$20
  JSR D3Prison_InDungeon : BCC .native
  JSL D3Prison_ShouldResumeHall : BCS .blocked
  JSL D3Prison_ShouldResumeCell : BCC .native
  .blocked
  LDA.b #$3C : STA.l $7E012E
  PLP
  RTL
  .native
  PLP
  JML $02A1B1
}

; Module08 still has the indoor room/dungeon context at this hook. Native
; stores are replayed after the transaction, leaving ordinary exits intact.
D3Prison_RecordExit:
{
  PHP
  REP #$20
  PHA
  LDA.w #$0000 : STA.l D3Prison_ExitMessage
  SEP #$20
  JSL D3Prison_CompleteEscape : BCC .native
  REP #$20
  LDA.w #!D3Prison_ExitMessageLive : STA.l D3Prison_ExitMessage
  .native
  REP #$20
  PLA
  PLP
  STZ.b $1B : STZ.w $0458
  RTL
}

; Collision65 permits Moosh elsewhere. A prison wall's tiny gap is Minish
; only during captivity. Preserve caller widths and all flags except Carry.
D3Prison_IsTinyPrisonGap:
{
  PHP
  SEP #$20
  JSR D3Prison_InDungeon : BCC .no
  LDA.l $7E00A0 : CMP.b #$65 : BEQ .room
  CMP.b #$64 : BNE .no
  .room
  JSL D3Prison_ShouldResumeCell : BCC .no
  PLP : SEC : RTL
  .no
  PLP : CLC : RTL
}

; Bank-$07 tile-$65 dispatcher helper (M=16, X=16, A = MaskForm & $00FF).
; Keeps Masks/minish_form.asm compact inside the tight $07F89D..$07FF00 window.
; Returns Carry set when Minish or unblocked Moosh may stand/cross, clear otherwise.
D3Prison_AllowMinishOrMooshTile:
{
  CMP.w #$0005 : BEQ .allow
  CMP.w #$0007 : BNE .block
if read2($1BBB71) == $069A ; Saved Shrine beach entrance.
  LDA.b $1B : AND.w #$00FF : BNE .check_prison
  LDA.b $8A : AND.w #$00FF : CMP.w #$0091 : BNE .allow
  LDA.b $22 : CMP.w #$0258 : BCC .allow
              CMP.w #$0290 : BCS .allow
  LDA.b $20 : CMP.w #$04B4 : BCC .allow
              CMP.w #$04E0 : BCC .block
  BRA .allow
  .check_prison
endif
  JSL D3Prison_IsTinyPrisonGap : BCS .block
  .allow
  SEC : RTL
  .block
  CLC : RTL
}

pushpc
org $02891B ; @hook module=Dungeons name=D3Prison_SelectGate kind=jsl target=D3Prison_SelectGate expected_m=8 expected_x=8
  JSL D3Prison_SelectGate
assert pc() == $02891F
org $07A965 ; @hook module=Dungeons name=D3Prison_MirrorGate kind=jsl target=D3Prison_MirrorGate expected_m=8 expected_x=8
  JSL D3Prison_MirrorGate
assert pc() == $07A969
org $02E4A6 ; @hook module=Dungeons name=D3Prison_RecordExit kind=jsl target=D3Prison_RecordExit expected_m=8 expected_x=8
  JSL D3Prison_RecordExit
  NOP
assert pc() == $02E4AB
pullpc
