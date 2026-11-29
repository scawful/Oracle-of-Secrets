; =========================================================
; D8 Sky Boss — Twin Cloud Mantas (Solar Gold + Gale Azure, Sprite $C3)
;
; Hardware Option A ([DECIDED 2026-11-25], Room $0096 Aerial Open-Sky):
;   - Gale Manta: 64x48 MC Gyorg OAM poses (H-mirrored 32x48 halves) from one
;     static 4BPP tileset (rows 0-6 of d8_gyorg_obj.4bpp, 7,168 B) uploaded once
;     on Room $0096 entry into VRAM $5000-$5BFF; Solar Mother is a 160x96 BG2
;     body (d8_solar_mother_bg2.4bpp, 120 tiles) (0 mid-fight VRAM
;     DMA, 0 mid-frame $2100 blanking, 0 Bank $2B or Bank $2C bytes).
;   - Two 15-color CGRAM rows: SP-6 (Solar Gold) & SP-3 (Gale Azure).
;   - Intro Blowout: Room $0096 starts with cracked marble bridge across the
;     center void -> tremor + Abyssal blast shatters shards radially, reveals
;     open-sky BG1 SkyRoom_Clouds over 3 BG2 marble decks, sets
;     !SkyQuest_BossBlowoutDone ($08) on SkyQuestFlags ($7EF484).
;   - 3-Item Boss Loop:
;       (a) Gust Jar inhale (!GustJarState == 1) strips orbiting 16x16 Cloud
;           Armor puffs off a Manta, exposing its core.
;       (b) Mirror Shield ($7EF35A == 3 facing shot) reflects Solar/Aether Orbs
;           back to stagger an unarmored Manta onto the nearest walkable deck.
;       (c) Roc's Cape rides $E0 updrafts and Manta Wing-Draft eddies
;           (RocsCape_ApplyUpdraftBoost) across open sky so Link can strike the
;           staggered core with Master Sword.
;   - Victory: defeating both Mantas spawns the 64x32 golden Sanctuary Cloud
;     beneath Link and triggers native boss death -> 8th Essence -> Lyra Sea
;     OW $A4 drop + King of Red Lions catch.
; =========================================================

pushpc
org $00F870 ; @hook module=Sprites name=Manta_FinishNmiScroll kind=jml target=Manta_FinishNmiScroll expected_m=16 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=6
assert read4($00F870) == $E201248D && read2($00F874) == $6B20, "Unexpected bytes at $00:F870 NMI scroll tail"
JML Manta_FinishNmiScroll
NOP #2
assert pc() == $00F876
pullpc

pushpc
org $2EB800
D8Boss_CodeStart:

Sprite_D8Boss = $C3

; Guarded runtime equates (also verified in Core/symbols.asm)
if not(defined("TWIN_MANTAS_WRAM_DEFINED"))
  Manta_OriginX      = $7ED400
  Manta_OriginY      = $7ED402
  Manta_BlowTimer    = $7ED404
  Manta_Phase2       = $7ED405
  Manta_Sanctuary    = $7ED406
  Manta_FrameFlags   = $7ED407
  Manta_X            = $7ED408
  Manta_Y            = $7ED40C
  Manta_State        = $7ED410
  Manta_HP           = $7ED412
  Manta_PuffMask     = $7ED414
  Manta_Timer        = $7ED416
  Manta_Angle        = $7ED418
  Manta_Flash        = $7ED41A
  Manta_TargetDeck   = $7ED41C
  Manta_StunHits     = $7ED41E
  Manta_PuffMode     = $7ED420
  Manta_PuffX        = $7ED426
  Manta_PuffY        = $7ED432
  Manta_OrbState     = $7ED43E
  Manta_OrbOwner     = $7ED441
  Manta_OrbX         = $7ED444
  Manta_OrbY         = $7ED44A
  Manta_OrbVX        = $7ED450
  Manta_OrbVY        = $7ED453
  Manta_DraftTmr     = $7ED456
  Manta_DraftX       = $7ED458
  Manta_DraftY       = $7ED45C
  Manta_DebrisX      = $7ED460
  Manta_DebrisY      = $7ED468
  Manta_DebrisVX     = $7ED470
  Manta_DebrisVY     = $7ED474
endif

if not(defined("MIDFRAME_NMI_WRAM_DEFINED"))
  D8Boss_NmiState = $7F5F25
endif
if not(defined("BossKit_SoftLine"))
  BossKit_Quake = $7FF384
endif
if not(defined("SKY_QUEST_SRAM_DEFINED"))
  !SKY_QUEST_SRAM_DEFINED   = 1
  SkyQuestFlags             = $7EF484
  !SkyQuest_BossBlowoutDone = $08
