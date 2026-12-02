; =========================================================
; Twin Cloud Mantas Round-5 FastROM Overflow Bank $7A
; Wardrobe Slot 06 tail ($7AF060..$7AFFFF, 4,000 B, Oracle_main.asm).
; All entries called via JSL/JML ...|$800000 (FastROM 3.58 MHz).
; DBR stays caller's bank ($2E / $7E / $00), so $7E/$7F WRAM & Bank $7A ROM
; tables use .l; low RAM ($0000-$1FFF) uses .w.
;
; Hosts:
;   - Solo Aggro Mother stance/spacing/surge (Manta_AggroStanceStep_Long)
;   - Mother BG2 Row 5 CGRAM cache + armor-gated flash (Manta_ApplyMotherPal_Long / Raw)
;   - Mouth-blast gating & Gale bank-toward-pad trigger (Manta_MayCharge_Long, Manta_EclMayArm_Bank7A_Long)
;   - Forgiving Cloud Pad landing & opposite-D-pad glide carry (Manta_PadStand_Long, Manta_PadAirBoost_Long, Manta_AirCarry_Long)
;   - Gale side-bank warning -> bank-toward-pad steer -> throw-off (Manta_GaleFlipTick_Long, Manta_GaleFlipPose_Long, Manta_GaleDiveFlip_Long, Manta_GaleBankSteer_Long)
;   - Mirror Light CastBias with HIGH Solo Aggro flank spacing (Manta_CastBias_Long)
; =========================================================

!Stance_InitLow   = 240
!Stance_HighDur   = 390
!Stance_LowDur    = 360
!Stance_HighY     = $004E              ; 78 (-3..+2 bob -> $4B..$50, upper sky while horns >= y=35 clear of HUD)
!Stance_LowY      = $0098              ; 152 (+-4 bob -> 148..156)
!Stance_MinX      = $0050              ; 80 (strictly inside [76..180], 0 BG2 wing viewport_clip)
!Stance_MaxX      = $00B0              ; 176
!Mother_SurgeWarn = 28                 ; ~28f pre-HIGH surge warning while Link stands on Mother
!Gale_BankWarn    = 30                 ; ~30f Gale bank-toward-pad slippery warning while Link rides Gale
!Bank_ThrowGrace  = 18                 ; 18f no-reattach throw-off grace
!Gale_RollF       = 10                 ; 10f barrel-roll bank frames before belly-up ($80)

; ---------------------------------------------------------
; Shared Bank $7A utilities
; ---------------------------------------------------------

; M=16 in/out: A = |A|.
Manta_B7AAbs16:
{
  BPL + : EOR.w #$FFFF : INC A : +
  RTS
}

; M=16 in/out: sign-extend low byte of A to 16-bit.
Manta_B7ASext8:
{
  AND.w #$00FF : EOR.w #$0080 : SEC : SBC.w #$0080
  RTS
}

; M=8 X=8, X = manta word offset (0 = Mother, 2 = Gale).
; Out: A = $00 if CloudPadX >= Manta_X,X (Right / +X toward pad),
;          $80 if CloudPadX <  Manta_X,X (Left  / -X toward pad). X/Y kept.
Manta_PadDirBit7:
{
  REP #$20
  LDA.l Manta_CloudPadX : CMP.l Manta_X, X
  SEP #$20
  LDA.b #$00 : BCS + : LDA.b #$80 : +
  RTS
}

; Clears Manta_BankSlide ONLY if it belongs to Mother (bit 6 == 1). M=8; X/Y kept.
Manta_ClearMotherSlide:
{
  LDA.l Manta_BankSlide : BIT.b #$40 : BEQ +
    LDA.b #$00 : STA.l Manta_BankSlide
  +
  RTS
}

