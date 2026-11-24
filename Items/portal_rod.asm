; =========================================================
; Portal Rod Item

; LinkState_UsingEther
org    $07A50F
RodAnimationTimer:
  db $03, $03, $05

LinkItem_PortalRod:
{
  BIT $3A : BVS .y_button_held
    LDA $6C : BNE .return
    JSR Link_CheckNewY_ButtonPress : BCC .return
      LDX.b #$00
      JSR LinkItem_EvaluateMagicCost : BCC .insufficient_mp
        LDA.b #$30 : JSR $802F    ; Sfx3
        JSL   LinkItem_FirePortal
        .y_button_held

        JSR $AE65 ; HaltLinkWhenUsingItems
        LDA.w $0FA6 : AND.b #$01 : INC A : STA.w $0307 ; 1=Orange(SP1 $02), 2=Blue(SP2 $04), N=0 Page0
        DEC $3D : BPL .return
        LDA $0300 : INC A : STA $0300 : TAX
        LDA RodAnimationTimer, X : STA $3D
        CPX.b #$03 : BNE .return
        STZ $0300
        STZ $5E
        STZ $3D
        LDA $0301 : AND.b #$FE : STA $0301

      .insufficient_mp
      LDA $3A : AND.b #$BF : STA $3A

  .return
  RTS
}

assert pc() <= $07A568

; Ancilla_CheckSpriteCollision
org $088DC3 ; @hook module=Items
JSL Ancilla_HandlePortalCollision : NOP

pullpc

; Guarded Portal Rod polish WRAM ($7ECF50..$7ECF57 inside UNUSED_7EC900)
if not(defined("PORTAL_POLISH_WRAM_DEFINED"))
  !PORTAL_POLISH_WRAM_DEFINED = 1
  Portal_WarpFxTimer   = $7ECF50 ; 1B: 16-frame warp sparkle burst countdown ($10..$00)
  Portal_WarpFxDstSlot = $7ECF51 ; 1B: destination portal slot (0..15, $FF = none)
  Portal_WarpFxColor   = $7ECF52 ; 1B: OAM palette/prio byte ($24 Blue / $22 Orange)
  Portal_ExitXLo       = $7ECF53 ; 1B: resolved safe exit X low byte
  Portal_ExitXHi       = $7ECF54 ; 1B: resolved safe exit X high byte
  Portal_ExitYLo       = $7ECF55 ; 1B: resolved safe exit Y low byte
  Portal_ExitYHi       = $7ECF56 ; 1B: resolved safe exit Y high byte
  Portal_WarpFxSrcSlot = $7ECF57 ; 1B: source portal slot (0..15, $FF = none)
endif

LinkItem_FirePortal:
{
  LDA.b #$03
  JSL   Sprite_SpawnDynamically : BPL .continue
    ; No free slot: the cast already paid, so give the magic back.
    JSL PortalRod_RefundCast
    RTL
  .continue

  ; Bit 1 of the bolt's SprMiscA keeps the pre-cast selector, so a fizzle can
  ; restore it exactly (the empty-pair reset below may also change it).
  LDA.w $0FA6 : AND.b #$01 : ASL A : STA.w SprMiscA, Y

  PHX
  ; A room change can leave the last color selected after every portal is gone.
  ; Start an empty pair with blue; only accepted live portals and bolts still
  ; in flight preserve the turn. The allocator clears the new slot's subtype
  ; and action, so this scan excludes it.
  LDX.b #$0F
  .find_live_portal
    LDA.w SprState, X : CMP.b #$09 : BNE .next_portal
    LDA.w SprType, X : CMP.b #$03 : BNE .next_portal
    LDA.w SprSubtype, X : CMP.b #$01 : BEQ .toggle_color
                         CMP.b #$02 : BEQ .toggle_color
    LDA.w SprAction, X : CMP.b #!PortalShotAction : BEQ .toggle_color
  .next_portal
    DEX : BPL .find_live_portal
  STZ.w $0FA6
  .toggle_color
  LDA   $7E0FA6 : BEQ .spawn_blue
    STZ.w $0FA6
    BRA .spawn_bolt
  .spawn_blue
  LDA #$01 : STA $7E0FA6
  .spawn_bolt

  TYX
  ; The bolt starts on Link and flies in his facing direction (sprite action
  ; PortalShot). The portal opens where it lands.
  LDA.b $22 : STA.w SprX, X
  LDA.b $23 : STA.w SprXH, X
  LDA.b $20 : STA.w SprY, X
  LDA.b $21 : STA.w SprYH, X
  LDA.b $2F : LSR A : AND.b #$03 : STA.w SprMiscC, X
  LDA.w $0FA6 : ORA.w SprMiscA, X : STA.w SprMiscA, X
  LDA.w $0FA6 : BNE .blue_frame
    LDA.b #$02
  .blue_frame
  AND.b #$02 : STA.w SprFrame, X ; blue (1) -> frame 0, orange (0) -> frame 2
  STZ.w SprGfx, X
  STZ.w PortalShot_Dist, X
  LDA.b #!PortalShotAction : STA.w SprAction, X
  ; This is Link's cast, not a child of the allocator's source sprite slot.
  LDA.b $EE : STA.w SprFloor, X
  STZ.w SprYRound, X : STZ.w SprXRound, X
  ; Dynamic spawning skips Prep; keep this portal active off camera too.
  LDA.w SprDefl, X : ORA.b #$80 : STA.w SprDefl, X
  ; Sprite_SpawnDynamically does not run Sprite_Portal_Prep, so set its
  ; bulletproof byte here: ancillae then pass over the portal instead of
  ; hitting it (runtime: $0BA0 was $00 on Portal Rod portals).
  LDA.b #$FF : STA.w SprBulletproof, X
  PLX

  .return
  ; Delay the spin attack for some amount of time?
  LDA RodAnimationTimer : STA $3D
  STZ $2E
  STZ $0300 : STZ $0301
  LDA.b #$01 : TSB $0301
  RTL
}

