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
; OOSG v2 (yaze f3589c275): 5 worlds (0=LW, 1=DW, 2=Special, 3=Dungeon,
; 4=Minish) x 32 slots, plane stride $A0, and a world-select block that
; names the world each overworld map ($00-$BF) and up to 32 rooms read.
!OOSG_META_ADDR    = $0FFED0
!OOSG_VERSION      = $0002
!OOSG_WINDOW_BASE  = $DF
!OOSG_WINDOW_COUNT = $20
!OOSG_WORLD_COUNT  = $05
!OOSG_PLANE_STRIDE = $00A0
!OOSG_V1_WORLD_COUNT  = $04
!OOSG_V1_PLANE_STRIDE = $0080
!OOSG_MAP_COUNT     = $C0
!OOSG_ROOM_CAPACITY = 32
!OOSG_SELECT_SIZE   = 2+!OOSG_MAP_COUNT+(!OOSG_ROOM_CAPACITY*3)

GfxSheet_WindowBank = $5DFC00
GfxSheet_WindowHigh = $5DFCA0
GfxSheet_WindowLow  = $5DFD40
; World-select block (header +0x1C): [0]=$C0 map count, [1]=room count,
; [2..$C1]=world per overworld map, then 32 x {u16 room, u8 world}, unused $FF.
GfxSheet_WorldSelect      = $5DFDE0
GfxSheet_WorldSelectMaps  = $5DFDE2
GfxSheet_WorldSelectRooms = $5DFEA2
GfxSheet_WorldSelectEnd   = $5DFF02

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
; The world comes from GfxSheet_WindowWorld (bank $5D; this block is full):
; the world-select block's map table for $8A, or its room list for $A0 when
; $1B != 0 (else 3, Dungeon). $8A >= $C0 or an invalid world -> fallback.
; Output: Carry=0 -> X = (world<<5)|(sheet-$DF); Carry=1 -> fail-safe fallback X = global_sheet.
GfxSheet_WindowIdx:
{
  PHA
  SEC : SBC.b #!OOSG_WINDOW_BASE
  PHA
  JSL GfxSheet_WindowWorld
  BCS .fallback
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
; Unreached: keeps GfxSheet_EmptyStream (every unclaimed row's pointer) at
; the address the 46-byte v1 inline lookup left it at.
  db $EA, $EA, $EA, $EA, $EA, $EA, $EA, $EA, $EA, $EA, $EA, $EA, $EA, $EA, $EA
assert pc() == GfxSheet_WindowIdx+46, "GfxSheet_WindowIdx must keep its 46-byte v1 footprint"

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

; OOSG v2 metadata ($0F:FED0..$0F:FEEF), 5-world $DF..$FE window tables
; ($5D:FC00..$5D:FDDF) and the world-select block ($5D:FDE0..$5D:FF01).
; Base ROM states:
;   no header      -> emit all of it (World 2 keeps yaze-saved bank $23 rows).
;   staged v1      -> upgrade: copy the v1 planes (stride $80) into the v2
;                     layout, World 4 empty, default world-select block.
;   staged v2      -> keep header, tables and world-select (yaze edits persist).
; !GfxSheet_WorldSelectOwned tells the generated sheet_overrides.asm whether
; its source-spec window_worlds may rewrite the world-select block.
!GfxSheet_WorldSelectOwned = 1
!GfxSheet_OosgStagedV1 = 0
if read4(!OOSG_META_ADDR) == $47534F4F
  if read2(!OOSG_META_ADDR+4) == !OOSG_VERSION
    !GfxSheet_WorldSelectOwned = 0
  else
    assert read2(!OOSG_META_ADDR+4) == $0001, "Unsupported OOSG header version on base ROM"
    assert read1(!OOSG_META_ADDR+8) == !OOSG_V1_WORLD_COUNT, "Unexpected OOSG v1 world_count on base ROM"
    assert read2(!OOSG_META_ADDR+10) == !OOSG_V1_PLANE_STRIDE, "Unexpected OOSG v1 plane_stride on base ROM"
    assert read4(!OOSG_META_ADDR+$1C) == $00000000, "OOSG v1 header +0x1C must be zero to upgrade to v2"
    !GfxSheet_OosgStagedV1 = 1
  endif
  assert read1(!OOSG_META_ADDR+6) == !OOSG_WINDOW_BASE, "Unexpected OOSG window_base on base ROM"
  assert read1(!OOSG_META_ADDR+7) == !OOSG_WINDOW_COUNT, "Unexpected OOSG window_count on base ROM"
  assert read3(!OOSG_META_ADDR+12) == GfxSheet_WindowBank, "Staged OOSG header window table pointer mismatch (expected $5DFC00)"
else
  !oosg_chk = 0
  while !oosg_chk < 32
    assert read1(!OOSG_META_ADDR+!oosg_chk) == $FF || read1(!OOSG_META_ADDR+!oosg_chk) == $00, "Unexpected data in $0F:FED0..$0F:FEEF before OOSG init"
    !oosg_chk #= !oosg_chk+1
  endwhile
endif

if !GfxSheet_WorldSelectOwned == 1
  ; The v2 tables past the v1 planes and the world-select block must be free.
  !oosg_chk = $5DFC00
  if !GfxSheet_OosgStagedV1 == 1
    !oosg_chk = $5DFC00+(3*!OOSG_V1_PLANE_STRIDE)
  endif
  while !oosg_chk < GfxSheet_WorldSelectEnd
    assert read1(!oosg_chk) == $FF || read1(!oosg_chk) == $00, "Unexpected data in $5D:FC00..$5D:FF01 before OOSG v2 init"
    !oosg_chk #= !oosg_chk+1
  endwhile

  org $0FFED0 ; @hook module=Core name=GfxSheet_OosgHeader kind=data expected_m=none expected_x=none protected_size=32
    assert pc() == !OOSG_META_ADDR
    db $4F, $4F, $53, $47           ; +0x00: ASCII "OOSG" magic (immune to Asar text tables)
    dw !OOSG_VERSION                ; +0x04: version 2
    db !OOSG_WINDOW_BASE            ; +0x06: $DF
    db !OOSG_WINDOW_COUNT           ; +0x07: 32 ($DF..$FE)
    db !OOSG_WORLD_COUNT            ; +0x08: 5 (0=LW, 1=DW, 2=Special, 3=Dungeon, 4=Minish)
    db $00                          ; +0x09: flags
    dw !OOSG_PLANE_STRIDE           ; +0x0A: 160 ($00A0)
    dl GfxSheet_WindowBank : db $00 ; +0x0C: $005DFC00
    dl GfxSheet_Bank       : db $00 ; +0x10: $0023FD00
    dl GfxSheet_High       : db $00 ; +0x14: $0023FE00
    dl GfxSheet_Low        : db $00 ; +0x18: $0023FF00
    dl GfxSheet_WorldSelect : db $00 ; +0x1C: $005DFDE0 world-select block
    assert pc() == $0FFEF0

  ; shift = pointer byte (16 bank, 8 high, 0 low); plane = its v1 table.
  macro GfxSheetWindowEmit(shift, plane)
    !oosg_w = 0
    while !oosg_w < !OOSG_WORLD_COUNT
      !oosg_s = 0
      while !oosg_s < !OOSG_WINDOW_COUNT
        !oosg_g = !OOSG_WINDOW_BASE+!oosg_s
        !oosg_keep = 0
        if !GfxSheet_OosgStagedV1 == 1
          if !oosg_w < !OOSG_V1_WORLD_COUNT
            db read1($5DFC00+(<plane>*!OOSG_V1_PLANE_STRIDE)+(!oosg_w*!OOSG_WINDOW_COUNT)+!oosg_s)
          else
            db $00
          endif
        else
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
        endif
        !oosg_s #= !oosg_s+1
      endwhile
      !oosg_w #= !oosg_w+1
    endwhile
  endmacro

  org $5DFC00
    assert pc() == GfxSheet_WindowBank
    %GfxSheetWindowEmit(16, 0)
    assert pc() == GfxSheet_WindowHigh
    %GfxSheetWindowEmit(8, 1)
    assert pc() == GfxSheet_WindowLow
    %GfxSheetWindowEmit(0, 2)
    assert pc() == GfxSheet_WorldSelect
    ; Default world-select: every map reads its $8A>>6 world, no room overrides.
    db !OOSG_MAP_COUNT, $00
    !oosg_m = 0
    while !oosg_m < !OOSG_MAP_COUNT
      db !oosg_m>>6
      !oosg_m #= !oosg_m+1
    endwhile
    assert pc() == GfxSheet_WorldSelectRooms
    !oosg_m = 0
    while !oosg_m < !OOSG_ROOM_CAPACITY*3
      db $FF
      !oosg_m #= !oosg_m+1
    endwhile
    assert pc() == GfxSheet_WorldSelectEnd
    assert GfxSheet_WorldSelectEnd-GfxSheet_WorldSelect == !OOSG_SELECT_SIZE
else
  assert read1(!OOSG_META_ADDR+8) == !OOSG_WORLD_COUNT, "Unexpected OOSG world_count on base ROM"
  assert read2(!OOSG_META_ADDR+10) == !OOSG_PLANE_STRIDE, "Unexpected OOSG plane_stride on base ROM"
  assert read3(!OOSG_META_ADDR+$1C) == GfxSheet_WorldSelect, "Staged OOSG v2 world-select pointer mismatch (expected $5DFDE0)"
  assert read1(GfxSheet_WorldSelect) == !OOSG_MAP_COUNT, "Staged OOSG v2 world-select map count is not $C0"
endif

; World half of GfxSheet_WindowIdx, called with JSL from bank $23.
; Input: M=8, X=16. Output: Carry=0 -> A = world<<5;
;   Carry=1 -> $8A >= $C0 or an invalid (>= 5) world: fall back to the global row.
; Overworld ($1B == 0): world = map table[$8A].
; Indoors ($1B != 0): world = room list entry for $A0, else 3 (Dungeon).
; Clobbers A and X; preserves Y.
org $5DFF10
GfxSheet_WindowWorld:
{
  LDA.l $7E001B : BNE .room
  LDA.l $7E008A : CMP.b #!OOSG_MAP_COUNT : BCS .done
  XBA : LDA.b #$00 : XBA : TAX
  LDA.l GfxSheet_WorldSelectMaps,X
.world
  CMP.b #!OOSG_WORLD_COUNT : BCS .done
  ASL #5
  CLC
.done
  RTL
.room
  LDA.l GfxSheet_WorldSelect+1 : BEQ .dungeon
  PHY
  XBA : LDA.b #$00 : XBA : TAY
  LDX.w #$0000
  REP #$20
.scan
  LDA.l GfxSheet_WorldSelectRooms,X : CMP.l $7E00A0 : BEQ .found
  INX #3
  DEY : BNE .scan
  SEP #$20
  PLY
.dungeon
  LDA.b #$03
  BRA .world
.found
  SEP #$20
  PLY
  LDA.l GfxSheet_WorldSelectRooms+2,X
  BRA .world
}
assert pc() <= $5E0000, "GfxSheet_WindowWorld overran bank $5D"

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