else
  assert SkyQuestFlags == $7EF484, "SkyQuestFlags symbol drifted from $7EF484"
  assert !SkyQuest_BossBlowoutDone == $08, "!SkyQuest_BossBlowoutDone bit drifted from $08"
endif

; Read-only Gust Jar RAM (Items/gust_jar.asm)
!Manta_GustState    = $0273 ; 0=idle, 1=inhale, 2=blast
!Manta_GustDir      = $0277 ; 0=U, 2=D, 4=L, 6=R

; Per-Manta states (Manta_State, i = 0..1)
!MState_Orbit       = $00
!MState_Charge      = $01
!MState_Staggered   = $02
!MState_Hurt        = $03
!MState_Recover     = $04
!MState_Dead        = $05

; Boss room action phases (SprAction, X)
!MACT_IntroSeal     = $00
!MACT_Blowout       = $01
!MACT_Combat        = $02
!MACT_Sanctuary     = $03
!MACT_Explode       = $04

; Sprite RAM scratch
D8Boss_Revive       = SprMiscD ; $0E90: 1 after HP hit 0 -> reload SP-6 & SP-3 on fairy revive
D8Boss_ActiveIdx    = SprMiscA ; $0DA0: scratch Manta index 0/1

; Sprite properties
!SPRID              = Sprite_D8Boss
!NbrTiles           = 28
!Harmless           = 01  ; Per-Manta & Orb hitboxes managed explicitly in engine
!HVelocity          = 00
!Health             = 100
!Damage             = 00
!DeathAnimation     = 00
!ImperviousAll      = 01
!SmallShadow        = 00
!Shadow             = 00
!Palette            = 00
!Hitbox             = 09
!Persist            = 01
!Statis             = 00
!CollisionLayer     = 00
!CanFall            = 00
!DeflectArrow       = 01
!WaterSprite        = 00
!Blockable          = 00
!Prize              = 00
!Sound              = 00
!Interaction        = 00
!Statue             = 00
!DeflectProjectiles = 00
!ImperviousArrow    = 01
!ImpervSwordHammer  = 01
!Boss               = 01
%Set_Sprite_Properties(Sprite_D8Boss_Prep, Sprite_D8Boss_Long)

; =========================================================
; Long Entry & Fairy Revival Guard ($2EB800)

Sprite_D8Boss_Long:
{
  PHB : PHK : PLB
  LDA.w SprState, X : CMP.b #$09 : BEQ .is_active
    BRL .skip_draw
  .is_active
    LDA.l CurrentHealth : BNE .link_alive
      LDA.b #$01 : STA.w D8Boss_Revive, X
      BRA .do_draw
    .link_alive
    LDA.w D8Boss_Revive, X : BEQ .do_draw
      STZ.w D8Boss_Revive, X
      JSR D8Boss_LoadPalettes
    .do_draw
    ; Place the boss OAM against the arena origin, not the quadrant camera.
    JSR Manta_SetArenaCamera
    JSR Sprite_D8Boss_Draw
  .skip_draw
  JSL Sprite_CheckActive : BCC .inactive
    JSR Sprite_D8Boss_Main
  .inactive
  PLB
  RTL
}

; Sets the sprite camera $E2/$E8 to the arena origin (Manta_OriginX/Y). Any M/X; P preserved.
; Runs before Sprite_D8Boss_Draw so a bottom/right-quadrant dungeon camera cannot push
; the Gale Manta and props off screen; Link's OAM is drawn later against the same origin.
Manta_SetArenaCamera:
{
  PHP
  REP #$20
  LDA.l Manta_OriginX : STA.b $E2
  LDA.l Manta_OriginY : STA.b $E8
  PLP
  RTS
}

; =========================================================

Sprite_D8Boss_Prep:
{
  %BossPrep_ExitIfDefeated()
  PHB : PHK : PLB
  JSR Manta_InitArenaAndTwins
  ; Stage d8_gyorg_obj.4bpp into $7F0000..$7F1FFF so Module07_07's
  ; Graphics_IncrementalVRAMUpload ($0412=$00..$0F) streams boss art instead
  ; of overwriting VRAM $5000..$5FFF with vanilla spriteset 45. Only rows 0-6
  ; are stored in ROM; the blank row 7 ($7F1C00..$7F1FFF) is zero-filled.
  PHX
  REP #$30
  LDX.w #$03FE
  LDA.w #$0000
  .clear_row7
    STA.l $7F1C00, X
    DEX #2
    BPL .clear_row7
  LDX.w #D8Boss_SheetGfxEnd-D8Boss_SheetGfx-2
  .stage_sheet
    LDA.l D8Boss_SheetGfx, X
    STA.l $7F0000, X
    DEX #2
    BPL .stage_sheet
  SEP #$30
  JSL D8Boss_LoadGfx
  PLX
  JSR D8Boss_LoadPalettes
  PLB
  RTL
}

