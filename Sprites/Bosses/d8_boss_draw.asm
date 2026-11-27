; =========================================================
; Twin Cloud Mantas Engine Helpers & OAM Renderer ($2E:$E040..$2E:$FFFF)
; Included from Sprites/Bosses/d8_boss.asm inside Bank $2E (DBR = $2E).
; Rules:
;   - All $7ED4xx / $7Exxxx / $7Fxxxx long ops use A + (, X) only (valid 65816).
;   - Zero STZ.l / LDY.l / CPX.l / addr.l, Y instructions.
;   - Bank $2E tables use .w (16-bit absolute, valid with both ,X and ,Y under DBR=$2E).
; =========================================================

!MTile_Glide      = $00
!MTile_FlapUp     = $04
!MTile_FlapDown   = $08
!MTile_Charge     = $0C
!MTile_Armored    = $40
!MTile_Staggered  = $44
!MTile_Hurt       = $48
!MTile_Swoop      = $4C

!MTile_PuffA      = $80
!MTile_PuffB      = $82
!MTile_PuffPull   = $84
!MTile_OrbA       = $86
!MTile_OrbRefl    = $88
!MTile_WingDraft  = $8A
!MTile_SancTL     = $8C
!MTile_SancTC     = $8E
!MTile_SancBL     = $A0
!MTile_SancBC     = $A2
!MTile_TailSpine  = $A4
!MTile_Debris     = $A6
!MTile_Blast      = $A8

!MProp_Solar      = $2D ; OAM pal 6 (SP-6) | NT1 | prio 2
!MProp_Gale       = $27 ; OAM pal 3 (SP-3) | NT1 | prio 2
!MProp_Flash      = $2B ; OAM pal 5 (SP-5) | NT1 | prio 2
!MProp_Draft      = $27 ; OAM pal 3 (SP-3) | NT1 | prio 2
!MProp_SancLeft   = $1D ; behind Link prio 1 | SP-6 NT1
!MProp_SancRight  = $5D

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
  LDA.b #$00 : STA.l Manta_RideState
  LDA.b #$01 : STA.l Manta_Bg2ScrollActive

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

  LDA.l Manta_OriginX : CLC : ADC.w #$002C : STA.l Manta_CloudPadX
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

  JSR Manta_UpdatePuffs
  JSR Manta_UpdateOrbs
  JSR Manta_UpdateWingDrafts
  JSR Manta_SyncOpenSkyFrame
  JSR Manta_UpdateRidePhysics
  JSR Manta_CheckSwordAndContact

  LDA.l Manta_HP+0 : ORA.l Manta_HP+1 : BNE .continue
    LDA.b #$30 : STA.l BossKit_Quake
    LDA.b #$01 : STA.l Manta_Sanctuary
    LDA.b #52 : STA.l Manta_BlowTimer
    LDA.b #$0C : STA.w $012E
    LDA.b #!MACT_Sanctuary : STA.w SprAction, X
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

  LDA.l Manta_Phase2 : BEQ + : LDA.b #$02 : BRA .add_ang : + : LDA.b #$01
  .add_ang
  CLC : ADC.l Manta_Angle, X : STA.l Manta_Angle, X

  LDA.l Manta_State, X
  BEQ .st_orbit
  CMP.b #!MState_Charge : BNE + : BRL .st_charge : +
  CMP.b #!MState_Staggered : BNE + : BRL .st_staggered : +
  CMP.b #!MState_Hurt : BNE + : BRL .st_hurt : +
  BRL .st_recover

  .st_orbit
    TXA : JSR Manta_UpdateOrbitPos
    LDA.l Manta_Angle, X : AND.b #$3F : BNE .no_draft
      TXA : JSR Manta_SpawnWingDraft
    .no_draft
    LDA.l Manta_Timer, X : BEQ .orbit_ready
      DEC : STA.l Manta_Timer, X
      PLX : RTS
    .orbit_ready
    LDA.l Manta_PuffMask, X : BEQ .to_charge
    LDA.l Manta_Phase2 : BNE .to_charge
    LDA.b $1A : AND.b #$01 : BNE .to_charge
      LDA.b #60 : STA.l Manta_Timer, X
      PLX : RTS
    .to_charge
    LDA.b #!MState_Charge : STA.l Manta_State, X
    LDA.l Manta_Phase2 : BEQ + : LDA.b #22 : BRA .set_chg : + : LDA.b #32
    .set_chg
    STA.l Manta_Timer, X
    PLX : RTS

  .st_charge
    LDA.l Manta_Timer, X : BEQ .fire_orb
      DEC : STA.l Manta_Timer, X
      PLX : RTS
    .fire_orb
    TXA : JSR Manta_SpawnOrbAtLink
    LDA.b #!MState_Orbit : STA.l Manta_State, X
    LDA.l Manta_Phase2 : BEQ + : LDA.b #45 : BRA .set_cd : + : LDA.b #75
    .set_cd
    STA.l Manta_Timer, X
    PLX : RTS

  .st_staggered
    TXA : JSR Manta_ApproachDeckAnchor
    LDA.l Manta_Timer, X : BEQ .recover_now
      DEC : STA.l Manta_Timer, X
      PLX : RTS
    .recover_now
    LDA.b #!MState_Recover : STA.l Manta_State, X
    LDA.b #30 : STA.l Manta_Timer, X
    TXA : JSR Manta_SpawnWingDraft
    LDA.l Manta_Phase2 : BEQ + : LDA.b #$07 : BRA .set_pm : + : LDA.b #$03
    .set_pm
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
    LDA.b #50 : STA.l Manta_Timer, X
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
      SEP #$20
      LDX.b $06
      LDA.l Manta_PuffMask, X : EOR.b $07 : STA.l Manta_PuffMask, X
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
  PHX : PHY
  LDY.b #$00 ; Y = orb index 0..2
  .loop
    TYX
    LDA.l Manta_OrbState, X : BNE + : BRL .next : +
    STA.b $07 ; 1=enemy, 2=reflected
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
      ; Check overlap with Link (|dx|<=14, |dy|<=14), X = orb*2
      REP #$20
      LDA.l Manta_OrbX, X : SEC : SBC.b $22 : SEC : SBC.w #$0008
      BPL + : EOR.w #$FFFF : INC A : + : CMP.w #15 : BCS .no_link_hit
      LDA.l Manta_OrbY, X : SEC : SBC.b $20 : SEC : SBC.w #$000C
      BPL + : EOR.w #$FFFF : INC A : + : CMP.w #15 : BCS .no_link_hit
      SEP #$20

      ; Entry X = orb*2
      JSR Manta_CanMirrorReflect : BCC .hurt_link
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
      SEP #$20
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