; Clears Manta_BankSlide ONLY if it belongs to Gale (bit 6 == 0). M=8; X/Y kept.
Manta_ClearGaleSlide:
{
  LDA.l Manta_BankSlide : BEQ +
  BIT.b #$40 : BNE +
    LDA.b #$00 : STA.l Manta_BankSlide
  +
  RTS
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

; M=8 X=8: Entry A = 0 (orb check) or 1 (Mirror Light check: requires HIGH stance).
; Out: Carry SET if Mother is allowed to fire a mouth blast (always true outside Solo Aggro;
; in Solo Aggro LOW requires real |MPosX - LinkCenterX| >= 48; in HIGH requires HIGH
; altitude localY <= $64 AND either vertical clearance (LinkCenterY - MPosY >= 40) or
; horizontal |dx| >= 48 so all 3 upper-sky perches Left/Center/Right can fire cleanly). X/Y kept.
Manta_MotherHasDist:
{
  PHA
  LDA.l Manta_Phase2 : BEQ .ok_pop
  LDA.l Manta_HP+1 : BNE .ok_pop
  PLA : BEQ .chk_orb
    ; Mirror Light in Solo Aggro: must be in HIGH Aggro stance at HIGH altitude.
    LDA.l Manta_Stance : BEQ .no
    BRA .chk_high_y
  .chk_orb
  LDA.l Manta_Stance : BEQ .chk_dx
  .chk_high_y
  REP #$20
  LDA.l Manta_MPosY : SEC : SBC.l Manta_OriginY
  CMP.w #$0065                         ; local Y <= $64 (100)
  BCS .no16
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.l Manta_MPosY
  BMI .chk_dx16                        ; Link above Mother -> fallback to |dx| >= 48
  CMP.w #40 : BCS .yes16               ; Link safely below HIGH Mother (on Cloud Pad) -> fire from all 3 perches!
  .chk_dx16
  SEP #$20
  .chk_dx
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.l Manta_MPosX
  JSR Manta_B7AAbs16
  CMP.w #48
  BCC .no16
  .yes16
  SEP #$20
  SEC
  RTS
  .ok_pop
  PLA
  SEC
  RTS
  .no16
  SEP #$20
  .no
  CLC
  RTS
}

; =========================================================
; Solo Aggro Mother Stance, Distance & HIGH-Surge Warning
; =========================================================
; Active only in Solo Aggro (Manta_Phase2 != 0, Gale dead, Mother alive,
; Sanctuary == 0, MPat < Tell).
;   LOW  (0, warm gold, Y~$98): spaced horizontally off the Cloud Pad so Mother
;        never hovers over Link; staggered crashes straight down beside the pad.
;   Recover -> HIGH latch (Manta_AggroSep bit 6): exiting !MState_Recover
;        immediately triggers the 28f pre-HIGH surge warning and climbs to HIGH.
;   HIGH (1, crimson flare, Y=$54..$5C): opposite flank from Cloud Pad [80..176],
;        3 px/f brisk climb via Manta_AggroSep, blasts Mirror Light & spaced orbs
;        across open sky toward Link on the Cloud Pad.
;   Surge warning: if Link is riding Mother (RideState==1) during the 28f pre-HIGH
;        window (or on HIGH Mother), arms Manta_BankSlide (bit 6=1, bit 7 toward
;        Cloud Pad) and tosses him toward the Cloud Pad (Manta_BankThrow) if ignored.
; In/out: M=8 X=8, $00/$02 = Mother target, $04 = speed cap. X/Y preserved.
Manta_AggroStanceStep_Long:
{
  PHX : PHY
  LDA.l Manta_Phase2 : BEQ .inactive
  LDA.l Manta_HP+1 : BNE .inactive
  LDA.l Manta_HP+0 : BEQ .inactive
  LDA.l Manta_Sanctuary : BNE .inactive
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BCC .active
  .inactive
  LDA.b #$00 : STA.l Manta_Stance : STA.l Manta_AggroSep
  JSR Manta_ClearMotherSlide
  LDA.b #$00 : JSR Manta_ApplyMotherPal_Near
  PLY : PLX : RTL

  .active
  LDA.l Manta_State+0 : CMP.b #!MState_Staggered : BEQ .stagger
  CMP.b #!MState_Hurt : BEQ .hurt
  CMP.b #!MState_Recover : BEQ + : BRL .not_stag : +
    ; Armor recovery after stagger: latch bit 6 so she surges HIGH as soon as Recover ends.
    LDA.l Manta_AggroSep : ORA.b #$40 : STA.l Manta_AggroSep
    LDA.b #$00 : STA.l Manta_Stance
    BRL .apply_pos
  .hurt
    LDA.b #$00 : STA.l Manta_Stance : STA.l Manta_AggroSep
    JSR Manta_ClearMotherSlide
    LDA.b #$00 : JSR Manta_ApplyMotherPal_Near
    PLY : PLX : RTL

  .stagger
  LDA.b #$00 : STA.l Manta_AggroSep
  JSR Manta_ClearMotherSlide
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
  LDA.b #$00 : JSR Manta_ApplyMotherPal_Near
  PLY : PLX : RTL

  .not_stag
  ; Exited !MState_Recover into Orbit: immediately begin 28f pre-HIGH surge warning!
  LDA.l Manta_AggroSep : BIT.b #$40 : BEQ .chk_init_tmr
    AND.b #$BF : STA.l Manta_AggroSep
    LDA.l Manta_Stance : BNE .chk_init_tmr
      REP #$20 : LDA.w #!Mother_SurgeWarn+1 : STA.l Manta_StanceTmr : SEP #$20
  .chk_init_tmr
  REP #$20
  LDA.l Manta_StanceTmr : BNE .have_tmr
    LDA.w #!Stance_InitLow : STA.l Manta_StanceTmr
    SEP #$20
    LDA.b #$00 : STA.l Manta_Stance : STA.l Manta_AggroSep
    BRL .apply_pos
  .have_tmr
  SEP #$20
  ; Strip-Then-Surge: in Solo Aggro LOW Orbit, stripping Mother bare (PuffMask+0 == 0)
  ; clamps StanceTmr <= 32 so she immediately enters her 28f pre-HIGH surge warning!
  LDA.l Manta_Stance : BNE .not_bare_clamp
  LDA.l Manta_State+0 : BNE .not_bare_clamp
  LDA.l Manta_PuffMask+0 : BNE .not_bare_clamp
    REP #$20
    LDA.l Manta_StanceTmr : CMP.w #33 : BCC +
      LDA.w #32 : STA.l Manta_StanceTmr
    +
    SEP #$20
  .not_bare_clamp
  LDA.l Manta_EclTmr : ORA.l Manta_BoltTmr : ORA.l Manta_VortexTmr : ORA.l Manta_ShieldChg : ORA.l Manta_Flash+0 : BNE .pause_tmr
  LDA.l Manta_State+0 : CMP.b #!MState_Charge : BNE .dec_tmr
  .pause_tmr
    BRL .apply_pos
  .dec_tmr
  REP #$20
  LDA.l Manta_StanceTmr : DEC A : STA.l Manta_StanceTmr
  SEP #$20
  BNE .not_flip
    BRL .do_flip
  .not_flip

  ; Pre-HIGH surge warning (28..1f while LOW): if Link stands on Mother's back,
  ; arm/update Manta_BankSlide (bit 6=1, bit 7 toward Cloud Pad) so he feels the
  ; surge and jumps onto the Cloud Pad before she climbs!
  LDA.l Manta_Stance : BNE .chk_high_ride
  REP #$20 : LDA.l Manta_StanceTmr : CMP.w #!Mother_SurgeWarn+1 : SEP #$20 : BCC + : BRL .chk_windup : +
    LDA.l Manta_RideState : CMP.b #$01 : BNE .clr_pre_slide
      LDX.b #$00 : JSR Manta_PadDirBit7
      ORA.b #$40 : ORA.l Manta_StanceTmr ; StanceTmr is 1..28 (fits bits 0..5)
      STA.l Manta_BankSlide
      LDA.l Manta_StanceTmr : CMP.b #!Mother_SurgeWarn : BNE .chk_windup
        LDA.b #$2D : STA.w $012E : LDA.b #$08 : STA.l BossKit_Quake
      BRA .chk_windup
    .clr_pre_slide
      JSR Manta_ClearMotherSlide
      BRA .chk_windup

  .chk_high_ride
  ; Already in HIGH stance: if Link somehow lands on HIGH Mother's back, run a
  ; clean 28f Manta_BankSlide warning -> Manta_BankThrow toward Cloud Pad.
  LDA.l Manta_RideState : CMP.b #$01 : BNE .clr_hi_slide
  LDA.l Manta_BankThrow : BNE .chk_windup
    LDA.l Manta_BankSlide : BIT.b #$40 : BNE .dec_hi_slide
      LDX.b #$00 : JSR Manta_PadDirBit7
      ORA.b #$40|!Mother_SurgeWarn : STA.l Manta_BankSlide
      LDA.b #$2D : STA.w $012E
      BRA .chk_windup
    .dec_hi_slide
      AND.b #$3F : DEC A : BEQ .hi_throw
        STA.b $0A
        LDX.b #$00 : JSR Manta_PadDirBit7
        ORA.b #$40 : ORA.b $0A : STA.l Manta_BankSlide
        BRA .chk_windup
      .hi_throw
        JSR Manta_ClearMotherSlide
        LDX.b #$00 : JSR Manta_PadDirBit7
        ORA.b #!Bank_ThrowGrace : STA.l Manta_BankThrow
        BRA .chk_windup
  .clr_hi_slide
    JSR Manta_ClearMotherSlide

  .chk_windup
  ; 20f pre-switch anticipation windup: hold altitude, rumble at t=20, shimmer 4f.
  REP #$20 : LDA.l Manta_StanceTmr : CMP.w #21 : SEP #$20 : BCC + : BRL .apply_pos : +
  CMP.b #20 : BNE +
    LDA.b #$2D : STA.w $012E : LDA.b #$08 : STA.l BossKit_Quake
  +
  REP #$20
  LDA.l Manta_MPosX : STA.b $00
  LDA.l Manta_MPosY : STA.b $02
  SEP #$20
  LDA.b $1A : AND.b #$04 : BEQ .windup_base
    LDA.l Manta_Stance : BNE .windup_gold
      LDA.b #$03 : JSR Manta_ApplyMotherPal_Near ; state 3 = windup crimson
      PLY : PLX : RTL
    .windup_gold
      LDA.b #$00 : JSR Manta_ApplyMotherPal_Near
      PLY : PLX : RTL
  .windup_base
  LDA.l Manta_Stance : JSR Manta_ApplyMotherPal_Near
  PLY : PLX : RTL

  .do_flip
  LDA.l Manta_Stance : EOR.b #$01 : STA.l Manta_Stance
  BEQ .to_low
    ; LOW -> HIGH: clear surge warning; if Link is STILL riding Mother, toss him
    ; gently toward the Cloud Pad, arm brisk 3 px/f climb, and prime Mirror Light!
    JSR Manta_ClearMotherSlide
    LDA.l Manta_RideState : CMP.b #$01 : BNE .no_surge_throw
      LDX.b #$00 : JSR Manta_PadDirBit7
      ORA.b #!Bank_ThrowGrace : STA.l Manta_BankThrow
    .no_surge_throw
    ; Latch initial opposite-flank cycle direction in Manta_AggroSep bit 7:
    ; Pad left (< $80) -> Right ($B0)->Center ($80)->Left ($50); else Left->Center->Right.
    REP #$20
    LDA.l Manta_CloudPadX : SEC : SBC.l Manta_OriginX : CMP.w #$0080
    SEP #$20
    LDA.b #36 : BCC + : ORA.b #$80 : +
    STA.l Manta_AggroSep               ; bit7=perch order, bits0..5=36f rapid climb (3 px/f)
    LDA.l Manta_EclCool : CMP.b #28 : BCC + : LDA.b #28 : STA.l Manta_EclCool : +
    REP #$20 : LDA.w #!Stance_HighDur : STA.l Manta_StanceTmr : SEP #$20
    BRA .flip_sfx
  .to_low
    LDA.b #$00 : STA.l Manta_AggroSep
    JSR Manta_ClearMotherSlide
    REP #$20 : LDA.w #!Stance_LowDur : STA.l Manta_StanceTmr : SEP #$20
  .flip_sfx
  LDA.b #$13 : STA.w $012D             ; SFX1.13 large wing swoosh
  LDA.b #$10 : STA.l BossKit_Quake

  .apply_pos
  ; Count down rapid separation climb timer (bits 0..5 of Manta_AggroSep).
  LDA.l Manta_AggroSep : AND.b #$3F : BEQ .sep_ok
    DEC A : STA.b $0A
    LDA.l Manta_AggroSep : AND.b #$C0 : ORA.b $0A : STA.l Manta_AggroSep
  .sep_ok
  ; While an eclipse or vortex holds her in place, keep Manta_MotherHold's X/Y.
  LDA.l Manta_EclTmr : ORA.l Manta_VortexTmr : BEQ + : BRL .sync_pal : +

  ; Hover bob +-4..5 px from Manta_PuffOrbitY[(Angle+0 >> 2) & $3F] / 4 -> $06.
  LDA.l Manta_Angle+0 : LSR #2 : AND.b #$3F : TAX
  LDA.l Manta_PuffOrbitY, X
  REP #$20
  JSR Manta_B7ASext8
  CMP.w #$8000 : ROR A : CMP.w #$8000 : ROR A ; /4 (-5..+5)
  STA.b $06
  SEP #$20

  LDA.l Manta_Stance : BNE + : BRL .pos_low : +
    ; HIGH Aggro: Y=$4E + bob/2 (-3..+2 -> $4B..$50 = 75..80 px, horns >= y=35 clear of HUD)
    ; and ~130f cycling across Left ($50), Center ($80), Right ($B0) upper-sky perches.
    REP #$20
    LDA.b $06 : CMP.w #$8000 : ROR A : STA.b $06
    SEP #$20
    LDA.l Manta_Angle+0 : LSR #2 : AND.b #$3F : TAX
    LDA.l Manta_OrbitDX, X
    REP #$20
    JSR Manta_B7ASext8
    CMP.w #$8000 : ROR A : CMP.w #$8000 : ROR A : CMP.w #$8000 : ROR A : CMP.w #$8000 : ROR A ; /16 (-7..+6 sway)
    STA.b $08
    LDA.l Manta_StanceTmr : CMP.w #260 : BCS .hi_flank_a
    CMP.w #130 : BCS .hi_center
      LDA.l Manta_AggroSep : AND.w #$0080 : BEQ .hi_left
      BRA .hi_right
    .hi_center
      LDA.l Manta_OriginX : CLC : ADC.w #$0080 : BRA .hi_x
    .hi_flank_a
      LDA.l Manta_AggroSep : AND.w #$0080 : BEQ .hi_right
    .hi_left
      LDA.l Manta_OriginX : CLC : ADC.w #!Stance_MinX : BRA .hi_x
    .hi_right
      LDA.l Manta_OriginX : CLC : ADC.w #!Stance_MaxX
    .hi_x
    CLC : ADC.b $08
    JSR Manta_ClampStanceX
    LDA.w #!Stance_HighY : CLC : ADC.b $06 : ADC.l Manta_OriginY : STA.b $02
    LDA.w #$0002 : STA.b $04
    SEP #$20
    LDA.l Manta_AggroSep : AND.b #$3F : BEQ .sync_pal
      LDA.b #$03 : STA.b $04           ; 3 px/f brisk ascent & flank separation
      BRA .sync_pal

  .pos_low
  ; LOW Aggro: Y = $98 +- 5; when Link is NOT riding Mother, stay horizontally spaced off Cloud Pad!
  LDA.l Manta_RideState : CMP.b #$01 : BEQ .low_ride_x
    REP #$20
    LDA.b $00 : SEC : SBC.l Manta_CloudPadX : JSR Manta_B7AAbs16
    CMP.w #56 : BCS .low_keep_x
      LDA.l Manta_CloudPadX : SEC : SBC.l Manta_OriginX : CMP.w #$0080 : BCS .lo_left
        LDA.l Manta_OriginX : CLC : ADC.w #!Stance_MaxX : BRA .low_clamp
      .lo_left
        LDA.l Manta_OriginX : CLC : ADC.w #!Stance_MinX : BRA .low_clamp
    .low_keep_x
    LDA.b $00
    .low_clamp
    JSR Manta_ClampStanceX
    BRA .low_y
  .low_ride_x
    REP #$20
    LDA.b $00 : JSR Manta_ClampStanceX
  .low_y
  LDA.w #!Stance_LowY : CLC : ADC.b $06 : ADC.l Manta_OriginY : STA.b $02
  LDA.w #$0002 : STA.b $04
  SEP #$20

  .sync_pal
  LDA.l Manta_Stance
  JSR Manta_ApplyMotherPal_Near
  PLY : PLX
  RTL
}

; =========================================================
; Mother BG2 Row 5 CGRAM Cache & Strictly Armor-Gated Flash
; =========================================================
; Syncs BG2 Row 5 ($7EC3A0/$7EC5A0) to A = 0 (gold), 1 (crimson), 2 (flash), 3 (windup).
; Manta_ApplyMotherPal_Long strictly gates Manta_Flash+0: ONLY flashes when
; Manta_PuffMask+0 == 0 (armor stripped) OR SprAction == 4 (Action-4 finale).
; Manta_StancePal caches all 4 states cleanly so $7EC3A0/$7EC5A0 and $15 are ONLY
; touched when desired palette != cached state (or CGRAM self-heal needed).
; Preserves X, Y, and $00-$09. M=8 X=8.
Manta_ApplyMotherPal_Long:
  JSR Manta_ApplyMotherPal_Near
  RTL

Manta_ApplyMotherPal_Near:
{
  PHA
  LDA.l Manta_Flash+0 : BEQ .no_flash
  ; Strictly armor-gated: never flash Mother's body while her armor clouds are up,
  ; except during Action-4 finale (SprAction == !MACT_Explode == 4).
  LDA.l Manta_PuffMask+0 : BEQ .can_flash
  PHX : LDX.w $0FA0 : LDA.w SprAction, X : PLX
  CMP.b #$04 : BNE .no_flash
  .can_flash
  LDA.b $1A : AND.b #$02 : BEQ .no_flash
    PLA
    LDA.b #$02
    BRA Manta_SetMotherPalRaw_Near
  .no_flash
  PLA
}
; Direct entry: A = 0 (gold), 1 (HIGH crimson), 2 (solar-white flash), 3 (windup crimson).
Manta_SetMotherPalRaw_Near:
{
  STA.b $0A
  CMP.l Manta_StancePal : BNE .miss
    ; Fast cache hit: verify live CGRAM idx 4 matches key word (fairy-revive self-heal),
    ; skipping all 30 CGRAM writes and $15 bump on every normal frame!
    PHX
    ASL A : TAX
    REP #$20
    LDA.l Manta_PalKeyWord, X : CMP.l $7EC5A8
    SEP #$20
    BEQ .hit_ret
    PLX
    BRA .miss
  .hit_ret
    PLX
    RTS
  .miss
  PHX : PHY
  LDA.b $0A : STA.l Manta_StancePal
  ; If transitioning between two states that share identical CGRAM (e.g. windup 3 <-> crimson 1)
  ; and both live & target idx 4 already match, skip the 30-byte copy & $15 bump!
  ASL A : TAX
  REP #$20
  LDA.l Manta_PalKeyWord, X
  CMP.l $7EC5A8 : BNE .copy16
  CMP.l $7EC3A8 : BEQ .done16
  .copy16
  SEP #$20
  LDA.b $0A : ASL A : CLC : ADC.b $0A : TAX ; 0, 3, 6, 9
  LDA.l Manta_PalPtrs+0, X : STA.b $0C
  LDA.l Manta_PalPtrs+1, X : STA.b $0D
  LDA.l Manta_PalPtrs+2, X : STA.b $0E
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
  .ret
  RTS
  .done16
  SEP #$20
  PLY : PLX
  RTS
}

Manta_SetMotherPalRaw_Long:
  JSR Manta_SetMotherPalRaw_Near
  RTL

Manta_PalPtrs:
  dl D8Boss_SolarBg2Pal, Manta_HighPal, Manta_FlashPal, Manta_HighPal
Manta_PalKeyWord:
  dw $1097, $0C55, $5BFF, $0C55

; =========================================================
; Mouth-Blast Gate (Mother & Gale) + Dive Initiation
; =========================================================

; Entry M=8 X=8, A = X = manta (0 Mother, 1 Gale), from Manta_TickOne orbit state.
; Exit: carry set = charge an orb now. Carry clear = dive/bank started or wait. X kept.
Manta_MayCharge_Long:
{
  JSL Manta_CoolFrozen_Long|$800000 : BCS .no
  LDA.l Manta_BankSlide : ORA.l Manta_BankThrow : BNE .no
  CPX.b #$01 : BEQ .gale

  ; --- Mother (slot 0) ---
  ; NEVER charge/fire mouth orbs back onto her own back while Link stands on her!
  LDA.l Manta_RideState : CMP.b #$01 : BEQ .no
  LDA.l Manta_Phase2 : BNE .m_storm
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BCC .yes
  BRA .no
  .m_storm
  ; Solo Aggro: ensure Mother has real horizontal/HIGH distance before firing mouth orbs.
  LDA.b #$00 : JSR Manta_MotherHasDist : BCS .yes
    LDA.b #20 : STA.l Manta_Timer+0
    CLC : RTL

  ; --- Gale (slot 1) ---
  .gale
  LDA.l Manta_GaleFlip : BNE .no       ; belly-up calling light / rolling
  ; If Link is riding Gale when Gale wants to bank/attack, route through the
  ; 30f Bank-Toward-Pad + slippery slide warning instead of sudden !MPose_Bank!
  LDA.l Manta_RideState : CMP.b #$02 : BNE .g_free
    JSL Manta_CanArmSpotlight_Long|$800000 : BCC .no
    JSR Manta_StartGaleBankSlide
    LDA.b #42 : STA.l Manta_Timer+1
    CLC : RTL
  .g_free
  LDA.l Manta_Phase2 : BNE .g_pick
  LDA.l Manta_MPat : CMP.b #!MPat_Exit : BCS .g_pick
    ; Calm Mother-here: Gale only dives.
    JSR Manta_TryDive : BCS .started
    BRA .no
  .g_pick
  ; Free to attack: orb and dive pass in turn.
  LDA.l Manta_GaleNext : BEQ .yes
  JSR Manta_TryDive : BCS .started
  .yes
  SEC
  RTL
  .started
  CLC
  RTL
  .no
  LDA.b #50 : STA.l Manta_Timer, X
  CLC
  RTL
}

; Arms Gale's 30f bank-toward-pad slippery warning toward Cloud Pad. M=8 X=8; X/Y kept.
Manta_StartGaleBankSlide:
{
  PHX
  LDX.b #$02 : JSR Manta_PadDirBit7    ; bit 7 toward Cloud Pad (0=+X, 1=-X), bit 6=0 (Gale)
  ORA.b #!Gale_BankWarn : STA.l Manta_BankSlide
  LDA.b #$13 : STA.w $012D             ; SFX1.13 large wing swoosh (tilt warning cue)
  PLX
  RTS
}

; Starts a dive pass on Link's row (X = 1). Carry set = started. M=8; X kept.
Manta_TryDive:
{
  LDA.l Manta_RideState : CMP.b #$02 : BEQ .no
  JSL Manta_CanArmSpotlight_Long|$800000 : BCC .no
  JSL BossKit_CanSpend|$800000 : BCC .no
  LDA.l Manta_State+0 : CMP.b #!MState_Charge : BEQ .no
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BEQ .no
  JSR Manta_DiveRow_Near
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.l Manta_OriginX : CMP.w #$0080
  SEP #$20
  LDA.b #$FF : BCC + : LDA.b #$01 : +
  STA.l Manta_DiveDir
  LDA.l Manta_Phase2 : STA.l Manta_DiveLeft
  LDA.l Manta_Phase2 : BEQ + : LDA.b #!Dive_TellStorm : BRA ++ : + : LDA.b #!Dive_Tell : ++
  STA.l Manta_DiveT
  LDA.b #!MState_Dive : STA.l Manta_State+1
  LDA.b #$1E : STA.w $012F             ; SFX3.1E wing flapping
  SEC
  RTS
  .no
  CLC
  RTS
}

; Manta_DiveY = Link's centre row, kept inside the arena. M=8 in/out.
Manta_DiveRow_Long:
  JSR Manta_DiveRow_Near
  RTL
Manta_DiveRow_Near:
{
  REP #$20
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.l Manta_OriginY
  CMP.w #!Dive_RowLo : BCS + : LDA.w #!Dive_RowLo : +
  CMP.w #!Dive_RowHi : BCC + : LDA.w #!Dive_RowHi : +
  CLC : ADC.l Manta_OriginY : STA.l Manta_DiveY
  SEP #$20
  RTS
}

; Called via JML from Manta_EclMayArm_Long (Bank $79).
; Carry set = Mirror Light beam may arm. Rejects Mother beam while Link rides
; Mother (RideState==1), during any bank/throw warning, or in Solo Aggro before
; Mother reaches HIGH distance. M=8; X/Y kept.
Manta_EclMayArm_Bank7A_Long:
{
  LDA.l Manta_BankSlide : ORA.l Manta_BankThrow : BNE .no
  LDA.l Manta_LightCaster : BNE .chk_spot
    LDA.l Manta_RideState : CMP.b #$01 : BEQ .no
    LDA.b #$01 : JSR Manta_MotherHasDist : BCC .no
  .chk_spot
  JML Manta_CanArmSpotlight_Long|$800000
  .no
  CLC
  RTL
}

; =========================================================
; Bigger, Forgiving Cloud Pad Landing & Improved Glide Carry
; =========================================================

; Cloud pad footing (Manta_UpdateRidePhysics step 3).
; Widened !Pad_HalfW (29) + !Pad_TopY (24) + 4 px bottom lip grace matches Lane 2's
; 3-tile plush Cloud Pad and catches Gale->Pad glides smoothly.
; In: $00/$02 = Link's centre (X+8, Y+12). M=8. Carry set = on the pad.
Manta_PadStand_Long:
{
  REP #$20
  LDA.b $00 : SEC : SBC.l Manta_CloudPadX : JSR Manta_B7AAbs16
  CMP.w #!Pad_HalfW+1 : BCS .off
  LDA.b $02 : CLC : ADC.w #!Pad_TopY : SEC : SBC.l Manta_CloudPadY
  CMP.w #!Pad_TopY+5 : BCS .off        ; PadY-24 .. PadY+4 (29 px vertical deck)
  SEP #$20
  LDA.b #$03 : STA.l Manta_RideState
  LDA.b #$00 : STA.l Manta_BankThrow : STA.l Manta_BankSlide ; safely on pad!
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

; Link in the air over the Cloud Pad (Roc's Cape jump/glide):
;   1) Generous outer rim (!Pad_HalfW+4 = 33 px, PadY-28 .. PadY+6) releases
;      departing Manta_AirFrom drag and gently cushions descending glides ($29<0
;      or $24<12) onto the plush Cloud Pad edge.
;   2) Inner pad envelope applies Roc's Cape updraft boost when gliding.
; M=8 X=8 in/out; keeps X/Y. Scratch $0A/$0C.
Manta_PadAirBoost_Long:
{
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.l Manta_CloudPadX : STA.b $0A
  JSR Manta_B7AAbs16 : STA.b $0C
  CMP.w #!Pad_HalfW+5 : BCS .out16
  LDA.b $20 : CLC : ADC.w #$000C+!Pad_TopY+4 : SEC : SBC.l Manta_CloudPadY
  CMP.w #!Pad_TopY+11 : BCS .out16
  SEP #$20
  ; Entering Cloud Pad landing envelope: drop departing carrier drag immediately!
  LDA.b #$00 : STA.l Manta_AirFrom
  ; Descending or low near touchdown ($29 < 0 or $24 < 12): gentle edge cushion
  ; pulls grazing Gale->Pad glides cleanly onto the pad instead of clipping off!
  LDA.b $29 : BMI .descend
  LDA.b $24 : CMP.b #12 : BCS .chk_updraft
  .descend
  REP #$20
  LDA.b $0C : CMP.w #!Pad_HalfW-5 : BCC .desc_y
    LDA.b $0A : BMI .nudge_r
      DEC.b $22 : BRA .desc_y
    .nudge_r
      INC.b $22
  .desc_y
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.l Manta_CloudPadY
  BMI .chk_updraft16
  CMP.w #$0003 : BCC .chk_updraft16
    DEC.b $20
  .chk_updraft16
  SEP #$20
  .chk_updraft
  REP #$20
  LDA.b $0C : CMP.w #!Pad_HalfW+1 : BCS .out16
  LDA.b $20 : CLC : ADC.w #$000C+!Pad_TopY : SEC : SBC.l Manta_CloudPadY
  CMP.w #!Pad_TopY+5 : BCS .out16
  SEP #$20
  if defined("ROCS_CAPE_MANTLE_TAG_DEFINED")
    JSL RocsCape_ApplyUpdraftBoost|$800000
  endif
  RTL
  .out16
  SEP #$20
  RTL
}

; Link in the air (Cape jump/glide, pad updraft): moves with the Manta he jumped
; from (same-direction & vertical/dodge hops), EXCEPT when Link holds D-pad ($F0)
; OPPOSITE the departing carrier's horizontal delta (cancels Manta_AirFrom so the
; departing Manta never pulls Link backwards away from the Cloud Pad!) or while
; Manta_BankThrow is active. Then stamps the temporary floor patch.
; M=8 X=8 on entry and exit; scratch $0A/$0C.
Manta_AirCarry_Long:
{
  PHP : SEP #$30 : PHX
  JSL Manta_PadAirBoost_Long|$800000   ; Cloud Pad updraft + descending landing forgiveness
  LDA.l Manta_BankThrow : BNE .floor   ; thrown off banking Manta: never pull back!
  LDA.l Manta_AirFrom : DEC A : CMP.b #$02 : BCS .floor
  TAX
  LDA.l Manta_HP, X : BEQ .floor
  CPX.b #$00 : BNE +
    LDA.l Manta_MPat : CMP.b #$04 : BEQ .floor
  +
  TXA : ASL A : TAX
  REP #$20
  LDA.l Manta_X, X : STA.b $0A
  LDA.l Manta_Y, X : STA.b $0C
  TXA : ASL A : TAX
  LDA.b $0A : SEC : SBC.l Manta_MotherPrevX, X : STA.b $0A ; dx (signed)
  LDA.b $0C : SEC : SBC.l Manta_MotherPrevY, X : STA.b $0C ; dy (signed)
  ; Check opposite horizontal D-pad steering ($F0: bit 0 = Right/+X, bit 1 = Left/-X).
  LDA.b $0A : BEQ .apply_carry
  BMI .dx_neg
    ; Carrier moved Right (+X): if Link holds Left ($F0 & $02), cancel carry drag!
    SEP #$20
    LDA.b $F0 : AND.b #$02 : BNE .cancel_carry
    REP #$20 : BRA .apply_carry
  .dx_neg
    ; Carrier moved Left (-X): if Link holds Right ($F0 & $01), cancel carry drag!
    SEP #$20
    LDA.b $F0 : AND.b #$01 : BNE .cancel_carry
    REP #$20
  .apply_carry
  LDA.b $0A : CLC : ADC.b $22 : STA.b $22
  LDA.b $0C : CLC : ADC.b $20 : STA.b $20
  BRA .floor
  .cancel_carry
  LDA.b #$00 : STA.l Manta_AirFrom
  .floor
  SEP #$30
  PLX : PLP
  JML Manta_WriteGroundBlock|$800000
}

