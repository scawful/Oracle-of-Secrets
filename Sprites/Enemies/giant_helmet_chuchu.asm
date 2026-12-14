; =========================================================
; Giant Helmet ChuChu Miniboss ($05 Subtypes $01..$03) &
; Regular Helmet ChuChu Gust Jar / Slot-Aware Helpers
;
; Resides in Bank $2B ($2BF600-$2BFFFF, Sprites/all_sprites.asm) to keep tight
; Banks $31/$32 clear. Bank $2B (< $40) mirrors low WRAM $0000-$1FFF natively.
; Uses Slots 2-3 ($5800-$5FFF = ManhandlaGraphics+$1000 via Graphics_Transfer)
; when Room $005B (D1 v4 arena) loads so Slot 0-1 dungeon enemies retain intact VRAM.
; =========================================================

!Sub_HelmetChuchu_GiantMiniboss = $01
!Sub_HelmetChuchu_GiantHelmet   = $02
!Sub_HelmetChuchu_SporeOrb      = $03

; ---------------------------------------------------------
; Out: A = CHR base offset ($00 Slot 0, $40 Slot 1, $80 Slot 2) when Sheet 0xB0
; ($3D) or 0xB1 ($3E) is loaded in the active spriteset ($0AA3 -> $00DB57).
; Entry/Exit: M=8, X=8, caller DBR < $40. Preserves X and Y.
; ---------------------------------------------------------
HelmetChuchu_GetChrSlotOffset:
{
  PHX : PHY
  LDA.w $0AA3 : CMP.b #$90 : BCS .slot0
  REP #$30
  AND.w #$00FF : ASL #2 : TAX
  SEP #$20
  LDA.l $00DB57+0, X : CMP.b #$3D : BEQ .slot0_16 : CMP.b #$3E : BEQ .slot0_16
  LDA.l $00DB57+2, X : CMP.b #$3D : BEQ .slot2_16 : CMP.b #$3E : BEQ .slot2_16
  LDA.l $00DB57+1, X : CMP.b #$3D : BEQ .slot1_16 : CMP.b #$3E : BEQ .slot1_16
.slot0_16
  SEP #$10
.slot0
  PLY : PLX
  LDA.b #$00
  RTL
.slot1_16
  SEP #$10
  PLY : PLX
  LDA.b #$40
  RTL
.slot2_16
  SEP #$10
  PLY : PLX
  LDA.b #$80
  RTL
}

