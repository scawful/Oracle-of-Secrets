; =========================================================
; Followers

; 20 steps of animation and movement caching for followers
FollowerYL      = $7E1A00
FollowerYH      = $7E1A14

FollowerXL      = $7E1A28
FollowerXH      = $7E1A3C

FollowerZ       = $7E1A50
FollowerLayer   = $7E1A64

; Follower head/body gfx offsets
; Down:0x00 LR:0x80 Up:0x20
FollowerHeadOffset    = $7E0AE8
FollowerHeadOffsetH   = $7E0AE9

; Walk LR:0x60,0x80 0xA0:Down 0xC0:Up
FollowerBodyOffset    = $7E0AEA
FollowerBodyOffsetH   = $7E0AEB

Follower_WatchLink:
{
  JSL Sprite_IsToRightOfPlayer : TYA : BEQ .right
    LDA.b #$40 : STA.w FollowerHeadOffset
    LDA.b #$60 : STA.w FollowerBodyOffset
    RTS
  .right
  LDA.b #$00 : STA.w FollowerHeadOffset
  LDA.b #$A0 : STA.w FollowerBodyOffset
  RTS
}

; Follower head
Flwhgfxt        = $7E0AEC
Flwhgfxth       = $7E0AED
Flwhgfxb        = $7E0AEE
Flwhgfxbh       = $7E0AEF

; Follower body
Flwbgfxt        = $7E0AF0
Flwbgfxth       = $7E0AF1
Flwbgfxb        = $7E0AF2
Flwbgfxbh       = $7E0AF3

; Index from 0x00 to 0x13 for follower animation step index. Used for reading data.
Flwanimir       = $7E02CF

; Flag set when using hookshot with a follower. Forces game mode check.
FollowerHook    = $7E02D0

; Caches FLWANIMIW when hookshotting is finished.
FollowerHookI   = $7E02D1

; Countdown timer preventing followers from being regrabbed after dropping for a brief period.
FLWGRABTIME     = $7E02D2

; Index from 0x00 to 0x13 for follower animation step index. Used for writing data.
FLWANIMIW       = $7E02D3

; Cache of follower properties
FollowCacheYL   = $7EF3CD
FollowCacheYH   = $7EF3CE
FollowCacheXL   = $7EF3CF
FollowCacheXH   = $7EF3D0

LoadFollowerGraphics = $00D423

; org $099F99
; #Follower_AIVectors:
; Follower_BasicMover   ; 0x01 - Zelda (Impa)
; Follower_OldMan       ; 0x02 - Old man that stops following you
; Follower_OldManUnused ; 0x03 - Unused old man
; Follower_OldMan       ; 0x04 - Normal old man
; Follower_Telepathy    ; 0x05 - Zelda rescue telepathy
; Follower_BasicMover   ; 0x06 - Blind maiden
; Follower_BasicMover   ; 0x07 - Frogsmith
; Follower_BasicMover   ; 0x08 - Smithy
; Follower_BasicMover   ; 0x09 - Locksmith (Zora Baby)
; Follower_BasicMover   ; 0x0A - Kiki
; Follower_OldManUnused ; 0x0B - Minecart Follower
; Follower_BasicMover   ; 0x0C - Purple chest
; Follower_BasicMover   ; 0x0D - Super bomb
; Follower_Telepathy    ; 0x0E - Master Sword telepathy

; =========================================================
; Zora Baby Follower Sprite
; Uses Sprite 0x39 Locksmith in Bank06

ZoraBaby_RevertToSprite:
{
  PHA

  LDA.b #$39 : JSL Sprite_SpawnDynamically
  BPL .spawned
    PLA
    SEC
    RTS

  .spawned
  PLA

  PHX
  TAX
  LDA.w $1A64, X : AND.b #$03 : STA.w SprMiscE, Y : STA.w SprMiscC, Y
  LDA.w $1A00, X : CLC : ADC.b #$02 : STA.w SprY, Y
  LDA.w $1A14, X       : ADC.b #$00 : STA.w SprYH, Y
  LDA.w $1A28, X : CLC : ADC.b #$10 : STA.w SprX, Y
  LDA.w $1A3C, X       : ADC.b #$00 : STA.w SprXH, Y
  LDA.b $EE : STA.w $0F20, Y
  LDA.b #$01 : STA.w SprBulletproof, Y : STA.w $0E80, Y
  LDA.b #$04 : STA.w SprAction, Y
  LDA.b #$FF : STA.w SprTimerB, Y
  PLX
  JSL ZoraBaby_Room25Stage ; Y=new NPC, mark actual follower custody only

  LDA.b #$00 : STA.l $7EF3CC

  STZ.b $5E

  CLC
  RTS
}

CheckForZoraBabyTransitionToSprite:
{
  ; Hooked at $09A19C (overwriting `LDX $10 : LDY $11`) and returns to vanilla at
  ; $09A1A0 where the code immediately executes 8-bit `CPY.b`/`CPX.b` tests.
  ; Be width-safe and ensure we exit with M/X=8 so the vanilla immediates can't
  ; desync if some upstream routine leaked 16-bit index width.
  PHP
  SEP #$30

  LDA.l $7EF3CC : CMP.b #$09 : BNE .not_zora
    ; If we are standing on a star tile
    LDA.w $0114 : CMP.b #$3B : BNE +
      LDA.b #$00
      JSR ZoraBaby_RevertToSprite
      BCS .not_zora
      ; Room25 star stages Baby only; the selected valve episode owns unlock08.
    +

    ; If we are outdoors, clear the follower (Bank $6F guards active OW + plays audio cue)
    LDA.b $1B : BNE +
      if defined("D4_LIVING_WATER_DEFINED")
        JSL D4LivingWater_BabyOutdoorExit
      else
        LDA.b #$00 : STA.l $7EF3CC
      endif
    +
  .not_zora
  LDX.b $10
  LDY.b $11

  ; Restore flags from entry, but keep M/X=8 per vanilla contract at $09A1A0.
  PLP
  SEP #$30
  RTL
}

CheckForZoraBabyFollower:
{
  LDA.b $05
  AND.b #$20
  RTL
}

; FollowerDraw_GateCheck/WaterPriority/SkipSwimBody live in
; Sprites/NPCs/follower_swim_draw.asm (bank $32, moved 2026-11-18 for bank $2C room).

UploadZoraBabyGraphicsPrep:
{
  PHX
  LDA.b #$09 : STA.l $7EF3CC
  LDA.b #$A0 : STA.w $0AEA
  JSL $00D423
  LDA.b #$00 : STA.l $7EF3CC
  PLX
  LDA.l $7EF302 : AND.b #$01 : BEQ .unrescued
    STZ.w SprState, X
    LDA.b #$00
    RTL
  .unrescued
  LDA.b #$02 : STA.w SprAction, X
  LDA.b #$00
  RTL
}

; =========================================================
; Check if the Zora baby is on top of the water gate switch
; Returns carry set if the Zora baby is on top of the switch

; ---------------------------------------------------------
; Helpers (shared by both switch types)
;
; NOTE: We keep these helpers small and side-effect free because
; they run every frame while the Zora Baby is active.

; Find the first sprite slot matching type A.
; Inputs:
; - A (8-bit): desired sprite type (SprType)
; Outputs:
; - C set if found
; - Y = slot index (0..$10) when found
; Clobbers: A, X, $00
ZoraBaby_FindSpriteOfType:
{
  PHX
  STA.b $00
  LDX.b #$10
  .loop
    LDA.w SprType, X : CMP.b $00 : BEQ .found
  DEX : BPL .loop
  PLX
  CLC
  RTS
  .found
  TXY
  PLX
  SEC
  RTS
}

