; =============================================================================
; Captain Phantom - D3 Kalyxo Castle Boss (Room $0029), Sprite $B9
;
; Three-Phase Minish Cap Darknut Commander duel (v2):
;   Phase 1 (32 -> 22 HP, Disciplined Knight):
;     Tactical Stalk (clamped to $29 carpet/interior, rhythmic facing lock +
;       periodic diagonal strafe so Link can sidestep/flank; 2 consecutive
;       frontal shield clinks snap straight into a telegraphed counter-Windup)
;     -> Coil-Back Windup Tell (coils ~4 px opposite facing + metallic blade
;       draw SFX $25; tracks first half, then midpoint facing lock SFX $26 +
;       rhythmic SprFlash glint pulse so Link clearly sees when to sidestep)
;     -> Brisk Darknut Dash-Thrust (~73 px, directional blade-tip reach,
;       arena-clamped & tile-collision-aware; wall-slam matador dodge triggers
;       brief screen shake + heavy thud SFX $21 + +16f bonus stun opening!)
;     -> Clear Recovery Opening (~0.90 s, shield completely down: all 4 angles
;       open to Meadow Blade & Bow Lv1).
;   Phase 2 (21 -> 11 HP, Phantom Commander):
;     Dramatic PhaseShift (36f enrage flash + SFX $26 + rumble micro-quake +
;       harmless close-range pushback if Link is hugging)
;     -> Alternates Spectral PhaseStep flank blink (zero blink contact damage)
;       -> 2-Beat Double Dash-Thrust (Dash 1 -> snappy 18f pivot Windup ->
;       Dash 2 -> Recovery Opening).
;   Phase 3 (10 -> 0 HP, Spectral Overdrive):
;     Crisp 2nd PhaseShift (24f electric flash + SFX $26 + rumble + safe push)
;     -> Faster Spectral PhaseStep (16f) -> 3-Beat Relentless Dash-Thrust Combo
;       (Dash 1 -> 14f pivot -> Dash 2 -> 14f pivot -> Final Dash 3 -> generous
;       58f exhausted Recovery opening!).
;
; Gust Jar & Directional Shield Weapon Synergy:
;   - Frontal hits during Stalk/Windup/DashThrust clink off his shield
;     (ImperviousAll + DeflectArrow + ImperviousArrow).
;   - Gust Jar Blast Wave ($0273==2, $027A>0 within 28 px) during Stalk,
;     Windup, or DashThrust SHATTERS his guard: knocks him back ~12 px
;     (arena-clamped), cancels attacks/combos, plays stagger clang SFX $27 +
;     brief micro-quake, flashes him, and drops him into a 48f open Recover
;     window (shield completely down!). Inhale ($0273==1) triggers mild
;     spectral wind-resistance shimmer without letting him be swallowed
;     (!Statue=01 sets SprDefl.$20 boss-class exclusion in GustJar).
;   - Flanking beside/behind him (link_dir != SprMiscC) OR punishing Recover
;     / Stagger bypasses his shield:
;       * Meadow Blade normal slash = 4 dmg (8 hits to defeat 32 HP)
;       * Meadow Blade spin attack  = 6 dmg (single-hit cap = 6 HP)
;       * Bow Lv1 arrow ($54 TR)    = 4 dmg (clinks frontal shield, hits open!)
;       * Fighter Sword (Sword < 2) still clinks; Bow still works when open.
;
; Art Binding Seam (CaptainPhantom_Draw):
;   - Semantic pose is always published in SprMiscA,X:
;       0=Stalk, 1=Windup, 2=DashThrust, 3=Recover, 4=Stagger, 5=PhaseShift/Blink
;     matching castle_darknut.asm's exact pose convention, and SprMiscC,X holds
;     cardinal facing (0=E, 1=W, 2=S, 3=N).
;   - CaptainPhantom_DrawDarknut renders 1 plume + <=7 body + 1 grounded 16x16
;     vanilla shadow ($6C, Priority 2+, SP4 $08) in 9 OAM slots (!NbrTiles=09).
;
; Room $29 keeps tags 37 (kill enemy -> crystal/prize) and 21 (clear -> door).
; Zero edits to $54/$55/$56/$80; lives in Bank $79 sprite overflow (DBR=$00).
; =============================================================================

!SPRID              = Sprite_CaptainPhantom
!NbrTiles           = 09  ; 10 OAM slots (1 plume + 7 body + 1 grounded shadow + 1 spare)
!Harmless           = 00
!HVelocity          = 00
!Health             = 32  ; P1: 32..22, P2: 21..11, P3: 10..0 (8 slashes @ 4 dmg)
!Damage             = 04  ; 1-heart bump class during DashThrust + blade reach
!DeathAnimation     = 00
!ImperviousAll      = 01  ; Managed dynamically by CaptainPhantom_SetArmor
!SmallShadow        = 00
!Shadow             = 00  ; CaptainPhantom_DrawDarknut emits grounded shadow directly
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
!Statue             = 01  ; Sets SprDefl.$20 so Gust Jar inhale never swallows boss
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

; --- Semantic Draw Poses (SprMiscA, X; matches castle_darknut.asm 0..5) ---
!Cap_PoseStalk     = $00
!Cap_PoseWindup    = $01
!Cap_PoseDash      = $02
!Cap_PoseRecover   = $03
!Cap_PoseStagger   = $04
!Cap_PosePhase     = $05

