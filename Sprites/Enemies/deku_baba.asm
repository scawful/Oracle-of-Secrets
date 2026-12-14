; ==============================================================================
; Sprites/Enemies/deku_baba.asm — Minish Cap Deku Baba ($86) + Deku Stick Drop
; ==============================================================================
; Wired onto verified 0-placement unused vanilla sprite slot $86 (0 OW / 0 UW /
; 0 Overlords). Bank-neutral in Bank $32 (PHB/PHK/PLB, outward calls are JSL).
;
; Subtypes (SprSubtype, X):
;   0 = Sprite_DekuBaba (Minish Cap Deku Baba in Kalyxo Bush):
;       6 HP (3 Fighter Sword hits; <= 8 so Gust Jar can pull/capture),
;       half-heart bump (class $01), !Prize=$00 (drops guaranteed Deku Stick on kill).
;       2-OAM-palette split with zero custom palette allocation:
;         - Kalyxo Bush Base ($84) & Stems ($BA/$BB): Universal SP1 ($23)
;           matching Kalyxo Overworld bushes & Business Scrub's bush disguise.
;         - Royal-Purple & Crimson Chomping Head ($86-$8E) & Chins ($AA/$AB):
;           Universal SP4 ($29 Right/Front, $69 H-flipped Left).
;       AI State Machine (SprAction, X):
;         0 = Hidden Kalyxo Bush (harmless disguise; rustles & pops up <= 64 px)
;         1 = Emerging / Appearing (bud $86 rises smoothly out of bush, 20f)
;         2 = Idle Sway (tracks Front/Right/Left; burrows if > 96 px; strikes <= 44 px)
;         3 = Chomp Telegraph (wide-open jaws $8A+$AA / $8E+$AB rear up, 18f)
;         4 = Directional Chomp Lunge (head extends Front/Right/Left with active
;             lunge head hitbox at Root + (dx, dy), snaps shut midway, retracts)
;         5 = Recovery / Punish Window (24f cooldown before next strike/burrow)
;   1 = Sprite_DekuStickDrop (Bouncing Deku Stick Pickup):
;       Spawned automatically on first frame of Subtype 0 death (SprState == $06).
;       Uses dedicated 16x16 Page-1 Wooden Deku Stick tile $AC (SP1 $33) +
;       Sprite_DrawShadow (streamed in Stage 4 at $5AC0/$5BC0, 0 extra stages!).
;       Pops up with parabolic Z-bounce; Link touch or Boomerang ($0C4A == $05)
;       adds +1 to DekuSticks ($7EF395, cap $0A) + SFX3.$0B!
;
; VRAM (4-stage NMI DMA <= 256 B/frame, tail-called from DekuLeaf_NmiUpload
; in Bank $32 — 0 bytes in Bank $2B, 4-cycle fast exit when idle/resident):
;   Stage 1 ($80 -> $81, 256 B): $5840/$5940 ($84 Kalyxo Bush)  & $5860/$5960 ($86 Bud)
;   Stage 2 ($81 -> $82, 256 B): $5880/$5980 ($88 Front Idle)   & $58A0/$59A0 ($8A Front Chomp)
;   Stage 3 ($82 -> $83, 256 B): $58C0/$59C0 ($8C Side Idle)    & $58E0/$59E0 ($8E Side Chomp)
;   Stage 4 ($83 -> $01, 256 B): $5AA0/$5BA0 ($AA/$AB Chins + $BA/$BB Stems) &
;                                $5AC0/$5BC0 ($AC 16x16 Wooden Deku Stick w/ Leaf)
; Zero VRAM overlap with Deku Flower ($80/$82/$A0/$A2), Magic Bean ($A4/$A6/$A8),
; Night Poe ($EC/$EE), Lyra Sea ($C8/$CA/$E8/$EA), Pig Moblin ($C0-$CE/$E0-$E6),
; Whirlpool ($C4/$C6/$E4/$E6), or Epona ($5000-$51FF).
; ==============================================================================

!SPRID                  = Sprite_DekuBaba
!DEKU_BABA_NMI_UPLOAD   = 1
!DekuBaba_StickCap      = $0A ; matches Overworld/consumable_harvest.asm cap (10)
!NbrTiles               = 04  ; 5 OAM slots (max 4 active + 4-tile death poof headroom)
!Harmless               = 00  ; Enemy (Subtype 1 overrides SprNbrOAM=$81 harmless)
!HVelocity              = 00
!Health                 = 06  ; 3 Fighter Sword hits; <= 8 so Gust Jar pulls/captures
!Damage                 = 01  ; Bump damage class 1 ($06F427): half-heart contact damage on all mails
!DeathAnimation         = 00  ; Standard vanilla 4-tile enemy death poof
!ImperviousAll          = 00
!SmallShadow            = 00
!Shadow                 = 00  ; Subtype 1 draws shadow explicitly via Sprite_DrawShadow
!Palette                = 04  ; Universal OAM Pal 4 for Head; Draw uses SP1 for Bush/Stem
!Hitbox                 = 00  ; Standard 16x16 hitbox
!Persist                = 00
!Statis                 = 00
!CollisionLayer         = 00
!CanFall                = 00
!DeflectArrow           = 00
!WaterSprite            = 00
!Blockable              = 00
!Prize                  = 00  ; Dedicated Deku Stick drop instead of random prize pack
!Sound                  = 00
!Interaction            = 01  ; Rooted plant: skip wall-tile collision sweeps
!Statue                 = 00
!DeflectProjectiles     = 00
!ImperviousArrow        = 00
!ImpervSwordHammer      = 00
!Boss                   = 00

%Set_Sprite_Properties(Sprite_DekuBaba_Prep, Sprite_DekuBaba_Long)

DekuBaba_CodeStart:

; ------------------------------------------------------------------------------
; Prep: distinguish Subtype 1 (Deku Stick pickup) vs Subtype 0 (Deku Baba enemy).
; ------------------------------------------------------------------------------
Sprite_DekuBaba_Prep:
{
  PHB : PHK : PLB
  LDA.w SprSubtype, X : CMP.b #$01 : BEQ .prep_stick

  ; --- Subtype 0 (and any future enemy variant): Hidden Kalyxo Bush ---
  STZ.w SprAction, X
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  STZ.w SprHeight, X
  STZ.w SprMiscA, X ; facing: 0=Front, 1=Right, 2=Left
  STZ.w SprMiscB, X ; head_dx
  TXA : ASL #3 : STA.w SprMiscC, X ; staggered sway phase per slot
  STZ.w SprMiscD, X ; head_dy
  STZ.w SprMiscE, X ; head pose (0=hidden)
  STZ.w SprMiscF, X ; death-drop spawn latch (0=not dropped yet)
  STZ.w SprTimerA, X
  JSR DekuBaba_RequestVram
  PLB
  RTL

.prep_stick
  ; --- Subtype 1: Bouncing Deku Stick Pickup (Page-1 $AC wooden stick w/ leaf) ---
  JSR DekuBaba_InitStickSlot
  JSR DekuBaba_EnsureVram
  PLB
  RTL
}

; Initialize slot X as a harmless bouncing Deku Stick pickup (Subtype 1).
DekuBaba_InitStickSlot:
{
  LDA.b #$01 : STA.w SprSubtype, X
  STZ.w SprAction, X
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  LDA.b #$81 : STA.w SprNbrOAM, X  ; Harmless ($80) + 2 OAM slots (stick + shadow)
  STZ.w SprHitbox, X
  STZ.w SprHealth, X
  LDA.b #$40 : STA.w $0E60, X      ; ImperviousAll so sword/arrows don't hit pickup
  LDA.b #$56 : STA.w SprDefl, X
  STZ.w SprTileDie, X
  LDA.b #$FF : STA.w SprBulletproof, X
  LDA.b #$06 : STA.w SprHeight, X  ; Initial pop altitude
  LDA.b #$04 : STA.w SprMiscB, X   ; Upward Z-velocity (+4 px/step)
  STZ.w SprMiscC, X                ; Despawn phase 0 (first 255f solid)
  LDA.b #$01 : STA.w SprMiscD, X   ; 1 ground bounce remaining
  STZ.w SprMiscE, X
  LDA.b #$01 : STA.w SprMiscF, X   ; Never spawns a child stick
  LDA.b #$FF : STA.w SprTimerA, X  ; ~4.25s solid + ~3.0s phase 1 (last 60f blink)
  RTS
}

DekuBaba_RequestVram:
{
  JSR DekuBaba_GetAreaKey
  STA.l DekuBaba_LastArea
  TYA : STA.l DekuBaba_LastInd
  LDA.b #$80 : STA.l DekuBaba_VramState
  RTS
}

DekuBaba_EnsureVram:
{
  LDA.l DekuBaba_VramState : BEQ .need
  JSR DekuBaba_GetAreaKey
  CMP.l DekuBaba_LastArea : BNE .need
  TYA : CMP.l DekuBaba_LastInd : BNE .need
  RTS
.need
  JMP DekuBaba_RequestVram
}

; Out: A = area ($8A) outdoors or room low ($A0) indoors;
;      Y = $00 outdoors or ($80 | ($A1 & $01)) indoors. Preserves X.
DekuBaba_GetAreaKey:
{
  LDA.b $1B : BNE .indoors
    LDA.b $8A
    LDY.b #$00
    RTS
.indoors
  LDA.b $A1 : AND.b #$01 : ORA.b #$80 : TAY
  LDA.b $A0
  RTS
}

; ------------------------------------------------------------------------------
; Main entry:
;   - When Subtype 0 enters SprState == $06 (dying poof), spawn Subtype 1 Deku
;     Stick pickup ONCE (latched via SprMiscF) and skip custom draw over poof.
; ------------------------------------------------------------------------------
Sprite_DekuBaba_Long:
{
  PHB : PHK : PLB
  LDA.w SprState, X : CMP.b #$06 : BNE .not_dying
    ; First dying frame on enemy subtype: drop a bouncing Deku Stick!
    LDA.w SprSubtype, X : CMP.b #$01 : BEQ .after_draw
    LDA.w SprMiscF, X : BNE .after_draw
      LDA.b #$01 : STA.w SprMiscF, X
      JSR DekuBaba_SpawnStickDrop
      BRA .after_draw

.not_dying
  JSR Sprite_DekuBaba_Draw
.after_draw
  JSL Sprite_CheckActive : BCC .return
    JSR Sprite_DekuBaba_Main
.return
  PLB
  RTL
}

; Spawn Subtype 1 Bouncing Deku Stick pickup at defeated Deku Baba's position.
DekuBaba_SpawnStickDrop:
{
  LDA.b #Sprite_DekuBaba
  JSL Sprite_SpawnDynamically : BMI .no_slot
  ; Copy root coordinates and floor layer onto child slot Y.
  LDA.w SprX, X : STA.w SprX, Y
  LDA.w SprXH, X : STA.w SprXH, Y
  LDA.w SprY, X : STA.w SprY, Y
  LDA.w SprYH, X : STA.w SprYH, Y
  LDA.w SprFloor, X : STA.w SprFloor, Y
  PHX
  TYX
  JSR DekuBaba_InitStickSlot
  PLX
.no_slot
  RTS
}

; ------------------------------------------------------------------------------
; Main AI dispatch: explicitly test Subtype == 1 for Deku Stick pickup.
; ------------------------------------------------------------------------------
Sprite_DekuBaba_Main:
{
  LDA.w SprSubtype, X : CMP.b #$01 : BNE .enemy_main
    JMP DekuBaba_StickMain

.enemy_main
  JSR DekuBaba_EnsureVram
  INC.w SprMiscC, X

  LDA.w SprAction, X
  BEQ .act_hidden
  CMP.b #$01 : BEQ .act_emerge
  CMP.b #$02 : BEQ .act_idle
  CMP.b #$03 : BEQ .act_telegraph
  CMP.b #$04 : BEQ .act_lunge
  JMP DekuBaba_Recovery

.act_hidden
  JMP DekuBaba_Hidden
.act_emerge
  JMP DekuBaba_Emerge
.act_idle
  JMP DekuBaba_Idle
.act_telegraph
  JMP DekuBaba_Telegraph
.act_lunge
  JMP DekuBaba_Lunge
}