; Return one Portal Rod cast (magic cost index $00) to the meter.
; Preserves X/Y. Clobbers A and $00. Caps at a full meter ($80) in case a
; magic jar was picked up while the bolt was in flight.
PortalRod_RefundCast:
{
  PHX
  LDX.b #$00
  JSL Refund_Magic
  LDA.l $7EF36E : CMP.b #$81 : BCC .in_range
    LDA.b #$80 : STA.l $7EF36E
  .in_range
  PLX
  RTL
}

pushpc

org $02FF6E
Overworld_OperateCameraScroll_Long:
{
  PHB : PHK : PLB

  JSR $BB90

  PLB

  RTL
}

Overworld_ScrollMap_Long:
{
  PHB : PHK : PLB
  JSR $F273
  PLB

  RTL
}

pullpc

ScrollToPortal:
{
  REP #$20

  STZ $00
  STZ $02

  LDA $22 : CMP $7EC186 : BEQ .set_x : BCC .x_low
    DEC $02
    DEC A : CMP $7EC186 : BEQ .set_x
    DEC $02
    DEC A
    BRA .set_x
  .x_low

  INC $02
  INC A : CMP $7EC186 : BEQ .set_x
  INC $02
  INC A

  .set_x

  STA $22

  LDA $20 : CMP $7EC184 : BEQ .set_y : BCC .y_low
    DEC $00
    DEC A : CMP $7EC184 : BEQ .set_y
    DEC $00
    DEC A
    BRA .set_y
  .y_low

  INC $00
  INC A : CMP $7EC184 : BEQ .set_y
  INC $00
  INC A

  .set_y

  STA $20
  CMP $7EC184 : BNE .delay_advance
    LDA $22 : CMP $7EC186 : BNE .delay_advance
      INC $B0
      STZ $46
  .delay_advance

  SEP #$20

  LDA $00 : STA $30
  LDA $02 : STA $31

  JSL Overworld_OperateCameraScroll_Long ; $13B90 IN ROM

  LDA $0416 : BEQ .exit
    JSL Overworld_ScrollMap_Long ; $17273 IN ROM
  .exit

  RTL
}

; Portal Rod bolt flight (portal sprite action 7), one frame. Entry X = slot,
; M/X 8-bit. Returns carry set when the bolt landed and the caller must run
; StateHandler; carry clear while flying or after a fizzle. Pits and water pass under it; any other tile
; at its leading edge stops it. It then opens the portal on the last position
; where Link's whole body (and the portal's own tile) is on safe floor. With
; no such position on the path it fizzles and refunds the cast.
PortalShot_Fly:
{
  PHB : PHK : PLB
  LDA.w SprMiscC, X : BEQ .move_up
    DEC A : BEQ .move_down
    DEC A : BEQ .move_left
  ; .move_right
    LDA.w SprX, X : CLC : ADC.b #!PortalShotSpeed : STA.w SprX, X
    LDA.w SprXH, X : ADC.b #$00 : STA.w SprXH, X
    BRA .moved
  .move_up
    LDA.w SprY, X : SEC : SBC.b #!PortalShotSpeed : STA.w SprY, X
    LDA.w SprYH, X : SBC.b #$00 : STA.w SprYH, X
    BRA .moved
  .move_down
    LDA.w SprY, X : CLC : ADC.b #!PortalShotSpeed : STA.w SprY, X
    LDA.w SprYH, X : ADC.b #$00 : STA.w SprYH, X
    BRA .moved
  .move_left
    LDA.w SprX, X : SEC : SBC.b #!PortalShotSpeed : STA.w SprX, X
    LDA.w SprXH, X : SBC.b #$00 : STA.w SprXH, X
  .moved
  LDA.w PortalShot_Dist, X : CLC : ADC.b #!PortalShotSpeed : STA.w PortalShot_Dist, X

  ; Leading edge of Link's body box in the flight direction.
  LDY.w SprMiscC, X
  LDA.w .lead_x, Y : STA.b $06
  LDA.w .lead_y, Y : STA.b $07
  JSR PortalShot_ProbeTile
  JSL Portal_IsPassableLead_Long : BCS .passable
    JMP .stop
  .passable

  ; Second shot (orange, with a live blue): keep the pair where
  ; Portal_CheckWarpContext can warp both ways. SprMiscA bit 2 = the bolt has
  ; been inside that window. Before it gets there the flight is unchanged; on
  ; the first step inside, spots recorded outside are dropped; once it leaves,
  ; it stops and opens on the last safe spot that was inside.
  LDA.w SprMiscA, X : AND.b #$01 : BNE .window_ok
  LDY.w BlueSpriteIndex : CPY.b #$10 : BCS .window_ok
  LDA.w SprType, Y : CMP.b #$03 : BNE .window_ok
  LDA.w SprState, Y : CMP.b #$09 : BNE .window_ok
  LDA.w SprSubtype, Y : CMP.b #$02 : BNE .window_ok
  JSR PortalShot_InPairWindow : BCS .in_window
    LDA.w SprMiscA, X : AND.b #$04 : BEQ .window_ok
    JMP .stop
  .in_window
  LDA.w SprMiscA, X : AND.b #$04 : BNE .window_ok
    LDA.w SprMiscA, X : ORA.b #$04 : STA.w SprMiscA, X
    LDA.w PortalShot_Dist, X : AND.b #$7F : STA.w PortalShot_Dist, X
  .window_ok

  ; Too close to Link would overlap and warp at once (old fixed offsets).
  LDY.w SprMiscC, X
  LDA.w PortalShot_Dist, X : AND.b #$7F : CMP.w .min_distance, Y : BCC .check_range
  LDY.b #9 ; PortalSafeOffsets_X/Y entries - 1
  .next_safe_probe
    PHY
    LDA.w PortalSafeOffsets_X, Y : STA.b $06
    LDA.w PortalSafeOffsets_Y, Y : STA.b $07
    JSR PortalShot_ProbeTile
    PLY
    JSL Portal_IsSafeFloor_Long : BCC .check_range
    DEY : BPL .next_safe_probe
  LDA.w SprX, X  : STA.w PortalShot_SafeX, X
  LDA.w SprXH, X : STA.w PortalShot_SafeXH, X
  LDA.w SprY, X  : STA.w PortalShot_SafeY, X
  LDA.w SprYH, X : STA.w PortalShot_SafeYH, X
  LDA.w PortalShot_Dist, X : ORA.b #$80 : STA.w PortalShot_Dist, X

  .check_range
  LDA.w PortalShot_Dist, X : AND.b #$7F : CMP.b #!PortalShotRange : BCS .stop
    PLB
    CLC
    RTL

  .stop
  LDA.w PortalShot_Dist, X : BMI .land
    ; Fizzle: no safe floor on the path. Give back this cast's turn and magic.
    LDA.b #$3C : STA.w $012E ; SFX2.3C error beep
    STZ.w SprState, X
    LDA.w SprMiscA, X : LSR A : AND.b #$01 : STA.w $0FA6
    JSL PortalRod_RefundCast
    PLB
    CLC
    RTL
  .land
  LDA.w PortalShot_SafeX, X  : STA.w SprX, X
  LDA.w PortalShot_SafeXH, X : STA.w SprXH, X
  LDA.w PortalShot_SafeY, X  : STA.w SprY, X
  LDA.w PortalShot_SafeYH, X : STA.w SprYH, X
  ; Accept with this bolt's own color: later casts may have toggled $0FA6.
  LDA.w SprMiscA, X : AND.b #$01 : STA.w $0FA6 : BEQ .orange_frame
    STZ.w SprFrame, X
    BRA .landed
  .orange_frame
  LDA.b #$02 : STA.w SprFrame, X
  .landed
  PLB
  SEC ; caller runs StateHandler
  RTL

  ; Indexed by direction: up, down, left, right.
  .lead_x
    db 8, 8, 1, 14
  .lead_y
    db 9, 22, 16, 16
  .min_distance
    db 20, 32, 20, 20
}

