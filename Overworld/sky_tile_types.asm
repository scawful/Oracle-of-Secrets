; =========================================================
; File: Overworld/sky_tile_types.asm
; Purpose: Selected Sky map collision using the native Tile8 ID domain.
; Author: Codex; table from the retained private Sky v5 source.
; =========================================================
; @source: usdasm Overworld_GetTileTypeAtLocation and private Sky v5 table.
; @verified: Source port only; native route activation remains unqualified.
;
; Four native reads enter with M/X16 and X = Tile8 ID. Preserve P, X/Y,
; DBR and D; the final LDA supplies N/Z exactly as the replaced instruction.
; Long WRAM reads keep the selector independent of the caller's direct page.

if not(defined("SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED"))
  !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED = 0
endif
assert !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED == 0 || !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED == 1

if !ENABLE_SKY_OVERWORLD_ROUTE == 1 || !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED == 1
if !ENABLE_SKY_OVERWORLD_ROUTE == 1
assert !ENABLE_SKY_OVERWORLD_GRAPHICS == 1, "Sky route requires its source graphics"
endif

; Single source of truth for outdoors selected Sky maps ($84-$87, $8C-$8F).
; Clobbers 16-bit A; preserves X, Y, DBR, D, and stack (branch target sets N/Z).
macro SkyTileType_BranchIfSky(sky_label, vanilla_label)
  LDA.l $7E001B : AND.w #$00FF : BNE <vanilla_label>
  LDA.l $7E008A : AND.w #$00FF
  CMP.w #$0084 : BCC <vanilla_label>
  CMP.w #$0088 : BCC <sky_label>
  CMP.w #$008C : BCC <vanilla_label>
  CMP.w #$0090 : BCS <vanilla_label>
endmacro

