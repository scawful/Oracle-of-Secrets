; =========================================================
; Twin Cloud Mantas Engine Helpers & OAM Renderer (Bank $2E, after the $2EC000 art)
; Included from Sprites/Bosses/d8_boss.asm inside Bank $2E (DBR = $2E).
; Rules:
;   - All $7ED4xx / $7Exxxx / $7Fxxxx long ops use A + (, X) only (valid 65816).
;   - Zero STZ.l / LDY.l / CPX.l / addr.l, Y instructions.
;   - Bank $2E tables use .w (16-bit absolute, valid with both ,X and ,Y under DBR=$2E).
; =========================================================

; !MPose_* / !MTile_* / !MProp_* defines live in d8_boss_tables.asm (included first).

; ---------------------------------------------------------
; Initialization on Room $0096 Entry
; ---------------------------------------------------------

Manta_InitArenaAndTwins:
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
  SEP #$20
  LDA.b #$00 : STA.l Manta_FellFlag
  INC A : STA.l Manta_IntroStep          ; 1 = entry cinematic armed (bank $73)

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
  ; Buoyant Cloud-Puff spring pad on West open sky ($002C,$00A4) clear of Gale wingman.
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
  RTS
}

; ---------------------------------------------------------
; Action 0 -> 1: Quick Aerial Cloud-Gust Arrival onto Manta 0 Back
; ---------------------------------------------------------

Manta_RunIntroSeal:
{
  ; The entry cinematic (Manta_IntroCine_Long) owns the room until Link lands.
  LDA.l Manta_IntroStep : CMP.b #$05 : BCS + : RTS : +
  JSR Manta_SyncOpenSkyFrame
  JSR Manta_UpdateRidePhysics

  LDA.l Manta_BlowTimer : BEQ .trigger_combat
    DEC : STA.l Manta_BlowTimer
    CMP.b #11 : BNE +
      JSR D8Boss_LoadPalettes
      LDA.b #11
    +
    CMP.b #10 : BNE .wait
      LDA.b #$2D : STA.w $012E ; low wind rumble SFX2.$2D
    .wait
    RTS

  .trigger_combat
  LDA.l SkyQuestFlags : ORA.b #!SkyQuest_BossBlowoutDone : STA.l SkyQuestFlags
  LDA.b #$0C : STA.w $012E
  LDA.b #!MACT_Combat : STA.w SprAction, X
  RTS
}

Manta_RunBlowout:
{
  JSR Manta_SyncOpenSkyFrame
  JSR Manta_UpdateRidePhysics
  LDA.b #!MACT_Combat : STA.w SprAction, X
  RTS
}

; ---------------------------------------------------------
; Action 2: Full Option A1 Twin Cloud Mantas Combat Loop
; ---------------------------------------------------------

Manta_RunCombat:
{
  LDA.b #$00 : JSR Manta_TickOne
  LDA.b #$01 : JSR Manta_TickOne
  JSL Manta_Director_Long|$800000              ; Mother patterns/departures; eases both Mantas

  JSR Manta_UpdatePuffs
  JSR Manta_UpdateOrbs
  JSR Manta_UpdateWingDrafts
  JSR Manta_SyncOpenSkyFrame
  JSR Manta_UpdateRidePhysics
  JSR Manta_CheckSwordAndContact
  JSR Manta_UpdateMinis
  JSL D8Fx_TickCombatFx_Long|$800000
  JSL Manta_FxCombat_Long|$800000

  LDA.l Manta_HP+0 : ORA.l Manta_HP+1 : BNE .continue
    LDA.b #$30 : STA.l BossKit_Quake
    LDA.b #$01 : STA.l Manta_Sanctuary
    LDA.b #52 : STA.l Manta_BlowTimer
    LDA.b #$0C : STA.w $012E
    LDA.b #!MACT_Sanctuary : STA.w SprAction, X
    JSL Manta_RaiseSanctuaryIsland|$800000
  .continue
  RTS
}


Manta_TickOne:
{
  PHX
  TAX ; X = manta index (0 or 1)
  LDA.l Manta_State, X : CMP.b #!MState_Dead : BNE .alive
    PLX : RTS
  .alive

  LDA.l Manta_Flash, X : BEQ + : DEC : STA.l Manta_Flash, X : +

  LDA.l Manta_Phase2 : BEQ .ang1
    LDA.b $1A : AND.b #$01 : INC A : BRA .add_ang ; Storm 1.5x (alternating +1/+2)
  .ang1
    LDA.b #$01
  .add_ang
  CLC : ADC.l Manta_Angle, X : STA.l Manta_Angle, X

  LDA.l Manta_State, X
  BEQ .st_orbit
  CMP.b #!MState_Charge : BNE + : BRL .st_charge : +
  CMP.b #!MState_Staggered : BNE + : BRL .st_staggered : +
  CMP.b #!MState_Hurt : BNE + : BRL .st_hurt : +
  CMP.b #!MState_Dive : BNE + : JSL Manta_DiveTick_Long|$800000 : PLX : RTS : +
  BRL .st_recover

  .st_orbit
    TXA : JSR Manta_UpdateOrbitPos
    JSL Manta_StormOrbit_Long|$800000    ; storm Gale: figure-8
    LDA.l Manta_Angle, X : AND.b #$3F : BNE .no_draft
      TXA : JSR Manta_SpawnWingDraft
    .no_draft
    LDA.l Manta_Timer, X : BEQ .orbit_ready
      DEC : STA.l Manta_Timer, X
      PLX : RTS
    .orbit_ready
    TXA : JSL Manta_MayCharge_Long|$800000 : BCS + : PLX : RTS : +
    LDA.l Manta_PuffMask, X : BEQ .to_charge
    LDA.l Manta_Phase2 : BNE .to_charge
    LDA.b $1A : AND.b #$01 : BNE .to_charge
      LDA.b #60 : STA.l Manta_Timer, X
      PLX : RTS
    .to_charge
    ; Every damaging attack tells >= 30 f: the mouth charge grows over the
    ; whole charge (Manta_DrawHazardCues_Long), with a rising chime.
    LDA.b #!MState_Charge : STA.l Manta_State, X
    LDA.l Manta_Phase2 : BEQ + : LDA.b #38 : BRA .set_chg : + : LDA.b #40
    .set_chg
    STA.l Manta_Timer, X
    LDA.b #$37 : STA.w $012E             ; SFX2.37 spin charged
    PLX : RTS

  .st_charge
    LDA.l Manta_Timer, X : BEQ .fire_orb
      DEC : STA.l Manta_Timer, X
      PLX : RTS
    .fire_orb
    TXA : JSR Manta_SpawnOrbAtLink
    JSL Manta_AfterOrb_Long|$800000 : BCC + : PLX : RTS : + ; storm Gale: 2-orb volley
    LDA.b #!MState_Orbit : STA.l Manta_State, X
    LDA.l Manta_Phase2 : BEQ + : LDA.b #130 : BRA .set_cd : + : LDA.b #105 ; Option A post-orb CD
    .set_cd
    STA.l Manta_Timer, X
    PLX : RTS

  .st_staggered
    ; The Gale comes alongside the ground Link stands on (in sword reach);
    ; the Mother glides to her deck anchor.
    CPX.b #$01 : BNE +
      JSL Manta_GaleStaggerSpot_Long|$800000
      BRA ++
    +
    TXA : JSR Manta_ApproachDeckAnchor
    ++
    LDA.l Manta_Timer, X : BEQ .recover_now
      DEC : STA.l Manta_Timer, X
      PLX : RTS
    .recover_now
    LDA.b #!MState_Recover : STA.l Manta_State, X
    LDA.b #30 : STA.l Manta_Timer, X
    TXA : JSR Manta_SpawnWingDraft
    JSL Manta_RecoverPuffsAndGap_Long|$800000 ; sets 90f post-stagger breather; A = $03 (or $07 at Storm HP=1)
    STA.l Manta_PuffMask, X
    TXA : JSR Manta_ResetMantaPuffs
    PLX : RTS

  .st_hurt
    LDA.l Manta_Timer, X : BEQ .hurt_done
      DEC : STA.l Manta_Timer, X
      PLX : RTS
    .hurt_done
    LDA.l Manta_StunHits, X : CMP.b #$02 : BCS .recover_now
      LDA.b #!MState_Staggered : STA.l Manta_State, X
      LDA.b #70 : STA.l Manta_Timer, X
      PLX : RTS

  .st_recover
    TXA : JSR Manta_UpdateOrbitPos
    LDA.l Manta_Timer, X : BEQ .back_to_orbit
      DEC : STA.l Manta_Timer, X
      PLX : RTS
    .back_to_orbit
    LDA.b #!MState_Orbit : STA.l Manta_State, X
    LDA.b #85 : STA.l Manta_Timer, X
    PLX : RTS
}