; Check if the Zora Baby (slot X) is on top of another sprite (slot Y).
; Outputs:
; - C set if overlapping
; Clobbers: A
ZoraBaby_IsOnTopOfSprite:
{
  ; Floor parity guard: switches on a different layer never trigger falsely.
  LDA.w SprFloor, X : CMP.w SprFloor, Y : BNE .not_on_switch
  ; Check if the Zora baby is on top of the switch.
  ; (Uses the historic thresholds that were tuned for these sprites.)
  LDA.w SprX, X : CLC : ADC #$09 : CMP.w SprX, Y : BCC .not_on_switch
  LDA.w SprX, X : SEC : SBC #$09 : CMP.w SprX, Y : BCS .not_on_switch
  LDA.w SprY, X : CLC : ADC #$12 : CMP.w SprY, Y : BCC .not_on_switch
  LDA.w SprY, X : SEC : SBC #$12 : CMP.w SprY, Y : BCS .not_on_switch
    SEC
    RTS
  .not_on_switch
  CLC
  RTS
}

; ---------------------------------------------------------
; Switch detectors
;
; Returns carry set if the Zora baby is on top of the switch.

ZoraBaby_CheckForWaterSwitchSprite:
{
  ; Sprite type $21: native WaterSwitch release animation.
  LDA.b #$21
  JSR ZoraBaby_FindSpriteOfType : BCC .not_on_switch
  JSR ZoraBaby_IsOnTopOfSprite
  RTS
  .not_on_switch
  CLC
  RTS
}

ZoraBaby_CheckForWaterGateSwitch:
{
  ; Sprite type $04: correct pull-switch family (Room27 path retained).
  LDA.b #$04
  JSR ZoraBaby_FindSpriteOfType : BCC .not_on_switch
  JSR ZoraBaby_IsOnTopOfSprite
  RTS
  .not_on_switch
  CLC
  RTS
}

ZoraBaby_GlobalBehavior:
{
  JSL Sprite_BehaveAsBarrier
  JSR Follower_WatchLink
  JSL ZoraBaby_Room25Global : BCC .ordinary_room
  RTL
  .ordinary_room
  LDA.w SprAction, X : CMP.b #$02 : BEQ .done

  ; Keep normal lift/throw movement active for all live states except action 2.
  JSL Sprite_CheckIfLifted
  JSL ThrownSprite_TileAndSpriteInteraction_long
  JSL Sprite_Move

  ; Only allow switch triggers when the baby is in roam/wait states.
  ; Prevents re-trigger loops while transitioning back to follower state.
  LDA.w SprAction, X : CMP.b #$00 : BEQ .can_trigger
                     CMP.b #$04 : BNE .done
  .can_trigger
  JSR ZoraBaby_CheckForWaterGateSwitch : BCC .no_water_gate_switch
    ; Face head up towards switch
    LDA.b #$20 : STA.w FollowerHeadOffset
    ; Set end of switch graphics
    LDA.b #$0D : STA.w SprGfx, Y
    ; Set the water gate tag
    LDA.b #$01 : STA.w $0642
    ; Goto ZoraBaby_PullSwitch
    LDA.b #$05 : STA.w SprAction, X
    BRA .done
  .no_water_gate_switch

  JSR ZoraBaby_CheckForWaterSwitchSprite : BCC .done
    ; Set end of switch graphics
    LDA.b #$01 : STA.w SprAction, Y
    ; Goto ZoraBaby_PullSwitch
    LDA.b #$05 : STA.w SprAction, X
    LDA.w SprX, X : CLC : ADC #$10 : STA.w SprX, X
  .done
  RTL
}

; Lookup post-switch cutscene target for current room.
; Table is generated from room objects/sprites (Yaze-authored data).
; Returns C set and $00/$01 = target X/Y in pixel space.
ZoraBaby_FindSwitchSequenceTarget:
{
  ; Runtime selection: choose nearest authored marker for current room.
  ; This supports multiple per-room candidates (e.g. two wall holes in room $27).
  STX.b $07
  PHX
  PHY

  LDA.b #$FF : STA.b $02
  STZ.b $03
  LDX.b #$00

  .loop
    LDA.l ZoraBabySwitchTargetTable, X
    CMP.b #$FF : BEQ .done
    CMP.b $A0  : BNE .next_entry

    LDA.l ZoraBabySwitchTargetTable+1, X : STA.b $04
    LDA.l ZoraBabySwitchTargetTable+2, X : STA.b $05

    LDY.b $07
    LDA.w SprX, Y : SEC : SBC.b $04 : BPL +
      EOR.b #$FF : INC A
    +
    STA.b $06

    LDA.w SprY, Y : SEC : SBC.b $05 : BPL +
      EOR.b #$FF : INC A
    +
    CLC : ADC.b $06 : CMP.b $02 : BCS .next_entry
      STA.b $02
      LDA.b $04 : STA.b $00
      LDA.b $05 : STA.b $01
      LDA.b #$01 : STA.b $03

  .next_entry
    INX : INX : INX
    BRA .loop

  .done
    PLY
    PLX
    LDA.b $03 : BEQ .not_found
    SEC
    RTS

  .not_found
    CLC
    RTS
}

; Shared post-switch sequence:
; - walk toward room-authored marker target
; - when close enough, hand back to follower flow
ZoraBaby_RunPostSwitchSequence:
{
  PHB : PHK : PLB
  SEP #$30
  LDA.b $A0 : CMP.b #$25 : BNE .ordinary_target
  LDA.b $A1 : BNE .ordinary_target
  LDA.w SprAction, X : CMP.b #$08 : BEQ .room25_target
  CMP.b #$09 : BEQ .room25_target
  CMP.b #$0B : BEQ .room25_target
  CMP.b #$0C : BNE .ordinary_target
  .room25_target
  JSL ZoraBaby_Room25Recover
  BRA .done
  .ordinary_target

  JSR ZoraBaby_FindSwitchSequenceTarget : BCC .fallback_follow

  ; Manhattan-distance check against target.
  LDA.w SprX, X : SEC : SBC.b $00 : BPL +
    EOR.b #$FF : INC A
  +
  STA.b $02

  LDA.w SprY, X : SEC : SBC.b $01 : BPL +
    EOR.b #$FF : INC A
  +
  CLC : ADC.b $02 : CMP.b #$06 : BCS .move_to_target
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    LDA.b #$01 : STA.w SprAction, X
    BRA .done

  .move_to_target
    ; Build 16-bit target coords for Sprite_ProjectSpeedTowardsEntityLong.
    LDA.b $00 : STA.b $04
    LDA.w SprXH, X : STA.b $05
    LDA.b $01 : STA.b $06
    LDA.w SprYH, X : STA.b $07

    LDA.b #$08
    JSL Sprite_ProjectSpeedTowardsEntityLong
    LDA.b $01 : STA.w SprXSpeed, X
    LDA.b $00 : STA.w SprYSpeed, X
    JSL Sprite_Move
    BRA .done

  .fallback_follow
    LDA.b #$01 : STA.w SprAction, X

  .done
  PLB
  RTL
}

