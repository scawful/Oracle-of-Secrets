; ==============================================================================
; Sprites/NPCs/ferryman.asm — Ferryman Multi-Stop Fast Travel NPC (Q-OOS-05)
; ==============================================================================
; Visible Boatman NPC at Kalyxo Docks ($30/$31) & Sea Zora Quay ($99/$A0).
; All code and stop tables live in Bank $6B (zero Bank $2B delta).
; Runs with DBR=$00 for all LowRAM/sprite table access (LoROM Bank $6B safety).
;
; Integrations:
;   1. Dedicated Ferryman sprite (!Sprite_Ferryman = $D0) auto-staged into
;      $7FDF80 on OW $30, $31, $99 (and $A0 when LyraTalker is disabled).
;      Sprite_OverworldReloadAll runs for day and night phase loads, so the
;      same staging covers both Day/Night sprite phases without a second hook.
;   2. Extensible Ferryman_StopTable mapping origin areas -> dock tile coords,
;      destination native boat stop index, and placeholder dialogue IDs.
;   3. Yes/No $1CE8 MsgChoice state machine calling Boat_StartCrossingFromDock
;      (no Map16 plank hunt; FollowerId/world/indoors refusals become blocked msgs).
;   4. LyraTalker entry 4 bridge (Ferryman_LyraTalkerInteract) when
;      !ENABLE_LYRA_TALKERS == 1.
; Dialogue: placeholder IDs only. Draft lines for scawful OK live in AFS
; scratchpad/auto_runs/.../MECH-02/evidence/BOATMAN_DIALOGUE_DRAFT.md.
; ==============================================================================

if not(defined("POST_B1_WRAM_DEFINED"))
  !POST_B1_WRAM_DEFINED = 1
  Ferryman_MenuState        = $7F5F62
  Ferryman_DestStop         = $7F5F63
  Ferryman_OriginStop       = $7F5F64
  Ferryman_StagedArea       = $7F5F65
  Ferryman_SprSlot          = $7F5F66
  GaroDuel_State            = $7F5F67
  GaroDuel_Hits             = $7F5F68
  GaroDuel_Timer            = $7F5F69
  GaroDuel_IFrames          = $7F5F6A
  GaroDuel_AreaStamp        = $7F5F6B
  Crescent_DuelState        = $7F5F6C
  Crescent_DuelHits         = $7F5F6D
  Crescent_TempScratch      = $7F5F6E
  FaroreSwap_Active         = $7F5F6F
  FaroreSwap_PartnerReady   = $7F5F70
  FaroreSwap_Cooldown       = $7F5F71
  FaroreSwap_SavedMask      = $7F5F72
  FaroreSwap_SavedGfx       = $7F5F73
  FaroreSwap_AnchorX        = $7F5F74
  FaroreSwap_AnchorY        = $7F5F76
  FaroreSwap_AnchorRoom     = $7F5F78
  FaroreSwap_AllowOverride  = $7F5F7A
  FaroreSwap_InputPrev      = $7F5F7B
endif

!Sprite_Ferryman          = $D0
!Ferryman_StopStride      = 10

; Harbor close (Act I, scawful 2026-11-30 "Marked set"). Expanded-bank IDs
; 0x256-0x25A (registry owner act1-harbor-close). Vanilla $0165 is no longer used.
!HarborMsg_GuardClosed    = $0256   ; G1 guard before D3
!HarborMsg_GuardOpen      = $0257   ; G3 guard after D3 (once, then he walks to the boat)
!HarborMsg_FerryClosed    = $0258   ; F1 ferryman before D3
!FerryMsg_Prompt_ToQuay   = $0259   ; F2 "Need a ride across?" Yes/No
!FerryMsg_Prompt_ToDocks  = $0259
!FerryMsg_Blocked         = $025A   ; follower/world/indoors refusal reuses F3
!FerryMsg_Declined        = $025A   ; F3 "Suit yourself."

