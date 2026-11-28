; ==============================================================================
; Sprites/NPCs/ranch_cucco_roundup.asm - Toto Ranch "Runaway Chicks" roundup
; ==============================================================================
; decisions.org 2026-11-26 "Abyss intro Option 1" item 3 and 2026-11-25
; "Mask quests" item 2: Link earns the Bunny Hood ($10) by bringing three
; runaway Cuccos home to the Chicken House (room $0108) on OW $00.
;
; Included inside the Wayward MC Cast Bank $6B slice
; (Sprites/NPCs/wayward_villager.asm). Code only; no room or overworld data.
;
; Runaway Cuccos are vanilla Cucco sprites ($0B). The three placed OW $00
; Cuccos that stand in the inner fenced pockets are adopted by position; if a
; pocket has no Cucco when Link is near, one is spawned there.
;   - Human (or any non-Minish) Link within 48 px: the Cucco runs away.
;   - Minish Form ($02B2 == $05) within 20 px, or any Ocarina cast
;     ($03F0 == $80) within 96 px: the Cucco follows Link.
;   - A following Cucco that reaches the Chicken House door (entrance $4B at
;     (624,336)) goes inside: its bit in TotoCuccoRoundupFlags is set.
;   - A follower more than 160 px from Link gives up and is timid again.
; The Ranch Dairy Hand ($30 Subtype $12, room $0108) gives the Bunny Hood once
; all three bits are set (WaywardSub_RanchHand_Main -> CuccoRoundup_RanchHandTalk).
;
; Per-sprite state lives in SprFrame ($0D90,X). Vanilla Cucco code never reads
; it and SpritePrep_ResetProperties ($0DB8BC) clears it on every spawn.
;   bit 7 = runaway Cucco, bit 6 = following Link, bits 0..1 = pocket index.
;
; Dialogue IDs are placeholders that already exist in the ROM. The proposed
; final lines are reserved as $0250..$0253 (not in Data/dialogue yet; needs
; scawful's OK on the text).
; ==============================================================================

!CuccoRoundup_MsgAsk      = $00AD ; placeholder -> proposed $0250 (Ranch Hand ask)
!CuccoRoundup_MsgProgress = $00AD ; placeholder -> proposed $0251 (1-2 home)
!CuccoRoundup_MsgReward   = $0188 ; placeholder -> proposed $0252 (all 3 home)
!CuccoRoundup_MsgThanks   = $0019 ; placeholder -> proposed $0253 (after the Hood)

!CuccoRoundup_Marker      = $80
!CuccoRoundup_Following   = $40
!CuccoRoundup_IndexMask   = $03
!CuccoRoundup_NotFollowing = $BF

!CuccoRoundup_FleeRadius  = 48
!CuccoRoundup_CoaxRadius  = 20
!CuccoRoundup_SongRadius  = 96
!CuccoRoundup_LoseRadius  = 160
!CuccoRoundup_AdoptRadius = 64
!CuccoRoundup_FleeSpeed   = $18
!CuccoRoundup_FollowSpeed = $12
!CuccoRoundup_CatchupSpeed = $1C ; > human Link's 1.5 px/frame walk
!CuccoRoundup_CatchupRadius = 48
!CuccoRoundup_FollowGap   = 20

; Ranch Hand reward latch (SprMiscD, $0E90,X on the $30 Subtype $12 slot).
!CuccoRoundup_HandRewardPending = $03

; Pocket centres (absolute OW $00 pixels; OW $00 is at world origin).
; Phase 1 and phase 2 placements sit within 16 px of these points.
;   0 = East Coop Pen   (768,352)/(784,368), beside the Ranch Shed
;   1 = West Crop Paddock (304,496)/(304,512)
;   2 = SE Crop Corner  (688,528)/(688,544)
CuccoRoundup_PocketX:
  dw $0308, $0130, $02B0
CuccoRoundup_PocketY:
  dw $0168, $01F8, $0218
CuccoRoundup_PocketBit:
  db $01, $02, $04

; Chicken House door zone (entrance $4B at (624,336), room $0108): X 592..671,
; Y 320..399. A follower stops ~20 px behind Link, so the zone reaches 64 px
; below the door to count a Cucco trailing Link up to it.
!CuccoRoundup_HomeMinX = $0250
!CuccoRoundup_HomeMaxX = $02A0
!CuccoRoundup_HomeMinY = $0140
!CuccoRoundup_HomeMaxY = $0190

; ------------------------------------------------------------------------------
; Per-frame tick, called from Overworld/time_system.asm after Sprite_Main.
; Preserves A, X, Y, P, DBR.
; ------------------------------------------------------------------------------
CuccoRoundup_Tick:
{
  PHP : PHB
  REP #$30 : PHA : PHX : PHY
  SEP #$30
  PEA.w $0000 : PLB : PLB

  LDA.b $10 : CMP.b #$09 : BNE .exit
  LDA.b $11 : BNE .exit
  LDA.b $1B : BNE .exit
  LDA.b $8A : BNE .exit
  LDA.l SideQuestProg2 : AND.b #!SideQuest2_RanchGirl : BEQ .exit
  LDA.l BunnyHood : BNE .exit
  LDA.l $7F5410 : BNE .exit ; HorseGame_State (Masks/horse_minigame.asm)
  LDA.l TotoCuccoRoundupFlags : AND.b #!CuccoRoundup_All
  CMP.b #!CuccoRoundup_All : BEQ .exit

  JSR CuccoRoundup_RunAi
  LDA.b $1A : AND.b #$03 : BNE .exit
    JSR CuccoRoundup_StockPockets

.exit
  REP #$30 : PLY : PLX : PLA
  PLB : PLP
  RTL
}

; ------------------------------------------------------------------------------
; Helpers. Entry M=8, X=8, DBR=$00, X = sprite slot.
; $00 = target X (16-bit), $02 = target Y (16-bit).
; Exit: $04 = |SprX - $00|, $06 = |SprY - $02| (16-bit), M=8.
; ------------------------------------------------------------------------------
CuccoRoundup_DistToTarget:
{
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $00
  BPL + : EOR.w #$FFFF : INC A : +
  STA.b $04
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b $02
  BPL + : EOR.w #$FFFF : INC A : +
  STA.b $06
  SEP #$20
  RTS
}

; Out: C=1 if $04 < A and $06 < A (A = radius, 8-bit, M=8).
CuccoRoundup_WithinRadius:
{
  STA.b $08 : STZ.b $09
  REP #$20
  LDA.b $04 : CMP.b $08 : BCS .no
  LDA.b $06 : CMP.b $08 : BCS .no
  SEP #$20
  SEC
  RTS
.no
  SEP #$20
  CLC
  RTS
}

CuccoRoundup_TargetLink:
{
  REP #$20
  LDA.b $22 : STA.b $00
  LDA.b $20 : STA.b $02
  SEP #$20
  RTS
}

; Out: C=1 if slot X is a live, free-standing Cucco ($0B, state $09, not an avenger).
CuccoRoundup_IsPlainCucco:
{
  LDA.w SprState, X : CMP.b #$09 : BNE .no
  LDA.w SprType, X : CMP.b #$0B : BNE .no
  LDA.w SprMiscB, X : BNE .no ; $0DB0 != 0 = summoned avenger
  SEC
  RTS
.no
  CLC
  RTS
}

; ------------------------------------------------------------------------------
; Runaway Cucco AI. Runs after vanilla Sprite_0B_Cucco for this frame. While a
; Cucco flees or follows, force vanilla Cucco_Calm with a held timer so the
; vanilla code does not move it next frame (Calm still runs Sprite_CheckIfLifted,
; so the Minish talk hook in village_animals.asm keeps working).
; ------------------------------------------------------------------------------
CuccoRoundup_RunAi:
{
  LDX.b #$0F
.loop
  LDA.w SprFrame, X : BPL .next
  JSR CuccoRoundup_IsPlainCucco : BCC .next
    JSR CuccoRoundup_ThinkOne
.next
  DEX : BPL .loop
  RTS
}

CuccoRoundup_ThinkOne:
{
  JSR CuccoRoundup_TargetLink
  JSR CuccoRoundup_DistToTarget

  LDA.w SprFrame, X : AND.b #!CuccoRoundup_Following : BEQ .timid
    JMP .follow

.timid
  ; Ocarina cast (fresh-cast frame, Items/ocarina.asm) coaxes nearby Cuccos.
  LDA.w $03F0 : CMP.b #$80 : BNE .chk_minish
    LDA.b #!CuccoRoundup_SongRadius : JSR CuccoRoundup_WithinRadius : BCS .coax
.chk_minish
  LDA.w $02B2 : CMP.b #$05 : BNE .chk_flee
    ; Minish Link never scares a Cucco; eye-to-eye contact coaxes it.
    LDA.b #!CuccoRoundup_CoaxRadius : JSR CuccoRoundup_WithinRadius : BCS .coax
    RTS

.chk_flee
  LDA.b #!CuccoRoundup_FleeRadius : JSR CuccoRoundup_WithinRadius : BCS .flee
    RTS

.flee
  LDA.b #!CuccoRoundup_FleeSpeed : JSL Sprite_ApplySpeedTowardsPlayer
  JSL Sprite_InvertSpeed_XY
  JSL Sprite_Move
  JSL Sprite_BounceFromTileCollision
  JSR CuccoRoundup_HoldVanilla
  JSR CuccoRoundup_FlapHop
  LDA.b $1A : AND.b #$1F : BNE +
    LDA.b #$30 : JSL Sound_SetSfx2PanLong ; panicked cluck
  +
  RTS

.coax
  LDA.w SprFrame, X : ORA.b #!CuccoRoundup_Following : STA.w SprFrame, X
  LDA.b #$30 : JSL Sound_SetSfx2PanLong ; happy cluck
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  JSR CuccoRoundup_HoldVanilla
  RTS

.follow
  ; Too far behind: give up and become timid again.
  LDA.b #!CuccoRoundup_LoseRadius : JSR CuccoRoundup_WithinRadius : BCS .still_close
    LDA.w SprFrame, X : AND.b #!CuccoRoundup_NotFollowing : STA.w SprFrame, X
    STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
    STZ.w SprHeight, X
    RTS
.still_close

  ; Home: inside the Chicken House door zone.
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  CMP.w #!CuccoRoundup_HomeMinX : BCC .not_home
  CMP.w #!CuccoRoundup_HomeMaxX : BCS .not_home
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  CMP.w #!CuccoRoundup_HomeMinY : BCC .not_home
  CMP.w #!CuccoRoundup_HomeMaxY : BCS .not_home
  SEP #$20
    JMP CuccoRoundup_DeliverOne
.not_home
  SEP #$20

  ; Trail Link at a short gap. Followers flutter over fences (no tile collision).
  LDA.b #!CuccoRoundup_FollowGap : JSR CuccoRoundup_WithinRadius : BCC .walk
    STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
    STZ.w SprHeight, X
    JSR CuccoRoundup_HoldVanilla
    RTS
.walk
  ; Hurry when more than 48 px behind so a walking (non-Minish) Link does not lose it.
  LDA.b #!CuccoRoundup_CatchupRadius : JSR CuccoRoundup_WithinRadius : BCS .near
    LDA.b #!CuccoRoundup_CatchupSpeed
    BRA .set_speed
.near
  LDA.b #!CuccoRoundup_FollowSpeed
.set_speed
  JSL Sprite_ApplySpeedTowardsPlayer
  JSL Sprite_Move
  JSR CuccoRoundup_HoldVanilla
  JSR CuccoRoundup_FlapHop
  RTS
}

; Keep vanilla Sprite_0B_Cucco in Cucco_Calm (.delay path) next frame.
CuccoRoundup_HoldVanilla:
{
  STZ.w SprAction, X
  LDA.b #$10 : STA.w SprTimerA, X
  RTS
}

; Small hop while moving so the 4BPP draw hook shows the flap pose.
CuccoRoundup_FlapHop:
{
  LDA.b $1A : AND.b #$04 : LSR A : STA.w SprHeight, X
  RTS
}

; Set the pocket bit, send the Cucco inside, and chime. X = sprite slot.
CuccoRoundup_DeliverOne:
{
  PHX
  LDA.w SprFrame, X : AND.b #!CuccoRoundup_IndexMask : TAX
  LDA.l CuccoRoundup_PocketBit, X
  PLX
  ORA.l TotoCuccoRoundupFlags : STA.l TotoCuccoRoundupFlags
  STZ.w SprState, X
  STZ.w SprFrame, X
  LDA.b #$30 : JSL Sound_SetSfx2PanLong ; cluck as it runs inside
  LDA.b #$1B : STA.w $012F              ; same chime as Anju's roundup count
  LDA.l TotoCuccoRoundupFlags : AND.b #!CuccoRoundup_All
  CMP.b #!CuccoRoundup_All : BNE .done
    LDA.b #$29 : STA.w $012F            ; all three home
.done
  RTS
}

; ------------------------------------------------------------------------------
; Adopt or spawn one runaway per unfinished pocket; clear placed Cuccos from
; finished pockets (they are home). Runs every 4th frame.
; ------------------------------------------------------------------------------
CuccoRoundup_StockPockets:
{
  LDY.b #$02
.pocket
  STY.b $0A
  TYA : ASL A : TAX
  REP #$20
  LDA.l CuccoRoundup_PocketX, X : STA.b $00
  LDA.l CuccoRoundup_PocketY, X : STA.b $02
  SEP #$20
  LDX.b $0A
  LDA.l CuccoRoundup_PocketBit, X : AND.l TotoCuccoRoundupFlags : BEQ .open
    JSR CuccoRoundup_ClearFinishedPocket
    BRA .next
.open
  JSR CuccoRoundup_HasRunaway : BCS .next
  JSR CuccoRoundup_TryAdopt : BCS .next
  JSR CuccoRoundup_TrySpawn
.next
  LDY.b $0A
  DEY : BPL .pocket
  RTS
}

; Out: C=1 if a live runaway with pocket index $0A exists.
CuccoRoundup_HasRunaway:
{
  LDX.b #$0F
.loop
  LDA.w SprFrame, X : BPL .next
  AND.b #!CuccoRoundup_IndexMask : CMP.b $0A : BNE .next
  JSR CuccoRoundup_IsPlainCucco : BCC .stale
    SEC
    RTS
.stale
  ; Carried Cuccos ($0A) keep their mark; anything else is a reused slot.
  LDA.w SprState, X : CMP.b #$0A : BNE +
  LDA.w SprType, X : CMP.b #$0B : BNE +
    SEC
    RTS
  +
.next
  DEX : BPL .loop
  CLC
  RTS
}

; Mark the nearest unmarked plain Cucco within AdoptRadius of pocket $00/$02.
; Out: C=1 if one was adopted.
CuccoRoundup_TryAdopt:
{
  LDX.b #$0F
.loop
  LDA.w SprFrame, X : BMI .next
  JSR CuccoRoundup_IsPlainCucco : BCC .next
  JSR CuccoRoundup_DistToTarget
  LDA.b #!CuccoRoundup_AdoptRadius : JSR CuccoRoundup_WithinRadius : BCC .next
    LDA.b $0A : ORA.b #!CuccoRoundup_Marker : STA.w SprFrame, X
    SEC
    RTS
.next
  DEX : BPL .loop
  CLC
  RTS
}

; Spawn a runaway at pocket $00/$02 when Link is close enough that the placed
; Cucco would already have loaded (|dx| < $80, |dy| < $70) but not on top of it.
CuccoRoundup_TrySpawn:
{
  REP #$20
  LDA.b $22 : SEC : SBC.b $00
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0080 : BCS .no
  STA.b $04
  LDA.b $20 : SEC : SBC.b $02
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0070 : BCS .no
  CMP.w #$0020 : BCS .far_enough
  LDA.b $04 : CMP.w #$0020 : BCC .no
.far_enough
  ; Sprite_SpawnDynamically clobbers $00-$08; keep the pocket on the stack.
  LDA.b $02 : PHA
  LDA.b $00 : PHA
  SEP #$20
  LDX.b #$00 ; parent slot for Sprite_SpawnDynamically's coordinate reads
  LDA.b #$0B
  JSL Sprite_SpawnDynamically
  REP #$20
  PLA : STA.b $00
  PLA : STA.b $02
  SEP #$20
  TYA : BMI .no8
    TYX
    LDA.b $00 : STA.w SprX, X
    LDA.b $01 : STA.w SprXH, X
    LDA.b $02 : STA.w SprY, X
    LDA.b $03 : STA.w SprYH, X
    LDA.b $EE : STA.w SprFloor, X
    LDA.b $0A : ORA.b #!CuccoRoundup_Marker : STA.w SprFrame, X
.no8
  RTS
.no
  SEP #$20
  RTS
}

; Remove unmarked plain Cuccos standing in a finished pocket.
CuccoRoundup_ClearFinishedPocket:
{
  LDX.b #$0F
.loop
  LDA.w SprFrame, X : BMI .next
  JSR CuccoRoundup_IsPlainCucco : BCC .next
  JSR CuccoRoundup_DistToTarget
  LDA.b #!CuccoRoundup_AdoptRadius : JSR CuccoRoundup_WithinRadius : BCC .next
    STZ.w SprState, X
.next
  DEX : BPL .loop
  RTS
}

; ------------------------------------------------------------------------------
; Ranch Dairy Hand ($30 Subtype $12, room $0108) hook.
; Entry: M=8, X=8, DBR=$00, X = Ranch Hand slot (from WaywardSub_RanchHand_Main).
; Out: C=1 when the roundup owned this frame's talk; C=0 = default chatter.
; ------------------------------------------------------------------------------
CuccoRoundup_RanchHandTalk:
{
  LDA.w SprMiscD, X : CMP.b #!CuccoRoundup_HandRewardPending : BNE .not_pending
    LDA.b $10 : CMP.b #$0E : BEQ .owned ; reward line still on screen
    STZ.w SprMiscD, X
    LDY.b #$10 ; Bunny Hood (receipt "** 63 - Bunny Hood")
    STZ.w $02E9
    PHX
    JSL Link_ReceiveItem
    PLX
    BRA .owned

.not_pending
  LDA.l BunnyHood : BEQ .no_hood
    ; Hood already owned (also covers saves that bought it from the shop).
    LDA.l TotoCuccoRoundupFlags : AND.b #!CuccoRoundup_All
    CMP.b #!CuccoRoundup_All : BNE .default
      LDY.b #!CuccoRoundup_MsgThanks>>8
      LDA.b #!CuccoRoundup_MsgThanks&$FF
      JSL Sprite_ShowSolicitedMessageIfPlayerFacing
      BRA .owned

.no_hood
  LDA.l SideQuestProg2 : AND.b #!SideQuest2_RanchGirl : BEQ .default
  LDA.l TotoCuccoRoundupFlags : AND.b #!CuccoRoundup_All : BEQ .ask
  CMP.b #!CuccoRoundup_All : BEQ .reward
    LDY.b #!CuccoRoundup_MsgProgress>>8
    LDA.b #!CuccoRoundup_MsgProgress&$FF
    JSL Sprite_ShowSolicitedMessageIfPlayerFacing
    BRA .owned
.ask
  LDY.b #!CuccoRoundup_MsgAsk>>8
  LDA.b #!CuccoRoundup_MsgAsk&$FF
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing
  BRA .owned
.reward
  LDY.b #!CuccoRoundup_MsgReward>>8
  LDA.b #!CuccoRoundup_MsgReward&$FF
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing : BCC .owned
    LDA.b #!CuccoRoundup_HandRewardPending : STA.w SprMiscD, X
    LDA.b #$20 : STA.w $012E ; soft chime
.owned
  SEC
  RTL
.default
  CLC
  RTL
}

; =========================================================
; Running Man ($74) Bunny Hood rematch (hooks in Sprites/NPCs/running_man_epona.asm)
; =========================================================
!RunningBoy_BunnyHoodId  = $04
!RunningBoy_MsgCaught    = $00A6 ; vanilla "you caught me" line
!RunningBoy_MsgRematch   = $0188 ; PLACEHOLDER until proposed message $0254 is approved
!RunningBoy_RematchPrize = 50    ; rupees, paid once

; ---------------------------------------------------------
; RunningBoy_RematchActive
; Entry: M=8. Exit: Z clear (BNE taken) when Link wears the Bunny Hood
; and all 3 Toto Ranch Cuccos are home. Clobbers A.
; ---------------------------------------------------------
RunningBoy_RematchActive:
{
  LDA.l $7E02B2 : CMP.b #!RunningBoy_BunnyHoodId : BNE .no
  LDA.l TotoCuccoRoundupFlags : AND.b #!CuccoRoundup_All
  CMP.b #!CuccoRoundup_All : BNE .no
    LDA.b #$01
    RTS
.no
  LDA.b #$00
  RTS
}

; ---------------------------------------------------------
; RunningBoy_CaughtMessage ($05:E998)
; Entry: M=8, X=8, DBR=$05, X=sprite slot. Shows the caught line;
; the first Bunny Hood rematch tag shows the rematch line and pays
; the prize once. Exit: message queued (vanilla carry use is moot).
; ---------------------------------------------------------
RunningBoy_CaughtMessage:
{
  JSR RunningBoy_RematchActive : BEQ .vanilla
  LDA.l TotoCuccoRoundupFlags : AND.b #!CuccoRoundup_RunnerRematch : BNE .vanilla
    LDA.l TotoCuccoRoundupFlags : ORA.b #!CuccoRoundup_RunnerRematch
    STA.l TotoCuccoRoundupFlags
    REP #$20
    LDA.l $7EF360 : CLC : ADC.w #!RunningBoy_RematchPrize
    CMP.w #1000 : BCC + : LDA.w #999 : +
    STA.l $7EF360
    SEP #$20
    LDA.b #!RunningBoy_MsgRematch&$FF
    LDY.b #!RunningBoy_MsgRematch>>8
    JML $05E219 ; Sprite_ShowMessageUnconditional

.vanilla
  LDA.b #!RunningBoy_MsgCaught&$FF
  LDY.b #!RunningBoy_MsgCaught>>8
  JML $05E219 ; Sprite_ShowMessageUnconditional
}

; ---------------------------------------------------------
; RunningBoy_SetRunSpeed ($05:E9BD)
; Entry: M=8, X=8, DBR=$05, X=sprite slot, Y=run direction (0..3).
; Sets SprXSpeed/SprYSpeed from RunningBoySpeedX/Y ($05:E8AA/$05:E8AE);
; halves them during the Bunny Hood rematch. Preserves X and Y.
; ---------------------------------------------------------
RunningBoy_SetRunSpeed:
{
  LDA.w $E8AA, Y : STA.w SprXSpeed, X ; RunningBoySpeedX (DBR = $05)
  LDA.w $E8AE, Y : STA.w SprYSpeed, X ; RunningBoySpeedY

  JSR RunningBoy_RematchActive : BEQ .done
    LDA.w SprXSpeed, X : CMP.b #$80 : ROR A : STA.w SprXSpeed, X
    LDA.w SprYSpeed, X : CMP.b #$80 : ROR A : STA.w SprYSpeed, X
.done
  RTL
}
