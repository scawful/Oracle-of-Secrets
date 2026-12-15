; =============================================================================
; Captain Phantom - D3 Kalyxo Castle Boss (Room $0029), Sprite $B9
;
; Two-Phase Minish Cap Darknut Commander duel:
;   Phase 1 (28 -> 15 HP):
;     Active Stalk (clamped to $29 carpet/interior, rhythmic facing lock so
;       Link can sidestep and flank behind/beside his directional shield)
;     -> Windup Tell (~0.60 s raised blade + metallic SFX $25; tracks first
;       half then locks facing so Link can sidestep)
;     -> Brisk Darknut Dash-Thrust (~72 px, directional blade-tip reach,
;       arena-clamped & tile-collision-aware)
;     -> Clear Recovery Opening (~0.90 s, shield completely down: all 4 angles
;       open to Meadow Blade & Bow Lv1)
;     -> Crisp Stagger (hit-flash + feedback) -> Stalk.
;   Phase 2 (14 -> 0 HP, "Phantom Commander" Enrage):
;     Dramatic PhaseShift (invulnerable flicker + SFX $26)
;     -> Spectral PhaseStep Blink (brief ghostly flicker, zero blink contact
;       damage, arena-clamped flank reposition ~48 px from Link)
;     -> 2-Beat Double Dash-Thrust (Dash 1 -> snappy 18f pivot Windup ->
;       Dash 2 -> Recovery Opening).
;
; Directional Shield & Weapon Synergy:
;   - Frontal hits during Stalk/Windup/DashThrust clink off his shield
;     (ImperviousAll + DeflectArrow + ImperviousArrow).
;   - Flanking beside/behind him (link_dir != SprMiscC) OR punishing Recover
;     / Stagger bypasses his shield:
;       * Meadow Blade normal slash = 4 dmg (7 hits to defeat 28 HP)
;       * Meadow Blade spin attack  = 6 dmg (single-hit cap = 6 HP)
;       * Bow Lv1 arrow ($54 TR)    = 4 dmg (clinks frontal shield, hits open!)
;       * Fighter Sword (Sword < 2) still clinks; Bow still works when open.
;
; Art Binding Seam (CaptainPhantom_Draw):
;   - Semantic pose is always published in SprMiscA,X:
;       0=Stalk, 1=Windup, 2=DashThrust, 3=Recover, 4=Stagger, 5=PhaseShift/Blink
;     matching castle_darknut.asm's exact pose convention, and SprMiscC,X holds
;     cardinal facing (0=E, 1=W, 2=S, 3=N).
;   - Define CAPTAIN_PHANTOM_DARKNUT_ART and supply CaptainPhantom_DrawDarknut
;     + CaptainPhantom_DarknutDrawReady to swap directly onto the custom Mighty
;     Darknut 4bpp boss sheet + SP5 Low Phantom palette with zero AI changes.
;   - Until custom art binds, draws via existing Royal Elite garrison guard
;     ($45, Sheet $BC, SprSet $21) through Guard_HandleAllAnimation ($05C676).
;
; Room $29 keeps tags 37 (kill enemy -> crystal/prize) and 21 (clear -> door).
; Zero edits to $54/$55/$56/$80; lives in Bank $79 sprite overflow (DBR=$00).
; =============================================================================

!SPRID              = Sprite_CaptainPhantom
!NbrTiles           = 08  ; 9 OAM slots (1 plume + 7 body + 1 shadow for Variant A Darknut)
!Harmless           = 00
!HVelocity          = 00
!Health             = 28  ; Phase 1: 28->15 HP, Phase 2: 14->0 HP (7 slashes @ 4 dmg)
!Damage             = 04  ; 1-heart bump class during DashThrust + blade reach
!DeathAnimation     = 00
!ImperviousAll      = 01  ; Managed dynamically by CaptainPhantom_SetArmor
!SmallShadow        = 00
!Shadow             = 00  ; Draw routine handles shadow
!Palette            = 00
!Hitbox             = 02
!Persist            = 00
!Statis             = 00  ; Counts toward Room $29 tags 37/21
!CollisionLayer     = 00
!CanFall            = 00
!DeflectArrow       = 01  ; Managed dynamically by CaptainPhantom_SetArmor
!WaterSprite        = 00
!Blockable          = 00
!Prize              = 00  ; Crystal / Heart comes from Room $29 tags
!Sound              = 00
!Interaction        = 00
!Statue             = 00
!DeflectProjectiles = 00
!ImperviousArrow    = 01  ; Managed dynamically by CaptainPhantom_SetArmor
!ImpervSwordHammer  = 00  ; Managed dynamically by CaptainPhantom_SetArmor
!Boss               = 01

%Set_Sprite_Properties(Sprite_CaptainPhantom_Prep, Sprite_CaptainPhantom_Long)

; --- AI Actions (SprAction, X) ---
!Cap_ActStalk      = $00
!Cap_ActWindup     = $03  ; Kept at 3 for fallback guard-draw compatibility
!Cap_ActDashThrust = $04  ; Kept at 4 for fallback guard-draw compatibility
!Cap_ActRecover    = $05
!Cap_ActStagger    = $06
!Cap_ActPhaseShift = $07
!Cap_ActPhaseStep  = $08

