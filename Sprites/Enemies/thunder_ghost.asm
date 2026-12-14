; =========================================================
; Sprite Properties
; =========================================================

!SPRID              = Sprite_ThunderGhost
!NbrTiles           = 07  ; 4 death poof + 3 body + 1 shadow (allocates 8 slots)
!Harmless           = 00  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 10  ; Number of Health the sprite have
!Damage             = 01  ; bump damage class 0-9 (Core/early_game_balance.asm): 01 = half heart
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 00  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 01 = small shadow, 00 = no shadow
!Shadow             = 00  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 00  ; Unused in this template (can be 0 to 7)
!Hitbox             = 09  ; 00 to 31, can be viewed in sprite draw tool
!Persist            = 00  ; 01 = your sprite continue to live offscreen
!Statis             = 00  ; 00 = is sprite is alive?, (kill all enemies room)
!CollisionLayer     = 00  ; 01 = will check both layer for collision
!CanFall            = 00  ; 01 sprite can fall in hole, 01 = can't fall
!DeflectArrow       = 00  ; 01 = deflect arrows
!WaterSprite        = 00  ; 01 = can only walk shallow water
!Blockable          = 00  ; 01 = can be blocked by link's shield?
!Prize              = 03  ; 00-15 = the prize pack the sprite will drop from
!Sound              = 00  ; 01 = Play different sound when taking damage
!Interaction        = 00  ; ?? No documentation
!Statue             = 00  ; 01 = Sprite is statue
!DeflectProjectiles = 00  ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 00  ; 01 = Impervious to arrows
!ImpervSwordHammer  = 00  ; 01 = Impervious to sword and hammer attacks
!Boss               = 00  ; 00 = normal sprite, 01 = sprite is a boss
!TG_HOURS_RAM    = $7EE000 ; TimeState.Hours
!TG_PALB_SPR5A  = $7EC4A0 ; Back buffer SP5 Low
!TG_PAL_SPR5A   = $7EC6A0 ; Active CGRAM buffer SP5 Low
!TG_PALETTE_AUX1 = $1BECC5 ; ZSCustomOverworld Palette_SpriteAux1 (uses LoadDayNightPaletteEffect)

%Set_Sprite_Properties(Sprite_ThunderGhost_Prep, Sprite_ThunderGhost_Long)

; =========================================================
; Bank $31 Entry & Cold/AI Routines (executed in FastROM Bank $B1)
; =========================================================

Sprite_ThunderGhost_Long:
{
  ; Execute hot kernel from Bank $B3 (FastROM mirror of Bank $33; $0000-$1FFF maps Low WRAM).
  JML Sprite_ThunderGhost_Fast|$800000
}

ThunderGhost_SyncDayNightPal:
{
  LDA.l WorkspaceNpc_Obj5PalTag : BNE .do_sync
  LDA.l HylianGuard_PalSynced : CMP.b #$FF : BNE .do_sync
  LDA.l !TG_HOURS_RAM : CMP.w SprMiscF, X : BEQ .done
.do_sync
  LDA.b #$00 : STA.l WorkspaceNpc_Obj5PalTag
  LDA.b #$FF : STA.l HylianGuard_PalSynced
  LDA.l !TG_HOURS_RAM : STA.w SprMiscF, X
  PHX : PHY : PHB
  PEA.w $1B1B : PLB : PLB
  JSL !TG_PALETTE_AUX1
  REP #$30
  LDX.w #$000C
-
    LDA.l !TG_PALB_SPR5A+2, X
    STA.l !TG_PAL_SPR5A+2, X
    DEX #2
    BPL -
  SEP #$30
  PLB : PLY : PLX
  INC.b $15
.done
  RTL
}

Sprite_ThunderGhost_Prep:
{
  PHB : PHK : PLB
  LDA.l Sword : BEQ +
    DEC A
  +
  TAY
  LDA.w .health, Y : STA.w SprHealth, X
  LDA.b #$08 : STA.w SprTimerB, X : STA.w SprTimerA, X
  ; First cast is staggered by slot so a group does not fire in the same frame.
  TXA : AND.b #$03 : ASL #5 : CLC : ADC.b #$30 : STA.w SprTimerC, X
  STZ.w SprTimerD, X
  TXA : AND.b #$01 : STA.w SprMiscC, X
  STZ.w SprMiscD, X
  STZ.w SprMiscE, X
  LDA.b #$FF : STA.w SprMiscF, X
  ; Row 602: cache the chr base of the slot holding sheet $B0 (room-constant).
  JSL Sprite_SheetB0_GetChrSlotOffset|$800000 : STA.w SprMiscB, X
  PLB
  RTL

  .health
    db $06, $0A, $10, $18
}

; =========================================================
; Ghost Body AI (Bank $B1, called with DBR = $B3 -> Low WRAM $0000-$1FFF; no local ROM reads)
; SprMiscC = orbit direction (flips after each cast)
; SprMiscD = charge countdown (cast telegraph), SprMiscE = hover bob phase
; SprTimerC = cast cooldown, SprTimerD = recovery after a cast
; =========================================================