; Entry: X = orb*2. Out: Carry set if Mirror Shield ($7EF35A == 3) faces orb! Preserves Y.
Manta_CanMirrorReflect:
{
  LDA.l $7EF35A : CMP.b #$03 : BNE .no
  LDA.b $3C : ORA.b $4B : ORA.b $4D : BNE .no
  LDA.w !Manta_GustState : BNE .no
  LDA.b $2F : AND.b #$06
  BEQ .face_up
  CMP.b #$02 : BEQ .face_down
  CMP.b #$04 : BEQ .face_left
    REP #$20 : LDA.b $22 : CLC : ADC.w #$0004 : CMP.l Manta_OrbX, X : SEP #$20
    BCC .yes : BEQ .yes : BRA .no
  .face_left
    REP #$20 : LDA.l Manta_OrbX, X : SEC : SBC.b $22 : CMP.w #12 : SEP #$20
    BCC .yes : BRA .no
  .face_up
    REP #$20 : LDA.l Manta_OrbY, X : SEC : SBC.b $20 : CMP.w #16 : SEP #$20
    BCC .yes : BRA .no
  .face_down
    REP #$20 : LDA.b $20 : CLC : ADC.w #$0006 : CMP.l Manta_OrbY, X : SEP #$20
    BCC .yes : BEQ .yes
  .no
  CLC : RTS
  .yes
  SEC : RTS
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
    TYA : ASL A : TAX
    REP #$20
    LDA.b $00 : SEC : SBC.l Manta_X, X : BPL + : EOR.w #$FFFF : INC A : +
    CMP.w #28 : BCS .miss_m
    LDA.b $02 : SEC : SBC.l Manta_Y, X : BPL + : EOR.w #$FFFF : INC A : +
    CMP.w #22 : BCS .miss_m
    SEP #$20

    LDX.b $08
    LDA.b #$00 : STA.l Manta_OrbState, X
    TYX ; X = hit manta 0/1

    LDA.l Manta_PuffMask, X : BEQ .stagger
      DEC : AND.l Manta_PuffMask, X : STA.l Manta_PuffMask, X
      LDA.b #$05 : STA.w $012E
      PLY : PLX : RTS
    .stagger
    JSR Manta_SelectDeckForStagger
    LDA.b #!MState_Staggered : STA.l Manta_State, X
    LDA.b #200 : STA.l Manta_Timer, X
    LDA.b #$00 : STA.l Manta_StunHits, X
    LDA.b #18 : STA.l Manta_Flash, X
    LDA.b #$10 : STA.l BossKit_Quake
    LDA.b #$21 : STA.w $012E
    PLY : PLX : RTS

    .miss_m
    SEP #$20
    .next_m
    INY : CPY.b #$02 : BCS + : BRL .chk_m : +
  PLY : PLX
  RTS
}

