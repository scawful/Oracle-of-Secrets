; ==============================================================================
; D6 Goron Mines crew: Foreman + 3-Goron rescue (beat 20, decisions.org
; 2026-11-24 item 5). Bank $79 sprite overflow; called by Sprites/NPCs/goron.asm
; and Sprites/Objects/mineswitch.asm. State: D6CrewFlags ($7EF448, Core/sram.asm).
;   Trapped crew:  $87 Quarry Brakeman, $B9 Lift Engineer, $D7 Blast Veteran.
;                  Talking (approved $02C3) frees him; he leaves on the next load.
;   Returned crew: $98 subtype $04 / $06 / $02 appear once their bit is set.
;   Hub lever:     $98 Mineswitch ch3 appears with the Brakeman.
; All routines use long WRAM addressing and never PHK : PLB.
; ==============================================================================

; ------------------------------------------------------------------------------
; D6 indoor crew Main hook ($98 Foreman / returned crew, trapped crew rooms).
; Entry: M=8, X=8, X=sprite slot. Reuses KalyxoGoron Slot 2 draw + idle/eager
; vertical bob (SprMiscC) with zero Slot 1 NMI DMA interference.
; ------------------------------------------------------------------------------
GoronCast_D6CrewMainHook:
{
  PHB : PEA.w $0000 : PLB : PLB
  SEP #$30

  STZ.w SprFrame, X
  LDA.l Crystals : AND.b #!Crystal_D6_GoronMines : BNE .calm_bob
  LDA.l $7E02B2 : CMP.b #$0B : BEQ .fast_bob
  LDA.l Hammer : BEQ .calm_bob
.fast_bob
    LDA.b $1A : LSR #4 : AND.b #$01 : BRA .set_bob
.calm_bob
  LDA.b $1A : LSR #5 : AND.b #$01
.set_bob
  STA.w SprMiscC, X

  LDA.b $A0 : CMP.b #$98 : BEQ .hub
  ; Trapped crewman ($87 / $B9 / $D7 / $D9): his approved line is the
  ; rescue. Hearing it frees him; on the next room load he is back in $98.
  LDA.b #!D6Msg_CrewRescued&$FF : LDY.b #!D6Msg_CrewRescued>>8
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing : BCC .done
  LDA.b $A0
  LDY.b #!D6Crew_F1Rescued : CMP.b #$87 : BEQ .free
  LDY.b #!D6Crew_B1Rescued : CMP.b #$B9 : BEQ .free
  LDY.b #!D6Crew_B2Rescued
.free
  TYA : AND.l D6CrewFlags : BNE .done
  TYA : ORA.l D6CrewFlags : STA.l D6CrewFlags
  LDA.b #$1B : STA.w $012F ; puzzle-solved chime, first rescue only
  BRA .done

.hub
  ; Returned crew (subtype $04/$06/$02) stand silent until their lines are
  ; approved (text pack ASK). Subtype 0 is the Foreman.
  LDA.w SprSubtype, X : BNE .done
  PHX
  LDX.b #0
  LDA.l Crystals : AND.b #!Crystal_D6_GoronMines : BNE .cleared
  LDA.w $02B2 : CMP.b #$0B : BEQ .transformed
  LDA.l Hammer : BNE .hammer
  BRA .show
.cleared
  INX : INX
.transformed
  INX : INX
.hammer
  INX : INX
.show
  REP #$20 : LDA.l .messages,X : SEP #$20
  XBA : TAY : XBA
  PLX
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing : BCC .done
  LDA.l D6CrewFlags : ORA.b #!D6Crew_CollapseSeen : STA.l D6CrewFlags
.done
  PLB : RTL
.messages
  dw !D6Msg_ForemanEntry, !D6Msg_ForemanHasHammer, !D6Msg_ForemanGoronMask, !D6Msg_ForemanCleared
}

; ------------------------------------------------------------------------------
; D6 crew visibility at room load (Sprite_Goron_Prep crew path).
; Trapped room: present until his bit is set. $98 subtype $04/$06/$02: the
; returned Brakeman / Engineer / Veteran, present once his bit is set.
; Entry: any M/X, X = slot. Out: C=1 keep, C=0 caller removes the sprite.
; Preserves A/X/Y/P(except C)/DBR.
; ------------------------------------------------------------------------------
GoronCast_D6CrewPrepVisible:
{
  PHP : PHA : PHY
  SEP #$30
  LDA.l $7E048E : CMP.b #$98 : BEQ .hub
  LDY.b #!D6Crew_F1Rescued : CMP.b #$87 : BEQ .trapped
  LDY.b #!D6Crew_B1Rescued : CMP.b #$B9 : BEQ .trapped
  LDY.b #!D6Crew_B2Rescued : CMP.b #$D7 : BNE .keep
.trapped
  TYA : AND.l D6CrewFlags : BNE .remove
  BRA .keep
.hub
  LDA.l $7E0E30, X : BEQ .keep              ; Foreman
  LDY.b #!D6Crew_F1Rescued : CMP.b #!Sub_Goron_MmKalyxo : BEQ .returned
  LDY.b #!D6Crew_B1Rescued : CMP.b #!Sub_Goron_Son      : BEQ .returned
  LDY.b #!D6Crew_B2Rescued : CMP.b #!Sub_Goron_Punching : BNE .keep
.returned
  TYA : AND.l D6CrewFlags : BEQ .remove
.keep
  PLY : PLA : PLP : SEC : RTL
.remove
  PLY : PLA : PLP : CLC : RTL
}

; ------------------------------------------------------------------------------
; $98 hub routing lever (Mineswitch $AF, channel 3) mounts beside the returned
; Brakeman: absent until the F1 rescue. Other levers/rooms unchanged.
; Entry: any M/X, X = slot. Out: C=1 keep, C=0 caller removes the sprite.
; ------------------------------------------------------------------------------
GoronCast_D6HubLeverVisible:
{
  PHP : PHA
  SEP #$20
  LDA.l $7E048F : BNE .keep
  LDA.l $7E048E : CMP.b #$98 : BNE .keep
  LDA.l $7E0E30, X : CMP.b #$03 : BNE .keep
  LDA.l D6CrewFlags : AND.b #!D6Crew_F1Rescued : BNE .keep
  PLA : PLP : CLC : RTL
.keep
  PLA : PLP : SEC : RTL
}