; Update Manta_X[i], Manta_Y[i] gliding inside the 256x224 NW open-sky viewport. A = 0/1.
Manta_UpdateOrbitPos:
{
  PHX : PHY
  TAX ; byte index 0/1
  LDA.l Manta_Angle, X : LSR #2 : AND.b #$3F : TAY ; Y = 64-entry phase
  TXA : ASL A : TAX ; X = word index 0/2

  REP #$20
  LDA.w Manta_OrbitDX, Y : AND.w #$00FF : CMP.w #$0080 : BCC + : ORA.w #$FF00 : +
  CMP.w #$8000 : ROR A                  ; signed dx/2 (-52..+52)
  CPX.b #$00 : BEQ .x_scaled
    STA.b $00
    CMP.w #$8000 : ROR A                ; signed dx/4
    CLC : ADC.b $00                     ; Gale wingman: wide 3/4*dx (-78..+78)
  .x_scaled
  CLC : ADC.w #$0080 : ADC.l Manta_OriginX : STA.l Manta_X, X
  SEP #$20

  TYA : ASL A : AND.b #$3F : TAY
  REP #$20
  LDA.w Manta_OrbitDY, Y : AND.w #$00FF : CMP.w #$0080 : BCC + : ORA.w #$FF00 : +
  CMP.w #$8000 : ROR A                  ; signed dy/2 (-28..+28)
  CPX.b #$00 : BEQ .y_scaled
    STA.b $00
    CMP.w #$8000 : ROR A
    CLC : ADC.b $00                     ; Gale wingman: (-42..+42)
  .y_scaled
  CLC : ADC.w #$0078 : ADC.l Manta_OriginY : STA.l Manta_Y, X
  SEP #$20
  PLY : PLX
  RTS
}

; Moves stunned Manta smoothly onto Manta_TargetDeck[X] anchor. A = 0/1.
Manta_ApproachDeckAnchor:
{
  PHX : PHY
  TAX
  LDA.l Manta_TargetDeck, X : AND.b #$03 : ASL A : TAY ; Y = deck word index
  TXA : ASL A : TAX ; X = manta word index 0/2
  REP #$20
  LDA.w Manta_DeckLocalX, Y : CLC : ADC.l Manta_OriginX : STA.b $00
  LDA.w Manta_DeckLocalY, Y : CLC : ADC.l Manta_OriginY : STA.b $02

  LDA.b $00 : SEC : SBC.l Manta_X, X : BEQ .x_done : BPL .x_pos
    CMP.w #-4 : BPL .x_snap
    LDA.l Manta_X, X : SEC : SBC.w #$0004 : STA.l Manta_X, X : BRA .x_done
  .x_pos
    CMP.w #5 : BCC .x_snap
    LDA.l Manta_X, X : CLC : ADC.w #$0004 : STA.l Manta_X, X : BRA .x_done
  .x_snap
    LDA.b $00 : STA.l Manta_X, X
  .x_done

  LDA.b $02 : SEC : SBC.l Manta_Y, X : BEQ .y_done : BPL .y_pos
    CMP.w #-4 : BPL .y_snap
    LDA.l Manta_Y, X : SEC : SBC.w #$0004 : STA.l Manta_Y, X : BRA .y_done
  .y_pos
    CMP.w #5 : BCC .y_snap
    LDA.l Manta_Y, X : CLC : ADC.w #$0004 : STA.l Manta_Y, X : BRA .y_done
  .y_snap
    LDA.b $02 : STA.l Manta_Y, X
  .y_done
  SEP #$20
  PLY : PLX
  RTS
}

; Entry: X = manta index (0 or 1). Picks Deck A/B/C nearest to Manta.
Manta_SelectDeckForStagger:
{
  PHX
  TXA : ASL A : TAX
  REP #$20
  LDA.l Manta_X, X : SEC : SBC.l Manta_OriginX : STA.b $00
  LDA.l Manta_Y, X : SEC : SBC.l Manta_OriginY : STA.b $02
  LDA.b $02 : CMP.w #$0118 : BCS .bot
    SEP #$20 : LDA.b #$01 : BRA .store
  .bot
  LDA.b $00 : CMP.w #$0108 : BCC .da
    SEP #$20 : LDA.b #$02 : BRA .store
  .da
  SEP #$20 : LDA.b #$00
  .store
  PLX
  STA.l Manta_TargetDeck, X
  RTS
}

; ---------------------------------------------------------
; (a) Gust Jar Suction vs Cloud Armor Puffs
; ---------------------------------------------------------

Manta_ResetMantaPuffs:
{
  PHX
  TAX
  LDA.b #$00
  CPX.b #$00 : BEQ .m0
    STA.l Manta_PuffMode+3
    STA.l Manta_PuffMode+4
    STA.l Manta_PuffMode+5
    PLX : RTS
  .m0
  STA.l Manta_PuffMode+0
  STA.l Manta_PuffMode+1
  STA.l Manta_PuffMode+2
  PLX
  RTS
}

Manta_UpdatePuffOrbitPositions:
{
  PHX : PHY
  LDY.b #$00 ; Y = puff index 0..5
  .loop
    TYX
    LDA.l Manta_PuffMode, X : BEQ + : BRL .next : +
    TYA : CMP.b #$03 : BCS .o1
      LDA.b #$00 : BRA .have_o
    .o1
      LDA.b #$01
    .have_o
    STA.b $06 ; owner 0/1
    TAX
    LDA.l Manta_State, X : CMP.b #!MState_Dead : BNE + : BRL .next : +

    ; Check PuffMask bit
    TYA : CMP.b #$03 : BCC + : SEC : SBC.b #$03 : +
    PHA ; local bit index 0..2
    PHX ; save owner
    PLX : LDA.l Manta_PuffMask, X : STA.b $07
    PLA : TAX
    LDA.w Manta_BitMask, X : AND.b $07 : BNE + : BRL .next : +

    ; Orbit phase = (Manta_Angle[owner] + Manta_PuffPhaseOff[puff]) >> 2 & $3F
    LDX.b $06
    LDA.l Manta_Angle, X : CLC : ADC.w Manta_PuffPhaseOff, Y
    LSR #2 : AND.b #$3F : STA.b $07

    ; Load owner X/Y into $00/$02
    LDA.b $06 : ASL A : TAX
    REP #$20
    LDA.l Manta_X, X : STA.b $00
    LDA.l Manta_Y, X : STA.b $02
    SEP #$20

    ; Write PuffX/Y[puff]
    PHY ; save puff Y
    TYA : ASL A : TAX ; X = word offset of puff
    LDY.b $07         ; Y = 64-entry phase
    LDA.w Manta_PuffOrbitX, Y
    REP #$20
    AND.w #$00FF : CMP.w #$0080 : BCC + : ORA.w #$FF00 : +
    CLC : ADC.b $00 : STA.l Manta_PuffX, X
    SEP #$20
    LDA.w Manta_PuffOrbitY, Y
    REP #$20
    AND.w #$00FF : CMP.w #$0080 : BCC + : ORA.w #$FF00 : +
    CLC : ADC.b $02 : STA.l Manta_PuffY, X
    SEP #$20
    PLY

    .next
    INY : CPY.b #$06 : BCS .done
    BRL .loop
  .done
  PLY : PLX
  RTS
}

Manta_UpdatePuffs:
{
  JSR Manta_UpdatePuffOrbitPositions

  PHX : PHY
  LDY.b #$00
  .loop
    TYA : CMP.b #$03 : BCC .m0
      LDA.b #$01 : STA.b $06
      TYA : SEC : SBC.b #$03 : BRA .chk_b
    .m0
      LDA.b #$00 : STA.b $06
      TYA
    .chk_b
    TAX
    LDA.w Manta_BitMask, X : STA.b $07
    LDX.b $06
    LDA.l Manta_PuffMask, X : AND.b $07 : BNE + : BRL .next : +
    LDA.l Manta_State, X : CMP.b #!MState_Dead : BNE + : BRL .next : +

    TYX
    LDA.l Manta_PuffMode, X : BEQ .mode_orbit
    CMP.b #$01 : BEQ .mode_pulled
      BRL .next

    .mode_orbit
    LDA.w !Manta_GustState : CMP.b #$01 : BEQ + : BRL .next : +
    TYA : JSR Manta_IsPuffInGustCone : BCS + : BRL .next : +
      TYX
      LDA.b #$01 : STA.l Manta_PuffMode, X
      LDA.b #$25 : STA.w $012E
      BRL .next

    .mode_pulled
    LDA.w !Manta_GustState : CMP.b #$01 : BEQ .pull_in
      TYX
      LDA.b #$00 : STA.l Manta_PuffMode, X
      BRL .next
    .pull_in
    TYA : ASL A : TAX ; X = word index of puff
    REP #$20
    LDA.b $22 : CLC : ADC.w #$0008 : STA.b $00
    LDA.b $20 : CLC : ADC.w #$000C : STA.b $02

    LDA.b $00 : SEC : SBC.l Manta_PuffX, X : BPL .px_pos
      CMP.w #-4 : BPL .px_hit
      LDA.l Manta_PuffX, X : SEC : SBC.w #$0004 : STA.l Manta_PuffX, X : BRA .py_step
    .px_pos
      CMP.w #5 : BCC .px_hit
      LDA.l Manta_PuffX, X : CLC : ADC.w #$0004 : STA.l Manta_PuffX, X : BRA .py_step
    .px_hit
      LDA.b $00 : STA.l Manta_PuffX, X
    .py_step
    LDA.b $02 : SEC : SBC.l Manta_PuffY, X : BPL .py_pos
      CMP.w #-4 : BPL .py_hit
      LDA.l Manta_PuffY, X : SEC : SBC.w #$0004 : STA.l Manta_PuffY, X : BRA .chk_pop
    .py_pos
      CMP.w #5 : BCC .py_hit
      LDA.l Manta_PuffY, X : CLC : ADC.w #$0004 : STA.l Manta_PuffY, X : BRA .chk_pop
    .py_hit
      LDA.b $02 : STA.l Manta_PuffY, X
    .chk_pop
    LDA.b $00 : SEC : SBC.l Manta_PuffX, X : BPL + : EOR.w #$FFFF : INC A : +
    CMP.w #17 : BCS .not_popped
    LDA.b $02 : SEC : SBC.l Manta_PuffY, X : BPL + : EOR.w #$FFFF : INC A : +
    CMP.w #17 : BCS .not_popped
      JSL D8Fx_ArmPopSpark_Long|$800000
      SEP #$20
      LDX.b $06
      LDA.l Manta_PuffMask, X : EOR.b $07 : STA.l Manta_PuffMask, X
      LDA.b #12 : STA.l Manta_Flash, X
      TYX
      LDA.b #$02 : STA.l Manta_PuffMode, X
      LDA.b #$1F : STA.w $012E
      BRA .next
    .not_popped
    SEP #$20

    .next
    INY : CPY.b #$06 : BCS .done
    BRL .loop
  .done
  PLY : PLX
  RTS
}