Manta_HurtLinkOrb:
{
  PHX
  LDX.w $0FA0
  LDA.b #$04 : STA.w SprBump, X
  JSL Sprite_AttemptDamageToPlayerPlusRecoil
  PLX
  RTS
}

; ---------------------------------------------------------
; (c) Manta Wing-Draft Eddies + Roc's Cape Updraft Boost + Sword Punishes
; ---------------------------------------------------------

Manta_SpawnWingDraft:
{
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
        JSL RocsCape_ApplyUpdraftBoost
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
    CMP.b #!MState_Staggered : BEQ + : BRL .next_sw : +
    LDA.l Manta_Flash, X : BEQ + : BRL .next_sw : +
    TYA : ASL A : TAX
    REP #$20
    LDA.b $00 : SEC : SBC.l Manta_X, X : BPL + : EOR.w #$FFFF : INC A : +
    CMP.w #34 : BCS .miss_sw
    LDA.b $02 : SEC : SBC.l Manta_Y, X : BPL + : EOR.w #$FFFF : INC A : +
    CMP.w #26 : BCS .miss_sw
    SEP #$20

    TYX
    LDA.b #22 : STA.l Manta_Flash, X
    LDA.l Manta_StunHits, X : INC : STA.l Manta_StunHits, X
    LDA.l Manta_HP, X : DEC : STA.l Manta_HP, X
    BEQ .kill_this_manta
      LDA.b #$21 : STA.w $012E
      LDA.b #!MState_Hurt : STA.l Manta_State, X
      LDA.b #18 : STA.l Manta_Timer, X
      BRA .next_sw
    .kill_this_manta
      LDA.b #!MState_Dead : STA.l Manta_State, X
      LDA.b #$00 : STA.l Manta_PuffMask, X
      LDA.b #$20 : STA.l BossKit_Quake
      LDA.b #$0C : STA.w $012E
      LDA.b #$01 : STA.l Manta_Phase2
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
  JSR Manta_SyncOpenSkyFrame
  LDA.l Manta_BlowTimer : BEQ .to_explode
    DEC : STA.l Manta_BlowTimer
    RTS
  .to_explode
  LDA.b #!MACT_Explode : STA.w SprAction, X
  RTS
}

; =========================================================
; Unified Hardware Option A1 Sync & Ride Physics
; =========================================================

