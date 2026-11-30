; =========================================================
; Twin Cloud Mantas ground rule + Sanctuary Cloud finale helpers (bank $6B,
; Post-Beta-1 slice in Oracle_main.asm, before $6BC000).
; Long entries (JSL from Sprites/Bosses/d8_boss_draw.asm, bank $2E, DBR=$2E).
; DBR stays the caller's $2E, so .w operands are WRAM $0000-$1FFF; $7E/$7F use .l.
; Lives here because the bank $2E slots and bank $30 are full.
; =========================================================

; ---------------------------------------------------------
; Ground rule helpers. Room $0096 collision (Map A $7F2000 / Map B $7F3000)
; is all pit ($20). While Link is carried, a 4x4-tile floor patch ($00)
; follows him; open sky is a native pit fall. M=8 X=8 on entry and exit.
; ---------------------------------------------------------

; Writes the 4x4 floor patch at Link's feet and remembers its offset.
Manta_WriteGroundBlock:
{
  PHX
  REP #$30
  LDA.b $20 : CLC : ADC.w #$0004 : AND.w #$01F8 : ASL #3 : STA.b $0E
  LDA.b $22 : SEC : SBC.w #$0004 : AND.w #$01FF : LSR #3
  CLC : ADC.b $0E : STA.l Manta_GroundBlk
  TAX
  LDA.w #$0000
  JSR Manta_FillBlock4x4
  SEP #$30
  PLX
  RTL
}

; Restores the last floor patch to pit. M=8 X=8.
Manta_RestoreGroundBlock:
{
  PHX
  REP #$30
  LDA.l Manta_GroundBlk : CMP.w #$FFFF : BEQ .none
    TAX
    LDA.w #$2020
    JSR Manta_FillBlock4x4
    LDA.w #$FFFF : STA.l Manta_GroundBlk
  .none
  SEP #$30
  PLX
  RTL
}

; M=16 X=16, A = tile pair, X = top-left offset ($0000..$0F3C). Clobbers X.
Manta_FillBlock4x4:
{
  CPX.w #$0F3C : BCS .out
  STA.l $7F2000, X : STA.l $7F2002, X : STA.l $7F3000, X : STA.l $7F3002, X
  STA.l $7F2040, X : STA.l $7F2042, X : STA.l $7F3040, X : STA.l $7F3042, X
  STA.l $7F2080, X : STA.l $7F2082, X : STA.l $7F3080, X : STA.l $7F3082, X
  STA.l $7F20C0, X : STA.l $7F20C2, X : STA.l $7F30C0, X : STA.l $7F30C2, X
  .out
  RTS
}

; Both Mantas are down: the 64x32 Sanctuary Cloud becomes Link's only ground.
; Floor = 8 columns x 4 rows under the cloud art (X-24..X+40, Y+8..Y+40).
Manta_RaiseSanctuaryIsland:
{
  PHX
  JSL Manta_FxGolden|$800000
  JSL Manta_RestoreGroundBlock|$800000
  REP #$30
  LDA.b $22 : STA.l Manta_IslandX
  LDA.b $20 : STA.l Manta_IslandY
  LDA.b $20 : CLC : ADC.w #$0008 : AND.w #$01F8 : ASL #3 : STA.b $0E
  LDA.b $22 : SEC : SBC.w #$0018 : AND.w #$01FF : LSR #3
  CLC : ADC.b $0E : TAX
  LDA.w #$0000
  PHX : JSR Manta_FillBlock4x4 : PLX
  INX #4
  JSR Manta_FillBlock4x4
  SEP #$30
  PLX
  RTL
}

; Holds Link on the island during the finale (no input, no drift). M=8 X=8.
Manta_PinLinkToIsland:
{
  JSL BossFx_Tick|$800000
  JSL BossKit_FrameEnd|$800000                 ; finale booms set BossKit_Quake
  REP #$20
  LDA.l Manta_IslandX : STA.b $22
  LDA.l Manta_IslandY : STA.b $20
  SEP #$20
  LDA.b #$01 : STA.w $02E4
  RTL
}

; After a fall, put Link back on the first living carrier (Mother, Gale, pad)
; with a short drop-in hop. M=8 X=8.
; Mother director patterns (see Manta_Director_Long)
!MPat_Glide  = 0
!MPat_Sweep  = 1
!MPat_Tell   = 2
!MPat_Exit   = 3
!MPat_Away   = 4
!MPat_Return = 5

Manta_RespawnOnCarrier:
{
  LDA.l Manta_MPat : CMP.b #!MPat_Exit : BCS .gale ; the Mother is leaving or away
  LDA.l Manta_HP+0 : BEQ .gale
    REP #$20
    LDA.l Manta_X+0 : SEC : SBC.w #$0008 : STA.b $22
    LDA.l Manta_Y+0 : SEC : SBC.w #$0010 : STA.b $20
    BRA .hop
  .gale
  LDA.l Manta_HP+1 : BEQ .pad
    REP #$20
    LDA.l Manta_X+2 : SEC : SBC.w #$0008 : STA.b $22
    LDA.l Manta_Y+2 : SEC : SBC.w #$0010 : STA.b $20
    BRA .hop
  .pad
  REP #$20
  LDA.l Manta_CloudPadX : SEC : SBC.w #$0008 : STA.b $22
  LDA.l Manta_CloudPadY : SEC : SBC.w #$000C : STA.b $20
  .hop
  SEP #$20
  STZ.b $24                            ; set down on the back (no hop: a hop could land in open sky)
  LDA.b #$3C : STA.w $031F
  RTL
}

; Vanilla Explode_VerifyPrizing .not_agahnim heart container, spawned at Link.
Manta_SpawnHeartOnLink:
{
  LDA.b $22 : STA.w SprX, X
  LDA.b $23 : STA.w SprXH, X
  LDA.b $20 : STA.w SprY, X
  LDA.b $21 : STA.w SprYH, X
  LDA.b #$EA
  LDY.b #$0E
  JSL Sprite_SpawnDynamically_slot_limited : BMI .fail
  JSL Sprite_SetSpawnedCoordinates
  LDA.b #$20 : STA.w $0F80, Y
  LDA.b $EE : STA.w $0F20, Y
  LDA.b #$02
  CPY.b #$09 : BEQ +
    LDA.b #$06
  +
  STA.w $0D90, Y
  LDA.b $02 : CLC : ADC.b #$03 : STA.w $0D00, Y
  LDA.b $03 : ADC.b #$00 : STA.w $0D20, Y
  .fail
  RTL
}

; Action 4: the defeated Solar Mother flickers and sinks through the cloud sea
; under booms and a quake; Link stays on the Sanctuary Cloud. At the end the
; heart container drops onto Link (vanilla Explode_VerifyPrizing spawn).
Manta_RunFinale_Long:
{
  JSL Manta_PinLinkToIsland|$800000
  REP #$20
  LDA.l Manta_Y+0 : INC A : STA.l Manta_Y+0
  SEP #$20
  ; Mother visible while BlowTimer >= 64, flickers to 24, then gone.
  LDA.b #$01 : STA.l Manta_Sanctuary
  LDA.l Manta_BlowTimer : CMP.b #64 : BCS .show
  CMP.b #24 : BCC .hidden
  LDA.b $1A : AND.b #$02 : BEQ .hidden
  .show
    LDA.b #$02 : STA.l Manta_Sanctuary
  .hidden
  JSL Manta_SyncOpenSkyFrame_Long|$800000
  LDA.l Manta_BlowTimer : CMP.b #40 : BCC .quiet
    LDA.b $1A : AND.b #$07 : BNE .quiet
      LDA.b #$0C : STA.w $012E
      LDA.b #$08 : STA.l BossKit_Quake
  .quiet
  LDA.l Manta_BlowTimer : BEQ .heart
    DEC : STA.l Manta_BlowTimer
    RTL
  .heart
  LDA.b #$01 : STA.l Manta_Sanctuary
  STZ.w $02E4                          ; vanilla releases Link when the heart spawns
  JSL BossFx_Release|$800000                   ; sky stays gold; HDMA ch6 + mosaic off before the ceremony
  LDA.b #$00 : STA.l BossKit_Quake     ; no quake ticker after this: drop any shake offset
  STZ.w $011A : STZ.w $011B : STZ.w $011C : STZ.w $011D
  JSL Manta_SpawnHeartOnLink|$800000
  LDA.b #$05 : STA.w SprAction, X      ; !MACT_Hold
  RTL
}


