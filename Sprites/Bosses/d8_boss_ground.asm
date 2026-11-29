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
  JSL Manta_FxGolden
  JSL Manta_RestoreGroundBlock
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
  JSL BossFx_Tick
  JSL BossKit_FrameEnd                 ; finale booms set BossKit_Quake
  REP #$20
  LDA.l Manta_IslandX : STA.b $22
  LDA.l Manta_IslandY : STA.b $20
  SEP #$20
  LDA.b #$01 : STA.w $02E4
  RTL
}

; After a fall, put Link back on the first living carrier (Mother, Gale, pad)
; with a short drop-in hop. M=8 X=8.
Manta_RespawnOnCarrier:
{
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
  JSL Manta_PinLinkToIsland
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
  JSL Manta_SyncOpenSkyFrame_Long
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
  JSL BossFx_Release                   ; sky stays gold; HDMA ch6 + mosaic off before the ceremony
  LDA.b #$00 : STA.l BossKit_Quake     ; no quake ticker after this: drop any shake offset
  STZ.w $011A : STZ.w $011B : STZ.w $011C : STZ.w $011D
  JSL Manta_SpawnHeartOnLink
  LDA.b #$05 : STA.w SprAction, X      ; !MACT_Hold
  RTL
}


; Action 5: Link waits on the Sanctuary Cloud while the heart and the falling
; 8th Essence (aimed at Link, Dungeons/sky_d8_award.asm) land on him. Once the
; essence is owned the native ceremony draws the cloud; BG2 (the Mother's
; layer) is switched off so the native scroll cannot bring her back.
Manta_RunHold_Long:
{
  JSL Manta_SyncOpenSkyFrame_Long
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
    JSL BossKit_Reset                  ; quake/meter may hold another fight's bytes
    PHY
    LDA.b #$02 : LDY.b #$01
    JSL BossFx_WaveStart               ; carry clear = ch6 busy: fight goes on without the wave
    PLY
    LDA.b #$01 : STA.l BossFx_HostStage
  .started
  CMP.b #$01 : BNE .storm
    LDA.l Manta_Phase2 : BEQ .tick
    ; Storm turn.
    LDA.b #$02 : STA.l BossFx_HostStage
    LDA.b #$06 : JSL BossFx_MosaicPulse
    PHY
    LDA.b #Manta_StormSky>>0  : STA.b $00
    LDA.b #Manta_StormSky>>8  : STA.b $01
    LDA.b #Manta_StormSky>>16 : STA.b $02
    LDA.b #$03 : STA.b $03
    LDA.b #!Manta_SkyCgram : LDY.b #$03
    JSL BossFx_PalSeek
    LDA.b #$06 : LDY.b #$02
    JSL BossFx_WaveSet
    PLY
    LDA.b #$26 : STA.w $012F           ; SFX3.26 lightning
    LDA.b #$28 : STA.l BossKit_Quake
    BRA .tick
  .storm
  ; Ambient lightning once the storm colours have settled.
  LDA.l BossFx_PalCount : BNE .tick
  LDA.b $1A : BEQ .flash
  CMP.b #$A0 : BNE .tick
  .flash
    LDA.b #Manta_StormSky>>0  : STA.b $00
    LDA.b #Manta_StormSky>>8  : STA.b $01
    LDA.b #Manta_StormSky>>16 : STA.b $02
    LDA.b #$01 : STA.b $03
    PHY
    LDA.b #!Manta_SkyCgram : LDY.b #$03
    JSL BossFx_PalSeek
    PLY
    LDA.b #$01 : JSL BossFx_PalFlash
    LDA.b #$26 : STA.w $012F
    LDA.b #$0C : STA.l BossKit_Quake
  .tick
  JSL BossFx_Tick
  JSL BossKit_FrameEnd                 ; quake ticker + load meter (D8 set Quake but never ran it)
  RTL
}

; Both Mantas down (Manta_RaiseSanctuaryIsland). M=8 X=8.
Manta_FxGolden:
{
  PHY
  LDA.b #$03 : STA.l BossFx_HostStage
  LDA.b #$00 : LDY.b #$01
  JSL BossFx_WaveSet
  LDA.b #Manta_GoldenSky>>0  : STA.b $00
  LDA.b #Manta_GoldenSky>>8  : STA.b $01
  LDA.b #Manta_GoldenSky>>16 : STA.b $02
  LDA.b #$02 : STA.b $03
  LDA.b #!Manta_SkyCgram : LDY.b #$03
  JSL BossFx_PalSeek
  PLY
  RTL
}

; BGR15. Room sky: $7EAF, $7FD3, $7FF7 (!SKY_ROOM_COLOR1-3).
Manta_StormSky:  dw $38E6, $4D8B, $5E51 ; navy, slate, grey-blue
Manta_GoldenSky: dw $32DF, $4B7F, $67FF ; amber, gold, cream