; --- Semantic Draw Poses (SprMiscA, X; matches castle_darknut.asm 0..3) ---
!Cap_PoseStalk     = $00
!Cap_PoseWindup    = $01
!Cap_PoseDash      = $02
!Cap_PoseRecover   = $03
!Cap_PoseStagger   = $04
!Cap_PosePhase     = $05

; --- Boss Flags (SprMiscD, X) ---
!Cap_FlagPhase2     = $01 ; Phase 2 ("Phantom Commander") active (HP <= 14)
!Cap_FlagComboBeat2 = $02 ; After current DashThrust, pivot into 2nd DashThrust
!Cap_FlagShieldUp   = $04 ; Live frontal shield state (1=blocking, 0=open/flanked)

; --- Tuning Constants ---
!Cap_Phase2Hp        = 14  ; Trigger Phase 2 when HP <= 14 (50% of 28)
!Cap_MaxHitDamage    = 6   ; Cap single hit (Meadow slash=4, Spin=6, Bow=4)
!Cap_StalkSpeedP1    = $0E ; ~0.9 px/frame purposeful advance
!Cap_StalkSpeedP2    = $12 ; ~1.1 px/frame aggressive Phase 2 stalk
!Cap_DashSpeedP1     = $2A ; ~2.6 px/frame * 28f = ~73 px dash-thrust
!Cap_DashSpeedP2     = $30 ; ~3.0 px/frame * 28f = ~84 px dash-thrust
!Cap_DashFrames      = 28
!Cap_WindupP1        = 36  ; ~0.60 s telegraphed wind-up
!Cap_WindupP2        = 26  ; ~0.43 s brisk Phase 2 wind-up
!Cap_ComboWindup     = 18  ; ~0.30 s snappy 2nd-beat pivot wind-up
!Cap_RecoverP1       = 54  ; ~0.90 s clear punish window
!Cap_RecoverP2       = 44  ; ~0.73 s tighter Phase 2 punish window
!Cap_StaggerFrames   = 18
!Cap_PhaseShiftTime  = 36  ; ~0.60 s dramatic enrage flash
!Cap_PhaseStepTime   = 20  ; ~0.33 s spectral blink (reposition at midpoint 10)
!Cap_FaceLockP1      = 14  ; Facing update cadence during Stalk (flankable!)
!Cap_FaceLockP2      = 10
!Cap_AttackCdP1      = 28
!Cap_AttackCdP2      = 18
!Cap_HoldRange       = $14 ; Stop walking closer than 20 px
!Cap_EngageRange     = $70 ; Trigger Windup/PhaseStep within 112 px
!Cap_BladeReachPx    = $10 ; +16 px forward blade-tip reach during DashThrust
!Cap_StepOffsetPx    = $30 ; 48 px flank offset during Spectral PhaseStep

; --- Room $29 BR-Quadrant Safe Interior Bounds (zero wall/door clipping) ---
; Room $29 walls: W=$20, E=$E0, N=$20, S=$E0 (shutter door at x=$70..$90, y=$D8).
; Keep the 16x16 boss hitbox strictly inside [$30..$C0] x [$38..$B8].
!Cap_MinX = $30
!Cap_MaxX = $C0
!Cap_MinY = $38
!Cap_MaxY = $B8
!Cap_MidX = $78
!Cap_MidY = $78

!Cap_DmgRow = $7F6B90 ; DMGTABLE ($7F6000) + ($B9 * 16)
!Cap_HomeXH = SprMiscE
!Cap_HomeYH = SprMiscF
!Cap_StepCd = SprMiscG

; =============================================================================
; Prep & Long Entrypoints (Bank $79 -> DBR = $00)
; =============================================================================

Sprite_CaptainPhantom_Prep:
{
  %BossPrep_DefeatedRemnant()
  PHB : PEA.w $0000 : PLB : PLB ; DBR = $00: bank $79 does not mirror low WRAM
  JSL CaptainPhantom_IsFightRoom : BCC .wrong_room
  LDA.w SprXH, X : STA.w !Cap_HomeXH, X
  LDA.w SprYH, X : STA.w !Cap_HomeYH, X
  LDA.b #!Cap_ActStalk : STA.w SprAction, X
  LDA.b #!Cap_PoseStalk : STA.w SprMiscA, X
  STZ.w SprMiscB, X
  LDA.b #$02 : STA.w SprMiscC, X ; Face South toward Link entering Room $29
  STZ.w SprMiscD, X              ; Phase 1, no combo, shield evaluated below
  STZ.w !Cap_StepCd, X
  LDA.b #$18 : STA.w SprTimerA, X
  LDA.b #!Cap_FaceLockP1 : STA.w SprTimerB, X
  LDA.b #!Cap_AttackCdP1 : STA.w SprTimerC, X
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  JSR CaptainPhantom_ClampArena
  JSR CaptainPhantom_InstallDamageTable
  JSL Sprite_DirectionToFacePlayer ; Y = 0 E, 1 W, 2 S, 3 N
  STY.b $0B
  JSR CaptainPhantom_SetArmor
  PLB
  RTL
  .wrong_room
  STZ.w SprState, X
  PLB
  RTL
}

