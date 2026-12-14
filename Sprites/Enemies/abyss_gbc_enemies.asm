; ==============================================================================
; Sprites/Enemies/abyss_gbc_enemies.asm
; Lane 7 (abyss-gbc-enemies): Eon Abyss GBC Enemy Skins & Variant Behaviors
; ==============================================================================
; Literal 1:1 sprite extractions (zero procedural/invented pixels).
; Credits:
;   - gpYoshifan04: Chuchu (4 colors), Torch & Freeze Slug, River Zora (EoW),
;                   Poes (Abyss Poe, Sharp, Flat & Flame Orbs), Lizalfos,
;                   Deku Baba, Caromadillo
;   - Mister Mike:  They / Ghost
;   - Leinglo:      Eyegore, Blue Zazak, Hyrule Castle Statue Knight, Hyrule Guard
;
; Bank & Memory Contract:
;   - All data & code in Bank $70 ($708000..$70FFFF) and Bank $6F ($6F8000..$6FFFFF).
;   - ZERO bytes in Bank $2B/$2C/$69/$6B; Dungeons/abyss_gbc_sprites.asm untouched.
;   - WRAM strictly bounded in $7F5AA0..$7F5AA3 (Core/symbols.asm).
;   - Light World ($00) and Special Overworld ($80) are 100% untouched.
;   - All variant behaviors & skins gate strictly on WORLDFLAG ($7EF3CA) == #$40.
; ==============================================================================

!ABYSS_GBC_ENEMIES_REMAP       = 1
!ABYSS_GBC_ENEMIES_NMI_DEFINED = 1

!SPR_TORCH_FREEZE_SLUG = Sprite_TorchFreezeSlug  ; $47
!SPR_CAROMADILLO       = Sprite_Caromadillo      ; $49
!SPR_THEY_GHOST        = Sprite_TheyGhost        ; $4D

; ==============================================================================
; Sprite Property Registrations ($47, $49, $4D — strictly free IDs in $40..$4F)
; ==============================================================================

; --- $47: Torch Slug / Freeze Slug (+ Sub 2 Fire Trail, Sub 3 Ice Crystal) ---
!SPRID              = !SPR_TORCH_FREEZE_SLUG
!NbrTiles           = 02
!Harmless           = 00
!HVelocity          = 00
!Health             = 06
!Damage             = 02  ; class 2 = no contact damage; intent unconfirmed
!DeathAnimation     = 00
!ImperviousAll      = 00
!SmallShadow        = 00
!Shadow             = 00
!Palette            = 01
!Hitbox             = 00
!Persist            = 00
!Statis             = 00
!CollisionLayer     = 00
!CanFall            = 00
!DeflectArrow       = 00
!WaterSprite        = 00
!Blockable          = 00
!Prize              = 01
!Sound              = 00
!Interaction        = 00
!Statue             = 00
!DeflectProjectiles = 00
!ImperviousArrow    = 00
!ImpervSwordHammer  = 00
!Boss               = 00
%Set_Sprite_Properties(Sprite_TorchFreezeSlug_Prep, Sprite_TorchFreezeSlug_Long)

; --- $49: Caromadillo (Walk Patrol -> Curl Shell Dash -> Wall-Ricochet Boost) ---
!SPRID              = !SPR_CAROMADILLO
!NbrTiles           = 02
!Harmless           = 00
!HVelocity          = 00
!Health             = 08
!Damage             = 02  ; class 2 = no contact damage; intent unconfirmed
!DeathAnimation     = 00
!ImperviousAll      = 00
!SmallShadow        = 00
!Shadow             = 00
!Palette            = 01
!Hitbox             = 00
!Persist            = 00
!Statis             = 00
!CollisionLayer     = 00
!CanFall            = 00
!DeflectArrow       = 00
!WaterSprite        = 00
!Blockable          = 00
!Prize              = 02
!Sound              = 00
!Interaction        = 00
!Statue             = 00
!DeflectProjectiles = 00
!ImperviousArrow    = 00
!ImpervSwordHammer  = 00
!Boss               = 00
%Set_Sprite_Properties(Sprite_Caromadillo_Prep, Sprite_Caromadillo_Long)

; --- $4D: They / Ghost (Floating Spectral Chase -> Phase -> Ambush Drop) ---
!SPRID              = !SPR_THEY_GHOST
!NbrTiles           = 05  ; Head + Tail + Left Hand + Right Hand + Shadow
!Harmless           = 00
!HVelocity          = 00
!Health             = 08
!Damage             = 04
!DeathAnimation     = 00
!ImperviousAll      = 00
!SmallShadow        = 00
!Shadow             = 00
!Palette            = 02
!Hitbox             = 00
!Persist            = 00
!Statis             = 00
!CollisionLayer     = 00
!CanFall            = 00
!DeflectArrow       = 00
!WaterSprite        = 00
!Blockable          = 00
!Prize              = 02
!Sound              = 00
!Interaction        = 01  ; Spectral: glide cleanly across obstacles
!Statue             = 00
!DeflectProjectiles = 00
!ImperviousArrow    = 00
!ImpervSwordHammer  = 00
!Boss               = 00
%Set_Sprite_Properties(Sprite_TheyGhost_Prep, Sprite_TheyGhost_Long)

pushpc

; ==============================================================================
; Route Vanilla Abyss Global Enemies Through Bank $6F Hooks (0 B in LW/SW!)
; Preserves $0DB080..$0DB725 & Prep 100% identically to water_bug.asm.
; ==============================================================================
!SPRID = $51 : %Hook_Vanilla_Main(AbyssGbcEnm_Armos_Long)
!SPRID = $55 : %Hook_Vanilla_Main(AbyssGbcEnm_Zora_Long)
!SPRID = $56 : %Hook_Vanilla_Main(AbyssGbcEnm_Zora_Long)
!SPRID = $83 : %Hook_Vanilla_Main(AbyssGbcEnm_Eyegore_Long)
!SPRID = $84 : %Hook_Vanilla_Main(AbyssGbcEnm_Eyegore_Long)
!SPRID = $A5 : %Hook_Vanilla_Main(AbyssGbcEnm_Zazak_Long)
!SPRID = $A6 : %Hook_Vanilla_Main(AbyssGbcEnm_Zazak_Long)

; ==============================================================================
; Bank $70 (3BPP Sheets + Tables) & Bank $6F (4BPP DMA Kits) Generated Data
; ==============================================================================
incsrc "Data/graphics/editable/abyss_gbc_enemies/abyss_gbc_enemies_data.asm"

org $6F9800
assert AbyssGbcEnm_Bank6FDataEnd <= $6F9800, "Bank $6F 4BPP kit data overlapped $6F9800 code slice"
AbyssGbcEnm_CodeStart:

; ==============================================================================
; 1. Eon Abyss Global 3BPP Enemy Sheet Remapper (OW $40..$7F AND Indoors $1B!=0)
; ==============================================================================
; Entered via JML from Core/gfx_sheet_table.asm (GfxSheet_GetPtr_Spr / SprCA).
; Entry ABI: M=8, X=16, D=$0000; $00..$02 = default DP pointer, Y = rel sheet ID.
; Exit ABI : Returns $02 in A; PLD : REP #$10 : PLX : PLP : RTL.
; Preserves LW ($00) & SW ($80) 100%, AND delegates unmapped indoor sheets
; ($8F/$91/$92/$93/$98/$9A/$9F) cleanly to Oracle_AbyssGbc_SprTail!
; ==============================================================================
AbyssGbcEnm_SprTail:
{
  LDA.l $7EF3CA : CMP.b #$40 : BNE .fallback

  ; Compute global sheet ID = Y + $73 (!GfxSheet_SprOffset, only $80..$FF valid in table).
  TYA : CLC : ADC.b #$73
  BCC .no_wrap
    ; Clamped/wrapped beyond $FF -> cannot be in $83..$BC
    BRA .fallback
.no_wrap
  CMP.b #$80 : BCC .fallback

  REP #$20
  AND.w #$007F
  TAX
  SEP #$20
  LDA.l AbyssGbcEnm_SheetMap, X
  BEQ .fallback

  ; idx in 1..10 -> (idx - 1) * 3 byte index into AbyssGbcEnm_Ptrs
  REP #$20
  AND.w #$00FF
  DEC A
  STA.b $00
  ASL A
  CLC : ADC.b $00
  TAX
  SEP #$20

  LDA.l AbyssGbcEnm_Ptrs+0, X : STA.b $00
  LDA.l AbyssGbcEnm_Ptrs+1, X : STA.b $01
  LDA.l AbyssGbcEnm_Ptrs+2, X : STA.b $02

  LDA.b $02
  PLD : REP #$10 : PLX : PLP
  RTL

.fallback
  if !DISABLE_DUNGEON == 0
    JML Oracle_AbyssGbc_SprTail
  else
    LDA.b $02
    PLD : REP #$10 : PLX : PLP
    RTL
  endif
}

; ==============================================================================
; 2. Slot-1 Owner 7 NMI Arbiter Streamer ($5400-$57FF, 8 x 256B = 2,048 B)
; ==============================================================================
AbyssGbcEnm_GetAreaKey:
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

