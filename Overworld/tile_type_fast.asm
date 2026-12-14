; FastROM Overworld_GetTileTypeAtLocation ($00882E) in Bank $68 ($E8) for hot callers.
; Leaves $00882E bytes intact for tests/hooks; skips Semantic/Sky JSLs on < $80 and indoors.
pushpc
assert Oracle_TimeSystem_Bank68LutEnd <= $688D60, "TimeSystem Bank $68 overran $688D60"
org $688D60 ; @manifest-org-bank=$68
Overworld_GetTileTypeAtLocation_Fast:
{
  REP #$30
  LDA.b $00 : SEC : SBC.l $7E0708 : AND.l $7E070A
  ASL #3 : STA.b $06
  LDA.b $02 : SEC : SBC.l $7E070C : AND.l $7E070E
  ORA.b $06 : TAX
  LDA.l $7E2000, X : ASL #2 : STA.b $06
  LDA.b $00 : AND.w #$0008 : LSR #2 : TSB.b $06
  LDA.b $02 : AND.w #$0001 : ORA.b $06 : ASL : TAX

  ; Fast lower-world (< $80) & indoor ($1B != 0) paths skip Lyra_SemanticCollisionWord & SkyTileType.
  LDA.l $7E008A : AND.w #$00C0 : BEQ .world0_map16
  EOR.w #$0040 : BNE .upper_map16
  ; $40..$7F: Eon Abyss (OOST World 1 when $1B == 0 and WORLD1_ACTIVE)
  LDA.l $7E001B : AND.w #$00FF : BNE .world0_map16
  LDA.l (!OOST_META_ADDR+$06)|$800000 : AND.w #!OOST_FLAG_WORLD1_ACTIVE : BEQ .world0_map16
  TXA : AND.w #$4000 : BNE .w1_hi
  LDA.l !OOST_WORLD1_LO_FAST, X
  BRA .got_lower_word
.w1_hi
  LDA.l !OOST_WORLD1_HI_BASE_FAST, X
  BRA .got_lower_word
.upper_map16
  ; $C0..$FF cannot be Sky ($84-$8F), Seashore ($90), Currents ($90-$BF), or Swamp ($2E/$2F/$A8/$A9).
  EOR.w #$00C0 : BNE .world0_upper
  ; $80..$BF indoors ($1B != 0) uses World 0 Map16 and vanilla $8E9459 directly.
  LDA.l $7E001B : AND.w #$00FF : BNE .world0_map16
  if !SPECIAL_OVERWORLD_NATIVE == 1
    if !SPECIAL_OVERWORLD_RESIDENT_ENABLED == 1
      if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
        JMP Overworld_LyraWordMemo
      elseif defined("ABYSS_TILE16_BANK_ACTIVE")
        JSL AbyssTile16_ReadW2X_0|$800000
      else
        LDA.l !OOST_WORLD0_MAP16_FAST, X
      endif
    elseif defined("ABYSS_TILE16_BANK_ACTIVE")
      JSL AbyssTile16_ReadW2X_0|$800000
    else
      LDA.l !OOST_WORLD0_MAP16_FAST, X
    endif
  elseif defined("ABYSS_TILE16_BANK_ACTIVE")
    JSL AbyssTile16_ReadW2X_0|$800000
  else
    LDA.l !OOST_WORLD0_MAP16_FAST, X
  endif
  #Overworld_GetTileTypeAtLocation_special_word:
  STA.b $06 : AND.w #$01FF : TAX
  if !ENABLE_SKY_OVERWORLD_ROUTE == 1
    JSL Oracle_SkyTileType|$800000
  else
    if !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED == 1
      JSL Oracle_SkyTileType|$800000
    else
      LDA.l $8E9459, X
    endif
  endif
  ; Lyra Ship ($AD): central cabin stair top ($FB:10, ch=$0D0 in 0x0E92) is walkable ($00).
  ; Port barrels ($0C8/$0C9) stay solid as drawn; zero blast radius on all other maps.
  CPX.w #$00D0 : BNE .not_ship_stair_sp
  PHA
  LDA.l $7E008A : AND.w #$00FF : CMP.w #$00AD : BNE .keep_ship_tt_sp
    PLA : LDA.w #$0000 : BRA .not_ship_stair_sp
  .keep_ship_tt_sp
  PLA
  .not_ship_stair_sp
  BRA .have_tt
.world0_upper
  LDA.l !OOST_WORLD0_MAP16_FAST, X
  STA.b $06 : AND.w #$01FF : TAX
  BRA .fast_vanilla_tt
.world0_map16
  LDA.l !OOST_WORLD0_MAP16_FAST, X
.got_lower_word
  STA.b $06 : AND.w #$01FF : TAX
  if !ENABLE_SKY_OVERWORLD_ROUTE == 1 || !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED == 1
    LDA.l $7E008A : AND.w #$00FF : CMP.w #$0023 : BEQ .maybe_wayward
  endif
  CPX.w #$012F : BEQ .maybe_tail_cliff
  CPX.w #$013F : BEQ .maybe_tail_cliff
  CPX.w #$0153 : BEQ .maybe_swamp_bog
.fast_vanilla_tt
  LDA.l $8E9459, X
#Overworld_GetTileTypeAtLocation_have_tt:
.have_tt
  SEP #$30
  CMP.b #$10 : BCC .exit
  CMP.b #$1C : BCS .exit
  PHA : LDA.b $07 : AND.b #$40
  ASL : ROL : ROL : ORA $01, S
  PLX : AND.b #$FF
.exit
  RTL
  if !ENABLE_SKY_OVERWORLD_ROUTE == 1 || !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED == 1
.maybe_wayward
  LDA.l $7E001B : AND.w #$00FF : BNE .fast_vanilla_tt
  LDA.l Oracle_WaywardTileTypes|$800000, X
  BRA .have_tt
  endif
.maybe_swamp_bog
  LDA.l $7E001B : AND.w #$00FF : BNE .fast_vanilla_tt
  LDA.l $7E008A : AND.w #$00FF : CMP.w #$002E : BNE .fast_vanilla_tt
  LDA.w #$0008
  BRA .have_tt
.maybe_tail_cliff
  ; Tail's maze ($2E): the vertical cliff face in Tile16 $0A46 was walkable,
  ; letting normal Link walk east out of the maze. Scope to this map: these
  ; Tile8 characters are reused by other terrain and dungeon sheets.
  LDA.l $7E001B : AND.w #$00FF : BNE .fast_vanilla_tt
  LDA.l $7E008A : AND.w #$00FF : CMP.w #$002E : BNE .fast_vanilla_tt
  LDA.w #$0001
  BRA .have_tt
}
Link_LookupTileType_Fast:
{
  JSL Overworld_GetTileTypeAtLocation_Fast|$800000
if defined("COURAGE_CROSSING_DEFINED")
  ; Courage boardwalk over/under: level walls beside and across the deck.
  LDX.w $040A : CPX.b #$A6 : BNE .not_courage
  JSL Oracle_CourageCrossing_FilterTileType|$800000
.not_courage
endif
  CMP.b #$02 : BEQ .filter
  CMP.b #$1A : BEQ .filter
  CMP.b #$1B : BNE .done
.filter
  JML Oracle_DekuHover_FilterWaterEdge|$800000
.done
  RTL
}
if !SPECIAL_OVERWORLD_NATIVE == 1 && !SPECIAL_OVERWORLD_RESIDENT_ENABLED == 1 && !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
; Link's tile detection asks for the same tile8 cells many times: up to 14
; probes a frame on a diagonal step (6 straight), and Link moves about one
; pixel a frame, so the next frame asks again. On $80-$BF each answer is a full
; Lyra_SemanticCollisionWord (~4.6k master clocks, Lyra Ship $AD 2026-12-06)
; plus its tile type (Oracle_SkyTileType, ~0.8k).
; Keep the last answer per slot: 16 direct-mapped entries keyed by the
; query cell ($00 & $FFF8 pixel Y, $02 tile8 X) and the Tile16*8+quadrant
; index. Slot = (Y/8 & 3, X8 & 3): Link's probes span a 3x3 cell block (4x4
; while stepping), so they never evict each other. The word depends only on
; those, the area and fixed ROM tables; its tile type only on the word, $1B
; (0 here), $8A, $040A and ROM tables. A map
; write (new Tile16) or another cell misses; a change of $8A or $040A drops
; every entry. Same word, same 16-bit tile type, same X/$06 as the full path.
; Lives in the unused tail of the FastROM boot slot ($688820-$6888FF).
; Entry from .upper_map16: M16/X16, X = Tile16*8+quadrant*2, $00/$02 query
; point. Exit: JMP .have_tt with A = 16-bit tile type, X = word & $01FF,
; $06 = word; Y and $00-$05 kept.
!LyraWordMemo_Area = $7F7F00 ; word: $A500 ^ $8A (16-bit) of the live entries
!LyraWordMemo_Par  = $7F7F02 ; word: $040A of the live entries
!LyraWordMemo_Y    = $7F7F04 ; 16 words each, slot = (Y & $18) | (X8 & 3) * 2
!LyraWordMemo_X    = $7F7F24
!LyraWordMemo_T    = $7F7F44
!LyraWordMemo_W    = $7F7F64
!LyraWordMemo_TT   = $7F7F84 ; tile type read for W (16-bit, as returned); ends $7F7FA4
pushpc
assert Oracle_FastRom_BootInit_End <= $688820, "FastRom_BootInit grew into the Lyra word memo ($688820)"
org $688820 ; @manifest-org-bank=$68
Overworld_LyraWordMemo:
{
  STX.b $06                               ; Tile16*8+quadrant (caller rewrites $06)
  LDA.l $7E008A : EOR.w #$A500
  CMP.l !LyraWordMemo_Area : BNE .flush
  LDA.l $7E040A : CMP.l !LyraWordMemo_Par : BEQ .slot
  .flush
    LDA.l $7E008A : EOR.w #$A500 : STA.l !LyraWordMemo_Area
    LDA.l $7E040A : STA.l !LyraWordMemo_Par
    LDA.w #$FFFF : LDX.w #$001E
    .clear
      STA.l !LyraWordMemo_Y, X
      DEX #2 : BPL .clear
  .slot
  LDA.b $02 : AND.w #$0003 : ASL         ; (X8 & 3) * 2 in bits 1-2
  EOR.b $00 : AND.w #$0006 : EOR.b $00   ; ... with $00 bits 3-4 (Y/8 & 3)
  AND.w #$001E : TAX
  LDA.b $00 : AND.w #$FFF8 : CMP.l !LyraWordMemo_Y, X : BNE .miss
  LDA.b $02 : CMP.l !LyraWordMemo_X, X : BNE .miss
  LDA.b $06 : CMP.l !LyraWordMemo_T, X : BNE .miss
    LDA.l !LyraWordMemo_W, X : STA.b $06
    LDA.l !LyraWordMemo_TT, X
    BRA .out
  .miss
  PHX
  LDX.b $06
  JSL Lyra_SemanticCollisionWord|$800000
  PLX
  STA.l !LyraWordMemo_W, X
  LDA.b $06 : STA.l !LyraWordMemo_T, X
  LDA.b $02 : STA.l !LyraWordMemo_X, X
  LDA.b $00 : AND.w #$FFF8 : STA.l !LyraWordMemo_Y, X
  LDA.l !LyraWordMemo_W, X : STA.b $06
  PHX
  AND.w #$01FF : TAX
  ; Same read as .special_word.
  if !ENABLE_SKY_OVERWORLD_ROUTE == 1 || !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED == 1
    JSL Oracle_SkyTileType|$800000
  else
    LDA.l $8E9459, X
  endif
  ; Lyra Ship ($AD): central cabin stair top ($FB:10, ch=$0D0 in 0x0E92) is walkable ($00).
  ; Cached into !LyraWordMemo_TT so subsequent hits pay 0 extra cycles.
  CPX.w #$00D0 : BNE .not_ship_stair_m
  PHA
  LDA.l $7E008A : AND.w #$00FF : CMP.w #$00AD : BNE .keep_ship_tt_m
    PLA : LDA.w #$0000 : BRA .not_ship_stair_m
  .keep_ship_tt_m
  PLA
  .not_ship_stair_m
  PLX
  STA.l !LyraWordMemo_TT, X
  .out
  PHA
  LDA.b $06 : AND.w #$01FF : TAX
  PLA
  JMP Overworld_GetTileTypeAtLocation_have_tt
}
Overworld_LyraWordMemo_End:
print "Bank68 LyraWordMemo End:         ", pc, " (", dec($688900-pc()), " B free before $688900)"
assert pc() <= $688900, "Overworld_LyraWordMemo overran $6888FF"
pullpc
endif

