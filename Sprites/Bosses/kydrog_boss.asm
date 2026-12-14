; =========================================================
;  Kydrog Boss
; =========================================================

!SPRID              = Sprite_KydrogBoss
!NbrTiles           = 14  ; Most OAM pieces in a frame, minus one (reserves 15)
!Harmless           = 00  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 00  ; Number of Health the sprite have
!Damage             = 00  ; (08 is a whole heart), 04 is half heart
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 00  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 01 = small shadow, 00 = no shadow
!Shadow             = 00  ; 00 = don't draw shadow (all 15 reserved slots used by frame 10)
!Palette            = 00  ; Unused in this KydrogBoss (can be 0 to 7)
!Hitbox             = 03  ; 00 to 31, can be viewed in sprite draw tool
!Persist            = 00  ; 01 = your sprite continue to live offscreen
!Statis             = 00  ; 00 = is sprite is alive?, (kill all enemies room)
!CollisionLayer     = 00  ; 01 = will check both layer for collision
!CanFall            = 00  ; 01 sprite can fall in hole, 01 = can't fall
!DeflectArrow       = 00  ; 01 = deflect arrows
!WaterSprite        = 00  ; 01 = can only walk shallow water
!Blockable          = 00  ; 01 = can be blocked by link's shield?
!Prize              = 00  ; 00-15 = the prize pack the sprite will drop from
!Sound              = 00  ; 01 = Play different sound when taking damage
!Interaction        = 00  ; ?? No documentation
!Statue             = 00  ; 01 = Sprite is statue
!DeflectProjectiles = 00  ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 00  ; 01 = Impervious to arrows
!ImpervSwordHammer  = 00  ; 01 = Impervious to sword and hammer attacks
!Boss               = $01  ; 00 = normal sprite, 01 = sprite is a boss

%Set_Sprite_Properties(Sprite_KydrogBoss_Prep, Sprite_KydrogBoss_Long)

!ConsecutiveHits       = SprMiscC ; per-sprite slot ($0DE0,X) - zero ZP conflict
!KydrogPhase           = SprMiscB ; per-sprite slot ($0DB0,X) - avoids $7A Goldstar collision
!WalkSpeed             = 10       ; 0x01
!KydrogRescueStage     = SprMiscF ; cleared on prep and death; no reader (rescue text: d7_farore_rescue.asm)
!Kydrog_InterventionMsg = $FFFF   ; sentinel: $02CA Meadow Blade line awaits scawful's dialogue OK
!Kydrog_DeathRiseFrames = $60     ; 96 frames ascending spirit beat before vanilla explosion
!Kydrog_RiseCeilingY    = 40      ; head top stays at screen y >= 40 (HUD meter ends at y 34)

Sprite_KydrogBoss_Long:
{
  %BossLong_DefeatedRemnant()
  PHB : PHK : PLB
  JSL Kydrog4bpp_EnsureBossLoaded|$800000
  JSR Sprite_KydrogBoss_Draw ; Call the draw code
  JSR Sprite_CheckIfFrozen
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    JSR Sprite_KydrogBoss_CheckIfDead
    JSR Sprite_KydrogBoss_Main
  .SpriteIsNotActive
  PLB
  RTL
}

Sprite_KydrogBoss_CheckIfDead:
{
  JSL KydrogBoss_CheckIfDeadLong
  RTS
}

Sprite_KydrogBoss_Prep:
{
  %BossPrep_DefeatedRemnant()
  PHB : PHK : PLB
  JSL Kydrog4bpp_EnsureBossLoaded|$800000
  STZ.w !KydrogPhase, X
  STZ.w !ConsecutiveHits, X
  STZ.w SprMiscD, X
  STZ.w !KydrogRescueStage, X
  STZ.w SprMiscG, X ; freeze timer armed flag

  LDA.b #$A0 : STA.w SprHealth, X ; health
  LDA.b #$80 : STA.w SprDefl, X

  LDA.b #$03 : STA.w SprHitbox, X ; hitbox settings
  LDA.b #$07 : STA.w SprBump, X ; bump damage type
  LDA.w SprGfxProps, X : AND.b #$BF : STA.w SprGfxProps, X ; Not invincible

  JSR KydrogBoss_Set_Damage ; Set the damage table

  %SetSpriteSpeedX(15)
  %SetSpriteSpeedX(15)
  %SetHarmless(00)

  LDA #$80 : STA.w SprTimerD, X ; intro timer
  PLB
  RTL
}

pushpc
org $1ECD97
  LDA.b #$0A
pullpc

; Within 32 px on both axes: taunt instead of walking. Sprite_DirectionToFacePlayer
; leaves signed deltas in $0E (y) / $0F (x) and |dy| in $0FB5; the old check
; compared the signed bytes, so it fired only when Link was below-right.
macro StopIfTooClose()
  JSR Kydrog_LinkWithin32 : BCS +
  LDA.b #$20 : STA.w SprTimerD, X ; set timer E to 0x20
  %GotoAction(7)
  RTS
+
endmacro

; Carry clear when Link is within 32 px of Kydrog on both axes.
; Reads Sprite_DirectionToFacePlayer's results ($0FB5 = |dy|, $0F = dx).
Kydrog_LinkWithin32:
{
  LDA.w $0FB5 : CMP.b #$20 : BCS .far
  LDA.b $0F : BPL .pos_x
    EOR.b #$FF : INC A
  .pos_x
  CMP.b #$20
  .far
  RTS
}

