; Private reservoir/service bay and one-time inlet. Default off.
; Preserve legacy bits01/02.08 retains the earlier maintenance-latch meaning;
; 220/221 prototype04/08 saves do not grant inlet10 until a new High release.
!D4Water_High = $04
!D4Water_Latch = $08
!D4Water_Inlet = $10

pushpc
org $018745 ; @hook module=Dungeons name=D4Water_SelectObjects kind=jsl target=D4Water_SelectObjects expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=12
  assert read1($018745) == $BF && read2($018749) == $B885
  assert read1($01874B) == $BF && read2($01874F) == $B785
  !D4Water_ObjectTable = read3($01874C)
  assert read3($018746) == !D4Water_ObjectTable+1
  JSL D4Water_SelectObjects
  NOP #8
assert pc() == $018751

; LoadRoom restores the ROM-table pointer after drawing the shared layout.
; Select again here so the object lists use the same state as the floor header.
; M16/X16, D0, X=room*3; selector preserves X/Y/DBR and returns M16/X16.
org $01883E ; @hook module=Dungeons name=D4Water_SelectObjectLists kind=jsl target=D4Hub_RecoverBeforeRoomLoad expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=12
  assert read4($01883E) == $1F8001BF && read2($018842) == $B885
  assert read4($018844) == $1F8000BF && read2($018848) == $B785
  assert read3($01883F) == !D4Water_ObjectTable+1
  assert read3($018845) == !D4Water_ObjectTable
  ; This mandatory LoadRoom path still owns the old actors and ROOMCOPY.
  ; Recover custody after shared layout drawing, before native sprite reset.
  JSL D4Hub_RecoverBeforeRoomLoad
  JSL D4Water_SelectObjects
  if defined("OOSR2_DEFINED")
    JSL OOSR2_SelectObjects
  else
    NOP #4
  endif
assert pc() == $01884A


; Native correct/wrong pull-switch bounce. Preserve all non-hub behavior.
org $06C003 ; @hook module=Dungeons name=D4Hub_ManualSwitch kind=jsl target=D4Hub_ManualSwitch expected_m=8 expected_x=8 protected_size=4
  assert read4($06C003) == $05D6BC22
  JSL D4Hub_ManualSwitch
assert pc() == $06C007

; Native down-pull input gate: LDA F2 / BPL +22 / LDA F0.
; The following AND03/BNE no_pull stays native; denied input returns03.
org $05D9F3 ; @hook module=Dungeons name=D4Hub_ManualInput kind=jsl target=D4Hub_ManualInput expected_m=8 expected_x=8 protected_size=6
  assert read4($05D9F3) == $2210F2A5 && read2($05D9F7) == $F0A5
  JSL D4Hub_ManualInput
  NOP #2
assert pc() == $05D9F9

; Vanilla drops follower09 before death/SaveQuit serialization. Earlier06/0D/0A
; branches still target09F558; this replaces only CMP09/BNE keep.
org $09F554 ; @hook module=Dungeons name=D4Hub_SaveFollower kind=jml target=D4Hub_SaveFollower expected_m=8 expected_x=8 protected_size=4
  assert read4($09F554) == $06D009C9, "Native follower09 purge moved"
  JML D4Hub_SaveFollower
assert pc() == $09F558

; Module07_15_WarpPad step $01 ($0296AC) and step $0D ($0296EC) drive the
; Warp Pad hardware mosaic ($2106 via $94/$95/$7EC011). Suppress mosaic only
; for Room $25's same-room valve reload ($A0 == $0025 && $A2 == $0025) so the
; paired valve fades cleanly without a warp-pad mosaic wipe, while all real
; warp pads and dream warps retain exact vanilla mosaic behavior.
org $0296AC ; @hook module=Dungeons name=D4Water_WarpFadeOut kind=jml target=D4Water_WarpFadeOut expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=7
  assert read3($0296AC) == $C2E420 && read4($0296AF) == $7EC011AF
  assert read4($0296B3) == $95850309 && read3($0296B7) == $A2A04C
  assert read4($02A2A0) == $00E91422
  JML D4Water_WarpFadeOut
  NOP #3
assert pc() == $0296B3

org $0296EC ; @hook module=Dungeons name=D4Water_WarpFadeIn kind=jml target=D4Water_WarpFadeIn expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=7
  assert read4($0296EC) == $7EC007AF && read3($0296F0) == $0D904A
  assert read4($029700) == $948509A9 && read3($02970C) == $A2A04C
  JML D4Water_WarpFadeIn
  NOP #3
assert pc() == $0296F3

org $508000
D4Water_Start:
; Slot is explicitly reserved in allocation_ownership.json, not graphics padding.
for d4_preimage = $508000..$50A000
  assert read1(!d4_preimage) == $00, "D4 water slot preimage is occupied"
endfor

D4Water_SelectObjects:
{
  ; Entry D=0, M16/X16; X=room*3. Preserve X/Y/DBR and reproduce pointer result.
  LDA.l $7E00A0 : CMP.w #$0025 : BEQ .dam
  CMP.w #$0026 : BEQ .reservoir
  CMP.w #$0037 : BEQ .spillway
  CMP.w #$0036 : BEQ .center_pool
  .original
  LDA.l !D4Water_ObjectTable+1,X : STA.b $B8
  LDA.l !D4Water_ObjectTable,X : STA.b $B7
  RTL
  .dam
  SEP #$20
  STZ.b $AD ; still water in both states; inherited effect03 adds a left current
  LDA.l WaterGateStates : AND.b #!D4Water_High : BEQ .dam_low
  REP #$20
  LDA.w #D4Water25High>>8 : STA.b $B8
  LDA.w #D4Water25High : STA.b $B7
  RTL
  .dam_low
  STZ.b $AD
  REP #$20
  LDA.w #D4Water25Low>>8 : STA.b $B8
  LDA.w #D4Water25Low : STA.b $B7
  RTL
  .reservoir
  SEP #$20
  LDA.l WaterGateStates : AND.b #!D4Water_High : BEQ .reservoir_low
  REP #$20
  LDA.w #D4Water26High>>8 : STA.b $B8
  LDA.w #D4Water26High : STA.b $B7
  RTL
  .reservoir_low
  REP #$20
  LDA.w #D4Water26Low>>8 : STA.b $B8
  LDA.w #D4Water26Low : STA.b $B7
  RTL
  .spillway
  SEP #$20
  LDA.l WaterGateStates : AND.b #!D4Water_Inlet : BNE .spill_open
  REP #$20
  LDA.w #D4Water37Closed>>8 : STA.b $B8
  LDA.w #D4Water37Closed : STA.b $B7
  RTL
  .spill_open
  REP #$20
  JMP .original ; restore the original flooded room, not another water state
  .center_pool
  ; Tail-call living-water table ($036 drained when Plug36 bit set).
  JML D4LivingWater_SelectRoom

}

D4Water_PlayerControl:
    JSL DreamReturn_PlayerControl
  JSL D4Water_Tick
  JSL JabuWater_Tick
if defined("GBC_DUNGEON_MECH_DEFINED")
  JSL GbcMech_Tick
endif
  JSL D4Rotunda_Tick
if !ENABLE_D4_LIVING_WATER_ROOMS == 1
  JSL D4LivingWater_Tick
endif
  RTL

D4Water_Tick:
{
  ; Called after Link_Main. No input handling during transitions, menus or dives.
  PHP : REP #$30
  PHA : PHX : PHY : PHB : PHD
  LDA.w #$0000 : TCD
  SEP #$20
  LDA.b #$7E : PHA : PLB
  LDA.b $10 : CMP.b #$07 : BNE .done_near
  LDA.b $11 : ORA.w $02E4 : ORA.w $0FFC : BNE .done_near
  REP #$20
  LDA.b $A0 : CMP.w #$0025 : BNE +
  JMP .dam
  +
  CMP.w #$0026 : BEQ .collision_only
  CMP.w #$0037 : BNE +
if !ENABLE_D4_LIVING_WATER_ROOMS == 1
    JSL DiveGate_Room37_Tick
    JMP .done
else
    JMP .collision_only
endif
  +
if !ENABLE_D4_LIVING_WATER_ROOMS == 1
  CMP.w #$0045 : BNE .done_near
    JSL DiveGate_Room45_Tick
    JMP .done
endif
  .done_near
  JMP .done
  .collision_only
  JSR D4Water_ApplyCollision
  JMP .done
  .dam
  JSR D4Water_ApplyCollision
  JSR D4Hub_ReconcileRemotePose
  JMP .done
  .done
  REP #$30
  PLD : PLB : PLY : PLX : PLA : PLP
  RTL
}

