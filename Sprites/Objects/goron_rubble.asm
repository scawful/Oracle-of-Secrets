; Placed dungeon barriers using the $B7 sprite properties and its per-visit
; persistence slot. Runs in the Goron bank, whose DBR cannot address low WRAM.
Sprite_DungeonBarrier_Long:
{
  LDA.b $1B : BEQ .web
  LDA.w SprSubtype,X : CMP.b #!Sub_GoronRubble : BEQ .rubble
  CMP.b #!Sub_OreWagonRubble : BNE .web
.rubble
  ; Room $BB owns the vanilla Blind maiden entry for every $B7 record.
  REP #$20
  LDA.b $A0 : CMP.w #$00BB
  SEP #$20
  BNE .mine
.web
  JML Sprite_DungeonWeb_Long
.mine
  PHB : LDA.b #$00 : PHA : PLB
  LDA.w SprSubtype,X : CMP.b #!Sub_OreWagonRubble : BNE .draw
  REP #$20
  LDA.b $A0 : CMP.w #$0099
  SEP #$20
  BNE .draw
  LDA.w $0403 : BIT.b #(GoronOreExpressFlag>>8) : BEQ .draw
  STZ.w SprState,X
  BRA .done
.draw
  JSL Sprite_PrepOamCoord : BCS .done
  JSL Sprite_OAM_AllocateDeferToPlayer
  ; Two overlapping 16px stones and an 8px chip form a low, uneven pile.
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0003 : STA.b $04
  LDA.b $02 : CLC : ADC.w #$0003 : STA.b $06
  SEP #$20
  LDY.b #$00 : LDA.b #$02 : JSR Goron_DrawStone
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0004 : STA.b $04
  LDA.b $02 : DEC #2 : STA.b $06
  SEP #$20
  LDY.b #$04 : LDA.b #$02 : JSR Goron_DrawStone
  REP #$20
  LDA.b $00 : CLC : ADC.w #$000C : STA.b $04
  LDA.b $02 : CLC : ADC.w #$0009 : STA.b $06
  SEP #$20
  LDY.b #$08 : LDA.b #$00 : JSR Goron_DrawStone
  JSL Sprite_CheckActive : BCC .done
  LDA.w SprFloor,X : CMP.b $EE : BNE .done
  JSL Sprite_PlayerCantPassThrough
.done
  PLB : RTL
}

; A live linked pile replaces the old wheel marker and intercepts strikes
; on the wagon. Keep X (cart or player handler) and Y (scanned sprite).
Goron_FindBerthRubble:
{
  PHX : LDX.b #$0F
.loop
  LDA.w SprState,X : CMP.b #$09 : BNE .next
  LDA.w SprType,X : CMP.b #Sprite_DungeonWeb : BNE .next
  LDA.w SprSubtype,X : CMP.b #!Sub_OreWagonRubble : BEQ .found
.next
  DEX : BPL .loop
  PLX : CLC : RTS
.found
  PLX : SEC : RTS
}

; Called after the same-floor punch point hit on slot Y. The roll uses the
; same scanner, so require the active punch window and grounded punch mode.
Goron_StrikeRubble:
{
  LDA.b $1B : BNE + : RTS : +
  REP #$20
  LDA.b $A0 : CMP.w #$00BB
  SEP #$20
  BNE + : RTS : +
  LDA.l Goron_RollState : BEQ + : RTS : +
  LDA.l Goron_PunchTimer : CMP.b #$04 : BCC .done
  CMP.b #$08 : BCS .done
  LDA.w SprSubtype,Y : CMP.b #!Sub_GoronRubble : BEQ .ordinary
  CMP.b #!Sub_OreWagonRubble : BNE .done
  REP #$20
  LDA.b $A0 : CMP.w #$0099
  SEP #$20
  BNE .ordinary
  PHX : LDX.b #$0F
.wagon
  LDA.w SprState,X : CMP.b #$09 : BNE .next
  LDA.w SprType,X : CMP.b #$A3 : BNE .next
  LDA.w SprSubtype,X : CMP.b #!OreWagonTrack : BNE .next
  LDA.b #!OreWagonLoose : STA.w SprMiscG,X
.next
  DEX : BPL .wagon
  PLX : BRA .shatter
.ordinary
  ; The mask helper uses $00..$03. Preserve the punch point for other slots.
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA
  SEP #$20
  PHY : PHX : TYX : JSL DungeonWeb_MarkBurnedLong : PLX : PLY
  REP #$20
  PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
.shatter
  ; Transmute in place. Vanilla $EC death dispatch creates the four-piece
  ; rock garnish at this actor's world position and releases its sprite slot.
  LDA.b #$EC : STA.w SprType,Y
  LDA.b #$01 : STA.w SprMiscB,Y
  LDA.b #$0C : STA.w $0F50,Y
  LDA.b #$1F : STA.w SprTimerA,Y
  LDA.b #$06 : STA.w SprState,Y
  LDA.b #$1F : STA.w $012E ; native thrown-stone break on SFX2
.done
  RTS
}