Sprite_ThunderGhost_Move:
{
  ; Inline Sprite_Damage_Flash fast path (98% of frames SprDeath == 0).
  LDA.w SprDeath, X : BEQ .no_flash
    JSL Sprite_DamageFlash_Long
    BRA .flash_done
  .no_flash
    STZ.w SprFlash, X
  .flash_done

  ; Skip recoil subroutine on the ~98% non-recoiling frames.
  LDA.w SprRecoil, X : BEQ .not_recoiling
    JSL Sprite_CheckIfRecoiling
    LDA.w SprRecoil, X : BEQ .not_recoiling
      ; Knocked back: no steering and no contact damage. A hit breaks the cast.
      LDA.w SprMiscD, X : BNE .cancel_charge
      RTL
  .not_recoiling

  JSL ThunderGhost_IsNearPlayer|$800000 : BCS +
    JSL Sprite_PlayerCantPassThrough
  +

  ; Gentle hover bob cadence (8-step phase incremented every 4 frames)
  LDA.b $1A : AND.b #$03 : BNE .no_bob_step
    LDA.w SprMiscE, X : INC A : AND.b #$07 : STA.w SprMiscE, X
  .no_bob_step

  ; Charge: stand still facing Link for 40 frames, then release the fan.
  LDA.w SprMiscD, X : BEQ .not_charging
    ; Resolve a hit before the countdown can release the fan.
    JSR ThunderGhost_CheckDamageFromPlayer : BCC .charge_tick
    .cancel_charge
      STZ.w SprMiscD, X
      LDA.b #$30 : STA.w SprTimerC, X
      RTL
    .charge_tick
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    JSR ThunderGhost_FacePlayer
    DEC.w SprMiscD, X : BNE .contact_only
      JSR ThunderGhost_CountActiveBolts : BNE .defer_fan
        JSL GetRandomInt : AND.b #$1F : CLC : ADC.b #$60 : STA.w SprTimerC, X
        LDA.b #$18 : STA.w SprTimerD, X
        LDA.w SprMiscC, X : EOR.b #$01 : STA.w SprMiscC, X
        PHX
        LDA.b #$2B : JSL SpriteSFX_QueueSFX3WithPan ; SFX3.$2B electrocution
        PLX
        JSR SpawnLightningAttack
        BRA .contact_only
      .defer_fan
      ; Wait until active bolts clear so two ghosts alternate volleys (<=3 live bolts).
      LDA.b #$18 : STA.w SprMiscD, X
    .contact_only
    JSL ThunderGhost_CheckDamageToPlayer|$800000
    RTL

  .not_charging
  ; Recovery: hold still after the cast so Link has an opening.
  LDA.w SprTimerD, X : BEQ .not_recovering
    JMP .stop_and_damage
  .not_recovering

  ; Move and bounce off solid walls via FastROM Probe_CheckTileSolidity ($8DC26E)
  ; ONLY when crossing a 4px boundary (~25% of moving frames).
  ; Saves pre-move coords in $0C..$0F (preserved by Probe_CheckTileSolidity in UW & OW).
  LDA.w SprXSpeed, X : ORA.w SprYSpeed, X : BEQ .skip_move_coll
    LDA.w SprX, X : STA.b $0C : LDA.w SprXH, X : STA.b $0E
    LDA.w SprY, X : STA.b $0D : LDA.w SprYH, X : STA.b $0F
    JSL ThunderGhost_MoveXY|$800000
    ; Horizontal sensor (+14 right / +2 left, Y+13)
    LDA.w SprX, X : EOR.b $0C : AND.b #$FC : BEQ .check_y_wall
      LDA.b #$0E : LDY.w SprXSpeed, X : BPL + : LDA.b #$02 : +
      LDY.b #$0D : JSL ThunderGhost_ProbeOffset|$800000 : BCC .check_y_wall
        LDA.b $0C : STA.w SprX, X : LDA.b $0E : STA.w SprXH, X
        JSL Sprite_InvertSpeed_X|$800000
    .check_y_wall
    ; Vertical sensor (X+8, +20 down / +6 up)
    LDA.w SprY, X : EOR.b $0D : AND.b #$FC : BEQ .skip_move_coll
      LDY.b #$14 : LDA.w SprYSpeed, X : BPL + : LDY.b #$06 : +
      LDA.b #$08 : JSL ThunderGhost_ProbeOffset|$800000 : BCC .skip_move_coll
        LDA.b $0D : STA.w SprY, X : LDA.b $0F : STA.w SprYH, X
        JSL Sprite_InvertSpeed_Y|$800000
  .skip_move_coll

  ; Cooldown over and Link in range: start the charge (no random roll).
  LDA.w SprTimerC, X : BNE .cooldown_active
  JSR ThunderGhost_CountActiveBolts : BNE .cooldown_active
if defined("LENS_TRUESIGHT_API")
  JSL Lens_IsSpriteRevealed : BCS .cooldown_active
endif
    JSR ThunderGhost_DistToPlayer : CMP.b #$90 : BCS .cooldown_active
      LDA.b #$28 : STA.w SprMiscD, X
      PHX
      LDA.b #$2A : JSL SpriteSFX_QueueSFX3WithPan ; SFX3.$2A energy charge (SFX3.$27 is Song of Time)
      PLX
      JSR ThunderGhost_FacePlayer
    .stop_and_damage
      STZ.w SprXSpeed, X
      STZ.w SprYSpeed, X
      BRA .damage_only
  .cooldown_active

  LDA.w SprTimerA, X : BNE .Continue
    JSR ThunderGhost_FacePlayer
    LDA.b #$20 : STA.w SprTimerA, X
  .Continue

  ; Stagger 8-frame steering cadence by slot so two ghosts do not spike on the same frame.
  TXA : EOR.b $1A : AND.b #$07 : BNE .damage_only
    JSR ThunderGhost_DistToPlayer
    CMP.b #$60 : BCS .approach
    PHA
    LDA.b #$0C : JSL Sprite_ApplySpeedTowardsPlayer|$800000
    PLA : CMP.b #$2C : BCC .retreat
      ; Mid-range standoff ($2C..$5F): rotate approach vector 90 degrees to orbit
      LDA.w SprXSpeed, X : PHA
      LDA.w SprMiscC, X : AND.b #$01 : BNE .orbit_ccw
        LDA.w SprYSpeed, X : EOR.b #$FF : INC A : STA.w SprXSpeed, X
        PLA : STA.w SprYSpeed, X
        BRA .damage_only
      .orbit_ccw
        LDA.w SprYSpeed, X : STA.w SprXSpeed, X
        PLA : EOR.b #$FF : INC A : STA.w SprYSpeed, X
        BRA .damage_only
    .retreat
      JSL Sprite_InvertSpeed_XY|$800000
      BRA .damage_only
    .approach
      LDA.b #$10 : JSL Sprite_ApplySpeedTowardsPlayer|$800000

  .damage_only
  JSR ThunderGhost_CheckDamageFromPlayer
  JSL ThunderGhost_CheckDamageToPlayer|$800000
  RTL
}