; Entry: A = puff slot 0..5. Out: Carry set if inside 104x44 Gust Jar cone! Preserves Y.
Manta_IsPuffInGustCone:
{
  ASL A : TAX
  REP #$20
  LDA.l Manta_PuffX, X : SEC : SBC.b $22 : SEC : SBC.w #$0008 : STA.b $00
  LDA.l Manta_PuffY, X : SEC : SBC.b $20 : SEC : SBC.w #$000C : STA.b $02
  SEP #$20
}
; Entry: M=8, $00/$02 = target minus Link's centre ($22+8, $20+12), 16-bit.
; Out: Carry set if inside the 104x44 Gust Jar cone. Preserves X/Y; any DBR.
Manta_InGustCone:
{
  LDA.w !Manta_GustDir : AND.b #$06
  BEQ .dir_up
  CMP.b #$02 : BEQ .dir_down
  CMP.b #$04 : BEQ .dir_left

  REP #$20
  LDA.b $00 : BMI .no : CMP.w #105 : BCS .no
  LDA.b $02 : BPL + : EOR.w #$FFFF : INC A : + : CMP.w #45 : BCS .no
  SEP #$20 : SEC : RTS

  .dir_up
  REP #$20
  LDA.b $02 : BPL .no : EOR.w #$FFFF : INC A : CMP.w #105 : BCS .no
  LDA.b $00 : BPL + : EOR.w #$FFFF : INC A : + : CMP.w #45 : BCS .no
  SEP #$20 : SEC : RTS

  .dir_down
  REP #$20
  LDA.b $02 : BMI .no : CMP.w #105 : BCS .no
  LDA.b $00 : BPL + : EOR.w #$FFFF : INC A : + : CMP.w #45 : BCS .no
  SEP #$20 : SEC : RTS

  .dir_left
  REP #$20
  LDA.b $00 : BPL .no : EOR.w #$FFFF : INC A : CMP.w #105 : BCS .no
  LDA.b $02 : BPL + : EOR.w #$FFFF : INC A : + : CMP.w #45 : BCS .no
  SEP #$20 : SEC : RTS

  .no
  SEP #$20 : CLC : RTS
}

; ---------------------------------------------------------
; (b) Energy Orbs + Mirror Shield Reflection ($7EF35A == 3)
; ---------------------------------------------------------

Manta_SpawnOrbAtLink:
{
  PHX : PHY
  STA.b $06 ; owner 0/1
  LDX.b #$00
  .find
    LDA.l Manta_OrbState, X : BEQ .free
    INX : CPX.b #$03 : BCC .find
    PLY : PLX : RTS
  .free
  LDA.b #$01 : STA.l Manta_OrbState, X
  LDA.b $06 : STA.l Manta_OrbOwner, X
  TXY ; Y = orb byte index (0..2)

  LDA.b $06 : ASL A : TAX ; X = owner word offset
  REP #$20
  LDA.l Manta_X, X : STA.b $00
  LDA.l Manta_Y, X : CLC : ADC.w #$0008 : STA.b $02
  JSL Manta_OrbSpawnPoint_Long|$800000 ; rider at point blank: drop it from above
  TYA : ASL A : TAX ; X = orb word offset
  LDA.b $00 : STA.l Manta_OrbX, X
  LDA.b $02 : STA.l Manta_OrbY, X
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.b $00 : STA.b $04
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.b $02 : STA.b $06
  SEP #$20
  TYX ; X = orb byte index

  LDA.b #$00
  LDY.b $05 : BMI .vx_neg
    REP #$20 : LDA.b $04 : CMP.w #20 : SEP #$20 : BCC .set_vx
    LDA.l Manta_Phase2 : BEQ + : LDA.b #$03 : BRA .set_vx : + : LDA.b #$02 : BRA .set_vx
  .vx_neg
    REP #$20 : LDA.b $04 : CMP.w #-20 : SEP #$20 : BCS .set_vx
    LDA.l Manta_Phase2 : BEQ + : LDA.b #-3 : BRA .set_vx : + : LDA.b #-2
  .set_vx
  STA.l Manta_OrbVX, X

  LDA.b #$00
  LDY.b $07 : BMI .vy_neg
    REP #$20 : LDA.b $06 : CMP.w #20 : SEP #$20 : BCC .set_vy
    LDA.l Manta_Phase2 : BEQ + : LDA.b #$03 : BRA .set_vy : + : LDA.b #$02 : BRA .set_vy
  .vy_neg
    REP #$20 : LDA.b $06 : CMP.w #-20 : SEP #$20 : BCS .set_vy
    LDA.l Manta_Phase2 : BEQ + : LDA.b #-3 : BRA .set_vy : + : LDA.b #-2
  .set_vy
  STA.l Manta_OrbVY, X
  ORA.l Manta_OrbVX, X : BNE .sfx
    LDA.b #$02 : STA.l Manta_OrbVY, X
  .sfx
  LDA.b #$1D : STA.w $012E
  PLY : PLX
  RTS
}

Manta_UpdateOrbs:
{
  JSL Manta_CarryRiderOrbs_Long|$800000 ; orbs at a rider fly in his carrier's frame
  PHX : PHY
  LDY.b #$00 ; Y = orb index 0..2
  .loop
    TYX
    LDA.l Manta_OrbState, X : BNE + : BRL .next : +
    STA.b $07 ; 1=enemy, 2=reflected, 3=fired Mirror light (bank $79)
    CMP.b #$03 : BNE +
      JSL Manta_LightBoltStep_Long|$800000
      BRL .next
    +
    CMP.b #$02 : BNE .advance
      JSR Manta_AimReflectedOrb ; entry X = orb byte index
    .advance
    TYX
    LDA.l Manta_OrbVX, X
    PHA
    TYA : ASL A : TAX
    PLA
    REP #$20
    AND.w #$00FF : CMP.w #$0080 : BCC + : ORA.w #$FF00 : +
    CLC : ADC.l Manta_OrbX, X : STA.l Manta_OrbX, X
    SEC : SBC.l Manta_OriginX
    CMP.w #504 : BCS .kill_orb
    SEP #$20

    TYX
    LDA.l Manta_OrbVY, X
    PHA
    TYA : ASL A : TAX
    PLA
    REP #$20
    AND.w #$00FF : CMP.w #$0080 : BCC + : ORA.w #$FF00 : +
    CLC : ADC.l Manta_OrbY, X : STA.l Manta_OrbY, X
    SEC : SBC.l Manta_OriginY
    CMP.w #504 : BCC .in_bounds
    .kill_orb
      SEP #$20
      TYX
      LDA.b #$00 : STA.l Manta_OrbState, X
      BRL .next
    .in_bounds
    SEP #$20

    LDA.b $07 : CMP.b #$01 : BNE .reflected_check
      ; Orb vs Link (bank $76): carry clear = no contact; else A = 0 the
      ; Mirror Shield meets it, 1 it hits him. X = orb*2.
      JSL Manta_OrbVsLink_Long|$800000 : BCC .no_link_hit
      CMP.b #$01 : BEQ .hurt_link
        TYX
        LDA.b #$02 : STA.l Manta_OrbState, X
        LDA.b #$06 : STA.w $012E
        JSR Manta_AimReflectedOrb
        BRL .next
      .hurt_link
        TYX
        LDA.b #$00 : STA.l Manta_OrbState, X
        JSR Manta_HurtLinkOrb
        BRL .next
      .no_link_hit
      BRL .next

    .reflected_check
      TYA : JSR Manta_CheckReflectedHitManta
    .next
    INY : CPY.b #$03 : BCS .done
    BRL .loop
  .done
  PLY : PLX
  RTS
}