RandomStalfosOffspring:
{
  JSL GetNumberSpawnStalfos
  ; Scale active Stalfos cap by phase (Phase 0: 3, Phase 1: 4, Phase 2: 5)
  LDA.w !KydrogPhase, X : CLC : ADC.b #$03
  CMP.b #$06 : BCC + : LDA.b #$05 : +
  PHA
  LDA.b $00
  CMP 1, S
  PLA
  BCS .too_many_stalfos
    JSL GetRandomInt : AND.b #$3F : BNE +
      PHX : JSR Sprite_Offspring_Spawn : PLX
    +
    JSL GetRandomInt : AND.b #$3F : BNE ++
      PHX : JSR Sprite_Offspring_SpawnHead : PLX
    ++
  .too_many_stalfos
  RTS
}

; $08 = hop height, $09 = speed for Sprite_BounceTowardPlayer. Every phase
; sets both: phase 0 used to inherit scratch left by the draw ($08 = OAM
; priority bits) and by other sprites ($09), so its hops were erratic.
BounceBasedOnPhase:
{
  LDA.w !KydrogPhase, X : BEQ .phase_zero
    CMP.b #$01 : BEQ .phase_one
      LDA.b #$14 : STA.b $08 : LDA.b #$28 : STA.b $09
      BRA .bounce
  .phase_one
    LDA.b #$10 : STA.b $08 : LDA.b #$20 : STA.b $09
    BRA .bounce
  .phase_zero
    LDA.b #$0C : STA.b $08 : LDA.b #$18 : STA.b $09
  .bounce
    JSL Sprite_BounceTowardPlayer
  RTS
}

KydrogBoss_DoMovement:
{
  PHX
  JSL Sprite_CheckDamageFromPlayer
  %DoDamageToPlayerSameLayerOnContact()
  PLX

  JSL Sprite_DamageFlash_Long
  JSR BounceBasedOnPhase
  ; Sprite_Move has no wall test: bounce off walls so Kydrog (and the heart
  ; container that drops where he dies) stays on the arena floor.
  JSL Sprite_BounceFromTileCollision

  JSR RandomStalfosOffspring

  %GotoAction(1)
  RTS
}

