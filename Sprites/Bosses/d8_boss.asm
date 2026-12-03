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
;   - Ground rule (scawful 2026-11-29): Link stands only on a Manta's back, the
;     cloud-puff pad or the Sanctuary Cloud. Room collision is all pit; the
;     boss writes a floor patch under Link while he is carried, so open sky
;     (background clouds included) is a native pit fall (1 heart, room pit
;     rule) and Link respawns on the Mother's back.
;   - Victory: defeating both Mantas leaves Link on the 64x48 golden Sanctuary
;     Cloud (a floor island). The Mother flickers and sinks through the clouds,
;     the heart container and the 8th Essence drop onto Link, then the native
;     crystal ceremony -> Lyra Sea OW $A4 drop + King of Red Lions catch.
; =========================================================

pushpc
org $00F870 ; @hook module=Sprites name=Manta_FinishNmiScroll kind=jml target=Manta_FinishNmiScroll expected_m=16 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
assert read4($00F870) == $E201248D && read2($00F874) == $6B20, "Unexpected bytes at $00:F870 NMI scroll tail"
; $00F874 (old SEP operand) is unreachable after the JML. $00F875 is the RTL of
; Module0E_00_Nothing, a RunInterface table target; it must stay intact.
JML Manta_FinishNmiScroll
assert pc() == $00F874

org $028852 ; @hook module=Sprites name=Manta_PreLinkOam_Long kind=jsl target=Manta_PreLinkOam_Long expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
assert read4($028852) == $0DA18E22, "Unexpected bytes at $02:8852 LinkOAM_Main call"
JSL Manta_PreLinkOam_Long|$800000
assert pc() == $028856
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
  Manta_GroundBlk    = $7ED4A6
  Manta_FellFlag     = $7ED4A8
  Manta_IslandX      = $7ED4AA
  Manta_IslandY      = $7ED4AC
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
!MState_Dive        = $06 ; Gale only: banked dive pass across the arena (bank $76)

