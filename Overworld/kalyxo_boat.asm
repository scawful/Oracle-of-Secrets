; Kalyxo cached-exit ferry, ported from b617e7b0 (2026-10-30).
; Reuses the Module08 cached-exit contract. Opening arrival is unchanged
; unless Boat_Marker holds !Boat_Magic.

incsrc "Data/overworld/kalyxo_boat_placements.asm"

; Opening's current stream must finish before this conditional bounded slot.
assert pc() <= $3AD000, "Ferry overlaps opening/experiment stream"
org $3AD000
Boat_CodeStart:

; M8/X8, DBR=$02. Replaces LDA $0112 / ORA $02E4. Carry set means
; boarding took the submodule; the bank-$02 caller branches to its RTS.
Boat_BoardGate:
{
  PHP : REP #$30 : PHA : PHX : PHY
  PHB : PHK : PLB
  SEP #$20
  JSR Boat_TryBoard : BCC .native
    PLB : REP #$30 : PLY : PLX : PLA : PLP
    SEC : RTL
  .native
  PLB : REP #$30 : PLY : PLX : PLA : PLP
  LDA.w $0112 : ORA.w $02E4
  CLC : RTL
}

Boat_TryBoard:
{
if !KALYXO_BOAT_ENDPOINTS_BOUND == 0
  ; A prototype enable is not permission to use placeholder geography.
  CLC : RTS
else
  ; Reaching ordinary player control with our marker means another module
  ; interrupted the scene. No global freeze/input/visibility lock is owned.
  REP #$20
  LDA.l Boat_Marker : CMP.w #!Boat_Magic : BNE .no_stale_scene
    JSR Boat_RecoverInterrupted
    JSR Boat_Clear
  .no_stale_scene
  SEP #$20
  JSR Boat_TravelBlocked : BCC +
    BRL .refuse
  +
  LDA.b $F6 : AND.b #$80 : BNE + ; fresh A press, never held/replayed A
  BRL .refuse
  +
  LDY.w #$0000
  .endpoint
  REP #$20
  TYX
  LDA.l Boat_CacheOffsets, X : TAX
  LDA.l Boat_Caches+0, X : AND.w #$00FF
  STA.b $00
  LDA.b $8A : AND.w #$00FF : CMP.b $00 : BEQ +
  BRL .next
  +
  LDA.b $20 : SEC : SBC.l Boat_Caches+8, X
  CLC : ADC.w #7 : CMP.w #15 : BCC +
  BRL .next
  +
  LDA.b $22 : SEC : SBC.l Boat_Caches+10, X
  CLC : ADC.w #7 : CMP.w #15 : BCC +
  BRL .next
  +
  SEP #$20
  TYX
  LDA.l Boat_ArrivalFaces, X : EOR.b #$02
  CMP.b $2F : BEQ +
  BRL .next8
  +
  STA.l Boat_Face
  ; Low nibble = source word offset. High nibble = paired destination offset.
  ; A-press still pairs the two bound stops. Recovery masks the low nibble.
  TYA : STA.l Boat_Endpoint
  EOR.b #$02 : ASL #4 : ORA.l Boat_Endpoint : STA.l Boat_Endpoint
  LDA.b $10 : STA.l Boat_SourceModule
  REP #$20
  LDA.b $20 : STA.l Boat_SaveY
  LDA.b $22 : STA.l Boat_SaveX
  TYX
  LDA.l Boat_CacheOffsets, X : TAX
  LDA.l Boat_Caches+8, X : STA.b $20
  LDA.l Boat_Caches+10, X : STA.b $22
  ; Same Map16 transform as GetMap16Tile. Capture once before moving Link.
  LDA.b $20 : CLC : ADC.w #12 : SEC : SBC.w $0708
  AND.w $070A : ASL #3 : STA.b $06
  LDA.b $22 : CLC : ADC.w #8 : LSR #3
  SEC : SBC.w $070C : AND.w $070E : CLC : ADC.b $06
  STA.l Boat_PlankIndex : TAX
  LDA.l $7E2000, X : STA.l Boat_PlankTile
  TYX
  CMP.l Boat_OpenTiles, X : BEQ .underlay_matches
    ; Positions have only been snapped by at most7px; restore before refusal.
    LDA.l Boat_SaveY : STA.b $20
    LDA.l Boat_SaveX : STA.b $22
    SEP #$20
    BRL .refuse
  .underlay_matches
  LDA.w #!Boat_Magic : STA.l Boat_Marker
  LDA.w #$0000 : STA.l Boat_Timer : STA.l Boat_LoadTries
  SEP #$20
  LDA.b #$00 : STA.l Boat_PlankChanged
  LDA.b #$01 : STA.l Boat_State
  LDA.b #$0C : STA.b $10
  JSR Boat_SyncKorlUnlock
  SEC : RTS
  .next
  SEP #$20
  .next8
  INY : INY : CPY.w #!Boat_EndpointWords : BCS .refuse
  BRL .endpoint
  .refuse
  CLC : RTS
endif
}

