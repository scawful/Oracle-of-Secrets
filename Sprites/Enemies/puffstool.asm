; =========================================================

!SPRID              = Sprite_Puffstool
!PUFFSTOOL_NMI_UPLOAD = 1
!NbrTiles           = 06  ; 4 death poof + max 2 body + 1 shadow (allocates 7 slots)
!Harmless           = 00  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 0   ; Number of Health the sprite have
!Damage             = 0   ; (08 is a whole heart), 04 is half heart
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 00  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 01 = small shadow, 00 = no shadow
!Shadow             = 00  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 0   ; Unused in this template (can be 0 to 7)
!Hitbox             = 0   ; 00 to 31, can be viewed in sprite draw tool
!Persist            = 00  ; 01 = your sprite continue to live offscreen
!Statis             = 00  ; 00 = is sprite is alive?, (kill all enemies room)
!CollisionLayer     = 00  ; 01 = will check both layer for collision
!CanFall            = 00  ; 01 sprite can fall in hole, 01 = can't fall
!DeflectArrow       = 00  ; 01 = deflect arrows
!WaterSprite        = 00  ; 01 = can only walk shallow water
!Blockable          = 00  ; 01 = can be blocked by link's shield?
!Prize              = 0   ; 00-15 = the prize pack the sprite will drop from
!Sound              = 00  ; 01 = Play different sound when taking damage
!Interaction        = 00  ; ?? No documentation
!Statue             = 00  ; 01 = Sprite is statue
!DeflectProjectiles = 00  ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 00  ; 01 = Impervious to arrows
!ImpervSwordHammer  = 00  ; 01 = Impervious to sword and hammer attacks
!Boss               = 00  ; 00 = normal sprite, 01 = sprite is a boss

%Set_Sprite_Properties(Sprite_Puffstool_Prep, Sprite_Puffstool_Long)

; =========================================================

Sprite_Puffstool_Long:
{
  PHB : PHK : PLB
  JSL Puffstool_EnsureVramLoaded|$800000
  ; Keep drawing the body while SpriteModule_Die ($0DD0 == 6) counts SprTimerA
  ; down from $1F to $0A (in Region A slots after SpriteDeath_DrawPoof).
  LDA.w SprState, X : CMP.b #$06 : BNE .draw
    LDA.w SprTimerA, X : CMP.b #$0A : BCC .dying
  .draw
  JSR Sprite_Puffstool_Draw : BCS .dying
    JSL Sprite_DrawShadow
  .dying
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    JSR Sprite_Puffstool_Main
  .SpriteIsNotActive
  PLB
  RTL
}

; =========================================================

Sprite_Puffstool_Prep:
{
  PHB : PHK : PLB
  LDA.l Sword : BEQ +
    DEC A
  +
  TAY
  LDA.w .health, Y : STA.w SprHealth, X
  LDA.b #$80 : STA.w SprDefl, X
  JSL Puffstool_EnsureVramLoaded|$800000
  PLB
  RTL

  .health
    db $04, $08, $0A, $10
}

; =========================================================

Sprite_Puffstool_Main:
{
  %SpriteJumpTable(Puffstool_Walking,
                   Puffstool_Stunned,
                   Puffstool_Spores)

  Puffstool_Walking:
  {
    %PlayAnimation(0,6,10)

    JSL Sprite_PlayerCantPassThrough

    LDA.w SprTimerA, X : BNE +
      JSL Sprite_SelectNewDirection
    +
    JSL Sprite_MoveXyz
    JSL Sprite_BounceFromTileCollision
    JSL Sprite_DamageFlash_Long
    JSL ThrownSprite_TileAndSpriteInteraction_long
    JSL Sprite_CheckIfRecoiling
    JSL Sprite_CheckDamageFromPlayer : BCC .no_dano
      %GotoAction(1)
      %SetTimerA($60)
      %SetTimerF($20)
    .no_dano

    RTS
  }

  Puffstool_Stunned:
  {
    %PlayAnimation(7,7,10)

    JSL Sprite_CheckIfLifted
    JSL Sprite_DamageFlash_Long
    JSL ThrownSprite_TileAndSpriteInteraction_long

    LDA.w SprTimerA, X : BNE +
      %GotoAction(0)

      JSL GetRandomInt : AND.b #$1F : BEQ .bomb
        JSR Puffstool_SpawnSpores
        RTS
      .bomb
      LDA.b #$4A ; SPRITE 4A
      LDY.b #$0B
      JSL Sprite_SpawnDynamically : BMI .no_space
        JSL Sprite_SetSpawnedCoordinates
        JSL Sprite_TransmuteToBomb
      .no_space
    +
    RTS
  }

  Puffstool_Spores:
  {
    %StartOnFrame(8)
    %PlayAnimation(8,11,10)

    JSL Sprite_MoveXyz
    JSL Sprite_CheckDamageToPlayerSameLayer

    LDA.w SprTimerC, X : BNE +
      STZ.w SprState, X
    +
    RTS
  }
}

