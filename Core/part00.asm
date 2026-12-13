; =========================================================
; Part00 polish (M1): house villager lines and the Part00 checkpoint
;
; Part00 = the opening from the fall into Kalyxo through the village and the
; hole (beats 2-6, Docs/Planning/story_canon_beat_sheet.md). Canon:
; Docs/Planning/Status/decisions.org, "Arrival lines A/B/C approved, with a
; repeat line for B", "Impa is the rescue voice on black", "Part00 checkpoint
; after the village hole". Line A lives in the arrival (opening.asm).
;
; Included from Oracle_main.asm when either flag is 1, or when
; !ENABLE_DREAM_WISDOM_SCENE or !ENABLE_DREAM_ROOM_SHEETS is 1: the
; room-sprites end-of-list hook ($09C2C3) is shared and first runs
; DreamWisdom_Stage (Sprites/NPCs/dream_wisdom.asm) and DreamRoom_Stage
; (Sprites/NPCs/dream_rooms.asm) at any GameState. Everything else here runs
; only while GameState ($7EF3C5) = 0, i.e. before Kydrog's ambush.
; State: Part00Flags ($7EF30F, Core/sram.asm).
;
; !ENABLE_PART00_ARRIVAL_LINES
;   1. A villager (sprite $07 subtype 2, Sprite_BeanVendor_Long dispatch) is
;      staged into room $104 (the house Link wakes in) with the room's
;      sprites, while GameState = 0 and Impa is not following. Art: the
;      ALTTP sweeping woman, two 16x16 parts (spriteset $4D slot 1
;      substitutes local sheet $4A only in room $104; OAM palette 3).
;   2. On the first wake (IntroState = 2) she says B ($202) once. After a
;      death respawn in the house she says B2 ($203) once. Talking to her
;      gives B on the first visit and B2 on any later visit.
;   3. Impa on the beach opens with $25 (line C) instead of the old $1C
;      ("Oh, [L]! What a surprise. It's me, Impa."), which contradicts C
;      ("You're awake. Good. I am Impa.").
;
; !ENABLE_PART00_CHECKPOINT
;   Vanilla GameOver_FadeAndRevive reloads the save from SRAM when
;   GameState = 0 (.no_progress, $09F5EB). In Oracle that is the new-file save,
;   so every Part00 death replayed the experiment scene and the arrival.
;   With the flag, a Part00 death (after the wake-up) continues without the
;   reload and without saving (as vanilla never saves at GameState 0):
;   - after Link went down the village hole (room $FE entered through
;     entrance $80): entrance $80, the hole landing in room $FE;
;   - before that: spawn point 0 (the house, room $104); Impa stops
;     following and waits on the beach again, and the villager says B2.
; =========================================================

!Part00_HouseRoom          = $0104
!Part00_RouteRoomA         = $FE      ; hole landing, then the stairs up
!Part00_RouteRoomB         = $FD      ; second route room, exit to the forest
!Part00_CheckpointEntrance = $80      ; Wayward Village hole -> room $FE (7552,8056)

!HouseVillager_Sprite  = $07          ; Sprite_BeanVendor (bean vendor / village elder)
!HouseVillager_Subtype = $02
!HouseVillager_X       = $09A8        ; world px: room $104, left of the stove
!HouseVillager_Y       = $217C
!HouseVillager_Msg_B   = $0202
!HouseVillager_Msg_B2  = $0203

Part00_ShowMessage   = $05E219        ; Sprite_ShowMessageUnconditional (A = lo, Y = hi)

pushpc

