; =========================================================

!SPRID              = Sprite_Puffstool
!PUFFSTOOL_NMI_UPLOAD = 1
!NbrTiles           = 07  ; 4 death poof + max 3 body (16x16 cap + 2x 8x8 feet) + 1 shadow (8 slots)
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
  JSL SkyElev_D8Pipe_IsActiveRoomLong : BCC .not_d8_pipe
    JML $1E8B11
  .not_d8_pipe
  PHB : PHK : PLB
  JSL Puffstool_EnsureVramLoaded|$800000
  ; Keep drawing the body while SpriteModule_Die ($0DD0 == 6) counts SprTimerA
  ; down from $1F to $0A (in Region A slots after SpriteDeath_DrawPoof).
  LDA.w SprState, X : CMP.b #$06 : BNE .draw
    LDA.w SprTimerA, X : CMP.b #$0A : BCC .dying
  .draw
  JSL Sprite_Puffstool_Draw_Long|$800000 : BCS .dying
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
  JSL SkyElev_D8Pipe_IsActiveRoomLong : BCC .not_d8_pipe
    JML SkyElev_D8Pipe_PrepLong
  .not_d8_pipe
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

; ==============================================================================
; Bank $6B Slot-3 Low-Half 4-Stage Metered NMI 4BPP VRAM Streamer ($5C00..$5DFF)
; + Relocated Sprite_Puffstool_Draw_Long (frees ~200 B in tight Bank $32!)
; Upgrades Puffstool ($C0..$DF) to 14-color 4BPP on Universal LW SP4 (0 B CGRAM)
; while leaving Slot-3 High Half ($E0..$FF, $5E00..$5FFF) 100% untouched for
; co-resident CrystalSwitch ($1E), SpikeBlock ($8A), and Room $123 Ravio ($BB)!
; Hardware Constraint: Bank $6B (>=$40) does NOT mirror LowRAM/IO — keep DBR=$00!
; ==============================================================================
pushpc
; After Wayward MC Cast, before AbyssGbcSpr ($6BF000).
org $6BE400 ; @manifest-org-bank=$6B

Puffstool_BankStart:

; Bank $6B Draw Routine (DBR=$00, tables read via .l; returns Carry SET if off-screen)
Sprite_Puffstool_Draw_Long:
{
  PHB : LDA.b #$00 : PHA : PLB
  ; Hide cleanly during the 4-frame (66 ms) low-half Slot-3 NMI DMA so 3BPP
  ; props never draw over half-streamed 4BPP chars.
  LDA.l Puffstool_VramState : CMP.b #$90 : BCS .vram_ready
  CMP.b #$01 : BEQ .vram_ready
    PLB : CLC : RTL
  .vram_ready
  JSL Sprite_PrepOamCoord|$800000 : BCC .on_screen
    PLB : SEC : RTL
  .on_screen
  LDA.w SprState, X : CMP.b #$06 : BEQ .alloc_done
    JSL Sprite_OAM_AllocateDeferToPlayer|$800000
  .alloc_done
  LDA.w SprGfx, X : CLC : ADC.w SprFrame, X : CMP.b #$0C : BCC .frame_ok
    LDA.b #$00
  .frame_ok
  PHX : TAX
  LDA.l .start_index, X : STA.b $06
  LDA.l .nbr_of_tiles, X : STA.b $07
  PLX
  LDA.w SprState, X : CMP.b #$06 : BEQ .dying_flash
    LDA.w SprFlash, X : ASL A : BRA .apply_flash
  .dying_flash
    LDA.w SprFlash, X
  .apply_flash
  AND.b #$0E : STA.b $08
  PHX
  LDX.b $07
  LDY.b #$00
  .nextTile
    PHX
    TXA : CLC : ADC.b $06
    PHA
    ASL A : TAX
    REP #$20
    LDA.b $00 : CLC : ADC.l .x_offsets, X : STA.b ($90), Y
    AND.w #$0100 : STA.b $0E
    INY
    LDA.b $02 : CLC : ADC.l .y_offsets, X : STA.b ($90), Y
    CLC : ADC.w #$0010 : CMP.w #$0100
    SEP #$20
    BCC .on_screen_y
      LDA.b #$F0 : STA.b ($90), Y : STA.b $0E
    .on_screen_y
    PLX
    INY
    LDA.l .chr, X : STA.b ($90), Y
    INY
    LDA.l .properties, X : EOR.b $08 : STA.b ($90), Y
    PHY
    TYA : LSR #2 : TAY
    LDA.l .sizes, X : ORA.b $0F : STA.b ($92), Y
    PLY : INY
    PLX : DEX : BPL .nextTile
  PLX
  PLB
  CLC
  RTL

  ; Low-half Slot-3 4BPP layout ($C0..$DF, VRAM $5C00..$5DFF ONLY — leaves $E0..$FF
  ; 100% untouched for co-resident CrystalSwitch $1E, SpikeBlock $8A, and Room $123 Ravio $BB!):
  .start_index
    db $00, $03, $06, $09, $0C, $0F, $12, $15, $16, $17, $18, $19
  .nbr_of_tiles
    db 2, 2, 2, 2, 2, 2, 2, 0, 0, 0, 0, 0
  .x_offsets
    dw 0, 0, 8      ; Frame 0 (walk 0)
    dw 0, 0, 8      ; Frame 1 (walk 1)
    dw 0, 0, 8      ; Frame 2 (walk 2)
    dw 0, 0, 8      ; Frame 3 (walk 1)
    dw 0, 0, 8      ; Frame 4 (walk 0)
    dw 0, 0, 8      ; Frame 5 (walk 1 H-flip)
    dw 0, 0, 8      ; Frame 6 (walk 2 H-flip)
    dw 0            ; Frame 7 (stunned)
    dw 0            ; Frame 8 (spore L)
    dw 0            ; Frame 9 (spore M)
    dw 0            ; Frame 10 (spore S)
    dw 4            ; Frame 11 (spore dot)
  .y_offsets
    dw -8, 8, 8     ; Frame 0
    dw -8, 8, 8     ; Frame 1
    dw -8, 8, 8     ; Frame 2
    dw -8, 8, 8     ; Frame 3
    dw -8, 8, 8     ; Frame 4
    dw -8, 8, 8     ; Frame 5
    dw -8, 8, 8     ; Frame 6
    dw 0            ; Frame 7
    dw 0            ; Frame 8
    dw 0            ; Frame 9
    dw 0            ; Frame 10
    dw 4            ; Frame 11
  .chr
    db $C0, $C6, $C7 ; Frame 0 (Walk 0 cap + L/R feet)
    db $C2, $D6, $D7 ; Frame 1 (Walk 1 cap + L/R feet)
    db $C4, $CE, $CF ; Frame 2 (Walk 2 cap + L/R feet)
    db $C2, $D6, $D7 ; Frame 3 (Walk 1)
    db $C0, $C6, $C7 ; Frame 4 (Walk 0)
    db $C2, $D7, $D6 ; Frame 5 (Walk 1 H-flipped: R foot at x=0, L foot at x=8)
    db $C4, $CF, $CE ; Frame 6 (Walk 2 H-flipped: R foot at x=0, L foot at x=8)
    db $C8           ; Frame 7 (Stunned / Flipped)
    db $CA           ; Frame 8 (Spore Cloud L, H-flipped)
    db $CA           ; Frame 9 (Spore Cloud M)
    db $CC           ; Frame 10 (Spore Cloud S)
    db $DE           ; Frame 11 (Tiny Spore Projectile)
  ; 4BPP Universal LW SP4 ($39 normal, $79 H-flipped; 0 B custom CGRAM DMA)
  .properties
    db $39, $39, $39
    db $39, $39, $39
    db $39, $39, $39
    db $39, $39, $39
    db $39, $39, $39
    db $79, $79, $79
    db $79, $79, $79
    db $39
    db $79
    db $39
    db $39
    db $39
  .sizes
    db $02, $00, $00
    db $02, $00, $00
    db $02, $00, $00
    db $02, $00, $00
    db $02, $00, $00
    db $02, $00, $00
    db $02, $00, $00
    db $02
    db $02
    db $02
    db $02
    db $00
}

