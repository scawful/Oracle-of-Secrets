; =========================================================
; Lyra Sea Zora temple ($90): Sea Zora $B8 draws the River Zora front
; from sheet E7 (cells C0/C2), as the D4 refuge River witness does.
; The map must load sprite set $8E ([4B,49,4C,74]) so E7 sits in slot 4.
; Behaviour and dialogue stay the vanilla Sea Zora ($1A4/$1A5/$1A6).
; Included right after d4_pressure_warden.asm (same bank: JMP D4Zora_DrawEntries).
; M/X=8 in and out.
; =========================================================

LyraTempleZora_IsActor:
{
  LDA.b INDOORS : BNE .no
  LDA.b OWSCR : CMP.b #$90 : BNE .no
  LDA.w SprSubtype, X : BNE .no
  SEC : RTL
  .no
  CLC : RTL
}

LyraTempleZora_Draw:
{
  PHB : PHK : PLB
  ; Area loads and hourly TimeSystem transitions rebuild SP3/SP4; rebind both
  ; rows in active gameplay whenever TimeState.Hours changes (bit 7 keeps hr 0 != 0).
  LDA.l TimeState.Hours : ORA.b #$80 : CMP.w SprMiscA, X : BEQ .draw
  JSL Sprite_CheckActive : BCC .draw
  JSR LyraTempleZora_LoadPalettes
  LDA.l TimeState.Hours : ORA.b #$80 : STA.w SprMiscA, X
  .draw
  JSR LyraTempleZora_DrawRiver
  PLB : RTL
}

; D4Refuge_DrawRiver pieces moved 8 px right (X $00) so the body sits on
; the vanilla Sprite_DrawShadow that Sprite_Zora_Long draws after us.
LyraTempleZora_DrawRiver:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    SEC
    RTS
  .on_screen
  LDA.b #$0C : JSL OAM_AllocateFromRegionA
  LDA.b $05 : PHA
  JSR .draw_entries
  PLA : STA.b $05
  CLC
  RTS
  .draw_entries
  PHX
  LDA.b #$02 : STA $0D
  REP #$20
  LDA.w #.pieces : STA $06
  SEP #$20
  PHK : PLA : STA $08
  JMP D4Zora_DrawEntries
  .pieces
  db $00, $F0, $C0, $37
  db $00, $F8, $C2, $39
}

; Only the two rows the River front uses (props $37 = row 3, $39 = row 4),
; routed through LoadDayNightPaletteEffect for outdoor dusk/night parity.
LyraTempleZora_LoadPalettes:
{
  PHP : PHB
  SEP #$30
  LDA.b #$00 : PHA : PLB
  REP #$30
  PHX : PHY
  LDY.w #$000C
  .next
    PHY
    TYX : LDA.l D4Zora_Palette_protector_head, X : PHA
    TYA : CLC : ADC.w #$0162 : TAX    ; SP3[1..7] = $0162..$016E ($7EC462..$7EC46E)
    PLA
    JSL LoadDayNightPaletteEffect
    REP #$30
    TAY                               ; Y = tinted head color
    LDA $01,S : TAX                   ; X = idx
    TYA
    STA.l $7EC662, X
    LDA.l D4Zora_Palette_protector_body, X : PHA
    TXA : CLC : ADC.w #$0182 : TAX    ; SP4[1..7] = $0182..$018E ($7EC482..$7EC48E)
    PLA
    JSL LoadDayNightPaletteEffect
    REP #$30
    PLX
    STA.l $7EC682, X
    TXY
    DEY : DEY : BPL .next
  PLY : PLX
  SEP #$20
  INC.b $15
  PLB : PLP
  RTS
}