; Docks guard: shared sprite !Sprite_Ferryman with SprSubtype = 1, spawned by code
; at west pier tile (11,15) of area $30 (cell key $00FB, pixel X=$00B0 Y=$0CF0).
!HarborGuard_Subtype      = $01
!HarborGuard_CellKey      = $00FB
!HarborGuard_YLowMin      = $E0     ; ferryman rows sit at Y low $40; guard at $F0
; One man (scawful 2026-12-01): the guard IS the ferryman. While he guards the gate the
; stop-0 boat cell stays empty; after G3 he walks to stop 0 tile (10,20) and turns ferryman.
!HarborGuard_BoatX        = $A0     ; stop 0 pixel X (tile 10), X high = $00
!HarborGuard_BoatY        = $0D40   ; stop 0 pixel Y ($0C00 area origin + tile 20 * 16)
!HarborGuard_ActWalk      = $01     ; SprAction while walking to the boat

; ---------------------------------------------------------
; Sprite Properties for custom slot !Sprite_Ferryman ($D0)
; Note: %Set_Sprite_Properties uses pushpc/org/pullpc around property tables
; and keeps Bank $6B PC intact.
; ---------------------------------------------------------
!SPRID              = !Sprite_Ferryman
!NbrTiles           = 02
!Harmless           = 01
!HVelocity          = 00
!Health             = 00
!Damage             = 00
!DeathAnimation     = 01
!ImperviousAll      = 01
!SmallShadow        = 00
!Shadow             = 01
!Palette            = 00
!Hitbox             = 09
!Persist            = 01
!Statis             = 01
!CollisionLayer     = 00
!CanFall            = 00
!DeflectArrow       = 01
!WaterSprite        = 00
!Blockable          = 00
!Prize              = 00
!Sound              = 00
!Interaction        = 00
!Statue             = 00
!DeflectProjectiles = 01
!ImperviousArrow    = 01
!ImpervSwordHammer  = 01
!Boss               = 00

%Set_Sprite_Properties(Ferryman_Prep, Ferryman_Main)

; ---------------------------------------------------------
; Overworld Reload Hook ($09C4A7 inside Sprite_OverworldReloadAll)
; Replaces JSR $C55E : PLB (4 bytes) leaving RTL ($09C4AB) untouched.
; Stages Boatman into $7FDF80 before $09C55E spawns on-screen sprites.
; ---------------------------------------------------------
pushpc
assert read4($09C4A7) == $ABC55E20, "Ferryman: $09C4A7 Sprite_OverworldReloadAll tail moved"
assert read2($09C59C) == $6BAB, "Ferryman: $09C59C PLB/RTL trampoline moved"
org $09C4A7 ; @hook module=Sprites name=Ferryman_OnOWReload kind=jml target=Ferryman_OnOWReload expected_m=8 expected_x=8 protected_size=4
  JML Ferryman_OnOWReload
assert pc() == $09C4AB
pullpc

; ---------------------------------------------------------
; Extensible Ferryman Stop Table
; Row layout (10 bytes, terminated by area == $FF):
;   +0: area_id ($8A)
;   +1: spawn_tile_x (0..63 relative to area origin)
;   +2: spawn_tile_y (0..63 relative to area origin)
;   +3: dest_native_stop (destination index for Boat_StartCrossingFromNpc)
;   +4..+5: prompt_msg (16-bit Yes/No message ID)
;   +6..+7: blocked_msg (16-bit follower/world/indoors blocked msg ID)
;   +8..+9: decline_msg (16-bit declined msg ID)
; Add new dock stops simply by inserting another 10-byte row before $FF.
; ---------------------------------------------------------
Ferryman_StopTable:
  ; Stop 0: Kalyxo Docks West Pier ($30) -> crosses to Sea Zora Quay (stop 1)
  db $30, 10, 20, $01
  dw !FerryMsg_Prompt_ToQuay, !FerryMsg_Blocked, !FerryMsg_Declined
  ; Stop 1: Sea Zora Quay ($99) -> crosses to Kalyxo Docks (stop 0)
  db $99, 23, 18, $00
  dw !FerryMsg_Prompt_ToDocks, !FerryMsg_Blocked, !FerryMsg_Declined
  ; Stop 2: Fishing Village Quay ($A0) -> crosses to Kalyxo Docks (stop 0)
  db $A0, 26, 29, $00
  dw !FerryMsg_Prompt_ToDocks, !FerryMsg_Blocked, !FerryMsg_Declined
  ; Stop 3: Kalyxo Docks East Pier ($31) -> parent $30 West Pier (10,20) -> crosses to Sea Zora Quay (stop 1)
  db $31, 10, 20, $01
  dw !FerryMsg_Prompt_ToQuay, !FerryMsg_Blocked, !FerryMsg_Declined
  db $FF