; ------------------------------------------------------------------------------
; Action 0: Hidden Kalyxo Bush Disguise
; Harmless until Link approaches within 64 px ($40) -> rustle SFX + pop up!
; ------------------------------------------------------------------------------
DekuBaba_Hidden:
{
  STZ.w SprMiscB, X
  STZ.w SprMiscD, X
  STZ.w SprMiscE, X ; pose 0 = bush only
  ; The rooted plant takes no knockback, so nothing else clears SprRecoil.
  ; Drop any value left from an earlier hit; otherwise every burrow pops
  ; straight back up, however far away Link is.
  STZ.w SprRecoil, X
  ; Allow sword slash on disguised bush to wake/damage it too
  JSL Sprite_CheckDamageFromPlayer
  LDA.w SprRecoil, X : BNE .pop_up

  JSR DekuBaba_CalcLinkDelta
  LDA.b $04 : CMP.b #$40 : BCS .stay_hidden
  LDA.b $05 : CMP.b #$40 : BCS .stay_hidden
.pop_up
  LDA.b #$01 : STA.w SprAction, X
  LDA.b #$14 : STA.w SprTimerA, X ; 20-frame pop-up emergence
  LDA.b #$1F : STA.w $012E        ; SFX2.$1F bush rustle / leaf pop
  JSR DekuBaba_UpdateFacing
.stay_hidden
  RTS
}

; ------------------------------------------------------------------------------
; Action 1: Emerging / Appearing (bud $86 rises smoothly out of Kalyxo bush)
; ------------------------------------------------------------------------------
DekuBaba_Emerge:
{
  LDA.b #$01 : STA.w SprMiscE, X ; pose 1 = Appearing Bud ($86)
  STZ.w SprMiscB, X
  ; Rise smoothly from dy = -2 to dy = -12 as TimerA counts 20 -> 0:
  ;   age = ($14 - TimerA) >> 1 (0..10) -> dy = -(2 + age)
  LDA.b #$14 : SEC : SBC.w SprTimerA, X : LSR A : CLC : ADC.b #$02
  EOR.b #$FF : INC A : STA.w SprMiscD, X

  JSL Sprite_CheckDamageFromPlayer
  LDA.w SprTimerA, X : BNE .done
    LDA.b #$02 : STA.w SprAction, X
    LDA.b #$24 : STA.w SprTimerA, X ; brief sway before first lunge
    JSR DekuBaba_UpdateFacing
.done
  RTS
}

; ------------------------------------------------------------------------------
; Action 2: Idle Sway (tracks Front / Right / Left; strikes <= 44 px; burrows > 96 px)
; ------------------------------------------------------------------------------
DekuBaba_Idle:
{
  JSR DekuBaba_UpdateFacing

  ; Gentle organic sway: dx = {-1, 0, +1, 0}, dy = -16 + {0, -1, 0, +1}
  LDA.w SprMiscC, X : LSR #3 : AND.b #$03 : TAY
  LDA.w .sway_dx, Y : STA.w SprMiscB, X
  LDA.w .sway_dy, Y : STA.w SprMiscD, X

  ; Pose: Front Idle (2) if facing Front (0), else Side Idle (4)
  LDA.w SprMiscA, X : BEQ .pose_front
    LDA.b #$04 : BRA .set_pose
.pose_front
  LDA.b #$02
.set_pose
  STA.w SprMiscE, X

  JSL Sprite_CheckDamageFromPlayer
  JSL Sprite_CheckDamageToPlayer

  ; Check Link distance for burrow (> 96 px) or strike telegraph (<= 44 px)
  JSR DekuBaba_CalcLinkDelta
  LDA.b $04 : CMP.b #$60 : BCS .maybe_burrow
  LDA.b $05 : CMP.b #$60 : BCS .maybe_burrow

  LDA.w SprTimerA, X : BNE .done
  LDA.b $04 : CMP.b #$2C : BCS .done
  LDA.b $05 : CMP.b #$2C : BCS .done
    ; Enter Chomp Telegraph!
    LDA.b #$03 : STA.w SprAction, X
    LDA.b #$12 : STA.w SprTimerA, X ; 18f readable wind-up
    RTS

.maybe_burrow
  LDA.w SprTimerA, X : BNE .done
    STZ.w SprAction, X
    STZ.w SprMiscE, X
    LDA.b #$1F : STA.w $012E ; bush rustle back underground
.done
  RTS

.sway_dx
  db $FF, $00, $01, $00
.sway_dy
  db $F0, $EF, $F0, $F1 ; -16, -17, -16, -15
}

