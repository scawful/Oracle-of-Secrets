; =========================================================
; Twin Cloud Mantas FastROM Overflow Bank $FE
; Wardrobe Slot 07 (Tetra) tail ($FEF060..$FEFFFF, 4,000 B, Oracle_main.asm).
; Bank $FE is already FastROM (3.58 MHz) and does not alias WRAM ($7E).
; DBR stays caller's bank ($2E / $75 / $7E / $00), so WRAM uses .l and
; low RAM ($0000-$1FFF) uses .w.
;
; Hosts:
;   - Ch5 Window-2 Sky Beam HDMA builder (BossFx_ColBuild_BankFE_Long)
;   - Cold arena & Twin Cloud Mantas init (Manta_InitArenaAndTwins_Long)
;   - Victory Heart Container spawn on Link (Manta_SpawnHeartOnLink)
; =========================================================

; Builds Ch5 Window-2 HDMA table in BossFx_ColRepA/B ($7FA700/$7FA900):
;   Mode 0 = solid/tell, Mode 1 = vertical translucent gold edges + pulse,
;   Mode 2 = horizontal translucent gold edges. Entry/exit: M=8, X=8.
BossFx_ColBuild_BankFE_Long:
{
  LDA.l BossFx_ColBuf : EOR.b #$01 : STA.l BossFx_ColBuf
  REP #$30
  LDX.w #$0000 : BIT.w #$0001 : BEQ + : LDX.w #$0200 : +
  SEP #$20
  LDA.l BossFx_ColR : SEC : SBC.l BossFx_ColL : LSR #2
  STA.b $00
  LDA.l BossFx_ColL : STA.b $04 : CLC : ADC.b $00 : STA.b $06
  LDA.l BossFx_ColR : STA.b $05 : SEC : SBC.b $00 : STA.b $07
  LDA.l BossFx_ColTop : STA.b $00
  LDA.b #$FF : STA.b $02 : STZ.b $03
  JSR .skip_seg
  STX.b $0E
  LDA.l BossFx_ColBot : CMP.b #225 : BCC + : LDA.b #224 : +
  STA.b $0C                            ; clamped ColBot (8b)
  SEC : SBC.l BossFx_ColTop : BCS + : LDA.b #$00 : +
  BNE + : BRL .tail : +
  PHA
  LDA.l BossFx_ColMode : BNE + : BRL .m0_or_m2_small : +
  LDA.b $05 : CMP.b $04 : BCS + : BRL .m0_or_m2_small : + ; hidden L>R always uses flat entry
  LDA.l BossFx_ColMode : CMP.b #$02 : BNE + : BRL .mode2 : +
  PLA
  REP #$20
  AND.w #$00FF : STA.b $02 : STA.b $0A ; $02 = H, $0A = rem
  PHB : PEA.w $7F7F : PLB : PLB        ; DBR = $7F for fast WRAM table writes
  .chunk
    LDA.b $0A : CMP.w #127 : BCC + : LDA.w #126 : +
    STA.b $08                          ; even-capped chunkLen (<= 126, or odd final rem)
    ORA.w #$0080 : SEP #$20 : STA.w BossFx_ColRepA&$FFFF, X : REP #$20 : INX
    LDA.b $08 : LSR #4 : TAY : BEQ .pair1_chk
    .pair8
      LDA.b $04
      STA.w (BossFx_ColRepA&$FFFF)+0, X
      STA.w (BossFx_ColRepA&$FFFF)+4, X
      STA.w (BossFx_ColRepA&$FFFF)+8, X
      STA.w (BossFx_ColRepA&$FFFF)+12, X
      STA.w (BossFx_ColRepA&$FFFF)+16, X
      STA.w (BossFx_ColRepA&$FFFF)+20, X
      STA.w (BossFx_ColRepA&$FFFF)+24, X
      STA.w (BossFx_ColRepA&$FFFF)+28, X
      LDA.b $06
      STA.w (BossFx_ColRepA&$FFFF)+2, X
      STA.w (BossFx_ColRepA&$FFFF)+6, X
      STA.w (BossFx_ColRepA&$FFFF)+10, X
      STA.w (BossFx_ColRepA&$FFFF)+14, X
      STA.w (BossFx_ColRepA&$FFFF)+18, X
      STA.w (BossFx_ColRepA&$FFFF)+22, X
      STA.w (BossFx_ColRepA&$FFFF)+26, X
      STA.w (BossFx_ColRepA&$FFFF)+30, X
      TXA : CLC : ADC.w #$0020 : TAX
      DEY : BNE .pair8
    .pair1_chk
    LDA.b $08 : AND.w #$000E : LSR A : TAY : BEQ .odd
    .pair1
      LDA.b $04 : STA.w (BossFx_ColRepA&$FFFF)+0, X
      LDA.b $06 : STA.w (BossFx_ColRepA&$FFFF)+2, X
      INX #4 : DEY : BNE .pair1
    .odd
    LDA.b $08 : BIT.w #$0001 : BEQ +
      LDA.b $04 : STA.w BossFx_ColRepA&$FFFF, X : INX #2
    +
    LDA.b $0A : SEC : SBC.b $08 : STA.b $0A : BEQ + : BRL .chunk : +
  SEP #$20
  LDA.w BossFx_ColPulse&$FFFF : BEQ .m1_plb
  SEC : SBC.w BossFx_ColTop&$FFFF : BCC .m1_plb
  PHX
  REP #$20
  AND.w #$00FF
  SEC : SBC.w #$0006 : BPL + : LDA.w #$0000 : +
  TAY
  LDA.w #12 : STA.b $08
  .p_lp
    CPY.b $02 : BCS .p_done
    PHY
    TYA : ASL A : CLC : ADC.b $0E
    CPY.w #126 : ADC.w #$0001
    TAX
    LDA.b $04 : STA.w BossFx_ColRepA&$FFFF, X
    PLY
    INY : DEC.b $08 : BNE .p_lp
  .p_done
  PLX
  .m1_plb
  PLB
  .tail
  SEP #$20
  LDA.b $0C : EOR.b #$FF : SEC : ADC.b #224 : STA.b $00
  LDA.b #$FF : STA.b $02 : STZ.b $03
  JSR .skip_seg
  LDA.b #$00 : STA.l BossFx_ColRepA, X
  LDA.l BossFx_ColBuf : REP #$20 : AND.w #$0001 : BEQ +
    LDA.w #BossFx_ColRepB : BRA ++
  +
    LDA.w #BossFx_ColRepA
  ++
  STA.l $004352
  SEP #$30
  RTL

  .mode2
  LDA $01, S
  CMP.b #10 : BCS .m2_fringe
  .m0_or_m2_small
    PLA : STA.b $00 : LDA.b $04 : STA.b $02 : LDA.b $05 : STA.b $03 : JSR .skip_seg : BRA .tail
  .m2_fringe
  PLA
  SEC : SBC.b #$08 : PHA
  JSR .m2_lh : JSR .m2_lh
  PLA : STA.b $00 : LDA.b $04 : STA.b $02 : LDA.b $05 : STA.b $03 : JSR .skip_seg
  JSR .m2_hl : JSR .m2_hl
  BRA .tail
  .m2_lh : JSR .m2_lit : BRA .m2_hid
  .m2_hl : JSR .m2_hid
  .m2_lit : LDA.b $04 : STA.b $02 : LDA.b $05 : STA.b $03 : BRA .m2_emit1
  .m2_hid : LDA.b #$FF : STA.b $02 : STZ.b $03
  .m2_emit1
  LDA.b #$01 : STA.l BossFx_ColRepA, X : INX
  LDA.b $02  : STA.l BossFx_ColRepA, X : INX
  LDA.b $03  : STA.l BossFx_ColRepA, X : INX
  RTS

  ; $00 lines (split at 112) of L=$02, R=$03 into BossFx_ColRepA, X.
  .skip_seg
  LDA.b $00 : BEQ .skip_done
  CMP.b #$71 : BCC + : LDA.b #$70 : +
  STA.l BossFx_ColRepA, X : STA.b $01
  LDA.b $02 : STA.l BossFx_ColRepA+1, X
  LDA.b $03 : STA.l BossFx_ColRepA+2, X
  INX #3
  LDA.b $00 : SEC : SBC.b $01 : STA.b $00
  BRA .skip_seg
  .skip_done
  RTS
}