SkyTileType:
{
if !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED == 1
  PHP
  assert !SPECIAL_OVERWORLD_NATIVE == 1 && !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
  ; Reuse this exact four-caller ABI. The wrapper owns the already-pushed P;
  ; route1 keeps Sky dispatch; route0 retains the original vanilla read.
  JML Lyra_SourceTileType|$800000
  #Lyra_SourceTileTypeLegacy:
  LDA.l $7E001B : AND.w #$00FF : BEQ + : BRL .vanilla_table : +
  LDA.l $7E008A : AND.w #$00FF
  CMP.w #$0080 : BCS .upper
  CMP.w #$0023 : BNE +
  PLP
  LDA.l WaywardTileTypes|$800000, X
  RTL
+
  CMP.w #$002E : BNE .not_tail_cliff
  CPX.w #$012F : BEQ .tail_cliff
  CPX.w #$013F : BEQ .tail_cliff
.not_tail_cliff
  CPX.w #$0153 : BEQ + : BRL .vanilla_table : +
  CMP.w #$002E : BNE + : BRL .swamp_bog_water : +
  BRL .vanilla_table
.tail_cliff
  ; Same map-scoped cliff contact as the hot GetTileType path.
  PLP
  LDA.w #$0001
  RTL
.upper
endif
if !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED == 0
  ; Fast no-PHP exit for Light World & Eon Abyss (< $80, except Wayward $23 and Swamp bog $0153)
  ; and indoors ($1B != 0). Uses FastROM $8E9459; LDA supplies N/Z, preserves C/V/D/I.
  LDA.l $7E008A : AND.w #$0080 : BEQ .fast_lower
  LDA.l $7E001B : AND.w #$00FF : BEQ .need_p
.fast_vanilla
  LDA.l $8E9459, X
  RTL
.fast_lower
  JML SkyTileType_FastLower|$800000
.need_p
  PHP
  LDA.l $7E008A : AND.w #$00FF
endif
if !ENABLE_SKY_OVERWORLD_ROUTE == 1
  CMP.w #$0084 : BCC .sky_miss
  CMP.w #$0088 : BCC .sky
  CMP.w #$008C : BCC .sky_miss
  CMP.w #$0090 : BCS .vanilla
  BRL .sky
.sky_miss
  BRL .vanilla_table
.sky
if !SPECIAL_OVERWORLD_NATIVE == 1
if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
  ; Revision5's standalone $8D/$8E source art uses $01D/$081 for
  ; bridge/cliff borders, not Minish gates. Share $8C's exact parent/size
  ; qualification; retained pages and legacy bindings keep their table.
  CMP.w #$008C : BCC .current
  CMP.w #$008F : BCS .current
  PHA : PHX : TAX
  LDA.l !LYRA_CURRENT_TABLE_parent|$800000, X : AND.w #$00FF
  CMP 3,S : BNE .bridge_default
  LDA.l !LYRA_CURRENT_TABLE_area_size|$800000, X : AND.w #$00FF
  BNE .bridge_default
  PLX : PLA
  CMP.w #$008C : BNE .bridge_page
  PLP
  LDA.l SkyTileTypes_WestLanding|$800000, X
  RTL
.bridge_page
  TXA : AND.w #$FFFE
  CMP.w #$001C : BEQ .bridge_01c
  CMP.w #$0080 : BEQ .bridge_080
  BRL .current
.bridge_default
  PLX : PLA
  BRL .current
.bridge_01c
  PLP
  LDA.l (SkyTileTypes_Bridge01C-$001C)|$800000, X
  RTL
.bridge_080
  PLP
  LDA.l (SkyTileTypes_Bridge080-$0080)|$800000, X
  RTL
endif
if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 0
  ; $8C is the retained small west landing, not a child quadrant. The
  ; newer Sky material table belongs to the other selected Sky pages.
  CMP.w #$008C : BNE .current
  LDA.l (!LYRA_CURRENT_TABLE_parent+$008C)|$800000 : AND.w #$00FF
  CMP.w #$008C : BNE .current
  LDA.l (!LYRA_CURRENT_TABLE_area_size+$008C)|$800000 : AND.w #$00FF
  BNE .current
  PLP
  LDA.l SkyTileTypes_WestLanding|$800000, X
  RTL
endif
.current
endif
  PLP
  LDA.l SkyTileTypes|$800000, X
  RTL
endif
.vanilla
  ; $1B == 0 and ($8A & $FF) >= $80 are already guaranteed here.
  ; Non-$90..$BF areas cannot hit Seashore $90, Swamp $A8/$A9, or Lyra currents.
  CMP.w #$0090 : BCC .vanilla_far
  CMP.w #$00C0 : BCC .in_sw_range
.vanilla_far
  BRL .vanilla_table
.in_sw_range
if !ENABLE_SKY_OVERWORLD_ROUTE == 1
if !SPECIAL_OVERWORLD_NATIVE == 1
if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
  ; Seashore Temple ($90/$98 tall area) record413 remaps VRAM slots 4->0 and
  ; 5->3 for visuals, shifting stairs ($10B/$16A -> $00B/$0EA), courtyard stone
  ; walkway ($148 -> $0C8), and lawn corners ($11D -> $01D) onto solid/Minish
  ; vanilla entries. All four chars are 100% disjoint on $90/$98.
  CMP.w #$0090 : BNE .check_swamp_upper
  LDA.l (!LYRA_CURRENT_TABLE_parent+$0090)|$800000 : AND.w #$00FF
  CMP.w #$0090 : BNE .vanilla_read
  LDA.l (!LYRA_CURRENT_TABLE_area_size+$0090)|$800000 : AND.w #$00FF
  CMP.w #$0003 : BNE .vanilla_read
  CPX.w #$000B : BEQ .seashore90_stairs
  CPX.w #$00EA : BEQ .seashore90_stairs
  CPX.w #$00C8 : BEQ .seashore90_walkable
  CPX.w #$001D : BNE .vanilla_read
.seashore90_walkable
  PLP
  LDA.w #$0000
  RTL
.seashore90_stairs
  PLP
  LDA.w #$0022
  RTL
.vanilla_read
endif
endif
endif
.check_swamp_upper
  ; Deku Swamp bog surface (Tile8 $0153 on upper SW $A8/$A9; $2E handled below; $2F retains native solid bush collision).
  CPX.w #$0153 : BNE .check_lyra_currents
  LDA.l $7E008A : AND.w #$00FE
  CMP.w #$00A8 : BNE .to_vanilla
.swamp_bog_water
  PLP
  LDA.w #$0008
  RTL

.check_lyra_currents
  ; Special Overworld ($90-$BF) common Slot-6 sea currents & rough water:
  ;   $018C..$018F -> Rough Water N/S/W/E ($6C..$6F)
  ;   $019C..$019F -> Strong Sea Currents N/S/W/E ($68..$6B)
  ; Exclude Goron Coast ($B0/$B1/$B8/$B9): volcanic mountain area using its own
  ; Slot-6 sheet ($FB) for Crenel terrain/ladders ($019F) and lava, never sea currents.
  ; ($1B == 0 and $90 <= $8A < $C0 already guaranteed above; A holds $8A & $00FF).
  AND.w #$00F6 : CMP.w #$00B0 : BEQ .to_vanilla
  TXA
  CMP.w #$018C : BCC .to_vanilla
  CMP.w #$01A0 : BCS .to_vanilla
  AND.w #$000F
  CMP.w #$000C : BCC .to_vanilla
  TXA
  AND.w #$0010 : BEQ .rough_water
  TXA : AND.w #$0003 : PLP : ORA.w #$0068 : RTL
.rough_water
  TXA : AND.w #$0003 : PLP : ORA.w #$006C : RTL
.to_vanilla
.vanilla_table
  PLP
  LDA.l $0E9459, X
  RTL
}