Puffstool_SpawnSpores:
{
  LDA.b #$0C ; SFX2.0C
  JSL $0DBB7C ; SpriteSFX_QueueSFX2WithPan

  LDA.b #$03 : STA.b $0D

  .nth_child
  LDA.b #$B1 : JSL Sprite_SpawnDynamically : BMI .no_space
    JSL Sprite_SetSpawnedCoordinates
    PHX

    LDX.b $0D
    LDA.w .speed_x, X : STA.w SprXSpeed, Y
    LDA.w .speed_y, X : STA.w SprYSpeed, Y
    LDA.b #$20 : STA.w $0F80, Y
    LDA.b #$FF : STA.w $0E80, Y
    LDA.b #$40 : STA.w SprTimerC, Y
    LDA.b #$01 : STA.w SprSubtype, Y
    LDA.b #$02 : STA.w SprAction, Y

    PLX
  .no_space
  DEC.b $0D
  BPL .nth_child
  RTS

  .speed_x
  db  11, -11, -11, 11

  .speed_y
  db   0,  11,   0, -11
}

; =========================================================

Sprite_Puffstool_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    SEC
    RTS
  .on_screen
  LDA.w SprState, X : CMP.b #$06 : BEQ .alloc_done
    JSL Sprite_OAM_AllocateDeferToPlayer
  .alloc_done
  LDA.w SprGfx, X : CLC : ADC.w SprFrame, X : CMP.b #$0C : BCC .frame_ok
    LDA.b #$00
  .frame_ok
  TAY
  LDA.w .start_index, Y : STA $06
  LDA.w SprState, X : CMP.b #$06 : BEQ .dying_flash
    LDA.w SprFlash, X : ASL A : BRA .apply_flash
  .dying_flash
    LDA.w SprFlash, X
  .apply_flash
  AND.b #$0E : STA $08
  PHX
  LDX .nbr_of_tiles, Y
  LDY.b #$00
  .nextTile
    PHX
    TXA : CLC : ADC $06
    PHA
    ASL A : TAX
    REP #$20
    LDA $00 : CLC : ADC .x_offsets, X : STA ($90), Y
    AND.w #$0100 : STA $0E
    INY
    LDA $02 : CLC : ADC .y_offsets, X : STA ($90), Y
    CLC : ADC #$0010 : CMP.w #$0100
    SEP #$20
    BCC .on_screen_y
      LDA.b #$F0 : STA ($90), Y : STA $0E
    .on_screen_y
    PLX
    INY
    LDA .chr, X : STA ($90), Y
    INY
    LDA.l Puffstool_VramState : CMP.b #$01 : BEQ .use_4bpp_prop
      LDA .properties, X : BRA .write_prop
    .use_4bpp_prop
      LDA .properties_4bpp, X
    .write_prop
    EOR $08 : STA ($90), Y
    PHY
    TYA : LSR #2 : TAY
    LDA .sizes, X : ORA $0F : STA ($92), Y
    PLY : INY
    PLX : DEX : BPL .nextTile
  PLX
  CLC
  RTS

  .start_index
    db $00, $02, $04, $06, $08, $0A, $0C, $0E, $0F, $10, $11, $12
  .nbr_of_tiles
    db 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0
  .x_offsets
    dw 0, 0
    dw 0, 0
    dw 0, 0
    dw 0, 0
    dw 0, 0
    dw 0, 0
    dw 0, 0
    dw 0
    dw 0
    dw 0
    dw 0
    dw 4
  .y_offsets
    dw -8, 0
    dw 0, -8
    dw 0, -8
    dw 0, -8
    dw 0, -8
    dw 0, -8
    dw 0, -8
    dw 0
    dw 0
    dw 0
    dw 0
    dw 4
  .chr
    db $C0, $D0
    db $D2, $C2
    db $D4, $C4
    db $D2, $C2
    db $D0, $C0
    db $D2, $C2
    db $D4, $C4
    db $D6
    db $EA
    db $C8
    db $E8
    db $F7
  .properties
    db $33, $33
    db $33, $33
    db $33, $33
    db $33, $33
    db $33, $33
    db $73, $73
    db $73, $73
    db $3D
    db $33
    db $33
    db $33
    db $33
  ; 4BPP Universal LW SP4 ($39 normal, $79 H-flipped) once 8-stage NMI stream completes
  ; (0 B custom CGRAM DMA; vanilla .properties above runs as zero-flicker 3BPP fallback)
  .properties_4bpp
    db $39, $39
    db $39, $39
    db $39, $39
    db $39, $39
    db $39, $39
    db $79, $79
    db $79, $79
    db $39
    db $39
    db $39
    db $39
    db $39
  .sizes
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02
    db $02
    db $02
    db $02
    db $02
    db $00
}