if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
; Overworld_UseEntrance reads four terrain words around Link's feet every frame
; he holds UP (Lyra_SemanticEntrance*/Neighbor*, ~4.2k master clocks each on
; $80-$BF). Same memo, keyed by the raw terrain offset (A) and the
; Tile16*8+quadrant index (X). Same ABI as Lyra_SemanticTerrainSourceWord:
; M16/X16 in, A = word with LDA N/Z out; X/Y/D/DBR and other P kept.
!LyraTerrainMemo_Area = $7F8082 ; word: $A600 | $8A of the live entries
!LyraTerrainMemo_Off  = $7F8084 ; 8 words each, slot = (X & 6) | (A & 2) << 2
!LyraTerrainMemo_T    = $7F8094
!LyraTerrainMemo_W    = $7F80A4 ; ends $7F80B4
Lyra_TerrainWordMemo:
{
  PHP : PHX : PHA                       ; $01 offset, $03 X, $05 P
  LDA.l $7E001B : AND.w #$00FF : BNE .direct
  LDA.l $7E008A : AND.w #$00FF : ORA.w #$A600
  CMP.l !LyraTerrainMemo_Area : BEQ .slot
    STA.l !LyraTerrainMemo_Area
    LDA.w #$FFFF : LDX.w #$000E
    .clear
      STA.l !LyraTerrainMemo_Off, X
      DEX #2 : BPL .clear
  .slot
  ; Overworld_UseEntrance asks five words a frame: Entrance0/2 at the offset,
  ; Neighbor0/4/6 at offset+2. Their quadrants and offset bit 1 differ, so
  ; slot = quadrant | (offset & 2) << 2 gives each its own entry.
  LDA $03, S : AND.w #$0006 : PHA       ; $01 quadrant, $03 offset, $05 X
  LDA $03, S : AND.w #$0002 : ASL #2
  ORA $01, S : TAX : PLA
  LDA $01, S : CMP.l !LyraTerrainMemo_Off, X : BNE .miss
  LDA $03, S : CMP.l !LyraTerrainMemo_T, X : BNE .miss
  LDA.l !LyraTerrainMemo_W, X
  .out
  STA $01, S
  PLA : PLX : PLP
  PHA : PLA
  RTL
  .miss
  PHX                                   ; $01 slot, $03 offset, $05 X
  LDA $05, S : TAX
  LDA $03, S
  JSL Lyra_SemanticTerrainSourceWord|$800000
  PLX
  STA.l !LyraTerrainMemo_W, X
  LDA $01, S : STA.l !LyraTerrainMemo_Off, X
  LDA $03, S : STA.l !LyraTerrainMemo_T, X
  LDA.l !LyraTerrainMemo_W, X
  BRA .out
  .direct
  PLA : PLX : PLP
  JML Lyra_SemanticTerrainSourceWord|$800000
}
endif

