; Semantic SOURCE quadrant words, independent of resident VRAM remapping.
; Experimental record413: sorted (physical page, local12bit ID, TL,TR,BL,BR),
; six LE16 words; all-FF trailing padding. No new runtime data format.
; Default OFF and unbound. The enabled module installs guarded collision
; and action source-word hooks. Ordinary Build still refuses revision5.
; A future producer
; must authenticate the directory/413 CRC and extents before binding these
; constants. Structural assembly checks below do not replace authentication.
if not(defined("SPECIAL_OVERWORLD_SEMANTIC_ENABLED"))
  !SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 0
endif
assert !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 0 || !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
assert defined("SPECIAL_OVERWORLD_SEMANTIC_REVISION")
assert !SPECIAL_OVERWORLD_SEMANTIC_REVISION == 5
assert defined("SPECIAL_OVERWORLD_SEMANTIC_CAPACITY")
assert !SPECIAL_OVERWORLD_SEMANTIC_CAPACITY == 160 || !SPECIAL_OVERWORLD_SEMANTIC_CAPACITY == 192
assert defined("SPECIAL_OVERWORLD_SEMANTIC_ROWS")
assert defined("SPECIAL_OVERWORLD_SEMANTIC_COUNT")
assert defined("SPECIAL_OVERWORLD_SEMANTIC_CODE_BASE")
assert defined("SPECIAL_OVERWORLD_SEMANTIC_CODE_END")
assert !SPECIAL_OVERWORLD_SEMANTIC_COUNT > 0
assert !SPECIAL_OVERWORLD_SEMANTIC_ROWS >= $008000 && !SPECIAL_OVERWORLD_SEMANTIC_ROWS <= $FFFFFF
assert !SPECIAL_OVERWORLD_SEMANTIC_ROWS&$8000
assert (!SPECIAL_OVERWORLD_SEMANTIC_ROWS>>16) != $7E && (!SPECIAL_OVERWORLD_SEMANTIC_ROWS>>16) != $7F
assert (!SPECIAL_OVERWORLD_SEMANTIC_ROWS&$FFFF)+(!SPECIAL_OVERWORLD_SEMANTIC_COUNT*12) <= $10000
assert !SPECIAL_OVERWORLD_SEMANTIC_CODE_BASE >= $008000 && !SPECIAL_OVERWORLD_SEMANTIC_CODE_BASE <= $FFFFFF
assert !SPECIAL_OVERWORLD_SEMANTIC_CODE_BASE&$8000
assert (!SPECIAL_OVERWORLD_SEMANTIC_CODE_BASE>>16) != $7E && (!SPECIAL_OVERWORLD_SEMANTIC_CODE_BASE>>16) != $7F
assert !SPECIAL_OVERWORLD_SEMANTIC_CODE_END > !SPECIAL_OVERWORLD_SEMANTIC_CODE_BASE
assert (!SPECIAL_OVERWORLD_SEMANTIC_CODE_BASE>>16) == ((!SPECIAL_OVERWORLD_SEMANTIC_CODE_END-1)>>16)
assert !SPECIAL_OVERWORLD_SEMANTIC_CODE_END <= !SPECIAL_OVERWORLD_SEMANTIC_ROWS || !SPECIAL_OVERWORLD_SEMANTIC_CODE_BASE >= !SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!SPECIAL_OVERWORLD_SEMANTIC_COUNT*12)
; Validate the exact immutable source extent before code emission. A malformed
; row/order/padding is an assembly refusal, never an ambiguous runtime match.
!semantic_i = 0
!semantic_last_page #= 0
!semantic_last_id #= 0
!semantic_padding = 0
!semantic_mask_lo #= 0
!semantic_mask_hi #= 0
while !semantic_i < !SPECIAL_OVERWORLD_SEMANTIC_COUNT
  !semantic_at #= !SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!semantic_i*12)
  !semantic_page #= read2(!semantic_at)
  !semantic_id #= read2(!semantic_at+2)
  if !semantic_page == $FFFF
    !semantic_padding = 1
    assert read4(!semantic_at) == $FFFFFFFF && read4(!semantic_at+4) == $FFFFFFFF && read4(!semantic_at+8) == $FFFFFFFF, "Malformed semantic padding"
  else
    assert !semantic_padding == 0, "Semantic row follows padding"
    assert !semantic_page >= $80 && !semantic_page < !SPECIAL_OVERWORLD_SEMANTIC_CAPACITY, "Invalid semantic page"
    assert !semantic_id <= $FFF, "Invalid semantic local ID"
    if !semantic_page == !semantic_last_page
      assert !semantic_id > !semantic_last_id, "Unsorted or duplicate semantic row"
    else
      assert !semantic_page > !semantic_last_page, "Unsorted or duplicate semantic row"
    endif
    if !semantic_page < $A0
      !semantic_mask_lo #= !semantic_mask_lo|(1<<(!semantic_page-$80))
    else
      !semantic_mask_hi #= !semantic_mask_hi|(1<<(!semantic_page-$A0))
    endif
    !semantic_last_page #= !semantic_page
    !semantic_last_id #= !semantic_id
  endif
  !semantic_i #= !semantic_i+1
