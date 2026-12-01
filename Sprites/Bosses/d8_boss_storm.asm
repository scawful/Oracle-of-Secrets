; =========================================================
; Twin Cloud Mantas: Mirror Eclipse movement/reflect helpers and the storm
; strike (step, hit, draw), in the bank $79 wardrobe tail ($79F060..$79FFFF,
; Oracle_main.asm; the bank $76/$77 tails are full). JSL from
; d8_boss_ground.asm and d8_boss_draw.asm through the |$800000 mirror.
; =========================================================

; ---------------------------------------------------------
; Mirror Eclipse helpers (Manta_EclipseStep, d8_boss_ground.asm).
; ---------------------------------------------------------

; Carry set = the beam may arm (no strike, vortex or dive pass live). M=8.
Manta_EclMayArm_Long:
{
  LDA.l Manta_BoltTmr : ORA.l Manta_VortexTmr : BNE .no
  LDA.l Manta_State+1 : CMP.b #!MState_Dive : BEQ .no
  SEC
  RTL
  .no
  CLC
  RTL
}

; At arm (Manta_EclX = over her eye). Calm: tracking and sweeping beams in
; turn, tracking first; storm: always the sweep. Sweep: it starts 80 px to one
; side of Link (the side toward the Mother's centre) and crosses past him.
; M=8; scratch $04.
Manta_EclPickMode_Long:
{
  LDA.l Manta_EclMode : EOR.b #$01 : STA.l Manta_EclMode
  LDA.l Manta_Phase2 : BEQ +
    LDA.b #$01 : STA.l Manta_EclMode
  +
  LDA.l Manta_EclMode : BEQ .out
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.l Manta_X+0
  SEP #$20
  XBA : BMI .left_of_her
    LDA.b #$01 : STA.l Manta_EclDir
    REP #$20
    LDA.b $22 : SEC : SBC.w #72        ; centre - 80
    BRA .start
  .left_of_her
    LDA.b #$FF : STA.l Manta_EclDir
    REP #$20
    LDA.b $22 : CLC : ADC.w #88        ; centre + 80
  .start
  STA.l Manta_EclStart : STA.l Manta_EclX
  SEP #$20
  .out
  RTL
}

; Tell and beam frames (Manta_EclTmr in the tell or beam range). M=8.
;   tracking: follows Link 2 px/f in the tell, holds for its last 12 f,
;     then 1 px/f in the beam (walking outruns it).
;   sweep: the tell previews the path (start -> end, 5 px/f, 28 f), then
;     holds at the start for 12 f; the beam crosses at 3 px/f (48 f, 141 px).
;     Face up with the Mirror Shield as it reaches you, or Cape-jump over it.
; Scratch $04/$05.
Manta_EclMove_Long:
{
  LDA.l Manta_EclTmr
  CMP.b #!Ecl_Beam+1 : BCC .beam
  CMP.b #!Ecl_Beam+13 : BCC .hold
  LDA.l Manta_EclMode : BNE .preview
    LDA.b #$02 : BRA .track
  .beam
  LDA.l Manta_EclMode : BNE .sweep
    LDA.b #$01
  .track
  STA.b $04 : STZ.b $05
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.l Manta_EclX
  BEQ .done16
  BMI .left
    CMP.b $04 : BCC + : LDA.b $04 : +
    BRA .step
  .left
    EOR.w #$FFFF : INC A
    CMP.b $04 : BCC + : LDA.b $04 : +
    EOR.w #$FFFF : INC A
  .step
  CLC : ADC.l Manta_EclX : STA.l Manta_EclX
  .done16
  SEP #$20
  RTL
  .hold
  LDA.l Manta_EclMode : BEQ .out
    REP #$20 : LDA.l Manta_EclStart : STA.l Manta_EclX : SEP #$20
  .out
  RTL
  .preview
  LDA.b #!Ecl_Tell : SEC : SBC.l Manta_EclTmr : STA.b $04 ; t 0..27
  ASL #2 : CLC : ADC.b $04                                  ; 5t
  BRA .from_start
  .sweep
  LDA.b #!Ecl_Beam : SEC : SBC.l Manta_EclTmr : STA.b $04 ; t 0..47
  ASL A : CLC : ADC.b $04                                   ; 3t
  .from_start
  STA.b $04 : STZ.b $05
  LDA.l Manta_EclDir : BPL +
    REP #$20 : LDA.b $04 : EOR.w #$FFFF : INC A : STA.b $04 : SEP #$20
  +
  REP #$20
  LDA.l Manta_EclStart : CLC : ADC.b $04 : STA.l Manta_EclX
  SEP #$20
  RTL
}

; Beam reflected (Manta_EclipseHit): the shield's clink, the sword-beam ring,
; a white sky flash fading back to the fight's colours, and a quake. The
; reflected orb (state 2) flies at the Gale with its trail. M=8; $00-$03.
Manta_EclReflectFx_Long:
{
  LDA.b #$01 : STA.w $012F             ; SFX3.01 sword beam
  LDA.b #$06 : STA.w $012E             ; SFX2.06 clink
  LDA.b #$18 : STA.l BossKit_Quake
  PHY
  LDA.b #Manta_EclSky>>0  : STA.b $00
  LDA.b #Manta_EclSky>>8  : STA.b $01
  LDA.b #Manta_EclSky>>16 : STA.b $02
  LDA.b #$02 : STA.b $03
  LDA.b #!Manta_SkyCgram : LDY.b #$03
  JSL BossFx_PalSeek|$800000
  PLY
  LDA.b #$01 : JSL BossFx_PalFlash|$800000
  RTL
}

; ---------------------------------------------------------
; Cloud pad footing (Manta_UpdateRidePhysics step 3). Link stands with his
; feet in the pad's white top (no hover): on while his centre is within
; !Pad_HalfW of its X and 0..!Pad_TopY px above its Y, so he falls once his
; feet pass the top's edge (never on the blue cliff or the air beside it).
; In: $00/$02 = Link's centre (X+8, Y+12). M=8. Carry set = on the pad.
; ---------------------------------------------------------
Manta_PadStand_Long:
{
  REP #$20
  LDA.b $00 : SEC : SBC.l Manta_CloudPadX : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #!Pad_HalfW+1 : BCS .off
  LDA.b $02 : CLC : ADC.w #!Pad_TopY : SEC : SBC.l Manta_CloudPadY
  CMP.w #!Pad_TopY+1 : BCS .off
  SEP #$20
  LDA.b #$03 : STA.l Manta_RideState
  STZ.b $24                            ; feet on the top (no hover)
  LDA.l Manta_AirFrom : BEQ +          ; landed from a Manta (a Cape jump)
    LDA.b #$21 : STA.w $012F
  +
  JSL Manta_WriteGroundBlock|$800000
  SEC
  RTL
  .off
  SEP #$20
  CLC
  RTL
}

; Link in the air over the pad's top (a Cape jump or glide): the pad's updraft
; boosts the glide, as a wing draft does. M=8 X=8 in/out; keeps X/Y.
Manta_PadAirBoost_Long:
{
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.l Manta_CloudPadX
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #!Pad_HalfW+1 : BCS .out
  LDA.b $20 : CLC : ADC.w #$000C+!Pad_TopY : SEC : SBC.l Manta_CloudPadY
  CMP.w #!Pad_TopY+1 : BCS .out
  SEP #$20
  if defined("ROCS_CAPE_MANTLE_TAG_DEFINED")
    JSL RocsCape_ApplyUpdraftBoost|$800000
  endif
  .out
  SEP #$20
  RTL
}

; ---------------------------------------------------------
; Storm strike (stage 2, moved from d8_boss_ground.asm). The Mother calls
; lightning onto the spot where Link stands on a Manta's back; the markers
; ride that Manta, so walking off the spot (or a Roc's Cape jump/glide)
; dodges it.
;   one spot (the Gale is up): tell 36 f, gold ring + four star corners that
;     close in from 26 px to 8 px (blink 2/2, steady for the last 12 f);
;     strike 8 f at t = 8: bolt column + burst.
;   line (Mother's storm, the Gale down): three rings 28 px apart across his
;     row, struck in turn from one end at t = 24, 16, 8 (the first tells
;     36 f); each ring blinks 2/2 for its last 12 f. Step off the row.
; A strike hits (1 heart + recoil) when Link's centre is within the burst's
; drawn radius + !Manta_Slack and he is on the ground.
; Cooldown 110-173 f, and only while Link rides the Mother or the Gale, with
; no beam or dive pass live.
; ---------------------------------------------------------

!Bolt_Total  = 44
!BoltL_Total = 60
!Bolt_Strike = 8
!Bolt_Steady = 20
!Bolt_Gap    = 28

; M=8 X=8, X = boss slot, DBR = the boss bank. From Manta_FxCombat_Long.
Manta_BoltStep_Long:
{
  LDA.l Manta_BoltTmr : BEQ + : BRL .live : +
  LDA.l Manta_BoltCool : BEQ .arm
    DEC A : STA.l Manta_BoltCool
    RTL
  .arm
  LDA.l Manta_EclTmr : BNE .wait
  LDA.l Manta_State+1 : CMP.b #!MState_Dive : BEQ .wait
  LDA.l Manta_RideState : CMP.b #$01 : BEQ .lock
  CMP.b #$02 : BEQ .lock
  .wait
  RTL                                  ; wait until Link stands on a Manta
  .lock
  DEC A : ASL A : STA.l Manta_BoltCarrier ; 1 -> 0 (Mother), 2 -> 2 (Gale)
  PHX
  TAX
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.l Manta_X, X : STA.l Manta_BoltDX
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.l Manta_Y, X : STA.l Manta_BoltDY
  SEP #$20
  PLX
  LDA.l Manta_HP+1 : BNE .single
    LDA.b #$01 : STA.l Manta_BoltMode
    LDA.b $1A : AND.b #$40 : BEQ + : LDA.b #$FE : + : INC A ; $01 or $FF
    STA.l Manta_BoltDir
    LDA.b #!BoltL_Total
    BRA .set
  .single
    LDA.b #$00 : STA.l Manta_BoltMode
    LDA.b #!Bolt_Total
  .set
  STA.l Manta_BoltTmr
  LDA.b #$2D : STA.w $012E             ; low wind rumble: the storm gathers
  RTL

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
  PHY
  LDY.b #$02
  .k
    JSR Manta_BoltS : CMP.l Manta_BoltTmr : BNE +
      LDA.b #$26 : STA.w $012F         ; SFX3.26 lightning
      LDA.b #$14 : STA.l BossKit_Quake
      PHY
      JSR Manta_BoltHitsLink
      PLY
    +
    LDA.l Manta_BoltMode : BEQ .k_done
    DEY : BPL .k
  .k_done
  PLY
  LDA.l Manta_BoltTmr : CMP.b #!Bolt_Strike-4 : BNE +
    JSL Manta_SkyFlash_Long            ; the bolt shows on the dark sky first
  +
  RTL
  .cool
  LDA.b $1A : AND.b #$3F : CLC : ADC.b #110 : STA.l Manta_BoltCool
  RTL
}

; Y = marker (0..2; one spot uses 2). Out: A = its strike frame, 24 - 8k.
Manta_BoltS:
{
  TYA : ASL #3 : EOR.b #$FF : SEC : ADC.b #24
  RTS
}

; Y = marker. Out: $00/$02 = its centre (world). M=8. X/Y kept.
Manta_BoltCenterK:
{
  PHX
  LDA.l Manta_BoltCarrier : TAX
  REP #$20
  LDA.l Manta_X, X : CLC : ADC.l Manta_BoltDX : STA.b $00
  LDA.l Manta_Y, X : CLC : ADC.l Manta_BoltDY : STA.b $02
  SEP #$20
  PLX
  LDA.l Manta_BoltMode : BEQ .out
  CPY.b #$01 : BEQ .out
  LDA.l Manta_BoltDir
  CPY.b #$00 : BNE + : EOR.b #$FF : INC A : + ; marker 0: -dir, 2: +dir
  ASL A                                ; carry = left
  REP #$20
  BCC .right
    LDA.b $00 : SEC : SBC.w #!Bolt_Gap : STA.b $00
    BRA .done
  .right
    LDA.b $00 : CLC : ADC.w #!Bolt_Gap : STA.b $00
  .done
  SEP #$20
  .out
  RTS
}

; Y = marker, X = boss slot. M=8.
Manta_BoltHitsLink:
{
  LDA.b $5B : CMP.b #$02 : BCS .miss    ; already falling
  LDA.b $24 : BMI + : CMP.b #$06 : BCS .miss : + ; airborne (Cape jump/glide)
  JSR Manta_BoltCenterK
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.b $00
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #!Manta_BoltR+!Manta_Slack : BCS .miss16
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.b $02
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #!Manta_BoltR+!Manta_Slack : BCS .miss16
  SEP #$20
  LDA.b #$04 : STA.w SprBump, X         ; bump class 4: one heart (as the orbs)
  PHX
  JSL Sprite_AttemptDamageToPlayerPlusRecoil
  PLX
  JSL Manta_KeepLinkOnCarrier_Long
  RTS
  .miss16
  SEP #$20
  .miss
  RTS
}

; Sprite_D8Boss_Draw combat (after the minis). M=8 X=8, DBR = the boss bank.
; Into the boss's OAM block: one spot <= 5 pieces, line <= 6 (a strike's
; burst + 3 spine pieces and the 2 rings still to come).
Manta_DrawBolt_Long:
{
  LDA.l Manta_BoltTmr : BNE + : RTL : +
  PHX : PHY
  LDY.b #$02
  .k
    PHY
    JSR Manta_DrawBoltK
    PLY
    LDA.l Manta_BoltMode : BEQ .done
    DEY : BPL .k
  .done
  PLY : PLX
  RTL
}

; Y = marker. Scratch $00-$0F.
Manta_DrawBoltK:
{
  JSR Manta_BoltS : STA.b $0F          ; this marker's strike frame
  JSR Manta_BoltCenterK
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : SEC : SBC.w #$0008 : STA.b $04
  LDA.b $02 : SEC : SBC.b $E8 : SEC : SBC.w #$0008 : STA.b $06
  SEP #$20
  LDA.l Manta_BoltTmr : CMP.b $0F : BEQ .strike : BCS .tell
  ; Struck for 8 f, then gone.
  CLC : ADC.b #!Bolt_Strike : CMP.b $0F : BCC .out : BEQ .out
  .strike
    LDA.b #$C8 : STA.b $08             ; burst at the spot
    LDA.b #$2B : STA.b $0C
    JSR Manta_BoltEmit
    LDX.b #$04                         ; one spot: 4 spine pieces
    LDA.l Manta_BoltMode : BEQ .bolt
      LDX.b #$03                       ; line: 3
    .bolt
      REP #$20
      LDA.b $06 : SEC : SBC.w #$0010 : STA.b $06
      SEP #$20
      LDA.b #$AC : STA.b $08           ; forked spine, flipped per piece and frame
      TXA : EOR.b $1A : AND.b #$01 : ASL #6 : ORA.b #$2B : STA.b $0C
      JSR Manta_BoltEmit
      DEX : BNE .bolt
  .out
  RTS

  .tell
  ; Ring; in the line, it blinks 2/2 for its last 12 f.
  SEC : SBC.b $0F : STA.b $0E          ; frames to its strike
  LDA.l Manta_BoltMode : BEQ .ring
    LDA.b $0E : CMP.b #12 : BCS .ring
    LDA.b $1A : AND.b #$02 : BEQ .out
  .ring
  LDA.b #$AA : STA.b $08               ; ring
  LDA.b #$2D : STA.b $0C               ; SP-6 gold (wing drafts are SP-3 blue)
  JSR Manta_BoltEmit
  LDA.l Manta_BoltMode : BNE .out      ; the line shows rings only
  LDA.b $0E : CMP.b #!Bolt_Steady-!Bolt_Strike : BCC .reticle
  LDA.b $1A : AND.b #$02 : BEQ .out
  .reticle
  ; Corner offset d = 8 + (frames to strike) / 2; 8x8 corner tiles of the star.
  LDA.b $0E : LSR A : CLC : ADC.b #$08 : STA.b $0A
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
  RTS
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
