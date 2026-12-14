; ==============================================================================
; D6 crew subsystem restores: real machine payoffs for D6CrewFlags bits.
; Included from Sprites/all_sprites.asm, Bank $79 sprite overflow (after
; goron_d6_crew). Intent: dungeon_intent_review_2026-12-10/D6.md item 1.
;
;   bit1 F1 Brakeman -> the express lever on $87's east apron (Mineswitch
;                       subtype !D6ExpressLever_Subtype) works. Before the
;                       rescue a hit buzzes and the lever stays off.
;   bit4 ExpressOn   -> that lever's state. Its own SRAM bit in D6CrewFlags
;                       ($7EF448), so it survives rooms, Save & Quit and death.
;                       Track 3 runs at express speed in $88/$87 while it and
;                       bit1 are both set (Sprites/Objects/minecart.asm
;                       D6Cart_ExpressSpeed).
;
; Bank $79 does not mirror low WRAM, so every RAM access here is direct page
; or long; DBR is ignored.
; ==============================================================================

; !D6ExpressLever_Subtype ($1E) lives in Core/sram.asm beside the flags.

; ------------------------------------------------------------------------------
; C=1 when the express is running: Brakeman rescued and the lever engaged.
; A clobbered; X/Y/P(M,X) preserved.
; ------------------------------------------------------------------------------
D6CrewSystems_ExpressActive:
{
  PHP
  SEP #$20
  LDA.l D6CrewFlags : AND.b #(!D6Crew_F1Rescued|!D6Crew_ExpressOn)
  CMP.b #(!D6Crew_F1Rescued|!D6Crew_ExpressOn) : BEQ .yes
  PLP : CLC : RTL
.yes
  PLP : SEC : RTL
}

; ------------------------------------------------------------------------------
; Channel 5 is the Lift Engineer's bridge track (decisions.org D6 Option 3
; crewman 2; WAVE3 "forge channel 5"). A SwitchTrack ($B0) of subtype 5 sits
; on its switch tile in the OFF position until the Engineer is freed in $B9
; (D6CrewFlags bit2), then it points the way on. There is no lever on this
; channel: the rescue is the lever, and the flag is saved, so every room load
; (stairs, death, Save & Quit) restores it. Called from the switch-track prep.
; In: X = slot (preserved). M8 on entry/exit. Clobbers A, Y preserved.
; ------------------------------------------------------------------------------
D6CrewSystems_EngineerChannelSync:
{
  PHP
  SEP #$20
  LDA.l D6CrewFlags : AND.b #!D6Crew_B1Rescued : BEQ .off
  LDA.b #$01
  BRA .store
.off
  LDA.b #$00
.store
  STA.l $7E0245 ; SwitchRam+5 (SwitchRam = $7E0240)
  PLP
  RTL
}

; ------------------------------------------------------------------------------
; Express lever prep: the lever's action and frame follow bit4.
; In: X = slot. Out: SprAction/SprFrame = 2/0 (off) or 3/1 (on). M=8 on exit.
; ------------------------------------------------------------------------------
D6CrewSystems_ExpressLeverPrep:
{
  SEP #$20
  LDA.l D6CrewFlags : AND.b #!D6Crew_ExpressOn : BEQ .off
  LDA.b #$03 : STA.l $7E0D80, X
  LDA.b #$01 : STA.l $7E0D90, X ; SprFrame
  RTL
.off
  LDA.b #$02 : STA.l $7E0D80, X
  LDA.b #$00 : STA.l $7E0D90, X ; SprFrame
  RTL
}

; ------------------------------------------------------------------------------
; An accepted hit (sword, hammer or Goron punch) on the express lever while it
; is off. Out: C=1 engaged (caller shows the on frame), C=0 refused.
; A clobbered; X/Y preserved.
; ------------------------------------------------------------------------------
D6CrewSystems_ExpressLeverOn:
{
  PHP
  SEP #$20
  LDA.l D6CrewFlags : AND.b #!D6Crew_F1Rescued : BEQ .refuse
  LDA.l D6CrewFlags : ORA.b #!D6Crew_ExpressOn : STA.l D6CrewFlags
  LDA.b #$1B : STA.l $7E012F ; puzzle-solved chime: the line runs again
  PLP : SEC : RTL
.refuse
  ; Nobody is at the brake: the lever will not hold.
  LDA.b #$3C : STA.l $7E012E ; error buzz
  PLP : CLC : RTL
}

; ------------------------------------------------------------------------------
; An accepted hit on the express lever while it is on: back to ordinary speed.
; A clobbered; X/Y/P preserved.
; ------------------------------------------------------------------------------
D6CrewSystems_ExpressLeverOff:
{
  PHP
  SEP #$20
  LDA.l D6CrewFlags : AND.b #!D6Crew_ExpressOn^$FF : STA.l D6CrewFlags
  LDA.b #$25 : STA.l $7E012F
  PLP : RTL
}