; M8. SEC = indoor, frozen, following, wrong world, or a busy Link state.
; Shared by the plank A-press and Boat_StartCrossingFromNpc.
Boat_TravelBlocked:
{
  LDA.b $1B : BNE .block
  LDA.w $0112 : ORA.w $02E4 : ORA.w $0FFC : ORA.w $04C6 : BNE .block
  LDA.l FollowerId : BNE .block
  LDA.l SavedWorld : BNE .block
  LDA.l GameState : CMP.b #!GameState_KydrogComplete : BCC .block
  LDA.l StoryProgress2
  AND.b #(!Story2_Part0Storm|!Story2_KydrogEncounter)
  CMP.b #!Story2_Part0Storm : BEQ .block
  LDA.b $5D : ORA.b $4B : ORA.b $4D : ORA.w $0308 : BNE .block
  CLC : RTS
  .block
  SEC : RTS
}

; JSL Boat_StartCrossingFromNpc
; In: A = destination stop index (0 = Kalyxo Docks, 1 = Sea Zora Quay).
;     M/X width, X, and Y are preserved. Scratch $00-$07 is clobbered.
; Out: SEC and module $0C owns the crossing. CLC and Link was not moved,
;      except a stale ferry marker is recovered the same way an A-press would.
; The caller does not need a fresh A press, a facing match, or the 15px window.
; $8A must be the parent of a bound stop ($30 covers wide screens $30/$31).
; A third stop is another cache row plus !Boat_StopCount; placements asserts
; the two-stop A-press pair until that row exists.
Boat_StartCrossingFromNpc:
{
if !KALYXO_BOAT_ENDPOINTS_BOUND == 0
  CLC : RTL
else
  PHP
  REP #$30
  PHX : PHY
  PHB : PHK : PLB
  SEP #$30
  AND.b #$0F : PHA
  REP #$20
  LDA.l Boat_Marker : CMP.w #!Boat_Magic : BNE .no_stale
    JSR Boat_RecoverInterrupted
    JSR Boat_Clear
  .no_stale
  SEP #$30
  PLA : STA.b $00
  CMP.b #!Boat_StopCount : BCC .index_ok
    JMP .refuse
  .index_ok
  JSR Boat_TravelBlocked : BCC .travel_ok
    JMP .refuse
  .travel_ok
  REP #$30
  SEP #$20
  LDY.w #$0000
  .seek
    REP #$20
    TYX
    LDA.l Boat_CacheOffsets, X : TAX
    LDA.l Boat_Caches+0, X : AND.w #$00FF : STA.b $04
    LDA.b $8A : AND.w #$00FF : CMP.b $04 : BEQ .found_area
    SEP #$20
    INY : INY : CPY.w #!Boat_EndpointWords : BCC .seek
    JMP .refuse
  .found_area
  SEP #$20
  TYA : LSR A : CMP.b $00 : BNE .other_stop
    JMP .refuse
  .other_stop
  REP #$20
  LDA.b $20 : STA.l Boat_SaveY
  LDA.b $22 : STA.l Boat_SaveX
  TYX
  LDA.l Boat_CacheOffsets, X : TAX
  LDA.l Boat_Caches+8, X : STA.b $20
  LDA.l Boat_Caches+10, X : STA.b $22
  ; Same Map16 transform as GetMap16Tile, at the snapped pier anchor.
  LDA.b $20 : CLC : ADC.w #12 : SEC : SBC.w $0708
  AND.w $070A : ASL #3 : STA.b $06
  LDA.b $22 : CLC : ADC.w #8 : LSR #3
  SEC : SBC.w $070C : AND.w $070E : CLC : ADC.b $06
  STA.l Boat_PlankIndex : TAX
  LDA.l $7E2000, X : STA.l Boat_PlankTile
  TYX
  CMP.l Boat_OpenTiles, X : BEQ .tile_ok
    LDA.l Boat_SaveY : STA.b $20
    LDA.l Boat_SaveX : STA.b $22
    SEP #$20
    JMP .refuse
  .tile_ok
  SEP #$20
  LDA.l Boat_ArrivalFaces, X : EOR.b #$02
  STA.l Boat_Face : STA.b $2F
  LDA.b $00 : ASL A : ASL #4 : STA.b $02
  TYA : ORA.b $02 : STA.l Boat_Endpoint
  LDA.b $10 : STA.l Boat_SourceModule
  LDA.b #$00 : STA.l Boat_PlankChanged
  LDA.b #$01 : STA.l Boat_State
  LDA.b #$0C : STA.b $10
  REP #$20
  LDA.w #!Boat_Magic : STA.l Boat_Marker
  LDA.w #$0000 : STA.l Boat_Timer : STA.l Boat_LoadTries
  SEP #$20
  JSR Boat_SyncKorlUnlock
  PLB
  REP #$30
  PLY : PLX
  PLP
  SEC : RTL
  .refuse
  PLB
  REP #$30
  PLY : PLX
  PLP
  CLC : RTL
endif
}