; =========================================================
; Blue Manta (Gale) Side-Bank Warning -> Bank Toward Pad -> Throw-Off
; =========================================================

; Called from Manta_GaleTarget (Bank $77) to steer Gale toward the Cloud Pad
; during her 30f bank-toward-pad warning (Manta_BankSlide != 0 && bit 6 == 0).
; Out: Carry SET = target ($00/$02) and speed cap ($04=2) overridden; CLC = normal.
; M=8 X=8; X/Y kept.
Manta_GaleBankSteer_Long:
{
  LDA.l Manta_BankSlide : BEQ .no
  BIT.b #$40 : BNE .no                 ; bit 6 = 1 belongs to Mother HIGH surge
  REP #$20
  LDA.l Manta_X+2 : CMP.l Manta_CloudPadX : BCS .from_right
    LDA.l Manta_CloudPadX : SEC : SBC.w #40 : BRA .clamp_x
  .from_right
    LDA.l Manta_CloudPadX : CLC : ADC.w #40
  .clamp_x
  SEC : SBC.l Manta_OriginX
  BMI .x_lo
  CMP.w #34 : BCC .x_lo
  CMP.w #223 : BCC .x_ok
    LDA.w #222 : BRA .x_ok
  .x_lo
    LDA.w #34
  .x_ok
  CLC : ADC.l Manta_OriginX : STA.b $00
  LDA.l Manta_CloudPadY : SEC : SBC.w #18
  SEC : SBC.l Manta_OriginY
  CMP.w #44 : BCS + : LDA.w #44 : +
  CMP.w #181 : BCC + : LDA.w #180 : +
  CLC : ADC.l Manta_OriginY : STA.b $02
  LDA.w #$0002 : STA.b $04             ; smooth 2 px/f bank-approach toward Cloud Pad
  SEP #$20
  SEC
  RTL
  .no
  CLC
  RTL
}