; ------------------------------------------------------------------------------
; Action 3: Chomp Telegraph (wide-open jaws rear back before biting lunge)
; ------------------------------------------------------------------------------
DekuBaba_Telegraph:
{
  ; Lock facing during wind-up's first half, then commit to lunge direction
  LDA.w SprTimerA, X : CMP.b #$0A : BCC .pose
    JSR DekuBaba_UpdateFacing
.pose
  LDA.w SprMiscA, X : BEQ .tele_front
    ; Side telegraph: jaw wide open, pulled slightly back & raised
    LDA.b #$05 : STA.w SprMiscE, X ; Side Chomp ($8E + $AB)
    LDA.b #$EE : STA.w SprMiscD, X ; dy = -18
    LDA.w SprMiscA, X : CMP.b #$02 : BEQ .tele_left
      LDA.b #$02 : STA.w SprMiscB, X ; dx = +2 (facing Right)
      BRA .combat
.tele_left
    LDA.b #$FE : STA.w SprMiscB, X   ; dx = -2 (facing Left)
    BRA .combat
.tele_front
  LDA.b #$03 : STA.w SprMiscE, X ; Front Chomp ($8A + $AA)
  STZ.w SprMiscB, X
  LDA.b #$EA : STA.w SprMiscD, X ; dy = -22 (reared high overhead!)

.combat
  JSL Sprite_CheckDamageFromPlayer
  JSL Sprite_CheckDamageToPlayer

  LDA.w SprTimerA, X : BNE .done
    ; Snap into Directional Chomp Lunge!
    LDA.b #$04 : STA.w SprAction, X
    LDA.b #$1A : STA.w SprTimerA, X ; 26f lunge out -> snap -> retract
    LDA.b #$03 : STA.w $012E        ; SFX2.$03 sharp lunge snap whoosh
.done
  RTS
}

; ------------------------------------------------------------------------------
; Action 4: Directional Chomp Lunge (Front / Right / Left)
; Extends head cleanly from rooted bush along facing axis, checks lunge head
; hitbox against Link during active bite frames, snaps shut midway, retracts.
; ------------------------------------------------------------------------------
DekuBaba_Lunge:
{
  ; Phase index 0..6 from age = ($1A - TimerA) >> 2
  LDA.b #$1A : SEC : SBC.w SprTimerA, X : LSR #2
  CMP.b #$07 : BCC .idx_ok
    LDA.b #$06
.idx_ok
  TAY

  LDA.w SprMiscA, X : BEQ .lunge_front
    ; --- Horizontal Side Lunge (Right=1, Left=2) ---
    CMP.b #$02 : BEQ .side_left
      LDA.w .side_dx, Y
      BRA .side_store
.side_left
    LDA.w .side_dx, Y : EOR.b #$FF : INC A
.side_store
    STA.w SprMiscB, X
    LDA.b #$F7 : STA.w SprMiscD, X ; dy = -9 (level horizontal strike)
    CPY.b #$04 : BCS .side_snap
      LDA.b #$05 : BRA .set_lunge_pose ; Side Chomp ($8E + $AB)
.side_snap
    LDA.b #$04                         ; Side Idle ($8C) snapped shut on retract
    BRA .set_lunge_pose

.lunge_front
  STZ.w SprMiscB, X
  LDA.w .front_dy, Y : STA.w SprMiscD, X
  ; Open jaws ($03) on phases 0..3 (extension & peak bite), snap shut ($02) on 4..6!
  CPY.b #$04 : BCS .front_snap
    LDA.b #$03 : BRA .set_lunge_pose
.front_snap
  LDA.b #$02
  BRA .set_lunge_pose

.set_lunge_pose
  STA.w SprMiscE, X
  BRA .lunge_combat

.lunge_combat
  JSL Sprite_CheckDamageFromPlayer
  JSR DekuBaba_CheckHeadDamageToPlayer

  LDA.w SprTimerA, X : BNE .done
    ; Transition to Recovery / Punish Window
    LDA.b #$05 : STA.w SprAction, X
    LDA.b #$18 : STA.w SprTimerA, X ; 24f punish window
.done
  RTS

.front_dy
  db $F8, $04, $0E, $0E, $08, $FE, $F4 ; -8, +4, +14, +14, +8, -2, -12
.side_dx
  db $06, $0E, $10, $10, $0C, $06, $02 ; +6, +14, +16, +16, +12, +6, +2
}

; ------------------------------------------------------------------------------
; Action 5: Post-Lunge Recovery (punish window before resuming Idle Sway)
; ------------------------------------------------------------------------------
DekuBaba_Recovery:
{
  STZ.w SprMiscB, X
  LDA.b #$F2 : STA.w SprMiscD, X ; dy = -14
  LDA.w SprMiscA, X : BEQ .rec_front
    LDA.b #$04 : BRA .rec_pose
.rec_front
  LDA.b #$02
.rec_pose
  STA.w SprMiscE, X

  JSL Sprite_CheckDamageFromPlayer
  JSL Sprite_CheckDamageToPlayer

  LDA.w SprTimerA, X : BNE .done
    LDA.b #$02 : STA.w SprAction, X
    LDA.b #$22 : STA.w SprTimerA, X ; cooldown before next lunge
.done
  RTS
}

; Check player contact at the lunging head's exact world position
; (SprX + sext(SprMiscB), SprY + sext(SprMiscD)), immediately restoring root
; coordinates so the rooted Kalyxo bush NEVER drifts!
DekuBaba_CheckHeadDamageToPlayer:
{
  ; Save root (SprX, SprXH, SprY, SprYH) on stack
  LDA.w SprX, X : PHA
  LDA.w SprXH, X : PHA
  LDA.w SprY, X : PHA
  LDA.w SprYH, X : PHA

  ; Offset SprX += sext(SprMiscB, X)
  LDA.w SprMiscB, X : BPL .dx_pos
    LDA.b #$FF : BRA .dx_hi
.dx_pos
  LDA.b #$00
.dx_hi
  STA.b $01
  LDA.w SprMiscB, X : STA.b $00
  LDA.w SprX, X : CLC : ADC.b $00 : STA.w SprX, X
  LDA.w SprXH, X : ADC.b $01 : STA.w SprXH, X

  ; Offset SprY += sext(SprMiscD, X)
  LDA.w SprMiscD, X : BPL .dy_pos
    LDA.b #$FF : BRA .dy_hi
.dy_pos
  LDA.b #$00
.dy_hi
  STA.b $01
  LDA.w SprMiscD, X : STA.b $00
  LDA.w SprY, X : CLC : ADC.b $00 : STA.w SprY, X
  LDA.w SprYH, X : ADC.b $01 : STA.w SprYH, X

  JSL Sprite_CheckDamageToPlayer

  ; Restore exact root coordinates!
  PLA : STA.w SprYH, X
  PLA : STA.w SprY, X
  PLA : STA.w SprXH, X
  PLA : STA.w SprX, X
  RTS
}