; --- Boss Flags (SprMiscD, X) ---
!Cap_FlagPhase2        = $01 ; Phase 2 ("Phantom Commander") active (HP <= 21)
!Cap_FlagPhase3        = $02 ; Phase 3 ("Spectral Overdrive") active (HP <= 10)
!Cap_FlagShieldUp      = $04 ; Live frontal shield state (1=blocking, 0=open/flanked)
!Cap_FlagWindupLocked  = $08 ; Midpoint facing lock crossed (lock cue SFX played)
!Cap_FlagStrafeNeg     = $10 ; Perpendicular stalk strafe sign toggle
!Cap_FlagComboPivot    = $20 ; Current Windup is a mid-combo pivot
!Cap_FlagFrontalClink1 = $40 ; 1 frontal shield clink recorded during Stalk

; --- Gust Jar WRAM Mirrors (Bank $00 $0273-$027E, see Items/gust_jar.asm) ---
!Cap_GustState   = $0273 ; 0=idle, 1=inhale, 2=blast wave
!Cap_GustDir     = $0277 ; 0=U, 2=D, 4=L, 6=R
!Cap_GustWaveTmr = $027A ; blast wave active countdown
!Cap_GustWaveXL  = $027B ; blast wave 16-bit world X
!Cap_GustWaveXH  = $027C
!Cap_GustWaveYL  = $027D ; blast wave 16-bit world Y
!Cap_GustWaveYH  = $027E

; --- Tuning Constants ---
!Cap_Phase2Hp        = 21  ; Trigger Phase 2 when HP <= 21 (32..22 = P1)
!Cap_Phase3Hp        = 10  ; Trigger Phase 3 when HP <= 10 (21..11 = P2, 10..0 = P3)
!Cap_MaxHitDamage    = 6   ; Cap single hit (Meadow slash=4, Spin=6, Bow=4)
!Cap_StalkSpeedP1    = $0E ; ~0.9 px/frame purposeful advance
!Cap_StalkSpeedP2    = $12 ; ~1.1 px/frame aggressive Phase 2 stalk
!Cap_StalkSpeedP3    = $15 ; ~1.3 px/frame relentless Phase 3 stalk
!Cap_StrafeSpeed     = $06 ; ~0.375 px/frame perpendicular tactical strafe
!Cap_CoilSpeed       = $08 ; ~0.5 px/frame windup coil-back (~4 px over 8f)
!Cap_CoilFrames      = 8   ; Normal windup coil-back duration
!Cap_CoilPivotFrames = 4   ; Rapid combo-pivot coil-back duration
!Cap_DashSpeedP1     = $2A ; ~2.6 px/frame * 28f = ~73 px dash-thrust
!Cap_DashSpeedP2     = $30 ; ~3.0 px/frame * 28f = ~84 px dash-thrust
!Cap_DashSpeedP3     = $34 ; ~3.25 px/frame * 28f = ~91 px overdrive dash
!Cap_DashFramesP1    = 28  ; ~73 px deliberate knight dash-thrust
!Cap_DashFramesP2    = 24  ; ~72 px brisk Phase 2 double-thrust beat
!Cap_DashFramesP3    = 20  ; ~65 px lightning-fast Phase 3 3-beat flurry
!Cap_WindupP1        = 38  ; ~0.63 s telegraphed coil-back + lock glint
!Cap_WindupP2        = 28  ; ~0.47 s brisk Phase 2 wind-up
!Cap_WindupP3        = 24  ; ~0.40 s sharp Phase 3 wind-up
!Cap_ComboWindupP2   = 18  ; ~0.30 s snappy Phase 2 pivot wind-up
!Cap_ComboWindupP3   = 14  ; ~0.23 s crisp Phase 3 overdrive pivot
!Cap_RecoverP1       = 54  ; ~0.90 s clear punish window
!Cap_RecoverP2       = 44  ; ~0.73 s tighter Phase 2 punish window
!Cap_RecoverP3       = 58  ; ~0.97 s generous exhausted opening after 3-beat combo!
!Cap_WallSlamBonus   = 16  ; +16f bonus stun when matador-dodged into a wall!
!Cap_GustRecoverTime = 48  ; 48f open shield-shattered punish window on Gust Blast!
!Cap_GustHitRange    = $1C ; 28 px hit radius for Gust Jar Blast Wave guard-break
!Cap_GustInhaleRange = $48 ; 72 px shimmer range during Gust Jar inhale
!Cap_GustKnockPx     = $0C ; 12 px knockback on Blast Wave guard-break
!Cap_StaggerFrames   = 18
!Cap_PhaseShiftP2    = 36  ; ~0.60 s dramatic Phase 2 roar + flash
!Cap_PhaseShiftP3    = 24  ; ~0.40 s crisp Phase 3 overdrive burst
!Cap_PhaseStepP2     = 20  ; ~0.33 s spectral blink (reposition at midpoint 10)
!Cap_PhaseStepP3     = 16  ; ~0.27 s faster Phase 3 blink (reposition at midpoint 8)
!Cap_FaceLockP1      = 14  ; Facing update cadence during Stalk (flankable!)
!Cap_FaceLockP2      = 10
!Cap_FaceLockP3      = 8
!Cap_AttackCdP1      = 28
!Cap_AttackCdP2      = 18
!Cap_AttackCdP3      = 14
!Cap_HoldRange       = $14 ; Stop walking closer than 20 px
!Cap_StrafeRange     = $50 ; Add tactical flanking strafe within 80 px
!Cap_EngageRange     = $70 ; Trigger Windup/PhaseStep within 112 px
!Cap_PushLinkRange   = $1C ; Safe close-range pushback radius during PhaseShift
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
!Cap_PrevHp = SprSubtype ; Persistent HP tracker ($0E30) — catches pre-frame sword/arrow hits!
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
  STZ.w SprMiscB, X              ; 0 combo beats remaining
  LDA.b #$02 : STA.w SprMiscC, X ; Face South toward Link entering Room $29
  STZ.w SprMiscD, X              ; Phase 1, no flags, shield evaluated below
  STZ.w !Cap_StepCd, X
  LDA.b #$18 : STA.w SprTimerA, X
  LDA.b #!Cap_FaceLockP1 : STA.w SprTimerB, X
  LDA.b #!Cap_AttackCdP1 : STA.w SprTimerC, X
  STZ.w SprTimerD, X
  STZ.w SprTimerE, X
  STZ.w $011A : STZ.w $011B : STZ.w $011C : STZ.w $011D
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.w SprHealth, X : STA.w !Cap_PrevHp, X ; track HP persistently across pre-frame damage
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
  ; Always clear micro-quake offsets cleanly on death so room never stays offset!
  LDA.w SprTimerE, X : BEQ .mark_defeated
  STZ.w SprTimerE, X
  STZ.w $011A : STZ.w $011B : STZ.w $011C : STZ.w $011D
  .mark_defeated
  ; Native room exit copies $0403 to SRAM; Save & Quit in room does not.
  %SetBossDefeated()
  .done
  PLB
  RTL
}

