; =========================================================
; Twin Cloud Mantas ground rule + Sanctuary Cloud finale helpers (bank $77
; wardrobe tail $77F060..$77FFFF, Oracle_main.asm). The bolt draw, palette
; guards and rider catch continue in d8_boss_bank73.asm.
; Long entries (JSL from Sprites/Bosses/d8_boss_draw.asm, bank $2E, DBR=$2E).
; DBR stays the caller's $2E, so .w operands are WRAM $0000-$1FFF; $7E/$7F use .l.
; Lives here because the bank $2E slots and bank $30 are full.
; =========================================================

; ---------------------------------------------------------
; Ground rule helpers. Room $0096 collision (Map A $7F2000 / Map B $7F3000)
; is all pit ($20). While Link is carried, a 4x4-tile floor patch ($00)
; follows him; open sky is a native pit fall. M=8 X=8 on entry and exit.
; ---------------------------------------------------------

; Cloud pad footing (rev 3 art: white top rows Y-11..Y+8 of Manta_CloudPadY,
; blue cliff below). Link's feet ($20+20) stand on it while his centre
; ($22+8, $20+12) is within !Pad_HalfW of the pad's X and 0..!Pad_TopY px
; above its Y (feet Y-10..Y+8).
!Pad_HalfW = 23
!Pad_TopY  = 21

; Writes the 4x4 floor patch at Link's feet and remembers its offset.
Manta_WriteGroundBlock:
{
  PHX
  REP #$30
  LDA.w #$0004 : STA.b $0C : STA.b $0E
  JSR Manta_FeetBlockOff
  STA.l Manta_GroundBlk
  TAX
  LDA.w #$0000
  JSR Manta_FillBlock4x4
  SEP #$30
  PLX
  RTL
}

; M=16 X=16: computes Map A/B offset for ($20+$0C, $22-$0E) -> A. Clobbers $0E.
Manta_FeetBlockOff:
{
  LDA.b $20 : CLC : ADC.b $0C : AND.w #$01F8 : ASL #3 : PHA
  LDA.b $22 : SEC : SBC.b $0E : AND.w #$01FF : LSR #3
  CLC : ADC $01, S : STA.b $0E : PLA : LDA.b $0E
  RTS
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

; M=16 X=16, A = tile pair, X = top-left offset ($0000..$0F3C). Clobbers X; preserves Y.
Manta_FillBlock4x4:
{
  CPX.w #$0F3C : BCS .out
  PHY
  LDY.w #$0004
  .row
    STA.l $7F2000, X : STA.l $7F2002, X
    STA.l $7F3000, X : STA.l $7F3002, X
    PHA : TXA : CLC : ADC.w #$0040 : TAX : PLA
    DEY : BNE .row
  PLY
  .out
  RTS
}

; Both Mantas are down: the 64x48 Sanctuary Cloud becomes Link's only ground.
; Floor = 8 columns x 4 rows under the cloud art (X-24..X+40, Y+8..Y+40).
Manta_RaiseSanctuaryIsland:
{
  PHX
  JSL Manta_FxGolden|$800000
  JSL Manta_RestoreGroundBlock|$800000
  REP #$30
  LDA.b $22 : STA.l Manta_IslandX
  LDA.b $20 : STA.l Manta_IslandY
  LDA.w #$0008 : STA.b $0C : LDA.w #$0018 : STA.b $0E
  JSR Manta_FeetBlockOff : TAX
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
  JSR Manta_SnapToIsland
  LDA.b #$01 : STA.w $02E4
  RTL
}
Manta_SnapToIsland:
  REP #$20
  LDA.l Manta_IslandX : STA.b $22
  LDA.l Manta_IslandY : STA.b $20
  SEP #$20
  RTS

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
  PHX
  LDA.l Manta_MPat : CMP.b #!MPat_Exit : BCS .gale ; the Mother is leaving or away
  LDA.l Manta_HP+0 : BEQ .gale
    LDX.b #$00 : BRA .manta
  .gale
  LDA.l Manta_HP+1 : BEQ .pad
  LDA.l Manta_GaleFlip : BNE .pad      ; rolled / belly-up Gale has no footing
  LDA.l Manta_State+1 : CMP.b #!MState_Dive : BEQ .pad ; diving Gale leaves Link behind
    LDX.b #$02
  .manta
    REP #$20
    LDA.l Manta_X, X : SEC : SBC.w #$0008 : STA.b $22
    LDA.l Manta_Y, X : SEC : SBC.w #$0010 : STA.b $20
    BRA .hop
  .pad
  REP #$20
  LDA.l Manta_CloudPadX : SEC : SBC.w #$0008 : STA.b $22
  LDA.l Manta_CloudPadY : SEC : SBC.w #$0016 : STA.b $20 ; feet ($20+20) mid white top
  .hop
  SEP #$20
  STZ.b $24                            ; set down on the back (no hop: a hop could land in open sky)
  LDA.b #$00 : STA.l $7E04A0           ; defense-in-depth: never show 1F floor banner on $0096 carrier respawn
  LDA.b #$3C : STA.w $031F
  PLX
  RTL
}

; Manta_SpawnHeartOnLink lives in d8_boss_storm.asm (Bank $79, JSL long entry).