Ferryman_StopTableEnd:
!Ferryman_NumStops = (Ferryman_StopTableEnd-Ferryman_StopTable-1)/!Ferryman_StopStride

; ---------------------------------------------------------
; Ferryman_OnOWReload
; Entered from $09C4A7 with DBR=$09, M=8, X=8 (caller DBR already on stack).
; Calls Ferryman_StageCurrentArea, then transfers to $09:C55E which
; returns cleanly via $09:C59D (PLB : RTL).
; ---------------------------------------------------------
Ferryman_OnOWReload:
{
  PHP : PHX : PHY
  SEP #$30
  JSL Ferryman_StageCurrentArea
  JSL Ferryman_StageDocksGuard
  PLY : PLX : PLP
  PEA $C59B                              ; $09:C59C (PLB : RTL) - 1
  JML $09C55E                            ; Sprite_OverworldReloadAll_part_two
}

; ---------------------------------------------------------
; Ferryman_FindStopByArea
; In: A = Overworld area ID ($8A), M=8.
; Out: C=1 if found with X = row index (0..N-1), Y = byte offset in StopTable;
;      C=0 if area is not a dock stop. Clobbers A/X/Y.
; ---------------------------------------------------------
Ferryman_FindStopByArea:
{
  SEP #$30
  STA.l Crescent_TempScratch             ; save target area across table scan
  LDY.b #$00
  LDX.b #$00
.next
  LDA.l Ferryman_StopTable, X
  CMP.b #$FF : BEQ .not_found
  CMP.l Crescent_TempScratch : BEQ .found
  TXA : CLC : ADC.b #!Ferryman_StopStride : TAX
  INY
  BRA .next
.found
  PHX : TYX : PLY                        ; X = row index, Y = byte offset
  SEC
  RTL
.not_found
  CLC
  RTL
}

; ---------------------------------------------------------
; Ferryman_StageCurrentArea
; If on Overworld ($1B == 0) in a registered dock area, writes
; (!Sprite_Ferryman + 1) to Overworld_LoadSprites ($09C528) 4x4-block cell key:
;   (((tile_y >> 4) << 2) | (tile_x >> 4)) << 8 | ((tile_y & $0F) << 4) | (tile_x & $0F)
; when that cell in $7FDF80 is empty.
; On $A0, yields to LyraTalker's ShopMan boatman when !ENABLE_LYRA_TALKERS == 1.
; ---------------------------------------------------------
Ferryman_StageCurrentArea:
{
  PHP : SEP #$30 : PHB
  LDA.b #$00 : PHA : PLB

  LDA.b $1B : BEQ + : JMP .done : +      ; Overworld only
  LDA.b $8A
if !ENABLE_LYRA_TALKERS == 1
  CMP.b #$A0 : BNE + : JMP .done : +     ; LyraTalker entry 4 already stands at (26,29)
endif
  JSL Ferryman_FindStopByArea : BCS + : JMP .done : +

  PHA
  TXA : STA.l Ferryman_OriginStop
  PLA
  STA.l Ferryman_StagedArea

  ; Preserve caller zero-page scratch $00-$03 across block-key math.
  LDA.b $00 : PHA : LDA.b $01 : PHA
  LDA.b $02 : PHA : LDA.b $03 : PHA

  TYX
  LDA.l Ferryman_StopTable+2, X          ; tile_y (0..63)
  AND.b #$3F : STA.b $00
  LDA.l Ferryman_StopTable+1, X          ; tile_x (0..63)
  AND.b #$3F : STA.b $01

  ; Wide $30/$31 shares parent $30 (10,20) on the west pier; if $09C4AC loaded
  ; subscreen $31 ($0FBC = $0200, i.e. $0FBD == $02), adjust tile_x by -32 only
  ; when tile_x >= 32 (skip without wrapping negative when tile_x < 32).
  LDA.b $8A : AND.b #$FE : CMP.b #$30 : BNE .coord_ok
  LDA.w $0FBD : CMP.b #$02 : BNE .coord_ok
    LDA.b $01 : CMP.b #$20 : BCC .skip_write
    SEC : SBC.b #$20 : AND.b #$3F : STA.b $01
.coord_ok
  LDA.b $00 : LSR #4 : ASL #2 : STA.b $02 ; (tile_y >> 4) << 2
  LDA.b $01 : LSR #4 : CLC : ADC.b $02
  STA.b $03                               ; high byte = block (y>>4)*4 + (x>>4)
  LDA.b $00 : AND.b #$0F : ASL #4 : STA.b $02
  LDA.b $01 : AND.b #$0F : ORA.b $02
  STA.b $02                               ; low byte = ((ty&$0F)<<4)|(tx&$0F)

  REP #$30
  LDA.b $02
  TAX
  SEP #$20
  JSL HarborGuard_IsActive : BCS .skip_write ; one man: he is at the gate, boat stop empty
  LDA.l $7FDF80, X : BNE .skip_write     ; never clobber an authored room actor
    LDA.b #(!Sprite_Ferryman+1)
    STA.l $7FDF80, X
.skip_write
  SEP #$10
  PLA : STA.b $03 : PLA : STA.b $02
  PLA : STA.b $01 : PLA : STA.b $00
  LDA.b #$00 : STA.l Ferryman_MenuState

.done
  PLB : PLP
  RTL
}