; ------------------------------------------------------------------------------
; Subtype 1: Bouncing Deku Stick Pickup
; Pops in a parabolic arc, lands with 1 gentle bounce, blinks before despawn,
; and awards +1 DekuSticks ($7EF395, cap $0A) + SFX3.$0B on Link touch OR
; Boomerang ($0C4A == $05) contact!
; ------------------------------------------------------------------------------
DekuBaba_StickMain:
{
  JSR DekuBaba_EnsureVram
  ; Parabolic Z-height bounce updated every 2 frames
  LDA.b $1A : AND.b #$01 : BNE .check_timer
  LDA.w SprHeight, X : ORA.w SprMiscB, X : BEQ .check_timer
    LDA.w SprHeight, X : CLC : ADC.w SprMiscB, X
    BEQ .hit_ground
    BMI .hit_ground
    STA.w SprHeight, X
    LDA.w SprMiscB, X : DEC A : STA.w SprMiscB, X
    BRA .check_timer
.hit_ground
  STZ.w SprHeight, X
  LDA.w SprMiscD, X : BEQ .stop_bounce
    DEC A : STA.w SprMiscD, X
    LDA.b #$02 : STA.w SprMiscB, X ; soft second hop (+2)
    LDA.b #$01 : STA.w SprHeight, X
    BRA .check_timer
.stop_bounce
  STZ.w SprMiscB, X

.check_timer
  LDA.w SprTimerA, X : BNE .check_pickup
    LDA.w SprMiscC, X : BNE .despawn
      LDA.b #$01 : STA.w SprMiscC, X
      LDA.b #$B4 : STA.w SprTimerA, X ; phase 1: 180f (last 60f blink)
      BRA .check_pickup
.despawn
  STZ.w SprState, X
  RTS

.check_pickup
  ; 1. Direct Link touch (harmless sprite -> C=1 on overlap without hurting Link)
  JSL Sprite_CheckDamageToPlayer : BCS .collect

  ; 2. Boomerang capture: scan Ancilla slots 0..9 for AnciType == $05 (Boomerang)
  JSR DekuBaba_CheckBoomerangGrab : BCC .done

.collect
  LDA.l DekuSticks
  CMP.b #!DekuBaba_StickCap : BCS .at_cap
    INC A
    STA.l DekuSticks
.at_cap
  LDA.b #$0B : STA.w $012F ; SFX3.$0B heart/item pickup chime
  STZ.w SprState, X
.done
  RTS
}

; Returns C=1 if an active Boomerang ancilla ($0C4A,Y == $05) is within 16 px
; of this Deku Stick pickup's (SprX, SprY). Preserves X.
DekuBaba_CheckBoomerangGrab:
{
  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02
  LDA.w SprYH, X : STA.b $03

  LDY.b #$09
.loop
  LDA.w $0C4A, Y : CMP.b #$05 : BNE .next
    ; |AnciX - SprX| < 16
    LDA.w $0C04, Y : STA.b $04
    LDA.w $0C18, Y : STA.b $05
    REP #$20
    LDA.b $04 : SEC : SBC.b $00
    BPL .dx_ok
      EOR.w #$FFFF : INC A
.dx_ok
    CMP.w #$0010 : BCS .next_sep
    ; |AnciY - SprY| < 16
    SEP #$20
    LDA.w $0BFA, Y : STA.b $04
    LDA.w $0C0E, Y : STA.b $05
    REP #$20
    LDA.b $04 : SEC : SBC.b $02
    BPL .dy_ok
      EOR.w #$FFFF : INC A
.dy_ok
    CMP.w #$0010 : BCS .next_sep
      SEP #$20
      SEC
      RTS
.next_sep
    SEP #$20
.next
  DEY : BPL .loop
  CLC
  RTS
}

; ------------------------------------------------------------------------------
; Helpers: 16-bit Link delta & 3-way facing (0=Front, 1=Right, 2=Left)
; Out: $00/$01 = signed dx (LinkX - SprX), $04 = min(|dx|, 255)
;      $02/$03 = signed dy (LinkY - SprY), $05 = min(|dy|, 255)
; ------------------------------------------------------------------------------
DekuBaba_CalcLinkDelta:
{
  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  REP #$20
  LDA.b $22 : SEC : SBC.b $00 : STA.b $00
  BPL .dx_pos
    EOR.w #$FFFF : INC A
.dx_pos
  CMP.w #$0100 : BCC .dx_fit
    LDA.w #$00FF
.dx_fit
  SEP #$20
  STA.b $04

  LDA.w SprY, X : STA.b $02
  LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $20 : SEC : SBC.b $02 : STA.b $02
  BPL .dy_pos
    EOR.w #$FFFF : INC A
.dy_pos
  CMP.w #$0100 : BCC .dy_fit
    LDA.w #$00FF
.dy_fit
  SEP #$20
  STA.b $05
  RTS
}

; Choose 0=Front if |dy| >= |dx| (or Link is below/above), else 1=Right / 2=Left.
DekuBaba_UpdateFacing:
{
  JSR DekuBaba_CalcLinkDelta
  LDA.b $04 : CMP.b $05 : BCC .front
  CMP.b #$0C : BCC .front ; deadzone keeps Front stable directly above/below
    LDA.b $01 : BMI .left
      LDA.b #$01 : STA.w SprMiscA, X ; Right
      RTS
.left
    LDA.b #$02 : STA.w SprMiscA, X   ; Left
    RTS
.front
  STZ.w SprMiscA, X                  ; Front
  RTS
}