; Ensure Slot-1 owns AbyssVariants_Gfx4bpp for current area/room. Preserves X.
AbyssGbcEnm_VariantsEnsureVram:
{
  PHX : PHY
  JSR AbyssGbcEnm_GetAreaKey       ; A = area/room low, Y = $00 / $80|hi
  REP #$30
  AND.w #$00FF
  STA.b $00
  TYA : AND.w #$00FF : XBA : ORA.b $00 : TAX ; X = (ind<<8)|area
  LDY.w #$0000                     ; substate = 0
  SEP #$20
  LDA.b #!Slot1Owner_AbyssGbcEnm
  JSL Slot1_Acquire|$800000
  BCC .already_live
    SEP #$30
    JSR AbyssGbcEnm_GetAreaKey
    STA.l AbyssGbcEnm_VariantsArea
    TYA : STA.l AbyssGbcEnm_VariantsInd
    LDA.b #$80 : STA.l AbyssGbcEnm_VariantsVramState
    BRA .done
.already_live
  SEP #$30
.done
  PLY : PLX
  RTS
}

; Arbiter-invoked 1-stage (256 B) VRAM uploader for Owner 7.
; Entry: M=8, X=16, DBR=$00.
; Exit : A = updated AbyssGbcEnm_VariantsVramState (M=8, X=16, DBR=$00).
AbyssGbcEnm_ArbiterStage:
{
  REP #$30
  PHX : PHY
  SEP #$20

  LDA.l AbyssGbcEnm_VariantsVramState : AND.b #$07
  PHA
  REP #$20
  AND.w #$0007
  PHA
  ASL A : TAX
  PLA : XBA : CLC : ADC.w #AbyssVariants_Gfx4bpp : TAY
  LDA.l .stage_vram, X
  STA.w $2116
  STY.w $4302
  LDA.w #$0100 : STA.w $4305
  SEP #$20
  LDA.b #AbyssVariants_Gfx4bpp>>16 : STA.w $4304
  LDA.b #$01 : STA.w $420B

  PLA
  CMP.b #$07 : BEQ .mark_live
    ORA.b #$80 : INC A : STA.l AbyssGbcEnm_VariantsVramState
    BRA .restore
.mark_live
  LDA.b #$01 : STA.l AbyssGbcEnm_VariantsVramState

.restore
if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
endif
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  REP #$30
  PLY : PLX
  SEP #$20
  LDA.l AbyssGbcEnm_VariantsVramState
  RTL

.stage_vram
  dw $5400, $5480, $5500, $5580, $5600, $5680, $5700, $5780
}