; =============================================================================
; Draw Seam (Mighty Darknut 4bpp Art + Grounded Shadow + SP5 Low Phantom Pal)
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
; Predicates, Micro-Quake, Directional Shield, and Damage Handling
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

; Drive brief vertical micro-quake ($011C) from SprTimerE,X and guarantee
; clean zeroing of $011A..$011D when timer finishes.
CaptainPhantom_RunQuake:
{
  LDA.w SprTimerE, X : BEQ .done
  CMP.b #$01 : BEQ .clear
  AND.b #$01 : ASL A : STA.w $011C ; alternates 0 / +2 px crisp impact shake
  STZ.w $011D
  STZ.w $011A : STZ.w $011B
  RTS
  .clear
  STZ.w $011A : STZ.w $011B : STZ.w $011C : STZ.w $011D
  .done
  RTS
}

; Expects $0B = link_dir (0=E, 1=W, 2=S, 3=N) from Sprite_DirectionToFacePlayer.
; Sets SprGfxProps.$40 (ImperviousAll), SprTileDie.$08 (DeflectArrow),
; SprDefl.$02 (ImperviousArrow), SprDefl.$04 (ImpervSwordHammer), and
; SprMiscD.$04 (ShieldUp mirror). Preserves SprDefl.$20 (!Statue boss lock).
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