; ---------------------------------------------------------
; Ferryman_StageDocksGuard
; Stages the Docks guard (shared sprite, subtype set in Prep) on the west pier of
; $30 until D3 is done AND his gate-open line has been shown once. No ROM
; sprite-table write: the cell lives only in $7FDF80 for the current load.
; Called from Ferryman_OnOWReload with M=8, X=8. Preserves caller state.
; ---------------------------------------------------------
Ferryman_StageDocksGuard:
{
  PHP : SEP #$30 : PHB
  LDA.b #$00 : PHA : PLB

  LDA.b $1B : BNE .done                  ; Overworld only
  LDA.w $0FBD : CMP.b #$02 : BEQ .done   ; east subscreen view: pier is not loaded
  JSL HarborGuard_IsActive : BCC .done

  REP #$10
  LDX.w #!HarborGuard_CellKey
  SEP #$20
  LDA.l $7FDF80, X : BNE .skip_write     ; never clobber an authored room actor
    LDA.b #(!Sprite_Ferryman+1)
    STA.l $7FDF80, X
.skip_write
  SEP #$10
.done
  PLB : PLP
  RTL
}

; ---------------------------------------------------------
; HarborGuard_IsActive
; C=1 while the Docks dockhand holds the west pier gate: area $30/$31, after the
; intro, and not (D3 done AND gate-open line seen). In: M=8 (X any width), DBR any.
; Clobbers A only.
; ---------------------------------------------------------
HarborGuard_IsActive:
{
  LDA.b $8A : AND.b #$FE : CMP.b #$30 : BNE .no
  LDA.l GameState : CMP.b #!GameState_KydrogComplete : BCC .no ; intro arrival unaffected
  LDA.l Crystals : AND.b #!Crystal_D3_KalyxoCastle : BEQ .yes
  LDA.l HarborGuardFlags : AND.b #!HarborGuard_GateOpenSeen : BNE .no
.yes
  SEC
  RTL
.no
  CLC
  RTL
}

; ---------------------------------------------------------
; Ferryman_Prep (Sprite !Sprite_Ferryman = $D0)
; Called with X = sprite slot, DBR=$06 (reset to $00 safely), M=8, X=8.
; ---------------------------------------------------------
Ferryman_Prep:
{
  PHP : PHB
  LDA.b #$00 : PHA : PLB
  SEP #$30

  LDA.b #$01 : STA.w SprGfx, X           ; stationary ShopMan facing pose
  ; Sprite_DrawMultiple ($05DFB2) XORs $05F8FB+$0C (pal 6, page 0) with $04 ($0F50):
  ; $05 sets bit 0 (VRAM page 1 = Slot 0 $BE) and selects palette 4 (OBJ4 $1BD272,
  ; skin/warm cream tunic, rain-math safe across $30/$99/$A0).
  LDA.b #$05 : STA.w $0F50, X
  LDA.b #$00
  STA.w SprAction, X
  STA.w SprMiscA, X
  STA.w SprMiscB, X
  STA.w SprSubtype, X

  ; Docks guard: same sprite, Y low >= $E0 on $30/$31 (ferryman rows are at $40).
  ; He must not claim Ferryman_SprSlot / Ferryman_DestStop from the ferryman.
  LDA.b $8A : AND.b #$FE : CMP.b #$30 : BNE .not_guard
  LDA.w SprY, X : CMP.b #!HarborGuard_YLowMin : BCC .not_guard
    LDA.b #!HarborGuard_Subtype : STA.w SprSubtype, X
    LDA.b #$FF : STA.w SprMiscB, X
    PLB : PLP
    RTL
.not_guard
  TXA : STA.l Ferryman_SprSlot

  PHX
  LDA.b $8A
  JSL Ferryman_FindStopByArea : BCC .default_stop
    TYX
    LDA.l Ferryman_StopTable+3, X
    STA.l Ferryman_DestStop
    TXA
    PLX
    STA.w SprMiscB, X                    ; cache StopTable byte offset
    BRA .done
.default_stop
  PLX
  LDA.b #$FF : STA.w SprMiscB, X
.done
  PLB : PLP
  RTL
}

