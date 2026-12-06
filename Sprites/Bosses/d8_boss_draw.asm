; =========================================================
; Twin Cloud Mantas Engine Helpers & OAM Renderer (Bank $2E, after the $2EC000 art)
; Included from Sprites/Bosses/d8_boss.asm inside Bank $2E (DBR = $2E).
; Rules:
;   - All $7ED4xx / $7Exxxx / $7Fxxxx long ops use A + (, X) only (valid 65816).
;   - Zero STZ.l / LDY.l / CPX.l / addr.l, Y instructions.
;   - Bank $2E tables use .w (16-bit absolute, valid with both ,X and ,Y under DBR=$2E).
; =========================================================

; !MPose_* / !MTile_* / !MProp_* defines live in d8_boss_tables.asm (included first).

; Round-5 shared WRAM contract (matches Core/symbols.asm in sibling d8-ai-pad-bank7a)
!D8R5_BankSlide  = $7ED4FD ; bits 0..5: countdown; bit 6: 0=Gale bank->pad, 1=Mother HIGH surge; bit 7: dir (0=+X, 1=-X)
!D8R5_BankThrow  = $7ED4FE ; bits 0..6: throw/no-reattach grace frames; bit 7: throw dir (0=+X, 1=-X)
!D8R5_Reserved   = $7ED4FF
!D8Fx_BehindCache = $7FA1C6 ; 1B: cached per-frame Manta_BehindId result (matches boss_fx.asm)
!D8Fx_RegBPuffCnt = $7FA1C7 ; 1B: single-pass Region-B puff queue count (matches boss_fx.asm)
!D8Fx_RegBPuffOam = $7FA1C8 ; 40B: packed [X,Y,T,P]*10 matching !D8Fx_RegBPuffX..P ($7FA1C8..$7FA1EF)
!D8Fx_RegBPuffE   = $7FA1F0 ; 10B: queued OAM ext ($02/$03)
if not(defined("MPat_Tell"))
  !MPat_Tell = 2 ; matches d8_boss_ground.asm (included later in Oracle_main.asm)
endif

; ---------------------------------------------------------
; Initialization on Room $0096 Entry (relocated to Bank $79)
; ---------------------------------------------------------

Manta_InitArenaAndTwins:
{
  JSL Manta_InitArenaAndTwins_Long|$800000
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
      RTS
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
  JSR .tick_body
  PLX
  RTS

  .tick_body
  TAX ; X = manta index (0 or 1)
  LDA.l Manta_State, X : CMP.b #!MState_Dead : BNE .alive
    RTS
  .alive

  LDA.l Manta_Flash, X : BEQ + : DEC : STA.l Manta_Flash, X : +

  LDA.l Manta_Phase2 : BEQ .ang1
    LDA.b $1A : AND.b #$01 : INC A : BRA .add_ang ; Storm 1.5x (alternating +1/+2)
  .ang1
    LDA.b #$01
  .add_ang
  CLC : ADC.l Manta_Angle, X : STA.l Manta_Angle, X

  LDA.l Manta_State, X
  BNE + : BRL .st_orbit : +
  CMP.b #!MState_Charge : BEQ .st_charge
  CMP.b #!MState_Staggered : BEQ .st_staggered
  CMP.b #!MState_Hurt : BNE + : BRL .st_hurt : +
  CMP.b #!MState_Dive : BNE .st_recover
    JSL Manta_DiveTick_Long|$800000
    RTS

  .st_charge
    LDA.l Manta_Timer, X : BNE .tick_dec
    .fire_orb
    JSL Manta_CanReleaseOrb_Long|$800000 : BCC .cancel_orb
    TXA : JSR Manta_SpawnOrbAtLink
    JSL Manta_AfterOrb_Long|$800000 : BCC + : RTS : + ; storm Gale: 2-orb volley
    .cancel_orb
    CPX.b #$01 : BNE + : LDA.b #$00 : STA.l Manta_Volley : + ; clear Gale's pending 2nd Storm volley shot
    LDA.b #!MState_Orbit : STA.l Manta_State, X
    LDA.l Manta_Phase2 : BEQ + : LDA.b #130 : BRA .set_cd : + : LDA.b #105 ; Option A post-orb CD
    .set_cd
    STA.l Manta_Timer, X
    RTS

  .st_recover
    TXA : JSR Manta_UpdateOrbitPos
    LDA.l Manta_Timer, X : BNE .tick_dec
    .back_to_orbit
    LDA.b #!MState_Orbit : STA.l Manta_State, X
    LDA.b #85 : STA.l Manta_Timer, X
    RTS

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
    .tick_dec
      DEC : STA.l Manta_Timer, X
      RTS
    .recover_now
    LDA.b #!MState_Recover : STA.l Manta_State, X
    LDA.b #30 : STA.l Manta_Timer, X
    TXA : JSR Manta_SpawnWingDraft
    JSL Manta_RecoverPuffsAndGap_Long|$800000 ; sets 90f post-stagger breather; A = $03 (or $07 at Storm HP=1)
    STA.l Manta_PuffMask, X
    TXA : JSR Manta_ResetMantaPuffs
    RTS

  .st_hurt
    LDA.l Manta_Timer, X : BNE .tick_dec
    .hurt_done
    LDA.l Manta_StunHits, X : CMP.b #$02 : BCS .recover_now
    CPX.b #$00 : BNE +
    LDA.l Manta_HP+1 : BEQ +
    LDA.l Manta_HP+0 : CMP.b #$03 : BCC .recover_now ; Mother HP floor (2) while Gale lives: recover/withdraw instead of re-staggering
    +
      LDA.b #!MState_Staggered : STA.l Manta_State, X
      LDA.b #70 : STA.l Manta_Timer, X
      RTS

  .st_orbit
    TXA : JSR Manta_UpdateOrbitPos
    JSL Manta_StormOrbit_Long|$800000    ; storm Gale: figure-8
    ; Frame-split secondary wing-draft spawn check onto even frames (Gale only).
    CPX.b #$01 : BNE .no_draft
    LDA.b $1A : LSR A : BCS .no_draft
    LDA.l Manta_Angle, X : AND.b #$3E : BNE .no_draft
      TXA : JSR Manta_SpawnWingDraft
    .no_draft
    LDA.l Manta_Timer, X : BNE .tick_dec
    .orbit_ready
    TXA : JSL Manta_MayCharge_Long|$800000 : BCS + : RTS : +
    LDA.l Manta_PuffMask, X : BEQ .to_charge
    LDA.l Manta_Phase2 : BNE .to_charge
    LDA.b $1A : AND.b #$01 : BNE .to_charge
      LDA.b #60 : STA.l Manta_Timer, X
      RTS
    .to_charge
    ; Every damaging attack tells >= 30 f: the mouth charge grows over the
    ; whole charge (Manta_DrawHazardCues_Long), with a rising chime.
    LDA.b #!MState_Charge : STA.l Manta_State, X
    LDA.l Manta_Phase2 : BEQ + : LDA.b #38 : BRA .set_chg : + : LDA.b #40
    .set_chg
    STA.l Manta_Timer, X
    LDA.b #$37 : STA.w $012E             ; SFX2.37 spin charged
    RTS
}