Manta_SyncOpenSkyFrame:
{
  REP #$20
  LDA.l Manta_OriginX : STA.b $E2
  LDA.l Manta_OriginY : STA.b $E8

  LDA.l Manta_SkyScrollX : INC A : STA.l Manta_SkyScrollX
  LDA.b $1A : AND.w #$0001 : BNE +
    LDA.l Manta_SkyScrollY : INC A : STA.l Manta_SkyScrollY
  +

  ; Buoyant Cloud-Puff Pad gently floats on West open sky ($002C,$00A4)
  LDA.b $1A : AND.w #$003F : TAY
  LDA.w Manta_PuffOrbitY, Y : AND.w #$00FF : CMP.w #$0080 : BCC + : ORA.w #$FF00 : +
  CMP.w #$8000 : ROR A
  STA.b $00
  CLC : ADC.l Manta_OriginX : CLC : ADC.w #$002C : STA.l Manta_CloudPadX
  LDA.b $00
  CLC : ADC.l Manta_OriginY : CLC : ADC.w #$00A4 : STA.l Manta_CloudPadY

  LDA.l Manta_Sanctuary : AND.w #$00FF : BNE .hide_mother
  LDA.l Manta_HP+0 : AND.w #$00FF : BEQ .hide_mother
    LDA.l Manta_X+0 : SEC : SBC.l Manta_OriginX : STA.b $00
    LDA.w #$0100 : SEC : SBC.b $00 : STA.l Manta_Bg2Hofs
    LDA.l Manta_Y+0 : SEC : SBC.l Manta_OriginY : STA.b $02
    LDA.w #$0100 : SEC : SBC.b $02 : STA.l Manta_Bg2Vofs
    BRA .commit_scroll
  .hide_mother
  LDA.w #$0000 : STA.l Manta_Bg2Hofs
  LDA.w #$0180 : STA.l Manta_Bg2Vofs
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
  LDA.b $10 : CMP.b #$07 : BNE .exit_sync
  LDA.b $11 : BNE .exit_sync

  ; Clear Map A/B once after Module07_07_11_CacheRoomAndSetMusic rebuilds $7F2000 from $01E9
  LDA.l $7F240F : BEQ .col_clean
    PHX
    REP #$30
    LDX.w #$0FFE
    LDA.w #$0000
    .clr_sky_col
      STA.l $7F2000, X
      STA.l $7F3000, X
      DEX #2
      BPL .clr_sky_col
    SEP #$30
    PLX
    STZ.b $59 : STZ.b $5A : STZ.b $5B : STZ.b $5E
    LDA.b $5D : CMP.b #$01 : BNE .col_clean
      STZ.b $5D
  .col_clean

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
  LDA.b #$00 : STA.l Manta_RideState
  LDA.b $5B : BEQ + : BRL .store_prev : +
  LDA.b $24 : BMI + : CMP.b #$06 : BCC + : BRL .store_prev : +

  ; Compute Link center ($00 = X+8, $02 = Y+12)
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : STA.b $00
  LDA.b $20 : CLC : ADC.w #$000C : STA.b $02

  ; 1. Mother Manta 0 ride check (|dx| <= 48, |dy| <= 26 vs Manta_MotherPrev)
  LDA.l Manta_HP+0 : AND.w #$00FF : BEQ .chk_gale
  LDA.b $00 : SEC : SBC.l Manta_MotherPrevX : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #49 : BCS .chk_gale
  LDA.b $02 : SEC : SBC.l Manta_MotherPrevY : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #27 : BCS .chk_gale
    LDA.l Manta_X+0 : SEC : SBC.l Manta_MotherPrevX
    CLC : ADC.b $22 : STA.b $22
    LDA.l Manta_Y+0 : SEC : SBC.l Manta_MotherPrevY
    CLC : ADC.b $20 : STA.b $20
    SEP #$20
    LDA.b #$01 : STA.l Manta_RideState
    BRL .store_prev

  .chk_gale
  ; 2. Gale Azure Manta 1 ride check (|dx| <= 30, |dy| <= 18 vs Manta_GalePrev)
  LDA.l Manta_HP+1 : AND.w #$00FF : BEQ .chk_pad
  LDA.b $00 : SEC : SBC.l Manta_GalePrevX : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #31 : BCS .chk_pad
  LDA.b $02 : SEC : SBC.l Manta_GalePrevY : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #19 : BCS .chk_pad
    LDA.l Manta_X+2 : SEC : SBC.l Manta_GalePrevX
    CLC : ADC.b $22 : STA.b $22
    LDA.l Manta_Y+2 : SEC : SBC.l Manta_GalePrevY
    CLC : ADC.b $20 : STA.b $20
    SEP #$20
    LDA.b #$02 : STA.l Manta_RideState
    BRL .store_prev

  .chk_pad
  ; 3. Buoyant Cloud-Puff Spring Pad (|dx| <= 22, |dy| <= 18) -> launch updraft!
  LDA.b $00 : SEC : SBC.l Manta_CloudPadX : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #23 : BCS .open_sky_fall
  LDA.b $02 : SEC : SBC.l Manta_CloudPadY : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #19 : BCS .open_sky_fall
    SEP #$20
    LDA.b #$03 : STA.l Manta_RideState
    LDA.b #$0C : STA.b $24
    LDA.l Elev_Flags : ORA.b #$01 : STA.l Elev_Flags ; !ElevFlag_UpdraftBoost
    LDA.b #$21 : STA.w $012F
    BRL .store_prev

  .open_sky_fall
  SEP #$20
  LDA.w SprAction, X : CMP.b #!MACT_Combat : BEQ + : BRL .store_prev : +
  LDA.b $24 : BEQ .do_open_sky_fall
  CMP.b #$FF : BEQ .do_open_sky_fall
    BRL .store_prev
  .do_open_sky_fall
    ; Wind-parachute rescue: half-heart penalty if HP > 4 and not invulnerable, buoy back onto living Manta!
    LDA.w $031F : BNE .buoy_back
      LDA.l CurrentHealth : CMP.b #$05 : BCC .no_hp_pen
        SEC : SBC.b #$04 : STA.l CurrentHealth
      .no_hp_pen
      LDA.b #$3C : STA.w $031F
      LDA.b #$26 : STA.w $012E
    .buoy_back
    LDA.l Manta_HP+0 : BEQ .buoy_gale
      REP #$20
      LDA.l Manta_X+0 : SEC : SBC.w #$0008 : STA.b $22
      LDA.l Manta_Y+0 : SEC : SBC.w #$0010 : STA.b $20
      BRA .buoy_z
    .buoy_gale
    LDA.l Manta_HP+1 : BEQ .buoy_pad
      REP #$20
      LDA.l Manta_X+2 : SEC : SBC.w #$0008 : STA.b $22
      LDA.l Manta_Y+2 : SEC : SBC.w #$0010 : STA.b $20
      BRA .buoy_z
    .buoy_pad
    REP #$20
    LDA.l Manta_CloudPadX : SEC : SBC.w #$0008 : STA.b $22
    LDA.l Manta_CloudPadY : SEC : SBC.w #$000C : STA.b $20
    .buoy_z
    SEP #$20
    LDA.b #$18 : STA.b $24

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
  LDY.b #27*4+1
  LDA.b #$F0
  .clr_oam
    STA.b ($90), Y
    DEY : DEY : DEY : DEY
    BPL .clr_oam

  STZ.b $0D

  LDA.w SprAction, X
  CMP.b #!MACT_IntroSeal : BEQ .draw_intro_seal
  CMP.b #!MACT_Blowout   : BEQ .draw_intro_seal
  CMP.b #!MACT_Sanctuary : BEQ .draw_sanctuary
  CMP.b #!MACT_Explode   : BEQ .done_tramp
  BRL .draw_combat

  .draw_intro_seal
    JSR Manta_DrawBothMantas
    JSR Manta_DrawCloudPad
    JSR Manta_DrawActivePuffs
    .done_tramp
    PLY : PLX
    RTS

  .draw_sanctuary
    JSR Manta_DrawSanctuaryUnderLink
    PLY : PLX
    RTS

  .draw_combat
    JSR Manta_DrawBothMantas
    JSR Manta_DrawCloudPad
    JSR Manta_DrawActivePuffs
    JSR Manta_DrawActiveOrbs
    JSR Manta_DrawActiveDrafts
    PLY : PLX
    RTS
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
  LDA.l Manta_State, X : CMP.b #!MState_Dead : BNE + : PLX : RTS : +
  CPX.b #$00 : BNE .draw_oam_gale
    ; Mother Manta 0 body is rendered natively on BG2: emit its Dorsal Weakpoint Eye / Stun Core!
    PLX
    JMP Manta_DrawMotherDorsalEye

  .draw_oam_gale
  JSR Manta_PickPoseTile
  STA.b $0A
  LDA.b #!MProp_Gale
  PHA
  LDA.l Manta_Flash, X : BEQ .no_flash
    LDA.b $1A : AND.b #$02 : BEQ .no_flash
      PLA : LDA.b #!MProp_Flash : BRA .prop_ok
  .no_flash
  PLA
  .prop_ok
  STA.b $0B

  TXA : ASL A : TAX
  REP #$20
  LDA.l Manta_X, X : SEC : SBC.b $E2 : STA.b $00
  LDA.l Manta_Y, X : SEC : SBC.b $E8 : STA.b $02
  SEP #$20

  LDX.b #$00
  .piece
    REP #$20
    LDA.w Manta_BodyDX, X : AND.w #$00FF : CMP.w #$0080 : BCC + : ORA.w #$FF00 : +
    CLC : ADC.b $00 : STA.b $04
    LDA.w Manta_BodyDY, X : AND.w #$00FF : CMP.w #$0080 : BCC + : ORA.w #$FF00 : +
    CLC : ADC.b $02 : STA.b $06
    SEP #$20
    LDA.b $0A : CLC : ADC.w Manta_BodyChrOff, X : STA.b $08
    LDA.b $0B : EOR.w Manta_BodyFlip, X : STA.b $0C
    JSR Manta_EmitOam16
    INX : CPX.b #$08 : BCC .piece
  PLX
  RTS
}