; Generic follower handoff is shared verbatim; Room25-only code lives in the
; existing D4Water bank50 allocation, not the nearly-full bank2C sprite stream.
ZoraBaby_EnterFollower:
{
  SEP #$30
  LDA.b #$09 : STA.l $7EF3CC
  PHX
  STZ.w $02F9
  JSL LoadFollowerGraphics
  JSL Follower_Initialize
  PLX
  LDA.b #$40 : STA.w $02CD
  STZ.w $02CE
  STZ.w SprState, X
  RTL
}

ZoraBaby_PullSwitchDispatch:
{
  SEP #$30
  LDA.w SprAction, X : CMP.b #$0A : BNE .ordinary
  JSL ZoraBaby_Room25AwaitSwitch
  RTL
  .ordinary
  LDY.b #$01 : LDA.b #$07
  JSL Sprite_ShowMessageUnconditional
  INC.w SprAction, X
  RTL
}

; Thrown Zora Baby passes over the water gate switch.
; Vanilla ThrownSprite_CheckDamageToSingleSprite ricochets a thrown sprite
; off any overlapping hitbox. The switch ($04) hitbox is larger than the
; ZoraBaby_IsOnTopOfSprite window, so most throws bounced back before the
; switch check ran. Skip damage and ricochet for this one pair only.
; Entry: JML from $06E1E6 after the hitbox overlap test.
; X = thrown sprite, Y = target sprite, A/X/Y 8-bit.
ThrownSprite_SkipZoraBabySwitch:
{
  LDA.w SprType, X : CMP.b #$39 : BNE .vanilla
    LDA.w SprType, Y : CMP.b #$04 : BNE .vanilla
      JML $06E1B1 ; EXIT_06E1B1 (RTS): no damage, no ricochet
  .vanilla
  ; Replaced code: tutorial guard ($3F) tinks, everything else takes damage.
  LDA.w SprType, Y : CMP.b #$3F : BNE .not_tutorial_guard
    JML $06E1ED
  .not_tutorial_guard
  JML $06E1F3
}

pushpc

; ThrownSprite_CheckDamageToSingleSprite: after hitbox overlap
assert read4($06E1E6) == $C90E20B9, "ThrownSprite_CheckDamageToSingleSprite overlap exit moved"
org $06E1E6 : JML ThrownSprite_SkipZoraBabySwitch ; @hook module=Sprites name=ThrownSprite_SkipZoraBabySwitch kind=jml target=ThrownSprite_SkipZoraBabySwitch expected_m=8 expected_x=8

; Make Zora sway like a girl
org $09AA5E : JSL CheckForZoraBabyFollower ; @hook module=Sprites name=CheckForZoraBabyFollower kind=jsl target=CheckForZoraBabyFollower

; Swim visibility & diving gate fixes in vanilla Follower_Draw ($09:A907..$09:ABF8)
assert read4($09A907) == $F002F9AD, "Follower_Draw gate moved"
org $09A907 ; @hook module=Sprites name=FollowerDraw_GateCheck kind=jml target=FollowerDraw_GateCheck expected_m=8 expected_x=8 protected_size=6
  JML FollowerDraw_GateCheck
  NOP
  RTS
assert pc() == $09A90D

assert read4($09A92C) == $291A64BD, "Follower_Draw priority check moved"
org $09A92C ; @hook module=Sprites name=FollowerDraw_WaterPriority kind=jsl target=FollowerDraw_WaterPriority expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=7
  JSL FollowerDraw_WaterPriority
  NOP #3
assert pc() == $09A933

assert read4($09AB92) == $A55A30C2, "Follower_Draw body OAM start moved"
org $09AB92 ; @hook module=Sprites name=FollowerDraw_SkipSwimBody kind=jml target=FollowerDraw_SkipSwimBody expected_m=8 expected_x=8 protected_size=8
  JML FollowerDraw_SkipSwimBody
  NOP #4
assert pc() == $09AB9A

; Follower_BasicMover
; Jump to ZoraBaby sprite on star tile
org $09A19C : JSL CheckForZoraBabyTransitionToSprite ; @hook module=Sprites name=CheckForZoraBabyTransitionToSprite kind=jsl target=CheckForZoraBabyTransitionToSprite

; Make Zora follower blue palette
org $09A902 : db $02

; Zora Baby char data offset
org $09A8CF : org $00C0

; Zora Baby Sprite Idle OAM data
org $06BD9C
  dw   0,  -8 : db $20, $03, $00, $02
  dw   0,   0 : db $22, $03, $00, $02

org $068D59
SpritePrep_Locksmith:
{
  INC.w SprBulletproof, X

  ; Clear sprite if we already have Zora baby
  LDA.l $7EF3CC : CMP.b #$09 : BNE .not_already_following
    STZ.w SprState, X
    RTS
  .not_already_following

  CMP.b #$0C : BNE .no_purple_chest
    LDA.b #$02 : STA.w SprAction, X
  .no_purple_chest

  JSL UploadZoraBabyGraphicsPrep : AND.b #$10 : BEQ .exit
    LDA.b #$04 : STA.w SprAction, X
  .exit

  RTS
}
assert pc() <= $068D7F

SpriteDraw_Locksmith = $06BDAC
Sprite_CheckIfActive_Bank06 = $06D9EC

; Overrides Sprite_39_Locksmith
org $06BCAC ; @hook module=Sprites
Sprite_39_ZoraBaby:
{
  JSR SpriteDraw_Locksmith
  JSR Sprite_CheckIfActive_Bank06
  JSL ZoraBaby_GlobalBehavior

  LDA.w SprAction, X
  JSL JumpTableLocal

  dw LockSmith_Chillin
  dw ZoraBaby_FollowLink      ; Becomes Follower
  dw ZoraBaby_OfferService    ; I can help! (Follow/Stay)
  dw ZoraBaby_RespondToAnswer ; Goto FollowLink or JustPromiseOkay
  dw ZoraBaby_AgreeToWait
  dw ZoraBaby_PullSwitch
  dw ZoraBaby_PostSwitch
  dw ZoraBaby_ThrowAttempt  ; 7: armed carried/released attempt
  dw ZoraBaby_PostSwitch    ; 8: isolated miss -> verified hatch mouth
  dw ZoraBaby_PostSwitch    ; 9: missed attempt -> authored hatch
  dw ZoraBaby_PullSwitch    ; A: selected legacy release or paired NPC pull/hold
  dw ZoraBaby_PostSwitch    ; B: success -> authored return mouth
  dw ZoraBaby_PostSwitch    ; C: success -> authored hatch

  ; =======================================================

  LockSmith_Chillin:
  {
    SEP #$30
    LDY.b #$01 : LDA.b #$07 ; MESSAGE 0107
    JSL Sprite_ShowSolicitedMessage

    LDA.w SprX, X
    PHA

    SEC : SBC.b #$10 : STA.w SprX, X

    JSR Sprite_Get16BitCoords_Local

    LDA.b #$01 : STA.w SprXSpeed, X : STA.w SprYSpeed, X

    JSL Sprite_CheckTileCollision_long : BNE .dont_stalk_link
      INC.w SprAction, X
      LDA.l $7EF3CC : CMP.b #$00 : BEQ .dont_stalk_link
        LDA.b #$05 : STA.w SprAction, X
    .dont_stalk_link
    PLA
    STA.w SprX, X

    RTS
  }

  ; =======================================================

  ZoraBaby_FollowLink:
  {
    JSL ZoraBaby_EnterFollower
    RTS
  }

  ; =======================================================

  ZoraBaby_OfferService:
  {
    SEP #$30
    JSL CheckIfLinkIsBusy : BCS .exit
      LDY.b #$01 : LDA.b #$09 ; MESSAGE 0109
      JSL Sprite_ShowSolicitedMessage : BCC .exit
        ; Both initial service (2) and an expired wait (4) use this choice.
        LDA.b #$03 : STA.w SprAction, X
    .exit
    RTS
  }

  ; =======================================================

  ZoraBaby_RespondToAnswer:
  {
    SEP #$30
    LDA.w $1CE8 : BNE .rejected
      LDY.b #$01 : LDA.b #$0C ; MESSAGE 010C
      JSL Sprite_ShowMessageUnconditional
      LDA.b #$01 : STA.w SprAction, X
      RTS

      ; LDA.l $7EF3C9
      ; ORA.b #$10
      ; STA.l $7EF3C9

    .rejected
    LDY.b #$01 : LDA.b #$0A ; MESSAGE 010A
    JSL Sprite_ShowMessageUnconditional

    LDA.b #$FF : STA.w SprTimerB, X
    INC.w SprAction, X

    RTS
  }

  ; =======================================================

  ZoraBaby_AgreeToWait:
  {
    SEP #$30
    ; Timer expiry ends the initial waiting cooldown, not the promise to stay put.
    ; Retain action 4 until a deliberate Follow/Stay choice, so global
    ; lift/throw movement and water-switch checks remain active while waiting.
    LDA.w SprTimerB, X : BEQ ZoraBaby_OfferService
    LDA.b #$A0 : STA.w $0AEA
    LDY.b #$01 : LDA.b #$0B ; MESSAGE 010B
    JSL Sprite_ShowSolicitedMessage
    RTS
  }

  ; =======================================================

  ZoraBaby_PullSwitch:
  {
    JSL ZoraBaby_PullSwitchDispatch
    RTS
  }

  ZoraBaby_ThrowAttempt:
  {
    RTS ; global handler alone owns carried/released movement
  }

  ZoraBaby_PostSwitch:
  {
    SEP #$30
    JSL ZoraBaby_RunPostSwitchSequence
    RTS
  }
}
%log_end("Sprite 39 Locksmith", !LOG_SPRITES)
assert pc() <= $06BD9C

