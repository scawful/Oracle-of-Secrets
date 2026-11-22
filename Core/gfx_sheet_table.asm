; =========================================================
; Graphics sheet pointer table, relocated and expanded.
;
; Vanilla keeps three parallel $DF-entry arrays (bank, high, low) at
; $00:CF80 / $00:D05F / $00:D13E, directly followed by code, so the table
; cannot grow in place. The arrays are rebuilt here with $100 rows (global
; IDs $00..$FE; $FF stays the "use default" sentinel) at the top of bank $23,
; and the eight vanilla reader sequences call the helpers below.
;
; Rows $00..$DE are copied from the base ROM table, so base-ROM edits (yaze)
; carry over. sheet_overrides.asm rewrites its rows in these arrays, so it
; must be included AFTER this file.
; Rows $DF..$FE keep a sheet that yaze saved into the base ROM's own copy of
; this table (see GfxSheetNewRow below); other rows $DF..$FF point at an
; empty LC-LZ2 stream until a sheet claims them. Generated overrides and kits
; are included later, so an ASM-owned row still wins over a yaze row.
; New IDs $DF..$FE must be 3bpp LC-LZ2 (2bpp and raw sheets are keyed by
; number in the loaders).
;
; Sprite sheets use the same arrays at index = relative ID + $73.
;
; Helper ABI: M=8 and X/Y=8 on entry, Y = sheet ID, result in DP, X and Y
; preserved, P restored. DB does not matter (long addressing), except that
; GfxSheet_GetPtr_SprCA needs DB=$00 for the Eon Owl selector and may change Y.
; =========================================================

!GfxSheet_Rows = $100
!GfxSheet_SprOffset = $73

pushpc

org $23FC00
GfxSheet_Helpers:

macro GfxSheetCopy(lo, hi, bk, off)
  LDA.l GfxSheet_Low+<off>,X  : STA.b <lo>
  LDA.l GfxSheet_High+<off>,X : STA.b <hi>
  LDA.l GfxSheet_Bank+<off>,X : STA.b <bk>
endmacro

; Y = sprite-relative sheet ID -> $00-$02 (low, high, bank).
GfxSheet_GetPtr_Spr:
{
  PHP : SEP #$30 : PHX : REP #$10
  TYX
  %GfxSheetCopy($00, $01, $02, !GfxSheet_SprOffset)
  SEP #$10 : PLX : PLP
  RTL
}

; Y = sprite-relative sheet ID -> $C8-$CA (Decompress_sprite_arbitrary).
; This is the only owner of the $00E772 site. Eon Owl swaps the arrival
; sheet before the lookup (it used to hook the first load of the vanilla
; sequence); with it compiled in, Y is the selected sheet on exit.
GfxSheet_GetPtr_SprCA:
{
  if !DISABLE_SPRITES == 0
    JSL Oracle_EonOwl_ArrivalSheet
  endif
  PHP : SEP #$30 : PHX : REP #$10
  TYX
  %GfxSheetCopy($C8, $C9, $CA, !GfxSheet_SprOffset)
  SEP #$10 : PLX : PLP
  RTL
}

; Y = background sheet ID -> $C8-$CA (Decompress_background_arbitrary).
!GfxSheet_DragonShipFA   #= (read1($23FD00+$FA)<<16)|(read1($23FE00+$FA)<<8)|read1($23FF00+$FA)
!GfxSheet_DragonShipFB   #= (read1($23FD00+$FB)<<16)|(read1($23FE00+$FB)<<8)|read1($23FF00+$FB)
!GfxSheet_DragonShipFAPc #= !GfxSheet_DragonShipFA&$7FFFFF
!GfxSheet_DragonShipFBPc #= !GfxSheet_DragonShipFB&$7FFFFF
!GfxSheet_PreserveDragonShip = 0
if !GfxSheet_DragonShipFA&$FFFF >= $8000 && !GfxSheet_DragonShipFB&$FFFF >= $8000
  if !GfxSheet_DragonShipFA != $FFFFFF && !GfxSheet_DragonShipFB != $FFFFFF
    if !GfxSheet_DragonShipFAPc < $23FC00 || !GfxSheet_DragonShipFAPc >= $240000
      if !GfxSheet_DragonShipFBPc < $23FC00 || !GfxSheet_DragonShipFBPc >= $240000
        !GfxSheet_PreserveDragonShip = 1
      endif
    endif
  endif
endif

