; =============================================================================
; Shrine of Power Animated Molten Lava Remap ($73-$76, $83-$86 ONLY)
; =============================================================================
; Owns fixed slot $5DA000-$5DAFFF inside Bank $5D (dedicated Dungeon BG sheets
; bank, 23 KiB empty between bg_sheet_overrides.asm $5D8000-$5D9FFF and OOSG
; window tables $5DFC00-$5DFD7F). Consumes 0 bytes in Bank $2B, $2C, $62, $63,
; and leaves Yaze PageTile16 spill banks ($4E-$55) completely untouched.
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
org $5DA000

; Entry from GfxSheet_GetPtr_BgCA (Core/gfx_sheet_table.asm):
;   M=8, X=16, X = 16-bit global BG sheet ID ($0000..$00FF), $C8-$CA = 24-bit pointer.
; Exit:
;   M=8, X=16, X preserved. Replaces $7E00C8-$7E00CA when sheet == $005D and
;   room is one of the 8 Light-World Shrine of Power rooms ($73-$76, $83-$86).
ShrinePower_RemapLavaAnim:
{
  CPX.w #$005D : BNE .done
  LDA.l $7E001B : BEQ .done              ; Must be indoors (underworld)
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .done ; Exclude Eon Abyss (DW $40)
  LDA.l $7E00A1 : BNE .done              ; High byte must be $00 ($0000..$00FF)
  LDA.l $7E00A0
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
}

; 3-frame animated Capcom CaveOfFlames1.png flowing molten lava sheet (LC-LZ2, 3bpp)
ShrinePower_LavaAnimSheet:
  incbin "Data/graphics/editable/mc_kits/shrine_power_earth_boulders/shrine_power_lava_anim.lz2"

assert pc() <= $5DB000, "Shrine of Power lava animation exceeded $5DA000-$5DAFFF slot"
pullpc