; Action 4: 3-beat Solar Mother defeat crescendo (160 -> 0 frames) synced with
; @d8-visual-fx Region-A radial explosions before dropping the Heart Container:
;   Beat 1 (160..100): slow sink (1 px / 2f), gold <-> flash 4f strobe, mosaic 4, booms /16f.
;   Beat 2 ( 99.. 41): 1 px/f sink, crimson <-> flash 2f strobe, mosaic 6, booms /8f + thunder.
;   Beat 3 ( 40..  1): t=40 climax detonation (mosaic 8, quake $28, sky flash, boom+thunder),
;                      blazing white flicker out by t=20, clean settle into golden sky.
Manta_RunFinale_Long:
{
  JSL Manta_PinLinkToIsland|$800000
  ; Beat 1 sinks 1 px / 2f so Mother stays prominent for opening bursts; 1 px/f after.
  LDA.l Manta_BlowTimer : CMP.b #100 : BCC .sink
    LDA.b $1A : AND.b #$01 : BNE .no_sink
  .sink
  REP #$20
  LDA.l Manta_Y+0 : INC A : STA.l Manta_Y+0
  SEP #$20
  .no_sink
  ; Visibility: solid >= 56, 2/2 flicker 55..20, hidden < 20.
  LDA.l Manta_BlowTimer : CMP.b #56 : BCS .show
  CMP.b #20 : BCC .vis1
  LDA.b $1A : AND.b #$02 : BNE .show
  .vis1
    LDA.b #$01 : BRA .vis_st
  .show
    LDA.b #$02
  .vis_st
  STA.l Manta_Sanctuary
  JSL Manta_SyncOpenSkyFrame_Long|$800000

  LDA.l Manta_BlowTimer : BNE + : BRL .heart : +
  CMP.b #100 : BCC .beat2
    ; Beat 1 (160..100): mosaic 4 at t=156, gold <-> flash 4f, boom every 16f.
    CMP.b #156 : BNE + : LDA.b #$04 : JSL BossFx_MosaicPulse|$800000 : +
    LDA.b $1A : AND.b #$04 : BEQ + : LDA.b #$02 : +
    JSR Manta_SetMotherPalRaw
    LDA.b $1A : AND.b #$0F : BNE .step
      LDA.b #$0C : STA.w $012E : STA.l BossKit_Quake
    BRA .step
  .beat2
  CMP.b #41 : BCC .beat3
    ; Beat 2 (99..41): mosaic 6 at t=96 & t=56, crimson <-> flash 2f, escalating booms + thunder.
    CMP.b #96 : BEQ .mos6
    CMP.b #56 : BNE +
    .mos6 : LDA.b #$06 : JSL BossFx_MosaicPulse|$800000 : +
    LDA.b $1A : AND.b #$02 : LSR A : INC A ; 1 (crimson) <-> 2 (flash) every 2f
    JSR Manta_SetMotherPalRaw
    LDA.b $1A : AND.b #$07 : BNE .b2_th
      LDA.b #$0C : STA.w $012E : LDA.b #$14 : STA.l BossKit_Quake : BRA .step
    .b2_th
    LDA.b $1A : AND.b #$0F : CMP.b #$04 : BNE .step
      LDA.b #$26 : STA.w $012F
    BRA .step
  .beat3
    ; Beat 3 (40..1): t=40 climax detonation, blazing white until t=20, settle to t=0.
    CMP.b #40 : BNE .b3_vis
      LDA.b #$08 : JSL BossFx_MosaicPulse|$800000
      LDA.b #$28 : STA.l BossKit_Quake
      LDA.b #$0C : STA.w $012E : LDA.b #$26 : STA.w $012F
      LDA.b #$01 : LDY.b #$03 : JSR Manta_SeekSky ; re-arm GoldenSky decay
      LDA.b #$01 : JSL BossFx_PalFlash|$800000
    .b3_vis
    LDA.l Manta_BlowTimer : CMP.b #20 : BCC .step
      LDA.b #$02 : JSR Manta_SetMotherPalRaw
  .step
  LDA.l Manta_BlowTimer : DEC : STA.l Manta_BlowTimer
  RTL
  .heart
  LDA.b #$00 : JSR Manta_SetMotherPalRaw ; cleanly restore gold BG2 Row 5 & Manta_StancePal
  LDA.b #$01 : STA.l Manta_Sanctuary
  JSR Manta_HideBg2Both                ; Mother gone: hide BG2 before $0122 restores
  STZ.w $02E4                          ; vanilla releases Link when the heart spawns
  JSL BossFx_Release|$800000           ; sky stays gold; HDMA ch6 + mosaic off before the ceremony
  LDA.b #$00 : STA.l BossKit_Quake     ; no quake ticker after this: drop any shake offset
  STZ.w $011A : STZ.w $011B : STZ.w $011C : STZ.w $011D
  JSL Manta_SpawnHeartOnLink|$800000
  LDA.b #$05 : STA.w SprAction, X      ; !MACT_Hold
  RTL
}
Manta_HideBg2Both:
  LDA.b $1C : AND.b #$FD : STA.b $1C
  LDA.b $1D : AND.b #$FD : STA.b $1D
  RTS