if !ENABLE_SKY_OVERWORLD_ROUTE == 1
; Retained west-landing source attributes, exact512 bytes from the
; qualified old Sky ROM0d0a0d1b (SHA25643fd6ce8 for this table).
; $37E chars18C/18D/19C/19D remain $40; void char $1E3 ($7F8/rims) is pit $20.
; Bridge railing/bollard chars $030 (0x8E2/8E3/8EA/8ED) and $16C/$16D (0x317)
; are solid $01 so Link cannot walk through north bridge rails or bridge posts into pit $20.
SkyTileTypes_WestLanding:
  db $00, $00, $00, $27, $27, $27, $00, $20, $01, $01, $01, $01, $01, $01, $01, $00 ; $000-$00F
  db $00, $00, $01, $01, $01, $01, $00, $00, $00, $00, $00, $00, $00, $64, $00, $00 ; $010-$01F
  db $00, $01, $01, $01, $20, $01, $00, $00, $00, $00, $27, $00, $01, $01, $01, $01 ; $020-$02F
  db $01, $00, $00, $01, $01, $01, $00, $00, $02, $00, $02, $00, $00, $00, $00, $00 ; $030-$03F
  db $01, $01, $01, $01, $1A, $01, $27, $01, $01, $02, $01, $65, $27, $00, $27, $27 ; $040-$04F
  db $27, $27, $01, $18, $1A, $01, $27, $27, $01, $27, $02, $27, $27, $27, $27, $27 ; $050-$05F
  db $27, $27, $27, $01, $01, $01, $27, $27, $02, $27, $00, $27, $27, $27, $27, $27 ; $060-$06F
  db $27, $27, $27, $01, $01, $01, $02, $27, $27, $00, $00, $27, $27, $27, $27, $27 ; $070-$07F
  db $01, $65, $00, $00, $00, $01, $18, $65, $01, $01, $00, $48, $00, $65, $65, $02 ; $080-$08F
  db $01, $01, $00, $00, $01, $01, $10, $65, $02, $01, $22, $48, $00, $65, $65, $02 ; $090-$09F
  db $48, $00, $00, $00, $65, $27, $27, $00, $27, $22, $27, $27, $00, $27, $27, $27 ; $0A0-$0AF
  db $00, $00, $00, $00, $00, $44, $20, $00, $01, $22, $01, $44, $00, $00, $00, $00 ; $0B0-$0BF
  db $02, $02, $02, $02, $01, $02, $02, $02, $01, $02, $02, $00, $00, $01, $02, $00 ; $0C0-$0CF
  db $02, $01, $02, $02, $00, $01, $00, $02, $02, $02, $01, $02, $02, $00, $02, $00 ; $0D0-$0DF
  db $02, $02, $01, $02, $00, $01, $02, $01, $00, $01, $02, $01, $02, $02, $02, $02 ; $0E0-$0EF
  db $01, $01, $02, $02, $01, $01, $02, $00, $02, $02, $02, $00, $01, $00, $00, $00 ; $0F0-$0FF
  db $02, $02, $42, $01, $01, $02, $02, $01, $02, $00, $00, $22, $00, $00, $00, $00 ; $100-$10F
  db $01, $02, $02, $02, $02, $02, $02, $02, $02, $02, $01, $22, $00, $00, $00, $00 ; $110-$11F
  db $02, $02, $02, $02, $65, $02, $02, $02, $02, $01, $00, $00, $00, $00, $00, $00 ; $120-$12F
  db $02, $02, $02, $02, $65, $02, $02, $02, $02, $01, $00, $00, $00, $00, $00, $00 ; $130-$13F
  db $01, $02, $02, $01, $02, $01, $01, $02, $00, $01, $01, $00, $00, $00, $01, $00 ; $140-$14F
  db $02, $01, $00, $02, $01, $01, $00, $01, $02, $02, $01, $00, $00, $00, $00, $00 ; $150-$15F
  db $01, $01, $01, $00, $00, $01, $00, $00, $00, $00, $00, $00, $01, $01, $00, $00 ; $160-$16F
  db $01, $02, $43, $01, $01, $01, $02, $01, $01, $01, $01, $01, $01, $01, $00, $00 ; $170-$17F
  db $50, $50, $54, $0E, $57, $57, $56, $56, $00, $52, $53, $00, $40, $40, $48, $48 ; $180-$18F
  db $50, $50, $54, $00, $02, $02, $02, $02, $02, $02, $02, $00, $40, $40, $02, $02 ; $190-$19F
  db $27, $02, $52, $02, $02, $02, $12, $18, $55, $55, $00, $00, $48, $00, $02, $00 ; $1A0-$1AF
  db $27, $02, $02, $02, $02, $02, $02, $00, $00, $00, $00, $00, $48, $02, $00, $00 ; $1B0-$1BF
  db $08, $08, $09, $09, $29, $29, $02, $01, $02, $02, $02, $02, $02, $08, $1A, $02 ; $1C0-$1CF
  db $08, $08, $09, $09, $02, $02, $01, $01, $01, $01, $01, $01, $01, $01, $00, $4B ; $1D0-$1DF
  db $01, $01, $01, $20, $01, $00, $00, $00, $00, $00, $00, $01, $01, $00, $01, $00 ; $1E0-$1EF
  db $01, $01, $00, $02, $01, $00, $00, $00, $01, $01, $01, $01, $01, $01, $01, $01 ; $1F0-$1FF