GfxSheet_GetPtr_BgCA:
{
  PHP : SEP #$30 : PHX : REP #$10
  TYX
  %GfxSheetCopy($C8, $C9, $CA, 0)
  if !GfxSheet_PreserveDragonShip == 1
    ; Preserve Dragon Ship BG sheets ($FA/$FB) on SW $B5/$BD when sprite overrides occupy rows $FA/$FB.
    LDA.l $7E001B : BNE .dragon_ship_done
    LDA.l $7E008A : CMP.b #$B5 : BEQ .dragon_ship_chk
                    CMP.b #$BD : BNE .dragon_ship_done
    .dragon_ship_chk
    CPX.w #$00FA : BEQ .dragon_ship_fa
    CPX.w #$00FB : BNE .dragon_ship_done
      LDA.b #(!GfxSheet_DragonShipFB)&$FF      : STA.b $C8
      LDA.b #((!GfxSheet_DragonShipFB)>>8)&$FF : STA.b $C9
      LDA.b #((!GfxSheet_DragonShipFB)>>16)&$FF : STA.b $CA
      BRA .dragon_ship_done
    .dragon_ship_fa
      LDA.b #(!GfxSheet_DragonShipFA)&$FF      : STA.b $C8
      LDA.b #((!GfxSheet_DragonShipFA)>>8)&$FF : STA.b $C9
      LDA.b #((!GfxSheet_DragonShipFA)>>16)&$FF : STA.b $CA
    .dragon_ship_done
  endif
  LDA.l $7E001B : BEQ .skip_abyss_remap
    JSL Oracle_AbyssGbc_RemapBg
  .skip_abyss_remap
  if defined("WALLSEL_GFX")
    if !WALLSEL_GFX == 1
      JSL WallSel_RemapBg
    endif
  elseif defined("ENABLE_WALL_PROFILE_SELECTOR")
    if !ENABLE_WALL_PROFILE_SELECTOR == 1
      JSL WallSel_RemapBg
    endif
  endif
  SEP #$10 : PLX : PLP
  RTL
}

; Sprite-relative sheet 0 -> $00-$02 (LoadDefaultGraphics, no index).
GfxSheet_GetPtr_Default:
{
  PHP : SEP #$20
  LDA.l GfxSheet_Low+!GfxSheet_SprOffset  : STA.b $00
  LDA.l GfxSheet_High+!GfxSheet_SprOffset : STA.b $01
  LDA.l GfxSheet_Bank+!GfxSheet_SprOffset : STA.b $02
  PLP
  RTL
}

; Empty LC-LZ2 stream (same bytes as the vanilla filler sheets).
GfxSheet_EmptyStream:
  db $E7, $FF, $00, $E5, $FF, $00, $FF

assert pc() <= $23FD00, "Gfx sheet helpers overran the pointer arrays"

; yaze writes new sheets into the base ROM's bank $23 table (rows 0..$DE
; mirror vanilla, rows $DF.. hold the new sheets). read1 reads the unpatched
; base ROM, so the rows below see yaze's bytes, not this build's.
; The base table counts when most rows 0..$DE equal the vanilla arrays (a
; few may differ after a sheet edit). A non-empty table that fails this check
; warns instead of silently dropping its new rows.
!GfxSheet_BaseMatches = 0
!i = 0
while !i < $DF
  if read1($23FD00+!i) == read1($00CF80+!i) && read1($23FE00+!i) == read1($00D05F+!i) && read1($23FF00+!i) == read1($00D13E+!i)
    !GfxSheet_BaseMatches #= !GfxSheet_BaseMatches+1
  endif
  !i #= !i+1
endwhile
!GfxSheet_BaseTable = 0
if !GfxSheet_BaseMatches >= $C0
  !GfxSheet_BaseTable = 1
elseif !GfxSheet_BaseMatches > 0
  warn "Base ROM bank $23 sheet table ignored: only !GfxSheet_BaseMatches of 223 rows match vanilla, so yaze-saved sheets $DF+ are not kept"
endif

