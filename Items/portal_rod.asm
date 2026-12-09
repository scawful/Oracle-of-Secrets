; =========================================================
; Portal Rod Item (V2: Dual-World Custom Art, Hybrid Tap/Hold Aim & Travelers)

if not(defined("PORTAL_V2_DEFINED"))
  !PORTAL_V2_DEFINED = 1
endif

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

; Guarded Portal Rod V2 + Travelers runtime WRAM ($7ECF90..$7ECFBD)
if not(defined("PORTAL_V2_WRAM_DEFINED"))
  !PORTAL_V2_WRAM_DEFINED = 1
  Portal_AimState        = $7ECF90
  Portal_AimHoldFrames   = $7ECF91
  Portal_AimDist         = $7ECF92
  Portal_AimDir          = $7ECF93
  Portal_AimXLo          = $7ECF94
  Portal_AimXHi          = $7ECF95
  Portal_AimYLo          = $7ECF96
  Portal_AimYHi          = $7ECF97
  Portal_AimValid        = $7ECF98
  Portal_AimColor        = $7ECF99
  Portal_AimBtnMode      = $7ECF9A
  Portal_AimCastTimer    = $7ECF9B
  Portal_BloomTimer      = $7ECF9C
  Portal_BloomSlot       = $7ECF9D
  Portal_VramLastOpen    = $7ECF9E
  Portal_VramLastRoom    = $7ECF9F
  Portal_TargetDist      = $7ECFA0
  Portal_BeetleCD        = $7ECFA1
  Portal_SprCD           = $7ECFA2 ; 16B
  Portal_AncCD           = $7ECFB2 ; 10B
  Portal_CooldownFrame   = $7ECFBC
  Portal_ExitDir         = $7ECFBD
  ; Standalone test fallback equates (when assembled without Core/sram.asm & Core/symbols.asm)
  SavedWorld             = $7EF3CA
  ItemBindingButton      = $7E02B6
  !GustJarState          = $0273
  BombchuSlot            = $7E07F1
  BombchuDirection       = $7E07F2
  BombchuFloor           = $7E07F7
  BombchuFollowing       = $7E07FD
endif

if not(defined("GustJarState"))
  !GustJarState          = $0273
endif
if not(defined("COL21_ITEMS_WRAM_DEFINED"))
  Beetle_Active     = $7F5FC4
  Beetle_XLo        = $7F5FC6
  Beetle_XHi        = $7F5FC7
  Beetle_YLo        = $7F5FC8
  Beetle_YHi        = $7F5FC9
  Beetle_Dir        = $7F5FCA
  Tempest_State     = $7F5FD1
endif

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
        JSL PortalRod_BeginAim_Long
        BRA .y_button_held
  .y_button_held
    JSR $AE65 ; HaltLinkWhenUsingItems
    JSL PortalRod_TickAim_Long
    CMP.b #$01 : BEQ .fire_now
    CMP.b #$02 : BEQ .finish_cast
    RTS
  .fire_now
    LDA.b #$30 : JSR $802F    ; Sfx3
    JSL LinkItem_FirePortal
    RTS
  .finish_cast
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
  ; Keep vanilla Fire/Ice Rod weapon graphics ($0301 bit 0) suppressed;
  ; PortalRod_LinkPoseOamHook + $4070 stream the bespoke 3-prong hilt instead.
  LDA RodAnimationTimer : STA $3D
  STZ $2E
  STZ $0300 : STZ $0301
  LDA.w $0FA6 : AND.b #$01 : INC A : STA.w $0307
  LDA.l Portal_AimState : CMP.b #$02 : BEQ +
    LDA.b #!PortalShotRange : STA.l Portal_TargetDist
  +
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
  LDA.w PortalShot_Dist, X : CLC : ADC.b #(!PortalShotSpeed/2) : STA.w PortalShot_Dist, X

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
  LDA.l Portal_TargetDist : BNE +
    LDA.b #!PortalShotRange
  +
  STA.b $00
  LDA.w PortalShot_Dist, X : AND.b #$7F : CMP.b $00 : BCS .stop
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
  ; Arm 12-frame bloom (bloom_0..2 @ 4f each in $4090) and accept with own color.
  LDA.b #$0C : STA.l Portal_BloomTimer
  TXA        : STA.l Portal_BloomSlot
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
    db 10, 16, 10, 10 ; 2-px units: 20, 32, 20, 20 px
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
; directions, with Link standing on the source portal.
; Delegates shared coordinate/window logic to Bank $66 Portal_CheckPairWindowXY_Long.
PortalShot_InPairWindow:
{
  LDA.w SprX, X  : STA.b $0A
  LDA.w SprXH, X : STA.b $0B
  LDA.w SprY, X  : STA.b $0C
  LDA.w SprYH, X : STA.b $0D
  JSL Portal_CheckPairWindowXY_Long
  RTS
}

; =========================================================
; Portal Rod V2 + GBC Beetle Graphics & Routines (Bank $66 $66D000..$66EFFF)
; =========================================================
pushpc
org $66D000 ; @manifest-org-bank=$66
PortalRod_V2Bank66Start:

PortalRod_GfxLw:
  incbin "Data/graphics/items/portal_rod_lw.4bpp"
PortalRod_GfxLwEnd:
assert PortalRod_GfxLwEnd-PortalRod_GfxLw == $0780, "portal_rod_lw.4bpp must be 1920B"

PortalRod_GfxGbc:
  incbin "Data/graphics/items/portal_rod_gbc.4bpp"
PortalRod_GfxGbcEnd:
assert PortalRod_GfxGbcEnd-PortalRod_GfxGbc == $0780, "portal_rod_gbc.4bpp must be 1920B"

ClockworkBeetleGbcGfx:
  incbin "Data/graphics/items/clockwork_beetle_gbc.4bpp"
ClockworkBeetleGbcGfxEnd:
assert ClockworkBeetleGbcGfxEnd-ClockworkBeetleGbcGfx == $0200, "clockwork_beetle_gbc.4bpp must be 512B"

Portal_VanillaEE_Lw:
  incbin "Data/graphics/items/portal_vanilla_ee_lw.4bpp"
Portal_VanillaEE_LwEnd:
assert Portal_VanillaEE_LwEnd-Portal_VanillaEE_Lw == $0080, "portal_vanilla_ee_lw.4bpp must be 128B"

Portal_VanillaEE_Gbc:
  incbin "Data/graphics/items/portal_vanilla_ee_gbc.4bpp"
Portal_VanillaEE_GbcEnd:
assert Portal_VanillaEE_GbcEnd-Portal_VanillaEE_Gbc == $0080, "portal_vanilla_ee_gbc.4bpp must be 128B"

assert (PortalRod_GfxLw>>16) == ((Portal_VanillaEE_GbcEnd-1)>>16), "PortalRod V2 DMA GFX crossed Bank $66"

PortalRod_Mod3Tbl:
  db 0, 1, 2, 0, 1, 2, 0, 1, 2, 0, 1, 2, 0, 1, 2, 0
  db 1, 2, 0, 1, 2, 0, 1, 2, 0, 1, 2, 0, 1, 2, 0, 1

PortalRod_DirToHiltBlock:
  db 1, 0, 2, 3 ; dir 0=U->blk1, 1=D->blk0, 2=L->blk2, 3=R->blk3

PortalRod_OamPrioTbl:
  db $20, $10, $30, $20

PortalRod_LeadX:
  db 8, 8, 1, 14

PortalRod_LeadY:
  db 9, 22, 16, 16

PortalRod_MinDistPx:
  db 20, 32, 20, 20

PortalRod_TapDistUnits:
  db 15, 18, 15, 15 ; 30 px U/L/R, 36 px D

PortalRod_StepDX16:
  dw 0, 0, -6, 6

PortalRod_StepDY16:
  dw -6, 6, 0, 0

PortalRod_ProjTypes:
  db $0C, $1B, $50, $55, $6B, $70, $87, $89

; C=1 if VRAM $4090/$4190 (tile $09) is free from Gust Jar / Switch Hook /
; Tempest Harp / Clockwork Beetle / active vanilla props ($0301/$037A).
; Entry/Exit: M=8, any X/DBR. Preserves X, Y, DBR.
Portal_IsSlot09Free:
{
  LDA.l $7E0000+!GustJarState : BNE .busy
  LDA.l $7E07F8 : CMP.b #$A5 : BEQ .busy
  LDA.l Tempest_State : BNE .busy
  LDA.l Beetle_Active : CMP.b #$01 : BEQ .busy
  CMP.b #$03 : BEQ .busy
  LDA.l $7E0301 : ORA.l $7E037A : BNE .busy
  SEC : RTS
.busy
  CLC : RTS
}