; Entry: X = orb byte index (0..2). Preserves Y.
Manta_AimReflectedOrb:
{
  PHX : PHY
  STX.b $08 ; save orb byte index
  LDA.l Manta_OrbOwner, X : AND.b #$01 : TAX
  LDA.l Manta_State, X : CMP.b #!MState_Dead : BNE .tgt_ok
    TXA : EOR.b #$01 : TAX
    STX.b $09
    LDX.b $08
    LDA.b $09 : STA.l Manta_OrbOwner, X
    TAX
  .tgt_ok
  TXA : ASL A : TAX
  REP #$20
  LDA.l Manta_X, X : STA.b $00
  LDA.l Manta_Y, X : STA.b $02
  LDA.b $08 : AND.w #$0003 : ASL A : TAX
  LDA.b $00 : SEC : SBC.l Manta_OrbX, X : STA.b $00
  LDA.b $02 : SEC : SBC.l Manta_OrbY, X : STA.b $02
  SEP #$20

  LDX.b $08
  LDA.b #$00 : LDY.b $01 : BMI .rx_neg
    REP #$20 : LDA.b $00 : CMP.w #6 : SEP #$20 : BCC .rx_set
    LDA.b #$05 : BRA .rx_set
  .rx_neg
    REP #$20 : LDA.b $00 : CMP.w #-6 : SEP #$20 : BCS .rx_set
    LDA.b #-5
  .rx_set
  STA.l Manta_OrbVX, X

  LDA.b #$00 : LDY.b $03 : BMI .ry_neg
    REP #$20 : LDA.b $02 : CMP.w #6 : SEP #$20 : BCC .ry_set
    LDA.b #$05 : BRA .ry_set
  .ry_neg
    REP #$20 : LDA.b $02 : CMP.w #-6 : SEP #$20 : BCS .ry_set
    LDA.b #-5
  .ry_set
  STA.l Manta_OrbVY, X
  PLY : PLX
  RTS
}

; Entry: A = orb index (0..2). Preserves Y.
Manta_CheckReflectedHitManta:
{
  PHX : PHY
  STA.b $08 ; orb byte index
  ASL A : TAX ; orb word index
  REP #$20
  LDA.l Manta_OrbX, X : STA.b $00
  LDA.l Manta_OrbY, X : STA.b $02
  SEP #$20

  LDY.b #$00 ; manta index 0..1
  .chk_m
    TYX
    LDA.l Manta_State, X : CMP.b #!MState_Dead : BEQ .next_m
    ; Hurtbox = her drawn body (the ride shape) + the orb's drawn radius.
    REP #$20
    LDA.w #!Manta_OrbR : JSL Manta_PointHitsBody_Long|$800000 : BCC .miss_m
    SEP #$20

    LDX.b $08
    LDA.b #$00 : STA.l Manta_OrbState, X
    TYX ; X = hit manta 0/1
    JSR Manta_ReflectHitApply
    PLY : PLX : RTS

    .miss_m
    SEP #$20
    .next_m
    INY : CPY.b #$02 : BCS + : BRL .chk_m : +
  PLY : PLX
  RTS
}

; X = the Manta a reflected orb / fired Mirror light hits: strip a Cloud Armor
; puff, or stagger it once bare. X kept.
Manta_ReflectHitApply_Long:
  JSR Manta_ReflectHitApply
  RTL
Manta_ReflectHitApply:
{
  JSL Manta_GuardHit_Long|$800000 : BCC + : RTS : + ; the Mother leaving at her floor
  JSL D8Fx_ArmHitSpark_Long|$800000
  LDA.l Manta_PuffMask, X : BEQ .stagger
    DEC : AND.l Manta_PuffMask, X : STA.l Manta_PuffMask, X
    LDA.b #14 : STA.l Manta_Flash, X
    LDA.b #$08 : STA.l BossKit_Quake
    LDA.b #$05 : STA.w $012E
    RTS
  .stagger
  JSR Manta_SelectDeckForStagger
  LDA.b #!MState_Staggered : STA.l Manta_State, X
  LDA.b #200 : STA.l Manta_Timer, X
  LDA.b #$00 : STA.l Manta_StunHits, X
  LDA.b #20 : STA.l Manta_Flash, X
  LDA.b #$14 : STA.l BossKit_Quake
  LDA.b #$21 : STA.w $012E
  RTS
}

Manta_HurtLinkOrb:
  LDA.b #$04                           ; bump class 4: one heart
; A = bump damage class ($01 = half heart).
Manta_HurtLinkClass:
{
  PHX
  LDX.w $0FA0
  STA.w SprBump, X
  JSL Sprite_AttemptDamageToPlayerPlusRecoil
  PLX
  JSL Manta_KeepLinkOnCarrier_Long|$800000
  RTS
}


; ---------------------------------------------------------
; (c) Manta Wing-Draft Eddies + Roc's Cape Updraft Boost + Sword Punishes
; ---------------------------------------------------------

Manta_SpawnWingDraft:
{
  PHA : JSL Manta_DraftAllowed_Long|$800000 : PLA : BCS + : RTS : +
  PHX : PHY
  ASL A : TAX ; owner word offset
  LDA.l Manta_DraftTmr+0 : BEQ .s0
  LDA.l Manta_DraftTmr+1 : BEQ .s1
    PLY : PLX : RTS
  .s0 : LDY.b #$00 : BRA .alloc
  .s1 : LDY.b #$01
  .alloc
  REP #$20
  LDA.l Manta_X, X : STA.b $00
  LDA.l Manta_Y, X : CLC : ADC.w #$0010 : STA.b $02
  SEP #$20
  TYX
  LDA.b #140 : STA.l Manta_DraftTmr, X
  TYA : ASL A : TAX
  REP #$20
  LDA.b $00 : STA.l Manta_DraftX, X
  LDA.b $02 : STA.l Manta_DraftY, X
  SEP #$20
  PLY : PLX
  RTS
}

Manta_UpdateWingDrafts:
{
  PHX : PHY
  LDY.b #$00
  .loop
    TYX
    LDA.l Manta_DraftTmr, X : BEQ .next
      DEC : STA.l Manta_DraftTmr, X
      TYA : ASL A : TAX
      REP #$20
      LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.l Manta_DraftX, X
      BPL + : EOR.w #$FFFF : INC A : + : CMP.w #22 : BCS .no_boost
      LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.l Manta_DraftY, X
      BPL + : EOR.w #$FFFF : INC A : + : CMP.w #22 : BCS .no_boost
      SEP #$20
      if defined("ROCS_CAPE_MANTLE_TAG_DEFINED")
        JSL RocsCape_ApplyUpdraftBoost|$800000
      endif
      BRA .next
    .no_boost
      SEP #$20
    .next
    INY : CPY.b #$02 : BCC .loop
  PLY : PLX
  RTS
}

Manta_CheckSwordAndContact:
{
  LDA.b $3C : ORA.w $037A : BNE + : BRL .no_sword : +
  PHX : PHY
  LDA.b $2F : AND.b #$06 : TAX ; 0, 2, 4, 6 word index
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : CLC : ADC.w Manta_SwordOffX, X : STA.b $00
  LDA.b $20 : CLC : ADC.w #$000C : CLC : ADC.w Manta_SwordOffY, X : STA.b $02
  SEP #$20

  LDY.b #$00
  .chk_sword_m
    TYX
    LDA.l Manta_State, X : CMP.b #!MState_Dead : BNE + : BRL .next_sw : +
    CMP.b #!MState_Staggered : BEQ .stag_sw
    CMP.b #!MState_Hurt : BEQ .miss_sw8
      ; Armored / not staggered: the blade bounces off her with a clink.
      REP #$20
      LDA.w #!Manta_Slack : JSL Manta_PointHitsBody_Long|$800000
      SEP #$20
      BCC .miss_sw8
      JSL Manta_Tink_Long|$800000
      .miss_sw8
      BRL .next_sw
    .stag_sw
    LDA.l Manta_Flash, X : BEQ + : BRL .next_sw : +
    ; Riding the staggered Gale: any swing lands on the back under his boots.
    CPY.b #$01 : BNE +
      LDA.l Manta_RideState : CMP.b #$02 : BEQ .stag_hit
    +
    ; Hurtbox = her drawn body in the current pose (the ride shape) + slack.
    REP #$20
    LDA.w #!Manta_Slack : JSL Manta_PointHitsBody_Long|$800000 : BCC .miss_sw
    .stag_hit
    SEP #$20

    TYX
    JSL D8Fx_ArmHitSpark_Long|$800000
    LDA.b #22 : STA.l Manta_Flash, X
    LDA.l Manta_StunHits, X : INC : STA.l Manta_StunHits, X
    LDA.l Manta_HP, X : DEC : STA.l Manta_HP, X
    BEQ .kill_this_manta
      LDA.b #$0A : STA.l BossKit_Quake
      LDA.b #$21 : STA.w $012E
      LDA.b #!MState_Hurt : STA.l Manta_State, X
      LDA.b #24 : STA.l Manta_Timer, X
      BRA .next_sw
    .kill_this_manta
      LDA.b #!MState_Dead : STA.l Manta_State, X
      LDA.b #$00 : STA.l Manta_PuffMask, X
      LDA.b #$24 : STA.l BossKit_Quake
      LDA.b #$0C : STA.w $012E
      LDA.b #$01 : STA.l Manta_Phase2
      JSL D8Fx_ArmGaleDeath_Long|$800000
      BRA .next_sw
    .miss_sw
    SEP #$20
    .next_sw
    INY : CPY.b #$02 : BCS + : BRL .chk_sword_m : +
  PLY : PLX
  .no_sword
  RTS
}