pullpc

; =========================================================
; Old Man Follower Sprite

; Old man sprite wont spawn in his home room
; if you have the follower
OldMan_ExpandedPrep:
{
  ; ROOM 00E4 (16-bit check so high-bank rooms like $01E4 never false-match)
  LDA.l $7EF3CC : CMP.b #$04 : BNE .not_home
    REP #$20
    LDA.b $A0 : CMP.w #$00E4
    SEP #$20
    BNE .not_home
      CLC
      RTL
  .not_home
  SEC
  RTL
}

; Carry set = Goldstar already owned (migrates legacy $7EF342 == 2 saves first).
OldMan_ShouldDespawn:
{
  JSL GoldstarInventory_Migrate
  LDA.l GoldstarOwned : BEQ .keep
    SEC
    RTL
  .keep
  CLC
  RTL
}

; Set Mountain Cave respawn ($05) and mark SideQuest_OldManMountain active ($7EF3D7:$10).
OldMan_SetMountainSpawnAndQuest:
{
  LDA.b #$05 : STA.l $7EF3C8
  LDA.l SideQuestProgress : ORA.b #!SideQuest_OldManMountain : STA.l SideQuestProgress
  RTL
}

; Clear Mountain Cave respawn ($01) and ensure SideQuest_OldManMountain stays marked.
OldMan_CompleteMountainQuest:
{
  LDA.b #$01 : STA.l $7EF3C8
  LDA.l SideQuestProgress : ORA.b #!SideQuest_OldManMountain : STA.l SideQuestProgress
  RTL
}

; Pick Old Man Home ($00E4) message for GameState < 4:
; Y=0 ($009E weariness) pre-Goldstar, Y=1 ($009F Gold Star wisdom) post-Goldstar.
OldMan_SelectHomeMessage:
{
  JSL GoldstarInventory_Migrate
  LDA.l GoldstarOwned : BEQ .no_goldstar
    LDY.b #$01
    RTL
  .no_goldstar
  LDY.b #$00
  RTL
}

pushpc

; Old man gives link the "shovel"
; Now the goldstar hookshot upgrade
org $1EE9FF : LDY.b #$13 : STZ.w $02E9
org $1EE9DC : JSL OldMan_SetMountainSpawnAndQuest : NOP #2
assert pc() == $1EE9E2
org $1EEA08 : JSL OldMan_CompleteMountainQuest : NOP #2
assert pc() == $1EEA0E