; Draws Solar Mother Manta 0's glowing Dorsal Weakpoint Eye / Stun indicator directly over BG2 body.
Manta_DrawMotherDorsalEye:
{
  LDA.l Manta_HP+0 : BEQ .done
  REP #$20
  LDA.l Manta_X+0 : SEC : SBC.b $E2 : SEC : SBC.w #$0008 : STA.b $04
  LDA.l Manta_Y+0 : SEC : SBC.b $E8 : SEC : SBC.w #$0008 : STA.b $06
  SEP #$20
  LDA.b #!MTile_OrbA
  PHA
  LDA.l Manta_State+0 : CMP.b #!MState_Staggered : BNE +
    PLA : LDA.b #!MTile_OrbRefl : BRA .eye_tile
  +
  CMP.b #!MState_Hurt : BNE +
    PLA : LDA.b #!MTile_Blast : BRA .eye_tile
  +
  PLA
  .eye_tile
  STA.b $08
  LDA.b #!MProp_Solar
  PHA
  LDA.l Manta_Flash+0 : BEQ +
    LDA.b $1A : AND.b #$02 : BEQ +
      PLA : LDA.b #!MProp_Flash : BRA .props_ready
  +
  PLA
  .props_ready
  AND.b #$CF : ORA.b #$10              ; prio 1 behind Link's boots while clearly visible on back
  STA.b $0C
  JSR Manta_EmitOam16
  .done
  RTS
}

