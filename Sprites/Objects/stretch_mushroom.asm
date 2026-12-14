; ==============================================================================
; Sprites/Objects/stretch_mushroom.asm — Minish Cap Stretch-Mushroom ($66)
; ==============================================================================
; Interactive 4-direction catapult mushroom ripped from Capcom's Minish Cap
; (Sonikku's Mushroom.png) in 4BPP NMI-streamed Slot 2 ($5800..$5BFF, CHR $80-$BF)
; with 0 B custom CGRAM DMA and ZERO OW Slot-1 contention!
;
; Subtypes (SprSubtype, X — all Overlord-safe, skipping $07/$0F):
;   $00 = Red/Orange (4-way free, rests Down): Hand-grab (A + pull) OR Gust Jar
;         inhale -> 3-4 tile chasm/water launch! Universal LW SP4 ($29).
;   $01 = Blue/Gold  (4-way free, rests Down): Heavy Gust Jar 3-stage stretch ->
;         5-6 tile chasm launch OR flings Bombs ($07) & Puffstools ($B1)!
;         Universal LW SP2 ($25).
;   $02/$03 = Anchored Facing Up    (Red / Blue): pulls Up, launches South
;   $04/$05 = Anchored Facing Left  (Red / Blue): pulls Left, launches East
;   $06/$08 = Anchored Facing Right (Red / Blue): pulls Right, launches West ($07 skipped)
;   $09/$0A = Anchored Facing Down  (Red / Blue): pulls Down, launches North
;   $0B     = Mushroom turnstile (D1 Grotto hub): Link pushes into it from an
;             arm and is carried 90 deg to the next arm. Clockwise while the
;             crystal-switch colour (PEGCOLOR) is 0 (red cap), counter-clockwise
;             while it is 1 (blue cap). Never stretches.
;
; Gust Jar read-only WRAM contract (Items/gust_jar.asm, NEVER modified):
;   !SmGustState = $0273 (1=inhale), !SmGustTier = $0276 (1..3),
;   !SmGustDir   = $0277 (0=U,2=D,4=L,6=R), !SmGustFlags = $027F (bit 0 = wind)
;
; Per-instance sprite RAM:
;   SprAction, X = 0=Idle, 1=GustStretch, 2=HandStretch, 3=RecoilWobble
;   SprMiscA,  X = Pull direction (0=Up, 1=Down, 2=Left, 3=Right)
;   SprMiscB,  X = Current stretch length in pixels (0..24 Red, 0..36 Blue)
;   SprMiscC,  X = Tier (0=Red/Orange LW SP4, 1=Blue/Gold LW SP2)
;   SprMiscD,  X = Anchor lock ($FF=4-way free, 0..3=locked pull direction)
;   SprMiscE,  X = Stretch SFX throttle counter
;   SprTimerA, X = Recoil wobble timer (Action 3)
;
; Bank placement:
;   - Entire module (code + NMI streamer + 2,048 B GFX): Bank $6F ($6FA900..$6FBFFF, 0 B in $2B/$2A/$32/$6D)
; ==============================================================================

!SPRID                      = Sprite_StretchMushroom
!STRETCH_MUSHROOM_NMI_UPLOAD = 1
!NbrTiles                   = 05  ; 6 OAM slots: 1 Cap (16x16) + 1 Root + up to 3 Stem (8x8) + spare
!Harmless                   = 01
!HVelocity                  = 00
!Health                     = 00
!Damage                     = 00
!DeathAnimation             = 01
!ImperviousAll              = 01
!SmallShadow                = 00
!Shadow                     = 00
!Palette                    = 04  ; Universal LW SP4 (Sub 0 Red) / LW SP2 (Sub 1 Blue)
!Hitbox                     = 00
!Persist                    = 01  ; Stay active across 2x2 rooms
!Statis                     = 01  ; Never blocks kill-all-enemies shutters
!CollisionLayer             = 00
!CanFall                    = 00
!DeflectArrow               = 00
!WaterSprite                = 00
!Blockable                  = 00
!Prize                      = 00
!Sound                      = 00
!Interaction                = 01  ; Rooted scenery object
!Statue                     = 00
!DeflectProjectiles         = 00
!ImperviousArrow            = 01
!ImpervSwordHammer          = 01
!Boss                       = 00

%Set_Sprite_Properties(Sprite_StretchMushroom_Prep, Sprite_StretchMushroom_Long)

; Read-only Gust Jar WRAM contract (Items/gust_jar.asm)
!SmGustState = $0273
!SmGustTier  = $0276
!SmGustDir   = $0277
!SmGustFlags = $027F

; ==============================================================================
; Entire Stretch-Mushroom module (code + NMI streamer + 2,048 B 4BPP GFX) lives
; in Bank $6F ($6FA900..$6FBFFF; moved from $68C000, now WallSel_SlotSrc) — 0 bytes in Bank $32/$30/$31/$2C/$2B!
; Hardware Constraint: Bank $6F (>=$40) does NOT mirror LowRAM/IO, so _Prep and
; _Long set DBR = $00 (`LDA #$00 : PHA : PLB`) for all LowRAM `.w` accesses and
; read local ROM tables via `.l` long addressing.
; ==============================================================================
pushpc
; After AbyssGbcEnm, before d4_living_water ($6FC000).
org $6FA900 ; @manifest-org-bank=$6F
StretchMushroom_BankStart:
StretchMushroom_CodeStart:

; ------------------------------------------------------------------------------
; Prep: decode subtype -> Tier (SprMiscC: 0=Red, 1=Blue) & Anchor (SprMiscD)
; ------------------------------------------------------------------------------
Sprite_StretchMushroom_Prep:
{
  PHB : LDA.b #$00 : PHA : PLB
  STZ.w SprAction, X
  STZ.w SprMiscB, X
  STZ.w SprMiscE, X
  STZ.w SprTimerA, X
  LDA.b #$01 : STA.w SprBulletproof, X
  LDA.w SprDefl, X : AND.b #$BF : STA.w SprDefl, X ; keep alive across 2x2 rooms

  LDA.w SprSubtype, X : CMP.b #$0C : BCC .sub_ok
    LDA.b #$00
.sub_ok
  PHX
  TAX
  LDA.l .sub_tier, X   : STA.b $00
  LDA.l .sub_anchor, X : STA.b $01
  LDA.l .sub_rest, X   : STA.b $02
  PLX
  LDA.b $00 : STA.w SprMiscC, X
  LDA.b $01 : STA.w SprMiscD, X
  LDA.b $02 : STA.w SprMiscA, X

  ; Turnstile: room sprites sit on a 16 px grid; the $3A cross neck is
  ; centred 8 px right of that grid, so nudge X once at load.
  LDA.w SprSubtype, X : CMP.b #$0B : BNE .no_nudge
    LDA.w SprX, X : CLC : ADC.b #$08 : STA.w SprX, X
    LDA.w SprXH, X : ADC.b #$00 : STA.w SprXH, X
.no_nudge

  JSL StretchMushroom_EnsureVramLoaded|$800000
  PLB
  RTL

  ; Subtype LUT ($00..$0B; $07 maps cleanly to Blue/Right fallback if ever encountered;
  ; $0B turnstile: anchor $FE never stretches, Main routes it to the turnstile)
  ;               $00  $01  $02  $03  $04  $05  $06  $07  $08  $09  $0A  $0B
  .sub_tier   : db $00, $01, $00, $01, $00, $01, $00, $01, $01, $00, $01, $00
  .sub_anchor : db $FF, $FF, $00, $00, $02, $02, $03, $03, $03, $01, $01, $FE
  .sub_rest   : db $01, $01, $00, $00, $02, $02, $03, $03, $03, $01, $01, $01
}

; ------------------------------------------------------------------------------
; Long Entry
; ------------------------------------------------------------------------------
Sprite_StretchMushroom_Long:
{
  PHB : LDA.b #$00 : PHA : PLB
  JSL StretchMushroom_EnsureVramLoaded|$800000
  ; Turnstile: cap colour follows the crystal-switch colour (red 0 / blue 1).
  LDA.w SprSubtype, X : CMP.b #$0B : BNE +
    LDA.l $7EC172 : AND.b #$01 : STA.w SprMiscC, X
  +
  JSR Sprite_StretchMushroom_Draw
  JSL Sprite_CheckActive : BCC .inactive
    JSR Sprite_StretchMushroom_Main
.inactive
  PLB
  RTL
}

; ------------------------------------------------------------------------------
; Main State Machine
; ------------------------------------------------------------------------------
Sprite_StretchMushroom_Main:
{
  LDA.w SprSubtype, X : CMP.b #$0B : BNE .not_turnstile
    JMP StretchMushroom_Turnstile
.not_turnstile
  LDA.w SprAction, X
  BEQ .act_idle
  CMP.b #$01 : BEQ .act_gust
  CMP.b #$02 : BEQ .act_hand
  JMP StretchMushroom_Recoil

.act_idle
  JMP StretchMushroom_Idle
.act_gust
  JMP StretchMushroom_GustStretch
.act_hand
  JMP StretchMushroom_HandStretch
}

; ------------------------------------------------------------------------------
; Action 0: Idle / Rest
; ------------------------------------------------------------------------------
StretchMushroom_Idle:
{
  STZ.w SprMiscB, X
  ; Never wall airborne Link (catapult launch / ledge-hop / jump) in midair.
  LDA.b $5D : CMP.b #$02 : BEQ .skip_solid
  LDA.b $24 : BEQ .do_solid : BPL .skip_solid
.do_solid
  ; A short (tier-0) launch can land Link a few px inside this root's solid box;
  ; the barrier below then freezes him on every axis (trap). Ease him out first.
  JSR StretchMushroom_EjectLinkFromRoot
  JSL Sprite_PlayerCantPassThrough
.skip_solid

  ; 1. Check Gust Jar inhale (!GustJarState == 1 && (!GustJarFlags & $01))
  JSR StretchMushroom_CheckGustCone : BCC .check_hand
    ; Pull direction A (0=U, 1=D, 2=L, 3=R) is opposite !SmGustDir (stretches toward Link!)
    JSR StretchMushroom_DirAllowed : BCC .check_hand
      STA.w SprMiscA, X
      LDA.b #$01 : STA.w SprAction, X
      LDA.b #$04 : STA.w SprMiscB, X
      STZ.w SprMiscE, X
      LDA.b #$09 : STA.w $012E ; SFX2.$09 crisp stretch start
      RTS

.check_hand
  ; 2. Tier 0 Red/Orange ONLY: Hand-grab (A held/pressed + D-pad pull away from mushroom)
  LDA.w SprMiscC, X : BNE .done
  LDA.b $F2 : ORA.b $F6 : BPL .done       ; require A button ($80)
  LDA.b $5D : BNE .done                   ; Link must be grounded/normal
  JSR StretchMushroom_DetectHandPullDir : BCC .done
    JSR StretchMushroom_DirAllowed : BCC .done
      STA.w SprMiscA, X
      LDA.b #$02 : STA.w SprAction, X
      LDA.b #$04 : STA.w SprMiscB, X
      STZ.w SprMiscE, X
      LDA.b #$09 : STA.w $012E ; SFX2.$09 crisp stretch grab
.done
  RTS
}

; ------------------------------------------------------------------------------
; Action 1: Stretching via Gust Jar Inhale (Red up to 24 px, Blue up to 36 px)
; ------------------------------------------------------------------------------
StretchMushroom_GustStretch:
{
  JSR StretchMushroom_CheckGustCone : BCC .released
    ; Ensure pull direction stays aligned with active stretch
    CMP.w SprMiscA, X : BNE .released

    ; Max stretch: 24 px ($18) for Tier 0 Red, 36 px ($24) for Tier 1 Blue
    LDA.w SprMiscC, X : BEQ .max_red
      LDA.b #$24 : BRA .got_max
.max_red
    LDA.b #$18
.got_max
    STA.b $00
    LDA.w SprMiscB, X : CMP.b $00 : BCS .at_max
      ; Smooth 1 px/frame stretch on odd frames (or 1 px/f at Tier 3)
      LDA.w !SmGustTier : CMP.b #$03 : BCS .inc_len
      LDA.b $1A : AND.b #$01 : BNE .at_max
.inc_len
      LDA.w SprMiscB, X : INC A : STA.w SprMiscB, X
.at_max
    ; Periodic rubbery creak SFX every 16 frames
    INC.w SprMiscE, X
    LDA.w SprMiscE, X : AND.b #$0F : BNE .stay
      LDA.b #$09 : STA.w $012E
.stay
    RTS

.released
  ; Snap back! Launch Link / Bomb / Puffstool if stretched >= 10 px ($0A)
  LDA.w SprMiscB, X : CMP.b #$0A : BCC .cancel
    JSR StretchMushroom_DoFling
    LDA.b #$03 : STA.w SprAction, X
    LDA.b #$14 : STA.w SprTimerA, X
    RTS

.cancel
  STZ.w SprAction, X
  STZ.w SprMiscB, X
  RTS
}

; ------------------------------------------------------------------------------
; Action 2: Stretching via Hand-Grab (A + pull, Tier 0 Red/Orange ONLY)
; ------------------------------------------------------------------------------
StretchMushroom_HandStretch:
{
  ; Abort cleanly if Link takes damage, falls, or releases A ($F2 bit 7)
  LDA.b $5D : BNE .release_check
  LDA.b $F2 : BPL .release_check

  ; Require Link within 44 px ($2C) of mushroom root
  JSR StretchMushroom_CalcLinkDelta
  LDA.b $04 : CMP.b #$2C : BCS .release_check
  LDA.b $05 : CMP.b #$2C : BCS .release_check

  ; Slow braced pull footing while gripping cap
  LDA.b #$0E : STA.b $5E

  ; Check if Link is actively holding pull D-pad along SprMiscA
  PHX
  LDA.w SprMiscA, X : TAX
  LDA.l .pull_dpad_mask, X
  PLX
  AND.b $F0 : BEQ .hold_steady
    LDA.w SprMiscB, X : CMP.b #$18 : BCS .hold_steady
      LDA.b $1A : AND.b #$01 : BNE .hold_steady
        LDA.w SprMiscB, X : INC A : STA.w SprMiscB, X
        INC.w SprMiscE, X
        LDA.w SprMiscE, X : AND.b #$07 : BNE .hold_steady
          LDA.b #$09 : STA.w $012E
.hold_steady
  RTS

.release_check
  LDA.b $5E : CMP.b #$0E : BNE +
    STZ.b $5E
+
  LDA.w SprMiscB, X : CMP.b #$0A : BCC .cancel
    JSR StretchMushroom_DoFling
    LDA.b #$03 : STA.w SprAction, X
    LDA.b #$14 : STA.w SprTimerA, X
    RTS

.cancel
  STZ.w SprAction, X
  STZ.w SprMiscB, X
  RTS

  ; Indexed by SprMiscA (0=Up, 1=Down, 2=Left, 3=Right) -> $F0 D-pad bits
  .pull_dpad_mask
  db $08, $04, $02, $01
}

; ------------------------------------------------------------------------------
; Action 3: Snap-Back Recoil Wobble
; ------------------------------------------------------------------------------
StretchMushroom_Recoil:
{
  ; Snap stretched stem quickly back to 0 (-4 px/frame)
  LDA.w SprMiscB, X : BEQ .wobble
    SEC : SBC.b #$04
    BCS + : LDA.b #$00 : +
    STA.w SprMiscB, X
.wobble
  LDA.w SprTimerA, X : BNE .done
    STZ.w SprAction, X
    STZ.w SprMiscB, X
.done
  RTS
}

;-------------------------------------------------------------------------------
; Free grounded Link whose START-of-frame position ($0FC2/$0FC4, set by Link_Main)
; already overlaps this root's solid box. Sprite_PlayerCantPassThrough (vanilla
; Sprite_BehaveAsBarrier, Sprite_SetupHitBox00, height 0: overlap when
; dx = X-SprX in [-11,11] and dy = Y-SprY in [-16,7]) blocks Link only by
; restoring $22/$20 from $0FC2/$0FC4 (Sprite_HaltAllMovement ->
; Sprite_CancelHookshot) while he overlaps. A landing inside the box (tier-0
; launch, X 5270 vs root 5280) therefore trapped him on every axis. Here the saved
; start position is moved 1 px outward along the least-penetration axis (X on
; ties); $22/$20 are left to the barrier, so a Link who starts outside the box
; is blocked exactly as before. Entry/exit: M=8, X=8, X=sprite slot, DBR=$00.
; Clobbers $00-$06.
;-------------------------------------------------------------------------------
StretchMushroom_EjectLinkFromRoot:
{
  LDA.b $5D : BEQ .grounded               ; only Link's normal ground state
.out
  RTS
.grounded
  LDA.b $EE : CMP.w $0F20, X : BNE .out   ; same layer, as the barrier checks
  REP #$20
  LDA.w $0FC2 : SEC : SBC.w $0FD8 : STA.b $00   ; start dx
  CLC : ADC.w #$000B : CMP.w #$0017 : BCS .out16
  LDA.w $0FC4 : SEC : SBC.w $0FDA : STA.b $02   ; start dy
  CLC : ADC.w #$0010 : CMP.w #$0018 : BCS .out16

  ; Distance to clear on X: west (dx<0) = dx+12, else east = 12-dx
  LDA.b $00 : BMI .x_west
    LDA.w #$000C : SEC : SBC.b $00 : BRA .x_dist
.x_west
    LDA.b $00 : CLC : ADC.w #$000C
.x_dist
  STA.b $04

  ; Distance to clear on Y: north (dy<=-5) = dy+17, else south = 8-dy
  LDA.b $02 : CLC : ADC.w #$0004 : BMI .y_north
    LDA.w #$0008 : SEC : SBC.b $02 : BRA .y_dist
.y_north
    LDA.b $02 : CLC : ADC.w #$0011
.y_dist
  STA.b $06

  LDA.b $06 : CMP.b $04 : BCC .push_y            ; Y strictly shorter -> Y, ties -> X
    LDA.b $00 : BMI .px_west
      INC.w $0FC2 : BRA .pushed
.px_west
      DEC.w $0FC2 : BRA .pushed
.push_y
    LDA.b $02 : CLC : ADC.w #$0004 : BMI .py_north
      INC.w $0FC4 : BRA .pushed
.py_north
      DEC.w $0FC4
.pushed
.out16
  SEP #$20
  RTS
}

