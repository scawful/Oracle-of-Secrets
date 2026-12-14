; =============================================================================
; Overworld/abyss_tile16_bank.asm — OOST v1 Dedicated World-1 Tile16 Bank
; =============================================================================
; Purpose:
;   Gives World 1 (Eon Abyss, overworld areas $40..$7F) and World 2 (Special
;   Overworld / Lyra, areas $80..$BF) their own dedicated 4,096-entry (32 KiB)
;   Tile16 definition tables, each split cleanly across two 100% empty 16 KiB
;   upper half-banks in the 4 MB ROM:
;     - World 1 Low  (0x000..0x7FF, 16 KiB): $64:C000..$64:FFFF (PC 0x324000, FastROM $E4:C000)
;     - World 1 High (0x800..0xFFF, 16 KiB): $67:C000..$67:FFFF (PC 0x33C000, FastROM $E7:C000)
;     - World 2 Low  (0x000..0x7FF, 16 KiB): $21:C000..$21:FFFF (PC 0x10C000, FastROM $A1:C000)
;     - World 2 High (0x800..0xFFF, 16 KiB): $24:C000..$24:FFFF (PC 0x124000, FastROM $A4:C000)
;   Decouples Eon Abyss ($40..$7F) and Special Overworld ($80..$BF) from the
;   Light World ($00..$3F) $3D:8000..$3D:FFFF (PC 0x1E8000) table.
;
; Binary Contract — OOST v1 Header ($0F:FF10..$0F:FF2F, PC 0x07FF10, 32 bytes):
;   +0x00 (4B): $4F, $4F, $53, $54 ("OOST", LE u32 $54534F4F)
;   +0x04 (2B): $0001              (version = 1)
;   +0x06 (2B): flags              (bit 0 = $0001 WORLD1_ACTIVE;
;                                   bit 1 = $0002 WORLD2_ACTIVE;
;                                   bit 2 = $0004 WORLD1_SPLIT_16K;
;                                   bit 3 = $0008 WORLD2_SPLIT_16K)
;   +0x08 (2B): $1000              (tile16_count = 4096 entries = 32 KiB)
;   +0x0A (1B): $03                (world_count = 3: 0=LW, 1=DW/Abyss, 2=SW)
;   +0x0B (1B): $00                (reserved)
;   +0x0C (4B): $003D8000          (world0_snes, PC 0x1E8000)
;   +0x10 (4B): $0064C000          (world1_snes / lo 0x000..0x7FF, PC 0x324000)
;   +0x14 (4B): $0021C000          (world2_snes / lo 0x000..0x7FF, PC 0x10C000; $003D8000 when inactive)
;   +0x18 (4B): $0067C000          (world1_hi_snes / hi 0x800..0xFFF, PC 0x33C000)
;   +0x1C (4B): $0024C000          (world2_hi_snes / hi 0x800..0xFFF, PC 0x124000; 0 when inactive)
;
; Safe Fallback Contract (100% parity with Yaze / z3ed):
;   - Conditional-init stages OOST with flags = $0004 (WORLD1_SPLIT_16K=1,
;     WORLD1_ACTIVE=0) when not already present on the base ROM, and preserves
;     any editor/migrator-staged OOST header and $64:C000/$67:C000 tables
;     verbatim across Asar rebuilds.
;   - Runtime routes to $E4:C000 / $E7:C000 ONLY when:
;       ($7E008A & #$00C0) == #$0040   (World 1 Eon Abyss $40..$7F)
;       && ($7E001B & #$00FF) == #$0000 (outdoors)
;       && (read2($0FFF16) & #$0001) != 0 (OOST WORLD1_ACTIVE)
;     Otherwise falls back transparently to $BD:8000 ($3D:8000).
;
; Split-16K Zero-Subtraction Addressing Proof:
;   - X = Tile16 * 8 ($0000..$7FF8).
;   - When X < $4000 (Tile16 0x000..0x7FF): TXA : BIT.w #$4000 is Z=1 ->
;       LDA.l $E4C000+q, X reads $E4:C000..$E4:FFFE (PC 0x324000..0x327FFE).
;   - When X >= $4000 (Tile16 0x800..0xFFF): TXA : BIT.w #$4000 is Z=0 ->
;       LDA.l $E78000+q, X reads ($E7:8000+$4000)+(X-$4000)+q = $E7:C000..$E7:FFFE
;       (PC 0x33C000..0x33FFFE) with ZERO arithmetic on X and ZERO flag clobber!
;
; ABI Contract for all helpers (M=16, X=16):
;   - Uses EOR/AND/BIT only (zero CMP / zero PHP-PLP) so C, V, D, I, M, X,
;     X, Y, DBR, Direct Page, and all scratch WRAM are preserved identically
;     to the replaced vanilla LDA.l / LDA.w instructions, and N/Z reflect the
;     returned 16-bit Tile16 quadrant word in A.
;   - Code lives in Bank $6A ($6A:F000..$6A:F7FF, PC 0x357000..0x3577FF);
;     $64:C000..$64:FFFF and $67:C000..$67:FFFF are strictly editor-owned
;     World-1 Tile16 storage (zero ASM emission inside either 16 KiB slice).
; =============================================================================

!OOST_META_ADDR           = $0FFF10
!OOST_MAGIC_32            = $54534F4F ; "OOST" little-endian
!OOST_VERSION             = $0001
!OOST_FLAG_WORLD1_ACTIVE  = $0001
!OOST_FLAG_WORLD2_ACTIVE  = $0002
!OOST_FLAG_WORLD1_SPLIT   = $0004
!OOST_FLAG_WORLD2_SPLIT   = $0008
!OOST_TILE16_COUNT        = $1000
!OOST_WORLD_COUNT         = $03
!OOST_WORLD0_MAP16        = $3D8000
!OOST_WORLD0_MAP16_FAST   = $BD8000
!OOST_WORLD1_LO_MAP16     = $64C000
!OOST_WORLD1_LO_FAST      = $E4C000
!OOST_WORLD1_HI_MAP16     = $67C000
!OOST_WORLD1_HI_FAST      = $E7C000
!OOST_WORLD1_HI_BASE_FAST = $E78000   ; $E7:8000 + X ($4000..$7FF8) == $E7:C000..$E7:FFFE
!OOST_WORLD2_MAP16        = $3D8000
!OOST_WORLD2_LO_MAP16     = $21C000
!OOST_WORLD2_LO_FAST      = $A1C000
!OOST_WORLD2_HI_MAP16     = $24C000
!OOST_WORLD2_HI_FAST      = $A4C000
!OOST_WORLD2_HI_BASE_FAST = $A48000   ; $A4:8000 + X ($4000..$7FF8) == $A4:C000..$A4:FFFE
!OOST_CODE_BASE           = $6AF000
!OOST_CODE_LIMIT          = $6AF800

if not(defined("SPECIAL_OVERWORLD_RESIDENT_ENABLED"))
  !SPECIAL_OVERWORLD_RESIDENT_ENABLED = 0
endif
if not(defined("SPECIAL_OVERWORLD_SEMANTIC_ENABLED"))
  !SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 0
endif

; -----------------------------------------------------------------------------
; 1. Conditional OOST v1 Header Initialization ($0F:FF10..$0F:FF2F, 32 bytes)
; -----------------------------------------------------------------------------
pushpc
if read4(!OOST_META_ADDR) != !OOST_MAGIC_32
  !oost_chk = 0
  while !oost_chk < 32
    assert read1(!OOST_META_ADDR+!oost_chk) == $FF || read1(!OOST_META_ADDR+!oost_chk) == $00, "Unexpected data in $0F:FF10..$0F:FF2F before OOST init"
    !oost_chk #= !oost_chk+1
  endwhile
  org !OOST_META_ADDR ; @hook module=Overworld name=AbyssTile16_OostHeader kind=data expected_m=none expected_x=none protected_size=32
    assert pc() == !OOST_META_ADDR
    db $4F, $4F, $53, $54              ; +0x00: ASCII "OOST" (immune to Asar char tables)
    dw !OOST_VERSION                   ; +0x04: schema version ($0001)
    dw !OOST_FLAG_WORLD1_SPLIT         ; +0x06: flags ($0004 = SPLIT_16K, WORLD1_ACTIVE=0 until seeded)
    dw !OOST_TILE16_COUNT              ; +0x08: 4096 entries ($1000 = 32 KiB)
    db !OOST_WORLD_COUNT               ; +0x0A: 3 worlds (0=LW, 1=DW/Abyss, 2=SW)
    db $00                             ; +0x0B: reserved
    dl !OOST_WORLD0_MAP16    : db $00  ; +0x0C: $003D8000 (PC 0x1E8000)
    dl !OOST_WORLD1_LO_MAP16 : db $00  ; +0x10: $0064C000 (PC 0x324000, lo 0x000..0x7FF)
    dl !OOST_WORLD2_MAP16    : db $00  ; +0x14: $003D8000 (PC 0x1E8000)
    dl !OOST_WORLD1_HI_MAP16 : db $00  ; +0x18: $0067C000 (PC 0x33C000, hi 0x800..0xFFF)
    dd $00000000                       ; +0x1C: reserved
    assert pc() == $0FFF30
else
  assert read2(!OOST_META_ADDR+$04) == !OOST_VERSION, "Unsupported OOST header version on base ROM"
  assert (read2(!OOST_META_ADDR+$06)&!OOST_FLAG_WORLD1_SPLIT) == !OOST_FLAG_WORLD1_SPLIT, "Expected OOST WORLD1_SPLIT_16K flag on base ROM"
  assert read2(!OOST_META_ADDR+$08) == !OOST_TILE16_COUNT, "Unexpected OOST tile16_count on base ROM"
  assert read1(!OOST_META_ADDR+$0A) == !OOST_WORLD_COUNT, "Unexpected OOST world_count on base ROM"
  assert (read3(!OOST_META_ADDR+$0C)&$7FFFFF) == !OOST_WORLD0_MAP16, "Unexpected OOST world0_snes pointer on base ROM"
  assert (read3(!OOST_META_ADDR+$10)&$7FFFFF) == !OOST_WORLD1_LO_MAP16, "Unexpected OOST world1_lo_snes pointer on base ROM"
  assert (read3(!OOST_META_ADDR+$18)&$7FFFFF) == !OOST_WORLD1_HI_MAP16, "Unexpected OOST world1_hi_snes pointer on base ROM"
  if (read2(!OOST_META_ADDR+$06)&!OOST_FLAG_WORLD2_ACTIVE) != 0
    assert (read2(!OOST_META_ADDR+$06)&!OOST_FLAG_WORLD2_SPLIT) == !OOST_FLAG_WORLD2_SPLIT, "Expected OOST WORLD2_SPLIT_16K flag when WORLD2_ACTIVE is set"
    assert (read3(!OOST_META_ADDR+$14)&$7FFFFF) == !OOST_WORLD2_LO_MAP16, "Unexpected OOST world2_lo_snes pointer on base ROM"
    assert (read3(!OOST_META_ADDR+$1C)&$7FFFFF) == !OOST_WORLD2_HI_MAP16, "Unexpected OOST world2_hi_snes pointer on base ROM"
  endif
endif
pullpc

; -----------------------------------------------------------------------------
; 2. Runtime Tile16 Quadrant Reader Helpers (Bank $6A:F000..$6A:F7FF, FastROM)
; -----------------------------------------------------------------------------
macro AbyssTile16_DefineReadX(name, quad_offset)
<name>:
  LDA.l $7E008A : AND.w #$00C0 : BEQ .world0
  EOR.w #$0040 : BNE .maybe_world2
  LDA.l $7E001B : AND.w #$00FF : BNE .world0
  LDA.l (!OOST_META_ADDR+$06)|$800000 : BIT.w #!OOST_FLAG_WORLD1_ACTIVE : BEQ .world0
  TXA : BIT.w #$4000 : BNE .w1_hi
  LDA.l !OOST_WORLD1_LO_FAST+<quad_offset>, X
  RTL
.w1_hi:
  LDA.l !OOST_WORLD1_HI_BASE_FAST+<quad_offset>, X
  RTL
.maybe_world2:
  ; ($8A & $C0) == $80 -> EOR #$0040 == $00C0 -> EOR #$00C0 == 0; $C0..$FF -> $0040 != 0.
  EOR.w #$00C0 : BNE .world0
  LDA.l $7E001B : AND.w #$00FF : BNE .world0
  LDA.l (!OOST_META_ADDR+$06)|$800000 : BIT.w #!OOST_FLAG_WORLD2_ACTIVE : BEQ .world0
  TXA : BIT.w #$4000 : BNE .w2_hi
  LDA.l !OOST_WORLD2_LO_FAST+<quad_offset>, X
  RTL
.w2_hi:
  LDA.l !OOST_WORLD2_HI_BASE_FAST+<quad_offset>, X
  RTL
.world0:
  LDA.l !OOST_WORLD0_MAP16_FAST+<quad_offset>, X
  RTL
endmacro

macro AbyssTile16_DefineFull(name, quad_offset, dest)
<name>:
  LDA.l $7E008A : AND.w #$00C0 : BEQ .world0
  EOR.w #$0040 : BNE .maybe_world2
  LDA.l $7E001B : AND.w #$00FF : BNE .world0
  LDA.l (!OOST_META_ADDR+$06)|$800000 : BIT.w #!OOST_FLAG_WORLD1_ACTIVE : BEQ .world0
  PHX : TYX
  TXA : BIT.w #$4000 : BNE .w1_hi
  LDA.l !OOST_WORLD1_LO_FAST+<quad_offset>, X
  BRA .store
.w1_hi:
  LDA.l !OOST_WORLD1_HI_BASE_FAST+<quad_offset>, X
.store:
  PLX
  STA.l <dest>, X
  PHA : PLA
  RTL
.maybe_world2:
  EOR.w #$00C0 : BNE .world0
  LDA.l $7E001B : AND.w #$00FF : BNE .world0
  LDA.l (!OOST_META_ADDR+$06)|$800000 : BIT.w #!OOST_FLAG_WORLD2_ACTIVE : BEQ .world0
  PHX : TYX
  TXA : BIT.w #$4000 : BNE .w2_hi
  LDA.l !OOST_WORLD2_LO_FAST+<quad_offset>, X
  BRA .store
.w2_hi:
  LDA.l !OOST_WORLD2_HI_BASE_FAST+<quad_offset>, X
  BRA .store
.world0:
  LDA.w $8000+<quad_offset>, Y
  STA.l <dest>, X
  RTL
endmacro

; Direct World-2-or-World-0 readers for callers that already confirmed $8A is
; in $80..$BF (special_overworld_resident.asm, special_overworld_semantic.asm,
; tile_type_fast.asm). Same strict zero-flag-clobber ABI as ReadX / Full.
macro AbyssTile16_DefineReadW2X(name, quad_offset)
<name>:
  LDA.l $7E001B : AND.w #$00FF : BNE .w0
  LDA.l (!OOST_META_ADDR+$06)|$800000 : BIT.w #!OOST_FLAG_WORLD2_ACTIVE : BEQ .w0
  TXA : BIT.w #$4000 : BNE .w2_hi
  LDA.l !OOST_WORLD2_LO_FAST+<quad_offset>, X
  RTL
.w2_hi:
  LDA.l !OOST_WORLD2_HI_BASE_FAST+<quad_offset>, X
  RTL
.w0:
  LDA.l !OOST_WORLD0_MAP16_FAST+<quad_offset>, X
  RTL
endmacro

macro AbyssTile16_DefineReadW2Y(name, quad_offset)
<name>:
  LDA.l $7E001B : AND.w #$00FF : BNE .w0
  LDA.l (!OOST_META_ADDR+$06)|$800000 : BIT.w #!OOST_FLAG_WORLD2_ACTIVE : BEQ .w0
  PHX : TYX
  TXA : BIT.w #$4000 : BNE .w2_hi
  LDA.l !OOST_WORLD2_LO_FAST+<quad_offset>, X
  PLX
  ORA.w #$0000
  RTL
.w2_hi:
  LDA.l !OOST_WORLD2_HI_BASE_FAST+<quad_offset>, X
  PLX
  ORA.w #$0000
  RTL
.w0:
  LDA.w $8000+<quad_offset>, Y
  RTL
endmacro

; Direct World-1-or-World-0 readers for callers that already excluded World 2
; ($80..$BF) via LDA.l $7E008A : AND.w #$00C0 : EOR.w #$0080 : BEQ ?special
; (special_overworld_resident.asm). Entry A = ($8A & $C0) ^ $80:
;   World 1 ($40..$7F) => $00C0; World 0 ($00..$3F) => $0080; $C0..$FF => $0040.
; Preserves C, V, D, I, M, X; sets N/Z from loaded Tile16 word.
macro AbyssTile16_DefineReadNonW2(name, quad_offset)
<name>:
  EOR.w #$00C0 : BNE .world0
  LDA.l $7E001B : AND.w #$00FF : BNE .world0
  LDA.l (!OOST_META_ADDR+$06)|$800000 : BIT.w #!OOST_FLAG_WORLD1_ACTIVE : BEQ .world0
  TXA : BIT.w #$4000 : BNE .w1_hi
  LDA.l !OOST_WORLD1_LO_FAST+<quad_offset>, X
  RTL
.w1_hi:
  LDA.l !OOST_WORLD1_HI_BASE_FAST+<quad_offset>, X
  RTL
.world0:
  LDA.l !OOST_WORLD0_MAP16_FAST+<quad_offset>, X
  RTL
endmacro

macro AbyssTile16_DefineFullNonW2(name, quad_offset, dest)
<name>:
  EOR.w #$00C0 : BNE .world0
  LDA.l $7E001B : AND.w #$00FF : BNE .world0
  LDA.l (!OOST_META_ADDR+$06)|$800000 : BIT.w #!OOST_FLAG_WORLD1_ACTIVE : BEQ .world0
  PHX : TYX
  TXA : BIT.w #$4000 : BNE .w1_hi
  LDA.l !OOST_WORLD1_LO_FAST+<quad_offset>, X
  PLX
  STA.l <dest>, X
  ORA.w #$0000
  RTL
.w1_hi:
  LDA.l !OOST_WORLD1_HI_BASE_FAST+<quad_offset>, X
  PLX
  STA.l <dest>, X
  ORA.w #$0000
  RTL
.world0:
  LDA.w $8000+<quad_offset>, Y
  STA.l <dest>, X
  RTL
endmacro

pushpc
org !OOST_CODE_BASE ; @manifest-org-bank=$6A
AbyssTile16_CodeStart:

%AbyssTile16_DefineReadX(AbyssTile16_Read0, $0000)
%AbyssTile16_DefineReadX(AbyssTile16_Read2, $0002)
%AbyssTile16_DefineReadX(AbyssTile16_Read4, $0004)
%AbyssTile16_DefineReadX(AbyssTile16_Read6, $0006)

%AbyssTile16_DefineFull(AbyssTile16_Full0, $0000, $7F2000)
%AbyssTile16_DefineFull(AbyssTile16_Full1, $0002, $7F2000)
%AbyssTile16_DefineFull(AbyssTile16_Full2, $0004, $7F2040)
%AbyssTile16_DefineFull(AbyssTile16_Full3, $0006, $7F2040)

%AbyssTile16_DefineReadW2X(AbyssTile16_ReadW2X_0, $0000)
%AbyssTile16_DefineReadW2X(AbyssTile16_ReadW2X_2, $0002)
%AbyssTile16_DefineReadW2X(AbyssTile16_ReadW2X_4, $0004)
%AbyssTile16_DefineReadW2X(AbyssTile16_ReadW2X_6, $0006)

%AbyssTile16_DefineReadW2Y(AbyssTile16_ReadW2Y_0, $0000)
%AbyssTile16_DefineReadW2Y(AbyssTile16_ReadW2Y_2, $0002)
%AbyssTile16_DefineReadW2Y(AbyssTile16_ReadW2Y_4, $0004)
%AbyssTile16_DefineReadW2Y(AbyssTile16_ReadW2Y_6, $0006)

%AbyssTile16_DefineReadNonW2(AbyssTile16_Read0_NonW2, $0000)
%AbyssTile16_DefineReadNonW2(AbyssTile16_Read2_NonW2, $0002)
%AbyssTile16_DefineReadNonW2(AbyssTile16_Read4_NonW2, $0004)
%AbyssTile16_DefineReadNonW2(AbyssTile16_Read6_NonW2, $0006)

%AbyssTile16_DefineFullNonW2(AbyssTile16_Full0_NonW2, $0000, $7F2000)
%AbyssTile16_DefineFullNonW2(AbyssTile16_Full1_NonW2, $0002, $7F2000)
%AbyssTile16_DefineFullNonW2(AbyssTile16_Full2_NonW2, $0004, $7F2040)
%AbyssTile16_DefineFullNonW2(AbyssTile16_Full3_NonW2, $0006, $7F2040)

AbyssTile16_CodeEnd:
assert pc() <= !OOST_CODE_LIMIT, "AbyssTile16 Bank $6A code exceeded $6A:F000..$6A:F7FF"
pullpc

; -----------------------------------------------------------------------------
; 3. Direct Vanilla Map16 Read Hooks (20 visual + 6 collision/action sites)
; -----------------------------------------------------------------------------
macro AbyssTile16_AssertRead4(addr, quad_offset)
  assert read4(<addr>) == (((!OOST_WORLD0_MAP16+<quad_offset>)<<8)|$BF) || read4(<addr>) == (((!OOST_WORLD0_MAP16_FAST+<quad_offset>)<<8)|$BF), "Expected Map16Definitions LDA.l abs,X at <addr>"
endmacro

pushpc

if !SPECIAL_OVERWORLD_RESIDENT_ENABLED == 0
  ; Full-screen overworld load ($02FE1B/$22/$2B/$32) — 4 sites
  assert read3($02FE1B) == (($8000<<8)|$B9) && read4($02FE1B+3) == (($7F2000<<8)|$9F), "Full Tile16 reader $02FE1B moved"
  org $02FE1B ; @hook module=Overworld name=AbyssTile16_HookFull0 kind=jsl target=AbyssTile16_Full0 expected_m=16 expected_x=16 protected_size=7
    JSL AbyssTile16_Full0|$800000 : NOP #3
  assert pc() == $02FE1B+7

  assert read3($02FE22) == (($8004<<8)|$B9) && read4($02FE22+3) == (($7F2040<<8)|$9F), "Full Tile16 reader $02FE22 moved"
  org $02FE22 ; @hook module=Overworld name=AbyssTile16_HookFull2 kind=jsl target=AbyssTile16_Full2 expected_m=16 expected_x=16 protected_size=7
    JSL AbyssTile16_Full2|$800000 : NOP #3
  assert pc() == $02FE22+7

  assert read3($02FE2B) == (($8002<<8)|$B9) && read4($02FE2B+3) == (($7F2000<<8)|$9F), "Full Tile16 reader $02FE2B moved"
  org $02FE2B ; @hook module=Overworld name=AbyssTile16_HookFull1 kind=jsl target=AbyssTile16_Full1 expected_m=16 expected_x=16 protected_size=7
    JSL AbyssTile16_Full1|$800000 : NOP #3
  assert pc() == $02FE2B+7

  assert read3($02FE32) == (($8006<<8)|$B9) && read4($02FE32+3) == (($7F2040<<8)|$9F), "Full Tile16 reader $02FE32 moved"
  org $02FE32 ; @hook module=Overworld name=AbyssTile16_HookFull3 kind=jsl target=AbyssTile16_Full3 expected_m=16 expected_x=16 protected_size=7
    JSL AbyssTile16_Full3|$800000 : NOP #3
  assert pc() == $02FE32+7

  ; Horizontal stripe scroll renderer ($02F456/$5D/$66/$6D) — 4 sites
  %AbyssTile16_AssertRead4($02F456, $0000)
  org $02F456 ; @hook module=Overworld name=AbyssTile16_HookHoriz0 kind=jsl target=AbyssTile16_Read0 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read0|$800000
  assert pc() == $02F456+4

  %AbyssTile16_AssertRead4($02F45D, $0002)
  org $02F45D ; @hook module=Overworld name=AbyssTile16_HookHoriz2 kind=jsl target=AbyssTile16_Read2 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read2|$800000
  assert pc() == $02F45D+4

  %AbyssTile16_AssertRead4($02F466, $0004)
  org $02F466 ; @hook module=Overworld name=AbyssTile16_HookHoriz4 kind=jsl target=AbyssTile16_Read4 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read4|$800000
  assert pc() == $02F466+4

  %AbyssTile16_AssertRead4($02F46D, $0006)
  org $02F46D ; @hook module=Overworld name=AbyssTile16_HookHoriz6 kind=jsl target=AbyssTile16_Read6 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read6|$800000
  assert pc() == $02F46D+4

  ; Vertical stripe scroll renderer ($02F51E/$25/$2E/$35) — 4 sites
  %AbyssTile16_AssertRead4($02F51E, $0000)
  org $02F51E ; @hook module=Overworld name=AbyssTile16_HookVert0 kind=jsl target=AbyssTile16_Read0 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read0|$800000
  assert pc() == $02F51E+4

  %AbyssTile16_AssertRead4($02F525, $0004)
  org $02F525 ; @hook module=Overworld name=AbyssTile16_HookVert4 kind=jsl target=AbyssTile16_Read4 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read4|$800000
  assert pc() == $02F525+4

  %AbyssTile16_AssertRead4($02F52E, $0002)
  org $02F52E ; @hook module=Overworld name=AbyssTile16_HookVert2 kind=jsl target=AbyssTile16_Read2 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read2|$800000
  assert pc() == $02F52E+4

  %AbyssTile16_AssertRead4($02F535, $0006)
  org $02F535 ; @hook module=Overworld name=AbyssTile16_HookVert6 kind=jsl target=AbyssTile16_Read6 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read6|$800000
  assert pc() == $02F535+4

  ; Overworld_DrawMap16_Anywhere ($1BC9B2/$B9/$C0/$C7) — 4 sites
  %AbyssTile16_AssertRead4($1BC9B2, $0000)
  org $1BC9B2 ; @hook module=Overworld name=AbyssTile16_HookDraw0 kind=jsl target=AbyssTile16_Read0 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read0|$800000
  assert pc() == $1BC9B2+4

  %AbyssTile16_AssertRead4($1BC9B9, $0002)
  org $1BC9B9 ; @hook module=Overworld name=AbyssTile16_HookDraw2 kind=jsl target=AbyssTile16_Read2 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read2|$800000
  assert pc() == $1BC9B9+4

  %AbyssTile16_AssertRead4($1BC9C0, $0004)
  org $1BC9C0 ; @hook module=Overworld name=AbyssTile16_HookDraw4 kind=jsl target=AbyssTile16_Read4 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read4|$800000
  assert pc() == $1BC9C0+4

  %AbyssTile16_AssertRead4($1BC9C7, $0006)
  org $1BC9C7 ; @hook module=Overworld name=AbyssTile16_HookDraw6 kind=jsl target=AbyssTile16_Read6 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read6|$800000
  assert pc() == $1BC9C7+4

  ; Overworld_AlterTileHardcore ($1BCA3F/$46/$4D/$54) — 4 sites
  %AbyssTile16_AssertRead4($1BCA3F, $0000)
  org $1BCA3F ; @hook module=Overworld name=AbyssTile16_HookAlter0 kind=jsl target=AbyssTile16_Read0 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read0|$800000
  assert pc() == $1BCA3F+4

  %AbyssTile16_AssertRead4($1BCA46, $0002)
  org $1BCA46 ; @hook module=Overworld name=AbyssTile16_HookAlter2 kind=jsl target=AbyssTile16_Read2 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read2|$800000
  assert pc() == $1BCA46+4

  %AbyssTile16_AssertRead4($1BCA4D, $0004)
  org $1BCA4D ; @hook module=Overworld name=AbyssTile16_HookAlter4 kind=jsl target=AbyssTile16_Read4 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read4|$800000
  assert pc() == $1BCA4D+4

  %AbyssTile16_AssertRead4($1BCA54, $0006)
  org $1BCA54 ; @hook module=Overworld name=AbyssTile16_HookAlter6 kind=jsl target=AbyssTile16_Read6 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read6|$800000
  assert pc() == $1BCA54+4
endif

if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 0
  ; Collision & Tile Action readers — 6 sites (all enter with X = Tile16*8 + quad*2)
  %AbyssTile16_AssertRead4($008864, $0000)
  org $008864 ; @hook module=Overworld name=AbyssTile16_HookCollision kind=jsl target=AbyssTile16_Read0 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read0|$800000
  assert pc() == $008864+4

  %AbyssTile16_AssertRead4($0EDE4E, $0000)
  org $0EDE4E ; @hook module=Overworld name=AbyssTile16_HookSpecialEnt0 kind=jsl target=AbyssTile16_Read0 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read0|$800000
  assert pc() == $0EDE4E+4

  %AbyssTile16_AssertRead4($0EDEE8, $0000)
  org $0EDEE8 ; @hook module=Overworld name=AbyssTile16_HookSpecialEnt1 kind=jsl target=AbyssTile16_Read0 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read0|$800000
  assert pc() == $0EDEE8+4

  %AbyssTile16_AssertRead4($1BBEF5, $0000)
  org $1BBEF5 ; @hook module=Overworld name=AbyssTile16_HookTileAction kind=jsl target=AbyssTile16_Read0 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read0|$800000
  assert pc() == $1BBEF5+4

  %AbyssTile16_AssertRead4($1BBF22, $0000)
  org $1BBF22 ; @hook module=Overworld name=AbyssTile16_HookHammerWord kind=jsl target=AbyssTile16_Read0 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read0|$800000
  assert pc() == $1BBF22+4

  %AbyssTile16_AssertRead4($1BC040, $0000)
  org $1BC040 ; @hook module=Overworld name=AbyssTile16_HookLiftWord kind=jsl target=AbyssTile16_Read0 expected_m=16 expected_x=16 protected_size=4
    JSL AbyssTile16_Read0|$800000
  assert pc() == $1BC040+4
endif

pullpc
