; =============================================================================
; Shrine of Power Animated Molten Lava Remap ($73-$76, $83-$86 ONLY)
; =============================================================================
; Owns fixed slot $698800-$698FFF inside Bank $69 (2,048 B strictly between
; MidframeGuards $698000-$698208 and AbyssGbcSprites $699000-$69BFFF; 100%
; empty on master, beta2-integrated, beta2-converged, and beta2-unified).
; Consumes 0 B in Bank $23, $2B, $2C, $2D, $5A/$5B (AbyssGbc), $5D (Yaze gfx
; relocation $5DA000-$5DBFFF / $5DE000-$5DFBFF), $62, $63, and $4E-$55.
;
; Hardware constraint (SNES LoROM Bank $69): uses 24-bit `.l` addressing only
; (zero LowRAM/DBR short accesses), so DBR is untouched.
;
; Background:
;   Shrine of Power entrances (0x03->$76, 0x05->$86, 0x09->$84, 0x0B->$83) use
;   main blockset $0D, whose Floor2=11 lava draws tiles $1B6-$1B9 from the
;   3-frame NMI-DMA animated sheet loaded by DecompAnimatedTiles ($00:D337)
;   via GlobalCollisionTables.asm ($02:811E[$0D]).
;   GlobalCollisionTables.asm fixes [$0D] from corrupted Sheet $5E -> clean $5D,
;   and this routine intercepts $5D inside GfxSheet_GetPtr_BgCA ONLY for the
;   8 Light-World Shrine of Power rooms ($0073..$0076, $0083..$0086) so they
;   stream our 3-frame Capcom Minish Cap CaveOfFlames1.png flowing molten lava
;   sheet (zero color-0 holes, zero bleed onto Abyss, D6, or water dungeons).
; =============================================================================

!SHRINE_POWER_LAVA_ANIM = 1

pushpc
org $698800 ; @manifest-org-bank=$69
if defined("MidframeGuards_Bank69End")
  assert MidframeGuards_Bank69End <= $698800, "MidframeGuards overlapped ShrinePower_RemapLavaAnim ($698800)"
endif

; Entry from GfxSheet_GetPtr_BgCA (Core/gfx_sheet_table.asm):
;   M=8, X=16, X = 16-bit global BG sheet ID ($0000..$00FF), $C8-$CA = 24-bit pointer.
; Exit:
;   M=8, X=16, X preserved. Replaces $7E00C8-$7E00CA when sheet == $005D and
;   room is one of the 8 Light-World Shrine of Power rooms ($73-$76, $83-$86).
ShrinePower_RemapLavaAnim:
{
  CPX.w #$005D : BCC .done
  CPX.w #$0060 : BCS .done
  LDA.l $7E001B : BEQ .done              ; Must be indoors (underworld)
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .done ; Exclude Eon Abyss (DW $40)
  LDA.l $7E00A1 : BNE .done              ; High byte must be $00 ($0000..$00FF)
  LDA.l $7E00A0
if !DISABLE_SPRITES == 0
  CMP.b #$C8 : BEQ .dodongo
else
  CMP.b #$C8 : BEQ .match
endif
  CPX.w #$005D : BNE .done
  CMP.b #$73 : BCC .done
  CMP.b #$77 : BCC .match                ; $73, $74, $75, $76
  CMP.b #$83 : BCC .done
  CMP.b #$87 : BCS .done                 ; $83, $84, $85, $86
.match
  LDA.b #ShrinePower_LavaAnimSheet&$FF       : STA.l $7E00C8
  LDA.b #(ShrinePower_LavaAnimSheet>>8)&$FF  : STA.l $7E00C9
  LDA.b #(ShrinePower_LavaAnimSheet>>16)&$FF : STA.l $7E00CA
.done
  RTL
if !DISABLE_SPRITES == 0
.dodongo
  LDA.b #KD_WakeSheet&$FF : STA.l $7E00C8
  LDA.b #(KD_WakeSheet>>8)&$FF : STA.l $7E00C9
  LDA.b #(KD_WakeSheet>>16)&$FF : STA.l $7E00CA
  RTL
endif
}

Dodongo_LoadLavaPalette:
{
  PHP : PHX : PHY : REP #$30
  LDA.l $7E0AA8 : CLC : ADC.w #$00E2 : TAY
  LDX.w #$0002
.loop
  LDA.l Dodongo_LavaPalette,X
  PHX : TYX : STA.l $7EC300,X : PLX
  INY #2 : INX #2 : CPX.w #$0010 : BCC .loop
  ; White-gold peak of the crest, shared with the hottest flecks of lava.
  DEY #2 : TYX : LDA.w #$5F9F : STA.l $7EC300,X
  SEP #$30 : PLY : PLX : PLP : RTL
}
Dodongo_LavaPalette:
  incbin "Data/graphics/editable/mc_kits/shrine_power_earth_boulders/lava_row7.pal"

; 3-frame animated Capcom CaveOfFlames1.png flowing molten lava sheet (LC-LZ2, 3bpp)
ShrinePower_LavaAnimSheet:
  incbin "Data/graphics/editable/mc_kits/shrine_power_earth_boulders/shrine_power_lava_anim.lz2"

assert pc() <= $698D00, "Shrine lava animation overlaps the Lens landing stripes at $698D00"
pullpc