; Draws the West open-sky Buoyant Cloud-Puff spring pad (48x32 full closed-outline SP-3 cumulus island)
Manta_DrawCloudPad:
{
  REP #$20
  LDA.l Manta_CloudPadX : SEC : SBC.b $E2 : SEC : SBC.w #24 : STA.b $04
  LDA.l Manta_CloudPadY : SEC : SBC.b $E8 : SEC : SBC.w #12 : STA.b $06
  SEP #$20
  LDA.b #!MTile_SancTL : STA.b $08 : LDA.b #$17 : STA.b $0C : JSR Manta_EmitOam16
  REP #$20 : LDA.b $04 : CLC : ADC.w #16 : STA.b $04 : SEP #$20
  LDA.b #!MTile_SancTC : STA.b $08 : LDA.b #$17 : STA.b $0C : JSR Manta_EmitOam16
  REP #$20 : LDA.b $04 : CLC : ADC.w #16 : STA.b $04 : SEP #$20
  LDA.b #!MTile_SancTL : STA.b $08 : LDA.b #$57 : STA.b $0C : JSR Manta_EmitOam16

  REP #$20
  LDA.b $04 : SEC : SBC.w #32 : STA.b $04
  LDA.b $06 : CLC : ADC.w #16 : STA.b $06
  SEP #$20
  LDA.b #!MTile_SancBL : STA.b $08 : LDA.b #$17 : STA.b $0C : JSR Manta_EmitOam16
  REP #$20 : LDA.b $04 : CLC : ADC.w #16 : STA.b $04 : SEP #$20
  LDA.b #!MTile_SancBC : STA.b $08 : LDA.b #$17 : STA.b $0C : JSR Manta_EmitOam16
  REP #$20 : LDA.b $04 : CLC : ADC.w #16 : STA.b $04 : SEP #$20
  LDA.b #!MTile_SancBL : STA.b $08 : LDA.b #$57 : STA.b $0C : JSR Manta_EmitOam16
  RTS
}

Manta_PickPoseTile:
{
  LDA.l Manta_State, X
  CMP.b #!MState_Staggered : BNE + : LDA.b #!MTile_Staggered : RTS : +
  CMP.b #!MState_Hurt      : BNE + : LDA.b #!MTile_Hurt      : RTS : +
  CMP.b #!MState_Charge    : BNE + : LDA.b #!MTile_Charge    : RTS : +
  CMP.b #!MState_Recover   : BNE + : LDA.b #!MTile_Swoop     : RTS : +
  LDA.l Manta_PuffMask, X : BEQ .unarmored_flap
    LDA.b $1A : AND.b #$30 : BEQ .use_armor
  .unarmored_flap
  LDA.l Manta_Angle, X : LSR #3 : AND.b #$03
  CMP.b #$01 : BEQ +
  CMP.b #$03 : BEQ ++
    LDA.b #!MTile_Glide : RTS
  + : LDA.b #!MTile_FlapUp : RTS
  ++ : LDA.b #!MTile_FlapDown : RTS
  .use_armor
  LDA.b #!MTile_Armored : RTS
}