endwhile

pushpc
org !SPECIAL_OVERWORLD_SEMANTIC_CODE_BASE
Lyra_SemanticCodeStart:
; M16/X16. A=original global word, X=explicit physical page,
; Y=local Tile16*8+quadrant*2 (TL0,TR2,BL4,BR6).
; Return A=effective source word; preserve ALL P/X/Y/DBR/D and scratch.
; Invalid query/missing row returns the supplied original word exactly.
; Uses O(1) compile-time page range [low, high) so empty pages exit in 0
; iterations and populated pages binary-search only their own ID slice.
Lyra_SemanticSparseSourceWord:
    PHP
.dispatch:
    ; Large readers have room to index each page by the upper four Tile16 ID bits.
    ; Small code reservations retain their existing page-only lookup.
if !SPECIAL_OVERWORLD_SEMANTIC_CODE_END-!SPECIAL_OVERWORLD_SEMANTIC_CODE_BASE >= $1000
    BRL Lyra_SemanticBlockReader
endif
    PHX : PHY : PHA : CLD
    TYA : AND.w #$8001 : BNE .restore
    TXA : CMP.w #$0080 : BCC .restore
    CMP.w #!SPECIAL_OVERWORLD_SEMANTIC_CAPACITY : BCS .restore
    SEC : SBC.w #$0080 : ASL : TAX
    LDA.l Lyra_SemanticPageStart|$800000, X
    CMP.l Lyra_SemanticPageStart+2|$800000, X : BCS .restore
    PHA ; low
    LDA.l Lyra_SemanticPageStart+2|$800000, X : PHA ; high
    TYA : LSR : LSR : LSR : PHA ; local ID
    ; stack: id($01), high($03), low($05), nativeword($07), nativeY($09), nativeX($0B), P($0D)
.search:
    LDA $05,S : CMP $03,S : BCS .missing
    CLC : ADC $03,S : LSR : PHA ; midpoint ($01,S); id=$03, high=$05, low=$07, word=$09, Y=$0B
    ASL : ASL : PHA : ASL : CLC : ADC $01,S : TAX : PLA
    LDA.l (!SPECIAL_OVERWORLD_SEMANTIC_ROWS+2)|$800000, X
    CMP $03,S : BCC .higher : BNE .lower
    TXA : CLC : ADC.w #$0004 : PHA
    LDA $0D,S : AND.w #$0006 : CLC : ADC $01,S : TAX : PLA
    LDA.l (!SPECIAL_OVERWORLD_SEMANTIC_ROWS)|$800000, X
    STA $09,S
    PLA ; mid
.missing:
    PLA : PLA : PLA ; id,high,low
.restore:
    PLA : PLY : PLX : PLP : RTL
.higher:
    PLA : INC : STA $05,S : BRA .search
.lower:
    PLA : STA $03,S : BRA .search
!sem_sparse_end #= pc()

; Adapter for the guarded native $008864 hook (M16/X16, native D=0).
; It reconstitutes the terrain offset lost when X became Tile16*8+quadrant*2. $00 is pixelY while
; $02 is Tile8X: preserve the native masks/shifts, do not use Link's $0700.
; Existing resident parent/area_size tables must already be authenticated.
; Explicit authenticated code binding is required; ordinary Build does not
; enable this module or admit revision5.
if !SPECIAL_OVERWORLD_RESIDENT_ENABLED == 1
assert !SPECIAL_OVERWORLD_SEMANTIC_CAPACITY == !SPECIAL_OVERWORLD_RESIDENT_END
assert !SPECIAL_OVERWORLD_SEMANTIC_CODE_END <= !LYRA_CURRENT_RESIDENT_CODE_BASE || !SPECIAL_OVERWORLD_SEMANTIC_CODE_BASE >= !LYRA_CURRENT_RESIDENT_CODE_END
Lyra_SemanticCollisionWord:
    ; Ultra-fast no-PHP exits for LW (< $40), Eon Abyss ($40..$7F), and indoors ($1B != 0).
    ; Only LDA/AND/EOR/TXA execute before PHP so C/V/D/I/M/X stay untouched; final LDA supplies N/Z.
    LDA.l $7E008A : AND.w #$00C0 : BEQ .fast_world0
    EOR.w #$0040 : BNE .upper_range
if defined("ABYSS_TILE16_BANK_ACTIVE")
    LDA.l $7E001B : AND.w #$00FF : BNE .fast_world0
    LDA.l (!OOST_META_ADDR+$06)|$800000 : AND.w #!OOST_FLAG_WORLD1_ACTIVE : BEQ .fast_world0
    TXA : AND.w #$4000 : BNE .w1_hi
    LDA.l !OOST_WORLD1_LO_FAST, X
    RTL
.w1_hi:
    LDA.l !OOST_WORLD1_HI_BASE_FAST, X
    RTL
endif
.fast_world0:
if defined("ABYSS_TILE16_BANK_ACTIVE")
    LDA.l !OOST_WORLD0_MAP16_FAST, X
else
    LDA.l (!LYRA_CURRENT_MAP16_DEFINITIONS)|$800000, X