; ------------------------------------------------------------------------------
; Launch Link (and for Blue/Gold or adjacent actors: Bombs & Puffstools!)
; Launches opposite SprMiscA (0=Up->South, 1=Down->North, 2=Left->East, 3=Right->West)
; ------------------------------------------------------------------------------
StretchMushroom_DoFling:
{
  ; Play crisp spring catapult boing SFX
  LDA.b #$21 : STA.w $012E ; SFX2.$21 spring launch whoosh

  ; Compute stretched cap world center into $0C/$0D (X) and $0E/$0F (Y)
  JSR StretchMushroom_ComputeCapCenter

  ; 1. Check Link proximity to stretched cap (<= 36 px) OR active Hand-Grab (Action 2)
  LDA.w SprAction, X : CMP.b #$02 : BEQ .launch_link
  ; Blue Gust Jar full-stretch release (Action 1, len >= 24 px, Link on the ground):
  ; no proximity limit; Link snaps to the full-stretch cap so every long launch
  ; starts 36 px from the root and lands ~7 tiles past it.
  CMP.b #$01 : BNE .proximity
  LDA.w SprMiscC, X : BEQ .proximity
  LDA.w SprMiscB, X : CMP.b #$18 : BCC .proximity
  LDA.b $5D : BNE .proximity
    JSR StretchMushroom_SnapLinkToCap
    BRA .launch_link
.proximity
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.b $0C
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0026 : BCC + : JMP .check_objects_16 : +
  LDA.b $20 : CLC : ADC.w #$0008 : SEC : SBC.b $0E
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0026 : BCC + : JMP .check_objects_16 : +
  SEP #$20

.launch_link
  ; Trigger ALTTP native airborne ledge-hop/jump state ($5D=2, $4D=2: pit/water/spike safe!)
  PHX
  JSL Link_ResetSwimmingState|$800000
  PLX
  LDA.b #$02 : STA.b $5D
  STA.b $4D
  LDA.b #$08 : STA.w $0340 : STA.b $67
  STZ.b $31 : STZ.b $30
  STZ.b $27 : STZ.b $28
  STZ.w $02C6

  ; Scale jump length/height/speed by Tier & stretch stage.
  ; Note: vanilla Link_HandleRecoilVelocity ($07:8813) throttles Link to 1/3 speed
  ; while $46 >= #$21, so keep $46 <= #$20; .delay ($07:8723) keeps Link airborne
  ; until touchdown ($24 <= 1 and $29 < 0).
  ;   Tier 0 Red (or light pull < 24 px): $46=$20, $29/$02C7=$24, spd=$14 (~56 px, 3.5 tiles)
  ;   Tier 1 Blue full stretch (>= 24 px, Gust Jar): $46=$20, $29/$02C7=$32, spd=$30
  ;     (~144 px from the snapped cap = ~6.75 tiles past the root; clears D1 $09 & $1A cleanly)
  LDA.w SprMiscC, X : BEQ .tier0_arc
  LDA.w SprMiscB, X : CMP.b #$18 : BCC .tier0_arc
    LDA.b #$20 : STA.b $46
    LDA.b #$32 : STA.b $29 : STA.w $02C7
    LDA.b #$30 : STA.b $00
    BRA .apply_link_vel
.tier0_arc
  LDA.b #$20 : STA.b $46
  LDA.b #$24 : STA.b $29 : STA.w $02C7
  LDA.b #$14 : STA.b $00

.apply_link_vel
  ; Launch direction is OPPOSITE pull direction SprMiscA (0=U->+Y, 1=D->-Y, 2=L->+X, 3=R->-X)
  LDA.w SprMiscA, X
  BEQ .link_south
  CMP.b #$01 : BEQ .link_north
  CMP.b #$02 : BEQ .link_east
  ; Right pull -> launch West (-X)
  LDA.b $00 : EOR.b #$FF : INC A : STA.b $28
  LDA.b #$04 : STA.b $2F
  BRA .link_flip
.link_east
  LDA.b $00 : STA.b $28
  LDA.b #$06 : STA.b $2F
  BRA .link_flip
.link_south
  LDA.b $00 : STA.b $27
  LDA.b #$02 : STA.b $2F
  BRA .link_flip
.link_north
  LDA.b $00 : EOR.b #$FF : INC A : STA.b $27
  LDA.b #$00 : STA.b $2F

.link_flip
  ; Somersault flip on every Link launch (hand pull and Gust Jar pull).
  ; $5D/$4D = 2 and $2F (launch facing) are set above, so the flip's context check passes.
  JSL FeatherFlip_StartLaunch
  BRA .check_objects

.check_objects_16
  SEP #$20

.check_objects
  ; 2. Fling Bombs (Ancilla $07, slots 0..4) & Puffstools (Sprite $B1, slots 0..$0F)
  ;    near the stretched cap! (Signature Blue/Gold mechanic, also works on Red if placed on cap.)
  JSR StretchMushroom_FlingBombs
  JSR StretchMushroom_FlingPuffstools
  RTS
}

