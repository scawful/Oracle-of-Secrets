; =========================================================
; Twin Cloud Mantas helpers in the bank $73 boss slot (after BossFx; the D8
; slots in bank $2E and the D8 part of bank $6B are full). JSL from
; Sprites/Bosses/d8_boss_draw.asm through the |$800000 mirror.
; =========================================================

; Orbs a Manta fires at the rider on its own back fly in its frame: each frame
; they move with it by its carry delta (the director has moved it, the ride
; physics has not yet stored its previous position), as Link standing on it
; does. An orb dropped on a rider (Manta_OrbSpawnPoint_Long) then falls onto
; where he stands, not onto where he stood: he sidesteps it, or faces up with
; the Mirror Shield. Called first thing in Manta_UpdateOrbs. M=8 X=8, any DBR;
; A, X, Y and P kept.
Manta_CarryRiderOrbs_Long:
{
  PHP : PHA : PHX : PHY
  SEP #$30
  JSR Manta_GustOrbs
  LDA.l Manta_RideState : DEC A : CMP.b #$02 : BCS .out ; A = carrier 0 Mother / 1 Gale
  STA.b $0E
  ASL A : TAX                          ; X = carrier word offset (Manta_X/Y)
  REP #$20
  LDA.l Manta_X, X : STA.b $0A
  LDA.l Manta_Y, X : STA.b $0C
  TXA : ASL A : TAX                    ; X = carrier offset in the prev X/Y pairs
  LDA.b $0A : SEC : SBC.l Manta_MotherPrevX, X : STA.b $0A ; dx this frame
  LDA.b $0C : SEC : SBC.l Manta_MotherPrevY, X : STA.b $0C ; dy this frame
  SEP #$20
  LDY.b #$02
  .orb
    TYX
    LDA.l Manta_OrbState, X : CMP.b #$01 : BNE .next
    LDA.l Manta_OrbOwner, X : AND.b #$01 : CMP.b $0E : BNE .next
    TYA : ASL A : TAX
    REP #$20
    LDA.l Manta_OrbX, X : CLC : ADC.b $0A : STA.l Manta_OrbX, X
    LDA.l Manta_OrbY, X : CLC : ADC.b $0C : STA.l Manta_OrbY, X
    SEP #$20
    .next
    DEY : BPL .orb
  .out
  SEP #$30
  PLY : PLX : PLA : PLP
  RTL
}

; Replaces the per-frame "RideState = 0" before the ride checks. Remembers the
; carrier Link stood on (Manta_AirFrom) so a Cape jump keeps its motion; the
; pad (3) clears it, open sky (0) leaves it. M=8; A = 0 on exit, X/Y kept.
Manta_RideReset_Long:
{
  LDA.l Manta_RideState : BEQ .free
  CMP.b #$03 : BCC + : LDA.b #$00 : +
  STA.l Manta_AirFrom
  .free
  LDA.b #$00 : STA.l Manta_RideState
  RTL
}

; Link in the air (Cape jump/glide, pad updraft): he moves with the Manta he
; jumped from (her carry delta this frame, as when he stands on her), unless she
; is down or the Mother is parked off screen; the D-pad steers him off her.
; Then the floor patch follows him (Manta_WriteGroundBlock). M=8 X=8 on entry
; and exit; scratch $0A/$0C.
Manta_AirCarry_Long:
{
  PHP : SEP #$30 : PHX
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
  LDA.b $0A : SEC : SBC.l Manta_MotherPrevX, X : CLC : ADC.b $22 : STA.b $22
  LDA.b $0C : SEC : SBC.l Manta_MotherPrevY, X : CLC : ADC.b $20 : STA.b $20
  .floor
  SEP #$30
  PLX : PLP
  JML Manta_WriteGroundBlock
}

; Mini contact with Link's body center ($22+8, $20+12): |dx|,|dy| < 12. A mini
; in the first 24 of its 90 circling frames has just been sent from under Link's
; carrier and is not clear of her yet: launch grace, no contact. Called from
; Manta_MiniCheckHits with M=16, DBR=$7E, Y = mini index, $00/$02 = mini X/Y.
; Carry set = contact. Exit M=8 or 16 (the caller sets it); X/Y kept.
Manta_MiniContact_Long:
{
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.b $00 : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #12 : BCS .no
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.b $02 : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #12 : BCS .no
  SEP #$20
  LDA.w Manta_MiniState, Y : CMP.b #$01 : BNE .yes ; !MiniSt_Circle
  LDA.w Manta_MiniTimer, Y : CMP.b #66 : BCS .no   ; timer counts 90 -> 0
  .yes
  SEC
  RTL
  .no
  CLC
  RTL
}