if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1 && !DISABLE_MASKS == 0
; Minish samples a strip ahead of Link. Small special-overworld areas always
; resolve every valid terrain offset to the area's parent. Reuse that parent
; and the live map-buffer offset once per pixel instead of recomputing both
; inside the generic collision hook. All tile words and material rules remain
; live; the same code serves moving pots and edited terrain.
Overworld_MinishProbeTileType:
{
  ; Called only from MinishHop_ReadOWPixel, M16/X16, DBR=$00, DP=$0000.
  ; Use the native path for decimal arithmetic or a non-small/unbound area.
  PHP : SEP #$20 : PLA : BIT.b #$08 : BNE .native
  REP #$30
  LDA.b $1B : AND.w #$00FF : BNE .native
  LDA.b $8A
  CMP.w #!SPECIAL_OVERWORLD_RESIDENT_FIRST : BCC .native
  CMP.w #!SPECIAL_OVERWORLD_RESIDENT_END : BCS .native
  TAX
  LDA.l !LYRA_CURRENT_TABLE_area_size|$800000, X : AND.w #$00FF : BNE .native
  LDA.l !LYRA_CURRENT_TABLE_parent|$800000, X : AND.w #$00FF
  CMP.w #!SPECIAL_OVERWORLD_RESIDENT_FIRST : BCC .native
  CMP.w #!SPECIAL_OVERWORLD_RESIDENT_END : BCS .native
  PHA
  LDA.b $00 : SEC : SBC.w $0708 : AND.w $070A : ASL #3 : STA.b $06
  LDA.b $02 : SEC : SBC.w $070C : AND.w $070E : ORA.b $06
  CMP.w #$2000 : BCC .terrain
  PLA
.native
  ; Same answer as $00882E, through the FastROM copy Link's own tile
  ; detection uses. Human Link runs up to nine of these probes per frame
  ; while walking into a wall (MinishHop_ProbePreCollision).
  JML Overworld_GetTileTypeAtLocation_Fast|$800000
.terrain
  TAX
  LDA.l $7E2000, X : ASL #2 : STA.b $06
  LDA.b $00 : AND.w #$0008 : LSR #2 : TSB.b $06
  LDA.b $02 : AND.w #$0001 : ORA.b $06 : ASL : TAX : TAY
if defined("ABYSS_TILE16_BANK_ACTIVE")
  JSL AbyssTile16_ReadW2X_0|$800000
else
  LDA.l (!LYRA_CURRENT_MAP16_DEFINITIONS)|$800000, X
endif
  PLX
  JSL Lyra_SemanticSourceWord|$800000
  JMP Overworld_GetTileTypeAtLocation_special_word
}
endif