Portal_IsSlot09Free_Long:
{
  JSR Portal_IsSlot09Free
  RTL
}

; C=1 if any live Action 7 flying bolt occupies slots 0..15.
; Entry/Exit: M=8/X=8, DBR=$00. Preserves X, Y, DBR.
Portal_HasFlyingBolt:
{
  PHX
  LDX.b #$0F
.loop
  LDA.w SprState, X : CMP.b #$09 : BNE .next
  LDA.w SprType, X  : CMP.b #$03 : BNE .next
  LDA.w SprAction, X : CMP.b #!PortalShotAction : BNE .next
    PLX : SEC : RTS
.next
  DEX : BPL .loop
  PLX : CLC : RTS
}

; Arm 16f warp burst FX & SFX3.$30 for non-Link travelers.
; In: X=src portal slot, Y=dst portal slot, M=8/X=8, DBR=$00. Preserves X, Y, DBR.
Portal_TriggerWarpFx:
{
  LDA.b #$10 : STA.l Portal_WarpFxTimer
  TYA : STA.l Portal_WarpFxDstSlot
  TXA : STA.l Portal_WarpFxSrcSlot
  LDA.w SprSubtype, Y : CMP.b #$02 : BEQ .blue
    LDA.b #$22 : BRA .store_col
.blue
  LDA.b #$24
.store_col
  STA.l Portal_WarpFxColor
  LDA.b #$30 : STA.w $012F ; SFX3.$30 portal warp zap
  RTS
}

; Room-change reset ($1B/$8A/$A0/$A1/SavedWorld stamp) and $1A-gated per-frame
; decay for bloom timer + Beetle/Sprite/Ancilla warp cooldowns.
; Entry/Exit: M=8/X=8, DBR=$00. Preserves X, Y, DBR and DP $00..$0F.
Portal_TickGlobalTimers:
{
  PHX
  LDA.b $1B : EOR.b $8A : EOR.b $A0 : EOR.b $A1 : EOR.l SavedWorld
  CMP.l Portal_VramLastRoom : BEQ .same_room
    STA.l Portal_VramLastRoom
    LDA.b #$FE : STA.l Portal_VramLastOpen ; force vanilla $EE check/restore on entry
    LDA.b #$FF : STA.l Portal_BloomSlot
    LDA.b #$00
    STA.l Portal_AimState
    STA.l Portal_BloomTimer
    STA.l Portal_BeetleCD
    LDX.b #$0F
  .clr_spr
    STA.l Portal_SprCD, X
    DEX : BPL .clr_spr
    LDX.b #$09
  .clr_anc
    STA.l Portal_AncCD, X
    DEX : BPL .clr_anc
    ; Reset color turn to Blue (0) if no live portal or flying bolt survived transition.
    LDX.b #$0F
  .chk_live
    LDA.w SprState, X : CMP.b #$09 : BNE .next_live
    LDA.w SprType, X  : CMP.b #$03 : BNE .next_live
    LDA.w SprSubtype, X : CMP.b #$01 : BEQ .same_room
                          CMP.b #$02 : BEQ .same_room
    LDA.w SprAction, X : CMP.b #!PortalShotAction : BEQ .same_room
  .next_live
    DEX : BPL .chk_live
    STZ.w $0FA6
  .same_room

  LDA.b $1A : CMP.l Portal_CooldownFrame : BEQ .done
    STA.l Portal_CooldownFrame
    LDA.w SprFreeze : BNE .done
    LDA.l Portal_BloomTimer : BEQ .no_bloom
      DEC A : STA.l Portal_BloomTimer
      BNE .no_bloom
        LDA.b #$FF : STA.l Portal_BloomSlot
    .no_bloom
    LDA.l Portal_BeetleCD : BEQ .no_beetle
      DEC A : STA.l Portal_BeetleCD
    .no_beetle
    LDX.b #$0F
  .dec_spr
    LDA.l Portal_SprCD, X : BEQ .next_spr
      DEC A : STA.l Portal_SprCD, X
  .next_spr
    DEX : BPL .dec_spr
    LDX.b #$09
  .dec_anc
    LDA.l Portal_AncCD, X : BEQ .next_anc
      DEC A : STA.l Portal_AncCD, X
  .next_anc
    DEX : BPL .dec_anc
  .done
  PLX
  RTS
}

; Shared pair-window check against live portal Y.
; In: $0A/$0B = candX16, $0C/$0D = candY16, Y = live Blue portal slot, M=8/X=8.
; Out: C=1 inside bilateral warp window, C=0 outside. Preserves X, Y, DBR. Clobbers A, $00-$0F.
Portal_CheckPairWindowXY_Long:
{
  PHB : LDA.b #$00 : PHA : PLB
  LDA.b $0B : CMP.w SprXH, Y : BNE .other_page
  LDA.b $0D : CMP.w SprYH, Y : BEQ .same_page
.other_page
  PLB
  CLC : RTL

.same_page
  REP #$20
  LDA.b $0C : PHA ; preserve candY16 across X check
  SEP #$20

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

  LDA.w SprXH, Y : XBA : LDA.w SprX, Y
  REP #$20 : STA.b $0C
  LDA.b $0A : JSR .cam_x : STA.b $0E
  LDA.b $0C : SEC : SBC.b $0E : CMP.w #$00F1 : BCS .out_pop16
  LDA.b $0C : JSR .cam_x : STA.b $0E
  LDA.b $0A : SEC : SBC.b $0E : CMP.w #$00F1 : BCS .out_pop16

  PLA : STA.b $0A ; candY16 -> $0A
  SEP #$20
  LDA.w SprYH, Y : XBA : LDA.w SprY, Y
  REP #$20 : STA.b $0C
  LDA.b $0A : JSR .cam_y : STA.b $0E
  LDA.b $0C : SEC : SBC.b $0E : CMP.w #$00D1 : BCS .out16
  LDA.b $0C : JSR .cam_y : STA.b $0E
  LDA.b $0A : SEC : SBC.b $0E : CMP.w #$00D1 : BCS .out16
  SEP #$20
  PLB
  SEC : RTL

.out_pop16
  PLA
.out16
  SEP #$20
  PLB
  CLC : RTL

.cam_x
  AND.b $00 : CLC : ADC.w #$0008 : SEC : SBC.w $061C : DEC A : CLC : ADC.b $E2
  CMP.b $02 : BCS + : LDA.b $02 : +
  CMP.b $04 : BCC + : LDA.b $04 : +
  RTS

.cam_y
  AND.b $00 : CLC : ADC.w #$000C : SEC : SBC.w $0618 : DEC A : CLC : ADC.b $E8
  CMP.b $06 : BCS + : LDA.b $06 : +
  CMP.b $08 : BCC + : LDA.b $08 : +
  RTS
}

; Initialize Portal Rod Hybrid Tap/Hold aiming (Bank $07 initial press).
; Entry/Exit: M=8/X=8, any DBR. Preserves X, Y, DBR.
PortalRod_BeginAim_Long:
{
  PHB : LDA.b #$00 : PHA : PLB
  PHX : PHY
  JSR Portal_TickGlobalTimers

  LDA.b #$01 : STA.l Portal_AimState
  LDA.b #$00
  STA.l Portal_AimHoldFrames
  STA.l Portal_AimCastTimer
  LDA.l ItemBindingButton : CMP.b #$02 : BNE .use_y
    LDA.b #$01 : BRA .st_btn
.use_y
  LDA.b #$00
.st_btn
  STA.l Portal_AimBtnMode

  ; Determine preview color matching LinkItem_FirePortal turn rule (1=Blue, 0=Orange).
  LDX.b #$0F
.scan_live
  LDA.w SprState, X : CMP.b #$09 : BNE .next_slot
  LDA.w SprType, X  : CMP.b #$03 : BNE .next_slot
  LDA.w SprSubtype, X : CMP.b #$01 : BEQ .has_live
                        CMP.b #$02 : BEQ .has_live
  LDA.w SprAction, X : CMP.b #!PortalShotAction : BEQ .has_live
.next_slot
  DEX : BPL .scan_live
  LDA.b #$01 : BRA .st_col
.has_live
  LDA.w $0FA6 : EOR.b #$01 : AND.b #$01
.st_col
  STA.l Portal_AimColor
  AND.b #$01 : INC A : STA.w $0307

  LDA.b $2F : LSR A : AND.b #$03 : STA.l Portal_AimDir
  CMP.b #$01 : BNE .not_down
    LDA.b #36 : BRA .st_dist
.not_down
  LDA.b #30
.st_dist
  STA.l Portal_AimDist

  ; Never arm vanilla $0301 bit 0.
  LDA.w $0301 : AND.b #$FE : STA.w $0301
  JSR PortalRod_UpdateAimTarget

  PLY : PLX
  PLB
  RTL
}