Manta_DrawActivePuffs:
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
    LDA.l Manta_PuffMask, X : AND.b $0F : BEQ .next
    LDA.l Manta_State, X : CMP.b #!MState_Dead : BNE + : BRA .next : +

    ; Render all 6 armor puffs as clean white/sky-blue SP-3 cumulus behind Link ($17).
    LDA.b #$17 : STA.b $0C
    TYX
    LDA.l Manta_PuffMode, X : CMP.b #$01 : BNE .not_pulled
      LDA.b #!MTile_PuffPull : BRA .tile_ok
    .not_pulled
    LDA.b $1A : AND.b #$10 : BEQ + : LDA.b #!MTile_PuffB : BRA .tile_ok : +
    LDA.b #!MTile_PuffA
    .tile_ok
    STA.b $08

    TYA : ASL A : TAX
    REP #$20
    LDA.l Manta_PuffX, X : SEC : SBC.w #8 : SEC : SBC.b $E2 : STA.b $04
    LDA.l Manta_PuffY, X : SEC : SBC.w #8 : SEC : SBC.b $E8 : STA.b $06
    SEP #$20
    PHY : JSR Manta_EmitOam16 : PLY
    .next
    INY : CPY.b #$06 : BCC .loop
  PLY : PLX
  RTS
}

