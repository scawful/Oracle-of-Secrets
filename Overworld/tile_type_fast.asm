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
        JSL Lyra_SemanticCollisionWord|$800000
      else
        LDA.l !OOST_WORLD0_MAP16_FAST, X
      endif
    else
      LDA.l !OOST_WORLD0_MAP16_FAST, X
    endif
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
  CPX.w #$0153 : BEQ .maybe_swamp_bog
.fast_vanilla_tt
  LDA.l $8E9459, X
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
  LDA.l $7E008A : AND.w #$00FE : CMP.w #$002E : BNE .fast_vanilla_tt
  LDA.w #$0008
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
  LDA.l (!LYRA_CURRENT_MAP16_DEFINITIONS)|$800000, X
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
