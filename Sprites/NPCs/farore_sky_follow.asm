; OW $87 only. M/X8, DBR mirrors low WRAM (e.g. $30 from Sprite_Farore_Long), X = existing $73 slot.
; Placed in Bank $79 sprite overflow so Bank $30 keeps >512 B headroom.
; The roster coordinate merely loads the slot. Never draw it as a position.
; SpritePrep_ResetProperties clears MiscA (count), B (cursor), C (direction)
; and D (stride). The vanilla follower owns the trail whenever F3CC is set.
; Use only 16 of its 20 samples, never its read/write indices or saved ID.
SkyFarore_Frame:
{
  LDA.l $7EF3CC : BEQ .available
    STZ.w SprMiscA,X
    RTL
.available
  LDA.b $10 : CMP.b #$09 : BNE .draw
  JSL Sprite_CheckActive : BCC .draw
if defined("CUTSCENE_DIRECTOR_DEFINED")
  LDA.l CsDir_Active : BNE .draw
endif
  LDA.l Tempest_State : BNE .idle
if !DISABLE_ITEMS == 0
  ; A wall bonk pushes Link back up to seven pixels. Don't spend seven
  ; trail samples catching him as he recoils. Resume at his landing point.
  LDA.l TapRoll_State : CMP.b #$04 : BEQ .idle
endif
  LDA.b $5D : ORA.b $5B : BNE .idle
  LDA.b $24 : BEQ .walk
  CMP.b #$F0 : BCC .idle
.walk
  JSR SkyFarore_Record
  BCS .draw
.idle
  JSR SkyFarore_Rest
.draw
  LDA.w SprMiscA,X : CMP.b #$10 : BNE .hidden
  ; Sprite dispatch cached the old position before our step. Keep the
  ; director's height intact so its hop and shadow use the same footpoint.
  LDA.w SprX,X  : STA.w $0FD8
  LDA.w SprXH,X : STA.w $0FD9
  LDA.w SprY,X  : STA.w $0FDA
  LDA.w SprYH,X : STA.w $0FDB
  JSL Farore_DrawOutdoorAndShadow_Long
  LDA.b $10 : CMP.b #$09 : BNE .hidden
  JSL Sprite_CheckActive : BCC .hidden
  JSL SkyD8Gate_FaroreMain|$800000
.hidden
  RTL
}

; Carry set for a new sample. Only actual grounded movement advances
; the trail. Take the oldest point verbatim, including turns and page wraps.
SkyFarore_Record:
{
  LDA.w SprMiscA,X : BEQ .seed
  LDY.w SprMiscB,X
  LDA.w $1A28,Y : STA.b $00
  LDA.w $1A3C,Y : STA.b $01
  LDA.w $1A00,Y : STA.b $02
  LDA.w $1A14,Y : STA.b $03
  REP #$20
  LDA.b $22 : SEC : SBC.b $00 : STA.b $04
  CLC : ADC.w #$0008 : CMP.w #$0011 : BCS .reset
  LDA.b $20 : SEC : SBC.b $02 : STA.b $06
  CLC : ADC.w #$0008 : CMP.w #$0011 : BCS .reset
  LDA.b $04 : ORA.b $06
  SEP #$20
  BNE .advance
  CLC : RTS
.reset
  SEP #$20
.seed
  STZ.w SprMiscA,X
  STZ.w SprMiscB,X
  STZ.w SprMiscD,X
  LDY.b #$00
  BRA .write
.advance
  TYA : INC A : AND.b #$0F : TAY
.write
  TYA : STA.w SprMiscB,X
  LDA.b $22 : STA.w $1A28,Y
  LDA.b $23 : STA.w $1A3C,Y
  LDA.b $20 : STA.w $1A00,Y
  LDA.b $21 : STA.w $1A14,Y
  LDA.b $2F : AND.b #$06 : LSR A : STA.w $1A64,Y
  LDA.w SprMiscA,X : CMP.b #$10 : BEQ .read
  INC.w SprMiscA,X
  LDA.w SprMiscA,X : CMP.b #$10 : BNE .done
.read
  TYA : INC A : AND.b #$0F : TAY
  LDA.w $1A28,Y : STA.w SprX,X
  LDA.w $1A3C,Y : STA.w SprXH,X
  LDA.w $1A00,Y : STA.w SprY,X
  LDA.w $1A14,Y : STA.w SprYH,X
  LDA.w $1A64,Y : AND.b #$03 : STA.w SprMiscC,X
  INC.w SprMiscD,X
  LDA.w SprMiscC,X : ASL : STA.b $00
  LDA.w SprMiscD,X : LSR #3 : AND.b #$01 : ORA.b $00
  PHX : TAX : LDA.l .walking,X : PLX : STA.w SprFrame,X
  STZ.w SprGfx,X
.done
  SEC : RTS
.walking
  db $03,$04, $00,$01, $07,$07, $06,$06
}