endif
    RTL
.upper_range:
    ; Exclude $C0..$FF (where ($8A & $C0) == $C0 -> EOR #$0040 == $0080 != $00C0).
    EOR.w #$00C0 : BNE .fast_world0
    LDA.l $7E001B : AND.w #$00FF : BNE .fast_world0
    PHP
    LDA.l $7E008A : AND.w #$00FF
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_FIRST : BCS + : BRL .fast_native : +
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_END : BCS .fast_native
    CLD : PHX : TAX
    LDA.l !LYRA_CURRENT_TABLE_parent|$800000, X : AND.w #$00FF
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_FIRST : BCC .fast_native_x
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_END : BCS .fast_native_x
    SEC : SBC.w #!SPECIAL_OVERWORLD_RESIDENT_FIRST : TAX
    LDA.l Lyra_SemanticQuadNonEmpty|$800000, X : AND.w #$00FF : BEQ .fast_native_x
if !SPECIAL_OVERWORLD_SEMANTIC_CODE_END-!SPECIAL_OVERWORLD_SEMANTIC_CODE_BASE >= $1000
    LDA $01,S : BIT.w #$8001 : BNE .resolve_page ; skip even the call for malformed offsets
    JSR Lyra_SemanticSmallPageMiss : BCC .resolve_page
    PLX : PLP
if defined("ABYSS_TILE16_BANK_ACTIVE")
    JML AbyssTile16_ReadW2X_0|$800000
else
    LDA.l (!LYRA_CURRENT_MAP16_DEFINITIONS)|$800000, X
    RTL
endif
.resolve_page:
endif
    PLX
    PHD : PHX : PHY
    PEA.w $0000 : PLD
if defined("ABYSS_TILE16_BANK_ACTIVE")
    JSL AbyssTile16_ReadW2X_0|$800000 : PHA
else
    LDA.l (!LYRA_CURRENT_MAP16_DEFINITIONS)|$800000, X : PHA
endif
    TXA : TAY
    LDA.b $00 : SEC : SBC.l $7E0708 : AND.l $7E070A
    ASL : ASL : ASL : PHA
    LDA.b $02 : SEC : SBC.l $7E070C : AND.l $7E070E
    ORA $01,S : STA $01,S : PLA
    CMP.w #$2000 : BCS .restore
    JSL Lyra_ResidentPhysicalPageLong|$800000
    BCC .restore
    TAX : PLA
    JSL Lyra_SemanticSourceWord|$800000
    PHA
.restore:
    PLA : PLY : PLX : PLD : PLP
    PHA : PLA ; replaced LDA's N/Z, all other caller flags preserved
    RTL
.fast_native_x:
    PLX
.fast_native:
    PLP
if defined("ABYSS_TILE16_BANK_ACTIVE")
    JML AbyssTile16_Read0|$800000
else
    BRL .fast_world0
endif
Lyra_SemanticCollisionWord_End:

; Explicit foreground query: A=raw terrain byte offset, X=Tile16*8+quadrant*2.
; Return source word with LDA N/Z. Preserve X/Y/DBR/D, otherP and allscratch.
; BG1 overlays are not gameplay terrain: resident visuals use host87 while
; record413 semantic rows belong to the physical page. Never infer host87 here.
Lyra_SemanticTerrainSourceWord:
    PHP
    PHA
    LDA.l $7E001B : AND.w #$00FF : BNE .fast_native
    LDA.l $7E008A : AND.w #$00FF
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_FIRST : BCC .fast_native
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_END : BCS .fast_native
    CLD : PHX : TAX
    LDA.l !LYRA_CURRENT_TABLE_parent|$800000, X : AND.w #$00FF
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_FIRST : BCC .fast_native_x
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_END : BCS .fast_native_x
    SEC : SBC.w #!SPECIAL_OVERWORLD_RESIDENT_FIRST : TAX
    LDA.l Lyra_SemanticQuadNonEmpty|$800000, X : AND.w #$00FF : BEQ .fast_native_x
if !SPECIAL_OVERWORLD_SEMANTIC_CODE_END-!SPECIAL_OVERWORLD_SEMANTIC_CODE_BASE >= $1000
    LDA $01,S : BIT.w #$8001 : BNE .resolve_page ; skip even the call for malformed offsets
    JSR Lyra_SemanticSmallPageMiss : BCC .resolve_page
    PLX : PLA : PLP
if defined("ABYSS_TILE16_BANK_ACTIVE")
    JML AbyssTile16_ReadW2X_0|$800000
else
    LDA.l (!LYRA_CURRENT_MAP16_DEFINITIONS)|$800000, X
    RTL
endif
.resolve_page:
endif
    PLX
    PLA
    PHD : PHX : PHY : PHA
    PEA.w $0000 : PLD
if defined("ABYSS_TILE16_BANK_ACTIVE")
    JSL AbyssTile16_ReadW2X_0|$800000 : PHA
else
    LDA.l (!LYRA_CURRENT_MAP16_DEFINITIONS)|$800000, X : PHA
endif
    TXA : TAY
    LDA $03,S : CMP.w #$2000 : BCS .restore
    BIT.w #$0001 : BNE .restore
    JSL Lyra_ResidentPhysicalPageLong|$800000
    BCC .restore
    TAX : PLA
    JSL Lyra_SemanticSourceWord|$800000
    PHA
.restore:
    PLA : STA $01,S : PLA
    PLY : PLX : PLD : PLP
    PHA : PLA
    RTL
.fast_native_x:
    PLX
.fast_native:
    PLA
    PLP
if defined("ABYSS_TILE16_BANK_ACTIVE")
    JML AbyssTile16_Read0|$800000
else
    LDA.l (!LYRA_CURRENT_MAP16_DEFINITIONS)|$800000, X
    RTL
endif
Lyra_SemanticTerrainSourceWord_End:

; Entrance/trigger readers keep their original terrain offset in Y; the
; adjacent probe reads Y+2. X remains the caller's Tile16*8 on return.
macro SemanticEntranceWord(name, quadrant, delta)
<name>:
    PHP : PHX : PHY : CLD
    TXA : CLC : ADC.w #<quadrant> : TAX
    TYA : CLC : ADC.w #<delta>
if defined("LYRA_TERRAIN_MEMO")
    JSL Lyra_TerrainWordMemo|$800000   ; Overworld/tile_type_fast.asm: same word, memoized
else
    JSL Lyra_SemanticTerrainSourceWord|$800000
endif
    PLY : PLX : PLP
    PHA : PLA
    RTL
endmacro
%SemanticEntranceWord(Lyra_SemanticEntrance0, 0, 0)
%SemanticEntranceWord(Lyra_SemanticEntrance2, 2, 0)
%SemanticEntranceWord(Lyra_SemanticEntrance4, 4, 0)
%SemanticEntranceWord(Lyra_SemanticEntrance6, 6, 0)
%SemanticEntranceWord(Lyra_SemanticNeighbor0, 0, 2)
%SemanticEntranceWord(Lyra_SemanticNeighbor4, 4, 2)
%SemanticEntranceWord(Lyra_SemanticNeighbor6, 6, 2)

; Capture X BEFORE native code replaces its raw terrain offset with a word
; index. DrawMap16 preserves this X even after $00/$02 become VRAM scratch.
; Execute the displaced quadrant instructions and their $06/flags/X effects
; exactly. The raw offset lives on this call's stack only. No fixed ID changes.
Lyra_SemanticTileActionWord:
    PHX
    ASL : ASL : STA.b $06
    LDA.b $00 : AND.w #$0008 : LSR : LSR : TSB.b $06
    LDA.b $02 : AND.w #$0001 : ORA.b $06 : ASL : TAX
    LDA $01,S
    JSL Lyra_SemanticTerrainSourceWord|$800000
    STA $01,S : PLA
    RTL
Lyra_SemanticHammerWord:
    PHX
    ASL : ASL : ASL : TAX
    LDA $01,S
    JSL Lyra_SemanticTerrainSourceWord|$800000
    STA $01,S : PLA
    RTL
Lyra_SemanticLiftWord:
    PHX
    ASL : ASL : STA.b $06
    LDA.b $02 : AND.w #$0008 : LSR : LSR : TSB.b $06
    LDA.b $00 : LSR : LSR : LSR : AND.w #$0001
    ORA.b $06 : ASL : TAX
    LDA $01,S
    JSL Lyra_SemanticTerrainSourceWord|$800000
    STA $01,S : PLA
    RTL
Lyra_SemanticActionWords_End:

endif
if not(defined("SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED"))
  !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED = 0
endif
assert !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED == 0 || !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED == 1
if !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED == 1
assert !SPECIAL_OVERWORLD_NATIVE == 1 && !SPECIAL_OVERWORLD_RESIDENT_ENABLED == 1
; M16/X16, X=source character 0..511. SkyTileType has already pushed P.
; Long accesses preserve D/DBR/X/Y and all scratch. Restore P before the
; full-word table LDA so its N/Z exactly replace the original LDA's N/Z.
; The complete size byte must be 0; reserved size bits cannot qualify.
Lyra_SourceTileType:
    CPX.w #$0200 : BCS .legacy
    LDA.l $7E001B : AND.w #$00FF : BNE .legacy
    LDA.l $7E008A : CMP.w #$0090 : BNE .legacy
    LDA.l $7E040A : CMP.w #$0090 : BNE .legacy
    LDA.l (!LYRA_CURRENT_TABLE_parent+$0090)|$800000 : AND.w #$00FF
    CMP.w #$0090 : BNE .legacy
    LDA.l (!LYRA_CURRENT_TABLE_area_size+$0090)|$800000 : AND.w #$00FF
    BNE .legacy
    PLP
    LDA.l Lyra_SourceTileTypes90|$800000, X
    RTL
.legacy:
    JML Oracle_Lyra_SourceTileTypeLegacy|$800000
Lyra_SourceTileType_End:
assert defined("SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_TABLE_BASE")
assert !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_TABLE_BASE >= !SPECIAL_OVERWORLD_SEMANTIC_CODE_BASE
assert !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_TABLE_BASE+$0201 <= !SPECIAL_OVERWORLD_SEMANTIC_CODE_END
assert pc() <= !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_TABLE_BASE, "Semantic code reaches source attribute table"
; Keep the untouched gap and table reservation in this bounded semantic block.
; A second org would create a separate, unbounded manifest hook.
skip !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_TABLE_BASE-pc()
Lyra_SourceTileTypes90:
    ; The existing managed native-data include emits the authenticated bytes
    ; here after code assembly. The compiled seal verifies all513 bytes,
    ; including the original sentinel for the M16 read at character $1FF.
    skip $0201
Lyra_SourceTileTypes90_End:
assert Lyra_SourceTileTypes90_End-Lyra_SourceTileTypes90 == $0201
assert (Lyra_SourceTileTypes90&$FFFF)+$0201 <= $10000
endif

; Compile-time O(1) page range index (65 words = 130B) and parent-quadrant
; presence table (64B) derived directly from validated record413 rows.
Lyra_SemanticPageStart:
!sem_cursor = 0
!sem_page = $80
while !sem_page < $C0
  while !sem_cursor < !SPECIAL_OVERWORLD_SEMANTIC_COUNT && read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!sem_cursor*12)) < !sem_page
    !sem_cursor #= !sem_cursor+1
  endwhile
  dw !sem_cursor
  !sem_page #= !sem_page+1