; Portal tile (as RejectOnTileCollision checks it) plus Link's body box.
PortalSafeOffsets_X:
  db 0, 1, 8, 14, 1, 8, 14, 1, 8, 14
PortalSafeOffsets_Y:
  db 0, 9, 9, 9, 16, 16, 16, 22, 22, 22

; Tile attribute at (SprX + $06, SprY + $07) on this sprite's floor.
; Returns A = attribute. Preserves X/Y; clobbers $00-$05.
PortalShot_ProbeTile:
{
  PHY
  LDA.w SprY, X : CLC : ADC.b $07 : STA.b $00
  LDA.w SprYH, X : ADC.b #$00 : STA.b $01
  LDA.w SprX, X : CLC : ADC.b $06 : STA.b $02
  LDA.w SprXH, X : ADC.b #$00 : STA.b $03
  LDA.w SprFloor, X : JSL Sprite_GetTileAttr
  PLY
  LDA.w $0FA5
  RTS
}

; Carry set when bolt X and live portal Y pass Portal_CheckWarpContext in both
; directions, with Link standing on the source portal: same 256px pages, and
; target - camera inside [0,$F1) on X and [0,$D1) on Y. The camera for Link at
; p is the native scroll's resting point: E + (p & mask) + off - trigger - 1,
; clamped to the room/area bounds (Underworld_HandleCamera,
; Overworld_OperateCameraScroll). Floor is not checked: the flight cannot
; change it. Entry M=8/X=8; preserves X/Y; clobbers A and $00-$0F.
PortalShot_InPairWindow:
{
  LDA.w SprXH, X : CMP.w SprXH, Y : BNE .other_page
  LDA.w SprYH, X : CMP.w SprYH, Y : BEQ .same_page
  .other_page
    CLC
    RTS
  .same_page
  PHX
  LDA.b $1B : BEQ .overworld
    LDX.b $A6
    REP #$20
    LDA.w $0608, X : STA.b $02
    LDA.w $060C, X : STA.b $04
    SEP #$20
    LDX.b $A7
    REP #$20
    LDA.w $0600, X : STA.b $06
    LDA.w $0604, X : STA.b $08
    LDA.w #$01FF : STA.b $00
    BRA .bounds_set
  .overworld
    REP #$20
    LDA.w $0604 : STA.b $02
    LDA.w $0606 : STA.b $04
    LDA.w $0600 : STA.b $06
    LDA.w $0602 : STA.b $08
    LDA.w #$FFFF : STA.b $00
  .bounds_set
  SEP #$20
  PLX

  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20 : STA.b $0A : SEP #$20
  LDA.w SprXH, Y : XBA : LDA.w SprX, Y
  REP #$20 : STA.b $0C
  LDA.b $0A : JSR .cam_x : STA.b $0E
  LDA.b $0C : SEC : SBC.b $0E : CMP.w #$00F1 : BCS .out16
  LDA.b $0C : JSR .cam_x : STA.b $0E
  LDA.b $0A : SEC : SBC.b $0E : CMP.w #$00F1 : BCS .out16
  SEP #$20

  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20 : STA.b $0A : SEP #$20
  LDA.w SprYH, Y : XBA : LDA.w SprY, Y
  REP #$20 : STA.b $0C
  LDA.b $0A : JSR .cam_y : STA.b $0E
  LDA.b $0C : SEC : SBC.b $0E : CMP.w #$00D1 : BCS .out16
  LDA.b $0C : JSR .cam_y : STA.b $0E
  LDA.b $0A : SEC : SBC.b $0E : CMP.w #$00D1 : BCS .out16
  SEP #$20
  SEC
  RTS
  .out16
  SEP #$20
  .out
  CLC
  RTS

  ; M=16. In: A = portal X. Out: A = $E2 with Link resting there.
  .cam_x
  AND.b $00 : CLC : ADC.w #$0008 : SEC : SBC.w $061C : DEC A : CLC : ADC.b $E2
  CMP.b $02 : BCS .x_above_min
    LDA.b $02
  .x_above_min
  CMP.b $04 : BCC .x_below_max
    LDA.b $04
  .x_below_max
  RTS

  ; M=16. In: A = portal Y. Out: A = $E8 with Link resting there.
  .cam_y
  AND.b $00 : CLC : ADC.w #$000C : SEC : SBC.w $0618 : DEC A : CLC : ADC.b $E8
  CMP.b $06 : BCS .y_above_min
    LDA.b $06
  .y_above_min
  CMP.b $08 : BCC .y_below_max
    LDA.b $08
  .y_below_max
  RTS
}