; ---------------------------------------------------------
; Ferryman_Draw
; Draws visible Boatman NPC using vanilla Shopkeeper OAM draw ($05F91B).
; Requires DBR=$00, M/X=8, X = sprite slot.
; ---------------------------------------------------------
Ferryman_Draw:
{
  LDA.b $1A : LSR #4 : AND.b #$01
  STA.w SprGfx, X
  JSL $05F91B                            ; SpriteDraw_Shopkeeper
  RTS
}

; ---------------------------------------------------------
; Ferryman_Main (Sprite !Sprite_Ferryman = $D0)
; ---------------------------------------------------------
Ferryman_Main:
{
  PHB : LDA.b #$00 : PHA : PLB
  SEP #$30

  JSR Ferryman_Draw

  ; Active gameplay check ($0DD0==9, not frozen/transitioning, unpaused)
  LDA.w SprState, X : CMP.b #$09 : BNE .exit
  LDA.w SprFreeze : ORA.b $11 : BNE .exit
  LDA.w $0FC1 : BNE .exit
  LDA.w $0F00, X : BNE .exit

  JSL $1EF4F3                            ; Sprite_PlayerCantPassThrough
  LDA.w SprSubtype, X : CMP.b #!HarborGuard_Subtype : BNE .ferryman
    JSR HarborGuard_Process
    BRA .exit
.ferryman
  JSR Ferryman_ProcessState

.exit
  PLB
  RTL
}

; ---------------------------------------------------------
; HarborGuard_Process (shared sprite, SprSubtype = !HarborGuard_Subtype)
; In: X = sprite slot, DBR=$00, M=8, X=8, active gameplay already checked.
; Wall: while Link's X is within tiles 10-13 of the pier (sprX-$10 .. sprX+$2F)
; and within $0C px of the guard's Y, Link is pushed back to sprY +/- $0C on the
; side he is on (blocks both directions). Within $18 px, the guard speaks once per
; $60-frame cooldown: G1 before D3. After D3 he says G3, the "seen" bit is set and
; he walks 1 px/frame to the stop-0 boat tile, then becomes the ferryman there
; (subtype 0). Later loads stage him only at the boat (Ferryman_StageCurrentArea).
; ---------------------------------------------------------
HarborGuard_Process:
{
  SEP #$20
  LDA.w SprAction, X : CMP.b #!HarborGuard_ActWalk : BNE .guarding
    JMP HarborGuard_WalkToBoat
.guarding
  LDA.w SprXH, X : XBA : LDA.w SprX, X   ; A16 = guard X
  REP #$20
  EOR.w #$FFFF : SEC : ADC.b $22         ; LinkX - guardX
  CLC : ADC.w #$0010
  CMP.w #$0040 : BCS .none               ; outside pier columns 10-13

  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X   ; A16 = guard Y
  REP #$20
  EOR.w #$FFFF : SEC : ADC.b $20         ; dY = LinkY - guardY (signed)
  PHA
  CLC : ADC.w #$0018
  CMP.w #$0030 : BCC .near
    PLA
    BRA .none
.near
  PLA
  BMI .north
  CMP.w #$000C : BCS .talk               ; at least $0C south: not touching
  EOR.w #$FFFF : SEC : ADC.w #$000C      ; push south: delta = $0C - dY
  BRA .apply
.north
  CMP.w #$FFF4 : BCC .talk               ; more than $0C north: not touching
  CLC : ADC.w #$000C : EOR.w #$FFFF : INC A ; push north: delta = -(dY + $0C)
.apply
  CLC : ADC.b $20 : STA.b $20

.talk
  SEP #$20
  LDA.w SprTimerA, X : BNE .none
  LDA.b #$60 : STA.w SprTimerA, X
  LDA.l Crystals : AND.b #!Crystal_D3_KalyxoCastle : BNE .open
  LDA.b #!HarborMsg_GuardClosed&$FF : LDY.b #!HarborMsg_GuardClosed>>8
  JSL $05E219                            ; Sprite_ShowMessageUnconditional
  RTS

.open
  LDA.l HarborGuardFlags : ORA.b #!HarborGuard_GateOpenSeen
  STA.l HarborGuardFlags
  LDA.b #!HarborMsg_GuardOpen&$FF : LDY.b #!HarborMsg_GuardOpen>>8
  JSL $05E219
  LDA.b #!HarborGuard_ActWalk : STA.w SprAction, X ; walks to his boat next
  RTS

.none
  SEP #$20
  RTS
}