; The existing arrival module dispatches here only with our marker. World
; AI and player input do not run while module $0C owns the scene.
Boat_Module:
{
  PHB : PHK : PLB
  SEP #$30
  LDA.l Boat_State : CMP.b #1 : BEQ .board
  CMP.b #2 : BEQ .depart
  CMP.b #3 : BEQ .load
  CMP.b #4 : BEQ .arrive
  JSR Boat_Cancel : BRA .done
  .board
  JSR Boat_Board : BRA .draw
  .depart
  JSR Boat_Depart : BRA .draw
  .load
  JSR Boat_Load : BRA .done
  .arrive
  JSR Boat_Arrive
  .draw
  JSL Arrival_LinkOAM_Main
  .done
  PLB : RTL
}

Boat_Board:
{
  LDA.b $F4 : AND.b #$80 : BEQ .move
    JMP Boat_Cancel
  .move
  LDA.l Boat_Face : STA.b $2F : LSR A : TAX
  LDA.l Boat_Directions, X : STA.b $26 : STA.b $67
  REP #$20
  TXA : ASL : TAX
  LDA.b $20 : CLC : ADC.l Boat_MoveY, X : STA.b $20
  LDA.b $22 : CLC : ADC.l Boat_MoveX, X : STA.b $22
  LDA.l Boat_Timer : INC A : STA.l Boat_Timer
  CMP.w #12
  SEP #$20
  BCC .animate
    ; One tile, one stripe: bounded well below a whole-hull live stamp.
    REP #$30
    LDA.l Boat_Endpoint : AND.w #$000F : TAX
    LDA.l Boat_ClosedTiles, X : TAY
    LDA.l Boat_PlankIndex : TAX
    TYA ; existing endpoint terrain, restored exactly on cancellation
    JSL Overworld_DrawMap16_Persist
    SEP #$30
    INC.b $14
    LDA.b #$01 : STA.l Boat_PlankChanged
    LDA.b #$02 : STA.l Boat_State
    STZ.b $26
    RTS
  .animate
  JSL Link_HandleMovingAnimation_FullLongEntry
  RTS
}

Boat_Depart:
{
  LDA.b $F4 : AND.b #$80 : BEQ .fade
    JMP Boat_Cancel
  .fade
  LDA.b $13 : BEQ .cross
  DEC.b $13
  RTS
  .cross
  REP #$30
  LDA.l Boat_Endpoint : AND.w #$00F0 : LSR #4 : TAX
  JSR Boat_CopyCache
  LDA.w #$0000 : STA.l Boat_LoadTries
  SEP #$30
  STZ.b $11 : STZ.b $B0
  LDA.b #$80 : STA.b $13
  LDA.b #$03 : STA.l Boat_State
  RTS
}