; Enforce single-hit cap (6 HP), trigger stagger hit-flash, handle 3-phase
; escalation (Phase 2 <= 21 HP, Phase 3 <= 10 HP), and detect consecutive
; frontal shield clinks during Stalk to trigger a telegraphed counter-Windup.
; Uses persistent !Cap_PrevHp (SprSubtype) so damage applied BEFORE our sprite
; runs (e.g. vanilla sword check or Bow/Bomb Ancilla_Main) is ALWAYS caught
; with zero reliance on DP $0C across Sprite_CheckDamageFromPlayer!
CaptainPhantom_TakeHits:
{
  LDA.b $47 : STA.b $0E    ; snapshot Link clink recoil timer BEFORE damage check
  JSL Sprite_CheckDamageFromPlayer
  LDA.w SprState, X : CMP.b #$06 : BNE .not_dead_yet
  ; Guard against >6 HP overkill skipping phases or one-shotting from >6 HP.
  LDA.w !Cap_PrevHp, X : CMP.b #(!Cap_MaxHitDamage+1) : BCC .real_death
  SEC : SBC.b #!Cap_MaxHitDamage : STA.w SprHealth, X
  LDA.b #$09 : STA.w SprState, X
  BRA .damaged
  .real_death
  STZ.w !Cap_PrevHp, X
  RTS

  .not_dead_yet
  LDA.w !Cap_PrevHp, X : CMP.w SprHealth, X : BEQ .no_damage
  BCC .sync_hp ; defensive: HP increased
  SEC : SBC.w SprHealth, X
  CMP.b #(!Cap_MaxHitDamage+1) : BCC .damaged
  ; Clamp single-hit delta to !Cap_MaxHitDamage (e.g. Spin Attack = 6 HP).
  LDA.w !Cap_PrevHp, X : SEC : SBC.b #!Cap_MaxHitDamage : STA.w SprHealth, X

  .damaged
  LDA.w SprHealth, X : STA.w !Cap_PrevHp, X
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  STZ.w SprMiscB, X
  LDA.w SprMiscD, X
  AND.b #($FF-!Cap_FlagWindupLocked-!Cap_FlagComboPivot-!Cap_FlagFrontalClink1)
  STA.w SprMiscD, X

  ; Check Phase 3 transition first (HP <= 10 and not yet in Phase 3).
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase3 : BNE .do_stagger
  LDA.w SprHealth, X : CMP.b #(!Cap_Phase3Hp+1) : BCS .check_phase2
  ; Enter Phase 3 ("Spectral Overdrive")! Ensure Phase 2 flag is also set.
  LDA.w SprMiscD, X : ORA.b #(!Cap_FlagPhase2|!Cap_FlagPhase3) : STA.w SprMiscD, X
  LDA.b #!Cap_PhaseShiftP3 : JSR CaptainPhantom_EnterPhaseShift
  RTS

  .check_phase2
  ; Check Phase 2 transition (HP <= 21 and not yet in Phase 2).
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase2 : BNE .do_stagger
  LDA.w SprHealth, X : CMP.b #(!Cap_Phase2Hp+1) : BCS .do_stagger
  ; Enter Phase 2 ("Phantom Commander")!
  LDA.w SprMiscD, X : ORA.b #!Cap_FlagPhase2 : STA.w SprMiscD, X
  LDA.b #!Cap_PhaseShiftP2 : JSR CaptainPhantom_EnterPhaseShift
  RTS

  .do_stagger
  LDA.b #!Cap_ActStagger : STA.w SprAction, X
  LDA.b #!Cap_PoseStagger : STA.w SprMiscA, X
  LDA.b #!Cap_StaggerFrames : STA.w SprTimerA, X
  LDA.b #$0F : STA.w SprFlash, X
  RTS

  .sync_hp
  LDA.w SprHealth, X : STA.w !Cap_PrevHp, X
  .no_damage
  ; Frontal Clink Counter: if Link's sword just clinked our raised shield
  ; during Stalk ($0E == 0 && $47 != 0), count up to 2 clinks -> counter-Windup!
  LDA.w SprAction, X : CMP.b #!Cap_ActStalk : BNE .ret
  LDA.w SprMiscD, X : AND.b #!Cap_FlagShieldUp : BEQ .ret
  LDA.b $0E : BNE .ret
  LDA.b $47 : BEQ .ret
  LDA.w SprMiscD, X : AND.b #!Cap_FlagFrontalClink1 : BNE .counter_windup
  LDA.w SprMiscD, X : ORA.b #!Cap_FlagFrontalClink1 : STA.w SprMiscD, X
  LDA.b #$07 : STA.w SprFlash, X ; crisp shield spark flash on 1st clink
  .ret
  RTS

  .counter_windup
  LDA.w SprMiscD, X : AND.b #($FF-!Cap_FlagFrontalClink1-!Cap_FlagComboPivot) : STA.w SprMiscD, X
  JSR CaptainPhantom_QueuePhaseCombo
  JSR CaptainPhantom_GetPhaseWindup
  JSR CaptainPhantom_EnterWindup
  RTS
}

; Entry: A = PhaseShift duration (36f P2 / 24f P3).
CaptainPhantom_EnterPhaseShift:
{
  STA.w SprTimerA, X
  LDA.b #!Cap_ActPhaseShift : STA.w SprAction, X
  LDA.b #!Cap_PosePhase : STA.w SprMiscA, X
  LDA.b #$1F : STA.w SprFlash, X
  LDA.b #$0E : STA.w SprTimerE, X ; dramatic rumble micro-quake
  LDA.b #$26 : JSL Sound_SetSfx3PanLong ; dramatic phase-shift roar/clang
  JSR CaptainPhantom_SetArmor
  JSR CaptainPhantom_PushLinkBack
  RTS
}

; Harmless close-range pushback if Link is hugging Captain Phantom on PhaseShift
; (uses vanilla $27/$28/$29/$C7 recoil velocity — zero HP damage, wall-safe).
CaptainPhantom_PushLinkBack:
{
  JSR CaptainPhantom_CalcDeltaAndRange
  REP #$20
  LDA.b $08 : CMP.w #!Cap_PushLinkRange : BCS .far
  LDA.b $0C : CMP.w #!Cap_PushLinkRange : BCS .far
  SEP #$20
  ; X push velocity away from boss ($28)
  LDA.b $05 : BMI .push_west
  LDA.b #$18 : BRA .store_px
  .push_west
  LDA.b #$E8
  .store_px
  STA.b $28
  ; Y push velocity away from boss ($27)
  LDA.b $07 : BMI .push_north
  LDA.b #$18 : BRA .store_py
  .push_north
  LDA.b #$E8
  .store_py
  STA.b $27
  LDA.b #$08 : STA.b $29 : STA.b $C7
  STZ.b $24 : STZ.b $25
  RTS
  .far
  SEP #$20
  RTS
}

; =============================================================================
; Gust Jar Synergy: Inhale Shimmer & Blast Wave Guard-Break
; =============================================================================