; ---------------------------------------------------------
; HarborGuard_WalkToBoat
; In: X = sprite slot, DBR=$00, M=8, X=8. One px per frame west to BoatX, then
; south to BoatY. On arrival he turns into the stop-0 ferryman: subtype 0, idle
; menu, MiscB=$FF (ProcessState re-reads the stop row), claims Ferryman_SprSlot.
; ---------------------------------------------------------
HarborGuard_WalkToBoat:
{
  LDA.w SprX, X : CMP.b #!HarborGuard_BoatX : BEQ .south
    BCC .east
    DEC.w SprX, X
    RTS
.east
    INC.w SprX, X
    RTS
.south
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  CMP.w #!HarborGuard_BoatY : BCS .arrived
  INC A
  SEP #$20
  STA.w SprY, X : XBA : STA.w SprYH, X
  RTS
.arrived
  SEP #$20
  LDA.b #$00
  STA.w SprSubtype, X
  STA.w SprAction, X
  STA.w SprMiscA, X
  STA.l Ferryman_MenuState
  LDA.b #$FF : STA.w SprMiscB, X
  TXA : STA.l Ferryman_SprSlot
  RTS
}

; ---------------------------------------------------------
; Ferryman_LyraTalkerInteract
; JML target from Sprites/NPCs/lyra_talker.asm when SprMiscA == #$04 ($A0).
; LyraTalker_Main has already drawn ShopMan and run CantPassThrough.
; Runs with DBR=$00 and finishes via RTL cleanly.
; ---------------------------------------------------------
Ferryman_LyraTalkerInteract:
{
  PHB : LDA.b #$00 : PHA : PLB
  SEP #$30
  PHX
  LDA.b $8A
  JSL Ferryman_FindStopByArea : BCC .fallback
    TYX
    LDA.l Ferryman_StopTable+3, X
    STA.l Ferryman_DestStop
    TXA
    PLX
    STA.w SprMiscB, X
    JSR Ferryman_ProcessState
    PLB : RTL
.fallback
  PLX
  LDA.b #!FerryMsg_Prompt_ToDocks&$FF : LDY.b #!FerryMsg_Prompt_ToDocks>>8
  JSL $05E1A7
  PLB
  RTL
}

; ---------------------------------------------------------
; Ferryman_SelectStop
; Extensible stop-selection API (for tests & future multi-destination picker).
; In: A = index into Ferryman_StopTable (0..!Ferryman_NumStops-1), M=8.
; Out: C=1 valid & selected into Ferryman_DestStop, C=0 out of range.
; ---------------------------------------------------------
Ferryman_SelectStop:
{
  PHP : SEP #$30 : PHA : PHX : PHY
  CMP.b #!Ferryman_NumStops : BCS .bad
  ; Compute offset = A * 10
  ASL A                                  ; *2
  STA.l Crescent_TempScratch
  ASL #2                                 ; *8
  CLC : ADC.l Crescent_TempScratch       ; *10
  TAX
  LDA.l Ferryman_StopTable+3, X
  STA.l Ferryman_DestStop
  PLY : PLX : PLA : PLP
  SEC
  RTL
.bad
  PLY : PLX : PLA : PLP
  CLC
  RTL
}