SkyTileTypes_WestLandingEnd:
assert SkyTileTypes_WestLandingEnd-SkyTileTypes_WestLanding == $0200
; Match the existing M16 last-character read without an overrun.
  db read1($0E9659)
assert (SkyTileTypes_WestLanding&$FFFF)+$0201 <= $10000

; Tile types use original VRAM-slot character IDs, not global source-sheet IDs.
; $1AD opens the selected arch threshold; $1E3 ($7F8/rims) is pit $20.
; Bridge railing/bollard chars $030 (0x8E2/8E3/8EA/8ED) and $16C/$16D (0x317)
; are solid $01 so Link cannot walk through north bridge rails or bridge posts into pit $20.
; @table name=SkyTileTypes stride=1 count=512 fields=tile_type:u8 note="Selected Sky Tile8 collision table ($000-$1FF; +1 trailing M16 sentinel byte)"
SkyTileTypes:
  db $00, $00, $00, $27, $27, $27, $00, $20, $01, $01, $01, $01, $01, $01, $01, $00 ; $000-$00F
  db $00, $00, $01, $01, $01, $01, $00, $00, $00, $00, $00, $00, $00, $64, $00, $00 ; $010-$01F
  db $00, $01, $01, $01, $64, $01, $00, $00, $00, $00, $64, $00, $01, $01, $01, $01 ; $020-$02F
  db $01, $00, $00, $01, $01, $01, $00, $00, $02, $00, $02, $00, $00, $00, $00, $00 ; $030-$03F
  db $01, $01, $01, $01, $02, $01, $27, $01, $01, $27, $01, $02, $27, $00, $27, $27 ; $040-$04F
  db $27, $27, $01, $02, $02, $01, $27, $27, $01, $27, $02, $27, $27, $27, $27, $27 ; $050-$05F
  db $27, $27, $27, $01, $01, $02, $27, $27, $02, $27, $02, $27, $27, $27, $27, $27 ; $060-$06F
  db $27, $27, $27, $01, $01, $01, $02, $27, $27, $02, $02, $27, $27, $27, $27, $27 ; $070-$07F
  db $01, $65, $02, $02, $02, $01, $02, $02, $01, $01, $02, $02, $00, $02, $02, $02 ; $080-$08F
  db $01, $01, $02, $02, $01, $01, $02, $02, $02, $01, $22, $02, $02, $02, $02, $02 ; $090-$09F
  db $48, $02, $00, $02, $02, $27, $27, $02, $27, $02, $27, $27, $00, $27, $27, $27 ; $0A0-$0AF
  db $27, $02, $00, $02, $27, $20, $20, $02, $01, $22, $01, $27, $02, $20, $02, $02 ; $0B0-$0BF
  db $02, $02, $02, $02, $01, $02, $02, $02, $01, $02, $02, $00, $00, $01, $02, $00 ; $0C0-$0CF
  db $02, $01, $02, $02, $00, $01, $00, $02, $02, $02, $01, $02, $02, $00, $02, $00 ; $0D0-$0DF
  db $02, $02, $01, $02, $00, $01, $02, $01, $00, $01, $02, $01, $02, $02, $02, $02 ; $0E0-$0EF
  db $01, $01, $02, $02, $00, $00, $02, $00, $02, $64, $00, $00, $01, $00, $00, $00 ; $0F0-$0FF
  db $02, $02, $42, $01, $01, $02, $02, $01, $02, $00, $00, $22, $00, $00, $00, $00 ; $100-$10F
  db $01, $02, $02, $02, $02, $02, $02, $02, $02, $02, $01, $22, $00, $00, $00, $00 ; $110-$11F
  db $02, $02, $02, $02, $65, $02, $02, $02, $02, $01, $00, $00, $00, $00, $00, $00 ; $120-$12F
  db $02, $02, $02, $02, $65, $02, $02, $02, $02, $01, $00, $00, $00, $00, $00, $00 ; $130-$13F
  db $01, $02, $02, $01, $02, $01, $01, $02, $00, $01, $01, $00, $00, $00, $00, $00 ; $140-$14F
  db $00, $00, $00, $00, $01, $02, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $150-$15F
  db $01, $01, $00, $00, $00, $01, $00, $00, $00, $00, $00, $00, $01, $01, $00, $00 ; $160-$16F
  db $01, $02, $43, $01, $01, $01, $02, $01, $01, $01, $01, $01, $01, $01, $00, $00 ; $170-$17F
  db $02, $02, $02, $02, $02, $02, $02, $02, $02, $02, $02, $02, $02, $02, $02, $02 ; $180-$18F
  db $02, $02, $02, $02, $02, $02, $02, $02, $02, $02, $02, $02, $02, $02, $02, $02 ; $190-$19F
  db $27, $02, $02, $02, $02, $02, $02, $02, $02, $02, $02, $02, $02, $02, $02, $02 ; $1A0-$1AF
  db $27, $02, $02, $02, $02, $02, $02, $02, $00, $00, $02, $02, $02, $02, $02, $02 ; $1B0-$1BF
  db $08, $08, $09, $09, $29, $29, $02, $01, $02, $02, $02, $02, $02, $08, $1A, $02 ; $1C0-$1CF
  db $08, $08, $09, $09, $02, $02, $01, $01, $01, $01, $01, $01, $01, $01, $00, $4B ; $1D0-$1DF
  db $01, $01, $01, $20, $01, $00, $00, $00, $00, $00, $00, $01, $01, $00, $01, $00 ; $1E0-$1EF
  db $01, $01, $00, $02, $01, $00, $00, $00, $01, $01, $01, $01, $01, $01, $01, $01 ; $1F0-$1FF