; ==============================================================================
; Bank $68 Slot-3 8-Stage Metered NMI 4BPP VRAM Streamer ($5C00..$5FFF)
; Upgrades Puffstool ($C0..$FF) to 14-color 4BPP on Universal LW SP4 (0 B CGRAM)
; while keeping vanilla 3BPP g$AE as zero-flicker fallback during the 8f upload.
; Hardware Constraint: Bank $68 (>=$40) does NOT mirror LowRAM/IO — keep DBR=$00!
; ==============================================================================
pushpc
org $68E000 ; @manifest-org-bank=$68
if defined("StretchMushroom_Bank68End")
  assert StretchMushroom_Bank68End <= $68E000, "StretchMushroom overlapped Puffstool Bank $68 slice ($68E000)"
endif

Puffstool_Bank68Start:

; Arms 8-stage 4BPP Slot-3 DMA on room/area entry or invalidation.
; Preserves full 16-bit A, X, Y, caller P, and DBR.
Puffstool_EnsureVramLoaded:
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
  LDA.l Puffstool_VramState : BEQ .arm
  TXA : CMP.l Puffstool_LastArea : BNE .arm
  TYA : CMP.l Puffstool_LastInd : BNE .arm
.done
  REP #$30
  PLY : PLX : PLA
  PLP
  RTL

.arm
  TXA : STA.l Puffstool_LastArea
  TYA : STA.l Puffstool_LastInd
  LDA.b #$80 : STA.l Puffstool_VramState
  BRA .done
}

; Called from MidframeGuards_NmiDispatch ($008B25) when Puffstool_VramState < 0.
; Entry: M=8, X=16, DBR=$00, VMAIN=$80, DMA0=$1801.
; Exit : M=8, X=16, DBR=$00, $4304=#$7E, $4302=$0ADC; Carry SET if DMA ran.
Puffstool_NmiUpload:
{
  SEP #$20
  REP #$10

  ; Verify live context matches cached area/room
  LDA.b $1B : BNE .chk_uw
    LDA.l Puffstool_LastInd : BNE .abort_near
    LDA.b $8A : CMP.l Puffstool_LastArea : BNE .abort_near
    BRA .ctx_ok
.chk_uw
  LDA.b $A1 : AND.b #$01 : ORA.b #$80
  CMP.l Puffstool_LastInd : BNE .abort_near
  LDA.b $A0 : CMP.l Puffstool_LastArea : BNE .abort_near

.ctx_ok
  LDA.l Puffstool_VramState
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
  LDA.b #Puffstool_GfxStart>>16 : STA.w $4304

  ; Stage s = Puffstool_VramState & #$07 (0..7)
  ; DMA source = Puffstool_GfxStart + (s * 256), VRAM word = $5C00 + (s * 128)
  REP #$20
  LDA.w #$1801 : STA.w $4300
  LDA.l Puffstool_VramState : AND.w #$0007
  XBA                                      ; s << 8 ($0000..$0700)
  PHA
  CLC : ADC.w #Puffstool_GfxStart&$FFFF : STA.w $4302
  PLA
  LSR A                                    ; s << 7 ($0000..$0380)
  CLC : ADC.w #$5C00 : STA.w $2116
  LDA.w #$0100 : STA.w $4305               ; 256 B linear burst
  SEP #$20
  LDA.b #$01 : STA.w $420B

  LDA.l Puffstool_VramState : INC A
  CMP.b #$88 : BCC +
    LDA.b #$01                             ; Stage 7 complete -> live!
  +
  STA.l Puffstool_VramState

  ; Restore animated BG DMA defaults for $008B5C
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20
  PLY : PLX
  SEC
  RTL

.abort
  LDA.b #$00 : STA.l Puffstool_VramState
.yield
.idle
  CLC
  RTL
}

; 2,048 bytes: 128x32 linear 4BPP sheet -> Slot 3 CHR $C0..$FF ($5C00..$5FFF)
Puffstool_GfxStart:
  incbin "Data/graphics/enemies/puffstool_4bpp.4bpp"
Puffstool_GfxEnd:

assert Puffstool_GfxEnd-Puffstool_GfxStart == $0800, "Puffstool 4BPP GFX must be 2048 bytes"
assert (Puffstool_GfxStart>>16) == ((Puffstool_GfxEnd-1)>>16), "Puffstool GFX crossed bank"

Puffstool_Bank68End:
print "Puffstool Bank $68 end PC: ", pc, " (", dec(Puffstool_Bank68End-Puffstool_Bank68Start), " bytes)"
assert pc() <= $68F000, "Puffstool exceeded Bank $68 slice ($68E000..$68EFFF before colorsub_lut)"
pullpc
