; Syrup uses the stock $36 contact, stirring clock, trade flags and dialogue.
; The private edited project owns the two relocated day/night entries.
pushpc
assert read4($05E3F3) == $20AB4B8B && read2($05E3F7) == $E3FB, "Witch long entry moved"
org $05E3F3 ; @hook module=Sprites name=Syrup_Entry kind=jml target=Syrup_Entry protected_size=6 expected_m=8 expected_x=8
  JML Syrup_Entry
  NOP #2
assert pc() == $05E3F9

; Keep vanilla idle, collision and Y-button handoff. Its discussion routine
; is entered via an RTS jump table, so return via the original in-bank RTS.
assert read2($05E460) == $0064 && read4($05E462) == $7EF344AF
org $05E460 ; @hook module=Sprites name=Syrup_Discuss kind=jml target=Syrup_Discuss protected_size=6 expected_m=8 expected_x=8
  JML Syrup_Discuss
  NOP #2
assert pc() == $05E466

; Successful Y contact has already removed the Mushroom and set the trade bit.
assert read4($05E4F7) == $00A04BA9
org $05E4F7 ; @hook module=Sprites name=Syrup_AcceptText kind=data protected_size=4
  LDA.b #$64 : LDY.b #$02
assert pc() == $05E4FB

; The normal entrance sets room colours after InitializeTilesets returns.
assert read3($028292) == $02E0AD && read2($028295) == $5605, "Entrance palette continuation moved"
org $028292 ; @hook module=Sprites name=Syrup_EntrancePalette kind=jsl target=Syrup_EntrancePalette protected_size=5 expected_m=8 expected_x=8
  JSL Syrup_EntrancePalette
  NOP
assert pc() == $028297

; File Select ends before $59AB00. Korok graphics begin at $59C000.
org $59AB00
Syrup_Page0: incbin "Data/graphics/syrup_hut/shop-0.lz2"
Syrup_Page1: incbin "Data/graphics/syrup_hut/shop-1.lz2"
Syrup_Page2: incbin "Data/graphics/syrup_hut/shop-2.lz2"
assert pc() <= $59C000

; The global sprite-sheet spill ends at $43E000 (sheet_overrides.py).
org $43E000
Syrup_Page3: incbin "Data/graphics/syrup_hut/shop-3.lz2"
Syrup_Page4: incbin "Data/graphics/syrup_hut/shop-4.lz2"
Syrup_Page5: incbin "Data/graphics/syrup_hut/shop-5.lz2"

Syrup_Entry:
{
  PHB : PEA.w $0505 : PLB : PLB
  ; The vanilla .main returns through PLB/RTL at $05E3F9.
  PEA.w $E3F8
  LDA.b $1B : BNE .vanilla
  LDA.b $8A : CMP.b #$22 : BEQ .hut
.vanilla
  JML $05E3FB
.hut
  JSL Puffstool_EnsureVramLoaded
  LDA.l Puffstool_VramState : CMP.b #$90 : BCS .draw
  CMP.b #$01 : BNE .ai
  ; Vanilla advances its eight-step stirring clock after drawing. Alternate
  ; donor exposures use the same timing, including its random speed changes.
  LDA.w $0DC0,X : AND.b #$06 : LSR
  CMP.w SprMiscB,X : BEQ .draw
  STA.w SprMiscB,X : ORA.b #$90 : STA.l Puffstool_VramState
.draw
  JSL Sprite_OAM_AllocateDeferToPlayer
  JSL Sprite_PrepOamCoord : BCS .ai
  PHX
  LDX.b #$00 : LDY.b #$00
.piece
  REP #$20
  LDA.b $00 : CLC : ADC.l Syrup_OffsetsX,X : STA.b $06
  LDA.b $02 : CLC : ADC.l Syrup_OffsetsY,X
  PHA : CLC : ADC.w #$0010 : CMP.w #$0100 : PLA
  BCC + : LDA.w #$00F0 : +
  SEP #$20
  PHA : LDA.b $06 : STA.b ($90),Y : INY : PLA : STA.b ($90),Y : INY
  LDA.l Syrup_Characters,X : STA.b ($90),Y : INY
  LDA.l Syrup_Characters+1,X : STA.b ($90),Y : INY
  PHY : TYA : LSR #2 : DEC : TAY
  LDA.b $07 : AND.b #$01 : ORA.b #$02 : STA.b ($92),Y
  PLY : INX #2 : CPX.b #12 : BCC .piece
  PLX
.ai
  JML $05E3FE
}
Syrup_Discuss:
{
  LDA.b $1B : BNE .stock
  LDA.b $8A : CMP.b #$22 : BEQ .hut
.stock
  STZ.b $00 : LDA.l MagicPowder : JML $05E466
.hut
  LDA.l MagicPowder : CMP.b #$01 : BEQ .holding
  CMP.b #$02 : BEQ .powder
  LDA.l $7EF212 : BPL .empty
  LDA.w $0ABF : BEQ .brewing
  LDA.b #$66 : BRA .talk ; waiting inside
.brewing
  LDA.b #$65 : BRA .talk
.empty
  LDA.b #$62 : BRA .talk
.holding
  LDA.b $F0 : AND.b #$40 : BEQ .offer
  JML $05E4A7             ; vanilla contact, selected Y item and handoff
.offer
  LDA.b #$63 : BRA .talk
.powder
  LDA.l DekuVillageQuestFlags : AND.b #!DekuVillage_Cursed : BEQ .returns
  JML $05E484             ; original approved cursed-Link hint, $024C
.returns
  LDA.l SideQuestProg2 : AND.b #!SideQuest2_RanchGirl : BEQ .pinch
  LDA.l Crystals : BIT.b #!Crystal_D7_DragonShip : BNE .farore
  BIT.b #!Crystal_D6_GoronMines : BNE .coal
  BIT.b #!Crystal_D3_KalyxoCastle : BNE .salt
.pinch
  LDA.b #$67 : BRA .talk
.salt
  LDA.b #$68 : BRA .talk
.coal
  LDA.b #$69 : BRA .talk
.farore
  LDA.b #$6A
.talk
  LDY.b #$02 : JSL Sprite_ShowSolicitedMessage : JML $05E48C
}