endwhile
while !sem_cursor < !SPECIAL_OVERWORLD_SEMANTIC_COUNT && read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!sem_cursor*12)) < $FFFF
  !sem_cursor #= !sem_cursor+1
endwhile
dw !sem_cursor

Lyra_SemanticQuadNonEmpty:
!sem_p = 0
while !sem_p < 64
  !sem_hit #= 0
  if !sem_p < 32
    if (!semantic_mask_lo>>!sem_p)&1
      !sem_hit #= 1
    endif
  else
    if (!semantic_mask_hi>>(!sem_p-32))&1
      !sem_hit #= 1
    endif
  endif
  !sem_q #= !sem_p+1
  if !sem_q < 32
    if (!semantic_mask_lo>>!sem_q)&1
      !sem_hit #= 1
    endif
  elseif !sem_q < 64
    if (!semantic_mask_hi>>(!sem_q-32))&1
      !sem_hit #= 1
    endif
  endif
  !sem_q #= !sem_p+8
  if !sem_q < 32
    if (!semantic_mask_lo>>!sem_q)&1
      !sem_hit #= 1
    endif
  elseif !sem_q < 64
    if (!semantic_mask_hi>>(!sem_q-32))&1
      !sem_hit #= 1
    endif
  endif
  !sem_q #= !sem_p+9
  if !sem_q < 32
    if (!semantic_mask_lo>>!sem_q)&1
      !sem_hit #= 1
    endif
  elseif !sem_q < 64
    if (!semantic_mask_hi>>(!sem_q-32))&1
      !sem_hit #= 1
    endif
  endif
  db !sem_hit
  !sem_p #= !sem_p+1