; Action 5: Link waits on the Sanctuary Cloud while the heart and the falling
; 8th Essence (aimed at Link, Dungeons/sky_d8_award.asm) land on him. Once the
; essence is owned the native ceremony draws the cloud; BG2 (the Mother's
; layer) is switched off so the native scroll cannot bring her back.
Manta_RunHold_Long:
{
  JSL Manta_SyncOpenSkyFrame_Long|$800000
  LDA.l Crystals : AND.b #!Crystal_D8_Sky : BNE .done
    REP #$20
    LDA.l Manta_IslandX : STA.b $22
    LDA.l Manta_IslandY : STA.b $20
    SEP #$20
    ; The native drop point (dungeon camera + fixed offset, $09:8C42) is open
    ; sky in $0096. Keep the falling 8th Essence (ancilla $29) over Link so it
    ; lands on him on the Sanctuary Cloud.
    PHX
    LDX.b #$09
    .find_prize
      LDA.w $0C4A, X : CMP.b #$29 : BEQ .aim_prize
      DEX : BPL .find_prize
    BRA .aimed
    .aim_prize
      LDA.b $20 : CLC : ADC.b #$04 : STA.w $0BFA, X
      LDA.b $21 : ADC.b #$00 : STA.w $0C0E, X
      LDA.b $22 : STA.w $0C04, X
      LDA.b $23 : STA.w $0C18, X
    .aimed
    PLX
    RTL
  .done
  LDA.b $1C : AND.b #$FD : STA.b $1C
  LDA.b $1D : AND.b #$FD : STA.b $1D
  STZ.w SprState, X
  RTL
}

; Boss theme: Sky Mother (UW song $0A, !D8Boss_Song in d8_boss.asm).
; $0136 is nonzero once the underworld song bank is loaded; with another
; bank the SPC driver hangs (kydreeok.asm), so keep the current song then.
Manta_StartBossTheme:
{
  LDA.w $0136 : BEQ .keep_song
  LDA.w $0133 : CMP.b #$0A : BEQ .keep_song
    LDA.b #$0A : STA.w $012C
  .keep_song
  RTL
}

; Plunge for the 8th Essence ceremony (Dungeons/sky_d8_eighth_essence.asm
; phase 4, JSL from bank $6A). Phase 4 setup (first plunge frame). M=8, X=8, DBR=$00.
; Snapshots color math for SkyD8_RestoreColorMath and floors Link's fall column
; in both collision maps, so the fall never trips the pit damage of room $0096.
SkyD8_PlungeInit:
{
  LDA.b $99 : STA.l SkyD8_Saved99
  LDA.b $9A : STA.l SkyD8_Saved9A
  LDA.b $9C : STA.l SkyD8_Saved9C
  LDA.b $9D : STA.l SkyD8_Saved9D
  LDA.b $9E : STA.l SkyD8_Saved9E
  LDA.b #$01 : STA.l SkyD8_FlashSaved
  STA.w $02E4                           ; Link stays frozen through the fall
  REP #$30
  LDA.b $22 : CLC : ADC.w #$0008 : AND.w #$01FF
  LSR #3 : DEC #2 : AND.w #$003F : TAX  ; 4 columns from Link's center - 2
  LDY.w #$0040                          ; 64 rows
  .row
    LDA.w #$0000
    STA.l $7F2000, X : STA.l $7F2002, X
    STA.l $7F3000, X : STA.l $7F3002, X
    TXA : CLC : ADC.w #$0040 : TAX
    DEY : BNE .row
  SEP #$30
  RTL
}

; One plunge frame (timer 1..!SkyD8_PlungeFrames). M=8, X=8, DBR=$00.
;   t  8..   cloud pieces drift apart and flicker out (SkyD8_DrawSanctuaryCloud)
;   t 24..   Link leaps and tumbles down (facing cycles), speed ramps to 6 px/f;
;            he hides once below screen Y 200
;   t 40..   fixed color added to the black backdrop: it deepens to ocean blue
;   t 80..   brightness 15 -> 1, then .plunging hands over to stage 8
SkyD8_PlungeStep:
{
  LDA.l SkyD8_RingTimer
  CMP.b #24 : BCC .color
  BNE .fall
    LDA.b #$20 : STA.w $012E            ; SFX2.20 leap
  .fall
  LDA.l SkyD8_RingTimer : SEC : SBC.b #24 : LSR #3
  CMP.b #$06 : BCC + : LDA.b #$06 : +
  REP #$20
  AND.w #$00FF : CLC : ADC.b $20 : STA.b $20
  SEC : SBC.b $E8 : CMP.w #200
  SEP #$20
  BCC .tumble
    LDA.b #$0C : STA.b $4B              ; Link invisible below the frame
  .tumble
  LDA.l SkyD8_RingTimer : LSR #2 : AND.b #$03 : TAX
  LDA.l SkyD8_TumbleDir, X : STA.b $2F

  .color
  LDA.l SkyD8_RingTimer : SEC : SBC.b #40 : BCC .bright
  LSR : CMP.b #$1F : BCC + : LDA.b #$1F : +
  ; The crystal cutscene leaves the backdrop black: add fixed color to the
  ; backdrop only, so the void deepens into ocean blue under the falling Link.
  PHA
  LDA.l SkyD8_Saved99 : AND.b #$FD : STA.b $99 ; fixed color as the math source
  LDA.b #$20 : STA.b $9A                       ; add to the backdrop only
  LDA.b #$20 : STA.b $9C                       ; red 0
  PLA
  PHA : LSR #2 : ORA.b #$40 : STA.b $9D        ; green k/4
  PLA : ORA.b #$80 : STA.b $9E                 ; blue k

  .bright
  LDA.l SkyD8_RingTimer : SEC : SBC.b #80 : BCC .done
  EOR.b #$FF : SEC : ADC.b #$0F                ; 15 - (t - 80)
  BEQ + : BPL ++ : + : LDA.b #$01 : ++
  STA.b $13
  .done
  RTL
}

SkyD8_TumbleDir:
  db $02, $04, $00, $06                 ; down, left, up, right

; ---------------------------------------------------------
; Fight look (BossFx, Sprites/Bosses/boss_fx.asm). Stage in BossFx_HostStage:
;   0  not started (room load / release)
;   1  calm: sky wind wave 2 px
;   2  storm: the first Manta is down (Manta_Phase2). Mosaic pulse, quake,
;      lightning; the sky seeks to storm colours and the wave grows to 6 px.
;      Ambient lightning flashes the sky white twice every 256 frames.
;   3  golden: both down. The wave settles, the sky seeks to golden hour.
; Sky = BG palette row 7 colours 1-3 (CGRAM 113-115, Dungeons/sky_room_sky.asm).
; ---------------------------------------------------------

!Manta_SkyCgram = 113