; Exact fast-exit pre-guard for Sprite_CheckDamageFromPlayer ($06F2AA):
; When Player 2 is not joined ($7FF400 != $2B7C), skips slow Bank $06 + P2_ActionGate +
; FistBump2 dispatch on non-attack frames ($44 == #$80) and when Link is >64px away.
; Ancillae (arrows/bombs/rods/boomerang) check sprites independently in Bank $09.
ThunderGhost_CheckDamageFromPlayer:
{
  LDA.w SprDeath, X : BMI .miss
  LDA.b $EE : CMP.w SprFloor, X : BNE .miss
  LDA.l $7FF400 : CMP.b #$7C : BEQ .call
  LDA.b $44 : CMP.b #$80 : BEQ .miss
  LDA.b POSX : SEC : SBC.w SprX, X : CLC : ADC.b #$40 : CMP.b #$80 : BCS .miss
  LDA.b POSY : SEC : SBC.w SprY, X : CLC : ADC.b #$40 : CMP.b #$80 : BCS .miss
.call
  JSL Sprite_CheckDamageFromPlayer
  RTS
.miss
  CLC
  LDA.b #$00
  RTS
}

ThunderGhost_FacePlayer:
{
  JSL Sprite_IsToRightOfPlayer
  LDA.b #$02 : CPY.b #$01 : BNE + : DEC A : +
  STA.w SprAction, X
  RTS
}

; Count active ThunderGhost lightning bolts ($CD with SprAction >= 3) across slots 0..15.
; Only called when a ghost is ready to start or release a cast; preserves X, returns count in A.
ThunderGhost_CountActiveBolts:
{
  PHX
  LDY.b #$00
  LDX.b #$0F
.loop
  LDA.w SprState, X : CMP.b #$09 : BNE .next
  LDA.w SprType, X : CMP.b #Sprite_ThunderGhost : BNE .next
  LDA.w SprAction, X : CMP.b #$03 : BCC .next
    INY
.next
  DEX : BPL .loop
  PLX
  TYA
  RTS
}

; Three bolts: one aimed at Link, one rotated to each side (about 27 degrees).
; Computes Sprite_ApplySpeedTowardsPlayer ONCE on bolt 0 and reuses its (vx, vy)
; for bolts 1 & 2, eliminating ~17,500 mc of redundant atan2/trig on every cast.
SpawnLightningAttack:
{
  LDA.b #$00 : JSR ThunderGhost_SpawnBolt : BCS .done
  ; Y = bolt 0 slot; keep aimed (vx, vy) on stack across bolts 1 & 2.
  LDA.w SprXSpeed, Y : PHA
  LDA.w SprYSpeed, Y : PHA
  LDA.b #$01 : JSR ThunderGhost_SpawnBolt
  LDA.b #$02 : JSR ThunderGhost_SpawnBolt
  PLA : PLA
.done
  RTS
}

; A = fan slot (0 = aimed, 1 / 2 = rotated). X = ghost slot (preserved).
; When A != 0, caller has pushed vx (4,S on entry) and vy (3,S on entry).
; Returns Carry clear and Y = spawned bolt slot, or Carry set if sprite table full.
ThunderGhost_SpawnBolt:
{
  PHA
  LDA.b #Sprite_ThunderGhost
  JSL Sprite_SpawnDynamically : BPL .spawned
    PLA
    SEC
    RTS
  .spawned
  ; Y = bolt slot. Sprite_SpawnDynamically already copied SprFloor and reset timers/round/gfx.
  PLA : STA.w SprMiscA, Y
  JSL Sprite_SheetB0_GetChrSlotOffset|$800000 : STA.w SprMiscB, Y ; Row 602 chr-base cache
  LDA.w SprX, X : STA.w SprX, Y
  LDA.w SprXH, X : STA.w SprXH, Y
  LDA.w SprY, X : STA.w SprY, Y
  LDA.w SprYH, X : STA.w SprYH, Y
  LDA.b #$02 : STA.w SprHitbox, Y : STA.w SprNbrOAM, Y ; 3 tiles
  LDA.b #$40 : STA.w SprGfxProps, Y : STA.w SprHealth, Y : STA.w SprTimerA, Y ; lifetime 64f
  LDA.b #$56 : STA.w SprDefl, Y
  LDA.b #$01 : STA.w SprTileDie, Y
  LDA.b #$FF : STA.w SprBulletproof, Y
  LDA.b #$03 : STA.w SprBump, Y       ; class 3: 1 heart / half / quarter by mail
  ; Stagger post-grace wall probe by 1 frame per fan bolt ($0C, $0D, $0E) to avoid 3x probe spike.
  LDA.w SprMiscA, Y : CLC : ADC.b #$0C : STA.w SprTimerC, Y

  PHX
  TYX
  LDA.w SprMiscA, X : BNE .copy_and_rotate
    LDA.b #$20 : JSL Sprite_ApplySpeedTowardsPlayer|$800000
    BRA .aimed
  .copy_and_rotate
    ; Stack: 1,S = saved X; 2..3,S = RTS; 4,S = vy; 5,S = vx.
    LDA $05, S : STA.w SprXSpeed, X
    LDA $04, S : STA.w SprYSpeed, X
    LDA.w SprMiscA, X
    JSR ThunderBolt_RotateFan
  .aimed
  ; Frame 6 down-left, 7 down-right, 8 up-left, 9 up-right.
  LDY.b #$03
  LDA.b #$06
  BIT.w SprXSpeed, X : BMI .flying_left
    INC A : INY
  .flying_left
  BIT.w SprYSpeed, X : BPL .flying_down
    INC A : INC A
  .flying_down
  STA.w SprFrame, X
  TYA : STA.w SprAction, X : STA.w SprSubtype, X
  ; Mark bolt for immediate wall probe on the first frame after grace ends.
  LDA.b #$01 : STA.w SprMiscA, X
  TXY
  PLX
  CLC
  RTS
}

; Rotate the bolt's speed vector with whole-number math (X = bolt slot).
; A = 1: (x - y/2, y + x/2)    A = 2: (x + y/2, y - x/2)
; Input components are at most 32, so the sums stay inside a signed byte.
ThunderBolt_RotateFan:
{
  TAY
  LDA.w SprXSpeed, X : CMP.b #$80 : ROR A : STA.b $00   ; x / 2, sign kept
  LDA.w SprYSpeed, X : CMP.b #$80 : ROR A : STA.b $01   ; y / 2, sign kept
  DEY : BEQ .apply
    LDA.b $00 : EOR.b #$FF : INC A : STA.b $00
    LDA.b $01 : EOR.b #$FF : INC A : STA.b $01
  .apply
  LDA.w SprXSpeed, X : SEC : SBC.b $01 : STA.w SprXSpeed, X
  LDA.w SprYSpeed, X : CLC : ADC.b $00 : STA.w SprYSpeed, X
  RTS
}

; 16-bit clamped Manhattan distance: A = min($FF, |SprX16 - POSX16| + |SprY16 - POSY16|).
ThunderGhost_DistToPlayer:
{
  LDA.w SprXH, X : XBA : LDA.w SprX, X : REP #$20 : SEC : SBC.b POSX : JSR .abs16
  STA.b $00 : SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X : REP #$20 : SEC : SBC.b POSY : JSR .abs16
  CLC : ADC.b $00 : CMP.w #$0100 : BCC + : LDA.w #$00FF : +
  SEP #$20 : RTS
.abs16
  BPL + : EOR.w #$FFFF : INC A : + : RTS
}

; Returns Carry clear if Link is on same floor and within 32px X & Y; Carry set if far.
ThunderGhost_IsNearPlayer:
{
  LDA.b $EE : CMP.w SprFloor, X : BNE .far
  LDA.b POSX : SEC : SBC.w SprX, X : CLC : ADC.b #$20 : CMP.b #$40 : BCS .far
  LDA.b POSY : SEC : SBC.w SprY, X : CLC : ADC.b #$20 : CMP.b #$40
  RTL
.far
  SEC
  RTL
}

; Exact vanilla pre-check for Sprite_CheckDamageToPlayer ($06F145-$06F15B) + 32px AABB guard.
ThunderGhost_CheckDamageToPlayer:
{
  LDA.w $037B : BNE .skip
  TXA : EOR.b $1A : AND.b #$03 : ORA.w SprDeath, X : BNE .skip
  JSL ThunderGhost_IsNearPlayer|$800000 : BCS .skip
    JSL Sprite_CheckDamageToPlayer
.skip
  RTL
}

; Probe solidity at (SprX16 + A, SprY16 + Y) via FastROM Probe_CheckTileSolidity ($8DC26E).
; Preserves $0C..$0F (used by ghost wall-bounce restore) and X. Carry set = solid wall.
ThunderGhost_ProbeOffset:
{
  CLC : ADC.w SprX, X : STA.w $0FD8
  LDA.w SprXH, X : ADC.b #$00 : STA.w $0FD9
  TYA : CLC : ADC.w SprY, X : STA.w $0FDA
  LDA.w SprYH, X : ADC.b #$00 : STA.w $0FDB
  JSL Probe_CheckTileSolidity|$800000 : BCC .open
  LDA.w $0FA5 : CMP.b #$09 : BEQ .open
  SEC
  RTL
.open
  CLC
  RTL
}

; =========================================================
; Bank $33 Tail ($33FB60..$33FFFF, 1,184 B, strictly above SkyRoomTables assert <= $33FB50)
; FastROM Bank $B3 Hot Kernel: Dispatch, Bolts, PrepOam, Unrolled 16-bit OAM + Shadow, MoveXY
; =========================================================

pushpc
org $33FB60 ; @manifest-org-bank=$33

Sprite_ThunderGhost_Fast:
{
  PHB : PHK : PLB
  ; Fast-path lightning bolts (SprAction >= 3) straight out of ghost-body checks.
  LDA.w SprAction, X : CMP.b #$03 : BCS ThunderBolt_Fast
  ; While SpriteModule_Die ($0DD0 == 6) counts SprTimerA from $1F to $0A, keep drawing
  ; the body (skipping Day/Night sync and active AI since SprState != $09).
  LDA.w SprState, X : CMP.b #$06 : BNE .alive_path
    LDA.w SprTimerA, X : CMP.b #$0A : BCC .done
    JSR Sprite_ThunderGhost_Draw
    BRA .done
  .alive_path
  ; Outdoors Day/Night guard: restore area SpriteAux1 SP-5 if Wayward/Guard shifted it.
  LDA.b $1B : BNE .draw
    JSL ThunderGhost_SyncDayNightPal|$800000
  .draw
  JSR Sprite_ThunderGhost_Draw
  ; Inline Sprite_CheckActive (exact match to Core/sprite_functions.asm).
  LDA.w SprState, X : CMP.b #$09 : BNE .done
  LDA.w SprFreeze : ORA.b $11 : BNE .done
  LDA.w SprDefl, X : BMI .active
  LDA.w SprPause, X : BNE .done
  .active
    ; Actions 0/1/2 play 2-frame loops (0-1, 2-3, 4-5) every 16 frames (matches %PlayAnimation).
    LDY.w SprTimerB, X : BNE .anim_done
      LDA.w SprAction, X : ASL A : STA.b $00
      LDA.w SprFrame, X : EOR.b #$01 : AND.b #$01 : ORA.b $00
      STA.w SprFrame, X
      LDA.b #$10 : STA.w SprTimerB, X
    .anim_done
    JSL Sprite_ThunderGhost_Move|$800000
  .done
  PLB
  RTL
}

; Dedicated FastROM bolt path (SprAction >= 3): stays 100% inside Bank $B3.
ThunderBolt_Fast:
{
  JSR ThunderGhost_PrepOam : BCC .bolt_on_screen
    JMP .after_draw
  .bolt_on_screen
    ; Row 602: chr base of the slot that holds sheet $B0 (cached in SprMiscB at spawn/prep).
    LDA.w SprMiscB, X : STA.b $0A : STZ.b $0B
    ; Fast interior 16-bit unrolled bolt emit (frames 6..9, no shadow, hi-OAM always 0,0,2).
    ; Mask SprFlash to low 3 palette bits ($07); upper bits ($20/$30) hold dungeon priority!
    LDA.w SprFlash, X : AND.b #$07 : ORA.b $01 : ORA.b $03 : BNE .bolt_slow_draw
    LDA.b $00 : SEC : SBC.b #$10 : STA.b $04 : CMP.b #$D4 : BCS .bolt_slow_draw
    LDA.b $02 : SEC : SBC.b #$10 : STA.b $05 : CMP.b #$BC : BCS .bolt_slow_draw
      LDA.w SprFrame, X
      ASL A : STA.b $06 : ASL A : CLC : ADC.b $06
      PHX
      REP #$30
      AND.w #$00FF : TAX
      LDY.b $90
      LDA.b $04 : CLC : ADC.w ThunderGhost_EmitFrame_tile_xy+0, X : STA.w $0000, Y
      LDA.w ThunderGhost_EmitFrame_tile_cp+0, X : ORA.b $0A : STA.w $0002, Y
      LDA.b $04 : CLC : ADC.w ThunderGhost_EmitFrame_tile_xy+2, X : STA.w $0004, Y
      LDA.w ThunderGhost_EmitFrame_tile_cp+2, X : ORA.b $0A : STA.w $0006, Y
      LDA.b $04 : CLC : ADC.w ThunderGhost_EmitFrame_tile_xy+4, X : STA.w $0008, Y
      LDA.w ThunderGhost_EmitFrame_tile_cp+4, X : ORA.b $0A : STA.w $000A, Y
      LDY.b $92
      LDA.w #$0000 : STA.w $0000, Y
      SEP #$20
      LDA.b #$02 : STA.w $0002, Y
      SEP #$10
      PLX
      BRA .after_draw
  .bolt_slow_draw
    STZ.b $08
    LDA.w SprFlash, X : ASL A : AND.b #$0E : STA.b $09
    STZ.b $0E : STZ.b $0F
    JSR ThunderGhost_EmitFrame
  .after_draw
  LDA.w SprState, X : CMP.b #$09 : BNE .done
  LDA.w SprFreeze : ORA.b $11 : BNE .done
  LDA.w SprPause, X : BNE .done
  ; Inline stagger pre-check for CheckDamageToPlayer (skips 75% of frames without JSL).
  LDA.w $037B : BNE .skip_dmg
  TXA : EOR.b $1A : AND.b #$03 : ORA.w SprDeath, X : BNE .skip_dmg
    JSL ThunderGhost_IsNearPlayer|$800000 : BCS .skip_dmg
      JSL Sprite_CheckDamageToPlayer
  .skip_dmg
  LDA.w SprX, X : STA.b $00
  LDA.w SprY, X : STA.b $01
  JSL ThunderGhost_MoveXY|$800000
  LDA.w SprTimerA, X : BEQ .despawn
  LDA.w SprTimerC, X : BNE .done
  ; Probe immediately once grace ends (SprMiscA != 0), then only on 8x8 tile crossings.
  LDA.w SprMiscA, X : BNE .probe
  LDA.w SprX, X : EOR.b $00 : AND.b #$F8 : BNE .probe
  LDA.w SprY, X : EOR.b $01 : AND.b #$F8 : BEQ .done
.probe
  STZ.w SprMiscA, X
  LDA.b #$00 : TAY : JSL ThunderGhost_ProbeOffset|$800000 : BCC .done
.despawn
  STZ.w SprState, X
.done
  PLB
  RTL
}

; Fast unrolled fixed-point 4.4 movement for Y and X (no inner JSR/PHX/PLX overhead).
; Bit-exact with Sprite_MoveHoriz + Sprite_MoveVert.
ThunderGhost_MoveXY:
{
  LDA.w SprYSpeed, X : BEQ .do_x
    REP #$20
    AND.w #$00FF : ASL #4
    SEP #$20
    CLC : ADC.w SprYRound, X : STA.w SprYRound, X
    XBA
    BIT.b #$08 : BNE .y_neg
      ADC.w SprY, X : STA.w SprY, X
      BCC .do_x
      INC.w SprYH, X
      BRA .do_x
    .y_neg
      ORA.b #$F0
      ADC.w SprY, X : STA.w SprY, X
      BCS .do_x
      DEC.w SprYH, X
.do_x
  LDA.w SprXSpeed, X : BEQ .done
    REP #$20
    AND.w #$00FF : ASL #4
    SEP #$20
    CLC : ADC.w SprXRound, X : STA.w SprXRound, X
    XBA
    BIT.b #$08 : BNE .x_neg
      ADC.w SprX, X : STA.w SprX, X
      BCC .done
      INC.w SprXH, X
      RTL
    .x_neg
      ORA.b #$F0
      ADC.w SprX, X : STA.w SprX, X
      BCS .done
      DEC.w SprXH, X
.done
  RTL
}

; Fast inline on-screen Sprite_PrepOamCoord (~280 mc vs 1,133 mc vanilla).
; Falls back to unhooked vanilla $86E416 when off-screen, near edge, or SprHeight != 0.
ThunderGhost_PrepOam:
{
  STZ.w SprPause, X
  LDA.w SprHeight, X : BNE .slow
  REP #$20
  LDA.w $0FD8 : SEC : SBC.b $E2 : STA.b $00
  CMP.w #$0100 : BCS .slow_16
  LDA.w $0FDA : SEC : SBC.b $E8 : STA.b $02
  CMP.w #$00E0 : BCS .slow_16
  SEP #$20
  CLC
  RTS
.slow_16
  SEP #$20
.slow
  JSL Sprite_PrepOamCoord|$800000
  RTS
}

; Ghost body draw (SprAction < 3, SprState == $09 or $06).
Sprite_ThunderGhost_Draw:
{
  JSR ThunderGhost_PrepOam : BCC .on_screen
    RTS

.on_screen
  ; Save unbobbed screen Y low byte in $0D for inline shadow (SprState == $09).
  LDA.b $02 : STA.b $0D

  ; Exact vanilla $06F86C-$06F87D guard for Sprite_OAM_AllocateDeferToPlayer.
  LDA.w SprState, X : CMP.b #$06 : BEQ .dying_setup
    LDA.w SprFloor, X : CMP.b $EE : BNE .alloc_done
    LDA.b $22 : SEC : SBC.w SprX, X : CLC : ADC.b #$10 : CMP.b #$20 : BCS .alloc_done
      JSL Sprite_OAM_AllocateDeferToPlayer
    .alloc_done
    ; Inline shadow ($0E = $6C, $0F = ($0F50^$0B89)&$30|$08) for SprState == $09.
    LDA.b #$6C : STA.b $0E
    LDA.w SprProps, X : EOR.w SprFlash, X : AND.b #$30 : ORA.b #$08 : STA.b $0F
    LDA.w SprFlash, X : ASL A
    BRA .apply_flash
  .dying_setup
    ; SpriteModule_Die shifts $0E40,X from 7 -> 3; defer dying shadow to vanilla $86DC54.
    STZ.b $0E : STZ.b $0F
    LDA.w SprFlash, X
  .apply_flash
  STZ.b $08
  AND.b #$0E : STA.b $09

  ; Hover bob (-3..+1 px) on screen Y ($02/$03).
  LDA.w SprMiscE, X : AND.b #$07 : TAY
  LDA.w .bob_offsets, Y
  REP #$20
  AND.w #$00FF : CLC : ADC.b $02 : SEC : SBC.w #$0003 : STA.b $02
  SEP #$20

  ; Charge-up telegraph jitter/flicker: slow at first, fast in the last 16 frames.
  LDA.w SprMiscD, X : BEQ .no_flicker
    CMP.b #$10 : BCS .slow_flicker
      LDA.b $1A : AND.b #$02 : BRA .test_flicker
    .slow_flicker
      LDA.b $1A : AND.b #$04
    .test_flicker
    BEQ .no_flicker
      LDA.b $09 : EOR.b #$08 : STA.b $09
      LDA.b $00 : EOR.b #$01 : STA.b $00
  .no_flicker

  ; Save (possibly jittered) screen X low byte in $0C for inline shadow ($0C/$0D).
  LDA.b $00 : STA.b $0C
  JSR ThunderGhost_EmitFrame : BCC .done
    ; Slow shadow fallback (dying state or edge-clipped frame).
    LDA.w SprProps, X : EOR.w SprFlash, X : STA.b $05
    JSL Sprite_DrawShadow|$800000
.done
  CLC
  RTS

  ; +3 biased hover bob offsets (actual: 0, -1, -2, -3, -2, -1, 0, +1).
  .bob_offsets
  db 3, 2, 1, 0, 1, 2, 3, 4
}

; Shared 3-tile OAM emitter for both ghosts (frames 0..5) and bolts (frames 6..9).
; Inputs: $00/$01 = screen X, $02/$03 = screen Y, $08 = 0, $09 = flash EOR bits,
;         $0C/$0D = (shadow_x, unbobbed_y), $0E/$0F = ($6C, shadow_prop) or $0000.
; Returns Carry clear if inline shadow already emitted, Carry set if caller needs slow shadow.
ThunderGhost_EmitFrame:
{
  ; Row 602: tile_cp chr numbers are Slot-0 values of sheet $B0. $0A/$0B = chr base
  ; of the slot that holds $B0, cached per sprite in SprMiscB by Prep/SpawnBolt (a
  ; per-frame lookup blew the lag budget). All chr values are < $40, so ORA. The slow
  ; path moves it to $0B because it reuses $0A.
  LDA.w SprMiscB, X : STA.b $0A : STZ.b $0B
  LDA.w SprGfx, X : CLC : ADC.w SprFrame, X : CMP.b #$0A : BCC +
    LDA.b #$00
  +
  ; Frame offset = frame * 6 (0..54) into packed 16-bit .tile_xy / .tile_cp tables.
  ASL A : STA.b $06 : ASL A : CLC : ADC.b $06 : TAY

  ; Fast interior 16-bit unrolled path (~95% of frames):
  ; $00 in [$10..$E3] and $02 in [$10..$CB] => (x-16)+tile_x in [$08..$EF] (zero byte carry,
  ; x_hi=0) and (y-16)+tile_y in [$08..$D7] (zero Y clipping), shadow Y in [$19..$D8].
  LDA.b $01 : ORA.b $03 : BNE .slow_jmp
  LDA.b $00 : SEC : SBC.b #$10 : STA.b $04 : CMP.b #$D4 : BCS .slow_jmp
  LDA.b $02 : SEC : SBC.b #$10 : STA.b $05 : CMP.b #$BC : BCC .fast_draw
  .slow_jmp
  JMP .slow_draw
  .fast_draw
    PHX
    TYA
    REP #$30
    AND.w #$00FF : TAX
    LDY.b $90
    LDA.b $04 : CLC : ADC.w .tile_xy+0, X : STA.w $0000, Y
    LDA.w .tile_cp+0, X : ORA.b $0A : EOR.b $08 : STA.w $0002, Y
    LDA.b $04 : CLC : ADC.w .tile_xy+2, X : STA.w $0004, Y
    LDA.w .tile_cp+2, X : ORA.b $0A : EOR.b $08 : STA.w $0006, Y
    LDA.b $04 : CLC : ADC.w .tile_xy+4, X : STA.w $0008, Y
    LDA.w .tile_cp+4, X : ORA.b $0A : EOR.b $08 : STA.w $000A, Y
    LDA.b $0E : BEQ .no_fast_shadow
      ; Inline shadow at OAM slot 7 (+$1C, hi-OAM +7 = $02) while Y == $90.
      LDA.b $0C : CLC : ADC.w #$0A00 : STA.w $001C, Y
      LDA.b $0E : STA.w $001E, Y
    .no_fast_shadow
    LDY.b $92
    LDA.w #$0000 : STA.w $0000, Y : STA.w $0001, Y
    SEP #$20
    LDA.b #$02
    CPX.w #$000C : BCC .big1
      STA.w $0002, Y : BRA .hi_done
    .big1
      STA.w $0001, Y
    .hi_done
    LDX.b $0E : BEQ .ret_sec
      STA.w $0007, Y
      SEP #$10 : PLX : CLC : RTS
    .ret_sec
    SEP #$10 : PLX : SEC : RTS

.slow_draw
  LDA.b $0A : STA.b $0B
  PHX
  TYX
  LDA.b #$04 : CPY.b #$0C : BCS + : LDA.b #$02 : + : STA.b $0C
  TYA : CLC : ADC.b #$06 : STA.b $0A
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0010 : STA.b $04
  LDA.b $02 : SEC : SBC.w #$0010 : STA.b $02
  SEP #$20
  LDY.b #$00
.tile_loop
  LDA.w .tile_xy, X
  REP #$20
  AND.w #$00FF : CLC : ADC.b $04 : STA.b ($90), Y
  AND.w #$0100 : STA.b $06
  INY
  LDA.w .tile_xy+1, X
  AND.w #$00FF : CLC : ADC.b $02 : STA.b ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC .y_ok
    LDA.b #$F0 : STA.b ($90), Y
  .y_ok
  INY : LDA.w .tile_cp, X : ORA.b $0B : STA.b ($90), Y
  INY : LDA.w .tile_cp+1, X : EOR.b $09 : STA.b ($90), Y
  PHY : TYA : LSR #2 : TAY
  LSR.b $0C : LDA.b $07 : BCC + : ORA.b #$02 : + : STA.b ($92), Y
  PLY : INY : INX : INX
  CPX.b $0A : BNE .tile_loop
  PLX
  SEC
  RTS

  ; Packed +16 biased unsigned (tile_y<<8)|tile_x words in OAM emission order (+0, +4, +8).
  .tile_xy
  dw $0818, $1010, $0810 ; Frame 0 (front)
  dw $0810, $1010, $0818 ; Frame 1 (front flip)
  dw $0818, $0810, $1010 ; Frame 2 (left 0)
  dw $0818, $0810, $1010 ; Frame 3 (left 1)
  dw $0810, $0818, $1010 ; Frame 4 (right 0)
  dw $0810, $0818, $1010 ; Frame 5 (right 1)
  dw $180C, $1C14, $1010 ; Frame 6 (bolt DL)
  dw $181C, $1C14, $1010 ; Frame 7 (bolt DR)
  dw $100C, $0C14, $1010 ; Frame 8 (bolt UL)
  dw $101C, $0C14, $1010 ; Frame 9 (bolt UR)

  ; Packed (prop<<8)|chr words in exact OAM emission order (+0, +4, +8).
  .tile_cp
  dw $2B3B, $2B02, $2B3A ; Frame 0
  dw $6B3B, $6B02, $6B3A ; Frame 1
  dw $2B01, $2B00, $2B20 ; Frame 2
  dw $2B11, $2B10, $2B22 ; Frame 3
  dw $6B01, $6B00, $6B20 ; Frame 4
  dw $6B11, $6B10, $6B22 ; Frame 5
  dw $2B2B, $2B2A, $2B28 ; Frame 6
  dw $6B2B, $6B2A, $6B28 ; Frame 7
  dw $AB2B, $AB2A, $AB28 ; Frame 8
  dw $EB2B, $EB2A, $EB28 ; Frame 9
}

assert pc() <= $340000, "ThunderGhost FastROM kernel exceeded Bank $33 tail ($33FB60-$33FFFF)"
pullpc