; Called during Stalk, Windup, and DashThrust.
; Out: C=1 if Blast Wave shattered guard and transitioned to ACT_RECOVER; else C=0.
CaptainPhantom_CheckGustJar:
{
  LDA.w !Cap_GustState : BEQ .none
  CMP.b #$02 : BEQ .check_wave
  CMP.b #$01 : BNE .none

  ; State 1 (Inhale): subtle spectral wind-resistance shimmer if Link is nearby.
  JSR CaptainPhantom_CalcDeltaAndRange
  REP #$20
  LDA.b $08 : CMP.w #!Cap_GustInhaleRange : BCS .inhale_far
  LDA.b $0C : CMP.w #!Cap_GustInhaleRange : BCS .inhale_far
  SEP #$20
  LDA.b $1A : AND.b #$07 : BNE .none
  LDA.b #$03 : STA.w SprFlash, X
  CLC : RTS
  .inhale_far
  SEP #$20
  .none
  CLC : RTS

  .check_wave
  LDA.w !Cap_GustWaveTmr : BEQ .none
  ; Compute 16-bit |(BossX + 8) - GustWaveX| and |(BossY + 8) - GustWaveY|.
  REP #$20
  LDA.w SprXH, X : AND.w #$00FF : XBA : STA.b $00
  SEP #$20
  LDA.w SprX, X : STA.b $00
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0008 : SEC : SBC.w !Cap_GustWaveXL
  BPL .gx : EOR.w #$FFFF : INC A : .gx
  CMP.w #!Cap_GustHitRange : BCC + : JMP .wave_miss : +

  LDA.w SprYH, X : AND.w #$00FF : XBA : STA.b $00
  SEP #$20
  LDA.w SprY, X : STA.b $00
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0008 : SEC : SBC.w !Cap_GustWaveYL
  BPL .gy : EOR.w #$FFFF : INC A : .gy
  CMP.w #!Cap_GustHitRange : BCC + : JMP .wave_miss : +
  SEP #$20

  ; GUARD SHATTERED! Knock boss back ~12 px along !Cap_GustDir (0=U,2=D,4=L,6=R).
  LDA.w !Cap_GustDir : AND.b #$06
  BEQ .kb_up
  CMP.b #$02 : BEQ .kb_down
  CMP.b #$04 : BEQ .kb_left
  ; right (+12 px)
  LDA.w SprX, X : CLC : ADC.b #!Cap_GustKnockPx : STA.w SprX, X
  BCC .kb_clamp : INC.w SprXH, X : BRA .kb_clamp
  .kb_left
  LDA.w SprX, X : SEC : SBC.b #!Cap_GustKnockPx : STA.w SprX, X
  BCS .kb_clamp : DEC.w SprXH, X : BRA .kb_clamp
  .kb_down
  LDA.w SprY, X : CLC : ADC.b #!Cap_GustKnockPx : STA.w SprY, X
  BCC .kb_clamp : INC.w SprYH, X : BRA .kb_clamp
  .kb_up
  LDA.w SprY, X : SEC : SBC.b #!Cap_GustKnockPx : STA.w SprY, X
  BCS .kb_clamp : DEC.w SprYH, X

  .kb_clamp
  JSR CaptainPhantom_ClampArena
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  STZ.w SprMiscB, X
  LDA.w SprMiscD, X
  AND.b #($FF-!Cap_FlagWindupLocked-!Cap_FlagComboPivot-!Cap_FlagFrontalClink1)
  STA.w SprMiscD, X
  LDA.b #!Cap_ActRecover : STA.w SprAction, X
  LDA.b #!Cap_PoseRecover : STA.w SprMiscA, X
  LDA.b #!Cap_GustRecoverTime : STA.w SprTimerA, X
  LDA.b #$17 : STA.w SprFlash, X
  LDA.b #$06 : STA.w SprTimerE, X ; crisp 6f shield-shatter quake
  LDA.b #$27 : JSL Sound_SetSfx2PanLong ; stagger/clang guard-break SFX
  LDA.b #$01 : STA.w !Cap_GustWaveTmr   ; burst wave cleanly on next GustJar tick
  JSR CaptainPhantom_SetArmor           ; drop shield immediately!
  SEC : RTS

  .wave_miss
  SEP #$20
  CLC : RTS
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
; Out: $08..$09 = |dx|, $0C..$0D = |dy| (leaves $0B link_dir 100% intact!).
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
  STA.b $0C ; |dy|

  LDA.b $08 : CMP.w #!Cap_EngageRange : BCS .far
  LDA.b $0C : CMP.w #!Cap_EngageRange : BCS .far
  SEP #$20
  SEC : RTS
  .far
  SEP #$20
  CLC : RTS
}

; Phase parameter helpers (DBR=$00, M=8, X=8).
CaptainPhantom_QueuePhaseCombo:
{
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase3 : BNE .p3
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase2 : BNE .p2
  STZ.w SprMiscB, X : RTS
  .p2
  LDA.b #$01 : STA.w SprMiscB, X : RTS
  .p3
  LDA.b #$02 : STA.w SprMiscB, X : RTS
}

CaptainPhantom_GetPhaseWindup:
{
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase3 : BNE .p3
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase2 : BNE .p2
  LDA.b #!Cap_WindupP1 : RTS
  .p2
  LDA.b #!Cap_WindupP2 : RTS
  .p3
  LDA.b #!Cap_WindupP3 : RTS
}

CaptainPhantom_GetPhaseRecover:
{
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase3 : BNE .p3
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase2 : BNE .p2
  LDA.b #!Cap_RecoverP1 : RTS
  .p2
  LDA.b #!Cap_RecoverP2 : RTS
  .p3
  LDA.b #!Cap_RecoverP3 : RTS
}

CaptainPhantom_GetPhaseDashFrames:
{
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase3 : BNE .p3
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase2 : BNE .p2
  LDA.b #!Cap_DashFramesP1 : RTS
  .p2
  LDA.b #!Cap_DashFramesP2 : RTS
  .p3
  LDA.b #!Cap_DashFramesP3 : RTS
}

; =============================================================================
; Main State Machine Dispatcher
; =============================================================================