; ---------------------------------------------------------
; Action 3: Sanctuary Cloud Victory Transition
; ---------------------------------------------------------

Manta_RunSanctuary:
{
  JSL Manta_PinLinkToIsland|$800000
  ; Keep Mother visible during the 52f Sanctuary beat (eliminates pop-out before Action 4 finale).
  LDA.b #$02 : STA.l Manta_Sanctuary
  JSR Manta_SyncOpenSkyFrame
  LDA.l Manta_BlowTimer : BEQ .to_finale
    DEC : STA.l Manta_BlowTimer
    RTS
  .to_finale
  LDA.b #160 : STA.l Manta_BlowTimer
  LDA.b #!MACT_Explode : STA.w SprAction, X
  RTS
}


; =========================================================
; Unified Hardware Option A1 Sync & Ride Physics
; =========================================================

Manta_SyncOpenSkyFrame:
{
  JSR Manta_SetArenaCamera
  REP #$20
  LDA.l Manta_SkyScrollX : INC A : STA.l Manta_SkyScrollX
  LDA.b $1A : AND.w #$0001 : BNE +
    LDA.l Manta_SkyScrollY : INC A : STA.l Manta_SkyScrollY
  +

  ; Buoyant Cloud-Puff Pad: anchor, bob and come-and-go (bank $6B).
  SEP #$20
  JSL Manta_PadUpdate_Long|$800000
  REP #$20

  ; Manta_Sanctuary: 0 = fight, 1 = Mother hidden, 2 = Mother shown (Sanctuary/finale).
  ; Also hide BG2 ($1C bit 1) whenever Mother is parked away (Withdraw==2 / MPat==4) or dead
  ; so lag frames after $02:87FC can never flash her corner horn at (232, 208).
  LDA.l Manta_Sanctuary : AND.w #$00FF : CMP.w #$0002 : BEQ .show_mother
  CMP.w #$0001 : BEQ .hide_mother
  LDA.l Manta_HP+0 : AND.w #$00FF : BEQ .hide_mother
  LDA.l Manta_Withdraw : AND.w #$00FF : CMP.w #$0002 : BEQ .hide_mother
  LDA.l Manta_MPat : AND.w #$00FF : CMP.w #$0004 : BEQ .hide_mother
  .show_mother
    LDA.l Manta_X+0 : SEC : SBC.l Manta_OriginX : STA.b $00
    LDA.w #$0100 : SEC : SBC.b $00 : STA.l Manta_Bg2Hofs
    LDA.l Manta_Y+0 : SEC : SBC.l Manta_OriginY : STA.b $02
    LDA.w #$0100 : SEC : SBC.b $02 : STA.l Manta_Bg2Vofs
    SEP #$20
    LDA.l Manta_IntroStep : CMP.b #$03 : BCC + : LDA.b $1C : ORA.b #$02 : STA.b $1C : +
    REP #$20
    BRA .commit_scroll
  .hide_mother
  LDA.w #$0000 : STA.l Manta_Bg2Hofs
  LDA.w #$0180 : STA.l Manta_Bg2Vofs
  SEP #$20 : LDA.b $1C : AND.b #$FD : STA.b $1C : REP #$20
  .commit_scroll
  LDA.l Manta_Bg2Hofs    : CLC : ADC.l $7E011A : STA.l $7E011E
  LDA.l Manta_Bg2Vofs    : CLC : ADC.l $7E011C : STA.l $7E0122
  LDA.l Manta_SkyScrollX : CLC : ADC.l $7E011A : STA.l $7E0120
  LDA.l Manta_SkyScrollY : CLC : ADC.l $7E011C : STA.l $7E0124
  SEP #$20
  RTS
}