Sprite_KydrogBoss_Main:
{
  LDA.w SprAction, X
  JSL JumpTableLocal

  dw KydrogBoss_Init          ; 00
  dw KydrogBoss_WalkState     ; 01
  dw KydrogBoss_WalkForward   ; 02
  dw KydrogBoss_WalkLeft      ; 03
  dw KydrogBoss_WalkRight     ; 04
  dw KydrogBoss_WalkBackward  ; 05
  dw KydrogBoss_TakeDamage    ; 06
  dw KydrogBoss_TauntPlayer   ; 07
  dw KydrogBoss_SummonStalfos ; 08
  dw KydrogBoss_Death         ; 09

  dw KydrogBoss_Ascend             ; 0A
  dw KydrogBoss_Descend            ; 0B
  dw KydrogBoss_Abscond            ; 0C
  dw KydrogBoss_FaroreIntervention ; 0D

  KydrogBoss_Init:
  {
    %StartOnFrame(15)
    %PlayAnimation(15, 16, 8) ; Arms Crossed Animation
    ; JSR SetupMovieEffect
    ; JSR MovieEffect
    ; LDX.b #$00
    LDA.w SprTimerD, X : BNE +
      %GotoAction(1) ; Goto KydrogBoss_WalkState
    +
    RTS
  }

  KydrogBoss_WalkState:
  {
    JSR CheckForNextPhase
    LDA.w SprMiscA, X : BEQ .not_flashing
      LDA.b #$20 : STA.w SprTimerD, X
      %GotoAction(6) ; Goto KydrogBoss_TakeDamage
      RTS
    .not_flashing

    JSL GetRandomInt : AND.b #$0F : BNE .not_taunting
      LDA.b #$10 : STA.w SprTimerD, X
      %GotoAction(8) ; Goto KydrogBoss_TauntPlayer
      RTS
    .not_taunting

    ; Phase 1+: wire slam (Ascend/Descend). Phase 0 teaches walk/summons only.
    LDA.w !KydrogPhase, X : BEQ .no_slam
      JSL GetRandomInt : AND.b #$1F : BNE .no_slam
        LDA.b #$28 : STA.w SprTimerD, X
        STZ.w !ConsecutiveHits, X
        %GotoAction($0A) ; KydrogBoss_Ascend
        RTS
    .no_slam

    LDA #$50 : STA.b $09
    JSL Sprite_DirectionToFacePlayer
    TYA : CMP.b #$02 : BCC .WalkRight
    .WalkForward
      %StopIfTooClose()
      JSL Sprite_IsBelowPlayer : TYA : BNE .WalkBackwards
        %GotoAction(2) ; Goto KydrogBoss_WalkForward
        RTS
      .WalkBackwards
      %GotoAction(5) ; Goto KydrogBoss_WalkBackwards
      RTS

    .WalkRight
      %StopIfTooClose()
      JSL Sprite_IsToRightOfPlayer : TYA : BNE .WalkLeft
        %GotoAction(4)
        RTS
      .WalkLeft
      %GotoAction(3) ; Goto KydrogBoss_WalkLeft
      RTS
  }

  KydrogBoss_WalkForward:
  {
    %PlayAnimation(0, 2, 8)
    JSR KydrogBoss_DoMovement
    RTS
  }

  KydrogBoss_WalkLeft:
  {
    %PlayAnimation(3, 5, 8)
    JSR KydrogBoss_DoMovement
    RTS
  }

  KydrogBoss_WalkRight:
  {
    %PlayAnimation(6, 8, 8)
    JSR KydrogBoss_DoMovement
    RTS
  }

  KydrogBoss_WalkBackward:
  {
    %PlayAnimation(9, 11, 8)
    JSR KydrogBoss_DoMovement
    RTS
  }

  KydrogBoss_TakeDamage: ;0x06
  {
    %StartOnFrame(12)
    %PlayAnimation(12, 14, 8)

    INC.w !ConsecutiveHits, X
    LDA.w !ConsecutiveHits, X : CMP.b #$10 : BCC .continue
      STZ.w !ConsecutiveHits, X
      ; SFX3.28
      LDA.b #$28 : JSL $0DBB8A  ; SpriteSFX_QueueSFX3WithPan
      %GotoAction($0A) ; Goto KydrogBoss_Ascend
      JSL Sprite_KillFriends
      RTS
    .continue

    PHX
    JSL Sprite_CheckDamageFromPlayer
    %DoDamageToPlayerSameLayerOnContact()
    PLX

    JSL Sprite_DamageFlash_Long
    JSR RandomStalfosOffspring
    LDA.w SprTimerD, X : BNE +
      %GotoAction(1)
    +

    JSL GetRandomInt : AND.b #$1F : BNE ++
      ; SFX3.28
      LDA.b #$28 : JSL $0DBB8A  ; SpriteSFX_QueueSFX3WithPan
      %GotoAction($0A) ; Goto KydrogBoss_Ascend
    ++

    RTS
  }

  KydrogBoss_TauntPlayer: ;0x07
  {
    %StartOnFrame(15)
    %PlayAnimation(15, 16, 8) ; Arms Crossed Animation
    PHX
    JSL Sprite_CheckDamageFromPlayer
    %DoDamageToPlayerSameLayerOnContact()
    PLX

    JSL Sprite_DamageFlash_Long
    LDA.w SprTimerD, X : BNE .continue_timer
      LDA.b #$20 : STA.w SprTimerD, X ; set timer E to 0x20
      %GotoAction(8)
    .continue_timer
    RTS
  }

  KydrogBoss_SummonStalfos: ;0x08
  {
    %StartOnFrame(17)
    %PlayAnimation(17, 17, 10)
    PHX
    JSL Sprite_CheckDamageFromPlayer
    %DoDamageToPlayerSameLayerOnContact()
    PLX

    JSL Sprite_DamageFlash_Long

    JSR RandomStalfosOffspring

    LDA.w SprTimerD, X : BNE +
      JSR Kydrog_ThrowBoneAtPlayer
      %GotoAction(1)
    +
    RTS
  }

  KydrogBoss_Death: ;0x09
  {
    JSL KydrogBoss_DeathSpiritLong
    RTS
  }

  KydrogBoss_FaroreIntervention: ;0x0D
  {
    JSL KydrogBoss_FaroreInterventionLong
    RTS
  }

  ; The rescue text runs in the crystal ceremony (Dungeons/d7_farore_rescue.asm).

  ; Replaces the crystal store in Ancilla3E_RisingCrystal ($08CC48), which
  ; runs on the single frame the crystal is collected: after the heart
  ; container pickup, before Module07_18 and any save. For the D7 crystal it
  ; also raises GameState to FaroreRescued (never lowers it).
  ; Entry/exit: M=8, X=8 (X = $040C>>1, untouched), A = Crystals | prize mask.
  KydrogBoss_D7CrystalCommit:
  {
    STA.l Crystals
    PHA
    LDA.l $7E040C : CMP.b #$18 : BNE .done ; D7 dungeon slot
    LDA.l Crystals : AND.b #!Crystal_D7_DragonShip : BEQ .done
    LDA.l GameState : CMP.b #!GameState_FaroreRescued : BCS .done
      LDA.b #!GameState_FaroreRescued : STA.l GameState
    .done
    PLA
    RTL
  }

  pushpc
  org $08CC48 ; Ancilla3E_RisingCrystal crystal store (STA.l $7EF37A)
    JSL KydrogBoss_D7CrystalCommit
  pullpc

  KydrogBoss_Ascend: ; 0x0A
  {
    %StartOnFrame(17)
    %PlayAnimation(17, 17, 10)

    JSR RandomStalfosOffspring

    ; Increase the Z for a bit until he is off screen
    LDA.w SprHeight, X : CLC : ADC.b #$04
    STA.w SprHeight, X : CMP.b #$B0 : BCC .not_off_screen
      LDA #$40 : STA.w SprTimerD, X
      %GotoAction($0B)
    .not_off_screen

    RTS
  }

  KydrogBoss_Descend:
  {
    %StartOnFrame(17)
    %PlayAnimation(17, 17, 10)

    JSR RandomStalfosOffspring

    LDA.w SprTimerD, X : BEQ .no_track_player

    LDA $20 : STA.w SprY, X
    LDA $22 : STA.w SprX, X
    ; PHX : JSL $01F3EC : PLX ; Light Torch

    LDA.w SprTimerD, X : BNE .wait_a_second
    .no_track_player

    ; Decrease the Z for a bit until he is at level with Link
    LDA.w SprHeight, X : SEC : SBC.b #$04 : STA.w SprHeight, X
    CMP.b #$04 : BCS .not_off_screen
      %GotoAction(1)
    .not_off_screen

    .wait_a_second
    RTS
  }

  ; Action $0C was an unused dash (its entry in WalkState is commented out)
  ; that wrote its speeds to direct page (.b SprXSpeed etc.), not the sprite tables.
  ; Kept as a jump-table slot that returns to walking.
  KydrogBoss_Abscond: ; 0x0C
  {
    %GotoAction(1)
    RTS
  }
}