; M16/X16, D0/DBR7E from Tick. Preserve its DP scratch, leave M16/X16.
; One native collision cell is a load sentinel, avoiding a full replay per frame.
; Each table starts with a deliberate native-load control cell; the focused
; native caller checks every run, not just this fast-path sentinel.
D4Water_ApplyCollision:
{
  LDA.b $08 : PHA
  LDA.b $0A : PHA
  LDA.b $0C : PHA
  LDA.b $A0 : CMP.w #$0025 : BNE .check26
  SEP #$20
  LDA.l WaterGateStates : AND.b #!D4Water_High : BEQ .low25
  REP #$20
  LDA.w #D4Water25HighCollision : BRA .pointer
  .low25
  REP #$20
  LDA.w #D4Water25LowCollision : BRA .pointer
  .check26
  CMP.w #$0026 : BNE .room37
  SEP #$20
  LDA.l WaterGateStates : AND.b #!D4Water_High : BEQ .low26
  JMP .done ; High26 keeps freshly loaded native collision
  .low26
  REP #$20
  LDA.w #D4Water26LowCollision : BRA .pointer
  .room37
  SEP #$20
  LDA.l WaterGateStates : AND.b #!D4Water_Inlet : BEQ .closed37
  JMP .done ; open37 uses the original stream and native collision unchanged
  .closed37
  REP #$20
  LDA.w #D4Water37ClosedCollision
  .pointer
  STA.b $08
  SEP #$20
  LDA.b #$50 : STA.b $0A
  REP #$20
  LDY.w #$0000
  ; A terminator-only profile owns no collision writes. Check before the
  ; first-run sentinel reads offset+3 or uses $FFFF as a collision index.
  LDA.b [$08],Y : CMP.w #$FFFF : BEQ .done
  TAX
  LDY.w #$0003
  SEP #$20
  LDA.b [$08],Y : CMP.l $7F2000,X : BEQ .done
  REP #$20
  LDY.w #$0000
  .next
  LDA.b [$08],Y : CMP.w #$FFFF : BEQ .done
  TAX : INY #2
  LDA.b [$08],Y : STA.b $0C
  INY #2
  SEP #$20
  .run
  LDA.b $0D : STA.l $7F2000,X
  INX : DEC.b $0C : BNE .run
  REP #$20
  BRA .next
  .done
  REP #$30
  PLA : STA.b $0C
  PLA : STA.b $0A
  PLA : STA.b $08
  RTS
}
D4Water26LowCollision: incbin "Data/Rooms/d4_water/26-low-collision.bin"
D4Water25LowCollision:  incbin "Dungeons/generated/d4_water/25-low-collision.bin"
D4Water25HighCollision: incbin "Dungeons/generated/d4_water/25-high-collision.bin"
D4Water37ClosedCollision:
  ; Generated inlet runs (8 entries), without their $FFFF terminator.
  assert filesize("Data/Rooms/d4_water/37-closed-collision.bin") == $22
  incbin "Data/Rooms/d4_water/37-closed-collision.bin":0..$20
  ; $038 W2 -> $037 landing (DECIDED delegated, 2026-12-05): a swimming Link
  ; arrives at (456,400) under the east door, above the pool's COLMAPB rim.
  ; Open the rim corner to deep water so he can swim into the pool lane and
  ; climb the x48-49 steps. Same cells as the ROM's open-state C9 (55,51) L1;
  ; the closed state loads 37-closed.bin, which has no native editor yet.
  dw $1CF7 : db $04, $08 ; COLMAPB row 51, x55-58
  dw $1D3A : db $01, $08 ; (58,52)
  dw $1D7A : db $01, $08 ; (58,53)
  dw $1DBA : db $01, $08 ; (58,54)
  dw $FFFF

