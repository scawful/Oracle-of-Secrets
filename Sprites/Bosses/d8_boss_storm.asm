; =========================================================
; Twin Cloud Mantas: Mirror Eclipse movement/reflect helpers and the storm
; strike (step, hit, draw), in the bank $79 wardrobe tail ($79F060..$79FFFF,
; Oracle_main.asm; the bank $76/$77 tails are full). JSL from
; d8_boss_ground.asm and d8_boss_draw.asm through the |$800000 mirror.
; =========================================================

; Mirror light tuning (Manta_EclipseStep_Long).
!Shield_Charged = 12
!Shield_Hold    = 180
!Shield_Immune  = 10
!LightBolt_V    = 7
!Pad_CastWait   = 55
!Cue_Tick       = $01                  ; Manta_ShieldCue: armed tick played this cast
!Cue_Absorb     = $02                  ; absorbing this frame
!Cue_Armed      = $04                  ; would absorb now, light in reach
!Cue_Held       = $08                  ; absorbed last frame (a sweep holds on the shield)
!Cue_Fired      = $10                  ; fired during this cast

; ---------------------------------------------------------
; Mirror light helpers (Manta_EclipseStep_Long, below).
; ---------------------------------------------------------

; Carry set = the beam may arm (no breather, spotlight, stagger, or charged shield). M=8.
Manta_EclMayArm_Long:
{
  JML Manta_CanArmSpotlight_Long|$800000
}