Sprite_CaptainPhantom_Long:
{
  %BossLong_DefeatedRemnant()
  PHB : PEA.w $0000 : PLB : PLB ; DBR = $00: bank $79 does not mirror low WRAM
  LDA.w SprState, X : CMP.b #$06 : BEQ .dying
  JSR CaptainPhantom_Draw
  JSL Sprite_CheckActive : BCC .done
  JSR CaptainPhantom_Main
  BRA .done
  .dying
  ; Native room exit copies $0403 to SRAM; Save & Quit in room does not.
  %SetBossDefeated()
  .done
  PLB
  RTL
}

; =============================================================================
; Draw Seam (Ready for Mighty Darknut 4bpp Art + SP5 Low Phantom Palette)
; =============================================================================

; Entry/Exit: M=8, X=8, DBR=$00, X=sprite slot. Preserves X and DBR.
; Reads SprMiscA,X (pose 0..5) and SprMiscC,X (dir 0=E,1=W,2=S,3=N).
CaptainPhantom_Draw:
{
  ; During Spectral PhaseStep blink, flicker visibility on odd frames.
  LDA.w SprAction, X : CMP.b #!Cap_ActPhaseStep : BNE .visible
  LDA.w SprTimerA, X : BIT.b #$01 : BNE .skip_draw
  .visible
if defined("CAPTAIN_PHANTOM_DARKNUT_ART")
  JSL CaptainPhantom_DrawDarknut
  RTS
else
  ; Fallback: borrow Royal Elite garrison draw ($45, Sheet $BC) while mapping
  ; semantic SprMiscA pose to guard action (0=walk/idle, 3=raise, 4=thrust).
  LDA.w SprAction, X : PHA
  LDA.w SprMiscA, X
  CMP.b #!Cap_PoseWindup : BEQ .pose_raise
  CMP.b #!Cap_PoseDash : BEQ .pose_thrust
  LDA.b #$00 : BRA .set_pose
  .pose_raise
  LDA.b #$03 : BRA .set_pose
  .pose_thrust
  LDA.b #$04
  .set_pose
  STA.w SprAction, X
  LDA.b #$45 : STA.w SprType, X
  JSL $05C676 ; Guard_HandleAllAnimation_long; preserves X and DBR
  LDA.b #Sprite_CaptainPhantom : STA.w SprType, X
  PLA : STA.w SprAction, X
endif
  .skip_draw
if defined("CAPTAIN_PHANTOM_DARKNUT_ART")
  ; Keep CastleFull NMI session alive across odd-frame PhaseStep blink so
  ; Variant A palette & Slot 1 plume never release mid-blink!
  LDA.b $1A : STA.l CastleSeen
endif
  RTS
}

; Out: C=1 when Captain Phantom's sprite art is live on screen (prevents
; invisible contact damage if VRAM streaming is still in flight).
CaptainPhantom_DrawReady:
{
if defined("CAPTAIN_PHANTOM_DARKNUT_ART")
  JSL CaptainPhantom_DarknutDrawReady
  RTS
else
  JSL HylianGuard_DrawReady
  RTS
endif
}

; =============================================================================
; Predicates, Directional Shield, and Damage Handling
; =============================================================================

CaptainPhantom_IsFightRoom:
{
  LDA.w ROOM : CMP.b #$29 : BNE .no
  LDA.w ROOM+1 : BNE .no
  SEC : RTL
  .no
  CLC : RTL
}

CaptainPhantom_HasMeadowBlade:
{
  LDA.l Sword : CMP.b #$02 : BCC .no
  CMP.b #$05 : BCS .no
  SEC : RTS
  .no
  CLC : RTS
}

; Expects $0B = link_dir (0=E, 1=W, 2=S, 3=N) from Sprite_DirectionToFacePlayer.
; Sets SprGfxProps.$40 (ImperviousAll), SprTileDie.$08 (DeflectArrow),
; SprDefl.$02 (ImperviousArrow), SprDefl.$04 (ImpervSwordHammer), and
; SprMiscD.$04 (ShieldUp mirror).
CaptainPhantom_SetArmor:
{
  LDA.w SprAction, X
  CMP.b #!Cap_ActPhaseShift : BEQ .shielded
  CMP.b #!Cap_ActPhaseStep : BEQ .shielded
  CMP.b #!Cap_ActRecover : BEQ .vulnerable
  CMP.b #!Cap_ActStagger : BEQ .vulnerable
  ; Active combat (Stalk, Windup, DashThrust): frontal cone blocks; flank/back open!
  LDA.b $0B : CMP.w SprMiscC, X : BEQ .shielded

  .vulnerable
  LDA.w SprMiscD, X : AND.b #($FF-!Cap_FlagShieldUp) : STA.w SprMiscD, X
  LDA.w SprGfxProps, X : AND.b #$BF : STA.w SprGfxProps, X ; clear ImperviousAll
  LDA.w SprTileDie, X : AND.b #$F7 : STA.w SprTileDie, X   ; clear DeflectArrow (Bow works!)
  LDA.w SprDefl, X : AND.b #$FD : STA.w SprDefl, X         ; clear ImperviousArrow
  JSR CaptainPhantom_HasMeadowBlade : BCC .no_meadow_blade
  LDA.w SprDefl, X : AND.b #$FB : STA.w SprDefl, X         ; Meadow Blade+ hurts
  RTS
  .no_meadow_blade
  LDA.w SprDefl, X : ORA.b #$04 : STA.w SprDefl, X         ; Fighter Sword still clinks; Bow works
  RTS

  .shielded
  LDA.w SprMiscD, X : ORA.b #!Cap_FlagShieldUp : STA.w SprMiscD, X
  LDA.w SprGfxProps, X : ORA.b #$40 : STA.w SprGfxProps, X ; ImperviousAll -> metallic clink
  LDA.w SprTileDie, X : ORA.b #$08 : STA.w SprTileDie, X   ; DeflectArrow -> frontal arrows bounce
  LDA.w SprDefl, X : ORA.b #$06 : STA.w SprDefl, X         ; ImpervSwordHammer | ImperviousArrow
  RTS
}