CaptainPhantom_Main:
{
  JSR CaptainPhantom_RunQuake
  JSL Sprite_DirectionToFacePlayer ; Y = 0 E, 1 W, 2 S, 3 N
  STY.b $0B
  JSR CaptainPhantom_SetArmor
  ; Subtle Phase 2 / Phase 3 visual aura pulse during Windup & DashThrust.
  LDA.w SprMiscD, X : AND.b #(!Cap_FlagPhase2|!Cap_FlagPhase3) : BEQ .dispatch
  LDA.w SprAction, X : CMP.b #!Cap_ActWindup : BEQ .p2_aura
  CMP.b #!Cap_ActDashThrust : BNE .dispatch
  .p2_aura
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase3 : BNE .p3_aura
  LDA.b $1A : AND.b #$03 : BNE .dispatch
  LDA.b #$03 : STA.w SprFlash, X
  BRA .dispatch
  .p3_aura
  LDA.b $1A : AND.b #$01 : BNE .dispatch
  LDA.b #$05 : STA.w SprFlash, X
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
; State 0: Tactical Arena Stalk + Diagonal Strafe + Directional Shield
; =============================================================================

CaptainPhantom_Stalk:
{
  LDA.b #!Cap_PoseStalk : STA.w SprMiscA, X
  JSR CaptainPhantom_CheckGustJar : BCC .no_gust
  RTS
  .no_gust

  ; Rhythmic facing update so Link can sidestep and flank behind his shield!
  LDA.w SprTimerB, X : BNE .keep_facing
  LDA.b $0B : STA.w SprMiscC, X
  ; Periodically toggle tactical strafe sign for natural circling footwork.
  LDA.b $1A : AND.b #$20 : BEQ .no_flip_strafe
  LDA.w SprMiscD, X : EOR.b #!Cap_FlagStrafeNeg : STA.w SprMiscD, X
  .no_flip_strafe
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase3 : BNE .lock_p3
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase2 : BNE .lock_p2
  LDA.b #!Cap_FaceLockP1 : BRA .store_lock
  .lock_p2
  LDA.b #!Cap_FaceLockP2 : BRA .store_lock
  .lock_p3
  LDA.b #!Cap_FaceLockP3
  .store_lock
  STA.w SprTimerB, X
  ; Re-evaluate shield immediately after facing changes.
  JSR CaptainPhantom_SetArmor
  .keep_facing

  ; Compute delta to Link and stalk toward him (holding !Cap_HoldRange clearance).
  JSR CaptainPhantom_CalcDeltaAndRange
  PHP ; save in-range carry across movement
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase3 : BNE .spd_p3
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase2 : BNE .spd_p2
  LDA.b #!Cap_StalkSpeedP1 : BRA .set_spd
  .spd_p2
  LDA.b #!Cap_StalkSpeedP2 : BRA .set_spd
  .spd_p3
  LDA.b #!Cap_StalkSpeedP3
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
  LDA.b $0C : CMP.w #!Cap_HoldRange : BCC .no_y_move
  SEP #$20
  LDA.b $07 : BMI .y_neg
  LDA.b $02 : STA.w SprYSpeed, X : BRA .apply_strafe
  .y_neg
  LDA.b #$00 : SEC : SBC.b $02 : STA.w SprYSpeed, X : BRA .apply_strafe
  .no_y_move
  SEP #$20

  ; Tactical flanking strafe: when mid-range (< 80 px) add subtle perpendicular
  ; velocity on the cross axis so he circles like a duelist instead of beelining.
  .apply_strafe
  REP #$20
  LDA.b $08 : CMP.w #!Cap_StrafeRange : BCS .skip_strafe
  LDA.b $0C : CMP.w #!Cap_StrafeRange : BCS .skip_strafe
  SEP #$20
  LDA.w SprMiscD, X : AND.b #!Cap_FlagStrafeNeg : BNE .strafe_neg
  LDA.b #!Cap_StrafeSpeed : BRA .strafe_axis
  .strafe_neg
  LDA.b #($100-!Cap_StrafeSpeed)
  .strafe_axis
  STA.b $03
  ; Facing E/W (0/1) -> strafe Y; Facing S/N (2/3) -> strafe X.
  LDA.w SprMiscC, X : AND.b #$02 : BNE .strafe_x
  LDA.w SprYSpeed, X : CLC : ADC.b $03 : STA.w SprYSpeed, X
  BRA .do_move
  .strafe_x
  LDA.w SprXSpeed, X : CLC : ADC.b $03 : STA.w SprXSpeed, X
  BRA .do_move
  .skip_strafe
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
  ; Phase 2 & 3 alternate Spectral PhaseStep -> Multi-Beat Combo and direct Combo.
  LDA.w SprMiscD, X : AND.b #(!Cap_FlagPhase2|!Cap_FlagPhase3) : BEQ .start_p1_windup
  LDA.w !Cap_StepCd, X : BNE .direct_combo
  LDA.b #$01 : STA.w !Cap_StepCd, X
  JSR CaptainPhantom_EnterPhaseStep
  RTS
  .direct_combo
  DEC.w !Cap_StepCd, X
  LDA.w SprMiscD, X : AND.b #($FF-!Cap_FlagComboPivot) : STA.w SprMiscD, X
  JSR CaptainPhantom_QueuePhaseCombo
  JSR CaptainPhantom_GetPhaseWindup
  JSR CaptainPhantom_EnterWindup
  RTS

  .start_p1_windup
  STZ.w SprMiscB, X
  LDA.w SprMiscD, X : AND.b #($FF-!Cap_FlagComboPivot) : STA.w SprMiscD, X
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
  LDA.w SprMiscD, X : AND.b #($FF-!Cap_FlagWindupLocked) : STA.w SprMiscD, X
  ; Set coil-back duration (shorter on mid-combo pivots).
  LDA.w SprMiscD, X : AND.b #!Cap_FlagComboPivot : BNE .coil_pivot
  LDA.b #!Cap_CoilFrames : BRA .set_coil
  .coil_pivot
  LDA.b #!Cap_CoilPivotFrames
  .set_coil
  STA.w SprTimerD, X
  LDA.b #$25 : JSL Sound_SetSfx3PanLong ; metallic blade draw tell
  RTS
}

CaptainPhantom_EnterPhaseStep:
{
  LDA.b #!Cap_ActPhaseStep : STA.w SprAction, X
  LDA.b #!Cap_PosePhase : STA.w SprMiscA, X
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase3 : BNE .p3
  LDA.b #!Cap_PhaseStepP2 : BRA .set_t
  .p3
  LDA.b #!Cap_PhaseStepP3
  .set_t
  STA.w SprTimerA, X
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.b #$29 : JSL Sound_SetSfx2PanLong ; spectral blink cue
  RTS
}

; =============================================================================
; State 3: Coil-Back Windup + Midpoint Facing Lock Glint Tell
; =============================================================================

CaptainPhantom_Windup:
{
  LDA.b #!Cap_PoseWindup : STA.w SprMiscA, X
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  JSR CaptainPhantom_CheckGustJar : BCC .no_gust
  RTS
  .no_gust

  ; Subtle coil-back step opposite facing during first SprTimerD frames (~4 px).
  LDA.w SprTimerD, X : BEQ .after_coil
  JSR CaptainPhantom_SetCoilSpeed
  JSL Sprite_Move
  JSR CaptainPhantom_ClampArena
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  .after_coil

  ; Track Link for first half of windup, then lock facing with audio+visual glint!
  LDA.w SprMiscD, X : AND.b #!Cap_FlagComboPivot : BNE .half_pivot
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase3 : BNE .half_p3
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase2 : BNE .half_p2
  LDA.b #(!Cap_WindupP1/2) : BRA .cmp_half
  .half_p2
  LDA.b #(!Cap_WindupP2/2) : BRA .cmp_half
  .half_p3
  LDA.b #(!Cap_WindupP3/2) : BRA .cmp_half
  .half_pivot
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase3 : BNE .half_piv3
  LDA.b #(!Cap_ComboWindupP2/2) : BRA .cmp_half
  .half_piv3
  LDA.b #(!Cap_ComboWindupP3/2)
  .cmp_half
  CMP.w SprTimerA, X : BCS .locked
  LDA.b $0B : STA.w SprMiscC, X
  JSR CaptainPhantom_SetArmor
  BRA .check_hits

  .locked
  ; First frame crossing midpoint: play lock-in cue SFX $26 + bright glint flash!
  LDA.w SprMiscD, X : AND.b #!Cap_FlagWindupLocked : BNE .glint_pulse
  LDA.w SprMiscD, X : ORA.b #!Cap_FlagWindupLocked : STA.w SprMiscD, X
  LDA.b #$26 : JSL Sound_SetSfx2PanLong ; crisp facing-lock cue
  LDA.b #$0F : STA.w SprFlash, X
  BRA .check_hits
  .glint_pulse
  ; Rhythmic telegraph glint pulse during locked second half!
  LDA.w SprTimerA, X : AND.b #$03 : BNE .check_hits
  LDA.b #$07 : STA.w SprFlash, X

  .check_hits
  JSR CaptainPhantom_TakeHits
  LDA.w SprAction, X : CMP.b #!Cap_ActWindup : BNE .done
  LDA.w SprTimerA, X : BNE .done
  ; Launch Dash-Thrust!
  LDA.w SprMiscD, X : AND.b #($FF-!Cap_FlagWindupLocked-!Cap_FlagComboPivot) : STA.w SprMiscD, X
  LDA.b #!Cap_ActDashThrust : STA.w SprAction, X
  LDA.b #!Cap_PoseDash : STA.w SprMiscA, X
  JSR CaptainPhantom_GetPhaseDashFrames : STA.w SprTimerA, X
  JSR CaptainPhantom_SetDashSpeed
  LDA.b #$06 : JSL Sound_SetSfx2PanLong ; heavy slash dash SFX
  .done
  RTS
}

; Set gentle velocity opposite SprMiscC for visual windup coil-back.
CaptainPhantom_SetCoilSpeed:
{
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.w SprMiscC, X : AND.b #$03
  BEQ .opp_east
  CMP.b #$01 : BEQ .opp_west
  CMP.b #$02 : BEQ .opp_south
  ; facing north -> coil south (+speed)
  LDA.b #!Cap_CoilSpeed : STA.w SprYSpeed, X : RTS
  .opp_east
  LDA.b #($100-!Cap_CoilSpeed) : STA.w SprXSpeed, X : RTS
  .opp_west
  LDA.b #!Cap_CoilSpeed : STA.w SprXSpeed, X : RTS
  .opp_south
  LDA.b #($100-!Cap_CoilSpeed) : STA.w SprYSpeed, X : RTS
}

CaptainPhantom_SetDashSpeed:
{
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase3 : BNE .p3
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase2 : BNE .p2
  LDA.b #!Cap_DashSpeedP1 : BRA .apply
  .p2
  LDA.b #!Cap_DashSpeedP2 : BRA .apply
  .p3
  LDA.b #!Cap_DashSpeedP3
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
; State 4: Brisk Darknut Dash-Thrust (Blade Reach + Wall-Slam Bonus Stun)
; =============================================================================

CaptainPhantom_DashThrust:
{
  LDA.b #!Cap_PoseDash : STA.w SprMiscA, X
  JSR CaptainPhantom_CheckGustJar : BCC .no_gust
  RTS
  .no_gust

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
  PLA : BNE .wall_slam ; hit arena boundary!
  LDA.w $0E70, X : AND.b #$0F : BNE .wall_slam ; hit solid tile!
  LDA.w SprTimerA, X : BNE .done

  ; Normal dash completion: chain into next combo beat if SprMiscB > 0!
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.w SprMiscB, X : BEQ .to_recover
  DEC.w SprMiscB, X
  LDA.w SprMiscD, X : ORA.b #!Cap_FlagComboPivot : STA.w SprMiscD, X
  JSL Sprite_DirectionToFacePlayer : STY.b $0B
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase3 : BNE .piv_p3
  LDA.b #!Cap_ComboWindupP2 : BRA .launch_piv
  .piv_p3
  LDA.b #!Cap_ComboWindupP3
  .launch_piv
  JSR CaptainPhantom_EnterWindup
  RTS

  .wall_slam
  ; Matador dodge wall-slam! Heavy thud + brief screen shake + breaks combo +
  ; +16f bonus vulnerable Recover window!
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  STZ.w SprMiscB, X
  LDA.b #$21 : JSL Sound_SetSfx2PanLong ; heavy wall-slam thud
  LDA.b #$0A : STA.w SprTimerE, X       ; 10f impact micro-quake
  LDA.b #$0B : STA.w SprFlash, X        ; wall-slam stun flash
  LDA.b #!Cap_ActRecover : STA.w SprAction, X
  LDA.b #!Cap_PoseRecover : STA.w SprMiscA, X
  JSR CaptainPhantom_GetPhaseRecover
  CLC : ADC.b #!Cap_WallSlamBonus
  STA.w SprTimerA, X
  JSR CaptainPhantom_SetArmor
  RTS

  .to_recover
  LDA.b #!Cap_ActRecover : STA.w SprAction, X
  LDA.b #!Cap_PoseRecover : STA.w SprMiscA, X
  JSR CaptainPhantom_GetPhaseRecover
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
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase3 : BNE .p3
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase2 : BNE .p2
  LDA.b #!Cap_FaceLockP1 : STA.w SprTimerB, X
  LDA.b #!Cap_AttackCdP1 : STA.w SprTimerC, X
  RTS
  .p2
  LDA.b #!Cap_FaceLockP2 : STA.w SprTimerB, X
  LDA.b #!Cap_AttackCdP2 : STA.w SprTimerC, X
  RTS
  .p3
  LDA.b #!Cap_FaceLockP3 : STA.w SprTimerB, X
  LDA.b #!Cap_AttackCdP3 : STA.w SprTimerC, X
  RTS
}

; =============================================================================
; State 7 & 8: PhaseShift Enrage & Spectral PhaseStep Blink
; =============================================================================

CaptainPhantom_PhaseShift:
{
  LDA.b #!Cap_PosePhase : STA.w SprMiscA, X
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.b $0B : STA.w SprMiscC, X
  ; Rapid enrage flash pulse (even tighter in Phase 3 overdrive!)
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase3 : BNE .p3_flash
  LDA.w SprTimerA, X : AND.b #$02 : BEQ .no_flash
  LDA.b #$0F : STA.w SprFlash, X
  BRA .no_flash
  .p3_flash
  LDA.w SprTimerA, X : AND.b #$01 : BEQ .no_flash
  LDA.b #$17 : STA.w SprFlash, X
  .no_flash
  LDA.w SprTimerA, X : BNE .done
  ; Launch right into Phase 2/3's signature Spectral PhaseStep -> Combo!
  LDA.b #$01 : STA.w !Cap_StepCd, X
  JSR CaptainPhantom_EnterPhaseStep
  .done
  RTS
}

CaptainPhantom_PhaseStep:
{
  LDA.b #!Cap_PosePhase : STA.w SprMiscA, X
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  ; At midpoint (10 in P2, 8 in P3), blink to Link's open flank inside arena bounds.
  LDA.w SprMiscD, X : AND.b #!Cap_FlagPhase3 : BNE .mid_p3
  LDA.b #(!Cap_PhaseStepP2/2) : BRA .cmp_mid
  .mid_p3
  LDA.b #(!Cap_PhaseStepP3/2)
  .cmp_mid
  CMP.w SprTimerA, X : BNE .check_done
  JSR CaptainPhantom_BlinkToFlank
  .check_done
  LDA.w SprTimerA, X : BNE .done
  ; Immediately queue 2-Beat (P2) or 3-Beat (P3) Dash-Thrust Combo!
  LDA.w SprMiscD, X : AND.b #($FF-!Cap_FlagComboPivot) : STA.w SprMiscD, X
  JSR CaptainPhantom_QueuePhaseCombo
  JSL Sprite_DirectionToFacePlayer : STY.b $0B
  JSR CaptainPhantom_GetPhaseWindup
  JSR CaptainPhantom_EnterWindup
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