endwhile

if !SPECIAL_OVERWORLD_SEMANTIC_CODE_END-!SPECIAL_OVERWORLD_SEMANTIC_CODE_BASE >= $1000
if !SPECIAL_OVERWORLD_RESIDENT_ENABLED == 1
; Both callers have pushed the original definition offset in X, then called
; this routine. X now indexes the parent's semantic-mask table. A small
; area's valid terrain offsets always resolve to that parent; a native ID
; outside its authored range can therefore skip physical-page resolution.
Lyra_SemanticSmallPageMiss:
    PHX
    LDA.l $7E008A : AND.w #$00FF : TAX
    LDA.l !LYRA_CURRENT_TABLE_area_size|$800000, X : AND.w #$00FF : BEQ .small
    PLX : CLC : RTS
.small:
    PLA : ASL #2 : TAX
    LDA $03,S                       ; original Tile16*8 + quadrant*2
    CMP.l Lyra_SemanticSmallPageBounds|$800000, X : BCC .missing
    CMP.l (Lyra_SemanticSmallPageBounds+2)|$800000, X
    RTS                             ; carry set at or above exclusive end
.missing:
    SEC : RTS

Lyra_SemanticSmallPageBounds:
!sem_cursor = 0
!sem_bound_page = $80
while !sem_bound_page < !SPECIAL_OVERWORLD_SEMANTIC_CAPACITY
  !sem_bound_begin #= !sem_cursor
  while !sem_cursor < !SPECIAL_OVERWORLD_SEMANTIC_COUNT && read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!sem_cursor*12)) == !sem_bound_page
    !sem_cursor #= !sem_cursor+1
  endwhile
  if !sem_cursor == !sem_bound_begin
    dw $0000, $0000
  else
    dw read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!sem_bound_begin*12)+2)*8
    dw (read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+((!sem_cursor-1)*12)+2)+1)*8
  endif
  !sem_bound_page #= !sem_bound_page+1
endwhile

endif