; Enforce single-hit cap (6 HP), trigger stagger hit-flash, and trigger
; Phase 2 ("Phantom Commander") when HP crosses <= 14.
CaptainPhantom_TakeHits:
{
  LDA.w SprHealth, X : PHA ; saved prev_hp on stack (1,S) — Sprite_CheckDamageFromPlayer clobbers $0C
  JSL Sprite_CheckDamageFromPlayer
  LDA.w SprState, X : CMP.b #$06 : BNE .not_dead_yet
  ; Guard against >6 HP overkill skipping Phase 2 or one-shotting from >6 HP.
  LDA.b 1, S : CMP.b #(!Cap_MaxHitDamage+1) : BCC .real_death
  SEC : SBC.b #!Cap_MaxHitDamage : STA.w SprHealth, X
  LDA.b #$09 : STA.w SprState, X
  BRA .damaged
  .real_death
  PLA
  RTS

  .not_dead_yet
  LDA.b 1, S : CMP.w SprHealth, X : BEQ .no_damage
  BCC .no_damage ; defensive: HP increased
  SEC : SBC.w SprHealth, X
  CMP.b #(!Cap_MaxHitDamage+1) : BCC .damaged
  ; Clamp single-hit delta to !Cap_MaxHitDamage (e.g. Spin Attack = 6 HP).
  LDA.b 1, S : SEC : SBC.b #!Cap_MaxHitDamage : STA.w SprHealth, X

  .damaged
  PLA ; pop saved prev_hp before Phase 2 / stagger dispatch
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.w SprMiscD, X : AND.b #($FF-!Cap_FlagComboBeat2) : STA.w SprMiscD, X
  ; Check Phase 2 transition (HP <= 14 and not yet in Phase 2).
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase2 : BNE .do_stagger
  LDA.w SprHealth, X : CMP.b #(!Cap_Phase2Hp+1) : BCS .do_stagger
  ; Enter Phase 2!
  LDA.w SprMiscD, X : ORA.b #!Cap_FlagPhase2 : STA.w SprMiscD, X
  LDA.b #!Cap_ActPhaseShift : STA.w SprAction, X
  LDA.b #!Cap_PosePhase : STA.w SprMiscA, X
  LDA.b #!Cap_PhaseShiftTime : STA.w SprTimerA, X
  LDA.b #$1F : STA.w SprFlash, X
  LDA.b #$26 : JSL Sound_SetSfx3PanLong ; dramatic phase-shift roar/clang
  RTS

  .do_stagger
  LDA.b #!Cap_ActStagger : STA.w SprAction, X
  LDA.b #!Cap_PoseStagger : STA.w SprMiscA, X
  LDA.b #!Cap_StaggerFrames : STA.w SprTimerA, X
  LDA.b #$0F : STA.w SprFlash, X
  RTS

  .no_damage
  PLA
  RTS
}

; =============================================================================
; Arena Bounds Clamping & Spatial Helpers (Zero Wall Clips)
; =============================================================================