; ------------------------------------------------------------------------------
; Draw:
;   - Subtype 1 (Deku Stick pickup): resident Page-0 $1A (SP1 $32) + shadow.
;   - Subtype 0 (Deku Baba enemy):
;       2-OAM-palette split: Kalyxo Bush ($84) & Stem ($BA/$BB) on SP1 ($23),
;       Chomping Head ($86-$8E) & Lower Chin ($AA/$AB) on SP4 ($29/$69).
;       Uses true 9-bit SNES X clipping via DekuBaba_EmitPiece.
; ------------------------------------------------------------------------------
Sprite_DekuBaba_Draw:
{
  LDA.w SprSubtype, X : CMP.b #$01 : BNE .draw_enemy
    JMP DekuBaba_DrawStick

.draw_enemy
  ; Never flash unuploaded VRAM while 4-stage NMI stream is in flight.
  LDA.l DekuBaba_VramState : CMP.b #$01 : BNE .skip

  JSL Sprite_PrepOamCoord : BCC .on_screen
.skip
  RTS

.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  ; Screen origin ($06/$07 = X, $08/$09 = Y) = SprWorld - Camera ($E2/$E8)
  LDA.w SprX, X : STA.b $06
  LDA.w SprXH, X : STA.b $07
  LDA.w SprY, X : STA.b $08
  LDA.w SprYH, X : STA.b $09
  REP #$20
  LDA.b $06 : SEC : SBC.b $E2 : STA.b $06
  LDA.b $08 : SEC : SBC.b $E8 : STA.b $08
  SEP #$20

  ; Flash-safe SP1 prop for Kalyxo Bush & Stem -> $04
  LDA.w SprFlash, X : ASL A : EOR.b #$02 : AND.b #$0E : ORA.b #$21 : STA.b $04
  ; Flash-safe SP4 prop for Royal-Purple/Crimson Head & Chin -> $05 (H-flip $40 if Left)
  LDA.w SprFlash, X : ASL A : EOR.b #$08 : AND.b #$0E : ORA.b #$21
  LDY.w SprMiscA, X : CPY.b #$02 : BNE .head_prop_ok
    ORA.b #$40
.head_prop_ok
  STA.b $05
if defined("ABYSS_GBC_ENEMIES_NMI_DEFINED")
  JSL AbyssGbcEnm_DekuBaba_FixPals
endif

  LDY.b #$00 ; OAM byte offset (0, 4, 8, 12)

  ; --- Action 0 (Hidden): 1 x 16x16 Kalyxo Bush only ---
  LDA.w SprMiscE, X : BNE .has_head
    LDA.b $04 : STA.b $0A
    LDA.b #$84 : STA.b $0B
    STZ.b $0C : STZ.b $0D
    LDA.b #$02 : STA.b $0E
    JMP DekuBaba_EmitPiece

.has_head
  ; --- Pose 1 (Emerging Bud): Bush IN FRONT of rising bud $86 ---
  CMP.b #$01 : BNE .emerged_head
    ; Slot 0: Kalyxo Bush Base ($84, 16x16, SP1)
    LDA.b $04 : STA.b $0A
    LDA.b #$84 : STA.b $0B
    STZ.b $0C : STZ.b $0D
    LDA.b #$02 : STA.b $0E
    JSR DekuBaba_EmitPiece
    ; Slot 1: Appearing Bud ($86, 16x16, SP4)
    LDA.b $05 : AND.b #$BF : STA.b $0A ; bud is symmetric
    LDA.b #$86 : STA.b $0B
    STZ.b $0C
    LDA.w SprMiscD, X : STA.b $0D
    LDA.b #$02 : STA.b $0E
    JMP DekuBaba_EmitPiece

.emerged_head
  ; --- Poses 2..5 (Emerged): Head -> [Lower Chin] -> Stem -> Kalyxo Bush ---
  ; Slot 0: Head Upper (16x16, SP4)
  ; Map pose (2..5) -> CHR ($88, $8A, $8C, $8E)
  LDA.w SprMiscE, X : SEC : SBC.b #$02 : ASL A : CLC : ADC.b #$88 : STA.b $0B
  LDA.b $05 : STA.b $0A
  LDA.w SprMiscB, X : STA.b $0C
  LDA.w SprMiscD, X : STA.b $0D
  LDA.b #$02 : STA.b $0E
  JSR DekuBaba_EmitPiece

  ; Slot 1 (Chomp poses 3 & 5 only): Lower Jaw Chin (8x8, SP4)
  LDA.w SprMiscE, X
  CMP.b #$03 : BEQ .chin_front
  CMP.b #$05 : BNE .draw_stem
    ; Side Lower Chin ($AB, 8x8): dx = head_dx + 6 (Right) or + 2 (Left), dy = head_dy + 16
    LDA.b #$AB : STA.b $0B
    LDA.w SprMiscA, X : CMP.b #$02 : BEQ .chin_left
      LDA.w SprMiscB, X : CLC : ADC.b #$06 : STA.b $0C
      BRA .chin_emit
.chin_left
    LDA.w SprMiscB, X : CLC : ADC.b #$02 : STA.b $0C
    BRA .chin_emit
.chin_front
    ; Front Lower Chin ($AA, 8x8): dx = head_dx + 4, dy = head_dy + 16
    LDA.b #$AA : STA.b $0B
    LDA.w SprMiscB, X : CLC : ADC.b #$04 : STA.b $0C
.chin_emit
    LDA.b $05 : STA.b $0A
    LDA.w SprMiscD, X : CLC : ADC.b #$10 : STA.b $0D
    STZ.b $0E ; 8x8
    JSR DekuBaba_EmitPiece

.draw_stem
  ; Slot 1/2: Kalyxo-Emerald Stem Connector ($BA vertical or $BB horizontal, 8x8, SP1)
  LDA.b $04 : STA.b $0A
  STZ.b $0E ; 8x8
  ; Use horizontal stem $BB when lunging sideways (Action 4 & Facing != 0)
  LDA.w SprAction, X : CMP.b #$04 : BNE .stem_vert
  LDA.w SprMiscA, X : BEQ .stem_vert
    LDA.b #$BB : STA.b $0B
    LDA.w SprMiscA, X : CMP.b #$02 : BEQ .stem_left
      LDA.b #$0A : STA.b $0C ; +10 px right of bush
      BRA .stem_h_y
.stem_left
    LDA.b #$FE : STA.b $0C   ; -2 px left of bush
.stem_h_y
    LDA.b #$01 : STA.b $0D   ; center height of bush
    JSR DekuBaba_EmitPiece
    BRA .draw_bush

.stem_vert
  LDA.b #$BA : STA.b $0B
  LDA.b #$04 : STA.b $0C ; centered horizontally on bush
  ; Place vertical stem midway between bush (0) and head_dy:
  ;   If head_dy >= 0 (Front Lunge downward): dy = +8; else dy = -5
  LDA.w SprMiscD, X : BPL .stem_down
    LDA.b #$FB : BRA .stem_vy
.stem_down
  LDA.b #$08
.stem_vy
  STA.b $0D
  JSR DekuBaba_EmitPiece

.draw_bush
  ; Final Slot: Grounded Kalyxo Bush Base ($84, 16x16, SP1) at (0, 0)
  LDA.b $04 : STA.b $0A
  LDA.b #$84 : STA.b $0B
  STZ.b $0C : STZ.b $0D
  LDA.b #$02 : STA.b $0E
  JMP DekuBaba_EmitPiece
}