; Entry from sparse dispatch with the caller's P already on the stack.
; Block start indices have the same row units as the original page ranges.
Lyra_SemanticBlockReader:
    PHX : PHY : PHA : CLD
    TYA : AND.w #$8001 : BNE .restore
    TXA : CMP.w #$0080 : BCC .restore
    CMP.w #!SPECIAL_OVERWORLD_SEMANTIC_CAPACITY : BCS .restore
    AND.w #$003F : ASL #5 : PHA
    TYA : XBA : AND.w #$0078 : LSR #2 : ORA $01,S : TAX : PLA
    LDA.l Lyra_SemanticBlockStart|$800000, X
    CMP.l (Lyra_SemanticBlockStart+2)|$800000, X : BCS .restore
    PHA
    LDA.l (Lyra_SemanticBlockStart+2)|$800000, X : PHA
    TYA : LSR #3 : PHA
    BRL Lyra_SemanticSparseSourceWord_search
.restore:
    PLA : PLY : PLX : PLP : RTL

Lyra_SemanticBlockStart:
!sem_cursor = 0
!sem_page = $80
while !sem_page < !SPECIAL_OVERWORLD_SEMANTIC_CAPACITY
  !sem_bucket = 0
  while !sem_bucket < 16
    dw !sem_cursor
    while !sem_cursor < !SPECIAL_OVERWORLD_SEMANTIC_COUNT && read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!sem_cursor*12)) == !sem_page && (read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!sem_cursor*12)+2)>>8) == !sem_bucket
      !sem_cursor #= !sem_cursor+1
    endwhile
    !sem_bucket #= !sem_bucket+1
  endwhile
  !sem_page #= !sem_page+1
endwhile
while !sem_cursor < !SPECIAL_OVERWORLD_SEMANTIC_COUNT && read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!sem_cursor*12)) < $FFFF
  !sem_cursor #= !sem_cursor+1
endwhile
dw !sem_cursor
endif

; Large consecutive runs (the terrace has 255 rows per physical page) can
; resolve a quadrant directly. Only specialize complete, validated pages.
; Emit at the end so small code allocations can keep using the binary search.
; Y = id*8 + quadrant*2. Add (Y >> 1) & $3FFC to obtain id*12 + quadrant*2.
macro SemanticDensePage(page, first, count, row)
    CPX.w #<page> : BNE ?next
    CPY.w #(<first>*8) : BCC ?unchanged
    CPY.w #((<first>+<count>)*8) : BCS ?unchanged
    PHX : PHA
    TYA : LSR : BCS ?odd
    AND.w #$3FFC
    PHY : CLD : ADC $01,S : TAX : PLY ; even Y left carry clear
    PLA
    !sem_word_bias #= (!SPECIAL_OVERWORLD_SEMANTIC_ROWS|$800000)+4+((<row>-<first>)*12)
    LDA.l !sem_word_bias, X
    PLX : PLP : RTL
?odd:
    PLA : PLX
?unchanged:
    PLP : RTL
?next:
endmacro

; A densely populated group of 256 local IDs can have holes. Map each ID
; to its ordinal among the registered rows. A hole returns the input word.
macro SemanticDenseBucket(page, bucket, count, begin)
    CPX.w #<page> : BNE ?skip
    CPY.w #(<bucket>*$0800) : BCC ?skip
    CPY.w #((<bucket>+1)*$0800) : BCC ?lookup
?skip:
    BRL ?next
?lookup:
    PHX : PHA
    TYA : LSR : BCS ?missing
    LSR #2 : AND.w #$00FF : TAX
    LDA.l ?table|$800000, X : AND.w #$00FF
    CMP.w #<count> : BCS ?missing
    CLD : ASL #2 : PHA : ASL : CLC : ADC $01,S : STA $01,S
    TYA : AND.w #$0006 : CLC : ADC $01,S : TAX : PLA : PLA
    !sem_group_words #= (!SPECIAL_OVERWORLD_SEMANTIC_ROWS|$800000)+4+(<begin>*12)
    LDA.l !sem_group_words, X
    PLX : PLP : RTL
?missing:
    PLA : PLX : PLP : RTL
?table:
    !sem_ordinal = 0
    !sem_id = 0
    while !sem_id < 256
      if !sem_ordinal < <count> && read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+((<begin>+!sem_ordinal)*12)+2) == ((<bucket>*256)+!sem_id)
        db !sem_ordinal
        !sem_ordinal #= !sem_ordinal+1
      else
        db $FF
      endif
      !sem_id #= !sem_id+1
    endwhile
    assert !sem_ordinal == <count>
?next:
endmacro

!sem_dense_pages = 0
!sem_cursor = 0
while !sem_cursor < !SPECIAL_OVERWORLD_SEMANTIC_COUNT
  !sem_page #= read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!sem_cursor*12))
  if !sem_page == $FFFF
    !sem_cursor #= !SPECIAL_OVERWORLD_SEMANTIC_COUNT
  else
    !sem_begin #= !sem_cursor
    while !sem_cursor < !SPECIAL_OVERWORLD_SEMANTIC_COUNT && read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!sem_cursor*12)) == !sem_page
      !sem_cursor #= !sem_cursor+1
    endwhile
    !sem_count #= !sem_cursor-!sem_begin
    !sem_first #= read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!sem_begin*12)+2)
    !sem_last #= read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+((!sem_cursor-1)*12)+2)
    if !sem_count >= 128 && !sem_last-!sem_first+1 == !sem_count && pc()+48 <= !SPECIAL_OVERWORLD_SEMANTIC_CODE_END
      if !sem_dense_pages == 0