; ---------------------------------------------------------
; Regular Helmet ChuChu Gust Jar inhale check ($0273 == #$01).
; Entry/Exit: M=8, X=8, caller DBR < $40. Returns C=1 when sustained inhale in
; nozzle cone pops the helmet/mask off.
; ---------------------------------------------------------
HelmetChuchu_CheckGustInhale:
{
  LDA.w $0273 : CMP.b #$01 : BEQ .inhaling
    LDA.w SprMiscE, X : BEQ .no_pop
      DEC.w SprMiscE, X
    .no_pop
    CLC
    RTL
.inhaling
  JSR HelmetChuchu_InGustCone : BCC .decay
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    LDA.w SprMiscE, X : INC A : STA.w SprMiscE, X
    LDY.b #08
    LDA.w $0276 : CMP.b #$02 : BCC +
      LDY.b #04 ; Tier 2+ Gust Jar pops helmet briskly
    +
    STY.b $00
    LDA.w SprMiscE, X : CMP.b $00 : BCC .not_yet
      STZ.w SprMiscE, X
      SEC
      RTL
.decay
  LDA.w SprMiscE, X : BEQ .not_yet
    LDA.b $1A : AND.b #$03 : BNE .not_yet
      DEC.w SprMiscE, X
.not_yet
  CLC
  RTL
}

; C=1 if sprite X is inside Gust Jar inhale cone (fwd 0..76 px, |perp| <= 32 px).
; Entry/Exit: M=8, X=8, DBR < $40. Clobbers A, $00-$05. Preserves X, Y.
HelmetChuchu_InGustCone:
{
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $22 : STA.b $00 ; signed dx
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b $20 : STA.b $02 ; signed dy

  LDA.w $0277 : AND.w #$0006
  BEQ .dir_up
  CMP.w #$0002 : BEQ .dir_down
  CMP.w #$0004 : BEQ .dir_left
  ; right
    LDA.b $00 : STA.b $04
    LDA.b $02
    BRA .chk
.dir_up
    LDA.b $02 : EOR.w #$FFFF : INC A : STA.b $04
    LDA.b $00
    BRA .chk
.dir_down
    LDA.b $02 : STA.b $04
    LDA.b $00
    BRA .chk
.dir_left
    LDA.b $00 : EOR.w #$FFFF : INC A : STA.b $04
    LDA.b $02
.chk
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0021 : BCS .out
  LDA.b $04 : BMI .out
  CMP.w #$004D : BCS .out
  SEP #$20
  SEC
  RTS
.out
  SEP #$20
  CLC
  RTS
}

; Local Hookshot active check for Bank $32 (C=1 if Hookshot ancilla $1F active).
GiantChuchu_CheckForHookshot:
{
  PHX
  LDX.b #$0A
  .next_ancilla
  LDA.w $0C4A, X : CMP.b #$1F : BNE .not_hook
    PLX
    SEC
    RTS
  .not_hook
  DEX : BPL .next_ancilla
  PLX
  CLC
  RTS
}

; =========================================================
; Giant Helmet ChuChu Miniboss ($05 Subtypes $01..$03)
; =========================================================

Sprite_GiantChuchu_Prep:
{
  PHB : PHK : PLB
  LDA.w SprSubtype, X : CMP.b #!Sub_HelmetChuchu_GiantMiniboss : BNE .sub_prop
    ; Despawn once this room's reward chest (chest 0: $0403 bit 0, persisted
    ; immediately to SRAM $7EF0B6 bit 4 by OpenChest/Underworld_SaveRoomData in
    ; D1 $5B) has been opened. Room tag $2E never sets $0403 bit 7.
    LDA.w $0403 : AND.b #$01 : BNE .already_cleared
    LDA.b #$38 : STA.w SprHealth, X     ; 56 HP miniboss
    LDA.b #$0B : STA.w SprNbrOAM, X     ; 9 body + 2 helmet dome OAM slots
    LDA.b #$8D : STA.w SprHitbox, X     ; Large boss hitbox
    LDA.b #$80 : STA.w SprDefl, X
    LDA.w SprGfxProps, X : ORA.b #$40 : STA.w SprGfxProps, X ; Helmet armor clinks attacks!
    STZ.w SprMiscB, X
    STZ.w SprMiscD, X                   ; 0 = armored dome helmet ON
    STZ.w SprMiscE, X                   ; 0 = Stalk beat
    STZ.w SprMiscF, X
    STZ.w SprMiscG, X                   ; Gust inhale tug accumulator
    LDA.b #$38 : STA.w SprTimerD, X
    STZ.w SprFrame, X
    JSL D1BossGfx_ResetOnPrep
    PLB
    RTL
  .already_cleared
    STZ.w SprState, X
    PLB
    RTL
  .sub_prop
  LDA.b #$03 : STA.w SprNbrOAM, X
  PLB
  RTL
}

Sprite_GiantChuchu_Long:
{
  PHB : PHK : PLB
  LDA.w SprSubtype, X
  CMP.b #!Sub_HelmetChuchu_GiantHelmet : BEQ .flying_helmet
  CMP.b #!Sub_HelmetChuchu_SporeOrb    : BEQ .spore_orb

  ; Main Miniboss (Subtype $01)
  JSL D1BossGfx_EnsureLoaded
  LDA.w SprState, X : CMP.b #$06 : BNE .draw_boss
    LDA.w SprTimerA, X : CMP.b #$0A : BCC .skip_draw
  .draw_boss
  JSR Sprite_GiantChuchu_Draw
  .skip_draw
  JSL Sprite_CheckActive : BCC .done
    JSR Sprite_GiantChuchu_Main
  .done
  PLB
  RTL

.flying_helmet
  JSR GiantChuchu_DrawDetachedHelmet
  JSL Sprite_CheckActive : BCC .done
    JSR GiantChuchu_UpdateDetachedHelmet
  PLB
  RTL

.spore_orb
  JSR GiantChuchu_DrawSporeOrb
  JSL Sprite_CheckActive : BCC .done
    JSR GiantChuchu_UpdateSporeOrb
  PLB
  RTL
}