; Called every combat frame from Manta_EclipseStep_Long (Bank $79).
; 1) Decrements Manta_BankThrow once Link is detached (RideState == 0 or 3).
; 2) Advances Gale's 30f Manta_BankSlide warning while Link rides Gale; commits
;    to Manta_BankThrow + barrel-roll when timer hits 0 with Link still riding.
; 3) Manages Gale barrel-roll (Manta_GaleFlip) for Mirror Light / Storm Dive,
;    routing through Bank-Toward-Pad warning if Link is riding Gale!
; M=8 X=8; X kept.
Manta_GaleFlipTick_Long:
{
  ; 1. Decrement throw-off grace once Link is detached (not riding Mother/Gale).
  LDA.l Manta_BankThrow : BEQ .chk_alive
    LDA.l Manta_RideState : BEQ .dec_throw
    CMP.b #$03 : BNE .chk_alive
    .dec_throw
    LDA.l Manta_BankThrow : AND.b #$7F : DEC A : BEQ .clr_throw
      STA.b $01
      LDA.l Manta_BankThrow : AND.b #$80 : ORA.b $01 : STA.l Manta_BankThrow
      BRA .chk_alive
    .clr_throw
    LDA.b #$00 : STA.l Manta_BankThrow

  .chk_alive
  LDA.l Manta_HP+1 : BNE .alive
    LDA.b #$00 : STA.l Manta_GaleFlip
    JSR Manta_ClearGaleSlide
    RTL

  .alive
  ; 2. Active Gale bank-toward-pad warning (Manta_BankSlide != 0 && bit 6 == 0).
  LDA.l Manta_BankSlide : BEQ .no_slide
  BIT.b #$40 : BNE .no_slide           ; bit 6 = 1 is Mother's HIGH surge
    LDA.l Manta_RideState : CMP.b #$02 : BEQ .slide_ride
      ; Link jumped off Gale cleanly during warning! Clear warning and let Gale proceed.
      LDA.b #$00 : STA.l Manta_BankSlide
      BRA .no_slide
    .slide_ride
    LDA.l Manta_BankSlide : AND.b #$3F : DEC A : BEQ .commit_throw
      STA.b $01
      PHX : LDX.b #$02 : JSR Manta_PadDirBit7 : PLX
      ORA.b $01 : STA.l Manta_BankSlide
      LDA.b $01 : CMP.b #14 : BNE .slide_ret
        LDA.b #$1E : STA.w $012F       ; halfway wing-tilt urgency cue
      .slide_ret
      RTL
    .commit_throw
      ; Warning expired while Link STILL rides Gale: arm throw-off + full side-roll!
      LDA.b #$00 : STA.l Manta_BankSlide
      PHX : LDX.b #$02 : JSR Manta_PadDirBit7 : PLX
      ORA.b #!Bank_ThrowGrace : STA.l Manta_BankThrow
      LDA.l Manta_GaleFlip : ORA.b #!Gale_RollF : STA.l Manta_GaleFlip
      LDA.b #$13 : STA.w $012D         ; SFX1.13 large wing swoosh
      RTL

  .no_slide
  ; Defense-in-depth: if Link somehow landed on a charging/diving Gale (RideState==2,
  ; not rolling/throwing), divert out of Charge/Dive into clean 30f bank-toward-pad!
  LDA.l Manta_RideState : CMP.b #$02 : BNE .want_flip
  LDA.l Manta_GaleFlip : ORA.l Manta_BankThrow : BNE .want_flip
  LDA.l Manta_State+1 : CMP.b #!MState_Charge : BEQ .divert_ride
  CMP.b #!MState_Dive : BNE .want_flip
  .divert_ride
    LDA.b #!MState_Orbit : STA.l Manta_State+1
    LDA.b #42 : STA.l Manta_Timer+1
    JSR Manta_StartGaleBankSlide
    RTL

  .want_flip
  STZ.b $00
  LDA.l Manta_State+1 : BNE +          ; orbiting only (not staggered, charging, diving)
  LDA.b #$01 : JSL Manta_CasterGlow_Long|$800000 : BCC +
    LDA.b #$80 : STA.b $00
  +
  JSL Manta_GaleDiveFlip_Long|$800000 : BCC +
    LDA.b #$80 : STA.b $00
  +
  LDA.l Manta_GaleFlip : AND.b #$7F : BEQ .settled
    DEC A : BEQ .rolled
    STA.b $01
    LDA.l Manta_GaleFlip : AND.b #$80 : ORA.b $01 : STA.l Manta_GaleFlip
    BRA .chk_roll_throw
  .rolled
    LDA.l Manta_GaleFlip : AND.b #$80 : EOR.b #$80 : STA.l Manta_GaleFlip
  .chk_roll_throw
    ; Safety net: if Link is somehow still attached mid-roll, arm throw-off!
    LDA.l Manta_RideState : CMP.b #$02 : BNE .out
    LDA.l Manta_BankThrow : BNE .out
      PHX : LDX.b #$02 : JSR Manta_PadDirBit7 : PLX
      ORA.b #!Bank_ThrowGrace : STA.l Manta_BankThrow
    .out
    RTL
  .settled
  LDA.l Manta_GaleFlip : CMP.b $00 : BEQ .out
  ; About to roll into belly-up while Link rides Gale: warn + bank toward Cloud Pad first!
  LDA.b $00 : BEQ .do_roll             ; rolling back upright ($80 -> $00) needs no warning
  LDA.l Manta_RideState : CMP.b #$02 : BNE .do_roll
  LDA.l Manta_BankThrow : BNE .do_roll
    JSR Manta_StartGaleBankSlide
    RTL
  .do_roll
  LDA.l Manta_GaleFlip : ORA.b #!Gale_RollF : STA.l Manta_GaleFlip
  LDA.b #$13 : STA.w $012D             ; SFX1.13 large wing swoosh
  RTL
}