; ---------------------------------------------------------
; Underworld_LoadSprites: end-of-list test (CMP #$FF : BEQ .done)
; A = first byte of the next record, M = 8, X = 8, DB = $09.
org $09C2C3 ; @hook module=Dungeons name=Part00_RoomSprites kind=jsl target=Part00_RoomSprites expected_m=8 expected_x=8
  JSL Part00_RoomSprites
assert pc() == $09C2C7

; GameOver_FadeAndRevive .use_this_spawn: LDA.l $7EF3C5 (then BEQ .no_progress)
org $09F5D4 ; @hook module=Dungeons name=Part00_ReviveGate kind=jsl target=Part00_ReviveGate expected_m=8
  JSL Part00_ReviveGate
assert pc() == $09F5D8

; Initial load and transition reload, slot 1 cache assignment. M=8; preserve
; X/Y widths and registers. Keep the shared spriteset table unchanged.
org $00E1CF ; @hook module=Sprites name=HouseVillager_InitialSheet kind=jsl target=HouseVillager_LoadSheet expected_m=8
  JSL HouseVillager_LoadSheet
assert pc() == $00E1D3
org $00D739 ; @hook module=Sprites name=HouseVillager_TransitionSheet kind=jsl target=HouseVillager_LoadSheet expected_m=8
  JSL HouseVillager_LoadSheet
assert pc() == $00D73D

; Zelda_ApproachHero (Impa on the beach): LDA #$1C : LDY #$00 : JSL Sprite_ShowMessageUnconditional
org $05ED02 ; @hook module=Sprites name=Part00_ImpaGreeting kind=jsl target=Part00_ImpaGreeting expected_m=8 expected_x=8
  JSL Part00_ImpaGreeting
  NOP #4
assert pc() == $05ED0A

org $3AB800
; Bank $3A: free run $3A8AFD-$3ABDFF (mask routines end $3A8AFC, intro Stalfos
; patrol at $3ABE00). This block: $3AB800-$3ABBFF.

; ---------------------------------------------------------
; Room sprite loader, end of the room's list: runs once per room load.
Part00_RoomSprites:
{
  CMP.b #$FF : BEQ .end_of_list
  RTL                                     ; next record, $09C2C7

  .end_of_list
  if !DISABLE_SPRITES == 0
    ; Link_WarpToRoom hid Link for the fade-out; the dream room shows him.
    ; The Wisdom and Power scenes below hide him again.
    JSL DreamReturn_IsDreaming : BCC +
      STZ.b $4B
    +
  endif
  if !DISABLE_SPRITES == 0
    JSL DreamFX_RoomLoaded                ; colour math back after the white
  endif
  if !DISABLE_SPRITES == 0
    JSL BossFx_RoomLoaded                 ; a fight left by death/continue: HDMA ch6 + mosaic off
  endif
  if !DISABLE_SPRITES == 0
    JSL DreamWisdom_Stage                 ; Wisdom dream; any GameState
  endif
  if !DISABLE_SPRITES == 0
    JSL DreamRoom_Stage                   ; Power/Courage BG sheets
  endif
  if !ENABLE_D8_FARORE_GRAPHICS == 1 && !DISABLE_SPRITES == 0
    JSL D8Farore_Stage                    ; before Part00's story-state gate
  endif
  if !DISABLE_SPRITES == 0
    JSL D3Prison_BladeStage               ; D3 prison; any GameState
    JSL D3Prison_ThiefStage               ; neighboring-cell hint actor
  endif
  LDA.l GameState : BNE .done             ; Part00 only
    JSR Part00_CheckpointTrigger
    JSR HouseVillager_Stage
  .done
  PLA : PLA : PLA                         ; drop the JSL return
  JML $09C2D4                             ; Underworld_LoadSprites .done: RTS
}

; Room $FE or $FD loaded after entering through the village hole ($80):
; the route checkpoint is reached. The cave door $1C also leads into room
; $FE, but only into its closed south-west pocket, so it does not count.
Part00_CheckpointTrigger:
{
  LDA.l IntroState : CMP.b #$02 : BCC .no ; awake (not the arrival)
  LDA.w $048F : BNE .no                   ; room being loaded (high byte)
  LDA.w $048E : CMP.b #!Part00_RouteRoomA : BEQ .route
                CMP.b #!Part00_RouteRoomB : BNE .no
  .route
  LDA.w $010E : CMP.b #!Part00_CheckpointEntrance : BNE .no
    LDA.l Part00Flags : ORA.b #!Part00_Checkpoint : STA.l Part00Flags
  .no
  RTS
}

; Replaces LDA.l $7EF3C5 at .use_this_spawn ($09F5D4). The caller follows with
; BEQ .no_progress (reload the save). Returns Z clear to skip that reload.
; M = 8. $010A was already incremented by the caller ($09F5A2).
Part00_ReviveGate:
{
  LDA.l GameState : BNE .vanilla          ; not Part00: vanilla (Z clear)
  LDA.l IntroState : CMP.b #$02 : BCC .reload ; before the wake-up: vanilla reload

  LDA.l Part00Flags : AND.b #!Part00_Checkpoint : BEQ .house
    ; Village-hole landing: continue at entrance $80 (room $FE).
    LDA.b #!Part00_CheckpointEntrance : STA.w $010E
    STZ.w $010F
    LDA.b #$01 : STA.w $010A : STA.b $1B
    STZ.w $04AA : STZ.w $04AB             ; entrance $010E, not the spawn point
    BRA .continue

  .house
    ; Before the hole: spawn point 0, the house (room $104).
    ; If Link died BEFORE talking to Impa, keep her on Loom Beach and let
    ; the villager say B2 ("The beach, remember. She's waiting.").
    ; Once Link talks to Impa ($7EF3CC == #$01 / !Part00_ImpaJoined), dying
    ; before the hole keeps Impa with Link (FollowerId = #$01).
    LDA.b #$00 : STA.l SpawnPoint
    LDA.l FollowerId : CMP.b #$01 : BEQ .keep_impa
    LDA.l Part00Flags : AND.b #!Part00_ImpaJoined : BEQ .no_impa
      LDA.b #$01 : STA.l FollowerId
    .keep_impa
    .no_impa
    LDA.l Part00Flags : ORA.b #!Part00_DeathPending : STA.l Part00Flags

  .continue
  LDA.b #$02 : STA.b $B0                  ; "Continue": GameState 0 never saves
  LDA.b #$01                              ; Z clear: no save reload
  RTL

  .reload
  LDA.b #$00                              ; Z set: vanilla .no_progress
  .vanilla
  RTL
}

; Stage the villager in room $104 after the room's own sprites.
; X/Y free (the loader returns right after), M = 8, X = 8.
HouseVillager_Stage:
{
  LDA.w $048F : CMP.b #!Part00_HouseRoom>>8 : BNE .no
  LDA.w $048E : CMP.b #!Part00_HouseRoom&$FF : BNE .no
  LDA.l FollowerId : CMP.b #$01 : BEQ .no ; Impa follows: the villager is out
  LDX.b $02 : CPX.b #$10 : BCS .no        ; next free slot of this load

  LDA.b #$08 : STA.w SprState, X          ; init: prep runs next frame
  LDA.b #!HouseVillager_Sprite : STA.w SprType, X
  LDA.b #!HouseVillager_Subtype : STA.w SprSubtype, X
  STZ.w SprFloor, X
  LDA.b #!HouseVillager_X&$FF : STA.w SprX, X
  LDA.b #!HouseVillager_X>>8 : STA.w SprXH, X
  LDA.b #!HouseVillager_Y&$FF : STA.w SprY, X
  LDA.b #!HouseVillager_Y>>8 : STA.w SprYH, X
  LDA.b #$FF : STA.w $0BC0, X             ; no room death bit
  STZ.w $0CBA, X                          ; no key drop

  ; B was already said on an earlier visit: talking now gives B2.
  LDA.l Part00Flags : AND.b #!Part00_VillagerB : BEQ .no
    LDA.l Part00Flags : ORA.b #!Part00_Revisit : STA.l Part00Flags
  .no
  RTS
}

; Sprite_BeanVendor_Long, subtype 2. X = slot. Must RTL.
HouseVillager_Main:
{
  PHB : PHK : PLB
  JSR HouseVillager_Draw
  JSL Sprite_CheckActive : BCC .inactive
    JSL Sprite_PlayerCantPassThrough
    JSR HouseVillager_Talk
  .inactive
  PLB
  RTL
}

; Slot-3 extension for D3Prison_BladeSheet (.native path):
; D6 Goron Mines $00A8 ($0AA3 == #$4A): Slot 3 ($52 -> $C5) is unused; load
; $3F ($B2) for AntiKirby while keeping Slot 0 ($A2) intact for Debirando
; ($63/$64) and Leever ($71), and Slot 1 ($82) for Minecart/PolsVoice.
; In: M=8, X/Y=16, DB=$00, A=requested slot3 sheet, P_in on stack.
D6AntiKirby_Slot3:
{
  CMP.b #$52 : BNE D6AntiKirby_Slot3_Store
  PHA
  LDA.b $1B : CMP.b #$01 : BNE .restore
  LDA.b $A1 : BNE .restore
  LDA.b $A0 : CMP.b #$A8 : BNE .restore
  LDA.w $0AA3 : CMP.b #$4A : BNE .restore
  PLA
  LDA.b #$3F
  BRA D6AntiKirby_Slot3_Store
.restore
  PLA
}
D6AntiKirby_Slot3_Store:
  STA.l $7EC2FF
  PLP
  RTL

; Override only the house slot (and D6 $00A9 unused Slot 1 for AntiKirby $B2),
; preserving the shared spriteset table.
HouseVillager_LoadSheet:
{
  ; Dream 3 (room $31): Kydrog's sheet $42 stays in slot 1 (dream_power.asm).
  JSL DreamCourage_Slot1Sheet
  CMP.b #$4D : BEQ .check_house
  ; D6 Goron Mines $00A9 ($0AA3 == #$4A): Slot 1 ($0F -> $82) is unused; load $3F ($B2) for AntiKirby
  ; while keeping Slot 0 ($A2) intact for Debirando ($63/$64) and Leever ($71).
  CMP.b #$0F : BNE .store
  PHA
  LDA.w $0AA3 : CMP.b #$4A : BNE .unchanged
  LDA.b $1B : BEQ .unchanged
  LDA.b $A1 : BNE .unchanged
  LDA.b $A0 : CMP.b #$A9 : BNE .unchanged
  PLA
  LDA.b #$3F
  BRA .store
.check_house
  PHA
  LDA.w $0AA3 : CMP.b #$4D : BNE .unchanged
  LDA.b $1B : BEQ .unchanged
  LDA.b $A0 : CMP.b #$04 : BNE .unchanged
  LDA.b $A1 : CMP.b #$01 : BNE .unchanged
  PLA
  LDA.b #$4A
  .store
    ; Both InitializeTilesets ($00E1CF) and LoadNewSpriteGFXSet ($00D739)
    ; reload VRAM $5000 over Korok sheets; clear $0AA5 so Koroks re-DMA
    ; when returning from Garrison ($25) to Korok Cove ($0E).
    ; CRITICAL (65816): $00E1CF enters with X=16 and Y = $0AA3*4 ($0100+ for
    ; all UW spritesets >= $40). Save X/Y BEFORE SEP #$30 (which zeroes X/Y
    ; high bytes on silicon) and restore AFTER PLP so Slots 2-3 never wrap!
    PHX : PHY : PHP : SEP #$30 : PHA
    LDA.b #$00 : STA.l $7E0AA5
    if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
      STA.l Korok_VramState
    endif
    if defined("DYNAMIC_VRAM_WRAM_DEFINED")
      STA.l NightPoe_VramState
      STA.l LyraSea_VramState
      STA.l DekuBaba_VramState
      STA.l DekuLeaf_VramState
      STA.l PigMoblin_VramState
    endif
    if defined("MIDFRAME_NMI_WRAM_DEFINED")
      STA.l Wolfos_VramState
    endif
    if defined("GLACIA_WITCHES_WRAM_DEFINED")
      STA.l GlaciaWitches_VramState
    endif
    if defined("GARO_VRAM_WRAM_DEFINED")
      STA.l Garo_VramState
    endif
    if defined("ABYSS_GBC_ENEMIES_WRAM_DEFINED")
      STA.l AbyssGbcEnm_VariantsVramState
      STA.l AbyssGbcEnm_PoesStage
    endif
    if defined("SEA_URCHIN_D4_WRAM_DEFINED")
      STA.l SeaUrchin_VramState
    endif
    if defined("NMI_ARBITER_DEFINED")
      JSL Slot1_InvalidateAll|$800000
    endif
    if defined("MAGIC_BEAN_OAM_HOOKS")
      if !DISABLE_SPRITES == 0
        JSL MagicBean_OnSheetReload_Long
      endif
    endif
    PLA : PLP : PLY : PLX
  STA.l $7EC2FD
  RTL
  .unchanged
  PLA
  BRA .store
}

HouseVillager_Draw:
{
  ; Reuse the vanilla sweeping woman's two poses, remapped from slot 2
  ; to slot 1. The original art has no side-facing pose.
  LDA.b #$07 : STA.w $0F50, X ; N=1, sprite palette 3, no flip
  LDA.b #$02 : STA.b $06
  STZ.b $07
  LDA.b $1A : LSR #4 : AND.b #$01
  ASL #4
  CLC : ADC.b #.oam_groups : STA.b $08
  LDA.b #.oam_groups>>8 : ADC.b #$00 : STA.b $09
  JSL $05DF75 ; SpriteDraw_Tabulated_player_deferred (table in caller DB)
  JSL Sprite_DrawShadow
  RTS

  .oam_groups
  dw 0, -7 : db $4E, $00, $00, $02
  dw 0,  5 : db $4A, $00, $00, $02
  dw 0, -8 : db $4E, $00, $00, $02
  dw 0,  4 : db $4C, $00, $00, $02
}

HouseVillager_Talk:
{
  LDA.l IntroState : CMP.b #$02 : BCC .done ; Link still asleep

  LDA.l Part00Flags : AND.b #!Part00_VillagerB : BNE .said_b
    LDA.b #!HouseVillager_Msg_B&$FF : LDY.b #!HouseVillager_Msg_B>>8
    JSR HouseVillager_Say
    LDA.l Part00Flags : ORA.b #!Part00_VillagerB : STA.l Part00Flags
    RTS

  .said_b
  LDA.l Part00Flags : AND.b #!Part00_DeathPending : BEQ .talk
    LDA.b #!HouseVillager_Msg_B2&$FF : LDY.b #!HouseVillager_Msg_B2>>8
    JSR HouseVillager_Say
    LDA.l Part00Flags : AND.b #$FF^!Part00_DeathPending
    ORA.b #!Part00_Revisit : STA.l Part00Flags
    RTS

  .talk
  LDA.l Part00Flags : AND.b #!Part00_Revisit : BNE .b2
    %ShowSolicitedMessage(!HouseVillager_Msg_B)
    RTS
  .b2
    %ShowSolicitedMessage(!HouseVillager_Msg_B2)
  .done
  RTS
}

; Sprite_ShowMessageUnconditional calls Sprite_CancelHookshot, which puts
; Link back at $0FC2/$0FC4. Link_Main refreshes those every frame, but on
; the first frame after a death respawn they still hold the spot where Link
; died, so B2 moved him there (Mesen2 write trace on $22, 2026-09-27).
; HouseTag_TelepathicPlea sets $0FC2-$0FC5 before its message for the same
; reason. A = message low, Y = high.
HouseVillager_Say:
{
  PHA
  REP #$20
  LDA.b $22 : STA.w $0FC2
  LDA.b $20 : STA.w $0FC4
  SEP #$20
  PLA
  JSL Part00_ShowMessage
  RTS
}

; Replaces the $1C greeting in Zelda_ApproachHero. M = 8, X = 8, X = slot.
; Part00 (Impa on the beach): no greeting; next frame Zelda_DebaseAgahnim
; shows $25, whose first box is line C.
Part00_ImpaGreeting:
{
  LDA.l GameState : CMP.b #$02 : BCC .skip
    LDA.b #$1C : LDY.b #$00
    JSL Part00_ShowMessage
  .skip
  RTL
}

; Stage Impa ($76) on Loom Beach sand south of Link's house stairs (tx=27, ty=42 -> $09AB; scawful 2026-11-30 spot A, mid-beach)
; during GameState < 2, and skip her legacy unreachable NW ledge entry ($0A, $0C, $76).
; In: A = byte 0 of [Y, X, ID] record, M = 8, X = 16, DB = $09.
!Part00_BeachImpaCell = (((42&$30)<<6)|((27&$30)<<4)|((42&$0F)<<4)|(27&$0F))

assert read2($09C510) == $00B1, "Overworld_LoadSprites loop head moved"
Part00_FilterOverworldSpriteRecord:
{
  PHY
  LDA.l GameState : CMP.b #$02 : BCS .pass
  LDA.w $040A
  CMP.b #$33 : BEQ .check_beach
  CMP.b #$23 : BEQ .check_village
  BRA .pass

  .check_beach
    LDA ($00), Y : CMP.b #$0A : BNE .pass
    INY : LDA ($00), Y : CMP.b #$0C : BNE .pass
    INY : LDA ($00), Y : CMP.b #$76 : BNE .pass
    BRA .skip

  .check_village
    ; Suppress daytime living actors (Cucco $0B, BottleVendor $75) during Part 0,
    ; preserving the $3F entrance/cliff blockers and $42 IntroPatrol guards.
    INY : INY : LDA ($00), Y
    CMP.b #$0B : BEQ .skip
    CMP.b #$75 : BNE .pass

  .skip
    PLY
    PLA : PLA : PLA
    INY : INY : INY
    JML $09C510

  .pass
  PLY
  RTL
}

Part00_StageBeachImpa:
{
  LDA.l GameState : CMP.b #$02 : BCS .done
  LDA.w $040A : CMP.b #$33 : BNE .done
  LDA.l FollowerId : CMP.b #$01 : BEQ .done
  LDA.l StoryProgress2 : AND.b #!Story2_KydrogEncounter : BNE .done
    LDA.b #$77
    STA.l $7FDF80+!Part00_BeachImpaCell
  .done
  RTL
}

; Gate non-story Wayward Village doors and the $23 cave door ($1C) closed while
; GameState < 2, preserving Link's house ($01 -> $104) and village hole ($80).
; In: A = entrance ID, M = 8, X = 16. Out: C set to forbid, C clear to allow.
; Preserves A and X.
Part00_CheckIntroLockedEntrance:
{
  PHA
  LDA.l GameState : CMP.b #$02 : BCS .allow
  LDA.b $01, S
  CMP.b #$1C : BEQ .forbid        ; $23 cave door -> $00FE SW pocket
  CMP.b #$40 : BEQ .forbid        ; Sick Boy house ($0102)
  CMP.b #$42 : BEQ .forbid        ; Tavern Front ($0103)
  CMP.b #$43 : BEQ .forbid        ; Tavern Back ($0103)
  CMP.b #$44 : BEQ .forbid        ; Cottage ($0103)
  CMP.b #$46 : BEQ .forbid        ; Shop ($011F)
  CMP.b #$48 : BEQ .forbid        ; Chest Game ($0106)
  CMP.b #$49 : BEQ .forbid        ; Library ($0107)
  CMP.b #$61 : BEQ .forbid        ; Elder/Blind Hut ($0119)
  .allow
  PLA
  CLC
  RTL
  .forbid
  PLA
  SEC
  RTL
}

; Gate closed OverworldDoorStyles doors on Wayward Village ($23) from visually
; swinging open while GameState < 2 (matching Part00_CheckIntroLockedEntrance).
; Plays debounced SFX2.$3C ($012E, gated by $04B8) when forbidden.
; In: M = 16, X = 16.
; Out: C clear -> allow (A, X, Y, M = 16, X = 16 preserved);
;      C set   -> forbid (M = 8, X = 8, debounced SFX2.$3C played; caller RTLs).
Part00_CheckIntroClosedDoor:
{
  PHA
  LDA.l $7E040A : CMP.w #$0023 : BNE .allow
  LDA.l GameState : AND.w #$00FF : CMP.w #$0002 : BCS .allow
  PLA
  SEP #$30
  LDA.l $7E04B8 : BNE .forbid_done
    LDA.b #$01 : STA.l $7E04B8
    LDA.b #$3C : STA.l $7E012E ; SFX2.$3C locked/error buzz (no follower message)
  .forbid_done
  SEC
  RTL
  .allow
  PLA
  CLC
  RTL
}

; Gate the $00FD -> $00ED north spiral staircase closed during Part 0 (GameState < 2)
; so Link cannot reach Mt. Crenel ($36) via $00ED before finishing the intro hole route.
; In: M = 8, X = 8, Y = $30..$33 stair attribute, DB = $01.
; Out: C set to cancel stair transition; C clear with M = 16, X = 8 on normal path.
Part00_GateNorthCaveStair:
{
  LDA.l GameState : CMP.b #$02 : BCS .allow
  LDA.b $A1 : BNE .allow
  LDA.b $A0 : CMP.b #$FD : BNE .allow
    TYA : AND.b #$03 : TAX
    LDA.l $7EC001, X : CMP.b #$ED : BNE .allow
      SEC
      RTL
  .allow
  REP #$20
  STY.w $0462
  LDA.b $A0
  STA.b $A2
  CLC
  RTL
}

pushpc
org $01C392
Underworld_CancelStairTransition:
assert read4($01C39C) == $628C20C2 && read4($01C3A0) == $85A0A504 && read1($01C3A4) == $A2, "Underworld spiral stair site moved"
org $01C39C ; @hook module=Dungeons name=Part00_GateNorthCaveStair kind=jsl target=Part00_GateNorthCaveStair expected_m=8 expected_x=8 protected_size=9
  JSL Part00_GateNorthCaveStair
  BCS Underworld_CancelStairTransition
  NOP #3
assert pc() == $01C3A5
pullpc

print "End of Part00 polish              ", pc
assert pc() <= $3ABC00, "Part00 polish crossed $3ABC00 (patrol pirate draw)"
pullpc