; End of Manta_RunCombat (action 2). M=8 X=8, X = boss slot.
Manta_FxCombat_Long:
{
  LDA.l BossFx_HostStage : BNE .started
    JSL BossKit_Reset|$800000                  ; quake/meter may hold another fight's bytes
    LDA.b #$00 : STA.l Manta_BoltTmr : STA.l Manta_VortexTmr : STA.l Manta_EclTmr
    LDA.b #60  : STA.l Manta_BoltCool
    LDA.b #150 : STA.l Manta_EclCool     ; first eclipse ~5 s in
    PHY
    LDA.b #$02 : LDY.b #$01
    JSL BossFx_WaveStart|$800000               ; carry clear = ch6 busy: fight goes on without the wave
    PLY
    LDA.b #$01 : STA.l BossFx_HostStage
  .started
  CMP.b #$01 : BNE .storm
    LDA.l Manta_Phase2 : BNE .turn
    PHY
    JSR Manta_EclipseStep
    PLY
    BRA .tick
  .turn
    JSR Manta_EclipseAbort
    ; Storm turn.
    LDA.b #$02 : STA.l BossFx_HostStage
    LDA.b #$06 : JSL BossFx_MosaicPulse|$800000
    PHY
    LDA.b #Manta_StormSky>>0  : STA.b $00
    LDA.b #Manta_StormSky>>8  : STA.b $01
    LDA.b #Manta_StormSky>>16 : STA.b $02
    LDA.b #$03 : STA.b $03
    LDA.b #!Manta_SkyCgram : LDY.b #$03
    JSL BossFx_PalSeek|$800000
    LDA.b #$06 : LDY.b #$02
    JSL BossFx_WaveSet|$800000
    PLY
    LDA.b #$26 : STA.w $012F           ; SFX3.26 lightning
    LDA.b #$28 : STA.l BossKit_Quake
    LDA.b #150 : STA.l Manta_VortexCool  ; first vortex ~5 s into the storm
    BRA .tick
  .storm
  CMP.b #$02 : BNE .tick
  JSR Manta_VortexStep
  LDA.l Manta_VortexTmr : BNE .tick    ; no strikes or lightning inside a vortex
  JSR Manta_BoltStep
  ; Ambient lightning (no marker, no damage) once the storm colours have
  ; settled and no strike is live.
  LDA.l Manta_BoltTmr : BNE .tick
  LDA.l BossFx_PalCount : BNE .tick
  LDA.b $1A : BEQ .flash
  CMP.b #$A0 : BNE .tick
  .flash
    JSR Manta_SkyFlash
  .tick
  JSL BossFx_Tick|$800000
  JSL BossKit_FrameEnd|$800000                 ; quake ticker + load meter (D8 set Quake but never ran it)
  RTL
}

; Both Mantas down (Manta_RaiseSanctuaryIsland). M=8 X=8.
Manta_FxGolden:
{
  PHY
  JSR Manta_EclipseAbort
  LDA.b #$00 : STA.l Manta_BoltTmr
  LDA.b #$03 : STA.l BossFx_HostStage
  LDA.l Manta_VortexTmr : BEQ +
    LDA.b #$00 : STA.l Manta_VortexTmr
    LDA.b #$05 : STA.w $012D           ; SFX1.05: the vortex wind stops
  +
  LDA.b #$00 : LDY.b #$01
  JSL BossFx_WaveSet|$800000
  LDA.b #$00 : LDY.b #$01
  JSL BossFx_ShearSet|$800000
  LDA.b #$00 : JSL BossFx_DriftSet|$800000
  LDA.b #Manta_GoldenSky>>0  : STA.b $00
  LDA.b #Manta_GoldenSky>>8  : STA.b $01
  LDA.b #Manta_GoldenSky>>16 : STA.b $02
  LDA.b #$02 : STA.b $03
  LDA.b #!Manta_SkyCgram : LDY.b #$03
  JSL BossFx_PalSeek|$800000
  PLY
  RTL
}

; Sky goes white and decays back to the storm colours; thunder + small quake. M=8 X=8.
Manta_SkyFlash:
{
  PHY
  LDA.b #Manta_StormSky>>0  : STA.b $00
  LDA.b #Manta_StormSky>>8  : STA.b $01
  LDA.b #Manta_StormSky>>16 : STA.b $02
  LDA.b #$01 : STA.b $03
  LDA.b #!Manta_SkyCgram : LDY.b #$03
  JSL BossFx_PalSeek|$800000
  PLY
  LDA.b #$01 : JSL BossFx_PalFlash|$800000
  LDA.b #$26 : STA.w $012F             ; SFX3.26 lightning
  LDA.b #$0C : STA.l BossKit_Quake
  RTS
}

; ---------------------------------------------------------
; Mother director (combat): runs after both Manta ticks (Manta_RunCombat) and
; gives the Mother a pattern instead of one endless orbit. Both Mantas are
; eased toward their targets with a speed cap, so every change of pattern is
; smooth and Link's ride carry (frame delta) stays exact.
;   glide   360-487 f: today's orbit (the tick's position is the target)
;   sweep   256 f: wide passes across the arena, 3 px/f cap
;   tell     90 f: she stops, rumbles; the Gale comes alongside on the far
;                  side (a 4 px gap: Link can walk across)
;   exit     she speeds up (1 -> 4 px/f) and flies off her near side
;   away    480 f: parked off screen, no attacks; the Gale (or the cloud pad)
;                  is the only ground. Link left on her back falls.
;   return   she flies in from the other side to the arena centre (3 px/f)
; Every 2nd glide ends in a departure, only in the calm stage with the Gale up;
; the storm turn (one Manta down) calls her back at once. While an eclipse is
; live she hovers, and she braces (hovers) through a storm vortex so the push
; works against a still carrier. During tell/exit/away/return she cannot
; charge or stagger.
; ---------------------------------------------------------

; M=8 X=8, X = boss slot, DBR=$2E. Keeps X/Y.
Manta_Director_Long:
{
  PHX : PHY
  LDA.l BossFx_HostStage : BNE .run
    ; First combat frame: start from where the Mantas are.
    REP #$20
    LDA.l Manta_X+0 : STA.l Manta_MPosX
    LDA.l Manta_Y+0 : STA.l Manta_MPosY
    LDA.l Manta_X+2 : STA.l Manta_GPosX
    LDA.l Manta_Y+2 : STA.l Manta_GPosY
    LDA.w #300 : STA.l Manta_MPatTmr
    SEP #$20
    LDA.b #!MPat_Glide : STA.l Manta_MPat
    LDA.b #$00 : STA.l Manta_MCycle
  .run
  LDA.l Manta_HP+0 : BEQ .gale          ; dead: the room hides her BG2
  JSR Manta_MotherPattern               ; $00/$02 target, $04 cap
  LDX.b #$00
  JSR Manta_EaseTo
  .gale
  LDA.l Manta_HP+1 : BEQ .out
  JSR Manta_GaleTarget
  LDX.b #$04
  JSR Manta_EaseTo
  .out
  PLY : PLX
  RTL
}

; $00/$02 = target (world), $04 = cap (px/f, word). X = 0 (Mother) or 4 (Gale).
; Moves Manta_MPos/GPos and writes Manta_X/Y (word index X/2). M=8 in/out.
Manta_EaseTo:
{
  REP #$20
  LDA.b $00 : SEC : SBC.l Manta_MPosX, X : JSR Manta_CapDelta
  CLC : ADC.l Manta_MPosX, X : STA.l Manta_MPosX, X : STA.b $06
  LDA.b $02 : SEC : SBC.l Manta_MPosY, X : JSR Manta_CapDelta
  CLC : ADC.l Manta_MPosY, X : STA.l Manta_MPosY, X : STA.b $08
  TXA : LSR A : TAX
  LDA.b $06 : STA.l Manta_X, X
  LDA.b $08 : STA.l Manta_Y, X
  SEP #$20
  RTS
}

; M=16: A = signed delta, clamped to +-$04.
Manta_CapDelta:
{
  BMI .neg
    CMP.b $04 : BCC + : LDA.b $04 : +
    RTS
  .neg
  EOR.w #$FFFF : INC A
  CMP.b $04 : BCC + : LDA.b $04 : +
  EOR.w #$FFFF : INC A
  RTS
}

; Out: $00/$02 = Mother target, $04 = cap. M=8 in/out.
Manta_MotherPattern:
{
  REP #$20
  LDA.l Manta_X+0 : STA.b $00           ; default: the tick's orbit position
  LDA.l Manta_Y+0 : STA.b $02
  LDA.w #$0002 : STA.b $04
  SEP #$20
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BCC .free
    ; Leaving, away or returning: no charge, no stagger, no orbs.
    LDA.b #$00 : STA.l Manta_State+0
    LDA.b #60 : STA.l Manta_Timer+0
    ; One Manta down (storm turn): come back now.
    LDA.l Manta_Phase2 : BEQ .free
    LDA.l Manta_MPat : CMP.b #!MPat_Away : BNE .free
      JSR Manta_MotherStartReturn
  .free
  LDA.l Manta_MPat : ASL A : TAX
  JMP (Manta_MPatJump, X)
}
Manta_MPatJump:
  dw Manta_MPat_Glide, Manta_MPat_Sweep, Manta_MPat_Tell
  dw Manta_MPat_Exit, Manta_MPat_Away, Manta_MPat_Return