; Clamp (SprX/SprXH, SprY/SprYH) strictly inside Room $29 interior bounds
; [!Cap_MinX..!Cap_MaxX] x [!Cap_MinY..!Cap_MaxY] on (!Cap_HomeXH, !Cap_HomeYH).
; Out: C=1 if either axis was clamped (wall/arena edge reached), C=0 otherwise.
CaptainPhantom_ClampArena:
{
  STZ.b $0D ; clamped flag
  ; --- X Axis ---
  LDA.w SprXH, X : CMP.w !Cap_HomeXH, X : BEQ .x_same_hi
  BMI .x_lo
  ; SprXH > HomeXH -> clamp to MaxX
  LDA.w !Cap_HomeXH, X : STA.w SprXH, X
  LDA.b #!Cap_MaxX : STA.w SprX, X
  INC.b $0D : BRA .check_y
  .x_lo
  LDA.w !Cap_HomeXH, X : STA.w SprXH, X
  LDA.b #!Cap_MinX : STA.w SprX, X
  INC.b $0D : BRA .check_y
  .x_same_hi
  LDA.w SprX, X : CMP.b #!Cap_MinX : BCS .x_not_min
  LDA.b #!Cap_MinX : STA.w SprX, X
  INC.b $0D : BRA .check_y
  .x_not_min
  CMP.b #(!Cap_MaxX+1) : BCC .check_y
  LDA.b #!Cap_MaxX : STA.w SprX, X
  INC.b $0D

  ; --- Y Axis ---
  .check_y
  LDA.w SprYH, X : CMP.w !Cap_HomeYH, X : BEQ .y_same_hi
  BMI .y_lo
  LDA.w !Cap_HomeYH, X : STA.w SprYH, X
  LDA.b #!Cap_MaxY : STA.w SprY, X
  INC.b $0D : BRA .done
  .y_lo
  LDA.w !Cap_HomeYH, X : STA.w SprYH, X
  LDA.b #!Cap_MinY : STA.w SprY, X
  INC.b $0D : BRA .done
  .y_same_hi
  LDA.w SprY, X : CMP.b #!Cap_MinY : BCS .y_not_min
  LDA.b #!Cap_MinY : STA.w SprY, X
  INC.b $0D : BRA .done
  .y_not_min
  CMP.b #(!Cap_MaxY+1) : BCC .done
  LDA.b #!Cap_MaxY : STA.w SprY, X
  INC.b $0D

  .done
  LDA.b $0D : BNE .hit
  CLC : RTS
  .hit
  SEC : RTS
}

; Compute 16-bit signed dx = LinkX - BossX ($04..$05) and dy = LinkY - BossY ($06..$07).
; Out: C=1 if |dx| < !Cap_EngageRange AND |dy| < !Cap_EngageRange.
CaptainPhantom_CalcDeltaAndRange:
{
  REP #$20
  LDA.w SprXH, X : AND.w #$00FF : XBA : STA.b $00
  SEP #$20
  LDA.w SprX, X : STA.b $00
  REP #$20
  LDA.b $22 : SEC : SBC.b $00 : STA.b $04 ; dx
  BPL .ax : EOR.w #$FFFF : INC A : .ax
  STA.b $08 ; |dx|

  LDA.w SprYH, X : AND.w #$00FF : XBA : STA.b $00
  SEP #$20
  LDA.w SprY, X : STA.b $00
  REP #$20
  LDA.b $20 : SEC : SBC.b $00 : STA.b $06 ; dy
  BPL .ay : EOR.w #$FFFF : INC A : .ay
  STA.b $0A ; |dy|

  LDA.b $08 : CMP.w #!Cap_EngageRange : BCS .far
  LDA.b $0A : CMP.w #!Cap_EngageRange : BCS .far
  SEP #$20
  SEC : RTS
  .far
  SEP #$20
  CLC : RTS
}

; =============================================================================
; Main State Machine Dispatcher
; =============================================================================

CaptainPhantom_Main:
{
  JSL Sprite_DirectionToFacePlayer ; Y = 0 E, 1 W, 2 S, 3 N
  STY.b $0B
  JSR CaptainPhantom_SetArmor
  ; Subtle Phase 2 visual aura pulse during Windup & DashThrust.
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase2 : BEQ .dispatch
  LDA.w SprAction, X : CMP.b #!Cap_ActWindup : BEQ .p2_aura
  CMP.b #!Cap_ActDashThrust : BNE .dispatch
  .p2_aura
  LDA.b $1A : AND.b #$03 : BNE .dispatch
  LDA.b #$03 : STA.w SprFlash, X
  .dispatch
  LDA.w SprAction, X
  JSL JumpTableLocal
  dw CaptainPhantom_Stalk      ; 0
  dw CaptainPhantom_Stalk      ; 1 (unused)
  dw CaptainPhantom_Stalk      ; 2 (unused)
  dw CaptainPhantom_Windup     ; 3
  dw CaptainPhantom_DashThrust ; 4
  dw CaptainPhantom_Recover    ; 5
  dw CaptainPhantom_Stagger    ; 6
  dw CaptainPhantom_PhaseShift ; 7
  dw CaptainPhantom_PhaseStep  ; 8
}

; =============================================================================
; State 0: Active Arena Stalk + Directional Shield
; =============================================================================