; Preserve Module08's frame schedule and normal loader/graphics ownership.
Boat_Load:
{
  LDA.b #$08 : STA.b $10
  PHB
  LDA.b #$00 : PHA : PLB
  JSL $0283BF
  PLB
  SEP #$30
  LDA.b $10 : CMP.b #$10 : BEQ .loaded
  LDA.b #$0C : STA.b $10
  REP #$20
  LDA.l Boat_LoadTries : INC A : STA.l Boat_LoadTries
  CMP.w #192
  SEP #$20
  BCC .wait
    ; Leave the cutscene and reload the valid source endpoint through the
    ; ordinary engine. No borrowed item, story bit or control lock remains.
    REP #$30
    LDA.l Boat_Endpoint : AND.w #$000F : TAX
    JSR Boat_CopyCache
    LDA.w #$0000 : STA.l Boat_Marker
    SEP #$30
    STZ.b $11 : STZ.b $B0
    LDA.b #$08 : STA.b $10
  .wait
  RTS
  .loaded
  LDA.b #$0C : STA.b $10
  STZ.b $11 : STZ.b $B0 : STZ.b $4B
  STZ.b $26 : STZ.b $67
  REP #$30
  LDA.l Boat_Endpoint : AND.w #$00F0 : LSR #4 : TAX
  SEP #$20
  LDA.l Boat_ArrivalFaces, X : STA.b $2F
  SEP #$10
  STZ.b $13
  LDA.b #$04 : STA.l Boat_State
  RTS
}

Boat_Arrive:
{
  LDA.b $13 : CMP.b #$0F : BCS .control
  INC.b $13
  RTS
  .control
  REP #$20
  LDA.w #$0000 : STA.l Boat_Marker
  SEP #$20
  ; Player control is module $09 on every overworld, including special areas.
  ; Module $0B is not a resident mode after the Q322 unification.
  LDA.b #$09 : STA.b $10 : STA.w $010C
  STZ.b $11 : STZ.b $B0 : STZ.b $26 : STZ.b $67
  JSR Boat_SyncKorlUnlock
  RTS
}

; M8. Grants permanent KORL_Unlocked ($7EF439 bit 0) once Zora Flippers ($7EF356)
; are owned, so ferry crossings after earning Flippers persist the boat unlock.
; Canonical writer lives in Items/korl_unlock.asm (KORL_SyncFromFlippers).
Boat_SyncKorlUnlock:
{
  JSL KORL_SyncFromFlippers
  RTS
}

Boat_Cancel:
{
  JSR Boat_RestorePlank
  REP #$20
  LDA.l Boat_SaveY : STA.b $20
  LDA.l Boat_SaveX : STA.b $22
  SEP #$20
  LDA.l Boat_SourceModule : STA.b $10
  LDA.b #$0F : STA.b $13
  STZ.b $26 : STZ.b $67
  JSR Boat_Clear
  RTS
}

Boat_RestorePlank:
{
  LDA.l Boat_PlankChanged : BEQ .done
  REP #$30
  LDA.l Boat_PlankIndex : TAX
  LDA.l Boat_PlankTile
  JSL Overworld_DrawMap16_Persist
  SEP #$30
  INC.b $14
  .done
  RTS
}

; Only recover a closed plank still owned by this source scene. A native
; reload/transition may have replaced the resident buffer; never trust the
; saved byte index alone. Entry is before TryBoard initializes endpoint Y.
Boat_RecoverInterrupted:
{
  PHP : REP #$30
  JSR Boat_CanRecoverPlank : BCC .done
    JSR Boat_RestorePlank
  .done
  PLP : RTS
}