pushpc
org $66F000 ; @manifest-org-bank=$66
PortalRod_Bank66Start:

PortalResolve_DirBit:
  db $01, $02, $04, $08

; Carry set if tile attribute A is safe walkable ground for portal placement
; and Link exit landing. UW allows normal/shallow/ice/switches/grass/$48/$4A;
; OW allows normal/shallow/grass($40)/$48/$4A. Rejects deep water ($08), pits
; ($20/$B0-$BD), spikes ($0D/$44), hot floor ($DE), sea currents ($68-$6F), walls.
; Entry/Exit: M=8, X=8, any DBR. Preserves A, X, Y, DBR.
Portal_IsSafeFloor:
{
  PHY
  TAY
  LDA.b $1B : BEQ .overworld
  TYA
  BEQ .safe
  CMP.b #$09 : BEQ .safe ; shallow water
  CMP.b #$0E : BEQ .safe ; ice
  CMP.b #$0F : BEQ .safe ; ice variant
  CMP.b #$23 : BEQ .safe ; floor switches
  CMP.b #$24 : BEQ .safe
  CMP.b #$25 : BEQ .safe
  CMP.b #$3B : BEQ .safe
  CMP.b #$40 : BEQ .safe ; grass
  CMP.b #$48 : BEQ .safe
  CMP.b #$4A : BEQ .safe
  BRA .unsafe
.overworld
  TYA
  BEQ .safe              ; walkable ground / sand / bridge
  CMP.b #$09 : BEQ .safe ; shallow water
  CMP.b #$40 : BEQ .safe ; thick grass
  CMP.b #$48 : BEQ .safe ; diggable ground
  CMP.b #$4A : BEQ .safe ; walkable ground variant
.unsafe
  TYA
  PLY
  CLC
  RTS
.safe
  TYA
  PLY
  SEC
  RTS
}

; Long wrapper for Bank $2B PortalShot_Fly & Bank $31 RejectOnTileCollision.
; Entry/Exit: M=8, X=8, any DBR. Preserves A, X, Y, DBR.
Portal_IsSafeFloor_Long:
{
  JSR Portal_IsSafeFloor
  RTL
}

; Carry set if bolt/ancilla can pass over tile attribute A (safe floor OR
; fly-over hazards/voids: deep water $08, spikes $0D, pit $20, cactus $44,
; hot floor $DE, UW minecart tracks $B0-$BD). Preserves A, X, Y, DBR.
Portal_IsPassableLead:
{
  JSR Portal_IsSafeFloor : BCS .passable
  CMP.b #$08 : BEQ .passable ; deep water
  CMP.b #$0D : BEQ .passable ; spikes
  CMP.b #$20 : BEQ .passable ; pit
  CMP.b #$44 : BEQ .passable ; OW cactus
  CMP.b #$DE : BEQ .passable ; UW hot floor
  CMP.b #$B0 : BCC .blocked
  CMP.b #$BE : BCC .passable ; UW minecart tracks / track pits
.blocked
  CLC
  RTS
.passable
  SEC
  RTS
}

; Long wrapper for Bank $2B PortalShot_Fly. Preserves A, X, Y, DBR.
Portal_IsPassableLead_Long:
{
  JSR Portal_IsPassableLead
  RTL
}