CaptainPhantom_Stalk:
{
  LDA.b #!Cap_PoseStalk : STA.w SprMiscA, X
  ; Rhythmic facing update so Link can sidestep and flank behind his shield!
  LDA.w SprTimerB, X : BNE .keep_facing
  LDA.b $0B : STA.w SprMiscC, X
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase2 : BNE .lock_p2
  LDA.b #!Cap_FaceLockP1 : BRA .store_lock
  .lock_p2
  LDA.b #!Cap_FaceLockP2
  .store_lock
  STA.w SprTimerB, X
  ; Re-evaluate shield immediately after facing changes.
  JSR CaptainPhantom_SetArmor
  .keep_facing

  ; Compute delta to Link and stalk toward him (holding !Cap_HoldRange clearance).
  JSR CaptainPhantom_CalcDeltaAndRange
  PHP ; save in-range carry across movement
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase2 : BNE .spd_p2
  LDA.b #!Cap_StalkSpeedP1 : BRA .set_spd
  .spd_p2
  LDA.b #!Cap_StalkSpeedP2
  .set_spd
  STA.b $02 ; active stalk speed

  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  ; X advance if |dx| >= !Cap_HoldRange
  REP #$20
  LDA.b $08 : CMP.w #!Cap_HoldRange : BCC .no_x_move
  SEP #$20
  LDA.b $05 : BMI .x_neg
  LDA.b $02 : STA.w SprXSpeed, X : BRA .check_y_move
  .x_neg
  LDA.b #$00 : SEC : SBC.b $02 : STA.w SprXSpeed, X : BRA .check_y_move
  .no_x_move
  SEP #$20

  .check_y_move
  REP #$20
  LDA.b $0A : CMP.w #!Cap_HoldRange : BCC .no_y_move
  SEP #$20
  LDA.b $07 : BMI .y_neg
  LDA.b $02 : STA.w SprYSpeed, X : BRA .do_move
  .y_neg
  LDA.b #$00 : SEC : SBC.b $02 : STA.w SprYSpeed, X : BRA .do_move
  .no_y_move
  SEP #$20

  .do_move
  LDA.w SprXSpeed, X : ORA.w SprYSpeed, X : BEQ .after_move
  JSL Sprite_Move
  JSL Sprite_CheckTileCollision
  JSR CaptainPhantom_ClampArena
  .after_move
  JSR CaptainPhantom_TakeHits
  LDA.w SprAction, X : CMP.b #!Cap_ActStalk : BEQ .still_stalking
  PLP ; balance saved range carry before early return!
  RTS

  .still_stalking
  ; Check attack cooldown + engage range.
  PLP ; restore in-range carry
  BCC .wait
  LDA.w SprTimerC, X : BNE .wait
  ; Phase 2 alternates Spectral PhaseStep -> Double Dash and direct Double Dash.
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase2 : BEQ .start_p1_windup
  LDA.w !Cap_StepCd, X : BNE .p2_direct_combo
  LDA.b #$01 : STA.w !Cap_StepCd, X
  JSR CaptainPhantom_EnterPhaseStep
  RTS
  .p2_direct_combo
  DEC.w !Cap_StepCd, X
  LDA.w SprMiscD, X : ORA.b #!Cap_FlagComboBeat2 : STA.w SprMiscD, X
  LDA.b #!Cap_WindupP2 : JSR CaptainPhantom_EnterWindup
  RTS

  .start_p1_windup
  LDA.b #!Cap_WindupP1 : JSR CaptainPhantom_EnterWindup
  .wait
  RTS
}

; A = windup duration frames.
CaptainPhantom_EnterWindup:
{
  STA.w SprTimerA, X
  LDA.b #!Cap_ActWindup : STA.w SprAction, X
  LDA.b #!Cap_PoseWindup : STA.w SprMiscA, X
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.b $0B : STA.w SprMiscC, X
  LDA.b #$25 : JSL Sound_SetSfx3PanLong ; metallic blade draw tell
  RTS
}

CaptainPhantom_EnterPhaseStep:
{
  LDA.b #!Cap_ActPhaseStep : STA.w SprAction, X
  LDA.b #!Cap_PosePhase : STA.w SprMiscA, X
  LDA.b #!Cap_PhaseStepTime : STA.w SprTimerA, X
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.b #$29 : JSL Sound_SetSfx2PanLong ; spectral blink cue
  RTS
}

; =============================================================================
; State 3: Windup / Guard Tell
; =============================================================================

CaptainPhantom_Windup:
{
  LDA.b #!Cap_PoseWindup : STA.w SprMiscA, X
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  ; Track Link for first half of windup, then lock facing so Link can sidestep.
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase2 : BNE .half_p2
  LDA.b #(!Cap_WindupP1/2) : BRA .cmp_half
  .half_p2
  LDA.b #(!Cap_WindupP2/2)
  .cmp_half
  CMP.w SprTimerA, X : BCS .locked
  LDA.b $0B : STA.w SprMiscC, X
  JSR CaptainPhantom_SetArmor
  .locked
  JSR CaptainPhantom_TakeHits
  LDA.w SprAction, X : CMP.b #!Cap_ActWindup : BNE .done
  LDA.w SprTimerA, X : BNE .done
  ; Launch Dash-Thrust!
  LDA.b #!Cap_ActDashThrust : STA.w SprAction, X
  LDA.b #!Cap_PoseDash : STA.w SprMiscA, X
  LDA.b #!Cap_DashFrames : STA.w SprTimerA, X
  JSR CaptainPhantom_SetDashSpeed
  LDA.b #$06 : JSL Sound_SetSfx2PanLong ; heavy slash dash SFX
  .done
  RTS
}

