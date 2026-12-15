; =========================================================
; Farore, Oracle of Secrets
;
; NARRATIVE ROLE: Central story character - the Oracle of Secrets. She
;   sealed the Abyss prison and bound her power into her guardian knight's
;   sword (the Meadow Blade, the seal's key). Kydrog, that fallen knight,
;   kidnaps her body in the intro to force the key open; Link frees her in
;   D7. At the Master Sword pedestal (beat 25) she releases her power from
;   the Meadow Blade into the Master Sword as Link pulls it.
;   Canon: Docs/Planning/Status/decisions.org ("Villain chain",
;   "Seal geography").
;
; TERMINOLOGY: "Farore" = Farore (Oracle of Secrets)
;   - NOT the Goddess Farore (though named after her)
;   - Her power is bound into the Meadow Blade (msg 0x70)
;
; CONTEXT-DEPENDENT BEHAVIOR:
;   - INDOORS: Uses HyruleDream draw/main (dream sequences)
;   - OUTDOORS: Uses standard Farore draw/main (overworld/cutscenes)
;
; STATES (Outdoor):
;   0: Intro start - Initial cutscene
;   1: Move up - Walking toward player
;   2: Move left - Walking toward player
;   3: Wait/message - Show dialogue, wait
;   4: Proceed - Cutscene continuation
;   5: Follow outdoor - Following Link (pre-Maku)
;   6: Follow Maku - Following Link (Maku area)
;   7: Wait for Kydrog - Imprisoned state
;
; MESSAGES:
;   0x0E - Initial meeting dialogue
;   0x70 - Meadow Blade telepathy (her spirit in the sword)
;   0x138 - Dragon Ship rescue dialogue
;   0x220+ (planned) - Post-D7 Hall of Secrets exposition
;
; FLAGS:
;   $B6 - Story state (0=intro, 1=Maku area, 2=waiting)
;   $7EF300 - Set after Kydrog encounter (removes sprites)
;
; RELATED:
;   - kydrog.asm (captures her in intro, anchor mechanic)
;   - maku_tree.asm (her sanctuary)
;   - hyrule_dream.asm (indoor dream variant)
;   - Docs/Planning/Status/decisions.org (story rulings)
;
; TODO:
;   - Add post-rescue states (8+) for Hall of Secrets NPC ($B6 = 3)
;   - Beat 25 Master Sword pedestal handoff controller implemented below
;     (Farore_Beat25Pedestal_Prep_Long / Farore_Beat25Pedestal_Main_Long;
;      text pack #1 messages $02C8 / $02C9, scawful 2026-12-09)
;   - IDEA: Branching dialogue if Link possesses the "Oracle Secrets" item.
; =========================================================
; Farore

!SPRID              = Sprite_Farore
!NbrTiles           = 2   ; Number of tiles used in a frame
!Harmless           = 00  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 0   ; Number of Health the sprite have
!Damage             = 0   ; Bump damage class 0-9 ($06F427; non-hostile NPC)
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 00  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 00 = standard 16x16 oval shadow ($6C) matching Link
!Shadow             = 01  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 0   ; Unused in this template (can be 0 to 7)
!Hitbox             = 0   ; 00 to 31, can be viewed in sprite draw tool
!Persist            = 00  ; 01 = your sprite continue to live offscreen
!Statis             = 00  ; 00 = is sprite is alive?, (kill all enemies room)
!CollisionLayer     = 00  ; 01 = will check both layer for collision
!CanFall            = 00  ; 01 sprite can fall in hole, 01 = can't fall
!DeflectArrow       = 00  ; 01 = deflect arrows
!WaterSprite        = 00  ; 01 = can only walk shallow water
!Blockable          = 00  ; 01 = can be blocked by link's shield?
!Prize              = 0   ; 00-15 = the prize pack the sprite will drop from
!Sound              = 00  ; 01 = Play different sound when taking damage
!Interaction        = 00  ; ?? No documentation
!Statue             = 00  ; 01 = Sprite is statue
!DeflectProjectiles = 00  ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 00  ; 01 = Impervious to arrows
!ImpervSwordHammer  = 00  ; 01 = Impervious to sword and hammer attacks
!Boss               = 00  ; 00 = normal sprite, 01 = sprite is a boss

; Beat 25 Master Sword Pedestal handoff (post-D7 + 3 Pendants, OW $40 pedestal).
; Text pack #1 B25-1 / B25-2 (scawful "Approve all" 2026-12-09).
!FarorePedestal_Area        = $40
!FaroreMsg_Beat25Handoff    = $02C8
!FaroreMsg_Beat25Post       = $02C9
!FaroreAction_PedestalWait  = $09
!FaroreAction_PedestalChan  = $0A
!FaroreAction_PedestalDone  = $0B

%Set_Sprite_Properties(Sprite_Farore_Prep, Sprite_Farore_Long)

Sprite_Farore_Long:
{
  PHB : PHK : PLB
if !ENABLE_D8_FARORE_GRAPHICS == 1
  LDA.w SprSubtype,X : CMP.b #D8Farore_Subtype : BNE +
    ; Park companion silently only while actively L-swapped into Farore ($0A),
    ; mirroring Playable Farore's facing ($2F) so restoring to sprite is seamless.
    LDA.l $7F5F6F : CMP.b #$01 : BNE .d8_follow
    LDA.l $7E02B2 : CMP.b #$0A : BNE .d8_follow
      LDA.w SprMiscD,X : CMP.b $A0 : BNE .d8_follow
      LDA.w SprMiscE,X : CMP.b $A1 : BNE .d8_follow
        LDA.b #$01 : STA.l $7F5F70      ; FaroreSwap_PartnerReady
        JSL D8Farore_SyncFromPlayable
        LDA.w SprMiscB,X : BEQ .SpriteIsNotActive
        JSL D8Farore_SyncRenderState
        JSR Sprite_Farore_Draw
        JSL D8Farore_DrawGroundShadow
        BRA .SpriteIsNotActive
    .d8_follow
    JSL D8Farore_Frame : BCC .SpriteIsNotActive
    LDA.b #$01 : STA.l $7F5F70          ; FaroreSwap_PartnerReady
    JSL D8Farore_SyncRenderState        ; sync $0FD8/$0FDA, layer prio $0B89, SprHeight=0
    JSR Sprite_Farore_Draw
    JSL D8Farore_DrawGroundShadow       ; native 16x16 oval shadow locked to grounded feet
    BRA .SpriteIsNotActive
  +
endif
  LDA.b INDOORS : BEQ .outdoors
    JSR Sprite_HyruleDream_Draw
    JSL Sprite_CheckActive : BCC .SpriteIsNotActive
      JSR Sprite_HyruleDream_Main
      JMP .SpriteIsNotActive
  .outdoors
if defined("SKY_D8_GATE_DEFINED")
  LDA.b OWSCR : CMP.b #$87 : BNE .normal_outdoor
    JSL SkyFarore_Frame
    BRA .SpriteIsNotActive
  .normal_outdoor
endif
  JSR Sprite_Farore_Draw
  JSR Farore_DrawOutdoorShadow
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    LDA.b OWSCR : CMP.b #!FarorePedestal_Area : BNE .normal_farore
      JSL Farore_Beat25Pedestal_Main_Long
      BRA .SpriteIsNotActive
  .normal_farore
    JSR Sprite_Farore_Main
  .SpriteIsNotActive
  PLB
  RTL
}

Farore_DrawOutdoorAndShadow_Long:
  JSR Sprite_Farore_Draw
  JSR Farore_DrawOutdoorShadow
  RTL

Farore_DrawOutdoorShadow:
{
  PHP
  REP #$20
  LDA.b $00
  CMP.w #$0100 : BCC .visible_x
  CMP.w #$FFF1 : BCC .done
.visible_x
  STA.b $00
  SEP #$20
  LDA.b #$0A
  JSL $06DC5C ; native SpriteDraw_Shadow_custom_long (full 16x16 oval at X+0, Y+10)
.done
  PLP
  RTS
}

Sprite_Farore_Prep:
{
  PHB : PHK : PLB
if !ENABLE_D8_FARORE_GRAPHICS == 1
  LDA.w SprSubtype,X : CMP.b #D8Farore_Subtype : BNE +
    JSL D8Farore_Prep
    BRA .PlayIntro
  +
endif
  LDA.b #$80 : STA.w SprDefl, X ; Don't kill Farore when she goes off screen
  LDA.b INDOORS : BEQ .outdoors
    JSR Sprite_HyruleDream_Prep
    JMP .PlayIntro
  .outdoors
  LDA.b OWSCR : CMP.b #$87 : BEQ .PlayIntro ; D8 Wind-Bell seal: Farore stays (sky arc)
  CMP.b #!FarorePedestal_Area : BNE .not_pedestal_prep
    JSL Farore_Beat25Pedestal_Prep_Long
    BRA .PlayIntro
  .not_pedestal_prep
  LDA.l $7EF300 : BEQ .alive
    STZ.w SprState, X ; Kill the sprite
    BRA .PlayIntro
  .alive
  LDA.b $8A : CMP.b #$80 : BNE .PlayIntro
    LDA.b #$03 : STA.w SprFrame, X
    LDA.b #$08 : STA.w SprTimerB, X
  .PlayIntro
  PLB
  RTL
}

; Movement key bitwise ---- udlr

WALKSPEED = 14
STORY_STATE = $B6

Sprite_Farore_Main:
{
  LDA.w SprAction, X
  JSL JumpTableLocal

  dw IntroStart
  dw MoveUpTowardsFarore
  dw MoveLeftTowardsFarore
  dw WaitAndMessage
  dw Farore_ProceedWithCutscene
  dw FaroreFollowPlayer
  dw MakuArea_FaroreFollowPlayer
  dw MakuArea_FaroreWaitForKydrog
  dw MakuArea_FaroreWatchAmbush

  ; 00
  IntroStart:
  {
    ; Despawn cleanly once Kydrog has kidnapped Farore.
    LDA.l KydrogFaroreRemoved : BEQ +
      STZ.w SprState, X
      RTS
    +
    ; Check actual map ID ($8A == $80) rather than relying solely on transient $B6.
    LDA.b $8A : CMP.b #$80 : BNE +
      LDA.b #$03 : STA.w SprFrame, X
      LDA.b #$08 : STA.w SprTimerB, X
      %GotoAction(6)
      RTS
    +

    ; OW $2A trigger + Impa-follower gate live in Bank $6D to preserve Bank $30 headroom.
    %PlayAnimation(0, 0, 8)
    JSL Farore_IntroCheck2A_Long
    RTS
  }

  ; 01
  MoveUpTowardsFarore:
    JSL Farore_WalkUp2A_Long
    RTS

  ; 02
  MoveLeftTowardsFarore:
    JSL Farore_AlignX2A_Long
    RTS

  ; 03
  WaitAndMessage:
  {
    %PlayAnimation(1, 2, 8)
    LDA.b #$15
    JSL Sprite_ApplySpeedTowardsPlayer
    JSL Sprite_MoveVert
    LDA.w SprTimerA, X : BNE +
      STZ.b $2F
      LDA #$00 : STA InCutScene
if defined("CUTSCENE_DIRECTOR_DEFINED")
      PHX : PHY
      LDA.b #!CsEmote_Exclaim : LDY.b #$1C
      JSL CsDir_SpawnEmote|$800000
      PLY : PLX
endif
      ; Farore's greeting (msg $0E; IntroStart already requires Impa follower)
      %ShowUnconditionalMessage($0E)
      %GotoAction(4)
    +
    RTS
  }

  ; 04
  Farore_ProceedWithCutscene:
  {
    LDA.w SprTimerA, X : BNE ++
      LDA.b #$03 : STA.w SprFrame, X
      LDA.b #$08 : STA.w SprTimerB, X
      %GotoAction(5)
    ++
    RTS
  }

  ; 05
  FaroreFollowPlayer:
    JSL Farore_FollowNorthToGlade_Long
    RTS

  ; 06
  MakuArea_FaroreFollowPlayer:
    JSL Farore_SW80_FollowPlayer_Long
    RTS

  ; 07
  MakuArea_FaroreWaitForKydrog:
    JSL Farore_SW80_WaitForKydrog_Long
    RTS

  ; 08
  MakuArea_FaroreWatchAmbush:
  {
    %PlayAnimation(0, 0, 8)
    RTS
  }
}

; Extended $2A/SW $80 glade helpers live in Bank $6D ($6DD880-$6DDFFF), the
; free gap after GlaciaWitches (ends ~$6DD3D3) and the weather helper
; ($6DD800), below the reserved $6DE000-$6DFFFF (Data/resource_claims.json).
; Bank $30 must stay below $30F800 (KydrogBoss tail). The helpers never PHK/PLB:
; DBR stays $30 (low WRAM mirror) from Sprite_Farore_Long, and every external
; call uses JSL.
pushpc
org $6DD880 ; @manifest-org-bank=$6D
Farore_Bank6DGladeStart:

Farore_WalkUp2A_Long:
{
  LDA.w SprTimerB, X : BEQ .timeout
  LDA.b #WALKSPEED : NOP : STA.b $57

  ; Walk north/south using 16-bit POSY: Y=$0AF8 aligns onto the open dirt road
  ; cleanly below the signpost (20,14) and bushes when entering from the east
  ; T-junction/road (X >= $0540), else Y=$0AE4 in front of Farore ($0510, $0AD0).
  REP #$20
  LDA.w #$0AE4
  LDY.b $23 : CPY.b #$05 : BNE +
    LDY.b $22 : CPY.b #$40 : BCC +
      LDA.w #$0AF8
  +
  STA.b $00
  LDA.b $20 : SEC : SBC.b $00
  BPL .pos_dy
    EOR.w #$FFFF : INC A
  .pos_dy
  CMP.w #$0006 : BCC .aligned_y
  LDA.b $20 : CMP.b $00 : BCC .walk_down
    SEP #$20
    LDA.b #$08 : STA.b $49
    BRA .anim
  .walk_down
    SEP #$20
    LDA.b #$04 : STA.b $49
  .anim
  %PlayAnimation(6, 6, 8)
  RTL

  .aligned_y
  SEP #$20
  .timeout
  STZ.b $49
  LDA.b #$B4 : STA.w SprTimerB, X
  %GotoAction(2)
  %PlayAnimation(6, 6, 8)
  RTL
}

Farore_AlignX2A_Long:
{
  LDA.w SprTimerB, X : BEQ .timeout
  LDA.b #WALKSPEED : NOP : STA.b $57

  ; Align 16-bit POSX to $0518 (+/-1). The doorway Tile16s $0246 (17,6) and
  ; $0247 (18,6) leave a 16 px walkable gap at x=$0518..$0527; at POSX=$0518
  ; Link fits between the walls and POSX+8=$0520 lands in col 18, whose
  ; top-left Tile8 $01EF is the vanilla special-OW trigger ($0EDE49).
  REP #$20
  LDA.b $22 : SEC : SBC.w #$0518
  BPL .pos_dx
    EOR.w #$FFFF : INC A
  .pos_dx
  CMP.w #$0002 : BCC .aligned_x
  LDA.b $22 : CMP.w #$0518 : BCC .walk_right
    SEP #$20
    LDA.b #$02 : STA.b $49
    RTL
  .walk_right
    SEP #$20
    LDA.b #$01 : STA.b $49
    RTL

  .aligned_x
  SEP #$20
  .timeout
  STZ.b $49
  LDA.b #$20
  STA.w SprTimerA, X
  %PlayAnimation(0, 0, 8)
  %GotoAction(3)
  RTL
}

Farore_FollowNorthToGlade_Long:
{
  LDA #$01 : STA InCutScene
  LDA.b #WALKSPEED : NOP : STA.b $57
  ; Guide Link north ($49=$08) while keeping POSX inside [$0518..$0519], the
  ; doorway gap between $0246 (17,6) and $0247 (18,6) that reaches the $01EF
  ; trigger Tile8 (see Farore_AlignX2A_Long).
  LDA.b #$08 : STA.b $49
  REP #$20
  LDA.b $22 : CMP.w #$0518 : BCS .not_too_left
    SEP #$20
    LDA.b #$01 : STA.b $49
    BRA .x_centered
  .not_too_left
  CMP.w #$051A : BCC .x_ok16
    SEP #$20
    LDA.b #$02 : STA.b $49
    BRA .x_centered
  .x_ok16
  SEP #$20
  .x_centered
  %StartOnFrame(3)
  %PlayAnimation(3, 4, 8)

  LDA.b #$15
  JSL Sprite_ApplySpeedTowardsPlayer
  JSL Sprite_MoveVert

  LDA #$02 : STA $7EF3C5   ; (0 - intro, 1 - pendants, 2 - crystals)
  LDA #$01 : STA $B6       ; Set Story State
  JSL Sprite_LoadGfxProperties

  LDA.b $8A : CMP.b #$80 : BNE .stay_2a
    %GotoAction(6)
  .stay_2a
  RTL
}

Farore_SW80_FollowPlayer_Long:
{
  ; SW $80 Peaceful Beat Entry:
  ; Hand Link control as soon as he arrives (natively, $49 auto-move does not
  ; walk Link on SW $80), so he can walk freely under the canopy sunbeams while
  ; Farore walks ahead to (108, 336).
  LDA.b #$01 : STA.b $B6
  LDA.l InCutScene : BEQ .link_free
    STZ.b $49
    LDA.b #$00 : STA.l InCutScene : STA.w $02E4 : STA.w $0FFC
  .link_free
  ; Sync follower ring buffer onto SW $80 (LoadSpecialOverworld skips Follower_Initialize).
  LDA.l $7EF3CC : BEQ .follower_synced
    LDA.w $1A3C : CMP.b #$02 : BCS .do_sync_follower
    LDA.w $1A14 : CMP.b #$03 : BCC .follower_synced
  .do_sync_follower
    PHX
    JSL $099EFC ; vanilla Follower_Initialize (M=8, X=8; copies $20-$23, $2F, $EE)
    PLX
    STZ.w $02F9 ; FLWNODRAW = 0 so Impa draws immediately
  .follower_synced

  %StartOnFrame(3)
  %PlayAnimation(3, 4, 8)
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  CMP.w #$00EA : BCC .arrived_glade
    SEP #$20
    LDA.b #$EC : STA.w SprYSpeed, X
    STZ.w SprXSpeed, X
    JSL Sprite_MoveVert
    RTL

  .arrived_glade
  SEP #$20
  STZ.w SprYSpeed, X
  STZ.w SprXSpeed, X
  LDA.b #$E8 : STA.w SprY, X : LDA.b #$00 : STA.w SprYH, X
  LDA.b #$6C : STA.w SprX, X : LDA.b #$00 : STA.w SprXH, X
  LDA.b #$02 : STA.b $B6
  ; Guarantee Link is free once Farore reaches the Maku Tree (~2 s walk),
  ; even if the walk-in never crossed Y=$01D4.
  STZ.b $49
  LDA.b #$00 : STA.l InCutScene : STA.w $02E4 : STA.w $0FFC
  STZ.w SprFrame, X : STZ.w SprTimerB, X
  %GotoAction(7)
  RTL
}

Farore_SW80_WaitForKydrog_Long:
{
  ; Peaceful Beat in SW $80: Link is free to explore the glade & critters.
  ; Pressing A beside Farore ends the peaceful beat and cues the ambush.
  LDA.l KydrogFaroreRemoved : BEQ +
    STZ.w SprState, X
    RTL
  +
  LDA.w $02E4 : BNE .hold_still
  LDA.b $F6 : BPL .hold_still

  REP #$20
  LDA.b $22 : SEC : SBC.w #$006C
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0024 : BCS .far
  LDA.b $20 : SEC : SBC.w #$00E8
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0028 : BCS .far
    SEP #$20
    BRA .trigger_ambush
  .far
  SEP #$20

.hold_still
  %PlayAnimation(0, 0, 8)
  RTL

.trigger_ambush
  ; Position Farore ($006C), Link ($0084), and Impa ($009A) across the clearing
  ; directly below the Maku Tree (Y=$00E8) so the Maku Tree stays visible and
  ; the south lane is open for Kydrog and single-file Stalfos to march north.
  ; Freeze Link with $02E4/$0FFC only: InCutScene would clamp all input
  ; ($0083F8) and Kydrog clears it again before message $21.
  LDA.b #$01 : STA.w $02E4 : STA.w $0FFC
  STZ.b $49
  LDA.b #$02 : STA.b $2F ; Link faces south
  REP #$20
  LDA.w #$0084 : STA.b $22 ; Link X = 132 ($0084)
  LDA.w #$00E8 : STA.b $20 ; Link Y = 232 ($00E8)
  SEP #$20
  LDA.l $7EF3CC : CMP.b #$01 : BNE .no_impa_stage
    STZ.w $02CF : STZ.w $02D3 : STZ.w $02D0 : STZ.w $02D6 : STZ.w $02F9
    LDA.b #$E8 : STA.w $1A00 : STZ.w $1A14              ; Impa Y = $00E8 (232)
    LDA.b #$9A : STA.w $1A28 : STZ.w $1A3C              ; Impa X = $009A (154)
    STZ.w $1A50                                         ; altitude 0
    LDA.b #$09 : STA.w $1A64                            ; prio 2 ($08) | face south ($01)
  .no_impa_stage

  LDY.b #$0F
  .find_kydrog
    LDA.w SprState, Y : CMP.b #$09 : BNE .next_slot
    LDA.w SprType, Y : CMP.b #Sprite_KydrogNPC : BNE .next_slot
      LDA.b #$01 : STA.w SprMiscE, Y
      BRA .cued
    .next_slot
    DEY : BPL .find_kydrog
  .cued
  STZ.w SprFrame, X : STZ.w SprTimerB, X
  %GotoAction(8)
  RTL
}

; Smooth vertical overworld camera pan on SW $80 (Maku Tree dialogue pan &
; optional Kydrog glade ambush; tail-called from SpecialOverworld_NormalizeModule09
; at $02A5D3 before OverworldHandleTransitions -> OverworldHandleMapScroll ->
; PPU scroll copy -> Sprite_Main -> LinkOAM_Main).
; GladeCameraTargetY ($7E02B9) holds target_y_cam / 2 (0 = off).
GladeAmbush_TickCameraPan_Long:
{
  LDA.l GladeCameraTargetY : BNE +
    RTL
  +
  LDA.b $10 : CMP.b #$09 : BNE .clear_and_exit
  LDA.b $11 : BNE .clear_and_exit
  LDA.b $8A : CMP.b #$80 : BEQ .active
.clear_and_exit
  LDA.b #$00 : STA.l GladeCameraTargetY
  RTL

.active
  PHB
  LDA.b #$02 : PHA : PLB
  REP #$20
  LDA.l GladeCameraTargetY : AND.w #$00FF : ASL A : STA.b $0C
  STZ.b $04
  LDA.w #$0002 : STA.b $02

.step
  LDA.b $E8 : CMP.b $0C : BNE +
    BRL .done_steps
  +
  BCC .step_south

.step_north
  CMP.w $0600 : BNE +
    STZ.w $0624 : STZ.w $0626
    BRL .done_steps
  +
  DEC A : STA.b $E8
  DEC.b $04
  LDA.w $061A : DEC A : STA.w $061A
  INC A : INC A : STA.w $0618
  LDA.w $0624 : INC A : STA.w $0624
  CMP.w #$0010 : BMI .north_no_stripe
    SEC : SBC.w #$0010 : STA.w $0624
    LDA.w $0416 : ORA.w #$0008 : STA.w $0416
  .north_no_stripe
  LDA.w #$0000 : SEC : SBC.w $0624 : STA.w $0626
  BRA .next_step

.step_south
  CMP.w $0602 : BNE +
    STZ.w $0624 : STZ.w $0626
    BRA .done_steps
  +
  INC A : STA.b $E8
  INC.b $04
  LDA.w $061A : INC A : STA.w $061A
  INC A : INC A : STA.w $0618
  LDA.w $0626 : INC A : STA.w $0626
  CMP.w #$0010 : BMI .south_no_stripe
    SEC : SBC.w #$0010 : STA.w $0626
    LDA.w $0416 : ORA.w #$0004 : STA.w $0416
  .south_no_stripe
  LDA.w #$0000 : SEC : SBC.w $0626 : STA.w $0624

.next_step
  DEC.b $02 : BEQ +
    BRL .step
  +

.done_steps
  LDA.b $04 : STA.w $069E
  BEQ .exit
  LDX.b $8C : CPX.b #$97 : BEQ .exit
  CPX.b #$9D : BEQ .exit
  STZ.b $00
  LSR A : ROR.b $00
  CMP.w #$7000 : BCC +
    ORA.w #$F000
  +
  STA.b $06
  LDA.w $0622 : CLC : ADC.b $00 : STA.w $0622
  LDA.b $E6 : ADC.b $06 : STA.b $E6

.exit
  SEP #$30
  PLB
  RTL
}

; =========================================================
; Beat 25 Master Sword Pedestal Handoff Controller (Bank $6D)
; Post-D7 (GameState >= !GameState_FaroreRescued) + all 3 Pendants ($7EF374 & $07 == $07).
; Farore reclaims her power from the Meadow Blade; Link pulls the Master Sword
; (SwordStoryBlade = 4 once Sword >= 4, preserving SwordSlotFlags heavy sword).
; Messages !FaroreMsg_Beat25Handoff ($02C8) and !FaroreMsg_Beat25Post ($02C9),
; text pack #1 (scawful 2026-12-09).
; Entry/Exit: M = 8, X = 8, DBR preserved ($30 from Sprite_Farore_*).
; =========================================================
Farore_Beat25Pedestal_Prep_Long:
{
  LDA.l GameState : CMP.b #!GameState_FaroreRescued : BCC .despawn
  LDA.l Pendants : AND.b #$07 : CMP.b #$07 : BNE .despawn
    ; Harmless at the pedestal: a harmful Farore knocks Link back on contact
    ; ($4D=1), so the solicited Beat 25 talk never fires (LakeSNES 2026-12-09).
    %SetHarmless(1)
    LDA.l StoryProgress : AND.b #!Story_MasterSword : BNE .already_done
      LDA.b #!FaroreAction_PedestalWait : STA.w SprAction, X
      STZ.w SprFrame, X
      STZ.w SprTimerA, X
      RTL
  .already_done
    LDA.b #!FaroreAction_PedestalDone : STA.w SprAction, X
    STZ.w SprFrame, X
    RTL
  .despawn
  STZ.w SprState, X
  RTL
}

Farore_Beat25Pedestal_Main_Long:
{
  LDA.l GameState : CMP.b #!GameState_FaroreRescued : BCC .despawn
  LDA.l Pendants : AND.b #$07 : CMP.b #$07 : BEQ .gated_ok
.despawn
  STZ.w SprState, X
  RTL

.gated_ok
  LDA.w SprAction, X
  CMP.b #!FaroreAction_PedestalChan : BEQ .channel
  CMP.b #!FaroreAction_PedestalDone : BNE + : JMP .done_state : +

  ; Wait state ($09): stand by pedestal, greet Link on talk
  %PlayAnimation(0, 0, 8)
  LDA.l StoryProgress : AND.b #!Story_MasterSword : BNE .to_done
  LDY.b #(!FaroreMsg_Beat25Handoff>>8)
  LDA.b #(!FaroreMsg_Beat25Handoff&$FF)
  JSL Sprite_ShowSolicitedMessage : BCS + : RTL : +
if defined("CUTSCENE_DIRECTOR_DEFINED")
    LDA.b #(CsScript_Beat25_Pedestal&$FF)      : STA.b $00
    LDA.b #((CsScript_Beat25_Pedestal>>8)&$FF) : STA.b $01
    LDA.b #(CsScript_Beat25_Pedestal>>16)      : STA.b $02
    JSL CsDir_StartScript|$800000
endif
    LDA.b #$28 : STA.w SprTimerA, X
    LDA.b #!FaroreAction_PedestalChan : STA.w SprAction, X
    RTL

.channel
  %PlayAnimation(1, 2, 8)
if defined("CUTSCENE_DIRECTOR_DEFINED")
  LDA.l CsDir_Active : BNE .exit
endif
  LDA.w SprTimerA, X : BNE .exit
    LDA.b #$1B : STA.l $7E012F              ; centered blessing/puzzle chime SFX3.$1B (SFX3.$27 is Song of Time)
    LDA.l StoryProgress : ORA.b #!Story_MasterSword : STA.l StoryProgress
    ; Canon Beat 25: if Link already holds Master Sword (Lv4), align story-blade
    ; slot to 4 while leaving SwordSlotFlags ($7EF3BD) heavy-sword bits untouched.
    LDA.l Sword : CMP.b #$04 : BCC .to_done
      LDA.b #$04 : STA.l SwordStoryBlade
  .to_done
  LDA.b #!FaroreAction_PedestalDone : STA.w SprAction, X
  STZ.w SprFrame, X
  RTL

.done_state
  %PlayAnimation(0, 0, 8)
  LDY.b #(!FaroreMsg_Beat25Post>>8)
  LDA.b #(!FaroreMsg_Beat25Post&$FF)
  JSL Sprite_ShowSolicitedMessage
  .exit
  RTL
}

; OW $2A (Farore's Clearing) trigger + Impa-follower gate (Bank $6D; M=8, X=8).
; Grabs Link on entering the clearing or east T-junction ($04D0..$05FF, $0A98..$0B37)
; so he cannot walk east behind the Wayward ($23) Stalfos guards. If Impa is not
; following ($7EF3CC != #$01), Farore shows $0289 and nudges Link safely outside.
Farore_IntroCheck2A_Long:
{
  LDA.b #$00 : STA.l InCutScene : STA.w $02E4
  LDA.l GameState : CMP.b #$02 : BCS .wait_outside
  REP #$20
  LDA.b $22 : SEC : SBC.w #$04D0 : CMP.w #$0130 : BCS .wait_outside16
  LDA.b $20 : SEC : SBC.w #$0A98 : CMP.w #$00A0 : BCS .wait_outside16
    SEP #$20
    LDA.l $7EF3CC : CMP.b #$01 : BNE .need_impa
    LDA.b #$01 : STA.l InCutScene
    STZ.b $49
    LDA.b #$B4 : STA.w SprTimerB, X ; 3s safety timeout for scripted walk
    %GotoAction(1)
    RTL
.need_impa
  %ShowUnconditionalMessage($0289)
  REP #$20
  LDA.b $22 : CMP.w #$0520 : BCS .nudge_south
    LDA.w #$04C4 : STA.b $22         ; open grass west of clearing trigger
    SEP #$20
    LDA.b #$04 : STA.b $2F           ; face west
    RTL
.nudge_south
  LDA.w #$0590 : STA.b $22           ; open south dirt road below T-junction
  LDA.w #$0B40 : STA.b $20
  SEP #$20
  LDA.b #$02 : STA.b $2F             ; face south
  RTL
.wait_outside16
  SEP #$20
.wait_outside
  RTL
}

assert pc() <= $6DDF00, "Farore Bank $6D helpers crossed Weather_ResolveEffective_Bank6D ($6DDF00)"
pullpc

Sprite_Farore_Draw:
{
if !ENABLE_D8_FARORE_GRAPHICS == 1
  LDA.w SprSubtype, X : CMP.b #D8Farore_Subtype : BNE .not_d8_companion
    JSL D8Farore_Draw
    RTS
.not_d8_companion
  JSL D8Farore_HideInBossArena : BCC + : RTS : +
endif
  JSL Sprite_PrepOamCoord
  JSL Sprite_OAM_AllocateDeferToPlayer

  LDA $0DC0, X : CLC : ADC $0D90, X : TAY;Animation Frame
  LDA .start_index, Y : STA $06

  PHX
  LDX .nbr_of_tiles, Y ;amount of tiles -1
  LDY.b #$00
  .nextTile

  PHX ; Save current Tile Index?
  TXA : CLC : ADC $06 ; Add Animation Index Offset
  PHA ; Keep the value with animation index offset?

  ASL A : TAX

  REP #$20

  LDA $00 : CLC : ADC .x_offsets, X : STA ($90), Y
  AND.w #$0100 : STA $0E
  INY
  LDA $02 : CLC : ADC .y_offsets, X : STA ($90), Y
  CLC : ADC #$0010 : CMP.w #$0100
  SEP #$20
  BCC .on_screen_y

  LDA.b #$F0 : STA ($90), Y ;Put the sprite out of the way
  STA $0E
  .on_screen_y

  PLX ; Pullback Animation Index Offset (without the *2 not 16bit anymore)
  INY
  LDA .chr, X
if !ENABLE_D8_FARORE_GRAPHICS == 1
  JSL D8Farore_RemapTile
endif
  STA ($90), Y
  INY
  LDA .properties, X
if !ENABLE_D8_FARORE_GRAPHICS == 1
  JSL D8Farore_RemapPalette
endif
  STA ($90), Y

  PHY

  TYA : LSR #2 : TAY

  LDA .sizes, X : ORA $0F : STA ($92), Y ; store size in oam buffer

  PLY : INY

  PLX : DEX : BPL .nextTile

  PLX

  RTS

  .start_index
    db $00, $02, $04, $06, $08, $0A, $0C, $0E
  .nbr_of_tiles
    db 1, 1, 1, 1, 1, 1, 1, 1
  .x_offsets
    dw 0, 0
    dw 0, 0
    dw 0, 0
    dw 0, 0
    dw 0, 0
    dw 0, 0
    dw 0, -1
    dw 0, 1
  .y_offsets
    dw -8, 4
    dw -8, 4
    dw 4, -8
    dw 4, -8
    dw 4, -7
    dw -8, 4
    dw 4, -7
    dw 4, -7
  .chr
    db $A8, $AA
    db $A8, $88
    db $AA, $A8
    db $8C, $8A
    db $8C, $8A
    db $8A, $AC
    db $AA, $86
    db $AA, $86
  .properties
    db $3B, $3B
    db $3B, $7B
    db $3B, $3B
    db $3B, $3B
    db $7B, $3B
    db $3B, $3B
    db $3B, $7B
    db $3B, $3B
  .sizes
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02
}
