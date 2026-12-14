; ==============================================================================
; Masks/form_abilities.asm — Decoupled Mask & Form Abilities (Phase 1 + Phase 2)
; ==============================================================================
; Dedicated ROM Bank $6E tail slice ($6EE000..$6EFFFF, 8,192 B), strictly above
; Items/abyss_gbc_items_fx.asm (asserted <= $6EE000).
; Volatile runtime WRAM: $7ECF60..$7ECF8F (48 B, Core/symbols.asm).
;
; IMPORTANT (Bank $6E LoROM rule):
;   Bank $6E does NOT mirror $0000..$1FFF. Direct Page ($00..$FF) accesses work
;   with .b regardless of DBR, while WRAM $0100..$1FFF / $7ECFxx / $7EF3xx
;   must use explicit .l 24-bit long addressing (except inside FormAnim_PoseOamHook
;   where caller DBR=$0D is preserved for ($90),Y / ($92),Y OAM writes).
;   Bank $6E tables are always read with .l 24-bit addressing.
; ==============================================================================

!Form_CurrentMask    = $7E02B2
!Form_ZoraDiving     = $7E0000+!ZoraDiving
!Form_OamAllocB      = $0DBA84
!Form_OamAllocC      = $0DBA88
!Form_OWTileAct      = $1BBD7A
!Form_SparkleAncilla = $0993C2
!Form_LinkDragXLo    = $7E0B7C
!Form_LinkDragYLo    = $7E0B7E

pushpc
org $6EE000 ; @manifest-org-bank=$6E
FormAbilities_Bank6EStart:

; ------------------------------------------------------------------------------
; Static Bank $6E Lookup Tables
; ------------------------------------------------------------------------------
; U=0(6), D=2(0), L=4(2), R=6(4) -> spin ring start in 2..9 (matching ExtraMasks)
FormAbilities_SpinDirStart:
  db $04, $00, $02, $06

; Clockwise facing rotation table indexed by (saved_dir>>1 + phase)&3
; -> 0=Up, 6=Right, 2=Down, 4=Left
FormAbilities_SpinFaceRing:
  db $00, $06, $02, $04

; Map LinkFaceDir ($00=U, $02=D, $04=L, $06=R) -> clockwise phase (0, 2, 3, 1)
FormAbilities_DirToPhase:
  db $00, $02, $03, $01

; 16-bit signed X/Y step vectors indexed by LinkFaceDir>>1 (U, D, L, R)
FormAbilities_DirXLo:   db $00, $00, $FF, $01
FormAbilities_DirXHi:   db $00, $00, $FF, $00
FormAbilities_DirYLo:   db $FF, $01, $00, $00
FormAbilities_DirYHi:   db $FF, $00, $00, $00

; 14-frame Deku Water-Hop Z arc (indexed by DekuWater_HopTimer 0..13)
FormAbilities_WaterHopZ:
  db $00, $02, $04, $06, $08, $09, $0A, $0A, $09, $08, $07, $05, $03, $01

; 4-step Deku Spin leaf swirl OAM offsets (dx, dy pairs across 8 frames)
FormAbilities_SpinSwirlDX:
  db $F4, $0C, $00, $00, $0C, $F4, $F8, $08
FormAbilities_SpinSwirlDY:
  db $00, $00, $F4, $0C, $00, $00, $F6, $06

; 4 diagonal offsets (dx_sign, dy_sign) for Moosh Ground-Pound shockwave puffs
FormAbilities_ShockQuadX:
  db $FF, $01, $FF, $01
FormAbilities_ShockQuadY:
  db $FF, $FF, $01, $01

; 4 cardinal foliage probe offsets relative to Link ($22, $20)
; Down is +$1C: Link blocked by a bush below stands at Y = bush_top - 24,
; so +$14 landed 4px above it and never cut (Tail Pond/$15 ledge, 2026-12-02).
FormAbilities_BushProbeX:
  dw $0008, $0008, $FFFC, $0014
FormAbilities_BushProbeY:
  dw $FFFC, $001C, $000A, $000A

; BG priority lookup indexed by layer ($EE & 3)
FormAbilities_OamPrioTbl:
  db $20, $30, $20, $20

; 14-frame Wolf B Pounce Z-arc (indexed by WolfPounce_Timer 0..13)
FormAbilities_WolfPounceZ:
  db $00, $01, $02, $03, $04, $05, $05, $05, $04, $03, $02, $01, $01, $00

; 16-frame Bunny Hood X Long-Leap Z-arc (indexed by BunnyHop_Timer 0..15)
FormAbilities_BunnyHopZ:
  db $00, $02, $04, $06, $08, $0A, $0B, $0C, $0C, $0B, $0A, $08, $06, $04, $02, $00

; 16-bit forward 10px center offsets for Wolf Pounce Bite (indexed by dir&6: U,D,L,R)
FormAbilities_WolfFwdX10:
  dw $0000, $0000, $FFF6, $000A
FormAbilities_WolfFwdY10:
  dw $FFF6, $000A, $0000, $0000

; 8-bit forward 12px slash VFX offsets & directional OAM flip bits (U, D, L, R)
; (Up=$80 V-flip, Down=$00, Left=$40 H-flip, Right=$00 for 16x16 VRAM $07 claws)
FormAbilities_WolfSlashX:
  db $00, $00, $F4, $0C
FormAbilities_WolfSlashY:
  db $F4, $0C, $00, $00
FormAbilities_WolfClawDY:
  db $F6, $0E, $00, $00
FormAbilities_WolfClawFlip:
  db $80, $00, $40, $00

; 8-step orbiting spark offsets (r=13px, U/UR/R/DR/D/DL/L/UL) for Zora Electric Barrier
FormAbilities_SparkOrbitDX:
  db $00, $09, $0D, $09, $00, $F7, $F3, $F7
FormAbilities_SparkOrbitDY:
  db $F3, $F7, $00, $09, $0D, $09, $00, $F7

; ==============================================================================
; 1. FormAbilities_ClearAll & Shared $037B Ownership Helpers
; ==============================================================================
; Zeroes $7ECF60..$7ECF8F (48 B) and sets FormAnim_Pose = #$FF.
; Safely clears $037B only if FormAbilities bits 0..2 owned it, $55 == 0,
; and !ZoraDiving == 0. Preserves X, Y, DBR, caller M/X.
FormAbilities_ClearAll:
{
  PHP
  SEP #$30
  PHX
  LDA.l FormAnim_Flags : BIT.b #$07 : BEQ .no_invuln_restore
    LDA.b $55 : ORA.l !Form_ZoraDiving : BNE .no_invuln_restore
      LDA.b #$00 : STA.l $7E037B
  .no_invuln_restore
  LDA.b #$00
  LDX.b #$2F
  -
    STA.l FormAbilities_WramStart, X
    DEX
    BPL -
if defined("MINISH_HOP_WRAM_DEFINED")
  LDX.b #(MinishHop_WramEnd-MinishHop_WramStart-1)
  -
    STA.l MinishHop_WramStart, X
    DEX
    BPL -
endif
  LDA.b #$FF : STA.l FormAnim_Pose
  LDA.b $1B : EOR.b $8A : EOR.b $A0 : STA.l FormAction_AreaKey
  PLX
  PLP
  RTL
}