Sprite_GiantChuchu_Main:
{
  LDA.w SprMiscD, X : BNE .phase2_gel
    ; --- Phase 1: Armored Giant Helmet ChuChu ---
    JSR GiantChuchu_Phase1_Armored
    BRA .post_damage
  .phase2_gel
    ; --- Phase 2: Exposed Gel (Minish Cap Suction Tip-Over Loop) ---
    JSR GiantChuchu_Phase2_Gel
  .post_damage
  PHX
  JSL Sprite_DamageFlash_Long
  JSL Sprite_CheckDamageFromPlayer
  %DoDamageToPlayerSameLayerOnContact()
  PLX
  RTS
}

GiantChuchu_Phase1_Armored:
{
  %PlayAnimation(0, 2, 12)

  ; Hookshot or sustained Gust Jar inhale rattles & pops the giant dome helmet!
  JSR GiantChuchu_CheckForHookshot : BCC .chk_gust
    LDA.w SprFlash, X : BNE .pop_giant_helmet
.chk_gust
  LDA.w $0273 : CMP.b #$01 : BNE .decay_tug
  JSR HelmetChuchu_InGustCone : BCC .decay_tug
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    LDA.w SprMiscG, X : INC A : STA.w SprMiscG, X
    ; Periodic suction strain cue while helmet lifts
    LDA.b $1A : AND.b #$07 : BNE +
      LDA.b #$2A : JSL Sound_SetSfx3PanLong
    +
    LDY.b #18
    LDA.w $0276 : CMP.b #$02 : BCC +
      LDY.b #10
    +
    STY.b $00
    LDA.w SprMiscG, X : CMP.b $00 : BCC .done_p1
    .pop_giant_helmet
      STZ.w SprMiscG, X
      STZ.w SprXSpeed, X
      STZ.w SprYSpeed, X
      LDA.b #$01 : STA.w SprMiscD, X ; Helmet stripped -> Phase 2!
      LDA.w SprGfxProps, X : AND.b #$BF : STA.w SprGfxProps, X ; Vulnerable!
      LDA.b #$03 : STA.w SprMiscE, X ; Immediate stunned punish window
      LDA.b #$44 : STA.w SprTimerD, X
      LDA.b #$21 : JSL Sound_SetSfx2PanLong ; Heavy armor pop thud
      LDA.b #$32 : JSL Sound_SetSfx3PanLong ; Elastic BOING reveal
      JSR GiantChuchu_SpawnDetachedHelmet
      RTS

.decay_tug
  LDA.w SprMiscG, X : BEQ +
    LDA.b $1A : AND.b #$03 : BNE +
      DEC.w SprMiscG, X
  +

  ; Armored patrol: steady approach + periodic aimed spore shot
  LDA.b #$0A : JSL Sprite_ApplySpeedTowardsPlayer
  JSL Sprite_Move
  JSL Sprite_BounceFromTileCollision
  LDA.w SprTimerD, X : BNE .done_p1
    JSR GiantChuchu_SpawnSingleOrb
    LDA.b #$30 : JSL Sound_SetSfx3PanLong
    LDA.b #$54 : STA.w SprTimerD, X
.done_p1
  RTS
}