; =========================================================

Sprite_D8Boss_Main:
{
  LDA.w SprAction, X
  JSL JumpTableLocal

  dw Manta_ActionIntroSeal ; 0x00
  dw Manta_ActionBlowout   ; 0x01
  dw Manta_ActionCombat    ; 0x02
  dw Manta_ActionSanctuary ; 0x03
  dw Manta_ActionExplode   ; 0x04
}

Manta_ActionIntroSeal:
{
  JMP Manta_RunIntroSeal
}

Manta_ActionBlowout:
{
  JMP Manta_RunBlowout
}

Manta_ActionCombat:
{
  JMP Manta_RunCombat
}

Manta_ActionSanctuary:
{
  JMP Manta_RunSanctuary
}

Manta_ActionExplode:
{
  REP #$20
  LDA.b $22 : STA.b $00
  LDA.b $20 : STA.b $02
  SEP #$20
  LDA.b $00 : STA.w SprX, X
  LDA.b $01 : STA.w SprXH, X
  LDA.b $02 : STA.w SprY, X
  LDA.b $03 : STA.w SprYH, X

  LDA.b #$04 : STA.w SprState, X
  STZ.w SprFrame, X
  STZ.w SprFlash, X
  STZ.w $0D90, X
  LDA.b #$FF : STA.w SprTimerA, X : STA.w SprDeath, X
  STZ.w $012F
  LDA.b #$22 : JSL SpriteSFX_QueueSFX3WithPan
  RTS
}

; =========================================================
; Static 7,168 B room-load VRAM upload ($5000-$5BFF; cell row 7 of the 128x128 sheet is blank and skipped) — 0 mid-fight $2100 writes!
; Called from Sprites/all_sprites.asm Graphics_Transfer (M=8, X=8).

D8Boss_LoadGfx:
{
  PHP
  PHB : PHK : PLB
  SEP #$30
  LDA.b $A0 : CMP.b #$96 : BNE .done
  LDA.b $A1 : BNE .done
  REP #$20
  LDX.b #$80 : STX.w $2100
  LDX.b #$80 : STX.w $2115
  LDA.w #$1801 : STA.w $4300
  LDA.w #$5000 : STA.w $2116
  LDA.w #D8Boss_SheetGfx : STA.w $4302
  LDX.b #(D8Boss_SheetGfx>>16) : STX.w $4304
  LDA.w #D8Boss_SheetGfxEnd-D8Boss_SheetGfx : STA.w $4305
  LDX.b #$01 : STX.w $420B

  ; Upload BG2 Solar Mother Manta 4BPP (120 tiles, 10x12 left half). VRAM $3B00-$3CFF
  ; (tiles $1B0-$1CF) is the dungeon animated-tile DMA target and tile $1E9 is the
  ; room's blank BG2 tile, so the sheet is split:
  ;   tiles 0..111   ($0E00 B) -> BG2 CHR $140-$1AF = VRAM $3400-$3AFF
  ;   tiles 112..119 ($0100 B) -> BG2 CHR $1D0-$1D7 = VRAM $3D00-$3D7F
  ; SkyElev_InitRoom0096_Near applies the same +$20 index skip.
  LDA.w #$3400 : STA.w $2116
  LDA.w #D8Boss_SolarBg2Gfx : STA.w $4302
  LDX.b #(D8Boss_SolarBg2Gfx>>16) : STX.w $4304
  LDA.w #$0E00 : STA.w $4305
  LDX.b #$01 : STX.w $420B
  LDA.w #$3D00 : STA.w $2116
  LDA.w #D8Boss_SolarBg2Gfx+$0E00 : STA.w $4302
  LDA.w #$0100 : STA.w $4305
  LDX.b #$01 : STX.w $420B

  LDX.b $13 : STX.w $2100
  SEP #$20
  LDA.b #$00 : STA.l D8Boss_NmiState
  .done
  PLB
  PLP
  RTL
}

; Loads SP-6 ($7EC4C0/$7EC6C0), SP-3 ($7EC460/$7EC660), and BG2 Row 5 ($7EC3A0/$7EC5A0 Solar Mother).
D8Boss_LoadPalettes:
{
  PHX
  REP #$20
  LDX.b #$1E
  .loop
    LDA.l D8Boss_SolarPal, X
    STA.l $7EC4C0, X
    STA.l $7EC6C0, X
    LDA.l D8Boss_GalePal, X
    STA.l $7EC460, X
    STA.l $7EC660, X
    LDA.l D8Boss_SolarBg2Pal, X
    STA.l $7EC3A0, X
    STA.l $7EC5A0, X
    DEX #2
    CPX.b #$02 : BCS .loop
  SEP #$20
  INC.b $15
  PLX
  RTS
}