; Advance Portal Rod Tap/Hold aiming one frame.
; Out: A=0 keep holding/follow-through, A=1 fire bolt now, A=2 done/cancelled.
; Preserves X, Y, DBR.
PortalRod_TickAim_Long:
{
  PHB : LDA.b #$00 : PHA : PLB
  PHX : PHY

  LDA.l Portal_AimState : BNE .has_state
    LDA.b #$02
    PLY : PLX : PLB : RTL

.has_state
  CMP.b #$02 : BNE .state_aiming
    ; Follow-through pose countdown after cast
    LDA.w $0FA6 : AND.b #$01 : INC A : STA.w $0307
    LDA.w $0301 : AND.b #$FE : STA.w $0301
    LDA.l Portal_AimCastTimer : BEQ .ft_done
      DEC A : STA.l Portal_AimCastTimer
      BNE .ft_wait
  .ft_done
    LDA.b #$00 : STA.l Portal_AimState
    STZ.w $0300 : STZ.b $5E : STZ.b $3D
    LDA.b #$02
    PLY : PLX : PLB : RTL
  .ft_wait
    LDA.b #$00
    PLY : PLX : PLB : RTL

.state_aiming
  ; Abort cleanly if damaged/recoil/transition/menu submodule starts.
  LDA.b $5D : ORA.b $46 : ORA.b $11 : BNE .cancel_refund
  ; B button cancels aim and refunds magic.
  LDA.b $F4 : BIT.b #$80 : BEQ .no_b_cancel
    LDA.b #$80 : TRB.b $F4
    LDA.b #$20 : STA.w $012F
  .cancel_refund
    JSL PortalRod_RefundCast
    LDA.b #$00 : STA.l Portal_AimState
    STZ.w $0300 : STZ.b $5E : STZ.b $3D
    LDA.b #$02
    PLY : PLX : PLB : RTL
.no_b_cancel

  ; Allow D-pad facing pivot while holding rod braced in place.
  LDA.b $F0 : AND.b #$0F
  BIT.b #$08 : BEQ .chk_d
    LDA.b #$00 : STA.b $2F : BRA .dir_done
.chk_d
  BIT.b #$04 : BEQ .chk_l
    LDA.b #$02 : STA.b $2F : BRA .dir_done
.chk_l
  BIT.b #$02 : BEQ .chk_r
    LDA.b #$04 : STA.b $2F : BRA .dir_done
.chk_r
  BIT.b #$01 : BEQ .dir_done
    LDA.b #$06 : STA.b $2F
.dir_done
  LDA.b $2F : LSR A : AND.b #$03 : STA.l Portal_AimDir
  CMP.b #$01 : BNE .keep_dmin
    LDA.l Portal_AimDist : CMP.b #36 : BCS .keep_dmin
      LDA.b #36 : STA.l Portal_AimDist
.keep_dmin
  LDA.l Portal_AimColor : AND.b #$01 : INC A : STA.w $0307
  LDA.w $0301 : AND.b #$FE : STA.w $0301

  ; Check held cast button (Y=$F0&$40 or X=$F2&$40).
  LDA.l Portal_AimBtnMode : BNE .chk_x_btn
    LDA.b $F0 : BRA .btn_mask
.chk_x_btn
  LDA.b $F2
.btn_mask
  AND.b #$40 : BEQ .released

  ; Button still held: increment hold timer (<10 = tap buffer, >=10 = gliding reticle).
  LDA.l Portal_AimHoldFrames : CMP.b #$FF : BEQ .hold_inc_done
    INC A : STA.l Portal_AimHoldFrames
.hold_inc_done
  CMP.b #10 : BCC .update_and_wait
  BNE .advance_reticle
    ; Just crossed 10f Hold Aim threshold: subtle lock-on click cue.
    LDA.w $012F : BNE .start_dist
      LDA.b #$20 : STA.w $012F
  .start_dist
    LDA.l Portal_AimDir : TAX
    LDA.l PortalRod_TapDistUnits, X : ASL A : STA.l Portal_AimDist
    BRA .update_and_wait
.advance_reticle
  LDA.l Portal_AimDist : CLC : ADC.b #$02
  CMP.b #129 : BCC + : LDA.b #128 : +
  STA.l Portal_AimDist
.update_and_wait
  JSR PortalRod_UpdateAimTarget
  LDA.b #$00
  PLY : PLX : PLB : RTL

.released
  LDA.l Portal_AimHoldFrames : CMP.b #10 : BCS .hold_release
    ; Quick Tap (< 10 frames): crisp close drop ahead of Link.
    LDA.l Portal_AimDir : AND.b #$03 : TAX
    LDA.l PortalRod_TapDistUnits, X : STA.l Portal_TargetDist
    BRA .arm_follow
.hold_release
  ; Hold Aim release: exact target range in 2-px units clamped to [min..64].
  LDA.l Portal_AimDir : AND.b #$03 : TAX
  LDA.l PortalRod_TapDistUnits, X : STA.b $00
  LDA.l Portal_AimDist : LSR A
  CMP.b $00 : BCS + : LDA.b $00 : +
  CMP.b #(!PortalShotRange+1) : BCC + : LDA.b #!PortalShotRange : +
  STA.l Portal_TargetDist
.arm_follow
  LDA.b #$02 : STA.l Portal_AimState
  LDA.b #$0A : STA.l Portal_AimCastTimer
  LDA.b #$01
  PLY : PLX : PLB : RTL
}

; Update live Hold-Aim reticle position (Portal_AimX/Y) and validity (Portal_AimValid)
; by stepping +6px along Portal_AimDir with identical wall/safe/pair-window checks
; as PortalShot_Fly. Entry: M=8/X=8, DBR=$00. Preserves nothing in DP; saves $00-$0F/X/Y.
PortalRod_UpdateAimTarget:
{
  PHX : PHY
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  SEP #$20

  LDA.l Portal_AimDist : STA.b $0F
  LDA.b $22 : STA.b $0A : LDA.b $23 : STA.b $0B
  LDA.b $20 : STA.b $0C : LDA.b $21 : STA.b $0D
  STZ.b $0E

.step_loop
  LDA.b $0E : CMP.b $0F : BCS .trace_done
  LDA.l Portal_AimDir : AND.b #$03 : ASL A : TAX
  REP #$20
  LDA.b $0A : CLC : ADC.l PortalRod_StepDX16, X : PHA ; nextX16 (3,S..4,S after nextY)
  LDA.b $0C : CLC : ADC.l PortalRod_StepDY16, X : PHA ; nextY16 (1,S..2,S)
  SEP #$20

  LDA.l Portal_AimDir : AND.b #$03 : TAX
  LDA 1, S : CLC : ADC.l PortalRod_LeadY, X : STA.b $00
  LDA 2, S : ADC.b #$00 : STA.b $01
  LDA 3, S : CLC : ADC.l PortalRod_LeadX, X : STA.b $02
  LDA 4, S : ADC.b #$00 : STA.b $03
  LDA.b $EE : JSL Sprite_GetTileAttr
  LDA.w $0FA5 : JSR Portal_IsPassableLead : BCC .wall_stop
    REP #$20
    PLA : STA.b $0C
    PLA : STA.b $0A
    SEP #$20
    LDA.b $0E : CLC : ADC.b #!PortalShotSpeed : STA.b $0E
    BRA .step_loop

.wall_stop
  REP #$20
  PLA : PLA
  SEP #$20

.trace_done
  LDA.b $0A : STA.l Portal_AimXLo
  LDA.b $0B : STA.l Portal_AimXHi
  LDA.b $0C : STA.l Portal_AimYLo
  LDA.b $0D : STA.l Portal_AimYHi

  ; Default invalid until all checks pass.
  LDA.b #$00 : STA.l Portal_AimValid
  LDA.l Portal_AimDir : AND.b #$03 : TAX
  LDA.b $0E : CMP.l PortalRod_MinDistPx, X : BCC .done

  LDX.b #9
.safe_loop
  LDA.b $0C : CLC : ADC.l PortalSafeOffsets_Y, X : STA.b $00
  LDA.b $0D : ADC.b #$00 : STA.b $01
  LDA.b $0A : CLC : ADC.l PortalSafeOffsets_X, X : STA.b $02
  LDA.b $0B : ADC.b #$00 : STA.b $03
  LDA.b $EE : JSL Sprite_GetTileAttr
  LDA.w $0FA5 : JSR Portal_IsSafeFloor : BCC .done
  DEX : BPL .safe_loop

  ; For second cast (Orange: Portal_AimColor == 0) with live Blue, verify bilateral pair window.
  LDA.l Portal_AimColor : AND.b #$01 : BNE .valid_ok
  LDY.w BlueSpriteIndex : CPY.b #$10 : BCS .valid_ok
  LDA.w SprType, Y  : CMP.b #$03 : BNE .valid_ok
  LDA.w SprState, Y : CMP.b #$09 : BNE .valid_ok
  LDA.w SprSubtype, Y : CMP.b #$02 : BNE .valid_ok
  JSL Portal_CheckPairWindowXY_Long : BCC .done

.valid_ok
  LDA.b #$01 : STA.l Portal_AimValid

.done
  REP #$20
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  PLY : PLX
  RTS
}