GiantChuchu_Phase2_Gel:
{
  LDA.w SprMiscE, X
  JSL JumpTableLocal

  dw .beat_stalk
  dw .beat_swell
  dw .beat_lunge
  dw .beat_punish

.beat_stalk
  %PlayAnimation(0, 2, 12)
  LDA.b #$0C
  LDY.w SprHealth, X : CPY.b #$1D : BCS +
    LDA.b #$10 ; Enraged faster stalk below half HP
  +
  JSL Sprite_ApplySpeedTowardsPlayer
  JSL Sprite_Move
  JSL Sprite_BounceFromTileCollision
if !DISABLE_ITEMS == 0
  ; Sustained Gust Jar inhale tugs gel base & tips Giant ChuChu over!
  JSL BigChuchu_CheckGustInhale_Long|$800000 : BCC +
    RTS
  +
endif
  LDA.w SprTimerD, X : BNE .stalk_done
    LDA.b #$01 : STA.w SprMiscE, X
    STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
    LDA.b #$1E
    LDY.w SprHealth, X : CPY.b #$1D : BCS +
      LDA.b #$16
    +
    STA.w SprTimerD, X
    LDA.b #$32 : JSL Sound_SetSfx3PanLong
.stalk_done
  RTS

.beat_swell
  %PlayAnimation(0, 2, 4)
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
if !DISABLE_ITEMS == 0
  JSL BigChuchu_CheckGustInhale_Long|$800000 : BCC +
    RTS
  +
endif
  LDA.w SprTimerD, X : BNE .swell_done
    INC.w SprMiscF, X
    LDA.w SprMiscF, X : AND.b #$01 : BEQ .start_lunge
      ; Pattern A: Paired Aimed Spore Orbs -> Punish Window
      JSR GiantChuchu_SpawnAimedPair
      LDA.b #$30 : JSL Sound_SetSfx3PanLong
      LDA.b #$03 : STA.w SprMiscE, X
      LDA.b #$28
      LDY.w SprHealth, X : CPY.b #$1D : BCS +
        LDA.b #$1E
      +
      STA.w SprTimerD, X
      RTS
    .start_lunge
    ; Pattern B: Elastic Lunge Dash
    LDA.b #$1C
    LDY.w SprHealth, X : CPY.b #$1D : BCS +
      LDA.b #$22
    +
    JSL Sprite_ApplySpeedTowardsPlayer
    LDA.b #$26 : JSL Sound_SetSfx3PanLong
    LDA.b #$02 : STA.w SprMiscE, X
    LDA.b #$1A : STA.w SprTimerD, X
.swell_done
  RTS

.beat_lunge
  %PlayAnimation(0, 2, 5)
  JSL Sprite_Move
  JSL Sprite_BounceFromTileCollision
  LDA.w SprTimerD, X : CMP.b #$0D : BNE +
    JSR GiantChuchu_SpawnSingleOrb
  +
  LDA.w SprTimerD, X : BNE .lunge_done
    STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
    LDA.b #$21 : JSL Sound_SetSfx2PanLong
    LDA.b #$03 : STA.w SprMiscE, X
    LDA.b #$2E
    LDY.w SprHealth, X : CPY.b #$1D : BCS +
      LDA.b #$22
    +
    STA.w SprTimerD, X
.lunge_done
  RTS

.beat_punish
  ; Toppled/squished gel: full damage from Sword, Boomerang, Slingshot!
  %PlayAnimation(0, 2, 18)
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.w SprTimerD, X : BNE .punish_done
    STZ.w SprMiscE, X
    LDA.b #$44
    LDY.w SprHealth, X : CPY.b #$1D : BCS +
      LDA.b #$30
    +
    STA.w SprTimerD, X
.punish_done
  RTS
}

GiantChuchu_SpawnDetachedHelmet:
{
  PHX
  LDA.b #Sprite_HelmetChuchu
  JSL Sprite_SpawnDynamically : BMI .done
    LDA.b #!Sub_HelmetChuchu_GiantHelmet : STA.w SprSubtype, Y
    LDA.w SprX, X : STA.w SprX, Y
    LDA.w SprXH, X : STA.w SprXH, Y
    LDA.w SprY, X : STA.w SprY, Y
    LDA.w SprYH, X : STA.w SprYH, Y
    LDA.b #$12 : STA.w SprXSpeed, Y
    LDA.b #$E8 : STA.w SprYSpeed, Y ; Pops upward and arcs away!
    LDA.b #$28 : STA.w SprTimerE, Y
    LDA.b #$02 : STA.w SprNbrOAM, Y
    LDA.b #$40 : STA.w SprGfxProps, Y
    LDA.w SprHitbox, Y : ORA.b #$40 : STA.w SprHitbox, Y ; not counted for kill-room checks
  .done
  PLX
  RTS
}