; OldMan Home ($00E4) dialogue selector (after Overworld/overworld.asm's $1EEACB GS3Cap):
; replace vanilla Moon Pearl ($7EF357) read with migrated GoldstarOwned ($7EF3A9).
org $1EEACF : JSL OldMan_SelectHomeMessage : NOP
assert pc() == $1EEAD4

; Bank $02 Save & Quit Spawn[05] (!Spawn_OldManCave): point to $00D0 (Ent $4F, OW $43)
; instead of vanilla $00F0 (Ent $06, OW $15).
org $02DB78 : dw $00D0
org $02DBA4 : db $1B, $1A, $1B, $1B, $00, $00, $00, $01
org $02DBBE : dw $0000
org $02DBCC : dw $1B10
org $02DBDA : dw $1BD8
org $02DBE8 : dw $0078
org $02DBF6 : dw $0187
org $02DC04 : dw $007F
org $02DC4A : dw $004F

; FindEntrance
org $1BBD3C : CMP.w #$04

; Underworld_LoadEntrance
org $02D98B : CMP.w #$02

org $1EE8F1
SpritePrep_OldMan:
{
  PHB : PHK : PLB
  JSR .main
  PLB
  RTL

  .main
  INC.w SprBulletproof, X
  JSL OldMan_ExpandedPrep : BCS .not_home
    LDA.b #$02 : STA.w $0E80, X
    RTS
  .not_home

  LDA.l $7EF3CC : BNE .dont_spawn

    ; Check migrated GoldstarOwned instead of vanilla Mirror ($7EF353), and exit
    ; immediately so we do not clobber/reload follower GFX after reward.
    JSL OldMan_ShouldDespawn : BCC .spawn
      STZ.w SprState, X
      RTS
    .spawn
    ; FOLLOWER 04
    LDA.b #$04 : STA.l $7EF3CC

    PHX
    JSL LoadFollowerGraphics
    PLX

    LDA.b #$00 : STA.l $7EF3CC
    RTS

  .dont_spawn
  STZ.w SprState, X

  PHX
  JSL LoadFollowerGraphics
  PLX

  RTS
}
assert pc() <= $1EE938

org $09A4C8
Follower_HandleTriggerData:
{
  .room_id
  dw $00D1 ; ROOM 00D1 - old man cave
  dw $00FE ; ROOM 0061 - castle lobby
  dw $00FD ; ROOM 0051 - castle throne room
  dw $00FD ; ROOM 0002 - pre-sanc
  dw $00DB ; ROOM 00DB - TT entrance
  dw $00AB ; ROOM 00AB - to TT attic
  dw $0022 ; ROOM 0022 - sewer rats

  .coordinates_uw
  dw $1A78, $0233, $0001, $0099, $0004 ; Old man - MESSAGE 0099 (TL West entry)
  dw $1BC0, $0378, $0002, $009A, $0004 ; Old man - MESSAGE 009A (BR South cave exit)
  dw $1B78, $0270, $0004, $009B, $0004 ; Old man - MESSAGE 009B (BL east doorway to BR)

  dw $1FF8, $039D, $0001, $0021, $0001 ; Zelda - MESSAGE 0021
  dw $1FF8, $039D, $0002, $0021, $0001 ; Zelda - MESSAGE 0021
  dw $1FF8, $0238, $0004, $0021, $0001 ; Zelda - MESSAGE 0021

  dw $1D78, $1F7F, $0001, $0022, $0001 ; Zelda - MESSAGE 0022

  dw $1D78, $1F7F, $0001, $0023, $0001 ; Zelda - MESSAGE 0023
  dw $1D78, $1F7F, $0002, $002A, $0001 ; Zelda - MESSAGE 002A

  dw $1BD8, $16FC, $0001, $0124, $0006 ; Blind maiden - MESSAGE 0124

  dw $1520, $167C, $0001, $0124, $0006 ; Blind maiden - MESSAGE 0124

  dw $05AC, $04FC, $0001, $0029, $0001 ; Zelda - MESSAGE 0029

  ; -------------------------------------------------------

  .overworld_id
  dw $0005 ; OW 05 - West DM (Updated)
  dw $002F ; OW 2F - Tail Palace
  dw $0000 ; OW 00 - Lost woods

  .coordinates_ow
  dw $0178, $0A63, $0001, $009D, $0004 ; Old man - MESSAGE 009D
  ;              Y      X
  dw $0A88, $0F41, $0000, $FFFF, $000A ; Kiki
  dw $0B37, $0F40, $0001, $FFFF, $000A ; Kiki
  dw $0A62, $0E5B, $0002, $FFFF, $000A ; Kiki

  dw $00E8, $0090, $0000, $0028, $000E ; MS telepathy - MESSAGE 0028

  ; -------------------------------------------------------

  .room_boundaries_check
  dw $0000, $001E, $003C, $0046
  dw $005A, $0064, $006E, $0078

  .ow_boundaries_check
  dw $0000, $000A, $0028, $0032
}

pullpc

Kiki_CheckIfScared:
{
  ; If Links health is too low, kiki will run away from him
  ; rather than when he takes damage as it currently is.
  LDA.b $4D : BEQ .not_scared
    LDA.w $031F : BEQ .not_scared
    LDA.l $7EF36D : CMP.b #$02 : BNE .not_scared
      SEC
      RTL
  .not_scared
  CLC
  RTL
}

; Tail Palace Kiki pays in Bananas ($7EF38B), not Rupees.
; Costs fit the supply cap ($0A). Vanilla msgs 0x11B/0x11E still say
; "Rupees" — dialogue rewrite is gated (placeholder IDs unchanged).
!Kiki_BananaCost_Follow = $01 ; was 10 Rupees (Kiki_OfferToFollowTransaction)
!Kiki_BananaCost_Open   = $05 ; was 100 Rupees (Kiki_VerifyPurchase / Tail Palace)

; In: A = banana cost (8-bit M). Out: C set = paid (ShopKeeper_TryToGetPaid ABI).
; Keeps X/Y. Clobbers A and $00.
Kiki_TryBananaPayment:
{
  STA.b $00
  ; Kiki will not help Deku Link (Tail Pond curse, scawful 2026-11-30):
  ; both offers fail as unpaid and no Bananas are taken.
  LDA.l DekuVillageQuestFlags : AND.b #!DekuVillage_Cursed : BNE .cant_afford
  LDA.l Bananas
  CMP.b $00 : BCC .cant_afford
    SBC.b $00
    STA.l Bananas
    SEC
    RTL
  .cant_afford
  CLC
  RTL
}

; Kiki_OfferToFollow / Kiki_OfferToOpenPOD message. In: A = vanilla message
; low byte ($1E or $1B, high $01). Cursed Deku Link gets the refusal $024A
; instead; the unpaid branch then adds the vanilla 0x120 / 0x11C brush-off.
Kiki_ShowOfferMessage:
{
  LDY.b #$01
  PHA
  LDA.l DekuVillageQuestFlags : AND.b #!DekuVillage_Cursed : BEQ .normal
    PLA
    LDA.b #$4A : LDY.b #$02
    BRA .show
  .normal
  PLA
  .show
  JSL Sprite_ShowMessageUnconditional
  RTL
}

; Persist Kiki's initial follow fee in $7EF280[area] bit $01 (checked by
; Follower_HandleTrigger at $09A6BC) as well as $02F2 bits 0-1. Because Kiki
; spawns on OW $2F NW and Link must cross $2E -> $2F to reach Tail Palace,
; $02F2 resets on the screen transition; without bit $01 set, the south $2F
; trigger ($0B37, $0F40) re-charges a second Banana before Tail Palace.
; In/Out: M=8, X=8, preserves X (sprite slot for STZ $0DD0,X at $1EE412).
Kiki_MarkFollowPaid:
{
  LDA.w $02F2
  ORA.b #$03
  STA.w $02F2
  PHX
  LDX.b $8A
  LDA.l $7EF280, X
  ORA.b #$01
  STA.l $7EF280, X
  PLX
  RTL
}

pushpc

; Kiki_OfferToFollow: LDA #$1E / LDY #$01 / JSL Sprite_ShowMessageUnconditional
org $1EE3E8 ; @hook module=Sprites name=Kiki_OfferFollowMsg kind=inline target=Kiki_ShowOfferMessage expected_m=8 expected_x=8
  assert read1($1EE3E8) == $A9 && read1($1EE3E9) == $1E, "Kiki follow offer message moved"
  LDA.b #$1E
  JSL Kiki_ShowOfferMessage
  NOP #2

; Kiki_OfferToOpenPOD: LDA #$1B / LDY #$01 / JSL Sprite_ShowMessageUnconditional
org $1EE4FD ; @hook module=Sprites name=Kiki_OfferOpenMsg kind=inline target=Kiki_ShowOfferMessage expected_m=8 expected_x=8
  assert read1($1EE4FD) == $A9 && read1($1EE4FE) == $1B, "Kiki Tail Palace offer message moved"
  LDA.b #$1B
  JSL Kiki_ShowOfferMessage
  NOP #2

; Kiki
dont_scare_kiki = $09A1E4
org $09A1C6 ; @hook module=Sprites
JSL Kiki_CheckIfScared
BCC dont_scare_kiki
NOP #3

; Kiki_OfferToFollowTransaction: LDA #$0A / LDY #$00 / JSR ShopKeeper_TryToGetPaid
org $1EE3F9 ; @hook module=Sprites name=Kiki_BananaFollow kind=inline target=Kiki_TryBananaPayment expected_m=8 expected_x=8
  assert read1($1EE3F9) == $A9 && read1($1EE3FA) == $0A, "Kiki follow rupee cost moved"
  LDA.b #!Kiki_BananaCost_Follow
  JSL Kiki_TryBananaPayment
  NOP ; keep BCC .cant_afford at $1EE400

; Kiki_OfferToFollowTransaction ($1EE40A..$1EE411): LDA $02F2 / ORA #$03 / STA $02F2
; Persist follow payment in $7EF280[$8A] bit $01 so crossing $2F -> $2E -> $2F
; does not re-trigger the 1-Banana follow prompt on the south approach.
org $1EE40A ; @hook module=Sprites name=Kiki_MarkFollowPaid kind=jsl target=Kiki_MarkFollowPaid expected_m=8 expected_x=8 protected_size=8
  assert read3($1EE40A) == $02F2AD && read2($1EE40D) == $0309, "Kiki follow paid store moved"
  JSL Kiki_MarkFollowPaid
  NOP #4