; Write 1 already-allocated OAM slot at ($90)/($92).
; In: $00/$01=sx16, $02/$03=sy16, $04=tile, $05=attr, A=size_bit ($00 or $02).
; Clobbers A, Y. Preserves $00-$0F, X.
Portal_WriteAllocedOam:
{
  AND.b #$02 : PHA              ; 1,S = size_bit ($00 or $02)
  BNE .chk16
    REP #$20
    LDA.b $02 : CLC : ADC.w #$0007 : CMP.w #$00E7 : BCS .clip16
    LDA.b $00 : CLC : ADC.w #$0007 : CMP.w #$0107 : BCS .clip16
    BRA .vis16
.chk16
  REP #$20
  LDA.b $02 : CLC : ADC.w #$000F : CMP.w #$00EF : BCS .clip16
  LDA.b $00 : CLC : ADC.w #$000F : CMP.w #$010F : BCS .clip16
.vis16
  SEP #$20
  LDA.b $01 : AND.b #$01 : ORA 1, S : STA 1, S
  LDY.b #$00
  LDA.b $00 : STA.b ($90), Y : INY
  LDA.b $02 : STA.b ($90), Y : INY
  LDA.b $04 : STA.b ($90), Y : INY
  LDA.b $05 : STA.b ($90), Y
  PLA : STA.b ($92)
  RTS

.clip16
  SEP #$20
  PLA
  LDY.b #$00
  LDA.b #$00 : STA.b ($90), Y : INY
  LDA.b #$F0 : STA.b ($90), Y : INY
  LDA.b $04 : STA.b ($90), Y : INY
  LDA.b $05 : STA.b ($90), Y
  LDA.b #$01 : STA.b ($92)
  RTS
}

; Scan OAM byte range [X .. Y) in $0800 for A contiguous hidden (Y==$F0) bytes.
; In:  M=8, X=16, DBR=$00, A = req_bytes (multiple of 4, >0), X = start_off, Y = end_off.
; Out: M=8, X=8, C=1 ($90/$92 set) or C=0. Clobbers $0E/$0F, A, X, Y. Preserves $00..$0D.
Portal_ScanFreeOam:
{
  STA.b $0E
  STZ.b $0F
  PHY                           ; 1,S = end_off (16-bit)
.loop
  REP #$20
  TXA : CMP 1, S
  SEP #$20
  BCS .fail
  LDA.w $0801, X : CMP.b #$F0 : BNE .reset
    LDA.b $0F : CLC : ADC.b #$04 : STA.b $0F
    CMP.b $0E : BCS .found
    INX #4
    BRA .loop
.reset
  STZ.b $0F
  INX #4
  BRA .loop
.found
  PLY
  REP #$20
  LDA.b $0E : AND.w #$00FF : SEC : SBC.w #$0004 : STA.b $0E
  TXA : SEC : SBC.b $0E
  TAX
  CLC : ADC.w #$0800 : STA.b $90
  TXA : LSR #2 : CLC : ADC.w #$0A20 : STA.b $92
  ; I1: advance the region offset past the claimed run (C: X<$30 -> $0FE4, else B -> $0FE2)
  TXA : CLC : ADC.b $0E : ADC.w #$0004
  CPX.w #$0030 : BCS .found_adv_b
    CMP.w $0FE4 : BCC .found_adv_done : STA.w $0FE4 : BRA .found_adv_done
.found_adv_b
  CMP.w $0FE2 : BCC .found_adv_done : STA.w $0FE2
.found_adv_done
  SEP #$30
  SEC : RTS
.fail
  PLY
  SEP #$10
  CLC : RTS
}

; Bounded Region C ($0000..$0030) allocator: uses $0DBA88 while headroom exists,
; else scans Region C for contiguous hidden ($F0) slots, else returns C=0 (skip).
; In:  M=8, X=8, DBR=$00, A = req_bytes ($04..$30).
; Out: C=1 ($90/$92 set) or C=0 (skip). Preserves $00..$0D, X.
Portal_AllocFrontOam:
{
  PHX : PHY
  PHA
  REP #$20
  AND.w #$00FF : CLC : ADC.w $0FE4
  CMP.w #$0031
  SEP #$20
  BCS .scan_c
    PLA : JSL $0DBA88
    PLY : PLX : SEC : RTS
.scan_c
  PLA
  REP #$10
  LDX.w #$0000 : LDY.w #$0030
  JSR Portal_ScanFreeOam
  PLY : PLX : RTS
}

; Bounded behind-Link allocator: uses Region B ($0DBA84) while headroom exists
; ($0FE2 + req <= $0200), else scans slots #116..#127 ($01D0..$0200) for contiguous
; hidden ($F0) slots (protecting D8 carrier & $0AA0/$0AA1), else returns C=0 (skip).
Portal_AllocBehindOam:
{
  PHX : PHY
  PHA
  REP #$20
  AND.w #$00FF : CLC : ADC.w $0FE2
  CMP.w #$0201
  SEP #$20
  BCS .scan_b
    PLA : JSL $0DBA84
    PLY : PLX : SEC : RTS
.scan_b
  PLA
  REP #$10
  LDX.w #$01D0 : LDY.w #$0200   ; vanilla Region B = $01D0-$01FF
  JSR Portal_ScanFreeOam
  PLY : PLX : RTS
}