; M16/X16; clobbers A/X/$00/$02/$06, returns carry only. State2 is the
; closed-plank departure phase, before destination loading owns the buffer.
Boat_CanRecoverPlank:
{
  LDA.l Boat_PlankChanged : AND.w #$00FF : CMP.w #$0001 : BEQ .closed
    CLC : RTS
  .closed
  LDA.l Boat_State : AND.w #$00FF : CMP.w #$0002 : BEQ .before_load
    CLC : RTS
  .before_load
  LDA.b $1B : AND.w #$00FF : BEQ .outdoor
    CLC : RTS
  .outdoor
  LDA.l SavedWorld : AND.w #$00FF : BEQ .light_world
    CLC : RTS
  .light_world
  LDA.l Boat_SourceModule : AND.w #$00FF : STA.b $02
  LDA.b $10 : AND.w #$00FF : CMP.b $02 : BEQ .same_module
    CLC : RTS
  .same_module
  CMP.w #$0009 : BEQ .play_module
  CMP.w #$000B : BEQ .play_module
    CLC : RTS
  .play_module
  LDA.l Boat_Endpoint : AND.w #$000F : CMP.w #$0004 : BCC .endpoint_range
    CLC : RTS
  .endpoint_range
  BIT.w #$0001 : BEQ .endpoint_aligned
    CLC : RTS
  .endpoint_aligned
  TAX
  LDA.l Boat_PlankTile : CMP.l Boat_OpenTiles, X : BEQ .captured_open
    CLC : RTS
  .captured_open
  LDA.l Boat_ClosedTiles, X : STA.b $00
  LDA.l Boat_CacheOffsets, X : TAX
  LDA.l Boat_Caches, X : AND.w #$00FF
  STA.b $02
  LDA.b $8A : AND.w #$00FF : CMP.b $02 : BEQ .same_area
    CLC : RTS
  .same_area
  JSR Boat_RecoveryIndex
  CMP.l Boat_PlankIndex : BEQ .same_index
    CLC : RTS
  .same_index
  CMP.w #$2000 : BCC .index_range
    CLC : RTS
  .index_range
  BIT.w #$0001 : BEQ .index_aligned
    CLC : RTS
  .index_aligned
  TAX
  LDA.l $7E2000, X : CMP.b $00 : BEQ .owned_closed_preimage
    CLC : RTS
  .owned_closed_preimage
  SEC : RTS
}

; Resolve the selected source anchor through the CURRENT native resident
; transform. A shifted/reloaded layout must not receive the captured index.
; X=source cache offset0/$32. Return current byte index in A; X unchanged.
Boat_RecoveryIndex:
{
  LDA.l Boat_Caches+8, X : CLC : ADC.w #12 : SEC : SBC.w $0708
  AND.w $070A : ASL #3 : STA.b $06
  LDA.l Boat_Caches+10, X : CLC : ADC.w #8 : LSR #3
  SEC : SBC.w $070C : AND.w $070E : CLC : ADC.b $06
  RTS
}

Boat_Clear:
{
  PHP : REP #$20
  LDA.w #$0000 : STA.l Boat_Marker
  PLP : RTS
}

; File-load/Continue may interrupt a scene. Clear transient ownership only;
; normal reload restores the saved map, art, collision and respawn policy.
Boat_ResetSession:
{
  PHP : REP #$20 : PHA
  JSR Boat_Clear
  PLA : PLP : RTL
}

; M16/X16, endpoint byte offset X=0 or2. Native $32-byte cache only.
; Clobbers A/X/Y; caller owns them. Scoped DBR7E copy restores DBR; DP is unchanged.
Boat_CopyCache:
{
  PHB
  SEP #$20
  LDA.b #$7E : PHA : PLB
  REP #$20
  LDA.l Boat_CacheOffsets, X : TAX
  LDY.w #$0000
  .copy
  LDA.l Boat_Caches, X : STA.w $C140, Y
  INX #2 : INY #2 : CPY.w #$0032 : BCC .copy
  LDA.w #!GoronCheckpoint_CacheRoom : STA.b $A0
  ; Same fresh-load flags as the existing cached-exit consumers.
  STZ.w $0696 : STZ.w $0698
  STZ.w $010A : STZ.w $04AA
  SEP #$20 : STZ.b $9B : REP #$20
  PLB
  RTS
}

%BoatNativePlacements()
Boat_CacheOffsets: dw $0000, $0032
Boat_MoveY: dw -1, 1, 0, 0
Boat_MoveX: dw 0, 0, -1, 1
Boat_Directions: db 8, 4, 2, 1