assert pc() == $1EE412

; Kiki_VerifyPurchase (opens Tail Palace): LDA #$64 / LDY #$00 / JSR ShopKeeper_TryToGetPaid
; Lands at $1EE51C (after the cant_afford block's RTS at $1EE51B).
org $1EE51C ; @hook module=Sprites name=Kiki_BananaOpen kind=inline target=Kiki_TryBananaPayment expected_m=8 expected_x=8
  assert read1($1EE51C) == $A9 && read1($1EE51D) == $64, "Kiki Tail Palace rupee cost moved"
  LDA.b #!Kiki_BananaCost_Open
  JSL Kiki_TryBananaPayment
  NOP ; keep BCC .cant_afford at $1EE523

; Tail Palace (OW $2F: X=$0E00..$0FFF, Y=$0A00..$0BFF) Kiki roof hop + switch walk.
; Door trigger is ($0F41, $0A88); roof switch ($02A2) is at ($0F10, $0A50).
; Hop 2 lands at ($0F3E, $0A48), then Kiki_WalkOnRoof_Ext walks 82f @ -9 subpx/f
; (-46px left) straight to ($0F10, $0A48) above the switch and slams it ($04C6=$03).
org $1EE2E9
Kiki_WalkOnRoof:
.speed_x ; bleeds into next
  db   0,   0

.speed_y
  db  -9,   9,   0,   0

org $1EE576
Kiki_HopToSpot:
.target_y
  dw $0A84
  dw $0A68
  dw $0A48

.target_x
  dw $0F41
  dw $0F56
  dw $0F3E

org $1EE5E9
Kiki_WalkOnRoof_Ext:
.step
  db $02, $01, $FF
.timer
  db  82,   0

pullpc

; =========================================================
; Minecart Follower Sprite

FollowerDraw_CalculateOAMCoords:
{
  REP #$20
  LDA.b $02 : STA.b ($90), Y
  INY

  CLC : ADC.w #$0080 : CMP.w #$0180 : BCS .off_screen
    LDA.b $02 : AND.w #$0100 : STA.b $74
    LDA.b $00 : STA.b ($90), Y

    CLC : ADC.w #$0010 : CMP.w #$0100 : BCC .on_screen

  .off_screen:
  LDA.w #$00F0 : STA.b ($90), Y

  .on_screen:
  SEP #$20
  INY
  RTS
}

MinecartFollower_Top:
{
  SEP #$30
  JSR FollowerDraw_CalculateOAMCoords
  LDA #$08
  JSL OAM_AllocateFromRegionB

  LDA $02CF : TAY
  LDA .start_index, Y : STA $06
  PHX
  LDX .nbr_of_tiles, Y ; amount of tiles -1
  LDY.b #$00
  .nextTile

    PHX                 ; Save current Tile index
    TXA : CLC : ADC $06 ; Add Animation Index Offset
    PHA                 ; Keep the value with animation index offset
    ASL A : TAX

    REP #$20

    LDA $02 : CLC : ADC .x_offsets, X : STA ($90), Y
    AND.w #$0100 : STA $0E
    INY
    LDA $00 : CLC : ADC .y_offsets, X : STA ($90), Y
    CLC   : ADC #$0010 : CMP.w #$0100
    SEP   #$20
    BCC   .on_screen_y
      LDA.b #$F0 : STA ($90), Y ;Put the sprite out of the way
      STA   $0E
    .on_screen_y

    PLX ; Pullback Animation Index Offset (without the *2 not 16bit anymore)
    INY
    LDA .chr, X : STA ($90), Y
    INY
    LDA .properties, X : STA ($90), Y

    PHY
    TYA : LSR #2 : TAY
    LDA.b #$02 : ORA $0F : STA ($92), Y ; store size in oam buffer
    PLY : INY
    PLX : DEX : BPL .nextTile

  PLX
  RTS

  .start_index:
      db $00, $02, $04, $06
  .nbr_of_tiles:
      db 1, 1, 1, 1
  .x_offsets:
      dw -8, 8
      dw -8, 8
      dw -8, 8
      dw -8, 8
  .y_offsets:
      dw -12, -12
      dw -11, -11
      dw -8, -8
      dw -7, -7
  .chr:
      db $40, $40
      db $40, $40
      db $42, $42
      db $42, $42
  .properties:
      db $3D, $7D
      db $3D, $7D
      db $3D, $7D
      db $3D, $7D
}

MinecartFollower_Bottom:
{
  SEP #$30

  JSR FollowerDraw_CalculateOAMCoords
  LDA #$08
  JSL OAM_AllocateFromRegionC
  LDA $02CF : TAY
  LDA .start_index, Y : STA $06

  PHX
  LDX .nbr_of_tiles, Y ; amount of tiles -1
  LDY.b #$00
  .nextTile

    PHX ; Save current Tile Index?
    TXA : CLC : ADC $06 ; Add Animation Index Offset
    PHA ; Keep the value with animation index offset?
    ASL A : TAX

    REP #$20

    LDA $02 : CLC : ADC .x_offsets, X : STA ($90), Y
    AND.w #$0100 : STA $0E
    INY
    LDA $00 : CLC : ADC .y_offsets, X : STA ($90), Y
    CLC   : ADC #$0010 : CMP.w #$0100
    SEP   #$20
    BCC   .on_screen_y
      LDA.b #$F0 : STA ($90), Y ;Put the sprite out of the way
      STA   $0E
    .on_screen_y

    PLX ; Pullback Animation Index Offset (without the *2 not 16bit anymore)
    INY
    LDA .chr, X : STA ($90), Y
    INY
    LDA .properties, X : STA ($90), Y

    PHY
    TYA : LSR #2 : TAY
    LDA.b #$02 : ORA $0F : STA ($92), Y ; store size in oam buffer
    PLY : INY
    PLX : DEX : BPL .nextTile

  PLX

  RTS

  .start_index:
      db $00, $02, $04, $06
  .nbr_of_tiles:
      db 1, 1, 1, 1
  .x_offsets:
      dw -8, 8
      dw -8, 8
      dw -8, 8
      dw -8, 8
  .y_offsets:
      dw 4, 4
      dw 5, 5
      dw 8, 8
      dw 9, 9
  .chr:
      db $60, $60
      db $60, $60
      db $62, $62
      db $62, $62
  .properties:
      db $3D, $7D
      db $3D, $7D
      db $3D, $7D
      db $3D, $7D
}

Minecart_AnimDirection:
  db $02, $00, $02, $00

MinecartFollower_TransitionToSprite:
{
  ; Keep the prior owner until allocation and Prep have claimed a replacement.
  ; A malformed word is not a sprite slot; never truncate it into an actor.
  LDA.w !MinecartCurrent+1 : BEQ .remember_owner
    LDA.b #$FF
    BRA .owner_saved
  .remember_owner
  LDA.w !MinecartCurrent
  .owner_saved
  PHA

  LDA.b #$A3
  JSL Sprite_SpawnDynamically
  BMI .spawn_failed
  TYX
  JSL Sprite_SetSpawnedCoords
  LDA.w !MinecartDirectionCache : STA.w !MinecartDirection, X
  CMP.b #$00 : BEQ .vert_adjust
                             CMP.b #$02 : BEQ .vert_adjust
    LDA.w POSY : CLC : ADC #$08 : STA.w SprY, X
    LDA.w POSYH : ADC.b #$00    : STA.w SprYH, X
    LDA.w POSX                  : STA.w SprX, X
    LDA.w POSXH                 : STA.w SprXH, X
    JMP .finish_prep
  .vert_adjust
  LDA.w POSY : STA.w SprY, X
  LDA.w POSX : CLC : ADC #$02 : STA.w SprX, X
  LDA.w POSYH : STA.w SprYH, X
  LDA.w POSXH : STA.w SprXH, X
  .finish_prep
  LDA.w !MinecartDirection, X
  CLC : ADC.b #$04 : STA.w SprMiscB, X

  ; Tell the newly spawned cart which track it is on.
  LDA.w !MinecartTrackCache : STA.w SprSubtype, X

  LDA Minecart_AnimDirection, X : STA $0D90, X

  JSL Sprite_Minecart_Prep
  PLA
  JSR MinecartFollower_RetireSupersededCart
  LDA.b #$00 : STA.l $7EF3CC
  RTL

  .spawn_failed
  ; Leave the old actor, ride ownership and follower intact on allocation failure.
  PLA
  RTL
}
MinecartFollower_TransitionToSprite_End:

; A8/X8: A=prior slot (or FF), X=replacement. Preserve X/Y. No RAM allocation.
; Only a successful same-room follower transfer may retire its moving/releasing
; predecessor. Parked carts and actors from another track/floor/room stay live.
MinecartFollower_RetireSupersededCart:
{
  CMP.b #$10 : BCC .valid_slot
    RTS
  .valid_slot
  PHX : PHY
  TAY

  LDA.b $10 : CMP.b #$07 : BEQ +
    JMP .restore
  +
  LDA.b $11 : BEQ +
    JMP .restore
  +
  LDA.b $1B : BNE +
    JMP .restore
  +
  LDA.l $7EF3CC : CMP.b #$0B : BEQ +
    JMP .restore
  +
  LDA.b !LinkInCart : BEQ .restore
  LDA.w !MinecartCurrent+1 : BNE .restore
  TXA : CMP.w !MinecartCurrent : BNE .restore
  TYA : CMP.w !MinecartCurrent : BEQ .restore

  LDA.w SprState, X : CMP.b #$09 : BNE .restore
  LDA.w $0E20, X : CMP.b #$A3 : BNE .restore
  LDA.w SprSubtype, X : CMP.w !MinecartTrackCache : BNE .restore
  LDA.w $0F20, X : CMP.b $EE : BNE .restore

  TYX
  LDA.w SprState, X : CMP.b #$09 : BNE .restore
  LDA.w $0E20, X : CMP.b #$A3 : BNE .restore
  LDA.w SprSubtype, X : CMP.w !MinecartTrackCache : BNE .restore
  LDA.w $0F20, X : CMP.b $EE : BNE .restore
  LDA.w SprAction, X : CMP.b #$02 : BCC .restore
                      CMP.b #$07 : BCS .restore
  ; Each room spans two high-byte pages on each axis.
  LDA.w SprXH, X : EOR.w POSXH : AND.b #$FE : BNE .restore
  LDA.w SprYH, X : EOR.w POSYH : AND.b #$FE : BNE .restore
  STZ.w SprState, X

  .restore
  PLY : PLX
  RTS
}
MinecartFollower_RetireSupersededCart_End:

; Minecart Follower Main Routine and Draw
DrawMinecartFollower:
{
  JSL $099EFC ; Follower_Initialize

  LDA.w !MinecartDirectionCache : TAX
  LDA Minecart_AnimDirection, X : STA $02CF

  JSR FollowerDraw_CachePosition
  JSR MinecartFollower_Top
  JSR MinecartFollower_Bottom

  ; Check the current submodule in the underworld
  LDA.b $11 : BNE .dont_spawn
    LDA !LinkInCart : BEQ .dont_spawn
      ;LDA.b #$09 : STA.b LinkState
      JSL MinecartFollower_TransitionToSprite
  .dont_spawn
  RTS
}

FollowerDraw_CachePosition:
{
  LDX.b #$00

  LDA.w $1A00, X : STA.b $00
  LDA.w $1A14, X : STA.b $01
  LDA.w $1A28, X : STA.b $02
  LDA.w $1A3C, X : STA.b $03
  LDA.w $1A64, X : STA.b $05

  ; Adjust the coordinate a bit to place it more in line where the
  ; minecart should be relative to Link.
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0008 : STA.b $00
  LDA.b $02 : CLC : ADC.w #$0002 : STA.b $02
  SEP #$20

  ; -------------------------
  AND.b #$20
  LSR A
  LSR A
  TAY

  LDA.b $05
  AND.b #$03
  STA.b $04

  STZ.b $72
  ; Vanilla game would check some priority and collision
  ; variables based on the follower here and manipulate $72
  ; if the player was immobile.

        CLC : ADC $04 : STA $04
  TYA : CLC : ADC $04 : STA $04
  ; -------------------------

  REP #$20
  LDA $0FB3 : AND.w #$00FF : ASL A : TAY
  LDA $20 : CMP $00 : BEQ .check_priority_for_region
                      BCS .use_region_b
      BRA .use_region_a
  .check_priority_for_region
    LDA $05 : AND.w #$0003 : BNE .use_region_b
    .use_region_a
      LDA.w .oam_region_offsets_a, Y
      BRA   .set_region
    .use_region_b
      LDA.w .oam_region_offsets_b, Y

  .set_region

  PHA

  LSR #2 : CLC : ADC.w #$0A20 : STA $92
  PLA    : CLC : ADC.w #$0800 : STA $90

  LDA $00 : SEC : SBC $E8 : STA $06
  LDA $02 : SEC : SBC $E2 : STA $08

  SEP #$20

  LDA.w $02D7
  INC A
  CMP.b #$03
  BNE .set_repri

  LDA.b #$00

  .set_repri
  STA.w $02D7

  LDA $02D7 : ASL #2 : STA $05
  TXA : CLC : ADC $05 : TAX

  REP #$20

  LDA $06 : CLC : ADC.w #$0010 : STA $00
  LDA $08 : STA $02
  STZ $74

  SEP #$20

  RTS

  .oam_region_offsets_a
    dw $0170
    dw $00C0

  .oam_region_offsets_b
    dw $01C0
    dw $0110
}

CheckForMinecartFollowerDraw:
{
  PHB : PHK : PLB
  LDA.l $7EF3CC : CMP.b #$0B : BNE .not_minecart
    JSR DrawMinecartFollower
  .not_minecart
  ; LDA.b #$10 : STA.b $5E
  PLB
  RTL
}

CheckForFollowerInterroomTransition:
{
  ; Called from Module07_02_01_LoadNextRoom ($028A5B). Be width-transparent:
  ; do not assume caller M/X width, and do not desync immediates by using
  ; 8-bit immediates while M=16.
  PHP
  SEP #$20 ; A=8 for flag reads + immediates in our logic

  LDA.w !LinkInCart : BEQ .not_in_cart
    ; Use long addressing so DBR doesn't matter.
    LDA.b #$0B : STA.l $7EF3CC

    ; Pause the current cart so that it doesn't draw anymore
    PHX
    LDX.w !MinecartCurrent
    LDA.b #$01 : STA.l $7E0F00, X
    PLX
  .not_in_cart

  PLP
if !ENABLE_SKY_ROOM_SKY == 1
  JML SkyRoom_LoadRoom ; Underworld_LoadRoom + Sky room BG1 fill, then RTL
else
  JSL $01873A ; Underworld_LoadRoom
  RTL
endif
}

CheckForFollowerIntraroomTransition:
{
  ; Called from UnderworldTransition_Intraroom_PrepTransition ($0289BF).
  ; Vanilla is in M=16 here and does `STA.l $7EC007` as a 16-bit store.
  ; Keep that behavior, then temporarily switch to A=8 for our own logic.
  STA.l $7EC007

  PHP
  SEP #$20 ; A=8 for reading 8-bit flags + immediates

  LDA.w !LinkInCart : BEQ .not_in_cart
    ; Use long addressing so DBR doesn't matter.
    LDA.b #$0B : STA.l $7EF3CC
  .not_in_cart

  PLP
  RTL
}

; 0x09
LinkState_Minecart:
{
  PHB : PHK : PLB
  STZ.b $2A
  STZ.b $2B
  STZ.b $6B
  STZ.b $48

  ; Move Link based on the direction of the cart
  LDA.w !MinecartDirection, X : BNE .not_north
    LDY.b #$00
    LDA.w .drag_y_low, Y : CLC : ADC.w $0B7E : STA.w $0B7E
    LDA.w .drag_y_high, Y : ADC.w $0B7F : STA.w $0B7F
    STZ.w LinkFaceDir
  .not_north
  CMP.b #$01 : BNE .not_east
    LDY #$03
    LDA.w .drag_x_low,  Y : CLC : ADC.w DragYL : STA.w DragYL
    LDA.w .drag_x_high, Y : ADC.w DragYH : STA.w DragYH
    LDA.b #$06 : STA.w LinkFaceDir
  .not_east
  CMP.b #$02 : BNE .not_south
    LDY #$01
    LDA.w .drag_y_low,  Y : CLC : ADC.w $0B7E : STA.w $0B7E
    LDA.w .drag_y_high, Y : ADC.w $0B7F : STA.w $0B7F
    LDA.b #$02 : STA.w LinkFaceDir
  .not_south
  CMP.b #$03 : BNE .not_west
    LDY #$02
    LDA.w .drag_x_low,  Y : CLC : ADC.w DragYL : STA.w DragYL
    LDA.w .drag_x_high, Y : ADC.w DragYH : STA.w DragYH
  .not_west

  JSL Link_HandleCardinalCollision_Long
  JSL Link_HandleVelocityAndSandDrag

  STZ.w $0302

  ; JSL Link_HandleMovingAnimation_FullLongEntry
  JSL HandleIndoorCameraAndDoors
  JSL Link_CancelDash

  ; Pos - Cache Pos = difference
  LDA.w LinkX : SEC : SBC $3F : STA $31
  LDA.w LinkY : SEC : SBC $3E : STA $30

  PLB
  RTL
  .drag_x_high
  db 0,   0,  -1,   0

  .drag_x_low
  db 0,   0,  -1,   1

  .drag_y_low
  db -1,   1,   0,   0

  .drag_y_high
  db -1,   0,   0,   0
}


TileBehavior_TL_Long:
{
  LDA.w !MinecartDirection : CMP.b #East : BNE + ; lint: allow unindexed-slot-table

  +
  CMP.b #West

  RTL
}

TileBehavior_StopLeft_Long:
{
  ; Transition back to sprite, put link in state default
  LDA.w !LinkInCart : BEQ +
    JSL MinecartFollower_TransitionToSprite
    STZ.w LinkState
    STZ.w !LinkInCart
  +
  RTL
}

pushpc

org $07A5F7 ; @hook module=Sprites
  JSL LinkState_Minecart
  RTS

TileBehavior_TL:
  JSL TileBehavior_TL_Long
  RTS

TileBehavior_StopLeft:
  JSL TileBehavior_StopLeft_Long
  RTS

assert pc() <= $07A64B

; Minecart Track tile types
org $07D938 ; @hook module=Sprites
  dw TileBehavior_Nothing ; 0xB0 UW LR
  dw TileBehavior_Nothing ; 0xB1 UW UD
  dw TileBehavior_Nothing ; 0xB2 UW TL
  dw TileBehavior_Nothing ; 0xB3 UW BL
  dw TileBehavior_Nothing ; 0xB4 UW TR
  dw TileBehavior_Nothing ; 0xB5 UW BR
  dw TileBehavior_Nothing ; 0xB6 UW Any
  dw TileBehavior_Nothing ; 0xB7 UW Stop Top
  dw TileBehavior_Nothing ; 0xB8 UW Stop Bottom
  dw TileBehavior_Nothing ; 0xB9 UW Stop Left
  dw TileBehavior_Nothing ; 0xBA UW Stop Right
  dw TileBehavior_Nothing ; TileBehavior_Pit     ; 0xBB UW Pit LR
  dw TileBehavior_Nothing ; TileBehavior_Pit     ; 0xBC UW Pit UD
  dw TileBehavior_Nothing ; TileBehavior_Pit     ; 0xBD UW Any

; Follower_OldManUnused
org $09A41F ; @hook module=Sprites
  JSL CheckForMinecartFollowerDraw
  RTS

; Module07_02_01_LoadNextRoom
org $028A5B ; @hook module=Sprites name=CheckForFollowerInterroomTransition kind=jsl target=CheckForFollowerInterroomTransition expected_m=8 expected_x=8
  JSL CheckForFollowerInterroomTransition

; UnderworldTransition_Intraroom_PrepTransition
org $0289BF ; @hook module=Sprites name=CheckForFollowerIntraroomTransition kind=jsl target=CheckForFollowerIntraroomTransition
  JSL CheckForFollowerIntraroomTransition

; Retired Soldier GBC follower graphics ($04 / $02) -> $7EB940..$7EBD3F (1024 B 4bpp)
; Gated strictly to Eon Abyss / GBC World (WORLDFLAG|$7EF3CA != 0); Light World keeps vanilla Old Man.
assert read4($00D423) == $A0AB4B8B, "LoadFollowerGraphics prologue moved"
org $00D423 ; @hook module=Sprites name=LoadFollowerGraphics_GbcRetiredSoldier kind=jml target=LoadFollowerGraphics_GbcRetiredSoldier expected_m=8 expected_x=8
  JML LoadFollowerGraphics_GbcRetiredSoldier
  NOP
assert pc() == $00D428

org $71F000 ; @manifest-org-bank=$71
LoadFollowerGraphics_GbcRetiredSoldier:
{
  ; Gate strictly to Eon Abyss / GBC World (WORLDFLAG $7E0FFF or SavedWorld $7EF3CA != 0).
  LDA.l WORLDFLAG
  ORA.l SavedWorld
  BEQ .vanilla

  LDA.l $7EF3CC
  CMP.b #$04 : BEQ .retired_soldier
  CMP.b #$02 : BEQ .retired_soldier

.vanilla
  ; Vanilla LoadFollowerGraphics prologue ($00D423..$00D427): PHB : PHK : PLB : LDY.b #$64
  PHB
  LDA.b #$00 : PHA : PLB
  LDY.b #$64
  JML $00D428

.retired_soldier
  REP #$30
  LDX.w #$0000
.copy_loop
  LDA.l RetiredSoldier_Gbc4bpp, X
  STA.l $7EB940, X
  INX : INX
  CPX.w #$0400
  BCC .copy_loop
  SEP #$30
  RTL
}

RetiredSoldier_Gbc4bpp:
  incbin "Data/graphics/npcs/retired_soldier_gbc.4bpp"
RetiredSoldier_Gbc4bppEnd:
assert pc() <= $71F700, "RetiredSoldier GBC follower sheet crossed $71F700 (D7 ship kit slice)"

pullpc