; LinkOAM_ContinueWithAnimation ($0DA435) hook via GustJar_LinkPoseOamHook.
; Entry: M=8, X=8, DBR=$0D, Y=LinkOAM pose, $02=frame.
; Exit:  Preserves X, DBR, DP $00-$0F (sets Y=$0E/$16 & $02=0/1 while active).
PortalRod_LinkPoseOamHook:
{
  PHB : LDA.b #$00 : PHA : PLB
  PHX : PHY
  JSR Portal_TickGlobalTimers
  PLY : PLX

  LDA.l Portal_AimState : BNE + : BRL .exit_noop : +
  LDA.b $5D : ORA.w $02E0 : ORA.b $11 : BEQ + : BRL .exit_noop : +

  ; Override Link pose ($0E U/D, $16 L/R — shield natively hidden $FF) and step $02.
  LDY.b #$0E
  LDA.b $2F : CMP.b #$04 : BCS + : BRA .pose_ok : + : LDY.b #$16
.pose_ok
  LDA.l Portal_AimState : CMP.b #$02 : BNE .f0
    LDA.l Portal_AimCastTimer : CMP.b #$07 : BCC .f0
      LDA.b #$01 : BRA .st_f
.f0
  LDA.b #$00
.st_f
  STA.b $02

  ; Check gameplay module & visibility before emitting OAM.
  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
    BRL .exit_noop
.mod_ok
  LDA.b $4B : CMP.b #$0C : BNE + : BRL .exit_noop : +
  LDA.b $55 : BEQ + : BRL .exit_noop : +

  PHX : PHY
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  SEP #$20

  ; AirZ height matching LinkOAM ($0DA97C)
  LDA.b $25 : BMI .neg_z
    LDA.b $24 : BRA .have_z
.neg_z
  LDA.b $24 : CMP.b #$F0 : BCC .have_z
    LDA.b #$00
.have_z
  STA.b $00 : STZ.b $01
  ; LinkOAM low-byte camera delta matching $0DA97C (immune to D8 camera hi-byte offset).
  LDA.b $22 : SEC : SBC.b $E2
  REP #$20
  AND.w #$00FF
  CMP.w #$00F8 : BCC + : ORA.w #$FF00 : +
  STA.b $06                     ; LinkSX16
  SEP #$20
  LDA.b $20 : SEC : SBC.b $E8
  REP #$20
  AND.w #$00FF
  CMP.w #$00F0 : BCC + : ORA.w #$FF00 : +
  STA.b $0C                     ; LinkSY16_gnd (preserved for ground reticle)
  SEC : SBC.b $00 : STA.b $08   ; LinkSY16 = LinkSY16_gnd - AirZ
  SEP #$20

  ; Match Link's finalized BG priority ($65 & $30) so Region C never punches an OAM hole.
  LDA.b $65 : AND.b #$30 : BNE .prio_ok
    LDA.b $EE : AND.b #$03 : TAX
    LDA.l PortalRod_OamPrioTbl, X
.prio_ok
  STA.b $0A
  LDA.l Portal_AimDir : AND.b #$03 : STA.b $0B

  ; --- 1. Held 3-Prong Hilt (16x16 tile $07, SP-4 $08) ---
  LDA.b $0B : ASL A : TAX
  REP #$20
  LDA.b $06 : CLC : ADC.l .hilt_dx, X : STA.b $00
  LDA.b $08 : CLC : ADC.l .hilt_dy, X : STA.b $02
  SEP #$20
  LDA.l Portal_AimState : CMP.b #$02 : BNE .no_thrust
    LDA.l Portal_AimCastTimer : CMP.b #$07 : BCC .no_thrust
      REP #$20
      LDA.b $00 : CLC : ADC.l .thrust_dx, X : STA.b $00
      LDA.b $02 : CLC : ADC.l .thrust_dy, X : STA.b $02
      SEP #$20
.no_thrust
  LDA.b #$07 : STA.b $04
  LDA.b $0A : ORA.b #$08 : STA.b $05 ; SP-4 (bronze/gold/blue-orange winghilt)
  LDA.b $0B : BNE .hilt_front
    LDA.b #$04 : JSR Portal_AllocBehindOam ; Region B behind Link when facing Up
    BRA .emit_hilt
.hilt_front
  LDA.b #$04 : JSR Portal_AllocFrontOam    ; Region C in front of Link (D/L/R)
.emit_hilt
  BCC .after_hilt
  LDA.b #$02
  JSR Portal_WriteAllocedOam
.after_hilt

  ; --- 2. Prong Energy Cue (16x16 $09 flare OR 8x8 $C7/$F9 spark when $4090 holds reticle/bolt/bloom) ---
  LDA.l Portal_AimState : CMP.b #$01 : BEQ .want_cue
  LDA.l Portal_AimCastTimer : CMP.b #$05 : BCS .want_cue
    BRL .after_cue
.want_cue
  LDA.b $0B : ASL A : TAX
  REP #$20
  LDA.b $06 : CLC : ADC.l .tip_dx, X : STA.b $00
  LDA.b $08 : CLC : ADC.l .tip_dy, X : STA.b $02
  SEP #$20

  LDA.l Portal_AimColor : AND.b #$01 : BEQ .cue_orange
    LDA.b #$34 : BRA .cue_pal
.cue_orange
  LDA.b #$32
.cue_pal
  STA.b $05

  JSR Portal_IsSlot09Free : BCC .cue_spark8
  LDA.l Portal_BloomTimer : BNE .cue_spark8
  JSR Portal_HasFlyingBolt : BCS .cue_spark8
  LDA.l Portal_AimState : CMP.b #$01 : BNE .cue_flare16
  LDA.l Portal_AimHoldFrames : CMP.b #10 : BCS .cue_spark8

.cue_flare16
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0008 : STA.b $00
  LDA.b $02 : SEC : SBC.w #$0008 : STA.b $02
  SEP #$20
  LDA.b #$09 : STA.b $04
  LDA.b $1A : AND.b #$0C : ASL #4 : ORA.b $05 : STA.b $05
  LDA.b #$04 : JSR Portal_AllocFrontOam : BCC .after_cue
  LDA.b #$02
  JSR Portal_WriteAllocedOam
  BRA .after_cue

.cue_spark8
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0004 : STA.b $00
  LDA.b $02 : SEC : SBC.w #$0004 : STA.b $02
  SEP #$20
  LDA.b $1A : AND.b #$04 : BEQ + : LDA.b #$F9 : BRA ++ : + : LDA.b #$C7 : ++
  STA.b $04
  LDA.b #$04 : JSR Portal_AllocFrontOam : BCC .after_cue
  LDA.b #$00
  JSR Portal_WriteAllocedOam

.after_cue
  ; --- 3. Hold-Aim Ground Reticle (HoldFrames >= 10, bounded Region C) ---
  LDA.l Portal_AimState : CMP.b #$01 : BEQ + : BRL .vfx_done : +
  LDA.l Portal_AimHoldFrames : CMP.b #10 : BCS + : BRL .vfx_done : +

  REP #$20
  LDA.l Portal_AimXLo : SEC : SBC.b $22 : CLC : ADC.b $06 : STA.b $00
  LDA.l Portal_AimYLo : SEC : SBC.b $20 : CLC : ADC.b $0C : STA.b $02
  SEP #$20

  JSR Portal_IsSlot09Free : BCC .ret_fallback
  LDA.l Portal_BloomTimer : BNE .ret_fallback
  JSR Portal_HasFlyingBolt : BCS .ret_fallback
    LDA.b #$09 : STA.b $04
    LDA.l Portal_AimValid : BEQ .ret_invalid
      LDA.l Portal_AimColor : AND.b #$01 : BEQ .ret_valid_orange
        LDA.b #$04 : BRA .ret_pal
    .ret_valid_orange
    .ret_invalid
      LDA.b #$02
    .ret_pal
    ORA.b $0A : STA.b $05
    LDA.b #$04 : JSR Portal_AllocFrontOam : BCC .vfx_done
    LDA.b #$02
    JSR Portal_WriteAllocedOam
    BRA .vfx_done

.ret_fallback
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0004 : STA.b $00
  LDA.b $02 : CLC : ADC.w #$0004 : STA.b $02
  SEP #$20
  LDA.b #$C7 : STA.b $04
  LDA.l Portal_AimColor : AND.b #$01 : BEQ + : LDA.b #$34 : BRA ++ : + : LDA.b #$32 : ++
  STA.b $05
  LDA.b #$04 : JSR Portal_AllocFrontOam : BCC .vfx_done
  LDA.b #$00
  JSR Portal_WriteAllocedOam

.vfx_done
  REP #$20
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  PLY : PLX
.exit_noop
  PLB
  RTL

  .hilt_dx   : dw   0,   0, -11,  11
  .hilt_dy   : dw -11,  12,   4,   4
  .thrust_dx : dw   0,   0,  -2,   2
  .thrust_dy : dw  -2,   2,   0,   0
  .tip_dx    : dw   8,   8,  -9,  25
  .tip_dy    : dw  -9,  24,  11,  11
}