; Pose override for Gale (Manta_PickPoseTile, X = 1). Carry set = A is the pose:
;   - rolling: !MPose_Bank, belly-up: !MPose_Under (drawn V-flipped)
;   - bank-toward-pad warning: rapid 4f Hover <-> Spread wing-tilt cue (no casual Bank!)
;   - riding during Charge/Dive: suppress casual !MPose_Bank -> !MPose_Spread
; M=8; X/Y kept.
Manta_GaleFlipPose_Long:
{
  CPX.b #$01 : BNE .no
  LDA.l Manta_GaleFlip : BEQ .chk_warn
  AND.b #$7F : BEQ .under
  LDA.b #!MPose_Bank
  SEC
  RTL
  .under
  LDA.b #!MPose_Under
  SEC
  RTL
  .chk_warn
  LDA.l Manta_BankSlide : BEQ .chk_ride_bank
  BIT.b #$40 : BNE .chk_ride_bank
    ; Readable tilt-warning wing flutter while banking toward Cloud Pad
    LDA.b $1A : AND.b #$04 : BEQ .hover
      LDA.b #!MPose_Spread : SEC : RTL
    .hover
      LDA.b #!MPose_Hover : SEC : RTL
  .chk_ride_bank
  ; Never casually show full side-bank pose (!MPose_Bank) while Link is riding Gale.
  LDA.l Manta_RideState : CMP.b #$02 : BNE .no
  LDA.l Manta_State+1 : CMP.b #!MState_Charge : BEQ .suppress
  CMP.b #!MState_Dive : BNE .no
  .suppress
  LDA.b #!MPose_Spread
  SEC
  RTL
  .no
  CLC
  RTL
}