; Room $26 d4-polish (#9): resize Ceiling 0xC0 (24,29) s13->s14 ($75->$76)
; and Floor 3 0xC5 (24,49) s12->s13 ($C4->$C5) in both water-state streams
; (matches editable $26; 26-{low,high}.bin have no native z3ed editor yet).
; $26 rim walls (scawful 2026-12-06, "dont add those walls / just remove
; them"): both streams skip bin offsets $128..$136, the last five L0 records
; that c93cb8c83 added and the saved Yaze room does not have:
;   061 (48,37) s2, 001 (44,41) s2, 061 (48,40) s1, 104 (48,41), 106 (40,41).
; The L0 terminator at $137 and everything after it stay as they play.
macro D4Water26_AssertRimWalls(bin)
  assert readfile3("<bin>", $128) == $6196C0, "26 rim wall 061 (48,37) moved"
  assert readfile3("<bin>", $12B) == $01A6B0, "26 rim wall 001 (44,41) moved"
  assert readfile3("<bin>", $12E) == $61A1C0, "26 rim wall 061 (48,40) moved"
  assert readfile3("<bin>", $131) == $440AFF, "26 rim wall 104 (48,41) moved"
  assert readfile3("<bin>", $134) == $468AFE, "26 rim wall 106 (40,41) moved"
  assert readfile2("<bin>", $137) == $FFFF, "26 L0 terminator moved"
endmacro
%D4Water26_AssertRimWalls("Data/Rooms/d4_water/26-low.bin")
%D4Water26_AssertRimWalls("Data/Rooms/d4_water/26-high.bin")
D4Water26Low:
  assert filesize("Data/Rooms/d4_water/26-low.bin") == $1B5
  incbin "Data/Rooms/d4_water/26-low.bin":$0..$3
  db $76 ; off $003: 0xC0 (24,29) s13 ($75) -> s14 ($76)
  incbin "Data/Rooms/d4_water/26-low.bin":$4..$6C
  db $C5 ; off $06C: 0xC5 (24,49) s12 ($C4) -> s13 ($C5)
  incbin "Data/Rooms/d4_water/26-low.bin":$6D..$128
  incbin "Data/Rooms/d4_water/26-low.bin":$137..$1B5
assert pc() == D4Water26Low+$1B5-$F
; $26 HIGH stray water stair (scawful 2026-12-06, "Pull it now"): with the
; rim walls gone, the HIGH-only C9 water tile and 0x133 water stair at (40,41)
; sit on open floor. The HIGH stream also skips bin offsets $1A5..$1A7 (last
; L1 record, C9) and $1B0..$1B2 (L2 record, 0x133). 26-low.bin has neither.
assert readfile3("Data/Rooms/d4_water/26-high.bin", $1A5) == $C9A4A0, "26 high stray C9 (40,41) moved"
assert readfile3("Data/Rooms/d4_water/26-high.bin", $1B0) == $738AFE, "26 high stray 0x133 (40,41) moved"
D4Water26High:
  assert filesize("Data/Rooms/d4_water/26-high.bin") == $1BB
  incbin "Data/Rooms/d4_water/26-high.bin":$0..$3
  db $76 ; off $003: 0xC0 (24,29) s13 ($75) -> s14 ($76)
  incbin "Data/Rooms/d4_water/26-high.bin":$4..$6C
  db $C5 ; off $06C: 0xC5 (24,49) s12 ($C4) -> s13 ($C5)
  incbin "Data/Rooms/d4_water/26-high.bin":$6D..$128
  incbin "Data/Rooms/d4_water/26-high.bin":$137..$1A5 ; skip $1A5..$1A7: stray C9 (40,41) L1
  incbin "Data/Rooms/d4_water/26-high.bin":$1A8..$1B0 ; skip $1B0..$1B2: stray 0x133 water stair (40,41) L2
  incbin "Data/Rooms/d4_water/26-high.bin":$1B3..$1BB
assert pc() == D4Water26High+$1BB-$F-6
D4Water25Low:  incbin "Dungeons/generated/d4_water/25-low.bin"
D4Water25High: incbin "Dungeons/generated/d4_water/25-high.bin"
D4Water37Closed: incbin "Data/Rooms/d4_water/37-closed.bin"
D4Water36Drained:
  assert filesize("Data/Rooms/d4_water/36-drained.bin") == $14B
  incbin "Data/Rooms/d4_water/36-drained.bin"
assert D4HubContactsBound == 1, "Enabled D4 hub requires generated accepted contacts"
; Same existing state/save/reload operations, now owned by completed manual04.
; D0/DBR7E, M8 entry, A/X scratch; both callers restore their own entry status.
D4Water_ToggleAndReload:
{
  LDA.l WaterGateStates : EOR.b #!D4Water_High
  BIT.b #!D4Water_High : BEQ .store_water
  ORA.b #!D4Water_Inlet ; monotonic: lowering never clears the released inlet
  .store_water
  STA.l WaterGateStates
  LDA.b #$25 : STA.w $012F
  LDA.b #$38 : STA.w $012E ; SFX2.38 Water Rush (standalone; $2F is Song of Storms)
  ; Reproduce Underworld_SaveRoomData before the same-room fade reload.
  ; D4Water_WarpFadeOut/In suppress Module07_15's warp-pad mosaic for $25->$25.
  ; Keep collected chests/keys and open doors; no room flag or inventory reset.
  REP #$30
  LDA.b $A0 : ASL : TAX
  LDA.w $0402 : LSR #4 : PHA
  LDA.w $0400 : AND.w #$F000 : ORA.w $0408
  ORA $01,S : STA.l $7EF000,X
  PLA
  LDA.b $A0 : STA.b $A2
  SEP #$20
  STZ.b $B0 : STZ.w $0200
  LDA.b #$15 : STA.b $11
  SEP #$30
  RTS
}

; Existing native04 bounce, M8/X8/D0/X=actor, RAM-mirror DBR.
; Per-actor SprAction is unused by vanilla04.1=observed Link pull;2=completion.
D4Hub_ManualSwitch:
{
  PHP : REP #$20 : PHA : SEP #$20 : PHB
  LDA.b #$7E : PHA : PLB
  JSR D4Hub_IsPairedRemote : BCC .check_manual
  JSR D4Hub_DrawRemote
  JMP .done
  .check_manual
  JSR D4Hub_IsManual : BCS .scoped
  PLB : REP #$20 : PLA : PLP
  JML $05D6BC ; exact ordinary callee/return flags, originalA/DBR/P restored
  .scoped
  ; Before08, a broken pair cancels only this native Link episode. Never
  ; continue the native animation far enough to publish a stale completion.
  LDA.l WaterGateStates : AND.b #!D4Water_Latch : BNE .run_native
  LDA.w SprAction, X : BEQ .run_native
  JSR D4Hub_PairHeld : BCS .run_native
  STZ.w SprAction, X : STZ.w SprGfx, X : STZ.w SprTimerA, X
  STZ.w $0642
  JMP .done
  .run_native
  LDA.w SprGfx, X : PHA
  JSL $05D6BC
  PLA : BNE .after_start
  LDA.w SprGfx, X : CMP.b #$01 : BNE .after_start
  LDA.b #$01 : STA.w SprAction, X
  STZ.w $0642 ; this newly observed Link episode owns future completion
  .after_start
  LDA.w SprGfx, X : BNE +
  STZ.w SprAction, X ; native cancellation/reset discards episode ownership
  +
  LDA.w SprAction, X : CMP.b #$01 : BNE .pending
  LDA.w SprGfx, X : CMP.b #$0D : BNE .done
  LDA.w $0642 : BEQ .done
  STZ.w $0642
  LDA.b #$02 : STA.w SprAction, X
  .pending
  LDA.w SprAction, X : CMP.b #$02 : BNE .done
  LDA.b $10 : CMP.b #$07 : BNE .done
  LDA.b $11 : ORA.w $02E4 : ORA.w $0FFC : BNE .done
  LDA.l WaterGateStates : AND.b #!D4Water_Latch : BNE .unlocked
  JSR D4Hub_PairHeld : BCC .done
  ; Y is the reciprocal, fully bound Baby. Handoff must finish before reload
  ; discards actors. Existing follower serialization owns the recovered Baby.
  PHX : TYX
  JSL ZoraBaby_EnterFollower
  PLX
  LDA.l WaterGateStates : ORA.b #!D4Water_Latch : STA.l WaterGateStates
  ; First completion visibly raises High; preserve legacy01/02 and inlet10.
  AND.b #$FB : STA.l WaterGateStates
  .unlocked
  ; The real room reload/prep resets the completed native pull, not a forced
  ; mid-animation restart. No repeated commit before the reload begins.
  LDA.b #$03 : STA.w SprAction, X
  JSL D4Hub_ToggleFromManual
  .done
  PLB : REP #$20 : PLA : PLP
  RTL
}

; Replaces05D9F3 LDA F2/BPL(no_pull)/LDA F0. The following native AND03/BNE
; remains. A=03 routes blocked/not-pressed cases to exactly the native no_pull.
; M8/X8/D0; preserveX/Y/DBR/D and originalC/V/D/I. Next AND supplies nativeNZ.
D4Hub_ManualInput:
{
  PHP : PHX : PHY
  XBA : PHA : XBA ; preserve hidden accumulator high byte as native LDA does
  JSR D4Hub_IsManual : BCC .ordinary
  LDA.l WaterGateStates : AND.b #!D4Water_Latch : BNE .available
  JSR D4Hub_PairHeld : BCC .blocked
  .available
  LDA.b $10 : CMP.b #$07 : BNE .blocked
  LDA.b $11 : ORA.w $02E4 : ORA.w $0FFC : BNE .blocked
  LDA.b $5D : ORA.w $0308 : ORA.w $0309 : BNE .blocked
  LDA.b $EE : BNE .blocked
  LDA.w $0AAB : BNE .blocked
  .ordinary
  LDA.b $F2 : BPL .blocked
  LDA.b $F0 : BRA .done
  .blocked
  LDA.b #$03
  .done
  PHA
  LDA $02,S : XBA : PLA ; restore hiddenB, retain replacement lowA
  PLY ; discard savedB, then restore callerY/X/P
  PLY : PLX : PLP
  RTL
}

; LeavesX unchanged. Full actor identity and coordinates, not low-byte aliases.
; Called with M8/X8/D0 and RAM-mirror DBR (05,06,7E).
D4Hub_IsManual:
{
  LDA.b $1B : BEQ .no
  LDA.b $A0 : CMP.b #$25 : BNE .no
  LDA.b $A1 : BNE .no
  LDA.l D4HubContacts : CMP.b #$01 : BEQ .format
  CMP.b #$02 : BNE .no
  .format
  LDA.l D4HubContacts+1 : CMP.b #$01 : BNE .no
  LDA.w SprType, X : CMP.b #$04 : BNE .no
  LDA.w SprState, X : CMP.b #$09 : BNE .no
  LDA.w SprFloor, X : BNE .no
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  CMP.l D4HubContacts+6 : BNE .no16
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  CMP.l D4HubContacts+8 : BNE .no16
  SEP #$20 : SEC : RTS
  .no16
  SEP #$20
  .no
  CLC : RTS
}

; Shared water transition wrapper.08 is awarded by the scoped completed
; native Link episode above, before this normal transition. Preserve fullA/X/Y/P/D/DBR.
D4Hub_ToggleFromManual:
{
  PHP : REP #$30
  PHA : PHX : PHY : PHB : PHD
  LDA.w #$0000 : TCD
  SEP #$20
  LDA.b #$7E : PHA : PLB
  JSR D4Water_ToggleAndReload
  REP #$30
  PLD : PLB : PLY : PLX : PLA : PLP
  RTL
}

; Room25-only backend. Uses existing actor-ownedSprAction7..C; no newRAM,
; SRAM or inputlock. Paired pull uses the native actor animation timer only.
; Exit/death/SaveQuit custody requires the separate supported lifecycle boundary.
; Publicentries D0/X=Baby/MX8, preserveDBR/P (returnMX8); A/Y,DP00-07scratch.
ZoraBaby_Room25AwaitSwitch:
{
  PHP : PHB : SEP #$30
  LDA.b #$7E : PHA : PLB
  LDA.b $1B : BEQ .cancel
  LDA.w SprAction, X : CMP.b #$0A : BNE .cancel
  LDA.b $A0 : CMP.b #$25 : BNE .cancel
  LDA.b $A1 : BNE .cancel
  LDA.w SprState, X : CMP.b #$09 : BNE .cancel
  LDA.w SprFloor, X : BNE .cancel
  LDA.l D4HubContacts : CMP.b #$02 : BNE .legacy
  JSR D4Hub_PairedAwait
  BRA .done
  .legacy
  JSR ZoraBaby_Room25FindSwitch : BCC .cancel
  LDA.w SprAction, Y : CMP.b #$01 : BEQ .done
  CMP.b #$02 : BNE .cancel
  LDA.w SprFrame, Y : CMP.b #$0A : BNE .cancel
  LDA.w $0642 : BEQ .cancel
  LDA.w SprHeight, X : BNE .done
  STZ.w $0642               ; consume only this owned completed21 event
  LDA.l WaterGateStates : ORA.b #!D4Water_Latch : STA.l WaterGateStates
  LDY.b #$01 : LDA.b #$07
  JSL Sprite_ShowMessageUnconditional
  LDA.b #$0B : STA.w SprAction, X
  BRA .done                ; only unlock08 is earned; no level or inlet mutation
  .cancel
  LDA.b #$04 : STA.w SprAction, X
  BRA .done
  .done
  PLB : PLP : SEP #$30
  RTL
}

ZoraBaby_Room25FindSwitch:
{
  LDY.b #$0F
  .scan
  LDA.w SprState, Y : CMP.b #$09 : BNE .next
  LDA.l D4HubContacts : CMP.b #$02 : BEQ .paired
  CMP.b #$01 : BNE .not_found
  LDA.w SprType, Y : CMP.b #$21 : BRA .type
  .paired
  LDA.w SprType, Y : CMP.b #$04
  .type
  BNE .next
  LDA.l D4HubContacts+1 : CMP.b #$01 : BNE .not_found
  LDA.w SprFloor, Y : BNE .next
  LDA.w SprXH, Y : CMP.l D4HubContacts+3 : BNE .next
  LDA.w SprX, Y : CMP.l D4HubContacts+2 : BNE .next
  LDA.w SprYH, Y : CMP.l D4HubContacts+5 : BNE .next
  LDA.w SprY, Y : CMP.l D4HubContacts+4 : BNE .next
  SEC : RTS
  .next
  DEY : BPL .scan
  .not_found
  CLC : RTS
}

ZoraBaby_Room25Global:
{
  PHP : PHB : SEP #$30
  LDA.b #$7E : PHA : PLB
  LDA.b $1B : BEQ .outside
  LDA.b $A0 : CMP.b #$25 : BNE .outside
  LDA.b $A1 : BEQ .room25
  .outside
  ; Scoped state never persists across an actual room departure.
  LDA.w SprAction, X : CMP.b #$07 : BCC .not_handled
  CMP.b #$0D : BCS .not_handled
  LDA.b #$04 : STA.w SprAction, X
  .not_handled
  PLB : PLP : SEP #$30 : CLC
  RTL
  .room25
  ; Avoid legacyChillin's non-attempt action5 path in this room.
  LDA.w SprAction, X : BNE +
  LDA.b #$04 : STA.w SprAction, X
  +
  CMP.b #$0A : BNE .not_releasing
  LDA.l D4HubContacts : CMP.b #$02 : BNE +
  JMP .handled ; paired handler owns motion; no airborne/native21 shortcut
  +
  JSL ThrownSprite_TileAndSpriteInteraction_long
  JSL Sprite_Move
  JMP .handled             ; settle Z while owned21 releases
  .not_releasing
  CMP.b #$04 : BEQ .movable
  CMP.b #$07 : BEQ .movable
  JMP .handled             ; remaining actions own their own handlers
  .movable
  LDA.w SprState, X : CMP.b #$0A : BNE .not_held
  LDA.b #$07 : STA.w SprAction, X
  JMP .handled             ; nativecarried module owns motion
  .not_held
  CMP.b #$09 : BEQ .active
  JMP .disarm
  .active
  JSL Sprite_CheckIfLifted
  LDA.w SprState, X : CMP.b #$0A : BNE .released
  LDA.b #$07 : STA.w SprAction, X
  JMP .handled
  .released
  JSL ThrownSprite_TileAndSpriteInteraction_long
  JSL Sprite_Move
  LDA.w SprState, X : CMP.b #$09 : BEQ +
  JMP .disarm
  +
  LDA.w SprAction, X : CMP.b #$07 : BEQ +
  JMP .handled
  +
  LDA.w SprFloor, X : BEQ + : JMP .miss
  +
  LDA.l WaterGateStates : AND.b #!D4Water_Latch : BEQ + : JMP .miss
  +
  JSR ZoraBaby_Room25FindSwitch : BCS + : JMP .miss
  +
  LDA.l D4HubContacts : CMP.b #$02 : BNE .legacy_start
  LDA.w SprHeight, X : ORA.w SprXSpeed, X : ORA.w SprYSpeed, X
  BEQ + : JMP .handled
  + ; paired contact must be settled, never an airborne overlap
  LDA.w SprMiscB, X : CMP.b #$D4 : BEQ + : JMP .miss
  +
  LDA.w SprGfx, Y : BEQ + : JMP .miss
  +
  ; Both direct grip and approach must respect another pending owner.
  LDA.w SprMiscB, Y : BEQ + : JMP .miss
  +
  LDA.w SprMiscA, Y : BEQ + : JMP .miss
  +
  JSR D4Hub_BabyAtRemote : BCS .paired_grip
  JSR ZoraBaby_Room25InCatch : BCS + : JMP .miss
  +
  ; Action8 owns the short receiver approach. SprMiscA80..8F stores the
  ; selected upper slot until StartPair replaces it with the reciprocal slot.
  ; Admission is settled/owned/in-catch; walking never reselects by position.
  TYA : ORA.b #$80 : STA.w SprMiscA, X
  TXA : STA.w SprMiscA, Y
  LDA.b #$D5 : STA.w SprMiscB, Y
  LDA.b #$08 : STA.w SprAction, X
  BRA .handled
  .paired_grip
  JSR D4Hub_StartPair
  BRA .handled
  .legacy_start
  LDA.w SprAction, Y : BEQ + : JMP .miss
  +
  LDA.w SprFrame, Y : BEQ + : JMP .miss
  +
  JSR D4Hub_BabyAtRemote : BCS + : JMP .miss
  +
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  STZ.w $0642
  LDA.b #$00 : STA.w SprTimerA, Y : STA.w SprFrame, Y
  LDA.b #$01 : STA.w SprAction, Y
  LDA.b #$0A : STA.w SprAction, X
  BRA .handled
  .miss
  LDA.w SprHeight, X : ORA.w SprXSpeed, X : ORA.w SprYSpeed, X
  BEQ + : JMP .handled
  +
  ; Only a released, settled miss in the verified isolated catch rectangle
  ; gets NPC recovery. Near-side and out-of-proof-region misses remainwait4.
  LDA.w SprFloor, X : BNE .disarm
  JSR ZoraBaby_Room25InCatch : BCC .disarm
  LDA.b #$08 : STA.w SprAction, X
  BRA .handled
  .disarm
  LDA.b #$04 : STA.w SprAction, X
  .handled
  PLB : PLP : SEP #$30 : SEC
  RTL
}

; Reviewed room contact bounds are generated; no old catch coordinates.
ZoraBaby_Room25InCatch:
{
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  CMP.l D4HubContacts+18 : BCC .no
  CMP.l D4HubContacts+20 : BCS .no
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  CMP.l D4HubContacts+22 : BCC .no
  CMP.l D4HubContacts+24 : BCS .no
  SEP #$20 : SEC : RTS
  .no
  SEP #$20 : CLC : RTS
}

; Actions8/B walk to the reviewed mouth;9/C enter the authored hatch.
; Recovery is an NPC path, not proof of Link walkability.
ZoraBaby_Room25Recover:
{
  PHP : PHB : SEP #$30
  LDA.b #$7E : PHA : PLB
  LDA.w SprState, X : CMP.b #$09 : BEQ +
  JMP .cancel
  +
  LDA.w SprFloor, X : BEQ +
  JMP .cancel
  +
  ; Pause/transition must not convert follower or commit water.
  LDA.b $10 : CMP.b #$07 : BEQ +
  JMP .done
  +
  LDA.b $11 : ORA.w $02E4 : ORA.w $0FFC : BEQ +
  JMP .done
  +
  LDA.w SprAction, X : CMP.b #$08 : BNE .ordinary_target
  LDA.w SprMiscA, X : AND.b #$F0 : CMP.b #$80 : BNE .ordinary_target
  JSR D4Hub_ReceiverTarget : BCC .cancel_receiver
  BRA .target_ready
  .cancel_receiver
  JSR D4Hub_ClearDepartingPair
  STZ.w SprMiscA, X
  .ordinary_target
  REP #$20
  LDA.l D4HubContacts+10 : STA.b $04
  LDA.l D4HubContacts+12 : STA.b $06
  SEP #$20
  LDA.w SprAction, X : CMP.b #$08 : BEQ .mouth
  CMP.b #$0B : BNE +
  .mouth
  REP #$20
  LDA.l D4HubContacts+14 : STA.b $04
  LDA.l D4HubContacts+16 : STA.b $06
  SEP #$20
  +
  .target_ready
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $04 : BPL +
  EOR.w #$FFFF : INC A
  +
  STA.b $02
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b $06 : BPL +
  EOR.w #$FFFF : INC A
  +
  CLC : ADC.b $02 : CMP.w #$0006 : BCS .move
  SEP #$20
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.w SprAction, X : CMP.b #$08 : BNE .at_hatch
  LDA.w SprMiscA, X : AND.b #$F0 : CMP.b #$80 : BNE .at_mouth
  JSR D4Hub_ReceiverTarget : BCC .cancel_at_grip
  JSR D4Hub_StartPair
  JMP .done
  .cancel_at_grip
  JSR D4Hub_ClearDepartingPair
  STZ.w SprMiscA, X
  JMP .ordinary_target
  .at_mouth
  LDA.b #$09 : STA.w SprAction, X
  JMP .done
  .at_hatch
  CMP.b #$0B : BNE .handoff
  LDA.b #$0C : STA.w SprAction, X
  JMP .done
  .handoff
  JSL ZoraBaby_EnterFollower
  JMP .done
  .move
  SEP #$20
  LDA.b #$08
  JSL Sprite_ProjectSpeedTowardsEntityLong
  LDA.b $01 : STA.w SprXSpeed, X
  LDA.b $00 : STA.w SprYSpeed, X
  JSL Sprite_Move
  .wait
  JMP .done
  .cancel
  LDA.w SprMiscA, X : AND.b #$F0 : CMP.b #$80 : BNE +
  JSR D4Hub_ClearDepartingPair
  STZ.w SprMiscA, X
  +
  LDA.b #$04 : STA.w SprAction, X
  JMP .done
  .done
  PLB : PLP : SEP #$30
  RTL
}

; Action8 receiver mode owns SprMiscA80..8F only for a tagged paired Baby.
; Existing native39 draw/carry code does not use this field in action8. The
; mode/slot survives movement outside the initial catch rectangle; the target
; is the fixed first pull grip. Invalid custody/binding returns to recovery.
; M8/X8/DBR7E, preserve X; Y=exact upper slot, DP04/06=stable world target.
D4Hub_ReceiverTarget:
{
  LDA.w SprAction, X : CMP.b #$08 : BEQ + : JMP .no
  +
  LDA.w SprMiscA, X : AND.b #$F0 : CMP.b #$80 : BEQ + : JMP .no
  +
  LDA.w SprType, X : CMP.b #$39 : BEQ + : JMP .no
  +
  LDA.w SprState, X : CMP.b #$09 : BEQ + : JMP .no
  +
  LDA.w SprMiscB, X : CMP.b #$D4 : BEQ + : JMP .no
  +
  LDA.w SprHeight, X : ORA.w SprFloor, X : BEQ + : JMP .no
  +
  LDA.b $1B : BNE + : JMP .no
  +
  LDA.b $A0 : CMP.b #$25 : BEQ + : JMP .no
  +
  LDA.b $A1 : BEQ + : JMP .no
  +
  LDA.l D4HubContacts : CMP.b #$02 : BEQ + : JMP .no
  +
  LDA.l D4HubContacts+1 : CMP.b #$01 : BEQ + : JMP .no
  +
  LDA.l WaterGateStates : AND.b #!D4Water_Latch : BEQ + : JMP .no
  +
  LDA.l $7EF3CC : BEQ + : JMP .no
  +
  LDA.w SprMiscA, X : AND.b #$0F : TAY
  PHX : TYX
  JSR D4Hub_IsPairedRemote : BCC .bad_slot
  LDA.w SprGfx, X : BNE .bad_slot
  LDA.w SprMiscB, X : CMP.b #$D5 : BNE .bad_slot
  LDA.w SprMiscA, X : CMP $01,S : BNE .bad_slot
  PLX
  REP #$20
  LDA.l D4HubContacts+2 : STA.b $04
  LDA.l D4HubContacts+4 : CLC : ADC.w #$0009 : STA.b $06
  SEP #$20
  SEC : RTS
  .bad_slot
  PLX
  .no
  CLC : RTS
}

; X=upper. Pending receiver ownership is reciprocal but gfx0 never counts as
; held; validating it here only prevents idle drawing from erasing the owner.
D4Hub_ValidateReceiver:
{
  JSR D4Hub_IsPairedRemote : BCC .no
  LDA.w SprGfx, X : BNE .no
  LDA.w SprMiscB, X : CMP.b #$D5 : BNE .no
  LDA.w SprMiscA, X : CMP.b #$10 : BCS .no
  PHX
  TAX
  JSR D4Hub_ReceiverTarget : BCC .invalid
  TYA : CMP $01,S : BNE .invalid
  PLX
  SEC : RTS
  .invalid
  PLX
  .no
  CLC : RTS
}

; Full-coordinate historic overlap window, retainingY=bound remote actor.
D4Hub_BabyAtRemote:
{
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.l D4HubContacts+2 : CLC : ADC.w #$0009
  CMP.w #$0012 : BCS .no
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.l D4HubContacts+4 : CLC : ADC.w #$0012
  CMP.w #$0024 : BCS .no
  SEP #$20 : SEC : RTS
  .no
  SEP #$20 : CLC : RTS
}

; Saved unlock08 restores the bound remote21's settled appearance on re-entry.
; Tick calls after collision, M16/X16/D0/DBR7E. Preserve fullA/X/Y/P; D/DBR
; unchanged. Writes only the selected actor's idle pose, never0642 or SRAM.
D4Hub_ReconcileRemotePose:
{
  PHP : REP #$30
  PHA : PHX : PHY
  LDA.b $A0 : CMP.w #$0025 : BNE .done
  SEP #$30
  LDA.b $1B : BEQ .done
  LDA.l WaterGateStates : AND.b #!D4Water_Latch : BEQ .done
  LDA.l D4HubContacts : CMP.b #$02 : BEQ .done ; paired04 is draw-only idle
  CMP.b #$01 : BNE .done
  JSR ZoraBaby_Room25FindSwitch : BCC .done
  ; Never overwrite a live release or attempt to restart a completed one.
  LDA.w SprAction, Y : BNE .done
  LDA.w SprFrame, Y : BNE .done
  ; Native stage9 leaves position06; stage10 sets frame0A/action02.
  ; Draw's shake term is (0DA0>>2)&3: zero produces the settled neutral pose.
  LDA.b #$00
  STA.w SprTimerA, Y : STA.w SprMiscA, Y : STA.w SprMiscB, Y
  LDA.b #$0A : STA.w SprFrame, Y
  LDA.b #$06 : STA.w SprMiscC, Y
  LDA.b #$02 : STA.w SprAction, Y
  .done
  REP #$30
  PLY : PLX : PLA : PLP
  RTS
}

; Header2 binds two native04 actors; header1 retains the native21 foundation.
; Header byte1=$01 marks a complete binding. All helpers enter/leave M8/X8,
; D0/RAM-mirror DBR; A/Y and DP00-03 scratch unless explicitly preserved.
D4Hub_IsPairedRemote:
{
  LDA.b $1B : BEQ .no
  LDA.b $A0 : CMP.b #$25 : BNE .no
  LDA.b $A1 : BNE .no
  LDA.l D4HubContacts : CMP.b #$02 : BNE .no
  LDA.l D4HubContacts+1 : CMP.b #$01 : BNE .no
  LDA.w SprType, X : CMP.b #$04 : BNE .no
  LDA.w SprState, X : CMP.b #$09 : BNE .no
  LDA.w SprFloor, X : BNE .no
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  CMP.l D4HubContacts+2 : BNE .no16
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  CMP.l D4HubContacts+4 : BNE .no16
  SEP #$20 : SEC : RTS
  .no16
  SEP #$20
  .no
  CLC : RTS
}

; X=remote; Y returns its exact Baby. Reciprocal actor-owned tags and slots
; prevent a moved actor, carried Baby or another switch event owning this pair.
D4Hub_ValidatePair:
{
  JSR D4Hub_IsPairedRemote : BCS + : JMP .no
  +
  LDA.w SprMiscB, X : CMP.b #$D5 : BEQ + : JMP .no
  +
  LDA.w SprGfx, X : BNE + : JMP .no
  +
  CMP.b #$0E : BCC + : JMP .no
  +
  LDA.w SprMiscA, X : CMP.b #$10 : BCC + : JMP .no
  +
  TAY
  LDA.w SprType, Y : CMP.b #$39 : BEQ + : JMP .no
  +
  LDA.w SprState, Y : CMP.b #$09 : BEQ + : JMP .no
  +
  LDA.w SprFloor, Y : ORA.w SprHeight, Y : BEQ + : JMP .no
  +
  LDA.w SprXSpeed, Y : ORA.w SprYSpeed, Y : BEQ + : JMP .no
  +
  LDA.w SprAction, Y : CMP.b #$0A : BEQ + : JMP .no
  +
  LDA.w SprMiscB, Y : CMP.b #$D4 : BEQ + : JMP .no
  +
  TXA : CMP.w SprMiscA, Y : BEQ + : JMP .no
  +
  ; Native down-pull offsets, indexed by the remote's native SprGfx pose.
  PHX
  LDA.w SprGfx, X : TAX
  LDA.l D4Hub_BabyPullY, X : STA.b $00 : STZ.b $01
  PLX
  LDA.w SprXH, Y : XBA : LDA.w SprX, Y
  REP #$20
  CMP.l D4HubContacts+2 : BNE .no16
  LDA.l D4HubContacts+4 : CLC : ADC.b $00 : STA.b $02
  SEP #$20
  LDA.w SprYH, Y : XBA : LDA.w SprY, Y
  REP #$20
  CMP.b $02 : BNE .no16
  SEP #$20 : SEC : RTS
  .no16
  SEP #$20
  .no
  CLC : RTS
}

; Preserve X=manual actor. Only the fully pulled pose admits first Link input.
; Y returns Baby for the completion handoff; no SRAM/global event is consulted.
D4Hub_PairHeld:
{
  PHX
  LDA.l D4HubContacts : CMP.b #$02 : BNE .no
  JSR ZoraBaby_Room25FindSwitch : BCC .no
  TYX
  JSR D4Hub_ValidatePair : BCC .no
  LDA.w SprGfx, X : CMP.b #$0D : BNE .no
  PLX : SEC : RTS
  .no
  PLX : CLC : RTS
}

; X=paired upper04. Never call05D6BC/05D8B5/05D915 for this actor: those
; native update paths can write Link position, input state and completion0642.
D4Hub_DrawRemote:
{
  LDA.l WaterGateStates : AND.b #!D4Water_Latch : BNE .idle
  JSR D4Hub_ValidatePair : BCS .draw
  JSR D4Hub_ValidateReceiver : BCS .draw
  .idle
  STZ.w SprGfx, X : STZ.w SprTimerA, X : STZ.w SprAction, X
  STZ.w SprMiscA, X : STZ.w SprMiscB, X
  .draw
  PHB
  LDA.b #$05 : PHA : PLB
  ;05D953 returns RTS, including its offscreen unwind. A bank05 RTL opcode
  ; supplies the final long return; both nested native JSRs keep bank05.
  assert read3($05D953) == $FA5020, "Native down-pull draw entry moved"
  assert read1($05D6CE) == $6B, "Bank05 draw RTL trampoline moved"
  PHK : PEA.w .returned-1
  PEA.w $D6CE-1
  JML $05D953
  .returned
  PLB
  RTS
}

; X=Baby/Y=remote, entered only after released/settled contact and provenance.
; The native timers pace the visible pull; final hold has no expiry/countdown.
D4Hub_StartPair:
{
  TYA : STA.w SprMiscA, X
  TXA : STA.w SprMiscA, Y
  LDA.b #$D5 : STA.w SprMiscB, Y
  LDA.b #$01 : STA.w SprGfx, Y
  LDA.b #$0C : STA.w SprTimerA, Y
  LDA.b #$0A : STA.w SprAction, X
  JSR D4Hub_AlignBaby
  RTS
}

; Use existing north-facing head/body art, plus native pull distance. This
; supplies body motion and valve motion, not new authored hand/grip artwork.
D4Hub_AlignBaby:
{
  LDA.b #$20 : STA.w FollowerHeadOffset
  LDA.b #$C0 : STA.w FollowerBodyOffset
  LDA.b #$00 : STA.w FollowerHeadOffsetH : STA.w FollowerBodyOffsetH
  PHX
  LDA.w SprGfx, Y : TAX
  LDA.l D4Hub_BabyPullY, X : STA.b $00 : STZ.b $01
  PLX
  REP #$20
  LDA.l D4HubContacts+2 : STA.b $02
  SEP #$20
  LDA.b $02 : STA.w SprX, X
  LDA.b $03 : STA.w SprXH, X
  REP #$20
  LDA.l D4HubContacts+4 : CLC : ADC.b $00 : STA.b $02
  SEP #$20
  LDA.b $02 : STA.w SprY, X
  LDA.b $03 : STA.w SprYH, X
  RTS
}
D4Hub_BabyPullY: db 5,9,9,10,10,11,11,12,12,13,13,14,14,14

; X=Baby. Pause freezes progress. Native pickup invalidates the pair safely;
; a settled cancellation in the catch retains the existing mouth/hatch route.
D4Hub_PairedAwait:
{
  LDA.b $10 : CMP.b #$07 : BNE .done
  LDA.b $11 : ORA.w $02E4 : ORA.w $0FFC : BNE .done
  JSL Sprite_CheckIfLifted
  PHX
  LDA.w SprMiscA, X : CMP.b #$10 : BCS .invalid
  TAX
  JSR D4Hub_ValidatePair : BCC .invalid
  ; Ensure the validated Baby is this caller, not a second valid actor.
  TYA : CMP $01,S : BNE .invalid
  LDA.w SprTimerA, X : BNE .pose
  LDA.w SprGfx, X : CMP.b #$0D : BEQ .pose
  INC.w SprGfx, X
  LDA.b #$05 : STA.w SprTimerA, X
  .pose
  TXY : PLX
  JSR D4Hub_AlignBaby
  RTS
  .invalid
  PLX
  LDA.w SprState, X : CMP.b #$0A : BNE .not_carried
  LDA.b #$07 : STA.w SprAction, X
  RTS
  .not_carried
  LDA.b #$04 : STA.w SprAction, X
  JSR ZoraBaby_Room25InCatch : BCC .done
  LDA.w SprHeight, X : ORA.w SprFloor, X : BNE .done
  LDA.b #$08 : STA.w SprAction, X
  .done
  RTS
}

; Called only by actual follower09 -> NPC conversion, before follower is cleared.
; Preserve X/Y/DBR/P; M8/X8 caller. Tag exists for staged action4 as well as a
; later pair, so the supported unload/save boundary can recover exact custody.
ZoraBaby_Room25Stage:
{
  PHP : PHB : SEP #$30
  LDA.b #$7E : PHA : PLB
  LDA.b $1B : BEQ .done
  LDA.b $A0 : CMP.b #$25 : BNE .done
  LDA.b $A1 : BNE .done
  LDA.l D4HubContacts : CMP.b #$02 : BNE .done
  LDA.l D4HubContacts+1 : CMP.b #$01 : BNE .done
  LDA.l $7EF3CC : CMP.b #$09 : BNE .done
  CPY.b #$10 : BCS .done
  LDA.w SprType, Y : CMP.b #$39 : BNE .done
  LDA.w SprState, Y : CMP.b #$09 : BNE .done
  LDA.w SprFloor, Y : BNE .done
  LDA.b #$D4 : STA.w SprMiscB, Y
  .done
  PLB : PLP
  RTL
}

; Recover only real follower custody, never initial authored39 recruitment.
; ROOMCOPY0025 remains the source room while A0 may already be the destination.
; Full A/X/Y/D/DBR/P preserved except returned C=owned. No graphics/Link motion.
D4Hub_RecoverStagedBaby:
{
  PHP : REP #$30
  PHA : PHX : PHY : PHB : PHD
  LDA.w #$0000 : TCD
  SEP #$20
  LDA.b #$7E : PHA : PLB
  SEP #$10
  JSR .recover
  REP #$30
  PLD : PLB : PLY : PLX : PLA
  BCS .owned
  PLP : CLC : RTL
  .owned
  PLP : SEC : RTL
  .recover
  LDA.l D4HubContacts : CMP.b #$02 : BNE .no
  LDA.l D4HubContacts+1 : CMP.b #$01 : BNE .no
  LDA.b $1B : BEQ .no
  LDA.w $048E : CMP.b #$25 : BNE .no
  LDA.w $048F : BNE .no
  LDA.l $7EF3CC : CMP.b #$09 : BEQ .yes
  CMP.b #$00 : BNE .no ; never overwrite another real follower
  LDX.b #$0F
  .scan
  LDA.w SprType, X : CMP.b #$39 : BNE .next
  LDA.w SprState, X : CMP.b #$09 : BEQ .active
  CMP.b #$0A : BNE .next
  .active
  LDA.w SprFloor, X : BNE .next
  LDA.w SprMiscB, X : CMP.b #$D4 : BNE .next
  JSR D4Hub_ClearDepartingPair
  LDA.b #$09 : STA.l $7EF3CC
  LDA.b #$00 : STA.l $7EF3D3 ; resumed follower, not old-room active custody
  STZ.w SprMiscB, X : STZ.w SprState, X
  .yes
  SEC : RTS
  .next
  DEX : BPL .scan
  .no
  CLC : RTS
}

; Source-room/provenance was already checked. Preserve X=owned Baby. Clear
; only the reciprocal upper04 and exact manual04 episode before native reset.
; A0 may be the destination here, so use the already-qualified source binding.
D4Hub_ClearDepartingPair:
{
  LDY.b #$0F
  .scan
  LDA.w SprState, Y : CMP.b #$09 : BEQ +
  JMP .next
  +
  LDA.w SprType, Y : CMP.b #$04 : BEQ +
  JMP .next
  +
  LDA.w SprFloor, Y : BEQ +
  JMP .next
  +
  LDA.w SprXH, Y : CMP.l D4HubContacts+3 : BNE .manual
  LDA.w SprX, Y : CMP.l D4HubContacts+2 : BNE .manual
  LDA.w SprYH, Y : CMP.l D4HubContacts+5 : BNE .manual
  LDA.w SprY, Y : CMP.l D4HubContacts+4 : BNE .manual
  LDA.w SprMiscB, Y : CMP.b #$D5 : BNE .next
  TXA : CMP.w SprMiscA, Y : BNE .next
  LDA.b #$00 : STA.w SprMiscA, Y : STA.w SprMiscB, Y
  BRA .clear
  .manual
  LDA.w SprXH, Y : CMP.l D4HubContacts+7 : BNE .next
  LDA.w SprX, Y : CMP.l D4HubContacts+6 : BNE .next
  LDA.w SprYH, Y : CMP.l D4HubContacts+9 : BNE .next
  LDA.w SprY, Y : CMP.l D4HubContacts+8 : BNE .next
  LDA.w SprAction, Y : CMP.b #$01 : BEQ .clear
  CMP.b #$02 : BNE .next
  .clear
  LDA.b #$00 : STA.w SprGfx, Y : STA.w SprTimerA, Y : STA.w SprAction, Y
  .next
  DEY : BMI .done
  JMP .scan
  .done
  STZ.w SprMiscA, X ; release the owned Baby receiver/reciprocal slot too
  RTS
}

; Room-load caller needs exact pointer ABI and scratch/Link state unchanged.
; Initialize only a recovered staged NPC; an already live follower keeps history.
D4Hub_RecoverBeforeRoomLoad:
{
  PHP : REP #$30
  PHA : PHX : PHY : PHB : PHD
  LDA.w #$0000 : TCD
  SEP #$20
  LDA.b #$7E : PHA : PLB
  LDA.l $7EF3CC : CMP.b #$00 : BNE .done
  JSL D4Hub_RecoverStagedBaby : BCC .done
  REP #$20
  LDA.b $00 : PHA
  SEP #$20
  LDA.b $5E : PHA
  SEP #$10
  JSL Follower_Initialize
  PLA : STA.b $5E
  REP #$20
  PLA : STA.b $00
  .done
  REP #$30
  PLD : PLB : PLY : PLX : PLA : PLP
  RTL
}

;09F554: original A=follower, M8/X8/D0/DBR09. Routed to Bank $6F D4LivingWater_SaveFollower
; so D4 Act 1 custody persists across rooms while post-rescue purges cleanly.
D4Hub_SaveFollower:
{
  JML D4LivingWater_SaveFollower
}

; Entry/exit: M8/X8, preserves X/Y/D/DBR. C=1 iff indoor Dam Spine room is
; reloading itself in-place ($A0 == $A2).
D4Water_IsRoom25Reload:
{
  JSL D4LivingWater_IsWaterReloadRoom
  RTS
}

; $0296AC (Module07_15_01_ApplyMosaicAndFilter): M8/X8/D0 from JumpTableLocal.
D4Water_WarpFadeOut:
{
  JSR D4Water_IsRoom25Reload : BCC .ordinary
  JML $02A2A0 ; ApplyPaletteFilter_bounce (clean fade-out, no $2106 mosaic)
  .ordinary
  LDA.l $7EC007 : LSR A : BCC .copy
  LDA.l $7EC011 : CLC : ADC.b #$10 : STA.l $7EC011
  .copy
  LDA.b #$09 : STA.b $94
  LDA.l $7EC011 : ORA.b #$07 : STA.b $95 ; ConditionalMosaicControl ($02C2FA)
  LDA.l $7EC011
  JML $0296B3
}

; $0296EC (Module07_15_0E_FadeInFromWarp): M8/X8/D0 from JumpTableLocal.
D4Water_WarpFadeIn:
{
  JSR D4Water_IsRoom25Reload : BCC .ordinary
  JML $02A2A0 ; ApplyPaletteFilter_bounce (clean fade-in, no $2106 mosaic)
  .ordinary
  LDA.l $7EC007 : LSR A : BCC .dont_decrease
  JML $0296F3
  .dont_decrease
  JML $029700
}

; ============================================================================
; Room $37 (D4 Spillway) above-water dive-under spike caps (OAM + 4bpp VRAM)
;
; Renders all 9 Room $37 water spikes (object $00DE on Layer 1) as 100% opaque
; 16x16 above-water OAM caps using OBJ palette 1 (SP1, attr $33: prio 3, pal 1,
; Page 1, tile $E8). OBJ palettes 0..3 are exempt from S-PPU2 CGADSUB color
; math, so they stay opaque above both translucent BG2 water ($9A=$62) and
; 50%-blended diving Zora Link ($9A=$72, OAM slot $0190/$00E0). Scanning OAM
; slots upward from $0000 gives the spikes lower OAM indices than Link so they
; draw in front of diving Link on SNES hardware.
;
; VRAM: 128 B 4bpp (vanilla 0x8A SpikeBlock from sheet 0xC6 remapped to SP1
; metallic steel ramp: 0->0, 1->8, 2->15, 6->1, 7->14) uploaded to the unused
; blank tiles $E8/$E9 ($5E80, 64 B) and $F8/$F9 ($5F80, 64 B) of sheet 0xC6.
; Uses 0 WRAM bytes; fast-exits outside Room $37.
; ============================================================================
!D4_ROOM37_SPIKES_NMI = 1
!D4_ROOM37_SPIKES_OAM = 1

; NMI VRAM uploader for Room $37 spike caps ($5E80 + $5F80, 128 B total).
; Entry from Core/nmi_uploads.asm MidframeGuards_NmiDispatch:
;   M=8, X=16, DBR=$00, VMAIN=$80, DMA0=$1801, X=$0040.
; Exit:
;   M=8, X=16, DBR=$00, $4304=$7E, X=$0040 restored.
;   C=1 if DMA ran, C=0 if fast-exited or yielded by NmiArbiter.
; Note: Bank $50 does NOT mirror LowRAM/IO; keep DBR=$00 throughout.
D4Room37_SpikeNmiUpload:
{
  LDA.b $1B : BEQ .skip
  LDA.b $A1 : BNE .skip
  LDA.b $A0 : CMP.b #$37 : BNE .skip
  LDA.b $10 : CMP.b #$07 : BNE .skip
  LDA.b $11 : BNE .skip

if defined("NMI_ARBITER_DEFINED")
  REP #$20
  LDA.w #128
  JSL NmiArbiter_TrySpend|$800000
  SEP #$20
  BCS .skip
endif

  LDA.b #$80 : STA.w $2115
  LDA.b #D4Room37_SpikeGfx>>16 : STA.w $4304
  REP #$20
  LDA.w #$1801 : STA.w $4300
  LDA.w #$5E80 : STA.w $2116
  LDA.w #D4Room37_SpikeGfx : STA.w $4302
  LDA.w #$0040 : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B

  REP #$20
  LDA.w #$5F80 : STA.w $2116
  LDA.w #D4Room37_SpikeGfx+$0040 : STA.w $4302
  LDA.w #$0040 : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B

  LDA.b #$7E : STA.w $4304
  LDX.w #$0040
  SEC
  RTL

  .skip
  CLC
  RTL
}

; Frame-end OAM emitter for Room $37 above-water spike caps.
; Called via JSL from Masks/horse_park_anywhere.asm Horse_FrameEndScan.
; Preserves all registers (A, X, Y, P, DBR) and DP $00-$07.
; Uses $011E/$0122 (shaken BG2HOFS/BG2VOFS) for exact BG2 tile alignment,
; matching Underworld_DrawSinglePushBlock ($07:F0F7: OAM_Y = world_y - VOFS - 1).
D4Room37_SpikeFrameEnd:
{
  PHP : SEP #$20 : PHA
  LDA.b $1B : BEQ .quick_out
  LDA.b $A1 : BNE .quick_out
  LDA.b $A0 : CMP.b #$37 : BNE .quick_out
  LDA.b $10 : CMP.b #$0E : BNE .check_dungeon
    LDA.b $11 : CMP.b #$02 : BEQ .draw
    BRA .quick_out
  .check_dungeon
  CMP.b #$07 : BNE .quick_out
  LDA.b $11 : BEQ .draw
  .quick_out
  PLA : PLP
  RTL

  .draw
  PLA : PLP
  PHP : PHB
  REP #$30 : PHA : PHX : PHY
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  SEP #$20
  LDA.b #$00 : PHA : PLB              ; DBR = $00 for LowRAM $011E/$0122/$0800/$0A20

  REP #$20
  LDX.w #$0000                        ; byte index into D4Room37_SpikeCoords
  LDY.w #$0000                        ; upward OAM scan ($0000..$01FC, front of Link)
  .loop
    ; Screen Y = world_y - $0122 - 1; visible iff -15 <= sy <= 223 ($FFF1..$00DF)
    LDA.l D4Room37_SpikeCoords+2, X
    SEC : SBC.w $0122
    DEC A
    STA.b $02                         ; $02 = sy (16-bit signed)
    CLC : ADC.w #$000F
    CMP.w #$00EF : BCS .next          ; cull sy < -15 or sy > 223 (never emits Y=$F0)

    ; Screen X = world_x - $011E; visible iff -15 <= sx <= 255 ($FFF1..$00FF)
    LDA.l D4Room37_SpikeCoords, X
    SEC : SBC.w $011E
    STA.b $00                         ; $00 = sx (16-bit signed)
    CMP.w #$0100 : BCC .x_pos
    CMP.w #$FFF1 : BCC .next          ; cull sx < -15 or sx >= 256
      LDA.w #$0003 : BRA .find_slot   ; 16x16 ($02) + X-high-bit ($01)
    .x_pos
      LDA.w #$0002                    ; 16x16 ($02), X >= 0
    .find_slot
    STA.b $04                         ; $04 = hi-OAM byte ($02 or $03)
    SEP #$20
    .scan
      CPY.w #$0200 : BCS .done_m8     ; OAM table full
      LDA.w $0801, Y : CMP.b #$F0 : BEQ .emit
      INY #4
      BRA .scan
    .emit
    LDA.b $00 : STA.w $0800, Y        ; OAM X
    LDA.b $02 : STA.w $0801, Y        ; OAM Y
    LDA.b #$E8 : STA.w $0802, Y       ; Tile $E8 (4bpp steel spike cap)
    LDA.b #$33 : STA.w $0803, Y       ; Prio 3 ($30), SP1 ($02), Page 1 ($01)
    STX.b $06                         ; preserve 16-bit coord index X
    REP #$20
    TYA : LSR #2 : TAX                ; X = OAM slot index (0..127)
    SEP #$20
    LDA.b $04 : STA.w $0A20, X        ; hi-OAM ($02 = 16x16, $03 = 16x16 + X<0)
    LDX.b $06                         ; restore coord index X
    INY #4
    REP #$20
  .next
    INX #4
    CPX.w #D4Room37_SpikeCoords_End-D4Room37_SpikeCoords
    BCC .loop
  BRA .done

  .done_m8
  REP #$20
  .done
  REP #$30
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  PLY : PLX : PLA
  PLB : PLP
  RTL
}

; 9 Room $37 Layer-1 spike ($00DE) world coordinates:
; Room $37 origin ($062C=$0E00, $062E=$0600) + (tile_x*8, tile_y*8).
D4Room37_SpikeCoords:
  dw $0EE0, $06F0                     ; (28, 30)
  dw $0F28, $0690                     ; (37, 18)
  dw $0F38, $06C0                     ; (39, 24)
  dw $0F10, $06D8                     ; (34, 27)
  dw $0F38, $0730                     ; (39, 38)
  dw $0F40, $0710                     ; (40, 34)
  dw $0F20, $0710                     ; (36, 34)
  dw $0F18, $06B0                     ; (35, 22)
  dw $0F00, $0720                     ; (32, 36)
D4Room37_SpikeCoords_End:

; 128 B SNES 4bpp spike-cap art (vanilla 0x8A SpikeBlock remapped to SP1 steel):
;   TL ($E8 -> $5E80), TR ($E9 -> $5E90), BL ($F8 -> $5F80), BR ($F9 -> $5F90).
D4Room37_SpikeGfx:
  ; TL ($E8 -> $5E80)
  db $00,$82,$42,$00,$3F,$1D,$3F,$2D,$3F,$3F,$7F,$88,$1C,$1B,$3C,$3B
  db $82,$C7,$00,$BD,$1D,$5D,$2D,$6D,$3F,$FF,$88,$88,$1B,$FB,$3B,$FB
  ; TR ($E9 -> $5E90)
  db $00,$41,$42,$00,$FC,$B8,$FC,$B4,$FC,$FC,$FE,$11,$38,$D8,$3C,$DC
  db $41,$E3,$00,$BD,$B8,$BA,$B4,$B6,$FC,$FF,$11,$11,$D8,$DF,$DC,$DF
  ; BL ($F8 -> $5F80)
  db $7C,$8B,$1F,$18,$3F,$3F,$3F,$2F,$3F,$1D,$5F,$1D,$02,$80,$00,$02
  db $8B,$8B,$18,$F8,$3F,$7F,$2F,$6F,$1D,$5D,$1D,$BD,$80,$FD,$02,$87
  ; BR ($F9 -> $5F90)
  db $3E,$D1,$F8,$18,$FC,$FC,$FC,$F4,$FC,$B8,$FA,$B8,$40,$01,$00,$40
  db $D1,$D1,$18,$1F,$FC,$FE,$F4,$F6,$B8,$BA,$B8,$BD,$01,$BF,$40,$E1

D4Water_End:
assert D4Water_End <= $50A000, "D4 paired water controller exceeds its slot"
pullpc
