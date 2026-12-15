; OW !GirlMakuArea ($5A) only. Reuse the native blanked load and scroll upload destinations.
; The packing reserves every Owl tile. The first $400 bytes belong to the
; pre-sword sigh pose. After the sword, leave that strip available for Epona.

pushpc
org $59E200
GirlMakuChr:
  incbin "../Sprites/NPCs/Data/girl_maku/poses.4bpp"
GirlMakuChrEnd:
assert GirlMakuChrEnd-GirlMakuChr == $1D80, "unexpected Girl Maku CHR payload size"
GirlMakuPal:
  incbin "../Sprites/NPCs/Data/girl_maku/poses.pal"
; Body BG colors for BG row 5 colors 9-15 (sheet $F3 colors 1-7 in slot 0 HIGH).
; Data/graphics/girl_maku/girl_maku_body_gF3.txt indexes these colors.
GirlMakuBodyPal:
  dw $6200, $010B, $1E54, $1EB9, $335C, $1E6E, $0965 ; body 9-13, $5A grass 14-15
GirlMakuAssetsEnd:
assert pc() <= $5A0000, "Girl Maku assets crossed bank $59"

assert read4($02ABD5) == $00E03122, "overworld sprite conversion call moved"
org $02ABD5 ; @hook module=Overworld name=GirlMakuScrollSprites kind=jsl target=GirlMaku_ScrollSprites expected_m=8 expected_x=8
  JSL GirlMaku_ScrollSprites

assert read4($1BEC9E) == $00A221C2, "main sprite palette entry moved"
org $1BEC9E ; @hook module=Overworld name=GirlMakuSpritePalette kind=jml target=GirlMaku_MainSpritePalette
  JML GirlMaku_MainSpritePalette
assert read4($0ED5EF) == $1BECE422, "overworld palette aux call moved"
org $0ED5EF ; @hook module=Overworld name=GirlMakuScrollPalette kind=jsl target=GirlMaku_ScrollPalette
  JSL GirlMaku_ScrollPalette
pullpc

GirlMaku_BlankedGraphics:
{
  LDA.b $13 : BMI .blanked
    RTL
  .blanked
  PHP : PHB : PHK : PLB : PHX
  LDA.l Sword : BNE .common
    %ApplyGraphicsSpan(GirlMakuChr, $5000, $0400)
  .common
  %ApplyGraphicsSpan(GirlMakuChr+$0400, $5200, $1400)
  %ApplyGraphicsSpan(GirlMakuChr+$1800, $5C00, $0040)
  %ApplyGraphicsSpan(GirlMakuChr+$1840, $5CC0, $0080)
  %ApplyGraphicsSpan(GirlMakuChr+$18C0, $5D00, $0040)
  %ApplyGraphicsSpan(GirlMakuChr+$1900, $5DC0, $0480)
  PLX : PLB : PLP
  RTL
}

macro GirlMaku_CopyToScrollBuffer(src, dest, len)
  LDA.w #<len>-1
  LDX.w #GirlMakuChr+<src>
  LDY.w #<dest>
  ; Asar takes destination, then source. Copy ROM $59 into WRAM $7F.
  MVN $7F,$59
endmacro

GirlMaku_ScrollSprites:
{
  JSL $00E031  ; vanilla sprite conversion
  PHP : PHA
  LDA.b $1B : BNE .done
  LDA.b $8A : CMP.b #!GirlMakuArea : BNE .done
  PHB : REP #$30 : PHX : PHY
  LDA.l Sword : AND.w #$00FF : BNE .common
    %GirlMaku_CopyToScrollBuffer($0000, $0000, $0400)
  .common
  %GirlMaku_CopyToScrollBuffer($0400, $0400, $1400)
  %GirlMaku_CopyToScrollBuffer($1800, $1800, $0040)
  %GirlMaku_CopyToScrollBuffer($1840, $1980, $0080)
  %GirlMaku_CopyToScrollBuffer($18C0, $1A00, $0040)
  %GirlMaku_CopyToScrollBuffer($1900, $1B80, $0480)
  PLY : PLX : SEP #$30 : PLB
  .done
  PLA : PLP
  RTL
}

GirlMaku_MainSpritePalette:
{
  REP #$21 : LDX.b #$00
  JSL $1BECA2  ; finish the original Palettes_Load_SpriteMain
  BRA GirlMaku_ScenePalette
}

GirlMaku_ScrollPalette:
{
  JSL $1BECE4  ; vanilla Palettes_Load_SpriteAux2
  ; Ordinary scroll does not reload SpriteMain. Install or release OBJ1
  ; before the native aux-to-main copy.
}

GirlMaku_ScenePalette:
{
  PHP : PHA
  ; The body palette loop puts .done past BNE range.
  LDA.b $1B : BEQ .outdoors
    BRL .done
  .outdoors
  REP #$30 : PHX : PHY
  ; The native loader chooses the active or target buffer with $0AA8.
  LDA.w $0AA8 : CLC : ADC.w #$0122 : TAX
  LDY.w #$0002
  LDA.b $8A : AND.w #$00FF : CMP.w #!GirlMakuArea : BEQ .load

  ; Restore the destination world's native row only when the full row is
  ; still this scene's palette. Leave other destination overrides alone.
  PHX
  .compare
    LDA.l $7EC300, X
    PHX : TYX
    CMP.l GirlMakuPal, X
    ; PLX changes Z. Branch on the color comparison before restoring X.
    BNE .different
    PLX
    INX #2 : INY #2
    CPY.w #$0020 : BNE .compare
  PLX
  LDY.w #$0000
  LDA.b $8A : AND.w #$0040 : BEQ .restore
    LDY.w #$0078
  .restore
    PHX : TYX
    LDA.l $1BD218, X
    PLX
    JSL LoadDayNightPaletteEffect
    INX #2 : INY #2
    TYA : CMP.w #$001E : BEQ .restored
    CMP.w #$0096 : BNE .restore
  .restored
  BRA .finish

  .different
  PLX : PLX
  BRA .finish

  .load
  .next
    PHX : TYX
    LDA.l GirlMakuPal, X
    PLX
    PHY
    JSL LoadDayNightPaletteEffect
    PLY
    INX #2 : INY #2
    CPY.w #$0020 : BNE .next

  ; Body tiles: BG row 5 colors 9-15. The native OWBG loads restore the row
  ; on other maps, so leaving $5A needs no restore.
  LDA.w $0AA8 : CLC : ADC.w #$00B2 : TAX
  LDY.w #$0000
  .body
    PHX : TYX
    LDA.l GirlMakuBodyPal, X
    PLX
    PHY
    JSL LoadDayNightPaletteEffect
    PLY
    INX #2 : INY #2
    CPY.w #$000E : BNE .body
  .finish
  PLY : PLX : SEP #$30
  .done
  PLA : PLP
  RTL
}