Syrup_OffsetsX: dw -7,9,-7,9,-7,9
Syrup_OffsetsY: dw -34,-34,-18,-18,-2,-2
; The cauldron uses OBJ4 copper and brown. OBJ6 high changes with the woods palette.
Syrup_Characters: db $E0,$23,$E2,$23,$E4,$2B,$E6,$2D,$E8,$29,$EA,$29

; Full room-entry graphics load has already calculated collision from the
; original tilemap. Write only PPU graphics during the enclosing force blank.
Syrup_ShopVram:
{
  PHP : REP #$30 : PHA : PHX : PHY : PHB
  SEP #$20
  LDA.l $7E001B : BEQ .skip
  LDA.l $7E0013 : BPL .skip
  LDA.l $7E009B : AND.b #$01 : BNE .skip
  REP #$20
  LDA.l $7E00A0 : CMP.w #$0109 : BEQ .load
.skip
  JMP .out
.load
  SEP #$20 : LDA.b #$00 : PHA : PLB
  LDY.w #0
.page
  REP #$30
  TYX
  LDA.l Syrup_Pages,X : STA.b $C8
  SEP #$20
  LDA.l Syrup_Pages+2,X : STA.b $CA
  REP #$20 : LDA.w #$7800 : STA.b $00
  SEP #$20 : LDA.b #$7E : STA.b $02
  PHY
  ; Native LC-LZ2 returns with RTS in bank 00. Chain its existing RTL.
  PHK : PER .decoded-1 : PEA.w $E339 : JML $00E79E
.decoded
  REP #$30 : PLX
  LDA.l Syrup_Pages+3,X : STA.w $2116
  LDA.w #$1801 : STA.w $4300
  LDA.w #$7800 : STA.w $4302
  LDA.l Syrup_Pages+5,X : STA.w $4305
  SEP #$20
  LDA.b #$80 : STA.w $2115
  LDA.b #$7E : STA.w $4304
  LDA.b #$01 : STA.w $420B
  REP #$20 : TXA : CLC : ADC.w #7 : TAY
  CPY.w #49 : BCC .page
.out
  PLB : REP #$30 : PLY : PLX : PLA : PLP : RTL
}
Syrup_Pages:
  dl Syrup_Page0 : dw $2000,$0800
  dl Syrup_Page1 : dw $2400,$0800
  dl Syrup_Page2 : dw $2800,$0800
  dl Syrup_Page3 : dw $2C00,$0800
  dl Syrup_Page4 : dw $3000,$0800
  dl Syrup_Page5 : dw $3400,$00E0
  dl Syrup_ShopMap : dw $0800,$0800
Syrup_EntrancePalette:
{
  LDA.b $1B : BEQ .resume
  PHP : REP #$30 : PHX
  LDA.b $A0 : CMP.w #$0109 : BNE .done
  LDX.w #0
.color
  LDA.l Syrup_ShopColors,X
  STA.l $7EC340,X : STA.l $7EC540,X
  INX #2 : CPX.w #$00C0 : BCC .color
  SEP #$20 : INC.b $15
.done
  REP #$10 : PLX : PLP
.resume
  LDA.w $02E0 : ORA.b $56
  RTL
}
Syrup_ShopMap: incbin "Data/graphics/syrup_hut/shop-6.lz2"
Syrup_ShopColors: incbin "Data/graphics/syrup_hut/shop.pal"
; Ten tiles in the first row and eight in the second span all changing pixels.
; Submit both rows in one VBlank so hands and spoon change together.
Syrup_UploadStir:
{
  if defined("NMI_ARBITER_DEFINED")
    REP #$20 : LDA.w #576 : JSL NmiArbiter_TrySpend|$800000
    SEP #$20 : BCC +
    CLC : RTL
    +
  endif
  PHX
  REP #$20
  LDA.l Puffstool_VramState : AND.w #$0003 : ASL : TAX
  LDA.w #$1801 : STA.w $4300
  SEP #$20
  LDA.b #$80 : STA.w $2115
  LDA.l .banks,X : STA.w $4304
  REP #$20
  LDA.l .first,X : STA.w $4302
  LDA.w #$5E10 : STA.w $2116
  LDA.w #320 : STA.w $4305
  SEP #$20 : LDA.b #$01 : STA.w $420B
  REP #$20
  LDA.l .second,X : STA.w $4302
  LDA.w #$5F00 : STA.w $2116
  LDA.w #256 : STA.w $4305
  SEP #$20 : LDA.b #$01 : STA.w $420B
  STA.l Puffstool_VramState
  LDA.b #$7E : STA.w $4304
  REP #$20 : LDA.w $0ADC : STA.w $4302
  SEP #$20 : PLX : SEC : RTL
.banks
  dw Puffstool_GfxEnd>>16, Syrup_Stir>>16, Syrup_Stir>>16, Syrup_Stir>>16
.first
  dw Puffstool_GfxEnd+32, Syrup_Stir+32, Syrup_Stir+800, Syrup_Stir+1568
.second
  dw Puffstool_GfxEnd+512, Syrup_Stir+384, Syrup_Stir+1152, Syrup_Stir+1920
}
Syrup_Stir: incbin "Data/graphics/syrup_hut/stir.4bpp"
assert pc() <= $440000, "Syrup room art exceeded the bank $43 tail"
pullpc