; Action 5: Link waits on the Sanctuary Cloud while the heart and the falling
; 8th Essence (aimed at Link, Dungeons/sky_d8_award.asm) land on him. Once the
; essence is owned the native ceremony draws the cloud; BG2 (the Mother's
; layer) stays off so $0122 can sit at Manta_OriginY ($1200) for vanilla
; Ancilla3E_RisingCrystal ($08:CC19 SBC.w $0122 < #$0049) without bringing her back.
Manta_RunHold_Long:
{
  JSL Manta_SyncOpenSkyFrame_Long|$800000
  JSR Manta_HideBg2Both
  REP #$20
  LDA.l Manta_OriginY
  STA.l Manta_Bg2Vofs : STA.w $0122
  SEP #$20
  LDA.l Crystals : AND.b #!Crystal_D8_Sky : BNE .done
    JSR Manta_SnapToIsland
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
  ; Ancilla3E_RisingCrystal is done (Crystals bit 7 set); restore BG2 VOFS to
  ; the blank row ($0180) before Module07_18 re-enables BG2 ($1C = $16) so the
  ; defeated Mother cannot reappear behind the 8th Essence Ring Ceremony.
  REP #$20
  LDA.w #$0180 : STA.l Manta_Bg2Vofs : STA.w $0122
  SEP #$20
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
    JSL Manta_PatternsReset_Long|$800000       ; dive, volley, clink, beam/strike modes
    LDA.b #$00 : STA.l Manta_BoltTmr : STA.l Manta_VortexTmr : STA.l Manta_EclTmr : STA.l Manta_Breather
    LDA.b #60  : STA.l Manta_BoltCool
    LDA.b #180 : STA.l Manta_EclCool     ; first eclipse ~6 s in (Option A)
    PHY
    LDA.b #$02 : LDY.b #$01
    JSL BossFx_WaveStart|$800000               ; carry clear = ch6 busy: fight goes on without the wave
    PLY
    LDA.b #$01 : STA.l BossFx_HostStage
  .started
  CMP.b #$01 : BNE .storm
    LDA.l Manta_Phase2 : BNE .turn
    JSL Manta_EclipseStep_Long|$800000
    BRA .tick
  .turn
    JSR Manta_EclipseAbort
    ; Storm turn.
    LDA.b #$02 : STA.l BossFx_HostStage
    LDA.b #$06 : JSL BossFx_MosaicPulse|$800000
    PHY
    LDA.b #$03 : LDY.b #$00 : JSR Manta_SeekSky
    LDA.b #$06 : LDY.b #$02
    JSL BossFx_WaveSet|$800000
    PLY
    LDA.b #$26 : STA.w $012F           ; SFX3.26 lightning
    LDA.b #$28 : STA.l BossKit_Quake
    LDA.b #150 : STA.l Manta_BoltCool    ; first storm strike 2.5 s in (never frame 1)
    LDA.b #210 : STA.l Manta_VortexCool  ; first vortex ~7.0 s into the storm
    BRA .tick
  .storm
  CMP.b #$02 : BNE .tick
  ; Storm: the Manta Link is not on still calls the light (Manta_PickCaster).
  JSL Manta_EclipseStep_Long|$800000
  JSR Manta_VortexStep
  JSL Manta_MotherBank_Long|$800000    ; the sky rocks as she glides (storm)
  LDA.l Manta_VortexTmr : BNE .tick    ; no strikes or lightning inside a vortex
  JSL Manta_BoltStep_Long|$800000
  ; Ambient lightning (no marker, no damage) once the storm colours have
  ; settled and no strike or beam is live.
  LDA.l Manta_BoltTmr : ORA.l Manta_EclTmr : BNE .tick
  LDA.l BossFx_PalCount : BNE .tick
  LDA.b $1A : BEQ .flash
  CMP.b #$A0 : BNE .tick
  .flash
    JSR Manta_SkyFlash
  .tick
  JSL Manta_PaceTick_Long|$800000              ; Option A breather countdown
  JSL BossFx_Tick|$800000
  JSL BossKit_FrameEnd|$800000                 ; quake ticker + load meter (D8 set Quake but never ran it)
  RTL
}

; Both Mantas down (Manta_RaiseSanctuaryIsland). M=8 X=8.
Manta_FxGolden:
{
  PHY
  JSR Manta_EclipseAbort
  LDA.b #$00 : STA.l Manta_BoltTmr : STA.l Manta_Stance
  JSR Manta_ApplyMotherPal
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
  LDA.b #$02 : LDY.b #$03 : JSR Manta_SeekSky
  PLY
  RTL
}

; A = frames per step, Y = 0 (StormSky) or 3 (GoldenSky). M=8 X=8; X/Y kept.
Manta_SeekSky:
{
  STA.b $03
  PHY : PHX
  TYX
  LDA.l .ptrs+0, X : STA.b $00
  LDA.l .ptrs+1, X : STA.b $01
  LDA.l .ptrs+2, X : STA.b $02
  LDA.b #!Manta_SkyCgram : LDY.b #$03
  JSL BossFx_PalSeek|$800000
  PLX : PLY
  RTS
  .ptrs : dl Manta_StormSky, Manta_GoldenSky
}

; Sky goes white and decays back to the storm colours; thunder + small quake. M=8 X=8.
Manta_SkyFlash_Long:
  JSR Manta_SkyFlash
  RTL
Manta_SkyFlash:
{
  PHY
  LDA.b #$01 : LDY.b #$00 : JSR Manta_SeekSky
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
  JSR Manta_MotherFloor                 ; HP floor: she leaves, the Gale fights alone
  LDA.l Manta_HP+0 : BEQ .gale          ; dead: the room hides her BG2
  LDA.l Manta_Withdraw : CMP.b #$02 : BEQ .gale ; parked off screen until the Gale is down
  JSR Manta_MotherPattern               ; $00/$02 target, $04 cap
  LDX.b #$00
  JSL Manta_CastBias_Long|$800000      ; caster: out of the cone above Link
  JSR Manta_EaseTo
  .gale
  LDA.l Manta_HP+1 : BEQ .out
  JSR Manta_GaleTarget
  LDX.b #$04
  JSL Manta_CastBias_Long|$800000      ; caster: out of the cone above Link
  JSR Manta_EaseTo
  .out
  PLY : PLX
  RTL
}

; ---------------------------------------------------------
; Mother HP floor (scawful 2026-11-30): while the Gale lives the Mother does not
; go below !Manta_MotherAggroHP, and she never dies first. The sword hit that
; brings her there sends her off: no new stagger (reflected light clinks off
; her, Manta_GuardHit_Long), the Gale's core pulses (strike it), and she
; leaves by her normal departure (tell with the Gale alongside, exit) and stays
; away: the storm turns (Manta_Phase2) and the Gale fights alone (its storm
; patterns) with the cloud pad held up. When the Gale goes down she flies back
; in from the other side for the last phase; no Gale, no floor.
; Manta_Withdraw: 0 watching, 1 leaving, 2 away (Gale solo), 3 back / done.
; From Manta_Director_Long. M=8 X=8.
; ---------------------------------------------------------
!Manta_MotherAggroHP = 2

Manta_MotherFloor:
{
  LDA.l Manta_Withdraw : CMP.b #$03 : BCS .ret
  CMP.b #$02 : BNE + : BRL .away : +
  CMP.b #$01 : BEQ .leaving
  LDA.l Manta_HP+1 : BEQ .ret
  LDA.l Manta_HP+0 : BEQ .ret
  CMP.b #!Manta_MotherAggroHP+1 : BCS .ret
    LDA.b #$01 : STA.l Manta_Withdraw
    BRA .leaving
  .ret
  RTS
  .leaving
  LDA.l Manta_HP+1 : BNE +
    LDA.b #$03 : STA.l Manta_Withdraw  ; the Gale fell first: the storm calls her back
    RTS
  +
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BCS .left
    LDA.l Manta_State+0 : BNE .out     ; let the hurt flash finish
    ; Depart at the next glide tick (Manta_MPat_Glide: odd cycle).
    LDA.b #!MPat_Glide : STA.l Manta_MPat
    LDA.l Manta_MCycle : AND.b #$FE : STA.l Manta_MCycle
    REP #$20 : LDA.w #$0001 : STA.l Manta_MPatTmr : SEP #$20
    RTS
  .left
  CMP.b #!MPat_Away : BNE .out
    ; Parked off screen: she stays. The storm turns; the Gale is alone.
    LDA.b #$02 : STA.l Manta_Withdraw
    LDA.b #!MState_Dead : STA.l Manta_State+0
    LDA.b #$00 : STA.l Manta_PuffMask+0 : STA.l Manta_Flash+0
    LDA.b #$01 : STA.l Manta_Phase2
    LDA.b $1C : AND.b #$FD : STA.b $1C ; hide BG2 cleanly while Mother is parked offscreen
    ; Her orbit tick (Manta_TickOne) already wrote this frame's orbit spot to
    ; Manta_X/Y and the parked director skips Manta_EaseTo from now on: put her
    ; at the parking spot, or she stays drawn mid-screen.
    REP #$20
    LDA.l Manta_MPosX : STA.l Manta_X+0
    LDA.l Manta_MPosY : STA.l Manta_Y+0
    SEP #$20
    RTS
  .away
  LDA.l Manta_HP+1 : BEQ .come_back
    LDA.b $1C : AND.b #$FD : STA.b $1C ; keep BG2 off across Gale-solo frames
    RTS
  .come_back
    ; The Gale is down: she flies back in for the last phase.
    LDA.b #$03 : STA.l Manta_Withdraw
    LDA.b #!MState_Orbit : STA.l Manta_State+0
    LDA.b #60 : STA.l Manta_Timer+0
    LDA.b #$07 : STA.l Manta_PuffMask+0
    JSR Manta_MotherStartReturn
  .out
  RTS
}

; A reflected orb / fired Mirror light reaching the Mother while she leaves at
; her floor clinks off her (no puff, no stagger). X = the Manta hit, $00/$02 =
; the point. Carry set = guarded (handled). M=8; X/Y kept.
Manta_GuardHit_Long:
{
  CPX.b #$00 : BNE .no
  LDA.l Manta_Withdraw : BEQ .no
  CMP.b #$03 : BCS .no
  JSL Manta_Tink_Long|$800000
  SEC
  RTL
  .no
  CLC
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
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BCS .disp
  LDA.l Manta_EclTmr : ORA.l Manta_VortexTmr : BEQ .disp
    JSR Manta_MotherHold : BRA .post_disp ; braces during eclipse/vortex in Glide/Sweep
  .disp
  LDA.l Manta_MPat : ASL A : TAX
  JSR Manta_MPatDispatch
  .post_disp
  JSR Manta_AggroStanceStep
  ; Steady Mother's glide to 1 px/f while Link slashes, inhales, or glides in
  ; to board (only during Glide/Sweep when Mother is not stagger-crashing).
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BCS .cap_ok
  LDA.l Manta_State+0 : CMP.b #!MState_Staggered : BEQ .cap_ok
  JSR Manta_LinkBusy : BCS .slow_cap
  JSR Manta_LinkAir : BCC .cap_ok
  .slow_cap
    LDA.b #$01 : STA.b $04 : STZ.b $05
  .cap_ok
  RTS
}
; Carry SET if Link is slashing ($3C != 0) or Gust-Jar inhaling ($0273 == 1). M=8.
Manta_LinkBusy:
{
  LDA.b $3C : BNE .y
  LDA.w !Manta_GustState : CMP.b #$01 : BEQ .y
  CLC : RTS
  .y : SEC : RTS
}
; Carry SET if Link is airborne ($24 in [6..127], Roc's Cape jump/glide). M=8.
Manta_LinkAir:
{
  LDA.b $24 : BMI .n : CMP.b #$06 : RTS
  .n : CLC : RTS
}
Manta_MPatDispatch:
  JMP (Manta_MPatJump, X)
Manta_MPatJump:
  dw Manta_MPat_Glide, Manta_MPat_Sweep, Manta_MPat_Tell
  dw Manta_MPat_Exit, Manta_MPat_Away, Manta_MPat_Return

; ---------------------------------------------------------
; Aggro Mother HIGH / LOW stances (Options A + 1, scawful 2026-12-01).
; Active only in the final solo-Mother storm phase (Manta_Phase2 != 0,
; Gale down, Mother alive in Glide/Sweep).
;   LOW  (0, warm sunlit gold, Y~$98): deck flush with the drifting cloud pad
;        for boarding, 3-ring storm strikes, and vortex push (~5.0 s).
;   HIGH (1, crimson-ember flare BG2 Row 5, Y~$5E): perched cleanly below the
;        top HUD (horns >= y=45) with open sky above the pad for Mirror Light +
;        orbs (~5.5 s).
; Staggering her from HIGH crashes her straight down to LOW (warm gold) beside
; the cloud pad at 4 px/f. Stance switches pause while a beam/strike/vortex runs.
; In/out: M=8 X=8, $00/$02 = Mother target, $04 = speed cap.
; ---------------------------------------------------------
!Stance_InitLow = 240
!Stance_HighDur = 390
!Stance_LowDur  = 360
!Stance_HighY   = $005E
!Stance_LowY    = $0098
!Stance_MinX    = $0050
!Stance_MaxX    = $00B0

Manta_AggroStanceStep:
{
  LDA.l Manta_Phase2 : BEQ .inactive
  LDA.l Manta_HP+1 : BNE .inactive
  LDA.l Manta_HP+0 : BEQ .inactive
  LDA.l Manta_Sanctuary : BNE .inactive
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BCC .active
  .inactive
  LDA.b #$00 : STA.l Manta_Stance
  JMP Manta_ApplyMotherPal

  .active
  LDA.l Manta_State+0 : CMP.b #!MState_Staggered : BEQ .stagger
  CMP.b #!MState_Hurt : BEQ + : BRL .not_stag : +
    LDA.b #$00 : STA.l Manta_Stance
    JMP Manta_ApplyMotherPal

  .stagger
  LDA.l Manta_Stance : BEQ .stag_pos
    ; Stagger from HIGH crashes her straight down into LOW.
    LDA.b #$00 : STA.l Manta_Stance
    REP #$20 : LDA.w #!Stance_LowDur : STA.l Manta_StanceTmr : SEP #$20
    LDA.b #$13 : STA.w $012D           ; SFX1.13 large wing swoosh
    LDA.b #$18 : STA.l BossKit_Quake
  .stag_pos
  REP #$20
  LDA.l Manta_OriginY : CLC : ADC.w #!Stance_LowY : STA.b $02
  LDA.w #$0004 : STA.b $04
  LDA.l Manta_RideState : AND.w #$00FF : CMP.w #$0001 : BNE .beside_pad
    LDA.l Manta_MPosX : BRA .clamp_stag_x
  .beside_pad
  LDA.l Manta_CloudPadX : SEC : SBC.l Manta_OriginX : CMP.w #$0080 : BCS .pad_right
    LDA.l Manta_OriginX : CLC : ADC.w #$009C : BRA .clamp_stag_x
  .pad_right
    LDA.l Manta_OriginX : CLC : ADC.w #$0064
  .clamp_stag_x
  JSR Manta_ClampStanceX
  SEP #$20
  LDA.b #$00 : JMP Manta_ApplyMotherPal

  .not_stag
  REP #$20
  LDA.l Manta_StanceTmr : BNE .have_tmr
    LDA.w #!Stance_InitLow : STA.l Manta_StanceTmr
    SEP #$20
    LDA.b #$00 : STA.l Manta_Stance
    BRL .apply_pos
  .have_tmr
  SEP #$20
  LDA.l Manta_EclTmr : ORA.l Manta_BoltTmr : ORA.l Manta_VortexTmr : ORA.l Manta_ShieldChg : ORA.l Manta_Flash+0 : BNE .apply_pos
  LDA.l Manta_State+0 : CMP.b #!MState_Charge : BEQ .apply_pos
  CMP.b #!MState_Recover : BEQ .apply_pos
  REP #$20
  LDA.l Manta_StanceTmr : DEC A : STA.l Manta_StanceTmr
  SEP #$20
  BEQ .do_flip
    ; 20f pre-switch anticipation windup: hold altitude, rumble at t=20, shimmer gold <-> crimson every 4f.
    REP #$20 : LDA.l Manta_StanceTmr : CMP.w #21 : SEP #$20 : BCS .apply_pos
    CMP.b #20 : BNE +
      LDA.b #$2D : STA.w $012E : LDA.b #$08 : STA.l BossKit_Quake
    +
    JSR Manta_MotherHold
    LDA.b $1A : AND.b #$04 : BNE + : BRL .sync_pal : +
      LDA.l Manta_Stance : EOR.b #$01 : JMP Manta_ApplyMotherPal
  .do_flip
    LDA.l Manta_Stance : EOR.b #$01 : STA.l Manta_Stance
    REP #$20
    BNE + : LDA.w #!Stance_LowDur : BRA ++ : + : LDA.w #!Stance_HighDur : ++
    STA.l Manta_StanceTmr
    SEP #$20
    LDA.b #$13 : STA.w $012D           ; SFX1.13 large wing swoosh
    LDA.b #$10 : STA.l BossKit_Quake

  .apply_pos
  ; While an eclipse or vortex holds her in place, keep Manta_MotherHold's X/Y.
  LDA.l Manta_EclTmr : ORA.l Manta_VortexTmr : BNE .sync_pal
  REP #$20
  LDA.b $00 : JSR Manta_ClampStanceX
  SEP #$20
  LDA.l Manta_Angle+0 : LSR #2 : AND.b #$3F : TAX
  LDA.l Manta_PuffOrbitY, X
  REP #$20
  JSR Manta_Sext8
  CMP.w #$8000 : ROR A : CMP.w #$8000 : ROR A ; gentle +-5 px hover bob
  STA.b $06
  LDA.l Manta_Stance : AND.w #$00FF : BEQ + : LDA.w #!Stance_HighY : BRA ++ : + : LDA.w #!Stance_LowY : ++
  CLC : ADC.b $06 : ADC.l Manta_OriginY : STA.b $02
  LDA.w #$0002 : STA.b $04
  SEP #$20
  .sync_pal
  LDA.l Manta_Stance
  JMP Manta_ApplyMotherPal
}
; M=16 in/out: clamps world X in A to [OriginX+MinX .. OriginX+MaxX] -> $00.
Manta_ClampStanceX:
{
  SEC : SBC.l Manta_OriginX
  CMP.w #!Stance_MinX : BCS + : LDA.w #!Stance_MinX : +
  CMP.w #!Stance_MaxX : BCC + : LDA.w #!Stance_MaxX : +
  CLC : ADC.l Manta_OriginX : STA.b $00
  RTS
}

; Syncs BG2 Row 5 ($7EC3A0/$7EC5A0) to A = 0 (warm gold) or 1 (HIGH crimson flare),
; overriding with 2 (blazing solar-white/amber hit-flash) on Manta_Flash+0 > 0 && ($1A & 2).
; Runs in BOTH Calm (.inactive) and Aggro phases; restores exact stance pal when Flash==0.
; Preserves X/Y and $00-$09 (target X/Y & cap live across Manta_MotherPattern!). M=8 X=8.
Manta_ApplyMotherPal:
{
  PHA
  LDA.l Manta_Flash+0 : BEQ .no_flash
  LDA.b $1A : AND.b #$02 : BEQ .no_flash
    PLA
    LDA.b #$02
    BRA Manta_SetMotherPalRaw
  .no_flash
  PLA
}
; Direct entry: A = 0 (gold), 1 (HIGH crimson), 2 (solar-white hit-flash). M=8 X=8; X/Y kept.
Manta_SetMotherPalRaw:
{
  PHX : PHY
  STA.b $0A
  ASL A : CLC : ADC.b $0A : TAX        ; 0, 3, 6
  LDA.l Manta_PalPtrs+0, X : STA.b $0C
  LDA.l Manta_PalPtrs+1, X : STA.b $0D
  LDA.l Manta_PalPtrs+2, X : STA.b $0E
  LDA.b $0A : CMP.l Manta_StancePal : BNE .load
    REP #$20
    LDY.b #$08
    LDA.b [$0C], Y : CMP.l $7EC5A8 : BEQ .ok16
    SEP #$20
  .load
  LDA.b $0A : STA.l Manta_StancePal
  REP #$20
  LDY.b #$1E
  .loop
    LDA.b [$0C], Y
    TYX
    STA.l $7EC3A0, X
    STA.l $7EC5A0, X
    DEY #2
    CPY.b #$02 : BCS .loop
  SEP #$20
  INC.b $15
  PLY : PLX
  RTS
  .ok16
  SEP #$20
  PLY : PLX
  RTS
}
Manta_PalPtrs:
  dl D8Boss_SolarBg2Pal, Manta_HighPal, Manta_FlashPal ; High/Flash tables live in Bank $79 (d8_boss_storm.asm)

; M=16 in/out: sign-extend low byte of A to 16-bit.
Manta_Sext8:
  AND.w #$00FF : EOR.w #$0080 : SEC : SBC.w #$0080
  RTS
; M=16 in/out: A = |A|.
Manta_GndAbs16:
  BPL + : EOR.w #$FFFF : INC A : +
  RTS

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
  JSR Manta_MPatCount : BEQ + : RTS : +
  LDA.l Manta_MCycle : INC A : STA.l Manta_MCycle
  LDA.l Manta_Phase2 : BNE .sweep       ; storm: she stays
  LDA.l Manta_HP+1 : BEQ .sweep         ; no Gale to stand on
  LDA.l Manta_State+0 : BNE .sweep      ; busy (charge/stagger/hurt)
  LDA.l Manta_MCycle : AND.b #$01 : BEQ .sweep
    ; Depart: leave by the near side; the Gale comes up on the far side.
    REP #$20
    LDA.l Manta_MPosX : SEC : SBC.l Manta_OriginX : CMP.w #$0080
    SEP #$20
    LDA.b #$00 : BCS + : INC A : + : STA.l Manta_MSide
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
  ; Wide passes: X = centre + 3/4 of the orbit table swing, one lap per 256 f.
  REP #$20
  LDA.l Manta_MPatTmr : LSR #2 : AND.w #$003F : TAX
  SEP #$20
  LDA.l Manta_OrbitDX, X
  REP #$20
  JSR Manta_Sext8                        ; -104..104
  STA.b $06 : CMP.w #$8000 : ROR A : CMP.w #$8000 : ROR A ; /4
  STA.b $08 : LDA.b $06 : SEC : SBC.b $08 ; 3/4
  CLC : ADC.w #$0080 : ADC.l Manta_OriginX : STA.b $00
  LDA.l Manta_OriginY : CLC : ADC.w #$0088 : STA.b $02
  LDA.w #$0003 : STA.b $04
  SEP #$20
  LDA.l Manta_RideState : CMP.b #$01 : BNE +
    LDA.b #$02 : STA.b $04             ; smoother 2 px/f sweep while Link rides Mother
  +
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
  LDA.b $1C : AND.b #$FD : STA.b $1C   ; hide BG2 cleanly while Mother is parked offscreen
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
  LDA.b $00 : SEC : SBC.l Manta_MPosX : JSR Manta_GndAbs16
  CMP.w #$0004 : BCS .out16
  LDA.b $02 : SEC : SBC.l Manta_MPosY : JSR Manta_GndAbs16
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
  LDA.b $1C : ORA.b #$02 : STA.b $1C   ; re-enable BG2 as Mother flies back in
  LDA.b #!MPat_Return : STA.l Manta_MPat
  LDA.b #$13 : STA.w $012D             ; SFX1.13 large wing swoosh
  RTS
}

; Out: $00 = off-screen X (world) for Manta_MSide. Keeps $02-$05.
Manta_MotherSideX:
{
  LDA.l Manta_MSide
  REP #$20
  BEQ + : LDA.w #-$0060 : BRA ++ : + : LDA.w #$0160 : ++
  CLC : ADC.l Manta_OriginX : STA.b $00
  SEP #$20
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
  ; Dive pass (bank $76): it sets its own path; 8 px/f lets the dash through
  ; and the tell's run to the edge; it finishes before any tell below.
  LDA.l Manta_State+1 : CMP.b #!MState_Dive : BNE +
    LDA.b #$08 : STA.b $04
    RTS
  +
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BNE .out
    LDA.l Manta_MSide
    REP #$20
    BEQ + : LDA.w #100 : BRA ++ : + : LDA.w #-100 : ++ ; she leaves right: Gale on her left
    CLC : ADC.l Manta_MPosX : SEC : SBC.l Manta_OriginX
    CMP.w #$0028 : BCS + : LDA.w #$0028 : +
    CMP.w #$00D8 : BCC + : LDA.w #$00D8 : +
    CLC : ADC.l Manta_OriginX : STA.b $00
    LDA.l Manta_MPosY : CLC : ADC.w #$0008 : STA.b $02
    LDA.w #$0003 : STA.b $04
    SEP #$20
    BRA .clear
  .out
  ; Smoother Gale orbit while Link rides her or glides in to board (not diving/telling).
  LDA.l Manta_RideState : CMP.b #$02 : BEQ .g_ride
  JSR Manta_LinkAir : BCC .clear
    LDA.b #$02 : STA.b $04 : BRA .clear
  .g_ride
  LDA.b #$02
  JSR Manta_LinkBusy : BCC + : DEC A : +
  STA.b $04
  .clear
  JMP Manta_GaleClearLink
}

; The Gale never parks over Link where he stands (the pad or the Mother's
; back): it draws in front of him there (region A), so he vanished under it at
; the Gale-solo start (scawful 2026-12-01: "A: Gale keeps clear"). The dive
; pass, the departure tell and the stagger spot set their own paths. Its body is 64x48: the
; target keeps >= 44 px across or 36 px up/down from his centre, on the side
; the Gale is on (mirrored inside the arena).
; In/out: $00/$02 = Gale target (world); $04 kept; scratch $0A. M=8.
!Manta_GaleClearX = 44
!Manta_GaleClearY = 36
Manta_GaleClearLink:
{
  LDA.l Manta_RideState : BEQ .out
  CMP.b #$02 : BEQ .out
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BEQ .out
  ; Staggered: she comes alongside at 34 px so the sword reaches her core
  ; (Manta_GaleStaggerSpot_Long); that spot is the one place she may be close.
  LDA.l Manta_State+1 : CMP.b #!MState_Staggered : BEQ .out
  REP #$20
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.b $02
  JSR Manta_GndAbs16
  CMP.w #!Manta_GaleClearY : BCS .out16
  LDA.b $22 : CLC : ADC.w #$0008 : STA.b $0A ; Link's centre X
  LDA.b $00 : SEC : SBC.b $0A
  JSR Manta_GndAbs16
  CMP.w #!Manta_GaleClearX : BCS .out16
  LDA.l Manta_GPosX : SEC : SBC.b $0A : BMI .left
    LDA.b $0A : CLC : ADC.w #!Manta_GaleClearX : BRA .set
  .left
    LDA.b $0A : SEC : SBC.w #!Manta_GaleClearX
  .set
  STA.b $00
  JSL Manta_ClampGaleX_Long|$800000    ; mirror & strictly clamp Gale inside [34..222] (0 viewport_clip)
  .out16
  SEP #$20
  .out
  RTS
}

; ---------------------------------------------------------
; Cloud pad (Buoyant Cloud-Puff spring pad): continuous lower-sky wave drift
; (Option A, scawful 2026-12-01). Never vanishes or teleports: drifts smoothly
; across X=$3F..$C1, Y=$A1..$AB (0.5x calm, 1.0x storm), eased at <= 1 px/f so
; Manta_PadCarry carries Link seamlessly on every frame. Stalls dead-still
; while a Mirror Light cast is live so the shield holds steady.
; ---------------------------------------------------------
!Pad_StartPhase = $C0             ; OrbitDX[48] = -104 -> local X = $3F (63)
!Pad_BaseY      = $00A6           ; local Y = 166 (wave 161..171, clear of HUD & HIGH Mother)

; From Manta_SyncOpenSkyFrame. M=8 X=8, DBR=$2E. Keeps X/Y.
Manta_PadUpdate_Long:
{
  PHX : PHY
  LDA.b #$00 : STA.l Manta_PadState
  LDA.l BossFx_HostStage : DEC A : CMP.b #$02 : BCC .life
    LDA.b #!Pad_StartPhase : STA.l Manta_PadPhase
    LDA.b #$00 : STA.l Manta_PadSubTick
    REP #$20
    LDA.l Manta_OriginX : CLC : ADC.w #$0040 : STA.l Manta_CloudPadX
    LDA.l Manta_OriginY : CLC : ADC.w #$00A4 : STA.l Manta_CloudPadY
    SEP #$20
    PLY : PLX
    RTL
  .life
  REP #$20
  LDA.l Manta_CloudPadX : STA.b $04    ; before this frame's drift (Manta_PadCarry)
  LDA.l Manta_CloudPadY : STA.b $06
  SEP #$20
  ; Mirror Light live or a Manta staggered: stall dead-still for steady shield & boarding.
  LDA.l Manta_EclTmr : BNE .stall_pad
  JSL Manta_AnyStaggered_Long|$800000 : BCC +
  .stall_pad
    BRL .done_move
  +
  ; Advance wave phase at calm 0.5x in both calm and storm (Option A).
  LDA.l Manta_PadSubTick : INC A : AND.b #$01 : STA.l Manta_PadSubTick
  BNE .target
  LDA.l Manta_PadPhase : INC A : STA.l Manta_PadPhase
  .target
  ; Target X = OriginX + $80 + 5/8 * OrbitDX[PadPhase >> 2] ($3F..$C1)
  LDA.l Manta_PadPhase : LSR #2 : AND.b #$3F : TAX
  LDA.l Manta_OrbitDX, X
  REP #$20
  JSR Manta_Sext8                                  ; -104..+104
  CMP.w #$8000 : ROR A : STA.b $00                 ; /2 (-52..+52)
  CMP.w #$8000 : ROR A : CMP.w #$8000 : ROR A      ; /8 (-13..+13)
  CLC : ADC.b $00                                  ; 5/8 (-65..+65)
  CLC : ADC.w #$0080 : ADC.l Manta_OriginX
  LDX.b #$00 : JSR .step1
  SEP #$20
  ; Target Y = OriginY + $A6 + PuffOrbitY[(PadPhase >> 1) & $3F] / 4 ($A1..$AB)
  LDA.l Manta_PadPhase : LSR A : AND.b #$3F : TAX
  LDA.l Manta_PuffOrbitY, X
  REP #$20
  JSR Manta_Sext8                                  ; -22..+22
  CMP.w #$8000 : ROR A : CMP.w #$8000 : ROR A      ; /4 (-5..+5)
  CLC : ADC.w #!Pad_BaseY : ADC.l Manta_OriginY
  LDX.b #$02 : JSR .step1
  SEP #$20
  .done_move
  JSR Manta_PadCarry
  PLY : PLX
  RTL
  .step1
  SEC : SBC.l Manta_CloudPadX, X : BEQ .s_ok : BPL .s_inc
    LDA.l Manta_CloudPadX, X : DEC A : BRA .s_st
  .s_inc
    LDA.l Manta_CloudPadX, X : INC A
  .s_st
  STA.l Manta_CloudPadX, X
  .s_ok
  RTS
}

; Link on the pad (standing or in a Cape jump over it) moves with its drift, so
; its footing (Manta_PadStand_Long, d8_boss_storm.asm) and the drawn
; pad stay under him. Not on a Manta, not falling, and only a <= 2 px/f drift
; step. In: $04/$06 = the pad's X/Y before this frame. M=8 X=8.
Manta_PadCarry:
{
  LDA.l Manta_RideState : DEC A : CMP.b #$02 : BCC .out ; riding the Mother/Gale
  LDA.b $5B : BNE .out
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.b $04 : JSR Manta_GndAbs16
  CMP.w #!Pad_HalfW+3 : BCS .out16
  LDA.b $20 : CLC : ADC.w #$000C+!Pad_TopY+2 : SEC : SBC.b $06 ; footing rows + 2 px either way
  CMP.w #!Pad_TopY+5 : BCS .out16
  LDX.b #$00 : JSR .chk_d : BCS .out16
  LDX.b #$02 : JSR .chk_d : BCS .out16
  LDA.b $22 : CLC : ADC.b $04 : STA.b $22
  LDA.b $20 : CLC : ADC.b $06 : STA.b $20
  .out16
  SEP #$20
  .out
  RTS
  .chk_d
  LDA.l Manta_CloudPadX, X : SEC : SBC.b $04, X : STA.b $04, X
  CLC : ADC.w #$0002 : CMP.w #$0005
  RTS
}

; Carry set when the pad is drawn this frame (always up once the sky is live).
Manta_PadVisible_Long:
{
  ; Hidden while the entry cinematic waits/uploads (steps 1-2): the sky is not up yet.
  LDA.l Manta_IntroStep : DEC A : CMP.b #$02 : BCC .no
  LDA.l Manta_PadState : BEQ .yes
  .no
  CLC
  RTL
  .yes
  SEC
  RTL
}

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
;   storm: mini 0 while Link rides Mother; mini 1 only at final HP <= 1 (Option A);
;          blocked while any spotlight/stagger/charge is live or BossKit shedding.
Manta_MiniMaySpawn_Long:
{
  PHX
  JSL Manta_CoolFrozen_Long|$800000 : BCS .no
  JSL BossKit_CanSpend|$800000 : BCC .no
  LDA.l Manta_Phase2 : BEQ .calm
    LDA.l Manta_RideState : CMP.b #$01 : BNE .no
    CPY.b #$00 : BEQ .m0_ok
      LDA.l Manta_HP+0 : CMP.b #$02 : BCS .no ; 2nd mini only when Mother HP <= 1
    .m0_ok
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
; Mirror light timeline (Manta_EclipseStep_Long, d8_boss_storm.asm).
; ---------------------------------------------------------
!Ecl_Total = 150
!Ecl_Tell  = 120
!Ecl_Beam  = 80
!Ecl_Fade  = 32

; Storm turn (or anything else) ends a running eclipse at once.
Manta_EclipseAbort:
{
  LDA.l Manta_EclTmr : BEQ .out
    LDA.b #$00 : STA.l Manta_EclTmr
    JSL Manta_SetBreather_Long|$800000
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
;   surge 110 f: full twist, the sky slides the push's way, wind, 3 of 4
;               frames push Link 1 px (0.75 px/f, walking is faster). No push
;               while he is in the air (Roc's Cape) or already falling.
;   cooldown 420-510 f between vortices (counted every other frame); bolts and
;   ambient lightning wait while one runs.
; ---------------------------------------------------------

!Vortex_Total = 170
!Vortex_Surge = 110

; M=8 X=8, X = boss slot, DBR=$2E.
Manta_VortexStep:
{
  LDA.l Manta_VortexTmr : BNE .live
  LDA.l Manta_VortexCool : BEQ .arm
    JSL Manta_CoolFrozen_Long|$800000 : BCS .wait
    LDA.b $1A : LSR A : BCS .wait
    LDA.l Manta_VortexCool : DEC A : STA.l Manta_VortexCool
    RTS
  .arm
  JSL Manta_CanArmSpotlight_Long|$800000 : BCC .wait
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
  LDA.l Manta_RideState : CMP.b #$01 : BEQ .v_mother
  CMP.b #$02 : BNE .out                ; only push while standing on a Manta
    LDA.b $1A : AND.b #$01 : BEQ .out  ; narrow Gale: 0.5 px/f
    BRA .v_chk_air
  .v_mother
  LDA.b $1A : AND.b #$03 : BEQ .out    ; Mother: 0.75 px/f
  .v_chk_air
  LDA.b $5B : CMP.b #$02 : BCS .out    ; already falling
  LDA.b $24 : BMI + : CMP.b #$06 : BCS .out : + ; airborne (Cape jump/glide)
  LDA.l Manta_VortexDir
  REP #$20
  JSR Manta_Sext8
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
  LDA.b #$00 : JSL Manta_SetBreather_Long|$800000
  LDA.b $1A : AND.b #$3F : CLC : ADC.b #210 : BCC + : LDA.b #$FF : + : STA.l Manta_VortexCool
  RTS
}

; Storm strike (stage 2): Manta_BoltStep_Long and its draw live in
; d8_boss_bank73.asm (bank $76).