Manta_UpdateRidePhysics:
{
  LDA.b $10 : CMP.b #$07 : BNE .exit_early
  LDA.b $11 : BEQ .in_room
  .exit_early
  BRL .store_prev
  .in_room

  ; Fill Map A/B with pit ($20) once after Module07_07_11_CacheRoomAndSetMusic
  ; rebuilds $7F2000 from $01E9 (ground rule: open sky is a fall). Sentinel:
  ; Map A's last cell ($7F2FFF, row 63 col 63, far outside the arena) holds
  ; !Manta_ColSentinel after the fill; a room rebuild overwrites it.
  LDA.l $7F2FFF : CMP.b #!Manta_ColSentinel : BEQ .col_clean
    PHX
    REP #$30
    LDA.w #$FFFF : STA.l Manta_GroundBlk
    LDX.w #$0FFE
    LDA.w #$2020
    .clr_sky_col
      STA.l $7F2000, X
      STA.l $7F3000, X
      DEX #2
      BPL .clr_sky_col
    SEP #$30
    LDA.b #!Manta_ColSentinel : STA.l $7F2FFF
    PLX
    STZ.b $59 : STZ.b $5A : STZ.b $5B : STZ.b $5E
    LDA.b $5D : CMP.b #$01 : BNE .col_clean
      STZ.b $5D
  .col_clean

  ; Ground rule: Link falling through open sky (native pit, $5B >= 2) is not
  ; carried; on the first frame back after Module07_14 recovery he respawns
  ; on a living carrier.
  LDA.b $5B : CMP.b #$02 : BCC .not_falling
    LDA.b #$01 : STA.l Manta_FellFlag
    LDA.b #$00 : STA.l Manta_AirFrom
    JSL Manta_RestoreGroundBlock|$800000
    BRL .store_prev
  .not_falling
  LDA.l Manta_FellFlag : BEQ .no_respawn
    LDA.b #$00 : STA.l Manta_FellFlag
    LDA.l Manta_Sanctuary : BNE .no_respawn
    JSL Manta_RespawnOnCarrier|$800000
  .no_respawn

  ; If Link entered $0096 via a warp outside the NW viewport, place onto Manta 0 back cleanly.
  REP #$20
  LDA.b $22 : SEC : SBC.l Manta_OriginX : CMP.w #$00F8 : BCS .snap_to_mother
  LDA.b $20 : SEC : SBC.l Manta_OriginY : CMP.w #$00D8 : BCC .bounds_ok
  .snap_to_mother
    LDA.l Manta_X+0 : SEC : SBC.w #$0008 : STA.b $22
    LDA.l Manta_Y+0 : SEC : SBC.w #$0010 : STA.b $20
    BRA .bounds_ok
  .exit_sync
  BRL .store_prev

  .bounds_ok
  ; Clamp Link inside NW sky viewport bounds [+$14..+$E4, +$1C..+$C4]
  LDA.b $22 : SEC : SBC.l Manta_OriginX
  BPL + : LDA.l Manta_OriginX : CLC : ADC.w #$0014 : STA.b $22 : BRA .y_clamp : +
  CMP.w #$0014 : BCS + : LDA.l Manta_OriginX : CLC : ADC.w #$0014 : STA.b $22 : BRA .y_clamp : +
  CMP.w #$00E4 : BCC .y_clamp
    LDA.l Manta_OriginX : CLC : ADC.w #$00E4 : STA.b $22
  .y_clamp
  LDA.b $20 : SEC : SBC.l Manta_OriginY
  BPL + : LDA.l Manta_OriginY : CLC : ADC.w #$001C : STA.b $20 : BRA .clamped : +
  CMP.w #$001C : BCS + : LDA.l Manta_OriginY : CLC : ADC.w #$001C : STA.b $20 : BRA .clamped : +
  CMP.w #$00C4 : BCC .clamped
    LDA.l Manta_OriginY : CLC : ADC.w #$00C4 : STA.b $20
  .clamped

  SEP #$20
  LDA.l Manta_Sanctuary : BEQ + : BRL .store_prev : +
  JSL Manta_RideReset_Long|$800000
  JSL Manta_RestoreGroundBlock|$800000
  LDA.b $5B : BEQ + : BRL .store_prev : +
  ; In the air (Roc's Cape, pad updraft) he keeps the motion of the Manta he
  ; jumped from and the floor patch rides under him (the native hop/recoil tile
  ; check would otherwise drop him mid-jump). Open sky takes him only when he
  ; comes down there.
  LDA.b $24 : BMI + : CMP.b #$06 : BCC + : JSL Manta_AirCarry_Long|$800000 : BRL .store_prev : +

  ; Compute Link center ($00 = X+8, $02 = Y+12)
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : STA.b $00
  LDA.b $20 : CLC : ADC.w #$000C : STA.b $02

  ; 0. Cloud pad first: it is drawn over both Mantas, so a Manta gliding under
  ; it never lifts Link off it. Feet on its white top (Manta_PadStand_Long).
  SEP #$20
  JSL Manta_PadStand_Long|$800000 : BCC + : BRL .store_prev : +
  REP #$20

  ; 1. Mother Manta 0 ride check (160x96 BG2 body vs Manta_MotherPrev)
  LDA.l Manta_HP+0 : AND.w #$00FF : BEQ .chk_gale
  ; Her body stays ground while it is under Link: leaving (Exit) she carries him
  ; until the viewport clamp holds him at the edge and her back slides out from
  ; under him; flying back in (Return) he can land on her again. Parked off
  ; screen (Away, MPat 4) she is never ground.
  LDA.l Manta_MPat : AND.w #$00FF : CMP.w #$0004 : BEQ .chk_gale
  ; Ground is her drawn body (row widths from the art, Manta_OnBody_Long), not a box.
  LDY.b #$00 : JSL Manta_OnBody_Long|$800000 : BCC .chk_gale
    LDA.l Manta_X+0 : SEC : SBC.l Manta_MotherPrevX
    CLC : ADC.b $22 : STA.b $22
    LDA.l Manta_Y+0 : SEC : SBC.l Manta_MotherPrevY
    CLC : ADC.b $20 : STA.b $20
    SEP #$20
    LDA.b #$01 : STA.l Manta_RideState
    JSL Manta_WriteGroundBlock|$800000
    BRL .store_prev

  .chk_gale
  ; 2. Gale Azure Manta 1 ride check (her 64x48 OAM body, row widths from the art)
  LDA.l Manta_HP+1 : AND.w #$00FF : BEQ .chk_pad
  LDY.b #$01 : JSL Manta_OnBody_Long|$800000 : BCC .chk_pad
    LDA.l Manta_X+2 : SEC : SBC.l Manta_GalePrevX
    CLC : ADC.b $22 : STA.b $22
    LDA.l Manta_Y+2 : SEC : SBC.l Manta_GalePrevY
    CLC : ADC.b $20 : STA.b $20
    SEP #$20
    LDA.b #$02 : STA.l Manta_RideState
    JSL Manta_WriteGroundBlock|$800000
    BRL .store_prev

  .chk_pad
  .open_sky_fall
  ; Open sky (bank $73): before combat he is set down on the Mother's back; in
  ; combat the native pit fall takes him, unless his carrier was just finished
  ; under him: then the survivor flies in and catches him.
  SEP #$20
  JSL Manta_OpenSky_Long|$800000

  .store_prev
  REP #$20
  LDA.l Manta_X+0 : STA.l Manta_MotherPrevX
  LDA.l Manta_Y+0 : STA.l Manta_MotherPrevY
  LDA.l Manta_X+2 : STA.l Manta_GalePrevX
  LDA.l Manta_Y+2 : STA.l Manta_GalePrevY
  SEP #$20
  RTS
}

; =========================================================
; Unified Hardware Option A1 OAM Renderer (Sprite_D8Boss_Draw)
; =========================================================

Sprite_D8Boss_Draw:
{
  PHX : PHY
  JSL Sprite_PrepOamCoord
  STZ.b $0D
  LDA.w SprAction, X : CMP.b #!MACT_Combat : BNE + : BRL .draw_combat : +
  LDY.b #(!Manta_OamSlots-1)*4+1
  LDA.b #$F0
  .clr_oam
    STA.b ($90), Y
    DEY : DEY : DEY : DEY
    BPL .clr_oam

  LDA.w SprAction, X
  CMP.b #!MACT_IntroSeal : BEQ .draw_intro_seal
  CMP.b #!MACT_Blowout   : BEQ .draw_intro_seal
  CMP.b #!MACT_Sanctuary : BEQ .draw_sanctuary
  CMP.b #!MACT_Explode   : BEQ .draw_sanctuary
  CMP.b #!MACT_Hold      : BEQ .draw_sanctuary
  BRL .draw_combat

  .draw_intro_seal
    JSR Manta_DrawBothMantas
    JSR Manta_DrawCloudPad
    JSR Manta_DrawActivePuffs
    .done_tramp
    PLY : PLX
    RTS

  .draw_sanctuary
    ; Emit Region-A (prio 2) Mother finale cascading explosions BEFORE allocating
    ; Region B ($01D0+, 12 entries) for the Sanctuary Cloud under Link's boots.
    JSL D8Fx_DrawFinaleBursts_Long|$800000
    LDA.b #$30 : JSL $0DBA84            ; SpriteDraw_AllocateOAMFromRegionB
    STZ.b $0D
    JSR Manta_DrawSanctuaryUnderLink
    PLY : PLX
    RTS

  .draw_combat
    ; Everything draws into the boss's one region-A block (32 slots, first
    ; come, lower slot = in front; past 32 is dropped). Region C stays free
    ; for Link's items (Gust Jar, Portal Rod, masks, Col21 items use it).
    ; Pieces off screen are clipped before they take a slot (Manta_EmitOamSized).
    ; Order: hazards and their tells in front (minis, storm strike, orb
    ; charge, dive row), then ground, orbs, armor puffs, then cosmetic pieces
    ; (drafts, reflected-orb trails, sword clink spark), so only cosmetics can
    ; fall past slot 32. Worst case per phase (the carrier Link stands on is
    ; drawn in region B instead and frees its slots here):
    ; (Cast per stage: Manta_MayCharge_Long in d8_boss_bank73.asm, the other gates in d8_boss_ground.asm.)
    ;   calm, Mother here:  glint 1, charge 1, dive row 3, Gale 10, eye 1, pad 6, orbs 3, puffs 6 = 31 (+1 cosmetic)
    ;     (her charge and the Gale's dive never overlap; a staggered or belly-up Gale: core 1, no dive)
    ;   Mother away:        glint 1, mini 3, charge or dive row 3, Gale 10, core 1, pad 6, orbs 3, puffs 3 = 30
    ;   storm, Gale down:   glint 1, minis 6, strike line 6, charge 1, eye 1, pad 6, orbs 3, puffs 3 = 27 (+cosmetic 4)
    ;   storm, Mother down: glint 1, strike 6, charge or dive row 3, Gale 10, pad 6, orbs 3, puffs 3 = 32
    ;     (strike and dive never overlap: the strike needs Link on the Gale, the dive needs him off it;
    ;     while the Gale casts or a held light aims at her she is belly-up: core 1, no charge or dive = 30)
    ;   glint = Mirror Shield cue (Manta_DrawShieldCue), only while the light is live or held.
    ; No pre-clear here: slots left after the draw are hidden at the end.
    JSR Manta_DrawMinisAndCharge
    JSL Manta_DrawBolt_Long|$800000
    JSL Manta_DrawHazardCues_Long|$800000
    JSL D8Fx_DrawTargetSignifiers_Long|$800000
    JSL D8Fx_DrawCombatFx_Long|$800000
    JSR Manta_BehindId : CMP.b #$01 : BEQ + : LDA.b #$00 : JSR Manta_DrawOneManta : +
    JSR Manta_BehindId : CMP.b #$02 : BEQ + : LDA.b #$01 : JSR Manta_DrawOneManta : +
    JSR Manta_BehindId : CMP.b #$03 : BEQ + : JSR Manta_DrawCloudPad : +
    JSR Manta_DrawActiveOrbs
    JSR Manta_DrawActivePuffs
    JSR Manta_DrawActiveDrafts
    JSL Manta_DrawCosmetic_Long|$800000
    LDA.b $0D : CMP.b #!Manta_OamSlots : BCS .full
      ASL #2 : INC A : TAY
      LDA.b #$F0
      .hide
        STA.b ($90), Y
        INY #4
        CPY.b #!Manta_OamSlots*4 : BCC .hide
    .full
    JSR Manta_DrawCarrierBehindLink
    PLY : PLX
    RTS
}

; Draws the Manta_BehindId part into region B (after Link's OAM, as the
; Sanctuary cloud): eye 1, Gale 10 (+ its core while staggered), pad 6 of its 12 slots.
Manta_DrawCarrierBehindLink:
{
  JSR Manta_BehindId : BNE .carrier
    LDA.b #12 : JMP Manta_DrawPuffsBehindLink ; region B: 12 slots
  .carrier
  PHA                                  ; carrier id
  TAY : LDA.w .bytes-1, Y : PHA
  JSL $0DBA84|$800000                  ; SpriteDraw_AllocateOAMFromRegionB
  STZ.b $0D
  PLA : LSR #2 : EOR.b #$FF : SEC : ADC.b #12 ; slots left for puffs over Link
  PLY
  PHA
  TYA : DEC A : BEQ .eye
  DEC A : BEQ .gale
    JSR Manta_DrawCloudPad : BRA .puffs
  .gale
    LDA.b #$01 : JSR Manta_DrawOneManta : BRA .puffs
  .eye
    LDA.b #$00 : JSR Manta_DrawOneManta
  .puffs
  PLA
  JMP Manta_DrawPuffsBehindLink
  .bytes : db $04, $2C, $18                ; eye 1, Gale 10 + core 1, pad 6
}

Manta_DrawBothMantas:
{
  LDA.b #$00 : JSR Manta_DrawOneManta
  LDA.b #$01 : JSR Manta_DrawOneManta
  RTS
}

Manta_DrawOneManta:
{
  PHX
  TAX
  LDA.l Manta_State, X : CMP.b #!MState_Dead : BNE +
    CPX.b #$01 : BNE .ret_dead
    LDA.l D8Fx_GaleDeathTmr : CMP.b #25 : BCS +
    .ret_dead
    PLX : RTS
  +
  CPX.b #$00 : BNE .draw_oam_gale
    ; Mother Manta 0 body is rendered natively on BG2: emit its Dorsal Weakpoint Eye / Stun Core!
    PLX
    JMP Manta_DrawMotherDorsalEye

  .draw_oam_gale
  JSR Manta_PickPoseTile               ; A = !MPose_* id
  STA.b $0A
  JSL Manta_GaleProps_Long|$800000 : BCS + : PLX : RTS : + ; hit / stagger-end blink
  STA.b $0B

  TXA : ASL A : TAX
  REP #$20
  LDA.l Manta_X, X : SEC : SBC.b $E2 : STA.b $00
  LDA.l Manta_Y, X : SEC : SBC.b $E8 : STA.b $02
  SEP #$20
  JSL Manta_GaleCore_Long|$800000      ; staggered: weak-point core in front

  LDX.b $0A
  LDA.w Manta_PoseFirst, X : STA.b $0E
  CLC : ADC.w Manta_PoseCount, X : STA.b $0F
  LDX.b $0E
  .piece
    REP #$20
    LDA.w Manta_PieceDX, X : AND.w #$00FF : CMP.w #$0080 : BCC + : ORA.w #$FF00 : +
    CLC : ADC.b $00 : STA.b $04
    LDA.w Manta_PieceDY, X : AND.w #$00FF : CMP.w #$0080 : BCC + : ORA.w #$FF00 : +
    BIT.b $0A : BPL +                  ; props V-flip (belly-up Gale): DY -> -DY-16
      EOR.w #$FFFF : SEC : SBC.w #$000F
    +
    CLC : ADC.b $02 : STA.b $06
    SEP #$20
    LDA.w Manta_PieceChr, X : STA.b $08
    LDA.b $0B : EOR.w Manta_PieceFlip, X : STA.b $0C
    JSR Manta_EmitOam16
    INX : CPX.b $0F : BCC .piece
  PLX
  RTS
}

; Draws Solar Mother Manta 0's Dorsal Weakpoint Eye over the BG2 body, only while she is
; staggered, hurt or flashing (the idle golden dome stays clean). OBJ priority 2: priority 1
; would sit behind the BG2 body's priority-0 tiles in Mode 1.
Manta_DrawMotherDorsalEye:
{
  LDA.l Manta_HP+0 : BEQ .done
  LDA.l Manta_State+0 : CMP.b #!MState_Staggered : BNE .not_stag
    LDA.b $1A : AND.b #$04 : BEQ + : LDA.b #!MTile_StrikeFlash : BRA .use_t : +
    LDA.b #!MTile_OrbRefl : BRA .use_t
  .not_stag
  CMP.b #!MState_Hurt : BNE .not_hurt
    LDA.b #!MTile_Blast : BRA .use_t
  .not_hurt
  LDA.l Manta_Flash+0 : BEQ .chk_cast
    LDA.b $1A : AND.b #$02 : BEQ + : LDA.b #!MTile_Blast : BRA .use_t : +
    LDA.b #!MTile_OrbA : BRA .use_t
  .chk_cast
  LDA.b #$00 : JSL Manta_CasterGlow_Long|$800000 : BCC .done
    LDA.b $1A : AND.b #$04 : BEQ + : LDA.b #!MTile_StrikeFlash : BRA .use_t : +
    LDA.b #!MTile_OrbRefl
  .use_t
  STA.b $08
  JSL Manta_EyeProps_Long|$800000 : BCC .done ; stagger pulse, blink before she recovers
  STA.b $0C
  REP #$20
  LDA.l Manta_X+0 : SEC : SBC.b $E2 : SEC : SBC.w #$0008 : STA.b $04
  LDA.l Manta_Y+0 : SEC : SBC.b $E8 : SEC : SBC.w #$0008 : STA.b $06
  SEP #$20
  JSR Manta_EmitOam16
  .done
  RTS
}

; Draws the West open-sky Buoyant Cloud-Puff spring pad (48x32 full closed-outline SP-3 cumulus island)
; Uses OBJ priority 2 ($27/$67, matching Gale) so Region-A fallback never punches a priority-1 OAM hole through Link.
Manta_DrawCloudPad:
{
  JSL Manta_PadVisible_Long|$800000 : BCS + : RTS : +
  REP #$20
  LDA.l Manta_CloudPadX : SEC : SBC.b $E2 : SEC : SBC.w #24 : STA.b $04
  LDA.l Manta_CloudPadY : SEC : SBC.b $E8 : SEC : SBC.w #12 : STA.b $06
  SEP #$20
  LDA.b #!MTile_SancTL : STA.b $08 : LDA.b #$27 : STA.b $0C : JSR Manta_EmitOam16
  REP #$20 : LDA.b $04 : CLC : ADC.w #16 : STA.b $04 : SEP #$20
  LDA.b #!MTile_SancTC : STA.b $08 : LDA.b #$27 : STA.b $0C : JSR Manta_EmitOam16
  REP #$20 : LDA.b $04 : CLC : ADC.w #16 : STA.b $04 : SEP #$20
  LDA.b #!MTile_SancTL : STA.b $08 : LDA.b #$67 : STA.b $0C : JSR Manta_EmitOam16

  REP #$20
  LDA.b $04 : SEC : SBC.w #32 : STA.b $04
  LDA.b $06 : CLC : ADC.w #16 : STA.b $06
  SEP #$20
  LDA.b #!MTile_SancBL : STA.b $08 : LDA.b #$27 : STA.b $0C : JSR Manta_EmitOam16
  REP #$20 : LDA.b $04 : CLC : ADC.w #16 : STA.b $04 : SEP #$20
  LDA.b #!MTile_SancBC : STA.b $08 : LDA.b #$27 : STA.b $0C : JSR Manta_EmitOam16
  REP #$20 : LDA.b $04 : CLC : ADC.w #16 : STA.b $04 : SEP #$20
  LDA.b #!MTile_SancBL : STA.b $08 : LDA.b #$67 : STA.b $0C : JSR Manta_EmitOam16
  RTS
}

; Entry: X = manta index. Out: A = !MPose_* id.
Manta_PickPoseTile:
{
  JSL Manta_GaleFlipPose_Long|$800000 : BCC + : RTS : + ; Gale rolling / belly-up
  LDA.l Manta_State, X
  CMP.b #!MState_Staggered : BNE + : LDA.b #!MPose_Under  : RTS : +
  CMP.b #!MState_Hurt      : BNE + : LDA.b #!MPose_Spread : RTS : +
  ; Bank (on her side, narrow footing) only for a real attack: the charge
  ; before an orb and the dive pass.
  CMP.b #!MState_Charge    : BNE + : LDA.b #!MPose_Bank   : RTS : +
  CMP.b #!MState_Dive      : BNE + : LDA.b #!MPose_Bank   : RTS : +
  LDA.l Manta_PuffMask, X : BEQ .unarmored_flap
    LDA.b $1A : AND.b #$30 : BEQ .use_armor
  .unarmored_flap
  ; Wing beat: hover <-> spread every 8 orbit steps.
  LDA.l Manta_Angle, X : AND.b #$08 : BEQ .use_armor
  LDA.b #!MPose_Spread : RTS
  .use_armor
  LDA.b #!MPose_Hover : RTS
}

; Armor puffs draw at OBJ priority 1 (behind Link). One over Link waits for
; the region-B pass after his OAM (Manta_DrawPuffsBehindLink): drawn here in
; region A it would win the sprite-vs-sprite test over him and then lose to
; the Mother's BG2 tiles, so her deck showed through his body (scawful
; 2026-12-01: "little invisible sprite action over links head").
Manta_DrawActivePuffs:
  STZ.b $0B                            ; region A: puffs clear of Link