; Update Manta_X[i], Manta_Y[i] gliding inside the 256x224 NW open-sky viewport. A = 0/1.
Manta_UpdateOrbitPos:
{
  PHX : PHY
  TAX ; byte index 0/1
  LDA.l Manta_Angle, X : LSR #2 : AND.b #$3F : TAY ; Y = 64-entry phase
  TXA : ASL A : TAX ; X = word index 0/2

  REP #$20
  LDA.w Manta_OrbitDX, Y : JSR .scale_orbit
  CLC : ADC.w #$0080 : ADC.l Manta_OriginX : STA.l Manta_X, X
  SEP #$20

  TYA : ASL A : AND.b #$3F : TAY
  REP #$20
  LDA.w Manta_OrbitDY, Y : JSR .scale_orbit
  CLC : ADC.w #$0078 : ADC.l Manta_OriginY : STA.l Manta_Y, X
  SEP #$20
  PLY : PLX
  RTS

  .scale_orbit
  JSR Manta_DrawSext8
  CMP.w #$8000 : ROR A
  CPX.b #$00 : BEQ +
    STA.b $00
    CMP.w #$8000 : ROR A
    CLC : ADC.b $00
  +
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
  LDA.w Manta_DeckLocalX, Y : CLC : ADC.l Manta_OriginX : SEC : SBC.l Manta_X, X
  JSR Manta_Clamp4 : CLC : ADC.l Manta_X, X : STA.l Manta_X, X
  LDA.w Manta_DeckLocalY, Y : CLC : ADC.l Manta_OriginY : SEC : SBC.l Manta_Y, X
  JSR Manta_Clamp4 : CLC : ADC.l Manta_Y, X : STA.l Manta_Y, X
  SEP #$20
  PLY : PLX
  RTS
}

; M=16 in/out: clamps signed 16-bit delta in A to [-4, +4]. Preserves X, Y.
Manta_Clamp4:
{
  BPL .pos
    CMP.w #-4 : BCS .ok
    LDA.w #-4 : RTS
  .pos
    CMP.w #5 : BCC .ok
    LDA.w #4
  .ok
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
  TAX : BEQ + : LDX.b #$03 : +
  LDA.b #$00
  STA.l Manta_PuffMode+0, X
  STA.l Manta_PuffMode+1, X
  STA.l Manta_PuffMode+2, X
  PLX
  RTS
}

; Cluster offsets (Manta_PuffBaseX/Y/Bob in d8_boss.asm core slot): Mother puffs 0..2 sit tightly over her dorsal weakspot eye
; (Manta_X+0, Manta_Y+0, radius ~5..9px with subtle breathing bob, keeping her walking wings clear); Gale puffs 3..5 stay compact.
Manta_UpdatePuffOrbitPositions:
{
  PHX : PHY
  LDA.b $1A : LSR #3 : AND.b #$03 : STA.b $08
  LDX.b #$00 : LDY.b #$00 : JSR .do_owner
  LDX.b #$01 : LDY.b #$03 : JSR .do_owner
  PLY : PLX
  RTS

  ; X = owner (0 Mother, 1 Gale), Y = first puff index (0/3). Anchors every frame (0 lag).
  ; During !MState_Dive, tuck attached puffs 12 px higher so they clear the dive-row wing-draft
  ; cues and Cloud Pad scanline (prevents 38-sliver SNES OAM scanline overflow).
  .do_owner
  LDA.l Manta_State, X : CMP.b #!MState_Dead : BEQ .owner_done
  STA.b $06
  LDA.l Manta_PuffMask, X : BEQ .owner_done
  STA.b $07
  TXA : ASL A : TAX
  REP #$20
  LDA.l Manta_X, X : STA.b $00
  LDA.l Manta_Y, X
  LDX.b $06 : CPX.b #!MState_Dive : BNE +
    SEC : SBC.w #12
  +
  STA.b $02
  SEP #$20
  LDA.b #$03 : STA.b $06
  .ploop
    LSR.b $07 : BCC .pnext
    TYX
    LDA.l Manta_PuffMode, X : BNE .pnext
    TYA : CLC : ADC.b $08 : AND.b #$03 : TAX
    LDA.w Manta_PuffBaseX, Y : CLC : ADC.w Manta_PuffBob, X : STA.b $04
    LDA.w Manta_PuffBaseY, Y : CLC : ADC.w Manta_PuffBob+1, X : STA.b $05
    TYA : ASL A : TAX
    REP #$20
    LDA.b $04 : JSR Manta_DrawSext8
    CLC : ADC.b $00 : STA.l Manta_PuffX, X
    LDA.b $05 : JSR Manta_DrawSext8
    CLC : ADC.b $02 : STA.l Manta_PuffY, X
    SEP #$20
    .pnext
    INY
    DEC.b $06 : BNE .ploop
  .owner_done
  RTS
}