; Storm dive passes: Gale rolls belly-up for the pass and rolls back when it ends.
; Carry set = flip. M=8; X/Y kept.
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

; =========================================================
; Mirror Light CastBias (with HIGH Solo Aggro Flank Spacing)
; =========================================================
; Director (Manta_Director_Long): while manta X/4 casts or is the held light's
; target, its target ($00/$02) keeps out of the light's direction (column: outside
; cone above Link; band: away from light source). In HIGH Solo Aggro, Mother stays
; cleanly in [80..176] on the roomier flank. M=8; X kept; scratch $0A-$0F.
Manta_CastBias_Long:
{
  ; Fast exit when neither beam nor held shield charge is live!
  LDA.l Manta_EclTmr : ORA.l Manta_ShieldChg : BNE + : RTL : +
  PHX
  ; Carrier stall: while light is live, an orbiting Manta that Link rides hovers.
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
  JSL Manta_CasterGlow_Long|$800000 : BCS + : BRL .out : +
  LDA.l Manta_EclMode : CMP.b #$02 : BCC + : BRL .band : +
  REP #$20
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.b $02 : STA.b $0C ; up (> 0: above him)
  CLC : ADC.w #$0010 : BMI .out16
  LDA.b $0C : BPL + : LDA.w #$0000 : +
  CLC : ADC.w #40
  ; D1: 84 px cap applies ONLY to Mother (X=0) in HIGH stance; Gale & LOW/calm keep up+40.
  CMP.w #85 : BCC .dx_ready
  CPX.b #$00 : BNE .dx_ready
  STA.b $0E
  LDA.l Manta_Stance : AND.w #$00FF : BEQ .dx_uncapped
  LDA.w #84 : BRA .dx_ready
  .dx_uncapped
  LDA.b $0E
  .dx_ready
  STA.b $0E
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
  JSL Manta_ClampGaleX_Long|$800000
  .out16
  SEP #$20
  .out
  PLX
  RTL

  .band
  ; Band: keep >= 32 px (64 px for HIGH Mother!) on the side away from the light's source.
  REP #$20
  LDA.w #32 : STA.b $0E
  CPX.b #$00 : BNE +
    LDA.l Manta_Stance : AND.w #$00FF : BEQ +
    LDA.w #64 : STA.b $0E
  +
  LDA.b $22 : CLC : ADC.w #$0008 : STA.b $0A
  LDA.l Manta_EclMode : AND.w #$0001 : BEQ .src_left
    LDA.b $0A : SEC : SBC.b $0E : CMP.b $00 : BCS .band_chk
    STA.b $00 : BRA .band_chk
  .src_left
    LDA.b $0A : CLC : ADC.b $0E : CMP.b $00 : BCC .band_chk : BEQ .band_chk
    STA.b $00
  .band_chk
  CPX.b #$00 : BEQ .band_m
    LDA.b $00 : JSL Manta_ClampGaleX_Long|$800000 : BRA .out16
  .band_m
  LDA.b $00 : BRA .mother_clamp

  .mother_col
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

; =========================================================
; Round 6: Smart Behind-Link Priority, Shield-Break & Bare-Core FX
; =========================================================

; What Link stands on draws behind him in Region B (called from Manta_BehindId).
; Entry/exit: M=8 X=8, preserves X/Y, A = 0/1/2/3 (Z flag matches A == 0).
Manta_BehindId_Long:
{
  LDA.l Manta_RideState : BNE .out
  LDA.b $24 : BEQ .none : BMI .none    ; $24 in 1..$7F: airborne (Cape)
    LDA.l Manta_HP+1 : BEQ .pad
    LDA.l Manta_BankThrow : BNE .pad
    LDA.l Manta_PadState : CMP.b #$02 : BCS .gale
    REP #$20
    LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.l Manta_CloudPadX
    JSR Manta_B7AAbs16
    CMP.w #!Pad_HalfW+11 : BCS .gale16 ; |lx - CloudPadX| <= !Pad_HalfW + 10
    LDA.b $20 : CLC : ADC.w #$000C+!Pad_TopY+12 : SEC : SBC.l Manta_CloudPadY
    CMP.w #!Pad_TopY+23 : BCS .gale16  ; CloudPadY - !Pad_TopY - 12 <= ly <= CloudPadY + 10
    SEP #$20
    .pad
    LDA.b #$03 : RTL
    .gale16
    SEP #$20
    .gale
    LDA.b #$02 : RTL
  .none
  LDA.b #$00
  .out
  RTL
}

; Arms 16f radial shield-break shatter at Manta X's face (0/1) when last armor puff breaks.
; Contract with @d8-shield-vuln: M=8 X=8 in/out, X = manta 0/1, preserves X/Y, never touches Manta_Flash.
D8Fx_ArmShieldBreak_Long:
{
  PHX
  TXA : AND.b #$01 : ASL A : TAX
  REP #$20
  LDA.l Manta_X, X : STA.l D8Fx_BreakX
  LDA.l Manta_Y, X : SEC : SBC.w #10
  CPX.b #$00 : BNE + : SEC : SBC.w #12 : +
  STA.l D8Fx_BreakY
  SEP #$20
  LDA.b #16 : STA.l D8Fx_BreakTmr
  LDA.b #$0A : STA.l BossKit_Quake
  LDA.b #$22 : STA.l $7E012E             ; SFX2.22 shield-break chime
  PLX
  RTL
}

; Shared Bank $7A world-space OAM emitters (M=8 X=8).
; In: $00/$02 = world center (16b), $0A/$0B = signed dx/dy (8b), $08 = tile, $0C = props.
; Preserves X, Y, $00-$03, $0A-$0B, $0E-$0F. Clobbers A, $04-$07, $09.
D8B7A_EmitWorld8:
  STZ.b $09
  LDA.b #$04 : BRA D8B7A_EmitWorldCommon
D8B7A_EmitWorld16:
  LDA.b #$02 : STA.b $09
  LDA.b #$08
D8B7A_EmitWorldCommon:
{
  PHY
  REP #$20
  AND.w #$00FF : STA.b $06
  LDA.b $0A : JSR Manta_B7ASext8
  CLC : ADC.b $00 : SEC : SBC.b $E2 : SEC : SBC.b $06 : STA.b $04
  LDA.b $0B : JSR Manta_B7ASext8
  CLC : ADC.b $02 : SEC : SBC.b $E8 : SEC : SBC.b $06 : STA.b $06
  SEP #$20
  JSL Manta_EmitOamSized_Long|$800000
  PLY
  RTS
}
D8B7A_EmitPair8:
  JSR D8B7A_EmitWorld8
  JSR D8B7A_NegAB
  JMP D8B7A_EmitWorld8
D8B7A_EmitPair16:
  JSR D8B7A_EmitWorld16
  JSR D8B7A_NegAB
  JMP D8B7A_EmitWorld16
D8B7A_NegAB:
  LDA.b $0A : EOR.b #$FF : INC A : STA.b $0A
  LDA.b $0B : EOR.b #$FF : INC A : STA.b $0B
  RTS
D8B7A_EmitRadial4Diag16:
  LDA.b $0F : STA.b $0A : LSR A : STA.b $0B
  JSR D8B7A_EmitPair16
  LDA.b $0A : EOR.b #$FF : INC A : STA.b $0A
  JMP D8B7A_EmitPair16

; Bare non-staggered Manta diagonal face-open glints (Region A, prio 2).
; Emits 2 pulsing diagonal !MTile_ShieldSpark ($9F) glints around each bare,
; non-staggered Orbit/Charge Manta's face (Mother: dy=-22, Withdraw 0 or >=3, MPat < Tell,
; allowed in both LOW & HIGH stance; Gale: dy=-10). Zero-push fast exit when armored. M=8 X=8; preserves X/Y/DBR.
D8Fx_DrawBareSignifiers_Bank7A_Long:
{
  LDA.l Manta_PuffMask+0 : BEQ .run
  LDA.l Manta_PuffMask+1 : BEQ .run
    RTL
  .run
  PHB : PHX : PHY
  LDA.b #$7E : PHA : PLB
  LDY.b #$00
  .loop
    TYX
    LDA.w Manta_HP&$FFFF, X : BEQ .next
    LDA.w Manta_PuffMask&$FFFF, X : BNE .next
    LDA.w Manta_State&$FFFF, X : CMP.b #!MState_Staggered : BCS .next ; Orbit ($00) or Charge ($01) only
    CPY.b #$00 : BNE .emit
      LDA.w Manta_Withdraw&$FFFF : BEQ .chk_pat
      CMP.b #$03 : BCC .next
      .chk_pat
      LDA.w Manta_MPat&$FFFF : CMP.b #!MPat_Tell : BCS .next
    .emit
    TYA : ASL A : TAX
    REP #$20
    LDA.w Manta_X&$FFFF, X : STA.b $00
    LDA.w Manta_Y&$FFFF, X : SEC : SBC.w #10
    CPX.b #$00 : BNE + : SEC : SBC.w #12 : +
    STA.b $02
    SEP #$20
    LDA.b #!MTile_ShieldSpark : STA.b $08
    LDA.b #11 : STA.b $0A
    LDA.b $1A : AND.b #$08 : BEQ .diag_a
      LDA.b #-9 : STA.b $0B
      LDA.b #!MProp_Strike : BRA .set_p
    .diag_a
      LDA.b #9 : STA.b $0B
      LDA.b #!MProp_Solar
    .set_p
    STA.b $0C
    LDA.b $1A : AND.b #$04 : BEQ +
      LDA.b $0C : ORA.b #$40 : STA.b $0C
    +
    JSR D8B7A_EmitPair8
    .next
    INY : CPY.b #$02 : BCC .loop
  PLY : PLX : PLB
  RTL
}