; One hitbox convention for the whole fight (scawful 2026-11-30: "more
; consistent hitboxes"). A hit is the drawn shapes touching:
;   - hazard vs Link: |hazard centre - Link centre ($22+8, $20+12)| < drawn
;     radius + !Manta_Slack, per axis (orb 6, bolt burst 8, mini 8, beam = its
;     drawn half width, dive = the Gale's body rows).
;   - Link's tools vs a Manta: point within her drawn body rows + slack (sword
;     tip !Manta_Slack, reflected orb !Manta_OrbR).
;   - Mirror Shield: an orb is met !Manta_ShieldR px before it reaches him.
!Manta_Slack        = 4
!Manta_OrbR         = 6
!Manta_BoltR        = 8
!Manta_MiniR        = 8
!Manta_ShieldR      = 6

; Boss room action phases (SprAction, X)
!MACT_IntroSeal     = $00
!MACT_Blowout       = $01
!MACT_Combat        = $02
!MACT_Sanctuary     = $03
!MACT_Explode       = $04
!MACT_Hold          = $05

!D8Boss_Song        = $0A ; literal in d8_boss_ground.asm Manta_StartBossTheme; UW Sky Mother (claude/boss-music-renditions-a91a41; silent until that lands)
assert !MACT_Hold == $05, "d8_boss_ground.asm uses literal $05 for !MACT_Hold"
assert !D8Boss_Song == $0A, "d8_boss_ground.asm uses literal $0A for !D8Boss_Song"
!Manta_ColSentinel  = $5A ; Map A $7F2FFF marker: room $0096 collision already pit-filled

; Sprite RAM scratch
D8Boss_Revive       = SprMiscD ; $0E90: 1 after HP hit 0 -> reload SP-6 & SP-3 on fairy revive
D8Boss_ActiveIdx    = SprMiscA ; $0DA0: scratch Manta index 0/1

; Sprite properties
!SPRID              = Sprite_D8Boss
!NbrTiles           = 31  ; zero-based: 32 boss OAM slots (region A); see Sprite_D8Boss_Draw
!Manta_OamSlots    #= !NbrTiles+1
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
  ; Run the whole boss from the FastROM mirror ($AE: 3.58 MHz fetches; low RAM
  ; and I/O still mirrored there). Its long calls use the |$800000 mirrors too.
  JML .fast|$800000
  .fast
  PHB : PHK : PLB
  LDA.w SprState, X : CMP.b #$09 : BEQ .is_active
    BRL .skip_draw
  .is_active
    ; Entry cinematic (bank $73): runs in the transition submodules too, where
    ; Sprite_CheckActive keeps Sprite_D8Boss_Main from running.
    LDA.w SprAction, X : BNE +
      JSL Manta_IntroCine_Long|$800000
    +
    ; Door entry: skip boss OAM and live palette writes for all of Module07_02
    ; ($11 == $02) while the old room fades out to black; Manta_IntroCine_Long
    ; .to_fall copies BG rows and loads boss GFX once $13 == 0.
    LDA.b $10 : CMP.b #$07 : BNE +
    LDA.b $11 : CMP.b #$02 : BNE +
      BRL .skip_draw
    +
    LDA.l CurrentHealth : BNE .link_alive
      LDA.b #$01 : STA.w D8Boss_Revive, X
      BRA .do_draw
    .link_alive
    LDA.w D8Boss_Revive, X : BEQ .do_draw
      STZ.w D8Boss_Revive, X
      JSR D8Boss_LoadPalettes
    .do_draw
    LDA.w SprAction, X : BNE +           ; intro only: see D8Boss_GuardIntroPalettes_Long
      JSL D8Boss_GuardIntroPalettes_Long|$800000 : BCC +
      JSR D8Boss_LoadPalettes
    +
    ; Sync Gale SP-3 hit-flash palette (combat/death strobe only; SP-4 untouched).
    JSL D8Fx_SyncGalePal_Long|$800000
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

; Sets the sprite camera $E2/$E8 to the arena origin and immediately re-commits BG2 scroll
; shadows ($011E/$0122) before Sprite_D8Boss_Draw runs so lag frames cannot leak Mother's horn.
Manta_SetArenaCamera:
{
  JSL D8Fx_SetArenaCamAndBg2_Long|$800000
  RTS
}

; What Link stands on draws behind him: SNES sprite order is OAM index and the
; boss block (region A) comes before Link's OAM, so the Gale or the pad under
; his boots would cover him (Manta_DrawCarrierBehindLink, d8_boss_draw.asm). Out: A = 0 none, 1 the Mother's eye (riding her),
; 2 the Gale (riding it, or in the air off a carrier), 3 the cloud pad.
Manta_BehindId:
{
  JSL Manta_BehindId_Long|$800000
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
  LDA.w #$0000
  LDX.w #Manta_MiniWramEnd-Manta_MiniState-2
  .clear_minis
    STA.l Manta_MiniState, X
    DEX #2
    BPL .clear_minis
  LDX.w #$03FE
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
  JSL D8Boss_LoadGfx|$800000
  PLX
  JSL D8Boss_LoadTargetPalettes_Long|$800000 ; live rows: the guard, from the scroll on
  PLB
  RTL
}

; =========================================================

Sprite_D8Boss_Main:
{
  LDA.w SprAction, X
  JSL JumpTableLocal

  dw Manta_RunIntroSeal    ; 0x00
  dw Manta_RunBlowout      ; 0x01
  dw Manta_RunCombat       ; 0x02
  dw Manta_RunSanctuary    ; 0x03
  dw Manta_ActionExplode   ; 0x04 (finale: Mother sinks, heart spawns on Link)
  dw Manta_ActionHold      ; 0x05 (Link held on the Sanctuary Cloud until the essence)
}

Manta_ActionExplode:
{
  JSL Manta_RunFinale_Long|$800000
  RTS
}

Manta_ActionHold:
{
  JSL Manta_RunHold_Long|$800000
  RTS
}

; Long entry for Sprites/Bosses/d8_boss_ground.asm (bank $30).
Manta_SyncOpenSkyFrame_Long:
{
  JSR Manta_SyncOpenSkyFrame
  RTL
}

; =========================================================
; Static 7,168 B room-load VRAM upload ($5000-$5BFF; cell row 7 of the 128x128 sheet is blank and skipped) — 0 mid-fight $2100 writes!
; Called from Sprites/all_sprites.asm Graphics_Transfer (M=8, X=8).

D8Boss_LoadGfx:
{
  PHP
  PHB : PHK : PLB
  SEP #$30
  LDA.b $A0 : CMP.b #$96 : BNE .early_done
  LDA.b $A1 : BNE .early_done
  ; Never mid-frame force-blank ($2100=$80) or overwrite $A6's BG2/OBJ VRAM while
  ; Module07_02 ($10=$07, $11=$02) still has the outgoing room visible ($13 != 0).
  ; Manta_IntroCine_Long .to_fall calls D8Boss_LoadGfx once $13 == 0.
  LDA.b $10 : CMP.b #$07 : BNE .do_load
  LDA.b $11 : CMP.b #$02 : BNE .do_load
  LDA.b $13 : BEQ .do_load
.early_done
  PLB
  PLP
  RTL
.do_load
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

; Loads SP-6 ($7EC4C0/$7EC6C0), SP-3 ($7EC460/$7EC660), SP-0 ($7EC400/$7EC600 odd Mini Gyorgs),
; and BG2 Row 5 ($7EC3A0/$7EC5A0 Solar Mother). Keeps SP-4 ($7EC480/$7EC680) vanilla for Link shadow & Gust Jar.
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
    LDA.l D8Boss_MiniVioletPal, X
    STA.l $7EC400, X
    STA.l $7EC600, X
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
  ; Do not hijack outgoing room scroll during Module07_02 ($10=$07, $11=$02) door fade!
  LDA.b $10 : CMP.w #$0207 : BEQ .done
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

; =========================================================
; Mini Gyorgs + charge flicker (core slot)
; The Solar Mother releases green Mini Gyorgs while Link rides her: mini 0 in phase 1,
; mini 1 too once Manta_Phase2 is set. Each circles Link, swoops at him, costs Link
; a half heart on contact, and pops on one sword hit or one Mirror-reflected orb.

!MiniSt_Rest      = $00 ; Manta_MiniTimer = respawn cooldown
!MiniSt_Circle    = $01
!MiniSt_Swoop     = $02
!MiniSt_Pop       = $03

; Entry/exit M=8, X=8, DBR=$2E. Runs with DBR=$7E inside, so Manta_* WRAM is read with .w
; and Bank $2E tables with .l. Preserves X/Y.
Manta_UpdateMinis:
{
  PHB : PHX : PHY
  LDA.b #$7E : PHA : PLB
  LDY.b #$00
  .loop
    TYX
    LDA.w Manta_Sanctuary : BNE .force_rest
    LDA.w Manta_State+0 : CMP.b #!MState_Dead : BNE .mother_ok
    .force_rest
      STZ.w Manta_MiniState, X
      BRL .next
    .mother_ok
    LDA.w Manta_MiniState, X : BNE .live
      ; Rest: count down, then spawn when the stage allows it.
      LDA.w Manta_MiniTimer, X : BEQ .try_spawn
        DEC.w Manta_MiniTimer, X
        BRL .next
      .try_spawn
      ; Frame-split resting spawn checks by slot parity ((Y ^ $1A) & 1 == 0) to halve calm-phase JSLs.
      TYA : EOR.b $1A : AND.b #$01 : BEQ + : BRL .next : +
      ; Stage gate + spawn point (calm: from the Gale while the Mother is away;
      ; storm: from the Mother while Link rides her). See Manta_MiniMaySpawn_Long.
      JSL Manta_MiniMaySpawn_Long|$800000 : BCC .next
      INC.w Manta_MiniState, X           ; -> !MiniSt_Circle
      LDA.b #120 : STA.w Manta_MiniTimer, X
      TYA : ASL #5 : STA.w Manta_MiniAngle, X ; mini 1 starts half a turn away
      BRA .next
    .live
    CMP.b #!MiniSt_Pop : BNE .flying
      LDA.w Manta_MiniTimer, X : BEQ +
        DEC.w Manta_MiniTimer, X
        BRA .next
      +
      STZ.w Manta_MiniState, X
      LDA.b #180
      LDY.w Manta_Phase2 : BEQ + : LDA.b #240 : +
      TXY
      STA.w Manta_MiniTimer, X
      BRA .next
    .flying
    ; Calm: the Gale's mini (sent while the Mother is away) pops once she is
    ; back (MPat < Exit = 3); no minis while she is here (cast per stage).
    LDY.w Manta_Phase2 : BNE .fly_on
    LDY.w Manta_MPat : CPY.b #$03 : BCS .fly_on
      LDA.b #!MiniSt_Pop : STA.w Manta_MiniState, X
      LDA.b #16 : STA.w Manta_MiniTimer, X
      LDA.b #$05 : STA.w $012E           ; the pop of a burst puff
      TXY
      BRA .next
    .fly_on
    TXY
    CMP.b #!MiniSt_Swoop : BNE .circle
      JSR Manta_MiniSwoopStep
      BRA .hits
    .circle
      ; Frame-split circling orbit/aim math by slot parity ((Y ^ $1A) & 1 == 0);
      ; hit/contact checks (Manta_MiniCheckHits) and OAM drawing remain 60 Hz!
      TYA : EOR.b $1A : AND.b #$01 : BNE .hits
      JSR Manta_MiniCircleStep
    .hits
    JSR Manta_MiniCheckHits
    .next
    INY : CPY.b #$02 : BCS .done
    BRL .loop
  .done
  PLY : PLX : PLB
  RTS
}

; Entry: Y = mini index, DBR=$7E. Runs at 30 Hz per mini (slot-interleaved by (Y ^ $1A) & 1).
; Steps toward Link's center + half (or full on holdoff) Manta orbit offset, then turns into a swoop.
Manta_MiniCircleStep:
{
  ; Query Manta_MiniHoldOff_Long ONCE per step (was 3x/frame!) and cache carry in $05 bit 7.
  JSL Manta_MiniHoldOff_Long|$800000
  LDA.b #$00 : ROR A : STA.b $05
  TYX
  LDA.w Manta_MiniAngle, X : CLC : ADC.b #$02 : AND.b #$3F : STA.w Manta_MiniAngle, X
  TAX
  REP #$20
  LDA.l Manta_OrbitDX, X : JSR Manta_MiniOrbitOffset : CLC : ADC.b $22 : CLC : ADC.w #$0008 : STA.b $00
  LDA.l Manta_OrbitDY, X : JSR Manta_MiniOrbitOffset : CLC : ADC.b $20 : CLC : ADC.w #$000C : STA.b $02
  TYA : AND.w #$00FF : ASL A : TAX
  LDA.b $00 : SEC : SBC.w Manta_MiniX, X : JSR Manta_MiniClamp : STA.b $00
  LDA.b $02 : SEC : SBC.w Manta_MiniY, X : JSR Manta_MiniClamp : STA.b $02
  JSR Manta_MiniMove
  SEP #$20
  TYX
  BIT.b $05 : BMI .wait              ; hold off during spotlights, staggers, or Cloud Pad
  LDA.w Manta_MiniTimer, X : SEC : SBC.b #$02 : BCC .swoop
    STA.w Manta_MiniTimer, X
  .wait
    RTS
  .swoop
  INC.w Manta_MiniState, X           ; -> !MiniSt_Swoop
  LDA.b #36 : STA.w Manta_MiniTimer, X
  ; Aim at Link: 3 px/f per axis unless already within 8 px on that axis.
  TYA : ASL A : TAX
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.w Manta_MiniX, X : JSR Manta_MiniAim : STA.w Manta_MiniVX, X
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.w Manta_MiniY, X : JSR Manta_MiniAim : STA.w Manta_MiniVY, X
  ORA.w Manta_MiniVX, X : BNE +
    LDA.w #$0003 : STA.w Manta_MiniVY, X
  +
  SEP #$20
  RTS
}

; M=16, DBR=$7E, $05 bit 7 = cached Manta_MiniHoldOff_Long (0 = half orbit, $80 = full orbit).
; A = orbit table byte (signed) -> sign-extended 16-bit offset. Preserves X/Y.
Manta_MiniOrbitOffset:
{
  JSR Manta_DrawSext8
  BIT.b $04 : BMI .out
    CMP.w #$8000 : ROR A
  .out
  RTS
}

; M=16 in/out: sign-extends low byte of A to 16-bit. Preserves X, Y.
Manta_DrawSext8:
  AND.w #$00FF : EOR.w #$0080 : SEC : SBC.w #$0080
  RTS

; M=16. A = signed delta -> clamped to [-3, +3] (1.5 px/f avg at 30 Hz).
Manta_MiniClamp:
{
  BMI .neg
    CMP.w #$0004 : BCC .ok
    LDA.w #$0003
    .ok
    RTS
  .neg
    CMP.w #$FFFD : BCS .ok
    LDA.w #$FFFD
    RTS
}

; M=16. A = signed delta -> -3 / 0 / +3 (0 within 8 px).
Manta_MiniAim:
{
  BMI .neg
    CMP.w #$0008 : BCC .zero
    LDA.w #$0003 : RTS
  .neg
    CMP.w #$FFF9 : BCS .zero
    LDA.w #$FFFD : RTS
  .zero
  LDA.w #$0000
  RTS
}

; M=16, DBR=$7E, X = mini word index. Adds $00/$02 to Manta_MiniX/Y. Carry set if the mini left the viewport.
Manta_MiniMove:
{
  LDA.b $00 : CLC : ADC.w Manta_MiniX, X : STA.w Manta_MiniX, X
  LDA.b $02 : CLC : ADC.w Manta_MiniY, X : STA.w Manta_MiniY, X
  SEC : SBC.w Manta_OriginY : CMP.w #$00E0 : BCS .out
  LDA.w Manta_MiniX, X : SEC : SBC.w Manta_OriginX : CMP.w #$0100
  .out
  RTS
}

; Entry: Y = mini index, DBR=$7E. Moves by Manta_MiniVX/VY; back to circling on timeout or leaving the viewport.
Manta_MiniSwoopStep:
{
  JSL Manta_MiniHoldOff_Long|$800000 : BCC +
    TYX : BRA .end_swoop               ; cancel swoop immediately on spotlight, stagger, or Cloud Pad
  +
  TYA : ASL A : TAX
  REP #$20
  LDA.w Manta_MiniVX, X : STA.b $00
  LDA.w Manta_MiniVY, X : STA.b $02
  JSR Manta_MiniMove
  SEP #$20
  TYX
  BCS .end_swoop
  LDA.w Manta_MiniTimer, X : BEQ .end_swoop
    DEC.w Manta_MiniTimer, X
    RTS
  .end_swoop
  DEC.w Manta_MiniState, X           ; -> !MiniSt_Circle
  LDA.b #70
  LDY.w Manta_Phase2 : BEQ + : LDA.b #95 : +
  TXY
  STA.w Manta_MiniTimer, X
  RTS
}

; Entry: Y = mini index, DBR=$7E. Link contact, sword hit, Mirror-reflected orb hit.
Manta_MiniCheckHits:
{
  ; Gust Jar inhaling: a mini inside the jar's cone is dragged 3 px/f to the
  ; nozzle and swallowed there (popped, same respawn as a sword hit). While it
  ; is pulled it neither hurts Link nor takes the other hits this frame.
  LDA.w !Manta_GustState : CMP.b #$01 : BNE .no_gust
    TYA : ASL A : TAX
    REP #$20
    LDA.w Manta_MiniX, X : SEC : SBC.b $22 : SEC : SBC.w #$0008 : STA.b $00
    LDA.w Manta_MiniY, X : SEC : SBC.b $20 : SEC : SBC.w #$000C : STA.b $02
    SEP #$20
    JSR Manta_InGustCone : BCC .no_gust
    REP #$20
    LDA.b $00 : JSR Manta_MiniAbs : CMP.w #16 : BCS .pull
    LDA.b $02 : JSR Manta_MiniAbs : CMP.w #16 : BCS .pull
      BRL .pop
    .pull
    LDA.b $00 : EOR.w #$FFFF : INC A : JSR Manta_MiniAim : STA.b $04
    LDA.b $02 : EOR.w #$FFFF : INC A : JSR Manta_MiniAim : STA.b $02
    LDA.b $04 : STA.b $00
    JSR Manta_MiniMove
    SEP #$20
    RTS
  .no_gust

  TYA : ASL A : TAX
  REP #$20
  LDA.w Manta_MiniX, X : STA.b $00
  LDA.w Manta_MiniY, X : STA.b $02

  ; Contact with Link's body center, past the mini's launch grace (bank $73).
  JSL Manta_MiniContact_Long|$800000 : BCC .no_contact
    SEP #$20
    ; Sprite_AttemptDamageToPlayerPlusRecoil may use $00-$0F: skip the other checks this frame.
    PHY : PHB : PHK : PLB              ; damage call runs with DBR=$2E like the orb hits
    LDA.b #$01 : JSR Manta_HurtLinkClass ; half heart
    PLB : PLY
    RTS
  .no_contact

  ; Sword tip (same point as Manta_CheckSwordAndContact): within the mini's
  ; drawn radius + slack (d8_boss.asm hitbox convention).
  SEP #$20
  LDA.b $3C : ORA.w $037A : BEQ .no_sword
    LDA.b $2F : AND.b #$06 : TAX
    REP #$20
    LDA.b $22 : CLC : ADC.w #$0008 : CLC : ADC.l Manta_SwordOffX, X : SEC : SBC.b $00 : JSR Manta_MiniAbs
    CMP.w #!Manta_MiniR+!Manta_Slack : BCS .no_sword_16
    LDA.b $20 : CLC : ADC.w #$000C : CLC : ADC.l Manta_SwordOffY, X : SEC : SBC.b $02 : JSR Manta_MiniAbs
    CMP.w #!Manta_MiniR+!Manta_Slack : BCC .pop
    .no_sword_16
    SEP #$20
  .no_sword

  ; Mirror-reflected orbs: the two drawn radii touching.
  LDX.b #$00
  .orb
    LDA.w Manta_OrbState, X : CMP.b #$02 : BNE .orb_next
    STX.b $04
    TXA : ASL A : TAX
    REP #$20
    LDA.w Manta_OrbX, X : SEC : SBC.b $00 : JSR Manta_MiniAbs
    CMP.w #!Manta_MiniR+!Manta_OrbR : BCS .orb_miss
    LDA.w Manta_OrbY, X : SEC : SBC.b $02 : JSR Manta_MiniAbs
    CMP.w #!Manta_MiniR+!Manta_OrbR : BCS .orb_miss
      SEP #$20
      LDX.b $04
      STZ.w Manta_OrbState, X
      BRA .pop
    .orb_miss
    SEP #$20
    LDX.b $04
    .orb_next
    INX : CPX.b #$03 : BCC .orb
  RTS

  .pop
  SEP #$20
  TYX
  LDA.b #!MiniSt_Pop : STA.w Manta_MiniState, X
  LDA.b #16 : STA.w Manta_MiniTimer, X
  LDA.b #$05 : STA.w $012E             ; same pop as a burst Cloud Armor puff
  RTS
}

; M=16. A = |A|.
Manta_MiniAbs:
{
  BPL + : EOR.w #$FFFF : INC A : +
  RTS
}

; Draws Mini Gyorgs (3 OAM each: 16x16 $60+c, 8x8 $62+c at +16,0, 16x16 $71+c at +8,+8; c = 0/3/6)
; and their pop puffs (at most 2x3 = 6 pieces) into the boss's own OAM block ($0D runs on).
; A mini about to swoop flashes (Manta_MiniProps_Long). Region C stays free for Link's items.
; Entry/exit M=8, X=8, DBR=$2E. Preserves X/Y.
Manta_DrawMinisAndCharge:
{
  PHX : PHY
  LDY.b #$00
  .mini
    TYX
    LDA.l Manta_MiniState, X : BNE + : BRL .mini_next : +
    STA.b $0A
    TYA : ASL A : TAX
    REP #$20
    LDA.l Manta_MiniX, X : SEC : SBC.b $E2 : SEC : SBC.w #12 : STA.b $04
    LDA.l Manta_MiniY, X : SEC : SBC.b $E8 : SEC : SBC.w #12 : STA.b $06
    SEP #$20
    LDA.b $0A : CMP.b #!MiniSt_Pop : BNE .body
      ; Pop: one cloud puff over the center (prio 2 so Region A never punches a BG2 hole through Link).
      LDA.b #$04 : JSR Manta_MiniNudge
      LDA.b #$27 : STA.b $0C
      LDA.b #!MTile_PuffB : JSR Manta_MiniEmit16
      BRA .mini_next
    .body
    JSL Manta_MiniProps_Long|$800000 : BCC .mini_next ; blinks before the swoop
    STA.b $0C
    LDA.b $1A : LSR #3 : AND.b #$03 : TAX
    LDA.w Manta_MiniFlapCol, X : STA.b $0A
    CLC : ADC.b #!MTile_MiniA : JSR Manta_MiniEmit16
    REP #$20 : LDA.b $04 : CLC : ADC.w #16 : STA.b $04 : SEP #$20
    STZ.b $09
    LDA.b $0A : CLC : ADC.b #!MTile_MiniA+$02 : STA.b $08
    PHY : JSR Manta_EmitOamSized : PLY
    REP #$20 : LDA.b $04 : SEC : SBC.w #16 : STA.b $04 : SEP #$20
    LDA.b #$08 : JSR Manta_MiniNudge
    LDA.b $0A : CLC : ADC.b #!MTile_MiniA+$11 : JSR Manta_MiniEmit16
    .mini_next
    INY : CPY.b #$02 : BCS + : BRL .mini : +

  PLY : PLX
  RTS
}

; M=8. A = tile: emits a 16x16 piece at $04/$06 with props $0C. Preserves Y.
Manta_MiniEmit16:
{
  STA.b $08
  LDA.b #$02 : STA.b $09
  PHY : JSR Manta_EmitOamSized : PLY
  RTS
}

; M=8. A = n: $04 += n, $06 += n.
Manta_MiniNudge:
{
  REP #$20
  AND.w #$00FF : PHA
  CLC : ADC.b $04 : STA.b $04
  PLA : CLC : ADC.b $06 : STA.b $06
  SEP #$20
  RTS
}

Manta_MiniFlapCol:  db $00, $03, $06, $03 ; mini_a / mini_b / mini_c / mini_b wing flap

; Compact cloud-puff lookup tables (read with .w under DBR=$2E by d8_boss_draw.asm).
Manta_PuffCountTab: db $00, $01, $01, $02, $01, $02, $02, $03
Manta_PuffSlotBit:  db $01, $02, $04, $01, $02, $04
Manta_PuffBaseX:    db -10, 10,  0, -7,  7,  0
Manta_PuffBaseY:    db -24, -24, -18, -12, -12, -6
Manta_PuffBob:      db -2,  0,  2,  0, -2 ; 4-phase gentle breathing flutter: dx=[p], dy=[p+1]
Manta_FaceOffY:     db -22, -10            ; Option A face/head Y anchor (Mother -22, Gale -10)
Manta_DomeCrownDX:  db -5, -4, -5, -6
Manta_DomeCrownDY:  db -1, -2, -1,  0
Manta_DomeBillowDX: db  5,  4,  5,  6
Manta_DomeBillowDY: db  1,  0,  1,  2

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

; Odd Mini Gyorgs (SP-0): the Gale row with violet at 12-15 (the minis' colours),
; so the swarm mixes green and violet (scawful 2026-12-01: "F") without clobbering SP-4 (Link shadow + Gust Jar).
D8Boss_MiniVioletPal:
  incbin "d8_gyorg_obj_mini_violet_sp4.pal"
D8Boss_MiniVioletPalEnd:
assert D8Boss_MiniVioletPalEnd-D8Boss_MiniVioletPal == $0020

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