; ==============================================================================
; 3. Common Bank $6F OAM & Physics Helpers (DBR = $00 expected!)
; ==============================================================================
; Emit 1 OAM entry from caller's DP:
;   $00/$01 = 16-bit screen X (from Sprite_PrepOamCoord)
;   $02/$03 = 16-bit screen Y
;   $0A     = OAM CHR byte
;   $0B     = OAM Prop byte (already flash-EOR'd)
;   $0C     = OAM dx signed 8-bit
;   $0D     = OAM dy signed 8-bit
;   $0E     = OAM size ($00 = 8x8, $02 = 16x16)
;   Y       = byte offset into ($90) (advanced by +4)
AbyssGbcEnm_EmitOam:
{
  LDA.b $0C : REP #$20 : AND.w #$00FF
  BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $00
  SEP #$20
  STA.b ($90), Y
  XBA : AND.b #$01 : STA.b $0F
  INY

  LDA.b $0D : REP #$20 : AND.w #$00FF
  BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $02
  PHA
  CLC : ADC.w #$0010 : CMP.w #$0100
  PLA
  SEP #$20
  BCC .y_ok
    LDA.b #$F0
.y_ok
  STA.b ($90), Y
  INY

  LDA.b $0A : STA.b ($90), Y : INY
  LDA.b $0B : STA.b ($90), Y

  PHY
  TYA : LSR #2 : TAY
  LDA.b $0F : AND.b #$01 : ORA.b $0E : STA.b ($92), Y
  PLY
  INY
  RTS
}

; Compute flash EOR mask into A (`SprFlash, X` << 1 & $0E). Preserves X, Y.
AbyssGbcEnm_GetFlashMask:
{
  LDA.w SprState, X : CMP.b #$06 : BEQ .dying
    LDA.w SprFlash, X : ASL A : AND.b #$0E : RTS
.dying
  LDA.w SprFlash, X : AND.b #$0E
  RTS
}

; Set X/Y speeds in $0D40/$0D50 from 4-way facing dir `Y` (0=R,1=L,2=D,3=U) & `A`=speed.
AbyssGbcEnm_SetCardinalSpeed:
{
  CPY.b #$00 : BNE .not_r
    STA.w SprXSpeed, X
    STZ.w SprYSpeed, X
    RTS
.not_r
  CPY.b #$01 : BNE .not_l
    EOR.b #$FF : INC A : STA.w SprXSpeed, X
    STZ.w SprYSpeed, X
    RTS
.not_l
  CPY.b #$02 : BNE .up
    STZ.w SprXSpeed, X
    STA.w SprYSpeed, X
    RTS
.up
  STZ.w SprXSpeed, X
  EOR.b #$FF : INC A : STA.w SprYSpeed, X
  RTS
}

; Copy world coords + floor from parent slot X to child slot Y.
AbyssGbcEnm_CopyCoordsToChild:
{
  LDA.w SprX, X     : STA.w SprX, Y
  LDA.w SprXH, X    : STA.w SprXH, Y
  LDA.w SprY, X     : STA.w SprY, Y
  LDA.w SprYH, X    : STA.w SprYH, Y
  LDA.w SprFloor, X : STA.w SprFloor, Y
  RTS
}

; Steer cardinal facing (SprMiscA 0=R,1=L,2=D,3=U) toward Link ($22/$20) & store facing.
; Loads the sprite's world coords into $00/$02 itself: after a draw they hold
; screen coords, which made the slug always turn right.
AbyssGbcEnm_FaceLinkCardinal:
{
  JSR AbyssGbcEnm_LoadCoordsDP
  REP #$20
  LDA.b $22 : SEC : SBC.b $00 : BPL + : EOR.w #$FFFF : INC A : + : STA.b $04
  LDA.b $20 : SEC : SBC.b $02 : BPL + : EOR.w #$FFFF : INC A : + : STA.b $06
  CMP.b $04 : BCS .vert
  LDA.b $22 : CMP.b $00 : SEP #$20 : BCC .left
    LDA.b #$00 : BRA .set
.left
    LDA.b #$01 : BRA .set
.vert
  LDA.b $20 : CMP.b $02 : SEP #$20 : BCC .up
    LDA.b #$02 : BRA .set
.up
    LDA.b #$03
.set
  STA.w SprMiscA, X
  RTS
}

; Helper: load SprWorld coords into DP $00/$02 (16-bit) safely.
AbyssGbcEnm_LoadCoordsDP:
{
  LDA.w SprX, X  : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X  : STA.b $02
  LDA.w SprYH, X : STA.b $03
  RTS
}

; Check Manhattan distance |Link - Spr| <= A (8-bit threshold < 128). Sets C if inside.
AbyssGbcEnm_IsNearLink:
{
  STA.b $08
  JSR AbyssGbcEnm_LoadCoordsDP
  REP #$20
  LDA.b $22 : SEC : SBC.b $00 : BPL + : EOR.w #$FFFF : INC A : + : STA.b $04
  LDA.b $20 : SEC : SBC.b $02 : BPL + : EOR.w #$FFFF : INC A : + : CLC : ADC.b $04 : STA.b $04
  LDA.b $08 : AND.w #$00FF
  CMP.b $04   ; C=1 when threshold >= distance (i.e. inside!)
  SEP #$20
  RTS
}

; ==============================================================================
; 4. Existing Enemy Abyss Skin Hooks ($7EF3CA == #$40 ONLY)
; ==============================================================================

; --- $51 Armos Statue Knight (uses DW SP2 $05 Stone Silver/Cyan) ---
AbyssGbcEnm_Armos_Long:
{
  LDA.l $7EF3CA : CMP.b #$40 : BNE .vanilla
    LDA.w SprProps, X : AND.b #$F1 : ORA.b #$04 : STA.w SprProps, X
.vanilla
  JML $05B5C3
}

; --- $55/$56 EoW River Zora (uses DW SP2 $05 Blue EoW Zora) ---
AbyssGbcEnm_Zora_Long:
{
  LDA.l $7EF3CA : CMP.b #$40 : BNE .vanilla
  ; $55 with $0E90 != 0 is a Sprite_SpawnFireball fireball, not a Zora: keep its colour.
  LDA.w SprType, X : CMP.b #$55 : BNE .recolor
  LDA.w $0E90, X : BNE .vanilla
.recolor
    LDA.w SprProps, X : AND.b #$F1 : ORA.b #$04 : STA.w SprProps, X
.vanilla
  JML $05B5C3
}

; --- $1D Darknut Abyss Knight (uses DW SP1 $02 Crimson/Gold) ---
; Entry: M=8, X=8, A = .properties, X byte. Preserves X, Y.
AbyssGbcEnm_Darknut_FixProp:
{
  PHA
  LDA.l $7EF3CA : CMP.b #$40 : BNE .ret
    PLA
    AND.b #$F1 : ORA.b #$02
    RTL
.ret
  PLA
  RTL
}

; --- $1D Darknut body on the GBC knight sheet $8E ---
; The Abyss sheet holds $E0/$E2 back, $E4 side, $E6 front and $E8 side with the
; sword out, all facing right and self-contained, so the Light World layout
; (separate $E8/$EF/$FF sword tiles) cannot be reused.
; Entry: M=8, X=8, A = Darknut frame (0-1 up, 2-3 down, 4-5 left, 6-7 right),
;        $00/$02 = Sprite_PrepOamCoord, $08 = flash/palette EOR, DBR = WRAM mirror.
; Writes one 16x16 OAM entry at ($90)/($92) slot 0. Preserves X.
AbyssGbcEnm_Darknut_DrawBody:
{
  PHX
  AND.b #$07 : TAX
  LDA.l .chr, X : STA.b $0A
  LDA.l .prop, X : EOR.b $08 : STA.b $0B
  STZ.b $0C : STZ.b $0D
  LDA.b #$02 : STA.b $0E
  LDY.b #$00
  JSR AbyssGbcEnm_EmitOam
  PLX
  RTL

  ; Up: two back frames. Down: front, mirrored to step. Side art faces right,
  ; so left is mirrored; the step frame shows the sword thrust.
.chr
  db $E0, $E2, $E6, $E6, $E4, $E8, $E4, $E8
.prop
  db $39, $39, $39, $79, $79, $79, $39, $39
}

; --- $BC / $41-$4B Abyss Guard Skin Helpers ---
; Entry: M=8, X=8, A = Guard .tier_pal byte. Returns adjusted A.
AbyssGbcEnm_Guard_TierPal:
{
  CMP.b #$0A : BNE .keep
  PHA
  LDA.l $7EF3CA : CMP.b #$40 : BNE .restore
    PLA
    LDA.b #$02  ; Abyss Tier 3 Crimson/Gold uses DW SP1 ($02), zero SP5 CGRAM edit!
    RTL
.restore
  PLA
.keep
  RTL
}

; --- $83 / $84 GBC Eyegore Draw Override (Sheet $A1 cols 5..7) ---
AbyssGbcEnm_Eyegore_Long:
{
  LDA.l $7EF3CA : CMP.b #$40 : BNE .vanilla
  ; $0DA0 != 0 is a Mimic (same IDs): its art is not on the GBC Eyegore sheet.
  LDA.w $0DA0, X : BEQ .abyss
.vanilla
    JML $1E8B11
.abyss
  ; Set true Abyss palette BEFORE vanilla routine ($83=SP4 Green $09, $84=SP3 Red $07)
  LDA.w SprType, X : CMP.b #$84 : BEQ .red_pal
    LDA.w SprProps, X : AND.b #$F1 : ORA.b #$08 : STA.w SprProps, X
    BRA .run_vanilla
.red_pal
  LDA.w SprProps, X : AND.b #$F1 : ORA.b #$06 : STA.w SprProps, X
.run_vanilla
  JSL $1E8B11

  ; Post-patch the body while active ($09) and while vanilla still draws it
  ; under the death poof ($06): ($90) already points past the poof slots.
  LDA.w SprState, X : CMP.b #$09 : BEQ .patch
  CMP.b #$06 : BNE .done
.patch
  PHB : PEA.w $0000 : PLB : PLB
  JSL Sprite_PrepOamCoord : BCS .out_pop

  ; Sheet $A1: $8C/$8E front, $8A/$AA side (faces right), $AC/$AE back; no
  ; closed-eye frame, so dormant/waking stays on the front view. Vanilla keeps
  ; facing in $0DE0 (0=R,1=L,2=D,3=U) and steps with $0E80.
  LDA.w SprAction, X : CMP.b #$02 : BEQ .chase
    LDA.b #$8C : BRA .got_tile
.chase
  LDA.w $0DE0, X : AND.b #$03 : ASL A : STA.b $0A
  LDA.w $0E80, X : AND.b #$04 : LSR #2 : ORA.b $0A
  PHX
  TAX
  LDA.l .eye_frames, X
  PLX
.got_tile
  STA.b $0A

  JSR AbyssGbcEnm_GetFlashMask : STA.b $07
  LDA.w SprType, X : CMP.b #$84 : BEQ .p_red
    LDA.b #$08 : BRA .got_pal
.p_red
  LDA.b #$06
.got_pal
  ORA.b #$21 : EOR.b $07 : STA.b $0B
  LDA.w SprAction, X : CMP.b #$02 : BNE .no_flip
  LDA.w $0DE0, X : AND.b #$03 : CMP.b #$01 : BNE .no_flip
    LDA.b $0B : ORA.b #$40 : STA.b $0B
.no_flip
  STZ.b $0C : STZ.b $0D
  LDA.b #$02 : STA.b $0E
  LDY.b #$00
  JSR AbyssGbcEnm_EmitOam

  ; Hide extra vanilla mirror slots 1..3 off-screen ($F0) cleanly
  LDA.b #$F0
  LDY.b #$05 : STA.b ($90), Y
  LDY.b #$09 : STA.b ($90), Y
  LDY.b #$0D : STA.b ($90), Y
.out_pop
  PLB
.done
  RTL

.eye_frames ; (facing * 2) + step
  db $8A, $AA ; right
  db $8A, $AA ; left (mirrored)
  db $8C, $8E ; down
  db $AC, $AE ; up
}

; --- $A5 / $A6 GBC Zazak ($A5 SP2) & Lizalfos ($A6 SP4) Draw Override (Sheet $9B) ---
AbyssGbcEnm_Zazak_Long:
{
  LDA.l $7EF3CA : CMP.b #$40 : BNE .vanilla
  ; $0DA0 != 0 is the 2-slot fire phlegm spawned as $A5: leave it vanilla.
  LDA.w $0DA0, X : BEQ .abyss
.vanilla
    JML $1E8B11
.abyss
  LDA.w SprType, X : CMP.b #$A6 : BEQ .liz_pal
    LDA.w SprProps, X : AND.b #$F1 : ORA.b #$04 : STA.w SprProps, X  ; $A5 Zazak SP2 Blue
    BRA .run_vanilla
.liz_pal
  LDA.w SprProps, X : AND.b #$F1 : ORA.b #$08 : STA.w SprProps, X  ; $A6 Lizalfos SP4 Green
.run_vanilla
  JSL $1E8B11

  ; Post-patch while active ($09) and under the death poof ($06).
  LDA.w SprState, X : CMP.b #$09 : BEQ .patch
  CMP.b #$06 : BNE .done
.patch
  PHB : PEA.w $0000 : PLB : PLB
  JSL Sprite_PrepOamCoord : BCS .out_pop

  ; Vanilla facing $0DE0: 0=R, 1=L, 2=D, 3=U (Sixteen_X/Y). Side art on
  ; sheet $9B faces left, so right is mirrored. Step = $0E80 bit 0.
  JSR AbyssGbcEnm_GetFlashMask : STA.b $07
  LDA.w $0DE0, X : AND.b #$03 : ASL A : STA.b $0A
  LDA.w $0E80, X : AND.b #$01 : ORA.b $0A : TAY
  LDA.w SprType, X : CMP.b #$A6 : BEQ .is_liz
    ; $A5 Blue Zazak: row 1 ($A0 front, $A2 back, $A4 side)
    LDA.b #$04 : ORA.b #$21 : EOR.b $07 : STA.b $0B
    PHX : TYX
    LDA.l .zaz_tile, X
    PLX
    BRA .apply_flip

.is_liz
    ; $A6 GBC Lizalfos: row 0 ($80 front, $82 back, $84/$86 side, $88 spear)
    LDA.b #$08 : ORA.b #$21 : EOR.b $07 : STA.b $0B
    LDA.w SprAction, X : CMP.b #$02 : BEQ .liz_spear ; vanilla shoot state
    PHX : TYX
    LDA.l .liz_tile, X
    PLX
    BRA .apply_flip
.liz_spear
    LDA.b #$88

.apply_flip
  STA.b $0A
  LDA.w $0DE0, X : AND.b #$03 : BNE .emit_tile
    LDA.b $0B : ORA.b #$40 : STA.b $0B  ; mirror for right
.emit_tile
  STZ.b $0C : STZ.b $0D
  LDA.b #$02 : STA.b $0E
  LDY.b #$00
  JSR AbyssGbcEnm_EmitOam

  ; Hide extra vanilla half tiles (slots 1..2)
  LDA.b #$F0
  LDY.b #$05 : STA.b ($90), Y
  LDY.b #$09 : STA.b ($90), Y
.out_pop
  PLB
.done
  RTL

; (facing * 2) + step: right, left, down, up
.liz_tile
  db $84, $86, $84, $86, $80, $80, $82, $82
.zaz_tile
  db $A4, $A4, $A4, $A4, $A0, $A0, $A2, $A2
}

; --- $86 Deku Baba Abyss Palette Split + 4-Stage NMI Loader ---
; Entry: M=8, X=8, DBR=$32 (bank $32). Fixes $04 (Bush SP4) and $05 (Head SP2).
AbyssGbcEnm_DekuBaba_FixPals:
{
  LDA.l $7EF3CA : CMP.b #$40 : BNE .done
    ; Bush/Stem SP4 ($29) + Flash
    LDA.w SprFlash, X : ASL A : EOR.b #$08 : AND.b #$0E : ORA.b #$21 : STA.b $04
    ; Head SP2 ($25) + Flash (+ $40 H-flip if facing Left SprMiscA==2)
    LDA.w SprFlash, X : ASL A : EOR.b #$04 : AND.b #$0E : ORA.b #$21
    LDY.w SprMiscA, X : CPY.b #$02 : BNE +
      ORA.b #$40
+   STA.b $05
.done
  RTL
}

; Entered from DekuBaba_NmiUpload (.mod_ok, post-budget-check) when $7EF3CA == #$40.
; Stack has P, A (pushed by PHP : PHA in DekuBaba_NmiUpload); M=8, X=16, DBR=$00.
AbyssGbcEnm_DekuBaba_Nmi:
{
  PHX : PHY
  LDA.b #AbyssDekuBaba_Gfx4bpp>>16 : STA.w $4304

  LDA.l DekuBaba_VramState
  CMP.b #$81 : BEQ .st2
  CMP.b #$82 : BEQ .st3
  CMP.b #$83 : BNE + : JMP .st4 : +

  ; Stage 1 ($80 -> $81): Bush ($84) + Bud ($86)
  LDX.w #$5840 : LDY.w #AbyssDekuBaba_Gfx4bpp+$0000 : JSR .dma_row
  LDX.w #$5940 : LDY.w #AbyssDekuBaba_Gfx4bpp+$0040 : JSR .dma_row
  LDX.w #$5860 : LDY.w #AbyssDekuBaba_Gfx4bpp+$0080 : JSR .dma_row
  LDX.w #$5960 : LDY.w #AbyssDekuBaba_Gfx4bpp+$00C0 : JSR .dma_row
  LDA.b #$81 : STA.l DekuBaba_VramState
  JMP .finish

.st2
  LDX.w #$5880 : LDY.w #AbyssDekuBaba_Gfx4bpp+$0100 : JSR .dma_row
  LDX.w #$5980 : LDY.w #AbyssDekuBaba_Gfx4bpp+$0140 : JSR .dma_row
  LDX.w #$58A0 : LDY.w #AbyssDekuBaba_Gfx4bpp+$0180 : JSR .dma_row
  LDX.w #$59A0 : LDY.w #AbyssDekuBaba_Gfx4bpp+$01C0 : JSR .dma_row
  LDA.b #$82 : STA.l DekuBaba_VramState
  BRA .finish

.st3
  LDX.w #$58C0 : LDY.w #AbyssDekuBaba_Gfx4bpp+$0200 : JSR .dma_row
  LDX.w #$59C0 : LDY.w #AbyssDekuBaba_Gfx4bpp+$0240 : JSR .dma_row
  LDX.w #$58E0 : LDY.w #AbyssDekuBaba_Gfx4bpp+$0280 : JSR .dma_row
  LDX.w #$59E0 : LDY.w #AbyssDekuBaba_Gfx4bpp+$02C0 : JSR .dma_row
  LDA.b #$83 : STA.l DekuBaba_VramState
  BRA .finish

.st4
  LDX.w #$5AA0 : LDY.w #AbyssDekuBaba_Gfx4bpp+$0300 : JSR .dma_row
  LDX.w #$5BA0 : LDY.w #AbyssDekuBaba_Gfx4bpp+$0340 : JSR .dma_row
  LDX.w #$5AC0 : LDY.w #AbyssDekuBaba_Gfx4bpp+$0380 : JSR .dma_row
  LDX.w #$5BC0 : LDY.w #AbyssDekuBaba_Gfx4bpp+$03C0 : JSR .dma_row
  LDA.b #$01 : STA.l DekuBaba_VramState

.finish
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
elseif defined("NMI_ARBITER_WRAM_DEFINED")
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

; --- $05 Helmet Chuchu 4-Color Helmetless GBC Hook (Green/Red/Blue/Orange in Abyss) ---
; Prep: strictly in Eon Abyss ($7EF3CA == #$40), forces plain helmetless LA/GBC
; Chuchu (Action 1 = GreenChuchu_NoHelmet, frames 0-1, SprMiscD=1 so no detached
; helmet/mask child spawns) and assigns SprMiscE, X = color tint 0..3.
AbyssGbcEnm_Chuchu_InitColor:
{
  LDA.l $7EF3CA : CMP.b #$40 : BNE .ret
    LDA.b #$01 : STA.w SprAction, X : STA.w SprMiscD, X
    STZ.w SprFrame, X
    LDA.w SprSubtype, X : AND.b #$03 : BNE .use_sub
      JSL GetRandomInt : AND.b #$03
.use_sub
    STA.w SprMiscE, X
.ret
  RTL
}

; Post-draw: scans every OAM slot emitted by Sprite_HelmetChuchu_Draw ($0..2),
; remapping Chuchu body ($24/$26 -> $26/$06 + DW SP4/SP1/SP2/SP3 cleanly), hiding
; tall bounce tail ($16), and defensively hiding Helmet ($08) / Mask ($04) if an
; Abyss $05 sprite ever renders Action 0/2. Handles backwards draw order cleanly!
AbyssGbcEnm_Chuchu_PostDraw:
{
  LDA.l $7EF3CA : CMP.b #$40 : BEQ + : RTL : +
  LDA.w SprState, X : CMP.b #$09 : BEQ +             ; alive
    CMP.b #$06 : BEQ + : RTL : +                      ; dying: body still drawn while TimerA >= $0A
  LDA.w SprAction, X : CMP.b #$04 : BCC + : RTL : +  ; 4/5 = loose Helmet/Mask subtype

  JSR AbyssGbcEnm_GetFlashMask : STA.b $07
  LDA.w SprMiscE, X : AND.b #$03
  PHX
  TAX
  LDA.l .pal_bits, X : ORA.b #$21 : EOR.b $07 : STA.b $06 ; Body prop ($29/$23/$25/$27)
  LDA.l .bounce_tile, X : STA.b $05                       ; $26 (G/B) or $06 (R/O)
  PLX

  LDA.w SprGfx, X : CLC : ADC.w SprFrame, X
  CMP.b #$0A : BCC + : LDA.b #$00 : +
  PHX
  TAX
  LDA.l .frame_slots, X : STA.b $08                       ; exact owned OAM slot count (1..3)
  PLX

  LDY.b #$00
.slot_loop
  PHY
  INY : INY                                               ; Y = OAM+2 (CHR)
  LDA.b ($90), Y : SEC : SBC.b $09                     ; strip slot-aware CHR offset ($00/$40/$80) set by the draw
  CMP.b #$24 : BEQ .body_attr
  CMP.b #$26 : BNE .chk_extra
    LDA.b $05 : CLC : ADC.b $09 : STA.b ($90), Y
.body_attr
    INY                                                   ; Y = OAM+3 (Attr)
    LDA.b $06 : STA.b ($90), Y
    BRA .slot_next
.chk_extra
  CMP.b #$16 : BEQ .hide_tile                             ; hide tall bounce tail
  CMP.b #$04 : BEQ .hide_tile                             ; defensively hide Mask
  CMP.b #$08 : BNE .slot_next                             ; defensively hide Helmet
.hide_tile
    DEY                                                   ; Y = OAM+1 (Screen Y)
    LDA.b #$F0 : STA.b ($90), Y
.slot_next
  PLY
  INY : INY : INY : INY
  DEC.b $08 : BNE .slot_loop
  RTL

.pal_bits
  db $08, $02, $04, $06   ; 0=Green(SP4), 1=Red(SP1), 2=Blue(SP2), 3=Orange(SP3)
.bounce_tile
  db $26, $06, $26, $06   ; $26=Green/Blue GBC Chuchu, $06=Red/Orange GBC Chuchu
.frame_slots
  db 2, 1, 3, 2, 2, 2, 2, 1, 1, 1 ; matches Sprite_HelmetChuchu_Draw .nbr_of_tiles + 1
}

; ==============================================================================
; 5. $B4 Night Poe + Sharp & Flat Poe Composers + Colored Flame Orbs (Abyss)
; ==============================================================================
; Subtypes when $7EF3CA == #$40:
;   0/1: Abyss Poe ($EC Blue SP2 + $E4 Lantern SP1), occasionally lobs Blue Orb (sub 4)
;   2:   Sharp ($E8 Crimson SP1 + $E5 Conducting Baton SP1), fires Crimson Orb (sub 5)
;   3:   Flat ($EA Emerald SP4 + $E5 Conducting Baton SP4), fires Emerald Orb (sub 6)
;   4/5/6: Flame Orb Projectile (Blue SP2 / Crimson SP1 / Emerald SP4; $E6/$EE pulse)
; ==============================================================================
AbyssGbcEnm_NightPoe_PrepLong:
{
  PHB : PEA.w $0000 : PLB : PLB
  LDA.w SprSubtype, X : STA.w SprMiscE, X
  CMP.b #$04 : BCS .prep_orb
  CMP.b #$02 : BCS .prep_composer

  ; --- Subtype 0/1: Abyss Blue Poe ---
  LDA.b #$06 : STA.w SprHealth, X
  LDA.b #$04 : STA.w SprProps, X
  LDA.b #$60 : STA.w SprTimerB, X  ; Blue orb cadence
  BRA .arm_vram

.prep_composer
  ; --- Subtype 2 (Sharp) / Subtype 3 (Flat) ---
  LDA.b #$0C : STA.w SprHealth, X
  LDA.b #$04 : STA.w SprBump, X
  LDA.b #$50 : STA.w SprTimerB, X
  BRA .arm_vram

.prep_orb
  ; --- Subtype 4/5/6: Poe Flame Orb Projectile ---
  LDA.b #$02 : STA.w SprNbrOAM, X  ; 3 OAM slots; no bit 7 so the orb can burn Link
  STZ.w SprHitbox, X
  STZ.w SprHealth, X
  LDA.b #$40 : STA.w $0E60, X      ; Impervious to sword/arrows
  LDA.b #$01 : STA.w SprBump, X    ; Bump class 1 ($06F427): half-heart fire damage on all mails
  LDA.b #$04 : STA.w SprDefl, X
  LDA.b #$FF : STA.w SprBulletproof, X
  LDA.b #$8C : STA.w SprTimerA, X  ; ~140 frames lifetime

.arm_vram
  JSR AbyssGbcEnm_PoeEnsureVram
  PLB
  RTL
}

AbyssGbcEnm_PoeEnsureVram:
{
  JSR AbyssGbcEnm_GetAreaKey
  PHA
  LDA.l NightPoe_VramState : BEQ .need
  PLA
  CMP.l NightPoe_LastArea : BNE .need2
  TYA : CMP.l NightPoe_LastInd : BNE .need2
  RTS
.need
  PLA
  BRA .store
.need2
  JSR AbyssGbcEnm_GetAreaKey                         ; A was clobbered by the TYA compare
.store
  STA.l NightPoe_LastArea
  TYA : STA.l NightPoe_LastInd
  LDA.b #$80 : STA.l NightPoe_VramState
  RTS
}

AbyssGbcEnm_NightPoe_Long:
{
  PHB : PEA.w $0000 : PLB : PLB
  LDA.w SprState, X : CMP.b #$06 : BEQ .dying
    JSR AbyssGbcEnm_PoeDraw
.dying
  JSL Sprite_CheckActive : BCC .ret
    JSR AbyssGbcEnm_PoeMain
.ret
  PLB
  RTL
}

AbyssGbcEnm_PoeMain:
{
  JSR AbyssGbcEnm_PoeEnsureVram
  INC.w SprMiscC, X

  LDA.w SprSubtype, X : CMP.b #$04 : BCC .poe_ai
    ; --- Subtype 4/5/6: Animated Flame Orb ---
    JSL Sprite_MoveLong
    JSL Sprite_CheckDamageToPlayer
    LDA.w SprTimerA, X : BNE .orb_alive
      STZ.w SprState, X
.orb_alive
    RTS

.poe_ai
  ; Ethereal phase-shift (SprAction == 1)
  LDA.w SprAction, X : BEQ .pursuit
    JSL Sprite_MoveLong
if defined("LENS_TRUESIGHT_API")
    JSL Lens_IsSpriteRevealed : BCC +
      STZ.w SprAction, X : STZ.w SprTimerA, X : RTS
+
endif
    LDA.w SprTimerA, X : BNE .done
      STZ.w SprAction, X
    RTS

.pursuit
  ; Gentle floaty steer toward Link every 2 frames
  LDA.w SprMiscC, X : AND.b #$01 : BNE .move
    JSR AbyssGbcEnm_PoeSteer
.move
  JSL Sprite_MoveLong
  JSL Sprite_CheckDamageFromPlayer
  LDA.w SprRecoil, X : BEQ .chk_dmg
    LDA.b #$01 : STA.w SprAction, X
    LDA.b #$1C : STA.w SprTimerA, X
    LDA.w SprXSpeed, X : EOR.b #$FF : INC A : STA.w SprXSpeed, X
    RTS
.chk_dmg
  JSL Sprite_CheckDamageToPlayer

  ; Conduct / fire orb when SprTimerB reaches 0
  LDA.w SprTimerB, X : BNE .done
    JSR AbyssGbcEnm_PoeFireOrb
    LDA.w SprSubtype, X : CMP.b #$02 : BCS .fast_cd
      LDA.b #$96 : BRA .set_cd
.fast_cd
    LDA.b #$64
.set_cd
    STA.w SprTimerB, X
.done
  RTS
}

AbyssGbcEnm_PoeSteer:
{
  JSR AbyssGbcEnm_LoadCoordsDP
  REP #$20
  LDA.b $22 : SEC : SBC.b $00
  SEP #$20
  BEQ .do_y
  BMI .go_l
    LDA.b #$01 : STA.w SprMiscA, X
    LDA.w SprXSpeed, X : BMI + : CMP.b #$12 : BCS .do_y
+   INC A : STA.w SprXSpeed, X : BRA .do_y
.go_l
  STZ.w SprMiscA, X
  LDA.w SprXSpeed, X : BPL + : CMP.b #$EE : BCC .do_y
+ DEC A : STA.w SprXSpeed, X
.do_y
  REP #$20
  LDA.b $20 : SEC : SBC.w #$0006 : SEC : SBC.b $02
  SEP #$20
  BEQ .done
  BMI .go_u
    LDA.w SprYSpeed, X : BMI + : CMP.b #$12 : BCS .done
+   INC A : STA.w SprYSpeed, X : RTS
.go_u
  LDA.w SprYSpeed, X : BPL + : CMP.b #$EE : BCC .done
+ DEC A : STA.w SprYSpeed, X
.done
  RTS
}

AbyssGbcEnm_PoeFireOrb:
{
  ; Cap active flame orbs cleanly so rooms never saturate OAM
  LDA.b #Sprite_NightPoe
  JSL Sprite_SpawnDynamically : BMI .no_slot
  JSR AbyssGbcEnm_CopyCoordsToChild

  ; Map Poe subtype (0/1->4 Blue, 2->5 Crimson, 3->6 Emerald)
  LDA.w SprSubtype, X
  CMP.b #$02 : BEQ .sub_crimson
  CMP.b #$03 : BEQ .sub_emerald
    LDA.b #$04 : BRA .got_sub
.sub_crimson
  LDA.b #$05 : BRA .got_sub
.sub_emerald
  LDA.b #$06
.got_sub
  STA.w SprSubtype, Y
  PHX
  TYX
  JSL AbyssGbcEnm_NightPoe_PrepLong
  LDA.b #$16
  JSL Sprite_ApplySpeedTowardsPlayer
  LDA.b #$19 : JSL Sound_SetSfx3PanLong ; SFX3.$19 Fireball / magic shot
  PLX
.no_slot
  RTS
}

AbyssGbcEnm_PoeDraw:
{
  LDA.l NightPoe_VramState : CMP.b #$01 : BNE .skip
  JSL Sprite_PrepOamCoord : BCC .on_screen
.skip
  RTS

.on_screen
  ; Phased flicker (Action 1) or dying orb blink
  LDA.w SprAction, X : BEQ .check_orb_blink
  LDA.b $1A : AND.b #$02 : BNE .skip
.check_orb_blink
  LDA.w SprSubtype, X : CMP.b #$04 : BCC .draw_poe
  LDA.w SprTimerA, X : CMP.b #$18 : BCS .draw_orb
  LDA.b $1A : AND.b #$02 : BNE .skip

.draw_orb
  JSL Sprite_OAM_AllocateDeferToPlayer
  JSR AbyssGbcEnm_LoadCoordsDP
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $02 : SEC : SBC.b $E8 : STA.b $02
  SEP #$20

  LDA.w SprSubtype, X : SEC : SBC.b #$04 : AND.b #$03
  PHX : TAX
  LDA.l .orb_pal, X
  PLX
  ORA.b #$21 : STA.b $0B
  LDA.b $1A : AND.b #$04 : BEQ .med_orb
    LDA.b #$E6 : BRA .emit_orb
.med_orb
  LDA.b #$EE
.emit_orb
  STA.b $0A
  STZ.b $0C : STZ.b $0D
  LDA.b #$02 : STA.b $0E
  LDY.b #$00
  JMP AbyssGbcEnm_EmitOam

.draw_poe
  JSL Sprite_OAM_AllocateDeferToPlayer
  JSR AbyssGbcEnm_LoadCoordsDP
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $02 : SEC : SBC.b $E8 : STA.b $02
  SEP #$20

  ; Smooth vertical float bob (+/-2px)
  LDA.w SprMiscC, X : LSR #3 : AND.b #$03
  PHX : TAX
  LDA.l .bob_y, X
  PLX
  REP #$20 : AND.w #$00FF
  BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $02 : STA.b $02
  SEP #$20

  JSR AbyssGbcEnm_GetFlashMask : STA.b $07
  LDA.w SprSubtype, X : CMP.b #$02 : BEQ .s_sharp
  CMP.b #$03 : BEQ .s_flat

  ; Abyss Poe: Body $EC SP2 ($25), Lantern $E4/$F4 SP1 ($23)
  LDA.b #$EC : STA.b $0A
  LDA.b #$25 : EOR.b $07 : STA.b $0B
  STZ.b $0C : STZ.b $0D
  LDA.b #$02 : STA.b $0E
  LDY.b #$00
  LDA.w SprMiscA, X : BEQ + : LDA.b $0B : ORA.b #$40 : STA.b $0B : +
  JSR AbyssGbcEnm_EmitOam

  LDA.b #$E4 : STA.b $0A
  LDA.b #$23 : EOR.b $07 : STA.b $0B
  LDA.b #$0A : LDY.w SprMiscA, X : BNE + : LDA.b #$FA : + : STA.b $0C
  LDA.b #$01 : STA.b $0D
  STZ.b $0E
  LDY.b #$04 ; slot 1 (the SprMiscA read above clobbered Y)
  JSR AbyssGbcEnm_EmitOam
  LDA.b #$F4 : STA.b $0A
  LDA.b #$09 : STA.b $0D
  LDY.b #$08
  JMP AbyssGbcEnm_EmitOam

.s_sharp
  LDA.b #$E8 : STA.b $0A
  LDA.b #$23 : BRA .composer_common
.s_flat
  LDA.b #$EA : STA.b $0A
  LDA.b #$29
.composer_common
  EOR.b $07 : STA.b $0B
  PHA
  STZ.b $0C : STZ.b $0D
  LDA.b #$02 : STA.b $0E
  LDY.b #$00
  LDA.w SprMiscA, X : BEQ + : LDA.b $0B : ORA.b #$40 : STA.b $0B : +
  JSR AbyssGbcEnm_EmitOam

  ; Conducting Baton 8x16 ($E5/$F5), waving when TimerB < $18!
  PLA : STA.b $0B
  LDA.b #$E5 : STA.b $0A
  LDA.b #$0B : LDY.w SprMiscA, X : BNE + : LDA.b #$FD : + : STA.b $0C
  LDA.b #$FE
  LDY.w SprTimerB, X : CPY.b #$18 : BCS + : LDA.b #$F9 : +
  STA.b $0D
  STZ.b $0E
  LDY.b #$04
  JSR AbyssGbcEnm_EmitOam
  LDA.b #$F5 : STA.b $0A
  LDA.b $0D : CLC : ADC.b #$08 : STA.b $0D
  LDY.b #$08
  JMP AbyssGbcEnm_EmitOam

.orb_pal
  db $04, $02, $08   ; Sub 4=Blue SP2, 5=Crimson SP1, 6=Emerald SP4
.bob_y
  db $FE, $00, $02, $00
}

; Entered from NightPoe_NmiUpload (.mod_ok, post-budget-check) when $7EF3CA == #$40.
; 3 stages x 256B = 768B into $5E40..$5FFF ($E4..$EE). Stack has P, A!
AbyssGbcEnm_NightPoe_Nmi:
{
  PHX : PHY
  LDA.b #AbyssPoes_Gfx4bpp>>16 : STA.w $4304

  LDA.l NightPoe_VramState
  CMP.b #$81 : BEQ .st1
  CMP.b #$82 : BEQ .st2

  ; Stage 0 ($80 -> $81): $E4/$E5 Lantern+Baton, $E6 BigOrb
  LDX.w #$5E40 : LDY.w #AbyssPoes_Gfx4bpp+$0000 : JSR .dma_row
  LDX.w #$5E60 : LDY.w #AbyssPoes_Gfx4bpp+$0040 : JSR .dma_row
  LDX.w #$5F40 : LDY.w #AbyssPoes_Gfx4bpp+$0080 : JSR .dma_row
  LDX.w #$5F60 : LDY.w #AbyssPoes_Gfx4bpp+$00C0 : JSR .dma_row
  LDA.b #$81 : STA.l NightPoe_VramState
  STA.l AbyssGbcEnm_PoesStage
  BRA .finish

.st1
  ; Stage 1 ($81 -> $82): $E8 Sharp, $EA Flat
  LDX.w #$5E80 : LDY.w #AbyssPoes_Gfx4bpp+$0100 : JSR .dma_row
  LDX.w #$5EA0 : LDY.w #AbyssPoes_Gfx4bpp+$0140 : JSR .dma_row
  LDX.w #$5F80 : LDY.w #AbyssPoes_Gfx4bpp+$0180 : JSR .dma_row
  LDX.w #$5FA0 : LDY.w #AbyssPoes_Gfx4bpp+$01C0 : JSR .dma_row
  LDA.b #$82 : STA.l NightPoe_VramState
  STA.l AbyssGbcEnm_PoesStage
  BRA .finish

.st2
  ; Stage 2 ($82 -> $01): $EC Poe, $EE MedOrb (LIVE!)
  LDX.w #$5EC0 : LDY.w #AbyssPoes_Gfx4bpp+$0200 : JSR .dma_row
  LDX.w #$5EE0 : LDY.w #AbyssPoes_Gfx4bpp+$0240 : JSR .dma_row
  LDX.w #$5FC0 : LDY.w #AbyssPoes_Gfx4bpp+$0280 : JSR .dma_row
  LDX.w #$5FE0 : LDY.w #AbyssPoes_Gfx4bpp+$02C0 : JSR .dma_row
  LDA.b #$01 : STA.l NightPoe_VramState
  LDA.b #$FF : STA.l AbyssGbcEnm_PoesStage

.finish
if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
endif
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20
  PLY : PLX : PLA : PLP
if defined("LYRA_SEA_NMI_UPLOAD")
  JML LyraSea_NmiUpload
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

; ==============================================================================
; 6. $47 Sprite_TorchFreezeSlug (Sub 0 Torch, Sub 1 Freeze, Sub 2 Fire, Sub 3 Ice)
; ==============================================================================
Sprite_TorchFreezeSlug_Prep:
{
  PHB : PEA.w $0000 : PLB : PLB
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .in_abyss
    STZ.w SprState, X
    PLB
    RTL
.in_abyss
  LDA.w SprSubtype, X : STA.w SprMiscE, X
  CMP.b #$02 : BCS .prep_hazard

  LDA.b #$06 : STA.w SprHealth, X
  LDA.b #$26 : STA.w SprTimerB, X  ; Spawn hazard cadence
  LDA.b #$18 : STA.w SprTimerA, X  ; Direction steer timer
  STZ.w SprAction, X
  JSR AbyssGbcEnm_FaceLinkCardinal
  BRA .arm

.prep_hazard
  ; 2 OAM slots. Bit 7 would make Sprite_CheckDamageToLink skip the burn/chill;
  ; sword immunity comes from $0E60 and SprBulletproof.
  LDA.b #$01 : STA.w SprNbrOAM, X
  STZ.w SprHitbox, X
  STZ.w SprHealth, X
  LDA.b #$40 : STA.w $0E60, X      ; Impervious
  LDA.b #$01 : STA.w SprBump, X    ; Bump class 1 ($06F427): half-heart contact burn/chill on all mails
  LDA.b #$04 : STA.w SprDefl, X
  LDA.b #$FF : STA.w SprBulletproof, X
  LDA.b #$60
  LDY.w SprSubtype, X : CPY.b #$03 : BNE + : LDA.b #$80 : +
  STA.w SprTimerA, X               ; Fire=96f, Ice=128f

.arm
  JSR AbyssGbcEnm_VariantsEnsureVram
  PLB
  RTL
}

Sprite_TorchFreezeSlug_Long:
{
  PHB : PEA.w $0000 : PLB : PLB
  LDA.w SprState, X : CMP.b #$06 : BEQ .dying
    JSR Sprite_TorchFreezeSlug_Draw
.dying
  JSL Sprite_CheckActive : BCC .ret
    JSR Sprite_TorchFreezeSlug_Main
.ret
  PLB
  RTL
}

Sprite_TorchFreezeSlug_Main:
{
  JSR AbyssGbcEnm_VariantsEnsureVram
  INC.w SprMiscC, X

  LDA.w SprSubtype, X : CMP.b #$02 : BCC .slug_ai
    ; --- Sub 2 (Fire Trail) / Sub 3 (Ice Crystal) ---
    JSL Sprite_CheckDamageToPlayer
    LDA.w SprTimerA, X : BNE .haz_keep
      STZ.w SprState, X
.haz_keep
    RTS

.slug_ai
  LDA.w SprTimerA, X : BNE .move_slug
    JSR AbyssGbcEnm_FaceLinkCardinal
    LDA.b #$24 : STA.w SprTimerA, X
.move_slug
  LDY.w SprMiscA, X
  LDA.b #$0C
  JSR AbyssGbcEnm_SetCardinalSpeed
  JSL Sprite_MoveLong
  JSL Sprite_CheckTileCollision_long
  LDA.w SprCollision, X : BEQ .no_bump
    ; Reverse facing smoothly on tile hit
    LDA.w SprMiscA, X : EOR.b #$01 : STA.w SprMiscA, X
.no_bump
  JSL Sprite_CheckDamageFromPlayer
  JSL Sprite_CheckDamageToPlayer

  ; Drop trailing Fire / Ice hazard periodically while alive
  LDA.w SprTimerB, X : BNE .slug_done
    JSR TorchFreezeSlug_SpawnHazard
    LDA.b #$2C : STA.w SprTimerB, X
.slug_done
  RTS
}

TorchFreezeSlug_SpawnHazard:
{
  ; Count active hazard children (SprState != 0 && SprType == $47 && SprSubtype >= 2)
  STZ.b $00
  LDY.b #$0F
.cnt_loop
  LDA.w SprState, Y : BEQ .cnt_next
  LDA.w SprType, Y : CMP.b #!SPR_TORCH_FREEZE_SLUG : BNE .cnt_next
  LDA.w SprSubtype, Y : CMP.b #$02 : BCC .cnt_next
    INC.b $00
.cnt_next
  DEY : BPL .cnt_loop

  LDA.b $00 : CMP.b #$03 : BCS .skip
  LDA.b #!SPR_TORCH_FREEZE_SLUG
  JSL Sprite_SpawnDynamically : BMI .skip
  JSR AbyssGbcEnm_CopyCoordsToChild
  LDA.w SprSubtype, X : AND.b #$01 : CLC : ADC.b #$02  ; 0->2 (Fire), 1->3 (Ice)
  STA.w SprSubtype, Y
  PHX
  TYX
  JSL Sprite_TorchFreezeSlug_Prep
  PLX
.skip
  RTS
}

Sprite_TorchFreezeSlug_Draw:
{
  LDA.l AbyssGbcEnm_VariantsVramState : CMP.b #$01 : BNE .skip
  JSL Sprite_PrepOamCoord : BCC .on_screen
.skip
  RTS

.on_screen
  LDA.w SprSubtype, X : CMP.b #$02 : BCC .draw_slug
  ; Blink hazard in final 20 frames
  LDA.w SprTimerA, X : CMP.b #$14 : BCS .haz_vis
  LDA.b $1A : AND.b #$02 : BNE .skip
.haz_vis
  JSL Sprite_OAM_AllocateDeferToPlayer
  JSR AbyssGbcEnm_LoadCoordsDP
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $02 : SEC : SBC.b $E8 : STA.b $02
  SEP #$20

  LDA.w SprSubtype, X : CMP.b #$03 : BEQ .draw_ice
    ; Fire trail ($48 / $4A, DW SP1 $23)
    LDA.b $1A : AND.b #$04 : BEQ .fire_a
      LDA.b #$4A : BRA .fire_set
.fire_a
    LDA.b #$48
.fire_set
    STA.b $0A
    LDA.b #$23 : STA.b $0B
    BRA .emit_haz
.draw_ice
    ; Ice crystal ($4C, DW SP2 $25)
    LDA.b #$4C : STA.b $0A
    LDA.b #$25 : STA.b $0B
.emit_haz
  STZ.b $0C : STZ.b $0D
  LDA.b #$02 : STA.b $0E
  LDY.b #$00
  JMP AbyssGbcEnm_EmitOam

.draw_slug
  JSL Sprite_OAM_AllocateDeferToPlayer
  JSR AbyssGbcEnm_LoadCoordsDP
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $02 : SEC : SBC.b $E8 : STA.b $02
  SEP #$20

  JSR AbyssGbcEnm_GetFlashMask : STA.b $07
  LDA.w SprSubtype, X : AND.b #$01 : BNE .ice_slug_pal
    LDA.b #$23 : BRA .got_pal
.ice_slug_pal
  LDA.b #$25
.got_pal
  EOR.b $07 : STA.b $0B

  ; Pick Slug tile by cardinal facing (0=R,1=L,2=D,3=U) + 2-frame crawl step
  LDA.w SprMiscA, X : CMP.b #$02 : BEQ .f_down
  CMP.b #$03 : BEQ .f_up
    ; Side crawl ($44/$46, H-flip $40 if facing Right=0)
    LDA.w SprMiscC, X : AND.b #$08 : BEQ .crawl_a
      LDA.b #$46 : BRA .crawl_set
.crawl_a
    LDA.b #$44
.crawl_set
    STA.b $0A
    LDA.w SprMiscA, X : BNE .no_r_flip
      LDA.b $0B : ORA.b #$40 : STA.b $0B
.no_r_flip
    BRA .emit_slug
.f_down
  LDA.b #$40 : STA.b $0A : BRA .emit_slug
.f_up
  LDA.b #$42 : STA.b $0A
.emit_slug
  STZ.b $0C : STZ.b $0D
  LDA.b #$02 : STA.b $0E
  LDY.b #$00
  JMP AbyssGbcEnm_EmitOam
}

; ==============================================================================
; 7. $49 Sprite_Caromadillo (Walk -> Curl Shell Dash -> Wall-Ricochet Speed Boost)
; ==============================================================================
Sprite_Caromadillo_Prep:
{
  PHB : PEA.w $0000 : PLB : PLB
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .in_abyss
    STZ.w SprState, X
    PLB
    RTL
.in_abyss
  LDA.w SprSubtype, X : STA.w SprMiscE, X
  LDA.b #$08 : STA.w SprHealth, X
  STZ.w SprAction, X        ; 0 = Walk Patrol
  STZ.w SprMiscB, X         ; Bounce boost counter (0..4 -> +$00..+$18 speed!)
  LDA.b #$28 : STA.w SprTimerA, X
  JSL GetRandomInt : AND.b #$03 : STA.w SprMiscA, X
  JSR AbyssGbcEnm_VariantsEnsureVram
  PLB
  RTL
}

Sprite_Caromadillo_Long:
{
  PHB : PEA.w $0000 : PLB : PLB
  LDA.w SprState, X : CMP.b #$06 : BEQ .dying
    JSR Sprite_Caromadillo_Draw
.dying
  JSL Sprite_CheckActive : BCC .ret
    JSR Sprite_Caromadillo_Main
.ret
  PLB
  RTL
}

Sprite_Caromadillo_Main:
{
  JSR AbyssGbcEnm_VariantsEnsureVram
  INC.w SprMiscC, X

  LDA.w SprAction, X : BNE .roll_state

  ; --- Action 0: Armadillo Patrol Walk ---
  LDA.w SprTimerA, X : BNE .walk_step
    ; Trigger Curl Roll if Link is within ~84 px OR patrol timer expires
    LDA.b #$54 : JSR AbyssGbcEnm_IsNearLink : BCS .start_curl
      JSR AbyssGbcEnm_FaceLinkCardinal
      LDA.b #$2C : STA.w SprTimerA, X
.walk_step
  LDY.w SprMiscA, X
  LDA.b #$0B
  JSR AbyssGbcEnm_SetCardinalSpeed
  JSL Sprite_MoveLong
  JSL Sprite_CheckTileCollision_long
  LDA.w SprCollision, X : BEQ .walk_combat
    LDA.w SprMiscA, X : EOR.b #$01 : STA.w SprMiscA, X
.walk_combat
  JSL Sprite_CheckDamageFromPlayer
  JSL Sprite_CheckDamageToPlayer
  RTS

.start_curl
  LDA.b #$01 : STA.w SprAction, X
  STZ.w SprMiscB, X                 ; Reset ricochet speed boost tier
  LDA.b #$A0 : STA.w SprTimerB, X   ; Max roll duration (~160 frames)
  LDA.b #$1C
  JSL Sprite_ApplySpeedTowardsPlayer
  LDA.b #$16 : JSL Sound_SetSfx2PanLong
  RTS

.roll_state
  ; --- Action 1: Curled Shell Charge + Wall-Ricochet Speed Boost ---
  JSL Sprite_MoveLong
  JSL Sprite_CheckTileCollision_long
  LDA.w SprCollision, X : BEQ .roll_no_wall
    ; Wall Ricochet! Flip offending velocity component(s) & BOOST speed!
    AND.b #$03 : BEQ .chk_y_wall
      LDA.w SprXSpeed, X : EOR.b #$FF : INC A : STA.w SprXSpeed, X
.chk_y_wall
    LDA.w SprCollision, X : AND.b #$0C : BEQ .do_boost
      LDA.w SprYSpeed, X : EOR.b #$FF : INC A : STA.w SprYSpeed, X
.do_boost
    LDA.b #$22 : JSL Sound_SetSfx2PanLong  ; Heavy ricochet thud!
    LDA.w SprMiscB, X : CMP.b #$04 : BCS .roll_no_wall
      INC A : STA.w SprMiscB, X
      ; Boost non-zero velocity magnitude by +6 px/s per wall bounce!
      LDA.w SprXSpeed, X : BEQ .boost_y
        BMI + : CLC : ADC.b #$06 : BRA .store_bx
+       SEC : SBC.b #$06
.store_bx
        STA.w SprXSpeed, X
.boost_y
      LDA.w SprYSpeed, X : BEQ .roll_no_wall
        BMI + : CLC : ADC.b #$06 : BRA .store_by
+       SEC : SBC.b #$06
.store_by
        STA.w SprYSpeed, X

.roll_no_wall
  JSL Sprite_CheckDamageFromPlayer
  JSL Sprite_CheckDamageToPlayer

  ; Uncurl back to Action 0 when TimerB expires
  LDA.w SprTimerB, X : BNE .done
    STZ.w SprAction, X
    STZ.w SprMiscB, X
    LDA.b #$38 : STA.w SprTimerA, X
.done
  RTS
}

Sprite_Caromadillo_Draw:
{
  LDA.l AbyssGbcEnm_VariantsVramState : CMP.b #$01 : BNE .skip
  JSL Sprite_PrepOamCoord : BCC .on_screen
.skip
  RTS

.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer
  JSR AbyssGbcEnm_LoadCoordsDP
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $02 : SEC : SBC.b $E8 : STA.b $02
  SEP #$20

  JSR AbyssGbcEnm_GetFlashMask : STA.b $07
  LDA.w SprSubtype, X : AND.b #$01 : BNE .orange_pal
    LDA.b #$23 : BRA .got_pal   ; Sub 0: DW SP1 Crimson Caromadillo
.orange_pal
  LDA.b #$27                    ; Sub 1: DW SP3 Warm Orange Caromadillo
.got_pal
  EOR.b $07 : STA.b $0B

  LDA.w SprAction, X : BNE .draw_roll
    ; Patrol Walk ($4E, H-flip alternates on step or West)
    LDA.b #$4E : STA.b $0A
    LDA.w SprXSpeed, X : BPL +
      LDA.b $0B : ORA.b #$40 : STA.b $0B
+   BRA .emit_caro

.draw_roll
  ; 4-frame spin shell ($60, $62, $64, $66); faster cadence at higher boost!
  LDA.w SprMiscC, X : LSR A
  LDY.w SprMiscB, X : BEQ + : LSR A : +
  AND.b #$03
  PHX : TAX
  LDA.l .roll_tiles, X
  PLX
  STA.b $0A
.emit_caro
  STZ.b $0C : STZ.b $0D
  LDA.b #$02 : STA.b $0E
  LDY.b #$00
  JMP AbyssGbcEnm_EmitOam

.roll_tiles
  db $60, $62, $64, $66
}

; ==============================================================================
; 8. $4D Sprite_TheyGhost (Floating Spectral Chase -> Phase -> Ambush Drop)
; ==============================================================================
Sprite_TheyGhost_Prep:
{
  PHB : PEA.w $0000 : PLB : PLB
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .in_abyss
    STZ.w SprState, X
    PLB
    RTL
.in_abyss
  LDA.b #$08 : STA.w SprHealth, X
  LDA.b #$04 : STA.w SprBump, X
  STZ.w SprAction, X                 ; 0 = Floating Pursuit
  LDA.b #$60 : STA.w SprTimerA, X    ; First phase/ambush cycle
  LDA.b #$08 : STA.w SprHeight, X    ; Hovering altitude
  JSR AbyssGbcEnm_VariantsEnsureVram
  PLB
  RTL
}

Sprite_TheyGhost_Long:
{
  PHB : PEA.w $0000 : PLB : PLB
  LDA.w SprState, X : CMP.b #$06 : BEQ .dying
    JSR Sprite_TheyGhost_Draw
.dying
  JSL Sprite_CheckActive : BCC .ret
    JSR Sprite_TheyGhost_Main
.ret
  PLB
  RTL
}

Sprite_TheyGhost_Main:
{
  JSR AbyssGbcEnm_VariantsEnsureVram
  INC.w SprMiscC, X

  LDA.w SprAction, X
  CMP.b #$01 : BEQ .act_phase
  CMP.b #$02 : BNE + : JMP .act_ambush : +

  ; --- Action 0: Spectral Float Pursuit ---
  JSR AbyssGbcEnm_TheySteer
  JSL Sprite_MoveLong
  JSL Sprite_CheckDamageFromPlayer
  LDA.w SprRecoil, X : BNE .trigger_phase
  JSL Sprite_CheckDamageToPlayer
  LDA.w SprTimerA, X : BEQ .trigger_phase
    RTS
.trigger_phase
  LDA.b #$01 : STA.w SprAction, X
  LDA.b #$28 : STA.w SprTimerA, X    ; 40 frames phased-out
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  RTS

.act_phase
  ; --- Action 1: Phase-Vanish (invulnerable) then teleport above/behind Link ---
if defined("LENS_TRUESIGHT_API")
  JSL Lens_IsSpriteRevealed : BCC .lens_phase_miss
    STZ.w SprAction, X : STZ.w SprTimerA, X : RTS
.lens_phase_miss
endif
  LDA.w SprTimerA, X : BEQ +
    RTS
+
    ; Teleport Link +/- 36 px (random quadrant) cleanly!
    JSL GetRandomInt : AND.b #$03
    PHX : TAX
    LDA.l .ambush_dx, X : STA.b $04
    LDA.l .ambush_dy, X : STA.b $05
    PLX
    REP #$20
    LDA.b $04 : AND.w #$00FF
    BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
    CLC : ADC.b $22 : SEP #$20 : STA.w SprX, X : XBA : STA.w SprXH, X
    REP #$20
    LDA.b $05 : AND.w #$00FF
    BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
    CLC : ADC.b $20 : SEP #$20 : STA.w SprY, X : XBA : STA.w SprYH, X

    LDA.b #$12 : STA.w SprHeight, X  ; High drop-in altitude
    LDA.b #$02 : STA.w SprAction, X
    LDA.b #$22 : STA.w SprTimerA, X  ; Ambush drop/lunge window
    LDA.b #$28 : JSL Sound_SetSfx3PanLong
    RTS

.act_ambush
  ; --- Action 2: Ambush Drop & Lunge Toward Link ---
  LDA.w SprHeight, X : CMP.b #$09 : BCC .lunge
    DEC A : STA.w SprHeight, X
.lunge
  LDA.b #$18
  JSL Sprite_ApplySpeedTowardsPlayer
  JSL Sprite_MoveLong
  JSL Sprite_CheckDamageFromPlayer
  JSL Sprite_CheckDamageToPlayer
  LDA.w SprTimerA, X : BNE .done
    STZ.w SprAction, X
    LDA.b #$08 : STA.w SprHeight, X
    LDA.b #$70 : STA.w SprTimerA, X
.done
  RTS

.ambush_dx
  db $DC, $24, $DC, $24   ; -36, +36
.ambush_dy
  db $DC, $DC, $20, $20   ; -36, +32
}

AbyssGbcEnm_TheySteer:
{
  JSR AbyssGbcEnm_LoadCoordsDP
  REP #$20
  LDA.b $22 : SEC : SBC.b $00
  SEP #$20
  BEQ .do_y
  BMI .go_l
    LDA.b #$00 : STA.w SprMiscA, X
    LDA.w SprXSpeed, X : BMI + : CMP.b #$0E : BCS .do_y
+   INC A : STA.w SprXSpeed, X : BRA .do_y
.go_l
  LDA.b #$01 : STA.w SprMiscA, X
  LDA.w SprXSpeed, X : BPL + : CMP.b #$F2 : BCC .do_y
+ DEC A : STA.w SprXSpeed, X
.do_y
  REP #$20
  LDA.b $20 : SEC : SBC.w #$0008 : SEC : SBC.b $02
  SEP #$20
  BEQ .done
  BMI .go_u
    LDA.w SprYSpeed, X : BMI + : CMP.b #$0E : BCS .done
+   INC A : STA.w SprYSpeed, X : RTS
.go_u
  LDA.w SprYSpeed, X : BPL + : CMP.b #$F2 : BCC .done
+ DEC A : STA.w SprYSpeed, X
.done
  RTS
}

Sprite_TheyGhost_Draw:
{
  LDA.l AbyssGbcEnm_VariantsVramState : CMP.b #$01 : BNE .skip
  JSL Sprite_PrepOamCoord : BCC .on_screen
.skip
  RTS

.on_screen
  ; Action 1 phase-vanish hides ghost on alternating ticks -> fades out clean
  LDA.w SprAction, X : CMP.b #$01 : BNE .vis
    LDA.w SprTimerA, X : CMP.b #$18 : BCC .skip
    LDA.b $1A : AND.b #$02 : BNE .skip
.vis
  JSL Sprite_OAM_AllocateDeferToPlayer
  JSR AbyssGbcEnm_LoadCoordsDP
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $02 : SEC : SBC.b $E8 : STA.b $02
  SEP #$20
  ; Lift screen Y by SprHeight
  LDA.w SprHeight, X : EOR.b #$FF : INC A
  REP #$20 : AND.w #$00FF
  BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $02 : STA.b $02
  SEP #$20

  JSR AbyssGbcEnm_GetFlashMask : STA.b $07
  LDA.b #$25 : EOR.b $07 : STA.b $0B  ; DW SP2 Cyan/Cream

  ; 1. Head 16x16 ($68 Front, $6A Back, $6C Side)
  LDA.w SprYSpeed, X : BPL + : CMP.b #$FC : BCS + : LDA.b #$6A : BRA .got_h : +
  LDA.w SprXSpeed, X : BPL + : CMP.b #$FC : BCS + : LDA.b #$6C : BRA .got_h : +
  LDA.w SprXSpeed, X : CMP.b #$04 : BCC + : LDA.b #$6C : BRA .got_h : +
  LDA.b #$68
.got_h
  STA.b $0A
  LDA.b $0A : CMP.b #$6C : BNE .no_r_flip
    LDA.w SprMiscA, X : BNE .no_r_flip
      LDA.b $0B : ORA.b #$40 : STA.b $0B
.no_r_flip
  STZ.b $0C : STZ.b $0D
  LDA.b #$02 : STA.b $0E
  LDY.b #$00
  JSR AbyssGbcEnm_EmitOam

  ; 2. Trailing wispy 16x8 tail ($6E left + $6F right at y+16)
  LDA.b #$6E : STA.b $0A
  LDA.b #$25 : EOR.b $07 : STA.b $0B
  STZ.b $0C
  LDA.b #$10 : STA.b $0D
  STZ.b $0E
  JSR AbyssGbcEnm_EmitOam
  LDA.b #$6F : STA.b $0A
  LDA.b #$08 : STA.b $0C
  JSR AbyssGbcEnm_EmitOam

  ; 3. Twin waving spectral hands ($7E / $7E H-flipped, 8x8 at dx=-7/+15, dy=+6 +/- wave)
  LDA.w SprMiscC, X : LSR #3 : AND.b #$03
  PHX : TAX
  LDA.l .hand_dy, X : STA.b $0D
  PLX
  LDA.b #$7E : STA.b $0A
  LDA.b #$F9 : STA.b $0C
  JSR AbyssGbcEnm_EmitOam
  ; Right hand mirrors the left hand tile ($7F is not a hand on sheet $A1).
  LDA.b $0B : ORA.b #$40 : STA.b $0B
  LDA.b #$0F : STA.b $0C
  JMP AbyssGbcEnm_EmitOam

.hand_dy
  db $05, $07, $09, $07
}

AbyssGbcEnm_CodeEnd:
assert pc() <= $700000, "Abyss GBC Enemies code overflowed Bank $6F"
print "Bank6F AbyssGbcEnm End:         ", pc, " (", dec($700000-pc()), " B free in Bank $6F)"

pullpc