; Chained from GustJar_NmiUpload right before FeatherFlip_NmiUpload.
; Entry: M=8, X=16, DBR=$00; DMA0=$1801, VMAIN=$80.
; Exit:  A, X, Y, P, DBR preserved; $4304=$7E & $4302=$0ADC restored when DMA ran.
PortalRod_NmiUpload:
{
  PHP : PHA
  SEP #$20 : REP #$10
  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
    PLA : PLP : RTL

.mod_ok
  PHX : PHY
  LDA.b #$00
  PHA ; 3,S = has_open (0 or 1)
  PHA ; 2,S = bolt_blk (0, $07, or $08)
  PHA ; 1,S = dma_ran  (0 or 1)

  ; Single-pass 16-slot scan: check SprType (#$03) first so idle slots skip in 5 insns.
  LDX.w #$000F
.spr_scan
  LDA.w SprType, X : CMP.b #$03 : BNE .spr_next
  LDA.w SprState, X : CMP.b #$09 : BNE .spr_next
    LDA.w SprSubtype, X : CMP.b #$01 : BEQ .found_open
                          CMP.b #$02 : BNE .chk_shot
    .found_open
      LDA.b #$01 : STA 3, S
      BRA .spr_next
    .chk_shot
      LDA 2, S : BNE .spr_next
      LDA.w SprAction, X : CMP.b #!PortalShotAction : BNE .spr_next
        LDA.w SprMiscC, X : AND.b #$03 : CMP.b #$02 : BCC .bolt_v
          LDA.b #$07 : BRA .save_bolt
        .bolt_v
          LDA.b #$08
        .save_bolt
          STA 2, S
.spr_next
  DEX : BPL .spr_scan

  ; --- Slot 1: Held 3-prong hilt -> $4070/$4170 (only while aiming, Gust Jar idle) ---
  LDA.l Portal_AimState : BEQ .slot2
  LDA.w !GustJarState : ORA.b $5D : ORA.w $02E0 : BNE .slot2
    LDA.l Portal_AimDir
    REP #$20 : AND.w #$0003 : TAX : SEP #$20
    LDA.l PortalRod_DirToHiltBlock, X
    LDX.w #$4070
    JSR .dma_rod_block
    if defined("ROCS_CAPE_MANTLE_TAG_DEFINED")
      LDA.b #$00 : STA.l RocsCape_MantleUploadedTag
    endif

.slot2
  ; --- Slot 2: Bloom / Bolt / Reticle / Prong Flare -> $4090/$4190 ---
  ; Skip Portal_IsSlot09Free completely on idle frames when nothing wants Slot 2.
  LDA.l Portal_BloomTimer : ORA 2, S : ORA.l Portal_AimState : BEQ .slot3
  JSR Portal_IsSlot09Free : BCS + : BRL .slot3 : +
  LDA.l Portal_BloomTimer : BEQ .chk_bolt
    ; 12..9 -> stage 0, 8..5 -> stage 1, 4..1 -> stage 2 -> blocks 9..11
    LDA.b #12 : SEC : SBC.l Portal_BloomTimer
    LSR #2 : CMP.b #$03 : BCC + : LDA.b #$02 : +
    CLC : ADC.b #$09
    LDX.w #$4090
    JSR .dma_rod_block
    BRA .slot3

.chk_bolt
  LDA 2, S : BEQ .chk_reticle
    LDX.w #$4090
    JSR .dma_rod_block
    BRA .slot3

.chk_reticle
  ; Hold Aim (>= 10f): reticle_valid (5) / reticle_invalid (6)
  LDA.l Portal_AimState : CMP.b #$01 : BNE .chk_flare
  LDA.l Portal_AimHoldFrames : CMP.b #10 : BCC .flare_dma
    LDA.l Portal_AimValid : BEQ .ret_inv_blk
      LDA.b #$05 : BRA .ret_dma
  .ret_inv_blk
    LDA.b #$06
  .ret_dma
    LDX.w #$4090
    JSR .dma_rod_block
    BRA .slot3

.chk_flare
  LDA.l Portal_AimState : CMP.b #$01 : BEQ .flare_dma
  CMP.b #$02 : BNE .slot3
  LDA.l Portal_AimCastTimer : CMP.b #$05 : BCC .slot3
.flare_dma
  LDA.b #$04
  LDX.w #$4090
  JSR .dma_rod_block

.slot3
  ; --- Slot 3: Steady open portals (blocks 12..14) or vanilla $EE restore -> $4EE0/$4FE0 ---
  LDA 3, S : BNE .has_open

  ; No live open portals: restore vanilla $EE once if cached tag != #$FF.
  LDA.l Portal_VramLastOpen : CMP.b #$FF : BEQ .finish
    LDA.b #$FF : STA.l Portal_VramLastOpen
    LDA.l SavedWorld : CMP.b #$40 : BEQ .rest_gbc
      LDY.w #(Portal_VanillaEE_Lw&$FFFF) : BRA .rest_go
  .rest_gbc
    LDY.w #(Portal_VanillaEE_Gbc&$FFFF)
  .rest_go
    LDX.w #$4EE0
    JSR .dma_128_ptr
    BRA .finish

.has_open
  LDA.b $1A : LSR #3
  REP #$20 : AND.w #$001F : TAX : SEP #$20
  LDA.l PortalRod_Mod3Tbl, X
  PHA
  LDA.l SavedWorld : CMP.b #$40 : BNE .tag_lw
    LDA.b #$10 : BRA .tag_combine
.tag_lw
  LDA.b #$00
.tag_combine
  ORA 1, S
  CMP.l Portal_VramLastOpen : BNE .upload_open
    PLA
    BRA .finish
.upload_open
  STA.l Portal_VramLastOpen
  PLA
  CLC : ADC.b #12
  LDX.w #$4EE0
  JSR .dma_rod_block

.finish
  PLA ; pop dma_ran
  PLX ; pop bolt_blk + has_open (X=16)
  CMP.b #$00 : BEQ .done
    LDA.b #$01
if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
    STA.l Nmi_CustomDmaUsed
endif
    LDA.b #$7E : STA.w $4304
    REP #$20
    LDA.w $0ADC : STA.w $4302
    SEP #$20
.done
  PLY : PLX : PLA : PLP
  RTL

; Upload 16x16 Portal Rod block A (0..14) -> VRAM X (top) and X+$100 (bottom).
; In: A=block index, X=VRAM dest word, M=8/X=16, DBR=$00.
.dma_rod_block
  REP #$20
  AND.w #$00FF : ASL #7
  PHA
  SEP #$20
  LDA.l SavedWorld : CMP.b #$40 : BEQ .base_gbc
    REP #$20
    PLA : CLC : ADC.w #(PortalRod_GfxLw&$FFFF) : TAY
    BRA .base_ready
.base_gbc
  REP #$20
  PLA : CLC : ADC.w #(PortalRod_GfxGbc&$FFFF) : TAY
.base_ready
  SEP #$20

; Upload 128 B at Bank $66 offset Y -> VRAM X / X+$100 and mark dma_ran (3, S).
; In: X=VRAM word addr, Y=16-bit source offset in Bank $66, M=8/X=16, DBR=$00.
.dma_128_ptr
  LDA.b #PortalRod_GfxLw>>16 : STA.w $4304
  STX.w $2116
  STY.w $4302
  REP #$20
  LDA.w #$0040 : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B
  REP #$20
  TXA : CLC : ADC.w #$0100 : STA.w $2116
  TYA : CLC : ADC.w #$0040 : STA.w $4302
  LDA.w #$0040 : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B
  if defined("NMI_ARBITER_DEFINED")
    REP #$20
    LDA.w #128 : JSL NmiArbiter_ForceSpend|$800000
    SEP #$20
  endif
  ; Mark caller's stack local dma_ran = 1 (above RTS 2B return address -> 3, S)
  LDA.b #$01 : STA 3, S
  RTS
}

PortalRod_V2Bank66End:
print "Bank66 PortalRod V2 End: ", pc, " (", dec($66F000-pc()), " bytes free before $66F000)"
assert pc() <= $66F000, "PortalRod V2 Bank $66 slice exceeded $66EFFF"
pullpc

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
; crystal switch pegs $66/$67, hot floor $DE, UW minecart tracks $B0-$BD). Preserves A, X, Y, DBR.
Portal_IsPassableLead:
{
  JSR Portal_IsSafeFloor : BCS .passable
  CMP.b #$08 : BEQ .passable ; deep water
  CMP.b #$0D : BEQ .passable ; spikes
  CMP.b #$20 : BEQ .passable ; pit
  CMP.b #$44 : BEQ .passable ; OW cactus
  CMP.b #$66 : BEQ .passable ; UW crystal switch peg (down)
  CMP.b #$67 : BEQ .passable ; UW crystal switch peg (up)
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
    ; Exclude Hookshot/Switch Hook ($1F), Cane of Byrna ($31), and Boomerang ($05),
    ; and respect per-ancilla anti-bounce cooldown Portal_AncCD.
    LDA.w $0C4A, X
    CMP.b #$1F : BEQ .pass_through
    CMP.b #$31 : BEQ .pass_through
    CMP.b #$05 : BEQ .pass_through
    CPX.b #$0A : BCS .anc_cd_ok
      LDA.l Portal_AncCD, X : BNE .pass_through
    .anc_cd_ok
    LDA.w SprFloor, Y : CMP.w $0C7C, X : BEQ .layer_ok
    .pass_through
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
    CPY.b #$10 : BCS .done_near
    CMP.w SprSubtype, Y : BNE .done_near
    LDA.w $0E20, Y : CMP.b #$03 : BNE .done_near
    LDA.w SprState, Y : CMP.b #$09 : BCC .done_near
    LDA.w SprFloor, Y : CMP.w $0C7C, X : BNE .done_near
    LDA.w SprXH, Y : CMP.b $0C : BNE .done_near
    LDA.w SprYH, Y : CMP.b $0D : BEQ .counterpart_ok
    .done_near
      BRL .done
    .counterpart_ok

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
    CPX.b #$0A : BCS +
      LDA.b #$0C : STA.l Portal_AncCD, X
    +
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
  LDA.w SprMiscC, Y : EOR.b #$01 : AND.b #$03 : STA.l Portal_ExitDir
  PLX
  PLB
  RTS

  .found
  LDA.b $0C : STA.l Portal_ExitDir
  LDA.b $08 : STA.l Portal_ExitXLo
  LDA.b $09 : STA.l Portal_ExitXHi
  LDA.b $0A : STA.l Portal_ExitYLo
  LDA.b $0B : STA.l Portal_ExitYHi
  PLX
  PLB
  RTS

  .try_dir
  AND.b #$03 : TAX
  STX.b $0C ; preserve candidate direction (0..3) across .probe clobbering X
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

; Draws Action 7 flying bolt (2 pre-allocated OAM slots at ($90)/($92)):
;   OAM #0 (16x16 size $02): directional rift bolt tile $09 (LW/GBC H/V) when $4090 free,
;          falling back cleanly to 8x8 $D7/$C3 orb when another item owns $4090.
;   OAM #1 (8x8 size 0): trailing sparkle cluster $C7 <-> $F9 with +-2px shimmer.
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

  JSR Portal_IsSlot09Free : BCC .fallback_8x8
  LDA.l Portal_BloomTimer : BNE .fallback_8x8

  ; OAM #0: 16x16 directional rift bolt (VRAM $4090 -> tile $09)
  LDA.w SprMiscC, X : AND.b #$03 : TAX
  LDA.l .bolt_flips, X : ORA.b $06 : STA.b $07
  LDY.b #$00
  REP #$20
  LDA.b $00 : STA.b $0C
  STA ($90), Y
  AND.w #$0100 : STA.b $0E
  INY
  LDA.b $02 : STA ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC .b16_y_ok
    LDA.b #$F0 : STA ($90), Y
    BRA .b16_done
  .b16_y_ok
  REP #$20
  LDA.b $0C : CLC : ADC.w #$000F : CMP.w #$010F
  SEP #$20
  BCC .b16_done
    LDA.b #$F0 : STA ($90), Y
  .b16_done
  INY : LDA.b #$09 : STA ($90), Y
  INY : LDA.b $07 : STA ($90), Y
  LDY.b #$00 : LDA.b #$02 : ORA.b $0F : STA ($92), Y
  BRA .draw_spark

  .fallback_8x8
  LDA.b $1A : LSR #2 : AND.b #$03 : TAX
  LDA.l .spin_flips, X : ORA.b $06 : STA.b $07
  TXA : AND.b #$01 : TAX
  LDA.l .orb_tiles, X : STA.b $08

  ; Fallback OAM #0: centered 8x8 spinning orb at ($00 + 4, $02 + 4)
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

  .draw_spark
  ; OAM #1: 8x8 trailing spark ($C7/$F9) opposite flight dir SprMiscC, X
  LDA.b $1A : LSR #2 : AND.b #$01 : TAX
  LDA.l .spark_tiles, X : STA.b $09
  LDA.b $06 : ORA.b #$30 : STA.b $07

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

  .bolt_flips  : db $80, $00, $40, $00
  .spin_flips  : db $00, $40, $C0, $80
  .orb_tiles   : db $D7, $C3
  .spark_tiles : db $C7, $F9
  .trail_dx    : db $02, $06, $02, $06, $0D, $0D, $FC, $FC
  .trail_dy    : db $0D, $0D, $FC, $FC, $02, $06, $02, $06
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

  LDA.b #$10 : JSR Portal_AllocFrontOam ; bounded Region C (4 slots; preserves $00-$0D, X)
  BCS + : BRL .after_burst : +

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

.after_burst
  LDA.w SprFreeze : BNE .skip_dec
    LDA.l Portal_WarpFxTimer : DEC A : STA.l Portal_WarpFxTimer
  .skip_dec
  PLX
  PLB
  RTL

  .corner_flip : db $00, $40, $80, $C0
}