; Draw Subtype 1 Bouncing Deku Stick pickup (dedicated 16x16 Page-1 wooden stick
; tile $AC, SP1 $33) plus Sprite_DrawShadow (preserves DP $00-$05 from PrepOamCoord!).
DekuBaba_DrawStick:
{
  ; Never flash unuploaded VRAM if spawned standalone before Stage 4 completes
  LDA.l DekuBaba_VramState : CMP.b #$01 : BNE .skip
  ; Blink during final 60 frames of phase 1 before despawn
  LDA.w SprMiscC, X : BEQ .vis
  LDA.w SprTimerA, X : CMP.b #$3C : BCS .vis
  LDA.b $1A : AND.b #$02 : BNE .skip
.vis
  JSL Sprite_PrepOamCoord : BCC .on_screen
.skip
  RTS

.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  ; Compute screen X/Y into $06/$07 & $08/$09 (keeping $00-$05 intact for shadow!)
  LDA.w SprX, X : STA.b $06
  LDA.w SprXH, X : STA.b $07
  LDA.w SprY, X : STA.b $08
  LDA.w SprYH, X : STA.b $09
  LDA.w SprHeight, X : STA.b $0C : STZ.b $0D
  REP #$20
  LDA.b $06 : SEC : SBC.b $E2 : STA.b $06
  LDA.b $08 : SEC : SBC.b $E8 : SEC : SBC.b $0C : STA.b $08
  SEP #$20

  LDY.b #$00
  LDA.b #$39 : STA.b $0A ; Priority 3, SP4 ($08), Page 1 ($01) -> authentic brown wood + green leaf!
  LDA.b #$AC : STA.b $0B ; Dedicated 16x16 Wooden Deku Stick w/ Green Leaf ($5AC0/$5BC0)
  STZ.b $0C              ; aligned cleanly in 16x16 cell
  STZ.b $0D
  LDA.b #$02 : STA.b $0E ; 16x16
  JSR DekuBaba_EmitPiece

  JSL Sprite_DrawShadow
  RTS
}

; ------------------------------------------------------------------------------
; Emit one 16x16 ($0E=$02) or 8x8 ($0E=$00) OAM piece with true SNES 9-bit X
; clipping. Preserves $00-$05 and X; advances Y by +4.
;   In: $06/$07=baseX, $08/$09=baseY, $0A=prop, $0B=chr, $0C=dx, $0D=dy, $0E=size
; ------------------------------------------------------------------------------
DekuBaba_EmitPiece:
{
  LDA.b $0C : BPL .dx_pos
    LDA.b #$FF : BRA .dx_hi
.dx_pos
  LDA.b #$00
.dx_hi
  XBA
  LDA.b $0C
  REP #$20
  CLC : ADC.b $06
  BPL .x_nonneg
    SEP #$20
    XBA : CMP.b #$FF : BNE .hide_x
    XBA
    PHA
    LDA.b $0E : BNE .clip16
      PLA : CMP.b #$F9 : BCC .hide_x
      BRA .x_neg_ok
.clip16
    PLA : CMP.b #$F1 : BCC .hide_x
.x_neg_ok
    STA.b ($90), Y
    LDA.b $0E : ORA.b #$01 : STA.b $0F ; X-MSB=1 | size
    BRA .do_y

.x_nonneg
  CMP.w #$0100 : BCS .hide_x16
  SEP #$20
  STA.b ($90), Y
  LDA.b $0E : STA.b $0F ; X-MSB=0 | size

.do_y
  INY
  LDA.b $0D : BPL .dy_pos
    LDA.b #$FF : BRA .dy_hi
.dy_pos
  LDA.b #$00
.dy_hi
  XBA
  LDA.b $0D
  REP #$20
  CLC : ADC.b $08
  CMP.w #$00E0 : BCS .hide_y16
  SEP #$20
  STA.b ($90), Y
  BRA .write_tail

.hide_x16
  SEP #$20
.hide_x
  LDA.b #$00 : STA.b ($90), Y
  INY
  BRA .hide_y
.hide_y16
  SEP #$20
.hide_y
  LDA.b #$F0 : STA.b ($90), Y
  STZ.b $0F

.write_tail
  INY
  LDA.b $0B : STA.b ($90), Y
  INY
  LDA.b $0A : STA.b ($90), Y
  PHY
  TYA : LSR #2 : TAY
  LDA.b $0F : STA.b ($92), Y
  PLY
  INY
  RTS
}