; Cold arena & Twin Cloud Mantas initialization (relocated from Bank $79).
; Entry/exit: M=8 X=8, DBR = $2E (caller sprite bank), X = boss slot (preserved).
Manta_InitArenaAndTwins_Long:
{
  PHX
  REP #$20
  LDX.b #$00
  LDA.w #$0000
  .clr
    STA.l Manta_OriginX, X
    INX #2
    CPX.b #$80 : BCC .clr             ; clears $7ED400..$7ED47F (preserves $7ED480..$7ED48B!)
  STA.l Manta_CloudPadX
  STA.l Manta_CloudPadY
  SEP #$20
  PLX
  JSL D8Fx_Reset_Long|$800000
  LDA.b #$00 : STA.l Manta_RideState
  LDA.b #$01 : STA.l Manta_Bg2ScrollActive
  REP #$20
  LDA.w #$FFFF : STA.l Manta_GroundBlk
  LDA.w #$0000 : STA.l Manta_IslandX : STA.l Manta_IslandY
  STA.l Manta_BankSlide                ; clears $7ED4FD (BankSlide) and $7ED4FE (BankThrow)
  SEP #$20
  LDA.b #$00 : STA.l Manta_FellFlag : STA.l Manta_AggroSep
  INC A : STA.l Manta_IntroStep        ; 1 = entry cinematic armed (bank $73)

  JSL Manta_StartBossTheme|$800000

  LDA.w SprDefl, X : ORA.b #$80 : STA.w SprDefl, X
  STZ.w SprAction, X
  STZ.w SprGfx, X
  STZ.w SprFrame, X
  STZ.w SprFlash, X
  STZ.w D8Boss_Revive, X

  ; Derive exact Room $0096 512x512 pixel origin from placed sprite coords.
  LDA.b #$00 : STA.l Manta_OriginX : STA.l Manta_OriginY
  LDA.w SprXH, X : AND.b #$FE : STA.l Manta_OriginX+1
  LDA.w SprYH, X : AND.b #$FE : STA.l Manta_OriginY+1

  ; Initial Solar Mother Manta 0 right beneath arrival ($0080,$0094 matches OrbitPos(0)); Gale Manta 1 wingman ($00C8,$0060);
  ; Buoyant Cloud-Puff spring pad on West open sky ($0040,$00A4) clear of Gale wingman.
  REP #$20
  LDA.l Manta_OriginX : CLC : ADC.w #$0080
  STA.l Manta_X+0 : STA.l Manta_MotherPrevX
  LDA.l Manta_OriginY : CLC : ADC.w #$0094
  STA.l Manta_Y+0 : STA.l Manta_MotherPrevY

  LDA.l Manta_OriginX : CLC : ADC.w #$00C8
  STA.l Manta_X+2 : STA.l Manta_GalePrevX
  LDA.l Manta_OriginY : CLC : ADC.w #$0060
  STA.l Manta_Y+2 : STA.l Manta_GalePrevY

  LDA.l Manta_OriginX : CLC : ADC.w #$0040 : STA.l Manta_CloudPadX
  LDA.l Manta_OriginY : CLC : ADC.w #$00A4 : STA.l Manta_CloudPadY
  SEP #$20

  LDA.b #$05
  STA.l Manta_HP+0
  STA.l Manta_HP+1
  LDA.b #$07
  STA.l Manta_PuffMask+0
  STA.l Manta_PuffMask+1
  LDA.b #$80 : STA.l Manta_Angle+1
  LDA.b #60 : STA.l Manta_Timer+0
  LDA.b #92 : STA.l Manta_Timer+1
  LDA.b #12 : STA.l Manta_BlowTimer
  LDA.b #!MACT_IntroSeal : STA.w SprAction, X
  RTL
}

; Vanilla Explode_VerifyPrizing .not_agahnim heart container, spawned at Link (moved from Bank $79).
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