; Per-frame traveler scanner called from active Blue/Orange portals when counterpart &
; warp context are valid. Handles Bombs ($07)/Bombchu, Thrown ($EC), Enemy Projectiles,
; and Grounded Non-Boss Enemies with per-slot cooldowns.
; In: X=source portal slot, Y=validated counterpart slot, M=8/X=8, DBR=$31.
; Out: Preserves X, Y, DBR.
Portal_TickTravelers_Long:
{
  PHB : LDA.b #$00 : PHA : PLB
  PHX : PHY
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  SEP #$20

  STX.b $0D : STY.b $0E
  JSR Portal_TickGlobalTimers

  ; Source portal coords into $08/$09 (X16) & $0A/$0B (Y16)
  LDX.b $0D
  LDA.w SprX, X  : STA.b $08 : LDA.w SprXH, X : STA.b $09
  LDA.w SprY, X  : STA.b $0A : LDA.w SprYH, X : STA.b $0B

  ; --- Pass A: Dropped/Thrown Bombs ($07) & Crawling Bombchus (slots 4..0) ---
  LDX.b #$04
.anc_loop
  LDA.l Portal_AncCD, X : BNE .anc_skip
  LDA.w $0C4A, X : CMP.b #$07 : BNE .anc_skip
  LDA.w $0C5E, X : BNE .anc_skip ; exploding
  LDA.w $0380, X : BNE .anc_skip ; carried (legacy)
  ; Skip carried Bomb on Link's head ($0385==0 && ($0308&$80)!=0 && $02EC==X+1)
  LDA.w $0385, X : BNE .anc_not_head
  LDA.w $0308 : AND.b #$80 : BEQ .anc_not_head
    TXA : INC A : CMP.w $02EC : BEQ .anc_skip
.anc_not_head
  LDY.b $0D
  LDA.w $0C7C, X : CMP.w SprFloor, Y : BEQ .anc_chk_xy
.anc_skip
    BRL .anc_next
.anc_chk_xy

  LDA.w ANC0XL, X : STA.b $00 : LDA.w ANC0XH, X : STA.b $01
  REP #$20
  LDA.b $00 : SEC : SBC.b $08 : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$000C : BCC + : BRL .anc_next16 : +
  SEP #$20
  LDA.w ANC0YL, X : STA.b $02 : LDA.w ANC0YH, X : STA.b $03
  REP #$20
  LDA.b $02 : SEC : SBC.b $0A : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$000C : BCC + : BRL .anc_next16 : +
  SEP #$20

  ; Eligible Bomb/Bombchu hit! Resolve safe exit cleanly.
  PHX ; save ancilla slot
  LDA.b $0D : PHA : LDA.b $0E : PHA
  LDX.b $0D : LDY.b $0E
  JSR Portal_ResolveExitPos
  JSR Portal_TriggerWarpFx
  PLA : STA.b $0E : PLA : STA.b $0D
  PLX

  LDA.l Portal_ExitXLo : STA.w ANC0XL, X
  LDA.l Portal_ExitXHi : STA.w ANC0XH, X
  LDA.l Portal_ExitYLo : STA.w ANC0YL, X
  LDA.l Portal_ExitYHi : STA.w ANC0YH, X
  LDY.b $0E : LDA.w SprFloor, Y : STA.w $0C7C, X

  ; Sync Bombchu metadata if this bomb is the active Bombchu.
  TXA : INC A : CMP.l BombchuSlot : BNE .anc_cd
    LDA.l Portal_ExitDir : STA.l BombchuDirection : STA.w $0C72, X
    LDA.b #$00 : STA.l BombchuFollowing
    LDA.w SprFloor, Y : STA.l BombchuFloor
.anc_cd
  LDA.b #$18 : STA.l Portal_AncCD, X
  ; Refresh $08-$0B srcXY after Portal_ResolveExitPos clobbered DP
  LDY.b $0D
  LDA.w SprX, Y  : STA.b $08 : LDA.w SprXH, Y : STA.b $09
  LDA.w SprY, Y  : STA.b $0A : LDA.w SprYH, Y : STA.b $0B
  BRA .anc_next

.anc_next16
  SEP #$20
.anc_next
  DEX : BMI +
    BRL .anc_loop
  +

  ; --- Pass B: Sprites (Thrown $EC, Enemy Projectiles, Grounded Non-Boss Enemies) ---
  LDX.b #$0F
.spr_loop
  CPX.b $0D : BEQ .spr_skip
  CPX.b $0E : BEQ .spr_skip
  LDA.l Portal_SprCD, X : BNE .spr_skip

  LDA.w SprState, X
  CMP.b #$09 : BEQ .st_ok
  CMP.b #$0B : BNE .spr_skip
.st_ok
  LDY.b $0D
  LDA.w SprFloor, X : CMP.w SprFloor, Y : BEQ .spr_chk_xy
.spr_skip
    BRL .spr_next
.spr_chk_xy

  LDA.w SprX, X : STA.b $00 : LDA.w SprXH, X : STA.b $01
  REP #$20
  LDA.b $00 : SEC : SBC.b $08 : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$000E : BCC + : BRL .spr_next16 : +
  SEP #$20
  LDA.w SprY, X : STA.b $02 : LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $02 : SEC : SBC.b $0A : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$000E : BCC + : BRL .spr_next16 : +
  SEP #$20

  ; Classify Sprite X; store desired cooldown in A (0 = not warpable).
  LDA.w SprType, X
  CMP.b #$EC : BNE .chk_proj
    LDA.w SprState, X : CMP.b #$09 : BNE .spr_skip
    LDA.w SprMiscD, X : BNE .spr_skip ; still carried on Link's head
    LDA.w SprXSpeed, X : ORA.w SprYSpeed, X : BEQ .spr_skip
    LDA.b #$18 ; Thrown pot/bush/stone cooldown
    BRA .do_spr_warp

.chk_proj
  PHX
  LDX.b #7
.proj_cmp
  CMP.l PortalRod_ProjTypes, X : BEQ .is_proj
  DEX : BPL .proj_cmp
  PLX
  BRA .chk_enemy
.is_proj
  PLX
  LDA.w SprState, X : CMP.b #$09 : BNE .spr_skip
  LDA.b #$14 ; Projectile cooldown
  BRA .do_spr_warp

.chk_enemy
  CMP.b #$03 : BEQ .spr_skip2
  CMP.b #$1C : BEQ .spr_skip2
  CMP.b #$1E : BEQ .spr_skip2
  CMP.b #$79 : BEQ .spr_skip2
  CMP.b #$B2 : BEQ .spr_skip2
  CMP.b #$D5 : BCS .spr_skip2
  LDA.w SprNbrOAM, X : BMI .spr_skip2        ; NPC / harmless
  LDA.w SprGfxProps, X : BIT.b #$40 : BNE .spr_skip2 ; boss / invuln
  LDA.w SprDefl, X : BIT.b #$20 : BNE .spr_skip2     ; boss-class / immovable
  LDA.w SprHitbox, X : BIT.b #$40 : BNE .spr_skip2   ; stationary object
  LDA.w SprHealth, X : BEQ .spr_skip2
  CMP.b #$18 : BCS .spr_skip2                ; high-HP miniboss/boss
  LDA.w SprHeight, X : CMP.b #$08 : BCC .enemy_ok    ; high airborne
.spr_skip2
    BRL .spr_next
.enemy_ok
  LDA.b #$28 ; Grounded enemy cooldown

.do_spr_warp
  PHA ; save cooldown
  PHX ; save traveler sprite slot
  LDA.b $0D : PHA : LDA.b $0E : PHA
  LDX.b $0D : LDY.b $0E
  JSR Portal_ResolveExitPos
  JSR Portal_TriggerWarpFx
  PLA : STA.b $0E : PLA : STA.b $0D
  PLX ; restore traveler sprite slot
  PLA ; restore cooldown
  STA.l Portal_SprCD, X

  LDA.l Portal_ExitXLo : STA.w SprX, X
  LDA.l Portal_ExitXHi : STA.w SprXH, X
  LDA.l Portal_ExitYLo : STA.w SprY, X
  LDA.l Portal_ExitYHi : STA.w SprYH, X
  LDY.b $0E : LDA.w SprFloor, Y : STA.w SprFloor, X

  ; Lift thrown objects ($EC) >= 8px so they sail clear out of the dest portal.
  LDA.w SprType, X : CMP.b #$EC : BNE .refresh_src
    LDA.w SprHeight, X : CMP.b #$08 : BCS .refresh_src
      LDA.b #$08 : STA.w SprHeight, X
.refresh_src
  LDY.b $0D
  LDA.w SprX, Y  : STA.b $08 : LDA.w SprXH, Y : STA.b $09
  LDA.w SprY, Y  : STA.b $0A : LDA.w SprYH, Y : STA.b $0B
  BRA .spr_next

.spr_next16
  SEP #$20
.spr_next
  DEX : BMI .done
  BRL .spr_loop

.done
  REP #$20
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  PLY : PLX
  PLB
  RTL
}