CaptainPhantom_SetDashSpeed:
{
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase2 : BNE .p2
  LDA.b #!Cap_DashSpeedP1 : BRA .apply
  .p2
  LDA.b #!Cap_DashSpeedP2
  .apply
  STA.b $02
  LDA.w SprMiscC, X : AND.b #$03
  BEQ .east
  CMP.b #$01 : BEQ .west
  CMP.b #$02 : BEQ .south
  ; north
  LDA.b #$00 : SEC : SBC.b $02 : STA.w SprYSpeed, X : RTS
  .east
  LDA.b $02 : STA.w SprXSpeed, X : RTS
  .west
  LDA.b #$00 : SEC : SBC.b $02 : STA.w SprXSpeed, X : RTS
  .south
  LDA.b $02 : STA.w SprYSpeed, X : RTS
}

; =============================================================================
; State 4: Brisk Darknut Dash-Thrust (with Directional Blade Reach)
; =============================================================================

CaptainPhantom_DashThrust:
{
  LDA.b #!Cap_PoseDash : STA.w SprMiscA, X
  JSL Sprite_Move
  JSL Sprite_CheckTileCollision
  JSR CaptainPhantom_ClampArena
  ; $0D is non-zero if clamped at arena edge.
  LDA.b $0D : PHA

  ; Contact + forward blade-tip damage only when art is live on screen.
  JSR CaptainPhantom_DrawReady : BCC .no_contact
  JSL Sprite_CheckDamageToPlayer
  JSR CaptainPhantom_CheckBladeReach
  .no_contact

  JSR CaptainPhantom_TakeHits
  LDA.w SprAction, X : CMP.b #!Cap_ActDashThrust : BEQ .check_end
  PLA ; balance saved clamped flag
  RTS

  .check_end
  PLA : BNE .end_dash ; hit arena boundary
  LDA.w $0E70, X : AND.b #$0F : BNE .end_dash ; hit solid tile
  LDA.w SprTimerA, X : BNE .done

  .end_dash
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  ; Phase 2 Double Dash-Thrust: chain into rapid 2nd-beat Windup if queued!
  LDA.w SprMiscD, X : AND.b #!Cap_FlagComboBeat2 : BEQ .to_recover
  LDA.w SprMiscD, X : AND.b #($FF-!Cap_FlagComboBeat2) : STA.w SprMiscD, X
  JSL Sprite_DirectionToFacePlayer : STY.b $0B
  LDA.b #!Cap_ComboWindup : JSR CaptainPhantom_EnterWindup
  RTS

  .to_recover
  LDA.b #!Cap_ActRecover : STA.w SprAction, X
  LDA.b #!Cap_PoseRecover : STA.w SprMiscA, X
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase2 : BNE .rec_p2
  LDA.b #!Cap_RecoverP1 : BRA .store_rec
  .rec_p2
  LDA.b #!Cap_RecoverP2
  .store_rec
  STA.w SprTimerA, X
  .done
  RTS
}

; Project a forward +16 px blade-tip contact check along SprMiscC,X without
; leaving any persistent change to (SprX, SprXH, SprY, SprYH).
CaptainPhantom_CheckBladeReach:
{
  LDA.w SprX, X : PHA : LDA.w SprXH, X : PHA
  LDA.w SprY, X : PHA : LDA.w SprYH, X : PHA
  LDA.w SprMiscC, X : AND.b #$03
  BEQ .east
  CMP.b #$01 : BEQ .west
  CMP.b #$02 : BEQ .south
  ; north
  LDA.w SprY, X : SEC : SBC.b #!Cap_BladeReachPx : STA.w SprY, X
  BCS .probe : DEC.w SprYH, X : BRA .probe
  .east
  LDA.w SprX, X : CLC : ADC.b #!Cap_BladeReachPx : STA.w SprX, X
  BCC .probe : INC.w SprXH, X : BRA .probe
  .west
  LDA.w SprX, X : SEC : SBC.b #!Cap_BladeReachPx : STA.w SprX, X
  BCS .probe : DEC.w SprXH, X : BRA .probe
  .south
  LDA.w SprY, X : CLC : ADC.b #!Cap_BladeReachPx : STA.w SprY, X
  BCC .probe : INC.w SprYH, X
  .probe
  JSL Sprite_CheckDamageToPlayer
  PLA : STA.w SprYH, X : PLA : STA.w SprY, X
  PLA : STA.w SprXH, X : PLA : STA.w SprX, X
  RTS
}

; =============================================================================
; State 5 & 6: Vulnerable Recovery & Hit Stagger
; =============================================================================

CaptainPhantom_Recover:
{
  LDA.b #!Cap_PoseRecover : STA.w SprMiscA, X
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  JSR CaptainPhantom_TakeHits
  LDA.w SprAction, X : CMP.b #!Cap_ActRecover : BNE .done
  LDA.w SprTimerA, X : BNE .done
  JSR CaptainPhantom_ReturnToStalk
  .done
  RTS
}

CaptainPhantom_Stagger:
{
  LDA.b #!Cap_PoseStagger : STA.w SprMiscA, X
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.w SprTimerA, X : BNE .done
  JSR CaptainPhantom_ReturnToStalk
  .done
  RTS
}