; Arms 4-stage 4BPP Slot-3 DMA (8 stages at the outdoor hut) on room/area entry or invalidation.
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
  CMP.b #$88 : BCC +
  CMP.b #$90 : BCC .abort_near
  CMP.b #$94 : BCS .abort_near
+
  ; Defer across vanilla Graphics_IncrementalVRAMUpload ($19 / $0412)
  LDA.b $19 : BNE .yield_near
  LDA.w $0412 : BEQ +
  CMP.b #$10 : BCC .yield_near
+
  LDA.l Puffstool_VramState : CMP.b #$90 : BCC .check_budget
  JML Syrup_UploadStir|$800000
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

  ; Stages 0..3 fill Puffstool tiles. Outdoor map $22 also uses stages 4..7.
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
  CMP.b #$84 : BCC +
  CMP.b #$88 : BCS .loaded
  ; Only the hut uses the high half of slot 3 for Syrup's cauldron.
  PHA : LDA.b $1B : BNE .ordinary
  LDA.b $8A : CMP.b #$22 : BNE .ordinary
  PLA : BRA +
.ordinary
  PLA
.loaded
    LDA.b #$01                             ; All stages for this area are resident.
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

; 1,024 bytes: Low-half 128x16 linear 4BPP sheet -> Slot 3 CHR $C0..$DF ($5C00..$5DFF ONLY)
; Only outdoor map $22 uses the next 1024 bytes for Syrup in $E0..$FF.
Puffstool_GfxStart:
  incbin "Data/graphics/enemies/puffstool_4bpp.4bpp":0..$400
Puffstool_GfxEnd:
  incbin "Data/graphics/syrup_hut/syrup.4bpp"

assert Puffstool_GfxEnd-Puffstool_GfxStart == $0400, "Puffstool low-half 4BPP GFX must be 1024 bytes"
assert (Puffstool_GfxStart>>16) == ((Puffstool_GfxEnd-1)>>16), "Puffstool GFX crossed bank"

Puffstool_BankEnd:
print "Puffstool Bank $6B end PC: ", pc, " (", dec(Puffstool_BankEnd-Puffstool_BankStart), " bytes)"
assert pc() <= $6BF000, "Puffstool exceeded Bank $6B slice ($6BE400..$6BEFFF before AbyssGbcSpr)"
pullpc