; Target = where she is (hover). M=8.
Manta_MotherHold:
{
  REP #$20
  LDA.l Manta_MPosX : STA.b $00
  LDA.l Manta_MPosY : STA.b $02
  SEP #$20
  RTS
}

; Z set when the pattern timer just ran out.
Manta_MPatCount:
{
  REP #$20
  LDA.l Manta_MPatTmr : BEQ +
    DEC A : STA.l Manta_MPatTmr
  +
  SEP #$20
  RTS
}

Manta_MPat_Glide:
{
  LDA.l Manta_EclTmr : ORA.l Manta_VortexTmr : BEQ + ; she braces for an eclipse or a vortex
    JMP Manta_MotherHold
  +
  JSR Manta_MPatCount : BEQ + : RTS : +
  LDA.l Manta_MCycle : INC A : STA.l Manta_MCycle
  LDA.l Manta_Phase2 : BNE .sweep       ; storm: she stays
  LDA.l Manta_HP+1 : BEQ .sweep         ; no Gale to stand on
  LDA.l Manta_State+0 : BNE .sweep      ; busy (charge/stagger/hurt)
  LDA.l Manta_MCycle : AND.b #$01 : BEQ .sweep
    ; Depart: leave by the near side; the Gale comes up on the far side.
    LDA.b #$00 : STA.l Manta_MSide
    REP #$20
    LDA.l Manta_MPosX : SEC : SBC.l Manta_OriginX : CMP.w #$0080
    SEP #$20
    BCS +
      LDA.b #$01 : STA.l Manta_MSide
    +
    LDA.b #!MPat_Tell : STA.l Manta_MPat
    REP #$20 : LDA.w #90 : STA.l Manta_MPatTmr : SEP #$20
    LDA.b #$2D : STA.w $012E            ; low rumble
    LDA.b #$20 : STA.l BossKit_Quake
    JMP Manta_MotherHold
  .sweep
  LDA.b #!MPat_Sweep : STA.l Manta_MPat
  REP #$20 : LDA.w #256 : STA.l Manta_MPatTmr : SEP #$20
  RTS
}

Manta_MPat_Sweep:
{
  LDA.l Manta_EclTmr : ORA.l Manta_VortexTmr : BEQ + ; she braces for an eclipse or a vortex
    JMP Manta_MotherHold
  +
  ; Wide passes: X = centre + 3/4 of the orbit table swing, one lap per 256 f.
  REP #$20
  LDA.l Manta_MPatTmr : LSR #2 : AND.w #$003F : TAX
  SEP #$20
  LDA.l Manta_OrbitDX, X
  REP #$20
  AND.w #$00FF : EOR.w #$0080 : SEC : SBC.w #$0080 ; -104..104
  STA.b $06 : CMP.w #$8000 : ROR A : CMP.w #$8000 : ROR A ; /4
  STA.b $08 : LDA.b $06 : SEC : SBC.b $08 ; 3/4
  CLC : ADC.w #$0080 : ADC.l Manta_OriginX : STA.b $00
  LDA.l Manta_OriginY : CLC : ADC.w #$0088 : STA.b $02
  LDA.w #$0003 : STA.b $04
  SEP #$20
  JSR Manta_MPatCount : BNE .out
    LDA.b #!MPat_Glide : STA.l Manta_MPat
    REP #$20
    LDA.b $1A : AND.w #$007F : CLC : ADC.w #360 : STA.l Manta_MPatTmr
    SEP #$20
  .out
  RTS
}

Manta_MPat_Tell:
{
  JSR Manta_MotherHold
  JSR Manta_MPatCount : BNE .out
    LDA.b #!MPat_Exit : STA.l Manta_MPat
    LDA.b #$01 : STA.l Manta_MSpeed
    LDA.b #$13 : STA.w $012D            ; SFX1.13 large wing swoosh
  .out
  RTS
}

; Off-screen parking spots (local X): right $160, left -$60 (BG2 wraps at 512).
Manta_MPat_Exit:
{
  LDA.b $1A : AND.b #$07 : BNE +
    LDA.l Manta_MSpeed : CMP.b #$04 : BCS +
    INC A : STA.l Manta_MSpeed
  +
  JSR Manta_MotherSideX                 ; $00 = parking X for Manta_MSide
  REP #$20
  LDA.l Manta_MPosY : STA.b $02
  LDA.l Manta_MSpeed : AND.w #$00FF : STA.b $04
  LDA.b $00 : CMP.l Manta_MPosX
  SEP #$20
  BNE .out
    LDA.b #!MPat_Away : STA.l Manta_MPat
    REP #$20 : LDA.w #480 : STA.l Manta_MPatTmr : SEP #$20
  .out
  RTS
}

Manta_MPat_Away:
{
  JSR Manta_MotherHold
  JSR Manta_MPatCount : BNE .out
  LDA.l Manta_EclTmr : BNE .out
    JSR Manta_MotherStartReturn
  .out
  RTS
}

Manta_MPat_Return:
{
  REP #$20
  LDA.l Manta_OriginX : CLC : ADC.w #$0080 : STA.b $00
  LDA.l Manta_OriginY : CLC : ADC.w #$0094 : STA.b $02
  LDA.w #$0003 : STA.b $04
  LDA.b $00 : SEC : SBC.l Manta_MPosX : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0004 : BCS .out16
  LDA.b $02 : SEC : SBC.l Manta_MPosY : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0004 : BCS .out16
    SEP #$20
    LDA.b #!MPat_Glide : STA.l Manta_MPat
    REP #$20
    LDA.w #360 : STA.l Manta_MPatTmr
  .out16
  SEP #$20
  RTS
}

; Jump to the other side (off screen, unseen) and fly back in.
Manta_MotherStartReturn:
{
  LDA.l Manta_MSide : EOR.b #$01 : STA.l Manta_MSide
  JSR Manta_MotherSideX
  REP #$20
  LDA.b $00 : STA.l Manta_MPosX
  LDA.l Manta_OriginY : CLC : ADC.w #$0094 : STA.l Manta_MPosY
  SEP #$20
  LDA.b #!MPat_Return : STA.l Manta_MPat
  LDA.b #$13 : STA.w $012D             ; SFX1.13 large wing swoosh
  RTS
}

; Out: $00 = off-screen X (world) for Manta_MSide. Keeps $02-$05.
Manta_MotherSideX:
{
  REP #$20
  LDA.l Manta_OriginX : CLC : ADC.w #$0160
  STA.b $00
  SEP #$20
  LDA.l Manta_MSide : BEQ +
    REP #$20
    LDA.l Manta_OriginX : SEC : SBC.w #$0060 : STA.b $00
    SEP #$20
  +
  RTS
}

; Out: $00/$02 = Gale target, $04 = cap. Free: the tick's orbit/anchor position.
; During the tell it comes alongside the Mother on the side she will not take.
Manta_GaleTarget:
{
  REP #$20
  LDA.l Manta_X+2 : STA.b $00
  LDA.l Manta_Y+2 : STA.b $02
  LDA.w #$0004 : STA.b $04
  SEP #$20
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BNE .out
    REP #$20
    LDA.l Manta_MPosY : CLC : ADC.w #$0008 : STA.b $02
    LDA.w #$0003 : STA.b $04
    LDA.l Manta_MPosX : SEC : SBC.w #100   ; she leaves right: Gale on her left
    STA.b $00
    SEP #$20
    LDA.l Manta_MSide : BEQ +
      REP #$20
      LDA.l Manta_MPosX : CLC : ADC.w #100 : STA.b $00
      SEP #$20
    +
    ; Keep it inside the arena.
    REP #$20
    LDA.b $00 : SEC : SBC.l Manta_OriginX
    CMP.w #$0028 : BCS +
      LDA.w #$0028
    +
    CMP.w #$00D8 : BCC +
      LDA.w #$00D8
    +
    CLC : ADC.l Manta_OriginX : STA.b $00
    SEP #$20
  .out
  RTS
}