; Clockwork Beetle vs Portal ($03) warp check (called from Col21_TickBeetle).
; Entry: M=8/X=8, DBR=$7E, Y=portal sprite slot $03.
; Out: C=1 if Beetle warped cleanly (continues flight from exit), C=0 if not warped.
; Preserves X, Y, DBR, DP $00-$0F.
Portal_CheckBeetleWarp_Long:
{
  PHB : LDA.b #$00 : PHA : PLB
  PHX : PHY
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  SEP #$20

  JSR Portal_TickGlobalTimers
  LDA.l Portal_BeetleCD : BNE .no_near
  LDA.w SprFloor, Y : CMP.b $EE : BNE .no_near

  LDA.w SprSubtype, Y : CMP.b #$02 : BEQ .from_blue
  CMP.b #$01 : BNE .no_near
    LDX.w BlueSpriteIndex : LDA.b #$02 : BRA .chk_dst
.from_blue
  LDX.w OrangeSpriteIndex : LDA.b #$01
.chk_dst
  CPX.b #$10 : BCS .no_near
  CMP.w SprSubtype, X : BNE .no_near
  LDA.w SprType, X  : CMP.b #$03 : BNE .no_near
  LDA.w SprState, X : CMP.b #$09 : BNE .no_near
  LDA.w SprFloor, X : CMP.w SprFloor, Y : BNE .no_near
  LDA.w SprXH, X    : CMP.w SprXH, Y    : BNE .no_near
  LDA.w SprYH, X    : CMP.w SprYH, Y    : BEQ .page_ok
.no_near
    BRL .no
.page_ok

  ; Ensure destination lies within current visible viewport [0,$F1) x [0,$D1)
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b $E8 : CMP.w #$00D1 : BCS .no16
  SEP #$20
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $E2 : CMP.w #$00F1 : BCS .no16
  SEP #$20

  ; Swap registers for Portal_ResolveExitPos: X=source (was Y), Y=dest (was X).
  PHX : TYA : TAX : PLY
  JSR Portal_ResolveExitPos
  JSR Portal_TriggerWarpFx

  LDA.l Portal_ExitXLo : STA.l Beetle_XLo
  LDA.l Portal_ExitXHi : STA.l Beetle_XHi
  LDA.l Portal_ExitYLo : STA.l Beetle_YLo
  LDA.l Portal_ExitYHi : STA.l Beetle_YHi
  LDA.l Portal_ExitDir : ASL A : STA.l Beetle_Dir ; 0=U, 2=D, 4=L, 6=R
  LDA.b #$20 : STA.l Portal_BeetleCD

  REP #$20
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  PLY : PLX : PLB
  SEC : RTL

.no16
  SEP #$20
.no
  REP #$20
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  PLY : PLX : PLB
  CLC : RTL
}

; Long wrapper preserving X, Y, DBR, DP $00-$0F for GustJar_FindPortalExit.
; Entry: Y=dest portal slot (also uses X as source slot), M=8/X=8.
Portal_ResolveExitPos_Long:
{
  PHB : LDA.b #$00 : PHA : PLB
  PHX : PHY
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  SEP #$20

  JSR Portal_ResolveExitPos

  REP #$20
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  PLY : PLX
  PLB
  RTL
}

PortalRod_Bank66End:
print "Bank66 PortalRod End: ", pc, " (", dec($670000-pc()), " bytes free)"
assert pc() <= $66FB00, "Items/portal_rod.asm Bank $66 slice exceeded $66FAFF (before Cutscene Director scripts at $66FB00)"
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