SkyTileTypesEnd:
assert SkyTileTypesEnd-SkyTileTypes == $0200
; The native M16 LDA reads two bytes at char $1FF before its caller masks A.
; Preserve that last high byte without reading into the following routine.
  db read1($0E9659)
assert (SkyTileTypes&$FFFF)+$0201 <= $10000

if !SPECIAL_OVERWORLD_NATIVE == 1
if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
; Source table slices $01C..$01E and $080..$082: only $01D/$081 change
; from $64/$65 to solid $01. Adjacent characters retain the table's M16
; high-byte contract; char $1FF still uses the original sentinel above.
SkyTileTypes_Bridge01C:
  db $00, $01, $00
SkyTileTypes_Bridge080:
  db $01, $01, $00
assert (SkyTileTypes_Bridge01C&$FFFF)+$0003 <= $10000
assert (SkyTileTypes_Bridge080&$FFFF)+$0003 <= $10000
endif
endif

; Block Shovel / Wolf Mask digging ($037A == $01) from overwriting Sky cloud
; void tile $0034 with dug ground $0DC9 while keeping ordinary overworld digging.
; Entered at $1BBE3E with M=16, X=16, X = map16 offset, 1,S = matched Tile16.
SkyTileType_GuardVoidDig:
{
  LDA.l $7E037A : AND.w #$00FF : CMP.w #$0001 : BNE .not_dig
  LDA 1,S : CMP.w #$0034 : BNE .allow_dig
  %SkyTileType_BranchIfSky(.block_void_dig, .allow_dig)
.block_void_dig
  PLA
  LDA.w #$0000
  SEP #$30
  RTL
.allow_dig
  JML $1BBE49
.not_dig
  JML $1BBE3B
}