; Ancilla collision with Sprite_Portal ($03):
;   - Non-portal sprites restore vanilla `LDA.w SprTileDie, Y : AND.b #$08`.
;   - Live portals (subtype 1/2) on the same floor/page warp the ancilla to
;     the counterpart +16px along (1) ancilla dir ($0C72,X & 3), (2) dest cast
;     exit (SprMiscC,Y ^ 1), or (3) open cardinal, falling back to portal XY.
;   - Preserves X, Y, DP $00-$0F, DBR=$08, M=8/X=8; exits A=0 (Z=1) on portal.
Ancilla_HandlePortalCollision:
{
  LDA.w $0E20, Y : CMP.b #$03 : BEQ .is_portal_sprite
    ; Restore arrow deflection sprite code from $088DC3
    LDA.w SprTileDie, Y : AND.b #$08
    RTL

  .is_portal_sprite
    LDA.w SprSubtype, Y : CMP.b #$01 : BEQ .is_portal
                          CMP.b #$02 : BEQ .is_portal
      ; Flying bolt (subtype 0): keep Z=1 pass-through without warping.
      LDA.b #$00
      RTL

    .is_portal
    LDA.w SprFloor, Y : CMP.w $0C7C, X : BEQ .layer_ok
      LDA.b #$00
      RTL

    .layer_ok
    PHB : LDA.b #$00 : PHA : PLB ; mirror WRAM $0000-$1FFF regardless of caller DBR
    PHY
    REP #$20
    LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
    LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
    SEP #$20

    LDA.w SprXH, Y : STA.b $0C
    LDA.w SprYH, Y : STA.b $0D
    LDA.w $0C72, X : AND.b #$03 : STA.b $0F ; ancilla travel direction

    LDA.w SprSubtype, Y : CMP.b #$01 : BEQ .from_orange
      LDY.w $0633 : LDA.b #$01 : BRA .check_counterpart
    .from_orange
      LDY.w $0632 : LDA.b #$02

    .check_counterpart
    CPY.b #$10 : BCS .done
    CMP.w SprSubtype, Y : BNE .done
    LDA.w $0E20, Y : CMP.b #$03 : BNE .done
    LDA.w SprState, Y : CMP.b #$09 : BCC .done
    LDA.w SprFloor, Y : CMP.w $0C7C, X : BNE .done
    LDA.w SprXH, Y : CMP.b $0C : BNE .done
    LDA.w SprYH, Y : CMP.b $0D : BNE .done

    ; Try 16px exit offsets in priority order: ancilla travel -> dest ^ 1 -> 0..3.
    STZ.b $0E
    LDA.b $0F
    JSR .try_anc_dir : BCS .apply_exit
    LDA.w SprMiscC, Y : EOR.b #$01 : AND.b #$03
    JSR .try_anc_dir : BCS .apply_exit
    STZ.b $0D
    .anc_fallback
      LDA.b $0D
      JSR .try_anc_dir : BCS .apply_exit
      INC.b $0D
      LDA.b $0D : CMP.b #$04 : BCC .anc_fallback

    LDA.w SprX, Y  : STA.b $08
    LDA.w SprXH, Y : STA.b $09
    LDA.w SprY, Y  : STA.b $0A
    LDA.w SprYH, Y : STA.b $0B

    .apply_exit
    LDA.b $08 : STA.w ANC0XL, X
    LDA.b $09 : STA.w ANC0XH, X
    LDA.b $0A : STA.w ANC0YL, X
    LDA.b $0B : STA.w ANC0YH, X
    LDA.b #$30 : STA.w $012F ; SFX3.$30 portal warp chime

    .done
    REP #$20
    PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
    PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
    SEP #$20
    PLY
    PLB
    ; Z set: skip the deflection branch at $088DC8. The portal's bulletproof
    ; byte ($0BA0 = $FF) then makes vanilla report no collision: the arrow
    ; keeps flying, moved when a valid counterpart exists and unchanged
    ; otherwise (Discord 2025-01-10).
    LDA.b #$00
    RTL

  .try_anc_dir
  PHX
  AND.b #$03 : TAX
  LDA.l PortalResolve_DirBit, X : BIT.b $0E : BNE .anc_fail
  ORA.b $0E : STA.b $0E
  TXA
  JSR Portal_OffsetCandidate16 : BCC .anc_fail
  LDA.b $0A : CLC : ADC.b #$04 : STA.b $00
  LDA.b $0B : ADC.b #$00 : STA.b $01
  LDA.b $08 : CLC : ADC.b #$04 : STA.b $02
  LDA.b $09 : ADC.b #$00 : STA.b $03
  LDA.w SprFloor, Y : JSL Sprite_GetTileAttr
  LDA.w $0FA5 : JSR Portal_IsPassableLead : BCC .anc_fail
    PLX
    SEC
    RTS
  .anc_fail
  PLX
  CLC
  RTS
}

; Compute +-16px candidate exit from portal slot Y in direction A (0=U,1=D,2=L,3=R).
; Entry: M=8, X=8, DBR < $40 (e.g. $00), Y=portal slot. Preserves X, Y.
; Exit: $08/$09 = tx, $0A/$0B = ty; C=1 if same 256px pages as SprXH,Y / SprYH,Y.
Portal_OffsetCandidate16:
{
  PHX
  AND.b #$03 : TAX
  LDA.w SprX, Y  : CLC : ADC.l .dx_lo, X : STA.b $08
  LDA.w SprXH, Y : ADC.l .dx_hi, X : STA.b $09
  CMP.w SprXH, Y : BNE .bad_page
  LDA.w SprY, Y  : CLC : ADC.l .dy_lo, X : STA.b $0A
  LDA.w SprYH, Y : ADC.l .dy_hi, X : STA.b $0B
  CMP.w SprYH, Y : BNE .bad_page
  PLX
  SEC
  RTS
.bad_page
  PLX
  CLC
  RTS
.dx_lo : db $00, $00, $F0, $10
.dx_hi : db $00, $00, $FF, $00
.dy_lo : db $F0, $10, $00, $00
.dy_hi : db $FF, $00, $00, $00
}