GiantChuchu_UpdateDetachedHelmet:
{
  JSL Sprite_Move
  LDA.w SprYSpeed, X : CLC : ADC.b #$02 : STA.w SprYSpeed, X
  LDA.w SprTimerE, X : BNE .keep
    STZ.w SprState, X
  .keep
  RTS
}

GiantChuchu_SpawnSingleOrb:
{
  LDA.b #$16 : JSL Sprite_ProjectSpeedTowardsPlayer
  LDA.b $01 : STA.b $06
  LDA.b $00 : STA.b $07
  JMP GiantChuchu_EmitOrb
}

GiantChuchu_SpawnAimedPair:
{
  LDA.b #$1A : JSL Sprite_ProjectSpeedTowardsPlayer
  LDA.b $01 : STA.b $08
  LDA.b $00 : STA.b $09
  LDA.b $09 : CMP.b #$80 : ROR A : CMP.b #$80 : ROR A : STA.b $0A
  LDA.b $08 : CMP.b #$80 : ROR A : CMP.b #$80 : ROR A : STA.b $0B

  LDA.b $08 : SEC : SBC.b $0A : PHA
  LDA.b $09 : CLC : ADC.b $0B : PHA

  LDA.b $08 : CLC : ADC.b $0A : STA.b $06
  LDA.b $09 : SEC : SBC.b $0B : STA.b $07
  JSR GiantChuchu_EmitOrb

  PLA : STA.b $07
  PLA : STA.b $06
  JMP GiantChuchu_EmitOrb
}

GiantChuchu_EmitOrb:
{
  PHX
  LDA.b #Sprite_HelmetChuchu
  JSL Sprite_SpawnDynamically : BMI .done
    LDA.b #!Sub_HelmetChuchu_SporeOrb : STA.w SprSubtype, Y
    LDA.w SprX, X : STA.w SprX, Y
    LDA.w SprXH, X : STA.w SprXH, Y
    LDA.w SprY, X : CLC : ADC.b #$10 : STA.w SprY, Y
    LDA.w SprYH, X : ADC.b #$00 : STA.w SprYH, Y
    LDA.b $06 : STA.w SprXSpeed, Y
    LDA.b $07 : STA.w SprYSpeed, Y
    LDA.b #$00 : STA.w SprXRound, Y : STA.w SprYRound, Y
    LDA.b #$40 : STA.w SprProps, Y
    LDA.b #$78 : STA.w SprTimerE, Y
    LDA.b #$01 : STA.w SprNbrOAM, Y
    ; $0F60 bit 6: CheckIfScreenIsClear skips it, so a live orb never holds back the kill chest.
    LDA.b #$43 : STA.w SprHitbox, Y
  .done
  PLX
  RTS
}

GiantChuchu_UpdateSporeOrb:
{
  %PlayAnimation(0, 1, 4)
  ; Gust Jar blast wave disperses incoming spore orbs!
  LDA.w $0273 : CMP.b #$02 : BNE .no_gust_clear
    JSR HelmetChuchu_InGustCone : BCC .no_gust_clear
      STZ.w SprState, X
      LDA.b #$30 : JSL Sound_SetSfx3PanLong
      RTS
.no_gust_clear
  JSL Sprite_Move
  JSL Sprite_CheckTileCollision : BNE .despawn
  LDA.w SprTimerE, X : BEQ .despawn
  %DoDamageToPlayerSameLayerOnContact()
  RTS
.despawn
  STZ.w SprState, X
  RTS
}