endif ; Sky-only tables and dig behavior

pushpc
org $68F800 ; @manifest-org-bank=$68
WaywardTileTypes_Bank68Start:
if !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED == 0
SkyTileType_FastLower:
{
  ; Preserves C/V/D/I without PHP/PLP (EOR never modifies Carry).
  LDA.l $7E008A : AND.w #$00FF : EOR.w #$0023 : BEQ .fast_wayward
  TXA : EOR.w #$012F : BEQ .tail_cliff
  TXA : EOR.w #$013F : BEQ .tail_cliff
  TXA : EOR.w #$0153 : BNE .fast_vanilla
  LDA.l $7E001B : AND.w #$00FF : BNE .fast_vanilla
  LDA.l $7E008A : AND.w #$00FF : EOR.w #$002E : BNE .fast_vanilla
  LDA.w #$0008
  RTL
.tail_cliff
  LDA.l $7E001B : AND.w #$00FF : BNE .fast_vanilla
  LDA.l $7E008A : AND.w #$00FF : EOR.w #$002E : BNE .fast_vanilla
  LDA.w #$0001
  RTL
.fast_wayward
  LDA.l $7E001B : AND.w #$00FF : BNE .fast_vanilla
  LDA.l WaywardTileTypes|$800000, X
  RTL
.fast_vanilla
  LDA.l $8E9459, X
  RTL
}
endif
WaywardTileTypes:
  incsrc "Generated/wayward_tile_types.inc"
WaywardTileTypesEnd:
assert WaywardTileTypesEnd-WaywardTileTypes == $0200
  db read1($0E9659)
assert (WaywardTileTypes&$FFFF)+$0201 <= $10000
WaywardTileTypes_Bank68End:
; asar defined() only sees !defines (Sprites/NPCs/minish_world_npcs.asm tests this).
!WAYWARD_TILE_TYPES_BANK68_END_DEFINED = 1
assert pc() <= $690000, "WaywardTileTypes exceeded $68F800-$68FFFF"
pullpc

pushpc
assert read4($00886E) == $0E9459BF, "GetTileType table read moved"
org $00886E ; @hook module=Overworld name=SkyTileType_GetTileType kind=jsl target=SkyTileType expected_m=16 expected_x=16 protected_size=4
  JSL SkyTileType|$800000
assert pc() == $008872
assert read4($1BBEFD) == $0E9459BF, "TileAction table read moved"
org $1BBEFD ; @hook module=Overworld name=SkyTileType_TileAction kind=jsl target=SkyTileType expected_m=16 expected_x=16 protected_size=4
  JSL SkyTileType|$800000
assert pc() == $1BBF01
assert read4($1BBF2A) == $0E9459BF, "HammerSFX table read moved"
org $1BBF2A ; @hook module=Overworld name=SkyTileType_HammerSFX kind=jsl target=SkyTileType expected_m=16 expected_x=16 protected_size=4
  JSL SkyTileType|$800000
assert pc() == $1BBF2E
assert read4($1BC04E) == $0E9459BF, "SmashRockPile table read moved"
org $1BC04E ; @hook module=Overworld name=SkyTileType_SmashRockPile kind=jsl target=SkyTileType expected_m=16 expected_x=16 protected_size=4
  JSL SkyTileType|$800000
assert pc() == $1BC052
if !ENABLE_SKY_OVERWORLD_ROUTE == 1
assert read4($1BBE3E) == $29037AAD, "TileInteract_DashLift dig gate moved"
assert read4($1BBE42) == $01C900FF, "TileInteract_DashLift dig gate tail moved"
assert read3($1BBE46) == $F2D000, "TileInteract_DashLift dig branch moved"
org $1BBE3E ; @hook module=Overworld name=SkyTileType_GuardVoidDig kind=jml target=SkyTileType_GuardVoidDig expected_m=16 expected_x=16 protected_size=11
  JML SkyTileType_GuardVoidDig|$800000
  NOP #7
assert pc() == $1BBE49
endif
pullpc
endif