; Resolve directional, wall-safe 16px exit around destination portal Y.
; Priority: (1) SprMiscC, Y ^ 1 (opposite cast dir), (2) ($2F >> 1) & 3, (3) 0..3.
; Stores final exit to Portal_ExitXLo/Hi ($7ECF53..$54) & Portal_ExitYLo/Hi ($7ECF55..$56).
; Entry: M/X=8, any DBR, X=source slot, Y=dest slot. Preserves X, Y, DBR. Clobbers A, $00-$0F.
Portal_ResolveExitPos:
{
  PHB : LDA.b #$00 : PHA : PLB ; mirror WRAM $0000-$1FFF regardless of caller DBR
  PHX
  STZ.b $0E ; bitmask of tried directions

  LDA.w SprMiscC, Y : EOR.b #$01 : AND.b #$03
  JSR .try_dir : BCS .found

  LDA.b $2F : LSR A : AND.b #$03
  JSR .try_dir : BCS .found

  STZ.b $0D
  .fallback_dirs
    LDA.b $0D
    JSR .try_dir : BCS .found
    INC.b $0D
    LDA.b $0D : CMP.b #$04 : BCC .fallback_dirs

  ; All 4 exits blocked/off-context -> fall back to destination portal center
  LDA.w SprX, Y  : STA.l Portal_ExitXLo
  LDA.w SprXH, Y : STA.l Portal_ExitXHi
  LDA.w SprY, Y  : STA.l Portal_ExitYLo
  LDA.w SprYH, Y : STA.l Portal_ExitYHi
  PLX
  PLB
  RTS

  .found
  LDA.b $08 : STA.l Portal_ExitXLo
  LDA.b $09 : STA.l Portal_ExitXHi
  LDA.b $0A : STA.l Portal_ExitYLo
  LDA.b $0B : STA.l Portal_ExitYHi
  PLX
  PLB
  RTS

  .try_dir
  AND.b #$03 : TAX
  LDA.l PortalResolve_DirBit, X : BIT.b $0E : BNE .dir_fail
  ORA.b $0E : STA.b $0E
  TXA
  JSR Portal_OffsetCandidate16 : BCC .dir_fail

  REP #$20
  LDA.b $08 : SEC : SBC.b $E2 : CMP.w #$00F1 : BCS .dir_fail16
  LDA.b $0A : SEC : SBC.b $E8 : CMP.w #$00D1 : BCS .dir_fail16
  SEP #$20

  LDX.b #9
  .probe
    LDA.b $0A : CLC : ADC.l PortalSafeOffsets_Y, X : STA.b $00
    LDA.b $0B : ADC.b #$00 : STA.b $01
    LDA.b $08 : CLC : ADC.l PortalSafeOffsets_X, X : STA.b $02
    LDA.b $09 : ADC.b #$00 : STA.b $03
    LDA.w SprFloor, Y : JSL Sprite_GetTileAttr
    LDA.w $0FA5 : JSR Portal_IsSafeFloor : BCC .dir_fail
    DEX : BPL .probe
  SEC
  RTS

  .dir_fail16
  SEP #$20
  .dir_fail
  CLC
  RTS
}

; Shared Dungeon/OW Link warp execution called from Bank $31 after counterpart
; & warp-context validation. Resolves safe directional exit, arms $40 cooldown on
; both portals, plays SFX2.$34, arms 16f sparkle burst, and initiates transport.
; Entry: M/X=8, any DBR, X=source slot, Y=validated counterpart slot. Preserves X, Y, DBR.
Portal_PrepareWarp_Long:
{
  PHB : LDA.b #$00 : PHA : PLB ; mirror WRAM $0000-$1FFF regardless of caller DBR
  JSR Portal_ResolveExitPos
  LDA.b #$40 : STA.w SprTimerD, X : STA.w SprTimerD, Y
  LDA.b #$34 : STA.w $012E ; SFX2.$34 Teleport (avoids Module07_14 $012F clobber)
  LDA.b #$10 : STA.l Portal_WarpFxTimer
  TYA : STA.l Portal_WarpFxDstSlot
  TXA : STA.l Portal_WarpFxSrcSlot
  LDA.w SprSubtype, Y : CMP.b #$02 : BEQ .blue_fx
    LDA.b #$22
    BRA .store_fx_color
  .blue_fx
    LDA.b #$24
  .store_fx_color
  STA.l Portal_WarpFxColor

  LDA.b $1B : BEQ .overworld
    ; Recover in the current quarter/layer, never the room-entry quarter.
    ; Native cache capture preserves X/Y/DB and returns with M=8.
    JSL $01FF28 ; CacheCameraProperties
    LDA.l Portal_ExitYLo : STA.l $7EC184
    LDA.l Portal_ExitYHi : STA.l $7EC185
    LDA.l Portal_ExitXLo : STA.l $7EC186
    LDA.l Portal_ExitXHi : STA.l $7EC187
    STZ.b $B0 ; Begin native Module07_14 at its camera-recovery stage.
    LDA.b #$14 : STA.b $11
    PLB
    RTL
  .overworld
    LDA.l Portal_ExitYLo : STA.b $20
    LDA.l Portal_ExitYHi : STA.b $21
    LDA.l Portal_ExitXLo : STA.b $22
    LDA.l Portal_ExitXHi : STA.b $23
    LDA.b #$01 : STA.b $5D
    PLB
    RTL
}