; ---------------------------------------------------------
; Cloud pad (Buoyant Cloud-Puff spring pad): comes and goes in combat.
;   up      420-547 f at an anchor (W, NE, E in turn), bobbing
;   fading   60 f, blinking 4 on / 4 off (still solid)
;   gone    240-303 f (no ground there), then up at the next anchor
; Fairness: while the Mother leaves or is away it stays up, and comes back at
; once if it was fading or gone. Outside combat it stays at the W anchor.
; ---------------------------------------------------------

; From Manta_SyncOpenSkyFrame. M=8 X=8, DBR=$2E. Keeps X/Y.
Manta_PadUpdate_Long:
{
  PHX : PHY
  LDA.l BossFx_HostStage : CMP.b #$01 : BEQ .life
  CMP.b #$02 : BEQ .life
    LDA.b #$00 : STA.l Manta_PadState : STA.l Manta_PadAnchor
    REP #$20 : LDA.w #420 : STA.l Manta_PadTmr : SEP #$20
    BRL .place
  .life
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BCC .tick
    LDA.l Manta_PadState : BEQ .hold
      CMP.b #$02 : BNE +
        JSR Manta_PadNextAnchor
      +
      LDA.b #$00 : STA.l Manta_PadState
      LDA.b #$30 : STA.w $012F          ; SFX3.30 plop: the pad puffs back
    .hold
    REP #$20
    LDA.l Manta_PadTmr : CMP.w #180 : BCS +
      LDA.w #180 : STA.l Manta_PadTmr
    +
    SEP #$20
    BRL .place
  .tick
  REP #$20
  LDA.l Manta_PadTmr : BEQ +
    DEC A : STA.l Manta_PadTmr
  +
  SEP #$20
  BNE .place
  LDA.l Manta_PadState : BNE .not_up
    LDA.b #$01 : STA.l Manta_PadState
    REP #$20 : LDA.w #60 : STA.l Manta_PadTmr : SEP #$20
    BRL .place
  .not_up
  CMP.b #$01 : BNE .gone
    LDA.b #$02 : STA.l Manta_PadState
    REP #$20 : LDA.b $1A : AND.w #$003F : CLC : ADC.w #240 : STA.l Manta_PadTmr : SEP #$20
    BRL .place
  .gone
    JSR Manta_PadNextAnchor
    LDA.b #$00 : STA.l Manta_PadState
    REP #$20 : LDA.b $1A : AND.w #$007F : CLC : ADC.w #420 : STA.l Manta_PadTmr : SEP #$20
    LDA.b #$30 : STA.w $012F            ; SFX3.30 plop
  .place
  LDA.l Manta_PadState : CMP.b #$02 : BNE .shown
    ; Gone: far below the arena (no ride, OAM clipped).
    REP #$20
    LDA.l Manta_OriginX : CLC : ADC.w #$0080 : STA.l Manta_CloudPadX
    LDA.l Manta_OriginY : CLC : ADC.w #$0300 : STA.l Manta_CloudPadY
    SEP #$20
    PLY : PLX
    RTL
  .shown
  LDA.b $1A : AND.b #$3F : TAX
  LDA.l Manta_PuffOrbitY, X
  REP #$20
  AND.w #$00FF : EOR.w #$0080 : SEC : SBC.w #$0080
  CMP.w #$8000 : ROR A                   ; gentle bob
  STA.b $00
  SEP #$20
  LDA.l Manta_PadAnchor : ASL A : TAX
  REP #$20
  LDA.l Manta_PadAnchorX, X : CLC : ADC.b $00 : ADC.l Manta_OriginX : STA.l Manta_CloudPadX
  LDA.l Manta_PadAnchorY, X : CLC : ADC.b $00 : ADC.l Manta_OriginY : STA.l Manta_CloudPadY
  SEP #$20
  PLY : PLX
  RTL
}

Manta_PadNextAnchor:
{
  LDA.l Manta_PadAnchor : INC A : CMP.b #$03 : BCC +
    LDA.b #$00
  +
  STA.l Manta_PadAnchor
  RTS
}

; Carry set when the pad is drawn this frame (up, or the "on" half of the blink).
Manta_PadVisible_Long:
{
  ; Hidden while the entry cinematic waits/uploads (steps 1-2): the sky is not up yet.
  LDA.l Manta_IntroStep : DEC A : CMP.b #$02 : BCC .no
  LDA.l Manta_PadState : BEQ .yes
  CMP.b #$01 : BNE .no
  LDA.b $1A : AND.b #$04 : BEQ .yes
  .no
  CLC
  RTL
  .yes
  SEC
  RTL
}

Manta_PadAnchorX: dw $002C, $00D0, $00D4
Manta_PadAnchorY: dw $00A4, $0034, $00A4

; ---------------------------------------------------------
; Cast per stage: each stage has its own effects, so the screen stays readable
; and the boss block keeps room (scawful 2026-11-29).
;   calm, Mother here: her orbs + eclipse + armor puffs (no minis, no drafts)
;   Mother away:       the Gale's orbs + one mini + wing drafts (Cape updrafts)
;   storm:             strike + vortex; the survivor's orbs (slower cooldown);
;                      minis only while the Mother lives and Link rides her
; ---------------------------------------------------------

; Entry M=8 X=8, A = draft owner (0 Mother, 1 Gale). Exit: carry set = spawn.
; Drafts are the Gale's, only while the Mother is away (calm stage).
Manta_DraftAllowed_Long:
{
  CMP.b #$01 : BNE .no
  LDA.l Manta_Phase2 : BNE .no
  LDA.l Manta_MPat : CMP.b #!MPat_Exit ; carry set when away
  RTL
  .no
  CLC
  RTL
}

; Entry M=8 X=8, DBR=$7E, Y = mini index. Exit: carry set = spawn, with
; Manta_MiniX/Y of this mini set at the source manta. X and Y kept.
;   calm:  mini 0 only, only while the Mother is away; it comes from the Gale
;   storm: both minis, only while Link rides the Mother; they come from her
Manta_MiniMaySpawn_Long:
{
  PHX
  LDA.l Manta_Phase2 : BEQ .calm
    LDA.l Manta_RideState : CMP.b #$01 : BNE .no
    LDX.b #$00 : BRA .spawn
  .calm
    CPY.b #$00 : BNE .no
    LDA.l Manta_MPat : CMP.b #!MPat_Exit : BCC .no
    LDX.b #$02
  .spawn
  PHY
  TYA : ASL A : TAY
  REP #$20
  LDA.l Manta_X, X : STA.w Manta_MiniX, Y
  LDA.l Manta_Y, X : STA.w Manta_MiniY, Y
  SEP #$20
  PLY : PLX
  SEC
  RTL
  .no
  PLX
  CLC
  RTL
}

