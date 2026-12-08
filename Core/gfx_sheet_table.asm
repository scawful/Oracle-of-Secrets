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
!OOSG_META_ADDR    = $0FFED0
!OOSG_VERSION      = $0001
!OOSG_WINDOW_BASE  = $DF
!OOSG_WINDOW_COUNT = $20
!OOSG_WORLD_COUNT  = $04
!OOSG_PLANE_STRIDE = $0080

GfxSheet_WindowBank = $5DFC00
GfxSheet_WindowHigh = $5DFC80
GfxSheet_WindowLow  = $5DFD00

; Lyra plane: a 32-row override window for the Lyra Sea tail maps $A0..$BF.
; It uses the same $80 plane stride as the v1 tables, so the rows sit at
; GfxSheet_WindowBank/High/Low + $180 + slot ($5DFD80 / $5DFE00 / $5DFE80).
; A row with bank byte $00 or $FF is unclaimed and the map falls back to the
; World 2 (Special) row, so maps that do not claim a Lyra row are unchanged.
; Header flags bit 0 marks the plane; header +$1C points at its bank row.
!OOSG_FLAG_LYRA_PLANE = $01
!OOSG_LYRA_IDX_BASE   = $0180
GfxSheet_LyraPlane     = GfxSheet_WindowBank+!OOSG_LYRA_IDX_BASE

pushpc

org $23FC00
GfxSheet_Helpers:

; Y = sprite-relative sheet ID -> $00-$02 (low, high, bank).
; Preserves X, Y, P, D and returns A = bank byte.
GfxSheet_GetPtr_Spr:
{
  PHP : REP #$10 : PHX : PHD
  PEA.w $0000 : PLD
  SEP #$20
  TYA : CLC : ADC.b #!GfxSheet_SprOffset
  JSR GfxSheet_ResolveDP
  if defined("ABYSS_GBC_ENEMIES_REMAP")
    JML Oracle_AbyssGbcEnm_SprTail
  elseif !DISABLE_DUNGEON == 0
    JML Oracle_AbyssGbc_SprTail
  else
    PLD : REP #$10 : PLX : PLP
    RTL
  endif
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
  PHP : REP #$10 : PHX : PHD
  PEA.w $00C8 : PLD
  SEP #$20
  TYA : CMP.b #$FF : BNE .lookup
    JSR GfxSheet_SetEmptyDP
  .done
    PLD : REP #$10 : PLX : PLP
    RTL
.lookup
  CLC : ADC.b #!GfxSheet_SprOffset
  JSR GfxSheet_ResolveDP
  if defined("ABYSS_GBC_ENEMIES_REMAP")
    JML Oracle_AbyssGbcEnm_SprTail
  elseif !DISABLE_DUNGEON == 0
    JML Oracle_AbyssGbc_SprTail
  else
    BRA .done
  endif
}