; ------------------------------------------------------------------------------
; 4-Frame Staged NMI VRAM Streamer — tail-called from DekuLeaf_NmiUpload (Bank $32).
; Entry: M=8, X=16, DBR=$00; DMA0=$1801, VMAIN=$80. Peak DMA <= 256 B/frame.
; Exit : A, X, Y, P, DBR preserved; $4304=$7E, $4302=$0ADC restored cleanly.
; ------------------------------------------------------------------------------
DekuBaba_NmiUpload:
{
  PHP : PHA
  LDA.l DekuBaba_VramState : BPL .fast_exit

  ; Upload only during steady active gameplay ($11==0, $19==0; $07/$09/$0B).
  LDA.b $11 : ORA.b $19 : BNE .fast_exit
  if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
    LDA.l Nmi_CustomDmaUsed : BNE .fast_exit
  endif
  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
.fast_exit
  PLA : PLP
  if defined("GARO_NMI_UPLOAD")
    JML Garo_NmiUpload
  elseif defined("NMI_ARBITER_DEFINED")
    JML NmiArbiter_RunSlot1
  elseif defined("HYLIAN_GUARD_NMI_UPLOAD")
    JML HylianGuard_NmiUpload
  elseif defined("WAYWARD_NPC_NMI_UPLOAD")
    JML WaywardNpc_NmiUpload
  else
    RTL
  endif

.mod_ok
if defined("NMI_ARBITER_DEFINED")
  REP #$20
  LDA.w #256
  JSL NmiArbiter_TrySpend|$800000
  SEP #$20
  BCS .fast_exit
endif
if defined("ABYSS_GBC_ENEMIES_NMI_DEFINED")
  LDA.l $7EF3CA : CMP.b #$40 : BNE +
    JML AbyssGbcEnm_DekuBaba_Nmi
+
endif
  PHX : PHY
  LDA.b #DekuBaba_GfxStart>>16 : STA.w $4304

  LDA.l DekuBaba_VramState
  CMP.b #$81 : BEQ .stage2
  CMP.b #$82 : BEQ .stage3
  CMP.b #$83 : BNE + : JMP .stage4 : +

  ; --- Stage 1 ($80 -> $81, 256 B): Kalyxo Bush ($84) + Appearing Bud ($86) ---
  LDX.w #$5840 : LDY.w #DekuBaba_GfxStart+$0000 : JSR .dma_row
  LDX.w #$5940 : LDY.w #DekuBaba_GfxStart+$0040 : JSR .dma_row
  LDX.w #$5860 : LDY.w #DekuBaba_GfxStart+$0080 : JSR .dma_row
  LDX.w #$5960 : LDY.w #DekuBaba_GfxStart+$00C0 : JSR .dma_row
  LDA.b #$81 : STA.l DekuBaba_VramState
  JMP .restore

.stage2
  ; --- Stage 2 ($81 -> $82, 256 B): Front Idle ($88) + Front Chomp ($8A) ---
  LDX.w #$5880 : LDY.w #DekuBaba_GfxStart+$0100 : JSR .dma_row
  LDX.w #$5980 : LDY.w #DekuBaba_GfxStart+$0140 : JSR .dma_row
  LDX.w #$58A0 : LDY.w #DekuBaba_GfxStart+$0180 : JSR .dma_row
  LDX.w #$59A0 : LDY.w #DekuBaba_GfxStart+$01C0 : JSR .dma_row
  LDA.b #$82 : STA.l DekuBaba_VramState
  BRA .restore

.stage3
  ; --- Stage 3 ($82 -> $83, 256 B): Side Idle ($8C) + Side Chomp ($8E) ---
  LDX.w #$58C0 : LDY.w #DekuBaba_GfxStart+$0200 : JSR .dma_row
  LDX.w #$59C0 : LDY.w #DekuBaba_GfxStart+$0240 : JSR .dma_row
  LDX.w #$58E0 : LDY.w #DekuBaba_GfxStart+$0280 : JSR .dma_row
  LDX.w #$59E0 : LDY.w #DekuBaba_GfxStart+$02C0 : JSR .dma_row
  LDA.b #$83 : STA.l DekuBaba_VramState
  BRA .restore

.stage4
  ; --- Stage 4 ($83 -> $01, 256 B): Chins/Stems ($AA) + Wooden Deku Stick ($AC) ---
  LDX.w #$5AA0 : LDY.w #DekuBaba_GfxStart+$0300 : JSR .dma_row
  LDX.w #$5BA0 : LDY.w #DekuBaba_GfxStart+$0340 : JSR .dma_row
  LDX.w #$5AC0 : LDY.w #DekuBaba_GfxStart+$0380 : JSR .dma_row
  LDX.w #$5BC0 : LDY.w #DekuBaba_GfxStart+$03C0 : JSR .dma_row
  LDA.b #$01 : STA.l DekuBaba_VramState

.restore
if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
endif
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20
  PLY : PLX : PLA : PLP
if defined("GARO_NMI_UPLOAD")
  JML Garo_NmiUpload
elseif defined("NMI_ARBITER_DEFINED")
  JML NmiArbiter_RunSlot1
else
  RTL
endif

.dma_row
  STX.w $2116
  STY.w $4302
  REP #$20
  LDA.w #$0040 : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B
  RTS
}

; 1024 bytes = 8 x 16x16 blocks (Kalyxo Bush SP1 + Minish Cap Heads SP4 + Chins/Stems + Deku Stick SP1).
; Generated & verified by Scripts/Generate/build_deku_baba_art.py.
DekuBaba_GfxStart:
  incbin "Data/graphics/enemies/deku_baba.4bpp"
DekuBaba_GfxEnd:

assert DekuBaba_GfxEnd-DekuBaba_GfxStart == $0400, "Deku Baba GFX must be 1024 bytes (8 x 16x16)"
assert (DekuBaba_GfxStart>>16) == ((DekuBaba_GfxEnd-1)>>16), "Deku Baba DMA source crossed bank"

DekuBaba_CodeEnd:
print "Deku Baba bytes: ", dec(DekuBaba_CodeEnd-DekuBaba_CodeStart)