; Draws Action 7 flying bolt (2 pre-allocated 8x8 OAM slots at ($90)/($92)):
;   OAM #0 (8x8, size 0): spinning mini-vortex/orb $D7 <-> $C3 with 90-deg flips
;   OAM #1 (8x8, size 0): trailing sparkle cluster $CF <-> $C7 with +-2px shimmer
; Entry: M/X=8, any DBR, X=sprite slot, $00-$03=screen XY, $90/$92=OAM buffer. Preserves X, DBR.
PortalShot_Draw_Long:
{
  PHB : LDA.b #$00 : PHA : PLB ; mirror WRAM $0000-$1FFF regardless of caller DBR
  PHX

  LDA.w SprMiscA, X : AND.b #$01 : BEQ .orange_pal
    LDA.b #$24
    BRA .pal_ready
  .orange_pal
    LDA.b #$22
  .pal_ready
  STA.b $06

  LDA.b $1A : LSR #2 : AND.b #$03 : TAX
  LDA.l .spin_flips, X : ORA.b $06 : STA.b $07
  TXA : AND.b #$01 : TAX
  LDA.l .orb_tiles, X : STA.b $08
  LDA.l .spark_tiles, X : STA.b $09

  ; OAM #0: centered 8x8 spinning orb at ($00 + 4, $02 + 4)
  LDY.b #$00
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0004 : STA.b $0C
  STA ($90), Y
  AND.w #$0100 : STA.b $0E
  INY
  LDA.b $02 : CLC : ADC.w #$0004 : STA ($90), Y
  CLC : ADC.w #$0008 : CMP.w #$0100
  SEP #$20
  BCC .orb_y_ok
    LDA.b #$F0 : STA ($90), Y
    BRA .orb_xy_done
  .orb_y_ok
  REP #$20
  LDA.b $0C : CLC : ADC.w #$0008 : CMP.w #$0108
  SEP #$20
  BCC .orb_xy_done
    LDA.b #$F0 : STA ($90), Y
  .orb_xy_done
  INY : LDA.b $08 : STA ($90), Y
  INY : LDA.b $07 : STA ($90), Y
  LDY.b #$00 : LDA.b $0F : STA ($92), Y

  ; OAM #1: 8x8 trailing spark opposite flight dir SprMiscC, X
  PLX : PHX
  LDA.w SprMiscC, X : AND.b #$03 : ASL A : TAX
  LDA.b $1A : AND.b #$02 : BEQ .shim0
    INX
  .shim0
  LDA.l .trail_dx, X : STA.b $04
  BPL + : LDA.b #$FF : BRA ++ : + : LDA.b #$00 : ++ : STA.b $05
  LDA.l .trail_dy, X : STA.b $0A
  BPL + : LDA.b #$FF : BRA ++ : + : LDA.b #$00 : ++ : STA.b $0B

  LDY.b #$04
  REP #$20
  LDA.b $00 : CLC : ADC.b $04 : STA.b $0C
  STA ($90), Y
  AND.w #$0100 : STA.b $0E
  INY
  LDA.b $02 : CLC : ADC.b $0A : STA ($90), Y
  CLC : ADC.w #$0008 : CMP.w #$0100
  SEP #$20
  BCC .spark_y_ok
    LDA.b #$F0 : STA ($90), Y
    BRA .spark_xy_done
  .spark_y_ok
  REP #$20
  LDA.b $0C : CLC : ADC.w #$0008 : CMP.w #$0108
  SEP #$20
  BCC .spark_xy_done
    LDA.b #$F0 : STA ($90), Y
  .spark_xy_done
  INY : LDA.b $09 : STA ($90), Y
  INY : LDA.b $07 : STA ($90), Y
  LDY.b #$01 : LDA.b $0F : STA ($92), Y

  PLX
  PLB
  RTL

  .spin_flips  : db $00, $40, $C0, $80
  .orb_tiles   : db $D7, $C3
  .spark_tiles : db $CF, $C7
  .trail_dx    : db $02, $06, $02, $06, $0C, $0C, $FC, $FC
  .trail_dy    : db $0C, $0C, $FC, $FC, $02, $06, $02, $06
}

; Draws 4 diagonal 8x8 spr07 sparkles ($C7/$F9) via Region C ($0DBA88) on the
; destination portal while Portal_WarpFxTimer > 0.
; Entry: M/X=8, X=sprite slot, $00-$03=screen XY. Preserves X, DBR.
Portal_DrawWarpBurst_Long:
{
  PHB : LDA.b #$00 : PHA : PLB ; mirror WRAM $0000-$1FFF regardless of caller DBR
  LDA.l Portal_WarpFxTimer : BEQ .early_exit
  TXA : CMP.l Portal_WarpFxDstSlot : BNE .early_exit
  LDA.w SprAction, X : CMP.b #!PortalShotAction : BNE .active_portal
    LDA.b #$00 : STA.l Portal_WarpFxTimer
  .early_exit
    PLB
    RTL
  .active_portal
  PHX

  ; Radius r = ((16 - timer) >> 1) + 4 (4..11 px)
  LDA.b #$10 : SEC : SBC.l Portal_WarpFxTimer : LSR A : CLC : ADC.b #$04 : STA.b $04
  LDA.l Portal_WarpFxTimer : CMP.b #$08 : BCS .early
    LDA.b #$F9
    BRA .tile_ok
  .early
    LDA.b #$C7
  .tile_ok
  STA.b $05
  LDA.l Portal_WarpFxColor : AND.b #$0E : ORA.b #$30 : STA.b $06

  LDA.b #$10 : JSL $0DBA88 ; OAM_AllocateFromRegionC (4 slots; preserves $00-$0B, X)

  LDX.b #$03
  .corner_loop
    LDA.b $04 : STA.b $08 : STZ.b $09
    TXA : AND.b #$01 : BNE .pos_x
      REP #$20
      LDA.b $00 : CLC : ADC.w #$0004 : SEC : SBC.b $08
      BRA .x_done
    .pos_x
      REP #$20
      LDA.b $00 : CLC : ADC.w #$0004 : CLC : ADC.b $08
    .x_done
    STA.b $0A
    AND.w #$0100 : STA.b $0E
    SEP #$20

    TXA : AND.b #$02 : BNE .pos_y
      REP #$20
      LDA.b $02 : CLC : ADC.w #$0004 : SEC : SBC.b $08
      BRA .y_done
    .pos_y
      REP #$20
      LDA.b $02 : CLC : ADC.w #$0004 : CLC : ADC.b $08
    .y_done
    STA.b $0C
    SEP #$20

    TXA : ASL #2 : TAY
    LDA.b $0A : STA ($90), Y
    INY
    LDA.b $0C : STA ($90), Y
    REP #$20
    LDA.b $0C : CLC : ADC.w #$0008 : CMP.w #$0100 : BCS .clip_y
    LDA.b $0A : CLC : ADC.w #$0008 : CMP.w #$0108 : BCC .y_ok
    .clip_y
      SEP #$20
      LDA.b #$F0 : STA ($90), Y
    .y_ok
    SEP #$20
    INY : LDA.b $05 : STA ($90), Y
    INY : LDA.b $06 : ORA.l .corner_flip, X : STA ($90), Y

    TXY
    LDA.b $0F : STA ($92), Y
    DEX : BMI +
      JMP .corner_loop
    +

  LDA.w SprFreeze : BNE .skip_dec
    LDA.l Portal_WarpFxTimer : DEC A : STA.l Portal_WarpFxTimer
  .skip_dec
  PLX
  PLB
  RTL

  .corner_flip : db $00, $40, $80, $C0
}