Manta_UpdatePuffs:
{
  LDA.l Manta_PuffMask+0 : ORA.l Manta_PuffMask+1 : BNE + : RTS : +
  JSR Manta_UpdatePuffOrbitPositions
  ; Keep Gust Jar suction 60 Hz when inhaling; skip completely when idle (all PuffMode bit0 == 0).
  LDA.w !Manta_GustState : CMP.b #$01 : BEQ .run_gust
  REP #$20
  LDA.l Manta_PuffMode+0 : ORA.l Manta_PuffMode+2 : ORA.l Manta_PuffMode+4
  BIT.w #$0101
  SEP #$20
  BNE .run_gust
    RTS
  .run_gust
  PHX : PHY
  STZ.b $08                            ; non-zero once a pop/break SFX plays this frame
  LDY.b #$00
  .loop
    LDA.w Manta_PuffSlotBit, Y : STA.b $07
    CPY.b #$03 : LDA.b #$00 : ROL A : STA.b $06 : TAX
    LDA.l Manta_PuffMask, X : AND.b $07 : BEQ .next_tr
    LDA.l Manta_State, X : CMP.b #!MState_Dead : BEQ .next_tr

    TYX
    LDA.l Manta_PuffMode, X : BEQ .mode_orbit
    CMP.b #$01 : BEQ .mode_pulled
    .next_tr
      BRL .next

    .mode_orbit
    LDA.w !Manta_GustState : CMP.b #$01 : BNE .next_tr
    TYA : JSR Manta_IsPuffInGustCone : BCC .next_tr
      TYX
      LDA.b #$01 : STA.l Manta_PuffMode, X
      LDA.b $08 : BNE .next_tr
      LDA.b #$25 : STA.w $012E
      BRA .next_tr

    .mode_pulled
    LDA.w !Manta_GustState : CMP.b #$01 : BEQ .pull_in
      TYX
      LDA.b #$00 : STA.l Manta_PuffMode, X
      BRA .next_tr
    .pull_in
    TYA : ASL A : TAX ; X = word index of puff
    REP #$20
    LDA.b $22 : CLC : ADC.w #$0008 : STA.b $00
    LDA.b $20 : CLC : ADC.w #$000C : STA.b $02

    LDA.b $00 : SEC : SBC.l Manta_PuffX, X : JSR Manta_Clamp4
    CLC : ADC.l Manta_PuffX, X : STA.l Manta_PuffX, X
    LDA.b $02 : SEC : SBC.l Manta_PuffY, X : JSR Manta_Clamp4
    CLC : ADC.l Manta_PuffY, X : STA.l Manta_PuffY, X

    LDA.b $00 : SEC : SBC.l Manta_PuffX, X : JSR Manta_MiniAbs
    CMP.w #17 : BCS .not_popped
    LDA.b $02 : SEC : SBC.l Manta_PuffY, X : JSR Manta_MiniAbs
    CMP.w #17 : BCS .not_popped
      ; Armored puff pop: spark + SFX only (or Shield-Break payoff when last puff clears).
      JSL D8Fx_ArmPopSpark_Long|$800000
      SEP #$20
      LDX.b $06
      LDA.l Manta_PuffMask, X : EOR.b $07 : STA.l Manta_PuffMask, X
      BNE .pop_sfx
        LDA.b #$02 : STA.b $08         ; priority: $22 Shield Break overrides any later $1F/$25 this frame
        JSL D8Fx_ArmShieldBreak_Long|$800000
        BRA .pop_mode
      .pop_sfx
      LDA.b $08 : BNE .pop_mode
        INC.b $08
        LDA.b #$1F : STA.w $012E
      .pop_mode
      TYX
      LDA.b #$02 : STA.l Manta_PuffMode, X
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

; Entry: A = puff slot 0..5. Out: Carry set if inside 104x44 Gust Jar cone (with -10px point-blank overlap)! Preserves Y.
Manta_IsPuffInGustCone:
{
  ASL A : TAX
  REP #$20
  LDA.l Manta_PuffX, X : SEC : SBC.b $22 : SEC : SBC.w #$0008 : STA.b $00
  LDA.l Manta_PuffY, X : SEC : SBC.b $20 : SEC : SBC.w #$000C : STA.b $02
  SEP #$20
}
; Entry: M=8, $00/$02 = target minus Link's centre ($22+8, $20+12), 16-bit.
; Out: Carry set if inside [-10..+104] forward x 44 lateral Gust Jar cone. Preserves X/Y/$00/$02/$06+; any DBR.
Manta_InGustCone:
{
  LDA.w !Manta_GustDir : AND.b #$06 : CMP.b #$04
  REP #$20
  BCS .horiz
    LDA.b $00 : STA.b $04
    LDA.b $02
    BRA .chk_sign
  .horiz
    LDA.b $02 : STA.b $04
    LDA.b $00
  .chk_sign
  PHA
  LDA.w !Manta_GustDir : BIT.w #$0002 : BNE .pos_dir
    PLA : EOR.w #$FFFF : INC A : BRA .chk_len
  .pos_dir
    PLA
  .chk_len
  CLC : ADC.w #10
  CMP.w #115 : BCS .no
  LDA.b $04 : JSR Manta_MiniAbs
  CMP.w #45 : BCS .no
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

  LDY.b #$04 : JSR .vel : STA.l Manta_OrbVX, X
  LDY.b #$06 : JSR .vel : STA.l Manta_OrbVY, X
  ORA.l Manta_OrbVX, X : BNE .sfx
    LDA.b #$02 : STA.l Manta_OrbVY, X
  .sfx
  LDA.b #$1D : STA.w $012E
  PLY : PLX
  RTS

  .vel
  REP #$20 : LDA.w $0000, Y : BPL .vpos
    CMP.w #-20 : SEP #$20 : BCS .vzero
    LDA.l Manta_Phase2 : EOR.b #$FF : SEC : ADC.b #-2 ; 0 -> -2, 1 -> -3
    RTS
  .vpos
    CMP.w #20 : SEP #$20 : BCC .vzero
    LDA.l Manta_Phase2 : CLC : ADC.b #$02             ; 0 -> +2, 1 -> +3
    RTS
  .vzero
  LDA.b #$00
  RTS
}

Manta_UpdateOrbs:
{
  LDA.l Manta_OrbState+0 : ORA.l Manta_OrbState+1 : ORA.l Manta_OrbState+2 : BNE + : RTS : +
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
    LDA.b #$00 : JSR .step_axis : BCS .kill_orb
    LDA.b #$01 : JSR .step_axis : BCC .in_bounds
    .kill_orb
      TYX
      LDA.b #$00 : STA.l Manta_OrbState, X
      BRA .next
    .in_bounds
    TYA : ASL A : TAX                  ; X = orb*2 for Manta_OrbVsLink_Long
    LDA.b $07 : CMP.b #$01 : BNE .reflected_check
      ; Orb vs Link (bank $76): carry clear = no contact; else A = 0 the
      ; Mirror Shield meets it, 1 it hits him. X = orb*2.
      JSL Manta_OrbVsLink_Long|$800000 : BCC .next
      CMP.b #$01 : BEQ .hurt_link
        TYX
        LDA.b #$02 : STA.l Manta_OrbState, X
        LDA.b #$06 : STA.w $012E
        JSR Manta_AimReflectedOrb
        BRA .next
      .hurt_link
        TYX
        LDA.b #$00 : STA.l Manta_OrbState, X
        JSR Manta_HurtLinkOrb
        BRA .next

    .reflected_check
      TYA : JSR Manta_CheckReflectedHitManta
    .next
    INY : CPY.b #$03 : BCC .loop
  PLY : PLX
  RTS

  ; A = 0 (X axis) or 1 (Y axis), Y = orb (0..2), M=8 in/out. Carry set = left bounds.
  .step_axis
  ASL A : STA.b $09                    ; 0 (X) or 2 (Y) -> Origin offset
  LSR A : ADC.b $09 : STA.b $08        ; 0 (X) or 3 (Y) -> VX/VY offset (LSR of 0/2 clears C)
  TYA : CLC : ADC.b $08 : TAX
  LDA.l Manta_OrbVX, X : PHA
  TYA : ASL A : CLC : ADC.b $08 : CLC : ADC.b $08 : TAX
  PLA
  REP #$20
  JSR Manta_DrawSext8
  CLC : ADC.l Manta_OrbX, X : STA.l Manta_OrbX, X
  LDX.b $09
  SEC : SBC.l Manta_OriginX, X
  CMP.w #504
  SEP #$20
  RTS
}

; Entry: X = orb byte index (0..2). Preserves Y.
Manta_AimReflectedOrb:
{
  PHX : PHY
  STX.b $08 ; save orb byte index
  LDA.l Manta_OrbOwner, X : AND.b #$01 : TAX
  LDA.l Manta_State, X : CMP.b #!MState_Dead : BNE .tgt_ok
    TXA : EOR.b #$01 : LDX.b $08 : STA.l Manta_OrbOwner, X : TAX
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
  LDY.b #$00 : JSR .rvel : STA.l Manta_OrbVX, X
  LDY.b #$02 : JSR .rvel : STA.l Manta_OrbVY, X
  PLY : PLX
  RTS

  .rvel
  REP #$20 : LDA.w $0000, Y : BPL .rpos
    CMP.w #-6 : SEP #$20 : BCS .rzero
    LDA.b #-5 : RTS
  .rpos
    CMP.w #6 : SEP #$20 : BCC .rzero
    LDA.b #$05 : RTS
  .rzero
  LDA.b #$00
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
    INY : CPY.b #$02 : BCC .chk_m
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
    BNE .arm_chip
      JSL D8Fx_ArmShieldBreak_Long|$800000
      BRA .arm_done
    .arm_chip
    LDA.b #$08 : STA.l BossKit_Quake
    LDA.b #$05 : STA.w $012E
    .arm_done
    LDA.b #$00 : STA.l Manta_Flash, X    ; armored puff strip: never flash boss body palette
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
  LDY.b #$00
  LDA.l Manta_DraftTmr+0 : BEQ .alloc
  INY
  LDA.l Manta_DraftTmr+1 : BEQ .alloc
    PLY : PLX : RTS
  .alloc
  REP #$20
  LDA.l Manta_X, X : PHA
  LDA.l Manta_Y, X : CLC : ADC.w #$0010 : PHA
  SEP #$20
  TYX
  LDA.b #140 : STA.l Manta_DraftTmr, X
  TYA : ASL A : TAX
  REP #$20
  PLA : STA.l Manta_DraftY, X
  PLA : STA.l Manta_DraftX, X
  SEP #$20
  PLY : PLX
  RTS
}

Manta_UpdateWingDrafts:
{
  LDA.l Manta_DraftTmr+0 : ORA.l Manta_DraftTmr+1 : BNE + : RTS : +
  PHX : PHY
  LDY.b #$00
  .loop
    TYX
    LDA.l Manta_DraftTmr, X : BEQ .next
      DEC : STA.l Manta_DraftTmr, X
      TYA : ASL A : TAX
      REP #$20
      LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.l Manta_DraftX, X
      JSR Manta_MiniAbs : CMP.w #22 : BCS .no_boost
      LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.l Manta_DraftY, X
      JSR Manta_MiniAbs : CMP.w #22 : BCS .no_boost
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
  LDA.b $22 : CLC : ADC.w #$0008 : ADC.w Manta_SwordOffX, X : STA.b $00
  LDA.b $20 : CLC : ADC.w #$000C : ADC.w Manta_SwordOffY, X : STA.b $02
  SEP #$20

  LDY.b #$00
  .chk_sword_m
    TYX
    LDA.l Manta_State, X : CMP.b #!MState_Dead : BEQ .next_sw_tr
    CMP.b #!MState_Hurt : BEQ .next_sw_tr
    CMP.b #!MState_Staggered : BNE .tink_body
      ; Staggered 2-hit wide-open punish (Master Sword damages ONLY during !MState_Staggered)
      LDA.l Manta_Flash, X : BNE .next_sw_tr
      CPY.b #$01 : BNE +
        LDA.l Manta_RideState : CMP.b #$02 : BEQ .stag_hit
      +
      JSR .hit_body : BCC .next_sw_tr
      .stag_hit
      TYX
      BNE +
      LDA.l Manta_HP+1 : BEQ +
      LDA.l Manta_HP+0 : CMP.b #$03 : BCC .do_tink
      +
      LDA.l Manta_StunHits, X : INC : STA.l Manta_StunHits, X
      BRA .apply_sw_hit
      .next_sw_tr
      BRA .next_sw
    .tink_body
      ; Non-staggered sword hit (armored or bare Orbit/Charge/Recover/Dive): deflect via Manta_Tink_Long.
      JSR .hit_body : BCC .next_sw_tr
      .do_tink
      JSL Manta_Tink_Long|$800000
      BRA .next_sw
    .hit_body
      REP #$20
      LDA.w #!Manta_Slack : JSL Manta_PointHitsBody_Long|$800000
      SEP #$20
      RTS
    .apply_sw_hit
    JSL D8Fx_ArmHitSpark_Long|$800000
    LDA.b #22 : STA.l Manta_Flash, X
    LDA.l Manta_HP, X : DEC : STA.l Manta_HP, X
    BEQ .kill_this_manta
      CPX.b #$00 : BNE +
      CMP.b #$03 : BCS +
      LDA.l Manta_HP+1 : BEQ +
        LDA.b #$02 : STA.l Manta_StunHits+0 ; cap punish at HP=2 so 24f Hurt flows to Recover + Withdraw
      +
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

  ; Manta_Sanctuary: 0 = fight, 1 = Mother hidden, 2 = Mother shown (Sanctuary/finale).
  ; Also hide BG2 ($1C bit 1) whenever Mother is parked away (Withdraw==2 / MPat==4) or dead
  ; so lag frames after $02:87FC can never flash her corner horn at (232, 208).
  LDA.l Manta_Sanctuary : CMP.b #$02 : BEQ .show_mother
  CMP.b #$01 : BEQ .hide_mother
  LDA.l Manta_HP+0 : BEQ .hide_mother
  LDA.l Manta_Withdraw : CMP.b #$02 : BEQ .hide_mother
  LDA.l Manta_MPat : CMP.b #$04 : BEQ .hide_mother
  .show_mother
    REP #$20
    LDA.l Manta_OriginX : SEC : SBC.l Manta_X+0 : CLC : ADC.w #$0100 : STA.l Manta_Bg2Hofs
    LDA.l Manta_OriginY : SEC : SBC.l Manta_Y+0 : CLC : ADC.w #$0100 : STA.l Manta_Bg2Vofs
    SEP #$20
    LDA.l Manta_IntroStep : CMP.b #$03 : BCC + : LDA.b #$02 : TSB.b $1C : +
    REP #$20
    BRA .commit_scroll
  .hide_mother
  REP #$20
  LDA.w #$0000 : STA.l Manta_Bg2Hofs
  LDA.w #$0180 : STA.l Manta_Bg2Vofs
  SEP #$20 : LDA.b #$02 : TRB.b $1C : REP #$20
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
    STA.l !D8R5_BankSlide
    STA.l !D8R5_BankThrow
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

  .bounds_ok
  ; Clamp Link inside NW sky viewport bounds [+$14..+$E4, +$1C..+$C4]
  LDA.b $22 : SEC : SBC.l Manta_OriginX
  BMI .x_lo : CMP.w #$0014 : BCS .x_hi
  .x_lo : LDA.w #$0014 : BRA .x_st
  .x_hi : CMP.w #$00E4 : BCC .y_clamp
  LDA.w #$00E4
  .x_st : CLC : ADC.l Manta_OriginX : STA.b $22
  .y_clamp
  LDA.b $20 : SEC : SBC.l Manta_OriginY
  BMI .y_lo : CMP.w #$001C : BCS .y_hi
  .y_lo : LDA.w #$001C : BRA .y_st
  .y_hi : CMP.w #$00C4 : BCC .clamped
  LDA.w #$00C4
  .y_st : CLC : ADC.l Manta_OriginY : STA.b $20
  .clamped

  SEP #$20
  LDA.l Manta_Sanctuary : BEQ + : .to_prev : BRL .store_prev : +
  ; Check !D8R5_BankThrow BEFORE Manta_RideReset_Long so a Gale side-bank/roll
  ; (or Mother surge) launches a still-riding Link airborne before footing drops.
  JSR Manta_CheckBankThrow
  JSL Manta_RideReset_Long|$800000
  JSL Manta_RestoreGroundBlock|$800000
  LDA.b $5B : BNE .to_prev
  ; In the air (Roc's Cape, pad updraft) he keeps the motion of the Manta he
  ; jumped from and the floor patch rides under him (the native hop/recoil tile
  ; check would otherwise drop him mid-jump). Open sky takes him only when he
  ; comes down there.
  LDA.b $24 : BMI + : CMP.b #$06 : BCC + : JSL Manta_AirCarry_Long|$800000 : BRA .to_prev : +

  ; Compute Link center ($00 = X+8, $02 = Y+12)
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : STA.b $00
  LDA.b $20 : CLC : ADC.w #$000C : STA.b $02

  ; 0. Cloud pad first: it is drawn over both Mantas, so a Manta gliding under
  ; it never lifts Link off it. Feet on its white top (Manta_PadStand_Long).
  SEP #$20
  JSL Manta_PadStand_Long|$800000 : BCS .to_prev
  REP #$20

  ; 1. Mother Manta 0 ride check (160x96 BG2 body vs Manta_MotherPrev)
  LDA.l Manta_HP+0 : AND.w #$00FF : BEQ .chk_gale
  ; Her body stays ground while it is under Link: leaving (Exit) she carries him
  ; until the viewport clamp holds him at the edge and her back slides out from
  ; under him; flying back in (Return) he can land on her again. Parked off
  ; screen (Away, MPat 4) she is never ground.
  LDA.l Manta_MPat : AND.w #$00FF : CMP.w #$0004 : BEQ .chk_gale
  ; Ground is her drawn body (row widths from the art, Manta_OnBody_Long), not a box.
  LDY.b #$00 : JSL Manta_OnBody_Long|$800000 : BCS .carry_manta

  .chk_gale
  ; 2. Gale Azure Manta 1 ride check (her 64x48 OAM body, row widths from the art)
  LDA.l Manta_HP+1 : AND.w #$00FF : BEQ .chk_pad
  LDY.b #$01 : JSL Manta_OnBody_Long|$800000 : BCC .chk_pad
  .carry_manta
    PHX
    TYA : ASL A : TAX
    LDA.l Manta_X, X : PHA
    LDA.l Manta_Y, X : PHA
    TYA : ASL #2 : TAX
    PLA : SEC : SBC.l Manta_MotherPrevY, X : CLC : ADC.b $20 : STA.b $20
    PLA : SEC : SBC.l Manta_MotherPrevX, X : CLC : ADC.b $22 : STA.b $22
    SEP #$20
    PLX
    INY : TYA : STA.l Manta_RideState
    DEY : BNE + : LDA.b #$40 : BRA ++ : + : LDA.b #$00 : ++
    JSR Manta_ApplyBankSlide
    JSL Manta_WriteGroundBlock|$800000
    BRA .store_prev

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

; Round-5 slippery-ice lateral slide while !D8R5_BankSlide ($7ED4FD) is active
; for the current carrier (A = $40 Mother HIGH surge, $00 Gale side-bank).
; Pushes Link +-1 px/f toward bit-7 Cloud Pad direction without locking D-pad or Cape.
; Entry/Exit: M=8 X=8, X preserved; clobbers A, Y, $04.
Manta_ApplyBankSlide:
{
  STA.b $04
  LDA.l !D8R5_BankSlide : BEQ .out
  TAY
  AND.b #$3F : BEQ .out
  TYA : AND.b #$40 : CMP.b $04 : BNE .out
  BRA Manta_BankNudgeX
  .out
  RTS
}

; Y bit 7 = direction (0=+X, 1=-X). Nudges Link's $22 by +-1 px; M=8 in/out.
Manta_BankNudgeX:
{
  TYA : BMI .left
    REP #$20 : INC.b $22 : SEP #$20 : RTS
  .left
  REP #$20 : DEC.b $22 : SEP #$20
  RTS
}

; Round-5 throw-off launch when !D8R5_BankThrow ($7ED4FE) is armed while Link is
; still riding Mother/Gale (Manta_RideState 1/2), plus 0.5 px/f airborne toss drift
; while detached during the grace window. Uses ALTTP's pit-safe airborne recoil/hop
; state ($5D=$02, $4D=$02, $46=$12, $29/$02C7=$12, $02C6=$03) so bank_07 executes
; $28 (+-$18) cleanly instead of wiping $24/$25/$29 to $FF in LinkState_Default.
; Entry/Exit: M=8 X=8, X preserved; clobbers A, Y.
Manta_CheckBankThrow:
{
  LDA.l !D8R5_BankThrow : BEQ .ret
  TAY
  AND.b #$7F : BEQ .ret
  LDA.b $5B : BNE .ret
  LDA.l Manta_RideState : BEQ .chk_air
  DEC A : CMP.b #$02 : BCS .ret        ; only 1 (Mother) / 2 (Gale), never 3 (Cloud Pad)
  LDA.b $4D : BNE .ret                 ; active jump/recoil (incl. Cape takeoff f1-2) -> preserve
  LDA.b $5D : CMP.b #$02 : BEQ .ret    ; already in jump/recoil state -> preserve
  LDA.b $24 : BMI .do_throw            ; grounded ($FF) -> throw
  CMP.b #$06 : BCC .do_throw           ; already airborne (>=6) -> preserve
  .ret
  RTS
  .do_throw
    LDA.b #$00
    STA.l Manta_RideState
    STA.l Manta_AirFrom
    STA.l !D8R5_BankSlide
    LDA.b #$02 : STA.b $5D : STA.b $4D ; ALTTP pit-safe airborne jump/recoil state
    LDA.b #$12 : STA.b $46 : STA.b $29 : STA.w $02C7 ; <=$20 full $28 vel + clean ~22f arc
    LDA.b #$03 : STA.w $02C6           ; suppress vanilla triple mini-bounces on touchdown
    LDA.b #$08 : STA.b $24 : STZ.b $25 ; crisp airborne Z pop (>=6 for AirCarry)
    STZ.b $27
    LDA.b #$20 : STA.w $012E           ; SFX2.$20 toss whoosh
    TYA : BMI .throw_left
      LDA.b #$18 : PHA : LDA.b #$04 : BRA .throw_x
    .throw_left
      LDA.b #$E8 : PHA : LDA.b #$FC
    .throw_x
    REP #$20 : JSR Manta_DrawSext8
    CLC : ADC.b $22 : STA.b $22 : SEP #$20
    PLA : STA.b $28
    RTS

  .chk_air
  LDA.l Manta_AirFrom : BNE .out
  LDA.b $24 : BMI .out : CMP.b #$06 : BCC .out
  LDA.b $1A : LSR A : BCS .out         ; 0.5 px/f supplement (+ 1.5 px/f bank_07 $28 = ~40 px arc)
  JMP Manta_BankNudgeX
  .out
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
  LDA.b #!Manta_OamSlots : JSR Manta_HideTailOam

  LDA.w SprAction, X
  CMP.b #!MACT_Blowout+1 : BCC .draw_intro_seal
  CMP.b #!MACT_Hold+1    : BCC .draw_sanctuary
  BRL .draw_combat

  .draw_intro_seal
    LDA.b #$00 : JSR Manta_DrawOneManta
    LDA.b #$01 : JSR Manta_DrawOneManta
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
    BRA .done_tramp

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
    JSR Manta_BehindId : STA.l !D8Fx_BehindCache
    CMP.b #$01 : BEQ + : LDA.b #$00 : JSR Manta_DrawOneManta : +
    LDA.l !D8Fx_BehindCache : CMP.b #$02 : BEQ + : LDA.b #$01 : JSR Manta_DrawOneManta : +
    LDA.l !D8Fx_BehindCache : CMP.b #$03 : BEQ + : JSR Manta_DrawCloudPad : +
    JSR Manta_DrawActiveOrbs
    JSR Manta_DrawActivePuffs
    JSR Manta_DrawActiveDrafts
    JSL Manta_DrawCosmetic_Long|$800000
    LDA.b #!Manta_OamSlots : JSR Manta_HideTailOam
    JSR Manta_DrawCarrierBehindLink_Cached
    PLY : PLX
    RTS
}

; Returns A = available Region-B bytes before $0200 (0..$30; treats uninit <$01D0 as $30).
; Preserves X/Y; M=8 X=8 in/out.
Manta_RegionBAvail:
{
  REP #$20
  LDA.w #$0200 : SEC : SBC.w $0FE2
  BMI .zero
  CMP.w #$0031 : BCC .ok
    LDA.w #$0030 : BRA .ok
  .zero
  LDA.w #$0000
  .ok
  SEP #$20
  CMP.b #$00
  RTS
}

; Draws the Manta_BehindId part into region B (after Link's OAM, as the
; Sanctuary cloud): eye 1, Gale 10 (+ its core while staggered), pad 8 of its 12 slots,
; clamped to remaining Region-B $0FE2 headroom before $0200 ($0AA0 MAINGFX/BGSET1 guard).
Manta_DrawCarrierBehindLink:
Manta_DrawCarrierBehindLink_Cached:
{
  JSR Manta_RegionBAvail : BEQ .out_ret
  PHA                                  ; available Region-B bytes
  LDA.l !D8Fx_BehindCache : BNE .carrier
    PLA
    .puffs_all
    LSR #2 : JMP Manta_DrawPuffsBehindLink
  .out_ret
  RTS
  .carrier
  TAY : LDA.w .bytes-1, Y : STA.b $0E
  PLA : CMP.b $0E : BCC .puffs_all     ; less than carrier size left: puffs only
  .fit
  SEC : SBC.b $0E : LSR #2             ; slots left for puffs over Link
  PHA
  PHY                                  ; carrier id
  LDA.b $0E : JSL $0DBA84|$800000      ; SpriteDraw_AllocateOAMFromRegionB
  STZ.b $0D
  PLY
  TYA : CMP.b #$03 : BEQ +
    DEC A : JSR Manta_DrawOneManta : BRA .puffs
  +
  JSR Manta_DrawCloudPad
  .puffs
  PLA
  JMP Manta_DrawPuffsBehindLink
  .bytes : db $04, $2C, $20                ; eye 1, Gale 10 + core 1, pad 8 (64x32)
}

; Writes Gale OAM fast on-screen or via slow clip fallback.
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

  REP #$20
  LDA.l Manta_X+2 : SEC : SBC.b $E2 : STA.b $00
  LDA.l Manta_Y+2 : SEC : SBC.b $E8 : STA.b $02
  SEP #$20
  JSL Manta_GaleCore_Long|$800000      ; staggered: weak-point core in front

  LDX.b $0A
  LDA.b $0B : AND.b #$C0 : BNE .slow_piece8
  LDA.w Manta_PoseCount, X : CLC : ADC.b $0D : CMP.b #!Manta_OamSlots+1 : BCS .slow_piece8
  REP #$20
  LDA.b $00 : SEC : SBC.w #32 : CMP.w #192 : BCS .slow_piece
  STA.b $06
  LDA.b $02 : SEC : SBC.w #24 : CMP.w #176 : BCC .fast_ok

  .slow_piece
  SEP #$20
  .slow_piece8
  LDX.b $0A
  LDA.w Manta_PoseFirst, X : STA.b $0E
  CLC : ADC.w Manta_PoseCount, X : STA.b $0F
  LDX.b $0E
  .piece
    REP #$20
    LDA.w Manta_PieceDX, X : JSR Manta_DrawSext8
    CLC : ADC.b $00 : STA.b $04
    LDA.w Manta_PieceDY, X : JSR Manta_DrawSext8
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

  .fast_ok
  ; Fast path (M=16, X=8): all pieces on-screen in [0..239]x[0..207] with ext=$02.
  XBA : ORA.b $06 : STA.b $06          ; $06 = ((y - 24) << 8) | (x - 32)
  LDY.b $0D
  LDA.w #$0202
  STA.b ($92), Y : INY : INY
  STA.b ($92), Y : INY : INY
  STA.b ($92), Y : INY : INY
  CPX.b #$02 : BEQ +
    STA.b ($92), Y : INY : INY
    STA.b ($92), Y
  +
  SEP #$20
  LDA.b $0D : ASL #2 : TAY             ; Y = old $0D * 4 for ($90)
  LDA.b $0B : STA.b $05
  LDA.w .bias, X : STA.b $04
  LDA.b #20 : STA.b $0F
  TXA : LDX.b #$00
  CMP.b #$02 : BNE +
    LDX.b #20 : LDA.b #32 : STA.b $0F
  +
  REP #$20 : CLC
  .fast_lp
    LDA.b $06 : ADC.w .xy, X   : STA.b ($90), Y : INY : INY
    LDA.w .tp, X : ADC.b $04   : STA.b ($90), Y : INY : INY
    LDA.b $06 : ADC.w .xy+2, X : STA.b ($90), Y : INY : INY
    LDA.w .tp+2, X : ADC.b $04 : STA.b ($90), Y : INY : INY
    INX #4 : CPX.b $0F : BCC .fast_lp
  SEP #$20
  TYA : LSR #2 : STA.b $0D
  PLX
  RTS

  .bias : db $00, $04, $00, $0C
  .xy
    dw $0010, $0020, $1000, $1010, $1020, $1030, $2000, $2010, $2020, $2030
    dw $0014, $0024, $1014, $1024, $2014, $2024
  .tp
    dw $0002, $4002, $0020, $0022, $4022, $4020, $0040, $0042, $4042, $4040
    dw $0008, $000A, $0028, $002A, $0048, $004A
}

; Draws Solar Mother Manta 0's front-face Weakpoint Eye over the BG2 body at
; (Manta_X+0, Manta_Y+0 - 22) while staggered, hurt, flashing, casting, or
; bare (PuffMask+0==0, LOW or HIGH stance, not retreating).
; OBJ priority 2: priority 1 would sit behind the BG2 body's priority-0 tiles in Mode 1.
Manta_DrawMotherDorsalEye:
{
  LDA.l Manta_HP+0 : BEQ .done
  LDA.l Manta_State+0 : CMP.b #!MState_Staggered : BEQ .glow_flicker
  CMP.b #!MState_Hurt : BNE .not_hurt
    LDA.b #!MTile_Blast : BRA .use_t
  .not_hurt
  LDA.l Manta_Flash+0 : BEQ .chk_cast
    LDA.b $1A : AND.b #$02 : BEQ + : LDA.b #!MTile_Blast : BRA .use_t : +
    LDA.b #!MTile_OrbA : BRA .use_t
  .chk_cast
  LDA.b #$00 : JSL Manta_CasterGlow_Long|$800000 : BCC .chk_bare
  .glow_flicker
    LDA.b $1A : AND.b #$04 : BEQ .orb_refl
    LDA.b #!MTile_StrikeFlash : BRA .use_t
  .chk_bare
  LDA.l Manta_PuffMask+0 : BNE .done
  LDA.l Manta_Withdraw : BEQ + : CMP.b #$03 : BCC .done : +
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BCS .done
  .orb_refl
  LDA.b #!MTile_OrbRefl
  .use_t
  STA.b $08
  JSL Manta_EyeProps_Long|$800000 : BCC .done ; stagger pulse, blink before she recovers
  STA.b $0C
  REP #$20
  LDA.l Manta_X+0 : STA.b $00
  LDA.l Manta_Y+0 : SEC : SBC.w #22 : STA.b $02
  SEP #$20
  JSR Manta_EmitWorld16
  .done
  RTS
}

; Draws the Buoyant Cloud-Puff spring pad (64x32 plush 4x2 SP-3 cumulus platform:
; ~56-60 px scalloped white top matching widened !Pad_HalfW ~28-30 px & !Pad_TopY ~24 px).
; Uses OBJ priority 2 ($27/$67, matching Gale) so Region-A fallback never punches a prio-1 hole through Link.
Manta_DrawCloudPad:
  JSL Manta_DrawCloudPad_Long|$800000
  RTS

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

; Armor puffs draw at OBJ priority 1 (behind Link). Single pass: puffs clear of Link
; emit directly to Region A, while overlapping puffs clip and queue into
; !D8Fx_RegBPuff* so Manta_DrawPuffsBehindLink can flush them into Region B
; (drawn in region A over Link, they'd beat him on OBJ priority then lose to
; the Mother's BG2 deck).
Manta_DrawActivePuffs:
  LDA.b #$00 : STA.l !D8Fx_RegBPuffCnt
; Scales density by remaining Manta_PuffMask bits + smoothly condenses on !MState_Recover.
Manta_DrawPuffsPass:
{
  LDA.l Manta_PuffMask+0 : ORA.l Manta_PuffMask+1 : BNE + : RTS : +
  PHX : PHY
  STZ.b $0B                            ; bits 0..1 = near_owner (Mother=$01, Gale=$02)
  LDX.b #$00 : JSR .chk_near_owner
  LDX.b #$01 : JSR .chk_near_owner
  LDA.b $1A : AND.b #$08 : LSR #2 : ORA.b #!MTile_PuffA : STA.b $0A ; frame-cached normal puff tile ($A0/$A2)

  ; Pass 1: tracked puffs 0..5 (priority in Region B & Region A so active puffs never drop).
  LDY.b #$00
  .loop
    CPY.b #$03 : LDA.b #$00 : ROL A : STA.b $0E : TAX
    LDA.l Manta_PuffMask, X : AND.w Manta_PuffSlotBit, Y : BEQ .next_tr
    LDA.l Manta_State, X : CMP.b #!MState_Dead : BEQ .next_tr

    ; Pulled puff (Mode == 1) always checks exact point-vs-Link regardless of near_owner.
    TYX
    LDA.l Manta_PuffMode, X : CMP.b #$01 : BNE .not_pulled
      LDA.b #!MTile_PuffPull : STA.b $08
      LDA.b $1A : AND.b #$02 : BEQ + : LDA.b #!MProp_Solar : BRA .pulled_p : +
      LDA.b #!MProp_Strike
      .pulled_p
      STA.b $0C
      BRA .emit_puff_near
      .next_tr
      BRL .next
    .not_pulled
    LDX.b $0E
    ; Condensation on !MState_Recover (first 16f: Timer 30..23 flickering wisp, 22..15 thickening).
    LDA.l Manta_State, X : CMP.b #!MState_Recover : BNE .norm_tile
      LDA.l Manta_Timer, X : CMP.b #23 : BCS .next_tr
      CMP.b #15 : BCC .norm_tile
        CMP.b #19 : BCC + : LDA.b #!MTile_PuffPull : BRA .tile_ok : +
        LDA.b #!MTile_PuffB : BRA .tile_ok
    .norm_tile
    LDA.b $0A
    .tile_ok
    STA.b $08
    TYA : ASL #2 : ADC.b $1A : AND.b #$1F ; Y<=5 => ASL #2 clears Carry
    CMP.b #$08 : BCS .p_gale
    CMP.b #$04 : BCS + : LDA.b #!MProp_Solar : BRA .prop_ok : +
      LDA.b #!MProp_Strike|$40 : BRA .prop_ok
    .p_gale
      LDA.b #!MProp_Gale
    .prop_ok
    STA.b $0C

    LDA.w Manta_PuffSlotBit, X : AND.b $0B : BEQ .emit_far
      .emit_puff_near
      TYA : ASL A : TAX
      JSR Manta_PuffNearLink
      BCC .emit_far_w
      JSR .queue_reg_b
      BRA .next
    .emit_far
    TYA : ASL A : TAX
    REP #$20
    LDA.l Manta_PuffX, X : STA.b $00
    LDA.l Manta_PuffY, X : STA.b $02
    SEP #$20
    .emit_far_w
    JSR Manta_EmitWorld16
    .next
    INY : CPY.b #$06 : BCS + : BRL .loop : +

  ; Pass 2: layered cloud dome (3/3 -> +2 inner cumulus), thinning center wisp (2/3 -> +1),
  ; and Recover early condensation flickering wisp (Timer 30..23). 1/3 -> 0 extra.
  LDA.b $1A : LSR #3 : AND.b #$03 : STA.b $0E
  LDY.b #$00
  .oloop
    TYX
    LDA.l Manta_State, X : CMP.b #!MState_Dead : BEQ .onext_tr
    CMP.b #!MState_Dive : BEQ .onext_tr ; dive keeps 3 tracked puffs only (<= 34 slivers/line)
    LDA.l Manta_PuffMask, X : BNE + : .onext_tr : BRL .onext : +
    AND.b #$07 : TAX : LDA.w Manta_PuffCountTab, X : STA.b $0F
    TYX
    LDA.l Manta_State, X : CMP.b #!MState_Recover : BNE .full_density
      LDA.l Manta_Timer, X : CMP.b #15 : BCC .full_density
      CMP.b #23 : BCC .onext_tr
      LDA.b $1A : AND.b #$02 : BEQ .onext_tr ; 30..23: 2f/2f flickering condensation wisp
      BRA .two_puffs
    .full_density
    LDA.b $0F : CMP.b #$02 : BCC .onext_tr
    BNE .heavy_dome
      .two_puffs
      ; 2/3 puffs (or early Recover wisp): 1 thinning center wisp
      LDA.b #!MTile_PuffPull : STA.b $08
      LDA.b $1A : AND.b #$04 : ASL #4 : ORA.b #!MProp_Gale : STA.b $0C
      STZ.b $04 : STZ.b $05
      JSR .emit_owner_off
      BRA .onext
    .heavy_dome
    ; 3/3 puffs: +2 overlapping inner cumulus puffs at (±5, face_Y)
    LDA.b $0A : EOR.b #$02 : STA.b $08
    LDA.b $1A : AND.b #$10 : ASL #2 : ORA.b #!MProp_Gale : STA.b $0C
    LDX.b $0E
    LDA.w Manta_DomeCrownDX, X : STA.b $04
    LDA.w Manta_DomeCrownDY, X : STA.b $05
    JSR .emit_owner_off
    ; Billow sits at (+2*BillowDX, +2) relative to Crown ($00/$02 kept intact by emit).
    LDA.b $1A : AND.b #$08 : ASL #3 : ORA.b #!MProp_Gale|$80 : STA.b $0C
    LDX.b $0E
    LDA.w Manta_DomeBillowDX, X : ASL A ; 8..12, Carry clear
    REP #$20
    AND.w #$00FF : ADC.b $00 : STA.b $00
    INC.b $02 : INC.b $02
    SEP #$20
    JSR .emit_world
    .onext
    INY : CPY.b #$02 : BCS + : BRL .oloop : +
  PLY : PLX
  RTS

  ; Sets bit X ($01 Mother, $02 Gale) in $0B if owner's face center is within |dx|<56, |dy|<68 of Link.
  .chk_near_owner
  LDA.l Manta_State, X : CMP.b #!MState_Dead : BEQ .cno_done
  LDA.l Manta_PuffMask, X : BEQ .cno_done
  PHX
  TXA : ASL A : TAX
  REP #$20
  LDA.l Manta_X, X : SEC : SBC.b $22
  CLC : ADC.w #47 : CMP.w #111 : BCS .cno_far
  LDA.l Manta_Y, X : SEC : SBC.b $20
  CLC : ADC.w #33
  CPX.b #$00 : BEQ + : CLC : ADC.w #12 : +
  CMP.w #135 : BCS .cno_far
  SEP #$20
  PLX
  LDA.w Manta_PuffSlotBit, X : TSB.b $0B
  RTS
  .cno_far
  SEP #$20
  PLX
  .cno_done
  RTS

  .emit_owner_off
  TYX
  LDA.w Manta_FaceOffY, X : CLC : ADC.b $05 : STA.b $05
  TYA : ASL A : TAX
  REP #$20
  LDA.b $04 : JSR Manta_DrawSext8
  CLC : ADC.l Manta_X, X : STA.b $00
  LDA.b $05 : AND.w #$00FF : ORA.w #$FF00 ; face_Y + dome DY is always negative (-24..-8)
  CLC : ADC.l Manta_Y, X : STA.b $02
  SEP #$20
  .emit_world
  TYX
  LDA.w Manta_PuffSlotBit, X : AND.b $0B : BEQ .emit_reg_a
  JSR Manta_PointNearLink
  BCC .emit_reg_a
  .queue_reg_b
    LDA.l !D8Fx_BehindCache : AND.b #$03 : TAX
    LDA.l !D8Fx_RegBPuffCnt : CMP.w .regb_cap, X : BCS .emit_reg_a
    TAX
    LDA.b #$02 : STA.b $09
    REP #$20
    LDA.b $00 : SEC : SBC.w #8 : SEC : SBC.b $E2 : STA.b $04
    LDA.b $02 : SEC : SBC.w #8 : SEC : SBC.b $E8 : STA.b $06
    JSR Manta_ClipAndExt_M16 : BCC .skip_emit
    STA.l !D8Fx_RegBPuffE, X
    TXA : INC A : STA.l !D8Fx_RegBPuffCnt
    ASL #2 : TAX
    LDA.b $04 : STA.l !D8Fx_RegBPuffOam-4, X
    LDA.b $06 : STA.l !D8Fx_RegBPuffOam-3, X
    LDA.b $08 : STA.l !D8Fx_RegBPuffOam-2, X
    LDA.b $0C : STA.l !D8Fx_RegBPuffOam-1, X
    .skip_emit
    RTS
  .regb_cap : db 10, 10, 1, 4
  .emit_reg_a
  JMP Manta_EmitWorld16
}

; X = puff index * 2. Carry set = puff overlaps Link's body/reach. Also loads $00/$02.
Manta_PuffNearLink:
{
  REP #$20
  LDA.l Manta_PuffX, X : STA.b $00
  LDA.l Manta_PuffY, X : STA.b $02
}
; $00/$02 = world point (16-bit). Out: Carry set if near Link. M=8 in/out; A changed, X/Y kept.
Manta_PointNearLink:
{
  REP #$20
  LDA.b $00 : SEC : SBC.b $22 : CLC : ADC.w #12 : CMP.w #42 : BCS .no
  LDA.b $02 : SEC : SBC.b $20 : CLC : ADC.w #12 : CMP.w #46 : BCS .no
  SEP #$20 : SEC : RTS
  .no
  SEP #$20 : CLC : RTS
}

; A = region-B slots left after the carrier. Flushes queued puffs over Link
; directly into Region B without re-running Manta_DrawPuffsPass (Bank $75). M=8 X=8.
Manta_DrawPuffsBehindLink:
  JSL Manta_DrawPuffsBehindLink_Long|$800000
  RTS
; Hides unused OAM slots [$0D .. A-1] with $F0. Entry: M=8 X=8, A = slot cap.
Manta_HideTailOam:
{
  ASL #2 : STA.b $00
  LDA.b $0D : ASL #2 : INC A : TAY
  LDA.b #$F0
  .hide_chk
    CPY.b $00 : BCS .done
    STA.b ($90), Y
    INY #4
    BRA .hide_chk
  .done
  RTS
}

Manta_DrawActiveOrbs:
{
  LDA.l Manta_OrbState+0 : ORA.l Manta_OrbState+1 : ORA.l Manta_OrbState+2 : BNE + : RTS : +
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
        ; Fired Mirror light: radiant white-cyan leading tip pulsing $A8/$8B every 2f.
        LDA.b $1A : AND.b #$02 : BEQ .tip_a
          LDA.b #!MTile_OrbRefl : BRA .tip_t
        .tip_a
        LDA.b #!MTile_StrikeFlash
        .tip_t
        STA.b $08
        LDA.b $1A : AND.b #$02 : ASL #6 : ORA.b #!MProp_Strike : BRA .prop_ok
      +
      LDA.b #!MTile_OrbRefl : STA.b $08
      LDA.b #!MProp_Draft
    .prop_ok
    STA.b $0C
    TYA : ASL A : TAX
    REP #$20
    LDA.l Manta_OrbX, X : STA.b $00
    LDA.l Manta_OrbY, X : STA.b $02
    SEP #$20
    JSR Manta_EmitWorld16
    .next
    INY : CPY.b #$03 : BCC .loop
  PLY : PLX
  RTS
}

Manta_DrawActiveDrafts:
{
  LDA.l Manta_DraftTmr+0 : ORA.l Manta_DraftTmr+1 : BNE + : RTS : +
  PHX : PHY
  LDY.b #$00
  .loop
    TYX
    LDA.l Manta_DraftTmr, X : BEQ .next
    LDA.b #!MTile_WingDraft : STA.b $08
    LDA.b $1A : AND.b #$08 : ASL #3 : ORA.b #!MProp_Draft : STA.b $0C
    TYA : ASL A : TAX
    REP #$20
    LDA.l Manta_DraftX, X : STA.b $00
    LDA.l Manta_DraftY, X : STA.b $02
    SEP #$20
    JSR Manta_EmitWorld16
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
    LDA.w Manta_SancDX, X : JSR Manta_DrawSext8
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

; Viewport clip ($04/$06 = screen pos, $09 = size bit). Entry M=16 -> Exit M=8, Carry set + A = ext. Preserves X/Y.
Manta_ClipAndExt_M16:
{
  LDA.b $06 : CLC : ADC.w #$0010 : CMP.w #$0100 : BCS .clip
  LDA.b $04
  CMP.w #$0100 : BCC .x_pos
  CMP.w #$FFF1 : BCC .clip
    SEP #$20 : LDA.b $09 : INC A : SEC : RTS
  .x_pos
    SEP #$20 : LDA.b $09 : SEC : RTS
  .clip
  SEP #$20 : CLC : RTS
}

; Writes one 16x16 OAM sprite using $04,$05=screenX, $06,$07=screenY, $08=chr, $0C=props, $0D=slot.
; Increments $0D if slot < !Manta_OamSlots (32). Preserves X/Y.
Manta_EmitOamSized_Long:
  JSR Manta_EmitOamSized
  RTL
Manta_EmitOam16:
  LDA.b #$02 : STA.b $09
; $09 = OAM size bit ($00 = 8x8, $02 = 16x16). (Falls through.)
Manta_EmitOamSized:
  LDA.b $0D : CMP.b #!Manta_OamSlots : BCC + : RTS : +
  REP #$20
  BRA Manta_EmitOamSized_M16

; $00/$02 = world center (16b), $08 = tile, $0C = props. M=8 in/out, preserves Y.
Manta_EmitWorld16:
  LDA.b $0D : CMP.b #!Manta_OamSlots : BCC + : RTS : +
  LDA.b #$02 : STA.b $09
  REP #$20
  LDA.b $00 : SEC : SBC.w #8 : SEC : SBC.b $E2 : STA.b $04
  LDA.b $02 : SEC : SBC.w #8 : SEC : SBC.b $E8 : STA.b $06
; Entry with M=16 ($04/$06 set, $09 set, $0D < 32 verified). Returns M=8; preserves X/Y.
Manta_EmitOamSized_M16:
{
  JSR Manta_ClipAndExt_M16 : BCS + : RTS : +
  PHY
  LDY.b $0D
  STA.b ($92), Y
  TYA : ASL #2 : TAY
  LDA.b $04 : STA.b ($90), Y : INY
  LDA.b $06 : STA.b ($90), Y : INY
  LDA.b $08 : STA.b ($90), Y : INY
  LDA.b $0C : STA.b ($90), Y
  INC.b $0D
  PLY
  RTS
}

; Geometry, pose, orbit and deck tables live in d8_boss_tables.asm (core slot $2EB800).
