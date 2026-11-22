; =========================================================
; Richard quest (!ENABLE_RICHARD_QUEST)
;
; scawful 2026-11-15: the Wayward Village lady paces back and forth but does
; not call the guards; she wants her dog Richard. Richard is a night-only
; palette swap of the village dog. Once Link finds him she runs inside,
; excited, with the dog, and afterwards she is inside the house with a
; reward. Her house is room $106 (new interior), reached from the map $23 house door (entrance $48).
;
; Pieces (all gated by this file's include, so flag-off bytes are master):
; 1. Old Snitch $3D subtype 0 (vanilla bank $05):
;    - prep  $06886E JSL SpritePrep_Snitch     -> RichardLady_Prep
;    - main  $06C053 JSL Sprite_3D_OldSnitch   -> RichardLady_Main
;    - meander contact $05E776 JSL Sprite_ShowMessageOnContact
;                                              -> RichardLady_Talk
;      Only map !RichardLadyMap is changed. Elsewhere every path JMLs to the
;      vanilla routine, so other snitches still call the guards.
;    Talk is solicited (face + A) and never reaches Snitch_SpawnGuard.
; 2. Village dog $25 (Sprites/NPCs/village_dog.asm, bank $31) subtypes:
;      1 home Richard beside the lady, 2 field Richard (night), 3 indoor.
;    Any nonzero subtype XORs the OAM palette bits (!RichardPaletteXor).
; 3. RichardQuest_Tick (JSL from HUD_ClockDisplay, every frame) spawns the
;    field Richard from RichardFieldSpawn at night, and the indoor lady and
;    Richard in room !RichardShedRoom after delivery.
;
; Save state: RichardQuestFlags ($7EF3C4, Core/sram.asm). Old saves read 00:
; quest not started.
; Dialogue: $22F-$232 in Data/dialogue/expanded_messages.json, provisionally
; approved by scawful 2026-11-22, pending ridoyie review.
; Included from Overworld/overworld.asm (bank $34 free space).
; =========================================================

!RichardLadyMap      = $23     ; Wayward Village (large area parent)
!RichardShedRoom     = $0106   ; Richard lady house interior (entrance $48)
!RichardRewardItem   = $17     ; Piece of Heart (receipt ID)
!RichardPaletteXor   = $0A     ; OAM vhoopppc: $37 (pal 3) -> $3D (pal 6, gray outdoors)
!RichardPaletteXorIn = $0C     ; $37 (pal 3) -> $3B (pal 5, same gray in room $106)
!RichardLadySpeed    = $18     ; 1.5 px/frame
!RichardDogSpeed     = $1A
!RichardRunAction    = $04     ; past the vanilla Snitch jump table (0-3)

; Lady lines are expanded messages $22F-$232; Found reuses vanilla "Bark! Bark!".
!RichardMsg_Pacing   = $022F
!RichardMsg_Delivery = $0230
!RichardMsg_Reward   = $0231
!RichardMsg_Thanks   = $0232
!RichardMsg_Found    = $001B

; Indoor placement, room-local pixels (0-511) in !RichardShedRoom.
; Board option A (no room edit): lady in the empty pot slot above the door,
; Richard beside her. Option B (two center pots removed) uses
; lady $0178/$019C, Richard $0188/$01AC.
!RichardIndoorLadyX  = $0178
!RichardIndoorLadyY  = $01B4
!RichardIndoorDogX   = $0166
!RichardIndoorDogY   = $01BC

; Outdoor home placement on OW $23 (tile16 (9, 26), matching Phase 1 ROM list).
; Used as a Phase 2 / nighttime fallback because Phase 2 omits sprite $3D.
!RichardHomeLadyX    = $0690
!RichardHomeLadyY    = $09A0

; ---------------------------------------------------------
; Data. Field spawn site: open design question (the village study may move
; it to a gated spot). Temporary test spot (scawful 2026-11-15): map $2B,
; reachable on foot from the village. Old placeholder: map $24 (2448,2172),
; inside the moat and tree ring, not reachable on foot.
; Layout: db area $8A (parent for large areas), dw world X, dw world Y,
;         db map/quadrant (documentation for the design table only).
RichardFieldSpawn:
  db $23               ; $8A at runtime: large area parent of map $2B
  dw $073A             ; world X 1850
  dw $0B0E             ; world Y 2830
  db $2B               ; map $2B, tile16 (19,16)

; Run path from the lady's pacing row to the shed door (door faces south).
; dw X, dw Y, db facing (0 up, 1 down, 2 left, 3 right); $FF ends.
RichardShedPath:
  dw 1644, 2464 : db $02
  dw 1644, 2604 : db $01
  dw 1680, 2604 : db $03
  dw 1680, 2584 : db $00
  dw $0000, $0000 : db $FF

; ---------------------------------------------------------
; Carry set at night (18:00-05:59). Plain clock read: no GameState rules.
RichardQuest_IsNight:
{
  LDA.l TimeState.Hours : CMP.b #$12 : BCS .night
  CMP.b #$06 : BCC .night
  CLC
  RTS
.night
  SEC
  RTS
}

; In: $00 = sprite ID, $01 = subtype. Carry set if a live sprite matches.
; Clobbers A, Y.
RichardQuest_FindSprite:
{
  LDY.b #$0F
.next
  LDA.w SprState, Y : BEQ .skip
  LDA.w SprType, Y : CMP.b $00 : BNE .skip
  LDA.w SprSubtype, Y : CMP.b $01 : BNE .skip
  SEC
  RTS
.skip
  DEY : BPL .next
  CLC
  RTS
}

; In: A = sprite ID, $09 = subtype. Out: N clear and Y = new slot on
; success. Copies Link's layer. X is preserved.
; Sprite_SpawnDynamically overwrites $00-$08 (usdasm #_1DF674), so callers
; keep their inputs in $09-$0B.
RichardQuest_Spawn:
{
  JSL Sprite_SpawnDynamically : BMI .fail
  LDA.b $09 : STA.w SprSubtype, Y
  LDA.b $EE : STA.w SprFloor, Y
  LDA.b #$00
.fail
  RTS
}

; ---------------------------------------------------------
; Walk sprite X along RichardShedPath. SprMiscB = waypoint index.
; In: A = speed, DB = this bank. Out: carry set when the path is done.
RichardQuest_RunPath:
{
  STA.b $0D
  STZ.b $0C
  LDA.w SprMiscB, X : ASL #2 : CLC : ADC.w SprMiscB, X : TAY
  LDA.w RichardShedPath+4, Y : CMP.b #$FF : BNE .walk
    SEC
    RTS
.walk
  STA.w SprMiscC, X : STA.w SprMiscE, X

  ; ---- X axis
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.w RichardShedPath, Y
  BPL .x_right_of
    CMP.w #$FFFE : BCS .x_there
    SEP #$20
    LDA.b $0D : BRA .x_set
.x_right_of
  CMP.w #$0002 : BCC .x_there
    SEP #$20
    LDA.b $0D : EOR.b #$FF : INC A : BRA .x_set
.x_there
  LDA.w RichardShedPath, Y
  SEP #$20
  STA.w SprX, X : XBA : STA.w SprXH, X
  INC.b $0C
  LDA.b #$00
.x_set
  STA.w SprXSpeed, X

  ; ---- Y axis
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.w RichardShedPath+2, Y
  BPL .y_below
    CMP.w #$FFFE : BCS .y_there
    SEP #$20
    LDA.b $0D : BRA .y_set
.y_below
  CMP.w #$0002 : BCC .y_there
    SEP #$20
    LDA.b $0D : EOR.b #$FF : INC A : BRA .y_set
.y_there
  LDA.w RichardShedPath+2, Y
  SEP #$20
  STA.w SprY, X : XBA : STA.w SprYH, X
  INC.b $0C
  LDA.b #$00
.y_set
  STA.w SprYSpeed, X

  LDA.b $0C : CMP.b #$02 : BNE .move
    INC.w SprMiscB, X
.move
  JSL Sprite_Move
  CLC
  RTS
}

; ---------------------------------------------------------
; Old Snitch prep. Vanilla first; then the quest-state outdoor changes.
; Also deduplicates OW $23 subtype-0 Richard Lady so RichardQuest_TickHomeLady
; and the ROM OW sprite spawner never keep two live Richard Ladies on screen.
RichardLady_Prep:
{
  JSL $05E675 ; SpritePrep_Snitch
  LDA.w SprSubtype, X : BNE .done
  LDA.b $1B : BNE .done
  LDA.b $8A : CMP.b #!RichardLadyMap : BNE .done
  LDA.l RichardQuestFlags : AND.b #!Richard_Delivered : BNE .despawn
  PHY
  STX.b $00
  LDY.b #$0F
.dedup_loop
  CPY.b $00 : BEQ .dedup_next
  LDA.w SprState, Y : BEQ .dedup_next
  LDA.w SprType, Y : CMP.b #$3D : BNE .dedup_next
  LDA.w SprSubtype, Y : BEQ .despawn_ply
.dedup_next
  DEY : BPL .dedup_loop
  PLY
  RTL
.despawn_ply
  PLY
.despawn
  STZ.w SprState, X ; lives indoors now, or already live in another slot
.done
  RTL
}

; Old Snitch main. Only subtype 0 on the quest map or in the shed changes.
RichardLady_Main:
{
  LDA.w SprSubtype, X : BNE .vanilla
  LDA.b $1B : BNE .indoors
  LDA.b $8A : CMP.b #!RichardLadyMap : BNE .vanilla
  LDA.w SprAction, X : CMP.b #!RichardRunAction : BCC .vanilla
  JMP RichardLady_Run
.indoors
  REP #$20
  LDA.b $A0 : CMP.w #!RichardShedRoom
  SEP #$20
  BNE .vanilla
  JMP RichardLady_Indoor
.vanilla
  JML $05E69A ; Sprite_3D_OldSnitch
}

; Snitch_Meander contact message site. In: A/Y = vanilla message $002F.
; Quest map: solicited talk instead, and always carry clear so the vanilla
; caller never reaches Snitch_SpawnGuard / INC SprAction.
RichardLady_Talk:
{
  PHA
  LDA.b $8A : CMP.b #!RichardLadyMap : BEQ .quest
    PLA
    JML $05E1F0 ; Sprite_ShowMessageOnContact (vanilla guard call path)
.quest
  PLA
  LDA.l RichardQuestFlags : AND.b #!Richard_Found : BNE .delivery
    LDY.b #!RichardMsg_Pacing>>8 : LDA.b #!RichardMsg_Pacing&$FF : JSL Sprite_ShowSolicitedMessageIfPlayerFacing : BCC .none
    LDA.l RichardQuestFlags : ORA.b #!Richard_Asked : STA.l RichardQuestFlags
    BRA .none
.delivery
  LDY.b #!RichardMsg_Delivery>>8 : LDA.b #!RichardMsg_Delivery&$FF : JSL Sprite_ShowSolicitedMessageIfPlayerFacing : BCC .none
  LDA.l RichardQuestFlags : ORA.b #!Richard_Delivered : STA.l RichardQuestFlags
  LDA.b #!RichardRunAction : STA.w SprAction, X
  STZ.w SprMiscB, X
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  LDA.b #$F0 : STA.w SprTimerA, X ; safety: arrive after 240 frames anyway
.none
  CLC
  RTL
}

; Run to the shed door, then go inside.
RichardLady_Run:
{
  PHB : PHK : PLB
  JSL SpriteDraw_RaceGameLady
  JSL Sprite_CheckActive : BCC .out
  LDA.b $1A : LSR #2 : AND.b #$01 : STA.w SprGfx, X
  LDA.w SprTimerA, X : BEQ .inside
  LDA.b #!RichardLadySpeed : JSR RichardQuest_RunPath : BCC .out
.inside
  STZ.w SprState, X
.out
  PLB
  RTL
}

; Indoors in the shed: face Link; reward once, then thanks.
RichardLady_Indoor:
{
  PHB : PHK : PLB
  JSL SpriteDraw_RaceGameLady
  JSL Sprite_CheckActive : BCC .out
  JSL Sprite_PlayerCantPassThrough
  JSL Sprite_DirectionToFacePlayer
  TYA : EOR.b #$03 : STA.w SprMiscE, X : STA.w SprMiscC, X
  LDA.b $1A : LSR #4 : AND.b #$01 : STA.w SprGfx, X

  LDA.w SprMiscD, X : BEQ .talk
    LDA.b $10 : CMP.b #$0E : BEQ .out
    STZ.w SprMiscD, X
    LDA.l RichardQuestFlags : AND.b #!Richard_Rewarded : BNE .out
    LDY.b #!RichardRewardItem
    STZ.w $02E9
    PHX
    JSL Link_ReceiveItem
    PLX
    LDA.l RichardQuestFlags : ORA.b #!Richard_Rewarded : STA.l RichardQuestFlags
    BRA .out
.talk
  LDA.l RichardQuestFlags : AND.b #!Richard_Rewarded : BNE .thanks
    LDY.b #!RichardMsg_Reward>>8 : LDA.b #!RichardMsg_Reward&$FF : JSL Sprite_ShowSolicitedMessageIfPlayerFacing : BCC .out
    LDA.b #$01 : STA.w SprMiscD, X
    BRA .out
.thanks
  LDY.b #!RichardMsg_Thanks>>8 : LDA.b #!RichardMsg_Thanks&$FF : JSL Sprite_ShowSolicitedMessageIfPlayerFacing
.out
  PLB
  RTL
}

; ---------------------------------------------------------
; Village dog hook (bank $31). Carry set = handled, skip the vanilla AI.
RichardDog_Main:
{
  LDA.w SprSubtype, X : BEQ .vanilla
  CMP.b #$01 : BEQ .home
  CMP.b #$02 : BEQ .field
.vanilla
  CLC
  RTL

.home
  LDA.l RichardQuestFlags : AND.b #!Richard_Delivered : BEQ .vanilla
  PHB : PHK : PLB
  LDA.b #!RichardDogSpeed : JSR RichardQuest_RunPath : BCC +
    STZ.w SprState, X
  +
  ; Walk frames: 2-3 face left, 5-6 face right (vanilla dog sheet).
  LDA.b #$05 : STA.b $0E
  LDA.w SprMiscC, X : CMP.b #$02 : BNE +
    LDA.b #$02 : STA.b $0E
  +
  LDA.b $1A : LSR #2 : AND.b #$01 : CLC : ADC.b $0E : STA.w SprFrame, X
  PLB
  SEC
  RTL

.field
  PHB : PHK : PLB
  JSR RichardQuest_IsNight : BCS .night
    STZ.w SprState, X ; night only: gone at daybreak
    BRA .handled
.night
  LDA.l RichardQuestFlags : AND.b #!Richard_Found : BNE .leaving
  ; |Link - dog| < 24 px on both axes
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $22 : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0018
  SEP #$20
  BCS .unhandled
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b $20 : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0018
  SEP #$20
  BCS .unhandled
    LDA.l RichardQuestFlags : ORA.b #!Richard_Found : STA.l RichardQuestFlags
    LDY.b #!RichardMsg_Found>>8 : LDA.b #!RichardMsg_Found&$FF : JSL Sprite_ShowMessageUnconditional
    LDA.b #$40 : STA.w SprTimerA, X
    LDA.b #$20 : STA.w SprXSpeed, X
    STZ.w SprYSpeed, X
    BRA .handled
.leaving
  ; Runs off home, then despawns (he reappears beside the lady).
  LDA.w SprTimerA, X : BNE +
    STZ.w SprState, X
    BRA .handled
  +
  LDA.b $1A : LSR #2 : AND.b #$01 : CLC : ADC.b #$05 : STA.w SprFrame, X
  JSL Sprite_Move
.handled
  PLB
  SEC
  RTL
.unhandled
  PLB
  CLC
  RTL
}

; Village dog draw: $0C = OAM property XOR for this dog (0 = vanilla).
; Richard's gray ramp is one aux sprite palette that lands in a different row
; outdoors (map $23/$2B, sprite palette set $01) than in room $106.
RichardDog_PaletteMask:
{
  STZ.b $0C
  LDA.w SprSubtype, X : BEQ +
    LDA.b #!RichardPaletteXor : STA.b $0C
    LDA.b $1B : BEQ +
      LDA.b #!RichardPaletteXorIn : STA.b $0C
  +
  RTL
}

; ---------------------------------------------------------
; Every frame (HUD_ClockDisplay, M/X 8-bit). Spawns quest actors.
RichardQuest_Tick:
{
  PHB : PHK : PLB
  PHX : PHY
  LDA.b $11 : BNE .done
  LDA.b $10 : CMP.b #$09 : BNE +
    JSR RichardQuest_TickField
    BRA .done
  +
  CMP.b #$07 : BNE .done
    JSR RichardQuest_TickShed
.done
  PLY : PLX
  PLB
  RTL
}

; Overworld: spawn the night field Richard near RichardFieldSpawn.
RichardQuest_TickField:
{
  JSR RichardQuest_TickHomeLady
  JSR RichardQuest_TickHomeDog
  LDA.l RichardQuestFlags : AND.b #(!Richard_Asked|!Richard_Found)
  CMP.b #!Richard_Asked : BNE .done
  LDA.b $8A : CMP.w RichardFieldSpawn : BNE .done
  JSR RichardQuest_IsNight : BCC .done
  ; Only near the spot: overworld sprites far off camera are culled, so a
  ; far spawn would die and respawn every frame.
  REP #$20
  LDA.b $22 : SEC : SBC.w RichardFieldSpawn+1 : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$00A0 : BCS .far
  LDA.b $20 : SEC : SBC.w RichardFieldSpawn+3 : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0080 : BCS .far
  SEP #$20
  LDA.b #$25 : STA.b $00
  LDA.b #$02 : STA.b $01 : STA.b $09
  JSR RichardQuest_FindSprite : BCS .done
  LDX.b #$00
  LDA.b #$25 : JSR RichardQuest_Spawn : BMI .done
  REP #$20
  LDA.w RichardFieldSpawn+1 : SEP #$20 : STA.w SprX, Y : XBA : STA.w SprXH, Y
  REP #$20
  LDA.w RichardFieldSpawn+3 : SEP #$20 : STA.w SprY, Y : XBA : STA.w SprYH, Y
.done
  RTS
.far
  SEP #$20
  RTS
}

; Quest map, Phase 2 (nighttime or GameState >= 3) omits $3D from the OW $23
; ROM sprite list. Spawn the pacing lady near her home tile (9,26) while
; GameState >= 2 and !Richard_Delivered is clear so Richard can always be
; delivered at night (right after finding him) and in GameState 3.
RichardQuest_TickHomeLady:
{
  LDA.b $8A : CMP.b #!RichardLadyMap : BNE .done
  LDA.l GameState : CMP.b #$02 : BCC .done
  LDA.l RichardQuestFlags : AND.b #!Richard_Delivered : BNE .done
  REP #$20
  LDA.b $22 : SEC : SBC.w #!RichardHomeLadyX : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$00A0 : BCS .far
  LDA.b $20 : SEC : SBC.w #!RichardHomeLadyY : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0080 : BCS .far
  SEP #$20
  LDA.b #$3D : STA.b $00
  STZ.b $01 : STZ.b $09
  JSR RichardQuest_FindSprite : BCS .done
  LDX.b #$00
  LDA.b #$3D : JSR RichardQuest_Spawn : BMI .done
  LDA.b #!RichardHomeLadyX&$FF : STA.w SprX, Y
  LDA.b #!RichardHomeLadyX>>8 : STA.w SprXH, Y
  LDA.b #!RichardHomeLadyY&$FF : STA.w SprY, Y
  LDA.b #!RichardHomeLadyY>>8 : STA.w SprYH, Y
  LDA.b #$08 : STA.w SprState, Y ; run RichardLady_Prep -> SpritePrep_Snitch next frame
.done
  RTS
.far
  SEP #$20
  RTS
}

; Quest map, Found and not Delivered: keep home Richard beside the lady.
; Spawned here (not in her prep) so the area sprite loader cannot overwrite
; the slot.
RichardQuest_TickHomeDog:
{
  LDA.b $8A : CMP.b #!RichardLadyMap : BNE .done
  LDA.l RichardQuestFlags : AND.b #(!Richard_Found|!Richard_Delivered)
  CMP.b #!Richard_Found : BNE .done
  LDA.b #$25 : STA.b $00
  LDA.b #$01 : STA.b $01 : STA.b $09
  JSR RichardQuest_FindSprite : BCS .done
  LDA.b #$3D : STA.b $00
  STZ.b $01
  JSR RichardQuest_FindSprite : BCC .done
  TYX ; X = lady slot (spawn parent)
  LDA.b #$25 : JSR RichardQuest_Spawn : BMI .done
  LDA.w SprX, X : CLC : ADC.b #$14 : STA.w SprX, Y
  LDA.w SprXH, X : ADC.b #$00 : STA.w SprXH, Y
  LDA.w SprY, X : STA.w SprY, Y
  LDA.w SprYH, X : STA.w SprYH, Y
.done
  RTS
}

; Underworld: after delivery, put the lady and Richard in the shed room.
RichardQuest_TickShed:
{
  REP #$20
  LDA.b $A0 : CMP.w #!RichardShedRoom
  SEP #$20
  BEQ +
  RTS
+
  LDA.l RichardQuestFlags : AND.b #!Richard_Delivered : BNE +
  RTS
+
  ; Room base: X hi = (room & $0F) * 2, Y hi = (room & $1F0) / 8.
  ; Y needs the 9th room bit: room $107 sits at Y hi $20, not $00.
  LDA.b $A0 : AND.b #$0F : ASL A : STA.b $0A
  REP #$20
  LDA.b $A0 : AND.w #$01F0 : LSR #3
  SEP #$20
  STA.b $0B
  LDX.b #$00

  LDA.b #$3D : STA.b $00
  STZ.b $01 : STZ.b $09
  JSR RichardQuest_FindSprite : BCS .dog
  LDA.b #$3D : JSR RichardQuest_Spawn : BMI .dog
  LDA.b #!RichardIndoorLadyX&$FF : STA.w SprX, Y
  LDA.b #!RichardIndoorLadyX>>8 : CLC : ADC.b $0A : STA.w SprXH, Y
  LDA.b #!RichardIndoorLadyY&$FF : STA.w SprY, Y
  LDA.b #!RichardIndoorLadyY>>8 : CLC : ADC.b $0B : STA.w SprYH, Y
  LDA.b #$01 : STA.w SprMiscC, Y : STA.w SprMiscE, Y
.dog
  LDA.b #$25 : STA.b $00
  LDA.b #$03 : STA.b $01 : STA.b $09
  JSR RichardQuest_FindSprite : BCS .done
  LDA.b #$25 : JSR RichardQuest_Spawn : BMI .done
  LDA.b #!RichardIndoorDogX&$FF : STA.w SprX, Y
  LDA.b #!RichardIndoorDogX>>8 : CLC : ADC.b $0A : STA.w SprXH, Y
  LDA.b #!RichardIndoorDogY&$FF : STA.w SprY, Y
  LDA.b #!RichardIndoorDogY>>8 : CLC : ADC.b $0B : STA.w SprYH, Y
.done
  RTS
}

; ---------------------------------------------------------
pushpc

; SpritePrep $3D bounce: JSL SpritePrep_Snitch : RTS (only $3D uses it).
org $06886E ; @hook module=Sprites name=RichardLadyPrep kind=jsl target=RichardLady_Prep expected_m=8 expected_x=8
  JSL RichardLady_Prep

; Sprite main $3D bounce: JSL Sprite_3D_OldSnitch : RTS (only $3D uses it).
org $06C053 ; @hook module=Sprites name=RichardLadyMain kind=jsl target=RichardLady_Main expected_m=8 expected_x=8
  JSL RichardLady_Main

; Snitch_Meander: LDA #$2F : LDY #$00 : JSL Sprite_ShowMessageOnContact.
org $05E776 ; @hook module=Sprites name=RichardLadyTalk kind=jsl target=RichardLady_Talk expected_m=8 expected_x=8
  JSL RichardLady_Talk

pullpc