; At arm (Manta_EclX = 48 px beside Link, away from the caster).
;   calm: tracking (0) and sweeping (1) columns in turn, tracking first.
;   storm: the sweep and a side band in turn. Band (2 = from the left,
;     3 = from the right): the light enters from the screen side away from
;     the caster along Link's row (Manta_EclX = its world Y), tracked like the
;     column; he absorbs it facing that side ($2F 4 / 6).
;   Sweep: it starts 80 px to one side of Link (the caster's side) and
;     crosses past him.
; M=8; scratch $04/$05.
Manta_EclPickMode_Long:
{
  LDA.l Manta_Phase2 : BNE .storm
    LDA.l Manta_EclMode : EOR.b #$01 : AND.b #$01 : STA.l Manta_EclMode
    BNE .sweep
    RTL
  .storm
  LDA.l Manta_EclMode : CMP.b #$02 : BCS .to_sweep
    JSR .dx
    LDA.b #$03 : BIT.b $05 : BPL + : LDA.b #$02 : + ; Link right of her: from the right
    STA.l Manta_EclMode
    REP #$20
    LDA.b $20 : CLC : ADC.w #$000C-40 : STA.l Manta_EclX ; the line starts 40 px above his row
    SEP #$20
    RTL
  .to_sweep
  LDA.b #$01 : STA.l Manta_EclMode
  .sweep
  JSR .dx
  LDA.b $05 : BPL + : LDA.b #$FF : BRA ++ : + : LDA.b #$01 : ++
  STA.l Manta_EclDir
  REP #$20
  BPL + : LDA.w #88 : BRA ++ : + : LDA.w #-72 : ++ ; left_of_her: +88, right: -72
  CLC : ADC.b $22
  STA.l Manta_EclStart : STA.l Manta_EclX
  SEP #$20
  RTL

  ; $04 = Link's centre X - the caster's X (word).
  .dx
  PHX
  LDA.l Manta_LightCaster : ASL A : TAX
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.l Manta_X, X : STA.b $04
  SEP #$20
  PLX
  RTS
}

; A = the facing that absorbs the light now: column up (0), band from the
; left 4, from the right 6. M=8; X kept.
Manta_LightFacing:
{
  PHX
  LDA.l Manta_EclMode : AND.b #$03 : TAX
  LDA.l .face, X
  PLX
  RTS
  .face : db $00, $00, $04, $06
}

; M=16 in/out: A = |Link's centre - Manta_EclX| on the light's axis (X for a
; column, Y for a band).
Manta_LightAxisDelta:
{
  LDA.l Manta_EclMode : AND.w #$0002 : BEQ +
    LDA.b $20 : CLC : ADC.w #$000C : BRA ++
  +
  LDA.b $22 : CLC : ADC.w #$0008
  ++
  SEC : SBC.l Manta_EclX
  JMP Manta_StormAbs16
}
; M=16 in/out: A = |A|.
Manta_StormAbs16:
{
  BPL + : EOR.w #$FFFF : INC A : +
  RTS
}
; M=16 in/out: sign-extend low byte of A to 16-bit.
Manta_StormSext8:
{
  AND.w #$00FF : EOR.w #$0080 : SEC : SBC.w #$0080
  RTS
}
; M=8 in/out: Carry SET if Link is grounded (not falling $5B<2 and not airborne $24<6 or $24<0).
Manta_LinkOnGround:
{
  LDA.b $5B : CMP.b #$02 : BCS .no
  LDA.b $24 : BMI .yes : CMP.b #$06 : BCS .no
  .yes : SEC : RTS
  .no  : CLC : RTS
}

; Tell and beam frames (Manta_EclTmr in the tell or beam range). M=8.
;   tracking: follows Link 2 px/f in the tell, holds for its last 12 f,
;     then 1 px/f in the beam (walking outruns it).
;   sweep: the tell previews the path (start -> end, 5 px/f, 28 f), then
;     holds at the start for 12 f; the beam crosses at 3 px/f (48 f, 141 px).
;     Face up with the Mirror Shield as it reaches you (it holds on the shield
;     while absorbed), or Cape-jump over it.
;   band: tracked like the column, along Link's row.
;   Once Link fires the held light, a tracking beam / band stops following him.
; Scratch $04/$05.
Manta_EclMove_Long:
{
  LDA.l Manta_EclTmr
  CMP.b #!Ecl_Beam+1 : BCC .beam
  CMP.b #!Ecl_Beam+13 : BCC .hold
  LDA.l Manta_EclMode : CMP.b #$01 : BEQ .preview
    LDA.b #$02 : BRA .track
  .beam
  LDA.l Manta_EclMode : CMP.b #$01 : BEQ .sweep
    LDA.l Manta_ShieldCue : AND.b #!Cue_Fired : BNE .out ; fired: it stops following
    LDA.b #$01
  .track
  STA.b $04 : STZ.b $05
  REP #$20
  LDA.l Manta_EclMode : AND.w #$0002 : BEQ +
    LDA.b $20 : CLC : ADC.w #$000C : BRA ++ ; band: his row
  +
  LDA.b $22 : CLC : ADC.w #$0008
  ++
  SEC : SBC.l Manta_EclX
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
  LDA.l Manta_EclMode : CMP.b #$01 : BNE .out
    REP #$20 : LDA.l Manta_EclStart : STA.l Manta_EclX : SEP #$20
  .out
  RTL
  .preview
  LDA.b #!Ecl_Tell : SEC : SBC.l Manta_EclTmr : STA.b $04 ; t 0..27
  ASL #2 : CLC : ADC.b $04                                  ; 5t
  BRA .from_start
  .sweep
  ; The beam crosses 3 px/f from where the hold left it; a Mirror Shield that
  ; absorbed it last frame holds it in place (Manta_LightHit).
  LDA.l Manta_ShieldCue : AND.b #!Cue_Held : BNE .out
  LDA.l Manta_EclDir
  REP #$20
  BMI + : LDA.w #3 : BRA ++ : + : LDA.w #-3 : ++
  CLC : ADC.l Manta_EclX : STA.l Manta_EclX
  SEP #$20
  RTL
  .from_start
  STA.b $04 : STZ.b $05
  LDA.l Manta_EclDir
  REP #$20
  BPL + : LDA.b $04 : EOR.w #$FFFF : INC A : BRA ++ : + : LDA.b $04 : ++
  CLC : ADC.l Manta_EclStart : STA.l Manta_EclX
  SEP #$20
  RTL
}

; ---------------------------------------------------------
; Mirror light (scawful 2026-11-30 redesign; was the Mother-only eclipse in
; d8_boss_ground.asm). The Manta Link is NOT standing on calls light from the
; sky: a vertical column (absorb facing up). It never casts at a Link on its
; own back; with one Manta left it casts only at a Link who has stood on the
; cloud pad for !Pad_CastWait frames.
;   eclipse 30 f: sky seeks to violet, Agahnim-charge sound, the caster's weak
;                 spot glows (Mother: eye; Gale: rolls belly-up, core lit)
;   tell    40 f: a thin gold line tracks Link (or previews the sweep)
;   beam    48 f: the column widens to 20 px, laser sound + quake, the caster's
;                 weak spot flashes. On the ground inside it with the Mirror
;                 Shield facing the light, idle (no sword, no Gust Jar): Link
;                 ABSORBS it - the column stops at his shield, the shield glows.
;                 Otherwise (after the 6 f grace, outside the 10 f release
;                 immunity) it burns him once: 2 hearts. No hit in the air.
;   fade    32 f, then cooldown 300-426 f (counted every other frame).
; Absorbed >= !Shield_Charged f: the shield holds the light (!Shield_Hold f
; after the light ends; the caster's weak spot stays lit). Turning to any other
; facing fires it (sword / Gust Jar neither fire nor cancel): a bright bolt that
; homes on the caster's weak spot when that lies within +-45 deg of the facing,
; else flies straight off (miss). It never hits the Manta Link stands on. Hit:
; strips a Cloud Armor puff or staggers (Manta_ReflectHitApply_Long). Unfired
; after !Shield_Hold f it fizzles. While casting or charged-for, the caster is
; biased out of the cone above Link (Manta_CastBias_Long), so the light's
; direction never holds the target.
; ---------------------------------------------------------

; From Manta_FxCombat_Long (every combat frame, calm and storm). M=8 X=8,
; X = boss slot (kept), DBR = $2E.
Manta_EclipseStep_Long:
{
  PHY
  LDA.l Manta_RideState : CMP.b #$03 : BEQ +
    LDA.b #$00 : BRA ++
  +
  LDA.l Manta_PadTime : INC A : BNE ++ : DEC A
  ++
  STA.l Manta_PadTime
  LDA.l Manta_ShieldCue : AND.b #!Cue_Absorb : ASL #2 : STA.b $00 ; -> !Cue_Held
  LDA.l Manta_ShieldCue : AND.b #!Cue_Tick|!Cue_Fired : ORA.b $00 : STA.l Manta_ShieldCue
  JSR Manta_ShieldTick                 ; release first: a turn that fires is not a burn
  JSR Manta_EclipseCore
  JSR Manta_GaleFlipTick
  PLY
  RTL
}

Manta_EclipseCore:
{
  LDA.l Manta_EclTmr : BEQ + : BRL .live : +
  LDA.l Manta_EclCool : BEQ .arm
    JSL Manta_CoolFrozen_Long|$800000 : BCS .wait
    LDA.b $1A : LSR A : BCS .wait
    LDA.l Manta_EclCool : DEC A : STA.l Manta_EclCool
  .wait
  RTS
  .arm
  LDA.l Manta_ShieldChg : BNE .wait    ; one charge at a time
  JSR Manta_PickCaster : BCC .wait
  STA.l Manta_LightCaster
  LDA.l BossFx_PalCount : BNE .wait
  JSL Manta_EclMayArm_Long : BCC .wait ; one demand at a time (strike, vortex, dive)
  PHY
  LDA.b #$02 : LDY.b #$01              ; cut the Mother (main BG2) and the sky (sub BG1)
  JSL BossFx_ColumnStart|$800000
  PLY
  BCC .wait                            ; ch5/window 2 busy: no eclipse this time
  JSR Manta_EclFullSpan
  LDA.b #$00 : TAY
  JSL BossFx_ColumnSet|$800000         ; hidden until the tell
  PHX
  LDA.l Manta_LightCaster : ASL A : TAX
  REP #$20
  LDA.l $7EC5E2 : STA.l Manta_EclSky
  LDA.l $7EC5E4 : STA.l Manta_EclSky+2
  LDA.l $7EC5E6 : STA.l Manta_EclSky+4
  ; The light falls from the sky beside Link (48 px off, away from the caster),
  ; never out of the caster itself.
  LDA.b $22 : CLC : ADC.w #$0008 : STA.b $00
  SEC : SBC.l Manta_X, X : BMI +
    LDA.b $00 : CLC : ADC.w #48 : BRA ++
  +
    LDA.b $00 : SEC : SBC.w #48
  ++
  STA.l Manta_EclX
  SEP #$20
  PLX
  JSL Manta_EclPickMode_Long           ; tracking / sweeping beam, in turn
  LDA.b #$00 : STA.l Manta_EclFlags : STA.l Manta_ShieldAbs : STA.l Manta_ShieldCue
  LDA.b #!Ecl_Total : STA.l Manta_EclTmr
  LDA.b #$01 : LDY.b #$00 : JSR Manta_EclSeekSky
  LDA.b #$27 : STA.w $012F             ; SFX3.27 Agahnim charge
  RTS

  .live
  DEC A : STA.l Manta_EclTmr : BNE + : BRL .end : +
  CMP.b #!Ecl_Tell+1 : BCC + : RTS : +
  CMP.b #!Ecl_Fade+1 : BCS + : BRL .fade : +
  ; The caster died, staggered, or took a hit mid-cast: fade the light immediately.
  JSL Manta_EclCasterBad_Long|$800000 : BCC +
    LDA.b #!Ecl_Fade : STA.l Manta_EclTmr
    BRL .fade
  +
  JSL Manta_EclMove_Long
  JSR Manta_EclFullSpan                ; full height unless absorbed below
  LDA.l Manta_EclTmr : CMP.b #!Ecl_Beam+1 : BCC .beam
    ; Tell: 2 px gold line, pulsing; steady and bright once it locks.
    LDA.l Manta_EclTmr : CMP.b #!Ecl_Beam+13 : BCC .tell_hi
    LDA.b $1A : AND.b #$04 : BNE .tell_hi
      LDA.b #$00 : BRA .tell_col
    .tell_hi
    LDA.b #$03
    .tell_col
    JSR Manta_EclColRgb
    LDA.b #$FF : JSR Manta_BandSpan      ; a band's tell line crosses the screen
    LDA.b #$01 : STA.b $06
    JSR Manta_LightArmedCue
    LDY.b #$01
    BRL Manta_LightPlace
  .beam
  CMP.b #!Ecl_Beam : BNE +
    LDA.b #$19 : STA.w $012F           ; SFX3.19 laser shot
    LDA.b #$10 : STA.l BossKit_Quake
    ; The caster's weak spot flashes as it lands (Manta_CueBlink, bank $76).
  +
  LDA.b $1A : AND.b #$02 : BEQ + : LDA.b #$09 : BRA ++ : + : LDA.b #$06 : ++
  JSR Manta_EclColRgb
  ; A band enters from its side, 40 px/f.
  LDA.b #!Ecl_Beam : SEC : SBC.l Manta_EclTmr : INC A
  CMP.b #$07 : BCC + : LDA.b #$06 : +
  ASL #3 : STA.b $04 : ASL #2 : CLC : ADC.b $04
  JSR Manta_BandSpan
  ; Half width 2, 4, 6, 8, 10 over the first frames.
  LDA.b #!Ecl_Beam : SEC : SBC.l Manta_EclTmr : INC A : ASL A
  CMP.b #10 : BCC + : LDA.b #10 : +
  STA.b $06
  PHA
  JSR Manta_LightArmedCue
  JSR Manta_LightHit
  JSR Manta_LightCutHeld
  PLY
  BRL Manta_LightPlace

  .fade
  CMP.b #!Ecl_Fade : BNE +
    LDA.b #$02 : LDY.b #$03 : JSR Manta_EclSeekSky
  +
  JSR Manta_EclFullSpan
  LDA.b #$0C : JSR Manta_EclColRgb
  LDA.b #$FF : JSR Manta_BandSpan
  LDA.l Manta_EclTmr : LSR #2 : CMP.b #10 : BCC + : LDA.b #10 : +
  STA.b $06
  JSR Manta_LightCutHeld
  LDY.b $06
  BRL Manta_LightPlace

  .end
  JSL BossFx_ColumnStop|$800000
  LDA.b #$00 : JSL Manta_SetBreather_Long|$800000
  LDA.b $1A : AND.b #$3F : CLC : ADC.b #180 : STA.l Manta_EclCool
  RTS
}

Manta_EclFullSpan:
  LDA.b #$00 : LDY.b #224
  JSL BossFx_ColumnSpan|$800000
  RTS

; A = RGB table offset (0, 3, 6, 9, 12). M=8 X=8; X/Y kept.
Manta_EclColRgb:
{
  PHX
  TAX
  LDA.l .rgb+0, X : STA.b $00
  LDA.l .rgb+1, X : STA.b $01
  LDA.l .rgb+2, X : STA.b $02
  PLX
  JSL BossFx_ColumnColor|$800000
  RTS
  .rgb
  db 14, 11,  4 ; +0  dim tell
  db 22, 17,  7 ; +3  bright tell
  db 31, 29, 18 ; +6  beam A
  db 31, 27, 12 ; +9  beam B
  db 24, 20, 10 ; +12 fade
}

; A = step, Y = 0 (Manta_EclipseSky) or 3 (Manta_EclSky). M=8 X=8; X/Y kept.
Manta_EclSeekSky:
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
  .ptrs : dl Manta_EclipseSky, Manta_EclSky
}

; Y = half width. Puts the column at Manta_EclX on screen (hidden off screen);
; a band: rows Manta_EclX +- Y, columns Manta_EclStart (L) .. +1 (R).
Manta_LightPlace:
{
  LDA.l Manta_EclMode : CMP.b #$02 : BCS .band
  REP #$20
  LDA.l Manta_EclX : SEC : SBC.b $E2
  CMP.w #$0100 : SEP #$20 : BCC +
    LDY.b #$00
  +
  JSL BossFx_ColumnSet|$800000
  RTS
  .band
  STY.b $0E
  REP #$20
  LDA.l Manta_EclX : SEC : SBC.b $E8
  CMP.w #224
  SEP #$20
  BCS .hide
  LDY.b $0E : BEQ .hide
  STA.b $0C
  SEC : SBC.b $0E : BCS + : LDA.b #$00 : +
  STA.b $0D
  LDA.b $0C : CLC : ADC.b $0E : INC A
  CMP.b #225 : BCC + : LDA.b #224 : +
  TAY : LDA.b $0D
  JSL BossFx_ColumnSpan|$800000
  LDA.l Manta_EclStart+1 : TAY
  LDA.l Manta_EclStart
  JSL BossFx_ColumnLR|$800000
  RTS
  .hide
  LDA.b #$FF : LDY.b #$00
  JSL BossFx_ColumnLR|$800000
  RTS
}

; A = a band's reach from its side (px). Band only: Manta_EclStart = left,
; +1 = right screen X. M=8; scratch $04.
Manta_BandSpan:
{
  STA.b $04
  LDA.l Manta_EclMode : CMP.b #$02 : BCC .out
  BNE .right
    LDA.b #$00 : STA.l Manta_EclStart
    LDA.b $04 : STA.l Manta_EclStart+1
    RTS
  .right
    LDA.b #$FF : STA.l Manta_EclStart+1
    SEC : SBC.b $04 : STA.l Manta_EclStart
  .out
  RTS
}

; Out: carry set + A = the caster (0 Mother, 1 Gale), or carry clear. M=8.
;   both up:   on the Mother -> the Gale; on the Gale -> the Mother; on the
;              pad -> the Mother (the Gale while she is away). In the air: none.
;   one left:  only at a Link on the pad for !Pad_CastWait frames.
Manta_PickCaster:
{
  LDA.l Manta_HP+0 : BEQ .gale_only
  LDA.l Manta_State+0 : CMP.b #!MState_Dead : BEQ .gale_only ; parked away at her floor
  LDA.l Manta_HP+1 : BEQ .mother_only
  LDA.l Manta_RideState : CMP.b #$01 : BEQ .gale
  CMP.b #$02 : BEQ .mother
  CMP.b #$03 : BNE .no
    JSR .mother : BCS .yes
    BRA .gale
  .mother_only
  JSR .on_pad : BCC .no
  .mother
  LDA.l Manta_State+0 : BNE .no        ; orbiting only (never cast while staggered/hurt/charging)
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BCS .no ; leaving or away
  LDA.b #$00
  .yes
  SEC
  RTS
  .gale_only
  LDA.l Manta_HP+1 : BEQ .no
  JSR .on_pad : BCC .no
  .gale
  LDA.l Manta_State+1 : BNE .no        ; orbiting only (not charging, staggered, diving)
  LDA.b #$01
  SEC
  RTS
  .no
  CLC
  RTS
  .on_pad
  LDA.l Manta_RideState : CMP.b #$03 : BNE .no
  LDA.l Manta_PadTime : CMP.b #!Pad_CastWait
  RTS                                  ; carry set = long enough
}

; Carry set when Link would absorb the light now: on the ground, Mirror Shield,
; facing up (the column), not swinging, no Gust Jar. M=8.
Manta_ShieldReady:
{
  JSR Manta_LinkOnGround : BCC .no
  LDA.l $7EF35A : CMP.b #$03 : BNE .no
  JSR Manta_LightFacing : CMP.b $2F : BNE .no ; facing the light (column up, band its side)
  LDA.b $3C : ORA.b $4B : ORA.b $4D : BNE .no
  LDA.w !Manta_GustState : BNE .no
  SEC
  RTS
  .no
  CLC
  RTS
}

; Tell/beam: the light is in reach (|line - Link| < 24) and Link would absorb
; it: !Cue_Armed (the glint at his shield) and a soft tick once per cast. M=8.
Manta_LightArmedCue:
{
  REP #$20
  JSR Manta_LightAxisDelta
  CMP.w #24
  SEP #$20
  BCS .out
  JSR Manta_ShieldReady : BCC .out
  LDA.l Manta_ShieldCue : ORA.b #!Cue_Armed : STA.l Manta_ShieldCue
  AND.b #!Cue_Tick : BNE .out
    LDA.l Manta_ShieldCue : ORA.b #!Cue_Tick : STA.l Manta_ShieldCue
    LDA.b #$06 : STA.w $012E           ; SFX2.06 soft clink: the shield is up
  .out
  RTS
}

; Beam frames. $06 = half width; Link's centre within it + !Manta_Slack is in
; the light. Absorb (the column stops at his shield) or burn. X = boss slot.
Manta_LightHit:
{
  JSR Manta_LinkOnGround : BCS + : RTS : +
  LDA.b $06 : CLC : ADC.b #!Manta_Slack : STA.b $00 : STZ.b $01
  REP #$20
  JSR Manta_LightAxisDelta
  CMP.b $00
  SEP #$20
  BCC + : RTS : +
  JSR Manta_ShieldReady : BCS + : BRL .burn : +
  ; Absorb.
  LDA.l Manta_ShieldCue : ORA.b #!Cue_Absorb : STA.l Manta_ShieldCue
  JSR Manta_LightFacing : STA.l Manta_ShieldDir
  LDA.l Manta_LightCaster : STA.l Manta_ShieldTgt
  LDA.l Manta_ShieldAbs : INC A : BNE + : DEC A : +
  STA.l Manta_ShieldAbs
  CMP.b #$01 : BNE +
    LDA.b #$2A : STA.w $012F           ; SFX3.2A shimmer: the light meets the shield
  +
  LDA.l Manta_ShieldAbs : CMP.b #!Shield_Charged : BCC .cut
    BNE +
      LDA.b #$36 : STA.w $012F         ; SFX3.36: the shield is charged
    +
    LDA.b #!Shield_Hold : STA.l Manta_ShieldChg
  .cut
  JMP Manta_LightCut
  .out
  RTS
  .burn
  LDA.l Manta_ShieldImm : BNE .out     ; just fired: 10 f to step out
  LDA.l Manta_EclFlags : BNE .out      ; once per beam
  ; Grace: the first 6 beam frames do not burn (time to face up).
  LDA.l Manta_EclTmr : CMP.b #!Ecl_Beam-5 : BCS .out
  LDA.b #$01 : STA.l Manta_EclFlags
  LDA.b #$05 : STA.w SprBump, X        ; bump class 5: 2 hearts (green mail)
  PHX
  JSL Sprite_AttemptDamageToPlayerPlusRecoil
  PLX
  JSL Manta_KeepLinkOnCarrier_Long|$800000
  RTS
}

; The light stops at Link's shield: a column lights rows 0 .. his shield, a
; band ends at his shield on its side. M=8.
Manta_LightCut:
{
  LDA.l Manta_EclMode : CMP.b #$02 : BCS .cut_band
  ; The light stops at the shield: lit rows 0 .. his shield (screen Y + 4).
  REP #$20
  LDA.b $24 : JSR Manta_StormSext8
  STA.b $00
  LDA.b $20 : SEC : SBC.b $E8 : SEC : SBC.b $00 : CLC : ADC.w #$0004
  BPL + : LDA.w #$0000 : +
  CMP.w #224 : BCC + : LDA.w #224 : +
  SEP #$20
  TAY : LDA.b #$00
  JSL BossFx_ColumnSpan|$800000
  .out
  RTS
  .cut_band
  ; A band stops at the shield on his side: from the left at his X + 3, from
  ; the right at his X + 12 (screen).
  REP #$20
  LDA.b $22 : SEC : SBC.b $E2
  SEP #$20
  STA.b $00
  LDA.l Manta_EclMode : CMP.b #$03 : BEQ .from_right
    LDA.b $00 : CLC : ADC.b #$03
    CMP.l Manta_EclStart+1 : BCS + : STA.l Manta_EclStart+1 : +
    RTS
  .from_right
    LDA.b $00 : CLC : ADC.b #$0C
    CMP.l Manta_EclStart : BCC + : STA.l Manta_EclStart : +
    RTS
}

; Once Link holds the light or has fired it this cast, it ends at him (as an
; absorb does) while he stands in its lane, through the beam and the fade,
; instead of crossing the whole screen. The lane is the beam's full half
; width (10) + slack, also while the fade narrows it. M=8; X kept.
Manta_LightCutHeld:
{
  LDA.l Manta_ShieldChg : BNE .lane
  LDA.l Manta_ShieldCue : AND.b #!Cue_Fired : BEQ .out
  .lane
  LDA.b #10+!Manta_Slack : STA.b $00 : STZ.b $01
  REP #$20
  JSR Manta_LightAxisDelta
  CMP.b $00
  SEP #$20
  BCS .out
  JMP Manta_LightCut
  .out
  RTS
}

; Charge: release on a turn, count down after the light, fizzle. M=8.
Manta_ShieldTick:
{
  LDA.l Manta_ShieldImm : BEQ + : DEC A : STA.l Manta_ShieldImm : +
  LDA.l Manta_ShieldChg : BEQ .out
  PHX
  LDA.l Manta_ShieldTgt : TAX
  LDA.l Manta_State, X : CMP.b #!MState_Dead : BNE +
    LDA.b #$00                         ; parked away at her floor: as if down
    BRA ++
  +
  LDA.l Manta_HP, X
  ++
  PLX
  CMP.b #$00 : BEQ .fizzle             ; the target is down (or away)
  LDA.b $2F : CMP.l Manta_ShieldDir : BEQ .hold
  LDA.b $3C : ORA.w !Manta_GustState : BNE .hold ; sword / Jar: no fire, no cancel
  LDA.b $5B : CMP.b #$02 : BCS .hold   ; falling
  JMP Manta_ShieldFire
  .hold
  LDA.l Manta_EclTmr : CMP.b #!Ecl_Fade+1 : BCS .out ; the light is still on: held full
  LDA.l Manta_ShieldChg : DEC A : STA.l Manta_ShieldChg : BNE .out
  .fizzle
  LDA.b #$00 : STA.l Manta_ShieldChg : STA.l Manta_ShieldAbs
  LDA.b #$05 : STA.w $012E             ; SFX2.05 pop: the held light fizzles
  .out
  RTS
}

; Fires the held light along Link's facing (orb state 3). No free orb slot:
; the charge waits a frame. M=8; X kept.
Manta_ShieldFire:
{
  PHX : PHY
  LDX.b #$00
  .find
    LDA.l Manta_OrbState, X : BEQ .free
    INX : CPX.b #$03 : BCC .find
  PLY : PLX
  RTS
  .free
  STX.b $0E
  LDA.b #$03 : STA.l Manta_OrbState, X
  LDA.b $2F : AND.b #$06 : LSR A : TAY ; 0 up, 1 down, 2 left, 3 right
  TAX
  LDA.l Manta_LightBoltVX, X : PHA
  LDA.l Manta_LightBoltVY, X
  LDX.b $0E
  STA.l Manta_OrbVY, X
  PLA : STA.l Manta_OrbVX, X
  LDA.b #$FF : STA.l Manta_OrbOwner, X ; default: straight off (a miss)
  TXA : ASL A : TAX
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : STA.l Manta_OrbX, X
  LDA.b $20 : CLC : ADC.w #$0008 : STA.l Manta_OrbY, X
  SEP #$20
  ; Homes on the target only off its back and within +-45 deg of the facing.
  LDA.l Manta_ShieldTgt : STA.b $0F
  LDA.l Manta_RideState : DEC A : CMP.b $0F : BEQ .go
  LDA.b $0F : ASL A : TAX
  REP #$20
  LDA.l Manta_X, X : SEC : SBC.b $22 : SEC : SBC.w #$0008 : STA.b $00
  LDA.l Manta_Y, X : SEC : SBC.b $20 : SEC : SBC.w #$0008 : STA.b $02
  SEP #$20
  JSR Manta_InFacingCone : BCC .go
    LDX.b $0E
    LDA.b $0F : STA.l Manta_OrbOwner, X
  .go
  LDA.b #$00 : STA.l Manta_ShieldChg : STA.l Manta_ShieldAbs
  LDA.l Manta_ShieldCue : ORA.b #!Cue_Fired : STA.l Manta_ShieldCue
  LDA.l Manta_EclTmr : CMP.b #!Ecl_Fade+1 : BCC +
    LDA.b #!Shield_Immune : STA.l Manta_ShieldImm ; the light is still on
  +
  LDA.b #$29 : STA.w $012F             ; SFX3.29 Agahnim shot: the light flies
  LDA.b #$08 : STA.l BossKit_Quake
  PLY : PLX
  RTS
}

Manta_LightBoltVX: db 0, 0, -!LightBolt_V, !LightBolt_V
Manta_LightBoltVY: db -!LightBolt_V, !LightBolt_V, 0, 0

; Y = facing 0 up / 1 down / 2 left / 3 right, $00/$02 = target - Link (signed
; words). Carry set = the target lies within +-45 deg of the facing. M=8 in/out.
Manta_InFacingCone:
{
  REP #$20
  CPY.b #$02 : BCS .horiz
    LDA.b $02 : CPY.b #$00 : BNE + : EOR.w #$FFFF : INC A : +
    STA.b $04
    LDA.b $00
    BRA .perp
  .horiz
    LDA.b $00 : CPY.b #$02 : BNE + : EOR.w #$FFFF : INC A : +
    STA.b $04
    LDA.b $02
  .perp
  JSR Manta_StormAbs16
  STA.b $06
  ; HIGH Mother hovers ~62 px above the drifting pad while staying inside
  ; [80..176] (min |dx| = 48 px at arena centre); widen horizontal cone to
  ; |dx| >= |dy|/2 (~+-63 deg) so left/right shots at HIGH Mother connect.
  CPY.b #$02 : BCC .chk
  LDA.l Manta_ShieldTgt : AND.w #$00FF : BNE .chk
  LDA.l Manta_Stance : AND.w #$00FF : BEQ .chk
    LSR.b $06
  .chk
  LDA.b $04 : BEQ .no : BMI .no
  CMP.b $06 : BCC .no
  SEP #$20
  SEC
  RTS
  .no
  SEP #$20
  CLC
  RTS
}

; Orb state 3 (the fired light), from Manta_UpdateOrbs. Y = orb (kept), M=8,
; DBR = $2E. Homes on its target (OrbOwner 0/1, $FF = none) at 7 px/f; hits
; only that Manta, never the one Link stands on.
Manta_LightBoltStep_Long:
{
  PHX : PHY
  STY.b $08
  TYX
  LDA.l Manta_OrbOwner, X : BMI .move
  TAX
  LDA.l Manta_HP, X : BNE .home
    LDX.b $08
    LDA.b #$FF : STA.l Manta_OrbOwner, X
    BRA .move
  .home
  TXA : ASL A : TAX
  REP #$20
  LDA.l Manta_X, X : STA.b $00
  LDA.l Manta_Y, X : STA.b $02
  LDA.b $08 : AND.w #$00FF : ASL A : TAX
  LDA.b $00 : SEC : SBC.l Manta_OrbX, X : JSR .clamp : STA.b $00
  LDA.b $02 : SEC : SBC.l Manta_OrbY, X : JSR .clamp : STA.b $02
  SEP #$20
  LDX.b $08
  LDA.b $00 : STA.l Manta_OrbVX, X
  LDA.b $02 : STA.l Manta_OrbVY, X
  .move
  LDX.b $08
  LDA.l Manta_OrbVX, X : STA.b $00
  LDA.l Manta_OrbVY, X : STA.b $02
  TXA : ASL A : TAX
  REP #$20
  LDA.b $00 : JSR Manta_StormSext8
  CLC : ADC.l Manta_OrbX, X : STA.l Manta_OrbX, X : STA.b $00
  SEC : SBC.l Manta_OriginX : CMP.w #504 : BCS .kill
  LDA.b $02 : JSR Manta_StormSext8
  CLC : ADC.l Manta_OrbY, X : STA.l Manta_OrbY, X : STA.b $02
  SEC : SBC.l Manta_OriginY : CMP.w #504 : BCS .kill
  SEP #$20
  ; Hit: its target's body, never the Manta Link stands on.
  LDX.b $08
  LDA.l Manta_OrbOwner, X : BMI .out
  TAY
  LDA.l Manta_RideState : DEC A : STA.b $0F
  CPY.b $0F : BEQ .out
  REP #$20
  LDA.w #!Manta_OrbR+2
  JSL Manta_PointHitsBody_Long|$800000
  SEP #$20
  BCC .out
  LDX.b $08
  LDA.b #$00 : STA.l Manta_OrbState, X
  TYX
  LDA.b #20 : STA.l Manta_Flash, X
  LDA.b #$21 : STA.w $012F             ; SFX3.21 damage to boss: the light hits
  LDA.b #$14 : STA.l BossKit_Quake
  JSL Manta_ReflectHitApply_Long|$800000 ; strip a puff or stagger (X = manta)
  .out
  PLY : PLX
  RTL
  .kill
  SEP #$20
  LDX.b $08
  LDA.b #$00 : STA.l Manta_OrbState, X
  BRA .out

  ; M=16 in/out: signed 16-bit delta -> clamped to +-7.
  .clamp
  BMI .cneg
    CMP.w #!LightBolt_V+1 : BCC + : LDA.w #!LightBolt_V : +
    RTS
  .cneg
    CMP.w #-!LightBolt_V : BCS + : LDA.w #-!LightBolt_V : +
    RTS
}

; Carry set when manta A is the caster now or the target of the held light
; (its weak spot glows). M=8; X/Y kept.
Manta_CasterGlow_Long:
{
  STA.b $0F
  LDA.l Manta_EclTmr : BEQ +
    LDA.l Manta_LightCaster : CMP.b $0F : BEQ .yes
  +
  LDA.l Manta_ShieldChg : BEQ .no
  LDA.l Manta_ShieldTgt : CMP.b $0F : BEQ .yes
  .no
  CLC
  RTL
  .yes
  SEC
  RTL
}

; Director (Manta_Director_Long): while manta X/4 casts or is the held light's
; target, its target ($00/$02) keeps out of the light's direction: for a column
; out of the cone above Link (|dx| >= up + 40, where up = how far above his
; centre it is), on its side of him (the other side near the arena edge); for
; a band 32 px or more on the side away from its source. A weak spot inside
; the light's direction could never be fired at. While the light is live the
; orbiting Manta Link rides hovers instead (carrier stall). M=8; X kept;
; scratch $0A-$0F.
Manta_CastBias_Long:
{
  PHX
  ; Carrier stall: while the light is live, an orbiting Manta that Link rides
  ; hovers, so the other Manta's light can reach him (and he can answer it).
  LDA.l Manta_EclTmr : BEQ .not_carrier
  TXA : LSR #2 : STA.b $0F : INC A
  CMP.l Manta_RideState : BNE .not_carrier
  LDX.b $0F : LDA.l Manta_State, X : BNE .not_carrier_x
    PLX : PHX
    REP #$20
    LDA.l Manta_MPosX, X : STA.b $00
    LDA.l Manta_MPosY, X : STA.b $02
    SEP #$20
    PLX
    RTL
  .not_carrier_x
  PLX : PHX
  .not_carrier
  TXA : LSR #2
  JSL Manta_CasterGlow_Long : BCS + : BRL .out : +
  LDA.l Manta_EclMode : CMP.b #$02 : BCC + : BRL .band : +
  REP #$20
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.b $02 : STA.b $0C ; up (> 0: above him)
  CLC : ADC.w #$0010 : BMI .out16      ; well below his row: clear
  LDA.b $0C : BPL + : LDA.w #$0000 : +
  CLC : ADC.w #40
  ; D1: the 84 px cap applies only to the Mother (X=0) in the HIGH stance; the
  ; Gale and LOW/calm casts keep |dx| >= up+40 (outside Link's 45-degree up cone).
  CMP.w #85 : BCC .dx_ready
  CPX.b #$00 : BNE .dx_ready
  STA.b $0E
  LDA.l Manta_Stance : AND.w #$00FF : BEQ .dx_uncapped
  LDA.w #84 : BRA .dx_ready            ; HIGH stance: keep |dx| > |dy| inside [44..212]
  .dx_uncapped
  LDA.b $0E
  .dx_ready
  STA.b $0E                            ; |dx| it needs
  LDA.b $22 : CLC : ADC.w #$0008 : STA.b $0A ; Link's centre X
  LDA.b $00 : SEC : SBC.b $0A : BPL .right
    EOR.w #$FFFF : INC A : CMP.b $0E : BCS .out16
    LDA.b $0A : SEC : SBC.b $0E : BRA .set
  .right
    CMP.b $0E : BCS .out16
    LDA.b $0A : CLC : ADC.b $0E
  .set
  STA.b $00
  CPX.b #$00 : BEQ .mother_col
  JSL Manta_ClampGaleX_Long|$800000    ; mirror & strictly clamp Gale inside [34..222]
  .out16
  SEP #$20
  .out
  PLX
  RTL

  .band
  ; A band: it keeps 32 px or more on the side away from the light's source.
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : STA.b $0A
  LDA.l Manta_EclMode : AND.w #$0001 : BEQ .src_left
    LDA.b $0A : SEC : SBC.w #32 : CMP.b $00 : BCS .band_chk
    STA.b $00 : BRA .band_chk
  .src_left
    LDA.b $0A : CLC : ADC.w #32 : CMP.b $00 : BCC .band_chk : BEQ .band_chk
    STA.b $00
  .band_chk
  CPX.b #$00 : BEQ .band_m
    LDA.b $00 : JSL Manta_ClampGaleX_Long|$800000 : BRA .out16
  .band_m
  LDA.b $00 : BRA .mother_clamp

  .mother_col
  ; Mother is 160 px wide (+-80 px): keep [80..176] so wings never clip the
  ; 256 px viewport, choosing the roomier side of Link if needed.
  SEC : SBC.l Manta_OriginX
  CMP.w #80 : BCC .mother_side
  CMP.w #177 : BCC .out16
  .mother_side
  LDA.b $0A : SEC : SBC.l Manta_OriginX : CMP.w #128 : BCS .mother_left
    LDA.b $0A : CLC : ADC.b $0E : BRA .mother_clamp
  .mother_left
    LDA.b $0A : SEC : SBC.b $0E
  .mother_clamp
  SEC : SBC.l Manta_OriginX
  BPL + : LDA.w #80 : +
  CMP.w #80 : BCS + : LDA.w #80 : +
  CMP.w #177 : BCC + : LDA.w #176 : +
  CLC : ADC.l Manta_OriginX : STA.b $00
  SEP #$20
  PLX
  RTL
}

; The Gale rolls belly-up (its core faces the sky) while it casts or is the
; held light's target, then rolls back. Manta_GaleFlip: bit 7 = belly-up,
; bits 0-6 = roll frames left (bank pose, no footing). M=8; X kept.
!Gale_RollF = 10                       ; 10f (167ms) readable bank-pose barrel roll before flip
Manta_GaleFlipTick:
{
  LDA.l Manta_HP+1 : BNE +
    LDA.b #$00 : STA.l Manta_GaleFlip
    RTS
  +
  STZ.b $00
  LDA.l Manta_State+1 : BNE +          ; orbiting only (not staggered, charging, diving)
  LDA.b #$01 : JSL Manta_CasterGlow_Long : BCC +
    LDA.b #$80 : STA.b $00
  +
  JSL Manta_GaleDiveFlip_Long : BCC +   ; storm dive passes are belly-up too
    LDA.b #$80 : STA.b $00
  +
  LDA.l Manta_GaleFlip : AND.b #$7F : BEQ .settled
    DEC A : BEQ .rolled
    STA.b $01
    LDA.l Manta_GaleFlip : AND.b #$80 : ORA.b $01 : STA.l Manta_GaleFlip
    RTS
  .rolled
    LDA.l Manta_GaleFlip : AND.b #$80 : EOR.b #$80 : STA.l Manta_GaleFlip
    RTS
  .settled
  LDA.l Manta_GaleFlip : CMP.b $00 : BEQ .out
  ORA.b #!Gale_RollF : STA.l Manta_GaleFlip ; roll: bank pose first
  LDA.b #$13 : STA.w $012D             ; SFX1.13 large wing swoosh
  .out
  RTS
}

; Pose override for the Gale (Manta_PickPoseTile, X = 1). Carry set = A is
; the pose: rolling = Bank, belly-up = Under (drawn V-flipped). M=8.
Manta_GaleFlipPose_Long:
{
  CPX.b #$01 : BNE .no
  LDA.l Manta_GaleFlip : BEQ .no
  AND.b #$7F : BEQ .under
  LDA.b #!MPose_Bank
  SEC
  RTL
  .under
  LDA.b #!MPose_Under
  SEC
  RTL
  .no
  CLC
  RTL
}

; Storm dive passes: the Gale rolls belly-up for the pass (2 f bank tell, V-flip,
; no footing, mirrored hurtbox) and rolls back when it ends. Carry set = flip.
Manta_GaleDiveFlip_Long:
{
  LDA.l Manta_Phase2 : BEQ .no
  LDA.l Manta_State+1 : CMP.b #!MState_Dive : BNE .no
  SEC
  RTL
  .no
  CLC
  RTL
}

; Storm, the Mother up: she banks as she glides - the sky rocks with her speed
; (BossFx_ShearSet twist |vx| x2, up to 4, slow swing). Still while a vortex
; owns the twist, and level while the light is live (the column / band reads
; clean). M=8; X/Y kept. From Manta_FxCombat_Long (storm).
Manta_MotherBank_Long:
{
  LDA.l Manta_VortexTmr : BNE .out
  LDA.l Manta_HP+0 : BEQ .level
  LDA.l Manta_EclTmr : BNE .level
  LDA.l BossFx_ColOn : BNE .level
  REP #$20
  LDA.l Manta_X+0 : PHA : SEC : SBC.l Manta_BankPrevX
  STA.b $00 : PLA : STA.l Manta_BankPrevX
  LDA.b $00
  JSR Manta_StormAbs16
  ASL A : CMP.w #$0005 : BCC + : LDA.w #$0004 : +
  SEP #$20
  BRA .set
  .level
  LDA.b #$00
  .set
  PHY
  LDY.b #$02
  JSL BossFx_ShearSet|$800000
  PLY
  .out
  RTL
}

; Mirror Shield cue (Manta_DrawBolt_Long, first in the boss block): one 8x8
; glint at the shield. Armed (the light in reach, he would absorb): blinks
; 4/4. Absorbing: steady. Charged: at the shield for his facing, blinking 4/4
; (2/2 in its last 40 f). Scratch $04-$0C. M=8.
Manta_DrawShieldCue:
{
  LDA.l Manta_ShieldCue : AND.b #!Cue_Absorb : BNE .show
  LDA.l Manta_ShieldChg : BEQ .armed
    CMP.b #40 : BCS +
      LDA.b $1A : AND.b #$02 : BEQ .out : BRA .show
    +
    LDA.b $1A : AND.b #$04 : BEQ .out : BRA .show
  .armed
  LDA.l Manta_ShieldCue : AND.b #!Cue_Armed : BEQ .out
  LDA.b $1A : AND.b #$04 : BEQ .out
  .show
  LDA.b $2F : AND.b #$06 : LSR A : TAX
  LDA.l Manta_ShieldCueDX, X : STA.b $04 : STZ.b $05
  LDA.l Manta_ShieldCueDY, X : STA.b $06 : STZ.b $07
  REP #$20
  LDA.b $24 : JSR Manta_StormSext8 : STA.b $0A
  LDA.b $06 : JSR Manta_StormSext8 : CLC : ADC.b $20 : SEC : SBC.b $E8 : SEC : SBC.b $0A : STA.b $06
  LDA.b $04 : JSR Manta_StormSext8 : CLC : ADC.b $22 : SEC : SBC.b $E2 : STA.b $04
  SEP #$20
  LDA.b #!MTile_ShieldSpark : STA.b $08
  LDA.b $1A : AND.b #$08 : ASL #3 : ORA.b #!MProp_Strike|$10 : STA.b $0C ; H-flip twinkle
  JSR Manta_BoltEmit8
  .out
  RTS
}
; 8x8 glint top-left from Link's ($22, $20), per facing up / down / left / right.
Manta_ShieldCueDX: db  4,  4, -3, 11
Manta_ShieldCueDY: db -4, 14,  8,  8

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
  LDA.b $00 : SEC : SBC.l Manta_CloudPadX : JSR Manta_StormAbs16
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
  JSR Manta_StormAbs16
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

!Bolt_Total  = 52
!BoltL_Total = 68
!Bolt_Strike = 8
!Bolt_Steady = 24
!Bolt_Gap    = 28

; M=8 X=8, X = boss slot, DBR = the boss bank. From Manta_FxCombat_Long.
Manta_BoltStep_Long:
{
  LDA.l Manta_BoltTmr : BEQ + : BRL .live : +
  LDA.l Manta_BoltCool : BEQ .arm
    JSL Manta_CoolFrozen_Long|$800000 : BCS .wait
    LDA.l Manta_BoltCool : DEC A : STA.l Manta_BoltCool
    RTL
  .arm
  JSL Manta_CanArmSpotlight_Long|$800000 : BCC .wait
  JSL BossKit_CanSpend|$800000 : BCC .wait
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
  LDA.b #$00 : JSL Manta_SetBreather_Long|$800000
  LDA.b $1A : AND.b #$3F : CLC : ADC.b #195 : BCC + : LDA.b #$FF : + : STA.l Manta_BoltCool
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
  JSR Manta_LinkOnGround : BCC .miss
  JSR Manta_BoltCenterK
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.b $00
  JSR Manta_StormAbs16
  CMP.w #!Manta_BoltR+!Manta_Slack : BCS .miss16
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.b $02
  JSR Manta_StormAbs16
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
  PHX : PHY
  JSR Manta_DrawShieldCue              ; Mirror Shield glint first (in front)
  PLY : PLX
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
    ; Ground flash at the spot + a white/cyan bolt stacked above it (SP-3,
    ; the Gale row: loaded for the whole fight). Each segment flips H per
    ; piece and frame so the bolt crackles.
    LDA.b #!MTile_StrikeFlash : STA.b $08
    LDA.b $1A : AND.b #$02 : ASL #5 : ORA.b #!MProp_Strike : STA.b $0C ; flash flips V 2/2
    JSR Manta_BoltEmit
    LDX.b #$04                         ; one spot: 4 bolt segments
    LDA.l Manta_BoltMode : BEQ .bolt
      LDX.b #$03                       ; line: 3
    .bolt
      REP #$20
      LDA.b $06 : SEC : SBC.w #$0010 : STA.b $06
      SEP #$20
      LDA.b #!MTile_StrikeBolt : STA.b $08
      TXA : EOR.b $1A : AND.b #$01 : ASL #6 : ORA.b #!MProp_Strike : STA.b $0C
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
  LDA.b #!MTile_StrikeRing : STA.b $08 ; target ring where the bolt lands
  LDA.b #!MProp_Strike : STA.b $0C
  JSR Manta_BoltEmit
  LDA.l Manta_BoltMode : BNE .out      ; the line shows rings only
  LDA.b $0E : CMP.b #!Bolt_Steady-!Bolt_Strike : BCC .reticle
  LDA.b $1A : AND.b #$02 : BEQ .out
  .reticle
  ; Corner offset d = 8 + (frames to strike) / 2; four 8x8 corner brackets
  ; (one L tile, flipped per corner) close in on the ring.
  LDA.b $0E : LSR A : CLC : ADC.b #$08
  REP #$20
  AND.w #$00FF : STA.b $0E
  LDA.b $00 : SEC : SBC.b $E2 : SEC : SBC.w #$0004 : STA.b $00
  LDA.b $02 : SEC : SBC.b $E8 : SEC : SBC.w #$0004 : STA.b $02
  SEP #$20
  LDX.b #$03
  .corner
    REP #$20
    TXA : AND.w #$0001 : BNE + : LDA.b $00 : SEC : SBC.b $0E : BRA ++ : + : LDA.b $00 : CLC : ADC.b $0E : ++ : STA.b $04
    TXA : AND.w #$0002 : BNE + : LDA.b $02 : SEC : SBC.b $0E : BRA ++ : + : LDA.b $02 : CLC : ADC.b $0E : ++ : STA.b $06
    SEP #$20
    LDA.b #!MTile_StrikeCorner : STA.b $08
    LDA.l Manta_BoltCornerFlip, X : ORA.b #!MProp_Strike : STA.b $0C
    JSR Manta_BoltEmit8
    DEX : BPL .corner
  RTS
}

Manta_BoltCornerFlip: db $00, $40, $80, $C0 ; TL, TR (H), BL (V), BR (HV) bracket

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

; Vanilla Explode_VerifyPrizing .not_agahnim heart container, spawned at Link (moved from Bank $77).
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

; BG2 Row 5 HIGH crimson-ember flare (exact BGR555 match to approved Sheet 1 Option A).
; Indices 13..15 keep cool underside clouds; index 12 shifts eye iris to molten gold.
Manta_HighPal:
  dw $0000, $0825, $0C4C, $082F, $0C55, $109B, $193E, $21FF
  dw $119C, $125F, $233F, $67FF, $1BBF, $59EB, $7F77, $7FFF

; BG2 Row 5 damage/finale hit-flash (blazing solar-white/amber on body & eye [1..12];
; indices [13..15] keep cool underside clouds crisp). Index 4 ($5BFF) distinct for self-heal.
Manta_FlashPal:
  dw $0000, $1D5F, $2E3F, $3EFF, $5BFF, $6BFF, $77FF, $7FFF
  dw $6BFF, $77FF, $7FFF, $7FFF, $7FFF, $622B, $7F97, $7FFF