; $0B bit 7 set = region-B pass: only puffs over Link, at most $0A of them.
Manta_DrawPuffsPass:
{
  PHX : PHY
  LDY.b #$00
  .loop
    TYA : CMP.b #$03 : BCC .m0
      LDA.b #$01 : STA.b $0E
      TYA : SEC : SBC.b #$03 : BRA .chk
    .m0
      LDA.b #$00 : STA.b $0E
      TYA
    .chk
    TAX
    LDA.w Manta_BitMask, X : STA.b $0F
    LDX.b $0E
    LDA.l Manta_PuffMask, X : AND.b $0F : BNE + : BRL .next : +
    LDA.l Manta_State, X : CMP.b #!MState_Dead : BNE + : BRL .next : +

    ; Render all 6 armor puffs as clean prio-2 cumulus ($27/$67/$2D) with 8f breathing pulse,
    ; 8/32f gold/cyan glint sweep, and crisp 2/2 Gust-Jar pull flicker (SP-4 untouched).
    TYX
    LDA.l Manta_PuffMode, X : CMP.b #$01 : BNE .not_pulled
      LDA.b #!MTile_PuffPull : STA.b $08
      LDA.b $1A : AND.b #$02 : BEQ + : LDA.b #!MProp_Solar : BRA .prop_ok : +
      LDA.b #!MProp_Strike : BRA .prop_ok
    .not_pulled
    LDA.b $1A : AND.b #$08 : BEQ + : LDA.b #!MTile_PuffB : BRA ++ : + : LDA.b #!MTile_PuffA : ++
    STA.b $08
    TYA : ASL #2 : CLC : ADC.b $1A : AND.b #$1F
    CMP.b #$04 : BCS + : LDA.b #!MProp_Solar : BRA .prop_ok : +
    CMP.b #$08 : BCS + : LDA.b #!MProp_Strike|$40 : BRA .prop_ok : +
    LDA.b #!MProp_Gale
    .prop_ok
    STA.b $0C

    TYA : ASL A : TAX
    JSR Manta_PuffNearLink
    LDA.b #$00 : ROR A                 ; $80 = over Link
    EOR.b $0B : BMI .next              ; the other pass draws it
    BIT.b $0B : BPL +
      LDA.b $0D : CMP.b $0A : BCS .next ; region B used up: hidden behind him
    +
    REP #$20
    LDA.l Manta_PuffX, X : SEC : SBC.w #8 : SEC : SBC.b $E2 : STA.b $04
    LDA.l Manta_PuffY, X : SEC : SBC.w #8 : SEC : SBC.b $E8 : STA.b $06
    SEP #$20
    PHY : JSR Manta_EmitOam16 : PLY
    .next
    INY : CPY.b #$06 : BCS + : BRL .loop : +
  PLY : PLX
  RTS
}