Lyra_SemanticSourceWord:
        PHP
      endif
      !sem_dense_pages #= !sem_dense_pages+1
      %SemanticDensePage(!sem_page, !sem_first, !sem_count, !sem_begin)
    endif
  endif
endwhile
; Allocate direct bucket lookups after the cheaper consecutive-page readers.
; Each candidate needs room for its code, 256 ordinal bytes and the dispatch.
!sem_cursor = 0
while !sem_cursor < !SPECIAL_OVERWORLD_SEMANTIC_COUNT && pc()+$160 <= !SPECIAL_OVERWORLD_SEMANTIC_CODE_END
  !sem_page #= read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!sem_cursor*12))
  if !sem_page == $FFFF
    !sem_cursor #= !SPECIAL_OVERWORLD_SEMANTIC_COUNT
  else
    !sem_begin #= !sem_cursor
    while !sem_cursor < !SPECIAL_OVERWORLD_SEMANTIC_COUNT && read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!sem_cursor*12)) == !sem_page
      !sem_cursor #= !sem_cursor+1
    endwhile
    !sem_first #= read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!sem_begin*12)+2)
    !sem_last #= read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+((!sem_cursor-1)*12)+2)
    ; Consecutive pages of this size already have a direct reader above.
    if !sem_cursor-!sem_begin >= 128 && !sem_last-!sem_first+1 != !sem_cursor-!sem_begin
      !sem_group #= !sem_begin
      while !sem_group < !sem_cursor && pc()+$160 <= !SPECIAL_OVERWORLD_SEMANTIC_CODE_END
        !sem_group_begin #= !sem_group
        !sem_bucket #= read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!sem_group*12)+2)>>8
        while !sem_group < !sem_cursor && (read2(!SPECIAL_OVERWORLD_SEMANTIC_ROWS+(!sem_group*12)+2)>>8) == !sem_bucket
          !sem_group #= !sem_group+1
        endwhile
        !sem_group_count #= !sem_group-!sem_group_begin
        ; A populated page can split one landmark across several buckets.
        ; Even a 16-row group costs four decisions on every quadrant probe.
        if !sem_group_count >= 16
          if !sem_dense_pages == 0
Lyra_SemanticSourceWord:
            PHP
          endif
          !sem_dense_pages #= !sem_dense_pages+1
          %SemanticDenseBucket(!sem_page, !sem_bucket, !sem_group_count, !sem_group_begin)
        endif
      endwhile
    endif
  endif
endwhile
if !sem_dense_pages > 0
    BRL Lyra_SemanticSparseSourceWord_dispatch
Lyra_SemanticSourceWord_End:
else
Lyra_SemanticSourceWord = !SPECIAL_OVERWORLD_SEMANTIC_CODE_BASE
Lyra_SemanticSourceWord_End = !sem_sparse_end
endif

Lyra_SemanticCodeEnd:
assert pc() <= !SPECIAL_OVERWORLD_SEMANTIC_CODE_END, "Semantic code exceeds explicit bound"
pullpc

; Semantic source loads: bind only the existing explicitly enabled module.
; The visual mutable 1BC9/1BCA loads remain resident VRAM-word consumers.
if !SPECIAL_OVERWORLD_RESIDENT_ENABLED == 1
pushpc
; Replace only LDA.l Map16Definitions,X. The following STA $06, character
; mask and SkyTileType/H-flip continuation retain their original ownership.
assert read4($008864) == ((!LYRA_CURRENT_MAP16_DEFINITIONS<<8)|$BF) || read4($008864) == (((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)<<8)|$BF), "Semantic collision source read moved"
org $008864 ; @hook module=Overworld kind=jsl target=Lyra_SemanticCollisionWord expected_m=16 expected_x=16 protected_size=4
    JSL Lyra_SemanticCollisionWord|$800000
assert pc() == $008868
; Active vanilla special-transition callers retain GetMap16Tile Y=raw offset
; and X=Tile16*8. The dormant special_areas.asm is not an active caller.
assert read4($0EDE4E) == ((!LYRA_CURRENT_MAP16_DEFINITIONS<<8)|$BF) || read4($0EDE4E) == (((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)<<8)|$BF), "Semantic special transition source read moved"
org $0EDE4E ; @hook module=Overworld kind=jsl target=Lyra_SemanticEntrance0 expected_m=16 expected_x=16 protected_size=4
    JSL Lyra_SemanticEntrance0|$800000
assert pc() == $0EDE52
assert read4($0EDEE8) == ((!LYRA_CURRENT_MAP16_DEFINITIONS<<8)|$BF) || read4($0EDEE8) == (((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)<<8)|$BF), "Semantic special transition source read moved"
org $0EDEE8 ; @hook module=Overworld kind=jsl target=Lyra_SemanticEntrance0 expected_m=16 expected_x=16 protected_size=4
    JSL Lyra_SemanticEntrance0|$800000