CaptainPhantom_ReturnToStalk:
{
  LDA.b #!Cap_ActStalk : STA.w SprAction, X
  LDA.b #!Cap_PoseStalk : STA.w SprMiscA, X
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.b $0B : STA.w SprMiscC, X
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase2 : BNE .p2
  LDA.b #!Cap_FaceLockP1 : STA.w SprTimerB, X
  LDA.b #!Cap_AttackCdP1 : STA.w SprTimerC, X
  RTS
  .p2
  LDA.b #!Cap_FaceLockP2 : STA.w SprTimerB, X
  LDA.b #!Cap_AttackCdP2 : STA.w SprTimerC, X
  RTS
}

; =============================================================================
; State 7 & 8: Phase 2 Enrage ("PhaseShift") & Spectral Blink ("PhaseStep")
; =============================================================================

CaptainPhantom_PhaseShift:
{
  LDA.b #!Cap_PosePhase : STA.w SprMiscA, X
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.b $0B : STA.w SprMiscC, X
  ; Rapid enrage flash pulse
  LDA.w SprTimerA, X : AND.b #$02 : BEQ .no_flash
  LDA.b #$0F : STA.w SprFlash, X
  .no_flash
  LDA.w SprTimerA, X : BNE .done
  ; Launch right into Phase 2's signature Spectral PhaseStep -> Double Dash!
  LDA.b #$01 : STA.w !Cap_StepCd, X
  JSR CaptainPhantom_EnterPhaseStep
  .done
  RTS
}

CaptainPhantom_PhaseStep:
{
  LDA.b #!Cap_PosePhase : STA.w SprMiscA, X
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  ; At midpoint (SprTimerA == 10), blink to Link's open flank inside arena bounds.
  LDA.w SprTimerA, X : CMP.b #(!Cap_PhaseStepTime/2) : BNE .check_done
  JSR CaptainPhantom_BlinkToFlank
  .check_done
  LDA.w SprTimerA, X : BNE .done
  ; Immediately queue 2-Beat Double Dash-Thrust!
  LDA.w SprMiscD, X : ORA.b #!Cap_FlagComboBeat2 : STA.w SprMiscD, X
  JSL Sprite_DirectionToFacePlayer : STY.b $0B
  LDA.b #!Cap_WindupP2 : JSR CaptainPhantom_EnterWindup
  .done
  RTS
}

; Reposition ~48 px to Link's open side (away from the nearest wall) on the
; arena quadrant, clamped strictly inside [!Cap_MinX..!Cap_MaxX] x [!Cap_MinY..!Cap_MaxY].
CaptainPhantom_BlinkToFlank:
{
  ; Choose horizontal flank away from wall: if LinkX_lo >= MidX, blink West (-48), else East (+48).
  LDA.w !Cap_HomeXH, X : STA.w SprXH, X
  LDA.w !Cap_HomeYH, X : STA.w SprYH, X
  LDA.b $22 : CMP.b #!Cap_MidX : BCS .blink_west
  CLC : ADC.b #!Cap_StepOffsetPx : BCC .store_x
  LDA.b #!Cap_MaxX : BRA .store_x
  .blink_west
  SEC : SBC.b #!Cap_StepOffsetPx : BCS .store_x
  LDA.b #!Cap_MinX
  .store_x
  STA.w SprX, X

  ; Slight vertical offset toward arena center so he flanks at a clean angle.
  LDA.b $20 : CMP.b #!Cap_MidY : BCS .blink_north
  CLC : ADC.b #$10 : BCC .store_y
  LDA.b #!Cap_MaxY : BRA .store_y
  .blink_north
  SEC : SBC.b #$10 : BCS .store_y
  LDA.b #!Cap_MinY
  .store_y
  STA.w SprY, X

  JSR CaptainPhantom_ClampArena
  JSL Sprite_DirectionToFacePlayer : STY.b $0B
  TYA : STA.w SprMiscC, X
  LDA.b #$29 : JSL Sound_SetSfx2PanLong
  RTS
}

; =============================================================================
; Hardware-Exact DMGTABLE Row ($7F6B90 -> vanilla DamageSubclassValue $0DB8F1)
; =============================================================================

CaptainPhantom_InstallDamageTable:
{
  PHX
  LDX.b #$0F
  .loop
  LDA.l CaptainPhantom_DamageTable, X : STA.l !Cap_DmgRow, X
  DEX : BPL .loop
  PLX
  RTS
}

; Each byte is a subclass index (0..7) into vanilla DamageSubclassValue ($0DB8F1):
;   0:Boom=0       1:Swd1=0($00)  2:Swd2=1($04)  3:Swd3/Spin2=1($08->cap 6)
;   4:Swd4=3($08->cap 6)  5:Swd5=3($08->cap 6)  6:Arrow=1($04)  7:Hook=0
;   8:Bomb=1($04)  9:SilvArr=0    A:Powd=0       B:Fire=0
;   C:Ice=0        D:Bombos=0     E:Ether=0      F:Quake=0
CaptainPhantom_DamageTable:
  db $00, $00, $01, $01, $03, $03, $01, $00
  db $01, $00, $00, $00, $00, $00, $00, $00