PortalRod_Bank66End:
print "Bank66 PortalRod End: ", pc, " (", dec($670000-pc()), " bytes free)"
assert pc() <= $670000, "Items/portal_rod.asm Bank $66 slice exceeded $66FFFF"
pullpc

%log_end("Items/portal_rod.asm", !LOG_ITEMS)

; ; Portal Rod logic based on Fire Rod
; Ancilla_PortalShot:
; {
;     LDA $0C54, X : BEQ .traveling_shot
;     JMP Ancilla_ConsumingFire
; .traveling_shot
;     LDA $11 : BNE .just_draw
;     STZ $0385, X
;     JSR Ancilla_MoveHoriz
;     JSR Ancilla_MoveVert
;     JSR Ancilla_CheckSpriteCollision : BCS .collided

;     LDA $0C72, X : ORA.b #$08 : STA $0C72, X
;     JSR Ancilla_CheckTileCollision
;     PHP
;     LDA $03E4, X : STA $0385, X
;     PLP : BCS .collided
;     LDA $0C72, X : ORA.b #$0C : STA $0C72, X
;     LDA $028A, X : STA $74
;     JSR Ancilla_CheckTileCollision
;     PHP
;     LDA $74 : STA $028A, X
;     PLP : BCC .no_collision
; .collided
;     INC $0C54, X
;     ; Check if it's blue or orange portal
;     LDA   $0C68, X
;     CMP.b #$1F
;     BEQ   .blue_portal
;     JMP   .orange_portal
; .blue_portal
;     LDA.b #$20 : STA $0C68, X
;     LDA.b #$08 : STA $0C90, X
;     LDA.b #$2B : JSR Ancilla_DoSfx2 ; Different sound effect for blue portal
;     JMP   .portal_created
; .orange_portal
;     LDA.b #$21 : STA $0C68, X
;     LDA.b #$08 : STA $0C90, X
;     LDA.b #$2C : JSR Ancilla_DoSfx2 ; Different sound effect for orange portal
; .portal_created
;     ; CLC : ADC portal creation logic here if necessary
; .no_collision
;     INC $0C5E, X
;     LDA $0C72, X : AND.b #$F3 : STA $0C72, X
;     LDA $0385, X : STA $0333
;     AND.b #$F0 : CMP.b #$C0 : BNE .just_draw
;     LDA $03E4, X : STA $0333
;     AND.b #$F0 : CMP.b #$C0 : BNE .just_draw
; .just_draw
;     JSR PortalShot_Draw
;     RTS
; }

; ; *$4077C-$407CA LOCAL
; PortalShot_Draw:
; {
;   JSR Ancilla_BoundsCheck
;   LDA $0280, X : BEQ .default_priority
;   LDA.b #$30 : TSB $04
; .default_priority
;   LDA $0C5E, X : AND.b #$0C : STA $02
;   PHX
;   LDX.b #$02
;   LDY.b #$00
; .next_oam_entry
;   STX $03
;   TXA : ORA $02 : TAX
;   LDA $00 : CLC : ADC .x_offsets, X       : STA ($90), Y
;   LDA $01 : CLC : ADC .y_offsets, X : INY : STA ($90), Y
;   LDX $03
;   LDA .chr, X          : INY : STA ($90), Y
;   LDA $04 : ORA.b #$02 : INY : STA ($90), Y
;   PHY
;   TYA : LSR #2 : TAY
;   LDA.b #$00 : STA ($92), Y
;   PLY : INY
;   DEX : BPL .next_oam_entry
;   PLX
;   RTS
; .x_offsets
; db 7, 0, 8, 0, 8, 4, 0, 0
; db 2, 8, 0, 0, 1, 4, 9, 0
; .y_offsets
; db 1, 4, 9, 0, 7, 0, 8, 0
; db 8, 4, 0, 0, 2, 8, 0, 0
; .chr
; db $8D, $9D, $9C
; }