Overworld_GetTileTypeAtLocation_Fast_End:
print "Bank68 GetTileTypeFast End:       ", pc, " (used ", dec(Overworld_GetTileTypeAtLocation_Fast_End-Overworld_GetTileTypeAtLocation_Fast), " B, free ", dec($689000-Overworld_GetTileTypeAtLocation_Fast_End), " B before $689000)"
assert pc() <= $689000, "Overworld_GetTileTypeAtLocation_Fast overlapped Slingshot ($689000)"

assert read4($07DC2A) == $00882E22, "Link Overworld_GetTileTypeAtLocation call moved"
org $07DC2A ; @hook module=Overworld name=Link_LookupTileType_Fast kind=jsl target=Link_LookupTileType_Fast
  JSL Link_LookupTileType_Fast|$800000
assert pc() == $07DC2E

assert read4($06E8CA) == $00882E22, "Sprite Overworld_GetTileTypeAtLocation call moved"
org $06E8CA ; @hook module=Overworld name=Sprite_LookupTileType_Fast kind=jsl target=Overworld_GetTileTypeAtLocation_Fast
  JSL Overworld_GetTileTypeAtLocation_Fast|$800000
assert pc() == $06E8CE

assert read4($088A4F) == $00882E22, "Ancilla8A Overworld_GetTileTypeAtLocation call moved"
org $088A4F ; @hook module=Overworld name=Ancilla8A_LookupTileType_Fast kind=jsl target=Overworld_GetTileTypeAtLocation_Fast
  JSL Overworld_GetTileTypeAtLocation_Fast|$800000
assert pc() == $088A53

assert read4($088C91) == $00882E22, "Ancilla8C Overworld_GetTileTypeAtLocation call moved"
org $088C91 ; @hook module=Overworld name=Ancilla8C_LookupTileType_Fast kind=jsl target=Overworld_GetTileTypeAtLocation_Fast
  JSL Overworld_GetTileTypeAtLocation_Fast|$800000
assert pc() == $088C95
pullpc
