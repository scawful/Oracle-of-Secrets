; =========================================================
; Ganondorf finale, last phase: "the beast" (room $00)
;
; Included by ganondorf.asm inside its bank $2A block when
; !ENABLE_GANON_BEAST == 1. The beast is a second Ganondorf ($D3) slot that
; runs actions 8-15 (beast state = SprAction - 8). It has its own sheet
; (ganon_beast.bin, uploaded over Ganondorf's at VRAM $5000) and its own OBJ
; palette 6 (ganon_beast.pal).
;
; Hand-off: Ganondorf_Dead (timer 0) spawns the beast, sets GanondorfFight = 3,
; then frees Ganondorf. GanondorfFight = 3 keeps the Triforce door shut
; (Ganondorf_DoorGate). The beast's death scene ends with GanondorfFight = 2,
; so the existing gate opens the door.
;
; States (SprAction):
;   8  Enter       96 frames, cloak -> roar awakening, ring R0 becomes malice
;   9  Stalk       heavy animated stomping march (walk_l/idle/walk_r + micro-thud),
;                  plus Phase 3 Cloak-Warp Ambush (SprMiscA bit 6 = $40)
;   10 Throw       telegraphed trident_up wind-up (+ glint), releases spinning trident
;   11 Trident     trident_throw follow-through -> throbbing core_open/core_pulse;
;                  8-angle spinning boomerang trident; Phase 3 double-sweep
;   12 Roar/charge roar telegraph (quake), then charge_lean bull-rush to wall slam
;                  (Phase 2/3 wall slam erupts 4 diagonal dark-magic sparks)
;   13 Dazed       150 frames; throbbing core_open/core_pulse; no contact damage
;   14 Core hit    40 frames flinch; hits 2 and 4 arm malice stages 1 and 2
;   15 Dead        $C0 frames death scene; all malice disarmed on entry
;
; Phases (by remaining core hits SprMiscF out of 6):
;   Phase 1 (6..5): Heavy stomping march, boomerang trident throw, roar/bull-charge
;   Phase 2 (4..3): Malice Stage 1, faster march, slam sparks on charge impact,
;                   faster trident wind-up & recall
;   Phase 3 (2..1): Malice Stage 2, Cloak-Warp Ambush + flanking bat pair,
;                   Double-Sweep trident throws, fastest charge & slam sparks
;
; Core hit: Master Sword or better ($7EF359 >= 2), no item in use ($0301 = 0),
; only in states 11 and 13 (state 10 becomes 11 the frame the trident leaves).
; Six core hits kill the beast. No core hit while a malice job runs (guard).
;
; Sprite-local bytes (no new WRAM):
;   SprTimerA state timer         SprTimerB malice warning   SprTimerC trident out
;   SprTimerD follow-through / cloak-warp timer
;   SprTimerE footstep micro-quake timer (2 frames on stomp plant)
;   SprGfx    walk animation tick counter (heavy stomp cadence)
;   SprMiscA  bits 0-1 attack cycle, bit 5 ($20) cloak-warp toggle,
;             bit 6 ($40) cloak-warp active (Stalk) / double-sweep active (Trident),
;             bit 7 ($80) charge active (Roar)
;   SprMiscB  trident: 0 held, 1 out, 2 returning, 3 apex hover-spin
;   SprMiscC/SprMiscD trident X/Y low bytes (high bytes = the beast's)
;   SprMiscE/SprMiscG trident X/Y step, signed pixels per frame
;   SprMiscF  core hits left (6..1)
;   SprSubtype malice job: 0 idle, 1 R0, 2 stage 1, 3 stage 2; bit 7 = warning
;   SprCustom  malice cursor (cells written so far)
;
; Art: 16-bit SNES/Oracle-hybrid sheet from Data/graphics/ganon_beast (canonical.png +
; project.json), packed by Scripts/Generate/build_ganon_beast_art.py into
; ganon_beast.bin/.pal/_frames.asm. Cells $6A/$6C/$6E/$80/$82 stay Ganondorf's.
; OAM: the beast owns 16 entries of its default region (SprNbrOAM low bits $0F);
; 0-11 body, 12-13 flying trident, 14 telegraph sparkle/glint, 15 shadow.
; =========================================================

; ---- Malice floor look (BG palette row and tile16 words) ----
!Malice_PalRow     = 6
!Malice_TL         = (!Malice_PalRow<<10)|$00EC
!Malice_TR         = (!Malice_PalRow<<10)|$00ED
!Malice_BL         = (!Malice_PalRow<<10)|$00FC
!Malice_BR         = (!Malice_PalRow<<10)|$00FD
!Malice_Col10      = $280A
!Malice_Col11      = $4C14
!Malice_Col12      = $701C
!Malice_ColPulse   = $7E9F
!Malice_ColAddr    = $7EC500+(!Malice_PalRow*$20)+(10*2) ; live row, colors 10-12
!Malice_ColMirror  = $7EC300+(!Malice_PalRow*$20)+(10*2) ; fade-target row
!Malice_Attr       = $0D0D  ; tile type $0D (spike floor) on both tile8 halves

; Option A: ring R0 (the stomp pit ring) becomes malice at beast Enter.
; 0 = leave the pits as they are.
!Beast_MaliceR0    = 1

!Malice_CellsPerFrame = 1 ; 1 cell/frame (4 $7E1002 stripes, 0 VBlank overrun; finishes 46 R0 cells in 46f < 96f Beast_Enter)
!Malice_QueueMax      = $00E4 ; last $1000 value that still fits one 24-byte entry
!Malice_WarnTime      = 60

; ---- Beast tuning (D8 Gyorg Pair-inspired deliberate pacing & lock-in telegraphs) ----
!Beast_CoreHits      = 6
!Beast_EnterTime     = 96
!Beast_EnterBlink    = 48
!Beast_StalkMin      = 96
!Beast_StalkMax      = 144
!Beast_StandoffDist  = $38   ; 56 px Manhattan standoff -> flanks on patrol table instead of bulldozing
!Beast_RecoverDazed  = 16    ; brief grounded breather after Beast_Dazed expires
!Beast_RecoverHit    = 20    ; brief grounded breather after Beast_Hit flinch
!Beast_RecoverTrid   = 12    ; brief grounded breather after Beast_Trident
!Beast_ThrowTimeP1   = 36    ; 24f hoist + 12f lock-in glint hold
!Beast_ThrowTimeP2   = 32    ; 20f hoist + 12f lock-in glint hold
!Beast_ThrowTimeP3   = 28    ; 16f hoist + 12f lock-in glint hold
!Beast_ThrowLock     = 12    ; 12f lock-in aim hold + sparkle glint before release
!Beast_ThrowFollow   = 14    ; frames holding trident_throw follow-through
!Beast_TridentTime   = 136
!Beast_TridentOut    = 40
!Beast_TridentApex   = 12    ; 12f energized hover-spin at apex before recall
!Beast_TridentSpeed  = $40   ; 4 px per frame after >>4
!Beast_TridentBackP1 = 4     ; px per axis per frame on return (Phase 1)
!Beast_TridentBackP2 = 5     ; faster return (Phase 2/3)
!Beast_RoarTimeP1    = 36    ; Beat 1 roar + quake (before 16f lock-in crouch)
!Beast_RoarTimeP2    = 32
!Beast_RoarTimeP3    = 28
!Beast_ChargeLock    = 16    ; Beat 2 horn-lower crouch with fixed aim + hoof-scrape
!Beast_ChargeTime    = 68    ; fallback if the clamp never blocks the charge
!Beast_SlamRebound   = 12    ; inward rebound px on wall slam so Dazed stays inside safe ring
!Beast_DazedTimeP1   = 160
!Beast_DazedTimeP2   = 145
!Beast_DazedTimeP3   = 130
!Beast_HitTime       = 40
!Beast_DeadTime      = $C0
!Beast_WarpTime      = $50   ; 80f: 28f vanish, reloc @ $34, 36f shimmer, arrive @ $10, 16f poise
!Beast_WarpReloc     = $34
!Beast_WarpArrive    = $10
!Beast_WalkSpeedP1   = $0A
!Beast_WalkSpeedP2   = $0C
!Beast_WalkSpeedP3   = $0E
!Beast_ChargeSpeedP1 = $1C
!Beast_ChargeSpeedP2 = $20
!Beast_ChargeSpeedP3 = $24
!Beast_HandX         = -16   ; left raised hand origin for trident_up
!Beast_HandY         = -28

; OAM entries (see header).
!Beast_OamCount      = $0F   ; SprNbrOAM low bits: 16 entries
!Beast_TridentEntry  = 12
!Beast_GlintEntry    = 14

!Beast_ActEnter   = $08
!Beast_ActStalk   = $09
!Beast_ActThrow   = $0A
!Beast_ActTrident = $0B
!Beast_ActRoar    = $0C
!Beast_ActDazed   = $0D
!Beast_ActHit     = $0E
!Beast_ActDead    = $0F

; Frame tables (BeastFrames_start_index, _x_offsets, ...) and !BeastFrame_* ids.
BeastFrames:
  incsrc "ganon_beast_frames.asm"

; =========================================================
; Spawn from Ganondorf_Dead. X = Ganondorf slot.
; Carry set = beast spawned; carry clear = no free slot (retry next frame).
Beast_Spawn:
{
  LDA.b #Sprite_Ganondorf : JSL Sprite_SpawnDynamically : BPL .spawned
    CLC
    RTS
  .spawned
  LDA.w SprX, X : STA.w SprX, Y
  LDA.w SprXH, X : STA.w SprXH, Y
  LDA.w SprY, X : STA.w SprY, Y
  LDA.w SprYH, X : STA.w SprYH, Y
  LDA.w SprFloor, X : STA.w SprFloor, Y
  PHX
  TYX
  JSR Beast_Init
  PLX
  SEC
  RTS
}

; X = beast slot.
Beast_Init:
{
  LDA.b #$FF : STA.w SprHealth, X
  LDA.b #!Beast_CoreHits : STA.w SprMiscF, X
  LDA.w SprGfxProps, X : ORA.b #$40 : STA.w SprGfxProps, X ; impervious
  LDA.b #!Beast_ActEnter : STA.w SprAction, X
  LDA.b #!Beast_EnterTime : STA.w SprTimerA, X
  LDA.b #$00
  STA.w SprHeight, X
  STA.w SprFrame, X
  STA.w SprGfx, X
  STA.w SprMiscA, X
  STA.w SprMiscB, X
  STA.w SprMiscC, X
  STA.w SprMiscD, X
  STA.w SprMiscE, X
  STA.w SprMiscG, X
  STA.w SprCustom, X
  STA.w SprTimerB, X
  STA.w SprTimerC, X
  STA.w SprTimerD, X
  STA.w SprTimerE, X
  STA.w SprXSpeed, X
  STA.w SprYSpeed, X
if !Beast_MaliceR0 == 1
  LDA.b #$01
endif
  STA.w SprSubtype, X ; malice job R0 (or idle)
  LDA.w SprNbrOAM, X : AND.b #$E0 : ORA.b #!Beast_OamCount : STA.w SprNbrOAM, X
  JSR Beast_ClearCollapse
  JSR ApplyBeastGraphics
  JSR Beast_ApplyPalette
  LDA.b #$00 : JSR Malice_SetColors
  RTS
}

; Stop the stomp floor collapse: overlords $0C-$0F and pending falling-tile
; garnishes ($03), so no pit lands on a malice cell after R0 is written.
Beast_ClearCollapse:
{
  LDY.b #$07
  .overlord
    LDA.w OverlordId, Y : CMP.b #$0C : BCC .next_overlord
    CMP.b #$10 : BCS .next_overlord
      LDA.b #$00 : STA.w OverlordId, Y
    .next_overlord
    DEY : BPL .overlord
  PHX
  LDX.b #$1D
  .garnish
    LDA.l $7FF800, X : CMP.b #$03 : BNE .next_garnish
      LDA.b #$00 : STA.l $7FF800, X
    .next_garnish
    DEX : BPL .garnish
  PLX
  RTS
}

; Beast OBJ palette 6, colors 1-15, to the live and fade-target buffers.
; Keeps X.
Beast_ApplyPalette:
{
  PHX
  REP #$30
  LDX.w #$001C
  .color
    LDA.l BeastPalette+2, X
    STA.l $7EC6C2, X
    STA.l $7EC4C2, X
    DEX : DEX : BPL .color
  SEP #$30
  LDA.b #$01 : STA.b $15
  PLX
  RTS
}

; Fairy revive (BossReinject): the game over module reloaded sheets and palettes.
Beast_Reinject:
{
  JSR ApplyBeastGraphics
  JSR Beast_ApplyPalette
  LDA.w SprAction, X : CMP.b #!Beast_ActDead : BNE .malice
    JMP Malice_ClearLook
  .malice
  LDA.b #$00 : JMP Malice_SetColors
}

; Beast sheet -> second OBJ name table (VRAM $5000-$5FFF, 8,192 B = 32x256 B).
; In: M=8 X=8. Keeps X.
; Zero mid-frame forced blank: if INIDISP mirror $13 has bit 7 set (already in
; forced blank), DMA synchronously; on bright display ($13 & $80 == 0), arm
; BossReinject = #$C0 so Core/nmi_uploads.asm streams 32 x 256 B safely in VBlank!
ApplyBeastGraphics:
{
  LDA.b $13 : BMI .sync_blank
    LDA.b #$C0 : STA.w BossReinject
    RTS
  .sync_blank
  PHX
  REP #$20
  LDX.b #$80 : STX.w $2115
  LDA.w #$5000 : STA.w $2116
  LDA.w #$1801 : STA.w $4300
  LDA.w #BeastGraphics : STA.w $4302
  LDX.b #BeastGraphics>>16 : STX.w $4304
  LDA.w #$2000 : STA.w $4305
  LDX.b #$01 : STX.w $420B
  SEP #$30
  STZ.w BossReinject
  PLX
  RTS
}

; =========================================================
; Returns Y = phase index: 0 (P1: hits 6..5), 1 (P2: hits 4..3), 2 (P3: hits 2..1).
; Keeps X.
Beast_GetPhase:
{
  LDY.b #$00
  LDA.w SprMiscF, X : CMP.b #$05 : BCS .done
    INY
    CMP.b #$03 : BCS .done
      INY
  .done
  RTS
}

; Brief 1px vertical micro-shudder on heavy footsteps and charge wall slams.
; Never overrides a full malice-warning or roar quake.
Beast_RunMicroQuake:
{
  LDA.w SprSubtype, X : BMI .done
  LDA.w SprAction, X : CMP.b #!Beast_ActRoar : BEQ .done
  CMP.b #!Beast_ActDead : BEQ .done
  LDA.w SprTimerE, X : BEQ .done
    CMP.b #$01 : BEQ .clear
      AND.b #$01 : STA.w $011C
      STZ.w $011D
      RTS
    .clear
    STZ.w $011C
    STZ.w $011D
  .done
  RTS
}

; =========================================================
Beast_Main:
{
  JSR Malice_Run
  JSR Beast_RunMicroQuake
  LDA.w SprAction, X : SEC : SBC.b #$08
  JSL JumpTableLocal
  dw Beast_Enter
  dw Beast_Stalk
  dw Beast_Throw
  dw Beast_Trident
  dw Beast_Roar
  dw Beast_Dazed
  dw Beast_Hit
  dw Beast_Dead
}

; 8: appear where Ganondorf fell: billowing cloak -> roaring awakening -> march.
Beast_Enter:
{
  LDA.w SprTimerA, X : CMP.b #!Beast_EnterTime-!Beast_EnterBlink : BCC .awaken
    JSR Beast_SetCloakFrame
    RTS
  .awaken
  CMP.b #!Beast_EnterTime-!Beast_EnterBlink-1 : BNE .no_roar_sfx
    LDA.b #$35 : STA.w $012E
  .no_roar_sfx
  LDA.b #!BeastFrame_roar : STA.w SprFrame, X
  LDA.w SprTimerA, X : CMP.b #$14 : BCC .settle
    JSR Ganondorf_Quake
    RTS
  .settle
  JSR Ganondorf_StopQuake
  LDA.b #!BeastFrame_idle : STA.w SprFrame, X
  LDA.w SprTimerA, X : BNE .wait
    JSR Beast_GotoStalk
  .wait
  RTS
}

; 9: autonomous prowling/flanking march on an 8-waypoint arena patrol table
; (never stands frozen in place and never bulldozes Link!), alternating between
; table-patrol segments and standoff-bounded pursuit, or Phase 3 Cloak-Warp Ambush.
Beast_Stalk:
{
  LDA.w SprMiscA, X : AND.b #$40 : BEQ .march
    JMP Beast_CloakWarp
  .march
  ; Brief grounded recovery breath (SprTimerD != 0: 12-20f) right after Hit/Dazed/Trident
  LDA.w SprTimerD, X : BNE .hold_stance
  ; Prowl autonomously along the 8-waypoint arena patrol table on even cycles OR
  ; whenever within standoff range of Link (circling/flanking instead of freezing!).
  LDA.w SprMiscA, X : AND.b #$01 : BEQ .table_patrol
  JSR Beast_IsWithinStandoff : BCS .table_patrol
    ; Odd cycle & outside standoff: purposeful march toward Link until standoff
    JSR Beast_GetPhase
    LDA.w .walk_speed, Y : JSL Sprite_ApplySpeedTowardsPlayer
    BRA .move_step
  .table_patrol
    JSR Beast_ApplyPatrolSpeed
  .move_step
    JSR Ganondorf_MoveClamped
    JSR Beast_ClampSafeArena
    JSR Beast_StepWalkAnim
    BRA .check_attack
  .hold_stance
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    LDA.b #!BeastFrame_idle : STA.w SprFrame, X
  .check_attack
  JSL Sprite_CheckDamageToPlayer
  LDA.w SprTimerA, X : BNE .wait
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    JSR Beast_GetPhase
    ; Advance attack cycle bits 0-1 while keeping patrol waypoint (bits 2-4) & flags intact.
    LDA.w SprMiscA, X : AND.b #$FC : STA.b $00
    LDA.w SprMiscA, X : AND.b #$03 : INC A
    CMP.w .cycle_mod, Y : BCC .cycle
      LDA.b #$00
    .cycle
    PHA
    ORA.b $00 : STA.w SprMiscA, X
    PLA : BEQ .roar
      JSR Beast_StartThrow
      RTS
    .roar
    JSR Beast_StartRoar
  .wait
  RTS

  .walk_speed : db !Beast_WalkSpeedP1, !Beast_WalkSpeedP2, !Beast_WalkSpeedP3
  .cycle_mod  : db 3, 2, 2
}

; Steer Beast smoothly toward the current waypoint in the 8-point octagonal arena
; patrol table (index in SprMiscA bits 2..4). Clamps waypoint to active safe box
; so Phase 2/3 Malice borders smoothly tighten the patrol loop; reverses CW/CCW
; on each core hit (SprMiscF bit 0). Keeps X.
Beast_ApplyPatrolSpeed:
{
  JSR Beast_GetPhase
  LDA.w Beast_Stalk_walk_speed, Y : STA.b $04 ; +speed
  EOR.b #$FF : INC A : STA.b $05              ; -speed
  ; Load phase safe-box bounds to clamp waypoint target cleanly
  LDA.w Beast_ClampSafeArena_min_x, Y : STA.b $06
  LDA.w Beast_ClampSafeArena_max_x, Y : STA.b $07
  LDA.w Beast_ClampSafeArena_min_y, Y : STA.b $08
  LDA.w Beast_ClampSafeArena_max_y, Y : STA.b $09
  ; Current waypoint index W = (SprMiscA >> 2) & 7
  LDA.w SprMiscA, X : LSR #2 : AND.b #$07 : TAY
  ; Clamped target X -> $00
  LDA.w .px, Y
  CMP.b $06 : BCS .tx_lo_ok : LDA.b $06 : .tx_lo_ok
  CMP.b $07 : BCC .tx_hi_ok : LDA.b $07 : .tx_hi_ok
  STA.b $00
  ; Clamped target Y -> $01
  LDA.w .py, Y
  CMP.b $08 : BCS .ty_lo_ok : LDA.b $08 : .ty_lo_ok
  CMP.b $09 : BCC .ty_hi_ok : LDA.b $09 : .ty_hi_ok
  STA.b $01

  ; Check arrival (|SprX - $00| <= 6 and |SprY - $01| <= 6)
  LDA.w SprX, X : SEC : SBC.b $00 : BPL .adx : EOR.b #$FF : INC A : .adx
  CMP.b #$07 : BCS .steer
  LDA.w SprY, X : SEC : SBC.b $01 : BPL .ady : EOR.b #$FF : INC A : .ady
  CMP.b #$07 : BCS .steer
    ; Advance waypoint CW (SprMiscF even) or CCW (SprMiscF odd)
    TYA
    LDY.w SprMiscF, X : TYA : AND.b #$01 : BNE .ccw
      LDA.w SprMiscA, X : LSR #2 : INC A : BRA .store_wp
    .ccw
      LDA.w SprMiscA, X : LSR #2 : DEC A
    .store_wp
    AND.b #$07 : ASL #2 : STA.b $02
    LDA.w SprMiscA, X : AND.b #$E3 : ORA.b $02 : STA.w SprMiscA, X

  .steer
  ; Axis X velocity toward $00 (deadzone +/-2 px)
  STZ.w SprXSpeed, X
  LDA.b $00 : SEC : SBC.w SprX, X : BEQ .steer_y
  BMI .go_west
    CMP.b #$03 : BCC .steer_y
    LDA.b $04 : STA.w SprXSpeed, X : BRA .steer_y
  .go_west
    CMP.b #$FE : BCS .steer_y
    LDA.b $05 : STA.w SprXSpeed, X
  .steer_y
  STZ.w SprYSpeed, X
  LDA.b $01 : SEC : SBC.w SprY, X : BEQ .done
  BMI .go_north
    CMP.b #$03 : BCC .done
    LDA.b $04 : STA.w SprYSpeed, X : RTS
  .go_north
    CMP.b #$FE : BCS .done
    LDA.b $05 : STA.w SprYSpeed, X
  .done
  RTS

  ; 8-point octagonal patrol ring around the Triforce ($70, $84):
  ; N, NE, E, SE, S, SW, W, NW
  .px : db $70, $94, $9C, $94, $70, $4C, $44, $4C
  .py : db $62, $68, $84, $A0, $A6, $A0, $84, $68
}

; Carry set if Link is within !Beast_StandoffDist (Manhattan px) in same quadrant.
; Keeps X.
Beast_IsWithinStandoff:
{
  LDA.w SprXH, X : CMP.b $23 : BNE .far
  LDA.w SprYH, X : CMP.b $21 : BNE .far
  LDA.w SprX, X : SEC : SBC.b $22 : BPL .dx_pos
    EOR.b #$FF : INC A
  .dx_pos
  STA.b $00
  LDA.w SprY, X : SEC : SBC.b $20 : BPL .dy_pos
    EOR.b #$FF : INC A
  .dy_pos
  CLC : ADC.b $00 : BCS .far
  CMP.b #!Beast_StandoffDist : BCS .far
    SEC
    RTS
  .far
  CLC
  RTS
}

; 2-frame billowing cloak animation for Beast_Enter and Beast_CloakWarp. Keeps X.
Beast_SetCloakFrame:
{
  LDA.b $1A : AND.b #$08 : BNE .billow
    LDA.b #!BeastFrame_cloak : STA.w SprFrame, X
    RTS
  .billow
  LDA.b #!BeastFrame_cloak_billow : STA.w SprFrame, X
  RTS
}

; Heavy 4-step stomping march animation: walk_l -> idle (THUD!) -> walk_r -> idle (THUD!).
; SprGfx bits 0-3 = tick countdown, bits 4-5 = step index (0..3).
Beast_StepWalkAnim:
{
  LDA.w SprGfx, X : AND.b #$0F : BNE .tick_down
    ; Advance step index (0->1->2->3->0) and reload phase-scaled period.
    JSR Beast_GetPhase
    LDA.w SprGfx, X : CLC : ADC.b #$10 : AND.b #$30
    ORA.w .step_ticks, Y : STA.w SprGfx, X
    LSR #4 : TAY
    LDA.w .frames, Y : STA.w SprFrame, X
    ; Step 1 and 3 are heavy hoof plants: subtle screen micro-thud + low thud SFX.
    TYA : AND.b #$01 : BEQ .done
      LDA.b #$03 : STA.w SprTimerE, X
      LDA.b #$07 : STA.w $012D
    .done
    RTS
  .tick_down
  DEC.w SprGfx, X
  LDA.w SprGfx, X : LSR #4 : AND.b #$03 : TAY
  LDA.w .frames, Y : STA.w SprFrame, X
  RTS

  .step_ticks : db 14, 12, 10
  .frames     : db !BeastFrame_walk_l, !BeastFrame_idle, !BeastFrame_walk_r, !BeastFrame_idle
}

; Phase 3 Cloak-Warp Ambush (sub-mode of Stalk, SprMiscA bit 6 = $40).
; 3-beat fair ambush: 28f cloak_billow vanish -> relocate @ $34 -> 36f materialize
; shimmer (0 contact damage!) -> arrival thud + flanking bats @ $10 -> 16f grounded
; idle poise beat before starting Throw or Roar.
Beast_CloakWarp:
{
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  LDA.w SprTimerD, X : BEQ .ambush
  CMP.b #!Beast_WarpArrive : BCC .poise_beat
  BEQ .arrive_beat
    JSR Beast_SetCloakFrame
    CMP.b #!Beast_WarpReloc : BNE .wait
      ; Relocate cleanly to a safe inner-arena perch opposite Link's current quadrant half.
      JSR Beast_ChooseWarpPerch
      LDA.b #$29 : JSL SpriteSFX_QueueSFX3WithPan
    .wait
    RTS
  .arrive_beat
    LDA.b #$04 : STA.w SprTimerE, X ; arrival micro-quake
    LDA.b #$07 : STA.w $012D        ; heavy arrival landing thud
    JSR Beast_SpawnBatPair
  .poise_beat
    LDA.b #!BeastFrame_idle : STA.w SprFrame, X
    RTS

  .ambush
  LDA.w SprMiscA, X : AND.b #$BF : STA.w SprMiscA, X
  ; Alternate ambush follow-up between Boomerang Trident and Locked-In Bull-Charge.
  LDA.w SprMiscA, X : AND.b #$01 : BNE .ambush_roar
    JMP Beast_StartThrow
  .ambush_roar
  JMP Beast_StartRoar
}

; Pick an inner-arena perch ($54/$8C x $6C/$A4) safely inside Malice Stage 2,
; biased away from Link so he gets a fair visual telegraph before the ambush.
Beast_ChooseWarpPerch:
{
  LDY.b #$00
  LDA.b $22 : CMP.b #$70 : BCS .west
    INY
  .west
  LDA.b $20 : CMP.b #$88 : BCS .north
    INY : INY
  .north
  LDA.w .px, Y : STA.w SprX, X
  LDA.b $23 : STA.w SprXH, X
  LDA.w .py, Y : STA.w SprY, X
  LDA.b $21 : STA.w SprYH, X
  STZ.w $0D70, X
  STZ.w $0D60, X
  RTS

  .px : db $54, $8C, $54, $8C
  .py : db $6C, $6C, $A4, $A4
}

Beast_StartThrow:
{
  JSR Beast_GetPhase
  LDA.b #!Beast_ActThrow : STA.w SprAction, X
  LDA.w .windup, Y : STA.w SprTimerA, X
  LDA.b #!BeastFrame_trident_up : STA.w SprFrame, X
  LDA.b #$25 : JSL SpriteSFX_QueueSFX3WithPan ; sharp weapon-hoist telegraph cue
  RTS

  .windup : db !Beast_ThrowTimeP1, !Beast_ThrowTimeP2, !Beast_ThrowTimeP3
}

Beast_StartRoar:
{
  JSR Beast_GetPhase
  LDA.b #!Beast_ActRoar : STA.w SprAction, X
  LDA.w .roar_time, Y : STA.w SprTimerA, X
  LDA.b #!BeastFrame_roar : STA.w SprFrame, X
  LDA.b #$35 : STA.w $012E
  RTS

  .roar_time : db !Beast_RoarTimeP1, !Beast_RoarTimeP2, !Beast_RoarTimeP3
}

; 10: 2-beat telegraphed trident hoist -> 12f lock-in aim hold + sparkle glint ->
; release. Enters state 11 in the release frame so the core is open immediately.
Beast_Throw:
{
  LDA.b #!BeastFrame_trident_up : STA.w SprFrame, X
  JSL Sprite_CheckDamageToPlayer
  LDA.w SprTimerA, X : BEQ .release
  CMP.b #!Beast_ThrowLock : BNE .wait
    ; Lock in throw trajectory 12 frames before release + crisp glint cue!
    LDA.b #!Beast_TridentSpeed : JSL Sprite_ApplySpeedTowardsPlayer
    LDA.w SprXSpeed, X : JSR Beast_Speed16 : STA.w SprMiscE, X
    LDA.w SprYSpeed, X : JSR Beast_Speed16 : STA.w SprMiscG, X
    ORA.w SprMiscE, X : BNE .lock_ok
      LDA.b #$04 : STA.w SprMiscG, X ; guard against zero velocity when Link overlaps anchor
    .lock_ok
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    LDA.b #$05 : JSL SpriteSFX_QueueSFX2WithPan ; metallic lock-in glint cue
  .wait
  RTS

  .release
  LDA.w SprX, X : CLC : ADC.b #!Beast_HandX : STA.w SprMiscC, X
  LDA.w SprY, X : CLC : ADC.b #!Beast_HandY : STA.w SprMiscD, X
  ; Safety guard if Double-Sweep or external entry skipped lock frame
  LDA.w SprMiscE, X : ORA.w SprMiscG, X : BNE .vel_ready
    LDA.b #$04 : STA.w SprMiscG, X
  .vel_ready
  LDA.b #$01 : STA.w SprMiscB, X
  LDA.b #!Beast_TridentOut : STA.w SprTimerC, X
  LDA.b #!Beast_ThrowFollow : STA.w SprTimerD, X
  LDA.b #!Beast_ActTrident : STA.w SprAction, X
  LDA.b #!Beast_TridentTime : STA.w SprTimerA, X
  LDA.b #!BeastFrame_trident_throw : STA.w SprFrame, X
  LDA.b #$29 : JSL SpriteSFX_QueueSFX3WithPan
  RTS
}

; Signed speed (1/16 px) -> signed px per frame.
Beast_Speed16:
{
  CMP.b #$80 : ROR A
  CMP.b #$80 : ROR A
  CMP.b #$80 : ROR A
  CMP.b #$80 : ROR A
  RTS
}

; 11: sweeping throw follow-through -> throbbing core_open/core_pulse while
; 8-angle spinning boomerang trident flies out and recalls. Phase 3 chains a
; Double-Sweep second throw if unpunished!
Beast_Trident:
{
  JSR Beast_TryCoreHit : BCC .no_hit
    RTS
  .no_hit
  JSL Sprite_CheckDamageToPlayer
  JSR Beast_TridentMove
  JSR Beast_TridentDamage
  ; Show powerful sweeping throw follow-through for 14 frames, then pulse open core.
  LDA.w SprTimerD, X : BNE .follow_pose
    JSR Beast_SetCorePulseFrame
    BRA .check_caught
  .follow_pose
  LDA.b #!BeastFrame_trident_throw : STA.w SprFrame, X
  .check_caught
  LDA.w SprMiscB, X : BEQ .caught
  LDA.w SprTimerA, X : BNE .wait
  .caught
    STZ.w SprMiscB, X
    ; Phase 3 Double-Sweep: chain one rapid second throw when bit 6 is still clear.
    JSR Beast_GetPhase
    CPY.b #$02 : BNE .to_stalk
    LDA.w SprMiscA, X : AND.b #$40 : BNE .to_stalk
      LDA.w SprMiscA, X : ORA.b #$40 : STA.w SprMiscA, X
      LDA.b #!Beast_ActThrow : STA.w SprAction, X
      LDA.b #$1A : STA.w SprTimerA, X ; 14f hoist + 12f lock-in glint hold
      LDA.b #!BeastFrame_trident_up : STA.w SprFrame, X
      LDA.b #$25 : JSL SpriteSFX_QueueSFX3WithPan
      RTS
    .to_stalk
    LDA.w SprMiscA, X : AND.b #$BF : STA.w SprMiscA, X
    LDA.b #!Beast_RecoverTrid : STA.w SprTimerD, X
    JSR Beast_GotoStalk
  .wait
  RTS
}

; Alternate core_open and core_pulse every 8 frames so the weak-point visibly throbs.
Beast_SetCorePulseFrame:
{
  LDA.b $1A : AND.b #$08 : BNE .pulse
    LDA.b #!BeastFrame_core_open : STA.w SprFrame, X
    RTS
  .pulse
  LDA.b #!BeastFrame_core_pulse : STA.w SprFrame, X
  RTS
}

; 12: 3-beat bull-charge:
;   Beat 1 (bits 7..6 = 00): Roar + room quake (36/32/28f)
;   Beat 2 (bit 6 = $40):    16f lock-in horn-lower crouch (fixed aim + hoof-scrape)
;   Beat 3 (bit 7 = $80):    2-frame gallop bull-charge -> wall slam + inward rebound
;                            (+ 4 diagonal embers in P2/P3) -> Beast_Dazed!
Beast_Roar:
{
  JSL Sprite_CheckDamageToPlayer
  LDA.w SprMiscA, X : BMI .charge
  BIT.b #$40 : BNE .crouch_lock
    ; Beat 1: Roar + quake
    LDA.b #!BeastFrame_roar : STA.w SprFrame, X
    JSR Ganondorf_Quake
    LDA.w SprTimerA, X : BNE .wait
      JSR Ganondorf_StopQuake
      ; Lock in charge trajectory now for 16f horn-lower crouch telegraph!
      JSR Beast_GetPhase
      LDA.w .charge_speed, Y : JSL Sprite_ApplySpeedTowardsPlayer
      LDA.w SprXSpeed, X : STA.w SprMiscE, X
      LDA.w SprYSpeed, X : STA.w SprMiscG, X
      STZ.w SprXSpeed, X
      STZ.w SprYSpeed, X
      LDA.w SprMiscA, X : ORA.b #$40 : STA.w SprMiscA, X
      LDA.b #!Beast_ChargeLock : STA.w SprTimerA, X
      LDA.b #!BeastFrame_charge_lean : STA.w SprFrame, X
      LDA.b #$03 : STA.w SprTimerE, X ; hoof-scrape shudder
      LDA.b #$07 : STA.w $012D        ; heavy hoof-scrape cue
    .wait
    RTS

  .crouch_lock
    ; Beat 2: 16f locked-in horn-lower crouch before launching
    LDA.b #!BeastFrame_charge_lean : STA.w SprFrame, X
    LDA.w SprTimerA, X : BNE .wait
      LDA.w SprMiscA, X : AND.b #$BF : ORA.b #$80 : STA.w SprMiscA, X
      LDA.w SprMiscE, X : STA.w SprXSpeed, X
      LDA.w SprMiscG, X : STA.w SprYSpeed, X
      LDA.b #!Beast_ChargeTime : STA.w SprTimerA, X
      LDA.b #$29 : JSL SpriteSFX_QueueSFX3WithPan
      RTS

  .charge
  ; Beat 3: 2-frame bull-charge gallop (charge_lean <-> charge_stride every 4f)
  LDA.b $1A : AND.b #$04 : BNE .charge_stride
    LDA.b #!BeastFrame_charge_lean : BRA .set_charge_frame
  .charge_stride
    LDA.b #!BeastFrame_charge_stride
  .set_charge_frame
  STA.w SprFrame, X
  JSR Ganondorf_MoveClamped : BCS .wall_slam
  JSR Beast_ClampSafeArena : BCS .wall_slam
  LDA.w SprTimerA, X : BNE .wait
  .wall_slam
  LDA.w SprMiscA, X : AND.b #$3F : STA.w SprMiscA, X
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  JSR Beast_ReboundInward
  LDA.b #$06 : STA.w SprTimerE, X
  LDA.b #$07 : STA.w $012D ; heavy wall-slam impact thud
  LDA.b #$35 : STA.w $012E ; room slam rumble
  ; Phase 2 & 3: slam shockwave erupts 4 diagonal dark-magic embers!
  JSR Beast_GetPhase
  CPY.b #$00 : BEQ .enter_dazed
    JSR Beast_SpawnSlamSparks
  .enter_dazed
  LDA.b #!Beast_ActDazed : STA.w SprAction, X
  LDA.w .dazed_time, Y : STA.w SprTimerA, X
  LDA.b #!BeastFrame_dazed_slump : STA.w SprFrame, X
  RTS

  .charge_speed : db !Beast_ChargeSpeedP1, !Beast_ChargeSpeedP2, !Beast_ChargeSpeedP3
  .dazed_time   : db !Beast_DazedTimeP1, !Beast_DazedTimeP2, !Beast_DazedTimeP3
}

; Clamp Beast anchor (SprX, SprY) inside the phase's active Malice-free safe box
; so Phase 2/3 marches and bull-charge slams never park the slumped core inside
; floor spikes. Returns Carry set if clamped. Keeps X.
Beast_ClampSafeArena:
{
  JSR Beast_GetPhase
  STZ.b $00
  LDA.w SprX, X
  CMP.w .min_x, Y : BCS .chk_max_x
    LDA.w .min_x, Y : STA.w SprX, X : INC.b $00 : BRA .chk_min_y
  .chk_max_x
  CMP.w .max_x, Y : BCC .chk_min_y : BEQ .chk_min_y
    LDA.w .max_x, Y : STA.w SprX, X : INC.b $00
  .chk_min_y
  LDA.w SprY, X
  CMP.w .min_y, Y : BCS .chk_max_y
    LDA.w .min_y, Y : STA.w SprY, X : INC.b $00 : BRA .done
  .chk_max_y
  CMP.w .max_y, Y : BCC .done : BEQ .done
    LDA.w .max_y, Y : STA.w SprY, X : INC.b $00
  .done
  LDA.b $00 : CMP.b #$01 ; Carry set iff any axis was clamped
  RTS

  ; Phase 1: full arena ($38..$A8 x $58..$B8)
  ; Phase 2: inside Stage 1 safe box ($48..$98 x $60..$A8)
  ; Phase 3: inside Stage 2 safe box ($54..$8C x $68..$9C)
  .min_x : db $38, $48, $54
  .max_x : db $A8, $98, $8C
  .min_y : db $58, $60, $68
  .max_y : db $B8, $A8, $9C
}

; Rebound Beast inward by !Beast_SlamRebound px toward arena center ($70, $84)
; on bull-charge wall slam so Link always has clean melee clearance around the
; exposed core inside Farore's Safe-Center Ring. Keeps X.
Beast_ReboundInward:
{
  LDA.w SprX, X : CMP.b #$70 : BEQ .rebound_y : BCC .x_east
    SEC : SBC.b #!Beast_SlamRebound
    CMP.b #$70 : BCS .store_x
      LDA.b #$70
    BRA .store_x
  .x_east
    CLC : ADC.b #!Beast_SlamRebound
    CMP.b #$70 : BCC .store_x
      LDA.b #$70
  .store_x
  STA.w SprX, X
  .rebound_y
  LDA.w SprY, X : CMP.b #$84 : BEQ .clamp : BCC .y_south
    SEC : SBC.b #!Beast_SlamRebound
    CMP.b #$84 : BCS .store_y
      LDA.b #$84
    BRA .store_y
  .y_south
    CLC : ADC.b #!Beast_SlamRebound
    CMP.b #$84 : BCC .store_y
      LDA.b #$84
  .store_y
  STA.w SprY, X
  .clamp
  JMP Beast_ClampSafeArena
}

; Spawn 4 diagonal dark-magic embers (GanonBall action 1 shards, using preserved
; tiles $6A/$6C) on Phase 2/3 bull-charge wall slam. Keeps X.
Beast_SpawnSlamSparks:
{
  LDA.b #$03 : STA.b $0D
  .next
    LDA.b #$30 : JSR GanonBall_AllocShard : BCC .done
    PHX
    LDX.b $0D
    LDA.w .sx, X : STA.w SprXSpeed, Y
    LDA.w .sy, X : STA.w SprYSpeed, Y
    PLX
    DEC.b $0D : BPL .next
  .done
  RTS

  .sx : db $14, $EC, $14, $EC
  .sy : db $14, $14, $EC, $EC
}

; Spawn 2 flanking bats (using Ganondorf's preserved $6E/$80/$82 bat cells)
; during Phase 3 Cloak-Warp Ambush. Keeps X.
Beast_SpawnBatPair:
{
  LDA.b #$00 : JSR Ganondorf_SpawnAngledBat
  LDA.b #$01 : JSR Ganondorf_SpawnAngledBat
  RTS
}

; 13: slumped, kneeling exposed core (dazed_slump), no contact damage.
Beast_Dazed:
{
  LDA.b #!BeastFrame_dazed_slump : STA.w SprFrame, X
  JSR Beast_TryCoreHit : BCS .exit
  LDA.w SprTimerA, X : BNE .exit
    LDA.b #!Beast_RecoverDazed : STA.w SprTimerD, X
    JSR Beast_GotoStalk
  .exit
  RTS
}

; 14: flinch recoil after a core hit (hit_recoil -> idle). Invulnerable, no contact damage.
Beast_Hit:
{
  LDA.w SprTimerA, X : CMP.b #$0C : BCC .settle_hit
    LDA.b #!BeastFrame_hit_recoil : BRA .set_hit_frame
  .settle_hit
    LDA.b #!BeastFrame_idle
  .set_hit_frame
  STA.w SprFrame, X
  LDA.w SprTimerA, X : BNE .wait
    LDA.b #!Beast_RecoverHit : STA.w SprTimerD, X
    JSR Beast_GotoStalk
  .wait
  RTS
}

; 15: death scene, thrashing hit_recoil/roar with explosion climax + victory chime.
Beast_Dead:
{
  LDA.b $1A : AND.b #$08 : BNE .dead_roar
    LDA.b #!BeastFrame_hit_recoil : BRA .set_dead_frame
  .dead_roar
    LDA.b #!BeastFrame_roar
  .set_dead_frame
  STA.w SprFrame, X
  LDA.w SprTimerA, X : BNE .run
    JSR Ganondorf_StopQuake
    LDA.b #$0C : STA.w $012E ; final boss explosion SFX
    LDA.b #$1B : STA.w $012F ; victory / shutter-unlock chime
    STZ.w BossReinject
    JSR Ganondorf_RestoreObjPal6
    LDA.b #$02 : STA.l GanondorfFight
if !DISABLE_OVERWORLD == 0
    LDA.b #$00 : STA.l FinaleContinueCheckpoint
endif
    STZ.w SprState, X
    RTS
  .run
  CMP.b #$90 : BEQ .boom
  CMP.b #$68 : BEQ .boom
  CMP.b #$40 : BNE .no_boom
  .boom
    LDA.b #$0C : STA.w $012E
  .no_boom
  LDA.w SprTimerA, X : CMP.b #$30 : BCC .quiet
  JSR Ganondorf_Quake
  LDA.w SprTimerA, X : CMP.b #$A9 : BCC .to_black
    LDA.b #$00 : JSR Ganondorf_DeathPal
    RTS
  .to_black
  LDA.b $1A : AND.b #$01 : BNE .exit
    LDA.b #$01 : JSR Ganondorf_DeathPal
  .exit
  RTS
  .quiet
  JSR Ganondorf_StopQuake
  RTS
}

Beast_GotoStalk:
{
  LDA.b #!Beast_ActStalk : STA.w SprAction, X
  STZ.w SprMiscB, X
  STZ.w SprGfx, X
  LDA.w SprMiscA, X : AND.b #$BF : STA.w SprMiscA, X ; clear warp/double-sweep flag
  ; Phase 3: alternate between heavy stomping march and Cloak-Warp Ambush!
  JSR Beast_GetPhase
  CPY.b #$02 : BNE .normal_march
  LDA.w SprSubtype, X : BNE .normal_march ; don't cloak-warp mid-malice-warning
  LDA.w SprTimerD, X : CMP.b #!Beast_RecoverHit : BEQ .normal_march ; never warp right out of hit-flinch
    LDA.w SprMiscA, X : EOR.b #$20 : STA.w SprMiscA, X
    AND.b #$20 : BEQ .normal_march
      LDA.w SprMiscA, X : ORA.b #$40 : STA.w SprMiscA, X
      LDA.b #!Beast_WarpTime : STA.w SprTimerD, X
      LDA.b #!BeastFrame_cloak : STA.w SprFrame, X
      LDA.b #$29 : JSL SpriteSFX_QueueSFX3WithPan
      RTS
  .normal_march
  JSL GetRandomInt : AND.b #$3F : CLC : ADC.b #!Beast_StalkMin
  CMP.b #!Beast_StalkMax : BCC .store
    LDA.b #!Beast_StalkMax
  .store
  STA.w SprTimerA, X
  LDA.b #!BeastFrame_walk_l : STA.w SprFrame, X
  RTS
}

; Carry set = a core hit landed (state already changed).
Beast_TryCoreHit:
{
  LDA.l $7EF359 : CMP.b #$02 : BCC .no_early
  LDA.w $0301 : BNE .no_early
  LDA.w SprGfxProps, X : AND.b #$BF : STA.w SprGfxProps, X
  JSL Sprite_CheckDamageFromPlayer
  PHP
  LDA.w SprGfxProps, X : ORA.b #$40 : STA.w SprGfxProps, X
  LDA.b #$FF : STA.w SprHealth, X
  PLP
  BCC .no_early
  ; Guard: while a malice job (words or warning) is running, ward off the
  ; strike with an unmistakable metallic clink instead of a silent whiff,
  ; so a new floor stage can never stack on top of the previous one.
  LDA.w SprSubtype, X : BEQ .real_hit
    LDA.b #$05 : JSL SpriteSFX_QueueSFX2WithPan ; metallic ward clink
    LDA.b #$08 : STA.w SprRecoil, X             ; brief rate-limit so 1 swing = 1 clink
  .no_early
    CLC
    RTS
  .real_hit
  STZ.w SprMiscB, X ; trident snaps back to the hand
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  LDA.w SprMiscA, X : AND.b #$BF : STA.w SprMiscA, X ; cancel pending double-sweep
  LDA.b #$06 : STA.w SprTimerE, X                    ; visceral impact micro-quake
  LDA.b #$0C : JSL SpriteSFX_QueueSFX2WithPan        ; heavy boss core-hit impact
  DEC.w SprMiscF, X : BEQ .kill
    LDA.b #!Beast_ActHit : STA.w SprAction, X
    LDA.b #!Beast_HitTime : STA.w SprTimerA, X
    LDA.w SprMiscF, X
    CMP.b #!Beast_CoreHits-2 : BNE .not_stage1
      LDA.b #$02 : JSR Malice_Start
      BRA .hit_done
    .not_stage1
    CMP.b #!Beast_CoreHits-4 : BNE .hit_done
      LDA.b #$03 : JSR Malice_Start
    .hit_done
    SEC
    RTS
  .kill
  ; Disarm in the frame the beast enters state 15, before the death scene.
  JSR Malice_DisarmAll
  JSL Sprite_KillFriends
  LDA.b #!Beast_ActDead : STA.w SprAction, X
  LDA.b #!Beast_DeadTime : STA.w SprTimerA, X
  LDA.b #$35 : STA.w $012E
  SEC
  RTS
  .no
  CLC
  RTS
}

; =========================================================
; Trident (drawn by the beast in OAM entries 12-13; damage reuses the beast slot).

Beast_TridentMove:
{
  LDA.w SprMiscB, X : CMP.b #$01 : BNE .not_out
    LDA.w SprMiscC, X : CLC : ADC.w SprMiscE, X : STA.w SprMiscC, X
    LDA.w SprMiscD, X : CLC : ADC.w SprMiscG, X : STA.w SprMiscD, X
    LDA.w SprTimerC, X : BEQ .turn
    LDA.w SprMiscC, X : CMP.b #$18 : BCC .turn
    CMP.b #$E9 : BCS .turn
    LDA.w SprMiscD, X : CMP.b #$28 : BCC .turn
    CMP.b #$E9 : BCS .turn
    RTS
    .turn
    LDA.b #$03 : STA.w SprMiscB, X ; brief apex hover-spin telegraph before recall
    LDA.b #!Beast_TridentApex : STA.w SprTimerC, X
    LDA.b #$29 : JSL SpriteSFX_QueueSFX3WithPan
    RTS
  .not_out
  CMP.b #$03 : BNE .returning
    LDA.w SprTimerC, X : BNE .done
      LDA.b #$02 : STA.w SprMiscB, X
      LDA.b #$29 : JSL SpriteSFX_QueueSFX3WithPan ; recall snap cue
    RTS
  .returning
  CMP.b #$02 : BNE .done
  ; Phase-scaled boomerang recall speed: 4 px/frame (P1), 5 px/frame (P2/P3).
  LDA.b #!Beast_TridentBackP1 : STA.b $02
  JSR Beast_GetPhase
  CPY.b #$00 : BEQ .step_ready
    LDA.b #!Beast_TridentBackP2 : STA.b $02
  .step_ready
  LDA.w SprX, X : CLC : ADC.b #!Beast_HandX : STA.b $00
  LDA.w SprY, X : CLC : ADC.b #!Beast_HandY : STA.b $01
  LDA.w SprMiscC, X : JSR .step : STA.w SprMiscC, X
  LDA.b $01 : STA.b $00
  LDA.w SprMiscD, X : JSR .step : STA.w SprMiscD, X
  CMP.b $01 : BNE .done
  LDA.w SprMiscC, X : PHA
  LDA.w SprX, X : CLC : ADC.b #!Beast_HandX : STA.b $00
  PLA : CMP.b $00 : BNE .done
    STZ.w SprMiscB, X ; caught
  .done
  RTS

  ; A = position, $00 = target, $02 = step speed. Unsigned step toward target.
  .step
  CMP.b $00 : BEQ ..done : BCC ..up
    SEC : SBC.b $02 : BCC ..snap
    CMP.b $00 : BCS ..done
    ..snap
    LDA.b $00
    ..done
    RTS
  ..up
    CLC : ADC.b $02 : BCS ..snap
    CMP.b $00 : BCC ..done
    LDA.b $00
    RTS
}

; Contact damage from the flying trident: borrow the beast slot's position and
; the smallest hitbox for one Sprite_CheckDamageToPlayer call.
Beast_TridentDamage:
{
  LDA.w SprMiscB, X : BEQ .done
  LDA.w SprX, X : PHA
  LDA.w SprY, X : PHA
  LDA.w SprHitbox, X : PHA
  LDA.w SprMiscC, X : STA.w SprX, X
  LDA.w SprMiscD, X : STA.w SprY, X
  LDA.w SprHitbox, X : AND.b #$E0 : STA.w SprHitbox, X
  JSL Sprite_CheckDamageToPlayer
  PLA : STA.w SprHitbox, X
  PLA : STA.w SprY, X
  PLA : STA.w SprX, X
  .done
  RTS
}

; =========================================================
; Draw. Enter blinks in, Cloak-Warp shimmers with arrival glint, core hit
; flickers, death flickers out. Stride frames lift -2px for weighty stomp bob.
Beast_Draw:
{
  LDA.w SprAction, X
  CMP.b #!Beast_ActEnter : BNE .not_enter
    ; While NMI VBlank streaming ($C0..$D7) is still copying ganon_beast.bin,
    ; show only the coalescing dark-magic orb (reserved tiles $6A/$6C) so no
    ; half-overwritten Human Ganondorf tiles ever appear.
    LDA.w BossReinject : CMP.b #$C0 : BCC .enter_ready
      JSL Sprite_PrepOamCoord
      JSR Beast_DrawWarpGlint
      JMP Beast_DrawSafeRing
    .enter_ready
    LDA.w SprTimerA, X : CMP.b #!Beast_EnterTime-!Beast_EnterBlink : BCC .draw
    BRA .blink
  .not_enter
  CMP.b #!Beast_ActStalk : BNE .not_stalk
    LDA.w SprMiscA, X : AND.b #$40 : BEQ .draw
    ; Cloak-Warp Ambush: during final grounded poise beat (< $10), draw solid idle!
    LDA.w SprTimerD, X : CMP.b #!Beast_WarpArrive : BCC .draw
    ; Vanish / materialize shimmer: draw dark coalescing orb, flicker body cleanly.
    JSL Sprite_PrepOamCoord
    JSR Beast_DrawWarpGlint
    ; Hide body briefly right at the relocation beat ($2C..$3C around $34), flicker edges.
    LDA.w SprTimerD, X : CMP.b #$2C : BCC .warp_flicker
    CMP.b #$3C : BCC .skip_early
    .warp_flicker
    LDA.b $1A : AND.b #$02 : BEQ .skip_early
    BRA .draw_ready
    .skip_early
    JMP Beast_DrawSafeRing
  .not_stalk
  ; Beast_Hit stays solidly visible (recoil shake + palette flash, no full-body blink-out!)
  CMP.b #!Beast_ActDead : BNE .draw
    LDA.w SprTimerA, X : CMP.b #$30 : BCS .draw
  .blink
  LDA.b $1A : AND.b #$02 : BEQ .skip_early
  .draw
  JSL Sprite_PrepOamCoord
  .draw_ready
  ; Shifted palette XOR mask (bits 3..1 only; never corrupts nametable bit 0).
  LDA.w SprFlash, X : ASL A : AND.b #$0E : STA.b $0F
  LDA.w SprAction, X : CMP.b #!Beast_ActHit : BNE .flash_ready
  LDA.w SprTimerA, X : CMP.b #$10 : BCC .flash_ready
    LDA.b $1A : ASL A : AND.b #$0E : STA.b $0F
  .flash_ready
  REP #$20
  LDA.b $00 : STA.b $04
  LDA.b $02 : STA.b $0A
  SEP #$20
  ; Weighty stomp lift: raise body -2px during lifted-hoof stride frames so
  ; Ganon visibly heaves upward on each step and plants solidly onto idle!
  LDA.w SprFrame, X
  CMP.b #!BeastFrame_walk_l : BEQ .stomp_lift
  CMP.b #!BeastFrame_walk_r : BNE .no_lift
  .stomp_lift
    REP #$20
    LDA.b $0A : SEC : SBC.w #$0002 : STA.b $0A
    SEP #$20
  .no_lift
  ; Subtle breathing heave (+1px Y) on Dazed / Roar / grounded idle stance.
  LDA.w SprAction, X
  CMP.b #!Beast_ActDazed : BEQ .breathe_bob
  CMP.b #!Beast_ActRoar : BNE .chk_hit_shake
  LDA.w SprMiscA, X : BMI .chk_hit_shake ; charging gallops instead of breathing
  .breathe_bob
    LDA.b $1A : AND.b #$10 : BEQ .chk_hit_shake
      REP #$20
      INC.b $0A
      SEP #$20
  .chk_hit_shake
  ; Decaying horizontal recoil shudder during Beast_Hit flinch!
  LDA.w SprAction, X : CMP.b #!Beast_ActHit : BNE .no_shake
  LDA.w SprTimerA, X : CMP.b #$0C : BCC .no_shake
    LDA.b $1A : AND.b #$04 : BEQ .shake_right
      REP #$20 : DEC.b $04 : DEC.b $04 : SEP #$20
      BRA .no_shake
    .shake_right
      REP #$20 : INC.b $04 : INC.b $04 : SEP #$20
  .no_shake
  STZ.b $0C : STZ.b $0D
  LDA.w SprFrame, X : JSR Beast_DrawPieces
  ; Telegraph / status glint in OAM entry 14: raised-prong glint during Throw,
  ; or orbiting stun sparkle around the slumped head during Dazed!
  LDA.w SprAction, X
  CMP.b #!Beast_ActThrow : BNE .check_dazed_glint
    JSR Beast_DrawWindupGlint
    BRA .check_trident
  .check_dazed_glint
  CMP.b #!Beast_ActDazed : BNE .check_trident
    JSR Beast_DrawDazedGlint
  .check_trident
  ; The held trident is part of the trident_up pose; only a flying one is drawn here.
  LDA.w SprMiscB, X : BEQ .shadow
  LDA.w SprAction, X : CMP.b #!Beast_ActDead : BEQ .shadow
    JSR Beast_DrawTrident
  .shadow
  JSL Sprite_DrawShadow
  .skip
  JMP Beast_DrawSafeRing
}

; =========================================================
; Farore's Safe-Center Glow Ring (Phase 2/3 malice phases).
; Renders 4 subtle pulsing 8x8 emerald/gold sparkles (Pal 5, low priority
; behind Link, Page 0 vanilla sparkle tiles $83/$C7/$80/$B7) at the four
; inner corners of the active safe center inside Malice Stage 1 / 2.
; Allocates 4 dedicated OAM entries from Region B (below Link) and enforces
; strict OAM low-table bounds ($0800..$09F0 -> last entry <= $09FC).
; Keeps X.
Beast_DrawSafeRing:
{
  LDA.w SprAction, X
  CMP.b #!Beast_ActEnter : BEQ .early_done
  CMP.b #!Beast_ActDead : BEQ .early_done
  JSR Beast_GetPhase
  CPY.b #$00 : BEQ .early_done ; off in Phase 1 (no inner malice bands)

  ; Y = 1 (Phase 2 / Stage 1) -> offset 0; Y = 2 (Phase 3 / Stage 2) -> offset 4.
  DEY : TYA : ASL A : ASL A : STA.b $0C

  LDA.b #$10 : JSL OAM_AllocateFromRegionB
  REP #$20
  LDA.b $90
  CMP.w #$0800 : BCC .oob
  CMP.w #$09F1 : BCS .oob ; 4 entries (16B) must stay inside $0800..$09FF (<= $09FC)
  SEP #$20
  BRA .ready
  .oob
  SEP #$20
  .early_done
  RTS

  .ready
  ; Base twinkle phase = ($1A >> 3) & 3 (gentle 8-frame pulse cadence).
  LDA.b $1A : LSR #3 : AND.b #$03 : STA.b $0D

  ; Quadrant high bytes from the beast's room position.
  LDA.w SprXH, X : STA.b $05
  LDA.w SprYH, X : STA.b $0B

  PHX
  LDY.b #$00 ; OAM byte offset (0, 4, 8, 12)
  LDX.b #$00 ; corner index (0..3)
  .corner
    PHX
    TXA : CLC : ADC.b $0C : TAX
    LDA.w .corner_x, X : STA.b $04
    LDA.w .corner_y, X : STA.b $0A
    REP #$20
    LDA.b $04 : SEC : SBC.b $E2 : STA.b $06 ; 16-bit screen X
    LDA.b $0A : SEC : SBC.b $E8 : STA.b $08 ; 16-bit screen Y
    LDA.b $06 : CLC : ADC.w #$0008 : CMP.w #$0108 : BCS .off
    LDA.b $08 : CLC : ADC.w #$0008 : CMP.w #$00F0 : BCS .off
    SEP #$20
    LDA.b $06 : STA.b ($90), Y : INY
    LDA.b $08 : STA.b ($90), Y : INY
    LDA $01, S ; corner index (0..3)
    CLC : ADC.b $0D : AND.b #$03 : TAX
    LDA.w .sparkle_chr, X : STA.b ($90), Y : INY
    LDA.b #$1A : STA.b ($90), Y ; Pal 5 emerald/gold ($0A), low prio ($10), Page 0
    PHY
    TYA : LSR #2 : TAY
    LDA.b $07 : AND.b #$01 : STA.b ($92), Y ; small 8x8 tile (bit 1 = 0), X8 bit 0
    PLY : INY
    BRA .next
    .off
    SEP #$20
    INY
    LDA.b #$F0 : STA.b ($90), Y ; hide off-screen corner cleanly
    INY : INY : INY
    .next
    PLX
    INX : CPX.b #$04 : BCC .corner
  PLX
  RTS

  ; Inner safe-center sanctuary corners (low bytes; high bytes from SprXH/SprYH):
  ;   Phase 2 (Malice Stage 1 safe box $138..$1C7 x $048..$0C7): $3A/$BE x $4A/$BE
  ;   Phase 3 (Malice Stage 2 safe box $148..$1B7 x $058..$0B7): $4A/$AE x $5A/$AE
  .corner_x
    db $3A, $BE, $3A, $BE ; Phase 2 TL, TR, BL, BR
    db $4A, $AE, $4A, $AE ; Phase 3 TL, TR, BL, BR
  .corner_y
    db $4A, $4A, $BE, $BE ; Phase 2 TL, TR, BL, BR
    db $5A, $5A, $AE, $AE ; Phase 3 TL, TR, BL, BR
  .sparkle_chr
    db $83, $C7, $80, $B7 ; vanilla Page 0 8x8 sparkle frames (GarnishSparkle)
}

; Crisp 8x8 metallic sparkle glint at the raised trident tip during Beast_Throw's
; 12f lock-in aim hold (OAM entry 14, vanilla Page-0 sparkle, never a volley orb!).
Beast_DrawWindupGlint:
{
  LDA.w SprTimerA, X : CMP.b #!Beast_ThrowLock+1 : BCS .done
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0014 : STA.b $06
  LDA.b $02 : SEC : SBC.w #$002A : STA.b $08
  SEP #$20
  JMP Beast_WriteSparkleOam
  .done
  RTS
}

; Crisp 8x8 orbiting stun star high above Beast's slumped crown during Beast_Dazed
; (OAM entry 14, vanilla Page-0 sparkle $83/$C7/$80/$B7, Pal 5, small size bit 0).
Beast_DrawDazedGlint:
{
  LDA.b $1A : LSR #2 : AND.b #$07 : ASL A : TAY
  REP #$20
  LDA.b $00 : CLC : ADC.w .ox, Y : STA.b $06
  LDA.b $02 : CLC : ADC.w .oy, Y : STA.b $08
  SEP #$20
  JMP Beast_WriteSparkleOam

  ; 8-point elliptical halo high above slumped crown (center +$04, -$28).
  .ox : dw $0012, $000E, $0004, $FFFA, $FFF6, $FFFA, $0004, $000E
  .oy : dw $FFD8, $FFDC, $FFDE, $FFDC, $FFD8, $FFD4, $FFD2, $FFD4
}

; In: $06/$08 = 16-bit screen X/Y. Draws one crisp 8x8 vanilla Page-0 sparkle
; (Pal 5, priority 2) in OAM entry 14.
Beast_WriteSparkleOam:
{
  REP #$20
  LDA.b $06 : CLC : ADC.w #$0008 : CMP.w #$0108 : BCS .off
  LDA.b $08 : CLC : ADC.w #$0008 : CMP.w #$00F0 : BCS .off
  SEP #$20
  LDY.b #(!Beast_GlintEntry*4)
  LDA.b $06 : STA.b ($90), Y : INY
  LDA.b $08 : STA.b ($90), Y : INY
  PHX
  LDA.b $1A : LSR #2 : AND.b #$03 : TAX
  LDA.w .chr, X
  PLX
  STA.b ($90), Y : INY
  LDA.b #$2A : STA.b ($90), Y ; Pal 5 ($0A), priority 2 ($20), Page 0
  LDY.b #!Beast_GlintEntry
  LDA.b $07 : AND.b #$01 : STA.b ($92), Y ; 8x8 small tile (bit 1 = 0), X8 bit 0
  RTS
  .off
  SEP #$20
  RTS

  .chr : db $83, $C7, $80, $B7
}

; Pulsing shimmer orb at Ganon Beast's warp vanish/materialize center (OAM entry 14).
Beast_DrawWarpGlint:
{
  REP #$20
  LDA.b $00 : STA.b $06
  LDA.b $02 : SEC : SBC.w #$0010 : STA.b $08
  SEP #$20
  JMP Beast_WriteGlintOam
}

; In: $06/$08 = 16-bit screen X/Y. Draws one 16x16 pulsing dark orb in OAM entry 14.
Beast_WriteGlintOam:
{
  REP #$20
  LDA.b $06 : CLC : ADC.w #$0010 : CMP.w #$0110 : BCS .off
  LDA.b $08 : CLC : ADC.w #$0010 : CMP.w #$0100 : BCS .off
  SEP #$20
  LDY.b #(!Beast_GlintEntry*4)
  LDA.b $06 : STA.b ($90), Y : INY
  LDA.b $08 : STA.b ($90), Y : INY
  LDA.b $1A : AND.b #$04 : BEQ .orb_a
    LDA.b #$6C : BRA .orb_chr
  .orb_a
    LDA.b #$6A
  .orb_chr
  STA.b ($90), Y : INY
  LDA.b #$2D : STA.b ($90), Y ; Pal 6, priority 2, Page 1
  LDY.b #!Beast_GlintEntry
  LDA.b $07 : AND.b #$01 : ORA.b #$02 : STA.b ($92), Y
  RTS
  .off
  SEP #$20
  RTS
}

; Writes one BeastFrames frame into consecutive OAM entries.
; In: A = frame, $0C = first OAM entry, $0D = flip bits ($40 h, $80 v; offsets
; mirror around the piece centre +8), $04-$05 / $0A-$0B = 16-bit screen origin,
; $0F = flash bits. Scratch $06-$09, $0E. Keeps X and $00-$03.
; Off-screen pieces are skipped; their entries keep the cleared Y = $F0.
Beast_DrawPieces:
{
  PHX
  TAX
  LDA.w BeastFrames_nbr_of_tiles, X : STA.b $0E
  LDA.w BeastFrames_start_index, X : TAX
  LDA.b $0C : ASL A : ASL A : TAY
  .piece
    PHX
    REP #$30
    TXA : AND.w #$00FF : ASL A : TAX
    LDA.w BeastFrames_x_offsets, X : STA.b $06
    LDA.w BeastFrames_y_offsets, X : STA.b $08
    SEP #$30
    BIT.b $0D : BVC .no_h
      REP #$20 : LDA.b $06 : EOR.w #$FFFF : INC A : STA.b $06 : SEP #$20
    .no_h
    BIT.b $0D : BPL .no_v
      REP #$20 : LDA.b $08 : EOR.w #$FFFF : INC A : STA.b $08 : SEP #$20
    .no_v
    REP #$20
    LDA.b $04 : CLC : ADC.b $06 : STA.b $06
    LDA.b $0A : CLC : ADC.b $08 : STA.b $08
    LDA.b $06 : CLC : ADC.w #$0010 : CMP.w #$0110 : BCS .off
    LDA.b $08 : CLC : ADC.w #$0010 : CMP.w #$0100 : BCS .off
    SEP #$20
    PLX : PHX
    LDA.b $06 : STA.b ($90), Y : INY
    LDA.b $08 : STA.b ($90), Y : INY
    LDA.w BeastFrames_chr, X : STA.b ($90), Y : INY
    LDA.w BeastFrames_properties, X : EOR.b $0D : EOR.b $0F : STA.b ($90), Y
    PHY
    TYA : LSR A : LSR A : TAY
    LDA.b $07 : AND.b #$01 : ORA.w BeastFrames_sizes, X : STA.b ($92), Y
    PLY : INY
    BRA .next
    .off
    SEP #$20
    INY : INY : INY : INY
    .next
    PLX
    INX
    DEC.b $0E : BMI .done
    JMP .piece
  .done
  PLX
  RTS
}

; Flying boomerang trident in OAM entries 12-13. $00/$02 = beast screen position.
; Smooth 8-angle spin every 2 frames using trident_v, trident_d, trident_h + flips.
Beast_DrawTrident:
{
  STZ.b $05 : STZ.b $0B : STZ.b $0D
  LDA.w SprMiscC, X : STA.b $04
  LDA.w SprX, X : STA.b $0C
  REP #$20
  LDA.b $04 : SEC : SBC.b $0C : CLC : ADC.b $00 : STA.b $04
  SEP #$20
  LDA.w SprMiscD, X : STA.b $0A
  LDA.w SprY, X : STA.b $0C
  REP #$20
  LDA.b $0A : SEC : SBC.b $0C : CLC : ADC.b $02 : STA.b $0A
  SEP #$20
  LDA.b $1A
  LDY.w SprMiscB, X : CPY.b #$03 : BEQ .apex_spin ; double-speed spin while hovering at apex
    LSR A
  .apex_spin
  AND.b #$07 : TAY
  LDA.w .spin_flip, Y : STA.b $0D
  LDA.b #!Beast_TridentEntry : STA.b $0C
  LDA.w .spin_frame, Y
  JMP Beast_DrawPieces

  .spin_frame
    db !BeastFrame_trident_v, !BeastFrame_trident_d, !BeastFrame_trident_h, !BeastFrame_trident_d
    db !BeastFrame_trident_v, !BeastFrame_trident_d, !BeastFrame_trident_h, !BeastFrame_trident_d
  .spin_flip
    db $00, $00, $00, $80, $80, $C0, $40, $40
}

; =========================================================
; Malice floor writer. Runs every beast frame from Beast_Main.
;   writing: up to !Malice_CellsPerFrame cells per frame while the VRAM queue
;            ($1000) has room. R0 writes words and attributes together; stages
;            write words only.
;   warning: !Malice_WarnTime frames, colors 10-12 pulse, room quakes.
;   arm:     every cell of the stage gets tile type $0D in one frame.

; A = job (2 or 3).
Malice_Start:
{
  STA.w SprSubtype, X
  STZ.w SprCustom, X
  RTS
}

Malice_Run:
{
  LDA.w SprSubtype, X : BNE .active
    RTS
  .active
  BMI .warning
  JSR Malice_LoadJob
  STZ.b $0B                   ; cells written this frame
  LDA.b #!Malice_CellsPerFrame : STA.b $0C
  STZ.b $0D
  LDA.w SprSubtype, X : CMP.b #$01 : BNE .loop
    INC.b $0D                 ; R0: attributes with the words
  .loop
    LDA.w SprCustom, X : CMP.b $0A : BCS .band_done
    REP #$20
    LDA.w $1000 : CMP.w #!Malice_QueueMax+1
    SEP #$20
    BCS .flush
    LDA.w SprCustom, X : ASL A : TAY
    JSR Malice_WriteCell
    INC.w SprCustom, X
    INC.b $0B
    DEC.b $0C : BNE .loop
  .flush
  JSR .upload
  RTS

  .band_done
  JSR .upload
  LDA.w SprSubtype, X : CMP.b #$01 : BNE .stage
    STZ.w SprSubtype, X
    RTS
  .stage
  ORA.b #$80 : STA.w SprSubtype, X
  LDA.b #!Malice_WarnTime : STA.w SprTimerB, X
  LDA.b #$35 : STA.w $012E
  RTS

  .warning
  LDA.w SprTimerB, X : BEQ .arm
    JSR Ganondorf_Quake
    LDA.b $1A : AND.b #$08 : JSR Malice_SetColors
    RTS
  .arm
  LDA.w SprSubtype, X : AND.b #$7F
  JSR Malice_LoadJobA
  REP #$20 : LDA.w #!Malice_Attr : STA.b $0E : SEP #$20
  JSR Malice_SetBandAttr
  LDA.b #$00 : JSR Malice_SetColors
  JSR Ganondorf_StopQuake
  STZ.w SprSubtype, X
  RTS

  .upload
  LDA.b $0B : BEQ ..none
    LDA.b #$01 : STA.b $14
  ..none
  RTS
}

; Out: $04-$05 = band table pointer (bank $2A via DBR), $0A = cell count.
Malice_LoadJob:
{
  LDA.w SprSubtype, X : AND.b #$7F
}
Malice_LoadJobA:
{
  TAY
  LDA.w .count, Y : STA.b $0A
  TYA : ASL A : TAY
  REP #$20
  LDA.w .pointer, Y : STA.b $04
  SEP #$20
  RTS

  .count
  db 0
  db (Malice_BandR0_End-Malice_BandR0)/2
  db (Malice_BandS1_End-Malice_BandS1)/2
  db (Malice_BandS2_End-Malice_BandS2)/2
  .pointer
  dw Malice_BandR0, Malice_BandR0, Malice_BandS1, Malice_BandS2
}

; Y = byte index into the band table. $0D != 0: also write the attributes.
; Keeps X and Y.
Malice_WriteCell:
{
  PHX : PHY
  REP #$30
  LDA.b ($04), Y : STA.b $06
  LDX.w $1000
  LDA.w #!Malice_TL : STA.w $1006, X
  LDA.w #!Malice_BL : STA.w $100C, X
  LDA.w #!Malice_TR : STA.w $1012, X
  LDA.w #!Malice_BR : STA.w $1018, X
  LDX.b $06
  LDA.w #!Malice_TL : STA.l $7E2000, X
  LDA.w #!Malice_TR : STA.l $7E2002, X
  LDA.w #!Malice_BL : STA.l $7E2080, X
  LDA.w #!Malice_BR : STA.l $7E2082, X
  LDA.b $0D : AND.w #$00FF : BEQ .words_only
    TXA : LSR A : TAX
    LDA.w #!Malice_Attr
    STA.l $7F2000, X
    STA.l $7F2040, X
  .words_only
  JSR Beast_QueueTail
  SEP #$30
  PLY : PLX
  RTS
}

; $0E-$0F = attribute word, $04/$0A = band from Malice_LoadJobA. Keeps X.
Malice_SetBandAttr:
{
  PHX
  LDA.b $0A : STA.b $0C
  REP #$30
  LDY.w #$0000
  .cell
    LDA.b ($04), Y : LSR A : TAX
    LDA.b $0E
    STA.l $7F2000, X
    STA.l $7F2040, X
    INY : INY
    SEP #$20
    DEC.b $0C
    REP #$20
    BNE .cell
  SEP #$30
  PLX
  RTS
}

; Cancel any job and set every band cell to tile type $00 (no damage).
; Words stay; Malice_ClearLook hides them. Keeps X.
Malice_DisarmAll:
{
  STZ.w SprSubtype, X
  STZ.w SprCustom, X
  STZ.w SprTimerB, X
  REP #$20 : STZ.b $0E : SEP #$20
if !Beast_MaliceR0 == 1
  LDA.b #$01 : JSR Malice_LoadJobA : JSR Malice_SetBandAttr
endif
  LDA.b #$02 : JSR Malice_LoadJobA : JSR Malice_SetBandAttr
  LDA.b #$03 : JSR Malice_LoadJobA : JSR Malice_SetBandAttr
  JSR Malice_ClearLook
  JSR Ganondorf_StopQuake
  RTS
}

; Malice cells use the floor chars $0EC/$0ED/$0FC/$0FD with palette row 6
; instead of row 4; those chars draw with colours 10-12 only. Copying row 4
; colours 10-12 into row 6 makes every malice cell look like plain floor again,
; in one frame and with no tilemap writes. Row 6 has no other BG cells in room
; $00 once Kydreeok is gone. Keeps X.
!Malice_FloorColAddr = $7EC500+(4*$20)+(10*2)
Malice_ClearLook:
{
  REP #$20
  LDA.l !Malice_FloorColAddr   : STA.l !Malice_ColAddr   : STA.l !Malice_ColMirror
  LDA.l !Malice_FloorColAddr+2 : STA.l !Malice_ColAddr+2 : STA.l !Malice_ColMirror+2
  LDA.l !Malice_FloorColAddr+4 : STA.l !Malice_ColAddr+4 : STA.l !Malice_ColMirror+4
  SEP #$20
  LDA.b #$01 : STA.b $15
  RTS
}

; A = 0: steady malice colors; else the bright warning color. Keeps X.
Malice_SetColors:
{
  REP #$20
  AND.w #$00FF : BEQ .steady
    LDA.w #!Malice_ColPulse
    STA.l !Malice_ColAddr : STA.l !Malice_ColMirror
    STA.l !Malice_ColAddr+2 : STA.l !Malice_ColMirror+2
    STA.l !Malice_ColAddr+4 : STA.l !Malice_ColMirror+4
    BRA .done
  .steady
  LDA.w #!Malice_Col10 : STA.l !Malice_ColAddr : STA.l !Malice_ColMirror
  LDA.w #!Malice_Col11 : STA.l !Malice_ColAddr+2 : STA.l !Malice_ColMirror+2
  LDA.w #!Malice_Col12 : STA.l !Malice_ColAddr+4 : STA.l !Malice_ColMirror+4
  .done
  SEP #$20
  LDA.b #$01 : STA.b $15
  RTS
}

; Copies of floor_puzzle.asm replace_tile_continue / draw_one_corner (bank $2A
; cannot JSR into the dungeon bank). In: M=16 X=16, $06 = tilemap offset,
; tile words already at $1006/$100C/$1012/$1018 + $1000.
Beast_QueueTail:
{
  LDX.w $1000
  LDA.w #$0000 : JSR Beast_DrawCorner : STA.w $1002, X
  LDA.w #$0080 : JSR Beast_DrawCorner : STA.w $1008, X
  LDA.w #$0002 : JSR Beast_DrawCorner : STA.w $100E, X
  LDA.w #$0082 : JSR Beast_DrawCorner : STA.w $1014, X
  LDA.w #$0100
  STA.w $1004, X
  STA.w $100A, X
  STA.w $1010, X
  STA.w $1016, X
  LDA.w #$FFFF : STA.w $101A, X
  TXA : CLC : ADC.w #$0018 : STA.w $1000
  RTS
}

Beast_DrawCorner:
{
  CLC : ADC.b $06 : STA.b $0E
  AND.w #$0040
  LSR A : LSR A : LSR A : LSR A
  XBA : STA.b $08
  LDA.b $0E : AND.w #$303F : LSR A : ORA.b $08 : STA.b $08
  LDA.b $0E : AND.w #$0F80 : LSR A : LSR A : ORA.b $08
  XBA
  RTS
}

; Band tables: tilemap byte offsets (row*$40+col)*2 of each tile16's top-left
; tile8. Generated by abyss-finale02/beast/tools/bands.py from the
; MALICE_FLOOR_FACTS rectangles. Torch tiles (37,25) and (57,25) excluded.
Malice_BandR0:
  dw $02C6, $02CA, $02CE, $02D2, $02D6, $02DA, $02DE, $02E2
  dw $02E6, $02EA, $02EE, $02F2, $02F6, $03F6, $04F6, $05F6
  dw $06F6, $07F6, $08F6, $09F6, $0AF6, $0BF6, $0CF6, $0DF6
  dw $0DF2, $0DEE, $0DEA, $0DE6, $0DE2, $0DDE, $0DDA, $0DD6
  dw $0DD2, $0DCE, $0DCA, $0DC6, $0CC6, $0BC6, $0AC6, $09C6
  dw $08C6, $07C6, $06C6, $05C6, $04C6, $03C6
Malice_BandR0_End:
Malice_BandS1:
  dw $03CA, $03CE, $03D2, $03D6, $03DA, $03DE, $03E2, $03E6
  dw $03EA, $03EE, $03F2, $04F2, $05F2, $06F2, $07F2, $08F2
  dw $09F2, $0AF2, $0BF2, $0CEE, $0CEA, $0CE6, $0CE2, $0CDE
  dw $0CDA, $0CD6, $0CD2, $0CCE, $0BCA, $0ACA, $09CA, $08CA
  dw $07CA, $06CA, $05CA, $04CA
Malice_BandS1_End:
Malice_BandS2:
  dw $04CE, $04D2, $04D6, $04DA, $04DE, $04E2, $04E6, $04EA
  dw $04EE, $05EE, $06EE, $07EE, $08EE, $09EE, $0AEE, $0BEE
  dw $0BEA, $0BE6, $0BE2, $0BDE, $0BDA, $0BD6, $0BD2, $0BCE
  dw $0ACE, $09CE, $08CE, $07CE, $06CE, $05CE
Malice_BandS2_End:

BeastPalette:
  incbin ganon_beast.pal

BeastGraphics:
  incbin ganon_beast.bin