; Draws 48x48 Giant ChuChu gel body (9 tiles, $80..$D9) + optional armored
; dome helmet crown (2 tiles, $CD mirrored) when SprMiscD == 0.
Sprite_GiantChuchu_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    RTS
  .on_screen
  ; Region B's player-defer fallback ($01F8) only has 2 safe slots before $0AA0
  ; (MAINGFX/BGSET1/BGSET2/PALBUFNL). Reserve the 11-tile miniboss from large
  ; Region A (max backup $0170) so OAM size/X9 writes never smash $0AA0..$0AA8.
  LDA.w SprState, X : CMP.b #$06 : BEQ .alloc_done
    LDA.w SprNbrOAM, X : AND.b #$1F : INC A : ASL #2
    JSL OAM_AllocateFromRegionA
  .alloc_done

  LDA.w SprFrame, X : CMP.b #$03 : BCC + : LDA.b #$00 : +
  TAY
  LDA.w .start_index, Y : STA.b $06
  LDA.w SprFlash, X : STA.b $08
  LDA.w SprMiscD, X : BEQ .no_glow
  LDA.w SprMiscE, X : CMP.b #$01 : BNE .no_glow
    LDA.b $1A : AND.b #$06 : ORA.b $08 : STA.b $08
  .no_glow

  ; Toppled squish offset (+4 px Y when SprMiscD==1 && SprMiscE==3)
  STZ.b $0A : STZ.b $0B
  LDA.w SprMiscD, X : BEQ .no_squish
  LDA.w SprMiscE, X : CMP.b #$03 : BNE .no_squish
    LDA.b #$04 : STA.b $0A
  .no_squish

  PHX
  LDX.b #$08 ; 9 body tiles (indices 8..0)
  LDY.b #$00
  .next_body
    PHX
    TXA : CLC : ADC.b $06 : PHA
    ASL A : TAX
    REP #$20
    LDA.b $00 : CLC : ADC.w .x_offsets, X : STA.b ($90), Y
    AND.w #$0100 : STA.b $0E
    INY
    LDA.b $02 : CLC : ADC.w .y_offsets, X : CLC : ADC.b $0A : STA.b ($90), Y
    CLC : ADC.w #$0010 : CMP.w #$0100
    SEP #$20
    BCC .y_ok
      LDA.b #$F0 : STA.b ($90), Y : STA.b $0E
    .y_ok
    PLX
    INY
    LDA.w .chr, X : STA.b ($90), Y
    INY
    LDA.b #$33 : ORA.b $08 : STA.b ($90), Y
    PHY
    TYA : LSR #2 : TAY
    LDA.b #$02 : ORA.b $0F : STA.b ($92), Y
    PLY : INY
    PLX : DEX : BPL .next_body
  PLX

  ; If armored (SprMiscD == 0), draw 2 giant metallic helmet dome crown tiles atop body!
  LDA.w SprMiscD, X : BEQ +
    JMP .draw_done
  +
    LDA.w SprMiscG, X : LSR #2 : STA.b $04 ; lift 0..4 px
    STZ.b $05
    LDA.w SprMiscG, X : BEQ .no_rattle
      LDA.b $1A : AND.b #$02 : DEC A : STA.b $05 ; +-1 px rattle
    .no_rattle
    ; Left crown half ($CD) at (-4 + rattle, -6 - lift)
    REP #$20
    LDA.b $05 : AND.w #$00FF : BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
    CLC : ADC.b $00 : SEC : SBC.w #$0004 : STA.b ($90), Y
    AND.w #$0100 : STA.b $0E
    INY
    LDA.b $04 : AND.w #$00FF : STA.b $0C
    LDA.b $02 : SEC : SBC.w #$0006 : SEC : SBC.b $0C : STA.b ($90), Y
    CLC : ADC.w #$0010 : CMP.w #$0100
    SEP #$20
    BCC .hy1_ok
      LDA.b #$F0 : STA.b ($90), Y : STA.b $0E
    .hy1_ok
    INY : LDA.b #$CD : STA.b ($90), Y
    INY : LDA.b #$39 : ORA.b $08 : STA.b ($90), Y ; SP-4 bronze/olive armor
    PHY : TYA : LSR #2 : TAY : LDA.b #$02 : ORA.b $0F : STA.b ($92), Y : PLY : INY

    ; Right crown half ($CD H-flip) at (+12 + rattle, -6 - lift)
    REP #$20
    LDA.b $05 : AND.w #$00FF : BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
    CLC : ADC.b $00 : CLC : ADC.w #$000C : STA.b ($90), Y
    AND.w #$0100 : STA.b $0E
    INY
    LDA.b $02 : SEC : SBC.w #$0006 : SEC : SBC.b $0C : STA.b ($90), Y
    CLC : ADC.w #$0010 : CMP.w #$0100
    SEP #$20
    BCC .hy2_ok
      LDA.b #$F0 : STA.b ($90), Y : STA.b $0E
    .hy2_ok
    INY : LDA.b #$CD : STA.b ($90), Y
    INY : LDA.b #$79 : ORA.b $08 : STA.b ($90), Y ; H-flipped SP-4 crown
    PHY : TYA : LSR #2 : TAY : LDA.b #$02 : ORA.b $0F : STA.b ($92), Y : PLY

  .draw_done
  RTS

  .start_index
    db $00, $09, $12
  .x_offsets
    dw -12, 4, 20, -12, 4, 12, -12, 4, 12
    dw -12, 4, 20, -12, 4, 12, -12, 4, 12
    dw -12, 4, 20, -12, 4, 12, -8, 8, 16
  .y_offsets
    dw 8, 8, 8, 16, 16, 16, 32, 32, 32
    dw 8, 8, 8, 16, 16, 16, 32, 32, 32
    dw 8, 8, 8, 16, 16, 16, 32, 32, 32
  .chr
    db $80, $82, $84, $90, $92, $93, $B0, $B2, $B3
    db $80, $82, $84, $90, $92, $93, $D0, $D2, $D3
    db $80, $82, $84, $90, $92, $93, $D6, $D8, $D9
}