; Acquire FormAnim_Flags $037B ownership bit in A (#$01/$02/$04). Entry/Exit: M=8.
FormAbilities_AcquireInvulnBit:
{
  PHA
  LDA.l $7E037B : BEQ .grant
  LDA.l FormAnim_Flags : BIT.b #$07 : BEQ .skip ; external owner ($55/dive/hit) holds $037B
  .grant
    LDA.b #$01 : STA.l $7E037B
    PLA : ORA.l FormAnim_Flags : STA.l FormAnim_Flags
    RTS
  .skip
  PLA
  RTS
}

; Release FormAnim_Flags $037B ownership bit in A (#$01/$02/$04). Entry/Exit: M=8.
; Preserves $037B if FormAnim_Flags did not own the bit being released.
FormAbilities_ReleaseInvulnBit:
{
  PHX
  TAX
  AND.l FormAnim_Flags : BEQ .done
    TXA : EOR.b #$FF : AND.l FormAnim_Flags : STA.l FormAnim_Flags
    BIT.b #$07 : BNE .done
      LDA.b $55 : ORA.l !Form_ZoraDiving : BNE .done
        LDA.b #$00 : STA.l $7E037B
  .done
  PLX
  RTS
}

; Maintain $037B while caller's FormAnim_Flags bit in A (#$01/$02/$04) is active.
FormAbilities_MaintainInvulnBit:
{
  AND.l FormAnim_Flags : BEQ .done
    LDA.b #$01 : STA.l $7E037B
  .done
  RTS
}

; ==============================================================================
; Internal helper: FormAbilities_RestoreShellInvuln (compat wrapper for bit 0)
; ==============================================================================
FormAbilities_RestoreShellInvuln:
{
  LDA.b #$01
  JMP FormAbilities_ReleaseInvulnBit
}

; ==============================================================================
; Internal helper: FormAbilities_ApplyDirDrag
; Entry: M=8, X=8. Adds 16-bit signed drag (X_index 0..3) of magnitude A (+1/+2)
; to !Form_LinkDragXLo / !Form_LinkDragYLo. Preserves X, Y.
; ==============================================================================
FormAbilities_ApplyDirDrag:
{
  STA.b $0F ; magnitude (1 or 2)
  .loop
    LDA.l FormAbilities_DirXLo, X
    BEQ .do_y
    CLC : ADC.l !Form_LinkDragXLo : STA.l !Form_LinkDragXLo
    LDA.l FormAbilities_DirXHi, X
    ADC.l !Form_LinkDragXLo+1 : STA.l !Form_LinkDragXLo+1
  .do_y
    LDA.l FormAbilities_DirYLo, X
    BEQ .next
    CLC : ADC.l !Form_LinkDragYLo : STA.l !Form_LinkDragYLo
    LDA.l FormAbilities_DirYHi, X
    ADC.l !Form_LinkDragYLo+1 : STA.l !Form_LinkDragYLo+1
  .next
    DEC.b $0F : BNE .loop
  RTS
}

; ==============================================================================
; Internal helper: FormAbilities_RadialHitSprites
; Entry: M=8, X=8. Saves/restores DP $00..$09, X, Y.
; Inputs:
;   $00 = radius px (8-bit, <= 127)
;   $01 = damage (0 = stun+knockback only, >0 = deal damage)
;   $02 = stun timer ($0B58) when surviving/stunned
;   $03/$04 = center X16 (or LinkX $22)
;   $05/$06 = center Y16 (or LinkY $20)
; Preserves Link state; scans sprite slots Y = 0..15 ($0F..0).
; ==============================================================================
FormAbilities_DekuSpinHitSprites:
  LDA.b #$8A                           ; keep room-placed spike blocks on their authored axis
  BRA FormAbilities_RadialHitSprites_scan

FormAbilities_RadialHitSprites:
{
  LDA.b #$FF                           ; other abilities use their ordinary target filters
.scan
  PHB : PHX : PHY
  PHA                                  ; additional sprite type to exclude on this call
  LDA.b #$7E : PHA : PLB
  LDY.b #$0F
  .spr_loop
    LDA.w $0DD0, Y : CMP.b #$09 : BNE .skip_spr ; SprState == active ($09)
    LDA.w $0F00, Y : ORA.w $0EF0, Y : BNE .skip_spr ; SprPause ($0F00) / SprDeath ($0EF0)
    LDA.w $0F20, Y : CMP.b $EE : BNE .skip_spr ; SprFloor == $EE
    LDA.w $0E20, Y                              ; SprType exclusion list
    CMP.b #$03 : BEQ .skip_spr
    CMP.b #$1C : BEQ .skip_spr
    CMP.b #$1E : BEQ .skip_spr
    CMP.b #$79 : BEQ .skip_spr
    CMP.b #$B2 : BEQ .skip_spr
    CMP.b #$D5 : BCS .skip_spr
    CMP 1,S : BNE +                    ; only Deku spin requests the $8A check
      LDA.w $0E90, Y : BEQ .skip_spr   ; preserve the separate Mothula-spawned variant
    +
    LDA.w $0E40, Y : BMI .skip_spr             ; SprNbrOAM bit 7 = harmless/NPC
    LDA.w $0E60, Y : BIT.b #$40 : BNE .skip_spr ; SprGfxProps bit 6 = impervious
    LDA.w $0CAA, Y : BIT.b #$40 : BNE .skip_spr ; SprProps bit 6 = impervious
    LDA.w $0CD2, Y : BIT.b #$40 : BNE .skip_spr ; SprHitbox bit 6 = stasis
    LDA.w $0E50, Y : BNE .chk_dist             ; SprHealth != 0
  .skip_spr
    BRL .next_near

  .chk_dist
    ; X distance |SprX16 - CenterX16| < radius
    LDA.w $0D10, Y : STA.b $07
    LDA.w $0D30, Y : STA.b $08
    REP #$20
    LDA.b $07 : SEC : SBC.b $03
    BPL + : EOR.w #$FFFF : INC A : +
    CMP.w #$0080 : BCS .next_sep
    SEP #$20
    CMP.b $00 : BCS .next_near

    ; Y distance |SprY16 - CenterY16| < radius
    LDA.w $0D00, Y : STA.b $07
    LDA.w $0D20, Y : STA.b $08
    REP #$20
    LDA.b $07 : SEC : SBC.b $05
    BPL + : EOR.w #$FFFF : INC A : +
    CMP.w #$0080 : BCS .next_sep
    SEP #$20
    CMP.b $00 : BCS .next_near

    ; Hit confirmed! Compute directional knockback ($07=X, $08=Y) away from center.
    LDA.w $0D10, Y : SEC : SBC.b $03
    BEQ .kx0 : BPL .kx_pos
      LDA.b #$E0 : BRA .store_kx
    .kx_pos
      LDA.b #$20 : BRA .store_kx
    .kx0
      LDA.b #$00
    .store_kx
    STA.b $07

    LDA.w $0D00, Y : SEC : SBC.b $05
    BEQ .ky0 : BPL .ky_pos
      LDA.b #$E0 : BRA .store_ky
    .ky_pos
      LDA.b #$20 : BRA .store_ky
    .ky0
      LDA.b #$00
    .store_ky
    STA.b $08
    BRA .apply_hit

  .next_sep
    SEP #$20
  .next_near
    DEY : BMI .done
    BRL .spr_loop
  .done
    PLA : PLY : PLX : PLB
    RTS

  .apply_hit
    LDA.b $01 : BEQ .stun_only
      LDA.w $0E50, Y : SEC : SBC.b $01
      BEQ .kill_spr : BCC .kill_spr
        STA.w $0E50, Y
        BRA .stun_and_recoil
    .kill_spr
      LDA.b #$00 : STA.w $0E50, Y
      LDA.b #$06 : STA.w $0DD0, Y ; SprState = death
      LDA.b #$0F : STA.w $0DF0, Y
      LDA.b #$08 : STA.w $012F
      BRA .apply_recoil

  .stun_only
  .stun_and_recoil
    LDA.b #$0B : STA.w $0DD0, Y    ; SprState = stunned
    LDA.b $02  : STA.w $0B58, Y    ; SprStunTimer
    LDA.b #$40 : STA.w $0DF0, Y    ; SprTimerA
    LDA.b #$08 : STA.w $012F
  .apply_recoil
    LDA.b #$10 : STA.w $0EA0, Y    ; SprRecoil
    LDA.b $08  : STA.w $0F30, Y    ; SprYRecoil
    LDA.b $07  : STA.w $0F40, Y    ; SprXRecoil
    BRA .next_near
}

; ==============================================================================
; Internal helper: FormAbilities_CutBushAt
; Entry: M=8, X=8. Checks Overworld bush ($0036/$072A) or tall grass ($037E)
; at ($02=X16, $00=Y16) and invokes HandleItemTileAction_Overworld ($1BBD7A).
; Preserves X, Y, DBR, DP $08..$0F.
; ==============================================================================
FormAbilities_CutBushAt:
{
  LDA.b $1B : BEQ +
    RTS
  +
  PHX : PHY
  REP #$30
  LDA.b $00 : SEC : SBC.b $E8 : CMP.w #$00E0 : BCS .miss16
  LDA.b $02 : SEC : SBC.b $E2 : CMP.w #$0100 : BCS .miss16
  LDA.l $7E1000 : CMP.w #$00D0 : BCS .miss16
  LSR.b $02 : LSR.b $02 : LSR.b $02
  LDA.b $00 : SEC : SBC.l $7E0708 : AND.l $7E070A : ASL #3 : STA.b $06
  LDA.b $02 : SEC : SBC.l $7E070C : AND.l $7E070E : CLC : ADC.b $06 : TAX
  LDA.l $7E2000, X
  CMP.w #$0036 : BEQ .cut
  CMP.w #$072A : BEQ .cut
  CMP.w #$037E : BEQ .cut
  .miss16
  SEP #$30
  PLY : PLX
  RTS
  .cut
  PHB
  LDA.l $7E0301 : PHA
  LDA.l $7E037A : PHA
  ; $0301 = 0 takes the default branch of $1BBD7A, which cuts $0036/$072A
  ; bushes and $037E grass. Bit $02 (hammer) only handles pegs there and
  ; plays the hammer SFX, so the spin never cut anything (2026-12-02).
  LDA.w #$0000 : STA.l $7E0301
  LDA.w #$0000 : STA.l $7E037A
  SEP #$30
  LDA.b #$00 : PHA : PLB
  JSL !Form_OWTileAct
  REP #$20
  PLA : STA.l $7E037A
  PLA : STA.l $7E0301
  SEP #$30
  PLB
  PLY : PLX
  RTS
}

FormAbilities_CutBushAt_Long:
  JSR FormAbilities_CutBushAt
  RTL

; Cut bushes/grass at 4 cardinal points around Link during Deku Spin.
FormAbilities_SpinCutFoliage:
{
  LDA.b $1B : BNE .done
  PHX
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $06 : PHA
  SEP #$20
  LDX.b #$06
  .dir_loop
    REP #$20
    LDA.b $22 : CLC : ADC.l FormAbilities_BushProbeX, X : STA.b $02
    LDA.b $20 : CLC : ADC.l FormAbilities_BushProbeY, X : STA.b $00
    SEP #$20
    JSR FormAbilities_CutBushAt
    DEX : DEX
    BPL .dir_loop

  REP #$20
  PLA : STA.b $06 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  PLX
  .done
  RTS
}

; ==============================================================================
; 2. FormAbilities_CancelAllOnTransition
; ==============================================================================
; Called when FormAction_AreaKey ($1B ^ $8A ^ $A0) changes.
; Clears all active Phase 1 + Phase 2 abilities cleanly without leaving Link
; stuck airborne or with forced invuln/speed.
FormAbilities_CancelAllOnTransition:
{
  LDA.l FormAnim_Flags : BIT.b #$07 : BEQ .invuln_done
    LDA.b #$00 : STA.l FormAnim_Flags
    LDA.b $55 : ORA.l !Form_ZoraDiving : BNE .invuln_done
      LDA.b #$00 : STA.l $7E037B
  .invuln_done
  LDA.l !Form_CurrentMask : CMP.b #$07 : BNE .not_moosh
    LDA.b $5D : CMP.b #$0A : BEQ .end_moosh
    LDA.l Moosh_State : BEQ .not_moosh
    .end_moosh
    JSL Moosh_EndHover
  .not_moosh
  LDA.l DekuSpin_Timer : BEQ +
    LDA.l DekuSpin_SavedDir : STA.b $2F
  +
  LDA.l DekuWater_HopTimer : ORA.l WolfPounce_Timer : ORA.l BunnyHop_Timer : BEQ +
    STZ.b $24 : STZ.b $25
  +
  LDA.b #$00
  STA.l FormAnim_Frame
  STA.l FormAnim_Timer
  STA.l FormAction_Cooldown
  ; Zero $7ECF66..$7ECF89 while preserving Moosh_Stamina ($7ECF67).
  PHX
  LDA.l Moosh_Stamina : PHA
  LDX.b #(ZoraSwipe_CD-Moosh_State)
  LDA.b #$00
.clr_loop
  STA.l Moosh_State, X
  DEX : BPL .clr_loop
  PLA : STA.l Moosh_Stamina
  PLX
  LDA.b #$FF : STA.l FormAnim_Pose
  RTS
}

; ==============================================================================
; 3. FormAbilities_FrameTick
; ==============================================================================
; Chained from LinkMain_FrameHook (M=8). Preserves A, X, Y, M/X, DBR.
FormAbilities_FrameTick:
{
  PHP
  SEP #$20
  PHA
  ; Fast idle exit before saving X/Y or DP $00..$0E when area unchanged,
  ; link is in base/GBC/non-ability mask, and all FormAbilities timers/CDs are 0.
  LDA.b $1B : EOR.b $8A : EOR.b $A0 : CMP.l FormAction_AreaKey : BNE .full
  LDA.l !Form_CurrentMask
  BEQ .chk_idle
  CMP.b #$06 : BEQ .chk_idle
  CMP.b #$08 : BCC .full
.chk_idle
  REP #$20
  LDA.l $7ECF62 ; FormAnim_Timer | (FormAnim_Flags << 8)
  ORA.l $7ECF71 : ORA.l $7ECF73 : ORA.l $7ECF75
  ORA.l $7ECF7A : ORA.l $7ECF7E : ORA.l $7ECF80
  ORA.l $7ECF82 : ORA.l $7ECF84 : ORA.l $7ECF88
  BNE .full16
  SEP #$20
  LDA.l FormAction_Cooldown : ORA.l Moosh_State
  ORA.l DekuSpin_Timer : ORA.l WolfHowl_Timer : ORA.l MinishScurry_CD
  BNE .full
  PLA
  PLP
  RTL
.full16
  SEP #$20
.full
  SEP #$10
  PHX : PHY
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0E : PHA
  SEP #$20

  ; Area/room transition guard ($1B ^ $8A ^ $A0) runs in every frame/module
  LDA.b $1B : EOR.b $8A : EOR.b $A0
  CMP.l FormAction_AreaKey : BEQ .area_ok
    STA.l FormAction_AreaKey
    JSR FormAbilities_CancelAllOnTransition
  .area_ok

  ; Form-change cleanup guards
  LDA.l !Form_CurrentMask : CMP.b #$01 : BEQ .mask_deku_chk_ok
    LDA.l DekuSpin_Timer : BEQ +
      LDA.b #$00 : STA.l DekuSpin_Timer : STA.l FormAnim_Timer
      LDA.b #$FF : STA.l FormAnim_Pose
    +
    LDA.l DekuShell_Timer : BEQ +
      LDA.b #$00 : STA.l DekuShell_Timer : STA.l FormAnim_Timer
      LDA.b #$FF : STA.l FormAnim_Pose
      LDA.b #$01 : JSR FormAbilities_ReleaseInvulnBit
    +
    LDA.l DekuWater_HopTimer : ORA.l DekuWater_Hops : BEQ +
      LDA.b #$00 : STA.l DekuWater_HopTimer : STA.l DekuWater_Hops
    +
  .mask_deku_chk_ok
  LDA.l !Form_CurrentMask : CMP.b #$07 : BNE .clear_moosh_chk
    BRA .mask_moosh_chk_ok
  .clear_moosh_chk
    LDA.l Moosh_State : BEQ .mask_moosh_chk_ok
      LDA.b #$00 : STA.l Moosh_State : STA.l Moosh_Timer
      STA.l Moosh_ZSub : STA.l Moosh_SwoopSpeed
  .mask_moosh_chk_ok
  LDA.l !Form_CurrentMask : CMP.b #$03 : BEQ .mask_wolf_chk_ok
    LDA.l WolfPounce_Timer : BEQ +
      STZ.b $24 : STZ.b $25
      LDA.b #$00 : STA.l WolfPounce_Timer : STA.l FormAnim_Timer
      LDA.b #$FF : STA.l FormAnim_Pose
    +
    LDA.l WolfHowl_Timer : BEQ +
      LDA.b #$00 : STA.l WolfHowl_Timer : STA.l FormAnim_Timer
      LDA.b #$FF : STA.l FormAnim_Pose
    +
    LDA.l WolfScent_Timer : BEQ +
      LDA.b #$00 : STA.l WolfScent_Timer
    +
  .mask_wolf_chk_ok
  LDA.l !Form_CurrentMask : CMP.b #$02 : BNE .clear_zora_chk
  LDA.l !Form_ZoraDiving : BEQ .mask_zora_chk_ok
  .clear_zora_chk
    LDA.l ZoraBarrier_Timer : ORA.l ZoraSurge_Timer : ORA.l ZoraSwipe_Timer : BEQ .mask_zora_chk_ok
      LDA.b #$00 : STA.l ZoraBarrier_Timer : STA.l ZoraSurge_Timer : STA.l ZoraSwipe_Timer : STA.l FormAnim_Timer
      LDA.b #$FF : STA.l FormAnim_Pose
      LDA.b #$02 : JSR FormAbilities_ReleaseInvulnBit
  .mask_zora_chk_ok
  LDA.l !Form_CurrentMask : CMP.b #$04 : BEQ .mask_bunny_chk_ok
    LDA.l BunnyHop_Timer : BEQ .mask_bunny_chk_ok
      STZ.b $24 : STZ.b $25
      LDA.b #$00 : STA.l BunnyHop_Timer : STA.l BunnySprint_Speed : STA.l FormAnim_Timer
      LDA.b #$FF : STA.l FormAnim_Pose
  .mask_bunny_chk_ok
  LDA.l !Form_CurrentMask : CMP.b #$05 : BEQ .mask_minish_chk_ok
    LDA.l MinishScurry_Timer : BEQ .mask_minish_chk_ok
      LDA.b #$00 : STA.l MinishScurry_Timer : STA.l FormAnim_Timer
      LDA.b #$FF : STA.l FormAnim_Pose
      LDA.b #$04 : JSR FormAbilities_ReleaseInvulnBit
  .mask_minish_chk_ok

  ; Gameplay module & submodule check ($10 in {7, 9, B} and $11 == 0)
  LDA.b $11 : BNE .done_near
  LDA.b $10
  CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
  .done_near
  BRL .done
  .mod_ok

  ; Generic cooldowns & FormAnim_Timer
  LDA.l FormAction_Cooldown : BEQ + : DEC A : STA.l FormAction_Cooldown : +
  LDA.l DekuSpin_CD         : BEQ + : DEC A : STA.l DekuSpin_CD : +
  LDA.l WolfPounce_CD       : BEQ + : DEC A : STA.l WolfPounce_CD : +
  LDA.l WolfScent_Timer     : BEQ + : DEC A : STA.l WolfScent_Timer : +
  LDA.l ZoraBarrier_CD      : BEQ + : DEC A : STA.l ZoraBarrier_CD : +
  LDA.l ZoraSwipe_CD        : BEQ + : DEC A : STA.l ZoraSwipe_CD : +
  LDA.l BunnyHop_CD         : BEQ + : DEC A : STA.l BunnyHop_CD : +
  LDA.l MinishScurry_CD     : BEQ + : DEC A : STA.l MinishScurry_CD : +

  ; Zora surface swimming ($5D == 4): MaskBinding_Tick does not run in water,
  ; so dispatch Zora X Electric Barrier / Aqua-Jet Surge cleanly right here.
  LDA.l !Form_CurrentMask : CMP.b #$02 : BNE +
  LDA.b $5D : CMP.b #$04 : BNE +
  LDA.l !Form_ZoraDiving : BNE +
    JSL FormAbilities_HandleXButton
  +

  LDA.l FormAnim_Timer : BEQ .after_anim_timer
    DEC A : STA.l FormAnim_Timer
    BNE .after_anim_timer
      LDA.b #$FF : STA.l FormAnim_Pose
      LDA.b #$00 : STA.l FormAnim_Frame
  .after_anim_timer

  JSR FormAbilities_TickDekuSpin
  JSR FormAbilities_TickDekuShell
  JSR FormAbilities_TickDekuWater
  JSR FormAbilities_TickMooshCharge
  JSR FormAbilities_TickWolf
  JSR FormAbilities_TickZora
  JSR FormAbilities_TickBunny
  JSR FormAbilities_TickMinish

  .done
  REP #$20
  PLA : STA.b $0E : PLA : STA.b $08 : PLA : STA.b $06
  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$30
  PLY : PLX : PLA
  PLP
  RTL
}

FormAbilities_TickDekuSpin:
{
  LDA.l DekuSpin_Timer : BNE + : RTS : +
  LDA.b $5D : BEQ .spin_active
    ; Interrupted by state change (e.g. pit/damage/burrow)
    LDA.b #$00 : STA.l DekuSpin_Timer : STA.l FormAnim_Timer
    LDA.b #$FF : STA.l FormAnim_Pose
    LDA.l DekuSpin_SavedDir : STA.b $2F
    RTS
  .spin_active
  LDA.l DekuSpin_Timer : DEC A : STA.l DekuSpin_Timer
  BNE + : BRL .spin_finish : +
    ; Hold pose $0F, cycle 360-deg frame 2..9 & facing dir every 4 frames
    LDA.b #$0F : STA.l FormAnim_Pose
    LDA.b #$01 : STA.l FormAnim_Timer
    LDA.b #14 : SEC : SBC.l DekuSpin_Timer : STA.b $00 ; step 1..13
    LDA.l DekuSpin_SavedDir : LSR A : AND.b #$03 : TAX
    LDA.b $00 : CLC : ADC.l FormAbilities_SpinDirStart, X
    AND.b #$07 : CLC : ADC.b #$02 : STA.l FormAnim_Frame

    ; Cycle facing: phase = (saved_phase + step/4) & 3
    LDA.l FormAbilities_DirToPhase, X : PHA
    LDA.b $00 : LSR #2 : CLC : ADC 1,S : AND.b #$03 : TAX
    PLA
    LDA.l FormAbilities_SpinFaceRing, X : STA.b $2F

    ; Brief forward burst during first 4 frames (timer >= 10)
    LDA.l DekuSpin_Timer : CMP.b #10 : BCC .spin_no_burst
      LDA.l DekuSpin_SavedDir : LSR A : AND.b #$03 : TAX
      LDA.b #$02
      JSR FormAbilities_ApplyDirDrag
    .spin_no_burst

    ; Radial 22px enemy hit check & foliage cut every other frame
    LDA.l DekuSpin_Timer : AND.b #$01 : BNE .ret
      LDA.b #22 : STA.b $00
      LDA.b #$01 : STA.b $01
      LDA.b #$18 : STA.b $02
      LDA.b $22 : STA.b $03 : LDA.b $23 : STA.b $04
      LDA.b $20 : STA.b $05 : LDA.b $21 : STA.b $06
      JSR FormAbilities_DekuSpinHitSprites
      JSR FormAbilities_SpinCutFoliage
    .ret
    RTS

  .spin_finish
    LDA.l DekuSpin_SavedDir : STA.b $2F
    LDA.b #$FF : STA.l FormAnim_Pose
    LDA.b #$00 : STA.l FormAnim_Frame : STA.l FormAnim_Timer
    RTS
}

FormAbilities_TickDekuShell:
{
  LDA.l DekuShell_Timer : BNE + : RTS : +
  LDA.b $5D : BEQ .shell_active
    LDA.b #$00 : STA.l DekuShell_Timer : STA.l FormAnim_Timer
    LDA.b #$FF : STA.l FormAnim_Pose
    JMP FormAbilities_RestoreShellInvuln
  .shell_active
  LDA.l DekuShell_Timer : DEC A : STA.l DekuShell_Timer
  BEQ .shell_finish
    LDA.b #$1F : STA.l FormAnim_Pose
    LDA.b #$00 : STA.l FormAnim_Frame
    LDA.b #$01 : STA.l FormAnim_Timer
    LDA.l FormAnim_Flags : BIT.b #$01 : BEQ .ret
      LDA.b #$01 : STA.l $7E037B
    .ret
    RTS
  .shell_finish
    JSR FormAbilities_RestoreShellInvuln
    LDA.b #$FF : STA.l FormAnim_Pose
    LDA.b #$00 : STA.l FormAnim_Frame : STA.l FormAnim_Timer
    RTS
}

FormAbilities_TickDekuWater:
{
  LDA.l !Form_CurrentMask : CMP.b #$01 : BEQ + : RTS : +
  LDA.b $5D : BEQ + : RTS : +
  LDA.l $7E02E0 : BEQ + : RTS : +
  LDA.l DekuWater_HopTimer : BEQ .water_hop_idle
    DEC A : STA.l DekuWater_HopTimer
    BEQ .water_hop_landed
      TAX
      LDA.l FormAbilities_WaterHopZ, X : STA.b $24
      STZ.b $25
      LDA.b #$05 : STA.l FormAnim_Pose
      LDA.b #$00 : STA.l FormAnim_Frame
      LDA.b #$01 : STA.l FormAnim_Timer
      LDA.l DekuWater_HopTimer : AND.b #$01 : BNE .ret
        LDA.b $2F : LSR A : AND.b #$03 : TAX
        LDA.b #$01
        JSR FormAbilities_ApplyDirDrag
      .ret
      RTS

    .water_hop_landed
      STZ.b $24 : STZ.b $25
      LDA.b #$FF : STA.l FormAnim_Pose
      LDA.b #$00 : STA.l FormAnim_Frame : STA.l FormAnim_Timer
      LDA.b #$01 : STA.l $7E0351 ; landing water ripple
      RTS

  .water_hop_idle
    LDA.l $7E0341 : ORA.l $7E0345 : ORA.l $7E0351 : BNE .on_water_surface
      LDA.b #$00 : STA.l DekuWater_Hops
      RTS

    .on_water_surface
      LDA.b DekuHover : ORA.b $6C : ORA.b $46 : BNE .ret2
      LDA.l $7E0301 : ORA.l $7E037A : BNE .ret2
      LDA.b $F6 : BIT.b #$80 : BEQ .ret2
      LDA.l DekuWater_Hops : CMP.b #$05 : BCS .ret2
        INC A : STA.l DekuWater_Hops
        LDA.b #14 : STA.l DekuWater_HopTimer : STA.l FormAnim_Timer
        LDA.b #$08 : STA.b $24 : STZ.b $25
        LDA.b #$05 : STA.l FormAnim_Pose
        LDA.b #$00 : STA.l FormAnim_Frame
        LDA.b #$01 : STA.l $7E0351
        LDA.b #$28 : STA.l $7E012E
    .ret2
    RTS
}

FormAbilities_TickMooshCharge:
{
  LDA.l !Form_CurrentMask : CMP.b #$07 : BEQ + : RTS : +
  LDA.l Moosh_State : CMP.b #$04 : BEQ + : RTS : +
  LDA.b $5D : BEQ .charge_grounded
    LDA.b #$00 : STA.l Moosh_State : STA.l Moosh_Timer
    RTS
  .charge_grounded
  LDA.l Moosh_Timer : BEQ .charge_end
    DEC A : STA.l Moosh_Timer
    BEQ .charge_end
      LDA.b #$1C : STA.l FormAnim_Pose
      LDA.l Moosh_Timer : LSR #2 : AND.b #$01 : STA.l FormAnim_Frame
      LDA.b #$01 : STA.l FormAnim_Timer
      LDA.b $F0 : AND.b #$0F : BNE .ret
        LDA.b $2F : LSR A : AND.b #$03 : TAX
        LDA.b #$01
        JSR FormAbilities_ApplyDirDrag
      .ret
      RTS
  .charge_end
    LDA.b #$00 : STA.l Moosh_State : STA.l FormAnim_Frame : STA.l FormAnim_Timer
    LDA.b #$FF : STA.l FormAnim_Pose
    RTS
}

; --- Wolf Form ($03) per-frame tick: B Pounce Lunge Bite & X Howl pose ---
FormAbilities_TickWolf:
{
  LDA.l !Form_CurrentMask : CMP.b #$03 : BEQ + : RTS : +

  ; 1. Wolf B Pounce Lunge Bite
  LDA.l WolfPounce_Timer : BNE + : BRL .chk_howl : +
  LDA.b $5D : BEQ .pounce_active
    STZ.b $24 : STZ.b $25
    LDA.b #$00 : STA.l WolfPounce_Timer : STA.l FormAnim_Timer
    LDA.b #$FF : STA.l FormAnim_Pose
    BRL .chk_howl

  .pounce_active
    LDA.l WolfPounce_Timer : DEC A : STA.l WolfPounce_Timer
    BNE .pounce_step
      STZ.b $24 : STZ.b $25
      LDA.b #$FF : STA.l FormAnim_Pose
      LDA.b #$00 : STA.l FormAnim_Frame : STA.l FormAnim_Timer
      BRL .chk_howl

    .pounce_step
    TAX
    LDA.l FormAbilities_WolfPounceZ, X : STA.b $24 : STZ.b $25
    LDA.b #$01 : STA.l FormAnim_Timer
    TXA : CMP.b #$05 : BCC .pounce_bite_pose
      ; Mid-lunge (timer 13..5): Pose $1C (ArmSwing/Paw Swipe, s0->s2), +2px forward drag
      LDA.b #$1C : STA.l FormAnim_Pose
      LDA.b #13 : SEC : SBC.l WolfPounce_Timer : LSR A
      CMP.b #$03 : BCC + : LDA.b #$02 : +
      STA.l FormAnim_Frame
      LDA.l WolfPounce_Dir : LSR A : AND.b #$03 : TAX
      LDA.b #$02
      JSR FormAbilities_ApplyDirDrag
      BRA .pounce_hitbox
    .pounce_bite_pose
      ; Snap Bite finish (timer 4..1): Pose $0E Frame 1 (Forward Bite Lunge)
      LDA.b #$0E : STA.l FormAnim_Pose
      LDA.b #$01 : STA.l FormAnim_Frame

    .pounce_hitbox
    LDA.l WolfPounce_Timer : AND.b #$01 : BNE .chk_howl
      LDA.l WolfPounce_Dir : AND.b #$06 : TAX
      REP #$20
      LDA.b $22 : CLC : ADC.l FormAbilities_WolfFwdX10, X : STA.b $03
      LDA.b $20 : CLC : ADC.l FormAbilities_WolfFwdY10, X : STA.b $05
      LDA.b $22 : CLC : ADC.l FormAbilities_BushProbeX, X : STA.b $02
      LDA.b $20 : CLC : ADC.l FormAbilities_BushProbeY, X : STA.b $00
      SEP #$20
      LDA.b #24 : STA.b $00
      LDA.b #$02 : STA.b $01
      LDA.b #$20 : STA.b $02
      JSR FormAbilities_RadialHitSprites
      ; Reload bush coords into ($02, $00) because $00/$02 were overwritten
      LDA.l WolfPounce_Dir : AND.b #$06 : TAX
      REP #$20
      LDA.b $22 : CLC : ADC.l FormAbilities_BushProbeX, X : STA.b $02
      LDA.b $20 : CLC : ADC.l FormAbilities_BushProbeY, X : STA.b $00
      SEP #$20
      JSR FormAbilities_CutBushAt

  .chk_howl
  LDA.l WolfHowl_Timer : BEQ .ret
  LDA.b $5D : BEQ .howl_active
    LDA.b #$00 : STA.l WolfHowl_Timer : STA.l FormAnim_Timer
    LDA.b #$FF : STA.l FormAnim_Pose
    RTS
  .howl_active
  LDA.l WolfHowl_Timer : DEC A : STA.l WolfHowl_Timer
  BEQ .howl_done
    LDA.b #$1E : STA.l FormAnim_Pose ; 2-Hand Raise rearing howl (cnt=1, Frame=0 only)
    LDA.b #$01 : STA.l FormAnim_Timer
    LDA.b #$00 : STA.l FormAnim_Frame
    RTS
  .howl_done
    LDA.b #$FF : STA.l FormAnim_Pose
    LDA.b #$00 : STA.l FormAnim_Frame : STA.l FormAnim_Timer
  .ret
  RTS
}

; --- Zora Form ($02) per-frame tick: Electric Barrier, Swim Surge & Fin Swipe ---
FormAbilities_TickZora:
{
  LDA.l !Form_CurrentMask : CMP.b #$02 : BEQ + : RTS : +
  LDA.l !Form_ZoraDiving : BEQ .above_water
    LDA.b #$00 : STA.l ZoraBarrier_Timer : STA.l ZoraSurge_Timer : STA.l ZoraSwipe_Timer
    LDA.b #$02 : JMP FormAbilities_ReleaseInvulnBit

  .above_water
  LDA.l ZoraSwipe_Timer : BEQ .chk_barrier
    DEC A : STA.l ZoraSwipe_Timer
    BEQ .swipe_end
      LDA.b #$13 : STA.l FormAnim_Pose
      LDA.b #$00 : STA.l FormAnim_Frame
      LDA.b #$01 : STA.l FormAnim_Timer
      BRA .chk_barrier
    .swipe_end
      ; Keep surge/other active Zora pose intact when swipe finishes mid-surge.
      LDA.l ZoraSurge_Timer : BNE .chk_barrier
      LDA.b #$FF : STA.l FormAnim_Pose
      LDA.b #$00 : STA.l FormAnim_Frame : STA.l FormAnim_Timer

  .chk_barrier
  LDA.l ZoraBarrier_Timer : BEQ .chk_surge
    DEC A : STA.l ZoraBarrier_Timer
    BEQ .barrier_end
      LDA.b #$02 : JSR FormAbilities_MaintainInvulnBit
      ; Periodic 30px 1-dmg electric zap every 4 frames
      LDA.l ZoraBarrier_Timer : AND.b #$03 : BNE .chk_surge
        LDA.b #30  : STA.b $00
        LDA.b #$01 : STA.b $01
        LDA.b #$30 : STA.b $02
        LDA.b $22 : STA.b $03 : LDA.b $23 : STA.b $04
        LDA.b $20 : STA.b $05 : LDA.b $21 : STA.b $06
        JSR FormAbilities_RadialHitSprites
        BRA .chk_surge
    .barrier_end
      LDA.b #$02 : JSR FormAbilities_ReleaseInvulnBit

  .chk_surge
  LDA.l ZoraSurge_Timer : BEQ .ret
  LDA.b $5D : CMP.b #$04 : BEQ .surge_in_water
    LDA.b #$00 : STA.l ZoraSurge_Timer : STA.l FormAnim_Timer
    LDA.b #$FF : STA.l FormAnim_Pose
    RTS
  .surge_in_water
  LDA.l ZoraSurge_Timer : DEC A : STA.l ZoraSurge_Timer
  BEQ .surge_end
    LDA.b #$13 : STA.l FormAnim_Pose
    LDA.l ZoraSurge_Timer : LSR #2 : AND.b #$01 : STA.l FormAnim_Frame
    LDA.b #$01 : STA.l FormAnim_Timer
    LDA.b $2F : LSR A : AND.b #$03 : TAX
    LDA.b #$02
    JMP FormAbilities_ApplyDirDrag
  .surge_end
    LDA.b #$FF : STA.l FormAnim_Pose
    LDA.b #$00 : STA.l FormAnim_Frame : STA.l FormAnim_Timer
  .ret
  RTS
}

; --- Bunny Hood ($04) per-frame tick: X Sprint Long-Leap ---
FormAbilities_TickBunny:
{
  LDA.l !Form_CurrentMask : CMP.b #$04 : BEQ + : RTS : +
  LDA.l BunnyHop_Timer : BNE + : RTS : +
  LDA.b $5D : ORA.l $7E0345 : BEQ .hop_active
    STZ.b $24 : STZ.b $25
    LDA.b #$00 : STA.l BunnyHop_Timer : STA.l BunnySprint_Speed : STA.l FormAnim_Timer
    LDA.b #$FF : STA.l FormAnim_Pose
    RTS
  .hop_active
  LDA.l BunnyHop_Timer : DEC A : STA.l BunnyHop_Timer
  BEQ .hop_done
    TAX
    LDA.l FormAbilities_BunnyHopZ, X : STA.b $24 : STZ.b $25
    LDA.b #$1C : STA.l FormAnim_Pose
    LDA.b #$01 : STA.l FormAnim_Timer
    ; Step ArmSwing frame 0..2 safely
    LDA.b #16 : SEC : SBC.l BunnyHop_Timer : LSR #2
    CMP.b #$03 : BCC + : LDA.b #$02 : +
    STA.l FormAnim_Frame

    ; Air directional vault (+1 px/frame along held D-pad, or $2F if neutral)
    LDA.l BunnyHop_Timer : CMP.b #$04 : BCC .ret
      LDA.b $F0 : AND.b #$0F : BEQ .use_facing
        LDA.b $F0 : BIT.b #$08 : BEQ + : LDX.b #$00 : LDA.b #$01 : JSR FormAbilities_ApplyDirDrag : +
        LDA.b $F0 : BIT.b #$04 : BEQ + : LDX.b #$01 : LDA.b #$01 : JSR FormAbilities_ApplyDirDrag : +
        LDA.b $F0 : BIT.b #$02 : BEQ + : LDX.b #$02 : LDA.b #$01 : JSR FormAbilities_ApplyDirDrag : +
        LDA.b $F0 : BIT.b #$01 : BEQ .ret
          LDX.b #$03 : LDA.b #$01 : JMP FormAbilities_ApplyDirDrag
      .use_facing
        LDA.b $2F : LSR A : AND.b #$03 : TAX
        LDA.b #$01
        JMP FormAbilities_ApplyDirDrag
  .hop_done
    STZ.b $24 : STZ.b $25
    LDA.b #$00 : STA.l BunnySprint_Speed : STA.l FormAnim_Frame : STA.l FormAnim_Timer
    LDA.b #$FF : STA.l FormAnim_Pose
  .ret
  RTS
}

; --- Minish Form ($05) per-frame tick: B Scurry-Roll Tumble ---
FormAbilities_TickMinish:
{
  LDA.l !Form_CurrentMask : CMP.b #$05 : BEQ + : RTS : +
  LDA.l MinishScurry_Timer : BNE + : RTS : +
  LDA.b $5D : BEQ .scurry_active
    LDA.b #$00 : STA.l MinishScurry_Timer : STA.l FormAnim_Timer
    LDA.b #$FF : STA.l FormAnim_Pose
    LDA.b #$04 : JMP FormAbilities_ReleaseInvulnBit
  .scurry_active
  LDA.l MinishScurry_Timer : DEC A : STA.l MinishScurry_Timer
  BEQ .scurry_done
    LDA.b #$01 : STA.l FormAnim_Timer
    LDA.l MinishScurry_Timer
    CMP.b #$03 : BCC .crouch_finish
      ; Frames 13..3 -> Pose $1B (SpinDie tumble), frame (14 - timer)/2 in 0..5
      LDA.b #$1B : STA.l FormAnim_Pose
      LDA.b #14 : SEC : SBC.l MinishScurry_Timer : LSR A
      CMP.b #$06 : BCC + : LDA.b #$05 : +
      STA.l FormAnim_Frame
      BRA .check_iframes
    .crouch_finish
      ; Frames 2..1 -> Pose $1F (Curled crouch)
      LDA.b #$1F : STA.l FormAnim_Pose
      LDA.b #$00 : STA.l FormAnim_Frame

    .check_iframes
    LDA.l MinishScurry_Timer : CMP.b #$05 : BCC .drop_iframes
      LDA.b #$04 : JSR FormAbilities_MaintainInvulnBit
      LDA.l MinishScurry_Dir : LSR A : AND.b #$03 : TAX
      LDA.b #$02
      JMP FormAbilities_ApplyDirDrag
    .drop_iframes
      LDA.b #$04 : JSR FormAbilities_ReleaseInvulnBit
      LDA.l MinishScurry_Dir : LSR A : AND.b #$03 : TAX
      LDA.b #$01
      JMP FormAbilities_ApplyDirDrag
  .scurry_done
    LDA.b #$04 : JSR FormAbilities_ReleaseInvulnBit
    LDA.b #$FF : STA.l FormAnim_Pose
    LDA.b #$00 : STA.l FormAnim_Frame : STA.l FormAnim_Timer
  .ret
  RTS
}

; ==============================================================================
; 4. FormAnim_PoseOamHook
; ==============================================================================
; Chained at tail of GustJar_LinkPoseOamHook (Items/gust_jar.asm, right after
; GaroGlide_LinkPoseOamHook and BEFORE .done).
; Entry: M=8, X=8, DBR=$0D, Y = current LinkOAM pose, DP $00..$0F owned by OAM.
; Exit:  M=8, X=8, DBR=$0D, DP $00..$0F preserved (except $02 = FormAnim_Frame
;        when Pose override fires), X preserved, Y = FormAnim_Pose (or preserved).
FormAnim_PoseOamHook:
{
  ; Re-apply ground Z-height right before LinkOAM reads $24/$25 when $5D == 0
  ; (LinkState_Default #_0781A0 resets $24/$25 = #$FF every tick prior to OAM).
  LDA.b $5D : BNE .after_z
    LDA.l WolfPounce_Timer : BEQ .chk_bunny_z
    CMP.b #14 : BCS .chk_bunny_z
      PHX : TAX
      LDA.l FormAbilities_WolfPounceZ, X : STA.b $24 : STZ.b $25
      PLX
      BRA .after_z
    .chk_bunny_z
    LDA.l BunnyHop_Timer : BEQ .chk_water_z
    CMP.b #16 : BCS .chk_water_z
      PHX : TAX
      LDA.l FormAbilities_BunnyHopZ, X : STA.b $24 : STZ.b $25
      PLX
      BRA .after_z
    .chk_water_z
    LDA.l DekuWater_HopTimer : BEQ .after_z
    CMP.b #14 : BCS .after_z
      PHX : TAX
      LDA.l FormAbilities_WaterHopZ, X : STA.b $24 : STZ.b $25
      PLX
  .after_z

  LDA.l FormAnim_Pose : CMP.b #$FF : BEQ .after_pose
if defined("MINISH_HOP_WRAM_DEFINED")
  LDA.l MinishHop_State : CMP.b #$02 : BEQ +
endif
    LDA.l $7E02E0 : BNE .after_pose
  +
  LDA.b $5D : CMP.b #$0A : BEQ .after_pose
    LDA.l FormAnim_Pose : TAY
    LDA.l FormAnim_Frame : STA.b $02
  .after_pose

  ; Check whether any Phase 1 or Phase 2 OAM VFX is active
  LDA.l Moosh_State : CMP.b #$03 : BEQ .want_vfx
  LDA.l DekuSpin_Timer : ORA.l DekuWater_HopTimer : BNE .want_vfx
  LDA.l WolfPounce_Timer : ORA.l WolfHowl_Timer : ORA.l WolfScent_Timer : BNE .want_vfx
  LDA.l ZoraBarrier_Timer : ORA.l BunnyHop_Timer : ORA.l MinishScurry_Timer : BNE .want_vfx
    RTL

  .want_vfx
  ; Preserve X, Y (pose), DBR=$0D, M=8/X=8, and DP $00..$0F across OAM alloc/draw
  PHX : PHY
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  SEP #$20

  ; Gameplay visibility check ($11==0, $10 in {7,9,B}, $4B!=$0C, $55==0)
  LDA.b $11 : BNE .vfx_exit_near
  LDA.b $10
  CMP.b #$07 : BEQ .vfx_mod_ok
  CMP.b #$09 : BEQ .vfx_mod_ok
  CMP.b #$0B : BEQ .vfx_mod_ok
  .vfx_exit_near
  BRL .vfx_exit
  .vfx_mod_ok
  LDA.b $4B : CMP.b #$0C : BEQ .vfx_exit_near
  LDA.b $55 : BNE .vfx_exit_near

  ; Match Link's finalized BG priority ($65 & $30), fallback to layer $EE table when $65==0.
  LDA.b $65 : AND.b #$30 : BNE +
    LDA.b $EE : AND.b #$03 : TAX
    LDA.l FormAbilities_OamPrioTbl, X
  + : STA.b $04

  ; IMPORTANT ($0DBB0A contract): SpriteDraw_AllocateOAMFromRegion* ALWAYS clobbers
  ; DP $0E (requested byte count), $0F (0), and on region wraparound clobbers $0C/$0D.
  ; Every emitter below MUST load $0C/$0D/$0E AFTER Form_AllocB/C_Safe.

  ; --- A. Moosh Ground-Pound Impact Shockwave (Moosh_State == 3, Region C 4 vanilla dust puffs) ---
  LDA.l Moosh_State : CMP.b #$03 : BEQ + : BRL .chk_spin_vfx : +
    LDA.l Moosh_ShockXLo : STA.b $00
    LDA.l Moosh_ShockXHi : STA.b $01
    LDA.l Moosh_ShockYLo : STA.b $02
    LDA.l Moosh_ShockYHi : STA.b $03
    REP #$20
    LDA.b $00 : SEC : SBC.b $E2 : STA.b $00 ; BaseSX16
    LDA.b $02 : SEC : SBC.b $E8 : STA.b $02 ; BaseSY16
    SEP #$20

    ; Expansion radius r = (15 - Moosh_Timer) * 2
    LDA.b #15 : SEC : SBC.l Moosh_Timer : ASL A : STA.b $07

    LDA.b #$10 : JSR Form_AllocC_Safe : BCS + : BRL .chk_spin_vfx : +
    LDA.l Moosh_Timer
    CMP.b #10 : BCS .moosh_puff_a9
    CMP.b #$05 : BCS .moosh_puff_cf
      LDA.b #$DF : BRA .moosh_set_tile
    .moosh_puff_cf
      LDA.b #$CF : BRA .moosh_set_tile
    .moosh_puff_a9
      LDA.b #$A9
    .moosh_set_tile
    STA.b $0C
    LDA.b $04 : ORA.b #$04 : STA.b $0D     ; Pal 2 vanilla DashDust white/sky
    STZ.b $0E                              ; 8x8 size bit
    LDY.b #$00 : LDX.b #$00
    .shock_loop
      LDA.l FormAbilities_ShockQuadX, X : BPL +
        LDA.b $07 : EOR.b #$FF : INC A : BRA ++
      +
        LDA.b $07
      ++
      STA.b $0A
      LDA.l FormAbilities_ShockQuadY, X : BPL +
        LDA.b $07 : EOR.b #$FF : INC A : CLC : ADC.b #$04 : BRA ++
      +
        LDA.b $07 : CLC : ADC.b #$04
      ++
      STA.b $0B
      JSR FormAbilities_EmitOamSlot
      CPX.b #$04 : BCC .shock_loop

  .chk_spin_vfx
  LDA.l DekuSpin_Timer : BNE + : BRL .chk_water_vfx : +
    ; --- B. Deku Spin Leaf Swirl (2 x 8x8 bush leaves $C8/$C9 Pal 1 green in Region C) ---
    LDA.b #$04 : LDY.b #$06 : JSR Form_LinkScreenXY_Add

    LDA.b #$08 : JSR Form_AllocC_Safe : BCC .chk_water_vfx
    LDA.l DekuSpin_Timer : AND.b #$02 : BEQ +
      LDA.b #$C8 : BRA ++
    +
      LDA.b #$C9
    ++
    STA.b $0C                              ; green bush leaf tiles (Sheet $06)
    LDA.b $04 : ORA.b #$02 : STA.b $0D     ; Pal 1 ($1BD218) green foliage palette
    STZ.b $0E                              ; 8x8
    LDY.b #$00 : LDX.b #$00
    LDA.l DekuSpin_Timer : AND.b #$03 : ASL A : STA.b $07 ; 0, 2, 4, 6
    .spin_vfx_loop
      PHX
      TXA : CLC : ADC.b $07 : TAX
      LDA.l FormAbilities_SpinSwirlDX, X : STA.b $0A
      LDA.l FormAbilities_SpinSwirlDY, X : STA.b $0B
      PLX
      JSR FormAbilities_EmitOamSlot
      CPX.b #$02 : BCC .spin_vfx_loop

  .chk_water_vfx
  LDA.l DekuWater_HopTimer : BNE + : BRL .chk_wolf_pounce_vfx : +
    ; --- C. Deku Water-Hop Splash Puffs (2 x 8x8 $CF/$DF Pal 2 droplets in Region B) ---
    LDA.b #$04 : LDY.b #$0B : JSR Form_LinkScreenXY_Add

    LDA.b #15 : SEC : SBC.l DekuWater_HopTimer : LSR A : STA.b $07

    LDA.b #$08 : JSR Form_AllocB_Safe : BCC .chk_wolf_pounce_vfx
    LDA.l DekuWater_HopTimer : CMP.b #$08 : BCS +
      LDA.b #$DF : BRA ++
    +
      LDA.b #$CF
    ++
    STA.b $0C                              ; crisp splash droplets
    LDA.b $04 : ORA.b #$04 : STA.b $0D     ; Pal 2 water cyan/white
    STZ.b $0E
    LDY.b #$00 : LDX.b #$00
    ; Left splash (-4 - spread, 0)
    LDA.b #$FC : SEC : SBC.b $07 : STA.b $0A
    STZ.b $0B
    JSR FormAbilities_EmitOamSlot
    ; Right splash (+4 + spread, 0), mirrored H-flip
    LDA.b $0D : EOR.b #$40 : STA.b $0D
    LDA.b #$04 : CLC : ADC.b $07 : STA.b $0A
    STZ.b $0B
    JSR FormAbilities_EmitOamSlot

  .chk_wolf_pounce_vfx
  LDA.l !Form_CurrentMask : CMP.b #$03 : BEQ + : BRL .chk_zora_vfx : +
  LDA.l WolfPounce_Timer : BNE + : BRL .chk_wolf_howl_vfx : +
    ; --- D. Wolf B Pounce 16x16 3-Claw Crescent Swipe (VRAM $07 streamed via NMI, Pal 2) ---
    LDA.b $25 : BMI .wp_zero_z
      LDA.b $24 : BRA .wp_have_z
    .wp_zero_z
      LDA.b #$00
    .wp_have_z
    STA.b $06 : STZ.b $07
    LDA.b #$00 : LDY.b #$00 : JSR Form_LinkScreenXY_Add
    REP #$20
    LDA.b $02 : SEC : SBC.b $06 : STA.b $02
    SEP #$20

    LDA.b #$04 : JSR Form_AllocC_Safe : BCC .chk_wolf_howl_vfx
    LDA.l WolfPounce_Dir : LSR A : AND.b #$03 : TAX
    LDA.l FormAbilities_WolfSlashX, X : STA.b $0A
    LDA.l FormAbilities_WolfClawDY, X : STA.b $0B
    LDA.l FormAbilities_WolfClawFlip, X : ORA.b #$04 : ORA.b $04 : STA.b $0D
    LDA.b #$07 : STA.b $0C
    LDA.b #$02 : STA.b $0E                 ; 16x16 size bit
    LDY.b #$00 : LDX.b #$00
    JSR FormAbilities_EmitOamSlot

  .chk_wolf_howl_vfx
  LDA.l WolfHowl_Timer : BNE + : BRL .chk_wolf_scent_vfx : +
  ; Pounce shares VRAM $07 when overlapping with active Howl
  LDA.l WolfPounce_Timer : BEQ + : BRL .chk_wolf_scent_vfx : +
    ; --- E. Wolf X Howl Twin Curved 16x16 Sonic Ripples (( Wolf )) on VRAM $07, Pal 2 ---
    LDA.b #$00 : LDY.b #$02 : JSR Form_LinkScreenXY_Add

    ; Radial wave spread r = 12 + ((24 - WolfHowl_Timer) >> 1), clamped <= 24
    LDA.b #24 : SEC : SBC.l WolfHowl_Timer : LSR A : CLC : ADC.b #12
    CMP.b #25 : BCC + : LDA.b #24 : +
    STA.b $07

    LDA.b #$08 : JSR Form_AllocC_Safe : BCC .chk_wolf_scent_vfx
    LDA.b #$07 : STA.b $0C
    LDA.b #$02 : STA.b $0E                 ; 16x16 size bit
    LDY.b #$00 : LDX.b #$00
    ; Slot 0: Left arc (( at (-r, 0), Pal 2 normal
    LDA.b $04 : ORA.b #$04 : STA.b $0D
    LDA.b $07 : EOR.b #$FF : INC A : STA.b $0A
    STZ.b $0B
    JSR FormAbilities_EmitOamSlot
    ; Slot 1: Right arc )) at (+r, 0), Pal 2 H-flipped ($40)
    LDA.b $04 : ORA.b #$44 : STA.b $0D
    LDA.b $07 : STA.b $0A
    STZ.b $0B
    JSR FormAbilities_EmitOamSlot

  .chk_wolf_scent_vfx
  LDA.l WolfScent_Timer : BNE + : BRL .chk_zora_vfx : +
    ; --- F. Wolf Scent Sense Live WolfDig_CacheTable Compass Beacon ($C7/$80 Pal 1/2) ---
    LDA.b #$04 : LDY.b #$06 : JSR Form_LinkScreenXY_Add

    LDA.b $1B : BNE .to_no_cache
    LDA.l WORLDFLAG : BNE .to_no_cache

    LDX.b #$00
    .scent_scan
      CPX.b #245 : BCS .to_no_cache
      LDA.l WolfDig_CacheTable, X
      CMP.b #$FF : BEQ .to_no_cache
      CMP.b $8A : BNE .scent_next
        LDA.l WolfDig_CacheTable+5, X
        AND.l WolfDigFlags
        BEQ .scent_found
      .scent_next
      TXA : CLC : ADC.b #$07 : TAX
      BRA .scent_scan
    .to_no_cache
      BRL .scent_no_cache

    .scent_found
      REP #$20
      LDA.l WolfDig_CacheTable+1, X : STA.b $06
      LDA.l WolfDig_CacheTable+3, X : STA.b $08

      ; Compass X offset in $0A (-16 / 0 / +16)
      LDA.b $06 : SEC : SBC.b $22
      BMI .scent_dx_neg
        CMP.w #$0008 : BCC .scent_dx_zero
        LDA.w #$0010 : BRA .scent_dx_set
      .scent_dx_neg
        EOR.w #$FFFF : INC A
        CMP.w #$0008 : BCC .scent_dx_zero
        LDA.w #$FFF0 : BRA .scent_dx_set
      .scent_dx_zero
        LDA.w #$0000
      .scent_dx_set
      SEP #$20
      STA.b $0A

      ; Compass Y offset in $0B (-16 / 0 / +16)
      REP #$20
      LDA.b $08 : SEC : SBC.b $20
      BMI .scent_dy_neg
        CMP.w #$0008 : BCC .scent_dy_zero
        LDA.w #$0010 : BRA .scent_dy_set
      .scent_dy_neg
        EOR.w #$FFFF : INC A
        CMP.w #$0008 : BCC .scent_dy_zero
        LDA.w #$FFF0 : BRA .scent_dy_set
      .scent_dy_zero
        LDA.w #$0000
      .scent_dy_set
      SEP #$20
      STA.b $0B

      ; Check if dig cache is visible on screen
      REP #$20
      LDA.b $06 : SEC : SBC.b $E2 : CLC : ADC.w #$0004 : STA.b $06
      CLC : ADC.w #$0008 : CMP.w #$0108 : BCS .scent_offscreen
      LDA.b $08 : SEC : SBC.b $E8 : CLC : ADC.w #$0004 : STA.b $08
      CLC : ADC.w #$0008 : CMP.w #$00E8 : BCS .scent_offscreen
      SEP #$20

      ; Both Wolf compass wisp + pulsing beacon on the buried cache!
      LDA.b #$08 : JSR Form_AllocC_Safe : BCC .chk_zora_vfx
      JSR FormAbilities_LoadScentOamTileAttr
      JSR FormAbilities_EmitOamSlot
      REP #$20
      LDA.b $06 : STA.b $00
      LDA.b $08 : STA.b $02
      SEP #$20
      STZ.b $0A
      LDA.b $1A : AND.b #$08 : BEQ + : LDA.b #$FE : BRA ++ : + : LDA.b #$00 : ++
      STA.b $0B
      JSR FormAbilities_EmitOamSlot
      BRA .chk_zora_vfx

    .scent_offscreen
      SEP #$20
      LDA.b #$04 : JSR Form_AllocC_Safe : BCC .chk_zora_vfx
      JSR FormAbilities_LoadScentOamTileAttr
      JSR FormAbilities_EmitOamSlot
      BRA .chk_zora_vfx

    .scent_no_cache
      LDA.b #$04 : JSR Form_AllocC_Safe : BCC .chk_zora_vfx
      JSR FormAbilities_LoadScentOamTileAttr
      LDA.b $1A : AND.b #$08 : BEQ + : LDA.b #$FC : BRA ++ : + : LDA.b #$04 : ++
      STA.b $0A
      LDA.b #$FC : STA.b $0B
      JSR FormAbilities_EmitOamSlot

  .chk_zora_vfx
  LDA.l !Form_CurrentMask : CMP.b #$02 : BEQ + : BRL .chk_bunny_vfx : +
  LDA.l ZoraSwipe_Timer : BEQ .chk_zora_barrier_vfx
    LDA.b #$00 : LDY.b #$00 : JSR Form_LinkScreenXY_Add
    LDA.b #$08 : JSR Form_AllocC_Safe : BCC .chk_zora_barrier_vfx
    LDA.b $2F : LSR A : AND.b #$03 : TAX
    LDA.l FormAbilities_WolfSlashX, X : STA.b $0A
    LDA.l FormAbilities_WolfSlashY, X : STA.b $0B
    LDA.b #$B7 : STA.b $0C
    LDA.b $04 : ORA.b #$04 : STA.b $0D     ; Pal 2 aqua-cyan slash spark
    STZ.b $0E
    LDY.b #$00 : LDX.b #$00
    JSR FormAbilities_EmitOamSlot
    LDA.b #$80 : STA.b $0C
    LDA.b $0A : CLC : ADC.b #$03 : STA.b $0A
    LDA.b $0B : CLC : ADC.b #$03 : STA.b $0B
    JSR FormAbilities_EmitOamSlot
  .chk_zora_barrier_vfx
  LDA.l ZoraBarrier_Timer : BNE + : BRL .chk_bunny_vfx : +
    ; --- G. Zora Electric Fin Barrier (4 orbiting $B7/$80 stars in Region C, Pal 2/1) ---
    LDA.b #$04 : LDY.b #$06 : JSR Form_LinkScreenXY_Add

    LDA.b #$10 : JSR Form_AllocC_Safe : BCC .chk_bunny_vfx
    LDA.b $1A : AND.b #$04 : BEQ .zora_tile_80
      LDA.b #$B7 : BRA .zora_set_tile
    .zora_tile_80
      LDA.b #$80
    .zora_set_tile
    STA.b $0C
    LDA.l ZoraBarrier_Timer : AND.b #$02 : BEQ .zora_pal1
      LDA.b $04 : ORA.b #$04 : BRA .zora_attr ; Pal 2 electric ice-cyan
    .zora_pal1
      LDA.b $04 : ORA.b #$02                 ; Pal 1 electric gold-white
    .zora_attr
    STA.b $0D
    STZ.b $0E
    LDY.b #$00 : LDX.b #$00
    LDA.b $1A : LSR #2 : AND.b #$07 : STA.b $07
    .zora_spark_loop
      PHX
      TXA : ASL A : CLC : ADC.b $07 : AND.b #$07 : TAX
      LDA.l FormAbilities_SparkOrbitDX, X : STA.b $0A
      LDA.l FormAbilities_SparkOrbitDY, X : STA.b $0B
      PLX
      JSR FormAbilities_EmitOamSlot
      CPX.b #$04 : BCC .zora_spark_loop

  .chk_bunny_vfx
  LDA.l !Form_CurrentMask : CMP.b #$04 : BEQ + : BRL .chk_minish_vfx : +
  LDA.l BunnyHop_Timer : BNE + : BRL .chk_minish_vfx : +
  CMP.b #11 : BCS .bunny_takeoff_dust
  CMP.b #$04 : BCC + : BRL .chk_minish_vfx : +
  ; Landing frames (timer 3..1): $A9 -> $CF -> $DF, outward drift 0..2
    LDA.b #$03 : SEC : SBC.l BunnyHop_Timer : STA.b $07
    LDA.l BunnyHop_Timer
    CMP.b #$03 : BEQ .bunny_t_a9
    CMP.b #$02 : BEQ .bunny_t_cf
    BRA .bunny_t_df
  .bunny_takeoff_dust
    ; Takeoff frames (timer 16..11): $A9 -> $CF -> $DF, outward drift 0..2
    LDA.b #16 : SEC : SBC.l BunnyHop_Timer
    BPL + : LDA.b #$00 : +
    LSR A
    CMP.b #$03 : BCC + : LDA.b #$02 : +
    STA.b $07
    LDA.l BunnyHop_Timer
    CMP.b #14 : BCS .bunny_t_a9
    CMP.b #12 : BCS .bunny_t_cf
  .bunny_t_df : LDA.b #$DF : BRA .bunny_draw
  .bunny_t_cf : LDA.b #$CF : BRA .bunny_draw
  .bunny_t_a9 : LDA.b #$A9
  .bunny_draw
    ; --- H. Bunny Hood Long-Leap Twin Vanilla Dust Clouds (Region B, Pal 2 $04) ---
    PHA ; save tile ID across Form_AllocB_Safe
    LDA.b #$04 : LDY.b #$0C : JSR Form_LinkScreenXY_Add
    LDA.b #$08 : JSR Form_AllocB_Safe : BCS + : PLA : BRA .chk_minish_vfx : +
    PLA : STA.b $0C                        ; $A9 / $CF / $DF AFTER alloc
    LDA.b $04 : ORA.b #$04 : STA.b $0D     ; Pal 2 vanilla DashDust white/sky
    STZ.b $0E
    LDY.b #$00 : LDX.b #$00
    ; Slot 0: Left puff (-7 - drift, 0)
    LDA.b #$F9 : SEC : SBC.b $07 : STA.b $0A
    STZ.b $0B
    JSR FormAbilities_EmitOamSlot
    ; Slot 1: Right puff (+7 + drift, 0), mirrored H-flip ($40)
    LDA.b $0D : EOR.b #$40 : STA.b $0D
    LDA.b #$07 : CLC : ADC.b $07 : STA.b $0A
    STZ.b $0B
    JSR FormAbilities_EmitOamSlot

  .chk_minish_vfx
  LDA.l !Form_CurrentMask : CMP.b #$05 : BNE .vfx_exit
  LDA.l MinishScurry_Timer : CMP.b #$04 : BCC .vfx_exit
    ; --- I. Minish Scurry-Roll Trailing Dust Puff (Region B, $CF/$DF Pal 2) ---
    LDA.b #$04 : LDY.b #$0B : JSR Form_LinkScreenXY_Add
    ; Opposite facing dir (U->+6Y, D->-6Y, L->+6X, R->-6X) using dir ^ 2!
    LDA.l MinishScurry_Dir : EOR.b #$02 : LSR A : AND.b #$03 : TAX
    LDA.l FormAbilities_WolfSlashX, X : STA.b $0A
    LDA.l FormAbilities_WolfSlashY, X : STA.b $0B
    LDA.b #$04 : JSR Form_AllocB_Safe : BCC .vfx_exit
    LDA.l MinishScurry_Timer : CMP.b #$09 : BCS +
      LDA.b #$DF : BRA ++
    +
      LDA.b #$CF
    ++
    STA.b $0C
    LDA.b $04 : ORA.b #$04 : STA.b $0D     ; Pal 2 white/sky dust
    STZ.b $0E
    LDY.b #$00 : LDX.b #$00
    JSR FormAbilities_EmitOamSlot

  .vfx_exit
  REP #$20
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  PLY : PLX
  RTL
}

; LinkOAM low-byte camera delta + unsigned (A=dx, Y=dy) -> $00/$01=SX16, $02/$03=SY16.
; Preserves X and $04..$0F. Immune to D8 Room $96 camera hi-byte mismatch.
Form_LinkScreenXY_Add:
{
  STA.b $00 : STZ.b $01
  STY.b $02 : STZ.b $03
  LDA.b $22 : SEC : SBC.b $E2
  REP #$20
  AND.w #$00FF
  CMP.w #$00F8 : BCC + : ORA.w #$FF00 : +
  CLC : ADC.b $00 : STA.b $00
  SEP #$20
  LDA.b $20 : SEC : SBC.b $E8
  REP #$20
  AND.w #$00FF
  CMP.w #$00F0 : BCC + : ORA.w #$FF00 : +
  CLC : ADC.b $02 : STA.b $02
  SEP #$20
  RTS
}

; Guarded Region B/C allocators (DBR=$0D, M8/X8, A=req_bytes -> C=1 ok, C=0 full/skip).
; Never overflows Region B into D8 carrier / $0AA0..$0AA1 or Region C into Boss Region A.
Form_AllocB_Safe:
{
  PHA
  REP #$20 : AND.w #$00FF : CLC : ADC.w $0FE2 : CMP.w #$0201 : SEP #$20
  PLA : BCS .full
  JSL !Form_OamAllocB
  SEC : RTS
.full
  CLC : RTS
}

Form_AllocC_Safe:
{
  PHA
  REP #$20 : AND.w #$00FF : CLC : ADC.w $0FE4 : CMP.w #$0031 : SEP #$20
  PLA : BCS .full
  JSL !Form_OamAllocC
  SEC : RTS
.full
  CLC : RTS
}

; Loads Wolf Scent crisp sparkle tile ($C7/$80) & Gold/Cyan attr ($02/$04) AFTER JSL !Form_OamAllocC.
; In: M=8, X=8, $04 = OAM priority base. Out: $0C/$0D/$0E set, Y=0, X=0; preserves $00..$0B.
FormAbilities_LoadScentOamTileAttr:
{
  LDA.b $1A : AND.b #$08 : BEQ +
    LDA.b #$C7 : BRA ++
  +
    LDA.b #$80
  ++
  STA.b $0C
  LDA.b $1A : AND.b #$04 : BEQ +
    LDA.b $04 : ORA.b #$02 : BRA ++      ; Pal 1 gold glint
  +
    LDA.b $04 : ORA.b #$04                 ; Pal 2 cyan glint
  ++
  STA.b $0D
  STZ.b $0E
  LDY.b #$00 : LDX.b #$00
  RTS
}

; Writes 1 OAM slot with clean 16-bit screen-edge clipping.
; In: M=8, X=8, DBR=$0D; $00/$01=BaseSX16, $02/$03=BaseSY16,
;     $0A=signed dx, $0B=signed dy, $0C=tile, $0D=attr, $0E=size ($00/$02),
;     Y=OAM low byte offset, X=hi-table slot index.
; Out: Y+=4, X+=1; preserves $00..$09, $0C..$0E.
FormAbilities_EmitOamSlot:
{
  LDA.b $0B
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $02
  PHA
  CLC : ADC.w #$000F : CMP.w #$00EF : BCS .off_pop1
  SEP #$20
  LDA.b $0A
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $00
  PHA
  CLC : ADC.w #$000F : CMP.w #$010F : BCS .off_pop2
  SEP #$20
  PLA : STA.b ($90), Y : INY
  PLA : AND.b #$01 : STA.b $0F
  LDA.b $0E : AND.b #$02 : ORA.b $0F : STA.b $0F ; hard mask: bits 2..7 NEVER leak into hi-table
  PLA : STA.b ($90), Y : INY
  PLA
  LDA.b $0C : STA.b ($90), Y : INY
  LDA.b $0D : STA.b ($90), Y : INY
  PHY : TXA : TAY
  LDA.b $0F : STA.b ($92), Y
  PLY : INX
  RTS

  .off_pop2
  PLA
  .off_pop1
  PLA
  SEP #$20
  LDA.b #$00 : STA.b ($90), Y : INY
  LDA.b #$F0 : STA.b ($90), Y : INY
  LDA.b #$00 : STA.b ($90), Y : INY
  LDA.b #$00 : STA.b ($90), Y : INY
  PHY : TXA : TAY
  LDA.b #$01 : STA.b ($92), Y
  PLY : INX
  RTS
}

; ==============================================================================
; 5. FormAbilities_HandleBButton
; ==============================================================================
; Called from LinkItem_CheckForSwordSwing_Masks (.no_sword branch, M=8, X=8).
; Caller immediately restores LDA.b #$10 : RTL so vanilla sword NEVER fires.
; Preserves X, Y, DBR, caller M/X.
FormAbilities_HandleBButton:
{
  PHP
  SEP #$30
  PHX : PHY
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA
  LDA.b $06 : PHA : LDA.b $08 : PHA : LDA.b $0E : PHA
  SEP #$20

  ; Require fresh B press ($F4 bit 7)
  LDA.b $F4 : BIT.b #$80 : BEQ .exit_near

  ; Controllability guards: grounded ($5D==0), active room, not in doorway/cutscene/recoil/item
  LDA.b $11 : ORA.b $6C : ORA.b $5D : BNE .exit_near
  LDA.l $7E0FFC : ORA.l $7E02E4 : ORA.b $46 : BNE .exit_near
  LDA.l $7E0301 : ORA.l $7E037A : BNE .exit_near

  LDA.l !Form_CurrentMask
  CMP.b #$01 : BEQ .do_deku_spin
  CMP.b #$02 : BNE + : BRL .do_zora_fin_swipe : +
  CMP.b #$03 : BNE + : BRL .do_wolf_pounce : +
  CMP.b #$05 : BNE + : BRL .do_minish_scurry : +
  CMP.b #$07 : BNE + : BRL .do_moosh_slam : +
  .exit_near
  BRL .exit

  .do_deku_spin
    LDA.l DekuSpin_CD : ORA.l DekuSpin_Timer : BNE .exit_near
    LDA.b #14 : STA.l DekuSpin_Timer : STA.l FormAnim_Timer
    LDA.b #22 : STA.l DekuSpin_CD
    LDA.b $2F : STA.l DekuSpin_SavedDir
    LDA.b #$0F : STA.l FormAnim_Pose
    LDA.b $2F : LSR A : AND.b #$03 : TAX
    LDA.l FormAbilities_SpinDirStart, X : CLC : ADC.b #$02 : STA.l FormAnim_Frame

    ; Brief forward velocity burst along facing
    LDA.b $2F : LSR A : AND.b #$03 : TAX
    LDA.b #$02
    JSR FormAbilities_ApplyDirDrag
    LDA.b #$02 : STA.l $7E012E ; crisp spin swish SFX

    ; 22px radial enemy hit + overworld bush/grass cut
    LDA.b #22 : STA.b $00
    LDA.b #$01 : STA.b $01
    LDA.b #$18 : STA.b $02
    LDA.b $22 : STA.b $03 : LDA.b $23 : STA.b $04
    LDA.b $20 : STA.b $05 : LDA.b $21 : STA.b $06
    JSR FormAbilities_DekuSpinHitSprites
    JSR FormAbilities_SpinCutFoliage
    BRL .exit

  .do_wolf_pounce
    LDA.l WolfPounce_CD : ORA.l WolfPounce_Timer : BNE .exit_near
    LDA.b #14 : STA.l WolfPounce_Timer : STA.l FormAnim_Timer
    LDA.b #22 : STA.l WolfPounce_CD
    LDA.b $2F : STA.l WolfPounce_Dir
    LDA.b #$1C : STA.l FormAnim_Pose
    LDA.b #$00 : STA.l FormAnim_Frame
    LDA.b #$01 : STA.b $24 : STZ.b $25

    ; Forward +2px pounce velocity burst + forward bite hit + foliage cut
    LDA.b $2F : LSR A : AND.b #$03 : TAX
    LDA.b #$02
    JSR FormAbilities_ApplyDirDrag
    LDA.b #$07 : STA.l $7E012E ; swift lunge SFX

    LDA.b $2F : AND.b #$06 : TAX
    REP #$20
    LDA.b $22 : CLC : ADC.l FormAbilities_WolfFwdX10, X : STA.b $03
    LDA.b $20 : CLC : ADC.l FormAbilities_WolfFwdY10, X : STA.b $05
    SEP #$20
    LDA.b #24 : STA.b $00
    LDA.b #$02 : STA.b $01
    LDA.b #$20 : STA.b $02
    JSR FormAbilities_RadialHitSprites

    LDA.l WolfPounce_Dir : AND.b #$06 : TAX
    REP #$20
    LDA.b $22 : CLC : ADC.l FormAbilities_BushProbeX, X : STA.b $02
    LDA.b $20 : CLC : ADC.l FormAbilities_BushProbeY, X : STA.b $00
    SEP #$20
    JSR FormAbilities_CutBushAt
    BRL .exit

  .do_minish_scurry
    ; Preserve Shrine of Origins hop gap ($40/$60), Pot transitions, and Portal engine cleanly
    LDA.l MinishHop_State : BNE .minish_abort
    LDA.l MinishPortalTimer : AND.b #$F0
    CMP.b #$40 : BEQ .minish_abort
    CMP.b #$60 : BEQ .minish_abort
    LDA.l MinishScurry_CD : ORA.l MinishScurry_Timer : BNE .minish_abort
    LDA.b #14 : STA.l MinishScurry_Timer : STA.l FormAnim_Timer
    LDA.b #20 : STA.l MinishScurry_CD
    LDA.b $2F : STA.l MinishScurry_Dir
    LDA.b #$1B : STA.l FormAnim_Pose
    LDA.b #$00 : STA.l FormAnim_Frame
    LDA.b #$04 : JSR FormAbilities_AcquireInvulnBit
    LDA.b $2F : LSR A : AND.b #$03 : TAX
    LDA.b #$02
    JSR FormAbilities_ApplyDirDrag
    LDA.b #$07 : STA.l $7E012E ; nimble roll SFX
    .minish_abort
    BRL .exit

  .do_moosh_slam
    ; Ground-Pound Hop-Slam -> enters $5D=$0A, State 2 (Dive Drop from Z=$0C)
    LDA.b #$0A : STA.b $5D
    LDA.b #$01 : STA.b DekuFloating
    LDA.b #$02 : STA.l Moosh_State
    LDA.b #$0C : STA.b $24
    STZ.b $25
    LDA.b #$FF : STA.b FallTimer
    LDA.b #$00
    STA.l Moosh_Timer
    STA.l Moosh_SwoopSpeed
    STA.l Moosh_ZSub
    LDA.b #$FF : STA.l FormAnim_Pose
    LDA.b #$21 : STA.l $7E012E ; hop SFX
    BRL .exit

  .do_zora_fin_swipe
    LDA.l !Form_ZoraDiving : BNE .zora_swipe_abort
    LDA.l ZoraSwipe_CD : ORA.l ZoraSwipe_Timer : BNE .zora_swipe_abort
    LDA.b #10 : STA.l ZoraSwipe_Timer : STA.l FormAnim_Timer
    LDA.b #16 : STA.l ZoraSwipe_CD
    LDA.b #$13 : STA.l FormAnim_Pose
    LDA.b #$00 : STA.l FormAnim_Frame
    LDA.b $2F : LSR A : AND.b #$03 : TAX
    LDA.b #$01
    JSR FormAbilities_ApplyDirDrag
    LDA.b #$02 : STA.l $7E012E            ; crisp fin-slash SFX
    LDA.b $2F : AND.b #$06 : TAX
    REP #$20
    LDA.b $22 : CLC : ADC.l FormAbilities_WolfFwdX10, X : STA.b $03
    LDA.b $20 : CLC : ADC.l FormAbilities_WolfFwdY10, X : STA.b $05
    SEP #$20
    LDA.b #24 : STA.b $00
    LDA.b #$02 : STA.b $01
    LDA.b #$1C : STA.b $02
    JSR FormAbilities_RadialHitSprites
    LDA.b $2F : AND.b #$06 : TAX
    REP #$20
    LDA.b $22 : CLC : ADC.l FormAbilities_BushProbeX, X : STA.b $02
    LDA.b $20 : CLC : ADC.l FormAbilities_BushProbeY, X : STA.b $00
    SEP #$20
    JSR FormAbilities_CutBushAt
  .zora_swipe_abort

  .exit
  REP #$20
  PLA : STA.b $0E : PLA : STA.b $08 : PLA : STA.b $06
  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  PLY : PLX
  PLP
  RTL
}

; ==============================================================================
; 6. FormAbilities_HandleXButton
; ==============================================================================
; Called from MaskBinding_Tick (forms $01..$04, $5D==0) AND FormAbilities_FrameTick
; when Zora ($02) is surface swimming ($5D==4, !ZoraDiving==0).
;   $01 Deku:       Shell Tuck / Nut Flash (1 MP, Pose $1F, $037B bit0, 28px stun)
;   $02 Zora:       Electric Fin Barrier + Water Aqua-Jet Surge (2 MP, $037B bit1, 30px 1-dmg)
;   $03 Wolf:       Howl & Scent Sense (1 MP, Pose $0B, 40px stun, 180f beacon)
;   $04 Bunny Hood: Sprint Long-Leap (0 MP, Pose $1C, Z=12px air vault)
; Preserves X, Y, DBR, caller M/X.
FormAbilities_HandleXButton:
{
  PHP
  SEP #$30
  PHX : PHY
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA
  LDA.b $06 : PHA : LDA.b $08 : PHA : LDA.b $0E : PHA
  SEP #$20

  LDA.b $F6 : BIT.b #$40 : BEQ .exit_near

  ; Controllability guards
  LDA.b $11 : ORA.b $6C : BNE .exit_near
  LDA.l $7E0FFC : ORA.l $7E02E4 : ORA.b $46 : BNE .exit_near
  LDA.l $7E0301 : ORA.l $7E037A : BNE .exit_near

  LDA.l !Form_CurrentMask
  CMP.b #$02 : BEQ .chk_zora_x
  ; Forms $01/$03/$04 require grounded $5D == 0
  LDA.b $5D : BNE .exit_near
  LDA.l !Form_CurrentMask
  CMP.b #$01 : BEQ .can_deku_shell
  CMP.b #$03 : BNE + : BRL .can_wolf_howl : +
  CMP.b #$04 : BNE + : BRL .can_bunny_hop : +
  .exit_near
  BRL .exit

  .chk_zora_x
  LDA.l !Form_ZoraDiving : BNE .exit_near
  LDA.b $5D : BEQ .can_zora_barrier
  CMP.b #$04 : BEQ .can_zora_barrier
  BRA .exit_near

  .can_deku_shell
    LDA.l FormAction_Cooldown : ORA.l DekuShell_Timer : BNE .exit_near
    LDA.b #$40 : TRB.b $F6
    LDA.l $7EF36E : BNE + : BRL .no_mp : +
      DEC A : STA.l $7EF36E
      LDA.b #16 : STA.l DekuShell_Timer : STA.l FormAnim_Timer
      LDA.b #36 : STA.l FormAction_Cooldown
      LDA.b #$1F : STA.l FormAnim_Pose
      LDA.b #$00 : STA.l FormAnim_Frame
      LDA.b #$01 : JSR FormAbilities_AcquireInvulnBit

      LDA.b #28 : STA.b $00
      LDA.b #$00 : STA.b $01
      LDA.b #$60 : STA.b $02
      LDA.b $22 : STA.b $03 : LDA.b $23 : STA.b $04
      LDA.b $20 : STA.b $05 : LDA.b $21 : STA.b $06
      JSR FormAbilities_RadialHitSprites

      PHB
      LDA.b #$00 : PHA : PLB
      LDY.b #$04 : LDA.b #$26
      JSL !Form_SparkleAncilla
      PLB
      LDA.b #$25 : STA.l $7E012F
      BRL .exit

  .can_zora_barrier
    LDA.l ZoraBarrier_CD : ORA.l ZoraBarrier_Timer : BEQ + : BRL .exit : +
    LDA.b #$40 : TRB.b $F6
    LDA.l $7EF36E : CMP.b #$02 : BCS + : BRL .no_mp : +
      SEC : SBC.b #$02 : STA.l $7EF36E
      LDA.b #36 : STA.l ZoraBarrier_Timer
      LDA.b #48 : STA.l ZoraBarrier_CD
      LDA.b #$02 : JSR FormAbilities_AcquireInvulnBit
      LDA.b #$26 : STA.l $7E012F ; electric zap SFX

      LDA.b $5D : CMP.b #$04 : BEQ .zora_swim_surge
        ; Land ($5D == 0): 10-frame electric burst Pose $14 Frame 0 ONLY (wpn/shld=$FF)
        LDA.b #$14 : STA.l FormAnim_Pose
        LDA.b #$00 : STA.l FormAnim_Frame
        LDA.b #10  : STA.l FormAnim_Timer
        BRA .zora_zap_hit
      .zora_swim_surge
        ; Surface swim ($5D == 4): 14-frame Aqua-Jet Surge Pose $13 (TickZora applies +2px drag)
        LDA.b #14  : STA.l ZoraSurge_Timer : STA.l FormAnim_Timer
        LDA.b #$13 : STA.l FormAnim_Pose
        LDA.b #$00 : STA.l FormAnim_Frame
      .zora_zap_hit
      LDA.b #30  : STA.b $00
      LDA.b #$01 : STA.b $01
      LDA.b #$30 : STA.b $02
      LDA.b $22 : STA.b $03 : LDA.b $23 : STA.b $04
      LDA.b $20 : STA.b $05 : LDA.b $21 : STA.b $06
      JSR FormAbilities_RadialHitSprites
      BRL .exit

  .can_wolf_howl
    LDA.l FormAction_Cooldown : ORA.l WolfHowl_Timer : BEQ + : BRL .exit : +
    LDA.b #$40 : TRB.b $F6
    LDA.l $7EF36E : BNE + : BRL .no_mp : +
      DEC A : STA.l $7EF36E
      LDA.b #24  : STA.l WolfHowl_Timer : STA.l FormAnim_Timer
      LDA.b #36  : STA.l FormAction_Cooldown
      LDA.b #180 : STA.l WolfScent_Timer
      LDA.b #$1E : STA.l FormAnim_Pose
      LDA.b #$00 : STA.l FormAnim_Frame

      ; 40px sonic howl stun/knockback
      LDA.b #40  : STA.b $00
      LDA.b #$00 : STA.b $01
      LDA.b #$78 : STA.b $02
      LDA.b $22 : STA.b $03 : LDA.b $23 : STA.b $04
      LDA.b $20 : STA.b $05 : LDA.b $21 : STA.b $06
      JSR FormAbilities_RadialHitSprites
      LDA.b #$25 : STA.l $7E012F
      BRA .exit

  .can_bunny_hop
    LDA.l $7E0345 : ORA.l BunnyHop_CD : ORA.l BunnyHop_Timer : BNE .exit_near2
    LDA.b #$40 : TRB.b $F6
    LDA.b #16 : STA.l BunnyHop_Timer : STA.l FormAnim_Timer
    LDA.b #22 : STA.l BunnyHop_CD
    LDA.b #$01 : STA.l BunnySprint_Speed
    LDA.b #$1C : STA.l FormAnim_Pose
    LDA.b #$00 : STA.l FormAnim_Frame
    LDA.b #$02 : STA.b $24 : STZ.b $25
    LDA.b #$21 : STA.l $7E012E ; spring vault SFX
    BRA .exit

  .no_mp
    LDA.b #$3C : STA.l $7E012E ; insufficient MP buzz
  .exit_near2
  .exit
  REP #$20
  PLA : STA.b $0E : PLA : STA.b $08 : PLA : STA.b $06
  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  PLY : PLX
  PLP
  RTL
}

; ==============================================================================
; 7. Decoupled Moosh Engine ($07)
; ==============================================================================

; Instant zero-windup wing takeoff called from MaskBinding_Tick on Moosh Y press
; ($5D == 0). Also captures Bear Charge -> Dash-Swoop momentum!
; Preserves X, Y, DBR, caller M/X.
Moosh_StartFlutter:
{
  PHP
  SEP #$30
  LDA.l Moosh_State : CMP.b #$04 : BNE .no_swoop
    LDA.b #$01 : BRA .set_swoop
  .no_swoop
    LDA.b #$00
  .set_swoop
  STA.l Moosh_SwoopSpeed

  LDA.b #$0A : STA.b $5D
  LDA.b #$01 : STA.b DekuFloating
  STA.l Moosh_State
  LDA.b #$78 : STA.l Moosh_Stamina
  LDA.b #$0A : STA.b $24
  STZ.b $25
  LDA.b #$FF : STA.b FallTimer
  STZ.b $29
  STZ.b $46
  LDA.b #$00
  STA.l Moosh_Timer
  STA.l Moosh_ZSub
  STA.l $7E02C7
  STA.l $7E031C
  STA.l $7E031D
  STA.l $7E0324
  STA.l FormAnim_Frame
  STA.l FormAnim_Timer
  LDA.b #$FF : STA.l FormAnim_Pose
  LDA.b #$21 : STA.l $7E012E ; wing takeoff cue
  PLP
  RTL
}

; OAM pose/frame dispatcher for airborne Moosh (called via JML from DekuLink_SpinOrRecoil).
; Entry: M=8, X=8, DBR=$0D. Exits via JML $0DA435 with Y=pose, $02=frame.
Moosh_SelectAirPose:
{
  LDA.l Moosh_State
  CMP.b #$02 : BNE .chk3
    LDY.b #$1B ; weaponless wings-tucked dive drop
    STZ.b $02
    JML $0DA435
  .chk3
  CMP.b #$03 : BNE .flutter
    LDY.b #$1F ; weaponless curled belly-squash slam
    STZ.b $02
    JML $0DA435

  .flutter
  LDY.b #$1C ; 3-frame wing flap (0, 1, 2, 1)
  LDA.b $F0 : AND.b #$40 : BNE .fast_flap
  LDA.l Moosh_SwoopSpeed : BNE .fast_flap
    LDA.b $1A : LSR #3
    BRA .select_step
  .fast_flap
    LDA.b $1A : LSR #2
  .select_step
  AND.b #$03
  CMP.b #$03 : BNE .store_step
    LDA.b #$01
  .store_step
  STA.b $02
  JML $0DA435
}

; Triggered at $079093 (Link_HoverIfMooshWantsToDash) when !CurrentMask == #$07.
; Accepts BOTH $5D == #$11 (real LinkState_Dashing after Boots A-press) and $5D == #$00.
; Starts Moosh Bear Charge (Moosh_State=4, Moosh_Timer=24, Pose $1C).
; Preserves X, Y, DBR, caller M/X. Caller STILL invokes Link_HandleMovingAnimation_FullLongEntry!
Moosh_TryStartBearCharge:
{
  PHP
  SEP #$30
  LDA.l !Form_CurrentMask : CMP.b #$07 : BNE .exit
  LDA.b $5D
  BEQ .state_ok
  CMP.b #$11 : BNE .exit
  .state_ok
  LDA.b $F6 : ORA.b $F2 : BIT.b #$80 : BEQ .exit

  ; Clear Boots dash state cleanly so $5D returns to grounded State 0
  LDA.b #$00
  STA.b $5D
  STA.l $7E0372
  STA.l $7E0374
  STA.l $7E02F1
  STA.b $5E

  LDA.l Moosh_State : CMP.b #$04 : BEQ .exit
  LDA.b #$04 : STA.l Moosh_State
  LDA.b #24  : STA.l Moosh_Timer : STA.l FormAnim_Timer
  LDA.b #$1C : STA.l FormAnim_Pose
  LDA.b #$00 : STA.l FormAnim_Frame
  LDA.b #$07 : STA.l $7E012E ; charge dash whoosh

  .exit
  PLP
  RTL
}

; Per-frame airborne Moosh state machine (called from LinkState_UsingQuake at $07A6D6).
; Entry: M=8, X=8, DBR=$07. Preserves M=8, X=8, DBR=$07.
Moosh_AirStateTick:
{
  PHP
  SEP #$30
  PHX : PHY
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA
  LDA.b $06 : PHA : LDA.b $08 : PHA : LDA.b $0E : PHA
  SEP #$20

  LDA.l Moosh_State
  CMP.b #$01 : BEQ .state_flutter
  CMP.b #$02 : BEQ .state_dive_near
  CMP.b #$03 : BEQ .state_slam_near
    ; Unexpected airborne entry without Moosh_State 1..3: land or enter flutter safely
    LDA.b DekuFloating : BEQ .end_hover_near
      LDA.b #$01 : STA.l Moosh_State
      LDA.b #$78 : STA.l Moosh_Stamina
      BRA .state_flutter
  .state_dive_near
  BRL .state_dive
  .state_slam_near
  BRL .state_slam
  .end_hover_near
  JSL Moosh_EndHover
  BRL .exit

  ; --- State 1: Tap-to-Flutter ---
  .state_flutter
    ; Cache pre-move coordinates for Link_HandleVelocityAndSandDrag ($00/$01)
    ; and ApplyLinksMovementToCamera ($3E/$3F low bytes, $40/$41 high bytes).
    LDA.b $20 : STA.b $3E : STA.b $00
    LDA.b $21 : STA.b $40
    LDA.b $22 : STA.b $3F : STA.b $01
    LDA.b $23 : STA.b $41
    STZ.b $2A : STZ.b $2B : STZ.b $6B : STZ.b $48
    LDA.b #$FF : STA.b FallTimer

    ; 8-direction smooth air movement (speed 2 when swooping from Bear Charge, else 1)
    LDA.l Moosh_SwoopSpeed : BEQ + : LDA.b #$02 : BRA ++ : + : LDA.b #$01 : ++
    STA.b $08 ; step magnitude
    LDA.b $F0 : BIT.b #$08 : BEQ .no_up
      LDX.b #$00 : LDA.b $08 : JSR FormAbilities_ApplyDirDrag
      STZ.b $2F
    .no_up
    LDA.b $F0 : BIT.b #$04 : BEQ .no_down
      LDX.b #$01 : LDA.b $08 : JSR FormAbilities_ApplyDirDrag
      LDA.b #$02 : STA.b $2F
    .no_down
    LDA.b $F0 : BIT.b #$02 : BEQ .no_left
      LDX.b #$02 : LDA.b $08 : JSR FormAbilities_ApplyDirDrag
      LDA.b #$04 : STA.b $2F
    .no_left
    LDA.b $F0 : BIT.b #$01 : BEQ .no_right
      LDX.b #$03 : LDA.b $08 : JSR FormAbilities_ApplyDirDrag
      LDA.b #$06 : STA.b $2F
    .no_right

    JSL Link_HandleCardinalCollision_Long
    LDA.b #$00 : STA.l $7E0351 ; suppress shallow-water ripple while flying
    JSL Link_HandleVelocityAndSandDrag
    LDA.b #$00 : STA.l $7E0302
    JSL HandleIndoorCameraAndDoors
    JSL Link_CancelDash

    ; Update frame delta ($30/$31) matching DekuLink_HoverBasedOnInput
    LDA.b $22 : SEC : SBC.b $3F : STA.b $31
    LDA.b $20 : SEC : SBC.b $3E : STA.b $30

    ; B new press -> enter Dive Drop (State 2) (Y NEVER drops bombs!)
    LDA.b $F4 : BIT.b #$80 : BEQ .no_dive_press
      LDA.b #$80 : TRB.b $F4
      LDA.b #$02 : STA.l Moosh_State
      LDA.b #$00 : STA.l Moosh_Timer : STA.l Moosh_ZSub
      BRL .exit
    .no_dive_press

    ; Y held + stamina > 0: lift Z up to $14, drain stamina gently
    LDA.b $F0 : BIT.b #$40 : BEQ .glide_descent
    LDA.l Moosh_Stamina : BEQ .glide_descent
      DEC A : STA.l Moosh_Stamina
      LDA.b $24 : CMP.b #$14 : BCS +
        INC A : STA.b $24
      +
      STZ.b $25
      LDA.b $1A : AND.b #$0F : BNE .chk_landed
        LDA.b #$21 : STA.l $7E012E ; gentle wing flap SFX
      BRA .chk_landed

    .glide_descent
      LDA.l Moosh_ZSub : INC A : STA.l Moosh_ZSub
      TAY
      LDA.l Moosh_Stamina : BEQ .exhausted_drop
        TYA : AND.b #$07 : BNE .chk_landed
        BRA .step_z_down
      .exhausted_drop
        TYA : AND.b #$01 : BNE .chk_landed
      .step_z_down
      LDA.b $24 : BEQ .land_now : CMP.b #$F0 : BCS .land_now
        DEC A : STA.b $24
        STZ.b $25

    .chk_landed
    LDA.b $24 : BEQ .land_now : CMP.b #$F0 : BCS .land_now
    BRL .exit

    .land_now
    STZ.b $24 : STZ.b $25
    JSL Moosh_EndHover
    BRL .exit

  ; --- State 2: Dive Drop ---
  .state_dive
    STZ.b $30 : STZ.b $31 : STZ.b $27 : STZ.b $28
    LDA.b #$00 : STA.l $7E0351
    LDA.b $24 : BEQ .hit_ground : CMP.b #$F0 : BCS .hit_ground
    SEC : SBC.b #$03
    BEQ .hit_ground : BCC .hit_ground
      STA.b $24
      STZ.b $25
      BRL .exit

    .hit_ground
    STZ.b $24 : STZ.b $25
    LDA.b #$03 : STA.l Moosh_State
    LDA.b #14  : STA.l Moosh_Timer
    LDA.b #$08 : STA.l $7E011A ; screen shake
    LDA.b #$0C : STA.l $7E012E ; heavy quake/thud SFX
    LDA.b $22 : STA.l Moosh_ShockXLo
    LDA.b $23 : STA.l Moosh_ShockXHi
    LDA.b $20 : STA.l Moosh_ShockYLo
    LDA.b $21 : STA.l Moosh_ShockYHi

    ; 36px radial enemy damage (2 dmg) & stun shockwave
    LDA.b #36 : STA.b $00
    LDA.b #$02 : STA.b $01
    LDA.b #$40 : STA.b $02
    LDA.b $22 : STA.b $03 : LDA.b $23 : STA.b $04
    LDA.b $20 : STA.b $05 : LDA.b $21 : STA.b $06
    JSR FormAbilities_RadialHitSprites
    BRL .exit

  ; --- State 3: Impact Shockwave Hold (14 -> 0) ---
  .state_slam
    STZ.b $30 : STZ.b $31 : STZ.b $27 : STZ.b $28 : STZ.b $5E
    STZ.b $24 : STZ.b $25
    LDA.l Moosh_Timer : BEQ .slam_done
      DEC A : STA.l Moosh_Timer
      BNE .exit
    .slam_done
      JSL Moosh_EndHover

  .exit
  REP #$20
  PLA : STA.b $0E : PLA : STA.b $08 : PLA : STA.b $06
  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  PLY : PLX
  PLP
  RTL
}

; ==============================================================================
; 8. Deku Link Helpers called from Bank $35 / Bank $3A
; ==============================================================================

; Called from DekuHover_TileBehavior_DeepWater ($07DCB6) when not hovering.
; Entry: M=16, X=16, DBR=$07.
; Exit:  M=16, X=16, DBR=$07; C=1 = suppress $0341 deep water, C=0 = vanilla.
DekuWater_CheckHopSuppress:
{
  SEP #$30
  PHX : PHY
  LDA.l !Form_CurrentMask : CMP.b #$01 : BNE .vanilla
  LDA.b $5D : BNE .vanilla
  LDA.l $7E02E0 : BNE .vanilla

  LDA.l DekuWater_HopTimer : BNE .suppress

  LDA.l DekuWater_Hops : CMP.b #$05 : BCS .vanilla
    INC A : STA.l DekuWater_Hops
    LDA.b #14 : STA.l DekuWater_HopTimer : STA.l FormAnim_Timer
    LDA.b #$08 : STA.b $24 : STZ.b $25
    LDA.b #$05 : STA.l FormAnim_Pose
    LDA.b #$00 : STA.l FormAnim_Frame
    LDA.b #$01 : STA.l $7E0351
    LDA.b #$28 : STA.l $7E012E

  .suppress
  PLY : PLX
  REP #$30
  SEC
  RTL

  .vanilla
  PLY : PLX
  REP #$30
  CLC
  RTL
}

; Called from DekuLink_ShootBubbleOrStartHover on off-flower bubble fire.
; Sets FormAnim_Pose = #$08, Frame = 0, Timer = 10. Preserves X, Y, DBR, caller M/X.
DekuBubble_TriggerCastPose:
{
  PHP
  SEP #$20
  LDA.b #$08 : STA.l FormAnim_Pose
  LDA.b #$00 : STA.l FormAnim_Frame
  LDA.b #10  : STA.l FormAnim_Timer
  PLP
  RTL
}

; ==============================================================================
; 9. FormAbilities_NmiUpload & Wolf Custom 16x16 VFX Art ($0300 B)
; ==============================================================================
; Chained from GustJar_NmiUpload (Items/gust_jar.asm) when !GustJarState == 0.
; Streams active 16x16 Wolf Claw Swipe or Twin Howl Sonic Ripple frame (128 B)
; into Shield VRAM slot $4070/$4170 (OAM tile $07). Safe because Wolf hides Shield.
; Entry: M=8, X=16, DBR=$00; DMA0=$1801, VMAIN=$80.
; Exit:  A, X, Y, P, DBR preserved; $4304=#$7E & $4302=$0ADC restored.
FormAbilities_NmiUpload:
{
  PHP : PHA
  LDA.l !Form_CurrentMask : CMP.b #$03 : BNE .fast_exit
  LDA.l WolfPounce_Timer : ORA.l WolfHowl_Timer : BEQ .fast_exit
  LDA.b $10
  CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
.fast_exit
  PLA : PLP
  RTL

.mod_ok
  SEP #$20 : REP #$10
  PHX : PHY

  ; Select 16x16 frame (0..5):
  ;   WolfPounce_Timer != 0: Side (dir & 4) -> 0/1, U/D -> 2/3; sweep (+1) when timer <= 8.
  ;   Else (WolfHowl_Timer != 0): 4 early (timer >= 15), 5 expanded (timer < 15).
  LDA.l WolfPounce_Timer : BEQ .howl_frame
    LDA.l WolfPounce_Dir : AND.b #$04 : BEQ .pounce_ud
      LDA.b #$00 : BRA .pounce_phase
    .pounce_ud
      LDA.b #$02
    .pounce_phase
    PHA
    LDA.l WolfPounce_Timer : CMP.b #$09 : BCS .pounce_onset
      PLA : INC A : BRA .have_frame
    .pounce_onset
      PLA : BRA .have_frame

  .howl_frame
    LDA.l WolfHowl_Timer : CMP.b #15 : BCS .howl_early
      LDA.b #$05 : BRA .have_frame
    .howl_early
      LDA.b #$04

  .have_frame
  REP #$20
  AND.w #$00FF : ASL #7
  CLC : ADC.w #WolfVfxGfx : TAY
  SEP #$20

  LDA.b #WolfVfxGfx>>16 : STA.w $4304

  ; Top row (64 B: TL + TR) -> VRAM $4070 (OAM tile $07 top)
  LDX.w #$4070 : STX.w $2116
  STY.w $4302
  LDX.w #$0040 : STX.w $4305
  LDA.b #$01 : STA.w $420B

  ; Bottom row (64 B: BL + BR) -> VRAM $4170 (OAM tile $07 bottom)
  LDX.w #$4170 : STX.w $2116
  REP #$20
  TYA : CLC : ADC.w #$0040 : STA.w $4302
  SEP #$20
  LDX.w #$0040 : STX.w $4305
  LDA.b #$01 : STA.w $420B

if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
endif
  ; Restore DMA0 bank ($7E) and animated BG tile source ($0ADC)
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20

  PLY : PLX
  PLA : PLP
  RTL
}

WolfVfxGfx:
  incbin "gfx/wolf_vfx.4bpp"
WolfVfxGfxEnd:
assert WolfVfxGfxEnd-WolfVfxGfx == $0300, "Wolf VFX GFX must be 6 x 128 B frames (768 B)"
assert (WolfVfxGfx>>16) == ((WolfVfxGfxEnd-1)>>16), "Wolf VFX DMA source crossed Bank $6E"

; (FormAbilities_AbilityFlagsMask and FormAbilities_MaskAbilityFlags moved to
;  Masks/minish_form.asm in Bank $07 so Bank $6E keeps ~48 B headroom.)

FormAbilities_Bank6EEnd:
print "End of Masks/form_abilities.asm   ", pc, " (free: ", dec($6F0000-FormAbilities_Bank6EEnd), " bytes)"
assert pc() <= $6F0000, "Masks/form_abilities.asm exceeded Bank $6E tail ($6EE000..$6EFFFF)"
pullpc
