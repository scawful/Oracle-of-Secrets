; =========================================================
; Playable Farore Form (!CurrentMask = #$0A, Bank $61)
; Active 28 KB Link sheet built via Scripts/Generate/build_farore_playable_art.py
; (multi-body Yaze editable workflow supporting saria / maiden / marin bodies
; grafted with Farore's live Follower head).
; Farore carries no shield (LinkOAM_CheckForDrawShield + HeavySword_ShieldLevel)
; and always displays the Lv2 Meadow Blade palette ($32EA, $67F8, $19F6).
; =========================================================

pushpc
; Hook Palettes_Load_Sword ($1BED05, `LDA.l $7EF359`, M=16): force Lv2 Meadow
; Blade colors whenever Playable Farore (!CurrentMask == #$0A) is active.
org $1BED05 ; @hook module=Masks name=Farore_SwordPalette kind=jsl target=Farore_ResolveSwordLevelForPalette expected_m=16 expected_x=8 protected_size=4
  assert read4($1BED05) == $7EF359AF, "Farore: $1BED05 is not LDA.l $7EF359"
  JSL Farore_ResolveSwordLevelForPalette
pullpc

; Entry: M=16 (called from Palettes_Load_Sword at $1BED05).
; Exit: A = sword level ($0002 = Lv2 Meadow Blade while Farore is active, else $7EF359).
Farore_ResolveSwordLevelForPalette:
{
  LDA.l $7E02B2 : AND.w #$00FF : CMP.w #$000A : BNE .normal
    LDA.w #$0002
    RTL
  .normal
  LDA.l $7EF359
  RTL
}

UpdateFarorePalette:
{
  PHP : PHD : REP #$30 : PHX : PHY
  PEA.w $0000 : PLD
  SEP #$20
  LDX.w #FaroreLinkPalette&$FFFF
  LDA.b #FaroreLinkPalette>>16
  JSL Mask_LoadSp7PaletteTimed
  ; Always sync SP-5 sword colors ($7EC6B2/$7EC4B2) to Lv2 Meadow Blade ($1BD636),
  ; routed through LoadDayNightPaletteEffect for outdoor dusk/night parity.
  REP #$30
  LDY.w #$0004
  .sword_loop
    PHY
    TYX : LDA.l $1BD636, X : PHA
    TYA : CLC : ADC.w #$01B2 : TAX
    PLA
    JSL LoadDayNightPaletteEffect
    REP #$30
    PLY
    TYX : STA.l $7EC6B2, X
    DEY : DEY : BPL .sword_loop
  SEP #$20
  INC.b $15
  REP #$10 : PLY : PLX : PLD : PLP
  RTL
}

FaroreLinkPalette:
  ; 16-color BGR555 SP-7 palette matching yaze_4bpp_kit.py "farore_mask":
  ; Slots 1..7 are bit-identical to Live Follower Aux[03] ($1BD50A).
  ; Slots 8..D add forest shade, lime shine, boot tan/umber, and Oracle cyan.
  ; Slots E..F match vanilla Link SP-7 highlights.
  dw $0000, $7FFF, $237E, $1175, $369E, $14A5, $1B71, $1E60
  dw $1180, $4FF5, $2E7B, $08D1, $7790, $5E45, $1571, $7A18
assert pc()-FaroreLinkPalette == $20