assert pc() == $0EDEEC
assert read1($1BBEDF) == $0A, "Semantic action prefix moved"
assert read1($1BBEE0) == $0A, "Semantic action prefix moved"
assert read1($1BBEE1) == $85, "Semantic action prefix moved"
assert read1($1BBEE2) == $06, "Semantic action prefix moved"
assert read1($1BBEE3) == $A5, "Semantic action prefix moved"
assert read1($1BBEE4) == $00, "Semantic action prefix moved"
assert read1($1BBEE5) == $29, "Semantic action prefix moved"
assert read1($1BBEE6) == $08, "Semantic action prefix moved"
assert read1($1BBEE7) == $00, "Semantic action prefix moved"
assert read1($1BBEE8) == $4A, "Semantic action prefix moved"
assert read1($1BBEE9) == $4A, "Semantic action prefix moved"
assert read1($1BBEEA) == $04, "Semantic action prefix moved"
assert read1($1BBEEB) == $06, "Semantic action prefix moved"
assert read1($1BBEEC) == $A5, "Semantic action prefix moved"
assert read1($1BBEED) == $02, "Semantic action prefix moved"
assert read1($1BBEEE) == $29, "Semantic action prefix moved"
assert read1($1BBEEF) == $01, "Semantic action prefix moved"
assert read1($1BBEF0) == $00, "Semantic action prefix moved"
assert read1($1BBEF1) == $05, "Semantic action prefix moved"
assert read1($1BBEF2) == $06, "Semantic action prefix moved"
assert read1($1BBEF3) == $0A, "Semantic action prefix moved"
assert read1($1BBEF4) == $AA, "Semantic action prefix moved"
assert read4($1BBEF5) == ((!LYRA_CURRENT_MAP16_DEFINITIONS<<8)|$BF) || read4($1BBEF5) == (((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)<<8)|$BF), "Semantic action source read moved"
org $1BBEDF ; @hook module=Overworld kind=jsl target=Lyra_SemanticTileActionWord expected_m=16 expected_x=16 protected_size=26
    JSL Lyra_SemanticTileActionWord|$800000 : NOP #22
assert pc() == $1BBEF9
assert read1($1BBF1E) == $0A, "Semantic action prefix moved"
assert read1($1BBF1F) == $0A, "Semantic action prefix moved"
assert read1($1BBF20) == $0A, "Semantic action prefix moved"
assert read1($1BBF21) == $AA, "Semantic action prefix moved"
assert read4($1BBF22) == ((!LYRA_CURRENT_MAP16_DEFINITIONS<<8)|$BF) || read4($1BBF22) == (((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)<<8)|$BF), "Semantic action source read moved"
org $1BBF1E ; @hook module=Overworld kind=jsl target=Lyra_SemanticHammerWord expected_m=16 expected_x=16 protected_size=8
    JSL Lyra_SemanticHammerWord|$800000 : NOP #4
assert pc() == $1BBF26
assert read1($1BC027) == $0A, "Semantic action prefix moved"
assert read1($1BC028) == $0A, "Semantic action prefix moved"
assert read1($1BC029) == $85, "Semantic action prefix moved"
assert read1($1BC02A) == $06, "Semantic action prefix moved"
assert read1($1BC02B) == $A5, "Semantic action prefix moved"
assert read1($1BC02C) == $02, "Semantic action prefix moved"
assert read1($1BC02D) == $29, "Semantic action prefix moved"
assert read1($1BC02E) == $08, "Semantic action prefix moved"
assert read1($1BC02F) == $00, "Semantic action prefix moved"
assert read1($1BC030) == $4A, "Semantic action prefix moved"
assert read1($1BC031) == $4A, "Semantic action prefix moved"
assert read1($1BC032) == $04, "Semantic action prefix moved"
assert read1($1BC033) == $06, "Semantic action prefix moved"
assert read1($1BC034) == $A5, "Semantic action prefix moved"
assert read1($1BC035) == $00, "Semantic action prefix moved"
assert read1($1BC036) == $4A, "Semantic action prefix moved"
assert read1($1BC037) == $4A, "Semantic action prefix moved"
assert read1($1BC038) == $4A, "Semantic action prefix moved"
assert read1($1BC039) == $29, "Semantic action prefix moved"
assert read1($1BC03A) == $01, "Semantic action prefix moved"
assert read1($1BC03B) == $00, "Semantic action prefix moved"
assert read1($1BC03C) == $05, "Semantic action prefix moved"
assert read1($1BC03D) == $06, "Semantic action prefix moved"
assert read1($1BC03E) == $0A, "Semantic action prefix moved"
assert read1($1BC03F) == $AA, "Semantic action prefix moved"
assert read4($1BC040) == ((!LYRA_CURRENT_MAP16_DEFINITIONS<<8)|$BF) || read4($1BC040) == (((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)<<8)|$BF), "Semantic action source read moved"
org $1BC027 ; @hook module=Overworld kind=jsl target=Lyra_SemanticLiftWord expected_m=16 expected_x=16 protected_size=29
    JSL Lyra_SemanticLiftWord|$800000 : NOP #25
assert pc() == $1BC044
pullpc
endif
endif