; ---------------------------------------------------------
; Mirror Eclipse (stage 1, both Mantas up): the Mother's eye opens, the sky
; dims to violet and a column of sunlight falls from above (BossFx_Column).
;   eclipse 30 f: sky seeks to violet, Agahnim-charge sound, the eye glows
;   tell    40 f: a thin gold line tracks Link (2 px/f)
;   beam    48 f: the column widens to 20 px, laser sound + quake, and keeps
;               sweeping toward him at 1 px/f (walking is faster). On the
;               ground inside it: Mirror Shield held facing up reflects it (a
;               reflected orb flies to the Gale, the beam breaks); otherwise
;               2 hearts once. No hit in the air (Roc's Cape).
;   fade    32 f: the column narrows, the sky seeks back to its own colours
;   cooldown 300-426 f (counted every other frame). The storm turn ends it.
; ---------------------------------------------------------

!Ecl_Total = 150
!Ecl_Tell  = 120
!Ecl_Beam  = 80
!Ecl_Fade  = 32

; M=8 X=8, X = boss slot, DBR=$2E.
Manta_EclipseStep:
{
  LDA.l Manta_EclTmr : BEQ + : BRL .live : +
  LDA.l Manta_EclCool : BEQ .arm
    LDA.b $1A : LSR A : BCS .wait
    LDA.l Manta_EclCool : DEC A : STA.l Manta_EclCool
  .wait
  RTS
  .arm
  LDA.l Manta_HP+0 : BEQ .wait         ; the Mother casts it
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BCS .wait ; not while she leaves or is away
  LDA.l Manta_RideState : BEQ .wait    ; Link is on some ground
  LDA.l BossFx_PalCount : BNE .wait
  ; No BossKit_CanSpend gate: the column is a fixed 7-byte HDMA table and the
  ; calm stage sits over the soft line most frames, so the gate never opens.
  PHY
  LDA.b #$02 : LDY.b #$01              ; cut the Mother (main BG2) and the sky (sub BG1)
  JSL BossFx_ColumnStart|$800000
  PLY
  BCC .wait                            ; ch5/window 2 busy: no eclipse this time
  LDA.b #$00 : TAY
  JSL BossFx_ColumnSet|$800000                 ; hidden until the tell
  REP #$20
  LDA.l $7EC5E2 : STA.l Manta_EclSky
  LDA.l $7EC5E4 : STA.l Manta_EclSky+2
  LDA.l $7EC5E6 : STA.l Manta_EclSky+4
  LDA.l Manta_X+0 : STA.l Manta_EclX   ; the light starts over the eye
  SEP #$20
  LDA.b #$00 : STA.l Manta_EclFlags
  LDA.b #!Ecl_Total : STA.l Manta_EclTmr
  PHY
  LDA.b #Manta_EclipseSky>>0  : STA.b $00
  LDA.b #Manta_EclipseSky>>8  : STA.b $01
  LDA.b #Manta_EclipseSky>>16 : STA.b $02
  LDA.b #$01 : STA.b $03
  LDA.b #!Manta_SkyCgram : LDY.b #$03
  JSL BossFx_PalSeek|$800000
  PLY
  LDA.b #$27 : STA.w $012F             ; SFX3.27 Agahnim charge
  RTS

  .live
  DEC A : STA.l Manta_EclTmr : BNE + : BRL .end : +
  CMP.b #!Ecl_Tell+1 : BCC + : RTS : +
  CMP.b #!Ecl_Fade+1 : BCS + : BRL .fade : +

  ; Tell and beam: the light tracks Link (2 px/f, then 1 px/f).
  LDY.b #$02
  CMP.b #!Ecl_Beam+1 : BCS + : LDY.b #$01 : +
  STY.b $04 : STZ.b $05
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.l Manta_EclX
  BEQ .tracked
  BMI .go_left
    CMP.b $04 : BCC + : LDA.b $04 : +
    BRA .step
  .go_left
    EOR.w #$FFFF : INC A
    CMP.b $04 : BCC + : LDA.b $04 : +
    EOR.w #$FFFF : INC A
  .step
  CLC : ADC.l Manta_EclX : STA.l Manta_EclX
  .tracked
  SEP #$20

  LDA.l Manta_EclTmr : CMP.b #!Ecl_Beam+1 : BCC .beam
    ; Tell: 2 px gold line, pulsing.
    LDA.b #14 : STA.b $00 : LDA.b #11 : STA.b $01 : LDA.b #4 : STA.b $02
    LDA.b $1A : AND.b #$04 : BEQ +
      LDA.b #22 : STA.b $00 : LDA.b #17 : STA.b $01 : LDA.b #7 : STA.b $02
    +
    JSL BossFx_ColumnColor|$800000
    LDY.b #$01
    JMP Manta_EclipsePlace
  .beam
  CMP.b #!Ecl_Beam : BNE +
    LDA.b #$19 : STA.w $012F           ; SFX3.19 laser shot
    LDA.b #$10 : STA.l BossKit_Quake
  +
  LDA.b #31 : STA.b $00 : LDA.b #29 : STA.b $01 : LDA.b #18 : STA.b $02
  LDA.b $1A : AND.b #$02 : BEQ +
    LDA.b #27 : STA.b $01 : LDA.b #12 : STA.b $02
  +
  JSL BossFx_ColumnColor|$800000
  ; Half width 2, 4, 6, 8, 10 over the first frames.
  LDA.b #!Ecl_Beam : SEC : SBC.l Manta_EclTmr : INC A : ASL A
  CMP.b #10 : BCC + : LDA.b #10 : +
  PHA
  STA.b $06
  JSR Manta_EclipseHit
  PLY
  JMP Manta_EclipsePlace

  .fade
  CMP.b #!Ecl_Fade : BNE +
    PHY
    LDA.b #Manta_EclSky>>0  : STA.b $00
    LDA.b #Manta_EclSky>>8  : STA.b $01
    LDA.b #Manta_EclSky>>16 : STA.b $02
    LDA.b #$02 : STA.b $03
    LDA.b #!Manta_SkyCgram : LDY.b #$03
    JSL BossFx_PalSeek|$800000
    PLY
  +
  LDA.b #24 : STA.b $00 : LDA.b #20 : STA.b $01 : LDA.b #10 : STA.b $02
  JSL BossFx_ColumnColor|$800000
  LDA.l Manta_EclTmr : LSR #2 : CMP.b #10 : BCC + : LDA.b #10 : +
  TAY
  JMP Manta_EclipsePlace

  .end
  JSL BossFx_ColumnStop|$800000
  LDA.b $1A : AND.b #$3F : CLC : ADC.b #150 : STA.l Manta_EclCool
  RTS
}

; Y = half width. Puts the column at Manta_EclX on screen (hidden off screen).
Manta_EclipsePlace:
{
  REP #$20
  LDA.l Manta_EclX : SEC : SBC.b $E2
  CMP.w #$0100 : SEP #$20 : BCC +
    LDY.b #$00
  +
  JSL BossFx_ColumnSet|$800000
  RTS
}

; Beam frames. $06 = half width. X = boss slot.
Manta_EclipseHit:
{
  LDA.l Manta_EclFlags : BNE .out
  LDA.b $5B : CMP.b #$02 : BCS .out    ; falling
  LDA.b $24 : BMI + : CMP.b #$06 : BCS .out : + ; airborne (Cape jump/glide)
  LDA.b $06 : CLC : ADC.b #$04 : STA.b $00 : STZ.b $01
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.l Manta_EclX
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.b $00
  SEP #$20
  BCS .out
  ; Mirror Shield, facing up toward the light, not swinging or using the Jar.
  LDA.l $7EF35A : CMP.b #$03 : BNE .burn
  LDA.b $2F : BNE .burn
  LDA.b $3C : ORA.b $4B : ORA.b $4D : BNE .burn
  LDA.w !Manta_GustState : BNE .burn
    LDA.b #$02 : STA.l Manta_EclFlags
    JSR Manta_EclipseReflect
    LDA.b #$06 : STA.w $012E           ; reflect ping (as the orbs)
    LDA.b #!Ecl_Fade+1 : STA.l Manta_EclTmr ; the beam breaks
    RTS
  .burn
  LDA.b #$01 : STA.l Manta_EclFlags
  LDA.b #$05 : STA.w SprBump, X        ; bump class 5: 2 hearts (green mail)
  PHX
  JSL Sprite_AttemptDamageToPlayerPlusRecoil
  PLX
  JSL Manta_KeepLinkOnCarrier_Long|$800000
  .out
  RTS
}

; A reflected orb (state 2) leaves Link's shield steering for the Gale (the
; Mother when the Gale is down); the existing orb code strips a puff from, or
; staggers, the first Manta it reaches, so near the eye it is her own light that
; hits her. No free orb slot: the beam still breaks, nothing flies.
Manta_EclipseReflect:
{
  PHX
  LDX.b #$00
  .find
    LDA.l Manta_OrbState, X : BEQ .free
    INX : CPX.b #$03 : BCC .find
  PLX
  RTS
  .free
  LDA.b #$02 : STA.l Manta_OrbState, X
  LDA.b #$01 : STA.l Manta_OrbOwner, X
  TXA : ASL A : TAX
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : STA.l Manta_OrbX, X
  LDA.b $20 : CLC : ADC.w #$0004 : STA.l Manta_OrbY, X
  SEP #$20
  TXA : LSR A : TAX
  JSL Manta_AimReflectedOrb_Long|$800000
  PLX
  RTS
}