; Entry from $00:F871 (M=16, X=8, DBR=$00): finishes BG1/BG2 NMI scroll shadows.
; While in $0096 with Manta_Bg2ScrollActive == 1, locks BG2 to Manta_Bg2Hofs/Vofs
; (hosting Solar Mother Manta 0) and BG1 to endless drifting Manta_SkyScrollX/Y.
Manta_FinishNmiScroll:
{
  STA.w $0124
  LDA.l Manta_Bg2ScrollActive : AND.w #$00FF : BEQ .done
  LDA.b $1B : AND.w #$00FF : BEQ .clear_done
  LDA.b $A0 : CMP.w #$0096 : BNE .clear_done
    LDA.l Manta_Bg2Hofs  : CLC : ADC.w $011A : STA.w $011E
    LDA.l Manta_Bg2Vofs  : CLC : ADC.w $011C : STA.w $0122
    LDA.l Manta_SkyScrollX : CLC : ADC.w $011A : STA.w $0120
    LDA.l Manta_SkyScrollY : CLC : ADC.w $011C : STA.w $0124
    BRA .done
  .clear_done
  SEP #$20
  LDA.b #$00 : STA.l Manta_Bg2ScrollActive
  RTL
.done
  SEP #$20
  RTL
}

; Geometry, pose, orbit and deck tables (read with .w under DBR=$2E by d8_boss_draw.asm).
; Kept in this slot so the $2EC000 art/draw slot has room for the 120-tile BG2 mother.
incsrc "d8_boss_tables.asm"

D8Boss_CodeEnd:
print "Bank2E D8 core slot End:         ", pc, " (", dec($2EC000-pc()), " B free before $2EC000)"
assert pc() <= $2EC000, "D8 boss core exceeded $2EB800-$2EBFFF slot"
pullpc

; =========================================================
; Bank $2E Static Art & Full Twin Cloud Mantas Engine/Draw ($2EC000-$2EFFFF)

pushpc
org $2EC000

; MC Gyorg hybrid art (master f27df74e2, Scripts/Generate/build_d8_gyorg_manta_hybrid_4bpp.py).
; Only cell rows 0..6 ($0000-$1BFF) are stored: row 7 ($1C00-$1FFF) is all blank.
D8Boss_SheetGfx:
  incbin "d8_gyorg_obj.4bpp":$0000..$1C00
D8Boss_SheetGfxEnd:
assert D8Boss_SheetGfxEnd-D8Boss_SheetGfx == $1C00, "d8_gyorg_obj.4bpp rows 0-6 must be 7,168 B"
assert (D8Boss_SheetGfx>>16) == ((D8Boss_SheetGfxEnd-1)>>16), "D8Boss_SheetGfx crossed Bank $2E"

D8Boss_SolarPal:
  incbin "d8_gyorg_obj_solar_sp6.pal"
D8Boss_SolarPalEnd:
assert D8Boss_SolarPalEnd-D8Boss_SolarPal == $0020

D8Boss_GalePal:
  incbin "d8_gyorg_obj_gale_sp3.pal"
D8Boss_GalePalEnd:
assert D8Boss_GalePalEnd-D8Boss_GalePal == $0020

D8Boss_SolarBg2Gfx:
  incbin "d8_solar_mother_bg2.4bpp"
D8Boss_SolarBg2GfxEnd:
assert D8Boss_SolarBg2GfxEnd-D8Boss_SolarBg2Gfx == $0F00, "d8_solar_mother_bg2.4bpp must be 120 tiles (3,840 B)"
assert (D8Boss_SolarBg2Gfx>>16) == ((D8Boss_SolarBg2GfxEnd-1)>>16), "D8Boss_SolarBg2Gfx crossed Bank $2E"

D8Boss_SolarBg2Pal:
  incbin "d8_solar_mother_bg2.pal"
D8Boss_SolarBg2PalEnd:
assert D8Boss_SolarBg2PalEnd-D8Boss_SolarBg2Pal == $0020

incsrc "d8_boss_draw.asm"

print "Bank2E D8 art+draw End:          ", pc, " (", dec($2F0000-pc()), " B free in Bank $2E)"
assert pc() <= $2F0000, "D8 Twin Cloud Mantas exceeded Bank $2E ($2EFFFF)"
pullpc