; X = puff index * 2. Carry set = the puff's 16x16 box overlaps Link's body,
; sword/shield reach, or airborne Roc's Cape height ($24 <= 24). M=8 in/out; A changed, X/Y kept.
Manta_PuffNearLink:
{
  REP #$20
  LDA.l Manta_PuffX, X : SEC : SBC.b $22 : SEC : SBC.w #$0008 ; puff centre - his centre
  CLC : ADC.w #28 : CMP.w #56 : BCS .no
  LDA.l Manta_PuffY, X : SEC : SBC.b $20 : SEC : SBC.w #$000C
  CLC : ADC.w #40 : CMP.w #80 : BCS .no
  SEP #$20 : SEC : RTS
  .no
  SEP #$20 : CLC : RTS
}

; A = region-B slots left after the carrier. Draws the armor puffs over Link
; there (after his OAM, so he stays in front) and hides the slots it took but
; did not fill. M=8 X=8.
Manta_DrawPuffsBehindLink:
{
  STA.b $0A : BEQ .out
  ASL #2
  JSL $0DBA84|$800000                  ; SpriteDraw_AllocateOAMFromRegionB
  STZ.b $0D
  LDA.b #$80 : STA.b $0B
  JSR Manta_DrawPuffsPass
  LDA.b $0D : CMP.b $0A : BCS .out
  ASL #2 : INC A : TAY
  LDA.b $0A : ASL #2 : STA.b $00
  LDA.b #$F0
  .hide
    STA.b ($90), Y
    INY #4
    CPY.b $00 : BCC .hide
  .out
  RTS
}

Manta_DrawActiveOrbs:
{
  PHX : PHY
  LDY.b #$00
  .loop
    TYX
    LDA.l Manta_OrbState, X : BEQ .next
    CMP.b #$02 : BCS .refl
      LDA.l Manta_OrbOwner, X : BNE +
        LDA.b #!MTile_OrbSolar : STA.b $08 : LDA.b #!MProp_Solar : BRA .prop_ok
      +
      LDA.b #!MTile_OrbGale : STA.b $08 : LDA.b #!MProp_Gale : BRA .prop_ok
    .refl
      BEQ +
        ; Fired Mirror light: the white star, V-flipping 2/2.
        LDA.b #!MTile_StrikeFlash : STA.b $08
        LDA.b $1A : AND.b #$02 : ASL #6 : ORA.b #!MProp_Strike : BRA .prop_ok
      +
      LDA.b #!MTile_OrbRefl : STA.b $08
      LDA.b #!MProp_Draft
    .prop_ok
    STA.b $0C
    TYA : ASL A : TAX
    REP #$20
    LDA.l Manta_OrbX, X : SEC : SBC.w #8 : SEC : SBC.b $E2 : STA.b $04
    LDA.l Manta_OrbY, X : SEC : SBC.w #8 : SEC : SBC.b $E8 : STA.b $06
    SEP #$20
    PHY : JSR Manta_EmitOam16 : PLY
    .next
    INY : CPY.b #$03 : BCC .loop
  PLY : PLX
  RTS
}

Manta_DrawActiveDrafts:
{
  PHX : PHY
  LDY.b #$00
  .loop
    TYX
    LDA.l Manta_DraftTmr, X : BEQ .next
    LDA.b #!MTile_WingDraft : STA.b $08
    LDA.b #!MProp_Draft
    BIT.b $1A ; preserve spin parity below
    PHA
    LDA.b $1A : AND.b #$08 : BEQ + : PLA : ORA.b #$40 : BRA .p_ok : +
    PLA
    .p_ok
    STA.b $0C
    TYA : ASL A : TAX
    REP #$20
    LDA.l Manta_DraftX, X : SEC : SBC.w #8 : SEC : SBC.b $E2 : STA.b $04
    LDA.l Manta_DraftY, X : SEC : SBC.w #8 : SEC : SBC.b $E8 : STA.b $06
    SEP #$20
    PHY : JSR Manta_EmitOam16 : PLY
    .next
    INY : CPY.b #$02 : BCC .loop
  PLY : PLX
  RTS
}

Manta_DrawSanctuaryUnderLink:
{
  PHX
  REP #$20
  LDA.b $22 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $20 : SEC : SBC.b $E8 : STA.b $02
  SEP #$20
  LDX.b #$00
  .loop
    REP #$20
    LDA.w Manta_SancDX, X : AND.w #$00FF : CMP.w #$0080 : BCC + : ORA.w #$FF00 : +
    CLC : ADC.b $00 : STA.b $04
    LDA.w Manta_SancDY, X : AND.w #$00FF : CLC : ADC.b $02 : STA.b $06
    SEP #$20
    LDA.w Manta_SancChr, X : STA.b $08
    LDA.w Manta_SancProps, X : STA.b $0C
    JSR Manta_EmitOam16
    INX : CPX.b #$0C : BCC .loop
  PLX
  RTS
}

; Writes one 16x16 OAM sprite using $04,$05=screenX, $06,$07=screenY, $08=chr, $0C=props, $0D=slot.
; Increments $0D if slot < !Manta_OamSlots (32). Preserves X.
Manta_EmitOamSized_Long:
  JSR Manta_EmitOamSized
  RTL
Manta_EmitOam16:
  LDA.b #$02 : STA.b $09
; $09 = OAM size bit ($00 = 8x8, $02 = 16x16). Clobbers Y. (Falls through.)
Manta_EmitOamSized:
{
  LDA.b $0D : CMP.b #!Manta_OamSlots : BCC + : RTS : +
  REP #$20
  LDA.b $06 : CLC : ADC.w #$0010 : CMP.w #$0100 : BCS .clip
  LDA.b $04
  CMP.w #$0100 : BCC .x_pos
  CMP.w #$FFF1 : BCC .clip
    SEP #$20 : LDA.b $09 : INC A : BRA .x_ext
  .x_pos
    SEP #$20 : LDA.b $09
  .x_ext
  PHA
  LDY.b $0D
  STA.b ($92), Y
  TYA : ASL #2 : TAY
  LDA.b $04 : STA.b ($90), Y : INY
  LDA.b $06 : STA.b ($90), Y : INY
  LDA.b $08 : STA.b ($90), Y : INY
  LDA.b $0C : STA.b ($90), Y
  PLA
  INC.b $0D
  RTS
  .clip
  SEP #$20
  RTS
}

; Geometry, pose, orbit and deck tables live in d8_boss_tables.asm (core slot $2EB800).
