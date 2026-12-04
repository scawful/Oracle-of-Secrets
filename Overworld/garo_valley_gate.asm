; The two western approaches share parent $B2. Only the southern physical
; page has the cracked block. Its four authored tiles close the whole pass.
!GaroGate_Event = LyraCurrentTailFlags+$1A ; physical $BA's existing event byte
!GaroGate_Broken = $20
!GaroGate_TL = $1890 ; parent grid (8,49), two bytes per Tile16
!GaroGate_TR = $1892
!GaroGate_BL = $1910
!GaroGate_BR = $1912
!GaroGate_Path = $188E ; use the actual neighboring ground, including resident remap

GaroValleyGate_FrameTick:
{
  ; LinkMain_FrameHook saves full A/X/Y/DB. Its direct page is zero.
  LDA.b $10 : CMP.b #$09 : BNE .idle
  LDA.b $1B : ORA.b $11 : ORA.b $14 : BNE .idle
  LDA.b $8A : CMP.b #$B2 : BNE .idle
  LDA.l $7E0700 : AND.b #$7E : CMP.b #$74 : BNE .idle
  BRA .inspect
.idle
  RTL
.wide_idle
  SEP #$20
  RTL
.inspect
  REP #$20
  LDA.l $7E2000+!GaroGate_TL : CMP.l $7E2000+!GaroGate_Path : BEQ .wide_idle
  ; Only draw while visible. An offscreen stripe wraps on the PPU tilemap.
  LDA.w #$04A0 : SEC : SBC.b $E2 : CMP.w #$0120 : BCS .wide_idle
  LDA.w #$0F30 : SEC : SBC.b $E8 : CMP.w #$0100 : BCS .wide_idle
  SEP #$20
  LDA.l !GaroGate_Event : BIT.b #!GaroGate_Broken : BNE .open
  LDA.l Goron_RollState : CMP.b #$03 : BNE .idle
  LDA.l Goron_RollDir : CMP.b #$06 : BNE .idle ; facing east
  REP #$20
  LDA.b $22 : SEC : SBC.w #$046D : CMP.w #$000B : BCS .wide_idle
  LDA.b $20 : SEC : SBC.w #$0EFD : CMP.w #$0024 : BCS .wide_idle
  SEP #$20
  LDA.l !GaroGate_Event : ORA.b #!GaroGate_Broken : STA.l !GaroGate_Event
  LDA.b #$1F : STA.w $012F
.open
  PHP : REP #$30 : PHX : PHY : PHB : PHD
  PEA.w $0000 : PLB : PLB
  PEA.w $0000 : PLD
  LDX.b $00 : PHX : LDX.b $02 : PHX : LDX.b $0C : PHX
  LDA.l $7E2000+!GaroGate_Path : LDX.w #!GaroGate_TL : JSL Overworld_DrawMap16_Persist
  REP #$30 : LDA.l $7E2000+!GaroGate_Path : LDX.w #!GaroGate_TR : JSL Overworld_DrawMap16_Persist
  REP #$30 : LDA.l $7E2000+!GaroGate_Path : LDX.w #!GaroGate_BL : JSL Overworld_DrawMap16_Persist
  REP #$30 : LDA.l $7E2000+!GaroGate_Path : LDX.w #!GaroGate_BR : JSL Overworld_DrawMap16_Persist
  REP #$30 : PLX : STX.b $0C : PLX : STX.b $02 : PLX : STX.b $00
  PLD : PLB : PLY : PLX : PLP
  LDA.b #$01 : STA.b $14
  RTL
}