; Round-6 combat FX (Bank $7A tail):
;   1. Armored Cloud Bounce (!MTile_WingDraft + !MTile_PuffPull) vs Metal/Ward Clink ($8D + $9F)
;   2. Shield-Break radial shatter (4x !MTile_PuffB wisps + center !MTile_StrikeFlash)
;   3. Solo Aggro Cloud Pad vantage ring (!MTile_StrikeRing) when HIGH stance or bare Mother
;   4. Mother departure rumble directional chevron (!MTile_StrikeCorner) beside Link
; Zero-push fast exit when inactive. M=8 X=8; preserves X/Y/DBR.
D8Fx_DrawR6CombatFx_Bank7A_Long:
{
  LDA.l Manta_TinkTmr : CMP.b #11 : BCS .run
  LDA.l D8Fx_BreakTmr : BNE .run
  LDA.l Manta_BankSlide : BNE .fast_out ; BankSlide already emits Pad ring & Link chevron
  LDA.l Manta_Stance : CMP.b #$01 : BEQ .chk_pad_fast
  LDA.l Manta_PuffMask+0 : BNE .chk_dep_fast
  LDA.l Manta_Phase2 : BEQ .chk_dep_fast
  LDA.l Manta_HP+1 : BEQ .chk_pad_fast
  .chk_dep_fast
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BNE .fast_out
  LDA.l Manta_RideState : CMP.b #$01 : BEQ .run
  .fast_out
  RTL
  .chk_pad_fast
  LDA.l Manta_HP+0 : BEQ .chk_dep_fast
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BCS .chk_dep_fast
  LDA.l Manta_RideState : CMP.b #$03 : BEQ .chk_dep_fast
  LDA.l Manta_PadState : CMP.b #$02 : BCS .chk_dep_fast

  .run
  PHB : PHX : PHY
  LDA.b #$7E : PHA : PLB

  ; 1. Tink feedback (Manta_TinkTmr > 10): armored cloud bounce vs metal/ward clink
  LDA.w Manta_TinkTmr&$FFFF : CMP.b #11 : BCC .chk_break
    STA.b $0E
    REP #$20
    LDA.w Manta_TinkX&$FFFF : STA.b $00
    LDA.w Manta_TinkY&$FFFF : STA.b $02
    SEP #$20
    LDA.l D8Fx_TinkKind : BNE .cloud_tink
      STZ.b $0A : STZ.b $0B
      LDA.b #!MTile_StrikeRing : STA.b $08
      LDA.b #!MProp_Strike : STA.b $0C
      JSR D8B7A_EmitWorld16
      LDA.b #21 : SEC : SBC.b $0E : ASL A : STA.b $0A
      EOR.b #$FF : INC A : STA.b $0B
      LDA.b #!MTile_ShieldSpark : STA.b $08
      LDA.b #!MProp_Solar : STA.b $0C
      JSR D8B7A_EmitWorld8
      BRA .chk_break
    .cloud_tink
    LDA.b #21 : SEC : SBC.b $0E : STA.b $0F ; step 1..10
    ASL A : STA.b $0A                        ; +2..+20 px
    LDA.b $0F : EOR.b #$FF : INC A : STA.b $0B ; -1..-10 px
    LDA.b #!MTile_WingDraft : STA.b $08
    LDA.b $1A : AND.b #$02 : ASL #5 : ORA.b #!MProp_Strike : STA.b $0C
    JSR D8B7A_EmitWorld16
    JSR D8B7A_NegAB                          ; (-2*step, +step)
    LDA.b #!MTile_PuffPull : STA.b $08
    LDA.b $0E : CMP.b #17 : BCC + : LDA.b #!MProp_Solar : BRA ++ : + : LDA.b #!MProp_Gale : ++
    STA.b $0C
    JSR D8B7A_EmitWorld16

  .chk_break
  ; 2. Shield-break radial shatter (D8Fx_BreakTmr 16 -> 1)
  LDA.l D8Fx_BreakTmr : BEQ .chk_hi_pad
    STA.b $0E
    REP #$20
    LDA.l D8Fx_BreakX : STA.b $00
    LDA.l D8Fx_BreakY : STA.b $02
    SEP #$20
    LDA.b $0E : CMP.b #$09 : BCC .break_wisps
      STZ.b $0A : STZ.b $0B
      LDA.b #!MTile_StrikeFlash : STA.b $08
      LDA.b $1A : AND.b #$02 : BEQ + : LDA.b #!MProp_Strike : BRA ++ : + : LDA.b #!MProp_Solar : ++
      STA.b $0C
      JSR D8B7A_EmitWorld16
    .break_wisps
    LDA.b #17 : SEC : SBC.b $0E : ASL A : STA.b $0F ; r = 2..32 px
    LDA.b #!MTile_PuffB : STA.b $08
    LDA.b $0E : CMP.b #13 : BCC + : LDA.b #!MProp_Solar : BRA ++ : + : LDA.b #!MProp_Gale : ++
    STA.b $0C
    JSR D8B7A_EmitRadial4Diag16

  .chk_hi_pad
  ; 3 & 4 defer to Bank $75's BankSlide draw when BankSlide != 0
  LDA.w Manta_BankSlide&$FFFF : BEQ + : BRL .done : +
  LDA.w Manta_HP+0&$FFFF : BEQ .chk_depart
  LDA.w Manta_RideState&$FFFF : CMP.b #$03 : BEQ .chk_depart
  LDA.w Manta_PadState&$FFFF : CMP.b #$02 : BCS .chk_depart
  LDA.w Manta_MPat&$FFFF : CMP.b #!MPat_Tell : BCS .chk_depart
  LDA.w Manta_Stance&$FFFF : CMP.b #$01 : BEQ .pad_ring
  LDA.w Manta_PuffMask+0&$FFFF : BNE .chk_depart
  LDA.w Manta_Phase2&$FFFF : BEQ .chk_depart
  LDA.w Manta_HP+1&$FFFF : BNE .chk_depart
  .pad_ring
  LDA.b $1A : AND.b #$08 : BEQ .chk_depart
    REP #$20
    LDA.w Manta_CloudPadX&$FFFF : BEQ .chk_depart16
    STA.b $00
    LDA.w Manta_CloudPadY&$FFFF : SEC : SBC.w #$0006 : STA.b $02
    SEP #$20
    STZ.b $0A : STZ.b $0B
    LDA.b #!MTile_StrikeRing : STA.b $08
    LDA.b $1A : AND.b #$04 : BEQ + : LDA.b #!MProp_Solar : BRA ++ : + : LDA.b #!MProp_Strike : ++
    STA.b $0C
    JSR D8B7A_EmitWorld16
    BRA .chk_depart
  .chk_depart16
  SEP #$20

  .chk_depart
  ; 4. Mother departure rumble (!MPat_Tell while Link rides Mother): directional chevron toward Gale/Pad
  LDA.w Manta_MPat&$FFFF : CMP.b #!MPat_Tell : BNE .done
  LDA.w Manta_RideState&$FFFF : CMP.b #$01 : BNE .done
    REP #$20
    LDA.b $22 : CLC : ADC.w #$0008 : STA.b $00
    LDA.b $20 : CLC : ADC.w #$0004 : STA.b $02
    LDA.w Manta_X+2&$FFFF
    LDX.w Manta_HP+1&$FFFF : BNE +
      LDA.w Manta_CloudPadX&$FFFF
    +
    CMP.b $00
    SEP #$20
    LDA.b #$00 : ROR A : EOR.b #$80 : STA.b $0E ; bit 7: 0 = Right/+X, $80 = Left/-X
    LDA.b $1A : AND.b #$02 : BEQ + : LDA.b #!MProp_Strike : BRA ++ : + : LDA.b #!MProp_Solar : ++
    STA.b $0F
    LDA.b $1A : LSR A : AND.b #$03 : STA.b $0A
    ASL A : CLC : ADC.b $0A : CLC : ADC.b #12 ; lead 12..21 px
    BIT.b $0E : BPL .dep_right
      EOR.b #$FF : INC A : STA.b $0A
      LDA.b $0F : STA.b $0C
      BRA .dep_emit
    .dep_right
      STA.b $0A
      LDA.b $0F : ORA.b #$40 : STA.b $0C
    .dep_emit
    LDA.b #-4 : STA.b $0B
    LDA.b #!MTile_StrikeCorner : STA.b $08
    JSR D8B7A_EmitWorld8

  .done
  PLY : PLX : PLB
  RTL
}