; Both positions are recorded Link origins. The player-facing helper
; adds eight to Link Y, reversing a short vertical separation. Use vanilla
; Sprite_DirectionToFaceLocation with the unshifted world point instead.
; X = actor slot, Y out = right/left/down/up. Scratch $00-01,$04-07,$0E-0F.
SkyFarore_Facing:
{
  REP #$20
  LDA.b $22 : STA.b $04
  LDA.b $20 : STA.b $06
  SEP #$20
  JSL $06EB30
  RTS
}

SkyFarore_Rest:
{
  LDA.w SprMiscA,X : CMP.b #$10 : BNE .done
  JSR SkyFarore_Facing
  PHX : TYX
  LDA.l SkyGate_FaroreDirFrame,X
  PLX : STA.w SprFrame,X
  STZ.w SprGfx,X
.done
  RTS
}

; Fresh A toward her actual position, up to one normal trail length away.
; Use signed world deltas before the vanilla direction helper (low bytes).
; No contact barrier and no screen tile or stair-specific exception.
SkyFarore_Talk:
{
  LDA.b $F6 : BPL .done
  LDA.b $5D : ORA.b $11 : BNE .done
  LDA.l Tempest_State : ORA.l SkyD8Gate_BeatPending : BNE .done
  LDA.w SprX,X : STA.b $00
  LDA.w SprXH,X : STA.b $01
  LDA.w SprY,X : STA.b $02
  LDA.w SprYH,X : STA.b $03
  REP #$20
  LDA.b $22 : SEC : SBC.b $00 : CLC : ADC.w #$001A : CMP.w #$0035 : BCS .far
  LDA.b $20 : SEC : SBC.b $02 : CLC : ADC.w #$001A : CMP.w #$0035 : BCS .far
  SEP #$20
  JSR SkyFarore_Facing
  PHX : TYX : LDA.l .toward,X : PLX
  CMP.b $2F : BNE .done
if !DISABLE_ITEMS == 0
  ; Player_Main may have armed this same A before sprite dispatch. The
  ; eight-bit roll clock can wrap while the box is open. Consume only
  ; the pending tap on confirmed talk, never a roll already in progress.
  LDA.l TapRoll_State : CMP.b #$01 : BNE .message
    LDA.b #$00 : STA.l TapRoll_State : STA.l TapRoll_Timer
.message
endif
  LDY.b #(!SkyMsg_FaroreSealed>>8)
  LDA.l SkyQuestFlags : BIT.b #!SkyQuest_D8GateOpen : BNE .open
  LDA.b #(!SkyMsg_FaroreSealed&$FF) : BRA .show
.open
  LDY.b #(!SkyMsg_FaroreOpen>>8)
  LDA.b #(!SkyMsg_FaroreOpen&$FF)
.show
  JSL Sprite_ShowMessageUnconditional
.done
  RTL
.far
  SEP #$20
  RTL
.toward
  db $04,$06,$00,$02
}