; ---------------------------------------------------------
; Ferryman_ProcessState
; Shared Yes/No choice menu ($7E1CE8) & crossing invocation state machine.
; States (Ferryman_MenuState):
;   0 = idle: wait for A-press solicitation ($05E1A7); opens dialog & moves to 1.
;   1 = prompt_wait: wait until module $10 != #$0E, then evaluate MsgChoice ($1CE8):
;       0 (Yes) -> invoke Boat_StartCrossingFromDock (or show blocked msg on failure)
;       !=0 (No)-> show decline msg & return to 0.
;   3 = crossing_lock: clear back to 0 once gameplay module resumes ($10 == #$09).
; ---------------------------------------------------------
Ferryman_ProcessState:
{
  LDA.w SprMiscB, X : CMP.b #$FF : BNE .have_row
    PHX
    LDA.b $8A : JSL Ferryman_FindStopByArea : BCC .no_row
    TYA
    PLX
    STA.w SprMiscB, X
    BRA .have_row
.no_row
    PLX
    RTS
.have_row
  TAY                                    ; Y = StopTable byte offset, X = sprite slot

  LDA.l Ferryman_MenuState
  BEQ .state_idle
  CMP.b #$01 : BEQ .state_wait_choice
  CMP.b #$03 : BEQ .state_crossing_done
  LDA.b #$00 : STA.l Ferryman_MenuState
.done
  RTS

.state_crossing_done
  LDA.b $10 : CMP.b #$0C : BEQ .done
    LDA.b #$00 : STA.l Ferryman_MenuState
    RTS

.state_idle
  ; Harbor closed until D3 (F1). Every stop, before any crossing offer.
  LDA.l Crystals : AND.b #!Crystal_D3_KalyxoCastle : BNE .harbor_open
    LDA.b #!HarborMsg_FerryClosed&$FF : LDY.b #!HarborMsg_FerryClosed>>8
    JSL $05E1A7                          ; Sprite_ShowSolicitedMessage
    RTS
.harbor_open
  ; First check if ferry crossing preconditions allow prompt, else show blocked msg on talk
  PHX
  TYX
  LDA.l Ferryman_StopTable+3, X          ; destination native boat stop
  JSL Boat_HasStop : BCS .can_offer
    LDA.l Ferryman_StopTable+6, X
    PHA
    LDA.l Ferryman_StopTable+7, X
    TAY
    PLA
    PLX
    JSL $05E1A7                          ; Sprite_ShowSolicitedMessage
    RTS

.can_offer
  LDA.l Ferryman_StopTable+3, X : STA.l Ferryman_DestStop
  LDA.l Ferryman_StopTable+4, X
  PHA
  LDA.l Ferryman_StopTable+5, X
  TAY
  PLA
  PLX
  JSL $05E1A7                            ; Sprite_ShowSolicitedMessage (Yes/No dialog)
  BCC .done
    LDA.b #$01 : STA.l Ferryman_MenuState
    RTS

.state_wait_choice
  LDA.b $10 : CMP.b #$0E : BEQ .done     ; Wait for dialog box module ($0E) to finish
  LDA.l $7E1CE8 : BNE .declined          ; 0 = Yes, nonzero = No

  ; Yes selected -> attempt real kalyxo_boat.asm crossing
  LDA.l Ferryman_DestStop
  JSL Boat_StartCrossingFromDock
  BCC .crossing_blocked
    LDA.b #$03 : STA.l Ferryman_MenuState
    RTS

.crossing_blocked
  LDA.b #$00 : STA.l Ferryman_MenuState
  PHX
  TYX
  LDA.l Ferryman_StopTable+6, X
  PHA
  LDA.l Ferryman_StopTable+7, X
  TAY
  PLA
  PLX
  JSL $05E219                            ; Sprite_ShowMessageUnconditional
  RTS

.declined
  LDA.b #$00 : STA.l Ferryman_MenuState
  PHX
  TYX
  LDA.l Ferryman_StopTable+8, X
  PHA
  LDA.l Ferryman_StopTable+9, X
  TAY
  PLA
  PLX
  JSL $05E219                            ; Sprite_ShowMessageUnconditional
  RTS
}

Ferryman_Bank6B_End:
assert pc() <= $6B9000, "Ferryman overlapped Garo Bank $6B slice ($6B9000)"