; A base row is kept when it is a ROM pointer (low word >= $8000, not
; $FFFFFF) outside this table and its helpers ($23:FC00-$23:FFFF, either
; mirror). Row $FF stays the default sentinel's empty stream.
macro GfxSheetNewRow(shift)
  !GfxSheet_KeepBase = 0
  if !GfxSheet_BaseTable == 1 && !i < $FF
    !GfxSheet_Ptr #= (read1($23FD00+!i)<<16)|(read1($23FE00+!i)<<8)|read1($23FF00+!i)
    !GfxSheet_PtrPc #= (!GfxSheet_Ptr)&$7FFFFF
    if ((!GfxSheet_Ptr)&$FFFF) >= $8000 && !GfxSheet_Ptr != $FFFFFF
      if !GfxSheet_PtrPc < $23FC00 || !GfxSheet_PtrPc >= $240000
        !GfxSheet_KeepBase = 1
      endif
    endif
  endif
  if !GfxSheet_KeepBase == 1
    db ((!GfxSheet_Ptr)>><shift>)&$FF
  else
    db (GfxSheet_EmptyStream>><shift>)&$FF
  endif
endmacro

org $23FD00
GfxSheet_Bank:
  !i = 0
  while !i < $DF
    db read1($00CF80+!i)
    !i #= !i+1
  endwhile
  while !i < !GfxSheet_Rows
    %GfxSheetNewRow(16)
    !i #= !i+1
  endwhile
GfxSheet_High:
  !i = 0
  while !i < $DF
    db read1($00D05F+!i)
    !i #= !i+1
  endwhile
  while !i < !GfxSheet_Rows
    %GfxSheetNewRow(8)
    !i #= !i+1
  endwhile
GfxSheet_Low:
  !i = 0
  while !i < $DF
    db read1($00D13E+!i)
    !i #= !i+1
  endwhile
  while !i < !GfxSheet_Rows
    %GfxSheetNewRow(0)
    !i #= !i+1
  endwhile
assert pc() == $240000, "Gfx sheet pointer arrays must end at the bank boundary"
; Row patchers check this define: asar resolves labels in every pass, but
; defines are sequential, so it proves they follow the full-table write.
!GfxSheet_TableDone = 1

; ---------------------------------------------------------
; Reader sites. Each vanilla sequence loaded three pointer bytes with
; LDA.w abs,Y; the JSL below replaces that sequence and the rest of the
; span is NOP padding so the following vanilla instruction is unmoved.
; ---------------------------------------------------------
padbyte $EA

; LoadItemGFX_sheet0 (Y = 0). Vanilla also stored the bank to $05.
org $00D53B ; @hook module=Core name=GfxSheet_LoadItemGFX_sheet0 kind=jsl target=GfxSheet_GetPtr_Spr expected_m=8 expected_x=8
  JSL GfxSheet_GetPtr_Spr|$800000
  LDA.b $02 : STA.b $05
  pad $00D54C

; LoadDefaultGraphics (fixed sheet, no index).
org $00E2D8 ; @hook module=Core name=GfxSheet_LoadDefaultGraphics kind=jsl target=GfxSheet_GetPtr_Default expected_m=8
  JSL GfxSheet_GetPtr_Default
  pad $00E2E7

; Graphics_LoadChrHalfSlot. Vanilla also stored the bank to $05.
org $00E462 ; @hook module=Core name=GfxSheet_LoadChrHalfSlot kind=jsl target=GfxSheet_GetPtr_Spr expected_m=8 expected_x=8
  JSL GfxSheet_GetPtr_Spr|$800000
  LDA.b $02 : STA.b $05
  pad $00E473

; LoadCommonSprites, first sequence (Y = $0AA4).
org $00E6BA ; @hook module=Core name=GfxSheet_LoadCommonSprites_a kind=jsl target=GfxSheet_GetPtr_Spr expected_m=8 expected_x=8
  JSL GfxSheet_GetPtr_Spr|$800000
  pad $00E6C9

; LoadCommonSprites, second sequence (Y = 6).
org $00E72E ; @hook module=Core name=GfxSheet_LoadCommonSprites_b kind=jsl target=GfxSheet_GetPtr_Spr expected_m=8 expected_x=8
  JSL GfxSheet_GetPtr_Spr|$800000
  pad $00E73D

; Decompress_sprite_arbitrary. The BRA Decompress at $00E781 is unchanged.
org $00E772 ; @hook module=Core name=GfxSheet_DecompressSprite kind=jsl target=GfxSheet_GetPtr_SprCA expected_m=8 expected_x=8
  JSL GfxSheet_GetPtr_SprCA|$800000
  pad $00E781

; Decompress_background_arbitrary. Falls through into Decompress at $00E79E.
org $00E78F ; @hook module=Core name=GfxSheet_DecompressBackground kind=jsl target=GfxSheet_GetPtr_BgCA expected_m=8 expected_x=8
  JSL GfxSheet_GetPtr_BgCA|$800000
  pad $00E79E

pullpc