; Y = background sheet ID -> $C8-$CA (Decompress_background_arbitrary).
GfxSheet_GetPtr_BgCA:
{
  PHP : REP #$10 : PHX : PHD
  PEA.w $00C8 : PLD
  SEP #$20
  LDA.b #$00 : XBA : TYA : PHA
  JSR GfxSheet_ResolveDP
  LDA.b #$00 : XBA : PLA : TAX
  PLD
  if defined("EON_JABU_QUEST")
    JSL Oracle_EonJabu_OrIndoorBg
  else
    LDA.l $7E001B : BEQ .skip_abyss_remap
      JSL Oracle_AbyssGbc_RemapBg
    .skip_abyss_remap
  endif
  if defined("WALLSEL_GFX")
    if !WALLSEL_GFX == 1
      JSL WallSel_RemapBg
    endif
  elseif defined("ENABLE_WALL_PROFILE_SELECTOR")
    if !ENABLE_WALL_PROFILE_SELECTOR == 1
      JSL WallSel_RemapBg
    endif
  endif
  REP #$10 : PLX : PLP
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

; Input: M=8, X=16, D=$0000 or $00C8, A = global sheet ID ($00..$FF).
; Output: DP+$00=low, DP+$01=high, DP+$02=bank, A=bank.
GfxSheet_ResolveDP:
{
  CMP.b #$FF : BEQ .global
  CMP.b #!OOSG_WINDOW_BASE : BCC .global
  JSR GfxSheet_WindowIdx
  BCS .global_x
  LDA.l GfxSheet_WindowBank,X : BEQ GfxSheet_SetEmptyDP
  STA.b $02
  LDA.l GfxSheet_WindowHigh,X : STA.b $01
  LDA.l GfxSheet_WindowLow,X  : STA.b $00
  LDA.b $02
  RTS
.global
  XBA : LDA.b #$00 : XBA : TAX
.global_x
  LDA.l GfxSheet_Low,X  : STA.b $00
  LDA.l GfxSheet_High,X : STA.b $01
  LDA.l GfxSheet_Bank,X : STA.b $02
  RTS
}

GfxSheet_SetEmptyDP:
{
  LDA.b #GfxSheet_EmptyStream     : STA.b $00
  LDA.b #GfxSheet_EmptyStream>>8  : STA.b $01
  LDA.b #GfxSheet_EmptyStream>>16 : STA.b $02
  RTS
}

; Input: M=8, X=16, A = global sheet ID ($DF..$FE).
; World rules: $1B != 0 -> 3 (Dungeon); else $8A: $00..$3F->0, $40..$7F->1, $80..$9F->2,
; $A0..$BF -> Lyra plane row if claimed (bank byte not $00/$FF), else 2; $C0+->fallback.
; Output: Carry=0 -> X = (world<<5)|(sheet-$DF) or $180|(sheet-$DF) for a Lyra row;
; Carry=1 -> fail-safe fallback X = global_sheet.
GfxSheet_WindowIdx:
{
  PHA
  SEC : SBC.b #!OOSG_WINDOW_BASE
  PHA
  LDA.l $7E001B : BNE .dungeon
  ; Overworld worlds and the Lyra plane resolve in bank $5D (this block is full).
  JSL GfxSheet_OwWindowIdx
  BCS .fallback
  PLA : PLA
  RTS
  ; Unreached: keeps GfxSheet_EmptyStream (every unclaimed row's pointer) at
  ; the address the 13-byte inline overworld path left it at.
  db $EA, $EA, $EA, $EA
.dungeon
  LDA.b #$60
.combine
  ORA $01,S
  XBA : LDA.b #$00 : XBA : TAX
  PLA : PLA
  CLC
  RTS
.fallback
  PLA : PLA
  XBA : LDA.b #$00 : XBA : TAX
  SEC
  RTS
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

; Initialize OOSG v1 metadata ($0F:FED0..$0F:FEEF), 4-world $DF..$FE window
; pointer tables ($5D:FC00..$5D:FD7F) and the Lyra plane rows ($5D:FD80..$5D:FD9F,
; $5D:FE00..$5D:FE1F, $5D:FE80..$5D:FE9F) only if not already staged on the base ROM,
; so Yaze-authored free-slot edits persist across builds.
if read4(!OOSG_META_ADDR) != $47534F4F
  !oosg_chk = 0
  while !oosg_chk < 32
    assert read1(!OOSG_META_ADDR+!oosg_chk) == $FF || read1(!OOSG_META_ADDR+!oosg_chk) == $00, "Unexpected data in $0F:FED0..$0F:FEEF before OOSG init"
    !oosg_chk #= !oosg_chk+1
  endwhile
  org $0FFED0 ; @hook module=Core name=GfxSheet_OosgHeader kind=data expected_m=none expected_x=none protected_size=32
    assert pc() == !OOSG_META_ADDR
    db $4F, $4F, $53, $47           ; +0x00: ASCII "OOSG" magic (immune to Asar text tables)
    dw !OOSG_VERSION                ; +0x04: version 1
    db !OOSG_WINDOW_BASE            ; +0x06: $DF
    db !OOSG_WINDOW_COUNT           ; +0x07: 32 ($DF..$FE)
    db !OOSG_WORLD_COUNT            ; +0x08: 4 (0=LW, 1=DW, 2=Special, 3=Dungeon)
    db !OOSG_FLAG_LYRA_PLANE        ; +0x09: flags (bit 0: Lyra plane present)
    dw !OOSG_PLANE_STRIDE           ; +0x0A: 128 ($0080)
    dl GfxSheet_WindowBank : db $00 ; +0x0C: $005DFC00
    dl GfxSheet_Bank       : db $00 ; +0x10: $0023FD00
    dl GfxSheet_High       : db $00 ; +0x14: $0023FE00
    dl GfxSheet_Low        : db $00 ; +0x18: $0023FF00
    dl GfxSheet_LyraPlane  : db $00 ; +0x1C: Lyra plane bank row ($005DFD80)
    assert pc() == $0FFEF0

  macro GfxSheetWindowEmit(shift)
    !oosg_w = 0
    while !oosg_w < !OOSG_WORLD_COUNT
      !oosg_s = 0
      while !oosg_s < !OOSG_WINDOW_COUNT
        !oosg_g = !OOSG_WINDOW_BASE+!oosg_s
        !oosg_keep = 0
        if !oosg_w == 2 && !GfxSheet_BaseTable == 1
          if !oosg_g != $E3 && !oosg_g != $F6 && !oosg_g != $F7 && !oosg_g != $F8
            !oosg_ptr #= (read1($23FD00+!oosg_g)<<16)|(read1($23FE00+!oosg_g)<<8)|read1($23FF00+!oosg_g)
            !oosg_pc #= (!oosg_ptr)&$7FFFFF
            if ((!oosg_ptr)&$FFFF) >= $8000 && !oosg_ptr != $FFFFFF
              if !oosg_pc < $23FC00 || !oosg_pc >= $240000
                !oosg_keep = 1
              endif
            endif
          endif
        endif
        if !oosg_keep == 1
          db ((!oosg_ptr)>><shift>)&$FF
        else
          db $00
        endif
        !oosg_s #= !oosg_s+1
      endwhile
      !oosg_w #= !oosg_w+1
    endwhile
  endmacro

  org $5DFC00
    assert pc() == GfxSheet_WindowBank
    %GfxSheetWindowEmit(16)
    assert pc() == GfxSheet_WindowHigh
    %GfxSheetWindowEmit(8)
    assert pc() == GfxSheet_WindowLow
    %GfxSheetWindowEmit(0)
    assert pc() == $5DFD80
  ; Lyra plane rows start unclaimed (every Lyra map inherits World 2).
  assert GfxSheet_LyraPlane == $5DFD80, "OOSG Lyra plane moved"
  org $5DFD80
    fillbyte $00 : fill 32
  org $5DFE00
    fillbyte $00 : fill 32
  org $5DFE80
    fillbyte $00 : fill 32
    assert pc() == $5DFEA0
else
  assert read2(!OOSG_META_ADDR+4) == !OOSG_VERSION, "Unsupported OOSG header version on base ROM"
  assert read1(!OOSG_META_ADDR+6) == !OOSG_WINDOW_BASE, "Unexpected OOSG window_base on base ROM"
  assert read1(!OOSG_META_ADDR+7) == !OOSG_WINDOW_COUNT, "Unexpected OOSG window_count on base ROM"
  assert read1(!OOSG_META_ADDR+8) == !OOSG_WORLD_COUNT, "Unexpected OOSG world_count on base ROM"
  assert read2(!OOSG_META_ADDR+10) == !OOSG_PLANE_STRIDE, "Unexpected OOSG plane_stride on base ROM"
  assert read3(!OOSG_META_ADDR+12) == GfxSheet_WindowBank, "Staged OOSG header window table pointer mismatch (expected $5DFC00)"
  ; A staged base keeps its rows (yaze edits persist); declare the Lyra plane.
  assert (read1(!OOSG_META_ADDR+9)&$FE) == $00, "Unknown OOSG flags on base ROM"
  assert read4(!OOSG_META_ADDR+$1C) == $00000000 || read3(!OOSG_META_ADDR+$1C) == GfxSheet_LyraPlane, "Staged OOSG header +$1C is not the Lyra plane"
  org $0FFED9
    db (read1(!OOSG_META_ADDR+9)|!OOSG_FLAG_LYRA_PLANE)
  org $0FFEEC
    dl GfxSheet_LyraPlane : db $00
endif

; Overworld half of GfxSheet_WindowIdx, called with JSL from bank $23.
; Input: M=8, X=16, slot (sheet-$DF) at $04,S (WindowIdx pushed it before the JSL).
; Output: Carry=1 -> $8A >= $C0 (caller falls back to the global row);
;         Carry=0 -> X = ($8A>>6)<<5|slot for $00..$9F, and for $A0..$BF
;         X = $180|slot when that Lyra row is claimed, else the World 2 index.
; Clobbers A.
org $5DFEA0
GfxSheet_OwWindowIdx:
{
  LDA.l $7E008A : CMP.b #$C0 : BCS .done
  CMP.b #$A0 : BCC .world
  LDA $04,S : ORA.b #(!OOSG_LYRA_IDX_BASE&$FF)
  XBA : LDA.b #(!OOSG_LYRA_IDX_BASE>>8) : XBA : TAX
  LDA.l GfxSheet_WindowBank,X : BEQ .inherit
  CMP.b #$FF : BEQ .inherit
  CLC
  RTL
.inherit
  LDA.b #$80
.world
  LSR : AND.b #$60 : ORA $04,S
  XBA : LDA.b #$00 : XBA : TAX
  CLC
.done
  RTL
}
assert pc() <= $5DFF00, "GfxSheet_OwWindowIdx overran its slot ($5DFEA0-$5DFEFF)"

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

; Minish Village (Lake) ($95) extra 3bpp-LZ2 BG sheet ($58).
; Gated: $58 is NOT free. ZS animated loads decompress (animated_gfx-1) and
; animated_gfx; the 9 maps with animated $59 ($84-$8F, $94) decompress $58.
if !ENABLE_MINISH_WORLD_CONTENT == 1
org $23FD58 : db bank(MinishVillage_Sheet58)
org $23FE58 : db MinishVillage_Sheet58>>8
org $23FF58 : db MinishVillage_Sheet58
endif

pullpc