GiantChuchu_DrawDetachedHelmet:
{
  JSL Sprite_PrepOamCoord : BCC + : RTS : +
  LDA.b #$08 : JSL OAM_AllocateFromRegionA
  LDY.b #$00
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0004 : STA.b ($90), Y : AND.w #$0100 : STA.b $0E : INY
  LDA.b $02 : STA.b ($90), Y : CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC + : LDA.b #$F0 : STA.b ($90), Y : STA.b $0E : +
  INY : LDA.b #$CD : STA.b ($90), Y
  INY : LDA.b #$39 : STA.b ($90), Y
  PHY : TYA : LSR #2 : TAY : LDA.b #$02 : ORA.b $0F : STA.b ($92), Y : PLY : INY
  REP #$20
  LDA.b $00 : CLC : ADC.w #$000C : STA.b ($90), Y : AND.w #$0100 : STA.b $0E : INY
  LDA.b $02 : STA.b ($90), Y : CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC + : LDA.b #$F0 : STA.b ($90), Y : STA.b $0E : +
  INY : LDA.b #$CD : STA.b ($90), Y
  INY : LDA.b #$79 : STA.b ($90), Y
  PHY : TYA : LSR #2 : TAY : LDA.b #$02 : ORA.b $0F : STA.b ($92), Y : PLY
  RTS
}

GiantChuchu_DrawSporeOrb:
{
  JSL Sprite_PrepOamCoord : BCC + : RTS : +
  JSL Sprite_OAM_AllocateDeferToPlayer
  LDY.b #$00
  REP #$20
  LDA.b $00 : STA.b ($90), Y : AND.w #$0100 : STA.b $0E : INY
  LDA.b $02 : STA.b ($90), Y : CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC + : LDA.b #$F0 : STA.b ($90), Y : STA.b $0E : +
  INY
  LDA.w SprFrame, X : BEQ +
    LDA.b #$A8 : BRA ++
  +
  LDA.b #$88
  ++
  STA.b ($90), Y
  INY : LDA.b #$33 : STA.b ($90), Y
  PHY : TYA : LSR #2 : TAY : LDA.b #$02 : ORA.b $0F : STA.b ($92), Y : PLY
  RTS
}