; Storm turn (or anything else) ends a running eclipse at once.
Manta_EclipseAbort:
{
  LDA.l Manta_EclTmr : BEQ .out
    LDA.b #$00 : STA.l Manta_EclTmr
    JSL BossFx_ColumnStop|$800000
  .out
  RTS
}

; ---------------------------------------------------------
; Storm vortex (stage 2): the storm turns around the Mother. The sky twists
; (BossFx_ShearSet) and then slides with a gale (BossFx_DriftSet) that pushes
; Link toward the near edge of the Manta he rides. Walking against it holds
; him on; letting it carry him drops him into the sky (pit fall, 1 heart).
;   tell   60 f: rumble, the sky starts to twist (no push)
;   surge 140 f: full twist, the sky slides the push's way, wind, 3 of 4
;               frames push Link 1 px (0.75 px/f, walking is faster). No push
;               while he is in the air (Roc's Cape) or already falling.
;   cooldown 300-426 f between vortices (counted every other frame); bolts and
;   ambient lightning wait while one runs.
; ---------------------------------------------------------

!Vortex_Total = 200
!Vortex_Surge = 140

; M=8 X=8, X = boss slot, DBR=$2E.
Manta_VortexStep:
{
  LDA.l Manta_VortexTmr : BNE .live
  LDA.l Manta_VortexCool : BEQ .arm
    LDA.b $1A : LSR A : BCS .wait
    LDA.l Manta_VortexCool : DEC A : STA.l Manta_VortexCool
    RTS
  .arm
  LDA.l Manta_BoltTmr : BNE .wait      ; a strike finishes first
  LDA.l BossFx_PalCount : BNE .wait    ; and its flash
  LDA.l Manta_RideState : CMP.b #$01 : BEQ .lock
  CMP.b #$02 : BEQ .lock
  .wait
  RTS                                  ; wait until Link stands on a Manta
  .lock
  JSL BossKit_CanSpend|$800000 : BCC .wait
  ; Push toward the near edge: the side of the carrier Link stands on.
  LDA.l Manta_RideState : DEC A : ASL A
  PHX
  TAX
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.l Manta_X, X
  SEP #$20
  PLX
  XBA : BMI .left
    LDA.b #$01 : BRA .dir
  .left
    LDA.b #$FF
  .dir
  STA.l Manta_VortexDir
  LDA.b #!Vortex_Total : STA.l Manta_VortexTmr
  PHY
  LDA.b #12 : LDY.b #$03
  JSL BossFx_ShearSet|$800000
  PLY
  LDA.b #$2D : STA.w $012E             ; low rumble: the storm turns
  RTS

  .live
  DEC A : STA.l Manta_VortexTmr : BEQ .end
  CMP.b #!Vortex_Surge : BEQ .surge
  BCS .out                             ; tell: twist only
  LDA.b $1A : AND.b #$03 : BEQ .out
  LDA.b $5B : CMP.b #$02 : BCS .out    ; already falling
  LDA.b $24 : BMI + : CMP.b #$06 : BCS .out : + ; airborne (Cape jump/glide)
  LDA.l Manta_VortexDir
  REP #$20
  AND.w #$00FF : EOR.w #$0080 : SEC : SBC.w #$0080
  CLC : ADC.b $22 : STA.b $22
  SEP #$20
  .out
  RTS

  .surge
  PHY
  LDA.b #16 : LDY.b #$04
  JSL BossFx_ShearSet|$800000
  PLY
  LDA.l Manta_VortexDir : EOR.b #$FF : INC A : ASL A ; sky slides the push's way
  JSL BossFx_DriftSet|$800000
  LDA.b #$09 : STA.w $012D             ; SFX1.09 wind
  LDA.b #$10 : STA.l BossKit_Quake
  RTS

  .end
  PHY
  LDA.b #$00 : LDY.b #$03
  JSL BossFx_ShearSet|$800000
  PLY
  LDA.b #$00 : JSL BossFx_DriftSet|$800000
  LDA.b #$05 : STA.w $012D             ; SFX1.05: the wind stops
  LDA.b $1A : AND.b #$3F : CLC : ADC.b #150 : STA.l Manta_VortexCool
  RTS
}

; ---------------------------------------------------------
; Storm strike (stage 2): the Mother calls lightning onto the spot where Link
; stands on a Manta's back. The marker rides that Manta, so walking off the
; spot (or a Roc's Cape jump/glide) dodges it.
;   tell   36 f: gold ring on the spot and four star corners that close in
;               from 26 px to 8 px around it (blink 2/2, steady for the last 12 f),
;               so the reticle shows around Link even while he covers the ring
;   strike  8 f: bolt column + burst, thunder, quake; 1 heart + recoil if
;               Link's center is within 14 px and he is on the ground. The sky
;               flash comes 4 f later, so the bolt reads on the dark storm first
;   cooldown 110-173 f, and only while Link rides the Mother or the Gale.
; ---------------------------------------------------------

!Bolt_Total  = 44
!Bolt_Strike = 8
!Bolt_Steady = 20

; M=8 X=8, X = boss slot, DBR=$2E.
Manta_BoltStep:
{
  LDA.l Manta_BoltTmr : BNE .live
  LDA.l Manta_BoltCool : BEQ .arm
    DEC A : STA.l Manta_BoltCool
    RTS
  .arm
  LDA.l Manta_RideState : CMP.b #$01 : BEQ .lock
  CMP.b #$02 : BEQ .lock
  RTS                                  ; wait until Link stands on a Manta
  .lock
  DEC A : ASL A : STA.l Manta_BoltCarrier ; 1 -> 0 (Mother), 2 -> 2 (Gale)
  PHX
  TAX
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.l Manta_X, X : STA.l Manta_BoltDX
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.l Manta_Y, X : STA.l Manta_BoltDY
  SEP #$20
  PLX
  LDA.b #!Bolt_Total : STA.l Manta_BoltTmr
  LDA.b #$2D : STA.w $012E             ; low wind rumble: the storm gathers
  RTS

  .live
  ; Carrier gone (its HP hit 0): no strike.
  PHX
  LDA.l Manta_BoltCarrier : LSR A : TAX
  LDA.l Manta_HP, X
  PLX
  CMP.b #$00 : BNE +
    LDA.b #$00 : STA.l Manta_BoltTmr
    BRA .cool
  +
  LDA.l Manta_BoltTmr : DEC A : STA.l Manta_BoltTmr : BEQ .cool
  CMP.b #!Bolt_Strike-4 : BNE +
    JSR Manta_SkyFlash                 ; the bolt shows on the dark sky first
  +
  CMP.b #!Bolt_Strike : BNE .out
    LDA.b #$26 : STA.w $012F           ; SFX3.26 lightning
    LDA.b #$14 : STA.l BossKit_Quake
    JSR Manta_BoltHitsLink
  .out
  RTS
  .cool
  LDA.b $1A : AND.b #$3F : CLC : ADC.b #110 : STA.l Manta_BoltCool
  RTS
}

; Out: $00/$02 = strike center (world). M=8 on entry and exit. Keeps X.
Manta_BoltCenter:
{
  PHX
  LDA.l Manta_BoltCarrier : TAX
  REP #$20
  LDA.l Manta_X, X : CLC : ADC.l Manta_BoltDX : STA.b $00
  LDA.l Manta_Y, X : CLC : ADC.l Manta_BoltDY : STA.b $02
  SEP #$20
  PLX
  RTS
}

; X = boss slot.
Manta_BoltHitsLink:
{
  LDA.b $5B : CMP.b #$02 : BCS .miss    ; already falling
  LDA.b $24 : BMI + : CMP.b #$06 : BCS .miss : + ; airborne (Cape jump/glide)
  JSR Manta_BoltCenter
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.b $00
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #14 : BCS .miss16
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.b $02
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #14 : BCS .miss16
  SEP #$20
  LDA.b #$04 : STA.w SprBump, X         ; bump class 4: one heart (as the orbs)
  PHX
  JSL Sprite_AttemptDamageToPlayerPlusRecoil
  PLX
  JSL Manta_KeepLinkOnCarrier_Long|$800000
  RTS
  .miss16
  SEP #$20
  .miss
  RTS
}

; Sprite_D8Boss_Draw combat (after the minis). M=8 X=8, DBR=$2E. 6 OAM slots
; from region C while a strike is live.
Manta_DrawBolt_Long:
{
  LDA.l Manta_BoltTmr : BNE + : RTL : +
  PHX : PHY
  JSR Manta_BoltCenter
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : SEC : SBC.w #$0008 : STA.b $04
  LDA.b $02 : SEC : SBC.b $E8 : SEC : SBC.w #$0008 : STA.b $06
  SEP #$20
  LDA.l Manta_BoltTmr : CMP.b #!Bolt_Strike+1 : BCS + : BRL .strike : +
    LDA.b #$AA : STA.b $08               ; ring
    LDA.b #$2D : STA.b $0C               ; SP-6 gold (wing drafts are SP-3 blue)
    JSR Manta_BoltEmit
    LDA.l Manta_BoltTmr : CMP.b #!Bolt_Steady : BCC .reticle
    LDA.b $1A : AND.b #$02 : BNE .reticle : BRL .done
    .reticle
    ; Corner offset d = 8 + (timer - 8) / 2; 8x8 corner tiles of the star.
    LDA.l Manta_BoltTmr : SEC : SBC.b #!Bolt_Strike : LSR A : CLC : ADC.b #$08 : STA.b $0A
    LDA.b #$2B : STA.b $0C               ; SP-5 flash
    LDX.b #$03
    .corner
      REP #$20
      LDA.b $00 : SEC : SBC.b $E2 : SEC : SBC.w #$0004 : STA.b $04
      LDA.b $02 : SEC : SBC.b $E8 : SEC : SBC.w #$0004 : STA.b $06
      LDA.b $0A : AND.w #$00FF : STA.b $0E
      TXA : AND.w #$0001 : BNE +
        LDA.b $04 : SEC : SBC.b $0E : BRA ++
      + : LDA.b $04 : CLC : ADC.b $0E
      ++ : STA.b $04
      TXA : AND.w #$0002 : BNE +
        LDA.b $06 : SEC : SBC.b $0E : BRA ++
      + : LDA.b $06 : CLC : ADC.b $0E
      ++ : STA.b $06
      SEP #$20
      LDA.l Manta_BoltCornerChr, X : STA.b $08
      JSR Manta_BoltEmit8
      DEX : BPL .corner
    BRA .done
  .strike
    LDA.b #$C8 : STA.b $08               ; burst at the spot
    LDA.b #$2B : STA.b $0C
    JSR Manta_BoltEmit
    LDX.b #$04
    .bolt
      REP #$20
      LDA.b $06 : SEC : SBC.w #$0010 : STA.b $06
      SEP #$20
      LDA.b #$AC : STA.b $08             ; forked spine, flipped per piece and frame
      TXA : EOR.b $1A : AND.b #$01 : ASL #6 : ORA.b #$2B : STA.b $0C
      JSR Manta_BoltEmit
      DEX : BNE .bolt
  .done
  PLY : PLX
  RTL
}

Manta_BoltCornerChr: db $A8, $A9, $B8, $B9 ; TL, TR, BL, BR quarter of the star

; One piece: $04/$06 screen X/Y (words), $08 tile, $0C props, into the boss's
; OAM block (slot $0D; Manta_EmitOamSized clips and caps). Clobbers Y.
Manta_BoltEmit8:
  STZ.b $09
  BRA Manta_BoltEmitSized
Manta_BoltEmit:
  LDA.b #$02 : STA.b $09
Manta_BoltEmitSized:
  JSL Manta_EmitOamSized_Long|$800000
  RTS

; BGR15. Room sky: $7EAF, $7FD3, $7FF7 (!SKY_ROOM_COLOR1-3).
Manta_EclipseSky: dw $2866, $34A9, $450D ; dim violet
Manta_StormSky:  dw $38E6, $4D8B, $5E51 ; navy, slate, grey-blue
Manta_GoldenSky: dw $32DF, $4B7F, $67FF ; amber, gold, cream


; =========================================================
; Room entry palette guard (called from Sprite_D8Boss_Long while SprAction is
; the intro; on a door entry only from the scroll on, $B0 >= 8). Prep writes
; only the target rows ($7EC3xx/$7EC4xx); the room's own palette loads then
; overwrite them during the transition. The sprite loop runs after the
; submodule each frame, so putting the rows back here lands them in the same
; NMI. M=8, any X/DBR.
; Out: carry set = the caller reloads target and live rows (D8Boss_LoadPalettes).
; While the warp (Module07_15) fades in, or the live rows are all black, the
; fade adds the target rows onto the live ones: only the target rows are
; written (live too would double them) and the live rows are left to the fade.
D8Boss_GuardIntroPalettes_Long:
{
  PHP
  REP #$20
  LDA.l D8Boss_SolarPal+4    : CMP.l $7EC4C4 : BNE .wrong
  LDA.l D8Boss_GalePal+4     : CMP.l $7EC464 : BNE .wrong
  LDA.l D8Boss_SolarBg2Pal+4 : CMP.l $7EC3A4 : BNE .wrong
  LDA.b $10 : CMP.w #$1507 : BEQ .ok        ; $10/$11 = module 7, warp $15
  LDA.l D8Boss_SolarPal+4    : CMP.l $7EC6C4 : BNE .reload
  LDA.l D8Boss_GalePal+4     : CMP.l $7EC664 : BNE .reload
  LDA.l D8Boss_SolarBg2Pal+4 : CMP.l $7EC5A4 : BNE .reload
  .ok
  PLP : CLC : RTL
  .wrong
  LDA.b $10 : CMP.w #$1507 : BEQ .targets
  LDA.l $7EC6C4 : ORA.l $7EC664 : ORA.l $7EC5A4 : BEQ .targets
  .reload
  PLP : SEC : RTL
  .targets
  PLP
  JML D8Boss_LoadTargetPalettes_Long
}

;---------------------------------------------------------
; Orb spawn point (from Manta_SpawnOrbAtLink, M=16, any X/DBR). An orb leaves
; the Manta's centre+8; with Link standing on that spot (riding her, near her
; centre) it would be on him the frame it appears: no flight to read, no step
; aside, no Mirror turn. Then it starts 40 px above his centre instead and
; falls on him (2-3 px/f): face up with the Mirror or sidestep 15 px.
; In/out: $00/$02 = spawn X/Y.
Manta_OrbSpawnPoint_Long:
{
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.b $00
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #24 : BCS .out
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.b $02
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #32 : BCS .out
    LDA.b $22 : CLC : ADC.w #$0008 : STA.b $00
    LDA.b $20 : SEC : SBC.w #28 : STA.b $02 ; centre ($20+12) - 40
  .out
  RTL
}

; Writes only the boss target rows (SP-6, SP-3, BG row 5 at $7EC3xx/$7EC4xx);
; the live rows follow through the transition or the guard. Prep calls it: at
; Prep the old room (door) or the fade (warp) still owns the screen. Any M/X/DBR,
; P preserved; out: carry clear.
D8Boss_LoadTargetPalettes_Long:
{
  PHP
  REP #$30
  PHX
  LDX.w #$001E
  .loop
    LDA.l D8Boss_SolarPal, X    : STA.l $7EC4C0, X
    LDA.l D8Boss_GalePal, X     : STA.l $7EC460, X
    LDA.l D8Boss_SolarBg2Pal, X : STA.l $7EC3A0, X
    DEX #2
    CPX.w #$0002 : BCS .loop
  PLX
  PLP : CLC : RTL
}

; A hit while Link rides a Manta or the pad keeps the damage, hop and stun but
; not the slide: the recoil aims away from the boss slot (not the attacker) and
; ~30 px of it throws him off the Gale's 64x48 back into a second, fall hit.
; Any M/X/DBR; A/P preserved.
Manta_KeepLinkOnCarrier_Long:
{
  PHP : PHA
  SEP #$20
  LDA.l Manta_RideState : BEQ +
    STZ.b $27 : STZ.b $28
  +
  PLA : PLP
  RTL
}