; Fling active Bombs ($0C4A,Y == #$07) within 28 px of stretched cap ($0C/$0E).
StretchMushroom_FlingBombs:
{
  LDY.b #$04
.loop
  LDA.w $0C4A, Y : CMP.b #$07 : BNE .next
  LDA.w $0C5E, Y : BNE .next ; already detonated
    LDA.w $0C04, Y : STA.b $00
    LDA.w $0C18, Y : STA.b $01
    LDA.w $0BFA, Y : STA.b $02
    LDA.w $0C0E, Y : STA.b $03
    REP #$20
    LDA.b $00 : SEC : SBC.b $0C
    BPL + : EOR.w #$FFFF : INC A : +
    CMP.w #$001C : BCS .next16
    LDA.b $02 : SEC : SBC.b $0E
    BPL + : EOR.w #$FFFF : INC A : +
    CMP.w #$001C : BCS .next16
    SEP #$20

    ; Launch bomb across chasm!
    LDA.b #$14 : STA.w $029E, Y ; arc altitude
    LDA.b #$00 : STA.w $0C22, Y : STA.w $0C2C, Y
    LDA.w SprMiscA, X
    BEQ .b_south
    CMP.b #$01 : BEQ .b_north
    CMP.b #$02 : BEQ .b_east
      LDA.b #$D8 : STA.w $0C2C, Y : BRA .next ; West (-40)
.b_east
      LDA.b #$28 : STA.w $0C2C, Y : BRA .next ; East (+40)
.b_south
      LDA.b #$28 : STA.w $0C22, Y : BRA .next ; South (+40)
.b_north
      LDA.b #$D8 : STA.w $0C22, Y : BRA .next ; North (-40)

.next16
    SEP #$20
.next
  DEY : BPL .loop
  RTS
}

; Fling nearby Puffstools ($B1, slots 0..$0F) within 32 px of stretched cap ($0C/$0E).
StretchMushroom_FlingPuffstools:
{
  LDY.b #$0F
.loop
  LDA.w SprState, Y : CMP.b #$09 : BEQ + : JMP .next : +
  LDA.w SprType, Y : CMP.b #Sprite_Puffstool : BEQ + : JMP .next : +
  LDA.w SprSubtype, Y : BEQ + : JMP .next : + ; skip spore clouds
    LDA.w SprX, Y : STA.b $00
    LDA.w SprXH, Y : STA.b $01
    LDA.w SprY, Y : STA.b $02
    LDA.w SprYH, Y : STA.b $03
    REP #$20
    LDA.b $00 : CLC : ADC.w #$0008 : SEC : SBC.b $0C
    BPL + : EOR.w #$FFFF : INC A : +
    CMP.w #$0020 : BCS .next16
    LDA.b $02 : CLC : ADC.w #$0008 : SEC : SBC.b $0E
    BPL + : EOR.w #$FFFF : INC A : +
    CMP.w #$0020 : BCS .next16
    SEP #$20

    ; Stun & catapult Puffstool across chasm!
    LDA.b #$01 : STA.w SprAction, Y ; Stunned/flipped
    LDA.b #$60 : STA.w SprTimerA, Y
    LDA.b #$10 : STA.w SprHeight, Y
    LDA.b #$00 : STA.w SprXSpeed, Y : STA.w SprYSpeed, Y
    LDA.w SprMiscA, X
    BEQ .p_south
    CMP.b #$01 : BEQ .p_north
    CMP.b #$02 : BEQ .p_east
      LDA.b #$D8 : STA.w SprXSpeed, Y : BRA .next
.p_east
      LDA.b #$28 : STA.w SprXSpeed, Y : BRA .next
.p_south
      LDA.b #$28 : STA.w SprYSpeed, Y : BRA .next
.p_north
      LDA.b #$D8 : STA.w SprYSpeed, Y : BRA .next

.next16
    SEP #$20
.next
  DEY : BMI .done
  JMP .loop
.done
  RTS
}

; ------------------------------------------------------------------------------
; Helpers: Anchor check, Gust Jar cone check, Hand-grab detection, Cap center
; ------------------------------------------------------------------------------

; In: A = candidate pull direction (0=U,1=D,2=L,3=R). Out: C=1 allowed, A preserved.
; ------------------------------------------------------------------------------
; Mushroom turnstile (subtype $0B, D1 Mushroom Grotto hub $3A centre)
; decisions.org 2026-11-30 ("Spinner / turnstile", "$19 upstairs").
; Idle: Link stands at an arm mouth and pushes toward the cap for 8 frames ->
; Action 4 carries him a quarter circle (17 frames, radius 24 px) to the next
; arm: clockwise S->W->N->E while PEGCOLOR = 0, counter-clockwise while 1.
; Link is moved like a minecart rider (LinkSomaria = 2, $30/$31 deltas).
; SprMiscD = path row (CW order S0 W1 N2 E3), SprMiscE = frame 0..16,
; SprMiscC = PEGCOLOR copy (Long), SprMiscF = 1 when this carry runs reversed.
; ------------------------------------------------------------------------------
!TS_LinkOY = $F8   ; Link $20 = SprY + !TS_LinkOY + path dy (Link's body sits 8 px above his Y)

StretchMushroom_Turnstile:
{
  LDA.w SprAction, X : CMP.b #$04 : BNE .idle
    JMP StretchMushroom_TurnstileCarry
.idle
  JSL Sprite_PlayerCantPassThrough
  LDA.w SprTimerA, X : BNE .reset
  LDA.b $5D : BNE .reset                  ; only from Link's normal ground state
  JSR StretchMushroom_TurnstileInReach : BCC .reset
  JSL Sprite_DirectionToFacePlayer        ; Y: 0 Link right, 1 left, 2 below, 3 above
  TYA : AND.b #$03 : TAY
  PHX : TYX : LDA.l .push_need, X : PLX
  CMP.b $26 : BNE .reset
    LDA.w SprMiscB, X : INC A : STA.w SprMiscB, X
    CMP.b #$08 : BCC .done
    STZ.w SprMiscB, X
    ; Start side (CW order) -> path row + direction
    PHX : TYX : LDA.l .side_to_row, X : PLX
    STA.b $00
    STZ.w SprMiscF, X
    LDA.w SprMiscC, X : BEQ .cw
      ; CCW from side s = CW row (s+3)&3 played backwards
      LDA.b $00 : CLC : ADC.b #$03 : AND.b #$03 : STA.b $00
      INC.w SprMiscF, X
.cw
    LDA.b $00 : STA.w SprMiscD, X
    STZ.w SprMiscE, X
    PHX : JSL Link_CancelDash : PLX
    LDA.b #$02 : STA.w LinkSomaria
    LDA.b #$22 : STA.w $012E              ; SFX2.22 (spin)
    LDA.b #$04 : STA.w SprAction, X
    RTS
.reset
  STZ.w SprMiscB, X
.done
  RTS

  ;             right left below above (Link's side)
  .push_need   : db $02, $01, $08, $04    ; he must push left / right / up / down
  .side_to_row : db $03, $01, $00, $02    ; E, W, S, N in CW order
}

; C=1 when Link's ($22,$20) is within 32 px on both axes of the turnstile point.
StretchMushroom_TurnstileInReach:
{
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $22 : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0020 : BCS .no
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  CLC : ADC.w #(!TS_LinkOY|$FF00)
  SEC : SBC.b $20 : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0020 : BCS .no
  SEP #$20
  SEC : RTS
.no
  SEP #$20
  CLC : RTS
}

StretchMushroom_TurnstileCarry:
{
  ; frame f = MiscE (forward) or 16 - MiscE (reversed); entry = row*34 + f*2
  LDA.w SprMiscE, X
  LDY.w SprMiscF, X : BEQ +
    EOR.b #$FF : CLC : ADC.b #$11
  +
  ASL A : STA.b $00
  LDA.w SprMiscD, X : STA.b $02
  ASL A : ASL A : ASL A : ASL A : ASL A   ; row*32
  CLC : ADC.b $02 : ADC.b $02              ; + row*2 = row*34
  CLC : ADC.b $00
  PHX : TAX
  LDA.l StretchMushroom_TurnstilePath+0, X : STA.b $04
  LDA.l StretchMushroom_TurnstilePath+1, X : STA.b $05
  PLX

  ; Old position for the $30/$31 deltas and $40/$41 quadrant crossing checks
  LDA.b $22 : STA.b $3F
  LDA.b $23 : STA.b $41
  LDA.b $20 : STA.b $3E
  LDA.b $21 : STA.b $40

  ; $22 = SprX16 + sext(dx)
  LDA.b $04 : JSR StretchMushroom_Sext : STA.b $06 : XBA : STA.b $07
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20 : CLC : ADC.b $06 : STA.b $22 : SEP #$20
  ; $20 = SprY16 + !TS_LinkOY + sext(dy)
  LDA.b $05 : CLC : ADC.b #!TS_LinkOY
  JSR StretchMushroom_Sext : STA.b $06 : XBA : STA.b $07
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20 : CLC : ADC.b $06 : STA.b $20 : SEP #$20

  LDA.b $22 : SEC : SBC.b $3F : STA.b $31
  LDA.b $20 : SEC : SBC.b $3E : STA.b $30
  PHX
  JSL Link_HandleMovingAnimation_FullLongEntry
  JSL HandleIndoorCameraAndDoors
  PLX

  ; If a warp pad, pit, or door triggered mid-carry, release LinkSomaria immediately
  ; so Link never arrives frozen in the target room.
  LDA.b $10 : CMP.b #$07 : BNE .abort_carry
  LDA.b $11 : BNE .abort_carry

  LDA.w SprMiscE, X : INC A : STA.w SprMiscE, X
  CMP.b #$11 : BCC .done
    ; Arrived: release Link facing out of the end arm
    LDA.w SprMiscD, X
    LDY.w SprMiscF, X : BNE + : INC A : + ; CW ends on row+1, reversed CCW ends on row
    AND.b #$03
    PHX : TAX : LDA.l .face_out, X : PLX
    STA.b $2F
.abort_carry
    STZ.w LinkSomaria
    STZ.b $30 : STZ.b $31
    STZ.w SprAction, X
    STZ.w SprMiscE, X
    LDA.b #$18 : STA.w SprTimerA, X
.done
  RTS

  ;           S    W    N    E
  .face_out: db $02, $04, $00, $06
}

; A (8-bit signed) -> A = low, B = high of the 16-bit sign extension.
StretchMushroom_Sext:
{
  PHA
  BMI +
    LDA.b #$00 : BRA ++
  +
    LDA.b #$FF
  ++
  XBA
  PLA
  RTS
}

; Draw: 16x16 cap (red PEGCOLOR 0 / blue 1, via the tier offset) + 4 root knobs
; on a 14 px circle. Knobs sit on the diagonals at rest and turn with the carry.
StretchMushroom_DrawTurnstile:
{
  LDA.b #$80 : ORA.b $04 : STA.b $0B
  LDA.b $05 : STA.b $0A
  STZ.b $0C : STZ.b $0D
  LDA.b #$02 : STA.b $0E
  JSR StretchMushroom_EmitPiece

  ; angle step: 4 (diagonal) +/- frame/2 while carrying (preserve Y = OAM offset!)
  LDA.w SprMiscE, X : LSR A
  PHA
  LDA.w SprMiscC, X : BEQ .turn_cw
    PLA : EOR.b #$FF : INC A : BRA .turn_ang
.turn_cw
  PLA
.turn_ang
  CLC : ADC.b #$04 : AND.b #$1F : STA.b $02
  LDA.b #$03 : STA.b $03                  ; 4 knobs
  STZ.b $0E
.knob
  PHX
  LDA.b $02 : TAX
  LDA.l .knob_x, X : CLC : ADC.b #$04 : STA.b $0C
  LDA.l .knob_y, X : CLC : ADC.b #$04 : STA.b $0D
  PLX
  LDA.b #$8C : ORA.b $04 : STA.b $0B
  JSR StretchMushroom_EmitPiece
  LDA.b $02 : CLC : ADC.b #$08 : AND.b #$1F : STA.b $02
  DEC.b $03 : BPL .knob
  RTS

  ; 32 steps of 11.25 deg, radius 14: x = 14 sin, y = -14 cos
  .knob_x
  db $00, $03, $05, $08, $0A, $0C, $0D, $0E, $0E, $0E, $0D, $0C, $0A, $08, $05, $03
  db $00, $FD, $FB, $F8, $F6, $F4, $F3, $F2, $F2, $F2, $F3, $F4, $F6, $F8, $FB, $FD
  .knob_y
  db $F2, $F2, $F3, $F4, $F6, $F8, $FB, $FD, $00, $03, $05, $08, $0A, $0C, $0D, $0E
  db $0E, $0E, $0D, $0C, $0A, $08, $05, $03, $00, $FD, $FB, $F8, $F6, $F4, $F3, $F2
}

; Quarter-circle carry paths, clockwise, 17 frames x (dx, dy), radius 24.
; Rows in CW order: S->W, W->N, N->E, E->S. Generated (python, round()).
StretchMushroom_TurnstilePath:
  db $00, $18, $FE, $18, $FB, $18, $F9, $17, $F7, $16, $F5, $15, $F3, $14, $F1, $13   ; S->W
  db $EF, $11, $ED, $0F, $EC, $0D, $EB, $0B, $EA, $09, $E9, $07, $E8, $05, $E8, $02
  db $E8, $00
  db $E8, $00, $E8, $FE, $E8, $FB, $E9, $F9, $EA, $F7, $EB, $F5, $EC, $F3, $ED, $F1   ; W->N
  db $EF, $EF, $F1, $ED, $F3, $EC, $F5, $EB, $F7, $EA, $F9, $E9, $FB, $E8, $FE, $E8
  db $00, $E8
  db $00, $E8, $02, $E8, $05, $E8, $07, $E9, $09, $EA, $0B, $EB, $0D, $EC, $0F, $ED   ; N->E
  db $11, $EF, $13, $F1, $14, $F3, $15, $F5, $16, $F7, $17, $F9, $18, $FB, $18, $FE
  db $18, $00
  db $18, $00, $18, $02, $18, $05, $17, $07, $16, $09, $15, $0B, $14, $0D, $13, $0F   ; E->S
  db $11, $11, $0F, $13, $0D, $14, $0B, $15, $09, $16, $07, $17, $05, $18, $02, $18
  db $00, $18

; ------------------------------------------------------------------------------
; D1 crystal-switch colour across saves (Mushroom Grotto, $040C = $0C).
; Vanilla clears PEGCOLOR ($7EC172) on every dungeon entrance load. In D1 its
; value is kept in room $3A's flag word, bit 11 ('b' boss kill: $3A has no boss
; or heart container) = $7EF075 bit 3, which the room save round-trips.
; - The crystal switch ($1E) copies PEGCOLOR to the bit every frame it runs,
;   so any toggle (sword, Col21 items, masks) is saved.
; - The entrance load restores PEGCOLOR from the bit.
; ------------------------------------------------------------------------------
!D1Peg_Dungeon = $0C
!D1Peg_SaveByte = $7EF075
!D1Peg_SaveBit  = $08

; The entrance load restores PEGCOLOR = 1 (so $01B8D5 builds the room's peg
; collision for red) but vanilla only ever draws the colour-0 peg graphics at
; load. !D1Peg_Pending = 1 marks "graphics still colour 0". The first in-room
; frame of a crystal switch runs Module07_16 (3 peg-graphics upload steps) with
; Pending = 2; D1Peg_FinishFlip then skips the attribute flip, which would undo
; the collision. Without this the first real hit only recoloured the switch and
; left collision and graphics out of step (tester F-PEG).
!D1Peg_Pending = D1Peg_Pending ; $7EDD99, Core/symbols.asm + Config/allocation_ownership.json

; Replaces Sprite_1E_CrystalSwitch "LDA.l $7EC172 : AND.b #$01" (M=8, X=8).
; Out: A = PEGCOLOR & 1 (caller TAYs it). Preserves X, Y.
D1Peg_SwitchSync:
{
  LDA.l $7E040C : CMP.b #!D1Peg_Dungeon : BNE .done
    LDA.l !D1Peg_Pending : BEQ .sync
      CMP.b #$01 : BNE .sync                      ; 2 = upload running
      LDA.l $7E0010 : CMP.b #$07 : BNE .sync      ; wait for plain gameplay
      LDA.l $7E0011 : BNE .sync
      LDA.b #$02 : STA.l !D1Peg_Pending
      LDA.b #$16 : STA.l $7E0011
      BRA .done
.sync
    LDA.l $7EC172 : AND.b #$01 : BEQ .clear
      LDA.l !D1Peg_SaveByte : ORA.b #!D1Peg_SaveBit : BRA .store
.clear
      LDA.l !D1Peg_SaveByte : AND.b #!D1Peg_SaveBit^$FF
.store
    STA.l !D1Peg_SaveByte
.done
  LDA.l $7EC172 : AND.b #$01
  RTL
}

; Replaces Underworld_LoadEntrance_DoPotsBlocksTorches "STA.l $7EC172"
; (M=16, X=8, A = 0). Exit: M=16, X=8, A = 0, PEGCOLOR = D1 saved colour or 0.
D1Peg_EntryRestore:
{
  STA.l $7EC172
  SEP #$20
  LDA.b #$00 : STA.l !D1Peg_Pending
  LDA.l $7E040C : CMP.b #!D1Peg_Dungeon : BNE .done
  LDA.l !D1Peg_SaveByte : AND.b #!D1Peg_SaveBit : BEQ .done
    LDA.b #$01 : STA.l $7EC172
    STA.l !D1Peg_Pending
.done
  REP #$20
  LDA.w #$0000
  RTL
}

; Replaces Module07_16_UpdatePegs_FinishUp "JSL Underworld_FlipCrystalPegAttribute"
; (M=8). Pending = 2: graphics-only refresh, keep the attributes.
D1Peg_FinishFlip:
{
  PHP
  SEP #$20
  LDA.l !D1Peg_Pending : CMP.b #$02 : BNE .flip
  LDA.b #$00 : STA.l !D1Peg_Pending
  PLP
  RTL
.flip
  PLP
  JML $01C22A ; vanilla Underworld_FlipCrystalPegAttribute
}

; ------------------------------------------------------------------------------
; D1 $3A west arm warp slot. WarpTag picks the stair slot from the camera
; quadrant ($A9 + $AA); the west arm (and its pad at the turnstile mouth) sits on
; the N/S line, so it flipped between slot 1 ($09) and slot 3 ($6A). In D1 $3A,
; Link in the west half with local Y $00F0-$0117 always uses slot 0 (NW = $09).
; In: M=8. Out: A = quadrant index 0..3, M=8. Preserves X, Y.
; ------------------------------------------------------------------------------
D1Warp_Quadrant:
{
  LDA.b $A0 : CMP.b #$3A : BNE .vanilla
  LDA.b $A1 : BNE .vanilla
  LDA.l $7E040C : CMP.b #!D1Peg_Dungeon : BNE .vanilla
  LDA.b $A9 : BNE .vanilla                       ; east half
  REP #$20
  LDA.b $20 : AND.w #$01FF
  CMP.w #$00F0 : BCC .vanilla16
  CMP.w #$0118 : BCS .vanilla16
  SEP #$20
  LDA.b #$00
  ; Red Turnstile drops Link onto the $3A west warp pad while LinkSomaria=$02
  ; (1 frame before TurnstileCarry finishes); clear it so Link is never frozen in $09.
  STA.l $7E02F5
  STA.b $30 : STA.b $31
  RTL
.vanilla16
  SEP #$20
.vanilla
  LDA.b $A9 : CLC : ADC.b $AA
  RTL
}

StretchMushroom_DirAllowed:
{
  PHA
  LDA.w SprMiscD, X : BMI .free ; $FF = 4-way free
    CMP 1, S : BNE .blocked
.free
  PLA
  SEC : RTS
.blocked
  PLA
  CLC : RTS
}

; Checks !SmGustState == 1 && (!SmGustFlags & $01) && mushroom center in forward cone
; (4..72 px forward, |perp| <= 24 px).
; Out: C=1 inside cone with A = pull direction (0=U,1=D,2=L,3=R); C=0 outside.
StretchMushroom_CheckGustCone:
{
  LDA.w !SmGustState : CMP.b #$01 : BEQ + : CLC : RTS : +
  LDA.w !SmGustFlags : AND.b #$01 : BNE + : CLC : RTS : +

  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02
  LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0008 : STA.b $00
  LDA.b $02 : CLC : ADC.w #$0008 : STA.b $02
  LDA.b $22 : CLC : ADC.w #$0008 : STA.b $04
  LDA.b $00 : SEC : SBC.b $04 : STA.b $08 ; dx = spr - link
  LDA.b $20 : CLC : ADC.w #$000A : STA.b $04
  LDA.b $02 : SEC : SBC.b $04 : STA.b $0A ; dy = spr - link
  SEP #$20

  LDA.w !SmGustDir
  BEQ .g_up
  CMP.b #$02 : BEQ .g_down
  CMP.b #$04 : BEQ .g_left
  ; Gust facing Right (6): fwd = +dx, perp = dy -> mushroom pulls Left (2)
  LDY.b #$02
  REP #$20
  LDA.b $08 : STA.b $04
  LDA.b $0A
  BRA .check_cone
.g_up
  ; Gust facing Up (0): fwd = -dy, perp = dx -> mushroom pulls Down (1)
  LDY.b #$01
  REP #$20
  LDA.w #$0000 : SEC : SBC.b $0A : STA.b $04
  LDA.b $08
  BRA .check_cone
.g_down
  ; Gust facing Down (2): fwd = +dy, perp = dx -> mushroom pulls Up (0)
  LDY.b #$00
  REP #$20
  LDA.b $0A : STA.b $04
  LDA.b $08
  BRA .check_cone
.g_left
  ; Gust facing Left (4): fwd = -dx, perp = dy -> mushroom pulls Right (3)
  LDY.b #$03
  REP #$20
  LDA.w #$0000 : SEC : SBC.b $08 : STA.b $04
  LDA.b $0A

.check_cone
  BPL + : EOR.w #$FFFF : INC A : +
  STA.b $0C ; |perp|
  LDA.b $04 : BMI .no16
  CMP.w #$0004 : BCC .no16
  CMP.w #$0049 : BCS .no16 ; <= 72 px
  LDA.b $0C : CMP.w #$0019 : BCS .no16 ; |perp| <= 24 px
  SEP #$20
  TYA
  SEC : RTS

.no16
  SEP #$20
.no
  CLC : RTS
}

; Out: $00/$01 = signed (LinkX - SprX), $04 = min(|dx|, 255),
;      $02/$03 = signed (LinkY - SprY), $05 = min(|dy|, 255).
StretchMushroom_CalcLinkDelta:
{
  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  REP #$20
  LDA.b $22 : SEC : SBC.b $00 : STA.b $00
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0100 : BCC + : LDA.w #$00FF : +
  SEP #$20
  STA.b $04

  LDA.w SprY, X : STA.b $02
  LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $20 : SEC : SBC.b $02 : STA.b $02
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0100 : BCC + : LDA.w #$00FF : +
  SEP #$20
  STA.b $05
  RTS
}

; Detect if Link stands adjacent (<= 22 px) and pulls D-pad AWAY from the mushroom.
; Out: C=1 with A = pull dir (0=U,1=D,2=L,3=R); C=0 otherwise.
StretchMushroom_DetectHandPullDir:
{
  JSR StretchMushroom_CalcLinkDelta
  LDA.b $04 : CMP.b #$17 : BCS .no
  LDA.b $05 : CMP.b #$17 : BCS .no
  ; Compare dominant axis: |dx| >= |dy| -> horizontal else vertical
  LDA.b $04 : CMP.b $05 : BCC .vert
    LDA.b $01 : BMI .link_left
      ; Link is East of mushroom -> pull Right (3), require D-pad Right ($01)
      LDA.b $F0 : AND.b #$01 : BEQ .no
      LDA.b #$03 : SEC : RTS
.link_left
    ; Link is West of mushroom -> pull Left (2), require D-pad Left ($02)
    LDA.b $F0 : AND.b #$02 : BEQ .no
    LDA.b #$02 : SEC : RTS
.vert
  LDA.b $03 : BMI .link_above
    ; Link is South of mushroom -> pull Down (1), require D-pad Down ($04)
    LDA.b $F0 : AND.b #$04 : BEQ .no
    LDA.b #$01 : SEC : RTS
.link_above
  ; Link is North of mushroom -> pull Up (0), require D-pad Up ($08)
  LDA.b $F0 : AND.b #$08 : BEQ .no
  LDA.b #$00 : SEC : RTS
.no
  CLC : RTS
}

; Computes stretched cap world center into $0C/$0D (X) and $0E/$0F (Y).
; Link $22/$20 -> the Blue full-stretch cap ($24 px from the root along SprMiscA).
; Link's centre is $22/$20 + 8, the root centre is SprX/SprY + 8, so Link = Spr +/- $24.
; Syncs dungeon quadrant/camera bounds ($A9/$AA, $0608..$060F) via ApplyLinksMovementToCamera
; so snapping across a $100 room midline (e.g. D1 $09 x=248 -> 256) never inverts $A9/$AA.
; Leaves $0C-$0F alone (DoFling still needs the cap centre in $0C-$0F).
; In/Out: M=8, X=8, X = sprite slot.
StretchMushroom_SnapLinkToCap:
{
  LDA.b $21 : STA.b $40
  LDA.b $23 : STA.b $41
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20 : STA.b $22 : SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20 : STA.b $20 : SEP #$20
  LDA.w SprMiscA, X
  BEQ .up
  CMP.b #$01 : BEQ .down
  CMP.b #$02 : BEQ .left
  REP #$20 : LDA.b $22 : CLC : ADC.w #$0024 : STA.b $22 : SEP #$20
  BRA .sync_quadrant
.left
  REP #$20 : LDA.b $22 : SEC : SBC.w #$0024 : STA.b $22 : SEP #$20
  BRA .sync_quadrant
.down
  REP #$20 : LDA.b $20 : CLC : ADC.w #$0024 : STA.b $20 : SEP #$20
  BRA .sync_quadrant
.up
  REP #$20 : LDA.b $20 : SEC : SBC.w #$0024 : STA.b $20 : SEP #$20
.sync_quadrant
  LDA.b $1B : BEQ .done
    PHX : PHY
    JSL ApplyLinksMovementToCamera
    PLY : PLX
.done
  LDA.b $21 : STA.b $40
  LDA.b $23 : STA.b $41
  RTS
}

StretchMushroom_ComputeCapCenter:
{
  LDA.w SprX, X : STA.b $0C
  LDA.w SprXH, X : STA.b $0D
  LDA.w SprY, X : STA.b $0E
  LDA.w SprYH, X : STA.b $0F
  LDA.w SprMiscB, X : STA.b $00
  STZ.b $01
  REP #$20
  LDA.b $0C : CLC : ADC.w #$0008 : STA.b $0C
  LDA.b $0E : CLC : ADC.w #$0008 : STA.b $0E
  SEP #$20

  LDA.w SprMiscA, X
  BEQ .off_up
  CMP.b #$01 : BEQ .off_down
  CMP.b #$02 : BEQ .off_left
  ; Right (+len X)
  REP #$20
  LDA.b $0C : CLC : ADC.b $00 : STA.b $0C
  SEP #$20
  RTS
.off_left
  REP #$20
  LDA.b $0C : SEC : SBC.b $00 : STA.b $0C
  SEP #$20
  RTS
.off_down
  REP #$20
  LDA.b $0E : CLC : ADC.b $00 : STA.b $0E
  SEP #$20
  RTS
.off_up
  REP #$20
  LDA.b $0E : SEC : SBC.b $00 : STA.b $0E
  SEP #$20
  RTS
}

; ==============================================================================
; Draw Routine — Slot 2 4BPP ($80..$9F Red SP4 / $A0..$BF Blue SP2, exact +$20 stride)
; Draws:
;   - Idle (len == 0): 1x 16x16 directional cap (or compressed squish cap during Recoil)
;   - Stretched (len > 0): Cap at root + dir*len + 1..3 tiled 8x8 stem segments + root anchor
; ==============================================================================
Sprite_StretchMushroom_Draw:
{
  ; Never flash unuploaded Slot-2 tiles while 8-frame NMI DMA is in flight
  LDA.l StretchMushroom_VramState : CMP.b #$01 : BNE .skip

  JSL Sprite_PrepOamCoord : BCC .check_bounds
.skip
  RTS

.check_bounds
  ; !Persist = 01 safety: reject far off-screen coordinates before allocating OAM
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0030 : CMP.w #$0160 : BCS .off_16
  LDA.b $02 : CLC : ADC.w #$0030 : CMP.w #$0140 : BCS .off_16
  SEP #$20
  BRA .on_screen
.off_16
  SEP #$20
  RTS

.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  ; Save root screen origin into $06/$07 (X) and $08/$09 (Y)
  REP #$20
  LDA.b $00 : STA.b $06
  LDA.b $02 : STA.b $08
  SEP #$20

  ; Tier offset: $04 = $00 (Red) or $20 (Blue); $05 = base attr ($29 SP4 or $25 SP2)
  LDA.w SprMiscC, X : BEQ .pal_red
    LDA.b #$20 : STA.b $04
    LDA.b #$25 : STA.b $05 ; Priority 2, LW SP2 ($04), nametable 1
    BRA .pal_ready
.pal_red
  STZ.b $04
  LDA.b #$29 : STA.b $05   ; Priority 2, LW SP4 ($08), nametable 1
.pal_ready

  LDY.b #$00 ; OAM byte offset (0, 4, 8, 12, 16, 20)

  LDA.w SprSubtype, X : CMP.b #$0B : BNE .not_turnstile
    JMP StretchMushroom_DrawTurnstile
.not_turnstile

  ; Compute cap offset along SprMiscA by SprMiscB (0..36 px) into $0C (dx) and $0D (dy)
  STZ.b $0C : STZ.b $0D
  LDA.w SprMiscB, X : BEQ .cap_at_root
    LDA.w SprMiscA, X
    BEQ .cap_up
    CMP.b #$01 : BEQ .cap_down
    CMP.b #$02 : BEQ .cap_left
    ; Right (+len X)
    LDA.w SprMiscB, X : STA.b $0C
    BRA .cap_at_root
.cap_left
    LDA.w SprMiscB, X : EOR.b #$FF : INC A : STA.b $0C
    BRA .cap_at_root
.cap_down
    LDA.w SprMiscB, X : STA.b $0D
    BRA .cap_at_root
.cap_up
    LDA.w SprMiscB, X : EOR.b #$FF : INC A : STA.b $0D

.cap_at_root
  ; Choose Cap CHR + H-flip based on Action / Direction / Stretch
  LDA.b $05 : STA.b $0A ; attr
  LDA.w SprAction, X : CMP.b #$03 : BNE .not_recoil
    ; Recoil bounce wobble: alternate compressed squish cap ($84) every 4 frames!
    LDA.w SprTimerA, X : AND.b #$04 : BEQ .not_recoil
      LDA.b #$84 : ORA.b $04 : STA.b $0B
      BRA .emit_cap
.not_recoil
  LDA.w SprMiscA, X
  BEQ .chr_up
  CMP.b #$01 : BEQ .chr_down
  CMP.b #$02 : BEQ .chr_left
  ; Right (3): side_pull ($8A) when stretched >= 14 px, else side_idle ($88)
  LDA.w SprMiscB, X : CMP.b #$0E : BCC +
    LDA.b #$8A : BRA .set_cap_chr
+
  LDA.b #$88 : BRA .set_cap_chr
.chr_left
  ; Left (2): H-flip ($40) of Right cap!
  LDA.b $0A : ORA.b #$40 : STA.b $0A
  LDA.w SprMiscB, X : CMP.b #$0E : BCC +
    LDA.b #$8A : BRA .set_cap_chr
+
  LDA.b #$88 : BRA .set_cap_chr
.chr_up
  ; Up (0): underside cap ($86) when stretched, else squished dome ($84)
  LDA.w SprMiscB, X : BEQ +
    LDA.b #$86 : BRA .set_cap_chr
+
  LDA.b #$84 : BRA .set_cap_chr
.chr_down
  ; Down (1): pulled round cap ($82) when stretched, else rest cap ($80)
  LDA.w SprMiscB, X : BEQ +
    LDA.b #$82 : BRA .set_cap_chr
+
  LDA.b #$80
.set_cap_chr
  ORA.b $04 : STA.b $0B

.emit_cap
  ; Slot 0: 16x16 Mushroom Cap (in front of stem)
  LDA.b #$02 : STA.b $0E
  JSR StretchMushroom_EmitPiece

  ; If stretch length < 4 px, we're done (no extended stem needed!)
  LDA.w SprMiscB, X : CMP.b #$04 : BCS .draw_stem
    RTS

.draw_stem
  ; Emit 1..3 tiled 8x8 stem segments + 1 root anchor between root (0,0) and cap!
  ; Number of intermediate segments = min(3, len / 8) -> stored in $02 (1..3)
  LSR #3
  BNE + : LDA.b #$01 : +
  CMP.b #$04 : BCC + : LDA.b #$03 : +
  STA.b $02 ; stem segment count (1..3)

  STZ.b $0E ; all stem pieces are 8x8
  LDA.w SprMiscA, X
  CMP.b #$02 : BCS .stem_horiz

  ; --- Vertical Stem (0=Up, 1=Down): X offset = +4 px centered ---
  LDA.b $05 : STA.b $0A
  LDA.b #$04 : STA.b $0C
  ; Root anchor at (4, 4)
  LDA.b #$8C : ORA.b $04 : STA.b $0B
  LDA.b #$04 : STA.b $0D
  JSR StretchMushroom_EmitPiece

  ; Tiled stem segments 1..$02 stepping by 7 px along direction
  LDA.b #$01 : STA.b $03 ; step index 1..count
.v_seg_loop
  LDA.b $03 : CMP.b #$01 : BNE .v_thin
    LDA.b #$8D : BRA .v_chr_ok ; medium stem near root
.v_thin
  LDA.b #$9C                   ; taut stretched tileable stem
.v_chr_ok
  ORA.b $04 : STA.b $0B
  ; offset = step * 7 (7, 14, 21)
  LDA.b $03 : ASL #3 : SEC : SBC.b $03 ; step * 7
  PHA
  LDA.w SprMiscA, X : BEQ .v_up
    ; Down: dy = 4 + step*7
    PLA : CLC : ADC.b #$04 : STA.b $0D
    BRA .v_emit
.v_up
    ; Up: dy = 4 - step*7
    PLA : EOR.b #$FF : INC A : CLC : ADC.b #$04 : STA.b $0D
.v_emit
  JSR StretchMushroom_EmitPiece
  INC.b $03
  LDA.b $03 : CMP.b $02 : BCC .v_seg_loop : BEQ .v_seg_loop
  RTS

.stem_horiz
  ; --- Horizontal Stem (2=Left H-flip, 3=Right): Y offset = +4 px centered ---
  LDA.b $05
  LDX.w $0FA0 ; restore sprite slot X (defensive; X already preserved)
  LDA.w SprMiscA, X : CMP.b #$02 : BNE .h_attr_ok
    LDA.b $05 : ORA.b #$40 : BRA .h_store_attr
.h_attr_ok
  LDA.b $05
.h_store_attr
  STA.b $0A

  LDA.b #$04 : STA.b $0D
  ; Root anchor at (4, 4)
  LDA.b #$8E : ORA.b $04 : STA.b $0B
  LDA.b #$04 : STA.b $0C
  JSR StretchMushroom_EmitPiece

  LDA.b #$01 : STA.b $03
.h_seg_loop
  LDA.b $03 : CMP.b #$01 : BNE .h_thin
    LDA.b #$8F : BRA .h_chr_ok
.h_thin
  LDA.b #$9E
.h_chr_ok
  ORA.b $04 : STA.b $0B
  LDA.b $03 : ASL #3 : SEC : SBC.b $03 ; step * 7
  PHA
  LDA.w SprMiscA, X : CMP.b #$02 : BEQ .h_left
    ; Right: dx = 4 + step*7
    PLA : CLC : ADC.b #$04 : STA.b $0C
    BRA .h_emit
.h_left
    ; Left: dx = 4 - step*7
    PLA : EOR.b #$FF : INC A : CLC : ADC.b #$04 : STA.b $0C
.h_emit
  JSR StretchMushroom_EmitPiece
  INC.b $03
  LDA.b $03 : CMP.b $02 : BCC .h_seg_loop : BEQ .h_seg_loop
  RTS
}

; Emit one OAM entry with true 9-bit X clipping & Y clamp ($F0).
; In: $06/$07 = root screen X16, $08/$09 = root screen Y16,
;     $0A = attr, $0B = chr, $0C = signed dx8, $0D = signed dy8, $0E = size ($00/$02),
;     Y = OAM byte offset. Advances Y by 4; preserves X.
StretchMushroom_EmitPiece:
{
  ; Sign-extend $0C -> 16-bit ($00/$01) and add $06/$07
  LDA.b $0C : BPL + : LDA.b #$FF : BRA ++ : + : LDA.b #$00 : ++ : STA.b $01
  LDA.b $0C : STA.b $00
  REP #$20
  LDA.b $06 : CLC : ADC.b $00 : STA.b $00 ; screen X16
  SEP #$20

  ; Sign-extend $0D -> 16-bit and add $08/$09 (NEVER 16-bit write $0F — $10 is GameMode!)
  LDA.b $0D : BPL + : LDA.b #$FF : BRA ++ : + : LDA.b #$00 : ++ : XBA
  LDA.b $0D
  REP #$20
  CLC : ADC.b $08
  PHA
  ; Check Y in [-16..239] via (Y + 16) < 256
  CLC : ADC.w #$0010 : CMP.w #$0100 : BCS .clip_16_pop

  ; Check X in [-16..255] via (X + 16) < 272 ($0110)
  LDA.b $00 : CLC : ADC.w #$0010 : CMP.w #$0110 : BCS .clip_16_pop
  PLA ; restore 16-bit screen Y into A
  SEP #$20
  STA.b $0F ; 8-bit store ONLY to $0F ($10 untouched!)

  ; Write OAM X, Y, CHR, ATTR
  LDA.b $00 : STA.b ($90), Y : INY
  LDA.b $0F : STA.b ($90), Y : INY
  LDA.b $0B : STA.b ($90), Y : INY
  LDA.b $0A : STA.b ($90), Y

  ; Write OAM High Table (size bit $02 | X bit 8)
  PHY
  TYA : LSR #2 : TAY
  LDA.b $01 : AND.b #$01 : ORA.b $0E : STA.b ($92), Y
  PLY : INY
  RTS

.clip_16_pop
  PLA
.clip_16
  SEP #$20
  LDA.b #$00 : STA.b ($90), Y : INY
  LDA.b #$F0 : STA.b ($90), Y : INY
  LDA.b #$00 : STA.b ($90), Y : INY
  LDA.b #$00 : STA.b ($90), Y
  PHY
  TYA : LSR #2 : TAY
  LDA.b #$00 : STA.b ($92), Y
  PLY : INY
  RTS
}

; ==============================================================================
; Slot-2 8-Stage Metered NMI 4BPP VRAM Streamer ($5800..$5BFF, same Bank $75)
; ==============================================================================

; Arms 8-stage 4BPP Slot-2 DMA on room/area entry or invalidation.
; Preserves full 16-bit A, X, Y, caller P, and DBR.
StretchMushroom_EnsureVramLoaded:
{
  PHP
  REP #$30
  PHA : PHX : PHY
  SEP #$30

  LDA.l $7E001B : BNE .indoors
    LDY.b #$00
    LDA.l $7E008A : TAX
    BRA .got_key
.indoors
  LDA.l $7E00A1 : AND.b #$01 : ORA.b #$80 : TAY
  LDA.l $7E00A0 : TAX

.got_key
  ; Defer/re-arm across vanilla Graphics_IncrementalVRAMUpload ($19 / $0412)
  LDA.l $7E0019 : BNE .arm
  LDA.l $7E0412 : BEQ +
  CMP.b #$10 : BCC .arm
+
  LDA.l StretchMushroom_VramState : BEQ .arm
  TXA : CMP.l StretchMushroom_LastArea : BNE .arm
  TYA : CMP.l StretchMushroom_LastInd : BNE .arm
.done
  REP #$30
  PLY : PLX : PLA
  PLP
  RTL

.arm
  TXA : STA.l StretchMushroom_LastArea
  TYA : STA.l StretchMushroom_LastInd
  LDA.b #$80 : STA.l StretchMushroom_VramState
  BRA .done
}

; Called from MidframeGuards_NmiDispatch ($008B25) when StretchMushroom_VramState < 0.
; Entry: M=8, X=16, DBR=$00, VMAIN=$80, DMA0=$1801.
; Exit : M=8, X=16, DBR=$00, $4304=#$7E, $4302=$0ADC; Carry SET if DMA ran.
StretchMushroom_NmiUpload:
{
  SEP #$20
  REP #$10

  ; Verify live context matches cached area/room
  LDA.b $1B : BNE .chk_uw
    LDA.l StretchMushroom_LastInd : BNE .abort_near
    LDA.b $8A : CMP.l StretchMushroom_LastArea : BNE .abort_near
    BRA .ctx_ok
.chk_uw
  LDA.b $A1 : AND.b #$01 : ORA.b #$80
  CMP.l StretchMushroom_LastInd : BNE .abort_near
  LDA.b $A0 : CMP.l StretchMushroom_LastArea : BNE .abort_near

.ctx_ok
  LDA.l StretchMushroom_VramState
  BPL .idle_near
  CMP.b #$88 : BCS .abort_near
  ; Defer across vanilla Graphics_IncrementalVRAMUpload ($19 / $0412)
  LDA.b $19 : BNE .yield_near
  LDA.w $0412 : BEQ +
  CMP.b #$10 : BCC .yield_near
+
  BRA .check_budget
.abort_near
  JMP .abort
.idle_near
  JMP .idle
.yield_near
  JMP .yield

.check_budget
  if defined("NMI_ARBITER_DEFINED")
    REP #$20
    LDA.w #256
    JSL NmiArbiter_TrySpend|$800000
    SEP #$20
    BCC +
      JMP .yield
    +
  endif

  PHX : PHY
  LDA.b #$80 : STA.w $2115
  LDA.b #StretchMushroom_GfxStart>>16 : STA.w $4304

  ; Stage s = StretchMushroom_VramState & #$07 (0..7)
  ; DMA source = StretchMushroom_GfxStart + (s * 256), VRAM word = $5800 + (s * 128)
  REP #$20
  LDA.w #$1801 : STA.w $4300
  LDA.l StretchMushroom_VramState : AND.w #$0007
  XBA                                      ; s << 8 ($0000..$0700)
  PHA
  CLC : ADC.w #StretchMushroom_GfxStart&$FFFF : STA.w $4302
  PLA
  LSR A                                    ; s << 7 ($0000..$0380)
  CLC : ADC.w #$5800 : STA.w $2116
  LDA.w #$0100 : STA.w $4305               ; 256 B linear burst
  SEP #$20
  LDA.b #$01 : STA.w $420B

  LDA.l StretchMushroom_VramState : INC A
  CMP.b #$88 : BCC +
    LDA.b #$01                             ; Stage 7 complete -> live!
  +
  STA.l StretchMushroom_VramState

  ; Restore animated BG DMA defaults for $008B5C
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20
  PLY : PLX
  SEC
  RTL

.abort
  LDA.b #$00 : STA.l StretchMushroom_VramState
.yield
.idle
  CLC
  RTL
}

; 2,048 bytes: 128x32 linear 4BPP sheet -> Slot 2 CHR $80..$BF ($5800..$5BFF)
StretchMushroom_GfxStart:
  incbin "Data/graphics/objects/mc_stretch_mushroom_4bpp.4bpp"
StretchMushroom_GfxEnd:

assert StretchMushroom_GfxEnd-StretchMushroom_GfxStart == $0800, "StretchMushroom 4BPP GFX must be 2048 bytes"
assert (StretchMushroom_GfxStart>>16) == ((StretchMushroom_GfxEnd-1)>>16), "StretchMushroom GFX crossed bank"

StretchMushroom_BankEnd:
print "StretchMushroom Bank $6F end PC: ", pc, " (", dec(StretchMushroom_BankEnd-StretchMushroom_BankStart), " bytes)"
assert pc() <= $6FC000, "StretchMushroom exceeded Bank $6F slice ($6FA900..$6FBFFF, d4_living_water at $6FC000)"
pullpc

; D1 crystal-switch colour hooks (routines above, Bank $6F).
pushpc
assert read1($008000) == $00 || read4($06B8D8) == $7EC172AF, "D1Peg SwitchSync site moved"
assert read1($008000) == $00 || read3($06B8DC) == $A80129, "D1Peg SwitchSync AND/TAY moved"
org $06B8D8 ; @hook module=Sprites name=D1Peg_SwitchSync kind=jsl target=D1Peg_SwitchSync expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=7
  JSL D1Peg_SwitchSync
  TAY
  NOP #2
  assert pc() == $06B8DF

assert read1($008000) == $00 || read4($0297A9) == $01C22A22, "D1Peg FinishUp flip moved"
org $0297A9 ; @hook module=Dungeons name=D1Peg_FinishFlip kind=jsl target=D1Peg_FinishFlip expected_m=8 expected_x=16 expected_exit_m=8 expected_exit_x=16 protected_size=4
  JSL D1Peg_FinishFlip
  assert pc() == $0297AD

assert read1($008000) == $00 || read4($02DB63) == $7EC1728F, "D1Peg EntryRestore site moved"
org $02DB63 ; @hook module=Dungeons name=D1Peg_EntryRestore kind=jsl target=D1Peg_EntryRestore expected_m=16 expected_x=8 expected_exit_m=16 expected_exit_x=8 protected_size=4
  JSL D1Peg_EntryRestore
  assert pc() == $02DB67
pullpc