; Gust Jar inhaling ($0273 == 1): a falling orb in front of the jar (the same
; 104x44 cone as the puffs and minis, from Link's centre $22+8/$20+12) is pulled
; 3 px/f toward the nozzle and swallowed within 24 px, before the orb moves and
; checks its hit this frame. Called from Manta_CarryRiderOrbs_Long, M=8 X=8,
; any DBR; A/X/Y and $00-$07 changed.
Manta_GustOrbs:
{
  LDA.l $7E0273 : CMP.b #$01 : BEQ + : RTS : +
  LDY.b #$02
  .orb
    TYX
    LDA.l Manta_OrbState, X : CMP.b #$01 : BEQ + : BRL .next : +
    TYA : ASL A : TAX
    REP #$20
    LDA.l Manta_OrbX, X : SEC : SBC.b $22 : SEC : SBC.w #$0008 : STA.b $00
    LDA.l Manta_OrbY, X : SEC : SBC.b $20 : SEC : SBC.w #$000C : STA.b $02
    ; $04 = distance ahead of the jar, $06 = distance to the side
    LDA.l $7E0277 : AND.w #$0006 : CMP.w #$0004 : BCS .horiz
      PHA : LDA.b $00 : STA.b $06 : LDA.b $02 : STA.b $04 : PLA
      BEQ .neg                          ; 0 = up: ahead is -dy
      BRA .cone
    .horiz
      PHA : LDA.b $02 : STA.b $06 : LDA.b $00 : STA.b $04 : PLA
      CMP.w #$0004 : BNE .cone          ; 6 = right: ahead is +dx
    .neg
      LDA.b $04 : EOR.w #$FFFF : INC A : STA.b $04
    .cone
    LDA.b $04 : CLC : ADC.w #$0008 : BMI .out16 : CMP.w #113 : BCS .out16
    LDA.b $06 : BPL + : EOR.w #$FFFF : INC A : + : CMP.w #45 : BCS .out16
    LDA.b $00 : BPL + : EOR.w #$FFFF : INC A : + : CMP.w #24 : BCS .pull
    LDA.b $02 : BPL + : EOR.w #$FFFF : INC A : + : CMP.w #24 : BCS .pull
      SEP #$20
      TYX
      LDA.b #$00 : STA.l Manta_OrbState, X
      LDA.b #$05 : STA.l $7E012E          ; the pop of a burst puff
      BRA .next
    .out16
    BRL .next16
    .pull
    LDA.b $00 : JSR .toward : CLC : ADC.l Manta_OrbX, X : STA.l Manta_OrbX, X
    LDA.b $02 : JSR .toward : CLC : ADC.l Manta_OrbY, X : STA.l Manta_OrbY, X
    .next16
    SEP #$20
    .next
    DEY : BMI .done : BRL .orb
  .done
  RTS

  ; M=16. A = orb minus Link; out A = step toward Link, at most 3 px.
  .toward
  BMI .tneg
    CMP.w #3 : BCC + : LDA.w #3 : +
    EOR.w #$FFFF : INC A
    RTS
  .tneg
    EOR.w #$FFFF : INC A
    CMP.w #3 : BCC + : LDA.w #3 : +
    RTS
}

; (Moved from d8_boss_ground.asm: the D8 part of bank $6B is full.)
; Entry M=8 X=8, A = manta (0 Mother, 1 Gale), X = manta. Exit: carry set =
; may charge an orb now; on clear, Manta_Timer,X is set to wait 30 f. X kept.
Manta_MayCharge_Long:
{
  PHA
  LDA.l Manta_Phase2 : BEQ +
    ; Storm: no new orb while a strike or the vortex is on (one demand at a time).
    LDA.l Manta_VortexTmr : ORA.l Manta_BoltTmr : BEQ .yes
    PLA : BRA .no
  +
  PLA : BNE .gale
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BCC .yes2
  BRA .no
  .gale
  LDA.l Manta_MPat : CMP.b #!MPat_Exit : BCS .yes2
  .no
  LDA.b #30 : STA.l Manta_Timer, X
  CLC
  RTL
  .yes
  PLA
  .yes2
  SEC
  RTL
}

; Link over open sky (from Manta_UpdateRidePhysics; M=8, X = boss slot, DBR as
; the boss code). Before combat (arrival) he is set down on the Mother's back.
; In combat the patch under him is pit again and the native pit fall (1 heart)
; takes him, unless the Manta he last stood on (Manta_AirFrom) has just been
; finished under him: then the patch stays solid and the survivor flies to him
; (4 px/f, over the director) until her ride check picks him up. X kept.
Manta_OpenSky_Long:
{
  LDA.w SprAction, X : CMP.b #!MACT_Combat : BEQ .combat
    REP #$20
    LDA.l Manta_X+0 : SEC : SBC.w #$0008 : STA.b $22
    LDA.l Manta_Y+0 : SEC : SBC.w #$0010 : STA.b $20
    SEP #$20
    JML Manta_WriteGroundBlock
  .combat
  PHX
  LDA.l Manta_AirFrom : DEC A : CMP.b #$02 : BCS .out
  TAX
  LDA.l Manta_HP, X : BNE .out          ; carrier still up: a real miss
  TXA : EOR.b #$01 : TAX
  LDA.l Manta_HP, X : BEQ .out          ; no survivor
  TXA : ASL A : TAX
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.l Manta_X, X : JSR .step
  CLC : ADC.l Manta_X, X : STA.l Manta_X, X
  LDA.b $20 : CLC : ADC.w #$0010 : SEC : SBC.l Manta_Y, X : JSR .step
  CLC : ADC.l Manta_Y, X : STA.l Manta_Y, X
  SEP #$20
  PLX
  JML Manta_WriteGroundBlock
  .out
  PLX
  RTL

  ; M=16. A = target minus position; out A = that, clamped to +-4.
  .step
  BMI .sneg
    CMP.w #5 : BCC + : LDA.w #4 : +
    RTS
  .sneg
    CMP.w #-4 : BCS + : LDA.w #-4 : +
    RTS
}