Manta_DrawActiveOrbs:
{
  PHX : PHY
  LDY.b #$00
  .loop
    TYX
    LDA.l Manta_OrbState, X : BEQ .next
    CMP.b #$02 : BEQ .refl
      LDA.b #!MTile_OrbA : STA.b $08
      LDA.l Manta_OrbOwner, X : BNE + : LDA.b #!MProp_Solar : BRA .prop_ok : +
      LDA.b #!MProp_Gale : BRA .prop_ok
    .refl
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

Manta_DrawCrackedFloor:
{
  PHX
  LDX.b #$00
  .loop
    REP #$20
    LDA.w .dx, X : AND.w #$00FF : CLC : ADC.l Manta_OriginX : SEC : SBC.b $E2 : STA.b $04
    LDA.w .dy, X : AND.w #$00FF : CLC : ADC.l Manta_OriginY : SEC : SBC.b $E8 : STA.b $06
    SEP #$20
    LDA.b #!MTile_Debris : STA.b $08
    LDA.b #!MProp_SancLeft : STA.b $0C
    JSR Manta_EmitOam16
    INX : CPX.b #$06 : BCC .loop
  PLX
  RTS
.dx: db $E0, $F0, $00, $E0, $F0, $00
.dy: db $F8, $F8, $F8, $08, $08, $08
}

Manta_DrawDebrisAndBlast:
{
  PHX : PHY
  LDA.l Manta_BlowTimer : CMP.b #20 : BCC .shards
    REP #$20
    LDA.l Manta_OriginX : CLC : ADC.w #$00F8 : SEC : SBC.b $E2 : STA.b $04
    LDA.l Manta_OriginY : CLC : ADC.w #$0100 : SEC : SBC.b $E8 : STA.b $06
    SEP #$20
    LDA.b #!MTile_Blast : STA.b $08
    LDA.b #!MProp_Gale : STA.b $0C
    JSR Manta_EmitOam16
  .shards
  LDY.b #$00
  .loop
    TYA : ASL A : TAX
    REP #$20
    LDA.l Manta_DebrisX, X : SEC : SBC.w #8 : SEC : SBC.b $E2 : STA.b $04
    LDA.l Manta_DebrisY, X : SEC : SBC.w #8 : SEC : SBC.b $E8 : STA.b $06
    SEP #$20
    LDA.b #!MTile_Debris : STA.b $08
    LDA.b #!MProp_Solar : STA.b $0C
    PHY : JSR Manta_EmitOam16 : PLY
    INY : CPY.b #$04 : BCC .loop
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
    INX : CPX.b #$08 : BCC .loop
  PLX
  RTS
}

; Writes one 16x16 OAM sprite using $04,$05=screenX, $06,$07=screenY, $08=chr, $0C=props, $0D=slot.
; Increments $0D if slot < 28. Preserves X.
Manta_EmitOam16:
{
  LDA.b $0D : CMP.b #28 : BCC + : RTS : +
  REP #$20
  LDA.b $06 : CLC : ADC.w #$0010 : CMP.w #$0100 : BCS .clip
  LDA.b $04
  CMP.w #$0100 : BCC .x_pos
  CMP.w #$FFF1 : BCC .clip
    LDA.w #$0003 : BRA .x_ext
  .x_pos
    LDA.w #$0002
  .x_ext
  SEP #$20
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

; =========================================================
; Precomputed Geometry, Orbit & Deck Tables (Bank $2E)

Manta_BodyDX:       db -32, -16,   0,  16, -32, -16,   0,  16
Manta_BodyDY:       db -16, -16, -16, -16,   0,   0,   0,   0
Manta_BodyChrOff:   db $00, $02, $02, $00, $20, $22, $22, $20
Manta_BodyFlip:     db $00, $00, $40, $40, $00, $00, $40, $40

Manta_SancDX:       db -24,  -8,   8,  24, -24,  -8,   8,  24
Manta_SancDY:       db   8,   8,   8,   8,  24,  24,  24,  24
Manta_SancChr:      db !MTile_SancTL, !MTile_SancTC, !MTile_SancTC, !MTile_SancTL
                    db !MTile_SancBL, !MTile_SancBC, !MTile_SancBC, !MTile_SancBL
Manta_SancProps:    db !MProp_SancLeft, !MProp_SancLeft, !MProp_SancRight, !MProp_SancRight
                    db !MProp_SancLeft, !MProp_SancLeft, !MProp_SancRight, !MProp_SancRight

Manta_DeckLocalX:   dw $0054, $0080, $00AC
Manta_DeckLocalY:   dw $008E, $005C, $008E

Manta_SwordOffX:    dw   0,   0, -18,  18
Manta_SwordOffY:    dw -18,  20,   0,   0

Manta_BitMask:      db $01, $02, $04
Manta_PuffPhaseOff: db   0,  85, 170,  42, 127, 212

Manta_OrbitDX:
  db   0,  10,  20,  30,  40,  49,  58,  66,  74,  80,  86,  92,  96,  99, 102, 103
  db 104, 103, 102,  99,  96,  92,  86,  80,  74,  66,  58,  49,  40,  30,  20,  10
  db   0, -10, -20, -30, -40, -49, -58, -66, -74, -80, -86, -92, -96, -99,-102,-103
  db -104,-103,-102, -99, -96, -92, -86, -80, -74, -66, -58, -49, -40, -30, -20, -10

Manta_OrbitDY:
  db  56,  56,  55,  54,  52,  49,  47,  43,  40,  36,  31,  26,  21,  16,  11,   5
  db   0,  -5, -11, -16, -21, -26, -31, -36, -40, -43, -47, -49, -52, -54, -55, -56
  db -56, -56, -55, -54, -52, -49, -47, -43, -40, -36, -31, -26, -21, -16, -11,  -5
  db   0,   5,  11,  16,  21,  26,  31,  36,  40,  43,  47,  49,  52,  54,  55,  56

Manta_PuffOrbitX:
  db   0,   3,   6,   9,  11,  14,  17,  19,  21,  23,  25,  26,  28,  29,  29,  30
  db  30,  30,  29,  29,  28,  26,  25,  23,  21,  19,  17,  14,  11,   9,   6,   3
  db   0,  -3,  -6,  -9, -11, -14, -17, -19, -21, -23, -25, -26, -28, -29, -29, -30
  db -30, -30, -29, -29, -28, -26, -25, -23, -21, -19, -17, -14, -11,  -9,  -6,  -3

Manta_PuffOrbitY:
  db  22,  22,  22,  21,  20,  19,  18,  17,  16,  14,  12,  10,   8,   6,   4,   2
  db   0,  -2,  -4,  -6,  -8, -10, -12, -14, -16, -17, -18, -19, -20, -21, -22, -22
  db -22, -22, -22, -21, -20, -19, -18, -17, -16, -14, -12, -10,  -8,  -6,  -4,  -2
  db   0,   2,   4,   6,   8,  10,  12,  14,  16,  17,  18,  19,  20,  21,  22,  22