; Boat_HasStop (long helper for Ferryman / post-B1 fast travel)
; In: A = candidate native boat stop index (M=8).
; Out: C=1 if within !Boat_StopCount and basic world preconditions hold ($1B==0,
;      no follower $7EF3CC, SavedWorld $7EF3CA==0), C=0 otherwise. Preserves A/X/Y.
Boat_HasStop:
{
  PHP : SEP #$20 : PHA
  CMP.b #!Boat_StopCount : BCS .no
  LDA.b $1B : BNE .no
  LDA.l $7EF3CC : BNE .no                ; FollowerId
  LDA.l $7EF3CA : BNE .no                ; SavedWorld
  PLA : PLP : SEC : RTL
.no
  PLA : PLP : CLC : RTL
}

; Boat_StartCrossingFromDock
; Multi-stop dock crossing entrypoint (invokes Boat_StartCrossingFromNpc when on
; native $0030/$0099, and cleanly starts Module $0C crossing to dest stop 0|1
; when departing from extended Ferryman piers such as $A0 or $31).
; In: A = destination stop index (0..!Boat_StopCount-1), M=8.
; Out: C=1 crossing started ($10=$0C), C=0 blocked/refused.
Boat_StartCrossingFromDock:
{
  PHP : SEP #$30 : PHA
  ; Native $0030 / $0099 docks use exact Boat_StartCrossingFromNpc
  LDA.b $1B : BEQ + : JMP .refuse : +
  REP #$20
  LDA.b $8A
  CMP.w #$0030 : BEQ .native
  CMP.w #$0099 : BEQ .native
  SEP #$20

  ; Extended pier (e.g. $A0 Fishing Village, $31 Kalyxo East Pier)
  PLA
  JSL Boat_HasStop : BCC .refuse_after_pop
  PHA
  JSR Boat_TravelBlocked : BCC .dock_ok
    PLA
    BRA .refuse_after_pop
.dock_ok
  PLA
  PHP : REP #$30 : PHX : PHY : PHB
  PHK : PLB
  SEP #$20
  AND.b #$0F
  ASL A                                  ; word offset (0|2) into Boat_ArrivalFaces & Boat_CacheOffsets
  TAX
  LDA.l Boat_ArrivalFaces, X : EOR.b #$02 : STA.l Boat_Face
  TXA : ASL #4 : STA.l Boat_Endpoint     ; high nibble = dest word offset ($00|$20), low = $00
  LDA.b #$00 : STA.l Boat_PlankChanged
  LDA.b $10 : STA.l Boat_SourceModule
  REP #$20
  LDA.b $20 : STA.l Boat_SaveY
  LDA.b $22 : STA.l Boat_SaveX
  LDA.w #!Boat_Magic : STA.l Boat_Marker
  LDA.w #$0000 : STA.l Boat_Timer : STA.l Boat_LoadTries
  SEP #$20
  LDA.b #$02 : STA.l Boat_State          ; depart directly (fade -> copy target cache)
  LDA.b #$0C : STA.b $10
  PLB : REP #$30 : PLY : PLX : PLP
  PLP
  SEC
  RTL

.native
  SEP #$20
  PLA
  JSL Boat_StartCrossingFromNpc
  BCS .ok
    PLP : CLC : RTL
.ok
  PLP : SEC : RTL

.refuse
  PLA
.refuse_after_pop
  PLP
  CLC
  RTL
}

Boat_CodeEnd:
assert pc() <= $3AE000, "Ferry exceeds opening stream bound"

pushpc
; Six replaced bytes. The taken branch lands on the native bank-$02 RTS.
Boat_BoardReturn = $02A570
assert read1(Boat_BoardReturn) == $60, "Native boarding return must remain RTS"
assert read3($02A53C) == $0112AD && read3($02A53F) == $02E40D
org $02A53C ; @hook module=Overworld name=Boat_BoardGate kind=jsl target=Boat_BoardGate expected_m=8 expected_x=8
  JSL Boat_BoardGate
  BCS Boat_BoardReturn
assert pc() == $02A542
pullpc