CheckForNextPhase:
{
  ; Phase transitions are evaluated atomically in KydrogBoss_CheckIfDeadLong
  ; before death check so lethal hits never skip Phase 1 or Phase 2.
  RTS
}

; =========================================================
; Expanded Sprite Bank $30 tail ($30FC80-$30FFFF; WRAM-mirroring < $40)
; Keeps Bank $31 headroom free while staying clear of Bank $30 sprite stream.
; =========================================================
pushpc
org $30FC80

; Entry: M=8, X=8, DBR=$31, X = Kydrog slot.
KydrogBoss_CheckIfDeadLong:
{
  LDA.w SprAction, X : CMP.b #$09 : BNE +
    RTL
  +
  ; Clamp wrapped/negative health to 0
  LDA.w SprHealth, X : CMP.b #$C3 : BCC .health_nonneg
    LDA.b #$00 : STA.w SprHealth, X
  .health_nonneg

  LDA.w !KydrogPhase, X
  BNE .check_phase_one
    ; Phase 0 -> Phase 1 at <= $40 HP (never skipped even on lethal burst)
    LDA.w SprHealth, X : CMP.b #$41 : BCC .enter_phase_one
      RTL
    .enter_phase_one
    LDA.b #$01 : STA.w !KydrogPhase, X
    LDA.b #$80 : STA.w SprHealth, X
    LDA.b #$07 : STA.w SprAction, X ; KydrogBoss_TauntPlayer
    LDA.b #$48 : STA.w SprTimerD, X
    STZ.w !ConsecutiveHits, X
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    INC.w SprFlash, X
    LDA.b #$28 : JSL $0DBB8A ; SpriteSFX_QueueSFX3WithPan
    RTL

  .check_phase_one
  CMP.b #$01 : BNE .check_final_death
    ; Phase 1 -> Phase 2 via Farore Intervention ($0D) at <= $40 HP
    LDA.w SprHealth, X : CMP.b #$41 : BCC .enter_phase_two
      RTL
    .enter_phase_two
    LDA.b #$02 : STA.w !KydrogPhase, X
    LDA.b #$80 : STA.w SprHealth, X
    LDA.b #$0D : STA.w SprAction, X ; KydrogBoss_FaroreIntervention
    LDA.b #$78 : STA.w SprTimerD, X
    STZ.w !KydrogRescueStage, X
    STZ.w SprMiscD, X
    STZ.w !ConsecutiveHits, X
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    %SetHarmless(1)
    LDA.w SprDefl, X : ORA.b #$04 : STA.w SprDefl, X
    LDA.b #$2A : STA.w $012F ; Awakening sparkle/warp chime
    RTL

  .check_final_death
  LDA.w SprHealth, X : BNE .still_alive
    ; Keep SprState == $09 during ascending spirit beat (#!Kydrog_DeathRiseFrames);
    ; KydrogBoss_DeathSpiritLong hands off to SprState=$04 when SprTimerA expires.
    LDA.b #$09 : STA.w SprAction, X
    STZ.w $0D90, X
    STZ.w !KydrogRescueStage, X
    STZ.w SprMiscD, X
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    %SetHarmless(1)
    LDA.w SprDefl, X : ORA.b #$04 : STA.w SprDefl, X
    LDA.b #!Kydrog_DeathRiseFrames : STA.w SprTimerA, X
    PHX : JSL Sprite_KillFriends : PLX
    LDA.b #$28 : JSL $0DBB8A ; SpriteSFX_QueueSFX3WithPan
  .still_alive
  RTL
}

; Action $0D: Farore intervenes mid-fight, awakening the Meadow Blade before Phase 2.
; Entry: M=8, X=8, X = Kydrog slot.
KydrogBoss_FaroreInterventionLong:
{
  PHB : PHK : PLB
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  LDA.b #$0C : STA.w SprFrame, X ; stunned/recoil pose

  ; Gentle emerald/gold aura flicker
  LDA.b $1A : LSR #2 : AND.b #$03 : STA.w SprFlash, X

  LDA.w SprMiscD, X : BNE .beat_running
    LDA.b #$01 : STA.w SprMiscD, X
if defined("CUTSCENE_DIRECTOR_DEFINED")
    PHX : PHY
    LDA.b #$14 : LDX.b #$10 : LDY.b #$5F ; 20f tremor + 16f emerald Farore pulse
    JSL CsDir_TriggerFx|$800000
    LDA.b #!CsEmote_Sparkle : LDY.b #$38 : LDX.b #!CsSlot_Link
    JSL CsDir_SpawnEmote|$800000
    PLY : PLX
endif
    if !Kydrog_InterventionMsg != $FFFF
      PHX
      LDA.b #!Kydrog_InterventionMsg : LDY.b #!Kydrog_InterventionMsg>>8
      JSL $05E219 ; Sprite_ShowMessageUnconditional
      PLX
    endif
  .beat_running

  ; Emit emerald/gold sparkle bursts around Link's coordinates every 8 frames.
  LDA.w SprTimerD, X : AND.b #$07 : BNE .no_sparkle
    JSR KydrogBoss_SpawnSparkleNearLink
  .no_sparkle

  LDA.w SprTimerD, X : BNE .wait_timer
    ; End intervention beat -> Meadow Blade tell: denser sword damage + Phase 2 rush
    LDA.w SprDefl, X : AND.b #$FB : STA.w SprDefl, X
    %SetHarmless(0)
    STZ.w SprFlash, X
    STZ.w SprMiscD, X
    JSR KydrogBoss_Set_Damage_Phase2
    LDA.b #$05 : STA.w SprBump, X ; Phase 2 contact class step-down from intro 7
    LDA.b #$01 : STA.w SprAction, X ; KydrogBoss_WalkState
    LDA.b #$1B : STA.w $012F ; Chime ready for Phase 2
  .wait_timer
  PLB
  RTL
}

; Action $09: Kydrog's defeated form glows and rises toward the Abyss with spirit sparkles
; before handing off to vanilla boss explosion ($0DD0 = 4) -> Heart & Farore Crystal.
KydrogBoss_DeathSpiritLong:
{
  PHB : PHK : PLB
  LDA.b #$00 : STA.w SprFrame, X
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  PHX : JSL Sprite_KillFriends : PLX

  LDA.w SprFlash, X : INC A : CMP.b #$08 : BNE .no_wrap
    LDA.b #$00
  .no_wrap
  STA.w SprFlash, X

  LDA.w SprTimerA, X : BEQ .trigger_explosion
    CMP.b #$48 : BCS .hold_before_rise
      AND.b #$01 : BNE .no_climb
        JSR KydrogBoss_RiseHasHeadroom : BCC .no_climb
        LDA.w SprHeight, X : CLC : ADC.b #$02
        CMP.b #$B0 : BCC .store_h
          LDA.b #$B0
        .store_h
        STA.w SprHeight, X
      .no_climb
      LDA.w SprTimerA, X : AND.b #$07 : BNE .hold_before_rise
        JSR KydrogBoss_SpawnSparkleAtSprite
    .hold_before_rise
    PLB
    RTL

  .trigger_explosion
  LDA.w SprDefl, X : AND.b #$FB : STA.w SprDefl, X
  LDA.b #$04 : STA.w SprState, X ; SpriteModule_Explode
  STZ.w $0D90, X
  STZ.w !KydrogRescueStage, X
  LDA.b #$E0 : STA.w SprTimerA, X
  PLB
  RTL
}

; Carry set when Kydrog may climb 2 more px of SprHeight and keep his head
; (frame 0 top tile, y offset -23) at or below screen y !Kydrog_RiseCeilingY.
; The HUD is BG3 with BG3 priority, above every OAM priority (his tiles are
; already priority 3), so the rise stops under the HUD instead of passing
; under it or off the top. Uses $00/$01. Entry/exit: M=8, X=8, X = slot.
KydrogBoss_RiseHasHeadroom:
{
  LDA.w SprHeight, X : CLC : ADC.b #$02+23+!Kydrog_RiseCeilingY : STA.b $00
  STZ.b $01
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b $E8 ; screen y of the shadow
  SEC : SBC.b $00 ; minus (height + 2), head offset and ceiling
  SEP #$20
  BMI .no_room
    SEC
    RTS
  .no_room
  CLC
  RTS
}

; Spawn Ancilla $3C sparkle at Link ($20/$21, $22/$23) with small signed jitter. Preserves X.
KydrogBoss_SpawnSparkleNearLink:
{
  LDA.b $1A : AND.b #$18 : LSR #3
  TAY
  LDA.w Kydrog_SparkleOffY, Y : BPL .pos_y
    CLC : ADC.b $20 : STA.b $00
    LDA.b $21 : ADC.b #$FF : STA.b $01
    BRA .calc_x
  .pos_y
  CLC : ADC.b $20 : STA.b $00
  LDA.b $21 : ADC.b #$00 : STA.b $01

  .calc_x
  LDA.w Kydrog_SparkleOffX, Y : BPL .pos_x
    CLC : ADC.b $22 : STA.b $02
    LDA.b $23 : ADC.b #$FF : STA.b $03
    BRA KydrogBoss_AllocSparkleSlot
  .pos_x
  CLC : ADC.b $22 : STA.b $02
  LDA.b $23 : ADC.b #$00 : STA.b $03
  BRA KydrogBoss_AllocSparkleSlot
}

; Spawn Ancilla $3C sparkle at Kydrog's elevated visual position. Preserves X.
KydrogBoss_SpawnSparkleAtSprite:
{
  SEC
  LDA.w SprY, X : SBC.w SprHeight, X : STA.b $00
  LDA.w SprYH, X : SBC.b #$00 : STA.b $01
  LDA.w SprX, X : STA.b $02
  LDA.w SprXH, X : STA.b $03
  ; fall through
}

; Allocate a free Ancilla slot Y in $0C4A[0..9] for $3C sparkle at ($00/$01, $02/$03).
KydrogBoss_AllocSparkleSlot:
{
  LDY.b #$09
  .find_slot
  LDA.w $0C4A, Y : BEQ .found
    DEY : BPL .find_slot
    RTS
  .found
  LDA.b #$3C : STA.w $0C4A, Y
  LDA.b $EE : STA.w $0C7C, Y
  LDA.b #$00 : STA.w $0C5E, Y
  LDA.b #$04 : STA.w $0C68, Y
  LDA.b $00 : STA.w $0BFA, Y
  LDA.b $01 : STA.w $0C0E, Y
  LDA.b $02 : STA.w $0C04, Y
  LDA.b $03 : STA.w $0C18, Y
  RTS
}

Kydrog_SparkleOffY:
  db $F8, $02, $FC, $04
Kydrog_SparkleOffX:
  db $FC, $06, $04, $FA

; Post-Farore Phase 2: Meadow Blade tell — swords deal 2, bombs stay strong.
; Must live in this $30FC80 bank so FaroreInterventionLong can JSR it.
KydrogBoss_Set_Damage_Phase2:
{
  PHX
  LDX.b #$00
  .loop
  LDA .damageProperties, X : STA $7F6CB0, X
  INX : CPX.b #$10 : BNE .loop
  PLX
  RTS

  .damageProperties
  db $00, $02, $02, $02, $02, $02, $01, $00, $04, $02, $00, $01, $03, $01, $00, $01
      ;BA   D1   D2   D3   D4   D5   AR   HS   BM   SA   PD   FR   IR   BB   ET   QU
}

assert pc() <= $310000
pullpc

; Frozen state ($0B) countdown: arm SprTimerC on entry via SprMiscG and
; cleanly thaw Kydrog back to active ($09) when the timer expires.
Sprite_CheckIfFrozen:
{
  LDA.w SprState, X : CMP.b #$0B : BNE .not_frozen
    LDA.w SprMiscG, X : BNE .counting
      LDA.b #$01 : STA.w SprMiscG, X
      LDA.b #$90 : STA.w SprTimerC, X ; ~2.4s freeze duration
      RTS
    .counting
    LDA.w SprTimerC, X : BNE .still_frozen
      STZ.w SprMiscG, X
      STZ.w SprStunTimer, X
      LDA.b #$00 : STA.l $7FFA3C, X
      LDA.b #$09 : STA.w SprState, X
    .still_frozen
    RTS
  .not_frozen
  STZ.w SprMiscG, X
  RTS
}

;BA: Boomerang
;D1: Damage 1
;D2: Damage 2
;D3: Damage 3
;D4: Damage 4
;D5: Damage 5
;AR: Arrow Damage
;HS: Hookshot Damage
;BM: BombDamage
;SA: Silvers Damage
;PD: Powder Damage
;FR: Fire Rod Damage
;IR: Ice Rod Damage
;BB: Bombos Damage
;EF: Ether Damage
;QU: Quake Damage

KydrogBoss_Set_Damage:
{
  PHX
  LDX.b #$00

  .loop
  LDA .damageProperties, X : STA $7F6CB0, X
  INX : CPX.b #$10 : BNE .loop

  PLX
  RTS

  .damageProperties
  db $00, $01, $01, $01, $01, $01, $01, $00, $04, $01, $00, $01, $03, $01, $00, $01
      ;BA   D1   D2   D3   D4   D5   AR   HS   BM   SA   PD   FR   IR   BB   ET   QU
}

Sprite_Offspring_SpawnHead:
{
  JSL GetRandomInt : AND.b #$3F : BNE .normal_head
    LDA.b #$02 : BRA .alt_entry
  .normal_head
  LDA.b #$7C
  .alt_entry
  BRA Sprite_Offspring_Spawn_alt_entry
  RTS
}

Sprite_Offspring_Spawn:
{
  JSL GetRandomInt : AND.b #$3F : BNE .normal_stalfos
    LDA.b #$85 : BRA .alt_entry
  .normal_stalfos
  ; Spawn the stalfos offspring
  LDA.b #$A7
  .alt_entry
  JSL Sprite_SpawnDynamically : BMI .return ;89

  LDA.b #$02 : STA.w SprSubtype, Y
  PHX
  REP #$20
  LDA.w SprCachedX : CLC : ADC.w #$000C
  SEP #$20
  STA.w SprX, Y : XBA : STA.w SprXH, Y

  REP #$20
  ; Keep adds on the arena floor (was Y+$1E into the south wall). Clamp the
  ; room-local Y (low 9 bits; rooms are 512 px and $A4 sits at Y $1400) to
  ; $0088..$01A8, then put the room base back.
  LDA.w SprCachedY : CLC : ADC.w #$0008
  PHA
  AND.w #$01FF
  CMP.w #$01B0 : BCC +
    LDA.w #$01A8
  +
  CMP.w #$0080 : BCS ++
    LDA.w #$0088
  ++
  STA.b $00
  PLA : AND.w #$FE00 : ORA.b $00
  SEP #$20
  STA.w SprY, Y : XBA : STA.w SprYH, Y

  TYX

  STZ.w SprYRound, X : STZ.w SprXRound, X
  LDA.b #$05 : STA.w SprBump, X
  PLX
  .return

  RTS
}

Kydrog_ThrowBoneAtPlayer:
{
  LDA.b #$A7 : JSL Sprite_SpawnDynamically : BMI .spawn_failed
    LDA.b #$01 : STA $0D90, Y ; Sprite state "falling into a pit"
    JSL Sprite_SetSpawnedCoords
    PHX
    TYX

    LDA.w SprX, X  : CLC : ADC.b #$10 : STA.w SprX, X
    LDA.w SprXH, X : ADC.b #$00 : STA.w SprXH, X
    LDA.w SprY, X  : SEC : SBC.b #$04 : STA.w SprY, X
    LDA.w SprYH, X : SBC.b #$00 : STA.w SprYH, X
    LDA.b #$20 : JSL Sprite_ApplySpeedTowardsPlayer
    LDA.b #$21 : STA.w SprNbrOAM, X : STA.w SprBulletproof, X
    LDA.w SprGfxProps, X : ORA.b #$40 : STA.w SprGfxProps, X
    LDA.b #$48 : STA.w SprDefl, X
    LDA.b #$10 : STA.w SprTimerC, X
    LDA.b #$14 : STA.w SprHitbox, X
    LDA.b #$07 : STA.w SprProps, X
    LDA.b #$20 : STA.w SprBump, X
    PLX
    LDA.b #$02 : JSL Sound_SetSfx2PanLong
  .spawn_failed
  RTS
}

; Y   = sprite index after you spawn it.
; $00 = your stalfos skull count
GetNumberSpawnStalfos:
{
  PHX
  STZ.w $00

  LDX.b #$10

  .x_loop
    DEX
    LDY.b #$04
    .y_loop
      DEY
      LDA $0E20, X : CMP.w .stalfos_ids, Y : BEQ .increment_count
      BRA .not_a_skull

    .increment_count
      LDA.w SprState, X : CMP.b #$00 : BEQ .not_a_skull
      INC $00

  .not_a_skull
    CPY.b #$00 : BNE .y_loop
    CPX.b #$00 : BNE .x_loop

    PLX

    RTL

  .stalfos_ids
    db $7C, $02, $A7, $85
}

Sprite_KydrogBoss_Draw:
{
    JSL Sprite_PrepOamCoord : BCC .on_screen
      RTS
    .on_screen
    ; No Sprite_OAM_AllocateDeferToPlayer: its near-Link regions B/C hold 12
    ; entries and frame 10 draws 15. Sprite_TimersAndOAM ($0683F2) already
    ; reserved !NbrTiles+1 entries in region A/D (Codex review, PR 192).
    ; JSL OAM_AllocateFromRegionE

    LDA $0DC0, X : CLC : ADC $0D90, X : ASL : TAY ; Animation Frame
    REP #$20
    LDA .start_index, Y : STA $06 ; Needs to be 16 bit ; Y = 00, 02, 04, 06
    SEP #$20

    LDA.w SprFlash, X : STA $08

    PHX ; Store Sprite ID
    REP #$20
    LDA .nbr_of_tiles, Y ;amount of tiles -1 ; doesn't need to be 16 bit ;Y = 00, 02, 04, 06
    REP #$30
    TAX
    LDY.w #$0000

  .nextTile
    REP #$30

    PHX ; Save current tile index
    TXA : CLC : ADC $06 ; Add Animation Index Offset

    PHA ; Keep the value with animation index offset

    ASL A : TAX ; *2 for the X and Y position

    REP #$30 ; X and Y position must be 16 bit

    LDA $00 : CLC : ADC .x_offsets, X : STA ($90), Y
    AND.w #$0100 : STA $0E
    INY
    LDA $02 : CLC : ADC .y_offsets, X : STA ($90), Y
    CLC : ADC #$0010 : CMP.w #$0100
    SEP #$20 ; change A back to 8bit but not X and Y
    BCC .on_screen_y

    LDA.b #$F0 : STA ($90), Y ; Put the sprite out of the way
    STA $0E
  .on_screen_y

    PLX ; Pullback Animation Index Offset
    ; so X here is (nbr of tiles + animation index)
    INY
    LDA .chr, X : STA ($90), Y
    INY

    ; Set palette flash modifier
    LDA .properties, X : ORA $08 : STA ($90), Y

    REP #$30
    PHY
    TYA : LSR #2 : TAY ; divide Y by 4
    SEP #$20 ;set A back to 8bit but not X and Y
    LDA .sizes, X : ORA $0F : STA ($92), Y ; store size in oam buffer
    PLY : INY
    PLX : DEX : BPL .nextTile

    SEP #$30

    PLX

    RTS

  .start_index
    dw $00, $0B, $15, $1F, $27, $2D, $35, $3D, $43, $4C, $57, $66, $71, $7A, $87, $91, $99, $A1
  .nbr_of_tiles
    dw 10, 9, 9, 7, 5, 7, 7, 5, 8, 10, 14, 10, 8, 12, 9, 7, 7, 6
  .x_offsets
    dw -8, 8, 8, 0, 8, 0, -8, -8, 16, 16, -8
    dw -8, 8, -8, 0, 16, 16, -8, 16, 0, 8
    dw -8, 8, 0, 16, -8, -8, -8, 16, 0, 8
    dw 0, 0, 16, 8, 0, 16, 16, 16
    dw 16, 0, 0, 16, 16, 0
    dw 0, 16, 8, 16, 0, 16, 12, 0
    dw 4, -4, 12, 4, -4, -4, 4, -4
    dw 4, -12, 4, -12, -4, 16
    dw 4, -4, 4, -4, -4, 12, 12, -4, 12
    dw 0, 8, 8, 0, 0, 8, -8, -8, -8, 16, 16
    dw 0, 8, 8, 0, 8, 0, 0, 8, 8, -8, -8, -8, 16, 16, 16
    dw 0, 8, 8, 0, 0, 8, 16, 16, 16, -8, -8
    dw -8, -8, 8, 16, 8, 8, 16, 0, 8
    dw 0, -8, 8, 8, -8, -8, 0, 8, 0, 8, 16, 16, 16
    dw -8, 16, 8, 8, 16, 0, 16, -8, 0, 8
    dw -8, 8, -8, -8, 8, 8, -8, 16
    dw -8, 8, 0, 8, -8, 8, -8, 16
    dw -12, 4, 12, -4, 0, 16, 8
  .y_offsets
    ; Frames 0-2 (WalkForward): shifted up 3 px so feet baseline matches
    ; WalkLeft/Right / WalkBackward (~y+16) instead of popping 3-4 px on turn.
    dw -23, -23, -7, 1, 1, 9, 1, 9, 1, 9, -7
    dw -22, -22, 1, 1, 1, 9, -7, -7, -6, -6
    dw -23, -23, 1, 1, 1, 9, -7, -7, -7, -7
    dw -18, -2, -2, -2, 6, 6, 14, -18
    dw -18, -2, 6, -2, 6, -18
    dw -18, -18, -2, -2, 6, 6, 14, -2
    dw -18, -18, -2, -2, -2, -10, 6, 6
    dw -18, -18, -2, -2, 6, 2
    dw -18, -18, -2, -2, 6, 2, 10, -10, -2
    dw -16, -16, -8, 4, 0, 0, -4, 4, 12, 4, -4
    dw -16, -16, -8, 0, 0, 4, 12, 4, 12, 4, 12, -4, 4, 12, -4
    dw -16, -16, -8, 4, 0, 0, -4, 4, 12, 4, -4
    dw -20, -4, -20, -4, -4, 4, 4, 12, 12
    dw -4, -20, -20, -4, -4, 4, 12, 12, 4, 4, 4, 12, -4
    dw -12, -12, -12, -4, -4, 4, 4, 4, -20, -20
    dw 4, 4, -12, -20, -12, -20, -12, -12
    dw 4, 4, -4, -4, -20, -20, -4, -4
    dw -2, -2, -18, -18, 14, 14, 14
  .chr
    db $87, $87, $A7, $80, $81, $A4, $93, $A3, $96, $A6, $A7
    db $87, $87, $B3, $80, $92, $A2, $83, $83, $A8, $A8
    db $87, $87, $80, $B2, $A1, $B1, $83, $83, $A8, $A8
    db $C9, $E9, $EB, $EA, $C0, $C2, $D2, $CB
    db $CE, $EC, $C3, $EE, $C5, $CC
    db $C9, $CB, $FA, $FB, $C6, $C8, $D8, $E9
    db $C9, $CB, $E9, $EA, $EB, $DB, $E1, $E0
    db $CC, $CE, $EC, $EE, $E3, $E5
    db $C9, $CB, $FA, $FB, $E6, $E8, $F8, $DE, $E9
    db $89, $89, $99, $8E, $A9, $A9, $82, $92, $A2, $B3, $83
    db $89, $89, $99, $A9, $A9, $8D, $9D, $8D, $9D, $8C, $9C, $83, $A1, $B1, $82
    db $89, $89, $99, $8E, $A9, $A9, $83, $93, $A3, $B2, $83
    db $45, $65, $45, $65, $66, $77, $75, $BD, $BE
    db $6F, $4E, $4E, $6F, $47, $57, $7C, $7D, $AA, $AB, $6E, $7E, $83
    db $84, $84, $85, $95, $5D, $AA, $6D, $6D, $8A, $8A
    db $AC, $AE, $50, $40, $50, $40, $52, $52
    db $AC, $AE, $63, $63, $42, $42, $60, $60
    db $68, $6A, $4B, $49, $70, $72, $71
  .properties
    db $39, $79, $79, $39, $39, $39, $39, $39, $39, $39, $39
    db $39, $79, $39, $39, $39, $39, $39, $79, $39, $79
    db $39, $79, $79, $39, $39, $39, $39, $79, $39, $79
    db $39, $39, $39, $39, $39, $39, $39, $39
    db $39, $39, $39, $39, $39, $39
    db $39, $39, $39, $39, $39, $39, $39, $39
    db $79, $79, $79, $79, $79, $79, $39, $39
    db $79, $79, $79, $79, $39, $39
    db $79, $79, $79, $79, $39, $39, $39, $79, $79
    db $39, $79, $79, $39, $39, $79, $79, $79, $79, $79, $79
    db $39, $79, $79, $39, $79, $39, $39, $79, $79, $39, $39, $39, $79, $79, $39
    db $39, $79, $79, $79, $39, $79, $79, $79, $79, $79, $39
    db $39, $39, $79, $79, $79, $39, $79, $39, $39
    db $39, $39, $79, $79, $39, $39, $39, $39, $39, $39, $39, $39, $79
    db $39, $79, $79, $79, $39, $39, $39, $79, $39, $79
    db $39, $39, $39, $39, $79, $79, $39, $79
    db $39, $39, $39, $79, $39, $79, $39, $79
    db $39, $39, $39, $39, $39, $39, $39
  .sizes
    db $02, $02, $02, $00, $00, $02, $00, $00, $00, $00, $02
    db $02, $02, $00, $02, $00, $00, $00, $00, $00, $00
    db $02, $02, $02, $00, $00, $00, $00, $00, $00, $00
    db $02, $00, $00, $00, $02, $00, $00, $00
    db $02, $02, $02, $02, $00, $02
    db $02, $00, $00, $00, $02, $00, $00, $00
    db $02, $00, $00, $00, $00, $00, $02, $02
    db $02, $02, $02, $02, $02, $00
    db $02, $00, $00, $00, $02, $00, $00, $00, $00
    db $02, $00, $00, $02, $00, $00, $00, $00, $00, $00, $00
    db $02, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
    db $02, $00, $00, $02, $00, $00, $00, $00, $00, $00, $00
    db $02, $02, $02, $00, $00, $00, $00, $00, $00
    db $00, $02, $02, $00, $02, $02, $00, $00, $00, $00, $00, $00, $00
    db $02, $00, $00, $00, $00, $02, $00, $00, $00, $00
    db $02, $02, $02, $02, $02, $02, $00, $00
    db $02, $02, $02, $00, $02, $02, $00, $00
    db $02, $02, $02, $02, $00, $00, $00
}
